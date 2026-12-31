"""v2 phase 2 · the central calculator (phase 1) wired to a save: walk the actors a turn looks at,
apply the events a Beat Plan label turned into, and read values back as WORDS.

Nothing here decides anything: which actors, which events and to what minute all come from the
turn. A model never sees a number from this module — only band words (plan 1.3.1).
"""
import copy
from . import store
from .derive import DERIVE
from .reasons import Collector
from .rules import Rules
from .values import band_of, narrated
from .walker import Ctx, new_state, walk, apply_event

_RULES = None


def rules() -> Rules:
    global _RULES
    if _RULES is None:
        _RULES = Rules()
    return _RULES


def _known(race) -> str:
    from . import races as RACES
    return RACES.known(race)


def race_of(card: dict, db=None) -> str:
    """The BODY this card walks with — K3b: its race's own body file, else the world's stand-in (World/races.json
    body_as), else human (races.body). The card itself keeps the real race id."""
    from . import races as RACES
    return RACES.body(db, (card or {}).get("race"))


def ctx_for(race, seed, collector=None, db=None, aid=None):
    return _ctx(race, seed, collector, db, aid)


def _meter_mods(db, aid, now=None) -> dict:
    """The meter mods of one person: an on unlock, then a working drug — floors higher, caps lower, speeds multiply."""
    from fractions import Fraction
    from . import unlock as UL
    out = dict(UL.mods_all(db, aid, "meter."))
    try:
        from . import subs as SB
        s = SB.mods_all(db, aid, "meter.", now)
    except Exception:
        s = {}
    for k, v in (s or {}).items():
        u = out.get(k) or {"up": Fraction(1), "down": Fraction(1), "floor": None, "cap": None}
        fl = [x for x in (u.get("floor"), v.get("floor")) if x is not None]
        cp = [x for x in (u.get("cap"), v.get("cap")) if x is not None]
        out[k] = {"up": u["up"] * v["up"], "down": u["down"] * v["down"],
                  "floor": max(fl) if fl else None, "cap": min(cp) if cp else None}
    return out


def _ctx(race, seed, collector=None, db=None, aid=None):
    R = rules()
    view = R.view(race)
    c = Ctx(view, R.links_for("actor", view), has=R.has_fn(race), derive=DERIVE, seed=seed,
            reasons=collector.add if collector else None)
    if db is not None and aid:                          # UNLK3 + SUBSTANCE · unlocks and drugs speed / hold the meters
        c.mods = (aid, lambda now=None: _meter_mods(db, aid, now))
    return c


def load(db, aid, race, t_min):
    """The actor's walked state, or a fresh one that starts existing NOW (not at minute 0 — an
    actor first looked at on day 9 did not starve through days 1-8)."""
    st = store.load(db, "actor", aid)
    if st is None:
        st = new_state("actor", aid, rules().view(race), race, int(t_min))
    else:
        st["race"] = race        # K3b · the body as of now (a stand-in body · a real one added later · an old "elf")
    return st


def walk_all(db, cards: dict, ids, to_min: int, seed: str, collector: Collector = None, care: bool = False, mode: str = "normal",
             care_span: bool = False, sleep_through=(), no_sleep=(), night_sleep=None) -> dict:
    """Walk each actor in `ids` to `to_min` (catch-up — same bytes as stepping, phase 1 1.7.2) and
    save it. Returns {id: state}. Phase 3: the actor's wound list rides along (state["_body"], in
    memory) so bleeding and pain are live, and the wound clock ticks at every day boundary crossed.
    SLEEPSKIP 11-08: `sleep_through` / `no_sleep` are sets of actor ids whose player line said they slept
    through (or did not sleep during) this gap — per actor, so walking the PC never puts the others to bed.
    `night_sleep` = the actor ids that get the race's automatic night (None = every actor, as direct callers
    and the skipper's PC walk use). The turn passes {PC}: an NPC's sleep is the world's action (its place moves,
    its schedule/brain decides) — flagging them asleep where they stand would sleep the guard in the market."""
    from . import body as B
    out = {}
    for aid in dict.fromkeys(ids):
        race = race_of(cards.get(aid), db)
        st = load(db, aid, race, to_min)
        bd = B.load(db, aid)
        st["_body"] = bd
        changed = walk_state(st, bd, to_min, seed, _ctx(race, seed, collector, db, aid), care=care, mode=mode,
                             care_span=care_span, sleep_through=aid in sleep_through, no_sleep=aid in no_sleep,
                             night_sleep=night_sleep is None or aid in night_sleep
                             # HOMES 12-29 · a background person nobody walked for days (after a skip) slept their nights too: they came
                             # back into view awake for two weeks, or still in the sleep they were left in
                             or to_min - int(st["t_min"]) >= 1440)
        mess_after(db, st)
        if changed:
            for m in bd.pop("new_marks", []):
                B.add_mark(db, aid, m)
            B.save(db, aid, bd)
        store.save(db, st)
        out[aid] = st
    return out


