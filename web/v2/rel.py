"""v2 phase 5 · 5C — relationships: six axes per directed pair (แผน NPC มาตรฐาน 4 · plan v2 เฟส 5 5C.1-5C.4).

    data/npc/relations.json      axes + band words · first-meet values · labels · the event catalog · speeds ·
                                 witness share · day cap · the changes over time
    Actors/<a>/rel/<b>.json      how A feels about B — only once they know each other (bond > 0):
                                 {"axes": {bond, trust, fear, like, resent, respect}, "like_base", "label",
                                  "debts": [], "open": bool, "last": {ev, turn, why}, "t_day", "together", "day": {n, acc}}

NPC → PC and NPC ↔ NPC are kept; PC → NPC never (the player feels for the PC). The machine holds the numbers;
a model only ever sees band words, and the Narrator only the axes that stand out (4.12 "quiet when ordinary").

Why not link rows of the central engine: a rate or a mult may not cross owners (plan 1.4.3, links.py ⑦), and the
walker steps concrete value ids only — a per-pair decay has no row to live in. Time therefore ticks here at each
day boundary, the same shape as the phase-3 wound clock: a pair looked at after 30 days is stepped day by day,
and gives the same bytes as one looked at every day. The phase-1 proof rows (help/betray/forgive) stay where
they are — engine_test proves the event mechanics with them.
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC
from .values import num, dump_num

DATA = Path(__file__).resolve().parent / "data" / "npc" / "relations.json"
AXES = ("bond", "trust", "fear", "like", "resent", "respect")
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def events() -> dict:
    return {e["id"]: e for e in table()["events"]}


def label_events() -> list:
    """The catalog ids the Auditor may name (the machine-only ones are not offered)."""
    return [e["id"] for e in table()["events"] if not e.get("machine")]


# ── store ───────────────────────────────────────────────────────────────────────────────────────
def _fp(db, a, b) -> Path:
    return Path(db) / "Actors" / a / "rel" / f"{b}.json"


def load(db, a, b):
    d = read(_fp(db, a, b))
    if not d:
        return None
    d = dict(d)
    # 8C-C4 · a pair the author wrote (/ความสัมพันธ์: axes · label · like_base only) reads like one meet() made —
    # every other key at its fresh value, so tick/apply never meet a missing one
    for k, v in (("debts", []), ("open", False), ("last", None), ("t_day", 0), ("since", 0), ("together", None)):
        d.setdefault(k, v)
    d["axes"] = {k: num(v) for k, v in (d.get("axes") or {}).items()}
    d["like_base"] = num(d.get("like_base", 30))
    raw_light = (d.get("day") or {}).get("light")
    d["day"] = {"n": (d.get("day") or {}).get("n"), "acc": {k: num(v) for k, v in ((d.get("day") or {}).get("acc") or {}).items()}}
    if raw_light:                                  # STATFREEZE 12-21 · light talk events counted today (only written when there are some)
        d["day"]["light"] = dict(raw_light)
    return _bound(db, a, b, d)


def _bound(db, a, b, rec):
    """UNLK · an unlock that is on may hold an axis inside a floor/cap (unlock.mods) — read live, never stored apart."""
    if rec and (Path(db) / "Actors" / a / "unlocks.json").exists():
        from . import unlock as UL
        for axis in AXES:
            if axis in rec["axes"]:
                rec["axes"][axis] = UL.bound(db, a, b, f"rel.{axis}", rec["axes"][axis])
    return rec


def _speed(db, a, b):
    """UNLK · the unlock speed of one move (×up for a rise, ×down for a fall) — None when nobody set one."""
    if not (Path(db) / "Actors" / a / "unlocks.json").exists():
        return None
    from . import unlock as UL
    return lambda axis, d: UL.speed(db, a, b, f"rel.{axis}", d)


def save(db, a, b, rec):
    out = dict(rec, axes={k: dump_num(rec["axes"][k]) for k in AXES}, like_base=dump_num(rec["like_base"]),
               day={"n": rec["day"].get("n"), "acc": {k: dump_num(v) for k, v in sorted(rec["day"]["acc"].items())},
                    **({"light": dict(rec["day"]["light"])} if rec["day"].get("light") else {})})
    write(_fp(db, a, b), out)


def others(db, a) -> list:
    d = Path(db) / "Actors" / a / "rel"
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def knows(db, a, b) -> bool:
    r = load(db, a, b)
    return bool(r) and r["axes"]["bond"] > 0


# ── first meeting ───────────────────────────────────────────────────────────────────────────────
def fresh(day: int, label: str = None, seed: dict = None) -> dict:
    t = table()
    ax = {k: Fraction(t["first_meet"].get(k, 0)) for k in AXES}
    for k, v in ((t["labels"].get(label) or {}) if label else {}).items():
        ax[k] = Fraction(v)
    for k, v in (seed or {}).items():                  # an author's own numbers for this pair
        if k in AXES:
            ax[k] = _clamp(num(v))
    ax["bond"] = max(ax["bond"], Fraction(1))        # a kept pair knows each other — bond 0 is "no file"
    return {"axes": ax, "like_base": ax["like"], "label": label or "", "debts": [], "open": False,
            "last": None, "t_day": int(day), "since": int(day), "together": None, "day": {"n": None, "acc": {}}}


def meet(db, a, b, day: int, label: str = None, seed: dict = None):
    """A meets B — a pair file from now on. Never for the PC's own feelings (PC → anyone is not kept)."""
    if a == PC or a == b:
        return None
    r = load(db, a, b)
    if r is None:
        r = fresh(day, label, seed)
        res = None if label or "respect" in (seed or {}) else _job_respect(db, b)
        if res is not None:
            r["axes"]["respect"] = _clamp(res)
        if not label and not seed:                     # 6D.2 · a stranger meets with their faction's view in mind
            from .factions import first_meet_bias
            for ax, d in first_meet_bias(db, a, b).items():
                if ax in r["axes"]:
                    r["axes"][ax] = _clamp(r["axes"][ax] + d)
            r["like_base"] = r["axes"]["like"]
            r["axes"]["bond"] = max(r["axes"]["bond"], Fraction(1))
        save(db, a, b, r)
    return r


