"""v2 phase 6 · 6A — the map: what is inside what, which way leads where and how long it takes, who holds it, and what
the PC knows of it (docs/plans/v2 เฟส 6 · โลก 6A).

    World/places/<id>/place.json   {id, name, parent, layer_name, about, alias[], can[], tags[], looks{}, area, env{},
                                    hours[open,close], owner{actual, claims[], status, history[]}, state, mobile}
    World/places/<id>.json         the same card in the older flat form (phases 0-5 saves) — still read
    World/routes.json              {"routes": [{id, a, b, dist | km | minutes, way, oneway, hidden, known_by[], cond{}}]}
    data/world/travel.json         distance classes → km · ways of travel → km/h · World/rules/travel.json overrides
    Actors/pc/map_known.json       {"places": {id: {"how": been|heard, "t_min"}}, "routes": [route id]} — the fog

The map keeps CONNECTIONS, not shapes: the picture on screen is drawn from the tree and the routes and never
feeds back into a number (6A.6). A child inherits its parent's area words, environment and owner LIVE — read up
the tree when asked, never copied down, so a border that moves is true for every room under it at once (6A.4).

The graph a journey walks: every route · every parent ↔ child (stepping into a building) · and, by default,
siblings under one parent are "near" each other (a world need not draw every street). A place with no parent
(the older flat saves) joins nothing implicitly — its `near` list is its routes, exactly as before. A parent marked
`links: "routes"` (a region of towns, a sea of islands) is a container only: its children meet by roads alone.
⭐ No place name or id is written in this file (the loc_afford rule): every place comes from the save.
"""
import hashlib
import heapq
import json
import math
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "world"
STATES = ("open", "closed", "destroyed")


# ── the rule book ───────────────────────────────────────────────────────────────────────────────
def table(db=None) -> dict:
    t = json.loads((DATA / "travel.json").read_text(encoding="utf-8"))
    if db is not None:
        # 8B (10-04) · merged key by key like rulebook.get — it replaced whole top-level keys, so a world adding ONE way
        # of travel (methods.griffin, the Wingman's /เดินทาง) wiped walk/horse/cart/boat · `_src` is bookkeeping
        # FB8 12-08 · shape guard: a list-shaped "methods" (the proposal form) lands as the {id: row} table first
        from .rulebook import _merge, shaped
        over = read(Path(db) / "World" / "rules" / "travel.json", {}) or {}
        t = _merge(t, {k: shaped("travel", k, v) for k, v in over.items() if k not in ("schema", "_src")})
    # MAPGEN G5 · the cosmos' ways of travel (jump/flight/orbit, flagged "cosmos") exist only in a campaign that has World/cosmos/rules.json;
    # anywhere else (and with no db: the Auditor's enum) the table is exactly what it was before
    if db is None or not (Path(db) / "World" / "cosmos" / "rules.json").is_file():
        t["methods"] = {k: v for k, v in t["methods"].items() if not (isinstance(v, dict) and v.get("cosmos"))}
    return t


# ── places ──────────────────────────────────────────────────────────────────────────────────────
# MAPGEN G4 item 6 · MAPSCALE M3 — load_places is keyed by each card file's stat (mtime_ns, size, inode): an unchanged file is not
# re-parsed, a changed/added/removed one is seen on the very next call. Callers get FRESH objects every call (pickled copy),
# never a shared dict — Save.places is mutated in place by save_place and others.
_PLACE_CACHE = {}          # str(db) -> {str(fp): ((mtime_ns, size, ino), pickle bytes | None)}


def _card_stat(fp):
    try:
        st = fp.stat()
        return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return None


