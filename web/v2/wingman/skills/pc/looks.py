"""v2 · Wingman skill pc/looks (8C-C1 · /รูปพรรณ) — how the PC looks: Actors/pc/looks.json (looks.py · แผนรูปพรรณ):
height_cm · skin · hair{color, cm, texture, style} · eyes{l, r: {color}} · face · beard · signature (1-3, ranked) · note.
A measured value stays a number (looks.py turns it into the race's word); texture is a word of the race's own ladder.
10-13 HEFT: build · muscle — the frame as one word each (heft.json): the starting point of the body's fat/muscle meters
(heft.level), from which the machine counts weight and strength. NOT here: clothes (worn items — /ของติดตัว), scars (marks — /ร่างกาย)."""
ID = "looks"
ROOM = "pc"
NAME = {"th": "รูปพรรณ", "en": "looks"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "ส่วนสูง · รูปร่าง · กล้าม · ผิว · ผม · ตา · หน้า · จุดเด่น 1-3",
        "en": "height · build · muscle · skin · hair · eyes · face · 1-3 signature marks"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:looks"]
PROMPT = "pc/looks.txt"
GATE = "yellow"
FILE = "Actors/pc/looks.json"
TEXTURES = ["ตรง", "สลวย", "หยักศก", "หยิก", "หยิกฟู", "ยุ่ง"]     # = data/races/human/looks.json hair_texture
_S = lambda n: {"type": "string", "maxLength": n}
BUILDS = ["ผอมแห้ง", "ผอม", "สมส่วน", "ท้วม", "อ้วน"]            # = data/core/heft.json build_words
MUSCLES = ["กล้ามลีบ", "ไร้กล้าม", "ปกติ", "มีกล้าม", "กำยำ"]     # = muscle_words

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"height_cm": {"type": "integer", "minimum": 30, "maximum": 400}, "skin": _S(60),
                         "hair": {"type": "object", "additionalProperties": False,
                                  "properties": {"color": _S(40), "cm": {"type": "integer", "minimum": 0, "maximum": 300},
                                                 "texture": {"type": "string", "enum": TEXTURES}, "style": _S(60)}},
                         "eyes": {"type": "object", "additionalProperties": False,
                                  "properties": {"l": _S(40), "r": _S(40)}},
                         "face": _S(160),
                         # 8F real model: beard sent as {color, style} like hair (and the JSON broke around it) — taken, folded
                         "beard": {"type": ["string", "object"], "maxLength": 80,
                                   "properties": {"color": _S(40), "style": _S(60)}},
                         "signature": {"type": "array", "minItems": 1, "maxItems": 3, "items": _S(60)},
                         "build": {"type": "string", "enum": BUILDS}, "muscle": {"type": "string", "enum": MUSCLES},
                         "note": _S(600)}}
EXAMPLE = {"height_cm": 181, "skin": "ขาวกร้านแดด", "hair": {"color": "น้ำตาลเข้ม", "cm": 22, "texture": "ตรง", "style": "มัดต่ำ"},
           "eyes": {"l": "เทา", "r": "เทา"}, "face": "กรามคม แผลเป็นจางที่คิ้วซ้าย", "signature": ["ตาสีเทา", "ตัวสูงผอมแต่แข็งแรง"],
           "note": "สูง 181 ผมน้ำตาลเข้มยาวประบ่า ตาสีเทา"}
ADDR = {"height_cm": ("ส่วนสูง", "Height"), "skin": ("ผิว", "Skin"), "hair": ("ผม", "Hair"), "eyes": ("ตา", "Eyes"),
        "face": ("หน้า", "Face"), "beard": ("หนวดเครา", "Beard"), "signature": ("จุดเด่น", "Signature"),
        "build": ("รูปร่าง", "Build"), "muscle": ("กล้าม", "Muscle")}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    for k in ("height_cm", "skin", "hair", "eyes", "face", "beard", "signature", "build", "muscle"):
        v = proposal.get(k)
        if k == "hair" and isinstance(v, dict):
            v = {x: v[x] for x in ("color", "cm", "texture", "style") if v.get(x) not in (None, "")}
        elif k == "eyes" and isinstance(v, dict):
            v = {s: {"color": str(v[s]).strip()} for s in ("l", "r") if str(v.get(s) or "").strip()}
        elif k == "beard" and isinstance(v, dict):
            v = " ".join(str(v.get(x) or "").strip() for x in ("color", "style") if str(v.get(x) or "").strip())
        elif k == "signature":
            v = [str(x).strip() for x in v or [] if str(x).strip()][:3]
        elif isinstance(v, str):
            v = v.strip()
        if v in (None, "", [], {}):
            continue
        th, en = ADDR[k]
        out.append({"file": FILE, "key": k, "value": v, "big": False,
                    "address": {"th": f"ตัวละครของคุณ › รูปพรรณ › {th}", "en": f"Your character › Looks › {en}"}})
    return out
