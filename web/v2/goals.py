"""v2 phase 5 · 5D.4 / 5.4 — goals and plans: the author sets them, the AI adds one on a big life event by picking a
KIND from the catalog (a `goal` label), and the machine walks the steps — each step ends on a condition the machine
can check (lesson plan_meta.min 0/18: a number asked of the model never comes back; lesson task lane: a task nobody
checks is repeated for days — 31.6% overdue → 0% once the clock closed them).

    data/npc/actions.json goals    step kinds (what ends each) · goal kinds (their step templates, priority, stakes)
    Actors/<id>/goals.json         {"goals": [{"id", "kind", "who", "n", "why", "by", "since", "turn",
                                               "steps": [{"kind", "who"?, "place"?, "n"?, "hours"?,
                                                          "started", "started_turn", "done"?}], "step", "state"}]}
                                   state: open | done | dropped
"""
from pathlib import Path

from .scene import read, write, PC


def table() -> dict:
    from .brain import table as BT
    return BT()["goals"]


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "goals.json"


def load(db, aid) -> list:
    return list((read(_fp(db, aid), {}) or {}).get("goals") or [])


def _put(db, aid, goals: list):
    """QUEST 12-28 · only `goals` is replaced: the author's own words in the same file (short · long, read by the card's
    "อยากได้" line) stay — before this a first machine goal erased them."""
    keep = {k: v for k, v in (read(_fp(db, aid), {}) or {}).items() if k != "schema"}
    write(_fp(db, aid), {**keep, "goals": goals})


def save(db, aid, goals: list):
    _put(db, aid, goals)


def open_goals(db, aid) -> list:
    return [g for g in load(db, aid) if g.get("state", "open") == "open"]


def _steps(kind: str, who, n, place) -> list:
    out = []
    for st in table()["kinds"][kind]["steps"]:
        sk, arg = st[0], (st[1] if len(st) > 1 else None)
        s = {"kind": sk}
        need = table()["steps"][sk]["needs"]
        if "who" in need:
            s["who"] = who
        if "n" in need:
            s["n"] = int(n or arg or 0)
        if "hours" in need:
            s["hours"] = int(arg or 24)
        if "place" in need:
            s["place"] = place or arg
        if table()["steps"][sk].get("stakes"):
            s["stakes"] = list(table()["steps"][sk]["stakes"])
        out.append(s)
    return out


def make(kind: str, gid: str, *, who=None, n=None, place=None, why: str = "", by: str = "ai", now_min: int = 0, turn: int = 0) -> dict:
    """One goal row exactly as the machine keeps it (the kind's steps, the first one started now) — written by `add` in
    play and by the Wingman's /เป้าหมาย before play (8D-D2), so the two can never disagree on the shape."""
    k = table()["kinds"][kind]
    g = {"id": gid, "kind": kind, "who": who, "n": n, "why": str(why or "")[:120], "by": by,
         "since": int(now_min), "turn": int(turn), "prio": k.get("prio", 0.6), "stakes": list(k.get("stakes") or []),
         "steps": _steps(kind, who, n, place), "step": 0, "state": "open"}
    if k.get("gate"):
        g["gate"] = k["gate"]
    g["steps"][0].update(started=int(now_min), started_turn=int(turn))
    return g


def add(db, aid, kind: str, *, who=None, n=None, place=None, why: str = "", by: str = "ai", now_min: int = 0, turn: int = 0):
    """A new goal (the kind's steps, the first one started now). None = refused (unknown kind · already holding
    max_open · the same kind toward the same person is open)."""
    if aid == PC or kind not in table()["kinds"]:
        return None
    goals = load(db, aid)
    live = [g for g in goals if g.get("state", "open") == "open"]
    if len(live) >= int(table()["max_open"]) or any(g["kind"] == kind and g.get("who") == who for g in live):
        return None
    g = make(kind, f"g{len(goals) + 1}", who=who, n=n, place=place, why=why, by=by, now_min=now_min, turn=turn)
    goals.append(g)
    save(db, aid, goals)
    return g


# ── PLANSHORT P6 · a goal the AUTHOR names (an unlock's `intent`): "หาทางวางยา" has no catalog kind, so the goal keeps
# its own title and steps drawn from the same step vocabulary the machine can check (go · talk · get_item · use_item …).
def make_custom(title: str, gid: str, steps: list, *, who=None, why: str = "", prio=0.6, now_min: int = 0,
                turn: int = 0, by: str = "unlock") -> dict:
    rows = []
    for s in steps or []:
        if not isinstance(s, dict) or s.get("kind") not in table()["steps"]:
            continue
        need = table()["steps"][s["kind"]]["needs"]
        row = {"kind": s["kind"]}
        for x in need:
            if x in s:
                row[x] = s[x]
        if s.get("th"):
            row["th"] = str(s["th"])[:80]
        rows.append(row)
    if not rows:
        return None
    g = {"id": gid, "kind": "custom", "title": str(title or "")[:80], "who": who, "why": str(why or "")[:120], "by": by,
         "since": int(now_min), "turn": int(turn), "prio": prio, "stakes": [], "steps": rows, "step": 0, "state": "open"}
    g["steps"][0].update(started=int(now_min), started_turn=int(turn))
    return g


