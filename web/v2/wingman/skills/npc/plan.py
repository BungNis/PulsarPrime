"""v2 · Wingman skill npc/plan (PLANSHORT P7 · /แผน · PLANPACE 11-10 · PLANGOAL 11-10) — a SHORT action plan for one
person: what they do next, a step at a time (เข้าหา → แตะ/จูบ → ปลดเสื้อผ้า → จับ …), under one `goal` — the act the run
is really heading for (oral · sex · anal …). The machine plays the current step while the player gives no direction; the
player's own line leads when it names an act. A step waits for its own label (capped), the ladder appends the next act
towards the aim, and the aim reached closes the plan. Their own values decide whether a refusal stops it. The plan never
writes a label itself — it rides to the Auditor and the Narrator.

Reads: what is there now (the person's own plan), the map (targets/places), the item catalog, and the condition recipes
for a step's optional `need`. Writes Actors/<who>/plans.json (the author's) and, with start, plan_play.json (play state).
"""
from ._common import who_of, addr, slug, pick_drops

ID = "plan"
ROOM = "npc"
NAME = {"th": "แผนระยะสั้น", "en": "short plan"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "แผนการกระทำระยะสั้นใต้เป้าหมายหลักหนึ่งอย่าง (oral · sex · anal …) — เข้าหา · แตะ/จูบ · ปลดเสื้อผ้า · "
              "จับ · ใช้ของ … เดินเองทีละก้าวตามการตอบสนองของผู้เล่น",
        "en": "a short action plan under one aim (oral · sex · anal …) — approach, touch, undress, use an item … walked "
              "step by step as the player responds"}
READS = ["meta", "draft:npc", "actor:@:identity", "actors", "vars", "short_plan", "life"]
PROMPT = "npc/plan.txt"
GATE = "yellow"

_STEP = {"type": "object", "required": ["kind"],
         "properties": {"kind": {"type": "string", "enum": ["act", "touch", "dress", "item", "talk", "move", "hide",
                                                            "wait", "reveal", "words", "stop"]},
                        "th": {"type": "string", "maxLength": 60}, "act": {"type": "string", "maxLength": 30},
                        "parts": {"type": "array", "maxItems": 4, "items": {"type": "string", "maxLength": 20}},
                        "item": {"type": "string", "maxLength": 40}, "with": {"type": "string", "maxLength": 40},
                        "turns": {"type": "integer", "minimum": 1, "maximum": 9},
                        "max_turns": {"type": "integer", "minimum": 1, "maximum": 12},
                        "need": {"type": "object"}}}
_P = {"type": "object", "required": ["id", "title", "steps"],
      "properties": {"id": {"type": "string", "maxLength": 40}, "title": {"type": "string", "maxLength": 80},
                     "target": {"type": "string", "maxLength": 40}, "prio": {"type": "number"},
                     "start": {"type": "boolean"},
                     # PLANGOAL · the aim of the run (an act id: oral · sex · anal …). Omitted = the engine infers it
                     "goal": {"type": "string", "maxLength": 30},
                     "steps": {"type": "array", "minItems": 1, "maxItems": 12, "items": _STEP}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["plans", "note"],
          "properties": {"plans": {"type": "array", "maxItems": 4, "items": _P},
                         "drop": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 40}},
                         "missing": {"type": "array", "maxItems": 8, "items": {"type": "object"}},
                         "note": {"type": "string", "maxLength": 900}}}
EXAMPLE = {"plans": [{"id": "approach_night", "title": "เข้าหาตอนดึก", "target": "pc", "prio": 0.9, "start": False,
                      "goal": "oral",
                      "steps": [{"kind": "move", "th": "เข้าหา", "turns": 1},
                                {"kind": "talk", "th": "ชวนคุย/เกลี้ยกล่อม", "turns": 1},
                                {"kind": "touch", "th": "แตะ/กอด/จูบ", "turns": 1},
                                {"kind": "dress", "th": "ปลดเสื้อผ้า", "turns": 1},
                                {"kind": "act", "act": "breast", "parts": ["chest"], "th": "จับหน้าอก", "turns": 1},
                                {"kind": "stop", "th": "จบแผน", "turns": 1}]}],
           "note": "แผนเข้าหา 5 ก้าว + stop · เป้าหมาย oral — เครื่องเติมก้าวต่อเองตามบันได มือ→ร่างกาย→ปาก จนถึงเป้าแล้วจบ (ผู้เล่นสั่งท่าไหนก็ทำท่านั้นก่อน) · ก้าวที่ label ไม่เกิดจะรอ สูงสุด 3 เทิร์น"}


