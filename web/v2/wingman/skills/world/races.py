"""v2 · Wingman skill world/races (แผนวิงแมนคุยได้ K3b · /เผ่า) — the races of this world and the body each one walks
with: World/races.json {"races": {<id>: {name, about, body_as, why, by}}} (web/v2/races.py reads it for every body
lookup). A race with its own body file needs no stand-in; one without gets the CLOSEST body that exists (today: human)
and a one-line why — what the stand-in body cannot do (wings, long life) is text for the world book, not a number here.
One card per race (key "races.<id>"). POSES ⑦ (10-19): `bodytraits` = what the race's body has (tail · horns · wings ·
animal_ears · fur · scales · tentacles · extra_arms · slime) — the poses read it; a person's own override is /ท่า in the NPC room.
"""
import re

from web.v2 import races as RACES

ID = "races"
ROOM = "world"
NAME = {"th": "เผ่า", "en": "races"}
GROUP = {"th": "สิ่งมีชีวิต/ค่า", "en": "Values"}
DESC = {"th": "เผ่าของโลก · ร่างกายที่แต่ละเผ่าใช้ (ไม่มีร่างตรง → ร่างที่ใกล้สุด)",
        "en": "the world's races · the body each one uses (none of its own → the closest)"}
READS = ["meta", "draft:world", "bodies", "races"]
PROMPT = "world/races.txt"
GATE = "yellow"

_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["races", "note"],
    "properties": {
        "races": {"type": "array", "maxItems": 40, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name", "body_as"],
            "properties": {"id": _S(40), "name": _S(60), "about": _S(400), "body_as": _S(40), "why": _S(300),
                           "by": {"type": "string", "enum": ["author", "wingman"]},
                           "bodytraits": {"type": "array", "maxItems": 9, "items": {"enum": ["tail", "horns", "wings", "animal_ears",
                                                                                           "fur", "scales", "tentacles", "extra_arms", "slime"]}}}}},
        "note": _S(600),
    },
}

EXAMPLE = {"races": [
    {"id": "elf", "name": "เอลฟ์", "about": "ผู้คนอายุยืนแห่งป่าลึก หูแหลม", "body_as": "human",
     "why": "ร่างกายเหมือนมนุษย์ อายุยืนกับหูแหลมเป็นคำบรรยาย", "by": "author"}],
    "note": "เอลฟ์ใช้ร่างมนุษย์ไปก่อน ความต่างอยู่ในสมุดโลก"}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    have = {b.get("id") for b in reads.get("bodies") or [] if isinstance(b, dict)} or {"human"}
    out = []
    for r in proposal.get("races") or []:
        rid, name = slug(r.get("id")), str(r.get("name") or "").strip()
        if not rid or not name:
            continue
        body = slug(r.get("body_as"))
        if rid in have:
            body = rid                                     # it has its own body — never a stand-in
        elif body not in have:
            body = RACES.FALLBACK                          # a body that does not exist is no stand-in
        value = {"name": name, "about": str(r.get("about") or "").strip(), "body_as": body,
                 "why": str(r.get("why") or "").strip(), "by": r.get("by") if r.get("by") in ("author", "wingman") else "wingman"}
        old = ((reads.get("races") or {}).get("declared") or {}).get(rid) or {}
        bt = r.get("bodytraits") if isinstance(r.get("bodytraits"), list) else old.get("bodytraits")
        if bt:                                             # POSES ⑦ · what this race's body has (a tail, wings …) — kept when not said
            value["bodytraits"] = list(dict.fromkeys(bt))
        out.append({"file": RACES.FILE, "key": f"races.{rid}", "value": value, "big": False,
                    "address": {"th": f"เผ่า › {name} (ร่าง {body})", "en": f"Races › {name} (body {body})"}})
    return out
