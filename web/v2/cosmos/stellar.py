"""System layer (MAPGEN G2): one star system from (seed, galaxy system id) - lifecycle stage 0-5, zones stretched by sqrt(L),
the 7 system patterns, planets / moons / belts / comets, orbits that move with the game clock, the safe-jump edge where
a ship emerges, author pins. Deterministic (seedrng only), pure: nothing here reads or writes a save. Data: data/cosmos/
system_arch.json (+ stellar_gen.json for the numbers the catalog does not hold). Every notable value has a reason code.

    pack = packs.load_pack("spaceopera")
    sysd = stellar.build_system("pulsar-4127", 17, "star_g", pack)         # or stellar.from_galaxy(g, i, pack)
    stellar.positions(sysd, day=214)          -> {body_id: (x_au, y_au)}   same seed + day = same answer, day 0 != day 100
    stellar.emergence(sysd, day=214, target="b3") -> arrival point at the jump edge + fly-in time to the (moving) target
    stellar.build_system(..., pins=[{...}], additions=[{...}], confirm_additions=False)   pins never move (Q9)
"""
import copy
import json
import math
from functools import lru_cache
from pathlib import Path

from . import names
from .seedrng import rng

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
VERSION = 1
from . import adjust as ADJ
TAU = 2 * math.pi


