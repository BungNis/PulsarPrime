"""v2 · Wingman skill npc/mark (MARK M3 · /ป้ายพิเศษ) — a special state for ONE person: Actors/<who>/special_marks.json
`marks.<id>` (marks.py). The brief is the author's words ("ahegao ตอนถึงถ้าอัปยศสูง" · "ตื่นตระหนกจนพูดติดอ่างตอนกลัว"):
the model writes the condition (cond.py — any registry value, and this turn's events now.*) and the words the Narrator
writes while it is on; the MACHINE checks every part before a card exists (an unknown value · the adult layer in a story
without it · no words) — dropped and said in the note, never saved half-true. It also says whether the mark would come on
at once. A mark changes no value — it is what the prose shows (🟠). Removing one: drop=[id].
A mark whose id is ahegao / peak-undone / peak-held replaces that built-in climax rung's words for this person."""
import re

from ._common import who_of, addr, slug, pick_drops, twin_of

ID = "mark"
ROOM = "npc"
NAME = {"th": "ป้ายพิเศษ", "en": "special marks"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "สถานะพิเศษเฉพาะตัว — ahegao · เลื่อนลอยหลังถึง · ตื่นตระหนกพูดติดอ่าง · คลั่งรบ … ติดเมื่อเข้าเงื่อนไข ผู้เล่าเขียนตาม",
        "en": "a state of their own — ahegao · blank after · panic stutter · berserk … on when its condition is true, the Narrator writes it"}
READS = ["meta", "draft:npc", "actor:@:identity", "actors", "vars", "special_marks", "mark_presets"]
PROMPT = "npc/mark.txt"
GATE = "yellow"
_M = {"type": "object", "required": ["id", "name", "when", "text"],
      "properties": {"id": {"type": "string", "maxLength": 40}, "name": {"type": "string", "maxLength": 60},
                     "toward": {"type": "string", "maxLength": 40}, "when": {"type": "object"},
                     "frame": {"type": "string", "maxLength": 400},      # PLANSHORT P3 · the rule the prose must hold
                     "text": {"type": "string", "maxLength": 900},       # …and the reference material it draws on
                     "last": {"type": ["string", "object"]}, "adult": {"type": "boolean"}, "again": {"type": "boolean"},
                     "cooldown": {"type": "object"},          # PLANSHORT P4 · {min: N} wait after it goes off
                     "start_off": {"type": "boolean"},
                     "finish": {"type": "boolean"},           # FB9 12-11 · coming on orders its owner (only) to finish
                     "then": {"type": "array", "maxItems": 8, "items": {"type": "object"}},   # MKUL MK3c · while on
                     "group": {"type": "string", "maxLength": 30}, "rank": {"type": "number"},   # MKUL MK4a
                     "show": {"type": "string", "enum": ["hidden", "toast"]}, "note": {"type": "string", "maxLength": 300}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["marks", "note"],
          "properties": {"marks": {"type": "array", "maxItems": 8, "items": _M},
                         "drop": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 40}},
                         # MKUL MK3g · a wish left out because the machine has no such value/effect: {want, path?, kind?}
                         "missing": {"type": "array", "maxItems": 8, "items": {"type": "object"}},
                         "note": {"type": "string", "maxLength": 900}}}
EXAMPLE = {"marks": [{"id": "panic_stutter", "name": "ตื่นตระหนกพูดติดอ่าง",
                      "frame": "กลัวจนพูดไม่เป็นประโยค ติดอ่าง ซ้ำคำ มือสั่น",
                      "when": {"v": "emo.fear", "gte": 3},
                      "text": "ประโยคขาดกลางคำ ซ้ำพยางค์แรก ลมหายใจสะดุด มือสั่นจนของในมือสั่นตาม",
                      "last": "while", "adult": False, "again": True,
                      "show": "toast"}],
           "note": "ป้ายตื่นตระหนก: ติดตลอดที่กลัวระดับ 3"}


def target(ctx) -> str:
    return who_of(ctx) if ROOM == "npc" else "pc"


def _fill(x, names):
    if isinstance(x, str):
        return re.sub(r"\{([a-z0-9_]{1,40})\}", lambda m: (names or {}).get(m.group(1), m.group(0)), x)
    if isinstance(x, list):
        return [_fill(i, names) for i in x]
    if isinstance(x, dict):
        return {k: _fill(v, names) for k, v in x.items()}
    return x


