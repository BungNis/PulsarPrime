"""v2 PLANSHORT P7 (11-09) · a short action plan for an NPC — what they do next when the player's line does not tell them.

เจ้านาย: "NPC ควรมีแผนการกระทำระยะสั้นเพื่อกำหนดการกระทำต่อเนื่องโดยที่ผู้เล่นไม่ต้องสั่งตลอดเวลา … แผนระยะสั้นนี้จะขึ้นอยู่กับ
ข้อมูลตัวละคร เช่น วางยาปลุกเซ็กส์–เข้าหา–ปลดเสื้อผ้า–จับหน้าอก–จับส่วนล่าง โดยจำนวนเทิร์นขึ้นอยู่กับ PC ตอบสนองน้อยหรือมาก"

Live problem (บ้านเหง่า · the real save): a man had no way to approach the PC at all — the brain's only approach option is
`advance`, gated on a broken self-control, and everything else waits for the player's own words.

    Actors/<id>/plans.json        the author's plans (the Wingman's /แผน · or an unlock's `intent` with as:"plan")
                                  {"plans": {pid: {title, target, prio, steps: [{kind, th?, act?, parts?, item?, with?,
                                                                                   turns?, max_turns?, need?}]}}}
    Actors/<id>/plan_play.json    play's (snapshot → undo): {"plan": {pid, title, target, prio, steps, step, tries,
                                                                    at, turn, state: open|done|interrupted, why}}

A step ends when the machine SEES it on the turn's labels (an `act` the person gave · a touch · the garment off · the thing
used · arriving) or when its own `need` condition holds. PLANGOAL (11-10) — เจ้านาย: "กำหนดเป้าหมายหลักก่อนเช่น ออรัล
แล้วแตกออกมาเป็นแผนระยะสั้น … หากผู้เล่นบรรยายว่า NPC ทำแบบนู้นแบบนี้ให้เชื่อผู้เล่นก่อนแล้วปรับแผนไปตามผู้เล่น":

  · every intimate plan carries a `goal` (one act id) — the main aim of this run (oral, sex, anal …)
  · the plan is what they do when the player gives NO direction; when the player's own line names an act, the PLAYER
    leads (the Auditor reports it as `lead`), the label of the turn is theirs, and the plan adapts to it
  · PLANFREE (11-14) · the plan MOVES every turn: no label/consent gate on the first step (the NPC must not stand
    still while the player waits); evidence only lets a SECOND step fall in the same turn. A hard stop is the
    Auditor's `halt` (narration/prose only — dialogue in quotes is inert); a physical push is soft resistance
  · PLANFREE · the player's clear lead can raise, lower or change the aim (sex → oral, oral → kiss); a niche one-off
    (armpit/foot) plays without becoming the aim; a `resisted` label is soft, not a stop
  · after the author's queue the ladder appends the next act TOWARDS THE GOAL, scored from the 5-tier chain
    (hand → body → mouth → sex → anal), the pair's history (`tally`), the clothes, the joined body and the player's lead.
    It never tours the fetish acts by itself; the `joined` body outranks the plan (a withdraw step comes first)
  · the goal reached = the plan closes; a new goal opens only when the player says /เล่นต่อ while the scene is live

The machine never writes a label for it: the step rides to the Auditor as [SHORTPLAN] and to the Narrator as [DRIVE];
what the labels report is what advances it (unless a hard halt ends it first).
"""
import json
import re
from pathlib import Path

from .scene import PC, read, write

# INTENT 11-14 · the short plan is an AIM now, not a step ladder: goal/target/why + hard gates + the climax truth.
# เจ้านายเทสแล้ว: สคริปต์ก้าว "ละเอียดและบังคับเกินไป"; ถอดหมด AI มีจินตนาการแต่ "ไร้เป้าหมายจะอืด" ⇒ เก็บเป้าหมายไว้.
# True = the intent lane is on. (The TEMP NOPLAN run of 11-14 set this False; the intent build turns it back on.)
ENABLED = True


KINDS = {
    "act": {"th": "ทำท่า {act}", "needs": ("act",)},
    "touch": {"th": "แตะ/กอด/จูบเป้า", "needs": ()},
    "dress": {"th": "ถอด/เปลี่ยนเสื้อผ้า", "needs": ()},
    "item": {"th": "ใช้ของ {item}", "needs": ("item",)},
    "talk": {"th": "พูด/ขอ/เกลี้ยกล่อม", "needs": ()},
    "move": {"th": "ไปหาเป้า/พาไปที่", "needs": ()},
    "hide": {"th": "ซ่อนตัว/แอบดู", "needs": ()},
    "wait": {"th": "รอจังหวะ", "needs": ()},
    "reveal": {"th": "เปิดเผย/สารภาพ", "needs": ()},
    "words": {"th": "คำล้วน (ผู้เล่าเลือกเอง)", "needs": ()},
    "stop": {"th": "จบแผน", "needs": ()},           # PLANPACE · the author's own end mark (reached → done, no append)
}
MAX_IN_SCENE = 4                      # plans that ride to the prompt at once (cost)
DEFAULT_TURNS = 1                     # PLANPACE · least turns a step takes (1 = it is played this turn)
DEFAULT_MAX_TURNS = 1                 # kept for old plans/tests: no longer stretches a step
MAX_EXTRA = 8                         # PLANPACE · ladder steps per plan while the scene is NOT intimate
SCENE_PLANS_MAX = 3                   # PEAKCLOSE 11-14 · plans that may ride one scene before the close-out (เจ้านาย)
INTIMATE_WINDOW = 60                  # PLANPACE 11-10b · minutes since their last act for the scene to still be "live"
STEPS_PER_TURN = 2                    # PLANPACE · at most this many steps fall in one turn
WANT_PURSUE = 60                      # how much they must want them before the plan starts itself
PART_WORDS = ("hand", "mouth", "chest", "genitals", "anus", "thighs", "feet", "toy", "skin")
STOP_WORDS = ("หยุด", "ไม่เอา", "พอแล้ว", "พอเถอะ", "ออกไป", "ปล่อยฉัน")   # kept for old callers; see stop_words
_PC_WORDS = ("ผม", "ฉัน", "หนู", "เรา", "ดิฉัน", "ข้า")                 # who the narration says acts (PLANFREE pre-adapt)
_OTHER_SUBJECT = ("เขา", "เธอ", "มัน", "คุณ")                           # if these sit between the PC and the verb, it is not the PC acting
_OBSERVE = ("เห็น", "มอง", "ดู")                                        # "ผมเห็นเขาจูบ" is observation, not a lead
_PRE_ACTS = (("จูบดูด", "kiss_deep"), ("จูบ", "kiss"), ("อม", "oral"), ("ดูด", "oral"), ("เลีย", "rim"),
             ("สอด", "sex"), ("ดันเข้า", "sex"), ("ทวาร", "anal"), ("นิ้ว", "finger"), ("ชัก", "hand"),
             ("กำ", "hand"), ("หน้าอก", "breast"), ("นม", "breast"), ("ทรวง", "breast"), ("กอด", "touch"),
             ("แตะ", "touch"), ("ลูบ", "touch"), ("ถู", "grind"), ("ครูด", "grind"), ("ต้นขา", "thigh"))
ACT_SKIP = {"solo", "strap", "toy"}   # the ladder never hands itself a solo/toy act
STEP_CAP = 3                          # kept for old plans/tests; the first step no longer waits (PLANFREE 11-14)
MAX_HOLD = 2                          # PLANFREE · a plan may never sit this many turns without a visible change
STATE_VERSION = 3                     # PLANFREE · plan_play written before this = migrated on read
_QUOTED = re.compile(r'"[^"]*"|“[^”]*”|「[^」]*」')      # PLANFREE · dialogue never decides a stop
_STOP_RE = re.compile(                                  # a clear command, and ONLY a clear command (not a verb inside prose)
    r'^\s*(?:(?:ผม|ฉัน|หนู|เรา|ดิฉัน|ข้า)\s*)?(?:ขอ|บอก|สั่ง|ช่วย)?\s*'
    r'(หยุด|พอแล้ว|พอเถอะ|ไม่เอา(?:แล้ว)?|ปล่อย(?:ฉัน|ผม|หนู)?|ออกไป)'
    r'(?:นะ|ครับ|ค่ะ|คะ|เถอะ|เดี๋ยวนี้)*\s*[.!…]*\s*$')
