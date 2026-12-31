"""v2 8E · F1/F2/F11 — the story's plot: beats that keep a DUTY, not a script (แผนปรับวิงแมน 13 · spec 8E-plot.md).

    data/plot/functions.json          duties (betray · die · arrive …): roles (who can be swapped) · needs · weights
    World/plot/functions.json         a world's own duties over those
    World/plot/arcs.json              layer 1: {premise, tempo, expand_at, arcs: {id: {title, order, fn, hard, feeds, pin,
                                      detail: none|current|next|done, range: {from_day, to_day}}}}       (the Wingman writes)
    World/plot/beats/<arc>.json       layer 2: {beats: {id: {what, fn, role{}, effect, when{day, tol, phase?, or_cond?},
                                      conds[], hard: lock|flex|cut, feeds[], far, origin}}}            (the Wingman writes)
    World/plot/state.json             {beats: {id: {s, t_min, turn, role_now?, why?}}, arc_now}        (play writes)
    World/plot/butterfly.jsonl        one line per thing that happened to a beat — fired · adapt · cancel (play appends)
    Schedule/active/pb_<beat>.json    a timed beat as a schedule card (kind beat · plot{beat, arc}) — the card is what
                                      reaches the turn (schedule.tick → [DUE]); the beat file never does

No World/plot/ = no plot: nothing here runs and no prompt grows (the v1 Showrunner was off by default the same way).
A condition is a closed word with a real reader (B6) — `cond_ok` is the ONE place that asks the save. Days are story days
as the author says them (1 = the first day); `day_min` is the ONE converter (lesson spine_day_derive · v1's day-1 offset).
The machine owns every number: the gauge is computed, never asked of a model.
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "plot" / "functions.json"
STATES = ("plan", "near", "fired", "adapted", "cancelled")
DECIDED = ("fired", "adapted", "cancelled")
HARD = ("lock", "flex", "cut")
CONDS = ("alive", "at_place", "with_pc", "in_faction", "faction_rel", "exists", "pc_knows", "has_power", "beat",
         "after_day", "before_day", "value", "world")          # world: a lasting fact of World/worldline.json (WORLDLINE 12-29)
# UNLK L4 · `value` = any value of the variable registry (vars.py): {"c":"value","v":"rel.like","who":"liz","to":"pc",
# "op":">=","n":60} — a relationship · a meter · a count … the same reader the unlocks use (cond.py)
VALUE_OPS = {">=": "gte", "<=": "lte", ">": "gt", "<": "lt", "==": "eq", "!=": "ne"}
# 8E real model: "silas at the harbour" was judged a day early (he was home that evening) and the betrayal looked for a
# stand-in while silas was alive and could still walk there. Where/when words are judged only once the beat is DUE;
# before that (near · a forecast) only what cannot come back counts (alive · exists · faction …).
ONLY_AT_DUE = ("at_place", "with_pc", "after_day", "before_day", "value", "world")   # a value can still come back
_T = None


def table(db=None) -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    t = _T
    if db is not None:
        over = (read(Path(db) / "World" / "plot" / "functions.json", {}) or {}).get("functions") or {}
        if over:
            t = dict(t, functions=dict(t["functions"], **over))
    return t


def _dir(db) -> Path:
    return Path(db) / "World" / "plot"


def has_plot(db) -> bool:
    return (_dir(db) / "arcs.json").exists() or any((_dir(db) / "beats").glob("*.json"))


def load_arcs(db) -> dict:
    d = read(_dir(db) / "arcs.json", {}) or {}
    return {"premise": d.get("premise") or "", "tempo": d.get("tempo") or "", "expand_at": d.get("expand_at", 0.7),
            "arcs": {k: dict(v, id=k) for k, v in (d.get("arcs") or {}).items() if isinstance(v, dict)}}


def load_beats(db) -> dict:
    """{beat id: beat (+ arc)} across every arc file."""
    out = {}
    bd = _dir(db) / "beats"
    for fp in sorted(bd.glob("*.json")) if bd.is_dir() else []:
        for bid, b in ((read(fp, {}) or {}).get("beats") or {}).items():
            if isinstance(b, dict):
                out[bid] = dict(b, id=bid, arc=b.get("arc") or fp.stem)
    return out


def load_state(db) -> dict:
    d = read(_dir(db) / "state.json", {}) or {}
    return {"beats": dict(d.get("beats") or {}), "arc_now": d.get("arc_now")}


def save_state(db, st: dict):
    write(_dir(db) / "state.json", {"beats": st["beats"], "arc_now": st.get("arc_now")})


def state_of(st: dict, bid: str) -> str:
    return (st["beats"].get(bid) or {}).get("s") or "plan"


def butterfly(db) -> list:
    fp = _dir(db) / "butterfly.jsonl"
    return [json.loads(l) for l in fp.read_text(encoding="utf-8").splitlines() if l.strip()] if fp.exists() else []


def log_butterfly(db, rows: list):
    if rows:
        from .knows import _append
        _append(_dir(db) / "butterfly.jsonl", rows)


def hold(db) -> str:
    h = (read(Path(db) / "Meta.json", {}) or {}).get("canon_hold")
    return h if h in ("high", "mid", "free") else table()["hold"]["default"]


# ── days ─────────────────────────────────────────────────────────────────────────────────────────
def day_min(day: int) -> int:
    """Story day (1 = the first day) → the absolute minute of its start. The ONE converter."""
    return (max(1, int(day)) - 1) * 1440


def window(when: dict):
    """A beat's `when` → [first minute, last minute] of its days (day ± tol), or None (no day: a condition-only beat)."""
    if not isinstance(when, dict) or not isinstance(when.get("day"), int):
        return None
    tol = max(0, int(when.get("tol") or 0))
    return [day_min(when["day"] - tol), day_min(when["day"] + tol) + 1439]


