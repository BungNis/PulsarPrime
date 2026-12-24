"""Checking a town and walking it: rules, violations, places, routes

Methods moved verbatim out of class Town in web/v2/cosmos/settle.py (docs/plans/SPLIT-1221). Names of settle.py are read as `H.<name>`."""
from . import cityform as CF
from . import cityform_bld as BLD
from . import cityform_tr as TR
import math
import numpy as np
from web.engine._host import SETTLE as H


class TownCheck:
    # ── moved methods ──

    def check(self, core=False) -> list:
        """every realism rule of the template that applies to this era, measured on the drawn town ->
        [{rule, ok, applicable, strength, th, reasons, detail}]. Rules whose subject or target does not exist here are applicable=False."""
        if self._check_cache is not None:
            return self._check_cache if (core or not self.cf_on) else self._check_cache + self._cf3_rules()
        rules = H._kinds()["rules"]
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
                after = H.era_index(par.get("era_after", "gunpowder"))
                if H.era_index(self.era) <= after:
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
            kd = H._kinds()["district"]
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
                    d = min(d, float(H._rect_dist(self.bx[j], self.by[j], self.bx[idx], self.by[idx], self.bw[idx], self.bh[idx]).min() - 0) - 0.0)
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
                    near = np.nonzero(H._rect_dist(bq["x"], bq["y"], self.bx, self.by, self.bw, self.bh) <= 3.5 * self.cell)[0]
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
              "about": f"{H.template(self.tid)['th']} ประชากรราว {self.pop:,} คน ยุค {self.era} วัฒนธรรม {self.C['th']}", "can": ["walk", "talk", "eat", "sleep", "trade"],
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
                Rt.append({"id": f"{self.id}__{self.id}_{d['id']}", "a": self.id, "b": f"{self.id}_{d['id']}", "minutes": max(1, math.ceil(dist * 1.25 / H.WALK_M_PER_MIN)),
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
            m = max(1, math.ceil(dist * 1.25 / H.WALK_M_PER_MIN))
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
                        "minutes": max(1, math.ceil(dist * 1.25 / H.WALK_M_PER_MIN)), "km": round(dist * 1.25 / 1000, 3), "way": "road"})
            parent[f(d1["kind"])] = f(d2["kind"])
            roots = {f(d["kind"]) for d in ds}
        return out

    def _crosses_river(self, a, b):
        """the bridge point nearest to the straight line a-b when the line crosses the river, else None"""
        if self.river is None or not self.bridges:
            return None
        for p, q in zip(self.river[:-1], self.river[1:]):
            if H._seg_hit(a, b, p, q):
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
            out.append({"id": f"{self.id}_d_{kind}__{self.id}_{a}", "a": f"{self.id}_d_{kind}", "b": f"{self.id}_{a}", "minutes": max(1, math.ceil(dist * 1.25 / H.WALK_M_PER_MIN)),
                        "km": round(dist * 1.25 / 1000, 3), "way": "path"})
        for a in sorted(ids):
            for b in sorted(adj[a] & ids):
                key = tuple(sorted((a, b)))
                if key in seen:
                    continue
                seen.add(key)
                sa, sb = self.soi(a), self.soi(b)
                dist = math.hypot(sa["x"] - sb["x"], sa["y"] - sb["y"])
                out.append({"id": f"{self.id}_{key[0]}__{self.id}_{key[1]}", "a": f"{self.id}_{a}", "b": f"{self.id}_{b}", "minutes": max(1, math.ceil(dist / H.WALK_M_PER_MIN)),
                            "km": round(dist / 1000, 3), "way": "path"})
        return out
