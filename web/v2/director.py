"""LIVINGWORLD W4 (12-12) — the light director: how eventful a day may be, never what happens.

    data/world/director.json     rest_days · rest_mult · max_mult · quiet_full per pace · which fact kinds count as "big"
    World/rules/director.json    a world's own numbers over those (same keys)

`mult(save, day)` scales every life-event chance of that day (lifeevents.day_pass). It reads only facts that already
happened BEFORE the day (World/facts.jsonl, weight big, kind life:* / gate:*), so it is computed, never stored: a skip of
30 days and 30 one-day turns see the same numbers (plan ข้อตกลง 1-2). A big event in the last rest_days → rest (×rest_mult);
otherwise the quiet days since the last one raise it linearly from 1 to max_mult over quiet_full[pace] days. It never adds a
type, never passes a condition that failed, never touches the PC (L5: "ไม่เสกเรื่องไร้เหตุ").
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read

DATA = Path(__file__).resolve().parent / "data" / "world" / "director.json"


def table(db=None) -> dict:
    t = json.loads(DATA.read_text(encoding="utf-8"))
    if db is not None:
        over = read(Path(db) / "World" / "rules" / "director.json", {}) or {}
        t.update({k: v for k, v in over.items() if k not in ("schema", "about")})
    return t


def last_big_day(db, day: int, t=None):
    """The latest game day (< day) with a big life/gate fact, within lookback_days — or None."""
    from . import knows as KN
    t = t or table(db)
    lo = int(day) - int(t["lookback_days"])
    best = None
    for f in KN.facts(db).values():
        d = int(f.get("t_min") or 0) // 1440
        if f.get("weight") == "big" and lo <= d < int(day) and any(str(f.get("kind", "")).startswith(k) for k in t["kinds"]):
            best = d if best is None or d > best else best
    return best


def mult(save, day: int) -> Fraction:
    from . import gate as GT
    t = table(save.db)
    last = last_big_day(save.db, day, t)
    if last is not None and int(day) - last <= int(t["rest_days"]):
        return Fraction(str(t["rest_mult"]))
    full = int((t["quiet_full"] or {}).get(GT.pace(save.db), 10))
    quiet = int(t["lookback_days"]) if last is None else int(day) - last
    mx = Fraction(str(t["max_mult"]))
    return min(mx, 1 + (mx - 1) * Fraction(quiet, max(1, full)))
