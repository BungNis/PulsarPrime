"""② idle — always on the menu: stay and do their own thing · now and then wander somewhere near."""
from fractions import Fraction

from .. import actions, option

SRC = "idle"


def options(m) -> list:
    return [option(a["id"], urg=Fraction(str(a["urg"]))) for a in actions().values() if a["src"] == SRC
            and (a["id"] != "wander" or m.place("near"))]
