"""MAPGEN G4a · towns: the recipe + LOD ladder (study report 19, plan G4 1-3 and 5).

A town is a RECIPE (inputs: seed, template, culture, era, population, site) - never a drawing. Same inputs -> same town, forever.

    t = settle.make("seed", "river_medieval", pop=8000, era="medieval", id="tn_ashford")
    t.l0()                  one point: name, size, function, era, culture                (numbers only; ten thousand of them are free)
    t.l1()                  the whole town: limit/wall, gates, roads, river, districts, blocks, landmarks   (computed on arrival)
    t.soi("s12_0")          L2: one lane (a run of blocks of one district): lots both sides, house numbers   (computed when entered)
    t.house("tn_ashford_s12_0_h9")   L3: ONE house - number, lane, kind, occupants - same call, same house
    t.check()               realism rules of towns/common.json (tannery downstream and downwind, market at a node, ...)
    t.places(scope)         valid v2 place dicts + routes (minutes from real distances) for atlas

Inputs of the realism rules are geometry (a river with a flow direction, a wind, a hill, gates where roads meet the wall) so the
rules are CHECKED on what was drawn, not promised. A town that breaks a hard rule is redrawn with the next sub-seed (up to `retry`).
Real-city import is out of scope. Rooms of a house come from dwelling.py (`places(houses=True, with_rooms=True)`).
"""
import heapq
import json
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import adjust as ADJ
from . import cityform as CF
from . import cityform_bld as BLD
from . import cityform_tr as TR
from . import names
from .seedrng import rng

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
ERA_ORDER = ["stone_nomad", "neolithic", "ancient", "medieval", "gunpowder", "industrial", "modern", "space_local", "interstellar", "post_collapse"]
CLASSICAL = {"ancient", "medieval", "gunpowder"}
SPACE = {"space_local", "interstellar", "post_collapse"}
WALK_M_PER_MIN = 5000 / 60.0          # atlas travel.json: walk 5 km/h
TPL_IDS = ("interstellar_port", "river_medieval", "port_water", "farming_village")


