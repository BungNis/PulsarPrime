"""MAPGEN G5.1 / G5.6 / G5.7 / G5.10 · how long it takes to get anywhere in the cosmos, what the PC may name, and who may cross space.

    journey.find(save, frm, to, who=, t_min=)   -> None (not a cosmos journey: the old answer stands) | the atlas.find shape
                                                   {"ok", "min", "legs": [[a, b, min, way, rid]], "why", "hops", "fuel_use", "fuel_after", "long"}
    journey.resolve_missing(save, frm, to, ...) -> None | an atlas.find-shaped answer for a name that is not (yet) a place:
                                                   in the generator + the character knows it -> materialized, routed · in the generator and
                                                   unknown to the character -> "hidden" (don't know the way, no god-view) · else None
    journey.after_travel(save, travel)          the journey was made: fuel moves (down by the hops, back to the tank at a refuel stop)
    journey.npc_move_ok(save, aid, frm, to)     the guard Save.set_where asks for every NPC move (no walking across space)

A journey is: [warm-up] + fly out from the body to the system's safe edge + (hops x (ly / ly_per_day + overhead)) + fly in from the edge to
the target body AT ITS POSITION when we get there (stellar.emergence) + the climb/descent at either end. Numbers come from the rule pack
(tables.travel, fuel) and data/cosmos/journey_gen.json - none are written here. Fuel: per_ly x hop length; ship.json `fuel: null` = unlimited.
Route = fastest by time; refuel stops are taken where the way passes a system with the refuel service (the search keeps (time, fuel) labels).
Rules: a hop is at most the ship's range_ly; a no-jump-zone system cannot be entered; stand-off systems are entered from far out.
"""
import heapq
import json
import math
from functools import lru_cache
from pathlib import Path

from ..scene import PC, read
from .. import atlas
from . import adjust as ADJ
from . import world as W

_CFG = {}


@lru_cache(maxsize=1)
def _base_cfg() -> dict:
    return json.loads((Path(__file__).resolve().parent.parent / "data" / "cosmos" / "journey_gen.json").read_text(encoding="utf-8"))


def cfg(pack=None) -> dict:
    return ADJ.table("journey_gen", _base_cfg, pack=pack if pack is not None else ADJ.active_pack())


# ── ranges (a planet / moon / station / ship is one: people walk inside it, never off it) ───────────
_KIND_WORDS = None


def _layer_kinds() -> dict:
    global _KIND_WORDS
    if _KIND_WORDS is None:
        from . import civ
        _KIND_WORDS = civ._base()["checker"]["layers"]
    return _KIND_WORDS


def _kind_of_card(p: dict):
    c = (p or {}).get("cosmos") or {}
    if c.get("layer"):
        return {"body": "planet", "moon": "moon", "station": "station", "system": "system"}.get(c["layer"])
    if (p or {}).get("mobile"):
        return "ship"
    ln = (p or {}).get("layer_name")
    for kind, words in _layer_kinds().items():
        if ln in words:
            return kind
    return None


def range_of(save, pid: str):
    """The place's home range: the nearest ancestor-or-self that is a planet / moon / station; a ship is its own range only while it hangs
    under none of those (docked = parented under a station: its crew may walk off it); else a system; else the top of the tree."""
    top, ship, system = pid, None, None
    for q in atlas.chain(save, pid):
        k = _kind_of_card(save.places.get(q))
        if k in ("planet", "moon", "station"):
            return q
        if k == "ship" and ship is None:
            ship = q
        if k == "system" and system is None:
            system = q
        top = q
    return ship or system or top


# ── the plan ────────────────────────────────────────────────────────────────────────────────────
def _tv(c) -> dict:
    return c.pack["tables"]["travel"]["methods"]


def _forbidden(c, i: int):
    f = getattr(c, "_forbid", None)
    if f is None:
        f = c._forbid = {}
    if i not in f:
        from . import civ
        j = civ.effects_of(c.cg, i)["jump"]
        f[i] = j["mode"]
    return f[i]


