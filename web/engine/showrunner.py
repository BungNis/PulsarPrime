"""Plot, pressure, showrunner

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import json
import queue
import threading
from web.engine.clock import absolute_minutes
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
# ─── Showrunner: hidden third core — long-term plot arcs + a private director note ───
# A story planner that runs OFF the critical path (background worker, like the Tagger): after a
# finished play turn it maintains Plot/arcs.json — a small set of long-term ARCS plus ONE
# director_note that gently steers the NEXT Narrator turn. It writes no prose and no canon, and
# never overrides player agency (advisory only). Whole feature is gated by cfg['showrunner_enabled']
# (default OFF) — when off, load_plot returns empty and nothing here runs, so play is byte-identical.

SHOWRUNNER_ARC_CAP = 3
_SR_STATUSES = {"dormant", "active", "climax", "resolved"}

def plot_path(db: Path) -> Path:
    return db / "Plot" / "arcs.json"

def load_plot(db: Path) -> dict:
    p = plot_path(db)
    if p.exists() and p.stat().st_size:
        try:
            d = H.load_json(p)
            if isinstance(d, dict):
                return d
        except Exception as _e:
            _swallow("plot.load", _e)
    return {"arcs": [], "director_note": "", "updated_turn": -1}

def save_plot(db: Path, plot: dict):
    p = plot_path(db)
    p.parent.mkdir(parents=True, exist_ok=True)
    H.save_json(p, plot)

def _sanitize_plot(out: dict) -> dict | None:
    """Coerce the model's JSON into the stored shape: drop resolved/blank arcs, clamp tension,
    bound text, cap the active-arc count. Returns None when there is nothing usable."""
    if not isinstance(out, dict):
        return None
    arcs = []
    for a in (out.get("arcs") if isinstance(out.get("arcs"), list) else []):
        if not isinstance(a, dict):
            continue
        title = str(a.get("title", "") or "").strip()
        if not title:
            continue
        status = str(a.get("status", "active") or "active").strip().lower()
        if status not in _SR_STATUSES:
            status = "active"
        if status == "resolved":                     # its question is answered → drop from the living set
            continue
        try:
            tension = int(a.get("tension", 3))
        except (TypeError, ValueError):
            tension = 3
        arcs.append({
            "id":          (str(a.get("id", "") or "").strip() or f"arc{len(arcs) + 1}"),
            "title":       title[:120],
            "dark_future": str(a.get("dark_future", "") or "").strip()[:400],
            "status":      status,
            "next_beat":   str(a.get("next_beat", "") or "").strip()[:400],
            "tension":     max(1, min(5, tension)),
        })
    arcs = arcs[:SHOWRUNNER_ARC_CAP]
    note = str(out.get("director_note", "") or "").strip()[:600]
    evu  = _sanitize_event_updates(out.get("event_updates"))
    verdicts = sanitize_verdicts(out.get("verdicts"))
    if not arcs and not note and not evu and not verdicts:
        return None
    plot = {"arcs": arcs, "director_note": note}
    if evu:
        plot["event_updates"] = evu       # one-shot countdown adjustments; applied then dropped by the worker
    if verdicts:
        # ⛔ Same one-shot rule as event_updates, and for a sharper reason: arcs.json is rewritten
        # whole every pass, so a verdict left in it would be re-applied every three turns forever.
        plot["verdicts"] = verdicts
    return plot

def _sanitize_event_updates(evu) -> dict | None:
    """Coerce the Showrunner's countdown adjustments (M4 divergence, one layer): cancel a scheduled
    beat the player disrupted, or reschedule one. Bounded, id-only — the Showrunner may reshape the
    LIVE countdown (play state) but never writes core canon. Returns None when there's nothing valid."""
    if not isinstance(evu, dict):
        return None
    cancel = [str(i).strip() for i in (evu.get("cancel") or []) if str(i).strip()][:10]
    resched = []
    for r in (evu.get("reschedule") or []):
        if not isinstance(r, dict):
            continue
        rid = str(r.get("id", "") or "").strip()
        if not rid:
            continue
        # In-game DAYS, the only unit a beat is due in since 2026-08-17-daysonly. A `turns_left`
        # from an older prompt (or a retry in flight against a cached one) is DROPPED rather than
        # converted: the exchange rate between a day and a turn differs by two orders of magnitude
        # across this project's own campaigns (§5.1), so any conversion would be an invention.
        row = {"id": rid}
        try:
            row["days_left"] = max(0, int(r.get("days_left")))
        except (TypeError, ValueError):
            continue                      # a row naming no days moves nothing
        resched.append(row)
        if len(resched) >= 10:
            break
    if not cancel and not resched:
        return None
    out = {}
    if cancel:  out["cancel"] = cancel
    if resched: out["reschedule"] = resched
    return out

