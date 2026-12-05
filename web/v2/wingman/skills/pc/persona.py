"""v2 · Wingman skill pc/persona (CARDSTANDARD C3 12-03 · /นิสัย) — a person's sides in WORDS (K3 · K5 · K9):
Actors/<who>/persona.json faces = {normal, close, lover, intimate, pressure}, each {traits: 2-4 catalog ids, text: the author's
own line} · normal is the one every scene reads, the others only show toward the right person (card.face) · lines = values
they never cross · goals.json short/long = what they want, in a sentence (K10 · the machine's goal rows stay /เป้าหมาย).
No numbers: the Big Five are hidden and come from the words (card.py · persona.json traits[].shift) — an old card's numbers
stay as the base. The PC gets the same card as an NPC (K2); its personality never reaches the Narrator as a decision (WALL),
it is there for a later AI-plays-the-PC mode. The NPC room runs this through _common.mirror."""
ID = "persona"
ROOM = "pc"
NAME = {"th": "นิสัย", "en": "personality"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "นิสัยหลายหน้า (ปกติ · คนสนิท · คนรัก · ตอนใกล้ชิด · ตอนถูกกดดัน) · เส้นที่ไม่ข้าม · เป้าหมายเป็นประโยค",
        "en": "personality by side (everyday · close · lover · intimate · under pressure) · lines · goals in a sentence"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:persona", "actor:pc:goals", "file:World/rules/traits.json"]
PROMPT = "pc/persona.txt"
GATE = "white"
FACES = ("normal", "close", "lover", "intimate", "pressure")
FACE_TH = {"normal": "ปกติ", "close": "กับคนสนิท", "lover": "กับคนรัก", "intimate": "ตอนใกล้ชิด", "pressure": "ตอนถูกกดดัน"}
TRAITS = ["shy", "outgoing", "hot_tempered", "calm", "greedy", "generous", "lazy", "diligent", "curious", "kind", "cowardly",
          "brave", "gossipy", "suspicious", "strict", "mischievous", "loyal", "honest"]     # = data/npc/persona.json traits
LINES = ["steal", "lie", "betray", "harm", "harm_child"]                                   # = persona.json lines.ids
_S = lambda n: {"type": "string", "maxLength": n}
_FACE = {"type": "object", "additionalProperties": False,
         "properties": {"traits": {"type": "array", "maxItems": 4, "items": _S(40)}, "text": _S(300)}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"faces": {"type": "object", "additionalProperties": False, "properties": {f: _FACE for f in FACES}},
                         "lines": {"type": "array", "maxItems": 5, "items": {"type": "string", "enum": LINES}},
                         "goal_short": _S(160), "goal_long": _S(300), "note": _S(600)}}
EXAMPLE = {"faces": {"normal": {"traits": ["suspicious", "mischievous"], "text": "พูดน้อย สังเกตทุกอย่าง พึมพำกับตัวเอง"},
                     "close": {"traits": ["curious"], "text": "ผ่อนคลายขึ้น ขี้แกล้ง ชอบแซว"},
                     "pressure": {"traits": ["hot_tempered"], "text": "จนตรอกแล้วฉวยโอกาส"}},
           "lines": ["harm_child"], "goal_short": "หาเงินซ่อมเรือให้ทันก่อนหน้ามรสุม",
           "goal_long": "อยากเป็นเจ้าของท่าเรือเล็ก ๆ ของตัวเอง", "note": "ขี้ระแวง เจ้าเล่ห์ · สนิทแล้วขี้แกล้ง · จนตรอกแล้วใจร้อน"}


def _known(reads) -> set:
    world = (reads or {}).get("file:World/rules/traits.json") or {}
    return set(TRAITS) | {t.get("id") for t in (world or {}).get("traits") or [] if isinstance(t, dict) and t.get("id")}


def _adult(card) -> bool:
    a = (card or {}).get("age")
    return not (isinstance(a, (int, float)) and not isinstance(a, bool) and a < 18)   # no age = adult (AGEDEF)


def clean_faces(proposal: dict, reads: dict) -> dict:
    """The proposal's faces, cleaned: known trait ids only (≤ 4, no repeats), text trimmed, an empty face dropped · a minor
    never gets an intimate face (the wall)."""
    known, out = _known(reads), {}
    for f in FACES:
        x = ((proposal or {}).get("faces") or {}).get(f)
        if not isinstance(x, dict):
            continue
        tr = [t for t in dict.fromkeys(str(t).strip().lower() for t in x.get("traits") or []) if t in known][:4]
        tx = str(x.get("text") or "").strip()
        if tr or tx:
            out[f] = {"traits": tr, "text": tx}
    if not _adult(reads.get("actor:pc:identity")):
        out.pop("intimate", None)
    meta = reads.get("meta")                          # เจ้านาย 12-03: mature off = the intimate side is not shown to the author
    if meta is not None and not (meta or {}).get("mature"):   # (nor written from here) — what the card already holds stays, the game still reads it
        out.pop("intimate", None)
    return out


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    a = lambda th, en: {"th": f"ตัวละครของคุณ › นิสัย › {th}", "en": f"Your character › Personality › {en}"}
    out = []
    new = clean_faces(proposal, reads)
    if new:
        old = (reads.get("actor:pc:persona") or {}).get("faces") or {}
        faces = {f: (new.get(f) or old.get(f)) for f in FACES if new.get(f) or old.get(f)}   # a face not said stays as it was
        out.append({"file": "Actors/pc/persona.json", "key": "faces", "value": faces, "big": False,
                    "address": a(" · ".join(FACE_TH[f] for f in FACES if f in new), " · ".join(f for f in FACES if f in new))})
    if "lines" in (proposal or {}):                   # [] said out loud = "crosses any line" — written; left out = not said
        lines = [l for l in dict.fromkeys(proposal.get("lines") or []) if l in LINES]
        out.append({"file": "Actors/pc/persona.json", "key": "lines", "value": lines, "big": False,
                    "address": a("เส้นที่ไม่ข้าม", "lines never crossed")})
    for k, key, th, en in (("goal_short", "short", "เป้าหมายระยะสั้น", "short-term goal"),
                           ("goal_long", "long", "เป้าหมายระยะยาว", "long-term goal")):
        v = str((proposal or {}).get(k) or "").strip()
        if v:
            out.append({"file": "Actors/pc/goals.json", "key": key, "value": v, "big": False,
                        "address": {"th": f"ตัวละครของคุณ › เป้าหมาย › {th}", "en": f"Your character › Goals › {en}"}})
    return out
