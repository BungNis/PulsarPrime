"""v2 · Wingman skill pc/identity (8C-C1 · /ตัวตน) — who the PC is on the card: Actors/pc/identity.json
name · sex (the BODY's — speech is separate, 5B) · age (on day 0 of the story; lifecycle derives it after) · race (an id
of this world's races — races.body gives the body) · role · alias. The name is the red start-gate item.
Decide first: a draft that gives no name gets one that fits the world (the author renames later)."""
import re

ID = "identity"
ROOM = "pc"
NAME = {"th": "ตัวตน", "en": "identity"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "ชื่อ · เพศของร่าง · อายุ · เผ่า · บทบาท", "en": "name · body sex · age · race · role"}
READS = ["meta", "draft:pc", "actor:pc:identity", "races"]
PROMPT = "pc/identity.txt"
GATE = "red"
FILE = "Actors/pc/identity.json"
SEXES = ["male", "female"]
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["name", "sex", "race", "note"],
          "properties": {"name": _S(60), "sex": {"type": "string", "enum": SEXES},
                         "age": {"type": "integer", "minimum": 0, "maximum": 100000},
                         "race": _S(40), "role": _S(120), "alias": _S(60), "short": _S(30), "called": _S(30), "note": _S(600)}}
EXAMPLE = {"name": "คาเอล", "sex": "male", "age": 24, "race": "human", "role": "ทหารรับจ้างที่เพิ่งลงจากเรือ",
           "alias": "ชายเสื้อคลุมเทา", "note": "ตั้งชื่อคาเอล ชายอายุ 24 เป็นมนุษย์ ทหารรับจ้าง"}
ADDR = {"name": ("ชื่อ", "Name"), "sex": ("เพศของร่าง", "Body sex"), "age": ("อายุ", "Age"), "race": ("เผ่า", "Race"),
        "role": ("บทบาท", "Role"), "alias": ("ชื่อที่คนแปลกหน้าเรียก", "What strangers call them"),
        "short": ("ชื่อที่ใช้ในบทบรรยาย", "Name in the prose"),
        "called": ("คำที่คนทั่วไปใช้เรียกต่อหน้า", "How people address them")}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    for k in ("name", "sex", "age", "race", "role", "alias", "short", "called"):
        v = proposal.get(k)
        if k == "race":
            v = re.sub(r"[^a-z0-9_]+", "_", str(v or "").strip().lower()).strip("_")[:40]
        elif k == "sex":
            v = v if v in SEXES else None
        elif k == "age":
            v = v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
        else:
            v = str(v or "").strip()
        if v in (None, ""):
            continue                                    # empty is "not said" — never written as empty
        th, en = ADDR[k]
        out.append({"file": FILE, "key": k, "value": v, "big": False,
                    "address": {"th": f"ตัวละครของคุณ › {th}", "en": f"Your character › {en}"}})
    return out
