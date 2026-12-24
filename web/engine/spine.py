"""Schedule notes, story spine, premise

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import re
from web.engine.clock import advance_date
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
# ─── Author schedule (OC): the author's OWN setup notes → in-game countdown ───────────────────
# The original-campaign twin of the fanfic timeline above. A fanfic gets its countdown from the
# SOURCE WORK (run_codex_timeline reads the wiki). An original campaign has no wiki to read — its
# schedule lives in what the author typed into the World / Character build tabs ("the power fails
# in the third week", "he knocks on the door on day 3"). Nothing ever read those lines as TIMES,
# so an OC campaign began with a dead clock: World/07_Timeline.json never existed and
# active_events stayed [] for the whole playthrough — even though the day-based event engine
# underneath it (seed_timeline_events → tick_events → due_day) was already built and running.
#
# So this pass supplies only the missing INPUT. It writes the SAME World/07_Timeline.json shape
# the Codex pass writes, which is why seed_timeline_events, _events_view, tick_events and the
# Showrunner's countdown view all work on it with no line of theirs changed.
#
# AUTHOR-CONFIRMED BY DESIGN: the scan PROPOSES, the author fixes the days and drops what it read
# wrong, and only then is anything written. That gate is the point, not politeness — the failure
# here is a model reading "he came back three years ago" as a countdown, and a wrong date on the
# clock is indistinguishable from a right one once play starts. A scan touches no file.
AUTHOR_SCHED_MAX       = 12      # most beats one scan may propose
AUTHOR_SCHED_NOTE_CAP  = 14000   # ceiling on the notes text handed to the reader
AUTHOR_SCHED_RAW_TURNS = 40      # author-side build turns read per tab (oldest→newest, tail kept)
AUTHOR_SCHED_DAY_MAX   = 3650    # a "day" past this is a misread, not a schedule (10 in-game years)
_SCHED_IMPACTS = {"small", "medium", "large"}

def _schedule_notes_text(db: Path) -> str:
    """The author's setup material, as labelled blocks for the Schedule Reader.

    Both layers are sent on purpose. The distilled canon (worldbook / cast / opening) is what the
    build Auditor chose to keep, and a timing phrase often survives it only as a summary. The RAW
    author turns are the author's own sentence — which is where a schedule is actually stated, and
    the only place `when_text` can be quoted from verbatim. Only the AUTHOR side of each build tab
    is sent: the co-builder's replies are proposals the author may never have accepted, and reading
    a date out of one would schedule something the author never agreed to."""
    parts = []
    canon = H.format_canon(db, 4000)
    if canon:
        parts.append(f"[WORLDBOOK]\n{canon}")
    cast = []
    for prof in (H._load_npcs(db) or []):
        if not isinstance(prof, dict) or not prof.get("name"):
            continue
        bits = [str(prof.get("name") or "").strip()]
        for k in ("descriptor", "goal", "knowledge"):
            v = str(prof.get(k) or "").strip()
            if v:
                bits.append(v)
        cast.append(" — ".join(bits))
    if cast:
        parts.append("[CAST]\n" + "\n".join(cast))
    opening = H._opening_text(db)
    if opening:
        parts.append(f"[OPENING]\n{opening}")
    for mode in ("world", "character", "maincharacter"):
        turns = H.load_build_history(db, mode).get("turns", [])[-AUTHOR_SCHED_RAW_TURNS:]
        said  = [str(t.get("author") or "").strip() for t in turns if isinstance(t, dict)]
        said  = [s for s in said if s]
        if said:
            parts.append(f"[AUTHOR_NOTES_{mode.upper()}]\n" + "\n".join(said))
    return "\n\n".join(parts)[:AUTHOR_SCHED_NOTE_CAP]

def _distill_schedule(notes: str, lang_dir: str, sec: dict, cfg: dict) -> list:
    """Schedule Reader: pull the happenings the author already placed in time. Returns [] with no
    notes, no model, or nothing scheduled — an empty answer is a legitimate answer here, so it is
    never treated as a failure."""
    if not (notes or "").strip():
        return []
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "Schedule.txt"),
                      {"language_directive": lang_dir, "notes": notes,
                       "max_events": AUTHOR_SCHED_MAX},
                      sec, cfg, "codex.schedule", timeout=120)
    events = []
    if isinstance(out, dict):
        for e in (out.get("events") or []):
            if not isinstance(e, dict) or not str(e.get("title") or "").strip():
                continue
            try:
                day = int(e.get("day"))
            except (TypeError, ValueError):
                continue                          # no usable day = not a schedule; drop it
            if not (1 <= day <= AUTHOR_SCHED_DAY_MAX):
                continue
            imp = str(e.get("impact") or "medium").strip().lower()
            events.append({
                "title":     str(e["title"]).strip()[:120],
                "summary":   str(e.get("summary") or "").strip()[:600],
                "when_text": str(e.get("when_text") or "").strip()[:120],
                "day":       day,
                "impact":    imp if imp in _SCHED_IMPACTS else "medium",
                "cast":      [str(c).strip() for c in (e.get("cast") or []) if str(c).strip()][:8],
            })
    events.sort(key=lambda e: e["day"])
    return events[:AUTHOR_SCHED_MAX]

def author_schedule_events(rows: list) -> list:
    """Coerce the author's CONFIRMED rows into stored timeline events.

    `day` is 1-based story day, because that is the number the author reads and edits on screen
    ("the power fails on day 21"). `due_day` is the engine's absolute game_day, which starts at 0
    on the story's first day — so the conversion is day-1, done here, once. Getting this backwards
    fires every beat a day early, and nothing downstream would report it."""
    out = []
    for i, r in enumerate((rows or []), 1):
        if not isinstance(r, dict) or not str(r.get("title") or "").strip():
            continue
        try:
            day = int(r.get("day"))
        except (TypeError, ValueError):
            continue
        if not (1 <= day <= AUTHOR_SCHED_DAY_MAX):
            continue
        imp = str(r.get("impact") or "medium").strip().lower()
        due = day - 1
        out.append({"id": f"a{i}", "title": str(r["title"]).strip()[:120],
                    "summary": str(r.get("summary") or "").strip()[:600],
                    "impact": imp if imp in _SCHED_IMPACTS else "medium",
                    "cast": [str(c).strip() for c in (r.get("cast") or []) if str(c).strip()][:8],
                    "when_text": str(r.get("when_text") or "").strip()[:120],
                    "when": f"day:{due}", "due_day": due, "status": "scheduled"})
    out.sort(key=lambda e: e["due_day"])
    return out

def schedule_is_fanfic(db: Path) -> bool:
    """True when this campaign's timeline is a researched SOURCE spine. The author-schedule path
    must never write over one: the Codex spine carries canon outcomes and its own past/future
    split, and there is no backup of it."""
    tl = H.load_timeline(db)
    return bool(str(tl.get("source") or "").strip()) or tl.get("origin") == "codex"

# ─── Spine graph: the edges between beats (2026-08-15-plotlane) ──────────────
# Until now the spine was a FLAT LIST. Reading `Zombie Apocalypse 3.0` you can see a1→a2→a3→a4 is
# obviously one escalating line (power fails in patches → more often → almost always → cut for good),
# but nothing in the file says so, so cutting the feeder beats moved the big one by exactly zero days.
# `feeds` is that missing sentence: "this beat pushes THAT one along". `weight` is how hard it pushes.
#
# 🔑 The engine owns every number. The author (and later the Showrunner) picks a WORD — small/medium/
# large — and the arithmetic lives here, the same split GameClock and NPC stats v5 settled on (labels
# measured 6× steadier than numbers over 221 turns). Nothing consumes `weight` yet: pressure/shift is
# a later piece that needs two floors เจ้านาย has not set. Storing the graph is deliberately inert.
SPINE_WEIGHTS   = ("small", "medium", "large")
SPINE_TIERS     = ("major", "beat")        # major = the far-off big one · beat = a midpoint on the way
SPINE_MAX_BEATS = 40                       # a spine past this is a misread, not a plan
SPINE_MAX_FEEDS = 4                        # edges out of one beat
SPINE_MAX_WAKES = 4                        # branches one dormant beat may open

# ─── Phase B: the branch (2026-08-16, plan §4.8) ─────────────────────────────
# เจ้านาย's answer to "an event the player smashed flat" was **หลับ · ปลุกได้** — dormant, wakeable,
# never deleted. Phase A made a major sleep; this is the other half: what the world does INSTEAD.
#
# A `latent` beat sits in the spine fully written and off every clock — seed_timeline_events only
# ever seeded `scheduled`, so the storage for this existed by accident before the feature did. When a
# major goes dormant its `wakes` ids flip latent→scheduled and _seed_new_spine_beats puts them on the
# live clock, which is the same door a beat written mid-play already walks through.
#
# 🔑 `wakes` is NOT a second `feeds`. feeds is where pressure FLOWS (and so must never form a cycle);
# wakes is a trigger that fires once when a beat falls dormant. Keeping them apart is what lets a
# branch point back at the arc it replaces without beat_edges refusing the graph as circular.
SPINE_STATUSES  = ("scheduled", "latent", "past", "done")

# ─── When does a beat happen? Three input dialects, ONE stored answer ────────
# 💥💥 The first version of this lane took only `day` (story-day offset) and `due_turn`, and refused
# any beat carrying neither. Both halves of that were right on their own and fatal together: the
# prompt forbids the model from inventing numbers (an invented date cannot be un-invented), and the
# engine refuses beats with no number. Measured on เจ้านาย's own two sessions the deadlock cost
# 6 of 7 beats in a historical campaign and 5 of 5 in a sci-fi one — including a perfectly-formed
# graph with every edge correct. Same shape as the vagueskip bug: knowing what the author meant and
# then pricing it as nothing fails exactly as hard as not knowing.
#
# 🔑 The fix is NOT a new time unit. game_day is already the middle time — it advances whether or
# not the calendar is switched on, and the ISO date is a skin over it (clock_advance moves both in
# step). A third stored number would recreate the "two clocks disagreeing" scar. What was missing is
# the way IN. So: the author (or model) speaks whichever dialect their world has, and everything is
# converted here, once, into due_day and nothing else.
#
#   a calendar date  "1914-07-28" / "22 มกราคม 1905" / "3047"  → due_day  (needs a story start date)
#   a story phase    opening / early / mid / late              → due_day  (via PHASE_DAY_BAND)
#   a plain offset   day:N                                     → due_day
#
# 💥 2026-08-17-daysonly — there used to be a second stored answer, `due_turn`, and the scar the
# paragraph above warned about is exactly what it became. เจ้านาย's call: the in-game DAY is the
# only unit, the player moves it themselves, and a world that is not moved does not move. That is
# also how Echo V7 ran every countdown it had. See assign_phase_clocks for the measurement.
SPINE_PHASES = ("opening", "early", "mid", "late")
# How fast this world moves, as a word the model may set once for the whole spine. Multiplies the
# band. The engine owns the arithmetic; the model never sees these numbers.
SPINE_PACE = {"crisis": 0.4, "unsettled": 1.0, "steady": 2.0, "slow": 4.0}
SPINE_PACE_DEFAULT = "unsettled"
# Phase → the in-game DAY band, the other half of the same idea (2026-08-16, plan §5.6). The turn
# band above measures how much of the STORY the player has read; this measures how far the WORLD has
# moved, so the tempo multiplier belongs here in full while the turn band only feels it faintly —
# a besieged city and a becalmed court both take about as many scenes to get to know.
# Bands rather than points for the same anti-stacking reason, and calibrated against the worked
# examples in §5.8: steady×2 puts an opening beat on day 4 and crisis×0.4 puts one on day 1.
PHASE_DAY_BAND = {"opening": (2, 6), "early": (7, 20), "mid": (21, 50), "late": (51, 110)}

_TH_MONTHS = ("มกรา", "กุมภา", "มีนา", "เมษา", "พฤษภา", "มิถุนา",
              "กรกฎา", "สิงหา", "กันยา", "ตุลา", "พฤศจิกา", "ธันวา")
_EN_MONTHS = ("jan", "feb", "mar", "apr", "may", "jun",
              "jul", "aug", "sep", "oct", "nov", "dec")
_ISO_RE   = re.compile(r"\b(\d{3,4})-(\d{1,2})(?:-(\d{1,2}))?\b")
_YEAR_RE  = re.compile(r"\b(\d{3,4})\b")
_DAYNUM_RE = re.compile(r"\b(\d{1,2})\b")

def parse_story_date(text: str) -> str | None:
    """Free text → an ISO date string, or None when the text names no date.

    Handles what the two real sessions actually produced: `1914-07-28`, `28 กรกฎาคม 1914`,
    `22 มกราคม 1905`, `July 1914`, and a bare `1914`. A year-only or month-only answer is filled
    forward to the 1st — coarse, but a beat placed in the right year beats a beat thrown away, and
    `when_text` keeps the author's exact words alongside it so the coarseness stays visible.

    Deliberately NOT a general date parser: it accepts only shapes that cannot mean anything else,
    because a wrong date here is a plot beat firing in the wrong decade with nothing to report it."""
    s = (text or "").strip().lower()
    if not s:
        return None
    m = _ISO_RE.search(s)                                    # 1914-07-28 / 1914-07
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3) or 1)
        return _iso_or_none(y, mo, d)
    mo = 0
    for i, name in enumerate(_TH_MONTHS, 1):                 # กรกฎาคม / กรกฎา
        if name in s:
            mo = i; break
    if not mo:
        for i, name in enumerate(_EN_MONTHS, 1):
            if re.search(r"\b" + name, s):
                mo = i; break
    ym = _YEAR_RE.search(s)
    if not ym:
        return None
    year = int(ym.group(1))
    if not mo:
        return _iso_or_none(year, 1, 1)                      # bare year → 1 Jan, coarse on purpose
    head = s[:ym.start()] + s[ym.end():]                     # a day number, but never the year again
    dm = _DAYNUM_RE.search(head)
    return _iso_or_none(year, mo, int(dm.group(1)) if dm else 1)

def story_date_precision(text: str) -> str:
    """How exact the date in this text actually was: "day", "month", or "year".

    Kept because a coarse date is a GUESS the engine made, not something the author said. A bare
    "1914" becomes 1 January 1914 so the beat can be scheduled at all — but that placement must be
    movable later, while a date the author gave to the day must not be. Without this distinction
    the repair pass below cannot tell "I rounded this" from "the author means exactly this"."""
    s = (text or "").strip().lower()
    if not s:
        return ""
    m = _ISO_RE.search(s)
    if m:
        return "day" if m.group(3) else "month"
    has_month = any(n in s for n in _TH_MONTHS) or any(re.search(r"\b" + n, s) for n in _EN_MONTHS)
    ym = _YEAR_RE.search(s)
    if not ym:
        return ""
    if not has_month:
        return "year"
    head = s[:ym.start()] + s[ym.end():]
    return "day" if _DAYNUM_RE.search(head) else "month"

def enforce_graph_order(tl: dict, index: dict | None = None) -> list:
    """A beat must not fall on the calendar BEFORE something that feeds it.

    💥 Straight from replaying เจ้านาย's own historical session: the model gave the assassination of
    Franz Ferdinand as `1914-06-28` and the war it causes as a bare `1914`, which the year-filler put
    on 1 January — so the effect landed 178 days BEFORE its cause, on a spine whose arrows said the
    opposite. Nothing downstream could have noticed: both dates are valid, and the graph is only read
    for edges, not for order.

    Only beats whose date the ENGINE rounded are moved (date_precision year/month); a date the author
    or model gave to the day is left exactly where it is and reported instead. Returns the conflicts
    that could not be repaired, so an author reading their own contradiction is told rather than
    quietly corrected."""
    nodes = {e["id"]: e for e in (tl.get("events") or []) if isinstance(e, dict) and e.get("id")}
    start = story_start_date(index or {})
    unfixed = []
    for _ in range(len(nodes) + 1):                  # settle: moving one beat can push another
        moved = False
        for src in nodes.values():
            for dst_id in (src.get("feeds") or []):
                dst = nodes.get(dst_id)
                if not dst or not isinstance(src.get("due_day"), int) \
                        or not isinstance(dst.get("due_day"), int):
                    continue
                if dst["due_day"] > src["due_day"]:
                    continue                          # already in the right order
                if dst.get("date_precision") in ("year", "month"):
                    dst["due_day"] = src["due_day"] + 1
                    dst["when"] = f"day:{dst['due_day']}"
                    dst["date_nudged"] = True         # visible: the engine chose this, not the author
                    # The date must move WITH the day it stands for. Leaving when_date behind is
                    # exactly the "two numbers disagreeing" failure the rest of this file avoids:
                    # the beat would read as 1 January while firing at the end of June, and the
                    # author's own words are still safe in when_text either way.
                    if start:
                        dst["when_date"] = advance_date(start, dst["due_day"])[:10]
                    moved = True
                else:
                    unfixed.append({"beat": dst_id, "after": src.get("id")})
        if not moved:
            break
    seen, out = set(), []
    for u in unfixed:                                 # the settle loop can report one twice
        k = (u["beat"], u["after"])
        if k not in seen:
            seen.add(k); out.append(u)
    return out

def _iso_or_none(y: int, mo: int, d: int) -> str | None:
    from datetime import date
    try:
        return date(y, max(1, min(12, mo)), max(1, min(31, d))).isoformat()
    except ValueError:
        return None                                          # year out of range, or 31 Feb

def story_start_date(index: dict) -> str:
    """The calendar date the story's day 0 fell on, or "" when this campaign has no calendar.

    Storage keeps only where the clock is NOW (game_date) and how far it has come (game_day), so
    the origin is derived rather than stored — one number owning the truth, as everywhere else."""
    cur = (index or {}).get("game_date") or ""
    if not cur:
        return ""
    return advance_date(cur[:10], -int((index or {}).get("game_day", 0) or 0))[:10]

def date_to_due_day(iso: str, index: dict) -> int | None:
    """A calendar date → the engine's absolute game_day. None when this campaign has no calendar
    to measure against, or when the date falls before the story began (a beat in the past is not
    something to schedule — it is something that already happened)."""
    from datetime import date as _date
    start = story_start_date(index)
    if not start or not iso:
        return None
    try:
        a = _date.fromisoformat(start); b = _date.fromisoformat(iso)
    except ValueError:
        return None
    n = (b - a).days
    return n if n >= 0 else None

def normalize_spine_days(tl: dict, index: dict | None = None) -> list:
    """Make `due_day` agree with `when_date` on every dated beat. Returns what had to be corrected.

    🔑🔑 THE RULE, and the only one this file needs about spine clocks:
      · a beat that names a DATE → `due_day` is DERIVED. Recomputed from `when_date` every time,
        never trusted from storage. The date is the author's promise; the day number is arithmetic.
      · a beat with NO date → `due_day` is OWNED. Dealt by assign_phase_clocks or moved by pressure,
        stored, and never recomputed — there is nothing to derive it from.
    That is the same "one number owning the truth" split story_start_date already uses, and the
    spine was the last place in this engine still keeping a second copy that could drift.

    💥💥 What drifting cost, measured on `Spider Man But-` (2026-08-21): FIVE of six dated beats
    carried a day that contradicted their own date — 2026-10-09 stored as day 8, 2026-05-10 as day 9,
    2026-08-15 as day 14. Every one of those numbers is that date's DAY-OF-MONTH minus one. The chain,
    reproduced end to end against this very function's neighbours:
      ① the Plot lane sent `{"phase":"early","day":4}` for "4 กุมภาพันธ์ 2026" with when_text EMPTY,
         so sanitize_spine_beat's day-looks-like-a-date guard — which reads when_text — saw nothing
         to object to and stored 4-1 = 3;
      ② the author then gave every beat its real date ("ผูกกับวันอย่างเดียว"), but the calendar was
         not switched on yet, so date_to_due_day returned None and the row fell through to
         `prev.get("due_day")` — writing the CORRECT when_date beside the WRONG day;
      ③ switching the calendar on ran backfill_spine_days, which only ever FILLS, so it stepped over
         all five. Nothing downstream compares the two fields, so nothing ever said a word.
    The player's calendar panel then showed "4 ก.พ. 2026" and "อีก 2 วัน" side by side — both
    plausible alone, and the screen was the last place that could have caught it.
    Result: the October climax was queued to fire on day 8, BEFORE the May beat on day 9 and the
    August beat on day 14 — the out-of-order spine of 2026-08-17-daysonly, back by another road.

    ⛔ A date the calendar cannot measure — before day 0, or no calendar at all — is left exactly as
    it is rather than guessed at. spine_day_conflicts reports those; this function only ever fixes
    what it can prove."""
    if not story_start_date(index or {}):
        return []                                     # no calendar: nothing to measure against
    fixed = []
    for e in (tl.get("events") or []):
        if not isinstance(e, dict):
            continue
        iso = str(e.get("when_date") or "").strip()
        if not iso:
            continue                                  # dateless beat owns its own day — never touched
        dd = date_to_due_day(iso, index or {})
        if dd is None or e.get("due_day") == dd:
            continue
        fixed.append({"beat": e.get("id"), "when_date": iso,
                      "was": e.get("due_day"), "now": int(dd)})
        e["due_day"] = int(dd)
        e["when"] = f"day:{int(dd)}"
    return fixed


def sync_live_spine_days(db: Path, index: dict | None = None) -> list:
    """Bring the LIVE countdown rows back in step with the spine they were copied from.

    The queue keeps its own `due_day` because the Showrunner is allowed to move one (see
    apply_showrunner_events). That copy is what let the wrong day outlive the fix on the spine:
    `Spider Man But-` had five queue rows still holding day-of-month arithmetic long after the
    beat itself carried a real date.

    ⛔ Only rows this engine copied and nobody has since MOVED are touched:
      · `kind` must be "timeline" — an event the world invented at play time has no spine row to
        agree with, and its day is its own.
      · a row carrying `resched_turn` is left alone forever. That marker is written the moment the
        Showrunner reschedules, precisely so a deliberate move can never be mistaken for drift.
    Measured before writing this: across all 12 campaigns on disk, ZERO queue rows disagreed with
    their spine, so no existing reschedule is being stepped on today — the marker exists for the
    next one. Returns what moved; writes only if something did."""
    p  = db / "Events" / "World_Chronicles.json"
    wc = H.load_json(p)
    if not isinstance(wc, dict) or not wc.get("active_events"):
        return []
    spine = {str(e.get("id")): e for e in (H.load_timeline(db, index).get("events") or [])
             if isinstance(e, dict) and e.get("id")}
    moved = []
    for row in wc["active_events"]:
        if not isinstance(row, dict) or row.get("kind") != "timeline":
            continue
        if row.get("resched_turn") is not None:
            continue                                  # the planner moved this on purpose
        src = spine.get(str(row.get("id")))
        if not src or not isinstance(src.get("due_day"), int):
            continue
        if not str(src.get("when_date") or "").strip():
            continue                                  # dateless beat: the queue copy is as good
        if row.get("due_day") == src["due_day"]:
            continue
        moved.append({"beat": row.get("id"), "was": row.get("due_day"), "now": src["due_day"]})
        row["due_day"] = src["due_day"]
    if moved:
        H.save_json(p, wc)
    return moved


def spine_day_conflicts(tl: dict, index: dict | None = None) -> list:
    """Dated beats whose stored day CANNOT be reconciled with their date — the residue
    normalize_spine_days is not allowed to touch, so it is reported instead of hidden.

    Only one cause reaches here today: a `when_date` that falls before the story's own first day.
    Kept separate from the normalizer on purpose — a repair and a complaint are different acts, and
    merging them is how the last silent contradiction stayed silent for 88 turns."""
    out = []
    if not story_start_date(index or {}):
        return out
    for e in (tl.get("events") or []):
        if not isinstance(e, dict):
            continue
        iso = str(e.get("when_date") or "").strip()
        if not iso or not isinstance(e.get("due_day"), int):
            continue
        if date_to_due_day(iso, index or {}) is None:
            out.append({"beat": e.get("id"), "when_date": iso, "why": "date_in_past"})
    return out


def backfill_spine_days(db: Path) -> dict:
    """Give a story day to every spine beat that named a calendar DATE before this campaign had a
    calendar to measure it against. Called when the calendar is switched on.

    💥 The bug this closes, found by เจ้านาย asking whether the order of two buttons mattered — it
    did. `date_to_due_day` needs a story start date, so a beat authored before the calendar existed
    came back with no `due_day`, and turning the calendar on afterwards recomputed NOTHING. On
    Rattanakosin Empire that is the whole spine: 21 beats carrying dates from 1905 to 1917, none of
    them on the day clock, because the timeline was written at 00:42:56 and the calendar switched on
    at 00:49:09. Six minutes decided whether half the feature existed, and nothing said so.

    Both stores are updated, because fixing only one is what makes two clocks disagree:
      · the SPINE gets the day (the author's record of when the thing happens)
      · the LIVE countdown row gets it too, for beats still ticking — a beat already on the queue
        would otherwise keep running on its turn clock alone while the spine claimed a date

    ⛔ Only ever FILLS IN. A beat that already has a due_day is never moved, an archived beat is
    never resurrected (its live row is gone and _seed_new_spine_beats skips known ids), and a date
    that falls before the story began stays refused — a beat in the past is not something to
    schedule. Idempotent: run it twice and the second run reports zero.
    """
    index = H.load_index(db)
    if not story_start_date(index):
        return {"dated": [], "past": [], "stale": 0}
    # 🔑 Read the RAW file first, before load_timeline's derive rule has run over it. Since
    # 2026-08-21-spineday a dated beat is dated the moment anyone reads the spine, so by the time
    # `tl` is in hand there is nothing left here to fill — and this report would have gone out
    # saying "0 beats dated" on the exact switch-press that dated the whole spine. What the author
    # is told must stay true no matter which layer did the work.
    raw = H.load_json(H.timeline_path(db))
    dayless = {str(e.get("id")) for e in ((raw or {}).get("events") or [])
               if isinstance(e, dict) and not isinstance(e.get("due_day"), int)}
    tl = H.load_timeline(db, index)
    dated, past = [], []
    for e in (tl.get("events") or []):
        if not isinstance(e, dict):
            continue
        if isinstance(e.get("due_day"), int):
            if str(e.get("id")) in dayless:
                dated.append(e.get("id"))              # it arrived here with no day and has one now
            continue                                   # already on the day clock — never move it
        iso = str(e.get("when_date") or "").strip()
        if not iso:
            continue                                   # phase/turn-only beat: nothing to measure
        dd = date_to_due_day(iso, index)
        if dd is None:
            past.append(e.get("id"))                   # earlier than day 0 — still correctly refused
            continue
        e["due_day"] = int(dd)
        e["when"] = f"day:{int(dd)}"
        dated.append(e.get("id"))
    # A cause must still not land after its effect. Only engine-padded dates get moved (the
    # date_precision rule inside), so an author's exact date is reported rather than overwritten.
    # 🩸 This return value used to be DROPPED on the floor. The detector was right and loud and
    # nobody was listening: on `Spider Man But-` it reported the same two conflicts on every build
    # turn from T5 to T9 while the author was told the spine had saved cleanly.
    conflicts = enforce_graph_order(tl, index)
    H.save_timeline(db, tl, index)

    # …and the live queue, for the beats still on it.
    p = db / "Events" / "World_Chronicles.json"
    wc = H.load_json(p)
    if isinstance(wc, dict) and wc.get("active_events"):
        by_id = {e["id"]: e for e in tl["events"] if isinstance(e, dict) and e.get("id")}
        touched = False
        for row in wc["active_events"]:
            if not isinstance(row, dict) or isinstance(row.get("due_day"), int):
                continue
            src = by_id.get(row.get("id"))
            if src and isinstance(src.get("due_day"), int):
                row["due_day"] = src["due_day"]; touched = True
        if touched:
            H.save_json(p, wc)
    # A row that already HELD a day is skipped by the loop above — which is exactly the gap the
    # stale copies lived in. This closes it for the rows the spine owns.
    sync_live_spine_days(db, index)
    # How many of the dates we just filled in are ALREADY behind the story's clock. They stay on the
    # queue and fire at the next turn, which is the honest reading of "it was due" — but the author
    # is told, for the same reason /api/schedule/save reports it: a date written for day 3 lands very
    # differently on day 40.
    today = H.clock_day(index)
    filled = {e["id"]: e for e in tl["events"] if isinstance(e, dict) and e.get("id") in set(dated)}
    stale = sum(1 for e in filled.values() if e["due_day"] < today)
    return {"dated": dated, "past": past, "stale": stale, "order_conflicts": conflicts}

def _spine_status(raw) -> str:
    """A beat's lifecycle word, constrained. `latent` is load-bearing rather than cosmetic: it is what
    keeps a branch out of seed_timeline_events (which seeds only `scheduled`), so a typo here is the
    difference between a backup arc waiting in the wings and one on the clock from turn one."""
    s = str(raw or "").strip().lower()
    return s if s in SPINE_STATUSES else "scheduled"

def _spine_claim_id(tl: dict) -> str:
    """Hand out the next never-reused beat id. Ids MUST be stable: `feeds` points at them, so the
    positional `a{i}` scheme used by the author-schedule door (author_schedule_events) silently
    re-points every edge the moment a row is inserted or deleted. A monotonic counter kept in the
    file cannot do that — a deleted id simply stops resolving, which beat_edges drops as dangling."""
    n = int(tl.get("next_beat_no") or 0) + 1
    tl["next_beat_no"] = n
    return f"p{n}"

def sanitize_spine_beat(row: dict, tl: dict, existing: dict | None = None,
                        index: dict | None = None, why: list | None = None) -> dict | None:
    """One author-facing row → one stored spine beat, or None when it carries no usable beat.

    `day` is 1-based story day (what the author reads); `due_day` is the engine's 0-based game_day,
    and since 2026-08-17-daysonly it is the only clock a beat fires on. The old second clock
    (`due_turn`) is preserved on beats that already carry one and never minted again — see
    tick_events for why it had to stop firing, and upcoming_events for how the player is now shown
    what they are choosing to leave waiting.

    A beat may instead arrive carrying `when_date` (any calendar dialect) or `phase` — see the
    converter block above. `phase` leaves here WITHOUT a turn on purpose: the band it maps to is
    shared, so the actual number is dealt out by assign_phase_clocks once the whole batch is known.

    `why` collects a short reason for every refusal. Refusals used to be silent, which is how two
    whole sessions were lost to a rule nobody could see firing."""
    def _no(reason, ttl=""):
        if why is not None:
            why.append({"title": ttl, "why": reason})
        return None
    if not isinstance(row, dict):
        return _no("not_a_beat")
    prev = existing or {}
    # An AMEND carries only what changed, so a row fixing just the summary has no title — falling
    # back to the stored one is what makes a partial edit partial. A NEW beat has no `prev` to fall
    # back to, so a nameless beat is still refused.
    title = str(row.get("title") or prev.get("title") or "").strip()
    if not title:
        return _no("no_title")
    when_text = str(row.get("when_text") if row.get("when_text") is not None
                    else prev.get("when_text") or "").strip()
    phase = str(row.get("phase") or prev.get("phase") or "").strip().lower()
    phase = phase if phase in SPINE_PHASES else ""

    # ── the calendar dialect ─────────────────────────────────────────────────
    iso = parse_story_date(str(row.get("when_date") or "")) or (
          parse_story_date(when_text) if row.get("when_date") is None else None)
    dated_day = date_to_due_day(iso, index or {}) if iso else None
    # A date that could not become a day has two very different causes, and telling them apart is
    # the difference between an author who knows what to fix and one who thinks the lane is broken.
    date_fail = ""
    if iso and dated_day is None:
        date_fail = "no_calendar" if not story_start_date(index or {}) else "date_in_past"

    # ── the plain offset, and the guard that made the historical case land wrong ──
    try:
        day = int(row.get("day"))
    except (TypeError, ValueError):
        day = None
    # 💥 `"Bloody Sunday — 22 มกราคม 1905"` arrived as day=22, and the engine read it as STORY DAY 22.
    # A day-of-month and a story-day offset are both small integers, so nothing downstream could ever
    # have caught it. When the text names a real date, that date wins and the bare number is dropped.
    if day is not None and iso:
        day = None
    # 🩸 …and the same mistake walked straight past that guard by leaving `when_text` EMPTY. On
    # `Spider Man But-` the Plot lane sent {"phase":"early","day":4} for "4 กุมภาพันธ์ 2026" with no
    # when_text at all, so `_looks_like_calendar("")` had nothing to object to and 4-1 = 3 was stored.
    # The engine no longer relies on that field being filled: a `day` that arrives with NO calendar
    # evidence anywhere AND a phase beside it is the shape of a model that had a date and reached for
    # the wrong key — `phase` already says when in the story, so the bare number adds nothing a real
    # story-day offset would need. Refused loudly rather than silently reinterpreted, and the author
    # is told which beat and why (spine_report_note).
    # ⛔ A plain `day` with no phase is still accepted — "day 5 of the story" is a legitimate thing
    # for an author to say, and refusing it would break the dialect [WHEN] promises.
    elif day is not None and phase and not when_text:
        return _no("day_without_evidence", title)
    elif day is not None and _looks_like_calendar(when_text):
        return _no("day_looks_like_date", title)
    if day is not None and not (1 <= day <= AUTHOR_SCHED_DAY_MAX):
        return _no("day_out_of_range", title)

    due_day = dated_day if dated_day is not None else (
              (day - 1) if day is not None else prev.get("due_day"))
    # The turn clock stopped being a clock on 2026-08-17-daysonly. A value already on disk is
    # carried through untouched — deleting a stored beat's field is not reversible and buys nothing,
    # since tick_events no longer looks at it — but a NEW one is never minted, and a row offering
    # one is not accepted as having named a time. A beat whose only "when" was a turn number now
    # falls to the same refusal as a beat with no time at all, which is the honest answer: it can
    # no longer fire.
    due_turn = prev.get("due_turn")
    # 🔑 A date the calendar cannot measure YET keeps its beat (2026-08-17-daysonly). Before this,
    # such a beat survived on the turn clock; with that gone it would have been refused at the door
    # and the author's dated beat lost. It is stored dayless instead, and `backfill_spine_days` (the
    # calendar switch's on-path) fills the day the moment there is a calendar to measure from.
    # ⛔ ONLY `no_calendar` earns that reprieve. `date_in_past` — a date before the story's own first
    # day — is still refused, because no later calendar will ever make it schedulable and keeping it
    # would put a beat on the books that silently never fires.
    waiting_for_calendar = bool(iso) and date_fail == "no_calendar"
    if due_day is None and not phase and not waiting_for_calendar:
        # Still refused — but now only when the row named NO time in any dialect at all, and the
        # reason says which wall it hit rather than leaving the author to guess.
        return _no(date_fail or ("date_unreadable" if when_text else "no_time"), title)
    imp  = str(row.get("impact") or prev.get("impact") or "medium").strip().lower()
    imp  = imp if imp in _SCHED_IMPACTS else "medium"
    wgt  = str(row.get("weight") or prev.get("weight") or imp).strip().lower()
    tier = str(row.get("tier") or prev.get("tier") or "beat").strip().lower()
    feeds = [str(f).strip() for f in (row.get("feeds") if row.get("feeds") is not None
                                      else prev.get("feeds") or []) if str(f).strip()]
    out = {
        "id":        str(prev.get("id") or "").strip() or _spine_claim_id(tl),
        "title":     title[:120],
        "summary":   str(row.get("summary") if row.get("summary") is not None
                         else prev.get("summary") or "").strip()[:600],
        "when_text": when_text[:120],
        "impact":    imp,
        "weight":    wgt if wgt in SPINE_WEIGHTS else imp,
        "tier":      tier if tier in SPINE_TIERS else "beat",
        "cast":      [str(c).strip() for c in (row.get("cast") if row.get("cast") is not None
                                               else prev.get("cast") or []) if str(c).strip()][:8],
        "feeds":     list(dict.fromkeys(feeds))[:SPINE_MAX_FEEDS],   # de-dup, keep author order
        "status":    _spine_status(row.get("status") or prev.get("status")),
    }
    # `wakes` — the branch this beat opens when it falls dormant (phase B). Self-references are
    # dropped here; ids that do not resolve are dropped at READ time by wake_latent_beats, for the
    # same reason feeds are: a batch may name a beat that appears later in the same batch.
    wakes = [str(w).strip() for w in (row.get("wakes") if row.get("wakes") is not None
                                      else prev.get("wakes") or []) if str(w).strip()]
    wakes = [w for w in dict.fromkeys(wakes) if w != out["id"]][:SPINE_MAX_WAKES]
    if wakes:
        out["wakes"] = wakes
    if phase:
        out["phase"] = phase
    if iso:
        out["when_date"] = iso            # kept as evidence: which date the day number came from
        prec = story_date_precision(str(row.get("when_date") or "") or when_text)
        if prec and prec != "day":
            out["date_precision"] = prec  # the engine filled the missing part → movable later
    if due_day is not None:
        out["due_day"] = int(due_day); out["when"] = f"day:{int(due_day)}"
    if due_turn is not None:
        out["due_turn"] = int(due_turn)
    return out

def _looks_like_calendar(text: str) -> bool:
    """True when the text is clearly naming a real date rather than a story-day offset — a 4-digit
    year, or a month name. Used only to REFUSE an ambiguous bare `day`, never to accept anything."""
    s = (text or "").lower()
    if re.search(r"\b\d{4}\b", s):
        return True
    return any(n in s for n in _TH_MONTHS) or any(re.search(r"\b" + n, s) for n in _EN_MONTHS)

def assign_phase_clocks(tl: dict) -> int:
    """Give every phase-labelled beat that still has no clock an absolute `due_day`.

    🔑 The model says WHEN IN THE STORY ('mid'); the engine says WHICH DAY. That split is the whole
    reason the sci-fi session produced a flawless graph and saved nothing — asked for a number the
    model correctly refused to invent one, and asked for a word it answers every time.

    💥💥 This used to deal out `due_turn`, and that is the change of 2026-08-17-daysonly: the DAY is
    now the only clock. เจ้านาย's call, and it is the right one — Echo V7 ran every countdown in
    days (`[X:T:name/5d]`) and had no turn clock anywhere. Why the turn clock existed, and why it
    had to go: it was a rescue for a world whose in-game day never moved, and in a spine that spans
    real history it did far more damage than the problem it patched. Measured on Rattanakosin's own
    save, every one of the 21 beats carries a `due_day` that is historically accurate to the day
    (Bloody Sunday day 21 = 1905-01-22 ✓, Tsushima day 146 = 1905-05-27 ✓, WW1 day 3468 =
    1914-07 ✓) — and not one of them fired on it. They all fired on the turn band instead, ten of
    them between turn 8 and turn 23, **in graph order rather than chronological order**, so the
    player met the Algeciras Conference of 1906 and the Franco-Siamese treaty of 1907 BEFORE Bloody
    Sunday of January 1905, all on in-game day 0. The Narrator then bent the facts to fit the stuck
    clock, narrating the Kaiser's Tangier visit (31 March 1905) as "31 December, just past".
    A perfectly accurate calendar was being overruled by a band of turn numbers that knew nothing.

    Existing `due_turn` values on disk are NOT deleted — they simply stop firing (see tick_events).
    Nothing is lost that way and the change reverses cleanly; deleting them would not.

    Two rules keep this from thrashing:
      · a beat that already HAS a day is never moved. Re-deriving the whole band on every save
        would shift beats the author has already seen, for no reason they could observe.
      · beats sharing a phase are spread across its band instead of stacking on one day, in graph
        order (a feeder before what it feeds) so the spread agrees with the story's own arrows.
    Returns how many beats were given a day."""
    events = [e for e in (tl.get("events") or []) if isinstance(e, dict)]
    pace   = SPINE_PACE.get(str(tl.get("pace") or SPINE_PACE_DEFAULT), 1.0)
    taken  = {e["due_day"] for e in events if isinstance(e.get("due_day"), int)}
    depth  = _beat_depth({e["id"]: e for e in events if e.get("id")})
    filled = 0
    for phase in SPINE_PHASES:
        # ⛔ A beat that names a real date is NEVER given a band day, even when it also carries a
        # phase. `when_date` is a promise of an exact day and the band is a guess for worlds that
        # have no calendar at all; letting the guess land first would win permanently, because
        # backfill_spine_days only ever FILLS a day and never moves one — so "22 มกราคม 1905" would
        # be quietly served as "day 7 of the story" for the rest of the campaign.
        pend = [e for e in events
                if e.get("phase") == phase and not isinstance(e.get("due_day"), int)
                and not e.get("when_date")]
        if not pend:
            continue
        lo, hi = PHASE_DAY_BAND[phase]
        lo, hi = max(0, round(lo * pace)), max(1, round(hi * pace))
        pend.sort(key=lambda e: (depth.get(e.get("id"), 0), str(e.get("title", ""))))
        step = max(1, (hi - lo) // max(1, len(pend)))
        for i, e in enumerate(pend):
            d = lo + i * step
            while d in taken:                      # never two beats on the same day
                d += 1
            e["due_day"] = d; e["when"] = f"day:{d}"; taken.add(d); filled += 1
    return filled

def _beat_depth(nodes: dict) -> dict:
    """How many arrows lead INTO each beat, longest-path style — a feeder is shallower than what it
    feeds. Depth-limited so a cycle (which beat_edges refuses at read time, but which can sit on
    disk) cannot spin here."""
    depth = {}
    for bid in nodes:
        seen, cur, d = set(), [bid], 0
        while cur and d < len(nodes) + 1:
            nxt = []
            for n in cur:
                for src, ev in nodes.items():
                    if n in (ev.get("feeds") or []) and src not in seen:
                        seen.add(src); nxt.append(src)
            if nxt:
                d += 1
            cur = nxt
        depth[bid] = d
    return depth

def beat_edges(db: Path) -> dict:
    """THE single reader of the spine graph. Everything that walks edges goes through here.

    One reader because the graph has three guards that must never disagree, and duplicating them is
    how they drift apart: an edge to a beat that no longer exists is DROPPED (deleting a beat must
    not strand its feeders), an edge to itself is dropped, and any edge that would close a CYCLE is
    dropped. The cycle guard is not hygiene — pressure is meant to propagate along these edges, so
    a→b→a is an engine that walks forever on a file the author can create in two clicks.

    Returns {nodes, edges, majors, dropped} where dropped explains every edge that did not survive,
    so the author can be told rather than left wondering why their line does nothing.

    The graph is the SPINE plus any live event that declared `feeds` (2026-08-16, plan §9.7). The
    Auditor is the only core that creates future events during play, so without that second source a
    consequence born mid-story could never join the long game — and it is a second SOURCE, not a
    second store: an emergent event stays in the live countdown where reset-play and undo already
    reach it, and is never written into the author's spine, which survives both."""
    tl    = H.load_timeline(db)
    nodes = {}
    for e in (tl.get("events") or []):
        if isinstance(e, dict) and str(e.get("id") or "").strip():
            nodes[str(e["id"]).strip()] = e
    for e in (H.load_json(db / "Events" / "World_Chronicles.json").get("active_events") or []):
        if not (isinstance(e, dict) and str(e.get("id") or "").strip() and e.get("feeds")):
            continue
        eid = str(e["id"]).strip()
        if eid in nodes:                              # a seeded spine beat — the spine's copy wins
            continue
        # ⛔ tier is forced, never read: `major` is what pressure accumulates ON, and an event the
        # Auditor minted this turn must not become the thing the whole graph is pointed at.
        nodes[eid] = {**e, "tier": "beat",
                      "weight": e.get("weight") or e.get("impact") or "medium"}
    edges, dropped = [], []
    for src, ev in nodes.items():
        for dst in (ev.get("feeds") or []):
            dst = str(dst).strip()
            if dst == src:
                dropped.append({"from": src, "to": dst, "why": "self"});    continue
            if dst not in nodes:
                dropped.append({"from": src, "to": dst, "why": "missing"}); continue
            # would this edge let dst reach src again? then it closes a loop → refuse it
            seen, stack = set(), [dst]
            while stack:
                cur = stack.pop()
                if cur in seen:
                    continue
                seen.add(cur)
                stack.extend(str(f).strip() for f in (nodes.get(cur, {}).get("feeds") or []))
            if src in seen:
                dropped.append({"from": src, "to": dst, "why": "cycle"});   continue
            edges.append({"from": src, "to": dst, "weight": ev.get("weight", "medium")})
    majors = [i for i, e in nodes.items() if e.get("tier") == "major"]
    return {"nodes": nodes, "edges": edges, "majors": majors, "dropped": dropped}

# ════════════════════════════════════════════════════════════════════════════
#  §9 · PLOT / TIMELINE + SHOWRUNNER — events the world runs on its own
#       โครงเรื่อง + ผู้กำกับเหตุการณ์ (โลกเดินของมันเองแม้ผู้เล่นไม่อยู่)
# ════════════════════════════════════════════════════════════════════════════
def seed_timeline_events(db: Path) -> int:
    """Seed the FUTURE timeline beats into the live countdown (active_events) — called at play-begin.
    Idempotent: skips if already seeded this playthrough. Each seeded event carries only its
    non-spoiler title as `text`; the outcome stays in the spine. Reset-play wipes World_Chronicles
    (clearing the flag + events), so the next play-begin re-seeds a fresh countdown from the kept
    spine. Returns how many events were seeded."""
    tl = H.load_timeline(db)
    events = [e for e in tl.get("events", [])
              if isinstance(e, dict) and e.get("status") == "scheduled"
              and isinstance(e.get("due_day"), int)]      # no day = no arrival (daysonly)
    if not events:
        return 0
    p  = db / "Events" / "World_Chronicles.json"
    wc = H.load_json(p)
    if not isinstance(wc, dict):
        wc = {}
    if wc.get("timeline_seeded"):
        return 0
    active = wc.get("active_events") or []
    have_ids = {e.get("id") for e in active if isinstance(e, dict)}
    added = 0
    _entry_from = ""
    for e in events:
        if e["id"] in have_ids:
            continue
        # ⛔ A beat on day 0 is where the story STARTS, not something that arrives in it — and the
        # spine has a field for that, `entry_point`, which is read by the Showrunner's premise and
        # planning passes. Measured 2026-08-23: the three Zombie saves fill entry_point and have no
        # day-0 beat; the two Spider Man saves leave it empty and each carry exactly one, "Story
        # begins on New Year's Day 2026" and "เริ่มเรื่องปี 4". Queued, those became a beat the
        # Narrator was ordered to make HAPPEN on turn 1 — and the order's own examples lead with
        # "someone arrives". The information is not thrown away; it is filed where it belongs.
        # An author who wants something to genuinely happen on the first day dates it day 1.
        if e.get("due_day") == 0:
            _entry_from = _entry_from or str(e.get("title") or "").strip()
            continue
        row = {"id": e["id"], "text": e["title"], "impact": e.get("impact", "medium"),
               "status": "active", "created_turn": 0, "kind": "timeline"}
        # Both clocks travel onto the live queue, and only the ones this beat actually has — a
        # key present with a null would make tick_events' isinstance checks read it as "no clock".
        if isinstance(e.get("due_day"), int):
            # ผ่านตัวเซ็ตใบเดียว ⇒ แถวที่หว่านใหม่ได้ `due_min` ติดตัวไปด้วย และค่าสองช่องตรงกัน
            # เสมอ. แกนเรื่องพูดภาษา *วัน* ⇒ ลงนาทีที่ต้นวัน = พฤติกรรมเดิมทุกไบต์
            H._set_event_due(row, e["due_day"] * H.EVENT_MIN_PER_DAY)
        if isinstance(e.get("due_turn"), int):
            row["due_turn"] = e["due_turn"]
        active.append(row)
        added += 1
    wc["active_events"] = active
    wc.setdefault("archived_events", [])
    wc["timeline_seeded"] = True
    H.save_json(p, wc)
    # File the day-0 beat where the story's starting point belongs, but only into an EMPTY slot: an
    # author who wrote their own entry point already answered this, and a beat title must not
    # overwrite it. Written after the queue is saved, so a failure here cannot cost the seeding.
    if _entry_from:
        _ep = tl.get("entry_point") or {}
        if not str(_ep.get("label") or "").strip():
            _ep = {**_ep, "label": _entry_from}
            _ep.setdefault("game_day", 0)
            tl["entry_point"] = _ep
            H.save_json(H.timeline_path(db), tl)
    return added

def _seed_new_spine_beats(db: Path) -> int:
    """Put spine beats added AFTER the story began onto the live clock. seed_timeline_events cannot
    do this: it is idempotent behind the `timeline_seeded` flag, which is exactly right at play-begin
    and means a beat written mid-play would sit in the spine doing nothing until a reset. Skips ids
    already live AND ids already archived — a beat that has fired must not come back by being edited.
    Returns how many were added; 0 before the first seeding (nothing to catch up with yet)."""
    p  = db / "Events" / "World_Chronicles.json"
    wc = H.load_json(p)
    if not isinstance(wc, dict) or not wc.get("timeline_seeded"):
        return 0
    active = wc.get("active_events") or []
    known  = {e.get("id") for e in active if isinstance(e, dict)}
    known |= {e.get("id") for e in (wc.get("archived_events") or []) if isinstance(e, dict)}
    added = 0
    for e in (H.load_timeline(db).get("events") or []):
        if not isinstance(e, dict) or e.get("status") != "scheduled" or e.get("id") in known:
            continue
        if not isinstance(e.get("due_day"), int):
            continue                                  # no day = nothing that can ever come due
        if e["due_day"] == 0:
            continue                                  # the story's starting point, not an arrival
        row = {"id": e["id"], "text": e.get("title", ""), "impact": e.get("impact", "medium"),
               "status": "active", "created_turn": int(H.load_index(db).get("current_turn", 0) or 0),
               "kind": "timeline"}
        if isinstance(e.get("due_day"), int):
            # ผ่านตัวเซ็ตใบเดียว ⇒ แถวที่หว่านใหม่ได้ `due_min` ติดตัวไปด้วย และค่าสองช่องตรงกัน
            # เสมอ. แกนเรื่องพูดภาษา *วัน* ⇒ ลงนาทีที่ต้นวัน = พฤติกรรมเดิมทุกไบต์
            H._set_event_due(row, e["due_day"] * H.EVENT_MIN_PER_DAY)
        if isinstance(e.get("due_turn"), int):
            row["due_turn"] = e["due_turn"]
        active.append(row); added += 1
    if added:
        wc["active_events"] = active
        H.save_json(p, wc)
    return added
