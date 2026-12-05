"""v2 · Wingman skill world/items ⭐ (8B · /ของ · plan 7 "special skill — careful and detailed") — the world's catalog:
World/catalog/<cat>.json {items: [kind]} (items.catalog · unit_price · goods · treatments read it). Shops, bags and every
price lean on it, so the checks live HERE, in code, not in the prompt's good will:

  price    a price TIER only (data/items/economy.json price_tiers) — × the world's economy (currency.json) at sale.
           An exact `price` is the author's, never the Wingman's ⇒ every Wingman price sits on a tier by construction.
  kg       0 < kg ≤ 500 · stack  decided by the category (economy born_pieces: tools/weapons/armour/clothes… are pieces
           with a durability `dur_max`; food/drink/medical/material… stack) — the model does not choose it.
  food     cat food → `food.event` ate.meal|ate.snack · cat drink → drank.cup — a food the body cannot eat is dropped.
  medical  must carry at least one `supply:<word>` the treatments know (data/body/treatments.json needs) — a "healing
           thing" no treatment can use is dropped (v2's "heal" IS a supply tag).
  slots    only clothes/armour, only the race's wear slots.
One card per catalog file: the whole `items` list (old kinds kept, a kind with the same id replaced).
"""
import json
import re

ID = "items"
ROOM = "world"
NAME = {"th": "ของ", "en": "items"}
GROUP = {"th": "เศรษฐกิจ", "en": "Economy"}
DESC = {"th": "แคตตาล็อกของ · ระดับราคา · น้ำหนัก · อาหาร · ยา", "en": "item catalog · price tier · weight · food · medicine"}
READS = ["meta", "draft:world", "file:World/currency.json", "file:World/catalog/food.json", "file:World/catalog/drink.json",
         "file:World/catalog/medical.json", "file:World/catalog/tool.json", "file:World/catalog/weapon.json",
         "file:World/catalog/clothes.json", "file:World/catalog/material.json", "file:World/catalog/misc.json"]
PROMPT = "world/items.txt"
GATE = "white"

CATS = ["food", "drink", "tool", "weapon", "armor", "clothes", "medical", "material", "container", "valuable", "document",
        "misc", "service"]                                                    # = economy.json cats
TIERS = ["very_cheap", "cheap", "mid", "pricey", "very_pricey", "rare"]       # = economy.json price_tiers
PIECES = {"tool", "weapon", "armor", "clothes", "valuable", "document", "container"}   # = economy.json born_pieces
FOOD_EVENTS = {"food": ["ate.meal", "ate.snack"], "drink": ["drank.cup"]}
SUPPLIES = ["alcohol", "antiseptic", "antibiotic", "bandage", "needle", "blade", "cloth", "cord", "eyepatch", "plaster",
            "prosthetic", "saw", "splint", "wood", "surgical_kit", "thread", "tongs", "water"]   # = treatments.json needs
