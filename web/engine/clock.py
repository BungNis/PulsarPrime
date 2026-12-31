"""GameClock — the single authority over in-game time (extracted 2026-07-22).

In-game time used to be scattered with no owner: the Auditor's time_passed was applied ad-hoc
in app.apply_date, the clock wrapped at midnight WITHOUT carrying the day (sleep through the
night → the clock shows morning but game_day never moved, so wound-healing clocks and event
due-days silently stalled), and a collapse narrated "hours pass" while the clock stood still.
This module owns the state and the one write gate.

  state (lives in the campaign's Turn_Index.json — keys unchanged, no migration needed):
    game_day   — elapsed story days; drives event due_day + wound-healing clocks
    game_clock — in-game time of day in minutes 0..1439 (a new campaign starts 08:00)
    game_date  — optional ISO calendar (the cfg["ingame_date"] feature); "" when off/unset

  write gate:  clock_advance() — ALL elapsed time flows through here; hours that cross
               midnight carry into game_day, and the calendar (when on) moves in step.
               clock_anchor() — explicit calendar anchoring: validated, never backward.
  readers:     clock_day / clock_minutes / ingame_time_str / ingame_date_str — every
               consumer asks here instead of picking raw index keys apart.

Depends only on the stdlib → importable by app.py and every engine module, no cycles
(same bottom-of-the-stack rule as storage.py).
"""
import re
from datetime import datetime, timedelta

CLOCK_START_MIN = 480     # 08:00 — a fresh campaign wakes in the morning
COLLAPSE_HOURS  = 12      # blackout length when the PC collapses at hp 0 (wake next turn)

# ─── Base-rate pacing (2026-07-25) ───────────────────────────────────────────────────────────────
# The clock used to stall for whole campaigns (54 turns → still Day 1 08:00) because the ONLY way
# time could move was the Auditor guessing an integer `hours`: scene-scale time (5–45 min) has no
# representation in whole hours, so it rounded to 0 and the world froze. The engine now OWNS the
# rate and the Auditor only supplies a CATEGORY (categorical labels are far more stable than
# numbers across models). Defaults are cfg keys → tunable live, no restart.
# 2026-11-09 NODETIME · the director now names the minutes (`act.min`) and the ladder is only the fallback.
# Measured on a real save (ห้องเหงาๆ, 84 turns): 67 of them cost exactly the old beat rate (8 min) — a
# head-pat, a thrust and a whole conversation all priced the same, and ten small beats added up to an
# hour and a half. The six rungs below are the numbers the director falls back to when it sends no min:
# none 0 · touch 1 · beat 5 · scene 10 · task 20 · long 60.
BASE_ACTION_MIN  = 5      # time_base_action_min  — an ordinary action/conversation turn ("beat")
ACTION_FLOOR_MIN = 1      # time_action_floor_min — a one-minute beat must be able to cost one minute
ACTION_CAP_MIN   = 120    # time_action_cap_min   — cap on an over-eager action cost
SKIP_GAP_HOURS   = 3      # fallback: this much elapsed time (or more) reads as a deliberate skip

# ─── Long-range units (2026-08-14) ───────────────────────────────────────────────────────────────
# time_passed carried {days,hours} and nothing else. Measured across 1,053 logged turns on ten real
# campaigns the model never once sent another key — a model sends what the schema shows it — so a
# span shorter than an hour or longer than a day could not be expressed AT ALL, and the attempt
# failed silently (see time_span_min). Months and years fold into days at these engine-owned rates.
# They are DELIBERATELY not calendar-exact: the whole clock is one unit (minutes) from the gate to
# the TIME_GAP nudge, which is the property that keeps what the gate advances and what apply_pacing
# reports from ever drifting apart. A month that is 30 days instead of 28 or 31 costs the fiction
# nothing; two clocks that disagree about how much time passed cost it everything.
MONTH_DAYS = 30
YEAR_DAYS  = 365

# ─── Categorical action cost (2026-07-28 · widened 2026-11-09) ───────────────────────────────────
# The first cut asked the Auditor for `action_minutes` — a NUMBER — for turns that plausibly run
# long. It came back 0 on all 22 live turns, including a turn deliberately baited with "repair the
# whole cooling system": the clamp was right, nothing ever fed it. The cost hint therefore became
# categorical: the model names the SIZE of the action and the engine prices it. 2026-11-09 kept that
# ladder but widened it to six rungs AND asked for the number again (`act.min`, 0-120), because a
# four-rung ladder priced every small beat the same and real play drifted fast. The number wins when
# present (action_minutes_of below); the rung is the fallback when the model sends none.
SCALE_TOUCH_MIN = 1       # time_scale_touch_min — one small move (a touch, a kiss, a single thrust)
SCALE_SCENE_MIN = 10      # time_scale_scene_min — a small scene
SCALE_TASK_MIN  = 20      # time_scale_task_min  — one sustained piece of work (a meal, a repair)
SCALE_LONG_MIN  = 60      # time_scale_long_min  — an absorbing stretch (overhaul, a long march)
SCALE_ALIASES = {"none": "none", "nothing": "none", "observe": "none", "observation": "none",
                 "touch": "touch", "tap": "touch", "instant": "touch", "moment": "touch", "tiny": "touch",
                 "beat": "beat", "short": "beat", "quick": "beat", "normal": "beat",
                 "scene": "scene", "exchange": "scene", "conversation": "scene",
                 "task": "task", "medium": "task", "work": "task",
                 "long": "long", "extended": "long", "major": "long"}

# ─── Time-of-day anchors for skips (2026-07-28) ──────────────────────────────────────────────────
# A skip priced only in {days,hours} lands wherever the arithmetic drops it: "sleep and wake next
# morning" came back as days=1 → exactly +24h, so a PC who turned in at 10:08 woke at 10:08, not in
# the morning. When the fiction names the time it lands ON, the engine advances to the NEXT
# occurrence of that time instead of adding a coarse number. Minutes since midnight; cfg key
# `time_anchors` overrides any of them ("06:30" or plain minutes).
TIME_ANCHORS = {"dawn": 300, "morning": 420, "noon": 720, "afternoon": 840,
                "evening": 1140, "night": 1320, "midnight": 0}
# Tolerant synonyms, incl. Thai — the labels come from a model prompted in English while the table
# is played in Thai, so drift into either wording resolves rather than falling back to raw numbers.
ANCHOR_ALIASES = {"sunrise": "dawn", "daybreak": "dawn", "sunup": "dawn", "รุ่งเช้า": "dawn",
                  "รุ่งสาง": "dawn", "เช้าตรู่": "dawn", "ฟ้าสาง": "dawn",
                  "midday": "noon", "lunch": "noon", "เที่ยง": "noon", "เช้า": "morning",
                  "เที่ยงวัน": "noon", "สาย": "morning",
                  "sunset": "evening", "dusk": "evening", "nightfall": "evening",
                  "เย็น": "evening", "ค่ำ": "evening", "บ่าย": "afternoon",
                  "late night": "night", "bedtime": "night", "กลางคืน": "night",
                  "ดึก": "night", "กลางดึก": "night",
                  "เที่ยงคืน": "midnight",
                  # TSKIP 10-19 · the words a narrating player lands a jump on (real saves: "จนมืดค่ำ" · "ฟ้าสว่าง")
                  "เช้ามืด": "dawn", "ย่ำรุ่ง": "dawn", "ฟ้าสว่าง": "dawn", "พระอาทิตย์ขึ้น": "dawn",
                  "มืดค่ำ": "evening", "พลบค่ำ": "evening", "โพล้เพล้": "evening", "ฟ้ามืด": "evening",
                  "พระอาทิตย์ตกดิน": "evening", "พระอาทิตย์ตก": "evening", "ตะวันตกดิน": "evening",
                  "ตกเย็น": "evening", "ตกค่ำ": "evening", "ตกดึก": "night", "คืนนั้น": "night",
                  "morning": "morning", "afternoon": "afternoon", "evening": "evening", "night": "night",
                  "dawn": "dawn", "noon": "noon", "midnight": "midnight"}

# ─── ช่วงเวลาของวัน — ตัวแปลงกลับด้านของ TIME_ANCHORS (2026-08-28-daypart · P5a) ─────────────
# 💥 นาฬิกาบอกได้แค่ `0812` ตอนเล่น. คำว่า "เช้า" มีอยู่ในเครื่องนี้ **เทิร์นเดียว** — ตอนตั้งฉากเปิด
#    (app.py `start_time`) แล้วก็หายไปตลอดกาล ⇒ ผู้เล่าต้องตีความเลขเอาเองทุกเทิร์น และกิจวัตรของ NPC
#    (P5b/P5c) ไม่มีอะไรให้ยึดเลยว่า 0300 คือเวลาที่คนปกติหลับอยู่
#
# 🔑🔑 **ตารางเดิมคือตารางเดียวกัน อ่านกลับทาง** — TIME_ANCHORS แปลคำ→นาที มาตั้งแต่ 07-28 และ
#      `start_time` ก็รับคำชุดนี้เป๊ะ ๆ. ถ้าเขียนเกณฑ์ใหม่ที่นี่ เครื่องจะมีนิยามของคำว่า "เย็น" สองชุด
#      แล้ววันหนึ่งจะเลื่อนไม่พร้อมกัน — รูปเดียวกับ due_day ที่วิ่งคู่ game_day (5 รอบกว่าจะขุดออก)
#      และรูปเดียวกับคำไทยบนจอที่ดริฟต์จากคอลัมน์ในตาราง (needs_ui U4.3)
# ⇒ ที่นี่จึงไม่มีเลขของตัวเองสักตัว: มันเรียงจุดยึดตามเวลา แล้วตอบว่า "ผ่านจุดไหนมาล่าสุด"
def daypart(index: dict, cfg: dict = None) -> str:
    """ช่วงเวลาของวันตอนนี้ เป็นคำชุดเดียวกับที่ `start_time` ใช้ — dawn|morning|noon|…

    ตอบจากจุดยึดที่ *ผ่านมาล่าสุด*: 05:00 เป็นต้นไปคือ dawn จนกว่าจะถึง 07:00 ที่กลายเป็น morning.
    ก่อนจุดยึดแรกของวัน (00:00-04:59) วนกลับไปหาจุดสุดท้ายของเมื่อวาน ซึ่งคือ `night` — และนั่นถูก
    แล้วตามที่คนใช้จริง: ตีสองคือกลางคืนของวันก่อน ไม่ใช่เช้าตรู่ของวันใหม่.
    ⚠️ `midnight:0` อยู่ในตารางเพื่อให้ *ข้ามเวลา* ไปหาเที่ยงคืนได้ แต่ในฐานะ *ป้ายบอกช่วง* มันกิน
       ช่วง 00:00-04:59 ทั้งก้อนซึ่งไม่ใช่สิ่งที่คนหมายถึง ⇒ ถูกกันออกจากการเป็นคำตอบ"""
    anchors = dict(TIME_ANCHORS)
    for k, v in ((cfg or {}).get("time_anchors") or {}).items():   # ผู้ใช้แก้จุดยึดได้ที่เดียวเหมือนเดิม
        try:
            anchors[str(k)] = (int(str(v).split(":")[0]) * 60 + int(str(v).split(":")[1])
                               if ":" in str(v) else int(v))
        except (TypeError, ValueError):
            continue
    now = clock_minutes(index or {})
    ranked = sorted(((m, k) for k, m in anchors.items() if m > 0), reverse=True)
    for m, k in ranked:
        if now >= m:
            return k
    return ranked[0][1] if ranked else ""      # ก่อนจุดยึดแรก = ช่วงสุดท้ายของเมื่อวาน (night)

# ─── Readers ─────────────────────────────────────────────────────────────────────────────────────

def clock_day(index: dict) -> int:
    """Elapsed story days (0-based). The number events and healing clocks count in."""
    return int(index.get("game_day", 0) or 0)

def absolute_minutes(index: dict) -> int:
    """นาทีสัมบูรณ์ตั้งแต่ต้นเรื่อง = `clock_day*1440 + clock_minutes` — เส้นเวลาเส้นเดียวที่
    เปรียบเทียบข้ามวันได้.

    สูตรนี้เคยถูกก๊อปด้วยมืออยู่ **18 จุด** ใน `app.py` (ลู่คิวงาน NPC · แผนคนนอกฉาก · มิเตอร์
    ร่างกาย · หน้าต่าง away · แผงแฟ้ม …) ซึ่งลู่พวกนั้นพิสูจน์แล้วว่าสูตรถูก — ที่ผิดคือการมี
    สำเนา 18 ใบของกฎข้อเดียว.
    🔑 บทเรียน `pulsarprime_spine_day_derive`: **กฎเดียวกันที่เขียนหลายฝั่ง ต้องแก้พร้อมกัน**
       — และวิธีที่ไม่ต้องแก้พร้อมกันคืออย่ามีหลายฝั่งตั้งแต่แรก.

    ⚠️ นี่คือ *นาทีของโลก* ไม่ใช่ *นาทีของเทิร์น* — เทิร์นที่ผู้เล่นแช่อยู่ไม่ทำให้เลขนี้เดิน
       (`pulsarprime_routine_lane`: หน้าต่างที่นับเทิร์น ตอบคำถามของเวลาโลกไม่ได้)
    """
    return clock_day(index or {}) * 1440 + clock_minutes(index or {})


def clock_minutes(index: dict) -> int:
    """In-game time of day, minutes since midnight 0..1439.

    🩸 เคยเขียนว่า `int(index.get("game_clock", CLOCK_START_MIN) or CLOCK_START_MIN)` — และ
    **เที่ยงคืนคือ 0 ซึ่งเป็นค่าเท็จ** ⇒ นาฬิกาที่เก็บลงดิสก์ถูกต้อง (clock_advance เขียน 0 ลงไป
    จริง) แต่ทุกคนที่อ่านกลับได้ 08:00 ⇒ **ข้ามคืนทีไร นาฬิกากระโดดไปข้างหน้า 8 ชั่วโมงเงียบ ๆ**
    และเทิร์นถัดไปก็คิดต่อจากเลขที่ผิดนั้น.

    🔑 นี่คือรูปเดียวกับ `recall_auditor_chars` เป๊ะ (2026-07-30): คีย์ที่ค่าที่*มีความหมายที่สุด*
       ของมันเป็นค่าเท็จ จะพูดสิ่งนั้นไม่ได้เลย. และมันไม่ใช่กรณีหายาก — การข้ามเวลาแบบ
       "เวลาผ่านไปจนถึงเที่ยงคืน" เล็งเป้าไปที่เลข 0 **พอดีเป๊ะ** ทุกครั้ง (TIME_ANCHORS["midnight"]).

    ค่าที่หายไป/ว่าง/อ่านไม่ออกเท่านั้นที่ได้ค่าตั้งต้น — 0 เป็นเวลาจริง ไม่ใช่ความว่างเปล่า.
    ห่อด้วย % 1440 ด้วย เพราะช่วงที่ประกาศไว้ใน docstring ควรเป็นสิ่งที่ฟังก์ชันนี้*รับประกัน*
    ไม่ใช่สิ่งที่มันหวังว่าคนเขียนก่อนหน้าทำให้แล้ว."""
    v = index.get("game_clock", None)
    if v is None or v == "":
        return CLOCK_START_MIN
    try:
        return int(v) % 1440
    except (TypeError, ValueError):
        return CLOCK_START_MIN