def _hop_min(ly: float, jm: dict, ship: dict = None) -> float:
    """minutes for one hop: jump = ly / ly_per_day + overhead · hyperlane = ly / ly_per_hour + charge (COSMOSVAR B1)"""
    if "ly_per_hour" in jm or "lane_ly_h" in jm:
        sp = float((ship or {}).get("lane_ly_h") or jm.get("ly_per_hour") or 1.0)
        ch = (ship or {}).get("charge_h")
        if ch is None:
            ch = jm.get("charge_h") or 0.0
        return ly / max(sp, 1e-12) * 60.0 + float(ch) * 60.0
    return ly / float(jm["ly_per_day"]) * 1440.0 + float(jm.get("hop_overhead_h") or 0) * 60.0


class _Via:
    """SPACE3D S2 · the lanes of a route, as a linked list (only built when the caller wants the path). Never orders: heap ties stay as before."""
    __slots__ = ("e", "prev")

    def __init__(self, e, prev):
        self.e, self.prev = e, prev

    def __lt__(self, other):
        return False

    def lanes(self) -> list:
        out, p = [], self
        while p is not None:
            if p.e >= 0:
                out.append(p.e)
            p = p.prev
        return out[::-1]


def _shortest(c, sf: int, st: int, rng_ly: float, fuel, tank, per_ly: float, jm: dict, svc_refuel, ship: dict = None, edge_ok=None, want_path: bool = False):
    """(time_min, hops, fuel_used, fuel_after, refuels) or (None, why). Labels (time, fuel); refuel at every service system that is passed.
    COSMOSVAR B1: a method with no_range_limit (hyperlane) may use every lane of the jump graph whatever the ship's range.
    SPACE3D S2: edge_ok (bool per lane, armband only) = the lanes the traveller knows; None = every lane (the old behaviour). want_path adds the lane list as a 6th item."""
    g = c.g
    ip, ind, eid = g.adjacency()
    ip, ind, eid, elen = ip.tolist(), ind.tolist(), eid.tolist(), g.elen.tolist()
    INF = float("inf")
    f0 = INF if fuel is None else float(fuel)
    tk = INF if tank is None else float(tank)
    cfgj = cfg()
    heap = [(0.0, sf, f0, 0, 0.0, 0) if not want_path else (0.0, sf, f0, 0, 0.0, 0, _Via(-1, None))]            # time, node, fuel, hops, used, refuels (+ the way)
    labels = {sf: [(0.0, f0)]}
    short_fuel = False
    while heap:
        it = heapq.heappop(heap)
        t, n, f, h, used, rf = it[:6]
        if n == st:
            return (t, h, used, f, rf) if not want_path else (t, h, used, f, rf, it[6].lanes())
        if n != sf and f < tk and svc_refuel(n) and tk != INF:      # a refuel stop on the way (not at the start: the tank is what the ship has)
            t += float(cfgj["refuel_min"])
            f, rf = tk, rf + 1
        for k in range(ip[n], ip[n + 1]):
            ly = elen[eid[k]]
            v = ind[k]
            if edge_ok is not None and not edge_ok[eid[k]]:
                continue                                  # a lane the traveller does not know is not a way
            if (not jm.get("no_range_limit") and ly > rng_ly + 1e-9) or _forbidden(c, v) == "forbidden":
                continue
            need = ly * per_ly
            if f < need - 1e-9:
                short_fuel = True
                continue
            nt, nf = t + _hop_min(ly, jm, ship), f - need
            lab = labels.setdefault(v, [])
            if any(t2 <= nt + 1e-9 and f2 >= nf - 1e-9 for t2, f2 in lab):
                continue
            lab[:] = [(t2, f2) for t2, f2 in lab if not (nt <= t2 and nf >= f2)][:7] + [(nt, nf)]
            heapq.heappush(heap, (nt, v, nf, h + 1, used + need, rf) if not want_path else (nt, v, nf, h + 1, used + need, rf, _Via(eid[k], it[6])))
    return None, ("no_fuel" if short_fuel else "no_way")


def _body_au(c, sysd, p: dict) -> float:
    cs = (p or {}).get("cosmos") or {}
    if cs.get("layer") == "system":                       # "the system" as a place = out at its safe edge, where a ship arrives and leaves
        return float(cs.get("edge_au") or cfg()["unknown_body_au"])
    if cs.get("au") is not None:
        return float(cs["au"])
    return float(cfg()["unknown_body_au"])


