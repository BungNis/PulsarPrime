"""Turn stages 1-2: skips, offscreen care, recall, lore

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import bodies
from . import brain as BRAIN
from . import cutaway as CUT
from . import intim as INTIM
from . import knows as KNOWS
from . import lifecycle as LIFECYCLE
from . import lifeevents as LIFEEV
from . import media as MEDIA
from . import poses as POSES
from . import postcheck
from . import restraint as RESTRAIN
from . import sneak as SNEAK
from . import store
from . import tiers as TI
from .beat import registry as REG
from .brain.sources import social as SOCIAL
from .prompt import build as PB
from .prompt import recall as RK
from .scene import PC
from .scene import read as save_read
from .scene import write as save_write
import re
from web.engine._host import TURN as H

# ── moved code ──
SPLIT_MIN, HOME_MIN = 180, 300                           # FB8 Q2 · 3 h+ they part · Q3 · 5 h+ the PC is back home


def skip_splits(tc, away) -> bool:
    """FB8 P1 · the player's own skip (table-read or the morning landing) of SPLIT_MIN or more, the camera on the PC."""
    return not away and int(getattr(tc, "skip_min", 0) or 0) >= SPLIT_MIN


def skip_keep(tc, present0) -> list:
    """Who stays with the PC through the skip without asking (Q6): someone asleep beside the PC who sleeps too — they
    wake together. Everyone else lives their own day; the Auditor may bring one back ([SKIP_SPLIT] → plan.stay)."""
    pc_asleep = BRAIN.is_asleep((store.load(tc.save.db, "actor", PC) or {}).get("values"))
    if not pc_asleep:
        return []
    return [a for a in present0 if a != PC and BRAIN.is_asleep((store.load(tc.save.db, "actor", a) or {}).get("values"))]


SNEAK_LAND_BEFORE = 30                                    # FB8 Q8 · they come in half an hour before the waking time


def skip_pre(host, tc):
    """FB8 · before the clock moves on the player's own skip (≤ a day — longer ones take the window), PC awake:
    P2 (Q3) · a day of HOME_MIN+ ends at home (skipper.go_home's rule) — decided first, so the night is slept THERE ·
    P5 (Q8/Q11) · a skip that sleeps a night (≥ 5 h, crossing 22:00 → 06:30) rolls the sneak ONCE for that sleep at the
    landing minute (wake_at − 30): a hit stops the skip there, the PC still asleep, and the turn ends on the usual
    watch/skip question. → the minutes to move instead (a hit) · None = the ordinary skip."""
    save = tc.save
    if getattr(tc, "skip_plan", None) or CUT.away(getattr(tc, "cut", None)):
        return None
    if BRAIN.is_asleep((store.load(save.db, "actor", PC) or {}).get("values")):
        return None
    minutes = int(host.peek_skip(tc.index, tc.player_input) or 0) if hasattr(host, "peek_skip") else 0
    t0 = host.abs_min(tc.index)
    tc.with_before_skip = save.present(save.here())
    if minutes >= HOME_MIN:
        from . import skipper as SKP
        home = SKP.go_home(save, t0)
        if home:
            host.record({"tag": "v2_skip_home", "turn": tc.turn, "to": home})
    if minutes < HOME_MIN or getattr(tc, "says_no_sleep", False) or not INTIM.mature(save):
        return None
    day, m = divmod(t0, 1440)
    land = day * 1440 + int(SNEAK.table().get("wake_at", 420)) - SNEAK_LAND_BEFORE
    if land <= t0:
        land += 1440
    night = 1320
    sleep_at = t0 if (m >= night or m < int(SNEAK.table().get("wake_at", 420))) else day * 1440 + night
    if not (sleep_at + 120 <= land < t0 + minutes) or SNEAK.rolled(save.db, tc.turn):
        return None
    SNEAK.mark_rolled(save.db, tc.turn)
    targets = SNEAK.sleepers(save, land, pc_asleep=True)
    r = SNEAK.roll(save, land, tc.turn, targets)
    host.record({"tag": "v2_sneak_roll", "turn": tc.turn, "kind": "skip", "hit": (r or {}).get("npc"),
                 "target": (r or {}).get("target"), "pct": (r or {}).get("pct"), "land": land, "asked": minutes})
    if not r or (r.get("target") or PC) != PC:
        return None                                       # only a visit to the PC stops the PC's skip
    tc.skip_sneak, tc.skip_cut = r, {"why": "sneak", "npc": r["npc"], "asked": minutes}
    return land - t0