def ingame_time_str(idx: dict) -> str:
    clk = clock_minutes(idx)
    return f"{clk // 60:02d}:{clk % 60:02d}"

def render_date(idx: dict, wcal: dict | None = None) -> str:
    """วันที่ของ *วันนี้* ในเรื่อง เรนเดอร์เป็น DD/MM/YYYY — **ที่เดียวในเครื่องที่ตัดสินว่าใช้ปฏิทินไหน**

    🩸 2026-09-04-drawer · ก่อนหน้านี้คำถามนี้ถูกตอบสองที่ด้วยกฎคนละข้อ:
      · `world_time_parts` (แถบ [T:] ของผู้เล่า + แถบเวลาบนลิ้นชัก) — ใช้ **ปฏิทินของโลกเอง** ถ้ามี
      · `ingame_date_str` (หน้าแคมเปญ · `/api/campaigns/calendar`) — ใช้ **เกรกอเรียนเสมอ**
      ⇒ แคมเปญ `ไปๆ (copy)` มีปฏิทินโลกที่ขึ้นปี 365 คู่กับวันเริ่มเรื่อง 2465-03-10
        แทบขวาจึงขึ้น `13/03/0365` ขณะที่หน้าแคมเปญขึ้น `13/03/2465` — **วันเดียวกัน สองเลข**
        เจ้านายเจอเอง ⇒ สั่งให้เลือกปฏิทินเดียวเป็นเจ้าของความจริง อีกหน้าเดินตาม

    🔑 ปฏิทินของโลกชนะ เพราะมันคือตัวที่ **ผู้เล่าอ่านอยู่แล้วทุกเทิร์น** — ถ้าให้เกรกอเรียนชนะ
       เท่ากับหน้าจอไปเถียงกับบทที่เขียนไปแล้วทั้งแคมเปญ
    ⚠️ `game_date` เกรกอเรียน **ไม่ได้ถูกแตะ** — มันยังเป็นฐานของฤดู อากาศ และ `due_day` ทุกใบ
       ที่เปลี่ยนคือ *ตัวอักษรที่พิมพ์ออกจอ* เท่านั้น
    """
    if wcal:
        return world_date_str(wcal, clock_day(idx))
    gd = (idx.get("game_date") or "").strip()
    return fmt_date(gd) if gd else ""


def ingame_date_str(idx: dict, mode: str = "R", wcal: dict | None = None) -> str:
    """What the PLAYER is shown for "when" — never the real-world date.

    Which of the two forms appears is a question of PERMISSION, not of storage: since 2026-08-21
    every campaign carries a calendar internally (see ensure_calendar), so "has a game_date" no
    longer distinguishes anything. A calendar world (mode C) is shown its date; a world that keeps
    no calendar (mode R) is shown how far it has come, and its internal date stays a ruler the
    story never quotes. The default is R because a leaked date cannot be taken back."""
    # `wcal` ต่อ **ท้ายสุด** ของ signature: ผู้เรียกเดิมส่ง positional และกฎบ้านห้ามแทรกกลาง
    # ไม่ส่งมา = พฤติกรรมเดิมเป๊ะ (เกรกอเรียน) ⇒ ผู้เรียกที่ยังไม่รู้จักปฏิทินโลกไม่พังสักราย
    shown = render_date(idx, wcal)
    if mode == TIME_MODE_CAL and shown:
        return shown
    return f"Day {day_counter(idx)}"

# ─── Universal world-time (2026-08-21) ───────────────────────────────────────────────────────────
# One fixed-position string carries the whole "when" of a scene to the model:
#
#     [T:C|14/03/1905|0830|win|rain|d47]
#      │  │ │          │    │   │    └── days since the world's first day (1-based)
#      │  │ │          │    │   └─────── weather  ("-" until the weather lane lands)
#      │  │ │          │    └─────────── season   ("-" for a world that has none — a starship,
#      │  │ │          │                 deep space, anywhere the word means nothing)
#      │  │ │          └──────────────── time of day, HHMM
#      │  │ └─────────────────────────── day/month/year on the engine's calendar
#      │  └───────────────────────────── C: this world keeps a calendar, the date may be spoken
#      │                                 R: it does not — speak only relatively ("the 47th day")
#      └──────────────────────────────── group tag; kept in `[X:...]` shape so decode_most parses it
#
# A slot NEVER disappears. A field this world does not have rides as "-", so position always means
# the same thing and a shorter line can never shift `season` into `weather`. That is the whole point
# of a fixed layout: the reader counts positions, and counting only works if nothing moves.
TIME_MODE_CAL = "C"
TIME_MODE_REL = "R"
SLOT_EMPTY    = "-"

# Where a campaign that never had a calendar starts counting. It must be a CONSTANT, not "today":
# a value that changes with the wall clock would give the same save a different history on every
# read, and no test could pin it. In an R world nobody ever sees this date — it exists so that
# subtracting two moments is always possible.
CAL_FALLBACK_START = "2000-01-01"

# ─── A world that keeps its own calendar (2026-08-22) ────────────────────────────────────────────
# Some worlds do not have twelve months of ~30 days. The engine still counts what it has always
# counted — `game_day`, one integer, elapsed days — and a world calendar is a way of RENDERING that
# integer, never a second place to store when things are. So this layer adds no state that could
# disagree with anything: give it the same game_day twice and it prints the same date twice.
#
# Deliberately NOT included: a day of other than 24 hours. That number is not a rendering — 1440
# minutes is wired into the write gate, the midnight carry, the skip parser and the anchor walk —
# and changing it would put every one of those in play for a world nobody is running yet. The
# months are the half that makes a world feel like its own; the hours can follow later, on purpose
# rather than as a side effect.
WORLD_CAL_MAX_MONTHS = 24        # a year of more parts than this is a spreadsheet, not a calendar
WORLD_CAL_MAX_DAYS   = 400       # …and a month longer than this is a season with a month's name

def world_calendar(geo: dict) -> dict | None:
    """This world's own calendar, or None when it uses the ordinary one.

    Shape: {"months": [{"name": str, "days": int}, …], "start": {"year": int, "month": int, "day": int}}
    where `start` is the date the story's FIRST day fell on, in the world's own reckoning."""
    c = (geo or {}).get("world_calendar") if isinstance(geo, dict) else None
    if not isinstance(c, dict):
        return None
    months = []
    for m in (c.get("months") or [])[:WORLD_CAL_MAX_MONTHS]:
        if not isinstance(m, dict):
            continue
        try:
            days = int(m.get("days", 0))
        except (TypeError, ValueError):
            continue
        if 1 <= days <= WORLD_CAL_MAX_DAYS:
            months.append({"name": str(m.get("name") or "").strip()[:32], "days": days})
    if not months:
        return None                            # a calendar with no months cannot render anything
    st = c.get("start") if isinstance(c.get("start"), dict) else {}
    def _i(key, default):
        try:    return max(1, int(st.get(key, default)))
        except (TypeError, ValueError): return default
    start = {"year": _i("year", 1), "month": min(_i("month", 1), len(months)), "day": _i("day", 1)}
    start["day"] = min(start["day"], months[start["month"] - 1]["days"])
    return {"months": months, "start": start}

def world_year_len(cal: dict) -> int:
    return sum(int(m["days"]) for m in cal["months"])

def world_date_of(cal: dict, game_day: int) -> tuple:
    """(year, month_index_1_based, day_of_month) for the Nth day of the story. Pure arithmetic."""
    months = cal["months"]; st = cal["start"]
    # how far into the year the story began, then walk forward game_day days
    offset = sum(int(m["days"]) for m in months[:st["month"] - 1]) + (st["day"] - 1)
    total  = offset + max(0, int(game_day or 0))
    ylen   = world_year_len(cal)
    year   = st["year"] + total // ylen
    rem    = total % ylen
    for i, m in enumerate(months, 1):
        if rem < int(m["days"]):
            return year, i, rem + 1
        rem -= int(m["days"])
    return year, len(months), int(months[-1]["days"])       # unreachable; kept total

def world_date_str(cal: dict, game_day: int) -> str:
    """The same DD/MM/YYYY shape the ordinary calendar prints, so [T:] reads identically."""
    y, m, d = world_date_of(cal, game_day)
    return f"{d:02d}/{m:02d}/{y:04d}"

def world_season_of(cal: dict, seasons: list, game_day: int) -> str:
    """Which season a story-day falls in, for a world whose seasons start on ITS months."""
    if not seasons:
        return ""
    _, mo, dy = world_date_of(cal, game_day)
    cur = seasons[-1][0]
    for code, m, d in seasons:
        if (mo, dy) >= (m, d):
            cur = code
    return cur

def time_mode(cfg: dict) -> str:
    """C when this campaign's author turned the in-game calendar on, R otherwise."""
    return TIME_MODE_CAL if (cfg or {}).get("ingame_date") else TIME_MODE_REL

def day_counter(index: dict) -> int:
    """The day number a human counts from: the world's first day is day 1, not day 0."""
    return clock_day(index) + 1

# ─── Age (2026-08-22) ────────────────────────────────────────────────────────────────────────────
# How old someone is RIGHT NOW is a derived value, and it is derived here for the same reason the
# clock itself lives in this module: it was previously carried as loose prose ("อายุ 13 ปี") inside
# the free-text description the Narrator is handed every turn under the label "authoritative", with
# nothing anywhere that could move it. A story that runs 4,564 days — Rattanakosin Empire's own plot
# spine — would still be calling a 25-year-old thirteen on its last beat.
#
# The rule is the one GameClock and due_day already follow: the author (or the fiction) supplies a
# LABEL — a birthday, or an age on day one — and the engine owns the RATE. Nothing ever stores the
# current age. Storing it would create exactly the parallel number that took five rounds to dig out
# of due_day beside game_day (2026-08-21-spineday), and it would be wrong again the next morning.
#
# Two labels, in priority order, because worlds differ in what they can even express:
#   birth {year,month,day} — needs a REAL calendar, so the year means something. Gives the exact
#                            day the age turns over, which is what a birthday is.
#   age_at_start (int)     — works in every world, including one that keeps no calendar at all:
#                            add the years that have elapsed since day one.
# A world with neither says nothing. Guessing an age is how the free-text version got here.

def year_len_of(cal: dict | None) -> int:
    """Days in this world's year — its own, when it wrote one, else the ordinary 365."""
    return world_year_len(cal) if cal else 365

def _birth_parts(birth) -> tuple | None:
    """(year, month, day) from a stored birth record, or None when there is no usable year.

    Month and day default to the first of the year on purpose: an author who knows only "born in
    1892" should not be turned away, and the worst that costs is a birthday landing on the wrong
    day of a year whose age is still right. Anything unparseable is treated as absent, never as 0."""
    if not isinstance(birth, dict):
        return None
    try:
        y = int(birth.get("year"))
    except (TypeError, ValueError):
        return None
    def _part(key: str) -> int:
        try:
            v = int(birth.get(key) or 1)
        except (TypeError, ValueError):
            return 1
        return v if v >= 1 else 1
    return y, _part("month"), _part("day")

def current_date_parts(index: dict, cal: dict | None = None) -> tuple | None:
    """(year, month, day) of the story's current day, on whichever calendar this world keeps."""
    if cal:
        return world_date_of(cal, clock_day(index))
    try:
        dt = datetime.fromisoformat((index.get("game_date") or "")[:10])
    except Exception:
        return None
    return dt.year, dt.month, dt.day

def age_from_birth(birth, index: dict, cal: dict | None = None) -> int | None:
    """Whole years lived on this world's calendar, or None when it cannot be known.

    The birthday itself is the turnover: the year has not been completed until the day arrives, so
    someone born on 14/03 is still 12 on 13/03 and 13 on the 14th. A negative result means the birth
    is in the story's future — nonsense to print, so it reads as unknown rather than as a number."""
    b, now = _birth_parts(birth), current_date_parts(index, cal)
    if not b or not now:
        return None
    (by, bm, bd), (cy, cm, cd) = b, now
    age = cy - by - ((cm, cd) < (bm, bd))
    return age if age >= 0 else None

def age_from_start(age_at_start, index: dict, cal: dict | None = None, stated_day: int = 0) -> int | None:
    """A stated age plus the years elapsed since it was stated. Works in every world, calendar or not.

    `stated_day` is the story-day the number was recorded on, and it is what keeps this honest. The
    Auditor harvests a character's age from what the fiction says at the time — a character sheet
    written on day 1,800 saying "30" means thirty THEN, not thirty on day one. Without the stamp the
    engine would read every such number as a day-one baseline and quietly add the same 1,800 days
    twice. Saves written before this field simply carry day 0, which is exactly what they meant:
    every live age on disk was recorded in the campaign's first handful of days."""
    try:
        base = int(age_at_start)
    except (TypeError, ValueError):
        return None
    if base < 0:
        return None
    try:
        since = max(0, clock_day(index) - int(stated_day or 0))
    except (TypeError, ValueError):
        since = max(0, clock_day(index))
    return base + since // max(1, year_len_of(cal))

def age_now(index: dict, cal: dict | None = None, birth=None,
            age_at_start=None, dated: bool = True, stated_day: int = 0) -> int | None:
    """The one answer to "how old is this person on this story-day". None = say nothing.

    `dated` is a question of MEANING, not of storage — the same distinction ingame_date_str draws.
    Every save carries a calendar internally now (see ensure_calendar), but in a world that keeps
    none that calendar is a synthetic ruler anchored to the day the campaign folder was made. A
    birth YEAR measured against it would be arithmetic on two unrelated scales, so in an undated
    world the birth record is set aside and only age_at_start — which counts elapsed days, and is
    true on any ruler — is allowed to answer. A world's own calendar counts as dated: it was
    authored, so its years are its own.

    The labels are tried most-precise first, and a birth YEAR is not the most precise thing here.
    A full birthday fixes the exact day the number turns over. A year alone does not: _birth_parts
    has to assume the 1st of January, which reads a year too high for everyone whose birthday has
    not come round yet. A stated age carries no such assumption — it was simply true on the day it
    was stated. Measured live: an author wrote "เกิดปี ค.ศ. 1863 ตอนนี้อายุ 41 ปี" on 1905-01-01,
    two labels for one person that only agree if the birthday is still ahead — and the year-only
    birth answered 54 where the age answered 53. So the order is: full birthday, then stated age,
    then a bare year as the last thing left rather than the first thing tried."""
    _exact = isinstance(birth, dict) and birth.get("month") and birth.get("day")
    if (dated or cal) and _exact:
        a = age_from_birth(birth, index, cal)
        if a is not None:
            return a
    a = age_from_start(age_at_start, index, cal, stated_day)
    if a is not None:
        return a
    if dated or cal:
        return age_from_birth(birth, index, cal)          # a bare year, when nothing better exists
    return None

