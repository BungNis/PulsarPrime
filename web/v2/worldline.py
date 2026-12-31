"""WORLDLINE 12-29 — what the wider world is about to do, and what became of it (docs/plans/แผนเส้นเวลาโลก (WORLDLINE 12-29).md).

    World/worldline.json  {"base": earth|canon|own, "until": iso, "diverged": iso|"", "asleep": bool, "last": minute,
        "forces":   [{id, who, wants, means[], limits[], state: active|resting|ended}],
        "standing": [{id, text, on: true|false|null, since, by, cuts_news?}]          what is true of the world now, until replaced
        "names":    [{id, name, alive: true|false|null}]                              people who act and have no card
        "events":   [{id, when{from, to, precision}, after[], where, near, what, by, doers[], needs[{id, on, inferred?}],
                      sets[{id, on, text?, inferred?}], reach: public|limited|secret, src{kind, link}, status, result?, why?}]
        "deeds":    [{day, text, touch[]}]    "mail": [{e, due}]}
    Prompts/v2/Worldline/judge.txt

No file = nothing here runs and no prompt grows. A date never settles anything alone: an untouched event whose needs hold happens by
code; one that play has touched, or that code cannot vouch for, is judged by a model; one whose need is false can never "happen". The
events stand in ONE queue by date: what one result gives birth to is settled before anything later. Past the cap of calls the rest is
left `undecided` and no news of it is written. What needs the PC is a card of the schedule, never forced on a scene from here.
"""
import hashlib
import json
import re
import threading
from datetime import date, timedelta
from pathlib import Path

from .scene import read, write, PC

FP = ("World", "worldline.json")
PROMPT = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Worldline" / "judge.txt"
OPEN, DONE = ("plan", "undecided"), ("happened", "altered", "stopped", "lapsed")
CALLS_MAX, BATCH_MAX, TRIES_MAX, DELAYS_MAX, GEN_MAX = 6, 6, 3, 2, 4
DEEDS_KEEP, TEXT = 40, 200
_LOCK = threading.RLock()                                 # a turn's deed and the background settling never write over each other
LISTS = ("forces", "standing", "names", "events", "deeds", "mail")


# ── the file ────────────────────────────────────────────────────────
def load(db) -> dict | None:
    d = read(Path(db).joinpath(*FP), None)
    if not isinstance(d, dict) or not isinstance(d.get("events"), list):
        return None
    for k in LISTS:
        d[k] = [x for x in d.get(k) or [] if isinstance(x, dict)] if isinstance(d.get(k), list) else []
    return d


def put(db, doc: dict):
    doc["rev"] = int(doc.get("rev") or 0) + 1
    write(Path(db).joinpath(*FP), doc)


def awake(db) -> bool:
    d = load(db)
    return bool(d) and not d.get("asleep")


def _by(rows, i):
    return next((r for r in rows if r.get("id") == i), None)


def _new_id(doc, p: str) -> str:
    have = {r.get("id") for k in ("forces", "standing", "names", "events") for r in doc[k]}
    n = 1
    while f"{p}{n}" in have:
        n += 1
    return f"{p}{n}"


def _txt(v, n=TEXT) -> str:
    from .chronicle import _txt as t
    return t(v, n)


# ── days ────────────────────────────────────────────────────────────
def _ends(s: str):
    """'1904' · '1904-02' · '1904-02-13' → (first day, last day) as dates, or None."""
    m = re.fullmatch(r"(\d{1,4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", str(s or "").strip())
    if not m:
        return None
    y, mo, d = int(m[1]), int(m[2] or 0), int(m[3] or 0)
    if m[2] and not mo or m[3] and not d:
        return None
    try:
        a = date(y, mo or 1, d or 1)
        if d:
            return a, a
        nxt = date(y + 1, 1, 1) if not mo or mo == 12 else date(y, mo + 1, 1)
        return a, nxt - timedelta(days=1)
    except (ValueError, OverflowError):
        return None