# PLANGOAL · the 5-tier chain — เจ้านาย 11-10: "มือ-ร่างกาย-ปาก-สอดใส่-ทวาร … ทวารนี้ยากสุด". The tier of an act is read
# off the registry (`group` + `on`), never off a list of names: an act added later lands in its own group automatically.
TIER_HAND, TIER_BODY, TIER_MOUTH, TIER_SEX, TIER_ANAL = 1, 2, 3, 4, 5
TIER_TH = {TIER_HAND: "มือ", TIER_BODY: "ร่างกาย", TIER_MOUTH: "ปาก", TIER_SEX: "สอดใส่", TIER_ANAL: "ทวาร"}
GROUP_TIER = {"hand": TIER_HAND, "mouth": TIER_MOUTH, "pen": TIER_SEX}   # pen + anus → anal (read in tier_of)
JOIN_COMPAT = {                       # PLANGOAL Q14 · what the plan may ask while the bodies are still connected
    "vagina": {TIER_SEX}, "anus": {TIER_ANAL}, "mouth": {TIER_MOUTH},
}
ANAL_NEED_AR = 70                     # PLANGOAL Q12 · the arousal the target must be at for anal without a player's lead
NICHE_PARTS = {"armpit", "feet", "hair", "buttocks"}   # PLANGOAL Q6 · variants inside the body tier, never its default
PREF = ("oral", "sex", "anal", "breast", "grind", "thigh", "paizuri", "kiss_deep", "kiss",
        "rim", "sixty_nine", "hand", "finger")         # tie-break inside one tier (the goal first)
TOWN_LAYERS = {"เมือง", "หมู่บ้าน", "ย่าน", "แคว้น", "town", "village", "suburb", "city", "region"}   # not a dwelling


def _dfp(db, who):
    return Path(db) / "Actors" / who / "plans.json"


def _pfp(db, who):
    return Path(db) / "Actors" / who / "plan_play.json"


def defs(db, who) -> dict:
    try:
        return {k: v for k, v in ((read(_dfp(db, who), {}) or {}).get("plans") or {}).items() if isinstance(v, dict)}
    except Exception:
        return {}


def save_defs(db, who, plans: dict):
    write(_dfp(db, who), {"plans": plans})


def _is_auto_step(st) -> bool:
    """A row the ladder wrote itself — no author words and no author quota. PLANGOAL migration drops the trailing run of
    these that PLANPACE 11-10b appended (วัฒน์: `บ้านเหง่าๆ` step 22/23 carried 18 of them, armpit/foot included)."""
    if not isinstance(st, dict) or st.get("kind") not in ("act", "withdraw"):
        return False
    if any(st.get(k) for k in ("th", "need", "max_turns", "item", "with")):
        return False
    return int(st.get("turns") or 0) == 1


def _now_act(db, who) -> str:
    """The last act the body really played (pose_state's `now.act`) — the migration's own aim (Q18: continue where the
    scene is, not back at hand-holding)."""
    try:
        a = ((read(Path(db) / "Actors" / who / "pose_state.json", {}) or {}).get("now") or {}).get("act")
        return str(a or "") if tier_of(a) else ""
    except Exception:
        return ""


def _deepest_act(steps) -> str:
    rows = [str(s.get("act") or "") for s in steps or [] if isinstance(s, dict) and s.get("kind") == "act"]
    rows = [a for a in rows if tier_of(a)]
    return max(rows, key=tier_of) if rows else ""


def _migrate(db, who, p: dict) -> dict:
    """PLANGOAL Q8/Q18 · a plan written by PLANPACE: drop the machine's own tail, give it the aim, mark v2. Idempotent."""
    steps = list(p.get("steps") or [])
    i = len(steps)
    while i > 0 and _is_auto_step(steps[i - 1]):
        i -= 1
    dropped = len(steps) - i
    if dropped:
        p["steps"] = steps[:i]
    hot = _now_act(db, who)
    if not goal_of(p):
        g = hot or _deepest_act(p.get("steps") or [])
        if g in LADDER_SKIP:                 # a generic touch is never an aim the ladder can climb to (Q11 → oral)
            g = "oral"
        if g:
            p["goal"] = {"act": g}
    p.setdefault("done", [])
    if not p["done"] and hot:                    # Q18 · continue where the scene is: the shallower tiers are behind it
        gt = tier_of(goal_of(p))
        if gt > 1:
            p["done"] = chain_acts(gt - 1)
    p["extra"] = 0
    p["step"] = min(int(p.get("step") or 0), len(p.get("steps") or []))
    p.setdefault("progress", {"turn": int(p.get("turn") or 0), "hold": 0})
    p["v"] = STATE_VERSION
    if dropped:
        p["migrated"] = {"dropped": dropped, "goal": goal_of(p)}
    return p


def _load(db, who):
    try:
        p = (read(_pfp(db, who), {}) or {}).get("plan")
    except Exception:
        return None
    if not isinstance(p, dict) or not p:
        return None
    if int(p.get("v") or 0) < STATE_VERSION:             # PLANGOAL · migrate once, on read
        p = _migrate(db, who, dict(p))
        save_state(db, who, p)
    return p


def state(db, who):
    p = _load(db, who)
    return p if p and p.get("state") == "open" else None


def raw(db, who):
    """The stored plan whatever its state (done/interrupted too) — for the book and tests."""
    return _load(db, who)


def owners(db) -> list:
    """Everyone who has a plan file (any state) — the turn asks each one whether their plan moves."""
    if not ENABLED:                                     # TEMP 11-14 · short plan removed for the comparison run
        return []
    d = Path(db) / "Actors"
    return sorted(p.parent.name for p in d.glob("*/plan_play.json")) if d.is_dir() else []


def save_state(db, who, plan):
    write(_pfp(db, who), {"plan": plan} if plan else {})


# ── the goal and the 5-tier chain (PLANGOAL 11-10) ───────────────────────────────────────────────────
def tier_of(act) -> int:
    """1 hand · 2 body · 3 mouth · 4 sex · 5 anal · 0 = not a plan act. Read off the registry (`group` + `on`), so an
    act added later lands in its own tier without a list to edit (feedback: ทะเบียน ไม่ใช่รายการคำปิด)."""
    a = str(act or "")
    if not a or a in ACT_SKIP:
        return 0
    try:
        from . import intim as IN
        sp = IN.act_spec(a) or {}
    except Exception:
        return 0
    g = str(sp.get("group") or "")
    if g == "pen":
        return TIER_ANAL if "anus" in (sp.get("on") or []) else TIER_SEX
    if g == "self":
        return 0
    return GROUP_TIER.get(g, TIER_BODY)


LADDER_SKIP = ACT_SKIP | {"touch", "hold", "flirt"}   # generic foreplay is not an escalation step of its own


def chain_acts(max_tier: int = TIER_ANAL) -> list:
    """The acts of the chain up to a tier, shallow first (the ladder's pool)."""
    try:
        from . import intim as IN
        have = list((IN.acts() or {}).keys())
    except Exception:
        return []
    out = [a for a in have if 0 < tier_of(a) <= int(max_tier or TIER_ANAL)]
    return sorted(out, key=lambda a: (tier_of(a), a))


def goal_of(p: dict) -> str:
    """The plan's main aim (an act id) — '' when it has none or it is not a plan act."""
    g = (p or {}).get("goal") or {}
    a = str(g.get("act") or "") if isinstance(g, dict) else ""
    return a if tier_of(a) else ""


# ── PEAKCLOSE 11-14 · an intimate aim closes on a climax, not on the first label ─────────────────────────────────────
# เจ้านาย: "แผนออรัล แผนสอดใส่และอื่นๆ สั่งปิดได้เมื่อตัวละครเสร็จ ไม่งั้นลิ้นแตะแม่งก็จบได้" — the aim's own rows decide
# who has to finish: a giving act (mouth/hand/body on the partner's sex) waits for the RECEIVER; penetration and a
# mutual act wait for BOTH. Foreplay rows carry no `peak_from`, so they keep the old step-based close.
def peak_need(act) -> set:
    """{'receiver'} for a giving act · {'doer','receiver'} for penetration/mutual · empty = no climax gate."""
    try:
        from . import intim as IN
        sp = IN.act_spec(act) or {}
    except Exception:
        return set()
    can = set(sp.get("peak_from") or [])
    if not can or not tier_of(act):
        return set()
    use, on = set(sp.get("use") or []), set(sp.get("on") or [])
    if sp.get("mutual") or tier_of(act) >= TIER_SEX or ("genitals" in use and "genitals" in on):
        return {"doer", "receiver"} & can
    return {"receiver"} & can


def _act_sides(recs, who, target, act):
    """Who did it to whom THIS turn — from the label itself (the plan's actor is the doer when no label matches)."""
    want = act
    try:
        from . import intim as IN
        want = IN.act_id(act) or act
    except Exception:
        pass
    for r in recs or []:
        if not isinstance(r, dict) or r.get("tag") != "v2_sex":
            continue
        try:
            from . import intim as IN
            a = IN.act_id(r.get("act")) or r.get("act")
        except Exception:
            a = r.get("act")
        if a != want:
            continue
        x, y = r.get("who"), r.get("with")
        if x and y and {x, y} == {who, target}:
            return x, y
    return who, target


