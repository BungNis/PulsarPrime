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
from .beat.types import timejump as TJ
from . import gate as GATE
from . import intim as INTIM
from . import lifecycle as LIFECYCLE
from . import lifeevents as LIFEEV
from . import media as MEDIA                               # LIVINGWORLD W3
from . import tidings as TIDINGS                           # LIVINGWORLD W3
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
from . import peakcatch as PEAKCATCH                    # PEAKCATCH 12-07 · a finish the prose wrote, booked after
from . import sneak as SNEAK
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


def skip_stay(host, tc):
    """FB8 P1 · the Auditor's plan.stay after [SKIP_SPLIT]: who spent the skip with the PC comes back to the PC."""
    for a in (tc.plan or {}).get("stay") or []:
        if a in (getattr(tc, "skip_left", None) or []) and a in tc.save.actors:
            tc.save.set_where(a, tc.save.here())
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
        b = _badge(tc, who, "🎯", f"แผน: {pl.get('title')}")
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
    last = save_read(save.db.joinpath(*RISK_FILE), {}) or {}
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
    if any(w in low for w in FIGHT_WORDS):
        why.append("fight_words")
    if any(w in low for w in INTIMATE_WORDS):
        why.append("intimate_words")
    open_req = [a for a in TI.crowd(save, tc.present)[0] if any(s in REQUIRED_ACTOR_SLOTS for s in save.open_slots(a))]   # 5.10 · not the background
    if any(s in REQUIRED_PLACE_SLOTS for s in save.open_slots(f"place:{tc.here}")):
        open_req.append(f"place:{tc.here}")
    if open_req:
        why.append("open_slot:" + ",".join(open_req))
    if int(last.get("thin_streak", 0) or 0) >= THIN_STREAK_MAX:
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


def s3_auditor(host, tc):
    stall_begin(tc)                                    # V1FEEL A1 · the scene has been standing still — say so now
    said_prep(host, tc)
    # PLANFREE 11-14 · move the plan's current step on the player's NARRATION before the Auditor sees it, so the
    # Auditor writes one coherent turn against the adapted step instead of adapting a turn late.
    try:
        from . import shortplan as _sp
        for _ev in _sp.pre_adapt(tc.save, tc.present, tc.player_input, tc.now_min, tc.turn):
            host.record({"tag": "v2_shortplan", "turn": tc.turn, **_ev})
    except Exception as _e:
        host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "pre_adapt_error",
                     "why": f"{type(_e).__name__}: {_e}"[:200]})
    msgs, blocks = PB.auditor_messages(tc)
    host.record_blocks("auditor", tc.turn, msgs, blocks)
    first = None                                                    # a usable plan held while repair is asked
    for attempt in (1, 2):                                          # 2.4.3: one retry
        tc.auditor_tries = attempt
        bc = REG.BeatCtx(tc.save, tc.turn, tc.here, tc.present, tc.eligible, tc.now_min)
        bc.player_input = tc.player_input
        bc.skip_read = bool(tc.skip and tc.skip[2])                 # TSKIP T6 · the table already moved the clock
        bc.time_est = bool(getattr(tc, "time_est", None))           # PLAYAID T · the Auditor estimates the length
        bc.waking = getattr(tc, "auto", "") == "wake"
        raw = host.auditor_json(msgs, attempt)
        if attempt == 1 and not getattr(tc, "recall_asked", False) and hasattr(host, "recall_ask"):
            from . import recap as _RC
            _rq = _recall_request(raw, _RC.table().get("recall_ask_max", 2))
            if _rq:
                tc.recall_asked = True
                _parts, _hit = [], set()
                for _it in _rq:
                    try:
                        _got = host.recall_ask(_it["q"], tc.save, tc.here)
                    except Exception:
                        _got = []
                    for _t, _ln in _got or []:
                        _hit.add(_t)
                        _parts.append(f"[T{_t}] {_ln}")
                tc.ai_recall_text = "\n".join(_parts)[: int(_RC.table().get("recall_ask_chars", 1800))]
                host.record({"tag": "v2_recall_ask", "turn": tc.turn, "queries": len(_rq),
                             "p": [round(x["p"], 2) for x in _rq], "turns": len(_hit),
                             "chars": len(tc.ai_recall_text)})
                _res = tc.ai_recall_text or "(nothing found in the earlier turns)"
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": "[RECALLED]\n" + _res
                                + "\n\nNow answer with the plan JSON only."}]
                continue
        if REG.plan_ok(raw):
            tc.auditor_raw = raw
            tc.checked = REG.check_plan(raw, bc)
            away = [n.split(":", 1)[1] for n in tc.checked["notes"] if n.startswith("cast_not_in_scene:")]
            away += [a for a in gone_in_beats(tc) if a not in away]   # 10-20 AWAY (probe A4: the beats walked her back in)
            things = things_unlabelled(tc)
            names = names_unlabelled(tc)
            # STABLE 1b · the planner said where the PC ends up (pc_at) → that answer stands, the word reader is only for a
            # plan without it (เจ้านาย 10-24: not "ระบบที่ไม่ได้ฉลาดเรื่องจับคำ")
            goes = place_unlabelled(tc) if not tc.checked["plan"].get("pc_at") else []
            clash = [n.split(":", 1)[1] for n in tc.checked["notes"] if n.startswith("pc_at_conflict:")]
            nexts = next_unlabelled(tc)
            errand = errand_unlabelled(tc)                    # 10-20 AWAY (probe A3)
            close = intimacy_unlabelled(tc)
            trig = trigger_unlabelled(tc)
            selfh = solo_unlabelled(tc)                       # CLIMAX C5 · her own hand while she gives
            realm = realm_unlabelled(tc)
            power = power_unlabelled(tc)
            call = call_unlabelled(tc)
            heart = heart_unlabelled(tc)
            need = need_unlabelled(tc)                        # NEEDFIX · the player wrote a body act, the plan has no need label
            dress = dress_unlabelled(tc)                      # DRESSFIX2 · the beats undress with no dress label
            putdown = putdown_unlabelled(tc)                  # CLARITY5 C3 · the beats put a held thing down, no item label
            dact = dress_for_act(tc)                          # CLARITY5 C4 · the act needs skin, the clothes are still worn
            # GROW live (DeepSeek 10-17): "จับมือเธอ…ผมรักคุณ เป็นคนรักกันนะ" — the hand on hers took the one retry as an
            # intimacy question and the standing was never asked (2/2). The heart question rides with any other repair.
            hx = ("\n" + PB.heart_note(tc, heart)) if heart else ""
            nx = ("\n" + PB.need_note(tc, need)) if need else ""
            if (close or trig or selfh) and attempt == 1 and not away and not goes:
                # PACE (pacerate 10-12): a card's trigger met by the player's own line, no label for it — asked in the same
                # one retry as the intimacy question (DeepSeek labelled it alone 1 turn in 5)
                host.record({"tag": "beat_repair", "turn": tc.turn, **({"intimate": close} if close else {}),
                             **({"trigger": [list(x) for x in trig]} if trig else {}), **({"solo": selfh} if selfh else {})})
                first = (tc.checked, bc, raw)
                note = "\n".join(x for x in (PB.intimacy_note(tc, close) if close else "", PB.trigger_note(tc, trig) if trig else "",
                                             PB.solo_note(tc, selfh) if selfh else "") if x)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": note + hx}]
                continue
            when = appt_unlabelled(tc)
            if when and attempt == 1 and not away and not goes:
                host.record({"tag": "beat_repair", "turn": tc.turn, "appt": list(when)})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.appt_note(tc, *when) + hx}]
                continue
            if goes and attempt == 1 and not away:
                host.record({"tag": "beat_repair", "turn": tc.turn, "goes": goes,
                             **({"need": [a for a, _w in need]} if need else {})})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.move_note(tc, goes) + nx + hx}]
                continue
            if need and attempt == 1 and not away and not goes:
                host.record({"tag": "beat_repair", "turn": tc.turn, "need": [a for a, _w in need]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.need_note(tc, need) + hx}]
                continue
            if dress and attempt == 1 and not away and not goes:
                # VOICEFIX DRESSFIX2 · the beats undress but no label: the state would stay "worn" and the next turn
                # undresses again. Asked once, in the same retry language as every other missing label.
                host.record({"tag": "beat_repair", "turn": tc.turn,
                             "dress": [[a, d] for a, _w, d in dress]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.dress_note(tc, dress) + hx}]
                continue
            if putdown and attempt == 1 and not away and not goes:
                # CLARITY5 C3 · the state moves only through the label; asked once, beside every other missing label.
                host.record({"tag": "beat_repair", "turn": tc.turn, "putdown": [a for a, _w, _m, _n in putdown]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.putdown_note(tc, putdown) + hx}]
                continue
            if dact and attempt == 1 and not away and not goes:
                # CLARITY5 C4 · asked once: the act's label says skin is needed, [DRESS] says the clothes are still on.
                host.record({"tag": "beat_repair", "turn": tc.turn, "dress_act": [a for a, _x, _s in dact]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.dress_act_note(tc, dact) + hx}]
                continue
            if errand and attempt == 1 and not away and not goes:
                # 10-20 AWAY live probe A3: "ไปตักน้ำจากไหในครัวมายกให้ แล้วยืนกอดอกอยู่ข้างโต๊ะ" — no exit, the errand done
                # and back in one turn (เจ้านาย: "ไปเอาน้ำ เทิร์นต่อมามันกลับมาเลย"). The plan's own line says they go; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "errand": [e[0] for e in errand]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.errand_note(tc, errand) + hx}]
                continue
            if nexts and attempt == 1 and not away and not goes and not errand:
                host.record({"tag": "beat_repair", "turn": tc.turn, "next": nexts})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.next_note(tc, nexts) + hx}]
                continue
            if names and attempt == 1 and not away and not things:
                # 5A run a (2026-10-01 T35): the baker "told her name" in the beats with no promote label; two turns
                # later the Narrator called her "ฮันนา" — a named person with no card. Seen, so asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "names": names})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.names_note(names) + hx}]
                continue
            if things and attempt == 1 and not away:
                # 4-i run a (2026-10-01): with [ITEMS] in plain view the Auditor still wrote "he bites the bread"
                # with no label on 4 of 6 thing-turns — the same shape as the cast drift above: a contradiction
                # the machine can see (the player handles a thing, the plan moves nothing), so it asks once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "things": things, **({"realm": realm} if realm else {})})
                first = (tc.checked, bc, raw)
                # 6D live run b (T7): "help the guard catch the THIEF" — the thing repair took the one retry, the faction
                # favor was never asked: one repair message carries both questions
                note = PB.things_note(things) + (("\n" + PB.realm_note(tc, realm)) if realm else "")
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": note + hx}]
                continue
            if power and attempt == 1 and not away:
                # 6E live run a (10-03): "use my gift to read marta" · "blink back to the inn" — no power label on any of 3
                # (the blink became a 2-minute walk). The player's own words say a power is used; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "power": power})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.power_note(tc, power) + hx}]
                continue
            if call and attempt == 1 and not away and not goes:
                # UNLK 9 live (DeepSeek 10-15): "เรียกผมว่า 'พี่' เถอะ" with the `call` type listed — no label (0/1),
                # the asked word would live only as long as the history. The player's own words say it; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "call": call})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.call_note(tc, call) + hx}]
                continue
            if heart and attempt == 1 and not away and not goes:
                # GROW B · "เป็นแฟนกันนะ" with the status type listed — the same trap as every new label (ป้ายใหม่ต้องมี
                # ถามซ้ำ): the player's own words say the standing may change; asked once, the Auditor may say no.
                host.record({"tag": "beat_repair", "turn": tc.turn, "heart": heart})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.heart_note(tc, heart)}]
                continue
            if realm and attempt == 1 and not away and not goes and not things:
                # 6D live run a (10-03): a crate kicked over in front of the guard · a fine "paid" · the guard helped to
                # catch a thief — not one law/faction label (7/14). The player's own words say it; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "realm": realm})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.realm_note(tc, realm) + hx}]
                continue
            if clash and attempt == 1 and not away:
                host.record({"tag": "beat_repair", "turn": tc.turn, "pc_at": clash})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.pc_at_note(tc, clash[0]) + hx}]
                continue
            if away and attempt == 1:
                # Measured on the first real run (2026-09-30 T1): the beats walked the PC downstairs to
                # Marta with no move label → state kept the PC upstairs, the cast lost Marta, and two
                # turns later the plan (rightly, by state) had the PC alone in the room the prose had
                # left. A cast member the machine cannot place is a contradiction it CAN see, so it asks
                # once more with the reason, instead of cutting silently and letting the two drift.
                host.record({"tag": "beat_repair", "turn": tc.turn, "away": away})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.repair_note(tc, away) + hx}]
                continue
            break
        host.record({"tag": "v2_auditor_bad", "turn": tc.turn, "attempt": attempt,
                     "why": "no_reply" if raw is None else "shape"})
    else:
        if first:                    # the repair came back broken → the first plan (cut + noted) still stands
            tc.checked, bc, tc.auditor_raw = first
        else:
            tc.fallback = True
            tc.checked = REG.fallback_plan(tc.player_input)
            host.record({"tag": "beat_fallback", "turn": tc.turn})
    for r in tc.checked["rejected"]:
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, **r})
    for n in tc.checked["notes"]:
        if n != "fallback":
            host.record({"tag": "beat_note", "turn": tc.turn, "note": n})
    tc.plan = tc.checked["plan"]
    from . import force as FORCE                         # PCFORCE P1 · tendency plan → veto / cool-down / cap
    tc.plan, finfo = FORCE.screen_plan(tc.save, tc.plan, present=tc.present, now=tc.now_min,
                                       turn=tc.turn, here=tc.here)
    tc.force_scene = bool(tc.plan.get("force"))          # P2 · this turn plays a forced-PC scene
    if finfo:
        host.record({"tag": "v2_force_plan", "turn": tc.turn, **finfo})
    return REG.BeatCtx(tc.save, tc.turn, tc.here, tc.present, tc.eligible, tc.now_min) if tc.fallback else bc


def _where_far(host, tc, op, was, wops) -> bool:
    """LWFIX 12-13 · an Auditor where-op of an NPC is a walk, not a teleport: the machine's way (gates as if open) decides.
    → True when there is no way at all (not moved · tc.where_held). The far-but-possible case moves and is held by _where_hold."""
    save, who, to = tc.save, op[1], op[2]
    frm = was.get(who)
    tc.where_far = getattr(tc, "where_far", {})
    if who == PC or not frm or frm == to or frm not in save.places or to not in save.places:
        return False
    if any(w == PC and d == to and was.get(PC) == frm for w, d in wops) \
            or any(o[0] == "travel" and o[2] == to for o in tc.ops) and getattr(tc, "here", None) == frm:
        return False                                      # carried with the PC: the PC's own travel already counts the minutes
    r = ATLAS.find(save, frm, to, who=who, t_min=tc.now_min, _free=True)
    if not r["ok"]:
        tc.where_held.append(who)
        host.record({"tag": "v2_where_noway", "turn": tc.turn, "who": who, "from": frm, "to": to, "why": r["why"]})
        return True
    if int(r["min"]) > int(ATLAS.table(save.db)["in_turn_max_min"]):
        tc.where_far[who] = int(r["min"])
    return False


def _where_hold(host, tc, op, was):
    """LWFIX 12-13 · …the far one arrives, and is on an arrival hold (away) for the minutes of the way."""
    mins = (getattr(tc, "where_far", None) or {}).get(op[1])
    if not mins:
        return
    save = tc.save
    what = "เดินทางไป" + str((save.places.get(op[2]) or {}).get("name") or op[2])
    AWAY.mark(save.db, op[1], tc.now_min, mins, what, op[2])
    tc.where_travel = getattr(tc, "where_travel", []) + [(op[1], op[2], what, int(tc.now_min) + mins)]
    tc.away_new = getattr(tc, "away_new", []) + [(op[1], op[2], what, int(tc.now_min) + mins)]   # same end-of-turn line as an errand: still gone
    host.record({"tag": "v2_where_travel", "turn": tc.turn, "who": op[1], "from": was.get(op[1]), "to": op[2], "min": mins})


def apply_where_ops(host, tc):
    """④ · the where-ops (they decide who is here) and the PC's travel. FACEHAB H2 12-12: the one place an Auditor/brain walk moves an NPC."""
    save = tc.save
    wops = [(op[1], op[2]) for op in tc.ops if op[0] == "where"]
    tc.tremor_held = []
    tc.where_held = []                                    # LWFIX 12-13 · no way there at all: the where-op is dropped
    was = {w: save.where(w) for w, _d in wops}            # where each stood BEFORE any move of this turn (the PC's move may come first)
    for op in tc.ops:
        if op[0] == "where":
            # FACEHAB H2 12-12 · weak legs (tremor >= weak_lv): an NPC is not walked off on their own — unless carried: another body
            # that stood in the same place goes to the same place this turn (the PC's own where-op counts)
            carried = [w for w, d in wops if w != op[1] and d == op[2] and was[w] == was[op[1]]]
            if INTIM.weak_stay(save, op[1], op[2], tc.now_min, carried):
                tc.tremor_held.append(op[1])
                host.record({"tag": "v2_tremor_hold", "turn": tc.turn, "who": op[1], "path": "auditor_where"})
                continue
            if _where_far(host, tc, op, was, wops):       # LWFIX 12-13 · no way there → stays · far → moved, but gone for the way's minutes
                continue
            save.set_where(op[1], op[2])
            _where_hold(host, tc, op, was)
        elif op[0] == "travel":                          # 6A.2 · the machine's minutes for the way the PC went
            tc.travel = {"to": op[2], "min": op[3], "by": op[4], "legs": op[5]}
            from .cosmos import journey as _jr           # MAPGEN G5.1 · fuel moves with the journey (no-op without World/cosmos)
            _jr.after_travel(save, tc.travel)


def long_trip_of(save, travel) -> bool:
    """MAPGEN G5b · a cosmos journey longer than the table's long_trip_min (hours to days)."""
    from .cosmos import world as _cw, journey as _jr
    return _cw.enabled(save.db) and int(travel.get("min") or 0) > int(_jr.cfg()["long_trip_min"])


def run_long_trip(host, tc):
    """MAPGEN G5b (G5.9) · the PC's journey over long_trip_min lives through skipper.run - the code a player's time skip uses - for exactly the
    journey's minutes: bodies, routines, away, off-screen life advance day by day, NPCs cross space only by the part-A guard (never earlier
    than real time). The PC is already at the destination (the where-op) and the fuel already moved (after_travel); the `travel` act keeps the
    skipper from sending them 'home'. The clock moves ONCE, by what the skipper lived; the Narrator opens on the arrival like after a skip."""
    save, mins = tc.save, int(tc.travel["min"])
    t0 = host.abs_min(tc.index)
    choice = {"acts": [{"id": "travel", "share": 1, "place": save.here()}], "stop": None}
    res = SKIP.run(save, t0, t0 + mins, save.seed(), tc.turn, choice, call_json=getattr(host, "gate_call", None), record=host.record)
    went = int(res["to"]) - t0
    host.add_minutes(tc.index, went)
    tc.elapsed_min += went
    tc.skip_min = (tc.skip_min or 0) + went
    tc.skip_plan, tc.skip_res, tc.long_trip = {"t0": t0, "minutes": mins, "choice": choice}, res, True
    card = skip_card(tc)
    tc.events.append({"label": "time_skip", "who": PC, "text": skip_line(card)})
    tc.forced.append(("skip", f"เปิดฉากเมื่อมาถึง{save.place_name(save.here())}หลังเดินทางด้วยการกระโดดนาน{card['words']} (การเดินทางจบแล้ว ตัวละครอยู่ที่หมายแล้ว)",
                      ("เดินทาง", "กระโดด", "มาถึง", "ถึงแล้ว", "ผ่านไป")))
    host.record({"tag": "v2_long_trip", "turn": tc.turn, "to": tc.travel["to"], "min": mins, "lived": went})