# ── conditions (B6) — the ONE place that asks the save ───────────────────────────────────────────
def cond_ok(save, c: dict, now_min: int, st: dict = None, overlay: dict = None):
    """True / False — or None for a condition this machine cannot read (never counted as broken). `overlay` (the
    /ผลกระทบ simulation) says what would be true instead: {"dead": [ids], "at": {id: place}, "faction": {id: fid},
    "gone": [ids], "beat": {id: state}}."""
    from . import lifecycle as LC, factions as FA, reveal as RV, powers as PW
    ov = overlay or {}
    k = (c or {}).get("c")
    who = c.get("who") if isinstance(c, dict) else None

    def dead(a):
        return a in (ov.get("dead") or []) or LC.is_dead(save.db, a)

    def where(a):
        return (ov.get("at") or {}).get(a) or save.where(a)

    if k == "alive":
        return bool(who) and who in save.actors and not dead(who)
    if k == "at_place":
        from . import atlas                              # SHIPPLAY 12-27 · a room of the ship is the ship, a ship at the dock is at the dock
        w = where(who)
        return bool(w) and (w == c.get("place") or c.get("place") in atlas.chain(save, w))
    if k == "with_pc":
        return bool(who) and not dead(who) and where(who) == where(PC)
    if k == "in_faction":
        f = (ov.get("faction") or {}).get(who) or FA.of(save, who)
        return f == c.get("faction")
    if k == "faction_rel":
        v, n, op = FA.relation(save.db, c.get("a"), c.get("b")), Fraction(int(c.get("n") or 0)), c.get("op") or ">="
        return {">=": v >= n, "<=": v <= n, ">": v > n, "<": v < n}.get(op)
    if k == "exists":
        x = c.get("actor") or c.get("place") or c.get("faction")
        if x in (ov.get("gone") or []):
            return False
        if c.get("actor"):
            return x in save.actors and not dead(x)
        if c.get("place"):
            return x in save.places
        return bool(FA.get(save.db, x))
    if k == "pc_knows":
        return RV.pc_knows(save, who, c.get("field") or "name")
    if k == "has_power":
        return PW.has(save, who, c.get("power"))
    if k == "beat":
        s = (ov.get("beat") or {}).get(c.get("id")) or state_of(st or load_state(save.db), c.get("id"))
        return s in (c.get("in") or ["fired", "adapted"])
    if k == "after_day":
        return int(now_min) >= day_min(int(c.get("n") or 1))
    if k == "before_day":
        return int(now_min) < day_min(int(c.get("n") or 1))
    if k == "value":
        from . import cond as CD, vars as V
        op = VALUE_OPS.get(str(c.get("op") or ">="), "gte")
        node = {"v": c.get("v"), **({"to": c["to"]} if c.get("to") else {}), op: c.get("n") if c.get("n") is not None else c.get("is")}
        return CD.ev(V.Cx(save, now_min), node, who or PC)
    if k == "world":
        from . import worldline as WL                    # true/false of the world as play has it; None = not known (yet)
        doc = WL.load(save.db)
        on = WL.standing_on(doc, c.get("id")) if doc else None
        return None if on is None else on == (c.get("on") is not False)
    return None