def day_of(db, v, last=False):
    """A date in words of the world's own calendar, or a story day number (1 = the first day) → day index (0 = the first) | None."""
    from .chronicle import date_of
    if type(v) is int:
        return v - 1
    ends = _ends(v)
    d0 = _ends(date_of(db, 0))
    if not ends or not d0:
        return None
    want = ends[1 if last else 0]
    n = (want - d0[0]).days
    if n <= 0:
        return n
    for _ in range(400):                                   # a calendar with a February 29 every year drifts a day a year
        here = _ends(date_of(db, n))
        if not here:
            return None
        gap = (want - here[0]).days
        if gap == 0 or (gap > 0 and _ends(date_of(db, n + 1))[0] > want):
            return n
        n += gap or 1
        if n <= 0:
            return 0
    return n


def due_day(db, e: dict):
    w = e.get("when") if isinstance(e.get("when"), dict) else {}
    return day_of(db, w.get("to") if w.get("to") not in (None, "") else w.get("from"), last=True)


def when_words(e: dict) -> str:
    from .chronicle import date_words
    w = e.get("when") or {}
    f, t = w.get("from"), w.get("to") or w.get("from")
    if type(t) is int:
        return ""
    ends = _ends(t)
    if not ends:
        return ""
    p = w.get("precision") or {4: "year", 7: "month"}.get(len(str(t)), "day")
    if p == "day":
        return date_words(ends[0].isoformat())
    if p == "month":
        return date_words(ends[0].isoformat()).split(" ", 1)[1]
    return f"ปี {ends[0].year}" if p == "year" or not f else f"ช่วง {date_words(_ends(f)[0].isoformat()).split(' ', 1)[1]} ถึง {date_words(ends[1].isoformat()).split(' ', 1)[1]}"


# ── is it possible ──────────────────────────────────────────────────
def standing_on(doc, sid):
    s = _by(doc["standing"], sid)
    return s.get("on") if s and isinstance(s.get("on"), bool) else None


def _need(save, doc, n: dict, now_min: int):
    if n.get("c") == "world":                              # the world as this walk has it, not as the file still does
        on = standing_on(doc, n.get("id"))
        return None if on is None else on == (n.get("on") is not False)
    if n.get("c"):
        from . import plot as PL
        return PL.cond_ok(save, n, now_min)
    want = n.get("on") is not False
    if (e := _by(doc["events"], n.get("id"))):
        s = e.get("status")
        return None if s not in DONE else (s in ("happened", "altered")) == want
    on = standing_on(doc, n.get("id"))
    return None if on is None else on == want


def _doer(save, doc, i):
    from . import lifecycle as LC
    if i == PC:
        return None                                        # what the PC does is never settled here
    if i in save.actors:
        return not LC.is_dead(save.db, i)
    if (f := _by(doc["forces"], i)):
        return f.get("state", "active") == "active"
    n = _by(doc["names"], i)
    return n.get("alive") if n and isinstance(n.get("alive"), bool) else None


def _by_play(doc, n) -> bool:
    """The fact this need speaks of was made what it is by the story, not by the plan: then even a cause a model only inferred holds."""
    by = str((_by(doc["standing"], n.get("id")) or {}).get("by") or "")
    e = _by(doc["events"], by)
    return bool(re.fullmatch(r"T\d+", by)) or bool(e and e.get("status") in ("altered", "stopped"))


def check(save, doc, e: dict, now_min: int) -> str:
    """yes = the code may say it happened · no = it cannot happen as written · ask = somebody has to judge."""
    needs = [(n, _need(save, doc, n, now_min)) for n in e.get("needs") or [] if isinstance(n, dict)]
    doers = [_doer(save, doc, i) for i in e.get("doers") or []]
    if any(v is False and (not n.get("inferred") or _by_play(doc, n)) for n, v in needs) or any(v is False for v in doers):
        return "no"
    if e.get("touched") or e.get("card") or not doers or None in doers or any(v is not True for _n, v in needs):
        return "ask"
    if e.get("near") and doc["deeds"]:                     # the PC's own corner of the world: read what they did first
        return "ask"
    div = _ends(doc.get("diverged"))
    if div and (e.get("src") or {}).get("kind") != "play":
        at = _ends((e.get("when") or {}).get("to") or (e.get("when") or {}).get("from"))
        if at and at[1] >= div[0]:
            return "ask"
    return "yes"


