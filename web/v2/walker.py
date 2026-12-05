"""v2 1.5 + 1.7 · walking an owner's values through game time.

The grid: time is cut into CELLS aligned to absolute game minutes (60 min normally). At the start
of a cell the plan is made once from the state then (S): rates Σ, mults ×, caps, blocks. Every
minute of that cell follows that plan — a walk that stops half way through a cell (a 30-minute
turn) resumes with the SAME plan. Triggers are judged only when a cell completes, and what they do
is queued for the start of the next cell (step ⑦: A → B → A can never loop inside one cell).

That is why a walk may be cut anywhere and give the same bytes (plan 1.7.2 "ตามเก็บ = เดินทีละก้าว"):
values are Fractions, a constant rate over a split cell sums exactly, and nothing is decided at a
split point. An owner nobody looks at is simply walked later — catch-up — with the same result.

The walker never reads a clock (lesson gameclock): it is handed (state, to_min); clock.py owns time.
Chance uses hash(campaign_seed, owner, link, cell_start) — never a per-turn seed, so catch-up rolls
the same dice whenever it happens (1.7.4).
"""
import hashlib
from fractions import Fraction

from .values import num, clamp, start_value
from .links import eval_cond, UNITS

CELL_NORMAL = 60                 # plan 1.7.1 · one game hour
SKIP_TIERS = ((30 * 1440, 1440), (3 * 1440, 360))   # time skip only: > 30 days → 1 day · > 3 days → 6 h
TRIGGER_CAP = 8                  # plan 1.5 ⑦: fires of one trigger within one walk; beyond = cut + logged


def new_state(owner: str, oid: str, view: dict, race: str | None, t_min: int) -> dict:
    """A fresh owner: every value of its kind that this race has, at its start value."""
    return {"owner": owner, "id": oid, "race": race, "t_min": int(t_min),
            "values": {vid: start_value(r) for vid, r in view.items()
                       if r.get("owner") == owner and "derive" not in r and not r.get("pairwise")},
            "cell": None, "armed": {}, "queue": [], "day": {"n": None, "acc": {}}, "emitted": []}


class Ctx:
    """What a walk needs besides the state: the race view, the links for this owner kind, the race's
    capability lists, the derived-value functions, the campaign seed, and where reasons go."""

    def __init__(self, view, links, *, has=None, derive=None, seed="", day_min=1440, reasons=None, log=None):
        self.view = view
        self.links = links
        self.has = has
        self.derive = derive or {}
        self.seed = str(seed)
        self.day_min = int(day_min)
        self.reasons = reasons           # callable(owner_id, value_id, link_id, delta) or None
        self.log = log                   # callable(dict) for things that must be visible (loop cuts)
        self.mods = None                 # UNLK3 · (owner id, callable() → {vid: unlock mods}) — set by bodies for a person


def _getter(state, ctx, t_min):
    vals = state["values"]

    def get(vid):
        if vid == "time.hour":
            return Fraction((t_min % ctx.day_min) // 60)
        if vid in vals:
            return vals[vid]
        row = ctx.view.get(vid.split("@", 1)[0])
        if row and "derive" in row:
            fn = ctx.derive.get(row["derive"])
            return fn(state, ctx, t_min) if fn else None
        return None
    get.row = lambda vid: ctx.view.get(vid.split("@", 1)[0])
    return get


def roll(seed: str, owner: str, link_id: str, cell_start: int) -> Fraction:
    h = hashlib.sha256(f"{seed}|{owner}|{link_id}|{cell_start}".encode()).digest()
    return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)


def _note(ctx, state, vid, lid, d):
    if ctx.reasons and d:
        ctx.reasons(state["id"], vid, lid, d)


def _put(state, ctx, vid, new, lid):
    row = ctx.view.get(vid.split("@", 1)[0])
    if row is None:
        return
    old = state["values"].get(vid, start_value(row))
    new = clamp(row, new)
    state["values"][vid] = new
    if row.get("kind") != "flag":
        _note(ctx, state, vid, lid, num(new) - num(old))


def apply_effects(state, ctx, effects, lid, t_min):
    for e in effects or []:
        for vid, d in (e.get("add") or {}).items():
            if vid.split("@", 1)[0] in ctx.view:
                cur = state["values"].get(vid, start_value(ctx.view[vid.split("@", 1)[0]]))
                _put(state, ctx, vid, num(cur) + num(d), lid)
        for vid, v in (e.get("set") or {}).items():
            if vid.split("@", 1)[0] in ctx.view:
                _put(state, ctx, vid, v if isinstance(v, bool) else num(v), lid)
        if e.get("emit"):
            state["emitted"].append({"label": e["emit"], "by": lid, "t_min": t_min})