def _actor_of(c) -> str:
    return (c or {}).get("who") or (c or {}).get("actor") or ""


def candidates(save, beat: dict, role: str, now_min: int, overlay=None) -> list:
    """Who could take over a swappable role: alive · not the PC · not already in the beat · the same faction as the one
    they replace when that one had a faction — the machine narrows, the Auditor picks (13.2)."""
    from . import lifecycle as LC, factions as FA
    ov = overlay or {}
    orig = (beat.get("role") or {}).get(role)
    f0 = FA.of(save, orig) if orig in save.actors else None
    taken = set((beat.get("role") or {}).values())
    out = []
    for a in save.npcs():
        if a in taken or a in (ov.get("dead") or []) or LC.is_dead(save.db, a):
            continue
        if f0 and ((ov.get("faction") or {}).get(a) or FA.of(save, a)) != f0:
            continue
        out.append(a)
    return out[: int(table()["max"]["candidates"])]


def waiting_on(beats: dict, beat: dict, st: dict, overlay=None) -> list:
    """PLOTFIX 12-26 · the beats this one follows ({"c": "beat"}) that are not decided yet. Not a broken condition: it waits
    (live ติดเกาะ: "crash after storm" was judged on turn 1, before the storm, and the whole chain was cancelled)."""
    ov = (overlay or {}).get("beat") or {}
    return [c["id"] for c in beat.get("conds") or [] if c.get("c") == "beat" and c.get("id") in beats
            and (ov.get(c["id"]) or state_of(st, c["id"])) not in DECIDED]


def world_open(save, beat: dict, now_min: int) -> bool:
    """WORLDLINE 12-29 · the beat rests on a lasting fact nobody can vouch for yet: it waits, it is neither played nor broken."""
    from . import worldline as WL
    conds = [c for c in beat.get("conds") or [] if c.get("c") == "world"]
    return bool(conds) and WL.load(save.db) is not None and any(cond_ok(save, c, now_min) is None for c in conds)


def check_beat(save, beat: dict, now_min: int, st: dict = None, overlay=None, hold_: str = "mid", due: bool = False) -> dict:
    """The three butterfly cases (13.2) for one beat → {id, case: ok|adapt|cancel, broken: [cond], roles: {role: [cands]}}.
    ok = every condition holds · adapt = only swappable roles broke and each has someone to take over · cancel = the duty
    cannot be done (a fixed role broke · nobody to swap in · a `cut` beat · a condition with no role).
    `free` never adapts: it reports what broke and lets the beat lapse."""
    fn = table(save.db)["functions"].get(beat.get("fn")) or {"roles": {}}
    roles = beat.get("role") or {}
    st = st or load_state(save.db)
    wait = waiting_on(load_beats(save.db), beat, st, overlay)
    broken = [c for c in beat.get("conds") or [] if (due or c.get("c") not in ONLY_AT_DUE)
              and not (c.get("c") == "beat" and c.get("id") in wait)
              and cond_ok(save, c, now_min, st, overlay) is False]
    out = {"id": beat["id"], "case": "ok", "broken": broken, "roles": {}}
    if not broken:
        return out
    if beat.get("hard") == "cut" or hold_ == "free":
        out["case"] = "cancel"
        return out
    by_actor = {v: r for r, v in roles.items()}
    for c in broken:
        r = by_actor.get(_actor_of(c))
        if not r or not ((fn.get("roles") or {}).get(r) or {}).get("sub"):
            out["case"] = "cancel"
            out["roles"] = {}
            return out
        out["roles"].setdefault(r, candidates(save, beat, r, now_min, overlay))
    out["case"] = "adapt" if all(out["roles"].values()) else "cancel"
    if out["case"] == "cancel":
        out["roles"] = {}
    return out


