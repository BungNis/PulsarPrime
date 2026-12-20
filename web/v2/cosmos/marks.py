"""SPACE3D S3 (12-19) · galaxy marks: the types a map can show, and where each one stands. Placed from the REAL data of the galaxy and of the civilisation
(capitals, hubs, chokepoints, borders, resources, derelict zones, secrets, star / feature / oddity kinds) - never at random. Deterministic from the seed
(+ the catalogue + the count multipliers); cached beside the galaxy under Cache/cosmos/<seed>/ (deletable, recomputed). Armband AND disc worlds.

    data/cosmos/galaxy_marks.json     the catalogue (id · th · icon · tiers · zoom_ly · count per 10k surveyed · rule · hook · natural · temp)
    data/cosmos/marks_gen.json        count multiplier per group (adjust.json: extra.marks_gen.mult.<group>)

    all(db, now_min=None)             [{type, sys, faction, tiers, ...}]  every placed mark (+ the news marks that are alive at now_min when given)
    visible(db, holders, ...)         the marks the held maps show: public = every public type · a faction tier shows its OWN faction's marks (+ unowned systems') ·
                                      underground / public are not per faction · a frontier system only when a held map opens it
    hooks(db, near=None, hops=None)   [{type, sys, tier, tiers, faction, hook}] the marks a quest can hang on (author side: nothing is hidden)
    of_system(db, i, holders, ...)    the system card: the marks held maps show here + the natural features (pulsar, nebula ...)
    news_marks(db, now_min)           temporary marks from LIVINGWORLD news (facts) / realm values - mapped only from what exists, never invented
    counts(db)                        {type: {n, target, pool, reason}}  (n 0 always has a reason)
"""
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import galaxy as GX, world as W, adjust as ADJ, civ as CV
from .seedrng import nprng

VERSION = 1
DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
UNIT = 10000.0                      # count in the catalogue = per this many SURVEYED systems
FILE = "galaxy_marks.json"