# ════════════════════════════════════════════════════════════════════════════
#  PRESSURE — what makes the edges the author drew actually DO something in play
#  (2026-08-15-pressure)
# ════════════════════════════════════════════════════════════════════════════
# The spine graph has been storable since 2026-08-15-plotlane and inert ever since: an author could
# draw "cutting the supply line feeds the war" and cutting it moved the war by exactly zero days.
# This is the layer that closes it.
#
# 🔑 The split is the same one this whole engine is built on. The Showrunner reads the scene and
# answers with a WORD about a midpoint it can actually see — blocked / fueled / gutted. It never
# judges the big event (that has not happened, so there is nothing to observe) and it never sees a
# number. The engine walks the edges, does the arithmetic, and moves the date.
#
# ⛔ `pressure` must NOT live in arcs.json: _sanitize_plot rewrites that file whole on every pass,
# so a value kept there would be re-guessed every three turns. It lives in the play state, which
# also means reset-play clears it and snapshot/undo carry it for free.
SR_VERDICTS = ("blocked", "fueled", "gutted")
# verdict × the beat's weight → points of pressure. Starting values, not measured — เจ้านาย's call
# was to ship and judge from play. Tunable per campaign in cfg without a restart.
SR_PRESSURE_TABLE = {
    "blocked": {"small": -5, "medium": -12, "large": -25},
    "fueled":  {"small":  5, "medium":  12, "large":  25},
    "gutted":  {"small":  0, "medium": -25, "large": -45},
}
SR_PRESSURE_START   = 50     # a spine begins at neutral; 0 = the big event is dead in the water
SR_PRESSURE_PER_RUN = 25     # 🔒 max points ONE Showrunner pass may move — the anti-avalanche rail
SR_VERDICTS_PER_RUN = 3
SR_SLEEP_AT         = 15     # below this the big event goes dormant …
SR_WAKE_AT          = 30     # … and only comes back above this. Two lines, never one: a single
                             # threshold makes a value hovering on the edge flip the world's biggest
                             # event on and off every three turns (the status_names band lesson).
SR_SHIFT_PER_POINT  = 0.02   # 1 point of pressure = 2% of the remaining wait
SR_LEDGER_KEEP      = 40

def pressure_path(db: Path) -> Path:
    return db / "Events" / "Pressure.json"

def load_pressure(db: Path) -> dict:
    d = H.load_json(pressure_path(db))
    if not isinstance(d, dict):
        d = {}
    d.setdefault("value", {})        # major beat id → current pressure
    d.setdefault("asleep", [])       # major beat ids currently dormant
    d.setdefault("ledger", [])       # append-only: why every change happened
    return d

def save_pressure(db: Path, p: dict) -> None:
    H.save_json(pressure_path(db), p)

def _pressure_of(p: dict, major_id: str) -> int:
    try:
        return int(p.get("value", {}).get(major_id, SR_PRESSURE_START))
    except (TypeError, ValueError):
        return SR_PRESSURE_START

def sanitize_verdicts(raw, cfg: dict = None) -> list:
    """The Showrunner's judgements on midpoints → a bounded, id-only list. Anything the model sends
    beyond the caps is dropped rather than trusted: three runs of unchecked verdicts is a war
    arriving three times faster with no reason a reader of the story could point at."""
    cfg = cfg or {}
    cap = max(1, int(cfg.get("showrunner_verdicts_per_run", SR_VERDICTS_PER_RUN)))
    out, seen = [], set()
    for v in (raw if isinstance(raw, list) else []):
        if not isinstance(v, dict):
            continue
        bid = str(v.get("beat", "") or "").strip()
        verdict = str(v.get("verdict", "") or "").strip().lower()
        if not bid or verdict not in SR_VERDICTS or bid in seen:
            continue                       # one verdict per beat per run — no stacking
        cause = str(v.get("cause", "") or "").strip()[:200]
        if verdict == "gutted" and not cause:
            continue                       # the biggest move must say why, or it does not happen
        seen.add(bid)
        out.append({"beat": bid, "verdict": verdict, "cause": cause})
        if len(out) >= cap:
            break
    return out

def apply_verdicts(db: Path, verdicts: list, turn: int, cfg: dict = None) -> dict:
    """Walk each verdict up the spine to whatever major event the beat feeds, move that event's
    pressure, and write down why. Returns a report; writes nothing when there is nothing to do.

    Reads the graph through beat_edges, never off the file, so the dangling/self/cycle guards apply
    here too — pressure must not propagate along an edge the engine refuses to acknowledge."""
    cfg = cfg or {}
    if not verdicts:
        return {"moved": {}, "asleep": [], "woke": [], "entries": []}
    graph = H.beat_edges(db)
    nodes, majors = graph["nodes"], set(graph["majors"])
    reach = {}
    for src in nodes:                                   # which major(s) does this beat end up feeding?
        seen, stack, hit = set(), [src], set()
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            if cur in majors and cur != src:
                hit.add(cur)
            for edge in graph["edges"]:
                if edge["from"] == cur:
                    stack.append(edge["to"])
        reach[src] = hit
    p = load_pressure(db)
    budget = max(1, int(cfg.get("showrunner_pressure_per_run", SR_PRESSURE_PER_RUN)))
    moved, entries = {}, []
    for v in verdicts:
        beat = nodes.get(v["beat"])
        if not beat:
            continue
        weight = str(beat.get("weight") or beat.get("impact") or "medium")
        delta  = SR_PRESSURE_TABLE.get(v["verdict"], {}).get(weight, 0)
        if not delta:
            continue
        for major in reach.get(v["beat"], ()):
            room = budget - sum(abs(x) for x in moved.values())
            if room <= 0:
                break
            step = max(-room, min(room, delta))         # 🔒 the per-run rail, applied to the sum
            before = _pressure_of(p, major)
            after  = max(0, min(100, before + step))
            if after == before:
                continue
            p.setdefault("value", {})[major] = after
            moved[major] = moved.get(major, 0) + (after - before)
            entries.append({"turn": int(turn), "beat": v["beat"], "verdict": v["verdict"],
                            "weight": weight, "cause": v.get("cause", ""), "major": major,
                            "pressure": f"{before}→{after}"})
    # Dormancy, with two thresholds so a value sitting near the line cannot flip the world's biggest
    # event on and off every few turns.
    asleep = set(p.get("asleep") or [])
    woke, slept = [], []
    for major in set(list(p.get("value", {}).keys())):
        val = _pressure_of(p, major)
        if major in asleep and val > int(cfg.get("showrunner_wake_at", SR_WAKE_AT)):
            asleep.discard(major); woke.append(major)
        elif major not in asleep and val < int(cfg.get("showrunner_sleep_at", SR_SLEEP_AT)):
            asleep.add(major); slept.append(major)
    p["asleep"] = sorted(asleep)
    if entries:
        p["ledger"] = (p.get("ledger") or []) + entries
        p["ledger"] = p["ledger"][-SR_LEDGER_KEEP:]
    if entries or woke or slept:
        save_pressure(db, p)
    return {"moved": moved, "asleep": slept, "woke": woke, "entries": entries}

