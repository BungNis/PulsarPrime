"""CITYFORM CF3 (12-19) - lots, land value, nine building types, slums, population that lands.  Used only by towns built with `cityform=True`.

Adapted (not imported) from the approved sample docs/misc/design/cityform_sample_2026-12-18/gen_city.py (obb, clip_half, make_lots, lot_building).

    plan(t)        one pass over ALL blocks, vectorised and cheap: zone, land value (percentile 0..1), dominant building type, mean floors.
                   Used by l1() ("bt", "fl", "lv") and as the input of every lot.  No lot is made here.
    lots_of(t, i)  the lots of ONE block, made on demand and cached (the soi() of a lane asks for its blocks, nothing else is built):
                   OBB split of the block polygon (Vanegas 2012: rows by depth, alleys between deep rows, frontage cuts) -> every kept lot has an
                   edge on a street (block boundary or an alley); slum blocks get jittered, randomly rotated shacks packed in a band along the edge.
    fit(t)         population fit: alpha = persons per m2 scale of the town (solved on a deterministic pps sample of blocks, real lots), and the
                   same sum measured on ANOTHER sample -> ratio, expected 1.00 +- 5%.  A 2M town is never built whole.

Every number is in data/cosmos/towns/cityform.json block "buildings".  Deterministic: seeds come from seedrng.rng(seed, "town", id, ...).
Town metres.  Nothing here touches a save."""
import math

import numpy as np

from . import cityform as CF
from .cityform import clip_half, obb, parea, pcent
from .seedrng import rng

LM_KINDS = ("inn_building", "temple_building", "castle_building", "hotel_building", "hospital_building", "prison_building",
            "warehouse_building", "bath_house_building", "granary_building", "customs_house_building")   # same list as Town.soi(): these blocks hold a landmark lot


def P() -> dict:
    return CF.params()["buildings"]


def egroup(t) -> str:
    return CF.params()["era_group"].get(t.era, "classical")


def _pip(poly, x, y) -> bool:
    ins = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            ins = not ins
        j = i
    return ins


def _pseg(px, py, S):
    """distance of one point to every segment of S (M, 4); a list for few segments (numpy overhead dominates there), an array otherwise"""
    if isinstance(S, np.ndarray) and len(S) > 40:
        ax, ay, bx, by = S[:, 0], S[:, 1], S[:, 2], S[:, 3]
        dx, dy = bx - ax, by - ay
        t = np.minimum(np.maximum(((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy + 1e-12), 0.0), 1.0)
        return np.hypot(px - ax - t * dx, py - ay - t * dy)
    out = []
    for ax, ay, bx, by in S.tolist() if hasattr(S, "tolist") else S:
        dx, dy = bx - ax, by - ay
        t = ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy + 1e-12)
        t = 0.0 if t < 0 else (1.0 if t > 1 else t)
        out.append(math.hypot(px - ax - t * dx, py - ay - t * dy))
    return out


def _segs_of(poly):
    return np.array([[poly[k - 1][0], poly[k - 1][1], poly[k][0], poly[k][1]] for k in range(len(poly))], float)


# ================================================================================================ the plan (all blocks, cheap)
def _zone_of(B):
    return {k: z for z, ks in B["zones"].items() for k in ks}


def _min_dist(P_, S, chunk=256):
    out = np.empty(len(P_))
    for a in range(0, len(P_), chunk):
        d = np.hypot(P_[a:a + chunk, None, 0] - S[None, :, 0], P_[a:a + chunk, None, 1] - S[None, :, 1])
        out[a:a + chunk] = d.min(1)
    return out


def _thin(pts_list, cap=5000):
    pts = [np.asarray(p, float) for p in pts_list if len(p)]
    if not pts:
        return np.zeros((0, 2))
    allp = np.concatenate(pts)
    return allp[::max(1, int(math.ceil(len(allp) / cap)))]