@lru_cache(maxsize=1)
def _base_arch() -> dict:
    return json.loads((DATA / "system_arch.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _base_gen() -> dict:
    return json.loads((DATA / "stellar_gen.json").read_text(encoding="utf-8"))


def _arch(pack=None) -> dict:
    return ADJ.table("system_arch", _base_arch, pack=pack)


def _gen(pack=None) -> dict:
    return ADJ.table("stellar_gen", _base_gen, pack=pack)


def _cfg(pack) -> dict:
    """stellar_gen.json with the pack's extra.stellar_gen laid over it (COSMOSVAR: any registered number in it)"""
    return ADJ.table("stellar_gen", _base_gen, pack=pack)


def _u(r, lo, hi):
    return lo + (hi - lo) * r.random()


def _logu(r, lo, hi):
    lo, hi = max(lo, 1e-9), max(hi, 1e-9)
    return math.exp(_u(r, math.log(lo), math.log(hi)))


def _pick(r, weights: dict):
    ks = [k for k, w in weights.items() if w > 0]
    if not ks:
        return None
    tot = sum(weights[k] for k in ks)
    x = r.random() * tot
    for k in ks:
        x -= weights[k]
        if x <= 0:
            return k
    return ks[-1]


def _cls_of(kind_id: str):
    return kind_id.split("_")[1].upper() if kind_id.startswith("star_") and len(kind_id) == 6 else None


# ------------------------------------------------------------------------------------------------ the star
def star_of(seed, sys_id, star_kind, pack, context="arm_default") -> dict:
    """star + lifecycle stage. star_kind = catalog id (star_g / red_giant / pulsar ...)."""
    with ADJ.using(pack):
        return _star_of(seed, sys_id, star_kind, pack, context)


def _star_of(seed, sys_id, star_kind, pack, context="arm_default") -> dict:
    A, G = _arch(), _cfg(pack)
    r = rng(seed, "stellar", sys_id, "star")
    kinds = pack["catalog_kinds"]
    k = kinds.get(star_kind) or {}
    phase = "main_sequence"
    if star_kind in G["evolved"]:
        phase = "evolved_giant"
    elif star_kind in G["remnant"]:
        phase = "remnant"
    cls = _cls_of(star_kind)
    out = {"kind": star_kind, "th": k.get("th", star_kind), "class": cls, "phase": phase, "color": (k.get("look") or {}).get("color", "#ffe9a8")}
    reasons = []
    if phase == "main_sequence":
        s = k.get("star") or {"mass_sun": [0.8, 1.04], "lum_sun": [0.6, 1.5], "temp_k": [5200, 6000], "age_gyr": [8, 12]}
        lum = _logu(r, *s["lum_sun"])
        mass = _u(r, *s["mass_sun"])
        temp = _u(r, *s["temp_k"])
        w = dict(A["stage_rules"]["weights_by_context"].get(context) or A["stage_rules"]["weights_by_context"]["arm_default"])
        allowed = A["stage_rules"]["class_stage_allowed"].get(cls, [0, 1, 2, 3])
        ws = {n: w[f"s{n}"] for n in range(4) if n in allowed}
        if not ws or sum(ws.values()) <= 0:
            ws = {max(allowed): 1.0}
        stage = int(_pick(r, ws))
        if stage < max(allowed) and w.get(f"s{max(allowed)}", 0) > 0 and cls in ("O", "B", "A"):
            reasons.append("stage_class_too_old")
        reasons.append("stage_context_young" if stage < 3 and context != "arm_default" else "stage_context_old" if stage == 3 and context in ("globular_cluster", "inter_arm") else None)
        reasons = [c for c in reasons if c]
        if stage <= 2:
            lo, hi = A["life_stages"][stage]["age_myr"]
            age = _u(r, lo, hi) / 1000.0
        else:
            lo = 1.0
            hi = min(10.0, s["age_gyr"][1])
            if hi <= lo:
                lo, hi = 3.0, 10.0
            age = _u(r, lo, hi)
        lum_form = lum
        radius_au = 0.0
    else:
        s = G["evolved"][star_kind] if phase == "evolved_giant" else G["remnant"][star_kind]
        lum = _logu(r, max(s["lum"][0], 1e-9), max(s["lum"][1], 1e-8)) if s["lum"][1] > 0 else 0.0
        mass = _u(r, *s["mass"])
        temp = _u(r, *s["temp_k"])
        age = _u(r, *s["age_gyr"])
        lum_form = _logu(r, *s["progenitor_lum"])
        stage = 4 if phase == "evolved_giant" else 5
        radius_au = _u(r, *s["radius_au"]) if phase == "evolved_giant" else _u(r, *s["lost_inner_au"])
        reasons.append("star_giant_props" if phase == "evolved_giant" else "star_remnant_props")
    st = A["life_stages"][stage]
    out.update({"mass_sun": round(mass, 4), "lum_now": lum, "lum_form": lum_form, "temp_k": round(temp), "age_gyr": round(age, 4),
                "stage": stage, "stage_id": st["id"], "stage_th": st["th"], "engulf_au": radius_au})
    reasons += list(st["reasons"])
    out["reasons"] = reasons
    return out


# ------------------------------------------------------------------------------------------------ zones
def zones_for(lum: float) -> list:
    """zone template stretched by sqrt(L): real AU = multiplier x sqrt(lum)"""
    zt = _arch()["zone_template"]
    sq = math.sqrt(max(lum, 1e-12))
    return [{"id": z["id"], "th": z["th"], "au_from": z["from"] * sq, "au_to": z["to"] * sq, "reasons": list(z["reasons"]) + zt["reasons"],
             "planet_weights": z["planet_weights"]} for z in zt["zones"]]


def zone_of(zones, au):
    for z in zones:
        if z["au_from"] <= au < z["au_to"]:
            return z["id"]
    return "hot" if au < zones[0]["au_from"] else None


def hab_zone(lum):
    sq = math.sqrt(max(lum, 1e-12))
    lo, hi = _arch()["zone_template"]["habitable_sqrtL"]
    return lo * sq, hi * sq


def frost_line(lum):
    return _arch()["zone_template"]["frost_line_sqrtL"] * math.sqrt(max(lum, 1e-12))


# ------------------------------------------------------------------------------------------------ architecture
def _pick_arch(r, star, pack, metal):
    A = _arch()["architectures"]
    realism = pack["sliders_now"]["realism"] / 100.0
    w = {k: A["weights_game"][k] * (1 - realism) + A["weights_real"][k] * realism for k in A["weights_game"]}
    for k, m in (A["class_mult"].get(star.get("class")) or {}).items():
        w[k] *= m
    for k, m in (A["metal_mult"].get(metal) or {}).items():
        w[k] *= m
    return _pick(r, w)


def _arch_kind(arch_id):
    return next(k for k in _arch()["architectures"]["kinds"] if k["id"] == arch_id)


# ------------------------------------------------------------------------------------------------ one planet
def _classes(table: dict, x: float):
    for k, (lo, hi) in table.items():
        if lo <= x < hi:
            return k
    return list(table)[-1]


def _teq(lum, au, G):
    pt = G["planet_temp"]
    return pt["eq_const_k"] * (lum ** 0.25) / math.sqrt(max(au, 1e-6)) * (1 - pt["albedo"]) ** 0.25


def _make_planet(seed, sysid, idx, kind, au, star, G, pack, zone, stage, forced_reasons=(), ecc=None):
    PD = _arch()["planet_detail"]
    r = rng(seed, "stellar", sysid, "planet", idx)
    pk = PD["kinds"][kind]
    mass = _logu(r, *pk["mass_earth"])
    giant = kind in ("gas_giant", "hot_jupiter", "ice_giant")
    grav = _u(r, *pk["gravity_g"])
    rad = _u(r, *G["planet_radius"]["giant_earth_radii"]) if giant else mass ** G["planet_radius"]["rocky_exp"]
    why = {}
    reasons = list(forced_reasons)
    e = ecc if ecc is not None else _u(r, *G["orbit"]["ecc_default"])
    teq = _teq(star["lum_now"], au, G)
    mass_cls = _classes(PD["mass_classes"], mass)
    teq_cls = _classes(PD["temp_classes_k"], teq)
    # atmosphere
    atm_w = dict(PD["atmosphere"]["weights_by_mass"][mass_cls])
    if giant:
        atm = "methane" if kind == "ice_giant" else "thick_hot"
    else:
        if teq > 400:
            atm_w["breathable"] = 0.0
            atm_w["thin"] *= 0.3
        if teq < 150:
            atm_w["thick_hot"] = 0.0
        atm = _pick(r, atm_w) or "none"
    why["atmosphere"] = PD["atmosphere"]["values"][atm]["reason"]
    tsurf = teq + G["planet_temp"]["greenhouse_k"].get(atm, 0)
    t_cls = _classes(PD["temp_classes_k"], tsurf)
    # water
    if giant:
        water = "none"
    else:
        ww = dict(PD["water"]["weights_by_temp"][t_cls])
        if atm == "none":
            ww = {"none": 0.7, "polar_ice": 0.0, "ice_covered": ww.get("ice_covered", 0) * 0.5, "partial_sea": 0.0, "global_ocean": 0.0, "subsurface_ocean": ww.get("subsurface_ocean", 0) * 0.6}
        water = _pick(r, ww) or "none"
    why["water"] = PD["water"]["values"][water]["reason"]
    # habitable (temperature + water + air + stage)
    H = G["habitable"]
    hab_core = (not giant and kind in H["planet_kinds"] and t_cls in H["temp_class"] and water in H["water"] and atm in H["atmosphere"])
    habitable, hab_reason = False, None
    if giant:
        hab_reason = "hab_bad_air"
    elif stage not in H["stages"]:
        hab_reason = "hab_stage_dead" if stage == 5 else "hab_stage_young"
    elif t_cls in ("hot", "scorching"):
        hab_reason = "hab_too_hot"
    elif t_cls in ("frozen", "cold"):
        hab_reason = "hab_too_cold"
    elif water not in H["water"]:
        hab_reason = "hab_no_water"
    elif not hab_core:
        hab_reason = "hab_bad_air"
    else:
        habitable, hab_reason = True, "hab_temperate_wet"
    why["habitable"] = hab_reason
    # life (needs habitable + age; stage caps it)
    L = G["life"]
    life = "none"
    stage_cap = _arch()["life_stages"][stage]["life_max"]
    order = ["none", "microbe", "simple", "complex", "sapient"]
    if habitable and stage_cap != "none" and r.random() < L["chance_when_habitable"]:
        age = star["age_gyr"]
        for lv in ("microbe", "simple", "complex", "sapient"):
            if age >= L["min_age_gyr"][lv]:
                life = lv
        if life == "sapient" and r.random() > L["sapient_chance"]:
            life = "complex"
        if order.index(life) > order.index(stage_cap):
            life = stage_cap
        why["life"] = "life_needs_age_and_habitable"
    else:
        why["life"] = "life_stage_1_2_no_complex" if stage in (1, 2) else "life_needs_age_and_habitable"
    if atm == "breathable" and order.index(life) < order.index(PD["atmosphere"]["breathable_gate_life"]):
        atm = "thin"
        why["atmosphere"] = "atm_breathable_needs_life"
        tsurf = teq + G["planet_temp"]["greenhouse_k"]["thin"]
    elif atm != "breathable" and life in ("complex", "sapient") and habitable:
        atm = "breathable"
        why["atmosphere"] = "atm_breathable_needs_life"
        tsurf = teq + G["planet_temp"]["greenhouse_k"]["breathable"]
    t_cls = _classes(PD["temp_classes_k"], tsurf)
    if habitable and t_cls != "temperate":                      # the swap of air moved the temperature: re-judge honestly
        habitable, why["habitable"] = False, ("hab_too_hot" if tsurf > 320 else "hab_too_cold")
        life = "none"
        if atm == "breathable":                                 # no life -> no breathable air either
            atm, why["atmosphere"] = "thin", "atm_breathable_needs_life"
            tsurf = teq + G["planet_temp"]["greenhouse_k"]["thin"]
            t_cls = _classes(PD["temp_classes_k"], tsurf)
    bio = None
    if life != "none":
        opts = G["life"]["bio_by_level"][life]
        bio = opts[-1] if (life != "simple" or star["age_gyr"] >= 3.0) and (life != "complex" or star["age_gyr"] >= 4.3) else opts[0]
        if life == "complex" and star["age_gyr"] < 4.3:
            bio = "megafauna"
        why["bio"] = "life_bio_by_age"
    else:
        bio = "no_life"
    # rotation
    rot = PD["rotation"]
    locked = au < rot["tidal_lock_if_orbit_au_below"]
    if locked:
        day_h, rot_why = None, "rotation_tidal_locked"
    else:
        dcls = _pick(r, rot["day_length_weights"])
        day_h, rot_why = round(_u(r, *rot["day_length_hours"][dcls]), 1), "rotation_day_from_spin"
    tcls = _pick(r, rot["axial_tilt_weights"])
    tilt = round(_u(r, *rot["axial_tilt_deg"][tcls]), 1)
    why["rotation"] = rot_why
    mag = _pick(r, PD["magnetic_field"]["weights"])
    if mass < 0.5 and star["age_gyr"] > PD["magnetic_field"]["cold_core_age_gyr_small_planet"]:
        mag = "none"
        why["magnetic_field"] = "magfield_dead_core"
    elif mag == "none":
        why["magnetic_field"] = "magfield_none_radiation"
    rings = r.random() < PD["rings"]["chance"][kind]
    if rings:
        why["rings"] = "rings_giant_luck"
    surf = None
    from .surface import surface_kind_for
    body = {"kind": kind, "atmosphere": atm, "water": water, "rotation": {"locked": locked}, "terraformed": False}
    surf = surface_kind_for(body)
    body_reasons = {why[k] for k in why} | set(forced_reasons) | set(zone["reasons"] if zone else [])
    moons = _moons(seed, sysid, idx, kind, au, tsurf, teq_cls, star, G, PD, giant)
    for m in moons:
        body_reasons.update(m["reasons"])
    return {
        "id": f"p{idx}", "type": "planet", "kind": kind, "pinned": False,
        "au": au, "ecc": round(e, 4), "angle0_deg": round(_u(r, 0, 360), 3),
        "period_days": period_days(au, star["mass_sun"], G),
        "mass_earth": round(mass, 3), "radius_earth": round(rad, 3), "gravity_g": round(grav, 3),
        "gravity_class": _classes(PD["gravity_classes"], grav), "mass_class": mass_cls,
        "teq_k": round(teq), "temp_k": round(tsurf), "temp_class": t_cls, "zone": zone["id"] if zone else None,
        "atmosphere": atm, "water": water,
        "rotation": {"locked": locked, "day_hours": day_h, "axial_tilt_deg": tilt},
        "magnetic_field": mag, "rings": bool(rings), "life": life, "bio": bio,
        "habitable": habitable, "surface_kind": surf, "moons": moons, "why": why,
        "reasons": sorted(body_reasons),
    }


def period_days(au, star_mass, G=None):
    G = G or _gen()
    return round(G["orbit"]["period_days_at_1au"] * au ** 1.5 / math.sqrt(max(star_mass, 1e-6)), 3)


def _moons(seed, sysid, idx, kind, au, tsurf, teq_cls, star, G, PD, giant):
    r = rng(seed, "stellar", sysid, "moons", idx)
    lo, hi = PD["moons"]["count"][kind]
    n = int(_u(r, lo, hi + 0.999))
    out = []
    hz = hab_zone(star["lum_now"])
    for j in range(n):
        if giant and tsurf >= 0 and r.random() < 0.04 and hz[0] <= au <= hz[1] and star["stage"] in (3, 4):
            mk, why = "habitable_moon", "moon_of_giant_habitable"
        elif au < frost_line(star["lum_form"]) and not giant:
            mk, why = ("volcanic_moon", "moon_tidal_heating") if r.random() < 0.3 else ("rock_moon", "moon_airless_dome")
        elif giant and r.random() < 0.18:
            mk, why = "subsurface_ocean_moon", "moon_subice_sea"
        elif giant and tsurf < 160 and r.random() < 0.15:
            mk, why = "methane_moon", "moon_methane_lakes"
        elif tsurf < 230:
            mk, why = "ice_moon", "moon_ice_surface"
        else:
            mk, why = "rock_moon", "moon_airless_dome"
        out.append({"id": f"p{idx}m{j + 1}", "type": "moon", "kind": mk, "orbit_planet_radii": round(_logu(r, 3, 60), 1),
                    "period_days": round(_logu(r, 0.8, 80), 2), "angle0_deg": round(_u(r, 0, 360), 2), "reasons": [why, "moon_by_parent"]})
    return out


# ------------------------------------------------------------------------------------------------ build
def from_galaxy(g, i, pack=None, **kw) -> dict:
    from . import packs
    pack = pack or packs.load_pack(g.pack_id)
    s = g.system(i)
    return build_system(g.seed, i, s["star"], pack, multiplicity=s["multiplicity"], name=s["name"], **kw)


def build_system(seed, sys_id, star_kind, pack, multiplicity="single_star", context="arm_default", name=None,
                 pins=None, additions=None, confirm_additions=False, arrival_dir_deg=None, anchor=None) -> dict:
    """pins: author-fixed bodies (dicts with at least id, au; kind optional) - copied verbatim, never moved, generated
    bodies that would sit on their orbit step aside (reason pin_clears_orbit). additions: proposed new bodies - NOT applied unless
    confirm_additions=True (Q9). anchor (COSMOSVAR B2): an author-pinned jump point {"au", "angle_deg"} — never moved. Nothing here writes anywhere."""
    with ADJ.using(pack):
        return _build_system(seed, sys_id, star_kind, pack, multiplicity=multiplicity, context=context, name=name,
                             pins=pins, additions=additions, confirm_additions=confirm_additions,
                             arrival_dir_deg=arrival_dir_deg, anchor=anchor)


def _build_system(seed, sys_id, star_kind, pack, multiplicity="single_star", context="arm_default", name=None,
                  pins=None, additions=None, confirm_additions=False, arrival_dir_deg=None, anchor=None) -> dict:
    A, G = _arch(), _cfg(pack)
    star = star_of(seed, sys_id, star_kind, pack, context)
    stage = star["stage"]
    r = rng(seed, "stellar", sys_id, "layout")
    sysd = {"seed": seed, "id": sys_id, "name": name or names.make(seed, f"sys{sys_id}", "frontier_colony"), "star": star,
            "stage": stage, "stage_id": star["stage_id"], "stage_th": star["stage_th"], "multiplicity": multiplicity, "version": VERSION}
    reasons = list(star["reasons"]) + ["zone_scaled_by_luminosity"]
    zones = zones_for(star["lum_form"])
    sysd["zones"] = [{k: v for k, v in z.items() if k != "planet_weights"} for z in zones]
    sysd["frost_line_au"] = round(frost_line(star["lum_form"]), 4)
    sysd["frost_line_now_au"] = round(frost_line(star["lum_now"]), 4)
    sysd["hab_zone_au"] = [round(x, 4) for x in hab_zone(star["lum_now"])]
    sysd["hab_zone_form_au"] = [round(x, 4) for x in hab_zone(star["lum_form"])]
    metal = _pick(r, {"low": 0.25, "mid": 0.55, "high": 0.2})
    arch_id = _pick_arch(r, star, pack, metal)
    arch = _arch_kind(arch_id)
    reasons += list(arch["reasons"]) + (["arch_class_tilt"] if star.get("class") in (A["architectures"]["class_mult"]) else [])
    # multiplicity limits
    au_min, au_max, mult_info = 0.0, 1e9, {"kind": multiplicity}
    if multiplicity == "close_binary":
        sep = _u(r, *G["binary"]["close_sep_au"])
        au_min = 3.0 * sep * A["zone_template"]["binary_rules"]["p_type_min_mult_of_separation"] / 3.0
        mult_info["sep_au"] = round(sep, 3)
        reasons += ["binary_close_circumbinary", "binary_middle_unstable"]
    elif multiplicity in ("wide_binary", "hierarchical_triple"):
        sep = _u(r, *(G["binary"]["wide_sep_au"] if multiplicity == "wide_binary" else G["binary"]["hier_sep_au"]))
        au_max = A["zone_template"]["binary_rules"]["s_type_max_frac_of_separation"] * sep
        mult_info["sep_au"] = round(sep, 1)
        reasons += ["binary_middle_unstable"]
    elif multiplicity == "chaotic_triple":
        arch_id, arch = "debris_only", _arch_kind("debris_only")
        reasons += ["binary_triple_chaotic", "arch_debris_only"]
    sysd["multiplicity"] = mult_info
    sysd["arch"] = {"id": arch_id, "th": arch["th"], "metal": metal}
    # which planets (stage rules)
    bodies, objects, dropped = [], [], []
    wants_planets = stage in (2, 3, 4, 5)
    planned = []
    if wants_planets:
        for z in zones:
            lo, hi = arch["zone_fill"].get(z["id"], [0, 0])
            if hi <= 0:
                continue
            n = int(_u(r, lo, hi + 0.999))
            for i in range(n):
                au = z["au_from"] * (z["au_to"] / z["au_from"]) ** ((i + _u(r, 0.1, 0.9)) / n)
                kind = _pick(r, z["planet_weights"])
                planned.append([au, kind, z])
        if arch_id == "hot_jupiter_system":
            for p in planned:
                if p[2]["id"] == "hot":
                    p[1] = "hot_jupiter"
        cnt = arch["planet_count"]
        if len(planned) > cnt["max"] and cnt["max"] > 0:
            r.shuffle(planned)
            planned = planned[:cnt["max"]]
        planned.sort(key=lambda p: p[0])
    # stage 4 / 5: inner planets lost
    keep = []
    for au, kind, z in planned:
        if au < au_min or au > au_max:
            dropped.append({"au": round(au, 4), "kind": kind, "reasons": ["binary_middle_unstable"]})
            continue
        if stage == 4 and au < star["engulf_au"]:
            dropped.append({"au": round(au, 4), "kind": kind, "reasons": ["stage_4_engulfed"]})
            continue
        if stage == 5 and au < star["engulf_au"]:
            dropped.append({"au": round(au, 4), "kind": kind, "reasons": ["stage_5_lost_inner"]})
            continue
        keep.append((au, kind, z))
    if stage == 5 and keep and r.random() > G["remnant_planet_chance"]:
        for au, kind, z in keep:
            dropped.append({"au": round(au, 4), "kind": kind, "reasons": ["stage_5_lost_inner"]})
        keep = []
    # pins clear their orbit
    pins = [copy.deepcopy(p) for p in (pins or [])]
    clear = G["orbit"]["pin_clear_ratio"]
    pin_aus = [float(p["au"]) for p in pins if p.get("au") is not None and p.get("type", "planet") in ("planet", "belt")]
    final = []
    for au, kind, z in keep:
        if any(abs(au - pa) <= clear * max(au, pa) for pa in pin_aus):
            dropped.append({"au": round(au, 4), "kind": kind, "reasons": ["pin_clears_orbit"]})
            continue
        final.append((au, kind, z))
    hz_now = sysd["hab_zone_au"]
    for i, (au, kind, z) in enumerate(final, start=1):
        forced = []
        ecc = None
        giant_in = kind in ("gas_giant", "hot_jupiter") and au < sysd["frost_line_au"]
        if giant_in:
            forced.append("planet_migrated_inward")
        if arch_id == "eccentric_giant" and kind == "gas_giant":
            ecc = _u(rng(seed, "stellar", sys_id, "ecc", i), *G["orbit"]["ecc_eccentric_giant"])
            forced.append("orbit_eccentric_giant")
        b = _make_planet(seed, sys_id, i, kind, au, star, G, pack, z, stage, forced, ecc)
        bodies.append(b)
    # belts / comets / dust / extras
    objs = _objects(seed, sys_id, star, zones, arch, bodies, stage, G, A)
    objects += objs
    # pins verbatim
    for p in pins:
        p["pinned"] = True
        p.setdefault("type", "planet")
        p.setdefault("reasons", [])
        if "pin_fixed" not in p["reasons"]:
            p["reasons"].append("pin_fixed")
        if p["type"] == "planet":
            pr = rng(seed, "stellar", sys_id, "pin", p["id"])
            p.setdefault("angle0_deg", round(_u(pr, 0, 360), 3))
            p.setdefault("ecc", 0.0)
            p.setdefault("period_days", period_days(float(p["au"]), star["mass_sun"], G))
        bodies.append(p)
    # additions (Q9): only on explicit confirmation
    pending, rejected = [], []
    for a in (additions or []):
        a = copy.deepcopy(a)
        a.setdefault("type", "planet")
        conflict = a.get("au") is not None and any(abs(float(a["au"]) - pa) <= clear * max(float(a["au"]), pa) for pa in pin_aus)
        if conflict:
            a["reasons"] = (a.get("reasons") or []) + ["add_rejected_pin_conflict"]
            rejected.append(a)
        elif not confirm_additions:
            a["reasons"] = (a.get("reasons") or []) + ["add_needs_confirm"]
            pending.append(a)
        else:
            a["pinned"] = False
            a["reasons"] = (a.get("reasons") or []) + ["add_confirmed"]
            if a["type"] == "planet":
                pr = rng(seed, "stellar", sys_id, "add", a["id"])
                a.setdefault("angle0_deg", round(_u(pr, 0, 360), 3))
                a.setdefault("ecc", 0.0)
                a.setdefault("period_days", period_days(float(a["au"]), star["mass_sun"], G))
            bodies.append(a)
    bodies.sort(key=lambda b: (b.get("au") is None, b.get("au") or 0))
    for b in bodies:
        if not b.get("name"):
            b["name"] = names.make(seed, f"sys{sys_id}:{b['id']}", "frontier_colony")
    sysd["bodies"] = bodies
    sysd["objects"] = objects
    sysd["dropped"] = dropped
    sysd["pending_additions"] = pending
    sysd["rejected_additions"] = rejected
    # safe-jump edge + emergence point (Q10)
    E = G["emergence"]
    outer = max([b["au"] for b in bodies if b.get("au")] + [o["au"] for o in objects if o.get("au") and o["id"] in ("asteroid_belt", "trojans")] + [0.0])
    edge = max(E["edge_mult_outer"] * outer, E["edge_min_au_sqrtL"] * math.sqrt(max(star["lum_form"], 1e-12)))
    emax = E.get("edge_max_au")
    if emax is not None and float(emax) > 0:                 # COSMOSVAR B2 · optional cap (0 / unset = no cap)
        edge = min(edge, float(emax))
    ang = arrival_dir_deg if arrival_dir_deg is not None else _u(rng(seed, "stellar", sys_id, "emerge"), 0, 360)
    em_reasons = ["obj_emergence_edge", "obj_emergence_checks", "emergence_edge_flyin"]
    if isinstance(anchor, dict):                              # COSMOSVAR B2 · an author-pinned jump point (จุดตรึง) wins
        if anchor.get("au") is not None:
            try:
                edge = max(0.0, float(anchor["au"]))
            except Exception:
                pass
        if anchor.get("angle_deg") is not None:
            try:
                ang = float(anchor["angle_deg"])
            except Exception:
                pass
        em_reasons.append("anchor_pin")
    sysd["edge_au"] = round(edge, 4)
    sysd["emergence"] = {"au": round(edge, 4), "angle_deg": round(ang % 360, 3), "reasons": em_reasons}
    reasons += ["obj_emergence_edge", "obj_emergence_checks"]
    sysd["reasons"] = sorted(set(reasons))
    return sysd


def _objects(seed, sys_id, star, zones, arch, bodies, stage, G, A):
    r = rng(seed, "stellar", sys_id, "objects")
    objs = []
    zid = {z["id"]: z for z in zones}
    non = {o["id"]: o for o in A["non_planet_objects"]}
    allowed = set(A["life_stages"][stage]["objects"])

    def add(oid, au, **kw):
        o = {"id": oid, "type": "object", "au": round(au, 4), "reasons": list(non[oid]["reasons"]), "th": non[oid]["th"]}
        o.update(kw)
        objs.append(o)

    if "dust_disc" in allowed:
        add("dust_disc", zid["rock_belt"]["au_from"] * 0.5, au_to=round(zid["outer_ice_belt"]["au_to"], 3))
    if "asteroid_belt" in allowed and (arch["belts"].get("rock_belt") or stage in (1, 2)):
        z = zid["rock_belt"]
        add("asteroid_belt", math.sqrt(z["au_from"] * z["au_to"]), width_au=round(G["belts"]["width_ratio"] * z["au_to"], 4))
    if "asteroid_belt" in allowed and arch["belts"].get("outer_ice_belt") and stage >= 2:
        z = zid["outer_ice_belt"]
        add("asteroid_belt", math.sqrt(z["au_from"] * z["au_to"]), width_au=round(G["belts"]["width_ratio"] * z["au_to"], 4), th="แถบน้ำแข็งชั้นนอก")
    giants = [b for b in bodies if b["kind"] in ("gas_giant", "ice_giant")]
    if "trojans" in allowed and giants and r.random() < G["belts"]["trojan_chance"]:
        gnt = giants[int(r.random() * len(giants))]
        add("trojans", gnt["au"], of=gnt["id"], angle_offset_deg=60)
        if "lagrange_point" in allowed:
            add("lagrange_point", gnt["au"], of=gnt["id"], angle_offset_deg=-60)
    elif "lagrange_point" in allowed and bodies:
        gnt = bodies[int(r.random() * len(bodies))]
        add("lagrange_point", gnt["au"], of=gnt["id"], angle_offset_deg=60)
    if "comets" in allowed and arch["belts"].get("comet_cloud", True):
        lo, hi = G["belts"]["comet_count"]
        for j in range(int(_u(r, lo, hi + 0.999))):
            a = _logu(r, zid["outer_ice_belt"]["au_from"], zid["outer_ice_belt"]["au_to"] * 2)
            add("comets", a, ecc=round(_u(r, *G["orbit"]["ecc_comet"]), 3), angle0_deg=round(_u(r, 0, 360), 2), period_days=period_days(a, star["mass_sun"], G), n=j + 1)
    if "derelict_station" in allowed and r.random() < 0.5:
        base = bodies[int(r.random() * len(bodies))]["au"] if bodies else zid["habitable"]["au_from"]
        add("derelict_station", base * _u(r, 0.9, 1.1), angle0_deg=round(_u(r, 0, 360), 2))
    return objs


# ------------------------------------------------------------------------------------------------ orbits (game clock)
def _kepler(M, e, steps=8):
    E = M if e < 0.8 else math.pi
    for _ in range(steps):
        E -= (E - e * math.sin(E) - M) / (1 - e * math.cos(E))
    return E


def orbit_xy(au, ecc, angle0_deg, period, day, steps=8):
    """position (AU) on an ellipse with the star at one focus; mean anomaly = angle0 + 2*pi*day/period"""
    M = (math.radians(angle0_deg) + TAU * (day / period if period else 0.0)) % TAU
    E = _kepler(M, ecc, steps)
    x = au * (math.cos(E) - ecc)
    y = au * math.sqrt(max(1 - ecc * ecc, 0.0)) * math.sin(E)
    return x, y


def positions(sysd, day, pack=None) -> dict:
    """{body_id: (x_au, y_au)} for planets and orbiting objects at game day `day` (float). Pure function of (system, day)."""
    with ADJ.using(pack if pack is not None else ADJ.active_pack()):
        return _positions(sysd, day)


def _positions(sysd, day) -> dict:
    steps = _gen()["orbit"]["kepler_steps"]
    out = {}
    for b in sysd["bodies"]:
        if b.get("au") is None:
            continue
        out[b["id"]] = orbit_xy(float(b["au"]), float(b.get("ecc", 0.0)), float(b.get("angle0_deg", 0.0)), float(b.get("period_days") or 1.0), day, steps)
    for o in sysd["objects"]:
        if o["id"] == "comets":
            out[f"comet{o['n']}"] = orbit_xy(o["au"], o["ecc"], o["angle0_deg"], o["period_days"], day, steps)
        elif o["id"] in ("trojans", "lagrange_point") and o.get("of") in out:
            x, y = out[o["of"]]
            a = math.radians(o["angle_offset_deg"])
            out[f"{o['id']}@{o['of']}"] = (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))
        elif o["id"] == "derelict_station":
            period = period_days(o["au"], sysd["star"]["mass_sun"])
            out["derelict_station"] = orbit_xy(o["au"], 0.0, o["angle0_deg"], period, day, steps)
    return out


def emergence(sysd, day, target=None, speed_au_per_day=None, pack=None) -> dict:
    """where a ship emerges from the jump (safe edge) and, if `target` is a body id, the fly-in: the target moves while
    we fly, so the arrival is solved on the target's position at the arrival time (3 iterations)."""
    with ADJ.using(pack if pack is not None else ADJ.active_pack()):
        return _emergence(sysd, day, target=target, speed_au_per_day=speed_au_per_day)


def _emergence(sysd, day, target=None, speed_au_per_day=None) -> dict:
    G = _gen()["emergence"]
    sp = speed_au_per_day or G["speed_au_per_day"]
    em = sysd["emergence"]
    a = math.radians(em["angle_deg"])
    ex, ey = em["au"] * math.cos(a), em["au"] * math.sin(a)
    out = {"point_au": (ex, ey), "edge_au": em["au"], "speed_au_per_day": sp, "reasons": list(em["reasons"])}
    if target:
        body = next(b for b in sysd["bodies"] if b["id"] == target)
        t = 0.0
        for _ in range(3):
            tx, ty = orbit_xy(float(body["au"]), float(body.get("ecc", 0.0)), float(body.get("angle0_deg", 0.0)), float(body.get("period_days") or 1.0), day + t)
            t = math.hypot(tx - ex, ty - ey) / sp
        out.update({"target": target, "target_at_arrival_au": (tx, ty), "days": t, "hours": t * 24.0})
    return out