def days_to_birthday(birth, index: dict, cal: dict | None = None) -> int | None:
    """Days until the next birthday (0 = today), or None when it cannot be known.

    Feeds the countdown lane the same way due_day does — a birthday is just a beat that recurs."""
    b, now = _birth_parts(birth), current_date_parts(index, cal)
    if not b or not now:
        return None
    (_, bm, bd), (cy, cm, cd) = b, now
    if cal:
        months = cal["months"]
        def _ord(mo: int, dy: int) -> int:              # day-of-year on this world's own months
            mo = max(1, min(int(mo), len(months)))
            dy = max(1, min(int(dy), int(months[mo - 1]["days"])))
            return sum(int(m["days"]) for m in months[:mo - 1]) + (dy - 1)
        diff = _ord(bm, bd) - _ord(cm, cd)
        return diff if diff >= 0 else diff + year_len_of(cal)
    try:
        cur = datetime(cy, cm, cd)
        for yr in (cy, cy + 1):                          # this year's, else next — 29/02 falls to 01/03
            try:
                nxt = datetime(yr, bm, bd)
            except ValueError:
                nxt = datetime(yr, bm + 1, 1) if bm < 12 else datetime(yr + 1, 1, 1)
            if nxt >= cur:
                return (nxt - cur).days
    except (ValueError, OverflowError):
        return None
    return None

def ensure_calendar(index: dict, created: str = "") -> bool:
    """Give a save without a calendar one, derived, at READ time. Returns True when it filled a gap.

    Every campaign now owns a calendar internally even when its world knows nothing of calendars.
    The reason is not presentation, it is arithmetic: while `game_date` could be empty, every
    date-shaped question had a second answer — "there is no calendar to measure against" — and that
    branch is where a beat's due_day drifted away from its own date and stayed wrong forever
    (2026-08-21-spineday). One less branch is one less place to disagree.

    Anchored on the campaign's creation timestamp so the number is at least ITS OWN, not a shared
    constant every save would collide on. `game_day` days have already elapsed, so today's date is
    the start plus that many days — which keeps story_start_date (a derived value, never stored)
    landing back exactly on the creation day.

    Idempotent by construction: a save that already has a date is never touched, so this may run on
    every single read. It deliberately does NOT write to disk — repair rides along with whatever
    save the turn was going to make anyway, and a campaign merely being LISTED stays untouched."""
    if (index.get("game_date") or "").strip():
        return False
    start = (created or "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", start):
        start = CAL_FALLBACK_START
    index["game_date"] = advance_date(start, clock_day(index))[:10]
    return True

def world_time_parts(index: dict, cfg: dict, season: str = "", weather: str = "",
                     wcal: dict | None = None) -> dict:
    """Every field of the world's "when", already rendered, in ONE dict.

    Added 2026-08-23-whenbar, when the author asked to SEE the date and clock on the status panel
    so a drift could be caught by eye. That request creates a second reader of the same moment, and
    a fact rendered twice is a fact that can disagree with itself — the shape that took five rounds
    to dig out from under due_day/game_day (spine_day_derive) and the shape that put a Thai word on
    the screen and a different Thai word in the table (needs_ui U4.3). So the second reader was not
    given its own arithmetic: world_time_str prints these fields and nothing else, and the panel
    reads these fields and nothing else. Neither can move without the other.

    `wcal` renders the date in a world's own calendar instead of the ordinary one. It changes only
    how the day is PRINTED — the day itself is game_day either way, so nothing downstream (beats,
    countdowns, healing) can tell the two apart or drift between them.

    Two date fields, and the difference is PERMISSION, not storage — the same distinction the C/R
    flag has always carried (cal_gate: the switch decides whether the date may be SPOKEN):
      date       what the model is allowed to see. SLOT_EMPTY in an R world, because a rule
                 competing against a value the model can SEE loses often enough that the leak is
                 permanent when it happens — a date written into the story contradicts every turn
                 after it. Season rides its own slot and the day counter carries distance, so
                 nothing downstream ever needed the date to be visible.
      date_full  the same date with no gate. Nobody in the fiction reads this; it is the author's
                 own instrument, and the ruler the engine is actually running is exactly what an
                 instrument is for. Never put it in a prompt.
    """
    mode = time_mode(cfg)
    # A world with its own months is by definition a world with its own dates to quote, so the C/R
    # permission still decides whether they may be spoken — the wcal branch is a different RENDER
    # of the same day, never a different rule.
    # ⬇️ เคยเป็นนิพจน์ของตัวเอง ตอนนี้เรียก `render_date` ตัวเดียวกับที่หน้าแคมเปญเรียก
    #    ⇒ สองหน้าจอพูดเลขเดียวกัน **โดยโครงสร้าง** ไม่ใช่โดยบังเอิญ (2026-09-04-drawer)
    full = render_date(index, wcal)
    return {"mode":      mode,
            "date":      full if (mode == TIME_MODE_CAL and full) else SLOT_EMPTY,
            "date_full": full,
            "time":      ingame_time_str(index),
            "season":    (season or "").strip() or SLOT_EMPTY,
            "weather":   (weather or "").strip() or SLOT_EMPTY,
            "day":       day_counter(index),
            # P5a · ช่องที่ *อนุมานได้* จาก time — จึงไม่ถูกเก็บลงดิสก์ที่ไหนเลย มีแต่เรนเดอร์สด
            # (กฎประจำบ้าน: ค่าที่อนุมานได้ห้ามเก็บเป็นเลขคู่ขนาน — spine_day_derive)
            "daypart":   daypart(index, cfg)}

def world_time_line(p: dict) -> str:
    """world_time_parts() → the fixed-position `[T:...]` line. The ONLY place this string is
    spelled out. A caller that already holds the parts (encode_most does, because the panel needs
    them too) renders through here rather than writing the f-string a second time — two copies of
    a format are two things to keep in step, which is the whole failure this lane is avoiding."""
    # P5a ต่อท้าย ไม่แทรกกลาง: ตำแหน่ง 0-5 ถูกอ่านด้วย index (decode_most._slot) และแถบทุกเทิร์นที่
    # ถูกบันทึกไว้ก่อน 2026-08-28 มีแค่ 6 ช่อง — ต่อท้ายจึงอ่านของเก่าได้เหมือนเดิมทุกใบ
    return (f"[T:{p['mode']}|{p['date']}|{p['time'].replace(':', '')}"
            f"|{p['season']}|{p['weather']}|d{p['day']}"
            + (f"|{p['daypart']}" if p.get("daypart") else "") + "]")

def world_time_str(index: dict, cfg: dict, season: str = "", weather: str = "",
                   wcal: dict | None = None) -> str:
    """The fixed-position `[T:...]` line. Empty fields ride as "-" so positions never shift.

    A pure rendering of world_time_parts — every value in it comes from there, so the panel that
    reads the same dict is showing this line's own numbers rather than its own copy of them."""
    return world_time_line(world_time_parts(index, cfg, season, weather, wcal))

def fmt_date(s: str) -> str:
    try:
        return datetime.fromisoformat(s).strftime("%d/%m/%Y")
    except Exception:
        return s

def advance_date(date_str: str, days: int = 0, hours: int = 0) -> str:
    """ISO-date arithmetic on the calendar string (kept tolerant: unparseable stays as-is)."""
    try:
        dt = datetime.fromisoformat(date_str) + timedelta(days=days, hours=hours)
        return dt.date().isoformat() if not hours else dt.isoformat(timespec="hours")
    except Exception:
        return date_str   # unparseable (e.g. just a year) → keep as-is, no precise advance

# ─── Write gate ──────────────────────────────────────────────────────────────────────────────────

def clock_anchor(index: dict, iso_text) -> bool:
    """Anchor the calendar to an explicit story date. Well-formed YYYY-MM-DD only, and never
    backward — a model hallucinating an earlier date must not rewind history."""
    ed  = (iso_text if isinstance(iso_text, str) else "")[:10]
    cur = (index.get("game_date") or "")[:10]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", ed) and (not cur or ed >= cur):
        index["game_date"] = ed
        return True
    return False