def load_places(db) -> dict:
    """{id: card} from both forms — the folder form wins when one id has both (a save mid-move)."""
    import pickle
    root = Path(db) / "World" / "places"
    out = {}
    if not root.is_dir():
        return out
    cache = _PLACE_CACHE.setdefault(str(db), {})
    live = set()
    for fp in list(sorted(root.glob("*.json"))) + list(sorted(root.glob("*/place.json"))):
        key = str(fp)
        live.add(key)
        stamp = _card_stat(fp)
        hit = cache.get(key)
        if hit is not None and stamp is not None and hit[0] == stamp:
            p = pickle.loads(hit[1]) if hit[1] is not None else None
        else:
            p = read(fp)                                  # may raise SaveError exactly as before — nothing cached then
            if stamp is not None:
                cache[key] = (stamp, pickle.dumps(p, 5) if isinstance(p, dict) else None)
        if not isinstance(p, dict) or not p.get("id"):
            continue                  # a card with no id is no place (K6: an undo once left {"schema", "env": {}}) — never a dead turn
        out[p["id"]] = p
    for gone in [k for k in cache if k not in live]:
        del cache[gone]
    return out


def place_fp(db, pid: str) -> Path:
    """Where a place card is written: its own folder (6A.1 — one room one folder); a place still in the flat form
    stays flat, so an older save is never half-moved."""
    flat = Path(db) / "World" / "places" / f"{pid}.json"
    return flat if flat.exists() else Path(db) / "World" / "places" / pid / "place.json"


def save_place(save, p: dict):
    pinned = "_pin" in p                                  # STARTPIN · the address lives in pins.json, never in the author's card
    if pinned:
        from .cosmos import pinaddr
        p = pinaddr.strip(p)
    write(place_fp(save.db, p["id"]), p)
    save.places[p["id"]] = read(place_fp(save.db, p["id"]))
    if pinned:
        pinaddr.attach(save, only=p["id"])
    _GRAPH.pop(str(save.db), None)


def chain(save, pid: str) -> list:
    """[pid, parent, grandparent, …] — stops at a loop or a missing parent."""
    out, seen = [], set()
    while pid and pid in save.places and pid not in seen:
        out.append(pid)
        seen.add(pid)
        pid = (save.places[pid] or {}).get("parent")
    return out


def own_ship(save, here: str, who: str = PC):
    """SHIPPLAY 12-27 · the moving place (`mobile`) `who` owns and `here` is inside of — None when there is none."""
    return next((q for q in chain(save, here) if (save.places.get(q) or {}).get("mobile") and owner_of(save, q) == who), None)


def ship_goes(save, here: str, to: str):
    """From inside one's own ship to `to`: the ship's id when the ship itself makes the way (all aboard go along) · None when one walks —
    another room of the ship, the dock it lies at, or somewhere on that dock's own ground within a short walk."""
    ship = own_ship(save, here)
    if not ship or to not in save.places or to in chain(save, here) or ship in chain(save, to):
        return None
    dock = (save.places.get(ship) or {}).get("parent")
    if dock and dock in chain(save, to):
        w = find(save, dock, to, _free=True)
        if w["ok"] and int(w["min"]) <= int(table(save.db)["in_turn_max_min"]):
            return None
    return ship


def children(save, pid) -> list:
    return [q for q, p in save.places.items() if (p or {}).get("parent") == pid]


def path_words(save, pid: str) -> str:
    """'region › town › inn' — the v1 `A › B › C` read off the tree."""
    return " › ".join(save.place_name(q) for q in reversed(chain(save, pid)))


def inherit(save, pid: str, key: str):
    """The first value up the tree (the place's own first). `env` merges, the nearer one winning per key."""
    if key == "env":
        out = {}
        for q in reversed(chain(save, pid)):
            out.update((save.places.get(q) or {}).get("env") or {})
        return out
    for q in chain(save, pid):
        v = (save.places.get(q) or {}).get(key)
        if v and (key != "owner" or (isinstance(v, dict) and v.get("actual"))):
            return v
    return None


def owner_of(save, pid: str):
    """The live owner: the nearest place up the tree that names one (a seized town takes every room with it)."""
    o = inherit(save, pid, "owner")
    return (o or {}).get("actual") if isinstance(o, dict) else None


def state_of(save, pid: str) -> str:
    """A destroyed or closed place shuts what is inside it too."""
    for q in chain(save, pid):
        s = (save.places.get(q) or {}).get("state") or "open"
        if s != "open":
            return s
    return "open"


