"""v2 MARK M2 (10-15) · special marks — a named state of one person, set by the author through the Wingman, that comes on
when its condition is true and tells the Narrator what to write while it lasts (เจ้านาย 10-15 "ทำให้วิงแมนสามารถติด
ป้ายพิเศษได้สำหรับตัวละครนั้นๆ เช่น Ahegao หรืออื่นๆ ที่อาจไม่เกี่ยวกันกับชั้นผู้ใหญ่เลยก็ได้ ทำให้ยืดหยุ่นเผื่อไว้").

    Actors/<id>/special_marks.json       the author's (author_write → survives a reset):
                                 {"marks": {mid: {name, when, text, last, adult, again, toward?, show, note, made}}}
    Actors/<id>/special_mark_state.json  play's (snapshot → undo · gone on reset):
                                 {"m": {mid: {on, at, turn, until, n, why, mem}}}

`when` is a cond.py expression — any value in the registry (vars.py), and the turn's own events (now.* — a climax this
turn, its rung, the act, any counted event: now.ev.<name>). `last`: "turn" (this turn only — the default) · "while"
(as long as `when` stays true) · {"min": n} (n story minutes from when it came on). `again` (default true): it can come
on again after it ends (an ahegao at every climax that earns it) — false = once ever.

Unlike an unlock a mark changes no value: it is words for the Narrator ([MARK] on the card while on · a
[TURN_DIRECTIVE] the turn it comes on). A mark whose id is a built-in climax rung (ahegao · peak-undone · peak-held)
replaces that rung's built-in words for this person. The adult wall: `adult` true, or a condition that reads an adult
value, needs the mature layer and an adult — at the check, never only at the save.
"""
import json
from pathlib import Path

from . import cond as C
from . import persontext as PT
from . import vars as V
from .scene import read, write

LASTS = ("turn", "while")
SHOWS = ("hidden", "toast")
RUNGS = ("ahegao", "peak-undone", "peak-held")
MAX_PER_PERSON = 24          # PLANSHORT P4 · the same ceiling the unlocks declare (unlock.json max_per_person)
PRESETS_FP = Path(__file__).resolve().parent / "data" / "core" / "mark_presets.json"


def _dfp(db, who):
    return Path(db) / "Actors" / who / "special_marks.json"


def _sfp(db, who):
    return Path(db) / "Actors" / who / "special_mark_state.json"


def defs(db, who) -> dict:
    try:
        return {k: v for k, v in ((read(_dfp(db, who), {}) or {}).get("marks") or {}).items() if isinstance(v, dict)}
    except Exception:
        return {}


def state(db, who) -> dict:
    try:
        return (read(_sfp(db, who), {}) or {}).get("m") or {}
    except Exception:
        return {}


def save_state(db, who, st: dict, sw: dict = None):
    """The play state: the marks' own records + MARKSW's switches (kept whole unless `sw` is given)."""
    if sw is None:
        try:
            sw = (read(_sfp(db, who), {}) or {}).get("sw") or {}
        except Exception:
            sw = {}
    write(_sfp(db, who), {"m": st, **({"sw": sw} if sw else {})})


# ── 10-19 MARKSW · an unlock turns a mark off / back on (docs/plans/แผนปลดล็อกสั่งป้ายพิเศษ (MARKSW).md) ──────────
# sw[mid] = {state: off|on, by: "<owner>:<uid>", for: unlock|forever|{min}|{until}, at, turn, until?, umem?}
# off = it goes out now and its `when` does nothing until switched on again · on = it may come on again — by its own
# `when`, never at once (เจ้านาย 1.1) · `start_off` on the def = off until an unlock switches it on (1.6) · the later
# switch wins (1.8) · the unlock's undo puts back what it changed while `for` is unlock (1.7) · in the play state, so a
# turn's undo puts it back too (1.4).
FORS = ("unlock", "forever")


def switches(db, who) -> dict:
    try:
        return (read(_sfp(db, who), {}) or {}).get("sw") or {}
    except Exception:
        return {}


def is_off(d: dict, ent) -> bool:
    s = (ent or {}).get("state")
    return s == "off" or (bool(d.get("start_off")) and s != "on")


def off_now(db, who, mid) -> bool:
    d = defs(db, who).get(mid)
    return bool(d) and is_off(d, switches(db, who).get(mid))


