"""v2 · Wingman skill pc/skills (8C-C2 · /ทักษะ) — the PC's starting skills: Actors/pc/skills.json skills{id: {name,
cat, lvl, peak}} (skills.py · a world names its own skills, so ids are the skill's own). A starting level is capped at
"เชี่ยวชาญ" (30 — plan 10.1); higher is earned in play. cat = one of the six categories (data/skills/skills.json)."""
import re

ID = "skills"
ROOM = "pc"
NAME = {"th": "ทักษะ", "en": "skills"}
GROUP = {"th": "ความสามารถ", "en": "Abilities"}
DESC = {"th": "ทักษะเริ่มต้น + หมวด (สูงสุด เชี่ยวชาญ)", "en": "starting skills + category (up to 'expert')"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:skills"]
PROMPT = "pc/skills.txt"
GATE = "white"
FILE = "Actors/pc/skills.json"
CATS = ["combat", "craft", "social", "knowledge", "body", "animal"]   # = data/skills/skills.json cats
START_MAX = 30                                                       # "เชี่ยวชาญ" — the bands' 5th rung
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["skills", "note"],
          "properties": {"skills": {"type": "array", "maxItems": 15, "items": {
              "type": "object", "additionalProperties": False, "required": ["id", "name", "cat", "lvl"],
              "properties": {"id": {"type": "string", "maxLength": 40}, "name": {"type": "string", "maxLength": 60},
                             "cat": {"type": "string", "enum": CATS}, "lvl": {"type": "integer", "minimum": 1, "maximum": 100}}}},
              "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"skills": [{"id": "swordplay", "name": "ดาบ", "cat": "combat", "lvl": 15},
                      {"id": "haggle", "name": "ต่อรองราคา", "cat": "social", "lvl": 7}],
           "note": "ดาบระดับมีทักษะ ต่อรองพอเป็น"}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    for s in proposal.get("skills") or []:
        sid = re.sub(r"[^a-z0-9_]+", "_", str(s.get("id") or "").strip().lower()).strip("_")[:40]
        name = str(s.get("name") or "").strip()
        if not sid or not name or s.get("cat") not in CATS or not isinstance(s.get("lvl"), int):
            continue
        lvl = max(1, min(START_MAX, int(s["lvl"])))
        out.append({"file": FILE, "key": f"skills.{sid}", "value": {"name": name, "cat": s["cat"], "lvl": lvl, "peak": lvl, "bank": 0},
                    "big": False, "address": {"th": f"ตัวละครของคุณ › ทักษะ › {name} ({lvl})", "en": f"Your character › Skills › {name} ({lvl})"}})
    return out