# ── ④ ─────────────────────────────────────────────────────────────────────────────────────────
def s4_apply(host, tc, bc, collector):
    save, plan = tc.save, tc.plan
    tc.collector = collector                             # STATFREEZE 12-21 · body_op / the skill cost book their reasons here
    types = REG.load_types()
    mid = plan["beats"].get("mid")
    two_way = isinstance(mid, dict)
    if two_way and plan["act"]["diff"]:
        tc.roll = skill_roll(host, tc)                   # phase 4 4.6 · the machine rolls the skill
        tc.path = "ok" if tc.roll["grade"] in ("ok", "crit_ok") else "fail"
    else:
        tc.path = "ok"
    tc.mid_text = (mid.get(tc.path) or mid.get("ok") or "") if two_way else (mid or "")
    brain_picks(host, tc, bc)                            # 5D ⑤ · the picks the Auditor echoed → the machine's own labels
    if CUT.away(getattr(tc, "cut", None)):               # CUTAWAY CV4 · the PC is off-page: nothing of the plan touches them
        cut_off_pc(host, tc)
    labels = tc.checked["labels"]["always"] + tc.checked["labels"][tc.path]   # the path not taken is never seen
    bc.path = tc.path
    for ev in labels:
        tc.ops += types[ev["t"]].apply(ev, bc)
        line = types[ev["t"]].narr(ev, bc)
        if line:
            tc.change_lines.append(line)
    refused = [(c, i) for p, c, i in tc.checked.get("refusals") or [] if p in ("always", tc.path)]
    if refused:                                          # 4.4 · the machine reshapes the beat, no second Auditor call
        tc.refused = list(dict.fromkeys(GOODS.refuse_text(c, i) for c, i in refused))
        tc.mid_text = " · ".join(tc.refused)
        host.record({"tag": "beat_refused", "turn": tc.turn, "codes": [c for c, _i in refused]})
    stay_put(host, tc)
    tc.ops = drop_double_meals(host, tc, tc.ops)
    # MULTI (10-16) · two partners on one body in one turn split its budget, never deal it twice (intim.share_of)
    tc.intim_share = INTIM.share_of([(op[0], op[1]) for op in tc.ops if op[0] in ("sex", "arouse")], save)
    tc.intim_once = INTIM.new_once()
    tc.intim_once["givers"] = INTIM.givers_of([(op[0], op[1]) for op in tc.ops if op[0] == "sex"], save)   # CLIMAX · solo while giving
    tc.intim_once["getters"], tc.intim_once["solos"] = INTIM.getters_of([(op[0], op[1]) for op in tc.ops if op[0] == "sex"], save)  # PEAKINFER
    # where-ops first (they decide who is here), then events on the actors, then fills
    apply_where_ops(host, tc)
    away_marks(host, tc, labels)                         # 10-20 AWAY · an errand takes its time
    intent_marks(host, tc)                               # STABLE 2 · what they said they go off to do
    skip_stay(host, tc)                                  # FB8 P1 · the Auditor kept someone with the PC through the skip
    tc.here_after = save.here()
    if CUT.away(getattr(tc, "cut", None)):               # CUTAWAY CV3/CV6 · the camera follows · reaching the PC ends it
        cut_follow(host, tc)
    tc.present_after = save.present(tc.here_after)
    if tc.here_after != tc.here:                         # 6D.4 · the crowd where the PC ends up
        tc.crowd = POP.crowd(save, tc.here_after, tc.now_min, town_cond(save, tc.here_after))
        tc.locals = SHADOW.locals_at(save, tc.here_after)
    if not (tc.skip and tc.skip[2]):         # one clock gate per turn: a stated skip already moved it at ①
        size = plan["act"]["size"]
        mins = plan["act"].get("min")        # NODETIME 11-09 · the director's own minutes (0-120), None when it sent none
        # The director's number outranks the rung: min 0 is an observation turn (nothing passes), min > 0 is an
        # action that costs exactly that many minutes. Without a number the six-rung ladder prices it, as before.
        pace = "observation" if ((mins == 0) if mins is not None else size == "none") else "action"
        # 6A live run a (T6): the walk to the village was sized "long" (90) on top of the 72 minutes the machine charged
        # for the road — the journey counted twice. A real journey IS the turn: what else is done rides as one beat.
        if tc.travel and tc.travel["min"] >= int(ATLAS.table(save.db)["scene_near_max_min"]) and size in ("scene", "task", "long"):
            size = "beat"
            mins = None                     # the road is the turn's time: a director's number would charge it twice
        jump = None if getattr(tc, "skip_held", None) else next((op[1] for op in tc.ops if op[0] == "time"), None)   # FB8 P5 · the hold beats a label
        _est = getattr(tc, "time_est", None)
        if not jump and getattr(tc, "skip_order", False):    # 12-11 BARESKIP · ordered, no label came → the machine lands it
            jump = TJ.bare_fallback(host.abs_min(tc.index))
            host.record({"tag": "v2_bare_skip_fallback", "turn": tc.turn, "jump": jump})
        if not jump and _est:                            # PLAYAID T · no estimate came → the table's own default
            jump = {"t": TJ.T, "min": int(_est.get("fallback") or 30), "quote": "(table fallback)"}
            host.record({"tag": "v2_time_est_fallback", "turn": tc.turn, "min": jump["min"], "kind": _est.get("kind")})
        if jump and jump.get("min") is not None:         # PLAYAID T · clamp the estimated length (1 min – 12 h)
            try:
                jump = dict(jump, min=max(1, min(int(jump["min"]), TJ.EST_MAX_MIN)))
            except Exception:
                pass
        if jump and hasattr(host, "jump_clock"):         # TSKIP T6 · the Auditor read a jump the table could not (receipt-checked)
            tc.elapsed_min = host.jump_clock(tc.index, jump)
            tc.jumped = tc.elapsed_min
            host.record({"tag": "v2_time_jump", "turn": tc.turn, "to": jump.get("to"), "days": jump.get("days"),
                         "min": jump.get("min"), "quote": jump.get("quote"), "moved": tc.elapsed_min,
                         **({"est": True, "kind": _est.get("kind")} if _est else {})})
        else:
            tc.elapsed_min = host.advance_clock(tc.index, pace, size, "" if getattr(tc, "skip_held", None) else tc.player_input,
                                                minutes=mins)    # FB8 P5 · the held skip's words must not move it here
    tc.long_trip = False
    if tc.travel and tc.travel["min"] and long_trip_of(save, tc.travel):
        run_long_trip(host, tc)              # MAPGEN G5b · a journey of hours to days: the skipper lives it (needs, routines, off-screen life)
    elif tc.travel and tc.travel["min"]:     # the way itself, on top of what the turn's action cost
        host.add_minutes(tc.index, tc.travel["min"])
        tc.elapsed_min += tc.travel["min"]
        host.record({"tag": "v2_travel", "turn": tc.turn, **{k: v for k, v in tc.travel.items() if k != "legs"},
                     "legs": len(tc.travel["legs"])})
    if not CUT.away(getattr(tc, "cut", None)):
        lewd_arrive(host, tc)                        # LEWD L5 · the PC walked in on someone in the middle of it
    if tc.here_after != tc.here and not CUT.away(getattr(tc, "cut", None)):
        _k = ATLAS.known(save)                       # V1IN A3 · first time here → the Narrator's [FIRST_VISIT]
        tc.first_visit = _k is not None and (_k["places"].get(tc.here_after) or {}).get("how") != "been"
        ATLAS.learn(save, place=tc.here_after, how="been", t_min=tc.now_min)
    tc.now_after = host.abs_min(tc.index)
    for a, to, what, u in getattr(tc, "away_new", None) or []:   # 10-20 AWAY · probe A3: the plan's end had her back with
        if u > tc.now_after:                             # the jug in the same turn — still gone when the turn ends
            tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} — ({save.name(a)}ยังอยู่ที่{save.place_name(to)} {what} ยังไม่กลับมาในเทิร์นนี้)"
    ids = [PC] + tc.present_after + [op[1] for op in tc.ops if op[0] == "event"] \
        + [op[1]["who"] for op in tc.ops if op[0] == "item"]
    from . import stamina as STAMINA
    tc.stam_pre, _stam_t0 = STAMINA.snapshot(save, ids), STAMINA.starts(save, ids)   # FB9 F3 · strength before the walk: a body at work regains nothing
    states = bodies.walk_all(save.db, save.actors, ids, tc.now_after, tc.seed, collector, care=True,
                             sleep_through={PC} if getattr(tc, "said_sleep", False) else (),
                             no_sleep={PC} if getattr(tc, "says_no_sleep", False) else (),
                             night_sleep={PC})
    if STAMINA.after_walk(save, tc.stam_pre, _stam_t0, tc.now_after):   # …and none for lock_min minutes after the last act
        STAMINA.sync_states(save, states)
    if skill_effort(save, tc, collector):                # STATFREEZE 12-21 · S2 · a skilled effort costs strength (once · talk turns pay nothing)
        STAMINA.sync_states(save, states)
    if int(getattr(tc, "skip_min", 0) or 0) > 0:          # FB9 F3 · a time skip = the face is back to normal (sleep: face_level reads asleep as 0)
        INTIM.face_reset(save, ids)
    if tc.travel and not tc.long_trip:               # STATUSCORE S2 (ค) · on the road: only what needs no place (a long trip: the skipper did it)
        offscreen_care(host, tc, states, int(tc.travel.get("min") or 0), None, "travel")
    led = ITEMS.ledger_for(save, tc.now_min, tc.turn)
    sl = BRAIN.table()["asleep"]
    if getattr(tc, "asleep_turn", False):            # SNEAK SN5 · no wake word: the PC's waking label is not the player's
        tc.ops = [op for op in tc.ops if not (op[0] == "event" and op[1] == PC and op[2] == sl["end_event"])]
    tc.ops = tc.ops + gaze_net(host, tc)             # GAZE G2 · a look the plan wrote but no label carried
    together_hold(tc, carry=True)                    # GAZE G3 · together the whole turn (a skip too): nothing cooled
    for n, op in enumerate(tc.ops):
        if op[0] == "event":
            bodies.apply(save.db, states[op[1]], op[2], tc.seed, collector)
        elif op[0] == "fill":
            save.set_fill(op[1], op[2], op[3], tc.turn, "auditor")
        elif op[0] in ("item", "trade"):
            goods_op(host, tc, bc, led, op, states, collector)
        elif op[0] == "reveal":                          # 5A.3 · the PC learns (or believes) a fact
            ev = op[1]
            truth = (save.actors.get(ev["who"]) or {}).get(ev["field"])
            RV.learn(save.db, ev["who"], ev["field"], ev.get("v") or truth or "", tc.turn, truth=truth)
            tc.revealed.append(ev["who"])
            tc.change_lines.append(REG.load_types()["reveal"].narr(ev, bc))
        elif op[0] == "promote":                         # 5A.1 · an extra becomes someone the world keeps
            promote(host, tc, op[1])
        elif op[0] == "sex":                             # 5F.1 · the machine moves every meter and axis by the tables
            sex_op(host, tc, op[1], states)
        elif op[0] == "arouse":                          # W22 · one adult's own meter (alone · watching · a thought)
            ev = op[1]
            out = INTIM.arouse(save, ev["who"], ev["level"], tc.now_after, cause=ev.get("cause"),
                               by=ev.get("by"), auto=bool(ev.get("auto")),                          # WANTBOOT · ใครเป็นเหตุ
                               share=getattr(tc, "intim_share", None), once=getattr(tc, "intim_once", None))
            tc.intim_out = (getattr(tc, "intim_out", None) or []) + [out]
            if out.get("flash"):                         # FACEHAB H1 12-11 · the face slips outside the act (once a game day)
                tc.face_flash = (getattr(tc, "face_flash", None) or []) + [(ev["who"], out["flash"])]
            host.record({"tag": "v2_arouse", "turn": tc.turn, "who": ev["who"], "level": ev["level"], "cause": ev.get("cause"),
                         "peaked": out["peaked"], "chain": out["chain"], "ar": INTIM.body(save.db, ev["who"]).get("ar"),
                         "cl": INTIM.body(save.db, ev["who"]).get("cl")})
        elif op[0] == "lewd":                            # FB9 F5 · the Auditor's lewd act in the PC's scene (no dice)
            ev = op[1]
            LEWD.scene_label(save, ev["who"], ev["act"], ev.get("to"), ev.get("open") == "open", tc.now_after, tc.turn,
                             record=host.record)
        elif op[0] == "die":                             # 5F.2 · a death decided in the scene
            ev = op[1]
            LIFECYCLE.die(save, ev["who"], ev["cause"], tc.now_after, tc.turn, by=ev.get("by"), record=host.record)
            tc.present_after = save.present(tc.here_after)
        elif op[0] == "rescue":                          # 5G · 3.7.3 the rescuer: their bond, and the PC's debt of a life
            who = op[1]["who"]
            REL.apply(save.db, who, PC, "rescued", tc.now_after // 1440, tc.turn, why="ช่วยชีวิตไว้")
            rec = REL.load(save.db, who, PC)
            rec["debts"] = list(rec.get("debts") or []) + [{"kind": "life", "owed_by": PC, "t_min": tc.now_after, "turn": tc.turn}]
            REL.save(save.db, who, PC, rec)
            f = KNOWS.add_fact(save.db, "rescue", [PC, who], f"{save.name(who)}ช่วยชีวิต{save.name(PC)}ไว้", "big", tc.now_after, tc.turn)
            KNOWS.witness(save, f, [PC, who] + list(tc.present_after), tc.now_after)
            host.record({"tag": "v2_rescue", "turn": tc.turn, "who": who})
        elif op[0] == "name":
            if LIFECYCLE.name_child(save, op[1]["who"], op[1]["name"]):
                host.record({"tag": "v2_named", "turn": tc.turn, "who": op[1]["who"], "name": op[1]["name"]})
        elif op[0] == "goal":                            # 5D.4 · a goal of their own — the machine builds and walks the steps
            ev = op[1]
            g = GOALS.add(save.db, ev["who"], ev["kind"], who=ev.get("to"), n=ev.get("n"), why=ev.get("why") or "",
                          by="ai", now_min=tc.now_after, turn=tc.turn)
            host.record({"tag": "v2_goal", "turn": tc.turn, "who": ev["who"], "kind": ev["kind"], "to": ev.get("to"),
                         "added": bool(g), "id": (g or {}).get("id")})
        elif op[0] == "look":                            # 5A.2 · a permanent change of look
            ev = op[1]
            w = LOOKS.apply_change(save.db, ev["who"], ev["change"], ev["v"], tc.now_after, ev.get("part"), ev.get("cm"))
            tc.change_lines.append(f"{save.name(ev['who'])}: {w}")
        elif op[0] == "dress":                           # 10-16 DRESS · what someone wears now (v1's six slots)
            ev = op[1]
            from . import dress as DR
            if ev.get("look") or ev.get("wear"):         # 10-18 WARDROBE · a whole outfit goes on (a look · words)
                from . import wardrobe as WD
                if ev.get("look"):
                    WD.wear_look(save, ev["who"], ev["look"], tc.now_after, tc.turn)
                else:
                    DR.put_on(save.db, ev["who"], wear=ev["wear"], now_min=tc.now_after, turn=tc.turn)
                tc.change_lines.append(f"{save.name(ev['who'])}: เปลี่ยนเป็น" + WD.words(save, ev["who"], tc.now_after))
                tc.dress_fresh = (getattr(tc, "dress_fresh", None) or []) + [ev["who"]]
                host.record({"tag": "v2_dress", "turn": tc.turn, "who": ev["who"], "part": "all", "to": "on",
                             "look": ev.get("look") or "", "wear": ev.get("wear") or "", "changed": list(DR.SLOTS)})
            else:
                got = DR.apply(save.db, ev["who"], ev["part"], ev["to"], ev.get("at") or "", tc.now_after, tc.turn)
                if got:
                    tc.change_lines.append(f"{save.name(ev['who'])}: " + " · ".join(f"{DR.SLOT_TH[s]} {DR.STATE_TH[v]}" for s, v in got))
                host.record({"tag": "v2_dress", "turn": tc.turn, "who": ev["who"], "part": ev["part"], "to": ev["to"],
                             "changed": [s for s, _v in got]})
        elif op[0] in ("wound", "treat", "diagnose"):
            body_op(host, tc, op, n, bc=bc, led=led)
        elif op[0] == "extra":                           # STATFREEZE 12-21 · S4 · a nameless one in the scene is hurt / dies — a note, never a card
            extra_op(host, tc, op[1])
        elif op[0] == "appt":                            # 6B.3-6B.4 · the schedule
            appt_op(host, tc, op[1])
        elif op[0] == "plot":                            # 8E · the Auditor's stand-in / cancel for a story beat
            from . import plot as PLOT
            ev = op[1]
            if ev["op"] == "adapt":
                PLOT.adapt(tc.save, ev["id"], ev["role"], ev["to"], tc.now_after, tc.turn, by="auditor")
            else:
                PLOT.cancel(tc.save, ev["id"], tc.now_after, tc.turn, ev.get("why") or "", by="auditor")
            host.record({"tag": "v2_plot_label", "turn": tc.turn, **{k: ev.get(k) for k in ("op", "id", "role", "to")}})
        elif op[0] == "place":                           # 6A.3-6A.4 · the map changes
            r = ATLAS.apply_op(save, op[1], tc.now_after, tc.turn)
            host.record({"tag": "v2_place", "turn": tc.turn, **r})
        elif op[0] == "faction":                         # 6D.2-6D.3 · the realm's catalog / the PC's standing
            faction_op(host, tc, op[1])
        elif op[0] == "first_contact":                   # NR · R3 · the world meets a race: contact moves, a big fact tells everyone here
            from . import races as RACES
            ev = op[1]
            if RACES.set_contact(save.db, ev["race"], ev["to"]):
                f = KNOWS.add_fact(save.db, "first_contact", [PC], f"{RACES.name(save.db, ev['race'])} — พบครั้งแรก ({ev['to']})",
                                   "big", tc.now_after, tc.turn)
                KNOWS.witness(save, f, [PC] + list(tc.present_after), tc.now_after)
                host.record({"tag": "v2_first_contact", "turn": tc.turn, "race": ev["race"], "to": ev["to"]})
        elif op[0] == "law":                             # 6D.2 · a crime · a fine paid · a pardon
            law_op(host, tc, op[1], led)
        elif op[0] == "power":                           # 6E · a special power
            power_op(host, tc, op[1], states, collector)
        elif op[0] == "cond":                            # UNLK 🟡 · the Auditor saw what an unlock waits for
            ev = op[1]
            if UNLOCK.judge(save, ev["who"], ev["id"], ev["key"], tc.turn):
                host.record({"tag": "v2_cond", "turn": tc.turn, "who": ev["who"], "id": ev["id"], "key": ev["key"]})
        elif op[0] == "mark":                            # PLAYAID M · the Auditor judged a [MARKS] state reached
            ev = op[1]
            tc.mark_ask = (getattr(tc, "mark_ask", None) or []) + [(ev["who"], ev["id"])]
            host.record({"tag": "v2_mark_ask", "turn": tc.turn, "who": ev["who"], "id": ev["id"]})
        elif op[0] == "call":                            # UNLK 9 · the player asked to be called something
            call_op(host, tc, op[1])
        elif op[0] == "status":                          # GROW B · a pair's heart / role changes in the story
            status_op(host, tc, op[1])
        elif op[0] == "dose":                            # SUBSTANCE B3 · a drug put into someone's body
            dose_op(host, tc, op[1], led)
    putdown_auto(host, tc, bc, led)                       # CLARITY5 C3 · still in the hand after the labels → move it
    channels_save(tc)                                    # BODYCHANNELS 11-13 · what was in use, for next turn's plan
    if tc.roll and tc.roll.get("tool") and tc.path in ("ok", "fail"):
        led.wear_down(PC, tc.roll["tool"])               # 4.2 · a tool used once wears by one
    if tc.roll and tc.roll.get("trains_body") and PC in states:
        bodies.apply(save.db, states[PC], SK.table()["trains_event"], tc.seed, collector)
    led.flush()
    together_hold(tc)                                    # GAZE G3 · with the PC, nobody's meter cools
    if PC in states:                                     # SNEAK SN5 · the player's word decides, both ways
        pc_sleeps = BRAIN.is_asleep((states[PC] or {}).get("values"))
        # SLEEPSKIP 11-08 · a stated sleep across a ≥5 h gap was already lived by the body walk (asleep through it,
        # awake at its end) — the label fallback must not put the PC back to bed after it.
        _sleep_handled = bool(getattr(tc, "said_sleep", False)) and \
            int(tc.skip_min or 0) + int(getattr(tc, "elapsed_min", 0) or 0) >= 300
        if getattr(tc, "wakes", False) and pc_sleeps:
            bodies.apply(save.db, states[PC], sl["end_event"], tc.seed, collector)
        elif getattr(tc, "said_sleep", False) and not pc_sleeps and not _sleep_handled and not getattr(tc, "asleep_turn", False) \
                and not getattr(tc, "wakes", False):     # the player's line put them to sleep — the label did not come
            bodies.apply(save.db, states[PC], sl["start_event"], tc.seed, collector)
        if SNEAK.watching(save.db) and not CUT.away(getattr(tc, "cut", None)):   # SNEAKOUT SO1 · the hold ends: wake word · skip · body · they left
            why = SNEAK.release_why(tc.skip_min, getattr(tc, "asleep_turn", False) and not pc_sleeps,
                                    getattr(tc, "wakes", False), SNEAK.watch_npc(save.db), tc.present_after)
            if why or not BRAIN.is_asleep((states[PC] or {}).get("values")):
                SNEAK.set_watching(save.db, False)
                host.record({"tag": "v2_sneak_release", "turn": tc.turn, "why": why or "awake"})
    tc.states_after = states
    for op in tc.ops:                                    # 5E.3 · someone told someone what they know
        if op[0] == "tell":
            ev = op[1]
            crowd = str(ev["from"]).startswith("crowd:")          # LIVINGWORLD W5b · a local (shadow) told it: no card, no name
            line = ({"conf": KNOWS.table()["spread"]["min_conf"]} if crowd else KNOWS.lines(save.db, ev["from"]).get(ev["fact"])) or {}
            conf = min(int(KNOWS.table()["src_conf"]["heard"]), int(line.get("conf", 0)))
            if KNOWS.learn(save.db, ev["to"], ev["fact"], "heard", tc.now_after, frm=None if crowd else ev["from"], conf=conf, twist=int(line.get("twist", 0))):
                host.record({"tag": "v2_tell", "turn": tc.turn, "from": ev["from"], "to": ev["to"], "fact": ev["fact"]})
                f = KNOWS.facts(save.db).get(ev["fact"])
                if f:
                    INTIM.jealousy(save, f, [ev["to"]], tc.now_after // 1440, tc.turn, host.record)
    for a in RV.said_aloud(save, plan["cast"], tc.present_after):   # 5A.3 · a name said aloud here is heard
        RV.learn(save.db, a, "name", save.name(a), tc.turn, truth=save.name(a))
        tc.revealed.append(a)
        tc.change_lines.append(REG.load_types()["reveal"].narr({"who": a, "field": "name"}, bc))
        host.record({"tag": "v2_reveal_said", "turn": tc.turn, "who": a})
    rel_effects(host, tc)
    restrain_after(host, tc)                           # RESTRAIN · the state this turn's labels left
    power_breaks(host, tc)                             # PEEK P4 · the unseen who touched/struck shows
    DEPTH.condom_turn(save, tc)                        # ANATOMY · FB9 F1 · a label's own condom row · the old-scene sweep (on/off = the Auditor's field)
    tc.cum_runs = DEPTH.cum_run_turn(save, tc)         # CUMFX · a release still going from an earlier turn
    sneak_npc_close(host, tc)                          # WANT W5 · the watched sneak on an NPC: written, or done by the tables
    machine_crimes(host, tc)                           # 6D.2 · theft · a wound · a death by someone = a crime where it is one
    LAW.sync(save, tc.now_after, tc.turn, host.record)
    for c in tc.plan["cast"]:                          # 5C.3 · how an NPC feels — written only when it changes
        if c.get("id") in save.actors and c.get("emo"):
            EMO.set_from_cast(save.db, c["id"], EMO.parse(c["emo"])[0], tc.now_after, save.actors.get(c["id"]))
    speech_styles(tc)
    # 10-13 SIZE · the first time someone here meets another's sexual body (a genital act · the player baring the PC)
    tc.first_sight = INTIM.first_sight(save, tc.present_after, tc.player_input, getattr(tc, "intim_out", None) or [], tc.now_after)
    if tc.first_sight:
        tc.intim_out = (getattr(tc, "intim_out", None) or []) + [f["out"] for f in tc.first_sight if f["out"]]
        host.record({"tag": "v2_first_sight", "turn": tc.turn, "pairs": [[f["viewer"], f["owner"], f["size"], f["taste"], f["strain"]]
                                                                          for f in tc.first_sight]})
    JOINED.turn(save, tc)                              # JOINED · after every label: who is still inside whom
    # SIZEFRAME 11-12 · the size difference in this turn's arrangement (pose registry → position → player's line)
    tc.frames = INTIM.frames_for(save, plan["cast"], tc.player_input, getattr(tc, "intim_out", None) or [], tc.first_sight,
                                 pose_out=getattr(tc, "pose_out", None), plan=plan, place=tc.here_after, turn=tc.turn,
                                 last=last_pos(host.recent_turns(3)) if hasattr(host, "recent_turns") else None,
                                 close=close_pairs(tc, plan))
    if tc.frames:
        from . import bodyscale as BSCALE
        log = host.story_log() if hasattr(host, "story_log") else []
        prev = next((t for t in reversed(log) if int(t.get("turn_id") or 0) < int(tc.turn)), None)
        prev_v = ((prev.get("auditor_output") or {}).get("v2") or {}) if prev else {}
        prev_int = any(r.get("t") == "sex" for r in ((prev_v.get("labels") or {}).get("always") or []))
        prev_code = {}
        for r in ((prev_v.get("labels") or {}).get("always") or []):
            if r.get("t") == "sex" and r.get("who") and r.get("with"):
                prev_code[frozenset((r["who"], r["with"]))] = BSCALE.align_map().get(r.get("pose")) or ("?" + str(r.get("pose")))
        for f in tc.frames:                              # a real change = the arrangement changed, not its name
            f["changed"] = prev_code.get(frozenset(f["pair"])) != f["code"]
        changed = any(f.get("changed") for f in tc.frames)
        tc.frames_due = tc.frames if BSCALE.due(tc.frames, tc.turn, first=not prev_int, changed=changed) else []   # FB9 F3 · no cadence
        BSCALE.attach_examples(save, tc.frames_due, tc.turn)      # FB9 F3 · 2–3 images that fit the pose, never last turn's
        tc.scale_waks = tuple(dict.fromkeys(x for f in (tc.frames_due or []) for x in
                                            (list((f.get("lines") or {}).values()) + list(f.get("adjust") or [])) if x))
        host.record({"tag": "v2_frame", "turn": tc.turn, "frames": [{"pair": f["pair"], "gap": f["gap"], "pose": f["pose"],
                                                                     "code": f.get("code"), "poses": f["poses"], "strong": f["strong"],
                                                                     "due": f in (tc.frames_due or []),
                                                                     "ex": f.get("example_ids")} for f in tc.frames]})
    else:
        tc.frames_due = []
    # 6B live run b (T14): a card past its grace was forced AND, in the same turn, moved by a label (the same promise said
    # again) — then closed as 'forced' with its new time, and the next turns' "postpone"/"cancel" had no card left.
    # A card this turn's labels already handle is the plan's, not the machine's.
    touched = {op[1].get("id") or op[1].get("_same") for op in tc.ops if op[0] == "appt"} - {None}
    tc.forced = [f for f in tc.forced if not (f[0].startswith("appt:") and f[0][5:] in touched)]
    forced_into_plan(host, tc)
    for c in (getattr(tc, "sched", None) or {}).get("force") or []:   # 6B.4 · placed by the machine this turn
        if c["id"] in touched:
            continue
        if SCH.finish(save.db, c["id"], "done", tc.now_after, tc.turn, "forced"):
            host.record({"tag": "v2_appt", "turn": tc.turn, "op": "forced", "id": c["id"]})
    STAMINA.sync_states(save, states)                  # FB9 F3 · the strength the acts/walk-hold wrote (the file) is the one these states carry
    tc.words_after = {a: bodies.words(st) for a, st in states.items()}
    tc.told_after = {a: bodies.told(st) for a, st in states.items()}   # STATEALL · the Narrator's [STATUS] …
    for a, st in states.items():                                      # …then remember what a hint said (told once)
        now_said = bodies.said_now(st)
        if now_said != (st.get("said") or {}):
            st["said"] = now_said
            store.save(save.db, st)
    for a in (getattr(tc, "told", None) or {}):                       # live probe T2: someone the Auditor was told about
        if a in states:                                               # who left during the turn is not walked at the end —
            continue                                                  # their hint was repeated next turn. Remember it too.
        st = store.load(save.db, "actor", a)
        if st:
            now_said = bodies.said_now(st)
            if now_said != (st.get("said") or {}):
                st["said"] = now_said
                store.save(save.db, st)
    tc.near_death = DEATH.near_death(states[PC], BODY.load(save.db, PC)) if PC in states else None
    tiers_now = TI.tiers(save)
    for a in list(tc.present_after):                     # an extra at death's door dies by the rule (11: ไม่เรียก AI)
        if a in states and tiers_now.get(a) == "extra" and DEATH.near_death(states[a], BODY.load(save.db, a)):
            LIFECYCLE.die(save, a, DEATH.reason_th(DEATH.near_death(states[a], BODY.load(save.db, a))), tc.now_after, tc.turn, record=host.record)
    tc.present_after = save.present(tc.here_after)
    wardrobe_now(host, tc)                             # 10-18 WARDROBE · before the unlocks: dress.look is this turn's
    unlocks_now(host, tc)                              # UNLK · last in ④: every value of this turn has moved
    tc.cast_seen = save.note_seen([c.get("id") for c in plan["cast"] if c.get("id")] + tc.present_after)
    tc.forbid_line = PB.forbid_line(tc)
    host.save_index(tc.index)


def close_pairs(tc, plan) -> list:
    """FB9 F3 ข้อ 9 · who is together WITHOUT an act this turn (a hug · standing talking · walking side by side), read from the
    Auditor's plan — never from words: a cast member here whose line/act is aimed at someone here (`to`, the PC by default).
    Pairs with an act or a pose are framed by their own labels already; the size gate (min_gap) is the frame's."""
    save = tc.save
    here = set(getattr(tc, "present_after", None) or []) | {PC}
    out = []
    for c in (plan or {}).get("cast") or []:
        a = c.get("id")
        if not a or a == PC or a not in save.actors or a not in here:
            continue
        to = c.get("to") if c.get("to") in save.actors or c.get("to") == PC else PC
        if to in here and to != a and (a, to) not in out and (to, a) not in out:
            out.append((a, to))
    return out


def wardrobe_now(host, tc):
    """10-18 WARDROBE · each person with a wardrobe: the story's first look goes on · a look that no longer fits where and
    when they are is changed — only off the page (they moved · out of the player's sight · an hour or more went by) and
    never on someone half-undressed, in an act, or whose clothes a label just named. The Narrator sees the new clothes."""
    from . import wardrobe as WD
    recs = getattr(tc, "recs", None) or []
    busy = {x for r in recs if r.get("tag") in ("v2_sex", "v2_arouse") for x in (r.get("who"), r.get("to")) if x}
    labeled = {r.get("who") for r in recs if r.get("tag") == "v2_dress" and (r.get("look") or r.get("wear"))}
    before = set(tc.present or [])
    moved = set(a for a in tc.present_after if a not in before) | ({PC} if tc.here_after != tc.here else set())
    seen = set(tc.present_after) | {PC}
    redress_now(host, tc, busy, labeled, seen)            # FB8 P3 · clothes go back on after time passes / off the page
    got = WD.step(tc.save, tc.now_after, tc.turn, moved=moved, seen=seen,
                  elapsed=int(tc.elapsed_min or 0) + int(tc.skip_min or 0), busy=busy, labeled=labeled)
    for c in got:
        if c["who"] in seen and not c["first"]:
            tc.change_lines.append(f"{tc.save.name(c['who'])}: " + ("ใส่" if c["who"] == PC else "เปลี่ยนมาใส่")
                                   + WD.words(tc.save, c["who"], tc.now_after)
                                   + (" (เปลี่ยนไว้ก่อนแล้ว — ไม่ต้องเล่าการเปลี่ยน)" if c["who"] == PC else ""))
        host.record({"tag": "v2_wardrobe", "turn": tc.turn, **c})
    shown = set(getattr(tc, "dress_fresh", None) or []) | {c["who"] for c in got}
    shown |= set(a for a in tc.present_after if a not in before)        # someone who just came in
    tc.dress_show = [a for a in [PC] + list(tc.present_after) if a in shown and WD.words(tc.save, a, tc.now_after)]


REDRESS_MIN = 60                                        # FB8 Q4 · an hour or more passed (a skip · a jump)


def redress_now(host, tc, busy, labeled, seen):
    """FB8 P3 (Q4) · (ก) an hour or more went by this turn (the player's skip · the Auditor's time jump): everyone awake and
    not in an act puts their clothes back on — the PC too; who the PC sees gets a line ("dressed again in the time that
    passed", nothing to narrate) · (ข) an NPC who left the scene this turn dresses off the page · asleep at the end =
    as they lie. Before WD.step, so a look that changed with the hour goes on whole."""
    from . import wardrobe as WD
    save = tc.save
    passed = int(getattr(tc, "elapsed_min", 0) or 0) + int(getattr(tc, "skip_min", 0) or 0)
    left = set(tc.present or []) - set(tc.present_after or []) - {PC}
    who = ([PC] + [a for a in save.npcs()]) if passed >= REDRESS_MIN else sorted(left)
    for a in who:
        if a in busy or a in labeled or (a != PC and a not in save.actors) or LIFE_dead(save, a):
            continue
        if BRAIN.is_asleep((store.load(save.db, "actor", a) or {}).get("values")) \
                or (a != PC and BRAIN.in_bed(save.db, a, tc.now_after)):        # an NPC's sleep is their place/schedule
            continue
        r = WD.redress(save, a, tc.now_after, tc.turn)
        if not r:
            continue
        host.record({"tag": "v2_redress", "turn": tc.turn, "who": a, "look": r["look"], "was": r["was"],
                     "why": "time" if passed >= REDRESS_MIN else "left"})
        if a in seen and passed >= REDRESS_MIN:
            tc.change_lines.append(f"{save.name(a)}: ใส่เสื้อผ้ากลับครบแล้วในช่วงเวลาที่ผ่านไป — "
                                   f"{WD.words(save, a, tc.now_after) or 'แต่งตัวตามปกติ'} (ไม่ต้องเล่าการใส่)")
            tc.dress_fresh = list(dict.fromkeys(list(getattr(tc, "dress_fresh", None) or []) + [a]))


def LIFE_dead(save, a) -> bool:
    from . import lifecycle as LC
    return a != PC and LC.is_dead(save.db, a)


def unlocks_now(host, tc):
    """UNLK L5 · count this turn's events (tally) · then every unlock: what came true fires, what its undo says turns
    back. The moments ride to the Narrator ([MOMENT]) · a toast floats on the play screen · the log keeps why."""
    recs = getattr(tc, "recs", None)
    noted = {}
    if recs is not None:
        # FB9 F1 · no climax is booked before the prose any more: a finish is counted by peakcatch after it (v2_times caught)
        noted = TALLY.note(tc.save, recs, tc.now_after)
        tc.recs_noted = len(recs)
    from . import marks as MK
    ne = MK.now_events(tc.save, getattr(tc, "intim_out", None) or [], noted,      # ACTS AC3 · every act, both sides
                       labels=[r for r in recs or [] if r.get("tag") == "v2_sex"], present=list(tc.present_after or []))
    tc.now_ev = ne
    acted = {a: {k: (sorted(v) if isinstance(v, set) else v) for k, v in x.items() if k not in ("ev", "consent") and v not in ("", 0, False)
                 and v != set()} for a, x in ne.items() if x.get("acts") or x.get("peak")}
    if acted:                                          # ACTS · what the turn's acts were for each body (now.* — read from the log)
        host.record({"tag": "v2_now", "turn": tc.turn, "who": acted})
    evs = UNLOCK.check(tc.save, tc.now_after, tc.turn, record=host.record, now_ev=ne)
    tc.unlock_events = evs
    tc.unlock_moments = [m for e in evs if e["op"] == "on" for m in e.get("moments") or []]
    tc.unlock_say = UNLOCK.narrate_now(tc.save, list(tc.present_after or []), tc.turn)   # V1FEEL M3 · cadenced narrate
    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b for e in evs if e.get("show") == "toast"
                        for b in [_badge(tc, e["who"], "🔓", e["name"] + ("" if e["op"] == "on" else " (ย้อนกลับ)"))] if b]
    marks_now(host, tc, recs, noted, ne)
    plans_now(host, tc, recs, ne)
    stall_update(tc)                                   # V1FEEL A1 · was this carry-on turn a repeat of the last?


STALL_TURNS = 4            # V1FEEL A1 · carry-on turns with nothing changed before the scene must close
                           # BODYCHANNELS 11-13 · read live from intimacy.json `channels.close_n` (Q11 A: 4; the
                           # fallback here only guards an old save without the key)


def channels_save(tc):
    """BODYCHANNELS 11-13 · after the ops: who used / had used which coarse channel this turn (Q3 B). No sex label =
    no write, so the next turn sees an old stamp and stays silent rather than guessing (Q14)."""
    from . import intim as IN
    try:
        IN.channels_save_turn(tc.save, getattr(tc, "intim_out", None) or [], tc.turn, tc.now_after)
    except Exception:
        pass


def _stall_path(db):
    return Path(db) / "Turn" / "stall.json"


def stall_load(db) -> dict:
    try:
        d = save_read(_stall_path(db), {}) or {}
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _stall_fp(tc, who) -> str:
    """What counts as 'something changed' for one body: the act CLASS (BODYCHANNELS · kiss/touch/breast are one band —
    10 turns of Breast→Touch→Kiss was read as 10 changes and reset the count every turn), the arrangement, the
    connection, the clothes, who is here, and whether the plan gave anyone a line. NOT the meters — a cl ticking up is
    not the story moving."""
    from . import intim as IN
    db = tc.save.db
    out = {}
    try:
        now = (save_read(Path(db) / "Actors" / who / "pose_state.json", {}) or {}).get("now") or {}
        out["pose"] = [IN.channel_band(now.get("act")), now.get("pose"), now.get("with"), now.get("on")]
    except Exception:
        out["pose"] = []
    try:
        j = (save_read(Path(db) / "Actors" / who / "intim.json", {}) or {}).get("joined") or {}
        out["joined"] = [j.get("with"), j.get("kind"), bool(j.get("condom"))]
    except Exception:
        out["joined"] = []
    try:
        d = save_read(Path(db) / "Actors" / who / "dress.json", {}) or {}
        out["dress"] = sorted((d.get("slots") or {}).items())
    except Exception:
        out["dress"] = []
    out["present"] = sorted(tc.present_after or [])
    cast = (getattr(tc, "plan", None) or {}).get("cast") or []
    out["say"] = sum(len(c.get("say") or []) for c in cast if isinstance(c, dict))
    return json.dumps(out, ensure_ascii=False, sort_keys=True)


def stall_begin(tc):
    """Read last turn's count for the people here: `stalled` = a carry-on turn after a turn that changed nothing;
    `stall_each` keeps the count per body (BODYCHANNELS: the idle push names a person, not the scene maximum);
    `force_close` = the scene has stood still `channels.close_n` turns (Q11 A: the Auditor must begin the close-out)."""
    from . import intim as IN
    st = stall_load(tc.save.db)
    here = ["pc"] + list(tc.present or [])
    each = {a: int((st.get(a) or {}).get("n") or 0) for a in here}
    tc.stall_each = each
    tc.stall_n = max(each.values() or [0])
    tc.stalled = bool(getattr(tc, "carry_on", False) and tc.stall_n >= 1)
    close_n = int(IN.channel_table().get("close_n") or STALL_TURNS)
    # PEAKCLOSE 11-14 · a scene whose intimate aim is still waiting for a climax is not "stood still": the engine
    # must not force it shut on the stall rule while the rows themselves say someone has not finished yet.
    try:
        from . import shortplan as SP
        waiting = SP.awaiting_peak(tc.save.db, list(dict.fromkeys((getattr(tc, "present", None) or [])
                                                                + (getattr(tc, "present_after", None) or []))))
    except Exception:
        waiting = False
    tc.force_close = bool(getattr(tc, "carry_on", False) and tc.stall_n >= close_n and not waiting)


def stall_update(tc):
    st = stall_load(tc.save.db)
    carry = bool(getattr(tc, "carry_on", False))
    for a in ["pc"] + list(tc.present_after or []):
        rec = st.get(a) or {}
        fp = _stall_fp(tc, a)
        n = int(rec.get("n") or 0) + 1 if (carry and rec.get("fp") == fp) else 0
        st[a] = {"n": n, "fp": fp, "turn": int(tc.turn)}
    try:
        Path(tc.save.db, "Turn").mkdir(parents=True, exist_ok=True)
        save_write(_stall_path(tc.save.db), st)
    except Exception:
        pass


def plans_now(host, tc, recs, ne=None):
    """PLANSHORT P7 · after the labels: every person with an open short plan advances — the step it showed on the page is
    done, or it is played and the plan moves on at the end of the turn (PLANPACE 11-10: the step is binding, so it does
    not wait for a label the Auditor forgot). P7b: an NPC OUT of the scene comes to where the target is (same building)
    and the [CHANGES] line says so — any step kind now, not only `move`; a target in another building ends the plan.
    PLANPACE also: a clear stop in the player's own line ends it, and a badge goes out only at start and end."""
    from . import shortplan as SP
    if not SP.ENABLED:                                  # TEMP 11-14 · short plan removed for the comparison run
        return
    present = list(tc.present_after or [])
    scene = present + ([PC] if PC not in present else [])      # the PC is always in the scene (present_after is the cast)
    plan = (getattr(tc, "checked", None) or {}).get("plan") or {}
    cast = {c.get("id"): c for c in plan.get("cast") or [] if isinstance(c, dict) and c.get("id")}
    said = getattr(tc, "player_input", "") or ""
    fscene = bool(getattr(tc, "force_scene", False))     # PCFORCE P2 · "หยุด" is in-scene here; the safe word stops (P3)
    # PLANFREE 11-14 · the Auditor's `halt` is the semantic stop, read from narration/prose only (dialogue in quotes
    # is inert). hard=true ends the plan now; a soft resist (hard=false) is a cue for the NPC, never a stop.
    halt = plan.get("halt") if isinstance(plan.get("halt"), dict) else {}
    halted = set()
    if halt and halt.get("hard") and not (fscene and str(halt.get("who") or PC) == PC):
        hw = str(halt.get("who") or PC)
        # a stop from the PC applies to everyone who was here this turn — present_after may already have lost the
        # one who was about to leave, and their plan must end too.
        here = list(dict.fromkeys(list(getattr(tc, "present", None) or []) + present))
        for a in (here if hw == PC else [hw]):
            if a == PC or a not in tc.save.actors:
                continue
            p0 = SP.state(tc.save.db, a)
            if not p0 or (p0.get("target") or PC) != PC:
                continue
            ev = SP.interrupt(tc.save, a, tc.turn, f"halt:{halt.get('kind') or 'stop'}", tc.now_after)
            host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev, "halt": halt})
            halted.add(a)
        if hw == PC:
            for a in here:
                if a != PC:
                    try:
                        INTIM.clear_lead(tc.save.db, a)
                    except Exception:
                        pass
                    try:                                   # a hard stop buys the same six quiet hours as a stop word
                        SP.set_pursue_cool(tc.save, a, tc.now_after)
                    except Exception:
                        pass
    # PLAYERLEAD 11-13 · the player's own lead is kept on every NPC here, plan or no plan (the two who took the scene
    # back in `หาทำ (copy)` T200 had no short plan at all), and a clear stop ends it for everyone.
    scene_lead = {}
    if (said or "").strip() and not getattr(tc, "carry_on", False) and isinstance(plan.get("lead"), dict):
        scene_lead = plan.get("lead") or {}
    if SP.stop_words(said) and not fscene:
        for a in present:
            if a != PC:
                try:
                    INTIM.clear_lead(tc.save.db, a)
                except Exception:
                    pass
                try:                                   # APPROACH 11-13 · the stop buys six game hours of quiet
                    if SP.state(tc.save.db, a):
                        SP.set_pursue_cool(tc.save, a, tc.now_after)
                except Exception:
                    pass
    elif scene_lead and str(scene_lead.get("who") or PC) == PC:
        for a in present:
            if a != PC:
                try:
                    INTIM.set_lead(tc.save.db, a, tc.turn)
                except Exception:
                    pass
    for a in SP.owners(tc.save.db):
        if a == PC or not tc.save.where(a) or a in halted:
            continue
        try:
            p = SP.state(tc.save.db, a)
            if not p:                                         # V1FEEL A3 · a closed run stays closed: /เล่นต่อ hands the
                continue                                      # scene to [MIND]/routine, never another act tier
            if p.get("migrated") and not p.get("migrated_reported"):     # PLANGOAL Q18 · say what the migration dropped
                host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "migrate", "who": a, **p["migrated"]})
                p["migrated_reported"] = True
                SP.save_state(tc.save.db, a, p)
            target = p.get("target") or PC
            if target == PC and SP.stop_words(said) and not fscene:   # Q10 · the player's own stop ends it (not in force)
                SP.set_pursue_cool(tc.save, a, tc.now_after)  # APPROACH · and keeps them from opening another
                ev = SP.interrupt(tc.save, a, tc.turn, "ผู้เล่นสั่งหยุด", tc.now_after)
                host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev})
                continue
            cur_present = scene
            if a not in present:
                if not SP.walk_toward(tc.save, a, target, tc.now_after):
                    ev = SP.interrupt(tc.save, a, tc.turn, "เป้าอยู่ไกลเกินกว่าจะตาม", tc.now_after)
                    host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev})
                    continue
                cur_present = scene + [a]
                tc.change_lines.append(f"{tc.save.name(a)}: เดินเข้ามาในที่เดียวกับ{tc.save.name(target)}")
                host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "move", "who": a,
                             "id": p.get("pid"), "to": target})
            # PLANGOAL Q2/Q3 · a lead only exists when the player's line said something; a bare /เล่นต่อ cannot name an
            # act, so a lead reported on it is the model over-reaching (probe T10) and is dropped.
            lead = {}
            if (said or "").strip() and not getattr(tc, "carry_on", False) and isinstance(plan.get("lead"), dict):
                lead = plan.get("lead") or {}
            if not lead:                                # Q3 · the label itself when it went deeper than the step
                lead = SP.lead_from_turn(recs, p)
            if lead:                                    # the player's own direction outranks the plan this turn
                lev = SP.apply_lead(tc.save, a, p, lead, tc.turn)
                if lev:
                    host.record({"tag": "v2_shortplan", "turn": tc.turn, **lev})
            ev = SP.tick(tc.save, a, tc.now_after, tc.turn, ne or getattr(tc, "now_ev", None) or {},
                         recs or [], cur_present, cast.get(a))
        except Exception as ex:
            host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "error", "who": a, "why": f"{type(ex).__name__}: {ex}"[:200]})
            continue
        if ev:
            host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev})
            if ev.get("op") in ("done", "end"):               # Q6 · start is badged where the plan starts (start_auto)
                b = _badge(tc, a, "🎯", f"แผน: {ev.get('name')}" + (f" · {ev.get('th')}" if ev.get("th") else ""))
                if b:
                    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]


