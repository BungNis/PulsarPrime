"""DEPTHFIX 11-12 · does an NPC push on through a gate by themselves?

The old engine only let a gate open on the player's own words, a rough/fast mod or a deep pose — an NPC whose tip met
the cervix stopped there and waited for the player to narrate the next step. This module reads the person's own card:
personality permits the attempt, desire decides when, the relationship decides whether they stop for the other's pain.
Deterministic — a score read off the card, never a roll. The player's line always wins: a stop/gentle line means no push;
a push line already arrives as `force` from depth.force_given and never reaches here for a decision.
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "npc" / "push.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _read(p, d=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return {} if d is None else d


def _card(save, who, name):
    return _read(Path(save.db) / "Actors" / who / name, {}) or {}


def _rel(save, who, other):
    return _read(Path(save.db) / "Actors" / who / "rel" / f"{other}.json", {}) or {}


def _likes(b: dict) -> dict:
    """The card's likes as {cause: word} — v2 keeps them as a dict, an older card as a list of causes."""
    x = b.get("likes") or {}
    if isinstance(x, dict):
        return {str(k): str(v) for k, v in x.items()}
    return {str(k): "ชอบ" for k in x}


def _on(word) -> bool:
    w = str(word or "").lower()
    return w in ("ชอบ", "มาก", "like", "likes", "yes", "true") or "ชอบ" in w


def score(save, who, other, ar=None, cl=None) -> tuple:
    """(score, parts) — the person's own push score, read off persona/intim/rel. No turn state, no clock."""
    t = table()
    persona = _card(save, who, "persona.json")
    intim = _card(save, who, "intim.json")
    rel = _rel(save, who, other)
    s, parts = 0.0, {}
    for tr in persona.get("traits") or []:
        v = float(t["traits"].get(str(tr), 0))
        if v:
            s += v
            parts["trait:" + str(tr)] = v
    ax = persona.get("axes") or {}
    for k, x in (t.get("axes") or {}).items():
        if ax.get(k) is not None:
            v = float(ax.get(k)) * float(x)
            s += v
            parts["axis:" + k] = round(v, 2)
    v = float((t.get("restraint") or {}).get(str(intim.get("restraint") or ""), 0))
    if v:
        s += v
        parts["restraint"] = v
    sh = t.get("shame") or {}
    if persona and intim.get("shame") is not None:   # no card, no read of shame
        n = int(intim.get("shame") or 0)
        if n <= int(sh.get("low_from", 40)):
            s += float(sh.get("low", 0))
            parts["shame"] = float(sh.get("low", 0))
        elif n >= int(sh.get("high_from", 70)):
            s += float(sh.get("high", 0))
            parts["shame"] = float(sh.get("high", 0))
    co = t.get("corrupt") or {}
    if int(intim.get("corrupt") or 0) >= int(co.get("high_from", 60)):
        s += float(co.get("high", 0))
        parts["corrupt"] = float(co.get("high", 0))
    for k, w in _likes(intim).items():
        if _on(w) and k in (t.get("likes") or {}):
            s += float(t["likes"][k])
            parts["like:" + k] = float(t["likes"][k])
    de = t.get("desire") or {}
    if ar is not None and int(ar) >= int(de.get("ar_from", 70)):
        s += float(de.get("ar", 0))
        parts["desire:ar"] = float(de.get("ar", 0))
    if cl is not None and int(cl) >= int(de.get("cl_from", 50)):
        s += float(de.get("cl", 0))
        parts["desire:cl"] = float(de.get("cl", 0))
    return s, parts


def care(save, who, other, pain) -> bool:
    """A high-trust partner stops when the other is hurting — the relationship's own brake."""
    t = table().get("trust") or {}
    if pain is None or int(pain) < int(t.get("pain_stop", 70)):
        return False
    ax = _rel(save, who, other).get("axes") or {}
    return int(ax.get("trust") or 0) >= int(t.get("high_from", 60)) or int(ax.get("bond") or 0) >= int(t.get("high_from", 60))


def stop_words(text) -> bool:
    low = str(text or "").lower()
    if any(n in low for n in table().get("stop_neg") or ()):
        return False
    return any(w in low for w in table().get("stop_words") or ())


def gentle_words(text) -> bool:
    low = str(text or "").lower()
    return any(w in low for w in table().get("gentle_words") or ())


def decide(save, who, other, gate, ar=None, cl=None, pain=None, text="", turn=None, last_try=None) -> tuple:
    """(push, why) — should this giver try to open this gate this turn by himself? The caller recomputes depth with the
    force this answer supplies. gate='force' needs `min`; gate='brutal' needs `hard_min`."""
    t = table()
    if stop_words(text) or gentle_words(text):
        return False, "player_stop"
    if pain is not None and int(pain) >= int((t.get("pain") or {}).get("stop", 80)):
        return False, "pain"
    if care(save, who, other, pain):
        return False, "care"
    if last_try is not None and turn is not None and int(turn) - int(last_try) <= int(t.get("cooldown_turns", 0)):
        return False, "cooldown"
    s, _ = score(save, who, other, ar=ar, cl=cl)
    need = float(t.get("min", 2) if gate == "force" else t.get("hard_min", 6))
    return (s >= need), ("push" if s >= need else "holds")
