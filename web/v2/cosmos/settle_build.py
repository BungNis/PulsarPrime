"""Building a town: pattern, elevation, blocks, districts, landmarks, wells

Methods moved verbatim out of class Town in web/v2/cosmos/settle.py (docs/plans/SPLIT-1221). Names of settle.py are read as `H.<name>`."""
from . import cityform as CF
from . import cityform_tr as TR
from . import names
import heapq
import math
import numpy as np
from web.engine._host import SETTLE as H


class TownBuild:
    # ── moved methods ──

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
        r = H.Rnd(self.seed, "town", self.id, "site", slot=att)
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
        if era in H.SPACE:
            wk = wk if wk in ("energy_shield_edge", "none", "palisade") else "none"
        elif era in H.CLASSICAL or era == "neolithic":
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
        self.ring_road = bool((wk == "none" and H.era_index(era) >= H.era_index("industrial") and era not in H.SPACE and pop > 15000) or (self.pattern == "radial_ring" and pop > 3000))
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
                        h = H._seg_hit(p, q, a, b)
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
        rr = H.Rnd(self.seed, "town", self.id, "pattern", slot=self.slot)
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
            dr = H._poly_dist(P, self.river)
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
        jr = H.Rnd(self.seed, "town", self.id, "jit", slot=att)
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
            keep &= H._poly_dist(P, self.river) > hw + cell * 0.42
        clear = B["road_clear"] * cell
        for rd in self.roads:
            keep &= H._poly_dist(P, rd["pts"]) > clear
        self.canals = []
        if self.pattern == "canal_net" and self.river is not None:
            for sgn in (-1, 1):
                ss = np.linspace(-1.5 * R, 1.5 * R if self.sea_s is None else self.sea_s * R, 30)
                lat = self._riv_lat(ss) + sgn * 0.38 * R
                line = ss[:, None] * self.flow[None, :] + lat[:, None] * self.perp[None, :]
                self.canals.append(line)
                keep &= H._poly_dist(P, line) > cell * 0.5
        if self.tid == "interstellar_port":
            a = self.sp_a
            c = np.array([math.cos(a), math.sin(a)]) * 0.74 * R
            w, h = 3.4 * cell, 2.6 * cell
            keep &= ~((np.abs(X - c[0]) < w / 2 + cell * 0.2) & (np.abs(Y - c[1]) < h / 2 + cell * 0.2))
            self.spaceport = {"x": float(c[0]), "y": float(c[1]), "w": float(w), "h": float(h)}
            # the highway: spaceport -> M
            self.roads.append({"id": f"r{len(self.roads)}", "pts": np.array([self.M, (self.M + c) / 2, c]), "kind": "highway"})
            keep &= H._poly_dist(P, self.roads[-1]["pts"]) > clear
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
        self.dr = H._poly_dist(P, self.river) if self.river is not None else np.full(self.N, 1e9)
        for cn in self.canals:
            self.dr = np.minimum(self.dr, H._poly_dist(P, cn))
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
                self.dsp = H._rect_dist(self.bx, self.by, sp["x"], sp["y"], sp["w"] + self.bw, sp["h"] + self.bh)
            else:
                self.dsp = H._rect_dist(self.bx, self.by, sp["x"], sp["y"], sp["w"], sp["h"])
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
        rr = H.Rnd(self.seed, "town", self.id, "dist", slot=self.slot)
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
            reserved["warehouse_row"] = int(np.argmin(H._rect_dist(self.port[0], self.port[1], self.bx, self.by, self.bw, self.bh)))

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
                self.dist_of[k] = H._poly_dist_pts(self.P, tp)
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
        dpop = dict(zip(ds, H._largest_remainder(self.pop, pw)))
        self.block_pop = np.zeros(N, int)
        for k in ds:
            idx = np.nonzero(label == k)[0]
            w = [1.0 + 0.4 * rr.uni(-1, 1) for _ in idx]
            if self.cf_on:
                w = [wi * float(self._cf_area[i]) for wi, i in zip(w, idx)]
            for i, v in zip(idx, H._largest_remainder(dpop[k], w)):
                self.block_pop[i] = v
        self.dpop = dpop
        self.dcount = cnt

    # ---- landmarks ------------------------------------------------------------------------------------------
    def _landmarks(self, r):
        G, T = self.G, self.T
        rr = H.Rnd(self.seed, "town", self.id, "lm", slot=self.slot)
        homes = G["landmark_homes"]
        used = set()
        self.landmarks = []
        bk = H._kinds()["building"]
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
                wr = H._kinds()["rules"]["water_coverage"]
                self._wells(n, cover=("water_coverage" in T["rules"] and (wr["eras"] == "all" or H.era_ok(wr["eras"], self.era))))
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
        mx = next((r["params"]["max_m"] for r in H.common()["realism_rules"] if r["id"] == "water_coverage"), 150)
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
            self.landmarks.append({"id": f"lm{len(self.landmarks)}", "kind": "well", "th": H._kinds()["building"]["well"]["th"], "x": float(x), "y": float(y), "block": None, "district": None, "name": None})
