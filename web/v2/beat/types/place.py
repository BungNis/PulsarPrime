"""`place` — the map itself changes in the story this turn (phase 6 · 6A.3-6A.4).

    new       a place met for the first time (an alley behind the bakery) — the machine makes it under where the PC
              stands (or under `parent`), and logs it for the author. The Narrator never names a new place on its own.
    discover  the PC finds a hidden way from here to `to` (a secret door the guard showed them)
    seize     `by` takes `to` (default here) — the owner changes for everything under it
    close · open · destroy   the state of `to` (default here)
    found     a new settlement/holding of `by` (new + owner)
    relocate  a place that moves (a ship, a walking castle — `mobile`) now sits under `parent`
    map       (SPACE3D S2 · armband cosmos only) `by` (pc or an NPC id) now holds a higher star map: name = "tier" or "tier:faction",
              about = how (bought · given by rank · stolen · hacked). Writes World/cosmos/overrides.json maps.
    far       (FARPLACE 12-29 · a story on the real Earth only) a real town or country named in the story that the map lacks: the name,
              nothing else. web/v2/farplace.py asks once after the turn where it lies; explained in the [FAR] note only.
"""
T = "place"
OPS = ("new", "discover", "seize", "close", "open", "destroy", "found", "relocate", "map")
ENGINE_OPS = ("far",)
PROMPT_LINE = ("the map changes this turn: new (a place first met — name, under here or parent; never name a place without it) · "
               "discover (the PC learns a hidden way from here to `to`) · seize (by = the new holder) · close/open/destroy "
               "(to, default here) · found (a new holding of by) · relocate (a mobile place `to` now lies under parent)")   # SPACE3D S7 · op map is explained only in the armband [MAPS] note (no cost to other worlds)
EXAMPLE = {"t": "place", "op": "new", "name": "ตรอกหลังร้านขนมปัง"}


def schema():
    return {"op": ("enum", list(OPS), ENGINE_OPS), "name": ("opt_text", 40), "to": ("opt_place",), "parent": ("opt_place",),
            "by": ("opt_text", 160), "about": ("opt_text", 160)}   # by: checked short only where it is used (seize/found)


def _name_taken(save, name, parent):
    return any((p or {}).get("name") == name and (p or {}).get("parent") == parent for p in save.places.values())


def _validate_map(ev, bc):
    """name = "tier" | "tier:faction" (faction = id or name) · by = the holder (default pc) · about = how it was obtained"""
    from ...cosmos import world as W, maptiers as MT
    if not W.enabled(bc.save.db):
        return "map: this world has no cosmos"
    tier, _, fac = str(ev.get("name") or "").partition(":")
    if not tier:
        return "map needs name = tier or tier:faction"
    ev["by"] = str(ev.get("by") or "pc")
    why = MT.check_grant(bc.save, tier.strip(), fac.strip() or None, ev["by"])
    if why:
        return "map: " + why
    if bc.claimed("map", f"{tier}:{fac}:{ev['by']}"):
        return "map: already given this turn"
    ev["to"] = bc.here
    return None


def atlas_name(save, pid) -> str:
    return str((save.places.get(pid) or {}).get("name") or "").strip()


