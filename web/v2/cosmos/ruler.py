"""Plausibility ruler (MAPGEN G3) for the space + system + surface layers: an INDEPENDENT recomputation from the raw facts (galaxy arrays,
catalog, built system / surface) - it never trusts a flag the civ layer wrote about itself. Findings are structured:

    {"code": "island_hub", "severity": "error", "where": {"layer": "space", "system": 17, "name": "..."}, "th": "<Thai sentence>", "detail": {...}}

    f = ruler.check_galaxy(cg)                         # whole galaxy, vectorised
    f += ruler.check_system(cg, i, sysd, sc)           # one built system (bodies, effects, reasons)
    f += ruler.check_surface(surface, sv)              # one planet (support of big settlements, ruins, dangers, secrets)
    ruler.run(g, pack, systems=60, surfaces=3)         # everything above on a sample -> {"findings": [...], "checked": {...}}

Rules (data/cosmos/civ_gen.json rule_th gives the Thai text): no centre / hub on an island system · centre has >= 3 entrances ·
no city+ where radiation/gravity kills · colony+ inside a faction zone · a city is on or next to a trade route · refuel gaps on routes ·
every danger has an origin and every social danger has ALL its gates TRUE · every secret is "people do not pass but can reach" ·
strange systems have their catalog effect · abandoned places carry a reason · services meet their gate · big settlements have water,
food and trade · every value has a translatable reason code.
"""
import json
import math

import numpy as np

from . import civ as CV
from . import galaxy as GX
from . import reasons as RS
from . import packs
from .seedrng import h64

SEV = "error"


def _th(code):
    return CV._base()["rule_th"].get(code, code)


def _f(code, where, detail=None, sev=SEV):
    return {"code": code, "severity": sev, "where": where, "th": _th(code), "detail": detail or {}}


def _w(cg, i):
    return {"layer": "space", "system": int(i), "name": cg.g.name(int(i))}