def _badge(tc, who, icon, what):
    """BADGES 11-09 · one mark/unlock badge, or None when it would not match what the player is seeing.
    Measured on real play: these popped for people who were not in the scene and for names the PC had
    never learned. A badge goes out for anyone IN the scene, and for a MAIN/support character elsewhere
    (saying where they are) — an extra off-screen or a person the PC cannot name is recorded, never shown."""
    from . import reveal as RV, tiers as TI
    save = tc.save
    if who == PC:
        nm, where = save.name(PC), ""
    else:
        nm = RV.pc_name(save, who)
        if not nm:
            return None                                # a stranger: the name must not leak through a badge
        where = ""
        if who not in (getattr(tc, "present_after", None) or []):
            if TI.tier_of(save, who) not in ("main", "support"):
                return None                            # an extra off-screen is not this scene's news
            pid = save.where(who)
            where = f" (อยู่ที่{save.place_name(pid)})" if pid else " (อยู่ที่อื่น)"
    return {"type": "unlock", "text": f"{icon} {nm}: {what}{where}"}


def peak_events_after(host, tc, noted, extra=()):
    """FB9 F1 · after the prose: peakcatch booked climaxes AFTER unlocks_now/marks_now had read this turn's events, so those
    two readers run once more with the caught finishes in `now.*` (peak · chain · rung) and the tally's own counts. An
    unlock/mark that already came on this turn stays as it is (their own once-a-turn guards)."""
    from . import marks as MK
    recs = getattr(tc, "recs", None) or []
    ne = MK.now_events(tc.save, getattr(tc, "intim_out", None) or [], noted,   # + the caught rows (fat = where it landed)
                       labels=[r for r in list(recs) + list(extra or ()) if r.get("tag") == "v2_sex"],
                       present=list(tc.present_after or []))
    tc.now_ev = ne
    evs = UNLOCK.check(tc.save, tc.now_after, tc.turn, record=host.record, now_ev=ne)
    tc.unlock_events = list(getattr(tc, "unlock_events", None) or []) + evs
    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [
        b for e in evs if e.get("show") == "toast"
        for b in [_badge(tc, e["who"], "🔓", e["name"] + ("" if e["op"] == "on" else " (ย้อนกลับ)"))] if b]
    marks_now(host, tc, recs, noted, ne)
    # PEAKCLOSE × FB9 F1 · an open intimate aim waits for a climax (shortplan._peak_done) — the climax is now known only
    # after the prose, so the caught ones go into each open plan's own memory; the next turn's plans_now moves it on.
    from . import shortplan as SP
    caught = PEAKCATCH.machine_done(tc)
    if caught and SP.ENABLED:
        for a in dict.fromkeys(list(tc.present_after or []) + list(getattr(tc, "present", None) or [])):
            p = SP.state(tc.save.db, a) if a != PC else None
            if p:
                got = p.setdefault("peak_people", {})
                for x in caught:
                    got[x] = True
                SP.save_state(tc.save.db, a, p)


def marks_now(host, tc, recs, noted, ne=None):
    """MARK M2 · after the unlocks: this turn's own events (a climax · its rung · the act · whatever was counted) → every
    special mark: what came true comes on, what ran out goes off. The Narrator reads the on-ones ([MARK]); the turn
    one came on carries its directive; a toast floats when the author asked for one."""
    from . import marks as MK
    if ne is None:
        ne = MK.now_events(tc.save, getattr(tc, "intim_out", None) or [], noted,
                           labels=[r for r in recs or [] if r.get("tag") == "v2_sex"], present=list(tc.present_after or []))
    evs = MK.check(tc.save, tc.now_after, tc.turn, ne, record=host.record,
                   forced=getattr(tc, "mark_ask", None))     # PLAYAID M · marks the Auditor judged this turn
    tc.mark_events = evs
    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + mark_badges(tc, evs)


def mark_badges(tc, evs) -> list:
    """PLANSHORT P2 · every mark shows, and one person's marks of a turn are ONE badge (anna had 6 at once → six 10 s
    cards; the queue would hold the screen for a minute). `show:"hidden"` is the author's own silence, not the default."""
    by = {}
    for e in evs or []:
        if e.get("op") != "on" or e.get("show") == "hidden" or e.get("repeat"):
            continue
        by.setdefault(e.get("who"), []).append(e.get("name") or e.get("id"))
    return [b for who, names in by.items()
            for b in [_badge(tc, who, "🏷", " · ".join(dict.fromkeys(names)))] if b]


def lewd_floats(tc) -> list:
    """10-23 (เจ้านาย: "เมื่อค่าลามกติดให้เด้งเหมือนป้ายพิเศษ") · this turn's lewd acts float like a special mark's toast —
    one line per person (the release first, else their last act), and the one forced out by arousal past 90."""
    from . import lewd as LEWD
    save, by, out, n = tc.save, {}, [], {}
    for r in getattr(tc, "recs", None) or []:
        if r.get("tag") == "v2_lewd" and r.get("who") and r.get("act"):
            n[r["who"]] = n.get(r["who"], 0) + 1           # FB9 F5 · a time skip's many acts: ONE badge per person, ×count
            if not (by.get(r["who"]) or {}).get("release"):
                by[r["who"]] = r
    bw = LEWD.table().get("badge") or {}
    for a, r in by.items():
        bits = [LEWD.act_text(save, a, r["act"], r.get("to"))]
        if r.get("place") and r["place"] in save.places:   # FB9 F5 · where · hidden or open
            bits.append(bw.get("at", "ที่") + save.place_name(r["place"]))
        bits.append(bw.get("open", "เปิดเผย") if r.get("open") else bw.get("hidden", "แอบ"))   # off-screen = they think nobody sees
        if n.get(a, 0) > 1:
            bits.append(bw.get("times", "×{n}").replace("{n}", str(n[a])))
        b = _badge(tc, a, "🫣", " · ".join(x for x in bits if x))
        if b:
            out.append(b)
    for r in getattr(tc, "recs", None) or []:
        # 12-07 · only when the exit really went in — a forced try whose exit was refused left them in the scene
        if r.get("tag") == "v2_force_out" and r.get("who") and r["who"] not in by and "exit" in (r.get("added") or []):
            b = _badge(tc, r["who"], "🫣", (LEWD.table().get("force") or {}).get("name", "") + " — ขอตัวออกไปช่วยตัวเอง")
            if b:
                out.append(b)
    return out


def call_op(host, tc, ev):
    """UNLK 9 · `call` — the player asked to be called something: yes → the word from now on · sometimes → kept as the
    second word (when the mood allows) · no → nothing is written, the refusal is played. The play layer
    (Actors/<who>/speech_play.json) — undo/reset carry it; the author's card is never touched."""
    from . import vars as V
    fp = tc.save.db / "Actors" / ev["who"] / "speech_play.json"
    d = V.speech_play(tc.save.db, ev["who"])
    acc = ev.get("accept") or "yes"
    if acc in ("yes", "sometimes"):
        slot = "call" if acc == "yes" else "alt"
        d[slot] = dict(d.get(slot) or {}, **{ev["to"]: ev["word"]})
        save_write(fp, d)
    who, to = tc.save.name(ev["who"]), tc.save.name(ev["to"])
    tc.change_lines.append({"yes": f'{who}ยอมเรียก{to}ว่า "{ev["word"]}" ตั้งแต่นี้',
                            "sometimes": f'{who}ยอมเรียก{to}ว่า "{ev["word"]}" แค่บางครั้ง (ยังติดคำเดิม)',
                            "no": f'{who}ไม่ยอมเรียก{to}ว่า "{ev["word"]}" — เล่นการปฏิเสธตามนิสัย'}[acc])
    host.record({"tag": "v2_call", "turn": tc.turn, "who": ev["who"], "to": ev["to"], "word": ev["word"], "accept": acc})


def status_op(host, tc, ev):
    """GROW B · the heart (and/or the role) of a pair, checked again on the real save (③ checked it already) and written.
    NPC↔NPC: both sides (a lover is a lover both ways) · NPC→PC: their side only (the PC's heart is the player's).
    A heart with a tier floor lifts the NPC at once."""
    save, day = tc.save, tc.now_after // 1440
    a, b = ev["who"], ev["to"]
    heart, role = str(ev.get("heart") or "").strip(), str(ev.get("role") or "").strip()
    out = {"tag": "v2_status", "turn": tc.turn, "who": a, "to": b}
    lines = []
    if heart:
        why, target = REL.heart_check(save, a, b, heart, day, ev.get("why") or "")
        if why:
            host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "status", "why": why, "path": "apply"})
            return
        was = REL.heart_toward(save.db, a, b)
        for x, y in ((a, b), (b, a)) if b != PC else ((a, b),):
            REL.set_heart(save.db, x, y, target, ev.get("words") or "", day, tc.turn, "play")
        out.update({"heart": target, "was": (was or {}).get("id")})
        lines.append(f"{save.name(a)}กับ{save.name(b)}: " + ("ไม่มีสถานะหัวใจแล้ว" if target == "none" else
                                                           REL.heart_words(REL.load(save.db, a, b), save.db)))
        if b == PC and target != "none":
            fl = (REL.heart_row(save.db, target) or {}).get("tier_floor")
            if fl and TI.raise_now(save, a, fl):
                out["tier"] = fl
    if role:
        back = {"เจ้านาย": "ลูกน้อง", "ลูกน้อง": "เจ้านาย"}                # the role seen from the other side
        for x, y in ((a, b), (b, a)) if b != PC else ((a, b),):
            rec = REL.meet(save.db, x, y, day)
            if rec is not None:
                rec["label"] = role if x == a else back.get(role, role)
                REL.save(save.db, x, y, rec)
        out["role"] = role
        lines.append(f"{save.name(a)}กับ{save.name(b)}: เป็น{role}")
    tc.change_lines += lines
    host.record(out)


def heart_unlabelled(tc) -> list:
    """GROW B · the player's words speak of love or the pair's standing (hearts.json ask_words), the plan has no status
    label, and someone with a card is here → who could be meant. [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") == "status" for p in ch["labels"].values() for ev in p):
        return []
    low = tc.player_input.lower()
    if not any(w.lower() in low for w in REL.hearts(tc.save.db).get("ask_words") or []):
        return []
    cast = [c.get("id") for c in (ch.get("plan") or {}).get("cast") or [] if c.get("id")]
    return [a for a in dict.fromkeys(cast + list(tc.present)) if a in tc.save.actors and a != PC]


def town_cond(save, pid) -> dict:
    """6D.4 · the town around `pid`: its realm bands (food · unrest) — how its people look and what the Narrator hears."""
    st = POP.settlement_of(save, pid)
    if not st:
        return {}
    b = REALM.bands(save, "place", st)
    return {"town": st, "food_band": b.get("food", ""), "unrest_band": b.get("unrest", ""), "bands": b}


def _pc_eyes(tc) -> list:
    """[PC] when the PC is awake to see this turn · [] while asleep (SNEAK SN6 · ③: they learn only from the turn they wake)."""
    return [] if getattr(tc, "asleep_turn", False) or CUT.away(getattr(tc, "cut", None)) else [PC]   # CUTAWAY CV7


def _awake_here(tc) -> tuple:
    """(people here after the labels, who slept through the turn) — the same rule fact_of uses (life_test N1)."""
    pre, post = getattr(tc, "states_pre", {}) or {}, getattr(tc, "states_after", {}) or {}
    acting = {c["id"] for c in tc.plan["cast"] if c.get("id") and (c.get("say") or c.get("do"))}
    asleep = {a for a in tc.present_after if a not in acting and BRAIN.is_asleep(((pre.get(a) or post.get(a)) or {}).get("values"))}
    return list(tc.present_after), asleep


def commit_crime(host, tc, act, by, to, *, seen=True, what=""):
    """One crime of this turn (deduplicated: a label and the machine's own catch of the same deed are one crime).
    Not a crime here (legal under this holder) = nothing. `seen` False = only the doer knows (a clean pickpocket)."""
    save = tc.save
    key = (act, by, to)
    if key in {(c["act"], c["by"], c["to"]) for c in tc.crimes}:
        return None
    if not LAW.known_act(save.db, act):
        if LAW.first_meet(save.db, act, what or act, tc.turn):          # ③ · a deed the catalog has no word for
            host.record({"tag": "v2_rule_born", "turn": tc.turn, "kind": "law", "key": f"crimes.{act}", "what": what})
    ruler, sev = LAW.severity(save, act, tc.here_after)
    if ruler and sev is None:
        return None
    here, asleep = _awake_here(tc)
    row = LAW.commit(save, act, by, to, tc.here_after, tc.now_after, tc.turn,
                     seen_by=(_pc_eyes(tc) + here) if seen else [], asleep=asleep, record=host.record)
    tc.crimes.append(row)
    return row


def machine_crimes(host, tc):
    """6D.2 · deeds another label already shows: a theft (item steal — unseen when it worked · loot), a wound with `by`,
    a death with `by`. Only where factions exist (the law is theirs)."""
    if not FACT.all_(tc.save.db):
        return
    for op in tc.ops:
        ev = op[1] if len(op) > 1 and isinstance(op[1], dict) else {}
        if op[0] == "item" and ev.get("op") in ("steal", "loot") and not str(ev.get("from", "")).startswith("place:"):
            commit_crime(host, tc, "theft", ev["who"], ev.get("from"), seen=ev["op"] == "loot")
        elif op[0] == "die" and ev.get("by"):
            commit_crime(host, tc, "murder", ev["by"], ev.get("who"))
        elif op[0] == "sex":                             # RESTRAIN R6 · forced/asleep · pressed on someone who would not
            cr = RESTRAIN.crime_of(tc.save, ev, tc.now_after)
            if cr:                                       # PEEK P4 · by a power: its holder did it, to the one under it
                commit_crime(host, tc, cr, ev.get("power_by") or ev["who"], ev.get("power_to") or ev["with"], seen=True)
    for ev in tc.checked["labels"]["always"] + tc.checked["labels"][tc.path]:   # the wound op carries no `by`; its label does
        if ev.get("t") == "wound" and ev.get("by") and ev["by"] != ev.get("who") and (ev.get("who") in tc.save.actors or ev.get("who") == PC):
            if not any(c["act"] == "murder" and c["by"] == ev["by"] and c["to"] == ev["who"] for c in tc.crimes):
                commit_crime(host, tc, "assault", ev["by"], ev["who"])


def faction_op(host, tc, ev):
    save = tc.save
    if ev["op"] == "event":
        r = REALM.apply_label(save, ev["ev"], ev["of"], tc.now_after, tc.seed)
        host.record({"tag": "v2_faction", "turn": tc.turn, "op": "event", "ev": ev["ev"], "of": ev["of"], **r})
        return
    d = FACT.table(save.db)["deeds"][ev["op"]][ev.get("size") or "small"]
    new = FACT.move_rep(save.db, ev["of"], PC, d)
    host.record({"tag": "v2_faction", "turn": tc.turn, "op": ev["op"], "of": ev["of"], "size": ev.get("size"), "rep": str(new)})


def power_mind(host, tc, who, pid, p, pe, tgt, kind, until, hm, states, collector):
    """PEEK P4 · a power on another's mind: sleep (the body's own sleep event) · charm (likes the user, a warm spark) ·
    control (obeys, does not take in the room) · forget (what they learned lately is gone). Staying ones go on the target
    (powers.set_on) — a consent:void power never makes a yes (sex_op)."""
    save = tc.save
    nm, tn = save.name(who), save.name(tgt)
    if kind == "sleep":
        sl = BRAIN.table()["asleep"]["start_event"]
        if states is not None and tgt in states:
            bodies.apply(save.db, states[tgt], sl, tc.seed, collector)
        tc.power_lines.append(f"{tn}หลับลงเพราะพลังของ{nm} — หลับจริง ไม่รู้สึกตัว")
    elif kind == "charm":
        REL.apply(save.db, tgt, who, "kindness", tc.now_after // 1440, tc.turn, why=f"ถูก{p.get('name', pid)}")
        if INTIM.mature(save) and INTIM.adult(save, tgt, tc.now_after) and INTIM.adult(save, who, tc.now_after):
            INTIM.arouse(save, tgt, "spark", tc.now_after)
        POWERS.set_on(save.db, tgt, pid, who, until, kind)
        tc.power_lines.append(f"{tn}ถูก{p.get('name', pid)}ของ{nm}: ใจเต้นแรงขึ้นเวลามอง{nm} รู้สึกชอบขึ้นมาเอง จนถึง {hm} "
                              "(เพราะพลัง ไม่ใช่ใจจริง — ห้ามเขียนว่าเป็นความรักแท้)")
    elif kind == "control":
        POWERS.set_on(save.db, tgt, pid, who, until, kind)
        tc.power_lines.append(f"{tn}ถูกสะกดโดย{nm}: ทำตามคำสั่งของ{nm} ไม่รับรู้สิ่งรอบตัว จนถึง {hm} "
                              f"(หลังจากนั้นรู้สึกว่าเวลาหายไป · ยอมเพราะพลัง ≠ ยอมจริง)")
    elif kind == "forget":
        mins = (pe.get("forget_min") or [10, 60, 1440])[max(1, min(3, int(p.get("level") or 2))) - 1]
        n = KNOWS.forget_since(save.db, tgt, tc.now_after - int(mins))
        tc.power_lines.append(f"{tn}ลืมสิ่งที่รู้มาในราว {mins} นาทีล่าสุด ({n} เรื่อง) — จำไม่ได้ว่าลืม")
    host.record({"tag": "v2_power_mind", "turn": tc.turn, "who": who, "id": pid, "target": tgt, "kind": kind, "until": until})


def law_op(host, tc, ev, led):
    save = tc.save
    if ev["op"] == "crime":
        commit_crime(host, tc, ev["act"], ev["by"], ev.get("to"), what=ev.get("what") or "")
    elif ev["op"] == "pay":
        n = LAW.pay(save, ev["of"], PC, led)
        if n:
            tc.change_lines.append(f"{save.name(PC)}จ่ายค่าปรับให้{FACT.name_of(save, ev['of'])} {ITEMS.money_words(save.db, n)}")
        host.record({"tag": "v2_law", "turn": tc.turn, "op": "pay", "of": ev["of"], "paid": n,
                     "left": FACT.bounty(save.db, ev["of"], PC)})
    elif ev["op"] == "pardon":
        n = LAW.pardon(save, ev["of"], PC)
        tc.change_lines.append(f"{save.name(ev['who'])}ยกโทษให้ — {FACT.name_of(save, ev['of'])}ไม่ตามตัว{save.name(PC)}แล้ว")
        host.record({"tag": "v2_law", "turn": tc.turn, "op": "pardon", "of": ev["of"], "by": ev["who"], "was": n})


def power_op(host, tc, ev, states=None, collector=None):
    """6E · one power, used: pay its cost, roll the target's resistance, then open what the machine holds (with its
    source) or do what the part does — the Narrator gets it as [POWER] lines, never invented by a model."""
    save = tc.save
    who, pid, tgt = ev["who"], ev["id"], ev.get("target")
    p = POWERS.get(save.db, pid)
    POWERS.pay(save.db, who, pid, tc.now_after)
    nm, tn = save.name(who), (save.name(tgt) if tgt else "")
    rec = {"tag": "v2_power", "turn": tc.turn, "who": who, "id": pid, "target": tgt, "part": p["part"], "kind": p["kind"]}
    if POWERS.resisted(save, tc.seed, tc.turn, who, pid, tgt):
        tc.power_lines.append(f"{nm}ใช้{p.get('name', pid)}กับ{tn} แต่{tn}ต้านไว้ได้ — ไม่ได้อะไรเลย")
        host.record(dict(rec, ok=False, why="resisted"))
        return
    part, kind = p["part"], p["kind"]
    shown = []
    pe = POWERS.eff(save.db, p)                          # PEEK P3 · the type's effects (level · override)
    until = tc.now_after + int(pe.get("lasts_min") or 0)
    hm = f"{until // 60 % 24:02d}:{until % 60:02d}"
    if part == "sense" and kind == "mind":
        shown = POWERS.read_mind(save, who, tgt, tc.now_after, int(p.get("level") or 1))
        if tgt == PC:
            body = ", ".join(w for _l, w in tc.words.get(PC, [])) or "ปกติ"
            tc.power_lines.append(f"{nm}อ่านใจ{tn}: เห็นได้แค่สิ่งที่{tn}ตั้งใจทำตอนนี้ (\"{tc.player_input[:120]}\") และร่างกาย ({body}) "
                                  f"— ห้ามเขียนความรู้สึก/ความคิดอื่นของ{tn}")
        else:
            tc.power_lines.append(f"{nm}อ่านใจ{tn} (เขียนตรง ๆ ได้ว่า{nm}รับรู้สิ่งนี้): " + " · ".join(w for _s, w in shown))
            if who == PC:
                for src, _w in shown:
                    if src.startswith("secret:"):
                        _learn_secret(save, src[7:])
    elif part == "sense" and kind == "future":
        shown = POWERS.foresee(save, tc.now_after)
        tc.power_lines.append(f"นิมิตของ{nm} (คลุมเครือ เป็นภาพ ไม่ใช่คำบอกตรง ๆ · คือสิ่งที่จะเกิดถ้าไม่มีใครเปลี่ยน): "
                              + (" · ".join(w for _s, w in shown) or "ไม่เห็นอะไรชัด"))
        if POWERS.table(save.db).get("fate_fixed"):
            for cid, _w in shown:
                c = SCH.get(save.db, cid)
                if c and not c.get("foreseen"):
                    c["foreseen"] = True
                    SCH.save_card(save.db, c)
    elif part == "sense" and kind == "through":
        if pe.get("lasts_min"):                          # PEEK P3 · looking through the wall a while: a peep needs no door
            POWERS.set_on(save.db, who, pid, who, until, kind)
        shown = POWERS.see_through(save, tc.here_after, tc.now_after)
        tc.power_lines.append(f"{nm}มองทะลุ: " + (" · ".join(w for _s, w in shown) or "ไม่มีใครอยู่หลังกำแพง"))
        if who == PC:
            for src, _w in shown:
                if src.startswith("hidden:"):
                    ATLAS.learn(save, route=src[7:], t_min=tc.now_after)
    elif part == "move" and kind == "phase":             # PEEK P4 · through the wall into the next room
        tc.power_lines.append(f"{nm}เดินทะลุผนังเข้าไปใน{save.place_name(ev['to'])} (ไม่ต้องใช้ประตู)")
    elif part == "move":
        tc.power_lines.append(f"{nm}หายวับไปปรากฏที่{save.place_name(ev['to'])}ในพริบตา (ไม่มีการเดินทาง)")
    elif part == "self" and kind == "invisible":         # PEEK P4 · unseen a while: sound and touch still give them away
        POWERS.set_on(save.db, who, pid, who, until, kind)
        tc.power_lines.append(f"{nm}ล่องหน — ไม่มีใครมองเห็น{nm}จนถึง {hm} (ยังได้ยินเสียง/สัมผัสได้ · แตะตัวใครหรือโจมตี = หลุด): "
                              "คนในฉากไม่เห็น ไม่หันมาคุยด้วย ไม่ตอบ เว้นแต่ได้ยินเสียง")
    elif part == "act" and tgt == PC:                    # 14.4 · the body and the senses only — the choice is the player's
        tc.power_lines.append(f"{tn}: " + POWERS.table(save.db)["pc_body_words"].get(kind, "") + " — ห้ามเขียนว่าเขาตัดสินใจหรือรู้สึกอะไรนอกจากนี้")
    elif part == "act" and kind in ("sleep", "charm", "control", "forget"):
        power_mind(host, tc, who, pid, p, pe, tgt, kind, until, hm, states, collector)
    elif part == "act":
        k = POWERS.table(save.db)["act_emo"].get(kind)
        if k:
            if k[0] == "calm":
                save_write(save.db / "Actors" / tgt / "emo.json", {"held": []})
            else:
                EMO.set_from_cast(save.db, tgt, [(k[0], int(k[1]))], tc.now_after, save.actors.get(tgt))
            tc.power_lines.append(f"{tn}ถูกพลังของ{nm}: " + (EMO.word(k[0], int(k[1])) if k[0] != "calm" else "ใจสงบลงทันที"))
            if pe.get("lasts_min"):                      # PEEK P3 · calmed a while: looks around less
                POWERS.set_on(save.db, tgt, pid, who, until, kind)
            if pe.get("stops_act"):                      # PEEK P3 · frightened out of what they were at
                for e in [e for e in (LEWD.state(save.db, tgt).get("log") or [])[-1:]
                          if INTIM.solo_on(save.db, tgt, tc.now_after) or (int(e["at"]) <= tc.now_after <= int(e["at"]) + int(e["mins"]))]:
                    if e.get("caught") is None:
                        LEWD.interrupt(save, tgt, e, tc.now_after, tc.turn, by=who)
                        tc.power_lines.append(f"{tn}สะดุ้งหยุดสิ่งที่ทำอยู่กลางคัน (ยังไม่เสร็จ)")
    elif part == "talk":
        tc.power_lines.append(f"{nm}ส่งเสียงในใจถึง{tn} ({save.place_name(save.where(tgt))}) — ได้ยินแค่สองคน")
    elif part == "form":
        st = POWERS.state(save.db, who)
        f = ev.get("form") or None
        st["form"] = f
        if f:
            st["forms"][f] = (p.get("forms") or {}).get(f) or {}
        POWERS._save(save.db, who, st)
        here = [a for a in tc.present_after if a != who]
        if f:
            fact = KNOWS.add_fact(save.db, f"form:{who}:{f}", [who], f"{nm}แปลงร่างเป็น{(p.get('forms') or {}).get(f, {}).get('th', f)}", "big", tc.now_after, tc.turn)
            KNOWS.witness(save, fact, here, tc.now_after)     # who SAW the change knows the shape is them
            tc.power_lines.append(f"{nm}แปลงร่างเป็น: {st['forms'][f].get('looks', f)}" + (f" — ต่อหน้า {', '.join(save.name(a) for a in here)}" if here else ""))
        else:
            tc.power_lines.append(f"{nm}กลับคืนร่างเดิม")
    if tgt and tgt != who and POWERS.noticed(save, tc.seed, tc.turn, who, pid, tgt) and tgt != PC:
        REL.apply(save.db, tgt, who, POWERS.table(save.db)["detect_rel"], tc.now_after // 1440, tc.turn, why=f"รู้สึกว่าถูก{p.get('name', pid)}")
        tc.power_lines.append(f"{tn}รู้สึกตัวว่าถูกล่วงล้ำ")
        rec["noticed"] = True
    host.record(dict(rec, ok=True, shown=[s_ for s_, _w in shown]))


def _learn_secret(save, sid):
    """The PC read it in a mind: the secret's `known_by` now holds the PC (the machine's own registry, World/secrets.json)."""
    fp = save.db / "World" / "secrets.json"
    d = save_read(fp, {}) or {}
    rows = d.get("secrets") or []
    for r in rows:
        if r.get("id") == sid and PC not in (r.get("known_by") or []):
            r["known_by"] = list(r.get("known_by") or []) + [PC]
            save_write(fp, {"secrets": rows})
            save.secrets = rows
            return True
    return False


def appt_op(host, tc, ev):
    """6B · one `appt` label, applied (checked at ③: the minute is the machine's `_due`)."""
    db, op = tc.save.db, ev["op"]
    if op in ("new", "propose"):
        if ev.get("_same"):                              # anti-clutter ② ⑤ · the same owner and thing: the card moves
            SCH.move(db, ev["_same"], ev["_due"], tc.now_after, tc.turn, "same thing again", what=ev["what"])
            r = {"id": ev["_same"], "moved": True}
        else:
            who = ev.get("who") or "world"
            chars = sorted({who, *[a for a in ev.get("present") or []]} - {"world"})   # ④ · who knows = who is here
            c = SCH.create(db, kind="promise" if op == "new" else ev["kind"], owner=who, what=ev["what"], now_min=tc.now_after,
                           turn=tc.turn, due_min=ev["_due"], knows={"pc": True, "chars": chars}, source="appt" if op == "new" else "propose",
                           on_due={"via": "any", "text": ev.get("text") or ""}, seed=tc.seed)
            r = {"id": c["id"], "new": True}
    elif op in ("move", "defer"):
        SCH.move(db, ev["id"], ev["_due"], tc.now_after, tc.turn, op)
        r = {"id": ev["id"]}
    elif op == "cancel":
        SCH.finish(db, ev["id"], "cancelled", tc.now_after, tc.turn)
        r = {"id": ev["id"]}
    else:                                                # land · done
        SCH.finish(db, ev["id"], "done", tc.now_after, tc.turn, f"{ev.get('when') or ''} {ev.get('via') or ''}".strip() or op)
        r = {"id": ev["id"]}
    host.record({"tag": "v2_appt", "turn": tc.turn, "op": op, **r})


def stay_put(host, tc):
    """6A live run a (T16): the PC's move sat on the roll's ok path, the roll went the other way — and the shared end beat
    still said "he stands inside the town wall". A move the plan meant for the PC that does not happen this turn (refused
    by the way · on the path not taken · to a place the PC never heard of) → the machine's end beat: still here."""
    ch = tc.checked
    meant = [ev for p in ("always", "ok", "fail") for ev in ch["labels"][p] if ev.get("t") == "move" and ev.get("who") == PC]
    gone = any(ev.get("t") == "move" and ev.get("who") == PC for p in ("always", tc.path) for ev in ch["labels"][p])
    tried = [r for r in ch["rejected"] if r.get("t") == "move" and ("refused:travel" in str(r.get("why"))
                                                                    or "does not know" in str(r.get("why")))]
    if gone or not (meant or tried):
        return
    to = next((ev["to"] for ev in meant), "")
    tc.plan["beats"]["end"] = ATLAS.table(tc.save.db)["stay_th"].format(
        who=tc.save.name(PC), here=tc.save.place_name(tc.here), to=tc.save.place_name(to) if to else "ที่หมาย")
    host.record({"tag": "v2_stay_put", "turn": tc.turn, "to": to, "why": "path" if meant else "refused"})


def promote(host, tc, ev):
    """5A.1 · an extra becomes someone the world keeps. NPCGEN N2: the card is npcgen's (a crowd slot's locks + what the label
    states) — written here, in the turn, after the s0 checkpoint (an undo takes the person away with it)."""
    save = tc.save
    from . import npctouch as NT
    if ev.get("_shadow_miss"):                           # LIVINGWORLD W1 · the label named a regular who is not here (or already met): the old road
        host.record({"tag": "v2_promote_shadow_miss", "turn": tc.turn, "sid": ev["_shadow_miss"], "id": ev["id"], "place": tc.here})
    slot = NT.norm_slot(ev.get("crowd"))
    if slot.startswith("sh"):
        return promote_shadow(host, tc, ev, slot)
    had = NT.actor_for(save, NT.seed_key(tc.here, slot)) if slot else None
    if had:                                              # the same crowd person touched again = the same person, never a second
        host.record({"tag": "v2_promote_dup", "turn": tc.turn, "id": had, "wanted": ev["id"]})
        return
    try:
        files = NT.build(save, ev["id"], ev, tc.here, tc.now_min, tc.turn, present=tc.present)
        card = files["identity.json"]
        NT.write_card(save.db, ev["id"], files)
    except Exception as e:                               # a maker that fails must not cost the turn: the old five-field card
        host.record({"tag": "v2_promote_gen_fail", "turn": tc.turn, "id": ev["id"], "why": f"{type(e).__name__}: {e}"[:200]})
        card = {"id": ev["id"], "name": ev["name"], "role": ev["role"], "sex": ev["sex"], "src": "born", "turn": tc.turn,
                **({"age": int(ev["age"])} if str(ev.get("age") or "").lstrip("-").isdigit() else {})}
        save_write(save.db / "Actors" / ev["id"] / "identity.json", card)
        if ev.get("signature"):
            LOOKS.save(save.db, ev["id"], {"signature": [ev["signature"]]})
    save.actors[ev["id"]] = card
    save.set_where(ev["id"], tc.here_after or tc.here)
    if ev.get("told", True) is not False:
        RV.learn(save.db, ev["id"], "name", ev["name"], tc.turn, truth=ev["name"])
        tc.revealed.append(ev["id"])
    ITEMS.log_born(save.db, [{"what": "person", "id": ev["id"], "name": ev["name"], "role": ev["role"], "turn": tc.turn}])
    tc.present_after = save.present(tc.here_after)
    tc.change_lines.append(f"{ev['role']}คนนั้นชื่อ{ev['name']}" if ev.get("told", True) is not False else f"{ev['role']}คนนั้นยังอยู่ในฉาก")
    host.record({"tag": "v2_promote", "turn": tc.turn, "id": ev["id"], **({"crowd": slot} if slot else {})})


def promote_shadow(host, tc, ev, sid):
    """LIVINGWORLD W1 · a regular of this place becomes a person: shadow.touch writes the card (npcgen, the slot's own role),
    inside the turn after the s0 checkpoint — an undo takes the card away. The label's name/role/sex never overwrite it;
    the actor id IS the sid. The tail is promote()'s: the name is told, the change line, the born log, who is here."""
    from . import shadow as SH
    save = tc.save
    if sid not in {r["sid"] for r in SH.at(save, tc.here)}:      # a second promote of the same sid in one turn (or after a touch)
        host.record({"tag": "v2_promote_dup", "turn": tc.turn, "id": sid, "wanted": ev["id"]})
        return
    aid = SH.touch(save, sid, tc.turn)
    card = save.actors[aid]
    name, role = card.get("name") or ev["name"], card.get("role") or ev["role"]
    if ev.get("name") and ev["name"] != name:
        host.record({"tag": "v2_promote_shadow_name_kept", "turn": tc.turn, "id": aid, "label": ev["name"], "kept": name})
    save.set_where(aid, tc.here_after or tc.here)
    if ev.get("told", True) is not False:
        RV.learn(save.db, aid, "name", name, tc.turn, truth=name)
        tc.revealed.append(aid)
    ITEMS.log_born(save.db, [{"what": "person", "id": aid, "name": name, "role": role, "turn": tc.turn}])
    tc.present_after = save.present(tc.here_after)
    tc.change_lines.append(f"{role}คนนั้นชื่อ{name}" if ev.get("told", True) is not False else f"{role}คนนั้นยังอยู่ในฉาก")
    host.record({"tag": "v2_promote", "turn": tc.turn, "id": aid, "crowd": sid, "shadow": sid})


def dose_op(host, tc, ev, led):
    """SUBSTANCE B3 · the dose is laid on the receiver's body; the giver's hand gives up one. The Narrator hears the sign
    only — never a number, and never the player's own words/choices."""
    from . import subs as SB
    save, who, to = tc.save, ev["who"], ev["to"]
    kind = led.kind(ev["item"]) or {}
    sid = str(kind.get("substance") or "")
    d = SB.get(save.db, sid) if sid else None
    if not d:
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "dose", "why": "not a drug", "path": "apply"})
        return
    if led.count(who, ev["item"]) > 0:
        led.consume(who, ev["item"], 1, why="dose")
    r = SB.dose(save.db, to, sid, tc.now_after, by=who, how=ev.get("how") or "drink", item=ev["item"])
    if not r.get("ok"):
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "dose", "why": r.get("why"), "path": "apply"})
        return
    tc.change_lines.append(f"{save.name(who)}ให้{save.name(to)}ใช้{kind.get('name') or ev['item']}")
    row = {"who": to, "id": sid, "name": d.get("name") or sid, "sign": d.get("sign") or "",
           "kind": d.get("kind") or "", "overdose": bool(r.get("overdose")), "by": who,
           "pc_inhibitor": to == PC and (d.get("kind") == "inhibitor")}
    tc.substance_lines = getattr(tc, "substance_lines", []) + [row]
    until = int((r.get("entry") or {}).get("until") or 0)
    b = _badge(tc, to, "💊", f"{row['name']} — ฤทธิ์จนถึง {until // 60 % 24:02d}:{until % 60:02d}")
    if b:
        tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]
    host.record({"tag": "v2_substance", "turn": tc.turn, **row})


