"""Thai names from syllables per culture (data/cosmos/names/<set>.json), never containing a banned word
(names/banned.json: substring match, spaces ignored). Deterministic: same seed + id + set -> same name."""
import json
from functools import lru_cache
from pathlib import Path

from .seedrng import rng

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos" / "names"


@lru_cache(maxsize=1)
def banned_words() -> tuple:
    b = json.loads((DATA / "banned.json").read_text(encoding="utf-8"))
    mn = b.get("min_len", 2)
    ws = {w.replace(" ", "") for g in b["groups"].values() for w in g["words"]}
    return tuple(sorted(w for w in ws if len(w) >= mn))


def is_clean(name: str) -> bool:
    s = name.replace(" ", "")
    return not any(w in s for w in banned_words())


def banned_hit(name: str):
    s = name.replace(" ", "")
    return next((w for w in banned_words() if w in s), None)


@lru_cache(maxsize=None)
def _set(set_id: str) -> dict:
    return json.loads((DATA / f"{set_id}.json").read_text(encoding="utf-8"))


def name_sets() -> list:
    return sorted(p.stem for p in DATA.glob("*.json") if p.stem != "banned")


def _once(r, ns) -> str:
    pats = ns["pattern_weights"]
    names = list(pats)
    pat = r.choices(names, weights=[pats[k] for k in names])[0]
    parts = []
    last_root = None
    for tok in pat.split("_"):
        if tok == "prefix":
            parts.append(r.choice(ns["prefixes"]))
        elif tok == "suffix":
            parts.append(r.choice(ns["suffixes"]))
        else:
            for _ in range(8):
                root = r.choice(ns["roots"])
                if root != last_root or not ns["rules"].get("no_repeat_root", True):
                    break
            last_root = root
            parts.append(root)
    return "".join(parts)


def make(seed, ident, set_id="frontier_colony") -> str:
    """deterministic name for (seed, ident); regenerates (next slot) until it passes the banned list"""
    ns = _set(set_id)
    for slot in range(60):
        n = _once(rng(seed, "name", set_id, ident, slot=slot), ns)
        if is_clean(n):
            return n
    for root in ns["roots"]:                      # extremely unlikely: fall back to the first clean root
        if is_clean(root):
            return root
    return ns["roots"][0]
