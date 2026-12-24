"""MAPGEN G6 · the data the on-screen maps draw (read-only, fog-aware). The picture never sends a number back (plan 6A.6): every figure
here is computed on this side; the screen only places it.

    screen.here(db, now_min, view)                       which layer the PC is in + the stack (space > system > surface > town > building)
    screen.space(db, now_min, view, zoom, cx, cy)        the galaxy as the PC knows it: named known systems, rumours, a dim crowd (aggregated into
                                                         cells when zoomed out), jump edges, range ring, fuel, faction names
    screen.system(db, now_min, view, sid)                one system at the game day: star, zones, orbits, belts, fly-in line
    screen.surface(db, now_min, view, pid)               a planet: the era's raster (url) + the labels as a list (SVG on screen)
    screen.surface_png(db, pid, w, h)                    the raster bytes (cached under <db>/Cache/cosmos/raster - deletable)
    screen.town(db, now_min, view, pid, lane=None)       L1 districts / roads / river (L3 lots with house numbers for one lane)
    screen.dwelling(db, now_min, view, pid)              room frames (+ side stack / ring / modules), furniture shadows, people the PC sees
    screen.answer(db, now_min, layer, id, ...)           the one door the endpoint uses

Fog: a system the PC has never heard of has NO name and NO id in any payload (a dim dot at most); rumour = name only; been = details.
Nothing here writes a file except the raster cache under Cache/ (the campaign's own save is never touched).
"""
import hashlib
import io
import math
from pathlib import Path

import numpy as np

from .. import atlas
from ..scene import Save, PC
from . import world as W
from . import galaxy as GX

ST_NONE, ST_RUMOUR, ST_KNOWN, ST_BEEN = 0, 1, 2, 3
STATE_WORD = {ST_RUMOUR: "rumour", ST_KNOWN: "known", ST_BEEN: "been"}
MAX_NAMED = 1500            # named systems drawn one by one in a view; beyond this the rest fold into cells
MAX_DOTS = 1800             # unknown dots drawn one by one in a view; beyond this they fold into cells
CELLS = 34                  # cells across the view when folded
MAX_EDGES = 4000
STAR_COL = {"star_o": "#9bb0ff", "star_b": "#aabfff", "star_a": "#cad7ff", "star_f": "#f8f7ff", "star_g": "#fff4ea", "star_k": "#ffd2a1",
            "star_m": "#ffb27a", "red_giant": "#ff8f66", "supergiant": "#ffe0c0", "wolf_rayet": "#b9a6ff", "white_dwarf": "#e8f0ff",
            "neutron_star": "#cfe6ff", "pulsar": "#d6ecff", "magnetar": "#e6d6ff", "black_hole_stellar": "#6b6f80"}


class NoLayer(ValueError):
    pass


# ── fog ─────────────────────────────────────────────────────────────────────────────────────────
def _sys_states(save, c, view):
    """per-system knowledge as an int8 array (ST_*), from the PC's fog: the places it has (been/heard), the pins, heard rumours and held maps."""
    g = c.g
    st = np.zeros(g.n, np.int8)
    author = view == "author"
    k = atlas.known(save)
    if author:
        st[:] = ST_KNOWN
    pins = W.pins(save.db)
    from . import pinaddr as PA
    secret = set() if author else {p for p, r in PA.rows(save.db).items() if r.get("secret") and PA.hidden(save, p)}
    ov = W.overrides(save.db)
    # places the PC knows (a pinned hand-made system counts through its pin; a generated one through its cs<i> id)
    for pid in (save.places if k is None else k["places"]):
        if pid not in save.places or pid in secret:                       # STARTPIN · a secret place never lights its system up
            continue
        i = None
        r = W.ref_of_id(pid)
        if r and not r.get("body"):
            i = r["sys"]
        elif pid in pins and pins[pid].get("sys") is not None and not pins[pid].get("body") and not pins[pid].get("at"):
            i = int(pins[pid]["sys"])
        elif (save.places[pid] or {}).get("cosmos", {}).get("sys") is not None:
            i = int(save.places[pid]["cosmos"]["sys"])
        if i is None or not 0 <= i < g.n:
            continue
        how = "been" if k is None else (k["places"].get(pid) or {}).get("how")
        st[i] = max(st[i], ST_BEEN if how == "been" else ST_KNOWN)
    # being inside any part of a system = having been to it
    here = save.here()
    i_here = W.sys_of(save, here) if here else None
    if k is not None:
        for pid, row in k["places"].items():
            if row.get("how") == "been" and pid in save.places:
                j = W.sys_of(save, pid)
                if j is not None and 0 <= j < g.n:
                    st[j] = max(st[j], ST_BEEN)
    if i_here is not None and 0 <= i_here < g.n:
        st[i_here] = ST_BEEN
    # rumours and maps held
    for ref in ov["heard"]:
        r = W.ref_of_id(ref)
        if r and 0 <= r["sys"] < g.n:
            st[r["sys"]] = max(st[r["sys"]], ST_RUMOUR)
    for m in ov["maps"]:
        for j in m.get("systems") or []:
            if 0 <= int(j) < g.n:
                st[int(j)] = max(st[int(j)], ST_RUMOUR)
        if m.get("center") is not None and m.get("radius_ly") is not None and 0 <= int(m["center"]) < g.n:
            ctr = g.pos[int(m["center"])]
            near = np.hypot(g.pos[:, 0] - ctr[0], g.pos[:, 1] - ctr[1]) <= float(m["radius_ly"])
            st[near] = np.maximum(st[near], ST_RUMOUR)
    if g.explored is not None:                        # SPACE3D S2 · an armband world: the surveyed region is public knowledge; the frontier only what a held map opens
        from . import maptiers as MT
        st = np.maximum(st, MT.known_systems(save.db, MT.held(save, view)))
    return st, i_here


def _pins_by(save, c, view) -> dict:
    """c.pinned_by_sys() the way this viewer may see it: a system the author pinned secret keeps its generated name and id (STARTPIN)"""
    from . import pinaddr as PA
    return {i: p for i, p in c.pinned_by_sys().items() if view == "author" or not PA.hidden(save, p["place"])}


def _sys_name(save, c, view, i) -> str:
    return (_pins_by(save, c, view).get(int(i)) or {}).get("name") or c.g.name(int(i))


def _star_th(c, kind):
    return (c.pack["catalog_kinds"].get(kind) or {}).get("th") if kind else None


