"""MAPGEN G5.4 · touched -> a real place, ONCE (World/places/<id>/place.json), then locked. The only writer of generated places.

    materialize.rumour(save, ref)                  what a rumour may say of a place (name, about) - from the SAME builders the card uses,
                                                   so the place found on arrival is the one that was talked about
    materialize.touch(save, ref, how="been", turn) the system / body / seat settlement becomes a real place card (idempotent: an existing
                                                   card is returned untouched, an author-edited card is never overwritten); the PC's fog
                                                   (Actors/pc/map_known.json) learns it as `how` (been | heard) and nothing more
    materialize.town_places(save, town_pid)        the town's districts (+ the routes between them), written once under the town place

ref = {"sys": i} | {"sys": i, "body": "p3"}.  Ids: `cs<i>` system · `cs<i>_<body>` body/moon/"orbit" station · `<body place>_t` the seat settlement.
A system place is `links: "routes"` and gets NO route to its bodies' neighbours: bodies are reached by journey.py (flight / orbit minutes),
never by the "siblings are near" rule (the placecheck finding celestial_siblings).  Nothing here is a place name: names come from the seed.
"""
from .. import atlas
from . import world as W

TIER_TH = {"none": "ไม่มีผู้อยู่", "checkpoint": "ด่านกลางทาง", "mine_lab": "เหมือง/ห้องทดลอง", "colony": "อาณานิคม", "city": "นคร", "centre": "ศูนย์กลาง"}
ROLE_TH = {"world": "เมือง", "dome": "เมืองในโดม", "cloud": "เมืองลอยฟ้า", "station": "สถานี", "mine": "ฐานเหมือง"}
BODY_LAYER = {"planet": "ดาวเคราะห์", "moon": "ดวงจันทร์"}
TOWN_POP = {"min": 5000}


def _find_body(sysd, bid):
    for b in sysd["bodies"]:
        if b["id"] == bid:
            return b, None
        for m in b.get("moons") or []:
            if m.get("id") == bid:
                return m, b
    return None, None


def system_card(c, i: int) -> dict:
    sysd = c.system(i)
    sc = __import__("web.v2.cosmos.civ", fromlist=["civ"]).system_civ(c.cg, i)
    gs = c.g.system(i)
    bits = [f"ระบบดาว {gs.get('star_th') or ''}".strip()]
    if sc["owner_name"]:
        bits.append(f"อยู่ในเขต{sc['owner_name'].replace('เขต', '', 1)}")
    bits.append(TIER_TH.get(sc["tier"], sc["tier"]))
    if sc["status"]:
        bits.append("ร้าง")
    bits.append(f"{len([b for b in sysd['bodies'] if b.get('type') == 'planet'])} ดาวเคราะห์")
    return {"id": W.sys_pid(i), "name": c.name_of(i), "layer_name": "ระบบดาว", "links": "routes", "src": "cosmos",
            "about": " · ".join(x for x in bits if x), "can": ["walk"], "tags": ["system"],
            "cosmos": {"layer": "system", "sys": int(i), "tier": sc["tier"], "star": gs.get("star"), "edge_au": sysd["edge_au"]}}


def body_card(c, i: int, bid: str) -> dict | None:
    sysd = c.system(i)
    if bid == "anchor":                                          # COSMOSVAR B2 · the station at the system's jump point
        from . import anchor as AN
        return AN.card(c, i) if AN.station_sys(c, i) else None
    if bid == "orbit":                                           # the seat of a system whose people live in orbit (no world to stand on)
        from . import civ
        sc = civ.system_civ(c.cg, i)
        return {"id": W.body_pid(i, "orbit"), "name": "สถานี" + c.name_of(i), "parent": W.sys_pid(i), "layer_name": "สถานีกลาง", "src": "cosmos",
                "about": f"สถานีอวกาศของ{c.name_of(i)} · {TIER_TH.get(sc['tier'], sc['tier'])}", "can": ["walk", "talk", "eat", "sleep", "trade"], "tags": ["station"],
                "cosmos": {"layer": "station", "sys": int(i), "body": "orbit", "au": 0.0, "gravity_g": 0.0}}
    b, parent = _find_body(sysd, bid)
    if b is None:
        return None
    moon = parent is not None
    if moon:
        name = b.get("name") or f"{parent.get('name') or parent['id']} ดวงจันทร์ {bid}"
        au = float(parent.get("au") or 0.0)
        bits = [BODY_LAYER["moon"], b.get("kind") or ""]
        grav = float(b.get("gravity_g") or 0.1)
    else:
        name = b.get("name") or bid
        au = float(b.get("au") or 0.0)
        bits = [BODY_LAYER["planet"], b.get("kind") or "", f"แรงโน้มถ่วง {b.get('gravity_g', '?')} g", f"อากาศ {b.get('atmosphere', '?')}"]
        grav = float(b.get("gravity_g") or 1.0)
    return {"id": W.body_pid(i, bid), "name": name, "parent": W.body_pid(i, parent["id"]) if moon else W.sys_pid(i),
            "layer_name": BODY_LAYER["moon" if moon else "planet"], "src": "cosmos", "about": " · ".join(x for x in bits if x),
            "can": ["walk"], "tags": ["moon" if moon else "planet"],
            "cosmos": {"layer": "moon" if moon else "body", "sys": int(i), "body": bid, "au": round(au, 4), "gravity_g": grav,
                       "habitable": bool(b.get("habitable")), "kind": b.get("kind")}}


