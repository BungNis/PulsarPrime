"""`tell` — someone passes on something they know (a fact id from [KNOWS]) to someone here THIS turn: the PC hears the
news, or one NPC tells another. The machine records that the listener now knows it — as heard, from the teller, as
sure as the teller was (5E.3). Never a fact the teller does not hold: what nobody here knows cannot be said."""
from ... import knows as KN

T = "tell"
PROMPT_LINE = ("someone tells someone here a thing they know THIS turn — fact = an id from [KNOWS] of the teller; to = pc or "
               "an NPC here; only facts the teller holds")
EXAMPLE = {"t": "tell", "from": "marta", "to": "pc", "fact": "f3_1"}


def schema():
    return {"from": ("text", 60), "to": ("actor",), "fact": ("text", 40)}


def validate(ev, bc):
    if ev["from"] == "pc":
        return "the PC telling is the player's line (the listener's own `tell` is not needed)"
    if str(ev["from"]).startswith("crowd:"):             # LIVINGWORLD W5b · only the local offered LAST turn, only for the offered fact, only to the PC
        return _crowd(ev, bc)
    if ev["from"] not in bc.save.actors:
        return f"unknown actor {ev['from']!r}"
    if ev["to"] != "pc" and ev["to"] not in bc.save.actors:
        return f"unknown actor {ev['to']!r}"
    for k in ("from", "to"):
        if not bc.in_scene(ev[k]):
            return f"{ev[k]} is not in the scene"
    if ev["fact"] not in KN.lines(bc.save.db, ev["from"]):
        return f"{ev['from']} does not know {ev['fact']}"
    if bc.claimed("tell", (ev["from"], ev["to"], ev["fact"])):
        return "already told this turn"
    return None


def _crowd(ev, bc):
    from ... import tidings as TD, shadow as SH
    if ev["to"] != "pc":
        return "a local can only tell the PC"
    ok_ = any(o["by"] == ev["from"] and o["f"] == ev["fact"] and int(o["turn"]) == bc.turn - 1 for o in TD.offers(bc.save.db))
    if not ok_:
        return f"{ev['from']} was not offered to tell {ev['fact']} last turn"
    if not any("crowd:" + r["sid"] == ev["from"] for r in SH.at(bc.save, bc.here)):
        return f"{ev['from']} is not here"
    if bc.claimed("tell", (ev["from"], ev["to"], ev["fact"])):
        return "already told this turn"
    return None


def claim(ev, bc):
    bc.claim("tell", (ev["from"], ev["to"], ev["fact"]), True)


def apply(ev, bc):
    return [("tell", ev)]


def narr(ev, bc):
    return None