def parents(beats: dict, bid: str) -> list:
    return [p for p, b in beats.items() if bid in (b.get("feeds") or [])]


def cascade(beats: dict, st: dict, bid: str, recheck=None) -> list:
    """Beats that fall with a cancelled one, walked down the feeds: a child whose every parent is now cancelled is checked
    AGAIN by the same checker (`recheck(beat) -> case` — spec E1 ③) and falls only when that says cancel; a child with
    another live parent stands. No recheck = it falls (the bare tree walk). 8E real model: the betrayal fell with its
    parent when its own traitor's stand-in was right there."""
    gone, out, todo = {bid}, [], list(beats.get(bid, {}).get("feeds") or [])
    while todo:
        ch = todo.pop(0)
        if ch in gone or ch not in beats or state_of(st, ch) in DECIDED:
            continue
        ps = parents(beats, ch)
        if ps and all(p in gone or state_of(st, p) == "cancelled" for p in ps):
            if recheck is not None and recheck(beats[ch]) != "cancel":
                continue
            gone.add(ch)
            out.append(ch)
            todo += list(beats[ch].get("feeds") or [])
    return out


def gauge(db, st: dict = None, beats: dict = None) -> dict:
    """How far the story has gone from its plan (13.3 · O10): Σ w·d / Σ w over DECIDED beats, per arc and all — the
    machine's number, never sent to a model. {} when nothing is decided yet."""
    t = table(db)
    st = st or load_state(db)
    beats = beats if beats is not None else load_beats(db)
    w, d = t["hard"], t["divergence"]
    acc = {}
    for bid, b in beats.items():
        s = state_of(st, bid)
        if s not in DECIDED:
            continue
        for k in ("all", b.get("arc")):
            n, den = acc.get(k, (Fraction(0), Fraction(0)))
            ww = Fraction(w.get(b.get("hard") or "flex", 2))
            acc[k] = (n + ww * Fraction(str(d.get(s, 0))), den + ww)
    return {k: float(n / den) if den else 0.0 for k, (n, den) in acc.items()}


# ── play (F2/F3/F4) — every turn, after schedule.tick ───────────────────────────────────────────────
def _card_of(act: dict, bid: str):
    return act.get(f"pb_{bid}")


def _row(st, bid, s, now_min, turn, **kw):
    st["beats"][bid] = dict(st["beats"].get(bid) or {}, s=s, t_min=int(now_min), turn=int(turn))
    for k in ("pending",):
        if s in DECIDED:
            st["beats"][bid].pop(k, None)
    return {"t_min": int(now_min), "turn": int(turn), "beat": bid, **kw}


def _cancel(save, beats, st, bid, now_min, turn, why, by, rows, act):
    """Cancel a beat (case 3) + its card + the beats that hung only on it (cascade) + wake its stand-by (backup_for)."""
    from . import schedule as SCH
    h = hold(save.db)
    rc = lambda b: check_beat(save, dict(b, role=dict(b.get("role") or {}, **((st["beats"].get(b["id"]) or {}).get("role_now") or {}))),
                              now_min, st, hold_=h)["case"]
    fall = cascade(beats, st, bid, recheck=rc)
    rows.append(_row(st, bid, "cancelled", now_min, turn, case="cancel", by=by, because=why, cascade=fall))
    for x in [bid] + fall:
        c = _card_of(act, x)
        if c and c.get("state") not in SCH.DONE_STATES:
            SCH.finish(save.db, c["id"], "cancelled", now_min, turn, "plot " + (why or ""))
        if x != bid:
            rows.append(_row(st, x, "cancelled", now_min, turn, case="cancel", by="machine", because=f"cascade from {bid}"))
    for k, b in beats.items():                         # 13.9 · a stand-by beat comes on when its beat is cancelled
        if b.get("backup_for") in [bid] + fall and state_of(st, k) == "plan" and not _card_of(act, k):
            w = window(b.get("when") or {})
            if not w or w[1] <= now_min:
                w = [now_min + 60, now_min + 1440]
            SCH.create(save.db, kind="beat", owner=next(iter((b.get("role") or {}).values()), "world"), what=b["what"],
                       now_min=now_min, turn=turn, window=w, knows={"pc": False}, on_due={"via": "any", "text": b.get("effect") or b["what"]},
                       source="machine", seed=k, cid=f"pb_{k}")
            c = SCH.get(save.db, f"pb_{k}")
            c["plot"] = {"beat": k, "arc": b["arc"]}
            SCH.save_card(save.db, c)
            rows.append(_row(st, k, "plan", now_min, turn, case="backup", by="machine", because=f"stand-by for {bid}"))