def switch(save, who, mid, to: str, *, by: str, for_=None, now_min: int, turn: int) -> dict:
    """Turn one mark of `who` off/on (MARKSW). → {"was": the entry it replaced (None = none) · "ev": the log row}."""
    db = save.db
    sw = switches(db, who)
    st = state(db, who)
    was = sw.get(mid)
    f = for_ if for_ is not None else "unlock"
    ent = {"state": to, "by": by, "for": f, "at": int(now_min), "turn": int(turn)}
    if isinstance(f, dict) and f.get("min") is not None:
        ent["until"] = int(now_min) + max(0, int(f["min"]))
    sw[mid] = ent
    d = defs(db, who).get(mid) or {}
    if to == "on" and d.get("again") is False and (st.get(mid) or {}).get("n"):
        st.setdefault(mid, {})["n"] = 0                  # 1.9 · a once-only mark switched on counts from zero again
    save_state(db, who, st, sw)
    return {"was": was, "ev": {"who": who, "id": mid, "op": "switch_" + to, "name": d.get("name") or mid, "by": by,
                               "for": f if isinstance(f, str) else json.dumps(f, ensure_ascii=False)}}


def unswitch(db, who, mid, *, by: str, was):
    """The unlock that switched it is undone: what it replaced comes back — unless a later switch took over (1.8)."""
    sw = switches(db, who)
    if (sw.get(mid) or {}).get("by") != by:
        return False
    if was:
        sw[mid] = was
    else:
        sw.pop(mid, None)
    save_state(db, who, state(db, who), sw)
    return True


def _sw_expire(cx, who, ds, sw) -> list:
    """Timed / until-a-condition switches that have run out → dropped (the mark is back to its default). → mids."""
    gone = []
    for mid, ent in list(sw.items()):
        f = ent.get("for")
        d = ds.get(mid)
        if d is None:
            gone.append(mid)
        elif ent.get("until") is not None and int(cx.now_min) > int(ent["until"]):
            gone.append(mid)
        elif isinstance(f, dict) and f.get("until"):
            if C.ev(cx, f["until"], who, d.get("toward"), ent.setdefault("umem", {})) is True:
                gone.append(mid)
    for mid in gone:
        sw.pop(mid, None)
    return gone


def owners(db) -> list:
    d = Path(db) / "Actors"
    return sorted(p.parent.name for p in d.glob("*/special_marks.json")) if d.is_dir() else []


def presets() -> dict:
    try:
        return json.loads(PRESETS_FP.read_text(encoding="utf-8"))
    except Exception:
        return {}


def is_adult(d: dict) -> bool:
    """The mark sits behind the adult wall: said so, or its condition reads an adult value."""
    if d.get("adult"):
        return True
    for p in list(C.paths_in(d.get("when") or {})) + [str(e.get("v")) for e in d.get("then") or [] if isinstance(e, dict) and e.get("v")]:
        row = V.info(p)
        if row and row.get("adult"):
            return True
    return False


def _walled(save, who, d, now_min) -> bool:
    if not is_adult(d):
        return False
    from . import intim as IN
    return not (IN.mature(save) and IN.adult(save, who, now_min))


def on_now(save, who, now_min: int) -> list:
    """[(mid, def, rec)] the marks of `who` that are on at this minute (a 'turn' mark only on the turn it came on —
    the caller asks within that turn; a timed one until its minute)."""
    ds = defs(save.db, who)
    if not ds:
        return []
    st = state(save.db, who)
    sw = switches(save.db, who)
    out = []
    for mid, d in ds.items():
        rec = st.get(mid) or {}
        if not rec.get("on") or _walled(save, who, d, now_min) or is_off(d, sw.get(mid)):   # MARKSW
            continue
        if rec.get("until") is not None and int(now_min) > int(rec["until"]):
            continue
        out.append((mid, d, rec))
    return out


def rung_of(mid: str) -> str:
    """The built-in rung a mark id names, or "" — CLONE 10-17: a stored id is slugged (peak-held → peak_held), so the
    hyphen form never matched and the author's own peak_held words came ON TOP of the built-in ones (real save: ยูมิ)."""
    m = str(mid or "").replace("_", "-")
    return m if m in RUNGS else ""


def has_rung(db, who, rung: str) -> bool:
    """This person's author set their own words for a built-in climax rung (the mark's id is the rung's name)."""
    return any(rung_of(m) == rung for m in defs(db, who))


