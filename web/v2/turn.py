"""v2 2.2-2.3 · one play turn, stages ⓪-⑧ (docs/plans/v2 เฟส 2 · ลำดับเทิร์นใหม่).

    ⓪ receive     snapshot FIRST (phase 0) · split a stated time skip
    ① world       clock (a stated skip only) · walk who the turn looks at · who is here / may enter · thin|thick
    ② recall      the v1 finder, unchanged · kept per scene, appended, never dropped (2.6.3)
    ③ 🤖 Auditor  the Beat Plan · one retry · the machine's thin plan after two failures (2.4.5)
    ④ apply       check labels · roll ok|fail · labels → ops → the calculator / where / fills · clock
    ⑤ 🤖 Narrator streams the plan · a failed Narrator rolls the whole turn back (2.3.1)
    ⑥ postcheck   by machine, recorded, never rewrites the prose
    ⑦ Tagger      v1 tags + the last net for "first seen, then locked" — its write is epoch-guarded
    ⑧ record      log_turn (the v1 transcript, recall index, undo) · background jobs

run_turn is a generator of SSE event dicts in the v1 wire shape (auditor_start · auditor_ok ·
auditor_fail · narrator_chunk · narrator_restart · done), so play.html plays a v2 save unchanged.

Everything outside web/v2 comes through `host` (built in web/app.py): this module never imports Flask
or the app, so every stage can be driven by a test with a stub host. Each stage takes and returns the
one TurnCtx and never reads another stage's files itself; each is timed (`v2_stage`).
"""
import difflib
from fractions import Fraction
import json
import re
import time
from pathlib import Path

from . import bodies, postcheck, store
from . import body as BODY
from . import bodysign as BS
from . import death as DEATH
from . import dedupe as DD
from . import goods as GOODS
from . import items as ITEMS
from . import skills as SK
from . import tiers as TI
from . import looks as LOOKS
from . import reveal as RV
from . import rel as REL
from . import emo as EMO
from . import brain as BRAIN
from .brain.sources import social as SOCIAL
from . import goals as GOALS
from . import persona as PERSONA
from . import life as LIFE
from . import knows as KNOWS
from . import skipper as SKIP
from . import farplace as FAR
from . import whois as WHO
from . import verdict as VERDICT
from .beat.types import timejump as TJ
from . import gate as GATE
from . import intim as INTIM
from . import lifecycle as LIFECYCLE
from . import lifeevents as LIFEEV
from . import media as MEDIA                               # LIVINGWORLD W3
from . import tidings as TIDINGS                           # LIVINGWORLD W3
from . import quest as QUEST                               # QUEST Q2 (12-28)
from . import speech as SPEECH
from . import atlas as ATLAS
from . import schedule as SCH
from . import realm as REALM
from . import law as LAW
from . import factions as FACT
from . import population as POP
from . import shadow as SHADOW                            # LIVINGWORLD W1
from . import powers as POWERS
from . import tally as TALLY
from . import mess as MESS                              # VOICEPLAY V3 · scene counter · inside · mess
from . import peakcatch as PEAKCATCH                    # PEAKCATCH 12-07 · a finish the prose wrote, booked after
from . import sneak as SNEAK
from . import affair as AFFAIR                           # AFFAIR 12-30
from . import cutaway as CUT
from . import lewd as LEWD
from . import away as AWAY
from . import restraint as RESTRAIN
from . import poses as POSES
from . import depth as DEPTH
from . import joined as JOINED
from . import unlock as UNLOCK
from .beat import registry as REG
from .prompt import build as PB
from .prompt import recall as RK
from .reasons import Collector
from .scene import Save, PC, write as save_write, read as save_read

FIGHT_WORDS = ("ต่อย", "ชก", "ผลัก", "เตะ", "หมัด", "แทง", "ฟัน", "ยิง", "ต่อสู้", "ทำร้าย", "โจมตี", "บิดแขน",
               "บิด", "ขวาง", "ฆ่า", "attack", "punch", "fight", "stab", "shoot", "kick")
INTIMATE_WORDS = ("กอด", "จูบ", "แตะไหล่", "แตะ", "ลูบ", "จับมือ", "โอบ", "หอมแก้ม", "ซบ", "kiss", "hug", "caress")
REQUIRED_ACTOR_SLOTS = ("hair", "build", "clothes")      # an open one of these on someone here → thick
REQUIRED_PLACE_SLOTS = ("light",)
THIN_STREAK_MAX = 3                                        # 2.5: never more than 3 thin turns in a row
RISK_FILE = ("Turn", "risk.json")
WHERE_FILE = ("Turn", "where.json")                 # STABLE 1c · where the game has the PC + who the plan lost (the top bar)
ROLLBACK_TEXT = ("⚠️ ผู้เล่าไม่ตอบ — เทิร์นนี้ถูกยกเลิกทั้งเทิร์น สถานะกลับเป็นเหมือนก่อนส่งแล้ว "
                 "ลองส่งข้อความเดิมอีกครั้งได้เลย")


