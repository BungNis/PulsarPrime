"""v2 phase 6 · 6B — the central schedule: everything that "will happen later" in one table (docs/plans/v2 เฟส 6 · โลก 6B).

    Schedule/active/<id>.json        one card per file — a card that changes state never rewrites another
    Schedule/archive/<bucket>.jsonl  done · expired · cancelled cards, moved out a few days later (bucket = 30 game days)
    data/world/schedule.json         kinds (near · grace) · units · word granularity · the anti-clutter numbers
    World/rules/schedule.json        a world's own numbers over those

A card: {id, kind: promise|deadline|beat|arrival, owner, what, due_min, window?, grace_min, knows{pc, chars[]},
         on_due{via, text}, source: author|appt|propose|machine, state: set|done|expired|cancelled, log[], created}
⭐ `due_min` (an absolute game minute) is the ONE truth (lesson deadline_subday) — the day is computed, never stored.

Two more kinds are READ, never stored — a stored copy of a clock another system keeps is the second clock that goes
stale (lesson showrunner_finish · plan 6B.2 ⚠️):
    process     a wound's next stage (body) · a pregnancy at term (intim) · a shop's next restock (items) — each from
                the very function that system walks; a test walks the system and checks the change lands at that minute
    recurring   the world calendar's repeating days (World/calendar.json `recurring`) — the next occurrence, derived

Three ways a card is born (6B.3): ① a promise said in the scene → label `appt{op:new}`, written BEFORE the Narrator
writes (the unit is a label {n, unit} the machine converts — v1 set "check the dining room" as 3 days) · ② the machine's
own processes (above) · ③ the Auditor PROPOSES one (`appt{op:propose}`) and the machine applies the anti-clutter rules.
A due card is PLACED by the Auditor (when · how it reaches the scene) or deferred within its grace — past the grace the
machine forces it into the beats. Nothing here invents an arrival: the prompt has no "someone arrives" (event_days_only).
"""
import hashlib
import json
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "world"
KINDS_STORED = ("promise", "deadline", "beat", "arrival")
DONE_STATES = ("done", "expired", "cancelled")


class ScheduleError(Exception):
    pass


def table(db=None) -> dict:
    t = json.loads((DATA / "schedule.json").read_text(encoding="utf-8"))
    if db is not None:
        over = read(Path(db) / "World" / "rules" / "schedule.json", {}) or {}
        for k, v in over.items():
            if k != "schema":
                t[k] = v
    return t


# ── the cards ───────────────────────────────────────────────────────────────────────────────────
def _dir(db) -> Path:
    return Path(db) / "Schedule" / "active"


def _fp(db, cid: str) -> Path:
    return _dir(db) / f"{cid}.json"


def active(db) -> dict:
    d = _dir(db)
    if not d.is_dir():
        return {}
    out = {}
    for fp in sorted(d.glob("*.json")):
        c = read(fp)
        out[c["id"]] = c
    return out


def get(db, cid: str):
    return read(_fp(db, cid))


def save_card(db, card: dict):
    write(_fp(db, card["id"]), card)


def new_id(db, turn: int, prefix: str = "s") -> str:
    have = set(active(db))
    n = 1
    while f"{prefix}{int(turn)}_{n}" in have or _fp(db, f"{prefix}{int(turn)}_{n}").exists():
        n += 1
    return f"{prefix}{int(turn)}_{n}"


def log(card: dict, now_min: int, turn: int, ev: str, note: str = ""):
    card.setdefault("log", []).append({"t_min": int(now_min), "turn": int(turn), "ev": ev, **({"note": note} if note else {})})


def _u(seed: str, *parts) -> float:
    h = hashlib.sha256("|".join(str(p) for p in (seed,) + parts).encode("utf-8")).digest()[:8]
    return int.from_bytes(h, "big") / 2 ** 64


def to_min(now_min: int, n, unit: str, at=None, db=None) -> int:
    """{n, unit} (+ optional `at` = a clock time "HH:MM" or minutes of the day) → the absolute minute. With `at`, the
    card lands at that time of the day the span reaches ("in 1 day at 12:00" = tomorrow noon, not 24 h from now)."""
    t = table(db)
    unit = t["unit_words"].get(str(unit), str(unit))
    if unit not in t["units"]:
        raise ScheduleError(f"unknown unit {unit!r}")
    try:
        n = float(n)
    except (TypeError, ValueError):
        raise ScheduleError(f"n must be a number, got {n!r}")
    if n < 0:
        raise ScheduleError("n < 0")
    due = int(now_min) + int(round(n * t["units"][unit]))
    if at is not None and at != "":
        if isinstance(at, str) and ":" in at:
            hh, mm = at.split(":", 1)
            m = int(hh) * 60 + int(mm)
        else:
            m = int(at)
        if not 0 <= m < 1440:
            raise ScheduleError(f"at {at!r} is not a time of day")
        day = due // 1440 if unit not in ("minute", "hour") else due // 1440
        due = day * 1440 + m
        if due <= int(now_min):
            due += 1440
    return due


