"""Surface layer (MAPGEN G2): "think in hexes" - the truth of a planet is a hex grid (~100 km cells, offset rows, columns wrap
round the planet) and is only ever *drawn* smooth (render_raster.py). Order: plates -> elevation -> temperature (latitude /
elevation) -> moisture from the sea -> rivers downhill (priority-flood: every river reaches the sea or a lake) -> biomes ->
resources -> life -> settlements -> ruins. Sea level is set from the pack's land share (quantile = exact). The era has two
axes: biology (from the system age) x technology (eras.json). Pure + deterministic (seedrng); nothing touches a save.

    planet = system["bodies"][i]                       # from stellar.build_system
    s = surface.build_surface("pulsar-4127", planet, pack, tech="medieval")      # whole-planet truth (cacheable)
    s.cell(c, r)                -> truth of one hex                 surface.zoom(s, c, r) -> 10x10 sub-cells of ~10 km, lazily
"""
import hashlib
import heapq
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import adjust as A
from . import names
from .hexnoise import blur, clip01, fbm, hash2, up
from .seedrng import h64, nprng, rng

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
VERSION = 2
SEA = 0.5
BIOME_ORDER = ["deep_sea", "shallow_sea", "ice_cap", "alpine_peak", "mountain", "tundra", "desert", "grassland", "rainforest", "temperate_forest", "wetland"]
BI = {b: i for i, b in enumerate(BIOME_ORDER)}
RES = ["none", "fertile_soil", "timber", "ore", "stone", "fuel", "fish", "fresh_water"]
RES_TH = {"none": "ไม่มี", "fertile_soil": "ดินดี", "timber": "ไม้", "ore": "แร่", "stone": "หิน", "fuel": "เชื้อเพลิง", "fish": "ปลา", "fresh_water": "น้ำจืด"}


class NoSurface(ValueError):
    """gas / ice giants have cloud layers, not a surface map (a different layer, later)"""


