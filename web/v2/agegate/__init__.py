import json
import re
from pathlib import Path

MIN_AGE = 18
MIN_HEIGHT_CM = 100
MARK = "canon_minor"
_NUM = re.compile(r"\s*(\d+)\s*(?:ปี|ขวบ|years?(?:\s+old)?|y\.?o\.?)?\s*", re.I)


def number(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        try:
            return int(v)
        except (ValueError, OverflowError):
            return None
    m = _NUM.fullmatch(str(v))
    return int(m.group(1)) if m else None


def years(card, now_min=None):
    from ..lifecycle import age_of
    return age_of(card, now_min)


def min_age(race, db=None) -> int:
    return MIN_AGE


def min_height(card, db=None) -> int:
    from ..races import table
    if db is None:
        return MIN_HEIGHT_CM
    h = ((table(db).get(str((card or {}).get("race") or "").strip()) or {}).get("gen") or {}).get("height")
    h = h if isinstance(h, dict) else {}
    sex = {"male": "m", "female": "f"}.get((card or {}).get("sex"))
    lows = []
    for r in ([h.get(sex)] if h.get(sex) else [h.get("m"), h.get("f")]):
        if isinstance(r, (list, tuple)) and r and number(r[0]):
            lows.append(number(r[0]))
    return min([MIN_HEIGHT_CM] + ([max(lows)] if lows else []))


_kept = None


def kept_mark(card, db) -> bool:
    global _kept
    if db is None or not (card or {}).get("id"):
        return False
    from . import lock
    if _kept is None:
        try:
            _kept = frozenset(json.loads((lock.STATE / "marks.json").read_text(encoding="utf-8")))
        except (OSError, ValueError):
            _kept = frozenset()
    return bool(_kept) and lock.mark_key(db, card["id"]) in _kept


def _height(card, db=None, height_cm=None):
    h = height_cm if height_cm is not None else card.get("height_cm")
    if h is None and db is not None and card.get("id"):
        from .. import looks as LK
        h = (LK.load(db, str(card["id"])) or {}).get("height_cm")
    return number(h)


def known_minor(card, now_min=None, db=None, height_cm=None) -> bool:
    card = card or {}
    if card.get(MARK) or kept_mark(card, db):
        return True
    age = years(card, now_min)
    if age is not None:
        return age < MIN_AGE
    h = _height(card, db, height_cm)
    return h is not None and h < min_height(card, db)


def allowed(card, now_min=None, db=None, height_cm=None) -> bool:
    card = card or {}
    if card.get(MARK) or kept_mark(card, db):
        return False
    age = years(card, now_min)
    if age is not None:
        return age >= MIN_AGE
    h = _height(card, db, height_cm)
    return h is not None and h >= min_height(card, db)


def source_mark(adult, age) -> dict:
    said_minor = adult is False or (isinstance(adult, str) and adult.strip().lower() in ("no", "false"))
    return {MARK: True} if said_minor or (age is not None and age < MIN_AGE) else {}


def carry_mark(*cards) -> dict:
    return {MARK: True} if any((c or {}).get(MARK) for c in cards) else {}


def mark_errors(db, file, key, value) -> list:
    said = [f"{MARK}: set from the original, not removable"]
    if key == MARK:
        return [] if value is True else said
    if key or value is None or db is None or not re.fullmatch(r"Actors/[^/]+/identity\.json", str(file or "")):
        return []
    try:
        old = json.loads((Path(db) / file).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return said if isinstance(old, dict) and old.get(MARK) and not (isinstance(value, dict) and value.get(MARK) is True) else []
