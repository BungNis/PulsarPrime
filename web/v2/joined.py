"""JOINED (11-10) · who is still inside whom after the act, and the common-sense rule around a spent condom.

เจ้านาย: *"ระบบไม่รู้ใช้ไหมว่า ยังเสียบค้างอยู่ หากใส่ถุงอยู่ต้องถอนออกมาก่อน หากไม่ใส่ก็ทำต่อได้ จริงๆ มันควรเป็นคอมมอนเซ็ต์"*
(Q1–Q13: a=persist until a real break · soft rule · condom inside tracked · no condom = may go on · climax turn still
joined · oral included)

วัฒน์ก่อน: `now.depth` was "this turn" only (read off the label); the pair's depth was kept for one turn and only read
when a new sex label arrived. The body's condom flips to `used` the moment the load is caught (`depth.condom_turn`), so
the engine called a worn-but-spent condom "not on". Nothing described the connection to the narrator, and no rule said
the spent condom must come off before the next penetration — the prose guessed (T87 withdrew at the climax; the 3-person
probe separated both men afterwards).

This module keeps `joined` on BOTH bodies (IN.body, because IN.pair never writes the PC side):

    {"with": other, "role": "give"|"get", "kind": "vagina"|"anus"|"mouth", "by": inserter, "of": taker,
     "t": turn, "at": now_min, "condom": ""|"on"|"used"|"broke"|"inside",
     "must_withdraw": bool, "must_at": turn, "peaked_t": turn}

  · set by any sex/anal/oral label that puts one body inside another (oral included — Q6)
  · cleared by a withdrawal/condom-off phrase, a move out of the place, a sleep/time skip, or the partner leaving
  · a male who finishes while the condom is still on him leaves `must_withdraw` due NEXT turn (the climax passage keeps
    its own no-withdrawal rule); no condom / a broken one leaves nothing due — he may go on
  · JOINEDNEXT (11-13) · a male who finishes while still joined is remembered in `peaked_t` (both bodies): from the next
    turn the [STILL_JOINED] row asks the page to SHOW what happens to the connection — a written withdrawal or a
    deliberate stay — instead of cutting away; it stops when the bodies come apart. The player's own withdrawal words
    beat the turn's act label (the label alone must not re-join what the line ended), and the Narrator's own explicit
    withdrawal clears the state again (after_prose) so the body book follows the page.
  · a condom that slipped inside is kept on the taker as `condom_inside` and must be retrieved before anything else
"""
from .scene import PC

KIND_TH = {"vagina": "ช่องคลอด", "anus": "ทวาร", "mouth": "ปาก"}
# 11-19 · direction stamp. Before this, `_pair_of` read `roles[..].inside` as "the inserter", but `intim.roles()`
# marks `inside` on the body ENTERED (`penetrated()`), so every vaginal/anal record was written the wrong way round:
# `by` = the taker, `role: give` on the taker ⇒ [INTIMATE] said "he is inside her" on her body, the spent-condom rule
# read the taker's (absent) condom so it never fired, and `peaked` was looked up on the taker so JOINEDNEXT never
# remembered a finish inside. Oral was always right (`of` = the mouth owner). Records without `dir` predate the fix.
DIR = 2
WITHDRAW = ("ถอนตัว", "ถอนออก", "ถอยออก", "ผละออก", "ดึงออก", "หลุดออก", "แยกออก", "ถอดถุง", "ถอดยาง",
            "withdraw", "pull out", "pullout", "condom off")
INSIDE = ("ถุงหลุด", "ถุงค้างใน", "ถุงยางหลุด", "ถุงยางค้างใน", "ถุงติดค้าง", "condom slipped", "condom inside",
          "condom left inside")
RETRIEVE = ("เอาถุงออก", "เก็บถุง", "คีบถุง", "ถุงออก", "เอาออก", "คีบออก", "retrieve", "take the condom out")
# JOINEDNEXT · the line says they came apart AND then joined again — a withdrawal alone must not be undone by the
# turn's own act label, but an explicit re-entry is a new connection.
REJOIN = ("สอดกลับ", "สอดใหม่", "สอดเข้า", "ใส่กลับ", "กลับเข้าไป", "อมใหม่", "อมอีกรอบ", "ดูดต่อ",
          "re-entered", "reenter", "went back in", "put it back in", "inserted again")