def climax_met(now_ev, recs, who, target, act) -> bool:
    """PEAKCLOSE · the aim's climax condition (peak_need) met by THIS turn's own records. No gate = always met."""
    need = peak_need(act)
    if not need:
        return True
    doer, recv = _act_sides(recs, who, target, act)
    people = set()
    if "doer" in need:
        people.add(doer)
    if "receiver" in need:
        people.add(recv)
    return bool(people) and all(bool(((now_ev or {}).get(x) or {}).get("peak")) for x in people)


def _peak_done(p: dict, now_ev, recs, who, target, act) -> bool:
    """PEAKCLOSE · the plan's own memory of who has finished while this aim was being played. The two sides may finish
    on different turns (the doer on one, the receiver on the next) — the aim waits for the set, not for one turn.
    Stored per person id, so a swap of roles (she gives, then he gives) cannot borrow the other's peak."""
    need = peak_need(act)
    if not need:
        return True
    doer, recv = _act_sides(recs, who, target, act)
    side = {"doer": doer, "receiver": recv}
    people = {side[r] for r in need}
    got = p.setdefault("peak_people", {})
    for x in people:
        if bool(((now_ev or {}).get(x) or {}).get("peak")):
            got[x] = True
    return bool(people) and all(got.get(x) for x in people)


def awaiting_peak(db, present) -> bool:
    """Is someone in this scene holding an intimate step for a climax? (stall's force-close must not cut that scene)."""
    if not ENABLED:                                     # TEMP 11-14 · short plan removed for the comparison run
        return False
    for a in present or []:
        if a == PC:
            continue
        p = raw(db, a)
        if p and p.get("state") == "open" and not p.get("closing") and int(p.get("goal_wait") or 0) > 0:
            return True
    return False


def joined_kind(save, who) -> str:
    try:
        from . import joined as JN
        return str((JN.get(save, who) or {}).get("kind") or "")
    except Exception:
        return ""


def compatible(kind: str, act) -> bool:
    """PLANGOAL Q14 · may the plan ask this act while the bodies are still connected (no withdrawal in between)."""
    if not kind:
        return True
    return tier_of(act) in JOIN_COMPAT.get(str(kind), set())


def pair_times(save, who, target, act, what: str = "sex") -> int:
    """How many TIMES this pair did the act — tally's own counters (`sex.<act>` / `sex.give|get.<act>`), never a guess."""
    try:
        from . import tally as TL
        return max(TL.count(save.db, who, f"{what}.{act}", to=target),
                   TL.count(save.db, who, f"{what}.give.{act}", to=target),
                   TL.count(save.db, who, f"{what}.get.{act}", to=target))
    except Exception:
        return 0


def liked_aff(save, who) -> dict:
    """BADGEFX · {act: value} — the affinity stored on the body plus the floor an on badge (`like`) holds. One read."""
    try:
        from . import intim as IN
        b = IN.body(save.db, who) or {}
    except Exception:
        return {}
    out = {}
    for side, m in (b.get("aff") or {}).items():
        if side not in ("give", "get") or not isinstance(m, dict):
            continue
        for a, v in m.items():
            out[a] = max(out.get(a, 0), int(v or 0))
    try:
        from . import unlock as UL, effects as E
        for _uid, _d, e in UL.active(save.db, who):
            if e.get("kind") == "like":
                act = str(e.get("act") or "")
                lv = E.LIKE_LEVELS.get(str(e.get("level") or ""))
                if act and lv:
                    out[act] = max(out.get(act, 0), lv)
    except Exception:
        pass
    return out


def liked_act(save, who, max_tier: int = TIER_SEX) -> str:
    """BADGEFX · the act this person likes most at ชอบมาก or above ('' = none). Anal never comes from a taste alone —
    it keeps its own gate (Q4 ④)."""
    best, bv = "", 0
    for a, v in liked_aff(save, who).items():
        t = tier_of(a)
        if t and 0 < t <= int(max_tier) and v > bv:
            best, bv = a, v
    return best if bv >= 40 else ""


def _skip_ready(save, target, now_min: int, gap: int) -> bool:
    """BADGEFX A3 · is the body ready to skip `gap` tiers of the ladder? The receiver's want decides (55 for one tier,
    75 for two), lowered by 15 when the body is already showing its sign and by 20 while a lubricant was used this scene.
    Never for anal: that keeps its own gate."""
    try:
        from . import intim as IN, depth as DP
        b = IN.tick(IN.body(save.db, target), now_min)
        ar = int(b.get("ar") or 0)
        need = 75 if int(gap) >= 2 else 55
        if (b.get("sign") or {}).get("turn") is not None:
            need -= 15
        la = b.get("lubed_at")
        if la is not None and abs(int(now_min) - int(la)) <= int(DP.scene_gap()):
            need -= 20
        return ar >= need
    except Exception:
        return False


def _bare_now(save, a) -> bool:
    try:
        from . import bodysign as BS
        return BS.dress_state(save.db, a) in ("open", "bare")
    except Exception:
        return False


def infer_goal(save, who, target, now_min: int = 0) -> str:
    """PLANGOAL Q11 · the aim a run would have when nobody wrote one: still connected → that channel · a hot undressed
    scene → sex · anything else starts at oral. '' = not an adult campaign (no goal, no chain)."""
    try:
        from . import intim as IN
        if not IN.mature(save):
            return ""
    except Exception:
        return ""
    k = joined_kind(save, who)
    if k:
        return "anal" if k == "anus" else ("oral" if k == "mouth" else "sex")
    try:
        from . import intim as IN
        b = IN.body(save.db, who) or {}
        at = b.get("last_act_at")
        if at is not None and abs(int(now_min or 0) - int(at)) <= INTIMATE_WINDOW and _bare_now(save, target):
            return "sex"
    except Exception:
        pass
    la = liked_act(save, who)                             # BADGEFX · the act they are hooked on is the aim of the run
    if la:
        return la
    return "oral"


def _anal_ok(save, who, target, p: dict, now_min: int) -> bool:
    """PLANGOAL Q12 · anal is the hardest tier: only the player's own lead, or a pair that has done it before while the
    target is hot and not resisting."""
    if str(((p.get("lead") or {}) or {}).get("act") or "") == "anal":
        return True
    try:
        if pair_times(save, who, target, "anal") < 1:
            return False
        from . import intim as IN
        ar = int((IN.tick(IN.body(save.db, target), now_min) or {}).get("ar") or 0)
        if ar < ANAL_NEED_AR:
            return False
        from . import restraint as RS
        rs = RS.state(save, who, now_min, present=[target]) or {}
        return rs.get("st") != "resisted"
    except Exception:
        return False