SLOTS = ["head", "neck", "body", "outer", "waist", "back", "legs", "feet", "hand_l", "hand_r"]   # human wear slots
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["items", "note"],
    "properties": {
        "items": {"type": "array", "maxItems": 20, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name", "cat", "price_tier", "kg"],
            "properties": {"id": _S(40), "name": _S(80), "cat": {"type": "string", "enum": CATS},
                           "price_tier": {"type": "string", "enum": TIERS},
                           "kg": {"type": "number", "minimum": 0, "maximum": 500},
                           "food_event": {"type": ["string", "null"], "enum": ["ate.meal", "ate.snack", "drank.cup", None]},
                           "supply": {"type": "array", "maxItems": 4, "items": {"type": "string", "enum": SUPPLIES}},
                           "slots": {"type": "array", "maxItems": 3, "items": {"type": "string", "enum": SLOTS}},
                           "two_hands": {"type": "boolean"},
                           "substance": _S(40)}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["items"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"items": [
    {"id": "bread", "name": "ขนมปังแข็ง", "cat": "food", "price_tier": "very_cheap", "kg": 0.3, "food_event": "ate.meal"},
    {"id": "ale", "name": "เบียร์หนึ่งเหยือก", "cat": "drink", "price_tier": "very_cheap", "kg": 0.5, "food_event": "drank.cup"},
    {"id": "bandage", "name": "ผ้าพันแผลสะอาด", "cat": "medical", "price_tier": "cheap", "kg": 0.1, "supply": ["bandage", "cloth"]},
    {"id": "spear", "name": "หอกยาว", "cat": "weapon", "price_tier": "pricey", "kg": 3, "two_hands": True},
    {"id": "cloak", "name": "เสื้อคลุมเดินทาง", "cat": "clothes", "price_tier": "mid", "kg": 1.5, "slots": ["outer"]}],
    "note": "ตั้งของพื้นฐานที่ร่างพูดถึง: ขนมปัง เบียร์ ผ้าพันแผล หอก เสื้อคลุม", "conflicts": []}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def kind_of(it: dict):
    """One proposed thing → a catalog kind, or None when it would be a thing the engine cannot use."""
    iid, name, cat = slug(it.get("id")), str(it.get("name") or "").strip(), it.get("cat")
    if not re.fullmatch(r"[a-z][a-z0-9_]{1,39}", iid) or not name or cat not in CATS or it.get("price_tier") not in TIERS:
        return None
    kg = it.get("kg")
    if not isinstance(kg, (int, float)) or not (0 < kg <= 500 or (kg == 0 and cat == "service")):
        return None
    k = {"id": iid, "name": name, "cat": cat, "price_tier": it["price_tier"], "kg": kg, "stack": cat not in PIECES}
    tags = []
    if cat in FOOD_EVENTS:
        ev = it.get("food_event")
        if ev not in FOOD_EVENTS[cat]:
            return None                         # a food the body cannot eat (or a drink it cannot drink)
        k["food"] = {"event": ev}
        tags.append("consumable")
    sup = [s for s in it.get("supply") or [] if s in SUPPLIES]
    if cat == "medical":
        if not sup:
            return None                         # a medicine no treatment can use
        tags.append("consumable")
    tags += [f"supply:{s}" for s in dict.fromkeys(sup)]
    if cat in PIECES:
        k["dur_max"] = 100
    if cat in ("clothes", "armor"):
        sl = [s for s in it.get("slots") or [] if s in SLOTS]
        if sl:
            k["slots"] = list(dict.fromkeys(sl))
    if it.get("two_hands") and cat in ("weapon", "tool"):
        tags.append("two_hands")
    if tags:
        k["tags"] = list(dict.fromkeys(tags))
    return k


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    root = (ctx or {}).get("db")
    by_file = {}
    import sys as _sys
    from web.v2 import subs as SB
    for it in proposal.get("items") or []:
        k = kind_of(it) if isinstance(it, dict) else None
        if k:
            sid = str(it.get("substance") or "").strip()
            if sid:
                if root is None or not SB.get(root, sid):
                    continue                                 # SUBSTANCE B2 · only a substance the world has
                k["substance"] = sid
            by_file.setdefault(k["cat"], []).append(k)      # World/catalog/<cat>.json — items.catalog reads every file
    out = []
    for cat, kinds in by_file.items():
        rel = f"World/catalog/{cat}.json"
        cur = reads.get(f"file:{rel}")
        if cur is None and root is not None and (root / rel).is_file():   # a catalog the READS did not carry
            cur = json.loads((root / rel).read_text(encoding="utf-8"))
        if f"file:{rel}" not in reads and root is not None:              # BOOK BK3 · + what this press already made there
            from web.v2.wingman import registry as REG
            cur = REG._run_overlay(root, rel, cur, (ctx or {}).get("run"))
        old = [x for x in ((cur or {}).get("items") or []) if isinstance(x, dict)]
        new_ids = {k["id"] for k in kinds}
        merged = [x for x in old if x.get("id") not in new_ids] + kinds
        names = ", ".join(k["name"] for k in kinds[:4]) + (" …" if len(kinds) > 4 else "")
        out.append({"file": rel, "key": "items", "value": merged, "big": False,
                    "address": {"th": f"ของ › {cat} (+{len(kinds)}: {names})", "en": f"Items › {cat} (+{len(kinds)}: {names})"}})
    return out
