"""Civilization layer (MAPGEN G3): who lives where, what they trade, what is dangerous, what is hidden - for the space layer
(whole galaxy, one cheap vectorised pass), the system layer (bodies of one system) and the surface layer (regions of one planet).
EVERY value carries reason codes (reasons.json). Deterministic from (seed, pack) through seedrng only; pure: nothing is written
to a save. Data: data/cosmos/civ_gen.json (+ the pack's `extra.civ_gen` overrides, key by key).

    pack = packs.load_pack("spaceopera")
    g  = galaxy.build("seed-4127", 10000, pack)
    cg = civ.galaxy_civ(g, pack)                      # ~1 s for 10,000 systems · cacheable (cache_dir) like the galaxy
    sc = civ.system_civ(cg, 17)                       # one system: owner · tier · pop · services · resources · trade · dangers · secrets · effects
    civ.bodies_civ(cg, stellar_system_dict)           # the same system's planets/moons: who sits where and why
    civ.surface_civ(surface, system_civ=sc)           # regions of a planet: water/food/trade support, services, ruins, dangers, secrets

Order (study 3.x: physics -> geography/centrality -> civilization -> economy -> danger -> secrets):
  kinds -> hazards/resources/habit score -> centres (capitals nudged off places nobody can live) -> cities -> trade routes
  (shortest path on the jump graph between centres/cities, MST of the rest) -> colonies (by score + traffic) -> mines (resource,
  within supply) -> abandonment (ore gone / star dying) -> refuel checkpoints where a route is too long for the tank -> pop ->
  services -> dangers (every social danger needs ALL its gates true) -> secrets ("people do not pass but can reach").
"""
import hashlib
import heapq
import json
import math
from collections import deque
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import packs, names
from . import galaxy as GX
from . import ratios as RT
from .seedrng import nprng, h64, rng

VERSION = 1
DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
TIER_WHY = ["level_none_default", "level_centre_capital", "civ_capital_moved_for_habit", "level_city_hub_or_choke", "level_colony_habitable",
            "level_mine_resource_or_odd", "civ_checkpoint_fuel_gap", "civ_station_on_trade_route", "level_checkpoint_on_route", "civ_downgraded_by_sanity"]
TW = {c: i for i, c in enumerate(TIER_WHY)}
SVC = ["refuel", "repair", "shipyard", "market", "customs", "black_market", "institution"]
SVC_BIT = {s: 1 << i for i, s in enumerate(SVC)}
SVC_WHY = {"refuel": "svc_refuel_on_route", "repair": "svc_repair_colony_or_choke", "shipyard": "svc_shipyard_city_metal", "market": "svc_market_trade_passes",
           "customs": "svc_customs_choke_border", "black_market": "svc_black_market_border_strict", "institution": "svc_institution_city_up"}
D_PIRATE, D_SMUGGLE, D_WAR, D_DERELICT = 1, 2, 4, 8
STATUS_WHY = {1: "civ_mine_exhausted", 2: "civ_abandoned_dying_star"}
HIDE_REASONS = {"nebula_hides_view", "brown_dwarf_dark_hideout", "black_hole_quiet_invisible", "secret_hidden_in_dark", "rogue_pirate_cover"}
JUMP_WHY = {"forbidden": "jump_forbidden_near", "stand_off": "jump_stand_off", "reduced": "nebula_sensor_short"}


@lru_cache(maxsize=1)
def _base() -> dict:
    return json.loads((DATA / "civ_gen.json").read_text(encoding="utf-8"))


def cfg_for(pack) -> dict:
    from . import adjust as ADJ
    return ADJ.table("civ_gen", _base, pack=pack) if pack else _base()


def declared_codes() -> list:
    return list(_base()["reasons"])


# ------------------------------------------------------------------------------------------------ graph helpers
def _csr_lists(g):
    ip, ind, eid = GX._csr(g.n, g.edges)
    return ip, ind, eid


def _hops(n, ip, ind, srcs, maxd=99):
    """multi-source BFS hop distance (-1 = not reached within maxd)"""
    d = np.full(n, -1, np.int32)
    fr = np.unique(np.asarray(srcs, dtype=np.int64))
    if not len(fr):
        return d
    d[fr] = 0
    for h in range(1, maxd + 1):
        starts, lens = ip[fr], ip[fr + 1] - ip[fr]
        tot = int(lens.sum())
        if tot == 0:
            break
        idx = np.repeat(starts - np.cumsum(lens) + lens, lens) + np.arange(tot)
        nb = ind[idx]
        nb = np.unique(nb[d[nb] < 0])
        if not len(nb):
            break
        d[nb] = h
        fr = nb
    return d


def _dij(n, ipl, indl, eidl, costl, srcs):
    """Dijkstra with parents from several sources (lists in, lists out)"""
    INF = float("inf")
    d = [INF] * n
    par = [-1] * n
    h = []
    for s in srcs:
        d[s] = 0.0
        h.append((0.0, s))
    heapq.heapify(h)
    pop, push = heapq.heappop, heapq.heappush
    while h:
        du, u = pop(h)
        if du > d[u]:
            continue
        for k in range(ipl[u], ipl[u + 1]):
            v = indl[k]
            nd = du + costl[eidl[k]]
            if nd < d[v]:
                d[v] = nd
                par[v] = u
                push(h, (nd, v))
    return d, par


def _nbr_count(g, mask):
    """how many neighbours of each system satisfy mask"""
    e = g.edges
    m = mask.astype(np.float64)
    return (np.bincount(e[:, 0], weights=m[e[:, 1]], minlength=g.n) + np.bincount(e[:, 1], weights=m[e[:, 0]], minlength=g.n)).astype(np.int32)


# ------------------------------------------------------------------------------------------------ result container
class CivGalaxy:
    ARRAYS = ["score", "haz", "resbits", "lethal", "tier", "tier_why", "status", "pop", "traffic", "etraffic", "feed", "svc", "danger", "hops_route"]

    def __init__(self, g, pack, meta, **arrs):
        self.g, self.pack, self.meta = g, pack, meta
        for k in self.ARRAYS:
            setattr(self, k, arrs[k])
        self.cfg = cfg_for(pack)
        self.tier_ids = self.cfg["galaxy"]["tier_ids"]
        self.res_ids = list(pack["tables"]["resources"]["enabled"])
        self.dims = list(json.loads(packs._catalog_raw())["hazard_dims"])
        self.secrets = {s["system"]: s for s in meta["secrets"]}
        self.exposed = {s["system"]: s for s in meta["exposed"]}
        self.dangers = {}
        for d in meta["dangers"]:
            self.dangers.setdefault(d["system"], []).append(d)
        self._kind_idx = {}

    # ---- readers
    def tier_id(self, i):
        return self.tier_ids[int(self.tier[i])]

    def resources_of(self, i):
        b = int(self.resbits[i])
        return [r for k, r in enumerate(self.res_ids) if b & (1 << k)]

    def services_of(self, i):
        b = int(self.svc[i])
        return [s for s in SVC if b & SVC_BIT[s]]

    def route_nodes(self):
        return np.nonzero(self.traffic > 0)[0]

    def stats(self):
        t, n = self.tier, self.g.n
        return {"n": n, "occupied": int((t > 0).sum()), "tiers": {tid: int((t == k).sum()) for k, tid in enumerate(self.tier_ids)},
                "abandoned": int((self.status > 0).sum()), "population": float(self.pop.sum()), "route_nodes": int((self.traffic > 0).sum()),
                "routes": len(self.meta["routes"]), "secrets": len(self.meta["secrets"]), "exposed": len(self.meta["exposed"]),
                "dangers": {k: sum(1 for d in self.meta["dangers"] if d["kind"] == k) for k in ("pirate_base", "smuggling_ring", "war_zone", "derelict_zone")},
                "lethal": int(self.lethal.sum()), "build_s": self.meta.get("build_s")}

    def reason_codes_used(self):
        used = set(TIER_WHY) | set(SVC_WHY.values()) | set(STATUS_WHY.values())
        return sorted(used)


