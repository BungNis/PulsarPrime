"""Facts, speech, skill rolls, holdings, moves

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import atlas as ATLAS
from . import body as BODY
from . import brain as BRAIN
from . import items as ITEMS
from . import knows as KNOWS
from . import rel as REL
from . import skills as SK
from . import speech as SPEECH
from . import store
from .scene import PC
from .scene import read as save_read
import json
from web.engine._host import TURN as H

# ── moved code ──
def fact_of(tc, frm, to, ev):
    """5E.3 · a catalog event becomes something people know: everyone here and awake saw it (the PC too). Big ones
    travel as news at the next day boundaries; small ones are only for those who saw them, and fade."""
    kt = KNOWS.table()["events"]
    weight = "big" if ev in kt["big"] else "small" if ev in kt["small"] else None
    if not weight:
        return None
    save = tc.save
    th = REL.events()[ev]["th"].split(" · ")[0]
    f = KNOWS.add_fact(save.db, ev, [to, frm], f"{save.name(to)} → {save.name(frm)}: {th}", weight, tc.now_after, tc.turn)
    # who slept through it: judged at the START of the turn (the event happened inside it) — someone the body walk put
    # to sleep in the turn's last minutes still saw it, and whoever acts in the cast was awake for it by definition
    # (life_test N1, 1 in 20 seeds: marta caught the lie, then her sleep meter crossed the line and she "never saw it")
    pre, post = getattr(tc, "states_pre", {}) or {}, getattr(tc, "states_after", {}) or {}
    acting = {c["id"] for c in tc.plan["cast"] if c.get("id") and (c.get("say") or c.get("do"))}
    asleep = {a for a in tc.present_after if a not in acting and BRAIN.is_asleep(((pre.get(a) or post.get(a)) or {}).get("values"))}
    KNOWS.witness(save, f, H._pc_eyes(tc) + list(tc.present_after), tc.now_after, asleep=asleep)
    return f


def rel_change_words(moved: dict, db, frm, to, day) -> str:
    """'ไว้ใจ↓ (ไม่ค่อยไว้ใจ) · แค้น↑ (ขุ่นเคือง)' — the axes this event moved, each with its word now."""
    rec = REL.now(db, frm, to, day)
    if not rec:
        return ""
    out = []
    for ax in REL.AXES:
        d = moved.get(ax)
        if d:
            w = REL.word(ax, rec["axes"][ax])
            out.append(f"{REL.table()['axes'][ax]['label']}{'↑' if d > 0 else '↓'}" + (f" ({w})" if w else ""))
    return " · ".join(out)


def speech_styles(tc):
    """5B · ④ picks how each speaker talks this turn — to whom (the cast line's `to`, else the PC), in what mood (their
    emo labels), and a seeded share for a mixed speaker — and writes it on their cast line for the Narrator."""
    save = tc.save
    for c in tc.plan["cast"]:
        if not c.get("id") or not c.get("say"):
            continue
        to = c.get("to") if c.get("to") in save.actors else PC
        st = SPEECH.style(save, c["id"], to, c.get("emo"), tc.seed, tc.turn)
        if st:
            tc.styles[c["id"]] = st
            c["style_th"] = SPEECH.style_words(save, c["id"], to, st)


def drop_double_meals(host, tc, ops) -> list:
    """An `item eat` already moves the needs through the food's own event row — a `need` meal label for the same
    person in the same turn would feed them twice."""
    eaters = {op[1]["who"] for op in ops if op[0] == "item" and op[1].get("op") == "eat"}
    if not eaters:
        return ops
    food = {(k.get("food") or {}).get("event") for k in ITEMS.catalog(tc.save.db).values()} - {None}
    out = []
    for op in ops:
        if op[0] == "event" and op[1] in eaters and op[2] in food:
            host.record({"tag": "beat_note", "turn": tc.turn, "note": f"need_meal_dropped:{op[1]}:{op[2]}"})
            continue
        out.append(op)
    return out


def skill_roll(host, tc) -> dict:
    """4.6 · the PC's attempt, rolled by the machine: skill level (after rust) × the body's ceiling + pain · mind ·
    tool → logistic chance → a die tied to the ACTION (seed, turn, actor, skill, diff, target) → one of 4 grades.
    XP goes to the skill and its category at once (4.7); a new word is a floating line, never narrated."""
    save, act = tc.save, tc.plan["act"]
    t = SK.table()
    sheet = SK.load(save.db, PC)
    sid = act.get("skill")
    if sid and sid not in sheet["skills"]:
        ns = act.get("new_skill") or {}
        if not ITEMS.ID_RE.match(sid):
            host.record({"tag": "beat_note", "turn": tc.turn, "note": f"skill_bad_id:{sid}"})
            sid = None
        else:
            e = SK.ensure(sheet, sid, name=ns.get("name") or sid, cat=ns.get("cat"))
            ITEMS.log_born(save.db, [{"what": "skill", "id": sid, "name": e["name"], "cat": e.get("cat"), "turn": tc.turn}])
    if not sid:
        host.record({"tag": "beat_note", "turn": tc.turn, "note": "two_way_without_skill"})
    entry = sheet["skills"].get(sid) if sid else None
    bd = BODY.load(save.db, PC)
    caps = BODY.caps(bd["wounds"], bd["lost"], tc.now_min)
    pain = BODY.pain(bd["wounds"], tc.now_min)
    st = store.load(save.db, "actor", PC)
    mind = (st or {}).get("values", {}).get(t["mods"]["mind_value"])
    tool, tool_q = act.get("tool"), None
    if tool:
        led = ITEMS.ledger_for(save, tc.now_min, tc.turn)
        if led.count(PC, tool) and not any(r.get("broken") for r in led.rows(PC, tool)):
            tool_q = "good" if "quality:good" in ((led.kind(tool) or {}).get("tags") or []) else "ok"
        else:
            tool = None
    value, parts = SK.value(entry, tc.now_min, caps=caps, pain=pain, mind=mind, tool=tool_q,
                            needs_tool=bool(sid and sid in t["needs_tool"]))
    p = SK.chance(value, act["diff"])
    u = SK.die(tc.seed, tc.turn, PC, sid or "-", act["diff"], die_target(tc, act.get("target")))
    g = SK.grade(u, p)
    lvl = SK.rusted(entry, tc.now_min) if entry else int(t["untrained"])
    res = {"skill": sid, "name": (entry or {}).get("name") or act.get("intent", "")[:30], "diff": act["diff"],
           "value": float(value), "p": float(p), "u": float(u), "grade": g, "manner": SK.manner(lvl), "parts": parts,
           "tool": tool, "trains_body": bool(entry and (t["cats"].get(entry.get("cat")) or {}).get("trains_body"))}
    if entry:
        aw = SK.award(sheet, sid, act["diff"], g, tc.now_min)
        res.update({"xp": float(aw["xp"]), "from": aw["from"], "to": aw["to"]})
        if aw["band_to"] != aw["band_from"] and aw["to"] > aw["from"]:
            tc.skill_ups.append({"name": entry["name"], "band": aw["band_to"]})
        SK.save(save.db, PC, sheet)
    host.record({"tag": "v2_roll", "turn": tc.turn, **{k: v for k, v in res.items() if k != "parts"}})
    return res


def die_target(tc, target) -> str:
    """The target that goes into the die: a person in the scene or a thing that exists — never the scene itself or
    free text. Seed probe 2026-10-01 (20 asks of one turn): the Auditor wrote target null 11× and "place:inn" 8×
    for the same lock ⇒ 45% of undos would have re-rolled. A place is where the act happens, not what it is done to."""
    t = str(target or "").strip()
    if not t or t.startswith("place:"):
        return ""
    if t == PC or t in tc.present or t in tc.save.actors:
        return t
    led = ITEMS.ledger_for(tc.save, tc.now_min, tc.turn)
    if ITEMS.is_piece(t) or t in led.cat:
        return t
    return ""


def roll_event(tc) -> dict:
    """13.3 · the floating line — sent AFTER the Narrator's first words, or it would give the outcome away."""
    r = tc.roll
    return {"type": "roll", "text": " · ".join(x for x in (r["name"], SK.table()["diff_th"][r["diff"]],
                                                           SK.table()["grade_th"][r["grade"]]) if x),
            "grade": r["grade"]}


