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
         "people", "book", "file:World/cosmos/pins.json", "actor:pc:identity", "actor:pc:looks", "days"]     # W8 · v1's drafter saw the book + the PC + everyone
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
        # STARTPIN 12-22 · where the opening stands in the generated galaxy (only a save whose cosmos is on)
        "address": {"type": "object", "additionalProperties": False, "required": ["at", "sys"],
                    "properties": {"at": {"type": "string", "enum": ["is", "ground", "orbit", "space"]}, "sys": {"type": "integer"},
                                   "body": _S(20), "cell": {"type": "array", "maxItems": 2, "items": {"type": "integer"}}, "t": _S(20),
                                   "secret": {"type": "boolean"}, "move": {"type": "boolean"},
                                   "diff": {"type": "array", "maxItems": 6, "items": _S(200)}}},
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


def _start_places(proposal, places) -> tuple:
    """(id of the opening place, the map with that place in it even when this proposal is what makes it)"""
    pl = proposal.get("place") or {}
    pid = slug(pl.get("id"))
    if pid and pid not in places:
        par = slug(pl.get("parent")) or None
        places = dict(places, **{pid: {"id": pid, "name": str(pl.get("name") or pid), "layer_name": pl.get("layer_name"),
                                       "parent": par if par in places else None}})
    return pid, places


def lost_who(proposal: dict, reads: dict) -> list:
    """The ids of `who` that nobody in the save, or waiting to be confirmed, carries."""
    have = {str(a.get("id")) for a in (reads or {}).get("actors") or [] if isinstance(a, dict)} | {"pc"}
    return [w for w in (str(x).strip().lower() for x in proposal.get("who") or []) if w and w not in have]


def precheck(proposal: dict, db, reads: dict, view=None) -> dict:
    """STARTPIN 12-22 · a save with a generated galaxy: the opening needs a REAL address there. Invalid -> refused with why, never guessed."""
    from web.v2 import atlas
    from web.v2.cosmos import pinaddr as PA, world as W
    v = proposal.get("address")
    lost = lost_who(proposal, reads)                        # PLOTFIX 12-26 · never dropped in silence
    if lost:
        return {"error": f"who: no person with id {', '.join(lost)} — make their cards first (npc), or ask the author to confirm the ones waiting from before, then send the opening again with "
                         "their ids, or leave them out of the scene's text too"}
    if not W.enabled(db):
        return {"error": "address: this campaign has no generated galaxy — leave address out"} if v else {}
    pid, places = _start_places(proposal, atlas.load_places(view or db))
    if not pid or (places.get(pid) or {}).get("src") == "cosmos":
        return {}
    have = W.pins(view or db)
    t = PA.target(places, pid)
    old = have.get(t) or {}
    if not v:
        return {} if old.get("sys") is not None or ((places.get(t) or {}).get("cosmos") or {}).get("sys") is not None else {
            "error": f"the campaign has a generated galaxy and the opening ({t}) has no address in it: look with Read(file=\"galaxy:\") for a system, body and free "
                     "cell that fit the lore, then send address {at, sys, body, cell, diff} with this data"}
    if old.get("at") and not v.get("move"):
        return {"error": f"{t} already has an address {old} — leave address out, or send move:true only when the author asked to move it (distances and travel times change)"}
    rows, err = PA.plan(db, pid, v, places, have)
    if err:
        return {"error": "address: " + err}
    proposal["_pins"] = rows
    return {"notes": [f"📍 {places[k].get('name') or k}: {W.pid_of_ref(r)}" + (f" {r['cell']}" if r.get("cell") else "")
                      + (" · " + " · ".join(r["diff"]) if r.get("diff") else "") for k, r in rows.items()]}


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
    for k, r in (proposal.get("_pins") or {}).items():       # STARTPIN · made by precheck only
        out.append({"file": "World/cosmos/pins.json", "key": f"pins.{k}", "value": r, "big": False,
                    "address": {"th": f"ที่อยู่ในจักรวาล › {r.get('name') or k}", "en": f"Place in the galaxy › {r.get('name') or k}"}})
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
