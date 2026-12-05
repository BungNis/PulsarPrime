"""v2 · Wingman skill world/powers (8B · /พลัง · plan 18 สเตตัส 14 · 6E) — the special powers this world has:
  World/powers/<id>.json        {id, name, types [≤2 from the registry], part, kind (from the first type), level 1-3,
                                override {…}, range_min, cost {pool, n}, cooldown_min, review}
  PEEK P3 (10-25 · เจ้านาย "ทำเป็นตัวแปลรวมประเภทพลังให้วิงแมนเลือกมาใส่เลย") · the Wingman PICKS types from powers.json
  `types` (each carries its effects) and only overrides what the author said differs.
  World/rules/powers.json       pools.<name> {max, regen_per_hour} through rulebook.lock — what a power costs from
(powers.all_ · powers.table · powers.check). The machine knows only WHICH RULE a power bends (its part/kind from
data/world/powers.json) — a power the draft has that fits no part is fitted to the nearest one with `review: true`
(powers.check lists it for the author: "AI จับเข้าชิ้นส่วนที่ใกล้ที่สุด"), never invented as a new part.
Who HAS a power is the PC/NPC rooms' (identity.json `powers`), not this skill's.
"""
import json
import re
from pathlib import Path

ID = "powers"
ROOM = "world"
NAME = {"th": "พลัง", "en": "powers"}
GROUP = {"th": "สิ่งมีชีวิต/ค่า", "en": "Values"}
DESC = {"th": "พลังพิเศษของโลก · แหล่งพลัง (มานา …)", "en": "the world's special powers · power pools (mana …)"}
READS = ["meta", "draft:world", "rules:powers", "powers"]
PROMPT = "world/powers.txt"
GATE = "white"

