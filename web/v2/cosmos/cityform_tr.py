"""CITYFORM CF4 (12-19) - transport nodes, in-city place labels (quest hooks), real journey minutes.  Used only by towns built with `cityform=True`.

  site_spaceport(t, att)   the landing field: outside the limit, flat, downwind, no water, the highway from the hub is straight (called by Town._blocks_cf)
  nodes(t)                 the transport nodes of the town, by rule: spaceport, rail station(s), tram/bus/pod stops, harbour/ferry, gates, market, flyer pads, space elevator
  labels(t)                in-city place labels inferred from size / era / district (government, trade, leisure, religion, industry, underground, military), landmark-shaped
  hooks(t, view)           what a view may see: transport nodes + labels ("player" = public + local, "author" = everything)
  minutes(t, a, b)         journey minutes between two nodes over the street network (lv0-2, per-level speeds) + tram lines + rail
  place_cards(t, ds)       the node places (cap `place_cap`, the rest stay town data) and their routes, for Town.places("town")

Every number is in data/cosmos/towns/cityform.json blocks "transport" and "labels".  Deterministic: seeds come from seedrng.rng(seed, "town", id, ...).
Town metres.  Nothing here touches a save.  Lazy: nothing is computed while a town is being made except the spaceport site."""
import heapq
import math

import numpy as np

from . import cityform as CF
from . import names
from .seedrng import rng

TP_ZONES = ("core", "industry", "slum", "noble", "resid", "rural")


def P() -> dict:
    return CF.params()["transport"]


def LB() -> dict:
    return CF.params()["labels"]


def egrp(t) -> str:
    return CF.params()["era_group"].get(t.era, "classical")


def _eidx(era) -> int:
    return P()["era_order"].index(era)


def _era_in(rng_, era) -> bool:
    return _eidx(rng_[0]) <= _eidx(era) <= _eidx(rng_[1])


def _seg_dist(px, py, pts):
    """distance of one point to a polyline (n,2) (n>=2)"""
    a, b = pts[:-1], pts[1:]
    d = b - a
    L2 = (d ** 2).sum(1) + 1e-12
    u = np.clip(((px - a[:, 0]) * d[:, 0] + (py - a[:, 1]) * d[:, 1]) / L2, 0, 1)
    return float(np.hypot(px - a[:, 0] - u * d[:, 0], py - a[:, 1] - u * d[:, 1]).min())


# ------------------------------------------------------------------------------------------------------------------------------ spaceport
def site_spaceport(t, att, w, h):
    """the landing field site -> {"x","y","w","h","a","dot","relief"}.  24 candidate bearings at one radius outside the limit; cost = not downwind + rough ground + near water
    + the highway from the hub crossing water + far from the hub.  Same inputs -> same field."""
    c = P()["spaceport"]
    R = t.R
    wat = CF.Water({"river": t.river, "hw": t.river_hw, "flow": t.flow, "sea_s": t.sea_s, "canals": t.canals}, R)
    hd0 = math.hypot(w / 2, h / 2)
    base = rng(t.seed, "town", t.id, "cf4sp", slot=att).random() * 2 * math.pi / c["angles"]
    gx = np.array([-0.5, 0.0, 0.5, -0.5, 0.0, 0.5, -0.5, 0.0, 0.5]) * w
    gy = np.array([-0.5, -0.5, -0.5, 0.0, 0.0, 0.0, 0.5, 0.5, 0.5]) * h
    best = None
    for k in range(int(c["angles"])):
        a = base + 2 * math.pi * k / c["angles"]
        u = np.array([math.cos(a), math.sin(a)])
        lim = t._limit_at(u)
        rmax = 0.97 * R - hd0 - 31.0                                       # inside the street domain (the field's perimeter road is 30 m wider)
        rad = min(max(c["radius_frac"] * R, lim + hd0 + c["outside_margin_m"]), rmax)    # wholly outside the limit whenever the town is big enough to allow it
        cc = u * rad
        pts = np.stack([cc[0] + gx, cc[1] + gy], 1)
        sd = wat.sd(pts)
        relief = float(t._elev(pts).max() - t._elev(pts).min())
        wet = float(sd.min() < 0) * 3.0 + float(max(0.0, c["water_clear_m"] - float(sd.min())) / max(c["water_clear_m"], 1.0))
        line = np.stack([t.M[0] + (cc[0] - t.M[0]) * np.linspace(0, 1, 24), t.M[1] + (cc[1] - t.M[1]) * np.linspace(0, 1, 24)], 1)
        cross = float((wat.sd(line) < 1.0).mean())
        dot = float(u @ t.wind)
        cost = c["w_wind"] * (1.0 - dot) + c["w_relief"] * relief / c["relief_ref_m"] + c["w_water"] * (wet + 2.0 * cross) + c["w_hub"] * float(np.hypot(*(cc - t.M))) / R
        if best is None or cost < best[0] - 1e-12:
            best = (cost, cc, a, dot, relief)
    cost, cc, a, dot, relief = best
    return {"x": float(cc[0]), "y": float(cc[1]), "w": float(w), "h": float(h), "a": float(a), "dot": round(dot, 3), "relief": round(relief, 2)}