def adapt(save, bid, role, to, now_min, turn, by="auditor") -> dict | None:
    """Case 2 applied: the duty stays, `to` takes `role`. The card's words follow the new actor (the Auditor's [DUE]
    must not name the dead one). → the butterfly row, or None."""
    from . import schedule as SCH
    beats, st = load_beats(save.db), load_state(save.db)
    b = beats.get(bid)
    if not b:
        return None
    old = ((st["beats"].get(bid) or {}).get("role_now") or {}).get(role) or (b.get("role") or {}).get(role)
    rn = dict((st["beats"].get(bid) or {}).get("role_now") or {}, **{role: to})
    pend = dict((st["beats"].get(bid) or {}).get("pending") or {})
    pend.pop(role, None)
    row = _row(st, bid, "near" if pend else "adapted", now_min, turn, case="adapt", by=by,
               before={"role": {role: old}}, after={"role": {role: to}})
    st["beats"][bid]["role_now"] = rn
    if pend:
        st["beats"][bid]["pending"] = pend
    else:
        st["beats"][bid].pop("pending", None)
        st["beats"][bid]["s"] = "adapted"
    c = SCH.get(save.db, f"pb_{bid}")
    if c and old and to:
        on, nn = save.name(old) or old, save.name(to) or to
        c["what"] = str(c.get("what") or "").replace(on, nn)[:120]
        if (c.get("on_due") or {}).get("text"):
            c["on_due"]["text"] = c["on_due"]["text"].replace(on, nn)
        c["owner"] = to if c.get("owner") == old else c.get("owner")
        SCH.save_card(save.db, c)
    save_state(save.db, st)
    log_butterfly(save.db, [row])
    return row


def cancel(save, bid, now_min, turn, why="", by="auditor") -> list:
    from . import schedule as SCH
    beats, st, rows = load_beats(save.db), load_state(save.db), []
    if bid in beats and state_of(st, bid) not in DECIDED:
        _cancel(save, beats, st, bid, now_min, turn, why, by, rows, SCH.active(save.db))
        save_state(save.db, st)
        log_butterfly(save.db, rows)
    return rows


def _after_parent(b, st, act, now_min):
    """The minute this beat should come at when the beat it follows came later than planned (None: nothing to shift)."""
    out = None
    for c in b.get("conds") or []:
        if c.get("c") != "beat":
            continue
        rec, pc, me = (st["beats"].get(c.get("id")) or {}), _card_of(act, c.get("id")), _card_of(act, b["id"])
        if rec.get("t_min") is None or not pc or pc.get("due_min") is None or not me or me.get("due_min") is None:
            continue
        gap = max(0, int(me["due_min"]) - int(pc["due_min"]))
        if int(rec["t_min"]) > int(pc["due_min"]):
            out = max(out or 0, int(rec["t_min"]) + gap, int(me["due_min"]))
    return None if out is None else max(out, int(now_min))


def tell_places(save, b, now_min: int):
    """TRUEHEART 12-27 ฉ7 · a beat that happened and names a place tells the PC that place exists (ordered to report at จุดตรึงคอร์วิน, and
    the map did not have it). The place's own whole name in the beat's text, or the beat's `to`."""
    from . import atlas
    text = f"{b.get('what') or ''} {b.get('effect') or ''}"
    for pid, p in list(save.places.items()):
        name = str(p.get("name") or "")
        if pid == b.get("to") or len(name) >= 6 and name in text:
            for q in reversed(atlas.chain(save, pid)):
                atlas.learn(save, place=q, how="heard", t_min=now_min)


