"""v2 · Wingman long jobs as a loop (8A contract §9, plan 12).

A big task = plan (estimate, cap) -> start -> N rounds in a daemon thread. Every round gets ONLY the
previous round's short summary (cost does not grow with rounds). Cards go to pending (never author_write)
tagged with the job id. A checkpoint file is written atomically after EVERY round, so pause / app close
resumes from the last finished round.

Locking choice: the turn slot (`web.app._claim_turn`, same as author_recording) is held for ONE ROUND
(step + cards.add + checkpoint) and released between rounds. Why: a round reads the save and writes
pending/checkpoint, so it must not interleave with a play turn; but holding it across the whole job would
lock the player out for minutes. Claim refused -> the job pauses with reason "turn_in_flight" (the player
presses resume). The other direction (play blocked while a job runs) is the coordinator's 409 via busy().
A crash between cards.add and the checkpoint redoes that round on resume (duplicate pending cards possible).
"""
import json, math, re, threading, uuid
from datetime import datetime
from pathlib import Path

_list = list           # the contract name `list` is re-bound below
CAP = {"calls": 40, "thb": 30.0}
JOBS_DIR = ("_Durable", "wingman_jobs")
STATES = ("planned", "running", "paused", "done", "cancelled", "failed")

class JobError(Exception):
    def __init__(self, code, msg=""):
        super().__init__(msg or code)
        self.code = code

_threads = {}    # (db, id) -> Thread
_flags = {}      # (db, id) -> {"pause": bool, "cancel": bool}
_lock = threading.RLock()

def _now():
    return datetime.now().isoformat(timespec="seconds")

def _dir(db):
    return Path(db).joinpath(*JOBS_DIR)

def _path(db, jid):
    if not re.fullmatch(r"j_[0-9a-f]{8}", str(jid)):
        raise JobError("bad_id")
    return _dir(db) / f"{jid}.json"

def _write(db, job):
    from web.engine.storage import _atomic_write_path
    job["updated"] = _now()
    data = json.dumps(job, ensure_ascii=False, indent=1).encode("utf-8")
    _atomic_write_path(_path(db, job["id"]), lambda f: f.write(data))

def _alive(db, jid):
    t = _threads.get((str(db), jid))
    return bool(t and t.is_alive())

def _load(db, jid):
    fp = _path(db, jid)
    if not fp.exists():
        raise JobError("not_found")
    job = json.loads(fp.read_text(encoding="utf-8"))
    if job.get("state") == "running" and not _alive(db, jid):
        job["state"] = "paused"            # app closed mid-way: the thread died with it
        job.setdefault("reason", "interrupted")
    return job

