"""v2 · Wingman skill npc/unlock (UNLK L7 · /ปลดล็อก) — "when this comes true, that changes" for ONE person:
Actors/<who>/unlocks.json `unlocks.<id>` (unlock.py). The brief is the author's words; the model writes the condition
(cond.py) and the effects (effects.py) as the machine's own names (reads.vars), and the MACHINE then checks every part
against the registries before a card exists: an unknown value, an effect the value cannot take, the adult layer in a
story without it, a floor above a cap, a chain that loops back — dropped and said in the note, never saved half-true.
It also reads the person's values NOW and says whether the unlock would fire at once ("ติดทันทีถ้าบันทึก").
Play makes them come true; the player never sets them (UNLK 7.3). Removing one: drop=[id]."""
import json, re

from ._common import who_of, addr, slug, pick_drops, twin_of

ID = "unlock"
ROOM = "npc"
NAME = {"th": "ปลดล็อก", "en": "unlocks"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "เมื่อถึงเงื่อนไข (ค่า · เหตุการณ์ · ที่ผู้ตรวจเห็น) แล้วอะไรเปลี่ยน — หลงรัก · ยอมรับ · แฝงตื่น …",
        "en": "when a condition comes true (values · events · what the Auditor sees), what changes — love · acceptance · a hidden side awakes …"}
READS = ["meta", "draft:npc", "actor:@:identity", "actors", "vars", "unlocks", "unlock_presets", "all_marks", "life"]   # MARKSW · whose marks · UNLK2 · where a life may move
PROMPT = "npc/unlock.txt"
GATE = "yellow"
_U = {"type": "object", "required": ["id", "name", "when", "then"],
      "properties": {"id": {"type": "string", "maxLength": 40}, "name": {"type": "string", "maxLength": 60},
                     "toward": {"type": "string", "maxLength": 40}, "when": {"type": "object"},
                     "then": {"type": "array", "minItems": 1, "maxItems": 12, "items": {"type": "object"}},
                     "undo": {"type": ["object", "null"]}, "once": {"type": "boolean"},
                     "show": {"type": "string", "enum": ["hidden", "story", "toast"]}, "note": {"type": "string", "maxLength": 300}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["unlocks", "note"],
          "properties": {"unlocks": {"type": "array", "maxItems": 8, "items": _U},
                         "drop": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 40}},
                         # MKUL MK3g · a wish left out because the machine has no such value/effect: {want, path?, kind?}
                         "missing": {"type": "array", "maxItems": 8, "items": {"type": "object"}},
                         "note": {"type": "string", "maxLength": 900}}}
EXAMPLE = {"unlocks": [{"id": "love", "name": "หลงรัก", "toward": "pc",
                        "when": {"all": [{"v": "rel.like", "gte": 75}, {"judge": "เมื่อ PC ปกป้องเธอต่อหน้าคนอื่น"}]},
                        "then": [{"kind": "set", "v": "rel.label", "value": "หลงรัก"}, {"kind": "speed", "v": "rel.like", "x": 2},
                                 {"kind": "moment", "text": "เธอรู้ตัวว่าใจตกไปแล้ว"}],
                        "undo": {"v": "count.rel.betray", "to": "pc", "gte": 1}, "once": True, "show": "toast"}],
           "note": "ปลดล็อกหลงรัก: ชอบ ≥75 + ผู้ตรวจเห็น PC ปกป้องเธอ"}


def _fill(x, name, toward, names=None):
    """{name} · {toward} · {<any person id>} → their names (the model wrote "{pc}" on the real run)."""
    if isinstance(x, str):
        x = x.replace("{name}", name).replace("{toward}", toward)
        return re.sub(r"\{([a-z0-9_]{1,40})\}", lambda m: (names or {}).get(m.group(1), m.group(0)), x)
    if isinstance(x, list):
        return [_fill(i, name, toward, names) for i in x]
    if isinstance(x, dict):
        return {k: _fill(v, name, toward, names) for k, v in x.items()}
    return x


CLOCK_LEAVES = ("clock.min", "clock.hour", "clock.part", "clock.dow", "clock.daykind")