def seat_of(c, i: int):
    """(body id, role, pop) of the system's people, or None."""
    from . import civ
    sysd = c.system(i)
    sc = civ.system_civ(c.cg, i)
    bc = civ.bodies_civ(c.cg, sysd, sc)
    if not bc.get("seat") or not bc.get("bodies"):
        return None
    b = bc["bodies"][0]
    if not b.get("pop") or b["pop"] < TOWN_POP["min"] or b.get("id") in (None, "asteroid_belt"):
        return None
    return b["id"], b["role"], float(b["pop"])


def settlement_card(c, i: int, bid: str, role: str, pop: float) -> dict:
    from . import settle
    tid = "interstellar_port"
    T = settle.template(tid)
    lo, hi = T["population_range"]
    pop = int(max(lo, min(hi, pop)))
    era = c.rules.get("tech") if c.rules.get("tech") in settle.ERA_ORDER else "interstellar"
    pid = W.body_pid(i, bid) + "_t"
    tn = settle.make(c.seed, tid, pop, era, id=pid, cityform=bool(c.rules.get("cityform")))        # CF2: new worlds only
    return {"id": pid, "name": tn.name, "parent": W.body_pid(i, bid), "layer_name": ROLE_TH.get(role, "เมือง"), "links": "routes", "src": "cosmos",
            "about": f"{T['th']} ประชากรราว {pop:,} คน", "can": ["walk", "talk", "eat", "sleep", "trade"], "tags": ["town", tid],
            "cosmos": {"layer": "town", "sys": int(i), "body": bid, "template": tid, "pop": pop, "era": tn.era, "culture": tn.cid}}


def rumour(save, ref: dict) -> dict | None:
    """What an NPC may say of a place nobody has been to: the generator's own name + about (the very builders touch() writes)."""
    c = W.ctx(save.db)
    i = int(ref["sys"])
    if not 0 <= i < c.g.n:
        return None
    card = body_card(c, i, ref["body"]) if ref.get("body") else system_card(c, i)
    if not card:
        return None
    return {"ref": dict(ref), "pid": card["id"], "name": card["name"], "about": card["about"]}


def _lock(save, pid, how, turn, by):
    o = W.overrides(save.db)
    if pid not in o["touched"]:
        o["touched"][pid] = {"how": how, "turn": int(turn), "by": by}
        W.write_overrides(save.db, o)


def touch(save, ref, how: str = "been", turn: int = 0, by: str = "journey", t_min: int = 0):
    """→ the place card (as stored). `how` is all the fog learns: been | heard. Never overwrites an existing card."""
    if isinstance(ref, str):
        ref = W.ref_of_id(ref)
    if not ref or not W.enabled(save.db):
        return None
    c = W.ctx(save.db)
    i = int(ref["sys"])
    if not 0 <= i < c.g.n:
        return None
    pid = W.pid_of_ref(ref)
    from . import pinaddr as PA
    hand = PA.alias(save.db).get(pid)                          # STARTPIN · this world IS a place the author made: no second card
    if hand in save.places:
        atlas.learn(save, place=hand, how=how, t_min=t_min)
        return save.places[hand]
    if pid in save.places:
        if ref.get("body"):
            site_places(save, pid, turn, by, t_min)           # PLANET P7 · a body touched again (the PC is there / looks it up): sites a newly held map shows join once
        return save.places[pid]
    chain = []
    if ref.get("body"):
        card = body_card(c, i, ref["body"])
        if card is None:
            return None
        if card["parent"] not in save.places:
            touch(save, W.ref_of_id(card["parent"]), "heard", turn, by, t_min)
        chain.append(card)
    else:
        chain.append(system_card(c, i))
    for card in chain:
        if card["id"] in save.places:
            continue
        card = dict(card, locked=True, born_turn=int(turn))
        atlas.save_place(save, card)
        _lock(save, card["id"], how, turn, by)
        atlas.learn(save, place=card["id"], how=how, t_min=t_min)
    if ref.get("body"):
        seat = seat_of(c, i)
        if seat and seat[0] == ref["body"]:                         # the world's people live here: their settlement is a place too
            sc = settlement_card(c, i, seat[0], seat[1], seat[2])
            if sc["id"] not in save.places:
                atlas.save_place(save, dict(sc, locked=True, born_turn=int(turn)))
                _lock(save, sc["id"], "heard", turn, by)
                atlas.learn(save, place=sc["id"], how="heard", t_min=t_min)
        site_places(save, pid, turn, by, t_min)               # PLANET P7
    return save.places.get(pid)


