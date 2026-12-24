"""PLANET P1 (12-19) - the planet DATA of an armband world, read server-side (narrator, auditor, quests): which of 8 forms a body is, its look
variant, climate lines, ~9-46 named regions grown from the hex truth of `surface.py`, 12 resources (0-3) sitting in those regions, life + natives.
Ported from the approved sample docs/misc/design/planet3d_sample_2026-12-18/template_planet.html (inferForm / variantOf / climateOf / resourcesOf /
lifeOf / buildSurface naming); tables live in data/cosmos/planet_forms.json + planet_resources.json (Thai strings copied from the sample).
Pure + deterministic (seedrng streams "planet.*" - never python random / hash()); nothing touches a save; surface.py / surface_kinds.json are NOT changed
(the region labels are derived HERE from elevation / temperature / the engine biome). A disc (old) world is out of scope: enabled() is False, summary() raises.
No UI, no prompt text, no screen payload in this phase (P4 / P5 / P7).
P2 (surface sites + fog) and P3 (situations + fixed danger zones + hooks) are at the end of this file: level / sites / visible_sites / situations / hazards / hooks.

    planet.enabled(c)                       armband world only (c.g.explored is not None)
    planet.form_of(body)                    'garden'|'eyeball'|'hotrock'|'ocean'|'airless'|'icemoon'|'asteroid'|'gas'   (desert + global_ocean: see form_of)
    planet.variant(seed, pid)               look variant (hue / light / sea / freq / veg / rock / ice palette picks, basin, volcanoes ...)
    planet.climate(body)                    [[label_th, text_th], ...]  (body = engine body + optional "star": {"kind"}, "parent": {"name","kind"})
    planet.regions(s, body, seed, pid)      [{id,name,main,mix,sea,cells,center,lat,lon,land,res}]   every hex counted once
    planet.resources(body, regions, seed, pid)  12 x {k,th,v}; the regions that hold a v>=2 kind get its Thai name in region["res"]
    planet.life(body, regions, seed, pid)   None | {list, danger, natives?}
    planet.moon_body(c, i, parent_id, moon_id)  planet-like body dict of a BIG moon (small -> None)      planet.moon_pid / asteroid_pid / parse_pid
    planet.asteroid_bodies(c, i, belt_idx, n=3) a few named rock bodies of a belt
    planet.summary(db, pid)                 the whole P1 truth of one body (None for a gas giant, NotArmband on a disc world)
"""
import copy
import json
import math
import re
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import world as W
from .seedrng import h64, rng

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
FORMS = ("garden", "eyeball", "hotrock", "ocean", "airless", "icemoon", "asteroid", "gas")
GIANTS = ("gas_giant", "ice_giant", "hot_jupiter")
SEA_LEVEL = 0.5                                  # = surface.SEA (kept literal so importing this module does not import numpy-heavy surface.py)
HOT = ("hot", "scorching")


class NotArmband(ValueError):
    """the world has no armband galaxy (a disc / old world): the planet data is not made for it"""


