"""WINGKEEP W2–W3 (12-25) · the life of one Wingman job (agent.run): on file at every step, run by the server, stopped,
gone on with, or dropped.

    _Durable/wingman/runs/<run>.json     everything the job needs to go on (messages, loop state, money) — rewritten whole
                                         before each model call and each tool, deleted when the job ends (the thread row
                                         and the session messages hold it from then on)
    start(db, make) → Job | None         one job per campaign · make(stop) → the event generator · None = one is running
    Job.stream(since)                    the events from number `since` on; the page may come and go
    settle(db)                           a job whose process died is a paused one (never goes on by itself)
    resume_args(db, run) · drop(db, run)

A paused job's work order is held in its file, not in brief.json: a question asked meanwhile never sees "build it all".
"""
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path

DIR = ("_Durable", "wingman", "runs")
active = set()                   # run ids whose generator is alive in this process
_jobs = {}                       # str(db) → the newest Job
_lock = threading.RLock()


class Gone(Exception):
    """The campaign was deleted or renamed under a running job: it ends without writing the folder back."""


def _fp(db, run) -> Path:
    if not re.fullmatch(r"wa_[0-9a-f]{8}", str(run)):
        raise ValueError("bad run id")
    return Path(db).joinpath(*DIR, f"{run}.json")


def save(db, d: dict):
    from web.engine.storage import _atomic_write_path
    if not (Path(db) / "Meta.json").is_file():
        raise Gone(str(db))
    fp = _fp(db, d["run"])
    fp.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(d, ensure_ascii=False, default=str).encode("utf-8")
    _atomic_write_path(fp, lambda f: f.write(data))


def load(db, run):
    try:
        d = json.loads(_fp(db, run).read_text(encoding="utf-8"))
    except Exception:
        return None
    return d if isinstance(d, dict) and d.get("run") == run else None


def delete(db, run):
    try:
        _fp(db, run).unlink(missing_ok=True)
    except ValueError:
        pass


def unfinished(db) -> list:
    """Oldest first."""
    d = Path(db).joinpath(*DIR)
    out = [load(db, fp.stem) for fp in d.glob("wa_*.json")] if d.is_dir() else []
    return sorted([x for x in out if x], key=lambda x: str(x.get("at") or ""))


def hold_order(db, snap: dict):
    """The order this job was building leaves brief.json for the job's own file."""
    from . import agent as AG
    b = AG.brief_open(db)
    if b and b["status"] == "go" and b.get("job") == snap["run"]:
        snap["brief"] = b
        save(db, snap)                                     # held first, then taken away: never in neither place
        Path(db).joinpath(*AG.BRIEF).unlink(missing_ok=True)


def settle(db) -> list:
    """The paused jobs (oldest first), after a job left "running" by a dead process became one."""
    from . import agent as AG
    out, logged = [], None
    for s in unfinished(db):
        if s["run"] in active:
            continue
        if s.get("status") != "paused":
            if logged is None:
                logged = {r.get("run") for r in AG.thread_rows(db, with_rewound=True)}
            if s["run"] in logged:                         # it ended; only this file was left behind
                delete(db, s["run"])
                continue
            s["status"], s["why"] = "paused", s.get("why") or "closed"
            save(db, s)
            hold_order(db, s)
        out.append(s)
    return out


def card_ids(db, s: dict) -> list:
    """Every card the job made, also one made in the instant before it died."""
    from . import cards as C
    ids = list(s.get("settled") or []) + [c["id"] for c in (s.get("loop") or {}).get("cards") or [] if c.get("status") != "noop"]
    ids += [c["id"] for c in C.pending(db) if c.get("run") == s["run"]]
    return list(dict.fromkeys(ids))


def brief_info(db, s: dict) -> dict:
    """What the page's bar shows."""
    return {"run": s["run"], "message": s.get("message") or "", "at": s.get("at"), "why": s.get("why") or "",
            "calls": s.get("calls") or 0, "cards": len(card_ids(db, s)), "usd": round(spent(s), 6),
            "todo": (s.get("loop") or {}).get("todo") or []}


def spent(s: dict) -> float:
    return float((s.get("usage") or {}).get("usd") or 0.0) + float(((s.get("loop") or {}).get("web_usage") or {}).get("usd") or 0.0)