def _speed(c, ship: dict = None) -> float:
    """au per day through a system's space: the ship profile's speed when it has one (COSMOSVAR B1), else the baseline."""
    s = ship or {}
    if s.get("flight_au_day") is not None:
        try:
            v = float(s["flight_au_day"])
            if v > 0:
                return v
        except Exception:
            pass
    if s.get("flight_h_per_au") is not None:
        try:
            v = float(s["flight_h_per_au"])
            if v > 0:
                return 24.0 / v
        except Exception:
            pass
    from . import stellar
    return float(stellar._gen()["emergence"]["speed_au_per_day"])


def _flight_au_day(c, ship: dict = None, tvm: dict = None) -> float:
    """au per day between two ranges of one system: ship profile speed, else the pack's flight method (baseline)."""
    s = ship or {}
    if s.get("flight_au_day") is not None or s.get("flight_h_per_au") is not None:
        return _speed(c, s)
    fl = (tvm or _tv(c))["flight"]
    return float(fl["kmh"]) * 24.0 / float(cfg()["au_km"])


def _has_refuel(c, n: int) -> bool:
    """a system one may refuel at: its civ services, or a station at its jump point (COSMOSVAR B2)."""
    if "refuel" in c.cg.services_of(n):
        return True
    from . import anchor as AN
    return AN.station_sys(c, n) and "refuel" in AN.services(c, n)


def _space_method(c, tvm: dict):
    """(name, method row) honoured this campaign: tables.travel.space_method (default 'jump' = baseline)."""
    t = c.pack["tables"]["travel"]
    m = str(t.get("space_method") or "jump").strip().lower()
    jm = tvm.get(m)
    if not isinstance(jm, dict) or not jm.get("enabled", True):
        m, jm = "jump", tvm.get("jump") or {}
    return m, jm


def _is_surface(p) -> bool:
    return _kind_of_card(p) in ("planet", "moon")


def _local_min(c, save, frm, to, day: float, tvm: dict, ship: dict = None) -> float:
    """Between two ranges of ONE system: climb, fly (planets move: positions on `day`), descend."""
    from . import stellar
    cj = cfg()
    pf, pt = save.places.get(frm) or {}, save.places.get(to) or {}
    i = W.sys_of(save, frm)
    sysd = c.system(i) if (0 <= i < c.g.n) else None
    ra, rb = _body_au(c, sysd, pf), _body_au(c, sysd, pt)
    d_au = abs(ra - rb)
    if sysd is not None:
        pos = stellar.positions(sysd, day)
        fa = (pf.get("cosmos") or {}).get("body")
        fb = (pt.get("cosmos") or {}).get("body")

        def key(b):                                   # a moon rides with its planet
            return b[:b.index("m")] if (b and "m" in b and b not in pos) else b
        a, b = pos.get(key(fa)), pos.get(key(fb))
        if a and b:
            d_au = math.hypot(a[0] - b[0], a[1] - b[1])
    sp1 = _flight_au_day(c, ship, tvm)
    mins = d_au / sp1 * 1440.0 if sp1 > 0 else 0.0
    oc = float(tvm["orbit"].get("fixed_min") or cj["surface_orbit_min"])
    return mins + (oc if _is_surface(pf) else 0) + (oc if _is_surface(pt) else 0)


def _ship_for(save, who):
    """The ship `who` travels on: the PC's (and crew) -> ship.json; an NPC -> only a granted ship; else None."""
    if who == PC:
        return W.ship(save.db)
    s = W.ship(save.db)
    if who in (s.get("crew") or []):
        return s
    g = W.overrides(save.db)["npc_ships"].get(who)
    if g:
        return {"range_ly": float(g.get("range_ly") or cfg()["npc_ship_default_range_ly"]), "tank": None, "fuel": None, "per_ly": 0.0, "crew": []}
    return None


def _known_lanes(save, c, who, ship):
    """SPACE3D S2 · armband worlds: the lanes the traveller may route over (public + held maps + flown). The PC and its crew only: an NPC
    on a granted ship of its own is not limited. None = no limit (a disc galaxy: exactly as before)."""
    if c.g.explored is None:
        return None
    if who != PC and who not in (W.ship(save.db).get("crew") or []):
        return None
    from . import maptiers as MT
    return MT.known_mask(save)[0]


