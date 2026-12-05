"""v2 · Wingman skill world/economy (8B · /เศรษฐกิจ · 4.8) — the world's money: World/currency.json
{units: [{id, th, v}], economy} (items.money_words shows money in these units · items.unit_price = tier × economy).

  units     coins from biggest to smallest, `v` = how many of the SMALLEST unit one is worth (the smallest is v 1);
            money is ONE whole number in the smallest unit everywhere (items) — so v must be whole and the smallest 1.
  economy   the price level of this world against the shared tiers (1 = ordinary · 0.5 = a poor village where
            everything costs half · 3 = a rich capital). Tier prices (data/items/economy.json) × this.
Decide first: a world that names its coins gets them; one that does not gets an ordinary pair in the story's language
(gold/silver …). The 🟡 start-gate item `currency` (World/currency.json) clears here.
"""
import re

ID = "economy"
ROOM = "world"
NAME = {"th": "เศรษฐกิจ", "en": "economy"}
GROUP = {"th": "เศรษฐกิจ", "en": "Economy"}
DESC = {"th": "สกุลเงิน · ระดับราคาของโลก", "en": "currency · the world's price level"}
READS = ["meta", "draft:world", "file:World/currency.json"]
PROMPT = "world/economy.txt"
GATE = "yellow"

_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["units", "economy", "note"],
    "properties": {
        "units": {"type": "array", "minItems": 1, "maxItems": 5, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "th", "v"],
            "properties": {"id": _S(30), "th": _S(40), "v": {"type": "integer", "minimum": 1, "maximum": 1000000}}}},
        "economy": {"type": "number", "minimum": 0.1, "maximum": 20},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["units", "economy"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"units": [{"id": "silver", "th": "เหรียญเงิน", "v": 10}, {"id": "copper", "th": "เหรียญทองแดง", "v": 1}],
           "economy": 1, "note": "ใช้เหรียญเงินกับเหรียญทองแดง 1 เงิน = 10 ทองแดง ตามร่าง ราคาของระดับปกติ", "conflicts": []}

ADDRESS = {"units": {"th": "เศรษฐกิจ › สกุลเงิน", "en": "Economy › Currency"},
           "economy": {"th": "เศรษฐกิจ › ระดับราคาของโลก", "en": "Economy › Price level"}}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:30]


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    units, seen = [], set()
    for u in proposal.get("units") or []:
        uid, th = slug(u.get("id")), str(u.get("th") or "").strip()
        if uid and th and uid not in seen and isinstance(u.get("v"), int) and u["v"] >= 1:
            seen.add(uid)
            units.append({"id": uid, "th": th, "v": u["v"]})
    units.sort(key=lambda u: -u["v"])
    # money is one whole number in the smallest unit (items): the smallest must be worth 1, and two coins of one value
    # would print the same amount twice — a set that breaks either is not written
    if units and units[-1]["v"] == 1 and len({u["v"] for u in units}) == len(units):
        out.append({"file": "World/currency.json", "key": "units", "value": units, "address": dict(ADDRESS["units"]),
                    "big": False})
    eco = proposal.get("economy")
    if isinstance(eco, (int, float)) and 0.1 <= eco <= 20:
        out.append({"file": "World/currency.json", "key": "economy", "value": eco, "address": dict(ADDRESS["economy"]),
                    "big": False})
    return out