def wake_latent_beats(db: Path, slept: list, turn: int = 0) -> list:
    """A major just went dormant → open the branch it was holding shut (phase B).

    Every `wakes` id on a beat that fell asleep flips latent→scheduled in the spine, and the ordinary
    mid-play seeder puts it on the live clock. Returns the ids actually woken.

    🔑 Why the world must answer at all: เจ้านาย's rule for a smashed event was หลับ, not ลบ — but a
    major going quiet with nothing behind it is a story where beating the plot ends the plot. The
    branch is what the world does INSTEAD, and it only exists once someone has written one, so a
    spine with no `wakes` behaves exactly as it did before this function existed.

    ⛔ One direction only: waking is never undone when a major climbs back above the wake threshold.
    A branch that opened has already been seeded, announced, and possibly played — retracting it
    would delete something the player watched happen, which is the one thing the archive rules in
    this engine exist to prevent."""
    if not slept:
        return []
    tl = H.load_timeline(db)
    by_id = {str(e.get("id") or "").strip(): e for e in (tl.get("events") or [])
             if isinstance(e, dict) and str(e.get("id") or "").strip()}
    woken = []
    for mid in slept:
        for wid in (by_id.get(mid, {}).get("wakes") or []):
            beat = by_id.get(str(wid).strip())
            if beat is not None and beat.get("status") == "latent":
                beat["status"] = "scheduled"
                woken.append(beat["id"])
    if woken:
        H.save_timeline(db, tl)
        H._seed_new_spine_beats(db)      # the same door a beat authored mid-play goes through
    return woken

# ════════════════════════════════════════════════════════════════════════════
#  PREMISE — the world's long game, laid out once when the author presses ▶
#  (2026-08-16, plan §9 · เจ้านาย's item ⑤)
# ════════════════════════════════════════════════════════════════════════════
# *"เมื่อกดเริ่มเล่นใหม่ทุกครั้ง โชรันเนอร์จะทำการสร้างอีเวนท์ใหญ่ไว้ล่วงหน้าโดยอ้างอิงจากโลก กฏของโลก
#   สิ่งที่มีอยู่แล้วขึ้นมา เพื่อเป็นการปูทางในระยะยาว ส่วนระยะสั้น ก็คอยรับจาก Audi ก็ได้"*
#
# 🔑 The model names a PHASE and a TEMPO; every number below is the engine's. That is not a style
# preference — measured across this project's own saves, `due_day:10` is ~180 turns away in
# Rattanakosin, ~420 in Zombie Apocalypse and NEVER ARRIVES in ไซไฟอวกาศ, so "in about ten days" is
# not a thing a model can know and not a thing it should be asked.
#
# The major gets a DAY clock only — เจ้านาย's call on the open question in §6.2. A player who never
# skips time will not reach it, and that is the accepted trade: the alternative is a world war that
# arrives because forty scenes were played, which is a floor made of the wrong material. The
# midpoints keep both clocks, so the road there is always walkable.
PREMISE_MIDPOINT_MAX   = 4
PREMISE_FIRST_DAY_CAP  = 7    # the earliest midpoint must be reachable within this many in-game DAYS,
                              # whatever tempo was chosen — a `slow` world multiplies the opening band
                              # by four (the eventcue lesson: a first beat far away is read by the
                              # player as a feature that does not work). There was a companion cap in
                              # TURNS until 2026-08-17-daysonly; the turn clock it capped is gone.

