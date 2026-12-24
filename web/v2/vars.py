"""v2 UNLK L1 · the variable registry — every value the machine holds, readable by ONE name (แผน UNLK 2.1 · เจ้านาย 10-14
"ยืดหยุ่น … นายไม่รู้หรอกว่าอนาคตจะมีการตั้งเงื่อนไขแปลกๆ").

    read(cx, path, who, to=None)      the value now — a Fraction · a word · a bool — or None (absent · walled · unknown)
    paths(cx, who, to=None)           [(path, value)] every concrete path this person has right now (the Wingman · the sheet)
    info(path)                        the provider row: th/en · type · per · adult · effects (what may turn it)
    write(cx, path, who, to, v)       set (only a provider with a writer) → the old value
    push(cx, path, who, to, n)        add n (a number provider with a pusher) → (old, new)

A provider is one row of PROVIDERS: {pat, th, en, type: number|word|bool, per: self|pair|world, adult, effects, read,
keys?, write?, push?}. `pat` names its free parts ("rel.{axis}" · "meter.{vid*}" — a starred part takes the rest, dots
and all). A new system adds ONE row here and is at once a condition (cond.py), a target of an effect (effects.py), a line
on the Wingman's [ENGINE] and on its [LIVE] sheet — nothing else is edited (lesson ส่วนสูง W27-W28: a number nobody else
could read was chased into five systems one round at a time).

The adult layer (intim.*) reads None unless the campaign is mature AND both sides are adults (intim.adult — the one
wall); a pair value whose `to` is missing reads None. Nothing here ever walks a clock or writes on a read.
"""
import re
from fractions import Fraction
from pathlib import Path

from .scene import PC, read as _read, write as _write
from .values import num, dump_num

EFFECT_KINDS = ("speed", "floor", "cap", "push", "set")


class Cx:
    """What a read is made against: the save and the minute. Caches the few costly readers for one evaluation."""

    def __init__(self, save, now_min: int, turn: int = 0):
        self.save = save
        self.now_min = int(now_min)
        self.turn = int(turn)
        self.day = int(now_min) // 1440
        self._c = {}

    def memo(self, key, fn):
        if key not in self._c:
            self._c[key] = fn()
        return self._c[key]


# ── readers, grouped by the system that owns the value ──────────────────────────────────────────────
def _rel(cx, who, to):
    from . import rel as REL
    return cx.memo(("rel", who, to), lambda: REL.now(cx.save.db, who, to, cx.day))


def _rel_axis(cx, who, to, axis):
    r = _rel(cx, who, to)
    return r["axes"].get(axis) if r else None


def _rel_set(cx, who, to, axis, v):
    from . import rel as REL
    r = REL.load(cx.save.db, who, to)
    if r is None:
        r = REL.meet(cx.save.db, who, to, cx.day)
    if r is None:
        return None
    old = r["axes"][axis]
    r["axes"][axis] = max(Fraction(0), min(Fraction(100), num(v)))
    REL.save(cx.save.db, who, to, r)
    cx._c.pop(("rel", who, to), None)
    return old


def _rel_heart(cx, who, to):
    from . import rel as REL
    r = _rel(cx, who, to)
    if not r:
        return None
    h = REL.heart_of(r, cx.save.db)
    return h["id"] if h else ""


def _rel_heart_set(cx, who, to, v):
    """GROW B · an unlock's own word wins — no gate (the author set it, as the Wingman's /ความสัมพันธ์ does)."""
    from . import rel as REL
    old = _rel_heart(cx, who, to) or ""
    v = str(v or "").strip()
    if v and REL.heart_row(cx.save.db, v) is None:
        return None
    REL.set_heart(cx.save.db, who, to, v or "none", "", cx.day, None, "unlock")
    cx._c.pop(("rel", who, to), None)
    return old


def _rel_label_set(cx, who, to, v):
    from . import rel as REL
    r = REL.load(cx.save.db, who, to) or REL.meet(cx.save.db, who, to, cx.day)
    if r is None:
        return None
    old = r.get("label") or ""
    r["label"] = str(v or "")
    REL.save(cx.save.db, who, to, r)
    cx._c.pop(("rel", who, to), None)
    return old


def _adult_ok(cx, who, to=None) -> bool:
    from . import intim as IN
    if not IN.mature(cx.save):
        return False
    return all(IN.adult(cx.save, a, cx.now_min) for a in (who, to) if a)


def _body(cx, who):
    from . import intim as IN
    return cx.memo(("body", who), lambda: IN.tick(IN.body(cx.save.db, who), cx.now_min))


def _cum(cx, who, key):
    """ANATOMY · what is still inside them this turn (the newest deposit that has not leaked out yet)."""
    from . import depth as DP
    act = DP.cum_active(_body(cx, who), cx.now_min)
    return ((act[-1] or {}).get(key) or "") if act else ""


def _scene(cx, who, key):
    """VOICEPLAY V3 · this person's counter in the scene they are in now (0 once the scene is over)."""
    from . import mess as MESS
    return int(MESS.scene_of(_body(cx, who), cx.now_min, _where_of(cx, who)).get(key) or 0)


def _where_of(cx, who):
    try:
        return cx.save.where(who)
    except Exception:
        return None


def _mess_kind(cx, who):
    from . import mess as MESS
    return MESS.kinds(cx.save.db, who, cx.now_min, _where_of(cx, who))


def _condom(cx, who):
    """ANATOMY · the condom this body is wearing (or just wore): on / off / used / broke · '' none."""
    st = (_body(cx, who).get("condom") or {})
    if st.get("broken") and not st.get("on"):
        return "broke"
    if st.get("used") and not st.get("on"):
        return "used"
    return "on" if st.get("on") else ""


def _joined(cx, who, key):
    """JOINED · this body's still-standing connection (role give/get · condom on/used/broke/inside)."""
    from . import joined as JD
    j = JD.get(cx.save, who)
    return str(j.get(key) or "") if j else ""


def _rs():
    from . import restraint as RS
    return RS


def _rs_state(cx, w):
    if w == PC:
        return None
    RS = _rs()
    s = RS.state_of(cx.save, w, cx.now_min) or {}
    st = s.get("st") or ((RS.state(cx.save, w, cx.now_min) or {}).get("st"))
    return RS.table()["states"][st]["th"] if st else ""


def _worn_set(cx, w, v):
    from . import intim as IN
    b = IN.body(cx.save.db, w)
    old = b.get("worn")
    b["worn"], b["worn_at"] = max(0, min(100, int(num(v)))), int(cx.now_min)
    IN.save_body(cx.save.db, w, b)
    cx._c.clear()
    return old


def _body_set(cx, who, key, v, sub=None):
    from . import intim as IN
    b = IN.body(cx.save.db, who)
    if sub:
        d = dict(b.get(key) or {})
        old = d.get(sub)
        if v in (None, "", False):
            d.pop(sub, None)
        else:
            d[sub] = v
        b[key] = d
    else:
        old = b.get(key)
        b[key] = max(0, min(100, int(num(v)))) if key in BODY_NUM else v
    IN.save_body(cx.save.db, who, b)
    cx._c.pop(("body", who), None)
    return old


def _aff(cx, who, side, act):
    """BADGEFX · ความชอบท่าหนึ่งของคนนี้ (ฝ่ายให้/รับ) — ค่าที่เก็บ + พื้นที่ป้าย `like` ถือไว้ตลอดที่ติด."""
    if side not in ("give", "get"):
        return None
    from . import intim as IN
    if act not in (IN.table().get("acts") or {}):
        return None
    d = (_body(cx, who).get("aff") or {}).get(side) or {}
    v = int(d.get(act) or 0)
    try:
        from . import unlock as UL
        v = int(UL.bound(cx.save.db, who, None, f"intim.aff.{side}.{act}", v))
    except Exception:
        pass
    return Fraction(v)


def _aff_set(cx, who, side, act, v):
    """เขียนค่าความชอบลง intim.json `aff` (0-100 · 0 = ลบทิ้ง) → ค่าเดิม."""
    if side not in ("give", "get"):
        return None
    from . import intim as IN
    if act not in (IN.table().get("acts") or {}):
        return None
    b = IN.body(cx.save.db, who)
    d = dict(b.get("aff") or {})
    sd = dict(d.get(side) or {})
    old = sd.get(act)
    x = max(0, min(100, int(num(v))))
    if x:
        sd[act] = x
    else:
        sd.pop(act, None)
    if sd:
        d[side] = sd
    else:
        d.pop(side, None)
    b["aff"] = d
    IN.save_body(cx.save.db, who, b)
    cx._c.pop(("body", who), None)                  # the memoised body is stale now
    return old


def _cl_set(cx, who, v):
    """CLIMAX · an unlock/mark sets the near-finish now (never past 99 — the climax is the body's): base + minute together."""
    from . import intim as IN
    b = IN.tick(IN.body(cx.save.db, who), cx.now_min)
    old = b.get("cl")
    IN.set_cl(b, max(0, min(99, int(num(v)))), cx.now_min)
    IN.save_body(cx.save.db, who, b)
    cx._c.pop(("body", who), None)
    return old


def _pair(cx, who, to):
    from . import intim as IN
    return cx.memo(("pair", who, to), lambda: IN.pair(cx.save.db, who, to))


def _pair_set(cx, who, to, key, v):
    from . import intim as IN
    p = IN.pair(cx.save.db, who, to)
    old = p.get(key)
    p[key] = max(0, min(100, int(num(v))))
    IN.save_pair(cx.save.db, who, to, p)
    cx._c.pop(("pair", who, to), None)
    return old


def _state(cx, who):
    from . import store
    return cx.memo(("state", who), lambda: store.load(cx.save.db, "actor", who))


def _meter_rows(cx, who):
    from .bodies import rules, race_of, _known
    card = cx.save.actors.get(who) or {}
    return cx.memo(("mrows", who), lambda: rules().view(_known(race_of(card, cx.save.db))))


def _meter_keys(cx, who):
    """Every value this person's race has (the registry view) — before the first walk there is no state.json yet."""
    rows = _meter_rows(cx, who) or {}
    st = (_state(cx, who) or {}).get("values") or {}
    return sorted(set(st) | {k for k, r in rows.items() if r.get("owner", "actor") == "actor" and "derive" not in r})


def _meter_read(cx, who, vid):
    st = _state(cx, who)
    if st and vid in st["values"]:
        v = st["values"][vid]
        return v if isinstance(v, bool) else num(v)
    row = (_meter_rows(cx, who) or {}).get(vid)
    if not row or row.get("owner", "actor") != "actor" or "derive" in row:
        return None
    from .values import start_value
    return start_value(row)                                # before the first walk: where it starts


def _meter_set(cx, who, vid, v):
    from . import store
    from .values import clamp
    st = store.load(cx.save.db, "actor", who)
    if not st or vid not in st["values"]:
        return None
    row = _meter_rows(cx, who).get(vid) or {}
    old = st["values"][vid]
    st["values"][vid] = clamp(row, v) if row else (bool(v) if isinstance(old, bool) else num(v))
    store.save(cx.save.db, st)
    cx._c.pop(("state", who), None)
    return old


def _speech_play_fp(db, who):
    return Path(db) / "Actors" / who / "speech_play.json"


def speech_play(db, who) -> dict:
    """The play layer of how someone talks (UNLK 9 · the `call` label · an unlock's `set speech.call.<to>`): {call: {to:
    word}, alt: {to: word}} — over the author's card, kept in the snapshot (undo/reset), never in speech.json."""
    return _read(_speech_play_fp(db, who), {}) or {}


def _call_set(cx, who, to, v):
    d = speech_play(cx.save.db, who)
    call = dict(d.get("call") or {})
    old = call.get(to)
    if v in (None, ""):
        call.pop(to, None)
    else:
        call[to] = str(v)
    _write(_speech_play_fp(cx.save.db, who), dict(d, call=call))
    return old


def _call_read(cx, who, to):
    from . import speech as SP
    return SP.call_word(cx.save, who, to) or None


def _items(cx, who, kind):
    from . import items as IT
    led = cx.memo(("ledger",), lambda: IT.ledger_for(cx.save, cx.now_min, cx.turn))
    return Fraction(led.count(who, kind))