def next_act(save, who, target, p: dict, now_min: int = 0) -> dict:
    """PLANGOAL · the next act the machine writes itself — the highest score inside the chain up to the goal.

    score = tier*10 · +6 still fresh this scene / −8 done already · +2×min(times with this pair, 3) · sex −4 and
    anal −15 when this pair never did it · −6 when it needs them bare and they are not · −20 when the joined body says
    otherwise · +12 when the player's own lead asked for it. No random: the same state always gives the same act, so
    the tests can hold it. An incompatible goal adds one `withdraw` step first (the body outranks the plan)."""
    goal = goal_of(p)
    if not goal:
        return {}
    gt, lead = tier_of(goal), str(((p.get("lead") or {}) or {}).get("act") or "")
    top = max(gt, tier_of(lead))
    done = set(p.get("done") or [])
    jk = joined_kind(save, who)
    pool = [a for a in chain_acts(top) if a not in LADDER_SKIP]
    pool = [a for a in pool if a not in done or a == goal]    # a tier the scene has used is behind it — no touring
    if jk:
        allow = JOIN_COMPAT.get(jk, set())
        pool = [a for a in pool if tier_of(a) in allow]
        if not pool:                                   # the goal is on the other side of a withdrawal
            return {"kind": "withdraw", "th": "ถอนตัวออก", "turns": 1}
    aff = liked_aff(save, who)                         # BADGEFX · the acts this body likes lean the choice
    # BADGEFX A3 · the fast lane: a body hooked on the aim (ชอบมาก+) and ready may skip the tiers below it
    _gt = tier_of(goal)
    if goal and goal != "anal" and _gt >= 3 and int(aff.get(goal) or 0) >= 40 and not (p.get("lead") or {}).get("act"):
        _undone = [tier_of(a) for a in pool if a not in done]
        _low = min(_undone) if _undone else _gt
        if _gt - _low >= 1 and _skip_ready(save, target, now_min, _gt - _low):
            pool = [a for a in pool if tier_of(a) >= _gt]
    _last = next((str(st.get("act")) for st in reversed(p.get("steps") or [])
                  if st.get("kind") == "act" and st.get("act")), "")
    best, best_key = "", None
    for a in pool:
        t = tier_of(a)
        if t == TIER_ANAL and not _anal_ok(save, who, target, p, now_min):
            continue
        n = pair_times(save, who, target, a)
        sc = -t * 10                                   # PLANGOAL · shallow first: the scene climbs one tier at a time
        sc += 6 if a not in done else -8
        sc += 2 * min(n, 3)                            # experience with this pair makes it readier
        _av = int(aff.get(a) or 0)                     # BADGEFX · ชอบ +3 · ชอบมาก +5 · หมกมุ่น +8 — below the 10-point
        sc += 8 if _av >= 70 else 5 if _av >= 40 else 3 if _av > 0 else 0   # step gap: a taste never skips the ladder itself
        if _last and a == _last and a != goal:         # BADGEFX A3 · the foreplay rotates: not the same opener again
            sc -= 4
        if a == goal:
            sc += 4
        if a == lead:
            sc += 100                                  # the player's own lead outranks the whole ladder (Q2)
        try:
            from . import intim as IN
            sp = IN.act_spec(a) or {}
            if set(sp.get("use") or []) & NICHE_PARTS:
                sc -= 3                                # a variant of the body tier, not its default step (Q6)
            if sp.get("bare") and not _bare_now(save, target):
                sc -= 6
        except Exception:
            pass
        pref = PREF.index(a) if a in PREF else len(PREF)
        key = (sc, -pref, a)                           # a tie goes to the earlier preference (the aim first)
        if best_key is None or key > best_key:
            best, best_key = a, key
    if not best:
        return {}
    row = {"kind": "act", "act": best, "turns": 1 if pair_times(save, who, target, best) else 2}
    if best == "breast":
        row["parts"] = ["chest"]
    return row


# ── building ─────────────────────────────────────────────────────────────────────────────────────────
def make_step(s: dict):
    if not isinstance(s, dict) or s.get("kind") not in KINDS:
        return None
    row = {"kind": s["kind"]}
    for x in ("act", "item", "th", "with"):
        if s.get(x):
            row[x] = str(s[x])[:60]
    if isinstance(s.get("parts"), list):
        row["parts"] = [str(x) for x in s["parts"] if str(x) in PART_WORDS][:4] or None
        if not row["parts"]:
            row.pop("parts", None)
    try:
        if s.get("turns") is not None:
            row["turns"] = max(1, min(9, int(s["turns"])))
        if s.get("max_turns") is not None:
            row["max_turns"] = max(1, min(12, int(s["max_turns"])))
    except (TypeError, ValueError):
        pass
    if isinstance(s.get("need"), dict):
        row["need"] = s["need"]
    return row


def make_plan(pid: str, title: str, target: str, steps: list, *, prio=0.85) -> dict:
    rows = [r for r in (make_step(s) for s in steps or []) if r]
    return {"title": str(title or "")[:80], "target": target or PC, "prio": prio, "steps": rows} if rows else None


def step_words(save, st: dict) -> str:
    th = st.get("th") or (KINDS.get(st.get("kind")) or {}).get("th") or st.get("kind", "")
    try:
        return th.format(act=st.get("act", ""), item=st.get("item", ""))
    except Exception:
        return th


def auto_steps(save, who, target, now_min: int = 0) -> list:
    """The default 4-step approach (เจ้านาย: เข้าหา → แตะ/จูบ → ถอดเสื้อผ้า → จับส่วนล่าง) — used when nobody wrote one.
    PLANGOAL Q3: if the scene is ALREADY intimate and they are in the same place, the auto plan does not walk back in
    through the door — it asks the chain for the next act towards the goal (the same act `_append` would write)."""
    target = target or PC
    if now_min and scene_live(save, who, target, now_min) and save.where(who) == save.where(target):
        g = infer_goal(save, who, target, now_min)
        nxt = next_act(save, who, target, {"goal": {"act": g} if g else {}, "done": []}, now_min)
        if nxt:
            return [nxt]
    return [{"kind": "move", "th": "เข้าหา", "turns": 1, "max_turns": 2},
            {"kind": "touch", "th": "แตะ/กอด/จูบ", "turns": 1, "max_turns": 3},
            {"kind": "dress", "th": "ปลดเสื้อผ้า", "turns": 1, "max_turns": 3},
            {"kind": "act", "act": "hand", "parts": ["chest"], "th": "จับหน้าอก", "turns": 1, "max_turns": 3}]


# ── starting ─────────────────────────────────────────────────────────────────────────────────────────
def plan_state(plan_def: dict, now_min: int, turn: int, *, why: str = "") -> dict:
    """The play-state row a plan becomes — pure (the Wingman writes it as a file too, so a refused card never starts).

    INTENT 11-14 · no step ladder is kept. An author's first act step still becomes the aim when no goal was written,
    so an old card keeps its intent without its script.
    """
    steps = [dict(s) for s in plan_def.get("steps") or [] if isinstance(s, dict)]
    p = {"pid": str(plan_def.get("pid") or "plan")[:40], "title": plan_def.get("title") or "แผน",
         "target": plan_def.get("target") or PC, "prio": plan_def.get("prio", 0.85),
         "steps": [], "step": 0, "tries": 0,
         "at": int(now_min), "turn": int(turn), "state": "open", "why": why[:120],
         "done": [], "v": STATE_VERSION, "progress": {"turn": int(turn), "hold": 0}}
    g = plan_def.get("goal")
    g = g.get("act") if isinstance(g, dict) else g           # PLANGOAL · the author's aim may be written either way
    if not g:
        # INTENT · an old card's deepest ADULT act can still become the aim (a card whose last step is sex); a generic
        # touch/kiss opener is not an aim — those fall through to infer_goal in `start`.
        acts = [s.get("act") for s in steps if s.get("kind") == "act" and tier_of(s.get("act")) and peak_need(s.get("act"))]
        g = max(acts, key=tier_of) if acts else None
    if g and tier_of(g):
        p["goal"] = {"act": str(g)[:30]}
    return p


def force_target(save, who, now_min: int):
    """FORCE 11-13 (k้อน 3 · after LADDER) · arousal past the force line AND a willing person they want in the same
    dwelling AND restraint giving way *about that person* (`RS.state(present=[them])`) → they go to them instead of
    slipping off to see to it alone. Returns the target or None. The offscreen hour leaves the lewd roll to the
    approach plan for this person; the turn's `pursue_scan` then starts it and `walk_toward` brings them in.

    The break is read with the target as if present (they are in another room): a person whose state only breaks when
    the one they want is within reach still counts — that is the moment the force line is about."""
    from . import lewd as LW, restraint as RS
    if not LW.forced(save, who, now_min):
        return None
    tgt = can_pursue(save, who, now_min)
    if not tgt:
        return None
    try:
        st = RS.state(save, who, now_min, present=[tgt], talking=())
        if not st or st.get("st") != "break":
            return None
        if not RS.willing(save, tgt, who, now_min):
            return None
    except Exception:
        return None
    return tgt


def start(save, who, plan_def: dict, now_min: int, turn: int, *, why: str = "") -> dict:
    """Put a plan on a person (replacing any open one). — the play state. A plan with no aim in an adult campaign gets
    the engine's own (infer_goal): the chain only exists where there is something to aim at."""
    if not ENABLED:                                     # TEMP 11-14 · short plan removed for the comparison run
        return {}
    p = plan_state(plan_def, now_min, turn, why=why)
    if not goal_of(p):
        g = infer_goal(save, who, p.get("target") or PC, now_min)
        if g:
            p["goal"] = {"act": g}
    save_state(save.db, who, p)
    return p


def start_auto(save, who, target, now_min: int, turn: int) -> dict:
    if not ENABLED:                                     # TEMP 11-14 · short plan removed for the comparison run
        return None
    if state(save.db, who):
        return None
    g = infer_goal(save, who, target, now_min)
    # PLANGOAL Q5 · a scene already at sex/anal has nothing left for an approach plan to aim at: it would open and close
    # in the same turn (วัฒน์ probe T5–T10 churned one plan a turn). The players/narrator carry that scene; no plan.
    if g and tier_of(g) >= TIER_SEX and scene_live(save, who, target, now_min):
        return None
    p = make_plan("auto", "เข้าหา", target, auto_steps(save, who, target, now_min))
    if not p:
        return None
    return start(save, who, dict(p, pid="auto", goal={"act": g} if g else None), now_min, turn, why="สมองเลือกเอง")


