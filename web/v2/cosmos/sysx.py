"""SPACE3D S4 (12-19) · what the 3D system screen needs beyond `stellar.build_system`: orbit tilt, rings, moon sizes and names, companion stars,
the special systems of the v2 sample (accreting / quiet black hole, star-forming nursery) and the galactic core. Derived BESIDE the built system, never
inside it - a built system is byte-identical to before (the 12-19 baseline test), a campaign that already exists does not move. Pure and deterministic
(seedrng streams named "sysx"); reads nothing of a save. Numbers: data/cosmos/stellar_gen.json -> "sysx" (+ the pack's extra.stellar_gen override).

    sysx.extras(sysd, feature=None, oddity=None, pack=None)   {"v", "star": {special, companions, ...}, "bodies": {id: {incl, node, ring, moons}}, "belts", "trojans",
                                                                "lagrange", "comets", "derelict", "edge_au", "emergence"}   (everything the screen draws)
    sysx.special(sysd, feature=None, pack=None)               None | {"kind": "bh_accreting"|"bh_quiet"|"nursery", ...}   (forced inputs allowed: tests call it directly)
    sysx.companions(sysd, pack=None)                          [{id: "B"|"C", kind, class, mass_sun, sep_au, ...}]
    sysx.core(g)                                              the galactic core of an ARMBAND galaxy (an off-band object, not a playable system) | None for a disc
"""
import math

from . import adjust as ADJ, stellar
from .seedrng import rng

VERSION = 1
ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV XVI XVII XVIII XIX XX".split()
SPECIAL_KINDS = ("bh_accreting", "bh_quiet", "nursery")
MOON_KINDS = ("habitable_moon", "methane_moon", "subsurface_ocean_moon", "volcanic_moon", "ice_moon", "rock_moon")


def _cfg(pack=None) -> dict:
    return stellar._cfg(pack)["sysx"]


def _u(r, lo, hi):
    return lo + (hi - lo) * r.random()


def _class_of_mass(m, C):
    for k in ("M", "K", "G", "F", "A"):
        if m < C["class_mass_sun"][k][1]:
            return k
    return "B" if m < C["class_mass_sun"]["B"][1] else "O"


# ── companions (multiplicity: the B / C stars) ──────────────────────────────────────────────────
def companions(sysd, pack=None) -> list:
    """the companion stars of a multiple system: kind / class / mass from the primary's mass, separation from the built system's own `multiplicity.sep_au`"""
    with ADJ.using(pack):
        return _companions(sysd, pack)


def _companions(sysd, pack):
    C = _cfg(pack)["companion"]
    col = _cfg(pack)["color"]
    mult = sysd.get("multiplicity") or {}
    kind = mult.get("kind") if isinstance(mult, dict) else mult
    if kind in (None, "single_star"):
        return []
    seed, sid = sysd["seed"], sysd["id"]
    star = sysd["star"]
    r = rng(seed, "sysx", sid, "companions")
    n = 2 if kind in ("hierarchical_triple", "chaotic_triple") else 1
    sep = mult.get("sep_au") if isinstance(mult, dict) else None
    if sep is None:
        sep = _u(r, *C["chaotic_sep_au"])
    out = []
    pm = max(float(star.get("mass_sun") or 1.0), 0.1)
    for j in range(n):
        q = _u(r, *C["mass_ratio"])
        m = round(max(0.08, min(pm * q, 16.0)), 3)
        cls = _class_of_mass(m, C)
        if j == 0:
            a = float(sep)
        elif kind == "hierarchical_triple":
            a = _u(r, *C["inner_pair_sep_au"])                                # C circles B
        else:
            a = float(sep) * _u(r, 0.6, 1.9)
        e = round(_u(r, *C["ecc"]), 3)
        P = stellar.period_days(a, pm + m, None) if a > 0 else None
        out.append({"id": "BC"[j], "of": "A" if (j == 0 or kind != "hierarchical_triple") else "B", "kind": "star_" + cls.lower(), "class": cls, "mass_sun": m,
                    "color": col[cls], "sep_au": round(a, 4), "ecc": e, "period_days": P, "angle0_deg": round(_u(r, 0, 360), 2)})
    return out


# ── the special systems ─────────────────────────────────────────────────────────────────────────
def special(sysd, feature=None, pack=None):
    """None, or the data of one of the three special systems. `feature` = the galaxy's deep-space feature of the system (the caller passes it; a test may force it)."""
    with ADJ.using(pack):
        return _special(sysd, feature, pack)