def plan(t) -> dict:
    c = t._cfb
    if "plan" in c:
        return c["plan"]
    B = P()
    V = B["value"]
    W = V["w"]
    N = t.N
    Pp = t.P
    zone_of = _zone_of(B)
    zone = np.array([zone_of.get(str(k), B["zone_default"]) for k in t.label], dtype=object)
    A = np.array([abs(parea(p)) for p in t.bpoly])
    # --- the terms of land value, each 0..1
    order = np.argsort(t.dM, kind="stable")
    cen = np.empty(N)
    cen[order] = 1.0 - np.arange(N) / max(N - 1, 1)
    S = _thin([s["pts"] for s in t.streets if s["lv"] <= 1])
    art = np.exp(-_min_dist(Pp, S) / (V["artery_m"] + 0.5 * np.sqrt(A))) if len(S) else np.zeros(N)
    st_pts = []
    for line in t.rail:
        ln = np.asarray(line, float)
        if len(ln):
            st_pts.append(ln[int(np.argmin(np.hypot(*(ln - t.M).T)))])
    station = np.exp(-_min_dist(Pp, np.array(st_pts)) / V["station_m"]) if st_pts else np.zeros(N)
    erank = np.empty(N)
    erank[np.argsort(t.elev, kind="stable")] = np.arange(N) / max(N - 1, 1)
    wv = np.exp(-t.dr / V["water_m"])
    if t.sea_s is not None:
        wv = np.maximum(wv, np.exp(-np.maximum(0.0, t.sea_s * t.R - t.down) / (2 * V["water_m"])))
    view = 0.6 * wv + 0.4 * erank
    flood = np.exp(-t.dr / V["flood_m"]) * (1.0 - erank)
    poll = np.zeros(N)
    ind = np.nonzero(np.isin(zone, V["industry_kinds"]))[0]
    if len(ind):
        if len(ind) > 400:
            ind = ind[np.linspace(0, len(ind) - 1, 400).astype(int)]
        for a in range(0, N, 256):
            dx = Pp[a:a + 256, None, 0] - Pp[None, ind, 0]
            dy = Pp[a:a + 256, None, 1] - Pp[None, ind, 1]
            d = np.hypot(dx, dy) + 1.0
            dirp = np.maximum(0.0, (dx * t.wind[0] + dy * t.wind[1]) / d)                    # 1 = straight downwind of the source
            poll[a:a + 256] = (np.exp(-d / V["pollution_m"]) * (V["pollution_back"] + (1 - V["pollution_back"]) * dirp)).sum(1)
        poll = np.minimum(1.0, poll)
    jr = rng(t.seed, "town", t.id, "cfv", slot=t.slot)
    jit = np.array([jr.random() for _ in range(N)]) * 2 - 1
    zb = np.array([V["zone_bias"].get(z, 0.0) for z in zone])
    raw = (W["centre"] * cen + W["artery"] * art + W["station"] * station + W["view"] * view + W["pollution"] * poll + W["flood"] * flood
           + zb + V["jitter"] * jit)
    lvp = np.empty(N)
    lvp[np.argsort(raw, kind="stable")] = np.arange(N) / max(N - 1, 1)                      # percentile: 1 = the best land of this town
    # --- slum places beside the districts: low land, at the edge / the water / under a bridge
    dbr = np.full(N, 1e9)
    if t.bridges:
        dbr = _min_dist(Pp, np.array([[b["x"], b["y"]] for b in t.bridges], float))
    edge = (t.dr < 120.0) | (~np.asarray(t.inside, bool))
    # --- the dominant type of every block
    eg = egroup(t)
    ch = B["choose"]
    cr = rng(t.seed, "town", t.id, "cfc", slot=t.slot)
    pop_b = t.block_pop.astype(float)
    need = pop_b / np.maximum(A, 1.0)
    us = B["usable"]
    names = sorted(B["types"])
    frg = t.C["lot_frontage_m"]
    bt, fl = [], np.zeros(N)
    for i in range(N):
        z = zone[i]
        v = float(lvp[i])
        cands = []
        for nm in names:
            sp = B["types"][nm]
            if eg not in sp["era"] or nm == "landmark":
                continue
            lo_v, hi_v = sp["v"]
            if not (lo_v <= v <= hi_v):
                continue
            wgt = 1.0
            if nm == "slum":
                if z == "slum":
                    wgt = ch["slum_zone_w"]
                elif z in ("resid", "rural") and v <= V["slum_edge_v"] and edge[i]:
                    wgt = ch["slum_edge_w"]
                elif dbr[i] <= V["bridge_slum_m"] and v <= V["bridge_slum_v"]:
                    wgt = ch["slum_bridge_w"]
                else:
                    continue
            elif z not in sp["zones"]:
                continue
            mid, half = (lo_v + hi_v) / 2, (hi_v - lo_v) / 2
            wgt *= max(0.15, 1.0 - abs(v - mid) / (half + ch["near_v"] * 0.5))
            f0, f1 = sp["floors"][eg]
            dlo, dhi = dens_range(sp, eg, frg, float(A[i]), B)
            dist = max(0.0, math.log(dlo * 0.7 / max(need[i], 1e-9)), math.log(max(need[i], 1e-9) / (dhi * 1.2)))       # how far the people to house are from what this type can hold
            wgt *= ch["fit_in"] if dist <= 0 else max(math.exp(-ch["fit_k"] * dist), ch["fit_out"])
            cands.append((nm, wgt, 0.0))
        if not cands:
            nm = "slum" if z == "slum" else ("warehouse" if z == "industry" else "townhouse")
            sp = B["types"][nm]
            cands = [(nm, 1.0, need[i] * sp["m2pp"] / (sp["cover"] * us))]
        tot = sum(w for _, w, _ in cands)
        x = cr.random() * tot
        pick = cands[-1]
        for cd in cands:
            x -= cd[1]
            if x <= 0:
                pick = cd
                break
        bt.append(pick[0])
        f0, f1 = B["types"][pick[0]]["floors"][eg]
        fl[i] = min(max(need[i] * B["types"][pick[0]]["m2pp"] / (B["types"][pick[0]]["cover"] * us), f0), f1)
    res = {"zone": zone, "A": A, "lvp": lvp, "bt": bt, "fl": fl, "need": need, "edge": edge, "dbr": dbr, "eg": eg, "poll": poll}
    c["plan"] = res
    return res


