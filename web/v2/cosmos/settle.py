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
from .settle_build import TownBuild
from .settle_read import TownRead
from .settle_check import TownCheck


class Town(TownBuild, TownRead, TownCheck):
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


for _n in [n for c in (Town, TownBuild, TownRead, TownCheck) for n in vars(c)]:      # the moved methods live on its parents
    if not _n.startswith("__") and callable(getattr(Town, _n)):
        setattr(Town, _n, _town_with_pack(getattr(Town, _n)))