def create(db, *, kind: str, owner: str, what: str, now_min: int, turn: int, due_min=None, window=None, grace_min=None,
           cond=None, knows=None, on_due=None, source: str = "machine", seed: str = "", cid: str = None, sort: str = None) -> dict:
    """A new card. No time and no condition = refused HERE (plan 6B.1 — not a warning later)."""
    t = table(db)
    if kind not in KINDS_STORED:
        raise ScheduleError(f"kind {kind!r} is not stored (process/recurring are read live)")
    if due_min is None and not window and not cond:
        raise ScheduleError("a card needs a time (due_min / window) or a condition")
    if not str(what or "").strip():
        raise ScheduleError("a card needs what")
    card = {"id": cid or new_id(db, turn), "kind": kind, "owner": owner, "what": str(what)[:120], "source": source,
            "state": "set", "grace_min": int(t["kinds"][kind]["grace_min"] if grace_min is None else grace_min),
            "knows": {"pc": bool((knows or {}).get("pc")), "chars": sorted(set((knows or {}).get("chars") or []))},
            "on_due": dict(on_due or {}), "created": {"t_min": int(now_min), "turn": int(turn)}, "log": []}
    if sort:
        card["sort"] = sort                              # LORDFIX 12-29 · fate | duty | meet (beat/types/appt.py)
    if window:
        a, b = int(window[0]), int(window[1])
        if b < a:
            raise ScheduleError("window ends before it starts")
        card["window"] = [a, b]
        card["due_min"] = a + int((b - a) * _u(seed, "window", card["id"]))   # picked ONCE, kept (6B.3 — never re-rolled)
    elif due_min is not None:
        card["due_min"] = int(due_min)
    if cond:
        card["cond"] = dict(cond)
    log(card, now_min, turn, "set", source)
    save_card(db, card)
    return card


def status(card: dict, now_min: int, db=None) -> str:
    """set · near · due · over (past its grace, not placed) · done · expired · cancelled — live, from due_min."""
    if card.get("state") in DONE_STATES:
        return card["state"]
    due = card.get("due_min")
    if due is None:
        return "set"
    left = int(due) - int(now_min)
    t = table(db)
    if left > 0:
        return "near" if left <= int(t["kinds"][card["kind"]]["near_min"]) else "set"
    return "due" if -left <= int(card.get("grace_min") or 0) else "over"


def left_words(left_min: int, db=None) -> str:
    """The words a character could say about how long is left — the unit picked AFTER rounding (1,432 min is
    '1 วัน', not '24 ชั่วโมง' — the v1 deadline_subday edge) · beyond far_days: 'อีกนาน' (no number to spoil)."""
    t = table(db)
    w = t["words_th"]
    left = int(left_min)
    if left <= 0:
        return w["due"]
    if left >= int(t["far_days"]) * 1440:
        return w["far"]
    if left < 90:
        return w["min"].format(n=max(1, left))
    h = round(left / 60)
    if h < 24:
        return w["hour"].format(n=max(1, h))
    d = round(left / 1440)
    if d < 7:
        return w["day"].format(n=max(1, d))
    return w["week"].format(n=max(1, round(left / 10080)))


def similar(a: str, b: str, ratio: float) -> bool:
    """Two cards about the same thing (anti-clutter ② · ⑤): character trigrams, Jaccard ≥ ratio — word splitting does not
    work on Thai (lesson cdtracker: a 27-character beat name was one 'word')."""
    g = lambda s: {s[i:i + 3] for i in range(max(0, len(s) - 2))} if s else set()
    x, y = g(str(a).strip().lower()), g(str(b).strip().lower())
    if not x or not y:
        return False
    return len(x & y) / len(x | y) >= ratio


def same_as(db, owner: str, what: str) -> dict | None:
    t = table(db)
    for c in active(db).values():
        if c.get("state") not in DONE_STATES and c.get("owner") == owner and similar(c["what"], what, float(t["same_ratio"])):
            return c
    return None