class TurnCtx:
    """The one bag a turn's stages hand along. Plain attributes, set by the stage that owns them."""

    def __init__(self, player_input: str, turn: int, index: dict, save: Save):
        self.player_input = player_input
        self.turn = int(turn)
        self.index = index
        self.save = save
        self.seed = ""
        self.stage_secs = {}
        # ①
        self.skip = None                 # (forced, landing, saw_skip, kind) from the v1 parser
        self.skip_min = 0
        self.now_min = 0
        self.here = ""
        self.present, self.eligible = [], []
        self.words = {}
        self.events = []
        self.near_death = None           # 3.7 · reason when ④ ends with the PC at the edge                 # one-time body/walker events since the last turn (healed · infected · หลับ …)
        self.forced = []                 # beats the plan MUST hold (3.5.1) — [(key, text, keywords)]
        self.risk, self.risk_why = "thin", []
        # ②
        self.history = []
        self.recall_text = ""
        self.recall_stats = {}
        self.lore_text = ""              # K4 · the world book this scene touches (layer B)
        self.auditor_hist_n = 5            # CLARITY5 C5 · the Auditor saw 3 turns of 700-char tails — not enough to
                                           # catch that the player just answered a question two turns back
        # ③
        self.auditor_raw = None
        self.auditor_tries = 0
        self.checked = None              # REG.check_plan result
        self.plan = None
        self.fallback = False
        # ④
        self.path = "ok"
        self.roll = None
        self.mid_text = ""
        self.ops, self.change_lines = [], []
        self.here_after = ""
        self.present_after = []
        self.skip_left = []
        self.skip_sneak = self.skip_cut = self.skip_held = self.with_before_skip = None
        self.now_after = 0
        self.elapsed_min = 0
        self.words_after = {}
        self.cast_seen = []
        self.forbid_line = ""
        self.lang = "Thai"
        self.directive = "none"
        self.layout = "anchored"
        # ⑤
        self.narration = ""
        self.partial = ""                # prose already on the player's screen (for Stop mid-stream)
        self.narr_tries = 0
        self.rolled_back = False
        # ⑥
        self.post = {}
        # phase 4
        self.skill_ups = []              # [{"name", "band"}] — a floating line on screen, never narrated (13.4)
        self.refused = []                # sentences that replaced mid (4.4)
        self.shown = []                  # (owner, what) a label touched this turn — the Narrator sees those bag items
        self.money_shown = False
        # phase 5
        self.revealed = []               # people whose name/fact the PC learned this turn (⑥ does not count it as a leak)
        self.styles = {}                 # 5B · speaker → the style ④ picked (⑥ checks the prose against it)
        self.minds = {}                  # 5D · NPC here → the brain's decision at ① (the menu rides in [MIND])
        self.brain = []                  # 5D · how each pick went at ④ (followed · ai_pick · other · not_in_cast …)
        # phase 6
        self.travel = None               # 6A.2 · {"to", "min", "by", "legs"} — the PC's way this turn, by the machine
        self.sched = {}                  # 6B · SCH.tick at ①: due · force · expired · near
        self.skip_plan = None            # 6C · {t0, minutes, choice} — a mid/long skip the player answered the window for
        self.skip_res = None             # 6C · skipper.run's result (the news card rides in the log)
        self.crowd = []                  # 6D.4 · who is around here (made when looked at) — [{slot, th, look …}]
        self.locals = []                 # LIVINGWORLD W1 · the regulars of this place nobody has met (shadow rows, ≤ 8) — [LOCALS]
        self.crimes = []                 # 6D.2 · crimes committed this turn (ledger rows)
        self.power_lines = []            # 6E · what a power showed / did — the machine's words for the Narrator


def _timed(host, tc, name, fn):
    t0 = time.perf_counter()
    try:
        return fn()
    finally:
        tc.stage_secs[name] = round(time.perf_counter() - t0, 4)
        host.record({"tag": "v2_stage", "turn": tc.turn, "stage": name, "secs": tc.stage_secs[name]})