def skip_in_hold(host, tc) -> bool:
    """FB8 P5 (Q5) · the PC asleep and someone came in (the hold): a skip now does not jump past them — the clock stays,
    the PC half-wakes to them still at it, and what the PC does is the player's (the wake-word rule stays)."""
    save = tc.save
    if not getattr(tc, "time_est", None) and not ((tc.skip and tc.skip[2]) or getattr(tc, "morning_min", None) or getattr(tc, "skip_order", False)) \
            or not SNEAK.watching(save.db):                # 12-11 BARESKIP · a bare "ข้ามเวลา" waits in the hold too
        return False
    if not BRAIN.is_asleep((store.load(save.db, "actor", PC) or {}).get("values")):
        return False
    npc = SNEAK.watch_npc(save.db)
    tc.skip, tc.morning_min, tc.skip_min, tc.skip_order = None, None, 0, False
    tc.time_est = None                                 # PLAYAID T · the estimate waits in the hold too
    tc.skip_held = {"npc": npc}
    if npc:
        pc, nn = save.name(PC), save.name(npc)
        if SNEAK.says_wake(tc.player_input, director=True):   # the line's own wake word wakes them (the old rule)
            beat = f"{pc}ตื่นขึ้นมาพบว่า{nn}ยังลงมือกับ{pc}อยู่ · ปฏิกิริยาของ{pc}เป็นของผู้เล่น"
        else:
            beat = f"{pc}เริ่มรู้สึกตัวครึ่งหลับครึ่งตื่น ขณะ{nn}ยังลงมือกับ{pc}อยู่ — ยังไม่ตื่นเต็มที่ · ปฏิกิริยาของ{pc}เป็นของผู้เล่น"
        tc.forced.append((f"sneak_hold:{npc}", beat, (nn, "ตื่น", "รู้สึกตัว")))
    host.record({"tag": "v2_skip_held", "turn": tc.turn, "npc": npc})
    return True


def skip_together(tc, raw, bc) -> list:
    """TRUEHEART 12-27 · "I keep watch with both of them until two" (ยานขนส่ง T186): the skip had sent them to bed, the plan had them
    beside the PC, and every label for them was refused as 'asleep in another room'. In the cast after [SKIP_SPLIT] = they
    spent it together: stay, awake, no walking in."""
    gone = [a for a in getattr(tc, "skip_left", None) or [] if a in tc.save.actors]
    got = [a for a in gone if any(isinstance(c, dict) and c.get("id") == a for c in raw.get("cast") or [])] if gone and isinstance(raw.get("cast"), list) else []
    if not got:
        return []
    st = raw.get("stay") if isinstance(raw.get("stay"), list) else []
    raw["stay"] = st + [a for a in got if a not in st]
    if isinstance(raw.get("ev"), list):
        raw["ev"] = {"always": raw["ev"]}
    ev = raw["ev"] if isinstance(raw.get("ev"), dict) else {}
    for p, xs in list(ev.items()):
        if isinstance(xs, list):
            ev[p] = [x for x in xs if not (isinstance(x, dict) and x.get("t") == "enter" and x.get("who") in got)]
    ev["always"] = ev.get("always") if isinstance(ev.get("always"), list) else []
    end = BRAIN.table()["asleep"]["end_event"]
    for a in got:
        if a not in bc.present:
            bc.present.append(a)
        if BRAIN.in_bed(tc.save.db, a, tc.now_min) and not any(isinstance(x, dict) and x.get("t") == "need" and x.get("who") == a for x in ev["always"]):
            ev["always"].append({"t": "need", "who": a, "act": end})
    raw["ev"] = ev
    return got


def skip_stay(host, tc):
    """FB8 P1 · the Auditor's plan.stay after [SKIP_SPLIT]: who spent the skip with the PC comes back to the PC."""
    for a in (tc.plan or {}).get("stay") or []:
        if a in (getattr(tc, "skip_left", None) or []) and a in tc.save.actors:
            tc.save.set_where(a, tc.save.here())
            bst = BRAIN.state(tc.save.db, a)
            if int(bst.get("bed_until") or 0) > int(getattr(tc, "now_min", 0) or 0):
                BRAIN.save_state(tc.save.db, a, {k: v for k, v in bst.items() if k != "bed_until"})
            tc.skip_stayed = (getattr(tc, "skip_stayed", None) or []) + [a]   # together the whole skip (GAZE G3 carry)
            host.record({"tag": "v2_skip_stay", "turn": tc.turn, "who": a})