def goods_op(host, tc, bc, led, op, states, collector):
    """④ · an item/trade label run on the real ledger (the same function that checked it in ③)."""
    try:
        out = (GOODS.run_item if op[0] == "item" else GOODS.run_trade)(op[1], led, bc)
    except ITEMS.Refuse as r:                    # the checked path and the real one disagree — a bug to see, not hide
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": op[0], "why": f"apply:{r.code}", "path": "apply"})
        return
    tc.change_lines.append(out["line"])
    sub = out.get("substance") or None                 # SUBSTANCE B2 · the onset is said to the Narrator once
    if sub:
        who = op[1].get("who")
        tc.substance_lines = getattr(tc, "substance_lines", []) + [
            {"who": who, "id": sub["id"], "name": sub["name"], "sign": sub.get("sign") or "",
             "kind": sub.get("kind") or "", "overdose": bool(sub.get("overdose"))}]
        _u = int(sub.get("until") or 0)
        if _u:
            _b = _badge(tc, who, "💊", f"{sub['name']} — ฤทธิ์จนถึง {_u // 60 % 24:02d}:{_u % 60:02d}")
            if _b:
                tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [_b]
        host.record({"tag": "v2_substance", "turn": tc.turn, "who": who, **sub})
    tc.shown += out.get("shown") or []
    tc.money_shown |= bool(out.get("money"))
    for who, link in out.get("events") or []:
        if who in states:
            bodies.apply(tc.save.db, states[who], link, tc.seed, collector)


def rel_effects(host, tc):
    """5C.2 · how people feel about each other moves — once the turn's labels have run (④):
    ① the Auditor's `rel` labels (what happened, from the catalog) — witnesses here feel a share toward `to`
    ② the machine's own catches where a rule backs them: a thing given (receiver → giver: help) · a wound with `by`
       (the hurt one → `by`: harm) — skipped for a pair that already has a `rel` label this turn
    ③ meeting + time together: an NPC in the cast with words or deeds meets the one they act toward (their `to`,
       else the PC) — once a day that is time_together. PC → anyone is never kept (the player feels for the PC)."""
    save, day = tc.save, tc.now_after // 1440
    here = [a for a in dict.fromkeys(list(tc.present_after) + [c["id"] for c in tc.plan["cast"] if c.get("id")])
            if a in save.actors and a != PC]
    done = set()

    def fire(frm, to, ev, why, src):
        if frm == PC or frm == to or (frm, to) in done:
            return
        done.add((frm, to))
        moved = REL.apply(save.db, frm, to, ev, day, tc.turn, why, witnesses=[w for w in here if w not in (frm, to)])
        shifted = PERSONA.shift(save.db, frm, ev, bodies.race_of(save.actors.get(frm), save.db))   # 5D.1 · slowly
        if to == PC and REL.events()[ev].get("mature") and INTIM.mature(save):
            step = INTIM.shift_sharing(save.db, frm, ev)   # เจ้านาย 10-02 · a harem agreed (or refused) moves the acceptance
            if step:
                host.record({"tag": "v2_sharing", "turn": tc.turn, "who": frm, "ev": ev, "step": step, "now": INTIM.sharing(save, frm)})
        fact_of(tc, frm, to, ev)
        if shifted:
            host.record({"tag": "v2_persona_shift", "turn": tc.turn, "who": frm, "ev": ev, "moved": {k: str(v) for k, v in shifted.items()}})
        host.record({"tag": "v2_rel", "turn": tc.turn, "from": frm, "to": to, "ev": ev, "src": src,
                     "moved": {w: {k: str(v) for k, v in m.items()} for w, m in moved.items()}})
        words = rel_change_words(moved.get(frm) or {}, save.db, frm, to, day)
        if words:
            tc.change_lines.append(f"{save.name(frm)}→{save.name(to)}: {words}")

    labels = tc.checked["labels"]["always"] + tc.checked["labels"][tc.path]
    for ev in labels:
        if ev.get("t") == "rel":
            fire(ev["from"], ev["to"], ev["ev"], ev.get("why") or "", "label")
    for c in tc.plan["cast"]:                          # the cast's rel slot (5C run a/b: labels alone came 0-2 of 9)
        if c.get("rel") and c.get("id") in here:
            to = c.get("to") if c.get("to") in save.actors or c.get("to") == PC else PC
            fire(c["id"], to, c["rel"], (c.get("do") or "")[:80], "cast")
    for ev in labels:
        if ev.get("t") == "wound" and ev.get("by") and (ev["who"] in save.actors or ev["who"] == PC):   # STATFREEZE 12-21 · a nameless victim feels nothing in the books
            fire(ev["who"], ev["by"], "harm", "", "wound")
    for op in tc.ops:
        if op[0] == "item" and op[1].get("op") == "give" and op[1].get("to") in save.actors:
            fire(op[1]["to"], op[1]["who"], "help", f"ได้ {op[1].get('what')}", "give")
    for c in tc.plan["cast"]:
        a = c.get("id")
        if a in here and (c.get("say") or c.get("do")):
            to = c.get("to") if c.get("to") in save.actors and c.get("to") != a else PC
            REL.together(save.db, a, to, day, tc.turn)
            if to != PC and to in here:
                REL.together(save.db, to, a, day, tc.turn)


def brain_picks(host, tc, bc):
    """5D.4 ⑤ · the cast line's `pick` against the menu each NPC was given at ①. A pick (decided by the machine, or chosen
    by the Auditor from a close menu) that goes somewhere becomes an exit label, a body act a need label — checked by
    the same registry as the Auditor's own labels (a label the engine writes is not trusted more). A person the Auditor
    left out of the cast keeps doing the machine's pick quietly — no exit with no prose behind it (lesson routine_lane:
    the model that sees the scene has the last word)."""
    if not tc.minds:
        return
    save = tc.save
    types = REG.load_types()
    cast = {c["id"]: c for c in tc.plan["cast"] if c.get("id")}
    labels = tc.checked["labels"]
    had = [e for p in labels.values() for e in p]
    bc.path = "always"
    tr = TI.tiers(save)
    for a, d in tc.minds.items():
        keys = {o["key"]: o for o in d["options"]}
        c = cast.get(a)
        pk = (c or {}).get("pick")
        chosen = keys.get(pk)
        if c is None:
            how = "not_in_cast"
        elif pk is None:
            how = "no_pick"
        elif pk == "other":
            how = "other"
        elif chosen is None:
            how = "bad_pick"
        elif d["mode"] == "ai":
            how = "ai_pick"
        else:
            how = "followed" if pk == d["pick"] else "overridden"
        added = []
        if chosen and chosen.get("act") == "pursue" and how in ("followed", "ai_pick", "other") and a != PC:
            from . import shortplan as SP                # PLANSHORT P7 · the pick starts their own short plan
            pl = SP.start_auto(save, a, chosen.get("target") or PC, tc.now_min, tc.turn)
            if pl:
                host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "start", "who": a,
                             "id": pl.get("pid"), "name": pl.get("title")})
                b = _badge(tc, a, "🎯", f"แผน: {pl.get('title')}")
                if b:
                    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]
        if chosen:
            for ev in _effect_labels(tc, a, chosen, had):
                why = REG.check_label(ev, bc, types)
                if why is None:
                    mod = types[ev["t"]]
                    if hasattr(mod, "claim"):
                        mod.claim(ev, bc)
                    labels["always"].append(ev)
                    added.append(ev["t"])
                    if ev["t"] == "exit":
                        # live 5D run a T6: the Auditor echoed gerd's meal@inn but its beats kept him at his post — the
                        # exit moved him, the prose did not. Like a forced beat (3.5.1), the machine says it in `end`.
                        tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} — แล้ว{save.name(a)}ออกไปที่{save.place_name(ev['to'])} ({chosen['th']})"
                        host.record({"tag": "beat_brain_exit_appended", "turn": tc.turn, "who": a, "to": ev["to"]})
                else:
                    host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": ev["t"], "why": f"brain:{why}", "path": "always"})
        top = keys.get(d["pick"]) if d["mode"] == "machine" else None
        if top and top.get("force") and not added and pk != d["pick"]:
            forced = _force_out(host, tc, bc, types, labels, a, top, had)   # 10-20 AWAY · arousal past 90: they go anyway
            if forced:
                added, how, chosen = forced, "forced", top
        left = _leave_fallback(host, tc, bc, types, labels, a, c, had) if c and how != "forced" else None   # 10-20 LEAVE
        if left:
            added += left
            how = "leave_fallback"
        bg = keys.get(d["pick"]) if how == "not_in_cast" and d["mode"] in ("machine", "held") and tr.get(a) == "extra" else None
        if bg and bg.get("go"):
            # 5.10 live run (2026-10-02): a lunchtime crowd of extras nobody cast stayed in the inn till midnight — 12 of
            # them had 'bed@home' decided at 22:00. An extra in the background has no card and no lines (one entry on
            # [ALSO HERE]), so leaving needs no prose: the machine's exit goes through the same registry. Main/support
            # people still leave only when the Auditor casts them (the lesson above).
            for ev in [e for e in _effect_labels(tc, a, bg, had) if e["t"] == "exit"]:
                why = REG.check_label(ev, bc, types)
                if why is None:
                    types["exit"].claim(ev, bc)
                    labels["always"].append(ev)
                    added.append("exit")
                    how = "background_exit"
                else:
                    host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "exit", "why": f"brain:{why}", "path": "always"})
        doing = chosen or (keys.get(d["pick"]) if how in ("not_in_cast", "background_exit") and d["mode"] in ("machine", "held") else None)
        if how == "leave_fallback":
            doing = None                                 # LEAVE · gone: never held as 'with the PC' (W17) on the way out
        elif how == "other" and tr.get(a) != "extra" and _with_pc(c, a, labels):
            # W17 · the Auditor kept them with the PC against their menu (probe 10-10: liz walked into the forest with
            # the PC 4/4 turns on 'other', and nothing remembered it — the next turn the routine was 'decided' again):
            # held as attend:pc for its hour, so the scene goes on until it gives them a reason to leave
            doing = keys.get(f"attend:{PC}") or BRAIN.option("attend", urg=1, target=PC)
        cur = BRAIN.state(save.db, a).get("doing") or {}
        if doing and doing["key"] == f"attend:{PC}" and cur.get("key") == doing["key"] and tc.now_min >= int(cur.get("until", 0)):
            cur = {}                                         # W17 · still with the PC after the hour: chosen again = held again
        if doing and cur.get("key") != doing["key"]:
            BRAIN.commit(save.db, a, doing, tc.now_min, tc.turn, "ai" if how in ("ai_pick", "other") else "machine")
        else:
            BRAIN.seen(save.db, a, tc.turn)
            bst = BRAIN.state(save.db, a) if doing and doing.get("slot") else None
            if bst is not None and BRAIN.mark_slot(bst, doing, tc.now_min):   # STABLE 3 · the same act, a new slot
                BRAIN.save_state(save.db, a, bst)
        tc.brain.append({"who": a, "mode": d["mode"], "how": how, "pick": pk, "decided": d["pick"], "labels": added})
        host.record({"tag": "v2_brain", "turn": tc.turn, **tc.brain[-1]})


def _force_out(host, tc, bc, types, labels, a, o, had) -> list:
    """10-20 AWAY · the machine's pick was forced (lewd.json force: arousal ≥ 90) and the plan kept them here (other ·
    no pick · left out of the cast): the exit goes in anyway, said in `end` — unless the plan has a sex label for them
    this turn (เจ้านาย's one exception: a sex scene)."""
    save = tc.save
    if any(e.get("t") == "sex" and a in (e.get("who"), e.get("with"), e.get("into")) for e in had):
        host.record({"tag": "v2_force_skip", "turn": tc.turn, "who": a, "why": "sex_label"})
        return []
    # 12-07 (เจ้านาย: "ข้ามเวลา ... ขึ้นป้ายแต่ตัวละครยังอยู่กับเรา") · a time skip or a sleep is not the moment to slip
    # away mid-scene: the skip/sleep systems own where people are then
    if int(tc.skip_min or 0) + int(getattr(tc, "jumped", 0) or 0) >= JUMP_FLOAT_MIN:
        host.record({"tag": "v2_force_skip", "turn": tc.turn, "who": a, "why": "time_skip"})
        return []
    if any(BRAIN.is_asleep((store.load(save.db, "actor", x) or {}).get("values")) for x in (a, PC)):
        host.record({"tag": "v2_force_skip", "turn": tc.turn, "who": a, "why": "asleep"})
        return []
    out = []
    for ev in _effect_labels(tc, a, o, had):
        why = REG.check_label(ev, bc, types)
        if why is not None:
            host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": ev["t"], "why": f"force:{why}", "path": "always"})
            continue
        mod = types[ev["t"]]
        if hasattr(mod, "claim"):
            mod.claim(ev, bc)
        labels["always"].append(ev)
        out.append(ev["t"])
        if ev["t"] == "exit":
            tc.plan["beats"]["end"] = (f"{tc.plan['beats']['end']} — แล้ว{save.name(a)}ก็ทนไม่ไหว ขอตัวด้วยข้ออ้างสั้นๆ "
                                       f"แล้วรีบออกไปที่{save.place_name(ev['to'])} (อารมณ์ค้างจนต้องไปจัดการตัวเองที่ลับตา — ห้ามเล่าสิ่งที่ทำข้างใน)")
    host.record({"tag": "v2_force_out", "turn": tc.turn, "who": a, "added": out})
    return out


def gone_in_beats(tc) -> list:
    """10-20 AWAY · people out on an errand (not back yet) whom the plan's beats or cast still have here — live probe A4:
    the enter was refused, yet `mid` had Liz walk out of the kitchen with a towel, and the prose followed the beats."""
    save, plan = tc.save, tc.checked.get("plan") or {}
    text = json.dumps([plan.get("beats"), [{k: c.get(k) for k in ("do", "say")} for c in plan.get("cast") or []]], ensure_ascii=False)
    out = []
    for a in save.npcs():
        if a in (tc.present or []) or not AWAY.until(save.db, a, tc.now_min):
            continue
        card = save.actors.get(a) or {}
        if any(n and len(str(n)) >= 2 and str(n) in text for n in {save.name(a), card.get("short"), card.get("alias")}):
            out.append(a)
    return out


def intent_marks(host, tc):
    """STABLE 2 (10-24) · each cast line's `next` → the person's brain file (brain.set_intent): the clock's schedule does
    not take them anywhere else until it is done (เจ้านาย: "ระบบดันพยายามส่ง NPC กลับมาทั้งที่ก่อนหน้านี้บอกว่าจะไปนอนแล้ว")."""
    save = tc.save
    for c in tc.plan.get("cast") or []:
        a, nx = c.get("id"), c.get("next")
        if not nx or a == PC or a not in save.actors:
            continue
        it = BRAIN.set_intent(save.db, a, nx, tc.now_min, tc.turn)
        host.record({"tag": "v2_intent", "turn": tc.turn, "who": a, **{k: v for k, v in it.items() if k != "turn"}})


def next_unlabelled(tc) -> list:
    """STABLE 2 · ป้ายใหม่ต้องมีถามซ้ำ: a named person whose own plan line leaves the scene or goes to bed (leave.read — the
    words only ASK, the planner answers) with no `next` → their ids. A forced or brain-made exit is added later and
    never asked here."""
    from . import leave as LV
    out = []
    for c in tc.checked["plan"].get("cast") or []:
        a = c.get("id")
        if a and a != PC and not c.get("next") and LV.read(c.get("do")):
            out.append(a)
    return out


def away_marks(host, tc, labels):
    """10-20 AWAY · after the where-ops: each NPC exit gets its errand time (away.json floor · the label's min) — and a
    forced lewd exit its release at once, in the room it went to (the time is the act's)."""
    save = tc.save
    cast = {c["id"]: c for c in tc.plan.get("cast") or [] if c.get("id")}
    forced = {b["who"] for b in getattr(tc, "brain", None) or [] if str(b.get("decided") or "").startswith("seek_private")}
    for ev in labels:
        if ev.get("t") != "exit" or ev.get("who") == PC:
            continue
        a = ev["who"]
        if a in (getattr(tc, "where_held", None) or []):    # LWFIX 12-13 · their where-op had no way: they never left, no errand
            continue
        if a in (getattr(tc, "tremor_held", None) or []):   # FACEHAB H2 12-12 · their exit was held (weak legs): no errand, no forced release
            continue
        if a in forced:
            lw = AWAY.table()["lewd"]
            e = LEWD.release_now(save, a, tc.now_min, tc.seed, tc.turn, record=host.record) if LEWD.forced(save, a, tc.now_min) \
                or LEWD.seeking(save, a) else {}
            mins, what = max(int(lw["min"]), int(e.get("mins") or 0)), lw["th"]
        else:
            mins, what = AWAY.minutes(ev.get("for"), ev.get("min"), (cast.get(a) or {}).get("do"))
            if not mins and not ev.get("for") and _asked(tc, a):   # probe A3: "ช่วยไปเอาน้ำในครัวมาให้หน่อย" — her line
                mins, what = AWAY.minutes(None, None, tc.player_input)   # only 'went toward the kitchen'
        if mins and AWAY.until(save.db, a, tc.now_min) >= int(tc.now_min) + mins:
            continue                                      # LWFIX 12-13 · already on a longer hold (a far where-op): an errand never shortens it
        if mins:
            AWAY.mark(save.db, a, tc.now_min, mins, what, ev.get("to"))
            if a not in forced:
                tc.away_new = getattr(tc, "away_new", []) + [(a, ev.get("to"), what, int(tc.now_min) + mins)]
            host.record({"tag": "v2_away", "turn": tc.turn, "who": a, "to": ev.get("to"), "min": mins, "for": what})


def _leave_fallback(host, tc, bc, types, labels, a, c, had) -> list:
    """10-20 LEAVE · the cast line says `a` leaves (or goes to bed) and no exit/move came for them → the machine's exit
    (their bedroom at night · home · next door) and, going to bed in the evening/night, the sleep itself (sleep.start —
    not sleepy yet does not matter: they were sent to bed and went). → the label kinds added."""
    from . import leave as LV
    if any(e.get("who") == a and e.get("t") in ("exit", "move") for p in labels.values() for e in p):
        return []
    kind = LV.read(c.get("do"))
    if not kind and AWAY.row_of(c.get("do")) and LV.named(tc.save, tc.here, c.get("do")):
        kind = "leave"                                   # 10-20 AWAY · an errand to a room the line names ('ไปเอาน้ำในครัว')
    if not kind:
        return []
    if kind == "leave" and LV.sent_to_bed(tc.player_input):
        kind = "bed"                                     # live T23: "ขึ้นไปนอนเถอะ" … and he went up
    save = tc.save
    to = LV.target(save, a, kind, tc.here, tc.now_min, c.get("do"))
    if not to:
        return []
    out = []
    ev = {"t": "exit", "who": a, "to": to}
    why = REG.check_label(ev, bc, types)
    if why is not None:
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "exit", "why": f"leave:{why}", "path": "always"})
        return []
    types["exit"].claim(ev, bc)
    labels["always"].append(ev)
    out.append("exit")
    if kind == "bed" and LV.night(tc.now_min) and not any(e.get("who") == a and e.get("t") == "need" for e in had) \
            and not BRAIN.is_asleep((getattr(tc, "states_pre", {}).get(a) or {}).get("values")):
        sl = {"t": "need", "who": a, "act": BRAIN.table()["asleep"]["start_event"]}
        if REG.check_label(sl, bc, types) is None:
            labels["always"].append(sl)
            out.append("need")
            bst = BRAIN.state(save.db, a)                # held asleep till morning: the schedule's alarm does not call them
            bst.pop("doing", None)
            BRAIN.save_state(save.db, a, dict(bst, bed_until=LV.morning(tc.now_min)))
    host.record({"tag": "v2_leave_fallback", "turn": tc.turn, "who": a, "to": to, "kind": kind, "added": out})
    return out


