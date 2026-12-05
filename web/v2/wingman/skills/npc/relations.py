"""v2 · Wingman skill npc/relations (8D-D4 · /ความสัมพันธ์) — who a person knows and how they feel about them:
Actors/<who>/rel/<b>.json (rel.py 5C: axes · label · like_base — from one of relations.json's 8 labels, rel.fresh) toward
the PC or another person, and — for another NPC, unless said otherwise — the way back (Actors/<b>/rel/<who>.json, the same
label: a family is family both ways). PC → anyone is never kept (the player feels it). Family words ("แม่ของลิน") belong in
the background (❓ 8D ข้อ C ก — no family tree store). Only people who have a card."""
from ._common import who_of, addr, PC

ID = "relations"
ROOM = "npc"
NAME = {"th": "ความสัมพันธ์", "en": "relations"}
GROUP = {"th": "สังคม", "en": "Social"}
DESC = {"th": "คนที่รู้จัก · ครอบครัว · เพื่อน · ศัตรู (ไปกลับสองทาง)", "en": "who they know · family · friends · enemies (both ways)"}
READS = ["meta", "draft:npc", "actor:@:identity", "actors"]
PROMPT = "npc/relations.txt"
GATE = "white"
LABELS = ["ครอบครัว", "คู่ครอง", "เพื่อน", "เพื่อนร่วมงาน", "เจ้านาย", "ลูกน้อง", "ลูกค้า", "ศัตรู"]   # = data/npc/relations.json labels
BACK = {"เจ้านาย": "ลูกน้อง", "ลูกน้อง": "เจ้านาย"}                # the label seen from the other side
from web.v2 import rel as _REL
HEARTS = list(_REL.hearts().get("hearts") or {})                    # GROW B · the default table (a world's own rows: the play label)
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["people", "note"],
          "properties": {"people": {"type": "array", "maxItems": 12, "items": {
              "type": "object", "additionalProperties": False, "required": ["id"],
              "properties": {"id": {"type": "string", "maxLength": 40}, "label": {"type": "string", "enum": LABELS},
                             "back": {"type": "string", "enum": LABELS + ["none"]},
                             # GROW B · the heart beside the role (she is his captain AND his lover) — data/npc/hearts.json
                             "heart": {"type": "string", "enum": HEARTS + ["none"]}, "words": {"type": "string", "maxLength": 60}}}},
              "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"people": [{"id": "lin", "label": "ครอบครัว"}, {"id": "pc", "label": "ลูกค้า"}, {"id": "gerd", "label": "ศัตรู", "back": "none"}],
           "note": "ลินเป็นลูก · คุณเป็นลูกค้า · แกร์ดเป็นศัตรู (แกร์ดไม่รู้)"}


def _pair(a, b, label, ctx, name_b, heart=None, words=""):
    from web.v2 import rel as REL
    from web.v2.values import dump_num, num
    db = (ctx or {}).get("db")
    if REL.heart_row(db, label) and not heart:          # GROW B · คู่ครอง in the role list = the heart now
        heart, label = label, ""
    rec = REL.fresh(0, label or (heart if REL.labels_has(heart) else None))
    if heart and heart != "none":
        for axis, v in ((REL.heart_row(db, heart) or {}).get("base") or {}).items():
            if axis == "like":
                rec["like_base"] = max(rec["like_base"], num(v))
                rec["axes"]["like"] = max(rec["axes"]["like"], num(v))
    fp = f"Actors/{a}/rel/{b}.json"
    who = who_of(ctx)
    shown = " · ".join(x for x in (label, heart if heart and heart != "none" else "") if x)
    th = (f"รู้สึกกับ {name_b} แบบ{shown}" if a == who else f"{name_b} รู้สึกกลับแบบ{shown}")
    en = (f"feels toward {b} as {shown}" if a == who else f"{b} feels back as {shown}")
    out = [{"file": fp, "key": "axes", "value": {k: dump_num(v) for k, v in rec["axes"].items()}, "big": False,
            "address": addr(ctx, th, en)},
           {"file": fp, "key": "label", "value": label, "big": False, "address": addr(ctx, f"{th} › ป้าย", f"{en} › label")},
           {"file": fp, "key": "like_base", "value": dump_num(rec["like_base"]), "big": False,
            "address": addr(ctx, f"{th} › ความชอบตั้งต้น", f"{en} › base like")}]
    if heart:
        out.append({"file": fp, "key": "heart", "value": None if heart == "none" else
                    {"id": heart, "words": str(words or "").strip()[:60], "since_day": 0, "by": "author"}, "big": False,
                    "address": addr(ctx, f"{th} › หัวใจ", f"{en} › heart")})
    return out


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    cards = {str(a.get("id")): a for a in reads.get("actors") or [] if isinstance(a, dict)}
    if (ctx or {}).get("db") is None and not cards:      # validate(EXAMPLE) has no save
        cards = {k: {"id": k, "name": k} for k in ("lin", "gerd", PC)}
    out, seen = [], set()
    for p in proposal.get("people") or []:
        b, label = str(p.get("id") or "").strip(), p.get("label")
        heart = p.get("heart") if p.get("heart") in HEARTS + ["none"] else None
        if heart and (_REL.heart_row((ctx or {}).get("db"), heart) or {}).get("mature") and \
                ((reads.get("meta") or {}).get("mature") is not True):
            heart = None                                 # GROW B · คู่ขา · ชู้รัก exist only where the mature layer is on
        if b == who or b not in cards or b in seen or not (label in LABELS or heart):
            continue
        label = label if label in LABELS else ""
        seen.add(b)
        name_b = "คุณ" if b == PC else (cards[b].get("name") or b)
        out += _pair(who, b, label, ctx, name_b, heart, p.get("words") or "")
        back = p.get("back") or BACK.get(label, label)
        if b != PC and back != "none" and (back in LABELS or (heart and not label)):
            back = back if back in LABELS else ""
            out += _pair(b, who, back, ctx, cards[b].get("name") or b, heart, p.get("words") or "")   # a heart is both ways
    return out
