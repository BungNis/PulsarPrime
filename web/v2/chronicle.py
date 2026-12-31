"""CHRONICLE 12-29 — the ledger of a long story: what moved while time passed (docs/plans/แผนข้ามเวลาแบบมีความคืบหน้า (CHRONICLE 12-29).md).

    World/chronicle.json   {"real": bool, "day", "turn", "projects": [{id, name, pct, state, now, next, due_min, day}],
                            "waiting": [{what, due_min}], "past": [{day, date, what}], "changed": [str]}
    Prompts/v2/Chronicle/core.txt

A skip used to give two lines ("your maths rose · living costs paid") for four months of building a country. After every skip
longer than a day ONE call reads the story so far and says how far each undertaking came, what is still awaited and — when the
story stands on the real Earth in a real year — what history brought meanwhile, bent by what play has changed.
The model judges; the code owns the record: ids, a percentage that never falls, dates inside the span, lengths, counts, the days
left as an absolute minute. It never touches money, bodies, feelings or places. A failed call changes nothing: the skip card is
then what the machine alone knows. The file lies in World/, so an undo takes it back with the turn.
"""
import re
from datetime import date
from pathlib import Path

from .scene import read, write, PC

FP = ("World", "chronicle.json")
PROMPT = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Chronicle" / "core.txt"
STATES = ("active", "paused", "blocked", "done", "failed")
CLOSED = ("done", "failed")
OPEN_MAX, CLOSED_KEEP, WAIT_MAX, WORLD_MAX, PAST_KEEP, CHANGED_KEEP = 8, 6, 5, 4, 24, 16
TEXT, NAME = 150, 60
EVERY_DAYS = 7                                            # played day by day: the ledger is brought up once a game week
RECENT_CHARS, STORY_CHARS = 9000, 9000


def load(db) -> dict:
    d = read(Path(db).joinpath(*FP), {}) or {}
    return {"real": d.get("real"), "day": d.get("day"), "turn": d.get("turn"), "projects": list(d.get("projects") or []),
            "waiting": list(d.get("waiting") or []), "past": list(d.get("past") or []), "changed": list(d.get("changed") or []),
            "results": list(d.get("results") or []), "asked": str(d.get("asked") or ""), "rday": d.get("rday")}


# ── the date in the world's own calendar ──────────────────────────────────────────────────────
def date_of(db, day: int) -> str:
    """YYYY-MM-DD of story day `day` by the calendar the clock line itself uses (a Buddhist year is turned into the common
    one) · "" when the world keeps no months."""
    from . import worldcal as WC
    d = WC.date_of(db, int(day))
    if "month" not in d:
        return ""
    y = int(d["year"]) - (543 if "พ.ศ" in str(d.get("era") or "") else 0)
    for dom in (int(d["dom"]), 28):                       # a calendar that gives February 29 days every year
        try:
            return date(y, int(d["month"]) + 1, dom).isoformat()
        except ValueError:
            continue
    return ""


def _iso(s):
    try:
        return date.fromisoformat(str(s or "").strip()[:10])
    except ValueError:
        return None


# ── asking ──────────────────────────────────────────────────────────
def _story(db) -> str:
    r = read(Path(db) / "Turn" / "recap.json", {}) or {}
    rows = [str(r.get("past") or "")] + [str(b.get("text") or "") for b in r.get("blocks") or []]
    return "\n".join(x for x in rows if x)[-STORY_CHARS:]


def _recent(turns: list) -> str:
    out, left = [], RECENT_CHARS
    for t in reversed(turns or []):
        s = f"T{t.get('turn')} | player: {str(t.get('player') or '')[:400]} | story: {str(t.get('narrator') or '')[:1300]}"
        if len(s) > left:
            break
        out.append(s)
        left -= len(s)
    return "\n".join(reversed(out))