def _item_keys(cx, who):
    from . import items as IT
    led = cx.memo(("ledger",), lambda: IT.ledger_for(cx.save, cx.now_min, cx.turn))
    return sorted({r["k"] for r in led.box(who)["rows"] if r.get("k")})


def _skill(cx, who, sid):
    from . import skills as SK
    e = (cx.memo(("skills", who), lambda: SK.load(cx.save.db, who))["skills"] or {}).get(sid)
    if not e or e.get("lvl") is None:
        return None
    from . import unlock as UL                           # UNLK3 · an unlock holds the level inside its floor/cap
    return UL.held(UL.mods(cx.save.db, who, None, f"skill.{sid}"), num(e["lvl"]))


def _skill_set(cx, who, sid, v):
    """UNLK3 · an unlock's push/set on a skill level (the person's own sheet · the peak follows) → the old level."""
    from . import skills as SK
    sh = SK.load(cx.save.db, who)
    e = (sh["skills"] or {}).get(sid)
    if not e:
        raise KeyError(f"skill {sid}: this person does not have it")
    old = int(e.get("lvl") or 0)
    e["lvl"] = max(0, min(100, int(round(num(v)))))
    e["peak"] = max(int(e.get("peak") or 0), e["lvl"])
    SK.save(cx.save.db, who, sh)
    cx._c.clear()
    return Fraction(old)


def _base(cx, who):
    from . import skills as SK
    from .bodies import race_of
    return cx.memo(("base", who), lambda: SK.base_stats(cx.save.db, who, race_of(cx.save.actors.get(who) or {}, cx.save.db)))


def _persona(cx, who):
    from . import persona as PS
    from .bodies import race_of
    if not PS.has(cx.save.db, who):
        return None
    return cx.memo(("persona", who), lambda: PS.load(cx.save.db, who, race_of(cx.save.actors.get(who) or {}, cx.save.db)))


def _emo(cx, who, eid):
    from . import emo as EMO
    lv = dict(cx.memo(("emo", who), lambda: EMO.now(cx.save.db, who, cx.now_min, cx.save.actors.get(who))))
    return Fraction(lv.get(eid, 0))


def _emo_set(cx, who, eid, v):
    """UNLK3 · an unlock's push/set on one feeling (0-3) — held from now like a cast line → the old level."""
    from . import emo as EMO
    from .scene import read as _r, write as _w
    old = _emo(cx, who, eid)
    lv = max(0, min(3, int(round(num(v)))))
    held = [h for h in ((_r(EMO._fp(cx.save.db, who), {}) or {}).get("held") or []) if h.get("id") != eid]
    if lv:
        held.append({"id": eid, "lvl": lv, "t_min": int(cx.now_min)})
    _w(EMO._fp(cx.save.db, who), {"held": held[:int(EMO.table()["max_held"])]})
    cx._c.clear()
    return old


def _alive(cx, who):
    from . import lifecycle as LC
    return who in cx.save.actors and (who == PC or not LC.is_dead(cx.save.db, who))


def _with(cx, who, to):
    return bool(to) and _alive(cx, who) and _alive(cx, to) and cx.save.where(who) == cx.save.where(to)


# 10-18 WARDROBE · where/when a person is, as a look (or a mark, an unlock) can ask it
def _home_of(cx, who):
    if who == PC:
        from .skipper import base_of
        return base_of(cx.save)
    from .unlock import latest
    e = latest(cx.save.db, who, "home")                # UNLK2 U3 · moved in by an unlock
    return e["place"] if e else (cx.save.actors.get(who) or {}).get("home") or ""


def _chain(cx, who):
    from . import atlas
    here = cx.save.where(who)
    return cx.memo(("chain", who), lambda: atlas.chain(cx.save, here) if here else [])


def _at_home(cx, who):
    h = _home_of(cx, who)
    return None if not h or not cx.save.where(who) else h in _chain(cx, who)


def _outdoor(cx, who):
    from . import atlas
    here = cx.save.where(who)
    return None if not here else (atlas.inherit(cx.save, here, "env") or {}).get("outdoor") is True


def season_words(cx) -> list:
    from . import climate
    return [x["name"] for x in climate.seasons(cx.save.db)]


DOING = ("work", "sleep", "eat", "leisure", "home")


def _season(cx):
    from . import climate
    return cx.memo(("season",), lambda: (climate.now(cx.save.db, cx.day) or {}).get("season") or None)


def _doing(cx, who):
    from . import routine as R
    s = R.due_of(cx.save, who, cx.now_min) if who != PC else None   # STABLE 3 · a late / running slot counts
    if s and s[0] == "duty":                             # UNLK2 U2 · a duty an unlock gave reads as its name
        du = R.duty_at(cx.save, who, cx.now_min)
        return du["name"] if du else "duty"
    if s and s[1] and (s[1] in cx.save.places or str(s[1]).startswith("with:")):
        return {"bed": "sleep", "meal": "eat"}.get(s[0], s[0])   # an unlock's slot at a named place: the act
    return (s[1] or s[0]) if s else None


def doing_words(cx) -> list:
    from . import unlock as UL
    out = list(DOING)
    for a in UL.owners(cx.save.db):
        for d in UL.defs(cx.save.db, a).values():
            for e in d.get("then") or []:
                for sl in (e.get("slots") or []) if isinstance(e, dict) and e.get("kind") == "routine" else []:
                    nm = str((sl.get("duty") or {}).get("name") or "")
                    if nm and nm not in out:
                        out.append(nm)
    return out


def _look(cx, who):
    from . import dress as DR
    d = DR.load(cx.save.db, who)
    return d.get("look") or ("(นอกตู้)" if d.get("wear") else "")


def _faction_keys(cx, who):
    from . import factions as FA
    return sorted(FA.all_(cx.save.db))


def _plot_state(cx, bid):
    from . import plot as PL
    if not PL.has_plot(cx.save.db):
        return None
    return PL.state_of(cx.memo(("plot",), lambda: PL.load_state(cx.save.db)), bid)


def _plot_keys(cx, who):
    from . import plot as PL
    return sorted(PL.load_beats(cx.save.db)) if PL.has_plot(cx.save.db) else []


def _unlock_on(cx, who, uid):
    from . import unlock as UL
    rec = (UL.state(cx.save.db, who).get("u") or {}).get(uid)
    if uid not in UL.defs(cx.save.db, who):
        return None
    return bool(rec and rec.get("on"))


def _count(cx, who, to, ev):
    from . import tally as TL
    sim = getattr(cx, "sim_counts", None)                 # LOOPWING LW2 · condsim plays "after N times of X" from zero
    if sim is not None and (ev in sim or ev.split(".")[0] == "sex"):
        return Fraction(int(sim.get(ev) or 0))
    return Fraction(TL.count(cx.save.db, who, ev, to=to))


def _heft(cx, who):
    from . import heft as HF
    w = HF.weight_kg(cx.save, who)
    return Fraction(w) if w is not None else None


def _age(cx, who):
    from .lifecycle import age_of
    a = age_of(cx.save.actors.get(who) or {}, cx.now_min)
    return Fraction(int(a)) if a is not None else None


def _now(cx, who, key):
    """MARK · this turn's own events (marks.now_events) — None outside a turn (a condition on them waits)."""
    ne = getattr(cx, "now_ev", None)
    if ne is None:
        return None
    s = ne.get(who) or {}
    if key in ("ev", "acts", "give", "get", "used", "got", "with"):
        return set(s.get(key) or ())
    v = s.get(key)
    if key in ("chain", "watchers"):
        return Fraction(int(v or 0))
    if key == "partners":
        return Fraction(len(s.get("with") or ()))
    if key in ("peak", "done_to", "inside", "lead"):
        return bool(v)
    return str(v or "")


def _now_in(cx, who, key, x):
    """ACTS · one member of a this-turn set (now.give.hand · now.got.mouth · now.with.pc) — None outside a turn."""
    e = _now(cx, who, key)
    return None if e is None else x in e


def _act_keys(cx, w):
    return list(__import__("web.v2.intim", fromlist=["x"]).acts())


def _part_keys(cx, w):
    return list(__import__("web.v2.intim", fromlist=["x"]).act_parts())


def _group_note():
    gs = list(dict.fromkeys(str(v.get("group") or "") for v in __import__("web.v2.intim", fromlist=["x"]).acts().values()))
    return " ".join(g for g in gs if g) + " · '' = none"


def _intim_tables():
    from . import intim as IN
    t = IN.table()
    return t


def _rel_axes():
    from . import rel as REL
    return REL.AXES


def _lewd():
    from . import lewd as LEWD
    return LEWD


# UNLK2 U1 10-20 · the day as the world says it (weekday · day kind · part of day · date) and who is around
# (เจ้านาย: "ปลดล็อคต้องสามารถนำเงื่อนไขมาตั้งได้หลายแบบเช่น วัน เวลา สถานที่ อื่นๆ ที่พอจะทำได้")
def _date(cx):
    from . import worldcal as WC
    return cx.memo(("date",), lambda: WC.date_of(cx.save.db, cx.day))


def week_words(cx) -> list:
    from .routine import calendar
    w = calendar(cx.save.db).get("week") or []
    return list(w) if len(w) == 7 else []


def month_words(cx) -> list:
    from .routine import calendar
    return [m.get("name") for m in calendar(cx.save.db).get("months") or [] if m.get("name")]


def _dayparts(cx) -> list:
    import json
    from .routine import calendar
    own = calendar(cx.save.db).get("dayparts")
    if own:
        return own
    return json.loads((Path(__file__).resolve().parent / "data" / "world" / "dayparts.json").read_text(encoding="utf-8"))["parts"]


def part_words(cx) -> list:
    return [p[0] for p in _dayparts(cx)]


def _part(cx):
    h = cx.now_min % 1440 / 60
    parts = sorted(_dayparts(cx), key=lambda p: float(p[1]))
    got = parts[-1][0]                                   # before the first start = the last part (it runs past midnight)
    for name, start in parts:
        if h >= float(start):
            got = name
    return got


def daykind_words(cx) -> list:
    from . import jobs as J
    from .routine import calendar
    kinds = {k for p in (J.table().get("patterns") or {}).values() if isinstance(p, dict) for k in p if k not in ("week", "same_as", "night_weeks")}
    kinds |= {s.get("kind") for s in calendar(cx.save.db).get("special") or [] if s.get("kind")}
    return sorted(kinds)


def _daykind(cx, who):
    from . import routine as R
    if who == PC:
        return None
    r = R.load(cx.save, who, cx.day)
    return R.day_kind(cx.save, r, cx.day) if r else None


def _around(cx, who) -> list:
    """Everyone else alive in the same place (the PC too) — asleep or awake: they are there.
    PLANSHORT · `cx.here_sim` = the scene a simulator is playing (condsim): the same room, not the save's own now."""
    sim = getattr(cx, "here_sim", None)
    if sim is not None:
        return [a for a in sim if a != who]
    here = cx.save.where(who)
    if not here:
        return []
    ppl = [a for a in [PC] + list(cx.save.npcs()) if a != who and cx.save.where(a) == here and _alive(cx, a)]
    return ppl


def _asleep(cx, who):
    from . import store, brain as B
    return B.is_asleep((store.load(cx.save.db, "actor", who) or {}).get("values"))


# ── PLANSHORT P5 · the intimate scene (scene.json · last_act_at / last_act_with on Actors/<id>/intim.json) ────────────
_SCENE_WIN = {}


def _scene_window() -> int:
    if "min" not in _SCENE_WIN:
        try:
            import json
            p = Path(__file__).resolve().parent / "data" / "npc" / "scene.json"
            _SCENE_WIN["min"] = int(json.loads(p.read_text(encoding="utf-8")).get("intimate_min") or 15)
        except Exception:
            _SCENE_WIN["min"] = 15
    return _SCENE_WIN["min"]


def _scene_body(cx, w):
    from . import intim as IN
    return cx.memo(("scene", w), lambda: (IN.body(cx.save.db, w) or {}))