def holdings(db):
    """7-b · the PC's box as it is on disk: {"money": n, "items": {kind: [name, n]}} · None when there is no box yet (a
    first touch inside the turn would read as everything just arrived). Worn and in-hand count as held."""
    d = save_read(ITEMS.box_fp(db, PC), None)
    if d is None:
        return None
    mid, cat = ITEMS.economy()["money"]["id"], None
    out = {"money": 0, "items": {}}
    for r in d.get("rows") or []:
        if r.get("at") == "stock":
            continue
        if r["k"] == mid:
            out["money"] += int(r.get("n") or 0)
            continue
        if not r.get("name") and cat is None:
            cat = ITEMS.catalog(db)
        e = out["items"].setdefault(r["k"], [r.get("name") or (cat.get(r["k"]) or {}).get("name") or r["k"], 0])
        e[1] += int(r.get("n") or 0)
    return out


def holding_floats(db, before) -> list:
    """7-b (plan UI 7 · v2 เฟส 7 7.2) · money in/out and things into the bag this turn, as floating lines — compared on
    disk before ④ and after it, so every path that moves a thing (trade · loot · a fine · a gift) is caught by one
    look rather than one line per path. Things that left are not floated (the prose says where they went)."""
    after = holdings(db)
    if before is None or after is None:
        return []
    out = []
    dm = after["money"] - before["money"]
    if dm:
        out.append({"type": "money", "text": ("+" if dm > 0 else "−") + ITEMS.money_words(db, abs(dm)), "grade": "in" if dm > 0 else "out"})
    for k, (name, n) in after["items"].items():
        got = n - (before["items"].get(k) or [None, 0])[1]
        if got > 0:
            out.append({"type": "item", "text": "+ " + name + (f" ×{got}" if got > 1 else ""), "grade": "in"})
    return out