NEWS_DAY = ("Turn", "news_day.json")


def spread_news(host, tc, now=None):
    """5E.3 · each day boundary since the last turn: big news passes along the social graph (knows.spread).
    `now` (W3): a long road made inside the turn walks the days it crossed before the away card is built (the next turn's
    pass then finds the marker already at today — the same days, once)."""
    save = tc.save
    fp = save.db.joinpath(*NEWS_DAY)
    last = int((save_read(fp, {}) or {}).get("day", tc.now_min // 1440))
    today = (tc.now_min if now is None else int(now)) // 1440
    for d in range(last + 1, today + 1):
        moved = KNOWS.spread(save, d, tc.seed)
        if moved:
            host.record({"tag": "v2_news", "turn": tc.turn, "day": d, "passed": moved})
            fs = KNOWS.facts(save.db)
            for f in {m[2] for m in moved}:
                INTIM.jealousy(save, fs[f], [m[1] for m in moved if m[2] == f], d, tc.turn, host.record)
        LIFECYCLE.day_pass(save, d, tc.seed, tc.turn, host.record)     # 5F.2 · births at term · old age
        LIFEEV.day_pass(save, d, tc.seed, tc.turn, host.record, now_min=tc.now_min if now is None else int(now))   # LIVINGWORLD W2 · life events of the people near the PC
        MEDIA.day_pass(save, d, host.record, tc.turn)                  # LIVINGWORLD W3 · big public news reaches the PC by the world's medium
    if last != today or not fp.exists():
        save_write(fp, {"day": today})


def think(host, tc, states) -> dict:
    """5D.4 ①-③ · each NPC here: their menu, scored, and who decides (the machine, or the Auditor in this same call)."""
    out = {}
    asleep = {a for a in tc.present if BRAIN.is_asleep((states.get(a) or {}).get("values"))}
    # a conversation goes on into the next turn — but not across hours the player skipped (live 5D b T13: the guard
    # 'attended' the PC at 22:00 after a skip from 19:00 instead of going to bed)
    talking = set() if tc.skip_min else last_talkers(tc.save)
    memo = {}
    tr, narrow = TI.tiers(tc.save), TI.table(tc.save.db).get("scene_sources") or {}
    for a in tc.present:
        m = BRAIN.Mind(tc.save, a, tc.now_min, seed=tc.seed, turn=tc.turn, values=(states.get(a) or {}).get("values"),
                       player_input=tc.player_input, present=[PC] + list(tc.present), asleep_ids=asleep, talking=talking, memo=memo,
                       tier=tr.get(a))
        only = narrow.get(tr.get(a))                    # 5.10 · a background extra: no social menu unless the PC turns to them
        d = BRAIN.decide(m, only=tuple(only) if only and not SOCIAL.addressed(m) else None)
        out[a] = d
        host.record({"tag": "v2_mind", "turn": tc.turn, "who": a, "mode": d["mode"], "reason": d["reason"], "pick": d["pick"],
                     "life": d["life"], "menu": [[o["key"], round(float(o["score"]), 2)] for o in d["options"]]})
    return out


def pursue_scan(host, tc) -> list:
    """APPROACH 11-13 · someone in this building wants a person in the scene enough to come looking — `can_pursue`
    (want ≥ 60 · same dwelling · not asleep/away/at their own hand/held by a scene) decides, and the top one starts
    the plan by the machine (no AI call). ④'s `plans_now` walks them into the room before the Narrator writes, so the
    prose shows them arriving; the step itself (touch/kiss) belongs to the next turn. One person per turn — a plan
    already under way toward the same target keeps the rest on hold (`can_pursue._pursue_busy`)."""
    from . import shortplan as SP, want as W
    save = tc.save
    here = save.where(PC)
    if not here:
        return []
    cand = []
    for a in save.npcs():
        if a in tc.present or not save.where(a):
            continue
        if not SP.same_dwelling(save, save.where(a), here):
            continue
        try:
            tgt = SP.can_pursue(save, a, tc.now_min)
        except Exception:
            tgt = None
        if not tgt:
            continue
        try:
            sc = int(W.score(save, a, tgt, tc.now_min))
        except Exception:
            sc = 0
        cand.append((sc, a, tgt))
    if not cand:
        return []
    cand.sort(key=lambda x: (-x[0], x[1]))
    _sc, who, tgt = cand[0]
    try:
        pl = SP.start_auto(save, who, tgt, tc.now_min, tc.turn)
    except Exception as ex:
        host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "error", "who": who,
                     "why": f"{type(ex).__name__}: {ex}"[:200]})
        return []
    if not pl:
        return []
    host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "start", "who": who, "id": pl.get("pid"),
                 "name": pl.get("title"), "why": "approach_scan", "target": tgt})
    try:
        b = H._badge(tc, who, "🎯", f"แผน: {pl.get('title')}")
        if b:
            tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]
    except Exception:
        pass
    return [(who, tgt)]