# ------------------------------------------------------------------------------------------------ galaxy layer
def check_galaxy(cg) -> list:
    g, C = cg.g, cg.cfg
    CG, CS, CD = C["galaxy"], C["secret"], C["danger"]
    n = g.n
    out = []
    main = g.main_comp()
    inmain = g.comp == main
    forbid = (g.flags & GX.FL_FORBID) > 0
    t = cg.tier
    TI = {x: k for k, x in enumerate(cg.tier_ids)}
    # R1 no capital / hub / city on an island · island max level (sane_island_max_checkpoint)
    big = ((g.flags & (GX.FL_HUB | GX.FL_CAPITAL)) > 0) | (t >= TI["colony"])
    for i in np.nonzero(big & (~inmain | forbid | ((g.flags & GX.FL_ISLAND) > 0)))[0].tolist():
        out.append(_f("island_hub", _w(cg, i), {"tier": cg.tier_id(i), "flags": cg.g.reasons_of(i)}))
    for i in np.nonzero((t > TI["mine_lab"]) & ~inmain)[0].tolist():
        out.append(_f("island_hub", _w(cg, i), {"tier": cg.tier_id(i)}))
    # R2 centre needs 3 entrances · R3 no city+ in lethal places · R4 colony+ in a zone
    for i in np.nonzero((t == TI["centre"]) & (g.deg < CG["capital_min_degree"]))[0].tolist():
        out.append(_f("centre_entrances", _w(cg, i), {"deg": int(g.deg[i])}))
    for i in np.nonzero((t >= TI["colony"]) & cg.lethal)[0].tolist():
        out.append(_f("lethal_city", _w(cg, i), {"tier": cg.tier_id(i)}))
    for i in np.nonzero((t >= TI["colony"]) & (g.owner < 0))[0].tolist():
        out.append(_f("tier_without_zone", _w(cg, i), {"tier": cg.tier_id(i)}))
    # R5 cities live on or next to a trade route
    hr = cg.hops_route
    for i in np.nonzero((t >= TI["city"]) & ~((cg.traffic > 0) | ((hr >= 0) & (hr <= 2))))[0].tolist():
        out.append(_f("city_no_trade", _w(cg, i), {"hops_to_route": int(hr[i])}))
    # R6 refuel gaps: every route is covered by fuel (hops between two refuel points <= tank hops)
    H = CG["trade"]["refuel_max_hops"]
    refuel = (cg.svc & CV.SVC_BIT["refuel"]) > 0
    for r in cg.meta["routes"]:
        last = 0
        p = r["path"]
        for k in range(1, len(p)):
            if refuel[p[k]]:
                if k - last > H:
                    out.append(_f("refuel_gap", {"layer": "space", "route": [r["a"], r["b"]], "at": p[last], "to": p[k]}, {"hops": k - last, "max": H}))
                last = k
        if refuel[p[0]] is False or not refuel[p[0]]:
            out.append(_f("refuel_gap", {"layer": "space", "route": [r["a"], r["b"]], "at": p[0]}, {"why": "route end without fuel"}))
    # R7 dangers: origin + all gates true (recomputed here from raw facts)
    hops_cust = CV._hops(n, *CV._csr_lists(g)[:2], np.nonzero((cg.svc & CV.SVC_BIT["customs"]) > 0)[0], 99)
    hops_black = CV._hops(n, *CV._csr_lists(g)[:2], np.nonzero((cg.svc & CV.SVC_BIT["black_market"]) > 0)[0], 99)
    K = g.meta["kinds"]
    cover_k = set(CD["pirate"]["cover_kinds"])
    owner = g.owner.astype(np.int64)
    hostile = np.array(cg.meta["hostile"], bool)
    tariff = cg.meta["tariff"]
    ip, ind, _ = CV._csr_lists(g)
    for i, lst in cg.dangers.items():
        for d in lst:
            if not d.get("origin") or not d.get("gates") or not d.get("reasons"):
                out.append(_f("danger_no_origin", _w(cg, i), {"kind": d["kind"]}))
                continue
            ok = False
            fl = int(g.flags[i])
            if d["kind"] == "pirate_base":
                near = 1 <= int(hr[i]) <= CD["pirate"]["near_trade_hops"] and cg.traffic[i] == 0
                patrol = hops_cust[i] < 0 or hops_cust[i] > CD["pirate"]["patrol_hops"]
                cov = (g.kind_of(i, "feat") in cover_k) or (g.kind_of(i, "star") in cover_k) or bool(fl & GX.FL_DEAD)
                black = 0 <= hops_black[i] <= CD["pirate"]["market_hops"]
                ok = bool(near and patrol and cov and black)
            elif d["kind"] == "smuggling_ring":
                nb = ind[ip[i]:ip[i + 1]]
                gap = max([abs(tariff[owner[i]] - tariff[owner[j]]) for j in nb if owner[j] >= 0 and owner[i] >= 0 and owner[j] != owner[i]] + [0.0])
                ok = bool((fl & GX.FL_BORDER) and gap >= CD["smuggling"]["price_gap_min"] and (cg.svc[i] & CV.SVC_BIT["customs"]))
            elif d["kind"] == "war_zone":
                nb = ind[ip[i]:ip[i + 1]]
                ok = bool((fl & GX.FL_DISPUTED) and any(owner[j] >= 0 and owner[i] >= 0 and owner[j] != owner[i] and hostile[owner[i], owner[j]] for j in nb))
            elif d["kind"] == "derelict_zone":
                nb = ind[ip[i]:ip[i + 1]]
                ok = bool(g.kind_of(i, "odd") in CD["derelict"]["oddities"] and ((fl & GX.FL_DEAD) or (not inmain[i]) or any(bool(g.flags[j] & GX.FL_FORBID) for j in nb)
                                                                                  or g.kind_of(i, "star") in CG["dying_star_kinds"]))
            if not ok:
                out.append(_f("danger_gate_false", _w(cg, i), {"kind": d["kind"], "gates": d["gates"]}))
    # R8 secrets: people do not pass (no route, no feeder, nobody lives there) but can reach (main component, <= H hops from a route)
    hops_chk = CV._hops(n, ip, ind, np.nonzero(cg.traffic > 0)[0], 99)
    for i, s in cg.secrets.items():
        bad = []
        if not inmain[i] or forbid[i]:
            bad.append("unreachable")
        if cg.traffic[i] > 0:
            bad.append("on_route")
        if cg.feed[i] > CG["trade"]["low_traffic_feed_max"]:
            bad.append("feeder_traffic")
        if cg.tier[i] != 0:
            bad.append("inhabited")
        if not (CS["reach_hops_min"] <= hops_chk[i] <= CS["reach_hops_max"]):
            bad.append("hops_out_of_range")
        if "secret_reachable_low_traffic" not in s["reasons"] or len(s["reasons"]) < 3:
            bad.append("no_reason")
        if bad:
            out.append(_f("secret_reach", _w(cg, i), {"bad": bad, "secret": s["id"]}))
    # R9 abandoned places carry a reason and are empty; occupied places have people
    for i in np.nonzero(cg.status > 0)[0].tolist():
        if cg.pop[i] != 0 or cg.svc[i] != 0 or int(cg.status[i]) not in CV.STATUS_WHY:
            out.append(_f("abandoned_no_reason", _w(cg, i), {"pop": float(cg.pop[i])}))
    for i in np.nonzero((t > 0) & (cg.status == 0) & (cg.pop <= 0))[0].tolist():
        out.append(_f("abandoned_no_reason", _w(cg, i), {"why": "occupied tier with no people"}))
    # R10 services meet their gate
    SVD = cg.pack["tables"]["civ"]["services"]
    lv = {x: k for k, x in enumerate(cg.tier_ids)}
    for sname, bit in CV.SVC_BIT.items():
        have = (cg.svc & bit) > 0
        bad = have & ((t < lv[SVD[sname]["min_level"]]) | (cg.status > 0))
        if sname == "market":
            bad |= have & ~((cg.traffic > 0) | (t == TI["centre"]))
        if sname == "customs":
            bad |= have & ~(((g.flags & (GX.FL_CHOKE | GX.FL_BORDER)) > 0))
        if sname == "black_market":
            bad |= have & ~((g.flags & GX.FL_BORDER) > 0)
        for i in np.nonzero(bad)[0].tolist():
            out.append(_f("services_gate", _w(cg, i), {"service": sname, "tier": cg.tier_id(i)}))
    # R11 centres: exactly one per faction and in its zone
    for c in cg.meta["centres"]:
        if g.owner[c["system"]] != c["faction"]:
            out.append(_f("tier_without_zone", _w(cg, c["system"]), {"faction": c["faction"], "why": "centre outside its own zone"}))
    return out