# ── time (4.9 · 4.10) ───────────────────────────────────────────────────────────────────────────
def _clamp(x):
    return max(Fraction(0), min(Fraction(100), x))


def tick(rec, to_day: int) -> dict:
    """Step the pair through every day boundary from rec["t_day"] to `to_day` (in place). Day d's rules use
    whether they were together ON day d; trust and respect only move by events."""
    t = table()["time"]
    ax = rec["axes"]
    high, grace, floor, low_step, high_step = t["high"], t["bond_grace_days"], Fraction(t["bond_floor"]), num(t["bond_decay"]), num(t["high_fade"])
    together, first = rec.get("together"), rec["together"] if rec.get("together") is not None else rec.get("since", 0)
    for d in range(int(rec["t_day"]), int(to_day)):
        was = (ax["bond"], ax["fear"], ax["like"], ax["resent"])
        met = together == d
        apart = d - first   # a fixed anchor:
        # counted from where the walk started, a 10-day catch-up and ten 1-day steps would disagree
        if not met and (ax["bond"] > high or apart >= grace):
            ax["bond"] = max(floor, ax["bond"] - (low_step if ax["bond"] <= high else high_step))
        ax["fear"] = _clamp(ax["fear"] - t["fear_decay"])
        if not met and ax["like"] > high:
            ax["like"] = _clamp(ax["like"] - t["high_fade"])
        elif ax["like"] != rec["like_base"] and not (met and rec.get("heart") and ax["like"] > rec["like_base"]):   # TRUEHEART · lovers who share the day do not drift
            step = min(Fraction(t["like_return"]), abs(ax["like"] - rec["like_base"]))
            ax["like"] += step if ax["like"] < rec["like_base"] else -step
        if rec.get("open"):
            ax["resent"] = _clamp(ax["resent"] + t["resent_open_grow"])
        else:
            ax["resent"] = _clamp(ax["resent"] - t["resent_closed_fade"])
        # SIAMFIX 12-29 · a day that moved nothing, past the grace and past the last day together, is every later day too
        if apart >= grace and (together is None or d > together) and was == (ax["bond"], ax["fear"], ax["like"], ax["resent"]):
            break
    rec["t_day"] = max(int(rec["t_day"]), int(to_day))
    return rec


# ── events (4.8) ────────────────────────────────────────────────────────────────────────────────
def _scaled(axis, d):
    sp = (table().get("speed") or {}).get(axis)
    if sp:
        d = d * num(sp["up"] if d > 0 else sp["down"])
    return d