# JOINEDNEXT · the Narrator's own withdrawal, read off the prose. Phrases keep a body part as the object so an
# unrelated "ถอยออกจากห้อง" or "ถอนหายใจ" does not end a connection.
PROSE_WITHDRAW = ("ถอนตัวออกจาก", "ถอนออกจาก", "ถอยออกจาก", "ดึงออกจาก", "หลุดออกจาก", "แยกออกจาก", "ผละออกจาก",
                  "withdrew from", "pulled out of", "slipped out of", "came apart")


def _body(save, a):
    from . import intim as IN
    return IN.body(save.db, a)


def _write(save, a, b):
    from . import intim as IN
    IN.save_body(save.db, a, b)


def _all(save) -> list:
    return [PC] + list(getattr(save, "actors", {}) or {})


def get(save, a) -> dict:
    """This body's joined record ({} when it is not joined) — already in the current direction."""
    j = _body(save, a).get("joined")
    if not isinstance(j, dict) or not j.get("with"):
        return {}
    return _norm(save, a, j)


def _norm(save, a, j: dict) -> dict:
    """11-19 · read a stored record in today's direction (by = inserter · of = taker), without writing.
    A pre-fix vaginal/anal record is swapped and its condom re-read off the body that is now `by` (the one who wears
    it); the role follows this body. `migrate()` persists the same shape once, at the top of a turn."""
    if int(j.get("dir") or 0) >= DIR:
        return j
    j = dict(j)
    if str(j.get("kind") or "") in ("vagina", "anus") and j.get("by") and j.get("of") and j.get("by") != j.get("of"):
        j["by"], j["of"] = j["of"], j["by"]
        cb = _cstate(_body(save, j["by"]))
        t = int(j.get("t") or 0)
        j["condom"] = cb
        j["must_withdraw"] = cb == "used"
        j["must_at"] = (t + (1 if j.get("peaked_t") else 0)) if j["must_withdraw"] else 0
    if a == j.get("by"):
        j["role"] = "give"
    elif a == j.get("of"):
        j["role"] = "get"
    j["dir"] = DIR
    return j


def migrate(save):
    """Write the corrected direction once for every stored record (11-19 fix · see `_norm`)."""
    for a in _all(save):
        b = _body(save, a)
        j = b.get("joined")
        if not isinstance(j, dict) or not j.get("with") or int(j.get("dir") or 0) >= DIR:
            continue
        b["joined"] = _norm(save, a, j)
        _write(save, a, b)


def clear(save, a):
    if not a:
        return
    b = _body(save, a)
    if b.get("joined"):
        b["joined"] = {}
        _write(save, a, b)


def clear_condom(save, a):
    """CONDOMSTATE 11-13 · the body's condom is off (scene end / taken off) → the joined record on BOTH bodies must
    stop saying the condom is still there or due to come off, or [STILL_JOINED] keeps asking for a removal that
    already happened."""
    j = get(save, a)
    for x in {a, (j or {}).get("with")}:
        if not x:
            continue
        jj = get(save, x)
        if not jj or not (jj.get("condom") or jj.get("must_withdraw")):
            continue
        jj = dict(jj, condom="", must_withdraw=False, must_at=0)
        b = _body(save, x)
        b["joined"] = jj
        _write(save, x, b)


def needs_say(save, a, turn=0) -> bool:
    """V1FEEL B2 · is there a DECISION on the connection this turn (a spent condom to take off before the next
    penetration · a condom left inside · the withdrawal due · JOINEDNEXT: a male finished while joined and the
    bodies have not come apart)? Only then does [STILL_JOINED] need its per-turn directive — the plain "still
    inside" is already a fact in [INTIMATE] every turn."""
    j = get(save, a)
    if not j:
        return False
    c = _body(save, a).get("condom") or {}
    return bool(c.get("inside") or c.get("used") or c.get("broken")
                or (j.get("must_withdraw") and str(j.get("condom") or "") == "used")
                or int(j.get("peaked_t") or 0))        # he finished inside and they are still joined: a decision stands