def heard_places(save, prose: str, player: str, now_min: int) -> list:
    """TRUEHEART 12-27 · a place somebody names aloud in front of the PC is on the PC's map from then on ("deliver it to Halden station", and the
    next turn the trip there was refused: never heard of). Spoken lines only, whole names only, never one the player brought up themselves."""
    from . import atlas
    from .postcheck import quotes
    said, out = " ".join(quotes(prose or "")), []
    for pid, p in list(save.places.items()):
        name = str(p.get("name") or "")
        if len(name) >= 6 and name in said and name not in (player or "") and not atlas.pc_knows_place(save, pid):
            for q in reversed(atlas.chain(save, pid)):
                atlas.learn(save, place=q, how="heard", t_min=now_min)
            out.append(pid)
    return out


BREATH_MIN = 180        # story time after one beat before another with no hour of its own comes
ASK_MAX = 2             # turns an event with the author's own hour may be led up to before it must happen


def _no_drag(save, beats, sched):
    """PLOTFIX 12-26 (live ติดเกาะ 2, T5-T7) · the crash fell due at 10:00 and the Auditor neither landed nor deferred it: three
    turns of a shaking plane, and its grace is three days. An event whose hour the author named gets ASK_MAX turns of
    lead-up; then it is the machine's (sched["force"]). A defer moves due_min and starts the count again. An event without
    an hour keeps waiting for a fitting moment, as before."""
    from . import schedule as SCH
    for c in list(sched.get("due") or []):
        b = beats.get((c.get("plot") or {}).get("beat")) or {}
        if not (b.get("when") or {}).get("at"):
            continue
        a = c.get("asked") or {}
        n = int(a.get("n") or 0) if a.get("due") == c.get("due_min") else 0
        if n >= ASK_MAX:
            sched["due"].remove(c)
            sched.setdefault("force", []).append(c)
            continue
        c["asked"] = {"due": c.get("due_min"), "n": n + 1}
        SCH.save_card(save.db, c)


def _not_there(save, sched):
    """PLOTFIX 12-26 (live T10) · "land" was said, the PC still sits in the plane: where the event leaves them (`to`) is a fact
    the machine can read, so it does not ask — the event happens this turn."""
    from . import atlas, schedule as SCH
    at = set(atlas.chain(save, save.here()))
    for c in list(sched.get("placed") or []):
        if not c.get("to") or c.get("carried"):
            continue
        if c["to"] in at:                                # brought there once: where they walk later is their own business
            c["carried"] = True
            SCH.save_card(save.db, c)
        else:
            sched["placed"].remove(c)
            sched.setdefault("force", []).append(c)


