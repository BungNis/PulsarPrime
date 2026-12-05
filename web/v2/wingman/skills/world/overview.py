"""v2 · Wingman skill world/overview (8A reference skill · contract §7) — the story's four basics in Meta.json:
narration language (+ narration_lang_set) · genre · tone · era. The template 8B copies (8B adds the campaign settings
that move here from the play screen: mature mode · calm/heated world · content bounds · …).

Decide first (plan 19): the prompt fills all four every time; a conflict is raised only when the author contradicts
themself. narration_lang takes the engine's own values (TRANSLATE_LANGS "Thai" | "English") — "" means never asked
and is the red start-gate item this skill clears.

8B (10-04) adds the campaign settings that move here from the play screen (plan 7-d · only those v2 reads):
  pace        World/rules/world.json `pace` calm|mid|hot (gate.pace) — decided every call like the four basics
  mature      Meta.mature (intim.mature)       — written ONLY on the author's explicit word; null = not mentioned.
              On = a big card (confirmed alone). The age wall intim.adult() still guards every scene — not a setting.
  (8G: `showrunner` left — v1's Showrunner never runs on a v2 save; the plot room (8E) is the story's director now)
A boolean nobody mentioned is never written: no stamp = never asked (calendar_declare lesson).
"""

ID = "overview"
ROOM = "world"
NAME = {"th": "ภาพรวม", "en": "overview"}
GROUP = {"th": "ตั้งต้น", "en": "Basics"}
DESC = {"th": "แนว · โทน · ภาษา · ยุค · โลกนิ่ง/เดือด · โหมดผู้ใหญ่", "en": "genre · tone · language · era · world pace · mature mode"}
READS = ["meta", "draft:world", "rules:world"]
PROMPT = "world/overview.txt"
GATE = "red"                                   # the story language is a red start-gate item

LANGS = ["Thai", "English"]                    # = web.app.TRANSLATE_LANGS
PACES = ["calm", "mid", "hot"]                 # = data/npc/gate.json pace
FIELDS = ("narration_lang", "genre", "tone", "era", "pace", "mature")
_WORD = {"type": "string", "maxLength": 120}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["narration_lang", "genre", "tone", "era", "pace", "mature", "note"],
    "properties": {
        "narration_lang": {"type": "string", "enum": LANGS},
        "genre": _WORD, "tone": _WORD, "era": _WORD,
        "pace": {"type": "string", "enum": PACES},
        "mature": {"type": ["boolean", "null"]},
        "note": {"type": "string", "maxLength": 600},
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": list(FIELDS)},
                "problem": {"type": "string", "maxLength": 300},
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": {"type": "string", "maxLength": 120}, "value": _WORD}}}}}},
    },
}

EXAMPLE = {"narration_lang": "Thai", "genre": "แฟนตาซีผจญภัยระดับต่ำ", "tone": "หม่นแต่มีหวัง",
           "era": "ปลายยุคกลาง ยังไม่มีดินปืน", "pace": "mid", "mature": None,
           "note": "ตั้งเป็นแฟนตาซีผจญภัย โทนหม่นแต่มีหวัง ยุคปลายกลาง เล่าเป็นภาษาไทยตามที่คุณเขียนมา",
           "conflicts": []}

ADDRESS = {
    "narration_lang": {"th": "ภาพรวม › ภาษาของเรื่อง", "en": "Overview › Story language"},
    "narration_lang_set": {"th": "ภาพรวม › ภาษาของเรื่อง (ตอบแล้ว)", "en": "Overview › Story language (answered)"},
    "genre": {"th": "ภาพรวม › แนว", "en": "Overview › Genre"},
    "tone": {"th": "ภาพรวม › โทน", "en": "Overview › Tone"},
    "era": {"th": "ภาพรวม › ยุค", "en": "Overview › Era"},
    "pace": {"th": "ภาพรวม › โลกนิ่ง/กลาง/เดือด", "en": "Overview › World pace"},
    "mature": {"th": "ภาพรวม › โหมดผู้ใหญ่", "en": "Overview › Mature mode"},
}


def _w(key, value, file="Meta.json", big=False):
    return {"file": file, "key": key, "value": value, "address": dict(ADDRESS[key]), "big": big}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    lang = proposal.get("narration_lang")
    if lang in LANGS:
        out += [_w("narration_lang", lang), _w("narration_lang_set", True)]
    for k in ("genre", "tone", "era"):
        v = str(proposal.get(k) or "").strip()
        if v:                                  # an empty answer is not "set to empty" — the field stays unasked
            out.append(_w(k, v))
    if proposal.get("pace") in PACES:
        out.append(_w("pace", proposal["pace"], file="World/rules/world.json"))
    if isinstance(proposal.get("mature"), bool):                 # null = not mentioned → nothing written
        out.append(_w("mature", proposal["mature"], big=proposal["mature"]))
    return out
