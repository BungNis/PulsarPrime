"""v2 · Wingman skill npc/wardrobe (10-18 WARDROBE · /ชุด) — the clothes of ONE person, by where and when they are:
Actors/<who>/wardrobe.json `looks.<id>` (wardrobe.py). The brief is the author's words ("อยู่บ้านหน้าร้อนใส่เสื้อกล้ามบาง ๆ
ไม่ใส่บรา · ลงนาใส่ชุดทำงาน · เข้าเมืองใส่ยีนส์"): the model writes each look's words (🟠 — the Narrator shows them) and the
condition the MACHINE picks it by (🟢 — at.home · within.<place> · outdoor · season · doing · clock.hour …, cond.py);
the machine checks every condition before a card exists, keeps one start look, and says which look would be on now.
Found on the real save 'หาทำ' (10-18): with no such skill the clothes the Wingman wrote were dropped at the press."""
from ._common import who_of, addr, slug, pick_drops, twin_of

ID = "wardrobe"
ROOM = "npc"
NAME = {"th": "ชุด", "en": "wardrobe"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "ตู้เสื้อผ้า — ชุดตามสถานที่/เวลา/ฤดู (อยู่บ้าน · ทำงาน · ออกข้างนอก · ชุดนอน) · ชุดตอนเริ่มเรื่อง · เครื่องเลือกชุดเองตอนเล่น ผู้เล่าบรรยายตาม",
        "en": "wardrobe — outfits by place/time/season (home · work · out · night) · the opening outfit · the machine picks one in play, the Narrator describes it"}
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:looks", "places", "vars", "wardrobe"]
PROMPT = "npc/wardrobe.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
_L = {"type": "object", "required": ["id", "name", "text"],
      "properties": {"id": _S(40), "name": _S(60), "text": _S(400), "when": {"type": "object"},
                     "start": {"type": "boolean"}, "rank": {"type": "integer", "minimum": 0, "maximum": 99},
                     "slots": {"type": "object"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["looks", "note"],
          "properties": {"looks": {"type": "array", "maxItems": 8, "items": _L},
                         "drop": {"type": "array", "maxItems": 8, "items": _S(40)},
                         "note": _S(900)}}
EXAMPLE = {"looks": [{"id": "work", "name": "ชุดทำงาน", "text": "เสื้อเชิ้ตแขนยาวพับแขน กางเกงผ้าเนื้อหนา ผ้ากันเปื้อนหนัง รองเท้าบูท",
                      "when": {"v": "doing", "eq": "work"}, "rank": 10},
                     {"id": "home", "name": "อยู่บ้าน", "text": "เสื้อยืดหลวม ๆ กางเกงผ้าฝ้ายขายาว เท้าเปล่า",
                      "when": {"v": "at.home", "eq": True}, "start": True, "slots": {"feet": "none"}}],
           "note": "ทำงานใส่ชุดทำงาน · อยู่บ้านใส่สบาย ๆ"}
SLOT_TH = {"head": "หมวก", "top": "เสื้อ", "top_under": "ชั้นในบน", "bottom": "กางเกง/กระโปรง", "bottom_under": "ชั้นในล่าง", "feet": "รองเท้า"}


def writes(proposal: dict, ctx: dict, who: str, address) -> list:
    from web.v2 import wardrobe as WD, vars as V, cond as C, dress as DR
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    mature = (reads.get("meta") or {}).get("mature") is True
    cx, save, now = None, None, 0
    if db is not None:
        from web.v2.scene import Save
        from web.v2.wingman.registry import now_of
        save, now = Save(db), now_of(db)
        cx = V.Cx(save, now)
        old = WD.defs(db, who)
    else:                                                  # validate(EXAMPLE) — no save
        old, mature = {}, True
    new, notes = {}, []
    for lk in proposal.get("looks") or []:
        lid = slug(lk.get("id")) or slug(lk.get("name")) or f"look_{len(old) + len(new) + 1}"
        d = {"name": str(lk.get("name") or lid).strip()[:WD.NAME_MAX], "text": str(lk.get("text") or "").strip()[:WD.TEXT_MAX],
             "when": lk.get("when") or {}, "start": lk.get("start") is True}
        if isinstance(lk.get("rank"), int):
            d["rank"] = lk["rank"]
        sl = {k: v for k, v in (lk.get("slots") or {}).items() if k in DR.SLOTS and v in ("worn", "none")}
        if sl:
            d["slots"] = sl
        try:                                               # MKUL MK2a · {"recipe": …} nodes → the machine's own JSON
            from web.v2 import recipes as RC
            RC.expand_def(d, who, notes)
        except Exception as e:
            notes.append(f"🔴 ไม่บันทึก \"{d.get('name')}\": สูตร — {e}")
            continue
        errs = WD.def_errors(d, mature=mature, cx=cx, who=who)
        if errs:
            notes.append(f"🔴 ไม่บันทึก \"{d['name']}\": " + " · ".join(dict.fromkeys(errs))[:400])
            continue
        d = __import__("web.v2.readcheck", fromlist=["x"]).canon_def(d)      # FB9 F2 · a certain rewrite is saved as the rewrite
        if db is not None:                                 # LOOPWING LW8 · words that name nobody ({self} · {<id>})
            from web.v2 import persontext as PT
            d = PT.neutral(d, db, who)
            tw = twin_of(lid, d, old, proposal.get("drop"), ("when", "text")) if lid not in old else ""
            if tw:                                     # MKUL MK2c · an edit of the saved one, never a second copy
                notes.append(f"✏️ \"{d.get('name')}\": มีอยู่แล้ว [{tw}] → แก้อันเดิมแทนการสร้างซ้ำ")
                lid = tw
            lid = lid if lid in old else PT.neutral_id(lid, db, who)
            d["name"] = d.get("name") or lid              # UNLK2 U4 · a label that was only a name
        new[lid] = d
    if sum(1 for d in new.values() if d["start"]) > 1:     # one opening outfit — the first one named keeps it
        first = next(k for k, d in new.items() if d["start"])
        for k, d in new.items():
            d["start"] = k == first
    drops, dn = pick_drops(proposal.get("drop"), old, new, "ชุด")
    notes += dn
    out = []
    fp = f"Actors/{who}/wardrobe.json"
    if any(d["start"] for d in new.values()):              # a new opening outfit takes the pin from an old one
        for k, d in old.items():
            if d.get("start") and k not in new and k not in drops:
                out.append({"file": fp, "key": f"looks.{k}.start", "value": False, "big": False,
                            "address": address(f"ชุด › {d.get('name') or k} › เลิกเป็นชุดเริ่มเรื่อง", f"wardrobe › {k} › start off")})
    for lid, d in new.items():
        bits = []
        if d["when"]:
            bits.append(f"🟢 เครื่องเลือกเมื่อ {C.words(d['when'], save)}")
        else:
            bits.append("🟢 ชุดประจำ (ไม่มีเงื่อนไข — ใส่เมื่อไม่มีชุดอื่นเข้า)")
        if d["start"]:
            bits.append("📌 ใส่ตอนเริ่มเรื่อง")
        if d.get("slots"):
            bits.append("ชิ้น: " + " · ".join(f"{SLOT_TH[k]} {'มี' if v == 'worn' else 'ไม่มี'}" for k, v in d["slots"].items()))
        out.append({"file": fp, "key": f"looks.{lid}", "value": d, "big": False,
                    "address": address(f"ชุด › {d['name']} 🟠{' 📌' if d['start'] else ''}", f"wardrobe › {lid}")})
        notes.append(f"👕 \"{d['name']}\" · " + " · ".join(bits) + f" → ผู้เล่าบรรยาย: {d['text'][:120]}")
    for lid in drops:
        out.append({"file": fp, "key": f"looks.{lid}", "value": None, "big": False,
                    "address": address(f"ชุด › ลบ {old[lid].get('name') or lid}", f"wardrobe › drop {lid}")})
    if save is not None and new:                           # which look the machine would put on now, with these saved
        allx = {k: v for k, v in old.items() if k not in drops}
        allx.update(new)
        tried = WD.order(allx)
        pick = next((k for k in tried if allx[k].get("start")), None) if not DR.load(db, who).get("look") else None
        pick = pick or next((k for k in tried if not allx[k].get("when") or C.ev(cx, allx[k]["when"], who, None, {}) is True), None)
        if pick:
            notes.append(f"⚡ ตอนนี้เครื่องจะให้ใส่: \"{allx[pick].get('name') or pick}\"")
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out


def to_writes(proposal: dict, ctx: dict) -> list:
    return writes(proposal, ctx, who_of(ctx), lambda th, en: addr(ctx, th, en))