# ── the check (end of ④, after unlocks) ─────────────────────────────────────────────────────────────
def _until(d, now_min):
    last = d.get("last") or "turn"
    if isinstance(last, dict) and last.get("min") is not None:
        return int(now_min) + max(0, int(last["min"]))
    return None


def _default_cd() -> int:
    """MARKCARD 12-07 · default rest (story min) for a mark with no author cooldown — data/core/unlock.json."""
    try:
        from . import unlock as UL
        return max(0, int(UL.table().get("default_cooldown_min") or 0))
    except Exception:
        return 0


def _cooldown(d, mid=None) -> int:
    """PLANSHORT P4 · `cooldown:{min:N}` — after it goes off it waits N story minutes before it can come on again."""
    c = (d or {}).get("cooldown")
    try:
        if isinstance(c, dict):
            return max(0, int(c.get("min") or 0))
        if isinstance(c, (int, float)) and not isinstance(c, bool):
            return max(0, int(c))
    except (TypeError, ValueError):
        pass
    if c is None and mid not in RUNGS:                   # MARKCARD 12-07 · explicit 0 wins; climax rungs fire per climax
        return _default_cd()
    return 0


def cadence(d) -> int:
    """V1FEEL M1 · how many turns a long-running mark waits before the Narrator is reminded of its frame again.
    `cadence: 0` = only when the mark actually changes (never by the clock). Default 3."""
    try:
        return max(0, int((d or {}).get("cadence", 3)))
    except (TypeError, ValueError):
        return 3


def _remind(rec: dict, d: dict, turn: int) -> bool:
    """V1FEEL M1 · set `rec["remind"]` for THIS turn: True when the frame may be sent again. A true activation always
    reminds (it is news); a re-arm or a standing `while` only every `cadence` turns (0 = never again)."""
    n = cadence(d)
    last = rec.get("remind_turn")
    due = rec.get("n") is None or last is None or (n > 0 and int(turn) - int(last) >= n)
    rec["remind"] = bool(due)
    if due:
        rec["remind_turn"] = int(turn)
    return bool(due)


def _rung_losers(cx, save, who, ds, st, turn, now_min) -> set:
    """ACTS · one climax-rung mark per person per turn (live ไซไฟแฟนตาซี 2 T13: ahegao + peak_held came on together — two
    faces at once). Of the rung marks that would come on now: the one named for the rung the machine gave wins, else the
    highest rung (an author who wrote only an ahegao for every climax still gets it). → the ids that stay off."""
    cands = []
    for mid, d in ds.items():
        rg = rung_of(mid)
        rec = st.get(mid) or {}
        if not rg or rec.get("on") or _walled(save, who, d, now_min) or (rec.get("n") and d.get("again") is False) \
                or is_off(d, switches(save.db, who).get(mid)):  # MARKSW · a switched-off rung mark is not a candidate
            continue
        if C.ev(cx, d.get("when") or {}, who, d.get("toward"), dict(rec.get("mem") or {})) is True:
            cands.append((mid, rg))
    if len(cands) < 2:
        return set()
    now_rung = (cx.now_ev.get(who) or {}).get("rung") or ""
    win = next((m for m, rg in cands if rg == now_rung), None) or min(cands, key=lambda x: RUNGS.index(x[1]))[0]
    return {m for m, _rg in cands if m != win}


# ── MKUL MK4a · one mark per group per turn (a climax ladder shows ONE rung) ──────────────────────────────────────────────
# Real saves: the PC of หาทำ had ahegao (chain ≥ 2) + convulse (chain ≥ 3) — both at the 3rd; เรนะ heavy (≥ 3) + ahegao (≥ 4).
# `group` on a def = its group; with none, a mark that reads the climax run (now.chain · now.rung) or names a built-in rung is
# in "peak" (only one for the climax moment itself — last "turn"). Of a group's marks that would come on this turn, the highest rank wins: `rank`, else the run number it starts
# at, else its place in the list. A mark that is only about the act (กระแทกไม่หยุด: peak + give.sex) stays apart.
def _chain_floor(node):
    if isinstance(node, dict):
        if node.get("v") == "now.chain":
            for op, add in (("eq", 0), ("gte", 0), ("gt", 1)):
                if op in node:
                    try:
                        return int(node[op]) + add
                    except (TypeError, ValueError):
                        return None
        for v in node.values():
            if isinstance(v, (dict, list)):
                r = _chain_floor(v)
                if r is not None:
                    return r
    elif isinstance(node, list):
        for x in node:
            r = _chain_floor(x)
            if r is not None:
                return r
    return None


