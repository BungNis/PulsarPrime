"""`rel` — something happens between two people THIS turn that changes how one feels about the other (phase 5 ·
5C.2): the Auditor names WHAT happened from the catalog, never a number (lesson ความเสื่อม: "how much should the
axis move" was read as "don't send"). The machine moves the six axes; people in the scene who saw it feel a share.
A gift that really changes hands and a wound with `by` are caught by the machine — no label needed for those."""
from ... import rel as REL

T = "rel"
PROMPT_LINE = ("something between two people changes how `from` feels about `to` THIS turn — name what happened (ev), "
               "never how much; `from` is never pc (the player feels for the PC); not for a thing given (item) or a wound "
               "with by — the machine counts those; a conversation that warms or cools how `from` feels about `to` this turn counts too "
               "(warm_talk|confide|comfort|rude)")
EXAMPLE = {"t": "rel", "from": "marta", "to": "pc", "ev": "kindness", "why": "เอเรนช่วยยกถังน้ำให้"}


def schema():
    return {"from": ("actor",), "to": ("actor",), "ev": ("enum", REL.label_events()), "why": ("opt_text", 80)}


def mature_values() -> dict:
    """Catalog events of the mature layer (sharing a lover): not listed where the layer is off."""
    return {"ev": [e["id"] for e in REL.table()["events"] if e.get("mature")]}


def validate(ev, bc):
    if ev["from"] == "pc":
        return "the PC's own feelings are the player's (PC → anyone is not kept)"
    if ev["from"] == ev["to"]:
        return "from and to are the same person"
    for k in ("from", "to"):
        if not bc.in_scene(ev[k]):
            return f"{ev[k]} is not in the scene"
    if REL.events()[ev["ev"]].get("mature"):               # sharing a lover: the mature layer only
        from ... import intim as IN
        if not IN.mature(bc.save):
            return f"{ev['ev']} belongs to the mature layer, which is off"
        if ev["to"] != "pc":
            return f"{ev['ev']} is about sharing the PC — to must be pc"
    if bc.claimed("rel", (ev["from"], ev["to"])):
        return f"{ev['from']}→{ev['to']} already has a rel label this turn"
    return None


def claim(ev, bc):
    bc.claim("rel", (ev["from"], ev["to"]), ev["ev"])


def apply(ev, bc):
    return [("rel", ev)]


def narr(ev, bc):
    return None            # [CHANGES] is worded by the machine after the axes move (④) — the words, not the label
