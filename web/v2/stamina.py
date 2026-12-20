"""FB9 F3 ข้อ 8 · the strength (vital.stamina) in an intimate scene (docs/plans/FB9 F3 สเปก …).

Three things the old numbers lacked (measured on a real save: 36 turns of acts left a body at 73–78 of 100, a finish cost
nothing, and the meter climbed 1/30 per minute while the act went on):
  · a FINISH costs strength — male 15 · female 8 · the 2nd of a chain ×1.5 · the 3rd and on ×2 · a card that is slow to finish
    (pace.cl ช้า = อึด) pays less (intimacy.json stamina) — booked in intim._book_peak, so apply_sex-era callers and
    catch_peak share it;
  · the act's own drain is ~3× (poses.json tired_*_per_hour) and nothing is regained while the body works — the walk that ran
    before the act is taken back (`pre`), and for `lock_min` game minutes after the last act the walk's regain is held back too
    (`after_walk`);
  · four words for the Narrator (สดชื่น · เริ่มล้า · หอบ · หมดแรง) — below `empty_below` the body is spent (the rule lives in
    Narrator/mature.txt: an NPC asks to rest or dozes by character; the PC is written weak, the player can still order).
Numbers and words: data/npc/intimacy.json "stamina". Pure helpers + three writers (finish cost · act cost lives in poses.py)."""
from fractions import Fraction

from .scene import PC


def table() -> dict:
    from . import intim as IN
    return IN.table()["stamina"]


def _vid() -> str:
    from . import poses as PO
    return PO.table()["tired_value"]


def _row(save, a: str):
    from .bodies import rules, race_of, _known
    return (rules().view(_known(race_of(save.actors.get(a) or {}, save.db))) or {}).get(_vid()) or {}


def get(save, a: str):
    """The body's strength now (float) · None when it has no state / no such value."""
    from . import store
    from .values import num
    st = store.load(save.db, "actor", a)
    if not st or _vid() not in st["values"]:
        return None
    return float(num(st["values"][_vid()]))


def put(save, a: str, v) -> bool:
    from . import store
    from .values import clamp, num
    st = store.load(save.db, "actor", a)
    if not st or _vid() not in st["values"]:
        return False
    row = _row(save, a)
    st["values"][_vid()] = clamp(row, num(v)) if row else max(Fraction(0), min(Fraction(100), num(v)))
    store.save(save.db, st)
    return True


def word(v) -> str:
    """The four words: สดชื่น · เริ่มล้า · หอบ · หมดแรง (data: words, highest threshold first). '' for no value."""
    if v is None:
        return ""
    for lo, w in table()["words"]:
        if float(v) >= float(lo):
            return w
    return table()["words"][-1][1]


def empty(v) -> bool:
    return v is not None and float(v) < float(table()["empty_below"])


def _endurance(bd: dict, who: str) -> float:
    """The card's finishing pace (pace.cl): a slow finisher (อึด) pays less per finish."""
    from . import intim as IN
    x = float(IN.pace_x(bd, "cl", who == PC))
    for hi, f in table()["endurance_x"]:
        if x <= float(hi):
            return float(f)
    return 1.0


def finish_cost(save, who: str, n: int, bd: dict = None) -> int:
    """Points one finish takes · n = the place in the chain (1, 2, 3+). Pure."""
    from . import intim as IN
    t = table()
    bd = bd if bd is not None else IN.body(save.db, who)
    sex = "male" if (save.actors.get(who) or {}).get("sex") == "male" else "female"
    xs = t["chain_x"]
    x = float(xs[min(max(int(n or 1), 1), len(xs)) - 1])
    return int(round(float(t["finish_cost"][sex]) * x * _endurance(bd, who)))


def after_finish(save, who: str, n: int, bd: dict = None):
    """What a finish WOULD leave them at (the receipt's stamina slot) — None without a value. Pure."""
    v = get(save, who)
    return None if v is None else max(0.0, v - finish_cost(save, who, n, bd))


def charge_finish(save, who: str, n: int, bd: dict, now_min: int) -> int:
    """Book a finish: the strength goes down by its cost · the body is exerting for `lock_min` more minutes (bd is the caller's
    in-memory body: it carries `exert_until` and is saved by the caller). → points taken (0 when there is no value)."""
    bd["exert_until"] = int(now_min) + int(table()["lock_min"])
    v = get(save, who)
    if v is None:
        return 0
    c = finish_cost(save, who, n, bd)
    put(save, who, max(0.0, v - c))
    return c


def mark_exerting(save, who: str, now_min: int) -> None:
    """An act this turn: no regain until `lock_min` minutes after `now_min` (raw body file only)."""
    from . import intim as IN
    bd = IN.body(save.db, who)
    bd["exert_until"] = max(int(bd.get("exert_until") or 0), int(now_min) + int(table()["lock_min"]))
    IN.save_body(save.db, who, bd)


def snapshot(save, ids) -> dict:
    """{id: strength} before the turn's walk — what `debit` and `after_walk` hold the regain against."""
    out = {}
    for a in dict.fromkeys(ids):
        v = get(save, a)
        if v is not None:
            out[a] = v
    return out


def starts(save, ids) -> dict:
    """{id: the minute their state was last walked to} — where the next walk starts for each body."""
    from . import store
    out = {}
    for a in dict.fromkeys(ids):
        st = store.load(save.db, "actor", a)
        if st:
            out[a] = int(st.get("t_min") or 0)
    return out


def after_walk(save, pre: dict, t0: dict, now_min: int) -> dict:
    """The walk (turn.py) just regained strength over each body's own t0 → now_min. For the minutes of it that are still inside
    the body's exertion window (`exert_until`) the regain is taken back, pro rata. → {id: points held back}."""
    from . import intim as IN
    held = {}
    for a, p in (pre or {}).items():
        prev = int((t0 or {}).get(a, now_min))
        span = int(now_min) - prev
        if span <= 0:
            continue
        eu = int(IN.body(save.db, a).get("exert_until") or 0)
        if eu <= prev:
            continue
        cur = get(save, a)
        if cur is None or cur <= p:
            continue
        lock = min(int(eu), int(now_min)) - prev
        new = p + (cur - p) * (span - lock) / span
        if put(save, a, new):
            held[a] = round(cur - new, 2)
    return held


def sync_states(save, states: dict) -> None:
    """The walked states held in memory carry the strength from BEFORE this turn's act costs and walk-hold, which were written
    to the file: copy the file's value in, so a later save of the state (or its words) never undoes them."""
    for a, st in (states or {}).items():
        v = get(save, a)
        if v is None or not isinstance(st, dict) or _vid() not in (st.get("values") or {}):
            continue
        from . import store
        fresh = store.load(save.db, "actor", a)
        if fresh:
            st["values"][_vid()] = fresh["values"][_vid()]


def bit(save, who: str) -> str:
    """The per-body bit of the intimate line: แรง: <word> (the PC included — the body only). '' without a value."""
    w = word(get(save, who))
    return table()["bit"].format(word=w) if w else ""