def restrain_now(tc) -> dict:
    """RESTRAIN (10-25) · {npc: restraint.state} for each adult here — what [INTIMACY] says before the plan (the pull of
    this turn's own seduction is told as 'level X or more = break'; the machine's state after the labels is restrain_after)."""
    save = tc.save
    if not INTIM.mature(save):
        return {}
    talking = set() if tc.skip_min else last_talkers(save)
    present = [PC] + list(tc.present)
    out = {}
    for a in tc.present:
        s = RESTRAIN.state(save, a, tc.now_min, present=present, talking=talking)
        if s:
            out[a] = s
    return out


def restrain_after(host, tc):
    """RESTRAIN · after the labels: this turn's seduction / drink (cues) → each adult's state, kept for the next turn's brain,
    lewd and card (rs) · a move to break is recorded."""
    save = tc.save
    if not INTIM.mature(save):
        return
    cues = RESTRAIN.cues_of(tc.ops)
    present = [PC] + list(tc.present_after)
    talking = set(last_talkers(save))
    for a in tc.present_after:
        if a == PC or a not in save.actors:
            continue
        s = RESTRAIN.state(save, a, tc.now_after, present=present, cues=cues, talking=talking)
        before = (getattr(tc, "restrain", None) or {}).get(a) or {}
        RESTRAIN.remember(save, a, s, tc.now_after)
        for op in tc.ops:                                # the label is the story's report (MARK M1) — never refused here;
            ev = op[1] if len(op) > 1 and isinstance(op[1], dict) else {}   # a forced act off the doer's style is made LOUD
            if op[0] == "sex" and ev.get("who") == a and ev.get("consent") in ("forced", "pressed") and ev.get("with") != a:
                st = RESTRAIN.style(save, a, ev.get("with"), tc.now_after, present)
                want = RESTRAIN.table()["styles"][st["style"]]["consent"]
                if ev["consent"] == "forced" and not (st["style"] == "ใช้กำลัง" and st["from"] == "author") or \
                        ev["consent"] == "pressed" and want not in ("pressed", "forced"):
                    host.record({"tag": "v2_restrain_mismatch", "turn": tc.turn, "who": a, "to": ev.get("with"),
                                 "consent": ev["consent"], "style": st["style"], "from": st["from"]})
        if s and (s["st"] != before.get("st") or s["st"] == "break"):
            host.record({"tag": "v2_restrain", "turn": tc.turn, "who": a, "to": s["to"], "st": s["st"], "margin": s["margin"],
                         "was": before.get("st"), "seduced": (cues["seduced"] or {}).get(a), "style": (s.get("style") or {}).get("style")})


def last_talkers(save) -> set:
    """Who spoke to the PC in the last turn's plan (cast `to` pc, or no `to`, with lines) — the conversation goes on."""
    try:
        import web.app as A
        t = A.all_logged_turns(save.db)
        plan = ((t[-1].get("auditor_output") or {}).get("v2") or {}).get("plan") or {} if t else {}
    except Exception:
        return set()
    return {c["id"] for c in plan.get("cast") or [] if c.get("id") and c.get("say") and c.get("to", PC) == PC}


FORCED = {"หลับ": ("{n}หลับไปเองเพราะง่วงจนทนไม่ไหว", ("หลับ",)),
          "กลั้นไม่อยู่": ("{n}กลั้นปัสสาวะไม่อยู่", ("กลั้น", "ราด", "ปัสสาวะ"))}