def group_of(mid: str, d: dict) -> str:
    g = str((d or {}).get("group") or "").strip()
    if g:
        return g
    if ((d or {}).get("last") or "turn") != "turn":      # an after-state (blank for an hour after) is not a face of the climax
        return ""
    ps = set(C.paths_in((d or {}).get("when") or {}))
    return "peak" if rung_of(mid) or ps & {"now.chain", "now.rung"} else ""


def rank_of(mid: str, d: dict, idx: int):
    if isinstance((d or {}).get("rank"), (int, float)):
        return (2, d["rank"], idx)
    cf = _chain_floor(C.canon((d or {}).get("when") or {}))
    if cf is not None:
        return (1, cf, idx)
    return (0, RUNGS.index(rung_of(mid)) * -1 if rung_of(mid) else 0, idx)


def _group_losers(cx, save, who, ds, st, now_min, skip) -> set:
    cands = {}
    for i, (mid, d) in enumerate(ds.items()):
        g = group_of(mid, d)
        rec = st.get(mid) or {}
        if not g or mid in skip or rec.get("on") or _walled(save, who, d, now_min) or (rec.get("n") and d.get("again") is False) \
                or is_off(d, switches(save.db, who).get(mid)):
            continue
        if C.ev(cx, d.get("when") or {}, who, d.get("toward"), dict(rec.get("mem") or {})) is True:
            cands.setdefault(g, []).append((rank_of(mid, d, i), mid))
    out = set()
    for rows in cands.values():
        if len(rows) > 1:
            win = max(rows)[1]
            out |= {m for _r, m in rows if m != win}
    return out


def ladder_on(db, who, turn: int) -> bool:
    """MKUL MK4a · the author's own climax ladder ("peak" group) came on for them this turn — the built-in rung's words then
    stay out of the Narrator's block (two faces for one climax: 'ยังไม่หลุด' + 'หลุดพร้อมกันหมด')."""
    ds, st = defs(db, who), state(db, who)
    return any((st.get(m) or {}).get("on") and int((st.get(m) or {}).get("turn") or -1) == int(turn) and group_of(m, d) == "peak"
               and not rung_of(m) for m, d in ds.items())


def eligible_for_ai(save, who, now_min: int, turn: int = 0) -> list:
    """PLAYAID M (12-16) · the marks of `who` the Auditor may trigger this turn (the same list the `[MARKS]` brief
    shows): not on yet · not walled · not switched off · not spent (again:false) · not cooling down."""
    ds = defs(save.db, who)
    if not ds:
        return []
    st, sw = state(save.db, who), switches(save.db, who)
    out = []
    for mid, d in ds.items():
        rec = st.get(mid) or {}
        if rec.get("on") or _walled(save, who, d, now_min) or is_off(d, sw.get(mid)) \
                or (rec.get("n") and d.get("again") is False):
            continue
        _cd = _cooldown(d, mid)
        if _cd and rec.get("off_at") is not None and int(now_min) - int(rec["off_at"]) < _cd:
            continue
        out.append((mid, d))
    return out


