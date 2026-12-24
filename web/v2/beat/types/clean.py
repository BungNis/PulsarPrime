"""`clean` — someone cleans up after an intimate scene (VOICEPLAY V3 12-22): wipes or washes the body, washes what is inside,
changes or washes clothes, cleans the place (changes the sheets · mops · wipes). Takes the matching mess (web/v2/mess.py) off
at once. The Auditor infers it from the story — no word of the player's line is caught. Mature layer only."""
T = "clean"
MATURE = True
PROMPT_LINE = ("someone in the scene cleans up this turn (wipes/washes the body, rinses inside, changes/washes clothes, changes "
               "sheets, wipes the place), inferred from the story — what = body|inside|cloth|place, surface optional · an NPC does it on their OWN by nature "
               "and situation, unasked · only when it really happens (a shower = `need` bathe: body + inside)")
EXAMPLE = {"t": "clean", "who": "pc", "what": "body"}


def schema():
    return {"who": ("actor",), "what": ("enum", ["body", "inside", "cloth", "place"]), "surface": ("opt_text", 20)}


def validate(ev, bc):
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    return None


def apply(ev, bc):
    return [("clean", ev["who"], ev["what"], ev.get("surface") or "")]


def narr(ev, bc):
    th = {"body": "เช็ด/ล้างตัว", "inside": "ล้างของที่ค้างข้างในออก", "cloth": "เปลี่ยน/ซักเสื้อผ้า", "place": "ทำความสะอาดที่นี่"}[ev["what"]]
    return f"{bc.save.name(ev['who'])}: {th}"
