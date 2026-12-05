"""② danger — class 1: someone here hurt them today, or the player's line is a fight aimed at them. Flee (urgency =
fear) or stand and defend (urgency = 1 − fear); personality decides between them."""
from fractions import Fraction

from .. import option, table
from ...scene import PC

SRC = "danger"


def _aimed(m) -> bool:
    from ...turn import FIGHT_WORDS
    low = m.player_input.lower()
    if not any(w in low for w in FIGHT_WORDS):
        return False
    c = m.card
    names = [x for x in (c.get("name"), c.get("alias"), c.get("role")) if x]
    others = [a for a in m.present if a != PC]
    return any(n in m.player_input for n in names) or not others


def threats(m) -> list:
    out = []
    for who in m.present:
        rec = m.rel_raw(who)
        last = (rec or {}).get("last") or {}
        if last.get("ev") == "harm" and not last.get("seen") and (rec["day"].get("n") == m.day):
            out.append(who)
    if PC in m.present and PC not in out and _aimed(m):
        out.append(PC)
    return out


def options(m) -> list:
    out = []
    for who in threats(m):
        rec = m.rel_now(who)
        fear = (rec["axes"]["fear"] if rec else Fraction(0)) / 100
        if fear * 100 >= table()["danger"]["min_fear_flee"]:
            out.append(option("flee", urg=max(Fraction(1, 10), fear), target=who, why="ถูกคุกคาม"))
        out.append(option("defend", urg=max(Fraction(1, 10), 1 - fear), target=who, why="ถูกคุกคาม"))
    return out