CRISIS = ("{n}มีอาการทางกายที่ไม่ได้ตั้งใจ (ตัวสั่น · หายใจไม่ทัน · ตัวแข็ง หรือเป็นลม) — ห้ามเป็นการตัดสินใจ",
          ("สั่น", "หายใจ", "ตัวแข็ง", "เป็นลม"))


def offscreen_care(host, tc, states: dict, gap_min: int, can, why: str):
    """STATUSCORE S2 (ค) · a stretch with no scene (the player's time skip · a journey) of at least
    needs_vitals.offscreen_care.min_minutes and shorter than the race's skip_care (that one lives the whole ordinary day
    already): each body looks after what it can here, once and quietly (bodies.offscreen_care). Recorded, never told."""
    oc = bodies.offscreen_table()
    lo = int(oc.get("min_minutes") or 0)
    if not lo or gap_min < lo:
        return
    for a, st in states.items():
        if gap_min >= bodies.care_min_minutes(st.get("race")) > 0:
            continue
        done = bodies.offscreen_care(tc.save.db, a, st, can, tc.seed)
        if done:
            host.record({"tag": "v2_offscreen_care", "turn": tc.turn, "who": a, "why": why, "gap_min": gap_min,
                         "events": done})


def take_events(tc, states):
    """3.5.1 + 10.6 · what the walk emitted since the last turn is handed over ONCE (Auditor) and cleared —
    left in state.json it would grow for the whole story and be re-announced every turn."""
    for a, st in states.items():
        for e in st.get("emitted") or []:
            ev = dict(e, who=a)
            tc.events.append(ev)
            # 4-i run b T40: "then Marta lost bladder control" was forced into the beats — an NPC's needs have no
            # feeder yet (no meals, no toilet: phase 5), so they only climb. Same rule as PB.BODY_SHOWN.
            if e.get("label") in FORCED and a in PB.BODY_SHOWN:
                txt, kw = FORCED[e["label"]]
                tc.forced.append((e["label"], txt.format(n=tc.save.name(a)), kw))
        if st.get("emitted"):
            st["emitted"] = []
            store.save(tc.save.db, st)
    pc = states.get(PC)
    if pc and pc["values"].get("mind.state") is not None and pc["values"]["mind.state"] <= 10:
        tc.forced.append(("crisis", CRISIS[0].format(n=tc.save.name(PC)), CRISIS[1]))


# W16 (10-10) · measured on DeepSeek: 8 of 12 ordinary turns ended on an NPC asking the PC back or standing waiting
# for an answer — every turn handed the ball back with a question and the story stopped moving ("คุยไม่จบ").
END_WAIT_WORDS = ("ถาม", "รอคำตอบ", "รอฟัง", "ยืนรอ", "นั่งรอ", "รออยู่", "รอดู", "?", "ask", "wait")


# W34 (10-15) · an end can hand the ball back with no question word: "ปล่อยให้เขาเป็นคนตัดสินใจ" · "รอว่าเขาจะพูดอะไร" ·
# "ไม่ขยับ ไม่ถอย". v1 [3-4]+[6]: people act on their own, the turn closes on the world moving. Ordinary scenes only —
# an intimate one keeps [INTIMACY]'s stage+consent as the only pace, so these never count there.
END_HAND = re.compile(r"รอ(?:ว่า|ให้|จน|ท่า)|ปล่อยให้.{0,40}?เป็น(?:คน|ฝ่าย)(?:ตัดสิน|บอก|เลือก|ตอบ|เริ่ม|พูด)|"
                      r"ไม่ขยับ.{0,12}ไม่(?:ถอย|ไป)|for (?:him|her|them|the pc) to (?:decide|choose|say|answer)|leaves? it to", re.I)


def end_waits(end, intimate: bool = False) -> bool:
    """The plan's `end` is someone asking the PC something / waiting on the PC's answer / handing the decision back."""
    e = str(end or "").lower()
    return any(w in e for w in END_WAIT_WORDS) or (not intimate and bool(END_HAND.search(e)))


