"""`wound` — someone in the scene is hurt this turn (phase 3 · 3.4.1). The machine places it: an exact part
id is used as given; a region is rolled by weight from the seed; the wound's heal time is rolled once."""
from ... import body as B

T = "wound"
PROMPT_LINE = ("someone in the scene is hurt in a way that will still be there an hour from now (not every bump); "
               "part = an exact part id when the beats say exactly where, else a region (head|neck|torso|arm_l|arm_r|leg_l|leg_r) "
               "and the machine picks; back=true only for the back of the body; by = who did it, when someone did; "
               "who may be a short name when the hurt one is a nameless person in the scene with no card (a guard, a bandit)")
EXAMPLE = {"t": "wound", "who": "pc", "part": "forearm_l", "type": "laceration", "sev": "moderate", "back": False}


def schema():
    return {"who": ("actor_or_name", 40), "part": ("text", 40),
            "type": ("enum", [t["id"] for t in B.wound_table()["types"]]),
            "sev": ("enum", list(B.wound_table()["severity"])), "by": ("opt_actor",)}


def _resolve_who(ev, bc):
    """STATFREEZE 12-21 · S4b · a display name / nickname / wrong-case id of a REAL actor is that actor, not a cardless extra:
    case-insensitive id, or an exact match on the display name or a nickname field → ev["who"] is rewritten to the real id."""
    w = ev.get("who")
    acts = bc.save.actors
    if not isinstance(w, str) or w == "pc" or w in acts:
        return
    k = w.strip().casefold()
    for aid, a in acts.items():
        a = a or {}
        names = [aid, a.get("name"), a.get("nick"), a.get("nickname"), a.get("short")] + list(a.get("aliases") or [])
        try:
            names.append(bc.save.name(aid))
        except Exception:
            pass
        if any(isinstance(n, str) and n.strip().casefold() == k for n in names):
            ev["who"] = aid
            return


def nameless(ev, bc) -> bool:
    """STATFREEZE 12-21 · S4 · `who` is not an actor of this save → a free-text name of someone with no card."""
    _resolve_who(ev, bc)
    return ev["who"] != "pc" and ev["who"] not in bc.save.actors


def validate(ev, bc):
    who, where = ev["who"], ev["part"]
    if nameless(ev, bc):                          # no card, no body file: only the type/severity are checked (the schema did the text)
        return None if ev.get("sev") in B.wound_table()["severity"] else "unknown severity"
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
    if nameless(ev, bc):
        return [("extra", ev)]
    return [("wound", ev["who"], ev["part"], ev["type"], ev["sev"], bool(ev.get("back")))]


def narr(ev, bc):
    if nameless(ev, bc):                          # STATFREEZE 12-21 · S4 · the one-line fact the Narrator gets (no machine wording for a cardless one)
        return f"{ev['who']} (ไม่มีการ์ด) บาดเจ็บ: {ev['type']} ระดับ {B.wound_table()['severity'][ev['sev']]['th']}"
    return None        # the machine words the wound after it is placed (the part may be rolled)
