"""`wound` — someone in the scene is hurt this turn (phase 3 · 3.4.1). The machine places it: an exact part
id is used as given; a region is rolled by weight from the seed; the wound's heal time is rolled once."""
from ... import body as B

T = "wound"
PROMPT_LINE = ("someone in the scene is hurt in a way that will still be there an hour from now (not every bump); "
               "part = an exact part id when the beats say exactly where, else a region (head|neck|torso|arm_l|arm_r|leg_l|leg_r) "
               "and the machine picks; back=true only for the back of the body; by = who did it, when someone did")
EXAMPLE = {"t": "wound", "who": "pc", "part": "forearm_l", "type": "laceration", "sev": "moderate", "back": False}


def schema():
    return {"who": ("actor",), "part": ("text", 40),
            "type": ("enum", [t["id"] for t in B.wound_table()["types"]]),
            "sev": ("enum", list(B.wound_table()["severity"])), "by": ("opt_actor",)}


def validate(ev, bc):
    who, where = ev["who"], ev["part"]
    if not bc.in_scene(who):
        return f"{who} is not in the scene"
    if ev.get("by") and (ev["by"] == who or not bc.in_scene(ev["by"])):
        return f"by {ev['by']!r} is the hurt one or not in the scene"
    ps = B.parts()
    if where not in ps and where not in B.body_map()["regions"]:
        return f"unknown part/region {where!r}"
    if where in ps:
        body = B.load(bc.save.db, who)
        if B.is_lost(body, where):
            return f"{where} is already lost"
        if not B.part_fits(ps[where], B.wtype(ev["type"])["on"]):
            return f"{ev['type']} cannot be on {where}"
    return None


def apply(ev, bc):
    return [("wound", ev["who"], ev["part"], ev["type"], ev["sev"], bool(ev.get("back")))]


def narr(ev, bc):
    return None        # the machine words the wound after it is placed (the part may be rolled)