def clear_all(save):
    for a in _all(save):
        clear(save, a)


def _cstate(body) -> str:
    """on · used (finished in it, still worn) · broke · inside (slipped off) · '' none."""
    c = (body or {}).get("condom") or {}
    if c.get("inside"):
        return "inside"
    if c.get("broken"):
        return "broke"
    if c.get("used"):
        return "used"
    if c.get("on"):
        return "on"
    return ""


def _pair_of(out: dict):
    """(by, of) for one sex/arouse result — the inserter and the body entered; oral included. (None, None) = not a join."""
    from . import depth as DP
    kind = DP.kind_of(out.get("act"))
    if not kind:
        return "", "", ""
    roles = out.get("roles") or {}
    if kind == "mouth":
        of = next((a for a, r in roles.items() if r.get("mouth")), None)
        by = next((a for a in roles if a != of), None)
    else:
        # `roles()[..].inside` marks the body ENTERED (intim.penetrated), not the inserter — the 11-19 fix.
        of = next((a for a, r in roles.items() if r.get("inside")), None)
        by = next((a for a in roles if a != of), None)
        if not of:                                      # no `inside` marker: fall back on who only gives
            by = next((a for a, r in roles.items() if r.get("give") and not r.get("get")), None)
            of = next((a for a in roles if a != by), None)
    if not by or not of or by == of:
        return "", "", ""
    return by, of, kind


def _set(save, by, of, kind, turn, now, peaked=False):
    cb = _cstate(_body(save, by))
    old = get(save, by)
    # JOINEDNEXT · the same pair keeping on keeps the memory that he already finished inside — a plain continuation
    # label must not wipe it; a different partner/kind starts a new connection.
    keep_pt = int(old.get("peaked_t") or 0) if old and old.get("with") == of and old.get("kind") == kind else 0
    for a in (by, of):                                  # a new partner replaces any old connection on both bodies
        j = get(save, a)
        if j and j.get("with") not in (None, by, of):
            clear(save, a)
    must = cb == "used"
    rec = {"with": of, "role": "give", "kind": kind, "by": by, "of": of, "t": int(turn), "at": int(now),
           "dir": DIR, "condom": cb, "must_withdraw": must,
           "must_at": int(turn) + (1 if peaked else 0) if must else 0,
           "peaked_t": int(turn) if peaked else keep_pt}
    b = _body(save, by)
    b["joined"] = dict(rec)
    _write(save, by, b)
    r = _body(save, of)
    r["joined"] = dict(rec, **{"with": by, "role": "get"})
    _write(save, of, r)


def _condom_inside(save, text: str, here: list, now: int):
    """The player says the condom slipped off inside → keep it on the taker until it is retrieved."""
    low = str(text or "").lower()
    if any(w in low for w in RETRIEVE):
        for a in here:
            b = _body(save, a)
            if b.get("condom_inside"):
                ci = dict(b["condom_inside"]); ci["retrieved"] = True; ci["at"] = int(now)
                b["condom_inside"] = ci
                _write(save, a, b)
        return
    if not any(w in low for w in INSIDE):
        return
    j = next((get(save, a) for a in here if get(save, a).get("role") == "give"), {})
    by = j.get("by") or next((x for x in here if (save.actors.get(x) or {}).get("sex") == "male"), None)
    of = j.get("of") or next((x for x in here if x != by and (save.actors.get(x) or {}).get("sex") != "male"), None)
    if not by or not of:
        return
    b = _body(save, by)
    st = dict(b.get("condom") or {})
    st.update({"on": False, "used": True, "inside": True, "by": by, "at": int(now)})
    b["condom"] = st
    _write(save, by, b)
    t = _body(save, of)
    t["condom_inside"] = {"by": by, "at": int(now), "retrieved": False}
    _write(save, of, t)
    for a in here:
        clear(save, a)