# ── routes → the graph ─────────────────────────────────────────────────────────────────────────
_GRAPH = {}


def routes(db) -> list:
    return list((read(Path(db) / "World" / "routes.json", {}) or {}).get("routes") or [])


def route_id(r: dict) -> str:
    return r.get("id") or "~".join(sorted((r["a"], r["b"])))


def _walk_min(km, t) -> int:
    return max(1, math.ceil(float(km) / float(t["methods"]["walk"]["kmh"]) * 60))


def edges(save) -> dict:
    """{place: [edge]} · edge = {to, km | minutes, way, rid, hidden, known_by, cond, implicit}. Built once per save
    folder and map version (a place or route written drops it)."""
    key = str(save.db)
    stamp = (tuple((q, (p or {}).get("parent"), tuple((p or {}).get("near") or ()), (p or {}).get("state"), (p or {}).get("links"))
                   for q, p in sorted(save.places.items())), _routes_stamp(save.db))
    hit = _GRAPH.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    t = table(save.db)
    g = {p: [] for p in save.places}

    def add(a, b, e):
        if a in g and b in g and a != b:
            g[a].append(dict(e, to=b))

    seen = set()
    for r in routes(save.db):
        if r.get("a") not in g or r.get("b") not in g:
            continue
        km = r.get("km", t["dist_km"].get(r.get("dist") or "near"))
        e = {"km": km, "minutes": r.get("minutes"), "way": r.get("way") or t["default_way"], "rid": route_id(r),
             "hidden": bool(r.get("hidden")), "known_by": list(r.get("known_by") or []), "cond": dict(r.get("cond") or {}),
             "dist": r.get("dist"), "implicit": False}
        add(r["a"], r["b"], e)
        if not r.get("oneway"):
            add(r["b"], r["a"], e)
        seen.add(frozenset((r["a"], r["b"])))
    for pid, p in save.places.items():                 # the older flat saves: `near` IS the route list
        for q in (p or {}).get("near") or []:
            if q in g and frozenset((pid, q)) not in seen:
                e = {"km": t["dist_km"]["adjacent"], "minutes": None, "way": t["default_way"], "rid": "~".join(sorted((pid, q))),
                     "hidden": False, "known_by": [], "cond": {}, "dist": "adjacent", "implicit": True}
                add(pid, q, e)
                add(q, pid, e)
                seen.add(frozenset((pid, q)))
    te, se = t["tree_edge"], t["sibling_edge"]
    only_routes = {q for q, p in save.places.items() if (p or {}).get("links") == "routes"}   # a region of towns: its
    for pid, p in save.places.items():                                                       # children join by roads
        par = (p or {}).get("parent")
        if par in g and par not in only_routes and frozenset((pid, par)) not in seen:
            e = {"km": t["dist_km"][te["dist"]], "minutes": None, "way": te["way"], "rid": f"{par}>{pid}", "hidden": False,
                 "known_by": [], "cond": {}, "dist": te["dist"], "implicit": True}
            add(pid, par, e)
            add(par, pid, e)
            seen.add(frozenset((pid, par)))
    if t.get("siblings_near"):
        kids = {}
        for pid, p in save.places.items():
            if (p or {}).get("parent") in g and p["parent"] not in only_routes:
                kids.setdefault(p["parent"], []).append(pid)
        for par, ks in kids.items():
            for i, a in enumerate(sorted(ks)):
                for b in sorted(ks)[i + 1:]:
                    if frozenset((a, b)) in seen:
                        continue
                    e = {"km": t["dist_km"][se["dist"]], "minutes": None, "way": se["way"], "rid": "~".join((a, b)),
                         "hidden": False, "known_by": [], "cond": {}, "dist": se["dist"], "implicit": True}
                    add(a, b, e)
                    add(b, a, e)
    _GRAPH[key] = (stamp, g)
    return g


def _routes_stamp(db):
    fp = Path(db) / "World" / "routes.json"
    try:
        st = fp.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


