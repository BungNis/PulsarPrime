"""Space layer: flat 2D positions · star kinds · jump graph · hubs / chokepoints (true bridges) / dead ends / islands ·
faction zones spread along the graph. Deterministic from (seed, params, pack); cached under a caller-given directory
(<campaign>/Cache/cosmos/<seed>/) - delete it any time, it is recomputed. Read-only: nothing here touches a save.

    pack = packs.load_pack("spaceopera")
    g = galaxy.build("seed-4127", 10000, pack, {"range_ly": 7}, cache_dir=".../Cache/cosmos/seed-4127")
    g.system(i)  -> dict with kind / flags / reason codes / owner      g.name(i) -> Thai name (lazy, deterministic)
"""
import heapq
import json
import math
import hashlib
from pathlib import Path

import numpy as np

from . import packs, names, reasons
from .seedrng import nprng, gauss2, h64, rng

VERSION = 6
ARM_FRAC = 0.4          # share of systems that sit in the spiral arms (the rest is a uniform disc: keeps lonely systems rare)
FL_HUB, FL_CHOKE, FL_DEAD, FL_ISLAND, FL_FORBID, FL_BORDER, FL_DISPUTED, FL_CAPITAL = 1, 2, 4, 8, 16, 32, 64, 128
FL_GAP = 256            # island whose nearest neighbour is farther than the jump range
EDGE_BRIDGE, EDGE_CHOKE, EDGE_LINK, EDGE_NARROW, EDGE_LONG = 1, 2, 4, 8, 16
EDGE_FRONTIER = 32      # armband only: a lane with an unexplored (frontier) end - not public (SPACE3D S1)
FLAG_REASON = [(FL_HUB, "geo_hub"), (FL_CHOKE, "geo_choke"), (FL_DEAD, "geo_dead_end"), (FL_ISLAND, "geo_island"),
               (FL_FORBID, "jump_forbidden_near"), (FL_BORDER, "gate_smuggle_border"), (FL_DISPUTED, "civ_border_tie"),
               (FL_CAPITAL, "civ_capital_auto"), (FL_GAP, "gap_jump_too_short")]
DEFAULTS = {"shape": "spiral", "range_ly": None, "max_links": 5, "n_factions": None, "min_sep_ly": 2.0, "choke_min_side": 6,
            "zone_share": 0.85, "bridge_cost": 2.0, "n_pivots": 10, "narrow_share": 0.08, "bw_pivots": 16, "stitch_min": 16, "stitch_reach": 1.7, "deepspace_chance": 0.06}
# SPACE3D S1 (12-19): layout "armband" = the surveyed region is a stretch of a spiral arm (arm frame: x across, z along) + an unexplored
# frontier ring. Its extra params live HERE, not in DEFAULTS, so a disc world's params (and cache key) stay exactly as before.
ARM_VERSION = 1         # part of the cache key of armband worlds only (disc keeps VERSION 6 and its old key)
ARM_DEFAULTS = {"layout": "armband", "frontier_share": 0.28, "cluster_size": 70, "n_sectors": 27, "choke_min": 12, "loop_share": 0.17,
                "lane_k": 8, "hub_min_deg": 4, "arm_sx": 0.6, "arm_sz": 1.45, "arm_deg": 4, "arm_deg_cross": 5}


# ------------------------------------------------------------------------------------------------ positions
def _positions(seed, n, R, shape):
    g = nprng(seed, "galaxy", "pos")
    if shape == "ellipse":
        a, b = gauss2(g, n)
        th = g.random() * math.pi
        x, y = a * 0.42 * R, b * 0.27 * R
        pos = np.stack([x * math.cos(th) - y * math.sin(th), x * math.sin(th) + y * math.cos(th)], 1)
    elif shape == "cluster":
        k = 4 + int(g.random() * 4)
        cen = np.stack([(g.random(k) - .5) * 1.5 * R, (g.random(k) - .5) * 1.2 * R], 1)
        which = np.minimum((g.random(n) ** 1.3 * k).astype(int), k - 1)
        a, b = gauss2(g, n)
        pos = cen[which] + np.stack([a, b], 1) * 0.2 * R
        bg = g.random(n) < 0.12
        r = R * np.sqrt(g.random(n)); t = g.random(n) * 2 * math.pi
        pos[bg] = np.stack([r * np.cos(t), r * np.sin(t)], 1)[bg]
    else:                                              # spiral: arms + a uniform disc + a soft bulge
        arms = 2 + int(g.random() * 3)
        twist = 2.2 + g.random() * 1.2
        kind = g.random(n)
        r = R * np.where(kind < 0.08, 0.28 * g.random(n) ** 0.7, np.sqrt(g.random(n)))
        base = (np.floor(g.random(n) * arms)) * 2 * math.pi / arms
        a, _ = gauss2(g, n)
        th = base + twist * np.log1p(r / R * 5.0) + a * (0.45 + 0.25 * r / R)
        uni = kind > ARM_FRAC
        th = np.where(uni, g.random(n) * 2 * math.pi, th)
        pos = np.stack([r * np.cos(th), r * np.sin(th)], 1)
    pos = pos.astype(np.float64)
    # gentle relaxation so no two systems sit on top of each other
    return pos


def _cell_pairs(pos, cell):
    """all ordered pairs (i, j), i != j, whose cells touch (3x3). Fully vectorised."""
    n = len(pos)
    cx = np.floor((pos[:, 0] - pos[:, 0].min()) / cell).astype(np.int64)
    cy = np.floor((pos[:, 1] - pos[:, 1].min()) / cell).astype(np.int64)
    W = int(cx.max()) + 3
    key = (cy + 1) * W + (cx + 1)
    order = np.argsort(key, kind="stable")
    ks = key[order]
    I, J = [], []
    ar = np.arange(n)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            nk = key + dy * W + dx
            s = np.searchsorted(ks, nk, "left")
            e = np.searchsorted(ks, nk, "right")
            c = e - s
            tot = int(c.sum())
            if not tot:
                continue
            i = np.repeat(ar, c)
            off = np.arange(tot) - np.repeat(np.cumsum(c) - c, c)
            j = order[np.repeat(s, c) + off]
            m = i != j
            I.append(i[m]); J.append(j[m])
    return np.concatenate(I), np.concatenate(J)


def _separate(pos, dmin, rounds=3):
    for _ in range(rounds):
        i, j = _cell_pairs(pos, dmin)
        m = i < j
        i, j = i[m], j[m]
        d = pos[i] - pos[j]
        dist = np.sqrt((d ** 2).sum(1))
        close = dist < dmin
        if not close.any():
            break
        i, j, d, dist = i[close], j[close], d[close], dist[close]
        dist = np.maximum(dist, 1e-6)
        push = (d / dist[:, None]) * ((dmin - dist) / 2)[:, None]
        np.add.at(pos, i, push)
        np.add.at(pos, j, -push)
    return pos


# ------------------------------------------------------------------------------------------------ graph
def _csr(n, edges):
    a = np.concatenate([edges[:, 0], edges[:, 1]])
    b = np.concatenate([edges[:, 1], edges[:, 0]])
    eid = np.concatenate([np.arange(len(edges)), np.arange(len(edges))])
    o = np.argsort(a, kind="stable")
    indptr = np.zeros(n + 1, dtype=np.int64)
    np.add.at(indptr, a + 1, 1)
    np.cumsum(indptr, out=indptr)
    return indptr, b[o].astype(np.int32), eid[o].astype(np.int32)


