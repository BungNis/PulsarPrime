"""`appt` — the schedule (phase 6 · 6B.3-6B.4): what is said about later, and what falls due now.

    new       a promise made in the scene ("come back tomorrow at noon") — who · what · in {n, unit} (+ at "HH:MM")
    move      a card set for another time — id · in
    cancel    a card that will not happen — id
    propose   something the situation sets on the clock (the guard captain comes for the toll in three days) — kind ·
              what · in · text (what happens when it falls due — rule ①: no effect, no card)
    land      a card due now is PLACED this turn — id · when (start|mid|end) · via (news|sound|door|here|any)
    defer     a card due now waits a little — id · in (only inside its grace; past that the machine places it)
    done      a card met in the scene (the parcel handed over) — id

The machine owns the minutes: the model sends a label {n, unit}, never a number of minutes (v1: "check the dining room"
became 3 days). Anti-clutter (5.4): ① a proposal must say what happens when due · ② the same owner + the same thing =
the old card moves, no second card · ③ at most one proposal per turn · ④ who knows = who is here (the machine sets it)
· ⑤ progress on a card is not a new card (= ②) · ⑥ finished cards leave on their own (schedule.archive)."""
T = "appt"
OPS = ("new", "move", "cancel", "propose", "land", "defer", "done")
SORTS = ("fate", "duty", "meet")       # LORDFIX 12-29 · a time skip reads it (skipper): stops at fate · carries duty out · a meet can be missed
PROMPT_LINE = ("the schedule: new (a promise made here — who, what, in {n,unit}, at \"HH:MM\" optional, sort) · move/cancel (id) · "
               "propose (the situation sets something later — kind deadline|beat|promise, what, in, sort, text = what happens then) · "
               "sort (always, on new/propose): fate = that day others decide or confront the PC and their standing, freedom or life hangs on it "
               "(trial, verdict, ultimatum) · duty = work or pay the PC ordered or owes, done without a scene · meet = the rest · "
               "land (a [DUE] card happens this turn — id, when start|mid|end, via news|sound|door|here) · defer (a [DUE] card "
               "waits — id, in, only within its grace) · done (a card met in this scene — id). Never a number of minutes")
EXAMPLE = {"t": "appt", "op": "new", "who": "marta", "what": "มาร์ธาจะเก็บห้องไว้ให้ถึงพรุ่งนี้เที่ยง", "in": {"n": 1, "unit": "day"}, "at": "12:00", "sort": "meet"}


def _tab():
    from ... import schedule as S
    return S.table()


def schema():
    t = _tab()
    return {"op": ("enum", list(OPS)), "id": ("opt_text", 40), "who": ("opt_actor",), "what": ("opt_text", 120),
            "in": ("opt_obj", ("n", "unit")), "at": ("opt_text", 5), "kind": ("opt_enum", ["deadline", "beat", "promise"]),
            "text": ("opt_text", 160), "when": ("opt_enum", list(t["when"])), "via": ("opt_enum", list(t["via"])),
            "sort": ("opt_enum", list(SORTS))}


def fix(ev):
    """An unknown sort never costs the promise itself: the card is then an ordinary one."""
    if ev.get("sort") is not None and ev["sort"] not in SORTS:
        ev["sort"] = None


def _due(ev, bc):
    from ... import schedule as S
    try:
        return S.to_min(bc.now_min, ev["in"]["n"], ev["in"]["unit"], ev.get("at") or None, bc.save.db), None
    except (S.ScheduleError, TypeError, KeyError, ValueError) as e:
        return None, f"in/at: {e}"


def validate(ev, bc):
    from ... import schedule as S
    db, op, t = bc.save.db, ev["op"], S.table(bc.save.db)
    if op in ("new", "propose"):
        who = ev.get("who") or ("pc" if op == "new" else "world")
        if op == "new" and not ev.get("who"):
            return "new needs who (whose promise)"
        if not ev.get("what") or not ev.get("in"):
            return f"{op} needs what and in"
        if op == "propose" and not ev.get("kind"):
            return "propose needs kind"
        if op == "propose" and not ev.get("text"):
            return "propose needs text — what happens when it falls due (no effect, no card)"   # anti-clutter ①
        due, why = _due(ev, bc)
        if why:
            return why
        if due <= bc.now_min:
            return "in must be later than now"
        same = S.same_as(db, who, ev["what"])                                                 # ② · ⑤
        if same:
            ev["_same"] = same["id"]
        else:
            n_new = len([c for c in bc.claims if c[1] == "appt_new"])
            cap = int(t["max_new_per_turn"] if op == "propose" else t["max_appt_per_turn"])
            if op == "propose" and len([c for c in bc.claims if c[1] == "appt_propose"]) >= cap:
                return "only one proposal per turn"                                           # ③
            if op == "new" and n_new >= cap:
                return f"at most {cap} new promises per turn"
        ev["_due"] = due
        return None
    cid = ev.get("id")
    c = S.get(db, cid) if cid else None
    if c is None or c.get("state") in S.DONE_STATES:
        return f"{op} needs the id of a card on the schedule ({cid!r} is not one)"
    st = S.status(c, bc.now_min, db)
    if op in ("land", "defer") and st not in ("due", "over") and not c.get("placed"):
        return f"{cid} is not due yet ({st})"
    if op == "land" and not (ev.get("when") and ev.get("via")):
        return "land needs when and via"
    if op in ("move", "defer"):
        if not ev.get("in"):
            return f"{op} needs in"
        due, why = _due(ev, bc)
        if why:
            return why
        if op == "defer" and due > int(c["due_min"]) + int(c.get("grace_min") or 0):
            return "defer only within the card's grace — past it the machine places it"
        ev["_due"] = due
    if op in ("cancel", "move") and c.get("plot"):     # 8E · a story beat's card: the plot label keeps the butterfly log
        return f"{cid} is a story beat — use the plot label (adapt/cancel), not appt {op}"
    if op == "cancel" and c.get("foreseen"):           # 6E · 14.3 the world's "fate is fixed" switch: a card a seer saw
        from ... import powers as P                     # cannot be called off (it can still be met or moved within it)
        if P.table(db).get("fate_fixed"):
            return f"{cid} was foreseen and this world's fate is fixed — it cannot be cancelled"
    if bc.claimed("appt_card", cid):
        return f"{cid} already has a label this turn"
    return None


def claim(ev, bc):
    if ev["op"] in ("new", "propose") and not ev.get("_same"):
        bc.claim("appt_new" if ev["op"] == "new" else "appt_propose", f"{ev['op']}:{ev.get('what')}", True)
    if ev.get("id") or ev.get("_same"):
        bc.claim("appt_card", ev.get("id") or ev.get("_same"), ev["op"])


def apply(ev, bc):
    return [("appt", dict(ev, here=bc.here, present=list(bc.present)))]


def narr(ev, bc):
    from ... import schedule as S
    op = ev["op"]
    if op in ("new", "propose"):
        return f"นัดหมาย: {ev['what']} ({S.left_words(ev['_due'] - bc.now_min, bc.save.db)})" if ev.get("_due") else None
    c = S.get(bc.save.db, ev.get("id"))
    what = (c or {}).get("what") or ev.get("id")
    return {"move": f"เลื่อนนัด: {what}", "cancel": f"ยกเลิก: {what}", "land": None, "defer": f"ยังไม่ถึงจังหวะ: {what}",
            "done": f"สำเร็จแล้ว: {what}"}.get(op)
