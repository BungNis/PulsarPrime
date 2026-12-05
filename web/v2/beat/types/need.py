"""`need` — a body act that moves a need: eat · drink · go to the toilet · bathe · fall asleep · wake.
The acts are the event rows in the rule data marked "beat": "need" (phase 1 needs_vitals.json)."""
from ...bodies import event_links

T = "need"
PROMPT_LINE = ("someone in the scene does a body act this turn (eats a meal, drinks, relieves, bathes, "
               "goes to sleep, wakes) — only when the act really happens in this turn's beats · the ONLY way "
               "the engine moves that body's meters: prose without it changes nothing")
EXAMPLE = {"t": "need", "who": "pc", "act": "ate.meal"}


def schema():
    return {"who": ("actor",), "act": ("enum", [L["id"] for L in event_links("need")])}


def validate(ev, bc):
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    return None


def apply(ev, bc):
    return [("event", ev["who"], ev["act"])]


def narr(ev, bc):
    L = next(x for x in event_links("need") if x["id"] == ev["act"])
    return f"{bc.save.name(ev['who'])}: {L.get('label') or ev['act']}"
