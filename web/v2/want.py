"""v2 · 10-25 WANT (docs/plans/แผนความสนใจและเป้าหมายทางเพศ (WANT).md) — who wants whom: ONE place every system that picks a
target asks (restraint · sneak · lewd · the hand's daydream · peeping · off the page), so a new case fits without a new
formula. data/npc/want.json.

    attract(save, a)              the sexes they are drawn to (card word intim.attract) · None = not set (the table guesses)
    attracted(save, a, x)         True/False · guessed when not set (opposite sex 1 · same sex guess_same_x as a weight)
    score(save, a, x, now)        0 = no · else base + desire + the author's own `to` (lewd.json) — adults only
    wanted(save, a, pool, now)    [(x, score)] best first, score > 0
    top(save, a, pool, now, min)  the most wanted (≥ min) or None
    reach_pool(save, a, now)      who they can get to: the same home · the same building · a short walk
The PC is a person like any other here: wanting the PC is a score like wanting anyone (no fallback to the PC).
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, PC

_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads((Path(__file__).resolve().parent / "data" / "npc" / "want.json").read_text(encoding="utf-8"))
    return _T


def sex_of(save, x):
    if x == PC:
        return (read(Path(save.db) / "Actors" / PC / "identity.json", {}) or {}).get("sex")
    return (save.actors.get(x) or {}).get("sex")


def attract(save, a):
    """The sexes `a` is drawn to from the card word (intim.json attract) — None = the author never said."""
    from . import intim as IN
    w = IN.body(save.db, a).get("attract")
    ws = table()["attract"]["words"]
    return list(ws[w]) if w in ws else None


def attract_x(save, a, x) -> Fraction:
    """1 = drawn to x's sex · 0 = not (the card says so) · guess_same_x = not said, same sex (the table's guess)."""
    want = attract(save, a)
    sx = sex_of(save, x)
    if want is not None:
        return Fraction(1) if (sx in want or (sx is None and want)) else Fraction(0)
    sa = sex_of(save, a)
    if sa and sx and sa == sx:
        return Fraction(str(table()["attract"]["guess_same_x"]))
    return Fraction(1)


def attracted(save, a, x) -> bool:
    return attract_x(save, a, x) > 0


def score(save, a, x, now_min: int) -> int:
    """How much `a` wants `x` now (0 = not at all). Adults both, mature mode."""
    from . import intim as IN, lewd as LW
    if not x or x == a or not IN.mature(save) or not IN.adult(save, a, now_min) or not IN.adult(save, x, now_min):
        return 0
    own = (LW.cfg(save.db, a).get("to") or {})
    if x in own and Fraction(str(own[x])) <= 0:
        return 0                                          # the author: never them
    ax = attract_x(save, a, x)
    if ax <= 0:
        return 0
    t = table()["score"]
    v = Fraction(int(t["base"])) + Fraction(int(IN.pair(save.db, a, x).get("desire") or 0)) * Fraction(str(t["desire_w"]))
    if x in own:
        v += Fraction(str(own[x])) * int(t["author_to_w"])
    return int(round(v * ax))


def wanted(save, a, pool, now_min: int) -> list:
    out = [(x, score(save, a, x, now_min)) for x in dict.fromkeys(pool or []) if x != a]
    return sorted([(x, s) for x, s in out if s > 0], key=lambda p: (-p[1], p[0] != PC, p[0]))


def top(save, a, pool, now_min: int, at_least: int = None):
    """The most wanted in the pool, at least `at_least` (default min_want) — None = nobody they want."""
    m = int(table()["score"]["min_want"]) if at_least is None else int(at_least)
    w = wanted(save, a, pool, now_min)
    return w[0][0] if w and w[0][1] >= m else None


def reach_pool(save, a, now_min: int) -> list:
    """Who `a` can get to: their household (lewd.household) · anyone whose home is in the same building · anyone a short
    walk away (want.json reach.step_min · atlas)."""
    from . import lewd as LW, intim as IN, lifecycle as LC, atlas as AT
    t = table()["reach"]
    out = list(LW.household(save, a, now_min))
    here = save.where(a)
    mine = LW.home_of(save, a)
    for x in [PC] + list(save.npcs()):
        if x == a or x in out or (x != PC and LC.is_dead(save.db, x)) or not IN.adult(save, x, now_min):
            continue
        hx = LW.home_of(save, x)
        if t.get("building") and same_building(save, mine, hx):
            out.append(x)
            continue
        at = save.here() if x == PC else save.where(x)
        if here and at:
            m = AT.reach(save, here, who=a, t_min=now_min, gates=False).get(at) if at != here else 0
            if m is not None and m <= int(t["step_min"]):
                out.append(x)
    return out


def same_building(save, h: str, hx: str) -> bool:
    """Two homes under one roof: the same parent, a place one can sleep in (the landlord's floor and the tenants' room in
    the same row of rooms) — never the town above it."""
    from . import atlas, lewd as LW
    if not h or not hx:
        return False
    if LW.same_home(save, h, hx):
        return True
    up = lambda q: [p for p in atlas.chain(save, q)[1:2] if "sleep" in LW._can(save, p)]   # the parent only (want_test A5:
                                                                                               # two steps up was the town)
    return bool(set(up(h)) & set(up(hx)))