def walk_state(st: dict, bd: dict, to_min: int, seed: str, ctx, care: bool = False, mode: str = "normal", wash: bool = False,
               exert=(), care_span: bool = False, sleep_through: bool = False, no_sleep: bool = False,
               night_sleep: bool = True) -> bool:
    """In memory: walk one actor's meters to `to_min`, stopping at each day boundary to tick its wounds.
    The ONE path both play (walk_all) and the numbers table (tools/v2_body_sim.py) use. → wounds changed?
    `care`: only a play turn passes it (skip_meals) — without it a walk is the same bytes however it is
    stepped (body_test W1), which is what the numbers table and the unconscious hours (death) rely on.
    `mode` "skip" (6C long skip only): the walker's coarse cells — within the declared error of a big step.
    `wash` (kept for older callers): a wash is now part of every care skip, not only the skipper's.
    `exert` (6C skipper only): minutes the PC trained their body through a skip — `skill.trained` there, as a roll would.
    SLEEPSKIP 11-08: `care_span` = the enclosing skip is a care skip even when this piece alone is shorter than
    min_hours (the skipper splits a skip at midnight) · `sleep_through` = the player's line says the PC slept
    through this gap (wake at its end) · `no_sleep` = the line says they did not sleep (no automatic night) ·
    `night_sleep` = this body gets the race's automatic night (the PC; an NPC's sleep is its place/schedule)."""
    from . import body as B
    st["_body"] = bd
    changed, t = False, st["t_min"]
    meals, care = skip_meals(st, t, to_min, force=care_span) if care else ([], None)
    every = int((care or {}).get("relieve_every_hours") or 0) * 60
    breaks = list(range(int(t) + every, int(to_min), every)) if every else []   # a skip: up to the toilet now and then
    cs = (care or {}).get("coarse_sleep") or {}
    if care:                                   # ordinary life off screen: the race's bed/rise rule the night, not the
        ctx = _care_ctx(ctx)                   # on-screen collapse/nap triggers (a 2 h nap at 13:00 used to eat the night)
    # SLEEPSKIP 11-08 · the night the skipped hours pass through is ordinary life: to bed at the race's night hour,
    # up in the morning. Before this the care path had no sleep at all, so a skipped night/2 days walked the body
    # awake — need.sleep climbed to 100 and life.sleep_debt grew (real save ห้องเหงาๆ T43/T45).
    if care and sleep_through:                 # the player's line: the PC slept through the whole gap
        if not _asleep(st):
            apply_event(_link(cs.get("on") or "sleep.start"), st, ctx)
        beds, rises = [], []
    else:
        beds, rises = ([], []) if (no_sleep or not night_sleep) else (_night_marks(care, t, to_min) if care else ([], []))
        if care and night_sleep and not no_sleep and cs and not _asleep(st):
            left = _night_left(cs, t)
            if left >= int(cs.get("min_hours") or 0) * 60:   # the gap begins mid-night: the rest of it is sleep
                apply_event(_link(cs.get("on") or "sleep.start"), st, ctx)
    washes = _washes(care, t, to_min) if care else []
    exert = [int(m) for m in exert if int(t) < int(m) <= int(to_min)]
    while t < to_min:
        nxt = min([int(to_min), (t // 1440 + 1) * 1440] + [m for m in meals + breaks + beds + rises + washes + exert if m > t])
        walk(st, nxt, ctx, mode)              # 6C · "skip" = the coarse cells of a long time skip (plan 1.7.1)
        if nxt in meals:                       # skip care: a meal the skipped hours passed through
            apply_event(_link(care["event"]), st, ctx)
        if nxt in breaks and care.get("end"):  # …and the toilet — never a forced accident in hours the player skipped
            apply_event(_link(care["end"]), st, ctx)
        if nxt in beds:                        # SLEEPSKIP · to bed at night, up in the morning
            apply_event(_link(cs.get("on") or "sleep.start"), st, ctx)
        if nxt in rises:
            apply_event(_link(cs.get("off") or "sleep.end"), st, ctx)
        if nxt in washes:
            apply_event(_link(care["wash"]), st, ctx)
            st["_washed"] = True                   # VOICEPLAY V3 · the wash takes the mess off (mess_after, where the db is)
        if nxt in exert:
            apply_event(_link(_trains_event()), st, ctx)
        if nxt % 1440 == 0 and bd["wounds"]:
            for ev in B.day_tick(bd, nxt, seed, st["id"]):
                st["emitted"].append({"label": ev["label"], "by": "body", "t_min": nxt,
                                      **{k: v for k, v in ev.items() if k != "label"}})
            changed = True
        t = nxt
    if care and sleep_through:                 # a stated sleep ends by waking at the gap's end
        apply_event(_link(cs.get("off") or "sleep.end"), st, ctx)
    if care and care.get("end"):               # …and arrives having just been — never waking up unable to hold it
        apply_event(_link(care["end"]), st, ctx)
    return changed


def _asleep(st: dict) -> bool:
    from .brain import is_asleep          # the race's flag is named in the data (engine_test H1)
    return is_asleep(st.get("values"))


def _night_left(cs: dict, t: int) -> int:
    """Minutes of the race's night window still ahead at `t` when `t` is inside one (0 = it is not) — SLEEPSKIP."""
    from web.engine.clock import time_label_min
    bed, rise = time_label_min(cs.get("start", "night")), time_label_min(cs.get("end", "morning"))
    if bed is None or rise is None:
        return 0
    d = int(t) // 1440
    for d0 in (d - 1, d):
        start = d0 * 1440 + int(bed)
        end = (d0 + 1) * 1440 + int(rise) if int(rise) <= int(bed) else d0 * 1440 + int(rise)
        if start <= t < end:
            return end - int(t)
    return 0


def _care_ctx(ctx):
    """SLEEPSKIP 11-08 · a care skip is ordinary life, and its night is the race's own (bed 22:00 · rise 07:00):
    the body's on-screen triggers — collapse at need.sleep 100, wake when rested at 0 — would nap through an
    afternoon and then hold the person awake all night (measured: a 2-day skip ended asleep at 19:00). The
    meters still walk, the flags come from the bed/rise events. Other triggers (a full bladder …) stay."""
    c = copy.copy(ctx)
    c.links = [L for L in ctx.links if L.get("id") not in ("sleep.forced", "sleep.wake")]
    return c



def _washes(care, t0: int, t1: int) -> list:
    """The minutes in (t0, t1] at the race's wash hour — a skip's ordinary day includes a wash (6C)."""
    from web.engine.clock import time_label_min
    if not (care or {}).get("wash"):
        return []
    at = int(time_label_min(care.get("wash_at", "evening")))
    return [d * 1440 + at for d in range(int(t0) // 1440, int(t1) // 1440 + 1) if int(t0) < d * 1440 + at <= int(t1)]


def live_days(st: dict, bd: dict, to_min: int, seed: str, ctx, exert=()) -> bool:
    """6C · a long time skip, off screen: day after day of ordinary life in two coarse walks a day — up to bedtime, to bed,
    through the night, up and fed (the race's skip_care: its meal event + the toilet) — and the wounds' day tick. Not the
    hour grid (36 months × 24 people of it took ~100 s); long-lasting values (hp · fat · muscle · debt) land where the hourly
    walk does (body_test LD1), a need ends wherever its day's cycle is. `exert`: minutes the PC trained their body (skipper
    10-03 — before it a skip spent training gave XP and never a day of exercise, so 3 years of it never grew a muscle). → wounds changed?"""
    from web.engine.clock import time_label_min
    from . import body as B
    care = (rules().registry.races.get(_known(st.get("race"))) or {}).get("skip_care") or {}
    cs = care.get("coarse_sleep") or {}
    bed, rise = int(time_label_min(cs.get("start", "night"))), int(time_label_min(cs.get("end", "morning")))
    st["_body"] = bd
    changed, t = False, int(st["t_min"])
    meals = [int(time_label_min(m)) for m in care.get("meals") or []]
    marks = []
    for day in range(t // 1440, int(to_min) // 1440 + 1):
        marks += [(day * 1440 + rise, "rise"), (day * 1440 + bed, "bed"), ((day + 1) * 1440, "day")]
        marks += [(day * 1440 + m, "meal") for m in meals]           # every meal of the day — one a day read as starving
    marks += [(m, "wash") for m in _washes(care, t, int(to_min))]
    marks += [(int(m), "exert") for m in exert]
    start = t
    for at, what in sorted(marks):
        if at <= start or at < t:          # two marks on one minute (supper and the wash at 19:00) both happen
            continue
        if at > to_min:
            break
        walk(st, at, ctx, "coarse")
        if what == "bed" and cs.get("on"):
            apply_event(_link(cs["on"]), st, ctx)
        elif what == "rise":
            if cs.get("off"):
                apply_event(_link(cs["off"]), st, ctx)
            if care.get("end"):
                apply_event(_link(care["end"]), st, ctx)
        elif what == "meal":
            for ev in (care.get("event"), care.get("end")):
                if ev:
                    apply_event(_link(ev), st, ctx)
        elif what == "wash":
            apply_event(_link(care["wash"]), st, ctx)
            st["_washed"] = True
        elif what == "exert":
            apply_event(_link(_trains_event()), st, ctx)
        elif what == "day" and bd["wounds"]:
            for ev in B.day_tick(bd, at, seed, st["id"]):
                st["emitted"].append({"label": ev["label"], "by": "body", "t_min": at, **{k: v for k, v in ev.items() if k != "label"}})
            changed = True
        t = at
    if t < to_min:
        walk(st, int(to_min), ctx, "coarse")
    return changed


def mess_after(db, st: dict):
    """VOICEPLAY V3 · a walk that washed this person (a ≥5 h care skip's wash) → the mess on skin, inside and clothes is gone.
    Place mess is not here: it wears off by its own 1440-minute life against the clock."""
    if st.pop("_washed", None):
        try:
            from . import mess as MESS
            MESS.wash(db, st["id"], cloth=True)
        except Exception:
            pass


def jump_days(st: dict, bd: dict, to_min: int, seed: str, ctx) -> bool:
    """6C · a supporting person off screen through a long skip: no meter walk at all — they lived ordinary days (the race's
    meal event, the toilet, up in the morning) and land at to_min with what lasts unchanged; their wounds still tick by day.
    The cheapest honest answer for people the story does not follow closely (5E.1: support = needs + schedule). → changed?"""
    from . import body as B
    care = (rules().registry.races.get(_known(st.get("race"))) or {}).get("skip_care") or {}
    changed = False
    old_t = int(st["t_min"])
    if bd["wounds"]:
        for day in range(int(st["t_min"]) // 1440 + 1, int(to_min) // 1440 + 1):
            for ev in B.day_tick(bd, day * 1440, seed, st["id"]):
                st["emitted"].append({"label": ev["label"], "by": "body", "t_min": day * 1440, **{k: v for k, v in ev.items() if k != "label"}})
            changed = True
    st["t_min"], st["cell"], st["queue"] = int(to_min), None, []
    st["day"] = {"n": int(to_min) // 1440, "acc": {}}
    for ev in (((care.get("coarse_sleep") or {}).get("off")), care.get("event"), care.get("end")):
        if ev:
            apply_event(_link(ev), st, ctx)
    if care.get("wash") and int(to_min) - int(old_t) >= 1440:
        st["_washed"] = True                       # VOICEPLAY V3 · a supporting person lived whole days: they washed
    return changed


def _night_marks(care: dict, from_min: int, to_min: int):
    """The bedtimes and risings in (from, to] — the race's night window, a care skip's ordinary sleep (SLEEPSKIP 11-08)."""
    cs = care.get("coarse_sleep")
    if not cs:
        return [], []
    from web.engine.clock import time_label_min
    a, b = int(time_label_min(cs["start"])), int(time_label_min(cs["end"]))
    days = range(int(from_min) // 1440, int(to_min) // 1440 + 1)
    beds = [d * 1440 + a for d in days if from_min < d * 1440 + a <= to_min]
    rises = [d * 1440 + b for d in days if from_min < d * 1440 + b <= to_min]
    return beds, rises


def _link(link_id):
    return next(x for x in rules().links if x["id"] == link_id)


def _trains_event():
    from .skills import table
    return table()["trains_event"]          # the same event a body-training roll fires (skills.json)


def skip_meals(st: dict, from_min: int, to_min: int, force: bool = False):
    """3-h (boss 2026-09-30: "กินอัตโนมัติเมื่อข้ามเกิน 12-24 ชม."): a gap walked in one go that is at
    least the race's skip_care.min_hours is a time skip — the actor ate at every meal it passed (v1
    SKIP_CARE). A shorter gap is play in the scene: nobody eats unless the story says so (wall [1]).
    `force` (SLEEPSKIP 11-08): the enclosing skip is a care skip even though this piece is shorter — the
    skipper splits a skip at midnight, so a 6 h evening gap arrives as two 3 h pieces (neither is a skip alone).
    → ([absolute minutes of the meals in (from, to]], the race's skip_care block) — ([], None) when not a skip."""
    care = (rules().registry.races.get(_known(st.get("race"))) or {}).get("skip_care")
    if not care or (not force and to_min - from_min < int(care["min_hours"]) * 60):
        return [], None
    from web.engine.clock import time_label_min
    out = []
    for day in range(int(from_min) // 1440, int(to_min) // 1440 + 1):
        for name in care["meals"]:
            at = time_label_min(name)
            if at is not None and from_min < day * 1440 + int(at) <= to_min:
                out.append(day * 1440 + int(at))
    return sorted(out), care


def care_min_minutes(race) -> int:
    """Minutes of gap the race calls a care skip (skip_care.min_hours) — the skipper asks once for the whole span
    and forces every midnight piece of it through care (SLEEPSKIP 11-08)."""
    care = (rules().registry.races.get(_known(race)) or {}).get("skip_care") or {}
    return int(care.get("min_hours") or 0) * 60


def event_links(beat: str) -> list:
    """Event rows that a Beat Plan label of this type may name — the enum comes from the data, so a
    new row joins the prompt without anyone retyping it (plan 2.4.2)."""
    return [L for L in rules().links if L.get("kind") == "event" and L.get("beat") == beat]


def apply(db, state: dict, link_id: str, seed: str, collector: Collector = None, other=None):
    L = next((x for x in rules().links if x["id"] == link_id), None)
    if L is None:
        raise KeyError(link_id)
    apply_event(L, state, _ctx(_known(state.get("race")), seed, collector, db, state.get("id")), other=other)
    store.save(db, state)
    return state


# ── STATUSCORE S2 (ค) · looking after oneself off screen ─────────────────────────────────────────
_OFF = None


def offscreen_table() -> dict:
    """needs_vitals.json › offscreen_care + each value's `offscreen` column (S1) — data, not code."""
    global _OFF
    if _OFF is None:
        import json
        from pathlib import Path
        d = json.loads((Path(__file__).parent / "data" / "core" / "needs_vitals.json").read_text(encoding="utf-8"))
        oc = dict(d.get("offscreen_care") or {})
        oc["where"] = {v["id"]: v.get("offscreen") for v in d["values"] if v.get("offscreen")}
        _OFF = oc
    return _OFF


def place_can(save, pid) -> set:
    """What a place offers for looking after oneself: its own `can`, its parent's and its siblings' (the ship's
    galley feeds the cabin) — the same building, not the town."""
    places = getattr(save, "places", None) or {}
    me = places.get(pid) or {}
    out = set(me.get("can") or [])
    par = me.get("parent")
    if par:
        out |= set((places.get(par) or {}).get("can") or [])
        for q, c in places.items():
            if q != pid and c.get("parent") == par:
                out |= set(c.get("can") or [])
    return out


def offscreen_care(db, aid: str, state: dict, can, seed: str, collector: Collector = None) -> list:
    """One quiet look-after at the end of an off-screen stretch: every value that is out of its normal band now
    (it has a word) and whose `offscreen` need is met here (`can` holds it · "anywhere" always) gets its event once.
    `can` = a set of place verbs, or None = on the road (only "anywhere"). → the event ids applied (for the record).
    Nothing is said to the Narrator — the prompt simply has no hunger word left (ปกติ = เงียบ)."""
    oc = offscreen_table()
    race = _known(state.get("race"))
    view = rules().view(race)
    ctx = _ctx(race, seed, collector, db, aid)
    done = []
    for vid, need in sorted(oc.get("where", {}).items()):
        lid = (oc.get("events") or {}).get(vid)
        row = view.get(vid)
        v = state["values"].get(vid)
        if not lid or not row or v is None or not band_of(row, v):
            continue
        if need != "anywhere" and (can is None or need not in can):
            continue
        apply_event(_link(lid), state, ctx)
        done.append(lid)
    if done:
        store.save(db, state)
    return done


def _word_rows(state: dict, loud_only=True) -> list:
    view = rules().view(_known(state.get("race")))
    out = []
    for vid, v in sorted(state["values"].items()):
        row = view.get(vid)
        if not row or row.get("kind") == "flag":
            if row and row.get("kind") == "flag" and v is True and vid.startswith("state."):
                out.append((vid, row.get("label") or vid, row.get("label") or vid))
            continue
        w = band_of(row, v)
        if w and (not loud_only or narrated(row, v)):
            out.append((vid, row.get("label") or vid, w))
    return out


def words(state: dict, *, loud_only=True) -> list:
    """[(label, word)] for this actor's values the Narrator may hear about (narr_from gate)."""
    return [(lab, w) for _vid, lab, w in _word_rows(state, loud_only)]


_REPORT = None


def report_policy() -> dict:
    """{vid: silent|hint|explicit} — needs_vitals.json `report` (STATUSCORE S1). A value with no column (mind · life.*
    from other files) is explicit: what it did before STATEALL."""
    global _REPORT
    if _REPORT is None:
        import json
        from pathlib import Path
        d = json.loads((Path(__file__).parent / "data" / "core" / "needs_vitals.json").read_text(encoding="utf-8"))
        _REPORT = {v["id"]: v.get("report") or "explicit" for v in d["values"]}
    return _REPORT


def told(state: dict) -> list:
    """STATEALL · [(label, word)] the prompt's status line says for this body THIS turn: silent never · explicit every
    turn it is out of band · hint only when its word differs from the one last told (state["said"]) — "ปวดมาก" once,
    not every turn."""
    pol, said = report_policy(), state.get("said") or {}
    return [(lab, w) for vid, lab, w in _word_rows(state)
            if pol.get(vid, "explicit") != "silent" and not (pol.get(vid, "explicit") == "hint" and said.get(vid) == w)]


def said_now(state: dict) -> dict:
    """The hint words this body is out of band with now — what told() compares the next turn against."""
    pol = report_policy()
    return {vid: w for vid, _lab, w in _word_rows(state) if pol.get(vid) == "hint"}