def check(save, now_min: int, turn: int, now_ev: dict = None, record=None, forced=None) -> list:
    """Every mark of every owner: what came true comes on · what has run out goes off. → [events]
    now_ev = {who: {...}} this turn's own events (vars now.*) — None outside a turn (those conditions then wait).
    forced = [(who, mid)] — PLAYAID M · marks the Auditor named this turn from the [MARKS] descriptions (the machine's
    guards — walled · switched off · spent · cooling down · group/rung losers — still hold)."""
    cx = V.Cx(save, now_min, turn)
    cx.now_ev = now_ev or {}
    forced_set = {(str(w), str(m)) for w, m in (forced or [])}
    out = []
    for who in owners(save.db):
        if who not in save.actors:
            continue
        ds = defs(save.db, who)
        st = state(save.db, who)
        sw = switches(save.db, who)
        before = json.dumps([st, sw], sort_keys=True, ensure_ascii=False, default=str)
        for mid in _sw_expire(cx, who, ds, sw):          # MARKSW · a timed / until switch ran out
            out.append({"who": who, "id": mid, "op": "switch_end", "name": (ds.get(mid) or {}).get("name") or mid})
        skip_rung = _rung_losers(cx, save, who, ds, st, turn, now_min)
        skip_rung |= _group_losers(cx, save, who, ds, st, now_min, skip_rung)
        for mid, d in ds.items():
            rec = st.setdefault(mid, {})
            last = d.get("last") or "turn"
            walled = _walled(save, who, d, now_min)
            off = is_off(d, sw.get(mid))                 # MARKSW · switched off: out now, its `when` does nothing
            boundary = False                             # BADGES 11-09 · ended only because the turn changed
            if rec.get("on"):                              # does it end now?
                end = walled or off
                if last == "turn":
                    boundary = int(rec.get("turn") or -1) != int(turn) and not end
                    end = end or boundary
                elif last == "while":
                    # a forced (Auditor-judged) mark stays on through its activation turn even if its machine `when`
                    # is not literally true; from the next turn the condition decides again
                    end = end or (int(rec.get("forced_turn") or -1) != int(turn)
                                  and C.ev(cx, d.get("when") or {}, who, d.get("toward"), rec.setdefault("mem", {})) is not True)
                elif rec.get("until") is not None:
                    end = end or int(now_min) > int(rec["until"])
                if not end:
                    _remind(rec, d, turn)                    # V1FEEL M1 · cadence for the frame's reminder
                    continue
                rec.update(on=False, off_at=int(now_min), off_turn=int(turn))
                rec["remind"] = False
                out.append({"who": who, "id": mid, "op": "off", "name": d.get("name") or mid})
                if last == "turn" and int(rec.get("turn") or -1) == int(turn):
                    continue
            if walled or off or (rec.get("n") and d.get("again") is False):
                continue
            _cd = _cooldown(d, mid)
            if _cd and rec.get("off_at") is not None and int(now_min) - int(rec["off_at"]) < _cd:
                continue                                 # PLANSHORT P4 · still cooling down from its last run
            if mid in skip_rung:
                continue
            trace = []
            _forced = (str(who), str(mid)) in forced_set
            if _forced or C.ev(cx, d.get("when") or {}, who, d.get("toward"), rec.setdefault("mem", {}), trace=trace) is True:
                rec.update(on=True, at=int(now_min), turn=int(turn), until=_until(d, now_min), n=int(rec.get("n") or 0) + 1,
                           why=([{"v": "ai", "ok": True}] if _forced else
                                [{k: t.get(k) for k in ("v", "cur", "ok") if k in t} for t in trace][:8]))
                if _forced:
                    rec["forced_turn"] = int(turn)
                # V1FEEL M1 · a TRUE activation always brings the frame; a turn-boundary re-arm only every `cadence`
                # turns (วัฒน์: `commanding` re-armed 30/39 turns and the Narrator copied it every time)
                if boundary:
                    _remind(rec, d, turn)
                else:
                    rec["remind"], rec["remind_turn"] = True, int(turn)
                out.append({"who": who, "id": mid, "op": "on", "name": d.get("name") or mid, "text": PT.render(d.get("text"), save.db, who, d.get("toward"))[:900],
                            "show": d.get("show") or "toast", "why": rec["why"],
                            "remind": bool(rec.get("remind")),
                            **({"finish": True} if d.get("finish") is True else {}),   # FB9 12-11 · orders its owner's finish
                            # this ON is only a re-arm of the same state after the turn boundary → not news
                            **({"repeat": True} if boundary else {})})
        if json.dumps([st, sw], sort_keys=True, ensure_ascii=False, default=str) != before:
            save_state(save.db, who, st, sw)
    if record:
        for e in out:
            record({"tag": "v2_mark", "turn": turn, **{k: v for k, v in e.items() if k in ("who", "id", "op", "name", "why", "finish")}})
    return out


def would_come(save, who, now_min: int, turn: int, now_ev: dict) -> list:
    """FB9 F2 · the marks of `who` whose `when` would come TRUE with `now_ev` as this turn's events, and that are not on
    already → [(id, def)]. PURE — it reads what check() reads and writes nothing (no state, no memory: `mem` is a copy)."""
    import copy
    cx = V.Cx(save, now_min, turn)
    cx.now_ev = now_ev or {}
    ds = defs(save.db, who)
    if not ds:
        return []
    st, sw = state(save.db, who), switches(save.db, who)
    skip = _rung_losers(cx, save, who, ds, st, turn, now_min)
    skip |= _group_losers(cx, save, who, ds, st, now_min, skip)
    out = []
    for mid, d in ds.items():
        rec = st.get(mid) or {}
        if rec.get("on") or mid in skip or _walled(save, who, d, now_min) or is_off(d, sw.get(mid)) \
                or (rec.get("n") and d.get("again") is False):
            continue
        _cd = _cooldown(d, mid)
        if _cd and rec.get("off_at") is not None and int(now_min) - int(rec["off_at"]) < _cd:
            continue
        if C.ev(cx, d.get("when") or {}, who, d.get("toward"), copy.deepcopy(rec.get("mem") or {})) is True:
            out.append((mid, d))
    return out