def site_places(save, body_pid: str, turn: int = 0, by: str = "journey", t_min: int = 0) -> list:
    """PLANET P7 · an ARMBAND world's ground: the sites the PC's held maps show (settlements, ports, mines, bases - never a restricted one) become child places of the body, ONCE
    (`srf_<pid>_<site>`, cosmos {layer: site, body, cell, t}); the body card becomes `links: routes` so two of them are connected by journey._ground_leg (planet.route minutes), not by the
    tree edge. Idempotent (an existing card is never touched), deterministic, <= 40 per body. No effect on a disc world, a body without a ground, or a hand-made / pinned body card.
    A place the story invents later is still the Q17 rule (a plot found and locked). -> [new place ids]"""
    try:
        from . import planet as PL
        c = W.ctx(save.db)
        if not PL.enabled(c) or PL.parse_pid(body_pid) is None:
            return []
        body = save.places.get(body_pid) or {}
        if body.get("src") != "cosmos" or (body.get("cosmos") or {}).get("layer") not in ("body", "moon"):
            return []
        cards = PL.site_cards(save, body_pid)
    except Exception:
        return []
    if not cards:
        return []
    if body.get("links") != "routes":
        atlas.save_place(save, dict(body, links="routes"))
    new = [x for x in cards if x["id"] not in save.places]
    if not new:
        return []
    o = W.overrides(save.db)
    for card in new:
        atlas.save_place(save, dict(card, locked=True, born_turn=int(turn)))
        o["touched"].setdefault(card["id"], {"how": "heard", "turn": int(turn), "by": by})
        atlas.learn(save, place=card["id"], how="heard", t_min=t_min)
    W.write_overrides(save.db, o)
    return [x["id"] for x in new]


def add_route(save, a: str, b: str, minutes: int, way: str = "road"):
    """One road between two places (written once, by id)."""
    from ..scene import write
    from pathlib import Path
    rid = "~".join(sorted((a, b)))
    cur = atlas.routes(save.db)
    if any(atlas.route_id(r) == rid for r in cur):
        return
    write(Path(save.db) / "World" / "routes.json", {"routes": cur + [{"id": rid, "a": a, "b": b, "minutes": int(minutes), "way": way}]})
    atlas._GRAPH.pop(str(save.db), None)


_TOWNS = {}            # (db, place, recipe, seed) -> settle.Town · a big town takes seconds to lay out; play and the map share this one


def town_of(save, town_pid):
    """The settle.Town of a materialized town place (the recipe in its card - same inputs, same town). Kept in memory (last 3)."""
    from . import settle
    p = save.places.get(town_pid) or {}
    cs = p.get("cosmos") or {}
    g = p.get("gen") or {}
    tpl, pop, era, cid = cs.get("template") or g.get("template"), cs.get("pop") or g.get("pop"), cs.get("era") or g.get("era"), cs.get("culture") or g.get("culture")
    if not (tpl and pop and era):
        return None
    cf = bool((W.rules(save.db) or {}).get("cityform"))                     # CF2: streets by phases, new worlds only - part of the key: the same recipe draws another town
    key = (str(save.db), town_pid, repr(sorted((cs | g).items(), key=str)), p.get("name"), W.seed(save.db), cf)
    if key not in _TOWNS:
        c = W.ctx(save.db)
        tn = settle.make(c.seed, tpl, int(pop), era, id=town_pid, name=p.get("name"), culture_id=cid, cityform=cf)
        if len(_TOWNS) >= 3:
            _TOWNS.pop(next(iter(_TOWNS)))
        _TOWNS[key] = tn
    return _TOWNS[key]


def town_places(save, town_pid) -> list:
    """The town's district places, written once (an existing card is kept). → [place id]. (G6 draws them; here they are the plots
    that born-during-play and the PC can be sent to.)"""
    tn = town_of(save, town_pid)
    if tn is None:
        return []
    out = tn.places("town")
    ids = []
    for card in out["places"]:
        if card["id"] == town_pid:
            continue
        ids.append(card["id"])
        if card["id"] not in save.places:
            atlas.save_place(save, dict(card, parent=town_pid, locked=True))
    have = {atlas.route_id(r) for r in atlas.routes(save.db)}
    new = [r for r in out["routes"] if (r.get("id") or "~".join(sorted((r["a"], r["b"])))) not in have
           and r["a"] in save.places and r["b"] in save.places]
    if new:
        from ..scene import write
        from pathlib import Path
        write(Path(save.db) / "World" / "routes.json", {"routes": atlas.routes(save.db) + new})
        atlas._GRAPH.pop(str(save.db), None)
    return ids