def target(ctx) -> str:
    return who_of(ctx)


def writes(proposal: dict, ctx: dict, who: str) -> list:
    from web.v2 import shortplan as SP
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    old = SP.defs(db, who) if db is not None else {}
    new, notes = {}, []
    for p in proposal.get("plans") or []:
        if not isinstance(p, dict):
            continue
        pid = slug(p.get("id")) or slug(p.get("title")) or f"plan_{len(old) + len(new) + 1}"
        steps = p.get("steps") or []
        if not isinstance(steps, list) or not steps:
            notes.append(f"🔴 ไม่บันทึก \"{p.get('title') or pid}\": ต้องมี steps อย่างน้อย 1 ก้าว")
            continue
        bad = [s for s in steps if not isinstance(s, dict) or s.get("kind") not in SP.KINDS]
        if bad:
            notes.append(f"🔴 ไม่บันทึก \"{p.get('title') or pid}\": ก้าวที่ไม่รู้จัก ({', '.join(sorted(SP.KINDS))})")
            continue
        if any(s.get("kind") == "act" and not s.get("act") for s in steps):
            notes.append(f"🔴 ไม่บันทึก \"{p.get('title') or pid}\": ก้าว act ต้องระบุ act")
            continue
        g = p.get("goal")
        g = g.get("act") if isinstance(g, dict) else g
        if g and not SP.tier_of(g):
            notes.append(f"🟡 \"{p.get('title') or pid}\": เป้าหมาย {g} ไม่ใช่ท่าในทะเบียน — เครื่องจะตั้งเป้าเอง")
            g = None
        d = {"title": str(p.get("title") or pid)[:80], "target": str(p.get("target") or "pc")[:40],
             "prio": p.get("prio") if isinstance(p.get("prio"), (int, float)) else 0.85,
             "steps": [SP.make_step(s) for s in steps]}
        if g:
            d["goal"] = {"act": str(g)[:30]}
        new[pid] = d
    drops, dn = pick_drops(proposal.get("drop"), old, new, "แผน")
    notes += dn
    kept = {k: v for k, v in old.items() if k not in drops}
    kept.update(new)
    if len(kept) > 12:
        notes.append("🔴 เกินเพดาน 12 แผนต่อคน — ลบบางอันก่อน")
        kept, new = {k: v for k, v in kept.items() if k in old or k not in new}, {}
    out = []
    for pid, d in new.items():
        words = " → ".join(SP.step_words(None, s) for s in d["steps"])
        aim = (d.get("goal") or {}).get("act") or "เครื่องตั้งให้"
        notes.append(f"🟠 \"{d['title']}\": {words} (เป้าหมาย: {aim} · ก้าวที่ label ไม่เกิดจะรอ สูงสุด 3 เทิร์น · "
                     f"เติมก้าวต่อถึงเป้าหมายเองแล้วจบ)")
        out.append({"file": f"Actors/{who}/plans.json", "key": f"plans.{pid}", "value": d, "big": False,
                    "address": addr(ctx, f"แผนระยะสั้น › {d['title']}", f"plan › {pid}")})
        if p.get("start") and db is not None:
            from web.v2.scene import Save
            from web.v2.wingman.registry import now_of
            sv, now = Save(db), now_of(db)
            # a WRITE, not an immediate side effect: the card may be refused, and then nothing has begun
            out.append({"file": f"Actors/{who}/plan_play.json", "key": "plan", "big": False,
                        "value": SP.plan_state(dict(d, pid=pid), int(now), 0, why="ผู้เขียน"),
                        "address": addr(ctx, f"แผนระยะสั้น › เริ่ม {d['title']} เดี๋ยวนี้", f"plan › start {pid}")})
            notes.append(f"▶️ จะเริ่ม \"{d['title']}\" เมื่อยืนยัน — เทิร์นถัดไปจะลงมือตามแผน")
    for pid in drops:
        out.append({"file": f"Actors/{who}/plans.json", "key": f"plans.{pid}", "value": None, "big": False,
                    "address": addr(ctx, f"แผนระยะสั้น › ลบ {old[pid].get('title') or pid}", f"plan › drop {pid}")})
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out


def to_writes(proposal: dict, ctx: dict) -> list:
    return writes(proposal, ctx, target(ctx))