def _slowed(axis, old, d):
    """TRUEHEART 12-27 · the higher it stands, the less a rise counts (relations.json slow) — walked band by band, so six
    small kindnesses and one big one land on the same number."""
    t = table().get("slow") or {}
    if d <= 0 or axis not in (t.get("axes") or ()):
        return d
    at, left = Fraction(old), Fraction(d)
    for top, x in t["bands"]:
        x = num(x)
        if at >= top:
            continue
        take = min(left, (top - at) / x)
        at, left = at + take * x, left - take
        if left <= 0:
            break
    return at - Fraction(old)


def _move(rec, ev, day, scale, ax_scale=None, hooks=None, spd=None) -> dict:
    t = table()
    if rec["day"].get("n") != day:
        rec["day"] = {"n": day, "acc": {}}
    cap = Fraction(t["day_cap"])
    moved = {}
    for axis, step in ev["d"].items():
        d = _scaled(axis, Fraction(t["steps"][step]) if step in t["steps"] else num(step)) * scale
        if ax_scale:                            # 5D · who they are scales how much it moves them (persona.rel_scale)
            d = d * ax_scale(axis)
        acc = rec["day"]["acc"].get(axis, Fraction(0))
        sx = spd(axis, d) if spd else Fraction(1)   # UNLK · an unlock's speed — the day's cap moves with it (×2 is felt)
        d = d * sx
        if not ev.get("cap_exempt"):            # one big event is not the spam the cap is there for
            d = max(-cap * sx - acc, min(cap * sx - acc, d))
        old = rec["axes"][axis]
        new = _clamp(old + (d if ev.get("cap_exempt") else _slowed(axis, old, d)))
        rec["day"]["acc"][axis] = acc + (d if new != old else 0)      # the day's cap counts what happened, not what was left of it
        rec["axes"][axis] = new
        if new != old:
            moved[axis] = new - old
    if hooks is not None and rec["axes"]["fear"] > hooks:   # 5F · …and their fear has a lower ceiling (v1 fear_cap_of); submission untouched
        moved["fear"] = moved.get("fear", Fraction(0)) + hooks - rec["axes"]["fear"]
        rec["axes"]["fear"] = hooks
    if scale == 1:              # the cause belongs to the one it happened to — a witness's share is not a grudge of
        if ev.get("opens"):     # their own (dry run 10-02: the boy who SAW the PC threaten the guard held an open
            rec["open"] = True  # grudge against the PC that grew every day, for ever)
        if ev.get("closes"):
            rec["open"] = False
    return moved


def apply(db, frm: str, to: str, ev_id: str, day: int, turn: int, why: str = "", witnesses=(), scale=1) -> dict:
    """`frm` feels the event `ev_id` that `to` caused. Each witness (an NPC in the scene, not frm/to) feels the
    same toward `to` × witness_x. Pairs that did not know each other meet first. → {who: {axis: delta}}."""
    ev = events()[ev_id]
    out = {}
    for who, scale in [(frm, Fraction(str(scale)))] + [(w, num(table()["witness_x"])) for w in witnesses if w not in (frm, to, PC)]:
        if who == PC:
            continue
        rec = meet(db, who, to, day)
        tick(rec, day)
        if ev.get("light"):                     # STATFREEZE 12-21 · a light talk event counts at most light_cap times a day per pair — beyond that, silent
            if rec["day"].get("n") != day:
                rec["day"] = {"n": day, "acc": {}, "light": {}}
            n_today = int((rec["day"].get("light") or {}).get(ev_id, 0))
            if n_today >= int(ev.get("light_cap", 2)):
                out[who] = {}
                continue
            rec["day"].setdefault("light", {})[ev_id] = n_today + 1
        from . import intim as IN
        moved = _move(rec, ev, day, scale, _persona_scale(db, who), IN.rel_hooks(db, who), _speed(db, who, to))
        if who == frm:                          # TRUEHEART 12-27 ง4 · a deep wound is remembered apart from the grudge's number
            if ev_id in table()["scar"]["by"]:
                rec["scar"] = {"n": int((rec.get("scar") or {}).get("n") or 0) + 1, "day": int(day), "mended": None}
            elif ev.get("closes") and rec.get("scar") and rec["scar"].get("mended") is None:
                rec["scar"]["mended"] = int(day)
        _bound(db, who, to, rec)
        rec["last"] = {"ev": ev_id, "turn": int(turn), "why": str(why or "")[:80], "seen": who != frm}
        save(db, who, to, rec)
        out[who] = moved
    return out


