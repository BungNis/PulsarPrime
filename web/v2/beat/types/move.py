"""`move` — the PC (or someone going WITH the PC) goes to another known place this turn.

6A.2 · the machine finds the way (atlas.find): a place the PC has never heard of is not a destination; a way that is
shut now (the town gate after dark · a closed shop · a key the PC does not carry) is a refusal the beat is reshaped
around, like a purse too light to buy (4.4). The minutes are the machine's — the clock moves by them at ④."""
T = "move"
PROMPT_LINE = ("the PC goes to another known place this turn (the scene moves with them; the machine works out the way "
               "and how long it takes — far places cost hours); list each companion who goes along as their own move to "
               "the same place · by = how (walk default)")
EXAMPLE = {"t": "move", "who": "pc", "to": "market"}


def _methods():
    from ... import atlas
    return list(atlas.table()["methods"])


def schema():
    # MAPGEN G5.2 · a 3rd element marks the enum as open to the cosmos' ways (jump/flight/orbit) in a cosmos campaign only; the list the
    # Auditor is shown (spec[1]) is unchanged, so a campaign without a cosmos sees and validates exactly what it did
    return {"who": ("actor",), "to": ("place",), "by": ("opt_enum", _methods(), "cosmos_methods")}


def validate(ev, bc):
    from ... import atlas
    who = ev["who"]
    if not bc.in_scene(who):
        return f"{who} is not in the scene"
    if ev["to"] == bc.save.where(who) and who not in bc.entering:
        return f"{who} is already at {ev['to']}"
    # ACTIONWINS 11-13 · a companion cannot be walked out in the same answer that gives them an intimate act with the
    # PC. The PC's own move is the player's decision and is never held (the wall), only another person's is.
    intimate = bc.intimate_partners() if hasattr(bc, "intimate_partners") else (getattr(bc, "intimate_with", None) or ())
    if who != "pc" and who in intimate:
        return f"{who} is in an intimate act this turn — the current action outranks moving"
    prev = bc.claimed("move", who)
    if prev:
        return f"{who} already goes to {prev} this turn"
    if who != "pc":
        if bc.moved_to("pc") not in (None, ev["to"]):
            return f"{who} moves somewhere the PC is not going — that is an exit"
        return None
    if not atlas.pc_knows_place(bc.save, ev["to"]):
        return f"the PC does not know of {ev['to']} — a place is a destination once heard of"
    by = ev.get("by") or "walk"
    why = atlas.can_use(bc.save, who, by)
    if why:
        bc.refusals.append((bc.path, "travel", {"to": bc.save.place_name(ev["to"]), "why": why}))
        return f"refused:travel:{why}"
    way = atlas.find(bc.save, bc.here, ev["to"], who=who, t_min=bc.now_min, method=by)
    if not way["ok"]:
        bc.refusals.append((bc.path, "travel", {"to": bc.save.place_name(ev["to"]), "why": way["why"], "to_id": ev["to"],
                                                **({"opens": way["opens"]} if way.get("opens") is not None else {})}))
        return f"refused:travel:{way['why']}"
    # MAPGEN G5b · a journey over long_trip_min is NOT refused: the turn accepts it and turn.run_long_trip runs it through the skipper (the
    # same code a player's "skip N days" uses) for exactly the journey's minutes, then the PC stands at the destination
    ev["_min"], ev["_legs"] = way["min"], way["legs"]
    return None


def claim(ev, bc):
    bc.claim("move", ev["who"], ev["to"])


def apply(ev, bc):
    ops = [("where", ev["who"], ev["to"])]
    if ev["who"] == "pc":
        from ... import atlas
        if "_min" not in ev:                           # ④ re-runs labels on their own: find the way again
            w = atlas.find(bc.save, bc.here, ev["to"], who="pc", t_min=bc.now_min, method=ev.get("by") or "walk")
            ev["_min"], ev["_legs"] = w["min"], w["legs"]
        ops.append(("travel", "pc", ev["to"], int(ev.get("_min") or 0), ev.get("by") or "walk", ev.get("_legs") or []))
    return ops


def narr(ev, bc):
    from ... import atlas
    m = ev.get("_min")
    return f"{bc.save.name(ev['who'])} ย้ายไปที่ {bc.save.place_name(ev['to'])}" + (f" ({atlas.dist_word(m)})" if m else "")