def _with_pc(c, a, labels) -> bool:
    """W17 · a cast line that is WITH the PC: something said or done toward the PC (`to` pc, or no `to`), or a move
    to where the PC moves this turn."""
    if (c.get("say") or c.get("do")) and c.get("to", PC) in (PC, None, ""):
        return True
    moves = {e.get("who"): e.get("to") for p in labels.values() for e in p if e.get("t") == "move"}
    return a in moves and moves.get(PC) is not None and moves[a] == moves[PC]


def _effect_labels(tc, a, o, had) -> list:
    """What the machine does for a pick: going somewhere → exit · a body act the place allows → need. Never a second
    label of the same kind for the same person (the Auditor's own wins)."""
    save = tc.save
    mine = [e for e in had if e.get("who") == a]
    if o.get("go") and o["go"] in save.places:
        if not any(e.get("t") in ("exit", "move") for e in mine):
            return [{"t": "exit", "who": a, "to": o["go"]}]
        return []
    act = o.get("need")
    if act and not any(e.get("t") == "need" for e in mine) and BRAIN.can_do(save, a, tc.here, act):
        return [{"t": "need", "who": a, "act": act}]
    if o["act"] not in BRAIN.SLEEP_ACTS and BRAIN.is_asleep((getattr(tc, "states_pre", {}).get(a) or {}).get("values")) \
            and not any(e.get("t") == "need" for e in mine):
        return [{"t": "need", "who": a, "act": BRAIN.table()["asleep"]["end_event"]}]   # a sleeper who picked something else gets up first
    return []


def act_cl_mins(tc) -> int:
    """CLIMAX C7 (live ข้างบ้าน T24-T32: an act going on was sized 'task' = 30 min every other turn — 174 game minutes for
    nine beats) · the minutes a turn's act counts into the near-finish meter: at most climax.act_turn_cap_min, unless the
    player skipped the time themselves (jump) — then all of it."""
    m = int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0)
    return m if getattr(tc, "jumped", None) else min(m, int(INTIM.ctable()["act_turn_cap_min"]))


def power_consent(host, tc, ev):
    """PEEK P4 (consent: void) · one of the pair is under the other's charm/control/sleep power and would not have taken
    it on their own (RESTRAIN.willing) → the label is forced, and the power's holder is the one who did it (power_by ·
    machine_crimes → sexual_assault). The PC's own yes is the player's (14.4): never rewritten."""
    save = tc.save
    a, b = ev.get("who"), ev.get("with")
    if not a or not b or a == b:
        return
    for x, y in ((a, b), (b, a)):
        if y == PC:
            continue
        for pid, e in POWERS.active(save, y, tc.now_after).items():
            if e.get("consent") == "void" and e.get("by") == x and not RESTRAIN.willing(save, y, x, tc.now_after):
                ev["consent"], ev["power_by"], ev["power_to"] = "forced", x, y
                host.record({"tag": "v2_power_consent", "turn": tc.turn, "by": x, "to": y, "id": pid})
                tc.power_lines = (getattr(tc, "power_lines", None) or []) + [
                    f"{save.name(y)}ไม่ได้เต็มใจจริง — ยอมเพราะพลังของ{save.name(x)} (เท่ากับไม่ยินยอม)"]
                return


def power_breaks(host, tc):
    """PEEK P4 (breaks_on) · an unseen one who touched someone (a sex label with another) or struck (a wound `by`) shows."""
    save = tc.save
    labels = tc.checked["labels"]["always"] + tc.checked["labels"].get(tc.path, [])
    for a in [PC] + list(tc.present_after or []):
        on = POWERS.is_on(save, a, tc.now_after, "invisible")
        if not on:
            continue
        hit = []
        if "touch" in (on.get("breaks_on") or []):
            hit += [e for e in labels if e.get("t") == "sex" and a in (e.get("who"), e.get("with")) and e.get("who") != e.get("with")]
        if "attack" in (on.get("breaks_on") or []):
            hit += [e for e in labels if e.get("t") == "wound" and e.get("by") == a]
        if hit:
            POWERS.drop_on(save.db, a, on["id"])
            tc.power_lines = (getattr(tc, "power_lines", None) or []) + [f"{save.name(a)}หลุดจากการล่องหน — ปรากฏตัวให้เห็นแล้ว"]
            host.record({"tag": "v2_power_break", "turn": tc.turn, "who": a, "id": on["id"], "by": hit[0].get("t")})


def sex_op(host, tc, ev, states):
    """5F.1 · one sex label: meters, peaks, the ladder, the axes, the cycle — then what people saw (a fact) and the
    jealousy of those on the ladder with the PC who now know."""
    save = tc.save
    asleep = {a for a in tc.present_after if BRAIN.is_asleep((states.get(a) or {}).get("values"))}
    here = [a for a in tc.present_after if a not in asleep]
    pcp, _lift = INTIM.pc_pose(tc.player_input)          # SIZEPLAY S1 · a mouth act the wrong way round is turned first
    INTIM.mouth_side(ev, {**{c.get("id"): INTIM.pose_of(c.get("pos")) for c in (getattr(tc, "plan", None) or {}).get("cast") or []
                             if c.get("id")}, PC: pcp})
    pose_prep(tc, ev)                                    # POSES · the player's pose wins · a held one goes on
    power_consent(host, tc, ev)                          # PEEK P4 · a yes made by a power is no yes
    out = INTIM.apply_sex(save, ev, tc.now_after, tc.seed, tc.turn, witnesses=here,
                          share=getattr(tc, "intim_share", None), once=getattr(tc, "intim_once", None),   # MULTI
                          mins=int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0),   # EXPMIN · the act's time, not the road
                          cl_mins=act_cl_mins(tc))                                 # CLIMAX C7 · a beat is a few minutes
    DEPTH.attach(save, ev, out, tc.player_input, tc.turn, now_min=tc.now_after, place=tc.here_after)   # SIZEPLAY · ANATOMY · DEPTHFIX
    DEPTH.spray(save, ev, out, tc.player_input, tc.turn, now_min=tc.now_after)   # CUMFX · force · reach · outside · overflow · a long release
    tc.intim_out = (getattr(tc, "intim_out", None) or []) + [out]
    INTIM.face_turn(save, ev, out, tc.now_after, tc.turn, mins=max(0, int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0)))   # FB9 F3 · the face level, every intimate turn (held · climbs · never jumps back)
    # DEPTHFIX · a gate the story just opened inside this scene — one badge, the receiver named
    for _who, _f in (out.get("fit") or {}).items():
        if ((_f.get("depth") or {}).get("opened_this_turn")):
            _b = _badge(tc, _who, "🔓", DEPTH.gate_badge(_f["depth"]))     # DEPTH2 12-07 · names the gate
            if _b:
                tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [_b]
    rl = out.get("roles") or {}                          # ACTS · what the act was for each body (counted: sex.fin · TIMES come from tally.times)
    pres = pose_after(host, tc, ev, out)                 # POSES · held on both bodies · first time · stamina · where it landed
    from . import stamina as STAMINA
    STAMINA.sync_states(tc.save, states)                # FB9 F3 · a later event op must not save the strength from before the act
    group_after(host, tc)                                # POSES · 3-4 people in this turn's labels → their group arrangement
    host.record({"tag": "v2_sex", "turn": tc.turn, **{k: v for k, v in ev.items() if k != "t"}, "act": out.get("act") or ev["act"],
                 "fat": pres.get("fat") or None,
                 "peaked": out["peaked"],
                 "rungs": out["rungs"], "row": out["row"], "stage": out["stage"],
                 "conceived": bool(out["conceived"]), "sti": out["sti"], "moved": out["moved"], "chain": out["chain"],
                 "relabeled": out.get("relabeled"), "fit": out.get("fit"), "cl": out.get("cl"),
                 "cum": out.get("cum"), "condom": out.get("condom"), "face": out.get("face"),
                 "ar": {x: INTIM.body(save.db, x).get("ar") for x in (out.get("cl") or {})},
                 "gave": [a for a, r in rl.items() if r.get("give")], "got": [a for a, r in rl.items() if r.get("get")],
                 "lead": next((a for a, r in rl.items() if r.get("lead")), None),
                 "into": next((a for a, r in rl.items() if r.get("inside")), None)})
    weight = "small" if ev.get("consent") in ("willing", "asleep") else "big"   # SNEAK · asleep: no news of it travels
    got = next((a for a, r in rl.items() if r.get("get")), ev["with"])
    act_w = INTIM.act_th(out.get("act") or ev["act"], (save.actors.get(got) or {}).get("sex"))
    f = KNOWS.add_fact(save.db, "intimate", list(dict.fromkeys([ev["who"], ev["with"]])),
                       f"{save.name(ev['who'])}กับ{save.name(ev['with'])}: {act_w}" if ev["who"] != ev["with"]
                       else f"{save.name(ev['who'])}: {act_w}", weight, tc.now_after, tc.turn)
    seen = KNOWS.witness(save, f, _pc_eyes(tc) + here, tc.now_after)
    INTIM.jealousy(save, f, seen, tc.now_after // 1440, tc.turn, host.record)
    RESTRAIN.after_sex(save, ev, tc.now_after, tc.turn, witnesses=here, record=host.record)   # RESTRAIN · NTR · the doer's cost


def pose_prep(tc, ev):
    """POSES · before the act is applied: a pose the player named is LOCKED onto a label the PC is in (when the pose is one
    of this act's) · the player's how (mods) and where it lands (at) join it · a label with no pose keeps the one the pair
    already held last turn (the arrangement goes on until something changes it)."""
    save = tc.save
    pk = getattr(tc, "pose_pick", None) or {}
    act = INTIM.act_id(ev.get("act")) or ev.get("act")
    if PC in (ev.get("who"), ev.get("with")):
        r = POSES.spec(pk.get("pose"), save.db)
        if r and (act in (r.get("acts") or []) or r.get("cat") == "group"):
            if ev.get("pose") and ev["pose"] != pk["pose"]:
                ev["pose_auditor"] = ev["pose"]
            ev["pose"], ev["pose_locked"] = pk["pose"], True
        elif pk.get("described") and (ev.get("pose") or ev.get("pose_free")):
            ev["pose_locked"] = True                     # 10-19 · the Auditor matched the player's own description
            ev["pose_described"] = True                  # (live K6: pose_by was left out — the match is still the player's)
        if pk.get("mods"):
            ev["mods"] = list(dict.fromkeys(list(ev.get("mods") or []) + pk["mods"]))
        if pk.get("at"):
            ev["at"] = pk["at"]
    cue = POSES.cue_cat(getattr(tc, "player_input", "")) if PC in (ev.get("who"), ev.get("with")) else None
    r0 = POSES.spec(ev.get("pose"), save.db)
    if cue and act in (POSES.cats().get(cue) or {}).get("acts", []) and r0.get("cat") != cue:
        give, get = POSES.roles_of(save, ev)              # 10-19 live K9: 'ลึกจนสุดคอ' came back as a plain oral pose
        alt = POSES.in_cat(save, ev.get("pose") or "", cue, give, get) if ev.get("pose") else \
            next((k for k, x in POSES.poses(save.db).items() if x.get("cat") == cue and not POSES.blockers(save, x, give, get)), None)
        if alt:
            ev["pose_cue_from"], ev["pose"] = ev.get("pose"), alt
            if getattr(tc, "pose_pick", None) and (tc.pose_pick.get("described") or tc.pose_pick.get("pose")):
                ev["pose_locked"] = True
    r = POSES.spec(ev.get("pose"), save.db)
    if r.get("twin") and ev.get("who") != ev.get("with"):  # live K7: the Auditor sent wall_carry for a small man and a
        give, get = POSES.roles_of(save, ev)              # 190 cm woman — the arrangement only works with HER lifting
        if "lift" in POSES.blockers(save, ev["pose"], give, get) and not POSES.blockers(save, r["twin"], give, get):
            ev["pose_twin_from"], ev["pose"] = ev["pose"], r["twin"]
    if not ev.get("pose") and not ev.get("pose_free") and ev.get("who") != ev.get("with"):
        now = POSES.state(save.db, ev["who"])["now"]
        if now.get("free") and now.get("with") == ev.get("with") and int(tc.turn) - int(now.get("last_turn") or -9) <= 1:
            ev["pose_free"], ev["pose_held"] = now["free"], True      # the player's own arrangement goes on
            return
        held = POSES.spec(now.get("pose"), save.db)
        last = (POSES.state(save.db, ev["who"])["seen"].get(now.get("pose")) or {}).get("last_turn")
        if held and now.get("with") == ev.get("with") and act in (held.get("acts") or []) and last is not None \
                and int(tc.turn) - int(last) <= 1:
            ev["pose"], ev["pose_held"] = now["pose"], True


def group_after(host, tc):
    """Once a turn, after the first sex label: 3-4 people in this turn's sex labels → the group pose that matches them
    (poses.infer_group) — told to the Narrator with each role's name, counted as a start for each of them (pose.<id>)."""
    if getattr(tc, "group_done", False):
        return
    tc.group_done = True
    labels = [op[1] for op in getattr(tc, "ops", None) or [] if op[0] == "sex"]
    # BODYCHANNELS 11-13 (Q6 A) · a group pose the label named wins; else the engine infers one. Either way, report
    # which of its roles this turn's labels actually fill — an empty role is a fact, not something to invent.
    explicit = next((str(ev.get("pose")) for ev in labels
                     if ev.get("pose") and POSES.spec(ev.get("pose"), tc.save.db).get("cat") == "group"), "")
    pid, asg, filled, missing = explicit, {}, set(), set()
    if pid:
        asg, filled, missing = POSES.group_cover(tc.save, labels, pid)
    else:
        g = POSES.infer_group(tc.save, labels)
        if not g:
            return
        pid, asg = g
        _asg2, filled, missing = POSES.group_cover(tc.save, labels, pid)
        if _asg2:
            asg = _asg2
    tc.pose_out = (getattr(tc, "pose_out", None) or []) + [
        {"group": pid, "assign": asg, "pose": None, "roles": sorted(filled), "missing": sorted(missing)}]
    for role, a in asg.items():
        st = POSES.state(tc.save.db, a)
        if st["now"].get("group") != pid:
            host.record({"tag": "v2_pose", "turn": tc.turn, "who": a, "to": None, "pose": pid, "cat": "group",
                         "first": not st["seen"].get(pid), "locked": False})
            st["seen"].setdefault(pid, {"n": 0, "first_turn": tc.turn})["n"] = int(st["seen"].get(pid, {}).get("n") or 0) + 1
            st["now"]["group_since_turn"] = int(tc.turn)
            st["now"]["group_since_min"] = int(getattr(tc, "now_after", 0) or getattr(tc, "now_min", 0) or 0)
        st["now"]["group"] = pid
        st["now"]["group_role"] = role
        st["now"]["group_missing"] = sorted(missing)
        st["seen"][pid]["last_turn"] = int(tc.turn)
        POSES.save_state(tc.save.db, a, st)


_AT_PART = {"mouth": "mouth", "hand": "hands", "chest": "chest", "thighs": "thighs", "feet": "elsewhere", "toy": "elsewhere",
            "hair": "hair", "armpit": "elsewhere", "buttocks": "buttocks", "skin": "elsewhere"}


def pose_after(host, tc, ev, out) -> dict:
    """POSES · after the act: the pose kept on both bodies (poses.apply), a v2_pose record when one starts (counted:
    pose · pose.<id> · pose.first), vital.stamina for the minutes in it, and where a man's climax landed (fat → tally
    sex.finish_at.<x> · now.finish_at): the label's/player's `at`, else what the act says (inside · the mouth · the hand)."""
    save = tc.save
    res = {}
    if ev.get("pose") or ev.get("pose_free"):            # 10-19 · pose_free = the player's own arrangement (no catalog pose)
        res = POSES.apply(save, ev, out, tc.now_after, tc.turn, place=tc.here_after, locked=ev.get("pose_locked"))
    mins = int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0)
    if res:
        tc.pose_out = (getattr(tc, "pose_out", None) or []) + [res]
        res["stamina"] = POSES.stamina_cost(save, res, mins, pre=getattr(tc, "stam_pre", None), now=tc.now_after)
        if res.get("changed"):
            for me, other in ((res["give"], res["get"]), (res["get"], res["give"])):
                if me:
                    host.record({"tag": "v2_pose", "turn": tc.turn, "who": me, "to": other, "pose": res["pose"],
                                 "cat": res.get("cat"), "first": me in res["first"], "locked": res["locked"]})
                    host.record({"tag": "v2_pose_cat", "turn": tc.turn, "who": me, "to": other, "cat": res.get("cat")})
        if res.get("on") and res["on"].get("new"):
            host.record({"tag": "v2_prop_new", "turn": tc.turn, "place": tc.here_after, "prop": res["on"]["id"],
                         "h": ev.get("on_h")})
    else:                                                  # NEEDFIX · no pose applied (the pair's first turns, an act the
        st = POSES.act_stamina_cost(save, ev, out, mins, pre=getattr(tc, "stam_pre", None), now=tc.now_after)   # catalog has no pose for): the act itself still tires them
        if st:
            tc.act_stamina = (getattr(tc, "act_stamina", None) or []) + [st]
    fat = {}
    rl = out.get("roles") or {}
    mods = set(ev.get("mods") or [])
    for me in out.get("peaked") or []:
        if (save.actors.get(me) or {}).get("sex") != "male" or me not in rl:
            continue
        r = rl[me]
        if ev.get("at"):
            fat[me] = ev["at"]
            continue
        o = rl.get(r.get("with")) or {}
        part = ((o.get("got") if r.get("give") else o.get("used")) or [""])[0]
        if r.get("give") and o.get("inside"):
            fat[me] = "in_condom" if "condom" in mods else "inside"
        elif part:
            fat[me] = _AT_PART.get(part, "inside" if part in ("genitals", "anus") else "elsewhere")
    res["fat"] = fat
    return res


def fact_of(tc, frm, to, ev):
    """5E.3 · a catalog event becomes something people know: everyone here and awake saw it (the PC too). Big ones
    travel as news at the next day boundaries; small ones are only for those who saw them, and fade."""
    kt = KNOWS.table()["events"]
    weight = "big" if ev in kt["big"] else "small" if ev in kt["small"] else None
    if not weight:
        return None
    save = tc.save
    th = REL.events()[ev]["th"].split(" · ")[0]
    f = KNOWS.add_fact(save.db, ev, [to, frm], f"{save.name(to)} → {save.name(frm)}: {th}", weight, tc.now_after, tc.turn)
    # who slept through it: judged at the START of the turn (the event happened inside it) — someone the body walk put
    # to sleep in the turn's last minutes still saw it, and whoever acts in the cast was awake for it by definition
    # (life_test N1, 1 in 20 seeds: marta caught the lie, then her sleep meter crossed the line and she "never saw it")
    pre, post = getattr(tc, "states_pre", {}) or {}, getattr(tc, "states_after", {}) or {}
    acting = {c["id"] for c in tc.plan["cast"] if c.get("id") and (c.get("say") or c.get("do"))}
    asleep = {a for a in tc.present_after if a not in acting and BRAIN.is_asleep(((pre.get(a) or post.get(a)) or {}).get("values"))}
    KNOWS.witness(save, f, _pc_eyes(tc) + list(tc.present_after), tc.now_after, asleep=asleep)
    return f


def rel_change_words(moved: dict, db, frm, to, day) -> str:
    """'ไว้ใจ↓ (ไม่ค่อยไว้ใจ) · แค้น↑ (ขุ่นเคือง)' — the axes this event moved, each with its word now."""
    rec = REL.now(db, frm, to, day)
    if not rec:
        return ""
    out = []
    for ax in REL.AXES:
        d = moved.get(ax)
        if d:
            w = REL.word(ax, rec["axes"][ax])
            out.append(f"{REL.table()['axes'][ax]['label']}{'↑' if d > 0 else '↓'}" + (f" ({w})" if w else ""))
    return " · ".join(out)


def speech_styles(tc):
    """5B · ④ picks how each speaker talks this turn — to whom (the cast line's `to`, else the PC), in what mood (their
    emo labels), and a seeded share for a mixed speaker — and writes it on their cast line for the Narrator."""
    save = tc.save
    for c in tc.plan["cast"]:
        if not c.get("id") or not c.get("say"):
            continue
        to = c.get("to") if c.get("to") in save.actors else PC
        st = SPEECH.style(save, c["id"], to, c.get("emo"), tc.seed, tc.turn)
        if st:
            tc.styles[c["id"]] = st
            c["style_th"] = SPEECH.style_words(save, c["id"], to, st)


def drop_double_meals(host, tc, ops) -> list:
    """An `item eat` already moves the needs through the food's own event row — a `need` meal label for the same
    person in the same turn would feed them twice."""
    eaters = {op[1]["who"] for op in ops if op[0] == "item" and op[1].get("op") == "eat"}
    if not eaters:
        return ops
    food = {(k.get("food") or {}).get("event") for k in ITEMS.catalog(tc.save.db).values()} - {None}
    out = []
    for op in ops:
        if op[0] == "event" and op[1] in eaters and op[2] in food:
            host.record({"tag": "beat_note", "turn": tc.turn, "note": f"need_meal_dropped:{op[1]}:{op[2]}"})
            continue
        out.append(op)
    return out


def skill_roll(host, tc) -> dict:
    """4.6 · the PC's attempt, rolled by the machine: skill level (after rust) × the body's ceiling + pain · mind ·
    tool → logistic chance → a die tied to the ACTION (seed, turn, actor, skill, diff, target) → one of 4 grades.
    XP goes to the skill and its category at once (4.7); a new word is a floating line, never narrated."""
    save, act = tc.save, tc.plan["act"]
    t = SK.table()
    sheet = SK.load(save.db, PC)
    sid = act.get("skill")
    if sid and sid not in sheet["skills"]:
        ns = act.get("new_skill") or {}
        if not ITEMS.ID_RE.match(sid):
            host.record({"tag": "beat_note", "turn": tc.turn, "note": f"skill_bad_id:{sid}"})
            sid = None
        else:
            e = SK.ensure(sheet, sid, name=ns.get("name") or sid, cat=ns.get("cat"))
            ITEMS.log_born(save.db, [{"what": "skill", "id": sid, "name": e["name"], "cat": e.get("cat"), "turn": tc.turn}])
    if not sid:
        host.record({"tag": "beat_note", "turn": tc.turn, "note": "two_way_without_skill"})
    entry = sheet["skills"].get(sid) if sid else None
    bd = BODY.load(save.db, PC)
    caps = BODY.caps(bd["wounds"], bd["lost"], tc.now_min)
    pain = BODY.pain(bd["wounds"], tc.now_min)
    st = store.load(save.db, "actor", PC)
    mind = (st or {}).get("values", {}).get(t["mods"]["mind_value"])
    tool, tool_q = act.get("tool"), None
    if tool:
        led = ITEMS.ledger_for(save, tc.now_min, tc.turn)
        if led.count(PC, tool) and not any(r.get("broken") for r in led.rows(PC, tool)):
            tool_q = "good" if "quality:good" in ((led.kind(tool) or {}).get("tags") or []) else "ok"
        else:
            tool = None
    value, parts = SK.value(entry, tc.now_min, caps=caps, pain=pain, mind=mind, tool=tool_q,
                            needs_tool=bool(sid and sid in t["needs_tool"]))
    p = SK.chance(value, act["diff"])
    u = SK.die(tc.seed, tc.turn, PC, sid or "-", act["diff"], die_target(tc, act.get("target")))
    g = SK.grade(u, p)
    lvl = SK.rusted(entry, tc.now_min) if entry else int(t["untrained"])
    res = {"skill": sid, "name": (entry or {}).get("name") or act.get("intent", "")[:30], "diff": act["diff"],
           "value": float(value), "p": float(p), "u": float(u), "grade": g, "manner": SK.manner(lvl), "parts": parts,
           "tool": tool, "trains_body": bool(entry and (t["cats"].get(entry.get("cat")) or {}).get("trains_body"))}
    if entry:
        aw = SK.award(sheet, sid, act["diff"], g, tc.now_min)
        res.update({"xp": float(aw["xp"]), "from": aw["from"], "to": aw["to"]})
        if aw["band_to"] != aw["band_from"] and aw["to"] > aw["from"]:
            tc.skill_ups.append({"name": entry["name"], "band": aw["band_to"]})
        SK.save(save.db, PC, sheet)
    host.record({"tag": "v2_roll", "turn": tc.turn, **{k: v for k, v in res.items() if k != "parts"}})
    return res


def die_target(tc, target) -> str:
    """The target that goes into the die: a person in the scene or a thing that exists — never the scene itself or
    free text. Seed probe 2026-10-01 (20 asks of one turn): the Auditor wrote target null 11× and "place:inn" 8×
    for the same lock ⇒ 45% of undos would have re-rolled. A place is where the act happens, not what it is done to."""
    t = str(target or "").strip()
    if not t or t.startswith("place:"):
        return ""
    if t == PC or t in tc.present or t in tc.save.actors:
        return t
    led = ITEMS.ledger_for(tc.save, tc.now_min, tc.turn)
    if ITEMS.is_piece(t) or t in led.cat:
        return t
    return ""


def roll_event(tc) -> dict:
    """13.3 · the floating line — sent AFTER the Narrator's first words, or it would give the outcome away."""
    r = tc.roll
    return {"type": "roll", "text": " · ".join(x for x in (r["name"], SK.table()["diff_th"][r["diff"]],
                                                           SK.table()["grade_th"][r["grade"]]) if x),
            "grade": r["grade"]}


def holdings(db):
    """7-b · the PC's box as it is on disk: {"money": n, "items": {kind: [name, n]}} · None when there is no box yet (a
    first touch inside the turn would read as everything just arrived). Worn and in-hand count as held."""
    d = save_read(ITEMS.box_fp(db, PC), None)
    if d is None:
        return None
    mid, cat = ITEMS.economy()["money"]["id"], None
    out = {"money": 0, "items": {}}
    for r in d.get("rows") or []:
        if r.get("at") == "stock":
            continue
        if r["k"] == mid:
            out["money"] += int(r.get("n") or 0)
            continue
        if not r.get("name") and cat is None:
            cat = ITEMS.catalog(db)
        e = out["items"].setdefault(r["k"], [r.get("name") or (cat.get(r["k"]) or {}).get("name") or r["k"], 0])
        e[1] += int(r.get("n") or 0)
    return out


def holding_floats(db, before) -> list:
    """7-b (plan UI 7 · v2 เฟส 7 7.2) · money in/out and things into the bag this turn, as floating lines — compared on
    disk before ④ and after it, so every path that moves a thing (trade · loot · a fine · a gift) is caught by one
    look rather than one line per path. Things that left are not floated (the prose says where they went)."""
    after = holdings(db)
    if before is None or after is None:
        return []
    out = []
    dm = after["money"] - before["money"]
    if dm:
        out.append({"type": "money", "text": ("+" if dm > 0 else "−") + ITEMS.money_words(db, abs(dm)), "grade": "in" if dm > 0 else "out"})
    for k, (name, n) in after["items"].items():
        got = n - (before["items"].get(k) or [None, 0])[1]
        if got > 0:
            out.append({"type": "item", "text": "+ " + name + (f" ×{got}" if got > 1 else ""), "grade": "in"})
    return out