def _rd(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _base_common() -> dict:
    return _rd(DATA / "towns" / "common.json")


@lru_cache(maxsize=1)
def _base_gen() -> dict:
    return _rd(DATA / "settle_gen.json")


@lru_cache(maxsize=None)
def _base_tpl(tid) -> dict:
    return _rd(DATA / "towns" / f"{tid}.json")


@lru_cache(maxsize=None)
def _base_culture(cid) -> dict:
    return _rd(DATA / "cultures" / f"{cid}.json")


def common() -> dict:
    return ADJ.table("settle_common", _base_common)


def gen() -> dict:
    return ADJ.table("settle_gen", _base_gen)


def _row_over(name, rid):
    p = ADJ.active_pack()
    rows = ((p or {}).get("extra") or {}).get(name)
    if not isinstance(rows, list):
        return None
    for r in rows:
        if isinstance(r, dict) and r.get("id") == rid:
            return r
    return None


def template(tid) -> dict:
    base = _base_tpl(tid)
    row = _row_over("towns", tid)
    return ADJ.deep_override(base, row) if row else base


def culture(cid) -> dict:
    base = _base_culture(cid)
    row = _row_over("cultures", cid)
    return ADJ.deep_override(base, row) if row else base


@lru_cache(maxsize=1)
def _base_dwell_templates() -> dict:
    out = {}
    for p in sorted((DATA / "dwellings").glob("*.json")):
        if p.stem == "common":
            continue
        for t in _rd(p).get("templates", []):
            out[t["id"]] = t
    return out


def _dwell_templates() -> dict:
    base = _base_dwell_templates()
    p = ADJ.active_pack()
    rows = ((p or {}).get("extra") or {}).get("dwellings")
    if not isinstance(rows, list):
        return base
    out = dict(base)
    for frow in rows:
        for t in (frow or {}).get("templates") or []:
            tid = (t or {}).get("id")
            if tid and tid in out:
                out[tid] = ADJ.deep_override(out[tid], t)
            elif tid:
                out[tid] = t
    return out


@lru_cache(maxsize=1)
def _kinds() -> dict:
    c = common()
    return {"district": {d["id"]: d for d in c["district_kinds"]}, "building": {b["id"]: b for b in c["building_kinds"]},
            "rules": {r["id"]: r for r in c["realism_rules"]}, "settle": {s["id"]: s for s in c["settlement_kinds"]}}


def template_for(kind) -> str:
    """a template id, or a settlement kind (towns/common.json settlement_kinds) -> the template that draws it"""
    if kind in TPL_IDS:
        return kind
    for tid in TPL_IDS:
        if kind in template(tid).get("settlement_kinds", []):
            return tid
    s = _kinds()["settle"].get(kind)
    if s and s.get("base_template"):
        return s["base_template"]
    raise KeyError(f"no town template draws '{kind}'")


def era_index(e) -> int:
    return ERA_ORDER.index(e)


def era_ok(eras, e) -> bool:
    return eras == "all" or e in eras


class Rnd:
    """thin wrapper over a stable stream: only .random() of random.Random is read (same stream on every Python 3)"""

    def __init__(self, seed, *key, slot=0):
        self.r = rng(seed, *key, slot=slot)

    def u(self):
        return self.r.random()

    def uni(self, a, b):
        return a + (b - a) * self.r.random()

    def int(self, a, b):                      # inclusive
        return a + int(self.r.random() * (b - a + 1))

    def pick(self, seq):
        return seq[int(self.r.random() * len(seq)) % len(seq)]

    def wpick(self, weights: dict):
        ks = sorted(weights)
        tot = sum(weights[k] for k in ks)
        x = self.r.random() * tot
        for k in ks:
            x -= weights[k]
            if x <= 0:
                return k
        return ks[-1]


# ---------------------------------------------------------------------------------------------- geometry helpers
def _poly_dist(P, line):
    """distance of every point of P (n,2) to the polyline `line` (m,2)"""
    best = np.full(len(P), 1e18)
    for a, b in zip(line[:-1], line[1:]):
        ab = b - a
        L2 = float(ab @ ab) or 1e-9
        t = np.clip(((P - a) @ ab) / L2, 0, 1)
        d = np.hypot(*(P - (a + t[:, None] * ab)).T)
        best = np.minimum(best, d)
    return best


def _seg_hit(p1, p2, p3, p4):
    d = (p2[0] - p1[0]) * (p4[1] - p3[1]) - (p2[1] - p1[1]) * (p4[0] - p3[0])
    if abs(d) < 1e-9:
        return None
    t = ((p3[0] - p1[0]) * (p4[1] - p3[1]) - (p3[1] - p1[1]) * (p4[0] - p3[0])) / d
    u = ((p3[0] - p1[0]) * (p2[1] - p1[1]) - (p3[1] - p1[1]) * (p2[0] - p1[0])) / d
    if 0 <= t <= 1 and 0 <= u <= 1:
        return (p1[0] + t * (p2[0] - p1[0]), p1[1] + t * (p2[1] - p1[1]), t)
    return None


def _rect_dist(px, py, bx, by, bw, bh):
    """distance of point to axis-aligned rect(s) (arrays ok)"""
    dx = np.maximum(np.abs(px - bx) - bw / 2, 0)
    dy = np.maximum(np.abs(py - by) - bh / 2, 0)
    return np.hypot(dx, dy)


def _largest_remainder(total, weights):
    w = np.asarray(weights, float)
    if total <= 0 or w.sum() <= 0:
        return [0] * len(w)
    q = total * w / w.sum()
    base = np.floor(q).astype(int)
    rem = int(total - base.sum())
    order = np.argsort(-(q - base), kind="stable")
    for i in order[:rem]:
        base[i] += 1
    return [int(x) for x in base]


def _san(num: str) -> str:
    return str(num).replace("/", "_")


# ---------------------------------------------------------------------------------------------- the town
class Town:
    def __init__(self, seed, tid, pop, era, cid, ident, name=None, parent=None, site=None, cityform=False):
        self.pack = ADJ.active_pack()
        self.cityform = bool(cityform)          # CF2: streets grow by phases and blocks are their faces (new worlds only)
        self._cf_cache = {}
        self.seed, self.tid, self.pop, self.id, self.parent = seed, tid, int(pop), ident, parent
        self.T, self.C, self.G = template(tid), culture(cid), gen()
        self.cid = cid
        self.notes = []                        # [(reason code, detail)]
        lo, hi = self.T["era_range"]
        if era_index(era) < era_index(lo) or era_index(era) > era_index(hi):
            clamp = lo if era_index(era) < era_index(lo) else hi
            self.notes.append(("civ_town_era_clamped", f"{era}->{clamp}"))
            era = clamp
        self.era = era
        self.name = name or names.make(seed, f"town:{ident}", self.C["name_set"])
        self.site_over = dict(site or {})
        self._soi_cache, self._house_cache, self._l1 = {}, {}, None
        self._cfb = {}
        self.attempts = 0
        self._build_best()

    # ---- the build loop: redraw with the next sub-seed while a HARD rule is broken ----------------------------
    def _build_best(self):
        best, last = None, None
        for att in range(self.G["retry"]):
            self._build(att)
            last = att
            ck = self.check(core=True)
            hard = sum(1 for c in ck if c["applicable"] and not c["ok"] and c["strength"] == "hard")
            hard += 1 if self._lane_components() > 1 else 0          # streets connected is an integrity rule: a split town is redrawn
            soft = sum(1 for c in ck if c["applicable"] and not c["ok"] and c["strength"] != "hard" and not c["rule"].startswith("cf_"))   # cf_* are reported, they do not cost a redraw
            if best is None or (hard, soft) < best[0]:
                best = ((hard, soft), att)
            if hard == 0 and soft <= 1:
                break
            if hard == 0 and att >= 3:
                break
            if self.cityform and att + 1 >= CF.params()["retry_max"]:        # a drawn street network is costly: at most a few redraws
                break
        if best[1] != last:
            self._build(best[1])
        self.attempts = best[1] + 1
        if best[1] > 0:
            self.notes.append(("civ_town_retry_for_rules", f"sub-seed {best[1]}"))

    def _density_rel(self, kind):
        return self.G["district_density"].get(kind, 1.0)

    def _build(self, att):
        G, T, C = self.G, self.T, self.C
        r = Rnd(self.seed, "town", self.id, "site", slot=att)
        self._check_cache = None
        self.slot = att
        pop, era = self.pop, self.era
        kinds = [d["kind"] for d in T["districts"] if pop >= d.get("min_pop", 0)]
        wts = {k: T["district_weights"].get(k, 0.02) for k in kinds}
        dens_core = sum(C["people_per_ha_core"]) / 2
        avg_rel = sum(wts[k] * self._density_rel(k) for k in kinds) / max(sum(wts.values()), 1e-9)
        area_ha = max(pop, 1) / (dens_core * G["density"]["base_of_core"] * max(avg_rel, 0.05))
        self.area_km2 = round(area_ha / 100.0, 4)
        R = max(math.sqrt(self.area_km2 * 1e6 / math.pi), G["site"].get("min_radius_m", 170.0))     # a hamlet is still a few cells wide
        self.R = R
        fl = r.uni(0, 2 * math.pi)
        flow, perp = np.array([math.cos(fl), math.sin(fl)]), np.array([-math.sin(fl), math.cos(fl)])
        wa = fl + r.uni(-G["site"]["wind_spread_rad"], G["site"]["wind_spread_rad"])
        wind = np.array([math.cos(wa), math.sin(wa)])                       # the wind blows TOWARD this vector
        self.flow, self.perp, self.wind = flow, perp, wind
        tid = self.tid
        site = G["site"]
        # ---- water
        has_river = tid in ("river_medieval", "port_water") or (tid == "farming_village" and r.u() < 0.7) or self.site_over.get("river") is True
        if self.site_over.get("river") is False:
            has_river = False
        sea_s = {"port_water": 0.5, "river_medieval": 1.12 if r.u() < 0.8 else None}.get(tid)
        if tid == "farming_village":
            sea_s = None
        self.sea_s = sea_s
        self.river = None
        self.river_hw = None
        lat0 = 0.0
        if has_river:
            off = r.uni(0.04, 0.12) * R * (1 if r.u() < 0.5 else -1)
            A, ph = r.uni(0.06, 0.15) * R, r.uni(0, 6.28)
            ss = np.linspace(-1.7 * R, 1.7 * R if sea_s is None else sea_s * R, 46)
            lat = off + A * np.sin(2 * math.pi * ss / (1.9 * R) + ph)
            self._riv_lat = lambda s, off=off, A=A, ph=ph, R=R: off + A * np.sin(2 * math.pi * s / (1.9 * R) + ph)
            self.river = ss[:, None] * flow[None, :] + lat[:, None] * perp[None, :]
            hw0, hw1 = site["river_half_width_m"]
            self.river_hw = lambda s, R=R, hw0=hw0, hw1=hw1: hw0 + (hw1 - hw0) * np.clip((s + 1.7 * R) / (3.4 * R), 0, 1)
            lat0 = float(self._riv_lat(0.0))
        # ---- elevation
        hs = (-0.42 * R) * flow + perp * r.uni(-0.35, 0.35) * R
        self.hill = hs
        self._hill_sig = site["hill_sigma"] * R
        self._hill_amp = site["hill_amp_m"] * r.uni(0.7, 1.15)
        self._elev_ph = [r.uni(0, 6.28) for _ in range(4)]
        # ---- market node M (roads converge here) - on one bank, so a road from the other bank must cross the river
        sg = 1 if r.u() < 0.5 else -1
        M = (lat0 + sg * 0.13 * R) * perp + flow * r.uni(-0.06, 0.06) * R if has_river else np.array([r.uni(-.05, .05) * R, r.uni(-.05, .05) * R])
        self.M = M
        # ---- roads / gates
        K = int(np.clip(round(math.log10(max(pop, 10)) * 1.4), 3, 7))
        if tid == "farming_village":
            K = 3
        base = r.uni(0, 2 * math.pi)
        angs = []
        if has_river:
            opp = -sg * perp                                            # the bank across the river from M
            angs.append(math.atan2(opp[1], opp[0]) + r.uni(-0.35, 0.35))
        while len(angs) < K:
            angs.append(base + (len(angs)) * 2 * math.pi / K + r.uni(-0.35, 0.35))
        self.roads = []
        far = 1.5 * R
        for k, a in enumerate(angs):
            O = np.array([math.cos(a), math.sin(a)]) * far
            if self.sea_s is not None and float(O @ flow) > self.sea_s * R - 0.1 * R:      # not out to sea: swing the road inland
                a += math.pi
                O = np.array([math.cos(a), math.sin(a)]) * far
                if float(O @ flow) > self.sea_s * R - 0.1 * R:
                    O = O - flow * (float(O @ flow) - (self.sea_s * R - 0.12 * R))
            pts = [O]
            dvec = M - O
            nrm = np.array([-dvec[1], dvec[0]]) / max(float(np.hypot(*dvec)), 1.0)
            for f in (0.7, 0.45, 0.2):
                pts.append(O + dvec * (1 - f) + nrm * r.uni(-0.05, 0.05) * R)
            pts.append(M.copy())
            self.roads.append({"id": f"r{k}", "pts": np.array(pts[::-1]), "kind": "main"})   # centre -> outside
        # ---- walls / limit
        self._pattern(r)
        pol = C["wall_weights"]
        wk = r.wpick(pol)
        if era in SPACE:
            wk = wk if wk in ("energy_shield_edge", "none", "palisade") else "none"
        elif era in CLASSICAL or era == "neolithic":
            wk = wk if wk not in ("energy_shield_edge",) else "none"
            if era == "neolithic":
                wk = "palisade" if wk != "none" else "none"
        else:
            wk = "none"
        if self.site_over.get("wall"):
            wk = self.site_over["wall"]
        if tid == "farming_village":
            wk = "none"
        self.wall_kind = wk
        rw = site["wall_radius"]
        self.rw = rw
        self._wph = (r.uni(0, 6.28), r.uni(0, 6.28))
        self.ring_road = bool((wk == "none" and era_index(era) >= era_index("industrial") and era not in SPACE and pop > 15000) or (self.pattern == "radial_ring" and pop > 3000))
        # ---- gates: where a road meets the limit (wall, or the notional edge of the old town when there is none)
        self.gates = []
        for rd in self.roads:
            pts = rd["pts"]
            gp = None
            for p, q in zip(pts[:-1], pts[1:]):
                dp = np.hypot(*p) - self._limit_at(p)
                dq = np.hypot(*q) - self._limit_at(q)
                if dp <= 0 < dq:
                    t = dp / (dp - dq) if dp != dq else 0.5
                    gp = p + (q - p) * t
                    break
            if gp is None:
                gp = pts[-1]
            self.gates.append({"id": f"g{rd['id'][1:]}", "x": float(gp[0]), "y": float(gp[1]), "road": rd["id"], "open": wk in ("none", "energy_shield_edge", "moat_only")})
        # ---- bridges: every road x river crossing
        self.bridges = []
        if self.river is not None:
            for rd in self.roads:
                for p, q in zip(rd["pts"][:-1], rd["pts"][1:]):
                    for a, b in zip(self.river[:-1], self.river[1:]):
                        h = _seg_hit(p, q, a, b)
                        if h:
                            self.bridges.append({"id": f"br{len(self.bridges)}", "x": h[0], "y": h[1], "road": rd["id"]})
        if self.river is not None and not self.bridges:                  # force one: the far bank's first road ends at M's bank -> shift M side
            self.bridges.append({"id": "br0", "x": float(self.river[len(self.river) // 2][0]), "y": float(self.river[len(self.river) // 2][1]), "road": self.roads[0]["id"]})
        # ---- spaceport (a landing field on the edge of the town)
        self.spaceport = None
        if tid == "interstellar_port":
            a = r.uni(0, 2 * math.pi)
            self.sp_a = a
        # ---- blocks
        self._blocks(r, att)
        self._assign_districts(r)
        self._landmarks(r)
        self._l1 = None
        self._dbk = None; self._adj_c = None
        self._runs_c = None
        self._soi_cache.clear()
        self._house_cache.clear()
        self._cfb = {}                                                 # CF3: plan / lots / alpha / fit of this build (lazy)

    def _pattern(self, r):
        # called once per build before any other draw that needs it: pattern is a pure function of (seed, id, slot)
        rr = Rnd(self.seed, "town", self.id, "pattern", slot=self.slot)
        self.pattern = rr.wpick(self.C["street_pattern_weights"])
        return self.pattern

    def _limit_at(self, p):
        th = math.atan2(p[1], p[0])
        a1, a2 = self._wph
        return self.rw * self.R * (1 + 0.07 * math.sin(3 * th + a1) + 0.04 * math.sin(5 * th + a2))

    def _limit_arr(self, P):
        th = np.arctan2(P[:, 1], P[:, 0])
        a1, a2 = self._wph
        return self.rw * self.R * (1 + 0.07 * np.sin(3 * th + a1) + 0.04 * np.sin(5 * th + a2))

    def _elev(self, P):
        R = self.R
        d = np.hypot(*(P - self.hill).T)
        e = self._hill_amp * np.exp(-d ** 2 / (2 * self._hill_sig ** 2)) + 8.0 * (-(P @ self.flow) / R)
        ph = self._elev_ph
        e += 2.5 * np.sin(P[:, 0] / (0.35 * R) + ph[0]) * np.cos(P[:, 1] / (0.3 * R) + ph[1]) + 1.2 * np.sin((P[:, 0] + P[:, 1]) / (0.17 * R) + ph[2])
        if self.river is not None:
            dr = _poly_dist(P, self.river)
            e -= 6.0 * np.exp(-(dr / 70.0) ** 2)
        return e

    # ---- blocks ---------------------------------------------------------------------------------------------
    def _blocks(self, r, att):
        G, R = self.G, self.R
        B = G["block"]
        fr = self.C["lot_frontage_m"]
        cell = float(np.clip(sum(fr) / 2 * B["cell_per_frontage"], B["cell_min_m"], B["cell_max_m"]))
        n_est = math.pi * R * R / (cell * cell)
        if n_est > B["max_blocks"]:
            cell *= math.sqrt(n_est / B["max_blocks"])
        self.cell = cell
        self._nb_cf, self.streets, self.rail, self.cf_stats, self.bpoly, self.bang, self.cf_on = None, [], [], None, None, None, False
        if self.cityform and self._blocks_cf(r, att):
            self._blocks_tail(R)
            return
        half = int(R / cell) + 2
        gx, gy = np.meshgrid(np.arange(-half, half + 1), np.arange(-half, half + 1), indexing="ij")
        gx, gy = gx.ravel(), gy.ravel()
        jit = 0.0 if self.pattern in ("orthogonal_grid", "symmetric_planned", "vertical_stack") else 0.07
        jr = Rnd(self.seed, "town", self.id, "jit", slot=att)
        n = len(gx)
        jx = np.array([jr.uni(-jit, jit) for _ in range(n)]) * cell
        jy = np.array([jr.uni(-jit, jit) for _ in range(n)]) * cell
        sz = np.array([jr.uni(0.9, 1.0) if jit else 1.0 for _ in range(n)])
        X, Y = gx * cell + jx, gy * cell + jy
        P = np.stack([X, Y], 1)
        keep = np.hypot(X, Y) <= R * 0.98
        # sea / river / roads / spaceport clearing
        if self.sea_s is not None:
            shore = self.sea_s * R + 0.06 * R * np.sin(P[:, 1] * 0 + (P @ self.perp) / (0.3 * R) + 1.0)
            keep &= (P @ self.flow) < shore - cell * 0.55
        if self.river is not None:
            s = P @ self.flow
            hw = self.river_hw(s)
            keep &= _poly_dist(P, self.river) > hw + cell * 0.42
        clear = B["road_clear"] * cell
        for rd in self.roads:
            keep &= _poly_dist(P, rd["pts"]) > clear
        self.canals = []
        if self.pattern == "canal_net" and self.river is not None:
            for sgn in (-1, 1):
                ss = np.linspace(-1.5 * R, 1.5 * R if self.sea_s is None else self.sea_s * R, 30)
                lat = self._riv_lat(ss) + sgn * 0.38 * R
                line = ss[:, None] * self.flow[None, :] + lat[:, None] * self.perp[None, :]
                self.canals.append(line)
                keep &= _poly_dist(P, line) > cell * 0.5
        if self.tid == "interstellar_port":
            a = self.sp_a
            c = np.array([math.cos(a), math.sin(a)]) * 0.74 * R
            w, h = 3.4 * cell, 2.6 * cell
            keep &= ~((np.abs(X - c[0]) < w / 2 + cell * 0.2) & (np.abs(Y - c[1]) < h / 2 + cell * 0.2))
            self.spaceport = {"x": float(c[0]), "y": float(c[1]), "w": float(w), "h": float(h)}
            # the highway: spaceport -> M
            self.roads.append({"id": f"r{len(self.roads)}", "pts": np.array([self.M, (self.M + c) / 2, c]), "kind": "highway"})
            keep &= _poly_dist(P, self.roads[-1]["pts"]) > clear
        idx = np.nonzero(keep)[0]
        # compact non-negative grid indices
        ox, oy = int(gx[idx].min()), int(gy[idx].min())
        self.bx, self.by = X[idx], Y[idx]
        self.bw = cell * B["fill"] * sz[idx]
        self.bh = cell * B["fill"] * sz[idx]
        self.gx, self.gy = (gx[idx] - ox).astype(int), (gy[idx] - oy).astype(int)
        self.N = len(idx)
        self.grid = {(int(a), int(b)): i for i, (a, b) in enumerate(zip(self.gx, self.gy))}
        self._blocks_tail(R)

    def _blocks_cf(self, r, att) -> bool:
        """CF2: the blocks are the faces of a street network that grew in phases (cityform.py); a synthetic lattice keeps lanes / runs working.
        False = too few faces for this site: nothing is kept, the grid code draws the town (note civ_town_cityform_fallback)"""
        G, R = self.G, self.R
        n_roads0 = len(self.roads)
        self.canals = []
        if self.pattern == "canal_net" and self.river is not None:
            for sgn in (-1, 1):
                ss = np.linspace(-1.5 * R, 1.5 * R if self.sea_s is None else self.sea_s * R, 30)
                lat = self._riv_lat(ss) + sgn * 0.38 * R
                self.canals.append(ss[:, None] * self.flow[None, :] + lat[:, None] * self.perp[None, :])
        if self.tid == "interstellar_port":
            w, h = 3.4 * self.cell, 2.6 * self.cell
            self.spaceport = TR.site_spaceport(self, att, w, h)             # CF4: outside the limit, flat, downwind, dry, a straight highway from the hub
            c = np.array([self.spaceport["x"], self.spaceport["y"]])
            self.roads.append({"id": f"r{len(self.roads)}", "pts": np.array([self.M + (c - self.M) * f_ for f_ in np.linspace(0.0, 1.0, 7)]), "kind": "highway"})   # CF4: a straight line with a point beyond the limit, so the part outside the town is lv0
        water = {"river": self.river, "hw": self.river_hw, "flow": self.flow, "sea_s": self.sea_s, "canals": self.canals}
        out = self._cf_cache.get(att)                              # the best attempt is drawn again at the end of _build_best: same inputs, same streets
        if out is None:
            out = self._cf_cache[att] = CF.streets(
                                self.seed, self.id, R, self.era, self.pattern, water, tuple(float(v) for v in self.hill), self.gates, CF.phases_for(self.era, self.pop),
                                roads=self.roads, pop=self.pop, hub=(float(self.M[0]), float(self.M[1])), limit=self._limit_arr, ring=self.ring_road, spaceport=self.spaceport,
                                elev=self._elev, bridges=[(b["x"], b["y"]) for b in self.bridges], budget=G["block"]["max_blocks"], slot=att)
        bl = out["blocks"]
        if len(bl) < CF.params()["min_blocks_fallback"]:
            del self.roads[n_roads0:]
            self.canals, self.spaceport = [], None
            self.notes.append(("civ_town_cityform_fallback", f"{len(bl)} faces"))
            return False
        self.bx = np.array([b["c"][0] for b in bl])
        self.by = np.array([b["c"][1] for b in bl])
        self.bw = np.array([b["L"] for b in bl])
        self.bh = np.array([b["Wd"] for b in bl])
        self.bang = np.array([math.atan2(b["ey"], b["ex"]) for b in bl])
        self.bpoly = [b["poly"] for b in bl]
        self.cell, gx, gy = CF.snap_lattice(self.bx, self.by, self.bw, self.bh)
        self.gx, self.gy = gx.astype(int), gy.astype(int)
        self.N = len(bl)
        self.grid = {(int(a), int(b)): i for i, (a, b) in enumerate(zip(self.gx, self.gy))}
        self._nb_cf = {i: sorted(b["nb"]) for i, b in enumerate(bl)}
        self.streets = out["roads"]
        self.rail = out["rail"]
        self.cf_stats = out["stats"]
        self.cf_on = True
        for b in out["bridges"]:                                   # a street bridge is a bridge: the rules and the routes see it
            if b["lv"] <= 2 and all(math.hypot(b["x"] - q["x"], b["y"] - q["y"]) > 40 for q in self.bridges):
                self.bridges.append({"id": f"br{len(self.bridges)}", "x": b["x"], "y": b["y"], "road": "street"})
        return True

    def _blocks_tail(self, R):
        P = np.stack([self.bx, self.by], 1)
        self.P = P
        self.elev = self._elev(P)
        self.dc = np.hypot(self.bx, self.by)
        self.down = P @ self.flow
        self.windp = P @ self.wind
        self.inside = self.dc < self._limit_arr(P)
        self.dr = _poly_dist(P, self.river) if self.river is not None else np.full(self.N, 1e9)
        for cn in self.canals:
            self.dr = np.minimum(self.dr, _poly_dist(P, cn))
        self.dM = np.hypot(*(P - self.M).T)
        self.dg = np.min([np.hypot(*(P - np.array([g["x"], g["y"]])).T) for g in self.gates], axis=0)
        # features
        self.features = {"gate": [(g["x"], g["y"]) for g in self.gates], "road_junction": [tuple(self.M)] + [(g["x"], g["y"]) for g in self.gates]}
        if self.river is not None:
            self.features["river"] = [tuple(p) for p in self.river]
            isel = int(np.argmin(np.abs(self.river @ self.flow + 0.72 * R)))
            self.water_intake = tuple(self.river[isel])
            self.features["water_intake"] = [self.water_intake]
            self.features["waterfront"] = [tuple(p) for p in self.river[::2]]
            self.features["road_crossing_water"] = [(b["x"], b["y"]) for b in self.bridges]
        else:
            self.water_intake = None
        for cn in self.canals:
            self.features.setdefault("canal", []).extend(tuple(p) for p in cn[::2])
        self.port = None
        if self.sea_s is not None and self.river is not None and self.tid == "port_water":
            self.port = tuple(self.river[-1])
            self.features["port"] = [self.port]
            shoreline = [tuple(self.sea_s * R * self.flow + self.perp * u * R) for u in np.linspace(-0.7, 0.7, 15)]
            self.features["waterfront"] = self.features.get("waterfront", []) + shoreline
        if self.spaceport:
            sp = self.spaceport
            self.features["spaceport"] = [(sp["x"], sp["y"])]
            self.features["highway"] = [tuple(p) for p in self.roads[-1]["pts"]]
        self.features["high_ground"] = [tuple(self.hill)]
        self.features["old_core"] = [(0.0, 0.0)]
        self.dport = np.hypot(*(P - np.array(self.port)).T) if self.port else np.full(self.N, 1e9)
        if self.spaceport:
            sp = self.spaceport
            if self.cf_on:                                          # big faces: the gap between the two rectangles, not between a centre and a rectangle
                self.dsp = _rect_dist(self.bx, self.by, sp["x"], sp["y"], sp["w"] + self.bw, sp["h"] + self.bh)
            else:
                self.dsp = _rect_dist(self.bx, self.by, sp["x"], sp["y"], sp["w"], sp["h"])
        else:
            self.dsp = np.full(self.N, 1e9)

    # ---- districts ------------------------------------------------------------------------------------------
    PRIO = {"noble_hill": 1, "castle_hill": 2, "palace_precinct": 3, "graveyard": 4, "slum": 5, "tannery_row": 6, "dyers_row": 6, "slaughter_row": 7,
            "customs_zone": 6, "inns_row": 6.2, "spaceport_quarter": 6.4, "harbor_quarter": 8, "warehouse_row": 9, "market_quarter": 10, "gate_market": 11,
            "village_green": 10, "black_market": 13, "boat_quarter": 13, "canal_market": 14, "temple_precinct": 9,
            "old_core": 16, "cbd": 15, "barracks_quarter": 17, "sailors_quarter": 17, "foreign_quarter": 18, "craft_street": 19,
            "goldsmith_row": 19, "smith_row": 19, "factory_belt": 18, "workers_rows": 19, "tower_stack": 20, "suburb": 21, "farm_belt": 25,
            "conservation_zone": 24, "rail_station_quarter": 17}

    def _feat_val(self, key, nrm):
        R = self.R
        if key == "center":
            return 1 - self.dc / R
        if key == "edge":
            return self.dc / R
        if key == "high":
            return (self.elev - self.elev.min()) / max(np.ptp(self.elev), 1e-9)
        if key == "low":
            return 1 - (self.elev - self.elev.min()) / max(np.ptp(self.elev), 1e-9)
        if key == "river":
            return np.exp(-self.dr / (0.12 * R + self.cell))
        if key == "gate":
            return np.exp(-self.dg / (0.1 * R + self.cell))
        if key == "junction":
            return np.exp(-self.dM / (0.1 * R + self.cell))
        if key == "port":
            return np.exp(-self.dport / (0.1 * R + self.cell)) if self.port else 0 * self.dc
        if key == "spaceport":
            return np.exp(-self.dsp / (0.5 * self.cell + 0.04 * R)) if self.spaceport else 0 * self.dc
        if key == "downstream":
            return self.down / R
        if key == "upstream":
            return -self.down / R
        if key == "downwind":
            return self.windp / R
        if key == "upwind":
            return -self.windp / R
        if key == "factory":
            return self._near_kind_val("factory_belt")
        if key.startswith("near:"):
            return self._near_kind_val(key[5:])
        return 0 * self.dc

    def _near_kind_val(self, kind):
        m = self.dist_of.get(kind)
        if m is None:
            return 0 * self.dc
        c = m
        return np.exp(-c / (0.12 * self.R + self.cell))

    def _assign_districts(self, r):
        G, T, R, N = self.G, self.T, self.R, self.N
        rr = Rnd(self.seed, "town", self.id, "dist", slot=self.slot)
        kinds = [d["kind"] for d in T["districts"] if self.pop >= d.get("min_pop", 0)]
        wts = {k: T["district_weights"].get(k, 0.02) for k in kinds}
        quotas = {}
        rest = "residential_ring" if "residential_ring" in kinds else kinds[-1]
        for k in kinds:
            if k != rest:
                quotas[k] = max(1, int(round(wts[k] * N)))
        if "craft_street" in quotas and N >= 40:
            quotas["craft_street"] = max(3, quotas["craft_street"])
        cap = max(N - max(1, int(0.12 * N)), 0)
        tot = sum(quotas.values())
        if tot > cap and tot:
            f = cap / tot
            quotas = {k: max(1, int(q * f)) for k, q in quotas.items()}
        while sum(quotas.values()) > cap and quotas:        # N too small for every district: drop the lightest
            del quotas[min(quotas, key=lambda k: (wts[k], k))]
        self.dist_of = {}                                       # kind -> distance-to-district array (for near: prefs)
        label = np.full(N, "", dtype=object)
        nb = {}
        if getattr(self, "_nb_cf", None) is not None:              # CF2: blocks that share a street edge
            nb = {i: list(v) for i, v in self._nb_cf.items()}
        else:
            for i in range(N):
                nb[i] = [self.grid[(int(self.gx[i]) + dx, int(self.gy[i]) + dy)] for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                         if (dx or dy) and (int(self.gx[i]) + dx, int(self.gy[i]) + dy) in self.grid]
        self._nb = nb
        free = np.ones(N, bool)
        def prio(k):
            if k == "warehouse_row" and self.port and not self.spaceport:
                return 7                                # the port's warehouses first: the rule wants them within 300 m of the quay
            return self.PRIO.get(k, 30)

        # the landing field's neighbours: customs, inns and the services quarter each keep one block touching the field (rules: within 200/250/600 m)
        reserved = {}
        if self.spaceport:
            sp = self.spaceport
            ring = [i for i in range(N) if self.dsp[i] <= float(self.dsp.min()) + 0.6 * self.cell]
            ring.sort(key=lambda i: math.atan2(self.by[i] - sp["y"], self.bx[i] - sp["x"]))
            arr = [k for k in ("customs_zone", "inns_row", "spaceport_quarter") if k in quotas]
            for n_, k in enumerate(arr):
                if ring:
                    reserved[k] = ring[int((n_ + 0.5) * len(ring) / len(arr)) % len(ring)]

        if self.cf_on and self.port and not self.spaceport and "warehouse_row" in quotas:     # the quay keeps one warehouse block (rule: within 300 m of the port)
            reserved["warehouse_row"] = int(np.argmin(_rect_dist(self.port[0], self.port[1], self.bx, self.by, self.bw, self.bh)))

        for k in sorted(quotas, key=lambda k: (prio(k), k)):
            prefs = G["district_prefs"].get(k, {"w": {"center": 0.5}})
            score = np.zeros(N)
            for key, w in prefs["w"].items():
                score = score + w * self._feat_val(key, None)
            score = score + np.array([rr.uni(0, 0.12) for _ in range(N)])
            masks = list(prefs.get("mask", []))
            q = quotas[k]
            allowed = free.copy()
            while True:
                m = allowed.copy()
                for mk in masks:
                    if mk == "inside":
                        m &= self.inside
                    elif mk == "outside":
                        m &= ~self.inside
                    elif mk == "downstream" and self.river is not None:
                        m &= self.down > float(self.water_intake @ self.flow) + 0.05 * R
                    elif mk == "downwind":
                        m &= self.windp > 0.12 * R
                if m.sum() >= q or not masks:
                    allowed = m if masks and m.sum() >= q else allowed
                    break
                masks.pop()                                     # relax the weakest mask (last listed)
            take = []
            cand = allowed.copy()
            for k2, b2 in reserved.items():
                if k2 != k:
                    cand[b2] = False
            if k in reserved and cand.any():
                cand[reserved[k]] = True
                score[reserved[k]] += 1e6
            while len(take) < q and cand.any():
                s = int(np.argmax(np.where(cand, score, -1e18)))
                cand[s] = False
                take.append(s)
                heap = [(-score[j], j) for j in nb[s] if cand[j]]
                heapq.heapify(heap)
                while heap and len(take) < q:
                    _, j = heapq.heappop(heap)
                    if not cand[j]:
                        continue
                    cand[j] = False
                    take.append(j)
                    for j2 in nb[j]:
                        if cand[j2]:
                            heapq.heappush(heap, (-score[j2], j2))
            for i in take:
                label[i] = k
                free[i] = False
            if take:
                tp = self.P[take]
                self.dist_of[k] = _poly_dist_pts(self.P, tp)
        for i in np.nonzero(free)[0]:
            label[i] = rest
        self.label = label
        # populations: per district by area x relative density, exactly summing to pop
        ds = sorted(set(label.tolist()))
        cnt = {k: int((label == k).sum()) for k in ds}
        if self.cf_on:                                           # CF3: faces differ a lot in size: the people of a district follow its AREA
            ar_ = np.array([abs(CF.parea(p_)) for p_ in self.bpoly])
            pg = CF.params()["buildings"]["pop_gradient"]                      # Clark gradient: people per m2 fall with the distance from the centre, faster in the newer eras
            r0 = pg["r0_frac"][CF.params()["era_group"].get(self.era, "classical")] * R
            self._cf_area = ar_ * np.maximum(np.exp(-self.dc / r0), pg["floor"])
            pw = [float(self._cf_area[label == k].sum()) * self._density_rel(k) for k in ds]
            cap = CF.params()["buildings"].get("max_pop_share") or {}            # a district kind never holds more than its share of the people
            tot = sum(pw) or 1.0                                                   # (night 12-19: big coarse edge faces made slums 50% of a 2M town)
            over = {k: cap[k] for k, w_ in zip(ds, pw) if k in cap and w_ / tot > cap[k]}
            if over and len(over) < len(ds):
                rest = sum(w_ for k, w_ in zip(ds, pw) if k not in over)
                free = 1.0 - sum(over.values())
                pw = [over[k] * tot if k in over else w_ * free * tot / max(rest, 1e-9) for k, w_ in zip(ds, pw)]
        else:
            pw = [cnt[k] * self._density_rel(k) for k in ds]
        dpop = dict(zip(ds, _largest_remainder(self.pop, pw)))
        self.block_pop = np.zeros(N, int)
        for k in ds:
            idx = np.nonzero(label == k)[0]
            w = [1.0 + 0.4 * rr.uni(-1, 1) for _ in idx]
            if self.cf_on:
                w = [wi * float(self._cf_area[i]) for wi, i in zip(w, idx)]
            for i, v in zip(idx, _largest_remainder(dpop[k], w)):
                self.block_pop[i] = v
        self.dpop = dpop
        self.dcount = cnt

    # ---- landmarks ------------------------------------------------------------------------------------------
    def _landmarks(self, r):
        G, T = self.G, self.T
        rr = Rnd(self.seed, "town", self.id, "lm", slot=self.slot)
        homes = G["landmark_homes"]
        used = set()
        self.landmarks = []
        bk = _kinds()["building"]
        by_lab = {}                                   # district label -> its still-free block indices, in index order
        for i in range(self.N):
            by_lab.setdefault(str(self.label[i]), []).append(i)

        def add(kind, x, y, blk=None, name=None):
            self.landmarks.append({"id": f"lm{len(self.landmarks)}", "kind": kind, "th": bk.get(kind, {}).get("th", kind), "x": float(x), "y": float(y),
                                   "block": None if blk is None else self._bid(blk), "district": None if blk is None else str(self.label[blk]), "name": name})

        for g in self.gates:
            add("gate", g["x"], g["y"])
        for b in self.bridges:
            add("bridge", b["x"], b["y"])
        if self.spaceport:
            sp = self.spaceport
            npad = int(np.clip(round(self.pop / 100000), 1, 12))
            for k in range(npad):
                add("spaceport_pad", sp["x"] + (k % 3 - 1) * sp["w"] / 3.4, sp["y"] + (k // 3 - 0.5) * sp["h"] / 2.4)
        for L in T["landmarks"]:
            kind = L["kind"]
            if kind in ("gate", "spaceport_pad") or self.pop < L.get("min_pop", 0):
                continue
            n = int(np.clip(round(self.pop / L["per_pop"]), L.get("min", 0), L.get("max", 10 ** 6)))
            where = homes.get(kind, ["residential_ring"])
            if kind == "bridge":
                continue
            if where == ["__cover__"]:
                wr = _kinds()["rules"]["water_coverage"]
                self._wells(n, cover=("water_coverage" in T["rules"] and (wr["eras"] == "all" or era_ok(wr["eras"], self.era))))
                continue
            for _ in range(n):
                if where == ["__port__"]:
                    if self.port:
                        add(kind, self.port[0] + 40, self.port[1] + 40)
                    continue
                if where == ["__river__"]:
                    if self.river is not None:
                        k = int(rr.u() * (len(self.river) - 4)) + 2
                        add(kind, *self.river[k])
                    continue
                if where == ["__junctions__"]:
                    g = self.gates[int(rr.u() * len(self.gates))]
                    add(kind, g["x"] * 1.05, g["y"] * 1.05)
                    continue
                # the first home in `where` with a free block, else a free residential block; by_lab keeps only free blocks in index
                # order, so picking the k-th and popping it is the same pick as filtering every block each time
                cands = next((by_lab[h_] for h_ in where if by_lab.get(h_)), None) or by_lab.get("residential_ring")
                if not cands:
                    continue
                i = cands.pop(int(rr.u() * len(cands)))
                used.add(i)
                add(kind, self.bx[i], self.by[i], i, names.make(self.seed, f"lm:{self.id}:{kind}:{len(self.landmarks)}", self.C["name_set"]) if kind in ("inn_building", "temple_building", "castle_building", "hotel_building") else None)
        if not any(l["kind"] == "well" for l in self.landmarks) and self.pop > 0:
            self._wells(2)

    def _wells(self, n_min, cover=True):
        """wells at block corners until every populated block is within `max_m` of one (rule water_coverage); at least n_min"""
        mx = next((r["params"]["max_m"] for r in common()["realism_rules"] if r["id"] == "water_coverage"), 150)
        pts = []
        cov = np.zeros(self.N, bool)
        pop_idx = [i for i in np.argsort(self.gx * 10000 + self.gy) if self.block_pop[i] > 0]
        for i in (pop_idx if cover else []):
            if cov[i]:
                continue
            x, y = self.bx[i] + self.cell * 0.32, self.by[i] + self.cell * 0.32
            pts.append((x, y))
            cov |= np.hypot(self.bx - x, self.by - y) <= mx * 0.9
            if len(pts) >= self.G["density"]["wells_max"]:
                break
        k = 0
        while len(pts) < n_min and self.N:
            i = (k * 7) % self.N
            pts.append((self.bx[i], self.by[i]))
            k += 1
        for x, y in pts:
            self.landmarks.append({"id": f"lm{len(self.landmarks)}", "kind": "well", "th": _kinds()["building"]["well"]["th"], "x": float(x), "y": float(y), "block": None, "district": None, "name": None})

    def _bid(self, i) -> str:
        return f"b{int(self.gx[i])}_{int(self.gy[i])}"

    # ---- L0 / L1 --------------------------------------------------------------------------------------------
    def l0(self) -> dict:
        """one point: name, size, function, era, culture (+ the template that will draw it)"""
        return {"id": self.id, "name": self.name, "pop": self.pop, "template": self.tid, "era": self.era, "culture": self.cid,
                "area_km2": self.area_km2, "radius_m": round(self.R), "function_th": template(self.tid)["th"], "reasons": ["town_lazy_levels", "town_recipe_seeded"]}

    def districts(self) -> list:
        kd = _kinds()["district"]
        out = []
        for k in sorted(set(self.label.tolist()), key=lambda k: (self.PRIO.get(k, 30), k)):
            idx = np.nonzero(self.label == k)[0]
            c = self.P[idx].mean(0)
            name = self._dname(k)
            out.append({"id": f"d_{k}", "kind": k, "th": kd[k]["th"], "name": name, "tags": kd[k]["tags"], "blocks": [self._bid(i) for i in idx],
                        "centroid": [float(c[0]), float(c[1])], "pop": int(self.dpop.get(k, 0)), "n_blocks": len(idx), "reasons": ["civ_town_district_placed"]})
        return out

    def districts_by_kind(self) -> dict:
        if getattr(self, "_dbk", None) is None:
            self._dbk = {d["kind"]: d for d in self.districts()}
        return self._dbk

    def _dname(self, k):
        fw = {"goldsmith_row": "goldsmith", "smith_row": "smith", "tannery_row": "tannery", "dyers_row": "dyers", "market_quarter": "market", "gate_market": "gate",
              "harbor_quarter": "wharf", "craft_street": "weavers"}
        func = self.nameset.get("function_words", {}).get(fw.get(k, ""), None) if hasattr(self, "nameset") else None
        kd = _kinds()["district"][k]["th"]
        if func:
            return f"ย่าน{func}"
        if k in ("residential_ring", "slum", "old_core", "suburb", "workers_rows", "tower_stack", "foreign_quarter", "boat_quarter", "sailors_quarter"):
            return f"{kd}{names.make(self.seed, f'dn:{self.id}:{k}', self.C['name_set'])}"
        return kd

    @property
    def nameset(self):
        return names._set(self.C["name_set"])

    def l1(self) -> dict:
        if self._l1 is None:
            R = self.R
            ang = np.linspace(0, 2 * math.pi, 72, endpoint=False)
            lim = np.stack([np.cos(ang), np.sin(ang)], 1) * np.array([self._limit_at(np.array([math.cos(a), math.sin(a)])) for a in ang])[:, None]
            self._l1 = {
                "town": self.l0(), "limit": lim.round(1).tolist(), "wall_kind": self.wall_kind, "ring_road": self.ring_road, "pattern": self.pattern,
                "wind": self.wind.round(3).tolist(), "flow": self.flow.round(3).tolist(), "hill": self.hill.round(1).tolist(),
                "river": None if self.river is None else {"pts": self.river.round(1).tolist(), "hw": [float(self.river_hw(s)) for s in self.river @ self.flow]},
                "sea": None if self.sea_s is None else {"s": float(self.sea_s * R), "flow": self.flow.round(3).tolist()},
                "canals": [c.round(1).tolist() for c in self.canals], "spaceport": self.spaceport,
                "roads": [{"id": r_["id"], "kind": r_["kind"], "pts": r_["pts"].round(1).tolist()} for r_ in self.roads],
                "gates": self.gates, "bridges": [dict(b) for b in self.bridges], "market_node": self.M.round(1).tolist(), "water_intake": self.water_intake,
                "port": self.port,
                "blocks": [{"id": self._bid(i), "x": round(float(self.bx[i]), 1), "y": round(float(self.by[i]), 1), "w": round(float(self.bw[i]), 1),
                            "h": round(float(self.bh[i]), 1), "d": str(self.label[i]), "pop": int(self.block_pop[i])} for i in range(self.N)],
                "districts": self.districts(), "landmarks": self.landmarks, "cell": round(self.cell, 1), "radius": round(R, 1),
                "notes": self.notes, "attempts": self.attempts}
            if self.cf_on:                                         # CF2: nothing removed, three things added
                self._l1["streets"] = [{"lv": int(s_["lv"]), "kind": s_["kind"], "pts": [[round(x, 1), round(y, 1)] for x, y in s_["pts"]]} for s_ in self.streets]
                self._l1["rail"] = [[[round(x, 1), round(y, 1)] for x, y in rl] for rl in self.rail]
                for bk, i in zip(self._l1["blocks"], range(self.N)):
                    bk["poly"] = [[round(x, 1), round(y, 1)] for x, y in self.bpoly[i]]
                    bk["ang"] = round(float(self.bang[i]), 3)
                pl = BLD.plan(self)                                # CF3: cheap per-block estimates (no lot is made)
                for bk, i in zip(self._l1["blocks"], range(self.N)):
                    bk["bt"], bk["fl"], bk["lv"] = pl["bt"][i], round(float(pl["fl"][i]), 1), round(float(pl["lvp"][i]), 2)
                self._l1["transport"] = TR.nodes(self)             # CF4: transport nodes by rule + inferred in-city place labels (quest hooks, with their tier)
                self._l1["labels"] = TR.labels(self)
        return self._l1

    def landmarks_all(self) -> list:
        """the town's own landmarks + (cityform) the inferred place labels tagged src="cf4" - the first list is never changed"""
        return list(self.landmarks) + (TR.labels(self) if self.cf_on else [])

    def hooks(self, view="player") -> list:
        """CF4: label kinds + ids a view may see ("player" = public + local, "author" = all) - the QUEST phase reads this"""
        return TR.hooks(self, view)

    # ---- L2: a lane --------------------------------------------------------------------------------------------
    def _runs(self):
        if getattr(self, "_runs_c", None) is not None:
            return self._runs_c
        rows = {}
        for i in range(self.N):
            rows.setdefault(int(self.gy[i]), []).append(i)
        maxrun = self.G["block"]["max_run"]
        runs = {}
        for gy, ids in rows.items():
            ids.sort(key=lambda i: self.gx[i])
            k, cur = 0, []
            for i in ids:
                if cur and (self.gx[i] != self.gx[cur[-1]] + 1 or self.label[i] != self.label[cur[-1]] or len(cur) >= maxrun):
                    runs[f"s{gy}_{k}"] = cur
                    k += 1
                    cur = []
                cur.append(i)
            if cur:
                runs[f"s{gy}_{k}"] = cur
        self._runs_c = runs
        self._run_of = {i: sid for sid, ids in runs.items() for i in ids}
        return runs

    def soi_ids(self, district=None) -> list:
        runs = self._runs()
        if district is None:
            return sorted(runs)
        k = district[2:] if district.startswith("d_") else district
        return sorted(s for s, ids in runs.items() if str(self.label[ids[0]]) == k)

    def _soi_label(self, sid, ids):
        st = self.C["address_style"]["soi"]
        lab = self.C["address_style"]["soi_label_th"]
        gy, k = (int(x) for x in sid[1:].split("_"))
        num = f"{lab} {gy + 1}-{k + 1}"
        if st == "numbered":
            return num
        kind = str(self.label[ids[0]])
        fw = {"goldsmith_row": "goldsmith", "smith_row": "smith", "tannery_row": "tannery", "dyers_row": "dyers", "market_quarter": "market", "gate_market": "gate",
              "harbor_quarter": "wharf", "craft_street": "weavers"}.get(kind)
        func = self.nameset.get("function_words", {}).get(fw) if fw else None
        if st == "mixed" and k % 2 == 1:
            return num
        if func and (sum(1 for s in self._runs() if str(self.label[self._runs()[s][0]]) == kind and s < sid) == 0 or k % 3 == 0):
            return f"{lab}{func}" + (f" {gy + 1}" if k else "")
        return f"{lab}{names.make(self.seed, f'soi:{self.id}:{sid}', self.C['name_set'])}"

    def soi(self, sid) -> dict:
        """L2/L3 of one lane: lots on both sides with house numbers. Cached; the same call returns the same lane."""
        if sid in self._soi_cache:
            return self._soi_cache[sid]
        runs = self._runs()
        if sid not in runs:
            raise KeyError(sid)
        ids = runs[sid]
        G, C = self.G, self.C
        rr = Rnd(self.seed, "town", self.id, "lots", sid, slot=self.slot)
        kind_d = str(self.label[ids[0]])
        style = C["address_style"]["numbering"]
        B = G["block"]
        lane = B["lane_m"]
        # the order of walking along the lane: west -> east, or from the end nearer a gate (by_gate_order)
        order = list(ids)
        if style == "by_gate_order":
            a = np.array([self.bx[order[0]], self.by[order[0]]])
            b = np.array([self.bx[order[-1]], self.by[order[-1]]])
            gp = np.array([[g["x"], g["y"]] for g in self.gates])
            if np.hypot(*(gp - b).T).min() < np.hypot(*(gp - a).T).min():
                order.reverse()
        wts = self._house_weights(kind_d)
        dt = _dwell_templates()
        lm_by_block = {}
        for l in self.landmarks:
            if l["block"] and l["kind"] in ("inn_building", "temple_building", "castle_building", "hotel_building", "hospital_building", "prison_building",
                                           "warehouse_building", "bath_house_building", "granary_building", "customs_house_building"):
                lm_by_block.setdefault(l["block"], []).append(l)
        lots, cn, cs, seq = [], 0, 0, 0
        town_pop_left = 0
        for bi, i in enumerate(order, 1):
            bp = int(self.block_pop[i])
            bid = self._bid(i)
            lms = lm_by_block.get(bid, [])
            if bp <= 0 and not lms:
                continue
            if self.cf_on:                                       # CF3: the lots are the real lots of the face (cityform_bld), same keys + btype/floors/roof/footprint
                cn, cs, seq = self._soi_block_cf(i, bi, bp, lms, sid, kind_d, style, dt, lots, cn, cs, seq)
                continue
            x0, w = float(self.bx[i] - self.bw[i] / 2), float(self.bw[i])
            y0, h = float(self.by[i] - self.bh[i] / 2), float(self.bh[i])
            fr_min = C["lot_frontage_m"][0]
            slots = max(1, int(w // fr_min)) * 2
            kinds_pool = sorted(wts)
            mean_occ = sum(wts[k] * (sum(dt[k]["occupants"]) / 2.0) for k in kinds_pool)
            n = int(np.clip(math.ceil(bp / max(mean_occ, 1.0)), 1 if bp > 0 else 0, slots))
            n = max(n, min(len(lms), slots))
            if n == 0:
                continue
            ns = (n + 1) // 2
            nsouth = n - ns
            kinds = [rr.wpick(wts) for _ in range(n)]
            for j, l in enumerate(lms[:n]):
                kinds[j] = l["kind"].replace("_building", "")
                kinds[j] = {"inn": "inn", "temple": "temple", "castle": "castle", "hotel": "inn", "hospital": "hospital", "prison": "prison", "warehouse": "dock_warehouse",
                            "bath_house": "row_house", "granary": "farmhouse", "customs_house": "shop_house"}.get(kinds[j], "row_house")
                if kinds[j] not in dt:
                    kinds[j] = "row_house"
            nl = min(len(lms), n)
            staff = [min(4, bp // (n + 2)) if bp > 0 else 0 for _ in range(nl)]
            occ = list(staff) + [0] * (n - nl)
            rest_pop = bp - sum(staff)
            free_idx = list(range(nl, n)) or list(range(n))
            occ_w = [(sum(dt[kinds[j]]["occupants"]) / 2.0) * rr.uni(0.7, 1.3) for j in free_idx]
            for j, v in zip(free_idx, _largest_remainder(rest_pop, occ_w)):
                occ[j] += v
            # partition widths
            def split(m):
                ww = [rr.uni(0.7, 1.3) for _ in range(m)]
                s = sum(ww)
                xs = [x0]
                for q in ww:
                    xs.append(xs[-1] + w * q / s)
                return xs
            xn, xs_ = split(ns), (split(nsouth) if nsouth else [x0, x0 + w])
            for side, cnt, xx in (("N", ns, xn), ("S", nsouth, xs_)):
                for j in range(cnt):
                    kidx = (0 if side == "N" else ns) + j
                    kd = kinds[kidx]
                    if side == "N":
                        cn += 1
                        local = cn
                        num_main = 2 * (cn - 1) + 1
                    else:
                        cs += 1
                        local = cs
                        num_main = 2 * cs
                    seq += 1
                    if style == "odd_even_sides":
                        num = str(num_main)
                    elif style in ("sequential_along", "by_gate_order"):
                        num = str(seq)
                    elif style == "by_block_then_lot":
                        num = f"{bi}-{(0 if side == 'N' else ns) + j + 1}"
                    elif style == "by_sector_grid":
                        num = f"{chr(65 + (int(self.gx[i]) // 8) % 26)}{int(self.gy[i]) // 8}-{seq}"
                    elif style == "by_floor_and_unit":
                        num = str(num_main)
                    else:
                        num = str(seq)
                    ya = (y0, y0 + h / 2 - lane / 2) if side == "N" else (y0 + h / 2 + lane / 2, y0 + h)
                    xa, xb = xx[j], xx[j + 1]
                    lot = {"number": num, "soi_id": sid, "block": bid, "side": side, "district": kind_d, "kind": kd, "occ": occ[kidx],
                           "x": round((xa + xb) / 2, 2), "y": round((ya[0] + ya[1]) / 2, 2), "w": round(xb - xa, 2), "d": round(ya[1] - ya[0], 2)}
                    if kidx < len(lms):
                        lot["landmark"] = lms[kidx]["id"]
                    if kd in ("apartment_block", "skyscraper"):
                        units = max(1, math.ceil(occ[kidx] / 2.8))
                        lot["units"] = units
                        lot["floors"] = max(1, math.ceil(units / 8))
                    lots.append(lot)
                    # a back house on the same lot: number n/1 (rare; takes its people from the lot)
                    if lot["occ"] >= 5 and kd in ("row_house", "shop_house", "hut", "courtyard_house") and rr.u() < G["block"]["backlot_share"] * 3:
                        take = max(1, lot["occ"] // 4)
                        lot["occ"] -= take
                        sub = dict(lot, number=f"{num}/1", occ=take, kind="hut" if kd != "hut" else "hut", back=True, d=round(lot["d"] * 0.4, 2))
                        sub.pop("landmark", None)
                        sub.pop("units", None)
                        sub.pop("floors", None)
                        lots.append(sub)
        label = self._soi_label(sid, ids)
        for lot in lots:
            lot["address_th"] = f"{lot['number']} {label}"
            lot["id"] = f"{self.id}_{sid}_h{_san(lot['number'])}"
        out = {"id": f"{self.id}_{sid}", "key": sid, "name": label, "district": f"d_{kind_d}", "blocks": [self._bid(i) for i in order], "lots": lots,
               "x": float(np.mean([self.bx[i] for i in ids])), "y": float(np.mean([self.by[i] for i in ids])), "reasons": ["civ_town_soi_run", "civ_town_numbering_style"]}
        self._soi_cache[sid] = out
        return out

    def _cf_kind(self, bt, dt):
        """the dwelling template of a building type in this era (first of the list whose era range holds)"""
        e = era_index(self.era)
        for k in BLD.P()["kind_map"][bt]:
            if k in dt and era_index(dt[k]["era_range"][0]) <= e <= era_index(dt[k]["era_range"][1]):
                return k
        return "hut" if "hut" in dt else sorted(dt)[0]

    def _soi_block_cf(self, i, bi, bp, lms, sid, kind_d, style, dt, lots, cn, cs, seq):
        """CF3: the lots of face i for a lane. People: the face's population shared by the lots by what each can hold (floors x footprint / m2 per person)."""
        cl = BLD.lots_of(self, i)
        if not cl:
            return cn, cs, seq
        bid = self._bid(i)
        n = len(cl)
        lm_lots = [j for j, l in enumerate(cl) if l["lm"]]
        occ = [0] * n
        nl = min(len(lm_lots), len(lms))
        staff = min(4, bp // (n + 2)) if bp > 0 else 0
        for j in lm_lots[:nl]:
            occ[j] = staff
        rest = bp - staff * nl
        free = [j for j in range(n) if not (j in lm_lots[:nl])] or list(range(n))
        wts = [max(cl[j]["raw"], 1e-6) for j in free]
        for j, v in zip(free, _largest_remainder(rest, wts)) if rest > 0 else ():
            occ[j] += v
        ns = sum(1 for l in cl if l["side"] == "N")
        cnt = {"N": 0, "S": 0}
        for j, l in enumerate(cl):
            side = l["side"]
            cnt[side] += 1
            if side == "N":
                cn += 1
                num_main = 2 * (cn - 1) + 1
            else:
                cs += 1
                num_main = 2 * cs
            seq += 1
            idx_in = cnt[side] - 1
            if style == "odd_even_sides" or style == "by_floor_and_unit":
                num = str(num_main)
            elif style == "by_block_then_lot":
                num = f"{bi}-{(0 if side == 'N' else ns) + idx_in + 1}"
            elif style == "by_sector_grid":
                num = f"{chr(65 + (int(self.gx[i]) // 8) % 26)}{int(self.gy[i]) // 8}-{seq}"
            else:
                num = str(seq)
            kd = self._cf_kind(l["bt"], dt)
            lm_k = lm_lots.index(j) if j in lm_lots else -1
            if 0 <= lm_k < len(lms):
                kd = {"inn": "inn", "temple": "temple", "castle": "castle", "hotel": "inn", "hospital": "hospital", "prison": "prison", "warehouse": "dock_warehouse",
                      "bath_house": "row_house", "granary": "farmhouse", "customs_house": "shop_house"}.get(lms[lm_k]["kind"].replace("_building", ""), "row_house")
                if kd not in dt:
                    kd = "row_house"
            lot = {"number": num, "soi_id": sid, "block": bid, "side": side, "district": kind_d, "kind": kd, "occ": occ[j],
                   "x": round(float(l["cx"]), 2), "y": round(float(l["cy"]), 2), "w": round(float(l["w"]), 2), "d": round(float(l["d"]), 2)}
            if 0 <= lm_k < len(lms):
                lot["landmark"] = lms[lm_k]["id"]
            if kd in ("apartment_block", "skyscraper"):
                lot["units"] = max(1, math.ceil(occ[j] / 2.8))
            lot["btype"], lot["floors"], lot["roof"] = l["bt"], int(l["floors"]), l["roof"]
            lot["footprint"] = [[round(x, 1), round(y, 1)] for x, y in l["fp"]]
            lot["lv"] = round(float(l["v"]), 3)
            lots.append(lot)
        return cn, cs, seq

    def _house_weights(self, kind_d) -> dict:
        G, C = self.G, self.C
        w = dict(G["house_by_district"].get(kind_d) or C["house_weights"])
        dt = _dwell_templates()
        e = era_index(self.era)
        ok = {k: v for k, v in w.items() if k in dt and era_index(dt[k]["era_range"][0]) <= e <= era_index(dt[k]["era_range"][1])}
        if not ok:                                   # nothing in this era from that list: fall back to the culture's list, then any template that exists in the era
            ok = {k: v for k, v in C["house_weights"].items() if k in dt and era_index(dt[k]["era_range"][0]) <= e <= era_index(dt[k]["era_range"][1])}
        if not ok:
            ok = {k: 1.0 for k in ("hut", "row_house", "apartment_block") if era_index(dt[k]["era_range"][0]) <= e <= era_index(dt[k]["era_range"][1])} or {"hut": 1.0}
        s = sum(ok.values())
        return {k: v / s for k, v in ok.items()}

    def house(self, hid) -> dict:
        """L3: one house by its place id `<town>_s<row>_<k>_h<number>` - the lane is computed on demand and cached; same id, same house"""
        if hid in self._house_cache:
            return self._house_cache[hid]
        m = re.match(rf"^{re.escape(self.id)}_(s\d+_\d+)_h(.+)$", hid)
        if not m:
            raise KeyError(hid)
        s = self.soi(m.group(1))
        for lot in s["lots"]:
            self._house_cache[lot["id"]] = lot
        if hid not in self._house_cache:
            raise KeyError(hid)
        return self._house_cache[hid]

    def district_l2(self, did) -> dict:
        """entering a district: every lane of it with its lots (cost grows with the district, not with the town)"""
        sois = [self.soi(s) for s in self.soi_ids(did)]
        return {"district": did, "sois": sois, "houses": sum(len(s["lots"]) for s in sois), "people": sum(l["occ"] for s in sois for l in s["lots"])}

    # ---- the realism rules --------------------------------------------------------------------------------------
    def _subject_idx(self, sub):
        kd = _kinds()["district"]
        if "kind" in sub:
            return np.nonzero(self.label == sub["kind"])[0]
        if "tag" in sub:
            ks = [k for k in set(self.label.tolist()) if sub["tag"] in kd[k]["tags"]]
            return np.nonzero(np.isin(self.label, ks))[0]
        return np.array([], int)

    def _feat_pts(self, f):
        fs = f if isinstance(f, list) else [f]
        pts = []
        for k in fs:
            pts += self.features.get(k, [])
        return np.array(pts) if pts else None

    def _blk_to_pts(self, idx, pts):
        d = np.full(len(idx), 1e18)
        for p in pts:
            d = np.minimum(d, _rect_dist(p[0], p[1], self.bx[idx], self.by[idx], self.bw[idx], self.bh[idx]))
        return d

    def check(self, core=False) -> list:
        """every realism rule of the template that applies to this era, measured on the drawn town ->
        [{rule, ok, applicable, strength, th, reasons, detail}]. Rules whose subject or target does not exist here are applicable=False."""
        if self._check_cache is not None:
            return self._check_cache if (core or not self.cf_on) else self._check_cache + self._cf3_rules()
        rules = _kinds()["rules"]
        tol = self.G["tol"]
        out = []
        for rid in self.T["rules"]:
            ru = rules[rid]
            ers = ru["eras"]
            if ers != "all" and self.era not in ers:
                out.append({"rule": rid, "ok": True, "applicable": False, "strength": ru["strength"], "th": ru["th"], "reasons": ru["reasons"], "detail": "era"})
                continue
            res = self._eval(ru, tol)
            out.append({"rule": rid, "ok": True if res is None else res[0], "applicable": res is not None, "strength": ru["strength"], "th": ru["th"],
                        "reasons": ru["reasons"], "detail": "" if res is None else res[1]})
        if self.cf_on:
            out += self._cf_rules()
        self._check_cache = out
        return out if (core or not self.cf_on) else out + self._cf3_rules()

    def _cf3_rules(self) -> list:
        """CF3 soft rules, evaluated lazily (never inside make): the population fits the buildings, every lot touches a street. Both on a deterministic sample"""
        c = self._cfb
        if "rules" not in c:
            f = BLD.fit(self)
            tol = BLD.P()["fit"]["tol"]

            def row(rid, ok, th, detail):
                return {"rule": rid, "ok": bool(ok), "applicable": True, "strength": "soft", "th": th, "reasons": [], "detail": detail}

            c["rules"] = [row("cf_pop_fit", abs(f["ratio"] - 1.0) <= tol, "คนในเมืองลงตัวกับอาคาร (ชั้น x ฐาน x คน/ตร.ม.) ภายใน 5%",
                              f"{f['ratio']:.3f} on {f['n_blocks']} blocks, alpha {f['alpha']:.3f}"),
                          row("cf_lots_touch_street", f["touch_frac"] >= 0.999, "ทุกแปลงติดถนน", f"{f['touch_frac']:.4f} of {f['n_lots']} lots")]
        return c["rules"]

    def _cf_rules(self) -> list:
        """CF2 soft rules, measured on the drawn streets (cityform mode only): road area share, block length, no dangling road, bridges only where a
        level <= 2 road crosses water, a railway that is not laid along a road. Hard rule (streets connected) stays in _lane_components."""
        st, ru = self.cf_stats, CF.params()["rules"]
        lo, hi = ru["road_share"]
        bl, bf = ru["block_len"], ru["block_len_frac"]

        def row(rid, ok, th, detail, applicable=True):
            return {"rule": rid, "ok": bool(ok), "applicable": applicable, "strength": "soft", "th": th, "reasons": [], "detail": detail}

        return [
            row("cf_road_share", lo <= st["road_share"] <= hi, "ถนนคิดเป็น 18–32% ของพื้นที่เมือง", f"{st['road_share']:.3f} of {st['land_area_km2']:.2f} km2"),
            row("cf_block_length", st["block_len_frac"] >= bf, "บล็อกส่วนใหญ่ยาว 60–250 ม.", f"{st['block_len_frac']:.2f} in {bl[0]}-{bl[1]} m of {st['n_detail']}",
                applicable=st["n_detail"] >= ru["block_len_min_n"]),                      # a hamlet of a dozen blocks is not a sample
            row("cf_no_dangling", st["dangling"] == 0, "ไม่มีถนนสายหลัก/รองขาดลอย", f"{st['dangling']} dangling"),
            row("cf_bridge_only_main", st["bridge_misuse"] == 0, "สะพานเฉพาะถนนระดับ 0–2 ข้ามน้ำ", f"{st['bridge_misuse']} local streets in water"),
            row("cf_rail_own_line", st["rail_parallel_frac"] <= ru["rail_parallel_max"], "รางรถไฟมีแนวของตัวเอง ไม่วิ่งบนถนน", f"{st['rail_parallel_frac']:.3f} parallel",
                applicable=bool(self.rail)),
        ]

    def _eval(self, ru, tol):
        rel, sub, tgt, par = ru["relation"], ru["subject"], ru.get("target") or {}, ru.get("params") or {}
        R = self.R
        if "building" in sub:
            bl = [l for l in self.landmarks if l["kind"] == sub["building"]]
            if not bl:
                return None
            if rel in ("at_feature",):
                pts = self._feat_pts(tgt["feature"])
                if pts is None:
                    return None
                bad = [l["id"] for l in bl if min(np.hypot(pts[:, 0] - l["x"], pts[:, 1] - l["y"])) > max(tol["at_feature_m"], 1.6 * self.cell)]
                return (not bad, f"{len(bl)} {sub['building']}, far: {bad[:3]}")
            if rel == "exists_at_crossing":
                cr = self.features.get("road_crossing_water")
                if not cr:
                    return None
                miss = [c for c in cr if not any(abs(c[0] - l["x"]) < 40 and abs(c[1] - l["y"]) < 40 for l in bl)]
                return (not miss, f"{len(cr)} crossings, {len(bl)} bridges")
            if rel == "replaces_after_era":
                after = era_index(par.get("era_after", "gunpowder"))
                if era_index(self.era) <= after:
                    return None
                return (self.wall_kind == "none" and (self.ring_road or True), f"wall={self.wall_kind}")
            if rel in ("outside_core_edge", "inside_walls"):
                return None
            return None
        idx = self._subject_idx(sub)
        if len(idx) == 0:
            return None
        if rel == "downstream_of":
            if self.water_intake is None:
                return None
            di = float(np.array(self.water_intake) @ self.flow)
            m = float(self.down[idx].mean())
            return (m > di, f"mean down {m:.0f} vs intake {di:.0f}")
        if rel == "downwind_of":
            tg = self._subject_idx(tgt)
            tg = np.array([i for i in tg if i not in set(idx.tolist())], int)
            if len(tg) == 0:
                return None
            d = self.P[idx].mean(0) - self.P[tg].mean(0)
            return (float(d @ self.wind) > 0, f"dot {float(d @ self.wind):.0f}")
        if rel == "upwind_of":
            tg = self._subject_idx(tgt)
            if len(tg) == 0:
                return None
            kd = _kinds()["district"]
            bad = []
            for k in set(self.label[idx].tolist()):
                ci = np.nonzero(self.label == k)[0]
                for k2 in set(self.label[tg].tolist()):
                    cj = np.nonzero(self.label == k2)[0]
                    if float((self.P[cj].mean(0) - self.P[ci].mean(0)) @ self.wind) <= 0:
                        bad.append((k, k2))
            return (not bad, f"{bad[:2]}")
        if rel == "on_high_ground":
            return (float(self.elev[idx].mean()) > float(self.elev[self.inside].mean()) if self.inside.any() else True, f"{self.elev[idx].mean():.1f}m vs {self.elev.mean():.1f}m")
        if rel == "on_low_ground":
            return (float(self.elev[idx].mean()) <= float(self.elev.mean()) + 0.1 * float(np.ptp(self.elev)), f"{self.elev[idx].mean():.1f}m vs {self.elev.mean():.1f}m")
        if rel == "outside_walls":
            frac = float((~self.inside[idx]).mean())
            return (frac >= 0.999 if ru["strength"] == "hard" else frac >= 0.7, f"{frac:.2f} outside")
        if rel == "on_unwanted_land":
            pct = float((self.elev <= self.elev[idx].mean()).mean())
            return (pct <= 0.62, f"elev percentile {pct:.2f}")
        if rel == "at_feature":
            pts = self._feat_pts(tgt["feature"])
            if pts is None:
                return None
            d = self._blk_to_pts(idx, pts).min()
            return (d <= max(tol["at_feature_m"], 0.8 * self.cell), f"{d:.0f}m")
        if rel == "within_m":
            mx = par["max_m"]
            if "feature" in tgt:
                fl = tgt["feature"] if isinstance(tgt["feature"], list) else [tgt["feature"]]
                pts = self._feat_pts([f for f in fl if f != "spaceport"])
                d = float(self.dsp[idx].min()) if ("spaceport" in fl and self.spaceport) else 1e18
                if pts is not None:
                    d = min(d, float(self._blk_to_pts(idx, pts).min()))
                if d >= 1e18:
                    return None
            else:
                tg = self._subject_idx(tgt)
                if len(tg) == 0:
                    return None
                d = 1e18
                for j in tg:
                    d = min(d, float(_rect_dist(self.bx[j], self.by[j], self.bx[idx], self.by[idx], self.bw[idx], self.bh[idx]).min() - 0) - 0.0)
                d = max(d - 0.0, 0.0)
            return (d <= mx, f"{d:.0f}m <= {mx}")
        if rel == "central":
            tg = tgt.get("feature") or tgt.get("building")
            c = self.P[idx].mean(0)
            if tg == "well":
                w = [l for l in self.landmarks if l["kind"] == "well"]
                if not w:
                    return None
                d = min(math.hypot(c[0] - l["x"], c[1] - l["y"]) for l in w)
                return (d <= max(80, 2 * self.cell), f"{d:.0f}m")
            d = math.hypot(*c)
            return (d <= tol["centre_frac"] * R, f"{d:.0f}m of {R:.0f}")
        if rel == "clustered":
            need = par.get("min_count", 3)
            ids = set(idx.tolist())
            comp, best = set(), 0
            for s in ids:
                if s in comp:
                    continue
                stack, c = [s], {s}
                while stack:
                    q = stack.pop()
                    for j in self._nb[q]:
                        if j in ids and j not in c:
                            c.add(j)
                            stack.append(j)
                comp |= c
                best = max(best, len(c))
            return (best >= min(need, len(ids)) if self.N >= 40 else True, f"largest cluster {best}")
        if rel == "coverage_within_m":
            ws = np.array([[l["x"], l["y"]] for l in self.landmarks if l["kind"] == "well"])
            if len(ws) == 0:
                return None
            pop_idx = [i for i in idx if self.block_pop[i] > 0]
            if not pop_idx:
                return None
            far = [i for i in pop_idx if np.hypot(ws[:, 0] - self.bx[i], ws[:, 1] - self.by[i]).min() > par["max_m"]]
            return (not far, f"{len(far)} of {len(pop_idx)} blocks beyond {par['max_m']}m")
        if rel == "along_feature":
            pts = self._feat_pts(tgt["feature"])
            if pts is None:
                return None
            d = float(self._blk_to_pts(idx, pts).min())
            return (d <= 3 * self.cell, f"{d:.0f}m")
        return None

    def violations(self, hard_only=True):
        return [c for c in self.check() if c["applicable"] and not c["ok"] and (c["strength"] == "hard" or not hard_only)]

    # ---- integrity ---------------------------------------------------------------------------------------------
    def integrity(self, sample_sois=None) -> dict:
        """the integrity rules (towns/common.json): unique number per lane, houses <= population, lots on a lane, streets connected.
        sample_sois=None -> every lane of the town (costly for megacities)."""
        sois = [self.soi(s) for s in (self.soi_ids() if sample_sois is None else sample_sois)]
        dup = []
        for s in sois:
            seen = set()
            for l in s["lots"]:
                if l["number"] in seen:
                    dup.append((s["key"], l["number"]))
                seen.add(l["number"])
        buildings = sum(len(s["lots"]) for s in sois)
        houses = sum(1 for s in sois for l in s["lots"] if l["occ"] > 0)          # a house has someone living in it; an empty landmark is a building
        people = sum(l["occ"] for s in sois for l in s["lots"])
        # streets connected: lanes are linked when their blocks touch (edge) - one component over all lanes that carry houses
        comp = self._lane_components()
        return {"duplicate_numbers": dup, "houses": houses, "buildings": buildings, "people": people, "pop": self.pop, "lanes": len(sois),
                "min_household": self.G["density"]["household_min"], "lane_components": comp}

    def _lane_adj(self):
        self._runs()
        if getattr(self, "_adj_c", None) is not None:
            return self._adj_c
        adj = {s: set() for s in self._runs()}
        for i in range(self.N):
            for j in self._nb[i]:
                a, b = self._run_of[i], self._run_of[j]
                if a != b:
                    adj[a].add(b)
        # roads and the river cut the block grid: two lanes are still joined over a road (a gap of <= 1.9 cells) and over the river by a bridge
        P = self.P[: self.N] if hasattr(self, "P") else None
        if P is not None and self.N:
            d = np.hypot(P[:, None, 0] - P[None, :, 0], P[:, None, 1] - P[None, :, 1])
            ii, jj = np.nonzero(np.triu(d <= 1.9 * self.cell, 1))
            for i, j in zip(ii.tolist(), jj.tolist()):
                a, b = self._run_of[i], self._run_of[j]
                if a == b:
                    continue
                if self._crosses_river(P[i], P[j]) is not None:
                    continue                                          # over the river only by a bridge (below)
                adj[a].add(b)
                adj[b].add(a)
            for bq in self.bridges:                                   # a bridge joins every lane within 3.5 cells of its road head, both banks
                if self.cf_on:                                    # big faces: the block's own rectangle reaches the bridge head
                    near = np.nonzero(_rect_dist(bq["x"], bq["y"], self.bx, self.by, self.bw, self.bh) <= 3.5 * self.cell)[0]
                else:
                    near = np.nonzero(np.hypot(P[:, 0] - bq["x"], P[:, 1] - bq["y"]) <= 3.5 * self.cell)[0]
                runs_n = sorted({self._run_of[int(i)] for i in near})
                for a in runs_n:
                    for b in runs_n:
                        if a != b:
                            adj[a].add(b)
        self._adj_c = adj
        return adj

    def _lane_components(self) -> int:
        adj = self._lane_adj()
        seen, n = set(), 0
        for s in adj:
            if s in seen:
                continue
            n += 1
            st = [s]
            seen.add(s)
            while st:
                q = st.pop()
                for t in adj[q]:
                    if t not in seen:
                        seen.add(t)
                        st.append(t)
        return n

    # ---- v2 place dicts ------------------------------------------------------------------------------------------
    def _layer(self):
        if self.tid == "farming_village":
            return "หมู่บ้าน"
        return "นคร" if self.pop >= 100000 else "เมือง"

    def places(self, scope="town", houses=False, with_rooms=False, dwelling_kw=None) -> dict:
        """valid v2 place dicts + routes. scope: "town" (the town + its districts + routes between districts) |
        a district id "d_<kind>" (its lanes + routes between lanes, and the routes joining it to the neighbouring districts' lanes are NOT written:
        districts connect through their own routes) | a lane key "s<row>_<k>" (its houses; rooms with with_rooms).
        Ids are stable: lane `<town>_s<row>_<k>`, house `<lane>_h<number>`. Minutes come from real distances (5 km/h)."""
        P, Rt = [], []
        tp = {"id": self.id, "name": self.name, "layer_name": self._layer(), "links": "routes", "src": "cosmos", "tags": [self.tid],
              "about": f"{template(self.tid)['th']} ประชากรราว {self.pop:,} คน ยุค {self.era} วัฒนธรรม {self.C['th']}", "can": ["walk", "talk", "eat", "sleep", "trade"],
              "gen": {"seed_channel": "town", "template": self.tid, "era": self.era, "culture": self.cid, "pop": self.pop, "reasons": ["civ_town_places_materialized"]}}
        if self.parent:
            tp["parent"] = self.parent
        if scope == "town":
            P.append(tp)
            ds = self.districts()
            for d in ds:
                P.append({"id": f"{self.id}_{d['id']}", "name": d["name"], "parent": self.id, "layer_name": "ย่าน", "links": "routes", "src": "cosmos", "tags": [d["kind"]] + list(d["tags"]),
                          "about": f"{d['th']} ของ{self.name} ผู้คนราว {d['pop']:,} คน", "can": ["walk", "talk"],
                          "gen": {"district": d["kind"], "pop": d["pop"], "reasons": ["civ_town_district_placed"]}})
            Rt = self._district_routes(ds)
            for d in ds:                         # the town is a container (links: routes): its doors to each district are routes from the centre
                dist = math.hypot(*d["centroid"])
                Rt.append({"id": f"{self.id}__{self.id}_{d['id']}", "a": self.id, "b": f"{self.id}_{d['id']}", "minutes": max(1, math.ceil(dist * 1.25 / WALK_M_PER_MIN)),
                           "km": round(dist * 1.25 / 1000, 3), "way": "road"})
            if self.cf_on:                       # CF4: the transport nodes are places of the town (cap `place_cap`), their minutes follow the streets
                np_, nr_ = TR.place_cards(self, ds)
                P += np_
                Rt += nr_
        elif scope.startswith("d_"):
            for sid in self.soi_ids(scope):
                s = self.soi(sid)
                P.append({"id": s["id"], "name": s["name"], "parent": f"{self.id}_{s['district']}", "layer_name": "ซอย", "src": "cosmos", "tags": ["soi"],
                          "about": f"{s['name']} {len(s['lots'])} หลัง", "can": ["walk", "talk"], "gen": {"lane": sid, "reasons": ["civ_town_soi_run"]}})
            Rt = self._soi_routes(scope)
        else:
            s = self.soi(scope)
            kd = {"hut": "กระท่อม", "row_house": "ห้องแถว", "shop_house": "บ้านร้านค้า", "courtyard_house": "บ้านล้อมลาน", "manor_house": "คฤหาสน์", "inn": "โรงเตี๊ยม",
                  "apartment_block": "ตึกอพาร์ตเมนต์", "skyscraper": "ตึกระฟ้า", "farmhouse": "บ้านไร่", "stilt_house": "เรือนใต้ถุน", "temple": "วิหาร", "castle": "ปราสาท",
                  "dock_warehouse": "โกดังท่า", "hospital": "สถานพยาบาล", "prison": "เรือนจำ", "longhouse": "เรือนยาว", "factory": "โรงงาน", "palace": "วัง"}
            for lot in s["lots"]:
                pl = {"id": lot["id"], "name": f"บ้านเลขที่ {lot['number']} {s['name']}", "parent": s["id"], "layer_name": "บ้าน", "src": "cosmos", "tags": [lot["kind"]],
                      "about": f"{kd.get(lot['kind'], lot['kind'])} มีผู้อยู่ราว {lot['occ']} คน ({lot['address_th']})", "can": ["walk", "talk", "sleep", "eat"],
                      "gen": {"number": lot["number"], "kind": lot["kind"], "occ": lot["occ"], "reasons": ["civ_town_house_stable_id"]}}
                if with_rooms:
                    from . import dwelling
                    kw = dict(dwelling_kw or {})
                    dw = dwelling.generate(self.seed, lot["id"], lot["kind"], occupants=max(1, lot["occ"]), era=self.era, culture=self.cid, **kw)
                    out = dw.places(lot["id"], name=pl["name"], card=pl)
                    P += out["places"]
                    Rt += out["routes"]
                else:
                    P.append(pl)
        return {"places": P, "routes": Rt}

    def _district_routes(self, ds):
        """routes between districts that touch: minutes from the distance of their centres (+ a detour when a river lies between)"""
        by = {d["kind"]: d for d in ds}
        edges = {}
        kind_of = {i: str(self.label[i]) for i in range(self.N)}
        for i in range(self.N):
            for j in self._nb[i]:
                a, b = kind_of[i], kind_of[j]
                if a != b:
                    edges[tuple(sorted((a, b)))] = True
        # components: if water splits the districts, join the nearest pair across it by the bridge
        out, seen = [], set()
        for a, b in sorted(edges):
            ca, cb = np.array(by[a]["centroid"]), np.array(by[b]["centroid"])
            dist = float(np.hypot(*(ca - cb)))
            cross = self._crosses_river(ca, cb)
            if cross is not None:
                dist = float(np.hypot(*(ca - cross)) + np.hypot(*(cross - cb)))
            m = max(1, math.ceil(dist * 1.25 / WALK_M_PER_MIN))
            out.append({"id": f"{self.id}_d_{a}__{self.id}_d_{b}", "a": f"{self.id}_d_{a}", "b": f"{self.id}_d_{b}", "minutes": m, "km": round(dist * 1.25 / 1000, 3), "way": "road"})
            seen.update((a, b))
        # connect leftovers (a district with no touching neighbour, e.g. across a river) to the nearest district
        parent = {d["kind"]: d["kind"] for d in ds}

        def f(x):
            while parent[x] != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        for a, b in edges:
            parent[f(a)] = f(b)
        roots = {f(d["kind"]) for d in ds}
        while len(roots) > 1:
            best = None
            for d1 in ds:
                for d2 in ds:
                    if f(d1["kind"]) < f(d2["kind"]):
                        dd = np.hypot(*(np.array(d1["centroid"]) - np.array(d2["centroid"])))
                        if best is None or dd < best[0]:
                            best = (dd, d1, d2)
            dist, d1, d2 = best
            cross = self._crosses_river(np.array(d1["centroid"]), np.array(d2["centroid"]))
            if cross is not None:
                dist = float(np.hypot(*(np.array(d1["centroid"]) - cross)) + np.hypot(*(cross - np.array(d2["centroid"]))))
            out.append({"id": f"{self.id}_d_{d1['kind']}__{self.id}_d_{d2['kind']}", "a": f"{self.id}_{d1['id']}", "b": f"{self.id}_{d2['id']}",
                        "minutes": max(1, math.ceil(dist * 1.25 / WALK_M_PER_MIN)), "km": round(dist * 1.25 / 1000, 3), "way": "road"})
            parent[f(d1["kind"])] = f(d2["kind"])
            roots = {f(d["kind"]) for d in ds}
        return out

    def _crosses_river(self, a, b):
        """the bridge point nearest to the straight line a-b when the line crosses the river, else None"""
        if self.river is None or not self.bridges:
            return None
        for p, q in zip(self.river[:-1], self.river[1:]):
            if _seg_hit(a, b, p, q):
                br = min(self.bridges, key=lambda x: np.hypot(x["x"] - (a[0] + b[0]) / 2, x["y"] - (a[1] + b[1]) / 2))
                return np.array([br["x"], br["y"]])
        return None

    def _soi_routes(self, did):
        adj = self._lane_adj()
        kind = did[2:]
        ids = set(self.soi_ids(did))
        out, seen = [], set()
        dcen = np.array(self.districts_by_kind()[kind]["centroid"])
        for a in sorted(ids):
            sa = self.soi(a)
            dist = math.hypot(sa["x"] - dcen[0], sa["y"] - dcen[1])
            out.append({"id": f"{self.id}_d_{kind}__{self.id}_{a}", "a": f"{self.id}_d_{kind}", "b": f"{self.id}_{a}", "minutes": max(1, math.ceil(dist * 1.25 / WALK_M_PER_MIN)),
                        "km": round(dist * 1.25 / 1000, 3), "way": "path"})
        for a in sorted(ids):
            for b in sorted(adj[a] & ids):
                key = tuple(sorted((a, b)))
                if key in seen:
                    continue
                seen.add(key)
                sa, sb = self.soi(a), self.soi(b)
                dist = math.hypot(sa["x"] - sb["x"], sa["y"] - sb["y"])
                out.append({"id": f"{self.id}_{key[0]}__{self.id}_{key[1]}", "a": f"{self.id}_{a}", "b": f"{self.id}_{b}", "minutes": max(1, math.ceil(dist / WALK_M_PER_MIN)),
                            "km": round(dist / 1000, 3), "way": "path"})
        return out


def _poly_dist_pts(P, pts):
    d = np.full(len(P), 1e18)
    for p in pts:
        d = np.minimum(d, np.hypot(P[:, 0] - p[0], P[:, 1] - p[1]))
    return d


def make(seed, kind, pop, era, id="town", name=None, culture_id=None, parent=None, site=None, culture=None, pack=None, cityform=False) -> Town:
    """kind = a template id or a settlement kind (river_town, port_town, spaceport_town, countryside ...).
    cityform=True (CF2, new worlds only): streets grow in phases and the blocks are their faces; False = the grid town, byte for byte as before"""
    with ADJ.using(pack if pack is not None else ADJ.active_pack()):
        return _make(seed, kind, pop, era, id=id, name=name, culture_id=culture_id, parent=parent, site=site, culture=culture, cityform=cityform)


def _make(seed, kind, pop, era, id="town", name=None, culture_id=None, parent=None, site=None, culture=None, cityform=False) -> Town:
    tid = template_for(kind)
    cid = culture_id or culture
    if cid is None:
        cid = Rnd(seed, "town", id, "culture").wpick(template(tid)["culture_weights"])
    return Town(seed, tid, pop, era, cid, id, name=name, parent=parent, site=site, cityform=cityform)


def from_civ(seed, st: dict, era: str, culture_id=None, parent=None, pack=None, cityform=False) -> Town:
    """a settlement of civ.surface_civ (id, name, pop, kind) -> its town (the same id, name and population; nothing else is invented)"""
    kind = st.get("kind") or "river_town"
    try:
        template_for(kind)
    except KeyError:
        kind = "farming_village" if st["pop"] < 1500 else "river_town"
    return make(seed, kind, st["pop"], era, id=st["id"], name=st.get("name"), culture_id=culture_id, parent=parent, pack=pack, cityform=cityform)


def codes_used() -> list:
    return list(gen()["reasons"])


# COSMOSVAR A1 · every Town method runs with the pack its town was built under (loaders merge that pack's overrides)
def _town_with_pack(fn):
    def w(self, *a, **k):
        with ADJ.using(getattr(self, "pack", None) or ADJ.active_pack()):
            return fn(self, *a, **k)
    w.__name__ = getattr(fn, "__name__", "town")
    w.__doc__ = getattr(fn, "__doc__", None)
    return w


for _n in list(vars(Town)):
    if not _n.startswith("__") and callable(getattr(Town, _n)):
        setattr(Town, _n, _town_with_pack(getattr(Town, _n)))
