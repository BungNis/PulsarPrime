"""CITYFORM CF2 (12-19) · the street network of a town that GREW: old organic core -> planned extension bent along water / old core ->
suburb ribbons with cul-de-sacs; planned ring+radial or dense grid in space / dome eras.  Ported (adapted, not imported) from the approved
sample docs/misc/design/cityform_sample_2026-12-18/gen_city.py:

    phases (by era / size)  ->  tensor field (shore, radial, noise, contour, base axis, ribbon)  ->  streamlines per road level with
    occupancy rasters  ->  planar graph (snap dead ends, split at crossings)  ->  prune dangles  ->  faces  ->  blocks (inset by road width)
    ->  alleys (level 4) across long blocks

A pure deterministic function: same inputs -> same streets forever (numpy PCG64 from seedrng, only uniform draws; no `random`, no `hash()`).
Town metres, centred at (0, 0).  Used only when `settle.make(..., cityform=True)` (new worlds); every knob is in data/cosmos/towns/cityform.json.

    streets(seed, ident, R, era, pattern, water, hill, gates, phases_n, params, ...) -> {"roads": [{lv, kind, pts}], "faces": [polygon],
            "blocks": [{...}], "rail": [pts], "bridges": [...], "stats": {...}}

Road levels: 0 highway (continues the existing outward roads) - 1 arterial (+ ring road) - 2 collector - 3 local - 4 alley / footpath.
Large towns: levels 0-2 over the whole town, levels 3-4 only inside a detail disc whose size is set by the face budget (`block.max_blocks`).
"""
import heapq
import json
import math
import time
from collections import defaultdict
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import adjust as ADJ
from .seedrng import nprng

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
KD = dict(st=0, bridge=1, hwy=2, ring=3, rail=4, bank=5)
KD_INV = {v: k for k, v in KD.items()}


@lru_cache(maxsize=1)
def _base() -> dict:
    return json.loads((DATA / "towns" / "cityform.json").read_text(encoding="utf-8"))


def params() -> dict:
    return ADJ.table("cityform", _base)


def phases_for(era, pop, cfg=None) -> int:
    """how many growth phases a town of this era / size has (1..4)"""
    cfg = cfg or params()
    g = cfg["era_group"].get(era, "classical")
    n = int(cfg["phases_by_group"].get(g, 2))
    if pop < cfg["phases_tiny"]["pop"]:
        n = int(cfg["phases_tiny"]["n"])
    elif pop >= cfg["phases_big"]["pop"] and g != "classical":
        n = min(n + int(cfg["phases_big"]["add"]), int(cfg["phases_big"]["max"]))
    return max(1, min(4, n))


# ------------------------------------------------------------------------------------------------------------ small geometry
def _pdist(P, line):
    """distance of every point of P (n,2) to the polyline `line` (m,2): all segments at once, in chunks"""
    P = np.asarray(P, float)
    line = np.asarray(line, float)
    a, b = line[:-1], line[1:]
    ab = b - a
    L2 = np.maximum((ab * ab).sum(1), 1e-9)
    out = np.empty(len(P))
    step = max(int(2_000_000 // max(len(a), 1)), 1)
    for i in range(0, len(P), step):
        q = P[i:i + step]
        t = np.clip(((q[:, None, 0] - a[None, :, 0]) * ab[None, :, 0] + (q[:, None, 1] - a[None, :, 1]) * ab[None, :, 1]) / L2[None, :], 0, 1)
        dx = q[:, None, 0] - (a[None, :, 0] + t * ab[None, :, 0])
        dy = q[:, None, 1] - (a[None, :, 1] + t * ab[None, :, 1])
        out[i:i + step] = np.sqrt((dx * dx + dy * dy).min(1))
    return out


def parea(P):
    s = 0.0
    for i in range(len(P)):
        x0, y0 = P[i - 1]
        x1, y1 = P[i]
        s += x0 * y1 - x1 * y0
    return s / 2


def pcent(P):
    A = parea(P)
    if abs(A) < 1e-6:
        return (sum(p[0] for p in P) / len(P), sum(p[1] for p in P) / len(P))
    cx = cy = 0.0
    for i in range(len(P)):
        x0, y0 = P[i - 1]
        x1, y1 = P[i]
        k = x0 * y1 - x1 * y0
        cx += (x0 + x1) * k
        cy += (y0 + y1) * k
    return (cx / (6 * A), cy / (6 * A))


def clip_half(P, a, b, c):
    """keep a*x+b*y <= c (Sutherland-Hodgman)"""
    out = []
    for i in range(len(P)):
        p, q = P[i - 1], P[i]
        dp, dq = a * p[0] + b * p[1] - c, a * q[0] + b * q[1] - c
        if dq <= 0:
            if dp > 0:
                t = dp / (dp - dq)
                out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
            out.append(q)
        elif dp <= 0:
            t = dp / (dp - dq)
            out.append((p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1])))
    return out


def obb(P):
    """min-area rectangle from the polygon's edge directions -> (cx, cy, ex, ey, w, d), w >= d along e"""
    best = None
    for i in range(len(P)):
        ex, ey = P[i][0] - P[i - 1][0], P[i][1] - P[i - 1][1]
        L = math.hypot(ex, ey)
        if L < 1e-6:
            continue
        ex /= L
        ey /= L
        u = [p[0] * ex + p[1] * ey for p in P]
        v = [-p[0] * ey + p[1] * ex for p in P]
        u0, u1, v0, v1 = min(u), max(u), min(v), max(v)
        A = (u1 - u0) * (v1 - v0)
        if best is None or A < best[0]:
            best = (A, ex, ey, u0, u1, v0, v1)
    if best is None:
        c = pcent(P)
        return (c[0], c[1], 1.0, 0.0, 0.1, 0.1)
    _, ex, ey, u0, u1, v0, v1 = best
    cu, cv = (u0 + u1) / 2, (v0 + v1) / 2
    cx, cy = cu * ex - cv * ey, cu * ey + cv * ex
    w, d = u1 - u0, v1 - v0
    if d > w:
        ex, ey, w, d = -ey, ex, d, w
    return (cx, cy, ex, ey, w, d)


def inset(P, ds):
    """offset the polygon inward with a distance per edge (edge i = P[i-1] -> P[i]); None when it collapses"""
    n = len(P)
    A = parea(P)
    if abs(A) < 4:
        return None
    sgn = 1.0 if A > 0 else -1.0
    lines = []
    for i in range(n):
        x0, y0 = P[i - 1]
        x1, y1 = P[i]
        ex, ey = x1 - x0, y1 - y0
        L = math.hypot(ex, ey)
        if L < 1e-6:
            lines.append(None)
            continue
        nx_, ny_ = -ey / L * sgn, ex / L * sgn
        lines.append((x0 + nx_ * ds[i], y0 + ny_ * ds[i], ex / L, ey / L))
    out = []
    for i in range(n):
        l0 = lines[i - 1] if lines[i - 1] else lines[i]
        l1 = lines[i] if lines[i] else lines[i - 1]
        if l0 is None or l1 is None:
            continue
        cr = l0[2] * l1[3] - l0[3] * l1[2]
        if abs(cr) < 1e-3:
            out.append((l1[0], l1[1]))
            continue
        t = ((l1[0] - l0[0]) * l1[3] - (l1[1] - l0[1]) * l1[2]) / cr
        x, y = l0[0] + l0[2] * t, l0[1] + l0[3] * t
        ox, oy = P[i]
        dm = max(ds[i - 1], ds[i], 1.0) * 3.2
        if math.hypot(x - ox, y - oy) > dm:
            s = dm / math.hypot(x - ox, y - oy)
            x, y = ox + (x - ox) * s, oy + (y - oy) * s
        out.append((x, y))
    if len(out) < 3:
        return None
    A2 = parea(out)
    if A2 * A <= 0 or abs(A2) > abs(A) * 1.001 or abs(A2) < 6:
        return None
    return out


def dp_simplify(pts, tol):
    n = len(pts)
    if n < 3:
        return list(range(n))
    keep = [0, n - 1]
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = pts[a]
        bx, by = pts[b]
        dx, dy = bx - ax, by - ay
        L = math.hypot(dx, dy) + 1e-9
        md, mi = 0, -1
        for i in range(a + 1, b):
            d = abs((pts[i][0] - ax) * dy - (pts[i][1] - ay) * dx) / L
            if d > md:
                md, mi = d, i
        if md > tol:
            keep.append(mi)
            stack += [(a, mi), (mi, b)]
    return sorted(keep)


def polyline_len(p):
    return sum(math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) for i in range(len(p) - 1))


def resample(pts, step):
    out = [tuple(pts[0])]
    for i in range(1, len(pts)):
        a, b = out[-1], pts[i]
        L = math.hypot(b[0] - a[0], b[1] - a[1])
        if L < 1e-6:
            continue
        n = int(L / step)
        for k in range(1, n + 1):
            t = k * step / L
            out.append((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t))
        if n * step < L - 1e-6:
            out.append((float(b[0]), float(b[1])))
    return out


def wobble_route(a, b, rn, amp=0.08, waves=3):
    """a gently wandering polyline a -> b (organic road); rn = list of uniform draws"""
    L = math.hypot(b[0] - a[0], b[1] - a[1])
    n = max(int(L / 25), 4)
    ux, uy = (b[0] - a[0]) / (L + 1e-9), (b[1] - a[1]) / (L + 1e-9)
    nx_, ny_ = -uy, ux
    ph = [rn[i] * 6.28 for i in range(waves)]
    fq = [(0.8 + 0.8 * rn[waves + i]) * (i + 1) for i in range(waves)]
    out = []
    for i in range(n + 1):
        t = i / n
        o = sum(math.sin(t * math.pi * 2 * fq[k] + ph[k]) / (k + 1) for k in range(waves)) * amp * L * math.sin(math.pi * t) ** 0.7 / 1.6
        out.append((a[0] + ux * L * t + nx_ * o, a[1] + uy * L * t + ny_ * o))
    return out