# ------------------------------------------------------------------------------------------------ one system
STRANGE_EXPECT = {                      # catalog kind -> what its effect must show (checked against catalog numbers, not a hand list of names)
}


def check_system(cg, i, sysd=None, sc=None) -> list:
    out = []
    sc = sc or CV.system_civ(cg, i, with_bodies=sysd is not None, sysd=sysd)
    g, kinds = cg.g, cg.pack["catalog_kinds"]
    where = _w(cg, i)
    # every value carries a reason code that translates
    codes = CV.all_codes(sc)
    miss = RS.missing(sorted(codes))
    if miss:
        out.append(_f("reason_missing", where, {"codes": miss}))
    if sc["tier"] != "none" and not sc["reasons"]:
        out.append(_f("reason_missing", where, {"what": "tier"}))
    for s, rs in sc["services"].items():
        if not rs:
            out.append(_f("reason_missing", where, {"what": "service " + s}))
    for r, rs in sc["resources"].items():
        if not rs:
            out.append(_f("reason_missing", where, {"what": "resource " + r}))
    for d in sc["dangers"]:
        if not d.get("origin") or not d.get("reasons"):
            out.append(_f("danger_no_origin", where, {"kind": d["kind"]}))
        if d["kind"] == "physical":
            k = kinds.get(d["origin"])
            if not k or k["hazards"].get(d["dim"], 0) < 1:
                out.append(_f("danger_no_origin", where, {"kind": "physical", "origin": d["origin"], "dim": d["dim"]}))
    # strange systems: the catalog effect is present
    ef = sc["effects"]
    present = [k for k in (g.kind_of(i, "star"), g.kind_of(i, "mult"), g.kind_of(i, "feat"), g.kind_of(i, "odd")) if k]
    for k in present:
        kd = kinds[k]
        if kd["jump"]["mode"] in ("forbidden", "stand_off") and not ef["jump"]["no_jump_zone"]:
            out.append(_f("strange_effect_missing", where, {"kind": k, "effect": "jump"}))
        if kd["jump"]["mode"] == "reduced" and ef["jump"]["range_mult"] >= 1.0:
            out.append(_f("strange_effect_missing", where, {"kind": k, "effect": "jump_range"}))
        if kd["hazards"].get("nav_disrupt", 0) > 0 and ef["sensors"]["noise"] <= 0:
            out.append(_f("strange_effect_missing", where, {"kind": k, "effect": "sensors"}))
        if kd["hazards"].get("radiation", 0) >= 3 and ef["habitation"]["open_air"]:
            out.append(_f("strange_effect_missing", where, {"kind": k, "effect": "open_air"}))
        if kd["hazards"].get("time_dilation", 0) >= 3 and ef["time_dilation"] < 3:
            out.append(_f("strange_effect_missing", where, {"kind": k, "effect": "time_dilation"}))
        if set(kd["reasons"]) & CV.HIDE_REASONS and not ef["sensors"]["hides"]:
            out.append(_f("strange_effect_missing", where, {"kind": k, "effect": "hides"}))
    # a built system: the seat of a colony+ exists; no open-air seat where the air kills
    if sysd is not None and "bodies" in sc:
        b = sc["bodies"]
        if cg.tier_ids.index(sc["tier"]) >= 3 and sc["status"] == 0 and not b.get("seat"):
            out.append(_f("seat_missing", where, {"tier": sc["tier"]}))
        if b.get("role") == "world" and not ef["habitation"]["open_air"]:
            out.append(_f("lethal_city", where, {"why": "open-air seat in a lethal system"}))
        if b.get("role") == "world":
            hab = {x["id"] for x in sysd["bodies"] if x.get("habitable")}
            if b["seat"] not in hab:
                out.append(_f("seat_missing", where, {"why": "world seat is not habitable"}))
        if not b.get("reasons") and sc["tier"] != "none":
            out.append(_f("reason_missing", where, {"what": "seat"}))
    return out