def things_unlabelled(tc) -> list:
    """The player's line handles a thing (a verb from economy.thing_verbs) and the plan has no item/trade label on
    any path, not even a refused one → the verbs found (the reason the repair names). [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") in ("item", "trade") for p in ch["labels"].values() for ev in p):
        return []
    if any(r.get("t") in ("item", "trade") for r in ch["rejected"]):
        return []
    low = tc.player_input.lower()
    # a verb inside the name of a person or place is not an act: "เด็กขายแอปเปิล" holds ขาย (5C run c/d: 3 of 11 re-asks)
    save = tc.save
    for nm in sorted({str(x).lower() for a in save.actors.values() for x in (a.get("name"), a.get("alias"), a.get("role")) if x}
                     | {str(p.get("name")).lower() for p in save.places.values() if p.get("name")}, key=len, reverse=True):
        if len(nm) >= 3:
            low = low.replace(nm, " ")
    return [v for v in ITEMS.economy().get("thing_verbs") or [] if v in low]


_MOVES = None


def moves_table() -> dict:
    global _MOVES
    if _MOVES is None:
        from pathlib import Path
        _MOVES = json.loads((Path(__file__).resolve().parent / "data" / "core" / "moves.json").read_text(encoding="utf-8"))
    return _MOVES


def go_targets(save, here: str, line: str) -> list:
    """The place the player's line goes to: a going verb (data/core/moves.json), then — within `gap` characters — a
    stretch of a known place's name (≥ `gram` characters, not also in the name of where the PC stands) or one of its own
    `alias` words (what people call it: the inn's hall is "โถง"). → [the best-covered place] or []."""
    t = moves_table()
    n, gap = int(t["gram"]), int(t["gap"])
    low = line.lower()
    for w in t.get("not_go") or []:
        low = low.replace(w, " " * len(w))
    for w in t.get("speech_words") or []:              # "ถามว่าเธอเคยเข้าป่าไหม" — a question about a place, not a step
        i = low.find(w)
        while i >= 0:
            j = low.find(" ", i + len(w))
            j = len(low) if j < 0 else j
            low = low[:i] + " " * (j - i) + low[j:]
            i = low.find(w, j)
    starts = [i + len(v) for v in t["go_verbs"] for i in range(len(low)) if low.startswith(v, i)]
    if not starts:
        return []
    own = save.place_name(here).lower()
    near = save.near(here)
    # 6A live run a (T11 · T13): "เดินทางกลับไปที่ป่าหลังเมือง" / "เดินกลับเข้าเมืองไปที่ตลาด" from the village — one road
    # and two roads away, never next door, so the missing move went unasked and the prose walked off while the machine
    # kept the PC there for the rest of the run. Every place the PC knows of is a candidate — and with that many, a
    # shared piece ("เมือง" in the gatehouse · "โรงเตี๊ยม" in three names) must not count: ONE place wins — the stretch
    # that ends LAST in the line (where the PC ends up: "เข้าเมืองไปที่ตลาด" = the market), then the longest, then the
    # one it covers most, next door first. A stretch that is also in where the PC stands does not count.
    order = list(dict.fromkeys(list(near) + [q for q, _m, _w in ATLAS.exits(save, here, None)]
                               + [q for q in ATLAS.known_places(save) if q != here]))
    best = None
    for rank, p in enumerate(order):
        names = [(save.place_name(p).lower(), False)] + [(str(a).lower(), True) for a in (save.places.get(p) or {}).get("alias") or []]
        for nm, alias in names:
            if alias:                                      # an alias is a word of its own, whatever its length ("โถง")
                for j in [i for i in range(len(low)) if low.startswith(nm, i)]:
                    if any(0 <= j - s0 <= gap for s0 in starts):
                        score = (j + len(nm), len(nm), 1.0, -rank)
                        if best is None or score > best[0]:
                            best = (score, p)
                continue
            if len(nm) < n:
                continue
            for j in range(len(low) - n + 1):
                if low[j:j + n] not in nm or not any(0 <= j - s0 <= gap for s0 in starts):
                    continue
                k = j + n
                while k < len(low) and low[j:k + 1] in nm:
                    k += 1
                piece = low[j:k]
                # a short piece counts only where the name BEGINS with it ("ตลาด…" · "โรงเตี๊ยม…"): from the middle of a
                # name it is an ordinary word ("หลัง" of ป่าหลังเมือง in "หลังคา" · "น้ำพุ" in "ริมน้ำพุ") — measured
                # on 1,164 recorded lines (6A)
                if piece in own or not (nm.startswith(piece) or len(piece) >= int(t.get("mid_piece_min", 6))):
                    continue
                score = (k, len(piece), len(piece) / len(nm), -rank)
                if best is None or score > best[0]:
                    best = (score, p)
    return [best[1]] if best else []