_STEP_RANK = {"none": 0, "spark": 1, "rise": 2, "surge": 3}


def _slot(out, a):
    return out.setdefault(a, {"peak": False, "chain": 0, "rung": "", "act": "", "consent": "", "done_to": False, "ev": set(),
                              # ACTS AC3 · everything the turn's labels were for this body — sets, so a group scene keeps all
                              "acts": set(), "give": set(), "get": set(), "used": set(), "got": set(), "inside": False,
                              "lead": False, "with": set(), "group": "", "fin_by": "", "fin_act": "", "watchers": 0,
                              "pose": "", "pose_cat": "", "finish_at": "",            # POSES 10-19
                              "depth": "", "depth_zone": "", "bulge": "", "bulge_level": "",   # SIZEPLAY 10-23 · ANATOMY 11-08
                              "cum": "", "cum_where": "", "condom": "",
                              "_main": (-1, -1), "_got": []})


def now_events(save, intim_out, noted: dict, labels=None, present=None) -> dict:
    """{who: {peak, chain, rung, act, consent, done_to, ev, acts, give, get, used, got, inside, lead, with, group, fin_by,
    fin_act, watchers}} — this turn's own events, for now.* (vars.py). `intim_out` = the turn's sex/arouse results · `noted`
    = tally.note's {who: [event names]} · `labels` = the turn's v2_sex records (each act on both sides: note_label) ·
    `present` = who is here (watchers = the others here who are not in an act with them)."""
    out = {}
    for o in intim_out or []:
        for a in o.get("peaked") or []:
            s = _slot(out, a)
            s["peak"] = True
            s["chain"] = max(int(s["chain"]), int((o.get("chain") or {}).get(a) or 1))
            s["rung"] = (o.get("rungs") or {}).get(a) or s["rung"]
        for a in o.get("vox") or {}:
            _slot(out, a)
    for who, evs in (noted or {}).items():
        _slot(out, who)["ev"].update(evs)
    for n, r in enumerate(labels or []):
        note_label(out, r, save, n)
    for a, s in out.items():
        if s["peak"] and s["_got"]:                        # what finished them: the strongest act they received
            _rank, act, by = max(s["_got"], key=lambda x: (x[0], x[3]))[:3]
            s["fin_act"], s["fin_by"] = act, by
        if present is not None:
            s["watchers"] = len([x for x in present if x != a and x not in s["with"]])
    for s in out.values():
        s.pop("_main", None)
        s.pop("_got", None)
    return out