def find(save, frm: str, to: str, *, who: str = PC, t_min: int = 0, method: str = "walk", _free: bool = False):
    if not W.enabled(save.db):
        return _find(save, frm, to, who=who, t_min=t_min, method=method, _free=_free)
    c = W.ctx(save.db)
    with ADJ.using(c.pack):
        return _find(save, frm, to, who=who, t_min=t_min, method=method, _free=_free)


def _ground_leg(save, frm: str, to: str, method: str):
    """PLANET P6 · two surface places of ONE armband body whose hexes are known (site place `srf_<pid>_<site>` or a card with cosmos.cell): the minutes are planet.route's
    (the truth of the world - the author's view - never what a map shows). None (the old answer) for everything else, and when no route exists with the vehicle."""
    try:
        from . import planet as PL
        c = W.ctx(save.db)
        if not PL.enabled(c):
            return None
        a, b = PL.place_cell(save, frm), PL.place_cell(save, to)
        if a is None or b is None:                        # STARTPIN · a room / street inside a pinned town stands where the town stands
            ca, cb = a or PL.hand_cell(save, frm), b or PL.hand_cell(save, to)
            if ca is None or cb is None or ca == cb:
                return None
            a, b = ca, cb
        if a[0] != b[0]:
            return None
        pid = a[0]
        ids = PL.avail(save.db, pid)
        if not ids:
            return None
        vk = PL._rt()["method_veh"].get(str(method or "walk"), "foot")
        if vk not in ids:
            vk = "foot" if "foot" in ids else ids[0]
        r = PL.route(save.db, pid, a[1], b[1], vk, "author")
        if not r.get("ok"):
            return None
        cj = cfg()
        mins = max(1, int(math.ceil(float(r["hours"]) * 60.0)))
        return {"ok": True, "min": mins, "legs": [[frm, to, mins, str(method or "walk"), f"planet~{vk}~{r['km']}"]], "why": "", "hops": 0, "fuel_use": 0.0,
                "fuel_after": W.ship(save.db).get("fuel"), "long": mins > int(cj["long_trip_min"]), "cosmos": True, "km": r["km"], "vehicle": vk}
    except Exception:
        return None