def _special(sysd, feature, pack):
    S = _cfg(pack)
    star = sysd["star"]
    seed, sid = sysd["seed"], sysd["id"]
    if star.get("kind") == "black_hole_stellar":
        B = S["black_hole"]
        r = rng(seed, "sysx", sid, "bh")
        mult = sysd.get("multiplicity") or {}
        mk = mult.get("kind") if isinstance(mult, dict) else mult
        comps = _companions(sysd, pack)
        mass = max(float(star.get("mass_sun") or 5.0), 1.0)
        rs_au = 2.953 * mass / 1.495978707e8                               # Schwarzschild radius in AU (2.953 km per solar mass)
        if comps and mk in B["accrete_mults"]:
            c0 = comps[0]
            comp_kind = B["companion_kind"]
            sep = float(c0["sep_au"])
            outer = max(min(sep * B["disc_outer_frac_of_sep"], _u(r, *B["disc_outer_au"])), 0.01)
            inner = max(rs_au * B["isco_rs"], outer * 0.02)
            return {"kind": "bh_accreting", "mass_sun": round(mass, 3), "rs_au": rs_au,
                    "disc": {"inner_au": round(inner, 6), "outer_au": round(outer, 5), "tilt_deg": round(_u(r, 0, 35), 1)},
                    "jet": {"length_au": round(_u(r, *B["jet_length_au"]), 2), "half_angle_deg": round(_u(r, 3, 9), 1)},
                    "companion": dict(c0, kind=comp_kind, **{"class": "B", "color": _cfg(pack)["color"]["B"], "mass_sun": round(_u(r, *B["companion_mass_sun"]), 2)}),
                    "stream": {"from": "B", "to": "disc", "width_frac": round(_u(r, 0.04, 0.1), 3)}}
        return {"kind": "bh_quiet", "mass_sun": round(mass, 3), "rs_au": rs_au,
                "lens_ring": {"radius_rs": round(_u(r, *B["lens_ring_rs"]), 2), "einstein_au": round(rs_au * _u(r, 2.4, 2.9), 8)}}
    N = S["nursery"]
    cls = star.get("class")
    if feature == N["feature"] and (cls in N["classes"] or int(star.get("stage", 9)) <= N["young_stage_max"]):
        r = rng(seed, "sysx", sid, "nursery")
        fog = _u(r, *N["fog_radius_au"])
        edge = max(float(sysd.get("edge_au") or 1.0), 1.0)
        outer = edge * 0.9
        inner = max(edge * N["disc_inner_frac"], 0.05)
        aus = sorted(float(b["au"]) for b in sysd.get("bodies", []) if b.get("au"))
        if aus:                                                           # a planet already formed: its orbit is a swept gap
            gaps = [[round(a * 0.93, 4), round(a * 1.07, 4)] for a in aus]
        else:                                                             # no planets yet: gaps where they are forming
            gaps = []
            for _ in range(int(_u(r, N["gap_count"][0], N["gap_count"][1] + 0.999))):
                a = inner * (outer / inner) ** _u(r, 0.15, 0.95)
                w = _u(r, *N["gap_width_frac"])
                gaps.append([round(a * (1 - w), 4), round(a * (1 + w), 4)])
            gaps.sort()
        return {"kind": "nursery", "fog_au": round(fog, 1), "disc": {"inner_au": round(inner, 4), "outer_au": round(outer, 3), "gaps": gaps}, "planets_yet": bool(aus),
                "reasons": ["nursery_nebula_star"]}
    return None


# ── the galactic core (an armband galaxy only) ──────────────────────────────────────────────────
def core(g, pack=None):
    """the supermassive black hole + S-stars of an armband galaxy: ONE off-band object (not a system, no id in the lane graph). A disc galaxy has none.
    A catalogue star kind 'supermassive' would be a real system - none exists, so this is always the off-band object."""
    if getattr(g, "explored", None) is None:
        return None
    with ADJ.using(pack):
        S = _cfg(pack)["core"]
        r = rng(g.seed, "sysx", "core")
        mass = _u(r, *S["mass_msun"])
        rs_au = 2.953 * mass / 1.495978707e8
        bd = (g.meta.get("backdrop") or {})
        ang = float(bd.get("rot0", 0.0))
        dist = float(g.meta.get("radius_ly") or 1000.0) * S["dist_radii"]
        stars = []
        for k in range(int(S["s_star_count"])):
            a = math.exp(_u(r, math.log(S["s_a_au"][0]), math.log(S["s_a_au"][1])))
            stars.append({"id": f"S{k + 1}", "a_au": round(a, 1), "ecc": round(_u(r, *S["s_ecc"]), 3), "period_yr": round(math.sqrt(a ** 3 / mass), 2),
                          "incl_deg": round(_u(r, 0, 180), 1), "node_deg": round(_u(r, 0, 360), 1), "angle0_deg": round(_u(r, 0, 360), 1),
                          "class": "B" if r.random() < 0.7 else "O"})
        return {"kind": "smbh", "th": "แกนกาแล็กซี", "mass_sun": round(mass), "rs_au": rs_au, "bearing_rad": round(ang, 4), "dist_ly": round(dist, 1),
                "pos_ly": [round(dist * math.cos(ang), 1), round(dist * math.sin(ang), 1)], "s_stars": stars, "playable": False}


