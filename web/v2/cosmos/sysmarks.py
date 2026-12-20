"""SPACE3D S4 (12-19) · in-system marks: what a system layer shows - ports, lanes, holding orbits, concessions, platforms, hideouts, frontier signals, news.
Placed from the REAL structure of the built system (star, bodies, belts, moons, jump edge) and from the galaxy marks of that system (S3 marks.py):
a system with a trade port gets the port and its sub-marks, a chokepoint naval base gets platforms and jump-edge mines, an underground galaxy mark gets a
hideout / drop point, the natural marks come from the star and the bodies. Deterministic (seedrng "sysmarks"), computed on demand per system (cheap, cached on
the Ctx) - never stored in a save. Armband AND disc worlds (a disc world has no frontier systems: the frontier marks never appear there).

    data/cosmos/system_marks.json         the catalogue: id · th · icon · group · tiers · rule · at · hook · natural · temp (+ parent · from · odd · p · needs_choke)
    sysmarks.place(c, i)                  [row] every static mark of system i (author side; no secrecy) - row = {id, type, at, parent, faction, from}
    sysmarks.visible(db, i, holders, ...) {"types": [[id, icon, th, natural, temp]], "rows": [[type idx, at, parent idx|-1, faction]]} what the held maps show in system i
                                          (the same held-map logic as marks.visible: a tier shows its OWN faction's marks; news needs a fact the PC knows)
    sysmarks.hooks(db, near, hops, now_min)  [{type, sys, body, at, tier, tiers, faction, hook, layer: "system"}] the in-system marks a quest can hang on
"""
import json
import math
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import galaxy as GX, world as W, adjust as ADJ, stellar, sysx, marks as MK
from .seedrng import rng

VERSION = 1
DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
FILE = "system_marks.json"
GIANTS = ("gas_giant", "ice_giant", "hot_jupiter")
NEWS_MAP = {"distress": "s_rescue", "missing_ship": "s_rescue", "siege": "s_closure", "battle": "s_closure", "epidemic": "s_closure"}


@lru_cache(maxsize=1)
def _cat() -> dict:
    return json.loads((DATA / FILE).read_text(encoding="utf-8"))


def cat() -> dict:
    return _cat()


def types() -> list:
    return _cat()["types"]


def type_row(tid) -> dict:
    return next((t for t in types() if t["id"] == tid), None)


# ── the structure the rules read ────────────────────────────────────────────────────────────────
class F:
    pass


def _facts(c, i, sd, sx) -> F:
    g = c.g
    f = F()
    f.c, f.i, f.sd, f.sx = c, i, sd, sx
    f.seed = c.seed
    f.armband = g.explored is not None
    f.frontier = f.armband and not bool(g.explored[i])
    f.choke = bool(int(g.flags[i]) & GX.FL_CHOKE)
    f.owner = int(g.owner[i])
    m = MK.marks_of(c)
    lo, hi = np.searchsorted(m.sys, i, "left"), np.searchsorted(m.sys, i, "right")
    f.gm = {}
    for r in range(int(lo), int(hi)):
        f.gm.setdefault(m.tids[int(m.ti[r])], int(m.fac[r]))
    f.feat, f.odd = g.kind_of(i, "feat"), g.kind_of(i, "odd")
    f.star = sd["star"]
    f.bodies = [b for b in sd["bodies"] if b.get("type", "planet") == "planet" and b.get("au") is not None]
    f.giants = [b for b in f.bodies if b["kind"] in GIANTS]
    f.rocky = [b for b in f.bodies if b["kind"] not in GIANTS]
    live = [b for b in f.rocky if b.get("habitable")]
    f.home = (live or sorted(f.rocky, key=lambda b: abs((b.get("temp_k") or 0) - 290)) or f.giants or [None])[0]
    f.belts = [(k, b) for k, b in enumerate(sx["belts"]) if b["id"] == "asteroid_belt"]
    f.big_moons = [(b, mm) for b in f.bodies for mm in sx["bodies"].get(b["id"], {}).get("moons", []) if mm["big"]]
    f.hz = sd.get("hab_zone_au") or [0.5, 1.5]
    f.port = None
    f.lit = float(f.star.get("lum_now") or 0.0) >= 0.01 and int(f.star.get("stage", 3)) in (2, 3, 4)
    return f