def _waits(doc, e) -> bool:
    return any((p := _by(doc["events"], a)) and p.get("status") in OPEN for a in e.get("after") or [])


def _sig(save, doc, e, now_min) -> str:
    """What an answer about `e` rested on: when any of it has moved since, the answer is thrown away."""
    f = _by(doc["forces"], e.get("by")) or {}
    row = [[_need(save, doc, n, now_min) for n in e.get("needs") or [] if isinstance(n, dict)], [_doer(save, doc, i) for i in e.get("doers") or []],
           [(_by(doc["events"], a) or {}).get("status") for a in e.get("after") or []], f.get("state"),
           [standing_on(doc, i) for i in (f.get("means") or []) + (f.get("limits") or [])], sorted(e.get("touched_by") or []), e.get("when")]
    return hashlib.sha1(json.dumps(row, sort_keys=True, default=str).encode()).hexdigest()


def touch(doc, ids, why=""):
    """Every open event that rests on one of `ids`, at whatever distance in years, is no longer the code's to settle."""
    ids = {i for i in ids if i}
    for e in doc["events"]:
        if e.get("status") in OPEN and (e["id"] in ids or e.get("by") in ids or ids & set(e.get("after") or []) or ids & set(e.get("doers") or [])
                                        or ids & {n.get("id") for n in e.get("needs") or [] if isinstance(n, dict)}):
            e["touched"] = True
            e["touched_by"] = sorted(set(e.get("touched_by") or []) | {str(why)[:80] or "?"})


