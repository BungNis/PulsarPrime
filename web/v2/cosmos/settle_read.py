"""Reading a town: levels, names, lanes, houses

Methods moved verbatim out of class Town in web/v2/cosmos/settle.py (docs/plans/SPLIT-1221). Names of settle.py are read as `H.<name>`."""
from . import cityform_bld as BLD
from . import cityform_tr as TR
from . import names
import math
import numpy as np
import re
from web.engine._host import SETTLE as H


class TownRead:
    # ── moved methods ──

    def _bid(self, i) -> str:
        return f"b{int(self.gx[i])}_{int(self.gy[i])}"

    # ---- L0 / L1 --------------------------------------------------------------------------------------------
    def l0(self) -> dict:
        """one point: name, size, function, era, culture (+ the template that will draw it)"""
        return {"id": self.id, "name": self.name, "pop": self.pop, "template": self.tid, "era": self.era, "culture": self.cid,
                "area_km2": self.area_km2, "radius_m": round(self.R), "function_th": H.template(self.tid)["th"], "reasons": ["town_lazy_levels", "town_recipe_seeded"]}

    def districts(self) -> list:
        kd = H._kinds()["district"]
        out = []
        for k in sorted(set(self.label.tolist()), key=lambda k: (self.PRIO.get(k, 30), k)):
            idx = np.nonzero(self.label == k)[0]
            c = self.P[idx].mean(0)
            name = self._dname(k)
            out.append({"id": f"d_{k}", "kind": k, "th": kd[k]["th"], "name": name, "tags": kd[k]["tags"], "blocks": [self._bid(i) for i in idx],
                        "centroid": [float(c[0]), float(c[1])], "pop": int(self.dpop.get(k, 0)), "n_blocks": len(idx), "reasons": ["civ_town_district_placed"]})
        return out

    def districts_by_kind(self) -> dict:
        if getattr(self, "_dbk", None) is None:
            self._dbk = {d["kind"]: d for d in self.districts()}
        return self._dbk

    def _dname(self, k):
        fw = {"goldsmith_row": "goldsmith", "smith_row": "smith", "tannery_row": "tannery", "dyers_row": "dyers", "market_quarter": "market", "gate_market": "gate",
              "harbor_quarter": "wharf", "craft_street": "weavers"}
        func = self.nameset.get("function_words", {}).get(fw.get(k, ""), None) if hasattr(self, "nameset") else None
        kd = H._kinds()["district"][k]["th"]
        if func:
            return f"ย่าน{func}"
        if k in ("residential_ring", "slum", "old_core", "suburb", "workers_rows", "tower_stack", "foreign_quarter", "boat_quarter", "sailors_quarter"):
            return f"{kd}{names.make(self.seed, f'dn:{self.id}:{k}', self.C['name_set'])}"
        return kd

    @property
    def nameset(self):
        return names._set(self.C["name_set"])

    def l1(self) -> dict:
        if self._l1 is None:
            R = self.R
            ang = np.linspace(0, 2 * math.pi, 72, endpoint=False)
            lim = np.stack([np.cos(ang), np.sin(ang)], 1) * np.array([self._limit_at(np.array([math.cos(a), math.sin(a)])) for a in ang])[:, None]
            self._l1 = {
                "town": self.l0(), "limit": lim.round(1).tolist(), "wall_kind": self.wall_kind, "ring_road": self.ring_road, "pattern": self.pattern,
                "wind": self.wind.round(3).tolist(), "flow": self.flow.round(3).tolist(), "hill": self.hill.round(1).tolist(),
                "river": None if self.river is None else {"pts": self.river.round(1).tolist(), "hw": [float(self.river_hw(s)) for s in self.river @ self.flow]},
                "sea": None if self.sea_s is None else {"s": float(self.sea_s * R), "flow": self.flow.round(3).tolist()},
                "canals": [c.round(1).tolist() for c in self.canals], "spaceport": self.spaceport,
                "roads": [{"id": r_["id"], "kind": r_["kind"], "pts": r_["pts"].round(1).tolist()} for r_ in self.roads],
                "gates": self.gates, "bridges": [dict(b) for b in self.bridges], "market_node": self.M.round(1).tolist(), "water_intake": self.water_intake,
                "port": self.port,
                "blocks": [{"id": self._bid(i), "x": round(float(self.bx[i]), 1), "y": round(float(self.by[i]), 1), "w": round(float(self.bw[i]), 1),
                            "h": round(float(self.bh[i]), 1), "d": str(self.label[i]), "pop": int(self.block_pop[i])} for i in range(self.N)],
                "districts": self.districts(), "landmarks": self.landmarks, "cell": round(self.cell, 1), "radius": round(R, 1),
                "notes": self.notes, "attempts": self.attempts}
            if self.cf_on:                                         # CF2: nothing removed, three things added
                self._l1["streets"] = [{"lv": int(s_["lv"]), "kind": s_["kind"], "pts": [[round(x, 1), round(y, 1)] for x, y in s_["pts"]]} for s_ in self.streets]
                self._l1["rail"] = [[[round(x, 1), round(y, 1)] for x, y in rl] for rl in self.rail]
                for bk, i in zip(self._l1["blocks"], range(self.N)):
                    bk["poly"] = [[round(x, 1), round(y, 1)] for x, y in self.bpoly[i]]
                    bk["ang"] = round(float(self.bang[i]), 3)
                pl = BLD.plan(self)                                # CF3: cheap per-block estimates (no lot is made)
                for bk, i in zip(self._l1["blocks"], range(self.N)):
                    bk["bt"], bk["fl"], bk["lv"] = pl["bt"][i], round(float(pl["fl"][i]), 1), round(float(pl["lvp"][i]), 2)
                self._l1["transport"] = TR.nodes(self)             # CF4: transport nodes by rule + inferred in-city place labels (quest hooks, with their tier)
                self._l1["labels"] = TR.labels(self)
        return self._l1

    def landmarks_all(self) -> list:
        """the town's own landmarks + (cityform) the inferred place labels tagged src="cf4" - the first list is never changed"""
        return list(self.landmarks) + (TR.labels(self) if self.cf_on else [])

    def hooks(self, view="player") -> list:
        """CF4: label kinds + ids a view may see ("player" = public + local, "author" = all) - the QUEST phase reads this"""
        return TR.hooks(self, view)

    # ---- L2: a lane --------------------------------------------------------------------------------------------
    def _runs(self):
        if getattr(self, "_runs_c", None) is not None:
            return self._runs_c
        rows = {}
        for i in range(self.N):
            rows.setdefault(int(self.gy[i]), []).append(i)
        maxrun = self.G["block"]["max_run"]
        runs = {}
        for gy, ids in rows.items():
            ids.sort(key=lambda i: self.gx[i])
            k, cur = 0, []
            for i in ids:
                if cur and (self.gx[i] != self.gx[cur[-1]] + 1 or self.label[i] != self.label[cur[-1]] or len(cur) >= maxrun):
                    runs[f"s{gy}_{k}"] = cur
                    k += 1
                    cur = []
                cur.append(i)
            if cur:
                runs[f"s{gy}_{k}"] = cur
        self._runs_c = runs
        self._run_of = {i: sid for sid, ids in runs.items() for i in ids}
        return runs

    def soi_ids(self, district=None) -> list:
        runs = self._runs()
        if district is None:
            return sorted(runs)
        k = district[2:] if district.startswith("d_") else district
        return sorted(s for s, ids in runs.items() if str(self.label[ids[0]]) == k)

    def _soi_label(self, sid, ids):
        st = self.C["address_style"]["soi"]
        lab = self.C["address_style"]["soi_label_th"]
        gy, k = (int(x) for x in sid[1:].split("_"))
        num = f"{lab} {gy + 1}-{k + 1}"
        if st == "numbered":
            return num
        kind = str(self.label[ids[0]])
        fw = {"goldsmith_row": "goldsmith", "smith_row": "smith", "tannery_row": "tannery", "dyers_row": "dyers", "market_quarter": "market", "gate_market": "gate",
              "harbor_quarter": "wharf", "craft_street": "weavers"}.get(kind)
        func = self.nameset.get("function_words", {}).get(fw) if fw else None
        if st == "mixed" and k % 2 == 1:
            return num
        if func and (sum(1 for s in self._runs() if str(self.label[self._runs()[s][0]]) == kind and s < sid) == 0 or k % 3 == 0):
            return f"{lab}{func}" + (f" {gy + 1}" if k else "")
        return f"{lab}{names.make(self.seed, f'soi:{self.id}:{sid}', self.C['name_set'])}"

    def soi(self, sid) -> dict:
        """L2/L3 of one lane: lots on both sides with house numbers. Cached; the same call returns the same lane."""
        if sid in self._soi_cache:
            return self._soi_cache[sid]
        runs = self._runs()
        if sid not in runs:
            raise KeyError(sid)
        ids = runs[sid]
        G, C = self.G, self.C
        rr = H.Rnd(self.seed, "town", self.id, "lots", sid, slot=self.slot)
        kind_d = str(self.label[ids[0]])
        style = C["address_style"]["numbering"]
        B = G["block"]
        lane = B["lane_m"]
        # the order of walking along the lane: west -> east, or from the end nearer a gate (by_gate_order)
        order = list(ids)
        if style == "by_gate_order":
            a = np.array([self.bx[order[0]], self.by[order[0]]])
            b = np.array([self.bx[order[-1]], self.by[order[-1]]])
            gp = np.array([[g["x"], g["y"]] for g in self.gates])
            if np.hypot(*(gp - b).T).min() < np.hypot(*(gp - a).T).min():
                order.reverse()
        wts = self._house_weights(kind_d)
        dt = H._dwell_templates()
        lm_by_block = {}
        for l in self.landmarks:
            if l["block"] and l["kind"] in ("inn_building", "temple_building", "castle_building", "hotel_building", "hospital_building", "prison_building",
                                           "warehouse_building", "bath_house_building", "granary_building", "customs_house_building"):
                lm_by_block.setdefault(l["block"], []).append(l)
        lots, cn, cs, seq = [], 0, 0, 0
        town_pop_left = 0
        for bi, i in enumerate(order, 1):
            bp = int(self.block_pop[i])
            bid = self._bid(i)
            lms = lm_by_block.get(bid, [])
            if bp <= 0 and not lms:
                continue
            if self.cf_on:                                       # CF3: the lots are the real lots of the face (cityform_bld), same keys + btype/floors/roof/footprint
                cn, cs, seq = self._soi_block_cf(i, bi, bp, lms, sid, kind_d, style, dt, lots, cn, cs, seq)
                continue
            x0, w = float(self.bx[i] - self.bw[i] / 2), float(self.bw[i])
            y0, h = float(self.by[i] - self.bh[i] / 2), float(self.bh[i])
            fr_min = C["lot_frontage_m"][0]
            slots = max(1, int(w // fr_min)) * 2
            kinds_pool = sorted(wts)
            mean_occ = sum(wts[k] * (sum(dt[k]["occupants"]) / 2.0) for k in kinds_pool)
            n = int(np.clip(math.ceil(bp / max(mean_occ, 1.0)), 1 if bp > 0 else 0, slots))
            n = max(n, min(len(lms), slots))
            if n == 0:
                continue
            ns = (n + 1) // 2
            nsouth = n - ns
            kinds = [rr.wpick(wts) for _ in range(n)]
            for j, l in enumerate(lms[:n]):
                kinds[j] = l["kind"].replace("_building", "")
                kinds[j] = {"inn": "inn", "temple": "temple", "castle": "castle", "hotel": "inn", "hospital": "hospital", "prison": "prison", "warehouse": "dock_warehouse",
                            "bath_house": "row_house", "granary": "farmhouse", "customs_house": "shop_house"}.get(kinds[j], "row_house")
                if kinds[j] not in dt:
                    kinds[j] = "row_house"
            nl = min(len(lms), n)
            staff = [min(4, bp // (n + 2)) if bp > 0 else 0 for _ in range(nl)]
            occ = list(staff) + [0] * (n - nl)
            rest_pop = bp - sum(staff)
            free_idx = list(range(nl, n)) or list(range(n))
            occ_w = [(sum(dt[kinds[j]]["occupants"]) / 2.0) * rr.uni(0.7, 1.3) for j in free_idx]
            for j, v in zip(free_idx, H._largest_remainder(rest_pop, occ_w)):
                occ[j] += v
            # partition widths
            def split(m):
                ww = [rr.uni(0.7, 1.3) for _ in range(m)]
                s = sum(ww)
                xs = [x0]
                for q in ww:
                    xs.append(xs[-1] + w * q / s)
                return xs
            xn, xs_ = split(ns), (split(nsouth) if nsouth else [x0, x0 + w])
            for side, cnt, xx in (("N", ns, xn), ("S", nsouth, xs_)):
                for j in range(cnt):
                    kidx = (0 if side == "N" else ns) + j
                    kd = kinds[kidx]
                    if side == "N":
                        cn += 1
                        local = cn
                        num_main = 2 * (cn - 1) + 1
                    else:
                        cs += 1
                        local = cs
                        num_main = 2 * cs
                    seq += 1
                    if style == "odd_even_sides":
                        num = str(num_main)
                    elif style in ("sequential_along", "by_gate_order"):
                        num = str(seq)
                    elif style == "by_block_then_lot":
                        num = f"{bi}-{(0 if side == 'N' else ns) + j + 1}"
                    elif style == "by_sector_grid":
                        num = f"{chr(65 + (int(self.gx[i]) // 8) % 26)}{int(self.gy[i]) // 8}-{seq}"
                    elif style == "by_floor_and_unit":
                        num = str(num_main)
                    else:
                        num = str(seq)
                    ya = (y0, y0 + h / 2 - lane / 2) if side == "N" else (y0 + h / 2 + lane / 2, y0 + h)
                    xa, xb = xx[j], xx[j + 1]
                    lot = {"number": num, "soi_id": sid, "block": bid, "side": side, "district": kind_d, "kind": kd, "occ": occ[kidx],
                           "x": round((xa + xb) / 2, 2), "y": round((ya[0] + ya[1]) / 2, 2), "w": round(xb - xa, 2), "d": round(ya[1] - ya[0], 2)}
                    if kidx < len(lms):
                        lot["landmark"] = lms[kidx]["id"]
                    if kd in ("apartment_block", "skyscraper"):
                        units = max(1, math.ceil(occ[kidx] / 2.8))
                        lot["units"] = units
                        lot["floors"] = max(1, math.ceil(units / 8))
                    lots.append(lot)
                    # a back house on the same lot: number n/1 (rare; takes its people from the lot)
                    if lot["occ"] >= 5 and kd in ("row_house", "shop_house", "hut", "courtyard_house") and rr.u() < G["block"]["backlot_share"] * 3:
                        take = max(1, lot["occ"] // 4)
                        lot["occ"] -= take
                        sub = dict(lot, number=f"{num}/1", occ=take, kind="hut" if kd != "hut" else "hut", back=True, d=round(lot["d"] * 0.4, 2))
                        sub.pop("landmark", None)
                        sub.pop("units", None)
                        sub.pop("floors", None)
                        lots.append(sub)
        label = self._soi_label(sid, ids)
        for lot in lots:
            lot["address_th"] = f"{lot['number']} {label}"
            lot["id"] = f"{self.id}_{sid}_h{H._san(lot['number'])}"
        out = {"id": f"{self.id}_{sid}", "key": sid, "name": label, "district": f"d_{kind_d}", "blocks": [self._bid(i) for i in order], "lots": lots,
               "x": float(np.mean([self.bx[i] for i in ids])), "y": float(np.mean([self.by[i] for i in ids])), "reasons": ["civ_town_soi_run", "civ_town_numbering_style"]}
        self._soi_cache[sid] = out
        return out

    def _cf_kind(self, bt, dt):
        """the dwelling template of a building type in this era (first of the list whose era range holds)"""
        e = H.era_index(self.era)
        for k in BLD.P()["kind_map"][bt]:
            if k in dt and H.era_index(dt[k]["era_range"][0]) <= e <= H.era_index(dt[k]["era_range"][1]):
                return k
        return "hut" if "hut" in dt else sorted(dt)[0]

    def _soi_block_cf(self, i, bi, bp, lms, sid, kind_d, style, dt, lots, cn, cs, seq):
        """CF3: the lots of face i for a lane. People: the face's population shared by the lots by what each can hold (floors x footprint / m2 per person)."""
        cl = BLD.lots_of(self, i)
        if not cl:
            return cn, cs, seq
        bid = self._bid(i)
        n = len(cl)
        lm_lots = [j for j, l in enumerate(cl) if l["lm"]]
        occ = [0] * n
        nl = min(len(lm_lots), len(lms))
        staff = min(4, bp // (n + 2)) if bp > 0 else 0
        for j in lm_lots[:nl]:
            occ[j] = staff
        rest = bp - staff * nl
        free = [j for j in range(n) if not (j in lm_lots[:nl])] or list(range(n))
        wts = [max(cl[j]["raw"], 1e-6) for j in free]
        for j, v in zip(free, H._largest_remainder(rest, wts)) if rest > 0 else ():
            occ[j] += v
        ns = sum(1 for l in cl if l["side"] == "N")
        cnt = {"N": 0, "S": 0}
        for j, l in enumerate(cl):
            side = l["side"]
            cnt[side] += 1
            if side == "N":
                cn += 1
                num_main = 2 * (cn - 1) + 1
            else:
                cs += 1
                num_main = 2 * cs
            seq += 1
            idx_in = cnt[side] - 1
            if style == "odd_even_sides" or style == "by_floor_and_unit":
                num = str(num_main)
            elif style == "by_block_then_lot":
                num = f"{bi}-{(0 if side == 'N' else ns) + idx_in + 1}"
            elif style == "by_sector_grid":
                num = f"{chr(65 + (int(self.gx[i]) // 8) % 26)}{int(self.gy[i]) // 8}-{seq}"
            else:
                num = str(seq)
            kd = self._cf_kind(l["bt"], dt)
            lm_k = lm_lots.index(j) if j in lm_lots else -1
            if 0 <= lm_k < len(lms):
                kd = {"inn": "inn", "temple": "temple", "castle": "castle", "hotel": "inn", "hospital": "hospital", "prison": "prison", "warehouse": "dock_warehouse",
                      "bath_house": "row_house", "granary": "farmhouse", "customs_house": "shop_house"}.get(lms[lm_k]["kind"].replace("_building", ""), "row_house")
                if kd not in dt:
                    kd = "row_house"
            lot = {"number": num, "soi_id": sid, "block": bid, "side": side, "district": kind_d, "kind": kd, "occ": occ[j],
                   "x": round(float(l["cx"]), 2), "y": round(float(l["cy"]), 2), "w": round(float(l["w"]), 2), "d": round(float(l["d"]), 2)}
            if 0 <= lm_k < len(lms):
                lot["landmark"] = lms[lm_k]["id"]
            if kd in ("apartment_block", "skyscraper"):
                lot["units"] = max(1, math.ceil(occ[j] / 2.8))
            lot["btype"], lot["floors"], lot["roof"] = l["bt"], int(l["floors"]), l["roof"]
            lot["footprint"] = [[round(x, 1), round(y, 1)] for x, y in l["fp"]]
            lot["lv"] = round(float(l["v"]), 3)
            lots.append(lot)
        return cn, cs, seq

    def _house_weights(self, kind_d) -> dict:
        G, C = self.G, self.C
        w = dict(G["house_by_district"].get(kind_d) or C["house_weights"])
        dt = H._dwell_templates()
        e = H.era_index(self.era)
        ok = {k: v for k, v in w.items() if k in dt and H.era_index(dt[k]["era_range"][0]) <= e <= H.era_index(dt[k]["era_range"][1])}
        if not ok:                                   # nothing in this era from that list: fall back to the culture's list, then any template that exists in the era
            ok = {k: v for k, v in C["house_weights"].items() if k in dt and H.era_index(dt[k]["era_range"][0]) <= e <= H.era_index(dt[k]["era_range"][1])}
        if not ok:
            ok = {k: 1.0 for k in ("hut", "row_house", "apartment_block") if H.era_index(dt[k]["era_range"][0]) <= e <= H.era_index(dt[k]["era_range"][1])} or {"hut": 1.0}
        s = sum(ok.values())
        return {k: v / s for k, v in ok.items()}

    def house(self, hid) -> dict:
        """L3: one house by its place id `<town>_s<row>_<k>_h<number>` - the lane is computed on demand and cached; same id, same house"""
        if hid in self._house_cache:
            return self._house_cache[hid]
        m = re.match(rf"^{re.escape(self.id)}_(s\d+_\d+)_h(.+)$", hid)
        if not m:
            raise KeyError(hid)
        s = self.soi(m.group(1))
        for lot in s["lots"]:
            self._house_cache[lot["id"]] = lot
        if hid not in self._house_cache:
            raise KeyError(hid)
        return self._house_cache[hid]

    def district_l2(self, did) -> dict:
        """entering a district: every lane of it with its lots (cost grows with the district, not with the town)"""
        sois = [self.soi(s) for s in self.soi_ids(did)]
        return {"district": did, "sois": sois, "houses": sum(len(s["lots"]) for s in sois), "people": sum(l["occ"] for s in sois for l in s["lots"])}

    # ---- the realism rules --------------------------------------------------------------------------------------
    def _subject_idx(self, sub):
        kd = H._kinds()["district"]
        if "kind" in sub:
            return np.nonzero(self.label == sub["kind"])[0]
        if "tag" in sub:
            ks = [k for k in set(self.label.tolist()) if sub["tag"] in kd[k]["tags"]]
            return np.nonzero(np.isin(self.label, ks))[0]
        return np.array([], int)

    def _feat_pts(self, f):
        fs = f if isinstance(f, list) else [f]
        pts = []
        for k in fs:
            pts += self.features.get(k, [])
        return np.array(pts) if pts else None

    def _blk_to_pts(self, idx, pts):
        d = np.full(len(idx), 1e18)
        for p in pts:
            d = np.minimum(d, H._rect_dist(p[0], p[1], self.bx[idx], self.by[idx], self.bw[idx], self.bh[idx]))
        return d