# ------------------------------------------------------------------------------------------------------------ rasters
class Grid:
    def __init__(s, x0, y0, x1, y1, cell):
        s.x0, s.y0, s.c = x0, y0, cell
        s.nx, s.ny = int(math.ceil((x1 - x0) / cell)), int(math.ceil((y1 - y0) / cell))
        s.x1, s.y1 = x0 + s.nx * cell, y0 + s.ny * cell

    def mesh(s):
        xs = s.x0 + (np.arange(s.nx) + .5) * s.c
        ys = s.y0 + (np.arange(s.ny) + .5) * s.c
        return np.meshgrid(xs, ys)

    def ix(s, x):
        return np.clip(((np.asarray(x) - s.x0) / s.c).astype(int), 0, s.nx - 1)

    def iy(s, y):
        return np.clip(((np.asarray(y) - s.y0) / s.c).astype(int), 0, s.ny - 1)


class VNoise:
    """value noise defined in WORLD coordinates (so the coarse and the fine raster see the same field)"""

    def __init__(s, g, cell_m, D, octaves=1, gain=0.5):
        s.D, s.oct, tot, amp = D, [], 0.0, 1.0
        for o in range(octaves):
            cm = cell_m / (2 ** o)
            n = int(2 * D / cm) + 4
            s.oct.append((cm, g.random((n, n)), amp))
            tot += amp
            amp *= gain
        s.tot = tot

    def __call__(s, X, Y):
        out = np.zeros(np.shape(X))
        for cm, lat, amp in s.oct:
            u, v = (X + s.D) / cm, (Y + s.D) / cm
            iu = np.clip(u.astype(int), 0, lat.shape[1] - 2)
            iv = np.clip(v.astype(int), 0, lat.shape[0] - 2)
            fu, fv = np.clip(u - iu, 0, 1), np.clip(v - iv, 0, 1)
            fu, fv = fu * fu * (3 - 2 * fu), fv * fv * (3 - 2 * fv)
            a, b, c, d = lat[iv, iu], lat[iv, iu + 1], lat[iv + 1, iu], lat[iv + 1, iu + 1]
            top = a + (b - a) * fu
            bot = c + (d - c) * fu
            out += amp * (top + (bot - top) * fv)
        return out / s.tot


def _blur(a, r):
    r = int(max(r, 1))
    k = 2 * r + 1
    p = np.pad(a, ((r, r), (r, r)), mode="edge")
    cs = np.vstack([np.zeros((1, p.shape[1])), np.cumsum(p, 0)])
    v = (cs[k:] - cs[:-k]) / k
    cs = np.hstack([np.zeros((v.shape[0], 1)), np.cumsum(v, 1)])
    return (cs[:, k:] - cs[:, :-k]) / k


def _disk(r):
    r = max(int(r), 0)
    oy, ox = np.mgrid[-r:r + 1, -r:r + 1]
    m = (ox * ox + oy * oy) <= r * r + 0.5
    return oy[m], ox[m]


class Water:
    """signed distance to the water (m, > 0 on land): river (centre line + half width), sea half-plane, canals"""

    def __init__(s, w, R):
        w = w or {}
        s.R = R
        s.river = None if w.get("river") is None else np.asarray(w["river"], float)
        s.hw = w.get("hw")
        s.flow = np.asarray(w.get("flow", (1.0, 0.0)), float)
        s.perp = np.array([-s.flow[1], s.flow[0]])
        s.sea_s = w.get("sea_s")
        s.canals = [np.asarray(c, float) for c in (w.get("canals") or [])]

    def sd(self, P):
        out = np.full(len(P), 1e9)
        if self.river is not None:
            out = np.minimum(out, _pdist(P, self.river) - self.hw(P @ self.flow))
        if self.sea_s is not None:
            shore = self.sea_s * self.R + 0.06 * self.R * np.sin((P @ self.perp) / (0.3 * self.R) + 1.0)
            out = np.minimum(out, shore - P @ self.flow)
        for cn in self.canals:
            out = np.minimum(out, _pdist(P, cn) - 5.0)
        return out

    def is_sea(self, P):
        if self.sea_s is None:
            return np.zeros(len(P), bool)
        shore = self.sea_s * self.R + 0.06 * self.R * np.sin((P @ self.perp) / (0.3 * self.R) + 1.0)
        return (shore - P @ self.flow) < 1.0


# ------------------------------------------------------------------------------------------------------------ per-raster context
def _comp4(theta, w):
    return w * np.cos(4 * theta), w * np.sin(4 * theta)


class Ctx:
    """everything a tracing pass needs on ONE raster: water, phases, field components, spacing maps"""

    def __init__(s, g, S):
        s.g, s.S = g, S
        X, Y = g.mesh()
        s.X, s.Y = X, Y
        P = np.stack([X.ravel(), Y.ravel()], 1)
        sh = X.shape
        s.sd = S.W.sd(P).reshape(sh)
        s.rr = np.hypot(X - S.cx, Y - S.cy)
        rho = s.rr / (S.lim(P).reshape(sh) * (1 + S.warp * (2 * S.phn(X, Y) - 1)))
        s.ph = np.searchsorted(np.asarray(S.cuts, float), rho, side="right").clip(0, S.nph - 1) if S.cuts else np.zeros(sh, int)
        s.disc = s.rr <= S.D
        s.spm = np.zeros(sh, bool)
        if S.spaceport:
            sp, m = S.spaceport, S.sp_margin
            s.spm = (np.abs(X - sp["x"]) < sp["w"] / 2 + m) & (np.abs(Y - sp["y"]) < sp["h"] / 2 + m)
        s.land = (s.sd > S.land_margin) & s.disc & ~s.spm
        c = g.c
        br = max(int(S.blur_m / c), 2)
        s.wp = [_blur((s.ph == p).astype(float), br) for p in range(S.nph)]
        sdgy, sdgx = np.gradient(s.sd, c)
        s.comps = {"shore": (np.arctan2(sdgy, sdgx) + math.pi / 2, np.exp(-np.abs(s.sd) / S.shore_len)),
                   "radial": (np.arctan2(Y - S.hy, X - S.hx), np.ones(sh)),
                   "noise": (S.fn(X, Y) * 4 * math.pi, np.ones(sh)),
                   "base": (np.full(sh, S.axis0), np.ones(sh))}
        if S.elev is not None:                                      # the ground is smooth: heights on a >= 40 m raster, angles repeated up
            k = max(int(math.ceil(40.0 / c)), 1)
            Xs, Ys = X[::k, ::k], Y[::k, ::k]
            E = S.elev(np.stack([Xs.ravel(), Ys.ravel()], 1)).reshape(Xs.shape)
            gy, gx = np.gradient(E, c * k)
            th, wt = np.arctan2(gy, gx) + math.pi / 2, np.clip(np.hypot(gx, gy) * 12, 0, 1)
            up = lambda a: np.repeat(np.repeat(a, k, 0), k, 1)[:sh[0], :sh[1]]
            s.comps["contour"] = (up(th), up(wt))
        else:
            s.comps["contour"] = (np.zeros(sh), np.zeros(sh))
        jit = S.jit_lo + (S.jit_hi - S.jit_lo) * S.sepn(X, Y)
        s.sepmap = {}
        for L in (1, 2, 3):
            num, den = np.zeros(sh), np.zeros(sh)
            for p, rec in enumerate(S.recs):
                if str(L) in rec["sep"]:
                    w = s.wp[p] + 1e-6
                    num += w * rec["sep"][str(L)]
                    den += w
            m = np.where(den > 0, num / np.maximum(den, 1e-9), 100.0) * jit
            s.sepmap[L] = m * (S.ks if L <= 2 else 1.0)
        s.ang = None

    def field(s, art=None):
        S = s.S
        C = np.zeros(s.X.shape)
        Sn = np.zeros(s.X.shape)
        comps = dict(s.comps)
        if art is not None:
            comps["ribbon"] = (art[1], np.exp(-art[0] / S.ribbon_len))
        for p, rec in enumerate(S.recs):
            for name, wv in rec["w"].items():
                if name == "axis" or wv == 0 or name not in comps:
                    continue
                th, wt = comps[name]
                if name == "base" and "axis" in rec["w"]:
                    th = th + rec["w"]["axis"]
                c_, s_ = _comp4(th, wv * wt)
                C += s.wp[p] * c_
                Sn += s.wp[p] * s_
        s.ang = (np.arctan2(Sn, C) / 4.0).ravel().tolist()


def rasterize_art(ctx, lines, reach_m, keep_lv=1):
    """tangent angle + distance of the nearest road of level <= keep_lv, computed on a sub-sampled raster (cells >= 20 m) and repeated up"""
    g = ctx.g
    k = max(int(math.ceil(20.0 / g.c)), 1)
    X, Y = ctx.X[::k, ::k], ctx.Y[::k, ::k]
    ny, nx = X.shape
    c = g.c * k
    dist = np.full((ny, nx), 1e9)
    ang = np.zeros((ny, nx))
    pad = int(reach_m / c) + 1
    for ln in lines:
        if ln["kind"] not in ("st", "bridge", "ring", "hwy") or ln["lv"] > keep_lv:
            continue
        p = ln["pts"]
        if len(p) > 3:
            p = [p[i] for i in dp_simplify(p, c * 0.5)]
        for i in range(0, len(p) - 1):
            a, b = p[i], p[i + 1]
            ix0 = max(int((min(a[0], b[0]) - X[0, 0]) / c) - pad, 0)
            ix1 = min(int((max(a[0], b[0]) - X[0, 0]) / c) + pad + 1, nx)
            iy0 = max(int((min(a[1], b[1]) - Y[0, 0]) / c) - pad, 0)
            iy1 = min(int((max(a[1], b[1]) - Y[0, 0]) / c) + pad + 1, ny)
            if ix0 >= ix1 or iy0 >= iy1:
                continue
            px, py = X[iy0:iy1, ix0:ix1], Y[iy0:iy1, ix0:ix1]
            dx, dy = b[0] - a[0], b[1] - a[1]
            L2 = dx * dx + dy * dy + 1e-9
            t = np.clip(((px - a[0]) * dx + (py - a[1]) * dy) / L2, 0, 1)
            d = np.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))
            sub = dist[iy0:iy1, ix0:ix1]
            m = d < sub
            sub[m] = d[m]
            ang[iy0:iy1, ix0:ix1][m] = math.atan2(dy, dx)
    full = (g.ny, g.nx)
    return (np.repeat(np.repeat(dist, k, 0), k, 1)[:full[0], :full[1]], np.repeat(np.repeat(ang, k, 0), k, 1)[:full[0], :full[1]])