def row(db, s: dict, answer: str, **kw) -> dict:
    """A thread row out of an unfinished job (shown while it waits · logged when it is dropped)."""
    from . import agent as AG, cards as C
    ids = card_ids(db, s)
    wait = [{**c, "tag": AG.tag_of(c["file"])} for c in C.pending(db) if c.get("run") == s["run"]]
    end = [{"type": "cards", "cards": wait}] if wait else []
    end += [{"type": "answer", "text": answer}, {"type": "done", "run": s["run"], "ok": False, "calls": s.get("calls") or 0,
                                                "cards": ids, "usage": s.get("usage") or {}, "tags": s.get("tags") or []}]
    return {"at": s.get("at"), "run": s["run"], "room": s.get("room"), "who": s.get("who"), "message": s.get("message"),
            "answer": answer, "ok": False, "calls": s.get("calls") or 0, "asked": None, "sess": s.get("sess"),
            "steps": s.get("steps") or [], "cards": ids, "tags": s.get("tags") or [], "kind": "agent",
            "trace": (s.get("trace") or []) + end, "usage": s.get("usage") or {}, "secs": s.get("secs") or 0,
            "state_before": s.get("state_before"), **kw}


def rows(db) -> list:
    from . import agent as AG
    return [row(db, s, AG.pause_words(s.get("why"), s.get("lang") or "th"), paused=True) for s in settle(db)]


def drop(db, run) -> bool:
    """The author gives the job up: its cards stay as they are, its order goes back to being talked about."""
    from . import agent as AG
    s = next((x for x in settle(db) if x["run"] == run), None)
    if not s:
        return False
    text = "ทิ้งงานนี้แล้ว การ์ดที่ทำไว้ยังอยู่" if (s.get("lang") or "th") == "th" else "This job was dropped. The cards it made are still here."
    AG._log(db, row(db, s, text, dropped=True))
    AG.stats_catch_up(db, s)
    b = s.get("brief")
    if b:
        b = {k: v for k, v in b.items() if k != "job"} | {"status": "talk"}
        if AG.brief_open(db):
            AG.brief_park(db, b)
        else:
            AG.brief_write(db, b)
    delete(db, run)
    return True


# ── the server runs it ───────────────────────────────────────────────────────────────────────────────────────────
class Job:
    def __init__(self, db, before=()):
        self.db, self.stop, self.over = str(db), threading.Event(), False
        self.events, self.cv = list(before), threading.Condition()
        self.inbox = []                                    # WINGLIVE · typed while it works, not read by it yet

    def put(self, e):
        with self.cv:
            self.events.append(e)
            self.cv.notify_all()

    def say(self, text):
        """→ the message's id · None = the job has ended."""
        with self.cv:
            if self.over:
                return None
            x = {"id": "m_" + os.urandom(4).hex(), "text": text}
            self.inbox.append(x)
            return x["id"]

    def unsay(self, mid) -> bool:
        with self.cv:
            n = len(self.inbox)
            self.inbox = [x for x in self.inbox if x["id"] != mid]
            return len(self.inbox) < n

    def take(self) -> list:
        with self.cv:
            got, self.inbox = self.inbox, []
            return got

    def run_id(self) -> str:
        return next((e.get("run") for e in self.events if e.get("type") == "start"), "") or ""

    def work(self, gen):
        from . import agent as AG
        AG._LIVE.job = self                                # this thread is the job's own
        try:
            for e in gen:
                self.put(e)
        except Gone:
            self.put({"type": "error", "code": "gone", "error": "campaign gone"})
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.runs", e)
            self.put({"type": "error", "code": "crash", "error": f"{type(e).__name__}: {str(e)[:200]}"})
        finally:
            with self.cv:
                self.over = True
                self.cv.notify_all()

    def stream(self, since=0, beat=15):
        """Events since..end · None every `beat` quiet seconds (the route sends a comment line: a page that left is noticed)."""
        i = max(0, int(since))
        while True:
            with self.cv:
                if i >= len(self.events) and not self.over:
                    self.cv.wait(beat)
                new, over = self.events[i:], self.over
            if not new:
                if over:
                    return
                yield None
            for e in new:
                yield {**e, "i": i}
                i += 1


def live(db):
    j = _jobs.get(str(db))
    return j if j and not j.over else None


def start(db, make, before=()):
    with _lock:
        if live(db):
            return None
        j = Job(db, before)
        _jobs[str(db)] = j
        threading.Thread(target=j.work, args=(make(j.stop),), daemon=True, name="wm-agent").start()
        return j


def resume(db, run):
    """Go on with a paused job → its Job · "running" · None (no such job). The file is read inside the lock: a second press
    that waited here must not start again from what the first one has already finished."""
    from . import agent as AG
    with _lock:
        if live(db):
            return "running"
        s = next((x for x in settle(db) if x["run"] == run), None)
        return start(db, lambda stop: AG.run(db, snap=s, stop=stop), before=s["trace"]) if s else None


def clear(db):
    """A reset took away what the paused jobs were about."""
    for s in settle(db):
        delete(db, s["run"])