def _ledger(st: dict, now_min: int) -> str:
    rows = [f"{p['id']}: {p['name']} · {p['pct']}% · {p['state']} · {p.get('now') or ''}"
            + (f" · next: {p['next']}" if p.get("next") else "") for p in st["projects"] if p["state"] not in CLOSED]
    rows += [f"awaited: {w['what']}" + (f" (about {max(0, (int(w['due_min']) - int(now_min)) // 1440)} days)" if w.get("due_min") else "")
             for w in st["waiting"]]
    rows += [f"settled: {x}" for x in st.get("results") or []]
    if st.get("asked"):
        rows.append(f"put to the PC at the last jump, the story tells what the PC chose: {st['asked']}")
    return "\n".join(rows) or "(empty)"


def messages(save, st: dict, *, d0: str, d1: str, days: int, t0: int, turns: list, player: str, engine: list) -> list:
    m = save.meta or {}
    beats = [f"{x.get('date') or ''} {x['what']}".strip() for x in st["past"][-10:]]
    user = "\n".join(x for x in [
        f"[LANG] {m.get('narration_lang') or 'Thai'}",
        "[WORLD] " + " · ".join(str(m.get(k)) for k in ("genre", "era", "tone") if m.get(k)),
        f"[PC] {save.name(PC)} · now at {save.place_name(save.here())}",
        f"[SPAN] {days} days · START {d0 or 'unknown'} · END {d1 or 'unknown'}",
        "[LEDGER]\n" + _ledger(st, t0),
        "[CHANGED] " + (" · ".join(st["changed"]) or "-"),
        "[TOLD BEFORE] " + (" · ".join(beats) or "-"),
        "[STORY]\n" + (_story(save.db) or "-"),
        "[RECENT]\n" + (_recent(turns) or "-"),
        "[PLAYER] " + (str(player or "")[:600] or "-"),
        "[ENGINE] " + (" · ".join(engine) or "-"),
        "Write the ledger JSON only."] if x)
    return [{"role": "system", "content": PROMPT.read_text(encoding="utf-8").strip()}, {"role": "user", "content": user}]


def after_messages(save, led: dict, *, d0: str, d1: str, days: int, t1: int, turns: list, player: str, news=()) -> list:
    """What came of the player's own orders: the ledger as it now stands, the last two pages, the order itself — nothing else."""
    m = save.meta or {}
    user = "\n".join([
        f"[LANG] {m.get('narration_lang') or 'Thai'}",
        "[WORLD] " + " · ".join(str(m.get(k)) for k in ("genre", "era", "tone") if m.get(k)),
        f"[PC] {save.name(PC)}",
        "[LEDGER] (as it stands on the last day)\n" + _ledger(led, t1),
        "[BEFORE] (the last pages before the jump)\n" + (_recent(turns[-2:]) or "-"),
        f"[ORDERED] (first day, {d0 or 'unknown'}) {str(player)[:900]}",
        f"[SPAN] {days} days went by · LAST DAY {d1 or 'unknown'}",
        "[NEWS] " + (" · ".join(news) or "-"),
        "Write the JSON only."])
    return [{"role": "system", "content": PROMPT.with_name("after.txt").read_text(encoding="utf-8").strip()}, {"role": "user", "content": user}]