# ── the catalogue ───────────────────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _cat() -> dict:
    return json.loads((DATA / FILE).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _base_gen() -> dict:
    return json.loads((DATA / "marks_gen.json").read_text(encoding="utf-8"))


def cat() -> dict:
    return _cat()


def types() -> list:
    return _cat()["types"]


def type_ids() -> list:
    return [t["id"] for t in types()]


def type_row(tid) -> dict:
    return next((t for t in types() if t["id"] == tid), None)


def tier_marks(tier) -> list:
    """the mark ids a tier sees, derived from the catalogue (the one source of truth)"""
    return [t["id"] for t in types() if tier in (t.get("tiers") or [])]


def cfg(pack=None) -> dict:
    return ADJ.table("marks_gen", _base_gen, pack=pack)


def mults(pack=None) -> dict:
    m = (cfg(pack).get("mult") or {})
    return {g: max(0.0, float(m.get(g, 1.0))) if isinstance(m.get(g, 1.0), (int, float)) else 1.0 for g in _cat()["groups"]}


# ── prepared data (one pass over the galaxy + civ arrays) ───────────────────────────────────────
class _P:
    pass


def _prep(g, cg) -> _P:
    P = _P()
    n = g.n
    P.g, P.cg, P.n = g, cg, n
    P.ex = g.explored_mask()
    P.armband = g.explored is not None
    fl = g.flags
    P.hubf = (fl & GX.FL_HUB) > 0
    P.choke = (fl & GX.FL_CHOKE) > 0
    P.dead = (fl & GX.FL_DEAD) > 0
    P.island = (fl & GX.FL_ISLAND) > 0
    P.forbid = (fl & GX.FL_FORBID) > 0
    P.disp = (fl & GX.FL_DISPUTED) > 0
    P.own = g.owner.astype(np.int32)
    P.deg = g.deg.astype(np.int32)
    P.inmain = g.comp == g.main_comp()
    K = g.meta["kinds"]
    P.star_k = np.array(list(K["star"]) + [""])[g.star]
    P.feat_k = np.array(list(K["feat"]) + [""])[g.feat]
    P.odd_k = np.array(list(K["odd"]) + [""])[g.odd]
    tid = list(cg.tier_ids)
    P.T = {t: i for i, t in enumerate(tid)}
    P.tier = cg.tier.astype(np.int32)
    P.traffic = cg.traffic
    P.pop = cg.pop
    P.score = cg.score
    P.hops_route = cg.hops_route.astype(np.int32)
    P.status = cg.status
    P.lethal = cg.lethal > 0
    P.haz = cg.haz
    P.res = {r: (cg.resbits & (1 << k)) > 0 for k, r in enumerate(cg.res_ids)}
    P.svc = {s: (cg.svc & CV.SVC_BIT[s]) > 0 for s in CV.SVC}
    P.dng = {k: (cg.danger & b) > 0 for k, b in (("pirate", CV.D_PIRATE), ("smuggle", CV.D_SMUGGLE), ("war", CV.D_WAR), ("derelict", CV.D_DERELICT))}
    P.capitals = np.array(sorted({int(c["system"]) for c in cg.meta["centres"]}), dtype=np.int64)
    P.is_cap = np.zeros(n, bool)
    P.is_cap[P.capitals] = True
    P.secret = np.zeros(n, bool)
    for s in cg.secrets:
        P.secret[int(s)] = True
    ip, ind, _ = CV._csr_lists(g)
    P.ip, P.ind = ip, ind
    P.cap_hops = CV._hops(n, ip, ind, P.capitals, 99) if len(P.capitals) else np.full(n, -1, np.int32)
    e = g.edges
    a, b = e[:, 0], e[:, 1]
    oa, ob = P.own[a], P.own[b]
    cross = (oa != ob) & (a != b)
    P.fborder = np.zeros(n, bool)
    P.fborder[a[cross]] = True
    P.fborder[b[cross]] = True
    P.contact = np.zeros(n, bool)                       # a lane to ANOTHER faction's system (both owned)
    cc = cross & (oa >= 0) & (ob >= 0)
    P.contact[a[cc]] = True
    P.contact[b[cc]] = True
    P.cross_pairs = (np.concatenate([a[cc], b[cc]]), np.concatenate([ob[cc], oa[cc]]))      # (system s, the OTHER faction that borders it)
    nb = lambda m: (np.bincount(a, weights=m[b], minlength=n) + np.bincount(b, weights=m[a], minlength=n)) > 0
    P.nb = nb
    P.nbr_dead = nb(P.dead)
    P.nbr_choke = nb(P.choke)
    ec = (g.eflag & GX.EDGE_FRONTIER) > 0
    P.fr_end = np.zeros(n, bool)
    P.fr_end[a[ec]] = True
    P.fr_end[b[ec]] = True
    P.nbr_signal = nb(np.isin(P.star_k, ["pulsar", "magnetar", "black_hole_stellar"]) | np.isin(P.feat_k, ["star_forming_nebula", "dark_nebula", "supernova_remnant"]))
    return P


def _i(mask, w=None):
    idx = np.nonzero(mask)[0]
    return idx, (None if w is None else np.asarray(w, dtype=np.float64)[idx])


def _tier_ge(P, name):
    return P.tier >= P.T[name]


# ── the rules: id -> (idx, weights|None, mode[, observer faction per row]) ─────────────────────
# mode "pick" = choose `target` of idx by the weights · "all" = every row of idx (a structural mark: one per faction / sector / chokepoint ...)
def _r_capital(P):
    return P.capitals[P.ex[P.capitals]], None, "all"


def _r_sector_admin(P):
    g, out = P.g, []
    key = P.hubf * 1e6 + g.hub.astype(np.float64) * 1e3 + P.deg
    if P.armband:
        for k in np.unique(g.sec[P.ex]):
            if k < 0:
                continue
            m = np.nonzero(P.ex & (g.sec == k))[0]
            out.append(int(m[np.argmax(key[m])]))
    else:                                                # a disc has no sectors: the biggest hub of each faction's region
        for f in np.unique(P.own[P.ex]):
            if f < 0:
                continue
            m = np.nonzero(P.ex & (P.own == f))[0]
            out.append(int(m[np.argmax(key[m])]))
    return np.array(sorted(out), dtype=np.int64), None, "all"


def _r_census(P):
    g, out = P.g, []
    if P.armband:
        groups = [np.nonzero(P.ex & (g.sec == k))[0] for k in np.unique(g.sec[P.ex]) if k >= 0]
    else:
        groups = [np.nonzero(P.ex & (P.own == f))[0] for f in np.unique(P.own[P.ex]) if f >= 0]
    for m in groups:
        if len(m) and P.pop[m].max() > 0:
            out.append(int(m[np.argmax(P.pop[m])]))
    return np.array(sorted(out), dtype=np.int64), None, "all"


def _r_hub_top(P):
    return _i(P.ex & P.hubf, 1.0 + P.deg ** 2)


def _r_junction(P):
    return _i(P.ex & P.hubf & (P.deg >= 3), 1.0 + P.deg)


def _r_civ_colony(P):
    return _i(P.ex & _tier_ge(P, "colony"), 1.0 + np.log1p(P.pop))


def _r_civ_outpost(P):
    return _i(P.ex & (P.tier == P.T["mine_lab"]))


def _r_civ_checkpoint(P):
    return _i(P.ex & ((P.tier == P.T["checkpoint"]) | (P.svc["refuel"] & (P.traffic > 0) & (P.tier > 0))), 1.0 + (P.traffic > 0) * 2.0)


def _r_svc_repair(P):
    return _i(P.ex & P.svc["repair"] & (P.tier > 0))


def _r_civ_medical(P):
    return _i(P.ex & _tier_ge(P, "colony"))


def _r_svc_customs(P):
    return _i(P.ex & P.svc["customs"])


def _r_choke_all(P):
    return _i(P.ex & P.choke)[0], None, "all"


def _r_route_node(P):
    return _i(P.ex & (P.traffic > 0) & (P.tier <= P.T["mine_lab"]))


def _r_pirate_zone(P):
    cover = P.dead & (P.traffic == 0) & (P.hops_route >= 1) & (P.hops_route <= 4)
    return _i(P.ex & (P.dng["pirate"] | cover), np.where(P.dng["pirate"], 12.0, 1.0))


def _r_hazard_zone(P):
    hz = P.haz.max(1).astype(np.float64)
    return _i(P.ex & (P.lethal | (hz >= 3)), 1.0 + hz + P.lethal * 4.0)


def _r_restricted(P):
    return _i(P.ex & (P.forbid | P.secret), np.where(P.forbid, 6.0, 1.0))


def _r_scenic(P):
    nat = np.isin(P.feat_k, ["star_forming_nebula", "planetary_nebula", "supernova_remnant", "open_cluster", "globular_cluster", "wormhole_gate"])
    od = np.isin(P.odd_k, ["megastructure", "terraformed_relic", "time_anomaly"])
    return _i(P.ex & (nat | od) & ~P.forbid, 1.0 + od * 3.0 + (P.tier > 0) * 2.0)


def _r_civ_academy(P):
    return _i(P.ex & _tier_ge(P, "colony"), 1.0 + (P.tier >= P.T["city"]) * 20.0)


def _r_relay_node(P):
    return _i(P.ex & (P.hubf | ((P.traffic > 0) & (P.deg >= 3))))


def _r_inhabited_route(P):
    return _i(P.ex & (P.tier > 0), 1.0 + (P.traffic > 0) * 4.0)


def _r_job_board(P):
    return _i(P.ex & (_tier_ge(P, "colony") | (P.hubf & (P.tier > 0))), 1.0 + np.log1p(P.pop))


def _r_explorers(P):
    return _i(P.ex & _tier_ge(P, "colony"), 1.0 + ((P.feat_k != "") | (P.odd_k != "")) * 6.0)


def _r_ship_market(P):
    return _i(P.ex & (P.svc["shipyard"] | P.svc["market"]) & _tier_ge(P, "colony"), 1.0 + P.svc["shipyard"] * 10.0 + P.hubf * 2.0)


def _r_civ_shrine(P):
    return _i(P.ex & _tier_ge(P, "colony"))


def _r_refugee(P):
    return _i(P.ex & (P.tier > 0) & (P.contact | P.disp | P.dng["war"] | P.dng["derelict"] | P.fborder), 1.0 + P.disp * 6.0 + P.dng["war"] * 8.0)


def _r_derelict(P):
    w = (P.odd_k == "derelict_station") * 20.0 + P.dng["derelict"] * 10.0 + (P.status > 0) * 15.0 + (P.dead & (P.traffic == 0)) * 0.3
    return _i(P.ex & (w > 0), w)


def _r_shipwreck(P):
    w = (P.odd_k == "lost_fleet") * 25.0 + P.dng["derelict"] * 5.0 + (P.dead & (P.traffic == 0)) * 1.0 + (P.odd_k == "derelict_station") * 0.5 + P.dng["war"] * 5.0
    return _i(P.ex & (w > 0), w)


def _r_freeport(P):
    return _i(P.ex & P.hubf & (P.fborder | P.choke | P.disp | (P.own < 0)), 1.0 + P.deg)


def _r_toll_gate(P):
    return _i(P.ex & P.choke & (P.own >= 0))


def _r_signal_dead(P):
    src = np.isin(P.feat_k, ["star_forming_nebula", "dark_nebula", "supernova_remnant"]) | np.isin(P.star_k, ["pulsar", "magnetar", "black_hole_stellar"])
    return _i(P.ex & (src | P.nbr_signal), 1.0 + src * 4.0)


def _r_independent(P):
    return _i(P.ex & (P.own < 0), 1.0 + (P.tier > 0) * 20.0)


def _r_disputed(P):
    return _i(P.ex & P.disp)


def _r_dmz(P):
    return _i(P.ex & P.disp & (P.tier == 0))


def _r_no_contact(P):
    return _i(P.ex & (P.island | P.forbid))


# corporate
def _r_mine_claim(P):
    return _i(P.ex & (P.tier == P.T["mine_lab"]) & (P.cg.resbits > 0))


def _res_free(P, names):
    m = np.zeros(P.n, bool)
    for r in names:
        if r in P.res:
            m |= P.res[r]
    return m


def _r_ore_free(P):
    return _i(P.ex & (P.tier == 0) & P.inmain & _res_free(P, ["ore", "rare_earth", "heavy_metal"]))


def _r_res_gas(P):
    return _i(P.ex & _res_free(P, ["gas"]) & (P.tier >= 0) & P.inmain)


def _r_res_food(P):
    return _i(P.ex & _res_free(P, ["food"]) & P.inmain)


def _r_res_energy(P):
    return _i(P.ex & _res_free(P, ["energy"]) & P.inmain)


def _r_depot(P):
    return _i(P.ex & P.hubf, 1.0 + P.deg + (P.traffic > 0) * 6.0)


def _r_corp_lab(P):
    return _i(P.ex & (P.tier >= P.T["mine_lab"]) & ((P.feat_k != "") | (P.odd_k != "")))


def _r_shipyard(P):
    return _i(P.ex & _tier_ge(P, "colony") & (P.svc["shipyard"] | P.hubf), 1.0 + P.svc["shipyard"] * 10.0 + P.hubf * 3.0)


def _r_price_market(P):
    return _i(P.ex & P.svc["market"] & (P.hubf | _tier_ge(P, "colony")), 1.0 + P.hubf * 3.0)


def _r_corp_city(P):
    return _i(P.ex & _tier_ge(P, "colony"), 1.0 + np.log1p(P.pop) + (P.tier >= P.T["city"]) * 8.0)


def _r_finance(P):
    return _i(P.ex & P.svc["market"] & _tier_ge(P, "colony"), 1.0 + np.log1p(P.pop) + (P.tier >= P.T["city"]) * 8.0 + P.hubf * 3.0)


def _r_bonded(P):
    return _i(P.ex & (P.tier == P.T["mine_lab"]))


def _r_unsold_survey(P):
    return _i(P.ex & (P.tier == 0) & P.inmain & ((P.odd_k != "") | (P.feat_k != "")), 1.0 + (P.odd_k != "") * 2.0)


# government
def _r_police(P):
    return _i(P.ex & (_tier_ge(P, "colony") | (P.choke & (P.tier > 0)) | (P.fborder & (P.tier > 0))))


def _r_prison(P):
    return _i(P.ex & (P.tier == P.T["mine_lab"]) & (P.traffic == 0) & ~P.is_cap)


def _r_quarantine(P):
    return _i(P.ex & (P.tier > 0) & (P.contact | P.choke))


def _r_nature_reserve(P):
    return _i(P.ex & (P.tier == 0) & (P.score >= 0.6) & ~P.lethal & ~P.forbid & P.inmain, P.score)


def _r_secret_site(P):
    return _i(P.ex & P.secret)


def _r_odd_ruins(P):
    return _i(P.ex & np.isin(P.odd_k, ["ancient_ruin_world", "terraformed_relic", "hidden_vault"]))


def _r_embassy(P):
    return _i(P.ex & (P.tier > 0) & P.contact)


def _r_naval_base(P):
    return _i(P.ex & P.choke & (P.own >= 0), 1.0 + P.deg)


def _r_court(P):
    return _i(P.ex & _tier_ge(P, "colony"), 1.0 + (P.tier >= P.T["city"]) * 6.0)


def _r_safehouse(P):
    return _i(P.ex & (P.traffic == 0) & (P.tier > 0) & ~P.is_cap & (P.hops_route >= 1) & (P.hops_route <= 3))


def _r_political_camp(P):
    return _i(P.ex & (P.tier >= P.T["mine_lab"]) & (P.dead | P.nbr_dead) & ~P.is_cap)


def _r_strategic_reserve(P):
    return _i(P.ex & (P.tier > 0) & (P.cg.resbits > 0) & (P.pop > 0), 1.0 + np.log1p(P.pop))


def _r_weather_station(P):
    return _i(P.ex & (P.nbr_signal | np.isin(P.star_k, ["supergiant", "wolf_rayet", "red_giant"])) & (P.tier > 0))


# military
def _r_border_post(P):
    return _i(P.ex & (P.fborder | P.contact) & (P.own >= 0))


def _r_near_choke(P):
    return _i(P.ex & P.nbr_choke & ~P.choke & (P.own >= 0))


def _r_fort(P):
    return _i(P.ex & P.choke & (P.own >= 0), 1.0 + P.deg)


def _r_arsenal(P):
    return _i(P.ex & _tier_ge(P, "colony") & ~P.fborder)


def _r_contact_post(P):
    return _i(P.ex & P.contact & (P.own >= 0))


def _r_battlefield(P):
    return _i(P.ex & (P.dng["war"] | P.disp | P.dng["derelict"] | (P.odd_k == "lost_fleet")), 1.0 + P.dng["war"] * 8.0 + P.disp * 3.0)


def _r_fuel_cache(P):
    return _i(P.ex & (P.dead | P.island) & (P.own >= 0))


def _r_mil_yard(P):
    return _i(P.ex & (P.own >= 0) & _tier_ge(P, "colony") & (P.svc["shipyard"] | P.hubf), 1.0 + P.svc["shipyard"] * 10.0 + P.hubf * 3.0)


def _r_supply_node(P):
    return _i(P.ex & (P.traffic > 0) & (P.own >= 0))


def _r_training(P):
    return _i(P.ex & (P.tier >= P.T["mine_lab"]) & ~P.fborder & (P.own >= 0) & ~P.is_cap)


def _r_cross(P, w_fn):
    s, f = P.cross_pairs
    m = P.ex[s]
    s, f = s[m], f[m]
    w = w_fn(s)
    keep = np.unique(s.astype(np.int64) * 1000 + f, return_index=True)[1]
    s, f, w = s[keep], f[keep], w[keep]
    return s, w, "pick", f


def _r_enemy_intel(P):
    return _r_cross(P, lambda s: 1.0 + _tier_ge(P, "colony")[s] * 3.0 + P.hubf[s] * 3.0)


def _r_enemy_weak(P):
    return _r_cross(P, lambda s: 1.0 + (P.deg[s] <= 2) * 5.0 + P.dead[s] * 3.0)


# underground: low traffic, away from the capitals, near a border / dead end - never on a capital
def _u_base(P):
    far = (P.cap_hops < 0) | (P.cap_hops >= 3)
    edgey = P.dead | P.nbr_dead | P.fborder | P.contact
    return P.ex & ~P.is_cap & (P.tier < P.T["city"]) & (P.traffic == 0) & far & edgey


def _r_u_den(P):
    far = (P.cap_hops < 0) | (P.cap_hops >= 3)
    civ_base = P.ex & P.dng["pirate"] & (P.traffic == 0) & far & ~P.is_cap                # the civilisation's own pirate bases always get their den (weight 1000)
    return _i((_u_base(P) & (P.tier == 0)) | civ_base, 1.0 + civ_base * 1000.0 + P.dead * 2.0 + P.secret * 3.0)


def _r_u_market(P):
    return _i(_u_base(P) & (P.tier > 0), 1.0 + P.svc["black_market"] * 8.0 + P.contact * 2.0)


def _r_u_forger(P):
    return _i(_u_base(P) & (P.tier > 0))


def _r_u_stash(P):
    return _i(_u_base(P), 1.0 + P.secret * 4.0 + P.dead * 2.0)


def _r_u_bounty(P):
    far = (P.cap_hops < 0) | (P.cap_hops >= 2)
    return _i(P.ex & ~P.is_cap & (P.traffic == 0) & (P.tier >= P.T["checkpoint"]) & (P.tier < P.T["city"]) & far & (P.fborder | P.dead | P.nbr_dead | P.dng["pirate"]), 1.0 + P.dng["pirate"] * 4.0)


def _r_u_gate_hole(P):
    gate = P.svc["customs"] | P.choke                                                      # the hole is in the fence BESIDE a gate: a quiet system next to a customs / choke post
    far = (P.cap_hops < 0) | (P.cap_hops >= 2)
    return _i(P.ex & ~P.is_cap & (P.traffic == 0) & far & (P.nb(gate) | gate) & (P.tier < P.T["city"]))


def _r_u_smuggle(P):
    return _i(P.ex & ~P.is_cap & (P.tier < P.T["city"]) & (P.fborder | P.contact) & (P.traffic == 0), 1.0 + P.dng["smuggle"] * 10.0)


# frontier (armband only): the unexplored ring
def _fr(P):
    return P.armband & ~P.ex


def _r_f_signal(P):
    return _i(_fr(P), 1.0 + (P.odd_k == "signal_source") * 20.0 + np.isin(P.star_k, ["pulsar", "magnetar"]) * 6.0)


def _r_f_anomaly(P):
    return _i(_fr(P), 1.0 + np.isin(P.odd_k, ["time_anomaly", "megastructure", "ancient_ruin_world", "terraformed_relic"]) * 20.0 + (P.feat_k == "wormhole_gate") * 12.0)


def _r_f_rumour(P):
    return _i(_fr(P) & P.fr_end, 1.0 + P.deg)


def _r_f_wreck(P):
    return _i(_fr(P), 1.0 + (P.odd_k == "lost_fleet") * 25.0 + (P.odd_k == "derelict_station") * 15.0 + P.dead * 1.0)


# natural (card info)
def _r_habitable(P):
    return _i(P.ex & (P.tier == 0) & (P.score >= 0.75) & ~P.lethal & ~P.forbid & P.inmain, P.score ** 2)


def _r_nat(P, sel):
    return _i(P.ex & sel)[0], None, "all"


def _r_ion_storm(P):
    hz = P.haz[:, 0].astype(np.float64) + P.haz[:, 1]            # radiation + flare
    return _i(P.ex & (hz >= 3), hz)


RULES = {
    "capital": _r_capital, "sector_admin": _r_sector_admin, "census": _r_census, "hub_top": _r_hub_top, "junction": _r_junction, "civ_colony": _r_civ_colony,
    "civ_outpost": _r_civ_outpost, "civ_checkpoint": _r_civ_checkpoint, "svc_repair": _r_svc_repair, "civ_medical": _r_civ_medical, "svc_customs": _r_svc_customs,
    "choke_all": _r_choke_all, "route_node": _r_route_node, "pirate_zone": _r_pirate_zone, "hazard_zone": _r_hazard_zone, "restricted_zone": _r_restricted,
    "scenic": _r_scenic, "civ_academy": _r_civ_academy, "relay_node": _r_relay_node, "inhabited_route": _r_inhabited_route, "job_board": _r_job_board,
    "explorers": _r_explorers, "ship_market": _r_ship_market, "civ_shrine": _r_civ_shrine, "refugee_zone": _r_refugee, "derelict": _r_derelict, "shipwreck": _r_shipwreck,
    "freeport": _r_freeport, "toll_gate": _r_toll_gate, "signal_dead": _r_signal_dead, "independent": _r_independent, "disputed": _r_disputed, "dmz": _r_dmz,
    "no_contact": _r_no_contact, "mine_claim": _r_mine_claim, "ore_free": _r_ore_free, "res_gas": _r_res_gas, "res_food": _r_res_food, "res_energy": _r_res_energy,
    "depot": _r_depot, "corp_lab": _r_corp_lab, "shipyard": _r_shipyard, "price_market": _r_price_market, "corp_city": _r_corp_city, "finance": _r_finance,
    "bonded": _r_bonded, "unsold_survey": _r_unsold_survey, "police": _r_police, "prison": _r_prison, "quarantine": _r_quarantine, "nature_reserve": _r_nature_reserve,
    "secret_site": _r_secret_site, "odd_ruins": _r_odd_ruins, "embassy": _r_embassy, "naval_base": _r_naval_base, "court": _r_court, "safehouse": _r_safehouse,
    "political_camp": _r_political_camp, "strategic_reserve": _r_strategic_reserve, "weather_station": _r_weather_station, "border_post": _r_border_post,
    "near_choke": _r_near_choke, "fort": _r_fort, "arsenal": _r_arsenal, "contact_post": _r_contact_post, "battlefield": _r_battlefield, "fuel_cache": _r_fuel_cache,
    "mil_yard": _r_mil_yard, "supply_node": _r_supply_node, "training": _r_training, "enemy_intel": _r_enemy_intel, "enemy_weak": _r_enemy_weak,
    "u_den": _r_u_den, "u_market": _r_u_market, "u_forger": _r_u_forger, "u_stash": _r_u_stash, "u_bounty": _r_u_bounty, "u_gate_hole": _r_u_gate_hole,
    "u_smuggle": _r_u_smuggle, "f_signal": _r_f_signal, "f_anomaly": _r_f_anomaly, "f_rumour": _r_f_rumour, "f_wreck": _r_f_wreck, "habitable_empty": _r_habitable,
    "nat_nebula": lambda P: _r_nat(P, np.isin(P.feat_k, ["star_forming_nebula", "dark_nebula", "planetary_nebula", "supernova_remnant"])),
    "nat_neutron": lambda P: _r_nat(P, P.star_k == "neutron_star"), "nat_pulsar": lambda P: _r_nat(P, P.star_k == "pulsar"),
    "nat_magnetar": lambda P: _r_nat(P, P.star_k == "magnetar"), "nat_blackhole": lambda P: _r_nat(P, P.star_k == "black_hole_stellar"),
    "nat_rogue": lambda P: _r_nat(P, P.feat_k == "rogue_planet"), "ion_storm": _r_ion_storm,
}
# an exclusion between two marks that must not share a system (a free-for-all would put a DMZ on every dispute)
EXCLUDE = {"dmz": ["disputed"]}


def _pick(seed, tid, idx, w, k):
    if k >= len(idx):
        return np.arange(len(idx))
    u = np.maximum(nprng(seed, "marks", tid).random(len(idx)), 1e-12)
    ww = np.ones(len(idx)) if w is None else np.maximum(np.asarray(w, dtype=np.float64), 1e-9)
    key = np.log(u) / ww
    return np.sort(np.argpartition(-key, k - 1)[:k])


class Marks:
    def __init__(self, sys_, ti, fac, info, tids):
        self.sys, self.ti, self.fac = sys_, ti, fac
        self.info = info
        self.tids = tids

    def rows(self, tid=None):
        if tid is None:
            return range(len(self.sys))
        j = self.tids.index(tid)
        return np.nonzero(self.ti == j)[0]


def _build(c) -> Marks:
    g, cg, seed = c.g, c.cg, c.seed
    P = _prep(g, cg)
    C = _cat()
    mult = mults(c.pack)
    nsurv = int(P.ex.sum())
    tids = [t["id"] for t in C["types"]]
    S, T, F = [], [], []
    info = {}
    placed = {}
    for j, t in enumerate(C["types"]):
        tid = t["id"]
        if t.get("temp"):
            info[tid] = {"n": 0, "target": None, "pool": 0, "reason": "temp_from_news"}
            continue
        if t.get("armband_only") and not P.armband:
            info[tid] = {"n": 0, "target": 0, "pool": 0, "reason": "needs_armband_frontier"}
            continue
        res = RULES[t["rule"]](P)
        idx, w, mode = res[0], res[1], (res[2] if len(res) > 2 else "pick")
        obs = res[3] if len(res) > 3 else None
        if len(idx) and tid in EXCLUDE:
            keep = np.ones(len(idx), bool)
            for ot in EXCLUDE[tid]:
                s = placed.get(ot)
                if s is not None:
                    keep &= ~np.isin(idx, s)
            idx = idx[keep]
            w = None if w is None else w[keep]
        pool = int(len(idx))
        if mode == "all":
            target, sel = pool, np.arange(pool)
        else:
            target = int(round((t["count"] or 0) * nsurv / UNIT * mult.get(t["group"], 1.0)))
            sel = _pick(seed, tid, idx, w, target) if target > 0 and pool else np.zeros(0, int)
        sys_ = idx[sel].astype(np.int64)
        fac = (P.own[sys_] if obs is None else np.asarray(obs)[sel]).astype(np.int32)
        placed[tid] = sys_
        S.append(sys_)
        T.append(np.full(len(sys_), j, np.int16))
        F.append(fac)
        reason = None
        if len(sys_) == 0:
            reason = "mult_zero" if (mode != "all" and mult.get(t["group"], 1.0) == 0) else "no_candidates"
        elif mode != "all" and pool < target:
            reason = f"pool_short:{pool}"
        info[tid] = {"n": int(len(sys_)), "target": None if mode == "all" else target, "pool": pool, "reason": reason}
    S = np.concatenate(S) if S else np.zeros(0, np.int64)
    T = np.concatenate(T) if T else np.zeros(0, np.int16)
    F = np.concatenate(F) if F else np.zeros(0, np.int32)
    o = np.lexsort((F, T, S))
    return Marks(S[o].astype(np.int32), T[o], F[o], info, tids)


def _key(c) -> str:
    raw = json.dumps({"v": VERSION, "gk": GX.cache_key(c.seed, int(c.rules["n_systems"]), c.pack, c.rules.get("params")), "cat": _cat(), "mult": mults(c.pack),
                      "civ": CV.cache_key(c.g, c.pack)}, sort_keys=True, default=str)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


def marks_of(c) -> Marks:
    """the placed marks of Ctx c: memory-cached on the Ctx, and on disk beside the galaxy"""
    m = getattr(c, "_marks", None)
    if m is not None:
        return m
    cp = Path(c.db) / "Cache" / W.DIRN / c.seed / f"marks_{_key(c)}.npz"
    if cp.exists():
        try:
            z = np.load(cp, allow_pickle=False)
            m = Marks(z["sys"], z["ti"], z["fac"], json.loads(str(z["info"])), [t["id"] for t in _cat()["types"]])
        except Exception:
            cp.unlink(missing_ok=True)
            m = None
    if m is None:
        with ADJ.using(c.pack):
            m = _build(c)
        try:
            cp.parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(str(cp) + ".tmp.npz")
            np.savez(tmp, sys=m.sys, ti=m.ti, fac=m.fac, info=np.array(json.dumps(m.info, ensure_ascii=False)))
            tmp.replace(cp)
        except Exception:
            pass
    c._marks = m
    return m


def counts(db) -> dict:
    return marks_of(W.ctx(db)).info


# ── news (temporary marks) ──────────────────────────────────────────────────────────────────────
def _news_rows(db, now_min=None) -> list:
    """[{type, sys, faction, t_min, expires, facts}] alive at now_min (None = at the newest fact). Only what LIVINGWORLD already holds:
    the facts of World/facts.jsonl whose people stand in a cosmos system, and the realm values of the towns. No fact is made up here."""
    from ..scene import Save
    from .. import knows as KN
    c = W.ctx(db)
    save = Save(db)
    C = _cat()
    src = C.get("news") or {}
    ttl = {t["id"]: int(t.get("ttl_min") or 0) for t in C["types"] if t.get("temp")}
    out = []
    try:
        fs = list(KN.facts(db).values())
    except Exception:
        fs = []
    if now_min is None:
        now_min = max([int(f["t_min"]) for f in fs] or [0])
    from .. import media as MD
    place_sys = {}

    def sys_of_fact(f):
        pl = MD.place_of_fact(save, f)
        if not pl:
            return None
        if pl not in place_sys:
            try:
                place_sys[pl] = W.sys_of(save, pl)
            except Exception:
                place_sys[pl] = None
        return place_sys[pl]
    for tid, spec in src.items():
        for rule in (spec.get("facts") or []):
            kinds = set(rule["kinds"])
            by = {}
            for f in sorted(fs, key=lambda f: (int(f["t_min"]), f["id"])):
                if f.get("kind") in kinds and f.get("weight") == "big":
                    s = sys_of_fact(f)
                    if s is not None and 0 <= int(s) < c.g.n:
                        by.setdefault(int(s), []).append(f)
            win = int(rule.get("window_days", 1)) * 1440
            need = int(rule.get("min_count", 1))
            for s, lst in by.items():
                for k in range(len(lst) - need + 1):
                    grp = lst[k:k + need]
                    if int(grp[-1]["t_min"]) - int(grp[0]["t_min"]) <= win:
                        t0 = int(grp[-1]["t_min"])
                        exp = t0 + ttl.get(tid, 0)
                        if t0 <= now_min <= exp:
                            out.append({"type": tid, "sys": s, "faction": int(c.g.owner[s]), "t_min": t0, "expires": exp, "facts": [f["id"] for f in grp]})
                        break
        vals = spec.get("values") or []
        if vals:
            try:
                from .. import realm as RL
                for kind, oid in RL.owners(save):
                    if kind != "place":
                        continue
                    st = RL.values_of(save, "place", oid)
                    for r in vals:
                        v = st.get(r["id"])
                        if v is None:
                            continue
                        v = float(v)
                        if (r["op"] == ">=" and v >= r["v"]) or (r["op"] == "<=" and v <= r["v"]):
                            s = W.sys_of(save, oid)
                            if s is not None and 0 <= int(s) < c.g.n:
                                out.append({"type": tid, "sys": int(s), "faction": int(c.g.owner[s]), "t_min": int(now_min), "expires": int(now_min) + ttl.get(tid, 0), "facts": []})
                                break
            except Exception:
                pass
    seen, uniq = set(), []
    for r in out:
        k = (r["type"], r["sys"])
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def news_marks(db, now_min=None) -> list:
    """the temporary marks alive at now_min, as mark rows (temp: True, expires in game minutes)"""
    C = _cat()
    by = {t["id"]: t for t in C["types"]}
    out = []
    for r in _news_rows(db, now_min):
        t = by[r["type"]]
        out.append({"type": r["type"], "sys": r["sys"], "faction": r["faction"], "tiers": list(t["tiers"]), "temp": True, "t_min": r["t_min"], "expires": r["expires"],
                    "facts": r["facts"], "hook": t.get("hook")})
    return out


# ── the API ─────────────────────────────────────────────────────────────────────────────────────
def _row(C_by, m, r) -> dict:
    t = C_by[m.tids[int(m.ti[r])]]
    return {"type": t["id"], "sys": int(m.sys[r]), "faction": int(m.fac[r]), "tiers": list(t["tiers"]), "natural": bool(t.get("natural"))}


def all(db, now_min=None) -> list:
    """every placed mark [{type, sys, faction, tiers, natural}] (+ the news marks alive at now_min when given)"""
    m = marks_of(W.ctx(db))
    by = {t["id"]: t for t in _cat()["types"]}
    out = [_row(by, m, r) for r in range(len(m.sys))]
    if now_min is not None:
        out += news_marks(db, now_min)
    return out


def _allowed(db, holders):
    """({type: [(tier, faction|None-for-any)]}) what the held maps (+ the implicit public one) show"""
    from . import maptiers as MT
    tab = MT.table(db)
    allow = {}

    def add(tier, f):
        row = tab["tiers"].get(tier) or {}
        for tid in row.get("marks") or []:
            allow.setdefault(tid, set()).add(None if not row.get("per_faction") else (int(f) if f is not None else -9))
    if "public" in tab["tiers"]:
        add("public", None)
    for h in holders or []:
        f = h.get("faction")
        for t in MT._stack(tab, h["tier"]):
            add(t, f)
    return allow


def visible(db, holders, known=None, pc_facts=None, now_min=None, author=False, only=None) -> list:
    """the marks the held maps show. holders = the held-map entries ({tier, faction}); `known` = bool[n] of the systems the PC knows (armband: from maptiers).
    Rules: public sees only the types of the public tier · a per-faction tier shows ITS faction's marks and the unowned systems' · military A never sees B's ·
    government never sees a military-only type · frontier marks need the system to be known · a news mark needs the PC to know one of its facts (pc_facts).
    Natural features are never here (card info: of_system). `only` = a set / array of system ids to look at (the screen asks for the systems in view)."""
    c = W.ctx(db)
    m = marks_of(c)
    by = {t["id"]: t for t in _cat()["types"]}
    if known is None and not author:
        from . import maptiers as MT
        known = MT.known_system_mask(c, holders or [], db)
    allow = None if author else _allowed(db, holders)
    out = []
    rows = range(len(m.sys)) if only is None else np.nonzero(np.isin(m.sys, np.asarray(list(only), dtype=np.int64)))[0].tolist()
    for r in rows:
        t = by[m.tids[int(m.ti[r])]]
        if t.get("natural"):
            continue                                    # natural features are card info, not tier marks
        s = int(m.sys[r])
        if not author:
            if known is not None and not known[s]:
                continue
            fs = allow.get(t["id"])
            if not fs:
                continue
            f = int(m.fac[r])
            if None not in fs and not (f in fs or f < 0):
                continue
        out.append(_row(by, m, r))
    if now_min is not None:
        for r in news_marks(db, now_min):
            if only is not None and r["sys"] not in only:
                continue
            if author:
                out.append(r)
                continue
            fs = allow.get(r["type"])
            if not fs or (known is not None and not known[r["sys"]]):
                continue
            if r["facts"] and pc_facts is not None and (set(r["facts"]) & set(pc_facts)):
                out.append(r)
    return out


def _hop_set(c, near, hops):
    P_ip, P_ind, _ = CV._csr_lists(c.g)
    d = CV._hops(c.g.n, P_ip, P_ind, [int(near)], int(hops) if hops is not None else 99)
    return d


def hooks(db, near=None, hops=None, now_min=None) -> list:
    """the marks a quest can hang on: [{type, sys, tier, tiers, faction, hook}]. Author side: no secrecy filter (the quest system
    decides what the PC may learn). near + hops: only systems within that many jumps of `near`."""
    c = W.ctx(db)
    m = marks_of(c)
    by = {t["id"]: t for t in _cat()["types"]}
    d = None if near is None else _hop_set(c, near, hops)
    out = []
    for r in range(len(m.sys)):
        t = by[m.tids[int(m.ti[r])]]
        if not t.get("hook"):
            continue
        s = int(m.sys[r])
        if d is not None and d[s] < 0:
            continue
        out.append({"type": t["id"], "sys": s, "tier": (t["tiers"] or [None])[0], "tiers": list(t["tiers"]), "faction": int(m.fac[r]), "hook": t["hook"]})
    for r in news_marks(db, now_min):
        if not r.get("hook") or (d is not None and d[r["sys"]] < 0):
            continue
        out.append({"type": r["type"], "sys": r["sys"], "tier": (r["tiers"] or [None])[0], "tiers": r["tiers"], "faction": r["faction"], "hook": r["hook"], "temp": True,
                    "expires": r["expires"]})
    return out


def of_system(db, i, holders, known=None, pc_facts=None, now_min=None, author=False) -> dict:
    """the system card: {"marks": [the marks the held maps show here], "natural": [the natural features of the system]}"""
    i = int(i)
    c = W.ctx(db)
    m = marks_of(c)
    by = {t["id"]: t for t in _cat()["types"]}
    lo, hi = np.searchsorted(m.sys, i, "left"), np.searchsorted(m.sys, i, "right")
    nat = []
    for r in range(int(lo), int(hi)):
        t = by[m.tids[int(m.ti[r])]]
        if t.get("natural"):
            nat.append({"type": t["id"], "th": t["th"], "icon": t["icon"]})
    vis = visible(db, holders, known=known, pc_facts=pc_facts, now_min=now_min, author=author, only={i})
    for x in vis:
        x["th"], x["icon"] = by[x["type"]]["th"], by[x["type"]]["icon"]
    return {"marks": vis, "natural": nat}


def type_table(ids) -> list:
    """the compact type table the screen sends once: [[id, icon, th, zoom_ly]] in the order of `ids`"""
    by = {t["id"]: t for t in _cat()["types"]}
    return [[i, by[i]["icon"], by[i]["th"], by[i]["zoom_ly"]] for i in ids]