def _bridges(n, indptr, indices, eids):
    """iterative Tarjan (no recursion): component of every node, bridge edges with the size of the far (child) side.
    Returns comp[n], comp_size[], bridges = [(edge_id, child_side_size, comp)]"""
    ip, ind, eid = indptr.tolist(), indices.tolist(), eids.tolist()
    disc = [-1] * n
    low = [0] * n
    size = [1] * n
    comp = [-1] * n
    pe = [-1] * n
    par = [-1] * n
    ptr = ip[:-1][:]
    comp_size, bridges = [], []
    t = 0
    nc = 0
    for root in range(n):
        if disc[root] != -1:
            continue
        disc[root] = low[root] = t
        t += 1
        comp[root] = nc
        stack = [root]
        while stack:
            u = stack[-1]
            if ptr[u] < ip[u + 1]:
                k = ptr[u]
                ptr[u] = k + 1
                v = ind[k]
                e = eid[k]
                if e == pe[u]:
                    continue
                if disc[v] == -1:
                    disc[v] = low[v] = t
                    t += 1
                    pe[v] = e
                    par[v] = u
                    comp[v] = nc
                    stack.append(v)
                elif disc[v] < low[u]:
                    low[u] = disc[v]
            else:
                stack.pop()
                if stack:
                    p = par[u]
                    size[p] += size[u]
                    if low[u] < low[p]:
                        low[p] = low[u]
                    if low[u] > disc[p]:
                        bridges.append((pe[u], size[u], nc))
        comp_size.append(size[root])
        nc += 1
    return np.array(comp, dtype=np.int32), np.array(comp_size, dtype=np.int64), bridges


def _bfs(n, indptr, indices, src):
    dist = np.full(n, -1, dtype=np.int32)
    dist[src] = 0
    f = np.array([src], dtype=np.int64)
    lvl = 0
    while len(f):
        lvl += 1
        s = indptr[f]
        c = indptr[f + 1] - s
        tot = int(c.sum())
        if not tot:
            break
        idx = np.repeat(s - (np.cumsum(c) - c), c) + np.arange(tot)
        nb = np.unique(indices[idx])
        nb = nb[dist[nb] < 0]
        dist[nb] = lvl
        f = nb.astype(np.int64)
    return dist


def _edge_load(n, edges, indptr, indices, pivots):
    """approximate edge betweenness: for each pivot BFS tree, a tree edge carries its child's subtree size"""
    score = np.zeros(len(edges))
    a, b = edges[:, 0], edges[:, 1]
    for s in pivots:
        dist = _bfs(n, indptr, indices, int(s))
        da, db = dist[a], dist[b]
        m1 = (da >= 0) & (db == da + 1)
        m2 = (db >= 0) & (da == db + 1)
        child = np.concatenate([b[m1], a[m2]])
        par = np.concatenate([a[m1], b[m2]])
        eix = np.concatenate([np.where(m1)[0], np.where(m2)[0]])
        _, first = np.unique(child, return_index=True)
        child, par, eix = child[first], par[first], eix[first]
        size = np.ones(n)
        dc = dist[child]
        o = np.argsort(-dc, kind="stable")
        child, par, eix, dc = child[o], par[o], eix[o], dc[o]
        bounds = np.searchsorted(-dc, np.unique(-dc), side="left").tolist() + [len(dc)]
        for k in range(len(bounds) - 1):          # deepest level first
            sl = slice(bounds[k], bounds[k + 1])
            np.add.at(size, par[sl], size[child[sl]])
        score[eix] += size[child]
    return score / max(len(pivots), 1)


def _dijkstra(n, indptr, indices, eids, elen_cost, src):
    ip, ind, eid, cost = indptr.tolist(), indices.tolist(), eids.tolist(), elen_cost.tolist()
    INF = float("inf")
    d = [INF] * n
    d[src] = 0.0
    h = [(0.0, src)]
    pop, push = heapq.heappop, heapq.heappush
    while h:
        du, u = pop(h)
        if du > d[u]:
            continue
        for k in range(ip[u], ip[u + 1]):
            v = ind[k]
            nd = du + cost[eid[k]]
            if nd < d[v]:
                d[v] = nd
                push(h, (nd, v))
    return np.array(d)


def _snap_pockets(n, indptr, indices, eids, edges, eflag, owner, caps, comp_size, p, cap_nodes=3000):
    """borders fall at chokepoints where possible: a small pocket behind a choke edge whose systems are split between
    factions goes entirely to its majority faction (so the frontier runs along the choke edge, not through the pocket)."""
    ip, ind, eid = indptr.tolist(), indices.tolist(), eids.tolist()
    capset = set(caps)
    for e in np.where((eflag & EDGE_CHOKE) > 0)[0].tolist():
        for start in (int(edges[e][0]), int(edges[e][1])):
            seen = {start}
            stack = [start]
            ok = True
            while stack and ok:
                u = stack.pop()
                for k in range(ip[u], ip[u + 1]):
                    if eid[k] == e:
                        continue
                    v = ind[k]
                    if v not in seen:
                        seen.add(v)
                        stack.append(v)
                        if len(seen) > cap_nodes:
                            ok = False
                            break
            if not ok or capset & seen:
                continue
            idx = np.fromiter(seen, dtype=np.int64)
            ow = owner[idx]
            vals = ow[ow >= 0]
            if len(np.unique(vals)) > 1:
                owner[idx[ow >= 0]] = np.bincount(vals).argmax()


def _snap_cells(n, edges, eflag, owner, caps, inmain, cap_frac=0.12):
    """narrow cuts: remove the narrow / choke edges -> cells. A small cell without a capital whose systems are split
    between factions goes wholly to its majority faction, so frontiers run along narrow edges instead of through cells."""
    cut = (eflag & (EDGE_CHOKE | EDGE_NARROW | EDGE_BRIDGE)) > 0
    keep = edges[~cut]
    ip, ind, ei = _csr(n, keep)
    comp, csize, _ = _bridges(n, ip, ind, ei)
    limit = cap_frac * int(inmain.sum())
    capcount = {}
    for k, c in enumerate(caps):
        capcount.setdefault(int(comp[c]), []).append(k)
    order = np.argsort(comp, kind="stable")
    bounds = np.searchsorted(comp[order], np.arange(len(csize) + 1))
    for c in range(len(csize)):
        if csize[c] < 2:
            continue
        idx = order[bounds[c]:bounds[c + 1]]
        ow = owner[idx]
        v = ow[ow >= 0]
        if len(v) == 0 or len(np.unique(v)) < 2:
            continue
        cs = capcount.get(c, [])
        if len(cs) > 1:
            continue                                  # a cell holding several capitals keeps its Voronoi split
        if len(cs) == 1:
            if csize[c] > limit:
                continue
            owner[idx[ow >= 0]] = cs[0]
        elif csize[c] <= limit:
            owner[idx[ow >= 0]] = np.bincount(v).argmax()


def _refine_cut(n, edges, eflag, load_norm, indptr, indices, eids, owner, caps, sweeps=8):
    """move frontier systems to the neighbouring faction when that lowers the weighted cut length; cutting a narrow /
    choke edge is cheap, cutting a well-connected edge is dear, so borders drift onto the narrow places"""
    w = np.where((eflag & (EDGE_CHOKE | EDGE_NARROW | EDGE_BRIDGE)) > 0, 0.05, 1.0 - 0.8 * np.minimum(load_norm * 4, 1.0)).tolist()
    ip, ind, eid = indptr.tolist(), indices.tolist(), eids.tolist()
    ow = owner.tolist()
    capset = set(caps)
    for _ in range(sweeps):
        moved = 0
        front = [i for i in np.where(np.isin(owner, np.arange(len(caps))))[0].tolist()
                 if any(ow[ind[k]] != ow[i] and ow[ind[k]] >= 0 for k in range(ip[i], ip[i + 1]))]
        for i in front:
            if i in capset:
                continue
            a = ow[i]
            acc = {}
            for k in range(ip[i], ip[i + 1]):
                o = ow[ind[k]]
                acc[o] = acc.get(o, 0.0) + w[eid[k]]
            best, gain = a, 0.0
            for b, wb in acc.items():
                if b != a and b >= 0:
                    g = wb - acc.get(a, 0.0)          # edges to b become uncut, edges to a become cut
                    if g > gain + 1e-9:
                        best, gain = b, g
            if best != a:
                ow[i] = best
                moved += 1
        if not moved:
            break
    owner[:] = np.array(ow, dtype=owner.dtype)


