"""`faction` — the realm's values move, or the PC's name with a faction does (phase 6 · 6D.2-6D.3).

    event    something from the world's catalog happened to a faction / a town / the world (a riot · a tax raised ·
             a bribe that worked) — `ev` from [REALM] events, `of` = the faction id, a place inside the town, or "world"
    favor    the PC did something for the faction (`of`) — size small|big
    offend   the PC did something against it — size small|big

Whether a bribe or a speech WORKS is the skill roll's (act.diff): put the event on the ok path. The machine moves the
numbers by the catalog; nobody writes a number (12.2). Offered only in a world that has factions or realm values.
"""
T = "faction"
OPS = ("event", "favor", "offend")
PROMPT_LINE = ("the realm this turn: event (ev = an id from [REALM] events, of = the faction / a place in the town / world — "
               "a contested act goes on the ok path of a rolled act) · favor/offend (the PC helped / wronged faction `of` — "
               "size small|big; moves the PC's standing with it)")
EXAMPLE = {"t": "faction", "op": "event", "ev": "faction.festival", "of": "hollowford"}


def offered(save) -> bool:
    from ... import factions as F, realm as RM
    return bool(F.all_(save.db)) or RM.on(save.db)


def schema():
    return {"op": ("enum", list(OPS)), "ev": ("opt_text", 60), "of": ("text", 40), "size": ("opt_enum", ["small", "big"]),
            "why": ("opt_text", 120)}


def validate(ev, bc):
    from ... import factions as F, realm as RM
    if not offered(bc.save):
        return "this world has no factions"
    if ev["op"] == "event":
        if not ev.get("ev"):
            return "event needs ev"
        tgt, why = RM.owner_of_event(bc.save, ev["ev"], ev["of"])
        if not tgt:
            return why
        if bc.claimed("faction_event", f"{ev['ev']}|{tgt[1]}"):
            return "the same event twice"
        return None
    if not F.get(bc.save.db, ev["of"]):
        return f"{ev['of']!r} is not a faction"
    if not ev.get("size"):
        ev["size"] = "small"
    if bc.claimed("faction_deed", ev["of"]):
        return "one favor/offend per faction per turn"
    return None


def claim(ev, bc):
    if ev["op"] == "event":
        from ... import realm as RM
        tgt, _ = RM.owner_of_event(bc.save, ev["ev"], ev["of"])
        bc.claim("faction_event", f"{ev['ev']}|{tgt[1]}", True)
    else:
        bc.claim("faction_deed", ev["of"], True)


def apply(ev, bc):
    return [("faction", ev)]


def narr(ev, bc):
    if ev["op"] == "event":
        from ... import realm as RM
        L = RM.events(bc.save.db).get(ev["ev"]) or {}
        return L.get("label")
    return None          # standing is the machine's bookkeeping — never a line the Narrator must write
