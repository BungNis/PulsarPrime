"""v2 · Wingman skill pc/relations (8C-C4 · /ความสัมพันธ์) — the people the PC already has: family · friends · enemies.
Plan 10.2-2: a person who has no card yet gets a SKELETON across rooms — Actors/<id>/identity.json {id, name, sex, age,
role (what they are to the PC), about (the shared history), pending: true} = "รอเติม" for the NPC room (looks · mind ·
home come there) — and how they feel about the PC from the label (Actors/<id>/rel/pc.json axes from relations.json
labels · rel.py). A person who already has a card gets only the pair. PC → them is never kept (the player feels it).
Checked 10-09: a skeleton walks three real turns and a 3-day skip with no error (tier support, nowhere until placed)."""
import re

ID = "relations"
ROOM = "pc"
NAME = {"th": "ความสัมพันธ์", "en": "relations"}
GROUP = {"th": "ชีวิตรอบตัว", "en": "Life around them"}
DESC = {"th": "ครอบครัว · เพื่อน · ศัตรู → คนที่ยังไม่มีการ์ดได้โครงร่าง (รอเติม)", "en": "family · friends · enemies → a skeleton card for someone new"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actors", "factions"]
PROMPT = "pc/relations.txt"
GATE = "white"
LABELS = ["ครอบครัว", "คู่ครอง", "เพื่อน", "เพื่อนร่วมงาน", "เจ้านาย", "ลูกน้อง", "ลูกค้า", "ศัตรู"]   # = data/npc/relations.json labels
_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["people", "note"],
          "properties": {"people": {"type": "array", "maxItems": 12, "items": {
              "type": "object", "additionalProperties": False, "required": ["name", "label", "role"],
              "properties": {"id": _S(40), "name": _S(60), "sex": {"type": "string", "enum": ["male", "female"]},
                             "age": {"type": "integer", "minimum": 0, "maximum": 100000},
                             "label": {"type": "string", "enum": LABELS}, "role": _S(120), "history": _S(600)}}},
              "note": _S(600)}}
EXAMPLE = {"people": [{"id": "kai", "name": "ไค", "sex": "male", "age": 30, "label": "ครอบครัว", "role": "พี่ชาย",
                       "history": "หายไปในสงครามชายแดนเมื่อห้าปีก่อน"}], "note": "พี่ชายไคที่หายไป"}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import rel as REL
    from web.v2.values import dump_num
    reads = (ctx or {}).get("reads") or {}
    have = {a["id"]: a for a in reads.get("actors") or [] if isinstance(a, dict) and a.get("id") != "pc"}
    by_name = {str(a.get("name") or ""): aid for aid, a in have.items()}
    # 8D (real model, 10-09): "two people the PC knows" came back as the world's two factions (a pirate guild · the salt
    # merchants) and each became a person skeleton — a group is never a person
    facs = [f for f in reads.get("factions") or [] if isinstance(f, dict)]
    fac_ids = {str(f.get("id") or "") for f in facs}
    fac_names = [str(f.get("name") or "").strip() for f in facs if str(f.get("name") or "").strip()]
    out = []
    for p in proposal.get("people") or []:
        name = str(p.get("name") or "").strip()
        if not name or p.get("label") not in LABELS:
            continue
        if slug(p.get("id")) in fac_ids or any(name == fn or (len(name) >= 4 and name in fn) for fn in fac_names):
            continue
        aid = slug(p.get("id")) if slug(p.get("id")) in have else by_name.get(name) or slug(p.get("id"))
        if not aid or aid == "pc":
            continue
        role = str(p.get("role") or "").strip()
        a = lambda th, en: {"th": f"ความสัมพันธ์ › {name} › {th}", "en": f"Relations › {name} › {en}"}
        if aid not in have:                            # someone new → a skeleton the NPC room fills ("รอเติม")
            fp = f"Actors/{aid}/identity.json"
            card = {"id": aid, "name": name, "sex": p.get("sex"), "age": p.get("age"), "role": role,
                    "about": str(p.get("history") or "").strip(), "pending": True}
            for k, v in card.items():
                if v not in (None, ""):
                    out.append({"file": fp, "key": k, "value": v, "big": False,
                                "address": a({"id": "รหัส", "name": "ชื่อ", "sex": "เพศ", "age": "อายุ", "role": "เป็นอะไรกับคุณ",
                                              "about": "ประวัติร่วม", "pending": "รอเติมในห้อง NPC"}[k], k)})
        rec = REL.fresh(0, p["label"])
        fp = f"Actors/{aid}/rel/pc.json"
        out.append({"file": fp, "key": "axes", "value": {k: dump_num(v) for k, v in rec["axes"].items()}, "big": False,
                    "address": a(f"รู้สึกกับคุณแบบ{p['label']}", f"feels toward you as {p['label']}")})
        if REL.heart_row((ctx or {}).get("db"), p["label"]):   # GROW B · คู่ครอง is a heart now — the role slot stays empty
            out.append({"file": fp, "key": "label", "value": "", "big": False, "address": a("ป้าย", "label")})
            out.append({"file": fp, "key": "heart", "value": {"id": p["label"], "words": "", "since_day": 0, "by": "author"},
                        "big": False, "address": a("หัวใจ", "heart")})
        else:
            out.append({"file": fp, "key": "label", "value": p["label"], "big": False, "address": a("ป้าย", "label")})
        out.append({"file": fp, "key": "like_base", "value": dump_num(rec["like_base"]), "big": False, "address": a("ความชอบตั้งต้น", "base like")})
    return out