def tick(save, now_min: int, turn: int, sched: dict, record=None) -> dict:
    """What the plot does this turn (13.2 · 13.4): ① cards play closed → fired / cancelled · ② a condition-only beat whose
    condition came true → due now · ③ a beat near or due: the three cases — ok · adapt (pending for the Auditor's
    `plot` label; past its grace the machine takes the first stand-in) · cancel (+ cascade + backup) · ④ hold free: a
    beat past its grace lapses instead of being forced. Edits `sched` in place (a cancelled/pending card leaves due/force).
    → {"pending": {bid: {role: [cands]}}, "rows": [butterfly rows]}"""
    from . import schedule as SCH
    out = {"pending": {}, "rows": []}
    if not has_plot(save.db):
        return out
    beats, st = load_beats(save.db), load_state(save.db)
    hold_ = hold(save.db)
    act = SCH.active(save.db)
    rows = out["rows"]
    drop = set()
    for bid, b in beats.items():
        c = _card_of(act, bid)
        if not c or state_of(st, bid) in DECIDED:
            continue
        if c.get("state") == "done":                                                       # ①
            tell_places(save, b, now_min)
            rows.append(_row(st, bid, "fired" if not (st["beats"].get(bid) or {}).get("role_now") else "adapted",
                             now_min, turn, case="fired", by="play"))
            continue
        if c.get("state") in ("cancelled", "expired"):
            _cancel(save, beats, st, bid, now_min, turn, f"card {c['state']}", "play", rows, act)
            continue
        if c.get("due_min") is None and c.get("cond"):                                      # ②
            if cond_ok(save, c["cond"], now_min, st) is True:
                SCH.move(save.db, c["id"], now_min, now_min, turn, "plot condition met")
                c = SCH.get(save.db, c["id"])
                sched.setdefault("due", []).append(c)
            else:
                continue
        if c.get("placed"):                                                                # PLOTFIX · on the page, waiting for the
            drop.add(c["id"])                                                              # Auditor's word that it really happened
            continue
        status = SCH.status(c, now_min, save.db)
        if status not in ("near", "due", "over"):
            continue
        if status == "due" and not (b.get("when") or {}).get("at") and not any(x.get("c") == "beat" for x in b.get("conds") or []) and any(
                s.get("s") in ("fired", "adapted") and x != bid and 0 <= int(now_min) - int(s.get("t_min") or -10 ** 9) < BREATH_MIN for x, s in st["beats"].items()):
            drop.add(c["id"])                                                              # TRUEHEART 12-27 ฉ4 · another beat has only just happened: this one can wait
            continue
        if status in ("due", "over"):                                                      # PLOTFIX · it follows a beat still to come,
            if waiting_on(beats, b, st) or world_open(save, b, now_min):                                                   # or one that came late: keep the author's gap
                drop.add(c["id"])
                continue
            late = _after_parent(b, st, act, now_min)
            if late is not None and not c.get("gapped"):
                SCH.move(save.db, c["id"], late, now_min, turn, "keeps its distance from the beat before it")
                c = SCH.get(save.db, c["id"])
                c["gapped"] = True
                SCH.save_card(save.db, c)
                if late > now_min:
                    drop.add(c["id"])
                    continue
                status = SCH.status(c, now_min, save.db)
                if status == "due":
                    drop.add(c["id"])
                    sched.setdefault("due", []).append(dict(c, _again=True))
        v = check_beat(save, dict(b, role=dict(b.get("role") or {}, **((st["beats"].get(bid) or {}).get("role_now") or {}))),
                       now_min, st, hold_=hold_, due=status in ("due", "over"))
        if v["case"] == "cancel":                                                          # ③ case 3
            why = " · ".join(f"{x.get('c')}({x.get('who') or x.get('place') or x.get('actor') or ''})" for x in v["broken"])
            _cancel(save, beats, st, bid, now_min, turn, why, "machine", rows, act)
            drop.add(c["id"])
        elif v["case"] == "adapt":                                                         # ③ case 2
            if status == "over":
                save_state(save.db, st)
                for r, cands in v["roles"].items():
                    rr = adapt(save, bid, r, cands[0], now_min, turn, by="machine")
                    if rr:
                        rows.append(dict(rr, logged=True))
                st = load_state(save.db)
            else:
                st["beats"][bid] = dict(st["beats"].get(bid) or {}, s="near", pending=v["roles"], broken=v["broken"])
                out["pending"][bid] = v["roles"]
                drop.add(c["id"])
        elif state_of(st, bid) == "plan":
            st["beats"][bid] = dict(st["beats"].get(bid) or {}, s="near", t_min=int(now_min), turn=int(turn))
    if hold_ == "free":                                                                    # ④
        for c in list(sched.get("force") or []):
            if (c.get("plot") or {}).get("beat") in beats and c["id"] not in drop:
                SCH.finish(save.db, c["id"], "expired", now_min, turn, "plot hold free")
                rows.append(_row(st, c["plot"]["beat"], "cancelled", now_min, turn, case="lapse", by="machine"))
                drop.add(c["id"])
    for k in ("due", "force"):
        sched[k] = [c for c in sched.get(k) or [] if c["id"] not in drop or c.pop("_again", None)]
    if hold_ != "free":
        _no_drag(save, beats, sched)
        _not_there(save, sched)
    save_state(save.db, st)
    log_butterfly(save.db, [r for r in rows if not r.pop("logged", False)])
    if record and rows:
        record({"tag": "v2_plot", "turn": turn, "rows": [{k: r.get(k) for k in ("beat", "case", "by")} for r in rows],
                "pending": list(out["pending"])})
    return out


