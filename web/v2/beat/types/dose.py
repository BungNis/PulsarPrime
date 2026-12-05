"""`dose` — SUBSTANCE B3 (11-12): one person gives another a drug THIS turn (a drink, an injection, food, a gas).

The item must really be held by `who` and must really carry a substance the world has. The engine lays the dose on the
receiver's body (`subs.dose`), consumes one, and tells the Narrator the sign — it never chooses the player's words or
decisions (the PC's mind is the player's; the inhibitor kind may only make the BODY/talk slip, and the player may resist
by typing it). Consent is the story's own: willing · pressed · forced · asleep, the same words a sex label uses.
"""
from ... import goods as G
from ... import subs as SB
from ... import items as IT

T = "dose"
MATURE = True
PROMPT_LINE = ("one adult gives another a drug THIS turn — item = a thing in the giver's hands that carries a substance "
               "(ids from [ITEMS]; a drug made in the fiction may be created by an item label first), how = drink|inject|"
               "food|gas|other, consent = willing|pressed|forced|asleep. Only when the story really puts it in someone's "
               "body this turn — not for talk about a drug. The receiver's body responds; the PC's own words and choices "
               "stay the player's.")
EXAMPLE = {"t": "dose", "who": "marta", "to": "pc", "item": "potion", "how": "drink", "consent": "willing"}


def schema():
    return {"who": ("actor",), "to": ("actor",), "item": ("text", 40),
            "how": ("opt_enum", ["drink", "inject", "food", "gas", "other"]),
            "consent": ("opt_enum", ["willing", "pressed", "forced", "asleep"])}


def validate(ev, bc):
    from ... import intim as IN
    who, to = ev["who"], ev["to"]
    if who == to:
        return "a dose needs a giver and a receiver"
    for a in (who, to):
        if not bc.in_scene(a):
            return f"{a} is not in the scene"
        if not IN.adult(bc.save, a, bc.now_min):
            return f"{a} is not an adult"
    led = bc.ledger()
    kind = led.kind(ev["item"])
    if not kind:
        return f"no thing {ev['item']!r} in the story"
    if not kind.get("substance") or not SB.get(bc.save.db, kind.get("substance")):
        return f"{ev['item']!r} is not a drug"
    if led.count(who, ev["item"]) < 1:
        return f"{who} does not hold {ev['item']!r}"
    if bc.claimed("dose", to) is not None:
        return "one dose per person per turn"
    return None


def claim(ev, bc):
    bc.claim("dose", ev["to"], ev["item"])


def apply(ev, bc):
    return [("dose", ev)]


def narr(ev, bc):
    return None            # the [SUBSTANCE] line is made after the dose really lands