def turn_intimate(tc) -> bool:
    """This turn was an intimate one — the same test sound_plan reads (a sex/arouse record, the intimacy outputs,
    an erotic or romantic tone)."""
    recs = getattr(tc, "recs", None) or []
    tone = (getattr(tc, "plan", None) or {}).get("tone") or {}
    return (any(r.get("tag") in ("v2_sex", "v2_arouse") for r in recs) or bool(getattr(tc, "intim_out", None))
            or bool({"erotic", "romantic"} & {tone.get("mode"), tone.get("sub")}))


def risk_level(tc) -> tuple:
    """2.5 — thin|thick, decided by the machine from signals, never by a model."""
    save = tc.save
    last = save_read(save.db.joinpath(*H.RISK_FILE), {}) or {}
    tc.last_end_wait = str(last.get("end") or "") if last.get("end_wait") else ""     # W16 · read by the Auditor's C
    tc.last_slip = last.get("slip") or {}                                              # V1IN B1 · both C layers
    why = []
    if last.get("moved"):
        why.append("moved_last_turn")
    if last.get("in_out"):
        why.append("in_out_last_turn")
    if tc.skip and tc.skip[2]:
        why.append("time_skip")
    low = tc.player_input.lower()
    if any(w in low for w in H.FIGHT_WORDS):
        why.append("fight_words")
    if any(w in low for w in H.INTIMATE_WORDS):
        why.append("intimate_words")
    open_req = [a for a in TI.crowd(save, tc.present)[0] if any(s in H.REQUIRED_ACTOR_SLOTS for s in save.open_slots(a))]   # 5.10 · not the background
    if any(s in H.REQUIRED_PLACE_SLOTS for s in save.open_slots(f"place:{tc.here}")):
        open_req.append(f"place:{tc.here}")
    if open_req:
        why.append("open_slot:" + ",".join(open_req))
    if int(last.get("thin_streak", 0) or 0) >= H.THIN_STREAK_MAX:
        why.append("thin_streak")
    return ("thick" if why else "thin"), why


# ── ② ─────────────────────────────────────────────────────────────────────────────────────────
def s2_recall(host, tc):
    tc.history = host.recent_turns(tc.auditor_hist_n)               # CLARITY5 C5 · five turns, not the host default 3
    found = host.recall(tc.player_input, tc.save, tc.here)          # [(turn, line)] — the v1 finder
    items, stats = RK.keep(tc.save.db, tc.here, found, host.recall_budget(),
                           k=(host.recall_keep_max() if hasattr(host, "recall_keep_max") else 0))   # COSTCUT P1 cap
    tc.recall_text = RK.render(items)
    tc.recall_stats = stats
    host.record({"tag": "v2_recall", "turn": tc.turn, **stats})
    s2_build(host, tc)
    s2_spine(host, tc)
    s2_lore(host, tc)


def s2_spine(host, tc):
    """V1IN A5 · the story spine for the turns before each caller's prose window (spine.py) — the Narrator's window is the
    anchored 4-7 turns, the Auditor's the last few ([RECENT])."""
    from . import spine as SP
    tc.spine = {"narrator": ("", ""), "auditor": ("", "")}
    log = getattr(host, "story_log", None)
    if not log:
        return
    turns = log()
    if not turns:
        return
    ws_n = host.window_start()
    recent = [t.get("turn") for t in tc.history] if getattr(tc, "history", None) else []
    ws_a = int(recent[0]) if recent else int(turns[-1].get("turn_id", 0) or 0) + 1
    tc.spine = {"narrator": SP.blocks(tc.save, turns, ws_n, "narrator"), "auditor": SP.blocks(tc.save, turns, ws_a, "auditor")}


def s2_build(host, tc):
    """V1IN A2 · v1's [FROM WORLD-BUILD]…: the author's own words in the build rooms that this turn's words touch — to the
    AUDITOR only (it decides WHAT, and can add a missing fact with a label first); the Narrator never sees them, so
    nothing the game does not hold gets written as fact. Kept append-only per scene like recall (layer B stays cached)."""
    from .wingman import chat as CH
    try:
        found = [(f"{r}:{at}", f"[{CH.ROOM_LABEL.get(r, r)} {at}] {sl}") for r, at, sl in CH.author_words(tc.save.db, tc.player_input)]
    except Exception:
        found = []
    items, stats = RK.keep(tc.save.db, tc.here, found, CH.CROSS_BUDGET * len(CH.ROOM_LABEL), file=RK.BUILD_KEEP_FILE)
    tc.build_text = (CH.AUTHOR_WORDS_HEAD + "\n" + "\n".join(ln for _k, ln in items)) if items else ""
    if found or items:
        host.record({"tag": "v2_build_words", "turn": tc.turn, **stats})