def _with_after(raw: dict, more, st: dict, **kw):
    """The second answer laid over the first: its results lead, the first call's other replies stay, and the ledger's rows it settles
    are settled there too (the panel said "waiting for Paris" under a card saying Paris had answered)."""
    if not isinstance(more, dict) or not isinstance(more.get("answers"), list):
        return None
    flat = lambda v: re.sub(r"\s+", "", _txt(v))
    new = [r for r in more["answers"] if _answers([r])]     # only rows that will really be shown may push an old one out
    if more["answers"] and not new:
        return None
    old = [r for r in raw.get("answers") or [] if isinstance(r, dict) and not any(flat(r.get("to")) == flat(n.get("to")) for n in new)] \
        if isinstance(raw.get("answers"), list) else []
    got = check(dict(raw, answers=new + old, decision=more.get("decision") if _decision(more.get("decision")) else raw.get("decision"),
                     recap=more.get("recap") if _recap(more.get("recap")) else raw.get("recap")), st, **kw)
    if not got:
        return None
    led, news = got["ledger"], got["news"]
    gone = {flat(x) for x in more.get("settled") or [] if flat(x)} if isinstance(more.get("settled"), list) and new else set()
    led["waiting"] = news["waiting"] = [w for w in led["waiting"] if flat(w["what"]) not in gone]
    ups = {u["id"]: u for u in more.get("update") or [] if isinstance(u, dict) and isinstance(u.get("id"), str)} if isinstance(more.get("update"), list) else {}
    known = {p["id"] for p in news["projects"]}
    news["projects"] += [dict(p, was=p["pct"], new=False) for p in led["projects"] if p["id"] in ups and p["id"] not in known and p["state"] not in CLOSED and _txt(ups[p["id"]].get("now"))]
    for p in led["projects"] + news["projects"]:
        u = ups.get(p["id"])
        if u and _txt(u.get("now")) and (p["state"] not in CLOSED or p.get("day") == led["day"]):
            p.update(now=_txt(u["now"]), day=led["day"])
            if u.get("state") in ("done", "failed"):
                p.update(state=u["state"], next="", due_min=None, pct=100 if u["state"] == "done" else p["pct"])
    return got


def _recap(v) -> str:
    """The skip card's own passage (the owner, 12-29: a list in the middle of a novel breaks the mood) · "" = too short to be one."""
    parts = [re.sub(r"^[\-•*#\s]+", "", _txt(p, 700)) for p in re.split(r"\n+", str(v))] if isinstance(v, str) else []
    parts = [p for p in parts if p][:4]
    return "\n\n".join(parts) if sum(map(len, parts)) >= 80 else ""


def headlines(db) -> list:
    """The world's history the PC has heard, for the news tab · newest first."""
    return [{"id": f"h{i}", "day": int(e.get("day") or 0), "words": date_words(e["date"]) if e.get("date") else "", "headline": e["what"], "seen": True}
            for i, e in reversed(list(enumerate(load(db)["past"])))]


def _same_news(a: str, b: str) -> bool:
    """One event told twice in other words ("อังกฤษกับฝรั่งเศสลงนามเรื่องโมร็อกโก…" came back seven months later)."""
    def grams(s):
        s = re.sub(r"หนังสือพิมพ์รายงาน(?:ว่า)?|[\s\W]+", "", s)
        return {s[i:i + 3] for i in range(len(s) - 2)}
    x, y = grams(a), grams(b)
    return bool(x and y) and len(x & y) >= 0.6 * min(len(x), len(y))