# ── ⓪ ─────────────────────────────────────────────────────────────────────────────────────────
def s0_receive(host, tc):
    host.snapshot(tc.turn)                     # before anything of this turn writes (phase 0 0.5.2)
    from .cosmos import pinaddr                # STARTPIN 12-22 · the worlds the author's places stand on are places too (after the snapshot: an undo takes them back)
    pinaddr.ensure(tc.save, tc.turn, host.abs_min(tc.index))
    tc.skip = host.parse_skip(tc.player_input, now_clock=host.abs_min(tc.index) % 1440)   # TSKIP · soft/wake need the hour
    tc.carry_on = SNEAK.is_carry_on(tc.player_input)    # 10-19 SNEAKOUT SO4 · /เล่นต่อ: the player adds nothing
    # 12-11 BARESKIP · "ข้ามเวลา" alone: the table cannot read it → the Auditor is told to land it ([SKIP_ORDER]) and the
    # machine lands it itself when no `time` label comes back (s1 clock gate below)
    tc.skip_order = bool(TJ.bare_order(tc.player_input)) and not (tc.skip and tc.skip[2])
    # PLAYAID T (12-16) · an unmeasured skip ("เวลาผ่านไปจนงานเสร็จ" / "หลายชั่วโมง") is not priced by the table's round
    # default: the Auditor estimates the minutes from the scene and the engine clamps it through the same gate.
    tc.time_est = None
    if tc.skip and tc.skip[2] and not tc.skip[1] and tc.skip[3] in ("bare", "vague"):
        try:
            from web.engine.clock import time_span_min
            _mins = int(time_span_min(tc.skip[0]) or 0)
        except Exception:
            _mins = 0
        if 0 < _mins <= 1440:                       # short skips only — a longer jump keeps the skipper path
            tc.time_est = {"kind": tc.skip[3], "table": tc.skip[0], "fallback": _mins}
            tc.skip = None
    # 10-19 CUTAWAY · where the camera is this turn (enter · cut · back · pc · none) — after the snapshot: an undo gives it back
    tc.cut = CUT.decide(tc.save, tc.player_input, tc.turn, carry=tc.carry_on)
    # SLEEPSKIP 11-08 · the player's own sleep words, read once: "slept through it" (whole gap asleep, wake at its
    # end) and "did not sleep" (the automatic night is skipped). A skip is the only turn that uses them.
    _names = [v for a in tc.save.npcs() for v in CUT._variants(tc.save, a)]
    tc.said_sleep = SNEAK.says_sleep(tc.player_input, names=_names)
    tc.says_no_sleep = SNEAK.says_no_sleep(tc.player_input)
    if tc.cut["mode"] == "back" or (tc.cut.get("note") and tc.player_input.strip().startswith("/")):
        tc.carry_on = True                              # /กลับ picks the PC up where they were · a / command that found no one
    tc.clock0 = host.abs_min(tc.index)                  # GAZE G3 · the minute the turn began (a stated skip moves it at ①)
    tc.here0 = tc.save.here()                           # LIVINGWORLD W3 · where the PC stood when the turn began (a skip may take them home)
    # SNEAKOUT ข้อ ง · asleep + "วันต่อมา" with no hour (or a morning word) → the clock lands on the morning, not +1440
    st = store.load(tc.save.db, "actor", PC) or {}
    tc.morning_min = SNEAK.morning_minutes(tc.skip, tc.player_input, host.abs_min(tc.index)) \
        if BRAIN.is_asleep(st.get("values")) and not tc.carry_on else None
    if tc.morning_min:
        tc.skip = ({"minutes": tc.morning_min}, "", True, "morning")


