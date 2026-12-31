"""v2 phase 5 · 5E.2 — the gate of road B: what the off-scene walk could not decide alone, judged once per game day.

    Turn/brain_queue.json   what the walk queued (life.py): {who, day, t_min, key, reason, life, options}
    Turn/gate.json          {"judged": [queue keys], "calls": [{day, items, ok}], "over_cap": [...]}
    data/npc/gate.json      the events a judge may approve · the cap per day by the world's pace · what never goes off-scene
    Prompts/v2/Gate/core.txt

At ⑧, when a game day has closed with items in the queue, ONE call takes them all (every closed day, each capped by the
world's pace — calm/mid/hot); over the cap the machine keeps what it already did and says so. The call runs after the
turn, in the background: the player never waits, and a write that comes back after an undo is dropped (epoch, phase 0).
An approved event happens for real: feelings move (5C), someone leaves town, a goal is set (5D) — and it becomes a fact
the people involved know, which then travels as news (5E.3). Nothing that touches the PC is ever decided here.
"""
import json
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "gate.json"
PROMPT = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Gate" / "core.txt"
STATE = ("Turn", "gate.json")
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _key(i):
    return f"{i['who']}|{i['day']}|{i['key']}"


def state(db) -> dict:
    d = read(Path(db).joinpath(*STATE), {}) or {}
    return {"judged": list(d.get("judged") or []), "calls": list(d.get("calls") or []), "over_cap": list(d.get("over_cap") or [])}


def pace(db) -> str:
    w = read(Path(db) / "World" / "rules" / "world.json", {}) or {}
    p = w.get("pace") or table()["default_pace"]
    return p if p in table()["pace"] else table()["default_pace"]


def due(db, today: int) -> tuple:
    """(items to judge now, items over the day's cap) — every CLOSED day (< today) not judged yet, in queue order,
    capped per day. Items that touch the PC never come here (never_offscreen)."""
    from .life import queue_load
    st = state(db)
    cap = int(table()["pace"][pace(db)])
    bad = set(table()["never_offscreen"])
    take, over, per_day = [], [], {}
    seen = set(st["judged"]) | set(st["over_cap"])
    for i in queue_load(Path(db)):
        if int(i["day"]) >= int(today) or _key(i) in seen:
            continue
        if any(bad & set(o[4] or []) for o in i["options"]):
            over.append(i)
            continue
        per_day[i["day"]] = per_day.get(i["day"], 0) + 1
        (take if per_day[i["day"]] <= cap else over).append(i)
    return take, over


def messages(save, items: list) -> list:
    from .brain import table as BT
    from . import rel as REL
    from .prompt.build import card
    ev = table()["events"]
    lang = (save.meta or {}).get("narration_lang") or "Thai"
    head = [f"[LANG] {lang} — `why` in this language only, people by the names on their cards (gate probe 10-02: 'drastic', 'pip' leaked into Thai)",
            "[EVENTS] " + " · ".join(f"{k}={v['th']}" for k, v in ev.items() if k != "about"),
            "[GOALS] " + " · ".join(sorted(BT()["goals"]["kinds"]))]
    rows = []
    for n, i in enumerate(items, 1):
        who = i["who"]
        lines = [f"#{n} {card(save, who, 'auditor')}",
                 f"   day {int(i['day']) + 1} · why the engine stopped: {i['reason']}" + (f" · life event: {i['life']}" if i.get("life") else ""),
                 "   their options: " + " | ".join(f"{o[0]}={o[1]}" + (f" (stakes {','.join(o[4])})" if o[4] else "") for o in i["options"])]
        others = sorted({o[0].split(":", 1)[1] for o in i["options"] if ":" in o[0]} | ({i["life"].split(":", 1)[1]} if ":" in (i.get("life") or "") else set()))
        for b in others:
            if b in save.actors and b != PC:
                lines.append("   " + REL.auditor_line(save, who, b, int(i["day"])))
        rows.append("\n".join(lines))
    core = PROMPT.read_text(encoding="utf-8").strip()
    return [{"role": "system", "content": core}, {"role": "user", "content": "\n".join(head) + "\n[ITEMS]\n" + "\n".join(rows)}]


def check(raw, items: list, save) -> list:
    """Model JSON → [(item, decision)] with every field checked against the data; a bad decision is 'nothing'."""
    from .brain import table as BT
    ev = table()["events"]
    out = []
    got = {int(d.get("n", 0)): d for d in (raw or {}).get("decisions") or [] if isinstance(d, dict)}
    for n, i in enumerate(items, 1):
        d = got.get(n) or {}
        e = d.get("event") if d.get("event") in ev and d.get("event") != "about" else "nothing"
        w = d.get("with") if d.get("with") in save.actors and d.get("with") not in (PC, i["who"]) else None
        if ev[e].get("rel") and not w:
            e = "nothing"                                 # a quarrel needs someone to quarrel with
        g = d.get("goal") if isinstance(d.get("goal"), dict) else {}
        gk = g.get("kind") if g.get("kind") in BT()["goals"]["kinds"] else None
        gt = g.get("to") if g.get("to") in save.actors and g.get("to") != PC else None
        out.append((i, {"event": e, "with": w, "goal": gk, "goal_to": gt, "why": str(d.get("why") or "")[:120]}))
    return out


