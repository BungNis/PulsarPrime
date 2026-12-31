import re
import sys

_told = set()
_seal = None


def _gate():
    global _seal
    from . import agegate
    if _seal is None:
        from pathlib import Path
        from .agegate import lock
        _seal = lock.problems(Path(__file__).resolve().parents[2])
    if _seal:
        raise RuntimeError("seal: " + "; ".join(_seal[:5]))
    return agegate


def _down(e):
    if repr(e) not in _told:
        _told.add(repr(e))
        print(f"[agegate] DOWN, adult content closed: {e!r}", file=sys.stderr, flush=True)


def number(v):
    try:
        return _gate().number(v)
    except Exception as e:
        _down(e)
        return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e12 else None


def allowed(card, now_min=None, db=None, height_cm=None) -> bool:
    try:
        return _gate().allowed(card, now_min, db, height_cm) is True
    except Exception as e:
        _down(e)
        return False


def known_minor(card, now_min=None, db=None, height_cm=None) -> bool:
    try:
        return bool(_gate().known_minor(card, now_min, db, height_cm))
    except Exception as e:
        _down(e)
        a = number((card or {}).get("age"))
        return bool((card or {}).get("canon_minor")) or (a is not None and a < 18)


def source_mark(is_adult, age) -> dict:
    try:
        return _gate().source_mark(is_adult, age)
    except Exception as e:
        _down(e)
        return {"canon_minor": True}


def carry_mark(*cards) -> dict:
    try:
        return _gate().carry_mark(*cards)
    except Exception as e:
        _down(e)
        return {"canon_minor": True}


def mark_errors(db, file, key, value) -> list:
    try:
        return _gate().mark_errors(db, file, key, value)
    except Exception as e:
        _down(e)
        whole = not key and re.fullmatch(r"Actors/[^/]+/identity\.json", str(file or ""))
        return ["age gate down: this card cannot be written until it is back"] if key == "canon_minor" or whole else []