class Occ:
    """occupancy rasters: stop (a streamline may not enter) and seed (no seed here), per (level, direction)"""

    def __init__(s, g, sepmap):
        s.g, s.sepmap, s.disk = g, sepmap, {}
        s.stop, s.seed = {}, {}
        for L in (1, 2, 3):
            for d in (0, 1):
                s.stop[(L, d)] = bytearray(g.nx * g.ny)
                s.seed[(L, d)] = bytearray(g.nx * g.ny)

    def stamp(s, pts, lv, dirs=(0, 1)):
        g = s.g
        a = np.asarray(pts, float)
        if len(a) > 6:                                              # a point every ~quarter of the stop radius is enough
            seg = float(np.hypot(*np.diff(a, axis=0).T).mean()) / g.c
            r0 = float(s.sepmap[max(lv, 1)].ravel()[int(np.clip((a[0, 1] - g.y0) / g.c, 0, g.ny - 1)) * g.nx + int(np.clip((a[0, 0] - g.x0) / g.c, 0, g.nx - 1))]) * 0.5 / g.c
            stride = max(int(0.7 * r0 / max(seg, 0.5)), 1)
            if stride > 1:
                a = np.vstack([a[::stride], a[-1:]])
        ix = np.clip(((a[:, 0] - g.x0) / g.c).astype(int), 0, g.nx - 1)
        iy = np.clip(((a[:, 1] - g.y0) / g.c).astype(int), 0, g.ny - 1)
        cid = np.unique(iy * g.nx + ix)
        iy, ix = cid // g.nx, cid % g.nx
        for L in (1, 2, 3):
            if L < lv:
                continue
            sep = s.sepmap[L].ravel()[cid]
            for fac, store in ((0.5, s.stop), (1.0, s.seed)):
                rr = np.maximum((sep * fac / g.c).astype(int), 1)
                for r in np.unique(rr):
                    sel = rr == r
                    if (L, int(r)) not in s.disk:
                        s.disk[(L, int(r))] = _disk(r)
                    oy, ox = s.disk[(L, int(r))]
                    yy = iy[sel][:, None] + oy[None, :]
                    xx = ix[sel][:, None] + ox[None, :]
                    ok = (yy >= 0) & (yy < g.ny) & (xx >= 0) & (xx < g.nx)
                    flat = (yy * g.nx + xx)[ok]
                    for d in dirs:
                        np.frombuffer(store[(L, d)], dtype=np.uint8)[flat] = 1


def trace_one(x, y, hx, hy, ang, dirn, stop, region, nx, ny, x0, y0, c, step, maxlen, skip=4):
    pts = []
    Ls = 0.0
    n = 0
    off = 1.5707963 if dirn else 0.0
    cos, sin, hypot = math.cos, math.sin, math.hypot
    while Ls < maxlen:
        ix = int((x - x0) / c)
        iy = int((y - y0) / c)
        if ix < 0 or iy < 0 or ix >= nx or iy >= ny:
            break
        k = iy * nx + ix
        if not region[k]:
            break
        if n >= skip and stop[k]:
            break
        a = ang[k] + off
        dx, dy = cos(a), sin(a)
        if dx * hx + dy * hy < 0:
            dx, dy = -dx, -dy
        hx2, hy2 = .55 * dx + .45 * hx, .55 * dy + .45 * hy
        nrm = hypot(hx2, hy2) or 1.0
        hx, hy = hx2 / nrm, hy2 / nrm
        x += hx * step
        y += hy * step
        ix = int((x - x0) / c)
        iy = int((y - y0) / c)
        if ix < 0 or iy < 0 or ix >= nx or iy >= ny or not region[iy * nx + ix]:
            break                                                   # never end a street inside the water margin
        Ls += step
        n += 1
        pts.append((x, y))
    return pts


class Tracer:
    """streamline tracing on one raster: stamps the lines that exist, then traces a level inside a region"""

    def __init__(s, ctx, S, rng):
        s.ctx, s.S, s.rng = ctx, S, rng
        s.occ = Occ(ctx.g, ctx.sepmap)

    def stamp(s, lines):
        for ln in lines:
            if ln["kind"] in ("st", "bridge", "ring", "hwy", "rail") and ln["lv"] <= 2:
                s.occ.stamp(ln["pts"], min(max(ln["lv"], 1), 3))

    def run_level(s, L, region_mask, lines):
        ctx, S = s.ctx, s.S
        g, T = ctx.g, S.tr
        m = region_mask & ctx.land
        if not m.any():
            return 0
        sepL = ctx.sepmap[L]
        nx, ny, c, x0, y0 = g.nx, g.ny, g.c, g.x0, g.y0
        reg = bytearray(m.astype(np.uint8).ravel().tobytes())
        lo, hi = T["step_range"][0], max(T["step_range"][1], 0.5 * c)
        ang = ctx.ang
        new = 0
        for d in (0, 1):
            sp_ = max(float(np.min(sepL[m])), 20.0)
            cs = sp_ * T["seed_frac"]
            sx = np.arange(x0, g.x1, cs)
            sy = np.arange(y0, g.y1, cs)
            SX, SY = np.meshgrid(sx, sy)
            SX = SX + (s.rng.random(SX.shape) - .5) * cs
            SY = SY + (s.rng.random(SY.shape) - .5) * cs
            SX, SY = SX.ravel(), SY.ravel()
            inb = (SX >= x0) & (SX < g.x1 - 1e-6) & (SY >= y0) & (SY < g.y1 - 1e-6)
            SX, SY = SX[inb], SY[inb]
            ix = np.clip(((SX - x0) / c).astype(int), 0, nx - 1)
            iy = np.clip(((SY - y0) / c).astype(int), 0, ny - 1)
            ok = m[iy, ix]
            SX, SY = SX[ok], SY[ok]
            order = s.rng.permutation(len(SX))
            SX, SY = SX[order], SY[order]
            stop, seedocc = s.occ.stop[(L, d)], s.occ.seed[(L, d)]
            for x, y in zip(SX.tolist(), SY.tolist()):
                k = int((y - y0) / c) * nx + int((x - x0) / c)
                if seedocc[k]:
                    continue
                a = ang[k] + (1.5707963 if d else 0.0)
                sepk = float(sepL[int((y - y0) / c), int((x - x0) / c)])
                st = float(np.clip(T["step_frac"] * sepk, lo, hi))
                maxlen = sepk * T["max_len_sep"]
                fw = trace_one(x, y, math.cos(a), math.sin(a), ang, d, stop, reg, nx, ny, x0, y0, c, st, maxlen)
                bw = trace_one(x, y, -math.cos(a), -math.sin(a), ang, d, stop, reg, nx, ny, x0, y0, c, st, maxlen)
                pts = bw[::-1] + [(x, y)] + fw
                if polyline_len(pts) < T["min_len_frac"] * sepk:
                    continue
                s.occ.stamp(pts, L, dirs=(d,))
                lines.append(dict(pts=pts, lv=L, kind="st", dirn=d))
                new += 1
        return new


# ------------------------------------------------------------------------------------------------------------ planar graph
class _Nodes:
    def __init__(s):
        s.xy, s.h = [], {}

    def get(s, x, y, tol=1.6):
        kx, ky = int(math.floor(x)), int(math.floor(y))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                lst = s.h.get((kx + dx, ky + dy))
                if lst:
                    for n in lst:
                        q = s.xy[n]
                        if abs(q[0] - x) < tol and abs(q[1] - y) < tol:
                            return n
        n = len(s.xy)
        s.xy.append((x, y))
        s.h.setdefault((kx, ky), []).append(n)
        return n