def set_story_start(index: dict, iso_text) -> bool:
    """Move the whole ruler so the story's FIRST day falls on `iso_text`. Author-driven; any direction.

    Not the same act as clock_anchor, and conflating them is why a historical campaign could not be
    dated at all once every save carried a calendar. clock_anchor sets where the clock is NOW and
    refuses to go backward, correctly: that guard exists so a model hallucinating an earlier date
    cannot rewind history mid-story. But an author choosing "this story begins on 22 January 1905"
    is not rewinding anything — they are declaring the origin, and the engine's synthetic default
    (the campaign's creation date, some time in the 2020s) sits AFTER almost every historical
    setting anyone would pick. Under the anchor's rule that made the entire past unreachable.

    game_day is untouched: how far the story has come is a fact about play, not about which date
    day 0 landed on. Everything derived from the pair — story_start_date, a beat's due_day — simply
    recomputes, which is the point of deriving them."""
    ed = (iso_text if isinstance(iso_text, str) else "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ed):
        return False
    index["game_date"] = advance_date(ed, clock_day(index))[:10]
    index[DATE_SOURCE_KEY] = DATE_BY_AUTHOR       # a real origin now — later dates are corrections
    return True

# ─── Where this campaign's date came from ────────────────────────────────────────────────────────
# Three states, and the difference between the first and the other two decides whether a stated date
# may travel BACKWARD. It cannot be derived: a modern-day story legitimately begins on the very day
# its campaign folder was created, so "the date still equals the synthetic one" proves nothing. One
# recorded fact, written once, is the honest answer — and it is a fact about the clock, so it lives
# in the index beside game_date/game_day rather than in the campaign's presentation meta.
DATE_SOURCE_KEY = "date_source"
DATE_BY_AUTHOR  = "author"      # the author typed a start date into the calendar panel
DATE_BY_STORY   = "story"       # the fiction itself named a concrete date
#                  (absent)     # still the synthetic ruler ensure_calendar derived from Meta.created

def date_source(index: dict) -> str:
    """"author" | "story" | "" — where the current calendar came from. "" means still synthetic."""
    src = (index or {}).get(DATE_SOURCE_KEY)
    return src if src in (DATE_BY_AUTHOR, DATE_BY_STORY) else ""

def anchor_story_date(index: dict, iso_text, established: bool = False) -> bool:
    """Record a date the FICTION stated. True when the calendar actually moved.

    `established` says the calendar is already REAL even though nothing stamped it — pass the
    author's own display switch. Every save written before 2026-08-22 predates date_source, so a
    campaign the author had already dated by hand reads as "never dated" and its next in-play date
    would be taken for a fresh origin, free to travel backward. That is not hypothetical: measured
    on the live saves, Rattanakosin Empire sits at game_date 1905-01-06 with the switch ON and no
    stamp, while its Auditor sends "1905-01-01" every time it speaks — 56 turns of it — so the
    first turn after this change would have rewound the story five days. An author who turned dates
    ON has declared their calendar as surely as set_story_start does; this heals the stamp on the
    way past so the question is asked only once.

    Two different acts arrive in the same field, and telling them apart is the whole function:

    · THE FIRST concrete date a story states is an ORIGIN DECLARATION, not a correction. Until it
      arrives the campaign runs on the synthetic ruler ensure_calendar derives from its creation
      timestamp — a date in the 2020s that no historical setting can ever reach, because
      clock_anchor refuses to travel backward. That refusal is right for a running story and fatal
      for the first date of a past one: it is the reason a 1905 Siam world could not be dated at
      all. So the first declaration moves the ruler in ANY direction, exactly as an author's
      set_story_start does — declaring where a story begins is the opposite of rewinding it.
    · EVERY LATER date is a correction inside a story that already knows its own year, and there
      clock_anchor's never-backward guard is precisely what stops a model from rewinding history.

    🔑 What this is NOT gated on: whether the author asked to SEE dates. Until 2026-08-22 the call
    site read `cfg.get("ingame_date") and clock_anchor(...)`, so with that switch off clock_anchor
    was never reached and every explicit_date the Auditor sent was dropped — measured 3 of 3 on
    Rattanakosin Empire — while the model's own prompt WALL ordered it to keep sending them "until
    game_date has been set", a condition the gate guaranteed could never come true. The gate was
    redundant besides: the prompt already discriminates, telling the model to date a world only
    "when the world's era implies a concrete calendar", so an invented world sends nothing there is
    anything to guard against. Recording what the fiction said and showing it to the player are two
    questions, and only the second one is the author's to answer."""
    ed = (iso_text if isinstance(iso_text, str) else "")[:10]
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", ed):
        return False
    if established and not date_source(index):    # legacy save: the author dated it, nothing said so
        index[DATE_SOURCE_KEY] = DATE_BY_AUTHOR
    if date_source(index):                        # a real calendar already — corrections only
        return clock_anchor(index, ed)
    index["game_date"]     = ed                   # first declaration: today IS this date…
    index[DATE_SOURCE_KEY] = DATE_BY_STORY        # …and story_start_date derives back from game_day
    return True

# ─── Where this campaign's STARTING HOUR came from (2026-08-24) ──────────────────────────────────
# The calendar got a door and the clock never did. `CLOCK_START_MIN = 480` was the only writer of a
# starting time, and game_clock's one other writer is clock_advance — which MOVES the clock and
# cannot SET it. So every campaign ever created woke at 08:00 and walked forward from there, no
# matter what its opening scene said: measured on the author's own save, an opening that reads
# "นาฬิกาโรงเรียนดังบอกเวลา สิบเจ็ดนาฬิกาตรง" (17:00) had game_clock=518 — 08:00 plus the 38
# minutes play had cost. The date lane already had exactly this and was given both its doors
# (set_story_start for the author, anchor_story_date for the fiction); this is the same pair for
# the hour, and it deliberately mirrors that lane's names so the two read as one idea.
CLOCK_SOURCE_KEY = "clock_source"
CLOCK_BY_AUTHOR  = "author"      # the author said when their story opens (Wingman build tab)
CLOCK_BY_STORY   = "story"       # the authored opening scene named the hour and the Auditor read it
#                   (absent)     # never set — still CLOCK_START_MIN, the 08:00 default

def clock_source(index: dict) -> str:
    """"author" | "story" | "" — where this campaign's starting hour came from. "" = still default."""
    src = (index or {}).get(CLOCK_SOURCE_KEY)
    return src if src in (CLOCK_BY_AUTHOR, CLOCK_BY_STORY) else ""

def clock_settable(index: dict) -> bool:
    """May the starting hour still be declared? Only before the story has taken its first turn.

    🔑 The asymmetry with start_date is real and load-bearing, not an oversight. A date can be
    re-declared at any point because `game_date` is a DERIVED pair — origin + game_day — so moving
    the origin slides everything cleanly and set_story_start does exactly that, in any direction.
    `game_clock` has no such pair: it keeps no "minutes elapsed since the story opened", and it
    does not accumulate linearly anyway (a skip with skip_to LANDS on an hour the fiction names,
    discarding the arithmetic). There is therefore nothing to subtract — the elapsed time is simply
    not recoverable from what is stored.

    Supporting a mid-story change would mean storing a second number for one moment, which is the
    shape this project has been bitten by four times (due_day, story_start_date, age, whenbar) and
    the thing spine_day_derive exists to forbid. So the honest boundary is drawn here instead: the
    hour is declarable while it costs nothing, and after that it is history. `current_turn` is the
    exact test — log_turn sets it to turn+1, so it is still 0 throughout the authored opening (the
    moment the Auditor reads the scene) and 1 or more forever after."""
    try:
        return int((index or {}).get("current_turn", 0) or 0) == 0
    except (TypeError, ValueError):
        return False

def set_story_clock(index: dict, text, cfg: dict = None, authored: bool = False) -> bool:
    """Declare the hour this story OPENS on. True when the clock actually moved.

    Takes anything time_label_min reads — "17:00" from an author who wants precision, or "เย็น" /
    "evening" from a scene that only names a part of the day — because the two doors get different
    kinds of statement and the parser already knows both.

    Two rules, both structural rather than switch-shaped:

    · TURN 0 ONLY (clock_settable). See there for why this lane cannot be re-opened mid-story.
    · THE AUTHOR OUTRANKS THE SCENE. An author who typed an hour into the build tab has answered
      the question; a later reading of the opening prose must not overwrite it. The reverse is
      allowed — an author may correct what the scene implied — so `authored` wins both directions.
      This is the same precedence start_date holds over explicit_date, for the same reason: one of
      these two speakers is a person stating intent and the other is a model reading prose.

    Not gated on the calendar display switch, deliberately. What time it is and whether the player
    is SHOWN a date are different questions — the exact conflation that silently discarded every
    explicit_date for 56 turns (see anchor_story_date)."""
    mins = time_label_min(text, cfg)
    if mins is None:
        return False
    if not clock_settable(index):                 # the story has already run — no origin left to set
        return False
    if not authored and clock_source(index) == CLOCK_BY_AUTHOR:
        return False                              # the author already said so; prose does not overrule
    index["game_clock"]      = int(mins) % 1440
    index[CLOCK_SOURCE_KEY]  = CLOCK_BY_AUTHOR if authored else CLOCK_BY_STORY
    return True

def _elapsed_min(days=0, hours=0, minutes=0, months=0, years=0) -> int:
    """days/hours/minutes/months/years → whole elapsed minutes. Each unit is clamped non-negative
    on its own (time never rewinds, and one negative field can't cancel a positive one) and
    fractions ROUND instead of truncating — the old `int(hours)` silently dropped every sub-hour
    amount, which is exactly how scene-scale time vanished. Garbage (None, "มาก") counts as zero."""
    out = 0
    for val, mult in ((years, YEAR_DAYS * 1440), (months, MONTH_DAYS * 1440),
                      (days, 1440), (hours, 60), (minutes, 1)):
        try:    out += max(0.0, float(val or 0)) * mult
        except (TypeError, ValueError): pass
    return int(round(out))

def time_span_min(tp) -> int:
    """Whole elapsed minutes named by a `time_passed` dict — THE one reader of that shape.

    Every caller asks here, so a unit can never be added to the schema and forgotten by a reader.
    That is not hypothetical: `minutes` was reachable in _elapsed_min from the day it was written,
    but skip_minutes_of/pacing_of called it POSITIONALLY as (days, hours), so a stated
    time_passed{minutes:40} was dropped on the floor and the turn fell back to the 8-minute base
    rate — silently, with nothing anywhere reporting a discarded unit."""
    if not isinstance(tp, dict):
        return 0
    return _elapsed_min(days=tp.get("days"), hours=tp.get("hours"), minutes=tp.get("minutes"),
                        months=tp.get("months"), years=tp.get("years"))

def clock_advance(index: dict, days: int = 0, hours: int = 0, calendar: bool = False,
                  minutes: int = 0) -> int:
    """THE gate all elapsed in-game time passes through. Advances the day counter and the
    time-of-day clock together: hours that cross midnight CARRY into game_day (the bug the
    old ad-hoc `% 1440` had — a night's sleep moved the clock to morning but never turned
    the day, stalling healing clocks and event due-days). Negative/garbage input is ignored:
    time never rewinds through this gate. With calendar=True the ISO date (when already set)
    moves by the same total days. Returns the total days that actually elapsed."""
    delta = _elapsed_min(days, hours, minutes)
    if not delta:
        return 0
    total = clock_minutes(index) + delta          # minutes are the ONE unit; days fold in as 1440
    total_days = total // 1440                    # midnight carry — the fix this gate exists for
    index["game_day"]   = clock_day(index) + total_days
    index["game_clock"] = total % 1440
    cur = (index.get("game_date") or "")[:10]
    if calendar and cur and total_days:           # calendar (date-only) moves in step with game_day
        index["game_date"] = advance_date(cur, total_days)[:10]
    return total_days

def pacing_of(auditor_out: dict, cfg: dict) -> str:
    """The turn's pacing label — 'observation' | 'action' | 'skip'.

    Read straight from the Auditor when it sends one. Two safety nets keep the clock honest when
    it doesn't (older prompt, model drift, a mislabelled turn):
      · no/unknown label → a big stated time_passed reads as a skip, anything else as an action,
        so the default is time MOVING (the old default was 0 = the stall this whole change fixes);
      · an explicitly stated big jump ALWAYS wins over an 'observation'/'action' label — a night's
        sleep must never be swallowed because the label came out wrong."""
    gap  = time_span_min(auditor_out.get("time_passed"))
    wall = max(0, int(cfg.get("time_skip_gap_hours", SKIP_GAP_HOURS) or 0)) * 60
    if wall and gap >= wall:
        return "skip"
    lab = str(auditor_out.get("pacing") or "").strip().lower()
    return lab if lab in ("observation", "action", "skip") else "action"

def scale_minutes_of(scale, cfg: dict) -> int:
    """An action turn's size label → minutes, or 0 when there is no usable label. Six rungs since
    2026-11-09: none 0 · touch 1 · beat 5 · scene 10 · task 20 · long 60 (each cfg-tunable)."""
    key = SCALE_ALIASES.get(str(scale or "").strip().lower(), "")
    if not key:
        return 0
    table = {"none":  ("time_scale_none_min",  0),
             "touch": ("time_scale_touch_min", SCALE_TOUCH_MIN),
             "beat":  ("time_base_action_min", BASE_ACTION_MIN),
             "scene": ("time_scale_scene_min", SCALE_SCENE_MIN),
             "task":  ("time_scale_task_min",  SCALE_TASK_MIN),
             "long":  ("time_scale_long_min",  SCALE_LONG_MIN)}[key]
    try:    return max(0, int(cfg.get(table[0], table[1]) or 0))
    except (TypeError, ValueError): return table[1]

def action_minutes_of(auditor_out: dict, cfg: dict) -> int:
    """Minutes an ACTION turn costs: the director's own `action_minutes` when it sent one, else the
    size label priced by the engine — clamped to [floor..cap]. No label at all means "ordinary turn"
    → the base rate. NEVER returns 0: an action turn always moves the clock, the property the old
    design could not guarantee (a whole campaign of scene-scale turns rounded to nothing)."""
    base  = max(0, int(cfg.get("time_base_action_min",  BASE_ACTION_MIN)  or 0))
    floor = max(0, int(cfg.get("time_action_floor_min", ACTION_FLOOR_MIN) or 0))
    cap   = max(1, int(cfg.get("time_action_cap_min",   ACTION_CAP_MIN)   or 1))
    hint  = _elapsed_min(minutes=auditor_out.get("action_minutes"))
    if hint <= 0:
        hint = scale_minutes_of(auditor_out.get("action_scale"), cfg)
    return max(1, base if hint <= 0 else max(floor, min(cap, hint)))

def _parse_hhmm(text: str):
    """"07:00"/"7.30"/"0700"/"7" → minutes since midnight, else None. Out-of-range is rejected
    rather than wrapped: a bogus "99:99" must not silently become some other hour."""
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", text) or re.fullmatch(r"(\d{2})(\d{2})", text)
    if m:
        h, mi = int(m.group(1)), int(m.group(2))
    elif re.fullmatch(r"\d{1,2}", text):
        h, mi = int(text), 0
    else:
        return None
    return h * 60 + mi if h < 24 and mi < 60 else None

def time_label_min(raw, cfg: dict = None):
    """A time of day NAMED by the fiction → minutes since midnight, else None.

    Accepts either form the story might use: a concrete clock reading ("17:00", "17.00", "1700")
    or one of the named anchors, including their Thai aliases ("เย็น", "ค่ำ", "รุ่งสาง").

    Extracted from skip_anchor_of on 2026-08-24 so the opening scene's start_time and a skip's
    landing time read a stated hour through ONE parser. They are the same question asked at two
    moments — "which hour does the story mean" — and the alias table is the expensive half of the
    answer. Two copies would have drifted the first time someone taught one of them a new word;
    this is the [TWO_CLOCKS] lesson applied before the second clock exists rather than after."""
    raw = str(raw or "").strip().lower()
    if not raw:
        return None
    hhmm = _parse_hhmm(raw)
    if hhmm is not None:
        return hhmm
    name = ANCHOR_ALIASES.get(raw, raw)
    if name not in TIME_ANCHORS:                  # "the next early morning" → drop the qualifiers and
        bare = re.sub(r"^(?:(?:the|next|this|tomorrow|early|late|in|on|at)\s+)+", "", raw).strip()
        name = ANCHOR_ALIASES.get(bare, bare)     # retry — the multiword aliases got their chance first
    if name not in TIME_ANCHORS:
        return None
    val = ((cfg or {}).get("time_anchors") or {}).get(name, TIME_ANCHORS[name])
    if isinstance(val, str):
        val = _parse_hhmm(val.strip())
    try:    return int(val) % 1440 if val is not None else None
    except (TypeError, ValueError): return TIME_ANCHORS[name]

def skip_anchor_of(auditor_out: dict, cfg: dict):
    """The time of day a skip LANDS on, as minutes since midnight — or None when the story named
    no landing time and the jump has to be priced by its stated length instead."""
    return time_label_min(auditor_out.get("skip_to"), cfg)

def skip_minutes_of(auditor_out: dict, index: dict, cfg: dict) -> int:
    """Minutes a SKIP turn advances. When the fiction names where it lands (skip_to), walk forward
    to the NEXT occurrence of that time — that is what "sleep and wake next morning" means, and it
    is the case the old +24h arithmetic got wrong (turn in at 10:08 → wake at 10:08). Any stated
    days ride along on top, minus the one the walk already consumed by crossing midnight, so
    days=1 + "morning" is one night rather than a night plus a full day. With no landing time the
    stated span stands as-is — a stated "three days later" needs no anchor."""
    total  = time_span_min(auditor_out.get("time_passed"))
    target = skip_anchor_of(auditor_out, cfg)
    if target is None:
        return total
    days    = total // 1440          # whole days the walk can absorb; the remainder is the anchor's
    cur     = clock_minutes(index)
    forward = (target - cur) % 1440 or 1440       # strictly forward: "morning" is never right now
    return forward + max(0, days - (1 if cur + forward >= 1440 else 0)) * 1440

# ─── Player-stated time skips (2026-08-14) ───────────────────────────────────────────────────────
# Measured over ten real campaigns: of 53 turns where the player wrote an unmistakable time skip,
# the Auditor honoured 21 and DROPPED 32 — 60%. The pattern was not model randomness. A bare
# command ("วันต่อมา", 8 characters) was honoured every single time; a skip written INTO a sentence
# that also carried an action (median 142 characters) got labelled "action", and the prompt then
# ORDERED time_passed to be zeroed on action turns. One 3-way label was being made to answer two
# unrelated questions — "how much time passed" and "what did the player do" — and when forced to
# choose it chose the answer that throws the time away.
#
# So the ENGINE reads the quantity, exactly as it already owns the per-turn rate: the GameClock
# lesson is that the model supplies LABELS and the engine supplies NUMBERS. A quantity this parser
# recognises is final — the model cannot argue it down.
#
# Deliberately conservative, because a false positive costs far more than a miss: silently jumping
# twenty years because someone wrote "อายุ 20 ปี" is unrecoverable, while a miss merely leaves
# today's behaviour in place. A number is taken ONLY when bound to an explicit elapsed-time marker
# ("…ต่อมา", "เวลาผ่านไป …", "… later"); a bare "อีก 3 ปี" ("three years from now he graduates")
# is future tense, not elapsed time, and is not matched.
#
# Vague spans ("หลายวัน", "สักพัก", "a while") are a THIRD outcome, not a miss: the engine cannot
# invent a number for them, but it can still state that the turn is a skip and let the model price
# it. That alone rescues the case where the model would have called it an action and zeroed it.
_TH_DIGIT = {"ศูนย์": 0, "หนึ่ง": 1, "เอ็ด": 1, "สอง": 2, "ยี่": 2, "สาม": 3, "สี่": 4,
             "ห้า": 5, "หก": 6, "เจ็ด": 7, "แปด": 8, "เก้า": 9}
_EN_DIGIT = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
             "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "half": 0.5}
# weeks fold to days here so the rest of the stack never learns a unit it does not store
_UNIT_FIELD = {"นาที": ("minutes", 1), "ชั่วโมง": ("hours", 1), "ชม": ("hours", 1),
               "วัน": ("days", 1), "สัปดาห์": ("days", 7), "อาทิตย์": ("days", 7),
               "เดือน": ("months", 1), "ปี": ("years", 1),
               "minute": ("minutes", 1), "min": ("minutes", 1), "hour": ("hours", 1),
               "hr": ("hours", 1), "day": ("days", 1), "week": ("days", 7),
               "month": ("months", 1), "year": ("years", 1)}

# SIAMFIX 12-29 · a spelled number past ninety-nine ("หนึ่งร้อยสามสิบวัน"): it needs ร้อย/พัน, so "สามสี่วัน" still reads as before
_TH_D    = r"(?:หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)"
_TH_TENS = rf"(?:(?:ยี่|{_TH_D})?สิบ(?:เอ็ด|{_TH_D})?|เอ็ด|{_TH_D})"
_TH_BIG  = rf"(?:{_TH_D}?พัน(?:{_TH_D}?ร้อย)?{_TH_TENS}?|{_TH_D}?ร้อย{_TH_TENS}?)"
_NUM_RE  = (rf"\d+(?:[.,]\d+)?|ครึ่ง|{_TH_BIG}|"
            r"(?:ยี่|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)?สิบ"
            r"(?:เอ็ด|หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)?"
            r"|หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า"
            r"|half|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|an?\b")
_UNIT_RE = (r"นาที|ชั่วโมง|ชม\.?|วัน|สัปดาห์|อาทิตย์|เดือน|ปี"
            r"|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?")
# vague quantifiers — present between marker and unit, the engine must NOT invent a number
_VAGUE_RE = r"หลาย|สัก|บาง|ไม่กี่|นับ|กี่|เป็น|several|few|many|some|couple"

# (A) quantity BEFORE an elapsed-time marker:  "สองวันต่อมา" · "3 ชั่วโมงถัดมา" · "2 days later"
# The vague group must be part of the PATTERN, not a search of the matched text: in "หลายวันต่อมา"
# the quantifier sits outside the span the trailing form matches ("วันต่อมา"), so a span-only check
# reads it as a bare unit and invents the number 1 — turning "several days later" into exactly one.
_SKIP_TRAIL = re.compile(
    rf"(?P<vague>{_VAGUE_RE})?\s*(?:อีก\s*)?(?P<num>{_NUM_RE})?\s*(?P<unit>{_UNIT_RE})\s*"
    rf"(?:ต่อมา|ถัดมา|ถัดไป|ให้หลัง|ผ่านไป|ผ่านมา|later|afterwards?|after\s+that)", re.I)
# (B) elapsed-time marker BEFORE the quantity:  "เวลาผ่านไป 40 นาที" · "ผ่านไปอีกวัน" · "after 3 months"
_SKIP_LEAD = re.compile(
    rf"(?:เวลา\s*(?:ก็|ได้|จะ|ไป)?\s*)?(?:ผ่านไป|ผ่านมา|ล่วงเลยไป|ล่วงเลยผ่านไป|ล่วงเลย|ข้ามเวลาไป|ข้ามเวลา|ข้ามไป|"
    rf"ใช้เวลา(?:ไป|อยู่)?|time\s+pass(?:es|ed)?|after|skip(?:\s+ahead)?)\s*(?:อีก\s*)?(?:ประมาณ|ราว|เกือบ|กว่า)?\s*"
    rf"(?P<vague>{_VAGUE_RE})?\s*(?P<num>{_NUM_RE})?\s*(?P<unit>{_UNIT_RE})", re.I)
# fixed phrases that mean exactly one day and carry no number of their own
_NEXT_DAY = re.compile(r"วันรุ่งขึ้น|รุ่งขึ้นวันใหม่|the\s+next\s+day|the\s+following\s+day", re.I)
# A skip is clearly stated but its LENGTH is not — force the label, leave the number to the model.
# Kept TIGHT on purpose. "สักวัน" is "someday" and "นับวัน" is the idiom "as the days go by": both
# read as spans to a loose matcher and neither is elapsed time, and both turned up in real logs
# inside ordinary scene turns. Only quantifiers that can ONLY mean elapsed time are listed, and
# "สักพัก"/"พักใหญ่" ("a moment") are left out deliberately — the ordinary action rate already
# prices a moment, so matching them would add risk for no gain.
# The quantifier and unit are CAPTURED, not just detected: a phrase carrying both ("จัดการหลายๆ
# อย่างอยู่หลายชั่วโมง" — no "ผ่านไป" anywhere, so neither _SKIP_TRAIL nor _SKIP_LEAD sees it)
# states its own length and must be priced by it. The first cut here returned the bare 30-minute
# default for these and turned several hours into half of one.
# "นับหลาย" is one quantifier written two ways ("ผ่านไปนับหลายวัน"); "นับ" alone stays out, since
# bare "นับวัน" is the idiom "as the days go by".
_VAGUE_SKIP = re.compile(
    r"(?:นับ\s*)?(?P<vq>หลาย|ไม่กี่)\s*ๆ?\s*(?P<vu>นาที|ชั่วโมง|ชม\.?|วัน|สัปดาห์|อาทิตย์|เดือน|ปี)"
    r"|เวลา\s*(?:ก็|ได้|จะ|ไป)?\s*(?:ผ่านไป|ผ่านมา|ล่วงเลย|ไหลผ่าน)"
    r"|(?:ไป|อยู่)\s*(?:อีก\s*)?(?P<vq2>เป็น)\s*(?P<vu2>ชั่วโมง|ชม\.?|วัน|สัปดาห์|อาทิตย์|เดือน|ปี)"
    r"|(?:several|many|a\s+few)\s+(?:minutes?|hours?|days?|weeks?|months?|years?)"
    r"|(?:a\s+while|some\s+time)\s+(?:later|passed)", re.I)
# A unit followed immediately by "ก่อน" is the past ("ต่างไปจากที่เห็นหลายวันก่อน" — a comparison
# to how he looked days ago, not a jump). "ก่อนที่/ก่อนจะ" is the conjunction "before …" opening
# the next clause and must NOT be read this way.
_UNIT_AGO = re.compile(r"^\s*ก่อน(?!ที่|จะ)")
# Engine-injected text is not the player's words — never read a skip out of it. A turn that OPENS
# with such a marker (an authored opening scene, a system directive) is engine-composed end to end.
_ENGINE_HEAD  = re.compile(r"\s*\[[A-Z][A-Z_]{2,}\]")
_ENGINE_BLOCK = re.compile(r"\[[A-Z][A-Z_]{2,}\][^\n]*")

# ─── Vague player-stated skips (2026-08-15) ──────────────────────────────────────────────────────
# Measured over this player's own 1,079 logged turns: they wrote an UNMEASURED skip ("หลายชั่วโมง
# ผ่านไป") 49 times against only 18 numbered ones — the vague form is the MAIN way they skip time,
# not an edge case. And 87% of those turns moved the clock by ten minutes or less, because the
# parser recognised the skip but had no number to give it and the ordinary action rate priced it.
# Recognising a skip and then charging it as a conversation is the same failure as missing it.
#
# So the engine prices the vague form too, on the same principle as every other rate here: the
# player supplies the WORD, the engine owns the NUMBER. "หลาย" is three of whatever unit follows —
# one rule for every unit, so the outcome is predictable without memorising a table. Minutes get a
# five-minute step because "หลายนาที" means a quarter hour, not three minutes; every larger unit
# steps by one because three hours/days/months/years is what the phrase already means.
_VAGUE_QTY  = {"หลาย": 3, "several": 3, "many": 3,
               "ไม่กี่": 2, "few": 2, "couple": 2, "สัก": 1, "บาง": 1,
               # TSKIP 10-19 · "ไปอีกเป็นชั่วโมง" = one (on end) · "ผ่านไปนับวัน" = several ("นับ" stays out of _VAGUE_SKIP:
               # bare "นับวัน" is the idiom "as the days go by" — only after a marker does it get here)
               "เป็น": 1, "นับ": 3}
_VAGUE_STEP = {"minutes": 5, "hours": 1, "days": 1, "months": 1, "years": 1}
# A skip with no unit named at all ("เวลาผ่านไป", "สักพัก") — half an hour, the length of a pause
# in a scene. It cannot be derived from anything the player wrote, so it is a stated default.
BARE_SKIP_MIN = 30        # cfg key time_bare_skip_min
# v2 6C ⑤ · "เวลาผ่านไปนาน" — a skip that says it was LONG but names no unit. Was the 30-minute pause above. Three days
# (= "หลายวัน"), on purpose past a day: v2 then stops for the pre-skip window, which shows the number before
# anything moves — a wrong guess is one tap on cancel, not a day that cannot be taken back.
LONG_SKIP_MIN = 4320      # cfg key time_long_skip_min
# "ผ่านมา" only after "เวลา": bare, "…ที่เคยผ่านมานานแล้ว" is what someone has been THROUGH (real logs 10-03: the one hit
# of 2,084 player lines was exactly that), while "ผ่านไปนาน…" on its own is the story moving on.
_LONG_BARE = re.compile(r"(?:เวลา\s*(?:ก็|ได้|จะ|ไป)?\s*(?:ผ่านไป|ผ่านมา|ล่วงเลย(?:ไป)?|ไหลผ่าน(?:ไป)?)|(?<!เคย)(?:ผ่านไป|ล่วงเลยไป))\s*(?:อีก\s*)?(?:แสน)?(?:นาน|เนิ่นนาน|ยาวนาน)"
                        r"|a\s+long\s+time\s+(?:later|passed)|long\s+after", re.I)
# …and only when it is the story moving, not someone saying or feeling it ("เขาบอกว่าเวลาผ่านไปนานแล้ว" · "รู้สึกเหมือน
# เวลาผ่านไปนาน"): a false three days is worse than the old false half hour, so this reading alone carries the guard.
_LONG_SAID = re.compile(r"(?:บอก|พูด|ถาม|เล่า|ว่า|รู้สึก|เหมือน|ราวกับ|คิด|said|says|feels?|felt|seems?|as\s+if|like)\s*$", re.I)

# (C) the player names where the jump LANDS: "เวลาผ่านไปจนถึงช่วงค่ำ" · "จนเกือบบ่าย".
# This is the safest group in the whole feature — "จนถึงค่ำ" can only mean evening, so there is
# nothing to estimate: skip_anchor_of already walks to a named time of day, and the Thai anchor
# words were already in ANCHOR_ALIASES. The engine simply never read them off the player's line.
# Longest-first alternation, or "เที่ยงคืน" would match as "เที่ยง" and land twelve hours early.
_LAND_WORDS = (r"พระอาทิตย์ตกดิน|พระอาทิตย์ตก|พระอาทิตย์ขึ้น|ตะวันตกดิน|รุ่งเช้า|รุ่งสาง|เช้าตรู่|เช้ามืด|ย่ำรุ่ง|"
               r"ฟ้าสาง|ฟ้าสว่าง|ฟ้ามืด|มืดค่ำ|พลบค่ำ|โพล้เพล้|ตกเย็น|ตกค่ำ|ตกดึก|เที่ยงคืน|เที่ยงวัน|เที่ยง|เช้า|สาย|บ่าย|"
               r"เย็น|ค่ำ|กลางดึก|กลางคืน|ดึก")
_LANDING = re.compile(rf"(?:ข้าม\s*(?:เวลา)?\s*ไป\s*(?:ยัง|ที่|ถึง)?|จนถึง|จนกระทั่ง|จนกระทั้ง|จนเกือบ|ไปจนถึง|จนมาถึง|มาจนถึง|ไปจน|จนกว่าจะ|ถึงช่วง|จน)\s*"
                      rf"(?:ช่วง|เวลา|ตอน)?\s*(?P<land>{_LAND_WORDS})")
_LANDING_EN = re.compile(r"\b(?:until|till|by)\s+(?:the\s+)?(?P<land>morning|noon|afternoon|evening|night|dawn|midnight|"
                         r"sunrise|sunset|dusk|nightfall|daybreak)\b", re.I)
# A looser reading, consulted ONLY once the line is already known to be a skip: "ช่วงค่ำ"/"ตอนเช้า"
# names the hour on its own, without needing the "จน…" that _LANDING keys on. Real logs need it
# twice over — «ปล่อยเวลาไหลผ่านไปขนช่วงค่ำ» (a typo for "จน" that no marker list will ever cover)
# and «วันต่อมาในช่วงเช้า» (a measured skip that also names where it lands). Safe only behind the
# is-a-skip gate: on an ordinary turn "ช่วงเย็น" is usually just something being talked about, and
# the worst this can do even when wrong is land the jump on the wrong hour, never the wrong day.
_LANDING_LOOSE = re.compile(rf"(?:ช่วง|ตอน|ใน)\s*(?P<land>{_LAND_WORDS})")

# ─── What is NOT a skip, even though it names a span ──────────────────────────────────────────────
# Once the engine started PAYING for vague spans, the phrases that merely TALK about time stopped
# being free. Both of these appear in the real logs inside ordinary scene turns, and under the old
# zero-cost behaviour they were deliberately let through:
#   "ที่นี่เรายังพอมีเสบียงอยู่ได้หลายวัน"      — describing supplies, not skipping days
#   "ผมเดินเข้าไป เหมือนเมื่อหลายชั่วโมงก่อน"  — comparing to the past, not moving to it
# (A) Speech and quoted thought are the CHARACTER talking; a skip is the narrator's own line. The
# quoted spans are removed before the search rather than used to reject the turn, because a line
# very often does both: «"อืม..." ผมเดินกลับเข้ามาในห้อง จนเวลาผ่านไป» is dialogue AND a skip, and
# rejecting the whole turn on the presence of a quote would throw the skip away with the speech.
# Only double quotes are stripped — a lone ' is an apostrophe far more often than a thought marker.
_QUOTED  = re.compile(r'"[^"]*"|“[^”]*”|「[^」]*」')
# (B) a span pinned to the past or hedged into the hypothetical is a REFERENCE to time, not a
# movement through it. Checked in the window around the matched span, both sides.
# Measured against the real logs, twice: the first cut listed "เมื่อ" and "เข้ามา" here and both
# were too wide, each killing a genuine skip. "เมื่อ" is Thai for BOTH "ago" and "when" — in
# «เวลาผ่านไป เมื่อเสร็จกิจ…» it means "once that was done", which is a skip, not a memory. And
# "เข้ามา" ("เดินกลับเข้ามาในห้อง จนเวลาผ่านไป") is about walking through a door, not time at all.
# 🔑 a word that carries the meaning only in ONE of its senses cannot be a guard by itself.
_PAST_REF = re.compile(r"ที่ผ่านมา|มานี้|ที่แล้ว|ก่อนหน้า|มาแล้ว|มานาน|ครั้งก่อน|คราวก่อน|เมื่อวาน|เมื่อคืน|ago|last\s|past\s")
# "เมื่อ" only reads as the past when the span is BRACKETED by it — "เมื่อ…ก่อน" ("…ago"). Either
# word alone is ordinary Thai; the pair is unambiguous.
_PAST_OPEN  = re.compile(r"เมื่อ")
_PAST_CLOSE = re.compile(r"^\s*ก่อน")
_HYPO_REF = re.compile(r"อาจ|คง|น่าจะ|กว่าจะ|ถ้า|หาก|จะใช้|ต้องใช้|ยังคง|นานไหม|กี่|"
                       r"maybe|might|would|takes?\s+about")
# "…อยู่ได้หลายวัน" — how long supplies LAST, a capacity, not a span anyone lives through. Pinned
# to the specific verbs of endurance and to the end of the window, because a bare "ได้" also sits
# inside real skips ("เวลาผ่านไปได้หลายชั่วโมง") where it means nothing of the sort.
_CAPACITY = re.compile(r"(?:อยู่|ใช้|กิน|ทน|พอ|เหลือ|ประทัง)\s*ได้\s*$")

def _read_number(raw) -> float:
    """A number token from any of the three notations → float. Missing/unreadable means ONE, which
    is what "วันต่อมา" and "ผ่านไปอีกวัน" mean when they carry no digit at all."""
    if raw is None:
        return 1.0
    w = str(raw).strip().lower().replace(",", "")
    if not w:
        return 1.0
    try:    return float(w)
    except ValueError: pass
    if w in _EN_DIGIT:
        return float(_EN_DIGIT[w])
    if w == "ครึ่ง":
        return 0.5
    m = re.fullmatch(r"(ยี่|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)?สิบ"
                     r"(เอ็ด|หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า)?", w)
    if m:
        return float(_TH_DIGIT.get(m.group(1), 1) * 10 + _TH_DIGIT.get(m.group(2), 0))
    m = re.fullmatch(rf"(?:(?P<k>{_TH_D})?(?P<kk>พัน))?(?:(?P<h>{_TH_D})?(?P<hh>ร้อย))?(?P<t>{_TH_TENS})?", w)
    if m and (m.group("kk") or m.group("hh")):              # SIAMFIX · หนึ่งร้อยสามสิบ = 130
        n = (1000 * _TH_DIGIT.get(m.group("k"), 1) if m.group("kk") else 0) + (100 * _TH_DIGIT.get(m.group("h"), 1) if m.group("hh") else 0)
        return float(n + (_read_number(m.group("t")) if m.group("t") else 0))
    return float(_TH_DIGIT.get(w, 1))

def _unit_field(raw):
    """A unit token (either language, singular or plural) → (time_passed field, multiplier)."""
    w = str(raw or "").strip().lower().rstrip(".")
    if w in _UNIT_FIELD:
        return _UNIT_FIELD[w]
    return _UNIT_FIELD.get(w.rstrip("s"), (None, 0))

def _is_reference(body: str, start: int, end: int) -> bool:
    """True when the span at [start:end] is TALKED ABOUT rather than travelled through — pinned to
    the past ("เมื่อหลายชั่วโมงก่อน") or hedged into the hypothetical ("อาจใช้หลายชั่วโมง").

    The window is deliberately narrow and asymmetric. A hedge governs what FOLLOWS it, so it only
    counts before the span; a past marker can sit on either side ("เมื่อ…ก่อน" brackets it). Wider
    windows were tried against the real logs and started swallowing genuine skips, because a long
    sentence will contain one of these words somewhere almost every time."""
    before = body[max(0, start - 24):start]
    after  = body[end:end + 14]
    # TSKIP · "ใช้เวลา X" is time spent only when told as done: "…ที่ต้องใช้เวลาหลายเดือน" / "จะใช้เวลา" is how long a thing TAKES
    if body[start:end].lstrip().startswith("ใช้เวลา") and re.search(r"(?:ต้อง|จะ|อาจ|คง|ที่|ซึ่ง|มัก|ควร)\s*$", before):
        return True
    if _HYPO_REF.search(before) or _PAST_REF.search(before) or _PAST_REF.search(after):
        return True
    if _CAPACITY.search(before):                                          # "อยู่ได้หลายวัน"
        return True
    if _UNIT_AGO.match(after):                                            # "…หลายวันก่อน" = ago
        return True
    if re.match(r"\s*ที่\S{0,12}?(?:ครั้งก่อน|คราวก่อน)", body[end:end + 24]):   # TSKIP · "…ที่ทำไปครั้งก่อน" = then
        return True
    return bool(_PAST_OPEN.search(before) and _PAST_CLOSE.search(after))   # "เมื่อ …ก่อน" = ago

def _vague_span(qty_word: str, unit_word: str, cfg: dict = None):
    """A vague quantifier + a unit → the engine's own time_passed dict, or None when the pair is
    not one this table prices. "หลาย" is three of the unit; minutes step by five so "หลายนาที" is
    a quarter of an hour rather than three minutes. cfg `time_vague_qty` (v2: the world's rule book,
    data/world/skip.json → vague.qty) overrides a quantifier's number; the words stay this table's."""
    field, mult = _unit_field(unit_word)
    step = _VAGUE_STEP.get(field or "")
    q    = str(qty_word or "").strip().lower()
    qty  = ((cfg or {}).get("time_vague_qty") or {}).get(q, _VAGUE_QTY.get(q))
    if not field or not step or not qty:
        return None
    return {field: qty * step * (mult or 1)}

def parse_player_timeskip(text: str, cfg: dict = None):
    """ตัวห่อที่คืน 3-tuple เท่าเดิม — คนเรียกเดิมทุกคนไม่ต้องแก้สักบรรทัด.

    🩸 บทเรียน card_lane: *เพิ่ม/เปลี่ยน signature ที่มีคนเรียกแบบ positional = พังทันที* ⇒ ของใหม่
       เป็นฟังก์ชันคนละตัว (`parse_player_timeskip_ex`) ไม่ใช่พารามิเตอร์ใหม่ในตัวนี้"""
    return parse_player_timeskip_ex(text, cfg)[:3]


# ─── TSKIP (2026-10-19) · the player who narrates ─────────────────────────────────────────────────
# เจ้านาย: "ปรับปรุงให้แม่นขึ้น ยืดหยุ่นขึ้น เพื่อให้รองรับกับผู้เล่นหลายแบบที่ชอบพิมพ์ชิงบรรยาย". Measured on the real saves
# (1,613 player lines, v1 + v2): a narrating player names the HOUR far more than a span — "6 โมงเช้าวันต่อมา" (หาทำ T23) ·
# "ห้าโมงเย็นวันต่อมา" · "บ่ายโมง ผมนั่งอยู่ที่ห้องทำงาน" · "จนถึงช่วง 1.00 น." — and the table read none of it (the
# first two as a flat +24 h). v2 has no time judge and no narration debt behind the table, so a miss here is a miss.
#   hard  a clock time / part of day bound to a next-day marker ("เช้าวันต่อมา") or to "จน…" → the landing, as before
#   soft  a scene header or a state with no marker ("พอตกเย็น" · "ตอนนี้ก็ค่ำแล้ว" · "บ่ายโมง ผม…") → walk forward to it
#         ONLY when it is near (time_soft_max_min, 16 h): "บ่ายโมง" said at two in the afternoon is the scene, not a
#         jump of 23 hours — so it needs the clock (now_clock), and without one it is not read at all
#   wake  "ตื่นมาอีกที" · "หลับ…จนกระทั่ง…ตื่น" with no hour → the night ends at time_wake_at, a day sleep is a nap
_TH_N = r"\d{1,2}|สิบเอ็ด|สิบสอง|สิบ|หนึ่ง|สอง|สาม|สี่|ห้า|หก|เจ็ด|แปด|เก้า"
_EN_N = r"\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
_CLOCK = re.compile(
    rf"(?P<hm>(?<![\d.])(?P<h1>\d{{1,2}})\s*(?P<sep>[:.])\s*(?P<m1>\d{{2}})(?!\d)\s*(?P<u1>น\.|นาฬิกา)?)"
    rf"|(?P<nf>(?P<h2>{_TH_N})\s*นาฬิกา(?:\s*(?P<m2>\d{{1,2}})\s*นาที)?)"
    rf"|(?P<ti>ตี\s*(?P<h3>{_TH_N})(?!\s*(?:กัน|ตัว|หน้า|ราคา|ลูก|อก)))"
    rf"|(?P<tm>(?P<h4>{_TH_N})\s*ทุ่ม)"
    rf"|(?P<ba>บ่าย\s*(?P<h5>{_TH_N})?\s*โมง)"
    rf"|(?P<mo>(?P<h6>{_TH_N})\s*โมง\s*(?P<p6>เช้า|เย็น)?)"
    rf"|(?P<en>(?<![\d.])(?P<h7>\d{{1,2}})(?::(?P<m7>\d{{2}}))?\s*(?P<ap>[ap])\.?m\b\.?)"
    rf"|(?P<oc>\b(?P<h8>{_EN_N})\s*o'?\s*clock)", re.I)
_HALF = re.compile(r"^\s*(?:ครึ่ง|and\s+a\s+half)")
_CLOCK_LEAD = re.compile(r"(?:เวลา|ตอน|ช่วง|ถึง|ราว|ประมาณ|เกือบ)\s*$")


def _th_int(raw):
    w = str(raw or "").strip().lower()
    if w.isdigit():
        return int(w)
    if w in _EN_DIGIT:
        return int(_EN_DIGIT[w])
    return int(_read_number(w))


def _clock_of(m, body: str, now=None):
    """One _CLOCK match → minutes since midnight, or None. Thai counts the day in four watches (ตี · โมงเช้า · บ่าย/โมง
    เย็น · ทุ่ม); a bare "หกโมง" / "7 o'clock" could be either half of the day → the next one forward from now_clock."""
    g = m.groupdict()
    cands = []
    if g["hm"]:
        if g["sep"] == "." and not g["u1"] and not _CLOCK_LEAD.search(body[max(0, m.start() - 8):m.start()]):
            return None                                 # "5.30" alone is a number, "5.30 น." / "ตอน 5.30" is a time
        h, mi = int(g["h1"]), int(g["m1"])
        cands = [h * 60 + mi] if h < 24 and mi < 60 else []
    elif g["nf"]:
        h, mi = _th_int(g["h2"]), int(g["m2"] or 0)
        cands = [h % 24 * 60 + mi] if h <= 24 and mi < 60 else []
    elif g["ti"]:
        h = _th_int(g["h3"])
        cands = [h * 60] if 1 <= h <= 6 else []
    elif g["tm"]:
        h = _th_int(g["h4"])
        cands = [(18 + h) % 24 * 60] if 1 <= h <= 6 else []
    elif g["ba"]:
        h = _th_int(g["h5"]) if g["h5"] else 1
        cands = [(12 + h) * 60] if 1 <= h <= 5 else []
    elif g["mo"]:
        h, part = _th_int(g["h6"]), g["p6"]
        if part == "เช้า":
            cands = [h * 60] if 5 <= h <= 11 else []
        elif part == "เย็น":
            cands = [(12 + h) * 60] if 1 <= h <= 7 else ([h * 60] if 13 <= h <= 19 else [])
        elif 7 <= h <= 11:
            cands = [h * 60]
        elif 1 <= h <= 5:
            cands = [(12 + h) * 60]
        elif h == 6:
            cands = [360, 1080]
        elif 12 <= h <= 23:
            cands = [h * 60]
    elif g["en"]:
        h, mi = int(g["h7"]), int(g["m7"] or 0)
        if 1 <= h <= 12 and mi < 60:
            cands = [(h % 12 + (12 if g["ap"].lower() == "p" else 0)) * 60 + mi]
    elif g["oc"]:
        h = _th_int(g["h8"])
        cands = [h % 12 * 60, (h % 12 + 12) * 60] if 1 <= h <= 12 else []
    if not cands:
        return None
    if _HALF.match(body[m.end():]):
        cands = [c + 30 for c in cands]
    if len(cands) > 1 and now is not None:
        return min(cands, key=lambda c: (c - now) % 1440 or 1440)
    return cands[0] % 1440


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _clocks(body: str, now=None) -> list:
    """[(start, end, "HH:MM")] — every clock time named in the line."""
    out = []
    for m in _CLOCK.finditer(body):
        v = _clock_of(m, body, now)
        if v is not None:
            out.append((m.start(), m.end(), _hhmm(v)))
    return out


# a part of day (or a clock time) bound to the next day: "เช้าวันต่อมา" · "ช่วงเย็นของวันต่อมา" · "6 โมงเช้าวันต่อมา" ·
# "ช่วงเที่ยงของอีกวันหนึ่ง" · "วันต่อมาตอนหกโมง" — one night and the hour it lands on, not +24 h
_DAY_NEXT = re.compile(r"(?:ของ\s*)?(?:(?:อีก\s*)?วัน\s*(?:ต่อมา|ถัดมา|ถัดไป|รุ่งขึ้น)|อีก\s*วัน(?:\s*หนึ่ง)?|รุ่งขึ้น)"
                       r"|the\s+(?:next|following)\s+(?P<en>morning|afternoon|evening|night|day)", re.I)
_LAND_RX = re.compile(rf"(?P<land>{_LAND_WORDS})")
# a scene header / a state, no marker (SOFT) — the start of the line after a connective, or a few fixed shapes anywhere
_SOFT_HEAD = re.compile(r"^\s*(?:(?:และ\s*)?แล้ว|พอ|ครั้น|จน|เมื่อ|ถึง|at|by|around)?\s*(?:ก็)?\s*(?:ตก|เข้า)?\s*(?:ช่วง|ตอน|เวลา|ยาม)?\s*$", re.I)
_SOFT_ANY = re.compile(
    rf"(?:พอ|ครั้น|เมื่อ|และแล้ว|แล้ว|ก็)\s*(?P<a>ตก(?:เย็น|ค่ำ|ดึก))"
    rf"|ตอนนี้\s*(?:ก็)?\s*(?:เป็น)?\s*(?:เวลา|ช่วง)?\s*(?P<b>{_LAND_WORDS})\s*(?:กว่า)?\s*แล้ว"
    rf"|(?P<c>{_LAND_WORDS})\s*วัน\s*ใหม่"
    rf"|วัน\s*ใหม่\s*(?:ก็)?\s*(?:ได้)?\s*มาถึง"
    rf"|(?P<d>รุ่งเช้า|รุ่งสาง|ย่ำรุ่ง|ฟ้าสาง)"
    rf"|(?:^|\n)\s*(?P<e>คืนนั้น|(?:{_LAND_WORDS})\s*วัน\s*(?:นั้น|เดียวกัน))"
    rf"|(?:ก็|ก็เป็น)\s*(?:ช่วง|เวลา)?\s*(?P<f>{_LAND_WORDS})\s*(?:กว่า)?\s*แล้ว", re.I)
_SOFT_NOW = re.compile(r"ตอนนี้\s*(?:ก็)?\s*(?:เป็น)?\s*(?:เวลา)?\s*$")
_SOFT_GUARD = re.compile(r"ทุก|เมื่อ(?=\s*(?:เช้า|คืน|วาน|บ่าย|เย็น|ตอน|กี้|สาย))|พรุ่งนี้|จะ|นัด|ไว้|ค่อย|ถ้า|หาก|ตั้งแต่|อยาก|ต้อง")
_SOFT_AFTER = re.compile(r"^\s*(?:นี้|นี่|พรุ่งนี้|ของทุกวัน|ทุกวัน)")
_WAKE = re.compile(r"ตื่น(?:ขึ้น)?มาอีก\s*(?:ที|ครั้ง)"
                   r"|หลับ[^\n]{0,40}?จน(?:กระทั่ง|กระทั้ง|ถึง|เมื่อ)?[^\n]{0,40}?(?<!ไม่)(?:ตื่น|รู้สึกตัว|ลืมตา)"
                   r"|(?:woke|wake)\s+up\s+(?:later|again|hours\s+later)|slept\s+(?:until|till|through)", re.I)


def _land_name(word: str) -> str:
    name = ANCHOR_ALIASES.get(str(word or "").lower(), str(word or "").lower())
    return name if name in TIME_ANCHORS else ""


def _day_landing(body: str, now=None) -> str:
    """The hour a next-day marker lands on — a part of day or a clock time right before it ("เช้าวันต่อมา") or right
    after ("วันต่อมาตอนหกโมง"), or the English part ("the next morning"). '' = the marker names no hour."""
    clocks = _clocks(body, now)
    for m in _DAY_NEXT.finditer(body):
        if m.group("en"):
            nm = _land_name(m.group("en"))
            if nm:
                return nm
            continue
        before, after = body[max(0, m.start() - 14):m.start()], body[m.end():m.end() + 16]
        for st, en, hh in clocks:                         # a clock time touching the marker
            if m.start() - 12 <= en <= m.start() + 1 or m.end() - 1 <= st <= m.end() + 10:
                return hh
        lb = list(_LAND_RX.finditer(before))
        if lb and re.fullmatch(r"\s*(?:ช่วง|ตอน|ใน|ของ)?\s*", before[lb[-1].end():]):
            nm = _land_name(lb[-1].group("land"))
            if nm:
                return nm
        la = re.match(rf"\s*(?:ตอน|ช่วง|ใน|เวลา|ราว|ยาม)?\s*(?P<land>{_LAND_WORDS})", after)
        if la:
            nm = _land_name(la.group("land"))
            if nm:
                return nm
    return ""


def _clock_landing(body: str, now=None) -> str:
    """"จนถึงช่วง 1.00 น." · "จนมาถึงแปดโมง" — a clock time after the "จน…" that _LANDING keys on."""
    for st, en, hh in _clocks(body, now):
        if re.search(r"(?:จนถึง|จนกระทั่ง|จนกระทั้ง|จนเกือบ|ไปจนถึง|จนมาถึง|มาจนถึง|ไปจน|ถึงช่วง|จน|until|till|by)\s*"
                     r"(?:ช่วง|เวลา|ตอน)?\s*$", body[max(0, st - 16):st], re.I):
            return hh
    return ""


# TRUEHEART 12-27 · "เข้านอน… ตื่นเก้าโมงเช้า" (ยานขนส่ง T180 landed on wake_at 07:00) — asleep in this line, awake at the hour it names
_SLEPT = re.compile(r"นอน|หลับ|งีบ|sleep|slept|bed", re.I)
_WOKE_AT = re.compile(r"(?:ตื่น(?:นอน)?(?:ขึ้น)?(?:มา)?(?:อีกที)?|w[oa]ke(?:\s+up)?)\s*(?:ใน)?\s*(?:ตอน|เวลา|ช่วง|ราว\s*ๆ?|ประมาณ|at|around)?\s*$", re.I)


def _woke_landing(body: str, now=None) -> str:
    for st, en, hh in _clocks(body, now):
        w = _WOKE_AT.search(body[max(0, st - 30):st])
        at = max(0, st - 30) + (w.start() if w else 0)
        if w and _SLEPT.search(body[:at]) and not _SOFT_GUARD.search(body[max(0, at - 12):st]) \
                and not re.search(r"(?:ไม่|ให้|ปลุก)\s*$", body[max(0, at - 6):at]):
            return hh
    return ""


# SIAMFIX 12-29 · the player lands on a DATE ("ผ่านไปจนถึงบ่ายสองโมงวันที่ 13 มีนาคม" · "รุ่งขึ้นเช้าวันที่ 14 มีนาคม"): the prose went
# there and the clock stayed days behind. Read only behind a word that moves time, never a plan, a deadline or a memory.
_DATE_MOVE = re.compile(r"(?:ผ่านไป|ผ่านมา|ล่วงเลย|ล่วงไป|ล่วงถึง|จนถึง|จนกระทั่ง|จนมาถึง|ข้าม(?:เวลา)?ไป|ข้ามเวลา|รุ่งขึ้น|วันต่อมา|หลายวันต่อมา|until|skip(?:\s+ahead)?\s+to)", re.I)
_DATE_NOT = re.compile(r"จะ|ต้อง|นัด|กำหนด|ภายใน|ก่อน|ตั้งแต่|เมื่อ|อาจ|คง|ถ้า|หาก|ให้|รอ|ไว้|ว่า|ลงวันที่|will|must|by\s|if\s", re.I)
DATE_MAX_DAYS = 3700


def _date_landing(body: str, cfg: dict, now=None):
    """(minutes to go, exact) to the calendar date the line jumps to, or None. cfg `time_calendar` {months:[{name,days}], today:{month,
    dom, year}} is the world's own calendar on this turn (v2host) — without one, dates are not read at all."""
    cal = (cfg or {}).get("time_calendar") or {}
    months, today = cal.get("months") or [], cal.get("today") or {}
    names = [str(m.get("name") or "").strip() for m in months]
    if now is None or not today or not all(names):
        return None
    alt = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    rx = re.compile(rf"(?:วันที่\s*)?(?<!\d)(?P<d>\d{{1,2}}|(?:ยี่|{_TH_D})?สิบ(?:เอ็ด|{_TH_D})?|{_TH_D})\s*(?P<m>{alt})(?:\s*(?:ปี\s*)?(?:ค\.?ศ\.?\s*|พ\.?ศ\.?\s*)?(?P<y>\d{{3,4}}))?")
    for m in rx.finditer(body):
        head = body[max(0, m.start() - 48):m.start()]
        moves = list(_DATE_MOVE.finditer(head))
        if not moves:
            continue
        if _DATE_NOT.search(head[moves[-1].end():]) or _DATE_NOT.search(head[max(0, moves[-1].start() - 14):moves[-1].start()]):
            continue
        mi, d, y = names.index(m.group("m")), _th_int(m.group("d")), m.group("y")
        if not 1 <= d <= int(months[mi].get("days") or 31):
            continue
        cm, cd, cy = int(today["month"]), int(today["dom"]), int(today.get("year") or 0)
        ty = int(y) if y else None
        if ty is not None and ty - cy == 543:
            ty = cy
        days, k, yy = -cd, cm, cy                              # walk the world's own months, the way worldcal does
        while days < DATE_MAX_DAYS and not (k == mi and (ty is None or yy >= ty) and days + d >= 0):
            days += int(months[k].get("days") or 30)
            k += 1
            if k == len(months):
                k, yy = 0, yy + 1
        days += d
        if days < 0 or days > DATE_MAX_DAYS or (ty is not None and yy != ty):
            continue
        # the hour that belongs to the date: touching it, on either side
        near = [(abs(m.start() - en), hh) for st, en, hh in _clocks(body, now) if 0 <= m.start() - en <= 6]
        near += [(st - m.end(), hh) for st, en, hh in _clocks(body, now) if 0 <= st - m.end() <= 10]
        land = min(near)[1] if near else ""
        if not land:
            lb = list(_LAND_RX.finditer(body[max(0, m.start() - 14):m.start()]))
            la = re.match(rf"\s*(?:ตอน|ช่วง|ใน|เวลา|ยาม)?\s*(?P<land>{_LAND_WORDS})", body[m.end():m.end() + 16])
            land = _land_name((lb[-1] if lb else la).group("land")) if (lb or la) else ""
        at = now
        if land:
            fw = _forward(land, now, cfg)
            at = (now + int(fw)) % 1440 if fw is not None else now
        go = days * 1440 + at - now
        if go > 0:
            return go
    return None


def _soft_landing(body: str, now=None) -> str:
    """SOFT · a scene header or a state that names an hour with no marker — '' when it is a habit, the past, a plan,
    or "this morning" (นี้)."""
    def ok(st, en):                                   # the word itself is in the window: "เมื่อ(?=เช้า)" must see the เช้า
        return not _SOFT_GUARD.search(body[max(0, st - 12):en]) and not _SOFT_AFTER.match(body[en:])
    for m in _SOFT_ANY.finditer(body):
        word = next((m.group(k) for k in "abcdef" if m.group(k)), None) or "เช้า"
        if not ok(m.start(), m.end()):
            continue
        nm = _land_name(re.sub(r"วัน\s*(?:นั้น|เดียวกัน)$|วัน|นั้น", "", word).strip()) or _land_name(word)
        if nm:
            return nm
    for st, en, hh in _clocks(body, now):
        if _SOFT_HEAD.match(body[:st]) or _SOFT_NOW.search(body[max(0, st - 14):st]):
            if ok(st, en):
                return hh
    lm = _LAND_RX.search(body)
    # a connective first ("พอตกเย็น" · "ครั้นค่ำ"), never a bare noun ("เย็นนี้…") — the "ตก…" words are verbs of their own
    if lm and _SOFT_HEAD.match(body[:lm.start()]) and (body[:lm.start()].strip() or lm.group("land").startswith("ตก")) \
            and ok(lm.start(), lm.end()):
        return _land_name(lm.group("land"))               # "พอตกเย็น…" · "ครั้นค่ำ…" — a connective first, never a bare noun
    return ""


def _forward(landing: str, now: int, cfg: dict = None) -> int:
    t = time_label_min(landing, cfg)
    return None if t is None else ((t - now) % 1440 or 1440)


def parse_player_timeskip_ex(text: str, cfg: dict = None, now_clock: int = None):
    """The player's own words → (time_passed dict or None, landing time str, this-turn-is-a-skip, kind).

    Everything returned is authoritative and overrides whatever the model reported, because the
    player stated it outright. cfg key `player_timeskip` (default on) turns the whole thing off.

    THREE kinds of statement come back, in falling order of certainty:
      landing   "เวลาผ่านไปจนถึงช่วงค่ำ" — the player named the hour the jump lands on. Nothing is
                estimated; the clock simply walks to that time of day.
      measured  "สามวันต่อมา"           — the player counted it. The number is taken as written.
      vague     "หลายชั่วโมงผ่านไป"      — the player stated a skip but not its length, so the
                engine prices it from _VAGUE_QTY/_VAGUE_STEP. This is the case that used to come
                back empty and get charged as an ordinary 8-minute turn: 87% of this player's
                skips. A jump they can predict is worth more than one the engine refuses to guess.
    TSKIP (10-19) adds two that need the clock (now_clock = minutes since midnight, keyword only):
      soft      a scene header / a state with no marker ("พอตกเย็น" · "ตอนนี้ก็ค่ำแล้ว") — only when near
      wake      "ตื่นมาอีกที" — to the morning at night, a nap by day
    A landing may now be a clock reading ("06:00") as well as a named part of the day.

    The refusal side is where the care goes, and it got STRICTER when the vague form started
    costing time. Under the old behaviour a false vague match was free — the turn advanced by the
    same eight minutes either way — so lines that merely mention a span were let through. Now a
    false match jumps the story days, so speech is stripped and referenced/hypothetical spans are
    rejected (see _QUOTED / _is_reference). A miss still costs only the old behaviour; a false
    positive costs a day that cannot be taken back."""
    if cfg is not None and not cfg.get("player_timeskip", True):
        return None, "", False, ""
    raw = str(text or "")
    if _ENGINE_HEAD.match(raw):    # an engine-composed turn ([OPENING_SCENE]…) — not the player's words
        return None, "", False, ""
    body = _ENGINE_BLOCK.sub(" ", raw)
    if not body.strip():
        return None, "", False, ""
    # The character's own speech is not the narrator stating a jump — remove it, keep the rest of
    # the line. Padded with a space so stripping a quote cannot fuse the words on either side.
    body = _QUOTED.sub(" ", body)
    if not body.strip():
        return None, "", False, ""
    cfg = cfg or {}
    now = None if now_clock is None else int(now_clock) % 1440

    def _land(rx):
        for m in rx.finditer(body):
            if _is_reference(body, m.start(), m.end()):
                continue
            name = _land_name(m.group("land"))
            if name:
                return name
        return ""

    go = _date_landing(body, cfg, now)                 # SIAMFIX · a calendar date outranks every other span in the line
    if go:
        return {"minutes": go}, "", True, "measured"
    landing = _woke_landing(body, now) or _land(_LANDING) or _land(_LANDING_EN) or _clock_landing(body, now)
    # Once a skip is established, the looser readings of the landing hour are allowed to fill in: the hour bound to the
    # next-day marker first (TSKIP), then "ช่วง/ตอน…", then a clock time or a header anywhere in the line.
    def _out(span, land=None, kind="measured"):
        if land is None:
            land = _day_landing(body, now) or landing or _land(_LANDING_LOOSE) or _soft_landing(body, now)
            if not land:
                cl = _clocks(body, now)
                land = cl[0][2] if cl else ""
        return span, land, True, kind

    if landing and now is not None and _forward(landing, now, cfg) == 1440 and not _DAY_NEXT.search(body):
        landing = ""                                   # "…จนมาถึงแปดโมง" said AT eight: the hour the scene is in, not +24 h
    for rx in (_SKIP_TRAIL, _SKIP_LEAD):
        for m in rx.finditer(body):
            if _is_reference(body, m.start(), m.end()):
                continue
            vague = m.group("vague")
            if vague and m.group("num"):               # "หลายสิบนาที" — tens of the unit, not one step of it
                field, mult = _unit_field(m.group("unit"))
                qty = (cfg.get("time_vague_qty") or {}).get(vague, _VAGUE_QTY.get(vague))
                if field and qty:
                    return _out({field: qty * _read_number(m.group("num")) * mult}, kind="vague")
                continue
            if vague:                              # "หลายวันต่อมา" — the engine owns this number too
                span = _vague_span(vague, m.group("unit"), cfg)
                if span:
                    return _out(span, kind="vague")
                continue
            field, mult = _unit_field(m.group("unit"))
            if not field:
                continue
            val = _read_number(m.group("num")) * mult
            if val <= 0:
                continue
            return _out({field: val})
    if _NEXT_DAY.search(body) or _day_landing(body, now):
        return _out({"days": 1})
    # A landing time alone IS the whole instruction ("เวลาผ่านไปจนถึงช่วงค่ำ"): no span is needed
    # because walking to that hour is the entire jump.
    if landing:
        return None, landing, True, "landing"
    # Last: a span stated without any "…ต่อมา/ผ่านไป" marker to hang it on. When the phrase names
    # its own quantifier and unit ("อยู่หลายชั่วโมง") that IS the length; otherwise ("เวลาผ่านไป")
    # nothing in the sentence gives one, so the stated default stands in.
    # A phrase that names its unit is preferred over one that does not, wherever each sits in the
    # line: «เวลาผ่านไปได้หลายชั่วโมง» contains BOTH, and the unit-less "เวลาผ่านไป" comes first.
    # Taking the earliest match would answer half an hour for a line that says three.
    hit = None
    for m in _VAGUE_SKIP.finditer(body):
        if _is_reference(body, m.start(), m.end()):
            continue
        q, u = (m.group("vq"), m.group("vu")) if m.group("vq") else (m.group("vq2"), m.group("vu2"))
        span = _vague_span(q, u, cfg) if q else None
        if span:
            return _out(span, kind="vague")
        hit = hit or m
    for m in _LONG_BARE.finditer(body):           # "เวลาผ่านไปนาน" — said long, no unit (v2 6C ⑤)
        if not _is_reference(body, m.start(), m.end()) and not _LONG_SAID.search(body[max(0, m.start() - 12):m.start()]):
            long_ = max(1, int(cfg.get("time_long_skip_min", LONG_SKIP_MIN) or LONG_SKIP_MIN))
            return _out({"minutes": long_}, kind="vague")
    if hit:
        # 🩸🩸 **นี่คือกองที่ตัวคุมเวลาเกิดมาเพื่อ**: เครื่อง *รู้* ว่าผู้เล่นสั่งข้ามเวลา แต่ในประโยค
        #    ไม่มีอะไรให้วัดเลย ⇒ ทุกใบโดน 30 นาทีเท่ากันหมด ไม่ว่าจะเป็น "จนกว่างานจะเสร็จ" หรือ
        #    "จนถึงเวลาที่ผมจะได้ออกเดินทาง". วัดจริง: 108 ใบใน 1,806 เทิร์น = 6.0%
        bare = max(1, int(cfg.get("time_bare_skip_min", BARE_SKIP_MIN) or BARE_SKIP_MIN))
        return _out({"minutes": bare}, kind="bare")
    # TSKIP · slept and woke ("ตื่นมาอีกที") — the hour it names, else the night ends in the morning / a day sleep is a nap
    wm = next((m for m in _WAKE.finditer(body) if not _is_reference(body, m.start(), m.end())), None)
    if wm:
        land = _land(_LANDING_LOOSE) or _soft_landing(body, now) or next((c[2] for c in _clocks(body, now)), "")
        if land and now is not None and _forward(land, now, cfg) == 1440:
            land = ""
        if land:
            return None, land, True, "wake"
        nap = int(cfg.get("time_nap_min", 90) or 90)
        if now is None:
            return {"minutes": nap}, "", True, "wake"
        nf, nt = int(cfg.get("time_night_from", 1200)), int(cfg.get("time_night_to", 300))
        night = now >= nf or now < nt
        return ({"minutes": _forward(_hhmm(int(cfg.get("time_wake_at", 420))), now)} if night else {"minutes": nap}), "", True, "wake"
    # TSKIP · SOFT — a header/state naming an hour: walk to it only when it is near, and only with the clock in hand
    if now is not None:
        land = _soft_landing(body, now)
        if land:
            fw = _forward(land, now, cfg)
            if fw is not None and fw <= int(cfg.get("time_soft_max_min", 960) or 960):
                return None, land, True, "soft"
    return None, "", False, ""

# ─── The span the NARRATION committed to (2026-08-24) ────────────────────────────────────────────
# เจ้านายเคาะ: the player writes "เวลาผ่านไป" and means it; the engine's phrase table answers 30
# minutes flat while Nara — reading the whole scene — narrates two hours, and the reader is told two
# hours. Measured on the live saves: of 50 turns where the player stated a skip, the Auditor's own
# time_passed came back ZERO on 28 (56%) and larger-than-the-table on 13, and NOT ONCE in 50 was it
# smaller. So the table is not a rival reading — it is a floor for the turns nobody read at all.
#
# The reading that matters is Nara's, because Nara is the half that SPEAKS to the player: once the
# prose says "สองชั่วโมงต่อมา" the reader has been told two hours, and a clock that disagrees is a
# contradiction they can see. Nara writes after the clock has already moved, so the correction lands
# on the NEXT turn — เจ้านาย's own call ("ให้มันในเทิร์นต่อไปว่าอีกที"), and it costs nothing: the
# Tagger already ships the full narration to the Auditor model every single turn.
#
# It is a DEBT, not a second clock: one number, owed and paid once, never a parallel ledger of "what
# time it really is" (the spine_day_derive rule). Nara is never told the debt exists — it learns the
# hour like everyone else, from the tracker, on the turn after.
NARR_DEBT_CAP_MIN = 4320      # 3 days. A correction is by nature an UNDER-read being topped up:
                              # when the player states a big skip the engine already charged it, so
                              # the gap is small. A four-figure "correction" is a misread, not a jump.

def narration_debt(narrated_min: int, charged_min: int) -> int:
    """How many minutes the narration says are still owed. Never negative, never unbounded.

    Never negative because time does not rewind through any gate in this module — a narration that
    implies LESS than the clock already spent is simply not a correction, and rewinding on a model's
    reading of prose is exactly the failure clock_anchor's own guard exists to prevent."""
    try:
        owed = int(narrated_min) - int(charged_min)
    except (TypeError, ValueError):
        return 0
    return max(0, min(NARR_DEBT_CAP_MIN, owed))

def apply_pacing(auditor_out: dict, index: dict, cfg: dict, frozen: bool = False,
                 player_input: str = "", debt_min: int = 0) -> int:
    """Per-turn entry: the Auditor's pacing label (+ time_passed on a skip, + explicit_date) → the
    clock. The ENGINE owns the rate — observation freezes the world, an action advances by the
    deterministic rate its size label prices, and a skip walks to the time of day the story lands
    on (falling back to the model's own {days,hours} when it names none). Before
    this, time could move only through a guessed integer `hours`, so scene-scale time rounded to 0
    and whole campaigns stalled at Day 1 08:00.

    game_day ALWAYS tracks elapsed story days (works even with the calendar toggle off) and never
    advances on OOC/meta turns — the day must not climb just because turns pass. The ISO calendar
    runs underneath every campaign (ensure_calendar): explicit_date anchors it through
    anchor_story_date — any direction for the story's FIRST date, never backward after that —
    and elapsed time advances it; an anchor turn does not ALSO advance. `ingame_date` decides only
    whether the player is SHOWN that date or a Day counter; it no longer decides what is recorded.

    frozen=True is the engine's own hold (pre-game setup, an authored opening scene): no story
    time has started or the turn is not a player action, so the clock must not creep.

    player_input is the player's raw message, read by parse_player_timeskip so that a skip the
    player STATED cannot be overruled by the pacing label — the 60%-dropped bug. It is optional
    and defaults to "" so every existing caller keeps working unchanged.

    Returns the minutes of story time that actually elapsed (the caller feeds the TIME_GAP nudge)."""
    cfg = cfg or {}
    minutes = 0
    if frozen or auditor_out.get("is_ooc"):       # off-topic/OOC/meta turns pass NO in-game time
        pacing = "observation"
    else:
        # The player's own words come FIRST and outrank the label. A span the engine can read
        # replaces the model's number outright; a skip it can only recognise (not measure) still
        # forces the label, so the jump can no longer be priced as an ordinary 8-minute beat.
        forced, landing, saw_skip, _kind = parse_player_timeskip_ex(player_input, cfg, now_clock=clock_minutes(index))
        # ⏳ กอง `bare` = "รู้ว่าข้ามเวลา แต่ในประโยคไม่มีอะไรให้วัด" ⇒ เลข 30 นาทีที่คืนมาไม่ใช่
        #    *คำของผู้เล่น* มันคือค่าที่ตารางยอมแพ้แล้วเดาให้. เมื่อตัวคุมเวลาตอบมาพร้อมใบเสร็จ
        #    (วลีที่มีอยู่จริงในบรรทัดผู้เล่น) คำตอบนั้นแน่กว่า ⇒ อย่าทับ
        #    🔑 ลำดับที่เจ้านายเคาะ: **ผู้เล่น > ตัวคุมเวลา > Auditor > ตาราง** — กอง `measured`
        #       กับ `vague` ยังเป็นของผู้เล่นเต็ม ๆ และยังชนะเหมือนเดิมทุกประการ
        if _kind == "bare" and isinstance(auditor_out.get("time_judge"), dict):
            forced = None
        if forced or landing:
            auditor_out = dict(auditor_out)       # copy: never mutate the caller's model output
        if forced:
            auditor_out["time_passed"] = forced   # engine owns the QUANTITY, model keeps skip_to
        if landing:
            # The player named the landing hour themselves ("เวลาผ่านไปจนถึงช่วงค่ำ"). That is the
            # most certain statement of the three and outranks both the model's guess and the
            # sub-day rule below — there is nothing left to estimate once the hour is named.
            auditor_out["skip_to"] = landing
        elif forced and time_span_min(forced) < 1440:
            # …a SUB-DAY span with no stated landing, where the two would fight and the model would
            # win. Measured live: "3 ชั่วโมงต่อมา ผมพักกินข้าวเที่ยง" → the Auditor read the lunch
            # and answered skip_to="noon", the anchor walk landed 50 minutes away, and the three
            # hours the player counted themselves were gone. The split is by SCALE, because the two
            # kinds of statement mean different things: a multi-day span is about WHICH DAY and the
            # story is entitled to name the hour it lands on ("วันต่อมา…แต่เช้า" is one night
            # ending at dawn, 17h — not 24h, which is the very case the anchor exists for), while
            # a span counted in hours or minutes IS the landing and has nothing left to name.
            auditor_out["skip_to"] = ""
        pacing = "skip" if saw_skip else pacing_of(auditor_out, cfg)
    landed = False
    if pacing == "skip":
        minutes = skip_minutes_of(auditor_out, index, cfg)
        landed = bool(minutes) and skip_anchor_of(auditor_out, cfg) is not None
        if not minutes:                           # "skip" with no number attached still has to move
            minutes = action_minutes_of(auditor_out, cfg)
    elif pacing == "action":
        # An action turn may ALSO state elapsed time ("สี่สิบนาทีต่อมา ผมเตรียมของ") — the two are
        # not alternatives, so both are charged. Only sub-wall spans reach here; anything longer
        # was already promoted to a skip by pacing_of. The skip branch above deliberately does NOT
        # add the action cost on top: when the story names where the jump LANDS (skip_to="morning")
        # the clock has to land on that hour, and eight minutes of change would move it off.
        minutes = action_minutes_of(auditor_out, cfg) + time_span_min(auditor_out.get("time_passed"))
    # Recording the date the FICTION stated is bookkeeping, not permission — see anchor_story_date
    # for why the old `cfg.get("ingame_date") and …` gate silently discarded every one of them, and
    # why the author's switch governs what is SHOWN instead. A campaign whose world keeps no
    # calendar is still protected, by the same thing that always protected it: its Auditor is told
    # to date a world only when its era implies a calendar, so it sends nothing here.
    # What THIS turn's own action cost, before last turn's debt rides along. Recorded because it is
    # the number the narration will be measured against: Nara narrates the span it thinks this turn
    # covered, and only the excess over what was already charged is owed. Keeping the two apart is
    # what stops a debt from being counted twice — pay 90 late, and the next turn must not read its
    # own 98-minute total as evidence that another 90 is due.
    paid = 0
    if minutes or debt_min > 0:
        # 🩸 These two keys were written unconditionally at first, and clock_test caught it: a turn
        # that passes NO story time must not touch the ledger AT ALL — not even bookkeeping. That
        # is a real invariant, not an over-strict assertion: "the clock did not move" and "nothing
        # was written" are the same promise to every reader downstream, and an observation turn
        # that quietly rewrites a field is the seed of the next two-clocks bug.
        index["last_turn_landed"] = landed     # SHIPPLAY 12-27 · this turn named its hour: the narration owes nothing on top
        index["last_turn_own_min"] = minutes   # this turn's OWN cost — the number a narration is
                                               # measured against, kept clear of any debt riding along
        if landed and debt_min > 0:
            # SHIPPLAY 12-27 · "จนถึงสองทุ่ม" is an hour on the clock, not a length: the debt is inside the walk to it.
            # Live: 07:00 → 20:00 plus 14 h of debt landed at 10:02 the next day.
            paid = max(0, min(NARR_DEBT_CAP_MIN, int(debt_min)))
        elif minutes and debt_min > 0:
            # Only on a turn already spending story time. A frozen/OOC turn passes no in-game time
            # by rule, and a debt IS in-game time — so it waits rather than creeping the clock
            # through the one gate this whole module exists to keep shut.
            paid = max(0, min(NARR_DEBT_CAP_MIN, int(debt_min)))
            minutes += paid
        index["last_debt_paid_min"] = paid  # the caller clears the debt only on what was truly paid
    anchored = anchor_story_date(index, auditor_out.get("explicit_date"),
                                 established=bool(cfg.get("ingame_date")))
    # Advancing it is not a permission — it is bookkeeping, and now unconditional. The calendar
    # exists in every campaign (ensure_calendar), so leaving it parked while game_day moved would
    # recreate exactly the split this change removes: two numbers for one moment, disagreeing.
    # ONE unit for every path (days/hours fold into minutes upstream), so what the gate advances and
    # what this returns can never drift apart — the caller's TIME_GAP nudge reads real elapsed time.
    clock_advance(index, calendar=not anchored, minutes=minutes)
    return minutes