def _persona_scale(db, who):
    """None for someone with no persona file (not described = the table's numbers, never guessed)."""
    from . import persona as P
    if not P.has(db, who):
        return None
    p = P.load(db, who)
    return lambda axis: P.rel_scale(p, axis)


def _job_respect(db, b):
    """10.1 · a stranger's first respect for someone holding a job = the job's social status (None = no job)."""
    from . import jobs as J
    card = read(Path(db) / "Actors" / b / "identity.json", {}) or {}
    job = J.world_jobs(db).get(card.get("job")) if card.get("job") else None
    return J.respect_start(job) if job else None


def together(db, a, b, day: int, turn: int):
    """A and B shared a scene with words or deeds between them today — once a day this is time_together."""
    if a == PC:
        return None
    rec = meet(db, a, b, day)
    tick(rec, day)
    if rec.get("together") != day:
        _move(rec, events()["time_together"], day, Fraction(1), spd=_speed(db, a, b))
        _bound(db, a, b, rec)
        rec["together"] = day
        save(db, a, b, rec)
    return rec


_TICKED = {}            # CHRONICLE 12-29 · path → (stamp, day, rec) — day N+1 of a skip starts from day N, not from the file's day
_TICKED_MAX = 6000


def _dup(x):
    return {k: _dup(v) for k, v in x.items()} if isinstance(x, dict) else [_dup(v) for v in x] if isinstance(x, list) else x


def _at(db, a, b, day: int):
    """load + tick to `day`, remembering the last day reached for this version of the file (a write = a new stamp). Ticking
    is day by day, so stopping on the way gives the same numbers. Someone with unlocks is never remembered: their bounds
    are read live between the steps."""
    from .knows import _stamp
    fp = _fp(db, a, b)
    k, st = str(fp), _stamp(fp)
    if st is None:
        return None
    if (Path(db) / "Actors" / a / "unlocks.json").exists():
        rec = load(db, a, b)
        return tick(rec, day) if rec else None
    hit = _TICKED.get(k)
    rec = _dup(hit[2]) if hit and hit[0] == st and hit[1] <= int(day) else load(db, a, b)
    if not rec:
        return None
    tick(rec, day)
    if _stamp(fp) == st:
        while len(_TICKED) >= _TICKED_MAX:
            _TICKED.pop(next(iter(_TICKED), None), None)
        _TICKED[k] = (st, int(day), _dup(rec))
    return rec


def now(db, a, b, day: int):
    """The pair as of `day` — ticked in memory, never written (a read must not change bytes)."""
    rec = _at(db, a, b, day)
    return _bound(db, a, b, rec) if rec else None


def settle(db, a, b, day: int, lag: int = 0):
    """`now`, written back once the file is more than `lag` days behind — for a time skip only (6C ①: nothing saves a
    pair while days pass, so day 1,000 re-ticked every pair from day 0 — 3 years = 2.8M day steps, 60% of the skip;
    a write every day instead = 5,000 fsyncs). Ticking is day by day, so saving at any day d and ticking on later gives
    the same bytes as one catch-up."""
    raw = read(_fp(db, a, b))
    if raw and int(raw.get("t_day") or 0) >= int(day):
        return load(db, a, b)
    rec = _at(db, a, b, day)
    if rec:
        behind = int(day) - int(raw.get("t_day") or 0)
        _bound(db, a, b, rec)
        if behind > int(lag):
            save(db, a, b, rec)
    return rec


# ── words (4.7 · 4.12) ──────────────────────────────────────────────────────────────────────────
def word(axis: str, v) -> str:
    out = ""
    for lo, w in table()["axes"][axis]["bands"]:
        if num(v) >= lo:
            out = w
    return out


def salient(rec) -> list:
    """[(axis, word)] the Narrator hears — axes outside their plain range, farthest first, at most max_shown."""
    t = table()
    out = []
    for axis in AXES:
        lo, hi = t["axes"][axis]["plain"]
        v = rec["axes"][axis]
        dist = (lo - v) if v < lo else (v - hi) if v > hi else 0
        if dist > 0 and word(axis, v):
            out.append((dist, AXES.index(axis), axis))
    out.sort(key=lambda x: (-x[0], x[1]))
    return [(axis, word(axis, rec["axes"][axis])) for _d, _i, axis in out[:t["max_shown"]]]


