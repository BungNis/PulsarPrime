"""v2 · Wingman skill world/lore (แผนวิงแมนคุยได้ K3 · /สมุดโลก) — the world book: World/lore.json
{"entries": {<id>: {topic, title, text, by, core}}} (web/v2/lore.py). Everything the world IS that no machine file holds:
how magic works, history, gods, cultures, races as text, creatures, legends, notable places, odd rules.

One card per entry (key "entries.<id>"): a new entry is an add, a changed one an edit (the whole entry — title and text
belong together), a removal waits for the author (big, like every remove). An entry the author wrote by hand is
blocked_author — the Wingman never overwrites it.
`by` = whose content it is (author = the author stated it · wingman = the Wingman proposed it and the press accepted);
the src stamp of the card (who confirmed) is a separate thing.
`core` = a rule the narrator must know in EVERY scene ("magic is a law of nature") — K4 keeps those in the stable
prompt layer; the rest come up by scene.
"""
import re

from web.v2 import lore as LORE

ID = "lore"
ROOM = "world"
NAME = {"th": "สมุดโลก", "en": "world book"}
GROUP = {"th": "เรื่องของโลก", "en": "Lore"}
DESC = {"th": "เวท · ประวัติ · เทพ · วัฒนธรรม · เผ่า · สัตว์ · ตำนาน — เป็นข้อความให้ผู้เล่าอ่าน",
        "en": "magic · history · gods · culture · races · creatures · legends — text the narrator reads"}
READS = ["meta", "draft:world", "file:" + LORE.FILE]
PROMPT = "world/lore.txt"
GATE = "white"

_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["entries", "note"],
    "properties": {
        "entries": {"type": "array", "maxItems": 40, "items": {
            "type": "object", "additionalProperties": False, "required": ["op", "id"],
            "properties": {"op": {"type": "string", "enum": ["set", "delete"]},
                           "id": _S(48),
                           "topic": {"type": "string", "enum": list(LORE.TOPICS)},
                           "title": _S(120), "text": _S(2400),
                           "by": {"type": "string", "enum": ["author", "wingman"]},
                           "core": {"type": "boolean"}}}},
        "note": _S(600),
    },
}

EXAMPLE = {"entries": [
    {"op": "set", "id": "magic_law", "topic": "magic", "title": "เวทคือกฎธรรมชาติ",
     "text": "เวทมนตร์เป็นกฎธรรมชาติชั้นลึกเหมือนแรงโน้มถ่วง ทุกคนสัมผัสได้แต่ใช้ได้จริงไม่ถึงหนึ่งในร้อย ใช้เกินตัวแล้วเลือดกำเดาไหล",
     "by": "author", "core": True},
    {"op": "set", "id": "history_sundering", "topic": "history", "title": "สงครามแยกฟ้า",
     "text": "เมื่อ 300 ปีก่อน จักรวรรดิเก่าแตกเป็นสามอาณาจักรหลังสงครามแยกฟ้า ซากหอคอยยังลอยอยู่เหนือทะเลสาบ",
     "by": "wingman", "core": False}],
    "note": "เก็บกฎเวทเป็นข้อหลัก (ผู้เล่ารู้ทุกฉาก) กับประวัติสงครามแยกฟ้า"}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:48]


def to_writes(proposal: dict, ctx: dict) -> list:
    root = (ctx or {}).get("db")
    have = LORE.entries(root) if root is not None else {}
    out, taken = [], set(have)
    for e in proposal.get("entries") or []:
        if not isinstance(e, dict):
            continue
        eid = slug(e.get("id"))
        if e.get("op") == "delete":
            if eid in have:
                t = str(have[eid].get("title") or eid)
                out.append({"file": LORE.FILE, "key": f"entries.{eid}", "value": None, "big": True,
                            "address": {"th": f"สมุดโลก › {t}", "en": f"World book › {t}"}})
            continue
        title, text = str(e.get("title") or "").strip(), str(e.get("text") or "").strip()
        if not title or not text:
            continue
        topic = e.get("topic") if e.get("topic") in LORE.TOPICS else (have.get(eid, {}).get("topic") or "other")
        if not eid or (eid not in have and eid in taken):       # no ascii id (a Thai title) · two new ones on one id
            n, base = 1, eid or topic
            while f"{base}_{n}" in taken:
                n += 1
            eid = f"{base}_{n}"
        taken.add(eid)
        value = {"topic": topic, "title": title, "text": text,
                 "by": e.get("by") if e.get("by") in ("author", "wingman") else "wingman",
                 "core": bool(e.get("core"))}
        tl = LORE.topic_label(topic, "th"), LORE.topic_label(topic, "en")
        out.append({"file": LORE.FILE, "key": f"entries.{eid}", "value": value, "big": False,
                    "address": {"th": f"สมุดโลก › {tl[0]} › {title}", "en": f"World book › {tl[1]} › {title}"}})
    return out