# ── what a traveller may use ────────────────────────────────────────────────────────────────────
def map_known_fp(db) -> Path:
    return Path(db) / "Actors" / PC / "map_known.json"


def known(save) -> dict | None:
    """The PC's fog: {"places": {...}, "routes": [...]} — None on a save with no fog file (every place known: the
    older saves, and a world whose author drew no fog)."""
    d = read(map_known_fp(save.db))
    if d is None:
        return None
    return {"places": dict(d.get("places") or {}), "routes": list(d.get("routes") or [])}


def pc_knows_place(save, pid: str) -> bool:
    k = known(save)
    return k is None or pid in k["places"]


def learn(save, *, place=None, how="heard", route=None, t_min=0) -> bool:
    """The PC comes to know a place (been > heard: 'been' is never lowered) or a hidden route. → changed?"""
    k = known(save)
    if k is None:
        return False
    changed = False
    if place and place in save.places:
        cur = (k["places"].get(place) or {}).get("how")
        if cur != "been" and cur != how:
            k["places"][place] = {"how": how, "t_min": int(t_min)}
            changed = True
    if route and route not in k["routes"]:
        k["routes"].append(route)
        changed = True
    if changed:
        write(map_known_fp(save.db), k)
    return changed


def _tags_carried(save, who: str) -> set:
    from . import items as I
    if not I.has_box(save.db, who):
        return set()
    cat = I.catalog(save.db)
    rows = (read(I.box_fp(save.db, who), {}) or {}).get("rows") or []
    out = set()
    for r in rows:
        if r.get("at") == "stock":
            continue
        out |= set((cat.get(I.kind_of(r["k"])) or {}).get("tags") or [])
    return out


def edge_ok(save, e: dict, who: str, t_min: int, tags=None) -> str | None:
    """→ None when `who` may take this edge at minute t_min, else why not."""
    if e["hidden"]:
        if who == PC:
            k = known(save)
            if k is not None and e["rid"] not in k["routes"]:
                return "hidden"
        elif who not in e["known_by"]:
            return "hidden"
    st = state_of(save, e["to"])
    if st != "open":
        return st
    c = e["cond"]
    if c.get("open") and t_min is not None:
        m = int(t_min) % 1440
        a, b = int(c["open"][0]), int(c["open"][1])
        if not (a <= m < b if a <= b else (m >= a or m < b)):
            return "shut_now"
    if c.get("needs_tag") and c["needs_tag"] not in (tags if tags is not None else _tags_carried(save, who)):
        return "needs:" + c["needs_tag"]
    if c.get("only") and who not in c["only"]:
        return "not_allowed"
    return None


def leg_min(e: dict, method: str, t: dict) -> tuple:
    """(minutes, the way actually used) — a horse is led through a door: a leg the method cannot take is walked."""
    m = t["methods"].get(method) or t["methods"]["walk"]
    use = method if e["way"] in (m.get("on") or []) else "walk"
    if e.get("minutes"):
        base = int(e["minutes"])
        return max(1, math.ceil(base * t["methods"]["walk"]["kmh"] / t["methods"][use]["kmh"])), use
    return max(1, math.ceil(float(e["km"]) / float(t["methods"][use]["kmh"]) * 60)), use


def can_use(save, who: str, method: str) -> str | None:
    t = table(save.db)
    m = t["methods"].get(method)
    if m is None:
        return "unknown_method"
    if m.get("needs_tag") and m["needs_tag"] not in _tags_carried(save, who):
        return "needs:" + m["needs_tag"]
    if m.get("needs_ship"):                              # MAPGEN G5.2 · the cosmos' ways need a ship: the PC's own, or an NPC's granted/crew one
        from .cosmos import journey as _jr
        if _jr._ship_for(save, who) is None:
            return "needs:ยาน"
    return None


