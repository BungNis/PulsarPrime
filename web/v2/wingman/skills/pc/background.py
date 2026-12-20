"""v2 · Wingman skill pc/background (8C-C1 · /ภูมิหลัง) — the PC's past in a few sentences (identity.about — on the
narrator's card every turn) + how the PC TALKS (Actors/pc/speech.json · speech.py 5B · แผน NPC มาตรฐาน 15):
lang_gender (the speech's gender — body sex never decides it) · narr (how prose names them) · register · base{self, end,
freq} · alt + alt_share (a mixed speaker) · call (words for others). A field nobody said stays empty — the narrator is
never handed a guess about speech (15.1)."""
ID = "background"
ROOM = "pc"
NAME = {"th": "ภูมิหลัง", "en": "background"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "อดีต · นิสัยที่ใช้บรรยาย · วิธีพูด (สรรพนาม · คำลงท้าย · เรียกคนอื่น)",
        "en": "past · character in a line · how they talk (pronoun · ending · what they call others)"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:speech", "actors"]
PROMPT = "pc/background.txt"
GATE = "white"
ID_FILE, SP_FILE = "Actors/pc/identity.json", "Actors/pc/speech.json"
_S = lambda n: {"type": "string", "maxLength": n}
ABOUT_MAX = 2400
_MODE = {"type": "object", "additionalProperties": False, "required": ["self"],
         "properties": {"self": _S(20), "end": _S(20), "freq": {"type": "string", "enum": ["often", "sometimes", "never"]}}}

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["about", "note"],
          # W3 (10-10, real save): the whole about is rewritten each time and it grows — 1241/1217 chars failed at 1200 on
          # both tries and again on every re-press. Room above the target (1600, in the prompt) so a long past never fails.
          "properties": {"about": _S(ABOUT_MAX),
                         "speech": {"type": "object", "additionalProperties": False,
                                    "properties": {"lang_gender": {"type": "string", "enum": ["m", "f", "n", "mix"]},
                                                   "identity": _S(80), "narr": _S(30),
                                                   "register": {"type": "string", "enum": ["สุภาพ", "กันเอง", "หยาบ", "โบราณ"]},
                                                   "base": _MODE, "alt": _MODE,
                                                   "alt_share": {"type": "number", "minimum": 0, "maximum": 1},
                                                   "call": {"type": "object", "additionalProperties": _S(20)}}},
                         "notes": _S(600),   # CARDSTANDARD C3 · the identity group's free note (card.load · [P:] บันทึก)
                         "note": _S(600)}}
EXAMPLE = {"about": "ทหารรับจ้างจากเมืองท่าทางใต้ เสียพี่ชายในสงครามชายแดน พูดน้อย ใจเย็น ไม่ไว้ใจขุนนาง",
           "speech": {"lang_gender": "m", "narr": "เขา", "register": "สุภาพ", "base": {"self": "ผม", "end": "ครับ", "freq": "sometimes"},
                      "call": {"older": "พี่", "younger": "น้อง"}},
           "note": "ตั้งภูมิหลังทหารรับจ้าง พูดสุภาพ ใช้ผม/ครับบ้าง"}
SP_ADDR = {"lang_gender": "เพศในการพูด", "identity": "ตัวตนในการพูด", "narr": "คำที่บทบรรยายใช้เรียก", "register": "ระดับภาษา",
           "base": "สรรพนาม/คำลงท้ายหลัก", "alt": "สรรพนามแบบที่สอง", "alt_share": "สัดส่วนแบบที่สอง", "call": "คำเรียกคนอื่น",
           # WIZARD W1 12-14 · the author's own sample lines and the words they forbid — author-layer text, read by the
           # Narrator as reference (samples) and as a hard wall (banned)
           "samples": "ตัวอย่างบทพูดตามอารมณ์", "banned": "คำ/เรื่องที่ห้ามพูด"}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    about = str(proposal.get("about") or "").strip()
    if about:
        out.append({"file": ID_FILE, "key": "about", "value": about, "big": False,
                    "address": {"th": "ตัวละครของคุณ › ภูมิหลัง", "en": "Your character › Background"}})
    notes = str(proposal.get("notes") or "").strip()
    if notes:                                          # CARDSTANDARD C3 · anything about them that fits no field
        out.append({"file": ID_FILE, "key": "notes", "value": notes, "big": False,
                    "address": {"th": "ตัวละครของคุณ › บันทึกอิสระ", "en": "Your character › Notes"}})
    for k, v in (proposal.get("speech") or {}).items():
        if k not in SP_ADDR or v in (None, "", {}, []):
            continue
        if isinstance(v, dict):
            v = {a: b for a, b in v.items() if b not in (None, "")}
            if k == "call":                            # 10-14 CALL · "goda" → pc · a name nobody has → not written
                from web.v2.speech import person_key
                db = (ctx or {}).get("db")
                v = {pk: b for a, b in v.items() for pk in [person_key(db, a) if db else a] if pk}
            if not v:
                continue
        out.append({"file": SP_FILE, "key": k, "value": v, "big": False,
                    "address": {"th": f"ตัวละครของคุณ › การพูด › {SP_ADDR[k]}", "en": f"Your character › Speech › {k}"}})
    return out