def things_unlabelled(tc) -> list:
    """The player's line handles a thing (a verb from economy.thing_verbs) and the plan has no item/trade label on
    any path, not even a refused one → the verbs found (the reason the repair names). [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") in ("item", "trade") for p in ch["labels"].values() for ev in p):
        return []
    if any(r.get("t") in ("item", "trade") for r in ch["rejected"]):
        return []
    low = tc.player_input.lower()
    # a verb inside the name of a person or place is not an act: "เด็กขายแอปเปิล" holds ขาย (5C run c/d: 3 of 11 re-asks)
    save = tc.save
    for nm in sorted({str(x).lower() for a in save.actors.values() for x in (a.get("name"), a.get("alias"), a.get("role")) if x}
                     | {str(p.get("name")).lower() for p in save.places.values() if p.get("name")}, key=len, reverse=True):
        if len(nm) >= 3:
            low = low.replace(nm, " ")
    return [v for v in ITEMS.economy().get("thing_verbs") or [] if v in low]


_MOVES = None


def moves_table() -> dict:
    global _MOVES
    if _MOVES is None:
        from pathlib import Path
        _MOVES = json.loads((Path(__file__).resolve().parent / "data" / "core" / "moves.json").read_text(encoding="utf-8"))
    return _MOVES


def go_targets(save, here: str, line: str) -> list:
    """The place the player's line goes to: a going verb (data/core/moves.json), then — within `gap` characters — a
    stretch of a known place's name (≥ `gram` characters, not also in the name of where the PC stands) or one of its own
    `alias` words (what people call it: the inn's hall is "โถง"). → [the best-covered place] or []."""
    t = moves_table()
    n, gap = int(t["gram"]), int(t["gap"])
    low = line.lower()
    for w in t.get("not_go") or []:
        low = low.replace(w, " " * len(w))
    for w in t.get("speech_words") or []:              # "ถามว่าเธอเคยเข้าป่าไหม" — a question about a place, not a step
        i = low.find(w)
        while i >= 0:
            j = low.find(" ", i + len(w))
            j = len(low) if j < 0 else j
            low = low[:i] + " " * (j - i) + low[j:]
            i = low.find(w, j)
    starts = [i + len(v) for v in t["go_verbs"] for i in range(len(low)) if low.startswith(v, i)]
    if not starts:
        return []
    own = save.place_name(here).lower()
    near = save.near(here)
    # 6A live run a (T11 · T13): "เดินทางกลับไปที่ป่าหลังเมือง" / "เดินกลับเข้าเมืองไปที่ตลาด" from the village — one road
    # and two roads away, never next door, so the missing move went unasked and the prose walked off while the machine
    # kept the PC there for the rest of the run. Every place the PC knows of is a candidate — and with that many, a
    # shared piece ("เมือง" in the gatehouse · "โรงเตี๊ยม" in three names) must not count: ONE place wins — the stretch
    # that ends LAST in the line (where the PC ends up: "เข้าเมืองไปที่ตลาด" = the market), then the longest, then the
    # one it covers most, next door first. A stretch that is also in where the PC stands does not count.
    order = list(dict.fromkeys(list(near) + [q for q, _m, _w in ATLAS.exits(save, here, None)]
                               + [q for q in ATLAS.known_places(save) if q != here]))
    best = None
    for rank, p in enumerate(order):
        names = [(save.place_name(p).lower(), False)] + [(str(a).lower(), True) for a in (save.places.get(p) or {}).get("alias") or []]
        for nm, alias in names:
            if alias:                                      # an alias is a word of its own, whatever its length ("โถง")
                for j in [i for i in range(len(low)) if low.startswith(nm, i)]:
                    if any(0 <= j - s0 <= gap for s0 in starts):
                        score = (j + len(nm), len(nm), 1.0, -rank)
                        if best is None or score > best[0]:
                            best = (score, p)
                continue
            if len(nm) < n:
                continue
            for j in range(len(low) - n + 1):
                if low[j:j + n] not in nm or not any(0 <= j - s0 <= gap for s0 in starts):
                    continue
                k = j + n
                while k < len(low) and low[j:k + 1] in nm:
                    k += 1
                piece = low[j:k]
                # a short piece counts only where the name BEGINS with it ("ตลาด…" · "โรงเตี๊ยม…"): from the middle of a
                # name it is an ordinary word ("หลัง" of ป่าหลังเมือง in "หลังคา" · "น้ำพุ" in "ริมน้ำพุ") — measured
                # on 1,164 recorded lines (6A)
                if piece in own or not (nm.startswith(piece) or len(piece) >= int(t.get("mid_piece_min", 6))):
                    continue
                score = (k, len(piece), len(piece) / len(nm), -rank)
                if best is None or score > best[0]:
                    best = (score, p)
    return [best[1]] if best else []


def _asked(tc, a) -> bool:
    """10-20 AWAY · the player's line is said to `a`: named in it, or the only other person here."""
    save, low = tc.save, str(tc.player_input or "")
    card = save.actors.get(a) or {}
    others = [x for x in (tc.present or []) if x != PC]
    return others == [a] or any(n and len(str(n)) >= 2 and str(n) in low for n in {save.name(a), card.get("short"), card.get("alias")})


_NEED_SAY = {}


def need_say() -> dict:
    """NEEDFIX · data/npc/need_say.json — the player's words for a body act (used only to ASK, never to move a meter)."""
    if "t" not in _NEED_SAY:
        fp = Path(__file__).resolve().parent / "data" / "npc" / "need_say.json"
        _NEED_SAY["t"] = json.loads(fp.read_text(encoding="utf-8"))
    return _NEED_SAY["t"]


def _word_in(text: str, low: str, w: str) -> bool:
    thai = any("฀" <= ch <= "๿" for ch in w)
    return w in text if thai else w.lower() in low


DRESS_WORDS = ("ถอด", "ปลด", "เปิด", "รูด", "ดึง", "หลุด", "เปลือย")   # kept for older callers; DRESS2 reads dress.DETECT_*
GARMENT_WORDS = ("เสื้อ", "กางเกง", "กระโปรง", "ชุด", "ชั้นใน", "บรา", "กางเกงใน", "กกน", "ผ้า", "นุ่ง", "ห่ม", "ซิป", "กระดุม")


def dress_direction(text: str, slots=None):
    """DRESS2 · off / open / on from one bit of prose (the state settles "ดึงขึ้น"), or "" — never a guess."""
    from . import dress as DR
    return DR.resolve_direction(DR.directions(text), slots or {}, DR.slots_named(text))


def dress_unlabelled(tc) -> list:
    """DRESS2 (VOICEFIX DRESSFIX2 extended) · the plan's own beats/cast change a garment but no `dress` label is in it
    → [(who, words, direction)]. Direction comes from the words (off · open = pulled aside/up · on = put back); a
    sentence that names two directions is left alone. The words only ASK: the planner sends the label or takes the
    change out of the beats. วัฒน์ 12-14: *"ลืมเรื่องการถอด หรือถกขึ้นเพื่อเปิดทางไปฉากอื่น"*."""
    from . import dress as DR
    ch = getattr(tc, "checked", None) or {}
    labels = [e for p in (ch.get("labels") or {}).values() for e in p or [] if e.get("t") == "dress"]
    plan = getattr(tc, "auditor_raw", None) or {}
    beats = plan.get("beats") or {}
    text = " ".join(str(beats.get(k) or "") for k in ("start", "mid", "end"))
    present = [a for a in (tc.present or []) if a != PC]
    save = tc.save

    def worth_fix(a, do):
        """The label to ask for, by the words + that person's state — "" when two directions are named or none."""
        from . import dress as DR
        dirs = DR.directions(do)
        if not dirs:
            return ""
        try:
            slots = DR.load(save.db, a)["slots"]
        except Exception:
            return ""
        return DR.resolve_direction(dirs, slots, DR.slots_named(do))

    out = []
    for c in (ch.get("plan") or {}).get("cast") or []:
        a, do = c.get("id"), str(c.get("do") or "")
        if not a or a == PC or a not in present or any(e.get("who") == a for e in labels):
            continue
        d = worth_fix(a, do) if any(g in do for g in GARMENT_WORDS) else ""
        if d:
            out.append((a, do[:60], d))
    pi = str(getattr(tc, "player_input", "") or "")          # DRESS2 · the player's own line undresses/dresses the PC
    if pi and not any(e.get("who") in (PC, None) for e in labels) and any(g in pi for g in GARMENT_WORDS):
        d = worth_fix(PC, pi)
        if d:                                            # a repeated "ถอด" on an already-off PC changes nothing — no repair
            names = DR.slots_named(pi)
            try:
                slots = DR.load(save.db, PC)["slots"]
                if names and ((d in ("off", "open") and all(slots.get(s) in ("off", "none") for s in names))
                              or (d == "on" and all(slots.get(s) == "worn" for s in names))):
                    d = ""
            except Exception:
                pass
        if d:
            out.append((PC, pi[:60], d))
    if not out and len(present) == 1 and not any(e.get("who") == present[0] for e in labels):
        d = worth_fix(present[0], text) if any(g in text for g in GARMENT_WORDS) else ""
        if d:
            out.append((present[0], text[:60], d))
    return out


# CLARITY5 C3 · a held thing the plan's own words put down or put away. "คืน" is left out on purpose ("คืนนี้" is a
# night, not a return) and every hit must also name the thing — so a false word alone never moves a row.
PUT_DOWN_WORDS = ("วาง", "ปล่อย", "ทิ้ง", "พาด", "แขวน", "ตั้ง", "โยน")
PUT_STOW_WORDS = ("เก็บ", "เหน็บ", "ซุก", "ยัด", "ใส่กระเป๋า")


def _name_hit(name: str, src: str) -> bool:
    """The prose names the thing — the full name, or its own opening ("ปืนพกมาตรฐาน" written as "ปืน")."""
    name = str(name or "").strip()
    if not name:
        return False
    if name in src:
        return True
    return any(name[:k] in src for k in range(min(len(name) - 1, 6), 2, -1))


def putdown_unlabelled(tc, led=None, skip_labelled=True) -> list:
    """CLARITY5 C3 · an NPC the ledger has holding something (`hand:`) whose own cast `do` / the beats put it down
    ("วางปืนบนโต๊ะ") while the plan carries no `item` label for them → [(who, what, mode, name)].

    วัฒน์: *"เทิร์นหนึ่งวางปืนไว้บนโต๊ะ ผ่านไป 1-3 ปืนดันกลับมาอยู่ที่เอวเหมือนเดิม"* — `holding_narr` kept telling the page
    "มือขวา: ปืนพก" every turn and [FIXED] forbade the page to invent a held thing, so the page wrote what the state
    said. The state only moves through the label; the words ASK first (repair), the machine moves it if still unlabelled."""
    ch = getattr(tc, "checked", None) or {}
    labels = [e for p in (ch.get("labels") or {}).values() for e in p or [] if e.get("t") == "item"]
    plan = getattr(tc, "auditor_raw", None) or {}
    beats = plan.get("beats") or {}
    btext = " ".join(str(beats.get(k) or "") for k in ("start", "mid", "end"))
    present = [a for a in (tc.present or []) if a != PC]
    if not present:
        return []
    save = tc.save
    led = led if led is not None else ITEMS.ledger_for(save, getattr(tc, "now_min", 0), getattr(tc, "turn", 0))
    cast = {c.get("id"): str(c.get("do") or "") for c in (ch.get("plan") or {}).get("cast") or [] if c.get("id")}
    out = []
    for a in present:
        if skip_labelled and any(e.get("who") == a for e in labels):
            continue
        rows = [r for r in led.box(a)["rows"] if str(r.get("at") or "").startswith("hand:")]
        if not rows:
            continue
        src = cast.get(a) or (btext if len(present) == 1 else "")
        if not src or not any(w in src for w in PUT_DOWN_WORDS + PUT_STOW_WORDS):
            continue
        hits = [(r, led.name(r.get("i") or r["k"], a)) for r in rows if _name_hit(led.name(r.get("i") or r["k"], a), src)]
        if len(hits) != 1:                                # none named, or two things named at once: not our call
            continue
        r, nm = hits[0]
        mode = "drop" if any(w in src for w in PUT_DOWN_WORDS) else "stow"
        out.append((a, r.get("i") or r["k"], mode, nm))
    return out


def putdown_auto(host, tc, bc, led):
    """CLARITY5 C3 · the repair asked and the thing is still in the hand → the machine moves it, because the page
    already wrote it down (drop → place:here · stow → bag). Recorded so the ruler can count how often this fires."""
    for a, what, mode, nm in putdown_unlabelled(tc, led=led, skip_labelled=False):
        if not led.rows(a, what, at=("hand:L", "hand:R", "hand:LR")):
            continue
        ev = {"op": "drop" if mode == "drop" else "unequip", "who": a, "what": what}
        try:
            out = GOODS.run_item(ev, led, bc)
        except ITEMS.Refuse as r:
            host.record({"tag": "v2_item_auto", "turn": tc.turn, "who": a, "what": what, "op": ev["op"],
                         "refused": r.code})
            continue
        tc.change_lines.append(out["line"])
        tc.shown += out.get("shown") or []
        host.record({"tag": "v2_item_auto", "turn": tc.turn, "who": a, "what": what, "op": ev["op"], "name": nm})


def dress_for_act(tc) -> list:
    """CLARITY5 C4 · a sex label whose act needs skin while that body still WEARS the part in the way, and the plan
    carries no dress label for them this turn → [(who, act, slots)]. วัฒน์: *"ตัวละครมักเริ่มทำโดยที่ยังไม่ถอนเสื้อผ้า"*.
    Checked before the labels run, so the repair can still be sent."""
    from . import dress as DR
    from . import intim as INTIM
    ch = getattr(tc, "checked", None) or {}
    dress_labels = [e for p in (ch.get("labels") or {}).values() for e in p or [] if e.get("t") == "dress"]
    evs = [e for p in (ch.get("labels") or {}).values() for e in p or []
           if e.get("t") == "sex" and str(e.get("consent") or "willing") != "resisted"]
    save = tc.save
    out = []
    for ev in evs:
        act = str(ev.get("act") or "")
        need = DR.need_for(act)
        if not need:
            continue
        who, with_ = ev.get("who"), ev.get("with")
        if "all" in (DR.acts_table().get(act) or []):
            targets = [a for a in (who, with_) if a]
        else:
            into = INTIM.penetrated(save, ev) or with_
            targets = [into] if into else []
        for a in targets:
            if any(e.get("who") in (a, None) for e in dress_labels):
                continue
            miss = DR.missing_for(save.db, a, act)
            if miss:
                out.append((a, act, miss))
    return out


def need_unlabelled(tc) -> list:
    """NEEDFIX (2026-11-07) · the player's line says the PC does a body act (need_say.json) and the plan carries no
    `need` label for it → [(act, word)]. The words only ASK: the planner answers whether it really happened this turn.
    This is the reported bug: in 176 real turns the toilet, the bath and the food never moved a meter — the Auditor
    simply never sent the label, and prose that shows a change with no label means the world did not change."""
    rows = (need_say().get("acts") or {})
    text = tc.player_input or ""
    low = text.lower()
    have = {ev.get("act") for p in tc.checked["labels"].values() for ev in p
            if ev.get("t") == "need" and ev.get("who") in (PC, None)}
    out = []
    for act, row in rows.items():
        if act in have:
            continue
        if any(n and n in text for n in row.get("not_words") or []):
            continue
        w = next((x for x in row.get("words") or [] if _word_in(text, low, x)), None)
        if w:
            out.append((act, w))
    return out


def errand_unlabelled(tc) -> list:
    """10-20 AWAY · someone here whose cast line goes on an errand (an away.json word, and a leave word or a room next door
    named) with no exit/move label for them → [(id, what, minutes, room|None)]. Fetching within this room names no room."""
    from . import leave as LV
    ch = tc.checked
    labs = [e for p in ch["labels"].values() for e in p]
    out = []
    for c in (ch.get("plan") or {}).get("cast") or []:
        a, do = c.get("id"), c.get("do")
        if not a or a == PC or a not in (tc.present or []) or any(e.get("who") == a and e.get("t") in ("exit", "move") for e in labs):
            continue
        mins, what = AWAY.minutes(None, None, do)
        if not mins and _asked(tc, a):
            mins, what = AWAY.minutes(None, None, tc.player_input)
        room = LV.named(tc.save, tc.here, do) or (LV.named(tc.save, tc.here, tc.player_input) if mins else None)
        if mins and (room or LV.read(do) == "leave"):
            out.append((a, what, mins, room))
    return out


def place_unlabelled(tc) -> list:
    """5.10 live run (2026-10-02): "ขึ้นไปที่ห้องพัก" / "ไปที่ตลาด" — the beats walked the PC there with no move label,
    on both towns, and in the 5D/5E runs before (5 of 11 going lines). The machine kept the PC in the hall; the prose
    had left it. The player's line names a place next door and the plan moves nobody there → the places (the reason
    the repair names). [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") == "move" and ev.get("who") == PC for p in ch["labels"].values() for ev in p):
        return []
    if any(r.get("t") == "move" for r in ch["rejected"]):
        return []
    # desync fix (10-12 long run): "เดินลึกเข้าไปในป่า" names no place the machine can read, but the BEATS wrote "มุ่งหน้าไปทาง
    # ป่าหลังเมือง…จนถึงชายป่า" with no move label — six turns of prose in the forest while the game kept the PC at the inn
    b = (getattr(tc, "auditor_raw", None) or {}).get("beats") or {}
    beats = " ".join(str(x) for x in (b.get("start"), b.get("mid"), b.get("end")) if isinstance(x, str))
    return go_targets(tc.save, tc.here, tc.player_input) or (beats_go(tc.save, tc.here, beats) if beats else [])


def beats_go(save, here: str, beats: str) -> list:
    """desync fix (10-12) · the plan's own beats take the PC to another place: a going verb, then within `gap` characters a
    known place's WHOLE name (pieces and short aliases are ordinary words in prose) — not after a word in moves.json
    beats_not_go (leaving a place · looking or a road running toward it · waking up to its sound), not where another person
    is the one going ("แล้วแกร์ดออกไปที่…"), not inside what someone says or asks (beats_speech). Only one place, or none.
    Measured on 1,161 logged plans with no move (10-12): 57 asks with the whole name alone → 34 → see STATUS v1indesync."""
    t = moves_table()
    low = beats.lower()
    for w in sorted(list(t.get("not_go") or []) + list(t.get("beats_not_go") or []), key=len, reverse=True):
        low = low.replace(w, " " * len(w))
    for w in list(t.get("speech_words") or []) + list(t.get("beats_speech") or []):
        i = low.find(w)
        while i >= 0:
            j = low.find(" ", i + len(w))
            j = len(low) if j < 0 else j
            low = low[:i] + " " * (j - i) + low[j:]
            i = low.find(w, j)
    others = sorted({str(save.name(a)).lower() for a in save.npcs() if save.name(a)}, key=len, reverse=True)
    starts = []
    for v in t["go_verbs"]:
        for i in range(len(low)):
            if low.startswith(v, i) and not any(n and low.rfind(n, max(0, i - len(n) - 12), i) >= 0 for n in others):
                starts.append(i + len(v))
    own = save.place_name(here).lower()
    hits = []
    for p, d in save.places.items():
        nm = str(d.get("name") or "").lower()
        if p == here or len(nm) < int(t["gram"]) or nm in own:
            continue
        if any(any(0 <= j - s0 <= int(t["gap"]) for s0 in starts) for j in range(len(low)) if low.startswith(nm, j)):
            hits.append(p)
    return hits[:1] if len(hits) == 1 else []


def appt_unlabelled(tc):
    """6B live run a (10-02): the beats had pip agree to "3 pm today", marta take the new day and the cancellation, the
    parcel handed over — and not one appt label (6/12). The shape of things/names/moves: a contradiction the machine can
    see in the player's own line, asked once. → (kind, [card ids]) — new · change · done — or None."""
    ch = tc.checked
    if any(ev.get("t") == "appt" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "appt" for r in ch["rejected"]):
        return None
    rule = SCH.table(tc.save.db).get("ask_again") or {}
    low = tc.player_input.lower()
    has = lambda key: any(w in low for w in rule.get(key) or [])
    known = [r for r in SCH.upcoming(tc.save, tc.now_min, "player") if not r.get("virtual")]
    if has("change") and known:
        return ("change", [r["id"] for r in known])
    if has("later") and has("promise"):                  # a new time with someone outranks "done" ("…เพราะต้องไปส่งของ")
        return ("new", [])
    if has("done") and known:
        n = 4
        hit = [r["id"] for r in known if sum(1 for i in range(0, max(1, len(r["what"]) - n + 1)) if r["what"][i:i + n] in low)
               >= int(rule.get("done_grams", 2))]
        if hit:
            return ("done", hit)
    return None


def power_unlabelled(tc) -> list:
    """6E · the PC holds powers, the player's line speaks of using one (a power word, or a held power's name) and the plan
    has no power label (kept or refused) → [the PC's ready powers] to ask about, else []."""
    save = tc.save
    held = (save.actors.get(PC) or {}).get("powers") or []
    if not held:
        return []
    ch = tc.checked
    if any(ev.get("t") == "power" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "power" for r in ch["rejected"]):
        return []
    words = (POWERS.table(save.db).get("ask_again") or {}).get("words") or []
    names = [(POWERS.get(save.db, p) or {}).get("name", "") for p in held]
    if not any(w and w in tc.player_input for w in list(words) + names):
        return []
    return [p for p in held if POWERS.get(save.db, p)]


def realm_unlabelled(tc) -> list:
    """6D · what the player's own line does to the law or a faction, when the plan carries no law/faction label (nor an
    item steal/loot or a wound with `by` — the machine catches those): [kind] of crime · pay · favor · offend · event.
    Only in a world with factions."""
    save = tc.save
    if not FACT.all_(save.db):
        return []
    ch = tc.checked
    labs = [ev for p in ch["labels"].values() for ev in p]
    if any(ev.get("t") in ("law", "faction") for ev in labs) or any(r.get("t") in ("law", "faction") for r in ch["rejected"]):
        return []
    caught = any((ev.get("t") == "item" and ev.get("op") in ("steal", "loot")) or (ev.get("t") == "wound" and ev.get("by"))
                 or (ev.get("t") == "die" and ev.get("by")) for ev in labs)
    low = tc.player_input.lower()
    la, fa = LAW.table(save.db).get("ask_again") or {}, FACT.table(save.db).get("ask_again") or {}
    has = lambda words: any(w in low for w in words or [])
    names = [save.name(a) for f in FACT.all_(save.db) for a in FACT.members(save, f)] \
        + [c.get("name", "") for c in FACT.all_(save.db).values()] + ["ยาม", "สภา", "สมาคม"]
    member_named = any(n and n in tc.player_input for n in names)
    out = []
    if has(la.get("crime")) and not caught and LAW.ruler_of(save, tc.here):
        out.append("crime")
    if has(la.get("pay")) and FACT.wanted(save.db):
        out.append("pay")
    if member_named and has(fa.get("favor")):
        out.append("favor")
    if member_named and has(fa.get("offend")):
        out.append("offend")
    if has(fa.get("event")) and REALM.events(save.db):
        out.append("event")
    if "favor" in out and "crime" in out:         # 6D live d T7: "help the guard catch the THIEF" — the crime word is the
        out.remove("crime")                       # thief's, not the PC's; asked both, the Auditor booked the thief and no favor
    return out


CALL_ASK = re.compile(r"เรียก(?:ผม|ฉัน|ข้า|เรา|หนู|กู|ตัวเอง|พี่|น้อง)?\s*ว่า|call me\b", re.I)
CALL_WORD = re.compile(r"(?:ว่า|call me)\s*[\"“'‘]?([^\s\"”'’.,!?ๆ]{1,20})", re.I)


def call_unlabelled(tc) -> dict:
    """UNLK 9 · the player's line asks someone here to call them by a word, and no `call` label came (nor was one
    refused) → {"word", "who": [ids]} to ask once ({} = nothing to ask)."""
    ch = tc.checked
    if not CALL_ASK.search(tc.player_input or ""):
        return {}
    if any(ev.get("t") == "call" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "call" for r in ch["rejected"]):
        return {}
    here = [a for a in tc.present if a in tc.save.actors]
    named = [a for a in here if tc.save.name(a) and tc.save.name(a).split(" ")[0] in tc.player_input]
    who = named or here
    if not who:
        return {}
    ws = CALL_WORD.findall(tc.player_input)             # the last one is the ask ("stop calling me X, call me Y")
    return {"word": ws[-1] if ws else "", "who": who}


def intimacy_unlabelled(tc) -> list:
    """5F live run a (2026-10-02): with [INTIMACY] in view the Auditor sent no sex label on any of 5 turns that called
    for one — the flirting, and the kiss itself (tone romantic). The same shape as things/names/moves: a contradiction
    the machine can see, asked once. → the adults here it could be with ([] = nothing to ask)."""
    save, ch = tc.save, tc.checked
    if not INTIM.mature(save) or not INTIM.adult(save, PC, tc.now_min):
        return []
    if any(ev.get("t") == "sex" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "sex" for r in ch["rejected"]):
        return []
    rule = INTIM.table().get("ask_again") or {}
    low = tc.player_input.lower()
    if not (any(w in low for w in rule.get("words") or []) or (ch.get("plan") or {}).get("tone", {}).get("mode") in (rule.get("tones") or [])):
        return []
    return [a for a in tc.present if a in save.actors and INTIM.adult(save, a, tc.now_min)]


def solo_unlabelled(tc) -> list:
    """CLIMAX C5 · someone gives in a sex label (her hand/mouth on him) and the player's line or her own cast line says she
    touches herself too (climax.solo_words) — but no solo label for her → [ids] to ask once (her near-finish climbs from
    her own hand only through that label)."""
    save, ch = tc.save, tc.checked
    if not INTIM.mature(save) or not INTIM.adult(save, PC, tc.now_min):
        return []
    labs = [ev for p in ch["labels"].values() for ev in p if ev.get("t") == "sex"]
    if not labs:
        return []
    words = INTIM.ctable().get("solo_words") or []
    cast = {c.get("id"): c for c in ch["plan"].get("cast") or [] if isinstance(c, dict)}
    solo = {ev.get("who") for ev in labs if ev.get("who") == ev.get("with")}
    out = []
    for a in sorted(INTIM.givers_of([("sex", ev) for ev in labs], save)):
        if a in solo or not INTIM.adult(save, a, tc.now_min):
            continue
        text = " ".join([tc.player_input or "", str((cast.get(a) or {}).get("do") or "")]).lower()
        if any(w in text for w in words):
            out.append(a)
    return out


def trigger_unlabelled(tc) -> list:
    """PACE (pacerate 10-12): the player's line has a trigger's words (triggers.list.*.words) and an adult here has that
    trigger on their card (a like or an off), but no arouse/sex label for them carries it (or its mirror) → [(who, id)]
    to ask once. Live (DeepSeek, synthetic save): with the card and [TRIGGERS] in view the Auditor labelled 1 of 5 such
    turns — the first stare, then never the closeness, the scent, the second stare. [] = nothing to ask; a refused
    arouse/sex label this turn = nothing to ask (the machine already said no)."""
    save, ch = tc.save, tc.checked
    if not INTIM.mature(save) or not INTIM.adult(save, PC, tc.now_min):
        return []
    if any(r.get("t") in ("arouse", "sex") for r in ch["rejected"]):
        return []
    L = INTIM.table()["triggers"]["list"]
    low = (tc.player_input or "").lower()
    hit = [i for i, sp in L.items() if any(w in low for w in sp.get("words") or [])]
    if not hit:
        return []
    labs = [ev for p in ch["labels"].values() for ev in p if ev.get("t") in ("arouse", "sex")]
    dest = next((ev.get("to") for p in ch["labels"].values() for ev in p if ev.get("t") == "move" and ev.get("who") == PC), None)
    out = []
    for a in list(dict.fromkeys(list(tc.present) + (save.present(dest) if dest else []))):   # + whoever the PC walks to
        if a == PC or a not in save.actors or not INTIM.adult(save, a, tc.now_min):
            continue
        b = INTIM.body(save.db, a)
        for i in hit:
            if i not in (b.get("likes") or {}) and i not in (b.get("offs") or {}) \
                    and not (i == "seduced" and RESTRAIN.applies(save, a, tc.now_min)):   # RESTRAIN · every adult has a restraint
                continue
            ids = {i, L[i].get("mirror")}
            if any(ev.get("cause") in ids and a in (ev.get("who"), ev.get("with")) for ev in labs):
                continue
            out.append((a, i))
    return out


def names_unlabelled(tc) -> list:
    """The player asks a name, the plan reveals nobody, and someone here is still nameless to the PC (a card the PC
    has no name for, or an unnamed extra in the cast) → who could be meant. [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") in ("reveal", "promote") for p in ch["labels"].values() for ev in p):
        return []
    low = tc.player_input.lower()
    if not any(w in low for w in RV.table().get("name_ask_words") or []):
        return []
    who = [a for a in tc.present if RV.pc_name(tc.save, a) is None]
    who += [c["role"] for c in (ch.get("plan") or {}).get("cast") or [] if not c.get("id") and c.get("role")]
    return list(dict.fromkeys(who))


def _put_value(save, who, vid, new_fn):
    """STATFREEZE 12-21 · write one actor value through the state store → (before, after) | None when no state / no such value."""
    from . import store
    from .values import num
    st = store.load(save.db, "actor", who)
    if not st or vid is None or st["values"].get(vid) is None:
        return None
    old = num(st["values"][vid])
    new = max(Fraction(0), new_fn(old))
    st["values"][vid] = new
    store.save(save.db, st)
    return old, new


def wound_hit(host, tc, who, sev):
    """S1 · severity.hp_hit / mind_hit (data/body/wounds.json) taken off vital.hp / mind.state the moment a wound is placed (floor 0).
    The value ids are the race's own (death.vitals) / the intimacy table's mind value; a reason line is booked on the collector."""
    from . import death as DEATH
    sv = BODY.wound_table()["severity"].get(sev) or {}
    race = (tc.save.actors.get(who) or {}).get("race") or "human"
    for key, vid, lid in (("hp_hit", DEATH.vitals(race).get("hp"), "wound.hp_hit"),
                          ("mind_hit", INTIM.table().get("mind_value"), "wound.mind_hit")):
        hit = int(sv.get(key) or 0)
        if hit <= 0:
            continue
        got = _put_value(tc.save, who, vid, lambda v: v - hit)
        if got and got[0] != got[1] and getattr(tc, "collector", None) is not None:
            tc.collector.add(who, vid, lid, got[1] - got[0])
        if got:
            host.record({"tag": "v2_wound_hit", "turn": tc.turn, "who": who, "value": vid, "from": str(got[0]), "to": str(got[1])})


def skill_effort(save, tc, collector) -> bool:
    """S2 · plan.act.skill set + diff in skills.json stamina_cost → the PC's vital.stamina drops once (floor 0). A skill-less
    (talk) turn pays nothing · a turn that carries an intimate (sex) label is the intimate stamina code's — no second charge."""
    act = (tc.plan or {}).get("act") or {}
    cost = int((SK.table().get("stamina_cost") or {}).get(act.get("diff")) or 0)
    if not act.get("skill") or cost <= 0 or any(op[0] == "sex" for op in tc.ops):
        return False
    from . import stamina as STAMINA
    got = _put_value(save, PC, STAMINA._vid(), lambda v: v - cost)
    if not got or got[0] == got[1]:
        return False
    collector.add(PC, STAMINA._vid(), "skill.effort", got[1] - got[0])
    tc.effort_cost = int(got[0] - got[1])
    return True


def extra_op(host, tc, ev):
    """S4 · Turn/extras.json = [{name, what: wound|die, sev?, turn}] — an extra with no card (cap 200 rows, newest kept)."""
    from web.engine.storage import _atomic_write_path
    fp = Path(tc.save.db) / "Turn" / "extras.json"
    try:
        rows = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else []
    except ValueError:
        rows = []
    rows = (rows if isinstance(rows, list) else []) + [
        {k: v for k, v in (("name", ev["who"]), ("what", ev["t"]), ("sev", ev.get("sev")), ("turn", tc.turn)) if v is not None}]
    fp.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(rows[-200:], ensure_ascii=False, indent=1).encode("utf-8")
    _atomic_write_path(fp, lambda f: f.write(data))
    host.record({"tag": "v2_extra", "turn": tc.turn, "name": ev["who"], "what": ev["t"]})


def body_op(host, tc, op, n, bc=None, led=None):
    """wound · treat · diagnose — placed on the body AFTER the clock moved, at now_after (phase 3 3.4 · 3.6)."""
    save, now = tc.save, tc.now_after
    who = op[1]
    bd = BODY.load(save.db, who)
    name = save.name(who)
    if op[0] == "wound":
        sex = {"male": "m", "female": "f"}.get((save.actors.get(who) or {}).get("sex"))
        w, why = BODY.add_wound(bd, where=op[2], tid=op[3], sev=op[4], back=op[5], seed=tc.seed, turn=tc.turn, n=n,
                                now_min=now, sex=sex)
        if w is None:
            host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "wound", "why": why, "path": "apply"})
            return
        tc.change_lines.append(f"{name} บาดเจ็บ: {BODY.words(w, now, truth=False)}")
        wound_hit(host, tc, who, op[4])                  # STATFREEZE 12-21 · S1 · the blow itself takes hp / mind now (bleeding stays as it was)
    elif op[0] == "treat":
        used = []
        if bc is not None and led is not None:           # 4-f · the supplies the check found are used up now
            try:
                used = GOODS.run_supplies(op[3], who, op[4], led, bc)
            except ITEMS.Refuse as r:
                host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "treat", "why": f"apply:{r.code}", "path": "apply"})
                return
        BODY.treat(bd, op[2], op[3], now, op[4])
        host.record({"tag": "treat_checked", "turn": tc.turn, "who": who, "wound": op[2], "method": op[3], "by": op[4],
                     "used": [list(u) for u in used]})
    elif op[0] == "diagnose":
        found = BODY.diagnose(bd, op[2])
        for wid in found:
            w = next(x for x in bd["wounds"] if x["id"] == wid)
            tc.change_lines.append(f"{save.name(op[3])} พบว่า{name}: {BODY.words(w, now)}")
        if not found:
            tc.change_lines.append(f"{save.name(op[3])} ตรวจ{name}แล้วไม่พบอะไรเพิ่ม")
    BODY.save(save.db, who, bd)