def finish(db, cid: str, state: str, now_min: int, turn: int, note: str = ""):
    c = get(db, cid)
    if c is None or c.get("state") in DONE_STATES:
        return None
    c["state"] = state
    log(c, now_min, turn, state, note)
    save_card(db, c)
    return c


PLACED_MAX = 3          # turns a story beat may stand "placed" without a yes from the page


def place(db, cid: str, now_min: int, turn: int, note: str = ""):
    """PLOTFIX 12-26 · a story beat the plan put in this turn. The plan is not the page (live ติดเกาะ T11: "crash" was closed
    while the plane only tilted), so the card stays open until the next turn's Auditor has read the prose. Placed
    PLACED_MAX times = closed."""
    c = get(db, cid)
    if c is None or c.get("state") in DONE_STATES:
        return None
    n = int((c.get("placed") or {}).get("n") or 0) + 1
    if n > PLACED_MAX:
        return finish(db, cid, "done", now_min, turn, note or "placed")
    c["placed"] = {"turn": int(turn), "n": n}
    log(c, now_min, turn, "placed", note)
    save_card(db, c)
    return c


def move(db, cid: str, due_min: int, now_min: int, turn: int, why: str = "", what: str = None):
    """A new time — and, when the same thing is said again, its new words (the card must not keep saying 'noon' at 15:00)."""
    c = get(db, cid)
    if c is None or c.get("state") in DONE_STATES:
        return None
    log(c, now_min, turn, "moved", f"{c.get('due_min')}→{int(due_min)}" + (f" · {why}" if why else ""))
    c["due_min"] = int(due_min)
    if what and str(what).strip():
        c["what"] = str(what)[:120]
    save_card(db, c)
    return c


def archive(db, now_min: int) -> list:
    """Cards finished more than archive_after_days ago leave active/ for archive/ (anti-clutter ⑥)."""
    t = table(db)
    keep = int(t["archive_after_days"]) * 1440
    moved = []
    for c in active(db).values():
        if c.get("state") not in DONE_STATES:
            continue
        end = max([int(x["t_min"]) for x in c.get("log") or [] if x.get("ev") in DONE_STATES] or [int(now_min)])
        if int(now_min) - end < keep:
            continue
        if c["id"].startswith("pb_"):                        # SIAMFIX 12-29 · a long skip put a beat's card away before the plot had read it: "near" for good
            from . import plot as PL
            if PL.has_plot(db) and c["id"][3:] in PL.load_beats(db) and PL.state_of(PL.load_state(db), c["id"][3:]) not in PL.DECIDED:
                continue
        bucket = Path(db) / "Schedule" / "archive" / f"d{(int(c.get('due_min') or end) // 1440) // 30 * 30:05d}.jsonl"
        bucket.parent.mkdir(parents=True, exist_ok=True)
        with open(bucket, "a", encoding="utf-8") as f:
            f.write(json.dumps(c, ensure_ascii=False, sort_keys=True) + "\n")
        _fp(db, c["id"]).unlink(missing_ok=True)
        moved.append(c["id"])
    return moved


