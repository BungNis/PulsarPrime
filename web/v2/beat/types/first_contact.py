"""`first_contact` — the PC's world meets a race for the first time (NPCGEN NR · R3).

    race   a race id of World/races.json whose `contact` is unknown (or rumor)
    to     known (default · the race now shows in crowds and the book) | rumor (only traces — still not in any crowd)

The label is accepted only when (a) the PC stands in (or under) one of the race's own `home_places`, or (b) an author plot
beat with function `first_contact` for that race is due now (data/plot/functions.json · beat.race). Only this label and
the author's /เผ่า card change `contact`; nothing the machine does by itself (LIVINGWORLD · the
Wingman) may. The write rides the turn (World/races.json sits inside the undo checkpoint) and a `big` fact tells the
world — the news and the people here carry it on. Offered only in a world where (a) or (b) could hold this turn."""
T = "first_contact"
TOS = ("known", "rumor")
PROMPT_LINE = ("the PC's people meet a race they had never met THIS turn (the scene shows it, not a guess): race = its id, "
               "to known (default) | rumor (only a trace, a sign). Only for a race the world has not met yet")
EXAMPLE = {"t": "first_contact", "race": "zorg", "to": "known"}


def _at_home(save, rid, here=None) -> bool:
    from ... import atlas, races as RACES
    home = RACES.home_places(save.db, rid)
    return bool(home) and bool(set(home) & set(atlas.chain(save, here or save.here())))


def _beat_due(save, rid, now_min) -> bool:
    """An author beat `first_contact` for this race whose card is due (or overdue) now and not yet decided."""
    from ... import plot as PL, schedule as SCH
    if not PL.has_plot(save.db):
        return False
    beats, st = PL.load_beats(save.db), PL.load_state(save.db)
    for c in SCH.active(save.db).values():
        b = beats.get((c.get("plot") or {}).get("beat"))
        if (b and b.get("fn") == "first_contact" and b.get("race") == rid and PL.state_of(st, b["id"]) not in PL.DECIDED
                and SCH.status(c, now_min, save.db) in ("due", "over")):
            return True
    return False


def _can(save, rid, now_min, here=None) -> bool:
    return _at_home(save, rid, here) or _beat_due(save, rid, now_min)


def offered(save) -> bool:
    from ... import races as RACES
    return any(RACES.contact(save.db, r) != "known" and _can(save, r, getattr(save, "now_min", 0) or _now(save))
               for r in RACES.table(save.db))


def _now(save) -> int:
    try:
        from web.app import absolute_minutes, load_index
        return absolute_minutes(load_index(save.db))
    except Exception:
        return 0


def schema():
    return {"race": ("text", 40), "to": ("opt_enum", list(TOS))}


def validate(ev, bc):
    from ... import races as RACES
    rid = ev["race"]
    if rid not in RACES.table(bc.save.db):
        return f"{rid!r} is not a race of this world"
    ev["to"] = ev.get("to") or "known"
    cur = RACES.contact(bc.save.db, rid)
    if cur == "known":
        return f"{rid} is already known"
    if cur == ev["to"]:
        return f"{rid} is already {cur}"
    if not _can(bc.save, rid, bc.now_min, bc.here):
        return f"{rid} can be met only where it lives (the PC must be at its home) or by the author's plot beat — neither holds now"
    if bc.claimed("first_contact", rid):
        return "the same race twice"
    return None


def claim(ev, bc):
    bc.claim("first_contact", ev["race"], True)


def apply(ev, bc):
    return [("first_contact", ev)]


def narr(ev, bc):
    from ... import races as RACES
    nm = RACES.name(bc.save.db, ev["race"])
    return (f"ผู้คนได้พบ{nm}เป็นครั้งแรก" if ev.get("to") != "rumor" else f"มีร่องรอยของ{nm}ปรากฏเป็นครั้งแรก — ยังเป็นเพียงข่าวลือ")
