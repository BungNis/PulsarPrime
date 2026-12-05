"""v2 · Wingman skill world/poses (10-19 POSES · /ท่า in the world room) — the world's own positions on top of the catalog
(web/v2/data/npc/poses.json, 255 · เปิดหมด): World/poses.json `poses.<id>` (a new one, or the catalog's id = this world's
version of it) · `off.<id>` (a pose this world does not have — เจ้านาย 10-19 "เปิดหมด … วิงแมนปิดเอง"). Every row is checked
by poses.pose_errors before a card exists. Names: en = the system's name, th = ทับศัพท์ล้วน (เจ้านาย 10-19)."""
from ..npc._common import slug

ID = "poses"
ROOM = "world"
MATURE_ONLY = True
NAME = {"th": "ท่า", "en": "positions"}
GROUP = {"th": "กฎของโลก", "en": "World rules"}
DESC = {"th": "คลังท่าของโลกนี้ — เพิ่มท่าใหม่ · แก้ท่าที่มี · ปิดท่าที่โลกนี้ไม่มี (โหมดผู้ใหญ่ · ทั้งหมดเปิดอยู่)",
        "en": "this world's positions — add one · change one · switch one off (mature mode · all open by default)"}
READS = ["meta", "poses"]
PROMPT = "world/poses.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
_FR = {"enum": ["held", "kneeling", "lying", "sitting", "standing"]}
_ROW = {"type": "object", "required": ["id", "en", "cat", "acts", "say"],
        "properties": {"id": _S(50), "en": _S(80), "th": _S(80), "cat": _S(20), "acts": {"type": "array", "maxItems": 6, "items": _S(20)},
                       "lead": {"enum": ["give", "get", "both"]}, "frame": {"type": "object", "properties": {"give": _FR, "get": _FR}},
                       "tier": {"enum": [0, 1, 2]}, "depth": {"enum": ["shallow", "mid", "deep"]},
                       "tired": {"type": "object"}, "needs": {"type": "object"},
                       "on": {"type": "array", "maxItems": 7, "items": _S(10)}, "say": _S(300),
                       "aliases": {"type": "array", "maxItems": 12, "items": _S(60)}, "next": {"type": "array", "maxItems": 6, "items": _S(50)},
                       "people": {"type": "integer", "minimum": 3, "maximum": 4}, "roles": {"type": "object"}, "mix": {"type": "array"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"poses": {"type": "array", "maxItems": 12, "items": _ROW},
                         "off": {"type": "array", "maxItems": 80, "items": _S(60)},
                         "on": {"type": "array", "maxItems": 80, "items": _S(60)},
                         "drop": {"type": "array", "maxItems": 12, "items": _S(60)},
                         "note": _S(900)}}
EXAMPLE = {"poses": [{"id": "saddle_ride", "en": "Saddle Ride", "th": "แซดเดิลไรด์", "cat": "pen", "acts": ["sex", "anal", "strap"],
                      "lead": "get", "frame": {"give": "sitting", "get": "sitting"}, "tier": 1, "depth": "deep", "on": ["none"],
                      "say": "{g} sits astride a moving horse, {r} in front in the same saddle, the gait doing the work"}],
           "off": ["piledriver"], "note": "โลกนี้ขี่ม้าเป็นหลัก · ปิดท่าตอกเสา"}
FP = "World/poses.json"


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import poses as PO
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    if db is not None and (reads.get("meta") or {}).get("mature") is not True:
        return []
    table_ids = set(PO.table()["poses"])
    mine = set(((reads.get("poses") or {}).get("world") or {}).get("poses") or {}) if db is not None else set()
    out, notes = [], []
    for r in proposal.get("poses") or []:
        pid = PO.pose_id(r.get("id")) if PO.pose_id(r.get("id")) in table_ids else slug(r.get("id") or r.get("en"))
        row = {k: v for k, v in r.items() if k != "id"}
        errs = PO.pose_errors(row)
        if errs:
            notes.append(f"🔴 ไม่บันทึก {pid}: " + " · ".join(errs)[:300])
            continue
        out.append({"file": FP, "key": f"poses.{pid}", "value": row, "big": False,
                    "address": {"th": f"โลก › ท่า › {row['en']}", "en": f"World › positions › {pid}"}})
        notes.append(f"🟢 {'แก้ท่าของคลัง' if pid in table_ids else 'ท่าใหม่ของโลก'} {row['en']} ({row.get('th') or ''}) · หมวด {row['cat']}")
    for k in proposal.get("off") or []:
        pid = PO.pose_id(k)
        if not pid:
            notes.append(f"🔴 off {k!r}: ไม่มีในคลัง")
            continue
        out.append({"file": FP, "key": f"off.{pid}", "value": True, "big": False,
                    "address": {"th": f"โลก › ท่า › ปิด {PO.spec(pid).get('en')}", "en": f"World › positions › off {pid}"}})
    for k in proposal.get("on") or []:
        pid = PO.pose_id(k) or k
        out.append({"file": FP, "key": f"off.{pid}", "value": None, "big": False,
                    "address": {"th": f"โลก › ท่า › เปิด {pid}", "en": f"World › positions › on {pid}"}})
    for k in proposal.get("drop") or []:
        if db is not None and k not in mine:
            notes.append(f"🔴 drop {k!r}: ไม่ใช่ท่าของโลกนี้ (ท่าในคลังใช้ off)")
            continue
        out.append({"file": FP, "key": f"poses.{k}", "value": None, "big": False,
                    "address": {"th": f"โลก › ท่า › ลบ {k}", "en": f"World › positions › drop {k}"}})
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out