# ── ① ─────────────────────────────────────────────────────────────────────────────────────────
def s1_world(host, tc, collector):
    save = tc.save
    tc.seed = save.seed()
    # PEEK P1a · a hand armed on the label turn (the walk to the room) begins at this turn's first minute — before a stated
    # skip moves the clock, so the skip's minutes count toward it
    for a, frm, until in INTIM.solo_arm(save, host.abs_min(tc.index), tc.turn):
        host.record({"tag": "v2_solo_arm", "turn": tc.turn, "who": a, "from": frm, "until": until})
    if INTIM.mature(save):                              # WANT W5 · a sneak on an NPC nobody watched: its time is up → off the page
        SNEAK.npc_due(save, host.abs_min(tc.index), tc.seed, tc.turn, record=host.record)
        cut0 = getattr(tc, "cut", None) or {}
        sw = SNEAK.npc_for(save.db, cut0.get("npc")) if CUT.away(cut0) else None
        if sw:                                          # the player switched the view to it: this turn writes it
            if not sw["watched"] and INTIM.weak_stay(save, sw["npc"], save.where(sw["target"]), host.abs_min(tc.index)):
                SNEAK.npc_mark(save.db, sw["id"], done=True)      # FACEHAB H2 12-12 · weak legs: the sneak never starts (cutaway view stays off it)
                host.record({"tag": "v2_tremor_hold", "turn": tc.turn, "who": sw["npc"], "path": "sneak_view"})
                sw = None
            if sw and not sw["watched"]:
                SNEAK.npc_mark(save.db, sw["id"], watched=True)
                if save.where(sw["npc"]) != save.where(sw["target"]) and save.where(sw["target"]):
                    save.set_where(sw["npc"], save.where(sw["target"]))
                tc.forced.append((f"sneak_npc:{sw['npc']}", f"{save.name(sw['npc'])}ย่องเข้าหา{save.name(sw['target'])}ที่หลับอยู่ "
                                  f"และลงมือกับ{save.name(sw['target'])}ที่ยังหลับ (ป้าย sex who={sw['npc']} with={sw['target']} consent=asleep)",
                                  (save.name(sw["npc"]),)))
            tc.sneak_npc_watch = sw
        cam = cut0.get("npc") if CUT.away(cut0) else ""  # AFFAIR 12-30 · the ones the player marked: time up → off the page · switched to → begins here
        AFFAIR.due(save, host.abs_min(tc.index), tc.seed, tc.turn, keep=cam or "", record=host.record)
        beat = AFFAIR.watch(save, cam, tc.turn, record=host.record) if cam else None
        if beat:
            tc.forced.append(beat)
        for t in SNEAK.npc_tell(save.db):               # …the PC asleep in that room woke and saw it
            tc.forced.append((f"sneak_npc_tell:{t['npc']}", f"{save.name(PC)}สะดุ้งตื่นกลางดึก เห็น{save.name(t['npc'])}อยู่กับ"
                              f"{save.name(t['target'])}ที่หลับอยู่ (เกิดขึ้นไปแล้ว — เขียนสิ่งที่ {save.name(PC)} เห็นและได้ยิน · "
                              "ปฏิกิริยาของ PC เป็นของผู้เล่น)", (save.name(t["npc"]),)))
    if skip_in_hold(host, tc):                           # FB8 P5 (Q5) · watching someone come in: the skip waits
        pass
    elif getattr(tc, "morning_min", None):              # SNEAKOUT ข้อ ง · the sleeper's night ends on the morning
        host.add_minutes(tc.index, tc.morning_min)
        tc.skip_min = tc.morning_min
    elif tc.skip and tc.skip[2] and tc.skip_res is None:   # the player stated a skip → the clock moves NOW, so the
        cut = skip_pre(host, tc)                         # FB8 P2/P5 · home first · a sneak in the night stops it short
        if cut is not None:
            host.add_minutes(tc.index, cut)
            tc.skip_min = cut
        else:
            tc.skip_min = host.advance_clock(tc.index, "skip", "none", tc.player_input)   # planner sees after (6C)
    tc.now_min = host.abs_min(tc.index)
    away = CUT.away(getattr(tc, "cut", None))
    tc.here = save.where(tc.cut["npc"]) if away else save.here()       # CUTAWAY CV3 · the scene is where the camera is
    if not away:
        ATLAS.learn(save, place=tc.here, how="been", t_min=tc.now_min)    # 6A.5 · the fog lifts where the PC stands
    SCH.seed_from_v1(save.db, tc.now_min)                                # 6B · an older save's appointments → cards, once
    tc.sched = SCH.tick(save, tc.now_min, tc.turn, host.record)          # 6B.4 · due · past grace · near
    from . import plot as PLOT                                           # 8E · story beats: fired · stand-in · cancel · lapse
    tc.plot = PLOT.tick(save, tc.now_min, tc.turn, tc.sched, host.record)
    for c in tc.sched["force"]:                                          # past its grace: the machine places it (3.5.1 shape)
        line = f"ถึงเวลาแล้ว: {c['what']}" + (f" — {c['on_due']['text']}" if (c.get("on_due") or {}).get("text") else "")
        if c.get("plot"):                                                # PLOTFIX · the event, not its signs (live: only a tilting plane)
            line = _story_line(save, c)
        tc.forced.append((f"appt:{c['id']}", line, SCH.keywords(c["what"])))
    # 5E.1 · everyone the PC is not with lives on to now (by tier) — before the scene is read, so who is here, next
    # door or asleep follows their day, not the last time the PC saw them
    present0 = save.present(tc.here)
    keep = present0
    if skip_splits(tc, away):                                              # FB8 P1 · a skip of 3 h+: they live on too
        was = getattr(tc, "with_before_skip", None)
        present0 = list(was) if was is not None else present0              # P2 · who was with the PC before going home
        keep = skip_keep(tc, present0)
    tc.offscreen = LIFE.walk_offscreen(save, tc.now_min, tc.seed, tc.turn, exclude=keep, record=host.record)
    if keep is not present0:
        tc.skip_left = [a for a in present0 if a not in keep and save.where(a) != tc.here]
        host.record({"tag": "v2_skip_split", "turn": tc.turn, "skip_min": int(tc.skip_min or 0), "kept": list(keep),
                     "left": [[a, save.where(a)] for a in tc.skip_left]})
    spread_news(host, tc)
    # 6D · the realm (factions · towns · the world) to the start of today, then the law: a crime whose news reached
    # the holder's people since the last turn is reported now (bounty · standing)
    REALM.catch_up(save, tc.now_min, tc.seed, host.record)
    LAW.sync(save, tc.now_min, tc.turn, host.record)
    tc.present = save.present(tc.here)
    # 5.10 · capped, main first · 6A · only who can step in NOW (the town gate shut at night keeps the forest out)
    tc.eligible = TI.near(save, [a for a in save.eligible(tc.here)
                                 if ATLAS.can_step(save, save.where(a), tc.here, who=a, t_min=tc.now_min)
                                 and not BRAIN.in_bed(save.db, a, tc.now_min)    # 10-20 · asleep / sent to bed: not on [ELIGIBLE]
                                 and not AWAY.until(save.db, a, tc.now_min)])   # 10-20 AWAY · out on an errand till then
    states = bodies.walk_all(save.db, save.actors, [PC] + tc.present, tc.now_min, tc.seed, collector, care=True,   # 3-h/SLEEPSKIP: a ≥5 h gap lives its ordinary life
                             sleep_through={PC} if getattr(tc, "said_sleep", False) else (),
                             no_sleep={PC} if getattr(tc, "says_no_sleep", False) else (),
                             night_sleep={PC})            # the PC's night; an NPC's sleep is its place/schedule, not a flag
    offscreen_care(host, tc, states, int(tc.skip_min or 0), bodies.place_can(save, tc.here), "skip")   # STATUSCORE S2 (ค)
    tc.words = {a: bodies.words(st) for a, st in states.items()}
    tc.told = {a: bodies.told(st) for a, st in states.items()}        # STATEALL · the Auditor's [STATE] (report policy)
    take_events(tc, states)
    tc.states_pre = states
    # 10-18 SNEAK SN5 · asleep at the turn's start: the player's line wakes the PC only with a wake word (wake_say.json) —
    # no such word = still asleep, whatever else the line says (เจ้านาย ② ค) · the PC asleep sees and learns nothing (③)
    tc.pc_slept_pre = PC in states and BRAIN.is_asleep((states[PC] or {}).get("values"))
    held = SNEAK.watching(save.db)
    # SNEAKOUT SO3 · in the held sleep the line directs the scene (the NPC may stand up, push the door) — only a plain waking
    # word wakes the PC there · FB8 Q5: a skip typed in the hold no longer ends it (skip_in_hold zeroed skip_min)
    tc.wakes = tc.pc_slept_pre and (SNEAK.says_wake(tc.player_input, director=held)
                                    or (held and int(tc.skip_min or 0) > 0))
    tc.asleep_turn = tc.pc_slept_pre and not tc.wakes and held   # only a sleep someone came into
    if away:                                             # CUTAWAY · the PC is off-page: their sleep is not this scene's
        tc.wakes = tc.asleep_turn = False
    for a in tc.present:                                 # 5F.2 · someone here at death's door: the Auditor decides
        if a in states and DEATH.near_death(states[a], BODY.load(save.db, a)):
            tc.forced.append(("npc_dying", f"{save.name(a)}อยู่ในอาการปางตาย — ป้าย die ถ้าสิ้นใจในเทิร์นนี้ หรือเล่าว่ารอดอย่างหวุดหวิด",
                              ("ตาย", "สิ้นใจ", "รอด", "หายใจ")))
    lewd_scene(host, tc, states)                         # LEWD · before the minds: a seeker's menu reads it
    if not away and not tc.pc_slept_pre:
        pursue_scan(host, tc)                            # APPROACH 11-13 · someone in the building comes looking
    tc.minds = think(host, tc, states)
    tc.restrain = restrain_now(tc)                      # RESTRAIN · how well each adult here holds back, before the plan
    tc.crowd = POP.crowd(save, tc.here, tc.now_min, town_cond(save, tc.here))
    tc.locals = SHADOW.locals_at(save, tc.here)
    tc.events += list(getattr(host, "inject_events", []) or [])   # 3.7: survived / died — told by the machine
    for key, line, kws in getattr(host, "inject_forced", []) or []:
        tc.forced.append((key, line, kws))
    tc.risk, tc.risk_why = risk_level(tc)


