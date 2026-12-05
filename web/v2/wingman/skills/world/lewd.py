"""v2 · Wingman skill world/lewd (10-19 LEWD · /ลามก in the world room) — the world's own lewd acts, on top of the table's
(web/v2/data/npc/lewd.json): World/lewd_acts.json `acts.<id>` (a new act, or the table's id = this world's version of it)
· `off.<id>` (a table act this world does not have). เจ้านาย 10-19: "ทำเผื่อให้วิงแมนสามารถกำหนดเพิ่มรายการได้ด้วยเผื่อโลก
นั้นๆ". Every row is checked by lewd.act_errors before a card exists; words name nobody ({self} · {to} · {piece})."""
from ..npc._common import slug

ID = "lewd"
ROOM = "world"
MATURE_ONLY = True
NAME = {"th": "ลามก", "en": "lewd acts"}
GROUP = {"th": "กฎของโลก", "en": "World rules"}
DESC = {"th": "รายการการกระทำลามกที่ NPC ทำเองได้ในโลกนี้ — เพิ่มท่าใหม่ของโลก · แก้ท่าที่มี · ปิดท่าที่โลกนี้ไม่มี (โหมดผู้ใหญ่)",
        "en": "the lewd things NPCs may do on their own in this world — add the world's own · change one · switch one off (mature mode)"}
READS = ["meta", "places", "vars", "lewd"]
PROMPT = "world/lewd.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
_ROW = {"type": "object", "required": ["id", "th", "where"],
        "properties": {"id": _S(40), "th": _S(200), "size": {"enum": ["เล็ก", "กลาง", "ใหญ่"]}, "group": _S(30),
                       "where": {"type": "array", "maxItems": 6, "items": _S(40)},
                       "target": {"enum": ["person", "none"]},
                       "target_state": {"enum": ["any", "away", "asleep", "washing", "present", "present_room"]},
                       "at": {"enum": ["self", "target"]}, "covert": {"type": "boolean"}, "needs_bold": {"type": "boolean"},
                       "needs_taken": {"type": "boolean"}, "returns": {"type": "boolean"}, "stain": {"type": "boolean"},
                       "mins": {"type": "integer", "minimum": 1, "maximum": 240}, "w": {"type": "number", "minimum": 0, "maximum": 50},
                       "likes": {"type": "array", "maxItems": 4, "items": _S(30)},
                       "ar": {"enum": ["spark", "rise", "surge", "peak"]}, "release": {"type": "boolean"}, "sound": {"type": "boolean"},
                       "take": {"type": "object"}, "trace": {"type": "object"}, "caught": _S(300), "when": {"type": "object"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"acts": {"type": "array", "maxItems": 12, "items": _ROW},
                         "off": {"type": "array", "maxItems": 40, "items": _S(40)},
                         "on": {"type": "array", "maxItems": 40, "items": _S(40)},
                         "drop": {"type": "array", "maxItems": 12, "items": _S(40)},
                         "note": _S(900)}}
EXAMPLE = {"acts": [{"id": "steal_robe", "th": "แอบเอาชุดคลุมอาบน้ำของ{to}ไปดม", "size": "กลาง", "group": "ของใช้", "where": ["can:wash"],
                     "target": "person", "target_state": "away", "mins": 10, "w": 5, "ar": "rise",
                     "trace": {"text": "ชุดคลุมของ{to}ถูกแขวนกลับผิดตะขอ", "at": "here", "lasts_min": 720, "words": ["ชุดคลุม", "ตะขอ"]},
                     "caught": "{self}ซุกหน้ากับชุดคลุมของ{to}"}],
           "off": ["hide_cam_spot"], "note": "ชุดคลุมในโรงอาบน้ำ · โลกนี้ไม่มีการเจาะผนัง"}
FP = "World/lewd_acts.json"


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import lewd as LW
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    if db is not None and (reads.get("meta") or {}).get("mature") is not True:
        return []
    table_ids = {r["id"] for r in LW.table()["acts"]}
    world = ((reads.get("lewd") or {}).get("world") or {}) if db is not None else {}
    mine = set((world.get("acts") or {}))
    out, notes = [], []
    for r in proposal.get("acts") or []:
        aid = slug(r.get("id")) or slug(r.get("th"))
        row = {k: v for k, v in r.items() if k != "id"}
        errs = LW.act_errors(row)
        if errs:
            notes.append(f"🔴 ไม่บันทึก {aid}: " + " · ".join(errs)[:300])
            continue
        if db is not None:
            from web.v2 import persontext as PT
            row = PT.neutral(row, db, None)                # trace.text · and the act's own words below ({<id>} for a name)
            for k in ("th", "caught"):
                if isinstance(row.get(k), str):
                    row[k] = PT.neutral(row[k], db, None)
        out.append({"file": FP, "key": f"acts.{aid}", "value": row, "big": False,
                    "address": {"th": f"โลก › ลามก › {row['th'][:60]}", "en": f"World › lewd › {aid}"}})
        notes.append(f"🟢 {'แก้ท่าของตาราง' if aid in table_ids else 'ท่าใหม่ของโลก'} {aid}: ที่ {', '.join(row['where'])}"
                     + (f" · ทิ้งร่องรอย" if row.get("trace") else "") + (" · ปลดปล่อย" if row.get("release") else ""))
    for k in proposal.get("off") or []:
        if k not in table_ids:
            notes.append(f"🔴 off {k!r}: ไม่มีในตาราง (ท่าของโลกเองใช้ drop)")
            continue
        out.append({"file": FP, "key": f"off.{k}", "value": True, "big": False,
                    "address": {"th": f"โลก › ลามก › ปิด {k}", "en": f"World › lewd › off {k}"}})
    for k in proposal.get("on") or []:
        out.append({"file": FP, "key": f"off.{k}", "value": None, "big": False,
                    "address": {"th": f"โลก › ลามก › เปิด {k}", "en": f"World › lewd › on {k}"}})
    for k in proposal.get("drop") or []:
        if db is not None and k not in mine:
            notes.append(f"🔴 drop {k!r}: ไม่ใช่ท่าของโลกนี้ (ท่าของตารางใช้ off)")
            continue
        out.append({"file": FP, "key": f"acts.{k}", "value": None, "big": False,
                    "address": {"th": f"โลก › ลามก › ลบ {k}", "en": f"World › lewd › drop {k}"}})
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out