def turn(save, tc):
    """After the turn's labels (call next to depth.condom_turn): set/clear the joined state."""
    migrate(save)                                       # 11-19 · a record written by the old direction is fixed once
    outs = getattr(tc, "intim_out", None) or []
    text = str(getattr(tc, "player_input", "") or "").lower()
    here = list(dict.fromkeys([PC] + list(getattr(tc, "present_after", None) or [])))
    start = list(getattr(tc, "present", None) or [])
    scan = list(dict.fromkeys([PC] + start + here))       # who was here AND who is here: a leaver is scanned too
    turn_no, now = int(getattr(tc, "turn", 0) or 0), int(getattr(tc, "now_after", 0) or 0)
    moved = {op[1] for op in (getattr(tc, "ops", None) or []) if op and op[0] == "where"}
    hard = bool(getattr(tc, "skip_min", 0)) or bool(getattr(tc, "asleep_turn", False)) \
        or bool(getattr(tc, "pc_slept_pre", False))
    for a in scan:                                      # a scene break ends the connection, every time
        j = get(save, a)
        if not j:
            continue
        if hard or a not in here or j.get("with") not in here or a in moved or j.get("with") in moved:
            clear(save, a)
    said_wd = any(w in text for w in WITHDRAW)          # the player says they came apart
    if said_wd:
        for a in here:
            clear(save, a)
    rejoin = any(w in text for w in REJOIN)             # ... and went back in, in the same line
    _condom_inside(save, text, here, now)
    peaked = {x for o in outs if isinstance(o, dict) for x in (o.get("peaked") or [])}
    for o in outs:
        if not isinstance(o, dict):
            continue
        by, of, kind = _pair_of(o)
        # JOINEDNEXT · the line's own withdrawal is the last thing said: the turn's act label must not re-join the
        # pair it ended (วัฒน์ T181: "ถอนออกจากใบหน้า" + a still-oral label left the state joined).
        if by and of and not (said_wd and not rejoin):
            _set(save, by, of, kind, turn_no, now, peaked=by in peaked)
    # PLANGOAL Q14 · a turn that used the bodies some OTHER way ends the connection: the joined kind must be among this
    # turn's own acts to survive. PLANPACE's ladder left "he is still inside her mouth" standing for 11 turns while the
    # plan asked armpit and foot — the prose then contradicted itself (วัฒน์: บ้านเหง่าๆ T11→T21).
    acts = [o.get("act") for o in outs if isinstance(o, dict) and o.get("act")]
    if acts:
        from . import depth as DP
        ks = {DP.kind_of(a) for a in acts}          # "" is a real answer: the act does not connect the bodies
        for a in here:
            j = get(save, a)
            if j and j.get("kind") not in ks:
                clear(save, a)


def after_prose(save, tc, text=None) -> bool:
    """JOINEDNEXT · the Narrator's own withdrawal — read off the finished prose at the end of the turn (same shape as
    DEPTH.condom_turn's prose pass). Only when the page says it in so many words, and only while ONE connection is
    live (so an unrelated "ถอยออกจากห้อง" of a third person cannot end a pair that never spoke)."""
    low = str(text if text is not None else getattr(tc, "narration", "") or "").lower()
    if not any(w in low for w in PROSE_WITHDRAW):
        return False
    here = list(dict.fromkeys([PC] + list(getattr(tc, "present_after", None) or [])))
    live = [a for a in here if get(save, a)]
    if len({(get(save, a).get("by"), get(save, a).get("kind")) for a in live}) != 1:
        return False
    for a in live:
        clear(save, a)
    return True


def _name(save, a) -> str:
    return "the player-character" if a == PC else (save.name(a) if save else a)


def line(save, a, here, turn=0) -> str:
    """The [INTIMATE] body line for one body — '' when it is not joined / its partner is not here."""
    ci = _body(save, a).get("condom_inside") or {}
    if ci and not ci.get("retrieved"):
        return "ถุงยังค้างในร่างกายนี้ — ต้องเอาออกก่อนสอดใหม่"
    j = get(save, a)
    if not j or j.get("with") not in here:
        return ""
    other = _name(save, j.get("with"))
    kind = KIND_TH.get(str(j.get("kind") or ""), "")
    c = str(j.get("condom") or "")
    cth = {"used": "ถุงใช้แล้วยังอยู่", "on": "ถุงยังอยู่", "broke": "ถุงแตกแล้ว",
           "inside": "ถุงยังค้างในตัว"}.get(c, "ไม่มีถุง")
    who = f"เขาอยู่ใน{other}" if j.get("role") == "give" else f"{other}อยู่ในร่างกายนี้"
    out = f"ยังเสียบค้าง: {who} ({kind}) · {cth}"
    if j.get("must_withdraw") and int(turn) >= int(j.get("must_at") or 0):
        out += " — ต้องถอดถุงก่อนสอดใหม่"
    return out


