"""Events and due beats

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
def tick_events(db: Path, game_day: int = 0, cap: int = H.EVENT_BURST_CAP, turn: int = 0,
                shifted: dict = None, release_all: bool = False, now_min: int = None) -> list:
    """Fire events whose in-game countdown has come due, as of the current game_day.
    Day-based model, and since 2026-08-17-daysonly the ONLY model: each event carries due_day (the
    game_day it fires on/after) and fires when game_day >= due_day — so a countdown is measured in
    IN-GAME DAYS (it advances as story time passes, never once per turn). A beat that still carries
    a `due_turn` from before that change keeps it on disk but is no longer fired by it, and the
    oldest per-turn timer (`turns_left`) stopped being read on 2026-08-23 — measured at zero beats
    in every save. Returns the events that fired this turn; apply_events archives them by id.

    Since 2026-08-23-daysgrace the DAY is also the unit a beat is CHASED in, not just the one it
    arrives in: a beat announced today is not announced again until the story's day moves, so how
    hard the world pushes no longer depends on how many turns the player spends inside one day.

    Released a FEW AT A TIME (2026-08-14). Every beat with due_day <= game_day used to be returned
    at once, which was harmless only because in-game time crawled: measured across ten campaigns
    the clock moved ~3 story days per 100 turns and no jump of a week had ever happened. Now that a
    player can state "3 เดือนต่อมา" and get it, the same line would hand the Narrator an entire
    season's plot inside one reply — the whole arc spent in a paragraph. The backlog needs no new
    storage: an unreleased beat stays active with its due_day still in the past, so it comes due
    again next turn and the queue simply drains over the following turns, oldest first. Its grace
    is untouched while it waits (apply_events only counts days a beat was actually announced), so
    nothing expires for having been queued."""
    # A queue row copied from a dated beat must still say what the beat says — a stale copy is how
    # a corrected spine kept firing on the old day. Deliberate reschedules are exempt (see there).
    H.sync_live_spine_days(db)
    p = db / "Events" / "World_Chronicles.json"; wc = H.load_json(p)
    active = wc.get("active_events", [])
    due, dirty = [], False
    # A major beat under pressure fires on a moved clock, and a dormant one does not fire at all.
    # Read here rather than written into the queue so the spine keeps owning the base date.
    shifted = shifted or {}
    # 🕐 `now_min` เพิ่ม 2026-09-05-deadline และวางไว้ **ท้าย signature** โดยตั้งใจ — การเพิ่ม
    #    พารามิเตอร์ *ตรงกลาง* คือสิ่งที่ทำให้ผู้เรียกแบบ positional พังในรอบ cardlane และไฟล์นี้
    #    มีแผลนั้นอยู่แล้วหนึ่งแห่ง. ผู้เรียกที่ไม่ส่งมาจะได้ต้นวัน = พฤติกรรมเดิมเป๊ะทุกไบต์.
    if not isinstance(now_min, int) or isinstance(now_min, bool):
        now_min = int(game_day) * EVENT_MIN_PER_DAY
    for ev in active:
        adj = shifted.get(ev.get("id"))
        if adj and adj.get("asleep"):
            continue                                  # dormant: off the clock until it wakes
        dd = adj.get("due_day", ev.get("due_day")) if adj else ev.get("due_day")
        # 2026-09-05-deadline: การเปรียบเทียบย้ายไป *นาที* แต่ `dd` (วัน) ยังถูกอ่านต่อ เพราะยาม
        # "บีตแกนเรื่องบนวัน 0" ข้างล่างถามเป็นวัน และคำตอบของมันไม่เปลี่ยนไปตามความละเอียด
        _due_m = event_due_min(ev, adj)
        if isinstance(dd, int):
            # ONE CLOCK: the in-game DAY (2026-08-17-daysonly, เจ้านาย's call — and Echo V7's design).
            # A second clock in absolute TURNS used to fire alongside this one, whichever landed
            # first, as a rescue for campaigns whose in-game day never moves. It always won, and
            # winning is what made it wrong: it delivered a real-history spine out of chronological
            # order, on a single frozen in-game date, while every beat's own `due_day` was correct
            # to the day. `due_turn` is still READ FROM DISK by everything that stores it — it is
            # simply no longer a trigger. Nothing is deleted, so this reverses cleanly.
            # 🔑 The consequence is intended and is the whole design: a world moves when its STORY
            # moves. If the player never advances the calendar, nothing on the calendar arrives —
            # and the play screen's "Still to come" panel exists so they can see what they are
            # choosing to leave waiting.
            # ⛔ A SPINE beat sitting on day 0 is not an arrival — it is where the story starts.
            # Measured 2026-08-23 across every save: the only two day-0 spine beats in existence are
            # "Story begins on New Year's Day 2026" and "เริ่มเรื่องปี 4", both of them the author's
            # opening statement written into the beat list because entry_point was left empty (the
            # three Zombie saves fill entry_point and have no day-0 beat at all). The countdown then
            # ordered the Narrator to make "the story begins" HAPPEN, and its own directive leads
            # with "someone arrives" — which is exactly what turned up at the door on turn 1.
            # Narrowed to seeded spine rows on purpose: an event the Auditor creates DURING play
            # with days_left 0 also lands on today's due_day, and on day 0 that is a genuine arrival.
            if dd == 0 and ev.get("kind") == "timeline" and not int(ev.get("created_turn", 0) or 0):
                continue                              # the opening scene already said this
            # 🕐 เทียบเป็น *นาที* ตั้งแต่ 2026-09-05-deadline ⇒ เคาน์ดาวน์ 4 ชั่วโมงถึงกำหนดตอน
            #    บ่ายสาม ไม่ใช่ตอนเที่ยงคืนที่วันเปลี่ยน. สำหรับแถวสเกลวัน (ทุกแถวที่มีอยู่วันนี้)
            #    `due_min = due_day*1440` ⇒ `now_min < due_min` ให้ผลเท่ากับ `game_day < dd` เป๊ะ
            #    ทุกกรณี เพราะ now_min อยู่ในช่วง [game_day*1440, (game_day+1)*1440).
            if _due_m is not None and now_min < _due_m:
                continue
            # Chased once per in-game DAY, not once per turn (see beat_announced_day). Migration for
            # beats that carry the old turn counter: record that they were already chased, as of
            # today, so the count they earned is kept and today does not become an extra push.
            if beat_announced_day(ev) is None and int(ev.get("due_turns", 0) or 0):
                ev["announced_day"]  = game_day
                ev["announced_min"]  = now_min
                ev["announced_days"] = int(ev["due_turns"])
                dirty = True
                continue
            # 🕐 2026-09-05-deadline: ประตูนี้เคยถาม "วันเปลี่ยนหรือยัง" ⇒ ตอนนี้ถาม "ผ่านช่วงห่าง
            #    ของบีตนี้หรือยัง". สำหรับบีตสเกลวัน gap = 1,440 และ announced_min ตกที่ต้นวัน
            #    ⇒ ให้ผลเท่ากับ `beat_announced_day(ev) == game_day` เป๊ะ (ยืนยันด้วย p5_test)
            _last = beat_announced_min(ev)
            if _last is not None and (now_min - _last) < beat_chase_gap_min(ev):
                continue                              # ทวงไปแล้วในรอบนี้ — เวลาต้องเดินก่อน
            due.append(ev)
            continue
        if isinstance(ev.get("due_turn"), int):
            continue                              # a turn-clock beat: kept on the books, never fired
        # 💥 The oldest per-turn timer (`turns_left`) used to be decremented here and fired at zero.
        # Removed 2026-08-23-daysgrace: measured across all 18 saves and 46 stored beats, active and
        # archived, it appears ZERO times — every campaign that could have carried one predates the
        # field or was rebuilt. Keeping a second clock alive for nobody is how `due_turn` came to
        # fire out of chronological order. Rows are NOT deleted; nothing reads the field now.
    if dirty:                                # only rewrite if a beat was migrated off the turn counter
        wc["active_events"] = active
        H.save_json(p, wc)
    def _overdue(e) -> int:
        """How long this beat has been owed, in in-game MINUTES (was days until 2026-09-05-deadline).
        Simply ascending due time — bigger overdue = earlier due. That ordering is the point: it is
        what makes January 1905 arrive before January 1906, and now also what makes a deadline due
        at 09:00 arrive before one due at 15:00 on the same day instead of tying at zero."""
        m = event_due_min(e)
        return (now_min - m) if m is not None else -1
    due.sort(key=lambda e: -_overdue(e))                 # oldest debt first — the story's own order
    if release_all:
        return due                                       # a time skip: the whole backlog, told as news
    try:    room = max(1, int(cap))
    except (TypeError, ValueError): room = H.EVENT_BURST_CAP
    return due[:room]

EVENT_DUE_GRACE_DAYS = 3   # IN-GAME DAYS a due beat stays open before the engine writes it off


def beat_chase_gap_min(ev: dict) -> int:
    """ช่วงห่างของการ *ทวง* บีตนี้ เป็นนาที — 2026-09-05-deadline.

    🔑🔑 **หน่วยที่ทวง ต้องเป็นหน่วยเดียวกับที่ถึงกำหนด** (`pulsarprime_event_days_only`).
    เคาน์ดาวน์ 4 ชั่วโมงที่ถูกทวง *วันละครั้ง* คือเคาน์ดาวน์ที่ไร้ความหมาย — กว่าจะทวงครบ 3 ครั้ง
    ตามที่ `EVENT_DUE_GRACE_DAYS` กำหนด เรื่องเดินไป 3 วันแล้ว ทั้งที่กำหนดส่งยาว 4 ชั่วโมง.

    ช่วงห่างจึงเป็นฟังก์ชันของ **ช่วงชีวิตของอีเวนต์เอง** (`due_min - created_min`) ไม่ใช่ค่าคงที่:
      · ช่วงชีวิต ≥ 1 วัน  → 1,440 นาที = **วันละครั้ง เท่าเดิมเป๊ะ** (เกณฑ์รับของงานนี้)
      · ช่วงชีวิต < 1 วัน  → หนึ่งในสี่ของช่วงชีวิต (ขั้นต่ำ 15 นาที) ⇒ ทวงครบ 3 ครั้งภายในสเกล
                            ของตัวมันเอง
      · ไม่รู้ช่วงชีวิต (แถวเก่าบนดิสก์ที่ไม่มี `created_min`) → 1,440 = **พฤติกรรมเดิม**
        ⛔ ห้ามเดาช่วงชีวิตจาก `created_turn` — เทิร์นเป็น *ที่อยู่* ไม่ใช่การวัดเวลาที่ผ่านไป
           (กฎเดียวกับที่ `beat_announced_day` ตั้งไว้ตอนเลิกใช้ `due_turns`)
    """
    due = event_due_min(ev)
    born = ev.get("created_min")
    if due is None or not isinstance(born, int) or isinstance(born, bool):
        return EVENT_MIN_PER_DAY
    span = due - born
    if span >= EVENT_MIN_PER_DAY:
        return EVENT_MIN_PER_DAY
    return max(15, span // 4) if span > 0 else EVENT_MIN_PER_DAY


def beat_announced_min(ev: dict):
    """นาทีสัมบูรณ์ครั้งล่าสุดที่บีตนี้ถูกทวง — None ถ้าไม่เคย.
    แถวเก่ามีแต่ `announced_day` ⇒ อ่านเป็นต้นวันนั้น (หยาบกว่าแต่ไม่ผิด และไม่ต้องย้ายข้อมูล)."""
    m = ev.get("announced_min")
    if isinstance(m, int) and not isinstance(m, bool):
        return m
    d = ev.get("announced_day")
    return d * EVENT_MIN_PER_DAY if isinstance(d, int) and not isinstance(d, bool) else None

# ─── นาฬิกาของอีเวนต์: ที่เก็บคือ *นาที* ที่แสดงคือหน่วยที่เหมาะ ───────────────────────────────────
# 2026-09-05-deadline. เดิมอีเวนต์มีนาฬิกาเรือนเดียวคือ `due_day:int` ⇒ กำหนดส่งที่เล็กกว่าหนึ่งวัน
# ปัดเป็น 0 ซึ่งสคีมาแปลว่า "ครบกำหนดแล้วเดี๋ยวนี้" ⇒ ยิงทิ้งทันทีที่สร้าง. วัดสดด้วย DeepSeek
# (`tests/countdown/probe_live.py`) แล้วเห็นกับตา: บท "อีกสี่ชั่วโมงจะถึงจุดกระโดด" ⇒ โมเดลตอบ
# `{"type":"deadline","text":"...ในอีก 4 ชั่วโมง","days_left":0}` — **มันเข้าใจ แต่ช่องที่ให้ตอบหยาบ
# เกินกว่าจะพูดสิ่งที่มันเข้าใจ** (บทเรียน `pulsarprime_gameclock` ซ้ำ ลู่เดียวกันคนละชั้น)
#
# 🩸🩸 ทำไมไม่ใส่ทศนิยมลง `due_day` เฉย ๆ: มี **24 จุด**ในไฟล์นี้ถาม `isinstance(due_day, int)` และ
#    `isinstance(0.23, int)` เป็น `False` ⇒ อีเวนต์จะถูกอ่านว่า "ไม่มีนาฬิกา" **หายเงียบทั้ง 24 ทาง
#    ไม่มี error ไม่มีเทสแดง ไม่มีจอเปลี่ยน** — รอยเดียวกับ `[UNSEEN]` เป๊ะ.
#    ⇒ นาทีอยู่ใน**ช่องใหม่** `due_min` · `due_day` เป็น **กระจกเงา** ที่ยังเป็น int เสมอ
#      ⇒ ยาม 24 จุดไม่ต้องแตะสักจุด มันยังตอบคำถามเดิม ("มีนาฬิกาไหม") ได้ถูกต้อง
#
# 🔑 แถวเก่าบนดิสก์ (95 ใบ) **ไม่ต้องย้ายสักแถว** — ไม่มี `due_min` ⇒ เดินทาง fallback `due_day*1440`
EVENT_MIN_PER_DAY = 1440


def _set_event_due(ev: dict, due_min) -> dict:
    """**ตัวเขียนใบเดียว** ของนาฬิกาอีเวนต์ — ทุกที่ที่เคยเขียน `ev["due_day"]` ตรง ๆ ต้องผ่านตัวนี้.

    เขียน `due_min` แล้วสะท้อน `due_day = due_min // 1440` เสมอ ⇒ สองช่องขัดกันไม่ได้เชิงโครงสร้าง
    (บทเรียน `pulsarprime_spine_day_derive`: กฎเดียวกันเขียนสองฝั่ง ต้องแก้พร้อมกัน — ทางที่ไม่ต้อง
    แก้พร้อมกันคือมีคนเขียนคนเดียว). `due_min=None` = อีเวนต์ไร้นาฬิกา ⇒ ล้างทั้งคู่."""
    if due_min is None:
        ev.pop("due_min", None); ev.pop("due_day", None)
        return ev
    m = max(0, int(due_min))
    ev["due_min"] = m
    ev["due_day"] = m // EVENT_MIN_PER_DAY
    return ev


_DUE_IN_UNIT_MIN = {"minute": 1, "minutes": 1, "min": 1, "hour": 60, "hours": 60, "hr": 60,
                    "day": 1440, "days": 1440, "week": 10080, "weeks": 10080,
                    "month": 43200, "months": 43200, "year": 525600, "years": 525600}


def _due_in_min(din):
    """`{n:number,unit:"hours"}` → นาที. คืน None เมื่ออ่านไม่ออก = **อีเวนต์ไร้นาฬิกา ไม่ใช่ 0**.

    🔑 หลัก GameClock: โมเดลส่ง *ป้าย* (จำนวน+หน่วย) เครื่องเป็นเจ้าของ *อัตรา*. เหตุผลที่ช่องนี้
       ต้องรับ `n` เป็นทศนิยมได้ ทั้งที่ `due_min` เก็บ int: ความละเอียดอยู่ที่ *ผลลัพธ์เป็นนาที*
       ไม่ใช่ที่ตัวเลขที่โมเดลพิมพ์ — "ครึ่งชั่วโมง" ควรได้ 30 ไม่ใช่ถูกปัดทิ้ง.
    ⛔ ปฏิเสธค่าติดลบ (กำหนดส่งในอดีตไม่ใช่เคาน์ดาวน์) และ `bool` (`True` เป็น int ใน Python)."""
    if not isinstance(din, dict):
        return None
    n, u = din.get("n"), str(din.get("unit") or "").strip().lower()
    if isinstance(n, bool) or not isinstance(n, (int, float)) or n < 0:
        return None
    per = _DUE_IN_UNIT_MIN.get(u)
    return int(round(n * per)) if per else None


def event_due_min(ev: dict, adj: dict = None):
    """**ตัวอ่านใบเดียว** — คืนนาทีสัมบูรณ์ที่อีเวนต์นี้ถึงกำหนด หรือ None เมื่อไร้นาฬิกา.

    `adj` คือแถวปรับจาก Showrunner (`shifted`) ซึ่งพูดภาษา *วัน* ⇒ ต้องชนะเป็นวัน แล้วแปลงลงนาที
    ที่ต้นวัน — เท่ากับพฤติกรรมเดิมเป๊ะ.
    ⚠️ ลำดับความสำคัญ: adj.due_day > ev.due_min > ev.due_day*1440. `due_min` ชนะ `due_day` เพราะ
       มันละเอียดกว่า และ `_set_event_due` การันตีว่าสองค่านี้ตรงกันเสมอเมื่อมันมาจากเรา."""
    if adj and isinstance(adj.get("due_day"), int):
        return adj["due_day"] * EVENT_MIN_PER_DAY
    m = ev.get("due_min")
    if isinstance(m, int) and not isinstance(m, bool):
        return m
    d = ev.get("due_day")
    if isinstance(d, int) and not isinstance(d, bool):
        return d * EVENT_MIN_PER_DAY
    return None

def beat_announced_day(ev: dict):
    """Which in-game day this beat was last announced on — None if it never has been.

    💥 2026-08-23-daysgrace. This used to be a count of play TURNS (`due_turns`), and that made the
    pressure to deliver a beat a function of how fast the player types. Measured on Spider Man 2:
    p1 came due on day 0 and was pushed at the Narrator on three consecutive turns while the in-game
    clock never left day 0 — the second and third carrying the harder "OVERDUE … Bring it into the
    scene now" wording. เจ้านาย's rule is the one already written into npc_plan_nudges: turn numbers
    are ADDRESSES, never a measure of elapsed time. A beat is owed in days, so it is chased in days.

    A beat announced today is not announced again today, however many turns today lasts. When the
    story's day finally moves, it is chased again — and after EVENT_DUE_GRACE_DAYS separate days it
    is written off, exactly as the turn counter used to do, in the unit that means something.

    Legacy `due_turns` from before this change is migrated on sight (tick_events), not read here:
    it says the beat WAS announced but not on which day, and inventing a day it was announced on is
    the kind of parallel number this project keeps paying for."""
    d = ev.get("announced_day")
    return d if isinstance(d, int) else None

def beat_announced_days(ev: dict) -> int:
    """How many separate in-game days this beat has been chased on."""
    try:
        return max(0, int(ev.get("announced_days", 0) or 0))
    except (TypeError, ValueError):
        return 0

# ─── The three news tiers of a beat the player skipped past (2026-08-16, plan §7.2) ──────────────
# เจ้านาย's rule: a beat the clock ran past is TOLD, not played — "ผ่านการบอกเล่า ข่าว หรืออะไรก็ตาม
# ที่จะไม่กระทบตรงๆ หรือหากกระทบตรงๆ ก็ควรจะตั้งไปเลยว่าแก้ไขเฉพาะหน้าอะไรไปบ้าง". How close it lands
# is decided HERE, from `cast` + `impact` + who is in the room, because those are things the engine can
# read; asking the model to rate its own closeness is the `action_minutes` mistake in a new costume.
#
# ⚠️ Honest limit: a spine beat carries no location field, so "the PC was where it happened" is
# approximated by cast overlap — with the PC (tier 3) or with someone standing in the room (tier 2).
# A large beat is tier 2 regardless: a war changes the conditions of a life that is not named in it.
NEWS_DISTANT, NEWS_AMBIENT, NEWS_DIRECT = 1, 2, 3

def _name_hits(cast: list, names: set) -> bool:
    """Does this beat's cast name anyone in `names`? Loose on both sides because a spine written by
    an author says "เรนะ" where the roster says "เรนะ วาร์คเนอร์" — but never on one or two characters,
    where containment starts matching by accident."""
    for c in cast:
        c = str(c or "").strip().casefold()
        if len(c) < 2:
            continue
        for n in names:
            if not n or len(n) < 2:
                continue
            if c == n or (len(c) >= 3 and c in n) or (len(n) >= 3 and n in c):
                return True
    return False

def event_news_tier(detail: dict, ev: dict, pc_names: set, scene_names: set) -> int:
    """Which of the three tiers a skipped-past beat lands in. `detail` is the spine beat (may be
    empty for an emergent event); `ev` is the live countdown row, which always has `impact`."""
    cast = [c for c in ((detail or {}).get("cast") or []) if str(c or "").strip()]
    if pc_names and _name_hits(cast, pc_names):
        return NEWS_DIRECT
    if str(ev.get("impact") or (detail or {}).get("impact") or "medium").strip().lower() == "large":
        return NEWS_AMBIENT
    if scene_names and _name_hits(cast, scene_names):
        return NEWS_AMBIENT
    return NEWS_DISTANT

_NEWS_LINE = {
    NEWS_DISTANT: ("This one did NOT touch the PC: deliver it only as REPORT — news, hearsay, a "
                   "notice, a trace left behind. Do not stage it as a scene and do not place the PC "
                   "anywhere near it."),
    NEWS_AMBIENT: ("This one changed the conditions the PC lives in without happening TO them: "
                   "deliver it as report, then name the part of it that is still there now — what "
                   "the street, the price, the mood, the rules look like today because of it."),
    NEWS_DIRECT: ("The PC lived through this one. State plainly WHAT THEY DID to get through it — "
                  "the practical, immediate handling, in one or two clauses. ⛔ rule[1] still stands "
                  "absolute: you may report the ACTION the skipped time contained, never how the PC "
                  "FELT about it and never a choice that is still open to them now. The player handed "
                  "you this stretch of time; they did not hand you their character."),
}

def event_due_cues(due: list, db: Path, skipped: bool = False, turn: int = 0) -> list:
    """Turn the events that came due THIS turn into Narrator cues — in the engine's own voice.

    Every other thing the engine knows, the engine says itself (PC_APPEARANCE, STATUS_ACTIVE,
    RETURNED, TIME_GAP…): the cue is composed here and appended to directors_briefing.signals.
    The countdown was the one exception in the whole system — a due event was handed to the
    Auditor and reached the story ONLY if the model volunteered a cue of its own. It did not: on
    the first beat that ever came due on a real save (a1 "รามมาเคาะประตู", day 1, turn 27) the
    Auditor answered event_updates{new:[],resolve:[]} with no signal, apply_events archived the
    beat the same turn, and the word "ราม" never appeared in the prose. Nothing reported it.

    Repeats once per in-game DAY while the beat is due and unresolved (up to EVENT_DUE_GRACE_DAYS
    of them — 2026-08-23-daysgrace, so a slow player is never chased harder than a fast one), because
    one announcement measurably was not enough — but the SECOND wording is different: it says the
    beat is overdue and tells the Narrator not to replay it if the previous turn already did. The
    caller drops anything the Auditor resolved THIS turn, so a beat that landed goes quiet at once
    instead of being announced again while it is on its way to the archive.

    An AUTHOR spine may spend its detail freely — the author wrote those words themselves. A CODEX
    spine may NOT: seed_timeline_events deliberately seeds the title alone and leaves the outcome
    in the spine, so quoting the spine here would hand the player the ending of the story they are
    playing to find out."""
    if not due:
        return []
    detail = {}
    tl = H.load_timeline(db)
    if tl.get("origin") == "author":                   # the author's own notes — no spoiler to keep
        detail = {e["id"]: e for e in tl.get("events", [])
                  if isinstance(e, dict) and e.get("id")}
    # Tiering needs the cast of EVERY beat, spoiler rules or not: `cast` is a list of names, not the
    # outcome, so reading it to decide how close the news lands leaks nothing a codex spine is hiding.
    cast_of = {e["id"]: (e.get("cast") or []) for e in tl.get("events", [])
               if isinstance(e, dict) and e.get("id")}
    pc_names, scene_names = set(), set()
    if skipped:
        _pc = str(((H.load_json(db / "PC" / "02_Mental.json").get("profile") or {}).get("name")
                   or "")).strip().casefold()
        pc_names = {_pc} if _pc else set()
        for _nid in H._in_scene_ids(db, turn):
            _n = str(H.load_json(db / "NPCs" / _nid / "Profile.json").get("name") or "").strip().casefold()
            if _n:
                scene_names.add(_n)
    cues = []
    for ev in due:
        text = str(ev.get("text") or "").strip()
        if not text:
            continue
        d = detail.get(ev.get("id")) or {}
        bits = ""
        if str(d.get("summary") or "").strip():
            bits += f" Author's note: {str(d['summary']).strip()}"
        _cast = [str(c).strip() for c in (d.get("cast") or []) if str(c).strip()][:8]
        if _cast:
            bits += f" Involves: {', '.join(_cast)}."
        if skipped:
            tier = event_news_tier({"cast": cast_of.get(ev.get("id")) or [], **d}, ev,
                                   pc_names, scene_names)
            cues.append(
                f"EVENT_PASSED[{text}|{ev.get('impact','medium')}] — this beat of the world's calendar "
                f"came due DURING the stretch of time that was just skipped. It already happened; it is "
                f"history now, not something arriving. {_NEWS_LINE[tier]}{bits}")
            continue
        if beat_announced_days(ev):                    # chased on an earlier DAY, still not concluded
            cues.append(
                f"EVENT_DUE[{text}|{ev.get('impact','medium')}] — OVERDUE: this beat came due on an "
                f"earlier DAY and the story has not yet let it happen. Bring it into the scene now."
                f"{bits} If the previous turn ALREADY played it out, do not repeat it — carry its "
                f"consequences forward instead. Never write the PC's reaction.")
        else:
            cues.append(
                f"EVENT_DUE[{text}|{ev.get('impact','medium')}] — a beat of this world's own calendar "
                f"has come due today; let it ENTER the scene this turn as something that happens around "
                f"the PC, woven into the world naturally and never announced as a notice.{bits} "
                f"The player still chooses how to respond — never write the PC's reaction.")
    return cues

EVENT_DUE_DIRECTIVE = (
    "[WORLD_CALENDAR] A scheduled beat of this world has come due THIS TURN — it is named in a "
    "brief.signals entry beginning EVENT_DUE[...]. This is the world's own calendar, written by "
    "the author before play began: it is NOT a suggestion and NOT deferrable to a later turn. "
    "Resolve the player's stated action first, then let the beat LAND inside this same turn — "
    "through the world and the people in it (someone arrives, something is heard, seen, or "
    "changes), never as narrator exposition and never as an announcement. It is not a plot hook "
    "that steers the player: it simply happens, and the player remains free to respond however "
    "they choose. Do NOT write, decide, or script the PC's reaction to it — rule[1] stands "
    "absolute. If the scene is mid-crisis, let the beat enter the edges of that crisis rather "
    "than replacing it.")

EVENT_PASSED_DIRECTIVE = (
    "[WORLD_CALENDAR — TIME ALREADY PASSED] Beats of this world's calendar came due DURING the "
    "stretch of story time that was just skipped. They are named in brief.signals entries beginning "
    "EVENT_PASSED[...], each carrying its own instruction for how close it lands. They are HISTORY, "
    "not arrivals: none of them may be staged as a scene happening now, and none may be deferred to "
    "a later turn either — the clock is past them, so a beat left unsaid is a hole in the world. "
    "Deliver the whole set as the aftermath the PC returns to: what is being said, what changed, what "
    "is still standing. Length is not the point — a distant beat may be one clause. Then get back to "
    "the present scene, which is where the turn actually happens. ⛔ rule[1] is untouched by any of "
    "this: reporting what the PC DID across skipped time is allowed because the player handed that "
    "time over, but their feelings, their opinions, and any decision still open to them are not "
    "yours to write.")

def event_due_directive(cues: list) -> str:
    """Promote the due-beat out of brief.signals into a system message of its own.

    Same reasoning as peak_directive, and the same measurement behind it: signals[] is introduced
    to the Narrator as "engine/world cues … weave each ONE into the scene naturally when present",
    which is the register of something optional. Live on a real save (fixture of Zombie Apocalypse
    2, turn 58) the engine cue was delivered correctly and DeepSeek still wrote the turn without
    it. A beat the author put on the calendar is not a nudge, so it does not travel in the nudge
    channel. It stays in signals as well — that is where its detail lives, and the directive is
    what gives it standing.

    Two directives, never one and never both: a beat arriving NOW must land in this scene, a beat the
    clock already ran past must not be staged at all. Handing the Narrator both instructions in the
    same turn is the plotclock scar exactly — two rules that are each correct and cancel each other."""
    cues = cues or []
    if any(str(c).startswith("EVENT_PASSED[") for c in cues):
        return EVENT_PASSED_DIRECTIVE
    return EVENT_DUE_DIRECTIVE if any(str(c).startswith("EVENT_DUE[") for c in cues) else ""

def apply_events(eu: dict, due: list, db: Path, turn: int, game_day: int = 0, delivered: bool = True,
                 now_min: int = None):
    """Add new events; resolve/expire events by moving active->archived (permanent, never deleted).
    Countdowns are in IN-GAME DAYS: a new event's days_left (days from now until due) is anchored
    to an absolute due_day (game_day + days_left) so it fires by the in-game calendar.

    A due event is NOT closed the moment it comes due. It used to be — every id in `due` went
    straight to archived:"expired" whether or not anything had happened — which meant a beat the
    model stayed silent about was deleted on the spot, once, with no retry and no trace. It now
    keeps its place for EVENT_DUE_GRACE_DAYS announced IN-GAME DAYS: the engine announces it on the
    first (event_due_cues), and the story has the days after that to let it land and put the id in
    resolve=[]. `delivered` is false on any turn the cue could not be spoken (OOC, not playing) —
    such a turn must neither consume the grace nor expire the beat, or a countdown could come due
    while the player was chatting out of character and be gone before play resumed.

    💥 The grace was counted in TURNS until 2026-08-23-daysgrace, which made the world push harder
    at a player who writes slowly: three pushes on one in-game morning, the last two of them the
    hard OVERDUE wording. Only tick_events can hand a beat over now, and only on a day it has not
    already been chased on, so a day is spent here at most once no matter how long it lasts."""
    p = db / "Events" / "World_Chronicles.json"; wc = H.load_json(p)
    active   = wc.get("active_events", [])
    archived = wc.get("archived_events", [])
    _known = {e.get("id") for e in active if isinstance(e, dict) and e.get("id")}
    for ev in (eu.get("new") or []):
        if not isinstance(ev, dict) or not ev.get("text"):
            continue
        ev.setdefault("id", H._safe_name(ev["text"])[:18] + f"_{turn}")
        ev.setdefault("status", "active"); ev.setdefault("created_turn", turn)
        # นาทีที่อีเวนต์เกิด — ตัวตั้งต้นของ "ช่วงชีวิต" ที่ beat_chase_gap_min ใช้คิดจังหวะทวง.
        # แถวเก่าไม่มีคีย์นี้และไม่ต้องมี: ไม่มี ⇒ ทวงวันละครั้งแบบเดิม
        if isinstance(now_min, int) and not isinstance(now_min, bool):
            ev.setdefault("created_min", now_min)
        # 🩸🩸 R7 (2026-09-03-countdown P1): `due_day` ที่ *โมเดลส่งมาเอง* ไม่มีที่มา และเคยชนะ
        #    `days_left` เพราะเงื่อนไข `"due_day" not in ev`. สคีมาไม่เคยขอ `due_day` เลยสักที่
        #    (Core/70_events_time.txt ขอแต่ `days_left` = จำนวนวัน *นับจากนี้*) — แต่วัดจากล็อกจริง
        #    อีเวนต์ที่โมเดลสร้างระหว่างเล่น 4 ใบ ส่ง `due_day` ดิบมา **3 ใบ · ส่ง `days_left` 0 ใบ**
        #    ⇒ ทางแปลงข้างล่างนี้ไม่เคยได้ทำงานเลยแม้แต่ครั้งเดียว.
        #    ที่แย่กว่าคือความหมายมันกลับกัน: โมเดลคิดเป็น "อีกกี่วัน" แต่ช่องนี้เก็บ "วันที่เท่าไหร่" ⇒
        #    `due_day:3` บนวันที่ 1 อาจแปลว่าวันที่ 4 หรือวันที่ 3 ก็ได้ ไม่มีใครรู้ (`ไปเล่นตรงนู้น`
        #    เก็บ `due_day:999` บน `game_day:1` = ไม่มีวันยิง).
        #    🔑 เจ้าของ *อัตรา* คือเครื่อง โมเดลส่งได้แค่ *ป้าย* — หลักเดียวกับ GameClock ทั้งลู่
        #    ⛔ ไม่มี days_left ⇒ เป็นอีเวนต์ไร้นาฬิกา (สคีมาอนุญาต: null=open-ended) ไม่ใช่เดาวันให้
        _minted = ev.pop("due_day", None)              # โมเดลไม่มีสิทธิ์ตั้งวันสัมบูรณ์
        ev.pop("due_min", None)                       # ...และไม่มีสิทธิ์ตั้งนาทีสัมบูรณ์เช่นกัน
        _din = ev.pop("due_in", None)                 # 2026-09-05-deadline: {n,unit} = ป้าย ไม่ใช่อัตรา
        dl = ev.pop("days_left", None)                # สคีมาเก่า: days from now (ยังรับอยู่)
        if isinstance(dl, bool):
            dl = None                                 # `True` เป็น int ใน Python — ไม่ใช่จำนวนวัน
        _span = _due_in_min(_din)
        if _span is not None:
            # 🕐 ช่วงที่ *เล็กกว่าหนึ่งวัน* ยึดจาก **ตอนนี้** (บ่ายสามบวกสี่ชั่วโมง = หนึ่งทุ่ม) ·
            #    ช่วงที่เป็นวันเต็มยึด **ต้นวัน** เหมือนของเดิมทุกไบต์ ⇒ เกณฑ์รับ "สเกลวันต้องเท่าเดิม"
            #    ยังจริง ในขณะที่สเกลชั่วโมงได้ความละเอียดที่มันต้องการ
            _base = (now_min if isinstance(now_min, int) and not isinstance(now_min, bool)
                     else game_day * EVENT_MIN_PER_DAY)
            if _span >= EVENT_MIN_PER_DAY:
                _set_event_due(ev, game_day * EVENT_MIN_PER_DAY + _span)
            else:
                _set_event_due(ev, _base + _span)
        elif isinstance(dl, int):
            # 🕐 สเกลวันยึด *ต้นวัน* เหมือนเดิมเป๊ะ (ไม่ใช่ "อีก N×1440 นาทีจากตอนนี้") — เกณฑ์รับ
            #    ของงานนี้คือ "อีเวนต์สเกลวันต้องให้ผลเท่าเดิมทุกไบต์" และของเดิมยิงตอนวันเปลี่ยน
            _set_event_due(ev, (game_day + max(0, dl)) * EVENT_MIN_PER_DAY)
            # 🩸 รอย R7 กลับด้าน: คราวนี้ *เราต้องรู้* ว่าโมเดลย้ายมาใช้ช่องใหม่หรือยัง. ทางเก่ายัง
            #    ทำงานได้ (ไม่ใช่ทางตาย) แต่ทุกครั้งที่มันถูกใช้ = โมเดลยังพูดภาษาวัน ⇒ จดไว้ให้เห็น
            _swallow("events.due_in_legacy",
                     ValueError(f"โมเดลยังส่ง days_left={dl!r} (สคีมาเก่า) บน {ev.get('id')!r} "
                                f"แทน due_in — ทางแปลงเก่ารับไว้แล้ว แต่หน่วยหยาบเป็นวัน"))
        elif _minted is not None:
            _swallow("events.due_day_minted",
                     ValueError(f"โมเดลส่ง due_day={_minted!r} มาเองบน {ev.get('id')!r} "
                                f"(game_day={game_day}) — ปฏิเสธ เพราะสคีมาขอ due_in เท่านั้น"))
        # `feeds` (2026-08-16, plan §9.7): the Auditor is the only core that can create a future
        # event during play, and until now it had no way to say that the thing it just set in motion
        # is a step toward something already on the clock. Kept to ids that EXIST and are not the
        # event itself — beat_edges drops both anyway, but a line stored on disk that the engine
        # silently ignores is the state the spine work spent a round removing.
        _f = [str(f).strip() for f in (ev.get("feeds") or []) if str(f).strip()]
        _f = [f for f in dict.fromkeys(_f) if f in _known and f != ev["id"]][:H.SPINE_MAX_FEEDS]
        if _f:
            ev["feeds"] = _f
        else:
            ev.pop("feeds", None)
        active.append(ev)
    resolve = set(eu.get("resolve") or [])
    due_ids = {e.get("id") for e in due}
    still = []
    for ev in active:
        _id = ev.get("id")
        if _id in resolve:                            # the scene concluded it — close it, whatever its clock
            ev["status"] = "resolved"; ev["closed_turn"] = turn
            archived.append(ev); continue
        if _id in due_ids and delivered:              # due, and this turn could actually carry it
            # Counted in in-game DAYS (2026-08-23-daysgrace). tick_events only hands a beat over on
            # a day it has not already been announced on, so reaching here IS a new day for it —
            # and a player who spends thirty turns inside one morning is chased exactly once.
            ev["announced_day"]  = game_day
            ev["announced_min"]   = now_min if isinstance(now_min, int) else game_day * EVENT_MIN_PER_DAY
            ev["announced_days"] = beat_announced_days(ev) + 1
            ev.pop("due_turns", None)                 # the turn counter it replaces, off the books
            if ev["announced_days"] >= EVENT_DUE_GRACE_DAYS:   # given its days to land — let it go
                # "delivered", NOT "expired". The engine knows exactly one thing here: it announced
                # the beat to the Narrator on EVENT_DUE_GRACE_DAYS separate days. Whether the story
                # concluded it is the Auditor's to say, via resolve=[], and measured live it often does not say
                # — on the fixture run the beat played out in full across two turns and resolve
                # stayed empty. Writing "expired" then would put "nobody ever did this" in the one
                # permanent record of it, which is how the countdown's real failure went unnoticed
                # for two beats. An outcome the engine cannot observe does not get asserted.
                ev["status"] = "delivered"; ev["closed_turn"] = turn
                archived.append(ev); continue
        still.append(ev)
    wc["active_events"] = still; wc["archived_events"] = archived
    H.save_json(p, wc)

def _events_view(active: list, game_day: int, turn: int = 0, now_min: int = None) -> list:
    """A prompt-facing view of active events for the Auditor: annotate each with days_left
    (in-game days until due, derived from due_day and the current game_day), hide the absolute
    due_day anchor, sort soonest-first, and cap the list. Storage keeps due_day; the Auditor
    reasons in relative days both ways — it reads days_left here and emits days_left when it
    creates a new event.

    `due_day` is hidden because it is an ABSOLUTE engine number and the model's whole side of this
    contract is relative. `due_turn` is hidden OUTRIGHT (2026-08-17-daysonly) and `turns_left` is no
    longer read at all (2026-08-23-daysgrace, measured at zero beats in every save): showing either
    would hand the model a countdown that will never reach zero and invite it to reason about a
    clock the engine has stopped reading. The DAY is the only unit that crosses this line."""
    def _days_left(e):
        dd = e.get("due_day")
        if isinstance(dd, int):
            return max(0, dd - game_day)
        tl = None
        return tl if isinstance(tl, int) else None
    _now = int(game_day) * EVENT_MIN_PER_DAY if now_min is None else int(now_min)
    out = []
    for e in active:
        if not isinstance(e, dict):
            continue
        v = dict(e)
        v.pop("due_day", None); v.pop("due_turn", None); v.pop("due_min", None)
        dl = _days_left(e)
        if dl is not None:
            v["days_left"] = dl
        # 🕐 2026-09-05-deadline: Auditor เห็นเวลาที่เหลือเป็น *นาที* ด้วย ⇒ มันตอบ due_in ที่
        #    ละเอียดกว่าวันได้อย่างมีที่อ้างอิง. `days_left` คงไว้ — ถอดออกคือเปลี่ยนสองอย่างพร้อมกัน
        _m = event_due_min(e)
        if _m is not None:
            v["left_min"] = max(0, _m - _now)
        out.append(v)
    out.sort(key=lambda e: e["left_min"] if isinstance(e.get("left_min"), int)
             else (e["days_left"] * EVENT_MIN_PER_DAY
                   if isinstance(e.get("days_left"), int) else 9999 * EVENT_MIN_PER_DAY))
    return out[:15]
