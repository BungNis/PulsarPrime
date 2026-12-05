"""10-13 HEFT (เจ้านาย: 'รูปร่าง อ้วนผอม สมส่วนแข็งแรง รวมถึงน้ำหนักของอวัยวะชาย หน้าอกหญิง และอื่นๆ — บรรยายน้ำหนักเล็กน้อย
จะเพิ่มอรรถรส'). Live ไซไฟแฟนตาซี 3: every body sat at life.fat 50 / life.muscle 50 (no skill ever wrote them — the meters' blank
band), so a card saying "ตัวใหญ่ อ้วนพุ่งยื่น" reached the prose as nothing; no body had a weight; a D cup and a 9-inch were
shapes without heft.
ก the author's build words (looks.build · looks.muscle) are the meters' starting point: value = the word's + what the game
  moved (meter − init) — nothing written over the play layer
ข a body's weight from height · fat · muscle (words to the prose, never a number) · who can lift whom (str + muscle)
ค the weight of parts, read from what the author already wrote (a cup · words) and the size word."""
import json
import re
from pathlib import Path

from .scene import PC

DATA = Path(__file__).resolve().parent / "data" / "core" / "heft.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _looks(save, aid) -> dict:
    from . import looks as LK
    try:
        return LK.load(save.db, aid) or {}
    except Exception:
        return {}


def _meter(save, aid, vid):
    from . import store
    st = store.load(save.db, "actor", aid)
    v = ((st or {}).get("values") or {}).get(vid)
    return float(v) if v is not None else None


def level(save, aid, which: str) -> int:
    """ก · the effective fat ('build') or muscle ('muscle'): the author's word + the game's drift since the start."""
    t = table()
    vid = "life.fat" if which == "build" else "life.muscle"
    words = t["build_words"] if which == "build" else t["muscle_words"]
    m = _meter(save, aid, vid)
    seed = words.get(str(_looks(save, aid).get(which) or ""))
    drift = (m - t["init"]) if m is not None else 0
    base = seed if seed is not None else (m if m is not None else t["init"])
    return int(max(0, min(100, round(base + (drift if seed is not None else 0)))))


def weight_kg(save, aid):
    """ข · an estimate from height, fat and muscle — None without a height."""
    t = table()
    h = _looks(save, aid).get("height_cm")
    if not isinstance(h, (int, float)) or isinstance(h, bool) or h <= 0:
        return None
    f, m = level(save, aid, "build"), level(save, aid, "muscle")
    k = t["base_bmi"] * (h / 100) ** 2 * (1 + (f - 50) / 10 * t["fat_per_10"]) * (1 + (m - 50) / 10 * t["muscle_per_10"])
    return round(k)


def weight_word(save, aid) -> str:
    kg, h = weight_kg(save, aid), _looks(save, aid).get("height_cm")
    if not kg:
        return ""
    bmi = kg / (h / 100) ** 2
    return next(w for lo, w in reversed(table()["weight_words"]) if bmi >= lo)


def strength(save, aid) -> int:
    from . import skills as SK
    try:
        s = int((SK.base_stats(save.db, aid) or {}).get("str") or 0)
    except Exception:
        s = 0
    return s or int(table()["str_unknown"])


def lift_word(save, lifter, lifted) -> str:
    """ข · can `lifter` carry `lifted`: the weight against their strength (their own size · str · muscle)."""
    t = table()
    kg = weight_kg(save, lifted)
    if not kg:
        return ""
    cap = (t["lift_base"] + (weight_kg(save, lifter) or 60) * t.get("lift_per_own_kg", 0)
           + strength(save, lifter) * t["lift_per_str"] + (level(save, lifter, "muscle") - 50) * t["lift_per_muscle"])
    r = kg / max(1.0, cap)
    return next(w for top, w in t["lift_words"] if r <= top)


def press_word(save, a, b) -> str:
    """ข · lying together: the heavier body's weight on the other (only when it is a real difference)."""
    ka, kb = weight_kg(save, a), weight_kg(save, b)
    if not ka or not kb or abs(ka - kb) < table()["press_gap_kg"]:
        return ""
    heavy, light = (a, b) if ka > kb else (b, a)
    return f"ถ้า{save.name(heavy)}อยู่ด้านบน น้ำหนักตัวกดทับ{save.name(light)}จนหายใจหนัก ขยับตัวได้น้อย"


def parts(save, aid, b: dict = None) -> list:
    """ค · the weight of the parts, from the author's own words: breasts (a cup · words) · the male sex (its size word) ·
    hips/buttocks (words). → ["อก: …", "…"]"""
    from . import intim as IN
    t = table()
    b = b if b is not None else IN.body(save.db, aid)
    form = str((b or {}).get("form") or "")
    sex = (save.actors.get(aid) or {}).get("sex")
    out = []
    if sex == "female":
        m = re.search(r"(?:คัพ|cup)\s*([A-Ka-k]{1,2})\b", form)
        lvl = t["breast_cups"].get(m.group(1).upper()) if m else None
        if lvl is None:
            lvl = next((v for w, v in t["breast_words_in_form"] if w in form), None)
        if lvl is not None:
            out.append("อก: " + t["breast_heft"][int(lvl)])
    if sex == "male":
        w = t["male_heft"].get(IN.size_of(b, sex) or "")
        if w:
            out.append("อวัยวะ: " + w)
    if any(w in form for w in t["hip_words_in_form"]):
        out.append(t["hip_heft"])
    return out