def validate(ev, bc):
    from ... import atlas
    save, op = bc.save, ev["op"]
    if op == "map":
        return _validate_map(ev, bc)
    if op == "far":
        from ... import farplace as FAR
        ev["name"] = str(ev.get("name") or "").strip()
        if not ev["name"]:
            return "far needs name"
        if not FAR.enabled(save, bc.now_min):
            return "far: this world makes its own places"
        if bc.claimed("far", ev["name"]):
            return "far: already named this turn"
        return None
    if op in ("seize", "found") and len(str(ev.get("by") or "")) > 40:
        return "by: the holder's id or short name (≤ 40)"
    if op not in ("seize", "found"):
        ev.pop("by", None)                              # run c T15: a description in `by` sank a discover that has no use for it
    if op in ("new", "found"):
        if not ev.get("name"):
            return f"{op} needs name"
        parent = ev.get("parent") or bc.here
        if _name_taken(save, ev["name"], parent) or bc.claimed("place_name", f"{parent}/{ev['name']}"):
            return f"{parent} already holds a place called {ev['name']}"   # loc_afford: 46 twin names in 201 rooms
        twin = next((p for p in getattr(bc, "story_to", None) or () if atlas_name(save, p) == str(ev["name"]).strip()), None)
        if twin:                                        # PLOTFIX · live: a second หาดทรายคำ was built inside the plane
            return f"{ev['name']} is already on the map: {twin} — use a move there, never a new place"
        if op == "found" and not ev.get("by"):
            return "found needs by"
        return None
    to = ev.get("to") or (bc.here if op in ("seize", "close", "open", "destroy") else None)
    if not to:
        return f"{op} needs to"
    ev["to"] = to
    if op == "discover":
        # "a secret way INTO the town" names the town; the postern opens into its gatehouse — a hidden way to anywhere
        # inside `to` counts (6A live run b T15-16: discover → hollowford was refused, the postern leads to the gatehouse)
        hid = [e for e in atlas.edges(save).get(bc.here) or [] if e["hidden"] and to in atlas.chain(save, e["to"])]
        if not hid:
            return f"there is no hidden way from {bc.here} to {to} or anywhere inside it"
        k = atlas.known(save)
        if k is not None and all(e["rid"] in k["routes"] for e in hid):
            return "the PC already knows that way"
        return None
    if op == "seize":
        if not ev.get("by"):
            return "seize needs by"
        if atlas.owner_of(save, to) == ev["by"]:
            return f"{ev['by']} already holds {to}"
        return None
    if op == "relocate":
        if not (save.places.get(to) or {}).get("mobile"):
            return f"{to} is not a place that moves"
        if not ev.get("parent") or ev["parent"] == to or to in atlas.chain(save, ev["parent"]):
            return "relocate needs a parent outside the place itself"
        return None
    want = {"close": "closed", "open": "open", "destroy": "destroyed"}[op]
    cur = (save.places.get(to) or {}).get("state") or "open"
    if cur == want:
        return f"{to} is already {want}"
    if cur == "destroyed" and op == "open":
        return f"{to} is destroyed"
    return None


def claim(ev, bc):
    if ev["op"] == "map":
        t, _, f = str(ev.get("name") or "").partition(":")
        bc.claim("map", f"{t}:{f}:{ev.get('by')}", True)
    if ev["op"] == "far":
        bc.claim("far", ev["name"], True)
    if ev["op"] in ("new", "found"):
        bc.claim("place_name", f"{ev.get('parent') or bc.here}/{ev['name']}", True)


def apply(ev, bc):
    return [("place", dict(ev, here=bc.here))]


def narr(ev, bc):
    s, op = bc.save, ev["op"]
    if op == "far":
        return None                                     # nothing happened in the scene: the map learns of it after the turn
    if op in ("new", "found"):
        return f"พบสถานที่ใหม่: {ev['name']}"
    if op == "map":
        from ...cosmos import world as W, maptiers as MT
        t, _, f = str(ev.get("name") or "").partition(":")
        fid = MT.resolve_faction(W.ctx(s.db), f) if f.strip() else None
        who = "ผู้เล่น" if ev.get("by") in (None, "pc") else (s.actors.get(ev["by"]) or {}).get("name") or ev["by"]
        return f"{who}ได้{MT.summary_th({'tier': t.strip(), 'faction': fid}, W.ctx(s.db))}" + (f" ({ev['about']})" if ev.get("about") else "")
    to = s.place_name(ev.get("to") or bc.here)
    return {"discover": f"รู้ทางลับไป{to}แล้ว", "seize": f"{to}ตกเป็นของ{ev.get('by')}", "close": f"{to}ปิดแล้ว",
            "open": f"{to}เปิดแล้ว", "destroy": f"{to}ถูกทำลาย", "relocate": f"{to}ย้ายไปอยู่ที่{s.place_name(ev.get('parent'))}"}[op]