def _repair_zones(n, indptr, indices, owner, caps):
    """every zone must be one piece joined to its capital: pieces cut off by the refinement join the neighbouring zone"""
    ip, ind = indptr.tolist(), indices.tolist()
    ow = owner.tolist()
    for _ in range(4):
        reached = [False] * n
        for k, c in enumerate(caps):
            reached[c] = True
            st = [c]
            while st:
                u = st.pop()
                for q in range(ip[u], ip[u + 1]):
                    v = ind[q]
                    if not reached[v] and ow[v] == k:
                        reached[v] = True
                        st.append(v)
        lost = [i for i in range(n) if ow[i] >= 0 and not reached[i]]
        if not lost:
            break
        for i in lost:
            ow[i] = -1
        changed = True
        while changed:                                   # lost systems are taken by an adjacent reached zone
            changed = False
            for i in lost:
                if ow[i] == -1:
                    cnt = {}
                    for q in range(ip[i], ip[i + 1]):
                        v = ind[q]
                        if ow[v] >= 0 and reached[v]:
                            cnt[ow[v]] = cnt.get(ow[v], 0) + 1
                    if cnt:
                        ow[i] = max(cnt, key=cnt.get)
                        reached[i] = True
                        changed = True
    owner[:] = np.array(ow, dtype=owner.dtype)


# ------------------------------------------------------------------------------------------------ galaxy object
class Galaxy:
    """result container; every array is indexed by system id 0..n-1"""
    ARRAYS = ["pos", "star", "mult", "feat", "odd", "edges", "elen", "eflag", "comp", "flags", "owner", "cost", "hub", "deg"]
    # armband only (explored 1/0 · cluster id · sector id, -1 on the frontier). A disc galaxy has none of them (attribute None) and its
    # cache file stays exactly as before; every consumer must treat None as "all explored".
    OPT_ARRAYS = ["explored", "clu", "sec"]

    def __init__(self, seed, n, pack_id, meta, **arrs):
        self.seed, self.n, self.pack_id, self.meta = seed, n, pack_id, meta
        for k in self.ARRAYS:
            setattr(self, k, arrs[k])
        for k in self.OPT_ARRAYS:
            setattr(self, k, arrs.get(k))
        self._pack = None

    def explored_mask(self):
        """bool[n]: systems the civilised region has surveyed (a disc galaxy: all of them)"""
        return np.ones(self.n, bool) if self.explored is None else self.explored > 0

    def n_surveyed(self) -> int:
        return int(self.n if self.explored is None else (self.explored > 0).sum())

    # --- read helpers
    def kind_ids(self, which):
        return self.meta["kinds"][which]

    def kind_of(self, i, which="star"):
        j = int(getattr(self, which)[i])
        return None if j < 0 else self.meta["kinds"][which][j]

    def reasons_of(self, i):
        f = int(self.flags[i])
        return [c for bit, c in FLAG_REASON if f & bit]

    def name(self, i):
        o = int(self.owner[i])
        sets = self.meta["name_sets"]
        return names.make(self.seed, f"sys{i}", sets[o] if 0 <= o < len(sets) - 1 else sets[-1])

    def faction_name(self, f):
        return "เขต" + names.make(self.seed, f"faction{f}", self.meta["name_sets"][f])

    def system(self, i):
        pack = self._pack or packs.load_pack(self.pack_id)
        kinds = pack["catalog_kinds"]
        sk = self.kind_of(i, "star")
        return {"id": i, "pos": [float(self.pos[i][0]), float(self.pos[i][1])], "star": sk, "star_th": kinds[sk]["th"] if sk else None,
                "multiplicity": self.kind_of(i, "mult"), "feature": self.kind_of(i, "feat"), "oddity": self.kind_of(i, "odd"),
                "degree": int(self.deg[i]), "owner": int(self.owner[i]), "reasons": self.reasons_of(i), "name": self.name(i)} | \
            ({} if self.explored is None else {"explored": bool(self.explored[i]), "cluster": int(self.clu[i]), "sector": int(self.sec[i])})

    def main_comp(self):
        return int(self.meta["main_comp"])

    def adjacency(self):
        return _csr(self.n, self.edges)

    def stats(self):
        mc = self.comp == self.main_comp()
        return {"n": self.n, "edges": int(len(self.edges)), "components": int(self.comp.max()) + 1, "main_size": int(mc.sum()),
                "hubs": int(((self.flags & FL_HUB) > 0).sum()), "choke_systems": int(((self.flags & FL_CHOKE) > 0).sum()),
                "bridges": int(((self.eflag & EDGE_BRIDGE) > 0).sum()), "choke_edges": int(((self.eflag & EDGE_CHOKE) > 0).sum()),
                "dead_ends": int(((self.flags & FL_DEAD) > 0).sum()), "islands": int(((self.flags & FL_ISLAND) > 0).sum()),
                "border_edges": self.meta["border_edges"], "border_edges_at_bridge": self.meta["border_edges_at_bridge"], "border_edges_at_narrow": self.meta["border_edges_at_narrow"],
                "narrow_edges": int(((self.eflag & EDGE_NARROW) > 0).sum()),
                "factions": self.meta["n_factions"], "range_ly": self.meta["range_ly"], "radius_ly": self.meta["radius_ly"]}

    def reason_codes_used(self):
        return sorted({c for _, c in FLAG_REASON})


# ------------------------------------------------------------------------------------------------ build
def _params(pack, params):
    p = dict(DEFAULTS)
    params = dict(params or {})
    lay = params.pop("layout", None)          # absent / "disc" / unknown = the old generator: `layout` never enters p (same key, same meta)
    p.update(params)
    if lay == "armband":
        for k, v in ARM_DEFAULTS.items():
            p.setdefault(k, v)
        p["layout"] = "armband"
    else:
        for k in ARM_DEFAULTS:                  # armband-only knobs mean nothing to a disc world: they must not move its key
            p.pop(k, None)
    if p["range_ly"] is None:
        p["range_ly"] = pack["tables"]["travel"].get("hop_graph_ly") or pack["tables"]["travel"]["jump_range_ly"]["default"]
    if p["n_factions"] is None:
        p["n_factions"] = pack["ratios"].get("faction_count_default", 3)
    return p


def cache_key(seed, n, pack, params) -> str:
    p = _params(pack, params)
    d = {"v": VERSION, "seed": str(seed), "n": n, "p": p, "pack": packs.signature(pack)}
    if p.get("layout") == "armband":
        d["arm"] = ARM_VERSION                # armband worlds only: a separate version, the disc key above is untouched
    raw = json.dumps(d, sort_keys=True)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def build(seed, n, pack, params=None, cache_dir=None) -> Galaxy:
    p = _params(pack, params)
    cp = None
    if cache_dir:
        cp = Path(cache_dir) / f"galaxy_{cache_key(seed, n, pack, params)}.npz"
        if cp.exists():
            try:
                return _load(cp, seed, n, pack)
            except Exception:
                cp.unlink(missing_ok=True)           # damaged cache: just recompute
    g = _generate_armband(seed, n, pack, p) if p.get("layout") == "armband" else _generate(seed, n, pack, p)
    if cp:
        cp.parent.mkdir(parents=True, exist_ok=True)
        _save(cp, g)
    g._pack = pack
    return g


def _save(path, g):
    arrs = {k: getattr(g, k) for k in Galaxy.ARRAYS}
    arrs.update({k: getattr(g, k) for k in Galaxy.OPT_ARRAYS if getattr(g, k) is not None})
    arrs["meta"] = np.array(json.dumps(g.meta, ensure_ascii=False))
    arrs["info"] = np.array(json.dumps({"seed": str(g.seed), "n": g.n, "pack": g.pack_id}))
    tmp = Path(str(path) + ".tmp.npz")
    np.savez(tmp, **arrs)
    tmp.replace(path)


def _load(path, seed, n, pack):
    z = np.load(path, allow_pickle=False)
    meta = json.loads(str(z["meta"]))
    arrs = {k: z[k] for k in Galaxy.ARRAYS}
    arrs.update({k: z[k] for k in Galaxy.OPT_ARRAYS if k in z.files})
    g = Galaxy(seed, len(arrs["pos"]), pack["id"], meta, **arrs)          # armband: n in the key = surveyed, the galaxy holds surveyed + frontier
    g._pack = pack
    return g


def _pick(u, probs):
    c = np.cumsum(probs)
    c[-1] = 1.0 + 1e-9
    return np.searchsorted(c, u, side="right")