def build_graph(lines, snap_by_lv, cs=300.0, wet=None):
    P0, P1, LV, KDc, LID = [], [], [], [], []
    ends = []
    for lid, ln in enumerate(lines):
        p = ln["pts"]
        kd = KD[ln["kind"]]
        first = len(P0)
        for i in range(len(p) - 1):
            if p[i] == p[i + 1]:
                continue
            P0.append(p[i])
            P1.append(p[i + 1])
            LV.append(ln["lv"])
            KDc.append(kd)
            LID.append(lid)
        if len(P0) > first and ln["kind"] in ("st", "bridge") and 1 <= ln["lv"] <= 4:
            ends.append((lid, P0[first], (P0[first][0] - P1[first][0], P0[first][1] - P1[first][1]), ln["lv"]))
            ends.append((lid, P1[-1], (P1[-1][0] - P0[-1][0], P1[-1][1] - P0[-1][1]), ln["lv"]))
    if not P0:
        return np.zeros((0, 2)), {}
    A0 = np.array(P0, float)
    A1 = np.array(P1, float)
    LIDa = np.array(LID)
    M = len(P0)
    cells = defaultdict(list)
    cx0 = np.floor(np.minimum(A0[:, 0], A1[:, 0]) / cs).astype(int)
    cx1 = np.floor(np.maximum(A0[:, 0], A1[:, 0]) / cs).astype(int)
    cy0 = np.floor(np.minimum(A0[:, 1], A1[:, 1]) / cs).astype(int)
    cy1 = np.floor(np.maximum(A0[:, 1], A1[:, 1]) / cs).astype(int)
    for i in range(M):
        for a in range(cx0[i], cx1[i] + 1):
            for b in range(cy0[i], cy1[i] + 1):
                cells[(a, b)].append(i)
    ext = []
    for lid, (ex, ey), (hx, hy), lv in ends:                       # snap dead ends onto the nearest other line
        rad = snap_by_lv.get(lv, 0)
        if rad <= 0:
            continue
        hl = math.hypot(hx, hy) + 1e-9
        hx /= hl
        hy /= hl
        r = int(math.ceil(rad / cs))
        cand = set()
        kx, ky = int(ex // cs), int(ey // cs)
        for a in range(kx - r, kx + r + 1):
            for b in range(ky - r, ky + r + 1):
                cand.update(cells.get((a, b), ()))
        if not cand:
            continue
        ca = np.array(sorted(cand), int)
        ca = ca[LIDa[ca] != lid]
        if len(ca) == 0:
            continue
        a0, a1 = A0[ca], A1[ca]
        d = a1 - a0
        L2 = (d ** 2).sum(1) + 1e-9
        t = np.clip(((ex - a0[:, 0]) * d[:, 0] + (ey - a0[:, 1]) * d[:, 1]) / L2, 0, 1)
        px, py = a0[:, 0] + t * d[:, 0], a0[:, 1] + t * d[:, 1]
        dist = np.hypot(px - ex, py - ey)
        cosang = np.abs(d[:, 0] * hx + d[:, 1] * hy) / np.sqrt(L2)
        dist = np.where(cosang > .9, 1e9, dist)
        for j in np.argsort(dist, kind="stable")[:4]:
            j = int(j)
            if not (0.5 < dist[j] <= rad):
                break
            tx, ty = float(px[j]), float(py[j])
            if wet is not None and wet(np.array([[ex + (tx - ex) * f, ey + (ty - ey) * f] for f in (0.25, 0.5, 0.75, 1.0)])).any():
                continue                                            # an extension never reaches over water
            ux, uy = (tx - ex) / dist[j], (ty - ey) / dist[j]
            ext.append((lid, (ex, ey), (tx + ux * .4, ty + uy * .4), lv))
            break
    for lid, a, b, lv in ext:
        i = len(P0)
        P0.append(a)
        P1.append(b)
        LV.append(lv)
        KDc.append(0)
        LID.append(lid)
        for ca_ in range(int(min(a[0], b[0]) // cs), int(max(a[0], b[0]) // cs) + 1):
            for cb_ in range(int(min(a[1], b[1]) // cs), int(max(a[1], b[1]) // cs) + 1):
                cells[(ca_, cb_)].append(i)
    A0 = np.array(P0, float)
    A1 = np.array(P1, float)
    LIDa = np.array(LID)
    M = len(P0)
    seen = set()
    splits = defaultdict(list)
    segd = A1 - A0
    seglen = np.hypot(segd[:, 0], segd[:, 1]) + 1e-9
    for key in sorted(cells):                                      # sorted: the same order on every run
        lst = cells[key]
        if len(lst) < 2:
            continue
        a = np.array(lst)
        ii, jj = np.triu_indices(len(a), 1)
        I, J = a[ii], a[jj]
        m = LIDa[I] != LIDa[J]
        I, J = I[m], J[m]
        if len(I) == 0:
            continue
        p = A0[I]
        r = segd[I]
        q = A0[J]
        s = segd[J]
        rxs = r[:, 0] * s[:, 1] - r[:, 1] * s[:, 0]
        qp = q - p
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qp[:, 0] * s[:, 1] - qp[:, 1] * s[:, 0]) / rxs
            u = (qp[:, 0] * r[:, 1] - qp[:, 1] * r[:, 0]) / rxs
        et, eu = .3 / seglen[I], .3 / seglen[J]
        ok = (np.abs(rxs) > 1e-6) & (t >= -et) & (t <= 1 + et) & (u >= -eu) & (u <= 1 + eu)
        for k in np.nonzero(ok)[0]:
            pair = (int(I[k]), int(J[k]))
            if pair in seen:
                continue
            seen.add(pair)
            tk, uk = min(max(float(t[k]), 0.0), 1.0), min(max(float(u[k]), 0.0), 1.0)
            pt = (float(p[k, 0] + tk * r[k, 0]), float(p[k, 1] + tk * r[k, 1]))
            splits[pair[0]].append((tk, pt))
            splits[pair[1]].append((uk, pt))
    nodes = _Nodes()
    edges = {}
    for i in range(M):
        sp_ = sorted(splits.get(i, ()), key=lambda z: z[0])
        chain = [nodes.get(*P0[i])] + [nodes.get(*pt) for _, pt in sp_] + [nodes.get(*P1[i])]
        for k in range(len(chain) - 1):
            u, v = chain[k], chain[k + 1]
            if u == v:
                continue
            key = (u, v) if u < v else (v, u)
            cur = edges.get(key)
            if cur is None or LV[i] < cur[0]:
                edges[key] = (LV[i], KDc[i])
    return np.array(nodes.xy), edges


def prune_dangles(edges):
    """-> (face_edges, removed): the face graph has every dangling edge removed (iteratively)"""
    adj = defaultdict(set)
    for (u, v) in edges:
        adj[u].add(v)
        adj[v].add(u)
    stack = [n for n in sorted(adj) if len(adj[n]) == 1]
    removed = set()
    while stack:
        n = stack.pop()
        if len(adj[n]) != 1:
            continue
        (m,) = tuple(adj[n])
        adj[n].clear()
        adj[m].discard(n)
        removed.add((n, m) if n < m else (m, n))
        if len(adj[m]) == 1:
            stack.append(m)
    return {k: v for k, v in edges.items() if k not in removed}, removed


def extract_faces(nn, fedges):
    """half-edge face tracing -> [(node ids, edge keys)]"""
    keys = list(fedges.keys())
    E = len(keys)
    if E == 0:
        return []
    U = np.array([k[0] for k in keys])
    V = np.array([k[1] for k in keys])
    org = np.empty(2 * E, int)
    dst = np.empty(2 * E, int)
    org[0::2], dst[0::2] = U, V
    org[1::2], dst[1::2] = V, U
    d = nn[dst] - nn[org]
    ang = np.arctan2(d[:, 1], d[:, 0])
    order = np.lexsort((ang, org))
    pos = np.empty(2 * E, int)
    pos[order] = np.arange(2 * E)
    ordorg = org[order]
    start = np.searchsorted(ordorg, np.arange(len(nn)))
    deg = np.bincount(org, minlength=len(nn))
    twin = np.arange(2 * E) ^ 1
    rank = pos[twin] - start[dst]
    nxt = order[start[dst] + (rank - 1) % deg[dst]]
    seen = [False] * (2 * E)
    nxt_l, org_l = nxt.tolist(), org.tolist()
    out = []
    for h0 in range(2 * E):
        if seen[h0]:
            continue
        cyc, h = [], h0
        while not seen[h]:
            seen[h] = True
            cyc.append(h)
            h = nxt_l[h]
        if h == h0:
            out.append(([org_l[h] for h in cyc], [keys[h >> 1] for h in cyc]))
    return out


def _chains(nn, edges):
    """edges {(u,v): (lv, kd)} -> [(lv, kd, [node ids])] merged through degree-2 nodes of the same attribute"""
    adj = defaultdict(list)
    for k, (lv, kd) in edges.items():
        adj[k[0]].append((k[1], lv, kd))
        adj[k[1]].append((k[0], lv, kd))
    used = set()
    out = []

    def key(a, b):
        return (a, b) if a < b else (b, a)

    def walk(start, nxt, lv, kd):
        pts = [start, nxt]
        used.add(key(start, nxt))
        cur = nxt
        while len(adj[cur]) == 2:
            nb = [(m, l2, k2) for (m, l2, k2) in adj[cur] if key(cur, m) not in used and l2 == lv and k2 == kd]
            if len(nb) != 1:
                break
            m = nb[0][0]
            used.add(key(cur, m))
            pts.append(m)
            cur = m
        return pts

    for n in sorted(adj):
        if len(adj[n]) != 2:
            for (m, lv, kd) in adj[n]:
                if key(n, m) not in used:
                    out.append((lv, kd, walk(n, m, lv, kd)))
    for k in edges:
        if k not in used:
            lv, kd = edges[k]
            out.append((lv, kd, walk(k[0], k[1], lv, kd)))
    return out


# ------------------------------------------------------------------------------------------------------------ the pipeline
class _St:
    """settings shared by the rasters of one town"""


def _split_water(S, pts, lv, kind, step=12.0):
    """a polyline -> runs: land runs keep `kind`; water runs become 'bridge' (levels <= 2, not wider than max_water_m) or are dropped"""
    pts = resample(pts, step)
    if len(pts) < 2:
        return []
    P = np.array(pts)
    inw = (S.W.sd(P) < 1.0).tolist()
    out = []
    n = len(pts)
    a = 0
    while a < n:
        b = a
        while b + 1 < n and inw[b + 1] == inw[a]:
            b += 1
        if not inw[a]:                                              # a land run keeps only land samples
            if b > a:
                out.append(dict(pts=pts[a:b + 1], lv=lv, kind=kind, dirn=-1))
        else:                                                       # a water run is the bridge from the last land sample to the first one after it
            r = pts[max(a - 1, 0):min(b + 2, n)]
            if lv <= 2 and len(r) >= 2 and polyline_len(r) <= S.max_water and not bool(S.W.is_sea(np.array(r)).any()):
                out.append(dict(pts=r, lv=lv, kind="bridge", dirn=-1))
        a = b + 1
    return out


def _bank_lines(S):
    out = []
    W = S.W
    ext = S.D * 1.02

    def clip_runs(pts):
        runs, cur = [], []
        P = np.array(pts)
        ok = (np.hypot(P[:, 0] - S.cx, P[:, 1] - S.cy) < ext) & (W.sd(P) > 1.0)
        for (x, y), o in zip(pts, ok.tolist()):
            if o:
                cur.append((x, y))
            else:
                if len(cur) > 3:
                    runs.append(cur)
                cur = []
        if len(cur) > 3:
            runs.append(cur)
        return runs

    if W.river is not None:
        pts = W.river
        d = np.gradient(pts, axis=0)
        d /= (np.hypot(d[:, 0], d[:, 1])[:, None] + 1e-9)
        nrm = np.stack([-d[:, 1], d[:, 0]], 1)
        hw = W.hw(pts @ W.flow)
        for sgn in (1, -1):
            side = pts + sgn * nrm * (hw + 2.5)[:, None]
            for _ in range(3):                                      # settle each point on the true bank (2 m from the water)
                side = side + sgn * nrm * (2.0 - W.sd(side))[:, None]
            for r in clip_runs(resample([tuple(p) for p in side], 20.0)):
                idx = dp_simplify(r, 1.2)
                out.append(dict(pts=[r[i] for i in idx], lv=5, kind="bank", dirn=-1))
    if W.sea_s is not None:
        us = np.linspace(-S.D * 1.05, S.D * 1.05, 120)
        shore = W.sea_s * S.R + 0.06 * S.R * np.sin(us / (0.3 * S.R) + 1.0) - 3.0
        pts = [tuple(p) for p in (shore[:, None] * W.flow[None, :] + us[:, None] * W.perp[None, :])]
        for r in clip_runs(pts):
            idx = dp_simplify(r, 1.5)
            out.append(dict(pts=[r[i] for i in idx], lv=5, kind="bank", dirn=-1))
    for cn in W.canals:
        d = np.gradient(cn, axis=0)
        d /= (np.hypot(d[:, 0], d[:, 1])[:, None] + 1e-9)
        nrm = np.stack([-d[:, 1], d[:, 0]], 1)
        for sgn in (1, -1):
            side = cn + sgn * nrm * 6.5
            for _ in range(2):
                side = side + sgn * nrm * (2.0 - W.sd(side))[:, None]
            for r in clip_runs([tuple(p) for p in side]):
                idx = dp_simplify(r, 1.2)
                out.append(dict(pts=[r[i] for i in idx], lv=5, kind="bank", dirn=-1))
    return out


def _circle(S, rf, n=160, mult=None, center=None):
    cx, cy = center or (S.cx, S.cy)
    th = np.linspace(0, 2 * math.pi, n + 1)
    U = np.stack([np.cos(th), np.sin(th)], 1)
    r = rf if mult is None else S.lim(U) * mult
    return [(cx + float(u[0] * rr), cy + float(u[1] * rr)) for u, rr in zip(U, np.broadcast_to(r, (n + 1,)))]


def _explicit(S, roads, gates, bridges_in, ring, rn):
    """level 0/1 skeleton: gate roads (hwy outside the limit, arterial inside), river bridges, ring road, planned rings+spokes, boundary"""
    lines = []
    gate_of = {g.get("road"): (g["x"], g["y"]) for g in (gates or [])}
    for rd in roads:
        pts = [tuple(p) for p in np.asarray(rd["pts"], float)]
        g = gate_of.get(rd.get("id"))
        if g is None:
            P = np.array(pts)
            inn = S.lim(P) - np.hypot(P[:, 0], P[:, 1])
            j = int(np.argmax(inn < 0)) if (inn < 0).any() else len(pts) - 1
            g = pts[max(j, 1)]
        arr = np.array(pts)
        best, bj = 1e18, 1
        for j in range(len(pts) - 1):
            a, b = arr[j], arr[j + 1]
            ab = b - a
            t = float(np.clip(((np.array(g) - a) @ ab) / (float(ab @ ab) or 1e-9), 0, 1))
            dd = float(np.hypot(*(a + ab * t - np.array(g))))
            if dd < best:
                best, bj = dd, j
        inner = pts[:bj + 1] + [tuple(g)]
        outer = [tuple(g)] + pts[bj + 1:]
        if len(inner) >= 2:
            lines += _split_water(S, inner, 1, "st")
        if len(outer) >= 2:
            lines += _split_water(S, outer, 0, "hwy", step=20.0)
    # extra river bridges (arterial, denser in the core)
    n_br = 0
    W = S.W
    if W.river is not None:
        B = S.cfg["bridges"]
        n_br = int(np.clip(round(math.log10(max(S.pop, 10)) * B["per_decade"] + B["offset"]), 0, B["max"]))
        cl = W.river
        seg = np.hypot(*np.diff(cl, axis=0).T)
        s_ = np.concatenate([[0], np.cumsum(seg)])
        step = max(20.0, s_[-1] / 500)
        ss = np.arange(0, s_[-1], step)
        cp = np.stack([np.interp(ss, s_, cl[:, 0]), np.interp(ss, s_, cl[:, 1])], 1)
        dc = np.hypot(cp[:, 0] - S.cx, cp[:, 1] - S.cy)
        have = [np.array(b) for b in bridges_in]
        picked = []
        for i in np.argsort(dc, kind="stable"):
            if len(picked) >= n_br or dc[i] > S.D * B["core_frac"]:
                break
            need = B["spacing_m"] + B["spacing_dc"] * dc[i]
            if all(np.hypot(*(cp[i] - cp[j])) > need for j in picked) and all(np.hypot(*(cp[i] - h)) > need for h in have):
                picked.append(int(i))
        for bi, i in enumerate(picked):
            a, b = cp[max(i - 2, 0)], cp[min(i + 2, len(cp) - 1)]
            d = b - a
            d /= (np.hypot(*d) + 1e-9)
            n = np.array([-d[1], d[0]])
            hw = float(W.hw(np.array([cp[i] @ W.flow]))[0])
            arm = float(np.clip(B["arm_frac"] * S.R, B["arm_min"], B["arm_max"]))
            half = hw + arm
            pts = [tuple(cp[i] + n * s) for s in np.linspace(-half, half, max(int(half * 2 / 15), 4))]
            lines += _split_water(S, pts, 1 if bi < 2 else 2, "st")
    cfgr = S.cfg["ring"]
    # ring road for big towns
    if ring:
        pts = _circle(S, None, n=int(360 / cfgr["step_deg"]), mult=cfgr["mult"])
        lines += [ln for ln in _split_water(S, pts, 1, "ring", step=25.0)]
    # planned rings + spokes (space eras with a radial pattern)
    if S.planned_rings:
        K = int(np.clip(round(S.D / max(S.sep2_core, 60.0)), 2, S.cfg["planned_ring"]["max_rings"]))
        nsp = int(np.clip(round(2 * math.pi * S.D * 0.45 / (1.5 * max(S.sep2_core, 60.0))), S.cfg["planned_ring"]["spokes"][0], S.cfg["planned_ring"]["spokes"][1]))
        base_rot = rn[0] * 6.28
        for k in range(1, K + 1):
            r = S.D * 0.9 * k / K
            lv = 1 if k == K else 2
            lines += _split_water(S, _circle(S, r, n=max(48, int(2 * math.pi * r / 40))), lv, "ring" if lv == 1 else "st", step=25.0)
        for i in range(nsp):
            a = base_rot + i * 2 * math.pi / nsp
            r0 = S.D * 0.9 / K * (1 if i % 2 == 0 else 2)
            pts = [(S.cx + math.cos(a) * r, S.cy + math.sin(a) * r) for r in np.linspace(r0, S.D * 0.9, max(int((S.D * 0.9 - r0) / 30), 3))]
            lines += _split_water(S, pts, 2, "st", step=25.0)
    if S.spaceport:                                                 # the field's perimeter road closes the faces around it
        sp, m = S.spaceport, S.sp_margin
        hw_, hh_ = sp["w"] / 2 + m, sp["h"] / 2 + m
        rect = [(sp["x"] - hw_, sp["y"] - hh_), (sp["x"] + hw_, sp["y"] - hh_), (sp["x"] + hw_, sp["y"] + hh_), (sp["x"] - hw_, sp["y"] + hh_), (sp["x"] - hw_, sp["y"] - hh_)]
        lines += _split_water(S, rect, 2, "st", step=25.0)
    # the boundary of the built area: closes the outermost blocks
    pts = _circle(S, S.D * S.cfg["boundary"]["frac"] / S.cfg["domain"], n=240)
    lines += _split_water(S, pts, 2 if ring else 3, "st", step=30.0)
    return lines


def _seg_arrays(items, tol):
    """(A0, D, DL2, U) of the street segments of `items` (polylines, simplified to `tol` m first)"""
    a0, a1 = [], []
    for p in items:
        p = np.asarray(p, float)
        if len(p) > 3:
            p = p[dp_simplify([tuple(q) for q in p], tol)]
        if len(p) >= 2:
            a0.append(p[:-1])
            a1.append(p[1:])
    if not a0:
        return None
    A0, A1 = np.vstack(a0), np.vstack(a1)
    D_ = A1 - A0
    DL2 = (D_ * D_).sum(1) + 1e-9
    return A0, D_, DL2, D_ / np.sqrt(DL2)[:, None]


def _long_runs(flags, min_run):
    """only runs of >= min_run consecutive flagged samples count: a street that merely crosses the rail at an angle is not 'along' it"""
    out = np.zeros(len(flags), bool)
    i, n = 0, len(flags)
    while i < n:
        if flags[i]:
            j = i
            while j + 1 < n and flags[j + 1]:
                j += 1
            if j - i + 1 >= min_run:
                out[i:j + 1] = True
            i = j + 1
        else:
            i += 1
    return out


def _parallel_flags(P, SEG, clear, cos_min):
    """per sample of the rail polyline P: is there a road within `clear` m that runs the same way (|cos| > cos_min)?"""
    out = np.zeros(len(P), bool)
    if SEG is None or len(P) < 2:
        return out
    A0, D_, DL2, U = SEG
    tang = np.gradient(P, axis=0)
    tang /= (np.hypot(tang[:, 0], tang[:, 1])[:, None] + 1e-9)
    step = max(int(1_500_000 // len(A0)), 1)
    for i in range(0, len(P), step):
        q = P[i:i + step]
        t = np.clip(((q[:, None, 0] - A0[None, :, 0]) * D_[None, :, 0] + (q[:, None, 1] - A0[None, :, 1]) * D_[None, :, 1]) / DL2[None, :], 0, 1)
        dx = q[:, None, 0] - (A0[None, :, 0] + t * D_[None, :, 0])
        dy = q[:, None, 1] - (A0[None, :, 1] + t * D_[None, :, 1])
        near = (dx * dx + dy * dy) < clear * clear
        par = np.abs(tang[i:i + step, None, 0] * U[None, :, 0] + tang[i:i + step, None, 1] * U[None, :, 1]) > cos_min
        out[i:i + step] = (near & par).any(1)
    return _long_runs(out, 5)


def _rail(S, lines, rn):
    """a railway with its own alignment: it passes the town beside the centre and crosses roads, it never runs along one"""
    cfg = S.cfg["rail"]
    SEG = _seg_arrays([ln["pts"] for ln in lines if ln["kind"] in ("st", "hwy", "ring", "bridge") and ln["lv"] <= 3], 4.0)
    best = None
    n = int(cfg["candidates"])
    for k in range(n):
        th = (k + rn[k % len(rn)] * 0.5) * math.pi / n
        dirv = np.array([math.cos(th), math.sin(th)])
        nrm = np.array([-dirv[1], dirv[0]])
        sgn = 1 if rn[(k + 3) % len(rn)] < 0.5 else -1
        S0 = np.array([S.hx, S.hy]) + nrm * sgn * cfg["station_off_frac"] * S.R
        L = S.D * 1.08
        pts = [tuple(S0 + dirv * s + nrm * math.sin(s / L * math.pi * 1.7 + rn[(k + 5) % len(rn)] * 6) * cfg["wobble"] * S.R) for s in np.linspace(-L, L, int(2 * L / 14) + 2)]
        P = np.array(pts)
        inside = np.hypot(P[:, 0] - S.cx, P[:, 1] - S.cy) < S.D
        sd = S.W.sd(P)
        wet = int((sd[inside] < 1.0).sum())
        sea = int(S.W.is_sea(P)[inside].sum())
        par = int(_parallel_flags(P, SEG, cfg["clear_m"], cfg["parallel_cos"])[inside].sum())
        score = (par * 50 + wet * 3 + sea * 400, k)
        if best is None or score < best[0]:
            best = (score, pts, par)
    if best is None:
        return None, 0
    pts = best[1]
    out = []
    for r in _split_water(S, pts, 2, "rail", step=14.0):
        if r["kind"] == "bridge":
            r["kind"] = "rail"                                   # a rail bridge is still the railway
        out.append(r)
    return out, best[2]


def _make_blocks(S, nn, fedges, faces):
    wd = S.width
    bk = S.cfg["block"]
    polys = [[tuple(nn[i]) for i in ids] for ids, _ in faces]
    areas = np.array([parea(P) for P in polys]) if faces else np.zeros(0)
    sgn = 1.0 if np.sum(areas > 0) >= np.sum(areas < 0) else -1.0
    cand = [fi for fi, A in enumerate(areas) if bk["min_area_m2"] <= A * sgn <= S.face_max]
    cents = [pcent(polys[fi]) for fi in cand]
    wet = S.W.sd(np.array(cents)) < 1.0 if cents else np.zeros(0, bool)
    pend = []
    for fi, c, w in zip(cand, cents, wet.tolist()):
        if w or S.in_spaceport(c):
            continue
        P = polys[fi]
        attrs = [fedges[k] for k in faces[fi][1]]
        attrs = [attrs[(i - 1) % len(P)] for i in range(len(P))]   # edge i = P[i-1] -> P[i]
        if all(a[1] in (KD["bank"], KD["bridge"]) for a in attrs):    # bounded by banks and bridge decks only = a reach of the river
            continue
        ds = []
        for lv, kd in attrs:
            if kd == KD["bank"]:
                ds.append(bk["bank_inset_m"])
            elif kd == KD["rail"]:
                ds.append(bk["rail_inset_m"])
            else:
                ds.append(wd[min(lv, 4)] / 2 + bk["street_margin_m"])
        ins = inset(P, ds)
        if ins is not None:
            pend.append((fi, P, attrs, ins))
    if pend:                                                        # a mitre at a sharp corner can poke into the water: that corner goes back to the face's own corner
        allv = np.array([v for _, _, _, ins in pend for v in ins])
        wetv = (S.W.sd(allv) < 0.5).tolist()
        k = 0
        for n_, (fi, P, attrs, ins) in enumerate(pend):
            for q in range(len(ins)):
                if wetv[k]:
                    ins[q] = min(P, key=lambda o: (o[0] - ins[q][0]) ** 2 + (o[1] - ins[q][1]) ** 2)
                k += 1
    blocks, kept = [], {}
    for fi, P, attrs, ins in pend:
        ob = obb(ins)
        if ob[4] < bk["min_len_m"]:                                  # a sliver at a junction is not a block
            continue
        kept[fi] = len(blocks)
        blocks.append(dict(poly=ins, area=abs(parea(ins)), c=pcent(ins), ex=ob[2], ey=ob[3], L=ob[4], Wd=ob[5], lvs=[a[0] for a in attrs], kds=[a[1] for a in attrs], face=fi, nb=set(), alley=False))
    by_edge = defaultdict(list)
    for fi, (ids, ekeys) in enumerate(faces):
        for k in ekeys:
            by_edge[k].append(fi)
    for k, fl in by_edge.items():
        if len(fl) == 2 and fl[0] in kept and fl[1] in kept:
            a, b = kept[fl[0]], kept[fl[1]]
            blocks[a]["nb"].add(b)
            blocks[b]["nb"].add(a)
    return blocks


def _alleys(S, blocks, cap, rd):
    """level 4: a footpath across every long block of the detailed part (the longest first) while the face budget allows"""
    al = S.cfg["alley"]
    lim_len = al["split_len_m"]
    hw = S.width[4] / 2
    jr = al["cut_jitter"]
    roads = []
    heap = [(-b["L"], i) for i, b in enumerate(blocks) if b["L"] > lim_len and math.hypot(b["c"][0] - S.cx, b["c"][1] - S.cy) <= rd]
    heapq.heapify(heap)
    n = len(blocks)
    cnt = 0
    while heap and n < cap:
        _, i = heapq.heappop(heap)
        b = blocks[i]
        P = b["poly"]
        ex, ey = b["ex"], b["ey"]
        c0 = (b["c"][0] * ex + b["c"][1] * ey) + (((cnt * 37 % 11) / 10.0) - 0.5) * 2 * jr * b["L"]
        cnt += 1
        v = (-ey, ex)
        vs = []                                                     # where the cut line meets the block outline: the footpath runs between them
        for q in range(len(P)):
            p0, p1 = P[q - 1], P[q]
            u0, u1 = ex * p0[0] + ey * p0[1] - c0, ex * p1[0] + ey * p1[1] - c0
            if (u0 <= 0 < u1) or (u1 <= 0 < u0):
                t = u0 / (u0 - u1)
                x, y = p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1])
                vs.append((v[0] * x + v[1] * y, x, y))
        if len(vs) != 2:                                            # a bent block (the line leaves and re-enters it) is left whole
            continue
        A = clip_half(P, ex, ey, c0 - hw)
        B = clip_half(P, -ex, -ey, -(c0 + hw))
        if len(A) < 3 or len(B) < 3 or abs(parea(A)) < S.cfg["block"]["min_area_m2"] or abs(parea(B)) < S.cfg["block"]["min_area_m2"]:
            continue
        oa, ob = obb(A), obb(B)
        a2 = dict(b, poly=A, area=abs(parea(A)), c=pcent(A), ex=oa[2], ey=oa[3], L=oa[4], Wd=oa[5], alley=True, nb=set(b["nb"]))
        b2 = dict(b, poly=B, area=abs(parea(B)), c=pcent(B), ex=ob[2], ey=ob[3], L=ob[4], Wd=ob[5], alley=True, nb=set(b["nb"]))
        blocks[i] = a2
        blocks.append(b2)
        j = len(blocks) - 1
        a2["nb"].add(j)
        b2["nb"].add(i)
        for q in b["nb"]:                                           # the old neighbours now touch the nearer piece (both kept: adjacency is only used for growing)
            blocks[q]["nb"].add(i)
            blocks[q]["nb"].add(j)
        n += 1
        lo_, hi_ = min(vs), max(vs)
        ext = al["cap_m"]
        roads.append(dict(pts=[(lo_[1] - v[0] * ext, lo_[2] - v[1] * ext), (hi_[1] + v[0] * ext, hi_[2] + v[1] * ext)], lv=4, kind="st"))
        for k_ in (i, j):
            if blocks[k_]["L"] > lim_len:
                heapq.heappush(heap, (-blocks[k_]["L"], k_))
    return roads


def streets(seed, ident, R, era, pattern, water, hill, gates, phases_n, params_=None, *, roads=(), pop=0, center=(0.0, 0.0), hub=None, limit=None, ring=False,
            spaceport=None, elev=None, bridges=(), budget=1200, slot=0):
    """the street network of one town -> {"roads", "faces", "blocks", "rail", "bridges", "stats"}   (see the module docstring)

    water = {"river": pts (m,2), "hw": f(s) -> half width, "flow": (2,), "sea_s": s of the shore in units of R | None, "canals": [pts]};
    hill = (x, y) of the hill (the contour component of the field comes from `elev`, a function (n,2) -> metres, when given);
    gates = [{"x","y","road"}]; roads = [{"id","pts" (centre -> outside),"kind"}]; bridges = [(x, y)] already known"""
    cfg = params_ or params()
    t00 = time.perf_counter()
    tm = {}
    S = _St()
    S.cfg, S.R, S.pop, S.era = cfg, float(R), int(pop), era
    egrp = cfg["era_group"].get(era, "classical")
    pgrp = cfg["pattern_group"].get(pattern, "organic")
    S.width = list(cfg["width_m"][egrp])
    ws = cfg.get("width_scale") or {}
    if egrp in ws.get("groups", ()):                                # a small town has small roads
        S.width = [w * float(np.clip((R / ws["ref_r_m"]) ** ws.get("exp", 0.5), ws["min"], 1.0)) for w in S.width]
    S.D = float(R) * cfg["domain"]
    S.cx, S.cy = center
    S.hx, S.hy = hub if hub is not None else center
    S.W = Water(water, R)
    S.lim = limit or (lambda P: np.full(len(P), 0.62 * R))
    S.spaceport = spaceport
    S.elev = elev
    S.sp_margin = 30.0
    S.warp = cfg["phase_warp"]
    S.nph = max(1, min(4, int(phases_n)))
    S.cuts = list(cfg["phase_cuts"][str(S.nph)])
    pr = cfg["phase_recipes"][egrp][pgrp]
    names = [pr["lead"][0]] if S.nph == 1 else (list(pr["lead"][:S.nph - 1]) + [pr["tail"]])
    S.recs = [cfg["recipes"][n] for n in names]
    S.tr = cfg["trace"]
    S.land_margin = S.tr["land_margin_m"]
    S.max_water = cfg["bridges"]["max_water_m"]
    S.planned_rings = (egrp == "space" and pattern in ("radial_ring", "symmetric_planned") and pgrp != "organic" and S.D >= 350)
    S.blur_m = float(np.clip(0.15 * R, 80, 450))
    S.shore_len = float(np.clip(0.15 * R, 60, 330))
    S.ribbon_len = float(np.clip(0.4 * R, 120, 300))
    S.jit_lo, S.jit_hi = cfg["trace"]["sep_jitter"][0], cfg["trace"]["sep_jitter"][1]
    S.ks = 1.0
    g = lambda tag: nprng(seed, "cityform", ident, tag, slot=slot)
    S.phn = VNoise(g("phase"), 500, S.D, 2)
    S.fn = VNoise(g("field"), float(np.clip(0.4 * R, 160, 700)), S.D, 3)
    S.sepn = VNoise(g("sep"), float(np.clip(0.5 * R, 200, 900)), S.D, 2)
    S.axis0 = float(g("axis").random()) * math.pi / 2
    S.sep2_core = float(S.recs[0]["sep"].get("2", 112))
    rn = [float(x) for x in g("wobble").random(24)]

    def is_water_pt(c):
        return bool(S.W.sd(np.array([c]))[0] < 1.0)

    def in_spaceport(c):
        if not spaceport:
            return False
        return abs(c[0] - spaceport["x"]) < spaceport["w"] / 2 + S.sp_margin and abs(c[1] - spaceport["y"]) < spaceport["h"] / 2 + S.sp_margin

    S.is_water_pt, S.in_spaceport = is_water_pt, in_spaceport
    bud = cfg["budget"]
    cap = int(budget * bud["face_cap_mult"])

    # ---- coarse raster: whole town, levels 0-2 -----------------------------------------------------------------
    c0 = max(2 * S.D / cfg["trace"]["grid_n_coarse"], cfg["trace"]["min_cell_m"])
    g0 = Grid(S.cx - S.D, S.cy - S.D, S.cx + S.D, S.cy + S.D, c0)
    ctx0 = Ctx(g0, S)
    tm["ctx0"] = time.perf_counter() - t00
    # the budget: how coarse may level 2 be, how far out may level 3/4 go
    land = ctx0.land
    cell_a = c0 * c0
    n2 = float((cell_a / np.maximum(ctx0.sepmap[2][land] ** 2, 1.0)).sum()) * bud["face_per_sep2"]
    ks = max(1.0, math.sqrt(n2 / max(bud["coarse_share"] * budget, 1.0)))
    S.ks = ks
    if ks > 1.0:
        for L in (1, 2):
            ctx0.sepmap[L] = ctx0.sepmap[L] * ks
    n2e = n2 / (ks * ks)
    cost3 = cell_a / np.maximum(ctx0.sepmap[3][land] ** 2, 1.0) * bud["face_per_sep3"]
    rr_l = ctx0.rr[land]
    order = np.argsort(rr_l, kind="stable")
    cum = np.cumsum(cost3[order])
    remain = max(budget - n2e, 0.1 * budget)
    full = bool(len(cum) == 0 or cum[-1] <= remain)
    if full:
        rd = S.D
    else:
        j = int(np.searchsorted(cum, remain))
        rd = float(np.clip(rr_l[order][min(j, len(order) - 1)], bud["min_detail_r_frac"] * S.D, S.D))

    # ---- explicit skeleton -------------------------------------------------------------------------------------
    lines = _explicit(S, roads, gates, bridges, ring, rn)
    rail, rail_par = None, 0
    era_i = ["stone_nomad", "neolithic", "ancient", "medieval", "gunpowder", "industrial", "modern", "space_local", "interstellar", "post_collapse"].index(era) if era in cfg["era_group"] else 0
    if era_i >= 5 and pop >= cfg["rail"]["min_pop"]:
        rail, rail_par = _rail(S, lines, rn)
        if rail:
            lines += rail
    lines += _bank_lines(S)
    tm["explicit"] = time.perf_counter() - t00

    # ---- tracing: level 1 and 2 on the coarse raster ----------------------------------------------------------
    tr0 = Tracer(ctx0, S, g("trace0"))
    tr0.stamp(lines)
    ctx0.field(None)
    has1 = any("1" in r["sep"] for r in S.recs)
    if has1:
        tr0.run_level(1, ctx0.disc, lines)
    if has1 or any(r["w"].get("ribbon") for r in S.recs):
        art = rasterize_art(ctx0, lines, 450.0, 1)
        ctx0.field(art)
    for p, rec in enumerate(S.recs):
        if "2" in rec["sep"]:
            tr0.run_level(2, ctx0.ph == p, lines)
    tm["l12"] = time.perf_counter() - t00
    base_lines = list(lines)

    def detail(rd_):
        """level 3 inside the detail disc (a finer raster when the coarse one cannot resolve it) -> new lines"""
        ln3 = []
        sel = ctx0.land & (ctx0.rr <= rd_)
        sepmin = float(np.min(ctx0.sepmap[3][sel])) if sel.any() else 50.0
        c1 = max(cfg["trace"]["fine_cell_frac"] * sepmin, cfg["trace"]["min_cell_m"])
        ribbon = any(r["w"].get("ribbon") for r in S.recs)
        if c0 <= c1 * 1.15:
            ctx = ctx0
            tr3 = Tracer(ctx0, S, g("trace3"))
        else:
            c1 = max(c1, 2 * rd_ / cfg["trace"]["grid_n_fine"])
            ctx = Ctx(Grid(S.cx - rd_, S.cy - rd_, S.cx + rd_, S.cy + rd_, c1), S)
            tr3 = Tracer(ctx, S, g("trace3f"))
        tr3.stamp(base_lines)
        ctx.field(rasterize_art(ctx, base_lines, 450.0, 1) if (ribbon or has1) else None)
        inside = ctx.rr <= rd_
        for p, rec in enumerate(S.recs):
            if "3" in rec["sep"]:
                tr3.run_level(3, (ctx.ph == p) & inside, ln3)
        return ln3

    def tidy(ls):
        out = []
        for ln in ls:
            p = ln["pts"]
            if len(p) < 2:
                continue
            tol = 1.0 if ln["lv"] >= 2 else 1.5
            if len(p) > 6 and math.hypot(p[0][0] - p[-1][0], p[0][1] - p[-1][1]) < 1e-6:
                m = len(p) // 2
                a = dp_simplify(p[:m + 1], tol)
                b = dp_simplify(p[m:], tol)
                ln["pts"] = [p[i] for i in a] + [p[m + i] for i in b[1:]]
            else:
                idx = dp_simplify(p, tol)
                ln["pts"] = [p[i] for i in idx]
            if polyline_len(ln["pts"]) < 6:
                continue
            out.append(ln)
        return out

    sepmed = {L: float(np.median(ctx0.sepmap[L][ctx0.land])) if ctx0.land.any() else 100.0 for L in (1, 2, 3)}
    snap = {int(L): f * sepmed[int(L)] for L, f in cfg["graph"]["snap_frac"].items()}
    S.face_max = cfg["block"]["max_area_frac"] * math.pi * S.D * S.D
    tries = 0
    while True:
        l3 = detail(rd)
        allines = tidy(base_lines + l3)
        tm["l3"] = time.perf_counter() - t00
        nn, edges = build_graph(allines, snap, cfg["graph"]["cell_m"], wet=lambda Q: S.W.sd(Q) < 1.0)
        fedges, removed = prune_dangles(edges)
        tm["graph"] = time.perf_counter() - t00
        faces = extract_faces(nn, fedges) if len(nn) else []
        blocks = _make_blocks(S, nn, fedges, faces)
        if len(blocks) <= cap or tries >= 3 or full and tries >= 1:
            break
        tries += 1
        rd = max(rd * math.sqrt(budget / max(len(blocks), 1)) * 0.92, bud["min_detail_r_frac"] * S.D * 0.5)
        full = False
    tm["faces"] = time.perf_counter() - t00
    al_roads = _alleys(S, blocks, cap, rd)
    blocks = _connect(S, blocks)
    # cul-de-sacs: some short dead-end local streets of the suburb stay
    cul = []
    if removed:
        comp = defaultdict(list)
        parent = {}

        def f(x):
            while parent.setdefault(x, x) != x:
                parent[x] = parent[parent[x]]
                x = parent[x]
            return x

        rem_e = [k for k in sorted(removed) if edges[k][0] == 3 and edges[k][1] == KD["st"]]
        for (u, v) in rem_e:
            parent[f(u)] = f(v)
        # a node that still belongs to the face graph = the junction the spur hangs from
        fnodes = set()
        for (u, v) in fedges:
            fnodes.add(u)
            fnodes.add(v)
        for k in rem_e:
            comp[f(k[0])].append(k)
        cg = g("cul")
        for root in sorted(comp):
            es = comp[root]
            ln = sum(math.hypot(*(nn[a] - nn[b])) for a, b in es)
            joints = {n for e in es for n in e if n in fnodes}
            mid = nn[es[0][0]]
            outside = math.hypot(mid[0] - S.cx, mid[1] - S.cy) > float(S.lim(np.array([mid]))[0])
            if len(joints) == 1 and ln <= cfg["cul"]["max_m"] and outside and cg.random() < cfg["cul"]["share"]:
                for k in es:
                    cul.append(k)
    render = dict(fedges)
    for k in cul:
        render[k] = edges[k]
    for k in removed:
        lv, kd = edges[k]
        if kd in (KD["hwy"], KD["rail"]) and k not in render:
            render[k] = edges[k]
    chains = _chains(nn, render) if len(nn) else []
    out_roads = []
    for lv, kd, ids in chains:
        if kd == KD["bank"]:
            continue
        pts = [(float(nn[i][0]), float(nn[i][1])) for i in ids]
        if len(pts) > 2:
            keep = dp_simplify(pts, 1.0)
            pts = [pts[i] for i in keep]
        out_roads.append({"lv": int(lv), "kind": KD_INV[kd], "pts": pts})
    out_roads += [{"lv": 4, "kind": "st", "pts": r["pts"]} for r in al_roads]
    rail_out = [r["pts"] for r in out_roads if r["kind"] == "rail"]
    out_roads = [r for r in out_roads if r["kind"] != "rail"]
    brs = []
    for r in out_roads:
        if r["kind"] == "bridge":
            m = r["pts"][len(r["pts"]) // 2]
            brs.append({"x": round(m[0], 1), "y": round(m[1], 1), "lv": r["lv"]})

    # ---- stats -------------------------------------------------------------------------------------------------
    st = _stats(S, ctx0, out_roads, blocks, nn, render, rd if not full else S.D, full, ks, budget, tm, t00, rail_out)
    st.update(rd=round(rd, 1), full=bool(full), ks=round(ks, 3), phases=S.nph, recipes=names, rail_parallel_frac=0.0)
    if rail_out:
        st["rail_parallel_frac"] = round(_rail_par(S, rail_out, out_roads), 4)
    return {"roads": out_roads, "faces": [b["poly"] for b in blocks], "blocks": blocks, "rail": rail_out, "bridges": brs, "stats": st}


def _rail_par(S, rail, roads):
    cfg = S.cfg["rail"]
    SEG = _seg_arrays([r["pts"] for r in roads if r["kind"] in ("st", "hwy", "ring") and r["lv"] <= 3], 2.0)
    tot = par = 0
    for rl in rail:
        P = np.array(resample(rl, 14.0))
        if len(P) < 2:
            continue
        inside = np.hypot(P[:, 0] - S.cx, P[:, 1] - S.cy) <= S.D
        par += int(_parallel_flags(P, SEG, cfg["clear_m"], cfg["parallel_cos"])[inside].sum())
        tot += int(inside.sum())
    return par / max(tot, 1)


def _stats(S, ctx, roads, blocks, nn, render, rd, full, ks, budget, tm, t00, rail):
    """what check() needs: road share inside the detailed disc, block lengths, dangling roads, bridge misuse"""
    wd = S.width
    c = ctx.g.c
    disc = ctx.rr <= rd
    area = float((ctx.land & disc).sum()) * c * c
    len_lv = defaultdict(float)
    ra = 0.0
    for r in roads:
        p = np.asarray(r["pts"], float)
        if len(p) < 2 or r["kind"] in ("bridge", "bank"):
            if r["kind"] == "bridge":
                len_lv[r["lv"]] += polyline_len(r["pts"])
            continue
        mid = (p[:-1] + p[1:]) / 2
        L = np.hypot(*(p[1:] - p[:-1]).T)
        ins = np.hypot(mid[:, 0] - S.cx, mid[:, 1] - S.cy) <= rd
        ra += float((L * ins).sum()) * wd[min(r["lv"], 4)]
        len_lv[r["lv"]] += float(L.sum())
    inc = defaultdict(list)
    for (u, v), (lv, kd) in render.items():
        inc[u].append((lv, kd))                                     # a street that ends on a river bank / the rail is joined to it
        inc[v].append((lv, kd))
    dang, dang_at = 0, []
    for n, es in inc.items():
        if len(es) == 1 and es[0][0] <= 2 and es[0][1] not in (KD["hwy"], KD["rail"]):   # a railway may end at the quay, a highway leaves the town
            if math.hypot(nn[n][0] - S.cx, nn[n][1] - S.cy) < S.D * 0.9:
                dang += 1
                dang_at.append((round(float(nn[n][0])), round(float(nn[n][1])), es[0][0], KD_INV[es[0][1]]))
    bad = 0
    bad_at = []
    roads_c = [r for r in roads if r["lv"] >= 3 and r["kind"] == "st" and len(r["pts"]) >= 2]
    cand = [np.asarray(r["pts"], float) for r in roads_c]
    if cand:
        Q = np.vstack([np.vstack([P, (P[:-1] + P[1:]) / 2]) for P in cand])
        own = np.concatenate([np.full(2 * len(P) - 1, i) for i, P in enumerate(cand)])
        lim_ = -2.0 if S.W.river is None else -0.6 * S.W.hw(Q @ S.W.flow)          # across the river = past 60% of its half width (a corner that only grazes the bank is not a crossing)
        wet = S.W.sd(Q) < np.minimum(lim_, -2.0)
        bad = int(len(set(own[wet].tolist())))
        bad_at = [(cand[i][0].round().tolist(), roads_c[i]["lv"]) for i in sorted(set(own[wet].tolist()))[:5]]
    Ls = np.array([b["L"] for b in blocks]) if blocks else np.zeros(0)
    lo, hi = S.cfg["rules"]["block_len"]
    det = np.array([math.hypot(b["c"][0] - S.cx, b["c"][1] - S.cy) <= rd for b in blocks]) if blocks else np.zeros(0, bool)
    sel = Ls[det] if det.any() else Ls
    frac = float(((sel >= lo) & (sel <= hi)).mean()) if len(sel) else 0.0
    return dict(road_share=round(ra / max(area, 1.0), 4), land_area_km2=round(area / 1e6, 4), len_m={int(k): round(v) for k, v in sorted(len_lv.items())},
                n_blocks=len(blocks), n_detail=int(det.sum()) if len(det) else 0, block_len_frac=round(frac, 4),
                block_len_p10=round(float(np.percentile(sel, 10)), 1) if len(sel) else 0.0, block_len_p50=round(float(np.percentile(sel, 50)), 1) if len(sel) else 0.0,
                block_len_p90=round(float(np.percentile(sel, 90)), 1) if len(sel) else 0.0, dangling=int(dang), dangling_at=dang_at[:8], bridge_misuse=int(bad), misuse_at=bad_at,
                n_alleys=int(sum(1 for b in blocks if b.get("alley"))), t={k: round(v, 3) for k, v in tm.items()}, t_total=round(time.perf_counter() - t00, 3))


# ------------------------------------------------------------------------------------------------------------ for Town
def _connect(S, blocks):
    """the street faces must form one town: a stray fragment (< 4 blocks) is dropped, a bigger piece is joined to the nearest block of the main part
    unless water lies between (a bridge joins those)"""
    n = len(blocks)
    comp = [-1] * n
    comps = []
    for s0 in range(n):
        if comp[s0] >= 0:
            continue
        comp[s0] = len(comps)
        st, mem = [s0], [s0]
        while st:
            q = st.pop()
            for j in sorted(blocks[q]["nb"]):
                if comp[j] < 0:
                    comp[j] = len(comps)
                    st.append(j)
                    mem.append(j)
        comps.append(mem)
    if len(comps) <= 1:
        return blocks
    main = max(range(len(comps)), key=lambda k: (len(comps[k]), -k))
    C = np.array([b["c"] for b in blocks])
    for k, mem in enumerate(comps):
        if k == main or len(mem) < 4:
            continue
        others = np.array([i for i in range(n) if comp[i] != k and comp[i] != -2])
        best = None
        for i in mem:
            d = np.hypot(*(C[others] - C[i]).T)
            j = int(np.argmin(d))
            if best is None or d[j] < best[0]:
                best = (float(d[j]), i, int(others[j]))
        _, i, j = best
        pts = np.array([C[i] + (C[j] - C[i]) * t for t in np.linspace(0.05, 0.95, 9)])
        if not (S.W.sd(pts) < 1.0).any():
            blocks[i]["nb"].add(j)
            blocks[j]["nb"].add(i)
    drop = {i for k, mem in enumerate(comps) if k != main and len(mem) < 4 for i in mem}
    if drop:
        new = {i: n_ for n_, i in enumerate([i for i in range(n) if i not in drop])}
        out = []
        for i in range(n):
            if i in drop:
                continue
            b = blocks[i]
            b["nb"] = {new[j] for j in b["nb"] if j in new}
            out.append(b)
        return out
    return blocks


def snap_lattice(bx, by, bw, bh, cfg=None):
    """a synthetic lattice for the blocks (so lanes / runs / adjacency of the grid code keep working): cell = median block size,
    collisions resolved by the nearest free cell (blocks in index order, rings of increasing radius, fixed scan order)"""
    cfg = cfg or params()
    cell = float(max(np.median(0.5 * (np.asarray(bw) + np.asarray(bh))), cfg["lattice"]["min_cell_m"]))
    ix = np.round(np.asarray(bx) / cell).astype(int)
    iy = np.round(np.asarray(by) / cell).astype(int)
    taken = {}
    gx, gy = np.zeros(len(ix), int), np.zeros(len(ix), int)
    for i in range(len(ix)):
        a, b = int(ix[i]), int(iy[i])
        r = 0
        while True:
            hit = None
            for dx in range(-r, r + 1):
                for dy in range(-r, r + 1):
                    if max(abs(dx), abs(dy)) != r:
                        continue
                    if (a + dx, b + dy) not in taken:
                        hit = (a + dx, b + dy)
                        break
                if hit:
                    break
            if hit:
                break
            r += 1
        taken[hit] = i
        gx[i], gy[i] = hit
    return cell, gx - gx.min(), gy - gy.min()