def _set(doc, rows, day: int, by: str) -> list:
    """Lasting facts made true or false → the ids that really changed."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("on"), bool):
            continue
        s = _by(doc["standing"], r["id"]) if isinstance(r.get("id"), str) and r["id"] else None
        t = _txt(r.get("text"))
        if not s and t:
            s = next((x for x in doc["standing"] if re.sub(r"\s+", "", x.get("text") or "") == re.sub(r"\s+", "", t)), None)
        if not s:
            if not t:
                continue
            i = r.get("id") if isinstance(r.get("id"), str) and re.fullmatch(r"[a-z][a-z0-9_]{1,39}", r["id"]) and not _any(doc, r["id"]) else _new_id(doc, "s")
            s = {"id": i, "text": t, "on": None}
            doc["standing"].append(s)
        if s.get("on") is not r["on"]:
            s.update(on=r["on"], since=day, by=by)
            s.pop("inferred", None)
            if r.get("inferred"):                          # only a model tied this to the event: it carries causes, it is never told as a fact
                s["inferred"] = True
            out.append(s["id"])
    return out


def _any(doc, i) -> bool:
    return any(_by(doc[k], i) for k in ("forces", "standing", "names", "events"))


# ── settling one ────────────────────────────────────────────────────
def _close(save, doc, e, status, day, text="", why="", sets=(), done=None):
    e.update(status=status, day=day, result=_txt(text) if text else (e["what"] if status == "happened" else ""), why=_txt(why, 140))
    e.pop("touched", None)
    if done is not None:
        done.append(e)
    moved = _set(doc, sets, day, e["id"])
    off = status in ("altered", "stopped", "lapsed")
    if status == "happened":                               # it went the way it was laid down: what rests on that is still the code's to settle
        plan = {(s.get("id"), s.get("on")) for s in e.get("sets") or []}
        moved = [i for i in moved if (i, _by(doc["standing"], i)["on"]) not in plan]
    touch(doc, moved + ([e["id"]] if off else []), f"{e['id']}:{status}")
    if e.get("result") and (e.get("reach") or "public") == "public" and status != "lapsed":
        doc["mail"].append({"e": e["id"], "due": day + _delay(save, e)})


def _delay(save, e) -> int:
    from . import media as MD
    here = save.where(PC)
    dist = "region" if e.get("near") else "far"
    if e.get("where") in save.places and here:
        dist = MD.distance(save, e["where"], here)
    era = MD.era(save)
    return MD.delay_days(save, era, dist, e["id"]) if era else {"same": 1, "region": 10}.get(dist, 40)


def _deliver(doc, day: int, out: list):
    if any(s.get("cuts_news") and s.get("on") is True for s in doc["standing"]):
        return                                             # the line is down: the letters wait where they are
    for m in sorted([m for m in doc["mail"] if int(m.get("due") or 0) <= day], key=lambda m: (m["due"], m["e"])):
        doc["mail"].remove(m)
        e = _by(doc["events"], m["e"])
        if e:
            out.append({"e": e["id"], "day": max(int(m["due"]), int(e.get("day") or 0)), "date": when_words(e), "what": e["result"]})


def _born(save, doc, n, parent, day: int):
    """The next move of a force whose plan failed. Refused when it leans on means it lacks or says nothing of the obstacle."""
    f = _by(doc["forces"], n.get("by")) if isinstance(n, dict) else None
    if not f or f.get("state", "active") != "active" or int(parent.get("gen") or 0) >= GEN_MAX or not _txt(n.get("what")):
        return None
    at = day_of(save.db, n.get("date"), last=True)
    means = [i for i in n.get("means") or [] if isinstance(i, str)] if isinstance(n.get("means"), list) else []
    if at is None or at <= day or any(standing_on(doc, i) is not True for i in means) or not _txt(n.get("how")):
        return None
    if re.sub(r"\s+", "", _txt(n["what"])) == re.sub(r"\s+", "", parent["what"]):
        return None
    doers = [i for i in n.get("doers") or [] if isinstance(i, str) and (_any(doc, i) or i in save.actors)] if isinstance(n.get("doers"), list) else []
    e = {"id": _new_id(doc, "e"), "when": {"from": n["date"], "to": n["date"], "precision": "day"}, "after": [parent["id"]], "where": _txt(n.get("where"), 60),
         "near": bool(parent.get("near")), "what": _txt(n["what"]), "by": f["id"], "doers": doers or [f["id"]], "needs": [{"id": i, "on": True} for i in means], "sets": [],
         "reach": parent.get("reach") or "public", "src": {"kind": "play", "link": ""}, "status": "plan", "gen": int(parent.get("gen") or 0) + 1, "how": _txt(n["how"]), "touched": True, "touched_by": ["born"]}
    doc["events"].append(e)
    return e


def _apply(save, doc, e, r, can: str, day: int, done) -> bool:
    """One judged row. False = not usable: the event stays undecided."""
    v = r.get("verdict") if isinstance(r, dict) else None
    if v == "happens" and can != "no":
        _close(save, doc, e, "happened", day, why=r.get("why"), sets=list(e.get("sets") or []) + (r.get("sets") if isinstance(r.get("sets"), list) else []), done=done)
    elif v == "altered" and _txt(r.get("what")):
        _close(save, doc, e, "altered", day, r["what"], r.get("why"), r.get("sets"), done)
        _born(save, doc, r.get("next"), e, day)
    elif v == "stopped":
        _close(save, doc, e, "stopped", day, r.get("what"), r.get("why"), r.get("sets"), done)
        _born(save, doc, r.get("next"), e, day)
    elif v == "delayed" and int(e.get("delays") or 0) < DELAYS_MAX:
        at = day_of(save.db, r.get("date"), last=True)
        if at is None or not day < at <= day + 1100:
            return False
        e.update(when={"from": r["date"], "to": r["date"], "precision": "day"}, delays=int(e.get("delays") or 0) + 1, why=_txt(r.get("why"), 140))
    else:
        return False
    return True


# ── asking ──────────────────────────────────────────────────────────
def _state_lines(doc, secret=True) -> str:
    hid = {i for e in doc["events"] if e.get("reach") == "secret" for i in [e["id"]]}
    return "\n".join(f"{s['id']}: {s['text']} = {'true' if s.get('on') is True else 'false' if s.get('on') is False else 'not known'}"
                     for s in doc["standing"] if secret or s.get("by") not in hid and not s.get("inferred")) or "-"


def _force_lines(doc) -> str:
    return "\n".join(f"{f['id']}: {f.get('who')} · wants {f.get('wants')} · means: {', '.join(f.get('means') or []) or '-'} · held back by: "
                     f"{', '.join(f.get('limits') or []) or '-'}" for f in doc["forces"] if f.get("state", "active") == "active") or "-"


def judge_messages(save, doc, batch: list, now_min: int) -> list:
    m = save.meta or {}
    rows = []
    for e in batch:
        w = e.get("when") or {}
        needs = ", ".join(f"{n.get('id') or n.get('c')}={'true' if n.get('on') is not False else 'false'}" for n in e.get("needs") or [])
        rows.append(f"{e['id']} · {w.get('to') or w.get('from')} · {e['what']} · by {e.get('by') or '-'} · done by {', '.join(e.get('doers') or []) or '-'} · needs {needs or '-'}"
                    + (f" · follows {', '.join(e['after'])}" if e.get("after") else "")
                    + (" · cannot happen as written" if check(save, doc, e, now_min) == "no" else ""))
    past = [f"{e['id']} {e['status']}: {e.get('result') or e['what']}" + (f" ({e['why']})" if e.get("why") else "")
            for e in sorted((e for e in doc["events"] if e.get("status") in ("happened", "altered", "stopped")), key=lambda e: int(e.get("day") or 0))[-10:]]
    people = [f"{n['id']}: {n.get('name')}" + {True: "", False: " (dead)", None: " (alive or dead: not known)"}[n.get("alive")] for n in doc["names"]]
    people += [f"{i}: {save.name(i)}" for e in batch for i in e.get("doers") or [] if i in save.actors]
    user = "\n".join([f"[LANG] {m.get('narration_lang') or 'Thai'}", "[WORLD] " + " · ".join(str(m.get(k)) for k in ("genre", "era", "tone") if m.get(k)),
                      f"[PC] {save.name(PC)}", "[DUE]\n" + "\n".join(rows), "[TRUE NOW]\n" + _state_lines(doc), "[FORCES]\n" + _force_lines(doc),
                      "[PEOPLE] " + (" · ".join(dict.fromkeys(people)) or "-"), "[SO FAR]\n" + ("\n".join(past) or "-"),
                      "[DEEDS] (oldest first)\n" + ("\n".join(f"day {int(d.get('day') or 0) + 1}: {d.get('text')}" for d in doc["deeds"][-20:]) or "-"),
                      "Write the JSON only."])
    return [{"role": "system", "content": PROMPT.read_text(encoding="utf-8").strip()}, {"role": "user", "content": user}]


# ── the walk ────────────────────────────────────────────────────────
def walk(save, doc, t1: int, call=None, record=None, turn: int = 0, calls_max: int = CALLS_MAX) -> dict:
    """Settle everything that is due up to t1, in date order, on `doc` in memory → {"done", "told", "calls"}. commit() writes it."""
    day1, calls, answers, done, told, stuck = int(t1) // 1440, 0, {}, [], [], set()
    for _ in range(400):
        rows = [(max(d, 0), -int(e.get("gen") or 0), int(re.sub(r"\D", "", e["id"]) or 0), e) for e in doc["events"] if e.get("status") in OPEN and e["id"] not in stuck and not _waits(doc, e)
                and (d := due_day(save.db, e)) is not None and d + (1 if e.get("card") else 0) <= day1]
        if not rows:
            break
        rows.sort(key=lambda r: r[:3])                     # the same day: what a result gave birth to comes first
        day, eid, e = rows[0][0], rows[0][3]["id"], rows[0][3]
        day = max([day] + [int(p.get("day") or 0) for a in e.get("after") or [] if (p := _by(doc["events"], a))])
        now = day * 1440 + 1439
        _deliver(doc, day, told)
        can = check(save, doc, e, now)
        if can == "yes":
            _close(save, doc, e, "happened", day, sets=e.get("sets") or [], done=done)
            continue
        got = answers.pop(eid, None)
        if not got or got[0] != _sig(save, doc, e, now):
            if call is None or calls >= calls_max:
                e["status"] = "undecided"
                stuck.add(eid)
                continue
            batch = [x for d, _g, _n, x in rows if d <= day + 366 and check(save, doc, x, d * 1440 + 1439) != "yes"][:BATCH_MAX]
            batch = batch if e in batch else [e] + batch[:BATCH_MAX - 1]
            sigs = {x["id"]: _sig(save, doc, x, now if x is e else max(due_day(save.db, x), 0) * 1440 + 1439) for x in batch}
            calls += 1
            try:
                raw = call(judge_messages(save, doc, batch, now))
            except Exception as x:                         # noqa: BLE001 — a dead line leaves it undecided, the turn goes on
                raw = None
                if record:
                    record({"tag": "v2_worldline", "turn": turn, "ok": False, "err": repr(x)[:200]})
            for r in (raw.get("rows") if isinstance(raw, dict) and isinstance(raw.get("rows"), list) else []):
                if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"] in sigs:
                    answers[r["id"]] = (sigs[r["id"]], r)
            got = answers.pop(eid, None)
        if not got or not _apply(save, doc, e, got[1], can, day, done):
            e["tries"] = int(e.get("tries") or 0) + 1
            e["status"] = "undecided"
            stuck.add(eid)
            if e["tries"] >= TRIES_MAX:                    # nobody could say: it passes quietly, and nothing may rest on it
                _close(save, doc, e, "lapsed", day, done=done)
    _deliver(doc, day1, told)
    doc["last"] = int(t1)
    if record and (done or told or calls):
        record({"tag": "v2_worldline", "turn": turn, "ok": True, "calls": calls, "done": [[e["id"], e["status"]] for e in done], "told": [t["e"] for t in told], "left": sorted(stuck)})
    return {"done": done, "told": told, "calls": calls}


def commit(save, doc, res: dict, turn: int) -> list:
    """The file, one fact for each result somebody could know of, and what reached the PC. → the news told (for the card)."""
    from . import knows as KN, chronicle as CH, schedule as SCH
    for e in res["done"]:
        who = [i for i in e.get("doers") or [] if i in save.actors and i != PC]
        if e.get("result") and not e.get("fact") and e["status"] != "lapsed" and ((e.get("reach") or "public") == "public" or who):
            f = KN.add_fact(save.db, "world", who, e["result"], "big", int(e["day"]) * 1440 + 720, turn)
            e["fact"] = f["id"]
            KN.witness(save, f, who, f["t_min"])
        if e.get("card") and e["status"] in ("stopped", "lapsed") and SCH.get(save.db, e["card"]) and SCH.get(save.db, e["card"]).get("state") == "set":
            SCH.finish(save.db, e["card"], "cancelled", int(e["day"]) * 1440, turn, "worldline")
    news = []
    for t in res["told"]:
        e = _by(doc["events"], t["e"])
        if e.get("fact"):
            KN.learn(save.db, PC, e["fact"], "rumor", t["day"] * 1440)
        news.append({"day": t["day"], "date": "", "what": (t["date"] + ": " if t["date"] else "") + t["what"]})
    put(save.db, doc)
    if news:
        st = CH.load(save.db)
        st["past"] = (st["past"] + news)[-CH.PAST_KEEP:]
        write(Path(save.db).joinpath(*CH.FP), st)
    return news


def advance(save, t1: int, turn: int, call=None, record=None, guard=None, order: str = "") -> list:
    """Everything due up to t1. → what reached the PC. A clock that has gone back puts the line to sleep: it only runs forward."""
    doc = load(save.db)
    if not doc or doc.get("asleep"):
        return []
    if int(t1) < int(doc.get("last") or 0) - 1440:
        def sleep_():
            with _LOCK:
                now = load(save.db)
                if now:
                    put(save.db, dict(now, asleep=True))
            return True
        if record:
            record({"tag": "v2_worldline", "turn": turn, "ok": True, "asleep": "the clock went back"})
        (guard or (lambda fn: fn()))(sleep_)
        return []
    if len(str(order or "").strip()) > 40:                 # said in the same breath as the skip: it is done before the days run
        doc["deeds"] = (doc["deeds"] + [{"day": int(doc.get("last") or 0) // 1440, "text": "สั่งไว้ก่อนข้ามเวลา: " + _txt(order, 400), "touch": []}])[-DEEDS_KEEP:]
    rev, res, out = doc.get("rev"), walk(save, doc, t1, call, record, turn), []

    def write_():
        with _LOCK:
            if (load(save.db) or {}).get("rev") != rev:    # a newer turn has written a deed meanwhile: thrown away, asked again after the next turn
                if record:
                    record({"tag": "v2_worldline", "turn": turn, "ok": False, "err": "overtaken by a newer turn"})
                return False
            out.extend(commit(save, doc, res, turn))
            return True
    (guard or (lambda fn: fn()))(write_)
    return out


def due(db, now_min: int) -> bool:
    """Anything to do on this day at all (cheap: asked after every turn)."""
    doc = load(db)
    if not doc or doc.get("asleep"):
        return False
    day = int(now_min) // 1440
    if int(doc.get("last") or 0) // 1440 == day:
        return False
    return int(now_min) < int(doc.get("last") or 0) - 1440 or any(int(m.get("due") or 0) <= day for m in doc["mail"]) or any(
        e.get("status") in OPEN and (d := due_day(db, e)) is not None and d <= day for e in doc["events"])


# ── what this turn did to it (the planner's own key, like `verdict`) ──────────────────────────────
ASK = ('[WORLDLINE] (behind the scenes: nobody in the story knows this list, never hint at it) Forces: {forces} | True now: {state} | On its way: {events}\n'
       'Your JSON has one more key, written right BEFORE "act", always: "worldline":{{"did":"<what THIS turn really does, by the PC or anyone, that helps, hinders or ends '
       'something in the list, as one finished fact; else empty>","touch":["<ids it bears on>"],"set":[{{"id":"<id of a True now line this turn makes true or false>","on":true}}],'
       '"fact":"<a new lasting fact that matters beyond this room (a bridge blown up, a treaty refused, a ruler dead); else empty>","call":"<id of something on its way that the PC '
       'is now openly told of AND must attend or answer; else empty>"}}. Talk, wishes and plans are not deeds: then all are empty.')


def ask(save) -> str:
    """The key and what it may name. '' without a worldline. No dates here: the planner is not to know the day."""
    doc = load(save.db)
    if not doc or doc.get("asleep"):
        return ""
    ev = sorted((e for e in doc["events"] if e.get("status") in OPEN), key=lambda e: (due_day(save.db, e) or 0, e["id"]))
    ev = ([e for e in ev if e.get("near") or e.get("touched")][:7] + [e for e in ev if not e.get("near") and not e.get("touched")])[:10]
    return ASK.format(forces=" · ".join(f"{f['id']}={f.get('who')} wants {f.get('wants')}" for f in doc["forces"] if f.get("state", "active") == "active")[:900] or "-",
                      state=" · ".join(f"{s['id']}={s['text']}: {'yes' if s.get('on') else 'no' if s.get('on') is False else '?'}" for s in doc["standing"][-16:])[:1500] or "-",
                      events=" · ".join(f"{e['id']}={e['what']}" for e in ev)[:1500] or "-")


def after_turn(save, raw, turn: int, now_min: int, failed: bool = False, record=None) -> dict | None:
    with _LOCK:
        return _after_turn(save, raw, turn, now_min, failed, record)


def _after_turn(save, raw, turn, now_min, failed, record):
    """The key read back: a deed is written the same turn, before any event is looked at. A failed roll leaves only the attempt."""
    v = raw.get("worldline") if isinstance(raw, dict) else None
    doc = load(save.db)
    if not doc or doc.get("asleep") or not isinstance(v, dict):
        return None
    did, fact, day = _txt(v.get("did")), _txt(v.get("fact")), int(now_min) // 1440
    ids = [i for i in v.get("touch") or [] if isinstance(i, str) and _any(doc, i)] if isinstance(v.get("touch"), list) else []
    sets = [s for s in v.get("set") or [] if isinstance(s, dict) and _by(doc["standing"], s.get("id"))] if isinstance(v.get("set"), list) else []
    e = _by(doc["events"], v.get("call")) if isinstance(v.get("call"), str) else None
    if not (did or fact or sets or e):
        return None
    if failed:
        sets, fact = [], ""
    moved = _set(doc, sets + ([{"id": "", "on": True, "text": fact}] if fact else []), day, f"T{turn}")
    if did or fact:
        doc["deeds"] = (doc["deeds"] + [{"day": day, "text": ("(ลองแล้วไม่สำเร็จ) " if failed else "") + (did or fact), "touch": ids}])[-DEEDS_KEEP:]
        touch(doc, ids + moved, f"T{turn}")
    if e and e.get("status") in OPEN and not e.get("card") and e.get("reach") != "secret":
        from . import schedule as SCH
        at = due_day(save.db, e)
        if at is not None and at * 1440 > int(now_min):
            c = SCH.create(save.db, kind="promise", owner=PC, what=e["what"], now_min=int(now_min), turn=turn, due_min=at * 1440 + 540, knows={"pc": True}, source="worldline", sort="fate")
            e["card"] = c["id"]
    put(save.db, doc)
    out = {"did": did, "touch": ids, "moved": moved, "call": e["id"] if e else ""}
    if record:
        record({"tag": "v2_worldline_deed", "turn": turn, "failed": failed, **out})
    return out


def truths(db) -> str:
    """For the ledger's calls: what is true of this world where it left the plan. Never a secret, never what is still to come."""
    doc = load(db)
    if not doc:
        return ""
    off = [f"{e['what']} → {'did not happen' if e['status'] == 'stopped' else e.get('result')}" for e in doc["events"]
           if e.get("status") in ("stopped", "altered") and e.get("reach") != "secret"]
    return "[WORLD STATE] (settled, it outranks real history)\n" + _state_lines(doc, secret=False) + ("\n" + "\n".join(off[-12:]) if off else "")


def asked(db, now_min: int) -> bool:
    """Take the search for one's own: False when it is not needed (any more). Not again within a month of the story, whatever comes back."""
    with _LOCK:
        if not needs_more(db, now_min):
            return False
        doc = load(db)
        doc["asked"] = int(now_min) // 1440
        put(db, doc)
        return True


def needs_more(db, now_min: int) -> bool:
    """Less than about two years left, or fewer than three things on their way."""
    doc = load(db)
    if not doc or doc.get("asleep") or doc.get("base") != "earth" or int(now_min) // 1440 - int(doc.get("asked", -999)) < 30:
        return False
    end = day_of(db, doc.get("until"), last=True)
    return sum(e.get("status") in OPEN for e in doc["events"]) < 3 or (end is not None and end - int(now_min) // 1440 < 730)