# ================================================================================================ lots of one block
def _a0(sp, fr):
    return 0.5 * (fr[0] + fr[1]) * sp["fm"] * sp["depth"] * 0.9


def _lot_scale(f0, sp, a0, need, kmax, A):
    """lot linear scale k >= 1: a thin population gets bigger lots (farmsteads, gardens), not emptier houses. The thinnest building of the type
    (f0 floors) on a lot k times bigger holds f0 x min(cover x lot, fp_max) / m2pp persons: its density falls with k until it is <= the need.
    A lot is never bigger than the face"""
    kmax = min(kmax, max(1.0, math.sqrt(A / a0)))
    k = 1.0
    while k < kmax:
        a = a0 * k * k
        if f0 * min(sp["cover"] * a, sp["fp_max"]) / sp["m2pp"] / a <= need:
            break
        k += 0.25
    return min(k, kmax)


def dens_range(sp, eg, fr, A, B):
    """persons per m2 of land the type can hold on a face of area A: (thinnest = f0 floors on the biggest lot allowed, fullest = f1 floors, normal lots)"""
    a0 = _a0(sp, fr)
    kmax = min(B["lot"]["need_scale_max"], max(1.0, math.sqrt(A / a0)))
    a_hi = a0 * kmax * kmax
    f0, f1 = sp["floors"][eg]
    return (f0 * min(sp["cover"] * a_hi, sp["fp_max"]) / sp["m2pp"] / a_hi, f1 * min(sp["cover"] * a0, sp["fp_max"]) / sp["m2pp"] / a0 * B["usable"])


def _split_rows(poly, fmin, fmax, dm, rr, Bl):
    """block polygon -> ([(lot polygon, ex, ey)], alleys [(x1, y1, x2, y2)])  (OBB recursive split: deep blocks into rows, alley between rows when
    the block is deeper than two rows, then frontage cuts)"""
    stack, rows, alleys = [poly], [], []
    guard = 0
    sm = Bl["depth_split_mult"]
    while stack and guard < Bl["max_guard"]:
        guard += 1
        Q = stack.pop()
        if len(Q) < 3 or abs(parea(Q)) < Bl["min_area_m2"]:
            continue
        cx, cy, ex, ey, w, d = obb(Q)
        if d > dm * sm and d > 12:
            nx, ny = -ey, ex
            c0 = nx * cx + ny * cy + (rr.random() * 2 - 1) * Bl["cut_jitter"] * d
            gap = Bl["alley_m"] if d > 2 * dm * Bl["row_alley_mult"] / 2 else 0.0
            a = clip_half(Q, nx, ny, c0 - gap / 2)
            b = clip_half(Q, -nx, -ny, -(c0 + gap / 2))
            if gap > 0:
                pts = []
                for k in range(len(Q)):
                    p, q = Q[k - 1], Q[k]
                    dp, dq = nx * p[0] + ny * p[1] - c0, nx * q[0] + ny * q[1] - c0
                    if dp * dq < 0:
                        tt = dp / (dp - dq)
                        pts.append((p[0] + tt * (q[0] - p[0]), p[1] + tt * (q[1] - p[1])))
                if len(pts) >= 2:
                    pts.sort(key=lambda z: z[0] * ex + z[1] * ey)
                    alleys.append((pts[0][0], pts[0][1], pts[-1][0], pts[-1][1]))
            if len(a) >= 3:
                stack.append(a)
            if len(b) >= 3:
                stack.append(b)
        else:
            rows.append((Q, ex, ey))
    lots = []
    for Q, ex, ey in rows:
        us = [p[0] * ex + p[1] * ey for p in Q]
        u0, u1 = min(us), max(us)
        w = u1 - u0
        if w < fmin * Bl["min_front_frac"] and len(rows) > 1:
            continue
        f = fmin + (fmax - fmin) * rr.random()
        n = max(1, int(round(w / f)))
        if n == 1:
            lots.append((Q, ex, ey))
            continue
        ws = [1 + (rr.random() - 0.5) * 2 * Bl["front_jitter"] for _ in range(n)]
        sw = sum(ws)
        edges = [u0]
        for x in ws:
            edges.append(edges[-1] + x / sw * w)
        for k in range(n):
            a = clip_half(Q, ex, ey, edges[k + 1])
            if len(a) < 3:
                continue
            a = clip_half(a, -ex, -ey, -edges[k])
            if len(a) >= 3 and abs(parea(a)) >= Bl["min_area_m2"]:
                lots.append((a, ex, ey))
    return lots, alleys


