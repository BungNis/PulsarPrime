"""② need — the body pushes: hungry → eat · thirsty → drink · sleepy → sleep · full bladder → relieve · in pain → tend.
Urgency grows from `start` to the worst end; past `crit` the matter is class 2 (ร่างกายวิกฤต) and breaks a hold."""
from fractions import Fraction

from .. import actions, option

SRC = "need"


def urgency(a: dict, v) -> Fraction:
    start, worst = Fraction(a["start"]), (Fraction(0) if a["worse"] == "low" else Fraction(100))
    if a["worse"] == "low":
        return max(Fraction(0), min(Fraction(1), (start - v) / (start - worst))) if v < start else Fraction(0)
    return max(Fraction(0), min(Fraction(1), (v - start) / (worst - start))) if v > start else Fraction(0)


def options(m) -> list:
    out = []
    for a in actions().values():
        if a["src"] != SRC or a.get("internal"):
            continue
        v = m.v(a["meter"])
        if v is None:
            continue
        u = urgency(a, v)
        if u <= 0:
            continue
        crit = (v <= a["crit"]) if a["worse"] == "low" else (v >= a["crit"])
        # past crit it is a crisis at full urgency: a starving guard at 2/3 urgency lost to his duty (first test, B3)
        out.append(option(a["id"], urg=Fraction(1) if crit else u, cls=a["crit_cls"] if crit else a["cls"], why=f"{a['meter']}={int(v)}"))
    return out