def narrator_line(save_, a, b, day: int) -> str:
    """[R:ลีอา→เอเรน|แม่|ไว้ใจ·ขุ่นเคือง] · bond 0 / no file → "ไม่รู้จัก" in so many words (a blank lets the
    Narrator play them as friends — 4.12). GROW B · the role and the heart side by side: [R:เนบิวล่า→กัส|ลูกน้อง ·
    คนรัก (ปิดเป็นความลับ)|ผูกพัน·ชอบมาก]."""
    rec = now(save_.db, a, b, day)
    head = f"[R:{save_.name(a)}→{save_.name(b)}|"
    if not rec or rec["axes"]["bond"] <= 0:
        return head + table()["unknown_word"] + "]"
    words = [w for _a, w in salient(rec)] or [word("bond", rec["axes"]["bond"])]
    role, heart = role_of(rec, save_.db), heart_words(rec, save_.db)
    h = heart_of(rec, save_.db)                        # TRUEHEART 12-27 ฉ9 · a lover or spouse is that first; the old role is their work together
    if role and h and (heart_row(save_.db, h["id"]) or {}).get("close"):
        role, heart = heart, f"งาน: {role}"
    who = " · ".join(x for x in (role, heart) if x)
    return head + "|".join(x for x in (who, "·".join(words)) if x) + "]"


def auditor_line(save_, a, b, day: int) -> str:
    rec = now(save_.db, a, b, day)
    if not rec or rec["axes"]["bond"] <= 0:
        return f"{a}→{b}: {table()['unknown_word']}"
    ws = " ".join(f"{table()['axes'][ax]['label']}={word(ax, rec['axes'][ax]) or 'ไม่มี'}" for ax in AXES)
    role, h = role_of(rec, save_.db), heart_of(rec, save_.db)
    return (f"{a}→{b}: " + ws + (f" ({role})" if role else "") + (f" heart={h['id']}" if h else "")
            + (" · ต้นเหตุแค้นยังค้าง" if rec.get("open") else ""))


def author_view(db, a, b, day: int) -> dict:
    rec = now(db, a, b, day)
    if not rec:
        return {}
    return {"label": role_of(rec, db),                  # a list: a JSON object's key order is not kept (jsonify sorts)
            "heart": heart_of(rec, db),
            "axes": [{"axis": ax, "v": dump_num(rec["axes"][ax]), "word": word(ax, rec["axes"][ax])} for ax in AXES],
            "open": bool(rec.get("open")), "last": rec.get("last")}


# ── GROW B (10-17) · the heart: a pair's love status, apart from the role label ─────────────────────────────────
# เจ้านาย 10-17: one `label` per pair could not hold "ลูกน้อง" AND "คนรัก" — a heart written over the role made the
# Narrator forget she is still his captain. data/npc/hearts.json (rulebook kind `hearts`: a world adds or changes rows).
def hearts(db=None) -> dict:
    """The heart table: {slack, start, hearts: {id: row}, ask_words} — default ⊕ World/rules/hearts.json."""
    from . import rulebook as RB
    return RB.get(db, "hearts")


def heart_of(rec, db=None):
    """The pair's heart {id, words, since_day, turn, by} or None. A save made before GROW kept "คู่ครอง" (or any heart
    id the author typed) in the role label — read as the heart, nothing rewritten."""
    if not rec:
        return None
    h = rec.get("heart")
    if isinstance(h, dict) and h.get("id"):
        return h
    lab = str(rec.get("label") or "").strip()
    if lab and lab in (hearts(db).get("hearts") or {}):
        return {"id": lab, "words": "", "since_day": rec.get("since", 0), "turn": None, "by": "legacy"}
    return None


def role_of(rec, db=None) -> str:
    """The role label alone — a heart id kept in the old label slot is the heart's, not the role's."""
    lab = str((rec or {}).get("label") or "").strip()
    return "" if lab in (hearts(db).get("hearts") or {}) else lab


def labels_has(lab) -> bool:
    return bool(lab) and lab in table()["labels"]


def heart_row(db, hid):
    return (hearts(db).get("hearts") or {}).get(hid)


def heart_words(rec, db=None) -> str:
    """What the Narrator reads: the id, and the pair's own words when there are some — "คนรัก (ปิดเป็นความลับ)"."""
    h = heart_of(rec, db)
    if not h:
        return ""
    w = str(h.get("words") or "").strip()
    return f"{h['id']} ({w})" if w and w != h["id"] else h["id"]