COARSE_CELL = 360                # 6C · a long time skip's off-screen people: 6-hour cells, meals and care still in place

DAY_CELL = 1440                  # 6D · the owners of a realm (factions · towns · the world): one cell a day, always

def _cell_len(ctx, span, mode):
    if mode == "coarse":
        return COARSE_CELL
    if mode == "day":
        return DAY_CELL
    if mode == "skip":
        for over, size in SKIP_TIERS:
            if span > over:
                return size
    return CELL_NORMAL


def _start_cell(state, ctx, start, size):
    from .links import cell_plan
    if state["queue"]:
        q, state["queue"] = state["queue"], []
        for lid, effects in q:
            apply_effects(state, ctx, effects, lid, start)
    get = _getter(state, ctx, start)
    plan = cell_plan([L for L in ctx.links if L["kind"] in ("rate", "mult", "cap", "filter")], get, ctx.has, ctx.view)
    rate, cap = plan["rate"], plan["cap"]
    for vid, m in _mods_of(state, ctx).items():         # UNLK3 · an unlock that is on: ×speed by the rate's direction · its
        if vid not in state["values"]:                  # floor/cap inside the cell's own (read at the cell's start: an
            continue                                    # unlock that comes on mid-hour counts from the next hour)
        r = rate.get(vid)
        if r:
            rate = dict(rate, **{vid: r * (m["up"] if r > 0 else m["down"])})
        if m["floor"] is not None or m["cap"] is not None:
            lo, hi = cap.get(vid, (None, None))
            lo = m["floor"] if lo is None or (m["floor"] is not None and m["floor"] > lo) else lo
            hi = m["cap"] if hi is None or (m["cap"] is not None and m["cap"] < hi) else hi
            cap = dict(cap, **{vid: (lo, hi)})
    state["cell"] = {"start": start, "len": size, "rate": rate, "cap": cap,
                     "parts": plan["parts"], "blocks": sorted(plan["blocks"]), "used": {}}


def _mods_of(state, ctx) -> dict:
    """UNLK3 · {vid: mods} the unlocks of THIS state's owner put on its values ({} for anyone else or nobody)."""
    m = getattr(ctx, "mods", None)
    if not m or m[0] != state.get("id"):
        return {}
    try:                                                # SUBSTANCE · an entry may start/end inside this cell
        return m[1](state.get("t_min")) or {}
    except TypeError:
        return m[1]() or {}


def _advance(state, ctx, dt):
    """dt minutes inside the current cell, on the cell's plan."""
    cell = state["cell"]
    vals = state["values"]
    touched = set(cell["rate"]) | set(cell["cap"])
    for vid in sorted(touched):
        row = ctx.view.get(vid)
        if row is None or row.get("kind") == "flag" or vid not in vals:
            continue
        old = vals[vid]
        r = cell["rate"].get(vid, Fraction(0))
        d = r * dt
        smax = row.get("step_max")
        if smax is not None:                    # plan 1.5 ④ — per-hour ceiling, prorated to this cell
            lim = num(smax) * Fraction(cell["len"], 60)
            used = cell["used"].get(vid, Fraction(0))
            d = max(-lim - used, min(lim - used, d))
            cell["used"][vid] = used + d
        new = old + d
        lo, hi = cell["cap"].get(vid, (None, None))
        if lo is not None and new < lo:
            new = lo
        if hi is not None and new > hi:
            new = hi
        new = clamp(row, new)
        vals[vid] = new
        if ctx.reasons and new != old:
            parts = cell["parts"].get(vid) or []
            raw = sum((p * dt for _l, p in parts if not isinstance(p, str)), Fraction(0))
            for lid, p in parts:
                if not isinstance(p, str):
                    _note(ctx, state, vid, lid, p * dt)
            if new - old != raw:
                _note(ctx, state, vid, "[cap]", (new - old) - raw)