def _touch(lot, segs, tol):
    """the longest edge of the lot lying on a street segment -> (length, outward normal, segment index) or None.
    Only the street segments near the lot are looked at (bounding boxes), so a lot of a huge face costs the same as one of a small face."""
    best = None
    n = len(lot)
    cx = sum(p[0] for p in lot) / n
    cy = sum(p[1] for p in lot) / n
    xs, ys = [p[0] for p in lot], [p[1] for p in lot]
    pad = max(tol) + 0.1
    if len(segs) > 12:
        sel = np.nonzero((np.maximum(segs[:, 0], segs[:, 2]) >= min(xs) - pad) & (np.minimum(segs[:, 0], segs[:, 2]) <= max(xs) + pad)
                         & (np.maximum(segs[:, 1], segs[:, 3]) >= min(ys) - pad) & (np.minimum(segs[:, 1], segs[:, 3]) <= max(ys) + pad))[0]
        if not len(sel):
            return None
        sub, subt = segs[sel].tolist(), [tol[j] for j in sel]
    else:
        sel, sub, subt = range(len(segs)), segs.tolist(), tol
    for k in range(n):
        p, q = lot[k - 1], lot[k]
        L = math.hypot(q[0] - p[0], q[1] - p[1])
        if L < 1.2 or (best is not None and L <= best[0]):
            continue
        dp, dq = _pseg(p[0], p[1], sub), _pseg(q[0], q[1], sub)
        for m in range(len(sub)):
            if dp[m] <= subt[m] and dq[m] <= subt[m]:
                mx, my = (p[0] + q[0]) / 2 - cx, (p[1] + q[1]) / 2 - cy
                m_ = math.hypot(mx, my) + 1e-9
                best = (L, (mx / m_, my / m_), int(sel[m]))
                break
    return best