def _draw_kinds(seed, n, pack, p):
    """per-system star / multiplicity / deep-space feature / oddity (vectorised draws from the pack's group probabilities) + the jump-range
    multiplier and the forbidden flag. Shared by the disc and the armband generator: the same draws for the same (seed, n)."""
    kinds = pack["catalog_kinds"]
    # ---- kinds (vectorised draws from per-group probabilities, realism / strangeness already applied)
    g = nprng(seed, "galaxy", "kinds")
    K = {}
    sel = {}
    for grp in ("stellar_phase", "star_main", "evolved_giant_kinds", "remnant_kinds", "multiplicity", "deepspace_feature", "oddity"):
        ids, pr = packs.group_probs(pack, grp)
        K[grp] = ids
        sel[grp] = np.array(pr)
    ph_u, st_u, mu_u, ft_u, fc_u, od_u, oc_u = (g.random(n) for _ in range(7))
    phase = _pick(ph_u, sel["stellar_phase"])
    star_name = []
    star_idx = np.empty(n, dtype=np.int16)
    all_star = K["star_main"] + K["evolved_giant_kinds"] + K["remnant_kinds"]
    off = {0: 0, 1: len(K["star_main"]), 2: len(K["star_main"]) + len(K["evolved_giant_kinds"])}
    for ph, grp in ((0, "star_main"), (1, "evolved_giant_kinds"), (2, "remnant_kinds")):
        m = phase == ph
        star_idx[m] = _pick(st_u[m], sel[grp]) + off[ph]
    mult_idx = _pick(mu_u, sel["multiplicity"]).astype(np.int8)
    smult = packs.strangeness_mult(pack)
    feat_idx = np.full(n, -1, dtype=np.int16)
    fm = fc_u < p["deepspace_chance"]
    feat_idx[fm] = _pick(ft_u[fm], sel["deepspace_feature"])
    odd_chance = pack["tables"]["oddities"].get("chance_per_system", 0.04) * smult
    odd_idx = np.full(n, -1, dtype=np.int16)
    om = oc_u < odd_chance
    odd_idx[om] = _pick(od_u[om], sel["oddity"])
    # ---- jump range multiplier per system (min of its objects) · forbidden = cannot be entered
    def rm(ids):
        return np.array([kinds[k]["jump"]["range_mult"] for k in ids] + [1.0])
    def mode_forbid(ids):
        return np.array([kinds[k]["jump"]["mode"] == "forbidden" for k in ids] + [False])
    rmult = np.minimum(rm(all_star)[star_idx], rm(K["deepspace_feature"])[feat_idx])      # -1 index -> the appended 1.0
    forbid = mode_forbid(all_star)[star_idx] | mode_forbid(K["deepspace_feature"])[feat_idx]
    rmult = np.where(forbid, 0.0, rmult)
    return K, all_star, star_idx, mult_idx, feat_idx, odd_idx, rmult, forbid


def _hubs_and_zones(seed, n, p, edges, elen, eflag, indptr, indices, eids, deg, flags, comp, comp_size, main, forbid):
    """hubs (degree + closeness) · faction capitals · zones along the graph · borders. Shared by the disc and the armband generator (which
    runs it on the surveyed sub-graph). Writes flags / eflag in place. -> hub, owner, best (zone cost), caps, weights, be (border edges), nf"""
    inmain = comp == main
    # ---- hubs: degree + closeness (hops to a few pivots)
    gp = nprng(seed, "galaxy", "pivots")
    mn = np.where(inmain & ~forbid)[0]
    piv = mn[(gp.random(min(p["n_pivots"], len(mn))) * len(mn)).astype(int)]
    dsum = np.zeros(n)
    for s in piv:
        dist = _bfs(n, indptr, indices, int(s))
        dsum += np.where(dist < 0, 0, dist)
    close = np.where(inmain, dsum / max(len(piv), 1), np.nan)
    cmin, cmax = np.nanmin(close[mn]), np.nanmax(close[mn])
    cnorm = np.where(inmain, 1 - (close - cmin) / max(cmax - cmin, 1e-9), 0)
    hub = (deg / max(int(deg.max()), 1) + 0.5 * cnorm).astype(np.float32)
    hq = np.quantile(hub[inmain], 0.97)
    flags[(deg >= p.get("hub_min_deg", 6)) & inmain & (hub >= hq)] |= FL_HUB      # armband caps lane degree at 5, so it asks for 4
    # ---- factions: capitals at hubs spread by hop distance; zones by influence cost along the graph
    nf = int(p["n_factions"])
    ep = mn[(nprng(seed, "galaxy", "bwpivots").random(min(p["bw_pivots"], len(mn))) * len(mn)).astype(int)]
    load = _edge_load(n, edges, indptr, indices, ep)
    mainedge = inmain[edges[:, 0]]
    thr_n = np.quantile(load[mainedge], 1 - p["narrow_share"]) if mainedge.any() else np.inf
    narrow = mainedge & (load >= thr_n) & (load > 3.0 * np.median(load[mainedge]))
    eflag[narrow] |= EDGE_NARROW
    lnorm = load / max(load.max(), 1e-9)
    narrow_all = ((eflag & (EDGE_CHOKE | EDGE_NARROW)) > 0)
    cost_edge = (elen * (1.0 + p["bridge_cost"] * np.where(narrow_all, 1.0, lnorm))).astype(np.float64)
    caps = []
    cand = np.where(inmain & ~forbid & (deg >= 3))[0]
    if len(cand) == 0:
        cand = mn
    cand = cand[hub[cand] >= np.quantile(hub[cand], 0.8)]          # capitals sit on big hubs ...
    hn = hub[cand]
    mind = None
    for k in range(nf):
        if k == 0:
            c = cand[int(np.argmax(hn))]
        else:
            score = (mind[cand] / max(mind[cand].max(), 1)) + 0.15 * (hn / max(hn.max(), 1e-9))
            c = cand[int(np.argmax(score))]
        caps.append(int(c))
        db = _bfs(n, indptr, indices, int(c)).astype(np.float64)
        db[db < 0] = 1e9
        mind = db if mind is None else np.minimum(mind, db)
    wr = nprng(seed, "galaxy", "faction_weights")
    weights = 0.8 + 0.4 * wr.random(nf)
    raw = np.stack([_dijkstra(n, indptr, indices, eids, cost_edge, c) for c in caps])
    target = weights / weights.sum()                       # intended share of space per faction (jittered around equal)
    strength = np.ones(nf)
    best_s, best_err = strength.copy(), 9.0
    for it in range(60):                                   # balance influence strength (damped; keep the best try - zones can flip wholesale)
        a = np.argmin(raw / strength[:, None], 0)
        share = np.bincount(a[inmain], minlength=nf) / max(int(inmain.sum()), 1)
        err = float(np.abs(share - target).sum())
        if err < best_err:
            best_s, best_err = strength.copy(), err
        if err < 0.06:
            break
        strength = strength * np.clip(target / np.maximum(share, 1e-3), 0.5, 2.0) ** (0.6 / (1 + it / 6.0))
    strength = best_s
    costs = raw / strength[:, None]
    owner = np.argmin(costs, 0).astype(np.int8)
    best = costs.min(0)
    srt = np.sort(costs, 0)
    second = srt[1] if nf > 1 else np.full(n, np.inf)
    reach = np.quantile(best[inmain & np.isfinite(best)], p["zone_share"])
    owner[(best > reach) | ~np.isfinite(best) | ~inmain | forbid] = -1
    _snap_pockets(n, indptr, indices, eids, edges, eflag, owner, caps, comp_size, p)
    _snap_cells(n, edges, eflag, owner, caps, inmain)
    _refine_cut(n, edges, eflag, lnorm, indptr, indices, eids, owner, caps)
    _repair_zones(n, indptr, indices, owner, caps)
    disputed = (owner >= 0) & (second < best * 1.03)
    flags[disputed] |= FL_DISPUTED
    for c in caps:
        flags[c] |= FL_CAPITAL
    oa, ob = owner[edges[:, 0]], owner[edges[:, 1]]
    be = (oa != ob) & (oa >= 0) & (ob >= 0)
    flags[edges[be].ravel()] |= FL_BORDER
    return hub, owner, best, caps, weights, be, nf