def _scene_since(cx, w):
    if getattr(cx, "scene_sim", False):
        return Fraction(0)
    at = (_scene_body(cx, w) or {}).get("last_act_at")
    return None if at is None else Fraction(max(0, int(cx.now_min) - int(at)))


def _scene_int(cx, w):
    """PLANSHORT P5 · a scene is open: their last intimate act was within the window (or the sim is playing one)."""
    if getattr(cx, "scene_sim", False):
        return True
    s = _scene_since(cx, w)
    return None if s is None else s <= _scene_window()


def _scene_with(cx, w, x):
    if getattr(cx, "scene_sim", False):
        return True if x and x != w else False
    bd = _scene_body(cx, w) or {}
    s = _scene_since(cx, w)
    if s is None or not x or x == w:
        return False if x == w else None
    return s <= _scene_window() and str(bd.get("last_act_with") or "") == str(x)


def _stranger_here(cx, who):
    from . import rel as REL
    for a in _around(cx, who):                           # known = a bond either way (the PC's own side is often unkept)
        if not any(r and r["axes"].get("bond", 0) > 0 for r in (REL.now(cx.save.db, who, a, cx.day),
                                                              REL.now(cx.save.db, a, who, cx.day))):
            return True
    return False


def _room_can(cx, who):
    here = cx.save.where(who)
    return None if not here else set((cx.save.places.get(here) or {}).get("can") or [])


def _can_keys(cx, who):
    return sorted({t for p in cx.save.places.values() for t in (p or {}).get("can") or []})



# ── the registry ────────────────────────────────────────────────────────────────────────────────────
def _P(pat, th, en, type_, per, read, *, adult=False, effects=(), keys=None, write=None, push=None, rng=(0, 100), note="",
       open_keys=False, words=None):
    """words(cx) → the only words a `word` value can be ([] = not known · None = any) — 10-18 WARDROBE: the Wingman wrote
    season "หน้าร้อน" where the world says "ฤดูร้อน", and the look never came on again; a condition naming a word the value
    can never hold is refused at the check (cond.errors)."""
    return {"pat": pat, "th": th, "en": en, "type": type_, "per": per, "read": read, "adult": adult,
            "effects": tuple(effects), "keys": keys, "write": write, "push": push, "range": rng, "note": note,
            "open_keys": open_keys, "words": words}


def _chain_min() -> int:
    """MKUL MK1b · the climax-run window (intimacy.json chain.within_min) — read, never written into a label by hand."""
    try:
        import json as _json
        return int(_json.loads((Path(__file__).resolve().parent / "data" / "npc" / "intimacy.json").read_text(encoding="utf-8"))
                   ["chain"]["within_min"])
    except Exception:
        return 60


CHAIN_MIN = _chain_min()


# ── MKUL MK3 · values a mark / an unlock may now turn ───────────────────────────────────────────────────────────────
def _persona_list(cx, who, key):
    from . import persona as P
    return cx.memo(("persona", who), lambda: P.load(cx.save.db, who)).get(key) or []


def _signature(cx, who):
    from . import looks as LK
    return list(LK.view(cx.save.db, who).get("signature") or [])


def _trait_words(cx):
    from . import persona as P
    return sorted(P.traits(cx.save.db if cx is not None else None))


def _line_words(cx):
    from . import persona as P
    return sorted(P.table()["lines"]["ids"])


def _rel_open_set(cx, who, to, v):
    """MKUL MK3b · an open grudge closed (forgiven) or opened by an unlock — the pair record, as rel.py keeps it."""
    from . import rel as R
    rec = R.load(cx.save.db, who, to)
    old = bool(rec.get("open"))
    rec["open"] = bool(v)
    R.save(cx.save.db, who, to, rec)
    cx._c.clear()
    return old


def _brain_act(cx, who, act):
    from . import unlock as UL
    return UL.mods(cx.save.db, who, None, f"brain.act.{act}")["up"]


def _brain_acts(cx, who=None):
    from .brain import table as BT
    return [a["id"] for a in BT()["actions"]]


# what changes a value that no effect turns by name — an unlock's life effect (UNLK2): the registry says so, so the
# Wingman never calls them "read only" (MKUL MK3e: the talker told the author a toy could not be had — give exists)
VIA = {"where": ("home", "routine"), "at.home": ("home",), "within.{pid}": ("home", "routine"), "doing": ("routine", "job"),
       "faction": ("faction",), "items.{kind}": ("give", "take"), "dress.look": ("wear",), "unlock.{uid}": ("unlock", "lock"),
       "mark.{mid}": ("mark_on", "mark_off"), "mark.{mid}.off": ("mark_on", "mark_off")}


def words_of(path: str, cx=None) -> list:
    """The only words a word/list value can hold ([] = any / not known)."""
    p = info(path)
    if not p or not p.get("words"):
        return []
    try:
        return list(p["words"](cx) or [])
    except Exception:
        return []
BODY_NUM = ("ar", "shame", "corrupt", "exp", "broken")
PAIR_NUM = ("submit", "desire", "stage")
MODDED = {"rel": set(), "intim": {"shame", "corrupt", "submit", "desire"}}   # what speed/floor/cap may turn (L5 hooks)

