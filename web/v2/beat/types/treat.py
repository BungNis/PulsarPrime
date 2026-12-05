"""`treat` — a wound is tended this turn (phase 3 · 3.6). Phase 4 (4-f) plugs in the supplies: what the method
needs (treatments.json `needs`) must be on the healer, the patient or the place — checked on the plan's ledger,
used up in ④. How WELL it is done is a rolled act (act.skill) when the Auditor makes it uncertain."""
from ... import body as B

T = "treat"
# 3-h 2026-09-30: this line pointed at a [WOUNDS] block that never existed (the ids are in [BODY]), and quick
# first aid was not named — pressing a stab wound got no label (probe: docs/reports/v2p3h_treat_*.json).
PROMPT_LINE = ("a listed wound (use its id from [BODY]) is treated this turn by someone in the scene — quick first aid "
               "counts (pressing on it to stop the bleeding = pressure · washing · wrapping); "
               "method must fit the wound (a bandage for an open cut, a splint for a fracture…)")
EXAMPLE = {"t": "treat", "who": "pc", "by": "pc", "wound": "w3_0", "method": "pressure"}


def schema():
    return {"who": ("actor",), "by": ("actor",), "wound": ("text", 40),
            "method": ("enum", [t["id"] for t in B.treatment_table()["treatments"]])}


def fits(method: str, w: dict) -> bool:
    t = next(x for x in B.treatment_table()["treatments"] if x["id"] == method)
    inf = int(w.get("infect") or 0)
    for f in t["fits"]:
        if f == w["type"]:
            return True
        if f == "*severable" and B.parts().get(w.get("stump_of") or w["part"], {}).get("severable"):
            return True
        if f.startswith("*infect"):
            op, n = f[len("*infect"):len("*infect") + 2], int(f[-1])
            if {"<=": inf <= n and inf > 0, ">=": inf >= n, "==": inf == n}.get(op):
                return True
    return False


def validate(ev, bc):
    if not bc.in_scene(ev["who"]) or not bc.in_scene(ev["by"]):
        return "patient or healer not in the scene"
    w = next((x for x in B.load(bc.save.db, ev["who"])["wounds"] if x["id"] == ev["wound"]), None)
    if w is None:
        return f"no wound {ev['wound']!r} on {ev['who']}"
    if not fits(ev["method"], w):
        return f"{ev['method']} does not fit a {w['type']}" + (f" (infection {w.get('infect')})" if w.get("infect") else "")
    from ... import goods as G
    from ...items import Refuse
    try:
        G.run_supplies(ev["method"], ev["who"], ev["by"], bc.ledger(), bc)
    except Refuse as r:
        bc.refusals.append((bc.path, r.code, r.info))
        return f"refused:{r.code}"
    return None


def apply(ev, bc):
    return [("treat", ev["who"], ev["wound"], ev["method"], ev["by"])]


def narr(ev, bc):
    t = next(x for x in B.treatment_table()["treatments"] if x["id"] == ev["method"])
    return f"{bc.save.name(ev['by'])} รักษาแผล {ev['wound']} ของ{bc.save.name(ev['who'])}: {t['th']}"