def _generate(seed, n, pack, p) -> Galaxy:
    kinds = pack["catalog_kinds"]
    area = pack["ratios"]["area_per_system_ly2"]
    R = math.sqrt(n * area / math.pi)
    pos = _positions(seed, n, R, p["shape"])
    pos = _separate(pos, p["min_sep_ly"])
    K, all_star, star_idx, mult_idx, feat_idx, odd_idx, rmult, forbid = _draw_kinds(seed, n, pack, p)
    # ---- jump graph: pairs within range, then each system keeps its max_links nearest (union of both sides)
    rng_ly = float(p["range_ly"])
    i, j = _cell_pairs(pos, rng_ly * 1.0)
    d = np.sqrt(((pos[i] - pos[j]) ** 2).sum(1))
    ok = d <= rng_ly * np.minimum(rmult[i], rmult[j]) + 1e-9
    i, j, d = i[ok], j[ok], d[ok]
    o = np.lexsort((d, i))
    i, j, d = i[o], j[o], d[o]
    first = np.searchsorted(i, i, side="left")
    rank = np.arange(len(i)) - first
    keep = rank < p["max_links"]
    a, b = np.minimum(i[keep], j[keep]), np.maximum(i[keep], j[keep])
    code = np.unique(a.astype(np.int64) * n + b)
    edges = np.stack([code // n, code % n], 1).astype(np.int32)
    eflag = np.zeros(len(edges), dtype=np.uint8)
    # fixed shortcuts: wormhole gates pair up (nearest two get linked far apart is by design: first with last, ...)
    wh = [k for k, kid in enumerate(K["deepspace_feature"]) if kinds[kid]["jump"]["mode"] == "link"]
    if wh:
        gates = np.where(np.isin(feat_idx, wh))[0]
        if len(gates) >= 2:
            gates = gates[np.argsort(pos[gates][:, 0])]
            extra = [(min(int(gates[k]), int(gates[-1 - k])), max(int(gates[k]), int(gates[-1 - k]))) for k in range(len(gates) // 2)]
            extra = np.array(extra, dtype=np.int32)
            have = set(map(tuple, edges.tolist()))
            extra = np.array([e for e in extra.tolist() if tuple(e) not in have], dtype=np.int32).reshape(-1, 2)
            if len(extra):
                edges = np.concatenate([edges, extra])
                eflag = np.concatenate([eflag, np.full(len(extra), EDGE_LINK, dtype=np.uint8)])
    # long lanes: a sizeable pocket cut off only by a slightly-too-wide gap gets one long lane (a natural chokepoint)
    stitch = np.zeros(0, dtype=np.int64)
    for _round in range(3):
        ip0, ind0, ei0 = _csr(n, edges)
        comp0, csz0, _ = _bridges(n, ip0, ind0, ei0)
        main0 = int(np.argmax(csz0))
        big = (csz0 >= p["stitch_min"]) & (np.arange(len(csz0)) != main0)
        if not big.any():
            break
        ii, jj = _cell_pairs(pos, rng_ly * p["stitch_reach"])
        dd = np.sqrt(((pos[ii] - pos[jj]) ** 2).sum(1))
        m = big[comp0[ii]] & (comp0[ii] != comp0[jj]) & (dd <= rng_ly * p["stitch_reach"]) & (rmult[ii] > 0) & (rmult[jj] > 0)
        ii, jj, dd = ii[m], jj[m], dd[m]
        if not len(ii):
            break
        o = np.lexsort((dd, comp0[ii]))
        ii, jj, dd = ii[o], jj[o], dd[o]
        _, first = np.unique(comp0[ii], return_index=True)
        a2, b2 = np.minimum(ii[first], jj[first]), np.maximum(ii[first], jj[first])
        new = np.unique(a2.astype(np.int64) * n + b2)
        have = set((edges[:, 0].astype(np.int64) * n + edges[:, 1]).tolist())
        new = np.array([c for c in new.tolist() if c not in have], dtype=np.int64)
        if not len(new):
            break
        add = np.stack([new // n, new % n], 1).astype(np.int32)
        edges = np.concatenate([edges, add])
        eflag = np.concatenate([eflag, np.full(len(add), EDGE_LONG, dtype=np.uint8)])
    elen = np.sqrt(((pos[edges[:, 0]] - pos[edges[:, 1]]) ** 2).sum(1)).astype(np.float32)
    indptr, indices, eids = _csr(n, edges)
    deg = np.diff(indptr).astype(np.int16)
    # ---- components, bridges (true bridges), chokepoints, dead ends, islands
    comp, comp_size, bridges = _bridges(n, indptr, indices, eids)
    main = int(np.argmax(comp_size))
    flags = np.zeros(n, dtype=np.uint16)
    for e, side, c in bridges:
        eflag[e] |= EDGE_BRIDGE
        if min(side, comp_size[c] - side) >= p["choke_min_side"]:
            eflag[e] |= EDGE_CHOKE
            flags[edges[e]] |= FL_CHOKE
    inmain = comp == main
    flags[(deg == 1) & inmain] |= FL_DEAD
    flags[~inmain] |= FL_ISLAND
    flags[forbid] |= FL_FORBID | FL_ISLAND
    # nearest-neighbour farther than the range -> the gap is the reason (else: cut off by a forbidden / odd neighbour)
    isl = np.where(~inmain | forbid)[0]
    if len(isl):
        ii, jj = _cell_pairs(pos, rng_ly * 2)
        near = np.full(n, np.inf)
        dd = np.sqrt(((pos[ii] - pos[jj]) ** 2).sum(1))
        np.minimum.at(near, ii, dd)
        flags[isl[near[isl] > rng_ly]] |= FL_GAP
    hub, owner, best, caps, weights, be, nf = _hubs_and_zones(seed, n, p, edges, elen, eflag, indptr, indices, eids, deg, flags, comp, comp_size, main, forbid)
    # name set per faction (one culture each, chosen by the seed) + one for neutral space
    sets = names.name_sets()
    order = sorted(sets, key=lambda s: h64(seed, "nameset", s))
    name_sets = [order[k % len(order)] for k in range(nf)] + ["frontier_colony"]
    meta = {"kinds": {"star": all_star, "mult": K["multiplicity"], "feat": K["deepspace_feature"], "odd": K["oddity"]},
            "main_comp": main, "caps": caps, "n_factions": nf, "range_ly": rng_ly, "radius_ly": R, "name_sets": name_sets,
            "shape": p["shape"], "weights": [float(w) for w in weights], "params": {k: v for k, v in p.items()},
            "border_edges": int(be.sum()), "border_edges_at_bridge": int((be & ((eflag & EDGE_BRIDGE) > 0)).sum()),
            "border_edges_at_narrow": int((be & ((eflag & (EDGE_BRIDGE | EDGE_NARROW)) > 0)).sum()),
            "pack": pack["id"], "sliders": pack["sliders_now"]}
    out = Galaxy(seed, n, pack["id"], meta, pos=pos.astype(np.float32), star=star_idx, mult=mult_idx, feat=feat_idx, odd=odd_idx,
                 edges=edges, elen=elen, eflag=eflag, comp=comp, flags=flags, owner=owner, cost=best.astype(np.float32),
                 hub=hub, deg=deg)
    out._pack = pack
    return out


# ------------------------------------------------------------------------------------------------ armband layout (SPACE3D S1 · 12-19)
# Logic ported from docs/misc/design/galaxy3d_sample_2026-12-18/gen_v5.py (owner-approved sample). Positions are the flat ARM FRAME:
# x = across the arm, z = along it (the screen bends the band onto a spiral arm); travel distances are measured in this frame.
#   surveyed systems (n in the cache key) = the disc generator's spiral positions stretched into a band · a frontier ring of real but
#   unexplored systems around it · clusters (~70 systems, warped k-means) · lanes = a spanning tree + <=17% loops inside a cluster, clusters
#   meet at 1-2 lanes · sectors = uneven groups of lane-connected clusters · chokepoints = true bridges of the SURVEYED lane graph (wormholes
#   and long lanes do not count) whose smaller side holds >= choke_min systems · zones reuse _hubs_and_zones on the surveyed sub-graph.
ARM_SHAPES = ["spiral2", "spiral4", "barred", "spiral3"]


def _arm_warp(Q, ph):
    x, z = Q[:, 0], Q[:, 1]
    return np.stack([x + 16 * np.sin(z / 47 + ph[0]) + 9 * np.sin((x + z) / 23 + ph[1]) + 5 * np.sin(z / 11 + ph[2]),
                     z + 24 * np.sin(x / 41 + ph[3]) + 12 * np.sin((x - z) / 29 + ph[4]) + 6 * np.sin(x / 13 + ph[5])], 1)


def _arm_frontier(seed, pos_s, n_f, sep, xmax, zmax):
    """unexplored-but-real systems on a ring outside the surveyed ellipse, thinner further out, never closer than `sep` to another"""
    g = nprng(seed, "galaxy", "frontier")
    ax, az = xmax * 1.41, zmax * 1.27                       # outer ellipse: the margin of gen_v5 (70 / 110 ly on its 169 / 407 band)
    got = np.zeros((0, 2))
    for _ in range(14):
        need = n_f - len(got)
        if need <= 0:
            break
        m = max(need * 9, 2000)
        x, z = (g.random(m) * 2 - 1) * ax, (g.random(m) * 2 - 1) * az
        e = (x / ax) ** 2 + (z / az) ** 2
        keep = (e <= 1) & ((x / xmax) ** 2 + (z / zmax) ** 2 > 1.0) & (g.random(m) <= 0.75 - 0.5 * e)
        cand = np.stack([x[keep], z[keep]], 1).astype(np.float32).astype(np.float64)
        if sep > 0 and len(cand):
            nb = len(pos_s) + len(got)
            i, j = _cell_pairs(np.concatenate([pos_s, got, cand]), sep)
            d = np.hypot(*(np.concatenate([pos_s, got, cand])[i] - np.concatenate([pos_s, got, cand])[j]).T)
            hi = np.maximum(i, j)[d < sep]
            dead = np.zeros(len(cand), bool)
            dead[hi[hi >= nb] - nb] = True
            cand = cand[~dead]
        got = np.concatenate([got, cand[:need]])
    return got


def _arm_clusters(seed, pos, expl, size):
    """warped k-means per group (surveyed / frontier never share a cluster) -> cluster id per system, number of clusters"""
    nr = nprng(seed, "galaxy", "armclusters")
    ph = nr.random(12) * 6.28
    QW = _arm_warp(pos, ph)
    clu = np.zeros(len(pos), np.int32)
    tot = 0
    for grp in (1, 0):
        idx = np.nonzero(expl == grp)[0]
        if not len(idx):
            continue
        K = int(min(max(1, round(len(idx) / max(size, 2))), len(idx)))
        P = QW[idx]
        C = P[nr.choice(len(idx), K, replace=False)].copy()
        p2 = (P ** 2).sum(1)[:, None]
        for _ in range(14):
            lab = (p2 - 2 * P @ C.T + (C ** 2).sum(1)[None, :]).argmin(1)
            cnt = np.bincount(lab, minlength=K)
            sx, sz = np.bincount(lab, P[:, 0], K), np.bincount(lab, P[:, 1], K)
            has = cnt > 0
            C[has, 0], C[has, 1] = sx[has] / cnt[has], sz[has] / cnt[has]
        u, lab = np.unique(lab, return_inverse=True)         # drop empty cells: ids stay contiguous
        clu[idx] = lab + tot
        tot += len(u)
    return clu, tot


def _arm_lanes(seed, pos, expl, clu, forbid, p, range_ly):
    """the lane set. -> [(i, j)] (i<j) in the order added, set of lane indexes that are LONG (longer than range * stitch_reach).
    No two lanes cross; in-cluster degree <= arm_deg; every non-forbidden system is joined (surveyed first, on its own)."""
    N = len(pos)
    X, Z = pos[:, 0].tolist(), pos[:, 1].tolist()
    cl, ex, fb = clu.tolist(), expl.tolist(), forbid.tolist()
    rnd = rng(seed, "galaxy", "armband")
    DEG, DEGX = int(p["arm_deg"]), int(p["arm_deg_cross"])
    rmax = float(range_ly) * float(p["stitch_reach"])
    dist = lambda i, j: math.hypot(X[i] - X[j], Z[i] - Z[j])
    # ---- candidate lanes: each system's lane_k nearest neighbours within rmax (forbidden systems have none)
    ii, jj = _cell_pairs(pos, rmax)
    d = np.hypot(pos[ii, 0] - pos[jj, 0], pos[ii, 1] - pos[jj, 1])
    ok = (d <= rmax) & ~forbid[ii] & ~forbid[jj]
    ii, jj, d = ii[ok], jj[ok], d[ok]
    o = np.lexsort((d, ii))
    ii, jj = ii[o], jj[o]
    first = np.searchsorted(ii, ii, side="left")
    keep = (np.arange(len(ii)) - first) < p["lane_k"]
    code = np.unique(np.minimum(ii[keep], jj[keep]).astype(np.int64) * N + np.maximum(ii[keep], jj[keep]))
    ca, cb = code // N, code % N
    o = np.argsort(np.hypot(pos[ca, 0] - pos[cb, 0], pos[ca, 1] - pos[cb, 1]), kind="stable")
    cand = list(zip(ca[o].tolist(), cb[o].tolist()))
    # ---- lanes + the crossing grid (a lane is registered in every cell its bounding box touches: exact for any length)
    CELL = 8.0
    grid, lanes, adj, deg = {}, [], [set() for _ in range(N)], [0] * N
    def cells(i, j):
        x0, x1 = (X[i], X[j]) if X[i] < X[j] else (X[j], X[i])
        z0, z1 = (Z[i], Z[j]) if Z[i] < Z[j] else (Z[j], Z[i])
        return [(cx, cz) for cx in range(int(x0 // CELL), int(x1 // CELL) + 1) for cz in range(int(z0 // CELL), int(z1 // CELL) + 1)]
    def crosses(i, j):
        xi, zi, dx, dz = X[i], Z[i], X[j] - X[i], Z[j] - Z[i]
        seen = set()
        for c in cells(i, j):
            for e in grid.get(c, ()):
                if e in seen:
                    continue
                seen.add(e)
                a, b = lanes[e]
                if a == i or a == j or b == i or b == j:
                    continue
                d1 = dx * (Z[a] - zi) - dz * (X[a] - xi)
                d2 = dx * (Z[b] - zi) - dz * (X[b] - xi)
                if d1 * d2 >= 0:
                    continue
                ex_, ez = X[b] - X[a], Z[b] - Z[a]
                if (ex_ * (zi - Z[a]) - ez * (xi - X[a])) * (ex_ * (Z[j] - Z[a]) - ez * (X[j] - X[a])) < 0:
                    return True
        return False
    def add(i, j):
        a, b = (i, j) if i < j else (j, i)
        lanes.append((a, b))
        adj[a].add(b); adj[b].add(a); deg[a] += 1; deg[b] += 1
        for c in cells(a, b):
            grid.setdefault(c, []).append(len(lanes) - 1)
        return len(lanes) - 1
    par = list(range(N))
    def find(a):
        while par[a] != a:
            par[a] = par[par[a]]
            a = par[a]
        return a
    def nearest_pairs(A, B, top=24):
        A, B = np.asarray(A), np.asarray(B)
        best = []
        step = max(1, 1500000 // max(len(B), 1))
        for s in range(0, len(A), step):
            dm = np.hypot(pos[A[s:s + step], 0][:, None] - pos[B, 0][None, :], pos[A[s:s + step], 1][:, None] - pos[B, 1][None, :]).ravel()
            k = min(top, dm.size)
            for t in np.argpartition(dm, k - 1)[:k].tolist():
                best.append((float(dm[t]), int(A[s + t // len(B)]), int(B[t % len(B)])))
        best.sort()
        return best[:top]
    # 1) a spanning tree inside every cluster (shortest lanes first, degree capped)
    for i, j in cand:
        if cl[i] == cl[j]:
            a, b = find(i), find(j)
            if a != b and deg[i] < DEG and deg[j] < DEG and not crosses(i, j):
                par[a] = b
                add(i, j)
    members = {}
    for i in range(N):
        if not fb[i]:
            members.setdefault(cl[i], []).append(i)
    for k in sorted(members):                                # pieces the capped tree could not join: nearest non-crossing pair, in-cluster
        mem = members[k]
        while True:
            comps = {}
            for i in mem:
                comps.setdefault(find(i), []).append(i)
            if len(comps) <= 1:
                break
            small = min(comps.values(), key=lambda v: (len(v), v[0]))
            ss = set(small)
            pr = nearest_pairs(small, [i for i in mem if i not in ss], 16)
            pick = next((q for q in pr if deg[q[1]] < DEG and deg[q[2]] < DEG and not crosses(q[1], q[2])), None) \
                or next((q for q in pr if not crosses(q[1], q[2])), pr[0])
            par[find(pick[1])] = find(pick[2])
            add(pick[1], pick[2])
    # 2) clusters meet at few lanes: a random spanning tree of clusters (surveyed ones among themselves, frontier ones among themselves)
    cpairs = {}
    for i, j in cand:
        if cl[i] != cl[j]:
            cpairs.setdefault((min(cl[i], cl[j]), max(cl[i], cl[j])), []).append((i, j))
    cgrp = {}
    for i in range(N):
        cgrp[cl[i]] = ex[i]
    def pick_pairs(keys, extra_p):
        keys = sorted(keys)
        rnd.shuffle(keys)
        cp = {}
        def cf(a):
            while cp.get(a, a) != a:
                cp[a] = cp.get(cp[a], cp[a])
                a = cp[a]
            return a
        chosen = []
        for pr in keys:
            a, b = cf(pr[0]), cf(pr[1])
            if a != b:
                cp[a] = b
                chosen.append(pr)
        cs = set(chosen)
        for pr in keys:
            if pr not in cs and len(cpairs[pr]) >= 4 and rnd.random() < extra_p:
                chosen.append(pr)
        return chosen
    surv = [k for k in cpairs if cgrp[k[0]] == 1 and cgrp[k[1]] == 1]
    front = [k for k in cpairs if cgrp[k[0]] == 0 and cgrp[k[1]] == 0]
    mixed = sorted(k for k in cpairs if cgrp[k[0]] != cgrp[k[1]])
    rnd.shuffle(mixed)
    nfc = len({cl[i] for i in range(N) if not ex[i]})
    chosen = pick_pairs(surv, 0.2) + pick_pairs(front, 0.2) + mixed[:max(3, int(math.ceil(0.35 * nfc)))]
    for pr in chosen:
        want = 1 if rnd.random() < 0.7 else 2
        got = []
        for i, j in cpairs[pr]:
            if len(got) >= want:
                break
            if deg[i] >= DEGX or deg[j] >= DEGX or j in adj[i]:
                continue
            if any(min(dist(i, g), dist(j, g)) < 20 for e in got for g in e) or crosses(i, j):
                continue
            add(i, j)
            got.append((i, j))
    # 3) loops, inside clusters only (degree <= arm_deg, no short cycles, no crossing)
    def hops_within(i, j, depth):
        seen, fr = {i}, [i]
        for _ in range(depth):
            nx = []
            for v in fr:
                for w in adj[v]:
                    if w == j:
                        return True
                    if w not in seen:
                        seen.add(w)
                        nx.append(w)
            fr = nx
        return False
    extra, cap = 0, int(float(p["loop_share"]) * N)
    for i, j in cand:
        if extra >= cap:
            break
        if cl[i] != cl[j] or j in adj[i] or deg[i] >= DEG or deg[j] >= DEG:
            continue
        if hops_within(i, j, 5) or crosses(i, j):
            continue
        add(i, j)
        extra += 1
    # 4) joins: the surveyed region must be one piece on its own, then the whole galaxy (frontier pieces hang on somewhere)
    longs = set()
    for scope in (1, 0):
        nodes = [i for i in range(N) if not fb[i] and (ex[i] == 1 or scope == 0)]
        for _ in range(4 * N):
            p2 = list(range(N))
            def f2(a):
                while p2[a] != a:
                    p2[a] = p2[p2[a]]
                    a = p2[a]
                return a
            for a, b in lanes:
                if (scope == 0 or (ex[a] and ex[b])):
                    p2[f2(a)] = f2(b)
            comps = {}
            for i in nodes:
                comps.setdefault(f2(i), []).append(i)
            if len(comps) <= 1:
                break
            small = min(comps.values(), key=lambda v: (len(v), v[0]))
            ss = set(small)
            pr = nearest_pairs(small, [i for i in nodes if i not in ss], 24)
            pick = next((q for q in pr if deg[q[1]] < DEGX and deg[q[2]] < DEGX and not crosses(q[1], q[2])), None) \
                or next((q for q in pr if not crosses(q[1], q[2])), pr[0])
            k = add(pick[1], pick[2])
            if pick[0] > rmax:
                longs.add(k)
    return lanes, longs


def _arm_sectors(seed, pos, clu, n_clu, expl, lanes, ns, forbid):
    """sectors = uneven groups of clusters grown from far-apart seeds over the cluster graph that the real lanes make, so every sector is
    one lane-connected piece. -> sector id per surveyed system (-1 elsewhere), number of sectors"""
    rnd = rng(seed, "galaxy", "armsectors")
    cl = clu
    size = {}
    cent = {}
    for k in range(n_clu):
        m = np.nonzero((cl == k) & (expl > 0))[0]
        if len(m):
            size[k], cent[k] = len(m), pos[m].mean(0)
    cnb = {k: set() for k in size}
    for a, b in lanes:
        ka, kb = int(cl[a]), int(cl[b])
        if ka != kb and ka in size and kb in size:
            cnb[ka].add(kb); cnb[kb].add(ka)
    linked = sorted(k for k in size if cnb[k])
    ns = int(max(1, min(ns, len(linked) or 1)))
    pool = linked or sorted(size)
    seeds = [rnd.choice(pool)]
    while len(seeds) < ns:
        seeds.append(max(pool, key=lambda k: (min(float(np.hypot(*(cent[k] - cent[s]))) for s in seeds) * (0.6 + 0.8 * rnd.random()), -k)))
    total = sum(size.values())
    sec_of = {s: i for i, s in enumerate(seeds)}
    target = [total / ns * (0.55 + rnd.random() * 1.1) for _ in range(ns)]
    fill = [size[s] for s in seeds]
    free = [set(cnb[s]) - set(sec_of) for s in seeds]
    while True:
        open_ = [s for s in range(ns) if free[s]]
        if not open_:
            break
        s = min(open_, key=lambda s: fill[s] / target[s] + rnd.random() * 0.25)
        n = rnd.choice(sorted(free[s]))
        sec_of[n] = s
        fill[s] += size[n]
        for t in range(ns):
            free[t].discard(n)
        free[s] |= {m for m in cnb[n] if m not in sec_of}
    for k in sorted(size):                                   # clusters no lane reaches (e.g. all forbidden): the nearest sector
        if k not in sec_of:
            near = min(sec_of, key=lambda q: float(np.hypot(*(cent[k] - cent[q]))))
            sec_of[k] = sec_of[near]
    lut = np.full(max(n_clu, 1), -1, np.int16)
    for k, s in sec_of.items():
        lut[k] = s
    return np.where(expl > 0, lut[cl], -1).astype(np.int16), ns


def _generate_armband(seed, n_s, pack, p) -> Galaxy:
    kinds = pack["catalog_kinds"]
    area = pack["ratios"]["area_per_system_ly2"]
    R = math.sqrt(n_s * area / math.pi)
    ps = _positions(seed, n_s, R, "spiral")
    ps[:, 0] *= p["arm_sx"]; ps[:, 1] *= p["arm_sz"]                 # the arm frame: a band, long along the arm
    ps = _separate(ps, p["min_sep_ly"]).astype(np.float32).astype(np.float64)
    xmax, zmax = float(np.abs(ps[:, 0]).max()), float(np.abs(ps[:, 1]).max())
    pf = _arm_frontier(seed, ps, int(round(n_s * float(p["frontier_share"]))), float(p["min_sep_ly"]), xmax, zmax)
    n_f = len(pf)
    N = n_s + n_f
    pos = np.concatenate([ps, pf])
    expl = np.concatenate([np.ones(n_s, np.uint8), np.zeros(n_f, np.uint8)])
    K, all_star, star_idx, mult_idx, feat_idx, odd_idx, rmult, forbid = _draw_kinds(seed, N, pack, p)
    rng_ly = float(p["range_ly"])
    clu, n_clu = _arm_clusters(seed, pos, expl, p["cluster_size"])
    lanes, longs = _arm_lanes(seed, pos, expl, clu, forbid, p, rng_ly)
    edges = np.array(lanes, dtype=np.int32).reshape(-1, 2)
    eflag = np.zeros(len(edges), dtype=np.uint8)
    if longs:
        eflag[sorted(longs)] |= EDGE_LONG
    # wormhole gates pair up as in the disc generator (surveyed gates only: the frontier is not on any public map) - no chokepoint, no sector edge
    wh = [k for k, kid in enumerate(K["deepspace_feature"]) if kinds[kid]["jump"]["mode"] == "link"]
    if wh:
        gates = np.where(np.isin(feat_idx, wh) & (expl > 0))[0]
        if len(gates) >= 2:
            gates = gates[np.argsort(pos[gates][:, 0])]
            have = set(map(tuple, edges.tolist()))
            extra = [(min(int(gates[k]), int(gates[-1 - k])), max(int(gates[k]), int(gates[-1 - k]))) for k in range(len(gates) // 2)]
            extra = np.array([e for e in extra if e not in have], dtype=np.int32).reshape(-1, 2)
            if len(extra):
                edges = np.concatenate([edges, extra])
                eflag = np.concatenate([eflag, np.full(len(extra), EDGE_LINK, dtype=np.uint8)])
    eflag[(edges[:, 0] >= n_s) | (edges[:, 1] >= n_s)] |= EDGE_FRONTIER
    elen = np.sqrt(((pos[edges[:, 0]] - pos[edges[:, 1]]) ** 2).sum(1)).astype(np.float32)
    indptr, indices, eids = _csr(N, edges)
    deg = np.diff(indptr).astype(np.int16)
    comp, comp_size, _ = _bridges(N, indptr, indices, eids)
    main = int(np.argmax(comp_size))
    # ---- the surveyed sub-graph: chokepoints (bridges of the public lanes), dead ends, islands, hubs, factions
    sub = np.nonzero((edges[:, 0] < n_s) & (edges[:, 1] < n_s))[0]
    e_s, ef_s, el_s = edges[sub], eflag[sub].copy(), elen[sub]
    ip_s, ind_s, ei_s = _csr(n_s, e_s)
    deg_s = np.diff(ip_s).astype(np.int16)
    comp_s, csz_s, _ = _bridges(n_s, ip_s, ind_s, ei_s)
    main_s = int(np.argmax(csz_s))
    forbid_s = forbid[:n_s]
    pid = np.nonzero((ef_s & (EDGE_LINK | EDGE_LONG)) == 0)[0]
    ip_p, ind_p, ei_p = _csr(n_s, e_s[pid])
    _, csz_p, bridges = _bridges(n_s, ip_p, ind_p, ei_p)
    flags_s = np.zeros(n_s, dtype=np.uint16)
    choke_edges = []
    for e, side, c in bridges:
        le = pid[e]
        ef_s[le] |= EDGE_BRIDGE
        sm = int(min(side, csz_p[c] - side))
        if sm >= p["choke_min"]:
            ef_s[le] |= EDGE_CHOKE
            flags_s[e_s[le]] |= FL_CHOKE
            choke_edges.append([int(e_s[le][0]), int(e_s[le][1]), sm])
    inmain_s = comp_s == main_s
    flags_s[(deg_s == 1) & inmain_s] |= FL_DEAD
    flags_s[~inmain_s] |= FL_ISLAND
    flags_s[forbid_s] |= FL_FORBID | FL_ISLAND
    isl = np.where(~inmain_s | forbid_s)[0]
    if len(isl):
        ii, jj = _cell_pairs(pos[:n_s], rng_ly * 2)
        near = np.full(n_s, np.inf)
        np.minimum.at(near, ii, np.sqrt(((pos[ii] - pos[jj]) ** 2).sum(1)))
        flags_s[isl[near[isl] > rng_ly]] |= FL_GAP
    hub_s, owner_s, best_s, caps, weights, be, nf = _hubs_and_zones(seed, n_s, p, e_s, el_s, ef_s, ip_s, ind_s, ei_s, deg_s, flags_s, comp_s, csz_s, main_s, forbid_s)
    eflag[sub] = ef_s
    flags = np.zeros(N, dtype=np.uint16)
    flags[:n_s] = flags_s
    flags[n_s:][forbid[n_s:]] |= FL_FORBID | FL_ISLAND
    flags[n_s:][comp[n_s:] != main] |= FL_ISLAND
    owner = np.concatenate([owner_s, np.full(n_f, -1, np.int8)])
    cost = np.concatenate([best_s, np.full(n_f, np.inf)]).astype(np.float32)
    hub = np.concatenate([hub_s, np.zeros(n_f, np.float32)])
    # ---- sectors (surveyed clusters only) + their names
    sec, ns = _arm_sectors(seed, pos, clu, n_clu, expl, lanes, p["n_sectors"], forbid)
    sets = names.name_sets()
    order = sorted(sets, key=lambda s: h64(seed, "nameset", s))
    sec_names = []
    for k in range(ns):
        nm = "เซกเตอร์" + names.make(seed, f"sector{k}", order[k % len(order)])
        sec_names.append(nm if nm not in sec_names else f"{nm} {k + 1}")
    name_sets = [order[k % len(order)] for k in range(nf)] + ["frontier_colony"]
    br = nprng(seed, "galaxy", "backdrop")                           # the screen's galaxy picture: this world's own shape (deterministic)
    shape = ARM_SHAPES[int(br.random() * len(ARM_SHAPES))]
    backdrop = {"shape": shape, "arms": {"spiral4": 4, "spiral3": 3}.get(shape, 2), "twist": round(3.2 + br.random() * 1.6, 4),
                "rot0": round(br.random() * 6.283, 4), "bar": 0.32 if shape == "barred" else 0.0}
    meta = {"kinds": {"star": all_star, "mult": K["multiplicity"], "feat": K["deepspace_feature"], "odd": K["oddity"]},
            "main_comp": main, "caps": caps, "n_factions": nf, "range_ly": rng_ly, "radius_ly": float(max(np.abs(pos[:, 0]).max(), np.abs(pos[:, 1]).max())),
            "name_sets": name_sets, "shape": "spiral", "weights": [float(w) for w in weights], "params": {k: v for k, v in p.items()},
            "border_edges": int(be.sum()), "border_edges_at_bridge": int((be & ((ef_s & EDGE_BRIDGE) > 0)).sum()),
            "border_edges_at_narrow": int((be & ((ef_s & (EDGE_BRIDGE | EDGE_NARROW)) > 0)).sum()),
            "pack": pack["id"], "sliders": pack["sliders_now"],
            "layout": "armband", "n_surveyed": int(n_s), "n_frontier": int(n_f), "xmax": xmax, "zmax": zmax, "n_clusters": int(n_clu),
            "sector_names": sec_names, "sector_sizes": [int((sec == k).sum()) for k in range(ns)], "choke_min": int(p["choke_min"]),
            "choke_edges": choke_edges, "backdrop": backdrop}
    out = Galaxy(seed, N, pack["id"], meta, pos=pos.astype(np.float32), star=star_idx, mult=mult_idx, feat=feat_idx, odd=odd_idx,
                 edges=edges, elen=elen, eflag=eflag, comp=comp, flags=flags, owner=owner, cost=cost, hub=hub, deg=deg,
                 explored=expl, clu=clu, sec=np.concatenate([sec[:n_s], np.full(n_f, -1, np.int16)]))
    out._pack = pack
    return out


def reason_codes_all():
    return [c for _, c in FLAG_REASON]
