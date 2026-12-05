"""v2 · Wingman skill world/faction (8B · /ฝ่าย · 6D.2) — the groups the story talks about:
World/factions/<id>/faction.json {id, name, kind, about, ranks[], relations{other: -100..100}} (factions.table reads
them; relation numbers feed members' starting relationships 5C · rank words feed the screen).

Decide first: every group the draft names (a guild, a kingdom, a gang) gets a card; relations between them only where the
draft says or clearly implies (rivals → -30, allies → 70 — the words of rules/faction relation_words). A relation to a
faction that does not exist is dropped. Reputation numbers of the PC (6D) start at 0 and are play's, not this skill's.
"""
import re

ID = "faction"
ROOM = "world"
NAME = {"th": "ฝ่าย", "en": "faction"}
GROUP = {"th": "สังคม", "en": "Society"}
DESC = {"th": "กลุ่ม · ความสัมพันธ์ระหว่างฝ่าย · ยศ", "en": "groups · relations between them · ranks"}
READS = ["meta", "draft:world", "factions", "places"]
PROMPT = "world/faction.txt"
GATE = "yellow"

_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["factions", "note"],
    "properties": {
        "factions": {"type": "array", "maxItems": 30, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name"],
            "properties": {"id": _S(40), "name": _S(80), "kind": _S(40), "about": _S(400),
                           "ranks": {"type": "array", "maxItems": 8, "items": _S(30)},
                           "relations": {"type": "array", "maxItems": 9, "items": {
                               "type": "object", "additionalProperties": False, "required": ["to", "value"],
                               "properties": {"to": _S(40), "value": {"type": "integer", "minimum": -100, "maximum": 100}}}}}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["factions"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"factions": [
    {"id": "guild", "name": "สมาคมพ่อค้าท่าน้ำเงิน", "kind": "สมาคมการค้า", "about": "สมาคมพ่อค้าผู้ครองเมืองท่า ร่ำรวยและมีทหารรับจ้าง",
     "ranks": ["สมาชิก", "ยาม", "หัวหน้ายาม", "นายสมาคม"], "relations": [{"to": "council", "value": -25}]},
    {"id": "council", "name": "สภาเมืองฮอลโลว์ฟอร์ด", "kind": "สภาเมือง", "about": "สภาผู้อาวุโสที่ปกครองเมือง",
     "ranks": ["ชาวเมือง", "ทหารยาม", "สมาชิกสภา"], "relations": [{"to": "guild", "value": -25}]}],
    "note": "ตั้งสองฝ่ายที่ร่างพูดถึง สมาคมพ่อค้ากับสภาเมือง เป็นคู่แข่งกันเรื่องการค้า",
    "conflicts": []}

_F = {"id": ("รหัส", "Id"), "name": ("ชื่อ", "Name"), "kind": ("ชนิด", "Kind"), "about": ("คำบรรยาย", "About"),
      "ranks": ("ยศ", "Ranks"), "relations": ("ความสัมพันธ์กับฝ่ายอื่น", "Relations")}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    root = (ctx or {}).get("db")
    have = set()
    if root is not None:
        d = root / "World" / "factions"
        have = {p.name for p in d.iterdir() if (p / "faction.json").is_file()} if d.is_dir() else set()
    rows = [dict(f, id=slug(f.get("id"))) for f in proposal.get("factions") or [] if isinstance(f, dict) and slug(f.get("id"))]
    ids = have | {f["id"] for f in rows}
    out = []
    for f in rows:
        fid, name = f["id"], str(f.get("name") or "").strip() or f["id"]
        rel = {}
        for r in f.get("relations") or []:
            to = slug(r.get("to"))
            if to in ids and to != fid and isinstance(r.get("value"), int):
                rel[to] = max(-100, min(100, r["value"]))
        fields = {"name": name, "kind": str(f.get("kind") or "").strip(), "about": str(f.get("about") or "").strip(),
                  "ranks": [str(x).strip() for x in f.get("ranks") or [] if str(x).strip()], "relations": rel}
        if fid not in have:
            fields = {"id": fid, **fields}
        fp = f"World/factions/{fid}/faction.json"
        for k, v in fields.items():
            if v in ("", [], {}, None):
                continue
            th, en = _F[k]
            out.append({"file": fp, "key": k, "value": v, "big": False,
                        "address": {"th": f"ฝ่าย › {name} › {th}", "en": f"Factions › {name} › {en}"}})
    return out