# ------------------------------------------------------------------------------------------------------------------------------ geometry of the network
def _chains(t, lvs, kinds=("st", "hwy", "ring", "bridge")):
    return [np.asarray(s["pts"], float) for s in t.streets if s["lv"] in lvs and s["kind"] in kinds and len(s["pts"]) >= 2]


def _merge_lines(chains, snap, turn_deg):
    """join chains end to end where they meet and the turn is gentle -> long polylines (a tram / bus line follows a street, not a 50 m chain)"""
    n = len(chains)
    cell = max(snap * 2.0, 1.0)
    idx = {}
    for i, ch in enumerate(chains):
        for e in (0, 1):
            p = ch[0] if e == 0 else ch[-1]
            idx.setdefault((int(p[0] // cell), int(p[1] // cell)), []).append((i, e))
    cmin = math.cos(math.radians(turn_deg))

    def dirn(ch, e):                                           # unit vector pointing OUT of the chain at end e
        if e == 1:
            a, b = ch[-1], ch[max(len(ch) - 2, 0)]
        else:
            a, b = ch[0], ch[min(1, len(ch) - 1)]
        v = a - b
        return v / (np.hypot(*v) + 1e-9)

    used = [False] * n
    out = []
    for s in sorted(range(n), key=lambda i: (-float(CF.polyline_len(chains[i])), i)):
        if used[s]:
            continue
        used[s] = True
        line = [chains[s]]
        for end in (1, 0):                                     # grow the far end, then (after reversing) the other
            cur = line[-1] if end == 1 else line[0]
            while True:
                tip = cur[-1] if end == 1 else cur[0]
                dv = dirn(cur, 1 if end == 1 else 0)
                best = None
                kx, ky = int(tip[0] // cell), int(tip[1] // cell)
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        for (j, e) in idx.get((kx + dx, ky + dy), ()):
                            if used[j]:
                                continue
                            q = chains[j][0] if e == 0 else chains[j][-1]
                            if math.hypot(q[0] - tip[0], q[1] - tip[1]) > snap:
                                continue
                            cs = float(dv @ -dirn(chains[j], e))       # the new chain runs on from the joint: its way in is the reverse of "out of the chain"
                            if cs >= cmin and (best is None or cs > best[0]):
                                best = (cs, j, e)
                if best is None:
                    break
                _, j, e = best
                used[j] = True
                nxt = chains[j] if e == 0 else chains[j][::-1]       # oriented so that it starts at the joint
                if end == 1:
                    line.append(nxt)
                    cur = nxt
                else:
                    prev = nxt[::-1]                               # ends at the joint
                    line.insert(0, prev)
                    cur = prev
        out.append(np.concatenate(line))
    return out


def _lines_of(t):
    c = t._cfb
    if "tr_lines" in c:
        return c["tr_lines"]
    S = P()["stops"]
    ch = _chains(t, (1,))
    res = _merge_lines(ch, S["snap_m"], S["turn_max_deg"]) if ch else []
    c["tr_lines"] = res
    return res


# ------------------------------------------------------------------------------------------------------------------------------ nodes
def _block_of(t, x, y):
    return int(np.argmin(np.hypot(t.bx - x, t.by - y)))


def _node(t, kind, k, x, y, **kw):
    i = _block_of(t, x, y)
    d = {"id": f"{t.id}_n_{kind}{k}", "kind": kind, "x": round(float(x), 1), "y": round(float(y), 1), "block": t._bid(i), "district": str(t.label[i]), "src": "cf4", "group": "transport", "tier": "public"}
    d.update(kw)
    return d


def _station_nodes(t, junc):
    S = P()["station"]
    if not (t.era in S["eras"] and t.pop >= S["min_pop"] and t.rail):
        return []
    pts, src = [], []
    for fi, ln in enumerate(t.rail):
        a = np.asarray(ln, float)
        if len(a) < 2 or CF.polyline_len(a) < S["min_frag_m"]:
            continue
        for p in CF.resample([tuple(q) for q in a], S["step_m"]):
            pts.append(p)
            src.append(fi)
    if not pts:
        return []
    pts = np.asarray(pts)
    R = t.R
    rM = np.hypot(*(pts - t.M).T)
    edge = np.abs(rM - S["edge_frac"] * R) / (0.1 * R)
    inside = np.hypot(pts[:, 0], pts[:, 1]) <= 0.95 * R
    cnt = junc(pts, S["junction_r_m"])
    score = S["w_edge"] * edge + S["w_junction"] * np.maximum(0, S["min_lines"] - cnt) + np.where(inside, 0.0, 1e6)
    order = np.argsort(score, kind="stable")
    kind = S["kinds"].get(egrp(t), "rail_station")
    out = [(int(order[0]), kind)]
    if t.pop >= S.get("second_pop", 1e18):                     # a big city has a second station, well away from the first
        for j in order[1:]:
            if float(np.hypot(*(pts[j] - pts[order[0]]))) >= 0.25 * R:
                out.append((int(j), kind))
                break
    res = []
    for k, (j, kd) in enumerate(out):
        res.append(_node(t, kd, k, pts[j][0], pts[j][1], on="rail", edge_m=round(float(rM[j]), 1), lines=int(cnt[j])))
    return res


def _junc_counter(t):
    """for points -> how many distinct lv<=1 street chains pass within r metres (the main roads that meet there)"""
    ch = _chains(t, (0, 1))
    allp, cid = [], []
    for i, c_ in enumerate(ch):
        r_ = np.asarray(CF.resample([tuple(q) for q in c_], 25.0))
        allp.append(r_)
        cid.append(np.full(len(r_), i))
    if not allp:
        return lambda pts, r: np.zeros(len(pts), int)
    A, C = np.concatenate(allp), np.concatenate(cid)

    def f(pts, r):
        out = np.zeros(len(pts), int)
        for a in range(0, len(pts), 200):
            d = np.hypot(pts[a:a + 200, None, 0] - A[None, :, 0], pts[a:a + 200, None, 1] - A[None, :, 1]) <= r
            for q in range(d.shape[0]):
                out[a + q] = len(set(C[d[q]].tolist()))
        return out
    return f


def _stops(t, taken):
    S = P()["stops"]
    if not (t.era in S["eras"] and t.pop >= S["min_pop"]):
        return []
    lo, hi = S["spacing_m"]
    kind = S["kinds"].get(egrp(t), "tram_stop")
    rr = rng(t.seed, "town", t.id, "cf4stop", slot=t.slot)
    lim = S["inside_frac"] * t.R
    runs = []
    for li, ln in enumerate(_lines_of(t)):
        pts = CF.resample([tuple(q) for q in ln], 10.0)
        cur = []
        for p in pts:
            if math.hypot(*p) <= lim:
                cur.append(p)
            else:
                if len(cur) > 1:
                    runs.append((li, np.asarray(cur)))
                cur = []
        if len(cur) > 1:
            runs.append((li, np.asarray(cur)))
    out = []
    placed = list(taken)                                       # points of nodes already there (stops of other lines keep their distance)
    for ri, (li, run) in enumerate(runs):
        seg = np.hypot(*(run[1:] - run[:-1]).T)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        total = float(cum[-1])
        if total < S["min_line_m"]:
            continue
        s = rr.random() * (hi - lo) * 0.5 + 60.0               # first stop a little way in
        prev = None
        n_here = 0
        while s <= total - 40.0:
            cand = [s]
            for m in range(1, int(0.5 * (hi - lo) / S["shift_step_m"]) + 1):
                cand += [s + m * S["shift_step_m"], s - m * S["shift_step_m"]]
            pick = None
            for sc in cand:
                if sc < 40.0 or sc > total - 20.0 or (prev is not None and not (lo <= sc - prev <= hi)):
                    continue
                x = float(np.interp(sc, cum, run[:, 0]))
                y = float(np.interp(sc, cum, run[:, 1]))
                if all(math.hypot(x - q[0], y - q[1]) >= S["other_clear_m"] for q in placed):
                    pick = (sc, x, y)
                    break
            if pick is None:                                    # nothing clear: keep the unshifted position (the spacing wins over the clearance)
                sc = s if prev is None or lo <= s - prev <= hi else prev + (lo + hi) / 2
                if sc > total - 20.0:
                    break
                pick = (sc, float(np.interp(sc, cum, run[:, 0])), float(np.interp(sc, cum, run[:, 1])))
            sc, x, y = pick
            out.append(_node(t, kind, len(out), x, y, line=ri, s=round(sc, 1)))
            placed.append((x, y))
            prev = sc
            n_here += 1
            s = sc + lo + rr.random() * (hi - lo)
    return out


def _harbour(t):
    S = P()["harbour"]
    if t.pop < S["min_pop"] or (t.river is None and t.sea_s is None):
        return []
    wat = CF.Water({"river": t.river, "hw": t.river_hw, "flow": t.flow, "sea_s": t.sea_s, "canals": t.canals}, t.R)
    lo, hi = S["bank_m"]
    cand = []
    for s in t.streets:
        if s["lv"] > 2 or s["kind"] in ("bridge", "bank", "rail"):
            continue
        cand += CF.resample([tuple(q) for q in s["pts"]], 20.0)
    if not cand:
        return []
    A = np.asarray(cand)
    A = A[np.hypot(A[:, 0], A[:, 1]) <= 0.95 * t.R]
    if not len(A):
        return []
    sd_all = wat.sd(A)                                           # distance to the nearest water of any kind (> 0 on land)
    tgt = np.asarray(t.port) if t.port else np.asarray(t.M)
    ok = (sd_all >= lo) & (sd_all <= hi)
    sea = False
    if t.sea_s is not None:                                      # a coast within reach is the deep water: it wins over a river
        shore = t.sea_s * t.R + 0.06 * t.R * np.sin((A @ t.perp) / (0.3 * t.R) + 1.0)
        ok_sea = ok & ((shore - A @ t.flow) <= hi)
        if ok_sea.any():
            ok, sea = ok_sea, True
    if not ok.any():
        return []
    B = A[ok]
    j = int(np.argmin(np.hypot(*(B - tgt).T)))
    kind = "ferry" if (not sea and t.pop < S["ferry_below_pop"]) else "harbour"
    return [_node(t, kind, 0, B[j][0], B[j][1], water="sea" if sea else "river")]


def _flyers(t):
    S = P()["flyer"]
    if not (t.era in S["eras"] and t.pop >= S["min_pop"]):
        return []
    from . import cityform_bld as BLD
    pl = BLD.plan(t)
    n = int(np.clip(round(t.pop / S["per_pop"]), S["min"], S["max"]))
    bt = np.array(pl["bt"], dtype=object)
    tow = np.nonzero(bt == "tower")[0]
    pool = tow if len(tow) >= n else np.argsort(-pl["lvp"], kind="stable")[: max(n * 3, 6)]
    on = "tower" if len(tow) >= n else "pad"
    pool = sorted(pool.tolist(), key=lambda i: (-float(pl["lvp"][i]), i))[:n]
    return [_node(t, "flyer_pad", k, t.bx[i], t.by[i], on=on) for k, i in enumerate(pool)]


def _elevator(t):
    S = P()["elevator"]
    if not (t.era in S["eras"] and t.pop >= S["min_pop"]):
        return []
    d = (np.stack([t.bx, t.by], 1) - t.M) @ t.wind                # the downwind-most block: noise and risk go away from the people
    i = int(np.argmax(d))
    return [_node(t, "space_elevator", 0, t.bx[i], t.by[i])]


def nodes(t) -> list:
    c = t._cfb
    if "tr_nodes" in c:
        return c["tr_nodes"]
    out = []
    if t.spaceport:
        sp = t.spaceport
        out.append(_node(t, "spaceport", 0, sp["x"], sp["y"], w=sp["w"], h=sp["h"]))
    junc = _junc_counter(t)
    out += _station_nodes(t, junc)
    out += _harbour(t)
    out += _elevator(t)
    out.append(_node(t, "market", 0, t.M[0], t.M[1]))
    for k, g in enumerate(t.gates):
        out.append(_node(t, "gate", k, g["x"], g["y"], road=g["road"], open=bool(g.get("open", True))))
    out += _flyers(t)
    out += _stops(t, [(n["x"], n["y"]) for n in out])
    c["tr_nodes"] = out
    return out


# ------------------------------------------------------------------------------------------------------------------------------ labels
def labels(t) -> list:
    """landmark-shaped entries tagged src="cf4" (kind, th, x, y, block, district, name, group, tier); ids lm<n> continue after the town's own landmarks"""
    c = t._cfb
    if "tr_labels" in c:
        return c["tr_labels"]
    from . import cityform_bld as BLD
    B = LB()
    pl = BLD.plan(t)
    zone, lvp = pl["zone"], pl["lvp"]
    lab = np.array([str(x) for x in t.label], dtype=object)
    has_water = t.river is not None or t.sea_s is not None
    out = []
    base = len(t.landmarks)
    used = np.zeros(t.N)
    near_w = (t.dr <= 250.0) if t.sea_s is None else ((t.dr <= 250.0) | (np.maximum(0.0, t.sea_s * t.R - t.down) <= 250.0))
    for kind in sorted(B["kinds"], key=lambda k: (B["kinds"][k]["group"], k)):
        sp = B["kinds"][kind]
        if not _era_in(sp["eras"], t.era) or t.pop < sp["min_pop"]:
            continue
        if sp.get("needs") == "water" and not has_water:
            continue
        n = int(np.clip(round(t.pop / sp["per_pop"]), sp["min"], sp["max"]))
        if n <= 0:
            continue
        rr = rng(t.seed, "town", t.id, "cf4lbl", kind, slot=t.slot)
        w = np.ones(t.N)
        pref = np.isin(lab, sp["prefer"]) | np.isin(zone, sp["prefer"])
        avoid = np.isin(lab, sp["avoid"]) | np.isin(zone, sp["avoid"])
        w = np.where(pref, B["w_prefer"], 1.0) * np.where(avoid, B["w_avoid"], 1.0)
        lo, hi = sp["v"]
        w = w * np.where((lvp >= lo) & (lvp <= hi), 1.0, B["w_band_out"])
        if sp.get("needs") == "water":
            w = w * np.where(near_w, 1.0, 0.0)
            if not (w > 0).any():
                continue
        w = w * np.power(B["w_used"], used)
        u = np.array([rr.random() for _ in range(t.N)])
        key = np.where(w > 0, np.log(np.maximum(u, 1e-12)) / np.maximum(w, 1e-12), -np.inf)       # Efraimidis-Spirakis: n draws without replacement
        pick = np.argsort(-key, kind="stable")[: min(n, int((w > 0).sum()))]
        for k, i in enumerate(sorted(pick.tolist(), key=lambda i: (-key[i], i))):
            used[i] += 1
            jx = (rr.random() - 0.5) * 2 * B["place_jitter_frac"] * float(min(t.bw[i], t.bh[i]))
            jy = (rr.random() - 0.5) * 2 * B["place_jitter_frac"] * float(min(t.bw[i], t.bh[i]))
            out.append({"id": f"lm{base + len(out)}", "kind": kind, "th": sp["th"], "x": round(float(t.bx[i] + jx), 1), "y": round(float(t.by[i] + jy), 1), "block": t._bid(i),
                        "district": str(t.label[i]), "name": f'{sp["th"]} {names.make(t.seed, f"lbl:{t.id}:{kind}:{k}", t.C["name_set"])}', "src": "cf4",
                        "group": sp["group"], "tier": sp["tier"], "reasons": ["civ_town_label_inferred"]})
    c["tr_labels"] = out
    return out


def hooks(t, view="player") -> list:
    """what a view may see of the quest hooks: [{id, kind, group, tier, x, y, block, district, name}] - transport nodes (public) + labels.  view: "player" (public + local) | "author" (all)"""
    if not getattr(t, "cf_on", False):
        return []
    ok = set(LB()["views"].get(view, LB()["views"]["player"]))
    out = []
    for n in nodes(t):
        if n["tier"] in ok:
            out.append({k: n.get(k) for k in ("id", "kind", "group", "tier", "x", "y", "block", "district")} | {"name": _node_name(t, n)})
    for l in labels(t):
        if l["tier"] in ok:
            out.append({k: l.get(k) for k in ("id", "kind", "group", "tier", "x", "y", "block", "district", "name")})
    return out


TH = {"spaceport": "ท่าอวกาศ", "rail_station": "สถานีรถไฟกลาง", "maglev_station": "สถานีแมกเลฟกลาง", "tram_stop": "ป้ายรถราง", "bus_stop": "ป้ายรถประจำทาง", "pod_stop": "จุดรอพ็อด",
      "harbour": "ท่าเรือ", "ferry": "ท่าเรือข้ามฟาก", "gate": "ประตูเมือง", "market": "ตลาดกลาง", "flyer_pad": "ลานจอดยานบิน", "space_elevator": "ลิฟต์อวกาศ"}


def _node_name(t, n):
    k = n["kind"]
    if k in ("gate", "tram_stop", "bus_stop", "pod_stop", "flyer_pad"):
        return f'{TH[k]} {int(n["id"].rsplit(k, 1)[-1]) + 1}'
    return f"{TH.get(k, k)} {t.name}"


# ------------------------------------------------------------------------------------------------------------------------------ journey minutes
def _speeds(t):
    s = P()["speeds_kmh"][egrp(t)]
    return {k: v * 1000.0 / 60.0 for k, v in s.items()}           # m / min


def _graph(t):
    c = t._cfb
    if "tr_graph" in c:
        return c["tr_graph"]
    sp = _speeds(t)
    snap = 6.0
    pts, grid, adj = [], {}, []

    def vid(x, y):
        gx, gy = int(x // snap), int(y // snap)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in grid.get((gx + dx, gy + dy), ()):
                    if math.hypot(pts[j][0] - x, pts[j][1] - y) <= snap:
                        return j
        pts.append((x, y))
        adj.append([])
        grid.setdefault((gx, gy), []).append(len(pts) - 1)
        return len(pts) - 1

    for s in t.streets:
        if s["lv"] > 2 or s["kind"] in ("bank", "rail"):
            continue
        v = max(sp["walk"], sp[f"lv{s['lv']}"])
        q = CF.resample([tuple(p) for p in s["pts"]], 60.0)
        ids = [vid(*p) for p in q]
        for a, b in zip(ids[:-1], ids[1:]):
            if a == b:
                continue
            d = math.hypot(pts[a][0] - pts[b][0], pts[a][1] - pts[b][1])
            adj[a].append((b, d / v))
            adj[b].append((a, d / v))
    ns = len(pts)
    P_ = np.asarray(pts) if pts else np.zeros((0, 2))
    c["tr_graph"] = {"pts": pts, "adj": adj, "P": P_, "n_street": ns}
    return c["tr_graph"]


def _attach(t, g, x, y):
    P_ = g["P"]
    d = np.hypot(P_[:, 0] - x, P_[:, 1] - y)
    j = int(np.argmin(d))
    return j, float(d[j])


def _overlay(t, g):
    """the graph with the nodes of the network attached; tram lines + rail as boarding edges.  Returns the extended adjacency (street part is shared, not copied)"""
    c = t._cfb
    if "tr_over" in c:
        return c["tr_over"]
    sp = _speeds(t)
    wait = P()["wait_min"][egrp(t)]
    ns = g["n_street"]
    adj = g["adj"]
    ext = {}                                                       # extra edges: node id -> [(to, minutes)]
    nid = {}                                                       # transport node id -> graph vertex id
    nxt = [ns]

    def add(a, b, m):
        ext.setdefault(a, []).append((b, m))
        ext.setdefault(b, []).append((a, m))

    nds = nodes(t)
    cnt = {}
    for n in nds:
        j, d = _attach(t, g, n["x"], n["y"])
        v = nxt[0]
        nxt[0] += 1
        nid[n["id"]] = v
        add(v, j, d / sp["walk"])                                    # a node stands off the street by `d`: walk it
    # tram / bus / pod lines: stops of one line are joined by the line, boarding costs the wait
    if sp["line"] > 0:
        by_line = {}
        for n in nds:
            if "line" in n:
                by_line.setdefault(n["line"], []).append(n)
        for ln, L in by_line.items():
            L = sorted(L, key=lambda n: n["s"])
            ons = []
            for n in L:
                o = nxt[0]
                nxt[0] += 1
                ons.append(o)
                add(nid[n["id"]], o, wait / 2)                      # board (half the headway on average, getting off is free of wait)
            for (a, na), (b, nb) in zip(zip(ons[:-1], L[:-1]), zip(ons[1:], L[1:])):
                add(a, b, (nb["s"] - na["s"]) / sp["line"] + 0.4)
    # rail: the stations are joined by the track when they are on the same line
    st = [n for n in nds if n["kind"] in ("rail_station", "maglev_station")]
    if len(st) > 1 and sp["rail"] > 0:
        for a, b in zip(st[:-1], st[1:]):
            d = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) * 1.15
            add(nid[a["id"]], nid[b["id"]], d / sp["rail"] + wait)
    c["tr_over"] = {"ext": ext, "nid": nid, "n": nxt[0]}
    return c["tr_over"]


def _dijkstra(t, src_id, dst_ids=None):
    g = _graph(t)
    ov = _overlay(t, g)
    adj, ext = g["adj"], ov["ext"]
    s = ov["nid"][src_id]
    want = {ov["nid"][d] for d in dst_ids} if dst_ids else None
    dist = {s: 0.0}
    pq = [(0.0, s)]
    done = set()
    while pq:
        d, u = heapq.heappop(pq)
        if u in done:
            continue
        done.add(u)
        if want is not None:
            want.discard(u)
            if not want:
                break
        for v, w in (adj[u] if u < g["n_street"] else ()):
            nd = d + w
            if nd < dist.get(v, 1e18):
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
        for v, w in ext.get(u, ()):
            nd = d + w
            if nd < dist.get(v, 1e18):
                dist[v] = nd
                heapq.heappush(pq, (nd, v))
    return {k: dist.get(ov["nid"][k], math.inf) for k in (dst_ids or ov["nid"])}


def minutes(t, a, b) -> float:
    """journey minutes between two transport node ids over the street network (finite, or inf when the net does not join them)"""
    if a == b:
        return 0.0
    return float(_dijkstra(t, a, [b])[b])


# ------------------------------------------------------------------------------------------------------------------------------ places
def selected(t) -> list:
    """the nodes that become places: at most `place_cap`, in the order of `priority` (then nearest to the hub); the rest stay town data"""
    pr = P()["priority"]
    rank = {("gate" if k == "gate" else k): i for i, k in enumerate(pr)}

    def r(n):
        k = n["kind"]
        if k in ("rail_station", "maglev_station"):
            k = "rail_station"
        if k in ("harbour", "ferry"):
            k = "harbour"
        if k in ("tram_stop", "bus_stop", "pod_stop"):
            k = "stop"
        return rank.get(k, len(pr))

    nds = sorted(nodes(t), key=lambda n: (r(n), math.hypot(n["x"] - t.M[0], n["y"] - t.M[1]), n["id"]))
    return nds[: int(P()["place_cap"])]


def place_cards(t, ds):
    """(places, routes) for the transport nodes: cards under the town, a route from the hub to each, one to its district, and the nearest nodes by journey minutes"""
    sel = selected(t)
    if not sel:
        return [], []
    ids = [n["id"] for n in sel]
    sp = _speeds(t)
    cards, routes = [], []
    dmap = {d["kind"]: d for d in ds}
    for n in sel:
        cards.append({"id": n["id"], "name": _node_name(t, n), "parent": t.id, "layer_name": "จุดเดินทาง", "links": "routes", "src": "cosmos", "tags": ["transport", n["kind"]],
                      "about": f"{TH.get(n['kind'], n['kind'])} ของ{t.name} ย่าน{dmap.get(n['district'], {}).get('name', n['district'])}", "can": ["walk", "talk"] + (["trade"] if n["kind"] == "market" else []),
                      "gen": {"node": n["kind"], "district": n["district"], "reasons": ["civ_town_transport_node"]}})
    seen = set()

    def add(a, b, m, way="road", km=None):
        key = tuple(sorted((a, b)))
        if key in seen or a == b or not math.isfinite(m):
            return
        seen.add(key)
        routes.append({"id": f"{key[0]}__{key[1]}", "a": a, "b": b, "minutes": max(1, int(math.ceil(m))), "km": round(km if km is not None else m * sp["walk"] / 1000.0, 3), "way": way})

    mk = next((n["id"] for n in nodes(t) if n["kind"] == "market"), None)
    dists = {}
    for n in sel:
        dd = _dijkstra(t, n["id"], ids)
        dists[n["id"]] = dd
        d0 = math.hypot(n["x"], n["y"])
        add(t.id, n["id"], dd[mk] if mk in dd else d0 * 1.25 / sp["walk"], km=d0 * 1.25 / 1000.0)
        dc = dmap.get(n["district"])
        if dc:
            dist = math.hypot(n["x"] - dc["centroid"][0], n["y"] - dc["centroid"][1])
            add(n["id"], f"{t.id}_{dc['id']}", dist * 1.25 / sp["walk"], way="path", km=dist * 1.25 / 1000.0)
    k = int(P()["route_links"])
    for n in sel:
        near = sorted((m for m in ids if m != n["id"]), key=lambda m: (dists[n["id"]].get(m, math.inf), m))[:k]
        for m in near:
            add(n["id"], m, dists[n["id"]][m])
    return cards, routes