def start_from_intent(save, who, title, steps, target, now_min, turn) -> dict:
    p = make_plan("intent", title, target, steps)
    return start(save, who, dict(p, pid="intent"), now_min, turn, why="ปลดล็อก") if p else None


PURSUE_COOL = 360                     # APPROACH 11-13 · the player's clear stop buys six game hours of quiet

def pursue_cooled(save, who, now_min: int) -> bool:
    """APPROACH · the player told them to stop: no new approach until the clock passes `pursue_until`."""
    from . import brain as B
    try:
        return int((B.state(save.db, who) or {}).get("pursue_until") or 0) > int(now_min)
    except Exception:
        return False


def set_pursue_cool(save, who, now_min: int) -> None:
    """APPROACH 11-13 · record the play's stop on the person (brain.json, `-internal`) — the quiet is about STARTING,
    not about being beside the PC: they may still answer, stay, or be directed by the player."""
    from . import brain as B
    try:
        st = B.state(save.db, who) or {}
        st["pursue_until"] = int(now_min) + PURSUE_COOL
        B.save_state(save.db, who, st)
    except Exception:
        pass


def _pursue_blocked(save, who, now_min: int) -> bool:
    """APPROACH · the states that keep them where they are: asleep or sent to bed · away on an errand · at their own
    hand · a scene with the PC still live (ACTIONWINS lock) · the player's recent stop."""
    from . import brain as B, away as AW, intim as IN
    try:
        if B.in_bed(save.db, who, now_min):
            return True
    except Exception:
        pass
    try:
        if AW.until(save.db, who, now_min):
            return True
    except Exception:
        pass
    try:
        if IN.solo_on(save.db, who, now_min):
            return True
    except Exception:
        pass
    try:
        if int((B.state(save.db, who) or {}).get("engaged_until") or 0) > int(now_min):
            return True
    except Exception:
        pass
    return pursue_cooled(save, who, now_min)


def _pursue_busy(save, who, target) -> bool:
    """APPROACH · one approach at a time: someone else already walking toward the same target keeps this one on hold."""
    for a in owners(save.db):
        if a == who:
            continue
        p = state(save.db, a)
        if p and (p.get("target") or PC) == target:
            return True
    return False


def can_pursue(save, who, now_min: int):
    """The target this person would start an approach on by himself — or None. Values decide (want ≥ WANT_PURSUE ·
    an adult · not already in an open plan · someone they want in the same DWELLING). APPROACH 11-13: a room apart is
    a step, not a journey — `walk_toward` carries them to the target before the prose is written; the states that keep
    a person where they are (sleep, errand, their own hand, a live scene, the player's stop) are checked first."""
    from . import intim as IN, want as W, lifecycle as LC
    if who == PC or state(save.db, who) or not IN.mature(save) or not IN.adult(save, who, now_min):
        return None
    if LC.is_dead(save.db, who) or _pursue_blocked(save, who, now_min):
        return None
    wp = save.where(who)
    if not wp:
        return None
    from . import brain as B
    here = [a for a in [PC] + list(save.npcs())
            if a != who and save.where(a) and same_dwelling(save, save.where(a), wp)
            and not LC.is_dead(save.db, a) and not (a != PC and B.in_bed(save.db, a, now_min))]
    best, top = None, 0
    for a in here:
        try:
            sc = int(W.score(save, who, a, now_min))
        except Exception:
            continue
        if sc >= WANT_PURSUE and sc > top:
            best, top = a, sc
    if not best or _pursue_busy(save, who, best):
        return None
    return best


# ── what a step asks for ─────────────────────────────────────────────────────────────────────────────
def step_ask(save, who, st: dict) -> str:
    """The words for the Auditor: what this turn would show, and the label that would prove it."""
    k = st.get("kind")
    if k == "act":
        parts = (" · ส่วนที่แตะ: " + " ".join(st.get("parts") or [])) if st.get("parts") else ""
        return f"ท่า {st.get('act')} กับเป้า{parts} (ต้องมี sex label ของท่า)"
    if k == "touch":
        return "แตะ/กอด/จูบเป้า (sex label ท่าทางแตะ)"
    if k == "dress":
        return "ถอด/เปิดเสื้อผ้าเป้าหรือตัวเอง (dress label)"
    if k == "item":
        return f"ใช้ {st.get('item')} กับเป้า"
    if k == "move":
        return "เข้าหาเป้า/ไปอยู่ที่เดียวกับเป้า"
    if k == "talk":
        return "พูดกับเป้า (บทพูดของคนนี้)"
    if k == "hide":
        return "ซ่อนตัว/แอบดูเป้า"
    if k == "reveal":
        return "เปิดเผยความรู้สึก/สารภาพกับเป้า"
    if k == "wait":
        return "รอจังหวะ (ยังไม่ลงมือ)"
    if k == "withdraw":                       # PLANGOAL Q14 · engine-only: the bodies come apart before the next act
        return "ถอนตัวออกจากกัน (ไม่มี label — ก้าวนี้จบในเทิร์นเดียว)"
    return "ทำตามคำของก้าวนี้"


def _cast_do(cast) -> str:
    return str((cast or {}).get("do") or "") if isinstance(cast, dict) else ""


# VOICEFIX · PLANBIND: the turn's own cast is evidence too. วัฒน์: a player's reaction (an answer, a flinch) left the
# step waiting for a label the Auditor forgot, so the plan stretched 2-3 turns while the NPC was already doing it on the
# page. These hints let the step advance on what the cast/beats show; a real refusal/stop still ends the plan earlier.
ACT_HINTS = {
    "sex": ("สอด", "ใส่", "ดัน", "กระแทก", "กดสะโพก", "ขยับสะโพก"),
    "anal": ("ทวาร", "ก้น", "รูตูด", "สอดทาง"),
    "oral": ("ปาก", "อม", "ดูด", "เลีย"),
    "rim": ("เลีย", "ทวาร", "รู"),
    "sixty_nine": ("หกสิบเก้า", "ปาก", "อม"),
    "hand": ("มือ", "กำ", "ชัก", "รูด"),
    "finger": ("นิ้ว", "แยง", "สอดนิ้ว"),
    "breast": ("อก", "นม", "ทรวง", "หน้าอก"),
    "touch": ("แตะ", "กอด", "จูบ", "ลูบ"),
    "kiss": ("จูบ", "ปาก"),
    "kiss_deep": ("จูบ", "ลิ้น"),
    "grind": ("ถู", "ครูด", "กดสะโพก"),
    "thigh": ("ต้นขา", "ขา"),
    "paizuri": ("นม", "อก", "ทรวง"),
    "foot": ("เท้า", "ฝ่าเท้า"),
    "armpit": ("รักแร้",),
    "hairjob": ("ผม", "เส้นผม"),
    "buttjob": ("ก้น", "สะโพก"),
    "toy": ("ของเล่น", "อุปกรณ์"),
}


def _cast_act(cast, act: str, st: dict) -> bool:
    """The cast's own `do` (or the step's Thai words) shows the act — no label needed (VOICEFIX PLANBIND)."""
    do = _cast_do(cast)
    if not do:
        return False
    hints = ACT_HINTS.get(str(act or ""), ())
    if any(h in do for h in hints):
        return True
    th = str((st or {}).get("th") or "")
    return bool(th and any(tok and tok in do for tok in th.split()))


def _reached(save, who, st: dict, now_ev: dict, recs: list, target: str, now_min: int, cast: dict = None) -> bool:
    """Did this turn's own records show the step? (the machine's own bookkeeping — no model asked)
    PLANPACE · the evidence is loosened: the live Auditor sent `arouse` and never the sex label the strict rule wanted,
    so a `talk`/`touch` step could never be seen and waited its whole quota (T2→T5, T5→T7 in บ้านเหง่า 11-09). Being
    with the target on any sex/arouse label at all, or the director's own `say` for them, is enough for those kinds."""
    from . import items as I
    ne = (now_ev or {}).get(who) or {}
    k = st.get("kind")
    if k == "act":
        act = st.get("act")
        gave = act in (ne.get("give") or set()) or act in (ne.get("get") or set())
        if not gave:
            return _cast_act(cast, act, st)        # VOICEFIX PLANBIND · the page did it even without the label
        parts = set(st.get("parts") or [])
        if not parts:
            return True
        got = ((now_ev or {}).get(target) or {}).get("got") or set()
        return bool(parts & set(got))
    if k == "touch":
        return target in (ne.get("with") or set()) or bool(_cast_do(cast))
    if k == "dress":
        return any(r.get("tag") == "v2_dress" and r.get("who") in (who, target) for r in recs or []) \
            or any(w in _cast_do(cast) for w in ("ถอด", "เปิด", "ปลด", "รูด", "ดึง", "หลุด"))
    if k == "item":
        try:
            if not I.has_box(save.db, who):
                return False
            n = I.ledger_for(save, int(now_min), 0).count(who, str(st.get("item") or ""))
            if n > 0:
                st["_had"] = True                 # held now: the step waits for it to be gone (used / handed over)
                return False
            return bool(st.get("_had"))            # gone after having held it = it was used
        except Exception:
            return False
    if k == "move":
        return bool(target) and save.where(who) == save.where(target)
    if k == "talk":
        return target in (ne.get("with") or set()) or bool((cast or {}).get("say"))
    if k == "withdraw":
        return True                             # PLANGOAL · the engine writes the separation itself (no label exists for it)
    return False                                # wait/hide/reveal/words close on their own turns