def premise_day_of(phase: str, slot: int, pace_mult: float) -> int:
    """Phase + position within that phase → the 1-based story day the author sees.

    `slot` spreads beats that share a phase across its band instead of stacking them on one day,
    which is the same rule assign_phase_clocks follows for turns and exists for the same reason:
    two beats on one date is the burst the event cap was built to stop."""
    lo, hi = H.PHASE_DAY_BAND.get(phase, H.PHASE_DAY_BAND["early"])
    lo, hi = max(1, round(lo * pace_mult)), max(2, round(hi * pace_mult))
    step = max(1, (hi - lo) // 3)
    return min(hi, lo + max(0, int(slot)) * step)

def premise_rows(out: dict, cfg: dict = None) -> tuple:
    """The Premise model's answer → spine rows ready for apply_spine_upsert, plus the tempo word.

    Returns ([] , tempo) when there is nothing usable. Every clock in the result is computed here;
    anything numeric the model sent is ignored on the way past."""
    cfg = cfg or {}
    if not isinstance(out, dict):
        return [], H.SPINE_PACE_DEFAULT
    tempo = str(out.get("world_tempo") or "").strip().lower()
    tempo = tempo if tempo in H.SPINE_PACE else H.SPINE_PACE_DEFAULT
    mult  = H.SPINE_PACE[tempo]
    major = out.get("major") if isinstance(out.get("major"), dict) else {}
    mtitle = str(major.get("title") or "").strip()
    mids = [m for m in (out.get("midpoints") or [])
            if isinstance(m, dict) and str(m.get("title") or "").strip()][:PREMISE_MIDPOINT_MAX]
    if not mtitle or not mids:
        return [], tempo      # a major with no road to it, or a road to nothing, is not a premise

    def _clean(m, keys=("title", "summary")):
        return {k: str(m.get(k) or "").strip()[:600 if k == "summary" else 120] for k in keys}

    # ── midpoints: phase → both clocks. `phase` rides along so assign_phase_clocks (which already
    #    owns the turn half, and already spreads within a band) deals the turn; the day is ours.
    order = {p: i for i, p in enumerate(H.SPINE_PHASES)}
    mids.sort(key=lambda m: order.get(str(m.get("phase") or "").strip().lower(), 1))
    if not any(str(m.get("phase") or "").strip().lower() == "opening" for m in mids):
        mids[0]["phase"] = "opening"      # §5.7: a premise silent through the whole opening is a
                                          # premise the player never learns exists
    rows, seen_phase = [], {}
    for m in mids:
        ph = str(m.get("phase") or "").strip().lower()
        ph = ph if ph in H.SPINE_PHASES else "early"
        slot = seen_phase.get(ph, 0); seen_phase[ph] = slot + 1
        w = str(m.get("weight") or "medium").strip().lower()
        rows.append({**_clean(m), "ref": f"pm{len(rows) + 1}", "tier": "beat",
                     "weight": w if w in H.SPINE_WEIGHTS else "medium",
                     "impact": w if w in H.SPINE_WEIGHTS else "medium",
                     "phase": ph, "day": premise_day_of(ph, slot, mult),
                     "cast": [str(c).strip() for c in (m.get("cast") or []) if str(c).strip()][:8],
                     "feeds": ["major"], "status": "scheduled"})
    # ⛔ The first step must be within reach whatever the tempo said. A `slow` world multiplies the
    # opening band by four, and "your first beat is on day 24" is how a feature gets reported as
    # broken by someone who simply stopped playing before it fired.
    # The turn half of this cap went away with the turn clock (2026-08-17-daysonly). The day cap is
    # what it always did the real work with anyway: a `slow` world's opening band multiplied out to
    # day 24, and this pulls the first step back inside the first week whatever the tempo said.
    rows[0]["day"]      = min(rows[0]["day"], PREMISE_FIRST_DAY_CAP)

    # ── the major: day clock only (§6.2, เจ้านาย: "ยอม — ผูกวันอย่างเดียว"), floored at a year and
    #    never nearer than the last step on the road to it.
    floor = max(1, int(cfg.get("showrunner_floor_days", SR_FLOOR_DAYS)))
    rows.append({**_clean(major), "ref": "major", "tier": "major", "weight": "large",
                 "impact": "large", "status": "scheduled",
                 "cast": [str(c).strip() for c in (major.get("cast") or []) if str(c).strip()][:8],
                 "day": max(floor, max(r["day"] for r in rows) + 1)})
    return rows, tempo

def build_premise(db: Path, sec: dict, cfg: dict) -> tuple:
    """One Premise pass (secondary model). Reads the built world and returns (rows, tempo) — a
    PROPOSAL only; nothing is written here, because the author confirms it on screen first."""
    if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return [], H.SPINE_PACE_DEFAULT
    pc = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
    cast = []
    for prof in (H._load_npcs(db) or []):
        if not isinstance(prof, dict) or not prof.get("name"):
            continue
        cast.append({"name": str(prof.get("name") or "").strip(),
                     "descriptor": str(prof.get("descriptor") or "").strip()[:200],
                     "goal": str(prof.get("goal") or "").strip()[:200]})
    # 🩸 The worldbook, NEVER World/06_Active_Laws.json — checked on ไซไฟอวกาศ, whose Laws file is
    # `{"laws": []}` and whose Politics file has empty factions AND empty conflicts, while its
    # worldbook holds 159 entries. Reading the field named "Laws" would return nothing and the model
    # would invent a world to fill the silence (plan §9.5).
    canon = H.format_canon(db, 4000)
    tl = H.load_timeline(db)
    msg = {"canon": canon or "(none yet)",
           "cast": cast[:20],
           "player_character": {"name": pc.get("name", ""), "profile": pc.get("description", "")},
           "opening": (H._opening_text(db) or "")[:2000],
           "entry_point": tl.get("entry_point") or {"label": "story start", "game_day": 0},
           # The author's pinned language beats the canon's — see showrunner_lang. A campaign whose
           # worldbook is English but whose story is Thai was getting premises aimed at the worldbook.
           "language_directive": H._lang_directive(canon, H.narration_lang(cfg))}
    out = H._codex_chat(read_prompt(H.PROMPTS / "Showrunner" / "Premise.txt"), msg, sec, cfg,
                      "showrunner.premise", timeout=120)
    return premise_rows(out, cfg)

SR_FLOOR_DAYS  = 365   # a big event must sit at least this far out in STORY time.
                       # There was a companion floor of 40 TURNS until 2026-08-17-daysonly, on the
                       # reasoning that 365 days at the then-natural rate of ~3 story days per 100
                       # turns is ~12,000 turns and nobody ever gets there. That reasoning described
                       # a world nobody could move; it is the thing this change fixed rather than a
                       # reason to keep a second unit. A player who wants the war sooner now skips
                       # toward it, and the "Still to come" panel is how they see it waiting.

def pressure_shifted_due(db: Path, cfg: dict = None) -> dict:
    """major beat id → the clock it ACTUALLY fires on, after pressure. {} when nothing is affected.

    One number owns the truth: the base date stays in the spine, the pressure stays in play state,
    and the fired-on date is computed here from both. Nothing stores the shifted value, so there is
    no second clock to drift out of step with the first.

      pressure 50 = neutral, the author's date stands.  above → sooner.  below → later.  0 → far off.

    ⛔ Two floors, both enforced, and a beat is never pulled inside either. ⛔ A dormant major is
    removed from the clock entirely rather than pushed — 'แทบไม่เกิดอีก' is a state, not a big number."""
    cfg = cfg or {}
    graph = H.beat_edges(db)
    if not graph["majors"]:
        return {}
    p = load_pressure(db)
    if not p.get("value") and not p.get("asleep"):
        return {}
    index = H.load_index(db)
    today, now_turn = H.clock_day(index), int(index.get("current_turn", 0) or 0)
    per_point = float(cfg.get("showrunner_shift_per_point", SR_SHIFT_PER_POINT))
    fl_days   = int(cfg.get("showrunner_floor_days", SR_FLOOR_DAYS))
    asleep    = set(p.get("asleep") or [])
    out = {}
    for mid in graph["majors"]:
        beat = graph["nodes"][mid]
        if mid in asleep:
            out[mid] = {"asleep": True}
            continue
        val = _pressure_of(p, mid)
        if val == SR_PRESSURE_START:
            continue                                  # neutral: the author's own date, untouched
        # Above neutral pulls the remaining wait in; below neutral stretches it out.
        factor = max(0.1, 1.0 - (val - SR_PRESSURE_START) * per_point)
        row = {}
        if isinstance(beat.get("due_day"), int):
            wait = max(0, beat["due_day"] - today)
            row["due_day"] = max(today + int(round(wait * factor)), fl_days)
        # The turn clock is no longer a trigger (2026-08-17-daysonly), so pressure no longer moves
        # it. Moving a number that fires nothing would only put a second, disagreeing figure back
        # in front of the planner — which is the two-clock confusion this change removed.
        if row:
            out[mid] = row
    return out

def apply_showrunner_events(db: Path, evu: dict, game_day: int, turn: int = 0) -> dict:
    """Apply the Showrunner's countdown adjustments to the LIVE active_events (never the timeline spine,
    never core canon). Cancel → archive the beat as 'diverged' (the player changed its course); reschedule
    → move its clock. Only touches events already on the clock; unknown ids are ignored. Returns a small
    report {cancelled, rescheduled} for logging/verification.

    🩸 A reschedule moves the DAY clock, which since 2026-08-17-daysonly is the only clock that
    fires. `turns_left` from a planner is accepted and ignored rather than refused: an old prompt or
    a retry in flight may still send one, and dropping it silently is correct where writing a
    `due_turn` nothing reads would put a second disagreeing number back on the beat.
    """
    if not isinstance(evu, dict) or not evu:
        return {"cancelled": [], "rescheduled": []}
    p = db / "Events" / "World_Chronicles.json"
    wc = H.load_json(p)
    if not isinstance(wc, dict):
        return {"cancelled": [], "rescheduled": []}
    active   = wc.get("active_events") or []
    archived = wc.get("archived_events") or []
    cancel   = set(evu.get("cancel") or [])
    resched  = {r["id"]: r for r in (evu.get("reschedule") or []) if isinstance(r, dict) and r.get("id")}
    kept, done_cancel, done_resched = [], [], []
    for ev in active:
        if not isinstance(ev, dict):
            kept.append(ev); continue
        eid = ev.get("id")
        if eid in cancel:
            # `wc["_turn"]` never existed, so every diverged beat was filed as closed on turn 0 — the
            # one permanent record of the player's biggest wins could not say when they happened.
            ev["status"] = "diverged"; ev["closed_turn"] = int(turn or 0)
            archived.append(ev); done_cancel.append(eid); continue
        if eid in resched:
            row = resched[eid]
            moved = False
            if isinstance(row.get("days_left"), int):
                H._set_event_due(ev, (int(game_day) + row["days_left"]) * H.EVENT_MIN_PER_DAY)
                moved = True
                # 🔑 Mark it. sync_live_spine_days keeps every other timeline row in step with the
                # spine, and without this marker it could not tell a deliberate move from a stale
                # copy — it would quietly undo the planner's decision on the very next tick.
                ev["resched_turn"] = int(turn or 0)
            if moved:
                done_resched.append(eid)
        kept.append(ev)
    if done_cancel or done_resched:
        wc["active_events"] = kept
        wc["archived_events"] = archived
        H.save_json(p, wc)
    return {"cancelled": done_cancel, "rescheduled": done_resched}

def showrunner_should_run(plot: dict, turn: int, cfg: dict) -> bool:
    """Cadence gate: seed as soon as a story has begun (never run yet), then refresh every N turns."""
    if not (cfg or {}).get("showrunner_enabled", False):
        return False
    if (plot or {}).get("updated_turn", -1) < 0:     # never planned yet → seed now
        return True
    every = max(1, int(cfg.get("showrunner_every", 3)))
    return (int(turn) % every) == 0

def _showrunner_timeline_view(db: Path, active_view: list) -> dict | None:
    """The story spine behind the Showrunner (M4): World/07_Timeline.json annotated with each beat's
    live countdown (days_left) so the planner can steer arcs along that trajectory and see which
    beats the player has already outrun. Returns None only when there is no spine at all — the key
    is then omitted, so a Showrunner call on a campaign with an empty calendar is unchanged.

    `origin` travels with it because the two kinds of spine mean different things to a planner:
    "codex" is an existing work's canon (what the world does because the source says so), "author"
    is the campaign author's own schedule (what the world does because they planned it). Both are
    the world's default trajectory and are steered the same way; the distinction exists so the
    prompt does not tell an original campaign it is a fanfic. The Showrunner is BACKSTAGE (A1): it
    sees full summaries/outcomes; the no-leak guard lives on director_note, not here."""
    tl = H.load_timeline(db)
    events = tl.get("events") or []
    if not events:
        return None
    # There is ONE clock again as of 2026-08-17-daysonly, so this reads the one number. The bug this
    # replaces is worth keeping in view: when a second clock existed, this line read only days_left
    # and every turn-clock beat arrived as `null`, which the prompt defines as "not on the clock" —
    # measured on Rattanakosin (turn 31, in-game day 0, 21-beat spine) all 7 live beats INCLUDING
    # BOTH MAJORS came through null, and the planner correctly declined to judge anything. Two
    # clocks meant every reader had to learn about both, and one of them always had not.
    live = {e.get("id"): e.get("days_left")
            for e in (active_view or []) if isinstance(e, dict)}
    closed = _archived_event_status(db)
    # Edges come from beat_edges, never straight off the file: it is the one place the dangling /
    # self / cycle guards live, and the planner must not be shown a line the engine will not walk.
    valid_feeds = {}
    for edge in H.beat_edges(db)["edges"]:
        valid_feeds.setdefault(edge["from"], set()).add(edge["to"])
    beats = []
    for e in events:
        if not isinstance(e, dict):
            continue
        eid = e.get("id")
        dl = live.get(eid)
        # days_left: on the live DAY clock (int), closed ('fired' = it happened / 'diverged' = the
        # player stopped it — never conflate the two), or history/unseeded (None).
        status = ("diverged" if closed.get(eid) == "diverged"
                  else "fired" if eid in closed else dl)
        row = {
            "id": eid, "title": e.get("title", ""), "summary": e.get("summary", ""),
            "impact": e.get("impact", "medium"), "cast": e.get("cast", []),
            "phase": "past" if e.get("status") == "past" else "future",
            "days_left": status,
        }
        if e.get("tier") == "major":
            row["tier"] = "major"        # the far-off one the midpoints feed — never judged directly
        if e.get("feeds"):
            row["feeds"] = [f for f in e["feeds"] if f in valid_feeds.get(eid, ())]
        beats.append(row)
    return {"origin": tl.get("origin", "") or "codex", "source": tl.get("source", ""),
            "entry_point": tl.get("entry_point", {}), "beats": beats}

def _archived_event_ids(db: Path) -> set:
    wc = H.load_json(db / "Events" / "World_Chronicles.json")
    if not isinstance(wc, dict):
        return set()
    return {e.get("id") for e in (wc.get("archived_events") or []) if isinstance(e, dict)}

def _archived_event_status(db: Path) -> dict:
    """id → how it left the live clock. `archived_events` holds BOTH endings and they are opposites:
    a beat that happened, and a beat the player successfully stopped from happening.

    💥 The whole feature turned on this. `_archived_event_ids` sweeps the archive without reading
    `status`, so a beat the Showrunner itself cancelled as "diverged" was handed back to the very
    next Showrunner pass labelled "fired" — the planner was told the war it just watched the player
    prevent had already broken out. Proven by probe before this was written, not read off the code.
    Same shape as the maturegate scar: a gate reading a value that used to mean one thing."""
    wc = H.load_json(db / "Events" / "World_Chronicles.json")
    if not isinstance(wc, dict):
        return {}
    return {e.get("id"): (e.get("status") or "fired")
            for e in (wc.get("archived_events") or []) if isinstance(e, dict) and e.get("id")}

def showrunner_lang(db: Path, cfg: dict) -> str:
    """The language the Showrunner must WRITE its arcs and director_note in.

    💥💥 Why this is not simply "the language of the canon", which is what Plan.txt's own [LANGUAGE]
    rule said and what `Premise.txt` gets via _lang_directive. Measured on `Spider Man But-`
    (2026-08-21): `Plot/arcs.json` is **Chinese in all 88 turns — 318 Chinese characters, ZERO Thai**,
    while every other file in the campaign is Thai and `narration_lang` is "Thai". The canon is the
    reason: its worldbook is 14,403 English characters to 333 Thai, so "match the canon" pointed at
    English, the rule named no language at all, and the secondary model (DeepSeek) settled into
    Chinese. `director_note_block` then fed that straight to a Thai Narrator every single turn.
    🔑 The author's pinned language wins over whatever the canon happens to be written in, because
    the Showrunner's output is read by the NARRATOR, not by the canon. Content language is only the
    fallback for campaigns that never pinned one.
    🔑 Everything the Showrunner writes lands in a prompt eventually, so "any language will do as
    long as the model understands it" was never true: the note steers prose the player reads."""
    v = H.narration_lang(cfg)
    if v:
        return v
    return H._dominant_lang(H.format_canon(db, 2000) or "")


def call_showrunner(db: Path, index: dict, sec: dict, cfg: dict, current_plot: dict) -> dict | None:
    """One Showrunner pass (secondary model, JSON object) — mirrors call_auditor's transport. Reads
    canon + player-character + recent history + the arcs maintained so far (plus, for fanfic, the source
    timeline + live countdown), returns the refreshed {arcs, director_note, event_updates}. Returns the
    sanitized plot, or None on failure (caller keeps the old plot)."""
    if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return None
    pc = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
    game_day = H.clock_day(index)
    active_view = H._events_view(H.load_json(db / "Events" / "World_Chronicles.json").get("active_events", []),
                               game_day, int(index.get("current_turn", 0) or 0),
                               now_min=absolute_minutes(index))
    msg = {
        "canon":            H.format_canon(db, 2000) or "(none yet)",
        "player_character": {"name": pc.get("name", ""), "profile": pc.get("description", "")},
        "recent_history":   H.get_recent_history(index, int(cfg.get("showrunner_history_turns", 8))),
        "current_arcs":     (current_plot or {}).get("arcs", []),
        "turn_number":      int(index.get("current_turn", 0) or 0),
    }
    tlview = _showrunner_timeline_view(db, active_view)   # fan-canon spine (None for OC → key omitted)
    if tlview:
        msg["timeline"] = tlview
        msg["live_countdown"] = active_view              # what is actually ticking now (canon + emergent)
        # 🔑 The ledger goes BACK IN as input, and it is a feature rather than bookkeeping. Without
        # it, three turns later this same planner sees a war that slid 40 days with no idea why and
        # "fixes" it back — undoing the player's own doing, repeatedly, invisibly.
        led = (load_pressure(db).get("ledger") or [])[-10:]
        if led:
            msg["what_the_player_changed"] = [
                {"turn": e.get("turn"), "beat": e.get("beat"), "verdict": e.get("verdict"),
                 "cause": e.get("cause", "")} for e in led]
    user_msg = json.dumps(msg, ensure_ascii=False)
    # 🔑 The language rides as its OWN system message, named out loud, rather than living only in
    # Plan.txt. Same reason [TURN_DIRECTIVE] had to leave the core (five times now): a rule that must
    # be obeyed on every single call cannot be one line inside a large cached prompt that is competing
    # with the campaign's own content. Plan.txt said "the same language as the canon/story" — a rule
    # naming no language, against a canon written in a third one — and lost 88 turns straight.
    _srlang = showrunner_lang(db, cfg)
    msgs = [{"role": "system", "content": read_prompt(H.PROMPTS / "Showrunner" / "Plan.txt")}]
    if _srlang:
        msgs.append({"role": "system", "content":
                     f"[LANGUAGE] Write EVERY human-readable field — title, dark_future, next_beat, "
                     f"director_note, cause — STRICTLY in {_srlang}. Every word of them must be in "
                     f"{_srlang}, regardless of the language of this prompt, of the JSON field keys, "
                     f"or of the canon you are shown. Do not mix languages. Beat ids and enum values "
                     f"(status, verdict, impact, weight, tier) stay exactly as specified."})
    msgs.append({"role": "user", "content": user_msg})
    payload = {
        "model": sec["model"], "temperature": 0.5,
        "messages": msgs,
        "response_format": {"type": "json_object"}, "stream": False,
    }
    headers = {"Authorization": f"Bearer {sec['api_key']}"} if sec.get("api_key") else {}
    out = H._chat_json(sec["url"], payload, headers, timeout=45, retries=1, tag="showrunner",
                     valid=lambda o: isinstance(o, dict) and ("arcs" in o or "director_note" in o))
    return _sanitize_plot(out) if out else None

_showrunner_queue: "queue.Queue" = queue.Queue(maxsize=64)
_showrunner_worker_started = False
_showrunner_worker_lock = threading.Lock()

# ─── The undo ↔ worker race, and why one guard is not enough ─────────────────
# The Showrunner runs in a background thread: it reads the campaign, spends up to 45s in the model,
# then writes back. `_claim_turn` keeps two /api/send calls from overlapping, but /api/undo takes no
# claim and neither does the worker — so a player who rewinds mid-call gets arcs and event edits
# computed from a future that no longer exists, written on top of the present.
#
# The obvious guard is compare-and-write on current_turn, and a probe showed it is HALF a guard:
# rewind then replay, and the turn number comes back to the same value on a different timeline, so
# the stale write sails through. The generation counter closes that: it only ever goes up, it lives
# in memory (a restart kills the worker too, so it need not survive one), and — the point — it
# cannot be rolled back by restore_snapshot, which rewrites every file in the campaign folder and
# would happily revert a counter stored on disk.
_PLOT_GEN: dict = {}
_PLOT_GEN_LOCK = threading.Lock()

def plot_generation(db) -> int:
    with _PLOT_GEN_LOCK:
        return _PLOT_GEN.get(str(db), 0)

def bump_plot_generation(db) -> int:
    """Call whenever the play state is rewound or wiped: every in-flight background plan is now
    describing a timeline that no longer exists."""
    with _PLOT_GEN_LOCK:
        n = _PLOT_GEN.get(str(db), 0) + 1
        _PLOT_GEN[str(db)] = n
        return n

def _showrunner_worker():
    """Single background consumer (serial, like the Tagger) so a fast player never spawns parallel
    planner calls that fight the live turn. Re-reads index + plot from disk (the finished turn is
    already logged) so it plans against the real post-turn state."""
    while True:
        job = _showrunner_queue.get()
        try:
            H.timing_bind(job.get("_tctx") or {"campaign": Path(job["db"]).name})   # 0-a: this job's labels, not the last one's
            db, sec, cfg = job["db"], job["sec"], job["cfg"]
            index = H.load_index(db)
            plot  = load_plot(db)
            seen_turn, seen_gen = int(index.get("current_turn", 0) or 0), plot_generation(db)
            out   = H.call_showrunner(db, index, sec, cfg, plot)
            # 🩸 10-03 · check-then-write under the campaign lock restore_snapshot holds: before, an undo could wipe the
            #    folder BETWEEN _plot_still_current and save_plot (same race as the Tagger's — see _tag_worker). The model
            #    call above stays outside the lock, so an undo never waits on it.
            with H.campaign_lock(db):
                if out and _plot_still_current(db, seen_turn, seen_gen):
                    evu = out.pop("event_updates", None)      # one-shot: apply to the live countdown, don't persist in arcs.json
                    if evu:
                        apply_showrunner_events(db, evu, H.clock_day(index), seen_turn)
                    vds = out.pop("verdicts", None)           # one-shot too — see _sanitize_plot
                    if vds:
                        _rep = apply_verdicts(db, vds, seen_turn, cfg)
                        # A major the player just pushed into dormancy hands the world its fallback.
                        # Kept out of apply_verdicts so that function stays "move pressure, say why":
                        # this one writes the spine and the live clock, which is a different authority.
                        wake_latent_beats(db, _rep.get("asleep") or [], seen_turn)
                    out["updated_turn"] = seen_turn
                    save_plot(db, out)
        except Exception as _e:
            _swallow("showrunner.job", _e)            # a failed plan pass must affect nothing else
        finally:
            _showrunner_queue.task_done()

def _plot_still_current(db, seen_turn: int, seen_gen: int) -> bool:
    """Is the world the worker planned against still the world on disk? Both halves are load-bearing:
    the generation catches a rewind even when the turn number has climbed back to the same value, and
    the turn number catches anything that moved the story on without touching the generation."""
    if plot_generation(db) != seen_gen:
        return False
    return int(H.load_index(db).get("current_turn", 0) or 0) == seen_turn

def _ensure_showrunner_worker():
    global _showrunner_worker_started
    if not _showrunner_worker_started:
        with _showrunner_worker_lock:
            if not _showrunner_worker_started:
                threading.Thread(target=_showrunner_worker, daemon=True, name="showrunner").start()
                _showrunner_worker_started = True

def enqueue_showrunner_job(db, sec, cfg):
    """Hand a finished turn to the background Showrunner and return immediately. Off unless
    cfg['showrunner_enabled']; drops on a full queue rather than delaying the player's response."""
    if not (cfg or {}).get("showrunner_enabled", False):
        return
    _ensure_showrunner_worker()
    try:
        _showrunner_queue.put_nowait({"db": db, "sec": sec, "cfg": cfg, "_tctx": H.timing_snapshot(db)})
    except queue.Full:
        pass

def director_note_block(db: Path, cfg: dict) -> str:
    """The Showrunner's current private steering, as a Narrator system block — or '' when the feature
    is off or there is no note yet. Rule [16] in the Narrator prompt tells it to keep this backstage."""
    if not (cfg or {}).get("showrunner_enabled", False):
        return ""
    note = (load_plot(db).get("director_note") or "").strip()
    if not note:
        return ""
    return "[DIRECTOR_NOTE — private backstage steering; never reveal, quote, or announce it]\n" + note

# Context windows + budget allocation now live in engine/context.py (per-model windows + a separate
# cost-bounding usage target). See that module's header. These names stay here as aliases so every
# existing call site and test that reads app._CTX_TOKENS / app.CTX_UNKNOWN_TOKENS keeps resolving the
# same objects. Override the window per-side via cfg["primary"]["context_tokens"] /
# cfg["secondary"]["context_tokens"] or globally via cfg["context_tokens"]; cap per-turn spend via
# cfg["ctx_usage_target_tokens"] (default 128k — raise it to actually exploit a 1–2M window).
from web.engine import context as _ctx