def _slot_time_out(d: dict) -> list:
    """UNLK2 (live 10-20 L2): the model put the slot's own day and hours into `when` too ("rest day 18-20"), so the unlock
    could only ever come on inside those hours. An unlock with routine slots that carry days/hours: the clock parts of a
    top-level `when` go (the slot keeps them) — only when something else is left to make it come. → what was moved."""
    slots = [sl for e in d.get("then") or [] if isinstance(e, dict) and e.get("kind") == "routine" for sl in e.get("slots") or []]
    if not any(isinstance(sl, dict) and (sl.get("days") not in (None, "all") or "from" in sl) for sl in slots):
        return []
    w = d.get("when") or {}
    if not isinstance(w.get("all"), list):
        return []
    keep = [x for x in w["all"] if not (isinstance(x, dict) and str(x.get("v")) in CLOCK_LEAVES)]
    gone = [str(x.get("v")) for x in w["all"] if isinstance(x, dict) and str(x.get("v")) in CLOCK_LEAVES]
    if not gone or not keep:
        return []
    d["when"] = keep[0] if len(keep) == 1 else {"all": keep}
    return gone


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import unlock as UL, vars as V, cond as C, effects as E
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    mature = (reads.get("meta") or {}).get("mature") is True
    cards = {str(a.get("id")): a for a in reads.get("actors") or [] if isinstance(a, dict)}
    name = str(((reads.get("actor:@:identity") or {}).get("name")) or who)
    cx, save, now = None, None, 0
    if db is not None:
        from web.v2.scene import Save
        from web.v2.wingman.registry import now_of
        save, now = Save(db), now_of(db)
        cx = V.Cx(save, now)
        old = UL.defs(db, who)
    else:                                                  # validate(EXAMPLE) — no save
        old, mature = {}, True
    new = {}
    notes = []
    for u in proposal.get("unlocks") or []:
        uid = slug(u.get("id")) or slug(u.get("name"))
        if not uid:
            continue
        toward = str(u.get("toward") or "").strip() or None
        tname = "คุณ" if toward == "pc" else (cards.get(toward) or {}).get("name") or toward or ""
        names = {a: (c.get("name") or a) for a, c in cards.items()}
        d = {"name": str(u.get("name") or uid).strip()[:60], "when": _fill(u.get("when") or {}, name, tname, names),
             "then": _fill([e for e in u.get("then") or [] if isinstance(e, dict)], name, tname, names),
             "once": u.get("once", True) is not False, "show": u.get("show") or "hidden", "made": now}
        if toward:
            d["toward"] = toward
        if u.get("undo"):
            d["undo"] = _fill(u["undo"], name, tname, names)
        if u.get("note"):
            d["note"] = str(u["note"])[:300]
        try:                                               # MKUL MK2a · {"recipe": …} nodes → the machine's own JSON
            from web.v2 import recipes as RC
            RC.expand_def(d, who, notes)
        except Exception as e:
            notes.append(f"🔴 ไม่บันทึก \"{d.get('name')}\": สูตร — {e}")
            continue
        ids = sorted(set(old) | set(new) | {uid} | {slug(x.get("id")) for x in proposal.get("unlocks") or []})
        moved = _slot_time_out(d)
        if moved:
            notes.append(f"⚙️ \"{d['name']}\": ย้าย {' · '.join(moved)} ออกจากเงื่อนไข — วัน/เวลาอยู่ในช่องกิจวัตรแล้ว "
                         "(เงื่อนไข = ตอนที่ปลดล็อกติด ไม่ใช่ตอนที่ใช้)")
        errs = UL.def_errors(d, mature=mature, cx=cx, who=who, ids=ids) if cx is not None or db is None else []
        sib = {slug(x.get("id")) for x in proposal.get("unlocks") or []} - {uid}     # UNLK2 · a chain to a sibling of this answer
        errs = [e for e in errs if not any(e.startswith(f"unlock.{x}: ") for x in sib)]
        if toward and cx is None and db is None:
            errs = [e for e in errs if not e.startswith("toward")]
        if errs:
            notes.append(f"🔴 ไม่บันทึก \"{d['name']}\": " + " · ".join(dict.fromkeys(errs))[:400])
            continue
        d = __import__("web.v2.readcheck", fromlist=["x"]).canon_def(d)      # FB9 F2 · a certain rewrite is saved as the rewrite
        if db is not None:                                 # LOOPWING LW8 · words that name nobody ({self} · {to} · {<id>})
            from web.v2 import persontext as PT
            d = PT.neutral(d, db, who, toward)
            tw = twin_of(uid, d, old, proposal.get("drop"), ("when", "then")) if uid not in old else ""
            if tw:                                     # MKUL MK2c · an edit of the saved one, never a second copy
                notes.append(f"✏️ \"{d.get('name')}\": มีอยู่แล้ว [{tw}] → แก้อันเดิมแทนการสร้างซ้ำ")
                uid = tw
            uid = uid if uid in old else PT.neutral_id(uid, db, who)
            d["name"] = d.get("name") or uid              # UNLK2 U4 · a label that was only a name
        new[uid] = d
    drops, dn = pick_drops(proposal.get("drop"), old, new, "ปลดล็อก")
    notes += dn
    if db is not None:
        # LOOPWING (live 10-18 "หาทำ": "เปลี่ยน id … ปลดล็อก") · an unlock's fired state is kept under its id — a new id is a
        # new unlock that fires AGAIN (corrupt +15 twice). A rename (drop + the same when/then under a new id) of one that
        # has fired is refused, both halves; the machine says why.
        st = UL.state(db, who).get("u") or {}
        same = lambda a, b: json.dumps([a.get("when"), a.get("then")], sort_keys=True, ensure_ascii=False) == \
            json.dumps([b.get("when"), b.get("then")], sort_keys=True, ensure_ascii=False)
        for o in list(drops):
            rec = st.get(o) or {}
            if not (rec.get("n") or rec.get("on") or rec.get("done")):
                continue
            twin = next((k for k, d in new.items() if k not in old and same(d, old[o])), None)
            if twin:
                drops.remove(o)
                new.pop(twin)
                notes.append(f"🔴 ไม่เปลี่ยน id ของ \"{old[o].get('name') or o}\" [{o}]: ติดไปแล้ว — id ใหม่จะทำให้ติดซ้ำ (ผลลงซ้ำ) จึงคง id เดิม")
    after = {k: v for k, v in old.items() if k not in drops}
    after.update(new)
    cap = int(UL.table()["max_per_person"])               # PLANSHORT P4 · the cap the data always declared, now enforced
    if len(after) > cap:
        for k in sorted(set(new) - set(old), reverse=True):
            if len(after) <= cap:
                break
            notes.append(f"🔴 ไม่บันทึก \"{new[k].get('name')}\": {who} มีปลดล็อกถึงเพดาน {cap} อันแล้ว — "
                         "ลบอันที่ไม่ใช้ก่อน (หรือรวมสองอันเข้าด้วยกัน)")
            new.pop(k, None)
            after.pop(k, None)
    gate_marks = []                                      # MKUL MK1d · the mark a mark_on opens must start off, or nothing waits
    for uid, d in new.items():
        if UL.never_undo(d):
            notes.append(f"⚠️ \"{d['name']}\": ย้อนเมื่อ {C.words(d['undo'], save)} — ตัวนับไม่เคยลดลง ย้อนไม่มีวันเกิด "
                         "(ถ้าอยากให้ถอนได้ ใช้ค่าที่ขึ้นลงได้ หรือ count + days)")
        if db is not None:
            others = {w: UL.defs(db, w) for w in UL.owners(db)}
            others[who] = after
            for w, mid, mname in UL.mark_on_open(db, who, d, others):
                if (w, mid) not in [(x, y) for x, y, _n in gate_marks]:
                    gate_marks.append((w, mid, mname))
                    notes.append(f"🔒 ป้าย \"{mname}\" เปิดอยู่ตั้งแต่ต้น — ใส่ \"ปิดไว้ก่อน\" ให้ เพื่อให้ \"{d['name']}\" เป็นตัวเปิดจริง")
    clash = UL.conflicts(after)
    if clash:
        notes.append("⚠️ ขัดกัน: " + " · ".join(clash))
    if db is not None:                                   # MARKSW 1.10 · an unlock against a special mark — offered, never set
        mc = UL.mark_clashes(db, who, {k: v for k, v in after.items() if k in new})
        if mc:
            notes.append("⚠️ อาจขัดกับป้ายพิเศษ: " + " · ".join(mc[:4]))
    out = []
    for uid, d in new.items():
        tier = "🟡" if C.judges(d["when"]) else "🟢"
        if any(E.tier(e) == "orange" for e in d["then"]):
            tier += "🟠"
        now_fire = None
        if save is not None:
            now_fire = UL.would_fire(save, who, d, now)[0]
        flag = " · ⚡ ติดทันทีที่เล่นเทิร์นถัดไป" if now_fire else ""
        out.append({"file": f"Actors/{who}/unlocks.json", "key": f"unlocks.{uid}", "value": d, "big": False,
                    "address": addr(ctx, f"ปลดล็อก › {d['name']} {tier}{flag}", f"unlock › {uid}")})
        notes.append(f"{tier} \"{d['name']}\" เมื่อ {C.words(d['when'], save)} → " + " · ".join(E.words(e, save) for e in d["then"])
                     + (f" · ย้อนเมื่อ {C.words(d['undo'], save)}" if d.get("undo") else "") + flag)
        if save is not None:                           # LOOPWING LW2 · when it really comes on, played by the machine
            try:
                from web.v2 import condsim as CS
                sm = CS.summary(save, who, d["when"], d.get("toward"), now)
                if sm.get("kind") in ("now", "count"):
                    notes.append(f"   🧪 \"{d['name']}\": {sm['text']}")
            except Exception:
                pass
    for w, mid, mname in gate_marks:
        out.append({"file": f"Actors/{w}/special_marks.json", "key": f"marks.{mid}.start_off", "value": True, "big": False,
                    "address": addr(ctx, f"ป้ายพิเศษ › {mname} › ปิดไว้ก่อน (รอปลดล็อกเปิด)", f"mark › {mid} › start off")})
    for uid in drops:
        out.append({"file": f"Actors/{who}/unlocks.json", "key": f"unlocks.{uid}", "value": None, "big": False,
                    "address": addr(ctx, f"ปลดล็อก › ลบ {old[uid].get('name') or uid}", f"unlock › drop {uid}")})
    if db is not None and proposal.get("missing"):     # MKUL MK3g · kept, so it can be told back when it becomes possible
        from web.v2.wingman import gaps as GP
        if GP.record(db, who, "mark" if "special_marks" in str(out[:1]) or ID == "mark" else "unlock", proposal["missing"]):
            notes.append("📌 จดสิ่งที่ยังทำไม่ได้ไว้แล้ว — เครื่องทำได้เมื่อไหร่ วิงแมนจะบอก")
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out