# ---------------------------------------------------------------- plan
def plan(db, *, room, skill, task, items, per_round=5, price_per_call_thb, sec_per_call):
    items, per_round = max(1, int(items)), max(1, int(per_round))
    rounds = math.ceil(items / per_round)
    calls = rounds
    cost = round(calls * float(price_per_call_thb), 2)
    minutes = round(calls * float(sec_per_call) / 60.0, 1)
    cap_ok = calls <= CAP["calls"] and cost <= CAP["thb"] + 1e-9
    options = []
    if not cap_ok:
        fit_calls = CAP["calls"]
        if price_per_call_thb > 0:
            fit_calls = min(fit_calls, int(CAP["thb"] // float(price_per_call_thb)))
        rec = max(1, fit_calls) * per_round
        rec = min(rec, items)
        small = max(1, min(rec, items // 10 or 1))
        options = [
            {"id": "recommend", "items": rec, "label": {"th": f"ทำ {rec} รายการที่สำคัญก่อน (แนะนำ)", "en": f"Do the {rec} most important first (recommended)"}},
            {"id": "shrink", "items": small, "label": {"th": f"ย่อส่วน: {small} รายการ", "en": f"Scale down: {small} items"}},
            {"id": "all", "items": items, "confirm": [f"ยืนยัน {items}", f"confirm {items}"],
             "label": {"th": f'ทำทั้งหมดจริง ๆ — พิมพ์ "ยืนยัน {items}"', "en": f'Everything — type "confirm {items}"'}},
        ]
    p = {"id": "j_" + uuid.uuid4().hex[:8], "rounds": rounds, "calls": calls, "cost_thb": cost,
         "minutes": minutes, "cap_ok": cap_ok, "options": options,
         "room": room, "skill": skill, "task": task, "items": items, "per_round": per_round}
    _write(db, {"id": p["id"], "plan": p, "state": "planned", "round": 0, "summary": "", "issues": [],
                "cost_thb": 0.0, "cards": [], "names": [], "updated": _now()})
    return p

# ---------------------------------------------------------------- checks
def _card_name(c):
    a = c.get("after")
    if isinstance(a, dict) and isinstance(a.get("name"), str):
        return a["name"].strip()
    if c.get("key", "").endswith("name") and isinstance(a, str):
        return a.strip()
    return None

def _save_names(db):
    out = set()
    for fp in Path(db).glob("Actors/*/identity.json"):
        try:
            n = (json.loads(fp.read_text(encoding="utf-8")) or {}).get("name")
        except Exception:
            continue
        if isinstance(n, str) and n.strip():
            out.add(n.strip().casefold())
    return out

def check_round(db, job, cards) -> list:
    """8A: a name repeated inside the round, with an earlier round of this job, or already in the save."""
    seen = {str(n).casefold() for n in job.get("names", [])}
    save = _save_names(db)
    issues, here = [], set()
    for c in cards or []:
        n = _card_name(c)
        if not n:
            continue
        k = n.casefold()
        if k in here:
            issues.append(f"duplicate name in round: {n}")
        elif k in seen:
            issues.append(f"duplicate name from earlier round: {n}")
        elif k in save:
            issues.append(f"name already in save: {n}")
        here.add(k)
    return issues

# ---------------------------------------------------------------- runner
def _claim():
    import web.app as A
    return A._claim_turn, A._release_turn

def _run(db, jid, step):
    key, fl = (str(db), jid), _flags[(str(db), jid)]
    claim, release = _claim()
    try:
        while True:
            job = json.loads(_path(db, jid).read_text(encoding="utf-8"))
            if fl["cancel"]:
                job["state"] = "cancelled"; _write(db, job); return
            if fl["pause"]:
                job["state"] = "paused"; job["reason"] = "user"; _write(db, job); return
            if job["round"] >= job["plan"]["rounds"]:
                job["state"] = "done"; _write(db, job); return
            token, _holder = claim(str(db))
            if token is None:
                job["state"] = "paused"; job["reason"] = "turn_in_flight"; _write(db, job); return
            try:
                n = job["round"] + 1
                try:
                    res = step(Path(db), job, n, job.get("summary", "")) or {}
                    cards = _list(res.get("cards") or [])
                    for c in cards:
                        c["job"] = jid
                    if cards:
                        from web.v2.wingman import cards as _cards
                        _cards.add(Path(db), cards)
                except Exception as e:
                    job["state"] = "failed"; job["reason"] = f"{type(e).__name__}: {e}"[:300]
                    _write(db, job); return
                job["issues"] = _list(job.get("issues", [])) + [
                    {"round": n, "text": t} for t in check_round(db, job, cards)]
                job["names"] = _list(job.get("names", [])) + [x for x in map(_card_name, cards) if x]
                job["cards"] = _list(job.get("cards", [])) + [c.get("id") for c in cards]
                job["summary"] = str(res.get("summary", ""))
                job["cost_thb"] = round(float(job.get("cost_thb", 0)) + float(res.get("cost_thb", 0) or 0), 4)
                job["round"] = n
                job["state"] = "running"; job.pop("reason", None)
                _write(db, job)                      # checkpoint after EVERY round
            finally:
                release(str(db), token)
    finally:
        _threads.pop(key, None)

def _launch(db, jid, step):
    key = (str(db), jid)
    with _lock:
        if _alive(db, jid):
            raise JobError("already_running")
        if busy(db):
            raise JobError("job_busy")
        claim, release = _claim()
        t, _h = claim(str(db))                       # refuse up front if a play turn is running
        if t is None:
            raise JobError("turn_in_flight")
        release(str(db), t)
        _flags[key] = {"pause": False, "cancel": False}
        job = json.loads(_path(db, jid).read_text(encoding="utf-8"))
        job["state"] = "running"; job.pop("reason", None)
        _write(db, job)
        th = threading.Thread(target=_run, args=(db, jid, step), daemon=True, name=f"wm-job-{jid}")
        _threads[key] = th
        th.start()
    return job

def start(db, plan_id, *, step, confirm_text=None):
    job = _load(db, plan_id)
    if job["state"] != "planned":
        raise JobError("not_planned")
    p = job["plan"]
    if not p["cap_ok"]:
        ok = {f"ยืนยัน {p['items']}", f"confirm {p['items']}"}
        if (confirm_text or "").strip() not in ok:
            raise JobError("over_cap", "type the exact confirmation")
    return _launch(db, plan_id, step)

def resume(db, jid, step):
    job = _load(db, jid)
    if job["state"] not in ("paused", "failed"):
        raise JobError("not_resumable")
    return _launch(db, jid, step)

def pause(db, jid):
    job = _load(db, jid)
    fl = _flags.get((str(db), jid))
    if fl and _alive(db, jid):
        fl["pause"] = True                          # cooperative: honoured between rounds
    return job

def cancel(db, jid):
    job = _load(db, jid)
    fl = _flags.get((str(db), jid))
    if fl and _alive(db, jid):
        fl["cancel"] = True
    elif job["state"] in ("planned", "paused", "failed"):
        job["state"] = "cancelled"; _write(db, job)
    return job

def join(db, jid, timeout=2.0):
    t = _threads.get((str(db), jid))
    if t:
        t.join(timeout)
    return status(db, jid)

def status(db, jid):
    return _load(db, jid)

def list_jobs(db):
    out = []
    for fp in sorted(_dir(db).glob("j_*.json")):
        try:
            out.append(_load(db, fp.stem))
        except Exception:
            pass
    return out

list = list_jobs        # contract name; defined after internal uses of the builtin

def busy(db):
    """Job id of a job running in this process, else None (coordinator turns this into 409 wingman_job)."""
    for fp in sorted(_dir(db).glob("j_*.json")):
        if _alive(db, fp.stem):
            return fp.stem
    return None

# ---------------------------------------------------------------- routes
def register(bp):
    from flask import jsonify, request

    def _db():
        """The addressed save — a save that is not v2 is refused like every other Wingman route (§7)."""
        import web.app as A
        db = A.get_db(A.load_cfg())
        if not A.is_v2_save(db):
            raise JobError("not_v2", "not a v2 save")
        return db

    def _err(e, code=400):
        return jsonify({"ok": False, "error_code": e.code, "error": str(e)}), {
            "not_found": 404, "turn_in_flight": 409, "job_busy": 409, "already_running": 409}.get(e.code, code)

    def _step():
        try:
            from web.v2.wingman import orchestrator as O
            return getattr(O, "job_step")
        except (ImportError, AttributeError):
            return None

    @bp.route("/job/plan", methods=["POST"])
    def job_plan():
        b = request.get_json(silent=True) or {}
        try:
            db = _db()
        except JobError as e:
            return _err(e)
        from web.v2.wingman import registry as REG      # a plan names a real skill — else round 1 fails after the author said yes
        _sk = REG.get(b.get("room", ""), b.get("skill", ""))
        if _sk is None or _sk.kind != "write":          # 8B-B5 · a read/draft skill makes no cards — no long job of it
            return jsonify({"ok": False, "error_code": "unknown_skill",
                            "error": f"unknown skill: {b.get('room', '')}/{b.get('skill', '')}"}), 400
        try:
            p = plan(db, room=b.get("room", ""), skill=b.get("skill", ""), task=b.get("task", ""),
                     items=b.get("items", 1), per_round=b.get("per_round", 5),
                     price_per_call_thb=float(b.get("price_per_call_thb", 0.5)),
                     sec_per_call=float(b.get("sec_per_call", 20)))
        except (TypeError, ValueError) as e:
            return jsonify({"ok": False, "error_code": "bad_args", "error": str(e)}), 400
        return jsonify({"ok": True, "plan": p})

    @bp.route("/job/start", methods=["POST"])
    def job_start():
        b = request.get_json(silent=True) or {}
        step = _step()
        if step is None:
            return jsonify({"ok": False, "error_code": "no_step"}), 501
        try:
            return jsonify({"ok": True, "job": start(_db(), b.get("plan_id", ""), step=step,
                                                     confirm_text=b.get("confirm_text"))})
        except JobError as e:
            return _err(e)

    @bp.route("/job/<jid>", methods=["GET"])
    def job_get(jid):
        try:
            return jsonify({"ok": True, "job": status(_db(), jid)})
        except JobError as e:
            return _err(e)

    @bp.route("/job/<jid>/pause", methods=["POST"])
    def job_pause(jid):
        try:
            return jsonify({"ok": True, "job": pause(_db(), jid)})
        except JobError as e:
            return _err(e)

    @bp.route("/job/<jid>/cancel", methods=["POST"])
    def job_cancel(jid):
        try:
            return jsonify({"ok": True, "job": cancel(_db(), jid)})
        except JobError as e:
            return _err(e)

    @bp.route("/job/<jid>/resume", methods=["POST"])
    def job_resume(jid):
        step = _step()
        if step is None:
            return jsonify({"ok": False, "error_code": "no_step"}), 501
        try:
            return jsonify({"ok": True, "job": resume(_db(), jid, step)})
        except JobError as e:
            return _err(e)