def writes(proposal: dict, ctx: dict, who: str) -> list:
    from web.v2 import marks as MK, vars as V, cond as C
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    mature = (reads.get("meta") or {}).get("mature") is True
    cards = {str(a.get("id")): a for a in reads.get("actors") or [] if isinstance(a, dict)}
    names = {a: (c.get("name") or a) for a, c in cards.items()}
    cx, save, now = None, None, 0
    if db is not None:
        from web.v2.scene import Save
        from web.v2.wingman.registry import now_of
        save, now = Save(db), now_of(db)
        cx = V.Cx(save, now)
        old = MK.defs(db, who)
    else:                                                  # validate(EXAMPLE) — no save
        old, mature = {}, True
    new, notes = {}, []
    for m in proposal.get("marks") or []:
        mid = slug(m.get("id")) or slug(m.get("name")) or f"mark_{len(old) + len(new) + 1}"
        d = {"name": str(m.get("name") or mid).strip()[:60], "when": _fill(m.get("when") or {}, names),
             "text": str(_fill(m.get("text") or "", names)).strip()[:900], "last": m.get("last") or "turn",
             "adult": bool(m.get("adult")), "again": m.get("again", True) is not False, "show": m.get("show") or "toast",
             "made": now}
        if isinstance(d["last"], dict):
            try:
                d["last"] = {"min": int(d["last"].get("min"))}
            except (TypeError, ValueError):
                pass
        if str(m.get("frame") or "").strip():              # PLANSHORT P3 · the frame the prose must hold
            d["frame"] = str(_fill(m.get("frame") or "", names)).strip()[:400]
        if isinstance(m.get("cooldown"), dict) and m["cooldown"].get("min") is not None:
            try:
                d["cooldown"] = {"min": max(0, int(m["cooldown"]["min"]))}
            except (TypeError, ValueError):
                notes.append(f"🔴 \"{d.get('name')}\": cooldown.min ต้องเป็นจำนวนนาที (ทั้งจำนวน)")
        if m.get("toward"):
            d["toward"] = str(m["toward"]).strip()
        if str(m.get("group") or "").strip():              # MKUL MK4a · one per group per turn, the highest rank
            d["group"] = slug(m["group"]) or "peak"
        if isinstance(m.get("rank"), (int, float)):
            d["rank"] = m["rank"]
        if isinstance(m.get("then"), list) and m["then"]:   # MKUL MK3c · speed/floor/cap/add/remove while it is on
            d["then"] = _fill([e for e in m["then"] if isinstance(e, dict)], names)
        if m.get("finish") is True:                      # FB9 12-11 · the turn it comes on, its owner must finish (adult only)
            d["finish"] = True
        if m.get("start_off") is True:                   # MARKSW 1.6 · off until an unlock's mark_on switches it on
            d["start_off"] = True
        if m.get("note"):
            d["note"] = str(m["note"])[:300]
        if who == "pc":
            d["note"] = (d.get("note", "") + " · PC: ร่างกายเท่านั้น").strip(" ·")
        try:                                               # MKUL MK2a · {"recipe": …} nodes → the machine's own JSON
            from web.v2 import recipes as RC
            RC.expand_def(d, who, notes)
        except Exception as e:
            notes.append(f"🔴 ไม่บันทึก \"{d.get('name')}\": สูตร — {e}")
            continue
        errs = MK.def_errors(d, mature=mature, cx=cx, who=who)
        if errs:
            notes.append(f"🔴 ไม่บันทึก \"{d['name']}\": " + " · ".join(dict.fromkeys(errs))[:400])
            continue
        d = __import__("web.v2.readcheck", fromlist=["x"]).canon_def(d)      # FB9 F2 · a certain rewrite is saved as the rewrite
        if MK.is_adult(d):
            d["adult"] = True                              # the wall is kept on the card, not only inferred
        if db is not None:                                 # LOOPWING LW8 · words that name nobody ({self} · {to} · {<id>})
            from web.v2 import persontext as PT
            d = PT.neutral(d, db, who, d.get("toward"))
            tw = twin_of(mid, d, old, proposal.get("drop"), ("when", "text")) if mid not in old else ""
            if tw:                                     # MKUL MK2c · an edit of the saved one, never a second copy
                notes.append(f"✏️ \"{d.get('name')}\": มีอยู่แล้ว [{tw}] → แก้อันเดิมแทนการสร้างซ้ำ")
                mid = tw
            mid = mid if mid in old else PT.neutral_id(mid, db, who)
            d["name"] = d.get("name") or mid              # UNLK2 U4 · a label that was only a name
        new[mid] = d
    drops, dn = pick_drops(proposal.get("drop"), old, new, "ป้าย")
    notes += dn
    kept = {k: v for k, v in old.items() if k not in drops}
    kept.update(new)
    if len(kept) > MK.MAX_PER_PERSON:                   # PLANSHORT P4 · a ceiling, said out loud when it is hit
        for mid in sorted(set(new) - set(old), reverse=True):
            if len(kept) <= MK.MAX_PER_PERSON:
                break
            notes.append(f"🔴 ไม่บันทึก \"{new[mid].get('name')}\": {who} มีป้ายถึงเพดาน {MK.MAX_PER_PERSON} อันแล้ว — "
                         "ลบอันที่ไม่ใช้ก่อน")
            new.pop(mid, None)
            kept.pop(mid, None)
    out = []
    for mid, d in new.items():
        fire = None
        if save is not None:
            cx2 = V.Cx(save, now)
            fire = C.ev(cx2, d["when"], who, d.get("toward"), {}) is True and not MK.off_now(db, who, mid) \
                and not (d.get("start_off") and (MK.switches(db, who).get(mid) or {}).get("state") != "on")
        flag = " · ⚡ ติดทันทีที่เล่นเทิร์นถัดไป" if fire else ""
        if d.get("start_off"):
            flag += " · 🔒 ปิดไว้ก่อน รอปลดล็อกเปิด (mark_on)"
        tag = "🔞" if d["adult"] else ""
        rung = " · แทนคำบรรยายในตัวของระดับนี้" if MK.rung_of(mid) else ""
        out.append({"file": f"Actors/{who}/special_marks.json", "key": f"marks.{mid}", "value": d, "big": False,
                    "address": addr(ctx, f"ป้ายพิเศษ › {d['name']} 🟠{tag}{flag}", f"mark › {mid}")})
        if d.get("then"):
            from web.v2 import effects as E
            notes.append(f"🟢 \"{d['name']}\" ตลอดที่ติด: " + " · ".join(E.words(e, save) for e in d["then"]))
        notes.append(f"🟠{tag} \"{d['name']}\" เมื่อ {C.words(d['when'], save)} · อยู่ {MK.last_th(d)}"
                     + ("" if d["again"] else " · ครั้งเดียว") + f" → ผู้เล่าเขียน: {d['text'][:120]}{rung}{flag}")
        if save is not None:                               # LOOPWING LW2 · when it really comes on · what it repeats
            try:
                from web.v2 import condsim as CS
                sm = CS.summary(save, who, d["when"], d.get("toward"), now)
                if sm.get("kind") in ("now", "count"):
                    notes.append(f"   🧪 \"{d['name']}\": {sm['text']}")
                kept = {k: v for k, v in old.items() if k not in drops}
                kept.update(new)
                for w in CS.overlaps(save, who, mid, d, kept, now):
                    notes.append(f"   ⚠️ \"{d['name']}\" {w}")
            except Exception:
                pass
    for mid in drops:
        out.append({"file": f"Actors/{who}/special_marks.json", "key": f"marks.{mid}", "value": None, "big": False,
                    "address": addr(ctx, f"ป้ายพิเศษ › ลบ {old[mid].get('name') or mid}", f"mark › drop {mid}")})
    if db is not None and proposal.get("missing"):     # MKUL MK3g · kept, so it can be told back when it becomes possible
        from web.v2.wingman import gaps as GP
        if GP.record(db, who, "mark" if "special_marks" in str(out[:1]) or ID == "mark" else "unlock", proposal["missing"]):
            notes.append("📌 จดสิ่งที่ยังทำไม่ได้ไว้แล้ว — เครื่องทำได้เมื่อไหร่ วิงแมนจะบอก")
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out


def to_writes(proposal: dict, ctx: dict) -> list:
    return writes(proposal, ctx, target(ctx))