def note_label(now_ev: dict, ev: dict, save=None, order: int = 0):
    """A sex label of this turn onto both sides: the act and the partner's consent (done_to = the one it was done to) —
    and with the save (ACTS AC3) what it was for each body: gave/got the act, the parts used and touched, entered, led,
    with whom. The body's main act (now.act · now.group) is the strongest one it received this turn, else the last."""
    from . import intim as IN
    act = IN.act_id(ev.get("act")) or ev.get("act") or ""
    for a, done_to in ((ev.get("who"), False), (ev.get("with"), True)):
        if not a:
            continue
        s = _slot(now_ev, a)
        s["consent"] = ev.get("consent") or s["consent"]
        s["done_to"] = s["done_to"] or (done_to and ev.get("who") != ev.get("with"))
        if save is None:
            s["act"] = act or s["act"]
            continue
    if save is None:
        return
    sp = IN.act_spec(act)
    rl = IN.roles(save, dict(ev, act=act))
    if ev.get("pose"):                                     # POSES · the arrangement this turn (the last label that named one)
        from . import poses as PO
        for a in rl:
            s = _slot(now_ev, a)
            s["pose"], s["pose_cat"] = ev["pose"], str(PO.spec(ev["pose"], save.db).get("cat") or "")
    for a, w in (ev.get("fat") or {}).items():               # POSES · where a man's climax landed
        if a in rl:
            _slot(now_ev, a)["finish_at"] = w
    for a, f in (ev.get("fit") or {}).items():               # SIZEPLAY · ANATOMY · how deep the size went in them · what showed
        d = (f or {}).get("depth") if isinstance(f, dict) else None
        if a in rl and d:
            _slot(now_ev, a).update(depth=d.get("alias") or d.get("key") or "", depth_zone=d.get("key") or "",
                                    bulge=d.get("bulge") or "", bulge_level=d.get("bulge_level") or "")
    for a, c in (ev.get("cum") or {}).items():               # ANATOMY · the seed still inside them
        if a in rl and isinstance(c, dict):
            _slot(now_ev, a).update(cum=c.get("band") or "", cum_where=c.get("where") or "")
    for a, s in (ev.get("condom") or {}).items():            # ANATOMY · the condom this body is wearing
        if a in rl:
            _slot(now_ev, a)["condom"] = s or ""
    for a, r in rl.items():
        s = _slot(now_ev, a)
        s["acts"].add(act)
        if r["give"]:
            s["give"].add(act)
        if r["get"]:
            s["get"].add(act)
        s["used"].update(r["used"])
        s["got"].update(r["got"])
        s["inside"] = s["inside"] or r["inside"]
        s["lead"] = s["lead"] or r["lead"]
        if r["with"]:
            s["with"].add(r["with"])
        arousal = sp.get("arousal") or {}
        rank = _STEP_RANK.get(arousal.get(r["step"]) if isinstance(arousal, dict) else arousal, 0) + (10 if r["get"] else 0)
        if (rank, order) >= s["_main"]:
            s["_main"] = (rank, order)
            s["act"], s["group"] = act, str(sp.get("group") or "")
        if r["get"] or r["give"]:                          # what touched them: the partner's part (self: their own)
            o = rl.get(r["with"]) if r["with"] else r
            part = ((o["used"] if r["get"] else o["got"]) or [""])[0] if o else ""
            came = a in (ev.get("peaked") or [])           # the label the climax came in names it outright
            s["_got"].append((rank + (100 if came else 0), act, part, order))


# ── the author's side ────────────────────────────────────────────────────────────────────────────────
def def_errors(d: dict, *, mature: bool, cx=None, who=None) -> list:
    if not isinstance(d, dict):
        return ["not an object"]
    errs = []
    if not str(d.get("name") or "").strip():
        errs.append("name: needed")
    if not str(d.get("text") or "").strip():
        errs.append("text: what the Narrator writes while it is on — needed")
    if len(str(d.get("text") or "")) > 900:
        errs.append("text: at most 900 characters (the reference library — `frame` carries the rule)")
    if "frame" in d and not isinstance(d["frame"], str):
        errs.append("frame: the one-to-two-line frame the prose must hold")
    elif len(str(d.get("frame") or "")) > 400:
        errs.append("frame: at most 400 characters")
    if d.get("toward") and cx is not None and d["toward"] != "pc" and d["toward"] not in cx.save.actors:
        errs.append(f"toward {d['toward']!r}: nobody with that id")
    errs += C.errors(d.get("when"), mature=mature, has_to=bool(d.get("toward")), cx=cx, who=who)
    last = d.get("last", "turn")
    if not (last in LASTS or (isinstance(last, dict) and isinstance(last.get("min"), int) and last["min"] > 0)):
        errs.append('last: "turn" · "while" · {"min": n}')
    if d.get("show", "toast") not in SHOWS:
        errs.append(f"show: one of {SHOWS}")
    if "cooldown" in d:
        c = d["cooldown"]
        if not (isinstance(c, dict) and isinstance(c.get("min"), int) and c["min"] >= 0):
            errs.append("cooldown: {min: N} — story minutes it waits after going off before it can come on again")
    if "finish" in d and not isinstance(d["finish"], bool):   # FB9 12-11 · coming on orders THIS person to finish
        errs.append("finish: true (the turn it comes on orders its owner to finish — only them) or false")
    elif d.get("finish") and not mature:
        errs.append("finish: the mature layer is off in this campaign")
    if "start_off" in d and not isinstance(d["start_off"], bool):
        errs.append("start_off: true (off until an unlock's mark_on) or false")
    # V1FEEL M2 · optional, data-only flexibility (old saves without them keep the defaults)
    if "cadence" in d:
        c = d["cadence"]
        if isinstance(c, bool) or not isinstance(c, int) or c < 0:
            errs.append("cadence: a whole number of turns ≥ 0 (0 = only when it changes)")
    if "ref_once" in d and not isinstance(d["ref_once"], bool):
        errs.append("ref_once: true (the long reference is sent on its first activation only) or false")
    if "hard" in d and not isinstance(d["hard"], bool):
        errs.append("hard: true (this frame may outrank the scene's change) or false")
    if "role" in d and d["role"] not in ("state", "lens", "moment"):
        errs.append('role: "state" · "lens" · "moment"')
    if is_adult(d) and not mature:
        errs.append("adult mark: the mature layer is off in this campaign")
    then = d.get("then")                                 # MKUL MK3c · what it does to values while it is on
    if then is not None:
        from . import effects as E
        if not isinstance(then, list):
            errs.append("then: a list of effects")
        else:
            for e in then:
                k = (e or {}).get("kind") if isinstance(e, dict) else None
                if k not in E.MARK_EFFECTS:
                    errs.append(f"then {k!r}: a mark only does what lasts while it is on ({' '.join(E.MARK_EFFECTS)}) — "
                                "anything that stays after it ends belongs to an unlock")
                    continue
                if who == "pc":
                    errs.append(f"then {k}: the PC's values are the player's — a PC mark is words only")
                    continue
                errs += [f"then: {x}" for x in E.errors(e, mature=mature, has_to=bool(d.get("toward")), cx=cx, who=who)]
    return errs