def apply(save, judged: list, now_min: int, turn: int, record=None) -> list:
    """Make the approved events real. → [fact ids made]."""
    from . import rel as REL, goals as G, knows as KN
    ev = table()["events"]
    st = state(save.db)
    made = []
    for i, d in judged:
        who, e, w = i["who"], d["event"], d["with"]
        t = int(i["t_min"])
        spec = ev[e]
        if spec.get("life"):                              # LIVINGWORLD W2 · a life event: its effects + its own fact go through lifeevents
            from . import lifeevents as LE
            r = LE.apply_effect(save, spec["life"], who, w, int(i["day"]), t, turn, d["why"], record, item=i)
            made += r["facts"]
            if not r["ok"] and record:
                record({"tag": "v2_life_skip", "turn": turn, "who": who, "type": spec["life"], "why": r["why"], "gate": True})
        if spec.get("rel") and w:
            REL.apply(save.db, w, who, spec["rel"], int(i["day"]), int(turn), why=d["why"])   # `w` feels what `who` did
        if spec.get("dies"):                              # 5F.2 · a main/support person dies only through a gate
            from . import lifecycle as LC
            r = LC.die(save, who, d["why"] or spec["th"], t, turn, record=record)
            made += [r["fact"]] if r.get("fact") else []
        if spec.get("away"):
            save.set_where(who, "")                       # out of town: in no place the PC can walk into
        if d["goal"]:
            G.add(save.db, who, d["goal"], who=d["goal_to"], why=d["why"], by="gate", now_min=t, turn=turn)
        if spec.get("news"):
            what = f"{save.name(who)}{spec['th']}" + (f"กับ{save.name(w)}" if w else "") + (f" — {d['why']}" if d["why"] else "")
            f = KN.add_fact(save.db, "gate:" + e, [x for x in (who, w) if x], what, spec["news"], t, turn)
            KN.witness(save, f, [x for x in (who, w) if x], t)
            made.append(f["id"])
        st["judged"].append(_key(i))
        if record:
            record({"tag": "v2_gate_event", "turn": turn, "who": who, "event": e, "with": w, "goal": d["goal"], "why": d["why"]})
    write(save.db.joinpath(*STATE), st)
    return made


def _prune(db, today: int):
    """CHRONICLE 12-29 · an item already decided leaves the queue two days later (its key stays in the state): nothing ever
    took one out, so the file was rewritten whole for each new item — 1,427 items, 1,424 of them long decided."""
    from .life import QUEUE, queue_load
    st = state(db)
    seen = set(st["judged"]) | set(st["over_cap"])
    q = queue_load(Path(db))
    keep = [i for i in q if int(i["day"]) >= int(today) - 2 or _key(i) not in seen]
    if len(keep) < len(q):
        write(Path(db).joinpath(*QUEUE), {"items": keep})


def run_day(save, call_json, now_min: int, turn: int, record=None, guard=None) -> dict:
    """The whole gate for the closed days: due → one call → check → apply. `call_json(msgs)` is the host's model call
    (None = it failed: nothing is judged, the items wait for the next turn's try). `guard(fn)` wraps every WRITE (the
    host's epoch guard — an undo while the call was out drops them); the call itself runs outside it."""
    guard = guard or (lambda fn: fn())
    take, over = due(save.db, now_min // 1440)
    if over:
        def _over():
            st = state(save.db)
            st["over_cap"] += [_key(i) for i in over]
            write(save.db.joinpath(*STATE), st)
        guard(_over)
        if record:
            record({"tag": "v2_gate_over_cap", "turn": turn, "n": len(over), "who": [i["who"] for i in over]})
    if not take:
        return {"called": False, "items": 0, "over": len(over)}
    raw = call_json(messages(save, take))
    out = {"called": True, "items": len(take), "ok": raw is not None, "over": len(over), "facts": []}

    def _write():
        st = state(save.db)
        st["calls"].append({"day": int(now_min) // 1440, "items": len(take), "ok": raw is not None, "turn": int(turn)})
        write(save.db.joinpath(*STATE), st)
        if raw is not None:
            out["facts"] = apply(save, check(raw, take, save), now_min, turn, record)
        _prune(save.db, int(now_min) // 1440)
        return True
    if guard(_write) is None:
        out["dropped"] = True
    if record:
        record({"tag": "v2_gate_call", "turn": turn, "items": len(take), "ok": raw is not None, "facts": out["facts"],
                "dropped": bool(out.get("dropped"))})
    return out