def _finish_cell(state, ctx, fired):
    cell = state["cell"]
    end = cell["start"] + cell["len"]
    get = _getter(state, ctx, end)
    day_end = end % ctx.day_min == 0
    for L in ctx.links:
        if L["kind"] != "trigger":
            continue
        lid = L["id"]
        armed = state["armed"].get(lid, True)
        if armed:
            if L.get("at") == "end_of_day" and not day_end:
                continue
            if not eval_cond(L.get("when"), get, ctx.has):
                (state.get("held") or {}).pop(lid, None)
                continue
            if L.get("hold_min"):       # STATUSCORE S2 (ง) · true at cell ends without a break for hold_min before it
                held = state.setdefault("held", {})   # fires (a full bladder is "can't hold it" after 3 h, not at once) —
                since = held.setdefault(lid, end)     # kept in the state, so a walk cut anywhere gives the same bytes
                if end - since < int(L["hold_min"]):
                    continue
                held.pop(lid, None)
            if "chance" in L and roll(ctx.seed, state["id"], lid, cell["start"]) >= num(L["chance"]):
                continue
            daily = L.get("at") == "end_of_day"
            if not daily:           # a daily row fires once per day by construction: no loop to cut, and
                n = fired.get(lid, 0) + 1          # a 30-day skip must not stop it on day 9 (phase 3)
                fired[lid] = n
                if n > TRIGGER_CAP:
                    if ctx.log:
                        ctx.log({"tag": "v2_trigger_loop_cut", "owner": state["id"], "link": lid, "t_min": end})
                    continue
            state["queue"].append((lid, L.get("then") or []))
            if not daily:
                state["armed"][lid] = False
        elif L.get("rearm") and eval_cond(L["rearm"], get, ctx.has):
            state["armed"][lid] = True
    # Two triggers firing in one cell are applied (and emitted) in link-id order, never file order: found in
    # phase 3 when the night multiplier made sleep.forced and excrete.accident land on the same cell and the
    # shuffled-order test (O1) saw their emitted order flip. The queue holds only this cell's fires.
    state["queue"].sort(key=lambda q: q[0])
    state["cell"] = None


def walk(state: dict, to_min: int, ctx: Ctx, mode: str = "normal") -> dict:
    """Walk `state` from its t_min to `to_min` (in place). mode "skip" uses the coarse cells of a
    long time skip (plan 1.7.1) — every other walk, catch-up included, uses the one-hour grid."""
    t = int(state["t_min"])
    to_min = int(to_min)
    if to_min < t:
        raise ValueError(f"walk backwards {t} → {to_min}")
    size = _cell_len(ctx, to_min - t, mode)
    fired = {}
    while t < to_min:
        cell = state.get("cell")
        if cell is None or not (cell["start"] <= t < cell["start"] + cell["len"]):
            start = t - (t % size)
            _start_cell(state, ctx, start, size)
            cell = state["cell"]
        end = min(cell["start"] + cell["len"], to_min)
        _advance(state, ctx, end - t)
        t = end
        if t == cell["start"] + cell["len"]:
            _finish_cell(state, ctx, fired)
    state["t_min"] = to_min
    return state


# ── events (Auditor labels · plan 1.4.1 event, 1.5 day_cap) ─────────────────────────────────────
def apply_event(link: dict, subject: dict, ctx: Ctx, *, other: str = None, witnesses=(), t_min: int = None):
    """Apply an event row to `subject` (walked to t_min by the caller). `@{other}` resolves to
    `other`; each witness state gets the deltas × witness_x toward the same other. day_cap (per value,
    per game day, per owner) limits what one day of events can move a value."""
    t = subject["t_min"] if t_min is None else int(t_min)

    def resolve(tid):
        return tid.replace("@{other}", f"@{other}") if "@{other}" in tid else tid

    def one(state, scale):
        day = t // ctx.day_min
        if state["day"].get("n") != day:
            state["day"] = {"n": day, "acc": {}}
        um = _mods_of(state, ctx)                        # UNLK3 · an event's move goes through the owner's unlocks too
        for tid, d in (link.get("deltas") or {}).items():
            vid = resolve(tid)
            row = ctx.view.get(vid.split("@", 1)[0])
            if row is None:
                continue
            d = num(d) * scale
            m = um.get(vid)
            if m and d:
                d = d * (m["up"] if d > 0 else m["down"])
            cap = row.get("day_cap")
            if cap is not None:
                acc = num(state["day"]["acc"].get(vid, 0))
                c = num(cap)
                d = max(-c - acc, min(c - acc, d))
                state["day"]["acc"][vid] = acc + d
            cur = state["values"].get(vid, start_value(row))
            new = num(cur) + d
            if m:
                new = max(new, m["floor"]) if m["floor"] is not None else new
                new = min(new, m["cap"]) if m["cap"] is not None else new
            _put(state, ctx, vid, new, link["id"])
        for tid, v in (link.get("set") or {}).items():
            vid = resolve(tid)
            if vid.split("@", 1)[0] in ctx.view:
                _put(state, ctx, vid, v if isinstance(v, bool) else num(v), link["id"])

    one(subject, Fraction(1))
    wx = link.get("witness_x")
    if wx is not None:
        for w in witnesses:
            one(w, num(wx))