def last_th(d: dict) -> str:
    last = d.get("last") or "turn"
    if isinstance(last, dict):
        return f"{last.get('min')} นาทีในเกม"
    return {"turn": "เทิร์นที่ติด", "while": "ตลอดที่เงื่อนไขยังจริง"}.get(last, str(last))


def sw_th(save, d: dict, ent, now_min: int) -> str:
    """1.11 · the author's view of a switch: "🚫 ปิดโดยปลดล็อก <name> (ตามปลดล็อก)" · "⏳ ปิดอีก 2 ชม." · "🔒 ปิดไว้ก่อน
    รอปลดล็อกเปิด" · "" when it is simply on its own condition."""
    if not is_off(d, ent):
        if (ent or {}).get("state") == "on":
            return "✅ เปิดโดยปลดล็อก " + _by_name(save, ent.get("by"))
        return ""
    if not ent:
        return "🔒 ปิดไว้ก่อน รอปลดล็อกเปิด"
    f = ent.get("for")
    if ent.get("until") is not None:
        left = max(0, int(ent["until"]) - int(now_min))
        how = f"⏳ ปิดอีก {left // 60} ชม. {left % 60} นาที" if left >= 60 else f"⏳ ปิดอีก {left} นาที"
    elif isinstance(f, dict) and f.get("until"):
        how = "จนกว่า " + C.words(f["until"], save)
    else:
        how = {"unlock": "ตามปลดล็อก", "forever": "ถาวร"}.get(f, str(f))
    return f"🚫 ปิดโดยปลดล็อก {_by_name(save, ent.get('by'))} ({how})"


def _by_name(save, by) -> str:
    who, _, uid = str(by or "").partition(":")
    if not uid:
        return str(by or "")
    from . import unlock as UL
    d = UL.defs(save.db, who).get(uid) or {}
    return f"{d.get('name') or uid}" + (f" ของ{save.name(who)}" if who in save.actors else "")


def progress(save, who, now_min: int) -> list:
    """[{id, name, on, n, turn, when_th, text, last_th, adult, off, sw_th}] for the sheet and the Wingman — writes nothing."""
    st = state(save.db, who)
    sw = switches(save.db, who)
    on = {m for m, _d, _r in on_now(save, who, now_min)}
    return [{"id": m, "name": d.get("name") or m, "on": m in on, "n": int((st.get(m) or {}).get("n") or 0),
             "turn": (st.get(m) or {}).get("turn"), "when_th": C.words(d.get("when") or {}, save),
             "frame": PT.render(d.get("frame") or "", save.db, who, d.get("toward")),
             "text": PT.render(d.get("text"), save.db, who, d.get("toward")),
             "last_th": last_th(d), "adult": is_adult(d), "rung": bool(rung_of(m)),
             "off": is_off(d, sw.get(m)), "start_off": bool(d.get("start_off")), "sw_th": sw_th(save, d, sw.get(m), now_min)}
            for m, d in defs(save.db, who).items()]