def stop_words(text: str) -> bool:
    """PLANFREE 11-14 · a clear stop from the player's NARRATION — never from dialogue.

    เจ้านาย: "อะไรก็ตามที่อยู่ใน \"\" ... ให้ระบบไม่ถือว่านับหรือมีผลใด ๆ ต่อคำสั่งหยุด". So quoted speech is
    stripped first, and what remains must BE the command ("หยุด", "พอแล้ว", "ไม่เอาแล้ว", "ผลักออก" is not one —
    the Auditor is the one who reads a physical stop and reports it as halt{hard}). This is the local fallback
    only: the semantic decision belongs to the Auditor's `halt` label, which can see prose and intent."""
    t = _QUOTED.sub(" ", str(text or "")).strip()
    if not t:
        return False
    return bool(_STOP_RE.match(t))


def lead_from_turn(recs: list, p: dict) -> dict:
    """PLANGOAL Q3 · the fallback when the Auditor sends no `lead`: the turn's own deepest sex label, used ONLY when it
    is deeper than the AIM in hand (the model followed the player further than the plan asked). → {act} or {}."""
    acts = [r.get("act") for r in recs or []
            if isinstance(r, dict) and r.get("tag") == "v2_sex" and tier_of(r.get("act"))]
    if not acts:
        return {}
    a = max(acts, key=tier_of)
    gt = tier_of(goal_of(p))                              # INTENT 11-14 · compare tiers, not a step
    return {"act": a} if tier_of(a) > gt else {}


def apply_lead(save, who, p: dict, lead: dict, turn: int) -> dict:
    """PLANGOAL Q2/Q3/Q17 · the player's own line named an act — the PLAYER leads this turn. The step in hand becomes
    that act, the aim rises when the lead is deeper than it, and an off-chain act (armpit, foot …) stays a one-off that
    never becomes a step. → {op:"lead", ...} for the turn record, or {}."""
    act = str((lead or {}).get("act") or "")
    if not tier_of(act) or not p:
        return {}
    lw = str((lead or {}).get("who") or "")
    target = p.get("target") or PC
    if lw and lw not in (who, target, PC):
        return {}
    p["lead"] = {"act": act, "who": lw, "turn": int(turn)}
    p.pop("goal_wait", None)                          # PEAKCLOSE · a new direction is not a wait on the old aim
    try:
        from . import intim as IN
        off = bool(set((IN.act_spec(act) or {}).get("use") or []) & NICHE_PARTS)   # armpit/foot/hair: a one-off
    except Exception:
        off = False
    # PLANFREE 11-14 · the player's clear direction REPLACES the aim — up, down or sideways (Q5). A niche one-off
    # (armpit/foot) plays this turn without becoming the aim; that was the armpit→foot tour the old ladder caused.
    raised = False
    if not off and goal_of(p) != act:
        p["goal"] = {"act": act}
        p.pop("peak_people", None)                    # PEAKCLOSE · a new aim has its own finish, not the old one's
        p.pop("aim_played", None)                     # INTENT · the new aim has not been on the page yet
        raised = True
    if not off:                                       # the player asks for it again: it is not "already done"
        p["done"] = [x for x in (p.get("done") or []) if x != act]
    save_state(save.db, who, p)
    return {"op": "lead", "who": who, "act": act, "raised": raised}


def pre_adapt(save, present, text: str, now_min: int, turn: int) -> list:
    """PLANFREE 11-14 · read the player's NARRATION before the Auditor call and move the plan's current step now.
    The Auditor's `lead` arrives in the same call that writes the turn's labels, so waiting for it leaves the plan
    a turn behind (the audit's "adapts slowly"). This is the deterministic pre-pass: quoted speech is stripped, a
    PC-subject act word in the narration ("ผมจูบเธอ") sets the step, so the Auditor sees the adapted step in
    [SHORTPLAN] and writes one coherent turn. It never touches dialogue, never adds a model call, and the Auditor's
    own `lead` still wins if it disagrees. → [{op:"lead", who, act, raised}] for the turn log."""
    if not ENABLED:                                     # TEMP 11-14 · short plan removed for the comparison run
        return []
    nar = _QUOTED.sub(" ", str(text or "")).strip()
    if not nar or stop_words(text):
        return []
    from . import sneak as _snk
    if _snk.is_carry_on(text):
        return []
    hit = None
    for hint, act in sorted(_PRE_ACTS, key=lambda x: -len(x[0])):
        i = nar.find(hint)
        if i < 0:
            continue
        if not any(w in nar[max(0, i - 40):i] for w in _PC_WORDS):
            continue                                  # "เขาจูบผม" is the NPC's act, not the player's lead
        tail = nar[max(0, i - 16):i]
        if any(w in tail for w in _OTHER_SUBJECT + _OBSERVE):
            continue                                  # another subject/observing verb sits between the PC and the act
        if tier_of(act) and act not in LADDER_SKIP:
            hit = act
            break
    if not hit:
        return []
    out = []
    for a in [x for x in (present or []) if x and x != PC]:
        p = state(save.db, a)
        if not p or p.get("closing") or (p.get("target") or PC) != PC:
            continue
        i = int(p.get("step") or 0)
        cur = (p.get("steps") or [])[i] if i < len(p.get("steps") or []) else {}
        if cur.get("kind") == "act" and cur.get("act") == hit:
            continue
        ev = apply_lead(save, a, p, {"act": hit, "who": PC}, turn)
        if ev:
            out.append(ev)
    return out


def interrupt(save, who, turn: int, why: str, now_min: int = 0) -> dict:
    """PLANPACE · the plan stops for a reason outside the person's values (target out of reach · the player's stop)."""
    p = state(save.db, who)
    if not p:
        return {}
    p.update(state="interrupted", why=(why or "หยุด")[:120], end_turn=int(turn), at=int(now_min))
    save_state(save.db, who, p)
    return {"op": "end", "who": who, "id": p.get("pid"), "name": p.get("title"), "why": why}


def scene_live(save, who, target, now_min) -> bool:
    """The bodies are still in it — an intimate act within INTIMATE_WINDOW minutes with this target (ints stored by
    intim.apply into Actors/<id>/intim.json). PLANGOAL: this no longer lifts any cap; it only lets a plan start in the
    middle of a scene, and lets one more run open when the player says /เล่นต่อ (Q5)."""
    try:
        from . import intim as IN
        bd = IN.body(save.db, who) or {}
        at = bd.get("last_act_at")
        if at is None:
            return False
        if abs(int(now_min or 0) - int(at)) > INTIMATE_WINDOW:
            return False
        with_ = str(bd.get("last_act_with") or "")
        return not with_ or not target or with_ == str(target)
    except Exception:
        return False


_AFTER = {TIER_HAND: "oral", TIER_BODY: "oral", TIER_MOUTH: "sex", TIER_SEX: "anal"}   # the next aim up the chain


def resume_live(save, who, target, now_min, carry_on: bool = False) -> dict:
    """PLANGOAL Q5 · a plan that reached its aim is closed for good — the old endless re-open (PLANPACE 11-10b) is what
    sent the live save through armpit → foot. It opens ONE more run only when the player said /เล่นต่อ (`carry_on`),
    the scene is still live, and the chain has a deeper aim left that this pair may take (anal keeps its gate)."""
    if not carry_on:
        return None
    p = raw(save.db, who)
    if not p or p.get("state") != "done":
        return None
    if p.get("closed_after"):                           # V1FEEL A3 · a run that closed the scene is done for good:
        return None                                     # /เล่นต่อ hands the scene to the world, not another act tier
    if not scene_live(save, who, target, now_min):
        return None
    gt = tier_of(goal_of(p))
    nxt = _AFTER.get(gt)
    _la = liked_act(save, who)                             # BADGEFX · the next run aims at the act they like, if it sits there
    if _la and tier_of(_la) == int(gt) + 1:
        nxt = _la
    if not nxt:
        return None
    if nxt == "anal" and not _anal_ok(save, who, target, {"lead": {}}, now_min):
        return None
    p = dict(p)
    p.update(state="open", steps=[], step=0, turn=0, done=chain_acts(tier_of(nxt) - 1),
             goal={"act": nxt}, extra=0, v=STATE_VERSION, progress={"turn": 0, "hold": 0},
             scene_n=int(p.get("scene_n") or 1))          # a live scene has the shallower tiers behind it
    for k in ("migrated", "migrated_reported", "lead", "halt", "aim_played", "goal_wait", "peak_people", "closing"):
        p.pop(k, None)
    save_state(save.db, who, p)
    return p