_PW = Path(__file__).resolve().parents[3] / "data" / "world" / "powers.json"
_PWD = json.loads(_PW.read_text(encoding="utf-8"))
PARTS = {k: v.get("kinds") or [] for k, v in _PWD["parts"].items()}
KINDS = sorted({k for ks in PARTS.values() for k in ks})
TYPES = sorted(_PWD.get("types") or {})              # PEEK P3 · the type registry the Wingman picks from (≤ types_max)
OVR = {"notice_x": {"type": "number", "minimum": 0, "maximum": 10}, "detect_x": {"type": "number", "minimum": 0, "maximum": 10},
       "target_notice_x": {"type": "number", "minimum": 0, "maximum": 10},
       "lasts_min": {"type": "integer", "minimum": 1, "maximum": 1440}, "enters": {"enum": [True, False, "seen"]},
       "seen_as": {"enum": ["self", "form", "none"]}, "breaks_on": {"type": "array", "items": {"enum": ["touch", "attack"]}},
       "resist": {"type": "string", "maxLength": 8}, "detect": {"type": "string", "maxLength": 8},
       "consent": {"enum": ["void", "none"]}}
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["pools", "powers", "note"],
    "properties": {
        "pools": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "max", "regen_per_hour"],
            "properties": {"id": _S(20), "max": {"type": "integer", "minimum": 1, "maximum": 10000},
                           "regen_per_hour": {"type": "number", "minimum": 0, "maximum": 10000}}}},
        "powers": {"type": "array", "maxItems": 10, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "name", "types", "level", "review"],
            "properties": {"id": _S(40), "name": _S(60),
                           "types": {"type": "array", "minItems": 1, "maxItems": int(_PWD.get("types_max", 2)),
                                     "items": {"type": "string", "enum": TYPES}},
                           "override": {"type": ["object", "null"], "additionalProperties": False, "properties": OVR},
                           "level": {"type": "integer", "minimum": 1, "maximum": 3},
                           "range_min": {"type": ["integer", "null"], "minimum": 0, "maximum": 100000},
                           "cost_pool": {"type": ["string", "null"], "maxLength": 20},
                           "cost_n": {"type": ["integer", "null"], "minimum": 0, "maximum": 10000},
                           "cooldown_min": {"type": ["integer", "null"], "minimum": 0, "maximum": 100000},
                           "review": {"type": "boolean"}}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["pools", "powers"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"pools": [{"id": "mana", "max": 100, "regen_per_hour": 10}],
           "powers": [{"id": "mind_read", "name": "อ่านใจ", "types": ["mind_read"], "level": 2, "range_min": None,
                       "cost_pool": "mana", "cost_n": 20, "cooldown_min": 60, "override": None, "review": False},
                      {"id": "ghost_walk", "name": "เดินแบบวิญญาณ", "types": ["invisible", "phase"], "level": 2, "range_min": None,
                       "cost_pool": "mana", "cost_n": 40, "cooldown_min": 120, "override": {"notice_x": 0.3}, "review": False},
                      {"id": "smell_fear", "name": "ดมกลิ่นความกลัว", "types": ["mind_read"], "level": 1,
                       "range_min": None, "cost_pool": None, "cost_n": None, "cooldown_min": None, "override": None, "review": True}],
           "note": "ตั้งแหล่งพลังมานา · อ่านใจใช้มานา 20 · เดินแบบวิญญาณ = ล่องหน + ทะลุผนัง แต่ยังมีเงา (คนอื่นรู้ตัว ×0.3) · "
                   "ดมกลิ่นความกลัวจับเข้าอ่านใจที่ใกล้ที่สุด รอคุณตรวจ", "conflicts": []}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    out = []
    pools = set(((reads.get("rules:powers") or {}).get("pools") or {}))
    for p in proposal.get("pools") or []:
        pid = slug(p.get("id"))
        if pid and isinstance(p.get("max"), int) and isinstance(p.get("regen_per_hour"), (int, float)):
            pools.add(pid)
            out.append({"file": "World/rules/powers.json", "key": f"pools.{pid}", "big": False,
                        "value": {"max": p["max"], "regen_per_hour": p["regen_per_hour"]},
                        "address": {"th": f"พลัง › แหล่งพลัง › {pid}", "en": f"Powers › Pools › {pid}"}})
    for w in proposal.get("powers") or []:
        wid, name = slug(w.get("id")), str(w.get("name") or "").strip()
        ts = [t for t in (w.get("types") or []) if t in TYPES][: int(_PWD.get("types_max", 2))]
        if not ts and w.get("kind") in PARTS.get(w.get("part"), []):          # an older answer shape: part/kind → its type
            ts = [t for t in [(_PWD.get("legacy") or {}).get(f"{w['part']}/{w['kind']}")] if t]
        if not wid or not name or not ts:
            continue                                # no type the machine knows (PEEK P3 · the registry)
        bends = next((_PWD["types"][t]["bends"] for t in ts if _PWD["types"][t].get("bends")), None)
        card = {"id": wid, "name": name, "types": ts, "level": int(w.get("level") or 1)}
        if bends:                                   # the old code paths read part/kind — written from the first type that bends
            card["part"], card["kind"] = bends["part"], bends["kind"]
        ov = {k: v for k, v in (w.get("override") or {}).items() if k in (_PWD.get("override_keys") or []) and v is not None}
        if ov:
            card["override"] = ov
        if isinstance(w.get("range_min"), int):
            card["range_min"] = w["range_min"]
        cp = slug(w.get("cost_pool"))
        if cp and cp in pools and isinstance(w.get("cost_n"), int):
            card["cost"] = {"pool": cp, "n": w["cost_n"]}
        if isinstance(w.get("cooldown_min"), int):
            card["cooldown_min"] = w["cooldown_min"]
        if w.get("review"):
            card["review"] = True
        fp = f"World/powers/{wid}.json"
        for k, v in card.items():
            out.append({"file": fp, "key": k, "value": v, "big": False,
                        "address": {"th": f"พลัง › {name} › {k}", "en": f"Powers › {wid} › {k}"}})
    return out