def _match(f, t):
    """(source galaxy mark / oddity, faction) that lets the rule place this type here, or None"""
    for k in t.get("from") or []:
        if k in f.gm:
            return k, f.gm[k]
    for k in t.get("odd") or []:
        if f.odd == k:
            return "odd:" + k, f.owner
    return None


def _body_at(b, **kw):
    return dict({"body": b["id"]}, **kw)


def _home_at(f, **kw):
    if f.home is not None:
        return _body_at(f.home, **kw)
    return dict({"au": round(math.sqrt(f.hz[0] * f.hz[1]), 4)}, **kw)


def _edge_at(f, r, **kw):
    return dict({"edge": True, "angle_deg": round(r.random() * 360, 1)}, **kw)


# ── the rules: each returns [(at, extra)] (empty = not here) ────────────────────────────────────
def n_flare(f, t, r):
    s = f.star
    exotic = s.get("kind") in ("star_o", "star_b", "wolf_rayet", "magnetar", "pulsar", "red_giant") or int(s.get("stage", 3)) <= 2
    ok = exotic or (s.get("class") == "M" and r.random() < t.get("p", 0.75))
    if not ok or s.get("kind") in ("black_hole_stellar", "white_dwarf", "neutron_star"):
        return []
    return [({"zone": "inner", "au_from": 0.0, "au_to": round(max(f.hz[0] * 0.9, 0.05), 4)}, {})]


def n_radbelt(f, t, r):
    gs = [b for b in f.giants if b.get("magnetic_field") == "strong" and r.random() < t.get("p", 0.7)]
    return [(_body_at(b, radii=14), {}) for b in gs[:2]]


def n_hab(f, t, r):
    return [({"zone": "habitable", "au_from": f.hz[0], "au_to": f.hz[1]}, {})] if f.lit else []


def n_frost(f, t, r):
    return [({"orbit": True, "au": f.sd.get("frost_line_now_au")}, {})] if f.lit and f.sd.get("frost_line_now_au") else []


def n_skim(f, t, r):
    return [(_body_at(f.giants[0]), {})] if f.giants else []