def ladder_step(save, who, target, p: dict, now_min: int = 0) -> dict:
    """PLANGOAL · the step the machine writes after the author's queue. With an aim it is the chain's next act
    (`next_act`); with none (a plan outside the adult chain) it keeps the old kind ladder move → talk → touch → dress.
    No model is asked (cost)."""
    kinds = [s.get("kind") for s in p.get("steps") or [] if s.get("kind") not in (None, "stop")]
    last = kinds[-1] if kinds else "move"
    if not goal_of(p) and "act" not in kinds:
        return {"kind": {"move": "talk", "talk": "touch", "touch": "dress", "dress": "act"}.get(last, "touch"),
                "turns": 1}
    return next_act(save, who, target, p, now_min)


def _append(save, who, p: dict, target: str, now_min: int) -> bool:
    """PLANGOAL · add the next step towards the aim. The aim reached = no step (the plan closes, Q5); MAX_EXTRA still
    bounds a plan without an aim. There is no 'live scene' waiver any more: the chain itself is the bound (≤5 tenses)."""
    goal = goal_of(p)
    if p.get("closing"):                                # V1FEEL A2 · a closing run appends nothing (the two steps are fixed)
        return False
    if goal and goal in set(p.get("done") or []):
        return False
    if int(p.get("extra") or 0) >= MAX_EXTRA:
        return False
    st = ladder_step(save, who, target, p, now_min)
    if not st:
        return False
    p["steps"] = list(p.get("steps") or []) + [st]
    p["extra"] = int(p.get("extra") or 0) + 1
    return True


def _own_flat(save, house: str, two) -> bool:
    """ZOMFIX 12-30 · ตึกปิดตาย T4: 304, 512 and the penthouse hang under one tower, so an eight-floor block read as one house:
    the wife sent up to the eighth floor was pulled back the same turn, the neighbour from 512 stood in the room unasked.
    One of the two is a flat of its own = someone lives in it (or in a room of it), it has rooms of its own, and nobody's
    home is the building itself. Bedrooms of a house and cabins of a ship have no rooms under them: as before."""
    from . import atlas as AT, lewd as LW
    homes = {h for h in (LW.home_of(save, a) for a in [PC] + list(save.npcs())) if h}
    if house in homes:
        return False
    return any(AT.children(save, p) and any(p in AT.chain(save, h) for h in homes) for p in two)


def same_dwelling(save, pa: str, pb: str) -> bool:
    """APPROACH 11-13 · two places in one dwelling: one is the other's room, or both are rooms of one house (a shared
    direct parent that is a building, not the town). The rule `walk_toward` has always used, read out so the pursuit
    gate asks the same question — a room apart is a step, not a journey."""
    if not pa or not pb:
        return False
    if pa == pb:
        return True
    try:
        from . import atlas as AT
        ct, cw = AT.chain(save, pa), AT.chain(save, pb)
        if pa in cw or pb in ct:
            return True
        if len(ct) < 2 or len(cw) < 2 or ct[1] != cw[1]:
            return False
        par = save.places.get(ct[1]) or {}
        if str(par.get("layer_name") or "").strip() in TOWN_LAYERS or (save.town or {}).get("id") == ct[1]:
            return False                                   # the way there is a journey, not a step
        return not _own_flat(save, ct[1], (pa, pb))
    except Exception:
        return False


def walk_toward(save, who, target, now_min: int) -> bool:
    """PLANSHORT P7b · PLANPACE · they come to where the target is, when it is the same building (a room of the same
    house · never across town in one turn) — any step kind, not only `move` (Q9: the plan follows the target instead of
    dying on a room change). The prose hears it through [CHANGES]. APPROACH 11-13: the same rule now also lets a person
    START the approach from a room apart (`can_pursue`), and this carries them in at ④ before the Narrator writes."""
    tp, wp = save.where(target), save.where(who)
    if not tp or not wp or tp == wp:
        return False
    if not same_dwelling(save, tp, wp):
        return False
    from . import away as _AW                        # ZOMFIX 12-30 · they have just gone out on something: not back before their time
    if _AW.until(save.db, who, now_min):
        return False
    from . import intim as _IN                       # FACEHAB H2 12-12 · weak legs: they do not walk over (entering the PC's place is exempt)
    if _IN.weak_stay(save, who, tp, now_min):
        return False
    save.set_where(who, tp)
    return True


def _close(save, who, p, turn: int, now_min: int) -> dict:
    p.update(state="done", at=int(now_min), end_turn=int(turn))
    save_state(save.db, who, p)
    if p.get("closed_after"):
        _release_brain(save, who)
    return {"op": "done", "who": who, "id": p.get("pid"), "name": p.get("title")}


CARE_TH = "aftercare — ดูแล/กอด/เช็ดตัว/พูดคุยสั้น ๆ หลังจบ"


def _joined_now(save, who, target) -> bool:
    """V1FEEL A2 · are the bodies still connected (either side) — the close-out needs one withdrawal step first."""
    try:
        from . import joined as JN
        return bool(JN.get(save, who) or (target and JN.get(save, target)))
    except Exception:
        return False


def _release_brain(save, who):
    """V1FEEL A2 · the run is over: release the brain's held `advance` pick so the next turn's [MIND] can choose the
    world's own business (sleep, food, leaving) instead of holding him at the PC for the rest of the hour."""
    try:
        fp = Path(save.db) / "Actors" / who / "brain.json"
        d = read(fp, {}) or {}
        if d.get("doing"):
            d["doing"] = {}
            write(fp, d)
    except Exception:
        pass


def _next_aim(save, who, target, p: dict, now_min: int) -> str:
    """PEAKCLOSE · the aim the next plan takes up after a climax — one tier up the same chain the plan already climbs
    (`_AFTER`), leaning to the act this body likes when it sits exactly there. '' = the chain has no next step."""
    gt = tier_of(goal_of(p))
    nxt = _AFTER.get(gt)
    la = liked_act(save, who)
    if la and tier_of(la) == gt + 1:
        nxt = la
    if not nxt:
        return ""
    if nxt == "anal" and not _anal_ok(save, who, target, p, now_min):
        return ""
    return nxt


def _chain(save, who, p: dict, target, now_min: int, turn: int) -> dict:
    """INTENT 11-14 · the aim finished and the scene is not over: the next aim opens in THIS turn — an aim only, no
    step script. The next aim is the chain's own next tier as a DEFAULT; the Auditor bends it with its `lead` on the
    next turn (เจ้านาย: "ขันถัดไปตามเอไอ"). → {op:"chain"} or {} when the cap/chain says stop."""
    n = int(p.get("scene_n") or 1)
    if n >= SCENE_PLANS_MAX:
        return {}
    aim = _next_aim(save, who, target, p, now_min)
    if not aim:
        return {}
    q = {"pid": p.get("pid") or "plan", "title": p.get("title") or "แผน", "target": target,
         "prio": p.get("prio", 0.85), "steps": [],
         "step": 0, "tries": 0, "at": int(now_min), "turn": int(turn), "state": "open",
         "why": "ต่อหลังเสร็จ", "done": chain_acts(tier_of(aim) - 1), "goal": {"act": aim}, "extra": 0,
         "v": STATE_VERSION, "progress": {"turn": int(turn), "hold": 0}, "scene_n": n + 1}
    save_state(save.db, who, q)
    return {"op": "chain", "who": who, "id": q["pid"], "name": q["title"], "act": aim, "scene_n": n + 1}