@lru_cache(maxsize=1)
def _T() -> dict:
    return json.loads((DATA / "planet_forms.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _R() -> dict:
    return json.loads((DATA / "planet_resources.json").read_text(encoding="utf-8"))


def enabled(c) -> bool:
    """armband worlds only (SPACE3D): the galaxy object carries an `explored` mask"""
    return getattr(getattr(c, "g", None), "explored", None) is not None


# ── ids: a planet is cs<i>_p<n> (engine), a moon cs<i>_p<n>m<k> (the engine's own moon id - ref_of_id already parses it), an asteroid cs<i>_a<belt>x<k> ──────────────
_RE_PLANET, _RE_MOON, _RE_AST = re.compile(r"^p\d+$"), re.compile(r"^(p\d+)m\d+$"), re.compile(r"^a(\d+)x(\d+)$")


def moon_pid(i, moon_id) -> str:
    return W.body_pid(i, moon_id)


def asteroid_pid(i, belt_idx, k) -> str:
    return W.body_pid(i, f"a{int(belt_idx)}x{int(k)}")


def parse_pid(pid):
    """'cs7_p1' -> {sys, kind:'planet', body}; 'cs7_p1m1' -> kind 'moon' (+parent); 'cs7_a2x1' -> kind 'asteroid' (+belt, n); else None"""
    ref = W.ref_of_id(pid)
    if not ref or not ref.get("body"):
        return None
    b, i = ref["body"], ref["sys"]
    if _RE_PLANET.match(b):
        return {"sys": i, "kind": "planet", "body": b}
    m = _RE_MOON.match(b)
    if m:
        return {"sys": i, "kind": "moon", "body": b, "parent": m.group(1)}
    m = _RE_AST.match(b)
    if m:
        return {"sys": i, "kind": "asteroid", "body": b, "belt": int(m.group(1)), "n": int(m.group(2))}
    return None


# ── form ───────────────────────────────────────────────────────────────────────────────────────
def form_of(b) -> str:
    """inferForm of the sample, on the engine's vocabulary. Order = the sample's: giants, special kinds, breathable (eyeball if locked), hot, methane, cold/ice, else airless.
    Conflict rule (desert / lava kind + water global_ocean): the kind says dry rock, the water says sea - the sea wins ('ocean') unless the surface is hot / scorching
    (the sea has boiled off -> 'hotrock'). Applied here only; the stellar / surface data are never changed."""
    k, atm, tc, wat = b.get("kind") or "", b.get("atmosphere"), b.get("temp_class"), b.get("water") or ""
    rot = b.get("rotation") or {}
    locked = bool(rot.get("locked", b.get("locked")))
    if k in GIANTS or re.search(r"giant|jupiter", k):
        return "gas"
    if k.startswith("asteroid"):
        return "asteroid"
    if k == "habitable_moon":
        return "garden"
    if k == "rock_moon":
        return "airless"
    if k in ("ice_moon", "subsurface_ocean_moon", "ice"):
        return "icemoon"
    if k in ("volcanic_moon", "lava", "desert"):
        if k != "volcanic_moon" and wat == "global_ocean" and tc not in HOT:
            return "ocean"
        return "hotrock"
    if k in ("methane_moon", "ocean_world"):
        return "ocean"
    if atm == "breathable":
        return "eyeball" if locked else "garden"
    if tc in HOT:
        return "hotrock"
    if atm == "methane":
        return "ocean"
    if tc in ("frozen", "cold") or re.search(r"ice|subsurface", wat):
        return "icemoon"
    return "airless"


def form_th(b, form=None) -> str:
    T = _T()
    form = form or form_of(b)
    return T["form_names"].get(b.get("kind")) or T["form_th_fallback"].get(form) or T["forms"][form]["th"]


# ── variant (variantOf) ────────────────────────────────────────────────────────────────────────
def _pickw(R, lst):
    t = sum(x[1] for x in lst)
    v = R() * t
    for x in lst:
        v -= x[1]
        if v <= 0:
            return x[0]
    return lst[0][0]


def _dir_of(u, v):
    ph, th = u * math.pi * 2, (1 - v) * math.pi
    return [-math.cos(ph) * math.sin(th), math.cos(th), math.sin(ph) * math.sin(th)]


def _crater_field(seed, pid, tag, n, max_r):
    r = rng(seed, "planet.cr", pid, tag)
    out = []
    for _ in range(int(n)):
        u, v = r.random(), r.random()
        d = _dir_of(u, v)
        out.append([d[0], d[1], d[2], 0.02 + (r.random() ** 2.6) * max_r, r.random()])
    return out


def variant(seed, pid) -> dict:
    r = rng(seed, "planet.var", pid)
    R = r.random
    V = {"hue": (R() - 0.5) * 0.08, "light": 0.85 + R() * 0.3, "sea": (R() - 0.5) * 0.16, "freq": 0.75 + R() * 1.2, "cap": 0.72 + R() * 0.2, "crN": 0.4 + R() * 1.6}
    V["rift"] = 1.5 + R() * 3 if R() < 0.5 else 0
    V["dunes"] = R() < 0.6
    V["salt"] = R() < 0.35
    V["veg"] = _pickw(R, [["green", 5], ["teal", 1.5], ["purple", 1], ["red", 1], ["gold", 1]])
    V["rock"] = _pickw(R, [["rust", 3], ["grey", 2], ["sulfur", 1], ["pale", 1.5], ["dark", 1.5]])
    V["ice"] = _pickw(R, [["white", 3], ["blue", 2.5], ["tan", 1], ["pink", 1], ["grey", 1]])
    V["lin"] = 0.9 + R() * 0.075
    V["chaos"] = 0.58 + R() * 0.17
    V["linCol"] = _pickw(R, [["#b88a6a", 2], ["#a0503a", 1.5], ["#5a6a8a", 1.5], ["#3a3a44", 1], ["#7a9ab8", 1]])
    if R() < 0.4:
        d = _dir_of(R(), 0.2 + R() * 0.6)
        V["basin"] = [d[0], d[1], d[2], 0.3 + R() * 0.4]
    if R() < 0.45:
        V["volc"] = _crater_field(seed, pid, "vo", 5 + math.floor(R() * 14), 0.08)
    return V


# ── climate (climateOf) ────────────────────────────────────────────────────────────────────────
def _jr(x) -> int:
    return int(math.floor(x + 0.5))                # JS Math.round


def climate(b) -> list:
    L = []
    sk = (b.get("star") or {}).get("kind") or ""
    tc, atm = b.get("temp_class"), b.get("atmosphere") or "none"
    tK = _jr((b.get("temp_k") or 250) - 273)
    rot = b.get("rotation") or {}
    par = b.get("parent")
    locked = bool(rot.get("locked")) or par is not None
    au, day, tilt = b.get("au"), rot.get("day_hours"), rot.get("axial_tilt_deg") or 0
    if par:
        L.append(["วงโคจร", f"โคจรรอบ {par.get('name')}{f' · ห่างดาวฤกษ์ {au:.2f} AU' if au else ''} · หันหน้าเดียวเข้าหาดาวแม่ (หนึ่งวัน = หนึ่งรอบโคจรรอบดาวแม่)"])
    else:
        near = {"scorching": "ใกล้ดาวมาก", "hot": "ค่อนข้างใกล้ดาว", "temperate": "อยู่ในเขตอยู่อาศัยได้", "cold": "ค่อนข้างไกล", "frozen": "ไกลมาก"}.get(tc, "")
        pd = b.get("period_days")
        yr = "" if not pd else f" · หนึ่งปี {(f'{pd / 365.25:.1f} ปีโลก' if pd > 730 else f'{_jr(pd)} วันโลก')}"
        L.append(["วงโคจร", f"{f'{au:.2f} AU · ' if au else ''}{near}{yr}"])
    if locked and not par:
        L.append(["การหมุน", "หันหน้าเดียวเข้าหาดาว — ด้านหนึ่งกลางวันตลอด อีกด้านกลางคืนตลอด"])
    elif not par and day:
        L.append(["การหมุน", f"หนึ่งวัน {f'{day:.1f} ชม.' if day < 48 else f'{day / 24:.1f} วันโลก'}{' — กลางวันยาวมาก ผิวร้อนสะสม' if day > 200 else ''}"])
    if not locked:
        L.append(["ฤดูกาล", "แทบไม่มีฤดู" if tilt < 5 else f"มีฤดูกาลชัดเจน (แกนเอียง {_jr(tilt)}°)" if tilt < 30
                  else f"ฤดูรุนแรงมาก (แกนเอียง {_jr(tilt)}°) — ขั้วมืดหรือสว่างนานหลายเดือน"])
    swing = {"none": "สูงมาก (แดดกับเงาต่างกันหลายร้อยองศา)", "thin": "สูง", "thick_hot": "ต่ำมาก (อากาศหนาเก็บความร้อน)"}.get(atm, "ปานกลาง")
    L.append(["อุณหภูมิ", f"เฉลี่ย {tK}°C · ต่างกลางวัน-คืน {swing}"])
    Wx = {"none": "ไม่มีอากาศ = ไม่มีสภาพอากาศ · อุกกาบาตเล็กตกถึงพื้นตลอด", "thin": "ลมแรง พายุฝุ่นคลุมทั้งดาวเป็นช่วง ๆ", "thick_hot": "เมฆกรดทึบ ฝนกรดระเหยก่อนถึงพื้น ลมชั้นบนเร็วมาก",
          "methane": "หมอกส้มทึบ ฝนมีเทนตามฤดู", "breathable": "เมฆ ฝน และพายุหมุนตามฤดู"}.get(atm, "—")
    L.append(["สภาพอากาศ", Wx + (" · ลมพัดจากด้านกลางวันไปด้านกลางคืนไม่หยุด" if locked and not par and atm != "none" else "")])
    L.append(["ท้องฟ้า", {"none": "ดำสนิท เห็นดาวได้แม้กลางวัน", "thin": "ชมพูอมน้ำตาล", "thick_hot": "เหลืองขาวทึบ มองไม่เห็นดาวฤกษ์", "methane": "ส้มหม่น",
                         "breathable": "ฟ้าอมส้ม (แสงดาวแคระแดง)" if sk == "star_m" else "ฟ้าใส"}.get(atm, "—")])
    rad = "สูง (ไม่มีอากาศกัน)" if atm == "none" else "ต่ำ" if atm == "breathable" else "ปานกลาง"
    if par and re.search(r"giant|jupiter", par.get("kind") or ""):
        rad = "สูงมาก — อยู่ในแถบรังสีของดาวแม่"
    if re.search(r"pulsar|magnetar|neutron", sk):
        rad = "อันตรายมาก — ลำรังสีพัลซาร์กวาดผ่านเป็นจังหวะ"
    elif re.search(r"black_hole", sk):
        rad = "สูงมาก — รังสีเอกซ์จากหลุมดำ"
    elif sk == "star_m" and tc in ("temperate", "hot"):
        rad += " · ดาวแคระแดงลุกจ้าบ่อย"
    L.append(["รังสี", rad])
    g = b.get("gravity_g") or 0
    L.append(["แรงโน้มถ่วง", f"{g:.3f} g — เดินไม่ได้ ต้องเกาะหรือใช้รองเท้าแม่เหล็ก" if g < 0.05 else f"{g:.2f} g — กระโดดสูง ของตกช้า อยู่นานกล้ามเนื้อลีบ" if g < 0.4
              else f"{g:.2f} g — เหนื่อยง่าย คนนอกต้องปรับตัว" if g > 1.3 else f"{g:.2f} g — ใกล้เคียงโลก"])
    return L


# ── hex geometry + vectorised noise on the sphere (value noise, same idea as the sample's vn / fbm) ──────────────────────────────
def _dirs(s):
    """(rows, cols, 3) unit direction of every hex (offset rows, columns wrap) + (rows, cols) cos(lat) area weight"""
    r_, c_ = np.mgrid[0:s.rows, 0:s.cols]
    lon = 2 * math.pi * (((c_ + 0.5 + 0.5 * (r_ % 2)) / s.cols) % 1.0)
    lat = (0.5 - (r_ + 0.5) / s.rows) * math.pi
    cl = np.cos(lat)
    return np.stack([cl * np.cos(lon), np.sin(lat), cl * np.sin(lon)], -1), np.maximum(cl, 0.02)


_M32 = np.uint64(0xFFFFFFFF)


def _h3(i, j, k, sd):
    u = lambda a: (a.astype(np.int64) & 0xFFFFFFFF).astype(np.uint64)
    h = (u(i) * np.uint64(374761393) + u(j) * np.uint64(668265263) + u(k) * np.uint64(1440662683) + np.uint64((sd & 0xFFFFFFFF) * 1274126177 & 0xFFFFFFFF)) & _M32
    h = ((h ^ (h >> np.uint64(13))) * np.uint64(1274126177)) & _M32
    h ^= h >> np.uint64(16)
    return h.astype(np.float64) / 4294967296.0


def _vn(x, y, z, sd):
    xi, yi, zi = np.floor(x), np.floor(y), np.floor(z)
    xf, yf, zf = x - xi, y - yi, z - zi
    xf, yf, zf = xf * xf * (3 - 2 * xf), yf * yf * (3 - 2 * yf), zf * zf * (3 - 2 * zf)
    xi, yi, zi = xi.astype(np.int64), yi.astype(np.int64), zi.astype(np.int64)
    lp = lambda a, b, t: a + (b - a) * t
    c = lambda dx, dy, dz: _h3(xi + dx, yi + dy, zi + dz, sd)
    return lp(lp(lp(c(0, 0, 0), c(1, 0, 0), xf), lp(c(0, 1, 0), c(1, 1, 0), xf), yf), lp(lp(c(0, 0, 1), c(1, 0, 1), xf), lp(c(0, 1, 1), c(1, 1, 1), xf), yf), zf)


def _fbm(P, sd, octaves=4, f0=1.6):
    v = np.zeros(P.shape[:-1])
    a, f, t = 0.5, f0, 0.0
    for o in range(octaves):
        v += a * _vn(P[..., 0] * f + 17.3, P[..., 1] * f - 4.1, P[..., 2] * f + 9.7, sd + o * 31)
        t += a
        a *= 0.5
        f *= 2.03
    return v / t


def _ridge(n):
    return 1 - np.abs(2 * n - 1)


def _in_crater(P, C):
    """how deep inside a crater each hex is (0 = outside every crater, up to 1 = centre); C = [[x,y,z,radius_rad,rnd]...]"""
    out = np.zeros(P.shape[:-1])
    if not C:
        return out
    Ca = np.asarray(C, np.float64)
    flat = P.reshape(-1, 3)
    res = np.zeros(flat.shape[0])
    for a in range(0, flat.shape[0], 8192):
        dots = np.clip(flat[a:a + 8192] @ Ca[:, :3].T, -1, 1)
        res[a:a + 8192] = np.maximum(0.0, 1.0 - np.arccos(dots) / Ca[:, 3][None]).max(1)
    return res.reshape(out.shape)


def _rank(a):
    f = a.ravel()
    o = np.argsort(np.argsort(f, kind="stable"), kind="stable")
    return (o / max(1, f.size - 1)).reshape(a.shape)


# ── hex labels per form (sample biome vocabulary) from the engine's elevation / temperature / biome ───────────────────────────────
def _labels(s, b, form, V, seed, pid):
    """(rows, cols) array of sample biome labels. garden/eyeball/ocean keep the sea; every other form is dry ground (the engine's low cells become plains)."""
    T = _T()
    sea_set = set(T["sea_labels"])
    P, _ = _dirs(s)
    sd = h64(seed, "planet.noise", pid) & 0x7FFFFFFF
    shape = (s.rows, s.cols)
    elev, temp, moist = s.elev.astype(np.float64), s.temp.astype(np.float64), s.moist.astype(np.float64)
    sea = np.asarray(s.is_sea)
    depth = np.maximum(SEA_LEVEL - elev, 0)
    e = np.clip((elev - SEA_LEVEL) / 0.42, 0, 1)
    ue, ut = _rank(elev), _rank(temp)
    lab = np.full(shape, "regolith", "U10")
    lat = np.abs(P[..., 1])
    if form == "garden":
        from . import surface as S
        bm = T["engine_biome_map"]
        for eb, lb in bm.items():
            lab[s.biome == S.BI[eb]] = lb
        lab[(lab == "grass") & (moist < 0.52)] = "steppe"
        lab[(~sea) & (elev < 0.515) & np.isin(lab, ["grass", "steppe", "forest", "jungle", "desert", "tundra"])] = "beach"
        ws = sea & (s.biome == S.BI["shallow_sea"])
        lab[ws] = np.where(depth[ws] < 0.04, "shelf", "sea")
        wd = sea & (s.biome == S.BI["deep_sea"])
        lab[wd] = np.where(depth[wd] > 0.2, "deep", "sea")
        lab[sea & (temp < 0.15)] = "ice"
    elif form == "eyeball":                            # day side = the hot end of the engine's tidal-locked temperature field (rank, so any mean temperature works)
        land = np.select([ut > 0.85, ut > 0.65, ut > 0.4, ut > 0.2], [np.where(e > 0.45, "mountain", "scorch"), np.where(e > 0.5, "mountain", np.where(moist < 0.45, "dune", "steppe")),
                                                                    np.where(e > 0.55, "mountain", np.where(moist > 0.52, "forest", "twilight")), np.where(e > 0.5, "snow", "tundra")], "glacier")
        wat = np.where(ut < 0.2, "ice", np.where(ut > 0.88, "shelf", np.where(depth > 0.12, "deep", "sea")))
        lab = np.where(sea, wat, land)
    elif form == "ocean":
        wat = np.select([depth < 0.05, depth < 0.12, depth < 0.22], ["shelf", "sea", "deep"], "trench")
        lab = np.where(sea, wat, np.where(e > 0.35, "island", "reef"))
    elif form == "hotrock":
        lab = np.where(ue > 0.55, "highland", "basalt")
        lab = np.where(lat > min(V["cap"] + 0.1, 0.97), "polar", lab)
        lab = np.where((_ridge(_fbm(P, sd + 4, 4, 2.2)) > 0.88) & (ue < 0.62), "canyon", lab)
    elif form == "airless":
        C = _crater_field(seed, pid, "air", round(170 * V["crN"]), 0.22)
        lab = np.where(ue < 0.42, "mare", "lunarhigh")
        lab = np.where(_in_crater(P, C) > 0.25, "crater", lab)
    elif form == "icemoon":
        C = _crater_field(seed, pid, "ice", round(30 * V["crN"]), 0.08)
        lab = np.full(shape, "iceplain", "U10")
        lab = np.where(_in_crater(P, C) > 0.3, "crater", lab)
        lab = np.where(_fbm(P, sd + 7, 3, 2.6) > V["chaos"] + 0.05, "chaos", lab)
        lab = np.where(_ridge(_fbm(P, sd + 3, 3, 2.4 * V["freq"])) > V["lin"] - 0.03, "lineae", lab)
        lab = np.where(P[..., 1] < -0.8, "vent", lab)
    else:                                              # asteroid
        C = _crater_field(seed, pid, "ast", round(60 * V["crN"]), 0.3)
        thr = {"asteroid_metal": 0.45, "asteroid_ice": 0.8}.get(b.get("kind"), 0.62)
        lab = np.where(_fbm(P, sd + 5, 3, 2) > thr, "metal", "regolith")
        lab = np.where((_in_crater(P, C) > 0.35) | (ue < 0.06), "rockpit", lab)
    lab = lab.astype("U10")
    isea = np.isin(lab, list(sea_set))
    # overlays of the sample's makeSampler, in its order (land only): basin, rift, volcanoes, salt, tidal-locked day / night side
    if V.get("basin"):
        bs = V["basin"]
        a = np.arccos(np.clip(P @ np.asarray(bs[:3]), -1, 1)) / bs[3]
        lab = np.where((~isea) & (a < 0.85), "basin", lab)
    if V.get("rift"):
        lab = np.where((~isea) & (lab != "basin") & (_ridge(_fbm(P, sd + 77, 3, V["rift"])) > 0.95), "rift", lab)
    if V.get("volc"):
        ang = math.pi / s.rows * 1.2                    # a cone is at least ~1 hex wide at this resolution
        hit = np.zeros(shape, bool)
        for cx, cy, cz, rad, _ in V["volc"]:
            hit |= (P @ np.asarray([cx, cy, cz])) > math.cos(max(rad, ang))
        lab = np.where((~isea) & hit, "cryo" if form == "icemoon" else "volcanic", lab)
    if V.get("salt"):
        lab = np.where((~isea) & (ue < 0.25) & ((form in ("hotrock", "airless")) | (lab == "desert")), "salt", lab)
    rot = b.get("rotation") or {}
    if rot.get("locked") and not b.get("parent") and form not in ("eyeball", "garden"):
        lab = np.where((~isea) & (ut > 0.78) & (b.get("temp_class") in HOT), "melt", lab)
        lab = np.where((~isea) & (ut < 0.27) & (b.get("atmosphere") != "thick_hot"), "nightfrost", lab)
    return lab


# ── regions (buildSurface: seeds on a golden spiral, warped nearest-seed cells, PREFIX + NAMEBITS names) ────────────────────────
def _region_count(form, seed, pid) -> int:
    base = _T()["forms"][form]["regions"]
    scale = 0.8 + ((h64(seed, "planet.regn", pid) >> 8) % 21) / 100          # 0.80 .. 1.00 (the sample's 0.8 .. 1.19 would pass 46)
    return max(9, min(46, _jr(base * scale)))


def regions(s, b, seed, pid) -> list:
    T = _T()
    form = form_of(b)
    if form == "gas":
        return []
    V = variant(seed, pid)
    lab = _labels(s, b, form, V, seed, pid)
    if len(_LAB) > 16:
        _LAB.clear()
    _LAB[(seed, pid, s.key)] = lab                      # P4: the per-hex labels are the ground map's biome grid
    P, wgt = _dirs(s)
    N = _region_count(form, seed, pid)
    r = rng(seed, "planet.regseed", pid)
    seeds = []
    for i in range(N):
        y = 1 - 2 * (i + 0.5) / N
        rad = math.sqrt(max(0.0, 1 - y * y))
        a = i * 2.399963 + r.random() * 0.6
        v = np.array([math.cos(a) * rad, y, math.sin(a) * rad]) + np.array([r.random() - 0.5, r.random() - 0.5, r.random() - 0.5]) * 0.35
        seeds.append(v / np.linalg.norm(v))
    Sd = np.stack(seeds)
    sd = h64(seed, "planet.noise", pid) & 0x7FFFFFFF
    Pw = P + 0.22 * np.stack([_vn(P[..., 0] * 3, P[..., 1] * 3, P[..., 2] * 3, sd + 7 + q) - 0.5 for q in range(3)], -1)
    flat = Pw.reshape(-1, 3)
    reg = np.empty(flat.shape[0], np.int32)
    for a in range(0, flat.shape[0], 8192):
        reg[a:a + 8192] = np.argmax(flat[a:a + 8192] @ Sd.T, 1)
    cnt = np.bincount(reg, minlength=N)
    flatP = P.reshape(-1, 3)
    for k in np.nonzero(cnt == 0)[0]:                   # a region the warp left empty gets the hex nearest its seed (from a region that keeps at least one other)
        d = flatP @ Sd[k]
        for j in np.argsort(-d)[:50]:
            if cnt[reg[j]] > 1:
                cnt[reg[j]] -= 1
                reg[j] = k
                cnt[k] += 1
                break
    if len(_REG) > 32:
        _REG.clear()
    _REG[(seed, pid, s.key)] = reg                      # which region each hex belongs to (P2: a site sits on a real hex of its region)
    wflat, lflat = wgt.ravel(), lab.ravel()
    sea_set = set(T["sea_labels"])
    out = []
    for k in range(N):
        m = reg == k
        n = int(m.sum())
        if not n:
            continue
        labs, inv = np.unique(lflat[m], return_inverse=True)
        w = np.bincount(inv, weights=wflat[m])
        order = sorted(range(len(labs)), key=lambda q: (-w[q], str(labs[q])))
        top = [(str(labs[q]), float(w[q])) for q in order]
        tot = float(w.sum()) or 1.0
        seaf = sum(v for lb, v in top if lb in sea_set) / tot
        idx = np.nonzero(m)[0]
        cen = flatP[idx].mean(0)
        cen = cen / (np.linalg.norm(cen) or 1.0)
        j = int(idx[np.argmax(flatP[idx] @ cen)])
        rr, cc = divmod(j, s.cols)
        main = top[0][0]
        nm = T["prefix"].get(main, "เขต") + T["namebits"][h64(seed, "planet.name", pid, k) % len(T["namebits"])]
        out.append({"id": k, "name": nm, "main": main, "mix": [lb for lb, _ in top[:3]], "sea": bool(seaf > 0.6), "cells": n,
                    "center": [int(cc), int(rr)], "lat": round((0.5 - (rr + 0.5) / s.rows) * 180, 1),
                    "lon": round((((cc + 0.5 + 0.5 * (rr % 2)) / s.cols) % 1.0) * 360 - 180, 1), "land": round(1 - seaf, 3), "res": []})
    seen, suf = {}, T["dup_suffix"]
    for g in out:                                       # same name twice -> a compass word; still twice -> a number (names are unique per planet)
        base = g["name"]
        if base in seen:
            nm = f"{base} {suf[seen[base] % len(suf)]}"
            seen[base] += 1
            q = 2
            while nm in seen:
                nm, q = f"{base} {suf[(seen[base] - 1) % len(suf)]} {q}", q + 1
            g["name"] = nm
        seen.setdefault(g["name"], 1)
    return out


# ── resources (resourcesOf) ────────────────────────────────────────────────────────────────────
def resources(b, regs, seed, pid) -> list:
    Rt = _R()
    form = form_of(b)
    r = rng(seed, "planet.res", pid)
    R = r.random
    base = dict(Rt["base"].get(form) or {})
    if b.get("atmosphere") == "methane":
        base["hc"] = 3
    if b.get("atmosphere") == "none" and form == "hotrock":
        base["he3"] = 1
    life = b.get("life")
    if life and life != "none":
        base["gene"] = {"microbe": 1, "simple": 2}.get(life, 3)
    exo_chance = 0.12 if re.search(r"pulsar|black_hole|magnetar|neutron", (b.get("star") or {}).get("kind") or "") else 0.03
    out = []
    for k, th in Rt["res"]:
        v = base.get(k, 0)
        if k == "exo":
            v = (1 + (1 if R() < 0.3 else 0)) if R() < exo_chance else 0
        elif R() < 0.35:
            v += -1 if R() < 0.5 else 1
        if k in ("bio", "gene") and (not life or life == "none"):
            v = 0
        if k == "bio" and life == "microbe":
            v = 0
        out.append({"k": k, "th": th, "v": max(0, min(3, v))})
    for g in regs:
        g["res"] = []
    for x in out:
        if x["v"] < 2 and not (x["k"] == "exo" and x["v"]):
            continue
        where = Rt["where"][x["k"]]
        cand = [g for g in regs if any(m in where for m in g["mix"])]
        if not cand:                                    # no region wears a matching label: the kind still has to sit somewhere (land first, never none)
            cand = [g for g in regs if not g["sea"]] or list(regs)
        n = 1 if x["k"] == "exo" else 3 if x["v"] == 3 else 2
        for _ in range(n):
            if not cand:
                break
            g = cand.pop(int(R() * len(cand)))
            g["res"].append(x["th"])
    return out


# ── life (lifeOf) ──────────────────────────────────────────────────────────────────────────────
def life(b, regs, seed, pid):
    lf = b.get("life")
    if not lf or lf == "none":
        return None
    r = rng(seed, "planet.life", pid)
    R = r.random
    fauna = _T()["fauna"]
    seen = []
    for g in regs:
        for m in g["mix"]:
            for x in fauna.get(m, []):
                if x not in seen:
                    seen.append(x)
    n = 1 if lf == "microbe" else 2 if lf == "simple" else 4
    lst = []
    while len(lst) < n and seen:
        lst.append(seen.pop(int(R() * len(seen))))
    out = {"list": lst, "danger": _pickw(R, [["สูง", 1], ["ปานกลาง", 2], ["ต่ำ", 1]]) if lf in ("complex", "sapient") else "ต่ำ"}
    if lf == "sapient":
        out["natives"] = {"tech": _pickw(R, [["ยุคหิน", 2], ["ยุคเหล็ก", 3], ["ยุคเรือใบ", 2], ["ยุคอุตสาหกรรม", 1]]),
                          "mood": _pickw(R, [["เป็นมิตร ค้าขายด้วย", 2], ["ระแวงคนนอก", 3], ["เป็นศัตรูกับอาณานิคม", 1], ["บูชาคนนอกเป็นเทพ", 0.6]])}
    return out


# ── moons + asteroids as planet-like bodies (so build_surface can make a surface) ──────────────────────────────────────────────
def _extras(c, i):
    from . import sysx
    sysd = c.system(i)
    return sysd, sysx.extras(sysd, c.g.kind_of(i, "feat"), c.g.kind_of(i, "odd"), c.pack)


def _tclass(k):
    for name, (lo, hi) in _T()["temp_classes_k"].items():
        if lo <= k < hi:
            return name
    return "scorching"


def _star_of(sysd) -> dict:
    st = sysd["star"]
    return {"kind": st.get("kind"), "age_gyr": st.get("age_gyr"), "lum_now": st.get("lum_now")}


def moon_body(c, i, parent_id, moon_id):
    """a BIG moon (sysx row big True) as a planet-like body dict; a small moon (a rock, no map) -> None"""
    sysd, sx = _extras(c, i)
    par = next((b for b in sysd["bodies"] if b["id"] == parent_id), None)
    if par is None:
        return None
    row = next((m for m in (sx["bodies"].get(parent_id) or {}).get("moons", []) if m["id"] == moon_id), None)
    if row is None or not row.get("big"):
        return None
    mk = row["kind"]
    K = _T()["moon_kinds"].get(mk)
    if K is None:
        return None
    mrow = next((m for m in par.get("moons") or [] if m["id"] == moon_id), {})
    t = float(par.get("temp_k") or 250) + K.get("temp_add", 0)
    if "temp_max" in K:
        t = min(t, K["temp_max"])
    star = _star_of(sysd)
    lf, bio = K["life"], K["bio"]
    if mk == "habitable_moon":                         # life follows the system's age (a young system's moon is still a bare world)
        age = star.get("age_gyr") or 0
        lf = "complex" if age >= 2.5 else "simple" if age >= 1.0 else "microbe"
        bio = {"complex": "mammal_diverse", "simple": "land_plants", "microbe": "microbial"}[lf]
    rk = float(row["radius_km"])
    return {"id": moon_id, "type": "moon", "kind": mk, "big": True, "name": row.get("name"), "radius_km": rk, "radius_earth": rk / 6371.0,
            "gravity_g": round(0.6 * rk / 6371.0, 3), "au": par.get("au"), "period_days": mrow.get("period_days") or row.get("period_days"),
            "temp_k": round(t), "temp_class": _tclass(t), "atmosphere": K["atmosphere"], "water": K["water"], "life": lf, "bio": bio, "habitable": bool(K["habitable"]),
            "surface_kind": K["surface_kind"], "rotation": {"locked": False, "day_hours": round((row.get("period_days") or 1) * 24, 1), "axial_tilt_deg": 0.0},
            "parent": {"id": parent_id, "kind": par.get("kind"), "name": par.get("name") or parent_id}, "star": star}


def asteroid_bodies(c, i, belt_idx, n=3) -> list:
    """n named rock bodies of belt `belt_idx` (sysx belt `idx`): metal / stone for a rock belt, ice for an ice belt; a dust disc has none. Body k does not depend on n."""
    sysd, sx = _extras(c, i)
    belt = next((x for x in sx["belts"] if x["idx"] == belt_idx), None)
    if belt is None or belt["kind"] == "dust":
        return []
    T = _T()
    seed, star = c.seed, _star_of(sysd)
    au = float(belt["au"])
    lum = star.get("lum_now") or 1.0
    tk = 278.0 * (lum ** 0.25) / math.sqrt(max(au, 0.05))
    lo, hi = T["belt"]["radius_km"]
    out = []
    for k in range(int(n)):
        r = rng(seed, "planet.ast", i, belt_idx, k)
        kind = _pickw(r.random, T["belt"][belt["kind"]])
        rk = round(lo + (hi - lo) * r.random() ** 1.6, 1)
        bit = T["namebits"][int(r.random() * len(T["namebits"]))]
        num = 100 + int(r.random() * 890) * 10 + k % 10
        out.append({"id": f"a{int(belt_idx)}x{k}", "type": "asteroid", "kind": kind, "name": f"{bit} {num}", "radius_km": rk, "radius_earth": rk / 6371.0,
                    "gravity_g": round(0.0002 * rk, 4), "au": round(au, 4), "temp_k": round(tk), "temp_class": _tclass(tk), "atmosphere": "none", "water": "none",
                    "life": "none", "bio": "no_life", "habitable": False, "surface_kind": "airless", "belt_kind": belt["kind"],
                    "rotation": {"locked": False, "day_hours": round(2 + r.random() * 20, 1), "axial_tilt_deg": round(r.random() * 40, 1)}, "star": star})
    return out


# ── the whole truth of one body ────────────────────────────────────────────────────────────────
def _resolve(c, pid):
    """(sys index, planet-like body dict) of a pid, or None when it is not a body of this world (a small moon, a missing planet ...)"""
    pp = parse_pid(pid)
    if pp is None:
        return None
    i = pp["sys"]
    if not (0 <= i < c.g.n):
        return None
    if pp["kind"] == "moon":
        b = moon_body(c, i, pp["parent"], pp["body"])
        return None if b is None else (i, b)
    if pp["kind"] == "asteroid":
        lst = asteroid_bodies(c, i, pp["belt"], pp["n"] + 1)
        return (i, lst[pp["n"]]) if len(lst) > pp["n"] else None
    sysd = c.system(i)
    b = next((x for x in sysd["bodies"] if x["id"] == pp["body"] and x.get("type", "planet") == "planet"), None)
    if b is None:
        return None
    b = dict(b)
    b["star"] = _star_of(sysd)
    return i, b


def surface_of(c, i, b, pid):
    """the hex truth of a body: the same cached build the screen uses (shared Cache/cosmos/surf)"""
    from . import surface as S
    return S.build_surface(c.seed, b, c.pack, tech=c.rules.get("tech") or "interstellar", cache_dir=c.db / "Cache" / W.DIRN / "surf", pid=pid,
                           cityform=cityform_arg(c, i, b))


def cityform_arg(c, i, b):
    """CF1: None for every cosmos created before CityForm (rules has no `cityform`) = the old settlement count;
    {"pop": body population from civ | None} for a new one"""
    if not c.rules.get("cityform"):
        return None
    try:
        from . import civ
        sysd = c.system(i)
        bc = civ.bodies_civ(c.cg, sysd, civ.system_civ(c.cg, i))
        for x in bc.get("bodies") or []:
            if x.get("id") == b.get("id"):
                return {"pop": float(x["pop"]) if x.get("pop") else None}
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        pass
    return {"pop": None}


_CACHE = {}
_REG = {}
_LAB = {}


def drop_cache():
    _CACHE.clear()
    _REG.clear()
    _LAB.clear()
    _BUNDLE.clear()
    _RCACHE.clear()
    _LCACHE.clear()
    _ZCACHE.clear()
    _PCACHE.clear()
    _RTCACHE.clear()
    _RGRAPH.clear()


def summary(db, pid):
    """P1 truth of one body: {pid, sys, body, form, form_th, variant, climate, regions, resources, life, hexes, surface_key}. None for a gas giant / a missing or small body;
    NotArmband (ValueError) on a disc world. Cached in-process by (campaign, seed, rules, pid)."""
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    key = (str(c.db), c.seed, json.dumps(c.rules, sort_keys=True, default=str), pid)
    if key in _CACHE:
        return copy.deepcopy(_CACHE[key])
    got = _resolve(c, pid)
    if got is None:
        return None
    i, b = got
    form = form_of(b)
    if form == "gas":
        return None
    s = surface_of(c, i, b, pid)
    regs = regions(s, b, c.seed, pid)
    res = resources(b, regs, c.seed, pid)
    out = {"pid": pid, "sys": i, "body": b["id"], "form": form, "form_th": form_th(b, form), "variant": variant(c.seed, pid), "climate": climate(b),
           "regions": regs, "resources": res, "life": life(b, regs, c.seed, pid), "hexes": int(s.rows * s.cols), "surface_key": s.key}
    if len(_CACHE) > 64:
        _CACHE.clear()
    _CACHE[key] = out
    return copy.deepcopy(out)


# ════════════════════════════════════════════════════════════════════════════════════════════
# PLANET P2 (12-19) · what stands on the ground + the fog by map tier
# ════════════════════════════════════════════════════════════════════════════════════════════
#   planet.level(c, i, body_id)             "F" | "L" | "E"  from the system layer: a colony seat / a port mark at the body = F · anything else of people in the system on / around it = L · nothing = E
#   planet.sites(db, pid)                   [{id, t, th, icon, tiers, restricted, region, cell [c,r], hook, faction, src}]  (author truth: every site)
#   planet.visible_sites(save_or_db, pid, view="player")   the sites the held map tiers show (author sees all)
#   planet.site_place_id(pid, site_id)      the stable id a site gets when P4 makes it a place (nothing is made here)
# data/cosmos/surface_sites.json holds the site table + the placement rules (sample placeSites / placeLight as data).
@lru_cache(maxsize=1)
def _SITES() -> dict:
    return json.loads((DATA / "surface_sites.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _SIT() -> dict:
    return json.loads((DATA / "planet_situations.json").read_text(encoding="utf-8"))


def _stype(t) -> dict:
    return _SITES_BY()[t]


@lru_cache(maxsize=1)
def _SITES_BY() -> dict:
    return {x["id"]: x for x in _SITES()["types"]}


_BUNDLE = {}
_RE_MOONID = re.compile(r"^(p\d+)m\d+$")


def _sysfacts(c, i):
    """what the system layer says about system i, read once per ctx: the colony / mine seat, the human marks by the body they sit at"""
    cache = c.__dict__.setdefault("_planet_sys", {})
    if i in cache:
        return cache[i]
    from . import civ, sysmarks as SM
    sysd, sx = _extras(c, i)
    sc = civ.system_civ(c.cg, i)
    f = {"seat": None, "role": None, "colony": False, "marks": {}, "port_at": set(), "belt0": None}
    if sc["tier"] != "none" and sc.get("status") == 0:
        bc = civ.bodies_civ(c.cg, sysd, sc)
        f["seat"], f["role"] = bc.get("seat"), bc.get("role")
        f["colony"] = c.cg.tier_ids.index(sc["tier"]) >= c.cg.tier_ids.index("colony")
    bel = next((b for b in sx["belts"] if b["id"] == "asteroid_belt"), None)
    f["belt0"] = bel["idx"] if bel else None
    by = {t["id"]: t for t in SM.types()}
    for row in SM.place(c, i):
        t = by[row["type"]]
        if t.get("natural") or t["group"] == "news":
            continue
        tgt = _mark_target(row["at"])
        if tgt is None:
            continue
        f["marks"].setdefault(tgt, []).append(row)
        if row["type"] == "s_port":
            f["port_at"].add(tgt)
    cache[i] = f
    return f


def _mark_target(at):
    """the body id (planet p2 / moon p2m1 / belt rock a0x1) a system mark sits on, or None (an orbit, a lane, an edge ...)"""
    if not isinstance(at, dict):
        return None
    if at.get("moon"):
        return at["moon"]
    if at.get("behind"):
        return at["behind"]
    if at.get("body"):
        return at["body"]
    if at.get("belt") is not None:
        return f"a{int(at['belt'])}x{int(at.get('rock') or 1)}"
    return None


def level_info(c, i, body_id) -> dict:
    """{level, why, marks}: why = the reasons in the system layer (colony_seat / port_mark / mine_seat / moon_seat / marks / belt_mine)"""
    f = _sysfacts(c, i)
    marks = list(f["marks"].get(body_id, []))
    why = []
    lv = "E"
    if f["seat"] == body_id and f["colony"]:
        lv, why = "F", ["colony_seat"]
    elif body_id in f["port_at"]:
        lv, why = "F", ["port_mark"]
    else:
        if f["seat"] == body_id and f["role"] == "mine":
            why.append("mine_seat")
        if f["seat"] == "asteroid_belt" and f["belt0"] is not None and body_id == f"a{f['belt0']}x1":
            why.append("belt_mine")
        if f["seat"] and _RE_MOONID.match(str(f["seat"])) and _RE_MOONID.match(str(f["seat"])).group(1) == body_id:
            why.append("moon_seat")
        if any(_RE_MOONID.match(str(k)) and _RE_MOONID.match(str(k)).group(1) == body_id for k in f["marks"]):
            why.append("moon_marks")
        if marks:
            why.append("marks")
        b = next((x for x in c.system(i)["bodies"] if x.get("id") == body_id), None) or {}
        if b.get("life") == "sapient" or b.get("bio") == "sapient_life":
            why.append("natives")                                          # a native civilisation is never "traces only" (Opus 12-19)
        if why:
            lv = "L"
    return {"level": lv, "why": why, "marks": marks}


def level(c, i, body_id) -> str:
    return level_info(c, int(i), body_id)["level"]


# ── placing ─────────────────────────────────────────────────────────────────────────────────────
def _has(g, labels) -> int:
    return sum((1 if k in g["mix"] else 0) + (1 if g["main"] == k else 0) for k in labels)


def _xdir(g) -> float:
    return -math.cos(math.radians(g["lon"] + 180) * 1.0) * math.cos(math.radians(g["lat"]))


def _score(sp, g) -> float:
    sea = g["sea"]
    if sp.get("land_only") and sea:
        return 0.0
    v = _has(g, sp.get("has") or []) + sp.get("base", 0.0) + sp.get("land", 0.0) * g["land"] + (sp.get("sea_flag", 0.0) if sea else 0.0)
    for k, w in (sp.get("bonus") or {}).items():
        if k in g["mix"]:
            v += w
    if sp.get("x_lt") and _xdir(g) < sp["x_lt"][0]:
        v += sp["x_lt"][1]
    if sea and sp.get("sea_mult") is not None:
        v *= sp["sea_mult"]
    return v


class _Placer:
    def __init__(self, seed, pid, regs, reg, s, owner, has_port):
        self.seed, self.pid, self.regs, self.reg, self.s = seed, pid, regs, reg, s
        self.owner, self.has_port = int(owner), has_port
        self.r = rng(seed, "planet.sites.pick", pid)
        self.rc = rng(seed, "planet.sites.cell", pid)
        self.used, self.sites, self.cells, self.count = {}, [], set(), {}
        self.P, _ = _dirs(s)
        self.flatP = self.P.reshape(-1, 3)
        self.order = {}

    def pick(self, sp, n=1):
        cand = []
        for g in self.regs:
            v = _score(sp, g) * (0.75 + self.r.random() * 0.5) - self.used.get(g["id"], 0) * 0.35
            if v > 0:
                cand.append((g, v))
        cand.sort(key=lambda x: -x[1])
        return [g for g, _ in cand[:n]]

    def _pool(self, g, sea):
        key = (g["id"], bool(sea))
        if key in self.order:
            return self.order[key]
        idx = np.nonzero(self.reg == g["id"])[0]
        isea = np.asarray(self.s.is_sea).ravel()[idx]
        pick = idx[isea] if sea else idx[~isea]
        if not len(pick):
            pick = idx
        cc, rr = g["center"]
        cen = self.P[rr, cc]
        d = self.flatP[pick] @ cen
        out = [int(x) for x in pick[np.argsort(-d, kind="stable")][:40]]
        self.order[key] = out
        return out

    def cell(self, g, sea=False):
        pool = self._pool(g, sea)
        free = [x for x in pool if x not in self.cells] or pool
        j = free[int(self.rc.random() * len(free))]
        self.cells.add(j)
        return [int(j % self.s.cols), int(j // self.s.cols)]

    def add(self, t, g, th=None, src="rule", cell=None, faction=None):
        if g is None:
            return None
        T = _stype(t)
        self.count[t] = self.count.get(t, 0) + 1
        site = {"id": f"{t}{self.count[t]}", "t": t, "th": th or T["th"], "icon": T["icon"], "tiers": list(T["tiers"]), "restricted": bool(T["restricted"]), "region": g["id"],
                "cell": cell if cell is not None else self.cell(g, bool(T.get("sea"))), "hook": T["hook"], "faction": self.owner if faction is None else int(faction), "src": src}
        self.sites.append(site)
        self.used[g["id"]] = self.used.get(g["id"], 0) + 1
        return site


def _tok(p, t):
    return ("spaceport" if p.has_port else "dock") if t == "spaceport" else t


def _run_rules(p, rules, sapient, forced_unique):
    r = p.r
    for rule in rules:
        if rule.get("only") == "sapient" and not sapient:
            continue
        if "p" in rule:                                          # the empty-body traces: a chance each
            if r.random() < rule["p"]:
                for g in p.pick(rule["pick"]):
                    p.add(rule["t"], g, rule.get("th"))
            continue
        n = rule["n"]
        if isinstance(n, list):
            n = n[0] + int(r.random() * (n[1] - n[0] + 1))
        for k, g in enumerate(p.pick(rule["pick"], n)):
            t = rule["t"]
            if rule.get("first") and k == 0:
                t = rule["first"]
            for a, tt in (rule.get("t_from") or {}).items():
                if k >= int(a):
                    t = tt
            if "|" in t:                                         # mine or claim
                opts = t.split("|")
                t = opts[0] if r.random() < 0.5 else opts[1]
            th = rule.get("th")
            if rule.get("fmt_th"):
                v = int(rule["v_rand"][0] + r.random() * (rule["v_rand"][1] - rule["v_rand"][0])) if rule.get("v_rand") else rule["v_i"][0] + k * rule["v_i"][1]
                th = rule["fmt_th"].format(v=v)
            if _tok(p, t) not in forced_unique:
                p.add(_tok(p, t), g, th)
            comps = list(rule.get("with") or []) + list((rule.get("with_i") or {}).get(str(k), []))
            for cmp_ in comps:
                ct, cth = (cmp_["t"], cmp_.get("th")) if isinstance(cmp_, dict) else (cmp_, None)
                ct = _tok(p, ct)
                if ct not in forced_unique:
                    p.add(ct, g, cth)


def _natives(p, b, S, level_):
    cfg = S["natives"]
    s = p.s
    sts = sorted(s.settlements or [], key=lambda x: -float(x.get("pop") or 0))[:cfg["max"]]
    if not sts:
        for k, g in enumerate(p.pick(cfg["fallback"]["pick"], cfg["fallback"]["n"])):
            p.add(cfg["fallback"]["first"] if k == 0 else cfg["fallback"]["t"], g)
        return
    for x in sts:
        t = cfg["capital_t"] if x.get("capital") else cfg["city_t"] if x.get("kind") == "city" else cfg["other_t"]
        g = next((q for q in p.regs if q["id"] == int(p.reg[x["r"] * s.cols + x["c"]])), None)
        if g is not None:
            p.add(t, g, f"{_stype(t)['th']} {x['name']}", src="settlement", cell=[int(x["c"]), int(x["r"])])
    for x in (s.ruins or [])[:cfg["ruins_max"]]:
        g = next((q for q in p.regs if q["id"] == int(p.reg[x["r"] * s.cols + x["c"]])), None)
        if g is not None:
            p.add("ruins", g, f"ซากนครโบราณของชาวพื้นเมือง {x['name']}", src="settlement", cell=[int(x["c"]), int(x["r"])])


def _members(s, b, seed, pid):
    k = (seed, pid, s.key)
    if k not in _REG:
        regions(s, b, seed, pid)
    return _REG[k]


def _place_sites(c, i, b, pid, form, summ, s, info):
    S = _SITES()
    seed = c.seed
    regs = summ["regions"]
    owner = int(c.g.owner[i])
    forced = info["marks"]
    p = _Placer(seed, pid, regs, _members(s, b, seed, pid), s, owner, has_port=any(m["type"] == "s_port" for m in forced))
    lv = info["level"]
    sapient = b.get("life") == "sapient"
    # 1 · what the system layer already says is here (a hidden base, a concession, a platform ...)
    forced_unique = set()
    for m in forced:
        ms = S["mark_sites"].get(m["type"])
        if not ms or m["type"] == "s_port":
            continue
        g = (p.pick({"base": 1, "land_only": True}) or p.pick({"base": 1}) or [None])[0]
        p.add(ms["t"], g, ms.get("th"), src="mark:" + m["id"], faction=m["faction"])
        if ms["t"] in S["mark_sites"]["_unique"]:
            forced_unique.add(ms["t"])
    # 2 · the natives of a sapient world (the engine's own settlements)
    if sapient:
        _natives(p, b, S, lv)
    # 3 · the level rules
    rules = S["rules"]["F"][form] if lv == "F" else S["rules"][lv]
    _run_rules(p, rules, sapient, forced_unique)
    return p.sites


# ── the bundle of one body (everything P2/P3 derive, cached like summary) ───────────────────────
def _bundle(db, pid):
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    key = (str(c.db), c.seed, json.dumps(c.rules, sort_keys=True, default=str), pid)
    if key in _BUNDLE:
        return _BUNDLE[key]
    summ = summary(db, pid)
    if summ is None:
        return None
    got = _resolve(c, pid)
    i, b = got
    s = surface_of(c, i, b, pid)
    info = level_info(c, i, b["id"])
    sites_ = _place_sites(c, i, b, pid, summ["form"], summ, s, info)
    out = {"c": c, "i": i, "b": b, "pid": pid, "summ": summ, "s": s, "info": info, "sites": sites_}
    out["hazards"] = _make_hazards(c, i, b, pid, summ)
    out["sits"] = _make_sits(c, i, b, pid, summ, sites_, out["hazards"], info["level"])
    if len(_BUNDLE) > 32:
        _BUNDLE.clear()
    _BUNDLE[key] = out
    return out


def sites(db, pid) -> list:
    """every site on the ground of a body (the author's truth); [] for a body with no surface map (gas giant, small moon)"""
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    bu = _bundle(db, pid)
    return [] if bu is None else copy.deepcopy(bu["sites"])


def site_place_id(pid, site_id) -> str:
    """the stable place id a site gets when a screen makes it a place (P4) - only the id, nothing is created here"""
    return f"srf_{pid}_{site_id}"


def visible_sites(save_or_db, pid, view="player") -> list:
    """the sites the held map tiers show: the author sees all; a player sees a site when a held tier is in its tiers (public always); a restricted site needs its own higher tier"""
    from ..scene import Save
    from . import maptiers as MT, sysmarks as SM
    save = save_or_db if hasattr(save_or_db, "db") else Save(save_or_db)
    allv = sites(save.db, pid)
    if view == "author":
        return allv
    allow = SM._allow(save.db, MT.held(save, view))
    return [x for x in allv if SM.seen_by(x["tiers"], x["faction"], allow)]


# ════════════════════════════════════════════════════════════════════════════════════════════
# PLANET P3 (12-19) · situations (28) + FIXED danger zones + quest hooks
# ════════════════════════════════════════════════════════════════════════════════════════════
#   planet.situations(db, pid)     [{id, th, why, tone, hook, offer, region}]  F 2-3 · L 1-2 · E 0-1; fixed per body (no reroll)
#   planet.hazards(db, pid)        [{region, th, why, kind}]  fixed zones (form HZ + terrain); constant over game time - there is NO moving storm
#   planet.hooks(db, near, now_min) [{type, sys, body, at, tier, tiers, faction, hook, layer: "surface"}]  author side, like sysmarks.hooks
def _make_hazards(c, i, b, pid, summ) -> list:
    H = _SIT()["hazards"]
    regs = summ["regions"]
    form = summ["form"]
    life = b.get("life")
    r = rng(c.seed, "planet.hazards", pid)
    out, seen = [], set()

    def put(g, kind, th, why):
        if g is not None and (g["id"], kind) not in seen and len(out) < H["max_per_body"]:
            seen.add((g["id"], kind))
            out.append({"region": g["id"], "th": th, "why": why, "kind": kind})
    for k, hz in enumerate(H["forms"].get(form, [])):
        if hz.get("needs_life") and life not in hz["needs_life"]:
            continue
        cand = []
        for g in regs:
            v = _score(hz["pick"], g) * (0.75 + r.random() * 0.5)
            if v > 0:
                cand.append((g, v))
        cand.sort(key=lambda x: -x[1])
        g = cand[0][0] if cand else None
        if g is None and k == 0:                                   # the form's signature zone always exists (the sample's light version: any land region)
            land = [q for q in regs if not q["sea"]] or regs
            g = land[int(r.random() * len(land))]
        put(g, hz["kind"], hz["th"], hz["why"])
    for lab, tr in H["terrain"].items():                           # one zone per terrain kind: the biggest region where it is the main or the 2nd label
        cand = [g for g in regs if lab in g["mix"][:2]]
        if cand:
            put(max(cand, key=lambda g: (g["main"] == lab, g["cells"], -g["id"])), tr["kind"], tr["th"], tr["why"])
    return out


def hazards(db, pid) -> list:
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    bu = _bundle(db, pid)
    return [] if bu is None else copy.deepcopy(bu["hazards"])


def _cond_ok(cond, ctx) -> bool:
    b, summ = ctx["b"], ctx["summ"]
    for k, v in cond.items():
        if k == "site":
            ok = v in ctx["types"]
        elif k == "site_any":
            ok = any(x in ctx["types"] for x in v)
        elif k == "water":
            ok = b.get("water") == v
        elif k == "life_in":
            ok = b.get("life") in v
        elif k == "choke":
            ok = bool(ctx["choke"]) == bool(v)
        elif k == "atmo_ne":
            ok = bool(b.get("atmosphere")) and b.get("atmosphere") != v
        elif k == "form_in":
            ok = summ["form"] in v
        elif k == "star_re":
            ok = bool(re.search(v, str((b.get("star") or {}).get("kind") or "")))
        elif k == "star_kind":
            ok = (b.get("star") or {}).get("kind") == v
        elif k == "res_ge":
            ok = any(x["v"] >= v[0] and x["k"] != v[1] for x in summ["resources"])
        else:
            raise KeyError("unknown situation condition: " + k)
        if not ok:
            return False
    return True


def _weight(sit, ctx) -> float:
    for cond, w in sit["w"]:
        if _cond_ok(cond, ctx):
            return float(w)
    return float(sit.get("default", 0))


def _make_sits(c, i, b, pid, summ, sites_, hz, level_) -> list:
    from . import galaxy as GX
    D = _SIT()
    ctx = {"b": b, "summ": summ, "types": {x["t"] for x in sites_}, "choke": bool(int(c.g.flags[i]) & GX.FL_CHOKE)}
    cand = [[x, _weight(x, ctx)] for x in D["situations"] if level_ in x["levels"]]
    cand = [x for x in cand if x[1] > 0]
    r = rng(c.seed, "planet.sits", pid)
    cn = D["counts"][level_]
    n = cn["base"] + (1 if r.random() < cn["p_more"] else 0)
    regs = summ["regions"]
    fauna = _T()["fauna"]
    out = []
    for _ in range(n):
        if not cand:
            break
        tot = sum(w for _, w in cand)
        v = r.random() * tot
        k = 0
        while k < len(cand) - 1:
            v -= cand[k][1]
            if v <= 0:
                break
            k += 1
        x = cand.pop(k)[0]
        wh = x["where"]
        if isinstance(wh, list):
            ids = {s_["region"] for s_ in sites_ if s_["t"] in wh}
            pool = [g for g in regs if g["id"] in ids]
        elif wh == "res":
            pool = [g for g in regs if g["res"]]
        elif wh == "hazard":
            ids = {h["region"] for h in hz}
            pool = [g for g in regs if g["id"] in ids]
        elif wh == "life":
            pool = [g for g in regs if any(m in fauna for m in g["mix"])]
        elif wh == "remote":
            ids = {s_["region"] for s_ in sites_}
            pool = [g for g in regs if g["id"] not in ids and not g["sea"]]
        else:
            pool = []
        pool = pool or [g for g in regs if not g["sea"]] or regs
        g = pool[int(r.random() * len(pool))]
        out.append({"id": x["id"], "th": x["th"], "why": x["why"], "tone": x["tone"], "hook": x["hook"], "offer": x["offer"], "region": g["id"]})
    return out


def situations(db, pid) -> list:
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    bu = _bundle(db, pid)
    return [] if bu is None else copy.deepcopy(bu["sits"])


def _body_pids(c, i, with_empty):
    """the pids of system i that have a ground: planets (not giants), big moons, belt rocks that carry something"""
    sysd, sx = _extras(c, i)
    out = []
    for b in sysd["bodies"]:
        if b.get("type", "planet") != "planet":
            continue
        pid = W.body_pid(i, b["id"])
        if b["kind"] not in GIANTS:
            out.append((pid, b["id"]))
        for m in sx["bodies"].get(b["id"], {}).get("moons", []):
            if m.get("big"):
                out.append((moon_pid(i, m["id"]), m["id"]))
    for bl in sx["belts"]:
        if bl["id"] == "asteroid_belt" and bl["kind"] != "dust":
            for k in range(3):
                out.append((asteroid_pid(i, bl["idx"], k), f"a{bl['idx']}x{k}"))
    return out


def hooks(db, near=None, now_min=None) -> list:
    """the places on the ground a quest can hang on, author side (no secrecy): [{type, sys, body (pid), at {region, cell?}, tier, tiers, faction, hook, layer: "surface"}].
    type = the site type, or "sit:<id>" for a situation. near = a system index or an iterable of them; None = every system that has people or a mark in it (slow: builds their surfaces).
    A body that is empty (level E) is only listed when near is given. now_min is accepted for the call shape of sysmarks.hooks and ignored: nothing here moves with time."""
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    if near is None:
        systems = [i for i in range(c.g.n) if _sysfacts(c, i)["seat"] or _sysfacts(c, i)["marks"]]
    else:
        systems = [int(near)] if isinstance(near, (int, np.integer)) else [int(x) for x in near]
    out = []
    for i in systems:
        owner = int(c.g.owner[i])
        for pid, bid in _body_pids(c, i, near is not None):
            if near is None and level(c, i, bid) == "E":
                continue
            bu = _bundle(db, pid)
            if bu is None:
                continue
            for x in bu["sites"]:
                if x["hook"]:
                    out.append({"type": x["t"], "sys": i, "body": pid, "at": {"region": x["region"], "cell": x["cell"]}, "tier": x["tiers"][0], "tiers": list(x["tiers"]),
                                "faction": x["faction"], "hook": x["hook"], "layer": "surface"})
            for x in bu["sits"]:
                out.append({"type": "sit:" + x["id"], "sys": i, "body": pid, "at": {"region": x["region"]}, "tier": "public", "tiers": ["public"], "faction": owner,
                            "hook": x["hook"], "layer": "surface"})
    return out


# ════════════════════════════════════════════════════════════════════════════════════════════
# PLANET P4 (12-19) · the regional map (also the 3D globe's data) + the local ground map of one hex
# ════════════════════════════════════════════════════════════════════════════════════════════
#   planet.regional(db, pid, view="player") -> dict   the whole ground of a body: hex grid (zlib+base64) · regions · territory · sites · deposits · hazards · rivers · roads · planet · situations
#   planet.local(db, pid, cell, view="player") -> dict   ~30 x 20 km around one hex: sub-grid (surface.zoom) + towns / fields / pits / paths / ruins / camps / roads / river
# Grid coordinates of every polyline / point of the regional payload: x = col + 0.5 + 0.5 * (row & 1), y = row + 0.5 (x may leave [0, cols) when a line crosses the
# seam: take x mod cols), so lon = x / cols * 360 - 180 and lat = (0.5 - y / rows) * 180.  Local coordinates are km east / km north of the hex centre.
# Fog = visible_sites (P2) + the body-level fog of screen._fog_body (NoLayer unknown_place).  Nothing here moves with time; no model call; nothing is written.
import base64
import heapq
import random
import zlib

_RCACHE = {}
_RGRAPH = {}
_LCACHE = {}
_ZCACHE = {}
_NBL = {}
_XYZ = {}


@lru_cache(maxsize=1)
def _GR() -> dict:
    return json.loads((DATA / "planet_ground.json").read_text(encoding="utf-8"))


def _gx(c, r):
    return c + 0.5 + 0.5 * (r & 1), r + 0.5


def _enc(a) -> str:
    return base64.b64encode(zlib.compress(np.ascontiguousarray(a).tobytes(), 6)).decode("ascii")


def _unit(c, r, rows, cols):
    lon = 2 * math.pi * (((c + 0.5 + 0.5 * (r % 2)) / cols) % 1.0)
    lat = (0.5 - (r + 0.5) / rows) * math.pi
    cl = math.cos(lat)
    return (cl * math.cos(lon), math.sin(lat), cl * math.sin(lon))


def _steps(u, v, cols) -> float:
    """great-circle distance of two unit vectors in hex steps (one step = 2 pi / cols)"""
    d = max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1] + u[2] * v[2]))
    return math.acos(d) * cols / (2 * math.pi)


def _vctx(db, pid, view):
    """(ctx, bundle, visible sites, deposits visible?, cache key); raises screen.NoLayer for the body-level fog / a body with no ground"""
    from ..scene import Save
    from . import screen as SC, maptiers as MT
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    bu = _bundle(db, pid)
    if bu is None:
        raise SC.NoLayer("no_planet")
    save = Save(db)
    author = view == "author"
    if not author:
        SC._fog_body(save, c, view, pid, bu["i"])
    from . import pinaddr as PA
    vs = visible_sites(save, pid, view) + PA.hand_sites(save, pid, view)              # STARTPIN · the author's own towns stand beside the generated ones
    dep_ok = author or bool({m.get("tier") for m in MT.held(save, view)} & {"corporate", "government", "military"})
    key = (str(c.db), c.seed, json.dumps(c.rules, sort_keys=True, default=str), pid, author, tuple((x["id"], tuple(x["cell"]), x["t"], x["th"]) if x["src"] == "hand" else x["id"] for x in vs), dep_ok)
    return c, bu, vs, dep_ok, key, save


def _lab_of(bu):
    s, b, summ = bu["s"], bu["b"], bu["summ"]
    k = (bu["c"].seed, bu["pid"], s.key)
    if k not in _LAB:
        _LAB[k] = _labels(s, b, summ["form"], variant(bu["c"].seed, bu["pid"]), bu["c"].seed, bu["pid"])
    return _LAB[k]


# ── roads: A* on the hex grid between the visible road sites (ROADT) ────────────────────────────────────────
def _nbl(s):
    if s.key not in _NBL:
        if len(_NBL) > 4:
            _NBL.clear()
        _NBL[s.key] = s.nb.T.tolist()
    return _NBL[s.key]


def _xyz(s):
    if s.key not in _XYZ:
        if len(_XYZ) > 4:
            _XYZ.clear()
        P = _dirs(s)[0].reshape(-1, 3)
        _XYZ[s.key] = (P[:, 0].tolist(), P[:, 1].tolist(), P[:, 2].tolist())
    return _XYZ[s.key]


def _astar(nbl, cost, src, dst, xyz, cols, cap=25000):
    """weighted A* (chord distance x2.2 / step: a road is not required to be the optimum, only cheap and stable)"""
    if src == dst:
        return 0.0, [src]
    X, Y, Zc = xyz
    hw = 2.2 * cols / (2 * math.pi)
    dx, dy, dz = X[dst], Y[dst], Zc[dst]
    h = lambda i: hw * math.sqrt((X[i] - dx) ** 2 + (Y[i] - dy) ** 2 + (Zc[i] - dz) ** 2)
    gs, par, heap, n = {src: 0.0}, {src: -1}, [(h(src), 0.0, src)], 0
    while heap:
        f, g, i = heapq.heappop(heap)
        if g > gs.get(i, 1e18):
            continue
        if i == dst:
            path = []
            while i >= 0:
                path.append(i)
                i = par[i]
            return g, path[::-1]
        n += 1
        if n > cap:
            return None
        ci = cost[i]
        for j in nbl[i]:
            if j < 0:
                continue
            cj = cost[j]
            if cj == math.inf:
                continue
            ng = g + (ci + cj) / 2
            if ng < gs.get(j, 1e18):
                gs[j] = ng
                par[j] = i
                heapq.heappush(heap, (ng + h(j), ng, j))
    return None


def _road_cost(bu, lab, labs, river_idx):
    G = _GR()
    s = bu["s"]
    sea = set(_T()["sea_labels"])
    bc = np.array([math.inf if l in sea else float(G["bcost"].get(l, 1.5)) for l in labs], np.float64)
    bio = np.searchsorted(labs, lab.ravel())
    elev = s.elev.ravel().astype(np.float64)
    cost = bc[bio] * (1 + 3 * np.maximum(0, elev - 0.6))
    if river_idx:
        ri = np.fromiter(river_idx, np.int64)
        cost[ri] *= 1.3
    return cost.tolist()


def _roads(bu, lab, labs, vs, river_idx):
    G = _GR()
    s = bu["s"]
    rows, cols = s.rows, s.cols
    roadt, seat = set(G["roadt"]), set(G["seat"])
    cost = _road_cost(bu, lab, labs, river_idx)
    nodes = []
    for x in sorted(vs, key=lambda q: q["id"]):
        if x["t"] in roadt and x["t"] not in seat:
            idx = x["cell"][1] * cols + x["cell"][0]
            if cost[idx] != math.inf:
                nodes.append((x, idx))
    N = len(nodes)
    if N < 2:
        return []
    nbl = _nbl(s)
    # land components of the nodes (a road never crosses water)
    comp, nc = {}, 0
    for _, idx in nodes:
        if idx in comp:
            continue
        comp[idx] = nc
        q = [idx]
        for i in q:
            for j in nbl[i]:
                if j >= 0 and j not in comp and cost[j] != math.inf:
                    comp[j] = nc
                    q.append(j)
        nc += 1
    U = [_unit(idx % cols, idx // cols, rows, cols) for _, idx in nodes]
    dist = [[_steps(U[i], U[j], cols) for j in range(N)] for i in range(N)]
    runs = {}
    lim = max(30.0, cols * 0.14)                                   # no road between sites further apart than this (hex steps): the far side of a planet is another journey

    def run(i, j):
        k = (i, j) if i < j else (j, i)
        if k not in runs:
            a, b = k
            runs[k] = _astar(nbl, cost, nodes[a][1], nodes[b][1], _xyz(s), cols) if comp[nodes[a][1]] == comp[nodes[b][1]] else None
        return runs[k]
    E = set()
    for i in range(N):
        near = sorted((j for j in range(N) if j != i and dist[i][j] <= lim and comp[nodes[j][1]] == comp[nodes[i][1]]), key=lambda j: (dist[i][j], j))[:3]
        for j in near:
            E.add((min(i, j), max(i, j)))
    uf = list(range(N))

    def fd(a):
        while uf[a] != a:
            uf[a] = uf[uf[a]]
            a = uf[a]
        return a
    pick, have = [], set()

    def kruskal(edges):
        for c_, i, j in sorted(edges):
            a, b = fd(i), fd(j)
            if a != b:
                uf[a] = b
                pick.append((c_, i, j))
                have.add((i, j))
    ed = [(r[0], i, j) for i, j in sorted(E) for r in [run(i, j)] if r]
    kruskal(ed)
    while True:                                                    # the nearest-4 graph can leave a land component in pieces: bridge the closest pair
        best = None
        for i in range(N):
            for j in range(i + 1, N):
                if dist[i][j] <= lim and comp[nodes[i][1]] == comp[nodes[j][1]] and fd(i) != fd(j) and (best is None or dist[i][j] < best[0]):
                    best = (dist[i][j], i, j)
        if best is None:
            break
        r = run(best[1], best[2])
        if r is None:
            uf[fd(best[1])] = fd(best[2])
            continue
        kruskal([(r[0], best[1], best[2])])
    urban = {"capital", "city", "town", "spaceport"}
    base = list(pick)
    avg = (sum(p[0] for p in base) / len(base)) if base else 0
    for c_, i, j in sorted(ed):                                    # extra links so the towns are not a pure tree
        if (i, j) not in have and nodes[i][0]["t"] in urban and nodes[j][0]["t"] in urban and len(pick) < N * 1.4 and c_ < avg * 1.5:
            pick.append((c_, i, j))
            have.add((i, j))
    out = []
    for c_, i, j in sorted(pick, key=lambda p: (p[1], p[2])):
        path = runs[(i, j)][1]
        pts, px = [], None
        for q in path:
            x, y = _gx(q % cols, q // cols)
            if px is not None:
                if x - px > cols / 2:
                    x -= cols
                elif px - x > cols / 2:
                    x += cols
            px = x
            pts.append([round(x, 1), round(y, 1)])
        ta, tb = nodes[i][0]["t"], nodes[j][0]["t"]
        ur, tr = set(G["road_urban"]), set(G["road_track"])
        cls = "hwy" if ta in ur and tb in ur else "track" if ta in tr and tb in tr else "road"
        out.append({"a": nodes[i][0]["id"], "b": nodes[j][0]["id"], "cls": cls, "minor": cls == "track", "pts": pts, "km": int(round((len(path) - 1) * s.cell_km))})
    return out


def _rivers(bu):
    s = bu["s"]
    if bu["summ"]["form"] not in _GR()["river_forms"] or not s.rivers or not math.isfinite(float(s.river_thr)):
        return [], set()
    out, cells = [], set()
    thr = float(s.river_thr)
    for rv in s.rivers:
        pts, px, amax = [], None, 0.0
        for (c, r) in rv:
            c, r = int(c), int(r)
            cells.add(r * s.cols + c)
            amax = max(amax, float(s.acc[r, c]))
            x, y = _gx(c, r)
            if px is not None:
                if x - px > s.cols / 2:
                    x -= s.cols
                elif px - x > s.cols / 2:
                    x += s.cols
            px = x
            pts.append([round(x, 1), round(y, 1)])
        if len(pts) > 1:
            out.append({"w": 1 + (amax >= 4 * thr) + (amax >= 16 * thr), "pts": pts})
    return out, cells


def _territory(bu, regs, vs):
    """port of genTerritory on regions: a faction's influence on a region = its strongest site's falloff (own region = 0.9 + rank); the strongest faction holds it (sea regions never)"""
    G = _GR()
    s = bu["s"]
    cols = s.cols
    out = {}
    for gi, g in enumerate(regs):
        if g["sea"]:
            continue
        cu = _unit(g["center"][0], g["center"][1], s.rows, cols)
        best, bf = 0.0, None
        for fk, F in G["fac"].items():
            infl = 0.0
            for x in vs:
                R = F["R"].get(x["t"])
                if not R:
                    continue
                if x["region"] == g["id"]:
                    infl = max(infl, 0.9 + 0.01 * G["rank"].get(x["t"], 0))
                else:
                    d = _steps(cu, _unit(x["cell"][0], x["cell"][1], s.rows, cols), cols)
                    infl = max(infl, 1 - d / (R * cols / G["territory_scale"]))
            if infl > best + 1e-9:
                best, bf = infl, fk
        if bf:
            out[gi] = bf
    return out


def _core(c, bu, vs, dep_ok, key, view):
    """the regional payload + the internals the local map reads; cached by (campaign, seed, rules, body, author?, visible site ids, deposit tier)"""
    hit = _RCACHE.get(key)
    if hit is not None:
        return hit
    G, T = _GR(), _T()
    s, b, summ, pid = bu["s"], bu["b"], bu["summ"], bu["pid"]
    author = key[4]
    rows, cols = s.rows, s.cols
    regs = summ["regions"]
    id2i = {g["id"]: k for k, g in enumerate(regs)}
    lab = _lab_of(bu)
    labs = np.unique(lab)
    bio = np.searchsorted(labs, lab).astype(np.uint8)
    lut = np.zeros(max(id2i) + 1, np.uint16)
    for gid, k in id2i.items():
        lut[gid] = k
    reg_flat = _members(s, b, c.seed, pid)
    reg = lut[reg_flat].reshape(rows, cols)
    elev8 = np.clip(np.rint(s.elev.astype(np.float64) * 255), 0, 255).astype(np.uint8)
    terr = _territory(bu, regs, vs)
    hz = [{"region": id2i[h["region"]], "kind": h["kind"], "th": h["th"], "why": h["why"], "x": _gx(*regs[id2i[h["region"]]]["center"])[0], "y": _gx(*regs[id2i[h["region"]]]["center"])[1]} for h in bu["hazards"]]
    hz_by = {}
    for h in hz:
        hz_by.setdefault(h["region"], h)
    rg_out = []
    for k, g in enumerate(regs):
        row = {"i": k, "name": g["name"], "main": g["main"], "mix": g["mix"], "sea": g["sea"], "land": g["land"], "cells": g["cells"], "center": g["center"], "lat": g["lat"], "lon": g["lon"], "res": list(g["res"])}
        if k in hz_by:
            row["hazard"] = {"kind": hz_by[k]["kind"], "th": hz_by[k]["th"], "why": hz_by[k]["why"]}
        if k in terr:
            row["faction"] = terr[k]
        rg_out.append(row)
    fac_out = [{"fk": fk, "th": G["fac"][fk]["th"], "c": G["fac"][fk]["c"], "regions": sorted(k for k, f in terr.items() if f == fk)} for fk in G["fac"] if any(f == fk for f in terr.values())]
    urb, rank, roadt, seat = set(G["urb"]), G["rank"], set(G["roadt"]), set(G["seat"])
    st_out = []
    for x in vs:
        gx_, gy_ = _gx(*x["cell"])
        row = {"id": x["id"], "t": x["t"], "th": x["th"], "icon": x["icon"], "tiers": x["tiers"], "restricted": x["restricted"], "region": id2i[x["region"]], "cell": x["cell"], "x": gx_, "y": gy_,
               "faction": x["faction"], "rank": rank.get(x["t"], 1), "urban": x["t"] in urb, "road": x["t"] in roadt and x["t"] not in seat, "seat": x["t"] in seat, "place_id": x.get("place_id") or site_place_id(pid, x["id"])}
        if author:
            row["hook"] = x["hook"]
            row["src"] = x["src"]
        st_out.append(row)
    dep = []
    if dep_ok:
        Rt = _R()
        flat_lab, flat_reg = lab.ravel(), reg_flat
        mine = {"mine", "icemine", "claim", "drill", "rig", "massdriver"}
        for x in summ["resources"]:
            if x["v"] < 2 and not (x["k"] == "exo" and x["v"]):
                continue
            for gi, g in enumerate(regs):
                if x["th"] not in g["res"]:
                    continue
                idx = np.nonzero(flat_reg == g["id"])[0]
                m = np.isin(flat_lab[idx], Rt["where"][x["k"]])
                cand = idx[m] if m.any() else idx
                j = int(cand[int(rng(c.seed, "planet.dep", pid, x["k"], g["id"]).random() * len(cand))])
                cc, rr = int(j % cols), int(j // cols)
                gx_, gy_ = _gx(cc, rr)
                tk = next((q["id"] for q in vs if q["t"] in mine and id2i[q["region"]] == gi), None)
                dep.append({"k": x["k"], "th": x["th"], "v": x["v"], "region": gi, "cell": [cc, rr], "x": gx_, "y": gy_, "taken": tk})
    rivers, river_idx = _rivers(bu)
    roads = _roads(bu, lab, labs, vs, river_idx)
    sits = []
    vis_ids = {(q["region"], q["t"]) for q in vs}
    for q in bu["sits"]:
        wh = next((x["where"] for x in _SIT()["situations"] if x["id"] == q["id"]), None)
        if not author and isinstance(wh, list) and not any((q["region"], t) in vis_ids for t in wh):
            continue
        sits.append({"id": q["id"], "th": q["th"], "why": q["why"], "tone": q["tone"], "offer": q["offer"], "region": id2i[q["region"]]})
        if author:
            sits[-1]["hook"] = q["hook"]
    sea_set = set(T["sea_labels"])
    out = {
        "name": b.get("name") or pid, "sys": bu["i"], "level": bu["info"]["level"], "author": author,
        "grid": {"rows": rows, "cols": cols, "cell_km": round(float(s.cell_km), 2), "sea_level": SEA_LEVEL, "enc": "zlib+base64", "order": "row-major, row 0 = north, cols wrap",
                 "elev": _enc(elev8), "bio": _enc(bio), "reg": _enc(reg.astype("<u2")),
                 "labels": [str(l) for l in labs], "label_th": [T["biome_th"].get(str(l), str(l)) for l in labs], "label_sea": [str(l) in sea_set for l in labs]},
        "regions": rg_out, "territory": fac_out, "sites": st_out, "deposits": dep, "hazards": hz, "rivers": rivers, "roads": roads,
        "planet": {"form": summ["form"], "form_th": summ["form_th"], "variant": summ["variant"], "climate": summ["climate"], "life": summ["life"], "resources": summ["resources"],
                   "gravity_g": b.get("gravity_g"), "radius_km": round(float(s.cell_km) * rows / math.pi, 0)},
        "situations": sits,
    }
    internal = {"lab": lab, "labs": labs, "reg": reg, "regs": regs, "id2i": id2i, "terr": terr, "sites": vs, "roads": roads, "rivers": rivers, "river_idx": river_idx, "hz": hz_by, "sea_set": sea_set}
    if len(_RCACHE) > 24:
        _RCACHE.clear()
    _RCACHE[key] = {"out": out, "int": internal}
    return _RCACHE[key]


def regional(db, pid, view="player") -> dict:
    """the regional map + 3D globe data of one body (see the block comment above for the coordinate rules).
    Keys: name sys level author · grid{rows cols cell_km sea_level enc order elev bio reg labels label_th label_sea} · regions[{i name main mix sea land cells center lat lon res hazard? faction?}] ·
    territory[{fk th c regions}] · sites[{id t th icon tiers restricted region cell x y faction rank urban road seat place_id (hook src: author only)}] ·
    deposits[{k th v region cell x y taken}] (only with a corporate/government/military map, or author) · hazards[{region kind th why x y}] · rivers[{w pts}] · roads[{a b cls minor pts km}] ·
    planet{form form_th variant climate life resources gravity_g radius_km} · situations[{id th why tone offer region (hook: author only)}].
    The dict is cached and shared: never mutate it. Raises NotArmband (disc world) / screen.NoLayer (no_planet | unknown_place)."""
    c, bu, vs, dep_ok, key, save = _vctx(db, pid, view)
    out = _core(c, bu, vs, dep_ok, key, view)["out"]
    from . import pinaddr as PA
    hand = PA.alias(save.db).get(pid)
    if hand in save.places and (view == "author" or not PA.hidden(save, hand)):       # STARTPIN · the author's name for this world
        out = dict(out, name=save.place_name(hand))
    if any(x["src"] == "hand" for x in vs):                                          # a room inside the town: the screen's 📍 stands on the town
        from .. import atlas
        ch = set(atlas.chain(save, save.here()))
        out = dict(out, sites=[dict(x, here=True) if x["place_id"] in ch else x for x in out["sites"]])
    return out


# ── local ground map of one hex ───────────────────────────────────────────────────────────────────────────────
def _cell_arg(cell, s):
    from . import screen as SC
    try:
        if isinstance(cell, str):
            cell = [int(v) for v in cell.replace(":", ",").replace(";", ",").split(",")]
        cc, rr = int(cell[0]), int(cell[1])
    except (TypeError, ValueError, IndexError):
        raise SC.NoLayer("no_lane")
    if not (0 <= cc < s.cols and 0 <= rr < s.rows):
        raise SC.NoLayer("bad_cell")
    return cc, rr


def _sub_labels(bu, lab, cc, rr, Z):
    """per sub-cell label ids for the local grid: a sea-capable form follows the zoomed elevation (below sea = the hex's sea label or 'shelf', above = the hex land label or 'beach');
    a garden world also takes the engine biome of the zoomed cell; every other form keeps the hex label"""
    from . import surface as S
    T = _T()
    sea_set = set(T["sea_labels"])
    form = bu["summ"]["form"]
    l0 = str(lab[rr, cc])
    n = Z["n"]
    out = np.full((n, n), l0, "U10")
    if form in ("garden", "eyeball", "ocean"):
        low = Z["elev"] <= SEA_LEVEL
        if form == "garden":
            bm = T["engine_biome_map"]
            land = np.array([[bm[S.BIOME_ORDER[int(v)]] for v in row] for row in Z["biome"]], "U10")
            land = np.where(np.isin(land, list(sea_set)), "beach", land)
            if l0 in sea_set:
                out = np.where(low, np.full((n, n), l0), np.full((n, n), "beach"))
            else:
                out = np.where(low, "shelf", land)
        elif l0 in sea_set:
            out = np.where(low, np.full((n, n), l0), np.full((n, n), "reef" if form == "ocean" else "beach"))
        else:
            out = np.where(low, "shelf", np.full((n, n), l0))
    return out


def local(db, pid, cell, view="player") -> dict:
    """the ground map around one hex (km east / north of its centre; window = 30 x 20 km). Keys: cell hex{cell region region_name label label_th elev temp moist lat lon river faction hazard?} ·
    window{w_km h_km center cell} · sub{n sub_km enc elev(uint16 0..65535 = 0..1, row 0 = north) bio(uint8 index into labels) labels label_th label_sea} · contour{step lo hi} ·
    sites[{id t th icon x y faction rank urban}] · roads[{a b cls minor pts}] · river[{w pts}] · settlements[{site t x y R round streets[[x1 y1 x2 y2 main]] roofs[[x y w h a round color]]}] ·
    crop_colors · fields[[x0 y0 x1 y1 x2 y2 x3 y3 color flags]] (flags: 1 furrow, 2 vertical) · pits[{id kind x y R a}] · misc[{k wall|tent|crash x y a L?}] · paths[[[x y] x3]] · hamlets[{x y nat}].
    A hex with no visible site and no col / nat territory is wild ground: the lists above are empty. Cached; never mutate."""
    c, bu, vs, dep_ok, key, _ = _vctx(db, pid, view)
    s = bu["s"]
    cc, rr = _cell_arg(cell, s)
    lk = key + (cc, rr)
    if lk in _LCACHE:
        return _LCACHE[lk]
    C = _core(c, bu, vs, dep_ok, key, view)
    I = C["int"]
    G, T = _GR(), _T()
    from . import surface as S
    zk = (s.key, cc, rr)
    if zk not in _ZCACHE:
        if len(_ZCACHE) > 64:
            _ZCACHE.clear()
        _ZCACHE[zk] = S.zoom(s, cc, rr, pack=c.pack)
    Z = _ZCACHE[zk]
    n, sub_km = int(Z["n"]), float(Z["sub_km"])
    elev = np.asarray(Z["elev"], np.float64)
    sl = _sub_labels(bu, I["lab"], cc, rr, Z)
    sl_labs = np.unique(sl)
    sl_idx = np.searchsorted(sl_labs, sl).astype(np.uint8)
    form = bu["summ"]["form"]
    lat = (0.5 - (rr + 0.5) / s.rows) * 180
    coslat = max(0.05, math.cos(math.radians(lat)))
    Wk, Hk = float(G["window_km"][0]), float(G["window_km"][1])
    gy_, gx_ = np.gradient(elev, sub_km)
    slope = np.hypot(gy_, gx_)
    sea_ok = form in G["fertile_forms"]
    l0 = str(I["lab"][rr, cc])
    sea_set = I["sea_set"]

    def cellof(x, y):
        return min(n - 1, max(0, int(n / 2 - y / sub_km))), min(n - 1, max(0, int(x / sub_km + n / 2)))

    def land_ok(x, y):
        if not sea_ok:
            return l0 not in sea_set
        return elev[cellof(x, y)] > (SEA_LEVEL if l0 in sea_set else SEA_LEVEL - 0.03)

    def fertile(x, y):
        i, j = cellof(x, y)
        return land_ok(x, y) and sea_ok and str(sl[i, j]) in G["fertile"] and slope[i, j] <= G["slope_max"]

    gi = int(I["reg"][rr, cc])
    fk = I["terr"].get(gi)
    here = [x for x in vs if x["cell"] == [cc, rr]]
    r0 = rng(c.seed, "planet.local", pid, cc, rr)
    spos, sites_out = {}, []
    for x in here:                                                 # each site sits a stable spot inside the window, not on top of another
        rs = rng(c.seed, "planet.local.site", pid, x["id"])
        for _ in range(8):
            px, py = (rs.random() - 0.5) * (Wk - 6), (rs.random() - 0.5) * (Hk - 6)
            if all(math.hypot(px - q[0], py - q[1]) > 2.5 for q in spos.values()):
                break
        spos[x["id"]] = (round(px, 2), round(py, 2))
        sites_out.append({"id": x["id"], "t": x["t"], "th": x["th"], "icon": x["icon"], "x": spos[x["id"]][0], "y": spos[x["id"]][1], "faction": x["faction"],
                          "rank": G["rank"].get(x["t"], 1), "urban": x["t"] in set(G["urb"])})
    # roads / river of the regional map that pass through this hex (grid offsets -> km)
    def tokm(px, py, ox, oy):
        return [round((px - ox) * s.cell_km * coslat, 2), round(-(py - oy) * s.cell_km, 2)]

    def through(pts):
        outl = []
        for k, p in enumerate(pts):
            r_ = int(p[1] - 0.5)
            c_ = int(round(p[0] - 0.5 - 0.5 * (r_ & 1))) % s.cols
            if (c_, r_) != (cc, rr):
                continue
            ox, oy = p[0], p[1]
            seg = []
            if k > 0:
                seg.append(tokm((pts[k - 1][0] + ox) / 2, (pts[k - 1][1] + oy) / 2, ox, oy))
            seg.append([0.0, 0.0])
            if k + 1 < len(pts):
                seg.append(tokm((pts[k + 1][0] + ox) / 2, (pts[k + 1][1] + oy) / 2, ox, oy))
            outl.append((k, seg))
        return outl
    roads_out, sid = [], {x["id"] for x in here}
    for rd in I["roads"]:
        for k, seg in through(rd["pts"]):
            if k == 0 and rd["a"] in spos:
                seg[seg.index([0.0, 0.0])] = list(spos[rd["a"]])
            if k == len(rd["pts"]) - 1 and rd["b"] in spos:
                seg[seg.index([0.0, 0.0])] = list(spos[rd["b"]])
            roads_out.append({"a": rd["a"], "b": rd["b"], "cls": rd["cls"], "minor": rd["minor"], "pts": seg})
    river_out = []
    for rv in I["rivers"]:
        for k, seg in through(rv["pts"]):
            river_out.append({"w": rv["w"], "pts": seg})
    F = {"settlements": [], "fields": [], "pits": [], "misc": [], "paths": [], "hamlets": []}
    crops = ["#a9c46a", "#d2c068", "#8fb458", "#c4a860", "#9a7a4c", "#b6cf7c", "#e0d284", "#c9b24e", "#a08a5c"]
    clamp = lambda v, a, b: max(a, min(b, v))
    inwin = lambda x, y, m=0: -Wk / 2 - m <= x <= Wk / 2 + m and -Hk / 2 - m <= y <= Hk / 2 + m
    loc_roads = [r["pts"] for r in roads_out if len(r["pts"]) > 1]

    def near_road(x, y):
        bd, bp, ba = 1e9, None, None
        for pl in loc_roads:
            for i in range(len(pl) - 1):
                ax, ay, bx, by = pl[i][0], pl[i][1], pl[i + 1][0], pl[i + 1][1]
                dx, dy = bx - ax, by - ay
                l2 = dx * dx + dy * dy or 1e-9
                u = clamp(((x - ax) * dx + (y - ay) * dy) / l2, 0, 1)
                px_, py_ = ax + dx * u, ay + dy * u
                d = math.hypot(px_ - x, py_ - y)
                if d < bd:
                    bd, bp, ba = d, [px_, py_], math.atan2(dy, dx)
        return bd, bp, ba
    r0t = G["r0t"]
    urb_here = [x for x in here if x["t"] in r0t]

    def town(cx0, cy0, R0, ang, rr_, round_, site, t, small):
        s_ = clamp(R0 * 0.14, 0.1, 0.2)
        ca, sa = math.cos(ang), math.sin(ang)
        W2 = lambda u, w: (cx0 + u * ca - w * sa, cy0 + u * sa + w * ca)
        Rv = R0 * 0.85
        K = max(1, int(R0 // s_))
        streets, roofs = [], []
        for k in range(-K, K + 1):
            u = k * s_ + ((rr_() - 0.5) * 0.03 if k else 0)
            if abs(u) > R0 * 0.98 or (k and abs(k) >= 2 and rr_() < 0.22):
                continue
            lv = Rv * math.sqrt(max(0.02, 1 - (u / R0) ** 2)) * ((0.7 + 0.3 * rr_()) if k else 1)
            a1, a2 = W2(u, -lv), W2(u, lv)
            streets.append([round(a1[0], 2), round(a1[1], 2), round(a2[0], 2), round(a2[1], 2), int(k == 0)])
        for k in range(-K, K + 1):
            w = k * s_ * 0.9 + ((rr_() - 0.5) * 0.03 if k else 0)
            if abs(w) > Rv * 0.98 or (k and abs(k) >= 2 and rr_() < 0.22):
                continue
            lu = R0 * math.sqrt(max(0.02, 1 - (w / Rv) ** 2)) * ((0.7 + 0.3 * rr_()) if k else 1)
            a1, a2 = W2(-lu, w), W2(lu, w)
            streets.append([round(a1[0], 2), round(a1[1], 2), round(a2[0], 2), round(a2[1], 2), int(k == 0)])
        for iu in range(-K - 1, K + 1):
            for iv in range(-K - 1, K + 1):
                cu, cv = (iu + 0.5) * s_, (iv + 0.5) * s_ * 0.9
                rad = math.hypot(cu / R0, cv / Rv)
                if rad > 0.97 or rr_() > 0.96 - 0.55 * rad * rad:
                    continue
                per = 1 if small else 2
                for q in range(per):
                    off = 0 if per == 1 else (1 if q else -1) * s_ * 0.2
                    x, y = W2(cu + ((rr_() - 0.5) * s_ * 0.4 if round_ else 0), cv + off + ((rr_() - 0.5) * s_ * 0.3 if round_ else 0))
                    if not land_ok(x, y):
                        continue
                    big = rr_() < 0.08
                    wq = s_ * (0.5 if round_ else 0.52 + 0.2 * rr_()) * (1.5 if big else 1)
                    hq = s_ * (0.5 if round_ else 0.28 + 0.1 * rr_()) * (1.4 if big else 1)
                    aq = ang + (rr_() * 3 if round_ else (rr_() - 0.5) * 0.06)
                    roofs.append([round(x, 2), round(y, 2), round(wq, 3), round(hq, 3), round(aq, 3), int(round_), int(rr_() * 5)])
        F["settlements"].append({"site": site, "t": t, "x": round(cx0, 2), "y": round(cy0, 2), "R": R0, "round": bool(round_), "streets": streets, "roofs": roofs})

    occ = set()
    okey = lambda x, y: (int(math.floor(x / 0.16)), int(math.floor(y / 0.16)))

    def parcels(cx0, cy0, rin, rout, tries, rr_, base_ang):
        for _ in range(tries):
            if len(F["fields"]) >= 700:
                return
            r = rin + (rout - rin) * rr_() ** 1.5
            a = rr_() * 6.283
            bx, by = cx0 + math.cos(a) * r, cy0 + math.sin(a) * r * 0.85
            if not inwin(bx, by) or not fertile(bx, by):
                continue
            nd, _, na = near_road(bx, by) if loc_roads else (99, None, None)
            wr = 0.55 + 0.45 * (1 - nd / 2.2) if nd < 2.2 else 0.3
            if rr_() > wr * (1 - 0.55 * (r - rin) / max(1e-6, rout - rin)):
                continue
            ang = (na if na is not None and nd < 2.5 else base_ang) + (rr_() - 0.5) * 0.3
            ci = int(rr_() * 7.99)
            BW, BH = 0.9 + 1.1 * rr_(), 0.55 + 0.8 * rr_()
            ca, sa = math.cos(ang), math.sin(ang)

            def rec(u0, v0, w, h, d):
                if len(F["fields"]) >= 700:
                    return
                small = w < 0.34 or h < 0.34
                if d > 4 or (d >= 1 and w * h < 0.14 + 0.2 * rr_()) or (small and rr_() < 0.7):
                    jx = lambda: (rr_() - 0.5) * 0.05
                    cs4 = [(u0 + jx(), v0 + jx()), (u0 + w + jx(), v0 + jx()), (u0 + w + jx(), v0 + h + jx()), (u0 + jx(), v0 + h + jx())]
                    cs4 = [(bx + uu * ca - vv * sa, by + uu * sa + vv * ca) for uu, vv in cs4]
                    mx, my = (cs4[0][0] + cs4[2][0]) / 2, (cs4[0][1] + cs4[2][1]) / 2
                    if not inwin(mx, my) or not fertile(mx, my):
                        return
                    if any(math.hypot(q["x"] - mx, q["y"] - my) < r0t[q["t"]] * 1.15 for q in urb_here_pos):
                        return
                    kk = okey(mx, my)
                    if kk in occ:
                        return
                    for ox in (-1, 0, 1):
                        for oy in (-1, 0, 1):
                            occ.add(okey(mx + ox * 0.16 * (1.5 if w > 0.4 else 0.8), my + oy * 0.16 * (1.5 if h > 0.4 else 0.8)))
                    col = 8 if rr_() < 0.1 else (ci + (1 if rr_() < 0.25 else 0)) % 8
                    fl = (1 if rr_() < 0.6 else 0) | (2 if w < h else 0)
                    F["fields"].append([round(v, 2) for p in cs4 for v in p] + [col, fl])
                    return
                split_u = rr_() < 0.85 if w > h else rr_() < 0.15
                f = 0.32 + 0.36 * rr_()
                if split_u:
                    rec(u0, v0, w * f, h, d + 1)
                    rec(u0 + w * f, v0, w * (1 - f), h, d + 1)
                else:
                    rec(u0, v0, w, h * f, d + 1)
                    rec(u0, v0 + h * f, w, h * (1 - f), d + 1)
            rec(-BW / 2, -BH / 2, BW, BH, 0)
    urb_here_pos = [{"x": spos[x["id"]][0], "y": spos[x["id"]][1], "t": x["t"]} for x in urb_here]
    for x in here:
        t = x["t"]
        px, py = spos[x["id"]]
        rs = rng(c.seed, "planet.local.feat", pid, x["id"])
        nd, _, na = near_road(px, py) if loc_roads else (99, None, None)
        ang0 = na if na is not None and nd < 6 else rs.random() * 3.14
        R0 = r0t.get(t)
        if R0:
            town(px, py, R0, ang0, rs.random, t == "native", x["id"], t, R0 < 0.4)
            ring = G["ring"].get(t)
            if ring:
                parcels(px, py, R0 * 1.15, R0 * 1.15 + ring[0], ring[1], rs.random, ang0)
        if t in ("mine", "icemine", "claim"):
            F["pits"].append({"id": x["id"], "kind": t, "x": px, "y": py, "R": round(0.32 + rs.random() * 0.2, 3), "a": round(rs.random() * 3, 3)})
        if t == "ruins":
            for _ in range(14):
                F["misc"].append({"k": "wall", "x": round(px + (rs.random() - 0.5) * 0.7, 2), "y": round(py + (rs.random() - 0.5) * 0.5, 2), "a": round(int(rs.random() * 2) * 1.57 + (rs.random() - 0.5) * 0.1, 3), "L": round(0.05 + rs.random() * 0.09, 3)})
        if t == "crash":
            F["misc"].append({"k": "crash", "x": px, "y": py, "a": round(rs.random() * 6.28, 3)})
        if t in ("cave", "den", "stash", "smuggle", "blackmkt"):
            for _ in range(5):
                F["misc"].append({"k": "tent", "x": round(px + (rs.random() - 0.5) * 0.35, 2), "y": round(py + (rs.random() - 0.5) * 0.3, 2), "a": round(rs.random() * 6.28, 3)})
    # hamlets: only where somebody lives (a colony / native region), near roads
    if fk in ("col", "nat") or any(q["t"] in set(G["urb"]) for q in here):
        CS = 3.4
        ow = fk
        for gy in range(int(math.floor(-Hk / 2 / CS)), int(math.floor(Hk / 2 / CS)) + 1):
            for gx in range(int(math.floor(-Wk / 2 / CS)), int(math.floor(Wk / 2 / CS)) + 1):
                rh = rng(c.seed, "planet.local.hamlet", pid, cc, rr, gx, gy)
                x, y = (gx + 0.2 + 0.6 * rh.random()) * CS, (gy + 0.2 + 0.6 * rh.random()) * CS
                p = 0.16 if ow == "col" else 0.26 if ow == "nat" else 0
                if rh.random() > p or not inwin(x, y) or not land_ok(x, y) or not fertile(x, y):
                    continue
                if any(math.hypot(q["x"] - x, q["y"] - y) < (1.5 if q["t"] in set(G["urb"]) else 0.9) for q in urb_here_pos + [{"x": spos[x_["id"]][0], "y": spos[x_["id"]][1], "t": x_["t"]} for x_ in here if x_["t"] not in r0t]):
                    continue
                nat = ow == "nat"
                nd, _, na = near_road(x, y) if loc_roads else (99, None, None)
                ang = na if na is not None and nd < 3 else rh.random() * 3.14
                town(x, y, 0.2, ang, rh.random, nat, None, "hamlet", True)
                F["hamlets"].append({"x": round(x, 2), "y": round(y, 2), "nat": nat})
                parcels(x, y, 0.3, 1.6, 12, rh.random, ang)
    nodes = [(spos[x["id"]][0], spos[x["id"]][1]) for x in here if x["t"] in set(G["urb"]) | {"mine", "farm", "ruins", "cave", "icemine", "claim"}] + [(h["x"], h["y"]) for h in F["hamlets"]]
    for i, a in enumerate(nodes):
        nd, nbp, _ = near_road(a[0], a[1]) if loc_roads else (99, None, None)
        best = None
        if nbp is not None and 0.35 < nd < 6:
            best = nbp
        elif not nd <= 0.35:
            bd = 1e9
            for j, b2 in enumerate(nodes):
                if i != j:
                    d = math.hypot(a[0] - b2[0], a[1] - b2[1])
                    if d < bd and d < 7:
                        bd, best = d, b2
        if best:
            mid = [round((a[0] + best[0]) / 2 + (best[1] - a[1]) * 0.08, 2), round((a[1] + best[1]) / 2 - (best[0] - a[0]) * 0.08, 2)]
            F["paths"].append([[a[0], a[1]], mid, [round(best[0], 2), round(best[1], 2)]])
    for k, f in enumerate(F["fields"]):
        if k % 23 == 0 and loc_roads:
            mx, my = (f[0] + f[4]) / 2, (f[1] + f[5]) / 2
            nd, nbp, _ = near_road(mx, my)
            if nbp is not None and 0.2 < nd < 1.4:
                F["paths"].append([[round(mx, 2), round(my, 2)], [round((mx + nbp[0]) / 2, 2), round((my + nbp[1]) / 2, 2)], [round(nbp[0], 2), round(nbp[1], 2)]])
    reg = I["regs"][gi]
    ctr = {"cell": [cc, rr]}
    hexinfo = {"cell": [cc, rr], "region": gi, "region_name": reg["name"], "label": l0, "label_th": T["biome_th"].get(l0, l0), "elev": round(float(s.elev[rr, cc]), 3),
               "temp": round(float(s.temp[rr, cc]), 3), "moist": round(float(s.moist[rr, cc]), 3), "lat": round(lat, 1), "lon": round((((cc + 0.5 + 0.5 * (rr % 2)) / s.cols) % 1.0) * 360 - 180, 1),
               "river": bool((rr * s.cols + cc) in I["river_idx"]), "faction": fk}
    if gi in I["hz"]:
        h = I["hz"][gi]
        hexinfo["hazard"] = {"kind": h["kind"], "th": h["th"], "why": h["why"]}
    e16 = np.clip(np.rint(elev * 65535), 0, 65535).astype("<u2")
    out = {
        "cell": [cc, rr], "hex": hexinfo, "window": {"w_km": Wk, "h_km": Hk, "center": [0, 0], "cell": [cc, rr]},
        "sub": {"n": n, "sub_km": round(sub_km, 3), "enc": "base64", "elev": base64.b64encode(e16.tobytes()).decode("ascii"), "bio": base64.b64encode(sl_idx.tobytes()).decode("ascii"),
                "labels": [str(l) for l in sl_labs], "label_th": [T["biome_th"].get(str(l), str(l)) for l in sl_labs], "label_sea": [str(l) in sea_set for l in sl_labs]},
        "contour": {"step": 0.01, "lo": round(float(elev.min()), 3), "hi": round(float(elev.max()), 3)},
        "sites": sites_out, "roads": roads_out, "river": river_out, "crop_colors": crops, **F,
    }
    if len(_LCACHE) > 48:
        _LCACHE.clear()
    _LCACHE[lk] = out
    return out


# ════════════════════════════════════════════════════════════════════════════════════════════
# PLANET P6 (12-19) · travel on a planet: route(db, pid, frm_cell, to_cell, vehicle, view) + avail(db, pid) + place_cell(save, place_id)
# ════════════════════════════════════════════════════════════════════════════════════════════
#   Cost of a step = km x mean terrain multiplier (BCOST ^ pow, road = faster, hazard region x hazard_mult) x (1 + |elev step| / slope_ref x sl/25) / speed (+ river hours, none on a road).
#   Sea: only a boat (sea = 1, a coast cell = coast_mult); a flyer is a great circle (hazard regions only force a detour). Tables: planet_ground.json veh / veh_avail / route.
#   route() answers {ok, vehicle, veh_th, km, hours, path[[x, y]] (the grid coords of P4, x unwrapped), crossings[{x, y, th, bridge}], warnings[th], via_roads_km, hazards[th], frm, to}
#   or {ok: False, why, why_th}. Planning only: nothing is written; the same inputs give the same answer.
_PCACHE = {}
_RTCACHE = {}
_HEAP = heapq


def _rt() -> dict:
    return _GR()["route"]


def vehicles() -> dict:
    """the vehicle table (Thai names, speed km/h, road factor ...) - a copy"""
    return copy.deepcopy(_GR()["veh"])


def _geo(bu):
    """the shared grid arrays of one body (cached inside the bundle): sea / coast masks, neighbour + unit-vector lists, elevation list, hazard-region cells"""
    g = bu.get("_geo")
    if g is not None:
        return g
    T = _T()
    s, summ = bu["s"], bu["summ"]
    rows, cols = s.rows, s.cols
    N = rows * cols
    lab = _lab_of(bu)
    labs = np.unique(lab)
    flat = np.searchsorted(labs, lab.ravel())
    sea_set = set(T["sea_labels"])
    sea_l = np.array([str(l) in sea_set for l in labs], bool)
    sea = sea_l[flat]
    bcg = _GR()["bcost"]
    bc_l = np.array([math.inf if str(l) in sea_set else float(bcg.get(str(l), 1.5)) for l in labs], np.float64)
    nb = np.asarray(s.nb)
    ok = nb >= 0
    seaN = sea[np.where(ok, nb, 0)] & ok
    coast = (~sea) & seaN.any(0)
    reg_flat = np.asarray(_members(s, bu["b"], bu["c"].seed, bu["pid"]))
    hz = {h["region"]: h for h in bu["hazards"]}
    hzc = np.full(N, -1, np.int64)
    for gid in hz:
        hzc[reg_flat == gid] = gid
    g = {"rows": rows, "cols": cols, "N": N, "sea": sea, "coast": coast, "bc": bc_l[flat], "nbl": _nbl(s), "xyz": _xyz(s), "R": float(s.cell_km) * rows / math.pi,
         "elev": s.elev.ravel().astype(np.float64).tolist(), "hzc": hzc, "hzl": hzc.tolist(), "hz": hz, "sea_frac": float(sea.mean()), "label_th": T["biome_th"]}
    bu["_geo"] = g
    return g


def avail(db, pid) -> list:
    """the vehicle ids that exist on this body: its form x the campaign's tech (eras.json axis_tech id) x life x water. [] for a gas giant / a body with no ground"""
    c = W.ctx(db)
    if not enabled(c):
        raise NotArmband(str(db))
    bu = _bundle(db, pid)
    if bu is None:
        return []
    from . import screen as SC
    form, tech = bu["summ"]["form"], SC._tech(c)
    life = bu["b"].get("life")
    sea_frac = _geo(bu)["sea_frac"]
    out = []
    for k, a in _GR()["veh_avail"].items():
        if k.startswith("_") or k not in _GR()["veh"]:
            continue
        if form not in a["forms"] or (a["tech"] != "*" and tech not in a["tech"]):
            continue
        if a.get("needs_life") and (life in (None, "none", "", False)):
            continue
        if a.get("needs_sea") and sea_frac < _rt()["sea_min_frac"]:
            continue
        out.append(k)
    return out


def _cell_pts(roads, cols):
    """road polylines (grid coords) -> {cell index: best class factor}"""
    rc = _rt()["road_cls"]
    out = {}
    for rd in roads:
        f = float(rc.get(rd["cls"], 1.0))
        for x, y in rd["pts"]:
            r = int(y - 0.5)
            cc = int(round(x - 0.5 - 0.5 * (r & 1))) % cols
            i = r * cols + cc
            if i not in out or f < out[i]:
                out[i] = f
    return out


def _prep(bu, C, key, vk):
    pk = (key, vk)
    hit = _PCACHE.get(pk)
    if hit is not None:
        return hit
    G, RT = _GR(), _rt()
    v = G["veh"][vk]
    g = _geo(bu)
    N = g["N"]
    sea, coast = g["sea"], g["coast"]
    roadmap = _cell_pts(C["int"]["roads"], g["cols"]) if not (v.get("fly") or v.get("boat")) else {}
    roadf = np.zeros(N, np.float64)
    for i, f in roadmap.items():
        roadf[i] = f
    if v.get("fly"):
        m = np.ones(N)
    elif v.get("boat"):
        m = np.where(sea, 1.0, np.where(coast, float(RT["coast_mult"]), np.inf))
    else:
        m = np.minimum(np.power(g["bc"], float(v["pow"])), float(RT["mult_cap"]))
        m = np.where(sea, np.inf, m)
        m = np.where(roadf > 0, np.minimum(m, float(v["road"]) * roadf), m)
    if not v.get("ignore_hazard"):
        m = np.where(g["hzc"] >= 0, m * float(RT["hazard_mult"]), m)
    riv = np.zeros(N, bool)
    if not (v.get("fly") or v.get("boat")):
        ri = np.fromiter(C["int"]["river_idx"], np.int64) if C["int"]["river_idx"] else np.zeros(0, np.int64)
        riv[ri] = True
    out = {"m": m.tolist(), "riv": riv.tolist(), "road": (roadf > 0).tolist(), "slk": (float(v["sl"]) / 25.0) / float(RT["slope_ref"]) if v["sl"] else 0.0,
           "v": float(v["v"]), "river": float(v["river"]), "hmin": float(np.min(m[np.isfinite(m)])) if np.isfinite(m).any() else 1.0}
    if len(_PCACHE) > 24:
        _PCACHE.clear()
    _PCACHE[pk] = out
    return out


def _astar_route(g, P, src, dst, cap=400000):
    X, Y, Zc = g["xyz"]
    R, nbl, el = g["R"], g["nbl"], g["elev"]
    m, riv, road, slk, v, rv = P["m"], P["riv"], P["road"], P["slk"], P["v"], P["river"]
    hk = R * P["hmin"] / v
    sq = math.sqrt
    dx, dy, dz = X[dst], Y[dst], Zc[dst]
    gs, par = {src: 0.0}, {src: -1}
    heap = [(hk * sq((X[src] - dx) ** 2 + (Y[src] - dy) ** 2 + (Zc[src] - dz) ** 2), 0.0, src)]
    pop, push = heapq.heappop, heapq.heappush
    n = 0
    while heap:
        f, gc, i = pop(heap)
        if gc > gs[i]:
            continue
        if i == dst:
            path = []
            while i >= 0:
                path.append(i)
                i = par[i]
            return gc, path[::-1]
        n += 1
        if n > cap:
            return None
        xi, yi, zi, mi, ei, ri = X[i], Y[i], Zc[i], m[i], el[i], riv[i]
        for j in nbl[i]:
            if j < 0:
                continue
            mj = m[j]
            if mj == math.inf:
                continue
            xj, yj, zj = X[j], Y[j], Zc[j]
            d = R * sq((xj - xi) ** 2 + (yj - yi) ** 2 + (zj - zi) ** 2) * (mi + mj) * 0.5
            if slk:
                d *= 1.0 + abs(el[j] - ei) * slk
            c = gc + d / v
            if rv and riv[j] and not ri and not road[j]:
                c += rv
            if c < gs.get(j, 1e18):
                gs[j] = c
                par[j] = i
                push(heap, (c + hk * sq((xj - dx) ** 2 + (yj - dy) ** 2 + (zj - dz) ** 2), c, j))
    return None


def _greedy_line(g, src, dst):
    """the straight line of a flyer on the hex grid: each step goes to the neighbour nearest the destination (a great circle, staircased)"""
    X, Y, Zc = g["xyz"]
    nbl = g["nbl"]
    dx, dy, dz = X[dst], Y[dst], Zc[dst]
    path, i = [src], src
    for _ in range(g["cols"] * 2):
        if i == dst:
            return path
        bj, bd = None, (X[i] - dx) ** 2 + (Y[i] - dy) ** 2 + (Zc[i] - dz) ** 2
        for j in nbl[i]:
            if j < 0:
                continue
            d = (X[j] - dx) ** 2 + (Y[j] - dy) ** 2 + (Zc[j] - dz) ** 2
            if d < bd - 1e-15:
                bj, bd = j, d
        if bj is None:
            return None
        path.append(bj)
        i = bj
    return None


def _plain(cells, cols):
    """path cells -> grid coords x (unwrapped across the seam) y"""
    pts, px = [], None
    for q in cells:
        x, y = _gx(q % cols, q // cols)
        if px is not None:
            if x - px > cols / 2:
                x -= cols
            elif px - x > cols / 2:
                x += cols
        px = x
        pts.append([round(x, 1), round(y, 1)])
    return pts


def _fail(why, th):
    return {"ok": False, "why": why, "why_th": th}


def route(db, pid, frm_cell, to_cell, vehicle, view="player") -> dict:
    """see the block comment above. Raises NotArmband (disc world) / screen.NoLayer (no_planet | unknown_place for a player who may not see the body | no_lane | bad_cell)."""
    c, bu, vs, dep_ok, key, _ = _vctx(db, pid, view)
    s = bu["s"]
    cols = s.cols
    a, b = _cell_arg(frm_cell, s), _cell_arg(to_cell, s)
    G, RT = _GR(), _rt()
    vk = str(vehicle or "")
    if vk not in G["veh"]:
        return _fail("bad_vehicle", "ไม่รู้จักพาหนะนี้")
    if vk not in avail(db, pid):
        return _fail("no_vehicle", f"ดาวนี้ไม่มี{G['veh'][vk]['th']}")
    rk = (key, a, b, vk)
    if rk in _RTCACHE:
        return _RTCACHE[rk]
    C = _core(c, bu, vs, dep_ok, key, view)
    g, P = _geo(bu), _prep(bu, C, key, vk)
    V = G["veh"][vk]
    src, dst = a[1] * cols + a[0], b[1] * cols + b[0]
    m = P["m"]
    out = None
    if m[src] == math.inf or m[dst] == math.inf:
        which = "ต้นทาง" if m[src] == math.inf else "ปลายทาง"
        out = _fail("blocked_start" if m[src] == math.inf else "blocked_end", f"{which}ไปด้วย{V['th']}ไม่ได้" + (" (ต้องมีน้ำหรือชายฝั่ง)" if V.get("boat") else " (เป็นผืนน้ำ)"))
    else:
        path, hours, gc_km = None, None, None
        if V.get("fly"):
            line = _greedy_line(g, src, dst)
            if line is not None and all(g["hzl"][q] < 0 for q in line):
                X, Y, Zc = g["xyz"]
                gc_km = g["R"] * math.acos(max(-1.0, min(1.0, X[src] * X[dst] + Y[src] * Y[dst] + Zc[src] * Zc[dst])))
                path, hours = line, gc_km / V["v"]
        if path is None:
            r = _astar_route(g, P, src, dst)
            if r is None:
                out = _fail("no_route", f"ไม่มีทางไปถึงด้วย{V['th']} — มีน้ำ ภูเขา หรือเขตอันตรายขวางทั้งหมด ลองเปลี่ยนพาหนะ")
            else:
                hours, path = r
        if out is None:
            X, Y, Zc = g["xyz"]
            R = g["R"]
            km = rkm = 0.0
            hz_seen, crossings, warn = {}, [], []
            for t_ in range(len(path)):
                q = path[t_]
                if g["hzl"][q] >= 0:
                    hz_seen.setdefault(g["hzl"][q], t_)
                if t_:
                    p = path[t_ - 1]
                    d = R * math.sqrt((X[q] - X[p]) ** 2 + (Y[q] - Y[p]) ** 2 + (Zc[q] - Zc[p]) ** 2)
                    km += d
                    if P["road"][q] and P["road"][p]:
                        rkm += d
                    if P["riv"][q] and not P["riv"][p]:
                        x, y = _plain([q], cols)[0]
                        br = bool(P["road"][q])
                        crossings.append({"x": x, "y": y, "bridge": br, "th": "สะพานบนถนน" if br else f"ข้ามแม่น้ำ — {V.get('cross') or 'ข้ามเอง'}"})
            if gc_km is not None:
                km = gc_km
            hzs = []
            for gid, t_ in sorted(hz_seen.items(), key=lambda kv: kv[1]):
                h = g["hz"][gid]
                hzs.append(h["th"])
                where = "ต้นทาง" if g["hzl"][src] == gid else "ปลายทาง" if g["hzl"][dst] == gid else "ระหว่างทาง"
                warn.append(f"{where}อยู่ในเขตอันตราย: {h['th']} — {h['why']}" if where != "ระหว่างทาง" else f"ผ่านเขตอันตราย: {h['th']} — {h['why']} (เลี่ยงไม่ได้)")
            out = {"ok": True, "vehicle": vk, "veh_th": V["th"], "km": round(km, 1), "hours": round(float(hours), 2), "path": _plain(path, cols), "crossings": crossings,
                   "warnings": warn, "via_roads_km": round(rkm, 1), "hazards": hzs, "frm": list(a), "to": list(b)}
    if len(_RTCACHE) > int(RT["cache"]):
        _RTCACHE.clear()
    _RTCACHE[rk] = out
    return out


def hand_cell(save, place_id):
    """STARTPIN 12-22 · the cell of the pinned hand-made place that `place_id` is inside of (or is), or None"""
    from .. import atlas
    for q in atlas.chain(save, place_id):
        if ((save.places.get(q) or {}).get("cosmos") or {}).get("hand"):
            return place_cell(save, q)
    return None


def place_cell(save, place_id):
    """(body pid, [col, row]) of a place on an armband ground, or None. A site place `srf_<pid>_<site>` -> its site's cell; a place card with cosmos.cell (+ a cosmos.body) -> that cell."""
    if not isinstance(place_id, str):
        return None
    c = W.ctx(save.db)
    if not enabled(c):
        return None
    if place_id.startswith("srf_"):
        rest = place_id[4:]
        parts = rest.split("_")
        for n in range(2, len(parts)):
            pid = "_".join(parts[:n])
            if parse_pid(pid) is None:
                continue
            sid = "_".join(parts[n:])
            try:
                hit = next((x for x in sites(save.db, pid) if x["id"] == sid), None)
            except Exception:
                return None
            return (pid, list(hit["cell"])) if hit else None
        return None
    cs = (save.places.get(place_id) or {}).get("cosmos") or {}
    cell = cs.get("cell")
    if cell and cs.get("body") is not None and cs.get("sys") is not None:
        pid = W.body_pid(int(cs["sys"]), cs["body"])
        if parse_pid(pid) is not None:
            return pid, [int(cell[0]), int(cell[1])]
    return None


# ════════════════════════════════════════════════════════════════════════════════════════════
# PLANET P7 (12-19) · site places + what the Narrator / Auditor are told on a planet surface
# ════════════════════════════════════════════════════════════════════════════════════════════
#   planet.SITE_PLACE_TYPES                the site types that become places (settlements + mine/base types)
#   planet.site_names(db, pid)             {site id: place name} (the site's th; a twin gets " · <region>") - the same text the place card and the facts use
#   planet.site_cards(save, pid)           [place card] the VISIBLE, non-restricted, place-type sites as cards (<= 40, settlements first); materialize.site_places writes them once
#   planet.region_near(db, pid, rid, depth) {region id: hops} over the region adjacency (hexes that touch)
#   planet.region_of(db, pid, cell)        the region id of a hex cell [col, row]
#   planet.ground_facts(save, here, author)  one single-line text for facts.believed (author=False) / facts.truth (True), "" when `here` is not on an armband ground
SITE_PLACE_TYPES = ("capital", "city", "town", "outpost", "native", "village", "dome", "undercity", "iceCity", "floating", "seafloor", "spin", "spaceport", "dock",
                    "mine", "icemine", "milbase")
SITE_PLACE_CAP = 40
FACT_CAP_B, FACT_CAP_T = 270, 360               # chars added to the narrator / auditor view (~90 / ~120 tokens at chars/3)
_BR = re.compile(r"[\[\]]")


def _plain_txt(x) -> str:
    return _BR.sub("", str(x)).replace("\n", " ").strip()


def site_names(db, pid) -> dict:
    allv = sites(db, pid)
    if not allv:
        return {}
    regs = {g["id"]: g["name"] for g in summary(db, pid)["regions"]}
    cnt = {}
    for x in allv:
        cnt[x["th"]] = cnt.get(x["th"], 0) + 1
    return {x["id"]: (x["th"] if cnt[x["th"]] == 1 else f"{x['th']} · {regs.get(x['region'], x['region'])}") for x in allv}


def site_cards(save, pid) -> list:
    """the place cards of the sites a player may see on this body (restricted never): settlements first, then bases / mines; <= SITE_PLACE_CAP; deterministic"""
    c = W.ctx(save.db)
    if not enabled(c):
        return []
    ref = parse_pid(pid)
    if ref is None:
        return []
    vis = [x for x in visible_sites(save, pid, "player") if x["t"] in SITE_PLACE_TYPES and not x["restricted"]]
    rank = {t: k for k, t in enumerate(SITE_PLACE_TYPES)}
    vis.sort(key=lambda x: (rank[x["t"]], x["id"]))
    names = site_names(save.db, pid)
    out = []
    for x in vis[:SITE_PLACE_CAP]:
        st = _stype(x["t"])
        out.append({"id": site_place_id(pid, x["id"]), "name": names.get(x["id"]) or x["th"], "parent": pid, "layer_name": st["th"], "src": "cosmos",
                    "about": f"{st['th']} บนดาว", "can": ["walk", "talk", "eat", "sleep", "trade"] if x["t"] not in ("mine", "icemine", "milbase", "dock") else ["walk"],
                    "tags": ["site", x["t"]],
                    "cosmos": {"layer": "site", "sys": int(ref["sys"]), "body": ref["body"], "pid": pid, "cell": [int(x["cell"][0]), int(x["cell"][1])], "t": x["t"]}})
    return out


def _rgraph(db, pid):
    bu = _bundle(db, pid)
    if bu is None:
        return None
    key = (bu["s"].key, pid)
    if key not in _RGRAPH:
        s, c = bu["s"], bu["c"]
        reg = np.asarray(_members(s, bu["b"], c.seed, pid))
        nb = np.asarray(s.nb)                                           # (6, N) neighbour hexes
        adj = {}
        for k in range(nb.shape[0]):
            a, b = reg, reg[nb[k]]
            m = a != b
            for u, v in set(zip(a[m].tolist(), b[m].tolist())):
                adj.setdefault(int(u), set()).add(int(v))
        if len(_RGRAPH) > 8:
            _RGRAPH.clear()
        _RGRAPH[key] = (adj, reg, int(s.cols))
    return _RGRAPH[key]


def region_of(db, pid, cell):
    g = _rgraph(db, pid)
    if g is None:
        return None
    adj, reg, cols = g
    j = int(cell[1]) * cols + int(cell[0])
    return int(reg[j]) if 0 <= j < len(reg) else None


def region_near(db, pid, rid, depth=2) -> dict:
    g = _rgraph(db, pid)
    if g is None or rid is None:
        return {}
    adj = g[0]
    out, fr = {int(rid): 0}, [int(rid)]
    for d in range(1, depth + 1):
        nx = []
        for u in fr:
            for v in sorted(adj.get(u, ())):
                if v not in out:
                    out[v] = d
                    nx.append(v)
        fr = nx
    return out


def _ground_of(save, here):
    """(body pid, cell | None) of the place the PC is at, climbing the tree: a site place / a card with a cell / the body place itself. None = not on an armband ground"""
    from .. import atlas
    for q in atlas.chain(save, here):
        pc = place_cell(save, q)
        if pc is not None:
            return pc[0], pc[1]
        r = parse_pid(q)
        if r is not None and r["kind"] in ("planet", "moon", "asteroid") and q == W.body_pid(r["sys"], r["body"]):
            return q, None
        cs = (save.places.get(q) or {}).get("cosmos") or {}
        if cs.get("hand") and cs.get("layer") in ("body", "moon"):       # STARTPIN · a hand-made planet
            return W.body_pid(cs["sys"], cs["body"]), None
    return None


def _sit_known(sit, vis, regions_by_id) -> bool:
    """can the PC know of this situation? a situation bound to site types needs a visible site of those types in its region; hidden remote doings (pirates) never;
    everything else (resources, hazards, wildlife, a call for help) is public talk"""
    from_ = _SIT_BY().get(sit["id"], {})
    wh = from_.get("where")
    if isinstance(wh, list):
        return any(x["t"] in wh and x["region"] == sit["region"] for x in vis)
    return wh != "remote"


def _SIT_BY() -> dict:
    return {x["id"]: x for x in _SIT()["situations"]}


def _fit(head, items, left, sep=", "):
    out = []
    for it in items:
        if len(head + sep.join(out + [it])) + 3 > left:
            break
        out.append(it)
    return (head + sep.join(out)) if out else ""


def ground_facts(save, here, author=False) -> str:
    """P7 · ONE single-line text (no square brackets) about the ground the PC stands on, for facts.believed (author=False: only what the held maps / local talk give, no restricted
    site, no secret doing) or facts.truth (author=True: every site incl. restricted, every situation, every hazard of the region and the two rings around it).
    Deterministic and static per place: no clock, no news -> the cached prefix never churns. "" off an armband ground / on a gas giant."""
    c = W.ctx(save.db)
    if not enabled(c):
        return ""
    gr = _ground_of(save, here)
    if gr is None:
        return ""
    pid, cell = gr
    summ = summary(save.db, pid)
    if summ is None:
        return ""
    cap = FACT_CAP_T if author else FACT_CAP_B
    regs = {g["id"]: g for g in summ["regions"]}
    rid = region_of(save.db, pid, cell) if cell is not None else None
    ring = region_near(save.db, pid, rid, 2) if rid is not None else {}
    cl = {k: v for k, v in summ["climate"]}
    temp = (cl.get("อุณหภูมิ") or "").split(" · ")[0]
    cli = _plain_txt(" ".join(x for x in (temp, cl.get("สภาพอากาศ") or "") if x))
    parts = [f"{_plain_txt(summ['form_th'])}" + (f" · {cli}" if cli else "")]
    if rid is not None and rid in regs:
        g = regs[rid]
        parts.append(f"region {_plain_txt(g['name'])} ({_plain_txt(_T()['biome_th'].get(g['main'], g['main']))})")
    names = site_names(save.db, pid)
    here_sid = None
    if here.startswith("srf_"):
        here_sid = here[len(f"srf_{pid}_"):] if here.startswith(f"srf_{pid}_") else None
    allv = sites(save.db, pid)
    vis = allv if author else [x for x in visible_sites(save, pid, "player") if not x["restricted"]]
    if ring:
        pool = [x for x in vis if x["region"] in ring and x["id"] != here_sid]
    else:
        pool = [x for x in vis if x["t"] in ("capital", "city", "town", "native", "dome", "spaceport")]
    pool.sort(key=lambda x: (ring.get(x["region"], 9), SITE_PLACE_TYPES.index(x["t"]) if x["t"] in SITE_PLACE_TYPES else 99, x["id"]))
    if author:
        shown = {x["id"] for x in visible_sites(save, pid, "player") if not x["restricted"]}
        its = [_plain_txt(names[x["id"]]) + ("" if x["id"] in shown else "(hidden)") for x in pool]
    else:
        its = [_plain_txt(names[x["id"]]) for x in pool]
    sit_all = situations(save.db, pid)
    sits = [s_ for s_ in sit_all if (not ring or s_["region"] in ring)] if author else [s_ for s_ in sit_all if _sit_known(s_, vis, regs) and (not ring or s_["region"] in ring)]
    sits.sort(key=lambda s_: (ring.get(s_["region"], 9), s_["id"]))
    sit_its = []
    for s_ in sits:
        t = _plain_txt(s_["th"]) + "@" + _plain_txt(regs[s_["region"]]["name"] if s_["region"] in regs else s_["region"])
        if author and not _sit_known(s_, [x for x in visible_sites(save, pid, "player") if not x["restricted"]], regs):
            t += "(hidden)"
        sit_its.append(t)
    hz = [h for h in hazards(save.db, pid) if (not ring or h["region"] in ring)]
    hz.sort(key=lambda h: (ring.get(h["region"], 9), h["region"], h["kind"]))
    hz_its = [_plain_txt(h["th"]) + "@" + _plain_txt(regs[h["region"]]["name"] if h["region"] in regs else h["region"]) for h in hz]
    head = "planet: " + " · ".join(parts)
    out = head[:cap]
    rem = cap - len(out)                                   # what is left after the head is split 40 / 25 / 35 (a group that needs less hands its rest to the next)
    carry = 0
    for label, items, share in (("sites near: ", its, 0.40), ("danger: ", hz_its, 0.25), ("situations: ", sit_its, 0.35)):
        if not items:
            carry += int(rem * share)
            continue
        left = min(cap - len(out) - 3, int(rem * share) + carry)
        txt = _fit(label, items, left)
        carry = max(0, left - (len(txt) + 3)) if txt else left
        if txt:
            out += " · " + txt
    return out