def block(save, now_min: int) -> str:
    """[PLOT] for the Auditor (never the Narrator): the premise · beats waiting for a stand-in, with the machine's
    candidates · the hold. Empty when the save has no plot (the prompt does not grow)."""
    if not has_plot(save.db):
        return ""
    a, st, beats = load_arcs(save.db), load_state(save.db), load_beats(save.db)
    lines = []
    if a["premise"]:
        lines.append(f"premise (where the world heads if nobody intervenes): {a['premise'][:200]}")
    for bid, rec in st["beats"].items():
        if rec.get("pending") and bid in beats:
            b = beats[bid]
            cands = " · ".join(f"{r} → " + ", ".join(f"{x}({save.name(x) or x})" for x in xs) for r, xs in rec["pending"].items())
            broke = ", ".join(f"{x.get('c')}({x.get('who') or ''})" for x in rec.get("broken") or [])
            lines.append(f"{bid}: duty={b.get('fn')} \"{b.get('what')}\" · broken: {broke} · stand-ins: {cands} "
                         f"→ plot{{op:adapt,id,role,to}} or plot{{op:cancel,id,why}}")
    if lines and hold(save.db) == "high":
        lines.append("hold=high: fate pulls back — prefer adapt")
    return ("[PLOT] (the author's plan — never tell the player) " + "\n".join(lines)) if lines else ""


# ── /ผลกระทบ (F7) — on a copy in memory: nothing written ─────────────────────────────────────────
def simulate(save, overlay: dict, now_min: int) -> dict:
    """What the plan would do if `overlay` were true: every beat not yet decided checked with the same check_beat play
    uses (so the forecast and the turn can never disagree), cancels cascaded, the gauge as it would read. Writes nothing."""
    beats, st0 = load_beats(save.db), load_state(save.db)
    st = {"beats": {k: dict(v) for k, v in st0["beats"].items()}, "arc_now": st0.get("arc_now")}
    hold_ = hold(save.db)
    out = {"adapt": {}, "cancel": [], "cascade": {}, "ok": []}
    for bid, b in sorted(beats.items(), key=lambda x: ((x[1].get("when") or {}).get("day") or 999, x[0])):
        if state_of(st, bid) in DECIDED:
            continue
        v = check_beat(save, b, now_min, st, overlay, hold_)
        if v["case"] == "cancel":
            fall = cascade(beats, st, bid, recheck=lambda x: check_beat(save, x, now_min, st, overlay, hold_)["case"])
            out["cancel"].append(bid)
            out["cascade"][bid] = fall
            for x in [bid] + fall:
                st["beats"][x] = {"s": "cancelled"}
        elif v["case"] == "adapt":
            out["adapt"][bid] = v["roles"]
            st["beats"][bid] = {"s": "adapted"}
        else:
            out["ok"].append(bid)
    out["gauge"] = gauge(save.db, st, beats)
    return out


def needs(save, beat: dict) -> list:
    """/ปลูกเมล็ด · what a beat's duty needs that the save does not hold yet (13.6) → [{need, th, room, skill, who}]."""
    from .scene import read
    fn = table(save.db)["functions"].get(beat.get("fn")) or {}
    role = beat.get("role") or {}
    actors = [v for v in role.values() if v in save.actors and v != PC]
    secrets = (read(Path(save.db) / "World" / "secrets.json", {}) or {}).get("secrets") or []
    out = []
    for n in fn.get("needs") or []:
        sk, who = n.get("skill"), (actors[0] if actors else None)
        have = True
        if sk == "goals":
            have = bool(who) and bool((read(Path(save.db) / "Actors" / who / "goals.json", {}) or {}).get("goals"))
        elif sk == "secret":
            have = bool(who) and any(who in (x.get("known_by") or []) for x in secrets)
        elif sk == "map":
            have = any(v in save.places for v in role.values())
        elif sk == "faction":
            have = sum(1 for v in role.values() if v and FA_get(save.db, v)) >= 2
        elif sk == "arcline":
            have = bool(str(beat.get("effect") or "").strip())
        if not have:
            out.append({"need": n["id"], "th": n.get("th") or n["id"], "room": n.get("room"), "skill": sk, "who": who})
    for r, x in role.items():
        if x and x not in save.actors and x not in save.places and not FA_get(save.db, x):
            out.append({"need": f"role:{r}", "th": f"ผู้รับบท {r} ({x}) ยังไม่มีในเซฟ", "room": "npc", "skill": "identity", "who": x})
    return out


def FA_get(db, fid):
    from . import factions as FA
    return FA.get(db, fid)
