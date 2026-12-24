"""v2 LOOPWING LW3 (10-18) · the Wingman's guide — what it reads BEFORE it answers or writes.

เจ้านาย 10-18: "ควรมีชุดข้อมูลสำหรับให้วิงแมนดึงไปอ่านแล้วตอบ … สั่งแบบนี้ไปเช็คข้อมูลจากสารบัญ ถึงสกิลนี้แนะนำยังไง เขียนยังไง
ตั้งเงื่อนไขแบบไหนถึงจะเข้าข่าย". The real save showed why: "ลบป้าย" went to /ลบ (which cannot reach a mark) four times,
a voice meant for sex came on during a handjob (now.act ≠ ""), count.sex was read as intercourse.

Half of it is built here from the registries (the room's skills and how each removes · the counts in words · the act
catalog), half is data/wingman/guide.json (recipes · where each thing lives). Only the pages a caller needs are sent:
the talker and the offerer get the room's page, a skill gets the page for its own kind."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data" / "wingman" / "guide.json"
COND_SKILLS = ("mark", "unlock", "wardrobe", "plan")      # the skills that write a condition


def data() -> dict:
    try:
        return json.loads(DATA.read_text(encoding="utf-8"))
    except Exception:
        return {"homes": [], "recipes": []}


def removal_lines(room: str) -> list:
    """How each skill of this room removes something — from the skill's own schema (a `drop` field) or /ลบ's words."""
    from . import orchestrator as O
    out = []
    for sid, sk in O.room_skills(room).items():
        if O.kind_of(sk) != "write":
            continue
        props = ((O.f(sk, "SCHEMA") or {}).get("properties") or {})
        name = O._txt(O.f(sk, "NAME"), "th")
        if sid == "delete":
            out.append(f"/{name} [delete]: {O._txt(O.f(sk, 'DESC'), 'en')} — NOT a part of a card (a mark, an unlock, an outfit)")
        elif isinstance(props.get("drop"), dict) and props["drop"].get("type") == "array":
            out.append(f"/{name} [{sid}]: remove = a row for this skill, brief \"drop <id>\" (the id key, not the name)")
    return out


def counts_lines() -> list:
    """The count names an author's words land on, each with what it really counts (vars.count_th)."""
    from .. import vars as V
    names = ["sex", "sex.sex", "sex.anal", "sex.hand", "sex.oral", "sex.peak", "sex.peak.sex", "sex.fin.mouth",
             "sex.give.oral", "sex.get.oral",                                     # 10-19 PCACT · who gave / got it
             "lewd", "lewd.steal_under", "lewd_caught", "lewd_found",          # 10-19 LEWD
             "pose", "pose.doggy", "pose.first", "pose_cat.pen", "sex.finish_at", "sex.finish_at.inside",   # 10-19 POSES
             "cheat", "restrain_off"]                                            # 10-25 RESTRAIN · NTR
    out = [f"count.{n} = {V.count_th(n)}" for n in names]
    # VOICEPLAY V3 · the scene's own counter (the lifetime count.* above is separate) and the mess
    out += ["now.scene_peaks = เสร็จกี่ครั้งในฉากนี้ (ฉากจบเมื่อไม่มีท่า ≥60 นาทีหรือย้ายที่ → 0; ไม่ใช่ count.sex.peak ตลอดชีวิต)",
            "now.scene_inside = ถูกหลั่งข้างในกี่รอบในฉากนี้ (ที่ยังค้างอยู่ ดู now.cum)",
            "now.mess = body | cloth | place — มีของเลอะบนตัว / เสื้อผ้า / ที่ที่อยู่ ('' = ไม่มี)"]
    return out


def acts_line() -> str:
    from .. import intim as IN
    return " · ".join(f"{k}={v.get('th')}{' (สอดใส่)' if v.get('pen') else ''}" for k, v in IN.acts().items())


def homes_lines(mature: bool = True) -> list:
    """WANT 10-25 · a home marked `adult` is told only in a mature story (unlock_test W4: no intim.* without the layer)."""
    return [f"{h['what']} → {h['home']} ({h['why']})" for h in data().get("homes") or [] if mature or not h.get("adult")]


def recipe_lines() -> list:
    out = []
    for r in data().get("recipes") or []:
        w = json.dumps(r["when"], ensure_ascii=False, separators=(",", ":")) if r.get("when") else ""
        out.append(f"«{r['ask']}» → {w + ' · ' if w else ''}{r['say']}")
    return out


def page(room: str, *, mature: bool = True, skill: str = None) -> str:
    """The guide as one block. `skill` = a skill's own page (a condition skill: recipes · counts · acts · homes) — None =
    the room's page for the talker/offerer (homes · how to remove · recipes · counts)."""
    parts = ["[GUIDE — read this before you answer or write; it is the machine's own map, follow it over your guess]"]
    if skill is None or skill in COND_SKILLS or skill in ("intim", "voice", "lewd", "poses"):
        hl = homes_lines(mature)
        if hl:
            parts.append("WHERE EACH THING LIVES (one home — never a second copy elsewhere):\n- " + "\n- ".join(hl))
    if skill is None:
        rl = removal_lines(room)
        if rl:
            parts.append("HOW TO REMOVE:\n- " + "\n- ".join(rl))
    if mature and (skill is None or skill in COND_SKILLS):
        parts.append("CONDITION RECIPES (the author's words → the condition that means exactly that):\n- " + "\n- ".join(recipe_lines()))
        parts.append("WHAT A COUNT COUNTS:\n- " + "\n- ".join(counts_lines()))
        if skill in COND_SKILLS:
            parts.append("ACTS (ids for now.give/get.<act> · count.sex.<act>): " + acts_line())
    return "\n".join(parts)