def _find(save, frm: str, to: str, *, who: str = PC, t_min: int = 0, method: str = "walk", _free: bool = False):
    db = save.db
    if not W.enabled(db) or frm == to or frm not in save.places or to not in save.places:
        return None
    if range_of(save, frm) == range_of(save, to):
        return _ground_leg(save, frm, to, method)         # one range: the ordinary map answers - except between two places with known cells on an armband body (PLANET P6)
    sf, st = W.sys_of(save, frm), W.sys_of(save, to)
    if sf is None or st is None:
        return None                                       # not in the cosmos' address space: the old answer stands
    c = W.ctx(db)
    ship = _ship_for(save, who)
    if ship is None:
        return {"ok": False, "min": 0, "legs": [], "why": "no_way", "npc": "no_ship"}
    from . import anchor as AN
    ov = W.overrides(db)
    if AN.blocked(ov, sf) or AN.blocked(ov, st):          # COSMOSVAR B2 · a gated jump point cannot be entered or left
        return {"ok": False, "min": 0, "legs": [], "why": "anchor_blocked"}
    cj, tvm = cfg(), _tv(c)
    warm = float(ship.get("warmup_min")) if ship.get("warmup_min") is not None else float(cj["warmup_min"])
    day = (int(t_min) / 1440.0)
    total, hops, fuel_use, fuel_after, rf = 0.0, 0, 0.0, ship.get("fuel"), 0
    if sf == st:
        total = _local_min(c, save, frm, to, day, tvm, ship)
        way, rid = "flight", "flight~local"
    else:
        space_m, jm = _space_method(c, tvm)
        if not jm.get("enabled", True):
            return {"ok": False, "min": 0, "legs": [], "why": "no_way"}
        if _forbidden(c, st) == "forbidden":
            return {"ok": False, "min": 0, "legs": [], "why": "no_jump_zone"}
        svc = lambda n: _has_refuel(c, n)
        ok_e = _known_lanes(save, c, who, ship)
        r = _shortest(c, sf, st, float(ship["range_ly"]), ship.get("fuel"), ship.get("tank"), float(ship.get("per_ly") or 0.0), jm, svc, ship, edge_ok=ok_e)
        if r[0] is None and ok_e is not None and r[1] == "no_way":
            if _shortest(c, sf, st, float(ship["range_ly"]), ship.get("fuel"), ship.get("tank"), float(ship.get("per_ly") or 0.0), jm, svc, ship)[0] is not None:
                return {"ok": False, "min": 0, "legs": [], "why": "hidden"}      # the way exists but the character does not know it
        if r[0] is None:
            return {"ok": False, "min": 0, "legs": [], "why": r[1]}
        t, hops, fuel_use, fuel_after, rf = r
        if ship.get("fuel") is None:
            fuel_after = None
        sp = _speed(c, ship)
        pf, pt = save.places.get(frm) or {}, save.places.get(to) or {}
        sysd_f, sysd_t = c.system(sf), c.system(st)
        out_au = max(0.0, float(sysd_f["edge_au"]) - (_body_au(c, sysd_f, pf) if _kind_of_card(pf) != "system" else float(sysd_f["edge_au"])))
        fly_out = out_au / sp * 1440.0
        arr_day = day + (fly_out + warm + t) / 1440.0
        fly_in = 0.0
        tb = (pt.get("cosmos") or {}).get("body")
        if _kind_of_card(pt) != "system":
            try:
                body = tb[:tb.index("m")] if (tb and "m" in tb and not any(b["id"] == tb for b in sysd_t["bodies"])) else tb
                if body and any(b["id"] == body for b in sysd_t["bodies"]):
                    from . import stellar
                    fly_in = float(stellar.emergence(sysd_t, arr_day, target=body, speed_au_per_day=sp)["hours"]) * 60.0
                else:
                    fly_in = max(0.0, float(sysd_t["edge_au"]) - _body_au(c, sysd_t, pt)) / sp * 1440.0
            except Exception:
                fly_in = float(sysd_t["edge_au"]) / sp * 1440.0
        if _forbidden(c, st) == "stand_off":
            fly_in += max(0.0, float(c.pack["tables"]["travel"].get("stand_off_au", 40)) - float(sysd_t["edge_au"])) / sp * 1440.0
        oc = float(tvm["orbit"].get("fixed_min") or cj["surface_orbit_min"])
        climb = (oc if _is_surface(pf) else 0) + (oc if _is_surface(pt) else 0)
        total = warm + fly_out + t + fly_in + climb
        tank = ship.get("tank")
        if tank is not None and fuel_after is not None and _has_refuel(c, st):
            fuel_after = float(tank)                      # arrival at a refuel stop: the tank is filled again
            total += float(cj["refuel_min"])
        way, rid = space_m, f"{space_m}~{hops}~{fuel_use:.6f}~{'null' if fuel_after is None else f'{fuel_after:.6f}'}~{rf}"
    mins = max(1, int(math.ceil(total)))
    return {"ok": True, "min": mins, "legs": [[frm, to, mins, way, rid]], "why": "", "hops": hops, "fuel_use": round(fuel_use, 6),
            "fuel_after": None if fuel_after is None else round(fuel_after, 6), "long": mins > int(cj["long_trip_min"]), "cosmos": True}


# ── names the character says that are not places yet (G5.7) ─────────────────────────────────────
def resolve_ref(save, text):
    """text -> {"sys"[, "body"]} by pure name matching against the generator (system names, pinned names, `cs<i>[_<body>]` ids), or None."""
    if not W.enabled(save.db) or not isinstance(text, str) or not text.strip():
        return None
    r = W.ref_of_id(text.strip())
    c = W.ctx(save.db)
    if r:
        return r if 0 <= r["sys"] < c.g.n else None
    key = W.norm(text)
    hit = c.names_index().get(key)
    if hit:
        return dict(hit)
    return None


def knows(save, ref: dict) -> str | None:
    """How the character knows of a not-yet-real place: "heard" (a rumour/word was recorded) · "map" (a map they hold covers it) · None."""
    o = W.overrides(save.db)
    pid = W.pid_of_ref(ref)
    sid = W.sys_pid(ref["sys"])
    if pid in o["heard"] or sid in o["heard"]:
        return "heard"
    c = W.ctx(save.db)
    if c.g.explored is not None:                      # SPACE3D S2 · an armband world: the public map lists every surveyed system; a held tier opens frontier clusters
        from . import maptiers as MT
        if MT.known_mask(save)[1][int(ref["sys"])]:
            return "map"
    for m in o["maps"]:
        if ref["sys"] in (m.get("systems") or []):
            return "map"
        if m.get("center") is not None and m.get("radius_ly") is not None:
            a, b = c.g.pos[int(m["center"])], c.g.pos[int(ref["sys"])]
            if math.hypot(float(a[0] - b[0]), float(a[1] - b[1])) <= float(m["radius_ly"]):
                return "map"
    return None