@lru_cache(maxsize=1)
def _base_kinds() -> dict:
    return json.loads((DATA / "surface_kinds.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _base_eras() -> dict:
    return json.loads((DATA / "eras.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _base_gen() -> dict:
    return json.loads((DATA / "stellar_gen.json").read_text(encoding="utf-8"))


def _kinds() -> dict:
    return A.table("surface_kinds", _base_kinds)


def _eras() -> dict:
    return A.table("eras", _base_eras)


def _gen() -> dict:
    return A.table("stellar_gen", _base_gen)


def tech_era(tech_id, pack=None) -> dict:
    with A.using(pack if pack is not None else A.active_pack()):
        return next(e for e in _eras()["axis_tech"] if e["id"] == tech_id)


def surface_kind_for(body, pack=None) -> str:
    """first surface kind of surface_kinds.json whose rules_when matches (gas giants first, then the file order)"""
    with A.using(pack if pack is not None else A.active_pack()):
        return _surface_kind_for(body)


def _surface_kind_for(body) -> str:
    k = body.get("kind")
    if k in ("gas_giant", "ice_giant", "hot_jupiter"):
        return "gas_giant_layer"
    rot = body.get("rotation") or {}
    for sk in _kinds()["surface_kinds"]:
        w = sk["rules_when"]
        if "terraformed" in w and body.get("terraformed") in w["terraformed"]:
            return sk["id"]
        if "rotation" in w:
            if rot.get("locked") and "tidal_locked" in w["rotation"]:
                return sk["id"]
            continue
        ok = True
        if "planet_kinds" in w:
            ok &= k in w["planet_kinds"]
        if "atmosphere" in w:
            ok &= body.get("atmosphere") in w["atmosphere"]
        if "water" in w:
            ok &= body.get("water") in w["water"]
        if ok and set(w) <= {"planet_kinds", "atmosphere", "water"}:
            return sk["id"]
    return "earthlike"


def land_share_for(pack, planet) -> float:
    with A.using(pack):
        return _land_share_for(pack, planet)


def _land_share_for(pack, planet) -> float:
    G = _gen()["surface"]
    base = ((pack or {}).get("extra") or {}).get("land_share")
    if base is None:
        base = _kinds()["land_share_default"]
    w = planet.get("water", "partial_sea")
    if w == "global_ocean":
        return G["land_share_global_ocean"]
    if w in ("none", "ice_covered", "subsurface_ocean"):
        return G["land_share_dry"]
    return float(base)


def bio_axis(planet) -> str:
    return planet.get("bio") or "no_life"


# ------------------------------------------------------------------------------------------------ hex grid
def hex_neighbors(rows, cols):
    """(6, rows*cols) int array of neighbour indices (odd-r offset rows, columns wrap, no wrap over the poles: -1)"""
    r_, c_ = np.mgrid[0:rows, 0:cols]
    o = r_ & 1
    out = []
    for k in range(6):
        dc = [1, -1, o, o - 1, o, o - 1][k]
        dr = [0, 0, -1, -1, 1, 1][k]
        rr, cc = r_ + dr, (c_ + dc) % cols
        idx = np.where((rr >= 0) & (rr < rows), rr * cols + cc, -1)
        out.append(idx.ravel())
    return np.stack(out)


class Surface:
    def __init__(self, **kw):
        self.__dict__.update(kw)

    def cell(self, c, r) -> dict:
        i = (r, c % self.cols)
        return {"c": c % self.cols, "r": r, "elev": float(self.elev[i]), "temp": float(self.temp[i]), "moist": float(self.moist[i]),
                "biome": BIOME_ORDER[int(self.biome[i])], "lake": bool(self.lake[i]), "river": bool(self.acc[i] >= self.river_thr and not self.is_sea[i]),
                "resource": RES[int(self.resource[i])], "life": int(self.life[i]), "fauna": bool(self.fauna[i])}

    def is_land(self, c, r) -> bool:
        return not self.is_sea[r, c % self.cols]

    def land_fraction(self) -> float:
        return float((~self.is_sea).mean())

    def neighbors(self, c, r):
        idx = r * self.cols + c % self.cols
        return [(int(j % self.cols), int(j // self.cols)) for j in self.nb[:, idx] if j >= 0]

    def km_between(self, c1, r1, c2, r2) -> float:
        dc = abs(c1 - c2)
        dc = min(dc, self.cols - dc)
        lat = (r1 + r2) / 2 / self.rows - 0.5
        return math.hypot(dc * math.cos(lat * math.pi) * self.cell_km, (r1 - r2) * self.cell_km)

    def cell_of(self, name):
        return next((s for s in self.settlements if s["name"] == name), None)

    def continents(self):
        if self._continents is None:
            self._continents = _continents(self)
        return self._continents


# ------------------------------------------------------------------------------------------------ build
def classify(elev, temp, moist, lake=None):
    """biome index array from elevation / temperature / moisture (rules of surface_kinds.json biomes, vectorised)"""
    out = np.full(elev.shape, BI["grassland"], np.uint8)
    land = elev > SEA
    forest = np.where(temp < 0.65, BI["temperate_forest"], BI["grassland"])
    out = np.where(moist >= 0.48, forest, out)
    out = np.where((temp >= 0.65) & (moist >= 0.6), BI["rainforest"], out)
    out = np.where((temp >= 0.55) & (moist < 0.4), BI["desert"], out)
    out = np.where((elev < 0.545) & (moist > 0.74) & (temp > 0.3), BI["wetland"], out)
    out = np.where(temp < 0.3, BI["tundra"], out)
    out = np.where(elev > 0.66, BI["mountain"], out)
    out = np.where((elev > 0.80) | ((temp < 0.15) & (elev > 0.55)), BI["alpine_peak"], out)
    out = np.where(temp < 0.15, BI["ice_cap"], out)
    out = np.where((elev > 0.80), BI["alpine_peak"], out)
    deep = (SEA - elev) > _gen()["surface"]["sea_deep_depth"]
    sea = np.where(deep, BI["deep_sea"], BI["shallow_sea"])
    out = np.where(land, out, sea)
    if lake is not None:
        out = np.where(lake & land, BI["shallow_sea"], out)
    return out.astype(np.uint8)


def _cache_key(seed, planet, pack, tech, bio, land_share, cityform=None) -> str:
    from . import packs as _p
    parts = [VERSION, str(seed), planet.get("id"), planet.get("kind"), planet.get("radius_earth"), planet.get("temp_k"), planet.get("water"),
             planet.get("atmosphere"), planet.get("surface_kind"), planet.get("rotation"), tech, bio, round(land_share, 4),
             _p.signature(pack) if pack else ""]
    if cityform is not None:                              # CF1: population-driven cities. Absent = the old key, byte for byte
        pop = cityform.get("pop")
        parts.append("cf1:" + ("auto" if not pop else f"{float(pop):.6g}"))
    key = json.dumps(parts, sort_keys=True, default=str)
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def build_surface(seed, planet, pack=None, tech="medieval", bio=None, land_share=None, cache_dir=None, pid=None, cityform=None) -> Surface:
    """whole-planet truth. `bio` overrides the biology axis (author sets it); tech = id from eras.json axis_tech.
    `cityform` (CF1): None = the old land-cell settlement count; {"pop": planet population | None} = population-driven cities (new worlds only)."""
    with A.using(pack):
        return _build_surface(seed, planet, pack=pack, tech=tech, bio=bio, land_share=land_share, cache_dir=cache_dir, pid=pid, cityform=cityform)


def _build_surface(seed, planet, pack=None, tech="medieval", bio=None, land_share=None, cache_dir=None, pid=None, cityform=None) -> Surface:
    G = _gen()["surface"]
    skind = planet.get("surface_kind") or surface_kind_for(planet)
    if skind == "gas_giant_layer":
        raise NoSurface(planet.get("id"))
    pid = pid if pid is not None else planet.get("id", "p")
    bio = bio or bio_axis(planet)
    ls = land_share if land_share is not None else land_share_for(pack, planet)
    ck = _cache_key(seed, planet, pack, tech, bio, ls, cityform)
    if cache_dir:
        got = _cache_load(Path(cache_dir), ck)
        if got is not None:
            return got
    R_km = G["earth_radius_km"] * float(planet.get("radius_earth", 1.0))
    rows = int(max(40, min(G["max_rows"], round(math.pi * R_km / G["cell_km"]))))
    cols = rows * 2
    cell_km = math.pi * R_km / rows
    base = (seed, "surf", pid)
    nb = hex_neighbors(rows, cols)
    ys, xs = np.mgrid[0:rows, 0:cols].astype(np.float32)
    X, Y = (xs + 0.5 * (ys % 2) + 0.5) / cols, (ys + 0.5) / rows
    wx, wy = fbm(cols, rows, 3, 3, base, "wx", True) - 0.5, fbm(cols, rows, 3, 3, base, "wy", True) - 0.5
    X2, Y2 = (X + 0.16 * wx) % 1.0, Y + 0.16 * wy
    NP, NC = G["plates"]["count"], G["plates"]["continental"]
    pr = nprng(*base, "plates")
    px, py = pr.random(NP), 0.08 + 0.84 * pr.random(NP)
    cont = np.zeros(NP, bool)
    cont[:NC] = True
    d = np.stack([np.hypot(np.minimum(np.abs(X2 - px[i]), 1 - np.abs(X2 - px[i])) * 2, Y2 - py[i]) for i in range(NP)])
    order = np.argsort(d, 0)
    i1, i2 = order[0], order[1]
    d1 = np.take_along_axis(d, order[:1], 0)[0]
    d2 = np.take_along_axis(d, order[1:2], 0)[0]
    bl = blur(np.where(cont[i1], 1.0, 0.0).astype(np.float32), max(2, int(round(8 * (cols / 96) ** 2))))
    # ridge: sum over every other plate (symmetric in the pair) so it stays continuous where the 1st/2nd-nearest plate swap (no hard lines)
    rsum = np.zeros_like(d1)
    for j in range(NP):
        gapj = d[j] - d1
        fac = np.where(cont[i1] | cont[j], 1.0, 0.45)
        rsum += np.where(i1 == j, 0.0, fac * np.exp(-gapj / 0.03))
    ridge = np.minimum(rsum, 1.0) * clip01(fbm(cols, rows, 7, 2, base, "ridge", True) * 1.6 - 0.3)
    raw = 0.30 * bl + 0.16 * ridge + 1.0 * fbm(cols, rows, 4, 5, base, "raw", True)
    ls = float(min(max(ls, 0.0), 1.0))
    if ls >= 0.999:
        sea_raw = raw.min() - 1.0
    else:
        sea_raw = float(np.quantile(raw, 1.0 - ls))
    lo, hi = raw.min(), raw.max()
    elev = np.where(raw > sea_raw, 0.5 + 0.42 * (np.maximum(raw - sea_raw, 0) / max(hi - sea_raw, 1e-9)) ** 1.15,
                    0.5 - 0.3 * (np.maximum(sea_raw - raw, 0) / max(sea_raw - lo, 1e-9)) ** 0.7).astype(np.float32)
    is_sea = elev <= SEA
    # temperature: latitude (or distance from the sub-stellar point when tidally locked) and elevation; shifted by the planet's real mean temperature
    PT = _gen()["planet_temp"]
    shift = (float(planet.get("temp_k", PT["earth_mean_k"])) - PT["earth_mean_k"]) * PT["shift_per_k"]
    lat = np.abs(Y - 0.5) * 2
    if (planet.get("rotation") or {}).get("locked"):
        dd = np.hypot((X - 0.5) * 2, (Y - 0.5) * 2) / 1.4
        t0 = 1.05 - dd ** 1.2 * 1.4
        treason = "rotation_tidal_locked"
    else:
        t0 = 1 - lat ** 1.3 * 1.1
        treason = "surf_temp_lat_elev"
    temp = (t0 - np.maximum(0, elev - 0.62) * 1.6 + shift).astype(np.float32)
    if ls >= 0.999 or planet.get("atmosphere") == "none":
        moist = np.full((rows, cols), 0.04 if planet.get("water") == "none" else 0.15, np.float32)
    else:
        oceanprox = blur(1.0 - (~is_sea).astype(np.float32), max(2, int(round(4 * (cols / 96) ** 2))))
        moist = clip01(0.55 * fbm(cols, rows, 5, 3, base, "moist", True) + 0.55 * oceanprox + 0.1 * (lat < 0.25)).astype(np.float32)
        if skind == "desert":
            moist = (moist * 0.3).astype(np.float32)
    # rivers: priority flood from the sea. every land cell drains to the sea; basins that cannot drain fill up as lakes
    flow = np.full(rows * cols, -1, np.int64)
    ef = elev.ravel().astype(np.float64) + np.arange(rows * cols) * 1e-10
    sea_f = is_sea.ravel()
    filled = ef.copy()
    acc = np.zeros(rows * cols, np.float64)
    order_pop = []
    river_cells, rivers = np.zeros(rows * cols, bool), []
    lake = np.zeros(rows * cols, bool)
    river_thr = float("inf")
    if sea_f.any() and not sea_f.all():
        visited = sea_f.copy()
        nbl = nb.T.tolist()
        heap = [(ef[i], i) for i in np.nonzero(sea_f)[0].tolist() if any(j >= 0 and not sea_f[j] for j in nbl[i])]
        heapq.heapify(heap)
        while heap:
            e, i = heapq.heappop(heap)
            for j in nbl[i]:
                if j >= 0 and not visited[j]:
                    visited[j] = True
                    fl = max(ef[j], e + 1e-12)
                    filled[j] = fl
                    flow[j] = i
                    heapq.heappush(heap, (fl, j))
                    order_pop.append(j)
        lake = (filled - ef > 0.006) & ~sea_f
        rain = (np.where(sea_f, 0.0, moist.ravel() ** 1.2 * (temp.ravel() > 0.1))).astype(np.float64)
        acc = rain.copy()
        for j in reversed(order_pop):
            acc[flow[j]] += acc[j]
        landacc = acc[~sea_f]
        river_thr = float(np.quantile(landacc, G["rain_river_quantile"])) if landacc.size else float("inf")
        rivers = _extract_rivers(rows, cols, nbl, flow, acc, sea_f, river_thr, G)
        for rv in rivers:
            for (c, r) in rv:
                river_cells[r * cols + c] = True
    elev2 = elev
    lake2 = lake.reshape(rows, cols)
    biome = classify(elev2, temp, moist, lake2)
    resource = _resources(seed, pid, rows, cols, biome, elev2, moist, acc.reshape(rows, cols), river_thr, is_sea, lake2)
    life, fauna = _life(seed, pid, biome, bio, rows, cols)
    s = Surface(seed=seed, pid=pid, rows=rows, cols=cols, cell_km=cell_km, elev=elev2, temp=temp, moist=moist, biome=biome, lake=lake2,
                is_sea=is_sea, flow=flow.reshape(rows, cols), acc=acc.reshape(rows, cols).astype(np.float32), river_thr=river_thr, rivers=rivers,
                resource=resource, life=life, fauna=fauna, nb=nb, bio=bio, tech=tech, land_share=ls, sea_raw=sea_raw, surface_kind=skind,
                settlements=[], ruins=[], _continents=None, key=ck,
                reasons=sorted({"surf_sea_from_land_share", treason, "surf_moist_from_sea", "surf_plates_ridge", "surf_resource_by_biome", "surf_life_by_bio_axis"}
                               | ({"surf_river_downhill", "surf_lake_depression"} if rivers else set())
                               | {_kinds()["surface_kinds"][[k["id"] for k in _kinds()["surface_kinds"]].index(skind)]["reasons"][0]}))
    _settle(s, seed, pid, tech, bio, cityform)
    if cache_dir:
        _cache_save(Path(cache_dir), ck, s)
    return s


def _extract_rivers(rows, cols, nbl, flow, acc, sea_f, thr, G):
    """follow the flow from every river source down to the sea; a path that meets an earlier river stops there (joins it)"""
    isr = (acc >= thr) & ~sea_f
    has_up = np.zeros(rows * cols, bool)
    for i in np.nonzero(isr)[0].tolist():
        j = flow[i]
        if j >= 0 and isr[j]:
            has_up[j] = True
    srcs = [i for i in np.nonzero(isr)[0].tolist() if not has_up[i]]
    # trace from the source with the largest final flow first so the main stems are whole and branches join them
    def tail_acc(i):
        return acc[i]
    srcs.sort(key=lambda i: -acc[i])
    seen = set()
    out = []
    for s0 in srcs:
        path = []
        i = s0
        joined = False
        while i >= 0:
            path.append((i % cols, i // cols))
            if sea_f[i]:
                break
            if i in seen and len(path) > 1:
                joined = True
                break
            seen.add(i)
            i = int(flow[i])
        if len(path) >= G["river_min_len"] or (joined and len(path) >= 3):
            out.append(path)
    out.sort(key=lambda p: -len(p))
    return out[:G["river_max_count"]]


def _resources(seed, pid, rows, cols, biome, elev, moist, acc, thr, is_sea, lake):
    rn = fbm(cols, rows, 24, 2, (seed, "surf", pid), "res", True)
    rn2 = fbm(cols, rows, 9, 2, (seed, "surf", pid), "res2", True)
    res = np.zeros((rows, cols), np.uint8)
    land = ~is_sea
    B = biome
    res = np.where(land & np.isin(B, [BI["grassland"], BI["temperate_forest"], BI["rainforest"], BI["wetland"]]), RES.index("fertile_soil"), res)
    res = np.where(land & np.isin(B, [BI["temperate_forest"], BI["rainforest"]]) & (rn > 0.45), RES.index("timber"), res)
    res = np.where(land & np.isin(B, [BI["mountain"], BI["alpine_peak"]]), RES.index("stone"), res)
    res = np.where(land & np.isin(B, [BI["mountain"], BI["alpine_peak"], BI["tundra"], BI["desert"]]) & (rn > 0.56), RES.index("ore"), res)
    res = np.where(land & (B != BI["ice_cap"]) & (rn2 > 0.66) & (rn < 0.5), RES.index("fuel"), res)
    res = np.where(land & (acc >= thr), RES.index("fresh_water"), res)
    res = np.where(B == BI["shallow_sea"], RES.index("fish"), res)
    return res.astype(np.uint8)


def _life(seed, pid, biome, bio, rows, cols):
    base = {"deep_sea": 1, "shallow_sea": 2, "ice_cap": 0, "alpine_peak": 0, "mountain": 1, "tundra": 1, "desert": 1, "grassland": 2, "rainforest": 3, "temperate_forest": 3, "wetland": 3}
    tab = np.array([base[b] for b in BIOME_ORDER], np.int8)
    dens = tab[biome]
    sea = np.isin(biome, [BI["deep_sea"], BI["shallow_sea"]])
    order = ["no_life", "microbial", "marine", "land_plants", "megafauna", "mammal_diverse", "sapient_life"]
    lv = order.index(bio) if bio in order else 0
    if lv == 0:
        dens = np.zeros_like(dens)
    elif lv == 1:
        dens = np.minimum(dens, 1)
    elif lv == 2:
        dens = np.where(sea, dens, 0)
    fn = fbm(cols, rows, 14, 2, (seed, "surf", pid), "fauna", True)
    fauna = (lv >= 4) & (dens >= 2) & (~sea) & (fn > 0.42)
    return dens.astype(np.int8), fauna


# ------------------------------------------------------------------------------------------------ settlements + ruins
def _score(s, seed, tech_def):
    w = tech_def["siting_weights"]
    rows, cols = s.rows, s.cols
    land = ~s.is_sea
    coast = np.zeros((rows, cols), bool)
    for k in range(6):
        idx = s.nb[k].reshape(rows, cols)
        sea_n = np.where(idx >= 0, s.is_sea.ravel()[np.maximum(idx, 0)], False) | np.where(idx >= 0, s.lake.ravel()[np.maximum(idx, 0)], False)
        coast |= sea_n
    coast &= land
    river = (s.acc >= s.river_thr) & land
    water = np.maximum(coast * 0.9, river * 1.0)
    water = np.maximum(water, blur(water.astype(np.float32), 3) * 2.2).clip(0, 1)
    food = clip01((s.moist - 0.25) * 1.6) * clip01((s.temp - 0.2) * 2.0) * clip01((0.7 - s.elev) * 8)
    food = np.maximum(food, 0.0)
    defense = clip01((s.elev - 0.54) / 0.1) * clip01((0.7 - s.elev) / 0.05)
    trade = np.maximum(coast * 0.8, river * 0.6) + clip01(s.acc / max(s.river_thr * 4, 1e-9)) * 0.4 if np.isfinite(s.river_thr) else coast * 0.8
    resv = np.isin(s.resource, [RES.index("ore"), RES.index("fuel"), RES.index("stone")]).astype(np.float32)
    resv = blur(resv, 2)
    flat = 1.0 - clip01(np.abs(s.elev - blur(s.elev, 2)) * 30)
    sc = (w["water"] * water + w["food"] * food + w["defense"] * defense + w["trade"] * np.clip(trade, 0, 1.2) + w["resources"] * resv + w["connectivity"] * flat)
    sc = sc + 0.12 * fbm(cols, rows, 20, 2, (seed, "surf", s.pid), "site", True)
    cfg = _gen()["surface"]["settlement"]
    ok = land & (~s.lake) & (s.elev <= cfg["max_elev"]) & (s.temp >= cfg["min_temp"]) & ~np.isin(s.biome, [BI["alpine_peak"], BI["ice_cap"], BI["mountain"]])
    ok[:4], ok[-4:] = False, False
    return np.where(ok, sc, -1.0)


def _cf_estimate_pop(s, tech) -> float:
    """CF1: no body population given -> what the land can feed (same fertile-cell count as civ.surface_civ x food_pop_per_cell)"""
    from . import civ
    CS = civ.cfg_for(A.active_pack())["surface"]
    fert = np.isin(s.biome, [BI[b] for b in CS["fertile_biomes"] if b in BI]) | np.isin(s.resource, [RES.index(r) for r in CS["food_resources"] if r in RES])
    fert &= ~s.is_sea | (s.biome == BI["shallow_sea"])
    return float(fert.sum()) * float(CS["food_pop_per_cell"].get(tech, 1000))


def _cf_plan(s, seed, pid, tech, cityform, cfg):
    """CF1: (pop list by rank, spacing list by rank, info). Zipf P_k = P1/k^q over the urban population U, P1 solved so the full
    series sums to U, series length N = ranks that stay >= village_floor; primate city for young colonies."""
    CF = cfg["cityform"]
    P = cityform.get("pop")
    est = False
    if not P or P <= 0:
        P, est = _cf_estimate_pop(s, tech), True
    share = float(CF["urban_share"].get(tech, CF["urban_share_default"]))
    U = P * share
    q = CF["q_min"] + (CF["q_max"] - CF["q_min"]) * rng(seed, "surf", pid, "cf1q").random()
    nmax = int(CF["max_n_full"])
    k = np.arange(1, nmax + 1, dtype=np.float64)
    w = k ** -q
    H = np.cumsum(w)
    okn = (U * w / H) >= CF["village_floor"]
    n_full = max(1, int(okn.sum()))
    p1z = U / float(H[n_full - 1])
    p1 = p1z
    prim = tech in CF["primate_techs"] and n_full > 1
    if prim:
        p1 = min(p1z * CF["primate_mult"], 0.9 * U)
    n_keep = max(1, min(n_full, int(cfg["max_count"])))
    pops = [p1 * float(w[0])]
    if n_keep > 1:
        scale = (U - p1) / max(U - p1z, 1e-9) if prim else 1.0
        pops += [p1z * float(w[j]) * scale for j in range(1, n_keep)]
    base_sp = cfg["min_spacing_cells"] * CF["spacing_mult"]
    sps = [max(2, int(round(base_sp * (pk / pops[0]) ** CF["spacing_exp"]))) for pk in pops]
    info = {"pop": round(float(P), 1), "estimated": est, "urban_share": share, "urban": round(float(U), 1), "q": round(q, 4), "n_full": n_full,
            "p1": round(float(pops[0]), 1), "primate": bool(prim)}
    return pops, sps, info


def _settle(s, seed, pid, tech, bio, cityform=None):
    """cities / villages by the era's siting weights + rank-size populations; ruins = other good sites of an earlier age"""
    s.settlements, s.ruins = [], []
    cfg = _gen()["surface"]["settlement"]
    if bio != "sapient_life":
        s.reasons = sorted(set(s.reasons) | {"surf_no_settlers"})
        return
    tdef = tech_era(tech)
    sc = _score(s, seed, tdef)
    land_cells = int((~s.is_sea).sum())
    n = int(max(cfg["min_count"], min(cfg["max_count"], land_cells // cfg["per_land_cells"])))
    flat = sc.ravel()
    spacing = cfg["min_spacing_cells"]
    cf_pops = cf_sps = sp_of = None
    chosen = []
    if cityform is not None:
        cf_pops, cf_sps, cf_info = _cf_plan(s, seed, pid, tech, cityform, cfg)
        n = len(cf_pops)
        cand = np.argsort(-flat)[: max(n * 60, 600)]
        cand = [int(i) for i in cand if flat[i] > 0.0]
        cc = np.array([i % s.cols for i in cand], dtype=np.float64)
        rr = np.array([i // s.cols for i in cand], dtype=np.float64)
        sp_of = {}
        for k in range(n):                                # rank k takes the best site at least spacing_k from every bigger city
            if chosen:
                dc = np.abs(cc[:, None] - np.array([x[0] for x in chosen])[None, :])
                dc = np.minimum(dc, s.cols - dc)
                dd = np.hypot(dc, rr[:, None] - np.array([x[1] for x in chosen])[None, :]).min(1)
                okm = dd >= cf_sps[k]
            else:
                okm = np.ones(len(cand), bool)
            if not okm.any():
                break
            j = int(np.argmax(okm))
            chosen.append((int(cc[j]), int(rr[j])))
            sp_of[chosen[-1]] = cf_sps[k]
    else:
        cand = np.argsort(-flat)[: max(n * 60, 600)]
        cand = [int(i) for i in cand if flat[i] > 0.0]
        for i in cand:
            c, r = i % s.cols, i // s.cols
            if all(_cdist(s, c, r, c2, r2) >= spacing for c2, r2 in chosen):
                chosen.append((c, r))
            if len(chosen) >= n:
                break
    ruin_share = cfg["ruin_share_post_collapse"] if tech == "post_collapse" else cfg["ruin_share"]
    n_ruin = int(round(n * ruin_share))
    ruins = []
    for i in cand:
        if len(ruins) >= n_ruin:
            break
        c, r = i % s.cols, i // s.cols
        if (c, r) in chosen:
            continue
        if all(_cdist(s, c, r, c2, r2) >= spacing // 2 + 1 for c2, r2 in chosen + ruins):
            ruins.append((c, r))
    if len(chosen) > 3:                                   # the capital is a low-lying (often coastal) city, not a mountain keep
        def quality(ct):
            c, r = ct
            cs = [(c + dc) % s.cols for dc in range(-6, 7)]
            blk_e = s.elev[max(r - 6, 0):r + 7][:, cs]
            sea_f = float((blk_e <= SEA).mean())
            return -float(blk_e.mean()) + (1.5 if 0.04 < sea_f < 0.5 else 0.0) - abs((r / s.rows) - 0.5) * 0.4
        n_top = max(3, len(chosen) // 2)
        best = max(range(n_top), key=lambda i: quality(chosen[i]))
        chosen.insert(0, chosen.pop(best))
    lo, hi = tdef["largest_city_pop"]
    top = math.sqrt(lo * hi)
    ex = _eras()["city_rules"]["rank_size_exponent"]
    sets = _gen()["surface"]["name_sets_by_tech"]
    set_id = sets.get(tech, "frontier_colony")
    n_city = max(3, len(chosen) // 6)
    if cf_pops is not None:
        CF = cfg["cityform"]
        dens = float(CF["mean_density"].get(tech, CF["mean_density_default"]))
        urban_sum = 0
    for k, (c, r) in enumerate(chosen, start=1):
        pop = int(top / k ** ex) if cf_pops is None else int(round(cf_pops[k - 1]))
        kind = "city" if k <= n_city else "village" if pop >= 30 else "outpost"
        row = {"id": f"t{k}", "name": names.make(seed, f"town:{pid}:{k}", set_id), "c": c, "r": r, "pop": pop, "kind": kind,
               "capital": k == 1, "biome": BIOME_ORDER[int(s.biome[r, c])], "elev": float(s.elev[r, c]),
               "why": ["surf_city_siting", "surf_city_not_on_peak"] + list(tdef["settle_reasons"])}
        if cf_pops is not None:                           # CF1 + Clark L0: built-up area and core density of the city
            row["area_km2"] = round(pop / dens, 3)
            row["core_density"] = round(dens * CF["clark_core_mult"], 1)
            row["spacing"] = sp_of[(c, r)]
            urban_sum += pop
        s.settlements.append(row)
    if cf_pops is not None:
        cf_info["n"] = len(s.settlements)
        cf_info["overflow"] = round(max(0.0, cf_info["urban"] - urban_sum), 1)      # urban people of the ranks that did not become a place (cap / no room)
        cf_info["urban_sum"] = urban_sum
        s.cityform = cf_info
        s.rural_pop = round(max(0.0, cf_info["pop"] - urban_sum), 1)                 # everyone who is not in a listed city (non-urban + overflow)
    for k, (c, r) in enumerate(ruins, start=1):
        s.ruins.append({"id": f"x{k}", "name": names.make(seed, f"ruin:{pid}:{k}", "frontier_colony"), "c": c, "r": r, "biome": BIOME_ORDER[int(s.biome[r, c])],
                        "why": ["surf_ruin_old_site", "cross_ruins_layer"]})
    s.reasons = sorted(set(s.reasons) | {"surf_city_siting", "surf_city_not_on_peak"} | (set(["surf_ruin_old_site", "cross_ruins_layer"]) if ruins else set()))


def _cdist(s, c1, r1, c2, r2):
    dc = abs(c1 - c2)
    dc = min(dc, s.cols - dc)
    return math.hypot(dc, r1 - r2)


def _continents(s):
    """connected land masses (hex adjacency), biggest first, each with a name and a label cell near the middle"""
    rows, cols = s.rows, s.cols
    land = (~s.is_sea).ravel()
    nbl = s.nb.T.tolist()
    lab = np.full(rows * cols, -1, np.int32)
    comps = []
    for i in np.nonzero(land)[0].tolist():
        if lab[i] >= 0:
            continue
        q = [i]
        lab[i] = len(comps)
        cells = []
        while q:
            x = q.pop()
            cells.append(x)
            for j in nbl[x]:
                if j >= 0 and land[j] and lab[j] < 0:
                    lab[j] = len(comps)
                    q.append(j)
        comps.append(cells)
    comps.sort(key=len, reverse=True)
    out = []
    for k, cells in enumerate(comps[:6]):
        if len(cells) < 60:
            break
        cs = np.array([x % cols for x in cells])
        rs = np.array([x // cols for x in cells])
        # circular mean for the column (columns wrap)
        ang = cs / cols * 2 * math.pi
        cx = (math.atan2(np.sin(ang).mean(), np.cos(ang).mean()) % (2 * math.pi)) / (2 * math.pi) * cols
        cy = rs.mean()
        best = min(cells, key=lambda x: min(abs(x % cols - cx), cols - abs(x % cols - cx)) ** 2 + (x // cols - cy) ** 2)
        out.append({"id": f"k{k + 1}", "size": len(cells), "c": best % cols, "r": best // cols, "name": names.make(s.seed, f"cont:{s.pid}:{k}", "walled_medieval")})
    return out


# ------------------------------------------------------------------------------------------------ zoom (~10 km sub-cells of one hex)
def zoom(s, c, r, n=None, pack=None) -> dict:
    """the 10 km sub-cells of one 100 km hex, computed only for this hex. Elevation = smooth blend of the hex and its neighbours
    (bicubic over the 3x3 block) + detail noise hashed from GLOBAL sub-cell coordinates, so two neighbouring hexes agree on the border."""
    with A.using(pack if pack is not None else A.active_pack()):
        return _zoom(s, c, r, n=n)


def _zoom(s, c, r, n=None) -> dict:
    Z = _gen()["surface"]
    n = n or int(round(s.cell_km / Z["zoom_cell_km"]))
    c %= s.cols
    cs = [(c + dc) % s.cols for dc in (-1, 0, 1)]
    rs = [min(max(r + dr, 0), s.rows - 1) for dr in (-1, 0, 1)]
    blocks = {k: np.array([[getattr(s, k)[rr, cc] for cc in cs] for rr in rs], np.float32) for k in ("elev", "temp", "moist")}
    big = {k: up(v, 3 * n, 3 * n)[n:2 * n, n:2 * n] for k, v in blocks.items()}
    gx = (np.arange(n)[None, :] + c * n) + np.zeros((n, 1), int)
    gy = (np.arange(n)[:, None] + r * n) + np.zeros((1, n), int)
    sd = h64(s.seed, "zoom", s.pid)
    det = np.zeros((n, n))
    amp = 1.0
    for o, step in enumerate((5, 2)):
        lx, ly = gx // step, gy // step
        fx, fy = (gx % step) / step, (gy % step) / step
        v00, v10 = hash2(sd + o, lx, ly), hash2(sd + o, lx + 1, ly)
        v01, v11 = hash2(sd + o, lx, ly + 1), hash2(sd + o, lx + 1, ly + 1)
        sm = lambda t: t * t * (3 - 2 * t)
        det += amp * ((v00 * (1 - sm(fx)) + v10 * sm(fx)) * (1 - sm(fy)) + (v01 * (1 - sm(fx)) + v11 * sm(fx)) * sm(fy) - 0.5)
        amp *= 0.5
    e = big["elev"] + 0.05 * det
    biome = classify(e, big["temp"], big["moist"])
    return {"cell": (c, r), "n": n, "sub_km": s.cell_km / n, "elev": e, "temp": big["temp"], "moist": big["moist"], "biome": biome,
            "river_here": bool(s.acc[r, c] >= s.river_thr and not s.is_sea[r, c]), "settlement": next((t["id"] for t in s.settlements if t["c"] == c and t["r"] == r), None)}


# ------------------------------------------------------------------------------------------------ cache (deletable)
def _cache_save(d: Path, key, s):
    try:
        d.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(d / f"surf_{key}.npz", elev=s.elev, temp=s.temp, moist=s.moist, biome=s.biome, lake=s.lake, is_sea=s.is_sea, flow=s.flow, acc=s.acc,
                            resource=s.resource, life=s.life, fauna=s.fauna)
        meta = {"seed": str(s.seed), "pid": s.pid, "rows": s.rows, "cols": s.cols, "cell_km": s.cell_km, "river_thr": None if not np.isfinite(s.river_thr) else s.river_thr,
                "rivers": s.rivers, "bio": s.bio, "tech": s.tech, "land_share": s.land_share, "sea_raw": s.sea_raw, "surface_kind": s.surface_kind,
                "settlements": s.settlements, "ruins": s.ruins, "reasons": s.reasons,
                "rural_pop": getattr(s, "rural_pop", None), "cityform": getattr(s, "cityform", None)}
        (d / f"surf_{key}.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _cache_load(d: Path, key):
    try:
        z = np.load(d / f"surf_{key}.npz")
        m = json.loads((d / f"surf_{key}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError, KeyError):
        return None
    rows, cols = m["rows"], m["cols"]
    thr = float("inf") if m["river_thr"] is None else m["river_thr"]
    seed = m["seed"]
    extra = {"rural_pop": m["rural_pop"], "cityform": m["cityform"]} if m.get("cityform") is not None else {}     # CF1 attrs exist only on a cityform surface
    return Surface(seed=seed, pid=m["pid"], rows=rows, cols=cols, cell_km=m["cell_km"], elev=z["elev"], temp=z["temp"], moist=z["moist"], biome=z["biome"], lake=z["lake"],
                   is_sea=z["is_sea"], flow=z["flow"], acc=z["acc"], river_thr=thr, rivers=[[tuple(p) for p in rv] for rv in m["rivers"]], resource=z["resource"],
                   life=z["life"], fauna=z["fauna"], nb=hex_neighbors(rows, cols), bio=m["bio"], tech=m["tech"], land_share=m["land_share"], sea_raw=m["sea_raw"],
                   surface_kind=m["surface_kind"], settlements=m["settlements"], ruins=m["ruins"], _continents=None, key=key, reasons=m["reasons"], **extra)