def find(save, frm: str, to: str, *, who: str = PC, t_min: int = 0, method: str = "walk", _free: bool = False) -> dict:
    """The quickest way from → to (Dijkstra; each leg checked at the minute the traveller reaches it — a gate that
    shuts at 20:00 is shut to someone who gets there at 20:10). → {"ok", "min", "legs": [[a, b, min, way, rid]],
    "why"}. Hidden routes only for who knows them; the rest of the map is the machine's, not the traveller's."""
    if frm == to:
        return {"ok": True, "min": 0, "legs": [], "why": ""}
    if frm not in save.places or to not in save.places:
        # MAPSCALE M2 · a child of a declared `bulk` that is looked at for the first time is born from the seed now (written once);
        # a place that is no bulk child falls through to the old answer unchanged
        from . import bulk as _bulk
        for q in (frm, to):
            if q not in save.places:
                _bulk.touch(save, q)
        if frm not in save.places or to not in save.places:
            # MAPGEN G5.7 · a name the generator has (the character knows it → a real place and a way; does not → "don't know the way")
            from .cosmos import world as _cw
            if _cw.enabled(save.db) and frm in save.places and isinstance(to, str):
                from .cosmos import journey as _jr
                r = _jr.resolve_missing(save, frm, to, who=who, t_min=t_min, method=method, _free=_free)
                if r is not None:
                    return r
            return {"ok": False, "min": 0, "legs": [], "why": "unknown_place"}
    t = table(save.db)
    g = edges(save)
    tags = _tags_carried(save, who)
    best = {frm: 0}
    prev = {}
    blocked = set()
    heap = [(0, frm)]
    while heap:
        d, p = heapq.heappop(heap)
        if p == to:
            break
        if d > best.get(p, 1 << 60):
            continue
        for e in g.get(p) or []:
            why = edge_ok(save, e, who, t_min + d, tags)
            if _free and why and why != "hidden":        # the why-finder: the way as if every gate were open
                why = None
            if why:
                blocked.add(why)
                continue
            m, use = leg_min(e, method, t)
            nd = d + m
            if nd < best.get(e["to"], 1 << 60):
                best[e["to"]] = nd
                prev[e["to"]] = (p, m, use, e["rid"])
                heapq.heappush(heap, (nd, e["to"]))
    if to not in best:
        # MAPGEN G5.1 · no way on the map: between two ranges (planet / station / system) of a cosmos world the journey is the engine's own
        from .cosmos import world as _cw
        if _cw.enabled(save.db):
            from .cosmos import journey as _jr
            jr = _jr.find(save, frm, to, who=who, t_min=t_min, method=method, _free=_free)
            if jr is not None:
                return jr
        if _free:
            return {"ok": False, "min": 0, "legs": [], "why": "hidden" if "hidden" in blocked else "no_way"}
        # why: the quickest way with every gate open, and the first leg of it that is shut when the traveller gets there
        free = find(save, frm, to, who=who, t_min=t_min, method=method, _free=True)
        if not free["ok"]:
            return free
        at = t_min
        for a, b, m, _use, rid in free["legs"]:
            e = next(x for x in g[a] if x["to"] == b and x["rid"] == rid)
            w = edge_ok(save, e, who, at, tags)
            if w:
                op = (e.get("cond") or {}).get("open") if w == "shut_now" else None    # desync fix · when it opens again
                return {"ok": False, "min": 0, "legs": [], "why": w, "at": b, **({"opens": int(op[0])} if op else {})}
            at += m
        return {"ok": False, "min": 0, "legs": [], "why": "no_way"}
    legs, q = [], to
    while q != frm:
        p, m, use, rid = prev[q]
        legs.append([p, q, m, use, rid])
        q = p
    return {"ok": True, "min": best[to], "legs": list(reversed(legs)), "why": ""}


def reach(save, frm: str, *, who: str = PC, t_min: int = 0, method: str = "walk", gates: bool = True) -> dict:
    """{place: minutes} for every place `who` can get to from `frm` now (one Dijkstra, gates checked on arrival).
    gates=False: as if every gate were open (the hidden ways `who` does not know stay closed) — how far it is at all."""
    t = table(save.db)
    g = edges(save)
    tags = _tags_carried(save, who)
    best, heap = {frm: 0}, [(0, frm)]
    while heap:
        d, p = heapq.heappop(heap)
        if d > best.get(p, 1 << 60):
            continue
        for e in g.get(p) or []:
            why = edge_ok(save, e, who, t_min + d, tags)
            if why and (gates or why == "hidden"):
                continue
            nd = d + leg_min(e, method, t)[0]
            if nd < best.get(e["to"], 1 << 60):
                best[e["to"]] = nd
                heapq.heappush(heap, (nd, e["to"]))
    best.pop(frm, None)
    return best


