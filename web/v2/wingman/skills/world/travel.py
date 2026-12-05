"""v2 · Wingman skill world/travel (8B · /เดินทาง · 6A.2) — the ways of travel this world adds or changes:
World/rules/travel.json `methods.<id>` {th, kmh, on[ways], needs_tag} through rulebook.lock (atlas.table reads it,
merged key by key over data/world/travel.json since 10-04 — so one new way never wipes walk/horse/cart/boat).

Decide first: only ways the draft has that the defaults lack (a griffin, a sky-ship, a teleport circle) or a default the
world clearly changes (horses are twice as fast here) — an ordinary world proposes none, and that is a full answer.
Roads between places are /แผนที่'s (routes). A flying way lists every outdoor way (road · path · water) — there is no
"air" route, and a method runs only on the ways it lists. `needs_tag` = an item tag the traveller must carry (horse → "mount").
"""
import re

ID = "travel"
ROOM = "world"
NAME = {"th": "เดินทาง", "en": "travel"}
GROUP = {"th": "พื้นที่/เวลา", "en": "Space & time"}
DESC = {"th": "วิธีเดินทางใหม่ · พาหนะ · ความเร็วของพาหนะ (เวลาเดินทางของเส้นทาง = แผนที่)",
        "en": "new ways of travel · mounts · their speed (a route's travel time is the map's)"}
READS = ["meta", "draft:world", "rules:travel"]
PROMPT = "world/travel.txt"
GATE = "white"

WAYS = ["road", "path", "water", "inside"]                 # a route's `way` — a method runs only on these (atlas)
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["methods", "note"],
    "properties": {
        "methods": {"type": "array", "maxItems": 6, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "th", "kmh", "on"],
            "properties": {"id": _S(30), "th": _S(40), "kmh": {"type": "number", "minimum": 0.5, "maximum": 2000},
                           "on": {"type": "array", "minItems": 1, "maxItems": 5, "items": {"type": "string", "enum": WAYS}},
                           "needs_tag": {"type": ["string", "null"], "maxLength": 30}}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["methods"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"methods": [{"id": "griffin", "th": "ขี่กริฟฟิน", "kmh": 60, "on": ["road", "path", "water"], "needs_tag": "griffin_mount"}],
           "note": "เพิ่มการขี่กริฟฟินที่ร่างพูดถึง บินได้ 60 กม./ชม. ต้องมีกริฟฟินก่อน", "conflicts": []}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:30]


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    for m in proposal.get("methods") or []:
        mid = slug(m.get("id"))
        on = [w for w in m.get("on") or [] if w in WAYS]
        if not mid or not on or not isinstance(m.get("kmh"), (int, float)):
            continue
        th = str(m.get("th") or "").strip() or mid
        v = {"kmh": m["kmh"], "th": th, "on": on}
        tag = slug(m.get("needs_tag"))
        if tag:
            v["needs_tag"] = tag
        out.append({"file": "World/rules/travel.json", "key": f"methods.{mid}", "value": v, "big": False,
                    "address": {"th": f"เดินทาง › {th}", "en": f"Travel › {mid}"}})
    return out