# ── the answer, checked ───────────────────────────────────────────────────────
def _txt(v, n=TEXT) -> str:
    from .dedupe import FOREIGN
    s = str(v or "") if isinstance(v, (str, int, float)) else ""
    if re.search(r"[ก-๙]", s):
        s = FOREIGN.sub("", s)                             # SIAMFIX · "แฮมбург"
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    i = s.rfind(" ", n // 2, n)
    return s[:i if i > 0 else n - 1].rstrip(" ,·") + "…"


def _int(v, lo, hi):
    try:
        return max(lo, min(hi, int(float(v))))
    except (TypeError, ValueError, OverflowError):
        return None


RESULTS_KEEP = 8
VERDICT_TH = {"yes": "ตอบรับ", "no": "ปฏิเสธ", "terms": "รับโดยมีเงื่อนไข", "done": "ทำสำเร็จ", "failed": "ทำไม่สำเร็จ"}


def _answers(rows) -> list:
    """SIAMFIX 12-29 · the replies that came in this span: ["คำตอบเรื่อง<what was asked> — <who> <verdict>: <terms>"]."""
    out = []
    rows = sorted((r for r in rows if isinstance(r, dict)), key=lambda r: r.get("now") is not True) if isinstance(rows, list) else []
    for r in rows:                                         # what the player has just ordered comes first
        if _txt(r.get("what")) and isinstance(r.get("verdict"), str) and r["verdict"] in VERDICT_TH and len(out) < 4:
            out.append(("ผลของคำสั่ง: " if r["verdict"] in ("done", "failed") else "คำตอบเรื่อง") + f"{_txt(r.get('to'), 80)} — {_txt(r.get('by'), 40)}{VERDICT_TH[r['verdict']]}: {_txt(r['what'], 160)}")
    return out


def _decision(d) -> str:
    """SIAMFIX 12-29 · what the skip leaves on the table for the PC, with its price — '' when there is none."""
    if not isinstance(d, dict) or not _txt(d.get("what")):
        return ""
    return (f"{_txt(d.get('event'), 160)} → " if _txt(d.get("event")) else "") + _txt(d["what"], 200) + (f" — {_txt(d.get('price'), 200)}" if _txt(d.get("price")) else "")


def check(raw, st: dict, *, d0: str, d1: str, t1: int, turn: int) -> dict | None:
    """Model JSON → the new ledger + what this span brought ("news"). None = nothing usable came back."""
    if not isinstance(raw, dict) or not isinstance(raw.get("projects"), list):
        return None
    old = {p["id"]: p for p in st["projects"]}
    names = {re.sub(r"\s+", "", p["name"]): p["id"] for p in st["projects"]}
    nums = [int(x[1:]) for x in old if re.fullmatch(r"p\d+", x)]
    nxt, day = max(nums or [0]) + 1, int(t1) // 1440
    out, moved, seen = {k: dict(p) for k, p in old.items()}, [], set()
    for r in raw["projects"]:
        if not isinstance(r, dict):
            continue
        name = _txt(r.get("name"), NAME)
        pid = r.get("id") if isinstance(r.get("id"), str) and r["id"] in old else names.get(re.sub(r"\s+", "", name))
        was = old.get(pid)
        if pid in seen or not (name or was) or (was and was["state"] in CLOSED):
            continue
        if not was:
            if sum(p["state"] not in CLOSED for p in out.values()) >= OPEN_MAX:
                continue
            pid, nxt = f"p{nxt}", nxt + 1
        seen.add(pid)
        state = r.get("state") if isinstance(r.get("state"), str) and r["state"] in STATES else (was or {}).get("state") or "active"
        pct = _int(r.get("pct"), 0, 100)
        pct = max((was or {}).get("pct", 0), 0 if pct is None else pct)
        if state == "done":
            pct = 100
        elif pct >= 100:
            pct = 99                                       # done is a state somebody said, never a number that ran over
        left = _int(r.get("left_days"), 0, 36500) if state in ("active", "blocked") else None
        out[pid] = {"id": pid, "name": (was or {}).get("name") or name, "pct": pct, "state": state, "now": _txt(r.get("now")),
                    "next": "" if state in CLOSED else _txt(r.get("next")), "due_min": int(t1) + left * 1440 if left else None,
                    "since": (was or {}).get("since", day), "day": day}
        moved.append(dict(out[pid], was=(was or {}).get("pct"), new=not was))
    waiting = []
    for w in raw.get("waiting") or [] if isinstance(raw.get("waiting"), list) else []:
        if isinstance(w, dict) and _txt(w.get("what")) and len(waiting) < WAIT_MAX:
            left = _int(w.get("left_days"), 0, 36500)
            waiting.append({"what": _txt(w["what"]), "due_min": int(t1) + left * 1440 if left else None})
    if not isinstance(raw.get("waiting"), list):            # left out is not "nothing is awaited"
        waiting = list(st["waiting"])
    real = st["real"] if st["real"] is not None else raw["real_world"] if isinstance(raw.get("real_world"), bool) else None   # one answer for the whole story, once one is given
    a, b = _iso(d0), _iso(d1)
    world, told = [], {re.sub(r"\s+", "", p["what"]) for p in st["past"]}
    for e in raw.get("world") or [] if isinstance(raw.get("world"), list) else []:
        if not isinstance(e, dict) or len(world) >= WORLD_MAX:
            continue
        what, when = _txt(e.get("what")), _iso(e.get("date"))
        if re.search(r"[ก-๙]", what) and re.search(r"\b[a-z]{4,}\b", what):
            continue                                       # SIAMFIX 12-29 · an English word left inside a Thai headline ("การ reorganize กรมทหารม้า")
        if not what or re.sub(r"\s+", "", what) in told or any(_same_news(what, x) for x in [p["what"] for p in st["past"]] + [w["what"] for w in world]):
            continue
        if real and a and b and when == a and (b - a).days >= 14:      # SIAMFIX · six months came back as three old headlines, all stamped the first day
            continue
        if real and not (a and b and when and when <= b and (a - when).days <= 60):   # late news is news; tomorrow's is not
            continue
        world.append({"day": day, "date": when.isoformat() if real and when else "", "what": what})
    world.sort(key=lambda e: e["date"])
    changed = [_txt(c) for c in raw.get("changed") or [] if _txt(c)][:3] if isinstance(raw.get("changed"), list) else []
    openp = [p for p in out.values() if p["state"] not in CLOSED]
    shut = sorted((p for p in out.values() if p["state"] in CLOSED), key=lambda p: p["day"])[-CLOSED_KEEP:]
    return {"ledger": {"real": real, "day": day, "turn": int(turn), "projects": openp + shut, "waiting": waiting,
                       "past": (st["past"] + world)[-PAST_KEEP:],
                       "changed": list(dict.fromkeys(st["changed"] + changed))[-CHANGED_KEEP:]},
            "news": {"projects": moved, "waiting": waiting, "history": world, "decision": _decision(raw.get("decision")),
                     "answers": _answers(raw.get("answers")), "recap": _recap(raw.get("recap"))}}


# ── words ───────────────────────────────────────────────────────────
STATE_TH = {"active": "", "paused": "พักไว้", "blocked": "ติดอยู่", "done": "เสร็จแล้ว", "failed": "ล้มเลิก"}


_check = check                                             # update() lays a worldline's news over it


def _left(due, now_min) -> str:
    from .skipper import span_words
    if not due:
        return ""
    n = int(due) - int(now_min)
    return f"อีกราว {span_words(n)}" if n > 0 else "น่าจะถึงกำหนดแล้ว"


def project_line(p: dict) -> str:
    if p["state"] in CLOSED:
        head = f"{p['name']} {STATE_TH[p['state']]}"
    else:
        up = f"{p['was']}% → {p['pct']}%" if p.get("was") is not None and p["was"] != p["pct"] else f"{p['pct']}%"
        head = f"{p['name']} {up}" + (f" ({STATE_TH[p['state']]})" if STATE_TH[p["state"]] else "")
    return head + (f": {p['now']}" if p.get("now") else "")


def date_words(iso: str) -> str:
    d = _iso(iso)
    th = ("ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.", "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค.")
    return f"{d.day} {th[d.month - 1]} {d.year}" if d else ""


def card_lines(news: dict, t1: int) -> dict:
    """The skip card's added headings: projects · waiting · the dated events that join the world's news."""
    return {"projects": list(news.get("answers") or []) + [project_line(p) for p in news["projects"]], "decision": news.get("decision") or "",
            "waiting": [w["what"] + (f" · {_left(w['due_min'], t1)}" if w.get("due_min") else "") for w in news["waiting"]],
            "history": [(date_words(e["date"]) + ": " if e["date"] else "") + e["what"] for e in news["history"]]}


def block(save, now_min: int) -> str:
    """[PROJECTS] one line for the Auditor on an ordinary turn, so a workshop three quarters built stays three quarters built."""
    st = load(save.db)
    rows = [f"{p['name']} {p['pct']}%" + (f" {STATE_TH[p['state']]}" if STATE_TH[p["state"]] else "") + (f" — next: {p['next']}" if p.get("next") else "")
            for p in st["projects"] if p["state"] not in CLOSED]
    rows += [f"รอ: {w['what']}" + (f" {_left(w['due_min'], now_min)}" if w.get("due_min") else "") for w in st["waiting"]]
    out = "[PROJECTS] (how far the PC's undertakings are — keep to it, do not finish one by yourself) " + " · ".join(rows) if rows else ""
    if st.get("results"):
        out += ("\n" if out else "") + "[LATEST RESULTS] (settled, they outrank older pages) " + " · ".join(st["results"][-5:])
    if st["changed"]:
        out += ("\n" if out else "") + "[WORLD CHANGED] (how the world has answered the PC: true now, it outranks history and older pages) " + " · ".join(st["changed"][-5:])
    return out


def listing(db, now_min: int) -> dict:
    """What the panel shows. Read-only."""
    st = load(db)
    return {"projects": [{"id": p["id"], "name": p["name"], "pct": p["pct"], "state": p["state"], "now": p.get("now") or "",
                          "next": p.get("next") or "", "left_min": max(0, int(p["due_min"]) - int(now_min)) if p.get("due_min") else None}
                         for p in sorted(st["projects"], key=lambda p: (p["state"] in CLOSED, -int(p["day"])))],
            "waiting": [{"what": w["what"], "left_min": max(0, int(w["due_min"]) - int(now_min)) if w.get("due_min") else None}
                        for w in st["waiting"]],
            "results": st["results"][-5:], "changed": st["changed"][-5:]}


# ── doing it ──────────────────────────────────────────────────────────
def _learn(save, news: dict, t1: int, turn: int):
    """What the papers carried is known to the PC like any other news (5E.3)."""
    from . import knows as KN
    for e in news["history"]:
        f = KN.add_fact(save.db, "history", [], (date_words(e["date"]) + ": " if e["date"] else "") + e["what"], "big", t1, turn)
        KN.learn(save.db, PC, f["id"], "rumor", t1)


RIPPLE_DAYS = 14                                           # nobody far away has heard of anything sooner


def ripple_messages(save, st: dict, led: dict, events: list, recap: str = "", *, d0: str, d1: str, days: int, t1: int, turns: list, player: str) -> list:
    """Its own short call, like the orders': one `changed` field inside the big one stayed empty through five years of the PC's doings.
    `st` = the ledger before this span: news not yet checked is shown in [EVENTS] only, never as something already told."""
    m = save.meta or {}
    real = led.get("real")
    user = "\n".join([
        f"[LANG] {m.get('narration_lang') or 'Thai'}", f"[WORLD IS] {'real' if real else 'invented' if real is False else 'unknown'}",
        "[WORLD] " + " · ".join(str(m.get(k)) for k in ("genre", "era", "tone") if m.get(k)),
        f"[PC] {save.name(PC)} · now at {save.place_name(save.here())}",
        f"[SPAN] {days} days · START {d0 or 'unknown'} · END {d1 or 'unknown'}",
        "[LEDGER]\n" + _ledger(dict(led, past=st["past"]), t1), "[RESULTS] " + (" · ".join(st.get("results") or []) or "-"),
        "[CHANGED] " + (" · ".join(st["changed"]) or "-"),
        "[TOLD] " + (" · ".join(x["what"] for x in st["past"][-8:]) or "-"),
        "[STORY]\n" + (_story(save.db) or "-"), "[LAST PAGES]\n" + (_recent(turns[-3:]) or "-"), "[PLAYER] " + (str(player or "")[:600] or "-"),
        "[EVENTS] " + (" · ".join(f"{i + 1}) {e['date']} {e['what']}" for i, e in enumerate(events)) or "-"),
        "[RECAP] " + (recap or "-"),
        "Write the JSON only."])
    return [{"role": "system", "content": PROMPT.with_name("ripples.txt").read_text(encoding="utf-8").strip()}, {"role": "user", "content": user}]


def _ripples(raw, st: dict, real, events: list) -> dict:
    """The answer, checked → {"bad": the events nobody vouches for, "rows": for the ledger, "heard": for the passage, "recap"}."""
    out = {"bad": [], "rows": [], "heard": [], "recap": ""}
    if not isinstance(raw, dict):
        return out
    if real and isinstance(raw.get("history"), list) and raw["history"]:      # a row left without a verdict is a doubt too
        good = {r["n"] for r in raw["history"] if isinstance(r, dict) and type(r.get("n")) is int and r.get("ok") is True}
        out["bad"] = [e["what"] for i, e in enumerate(events) if i + 1 not in good]
        out["recap"] = _recap(raw.get("recap")) if out["bad"] else ""
    for r in raw.get("ripples") or [] if isinstance(raw.get("ripples"), list) else []:
        does, deed, who = (_txt(r.get("does"), 200), _txt(r.get("deed"), 110), _txt(r.get("who"), 50)) if isinstance(r, dict) else ("", "", "")
        if not does or not deed or len(out["rows"]) >= 3 or any(_same_news(does, x) for x in st["changed"] + out["rows"]):
            continue
        inst = _txt(r.get("instead"), 110) if real and r.get("instead") else ""
        out["heard"].append(does if not who or who in does else f"{who} {does}")
        out["rows"].append((does if not who or who in does else f"{who}: {does}") + f" (เพราะ{deed}" + (f" · แทนที่ {inst}" if inst else "") + ")")
    return out


def update(save, call_json, *, t0: int, t1: int, turn: int, turns: list, player: str = "", engine=(), record=None, guard=None, told=()):
    """One call → the ledger moved from t0 to t1. → the span's news (check()["news"]) or None. `guard(fn)` wraps the write
    (a background job: dropped after an undo)."""
    st = load(save.db)
    d0, d1 = date_of(save.db, int(t0) // 1440), date_of(save.db, int(t1) // 1440)
    days = max(1, (int(t1) - int(t0)) // 1440)
    from . import worldline as WL                          # WORLDLINE 12-29 · a world with a line of its own: history comes from there, never from memory
    line = WL.awake(save.db)
    msgs = messages(save, st, d0=d0, d1=d1, days=days, t0=t0, turns=turns, player=player, engine=list(engine))
    if line:
        msgs[-1]["content"] += ("\n[WORLD NEWS] (all that reached the PC in this span, already settled: `world` must be [], and `recap` may speak of these and no other event) "
                                + (" · ".join(n["what"] for n in told) or "none"))
    raw = call_json(msgs)

    def check(raw, st, **kw):                              # noqa: F811 — the same check, with the line's news in place of the model's
        return lined(_check(dict(raw, world=[]) if line and isinstance(raw, dict) else raw, st, **kw), told, line)
    got = check(raw, st, d0=d0, d1=d1, t1=t1, turn=turn)
    if not line and got and got["ledger"]["real"] and days >= 60 and not got["news"]["history"]:      # SIAMFIX · two months of real history with no news: asked once more
        more = call_json(msgs + [{"role": "user", "content": f"Same ledger again, but `world` had nothing new. Name 2-4 real events dated AFTER {d0} and up to {d1} "
                                  "that you are sure of (deaths of rulers, treaties, wars, elections, inventions); not what [RECENT] or [TOLD BEFORE] already tells."}])
        again = check(more, st, d0=d0, d1=d1, t1=t1, turn=turn)
        if again and again["news"]["history"]:
            raw = dict(raw, real_world=True, world=more["world"])
            got = check(raw, st, d0=d0, d1=d1, t1=t1, turn=turn)
    rip, last = _ripples(None, st, None, []), st["rday"] if type(st.get("rday")) is int else int(t0) // 1440
    since = int(t1) // 1440 - last                         # weeks add up: a story played seven days at a time has a world too
    if got and (since >= RIPPLE_DAYS or got["ledger"]["real"] and got["news"]["history"]):
        try:                                               # before the orders' call: it builds on this, and only on news somebody vouched for
            ev = list(got["news"]["history"]) if got["ledger"]["real"] and not line else []
            rmsgs = ripple_messages(save, st, got["ledger"], ev, got["news"]["recap"], d0=date_of(save.db, last) if since >= days else d0, d1=d1,
                                    days=max(days, since), t1=t1, turns=turns, player=player)
            if line:
                rmsgs[-1]["content"] += "\n" + WL.truths(save.db)
            more = call_json(rmsgs)
            if isinstance(more, dict):
                rip, last = _ripples(more, st, got["ledger"]["real"], ev), int(t1) // 1440 if isinstance(more.get("ripples"), list) else last
            if rip["bad"]:                                 # checked again from the start, so the old news they pushed out is back
                raw = dict(raw, world=[{"date": e["date"], "what": e["what"]} for e in ev if e["what"] not in rip["bad"]], recap=rip["recap"])
                got = check(raw, st, d0=d0, d1=d1, t1=t1, turn=turn)
        except Exception as e:                             # noqa: BLE001 — a dead line here never costs the ledger already in hand
            if record:
                record({"tag": "v2_chronicle_ripples", "turn": turn, "ok": False, "err": repr(e)[:200]})
    told = False
    if got and days >= 30 and str(player or "").strip(" ·"):   # SIAMFIX · its own short call: asked inside the big one, the orders came back as "tonight I shall begin"
        try:
            more = call_json(after_messages(save, dict(got["ledger"], results=(list(st.get("results") or []) + got["news"]["answers"])[-RESULTS_KEEP:], asked=st.get("asked")), d0=d0, d1=d1, days=days, t1=t1, turns=turns, player=player,
                                            news=[e["what"] for e in got["news"]["history"]] + rip["heard"] + list(engine)))
            got = lined(_with_after(dict(raw, world=[]) if line else raw, more, st, d0=d0, d1=d1, t1=t1, turn=turn), told, line) or got
            told = isinstance(more, dict) and bool(_recap(more.get("recap"))) and got["news"]["recap"] == _recap(more.get("recap"))
        except Exception as e:                             # noqa: BLE001      # a crooked second answer never costs the first
            if record:
                record({"tag": "v2_chronicle_after", "turn": turn, "ok": False, "err": repr(e)[:200]})
    if got:
        got["ledger"].update(changed=list(dict.fromkeys(got["ledger"]["changed"] + rip["rows"]))[-CHANGED_KEEP:], rday=last)
        got["news"].update(ripples=rip["rows"], doubted=rip["bad"])
        if rip["heard"] and got["news"]["recap"] and not told:     # the player reads it in the passage under the turn, never as a list
            got["news"]["recap"] += "\n\n" + " ".join(rip["heard"])
    if got:                                                # kept: the next turns and the next skip start from what came of it
        got["ledger"]["results"] = (list(st.get("results") or []) + got["news"]["answers"])[-RESULTS_KEEP:]
        got["ledger"]["asked"] = got["news"]["decision"]   # a question, not a fact: how the PC answered stands in the story
    if record:
        record({"tag": "v2_chronicle", "turn": turn, "ok": got is not None, "from": d0, "to": d1,
                **({k: len(v) for k, v in got["news"].items()} if got else {}), **({"put": got["news"]["decision"]} if got and got["news"]["decision"] else {})})
    if got is None:
        return None

    def put():
        write(save.db.joinpath(*FP), got["ledger"])
        if not line:                                       # the line's own news is known already (worldline.commit)
            _learn(save, got["news"], int(t1), int(turn))
        return True
    return got["news"] if (guard or (lambda fn: fn()))(put) else None


def lined(got, told, line: bool):
    """The news of a world with a worldline: what it told, nothing the model remembered."""
    if got and line:
        got["news"]["history"] = [{"day": t["day"], "date": "", "what": t["what"]} for t in told]
    return got


def weekly_due(db, now_min: int) -> bool:
    d = load(db)["day"]
    return int(now_min) // 1440 - int(d if d is not None else 0) >= EVERY_DAYS