def _rect(cx, cy, ax, ay, w, d):
    """rectangle: w along (ax, ay), d across"""
    bx, by = -ay, ax
    return [(cx + sx * ax * w / 2 + sy * bx * d / 2, cy + sx * ay * w / 2 + sy * by * d / 2) for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def _shacks(poly, rr, S, need_persons, m2pp):
    """slum: small shacks, random orientation, jittered, packed irregularly in a band along the block edge (not in rows).
    Dart throwing with a spatial hash: no two overlap, each is at most `reach_m` from the street."""
    segs = _segs_of(poly)
    lens = np.hypot(segs[:, 2] - segs[:, 0], segs[:, 3] - segs[:, 1])
    cum = np.cumsum(lens)
    tot = float(cum[-1]) if len(cum) else 0.0
    out = []
    if tot <= 0:
        return out
    mean_a = 0.5 * (S["w"][0] + S["w"][1]) * 0.5 * (S["d"][0] + S["d"][1])
    n_need = max(4.0, need_persons * m2pp / max(mean_a, 1.0))
    ks = min(math.sqrt(max(n_need / S["max_n"], 1.0)), S["size_max_mult"])      # more people than shacks fit: bigger tenement sheds
    n_t = int(min(S["max_n"], n_need))
    mean_a *= ks * ks
    reach = min(max(S["reach_m"], n_t * mean_a / 0.3 / max(tot, 1.0)), S["reach_max_m"])      # the band grows with the crowd, from the street inward
    # candidates are drawn in one batch (python draws, numpy tests): inside the face, clear of the edge, then packed greedily without overlap
    m = n_t * S["tries_per"]
    R6 = np.array([[rr.random() for _ in range(6)] for _ in range(m)])
    e = np.minimum(np.searchsorted(cum, R6[:, 0] * tot), len(segs) - 1)
    ax, ay, bx, by = segs[e, 0], segs[e, 1], segs[e, 2], segs[e, 3]
    L = np.maximum(lens[e], 1e-6)
    sg = 1.0 if parea(poly) >= 0 else -1.0                      # inward side of the edge
    off = S["edge_in"][0] + R6[:, 2] * (reach - S["edge_in"][0])
    px = ax + (bx - ax) * R6[:, 1] - sg * (by - ay) / L * off
    py = ay + (by - ay) * R6[:, 1] + sg * (bx - ax) / L * off
    ws = (S["w"][0] + R6[:, 3] * (S["w"][1] - S["w"][0])) * ks
    ds = (S["d"][0] + R6[:, 4] * (S["d"][1] - S["d"][0])) * ks
    th = R6[:, 5] * math.pi
    # inside (crossing number) and distance to the nearest edge, (m, E)
    X0, Y0, X1, Y1 = segs[:, 0][None, :], segs[:, 1][None, :], segs[:, 2][None, :], segs[:, 3][None, :]
    PX, PY = px[:, None], py[:, None]
    cross = ((Y0 > PY) != (Y1 > PY)) & (PX < (X1 - X0) * (PY - Y0) / (Y1 - Y0 + 1e-12) + X0)
    inside = (cross.sum(1) % 2) == 1
    dx, dy = X1 - X0, Y1 - Y0
    tt = np.minimum(np.maximum(((PX - X0) * dx + (PY - Y0) * dy) / (dx * dx + dy * dy + 1e-12), 0.0), 1.0)
    de = np.hypot(PX - X0 - tt * dx, PY - Y0 - tt * dy).min(1)
    good = inside & (de >= np.minimum(ws, ds) * 0.45)
    cell = 8.0
    grid = {}
    for k in np.nonzero(good)[0]:
        if len(out) >= n_t:
            break
        cx, cy, w, d = float(px[k]), float(py[k]), float(ws[k]), float(ds[k])
        rad = 0.5 * math.hypot(w, d) * 0.92
        gx, gy = int(cx // cell), int(cy // cell)
        clash = False
        for ix in (gx - 1, gx, gx + 1):
            for iy in (gy - 1, gy, gy + 1):
                for (qx, qy, qr) in grid.get((ix, iy), ()):
                    if math.hypot(cx - qx, cy - qy) < rad + qr + S["gap_m"]:
                        clash = True
                        break
                if clash:
                    break
            if clash:
                break
        if clash:
            continue
        grid.setdefault((gx, gy), []).append((cx, cy, rad))
        out.append((cx, cy, w, d, float(th[k]), float(de[k])))
    return out


def lots_of(t, i) -> list:
    """the lots of block i (cached). Each: poly, fp (footprint polygon), bt, floors, roof, v (land value of the lot), raw (persons before alpha), area,
    cx, cy, w (frontage), d (depth), side, u, touch ("street" | "alley" | "path"), lm (landmark lot)"""
    L = t._cfb.setdefault("lots", {})
    if i in L:
        return L[i]
    B = P()
    Bl = B["lot"]
    pl = plan(t)
    eg = pl["eg"]
    rr = rng(t.seed, "town", t.id, "cflot", i, slot=t.slot)
    poly = [(float(x), float(y)) for x, y in t.bpoly[i]]
    dom = pl["bt"][i]
    spec = B["types"][dom]
    fr = t.C["lot_frontage_m"]
    zone, v0, need = pl["zone"][i], float(pl["lvp"][i]), float(pl["need"][i])
    us = B["usable"]
    bounds = _segs_of(poly)
    tol0 = Bl["touch_tol_m"]
    geo = []                                                   # (poly, ex, ey, touch, normal)
    if dom == "slum":
        for (cx, cy, w, d, th, de) in _shacks(poly, rr, B["slum"], need * float(pl["A"][i]), spec["m2pp"]):
            ax, ay = math.cos(th), math.sin(th)
            geo.append((_rect(cx, cy, ax, ay, w, d), ax, ay, "path", None, de))
    else:
        fmin, fmax = fr[0] * spec["fm"], fr[1] * spec["fm"]
        dm = spec["depth"]
        a0 = 0.5 * (fmin + fmax) * dm * 0.9
        k = _lot_scale(spec["floors"][eg][0], spec, a0, need, Bl["need_scale_max"], float(pl["A"][i]))
        fmin, fmax, dm, a0 = fmin * k, fmax * k, dm * k, a0 * k * k
        est = float(pl["A"][i]) / a0
        if est > Bl["max_lots"]:                               # a very big face (outer ring of a metropolis): bigger lots, never a million
            k = math.sqrt(est / Bl["max_lots"])
            fmin, fmax, dm = fmin * k, fmax * k, dm * k
        raw, alleys = _split_rows(poly, fmin, fmax, dm, rr, Bl)
        if alleys:
            al = np.array([[a[0], a[1], a[2], a[3]] for a in alleys], float)
            segs = np.concatenate([bounds, al])
            tol = [tol0] * len(bounds) + [tol0 + Bl["alley_m"] / 2] * len(al)
        else:
            segs, tol = bounds, [tol0] * len(bounds)
        for (q, ex, ey) in raw:
            tc = _touch(q, segs, tol)
            if tc is None:
                continue                                       # no street: not a lot (becomes a backyard)
            geo.append((q, ex, ey, "street" if tc[2] < len(bounds) else "alley", tc[1], None))
        if not geo and len(poly) >= 3:                         # a sliver: the whole face is one lot
            geo.append((poly, 1.0, 0.0, "street", (0.0, 1.0), None))
    # --- landmark lots: the largest ones
    nlm = t._cfb.setdefault("lm", {})
    if not nlm:
        for lm in t.landmarks:
            if lm["block"] and lm["kind"] in LM_KINDS:
                nlm[lm["block"]] = nlm.get(lm["block"], 0) + 1
    k_lm = nlm.get(t._bid(i), 0)
    areas = [abs(parea(g[0])) for g in geo]
    lm_idx = set(sorted(range(len(geo)), key=lambda j: -areas[j])[:k_lm])
    bcx, bcy, ang = float(t.bx[i]), float(t.by[i]), float(t.bang[i])
    ca, sa = math.cos(ang), math.sin(ang)
    out = []
    for j, (q, ex, ey, tk, nrm, de) in enumerate(geo):
        area = areas[j]
        cx, cy = pcent(q)
        # land value of this lot: the block's, plus the front, plus a little noise (shacks: the block's value)
        vj = v0 if dom == "slum" else min(1.0, max(0.0, v0 + (rr.random() * 2 - 1) * B["value"]["lot_jitter"] + (B["value"]["front_bonus"] if tk == "street" else -B["value"]["front_bonus"])))
        bt = "landmark" if (j in lm_idx and len(geo) >= 3) else _lot_type(B, dom, zone, vj, area, eg, rr, need, fr, float(pl["A"][i]))
        sp = B["types"][bt]
        if bt != "landmark":
            vj = min(max(vj, sp["v"][0]), sp["v"][1])             # the lot's value sits inside the band of the type it got
        f0, f1 = sp["floors"][eg]
        fn = need * sp["m2pp"] / (sp["cover"] * us)
        fls = f0 + int(rr.random() * (f1 - f0 + 1)) if bt == "landmark" else int(min(max(int(fn + rr.random()), f0), f1))
        fl_c = float(fls) if bt == "landmark" else min(max(fn, f0), f1)
        if dom == "slum":
            fp = q
            fpa = area
        else:
            fp, fpa = _footprint(q, nrm, sp, area, rr)
        u = (cx - bcx) * ca + (cy - bcy) * sa
        vv = -(cx - bcx) * sa + (cy - bcy) * ca
        us_ = [p[0] * ex + p[1] * ey for p in q]
        vs_ = [-p[0] * ey + p[1] * ex for p in q]
        out.append({"poly": q, "fp": fp, "bt": bt, "floors": fls, "roof": sp["roof"][eg], "v": vj, "raw": fls * fpa / sp["m2pp"], "w_pp": fpa / sp["m2pp"], "fl_c": fl_c, "f0": f0, "f1": f1, "area": area, "cx": cx, "cy": cy,
                    "w": max(us_) - min(us_), "d": max(vs_) - min(vs_), "side": "N" if vv >= 0 else "S", "u": u, "touch": tk, "lm": j in lm_idx, "fixed": bt == "landmark", "de": de})
    _fit_floors(out, float(t.block_pop[i]))
    out.sort(key=lambda l: (l["side"], l["u"]))
    L[i] = out
    return out


def _fit_floors(lots, pop):
    """floors of the lots of one block so that what they can hold (floors x footprint / m2 per person) is the block's population, as far as the
    floor limits of each type allow: continuous scale on the lots that are not at a limit, then error-diffusion rounding to whole floors"""
    free = [l for l in lots if not l["fixed"]]
    if pop <= 0 or not free:
        return
    f = [l["fl_c"] for l in free]
    fixed = sum(l["raw"] for l in lots if l["fixed"])
    for _ in range(6):
        tot = sum(fj * l["w_pp"] for fj, l in zip(f, free))
        if tot <= 0:
            break
        c = max(pop - fixed, 0.0) / tot
        if abs(c - 1.0) < 1e-3:
            break
        up = c > 1.0
        mov = [j for j, l in enumerate(free) if (f[j] < l["f1"] - 1e-9 if up else f[j] > l["f0"] + 1e-9)]
        if not mov:
            break
        stay = sum(f[j] * free[j]["w_pp"] for j in range(len(free)) if j not in set(mov))
        mv = sum(f[j] * free[j]["w_pp"] for j in mov)
        c = (max(pop - fixed, 0.0) - stay) / mv if mv > 0 else 1.0
        for j in mov:
            f[j] = min(max(f[j] * max(c, 0.0), free[j]["f0"]), free[j]["f1"])
    carry = 0.0
    for fj, l in sorted(zip(f, free), key=lambda z: z[1]["u"]):
        w = max(l["w_pp"], 1e-9)
        want = fj * w + carry
        fl = int(min(max(round(want / w), l["f0"]), l["f1"]))
        carry = want - fl * w
        carry = min(max(carry, -3 * w), 3 * w)
        l["floors"], l["raw"] = fl, fl * w


def _lot_type(B, dom, zone, v, area, eg, rr, need, fr, A):
    """the type of one lot: the block's dominant one, or a neighbour on the ladder when this lot's land value says so"""
    if dom in ("slum", "warehouse", "mansion"):
        return dom
    ladder = [x for x in B["ladder"] if x != "slum"]
    if dom not in ladder:
        return dom
    k = ladder.index(dom)

    def ok(nm):
        sp = B["types"][nm]
        if not (eg in sp["era"] and zone in sp["zones"] and sp["v"][0] <= v <= sp["v"][1] and area >= sp["min_area"]):
            return False
        if nm != dom and area > 4.0 * _a0(sp, fr):                # a neighbour type only on a lot of its own size (not on a superlot of a thin block)
            return False
        f0, f1 = sp["floors"][eg]                                # ... and only if, on THIS lot, it can hold the block's people
        fp = min(sp["cover"] * area, sp["fp_max"])
        return f0 * fp / sp["m2pp"] / area * 0.7 <= need <= f1 * fp / sp["m2pp"] / area * 1.2

    cand = [(nm, 3.0 if nm == dom else 1.0) for nm in (ladder[k - 1] if k > 0 else None, dom, ladder[k + 1] if k + 1 < len(ladder) else None) if nm and ok(nm)]
    if not cand:                                                # walk the ladder to the nearest type that fits this land value and this lot
        for d in range(1, len(ladder)):
            for kk in (k - d, k + d):
                if 0 <= kk < len(ladder) and ok(ladder[kk]):
                    return ladder[kk]
        return dom
    x = rr.random() * sum(w for _, w in cand)
    for nm, w in cand:
        x -= w
        if x <= 0:
            return nm
    return cand[-1][0]


def _footprint(q, nrm, sp, area, rr):
    """building rectangle inside the lot: front setback on the street side, side/rear setbacks, share of the lot (cover), depth caps"""
    nx, ny = nrm if nrm else (0.0, 1.0)
    gx, gy = -ny, nx
    us = [p[0] * nx + p[1] * ny for p in q]
    vs = [p[0] * gx + p[1] * gy for p in q]
    u0, u1, v0, v1 = min(us), max(us), min(vs), max(vs)
    D, F = u1 - u0, v1 - v0
    fr_, sd_, rear = sp["setback"]
    bw = max(F - 2 * sd_, 2.2)
    bd = max(min(D - fr_ - rear, sp["depth"]), 2.2)
    if bw * bd > sp["fp_max"]:                                  # a big lot is not a big house: garden / yard / farmstead
        k = math.sqrt(sp["fp_max"] / (bw * bd))
        bw, bd = max(bw * k, 2.2), max(bd * k, 2.2)
    if sp["cover"] * area < bw * bd:
        if sd_ == 0:                                            # a row: keep the frontage, shorten the depth
            bd = max(sp["cover"] * area / bw, 2.2)
        else:
            k = math.sqrt(sp["cover"] * area / (bw * bd))
            bw, bd = max(bw * k, 2.2), max(bd * k, 2.2)
    uc = u1 - fr_ - bd / 2
    vc = (v0 + v1) / 2 + (rr.random() - 0.5) * max(F - bw, 0) * (0.4 if sd_ > 0 else 0.0)
    cx, cy = uc * nx + vc * gx, uc * ny + vc * gy
    return _rect(cx, cy, gx, gy, bw, bd), bw * bd


# ================================================================================================ population fit
def est_raw(t) -> np.ndarray:
    """cheap estimate of the persons (alpha 1) the lots of every block can hold: lot count from the area and the type's lot size, footprint per lot
    (cover, fp_max), the block's population clamped between the thinnest and the fullest the type allows. No lot is made. It is the control
    variate of the sampled fit: real lots of a few blocks say how far reality is from this number, and that factor is applied to all blocks."""
    c = t._cfb
    if "est" in c:
        return c["est"]
    B = P()
    pl = plan(t)
    Bl, S = B["lot"], B["slum"]
    fr = t.C["lot_frontage_m"]
    eg = pl["eg"]
    est = np.zeros(t.N)
    for i in range(t.N):
        pop = float(t.block_pop[i])
        if pop <= 0:
            continue
        sp = B["types"][pl["bt"][i]]
        A, need = float(pl["A"][i]), float(pl["need"][i])
        f0, f1 = sp["floors"][eg]
        if pl["bt"][i] == "slum":
            ma = 0.25 * (S["w"][0] + S["w"][1]) * (S["d"][0] + S["d"][1])
            n_need = max(4.0, need * A * sp["m2pp"] / ma)
            ks = min(math.sqrt(max(n_need / S["max_n"], 1.0)), S["size_max_mult"])
            n, fp = min(S["max_n"], n_need), ma * ks * ks
            lo, hi = n * fp * f0 / sp["m2pp"], n * fp * f1 / sp["m2pp"]
        else:
            fmin, fmax, dm = fr[0] * sp["fm"], fr[1] * sp["fm"], sp["depth"]
            a0 = 0.5 * (fmin + fmax) * dm * 0.9
            a0 *= _lot_scale(f0, sp, a0, need, Bl["need_scale_max"], A) ** 2
            n = max(1.0, A * B["usable"] / a0)
            if n > Bl["max_lots"]:
                a0 *= n / Bl["max_lots"]
                n = Bl["max_lots"]
            fp = min(sp["cover"] * a0, sp["fp_max"], sp["cover"] * A)
            lo, hi = n * fp * f0 / sp["m2pp"], n * fp * f1 / sp["m2pp"]
        est[i] = min(max(pop, lo), hi)
    c["est"] = est
    return est


def _pps(t, n, phase):
    """a deterministic systematic sample of blocks with probability proportional to population -> list of block indices (repeats allowed).
    Blocks are ordered by (building type, land value) first, so the systematic draw is also stratified by type"""
    pl = plan(t)
    pop = t.block_pop.astype(float)
    order = sorted(range(t.N), key=lambda i: (pl["bt"][i], float(pl["lvp"][i]), i))
    cum = np.cumsum(pop[order])
    tot = float(cum[-1]) if len(cum) else 0.0
    if tot <= 0:
        return []
    x = (phase + np.arange(n)) / n * tot
    return [order[int(j)] for j in np.minimum(np.searchsorted(cum, x, side="right"), t.N - 1)]


def _rho(t, idx) -> float:
    """real / estimated capacity on a pps sample (ratio of the two Horvitz-Thompson sums: each draw weighs 1 / population of its block)"""
    est = est_raw(t)
    num = den = 0.0
    for i in idx:
        if t.block_pop[i] <= 0 or est[i] <= 0:
            continue
        w = 1.0 / float(t.block_pop[i])
        num += w * sum(l["raw"] for l in lots_of(t, i))
        den += w * est[i]
    return num / den if den > 0 else 1.0


def alpha(t) -> float:
    """persons per m2 scale of the town: 1 / (capacity of all lots at alpha 1 / population), capacity = rho x sum of the block estimates"""
    c = t._cfb
    if "alpha" not in c:
        F = P()["fit"]
        cap = _rho(t, _pps(t, F["cal_n"], 0.0)) * float(est_raw(t).sum())
        lo, hi = F["alpha_range"]
        pop = float(t.block_pop.sum())
        c["alpha"] = min(max(pop / cap, lo), hi) if cap > 0 else 1.0
        c["cap1"] = cap
    return c["alpha"]


def fit(t) -> dict:
    """capacity (sum of floors x footprint x persons per m2 x alpha) / population, the real lots of ANOTHER sample than alpha was solved on"""
    c = t._cfb
    if "fit" not in c:
        F = P()["fit"]
        a = alpha(t)
        idx = _pps(t, F["check_n"], F["phase"])
        ratio = a * _rho(t, idx) * float(est_raw(t).sum()) / max(float(t.block_pop.sum()), 1.0)
        lots = [l for i in idx for l in lots_of(t, i)]
        street = sum(1 for l in lots if l["touch"] in ("street", "alley") or (l["touch"] == "path" and l["de"] <= P()["slum"]["reach_max_m"]))
        c["fit"] = {"ratio": ratio, "alpha": a, "n_blocks": len(set(idx)), "n_lots": len(lots), "touch_frac": street / max(len(lots), 1)}
    return c["fit"]


def full_capacity(t) -> float:
    """capacity of every block with lots actually made (tests on small towns only): alpha x sum of raw persons"""
    return alpha(t) * sum(l["raw"] for i in range(t.N) if t.block_pop[i] > 0 for l in lots_of(t, i)) / max(float(t.block_pop[t.block_pop > 0].sum()), 1.0)