# SPLIT ⇢ web/v2/turn_early.py · Turn stages 1-2: skips, offscreen care, recall, lore
from web.v2.turn_early import (
    CRISIS, END_HAND, END_WAIT_WORDS, FORCED, HOME_MIN, NEWS_DAY, SNEAK_LAND_BEFORE, SPLIT_MIN, _recall_request,
    end_waits, last_pos, last_talkers, offscreen_care, pursue_scan, restrain_after, restrain_now, risk_level,
    s2_build, s2_lore, s2_recall, s2_spine, said_prep, skip_in_hold, skip_keep, skip_pre, skip_splits, skip_stay, skip_together,
    spread_news, take_events, think, turn_intimate,
)


# SPLIT ⇢ web/v2/turn_auditor.py · Turn stage 3: the Auditor and where-ops
from web.v2.turn_auditor import (
    _story_line, _story_move, _story_who, _where_far, _where_hold, apply_where_ops, long_trip_of, run_long_trip, s3_auditor,
)


# SPLIT ⇢ web/v2/turn_apply.py · Turn stage 4: apply the Auditor's plan
from web.v2.turn_apply import (
    s4_apply,
)


# SPLIT ⇢ web/v2/turn_after.py · After the plan: wardrobe, plans, badges, marks, floats
from web.v2.turn_after import (
    LIFE_dead, REDRESS_MIN, STALL_TURNS, _badge, _stall_fp, _stall_path, call_op, channels_save, close_pairs,
    heart_short, heart_unlabelled, lewd_floats, mark_badges, marks_now, peak_events_after, plans_now, redress_now, stall_begin,
    stall_load, stall_update, status_op, town_cond, unlocks_now, wardrobe_now,
)