def s2_lore(host, tc):
    """แผนวิงแมนคุยได้ K4 · the world-book entries this scene touches (the core ones ride in layer A) — append, never
    drop, within the scene (lore.keep). Names of the scene: the place and every place it sits in, the people here,
    their races as the world calls them."""
    from . import lore as LORE, races as RACES
    save = tc.save
    names, pid, seen = [], tc.here, set()
    while pid and pid not in seen and pid in save.places:
        seen.add(pid)
        names.append((save.places[pid] or {}).get("name") or pid)
        pid = (save.places[pid] or {}).get("parent")
    for a in [PC] + list(tc.present):
        c = save.actors.get(a) or {}
        names.append(save.name(a))
        if c.get("race"):
            names.append(RACES.name(save.db, c["race"]))
    found = LORE.hits(save.db, names=names, said=tc.player_input)
    ids, stats = LORE.keep(save.db, tc.here, found)
    tc.lore_text = LORE.scene_block(save.db, ids)
    host.record({"tag": "v2_lore", "turn": tc.turn, **stats})


# ── ③ ─────────────────────────────────────────────────────────────────────────────────────────
def last_pos(rec) -> dict:
    """10-16 DRESS ข้อ B · each person's newest posture over the recent turns {id: (pos, turn)} — derived from the plans in
    the log (cast `pos` · the PC's `pc_pos`), never stored, so undo needs nothing. The planner used to re-decide every
    posture from 700 characters of prose: the save 'ไซไฟแฟนตาซี 2' had เนบิวล่า stand (T6), sit again (T7) and "stand up
    from the chair for the first time" (T8)."""
    out = {}
    for t in rec:
        for a, p in (t.get("pos") or {}).items():
            if p:
                out[a] = (str(p), t.get("turn"))
    return out


def said_prep(host, tc):
    """10-13 SAID · ข: the lines each person here already said (their planned `say`, last SAID_BACK turns) and the วรรค the
    prose keeps rewriting — for the Auditor, who plans the next lines (T16-T19: the same two lines planned four times)."""
    rec = host.recent_turns(max(postcheck.SAID_BACK, postcheck.WAK_BACK)) if hasattr(host, "recent_turns") else []
    said = {}
    for t in rec[-postcheck.SAID_BACK:]:
        for a, lines in (t.get("said") or {}).items():
            said.setdefault(a, [])
            said[a] += [x for x in lines if x and x not in said[a]]
    tc.said_recent = {a: v for a, v in said.items() if a in tc.save.actors and v}
    names = [tc.save.name(a) for a in tc.save.actors] + [tc.save.name("pc")]
    tc.worn_auditor = postcheck.worn_waks([t.get("narrator") or "" for t in rec], names)
    tc.last_pos = last_pos(rec)
    # POSES · the player's own words for a pose / how / where it lands — locked onto the PC's labels at ④ (sex_op)
    tc.pose_pick = (POSES.player_pick(tc.player_input, tc.save.db)
                    if getattr(tc, "player_input", "") and (getattr(tc.save, "meta", None) or {}).get("mature") is True else {})


def _recall_request(raw, cap: int = 2) -> list:
    """PLAYAID R (12-16) · the Auditor's own ask for past detail instead of a plan: [{"q","p","why"}] sorted by p.
    Only a reply with a `recall` list and NO plan shape — a plan is never delayed by a recall ask."""
    if not isinstance(raw, dict) or REG.plan_ok(raw):
        return []
    qs = raw.get("recall")
    if not isinstance(qs, list):
        return []
    out = []
    for x in qs:
        if isinstance(x, str):
            q, p, why = x.strip(), 0.5, ""
        elif isinstance(x, dict):
            q = str(x.get("q") or x.get("query") or "").strip()
            try:
                p = max(0.0, min(1.0, float(x.get("p", 0.5))))
            except Exception:
                p = 0.5
            why = str(x.get("why") or "")[:120]
        else:
            continue
        if q:
            out.append({"q": q[:240], "p": p, "why": why})
    out.sort(key=lambda r: -r["p"])
    return out[:max(1, int(cap))]