def n_debris(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    if f.sx.get("derelict"):
        return [({"orbit": True, "au": f.sx["derelict"]["au"], "obj": "derelict_station"}, {"src": m[0]})]
    if f.belts:
        return [({"belt": f.belts[0][0]}, {"src": m[0]})]
    return [({"orbit": True, "au": round(float(f.sd["edge_au"]) * 0.4, 4)}, {"src": m[0]})]


def c_port(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    return [(_home_at(f), {"src": m[0]})]


def c_lane_in(f, t, r):
    return [({"from": {"emergence": True}, "to": f.port["at"]}, {})]


def c_lane_out(f, t, r):
    ang = (float(f.sd["emergence"]["angle_deg"]) + 180 + (r.random() - 0.5) * 80) % 360
    return [({"from": f.port["at"], "to": {"edge": True, "angle_deg": round(ang, 1)}}, {})]


def c_holding(f, t, r):
    return [(dict(f.port["at"], orbit_radii=round(4 + r.random() * 5, 1)), {})]


def c_customs(f, t, r):
    src = f.port["src"]
    m = _match(f, t)
    if not (m or src in ("port", "capital", "secadm")):                   # a free port has no customs buoy unless the galaxy says so
        return []
    return [({"emergence": True}, {"src": (m or (src,))[0]})]


def c_relay(f, t, r):
    m = _match(f, t)
    return [(_edge_at(f, r), {"src": m[0]})] if m else []


def c_lodging(f, t, r):
    return [(dict(f.port["at"]), {})]


def c_market(f, t, r):
    return [(dict(f.port["at"]), {})] if r.random() < t.get("p", 0.9) else []


def c_guild(f, t, r):
    return [(dict(f.port["at"]), {})] if (r.random() < t.get("p", 0.75) or "job_board" in f.gm) else []


def c_quarantine(f, t, r):
    m = _match(f, t)
    return [(_home_at(f, orbit_radii=9), {"src": m[0]})] if m else []


def _rocks(f, r, n_max=4):
    out = []
    for k, b in f.belts:
        out += [{"belt": k, "rock": j + 1} for j in range(2)]
    out += [_body_at(b) for b in f.rocky if not b.get("life") or b["life"] == "none"]
    out += [{"body": b["id"], "moon": mm["id"]} for b, mm in f.big_moons if mm["kind"] != "habitable_moon"]
    r.shuffle(out)
    return out[:max(1, int(1 + r.random() * n_max))]


def k_concession(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    return [(a, {"src": m[0]}) for a in _rocks(f, r)]


def k_depot(f, t, r):
    m = _match(f, t)
    return [(dict(f.port["at"] if f.port else _home_at(f), orbit_radii=round(3 + r.random() * 3, 1)), {"src": m[0]})] if m else []


def k_freight(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    src = {"belt": f.belts[0][0]} if f.belts else (_body_at(f.giants[0]) if f.giants else None)
    sink = (f.port["at"] if f.port else (_home_at(f) if f.home else None))
    if src is None or sink is None or src == sink or (src.get("body") and src.get("body") == sink.get("body")):
        return []
    return [({"from": src, "to": sink}, {"src": m[0]})]


def g_sensor(f, t, r):
    m = _match(f, t)
    if not (m or f.choke):
        return []
    src = m[0] if m else "choke"
    out = [({"emergence": True}, {"src": src})]
    if f.choke or r.random() < 0.5:
        out.append((_edge_at(f, r), {"src": src}))
    return out


def g_police(f, t, r):
    m = _match(f, t)
    return [(dict(f.port["at"] if f.port else _home_at(f)), {"src": m[0]})] if m else []


def g_nofly(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    if f.home is not None:
        return [(_body_at(f.home, radius_au=round(0.02 + r.random() * 0.06, 4)), {"src": m[0]})]
    return [({"zone": "star", "au_from": 0.0, "au_to": round(max(f.hz[0] * 0.5, 0.03), 4)}, {"src": m[0]})]


def m_platform(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    base = f.port["at"] if f.port else _home_at(f)
    return [(dict(base, orbit_radii=round(6 + 2 * j + r.random(), 1), slot=j), {"src": m[0]}) for j in range(1 + int(r.random() * 3))]


def m_hidden(f, t, r):
    m = _match(f, t)
    if not m or not f.bodies:
        return []
    cand = [b for b in f.giants if f.sx["bodies"].get(b["id"], {}).get("moons")] or f.bodies
    b = cand[int(r.random() * len(cand))]
    at = {"behind": b["id"]}
    mo = f.sx["bodies"].get(b["id"], {}).get("moons")
    if mo:
        at["moon"] = mo[int(r.random() * len(mo))]["id"]
    return [(at, {"src": m[0]})]


def m_mines(f, t, r):
    m = _match(f, t)
    if not (m and f.choke):
        return []
    return [({"edge": True, "angle_deg": f.sd["emergence"]["angle_deg"], "arc_deg": 70}, {"src": m[0]})]


def m_ambush(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    if f.belts:
        return [({"belt": f.belts[int(r.random() * len(f.belts))][0]}, {"src": m[0]})]
    return [({"emergence": True, "offset_deg": round(15 + r.random() * 30, 1)}, {"src": m[0]})]


def _hide_spot(f, r):
    if f.belts:
        return {"belt": f.belts[int(r.random() * len(f.belts))][0]}
    if f.big_moons:
        b, mm = f.big_moons[int(r.random() * len(f.big_moons))]
        return {"body": b["id"], "moon": mm["id"]}
    return {"orbit": True, "au": round(float(f.sd["edge_au"]) * 0.55, 4)}


def u_hideout(f, t, r):
    m = _match(f, t)
    return [(_hide_spot(f, r), {"src": m[0]})] if m else []


def u_drop(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    ls = f.sx.get("lagrange") or f.sx.get("trojans")
    if ls:
        return [({"lagrange": 0, "of": ls[0].get("of")}, {"src": m[0]})]
    return [(_hide_spot(f, r), {"src": m[0]})]


def u_blind(f, t, r):
    m = _match(f, t)
    if not m:
        return []
    to = {"belt": f.belts[0][0]} if f.belts else (_home_at(f) if f.home else {"star": True})
    return [({"from": {"emergence": True}, "to": to}, {"src": m[0]})]


def f_subsurface(f, t, r):
    m = _match(f, t)
    if not (f.frontier and m and f.bodies):
        return []
    if f.big_moons and r.random() < 0.5:
        b, mm = f.big_moons[int(r.random() * len(f.big_moons))]
        return [({"body": b["id"], "moon": mm["id"]}, {"src": m[0]})]
    pool = f.rocky or f.bodies
    return [(_body_at(pool[int(r.random() * len(pool))]), {"src": m[0]})]


def f_naming(f, t, r):
    if not (f.frontier and f.bodies and int(f.star.get("stage", 3)) >= 2 and r.random() < t.get("p", 0.6)):
        return []
    return [({"star": True}, {})]


def f_ancient(f, t, r):
    m = _match(f, t)
    if not (f.frontier and m):
        return []
    return [(_hide_spot(f, r), {"src": m[0]})]


RULES = {k: v for k, v in dict(globals()).items() if k[:2] in ("n_", "c_", "k_", "g_", "m_", "u_", "f_") and callable(v)}
for _k in ("w_rescue", "w_closure", "w_comet"):
    RULES[_k] = None                                      # temporary marks: made in visible() from the news / the orbit of the day


# ── placing ─────────────────────────────────────────────────────────────────────────────────────
def place_system(c, i, sd=None, sx=None) -> list:
    """every static mark of system i (author side). Deterministic; cached on the Ctx."""
    cache = c.__dict__.setdefault("_smarks", {})
    if i in cache:
        return cache[i]
    if sd is None:
        sd = c.system(i)
    if sx is None:
        sx = sysx.extras(sd, c.g.kind_of(i, "feat"), c.g.kind_of(i, "odd"), c.pack)
    with ADJ.using(c.pack):
        f = _facts(c, i, sd, sx)
        rows, byt = [], {}
        for t in types():
            fn = RULES.get(t["rule"])
            if fn is None or (t.get("armband_only") and not f.armband):
                continue
            if t.get("needs_choke") and not f.choke:
                continue
            par = t.get("parent")
            if par and par not in byt:
                continue
            r = rng(c.seed, "sysmarks", i, t["id"])
            for at, ex in fn(f, t, r):
                src = ex.get("src")
                fac = f.gm.get(src, f.owner) if src else f.owner
                row = {"id": f"{i}.{len(rows)}", "type": t["id"], "at": at, "parent": byt[par]["id"] if par else None, "faction": int(fac), "from": src}
                rows.append(row)
                byt.setdefault(t["id"], row)
                if t["id"] == "s_port":
                    f.port = {"at": at, "src": src}
        cache[i] = rows
        return rows


def place(c, i) -> list:
    return place_system(c, int(i))


def body_of(row):
    at = row.get("at") or {}
    if not isinstance(at, dict):
        return None
    return at.get("body") or (at.get("to") or {}).get("body")


# ── news / orbit marks of the day ───────────────────────────────────────────────────────────────
def _comet_rows(c, i, sd, day):
    if not sd.get("objects"):
        return []
    pos = stellar.positions(sd, float(day))
    lim = float((sd.get("hab_zone_au") or [0, 1.5])[1]) * 1.3
    out = []
    for o in sd["objects"]:
        if o["id"] == "comets":
            p = pos.get(f"comet{o['n']}")
            if p and math.hypot(*p) <= lim:
                out.append({"id": f"{i}.c{o['n']}", "type": "s_comet", "at": {"comet": o["n"], "au": round(math.hypot(*p), 3)}, "parent": None, "faction": int(c.g.owner[i]),
                            "from": None, "temp": True})
    return out[:2]


def news_rows(db, i, now_min, holders, known, pc_facts, author, day=None):
    """rescue / port-closure marks from the galaxy news marks of system i (S3's logic: needs a fact the PC knows), + comet passes from the orbit of the day"""
    c = W.ctx(db)
    sd = c.system(i)
    out = []
    if now_min is not None:
        vis = MK.visible(db, holders, known=known, pc_facts=pc_facts, now_min=now_min, author=author, only={i})
        rows = place_system(c, i)
        has_port = any(r["type"] == "s_port" for r in rows)
        port = next((r for r in rows if r["type"] == "s_port"), None)
        seen = set()
        for v in vis:
            tid = NEWS_MAP.get(v["type"])
            if not tid or not v.get("temp") or tid in seen:
                continue
            if tid == "s_closure" and not has_port:
                continue
            seen.add(tid)
            r = rng(c.seed, "sysmarks", i, tid)
            at = dict(port["at"]) if tid == "s_closure" else {"orbit": True, "au": round(float(sd["edge_au"]) * (0.3 + 0.4 * r.random()), 4)}
            out.append({"id": f"{i}.n{len(out)}", "type": tid, "at": at, "parent": port["id"] if tid == "s_closure" else None, "faction": int(v["faction"]), "from": v["type"],
                        "temp": True, "expires": v.get("expires")})
    if day is not None:
        out += _comet_rows(c, i, sd, day)
    return out


# ── held-map secrecy (the same logic as marks.visible) ──────────────────────────────────────────
def _allow(db, holders):
    from . import maptiers as MT
    tab = MT.table(db)
    allow = {}

    def add(tier, f):
        row = tab["tiers"].get(tier) or {}
        allow.setdefault(tier, set()).add(None if not row.get("per_faction") else (int(f) if f is not None else -9))
    if "public" in tab["tiers"]:
        add("public", None)
    for h in holders or []:
        for tr in MT._stack(tab, h["tier"]):
            add(tr, h.get("faction"))
    return allow


def seen_by(tiers, faction, allow) -> bool:
    for tr in tiers:
        fs = allow.get(tr)
        if fs and (None in fs or int(faction) in fs or int(faction) < 0):
            return True
    return False


def visible(db, i, holders, known=None, pc_facts=None, now_min=None, author=False, day=None) -> dict:
    """{"types": [[id, icon, th, natural, temp]], "rows": [[type idx, at, parent idx|-1, faction]]} what the held maps show in system i.
    Natural marks are the system itself (always listed); tier marks follow the held maps; frontier marks need the system to be known (the caller is in it);
    a news mark needs a fact the PC knows (author side: all)."""
    c = W.ctx(db)
    i = int(i)
    by = {t["id"]: t for t in types()}
    rows = place_system(c, i)
    allow = None if author else _allow(db, holders)
    keep = []
    for r in rows:
        t = by[r["type"]]
        if t.get("natural") or author or seen_by(t["tiers"], r["faction"], allow):
            keep.append(r)
    keepid = {r["id"] for r in keep}
    keep = [r for r in keep if not r["parent"] or r["parent"] in keepid]
    keep += news_rows(db, i, now_min, holders, known, pc_facts, author, day)
    tl, rr, ix = [], [], {}
    for r in keep:
        if r["type"] not in tl:
            tl.append(r["type"])
    ids = {r["id"]: n for n, r in enumerate(keep)}
    for r in keep:
        rr.append([tl.index(r["type"]), r["at"], ids.get(r["parent"], -1), r["faction"]])
    return {"types": [[t, by[t]["icon"], by[t]["th"], int(bool(by[t]["natural"])), int(bool(by[t]["temp"]))] for t in tl], "rows": rr}


# ── hooks ───────────────────────────────────────────────────────────────────────────────────────
def _candidates(c) -> np.ndarray:
    g = c.g
    m = MK.marks_of(c)
    cand = np.zeros(g.n, bool)
    cand[m.sys] = True
    cand |= g.odd >= 0
    if g.explored is not None:
        cand |= g.explored == 0
    return np.nonzero(cand)[0]


def hooks(db, near=None, hops=None, now_min=None) -> list:
    """the in-system marks a quest can hang on: [{type, sys, body, at, tier, tiers, faction, hook, layer: "system"}]. Author side: no secrecy.
    `near` + `hops`: only systems within that many jumps. Static marks (+ the news ones alive at now_min when given)."""
    c = W.ctx(db)
    d = None if near is None else MK._hop_set(c, near, hops)
    by = {t["id"]: t for t in types()}
    out = []
    cand = _candidates(c)
    if d is not None:
        cand = cand[d[cand] >= 0]
    for i in cand.tolist():
        for r in place_system(c, i):
            t = by[r["type"]]
            if t.get("hook"):
                out.append({"type": t["id"], "sys": int(i), "body": body_of(r), "at": r["at"], "tier": (t["tiers"] or [None])[0], "tiers": list(t["tiers"]),
                            "faction": r["faction"], "hook": t["hook"], "layer": "system"})
    if now_min is not None:
        for r in MK.news_marks(db, now_min):
            tid = NEWS_MAP.get(r["type"])
            if not tid or (d is not None and d[r["sys"]] < 0):
                continue
            rows = place_system(c, r["sys"])
            port = next((x for x in rows if x["type"] == "s_port"), None)
            if tid == "s_closure" and not port:
                continue
            t = by[tid]
            out.append({"type": tid, "sys": int(r["sys"]), "body": body_of(port) if tid == "s_closure" else None, "at": port["at"] if tid == "s_closure" else None,
                        "tier": "public", "tiers": ["public"], "faction": r["faction"], "hook": t["hook"], "layer": "system", "temp": True, "expires": r["expires"]})
    return out