# SPLIT ⇢ web/v2/turn_ops_world.py · World ops: crime, faction, power, law, promote, goods, relations
from web.v2.turn_ops_world import (
    _awake_here, _carried, _learn_secret, _on_page, _pc_eyes, appt_op, commit_crime, dose_op, faction_op, goods_op, law_op,
    machine_crimes, power_mind, power_op, promote, promote_shadow, rel_effects, stay_put,
)


# SPLIT ⇢ web/v2/turn_ops_body.py · Scene ops: picks, leaving, consent, sex_op, poses
from web.v2.turn_ops_body import (
    _AT_PART, _effect_labels, _force_out, _leave_fallback, _with_pc, act_cl_mins, act_mins, tender_op, away_marks, brain_picks,
    gone_in_beats, group_after, intent_marks, next_unlabelled, pose_after, pose_prep, power_breaks, power_consent, _talks_asleep,
    sex_op,
)


# SPLIT ⇢ web/v2/turn_ops_misc.py · Facts, speech, skill rolls, holdings, moves
from web.v2.turn_ops_misc import (
    _MOVES, die_target, drop_double_meals, fact_of, go_targets, holding_floats, holdings, moves_table,
    rel_change_words, roll_event, skill_roll, speech_styles, things_unlabelled,
)


# SPLIT ⇢ web/v2/turn_unlabelled.py · Labels the Auditor forgot
from web.v2.turn_unlabelled import (
    CALL_ASK, CALL_WORD, DRESS_WORDS, GARMENT_WORDS, PUT_DOWN_WORDS, PUT_STOW_WORDS, _NEED_SAY, _asked, _name_hit,
    _put_value, _word_in, appt_unlabelled, beats_go, call_unlabelled, dress_direction, dress_for_act,
    dress_unlabelled, errand_unlabelled, intimacy_unlabelled, names_unlabelled, need_say, need_unlabelled,
    place_unlabelled, power_unlabelled, putdown_auto, putdown_unlabelled, realm_unlabelled, solo_unlabelled,
    trigger_unlabelled,
)


# SPLIT ⇢ web/v2/turn_narrate.py · Wounds, guards on the prose, stage 5 narrate
from web.v2.turn_narrate import (
    LOOP_EVERY, LOOP_MIN, REPLAY_SECS, _QUOTE_RE, _SND_DASH, _SND_RE, _SND_STAR, _failed, _rechunk, _sound_trim,
    _thai_left, auditor_ok_event, body_op, dd_protect, event_missing, extra_op, forced_into_plan, foreign_words, let_out, loop_cut, loop_start, mend_foreign,
    rewrite_hits, s5_narrate, skill_effort, sound_cap, sound_gate, wak_guard, wound_hit,
)


