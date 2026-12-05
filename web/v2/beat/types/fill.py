"""`fill` — an open detail the prose is about to need gets its value NOW, before writing, and is locked
(plan 4.3 "first seen, then locked" moved ahead of the Narrator). Only slots that are still open."""
from ...scene import ACTOR_SLOTS, PLACE_SLOTS, FILL_MAX_CH

T = "fill"
PROMPT_LINE = ("an OPEN slot (listed per person/place) that this turn's prose will show — choose its value "
               "once; it is locked for the rest of the story. who = actor id, or place:<id>")
EXAMPLE = {"t": "fill", "who": "gerd", "slot": "hair", "v": "สั้นเกรียนสีทองหม่น"}


def schema():
    return {"who": ("text", 60), "slot": ("enum", sorted(set(ACTOR_SLOTS) | set(PLACE_SLOTS))),
            "v": ("text", FILL_MAX_CH)}


def validate(ev, bc):
    who, slot = ev["who"], ev["slot"]
    if who.startswith("place:"):
        if who[6:] not in bc.save.places:
            return f"unknown place {who[6:]!r}"
        if slot not in PLACE_SLOTS:
            return f"{slot} is not a place slot"
    else:
        if who not in bc.save.actors:
            return f"unknown actor {who!r}"
        if slot not in ACTOR_SLOTS:
            return f"{slot} is not a person slot"
    if bc.save.slot_value(who, slot):
        return f"{who}.{slot} is already set — it is a fact, not open"
    if bc.claimed("fill", f"{who}.{slot}"):
        return f"{who}.{slot} filled twice"
    return None


def claim(ev, bc):
    bc.claim("fill", f"{ev['who']}.{ev['slot']}", ev["v"])


def apply(ev, bc):
    return [("fill", ev["who"], ev["slot"], ev["v"].strip())]


def narr(ev, bc):
    """Nothing in [CHANGES]: a fill is a FACT the prose may use, not a change it must show. Measured on the
    A/B runs (2026-09-30): as a [CHANGES] line it demanded the Narrator depict every eye colour the Auditor
    had locked, and "changes shown" fell to 65%. The locked value reaches the Narrator in layer B instead
    (place card details · [DETAILS]), built after ④ — so it is known before writing, not ordered on screen."""
    return None
