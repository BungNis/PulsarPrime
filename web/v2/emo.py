"""v2 phase 5 · 5C.3 — an NPC's emotion: a main and a secondary from the catalog (12 × 3 levels), fading by game time.

    data/npc/emotions.json      the catalog · aliases the Auditor tends to use · fade 1 level per 2 h × volatility
    Actors/<id>/emo.json        {"held": [{"id", "lvl", "t_min"}, …]}  — what was set, and when; never the faded value

What an NPC feels now is DERIVED at read time from what was set and the minutes since (the rule "a value that can be
derived is never stored": the faded level would be a second copy that a skipped write leaves stale). It is written only
when the Auditor's cast line gives this person a different feeling than the one they hold now — "a label when it
changes" (5C.3). The PC has none (10.3: the player owns the PC's feelings).
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "emotions.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def ids() -> list:
    return [e["id"] for e in table()["emotions"]]


def word(eid: str, lvl: int) -> str:
    e = next((x for x in table()["emotions"] if x["id"] == eid), None)
    return e["words"][max(1, min(3, int(lvl))) - 1] if e else ""


def parse(emo) -> tuple:
    """The cast's emo list → ([(id, lvl)] at most max_held, in order · [unknown words]). 'worry:2' → ('fear', 2) via the
    alias table; 'calm' clears; a word the catalog does not know is dropped and returned — never guessed."""
    out, unknown = [], []
    for e in (emo or []) if isinstance(emo, list) else [emo] if emo else []:
        name, _, lv = str(e).partition(":")
        key = name.strip().lower()
        key = key if key in ids() else table()["alias"].get(key, key)
        if key == "calm":
            continue
        if key not in ids():
            unknown.append(name.strip())
            continue
        try:
            lvl = max(1, min(3, int(lv.strip() or 1)))
        except ValueError:
            lvl = 1
        if key not in [k for k, _l in out]:
            out.append((key, lvl))
    return out[:table()["max_held"]], unknown


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "emo.json"


def volatility(card: dict) -> Fraction:
    lo, hi = table()["volatility_range"]
    try:
        v = Fraction(str((card or {}).get("volatility", 1)))
    except (ValueError, ZeroDivisionError):
        v = Fraction(1)
    return max(Fraction(str(lo)), min(Fraction(str(hi)), v))


def _vol(db, aid, card) -> Fraction:
    """5D · a person with a persona file: their neuroticism + trait words (clamped to the catalog range) — the card's
    own `volatility` number only for someone not described."""
    from . import persona as P
    if not P.has(db, aid):
        return volatility(card)
    lo, hi = table()["volatility_range"]
    return max(Fraction(str(lo)), min(Fraction(str(hi)), P.volatility(P.load(db, aid))))


def now(db, aid: str, t_min: int, card: dict = None) -> list:
    """[(id, level now)] — each held feeling minus one level per fade period since it was set; gone at 0.
    A volatile person's feelings pass faster (period / volatility)."""
    held = (read(_fp(db, aid), {}) or {}).get("held") or []
    period = Fraction(table()["fade_min"]) / _vol(db, aid, card)
    um = _umods(db, aid)                                 # UNLK3 · an unlock: fades faster/slower (speed down) · floor/cap
    out = []
    for h in held:
        m = um.get(h["id"])
        per = period / m["down"] if m else period
        lvl = int(h["lvl"]) - int(Fraction(max(0, int(t_min) - int(h["t_min"]))) / per)
        if m:
            from . import unlock as UL
            lvl = int(UL.held(m, max(0, lvl)))
        if lvl > 0:
            out.append((h["id"], lvl))
    have = {k for k, _l in out}
    for eid, m in um.items():                            # a floor holds a feeling they do not hold right now
        if eid not in have and m["floor"] is not None and int(m["floor"]) > 0 and eid in ids():
            out.append((eid, min(3, int(m["floor"]))))
    return out


def _umods(db, aid) -> dict:
    if aid == PC:
        return {}
    from . import unlock as UL
    return UL.mods_all(db, aid, "emo.")


def set_from_cast(db, aid: str, parsed: list, t_min: int, card: dict = None) -> bool:
    """The cast line says how they feel this turn. Written only when it differs from what they hold now."""
    if aid == PC or not parsed:
        return False
    um = _umods(db, aid)
    if um:                                               # UNLK3 · a feeling that rises: the rise × the unlock's speed up
        cur = dict(now(db, aid, t_min, card))
        parsed = [(k, l if not um.get(k) or l <= cur.get(k, 0) else
                   max(1, min(3, cur.get(k, 0) + int(round((l - cur.get(k, 0)) * um[k]["up"]))))) for k, l in parsed]
    if [tuple(x) for x in parsed] == now(db, aid, t_min, card):
        return False
    write(_fp(db, aid), {"held": [{"id": k, "lvl": l, "t_min": int(t_min)} for k, l in parsed]})
    return True


def words_now(db, aid: str, t_min: int, card: dict = None) -> str:
    return "·".join(word(k, l) for k, l in now(db, aid, t_min, card))