def can_step(save, frm: str, to: str, *, who: str, t_min: int) -> bool:
    """One step frm → to is open to `who` right now (a scene's door: who may walk in this turn)."""
    return any(e["to"] == to and not edge_ok(save, e, who, t_min) for e in edges(save).get(frm) or [])


def next_door(save, pid: str, *, t_min=None, who=None) -> list:
    """The places one step away and close enough to walk in from during a scene (≤ scene_near_max_min on foot).
    Hidden routes are never next door. On an older flat save this is exactly its `near` list."""
    t = table(save.db)
    out = []
    for e in edges(save).get(pid) or []:
        if e["hidden"] or e["to"] in out:
            continue
        if leg_min(e, "walk", t)[0] > int(t["scene_near_max_min"]):
            continue
        if t_min is not None and edge_ok(save, e, who or PC, t_min):
            continue
        out.append(e["to"])
    return out


# ── for the models ─────────────────────────────────────────────────────────────────────────────
def dist_word(minutes: int) -> str:
    if minutes <= 2:
        return "ติดกัน"
    if minutes < 60:
        return f"เดินราว {minutes} นาที"
    h = minutes / 60
    return f"ราว {round(h)} ชั่วโมง" if h < 24 else f"ราว {round(h / 24, 1):g} วัน"


def unexplored(save, pid: str, t_min: int) -> list:
    """PLOTFIX 12-26 (live ติดเกาะ 2, T10) · open ways that start right here and lead somewhere the PC has not heard of: the forest
    behind the beach. They can walk in without knowing its name — [(place, minutes)]. Not a hidden way, not a way that is shut,
    and not where a story event still to come will take them (the beach, from inside the plane)."""
    if known(save) is None:
        return []
    from . import plot as PLOT, schedule as SCH
    kept = set()
    if PLOT.has_plot(save.db):
        kept = {q for c in SCH.active(save.db).values() if c.get("plot") and c.get("to") and not c.get("carried")
                and c.get("state") not in SCH.DONE_STATES for q in chain(save, c["to"])}      # its island too
    out = []
    for q in dict.fromkeys(e["to"] for e in edges(save).get(pid) or []):
        if q in kept or q not in save.places or pc_knows_place(save, q):
            continue
        w = find(save, pid, q, who=PC, t_min=t_min)
        if w["ok"] and len(w["legs"]) == 1:
            out.append((q, w["min"]))
    return sorted(out, key=lambda x: (x[1], x[0]))


def exits(save, pid: str, t_min: int) -> list:
    """The ways out of here the PC knows of: [(place, minutes, why_shut)] — the Narrator's 'known exits' (no door
    written by the prose alone) and the Auditor's routes."""
    out, seen = [], set()
    t = table(save.db)
    for e in edges(save).get(pid) or []:
        if e["to"] in seen or not pc_knows_place(save, e["to"]):
            continue
        why = edge_ok(save, e, PC, t_min)
        if why == "hidden":
            continue
        seen.add(e["to"])
        out.append((e["to"], leg_min(e, "walk", t)[0], why))
    return sorted(out, key=lambda x: (x[1], x[0]))


def known_places(save) -> list:
    k = known(save)
    return list(save.places) if k is None else [p for p in save.places if p in k["places"]]


# ── the map changes (label `place` · 6A.3-6A.4) ──────────────────────────────────────────────────────
def new_id(save, turn: int) -> str:
    n = 1
    while f"pl{int(turn)}_{n}" in save.places:
        n += 1
    return f"pl{int(turn)}_{n}"