def forced_into_plan(host, tc):
    """3.5.1 · a forced beat the planner left out is appended to `end` by the machine, and logged."""
    text = " ".join(str(x) for x in (tc.plan["beats"].get("start"), tc.mid_text, tc.plan["beats"].get("end")))
    for key, line, kws in tc.forced:
        if not any(k in text for k in kws):
            tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} — แล้ว{line}"
            host.record({"tag": "beat_forced_appended", "turn": tc.turn, "forced": key})


def auditor_ok_event(tc) -> dict:
    ch = {}
    if tc.here_after != tc.here and not CUT.away(getattr(tc, "cut", None)):   # CUTAWAY · the PC did not move
        ch["loc"] = tc.save.place_name(tc.here_after)
    return {"type": "auditor_ok", "new_law": None, "changes": ch,
            "summary": {"action": tc.plan["act"]["intent"], "learned": [], "world": list(tc.change_lines), "notes": []}}


# ── ⑤ ─────────────────────────────────────────────────────────────────────────────────────────
def _failed(text: str) -> bool:
    """The transport reports a failure as a trailing "[Error: …]" chunk (engine/llm.py)."""
    return not text.strip() or "[Error:" in text[-300:]


REPLAY_SECS = 1.0


def let_out(tc, chunks: list):
    """10-16 B · a held draft goes to the screen as it would have streamed — the model's own pieces, one frame each,
    spread over ≈ REPLAY_SECS (the 08-28 lesson: one block of prose reads as a frozen app; the frame count is the
    ruler). tc.partial grows with what was SHOWN, so Stop keeps exactly that."""
    gap = REPLAY_SECS / max(1, len(chunks))
    for i, d in enumerate(chunks):
        if i:
            time.sleep(gap)
        tc.partial += d
        yield {"type": "narrator_chunk", "text": d}


def _rechunk(text: str, n: int) -> list:
    """NARRDETAIL · the cut prose, back into the model's own frame count, so a held draft still streams frame by frame."""
    if not text:
        return []
    n = min(max(1, n), len(text))
    if n == 1:
        return [text]
    step = len(text) / n
    out, last = [], 0
    for i in range(1, n):
        p = int(round(i * step))
        out.append(text[last:p])
        last = p
    out.append(text[last:])
    return [x for x in out if x]


def wak_guard(host, tc):
    """วรรค guard (10-12): the วรรค this narrator keeps rewriting (postcheck.worn_waks) and last turn's postures — an
    unchanged posture is told as already known, so the prose stops re-describing a kneel every turn."""
    rec = host.recent_turns(postcheck.WAK_BACK) if hasattr(host, "recent_turns") else []
    names = [tc.save.name(a) for a in tc.save.actors] + [tc.save.name("pc")] + [d.get("name") for d in tc.save.places.values()]
    tc.worn_waks = postcheck.worn_waks([t.get("narrator") or "" for t in rec], names)
    tc.prev_pos = (rec[-1].get("pos") or {}) if rec else {}
    # 10-13 SAID · ก: a line the plan gives someone that they (or anyone) already said in the last turns is not said
    # again — its words go to `was` (the log keeps them), the Narrator gets the intent and "new words or silence"
    back = rec[-postcheck.SAID_BACK:]
    spoken = [q for t in back for q in postcheck.quotes(t.get("narrator") or "")]
    dropped = []
    for c in tc.plan.get("cast") or []:
        says = c.get("say") if isinstance(c.get("say"), list) else [c.get("say")] if isinstance(c.get("say"), dict) else []
        mine = [x for t in back for x in ((t.get("said") or {}).get(c.get("id")) or [])]
        for x in says:
            if isinstance(x, dict) and x.get("gist") and postcheck.said_again(x["gist"], mine + spoken):
                x["was"], x["gist"], x["fresh"] = x["gist"], "", True
                dropped.append([c.get("id"), x["was"]])
    if dropped:
        host.record({"tag": "v2_said_drop", "turn": tc.turn, "dropped": dropped})


def dd_protect(tc) -> tuple:
    """The วรรค NARRDETAIL's cutter must never cut: BODYSIGN's forced body lines (sign_waks), CLIMAXDETAIL2's
    engine-given moans / climax sound (climax_protect), and SIZEFRAME's size lines (scale_waks) — the turn was TOLD to
    show them."""
    return (tuple(getattr(tc, "sign_waks", ()) or () )
            + tuple(getattr(tc, "climax_protect", ()) or ())
            + tuple(getattr(tc, "scale_waks", ()) or ()))


def rewrite_hits(host, tc, text: str) -> dict:
    """10-13 SAID · ค: the draft copied ≥ REWRITE_WAKS วรรค from the last turn, or spoke a line already spoken → what it
    copied ({} = it stands). The player's own quoted words are the player's, re-rendered — never counted."""
    rec = host.recent_turns(postcheck.SAID_BACK) if hasattr(host, "recent_turns") else []
    names = [tc.save.name(a) for a in tc.save.actors] + [tc.save.name("pc")]
    names += [w for n in names for w in str(n).split()]
    h = postcheck.repeat_hits(text, [t.get("narrator") or "" for t in rec], postcheck.quotes(tc.player_input), names)
    if len(h["waks"]) >= postcheck.REWRITE_WAKS or h["quotes"]:
        return h
    if getattr(tc, "pose_out", None) or getattr(tc, "intim_out", None):   # POSES 10-19 · a position named in the prose
        nm = POSES.name_leaks(text, tc.save.db, tc.player_input)
        if nm:
            return {"waks": [], "quotes": [], "names": nm}
    return {}


# ── STATFREEZE 12-21 · S5/S6/S7 · sound density gate · loop guard · foreign-word log ──────────────────
from .soundgate import _SND_STAR, _SND_DASH, _SND_RE, _QUOTE_RE, sound_gate   # HISTSOUND 12-21 · moved to soundgate.py, re-exported here


def sound_cap(tc) -> int:
    """S5 · 1 transcribed sound for a non-body turn; 2 + the climax sounds (≤ 2) for a body turn."""
    try:
        if not PB.sound_plan(tc).get("body"):
            return 1
    except Exception:
        return 1
    ne = getattr(tc, "now_ev", None) or {}
    return 2 + min(2, sum(1 for s_ in ne.values() if (s_ or {}).get("peak")))


LOOP_MIN = 12          # S6 · a short token sequence repeated back-to-back more than this many times = a degenerate loop
LOOP_EVERY = 200       # S6 · chars of new prose between two looks


def loop_start(text: str):
    """S6 · index where a back-to-back repeat of a 1-6 token sequence (tokens ≤ 14 chars) began, or None. Cheap: only the
    last ~1500 chars are looked at."""
    base = max(0, len(text) - 1500)
    toks = [(m.start() + base, m.group()) for m in re.finditer(r"\S+", text[base:])]
    n = len(toks)
    if n < LOOP_MIN * 2:
        return None
    for L in range(1, 7):
        if n < L * (LOOP_MIN + 1):
            continue
        blk = [t for _, t in toks[n - L:]]
        if any(len(t) > 14 for t in blk):
            continue
        i, k = n - L, 1
        while i - L >= 0 and [t for _, t in toks[i - L:i]] == blk:
            i -= L
            k += 1
        if k > LOOP_MIN:
            return toks[i][0]
    return None


def loop_cut(text: str, start: int) -> str:
    """S6 · the prose back to the end of the last sentence/paragraph before the repetition began."""
    head = text[:start]
    m = None
    for m in re.finditer(r"[\n.!?\u2026\"\u201d]", head):
        pass
    return (head[:m.end()] if m else head).rstrip()


def foreign_words(tc, text: str) -> list:
    """S7 · Latin words ≥3 letters in a Thai campaign's prose that no actor / place / item / world name accounts for."""
    from . import vox as _VX
    save = tc.save
    if not _VX.thai(save):
        return []
    words = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", text)}
    if not words:
        return []
    known = set()
    blob = [tc.player_input or ""]
    for obj in (save.actors, save.places, save.meta):
        try:
            blob.append(json.dumps(obj, ensure_ascii=False))
        except Exception:
            pass
    try:
        blob.append(json.dumps(ITEMS.catalog(save.db), ensure_ascii=False))
    except Exception:
        pass
    for b in blob:
        known.update(w.lower() for w in re.findall(r"[A-Za-z]{3,}", b))
    return sorted(words - known)


def _sound_trim(host, tc, text: str) -> str:
    """S5 · the sound gate on finalized prose (see sound_gate); logs a row only when something was found."""
    try:
        new, found, kept, conv = sound_gate(text, sound_cap(tc))
    except Exception:
        return text
    if found and (new != text):
        host.record({"tag": "sound_trim", "turn": tc.turn, "found": found, "kept": kept, "converted": conv})
        return new
    return text


def s5_narrate(host, tc):
    """Generator of SSE dicts. Two attempts; a transport failure is never shown as prose. Returns
    through tc.narration / tc.rolled_back."""
    tc.worn_text = host.worn_block() if hasattr(host, "worn_block") else ""     # W15 · v1's echo guard
    wak_guard(host, tc)
    # NARRDETAIL · the cutter's two inputs: the names it must never touch, and the prose it compares against
    dd_names = [tc.save.name(a) for a in tc.save.actors] + [tc.save.name("pc")] + \
               [d.get("name") for d in tc.save.places.values()]
    dd_before = [t.get("narrator") or "" for t in (host.recent_turns(DD.CUT_BACK) if hasattr(host, "recent_turns") else [])]
    msgs, blocks = PB.narrator_messages(tc, host.history_messages())
    host.record_blocks("narrator", tc.turn, msgs, blocks)
    prev = host.prev_scene() if host.cfg.get("anti_repeat") else ""
    shown = False
    for attempt in (1, 2):
        tc.narr_tries = attempt
        # 10-16 B (เจ้านาย: เขียนใหม่แบบเงียบ) · the first draft is HELD until its checks pass, then let out word by word —
        # a rewrite no longer wipes prose the player was reading. The last draft (no check after it) streams live.
        hold = attempt == 1
        text, held, kept = "", [], []
        gen, chk, looped = host.narrate_stream(msgs, tc.turn), 0, None
        for d in gen:
            text += d
            if len(text) - chk >= LOOP_EVERY:          # STATFREEZE 12-21 · S6 · loop guard: the same short sequence over and over
                chk = len(text)
                ls = loop_start(text)
                if ls is not None:
                    looped = (len(text), ls)
                    try:
                        gen.close()                    # closes the HTTP response; the cut prose finishes the turn (no retry, no rollback)
                    except Exception:
                        pass
                    break
            if d.lstrip().startswith("[Error:"):  # the transport's failure chunk is never prose on screen
                continue
            if hold:
                kept.append(d)                     # nothing shown yet: Stop here rolls the turn back (tc.partial "")
                continue
            if not shown and _failed(text):
                held.append(d)                     # hold back until we know it is prose, not "[Error…"
                continue
            if held:
                d, held = "".join(held) + d, []
            shown = True
            tc.partial = text
            yield {"type": "narrator_chunk", "text": d}
        if looped:
            cut = loop_cut(text, looped[1])
            host.record({"tag": "narr_loop_cut", "turn": tc.turn, "chars_before": looped[0], "chars_after": len(cut)})
            text = cut or text[:looped[1]]
        if _failed(text):
            host.record({"tag": "v2_narrator_fail", "turn": tc.turn, "attempt": attempt, "got": text[-160:]})
            if shown:
                yield {"type": "narrator_restart"}
                shown, tc.partial = False, ""
            continue
        if prev and attempt == 1 and difflib.SequenceMatcher(None, prev, text).ratio() >= 0.95:
            host.record({"tag": "v2_narrator_repeat", "turn": tc.turn})
            continue
        if attempt == 1:                             # 10-13 SAID · ค: the guard enforced — one rewrite, then it stands
            hits = rewrite_hits(host, tc, text)
            if hits:
                host.record({"tag": "v2_narrator_rewrite", "turn": tc.turn, "waks": len(hits["waks"]),
                             "quotes": hits["quotes"][:4], "pose_names": hits.get("names") or []})
                msgs = PB.rewrite_messages(msgs, hits)
                continue
        if hold:
            raw = text
            text, dinfo = DD.apply(text, dd_before, dd_names, protect=dd_protect(tc))      # NARRDETAIL · cut before it is shown OR saved
            if dinfo:
                host.record({"tag": "v2_dedupe", "turn": tc.turn, "screen": "held", **dinfo})
            text = _sound_trim(host, tc, text)                                              # STATFREEZE 12-21 · S5
            tc.partial = ""
            yield from let_out(tc, kept if text == raw else _rechunk(text, max(1, len(kept))))
        else:                                          # the last draft streamed live — the save is cut, the screen was not
            text, dinfo = DD.apply(text, dd_before, dd_names, protect=dd_protect(tc))
            if dinfo:
                host.record({"tag": "v2_dedupe", "turn": tc.turn, "screen": "live_uncut", **dinfo})
            text = _sound_trim(host, tc, text)                                              # S5 · the save is trimmed, the screen was not
        tc.narration = text
        return
    tc.narration = ""


# ── ⑥ ─────────────────────────────────────────────────────────────────────────────────────────
def s6_postcheck(host, tc):
    moved = [op[2] for op in tc.ops if op[0] == "where"]
    tc.post = postcheck.check(tc.save, tc.narration, here=tc.here_after, present=tc.present_after,
                              cast_ids=[c["id"] for c in tc.plan["cast"] if c.get("id")], moved_to=moved + [tc.here],
                              near=tc.save.near(tc.here_after), told=tc.revealed)
    # 5B · who said which line is read by the Tagger at ⑦ (rules reached 67% on held-out lines · the Tagger 59/59);
    # the endings are then counted by code against each card (speech.check_lines) — recorded as `v2_speech`.
    # V1IN B1 · the closing picture reprinted from one of the last five closes — kept for next turn's [LAST_SLIP]
    tc.post["close_repeat"] = postcheck.close_repeat(tc.narration, [t.get("narrator") or "" for t in host.recent_turns(postcheck.CLOSE_BACK)])
    tc.post["wak_repeat"] = len(postcheck.wak_repeat(tc.narration, [t.get("narrator") or "" for t in host.recent_turns(1)]))
    # CLARITY5 C4 · "ถอดซ้ำ" — a sentence undressing a part that was already off before this turn. Recorded only.
    tc.post["dress"] = postcheck.dress_repeat(tc.save, tc.narration, tc.turn,
                                              [a for a in tc.present_after if a != PC] + ([PC] if PC in tc.present_after else []))
    # DRESS2 · the other direction: "ใส่กลับ" while off/open · "ถกขึ้น" while worn. Recorded only.
    tc.post["dress_mismatch"] = postcheck.dress_mismatch(tc.save, tc.narration, tc.turn,
                                                         [a for a in tc.present_after if a != PC] + ([PC] if PC in tc.present_after else []))
    try:                                                   # STATFREEZE 12-21 · S7 · foreign-word leak: logged, the prose is never touched
        fw = foreign_words(tc, tc.narration or "")
        if fw:
            host.record({"tag": "foreign_leak", "turn": tc.turn, "words": fw[:30]})
    except Exception:
        pass
    host.record({"tag": "v2_postcheck", "turn": tc.turn, **tc.post})


# ── ⑧ (+⑦ handed off) ──────────────────────────────────────────────────────────────────────────
def auditor_out_for_log(tc) -> dict:
    """The turn log keeps v1's shape (recall/undo/screen read it) + the whole v2 plan under `v2`."""
    return {"turn_summary": {"player_action": tc.plan["act"]["intent"] or tc.player_input[:80]},
            "directors_briefing": {"npc_profiles": [{"npc_id": a, "name": tc.save.name(a)} for a in tc.present_after]},
            "v2": {"plan": tc.plan, "path": tc.path, "roll": tc.roll, "labels": tc.checked["labels"],
                   "rejected": tc.checked["rejected"], "notes": tc.checked["notes"], "fallback": tc.fallback,
                   "risk": tc.risk, "risk_why": tc.risk_why, "ops": [list(o) for o in tc.ops],
                   "here": tc.here, "here_after": tc.here_after, "elapsed_min": tc.elapsed_min,
                   "skip_min": tc.skip_min, "post": tc.post, "stage_secs": tc.stage_secs,
                   "now": tc.now_after,                         # V1IN A5 · the spine's clock
                   **({"skip": skip_card(tc)} if tc.skip_res else {}),
                   **({"away": tc.away_card} if getattr(tc, "away_card", None) else {}),   # LIVINGWORLD W3 ④ · the away card (never "skip": that one fixes the turn's time)
                   **({"auto": tc.auto} if getattr(tc, "auto", "") else {})}}


def slip_of(tc) -> dict:
    """V1IN B1 · what this turn's prose got wrong that the next turn should not repeat — {} when nothing (no line)."""
    post = getattr(tc, "post", None) or {}
    slip = {k: post[k] for k in ("close_repeat", "absent_person", "other_place") if post.get(k)}
    # desync fix (10-12 long run): a move the way refused — the next plan must know the PC is still here and why
    ref = [dict(i, why=i.get("why")) for p, c, i in (getattr(tc, "checked", None) or {}).get("refusals") or []
           if c == "travel" and p in ("always", tc.path)]
    if ref:
        slip["refused"] = [{k: r[k] for k in ("to", "why", "opens") if k in r} for r in ref[:2]]
    if slip.get("close_repeat"):
        slip["close_repeat"] = slip["close_repeat"][:120]
    return slip


def where_record(host, tc):
    """STABLE 1c (10-24) · the place was wrong, and silent: ชนบท had the PC in the bath for 16 turns and Aoi cut from 6
    plans in a row, with nothing on the screen (เจ้านาย: "ไม่รู้เลยว่าหลุดหรือมีปัญหาตั้งแต่ตอนไหน"). Every turn: the log
    line (v2_where) and Turn/where.json — the place the game has the PC at, who the final plan had in its cast but the
    game could not place (cut), and for how many turns in a row someone was."""
    notes = (tc.checked or {}).get("notes") or []
    cut = list(dict.fromkeys(n.split(":", 1)[1] for n in notes if n.startswith("cast_not_in_scene:")))
    last = save_read(tc.save.db.joinpath(*WHERE_FILE), {}) or {}
    streak = int(last.get("streak", 0) or 0) + 1 if cut else 0
    pa = tc.plan.get("pc_at")
    rec = {"turn": tc.turn, "here": tc.here_after, "from": tc.here, "pc_at": pa, "cut": cut, "streak": streak,
           "missing": "pc_at_missing" in notes}
    save_write(tc.save.db.joinpath(*WHERE_FILE), rec)
    host.record({"tag": "v2_where", **rec, "moved_by": next((n.split(":", 1)[0] for n in notes if n.startswith("pc_at_move:")), None)})


def s8_record(host, tc):
    fin = []
    try:                                                 # PEAKCATCH · FB9 F1 · who REALLY finished on the page (the PC too) — FIRST in
        fin = PEAKCATCH.run(host, tc)                    # the record, so every reader below (log · JOINED · marks · tally) sees them
    except Exception as _e:                              # …never costs the turn: nothing changed, the log says why
        host.record({"tag": "v2_peakcatch", "turn": tc.turn, "who": [], "why": f"crash:{type(_e).__name__}: {_e}"[:160]})
    BS.commit(tc)                                        # BODYSIGN · sign:{turn,band} for the bodies the prose was told to show
    moved = tc.here_after != tc.here
    in_out = any(op[0] == "where" and op[1] != PC for op in tc.ops)
    last = save_read(tc.save.db.joinpath(*RISK_FILE), {}) or {}
    streak = int(last.get("thin_streak", 0) or 0) + 1 if tc.risk == "thin" else 0
    end = (tc.plan.get("beats") or {}).get("end") or ""
    save_write(tc.save.db.joinpath(*RISK_FILE), {"moved": moved, "in_out": in_out, "thin_streak": streak,
                                                 "end_wait": end_waits(end, turn_intimate(tc)), "end": str(end)[:200], "slip": slip_of(tc)})
    TI.record_turn(tc.save, tc.now_after // 1440, list(tc.present_after) + [c.get("id") for c in tc.plan["cast"] if c.get("id")],
                   tc.player_input)                                   # 5A.1 · who is important — counted per game day
    for a in dict.fromkeys(list(tc.present) + list(tc.present_after)):   # 5D.4 · the machine closes the steps that are done
        for gid, kind in GOALS.advance(tc.save, a, tc.now_after, tc.turn):
            host.record({"tag": "v2_goal_step", "turn": tc.turn, "who": a, "goal": gid, "step": kind})
    where_record(host, tc)
    LIFE.engage_turn(tc)                                  # ACTIONWINS · the plan's part with the PC holds the routine out
    ao = auditor_out_for_log(tc)
    host.log_turn(tc.turn, tc.player_input, ao, tc.narration, tc.index)
    cut_record(host, tc)                                 # CUTAWAY · this turn away from the PC · the mode strip's scene
    grow = getattr(host, "grow_jobs", None)              # GROW A · a person who matters now gets their card written —
    if grow:                                             # after the log (the sheet reads this turn too), in the background
        grow(tc.save, [c.get("id") for c in tc.plan["cast"] if c.get("id")] + list(tc.present_after), tc.now_after, tc.turn)
    JOINED.after_prose(tc.save, tc, text=tc.narration)   # JOINEDNEXT · a withdrawal the Narrator wrote ends the state
    # CONDOMSTATE 11-13 (Q3) · outside an intimate scene a condom is not worn: close it at the end of the turn.
    _intimate = bool(getattr(tc, "intim_out", None)) \
        or any(JOINED.get(tc.save, a) for a in [PC] + list(getattr(tc, "present_after", None) or [])) \
        or str((getattr(tc, "tone", None) or {}).get("mode") or "") in ("erotic", "romantic") \
        or bool(getattr(tc, "pose_out", None))
    DEPTH.condom_sweep(tc.save, tc, _intimate)
    if getattr(tc, "recs", None) is not None:          # UNLK · what happened after ④ is counted too (goal steps …)
        noted_late = TALLY.note(tc.save, tc.recs[getattr(tc, "recs_noted", 0):] + fin, tc.now_after)
        if PEAKCATCH.machine_done(tc):                   # FB9 F1 · a finish only the read of the prose confirmed: the unlocks/marks
            peak_events_after(host, tc, noted_late, fin)  # that wait on "a climax this turn" see it now, not a turn late
    gate = getattr(host, "gate_day", None)               # 5E.2 · a closed day with queued matters → one call, after the turn
    if gate and GATE.due(tc.save.db, tc.now_after // 1440) != ([], []):
        gate(tc.save, tc.now_after, tc.turn)
    me = getattr(host, "media_era", None)                # LIVINGWORLD W3 · a world with no medium → one guess from its Meta.json, once
    if me and MEDIA.needs_guess(tc.save):
        me(tc.save, tc.turn)
    sl = getattr(host, "shadow_layers", None)            # LIVINGWORLD W1 · author layer names no model has classified yet → one call, once
    if sl and SHADOW.unclassified(tc.save):
        sl(tc.save, tc.turn)
    open_slots = {o: tc.save.open_slots(o) + tc.save.gen_open(o) for o in [f"place:{tc.here_after}", PC] + tc.present_after}   # N3 · + a made person's blanks
    quotes = SPEECH.quotes_of(tc.narration)
    tc.speech_job = {"quotes": quotes, "speakers": sorted(tc.styles),
                     "cast": {PC: SPEECH.cast_line(tc.save, PC)} | {a: SPEECH.cast_line(tc.save, a)
                                                                     for a in dict.fromkeys(list(tc.styles) + list(tc.present_after))}} \
        if quotes and tc.styles else None
    host.after_turn(tc.turn, tc.player_input, tc.narration, ao, {k: v for k, v in open_slots.items() if v},
                    speech=tc.speech_job) if tc.speech_job else \
        host.after_turn(tc.turn, tc.player_input, tc.narration, ao, {k: v for k, v in open_slots.items() if v})


# ── 3.7 · near death: stop before ⑤ and ask ─────────────────────────────────────────────────────
COLLAPSE = "— แล้ว{n}ล้มลงหมดสติ (ร่างกายถึงขีด: {why}) · หยุดตรงนั้น ห้ามเขียนว่าตายหรือรอด"


def pause_for_death(host, tc):
    """The turn is held, not logged: its plan, with `end` replaced by the collapse, and the Narrator's
    messages are kept in _Durable/pending_turn.json so a reload shows the question again. Undo drops it."""
    why = DEATH.reason_th(tc.near_death)
    tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} {COLLAPSE.format(n=tc.save.name(PC), why=why)}"
    tc.worn_text = host.worn_block() if hasattr(host, "worn_block") else ""
    wak_guard(host, tc)
    msgs, _blocks = PB.narrator_messages(tc, host.history_messages())
    DEATH.set_pending(tc.save.db, {"turn": tc.turn, "reason": tc.near_death, "reason_th": why,
                                   "player_input": tc.player_input, "auditor_out": auditor_out_for_log(tc),
                                   "narr_msgs": msgs, "helpers": DEATH.helpers(tc.save, tc.here_after),
                                   "stage": "ask"})
    host.record({"tag": "v2_death_prompt", "turn": tc.turn, "reason": tc.near_death})
    yield {"type": "death_prompt", "turn": tc.turn, "reason": tc.near_death, "reason_th": why}


# ── 6C · a time skip longer than a day ─────────────────────────────────────────────────────────
def skip_gate(host, tc):
    """After ⓪: a stated skip over a day is not walked hour by hour. Without an answer → the window to show (the turn
    stops here, nothing but the pause is written) · with one (/api/v2/skip_choice) → tc.skip_plan for s1_skip."""
    if not (tc.skip and tc.skip[2]) or tc.auto or getattr(tc, "morning_min", None) or not hasattr(host, "peek_skip"):
        return None
    minutes = int(host.peek_skip(tc.index, tc.player_input) or 0)
    if SKIP.size_of(minutes, tc.save.db) == "short":
        return None
    t0 = host.abs_min(tc.index)
    choice = getattr(host, "skip_choice", None)
    if choice is not None:
        tc.skip_plan = {"t0": t0, "minutes": minutes, "choice": choice}
        return None
    return SKIP.window(tc.save, t0, minutes)


def pause_for_skip(host, tc, win: dict):
    SKIP.set_pending(tc.save.db, {"turn": tc.turn, "player_input": tc.player_input, "t0": host.abs_min(tc.index),
                                  "minutes": win["minutes"], "window": win, "stage": "ask"})
    host.record({"tag": "v2_skip_prompt", "turn": tc.turn, "minutes": win["minutes"], "size": win["size"]})
    yield {"type": "skip_prompt", "turn": tc.turn, "window": win}


def s1_skip(host, tc):
    """The skip itself, in a worker so the stream can say how far it is (3 years ≈ 22 s) · leaving mid-skip stops it
    between pieces and joins it BEFORE the turn's rollback restores the checkpoint (no write lands after the restore).
    The clock then moves through the one gate: the whole span by advance_clock (the same number peek_skip priced) — a
    skip cut short (a card it stopped at · death's door) by add_minutes to where it stopped."""
    import queue, threading
    plan = tc.skip_plan
    t0, t1 = int(plan["t0"]), int(plan["t0"]) + int(plan["minutes"])
    q, stop, box = queue.Queue(), threading.Event(), {}

    def work():
        try:
            box["res"] = SKIP.run(tc.save, t0, t1, tc.save.seed(), tc.turn, plan["choice"],
                                  call_json=getattr(host, "gate_call", None), record=host.record,
                                  progress=lambda d, n: q.put((d, n)), cancel=stop.is_set,
                                  sleep_through=bool(getattr(tc, "said_sleep", False)),
                                  no_sleep=bool(getattr(tc, "says_no_sleep", False)))
        except BaseException as e:            # re-raised in the turn's own thread
            box["err"] = e
        finally:
            q.put(None)
    th = threading.Thread(target=work, daemon=True, name="v2-skip")
    th.start()
    try:
        while True:
            item = q.get()
            if item is None:
                break
            yield {"type": "skip_progress", "done": item[0], "of": item[1]}
    finally:
        stop.set()
        th.join()
    if "err" in box:
        raise box["err"]
    res = box["res"]
    went = int(res["to"]) - t0
    if went == int(plan["minutes"]):
        tc.skip_min = host.advance_clock(tc.index, "skip", "none", tc.player_input)
        if tc.skip_min != went:
            host.record({"tag": "v2_skip_clock_mismatch", "turn": tc.turn, "peek": went, "moved": tc.skip_min})
    else:
        host.add_minutes(tc.index, went)
        tc.skip_min = went
    tc.skip_res = res
    card = skip_card(tc)
    tc.events.append({"label": "time_skip", "who": PC, "text": skip_line(card)})
    tc.forced.append(("skip", f"เปิดฉากหลังเวลาผ่านไป{card['words']}" + (f" (ไม่ใช่{card['asked']}ที่ผู้เล่นพิมพ์)" if card.get("asked") else "")
                      + (f" — หยุดที่: {card['stopped_th']}" if card.get("stopped_th") else ""),
                      ("ผ่านไป", "ต่อมา", "หลายวัน", "หลายเดือน", "หลายปี", "สัปดาห์")))
    yield {"type": "skip_news", "turn": tc.turn, **card}