# ------------------------------------------------------------------------------------------------ build + cache
def cache_key(g, pack, params=None) -> str:
    raw = json.dumps({"v": VERSION, "gk": GX.cache_key(g.seed, g.n, pack, g.meta.get("params")), "pack": packs.signature(pack), "cfg": cfg_for(pack),
                      "p": params or {}}, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def galaxy_civ(g, pack=None, params=None, cache_dir=None) -> CivGalaxy:
    """params: {"locks": {ratio var: number} (author-stated numbers, merged into the ratio mesh), "pop_cap": {faction index: people}}"""
    pack = pack or packs.load_pack(g.pack_id)
    params = params or {}
    cp = None
    if cache_dir:
        cp = Path(cache_dir) / f"civ_{cache_key(g, pack, params)}.npz"
        if cp.exists():
            try:
                z = np.load(cp, allow_pickle=False)
                return CivGalaxy(g, pack, json.loads(str(z["meta"])), **{k: z[k] for k in CivGalaxy.ARRAYS})
            except Exception:
                cp.unlink(missing_ok=True)
    cg = _generate(g, pack, params)
    if cp:
        cp.parent.mkdir(parents=True, exist_ok=True)
        arrs = {k: getattr(cg, k) for k in CivGalaxy.ARRAYS}
        arrs["meta"] = np.array(json.dumps(cg.meta, ensure_ascii=False))
        tmp = Path(str(cp) + ".tmp.npz")
        np.savez(tmp, **arrs)
        tmp.replace(cp)
    return cg


def _lut(ids, fn, default, dtype=float):
    return np.array([fn(i) for i in ids] + [default], dtype=dtype)


def _generate(g, pack, params) -> CivGalaxy:
    import time
    t0 = time.time()
    C = cfg_for(pack)
    CG, CD, CS = C["galaxy"], C["danger"], C["secret"]
    n, seed = g.n, g.seed
    kinds = pack["catalog_kinds"]
    K = g.meta["kinds"]
    dims = list(json.loads(packs._catalog_raw())["hazard_dims"])
    res_ids = list(pack["tables"]["resources"]["enabled"])
    tier_ids = CG["tier_ids"]
    TI = {t: i for i, t in enumerate(tier_ids)}
    ip, ind, eid = _csr_lists(g)
    ipl, indl, eidl = ip.tolist(), ind.tolist(), eid.tolist()
    flags, owner, deg = g.flags, g.owner.astype(np.int64), g.deg
    main = g.main_comp()
    inmain = g.comp == main
    ex = g.explored_mask() if hasattr(g, "explored_mask") else np.ones(n, bool)       # armband: the unexplored frontier is real space but nobody lives / works / hides there (disc: all True = unchanged)
    inmain = inmain & ex
    forbid = (flags & GX.FL_FORBID) > 0
    nf = int(g.meta["n_factions"])
    smult = packs.strangeness_mult(pack)
    sc_idx = [g.star, g.mult, g.feat, g.odd]
    # ---- 1 kinds -> habit score · hazards · resources · cover
    def kscore(k):
        return float(kinds[k]["habit"]["score_mult"])
    score = (_lut(K["star"], kscore, 1.0)[g.star] * _lut(K["mult"], kscore, 1.0)[g.mult] * _lut(K["feat"], kscore, 1.0)[g.feat]).astype(np.float32)
    pm = pack["tables"]["hazards"]["physical_mult"]
    hz = np.zeros((n, len(dims)), np.int8)
    for ids, arr in ((K["star"], g.star), (K["mult"], g.mult), (K["feat"], g.feat), (K["odd"], g.odd)):
        lut = np.array([[kinds[k]["hazards"].get(d, 0) for d in dims] for k in ids] + [[0] * len(dims)], dtype=np.float64)
        hz = np.maximum(hz, lut[arr].astype(np.int8))
    hz = np.clip(np.round(hz * np.array([pm.get(d, 1.0) for d in dims])), 0, 4).astype(np.int8)
    lethal = np.zeros(n, bool)
    for d, lv in CG["lethal_dims"].items():
        if d in dims:
            lethal |= hz[:, dims.index(d)] >= lv
    resbit = np.zeros(n, np.uint16)
    for ids, arr in ((K["star"], g.star), (K["mult"], g.mult), (K["feat"], g.feat), (K["odd"], g.odd)):
        lut = np.array([sum(1 << res_ids.index(r) for r in kinds[k]["resources"] if r in res_ids) for k in ids] + [0], dtype=np.uint16)
        resbit |= lut[arr]
    mine_mask = sum(1 << res_ids.index(r) for r in CG["mine_resources"] if r in res_ids)
    metal_mask = sum(1 << res_ids.index(r) for r in CG["metal_resources"] if r in res_ids)
    exh_mask = sum(1 << res_ids.index(r) for r in CG["mine_exhausted_resources"] if r in res_ids)
    vault_i = K["odd"].index(CS["oddity_vault"]) if CS["oddity_vault"] in K["odd"] else -2
    odd_ok = (g.odd >= 0) & (g.odd != vault_i)
    mine_cand = (resbit & mine_mask) > 0
    hub = g.hub.astype(np.float64)
    jit = nprng(seed, "civ", "jitter").random(n)
    W = CG["score_weights"]
    resn = np.unpackbits(resbit.view(np.uint8).reshape(n, 2), axis=1).sum(1)
    base = (W["habit"] * score + W["hub"] * hub + W["resource"] * np.minimum(resn, 3) / 3.0 + W["jitter"] * jit)
    # ---- 2 counts from the ratio mesh (author locks honoured)
    locks = {"systems_total": int(ex.sum())}
    locks.update(params.get("locks") or {})
    R = RT.solve(pack, locks)["values"]
    occ = int(round(R["systems_occupied"]["value"]))
    n_centre = nf
    n_city = max(nf, int(round(R["n_city"]["value"])))
    n_colony = max(n_city * 2, int(round(R["n_colony"]["value"])))
    tier = np.zeros(n, np.int8)
    tier_why = np.zeros(n, np.int8)
    zone_ok = inmain & ~forbid & (owner >= 0)
    # ---- 3 centres: the capital of the zone sits where people can live; else it moves a few hops to the best hub
    caps = list(g.meta["caps"])
    centres, centre_info = [], []
    hop_cache = {}
    for k, cap in enumerate(caps):
        def ok(c, strict=True):
            return (zone_ok[c] and owner[c] == k and not lethal[c] and deg[c] >= (CG["capital_min_degree"] if strict else 2)
                    and score[c] >= (CG["city_min_score"] if strict else CG["colony_min_score"]))
        why = "level_centre_capital"
        pick = cap if ok(cap) else None
        if pick is None:
            for strict, hops in ((True, CG["capital_search_hops"]), (False, CG["capital_search_hops"] + 2)):
                hd = _hops(n, ip, ind, [cap], hops)
                cand = np.nonzero(hd >= 0)[0]
                cand = [int(c) for c in cand if ok(int(c), strict) and int(c) not in centres]
                if cand:
                    pick = max(cand, key=lambda c: (hub[c] + 0.5 * score[c], -c))
                    why = "civ_capital_moved_for_habit" if strict else "civ_downgraded_by_sanity"
                    break
        if pick is None:                                  # nothing livable near: the zone's best hub, city instead of centre
            zs = np.nonzero(zone_ok & (owner == k) & ~lethal)[0]
            pick = int(zs[np.argmax(hub[zs] + score[zs])]) if len(zs) else int(cap)
            why = "civ_downgraded_by_sanity"
        centres.append(int(pick))
        centre_info.append({"faction": k, "system": int(pick), "galaxy_capital": int(cap), "why": why})
        tier[pick] = TI["centre"] if why != "civ_downgraded_by_sanity" else TI["city"]
        tier_why[pick] = TW[why]
    # ---- 4 cities: good worlds on hubs / chokepoints, spread out
    hubq = float(np.quantile(hub[inmain], 0.75)) if inmain.any() else 0.0
    city_ok = zone_ok & ~lethal & (score >= CG["city_min_score"]) & (tier == 0) & (((flags & (GX.FL_HUB | GX.FL_CHOKE)) > 0) | (hub >= hubq))
    cidx = np.nonzero(city_ok)[0]
    cidx = cidx[np.argsort(-base[cidx], kind="stable")]
    sep = float(g.meta["range_ly"]) * 1.3
    picked = [c for c in centres]
    cities = []
    for c in cidx.tolist():
        if len(cities) >= n_city - len([x for x in centres if tier[x] == TI["city"]]):
            break
        pc = g.pos[c]
        if all(float(((pc - g.pos[q]) ** 2).sum()) >= sep * sep for q in picked):
            cities.append(c)
            picked.append(c)
    for c in cities:
        tier[c] = TI["city"]
        tier_why[c] = TW["level_city_hub_or_choke"]
    # ---- 5 trade routes: shortest paths on the jump graph. Centres pairwise (main routes) + MST of cities/centres
    cost_a = np.asarray(g.elen, dtype=np.float64)
    if not ex.all():                                        # a trade route never takes a frontier lane unless there is no other way
        cost_a = cost_a + 1e4 * ((g.eflag & GX.EDGE_FRONTIER) > 0)
    cost = cost_a.tolist()
    tn_all = [c for c in centres] + [c for c in cities]
    tn = tn_all[:CG["trade"]["max_nodes"]]
    wt = {c: (CG["trade"]["route_weight_centre"] if c in centres else CG["trade"]["route_weight_city"]) for c in tn}
    dist, par = {}, {}
    for t in tn:
        dist[t], par[t] = _dij(n, ipl, indl, eidl, cost, [t])
    pairs = set()
    for i, a in enumerate(centres):
        for b in centres[i + 1:]:
            if dist[a][b] < float("inf"):
                pairs.add((min(a, b), max(a, b)))
    intree = {tn[0]} if tn else set()                                    # Prim's MST over trade nodes
    while len(intree) < len(tn):
        best = None
        for a in intree:
            for b in tn:
                if b not in intree and dist[a][b] < float("inf") and (best is None or dist[a][b] < best[0]):
                    best = (dist[a][b], a, b)
        if best is None:
            break
        intree.add(best[2])
        pairs.add((min(best[1], best[2]), max(best[1], best[2])))
    traffic = np.zeros(n, np.float32)
    ekey = g.edges[:, 0].astype(np.int64) * n + g.edges[:, 1]
    eorder = np.argsort(ekey)
    etraffic = np.zeros(len(g.edges), np.float32)
    routes, route_paths = [], []
    for a, b in sorted(pairs):
        path, u = [b], b
        while u != a and par[a][u] >= 0:
            u = par[a][u]
            path.append(u)
        if path[-1] != a:
            continue
        path.reverse()
        w = float(wt[a] * wt[b]) / 3.0
        pa = np.array(path)
        traffic[pa] += w
        lo, hi = np.minimum(pa[:-1], pa[1:]), np.maximum(pa[:-1], pa[1:])
        pos_ = np.searchsorted(ekey[eorder], lo.astype(np.int64) * n + hi)
        etraffic[eorder[pos_]] += w
        routes.append({"a": int(a), "b": int(b), "path": [int(x) for x in path], "weight": round(w, 3), "hops": len(path) - 1,
                       "reasons": ["eco_route_main", "eco_trade_route_shortest"]})
        route_paths.append(path)
    route_set = traffic > 0
    hops_route = _hops(n, ip, ind, np.nonzero(route_set)[0], 99)
    tr_norm = traffic / max(float(traffic.max()), 1e-9)
    # ---- 6 colonies by score + traffic (faction zone, livable) · hubs on the routes get at least a station
    col_ok = zone_ok & ~lethal & (tier == 0) & ((score >= CG["colony_min_score"]) | (CG["colony_resource_bonus"] & mine_cand & (score > 0.05)))
    cb = base + W["traffic"] * tr_norm
    ci = np.nonzero(col_ok)[0]
    ci = ci[np.argsort(-cb[ci], kind="stable")][:max(n_colony, 0)]
    tier[ci] = TI["colony"]
    tier_why[ci] = TW["level_colony_habitable"]
    n_out = max(occ - int((tier >= TI["colony"]).sum()), 0)
    # ---- 7 mines / research stations: resource or oddity, within supply of a colony or better (lethal places allowed: domes)
    h_sup = _hops(n, ip, ind, np.nonzero(tier >= TI["colony"])[0], CG["mine_supply_hops"])
    m_ok = inmain & ~forbid & (tier == 0) & (mine_cand | odd_ok) & (h_sup >= 0)
    mi = np.nonzero(m_ok)[0]
    mb = (np.minimum(resn, 4) / 4.0 + 0.4 * odd_ok + 0.5 * jit + 0.01 * tr_norm)[mi]
    mi = mi[np.argsort(-mb, kind="stable")][:int(n_out * CG["mine_share_of_outposts"])]
    tier[mi] = TI["mine_lab"]
    tier_why[mi] = TW["level_mine_resource_or_odd"]
    # ---- 8 abandonment: ore gone / the star is dying (only places that were settled for a reason that can run out)
    status = np.zeros(n, np.int8)
    ju = nprng(seed, "civ", "abandon").random(n)
    dying_i = [k for k, kid in enumerate(K["star"]) if kid in CG["dying_star_kinds"]]
    dying = np.isin(g.star, dying_i)
    old_star = np.isin(g.star, [k for k, kid in enumerate(K["star"]) if kinds[kid]["group"] == "remnant_kinds"])
    exh = (tier == TI["mine_lab"]) & ((resbit & exh_mask) > 0) & (ju < CG["mine_exhausted_chance"] * np.where(old_star, 2.0, 1.0))
    status[exh] = 1
    dy = (tier >= TI["mine_lab"]) & (tier < TI["city"]) & dying & (ju > 1.0 - CG["dying_abandon_chance"]) & ~exh
    status[dy] = 2
    active = (tier > 0) & (status == 0)
    # ---- 9 checkpoints: route nodes must have fuel within the tank (gap in hops) · hubs on routes get a station
    H = CG["trade"]["refuel_max_hops"]
    for path in route_paths:
        last = 0
        for i in range(1, len(path)):
            if active[path[i]]:
                last = i
                continue
            if i - last >= H:
                c = path[i] if not lethal[path[i]] else (path[i - 1] if i - 1 > last and not lethal[path[i - 1]] else path[i])
                if not active[c]:
                    tier[c], tier_why[c], status[c] = TI["checkpoint"], TW["civ_checkpoint_fuel_gap"], 0
                    active[c] = True
                last = i if c == path[i] else i - 1
    hubs = np.nonzero(((flags & GX.FL_HUB) > 0) & inmain & ~forbid & (tier == 0))[0]
    tier[hubs] = TI["checkpoint"]
    tier_why[hubs] = np.where(traffic[hubs] > 0, TW["civ_station_on_trade_route"], TW["level_checkpoint_on_route"])
    active = (tier > 0) & (status == 0)
    spare = n_out - int(((tier == TI["checkpoint"]) | (tier == TI["mine_lab"])).sum())
    if spare > 0:                                           # remaining outposts: busiest route nodes still without a post
        ri = np.nonzero(route_set & (tier == 0) & ~forbid)[0]
        ri = ri[np.argsort(-traffic[ri], kind="stable")][:spare]
        tier[ri], tier_why[ri] = TI["checkpoint"], TW["level_checkpoint_on_route"]
        active = (tier > 0) & (status == 0)
    spare = n_out - int(((tier == TI["checkpoint"]) | (tier == TI["mine_lab"])).sum())
    if spare > 0:                                           # not enough route nodes for posts: more mines / stations where there is something to work
        m2 = np.nonzero(inmain & ~forbid & (tier == 0) & (mine_cand | odd_ok) & (h_sup >= 0))[0]
        m2 = m2[np.argsort(-(np.minimum(resn, 4)[m2] / 4.0 + 0.5 * jit[m2]), kind="stable")][:spare]
        tier[m2], tier_why[m2] = TI["mine_lab"], TW["level_mine_resource_or_odd"]
        active = (tier > 0) & (status == 0)
    # ---- 10 feeder traffic: every active colony+/mine walks to the nearest route node (people pass there, nowhere else)
    feed = np.zeros(n, np.int16)
    rn = np.nonzero(route_set)[0].tolist()
    if rn:
        dfe, pfe = _dij(n, ipl, indl, eidl, cost, rn)
        for s_ in np.nonzero(active & (tier >= TI["mine_lab"]) & ~route_set)[0].tolist():
            u, steps = s_, 0
            while u >= 0 and not route_set[u] and steps < CG["trade"]["feeder_max_hops"]:
                feed[u] += 1
                u = pfe[u]
                steps += 1
    # ---- 11 population (per tier from the pack's ratios · jittered · faction caps honoured)
    pp = pack["ratios"]["pop_per_tier"]
    pj = nprng(seed, "civ", "pop").random(n)
    lo, hi = CG["pop_jitter"]
    mult = lo * (hi / lo) ** pj
    base_pop = np.zeros(n)
    for tid, key in (("centre", "centre"), ("city", "city"), ("colony", "colony"), ("mine_lab", "outpost"), ("checkpoint", "outpost")):
        m = tier == TI[tid]
        base_pop[m] = pp[key] * CG["tier_pop_mult"][tid] * mult[m]
    cities_all = np.nonzero(tier == TI["city"])[0]
    core = cities_all[np.argsort(-base[cities_all])][:max(1, int(len(cities_all) * CG["core_world_share_of_city"]))] if len(cities_all) else []
    base_pop[core] = pp["core_world"] * mult[core]
    pop = np.where(active, base_pop, 0.0)
    capped = []
    for f, cap_pop in (params.get("pop_cap") or {}).items():
        f = int(f)
        tot = float(pop[owner == f].sum())
        if tot > cap_pop > 0:
            pop[owner == f] *= cap_pop / tot
            capped.append({"faction": f, "from": tot, "to": float(cap_pop), "reasons": ["sane_pop_within_author_cap"]})
    # ---- 12 services (each gate from the pack's civ.services)
    border = (flags & GX.FL_BORDER) > 0
    choke = (flags & GX.FL_CHOKE) > 0
    lv = {tid: k for k, tid in enumerate(tier_ids)}
    SVD = pack["tables"]["civ"]["services"]
    ti = tier.astype(np.int32)
    svc = np.zeros(n, np.uint8)
    def give(name, mask):
        svc[mask & active & (ti >= lv[SVD[name]["min_level"]])] |= SVC_BIT[name]
    give("refuel", np.ones(n, bool))
    give("repair", (ti >= TI["colony"]) | choke)
    metal_n = _nbr_count(g, (resbit & metal_mask) > 0)
    sh_h = pack["tables"]["civ"]["sanity"].get("shipyard_metal_hops", 2)
    metal_near = ((resbit & metal_mask) > 0) | (metal_n > 0)
    if sh_h >= 2:
        metal_near |= _hops(n, ip, ind, np.nonzero((resbit & metal_mask) > 0)[0], sh_h) >= 0
    give("shipyard", metal_near)
    give("market", (traffic > 0) | (tier == TI["centre"]))
    give("customs", choke | border)
    bm = nprng(seed, "civ", "blackmarket").random(n)
    give("black_market", border & (bm < CG["black_market_chance"]))
    give("institution", np.ones(n, bool))
    # ---- 13 dangers (social: ALL gates true) -----------------------------------------------------
    dangers = []
    hops_cust = _hops(n, ip, ind, np.nonzero((svc & SVC_BIT["customs"]) > 0)[0], 99)
    hops_black = _hops(n, ip, ind, np.nonzero((svc & SVC_BIT["black_market"]) > 0)[0], 99)
    cover_feat = np.isin(g.feat, [K["feat"].index(k) for k in CD["pirate"]["cover_kinds"] if k in K["feat"]]) | \
        np.isin(g.star, [K["star"].index(k) for k in CD["pirate"]["cover_kinds"] if k in K["star"]])
    cover = cover_feat | (CD["pirate"]["dead_end_is_cover"] & ((flags & GX.FL_DEAD) > 0))
    pr = nprng(seed, "civ", "pirate").random(n)
    pm_ = pack["tables"]["hazards"]["social"]
    pchance = CD["pirate"]["chance"] * pm_["pirate_base"]["chance_mult"]
    g_trade = (hops_route >= 1) & (hops_route <= CD["pirate"]["near_trade_hops"])
    g_patrol = (hops_cust < 0) | (hops_cust > CD["pirate"]["patrol_hops"])
    g_black = (hops_black >= 0) & (hops_black <= CD["pirate"]["market_hops"])
    for i in np.nonzero(inmain & ~forbid & (traffic == 0) & g_trade & g_patrol & cover & g_black & (pr < pchance) & (tier == 0))[0].tolist():
        dangers.append({"system": i, "kind": "pirate_base", "level": 3, "origin": "gate_pirate_near_trade",
                        "gates": ["gate_pirate_near_trade", "gate_pirate_out_of_patrol", "gate_pirate_cover", "gate_pirate_black_market_reach"],
                        "reasons": ["hazard_social_pirate"]})
    tariff = nprng(seed, "civ", "tariff").random(nf)
    hostile = np.zeros((nf, nf), bool)
    hr = nprng(seed, "civ", "hostile").random((nf, nf))
    for a in range(nf):
        for b in range(a + 1, nf):
            hostile[a, b] = hostile[b, a] = hr[a, b] < CD["war"]["hostile_chance"]
    if nf >= 2 and not hostile.any():                       # a galaxy of factions with no friction would never show a war zone
        a, b = int(np.argmax(hr + hr.T - 9 * np.eye(nf))) // nf, int(np.argmax(hr + hr.T - 9 * np.eye(nf))) % nf
        hostile[a, b] = hostile[b, a] = True
    oa, ob = owner[g.edges[:, 0]], owner[g.edges[:, 1]]
    be = (oa >= 0) & (ob >= 0) & (oa != ob)
    gap_e = np.where(be, np.abs(tariff[np.maximum(oa, 0)] - tariff[np.maximum(ob, 0)]), 0.0)
    gap_n = np.zeros(n)
    np.maximum.at(gap_n, g.edges[:, 0], gap_e)
    np.maximum.at(gap_n, g.edges[:, 1], gap_e)
    host_e = be & hostile[np.maximum(oa, 0), np.maximum(ob, 0)]
    war_n = np.zeros(n, bool)
    war_n[g.edges[host_e].ravel()] = True
    sr = nprng(seed, "civ", "smuggle").random(n)
    schance = CD["smuggling"]["chance"] * pm_["smuggling_ring"]["chance_mult"]
    for i in np.nonzero(border & (gap_n >= CD["smuggling"]["price_gap_min"]) & ((svc & SVC_BIT["customs"]) > 0) & (sr < schance))[0].tolist():
        dangers.append({"system": i, "kind": "smuggling_ring", "level": 2, "origin": "gate_smuggle_border",
                        "gates": ["gate_smuggle_border", "gate_smuggle_price_gap", "gate_smuggle_customs"], "reasons": ["hazard_social_smuggling"]})
    for i in np.nonzero(((flags & GX.FL_DISPUTED) > 0) & war_n)[0].tolist():
        dangers.append({"system": i, "kind": "war_zone", "level": CD["war"]["level"], "origin": "gate_war_disputed",
                        "gates": ["gate_war_disputed", "gate_war_hostile_relation"], "reasons": ["hazard_social_war"]})
    dead = (flags & GX.FL_DEAD) > 0
    forb_nb = _nbr_count(g, forbid) > 0
    dkinds = [K["odd"].index(k) for k in CD["derelict"]["oddities"] if k in K["odd"]]
    for i in np.nonzero(np.isin(g.odd, dkinds) & ex)[0].tolist():
        gates = (["gate_derelict_cut_route"] if (dead[i] or forb_nb[i] or not inmain[i]) else []) + (["gate_derelict_dying_star"] if dying[i] else [])
        if gates:
            dangers.append({"system": i, "kind": "derelict_zone", "level": 2, "origin": gates[0], "gates": gates, "reasons": ["hazard_social_derelict"]})
    dmask = np.zeros(n, np.uint8)
    for d in dangers:
        dmask[d["system"]] |= {"pirate_base": D_PIRATE, "smuggling_ring": D_SMUGGLE, "war_zone": D_WAR, "derelict_zone": D_DERELICT}[d["kind"]]
    # ---- 14 secrets: people do not pass (no route, no feeder) but can reach (main component, <= H hops from a route)
    Hs, Hmin = CS["reach_hops_max"], CS["reach_hops_min"]
    low_ok = inmain & ~forbid & (traffic == 0) & (feed <= CG["trade"]["low_traffic_feed_max"]) & (tier == 0) & (hops_route >= Hmin) & (hops_route <= Hs) & (deg >= 1)
    star_kind = np.array(K["star"] + [""])[g.star]
    feat_kind = np.array(K["feat"] + [""])[g.feat]
    cw = CS["cover_weight"]
    wcov = np.full(n, cw["none"])
    ckind = np.full(n, "none", dtype=object)
    for kid in ("pulsar", "black_hole_stellar", "magnetar"):
        key = f"near_{kid}"
        if key in cw and kid in K["star"]:
            near = (star_kind == kid) | (_nbr_count(g, star_kind == kid) > 0)
            upd = near & (wcov < cw[key])
            wcov[upd], ckind[upd] = cw[key], key
    for kid, w in cw.items():
        if kid.startswith("near_") or kid in ("none", "dead_end"):
            continue
        m = (feat_kind == kid) | (star_kind == kid)
        upd = m & (wcov < w)
        wcov[upd], ckind[upd] = w, kid
    upd = dead & (wcov < cw["dead_end"])
    wcov[upd], ckind[upd] = cw["dead_end"], "dead_end"
    wsum = float(wcov[low_ok].sum())
    target = CS["rate_per_system"] * int(ex.sum()) * smult
    sp = np.where(low_ok, np.minimum(0.5, target * wcov / max(wsum, 1e-9)), 0.0)
    su = nprng(seed, "civ", "secret").random(n)
    secrets, exposed = [], []
    bk = CS["base_kinds"]
    for i in np.nonzero(su < sp)[0].tolist():
        ck = str(ckind[i])
        secrets.append({"id": f"sec{i}", "system": i, "kind": bk[int(h64(seed, "secretkind", i) % len(bk))], "cover": ck, "hops_to_route": int(hops_route[i]),
                        "reasons": ["secret_base_kind", CS["cover_reason"][ck], "secret_reachable_low_traffic", "secret_by_strangeness"]})
    have = {s["system"] for s in secrets}
    for i in np.nonzero((g.odd == vault_i) & ex)[0].tolist() if vault_i >= 0 else []:
        ck = str(ckind[i])
        if low_ok[i]:
            if i not in have:
                secrets.append({"id": f"sec{i}", "system": i, "kind": "vault", "cover": ck, "hops_to_route": int(hops_route[i]),
                                "reasons": ["secret_vault_kind", "oddity_hidden_vault", CS["cover_reason"][ck], "secret_reachable_low_traffic"]})
        else:
            why = ("secret_exposed_on_route" if traffic[i] > 0 or feed[i] > CG["trade"]["low_traffic_feed_max"] else "secret_exposed_inhabited" if tier[i] > 0
                   else "secret_lost_unreachable" if (not inmain[i] or forbid[i]) else "secret_too_far_from_route")
            exposed.append({"id": f"vault{i}", "system": i, "kind": "vault", "reasons": ["oddity_hidden_vault", why]})
    secrets.sort(key=lambda s: s["system"])
    meta = {"routes": routes, "centres": centre_info, "secrets": secrets, "exposed": exposed, "dangers": dangers, "tariff": [float(x) for x in tariff],
            "hostile": hostile.astype(int).tolist(), "counts": {"occupied_target": occ, "n_centre": n_centre, "n_city": n_city, "n_colony": n_colony},
            "capped": capped, "version": VERSION, "build_s": round(time.time() - t0, 3), "seed": str(seed), "n": n, "pack": pack["id"]}
    return CivGalaxy(g, pack, meta, score=score, haz=hz, resbits=resbit, lethal=lethal, tier=tier, tier_why=tier_why, status=status, pop=pop.astype(np.float64),
                     traffic=traffic, etraffic=etraffic, feed=feed, svc=svc, danger=dmask, hops_route=hops_route.astype(np.int16))


# ------------------------------------------------------------------------------------------------ one system
def effects_of(cg, i) -> dict:
    """what strange kinds do to living there / jumping in / sensors (all from the catalog + civ_gen, never hand-listed)"""
    g, kinds = cg.g, cg.pack["catalog_kinds"]
    K = g.meta["kinds"]
    present = [k for k in (g.kind_of(i, "star"), g.kind_of(i, "mult"), g.kind_of(i, "feat"), g.kind_of(i, "odd")) if k]
    S = cg.cfg["galaxy"]["strange"]
    jmode, jr, jwhy = "normal", 1.0, []
    rank = {"normal": 0, "link": 0, "reduced": 1, "stand_off": 2, "forbidden": 3}
    hides, hwhy, other = False, [], []
    for k in present:
        j = kinds[k]["jump"]
        if rank.get(j["mode"], 0) > rank.get(jmode, 0):
            jmode = j["mode"]
        jr = min(jr, float(j["range_mult"]))
        if j["mode"] in JUMP_WHY and JUMP_WHY[j["mode"]] in kinds[k]["reasons"] + [JUMP_WHY[j["mode"]]]:
            jwhy.append(JUMP_WHY[j["mode"]])
        if "jump_nav_disrupted" in kinds[k]["reasons"]:
            jwhy.append("jump_nav_disrupted")
        h = set(kinds[k]["reasons"]) & HIDE_REASONS
        if h:
            hides = True
            hwhy += sorted(h)
        if "pulsar_lighthouse" in kinds[k]["reasons"]:
            other.append("pulsar_lighthouse")
        if k in ("chaotic_triple",):
            other.append("triple_unstable_no_planet")
    hz = {d: int(cg.haz[i][x]) for x, d in enumerate(cg.dims) if cg.haz[i][x] > 0}
    nav = hz.get("nav_disrupt", 0)
    sens = float(S["sensor_range_by_nav"].get(str(nav), 1.0))
    if jmode == "reduced":
        sens = min(sens, jr)
    swhy = (["hazard_sensor_noise"] if nav else []) + (["nebula_sensor_short"] if jmode == "reduced" else []) + hwhy
    open_air = True
    hwhy2 = []
    for d in S["no_open_air_dims"]:
        if hz.get(d, 0) >= S["no_open_air_level"]:
            open_air = False
    if bool(cg.lethal[i]):
        open_air = False
    if not open_air:
        hwhy2 += ["hazard_no_open_air", "civ_open_air_forbidden"]
    max_tier = "mine_lab" if (bool(cg.lethal[i]) or cg.score[i] <= 0.0) else "centre"
    if bool(cg.lethal[i]):
        hwhy2.append("civ_tier_capped_lethal")
    elif cg.score[i] <= 0.0:
        hwhy2.append("civ_seat_orbital_station")
    if jmode == "forbidden" or jmode == "stand_off":
        jwhy.append("hazard_no_jump_zone")
    return {"strange": [k for k in present if kinds[k].get("odd") or any(v >= 3 for v in kinds[k]["hazards"].values()) or kinds[k]["jump"]["mode"] != "normal"],
            "habitation": {"open_air": open_air, "max_tier": max_tier, "reasons": sorted(set(hwhy2))},
            "jump": {"mode": jmode, "range_mult": jr, "no_jump_zone": jmode in ("forbidden", "stand_off"), "reasons": sorted(set(jwhy))},
            "sensors": {"range_mult": sens, "noise": nav, "hides": hides, "reasons": sorted(set(swhy))},
            "hazards": hz, "time_dilation": hz.get("time_dilation", 0), "beacon": "pulsar_lighthouse" in other, "no_planets": "triple_unstable_no_planet" in other,
            "reasons": sorted(set(other) | set(hwhy2) | set(jwhy) | set(swhy))}


def system_civ(cg, i, with_bodies=False, sysd=None) -> dict:
    g = cg.g
    i = int(i)
    tid = cg.tier_id(i)
    st = int(cg.status[i])
    owner = int(g.owner[i])
    ps = cg.pop[i]
    rs = cg.resources_of(i)
    rcodes = {r: ["resource_" + r] for r in rs}
    why_tier = [TIER_WHY[int(cg.tier_why[i])]] if cg.tier[i] > 0 else ["level_none_default"]
    extra = {"centre": ["level_centre_3_entrances"], "city": ["level_city_habitable_good"], "colony": ["level_colony_in_faction_zone"],
             "mine_lab": ["level_mine_within_supply"], "checkpoint": []}.get(tid, [])
    if owner >= 0 and cg.tier[i] > 0:
        extra = extra + ["civ_zone_owner"]
    reasons = list(why_tier) + extra
    if cg.tier[i] > 0:
        reasons.append("civ_pop_split_by_tier" if st == 0 else STATUS_WHY[st])
    tr = float(cg.traffic[i])
    trade = {"traffic": tr, "on_route": tr > 0, "feed": int(cg.feed[i]), "hops_to_route": int(cg.hops_route[i]),
             "reasons": ["eco_route_main", "eco_trade_route_shortest"] if tr > 0 else (["eco_route_feeder"] if cg.feed[i] > 0 else ["eco_off_route_quiet"])}
    if tr > 0 and cg.tier[i] > 0:
        trade["reasons"].append("eco_rich_by_trade")
    svc = {s: [SVC_WHY[s]] for s in cg.services_of(i)}
    if "market" in svc and tr > 0:
        svc["market"].append("eco_rich_by_trade")
    dangers = []
    hz = {d: int(cg.haz[i][x]) for x, d in enumerate(cg.dims) if cg.haz[i][x] >= cg.cfg["danger"]["physical_min_level"]}
    if hz:
        sources = [k for k in (g.kind_of(i, "star"), g.kind_of(i, "mult"), g.kind_of(i, "feat"), g.kind_of(i, "odd")) if k]
        kd = cg.pack["catalog_kinds"]
        for d, lv in hz.items():
            src = next((k for k in sources if kd[k]["hazards"].get(d, 0) > 0), None)
            if src:
                dangers.append({"kind": "physical", "dim": d, "level": lv, "origin": src, "reasons": ["hazard_from_kind", "hazard_" + {"radiation": "radiation", "flare": "flare", "gravity": "gravity", "wind": "stellar_wind",
                                "time_dilation": "time_dilation", "debris": "debris", "nav_disrupt": "nav_disrupt", "tidal": "tidal"}[d]]})
    for d in cg.dangers.get(i, []):
        dangers.append({"kind": d["kind"], "level": d["level"], "origin": d["origin"], "gates": d["gates"], "reasons": d["reasons"] + list(d["gates"])})
    if g.kind_of(i, "odd") in cg.cfg["danger"]["derelict"]["oddities"] and not any(d["kind"] == "derelict_zone" for d in dangers):
        dangers.append({"kind": "salvage_site", "level": 0, "origin": "oddity", "reasons": ["civ_derelict_benign"]})
    sec = cg.secrets.get(i)
    ex = cg.exposed.get(i)
    out = {"id": i, "name": g.name(i), "owner": owner, "owner_name": g.faction_name(owner) if owner >= 0 else None, "tier": tid, "status": st, "status_reason": STATUS_WHY.get(st),
           "pop": float(ps), "resources": rcodes, "trade": trade, "services": svc, "dangers": dangers, "secret": sec, "exposed_secret": ex,
           "effects": effects_of(cg, i), "lethal": bool(cg.lethal[i]), "habit_score": float(cg.score[i]), "reasons": sorted(set(reasons))}
    if with_bodies and sysd is not None:
        out["bodies"] = bodies_civ(cg, sysd, out)
    return out


# ------------------------------------------------------------------------------------------------ bodies of one system
def bodies_civ(cg, sysd, sc=None) -> dict:
    """who sits where in a built system (stellar.build_system): the seat of the system's people, mine sites, nobody"""
    sc = sc or system_civ(cg, sysd["id"])
    tier = sc["tier"]
    bodies = [b for b in sysd["bodies"] if b.get("type") == "planet"]
    moons = [(b, m) for b in bodies for m in b.get("moons", [])]
    out = []
    ti = cg.tier_ids.index(tier)
    active = ti > 0 and sc["status"] == 0
    if ti == 0:
        return {"seat": None, "bodies": [], "reasons": ["level_none_default"], "note": "nobody lives here"}
    res = set(sc["resources"])
    seat, role, why = None, None, None
    hab = sorted([b for b in bodies if b.get("habitable")], key=lambda b: -(b.get("life") != "none") - (b["temp_class"] == "temperate"))
    open_air = sc["effects"]["habitation"]["open_air"]
    if ti >= cg.tier_ids.index("colony"):
        if hab and open_air and not sc["effects"]["no_planets"]:
            seat, role, why = hab[0]["id"], "world", "civ_seat_habitable_world"
        else:
            rock = [b for b in bodies if b["kind"] in ("rocky", "super_earth", "desert", "ice", "lava", "ocean_world")]
            mm = [(b, m) for b, m in moons if m.get("kind") in ("rock_moon", "ice_moon", "volcanic_moon", "habitable_moon", "subsurface_ocean_moon")]
            gas = [b for b in bodies if b["kind"] in ("gas_giant", "ice_giant")]
            if rock and not sc["effects"]["no_planets"]:
                best = min(rock, key=lambda b: abs(b["au"] - 1.0))
                seat, role, why = best["id"], "dome", "civ_seat_dome_on_rock"
            elif mm:
                b, m = mm[0]
                seat, role, why = m.get("id") or f"{b['id']}m", "dome", "civ_seat_dome_on_rock"
            elif gas and tier in ("colony", "city", "centre"):
                seat, role, why = gas[0]["id"], "cloud", "civ_seat_gas_cloud"
            else:
                seat, role, why = "orbit", "station", "civ_seat_orbital_station"
    elif tier == "checkpoint":                             # a post on the route: a station, not a mine
        seat, role, why = "orbit", "station", "civ_station_on_trade_route"
    else:                                                  # mine / lab
        site = None
        for b in bodies:
            if ("ore" in res and b["kind"] in ("rocky", "super_earth", "desert", "lava")) or ("gas" in res and b["kind"] in ("gas_giant", "ice_giant")) or ("water_ice" in res and b["kind"] in ("ice", "ice_giant")):
                site = b["id"]
                break
        if site is None:
            belt = next((o for o in sysd["objects"] if o["id"] == "asteroid_belt"), None)
            site = "asteroid_belt" if (belt and ("ore" in res or "water_ice" in res)) else None
        seat, role, why = (site, "mine", "civ_seat_mine_site") if site else ("orbit", "station", "civ_seat_orbital_station")
    out.append({"id": seat, "role": role, "pop": sc["pop"] if active else 0.0, "reasons": [why] + (["hazard_no_open_air"] if not open_air else [])})
    return {"seat": seat, "role": role, "bodies": out, "reasons": [why]}


# ------------------------------------------------------------------------------------------------ surface of one planet
def _land_labels(s):
    rows, cols = s.rows, s.cols
    lab = np.full(rows * cols, -1, np.int32)
    land = (~s.is_sea).ravel()
    nbl = s.nb.T.tolist()
    k = 0
    for i in np.nonzero(land)[0].tolist():
        if lab[i] >= 0:
            continue
        q = deque([i])
        lab[i] = k
        while q:
            x = q.popleft()
            for j in nbl[x]:
                if j >= 0 and land[j] and lab[j] < 0:
                    lab[j] = k
                    q.append(j)
        k += 1
    return lab.reshape(rows, cols)


def _disk(s, c, r, rad):
    """boolean index arrays (rows, cols) of cells within rad cells of (c, r), columns wrapping"""
    r0, r1 = max(0, r - rad), min(s.rows, r + rad + 1)
    cs = (np.arange(c - rad, c + rad + 1)) % s.cols
    rr, cc = np.meshgrid(np.arange(r0, r1), np.arange(c - rad, c + rad + 1), indexing="ij")
    m = (rr - r) ** 2 + (cc - c) ** 2 <= rad * rad
    return rr[m], (cc[m]) % s.cols


def _cd(s, a, b):
    dc = abs(a[0] - b[0])
    dc = min(dc, s.cols - dc)
    return math.hypot(dc, a[1] - b[1])


def surface_civ(s, system_civ=None, cfg=None, seed=None) -> dict:
    """regions of a planet (the settlements and ruins of a surface.Surface): water / food / trade support (a big city without them
    is cut down and says so), services, ruins explained, dangers with an origin, secrets on cells people do not pass but can reach"""
    C = cfg or _base()
    CS = C["surface"]
    seed = seed if seed is not None else s.seed
    sets = s.settlements
    out = {"settlements": [], "ruins": [], "links": [], "dangers": [], "secrets": [], "reasons": []}
    if not sets and not s.ruins:
        return out
    water_cell = s.is_sea | s.lake | ((s.acc >= s.river_thr) & ~s.is_sea)
    from .surface import BIOME_ORDER, RES
    BI = {b: k for k, b in enumerate(BIOME_ORDER)}
    fert = np.isin(s.biome, [BI[b] for b in CS["fertile_biomes"] if b in BI]) | np.isin(s.resource, [RES.index(r) for r in CS["food_resources"] if r in RES])
    fert &= ~s.is_sea | (s.biome == BI["shallow_sea"])
    lab = _land_labels(s)
    per_cell = CS["food_pop_per_cell"].get(s.tech, 1000)
    # ---- trade graph between settlements: nearest neighbours on the same land within reach
    pts = [(t["c"], t["r"]) for t in sets]
    links = set()
    for a, pa in enumerate(pts):
        near = sorted((( _cd(s, pa, pb), b) for b, pb in enumerate(pts) if b != a and lab[pb[1], pb[0]] == lab[pa[1], pa[0]]))[:2]
        for d, b in near:
            if d <= CS["trade_link_cells"]:
                links.add((min(a, b), max(a, b)))
    deg_ = {a: 0 for a in range(len(sets))}
    for a, b in links:
        deg_[a] += 1
        deg_[b] += 1
    out["links"] = [{"a": sets[a]["id"], "b": sets[b]["id"], "cells": round(_cd(s, pts[a], pts[b]), 1), "reasons": ["civ_trade_link"]} for a, b in sorted(links)]
    big_pop = CS["big_city_pop"]
    for k, t in enumerate(sets):
        c, r = t["c"], t["r"]
        rr, cc = _disk(s, c, r, CS["water_radius"])
        sea_near, lake_near = bool(s.is_sea[rr, cc].any()), bool(s.lake[rr, cc].any())
        riv_near = bool(((s.acc[rr, cc] >= s.river_thr) & ~s.is_sea[rr, cc]).any())
        water_why = "civ_water_coast" if sea_near else "civ_water_river" if riv_near else "civ_water_lake" if lake_near else "civ_water_none"
        port = sea_near or riv_near
        fr, fc = _disk(s, c, r, CS["food_radius"])
        fcells = int(fert[fr, fc].sum())
        cap_local = fcells * per_cell
        trade_n = deg_[k] + (1 if port else 0)
        pop, why, kind = t["pop"], [], t["kind"]
        food_why = "civ_food_local"
        floor = CS["village_cap_pop"]
        if pop >= big_pop:                                 # only a BIG settlement needs water, food and trade to stand (a hamlet makes do)
            if water_why == "civ_water_none":
                pop = floor
                why.append("civ_pop_water_limited")
            if pop > cap_local:
                if trade_n > 0 and pop <= cap_local / max(1e-9, 1 - CS["import_share"]):
                    food_why = "civ_food_import"
                elif trade_n > 0:
                    pop = int(max(floor, cap_local / max(1e-9, 1 - CS["import_share"])))
                    food_why = "civ_food_import"
                    why.append("civ_pop_food_limited")
                else:
                    pop = int(max(cap_local, floor))
                    food_why = "civ_food_short"
                    why.append("civ_pop_food_limited")
            if pop >= big_pop and trade_n == 0:
                pop = big_pop // 2
                why.append("civ_pop_trade_limited")
        elif pop > cap_local:
            food_why = "civ_food_import" if trade_n > 0 else "civ_food_local"
        if why:
            why.append("civ_downgraded_by_sanity")
        if pop < t["pop"]:
            kind = "city" if (kind == "city" and pop >= big_pop) else ("village" if pop >= 30 else "outpost")
        svc = {}
        if pop >= CS["market_min_pop"] and trade_n > 0:
            svc["market"] = ["civ_svc_market_trade", "eco_rich_by_trade"]
        if port and pop >= CS["market_min_pop"]:
            svc["harbor"] = ["civ_svc_harbor_coast"]
        if t.get("capital"):
            svc["garrison"] = ["civ_svc_garrison_capital"]
        if pop >= CS["temple_min_pop"]:
            svc["temple"] = ["civ_svc_temple_city"]
        out["settlements"].append({"id": t["id"], "name": t["name"], "c": c, "r": r, "pop_gen": t["pop"], "pop": int(pop), "kind": kind, "capital": t.get("capital", False),
                                   "water": {"ok": water_why != "civ_water_none", "reasons": [water_why]}, "food": {"cells": fcells, "capacity_local": int(cap_local), "reasons": [food_why]},
                                   "trade": {"links": deg_[k], "port": port, "reasons": ["civ_trade_port"] if port else (["civ_trade_link"] if deg_[k] else ["civ_trade_isolated"])},
                                   "services": svc, "reasons": sorted(set(why + ["civ_pop_split_by_tier"]))})
    # ---- ruins explained: the resource or the river or the war that made people leave
    for t in s.ruins:
        rr, cc = _disk(s, t["c"], t["r"], 2)
        ore = bool(np.isin(s.resource[rr, cc], [RES.index("ore"), RES.index("stone")]).any())
        riv = bool(((s.acc[rr, cc] >= s.river_thr) & ~s.is_sea[rr, cc]).any())
        why = "civ_ruin_ore_exhausted" if ore else "civ_ruin_river_shifted" if riv else "civ_ruin_war" if s.tech == "post_collapse" else "civ_ruin_old_age"
        out["ruins"].append({"id": t["id"], "name": t["name"], "c": t["c"], "r": t["r"], "kind": "abandoned_mine" if ore else "ruin", "reasons": [why] + (["civ_mine_exhausted"] if ore else [])})
    # ---- dangers with an origin: wild fauna where life is dense and people are not · harsh biomes next to settlements · bandits (gates)
    cells_set = set(pts)
    sc_c = CS["secret"]
    if s.bio != "no_life" and bool(s.fauna.any()):
        fa = np.argwhere(s.fauna & ~s.is_sea)
        step = max(1, len(fa) // 12)
        for r_, c_ in fa[::step][:12].tolist():
            if all(_cd(s, (c_, r_), p) > 3 for p in pts) and int(s.life[r_, c_]) >= 2:
                out["dangers"].append({"kind": "wild_fauna", "c": c_, "r": r_, "origin": BIOME_ORDER[int(s.biome[r_, c_])], "reasons": ["hazard_wild_fauna", "surf_life_by_bio_axis"]})
    for (a, b) in sorted(links):                                         # bandits: a bit of road far from any garrison, in cover
        B = CS["bandit"]
        pa, pb = pts[a], pts[b]
        if _cd(s, pa, pb) < 4:
            continue
        mc, mr = int(round((pa[0] + pb[0]) / 2)) % s.cols, int(round((pa[1] + pb[1]) / 2))
        cover = BIOME_ORDER[int(s.biome[mr, mc])] in B["cover_biomes"]
        garr = [pts[k] for k, st in enumerate(out["settlements"]) if "garrison" in st["services"] or st["pop"] >= CS["temple_min_pop"]]
        far = all(_cd(s, (mc, mr), q) >= B["patrol_cells"] for q in garr)
        if cover and far and not s.is_sea[mr, mc] and h64(seed, "bandit", s.pid, a, b) % 100 < B["chance"] * 100:
            out["dangers"].append({"kind": "bandit_camp", "c": mc, "r": mr, "origin": BIOME_ORDER[int(s.biome[mr, mc])], "link": [sets[a]["id"], sets[b]["id"]],
                                   "gates": ["gate_pirate_near_trade", "gate_pirate_out_of_patrol", "gate_pirate_cover"], "reasons": ["hazard_bandit_cover", "hazard_social_pirate"]})
    for st in out["settlements"]:
        b = BIOME_ORDER[int(s.biome[st["r"], st["c"]])]
        if b in CS["harsh_biomes"]:
            out["dangers"].append({"kind": "harsh_climate", "c": st["c"], "r": st["r"], "origin": b, "reasons": [CS["harsh_biomes"][b]]})
    # ---- secrets: land cells on a continent that has people, >= min_dist from every link line / settlement, <= reach_cells from one, in cover
    land_n = int((~s.is_sea).sum())
    nsec = min(sc_c["max"], int(round(sc_c["rate_per_1000_land"] * land_n / 1000.0)))
    if pts and nsec > 0:
        r_ = rng(seed, "civ", "surfsecret", s.pid)
        tried = 0
        lines = [(pts[a], pts[b]) for a, b in links]
        while len(out["secrets"]) < nsec and tried < 400:
            tried += 1
            c_, rw = int(r_.random() * s.cols), int(r_.random() * s.rows)
            if s.is_sea[rw, c_] or s.lake[rw, c_]:
                continue
            bn = BIOME_ORDER[int(s.biome[rw, c_])]
            if bn not in sc_c["cover_biomes"]:
                continue
            same = [p for p in pts if lab[p[1], p[0]] == lab[rw, c_]]
            if not same:
                continue
            dmin = min(_cd(s, (c_, rw), p) for p in same)
            dline = min([_seg_dist(s, (c_, rw), a_, b_) for a_, b_ in lines] + [dmin])
            if dline < sc_c["min_dist_link"] or dmin > sc_c["reach_cells_max"]:
                continue
            out["secrets"].append({"id": f"sec_{c_}_{rw}", "c": c_, "r": rw, "biome": bn, "kind": "hidden_camp", "dist_to_settlement": round(dmin, 1), "dist_to_route": round(dline, 1),
                                   "reasons": ["secret_base_kind", sc_c["cover_biomes"][bn], "secret_reachable_low_traffic"]})
    out["reasons"] = sorted({c for sct in ("settlements", "ruins", "dangers", "secrets", "links") for x in out[sct] for c in _codes_in(x)})
    return out


def _seg_dist(s, p, a, b):
    """distance in cells from p to the segment a-b (columns wrap: shift everything near p's column)"""
    def sh(x):
        dc = x[0] - p[0]
        if dc > s.cols / 2:
            dc -= s.cols
        elif dc < -s.cols / 2:
            dc += s.cols
        return (dc, x[1] - p[1])
    ax, ay = sh(a)
    bx, by = sh(b)
    dx, dy = bx - ax, by - ay
    L = dx * dx + dy * dy
    t = 0.0 if L == 0 else max(0.0, min(1.0, (-ax * dx - ay * dy) / L))
    return math.hypot(ax + t * dx, ay + t * dy)


def _codes_in(x):
    out = []
    if isinstance(x, dict):
        for k, v in x.items():
            if k in ("reasons", "gates"):
                out += [c for c in v if isinstance(c, str)]
            elif isinstance(v, dict):
                out += _codes_in(v)
    return out


def all_codes(sc) -> set:
    """every reason code in a system_civ / surface_civ result (walks reasons / gates lists)"""
    out = set()
    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ("reasons", "gates") and isinstance(v, list):
                    out.update(c for c in v if isinstance(c, str))
                else:
                    walk(v)
        elif isinstance(x, list):
            for y in x:
                walk(y)
    walk(sc)
    return out
