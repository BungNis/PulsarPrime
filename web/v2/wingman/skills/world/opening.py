"""v2 · Wingman skill world/opening (8B · plan 7.1) — where and when the story starts, and its opening scene:
World/opening.json {place, text, when{time, date}} — the red start-gate item `start` (gate.py) and the 🟡 `start_when`.

  place   an id already on the map → only `opening.place` is written. A place the map does not have yet (a blank save:
          the map is /แผนที่'s job, B2) → this skill also writes that place's card World/places/<id>/place.json
          {id, name, parent, layer_name, about} so the red gate clears without waiting for the map skill.
  when    {time: "17:30" | a word the clock knows ("เย็น")} — read the ONE way v2_begin applies it (gate.opening_when)
          · turn 0 only (the engine's own rule) · an unreadable value is dropped here, never written (it would turn
          the gate red). ⚠️ NO date: v2 names dates from World/calendar.json `start`/`year` only (worldcal) — the
          `when.date` door 8A added moves v1's index ruler (set_story_start), which no v2 reader looks at. The start
          date is /เวลา's (world/calendar) — one place, the one the screen reads.
  text    the opening scene in the STORY's language (Meta.narration_lang), not the screen's.
Who is there at the start: `who` (W8 10-10) — the ids the scene names; ▶ (v2_begin) puts them at the opening place.
"""
import re

ID = "opening"
ROOM = "world"
NAME = {"th": "จุดเริ่มเรื่อง", "en": "opening"}
GROUP = {"th": "เริ่มเรื่อง", "en": "Start"}
DESC = {"th": "ที่ไหน · เมื่อไร · ฉากเปิด", "en": "where · when · opening scene"}
READS = ["meta", "draft:world", "draft:plot", "opening", "places", "actors", "file:World/calendar.json",
         "people", "book", "actor:pc:identity", "actor:pc:looks", "days"]     # W8 · v1's drafter saw the book + the PC + everyone
PROMPT = "world/opening.txt"
GATE = "red"

FIELDS = ("place", "text", "when", "who")
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["place", "text", "when", "note"],
    "properties": {
        "place": {"type": "object", "additionalProperties": False, "required": ["id", "new"],
                  "properties": {"id": _S(40), "new": {"type": "boolean"}, "name": _S(80),
                                 "parent": {"type": ["string", "null"], "maxLength": 40},
                                 "layer_name": _S(30), "about": _S(400)}},
        "text": _S(12000),          # 11-20 · a scene the Wingman already wrote is stored whole, however long it is
                                    # (the old 2000 cut a detailed scene with dialogue down to a summary)
        "when": {"type": "object", "additionalProperties": False, "required": ["time"],
                 "properties": {"time": _S(20)}},
        "note": _S(600),
        "who": {"type": "array", "maxItems": 8, "items": _S(40)},      # W8 · the people the scene puts with the PC
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": list(FIELDS)},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"place": {"id": "grey_horse_inn", "new": True, "name": "โรงเตี๊ยมม้าเทา", "parent": None,
                     "layer_name": "อาคาร", "about": "โรงเตี๊ยมไม้สองชั้นกลางเมือง ชั้นล่างเป็นโถงกินดื่ม ชั้นบนเป็นห้องพัก"},
           "text": "แสงแดดยามเช้าส่องผ่านหน้าต่างบานเล็กของห้องพักชั้นสอง เสียงแผงค้าในตลาดเริ่มจอแจ อารินลุกขึ้นนั่งบนเตียง "
                   "ขณะที่มาร์ธาเคาะประตูเบาๆ พร้อมถาดอาหารเช้า",
           "who": ["marta"],
           "when": {"time": "07:00"},
           "note": "ให้เรื่องเริ่มที่โรงเตี๊ยมม้าเทาตอนเจ็ดโมงเช้า ตามร่างที่ตัวเอกพักอยู่ที่นั่น",
           "conflicts": []}

ADDRESS = {
    "place": {"th": "จุดเริ่มเรื่อง › ที่ไหน", "en": "Opening › Where"},
    "text": {"th": "จุดเริ่มเรื่อง › ฉากเปิด", "en": "Opening › Opening scene"},
    "when": {"th": "จุดเริ่มเรื่อง › เมื่อไร", "en": "Opening › When"},
    "who": {"th": "จุดเริ่มเรื่อง › ใครอยู่ในฉาก", "en": "Opening › Who is there"},
}
_CARD = {"name": ("ชื่อ", "Name"), "parent": ("อยู่ใน", "Inside"), "layer_name": ("ชั้น", "Layer"),
         "about": ("คำบรรยาย", "About"), "id": ("รหัส", "Id")}


def slug(s) -> str:
    s = re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")
    return s[:40]


def _when_ok(when: dict) -> dict:
    """Keep only what gate.opening_when can read — a bad value never reaches the file."""
    from web.v2.wingman.gate import opening_when
    t = str((when or {}).get("time") or "").strip()
    return {"time": t} if t and opening_when({"when": {"time": t}})["time_min"] is not None else {}


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    known = {str(p.get("id")) for p in reads.get("places") or [] if isinstance(p, dict)}
    out = []
    pl = proposal.get("place") or {}
    pid = slug(pl.get("id"))
    if pid:
        if pid not in known:                   # not on the map → the card of the place first (a blank save)
            name = str(pl.get("name") or "").strip() or pid
            parent = slug(pl.get("parent")) or None
            fp = f"World/places/{pid}/place.json"
            card = {"id": pid, "name": name, "parent": parent if parent in known else None,
                    "layer_name": str(pl.get("layer_name") or "").strip(), "about": str(pl.get("about") or "").strip()}
            for k, v in card.items():
                if v in ("", None) and k not in ("parent",):
                    continue
                if k == "parent" and v is None:
                    continue
                th, en = _CARD[k]
                out.append({"file": fp, "key": k, "value": v, "big": False,
                            "address": {"th": f"แผนที่ › {name} › {th}", "en": f"Map › {name} › {en}"}})
        out.append({"file": "World/opening.json", "key": "place", "value": pid, "address": dict(ADDRESS["place"]),
                    "big": False})
    text = str(proposal.get("text") or "").strip()
    if text:
        out.append({"file": "World/opening.json", "key": "text", "value": text, "address": dict(ADDRESS["text"]),
                    "big": False})
    # W8 · who the scene puts with the PC — v1's ▶ ran the Auditor to place them; v2 places these ids at ▶ (v2_begin).
    # Only people the save has, never the PC; an empty list is written too (a rewrite that drops everyone clears it).
    if "who" in proposal:
        have = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)}
        who = list(dict.fromkeys(w for w in (str(x).strip().lower() for x in proposal.get("who") or []) if w in have and w != "pc"))
        out.append({"file": "World/opening.json", "key": "who", "value": who, "address": dict(ADDRESS["who"]), "big": False})
    when = _when_ok(proposal.get("when"))
    if when:
        out.append({"file": "World/opening.json", "key": "when", "value": when, "address": dict(ADDRESS["when"]),
                    "big": False})
    return out
