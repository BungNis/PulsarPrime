"""v2 · Wingman skill world/props (10-19 POSES ⑧ · /ของรองรับ) — the things people can lie, sit, kneel, lean or be pressed against
(web/v2/data/npc/props.json, 284): World/props.json `props.<id>` (this world's own thing, or the table's id = this world's
version — a Japanese home: the table is low, h 35) · a room's own list: World/places/<id>/props.json `props.<id>` ({} =
the table's row as it is). h is the height of the surface in cm — the machine turns it into a level against each body's
own height (a 150 cm and a 190 cm body meet the same 75 cm desk differently)."""
from ..npc._common import slug

ID = "props"
ROOM = "world"
MATURE_ONLY = True
NAME = {"th": "ของรองรับ", "en": "supports"}
GROUP = {"th": "กฎของโลก", "en": "World rules"}
DESC = {"th": "ของรองรับในฉากใกล้ชิด (เตียง โต๊ะ ผนัง …) — ความสูง · รูปทรง · สัมผัส · ของในแต่ละห้อง (โหมดผู้ใหญ่)",
        "en": "what bodies lie/lean on in intimate scenes (bed, desk, wall …) — height · shape · feel · per-room lists (mature mode)"}
READS = ["meta", "places", "props"]
PROMPT = "world/props.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
_ROW = {"type": "object", "required": ["id", "th", "h", "shape"],
        "properties": {"id": _S(50), "th": _S(60), "en": _S(60), "words": {"type": "array", "maxItems": 10, "items": _S(40)},
                       "h": {"type": "integer", "minimum": 0, "maximum": 400},
                       "shape": {"enum": ["flat", "edge", "round", "vertical", "narrow", "step", "pile", "seat_back", "hanging"]},
                       "feel": {"enum": ["soft", "firm", "hard", "rough", "cold", "wet", "springy", "warm"]},
                       "fits": {"type": "integer", "minimum": 1, "maximum": 10},
                       "steady": {"enum": ["stable", "creaks", "wobbly", "rolls", "moves"]},
                       "open": {"enum": ["indoor", "outdoor", "vehicle"]}, "say": _S(200)}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"props": {"type": "array", "maxItems": 20, "items": _ROW},
                         "rooms": {"type": "object", "additionalProperties": {"type": "array", "maxItems": 20, "items": _S(50)}},
                         "drop": {"type": "array", "maxItems": 20, "items": _S(60)},
                         "note": _S(900)}}
EXAMPLE = {"props": [{"id": "chabudai", "th": "โต๊ะญี่ปุ่น", "en": "low table", "words": ["โต๊ะเตี้ย", "chabudai"], "h": 35,
                      "shape": "flat", "feel": "hard", "fits": 1, "steady": "stable", "open": "indoor", "say": "a low wooden table, knees on the tatami"}],
           "rooms": {"kuro_ima": ["chabudai", "zabuton"]}, "note": "บ้านญี่ปุ่น โต๊ะเตี้ย"}
FP = "World/props.json"


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import poses as PO
    from web.v2.scene import Save
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    if db is not None and (reads.get("meta") or {}).get("mature") is not True:
        return []
    out, notes = [], []
    new = {}
    for r in proposal.get("props") or []:
        pid = slug(r.get("id") or r.get("en") or r.get("th"))
        row = {k: v for k, v in r.items() if k != "id"}
        errs = PO.prop_errors(row)
        if errs:
            notes.append(f"🔴 ไม่บันทึก {pid}: " + " · ".join(errs)[:300])
            continue
        new[pid] = row
        out.append({"file": FP, "key": f"props.{pid}", "value": row, "big": False,
                    "address": {"th": f"โลก › ของ › {row['th']} ({row['h']} ซม.)", "en": f"World › supports › {pid}"}})
        notes.append(f"🟢 {row['th']} สูง {row['h']} ซม. ({row['shape']})")
    known = set(PO.all_props(db)) | set(new)
    sv = Save(db) if db is not None else None
    for place, ids in (proposal.get("rooms") or {}).items():
        if sv is not None and place not in sv.places:
            notes.append(f"🔴 ห้อง {place!r} ไม่มีในแผนที่")
            continue
        rel = PO.room_rel(sv, place) if sv is not None else f"World/places/{place}/props.json"
        for k in ids:
            k = slug(k)
            if k not in known:
                notes.append(f"🔴 ไม่มีของ {k!r} — เพิ่มใน props ก่อน")
                continue
            out.append({"file": rel, "key": f"props.{k}", "value": {}, "big": False,
                        "address": {"th": f"ห้อง {place} › มี {k}", "en": f"room {place} › has {k}"}})
    for k in proposal.get("drop") or []:
        out.append({"file": FP, "key": f"props.{slug(k)}", "value": None, "big": False,
                    "address": {"th": f"โลก › ของ › ลบ {k}", "en": f"World › supports › drop {k}"}})
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out