# SPLIT ⇢ web/v2/turn_record.py · Stages 6-8: postcheck, record, skip gate, gaze
from web.v2.turn_record import (
    COLLAPSE, JUMP_FLOAT_MIN, _gaze_t, auditor_out_for_log, chronicle_skip, clock_float, display_words,
    pause_for_death, pause_for_skip, s1_skip, s6_postcheck, s8_record, skip_card, skip_from, skip_gate, skip_line, slip_of,
    together_hold, where_record,
)


# SPLIT ⇢ web/v2/turn_lewd.py · Lewd scene, peeking, cut-off, sneak
from web.v2.turn_lewd import (
    CUT_NOTES, LEWD_KW, _PC_KEYS, _cut_words, _lewd_beat, _peek_beat, cut_floats, cut_follow, cut_off_pc, cut_record,
    lewd_arrive, lewd_scene, sneak_after, sneak_npc_close, sneak_npc_closes, sneak_npc_floats, sneak_prompt,
    touches_pc,
)


# ── the turn ──────────────────────────────────────────────────────────────────────────────────
def run_turn(host, player_input: str):
    index = host.load_index()
    turn = int(index.get("current_turn", 0) or 0)
    tc = TurnCtx(player_input, turn, index, Save(host.db, cache_where=True))   # 5.10 · one Save per turn
    tc.lang = host.lang()
    tc.directive = host.cfg.get("v2_directive", "speech")   # 5B A/B 2026-10-02: none 8/122 (one run drifted) · speech 1/78
    tc.layout = host.cfg.get("v2_layout", "anchored")   # 2.6.4 A/B 2026-09-30: cache 34-37% → 40-42% · −5% $
    tc.auto = getattr(host, "auto_turn", "") or ""      # 3.7.2 "wake"/"death": the machine wrote the player line
    collector = Collector()
    yield {"type": "auditor_start", "turn": turn}
    over = getattr(host, "turn_over", None) or (lambda: None)     # CRASH 12-29 · "a turn is writing" ends here, however it ends
    if not getattr(host, "auto_turn", ""):
        host.turn_line = player_input
    try:
        _timed(host, tc, "s0_receive", lambda: s0_receive(host, tc))
    except BaseException:
        over()
        raise
    try:
        from . import force as FORCE                     # PCFORCE P3 · the typed safe word ends the scene + turns the mode off
        tc.force_safe = bool(FORCE.safe_word_hit(tc.save, tc.player_input, now=getattr(tc, "now_min", 0), turn=tc.turn))
        if tc.force_safe:
            host.record({"tag": "v2_force_safe", "turn": tc.turn, "source": "typed"})
        win = skip_gate(host, tc)
    except BaseException:                                # the checkpoint is taken: back to it, and the turn is no longer "writing"
        host.restore(turn)
        over()
        raise
    if win:                                    # 6C.3 · the window first — the turn waits, nothing else is written
        over()
        yield from pause_for_skip(host, tc, win)
        return
    completed = False
    hd = getattr(host, "__dict__", {})
    had, orig = "record" in hd, hd.get("record")
    tc.recs = []                                        # UNLK · this turn's records — the event counter (tally) reads them
    _rec = host.record
    host.record = lambda r, _rec=_rec: (tc.recs.append(r) if isinstance(r, dict) else None, _rec(r))[1]
    try:
        if tc.skip_plan:
            t1 = time.perf_counter()
            yield from s1_skip(host, tc)
            tc.stage_secs["s1_skip"] = round(time.perf_counter() - t1, 4)
            host.record({"tag": "v2_stage", "turn": tc.turn, "stage": "s1_skip", "secs": tc.stage_secs["s1_skip"]})
        _timed(host, tc, "s1_world", lambda: s1_world(host, tc, collector))
        _timed(host, tc, "s2_recall", lambda: s2_recall(host, tc))
        bc = _timed(host, tc, "s3_auditor", lambda: s3_auditor(host, tc))
        if tc.fallback:
            yield {"type": "auditor_fail"}
        held = holdings(tc.save.db)                           # 7-b · what the PC carried before ④
        _timed(host, tc, "s4_apply", lambda: s4_apply(host, tc, bc, collector))
        yield auditor_ok_event(tc)
        if tc.near_death and not getattr(host, "no_death_check", False):   # the chosen death does not ask again
            yield from pause_for_death(host, tc)
            completed = True
            return
        if (getattr(tc, "travel", None) or {}).get("min", 0) >= TIDINGS.TRAVEL_CARD_MIN and not CUT.away(getattr(tc, "cut", None)):
            spread_news(host, tc, tc.now_after)                    # LIVINGWORLD W3 · the days the road crossed are lived before the PC arrives
        try:
            QUEST.prepare(host, tc)                            # QUEST Q2 · [QUEST_OFFER] · first: a turn that offers a job carries no hearsay
        except Exception as _qe:                               # …never costs the turn: no offer this time, the log says why
            tc.quest_line, tc.quest_news, tc.quest_ask = "", "", None
            host.record({"tag": "v2_quest", "turn": tc.turn, "op": "error", "why": f"prepare: {type(_qe).__name__}: {_qe}"[:200]})
        TIDINGS.prepare(host, tc)                              # LIVINGWORLD W3 · [HEARSAY] · [CHANGED] · the away card (all written inside the turn)
        if tc.away_card:
            yield {"type": "away_news", "turn": tc.turn, **tc.away_card}
        t5 = time.perf_counter()
        # BADGES 11-09 · two lanes. A roll's outcome, a new skill word, money and things into the bag are
        # things the prose tells as it goes, so they ride right after its first words (13.3). A mark/unlock,
        # a time jump, a camera move and a sneak are state that belongs to the whole turn — measured on real
        # play they felt out of place popping while the first paragraph was still about something else, so
        # they now come after the prose, with the turn's recap.
        early = ([roll_event(tc)] if tc.roll else []) + [{"type": "skill_up", "text": f"{u['name']} → {u['band']}"}
                                                          for u in tc.skill_ups] + holding_floats(tc.save.db, held)
        n_uf = len(getattr(tc, "unlock_floats", None) or [])      # FB9 F1 · toasts a caught finish adds after the prose
        late = (getattr(tc, "unlock_floats", None) or []) + lewd_floats(tc) \
            + clock_float(host, tc) + cut_floats(tc) + sneak_npc_floats(tc) + sneak_npc_closes(tc) \
            + AFFAIR.floats(tc, host.record) + AFFAIR.closes(tc)
        for ev in s5_narrate(host, tc):
            yield ev
            if early and ev.get("type") == "narrator_chunk":
                yield from early                       # 13.3 · after the first words, never before
                early = []
        tc.stage_secs["s5_narrate"] = round(time.perf_counter() - t5, 4)
        host.record({"tag": "v2_stage", "turn": turn, "stage": "s5_narrate", "secs": tc.stage_secs["s5_narrate"]})
        if not tc.narration:                                   # 2.3.1: the turn never happened
            host.restore(turn)
            tc.rolled_back = True
            host.record({"tag": "v2_rollback", "turn": turn})
            completed = True
            yield {"type": "narrator_chunk", "text": ROLLBACK_TEXT}
            yield {"type": "done", "stats": host.stats(), "rolled_back": True}
            return
        if late:
            yield from late                            # BADGES · the turn's own state, after the prose
        _timed(host, tc, "s6_postcheck", lambda: s6_postcheck(host, tc))
        _timed(host, tc, "s8_record", lambda: s8_record(host, tc))
        yield from (getattr(tc, "unlock_floats", None) or [])[n_uf:]
        host.save_reasons(turn, collector.folded())
        completed = True
        host.record({"tag": "v2_turn", "turn": turn, "risk": tc.risk, "path": tc.path,
                     "fallback": tc.fallback, "auditor_tries": tc.auditor_tries, "narr_tries": tc.narr_tries,
                     "rejected": len(tc.checked["rejected"]), "labels": sum(len(v) for v in tc.checked["labels"].values()),
                     "post_hits": tc.post.get("hits", 0), "stage_secs": tc.stage_secs, "now": tc.now_after})
        sp = sneak_after(host, tc)
        if sp:                                           # SNEAK SN4 · the warning waits for the player: watch / skip
            yield sp
        yield {"type": "done", "stats": host.stats()}
    finally:
        if had:                                         # UNLK · the tap ends with the turn
            host.record = orig
        else:
            hd.pop("record", None)
        # Stop / disconnect mid-turn (GeneratorExit at an open yield), or a crash in a stage: the same
        # rule as v1 — prose already on the player's screen is kept as the turn (they can undo it);
        # nothing shown yet → the turn is rolled back to its checkpoint as if it never happened.
        if not completed:
            if (tc.narration or tc.partial).strip() and tc.plan:
                host.log_turn(tc.turn, tc.player_input, auditor_out_for_log(tc), tc.narration or tc.partial, tc.index)
            else:
                host.restore(turn)
        over()