def apply_op(save, ev: dict, t_min: int, turn: int) -> dict:
    """One `place` label, applied. → {"op", "id"} for the turn's record. Every change is the live card (owner and state
    are read up the tree, so a seized town takes its rooms without a write per room)."""
    from . import items as I
    op = ev["op"]
    if op in ("new", "found"):
        pid = new_id(save, turn)
        p = {"id": pid, "name": ev["name"], "parent": ev.get("parent") or ev["here"], "src": "born", "born_turn": int(turn)}
        if ev.get("about"):
            p["about"] = ev["about"]
        if op == "found":
            p["owner"] = {"actual": ev["by"], "claims": [], "status": "founded",
                          "history": [{"to": ev["by"], "t_min": int(t_min), "turn": int(turn), "how": "found"}]}
        save_place(save, p)
        learn(save, place=pid, how="heard", t_min=t_min)
        I.log_born(save.db, [{"kind": "place", "id": pid, "name": ev["name"], "parent": p["parent"], "turn": int(turn)}])
        from .cosmos import world as _cw
        if _cw.enabled(save.db):                       # MAPGEN G5.3 (Q17) · a plot on the generator's town, locked at once, logged to born.json
            from .cosmos import overrides as _co
            _co.born_place(save, pid, ev, turn)
        return {"op": op, "id": pid}
    if op == "map":                                    # SPACE3D S2 · a higher star map obtained in the story -> World/cosmos/overrides.json maps
        from .cosmos import maptiers as _mt
        t, _, f = str(ev.get("name") or "").partition(":")
        e = _mt.grant(save, t.strip(), f.strip() or None, ev.get("by") or "pc", ev.get("about") or "", t_min)
        return {"op": op, "id": ev.get("by") or "pc", "map": e}
    to = ev["to"]
    if op == "discover":
        got = [e for e in edges(save).get(ev["here"]) or [] if e["hidden"] and to in chain(save, e["to"])]
        for e in got:
            learn(save, route=e["rid"], t_min=t_min)
            learn(save, place=e["to"], how="heard", t_min=t_min)
        learn(save, place=to, how="heard", t_min=t_min)
        return {"op": op, "id": to, "ways": [e["rid"] for e in got]}
    p = dict(save.places[to])
    if op == "seize":
        o = dict(p.get("owner") or {})
        prev = owner_of(save, to)
        o["history"] = list(o.get("history") or []) + [{"from": prev, "to": ev["by"], "t_min": int(t_min), "turn": int(turn), "how": "seize"}]
        o["claims"] = sorted(set(o.get("claims") or []) | ({prev} if prev else set()) - {ev["by"]})
        o["actual"], o["status"] = ev["by"], "seized"
        p["owner"] = o
    elif op == "relocate":
        p["parent"] = ev["parent"]
    else:
        p["state"] = {"close": "closed", "open": "open", "destroy": "destroyed"}[op]
    save_place(save, p)
    return {"op": op, "id": to}


def refuse_text(info: dict) -> str:
    """4.4 shape · the fixed sentence the beat is reshaped around when the way is refused (code `travel`)."""
    t = table()["refuse_th"]
    why = str((info or {}).get("why") or "no_way").split(",")[0]
    key, _, thing = why.partition(":")
    tpl = t.get(key) or t["no_way"]
    return tpl.format(to=(info or {}).get("to") or "", thing=thing or "ของที่ต้องใช้")


def seed_pick(seed: str, *parts) -> int:
    return int.from_bytes(hashlib.sha256("|".join(str(p) for p in (seed,) + parts).encode("utf-8")).digest()[:8], "big")


# ── the screen (6A.6 · the 🌍 pane's map tab) ───────────────────────────────────────────────────
# MAPSCALE M3 · above this many nodes the default map view is a BRANCH (here + ancestors + the children of every one of them + counts) instead of
# the whole world; at or below it the answer is the whole tree exactly as before. ~870 bytes/node measured (G0) ⇒ 800 nodes ≈ 0.7 MB < the 1 MB gate.
MAP_FULL_MAX = 800


