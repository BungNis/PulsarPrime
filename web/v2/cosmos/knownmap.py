"""Known map != truth (MAPGEN Q13, study 17.5): what the people of an era believe the planet looks like.
Fog beyond the radius their travel reaches, positions that drift with distance, features nobody ever saw, cities drawn in the wrong
place, rivers drawn the wrong way. The truth (surface.Surface) is never changed and is always available next to it.

    km = knownmap.known_map(surface, "medieval", origin=(c, r))        # origin = where the map-makers live (default: the capital)
    km["fog"]     rows x cols  0..1 how much of each hex the era knows        km["dx"], km["dy"]  drift in cells (shown = true + d)
    km["settlements"] / km["rivers"]   what is on their map (with truth + flags)     km["truth"] -> the Surface
"""
import math

import numpy as np

from . import surface as S
from .hexnoise import fbm
from .seedrng import rng

KNOWN_COASTS = 0.5


def km_grid(s, origin):
    """distance in km from `origin` (c, r) to every hex (columns wrap, east-west km shrink with latitude)"""
    c0, r0 = origin
    cc = np.arange(s.cols)[None, :]
    dc = np.abs(cc - c0)
    dc = np.minimum(dc, s.cols - dc)
    lat = (np.arange(s.rows)[:, None] / s.rows - 0.5) * math.pi
    return np.hypot(dc * np.cos(lat) * s.cell_km, (np.arange(s.rows)[:, None] - r0) * s.cell_km)


def known_map(s, tech, origin=None, seed=None) -> dict:
    tdef = S.tech_era(tech)
    acc = tdef["map_accuracy"]
    seed = seed if seed is not None else s.seed
    if origin is None:
        origin = (s.settlements[0]["c"], s.settlements[0]["r"]) if s.settlements else (s.cols // 2, s.rows // 2)
    dist = km_grid(s, origin)
    R = float(acc["known_radius_km"])
    whole = bool(acc["knows_whole_planet"])
    if whole:
        fog = np.ones((s.rows, s.cols), np.float32)
    else:
        fog = np.clip(1.0 - (dist - R) / (0.18 * R + 1.0), 0, 1).astype(np.float32)
    pe = float(acc["position_error_frac"])
    err = pe * np.minimum(dist, 1.4 * R if not whole else 1e9) / s.cell_km
    base = (seed, "known", s.pid, tech)
    dx = ((fbm(s.cols, s.rows, 4, 2, base, "dx") - 0.5) * 2 * err).astype(np.float32)
    dy = ((fbm(s.cols, s.rows, 4, 2, base, "dy") - 0.5) * 2 * err).astype(np.float32)
    r = rng(seed, "known", s.pid, tech, "pick")
    kn_set = []
    for t in s.settlements:
        d = float(dist[t["r"], t["c"]])
        known = whole or d <= 0.45 * R or (d <= R and r.random() < acc["interior_known_frac"] + 0.25)
        e = (float(dx[t["r"], t["c"]]), float(dy[t["r"], t["c"]]))
        off = math.hypot(*e)
        item = {"id": t["id"], "name": t["name"], "truth": (t["c"], t["r"]), "shown": (t["c"] + e[0], t["r"] + e[1]), "known": bool(known),
                "misplaced": bool(known and off >= 1.5), "off_cells": off, "kind": t["kind"], "capital": t["capital"], "pop": t["pop"],
                "why": (["known_position_error"] if off >= 1.5 else []) + (["known_city_misplaced"] if known and off >= 1.5 else []) + ([] if known else ["known_feature_missing"])}
        kn_set.append(item)
    rv = []
    for i, path in enumerate(s.rivers):
        pts = [(c, rr) for c, rr in path if fog[rr, c] > 0.5]
        if len(pts) < 3:
            continue
        d_mid = float(dist[pts[len(pts) // 2][1], pts[len(pts) // 2][0]])
        known = whole or r.random() < acc["interior_known_frac"] + 0.35
        wrong = (not whole) and known and r.random() < min(0.5, 0.35 * d_mid / max(R, 1))
        if known:
            rv.append({"index": i, "truth": path, "shown": [(c + float(dx[rr, c]), rr + float(dy[rr, c])) for c, rr in pts], "wrong_way": bool(wrong),
                       "why": (["known_river_wrong_way"] if wrong else []) + (["known_position_error"] if pe > 0.005 else [])})
    reasons = ["map_pc_culture_known", "map_may_be_wrong", "render_era_style"] + ([] if whole else ["known_fog_radius"]) + (["known_position_error"] if pe > 0.005 else [])
    return {"tech": tech, "map_look": tdef["map_look"], "radius_km": R, "whole_planet": whole, "origin": origin, "fog": fog, "dx": dx, "dy": dy,
            "position_error_frac": pe, "coast_known_frac": acc["coast_known_frac"], "interior_known_frac": acc["interior_known_frac"],
            "settlements": kn_set, "rivers": rv, "reasons": sorted(set(reasons)), "truth": s}