# ── per-body + per-object extras ────────────────────────────────────────────────────────────────
def _body_extra(sysd, b, S):
    seed, sid = sysd["seed"], sysd["id"]
    r = rng(seed, "sysx", sid, "body", b["id"])
    I = S["incl"]
    out_i = _u(r, *I["outlier_deg"]) if r.random() < I["outlier_chance"] else _u(r, *I["planet_deg"])
    ex = {"incl": round(out_i * (1 if r.random() < 0.5 else -1), 2), "node": round(_u(r, 0, 360), 1), "ring": None}
    if b.get("rings"):
        R = S["ring"]
        ex["ring"] = {"inner": round(_u(r, *R["inner_radii"]), 2), "outer": round(_u(r, *R["outer_radii"]), 2), "tilt_deg": round(_u(r, *R["tilt_deg"]), 1),
                      "kind": R["kind_by_zone"].get(b.get("zone") or "", "ice")}
    M = S["moon"]
    moons = []
    for j, m in enumerate(b.get("moons") or []):
        mr = rng(seed, "sysx", sid, "moon", m["id"])
        big = mr.random() < M["big_chance"].get(m["kind"], M["big_default"])
        row = {"id": m["id"], "kind": m["kind"], "big": bool(big), "radius_km": round(_u(mr, *(M["radius_km_big"] if big else M["radius_km_small"]))),
               "incl": round(_u(mr, *S["incl"]["moon_deg"]), 1), "orbit_radii": m.get("orbit_planet_radii"), "period_days": m.get("period_days"), "angle0_deg": m.get("angle0_deg")}
        if big:                                                        # a big moon is a named, clickable world with a surface map; a small one is a rock (no name)
            row["name"] = f'{b.get("name") or b["id"]} {ROMAN[j] if j < len(ROMAN) else j + 1}'
            row["surface_map"] = True
        elif mr.random() < M["irregular_small"]:
            row["irregular"] = True
        moons.append(row)
    ex["moons"] = moons
    return ex


def extras(sysd, feature=None, oddity=None, pack=None) -> dict:
    """everything the 3D screen draws that the built system does not already hold (see the module doc). Deterministic; a second call returns the same dict."""
    with ADJ.using(pack):
        S = _cfg(pack)
        seed, sid = sysd["seed"], sysd["id"]
        out = {"v": VERSION}
        sp = _special(sysd, feature, pack)
        out["star"] = {"special": sp, "companions": _companions(sysd, pack)}
        out["bodies"] = {b["id"]: _body_extra(sysd, b, S) for b in sysd["bodies"] if b.get("type", "planet") == "planet"}
        fl = stellar.frost_line(sysd["star"]["lum_form"])
        belts, trojans, lagr, comets, derelict = [], [], [], [], None
        for k, o in enumerate(sysd["objects"]):
            oid = o["id"]
            if oid in ("asteroid_belt", "dust_disc"):
                r = rng(seed, "sysx", sid, "belt", k)
                w = float(o.get("width_au") or 0.0)
                belts.append({"id": oid, "au": o["au"], "width_au": w, "au_to": o.get("au_to"), "kind": "dust" if oid == "dust_disc" else ("rock" if o["au"] < fl else "ice"),
                              "incl_spread_deg": round(_u(r, *S["incl"]["belt_spread_deg"]), 1), "rocks": int(_u(r, 40, 120)), "idx": k})
            elif oid == "trojans":
                trojans.append({"of": o.get("of"), "au": o["au"], "angle_offset_deg": o.get("angle_offset_deg")})
            elif oid == "lagrange_point":
                lagr.append({"of": o.get("of"), "au": o["au"], "angle_offset_deg": o.get("angle_offset_deg")})
            elif oid == "comets":
                r = rng(seed, "sysx", sid, "comet", o.get("n"))
                comets.append({"n": o.get("n"), "au": o["au"], "ecc": o.get("ecc"), "angle0_deg": o.get("angle0_deg"), "period_days": o.get("period_days"),
                               "incl": round(_u(r, *S["incl"]["comet_deg"]), 1), "node": round(_u(r, 0, 360), 1)})
            elif oid == "derelict_station":
                derelict = {"au": o["au"], "angle0_deg": o.get("angle0_deg")}
        out.update({"belts": belts, "trojans": trojans, "lagrange": lagr, "comets": comets, "derelict": derelict,
                    "edge_au": sysd["edge_au"], "emergence": {"au": (sysd.get("emergence") or {}).get("au"), "angle_deg": (sysd.get("emergence") or {}).get("angle_deg")}})
        return out
