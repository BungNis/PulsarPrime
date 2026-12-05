"""v2 · Wingman skill npc/poses (10-19 POSES · /ท่า) — ONE adult's own positions (web/v2/poses.py): Actors/<who>/pose_prefs.json
`fav.<pose>` (a favourite — the Auditor reaches for it first, the prose says so) · `never.<pose>` (put in it = not willing:
the Auditor's consent becomes pressed/forced/resisted) · `traits.<trait>` (this body's own tail/wings/… over its race's —
a half-blood with no tail) · `note`. Everything is 🟢: the machine shows the Auditor the poses open to each pair, keeps the
one held, counts it (count.pose.<id> · pose.first) and gives the Narrator the arrangement. ⛔ Mature mode, adults only."""
from ._common import who_of, addr
from .intim import allowed

ID = "poses"
ROOM = "npc"
MATURE_ONLY = True
NAME = {"th": "ท่า", "en": "positions"}
GROUP = {"th": "ความสามารถ", "en": "Abilities"}
DESC = {"th": "ท่าโปรด · ท่าที่ไม่ยอม · ลักษณะร่างของตัวเอง (หาง ปีก เขา …) — โหมดผู้ใหญ่ · เครื่องเลือก/นับเอง",
        "en": "favourite positions · positions they refuse · their own body traits (tail, wings, horns …) — mature mode · the machine picks and counts"}
READS = ["meta", "actor:@:identity", "poses"]
PROMPT = "npc/poses.txt"
GATE = "white"
_IDS = {"type": "array", "maxItems": 60, "items": {"type": "string", "maxLength": 60}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"fav": _IDS, "never": _IDS,
                         "traits": {"type": "object", "additionalProperties": {"type": "boolean"}},
                         "pref_note": {"type": "string", "maxLength": 300},
                         "drop": {"type": "array", "maxItems": 60, "items": {"type": "string", "maxLength": 70}},
                         "note": {"type": "string", "maxLength": 900}}}
EXAMPLE = {"fav": ["cowgirl", "lotus"], "never": ["piledriver"], "traits": {"tail": False},
           "note": "ชอบอยู่ข้างบน · ไม่ยอมท่าพับตัว · ลูกครึ่งไม่มีหาง"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import poses as PO
    who = who_of(ctx)
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    if not who or not allowed({"meta": reads.get("meta"), "actor:@:identity": reads.get("actor:@:identity")}, db):
        return []
    fp = f"Actors/{who}/pose_prefs.json"
    ad = lambda th, en: addr(ctx, f"ท่า › {th}", f"positions › {en}")
    out, notes = [], []
    for kind, th in (("fav", "ท่าโปรด"), ("never", "ไม่ยอม")):
        for x in proposal.get(kind) or []:
            pid = PO.pose_id(x, db)
            if not pid:
                notes.append(f"🔴 ไม่มีท่า {x!r} ในคลัง (เพิ่มท่าของโลกได้ที่ห้องโลก /ท่า)")
                continue
            out.append({"file": fp, "key": f"{kind}.{pid}", "value": True, "big": False,
                        "address": ad(f"{th} {PO.spec(pid, db).get('en')}", f"{kind} {pid}")})
            notes.append(f"🟢 {th}: {PO.spec(pid, db).get('en')} ({PO.spec(pid, db).get('th')})")
    for t, v in (proposal.get("traits") or {}).items():
        if t not in PO.table()["bodytraits"]:
            notes.append(f"🔴 ลักษณะร่าง {t!r} ไม่มี — มี: {' '.join(PO.table()['bodytraits'])}")
            continue
        out.append({"file": fp, "key": f"traits.{t}", "value": bool(v), "big": False,
                    "address": ad(f"{'มี' if v else 'ไม่มี'}{PO.table()['bodytraits'][t]['th']}", f"{t} {'on' if v else 'off'}")})
    if str(proposal.get("pref_note") or "").strip():
        out.append({"file": fp, "key": "note", "value": str(proposal["pref_note"]).strip(), "big": False,
                    "address": ad("โน้ต", "note")})
    for d in proposal.get("drop") or []:
        head, _, rest = str(d).strip().partition(".")
        if head in ("fav", "never") and rest:
            pid = PO.pose_id(rest, db) or rest
            out.append({"file": fp, "key": f"{head}.{pid}", "value": None, "big": False, "address": ad(f"ลบ {head} {pid}", f"drop {head}.{pid}")})
        elif head == "traits" and rest:
            out.append({"file": fp, "key": f"traits.{rest}", "value": None, "big": False, "address": ad(f"คืนค่าเผ่า {rest}", f"drop traits.{rest}")})
        elif head == "note" and not rest:
            out.append({"file": fp, "key": "note", "value": None, "big": False, "address": ad("ลบโน้ต", "drop note")})
        else:
            notes.append(f"🔴 drop {d!r}: fav.<ท่า> · never.<ท่า> · traits.<ลักษณะ> · note")
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out