def directive(tc) -> str:
    """[STILL_JOINED] — the per-turn ask while the bodies are connected (soft rule, Q2b)."""
    save = getattr(tc, "save", None)
    if not save:
        return ""
    here = list(dict.fromkeys([PC] + list(getattr(tc, "present_after", None) or [])))
    turn_no = int(getattr(tc, "turn", 0) or 0)
    rows = []
    for a in here:                                      # a condom left inside is the first business, always
        b = _body(save, a)
        ci = b.get("condom_inside") or {}
        if ci and not ci.get("retrieved"):
            rows.append(f"{_name(save, a)} has a condom still inside them — it must be retrieved this turn before "
                        "anything else goes on")
    for a in here:
        j = get(save, a)
        if not j or j.get("role") != "give" or j.get("with") not in here:
            continue
        other = _name(save, j.get("with"))
        kind = KIND_TH.get(str(j.get("kind") or ""), "")
        c = str(j.get("condom") or "")
        # JOINEDNEXT · he finished while joined and they have not come apart — from the next turn on, the page must
        # SHOW the decision instead of cutting away (วัฒน์ T180→T181: he sat beside the futon, no withdrawal written).
        pt = int(j.get("peaked_t") or 0)
        late = ""
        if pt and int(turn_no) > pt:
            n = int(turn_no) - pt
            when = "LAST TURN" if n == 1 else f"{n} turns ago"
            late = (f" — he FINISHED while still inside {other} {when} and the bodies are still joined: THIS TURN MUST "
                    "SHOW WHAT HAPPENS TO THE CONNECTION — a written withdrawal (the part leaves the body) or a "
                    "deliberate choice to stay joined and go on; standing up, sitting back, dressing, cleaning up or "
                    "cutting to other business without showing it is not allowed (unless the player's own line takes "
                    "one of them away)")
        if c == "used" and j.get("must_withdraw"):
            due = turn_no >= int(j.get("must_at") or 0)
            if due:
                rows.append(f"{_name(save, a)} is still inside {other} and the spent condom is still on him. THIS TURN "
                            "BEGINS WITH THE WITHDRAWAL AND THE CONDOM COMING OFF — before any thrust, even when [BEAT] "
                            "or the player's line says he goes on; only after it is off may they go on")
            else:
                rows.append(f"{_name(save, a)} is still inside {other} with the spent condom on him; the climax "
                            "passage governs this turn and the withdrawal is next turn's business" + late)
        elif c == "used":
            rows.append(f"{_name(save, a)} is still inside {other} with a spent condom on him — it comes off before "
                        "the next penetration" + late)
        elif c == "":
            rows.append(f"{_name(save, a)} is still inside {other} ({kind}) and there is no condom in the way: they "
                        "may go on next turn without withdrawing; the connection stays on the page" + late)
        elif c == "broke":
            rows.append(f"{_name(save, a)} is still inside {other} — the condom broke and is gone: they may go on or "
                        "withdraw, the engine does not stop them" + late)
        else:
            rows.append(f"{_name(save, a)} is still inside {other} ({kind}) with a condom on: they may go on next "
                        "turn; the condom stays where it is" + late)
    if not rows:
        return ""
    return ("[STILL_JOINED — governs THIS turn on the bodies' connection]\n" + " || ".join(rows)
            + ". The connection is the engine's and is written as given. A spent condom is not 'nothing': it is still "
              "on him, full, and comes off before the next penetration. Write a withdrawal only when this row asks for "
              "it; a player's own move away or undressing ends the connection as part of that action.")
