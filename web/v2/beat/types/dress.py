"""`dress` (10-16 DRESS) — someone takes clothes off, pulls them open/aside, or puts them back on THIS turn. The state
lives in web/v2/dress.py (v1's six slots); the label is the only way it moves, so it is never forgotten between turns.
Not mature-gated: torn sleeves in a fight, a wet coat taken off, dressing for the morning use it too.
10-18 WARDROBE: `look` (a look of the person's wardrobe, [DRESS] lists them) or `wear` (words for clothes outside it) = a
whole new outfit goes on (part all · to on) — after a bath into the yukata, a swimsuit at the river."""
from ... import dress as DR
from ... import wardrobe as WD

T = "dress"
PROMPT_LINE = ("someone's clothes change this turn: part = head|top|top_under|bottom|bottom_under|feet, or a group "
               "all|outer|under|upper|lower · to = off (taken off) | open (unbuttoned, pulled aside/down, still on) | on (put "
               "back on) · stripped completely = part all · at = where the pieces taken off now lie (optional) — one label per "
               "person per change; [DRESS] "
               "shows what each person wears now · changing into a whole other outfit in the story: part all · to on · look = "
               "an id from that person's wardrobe in [DRESS], or wear = what the new clothes look like (≤80) when none fits")
EXAMPLE = {"t": "dress", "who": "pc", "part": "top", "to": "off", "at": "พื้นข้างเตียง"}


def schema():
    return {"who": ("actor",), "part": ("enum", list(DR.PARTS)), "to": ("enum", list(DR.TO)), "at": ("opt_text", DR.LEFT_MAX),
            "look": ("opt_text", 40), "wear": ("opt_text", DR.WEAR_MAX)}


def validate(ev, bc):
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    if ev.get("look") or ev.get("wear"):
        if ev["to"] != "on":
            return "look/wear = a whole outfit put on — to:on"
        if ev.get("look") and ev["look"] not in WD.defs(bc.save.db, ev["who"]):
            return f"look {ev['look']!r}: not in {ev['who']}'s wardrobe ({WD.menu(bc.save.db, ev['who']) or 'none'}) — use wear"
        return None
    if ev["to"] == "open":                              # one way only: an off piece comes back with `on`, never `open`
        slots = DR.load(bc.save.db, ev["who"])["slots"]
        if all(slots[s] in ("off", "none") for s in DR.PARTS[ev["part"]]):
            return f"{ev['part']} is already off — to put it back on use to:on"
    # VOICEFIX DRESSFIX2 · an already-off part is not taken off again (วัฒน์: "ถอดเสื้อ" re-narrated 2+ turns after it
    # was already off — the label itself was repeating the change)
    if ev["to"] == "off":
        slots = DR.load(bc.save.db, ev["who"])["slots"]
        if all(slots[s] in ("off", "none") for s in DR.PARTS[ev["part"]]):
            return f"{ev['part']} is already off — do not undress it again"
    return None


def apply(ev, bc):
    return [("dress", ev)]


def narr(ev, bc):
    return None          # the words come from applying it (④): only the slots that really changed