PROVIDERS = [
    # 5C relationships — how `who` feels toward `to`
    _P("rel.{axis}", "ความสัมพันธ์", "relation axis", "number", "pair",
       lambda cx, w, t, k: _rel_axis(cx, w, t, k["axis"]),
       effects=("speed", "floor", "cap", "push", "set"), keys=lambda cx, w: list(_rel_axes()),
       write=lambda cx, w, t, k, v: _rel_set(cx, w, t, k["axis"], v),
       push=lambda cx, w, t, k, n: _rel_set(cx, w, t, k["axis"], (_rel_axis(cx, w, t, k["axis"]) or 0) + num(n)),
       note="bond trust fear like resent respect · 0-100"),
    _P("rel.label", "ป้ายความสัมพันธ์", "relation label", "word", "pair",
       lambda cx, w, t, k: ((_rel(cx, w, t) or {}).get("label") or "") if _rel(cx, w, t) else None,
       effects=("set",), write=lambda cx, w, t, k, v: _rel_label_set(cx, w, t, v),
       note="any word (ครอบครัว · เพื่อน · หลงรัก …)"),
    _P("rel.heart", "สถานะหัวใจ", "heart status", "word", "pair",
       lambda cx, w, t, k: _rel_heart(cx, w, t),
       effects=("set",), write=lambda cx, w, t, k, v: _rel_heart_set(cx, w, t, v),
       note="กำลังดูใจ · คนรัก · คู่หมั้น · คู่ครอง · คู่ขา · ชู้รัก · แฟนเก่า · อดีตคู่ครอง (data/npc/hearts.json · โลกเพิ่มได้) · '' = ไม่มี"),
    _P("rel.known", "รู้จักกันแล้ว", "they know each other", "bool", "pair",
       lambda cx, w, t, k: bool(_rel(cx, w, t)) and _rel(cx, w, t)["axes"]["bond"] > 0),
    _P("rel.open", "ต้นเหตุแค้นยังค้าง", "an open grudge", "bool", "pair",
       lambda cx, w, t, k: bool((_rel(cx, w, t) or {}).get("open")), effects=("set",),
       write=lambda cx, w, t, k, v: _rel_open_set(cx, w, t, v),       # MKUL MK3b · set false = forgiven (resent then cools)
       note="set false = the grudge is let go (resent cools by itself again) · true = it stays open"),
    # 5F the adult layer (mature + both adults, else None)
    _P("intim.{k}", "ชั้นผู้ใหญ่ (ร่างกาย)", "adult layer (body)", "number", "self",
       lambda cx, w, t, k: Fraction(int(_body(cx, w).get(k["k"]) or 0)) if k["k"] in BODY_NUM else None, adult=True,
       effects=("speed", "floor", "cap", "push", "set"), keys=lambda cx, w: list(BODY_NUM),
       write=lambda cx, w, t, k, v: _body_set(cx, w, k["k"], v),
       push=lambda cx, w, t, k, n: _body_set(cx, w, k["k"], int(_body(cx, w).get(k["k"]) or 0) + num(n)),
       note="ar shame corrupt exp broken · ar = the WANT only (CLIMAX 10-24: it never takes anyone to a climax — that is intim.cl) · "
            "speed: ar (up = rises · down = cools) shame corrupt exp · floor/cap: all five (UNLK3) · "
            "exp grows with GAME TIME in acts (1 per sensitivity.exp_min minutes, 10-18 EXPMIN — not per turn) + exp_per_peak "
            "per climax · the history is the author's (set it)"),
    # CLIMAX 10-24 · the near-finish meter (cl) — apart from the want (ar): it climbs only while an act touches the body
    _P("intim.cl", "ใกล้เสร็จ", "near-finish meter", "number", "self",
       lambda cx, w, t, k: Fraction(int(_body(cx, w).get("cl") or 0)), adult=True,
       effects=("push", "set", "speed"),                 # WANT W7 · speed = finishes faster (×2) / lasts longer (×0.5) · NPCs
       write=lambda cx, w, t, k, v: _cl_set(cx, w, v),
       push=lambda cx, w, t, k, n: _cl_set(cx, w, int(_body(cx, w).get("cl") or 0) + int(num(n))),
       note="0-100 · climbs only in an act that touches the body (data climax.rates · per game minute × the want ar) · 80 = "
            "the edge (one warning turn first) · 100 = the climax (the machine's) → back to 0 · fades by half every 10 "
            "minutes off the act · a giver climbs at give_x of the act (a hand 0.1 · a mouth 0.25 · breasts 0.4 · thighs 0.5) · "
            "set/push never past 99 (the climax is the body's)"),
    # PEEK P1h · their own hand going on now (armed on the label turn counts) · the minutes left
    _P("intim.solo", "กำลังช่วยตัวเอง", "pleasuring themselves now", "bool", "self",
       lambda cx, w, t, k: bool(__import__("web.v2.intim", fromlist=["x"]).solo_view(cx.save.db, w, cx.now_min)), adult=True, rng=None,
       note="true from the label turn (on the way to the room) until the clock lands the climax or someone interrupts (PEEK)"),
    _P("intim.solo_left", "ช่วยตัวเองอีกกี่นาทีเสร็จ", "minutes until their own hand finishes", "number", "self",
       lambda cx, w, t, k: (lambda v: Fraction(int(v["left"])) if v else None)(
           __import__("web.v2.intim", fromlist=["x"]).solo_view(cx.save.db, w, cx.now_min)), adult=True, rng=(0, 120),
       note="none when not at it · armed (just got there) = the whole length"),
    # UNLK3 · the rest window after a climax (minutes · card refractory_min or the table) — an unlock may shorten/hold it
    _P("intim.refractory", "พักฟื้นหลังเสร็จ (นาที)", "rest window after a climax (minutes)", "number", "self",
       lambda cx, w, t, k: Fraction(__import__("web.v2.intim", fromlist=["x"]).urefr(cx.save.db, w, __import__(
           "web.v2.intim", fromlist=["x"]).refractory_len(cx.save.actors.get(w), w == PC, __import__("web.v2.intim", fromlist=["x"]).body(cx.save.db, w)))), adult=True,
       effects=("speed", "floor", "cap"), rng=None,
       note="speed x = the window ÷ x (×2 = half as long) · floor/cap in minutes · the card's own number stays the author's"),
    _P("intim.pair.{k}", "ชั้นผู้ใหญ่ (ต่ออีกฝ่าย)", "adult layer (toward)", "number", "pair",
       lambda cx, w, t, k: Fraction(int(_pair(cx, w, t).get(k["k"]) or 0)) if k["k"] in PAIR_NUM else None, adult=True,
       effects=("speed", "floor", "cap", "push", "set"), keys=lambda cx, w: list(PAIR_NUM),
       write=lambda cx, w, t, k, v: _pair_set(cx, w, t, k["k"], v),
       push=lambda cx, w, t, k, n: _pair_set(cx, w, t, k["k"], int(_pair(cx, w, t).get(k["k"]) or 0) + num(n)),
       note="submit desire stage(0-4) · speed/floor/cap: submit desire"),
    _P("intim.consent", "ท่าทียินยอม", "consent stance", "word", "pair",
       lambda cx, w, t, k: __import__("web.v2.intim", fromlist=["x"]).compliance(cx.save.db, w, t, cx.day), adult=True),
    # MKUL MK3b · the body card's other switches — stored values with no clock of their own: set through the body record
    _P("intim.contra", "คุมกำเนิดอยู่", "on contraception", "bool", "self",
       lambda cx, w, t, k: bool(_body(cx, w).get("contra")), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "contra", bool(v)), note="true = no pregnancy"),
    _P("intim.sti", "มีโรคติดต่อทางเพศ", "carries an STI", "bool", "self",
       lambda cx, w, t, k: bool(_body(cx, w).get("sti")), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "sti", bool(v))),
    _P("intim.pent", "ความอัดอั้นต่อวัน (คำ)", "pent-up per day (word)", "word", "self",
       lambda cx, w, t, k: str(_body(cx, w).get("pent") or "ไม่มี"), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "pent", str(v)),
       words=lambda cx: list(_intim_tables()["pent"]["words"]), note="ไม่มี ต่ำ ปกติ สูง สูงมาก"),
    # DEPTH2 12-07 · the size this body is used to, per way in (rank 0-4 of intimacy.json size.rank) — the author's
    _P("intim.known_size.{kind}", "ขนาดที่เคยชิน", "size used to", "number", "self",
       lambda cx, w, t, k: (_body(cx, w).get("known_size") or {}).get(k["kind"]), adult=True, effects=("set",),
       keys=lambda cx, w: ["vagina", "anus", "mouth"],
       write=lambda cx, w, t, k, v: _body_set(cx, w, "known_size", v, sub=k["kind"]), rng=(0, 4),
       note="0 เล็ก · 1 ปกติ · 2 ใหญ่ · 3 ใหญ่มาก · 4 ผิดปกติ"),
    _P("intim.pace.{key}", "จังหวะ", "pace word", "word", "self",
       lambda cx, w, t, k: ((_body(cx, w).get("pace") or {}).get(k["key"]) or "ปกติ"), adult=True, effects=("set",),
       keys=lambda cx, w: list(_intim_tables()["pace"]["keys"]),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "pace", v, sub=k["key"]),
       note="ช้ามาก ช้า ปกติ เร็ว เร็วมาก"),
    # 10-25 RESTRAIN · how well they hold back (restraint.py · data/npc/restraint.json) — the author's words (Wingman /ใกล้ชิด),
    # the number the machine reads, the state toward whom they want now, the style when the other says no, loyalty (NTR)
    _P("intim.restraint", "ความยับยั้งชั่งใจ", "self-restraint", "number", "self",
       lambda cx, w, t, k: Fraction(_rs().base(cx.save, w)) if w != PC else None, adult=True,
       effects=("floor", "cap", "push", "set"),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "restraint_n", max(0, min(100, int(num(v))))),
       push=lambda cx, w, t, k, n: _body_set(cx, w, "restraint_adj", int(_body(cx, w).get("restraint_adj") or 0) + int(num(n))),
       note="0-100 · the card's word (ต่ำมาก 20 ต่ำ 40 ปกติ 60 สูง 80 สูงมาก 95) or 40 + consc×0.4 · corrupt ≥ 60 −10 · each "
            "rung of a broken mind −10 · set = a number over the word · push = added on top · floor/cap while an unlock is on · "
            "the PC has none (the player's)"),
    # WANT W1 (10-25) · the sexes they are drawn to (a card word) · whether they are drawn to that person · how much they want them
    _P("intim.attract", "สนใจเพศ (คำที่ตั้ง)", "drawn to (the set word)", "word", "self",
       lambda cx, w, t, k: (_body(cx, w).get("attract") or ""), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "attract", v or None),
       words=lambda cx: list(__import__("web.v2.want", fromlist=["x"]).table()["attract"]["words"]) + [""],
       note="ชาย หญิง ทั้งสอง ไม่สนใจ · '' = not said (the table guesses: the other sex 1, the same sex a small weight)"),
    _P("intim.attracted", "สนใจเพศของอีกฝ่าย", "drawn to their sex", "bool", "pair",
       lambda cx, w, t, k: __import__("web.v2.want", fromlist=["x"]).attracted(cx.save, w, t) if t else None, adult=True, rng=None,
       note="from intim.attract · not set = guessed (the same sex counts only as a small weight, still true)"),
    _P("intim.want", "อยากได้คนนี้ (คะแนน)", "how much they want them", "number", "pair",
       lambda cx, w, t, k: Fraction(__import__("web.v2.want", fromlist=["x"]).score(cx.save, w, t, cx.now_min)) if t else None,
       adult=True, rng=None, note="want.score · 0 = no (not adults · not their sex · the author said never) · base + desire + the author's `to`"),
    _P("intim.restraint_word", "ความยับยั้งชั่งใจ (คำที่ตั้ง)", "self-restraint (the set word)", "word", "self",
       lambda cx, w, t, k: (_body(cx, w).get("restraint") or "") if w != PC else None, adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "restraint", v or None),
       words=lambda cx: _rs().words() + [""], note="ต่ำมาก ต่ำ ปกติ สูง สูงมาก · '' = derived from consc"),
    _P("intim.restraint_state", "ความยับยั้งตอนนี้", "restraint state now", "word", "self",
       lambda cx, w, t, k: _rs_state(cx, w), adult=True,
       words=lambda cx: [r["th"] for r in _rs().table()["states"].values()],
       note="ยั้งได้ · สั่นคลอน · หลุด (หลุด = they make the move toward the one they want · held until they come or the want "
            "falls under 55) · '' = nobody here to want"),
    _P("intim.style", "แนวเมื่อถูกปฏิเสธ", "what they do when refused", "word", "pair",
       lambda cx, w, t, k: _rs().style(cx.save, w, t, cx.now_min)["style"] if w != PC and t else None, adult=True,
       effects=("set",), write=lambda cx, w, t, k, v: _body_set(cx, w, "refusal", v or None),
       words=lambda cx: _rs().style_words() + [""],
       note="ถอย ตื๊อ ใช้อำนาจ ฉวยโอกาส ใช้กำลัง — toward `to`, after what softens it this turn (a witness · the law · they "
            "resisted · love) · set = the author's word on the card (all targets · '' = derived · ใช้กำลัง only ever from the author)"),
    _P("intim.loyal", "ความซื่อสัตย์ต่อคู่ (ยับยั้งเพิ่มต่อคนนอก)", "loyalty to the partner (restraint vs a third)", "number", "pair",
       lambda cx, w, t, k: Fraction(_rs().loyal(cx.save, w, t, cx.now_min)) if w != PC and t else None, adult=True,
       note="the card's word (มั่นคงมาก 40 มั่นคง 25 ปกติ 15 หวั่นไหวง่าย 5 ไม่สนใจ 0) × bond to the partner / 100 − worn · 0 "
            "toward the partner / with no partner"),
    _P("intim.loyal_word", "ความซื่อสัตย์ (คำที่ตั้ง)", "loyalty (the set word)", "word", "self",
       lambda cx, w, t, k: (_body(cx, w).get("loyal") or "") if w != PC else None, adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "loyal", v or None),
       words=lambda cx: _rs().loyal_words() + [""]),
    _P("intim.worn", "ความซื่อสัตย์ที่สึก", "loyalty worn down", "number", "self",
       lambda cx, w, t, k: Fraction(_rs().worn(cx.save, w, cx.now_min)) if w != PC else None, adult=True,
       effects=("push", "set"),
       write=lambda cx, w, t, k, v: _worn_set(cx, w, v),
       push=lambda cx, w, t, k, n: _worn_set(cx, w, _rs().worn(cx.save, w, cx.now_min) + int(num(n))),
       note="+10 each time with someone not their partner · mends 2 a week · count.cheat (to = the third person) counts the times"),
    _P("intim.partner", "คู่ (ที่ความซื่อสัตย์ผูกไว้)", "partner (whom loyalty is to)", "word", "self",
       lambda cx, w, t, k: (_rs().partner_of(cx.save, w, cx.day) or "") if w != PC else None, adult=True,
       note="an id: a heart คนรัก/คู่หมั้น/คู่ครอง, or the ladder ≥ kiss with bond ≥ 61 · '' = nobody"),
    # 10-18 SNEAK · the chance an NPC comes to the PC asleep: the author's word (Wingman /ใกล้ชิด · an unlock may set it)
    # and the % the machine rolls (the word or the person's own values, × the flexible gates — data/npc/sneak.json)
    _P("intim.sneak", "โอกาสลักหลับ (คำที่ตั้ง)", "sneak-in chance (the set word)", "word", "self",
       lambda cx, w, t, k: (_body(cx, w).get("sneak") or ""), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "sneak", v or None),
       note="ไม่มีวัน น้อย ปานกลาง บ่อย ทุกครั้งที่ทำได้ · '' = the machine derives it from the person (desire toward the PC · "
            "corrupt · shame · like/bond · persona agree/consc · likes dominating/risk_seen/voyeur · pent) · then × each gate row "
            "that holds (sneak.json gates) · one roll per PC sleep (night · nap · faint) · the player is asked watch/skip"),
    _P("sneak.pct", "โอกาสลักหลับ (%)", "sneak-in chance %", "number", "self",
       lambda cx, w, t, k: Fraction(cx.memo(("sneak", w), lambda: __import__("web.v2.sneak", fromlist=["x"]).chance(cx.save, w, cx.now_min))["pct"]),
       adult=True, effects=("speed", "floor", "cap"),
       note="what the machine rolls when the PC sleeps (0-90) · an unlock: speed ×x · floor n · cap n (UNLK3)"),
    # 10-19 LEWD · lewd things on their own when they think nobody sees (lewd.py · data/npc/lewd.json): the author's word
    # and bold (Wingman /ลามก · an unlock may set them) · the % the machine rolls each game hour (an unlock may speed/floor/cap
    # it — ลามกในบ้าน ×2) · seeking (a hit: until a release) · the things they took for real
    _P("lewd.word", "โอกาสทำเรื่องลามก (คำที่ตั้ง)", "lewd-act chance (the set word)", "word", "self",
       lambda cx, w, t, k: (_lewd().cfg(cx.save.db, w).get("word") or ""), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _lewd().set_cfg(cx.save.db, w, "word", v or None),
       words=lambda cx: _lewd().words() + [""],
       note="ไม่มีวัน น้อย ปานกลาง บ่อย ทุกครั้งที่ทำได้ (% per game hour: lewd.json words) · '' = derived from the person "
            "(corrupt · ar · shame · consc · likes voyeur/scent_touch/risk_seen · pent) × gates · ABOVE ALL: the urge row "
            "(intim.ar ≥ 70 → 100) — a hit = they seek until they release"),
    _P("lewd.bold", "ทำเรื่องลามกต่อหน้าคนได้", "does lewd things in front of others", "bool", "self",
       lambda cx, w, t, k: bool(_lewd().cfg(cx.save.db, w).get("bold")), adult=True, effects=("set",),
       write=lambda cx, w, t, k, v: _lewd().set_cfg(cx.save.db, w, "bold", True if v else None),
       note="off = only when nobody awake sees (or the covert acts) · on = every act, anyone watching"),
    _P("lewd.pct", "โอกาสทำเรื่องลามก (% ต่อชั่วโมง)", "lewd-act chance % per game hour", "number", "self",
       lambda cx, w, t, k: Fraction(cx.memo(("lewd", w), lambda: _lewd().chance(cx.save, w, cx.now_min))["pct"]),
       adult=True, effects=("speed", "floor", "cap"),
       note="what the machine rolls each game hour · an unlock: speed ×x · floor n · cap n (while on)"),
    _P("lewd.seeking", "กำลังหาทางปลดปล่อย", "seeking a release", "bool", "self",
       lambda cx, w, t, k: bool(_lewd().seeking(cx.save, w)), adult=True,
       note="a roll hit (or the urge) and no release yet — every hour they do what they can, or slip off somewhere private"),
    _P("lewd.taken", "ของคนอื่นที่แอบเก็บไว้ (ชิ้น)", "others' things they took (pieces)", "number", "pair",
       lambda cx, w, t, k: Fraction(len(_lewd().holding(_lewd().state(cx.save.db, w), t))), adult=True, rng=None,
       note="to optional (* = from anyone) · taken for real: the owner cannot wear it until it is found"),
    _P("intim.likes.{trig}", "ขึ้นเมื่อ (ตัวกระตุ้น)", "turned on by", "word", "self",
       lambda cx, w, t, k: ((_body(cx, w).get("likes") or {}).get(k["trig"]) or ""), adult=True, effects=("set",),
       keys=lambda cx, w: list(_intim_tables()["triggers"]["list"]),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "likes", v, sub=k["trig"]),
       note="ชอบ · ชอบมาก · '' = ไม่มี (ตัวกระตุ้นแฝงที่ตื่น)"),
    _P("intim.offs.{trig}", "ดับเมื่อ", "turned off by", "bool", "self",
       lambda cx, w, t, k: k["trig"] in (_body(cx, w).get("offs") or {}), adult=True, effects=("set",),
       keys=lambda cx, w: list(_intim_tables()["triggers"]["list"]),
       write=lambda cx, w, t, k, v: _body_set(cx, w, "offs", True if v else None, sub=k["trig"])),
    # BADGEFX 11-12 · ความชอบรายท่า 2 ฝั่ง (0-100) — ป้าย `like` ถือพื้นไว้ตลอดที่ติด · การเล่นโตเอง +1/เทิร์นในท่า
    _P("intim.aff.{side}.{act}", "ความชอบท่า", "favourite act", "number", "self",
       lambda cx, w, t, k: _aff(cx, w, k["side"], k["act"]), adult=True,
       effects=("set", "push", "floor", "cap"),
       write=lambda cx, w, t, k, v: _aff_set(cx, w, k["side"], k["act"], v),
       push=lambda cx, w, t, k, n: _aff_set(cx, w, k["side"], k["act"], (_aff(cx, w, k["side"], k["act"]) or 0) + num(n)),
       note="0-100 · 1-39 ชอบ ×1.5 · 40-69 ชอบมาก ×2.5 · 70-100 หมกมุ่น ×4 (อารมณ์ที่ขึ้นตอนทำท่านั้น)"),
    # the body and life meters (state.json — every value of the person's race registry)
    _P("meter.{vid*}", "ค่าร่างกาย/ชีวิต", "body/life meter", "number", "self",
       lambda cx, w, t, k: _meter_read(cx, w, k["vid"]),
       effects=("push", "set", "speed", "floor", "cap"), keys=lambda cx, w: _meter_keys(cx, w),
       write=lambda cx, w, t, k, v: _meter_set(cx, w, k["vid"], v),
       push=lambda cx, w, t, k, n: _meter_set(cx, w, k["vid"], num((_state(cx, w) or {"values": {}})["values"].get(k["vid"], 0)) + num(n)),
       note="need.* · life.* · state.* (flags) — the race's own · speed: the hourly flow and the events by direction (up = "
            "rises · down = falls) · floor/cap held every hour (UNLK3 · from the next game hour)"),
    _P("emo.{eid}", "อารมณ์ตอนนี้", "feeling now", "number", "self",
       lambda cx, w, t, k: _emo(cx, w, k["eid"]), keys=lambda cx, w: __import__("web.v2.emo", fromlist=["x"]).ids(), rng=(0, 3),
       effects=("speed", "floor", "cap", "push", "set"),
       write=lambda cx, w, t, k, v: _emo_set(cx, w, k["eid"], v),
       push=lambda cx, w, t, k, n: _emo_set(cx, w, k["eid"], _emo(cx, w, k["eid"]) + num(n)),
       note="0-3 · speed up = a rise the Auditor sets goes further · down = fades faster (×2) / slower (×0.5) · floor = always "
            "at least that (UNLK3)"),
    _P("persona.{axis}", "บุคลิก (Big Five)", "personality", "number", "self",
       lambda cx, w, t, k: (lambda p: p["axes"].get(k["axis"]) if p else None)(_persona(cx, w)),
       keys=lambda cx, w: list(__import__("web.v2.persona", fromlist=["x"]).AXES),
       effects=("speed", "floor", "cap", "push", "set"),
       write=lambda cx, w, t, k, v: __import__("web.v2.persona", fromlist=["x"]).set_axis(cx.save.db, w, k["axis"], v),
       push=lambda cx, w, t, k, n: __import__("web.v2.persona", fromlist=["x"]).set_axis(
           cx.save.db, w, k["axis"], (_persona(cx, w) or {"axes": {}})["axes"].get(k["axis"], 50) + num(n)),
       note="0-100 · speed = the slow shift big events make, by direction · only a person with a persona file (UNLK3)"),
    # MKUL MK3d · lists: an item in or out while a mark / an unlock is on (read live by persona.load · looks.view)
    _P("persona.traits", "นิสัยเด่น (รายการ)", "traits (list)", "list", "self", lambda cx, w, t, k: list(_persona_list(cx, w, "traits")),
       effects=("add", "remove"), words=_trait_words, note="the trait catalog ids (each one scales the brain's choices)"),
    _P("persona.lines", "เส้นที่ไม่ข้าม (รายการ)", "lines never crossed (list)", "list", "self",
       lambda cx, w, t, k: list(_persona_list(cx, w, "lines")), effects=("add", "remove"), words=_line_words,
       note="an act tagged with a line is cut from the menu"),
    _P("looks.signature", "จุดเด่นรูปพรรณ (รายการ)", "signature looks (list)", "list", "self",
       lambda cx, w, t, k: _signature(cx, w), effects=("add", "remove"), note="free words · the first ones are what the prose shows"),
    # MKUL MK3f · how much the brain wants an act (×x on that act's score in the menu) — "ขอบ่อยขึ้น · รุกเอง · ทำทุกครั้งที่ทำได้"
    _P("brain.act.{act}", "ความอยากเลือกทำสิ่งนี้ (ตัวคูณคะแนนในเมนูสมอง)", "brain's weight on an act", "number", "self",
       lambda cx, w, t, k: _brain_act(cx, w, k["act"]), effects=("speed",), keys=_brain_acts, rng=None,
       note="speed x on its score (x2 = chosen far more often · x0.5 = rarely) · acts: the brain's catalog"),
    _P("skill.{sid}", "ทักษะ (เลเวล)", "skill level", "number", "self",
       lambda cx, w, t, k: _skill(cx, w, k["sid"]),
       keys=lambda cx, w: sorted(cx.memo(("skills", w), lambda: __import__("web.v2.skills", fromlist=["x"]).load(cx.save.db, w))["skills"]),
       rng=(0, 100), effects=("floor", "cap", "push", "set"),
       write=lambda cx, w, t, k, v: _skill_set(cx, w, k["sid"], v),
       push=lambda cx, w, t, k, n: _skill_set(cx, w, k["sid"], (_skill(cx, w, k["sid"]) or 0) + num(n)),
       note="no speed: only the PC earns XP in play, and the PC's values are the player's (UNLK3)"),
    _P("base.{k}", "ค่าพื้นฐาน", "base value", "number", "self",
       lambda cx, w, t, k: (lambda b: num(b[k["k"]]) if k["k"] in b else None)(_base(cx, w)),
       keys=lambda cx, w: sorted(_base(cx, w)), rng=None),
    _P("age", "อายุ (ปี)", "age", "number", "self", lambda cx, w, t, k: _age(cx, w), rng=None),
    _P("heft.weight", "น้ำหนัก (กก.)", "weight kg", "number", "self", lambda cx, w, t, k: _heft(cx, w), rng=None),
    _P("alive", "มีชีวิต", "alive", "bool", "self", lambda cx, w, t, k: _alive(cx, w)),
    _P("where", "อยู่ที่ (id สถานที่)", "at (place id)", "word", "self", lambda cx, w, t, k: cx.save.where(w) or None),
    _P("with", "อยู่ที่เดียวกับ", "at the same place as", "bool", "pair", lambda cx, w, t, k: _with(cx, w, t)),
    _P("at.home", "อยู่ในบ้านตัวเอง (รวมห้องย่อย)", "at their own home (any room of it)", "bool", "self",
       lambda cx, w, t, k: _at_home(cx, w)),
    _P("within.{pid}", "อยู่ในสถานที่นี้ (รวมที่ย่อยข้างใน)", "inside this place (or anywhere within it)", "bool", "self",
       lambda cx, w, t, k: (k["pid"] in _chain(cx, w)) if cx.save.where(w) else None,
       keys=lambda cx, w: sorted(cx.save.places), note="pid = a place id on the map"),
    _P("outdoor", "อยู่กลางแจ้ง", "outdoors", "bool", "self", lambda cx, w, t, k: _outdoor(cx, w)),
    _P("doing", "กิจวัตรตอนนี้", "what their routine has them doing now", "word", "self", lambda cx, w, t, k: _doing(cx, w),
       words=doing_words, note="work · sleep · eat · leisure · home · or the name of a duty an unlock gave (an NPC with a routine; the PC reads nothing)"),
    _P("dress.look", "ชุดที่ใส่อยู่ (id ในตู้)", "the wardrobe look worn now", "word", "self", lambda cx, w, t, k: _look(cx, w),
       note="a look id from /ชุด · '(นอกตู้)' = clothes from the story"),
    _P("faction", "สังกัด", "faction", "word", "self",
       lambda cx, w, t, k: __import__("web.v2.factions", fromlist=["x"]).of(cx.save, w) or ""),
    _P("faction.{fid}.rep", "ชื่อเสียงกับฝ่าย", "standing with a faction", "number", "self",
       lambda cx, w, t, k: __import__("web.v2.factions", fromlist=["x"]).rep(cx.save.db, k["fid"], w),
       effects=("push", "speed", "floor", "cap"), keys=_faction_keys, rng=(-100, 100),
       push=lambda cx, w, t, k, n: __import__("web.v2.factions", fromlist=["x"]).move_rep(cx.save.db, k["fid"], w, num(n))),
    _P("items.{kind}", "ของที่ถือ (จำนวน)", "things carried (count)", "number", "self",
       lambda cx, w, t, k: _items(cx, w, k["kind"]), keys=_item_keys, rng=None),
    _P("speech.call.{to}", "คำเรียกอีกฝ่าย", "what they call someone", "word", "self",
       lambda cx, w, t, k: _call_read(cx, w, k["to"]), effects=("set",),
       keys=lambda cx, w: [PC] + [a for a in cx.save.npcs() if a != w],
       write=lambda cx, w, t, k, v: _call_set(cx, w, k["to"], v), note="to = a person id (pc = the player-character)"),
    _P("count.{ev*}", "นับเหตุการณ์ (ครั้ง)", "events counted", "number", "pair",
       lambda cx, w, t, k: _count(cx, w, t, k["ev"]), keys=lambda cx, w: __import__("web.v2.tally", fromlist=["x"]).keys(cx.save.db, w),
       rng=None, open_keys=True,
       # MKUL MK1b (ข้างบ้าน 10-22: the talker told the author "no per-day counter" — count + days always was one)
       note="to optional (* = from anyone) · days:N = only the last N story days (days:1 = today · \"3 times in one day\") · "
            "no days = the whole story · count.sex = every finish, any act · count.sex.<act> = that act only · the names: COUNTABLE below"),
    # MARK · this turn only (the marks' check runs inside a turn; anywhere else these read None)
    _P("now.peak", "ถึงจุดสุดยอดในเทิร์นนี้", "climaxed this turn", "bool", "self", lambda cx, w, t, k: _now(cx, w, "peak"), adult=True),
    # MKUL MK1b · the label said "(เทิร์นนี้)" and the talker told the author the run restarts every turn — it runs across turns
    _P("now.chain", f"ถึงครั้งที่เท่าไรในชุด (ถึงซ้ำห่างกันไม่เกิน {CHAIN_MIN} นาทีเกม · ข้ามเทิร์นได้)",
       f"which climax in the run (each within {CHAIN_MIN} game min of the last · runs across turns)", "number", "self",
       lambda cx, w, t, k: _now(cx, w, "chain"), adult=True, rng=None,
       note=f"read on a climax turn (with now.peak) · 1 = the first · a gap over {CHAIN_MIN} game min starts again at 1 · "
            "N in one day = count.sex days:1 · N in the whole story = count.sex"),
    _P("now.rung", "ระดับการถึงเทิร์นนี้", "climax rung this turn", "word", "self", lambda cx, w, t, k: _now(cx, w, "rung"), adult=True,
       words=lambda cx: ["", "peak-held", "peak-undone", "ahegao"],               # FB9 F2 · a word outside this never comes true
       note="peak-held peak-undone ahegao · '' = no climax"),
    # FB9 F3 ข้อ 12 · the held face level: 0 ปกติ · 1 เคลิ้ม · 2 หลุด · 3 ahegao — every intimate turn, not only a finish turn
    _P("now.face", "ระดับหน้าตอนนี้ (0 ปกติ · 1 เคลิ้ม · 2 หลุด · 3 ahegao)", "the face level held now (0 normal · 1 dreamy · 2 undone · 3 ahegao)",
       "number", "self", lambda cx, w, t, k: Fraction(__import__("web.v2.intim", fromlist=["x"]).face_level(cx.save, w, None, cx.now_min)),
       adult=True, rng=(0, 3),
       note="held between turns: it climbs while the act goes on, a finish pushes it up, then it drops one step per 10 game minutes "
            "(slower when the body is spent) · asleep or after a time skip = 0 · gte 2 = หลุด or worse · 'หน้าเคลิ้มจนเบี้ยว' = gte 2"),
    # FACEHAB H2 12-12 · the held body tremor — the face's twin: 0 นิ่ง · 1 สั่น · 2 กระตุกเป็นระลอก · 3 ชักเกร็ง (from feeling, not CRISIS)
    _P("now.tremor", "ระดับตัวสั่นตอนนี้ (0 นิ่ง · 1 สั่น · 2 กระตุกเป็นระลอก · 3 ชักเกร็ง)",
       "the body tremor held now (0 still · 1 shaking · 2 jerking in waves · 3 seizing)",
       "number", "self", lambda cx, w, t, k: Fraction(__import__("web.v2.intim", fromlist=["x"]).tremor_level(cx.save, w, None, cx.now_min)),
       adult=True, rng=(0, 3),
       note="held between turns: near the edge 1, a finish pushes it by its rung (and +1 on a long run), then it drops one step per 10 game "
            "minutes (slower when the body is spent) · asleep or after a time skip = 0 · gte 2 = the legs are gone: an NPC cannot walk off on "
            "their own (carried or helped is fine) · the PC is only told in the body, the player still decides"),
    # FACEHAB H1 12-11 · the ahegao habit (grown from play · the author's floor) — read-only: it is the machine's, never a write target
    _P("intim.ahegao_hab", "ระดับติดหน้าหลุด (0 ไม่ติด · 1 ติดนิด ๆ · 2 ติดง่าย · 3 ติดแล้ว)",
       "the ahegao habit level (0 none · 1 slight · 2 easy · 3 set)", "number", "self",
       lambda cx, w, t, k: Fraction(__import__("web.v2.intim", fromlist=["x"]).hab_level(__import__("web.v2.intim", fromlist=["x"]).body(cx.save.db, w))),
       adult=True, rng=(0, 3),
       note="grows with the body's own ahegao count (3 · 6 · 10 times), or the author's floor (/ใกล้ชิด) · never goes down by itself · "
            "gte 2 = ติดง่ายขึ้นไป · lowers the thresholds of a face, at 3 a plain climax is at least หลุด"),
    _P("now.act", "ท่าหลักในเทิร์นนี้", "main intimate act this turn", "word", "self", lambda cx, w, t, k: _now(cx, w, "act"), adult=True,
       note="an act id of the sex catalog — the strongest one they received, else the last · '' = none · all of them: now.give/now.get"),
    _P("now.consent", "ความยินยอมในเทิร์นนี้", "consent this turn", "word", "self", lambda cx, w, t, k: _now(cx, w, "consent"),
       adult=True, note="willing pressed forced resisted"),
    _P("now.done_to", "ถูกกระทำในเทิร์นนี้", "the one it was done to this turn", "bool", "self",
       lambda cx, w, t, k: _now(cx, w, "done_to"), adult=True),
    # ACTS AC3 (10-17) · what the turn's acts were for this body — every act, both sides, a group scene included
    _P("now.group", "หมวดท่าหลักในเทิร์นนี้", "main act's group this turn", "word", "self", lambda cx, w, t, k: _now(cx, w, "group"),
       adult=True, note=_group_note()),
    _P("now.give.{act}", "เป็นฝ่ายให้ท่านี้ (เทิร์นนี้)", "gave this act this turn", "bool", "self",
       lambda cx, w, t, k: _now_in(cx, w, "give", k["act"]), adult=True, keys=_act_keys,
       note="a penetrative act: the one who enters gives · mutual acts (kiss, 69, grind): both give and get"),
    _P("now.get.{act}", "เป็นฝ่ายรับท่านี้ (เทิร์นนี้)", "received this act this turn", "bool", "self",
       lambda cx, w, t, k: _now_in(cx, w, "get", k["act"]), adult=True, keys=_act_keys),
    _P("now.used.{part}", "ใช้ส่วนนี้ของตัวเอง (เทิร์นนี้)", "used this part of their own this turn", "bool", "self",
       lambda cx, w, t, k: _now_in(cx, w, "used", k["part"]), adult=True, keys=_part_keys),
    _P("now.got.{part}", "ถูกทำที่ส่วนนี้ (เทิร์นนี้)", "was touched on this part this turn", "bool", "self",
       lambda cx, w, t, k: _now_in(cx, w, "got", k["part"]), adult=True, keys=_part_keys),
    _P("now.inside", "ถูกสอดใส่ในเทิร์นนี้", "was entered this turn", "bool", "self", lambda cx, w, t, k: _now(cx, w, "inside"),
       adult=True),
    _P("now.lead", "เป็นคนคุมจังหวะในเทิร์นนี้", "set the pace this turn", "bool", "self", lambda cx, w, t, k: _now(cx, w, "lead"),
       adult=True, note="the label's lead · not sent = the one doing it"),
    _P("now.finish_by", "เสร็จด้วยส่วนไหนของอีกฝ่าย (เทิร์นนี้)", "what of the partner finished them", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "fin_by"), adult=True, note="a part (hand mouth chest genitals anus thighs feet toy) · '' = no climax"),
    _P("now.finish_act", "เสร็จด้วยท่าไหน (เทิร์นนี้)", "the act that finished them", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "fin_act"), adult=True, note="an act id · '' = no climax"),
    # POSES (10-19) · how the bodies were arranged this turn · where a man's climax landed
    _P("now.pose", "ท่าในเทิร์นนี้", "the pose this turn", "word", "self", lambda cx, w, t, k: _now(cx, w, "pose"), adult=True,
       words=lambda cx: sorted(__import__("web.v2.poses", fromlist=["x"]).poses(getattr(getattr(cx, "save", None), "db", None))), note="a pose id (poses.json: missionary doggy cowgirl …) · '' = none named"),
    _P("now.pose_cat", "หมวดท่าในเทิร์นนี้", "the pose's category this turn", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "pose_cat"), adult=True, words=lambda cx: list(__import__("web.v2.poses", fromlist=["x"]).cats()),
       note="pen anal pair_mix ff mm mouth hand body other_part rim_sit foreplay solo_toy control group race (ff = หญิง-หญิง · mm = ชาย-ชาย) · '' = none"),
    _P("now.finish_at", "เสร็จลงที่ไหน (เทิร์นนี้)", "where his climax landed this turn", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "finish_at"), adult=True, words=lambda cx: __import__("web.v2.poses", fromlist=["x"]).finish_ids(),
       note="inside in_condom pull_out back buttocks thighs chest face mouth hair hands elsewhere · '' = none (a man's climax only)"),
    # SIZEPLAY (10-23) · ANATOMY (11-08) · how deep the other's size went in them this turn · a shape showing from outside
    _P("now.depth", "ขนาดเข้าไปลึกถึงไหน (เทิร์นนี้)", "how deep the partner's size went in this turn", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "depth"), adult=True,
       words=lambda cx: list(dict.fromkeys([z["key"] for k in __import__("web.v2.depth", fromlist=["x"]).table()["kinds"].values()
                                            for z in k["zones"]] +
                                           [z.get("alias") for k in __import__("web.v2.depth", fromlist=["x"]).table()["kinds"].values()
                                            for z in k["zones"] if z.get("alias")])),
       note="old keys kept where they exist so old conditions still read (tip mouthful throat down base · entrance half end press beyond) · new zone in now.depth_zone"),
    _P("now.depth_zone", "โซนความลึกแบบละเอียด (เทิร์นนี้)", "the fine depth zone this turn", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "depth_zone"), adult=True,
       words=lambda cx: list(dict.fromkeys(z["key"] for k in __import__("web.v2.depth", fromlist=["x"]).table()["kinds"].values()
                                           for z in k["zones"])),
       note="mouth: lips palate oropharynx larynx esophagus esophagus_deep · vagina: introitus lower mid fornix cervix cervix_press through uterus · anus: anus_out sphincter rectum rectum_deep bend colon"),
    _P("now.bulge", "นูนให้เห็นจากข้างนอก (เทิร์นนี้)", "a shape showing from outside this turn", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "bulge"), adult=True, words=lambda cx: ["neck", "belly"],
       note="neck = the throat shows it · belly = the belly shows it · '' = none"),
    _P("now.bulge_level", "ระดับความนูน (เทิร์นนี้)", "which part of the body shows the shape this turn", "word", "self",
       lambda cx, w, t, k: _now(cx, w, "bulge_level"), adult=True,
       words=lambda cx: ["neck_low", "neck_mid", "neck_notch", "neck_chest", "belly_low", "belly", "belly_high"],
       note="neck_low ใต้คาง · neck_mid กลางคอ · neck_notch หลุมคอ · neck_chest ร่องอก · belly_low ท้องน้อย · belly ถึงสะดือ · belly_high เหนือสะดือ · '' none"),
    _P("now.cum", "น้ำหลั่งที่คั่งอยู่ในตัว (เทิร์นนี้)", "how much seed is still inside them", "word", "self",
       lambda cx, w, t, k: _cum(cx, w, "band"), adult=True, words=lambda cx: ["น้อย", "ปกติ", "มาก", "มหาศาล"],
       note="น้อย <10 ml · ปกติ 10–30 · มาก 30–70 · มหาศาล >70 · '' none (leaks out after 2–4 h)"),
    _P("now.cum_where", "น้ำหลั่งลงที่ไหน (เทิร์นนี้)", "where the seed landed", "word", "self",
       lambda cx, w, t, k: _cum(cx, w, "where"), adult=True,
       words=lambda cx: ["vagina", "uterus", "rectum", "colon", "mouth", "throat", "stomach", "outside", "condom"],
       note="vagina · uterus · rectum · colon · mouth · throat · stomach · outside · condom · '' none"),
    _P("now.scene_peaks", "เสร็จกี่ครั้งในฉากนี้", "times they finished in this scene", "number", "self",
       lambda cx, w, t, k: _scene(cx, w, "peaks"), adult=True, rng=None,
       note="VOICEPLAY V3 · นับแยกจาก count.sex.peak (ตลอดชีวิต) · ฉากจบเมื่อไม่มีท่า ≥60 นาที หรือย้ายที่ → กลับเป็น 0"),
    _P("now.scene_inside", "ถูกหลั่งข้างในกี่รอบในฉากนี้", "loads put inside them in this scene", "number", "self",
       lambda cx, w, t, k: _scene(cx, w, "inside"), adult=True, rng=None,
       note="VOICEPLAY V3 · รอบที่หลั่งเข้าในตัวในฉากนี้ (ที่ยังค้างอยู่ดู now.cum) · เริ่มนับใหม่เมื่อฉากเปลี่ยน"),
    _P("now.mess", "มีของเลอะอยู่ไหม", "what is messy now", "word", "self",
       lambda cx, w, t, k: _mess_kind(cx, w), adult=True, words=lambda cx: ["body", "cloth", "place"],
       note="VOICEPLAY V3 · body = เลอะบนตัว · cloth = เลอะเสื้อผ้า · place = เลอะที่ที่อยู่ (ผ้าปู/พื้น/โซฟา) · '' none · เก็บที่ intim body.mess + World/mess.json"),
    _P("now.condom", "ถุงยาง (เทิร์นนี้)", "the condom state this turn", "word", "self",
       lambda cx, w, t, k: _condom(cx, w), adult=True, words=lambda cx: ["on", "off", "used", "broke"],
       note="on = protected, nothing goes inside · used = finished in it, not taken off yet · broke · '' none"),
    _P("now.joined", "ยังเสียบค้างอยู่ไหม (ตอนนี้)", "still joined to someone now", "word", "self",
       lambda cx, w, t, k: _joined(cx, w, "role"), adult=True, words=lambda cx: ["give", "get"],
       note="give = this body is inside the other · get = the other is inside this body · '' = not joined"),
    _P("now.joined_condom", "ถุงของคู่ที่ยังเสียบค้าง", "the condom state of the still-joined pair", "word", "self",
       lambda cx, w, t, k: _joined(cx, w, "condom"), adult=True, words=lambda cx: ["on", "used", "broke", "inside"],
       note="on · used (spent, still worn) · broke · inside (slipped off inside) · '' none"),
    _P("now.with.{to}", "มีท่ากับคนนี้ในเทิร์นนี้", "in an act with this person this turn", "bool", "self",
       lambda cx, w, t, k: _now_in(cx, w, "with", k["to"]), adult=True,
       keys=lambda cx, w: [PC] + [a for a in cx.save.npcs() if a != w]),
    # PLANSHORT P5 · the scene, not the turn: a mark can run DURING an intimate scene, not only on the turn of a climax
    _P("scene.intimate", "อยู่ในฉากใกล้ชิด (ต่อเนื่องตั้งแต่ท่าล่าสุด)", "in an intimate scene now", "bool", "self",
       lambda cx, w, t, k: _scene_int(cx, w), adult=True,
       note="opens on any intimate act (kiss · hand · oral · sex · their own body) and holds for scene.json intimate_min minutes"),
    _P("scene.since_act", "กี่นาทีตั้งแต่ท่าล่าสุด", "minutes since their last intimate act", "number", "self",
       lambda cx, w, t, k: _scene_since(cx, w), adult=True, rng=None,
       note="None = never · the window itself is scene.json intimate_min"),
    _P("scene.with.{to}", "ฉากใกล้ชิดที่เปิดอยู่กับคนนี้", "their open intimate scene is with this person", "bool", "self",
       lambda cx, w, t, k: _scene_with(cx, w, k["to"]), adult=True,
       keys=lambda cx, w: [PC] + [a for a in cx.save.npcs() if a != w],
       note="a scene of their own (no partner) reads False for everyone"),
    _P("now.partners", "มีท่ากับกี่คนในเทิร์นนี้", "how many partners this turn", "number", "self",
       lambda cx, w, t, k: _now(cx, w, "partners"), adult=True, rng=None),
    _P("now.watchers", "คนอื่นในฉากที่ไม่ได้ร่วม (เทิร์นนี้)", "others here not in an act with them", "number", "self",
       lambda cx, w, t, k: _now(cx, w, "watchers"), rng=None),
    _P("now.ev.{ev*}", "เกิดกับเขาในเทิร์นนี้", "happened to them this turn", "bool", "self",
       lambda cx, w, t, k: (lambda e: None if e is None else k["ev"] in e)(_now(cx, w, "ev")),
       keys=lambda cx, w: __import__("web.v2.tally", fromlist=["x"]).keys(cx.save.db, w), open_keys=True,
       note="any counted event name (the COUNTABLE list) — this turn only"),
    _P("mark.{mid}", "ป้ายพิเศษติดอยู่", "special mark on", "bool", "self",
       lambda cx, w, t, k: (k["mid"] in {m for m, _d, _r in __import__("web.v2.marks", fromlist=["x"]).on_now(cx.save, w, cx.now_min)})
       if k["mid"] in __import__("web.v2.marks", fromlist=["x"]).defs(cx.save.db, w) else None,
       keys=lambda cx, w: sorted(__import__("web.v2.marks", fromlist=["x"]).defs(cx.save.db, w))),
    _P("mark.{mid}.off", "ป้ายพิเศษถูกปิดอยู่ (ปลดล็อกปิด / ปิดไว้ก่อน)", "special mark switched off", "bool", "self",
       lambda cx, w, t, k: __import__("web.v2.marks", fromlist=["x"]).off_now(cx.save.db, w, k["mid"])
       if k["mid"] in __import__("web.v2.marks", fromlist=["x"]).defs(cx.save.db, w) else None,
       keys=lambda cx, w: sorted(__import__("web.v2.marks", fromlist=["x"]).defs(cx.save.db, w))),   # 10-19 MARKSW
    _P("unlock.{uid}", "ปลดล็อกแล้ว", "unlocked", "bool", "self", lambda cx, w, t, k: _unlock_on(cx, w, k["uid"]),
       keys=lambda cx, w: sorted(__import__("web.v2.unlock", fromlist=["x"]).defs(cx.save.db, w))),
    # the world
    _P("clock.day", "วันที่ของเรื่อง (1 = วันแรก)", "story day", "number", "world", lambda cx, w, t, k: Fraction(cx.day + 1), rng=None),
    _P("clock.hour", "ชั่วโมงของวัน (0-23)", "hour of day", "number", "world",
       lambda cx, w, t, k: Fraction(cx.now_min % 1440 // 60), rng=(0, 23)),
    # UNLK2 U1 · finer time, the world's words for the day, and who is around
    _P("clock.min", "เวลาของวัน (นาที 0-1439 · เขียน \"19:30\" ได้)", "minute of day (\"19:30\" works)", "number", "world",
       lambda cx, w, t, k: Fraction(cx.now_min % 1440), rng=(0, 1439), note='gte "19:30" lt "21:00" — the machine turns HH:MM into minutes'),
    _P("clock.part", "ช่วงของวัน", "part of the day", "word", "world", lambda cx, w, t, k: _part(cx), words=part_words,
       note="data/world/dayparts.json (a world may set its own in World/calendar.json dayparts)"),
    _P("clock.dow", "วันในสัปดาห์ (ชื่อวันของโลก)", "weekday (the world's name)", "word", "world",
       lambda cx, w, t, k: _date(cx).get("dow_name"), words=week_words, note="None in a world with no week"),
    _P("clock.daykind", "ชนิดวันของคนนี้ (วันทำงาน/วันหยุด/วันพิเศษ)", "this person's kind of day (work · rest · special)",
       "word", "self", lambda cx, w, t, k: _daykind(cx, w), words=daykind_words,
       note="from their routine/job week + the calendar's special days · work = วันทำงาน · rest = วันหยุด · the PC reads None"),
    _P("clock.date", "วันที่ของเดือน (ปฏิทินโลก)", "day of the month (world calendar)", "number", "world",
       lambda cx, w, t, k: Fraction(_date(cx)["dom"]) if "dom" in _date(cx) else None, rng=(1, 31),
       note="None in a world with no months"),
    _P("clock.month", "เดือน (ชื่อเดือนของโลก)", "month (the world's name)", "word", "world",
       lambda cx, w, t, k: _date(cx).get("month_name"), words=month_words, note="None in a world with no months"),
    _P("here.count", "จำนวนคนอื่นที่อยู่ที่เดียวกัน", "how many others are in the same place", "number", "self",
       lambda cx, w, t, k: Fraction(len(_around(cx, w))) if cx.save.where(w) else None, rng=None,
       note="asleep or awake · the PC counts"),
    _P("alone", "อยู่คนเดียว (ไม่มีใครอื่นในที่นั้น)", "alone (nobody else in the place)", "bool", "self",
       lambda cx, w, t, k: (not _around(cx, w)) if cx.save.where(w) else None),
    _P("here.stranger", "มีคนที่ยังไม่รู้จักอยู่ด้วย", "someone they do not know is here", "bool", "self",
       lambda cx, w, t, k: _stranger_here(cx, w) if cx.save.where(w) else None),
    _P("room.can.{tag}", "ที่ที่อยู่ทำสิ่งนี้ได้ (ป้ายห้อง can)", "the place they are in affords this (room can tag)", "bool",
       "self", lambda cx, w, t, k: (k["tag"] in _room_can(cx, w)) if _room_can(cx, w) is not None else None,
       keys=_can_keys, note="tag = a room's can word on the map (sleep · wash · private …)"),
    _P("asleep", "หลับอยู่", "asleep", "bool", "self", lambda cx, w, t, k: _asleep(cx, w), note="the PC too"),
    _P("season", "ฤดูตอนนี้", "the season now", "word", "world", lambda cx, w, t, k: _season(cx), words=season_words,
       note="the world's own season names (none without a climate)"),
    _P("plot.{bid}", "สถานะบีตพล็อต", "plot beat state", "word", "world", lambda cx, w, t, k: _plot_state(cx, k["bid"]),
       keys=_plot_keys, note="plan near fired adapted cancelled"),
]


def _rx(pat: str):
    out, names = "", []
    for part in re.split(r"(\{[a-z_]+\*?\})", pat):
        m = re.fullmatch(r"\{([a-z_]+)(\*?)\}", part)
        if m:
            names.append(m.group(1))
            out += "(.+)" if m.group(2) else "([^.]+)"
        else:
            out += re.escape(part)
    return re.compile(out + r"\Z"), names


_RX = [(_rx(p["pat"]), p) for p in PROVIDERS]


def resolve(path: str):
    """'rel.like' → (provider, {"axis": "like"}) — or (None, {}) for a name nobody provides. Exact patterns win."""
    path = str(path or "").strip()
    best = None
    for (rx, names), p in _RX:
        m = rx.match(path)
        if m:
            k = dict(zip(names, m.groups()))
            if best is None or len(k) < len(best[1]):
                best = (p, k)
    return best if best else (None, {})


def info(path: str):
    return resolve(path)[0]


def known(path: str, cx: "Cx" = None, who: str = None) -> bool:
    """A name the registry provides — and, given a save and a person, whose free part is one of that person's real keys
    (rel.likes is not an axis · a meter this race does not have is not there) — the Wingman's check before a save."""
    p, k = resolve(path)
    if not p:
        return False
    if not k or not p["keys"] or p.get("open_keys") or cx is None or not who:
        return True
    try:
        return concrete(p, list(k.values())[0]) == path and list(k.values())[0] in p["keys"](cx, who)
    except Exception:
        return False


def needs_to(path: str) -> bool:
    p = info(path)
    return bool(p) and p["per"] == "pair" and not path.startswith("count.")


def read(cx: Cx, path: str, who: str, to: str = None):
    p, k = resolve(path)
    if not p or not who:
        return None
    if p["per"] == "pair" and not to and not path.startswith(("count.", "lewd.taken")):   # LEWD · taken: from anyone
        return None
    if p["adult"] and not _adult_ok(cx, who, to if p["per"] == "pair" else None):
        return None
    try:
        return p["read"](cx, who, to, k)
    except Exception:
        return None


def write(cx: Cx, path: str, who: str, to, value):
    p, k = resolve(path)
    if not p or not p.get("write"):
        raise KeyError(f"{path}: nothing can set it")
    if p["adult"] and not _adult_ok(cx, who, to if p["per"] == "pair" else None):
        return None
    return p["write"](cx, who, to, k, value)


def push(cx: Cx, path: str, who: str, to, n):
    p, k = resolve(path)
    if not p or not p.get("push"):
        raise KeyError(f"{path}: nothing can move it")
    if p["adult"] and not _adult_ok(cx, who, to if p["per"] == "pair" else None):
        return None
    old = read(cx, path, who, to)
    p["push"](cx, who, to, k, n)
    cx._c.clear()
    return old, read(cx, path, who, to)


def concrete(p: dict, key: str) -> str:
    names = re.findall(r"\{([a-z_]+)\*?\}", p["pat"])
    return re.sub(r"\{[a-z_]+\*?\}", key, p["pat"]) if names else p["pat"]


def paths(cx: Cx, who: str, to: str = None, adult_ok=None) -> list:
    """[(path, value)] every concrete name this person has now (pair names toward `to`; none when `to` is None).
    Absent values are left out — the Wingman sees what IS there."""
    out = []
    for p in PROVIDERS:
        if p["per"] == "pair" and not to:
            continue
        if p["adult"] and not _adult_ok(cx, who, to if p["per"] == "pair" else None):
            continue
        try:
            ks = p["keys"](cx, who) if p["keys"] else [None]
        except Exception:
            ks = []
        for key in ks:
            path = concrete(p, key) if key is not None else p["pat"]
            v = read(cx, path, who, to)
            if v is not None and v != "":
                out.append((path, v))
    return out


def _key_th(p: dict, k: dict) -> str:
    """The word for a provider's free part (rel.like → ชอบ · meter.need.satiety → its registry label)."""
    key = next(iter(k.values()), "")
    try:
        if p["pat"] == "rel.{axis}":
            from . import rel as REL
            return REL.table()["axes"][key]["label"]
        if p["pat"] in ("intim.{k}", "intim.pair.{k}"):
            from .wingman.sheet import IM
            return IM.get(key, {}).get("th", key)
        if p["pat"] in ("intim.likes.{trig}", "intim.offs.{trig}"):
            from . import intim as IN
            return IN.table()["triggers"]["list"][key]["th"]
        if p["pat"] == "intim.aff.{side}.{act}":          # BADGEFX · ฝ่าย + ชื่อท่า
            from . import intim as IN
            side = str(k.get("side") or "")
            act = str(k.get("act") or "")
            return ("ฝ่ายให้" if side == "give" else "ฝ่ายรับ") + " · " + (IN.act_th(act) or act)
        if p["pat"] == "intim.pace.{key}":
            from . import intim as IN
            return IN.table()["pace"]["keys"][key].split(" (")[0]
        if p["pat"] == "meter.{vid*}":
            from .bodies import rules
            return (rules().view("human").get(key) or {}).get("label") or key
        if p["pat"] == "emo.{eid}":
            from . import emo as EMO
            return EMO.word(key, 2) or key
        if p["pat"] == "persona.{axis}":
            from . import persona as PS
            return PS.table()["axes"][key]["th"]
        if p["pat"] == "count.{ev*}":
            return count_th(key)
    except Exception:
        pass
    return key


def count_th(ev: str) -> str:
    """LOOPWING LW1 ⑤ (เจ้านาย 10-18: 'มือ หรือ ปาก หรือ เซ็กซ์ ครบ 2 ครั้ง') · what a count name really counts, in the
    author's words — count.sex is EVERY finish (hand and mouth too, TIMES), never "intercourse"; that is count.sex.sex."""
    from . import intim as IN
    bits = str(ev or "").split(".")
    if bits and bits[0] == "cheat":                                  # 10-25 RESTRAIN · NTR
        return "ครั้งที่มีอะไรกับคนที่ไม่ใช่คู่ของตัวเอง (นอกใจ · to = คนนั้น)"
    if bits and bits[0] == "restrain_off":
        return "ครั้งที่ยั้งไม่อยู่แล้วเข้าหาคนอื่นนอกจอ (to = คนนั้น)"
    if bits and bits[0] in ("lewd", "lewd_caught", "lewd_found"):    # 10-19 LEWD
        if bits[0] == "lewd_caught":
            return "ครั้งที่ PC จับได้คาหนังคาเขา (ตอนทำเรื่องลามกเอง)"
        if bits[0] == "lewd_found":
            return "ครั้งที่ PC เจอร่องรอยที่เขาทิ้งไว้"
        if len(bits) == 1:
            return "ทำเรื่องลามกเองตอนคิดว่าไม่มีใครเห็น (ทุกท่า)"
        from . import lewd as LW
        return f"ทำเรื่องลามกเอง ท่า {(LW.table_act(bits[1]) or {}).get('th', bits[1])} [{bits[1]}]"
    if bits and bits[0] in ("pose", "pose_cat"):                    # 10-19 POSES · counted when a pose STARTS
        from . import poses as PO
        if bits[0] == "pose_cat":
            return "เข้าท่าในหมวดนี้" + (f": {(PO.cats().get(bits[1]) or {}).get('th', bits[1])} [{bits[1]}]" if len(bits) > 1 else " (ทุกหมวด)")
        if len(bits) == 1:
            return "เข้าท่าใหม่ (ทุกท่า · นับตอนเริ่มท่า ไม่นับซ้ำทุกเทิร์นที่ค้าง)"
        if bits[1] == "first":
            return "ได้ลองท่าใหม่ครั้งแรกในชีวิต (ท่าที่ไม่เคยทำมาก่อน)"
        r = PO.spec(bits[1])
        return f"เข้าท่า {r.get('en', bits[1])} ({r.get('th', '')}) [{bits[1]}]"
    if not bits or bits[0] != "sex":
        return ev
    if len(bits) > 1 and bits[1] == "finish_at":                    # 10-19 POSES · where his climax landed
        from . import poses as PO
        return "ฝ่ายชายเสร็จลงที่" + (f": {(PO.table()['finish_at'].get(bits[2]) or {}).get('th', bits[2])} [{bits[2]}]" if len(bits) > 2 else "ไหนก็ได้ (ทุกครั้งที่บันทึกที่ลง)")
    act = lambda a: f"{IN.act_th(a)} [{a}]" if IN.act_spec(a) else a
    if len(bits) == 1:
        return "เสร็จรวมทุกท่า (มือ ปาก สอดใส่ … นับหมด · 1 = ฝ่ายชายเสร็จ 1 ครั้ง · นับเมื่อร้อยแก้วเขียนว่าเสร็จจริงเท่านั้น) — ไม่ใช่เฉพาะการสอดใส่"
    if bits[1] == "peak":
        return "ตัวเองเสร็จกับคู่" + (f" ระหว่างท่า {act(bits[2])}" if len(bits) > 2 else " (ทุกท่า)")
    if bits[1] == "fin":
        return "เสร็จด้วยส่วนนี้ของอีกฝ่าย" + (f": {bits[2]}" if len(bits) > 2 else " (ทุกส่วน)")
    if bits[1] in ("give", "get") and len(bits) > 2:
        return ("เป็นฝ่ายให้" if bits[1] == "give" else "เป็นฝ่ายรับ") + f" ท่า {act(bits[2])}"
    return f"ครั้ง (การเสร็จ) ที่มีท่า {act(bits[1])} อยู่ด้วย"


def label(path: str) -> str:
    """'rel.like' → 'ความสัมพันธ์ · ชอบ' — what the author reads."""
    p, k = resolve(path)
    if not p:
        return str(path)
    return p["th"] + (f" · {_key_th(p, k)}" if k else "")


def count_short(ev: str) -> str:
    """BADGEFX · a count's name in a few words for the badge page (the Wingman keeps count_th's full words)."""
    bits = str(ev or "").split(".")
    if not bits or not bits[0]:
        return str(ev)
    if bits[0] == "sex":
        from . import intim as IN
        if len(bits) == 1:
            return "เสร็จ (ทุกท่า)"
        if bits[1] == "peak":
            return "เสร็จกับคู่" + (f" ท่า {IN.act_th(bits[2])}" if len(bits) > 2 and IN.act_th(bits[2]) else "")
        if bits[1] in ("give", "get") and len(bits) > 2:
            return ("ให้" if bits[1] == "give" else "รับ") + f" ท่า {IN.act_th(bits[2]) or bits[2]}"
        if bits[1] == "finish_at":
            return "เสร็จลงที่ " + str(bits[2] or "")
        return f"เสร็จด้วยท่า {IN.act_th(bits[1]) or bits[1]}"
    if bits[0] in ("lewd", "lewd_caught", "lewd_found"):
        return {"lewd": "เรื่องลามกเอง", "lewd_caught": "ถูกจับได้คาหนังคาเขา", "lewd_found": "เจอร่องรอยที่ทิ้งไว้"}[bits[0]]
    if bits[0] == "pose":
        return "เข้าท่าใหม่" if len(bits) < 2 or bits[1] == "first" else f"เข้าท่า {bits[1]}"
    if bits[0] in ("cheat", "restrain_off"):
        return "นอกใจ" if bits[0] == "cheat" else "ยั้งไม่อยู่ เข้าหาคนอื่นนอกจอ"
    return count_th(ev)[:48]


def short_label(path: str, save=None, who: str = None) -> str:
    """BADGEFX · one short line for a value in the badge page (no long notes, no [ids])."""
    p, k = resolve(path)
    if not p:
        return str(path)
    if p["pat"] == "count.{ev*}":
        return "นับ: " + count_short(str(k.get("ev") or ""))
    if p["pat"] == "unlock.{uid}":
        uid = str(k.get("uid") or "")
        try:
            from . import unlock as UL
            if save is not None and who:
                d = UL.defs(save.db, who).get(uid) or {}
                if d.get("name"):
                    return f"ปลดล็อกแล้ว: {d['name']}"
        except Exception:
            pass
        return f"ปลดล็อกแล้ว: {uid}"
    if p["pat"] == "clock.day":
        return "วันที่ของเรื่อง"
    if p["pat"] == "now.peak":
        return "เสร็จเทิร์นนี้"
    if p["pat"] == "now.chain":
        return "ครั้งที่ในชุด"
    if p["pat"] == "now.rung":
        return "ระดับการเสร็จ"
    if p["pat"] == "now.act":
        return "ท่าในเทิร์น"
    if p["pat"] in ("intim.{k}", "intim.pair.{k}", "rel.{axis}"):
        return _key_th(p, k)
    if p["pat"] == "lewd.pct":
        return "โอกาสลามก/ชม."
    return label(path)


def show(v) -> str:
    if isinstance(v, bool):
        return "ใช่" if v else "ไม่"
    if isinstance(v, Fraction):
        f = round(float(v), 1)
        return str(int(f)) if f == int(f) else str(f)
    return str(v)


def engine_lines(mature: bool = True) -> list:
    """The registry as the Wingman's [ENGINE] reads it — built from PROVIDERS, never a hand-written list."""
    out = []
    for p in PROVIDERS:
        if p["adult"] and not mature:
            continue
        eff = "/".join(p["effects"]) or ("changed by unlock effects: " + "/".join(VIA[p["pat"]]) if p["pat"] in VIA else "read only")
        out.append(f"{p['pat']} — {p['th']} ({p['type']}, {p['per']}{', adult' if p['adult'] else ''}) · turn: {eff}"
                   + (f" · {p['note']}" if p["note"] else ""))
    return out


def countable(mature: bool = True) -> list:
    """The event names count.<event> can read — built from the tally table and the catalogs it renames (rel events ·
    sex acts · arouse levels), so the Wingman sees the real ids (it guessed count.rel.apologize for make_amends)."""
    from . import tally as TL, rel as REL
    out = [f"rel.{e['id']} ({e.get('th', '')})" for e in REL.table()["events"]
           if not e.get("machine") and (mature or not e.get("mature"))]
    for tag, m in TL.table()["tags"].items():
        if m["name"] in ("rel",) or (not mature and m["name"] in ("sex", "arouse", "sharing", "lewd")):
            continue
        if m.get("list"):                                # 10-18 TIMES · a row that words its own names
            out.append(m["list"])
            continue
        out.append(m["name"] + (f".<{m['kind']}>" if m.get("kind") else "")
                   + "".join(f" · {m['name']}.{x}" for x in list((m.get("flags") or {}).values()) + list((m.get("ids") or {}).values())))
    return out + ["<any other record tag that names who> (counted under its own name)"]


_HM = re.compile(r"\s*(\d{1,2}):(\d{2})\s*\Z")


def as_num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, str) and _HM.match(v):              # UNLK2 U1 · "19:30" → 1170 (clock.min)
        h, m = _HM.match(v).groups()
        return Fraction(int(h) * 60 + int(m))
    try:
        return num(v)
    except Exception:
        return None


def dumpv(v):
    return dump_num(v) if isinstance(v, Fraction) else v
