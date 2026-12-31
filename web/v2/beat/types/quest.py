"""`quest` (QUEST Q2 12-28) — the player answered a job offer in the story. The type is never listed in the cached label section
(`offered` is always False): the Auditor hears of it only in the tail of a turn that has an open offer (quest.auditor_line)."""
from ... import quest as Q

T = "quest"
PROMPT_LINE = "the PC takes on or turns down a job on offer THIS turn — id and act from [QUEST_OFFER] only"
EXAMPLE = {"t": "quest", "id": "q1", "act": "accept"}


def offered(save) -> bool:
    return False


def schema():
    return {"id": ("text", 20), "act": ("enum", ["accept", "decline", "told"])}


def validate(ev, bc):
    q = next((x for x in Q.load(bc.save.db)["offers"] if x["id"] == ev["id"]), None)
    if q is None or Q.expired(q, bc.now_min):
        return f"no open offer {ev['id']!r}"
    if q["state"] == "asked" and int(q.get("last", -1)) != bc.turn - 1:
        return "not offered yet"
    if bc.claimed("quest", ev["id"]):
        return "already answered this turn"
    return None


def claim(ev, bc):
    bc.claim("quest", ev["id"], ev["act"])


def apply(ev, bc):
    return [("quest", ev)]


def narr(ev, bc):
    return None
