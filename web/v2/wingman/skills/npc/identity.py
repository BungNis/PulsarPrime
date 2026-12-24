"""v2 · Wingman skill npc/identity (8D-D1 · /ตัวตน) — who a person is on their card: Actors/<who>/identity.json
name · sex (the BODY's) · age (on day 0) · race · role · alias. With no `who` it MAKES a person: the id is the proposal's
ascii `id` (a taken one gets _2, _3 … — never someone else's card). Filling a skeleton ("รอเติม" from the PC room) is the
same call with its id. Decide first: no name in the brief → one that fits the world."""
import re

from ._common import slug, who_of

ID = "identity"
ROOM = "npc"
NAME = {"th": "ตัวตน", "en": "identity"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "สร้างคนใหม่ หรือแก้ ชื่อ · เพศของร่าง · อายุ · เผ่า · บทบาท", "en": "make a person, or set name · body sex · age · race · role"}
READS = ["meta", "draft:npc", "actor:@:identity", "actors", "races"]
PROMPT = "npc/identity.txt"
GATE = "white"
SEXES = ["male", "female"]
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["id", "name", "note"],
          "properties": {"id": {"type": "string", "pattern": "^[a-z0-9_]{1,40}$"}, "name": _S(60),
                         "sex": {"type": "string", "enum": SEXES}, "age": {"type": "integer", "minimum": 0, "maximum": 100000},
                         "race": _S(40), "role": _S(120), "alias": _S(60), "short": _S(30), "dead": _S(60), "alive": {"type": "boolean"}, "note": _S(600)}}
EXAMPLE = {"id": "marta", "name": "มาร์ธา", "sex": "female", "age": 46, "race": "human", "role": "เจ้าของโรงเตี๊ยมม้าเทา",
           "alias": "หญิงร่างท้วมหลังเคาน์เตอร์", "note": "สร้างมาร์ธา เจ้าของโรงเตี๊ยม อายุ 46"}
ADDR = {"id": ("รหัส", "Id"), "name": ("ชื่อ", "Name"), "sex": ("เพศของร่าง", "Body sex"), "age": ("อายุ", "Age"),
        "race": ("เผ่า", "Race"), "role": ("บทบาท", "Role"), "alias": ("ชื่อที่คนแปลกหน้าเรียก", "What strangers call them"),
        "short": ("ชื่อที่ใช้ในบทบรรยาย", "Name in the prose")}


def _taken(ctx) -> set:
    return {str(a.get("id")) for a in ((ctx or {}).get("reads") or {}).get("actors") or [] if isinstance(a, dict)}


def target(proposal: dict, ctx: dict) -> str:
    """The id this call writes: the selected person, else a new id from the proposal (unique among the cards)."""
    w = who_of(ctx)
    if w:
        return w
    base = slug(proposal.get("id")) or "npc"
    if base == "pc":
        base = "npc_pc"
    taken, aid, n = _taken(ctx) | {"pc"}, base, 1
    while aid in taken:
        n += 1
        aid = f"{base}_{n}"[:40]
    return aid


def to_writes(proposal: dict, ctx: dict) -> list:
    aid = target(proposal, ctx)
    new = not who_of(ctx)
    name = str(proposal.get("name") or "").strip()
    fp = f"Actors/{aid}/identity.json"
    out = []
    keys = (("id",) if new else ()) + ("name", "sex", "age", "race", "role", "alias", "short")
    for k in keys:
        v = aid if k == "id" else proposal.get(k)
        if k == "race":
            v = re.sub(r"[^a-z0-9_]+", "_", str(v or "").strip().lower()).strip("_")[:40]
        elif k == "sex":
            v = v if v in SEXES else None
        elif k == "age":
            v = v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None
        elif k != "id":
            v = str(v or "").strip()
        if v in (None, ""):
            continue
        th, en = ADDR[k]
        n = name or aid
        out.append({"file": fp, "key": k, "value": v, "big": False,
                    "address": {"th": f"NPC › {n} › {th}", "en": f"NPC › {n} › {en}"}})
    # SAVEFIX 12-23 · dead = the game's own mark (Actors/<id>/dead.json), not words in `about`: no place, no needs, no walk
    cause, n = str(proposal.get("dead") or "").strip(), name or aid
    where = {"file": f"Actors/{aid}/dead.json", "key": "", "big": False}
    if cause:
        out.append({**where, "value": {"schema": "v2.0", "t_min": 0, "cause": cause, "by": None},
                    "address": {"th": f"NPC › {n} › เสียชีวิตแล้ว", "en": f"NPC › {n} › Dead"}})
    elif proposal.get("alive") is True:
        out.append({**where, "value": None, "address": {"th": f"NPC › {n} › ยกเลิกสถานะเสียชีวิต", "en": f"NPC › {n} › Alive again"}})
    pows = proposal.get("powers")                      # WIZARD W1 12-14 · identity.json powers = the power ids the author chose
    if isinstance(pows, list):
        vals = [re.sub(r"[^a-z0-9_]+", "_", str(x).strip().lower()).strip("_")[:40] for x in pows]
        vals = [x for x in vals if x][:20]
        if vals or "powers" in proposal:
            out.append({"file": fp, "key": "powers", "value": vals or None, "big": False,
                        "address": {"th": f"NPC › {name or aid} › พร/ความสามารถ", "en": f"NPC › {name or aid} › Powers"}})
    return out if any(w["key"] == "name" for w in out) or not new else []