def screen(db, now_min: int, view: str = "player", root: str | None = None, depth: int | None = None, full: bool = False) -> dict:
    """Read-only. The tree and the roads as the PC knows them (player) or as they are (author: every place, hidden ways
    marked). The picture is drawn from this and never feeds a number back (6A.6).
    MAPSCALE M3: `root`/`depth` ask for one branch (root + its ancestors + descendants to `depth`, default 1); with neither, a world over
    MAP_FULL_MAX visible places answers with the default branch (mode "branch") and one at or under it with everything (mode "full",
    byte-for-byte the old nodes/routes). `full=True` forces everything. Nodes cut by a branch carry `kids_n` (how many children exist)."""
    from .scene import Save
    from . import bulk as _bulk
    save = Save(db)
    here = save.here()
    k = known(save)
    author = view == "author"
    t_rules = table(db)
    show = set(save.places) if (author or k is None) else set(k["places"]) | set(chain(save, here))
    total = len(show)
    mode, inc = "full", show
    if (root and root in save.places) or (not full and total > MAP_FULL_MAX):
        mode = "branch"
        kids_of = {}
        for q in save.places:
            par_ = (save.places[q] or {}).get("parent")
            if q in show and par_ in show:
                kids_of.setdefault(par_, []).append(q)
        inc = set()
        if root and root in save.places:
            inc |= set(chain(save, root))
            frontier, d = [root], 0
            lim = 1 if depth is None else max(0, int(depth))
            while frontier and d < lim:
                frontier = [c for f in frontier for c in kids_of.get(f, [])]
                inc |= set(frontier)
                d += 1
        else:
            for q in chain(save, here):                      # the branch the PC stands on, and every ancestor's children = the siblings
                inc.add(q)
                inc |= set(kids_of.get(q, []))
        inc &= show
    nodes = {}
    for pid in save.places:
        if pid not in inc:
            continue
        p = save.places[pid] or {}
        par = p.get("parent") if p.get("parent") in inc else None
        nodes[pid] = {"name": p.get("name") or pid, "parent": par, "layer": p.get("layer_name") or "",
                      "about": p.get("about") or "", "known": "been" if k is None else (k["places"].get(pid) or {}).get("how"),
                      "state": state_of(save, pid), "owner": owner_of(save, pid), "mobile": bool(p.get("mobile")),
                      "kids": [], "region": p.get("links") == "routes",
                      "kids_near": bool(t_rules.get("siblings_near")) and p.get("links") != "routes"}
        b = _bulk.declared(p)
        if b:                                                  # M1 · a declared count the map shows as a count (no child file needed)
            nodes[pid]["bulk"] = {"kind": b["kind"], "n": b["n"], "made": _bulk.made(save, pid), "pattern": b["pattern"]}
    for pid, n in nodes.items():
        if n["parent"]:
            nodes[n["parent"]]["kids"].append(pid)
    if mode == "branch":
        cnt = {}
        for q in show:
            par_ = (save.places.get(q) or {}).get("parent")
            if par_ in show:
                cnt[par_] = cnt.get(par_, 0) + 1
        for pid, n in nodes.items():
            n["kids_n"] = cnt.get(pid, 0)
    t = table(db)
    out_routes, seen = [], set()
    for a, es in edges(save).items():
        for e in es:
            if e["implicit"] or a not in nodes or e["to"] not in nodes:
                continue
            key = (e["rid"], frozenset((a, e["to"])))
            if key in seen:
                continue
            if e["hidden"] and not author and (k is not None and e["rid"] not in k["routes"]):
                continue
            seen.add(key)
            m = leg_min(e, "walk", t)[0]
            out_routes.append({"a": a, "b": e["to"], "min": m, "words": dist_word(m), "way": e["way"], "hidden": e["hidden"],
                               "shut": edge_ok(save, dict(e, hidden=False), PC, now_min) or ""})
    return {"ok": True, "view": view, "here": here, "chain": chain(save, here), "nodes": nodes, "routes": out_routes,
            "fog": k is not None and not author, "mode": mode, "total": total, **({"root": root} if mode == "branch" and root else {})}