def _begin_close(save, who, p: dict, target, now_min: int, turn: int) -> bool:
    """PLANGOAL Q5 + V1FEEL A2 · the aim is reached (or the ladder has nothing left): the plan does NOT stop dead on the
    act. It plays at most two closing steps — withdraw if still joined, then one aftercare turn — and hands the scene
    back to the world. The old done-here left the bodies with no aim and the page re-rendered the same act (วัฒน์ T23–38)."""
    if p.get("closing"):
        return True
    played = int(p.get("step") or 0)
    steps_now = list(p.get("steps") or [])
    # the turn's own label may have reached the aim BEFORE the step advanced (the opening check runs on this turn's
    # records): the act that just happened stays in the queue, it is not a step the close-out threw away
    cur = (steps_now[played] if played < len(steps_now) else {})
    if cur.get("kind") == "act" and str(cur.get("act") or "") in set(p.get("done") or []):
        played += 1
    p["steps"] = steps_now[:played]                           # unplayed ladder steps are moot once the aim landed
    base = len(p["steps"])
    add = []
    if _joined_now(save, who, target):
        add.append({"kind": "withdraw", "th": "ถอนตัวออก", "turns": 1, "max_turns": 1})
    add.append({"kind": "talk", "th": CARE_TH, "turns": 1, "max_turns": 1})
    p["steps"] = p["steps"] + add
    p["step"] = base
    p["closing"] = True
    p["closed_after"] = True                                   # V1FEEL A3 · /เล่นต่อ never re-opens a closed run
    save_state(save.db, who, p)
    return True


def _step_cap(save, who, target, st: dict) -> int:
    """PLANGOAL Q4/Q15 · how many turns a step may wait before the machine gives up on its label. The author's `turns`
    is the floor; the first time this pair does the act waits up to STEP_CAP turns (anal is slow to open); nothing ever
    waits longer than STEP_CAP."""
    try:
        base = max(1, int(st.get("turns") or DEFAULT_TURNS))
    except (TypeError, ValueError):
        base = 1
    if st.get("kind") == "act" and not pair_times(save, who, target, st.get("act")):
        base = max(base, STEP_CAP)
    return max(1, min(STEP_CAP, base))


def tick(save, who, now_min: int, turn: int, now_ev: dict, recs: list, present: list, cast: dict = None) -> dict:
    """INTENT 11-14 · one aim, no ladder: the engine keeps the aim, the hard gates and the climax truth; the HOW of a
    turn belongs to the Auditor. → {op, ...} for the badge/log, or {}.

    เจ้านาย (11-14): the step ladder was "ละเอียดและบังคับมากเกินไป"; without it the AI has imagination but "ไร้เป้าหมาย
    จะอืด". So the plan keeps goal/target/why + gates and nothing else. `tick` only notices the aim act played (this turn
    or before), the climax rows' own `peak_from` sides finished, then the next aim opens (scene_n ≤ SCENE_PLANS_MAX) or
    the plan is done. No step is written, advanced or waited on. A hard halt still ends the plan in `plans_now`.
    """
    if not ENABLED:
        return {}
    p = state(save.db, who)
    if not p or int(p.get("turn") or -1) >= int(turn):
        return {}
    target = p.get("target") or PC
    if target and target != who and target not in (present or []):
        return interrupt(save, who, turn, "เป้าออกจากฉาก", now_min)
    if p.get("closing") or p.get("closed_after"):        # a run the old ladder closed: end it, no closing script
        p.update(state="done", at=int(now_min), end_turn=int(turn))
        p.pop("closing", None)
        p.pop("goal_wait", None)
        save_state(save.db, who, p)
        _release_brain(save, who)
        return {"op": "done", "who": who, "id": p.get("pid"), "name": p.get("title")}
    if not goal_of(p):                                  # PLANGOAL Q11 · a plan that reached play with no aim gets one
        g = infer_goal(save, who, target, now_min)
        if g:
            p["goal"] = {"act": g}
    p.setdefault("done", [])
    ne = (now_ev or {}).get(who) or {}
    for a in list(ne.get("give") or set()) + list(ne.get("get") or set()):   # what the scene has used already
        t = tier_of(a)
        if not t:
            continue
        for b in chain_acts(t):
            if b not in p["done"]:
                p["done"].append(b)
        if a not in p["done"]:
            p["done"].append(a)
    g = goal_of(p)
    p["turn"] = int(turn)
    if not g:                                           # an author's non-act intention: the AI carries it
        save_state(save.db, who, p)
        return {}
    if g in (ne.get("give") or set()) or g in (ne.get("get") or set()):
        p["aim_played"] = True
    if not p.get("aim_played"):                         # the aim is not on the page yet: the AI chooses the move
        p.pop("goal_wait", None)
        save_state(save.db, who, p)
        return {}
    need = peak_need(g)
    if need and not _peak_done(p, now_ev, recs, who, target, g):
        p["goal_wait"] = int(p.get("goal_wait") or 0) + 1
        save_state(save.db, who, p)
        return {"op": "hold", "who": who, "id": p.get("pid"), "name": p.get("title"),
                "act": g, "need": sorted(need)}
    ev = _chain(save, who, p, target, now_min, turn) if need else {}
    if ev:
        return ev
    p.update(state="done", at=int(now_min), end_turn=int(turn), closed_after=True)
    p.pop("goal_wait", None)
    save_state(save.db, who, p)
    _release_brain(save, who)
    return {"op": "done", "who": who, "id": p.get("pid"), "name": p.get("title"), "act": g}

# ── the prompt ───────────────────────────────────────────────────────────────────────────────────────
def current(save, who):
    """INTENT · the open aim as a synthetic one-step for callers that still read `(p, step)` (the brain menu)."""
    if not ENABLED:
        return None, None
    p = state(save.db, who)
    if not p:
        return None, None
    g = goal_of(p)
    return (p, {"kind": "act", "act": g, "turns": 1}) if g else (p, None)


def _intent_row(save, a, p: dict) -> str:
    """One aim, one line: who → whom, the aim, why, who must finish, its state and the hard gates. No step, no lookahead."""
    g = goal_of(p)
    target = p.get("target") or PC
    tname = save.name(PC) if target == PC else save.name(target)
    aim = f"{TIER_TH.get(tier_of(g), '')} ({g})" if g else "—"
    bits = [f"{save.name(a)} → {tname}: เป้า = {aim}"]
    why = str(p.get("why") or "").strip()
    if why:
        bits.append(f"เพราะ = {why[:60]}")
    need = peak_need(g) if g else set()
    if need:
        side = {"doer": "ผู้กระทำ", "receiver": "ฝ่ายรับ"}
        bits.append("รอ = " + " + ".join(side[x] for x in sorted(need)) + "เสร็จ")
    if p.get("goal_wait"):
        bits.append("สถานะ = ท่าเป้าเล่นแล้ว ยังไม่ครบเงื่อนไขเสร็จ")
    elif p.get("aim_played"):
        bits.append("สถานะ = ถึงเป้าแล้ว")
    else:
        bits.append("สถานะ = ยังไม่ถึงเป้า")
    gates = "หยุดเมื่อผู้เล่นสั่ง"
    if g == "anal":
        gates += " · anal ต้องมี lead/history"
    bits.append(f"ประตู = {gates}")
    return " · ".join(bits)


def aud_lines(save, present, now_min: int) -> list:
    """[PLAN] lines for the Auditor — the aim of each person here. The HOW of this turn is the Auditor's to choose."""
    if not ENABLED:
        return []
    rows = []
    for a in [x for x in present or [] if x and x != PC][:MAX_IN_SCENE]:
        p = state(save.db, a)
        if p:
            rows.append(_intent_row(save, a, p))
    return rows


def drive_lines(save, present, now_min: int) -> list:
    """[PLAN] lines for the Narrator — the same aims, with no step to obey."""
    if not ENABLED:
        return []
    rows = []
    for a in [x for x in present or [] if x and x != PC][:MAX_IN_SCENE]:
        p = state(save.db, a)
        if p:
            rows.append(_intent_row(save, a, p))
    return rows


def view(db) -> dict:
    """{who: {title, target, goal, why, state, scene_n, status}} — read-only, for the book / the Wingman. INTENT: no steps."""
    if not ENABLED:
        return {}
    from .scene import Save
    out, save = {}, Save(db)
    for fp in (Path(db) / "Actors").glob("*/plan_play.json"):
        who = fp.parent.name
        try:
            p = (read(fp, {}) or {}).get("plan") or {}
        except Exception:
            continue
        if p:
            g = goal_of(p)
            status = ("waiting" if p.get("goal_wait") else
                      "played" if p.get("aim_played") else "open")
            out[who] = {"title": p.get("title"), "target": p.get("target"), "state": p.get("state"),
                        "goal": g, "why": p.get("why"), "scene_n": p.get("scene_n"),
                        "now": TIER_TH.get(tier_of(g), g) if g else "",
                        "status": status,
                        "step": 0, "n": 0, "steps": [], "lookahead": [],
                        "progress": p.get("progress"), "halt": p.get("halt")}
    return out