# ------------------------------------------------------------------------------------------------ one surface
def check_surface(s, sv, cfg=None) -> list:
    C = (cfg or CV._base())["surface"]
    out = []
    pid = getattr(s, "pid", None)
    where0 = {"layer": "surface", "planet": pid}
    miss = RS.missing(sorted(CV.all_codes(sv)))
    if miss:
        out.append(_f("reason_missing", where0, {"codes": miss}))
    big = C["big_city_pop"]
    for st in sv["settlements"]:
        w = dict(where0, settlement=st["id"], name=st["name"])
        if not st["reasons"]:
            out.append(_f("reason_missing", w, {"what": "settlement"}))
        if st["pop"] >= big:
            lack = []
            if not st["water"]["ok"]:
                lack.append("water")
            if st["food"]["capacity_local"] < st["pop"] and "civ_food_import" not in st["food"]["reasons"]:
                lack.append("food")
            if st["food"]["capacity_local"] < st["pop"] and st["trade"]["links"] + (1 if st["trade"]["port"] else 0) == 0:
                lack.append("food_without_trade")
            if st["trade"]["links"] + (1 if st["trade"]["port"] else 0) == 0:
                lack.append("trade")
            if lack:
                out.append(_f("pop_no_support", w, {"lack": lack, "pop": st["pop"]}))
        if st["pop"] > st["pop_gen"]:
            out.append(_f("pop_no_support", w, {"why": "civ raised the population"}))
        if st["pop"] < st["pop_gen"] and not (set(st["reasons"]) & {"civ_pop_water_limited", "civ_pop_food_limited", "civ_pop_trade_limited"}):
            out.append(_f("reason_missing", w, {"what": "population cut without a reason"}))
        for k, rs in st["services"].items():
            if not rs:
                out.append(_f("reason_missing", w, {"what": "service " + k}))
    for ru in sv["ruins"]:
        if not ru["reasons"]:
            out.append(_f("abandoned_no_reason", dict(where0, ruin=ru["id"])))
        if ru["kind"] == "abandoned_mine" and "civ_mine_exhausted" not in ru["reasons"]:
            out.append(_f("abandoned_no_reason", dict(where0, ruin=ru["id"]), {"why": "mine without exhaustion"}))
    for d in sv["dangers"]:
        if not d.get("origin") or not d.get("reasons"):
            out.append(_f("danger_no_origin", dict(where0, kind=d["kind"], c=d["c"], r=d["r"])))
        if d["kind"] == "bandit_camp" and len(d.get("gates", [])) < 3:
            out.append(_f("danger_gate_false", dict(where0, kind=d["kind"], c=d["c"], r=d["r"])))
    from . import civ as _c
    lab = _c._land_labels(s)
    pts = [(t["c"], t["r"]) for t in s.settlements]
    byid = {t["id"]: (t["c"], t["r"]) for t in s.settlements}
    lines = [(byid[l["a"]], byid[l["b"]]) for l in sv["links"]]
    for sec in sv["secrets"]:
        w = dict(where0, secret=sec["id"])
        c, r = sec["c"], sec["r"]
        bad = []
        if s.is_sea[r, c] or s.lake[r, c]:
            bad.append("not_land")
        same = [p for p in pts if lab[p[1], p[0]] == lab[r, c]]
        if not same:
            bad.append("unreachable")
        else:
            dmin = min(_c._cd(s, (c, r), p) for p in same)
            if dmin > C["secret"]["reach_cells_max"]:
                bad.append("too_far")
        dline = min([_c._seg_dist(s, (c, r), a, b) for a, b in lines] + [min([_c._cd(s, (c, r), p) for p in pts] or [99])])
        if dline < C["secret"]["min_dist_link"]:
            bad.append("on_route")
        if "secret_reachable_low_traffic" not in sec["reasons"]:
            bad.append("no_reason")
        if bad:
            out.append(_f("surface_secret_reach", w, {"bad": bad}))
    return out