def skip_card(tc) -> dict:
    """The news card (6C.4) — what the chat shows, the log keeps and the Narrator opens on: built by the machine."""
    r = tc.skip_res
    st = r.get("stopped") or {}
    why = {"card": f"ถึงเวลา {st.get('what', '')}", "near_death": "ร่างกายถึงขีดอันตราย"}.get(st.get("why"), "")
    asked = int((tc.skip_plan or {}).get("minutes") or 0)
    return {"from": r["from"], "to": r["to"], "size": r["size"], "words": " " + SKIP.span_words(r["to"] - r["from"]),
            "asked": " " + SKIP.span_words(asked) if asked and asked != r["to"] - r["from"] else "",
            "news": r["news"], "stopped": st or None, "stopped_th": why}


def skip_line(card: dict) -> str:
    n = card["news"]
    parts = [f"ตัวคุณ: {' · '.join(n['pc'])}" if n["pc"] else "", f"คนใกล้ตัว: {' · '.join(n['close'])}" if n["close"] else "",
             f"ข่าวในโลก: {' · '.join(n['world'])}" if n["world"] else ""]
    cut = (f"ผู้เล่นขอข้าม{card['asked']} แต่หยุดเมื่อผ่านไป{card['words']} ({card['stopped_th']}) — เล่าว่าผ่านไป{card['words']} "
           f"เท่านั้น ห้ามพูดถึง{card['asked']} · ") if card.get("asked") else ""
    return (cut + f"เวลาผ่านไป{card['words']} (ข่าวสรุปที่ PC รู้ — เล่าเป็นภาพรวม ไม่ไล่ทีละวัน · ฉากก่อนหน้าคือเมื่อ{card['words']}ที่แล้ว "
            f"ไม่ใช่เมื่อครู่) " + " | ".join(x for x in parts if x))


# ── GAZE (10-19) · the look that moves the body ───────────────────────────────────────────────────
GAZE_STATE = ("Turn", "gaze.json")


def _gaze_t():
    return INTIM.table().get("gaze") or {}


def display_words(text: str) -> list:
    """G4 · the player's line puts a body/clothes on show ("เสื้อหลวมๆ เปิดเผย" · "ชุดรัดเห็นสัดส่วน") — speech stripped."""
    body = re.sub(r'"[^"]*"|“[^”]*”', " ", str(text or ""))
    return [w for w in _gaze_t().get("display") or [] if w in body]


def gaze_net(host, tc) -> list:
    """G2 · the Auditor's plan says an adult here looks/flusters (cast.do) but sends no arouse/sex label for them → a spark
    from the machine (cause voyeur) — when the PC is on show (this line, or within active_min) or the look names a body.
    The display minute is kept in Turn/gaze.json (undo replays it with the turn)."""
    save, t = tc.save, _gaze_t()
    if not t or not INTIM.mature(save):
        return []
    p = Path(save.db).joinpath(*GAZE_STATE)
    st = save_read(p, {}) or {}
    if display_words(tc.player_input):
        st = {"at": int(tc.now_after)}
        save_write(p, st)
    shown = st.get("at") is not None and int(tc.now_after) - int(st["at"]) <= int(t.get("active_min", 120))
    taken = {op[1].get("who") for op in tc.ops if op[0] == "arouse"} \
        | {x for op in tc.ops if op[0] == "sex" for x in (op[1].get("who"), op[1].get("with"))}
    here = set(tc.present) | set(tc.present_after)
    out = []
    for c in (tc.plan or {}).get("cast") or []:
        a, do = c.get("id"), str(c.get("do") or "")
        if not a or a == PC or a in taken or a not in here or a not in save.actors:
            continue
        if not any(w in do for w in t.get("look") or []):
            continue
        if not (shown or any(w in do for w in t.get("body") or [])):
            continue
        if not INTIM.adult(save, a, tc.now_after):
            continue
        out.append(("arouse", {"t": "arouse", "who": a, "level": t.get("level", "spark"), "cause": t.get("cause"), "auto": True}))
        taken.add(a)
        host.record({"tag": "v2_gaze_auto", "turn": tc.turn, "who": a, "do": do[:120], "shown": shown})
    return out


def together_hold(tc, carry: bool = False):
    """G3 (เจ้านาย 'ลดลงเร็วเกินไป') · ARCOOL 12-14 (เจ้านาย 12-14: 'ค่าอารมณ์ทางเพศไม่สัมพันธ์กับฉาก'): while adults share
    the PC's scene their meters cool at the table's `together_cool` rate (half) — slower, never frozen, and without the
    old stim_at restart that re-fed the clock every together turn. Live ต้นแบบ 4: a night slept in the same room held the
    meter at 90 through 563 minutes and then the first turn apart dropped it 34 points in four minutes.
    The tick still runs (day-boundary shame/broken) and the body is only written when something is left in the meter.
    carry=True (before ④'s labels): those together at the turn's start AND end, over a turn of at most a day ("สามชั่วโมง
    ต่อมา ยังนั่งคุยกันอยู่" moves the clock at ① before anything could hold it) get the same half rate over that gap."""
    save = tc.save
    if not INTIM.mature(save) or not (INTIM.table()["arousal"].get("together_holds")) or CUT.away(getattr(tc, "cut", None)):
        return                                           # CUTAWAY · the people on camera are not with the PC
    here = [a for a in tc.present_after if a in save.actors]
    if carry:
        if int(tc.now_after) - int(getattr(tc, "clock0", tc.now_after)) > 1440:
            return
        here = [a for a in here if a in (tc.present or []) or a in (getattr(tc, "skip_stayed", None) or [])]
    if not here:
        return
    cool = INTIM.table()["arousal"].get("together_cool", 0.5)
    for a in [PC] + here:
        if not INTIM.adult(save, a, tc.now_after):
            continue
        bd = INTIM.tick(INTIM.body(save.db, a), tc.now_after, cool_x=cool)
        if int(bd.get("ar") or 0) > 0:
            INTIM.save_body(save.db, a, bd)


# ── TSKIP T7 · what the machine read: "⏩ 06:00 · <the world's date>" after a turn that jumped ───────────────
JUMP_FLOAT_MIN = 60


def clock_float(host, tc) -> list:
    """A floating line when THIS turn jumped the clock (the player's words or the Auditor's time label) by an hour or
    more — the player sees where the story landed, in the same words the clock on the top edge uses."""
    moved = int(tc.skip_min or 0) + int(getattr(tc, "jumped", 0) or 0)
    held = getattr(tc, "skip_held", None)
    if held:                                             # FB8 P5 · the skip waited for the one who came in
        who = tc.save.name(held["npc"]) if held.get("npc") else "มีคน"
        return [{"type": "clock", "text": f"⏸ ไม่ข้ามเวลา — {who}ยังอยู่กับคุณตอนหลับ"}]
    if moved < JUMP_FLOAT_MIN:
        return []
    from . import worldcal as WC
    now = host.abs_min(tc.index)
    day, m = divmod(int(now), 1440)
    try:                                                 # the same words as the clock pill's title (v2clock.js: date.text)
        d = WC.date_of(tc.save.db, day)
        date = (d.get("text") or d.get("story") or "") + (f" · {d['dow_name']}" if d.get("dow_name") else "")
    except Exception:                                    # a world without a calendar: the clock alone
        date = ""
    cut = getattr(tc, "skip_cut", None)                  # FB8 Q8 · stopped short: say why on the screen
    why = f" · หยุดก่อนเวลาที่สั่ง — มีคนเข้ามาหาตอนหลับ" if cut else ""
    return [{"type": "clock", "text": f"⏩ {m // 60:02d}:{m % 60:02d}" + (f" · {date}" if date else "") + why}]


# ── 10-19 LEWD · what the PC meets of the lewd things done when nobody looks ─────────────────────────
LEWD_KW = ("แอบ", "ซ่อน", "รีบ", "สะดุ้ง", "ตกใจ", "หน้าแดง", "หาย")


def _lewd_beat(host, tc, kind: str, a, text: str, kws=(), **rec):
    """One machine-decided moment: into the plan's must-hold beats ([FORCED]) and the Narrator's [LEWD] line."""
    tc.forced.append((f"lewd:{kind}:{a or ''}", text, tuple(kws) or LEWD_KW))
    tc.lewd_beats = (getattr(tc, "lewd_beats", None) or []) + [{"kind": kind, "who": a, "text": text}]
    host.record({"tag": f"v2_lewd_{kind}", "turn": tc.turn, "who": a, **rec})


def lewd_scene(host, tc, states):
    """① · LEWD for the scene the PC is in: the hour's roll for the people HERE (the off-screen walk did everyone else) —
    with the PC awake only a covert act can happen, and it is a must-hold beat · an act still going on in this room (the
    PC woke, or someone peeps in) · a trace the PC comes across (their own line touching it, or the notice roll) · a sound
    through the wall. The PC asleep sees nothing (SNEAK ③): what happens is only kept."""
    save = tc.save
    tc.lewd_beats, tc.lewd_missing = [], []
    if not INTIM.mature(save):
        return
    if tc.pc_slept_pre:
        LEWD.learn_pc_bed(save)
    asleep_of = (lambda x: BRAIN.is_asleep((states[x] or {}).get("values")) if x in states else LEWD._asleep_store(save, x))
    awake = not tc.pc_slept_pre or tc.wakes
    held = SNEAK.watch_npc(save.db) if getattr(tc, "asleep_turn", False) else None
    for a in tc.present:
        if a == held or not LEWD.can_lewd(save, a, tc.now_min):
            continue
        st = LEWD.state(save.db, a)
        due = LEWD.marks_due(st, tc.now_min)
        if not due:
            continue
        # FB9 F5 · no dice in the PC's scene any more — the Auditor's `lewd` label says it (④). The hours here are spent.
        if awake:
            st["t"] = due[-1]
            LEWD.save_state(save.db, a, st)
            continue
        e = LEWD.hour(save, a, due[-1], tc.seed, tc.turn, asleep_of=asleep_of, record=host.record, in_scene=True)
        if e.get("act") and awake:
            LEWD.mark(save, a, e["id"], seen=True)
            _lewd_beat(host, tc, "scene", a, f"{save.name(a)} {LEWD.act_text(save, a, e['act'], e.get('to'))} — "
                       "เขาทำเองโดยไม่มีใครสั่ง แบบเนียนๆ คิดว่าไม่มีใครทันเห็น (จะถูกจับได้หรือไม่ ขึ้นกับฉาก)", act=e["act"], to=e.get("to"))
    if not awake:
        return
    unseen = POWERS.is_on(save, PC, tc.now_min, "invisible")              # PEEK P3 · the PC's powers at work since an earlier turn
    through = POWERS.is_on(save, PC, tc.now_min, "through")
    peeked = dict(LEWD.peeks(save, tc.player_input, tc.here, tc.now_min, through=bool(through)))   # PEEK P2 · watching, not walking in
    for room, how in peeked.items():
        for a, e in LEWD.ongoing(save, room, tc.now_min):
            if e.get("place") != room:
                continue
            _peek_beat(host, tc, a, e, room, how)
        if how == "inside":
            tc.lewd_enter = room                        # crept in: the PC is in that room now, seen or not
    for room in LEWD.enters(save, tc.player_input, tc.here):    # live K1: the plan walked in with no move label
        if room in peeked:
            continue
        for a, e in LEWD.ongoing(save, room, tc.now_min):
            if e.get("place") != room:
                continue
            tc.lewd_enter = room
            if unseen:                                   # walked in unseen = crept in: they may still notice (sound)
                _peek_beat(host, tc, a, e, room, "inside")
                continue
            r = LEWD.acts(save.db).get(e["act"]) or {}
            cut = LEWD.interrupt(save, a, e, tc.now_min, tc.turn)          # PEEK P2 ก · walked in on: it stops short
            _lewd_beat(host, tc, "caught", a, f"{save.name(PC)}เข้าไปใน{save.place_name(room)} (ป้าย move ไปที่ {room}) แล้วเห็นคาตา: "
                       + LEWD.render(save, r.get("caught") or r.get("th") or e["act"], a, e.get("to")) + _cut_words(save, a, tc.now_min, cut),
                       kws=(save.name(a), "เห็น", "ตกใจ", "สะดุ้ง"), act=e["act"], to=e.get("to"), enter=room)
    for a, e in LEWD.ongoing(save, tc.here, tc.now_min):
        r = LEWD.acts(save.db).get(e["act"]) or {}
        if e.get("tplace") == tc.here and e.get("place") != tc.here:      # someone peeping in from next door
            if LEWD.notice_roll(tc.seed, tc.turn, e["id"]) >= LEWD.table()["notice"]["plain"]:
                continue
        if e.get("peeked") == tc.turn:
            continue
        if unseen and e.get("place") == tc.here:        # PEEK P4 · unseen in the same room: they may notice (a roll), not caught
            _peek_beat(host, tc, a, e, tc.here, "inside")
            continue
        cut = LEWD.interrupt(save, a, e, tc.now_min, tc.turn)
        _lewd_beat(host, tc, "caught", a, f"{save.name(PC)}เห็นคาตา: " + LEWD.render(save, r.get("caught") or r.get("th") or e["act"], a, e.get("to"))
                   + _cut_words(save, a, tc.now_min, cut), act=e["act"], to=e.get("to"))
    for a, y in sorted(LEWD.traces_at(save, tc.here, tc.now_min), key=lambda z: (not LEWD.touched(tc.player_input, z[1]), z[1]["id"])):
        hit = LEWD.touched(tc.player_input, y) or (not y.get("hidden") and
                                                   LEWD.notice_roll(tc.seed, tc.turn, y["id"]) < LEWD.table()["notice"]["plain"])
        if not hit:
            continue
        got = LEWD.find(save, a, y["id"], tc.turn)
        text = LEWD.render(save, y["text"], a, y.get("to"), piece=y.get("piece"))
        _lewd_beat(host, tc, "found", a, f"{save.name(PC)}สังเกตเห็น: {text}" + (" — ของชิ้นนั้นได้คืนแล้ว" if got.get("returned") else "")
                   + " (ผู้เล่นยังไม่รู้ว่าใครทำ เว้นแต่ร่องรอยบอกเอง)", kws=tuple(y.get("words") or ()), trace=y["id"])
        break                                            # one find a turn
    for a, e in LEWD.heard(save, tc.here, tc.now_min, int(getattr(tc, "clock0", tc.now_min)) - 60)[:1]:
        LEWD.mark(save, a, e["id"], heard=tc.turn)
        on = INTIM.solo_on(save.db, a, tc.now_min)        # PEEK P1g · ชนบท T21: the prose let it 'go quiet' on its own
        _lewd_beat(host, tc, "heard", a, f"เสียงแว่วมาจาก{save.place_name(e['place'])}: เสียงหอบกลั้นและเสียงขยับตัวเบาๆ "
                   "— ไม่รู้ว่าเป็นใคร" + (" · คนในนั้นยังทำต่ออยู่ ไม่ได้หยุดเพราะ PC (ห้ามเขียนว่าเงียบลงเพราะรู้ตัว)" if on else ""),
                   kws=("เสียง", "แว่ว", "ได้ยิน"), act=e["act"])
    tc.lewd_missing = LEWD.missing(save, PC)


def _cut_words(save, a, now_min, cut) -> str:
    """PEEK P2 · the words after a walk-in: stopped short (not finished) + how they take it (their restraint)."""
    if not cut.get("stopped"):
        return ""
    w = LEWD.react_word(save, a, now_min)
    return " — หยุดกลางคัน ยังไม่เสร็จ (ห้ามเขียนว่าเสร็จ)" + (f" · ท่าที: {w}" if w else "")


def _peek_beat(host, tc, a, e, room, how, plan=True):
    """PEEK P2 ข · the PC watches an act going on next door: the machine rolls whether they notice, the Narrator is told."""
    save = tc.save
    got = LEWD.peek_resolve(save, a, e, how, tc.now_min, tc.seed, tc.turn, tc.player_input)
    verb = "แอบฟัง" if how == "ear" else ("ย่องเข้าไปดู" if how == "inside" else "แอบดู")
    seen = LEWD.act_text(save, a, e["act"], e.get("to"))
    sv = INTIM.solo_view(save.db, a, tc.now_min)
    near = f" (ใกล้เสร็จ {INTIM.cl_band(sv['cl']) or 'ยังไกล'})" if sv and not sv.get("armed") else ""
    head = f"{save.name(PC)}{verb}{save.name(a)}ที่{save.place_name(room)} ({save.name(a)}อยู่ในห้องนั้นจริง กำลังทำอยู่): {seen}{near}"
    if got["result"] == "unaware":
        text = head + f" — {save.name(a)}ยังไม่รู้ตัวว่าถูก{verb[3:] if how != 'inside' else 'แอบดู'} (เครื่องทอยแล้ว): ห้ามเขียนว่าสะดุ้ง หยุด เงียบลง หรือหันมามอง"
    elif got["result"] == "shown":
        text = head + f" — {save.name(a)}รู้ตัวแล้วแต่แกล้งทำเป็นไม่รู้ ทำต่อให้ดู: เขียนเป็นท่าทีเล็กๆ ห้ามบอกตรงๆ ว่ารู้"
    else:
        w = LEWD.react_word(save, a, tc.now_min)
        text = head + f" — {save.name(a)}รู้ตัวว่าถูกแอบ{'ฟัง' if how == 'ear' else 'ดู'} (เครื่องทอยแล้ว): หยุดกลางคัน ยังไม่เสร็จ" + (f" · ท่าที: {w}" if w else "")
    rec = dict(act=e["act"], to=e.get("to"), how=how, result=got["result"], pct=got["pct"], roll=got["roll"], why=got["why"])
    if plan:                                             # ① · before the plan: a must-hold beat too
        _lewd_beat(host, tc, "peek", a, text, kws=(save.name(a),), **rec)
    else:                                                # ④ · the plan is made: the Narrator's [LEWD] line only
        tc.lewd_beats = (getattr(tc, "lewd_beats", None) or []) + [{"kind": "peek", "who": a, "text": text}]
        host.record({"tag": "v2_lewd_peek", "turn": tc.turn, "who": a, "label": True, **rec})


def lewd_arrive(host, tc):
    """④ · the PC's move this turn took them into a room where someone is in the middle of it → the Narrator writes it
    (the plan was made before anyone knew)."""
    save = tc.save
    room = getattr(tc, "lewd_enter", None)
    if room and tc.here_after == tc.here and room in save.places:     # the forced walk-in, the plan sent no move: the machine's
        save.set_where(PC, room)
        tc.here_after, tc.present_after = room, save.present(room)
        host.record({"tag": "v2_lewd_enter", "turn": tc.turn, "to": room})
    if not INTIM.mature(save):
        return
    # PEEK P2 · the planner's peek label (the player's words missed it at ①): the engine rolls who notices
    for ev in [x for p in (getattr(tc, "checked", None) or {}).get("labels", {}).values() for x in p if x.get("t") == "peek"][:1]:
        for a, e in LEWD.ongoing(save, ev["at"], tc.now_min):
            if e.get("place") == ev["at"] and e.get("peeked") != tc.turn:
                _peek_beat(host, tc, a, e, ev["at"], ev["how"], plan=False)
        if ev["how"] == "inside" and tc.here_after == tc.here and ev["at"] in save.places:
            save.set_where(PC, ev["at"])
            tc.here_after, tc.present_after = ev["at"], save.present(ev["at"])
    if tc.here_after == tc.here:
        return
    unseen = POWERS.is_on(save, PC, getattr(tc, "now_after", tc.now_min), "invisible")
    for a, e in LEWD.ongoing(save, tc.here_after, tc.now_min):
        if e.get("place") != tc.here_after or e.get("peeked") == tc.turn:
            continue                                     # crept in and rolled already (PEEK P2 ข)
        if unseen:                                       # PEEK P4 · arrived unseen: a roll, not a walk-in
            _peek_beat(host, tc, a, e, tc.here_after, "inside", plan=False)
            continue
        r = LEWD.acts(save.db).get(e["act"]) or {}
        cut = LEWD.interrupt(save, a, e, tc.now_min, tc.turn)       # PEEK P2 ก · walked in on: it stops short
        tc.lewd_beats = (getattr(tc, "lewd_beats", None) or []) + [
            {"kind": "caught", "who": a, "text": f"{save.name(PC)}เปิดเข้ามาเจอคาตา: " + LEWD.render(save, r.get("caught") or r.get("th") or e["act"], a, e.get("to"))
             + _cut_words(save, a, tc.now_min, cut)}]
        host.record({"tag": "v2_lewd_caught", "turn": tc.turn, "who": a, "act": e["act"], "to": e.get("to"), "arrive": True,
                     "stopped": bool(cut.get("stopped"))})


# ── 10-19 CUTAWAY · the camera with someone else (docs/plans/แผนสลับมุมมอง (CUTAWAY).md) ─────────────────
_PC_KEYS = ("who", "to", "by", "a", "b", "with", "from", "owner", "giver", "taker", "target", "id")


def touches_pc(ev: dict) -> bool:
    """A label that names the PC as one of its people (who · to · by · …, or in a list of them)."""
    for k in _PC_KEYS:
        v = ev.get(k)
        if v == PC or (isinstance(v, list) and PC in v):
            return True
    return False


def cut_off_pc(host, tc):
    """CV4 · the camera is away: the plan's labels and cast rows that take in the PC go (the PC is off-page) — the
    Auditor was told, this is the machine holding the wall."""
    ch = tc.checked
    dropped = []
    for p in list(ch["labels"]):
        keep = [ev for ev in ch["labels"][p] if not touches_pc(ev)]
        dropped += [ev.get("t") for ev in ch["labels"][p] if touches_pc(ev)]
        ch["labels"][p] = keep
    cast = tc.plan.get("cast") or []
    tc.plan["cast"] = [c for c in cast if c.get("id") != PC]
    if dropped or len(cast) != len(tc.plan["cast"]):
        host.record({"tag": "v2_cut_off_pc", "turn": tc.turn, "labels": dropped, "cast": len(cast) - len(tc.plan["cast"])})


def cut_follow(host, tc):
    """CV3 · the scene ends where the one followed is (they walked on → the camera with them) · CV6 (6ข) · they reached
    the PC → the mode ends this turn, the prose stops as they arrive (the player answers next turn)."""
    save, npc = tc.save, tc.cut["npc"]
    at = save.where(npc)
    if at and at == save.here() and not SNEAK.asleep(save, PC):   # WANT W5 · the PC asleep there answers nothing: stay with them
        CUT.end(save.db)
        tc.cut["arrived"] = True
        tc.here_after = at
        host.record({"tag": "v2_cutaway", "turn": tc.turn, "op": "end", "why": "arrived", "npc": npc})
    else:
        tc.here_after = at or tc.here


def cut_record(host, tc):
    """After the log: a turn told away from the PC is marked (the history the models read says so — 7ก) · the strip's
    'intimate scene' reads this turn's own test."""
    cut = getattr(tc, "cut", None) or {}
    db = tc.save.db
    if CUT.away(cut):
        CUT.mark_turn(db, tc.turn, cut["npc"])
        if cut["mode"] == "enter":
            host.record({"tag": "v2_cutaway", "turn": tc.turn, "op": "start", "npc": cut["npc"]})
    elif cut.get("mode") in ("back", "pc"):
        host.record({"tag": "v2_cutaway", "turn": tc.turn, "op": "end", "why": cut["mode"], "npc": cut.get("npc")})
    CUT.set_scene(db, turn_intimate(tc) and not CUT.away(cut), [a for a in tc.present_after if a in tc.save.actors])


CUT_NOTES = {"no_one": "🎬 ไม่พบคนชื่อนี้ — ยังไม่สลับมุมมอง", "gone_pick": "🎬 {npc} ไม่อยู่ในโลกแล้ว — ยังไม่สลับมุมมอง",
             "with_pc": "🎬 {npc} อยู่กับ{pc}อยู่แล้ว — ไม่ต้องสลับมุมมอง", "gone": "🎬 {npc} ไม่อยู่ในโลกแล้ว — กลับมุมผู้เล่น"}


def cut_floats(tc) -> list:
    """The floating line that says where the camera went this turn (CV8) — the strip over the input says it all along."""
    cut = getattr(tc, "cut", None) or {}
    save = tc.save
    pc, npc = save.name(PC), CUT.shown(save, cut.get("npc") or cut.get("pick") or "")   # a stranger stays unnamed
    if cut.get("note"):
        return [{"type": "cut", "text": CUT_NOTES[cut["note"]].format(npc=npc, pc=pc)}]
    if cut.get("arrived"):
        return [{"type": "cut", "text": f"🎬 {npc}มาถึงตัว{pc} — กลับมุมผู้เล่น"}]
    if cut.get("mode") == "enter":
        return [{"type": "cut", "text": f"🎬 สลับมุมมอง: {npc} · {save.place_name(tc.here)}"}]
    if cut.get("mode") in ("back", "pc"):
        return [{"type": "cut", "text": f"↩ กลับมาที่{pc}"}]
    return []


# ── 10-18 SNEAK · the PC fell asleep this turn → one roll for this sleep ─────────────────────────────
def sneak_npc_close(host, tc):
    """WANT W5 · the turn that watched a sneak on an NPC: its sex label came (the turn's own machines did it all) → done ·
    no label → the tables do it now (act_offpage), so watching never makes it NOT happen."""
    sw = getattr(tc, "sneak_npc_watch", None)
    if not sw:
        return
    pair = {sw["npc"], sw["target"]}
    if any(op[0] == "sex" and {op[1].get("who"), op[1].get("with")} == pair for op in tc.ops):
        SNEAK.npc_mark(tc.save.db, sw["id"], done=True)
        host.record({"tag": "v2_sneak_npc_done", "turn": tc.turn, "who": sw["npc"], "to": sw["target"], "watched": True})
    else:
        SNEAK.apply_npc(tc.save, dict(sw, watched=True), tc.now_after, tc.seed, tc.turn, record=host.record)


def sneak_npc_floats(tc) -> list:
    """WANT W5 · a sneak on an NPC opened off the page this turn (the PC is not there) → the warning the player can tap to
    switch the view to the one doing it (CUTAWAY /มุมมอง) before its time is up."""
    from . import reveal as RV
    save, out = tc.save, []
    for e in SNEAK.npc_state(save.db)["open"]:
        if e["how"] != "off" or e["told"] or e["done"]:
            continue
        SNEAK.npc_mark(save.db, e["id"], told=True)
        shown = RV.pc_name(save, e["npc"]) or "ใครบางคน"      # BADGES · a stranger's true name never rides a chip
        tname = RV.pc_name(save, e["target"]) or "ใครบางคน"
        nm = RV.pc_name(save, e["npc"]) or save.name(e["npc"])  # the command still has to resolve
        out.append({"type": "sneak_npc", "id": e["id"], "npc": e["npc"], "name": shown,
                    "text": f"🌙 {shown} ย่องเข้าหา{tname}ที่หลับอยู่ — แตะเพื่อสลับมุมมองไปดู",
                    "cmd": f"/มุมมอง {nm}", "until": e["until"]})
    return out


def sneak_npc_closes(tc) -> list:
    """BADGES 11-09 · a sneak that is over (watched and written, or done off the page when its time ran
    out) took its chip down on the server, but the client chip stayed until the player tapped ✕. One
    close event per entry, once — the chip removes itself the moment its sneak is no longer happening."""
    out = []
    for e in SNEAK.npc_state(tc.save.db)["open"]:
        if not e.get("done") or e.get("closed_told"):
            continue
        SNEAK.npc_mark(tc.save.db, e["id"], closed_told=True)
        out.append({"type": "sneak_npc_close", "id": e["id"]})
    return out


def sneak_after(host, tc):
    """SN4 · the turn the PC went to sleep (was awake at its start, asleep at its end): roll once for this sleep. A hit
    → Turn/sneak.json waits (a reload asks again · a new line is refused until it is answered) + the warning event."""
    pre = getattr(tc, "skip_sneak", None)                 # FB8 P5 · the skip stopped for this visit: ask now
    if pre and PC in (getattr(tc, "states_after", None) or {}) \
            and BRAIN.is_asleep((tc.states_after[PC] or {}).get("values")):
        return sneak_prompt(host, tc.save, tc.now_after, tc.turn, "morning", pre=pre)
    if not INTIM.mature(tc.save) or getattr(tc, "pc_slept_pre", True) or PC not in (getattr(tc, "states_after", None) or {}):
        return None
    if not BRAIN.is_asleep((tc.states_after[PC] or {}).get("values")) or SNEAK.rolled(tc.save.db, tc.turn):
        return None
    return sneak_prompt(host, tc.save, tc.now_after, tc.turn, "sleep")


def sneak_prompt(host, save, now_min: int, turn: int, kind: str, pre=None):
    """Roll for the sleep that began on `turn` → the warning event, or None. Also used by a faint (death 'live').
    FB8 P5 · `pre` = the hit the skip already rolled (skip_pre) — asked as it is, never rolled twice."""
    SNEAK.mark_rolled(save.db, turn)
    if pre:
        r = pre
    else:
        targets = SNEAK.sleepers(save, now_min, pc_asleep=True)   # WANT W5 · the PC or whoever sleeps beside/near them
        r = SNEAK.roll(save, now_min, turn, targets)
        host.record({"tag": "v2_sneak_roll", "turn": turn, "kind": kind, "hit": r.get("npc"), "target": r.get("target"), "pct": r.get("pct"),
                     "candidates": [[a, c["pct"], c.get("target")] for a, c in SNEAK.candidates(save, now_min, targets)]})
    if not r:
        return None
    from . import reveal as RV
    name = RV.pc_name(save, r["npc"]) or "ใครบางคน"
    tgt = r.get("target") or PC
    tname = None if tgt == PC else (RV.pc_name(save, tgt) or save.name(tgt))
    SNEAK.set_pending(save.db, {"turn": turn, "npc": r["npc"], "name": name, "pct": r["pct"], "kind": kind, "stage": "ask",
                                "target": tgt, "tname": tname})
    return {"type": "sneak_prompt", "turn": turn, "npc": r["npc"], "name": name, "kind": kind, "target": tgt, "tname": tname}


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
    _timed(host, tc, "s0_receive", lambda: s0_receive(host, tc))
    from . import force as FORCE                         # PCFORCE P3 · the typed safe word ends the scene + turns the mode off
    tc.force_safe = bool(FORCE.safe_word_hit(tc.save, tc.player_input, now=getattr(tc, "now_min", 0), turn=tc.turn))
    if tc.force_safe:
        host.record({"tag": "v2_force_safe", "turn": tc.turn, "source": "typed"})
    win = skip_gate(host, tc)
    if win:                                    # 6C.3 · the window first — the turn waits, nothing else is written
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
            + clock_float(host, tc) + cut_floats(tc) + sneak_npc_floats(tc) + sneak_npc_closes(tc)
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
