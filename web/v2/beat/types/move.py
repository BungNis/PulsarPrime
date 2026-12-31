"""`move` — the PC (or someone going WITH the PC) goes to another known place this turn.

6A.2 · the machine finds the way (atlas.find): a place the PC has never heard of is not a destination; a way that is
shut now (the town gate after dark · a closed shop · a key the PC does not carry) is a refusal the beat is reshaped
around, like a purse too light to buy (4.4). The minutes are the machine's — the clock moves by them at ④."""
T = "move"
NO_ROAD = ("no_way", "hidden")          # nothing the traveller could walk (a shut gate is another matter)
PROMPT_LINE = ("the PC goes to another known place this turn (the scene moves with them; the machine works out the way "
               "and how long it takes — far places cost hours); list each companion who goes along as their own move to "
               "the same place · by = how (walk default)")
EXAMPLE = {"t": "move", "who": "pc", "to": "market"}


def _methods():
    from ... import atlas
    return list(atlas.table()["methods"])


RIDES = ("ship", "fly", "spaceship", "shuttle", "sail")


def schema():
    # MAPGEN G5.2 · a 3rd element marks the enum as open to the cosmos' ways (jump/flight/orbit) in a cosmos campaign only; the list the
    # Auditor is shown (spec[1]) is unchanged, so a campaign without a cosmos sees and validates exactly what it did
    return {"who": ("actor",), "to": ("place",), "by": ("opt_enum", _methods(), "cosmos_methods")}


def _ride(ev, bc):
    """SHIPPLAY 12-27 · (ship, room) when this way is made by the PC's own ship: room = where the PC stays aboard (the plan's pc_at),
    None when they step out at the other end. (None, None) = an ordinary way."""
    from ... import atlas
    ship = atlas.ship_goes(bc.save, bc.here, ev["to"])
    if not ship:
        return None, None
    at = getattr(bc, "pc_at", None)
    return ship, (at if at and ship in atlas.chain(bc.save, at) else None)


def fix(ev):
    """TRUEHEART 12-27 · by:"ship" / "fly": the planner's own word for the ride, not a way in the table. Set aside here (the trip was refused
    for the word alone); validate turns it into the ride this world has."""
    if ev.get("by") and str(ev["by"]) in RIDES:
        ev["_ride_word"], ev["by"] = str(ev["by"]), None


def validate(ev, bc):
    if ev.pop("_ride_word", None):
        from ... import atlas as _at
        ways = _at.table(bc.save.db)["methods"]
        ev["by"] = "flight" if "flight" in ways else "boat"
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
        if _ride(ev, bc)[1]:
            ev["_aboard"] = True                         # the ship carries them: they stay in their room, like the PC
        return None
    if ev["to"] in (getattr(bc, "story_to", None) or ()):        # PLOTFIX · where this turn's event leaves its people: the event
        ev["_min"], ev["_legs"], ev["_story"] = 1, [], True      # carries them, whatever the map says of roads (live: an 18-minute walk
        return None                                              # drawn from the plane to the beach, a beach nobody had heard of)
    story = getattr(bc, "story_who", None) is not None
    if not atlas.pc_knows_place(bc.save, ev["to"]) and not (
            story and atlas.find(bc.save, bc.here, ev["to"], who=who, t_min=bc.now_min).get("why") in NO_ROAD) and (
            ev["to"] not in [q for q, _m in atlas.unexplored(bc.save, bc.here, bc.now_min)]):
        return f"the PC does not know of {ev['to']} — a place is a destination once heard of"
    by = ev.get("by") or "walk"
    why = atlas.can_use(bc.save, who, by)
    if why:
        bc.refusals.append((bc.path, "travel", {"to": bc.save.place_name(ev["to"]), "why": why}))
        return f"refused:travel:{why}"
    way = atlas.find(bc.save, bc.here, ev["to"], who=who, t_min=bc.now_min, method=by)
    if not way["ok"] and way["why"] in NO_ROAD and story:
        ev["_min"], ev["_legs"], ev["_story"] = 1, [], True      # PLOTFIX 12-26 · a wreck has no road out: the event itself carries them
        return None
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
    ship, room = _ride(ev, bc) if ev["who"] == "pc" else (None, None)
    if ev.get("_aboard"):
        return []
    ops = [("where", ev["who"], ev["to"])]
    if ship:                                             # the ship itself now lies there, with everyone inside it
        ops = [("place", {"t": "place", "op": "relocate", "to": ship, "parent": ev["to"], "here": bc.here})] \
            + (ops if not room else [("where", "pc", room)] if room != bc.here else [])
    if ev.get("_story") and not room:
        ops += [("where", a, ev["to"]) for a in getattr(bc, "story_who", None) or [] if a in bc.present and not bc.claimed("move", a)]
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