def add_custom(db, aid, title: str, steps: list, *, who=None, why: str = "", prio=0.6, by: str = "unlock",
               now_min: int = 0, turn: int = 0):
    """An author-named goal. None = refused (the PC · no usable step · max_open · the same title toward the same person is
    already open — a second copy would make them do it twice)."""
    if aid == PC or not str(title or "").strip():
        return None
    goals = load(db, aid)
    live = [g for g in goals if g.get("state", "open") == "open"]
    if len(live) >= int(table()["max_open"]):
        return None
    if any(g.get("kind") == "custom" and g.get("title") == str(title).strip() and g.get("who") == who for g in live):
        return None
    g = make_custom(title, f"g{len(goals) + 1}", steps, who=who, why=why, prio=prio, by=by, now_min=now_min, turn=turn)
    if g is None:
        return None
    goals.append(g)
    save(db, aid, goals)
    return g


def current_steps(save, aid, now_min: int) -> list:
    return [(g, g["steps"][g["step"]]) for g in open_goals(save.db, aid) if g["step"] < len(g["steps"])]


def step_place(save, step: dict):
    if step["kind"] == "go":
        return step.get("place") if step.get("place") in save.places else None
    if step["kind"] in ("go_to_who", "talk", "make_up", "confront") and step.get("who"):
        return save.where(step["who"]) or None
    return None


def step_words(save, g: dict, step: dict) -> str:
    row = table()["steps"].get(step["kind"]) or {}
    th = step.get("th") or row.get("th") or step["kind"]
    try:
        return th.format(who=save.name(step.get("who")) if step.get("who") else "", place=save.place_name(step.get("place") or ""),
                         n=step.get("n", ""), hours=step.get("hours", ""), item=step.get("item", ""))
    except Exception:
        return th


def goal_words(save, g: dict) -> str:
    if g.get("title"):                                   # PLANSHORT P6 · an author's own goal keeps its words
        return str(g["title"])
    th = (table()["kinds"].get(g["kind"]) or {}).get("th") or g.get("kind", "")
    return th.format(who=save.name(g.get("who")) if g.get("who") else "", n=g.get("n") or "")


def done(save, aid, step: dict, now_min: int) -> bool:
    from . import rel as REL
    how = table()["steps"][step["kind"]]["done"]
    who = step.get("who")
    if how == "at_place":
        return save.where(aid) == step.get("place")
    if how == "with_who":
        return bool(who) and save.where(aid) == save.where(who)
    if how == "time_after":
        return int(now_min) >= int(step.get("started", now_min)) + int(step.get("hours", 0)) * 60
    if how == "money_ge":
        from . import items as I
        if not I.has_box(save.db, aid):
            return False
        return I.ledger_for(save, now_min, 0).money(aid) >= int(step.get("n", 0))
    if how == "together_after":
        rec = REL.load(save.db, aid, who) if who else None
        return bool(rec) and rec.get("together") is not None and int(rec["together"]) * 1440 + 1439 >= int(step.get("started", 0))
    if how == "rel_event_after":
        ev = table()["steps"][step["kind"]].get("ev")
        rec = REL.load(save.db, who, aid) if who and who != PC else None
        last = (rec or {}).get("last") or {}
        return last.get("ev") == ev and int(last.get("turn", -1)) >= int(step.get("started_turn", 0))
    if how == "has_item":                                # PLANSHORT P6 · they now hold the thing (ยา · ของเล่น …)
        from . import items as I
        if not I.has_box(save.db, aid):
            return False
        return I.ledger_for(save, now_min, 0).count(aid, str(step.get("item") or "")) >= int(step.get("n") or 1)
    if how == "item_used_with":                          # …and the thing is gone while they are with the one it was for
        who2 = step.get("who")
        if not (who2 and save.where(aid) == save.where(who2) and save.where(aid)):
            return False
        from . import items as I
        return (not I.has_box(save.db, aid)) or I.ledger_for(save, now_min, 0).count(aid, str(step.get("item") or "")) <= 0
    return False


def advance(save, aid, now_min: int, turn: int) -> list:
    """The machine closes every step whose condition holds (and the goal when its last step closes). → [(goal id,
    step kind)] closed now. Overdue steps are left open and counted by the ruler, never silently dropped."""
    goals = load(save.db, aid)
    closed, changed = [], False
    for g in goals:
        while g.get("state", "open") == "open" and g["step"] < len(g["steps"]):
            st = g["steps"][g["step"]]
            if not done(save, aid, st, now_min):
                break
            st.update(done=int(now_min), done_turn=int(turn))
            closed.append((g["id"], st["kind"]))
            g["step"] += 1
            changed = True
            if g["step"] < len(g["steps"]):
                g["steps"][g["step"]].update(started=int(now_min), started_turn=int(turn))
            else:
                g["state"] = "done"
                g["done"] = int(now_min)
    if changed:
        _put(save.db, aid, goals)
    return closed


def overdue(save, aid, now_min: int) -> list:
    hrs = int(table()["step_overdue_hours"])
    return [(g["id"], st["kind"]) for g, st in current_steps(save, aid, now_min)
            if int(now_min) - int(st.get("started", now_min)) > hrs * 60]