# ── space ───────────────────────────────────────────────────────────────────────────────────────
def space(db, now_min=0, view="player", zoom=1.0, cx=None, cy=None, focus=None) -> dict:
    save = Save(db)
    c = W.ctx(db)
    g = c.g
    st, i_here = _sys_states(save, c, view)
    pos = g.pos
    lo, hi = pos.min(0) - 6.0, pos.max(0) + 6.0
    bounds = [float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1])]
    zoom = max(1.0, min(float(zoom or 1.0), 64.0))
    if focus is not None and 0 <= int(focus) < g.n and cx is None:
        cx, cy = float(pos[int(focus)][0]), float(pos[int(focus)][1])
    if cx is None:
        cx, cy = (bounds[0] + bounds[2]) / 2, (bounds[1] + bounds[3]) / 2
    hw, hh = (bounds[2] - bounds[0]) / 2 / zoom, (bounds[3] - bounds[1]) / 2 / zoom
    vb = [float(cx) - hw, float(cy) - hh, float(cx) + hw, float(cy) + hh]
    inv = (pos[:, 0] >= vb[0]) & (pos[:, 0] <= vb[2]) & (pos[:, 1] >= vb[1]) & (pos[:, 1] <= vb[3])
    named = np.nonzero(inv & (st > 0))[0]
    cap = MAX_NAMED if zoom >= 4 else 600                          # a whole-galaxy view names fewer (the rest fold into cells): payload stays small at 10k
    if len(named) > cap:                                      # the nearest to the view's centre stay named
        d = np.hypot(pos[named, 0] - cx, pos[named, 1] - cy)
        named = named[np.argsort(d)[:cap]]
    pins_by = _pins_by(save, c, view)
    sysl = []
    owners_known = {}
    for i in named.tolist():
        gs = {"i": i, "id": W.sys_pid(i), "x": round(float(pos[i][0]), 2), "y": round(float(pos[i][1]), 2), "n": (pins_by.get(i) or {}).get("name") or g.name(i), "s": STATE_WORD[int(st[i])]}
        if i in pins_by:
            gs["id"] = pins_by[i]["place"]
        if st[i] >= ST_KNOWN:
            sk = g.kind_of(i, "star")
            gs.update({"star": sk, "col": STAR_COL.get(sk, "#ffe9a8"), "own": int(g.owner[i]), "hub": bool(int(g.hub[i]) > 0 and g.hub[i] >= 1.0) if hasattr(g, "hub") else False,
                       "deg": int(g.deg[i])})
            if g.kind_of(i, "odd"):
                gs["odd"] = g.kind_of(i, "odd")
                gs["odd_th"] = _star_th(c, gs["odd"])
            if g.kind_of(i, "feat"):
                gs["feat"] = g.kind_of(i, "feat")
                gs["feat_th"] = _star_th(c, gs["feat"])
            if int(g.owner[i]) >= 0:
                owners_known.setdefault(int(g.owner[i]), []).append(i)
        if i == i_here:
            gs["here"] = True
        sysl.append(gs)
    # the dim crowd: no name, no id, just where a light is
    rest = np.nonzero(inv & (st == 0))[0]
    dots, cells = [], []
    if len(rest) <= MAX_DOTS:
        dots = [[round(float(pos[i][0]), 1), round(float(pos[i][1]), 1)] for i in rest.tolist()]
    else:
        gw = max((vb[2] - vb[0]), (vb[3] - vb[1])) / CELLS
        key = ((pos[rest, 0] - vb[0]) // gw).astype(np.int64) * 100000 + ((pos[rest, 1] - vb[1]) // gw).astype(np.int64)
        order = np.argsort(key, kind="stable")
        ks = key[order]
        cut = np.nonzero(np.diff(ks))[0] + 1
        for grp in np.split(order, cut):
            idx = rest[grp]
            cells.append([round(float(pos[idx, 0].mean()), 1), round(float(pos[idx, 1].mean()), 1), int(len(idx))])
    # jump edges: both ends known = solid; one end known + the other not = a dashed way out toward the unknown
    edges = []
    held_maps = None
    if len(g.edges):
        a, b = g.edges[:, 0], g.edges[:, 1]
        ka, kb = st[a] >= ST_KNOWN, st[b] >= ST_KNOWN
        inview = inv[a] | inv[b]
        sel = ka | kb
        if g.explored is not None:                    # SPACE3D S2 · armband: ONLY known lanes are sent (public + held tiers + flown) - an unknown lane is not in the payload, not even dashed
            from . import maptiers as MT
            held_maps = MT.held(save, view)
            sel = np.ones(len(a), bool) if view == "author" else MT.known_edges(save.db, held_maps)
            ka = kb = np.ones(len(a), bool)
        for e in np.nonzero(inview & sel)[0][:MAX_EDGES].tolist():
            ia, ib = int(a[e]), int(b[e])
            solid = bool(ka[e] and kb[e])
            edges.append([round(float(pos[ia][0]), 2), round(float(pos[ia][1]), 2), round(float(pos[ib][0]), 2), round(float(pos[ib][1]), 2), 1 if solid else 0])
    fac = []
    for f, ids in sorted(owners_known.items()):
        if f >= len(g.meta["name_sets"]) - 1:
            continue
        fac.append({"id": f, "name": g.faction_name(f), "x": round(float(np.mean([pos[i][0] for i in ids])), 1), "y": round(float(np.mean([pos[i][1] for i in ids])), 1),
                    "n": len(ids)})
    ship = W.ship(db)
    out = {"ok": True, "layer": "space", "bounds": bounds, "view": [round(v, 2) for v in vb], "zoom": zoom, "n_total": int(g.n),
           "systems": sysl, "dots": dots, "cells": cells, "edges": edges, "factions": fac,
           "range_ly": float(ship["range_ly"]),
           "fuel": None if ship.get("fuel") is None else {"now": ship["fuel"], "tank": ship.get("tank"), "per_ly": ship.get("per_ly", 1.0)},
           "here": None if i_here is None else {"i": int(i_here), "x": round(float(pos[i_here][0]), 2), "y": round(float(pos[i_here][1]), 2), "n": c.name_of(i_here)},
           "author": view == "author", "radius_ly": float(g.meta["radius_ly"])}
    if held_maps is not None:
        out["tiers"] = [{"tier": m["tier"], "faction": m.get("faction"), "holder": m.get("holder") or "pc"} for m in held_maps]
    out["marks"] = _marks_payload(save, c, view, now_min, [gs["i"] for gs in sysl], held_maps)         # SPACE3D S3 · the galaxy marks of the systems in view
    if g.explored is not None:                                    # SPACE3D S4 · the galactic core: an off-band object of an armband galaxy (never a playable system)
        from . import sysx
        out["core"] = sysx.core(g, c.pack)
    return out

# ── space3d (SPACE3D S5a) ───────────────────────────────────────────────────────────────────────
def _seed_int(seed) -> int:
    return int(hashlib.sha1(str(seed).encode("utf-8")).hexdigest()[:8], 16)


GALAXY_LOOKS = ("spiral2", "spiral3", "spiral4", "barred", "flocculent", "ring", "barring", "lenticular", "elliptical", "irregular", "tidal", "polar")


def _galaxy_look(bd: dict, rules: dict, seed) -> None:
    """GALSHAPE 12-22 · which kind of galaxy the space map paints: rules.json `galaxy_look`, else this world's own (from its seed).
    A picture only: no system moves, no distance changes. `shape` / `arms` / `bar` keep describing the same picture."""
    import hashlib
    look = str(rules.get("galaxy_look") or "")
    if look not in GALAXY_LOOKS:
        look = {"ellipse": "elliptical", "cluster": "irregular"}.get(str((rules.get("params") or {}).get("shape") or ""))
    if not look:
        look = GALAXY_LOOKS[int(hashlib.sha256(f"{seed}|galaxy_look".encode()).hexdigest()[:8], 16) % len(GALAXY_LOOKS)]
    bd["look"] = look
    bd["arms"] = {"spiral3": 3, "spiral4": 4}.get(look, 2)
    bd["bar"] = 0.32 if look == "barred" else 0.0


def space3d(db, now_min=0, view="player") -> dict:
    """SPACE3D S5a · the ONE-SHOT payload of the 3D galaxy screen: every system the PC knows as flat arrays (x/z in the galaxy's own frame - an armband world:
    x across the arm, z along it; y = a small deterministic thickness), names only for those, the unknown (frontier / unmapped) as anonymous x,z,y triples,
    known lanes only (index pairs into the known list; bit0 = chokepoint, bit3 = wormhole/long lane, bits1-2 = lane class 0 public / 1 frontier / 2 smuggle / 3 secret; `choke` = [a, b, systems cut off]), sectors, met
    factions, held tiers, the 'what each tier sees' table, the visible marks, the backdrop params, the core, here, range/fuel. Fog is decided HERE: an unknown
    system has no name and no id in the payload. (The old 2D 'space' layer is untouched and still answers its own caps.)"""
    from .seedrng import nprng
    save = Save(db)
    c = W.ctx(db)
    g = c.g
    armband = g.explored is not None
    st, i_here = _sys_states(save, c, view)
    pos = g.pos
    known = np.nonzero(st > 0)[0]
    n = int(len(known))
    loc = np.full(g.n, -1, np.int64)
    loc[known] = np.arange(n)
    yy = np.round(nprng(g.seed, "space3d", "y").normal(0.0, 2.2, g.n), 1)
    pins_by = _pins_by(save, c, view)
    kinds, kind_ix = [], {}
    cols, owns, secs, fls, names, pins = [], [], [], [], [], []
    hub = getattr(g, "hub", None)
    for k, i in enumerate(known.tolist()):
        names.append((pins_by.get(i) or {}).get("name") or g.name(i))
        if i in pins_by:
            pins.append([k, pins_by[i]["place"]])
        fl = 0
        if st[i] >= ST_KNOWN:
            sk = g.kind_of(i, "star")
            if sk is None:
                cols.append(-1)
            else:
                if sk not in kind_ix:
                    kind_ix[sk] = len(kinds)
                    kinds.append([sk, _star_th(c, sk), STAR_COL.get(sk, "#ffe9a8")])
                cols.append(kind_ix[sk])
            owns.append(int(g.owner[i]))
            secs.append(int(g.sec[i]) if armband else -1)
            if hub is not None and g.hub[i] >= 1.0 and int(g.hub[i]) > 0:
                fl |= 1
            if int(g.flags[i]) & GX.FL_CHOKE:
                fl |= 2
            if int(g.flags[i]) & GX.FL_CAPITAL:
                fl |= 4
            if armband and not g.explored[i]:
                fl |= 16
        else:
            cols.append(-1); owns.append(-1); secs.append(-1)
        if i == i_here:
            fl |= 8
        fls.append(fl)
    rest = np.nonzero(st == 0)[0]
    unk = np.column_stack([np.round(pos[rest, 0], 1), np.round(pos[rest, 1], 1), yy[rest]]).ravel().tolist()
    # known lanes only: both ends listed (a disc world: both ends known), the map's own mask on an armband world
    held_maps = MT_held(save, view) if armband else None
    edges, choke, gates = [], [], set()
    if len(g.edges):
        a, b = g.edges[:, 0], g.edges[:, 1]
        sel = (loc[a] >= 0) & (loc[b] >= 0)
        code = None
        if armband:
            from . import maptiers as MT
            sel &= np.ones(len(a), bool) if view == "author" else MT.known_edges(save.db, held_maps)
            code = MT.lanes(c).code
        else:
            sel &= (st[a] >= ST_KNOWN) & (st[b] >= ST_KNOWN)
        chk = {tuple(sorted((int(e[0]), int(e[1])))): int(e[2]) for e in (g.meta.get("choke_edges") or [])}
        for e in np.nonzero(sel)[0].tolist():
            ia, ib = int(a[e]), int(b[e])
            f = 1 if tuple(sorted((ia, ib))) in chk else 0
            if int(g.eflag[e]) & (GX.EDGE_LINK | GX.EDGE_LONG):          # a wormhole / very long lane: its own class (bit3), never the chokepoint style
                f = 8
                gates.add(int(loc[ia])); gates.add(int(loc[ib]))
            if f & 1:
                choke.append([int(loc[ia]), int(loc[ib]), chk[tuple(sorted((ia, ib)))]])
            if code is not None and not (f & 8):
                cl = int(code[e])
                f |= (0 if cl == 0 else 1 if cl == 1 else 2 if cl == 2 else 3) << 1
            edges += [int(loc[ia]), int(loc[ib]), f]
    for k in gates:
        fls[k] |= 32                                               # a wormhole gate end
    # sectors (an armband world only) + the factions the PC has met
    sectors = []
    if armband:
        for k, nm in enumerate(g.meta.get("sector_names") or []):
            m = known[(np.asarray(secs) == k)] if n else known
            sectors.append([nm, round(float(pos[m, 0].mean()), 1) if len(m) else 0.0, round(float(pos[m, 1].mean()), 1) if len(m) else 0.0, int(len(m))])
    fac = []
    for f in sorted({int(g.owner[i]) for i in known.tolist() if st[i] >= ST_KNOWN and int(g.owner[i]) >= 0}):
        if f >= len(g.meta["name_sets"]) - 1:
            continue
        m = known[(g.owner[known] == f) & (st[known] >= ST_KNOWN)]
        fac.append({"id": f, "name": g.faction_name(f), "x": round(float(pos[m, 0].mean()), 1), "z": round(float(pos[m, 1].mean()), 1), "n": int(len(m))})
    ship = W.ship(db)
    out = {"ok": True, "layer": "space3d", "layout": "armband" if armband else "disc", "author": view == "author", "n_total": int(g.n), "n_known": n,
           "i": known.tolist(), "x": np.round(pos[known, 0], 1).tolist(), "z": np.round(pos[known, 1], 1).tolist(), "y": yy[known].tolist(),
           "s": st[known].tolist(), "col": cols, "own": owns, "sec": secs, "fl": fls, "n": names, "pins": pins, "stars": kinds,
           "unk": unk, "edges": edges, "choke": choke, "sectors": sectors, "factions": fac,
           "range_ly": float(ship["range_ly"]),
           "fuel": None if ship.get("fuel") is None else {"now": ship["fuel"], "tank": ship.get("tank"), "per_ly": ship.get("per_ly", 1.0)},
           "here": None if i_here is None else {"k": int(loc[i_here]), "i": int(i_here), "n": c.name_of(i_here)},
           "radius_ly": float(g.meta["radius_ly"]), "tiers": [], "core": None}
    if armband:
        bd = dict(g.meta.get("backdrop") or {})
        bd.update({"seed": _seed_int(g.seed), "radius_ly": float(g.meta["radius_ly"]), "xmax": float(g.meta.get("xmax") or 0), "zmax": float(g.meta.get("zmax") or 0)})
        out["tiers"] = [{"tier": m["tier"], "faction": m.get("faction"), "holder": m.get("holder") or "pc"} for m in held_maps]
        from . import sysx
        co = sysx.core(g, c.pack)
        out["core"] = {"th": co["th"], "mass_sun": co["mass_sun"], "bearing_rad": co["bearing_rad"], "dist_ly": co["dist_ly"]}
    else:
        r0 = (_seed_int(g.seed) % 6283) / 1000.0
        bd = {"shape": "spiral2", "arms": 2, "twist": 3.6, "rot0": r0, "bar": 0.0, "seed": _seed_int(g.seed), "radius_ly": float(g.meta["radius_ly"]), "xmax": 0.0, "zmax": 0.0}
    _galaxy_look(bd, c.rules if hasattr(c, "rules") else W.rules(db), g.seed)
    out["backdrop"] = bd
    out["tier_table"] = _tier_table(db)
    mk = _marks_payload(save, c, view, now_min, known.tolist(), held_maps, rich=True)
    rows = []
    for r in mk["rows"]:
        k = int(loc[r[0]])
        if k >= 0:
            rows.append([k, r[1], r[2]])
    out["marks"] = {"types": mk["types"], "rows": rows}
    return out


def MT_held(save, view):
    from . import maptiers as MT
    return MT.held(save, view)


def _tier_table(db) -> dict:
    from . import maptiers as MT, marks as MK
    out = {}
    for tid, row in MT.table(db)["tiers"].items():
        out[tid] = {"th": row.get("th") or tid, "per_faction": bool(row.get("per_faction")), "stacks_on": list(row.get("stacks_on") or []), "lanes": list(row.get("lanes") or []),
                    "fc": int(row.get("frontier_clusters") or 0), "marks": [[MK.type_row(m)["icon"], MK.type_row(m)["th"]] for m in (row.get("marks") or []) if MK.type_row(m)]}
    return out


def _marks_payload(save, c, view, now_min, ids, held_maps, rich=False) -> dict:
    """{"types": [[id, icon, th, zoom_ly]] (only the types present, sent once), "rows": [[sys, type index]]} - what the held maps show on these systems.
    Disc worlds get the public marks (they hold no tiered map); the author view sees every tier."""
    try:
        from . import marks as MK
        from .. import knows as KN
        author = view == "author"
        holders = held_maps or []
        known = None
        pc_facts = None
        if not author:
            from . import maptiers as MT
            known = MT.known_system_mask(c, holders, save.db)
            fp = KN.facts_fp(save.db)
            if fp.exists() and fp.stat().st_size:
                pc_facts = set(KN.lines(save.db, PC))
        vis = MK.visible(save.db, holders, known=known, pc_facts=pc_facts, now_min=(now_min if (fp_ok(save)) else None), author=author, only=set(ids))
        used = []
        rows = []
        for r in vis:
            if r["type"] not in used:
                used.append(r["type"])
            rows.append([r["sys"], used.index(r["type"])] + ([int(r.get("faction", -1))] if rich else []))
        tt = MK.type_table(used)
        if rich:                                           # SPACE3D S5a · + the tiers that show the type (the screen's tick-boxes filter by them)
            tt = [row + [list(MK.type_row(row[0]).get("tiers") or [])] for row in tt]
        return {"types": tt, "rows": rows}
    except Exception:
        return {"types": [], "rows": []}


def fp_ok(save) -> bool:
    from .. import knows as KN
    fp = KN.facts_fp(save.db)
    return fp.exists() and fp.stat().st_size > 0


# ── system ──────────────────────────────────────────────────────────────────────────────────────
def _public_sys(save, c, view, i) -> bool:
    """SPACE3D-FIX1 (owner 12-19) · an armband world: a system on the public map (or a held map that opens it) shows its inside like an online map -
    star, planets, ports/stations, public marks, the surface and the city map. Secrets still need a higher map (sysmarks filters by tier); building/ship
    interiors still need a visit or a plan. A disc world: False (unchanged)."""
    g = c.g
    if g.explored is None or i is None or not 0 <= int(i) < g.n:
        return False
    from . import maptiers as MT
    return bool(MT.known_system_mask(c, MT.held(save, view), save.db)[int(i)])


def _zone_row(z):
    return {"id": z["id"], "th": z.get("th"), "from": round(float(z["au_from"]), 4), "to": round(float(z["au_to"]), 4)}


def system(db, now_min=0, view="player", sid=None) -> dict:
    from . import stellar
    save = Save(db)
    c = W.ctx(db)
    r = W.ref_of_id(str(sid)) if sid is not None else None
    if r is None and sid in save.places:                                   # a hand-made pinned system id
        i = W.sys_of(save, str(sid))
        r = None if i is None else {"sys": i}
    if r is None or not 0 <= r["sys"] < c.g.n:
        raise NoLayer("no_system")
    i = r["sys"]
    st, i_here = _sys_states(save, c, view)
    state = int(st[i])
    if state == ST_NONE:
        raise NoLayer("unknown_system")                                    # the screen never learns a system the PC has not heard of
    day = float(now_min) / 1440.0
    sysd = c.system(i)
    star = sysd["star"]
    pins_by = _pins_by(save, c, view)
    pinned = i in pins_by
    root = pins_by[i]["place"] if pinned else W.sys_pid(i)
    out = {"ok": True, "layer": "system", "id": root, "sys": i, "name": _sys_name(save, c, view, i), "state": STATE_WORD[state], "day": round(day, 2),
           "star": {"th": star.get("th"), "kind": star.get("kind"), "col": star.get("color") or STAR_COL.get(star.get("kind"), "#ffe9a8"), "lum": round(float(star.get("lum_now") or 1.0), 3)},
           "stage": sysd.get("stage"), "stage_th": sysd.get("stage_th"), "edge_au": round(float(sysd["edge_au"]), 3), "hand": pinned, "author": view == "author"}
    public = state < ST_BEEN and _public_sys(save, c, view, i)
    if state < ST_BEEN and not public:
        out["detail"] = False                                               # heard of, never been: the star and the name, nothing about its worlds
        return out
    out["detail"] = True
    if public:
        out["public"] = True                                               # FIX1 · seen through the public map, not a visit (key absent otherwise: disc payload unchanged)
    from . import pinaddr as PA
    al = {k_: v for k_, v in PA.alias(db).items() if v in save.places and (view == "author" or not PA.hidden(save, v))}
    if pinned and (pins_by[i].get("at") != "is"):
        # a hand-made system: its worlds are the hand-made places inside it; the generator's orbits are NOT shown (they would be a second truth)
        kids = [q for q in save.places if (save.places[q] or {}).get("parent") == root]
        k = atlas.known(save)
        kn = [q for q in kids if k is None or q in k["places"] or public]
        bodies = []
        for n, q in enumerate(sorted(kn, key=lambda q: (save.places[q].get("layer_name") != "สถานีกลาง", q))):
            p = save.places[q]
            stn = p.get("layer_name") == "สถานีกลาง" or (p.get("cosmos") or {}).get("layer") == "station"
            bodies.append({"id": q, "pid": q, "name": p.get("name") or q, "type": "station" if stn else ("ship" if p.get("mobile") else "planet"), "th": p.get("layer_name") or "",
                           "ord": n, "here": q in atlas.chain(save, save.here()), "has_kids": any((save.places[x] or {}).get("parent") == q for x in save.places)})
        out["bodies"] = bodies
        out["zones"] = []
        out["objects"] = []
        out["orbits_symbolic"] = True
        return out
    pos = stellar.positions(sysd, day)
    k = atlas.known(save)
    chain_here = set(atlas.chain(save, save.here()))
    here_on = {W.body_pid(i, cs_["body"]) for cs_ in ((save.places[q] or {}).get("cosmos") or {} for q in chain_here) if cs_.get("hand") and cs_.get("body") and cs_.get("sys") == i}
    bl = []
    for b in sysd["bodies"]:
        if b.get("type") != "planet" or b["id"] not in pos:
            continue
        pid = W.body_pid(i, b["id"])
        hand = al.get(pid)                                                  # STARTPIN · this world is a place the author made
        have = pid in save.places
        kn = (have and (k is None or pid in k["places"])) or public or bool(hand and (k is None or hand in k["places"]))
        from . import materialize as M
        card = M.body_card(c, i, b["id"]) or {}
        row = {"id": b["id"], "pid": pid, "name": (save.place_name(hand) if hand else None) or (save.places[pid].get("name") if have else None) or card.get("name") or b["id"], "type": "planet", "kind": b.get("kind"),
               "th": b.get("kind"), "au": round(float(b["au"]), 4), "ecc": round(float(b.get("ecc", 0.0)), 3), "x": round(pos[b["id"]][0], 4), "y": round(pos[b["id"]][1], 4),
               "hab": bool(b.get("habitable")), "g": b.get("gravity_g"), "zone": b.get("zone"), "rings": bool(b.get("rings")), "known": bool(kn),
               "here": pid in chain_here or hand in chain_here or pid in here_on, "radius": b.get("radius_earth"), "surface": b.get("surface_kind"),
               "moons": [{"id": m["id"], "n": len(b.get("moons") or [])} for m in (b.get("moons") or [])][:4]}
        bl.append(row)
    out["bodies"] = bl
    out["zones"] = [_zone_row(z) for z in sysd["zones"]]
    out["hab_zone"] = [round(float(x), 4) for x in (sysd.get("hab_zone_au") or [])] or None
    out["frost_line"] = round(float(sysd.get("frost_line_au") or 0), 4) or None
    out["objects"] = [{"id": o.get("id"), "th": o.get("th"), "au": round(float(o.get("au") or 0), 4), "width": round(float(o.get("width_au") or 0), 4),
                       "au_to": round(float(o.get("au_to") or 0), 4)} for o in sysd["objects"] if o.get("id") in ("asteroid_belt", "dust_disc")]
    em = sysd.get("emergence") or {}
    tgt = next((b for b in bl if b["here"]), None) or next((b for b in bl if b["hab"]), None) or (bl[0] if bl else None)
    fly = None
    if em.get("au") and tgt:
        try:
            e = stellar.emergence(sysd, day, target=tgt["id"])
            fly = {"from": [round(e["point_au"][0], 3), round(e["point_au"][1], 3)], "to": [round(e["target_at_arrival_au"][0], 4), round(e["target_at_arrival_au"][1], 4)],
                   "days": round(e["days"], 2), "target": tgt["pid"], "target_name": tgt["name"]}
        except (StopIteration, KeyError):
            fly = None
    out["flyin"] = fly
    out["multiplicity"] = sysd.get("multiplicity")
    _system_3d(save, c, view, now_min, i, st, sysd, out)                    # SPACE3D S4 · only ADDED keys (the 2D screen above is unchanged)
    return out


NEW_BODY_KEYS = ("incl", "node", "ring3", "moons3")
NEW_SYSTEM_KEYS = ("x3", "jump_edge_au", "exits", "smarks")


def _exits(save, c, view, i, st, held_maps):
    """the lanes out of system i the PC may draw: an armband world sends ONLY known lanes (S2); a disc world what the space screen shows today (an edge with an end known).
    A system the PC has not heard of keeps no id and no name (a dashed way out toward the unknown)."""
    g = c.g
    a, b = g.edges[:, 0], g.edges[:, 1]
    es = np.nonzero((a == i) | (b == i))[0]
    mask = None
    if g.explored is not None:
        from . import maptiers as MT
        mask = np.ones(len(a), bool) if view == "author" else MT.known_edges(save.db, held_maps or [])
        code = MT.lanes(c).code
    out = []
    for e in es.tolist():
        if mask is not None and not mask[e]:
            continue
        j = int(b[e] if int(a[e]) == i else a[e])
        dx, dy = float(g.pos[j][0] - g.pos[i][0]), float(g.pos[j][1] - g.pos[i][1])
        known = bool(st[j] >= ST_KNOWN)
        row = {"bearing_deg": round(math.degrees(math.atan2(dy, dx)) % 360, 1), "dist_ly": round(math.hypot(dx, dy), 2), "solid": bool(known or mask is not None)}
        if mask is not None:
            row["lane"] = {0: "public", 1: "frontier", 2: "smuggle"}.get(int(code[e]), "secret_military")
        if known:
            row["to"], row["name"], row["state"] = W.sys_pid(j), c.name_of(j), STATE_WORD.get(int(st[j]), "known")
        out.append(row)
    return out[:24]


def _system_3d(save, c, view, now_min, i, st, sysd, out):
    """x3 (what the three.js view draws: star specials + companions, belts, trojans, comets, per-body tilt / ring / moons) · jump_edge_au · exits · smarks (in-system marks
    by held map). Per-body keys incl / node / ring3 / moons3 are added to the existing rows. Nothing here changes a number the 2D screen already sends."""
    from . import sysx, sysmarks as SM
    g = c.g
    sx = sysx.extras(sysd, g.kind_of(i, "feat"), g.kind_of(i, "odd"), c.pack)
    for row in out["bodies"]:
        bx = sx["bodies"].get(row["id"])
        if bx:
            row["incl"], row["node"], row["ring3"], row["moons3"] = bx["incl"], bx["node"], bx["ring"], bx["moons"]
    x3 = {k: v for k, v in sx.items() if k != "bodies"}
    out["x3"] = x3
    out["jump_edge_au"] = round(float(sysd["edge_au"]), 3)
    held = None
    if g.explored is not None:
        from . import maptiers as MT
        held = MT.held(save, view)
    out["exits"] = _exits(save, c, view, i, st, held)
    try:
        from .. import knows as KN
        author = view == "author"
        known = pc_facts = None
        if not author:
            from . import maptiers as MT
            known = MT.known_system_mask(c, held or [], save.db)
            if fp_ok(save):
                pc_facts = set(KN.lines(save.db, PC))
        out["smarks"] = SM.visible(save.db, i, held or [], known=known, pc_facts=pc_facts, now_min=(now_min if fp_ok(save) else None), author=author, day=float(now_min) / 1440.0)
    except Exception:
        out["smarks"] = {"types": [], "rows": []}


# ── surface ─────────────────────────────────────────────────────────────────────────────────────
SURF_SIZE = (940, 510)


def _body_of(save, c, pid):
    p = save.places.get(pid) or {}
    cs = p.get("cosmos") or {}
    ref = W.ref_of_id(pid)
    if cs.get("layer") == "body" and cs.get("sys") is not None:
        i, bid = int(cs["sys"]), cs.get("body")
    elif ref and ref.get("body"):
        i, bid = ref["sys"], ref["body"]
    else:
        raise NoLayer("no_surface")
    sysd = c.system(i)
    b = next((x for x in sysd["bodies"] if x["id"] == bid), None)
    if b is None:
        raise NoLayer("no_surface")
    return i, b


def _surface_obj(c, i, b, tech):
    from . import surface as S
    cache = c.db / "Cache" / W.DIRN / "surf"
    try:
        from . import planet as _pl
        return S.build_surface(c.seed, b, c.pack, tech=tech, cache_dir=cache, pid=f"cs{i}_{b['id']}", cityform=_pl.cityform_arg(c, i, b))
    except S.NoSurface:
        raise NoLayer("no_surface")


def _tech(c):
    t = c.rules.get("tech") or "interstellar"
    return t


def _fog_body(save, c, view, pid, i):
    st, _ = _sys_states(save, c, view)
    k = atlas.known(save)
    if view != "author" and k is not None and pid not in k["places"] and st[i] < ST_BEEN and not _public_sys(save, c, view, i):
        raise NoLayer("unknown_place")


def surface(db, now_min=0, view="player", pid=None) -> dict:
    from . import surface as S, knownmap, render_raster as RR
    save = Save(db)
    c = W.ctx(db)
    i, b = _body_of(save, c, pid)
    _fog_body(save, c, view, pid, i)
    k = atlas.known(save)
    tech = _tech(c)
    s = _surface_obj(c, i, b, tech)
    look = S.tech_era(tech)["map_look"]
    km, win = None, None
    if look not in ("satellite", "hologram"):
        km = knownmap.known_map(s, tech)
        ncols = None if km["whole_planet"] else int(max(56, 2.6 * km["radius_km"] / s.cell_km))
        win = RR._window(s, None, km["origin"], SURF_SIZE, ncols)
    else:
        win = RR._window(s, None, None, SURF_SIZE, None)
    pxf = RR._px(s, win, SURF_SIZE)
    W_, H_ = SURF_SIZE
    labels = []
    if km is not None:
        for t in km["settlements"]:
            if not t["known"]:
                continue
            x, y = pxf(t["shown"][0], t["shown"][1])
            if 6 < x < W_ - 6 and 6 < y < H_ - 6:
                labels.append({"n": t["name"], "x": round(x / W_, 4), "y": round(y / H_, 4), "k": "capital" if t["capital"] else t["kind"], "cap": bool(t["capital"]), "pop": int(t["pop"])})
    else:
        for t in s.settlements:
            x, y = pxf(t["c"], t["r"])
            if 6 < x < W_ - 6 and 6 < y < H_ - 6 and (t["kind"] == "city" or t["capital"]):
                labels.append({"n": t["name"], "x": round(x / W_, 4), "y": round(y / H_, 4), "k": "capital" if t["capital"] else t["kind"], "cap": bool(t["capital"]), "pop": int(t["pop"])})
        for kk in s.continents():
            x, y = pxf(kk["c"], kk["r"])
            if 6 < x < W_ - 6 and 6 < y < H_ - 6:
                labels.append({"n": "ทวีป" + kk["name"], "x": round(x / W_, 4), "y": round(y / H_, 4), "k": "continent", "cap": False, "pop": 0})
    ruins = []
    for rn in s.ruins[:6]:
        x, y = pxf(rn["c"], rn["r"])
        if 6 < x < W_ - 6 and 6 < y < H_ - 6:
            ruins.append({"x": round(x / W_, 4), "y": round(y / H_, 4)})
    sd = c.system(i)
    p = save.places.get(pid) or {}
    k = atlas.known(save)
    town_ids = [{"id": q, "name": pp.get("name") or q} for q, pp in save.places.items()
                if pp.get("parent") == pid and ((pp.get("cosmos") or {}).get("layer") == "town" or (pp.get("gen") or {}).get("template")) and (k is None or q in k["places"])]
    key = hashlib.sha1(f"{c.seed}|{pid}|{tech}|{look}".encode()).hexdigest()[:12]
    return {"ok": True, "layer": "surface", "id": pid, "sys": i, "name": p.get("name") or b.get("id"), "tech": tech, "look": look, "fog": km is not None and not km["whole_planet"],
            "radius_km": None if km is None else km["radius_km"], "size": list(SURF_SIZE), "raster": f"/api/v2/cosmos/raster?id={pid}&v={key}", "labels": labels, "ruins": ruins,
            "towns": town_ids, "gravity": b.get("gravity_g"), "kind": b.get("kind"), "may_be_wrong": km is not None and not km["whole_planet"],
            "land": round(float(s.land_fraction()), 3)}


def surface_png(db, pid) -> bytes:
    from . import surface as S, knownmap, render_raster as RR
    save = Save(db)
    c = W.ctx(db)
    i, b = _body_of(save, c, pid)
    _fog_body(save, c, "player", pid, i)
    tech = _tech(c)
    s = _surface_obj(c, i, b, tech)
    look = S.tech_era(tech)["map_look"]
    km = knownmap.known_map(s, tech) if look not in ("satellite", "hologram") else None
    cache = c.db / "Cache" / W.DIRN / "raster"
    img = RR.render_surface(s, tech=tech, size=SURF_SIZE, known=km, labels=False, cache_dir=cache, title=False)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# ── town ────────────────────────────────────────────────────────────────────────────────────────
def _town_root(save, pid):
    for q in atlas.chain(save, pid):
        p = save.places.get(q) or {}
        if (p.get("cosmos") or {}).get("layer") == "town" or (p.get("gen") or {}).get("template"):
            return q
    return None


def _town_obj(save, root):
    """the settle.Town of a town place (kept in memory by materialize.town_of, shared with play: the second open is instant)."""
    from . import materialize as M
    return M.town_of(save, root)


def _born_ids(db, save):
    ids = {b.get("id") for b in W.born(db)} | {b.get("plot") for b in W.born(db) if b.get("plot")}
    ids |= {q for q, p in save.places.items() if (p or {}).get("src") == "born"}
    return {x for x in ids if x}


# ── town · CF5 (cityform drawing data) ───────────────────────────────────────────────────────────
CF_ST = {"st": 0, "hwy": 1, "ring": 2, "bridge": 3}                            # street kind -> small int
CF_LOTS_MAX = 24                                                               # blocks per near-zoom request


def _flat(pts, nd=0):
    """[[x, y], ...] -> [x0, y0, x1, y1, ...] rounded (nd decimals; 0 = ints)"""
    return [v for x, y in pts for v in ((int(round(x)), int(round(y))) if nd == 0 else (round(float(x), nd), round(float(y), nd)))]


def _cf_widths(tn):
    """street width of lv0..lv4 in metres, the way cityform.py scales it for a small town"""
    from . import cityform as CF
    cfg = CF.params()
    egrp = cfg["era_group"].get(tn.era, "classical")
    w = list(cfg["width_m"][egrp])
    ws = cfg.get("width_scale") or {}
    if egrp in ws.get("groups", ()):
        w = [x * float(np.clip((tn.R / ws["ref_r_m"]) ** ws.get("exp", 0.5), ws["min"], 1.0)) for x in w]
    return [round(x, 1) for x in w], float(cfg["rail_width_m"]), egrp


def _cf_payload(tn, l1, view):
    """what the cityform renderer needs of a town, compact: whole metres, flat point lists, no per-lot data (lots come from `lane=cf:<block ids>`).
    Labels / transport nodes: only the tiers the view may see (hooks(view), the same rule the quest hooks use) - a hidden label never leaves the server."""
    from . import cityform_bld as BLD
    w, rw, egrp = _cf_widths(tn)
    bt = list(BLD.P()["types"])
    rf = ["flat", "gable", "sawtooth", "tin", "special"]
    hk = tn.hooks("author" if view == "author" else "player")
    return {"era": egrp, "w": w, "rw": rw, "bt": bt, "rf": rf, "bid": [b["id"] for b in l1["blocks"]],
            "st": [[int(s["lv"]), CF_ST.get(s["kind"], 0), _flat(s["pts"])] for s in l1["streets"]],
            "rl": [_flat(r) for r in l1["rail"]],
            "bk": [[bt.index(b["bt"]) if b["bt"] in bt else 0, int(round(b["fl"] * 10)), int(round(b["lv"] * 100)), _flat(b["poly"])] for b in l1["blocks"]],
            "nd": [[h["kind"], int(round(h["x"])), int(round(h["y"])), h["name"]] for h in hk if h["group"] == "transport" and h["kind"] not in ("gate", "market")],
            "lb": [[h["kind"], h["group"], int(round(h["x"])), int(round(h["y"])), h["name"]] for h in hk if h["group"] != "transport"]}


def _cf_lots(tn, ids):
    """near zoom: {block id: [[type idx, floors, roof idx, footprint flat (0.1 m)], ...]} for at most CF_LOTS_MAX blocks"""
    from . import cityform_bld as BLD
    bt = list(BLD.P()["types"])
    rf = ["flat", "gable", "sawtooth", "tin", "special"]
    idx = {tn._bid(i): i for i in range(tn.N)}
    out = {}
    for bid in [x for x in ids.split(",") if x][:CF_LOTS_MAX]:
        i = idx.get(bid)
        if i is None:
            continue
        out[bid] = [[bt.index(l["bt"]) if l["bt"] in bt else 0, int(l["floors"]), rf.index(l["roof"]) if l["roof"] in rf else 0, _flat(l["fp"], 1)] for l in BLD.lots_of(tn, i)]
    return out


def town(db, now_min=0, view="player", pid=None, lane=None) -> dict:
    from . import materialize as M
    save = Save(db)
    c = W.ctx(db)
    root = _town_root(save, pid) if pid else None
    if not root:
        raise NoLayer("no_town")
    k = atlas.known(save)
    if view != "author" and k is not None and root not in k["places"] and not _public_sys(save, c, view, W.sys_of(save, root)):
        raise NoLayer("unknown_place")                                     # FIX1 · a town in a public-map system opens like an online map (districts, roads, public places)
    tn = _town_obj(save, root)
    if tn is None:
        raise NoLayer("no_town")
    if lane and str(lane).startswith("cf:") and tn.cf_on:
        return {"ok": True, "layer": "town", "id": root, "cf_lots": _cf_lots(tn, str(lane)[3:])}      # CF5: near zoom asks for the lots of the blocks on screen
    l1 = tn.l1()
    born = _born_ids(db, save)
    here_chain = atlas.chain(save, save.here())
    out = {"ok": True, "layer": "town", "id": root, "name": tn.name, "pop": tn.pop, "era": tn.era, "template": tn.tid, "template_th": l1["town"]["function_th"], "radius": l1["radius"],
           "cell": l1["cell"], "wall_kind": l1["wall_kind"], "limit": l1["limit"], "river": l1["river"], "sea": l1["sea"], "canals": l1["canals"], "flow": l1["flow"], "wind": l1["wind"],
           "roads": [{"k": r["kind"], "p": r["pts"]} for r in l1["roads"]], "gates": [{"x": g_["x"], "y": g_["y"], "n": g_.get("name") or g_.get("th") or ""} for g_ in l1["gates"]],
           "bridges": [{"x": b["x"], "y": b["y"]} for b in l1["bridges"]], "market": l1["market_node"], "spaceport": l1.get("spaceport"), "port": l1.get("port"),
           "blocks": [[b["x"], b["y"], b["w"], b["h"], b["d"]] for b in l1["blocks"]],
           "districts": [{"id": d["id"], "k": d["kind"], "th": d["th"], "n": d["name"], "c": d["centroid"], "pop": d["pop"],
                          "pid": f"{root}_{d['id']}" if f"{root}_{d['id']}" in save.places else None} for d in l1["districts"]],
           "landmarks": [{"k": l["kind"], "x": l["x"], "y": l["y"], "n": l.get("name") or ""} for l in l1["landmarks"]][:80], "author": view == "author"}
    lanes = []
    for sid in tn.soi_ids():
        runs = tn._runs()[sid]
        bx0 = min(float(tn.bx[j] - tn.bw[j] / 2) for j in runs)
        bx1 = max(float(tn.bx[j] + tn.bw[j] / 2) for j in runs)
        by0 = min(float(tn.by[j] - tn.bh[j] / 2) for j in runs)
        by1 = max(float(tn.by[j] + tn.bh[j] / 2) for j in runs)
        lanes.append({"id": sid, "x": round(float(np.mean([tn.bx[j] for j in runs])), 1), "y": round(float(np.mean([tn.by[j] for j in runs])), 1), "n": len(runs),
                      "dk": str(tn.label[runs[0]]), "b": [round(bx0, 1), round(by0, 1), round(bx1, 1), round(by1, 1)]})
    out["lanes"] = lanes
    if tn.cf_on:
        out["cf"] = _cf_payload(tn, l1, view)                                  # CF5: the cityform drawing data (old towns carry no "cf" key)
    out["born"] = sorted(q for q in born if q.startswith(root + "_"))
    out["here_in"] = next((q for q in here_chain if q.startswith(root + "_")), root if root in here_chain else None)
    if lane:
        try:
            s = tn.soi(lane)
        except KeyError:
            raise NoLayer("no_lane")
        out["lane"] = {"id": s["id"], "key": s["key"], "name": s["name"],
                       "lots": [{"id": l["id"], "no": l["number"], "side": l["side"], "x": l["x"], "y": l["y"], "w": l["w"], "d": l["d"], "k": l["kind"], "occ": l["occ"],
                                 "back": bool(l.get("back")), "addr": l["address_th"], "born": l["id"] in born, "real": l["id"] in save.places,
                                 "here": l["id"] in here_chain} for l in s["lots"]]}
    return out


# ── dwelling ────────────────────────────────────────────────────────────────────────────────────
# the little furniture a room kind shows as a faint shadow (fractions of the room; Q20). Only kinds that have something to show.
FURN = {
    "bedroom": [(.12, .15, .5, .42, "bed")], "master_bedroom": [(.1, .12, .52, .42, "bed"), (.72, .1, .2, .3, "chest")], "guest_room": [(.12, .15, .46, .4, "bed")],
    "cabin": [(.1, .15, .5, .4, "bed")], "crew_quarters": [(.1, .12, .8, .22, "bed"), (.1, .62, .8, .22, "bed")], "sleeping_nook": [(.1, .2, .7, .5, "bed")],
    "dormitory": [(.08, .1, .84, .2, "bed"), (.08, .42, .84, .2, "bed"), (.08, .72, .84, .2, "bed")],
    "living_room": [(.12, .55, .45, .25, "sofa"), (.62, .2, .26, .26, "table")], "lounge": [(.1, .55, .5, .25, "sofa"), (.65, .2, .25, .25, "table")],
    "dining_room": [(.25, .25, .5, .5, "table")], "mess": [(.1, .2, .8, .2, "table"), (.1, .6, .8, .2, "table")], "main_room": [(.1, .2, .4, .4, "bed"), (.6, .5, .3, .3, "table")],
    "kitchen": [(.08, .08, .84, .2, "counter"), (.35, .5, .3, .3, "table")], "kitchenette": [(.1, .1, .8, .25, "counter")], "galley": [(.08, .1, .84, .25, "counter")],
    "bathroom": [(.12, .12, .3, .5, "tub"), (.62, .12, .22, .22, "basin")], "toilet": [(.3, .2, .4, .4, "basin")], "wet_cell": [(.2, .2, .6, .6, "tub")],
    "workshop": [(.1, .1, .8, .25, "bench"), (.25, .55, .5, .3, "table")], "office": [(.2, .15, .6, .3, "desk")], "study": [(.15, .15, .55, .3, "desk")],
    "shop_front": [(.08, .1, .84, .2, "counter")], "counter": [(.08, .1, .84, .25, "counter")], "taproom": [(.08, .1, .84, .15, "counter"), (.15, .45, .25, .25, "table"), (.6, .45, .25, .25, "table")],
    "common_room": [(.15, .2, .25, .25, "table"), (.6, .2, .25, .25, "table"), (.38, .6, .25, .25, "table")], "hall": [(.2, .3, .6, .4, "table")],
    "library": [(.05, .08, .9, .16, "shelf"), (.05, .76, .9, .16, "shelf")], "cockpit": [(.3, .1, .4, .2, "console"), (.2, .5, .25, .3, "seat"), (.55, .5, .25, .3, "seat")],
    "bridge": [(.1, .1, .8, .2, "console"), (.2, .55, .2, .25, "seat"), (.6, .55, .2, .25, "seat")], "medbay": [(.1, .2, .35, .5, "bed"), (.55, .2, .35, .5, "bed")],
    "storage": [(.08, .1, .84, .25, "shelf"), (.08, .6, .84, .25, "shelf")], "pantry": [(.08, .1, .84, .8, "shelf")], "cargo_hold": [(.1, .15, .3, .3, "crate"), (.55, .5, .3, .3, "crate")],
    "hydroponics": [(.1, .15, .8, .2, "bed"), (.1, .55, .8, .2, "bed")], "lab": [(.08, .1, .84, .22, "bench"), (.3, .55, .4, .25, "table")],
    "temple_hall": [(.35, .08, .3, .2, "altar")], "shrine": [(.3, .1, .4, .3, "altar")], "throne_room": [(.35, .08, .3, .2, "seat")], "ward": [(.08, .2, .84, .2, "bed"), (.08, .6, .84, .2, "bed")],
}
VIEW_FOR = {"side_stack": "side", "top_only": "top", "ring_section": "ring", "linked_graph": "modules"}


def _pname(save, a):
    return ((save.actors.get(a) or {}).get("name") if isinstance(save.actors.get(a), dict) else None) or a


def _kth(kind):
    from . import dwelling as D
    return D._kind_th().get(kind, kind) if kind else ""


def _dwelling_root(save, pid):
    """the place the dwelling hangs from: the nearest ancestor-or-self with room frames beneath it, or a recipe on it (gen.dwelling / a town lot)."""
    for q in atlas.chain(save, pid):
        p = save.places.get(q) or {}
        if p.get("frame"):
            continue                                                       # a room; keep climbing
        g = p.get("gen") or {}
        if g.get("dwelling") or (g.get("number") is not None and g.get("kind")):
            return q
        for x, pp in save.places.items():
            if pp.get("parent") == q and (pp.get("frame") or any((save.places[y] or {}).get("frame") for y, py in save.places.items() if py.get("parent") == x)):
                return q
    return None


def _recipe(save, c, root):
    """a Dwelling (the generator's, same inputs as the cards) for a dwelling root, or None (then the saved frames are drawn)."""
    from . import dwelling as D, materialize as M
    p = save.places.get(root) or {}
    g = p.get("gen") or {}
    try:
        if g.get("dwelling"):
            r = g["dwelling"]
            return D.generate(c.seed, root, r["template"], occupants=r.get("occupants"), era=r.get("era") or c.rules.get("tech") or "interstellar", culture=r.get("culture"),
                              wealth=r.get("wealth", "common"), size=r.get("size"), pins=r.get("pins"), planet_g=r.get("planet_g", 1.0), gravity=r.get("gravity"))
        if g.get("number") is not None and g.get("kind"):
            tr = _town_root(save, root)
            tn = _town_obj(save, tr) if tr else None
            if tn is not None:
                lot = tn.house(root)
                return D.generate(tn.seed, lot["id"], lot["kind"], occupants=max(1, lot["occ"]), era=tn.era, culture=tn.cid)
    except (KeyError, ValueError, TypeError):
        return None
    return None


def _links_out(dw):
    out = []
    for l in dw.links:
        out.append({"a": l["a"], "b": l["b"], "k": l["kind"], "f": l["floor"] if not l.get("cross") else None, "cross": bool(l.get("cross")), "out": bool(l.get("outside")),
                    "sealed": bool(l.get("sealed"))})
    return out


def dwelling(db, now_min=0, view="player", pid=None) -> dict:
    save = Save(db)
    c = W.ctx(db)
    root = _dwelling_root(save, pid) if pid else None
    if not root:
        raise NoLayer("no_dwelling")
    k = atlas.known(save)
    known = lambda q: view == "author" or k is None or q in k["places"]
    if not known(root):
        raise NoLayer("unknown_place")
    dw = _recipe(save, c, root)
    here = save.here()
    here_chain = atlas.chain(save, here)
    born = _born_ids(db, save)
    rp = save.places.get(root) or {}
    # the cards under the root, by generator room id when the plan is regenerated, else by the frame they carry
    kids = {}
    stack = [root]
    while stack:
        q = stack.pop()
        for x, pp in save.places.items():
            if (pp or {}).get("parent") == q:
                kids[x] = pp
                stack.append(x)
    people = {}
    for a in save.npcs():
        w = save.where(a)
        if w in kids or w == root:
            people.setdefault(w, []).append(a)
    me = here
    floors, rooms_out = [], []
    if dw is not None:
        by_pid = {}
        for r in dw.rooms.values():
            if r.get("structural"):
                continue
            card_id = r["id"] if dw.pins else (r["id"] if r["id"].startswith(root) else f"{root}_{r['id']}")
            by_pid[r["id"]] = card_id
        view_mode = VIEW_FOR.get(dw.view, "top")
        for f in dw.floors:
            rr = []
            for r in dw.rooms_on(f["id"]):
                cid = by_pid.get(r["id"])
                card = kids.get(cid) or {}
                if not r.get("structural") and cid and cid in kids and not known(cid):
                    pass
                rr.append({"id": r["id"], "pid": cid if cid in kids else None, "n": card.get("name") or ("" if r.get("structural") else dw._room_name(r)), "x": round(r["x"], 2), "y": round(r["y"], 2), "w": round(r["w"], 2),
                           "h": round(r["h"], 2), "k": r["kind"], "z": r.get("zone"), "cell": bool(r.get("cell")), "st": bool(r.get("structural")), "shaft": bool(r.get("shaft")),
                           "pc": bool(cid and cid in here_chain and cid == here) or (cid == here), "born": bool(cid and cid in born), "real": bool(cid in kids),
                           "known": bool(cid is None or cid not in kids or known(cid)),
                           "furn": [] if r.get("structural") or r.get("cell") else [list(f_) for f_ in FURN.get(r["kind"], [])],
                           "ppl": [{"id": a, "n": _pname(save, a)} for a in people.get(cid, [])] if (cid == me) else [], "kt": _kth(r["kind"])})
            floors.append({"id": f["id"], "pid": (f["id"] if dw.pins else f"{root}_{f['id']}") if len(dw.floors) > 1 else root, "n": f["th"], "level": f["level"], "access": f["access"], "rooms": rr,
                           "g": dw.gravity_at(f["id"]).get("g")})
        links = _links_out(dw)
        grav = dw.gravity_at()
        face = {"view": view_mode, "template": dw.tid, "gravity": grav, "ring": dw.T.get("view") == "ring_section"}
        by_floor_ring = None
    else:
        # frames only: the saved cards say where each room sits
        fl_by = {}
        for x, pp in kids.items():
            fr = pp.get("frame")
            if not fr:
                continue
            fl_by.setdefault(fr.get("floor") or "f", []).append((x, pp, fr))
        for fid, items in fl_by.items():
            rr = []
            for x, pp, fr in items:
                rr.append({"id": x, "pid": x, "n": pp.get("name") or x, "x": fr["x"], "y": fr["y"], "w": fr["w"], "h": fr["h"], "k": fr.get("kind"), "z": None, "cell": False, "st": False,
                           "shaft": False, "pc": x == here, "born": x in born, "real": True, "known": known(x), "furn": [list(f_) for f_ in FURN.get(fr.get("kind"), [])],
                           "ppl": [{"id": a, "n": _pname(save, a)} for a in people.get(x, [])] if x == me else [], "kt": _kth(fr.get("kind"))})
            floors.append({"id": fid, "pid": fid, "n": (save.places.get(f"{root}_{fid}") or save.places.get(fid) or {}).get("name") or fid, "level": 0, "access": None, "rooms": rr, "g": None})
        links = []
        face = {"view": "side" if len(floors) > 1 else "top", "template": None, "gravity": (rp.get("env") or {}).get("gravity"), "ring": False}
    if not floors:
        raise NoLayer("no_dwelling")
    # the floor the PC is on (or the one holding the root's entry)
    pcf = next((f["id"] for f in floors if any(r["pc"] for r in f["rooms"])), floors[0]["id"] if floors else None)
    return {"ok": True, "layer": "dwelling", "id": root, "name": rp.get("name") or root, "floors": floors, "links": links, "pc_floor": pcf, "recipe": dw is not None,
            "born": root in born, "author": view == "author", **face}


def M_find(c, cs):
    from . import materialize as M
    return M._find_body(c.system(cs["sys"]), cs["body"])[0]


# ── where is the PC ─────────────────────────────────────────────────────────────────────────────
def here(db, now_min=0, view="player") -> dict:
    """which layer the 📍 opens + the stack of layers above it. Never raises: an old save answers {"cosmos": false}."""
    if not W.enabled(db):
        return {"ok": True, "cosmos": False}
    save = Save(db)
    c = W.ctx(db)
    h = save.here()
    chain = atlas.chain(save, h) if h else []
    stack = [{"layer": "space", "id": "", "name": "อวกาศ"}]
    i = W.sys_of(save, h) if h else None
    if i is not None and 0 <= i < c.g.n:
        pins_by = c.pinned_by_sys()
        stack.append({"layer": "system", "id": pins_by[i]["place"] if i in pins_by else W.sys_pid(i), "name": c.name_of(i)})
    for q in reversed(chain):
        p = save.places.get(q) or {}
        if (p.get("cosmos") or {}).get("layer") == "body":
            try:
                from . import surface as S
                if S.surface_kind_for(_body_of(save, c, q)[1]) != "gas_giant_layer":
                    stack.append({"layer": "surface", "id": q, "name": p.get("name") or q})
            except NoLayer:
                pass
    if h and not any(x["layer"] == "surface" for x in stack):              # STARTPIN · a pinned town whose planet has no place card yet
        cs = next((x for x in ((save.places.get(q) or {}).get("cosmos") or {} for q in chain) if x.get("hand") and x.get("layer") == "site"), None)
        if cs:
            stack.append({"layer": "surface", "id": cs["pid"], "name": ((c.system(cs["sys"]) and M_find(c, cs)) or {}).get("name") or cs["pid"]})
    tr = _town_root(save, h) if h else None
    if tr:
        stack.append({"layer": "town", "id": tr, "name": (save.places.get(tr) or {}).get("name") or tr})
    dr = _dwelling_root(save, h) if h else None
    if dr:
        stack.append({"layer": "dwelling", "id": dr, "name": (save.places.get(dr) or {}).get("name") or dr})
    top = stack[-1]
    return {"ok": True, "cosmos": True, "layer": top["layer"], "id": top["id"], "stack": stack, "here": h, "here_name": save.place_name(h) if h else "",
            "sys": i, "author": view == "author"}


# ── PLANET P4 · the ground of an armband world (regional map + 3D globe data · local ground map) ─────────────────────────────────────────
def _planet_pid(save, c, ident):
    """a body address: the engine pid (cs7_p1 / moon / asteroid) or a place card of a body"""
    from . import planet as PL
    if not ident:
        raise NoLayer("no_planet")
    if PL.parse_pid(ident) is not None:
        return ident
    try:
        i, b = _body_of(save, c, ident)
    except NoLayer:
        raise NoLayer("no_planet")
    return W.body_pid(i, b["id"])


def planet(db, now_min=0, view="player", pid=None) -> dict:
    """layer "planet": planet.regional(...) of the body (see planet.regional for the keys). A disc world or a gas giant answers no_planet (the old surface layer stays)."""
    from . import planet as PL
    c = W.ctx(db)
    if not PL.enabled(c):
        raise NoLayer("no_planet")
    pid = _planet_pid(Save(db), c, pid)
    return {"ok": True, "layer": "planet", "id": pid, **PL.regional(db, pid, view)}


def ground(db, now_min=0, view="player", pid=None, lane=None) -> dict:
    """layer "ground": planet.local(...) of one hex; the hex comes in `lane` as "c,r" (the regional map's cell)"""
    from . import planet as PL
    c = W.ctx(db)
    if not PL.enabled(c):
        raise NoLayer("no_planet")
    pid = _planet_pid(Save(db), c, pid)
    return {"ok": True, "layer": "ground", "id": pid, **PL.local(db, pid, lane, view)}


def route(db, now_min=0, view="player", pid=None, lane=None) -> dict:
    """layer "route" (PLANET P6): planet.route(...) between two hexes. `lane` = "c1,r1;c2,r2;vehicle" ; "avail" (or empty) = only the vehicles that exist on the body.
    A planning answer: nothing is written, nothing moves. The fog of planet() applies (a body the player may not see -> unknown_place)."""
    from . import planet as PL
    c = W.ctx(db)
    if not PL.enabled(c):
        raise NoLayer("no_planet")
    pid = _planet_pid(Save(db), c, pid)
    ids = PL.avail(db, pid)
    if not lane or str(lane).strip() in ("avail", ""):
        PL.regional(db, pid, view)                                  # the same fog check as the map
        V = PL.vehicles()
        return {"ok": True, "layer": "route", "id": pid, "avail": ids, "vehicles": {k: {"th": V[k]["th"], "v": V[k]["v"], "fly": bool(V[k].get("fly")), "boat": bool(V[k].get("boat")), "day_h": V[k].get("day_h")} for k in ids}}
    parts = str(lane).split(";")
    if len(parts) != 3:
        raise NoLayer("no_lane")
    r = PL.route(db, pid, parts[0], parts[1], parts[2].strip(), view)
    return {"layer": "route", "id": pid, "avail": ids, **r}


# ── the one door ────────────────────────────────────────────────────────────────────────────────
def answer(db, now_min, layer, ident=None, view="player", zoom=1.0, cx=None, cy=None, lane=None) -> dict:
    if not W.enabled(db):
        return {"ok": True, "cosmos": False, "layer": layer}
    try:
        if layer in ("here", "", None):
            return here(db, now_min, view)
        if layer == "space":
            return space(db, now_min, view, zoom, cx, cy, focus=(W.ref_of_id(ident) or {}).get("sys") if ident else None)
        if layer == "space3d":
            return space3d(db, now_min, view)
        if layer == "system":
            return system(db, now_min, view, ident)
        if layer == "surface":
            return surface(db, now_min, view, ident)
        if layer == "planet":
            return planet(db, now_min, view, ident)
        if layer == "ground":
            return ground(db, now_min, view, ident, lane)
        if layer == "route":
            return route(db, now_min, view, ident, lane)
        if layer == "town":
            return town(db, now_min, view, ident, lane)
        if layer == "dwelling":
            return dwelling(db, now_min, view, ident)
    except NoLayer as e:
        return {"ok": False, "error_code": str(e), "layer": layer}
    return {"ok": False, "error_code": "bad_layer", "layer": layer}