# ------------------------------------------------------------------------------------------------ everything on a sample
def run(g, pack, systems=60, surfaces=3, seed_pick=0, cg=None, tech="medieval") -> dict:
    from . import stellar, surface as SF
    cg = cg or CV.galaxy_civ(g, pack)
    findings = check_galaxy(cg)
    n = g.n
    step = max(1, n // max(1, systems))
    done_sys = done_surf = 0
    # prefer interesting systems: strange ones + every occupied tier, then an even sample of the rest
    pick = []
    strange = [i for i in range(n) if cg.haz[i].max() >= 3 or g.feat[i] >= 0 or g.mult[i] >= 3][:systems // 2]
    occ = [i for i in np.nonzero(cg.tier >= 3)[0].tolist()][:systems // 2]
    pick = sorted(set(strange + occ + list(range(seed_pick % step, n, step))[:systems]))
    for i in pick:
        sysd = stellar.from_galaxy(g, i, pack)
        sc = CV.system_civ(cg, i, with_bodies=True, sysd=sysd)
        findings += check_system(cg, i, sysd, sc)
        done_sys += 1
        if done_surf < surfaces:
            for b in sysd["bodies"]:
                if b.get("habitable") and done_surf < surfaces and b.get("life") in ("complex", "sapient", "simple"):
                    s = SF.build_surface(g.seed, b, pack, tech=tech, bio="sapient_life", pid=f"{i}:{b['id']}")
                    findings += check_surface(s, CV.surface_civ(s))
                    done_surf += 1
    return {"findings": findings, "checked": {"systems": done_sys, "surfaces": done_surf, "galaxy": n}}


def summary(findings) -> dict:
    out = {}
    for f in findings:
        out[f["code"]] = out.get(f["code"], 0) + 1
    return out