def scar_says(db, a, b, rec, day: int) -> str:
    """'' = nothing between `a` and loving `b` · else why not yet: someone who was hurt deeply loves only after the one who did it
    owned up and made it right (make_amends), and time passed — and some never do (who they are · how many times)."""
    s = (rec or {}).get("scar")
    if not s:
        return ""
    t = table()["scar"]
    if int(s.get("n") or 0) >= int(t["never_n"]) or (a != PC and load_agree(db, a) < int(t["never_agree"])):
        return "this is not forgiven, whatever the body wants"
    if s.get("mended") is None:
        return "what was done to them was never made right"
    return "" if int(day) - int(s["mended"]) >= int(t["days"]) else "it was made right only days ago"


def load_agree(db, a) -> int:
    from . import persona as PS
    return PS.load(db, a)["axes"]["agree"]


def heart_check(save_, a, b, hid, day: int, why: str = "") -> tuple:
    """Can A's heart toward B become `hid` now? → (None, target) ok · (reason, target) refused. `hid` "none" = the
    current heart's exit. The gate is A's axes toward B: below it by at most `slack` passes only with a `why` (the
    story carried them there); farther, or a way the table has no road for, is refused — a stranger does not become
    a spouse in one turn, and nothing is locked for ever (เจ้านาย 10-17: slack 20)."""
    t = hearts(save_.db)
    rows = t.get("hearts") or {}
    rec = now(save_.db, a, b, day)
    cur = heart_of(rec, save_.db)
    if hid == "none":
        if not cur:
            return "there is no heart to end", None
        hid = (rows.get(cur["id"]) or {}).get("exit") or "none"
        return None, hid
    row = rows.get(hid)
    if row is None:
        return f"unknown heart {hid!r} (one of: {', '.join(rows)})", None
    if cur and cur["id"] == hid:
        return f"{a}→{b} is already {hid}", None
    road = (rows.get(cur["id"]) or {}).get("to") or [] if cur else t.get("start") or []
    if hid not in road:
        return (f"{cur['id'] if cur else 'no heart'} → {hid} is not a way the table has (from here: "
                f"{', '.join(road) or 'none'})"), None
    if row.get("mature"):
        from . import intim as IN
        if not IN.mature(save_) or not all(IN.adult(save_, x, int(day) * 1440) for x in (a, b)):
            return f"{hid} needs the mature layer and two adults", None
    if row.get("close"):                       # TRUEHEART 12-27 ง4 · desire may live beside a grudge; love does not start there
        no = scar_says(save_.db, a, b, rec, day)
        if no:
            return f"{a}→{b}: {no}", None
    gap = 0
    ax = (rec or {}).get("axes") or {}
    for axis, lo in (row.get("gate") or {}).items():
        gap = max(gap, float(num(lo) - num(ax.get(axis, 0))))
    if gap <= 0:
        return None, hid
    if gap <= float(t.get("slack", 0)) and str(why or "").strip():
        return None, hid
    return (f"{a}→{b} is {gap:g} short of {hid} ({', '.join(f'{k}≥{v}' for k, v in (row.get('gate') or {}).items())})"
            + ("" if gap > float(t.get("slack", 0)) else " — give the story's reason in `why` if it carried them there")), None


def set_heart(db, a, b, hid, words: str, day: int, turn, by: str) -> dict:
    """Write A's heart toward B (`hid` "none" = drop it). The heart's `base` lifts the like A returns to (a lover's
    liking no longer ebbs back to a stranger's). → the pair record. Never for the PC's own heart."""
    if a == PC:
        return None
    rec = meet(db, a, b, day)
    if rec is None:
        return None
    tick(rec, day)
    if role_of(rec, db) == "" and rec.get("label"):
        rec["label"] = ""                              # the old heart in the role slot moves to the heart
    if hid in (None, "none"):
        rec.pop("heart", None)
    else:
        rec["heart"] = {"id": hid, "words": str(words or "").strip()[:60], "since_day": int(day),
                        **({"turn": int(turn)} if turn is not None else {}), "by": by}
        for axis, v in ((heart_row(db, hid) or {}).get("base") or {}).items():
            if axis == "like":
                rec["like_base"] = max(rec["like_base"], num(v))
    save(db, a, b, rec)
    return rec


def heart_toward(db, a, b):
    """A's heart toward B right now (no tick — the heart does not move with time)."""
    return heart_of(load(db, a, b), db)