def resolve_missing(save, frm: str, to, *, who: str = PC, t_min: int = 0, method: str = "walk", _free: bool = False):
    """atlas.find asked for a place that has no card. Name search in the generator before 'unknown_place'."""
    ref = resolve_ref(save, to)
    if ref is None:
        return None
    how = knows(save, ref)
    if who == PC and how is None:
        return {"ok": False, "min": 0, "legs": [], "why": "hidden", "to": to}      # in the generator but the character has never heard of it
    from . import materialize as M
    card = M.touch(save, ref, how="heard", by="name", t_min=t_min)
    if card is None:
        return None
    return atlas.find(save, frm, card["id"], who=who, t_min=t_min, method=method, _free=_free)


# ── the journey was made ────────────────────────────────────────────────────────────────────────
def after_travel(save, travel) -> bool:
    """Called where the PC's travel is applied (turn.apply_where_ops / skipper). Fuel: down by the hops, back to the tank at a refuel stop."""
    if not travel or not W.enabled(save.db):
        return False
    for leg in travel.get("legs") or []:
        rid = str(leg[4]) if len(leg) > 4 else ""
        if "~" not in rid or rid.split("~", 1)[0] not in ("jump", "hyperlane"):
            continue
        parts = rid.split("~")
        after = None if parts[3] == "null" else float(parts[3])
        _record_flown(save, leg)
        s = W.ship(save.db)
        if s.get("fuel") is not None and after is not None:
            s["fuel"] = after
            W.write_ship(save.db, s)
        return True
    return False


def _record_flown(save, leg) -> None:
    """SPACE3D S2 · the lanes of a journey just made become known (overrides.flown). Armband worlds only; it must never break the journey."""
    try:
        c = W.ctx(save.db)
        if c.g.explored is None:
            return
        sf, st = W.sys_of(save, leg[0]), W.sys_of(save, leg[1])
        if sf is None or st is None or sf == st:
            return
        with ADJ.using(c.pack):
            _m, jm = _space_method(c, _tv(c))
            ship = W.ship(save.db)
            r = _shortest(c, sf, st, float(ship["range_ly"]), ship.get("fuel"), ship.get("tank"), float(ship.get("per_ly") or 0.0), jm,
                          lambda n: _has_refuel(c, n), ship, edge_ok=_known_lanes(save, c, PC, ship), want_path=True)
        if r[0] is not None:
            from . import maptiers as MT
            MT.record_flown(save.db, r[5])
    except Exception:
        pass


# ── NPCs never cross space on foot (G5.10) ─────────────────────────────────────────────────────
def grant_npc_ship(save, aid: str, reason: str, range_ly=None, t_min: int = 0):
    """A story reason + a ship: this NPC may now make real journeys (they take their minutes; they never appear at once)."""
    o = W.overrides(save.db)
    o["npc_ships"][aid] = {"reason": str(reason), "range_ly": float(range_ly or cfg()["npc_ship_default_range_ly"]), "t_min": int(t_min)}
    W.write_overrides(save.db, o)


def npc_move_ok(save, aid: str, frm: str, to: str) -> bool:
    """Save.set_where asks this for every NPC move. A move inside one range is always fine; across ranges only (a) while carried with the PC
    (same place as the PC's previous one, going where the PC is), or (b) with a granted ship (the away-hold carries the minutes)."""
    if aid == PC or not to or not frm or frm == to:
        return True
    if frm not in save.places or to not in save.places:
        return True
    if range_of(save, frm) == range_of(save, to):
        return True
    if aid in W.overrides(save.db)["npc_ships"]:
        return True
    prev = getattr(save, "_pc_prev", None)
    if prev and frm == prev and range_of(save, to) == range_of(save, save.where(PC)):
        return True
    return False