# ── read live: processes and the calendar's repeating days ─────────────────────────────────────────
def _wound_rows(save, aid: str, now_min: int, view: str) -> list:
    from . import body as B
    bd = B.load(save.db, aid)
    out = []
    order = [st for st, _th, _at in B.wound_table()["stages"]]
    ats = {st: at for st, _th, at in B.wound_table()["stages"]}
    for w in bd["wounds"]:
        if w.get("permanent") or (view == "player" and aid == PC and w.get("known") is False):
            continue
        cur = B.stage_of(w, now_min)
        if cur == "healed" or int(w.get("infect") or 0) >= 2:
            continue                                   # healed · an infected wound does not close (no time to promise)
        nxt = order[order.index(cur) + 1] if order.index(cur) + 1 < len(order) else None
        if not nxt:
            continue
        open_slow = bool((B.wtype(w["type"]) or {}).get("open")) and not w.get("treat")
        from fractions import Fraction
        span = Fraction(str(ats[nxt])) * int(w["heal_min"]) * (2 if open_slow else 1)
        at = int(w["since_min"]) + int(-(-span // 1))      # the first whole minute the stage function says nxt
        part = (B.parts().get(w["part"]) or {}).get("th", w["part"])
        th = {"healing": "เริ่มสมาน", "closing": "ใกล้หาย", "healed": "หาย"}.get(nxt, nxt)
        out.append({"id": f"proc:wound:{aid}:{w['id']}", "kind": "process", "owner": aid, "virtual": True,
                    "what": f"แผลที่{part}{th}", "due_min": at, "src": "body", "stage": nxt,
                    "progress": round(min(1.0, (int(now_min) - int(w["since_min"])) / max(1, at - int(w["since_min"]))), 3),
                    "knows": {"pc": aid == PC, "chars": [aid]}})
    return out


def processes(save, now_min: int, view: str = "player") -> list:
    """The clocks other systems keep, as rows of the table — computed from the same functions those systems walk.
    player view: the PC's own (wounds it knows of) · author view: everyone's, and the shops."""
    out = []
    people = [PC] if view == "player" else [PC] + save.npcs()
    for aid in people:
        out += _wound_rows(save, aid, now_min, view)
    from . import intim as IN
    for aid in people:
        p = IN.pregnancy(save.db, aid)
        if p:
            out.append({"id": f"proc:birth:{aid}", "kind": "process", "owner": aid, "virtual": True, "src": "intim",
                        "what": f"{save.name(aid)}ครบกำหนดคลอด", "due_min": int(p["due"]),
                        "progress": round(min(1.0, (int(now_min) - int(p["at"])) / max(1, int(p["due"]) - int(p["at"]))), 3),
                        "knows": {"pc": aid == PC, "chars": [aid]}})
    if view == "author":
        from . import items as I
        for owner in [f"place:{p}" for p in save.places] + save.npcs():
            if not I.has_box(save.db, owner):
                continue
            shop = (read(I.box_fp(save.db, owner), {}) or {}).get("shop") or {}
            for r in shop.get("restock") or []:
                last = int((shop.get("last") or {}).get(r["k"], 0))
                nxt = (last + max(1, int(r.get("every_days", 1)))) * 1440
                while nxt <= int(now_min):                  # the next day the shop WOULD refill if touched (catch-up)
                    nxt += max(1, int(r.get("every_days", 1))) * 1440
                out.append({"id": f"proc:restock:{owner}:{r['k']}", "kind": "process", "owner": owner, "virtual": True,
                            "src": "items", "what": f"เติมของ {r['k']}", "due_min": nxt, "knows": {"pc": False, "chars": []}})
    return out


def recurring(save, now_min: int) -> list:
    """World/calendar.json `recurring`: [{id, what, every: week|day, dow?, at: "HH:MM", place?}] → the next occurrence."""
    from . import routine as R
    cal = R.calendar(save.db)
    out = []
    for r in cal.get("recurring") or []:
        at = r.get("at") or "00:00"
        m = int(at.split(":")[0]) * 60 + int(at.split(":")[1])
        day = int(now_min) // 1440
        for d in range(day, day + 8 if r.get("every") == "week" else day + 2):
            if r.get("every") == "week" and (d + int(cal.get("week_start", 0))) % 7 != int(r.get("dow", 0)):
                continue
            if d * 1440 + m + int(r.get("for_min", 0)) > int(now_min):
                out.append({"id": f"rec:{r['id']}:{d}", "kind": "recurring", "owner": "world", "virtual": True,
                            "what": r["what"], "due_min": d * 1440 + m, "place": r.get("place"), "src": "calendar",
                            "for_min": int(r.get("for_min", 0)), "knows": {"pc": True, "chars": []}})
                break
    return out


def upcoming(save, now_min: int, view: str = "player", limit: int = None) -> list:
    """Every row the screen and the prompts read — ONE builder (lesson whenbar: never a second set of numbers).
    player view: only what the PC knows (a beat the player has not learned stays hidden) · nearest first."""
    rows = []
    for c in active(save.db).values():
        if c.get("state") in DONE_STATES:
            continue
        if view == "player" and not (c.get("knows") or {}).get("pc"):
            continue
        rows.append(dict(c, virtual=False))
    rows += [r for r in processes(save, now_min, view) if view == "author" or r["knows"]["pc"]]
    rows += recurring(save, now_min)
    for r in rows:
        r["left_min"] = int(r["due_min"]) - int(now_min) if r.get("due_min") is not None else None
        r["status"] = status(r, now_min, save.db) if not r.get("virtual") else ("due" if (r["left_min"] or 0) <= 0 else "set")
        r["words"] = left_words(r["left_min"], save.db) if r["left_min"] is not None else ""
    rows.sort(key=lambda r: (r["due_min"] if r.get("due_min") is not None else 1 << 60, r["id"]))
    return rows[:limit] if limit else rows


def keywords(what: str) -> tuple:
    """For a forced card: pieces of its own words the beats must hold (forced_into_plan) — 4-character pieces, Thai has
    no spaces to split on."""
    w = str(what or "").strip()
    return tuple(dict.fromkeys(w[i:i + 4] for i in range(0, max(1, len(w) - 3), 2))) or (w,)


# ── the turn's tick (①) ───────────────────────────────────────────────────────────────────────────
def tick(save, now_min: int, turn: int, record=None) -> dict:
    """What the turn must know: cards due now (the Auditor places them, or defers within grace) · cards past their grace
    (placed by the machine this turn — or, for a deadline, expired) · a card first seen near (logged once)."""
    out = {"due": [], "force": [], "expired": [], "near": [], "placed": []}
    for c in active(save.db).values():
        st = status(c, now_min, save.db)
        evs = {x.get("ev") for x in c.get("log") or []}
        if c.get("placed") and st not in DONE_STATES:
            if int(turn) - int(c["placed"]["turn"]) > PLACED_MAX:      # asked, never answered: the story moved on
                finish(save.db, c["id"], "done", now_min, turn, "placed, not questioned")
            else:
                out["placed"].append(c)
            continue
        if st == "near" and "near" not in evs:
            log(c, now_min, turn, "near")
            save_card(save.db, c)
            out["near"].append(c["id"])
        elif st == "due":
            out["due"].append(c)
        elif st == "over":
            if c["kind"] == "deadline":
                finish(save.db, c["id"], "expired", now_min, turn, "เลยกำหนด")
                out["expired"].append(c)
            else:
                out["force"].append(c)
    moved = archive(save.db, now_min)
    if record and (out["near"] or out["due"] or out["force"] or out["expired"] or moved):
        record({"tag": "v2_schedule", "turn": turn, "near": out["near"], "due": [c["id"] for c in out["due"]],
                "force": [c["id"] for c in out["force"]], "expired": [c["id"] for c in out["expired"]], "archived": moved})
    return out


# ── the older test saves: the author's v1-shape appointments → cards, once ───────────────────────────
def seed_from_v1(db, now_min: int = 0) -> list:
    """Schedule/schedule.json {"events": [{id, title, day, summary}]} (day = the story day it falls due, 1-based on
    screen — the v1 author_schedule off-by-one: the engine's day 0 is the screen's day 1) → deadline cards at the
    start of that day. Runs once (a marker); the PC knows its own errand."""
    root = Path(db) / "Schedule"
    if (root / "seeded_v1.json").exists() or not (root / "schedule.json").exists():
        return []
    made = []
    for e in (read(root / "schedule.json", {}) or {}).get("events") or []:
        if e.get("id") and e.get("day") is not None and not _fp(db, e["id"]).exists():
            made.append(create(db, kind="deadline", owner=(e.get("cast") or [PC])[0], what=e.get("title") or e["id"],
                               now_min=now_min, turn=0, due_min=(int(e["day"]) - 1) * 1440, cid=e["id"], source="author",
                               knows={"pc": True, "chars": list(e.get("cast") or [PC])},
                               on_due={"via": "any", "text": e.get("summary") or ""})["id"])
    write(root / "seeded_v1.json", {"made": made})
    return made


# ── the screen (6B.6 · the clock on the top edge · the 🌍 pane's clock and plot tabs) ─────────────────
def screen(db, now_min: int, view: str = "player") -> dict:
    """Read-only. The clock, the date in the world's words, and the table — from the SAME builders the prompts read
    (upcoming · worldcal · build.daypart): the screen never computes a second number (whenbar)."""
    from .scene import Save
    from . import worldcal as WC
    from .prompt.build import daypart
    save = Save(db)
    now_min = int(now_min)
    day, m = divmod(now_min, 1440)
    rows = upcoming(save, now_min, view)
    marks = {}
    for r in rows:
        if r.get("due_min") is not None and r.get("kind") != "process":
            marks.setdefault(int(r["due_min"]) // 1440, []).append(r["what"])
    month = [{"day": d, "dom": dom, "today": d == day, "past": d < day, "marks": marks.get(d, [])}
             for d, dom in WC.month_days(db, day)]
    keep = ("id", "kind", "what", "due_min", "left_min", "words", "status", "virtual", "progress", "owner", "source", "knows", "place")
    return {"ok": True, "view": view, "now_min": now_min, "time": f"{m // 60:02d}:{m % 60:02d}", "daypart": daypart(m),
            "date": WC.date_of(db, day), "month": month, "week": WC.week_short(db),
            "rows": [{k: r.get(k) for k in keep if r.get(k) is not None} for r in rows]}
