"""v2 · Wingman routes (8A contract §7) — a Flask Blueprint under /api/v2/wingman.

Every route addresses its campaign the way every other route does (`?campaign=` or "campaign" in the JSON body →
web.app.get_db); a save that is not v2 answers 400 not_v2. Two exceptions, on purpose: POST /create makes a save (there
is none yet) and GET /skills lists the skill menu, which does not depend on any save.
web.app is imported lazily inside each view: this module is imported BY web.app (register_blueprint), so a top-level
import would be circular.
"""
import hashlib, json, re, secrets

from flask import Blueprint, Response, jsonify, request

bp = Blueprint("wingman_v2", __name__, url_prefix="/api/v2/wingman")

ROOMS = ("world", "pc", "npc", "plot")


def _A():
    import web.app as A
    return A


def _err(code, msg="", status=400, **kw):
    return jsonify({"ok": False, "error_code": code, "error": msg or code, **kw}), status


def _db():
    """(db, None) or (None, error response)."""
    A = _A()
    db = A.get_db(A.load_cfg())
    if not A.is_v2_save(db):
        return None, _err("not_v2", "not a v2 save")
    return db, None


def _body():
    return request.get_json(force=True, silent=True) or {}


def _room_arg(v, required=False):
    v = (v or "").strip()
    if not v:
        return (None, _err("bad_room", "room required")) if required else ("", None)
    if v not in ROOMS:
        return None, _err("bad_room", f"room is one of {ROOMS}")
    return v, None


def _in_flight():
    return _err("turn_in_flight", "a play turn is running on this campaign", 409)


@bp.route("/create", methods=["POST"])
def create():
    from . import newsave
    b = _body()
    try:
        d = newsave.create(b.get("name") or "", b.get("campaign_type") or "oc", b.get("source") or "")
    except newsave.NewSaveError as e:
        return _err(e.code, str(e), 409 if e.code == "exists" else 400)
    return jsonify({"ok": True, "campaign": d.name, "engine": "v2"})


@bp.route("/skills", methods=["GET"])
def skills():
    from . import orchestrator as O
    room, bad = _room_arg(request.args.get("room"))
    if bad:
        return bad
    lang = request.args.get("lang") or "th"
    db = None
    if request.args.get("campaign"):                 # the page names its save → a mature-only skill shows only there
        db, bad = _db()
        if bad:
            db = None
    return jsonify({"ok": True, "skills": O.skills_menu(room, lang if lang in ("th", "en") else "th", db)})


def _deep_pref(db) -> bool:
    """Think before answering: what the author set in this campaign, else OFF (เจ้านายสั่ง 12-31 · it costs too much as a default)."""
    try:
        return json.loads((db / "_Durable" / "wingman" / "prefs.json").read_text(encoding="utf-8")).get("deep") is True
    except Exception:
        return False


@bp.route("/prefs", methods=["GET", "POST"])
def prefs():
    """WINGCLAUDE W2 (12-16) · per-save Wingman preferences in `_Durable/wingman/prefs.json`.
    Current key: deep (think before answering) — default False (12-31)."""
    db, bad = _db()
    if bad:
        return bad
    fp = db / "_Durable" / "wingman" / "prefs.json"
    cur = {"deep": False}
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            cur.update(d)
    except Exception:
        pass
    if request.method == "POST":
        b = _body()
        if "deep" in b:
            cur["deep"] = bool(b.get("deep"))
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
    return jsonify({"ok": True, **cur})

@bp.route("/orders", methods=["GET", "POST"])
def orders():
    """WINGRULES · the author's standing orders. GET → {text, n, max} · POST {text, base} (base = the text the window opened
    with; 409 `changed` when a card or another tab wrote it since)."""
    from . import orders as OR
    db, bad = _db()
    if bad:
        return bad
    if request.method == "POST":
        b = _body()
        t = b.get("text")
        if not isinstance(t, str):
            return _err("bad_text", "text required")
        if len(t) > OR.MAX:
            return _err("too_long", f"{OR.MAX} characters at most")
        with _A().campaign_lock(db):
            if OR.lines(b.get("base")) != OR.lines(OR.read(db)):
                return _err("changed", "the orders changed since this window opened", 409)
            OR.save(db, t)
    t = OR.read(db)
    return jsonify({"ok": True, "text": t, "n": len(OR.lines(t)), "max": OR.MAX, "answered": OR.answered(db)})


@bp.route("/orders/keep", methods=["POST"])
def orders_keep():
    """WINGPICK ข้อ 13 · the author's press under an answer: {text, yes}. yes = one more standing order · no = not offered again."""
    from . import orders as OR
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    t = " ".join(str(b.get("text") or "").split())[:200]
    if not t:
        return _err("empty", "text required")
    with _A().campaign_lock(db):
        if not OR.answer_keep(db, t, bool(b.get("yes"))):
            return _err("too_long", f"{OR.MAX} characters at most")
    return jsonify({"ok": True})


@bp.route("/send", methods=["POST"])
def send():
    from . import orchestrator as O
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    room, bad = _room_arg(b.get("room"), required=True)
    if bad:
        return bad
    msg = str(b.get("message") or "").strip()
    if not msg:
        return _err("empty", "message required")
    skill = (b.get("skill") or "").strip() or None
    raw_deep = b.get("deep")
    deep, lang = bool(raw_deep), (b.get("lang") or "th")
    agent_deep = _deep_pref(db) if raw_deep is None else bool(raw_deep)
    who = str(b.get("who") or "").strip() or None          # 8D · the NPC room's selected person
    from . import registry as RG
    if who is not None and (room != "npc" or not RG.who_ok(who)):
        return _err("bad_who", "who: an NPC id, NPC room only")
    llm = O.real_llm
    from . import agent as AG
    if AG.flag_ok(db):               # W6 · an agent save: no router — the message (a "/skill …" too) goes to the agent as written
        def gen():
            for ev in AG.run(db, room, msg, who=who, lang=lang, deep=agent_deep):
                yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        return Response(gen(), mimetype="text/event-stream",
                        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    def gen():                       # db resolved above: the stream outlives the request context
        for ev in O.run(db, room, msg, skill=skill, deep=deep, lang=lang, llm=llm, who=who):
            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@bp.route("/agent", methods=["POST"])
def agent():
    """WINGAGENT W2 · the tool-agent loop (web/v2/wingman/agent.py) — ONLY on a save whose Meta.json carries
    `wingagent: true` (a __wa_ copy made by tools/agent_copy.py · D5). Every write is a card; SSE like /send."""
    from . import agent as AG
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return _err("not_agent_save", "the agent runs only on a copy marked wingagent (tools/agent_copy.py)", 403)
    b = _body()
    if str(b.get("room") or "").strip() == "all":     # W4 · the one room with no chip
        room = "all"
    else:
        room, bad = _room_arg(b.get("room"), required=True)
        if bad:
            return bad
    msg = str(b.get("message") or "").strip()
    if not msg:
        return _err("empty", "message required")
    who = str(b.get("who") or "").strip() or None
    lang = b.get("lang") or "th"
    raw_deep = b.get("deep")
    deep = _deep_pref(db) if raw_deep is None else bool(raw_deep)

    from . import runs as RU                       # WINGKEEP W3 · the server runs the job; this stream only watches it
    job = RU.start(db, lambda stop: AG.run(db, room, msg, who=who, lang=lang, deep=deep, stop=stop))
    return _watch(job) if job else _running()


def _running():
    return _err("wingman_running", "วิงแมนกำลังทำงานอยู่ในแคมเปญนี้ หยุดงานก่อนแล้วลองอีกครั้ง", 409)


def _watch(job, since=0):
    def gen():
        for ev in job.stream(since):
            yield ": wait\n\n" if ev is None else "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@bp.route("/agent/run", methods=["GET"])
def agent_run():
    """WINGKEEP W3 · {live: {run, message, n} | null, paused: [{run, message, why, calls, cards, usd, todo}]}"""
    from . import agent as AG, runs as RU
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return jsonify({"ok": True, "live": None, "paused": []})
    job = RU.live(db)
    s = RU.load(db, job.run_id()) if job and job.run_id() else None
    return jsonify({"ok": True, "live": {"run": job.run_id(), "message": (s or {}).get("message") or "", "n": len(job.events),
                             "said": list(job.inbox)} if job else None,
                    "paused": [RU.brief_info(db, x) for x in RU.settle(db)]})


@bp.route("/agent/run/watch", methods=["POST"])
def agent_watch():
    """The running job's events from {since} on."""
    from . import runs as RU
    db, bad = _db()
    if bad:
        return bad
    job = RU.live(db)
    try:
        since = int(_body().get("since") or 0)
    except (TypeError, ValueError):
        since = 0
    return _watch(job, since) if job else _err("not_running", "no job is running", 404)


@bp.route("/agent/run/<act>", methods=["POST"])
def agent_run_act(act):
    """stop · say {text} · unsay {id} · ask {text} (WINGPICK ข้อ 25 · a question beside the job → {answer}) · resume {run} (streams like /agent, the earlier steps first) · drop {run}"""
    from . import agent as AG, runs as RU
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return _err("not_agent_save", "agent saves only", 400)
    if act == "stop":
        job = RU.live(db)
        if not job:
            return _err("not_running", "no job is running", 404)
        job.stop.set()
        return jsonify({"ok": True})
    if act in ("say", "unsay"):                    # WINGLIVE ข้อ 24 · typed while the job works · taken back before it was read
        job, b = RU.live(db), _body()
        if act == "unsay":
            return jsonify({"ok": True}) if job and job.unsay(str(b.get("id") or "")) else _err("already_read", "read already", 409)
        text = str(b.get("text") or "").strip()[:8000]
        if not text:
            return _err("empty", "text required")
        mid = job.say(text) if job else None
        return jsonify({"ok": True, "id": mid}) if mid else _err("not_running", "no job is running", 404)
    if act == "ask":
        b = _body()
        text = str(b.get("text") or "").strip()[:4000]
        if not text:
            return _err("empty", "text required")
        ans = AG.aside(db, text, b.get("lang") or "th")
        if ans is None:
            return _err("not_running", "no job is running", 404)
        return jsonify({"ok": True, "answer": ans}) if ans else _err("no_answer", "the model gave no answer", 502)
    if act not in ("resume", "drop"):
        return _err("bad_act", "stop · resume · drop · say · unsay · ask", 404)
    run = str(_body().get("run") or "")
    if act == "drop":
        if RU.live(db):
            return _running()
        return jsonify({"ok": True}) if RU.drop(db, run) else _err("not_found", "no such paused job", 404)
    job = RU.resume(db, run)
    if job is None:
        return _err("not_found", "no such paused job", 404)
    return _running() if job == "running" else _watch(job)


@bp.before_app_request
def _hold_resets():
    """WINGKEEP W3 · what replaces the save under a running job waits until the author stops it. (A delete goes through:
    the job sees the folder is gone and ends.)"""
    if request.method != "POST" or request.path not in HOLD:
        return None
    from . import runs as RU
    b = request.get_json(force=True, silent=True)
    b = b if isinstance(b, dict) else {}
    p = _A()._campaign_path(str(b.get("name") or b.get("old") or "").strip())
    return _running() if p is not None and RU.live(p) else None


HOLD = {f"/api/campaigns/{x}" for x in ("reset-play", "reset-character", "reset-plot", "reset-world", "rename")}


@bp.route("/context", methods=["GET"])
def context():
    """WINGCLAUDE W3 (12-16) · context meter of this save: last prompt tokens vs the model window + save-session cost."""
    from . import agent as AG
    db, bad = _db()
    if bad:
        return bad
    return jsonify(AG.context_info(db))


@bp.route("/session/new", methods=["POST"])
def session_new():
    """WINGCLAUDE W3 · summarize the current session (one model call), open the next one, add the divider row."""
    from . import agent as AG
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return _err("not_agent_save", "agent saves only", 400)
    from . import runs as RU
    if RU.live(db):
        return _running()
    return jsonify(AG.start_new_session(db))

@bp.route("/health", methods=["GET"])
def health_get():
    """WINGCLAUDE W4 (12-16) · the save's health check (real readers, no model) + broken.json + snapshot names."""
    from . import health as HE, snapshot as SNAP
    db, bad = _db()
    if bad:
        return bad
    hc = HE.check(db)
    try:
        br = HE.broken_read(db)
    except Exception:
        br = None
    return jsonify({**hc, "broken": br, "snapshots": SNAP.list_snapshots(db)})


@bp.route("/restore", methods=["POST"])
def restore():
    """WINGCLAUDE W4 · put the newest snapshot (or {name}) back; re-runs health after."""
    from . import agent as AG, health as HE, snapshot as SNAP
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return _err("not_agent_save", "agent saves only", 400)
    from . import runs as RU
    if RU.live(db):
        return _running()
    b = _body()
    res = SNAP.restore(db, b.get("name"))
    if not res.get("ok"):
        return jsonify({**res, "health": HE.check(db)}), 400
    hc = HE.after_write(db)
    return jsonify({**res, "health": hc})

@bp.route("/thread", methods=["GET"])
def thread():
    """WINGAGENT W4 · the one room: {agent: the save runs the agent, rows: the newest 100 runs (?before=<run> the 100
    before it), more, tags: every chip a row carries}. A save with no flag answers agent False and no rows."""
    from . import agent as AG
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return jsonify({"ok": True, "agent": False, "rows": [], "more": False, "tags": []})
    rows, more = AG.thread_page(db, before=request.args.get("before") or None)
    tags = []
    for r in AG.thread_rows(db):
        for t in r.get("tags") or []:
            if t not in tags:
                tags.append(t)
    return jsonify({"ok": True, "agent": True, "rows": rows, "more": more, "tags": tags})


@bp.route("/brief", methods=["GET"])
def brief():
    """R3 12-04 · the work order now open ({brief: null} when none) — the page draws its checklist and buttons."""
    from . import agent as AG
    db, bad = _db()
    if bad:
        return bad
    b = AG.brief_open(db) if AG.flag_ok(db) else None
    if b:
        b = {**b, "left": AG.brief_left(b)}
    shelf = [{"id": x["id"], "what": x.get("what") or "", "n": len([i for i in x.get("items") or [] if str(i.get("a") or "").strip()])}
             for x in AG.shelf_read(db)] if AG.flag_ok(db) else []     # FB7 · orders put aside, to switch back
    return jsonify({"ok": True, "brief": b, "shelf": shelf})


@bp.route("/brief/<act>", methods=["POST"])
def brief_act(act):
    """R3 · POST /brief/go = the author's press (FB6: one button "สร้าง" · what is empty the build fills) · /brief/talk =
    "คุยต่อ" (back to notes) · /brief/cancel = drop it.
    The page then sends the start message; the agent builds in that turn and its cards go in at once."""
    from . import agent as AG
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return _err("not_agent_save", "agent saves only", 400)
    if act == "go":
        b = AG.brief_go(db, free=bool(_body().get("free")))
        if not b:
            return _err("no_brief", "no open work order", 404)
        return jsonify({"ok": True, "brief": b})
    if act == "talk":                               # FB6 · "คุยต่อ": back to notes, off the author's screen
        return jsonify({"ok": True, "brief": AG.brief_talk(db) or None})
    if act == "switch":                             # FB7 12-05 · back to an order put aside (the open one goes on the shelf)
        b = AG.brief_unpark(db, str(_body().get("id") or ""))
        if not b:
            return _err("no_brief", "no such order on the shelf", 404)
        return jsonify({"ok": True, "brief": b})
    if act == "edit":                               # WINGPICK ข้อ 15 · the author's own hand on the plan, no model
        from . import runs as RU
        if RU.live(db):
            return _running()
        d = _body()
        items = [x for x in d.get("items") or [] if isinstance(x, dict)][:60]
        b = AG.brief_edit(db, d.get("id"), d.get("was"), items)
        return jsonify({"ok": True, "brief": b}) if b else _err("changed", "the plan changed since this window opened", 409)
    if act == "cancel":
        b = AG.brief_open(db)
        if b:
            b["status"] = "cancel"
            AG.brief_write(db, b)
        return jsonify({"ok": True})
    return _err("bad_act", "go · talk · switch · edit · cancel", 404)


@bp.route("/thread/rewind", methods=["GET", "POST"])
def thread_rewind():
    """R4 12-04 · the agent thread: take back run `from` and every run after it (their saves undone, their waiting cards
    rejected, the agent's task list / onboarding / work order back to before it). GET ?from= = what it would take (the
    page asks first) · POST {from} = do it → {message} of that run (regenerate / edit-and-resend use it)."""
    from . import agent as AG
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    if not AG.flag_ok(db):
        return _err("not_agent_save", "agent saves only", 400)
    frm = str((_body().get("from") if request.method == "POST" else request.args.get("from")) or "").strip()
    if not frm:
        return _err("no_from", "from: a run id")
    if request.method == "GET":
        p = AG.rewind_plan(db, frm)
        return jsonify(p), (200 if p.get("ok") else 409 if p.get("error") == "reset_between" else 404)
    from . import runs as RU
    if RU.live(db):
        return _running()
    try:
        res = AG.rewind_from(db, frm)
    except A.AuthorTurnInFlight:
        return _in_flight()
    if res.get("error") == "not_found":
        return jsonify(res), 404
    if res.get("error") == "reset_between":
        return jsonify(res), 409
    return jsonify(res), (200 if res.get("ok") else 500)


@bp.route("/offer/accept", methods=["POST"])
def offer_accept():
    """แผนวิงแมนคุยได้ K2 · the author pressed save under a reply: run the offer's skills on their briefs and write the
    plain cards at once (decision §6.1). `skills` = the ids the author ticked (missing = all). SSE like /send."""
    from . import chat as CH, orchestrator as O
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    oid = str(b.get("offer") or "").strip()
    op = CH.get_offer(db, oid) if oid else None
    if not op:
        return _err("no_offer", "offer: an id this save has", 404)
    if op.get("status") != "open":
        return _err("offer_closed", f"offer is {op.get('status')}", 409)
    picks = b.get("skills")
    picks = [str(x) for x in picks] if isinstance(picks, list) else None
    lang = b.get("lang") or "th"
    llm = O.real_llm

    def gen():
        for ev in CH.accept_round(db, oid, picks, lang=lang, llm=llm):
            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@bp.route("/offer/dismiss", methods=["POST"])
def offer_dismiss():
    from . import chat as CH
    db, bad = _db()
    if bad:
        return bad
    oid = str(_body().get("offer") or "").strip()
    op = CH.get_offer(db, oid) if oid else None
    if not op:
        return _err("no_offer", "offer: an id this save has", 404)
    if op.get("status") == "open":
        CH.set_status(db, oid, "dismissed")
    return jsonify({"ok": True, "offer": CH.get_offer(db, oid)})


@bp.route("/offers", methods=["GET"])
def offers():
    """The room's offers by id (the page repaints the bar of a replayed round from the offer's status now)."""
    from . import chat as CH
    db, bad = _db()
    if bad:
        return bad
    room, bad = _room_arg(request.args.get("room"))
    if bad:
        return bad
    return jsonify({"ok": True, "offers": {k: v for k, v in CH._offers(db).items() if not room or v.get("room") == room}})


@bp.route("/source", methods=["GET", "POST"])
def source():
    """FANFIC2 · GET = the step a fanfic save's set-up is at (nothing for oc). POST {answers} = one popup; the start is the
    author's own click, so it is saved at once. POST {accept: {drop, on, edit}} = the summary page's one press."""
    from web.v2.canon import setup as SET, source as SRC_
    from . import cards as C
    db, bad = _db()
    if bad:
        return bad
    if request.method == "GET":
        lang = request.args.get("lang") or "th"
        st = SRC_.step(db)
        if st.get("step") == "find" and request.args.get("find"):     # FF2 · the search itself (a few seconds)
            from web.v2.canon import wiki as W
            found = W.find(SRC_.load(db)["title"])
            SRC_.state_put(db, found=found)
            return jsonify({"ok": True, "step": "ask", "questions": [SRC_.wiki_question(db, found, lang)]})
        from web.v2 import realfolk as RF                 # REALFOLK 12-30 · an own story in real history: its real people
        if not SRC_.load(db) and RF.enabled(db):
            st = RF.step(db)
            return jsonify({"ok": True, "source": {}, "questions": [], "history": True, **st, **({"pack": RF.view(db)} if st.get("step") == "review" else {})})
        out = {"ok": True, "source": SRC_.load(db), "waiting": False, **st, "questions": SRC_.questions(db, lang) if st.get("step") == "ask" else []}
        if st.get("step") == "review":
            from web.v2.canon import pack as PK
            out["pack"] = PK.view(db, SET.draft(db))
        return jsonify(out)
    b = _body()
    if not SRC_.load(db):
        from web.v2 import realfolk as RF
        if not RF.enabled(db):
            return _err("not_fanfic", "this campaign is not a fanfic")
        try:
            if isinstance(b.get("accept"), dict):
                return jsonify(RF.accept(db, b["accept"]))
            w = b.get("which") if isinstance(b.get("which"), dict) else {}
            RF.choose(db, str(w.get("id") or ""), str(w.get("title") or ""))
            return jsonify({"ok": True, "next": True})
        except ValueError as e:
            return _err("bad_answers", str(e))
        except Exception as e:
            if type(e).__name__ == "AuthorTurnInFlight":
                return _in_flight()
            raise
    try:
        if isinstance(b.get("accept"), dict):
            return jsonify(SET.accept(db, b["accept"]))
        ans = b.get("answers")
        if not isinstance(ans, dict) or not ans:
            return _err("bad_answers", "answers: a non-empty object")
        if "wiki" in ans:
            if not SRC_.take_wiki(db, ans["wiki"]):
                return _err("bad_wiki", "อ่านวิกินี้ไม่ได้ ใช้ได้เฉพาะที่อยู่ *.fandom.com")
            return jsonify({"ok": True, "next": True})
        if "pc" in ans or "mend" in ans:
            if not SRC_.load(db).get("wiki"):
                return _err("no_wiki", "no wiki was chosen")
            SET.answer(db, ans)
            return jsonify({"ok": True, "next": True})
        C.drop(db, [c["id"] for c in C.pending(db) if c.get("file") == SRC_.FILE])       # an older version left one waiting
        res = SET.land(db, [{"file": SRC_.FILE, "key": "", "value": SRC_.from_answers(db, ans), "big": False,
                             "address": {"th": "ต้นฉบับแฟนฟิค", "en": "Fan fiction source"}}], "author")
        if res["failed"]:
            return _err("not_saved", res["failed"][0]["error"])
        SET.place_start(db)
        return jsonify({"ok": True, "next": True})
    except ValueError as e:
        return _err("bad_answers", str(e))
    except Exception as e:
        if type(e).__name__ == "AuthorTurnInFlight":
            return _err("turn_in_flight", "a turn is running", 409)
        raise


@bp.route("/timeline", methods=["GET"])
def canon_timeline():
    """FANFIC2 FF4 · the original's line in this save ({} = none); `ahead` is sent, the page keeps it folded (G6)."""
    from web.v2.canon import source as SRC_, timeline as TL
    db, bad = _db()
    if bad:
        return bad
    return jsonify({"ok": True, "fanfic": bool(SRC_.load(db)), "timeline": TL.panel(db)})


@bp.route("/pending", methods=["GET"])
def pending():
    from . import cards as C
    db, bad = _db()
    if bad:
        return bad
    room, bad = _room_arg(request.args.get("room"))
    if bad:
        return bad
    try:                                   # STALECARD 12-19 · landed cards are cleared before the page lists them
        C.sweep(db)
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("wingman.sweep", e)
    return jsonify({"ok": True, "cards": C.pending(db, room or None)})


@bp.route("/confirm", methods=["POST"])
def confirm():
    from . import apply as AP
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    ids = b.get("ids")
    if not isinstance(ids, list) or not ids:
        return _err("bad_ids", "ids: a non-empty list")
    edits = b.get("edits") if isinstance(b.get("edits"), dict) else None
    try:
        res = AP.confirm(db, [str(i) for i in ids], by="author", edits=edits)
    except A.AuthorTurnInFlight:
        return _in_flight()
    try:                                          # REALFOLK 12-30 · somebody new: the records are opened by themselves, the page asks once
        from web.v2 import realfolk as RF
        more = RF.step(db).get("step") == "wait"
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("realfolk.confirm", e)
        more = False
    try:                                          # WINGCLAUDE W4 · report the save's health right after the write batch
        from . import health as HE
        hc = HE.check(db)
    except Exception:
        hc = None
    return jsonify({"ok": all(r.get("ok") and r.get("read_back_ok") for r in res), "results": res,
                    **({"health": hc} if hc else {}), **({"history": True} if more else {})})


@bp.route("/reject", methods=["POST"])
def reject():
    from . import apply as AP
    db, bad = _db()
    if bad:
        return bad
    ids = _body().get("ids")
    if not isinstance(ids, list) or not ids:
        return _err("bad_ids", "ids: a non-empty list")
    return jsonify({"ok": True, "result": AP.reject(db, [str(i) for i in ids])})


@bp.route("/undo", methods=["POST"])
def undo():
    from . import apply as AP
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    seq = _body().get("seq")
    if isinstance(seq, bool) or not isinstance(seq, int):
        return _err("bad_seq", "seq: an integer")
    try:
        res = AP.undo(db, seq)
    except A.AuthorTurnInFlight:
        return _in_flight()
    except (ValueError, KeyError) as e:
        return _err("undo_refused", str(e))
    ok = bool(res.get("ok")) if isinstance(res, dict) else bool(res)
    if ok:
        _sweep(db)
    return jsonify({"ok": ok, "result": res}), (200 if ok else 400)


def _sweep(db):
    """RSET 10-13 · an undo writes back the value a card replaced — one that may still name a person/place removed
    since (the ship's owner came back as the deleted mother). Pointers at a removed thing that is still gone → unlinked."""
    try:
        from web.v2 import refs as REFS
        REFS.sweep(db)
    except Exception as e:                       # the undo itself is done; a sweep that fails must not hide that
        from web.engine.storage import _swallow
        _swallow("wingman.sweep", e)


@bp.route("/rewind", methods=["GET", "POST"])
def rewind():
    """เจ้านาย 10-09 · take back the room's last round (its saves too). GET = what it would take (the page asks first
    when it wrote something) · POST {room, run} = do it; `run` must still be the last round (else 409 stale).
    `keep` (GET ?keep= · POST {room, keep}) = 10-16 rewindto: back to that round, every round after it taken back."""
    from . import rewind as RW
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    b = _body() if request.method == "POST" else {}
    room, bad = _room_arg(b.get("room") if request.method == "POST" else request.args.get("room"), required=True)
    if bad:
        return bad
    keep = b.get("keep") if request.method == "POST" else request.args.get("keep")
    if keep:                                     # 10-16 rewindto · back to round `keep` in one go (every round after it)
        keep = str(keep)
        if request.method == "GET":
            p = RW.plan_to(db, room, keep)
            return jsonify(p), (200 if p.get("ok") else 404 if p.get("error") == "not_found" else 400)
        try:
            res = RW.rewind_to(db, room, keep)
        except A.AuthorTurnInFlight:
            return _in_flight()
        code = 200 if res.get("ok") else 404 if res.get("error") == "not_found" else 400 if res.get("error") == "nothing_after" else 500
        return jsonify(res), code
    if request.method == "GET":
        p = RW.plan(db, room)
        return jsonify(p), (200 if p.get("ok") else 404)
    run = b.get("run")
    try:
        res = RW.rewind(db, room, str(run) if run else None)
    except A.AuthorTurnInFlight:
        return _in_flight()
    if res.get("error") == "nothing_to_rewind":
        return jsonify(res), 404
    if res.get("error") == "stale":
        return jsonify(res), 409
    return jsonify(res), (200 if res.get("ok") else 500)


@bp.route("/lore", methods=["GET", "POST"])
def lore():
    """K3/K5 · the world book on the panel. GET = the entries + topic names · POST {id, entry|null} = the author's own
    edit/removal of one entry: built as a card and confirmed with the author's value (apply.confirm) — the same door,
    log row and undo as everything else, stamped "author" so the Wingman never overwrites it."""
    from web.v2 import lore as LORE
    from . import cards as C, apply as AP
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    if request.method == "GET":
        return jsonify({"ok": True, "entries": LORE.entries(db),
                        "topics": [{"id": t, "th": th, "en": en} for t, (th, en) in LORE.TOPICS.items()]})
    b = _body()
    eid = re.sub(r"[^a-z0-9_]+", "_", str(b.get("id") or "").strip().lower()).strip("_")[:48]
    e = b.get("entry")
    if not eid:
        return _err("bad_id", "id: lowercase ascii")
    if e is not None:
        if not isinstance(e, dict) or not str(e.get("title") or "").strip() or not str(e.get("text") or "").strip():
            return _err("bad_entry", "entry: {title, text, topic?, core?}")
        old = LORE.entries(db).get(eid) or {}
        e = {"topic": e.get("topic") if e.get("topic") in LORE.TOPICS else (old.get("topic") or "other"),
             "title": str(e["title"]).strip()[:120], "text": str(e["text"]).strip()[:2400],
             "by": "author", "core": bool(e.get("core"))}
    elif eid not in LORE.entries(db):
        return _err("unknown", "no such entry", 404)
    t = (e or LORE.entries(db).get(eid) or {}).get("title") or eid
    w = {"file": LORE.FILE, "key": f"entries.{eid}", "value": e, "big": False,
         "address": {"th": f"สมุดโลก › {t}", "en": f"World book › {t}"}}
    card = C.build(db, [w], skill="lore", room="world", run="r_author")[0]
    if card["status"] == "noop":
        return jsonify({"ok": True, "noop": True, "entries": LORE.entries(db)})
    C.add(db, [dict(card, status="pending")])
    try:
        res = AP.confirm(db, [card["id"]], by="author", edits={card["id"]: e})
    except A.AuthorTurnInFlight:
        C.drop(db, [card["id"]])
        return _in_flight()
    r = res[0] if res else {}
    return jsonify({"ok": bool(r.get("ok") and r.get("read_back_ok")), "result": r, "entries": LORE.entries(db)}), \
        (200 if r.get("ok") else 500)


@bp.route("/log", methods=["GET"])
def log():
    from . import apply as AP
    db, bad = _db()
    if bad:
        return bad
    room, bad = _room_arg(request.args.get("room"))
    if bad:
        return bad
    return jsonify({"ok": True, "rows": AP.log(db, room or None)})


@bp.route("/readback", methods=["GET"])
def readback():
    from . import apply as AP
    db, bad = _db()
    if bad:
        return bad
    file = (request.args.get("file") or "").strip()
    if not file:
        return _err("bad_file", "file required")
    from . import registry as REG                # only what a card may touch — never `..` or a file outside the save's author scope
    if REG.scope_errors(file):
        return _err("bad_file", "; ".join(REG.scope_errors(file)))
    return jsonify({"ok": True, **AP.read_back(db, file, request.args.get("key") or "")})


@bp.route("/history", methods=["GET"])
def history():
    from . import chatlog
    db, bad = _db()
    if bad:
        return bad
    room, bad = _room_arg(request.args.get("room"), required=True)
    if bad:
        return bad
    lim = request.args.get("limit")
    if lim:                                    # an explicit row count (old callers) — unchanged
        return jsonify({"ok": True, "rows": chatlog.history(db, room, int(lim) if lim.isdigit() else 50)})
    # 10-18 older · the page: the newest 100 rounds, ?before=<run> the 100 before it, ?since=<run> from it on
    rows, more = chatlog.page(db, room, before=request.args.get("before") or None,
                              since=request.args.get("since") or None)
    return jsonify({"ok": True, "rows": rows, "more": more})


@bp.route("/gate", methods=["GET"])
def gate():
    from . import gate as G
    db, bad = _db()
    if bad:
        return bad
    return jsonify({"ok": True, **G.evaluate(db)})


def _no_name(db):
    from . import agent as AG, stcard as ST
    return ST.TOKEN if AG.flag_ok(db) else "PC"


def _card_job(db, room, src, lang):
    """STCARD 12-31 · a SillyTavern card or a lorebook → the agent drafts it whole (stcard.py), watched like any job. None = not one
    of these, or an old save: the import round as before."""
    from . import agent as AG, runs as RU, stcard as ST
    if src.get("kind") not in ("st", "lorebook") or not AG.flag_ok(db):
        return None
    if RU.live(db):
        return _running()
    try:
        r, msg = ST.begin(db, src, lang=lang, wish=src.get("cut") or "")
    except ST.Refused as e:
        return _err("import_refused", str(e), 409)
    said = [x for x in src.get("skipped") or [] if not x.startswith(("ข้ามข้อความเปิดสำรอง", "ตัดเหลือ"))]
    head = {"type": "import", "source": {"label": src["label"], "kind": src["kind"], "chars": src["chars"], "skipped": said}}
    return _import_run(db, r["id"], room, msg, lang, head)


def _import_run(db, iid, room, msg, lang, head=None):
    from . import agent as AG, runs as RU, stcard as ST
    deep = True                              # not the talk's switch: with thinking off a real 22,000-letter card came out with no person and no opening (live5, 12-31)

    def make(stop):
        for ev in AG.run(db, room, msg, lang=lang, deep=deep, stop=stop):
            if ev.get("type") == "start":
                r = ST.load(db, iid)
                r["runs"].append(ev["run"])
                ST.save(db, r)
                yield ev
                if head:
                    yield head
                continue
            yield ev
    job = RU.start(db, make)
    return _watch(job) if job else _running()


@bp.route("/import/review", methods=["GET", "POST"])
def import_review():
    """STCARD 12-31 · GET {step: working|paused|review, page?} ({} = none) · POST {accept: {id, pc, drop, edit}} = the one press ·
    {greet: {id, n}} = another opening of the card (a small job, SSE) · {drop: id} = throw the draft away."""
    from . import cards as C, stcard as ST
    db, bad = _db()
    if bad:
        return bad
    if request.method == "GET":
        st = ST.step(db)
        if st.get("step") == "review" and request.args.get("page"):
            st["page"] = ST.view(db, ST.load(db, st["id"]))
        return jsonify({"ok": True, **st})
    b = _body()
    try:
        if isinstance(b.get("accept"), dict):
            return jsonify(ST.accept(db, b["accept"]))
        if isinstance(b.get("greet"), dict):
            from . import runs as RU
            if RU.live(db):
                return _running()
            lang, n = b.get("lang") or "th", b["greet"].get("n")
            msg = ST.regreet(db, b["greet"].get("id"), n if isinstance(n, int) and not isinstance(n, bool) else -1, lang)
            return _import_run(db, b["greet"]["id"], "all", msg, lang)
        r = ST.load(db, b.get("drop"))
        if not r or r["status"] != "open" or ST.running(db, r):
            return _err("not_found", "no such draft", 404)
        C.drop(db, [c["id"] for c in ST.cards_of(db, r)])
        r["status"] = "dropped"
        ST.save(db, r)
        return jsonify({"ok": True})
    except ST.Refused as e:
        return _err("import_refused", str(e))
    except Exception as e:
        if type(e).__name__ == "AuthorTurnInFlight":
            return _in_flight()
        raise


@bp.route("/import/peek", methods=["POST"])
def import_peek():
    """STCARD ข้อ 24 · the main menu looks at a file before any campaign exists: is it a SillyTavern card / lorebook, and a free campaign
    name for it. Makes nothing, calls no model."""
    from . import importer as IMP, stcard as ST
    f = request.files.get("file")
    if f is None:
        return _err("no-file", "file required")
    try:
        src = IMP.from_bytes(f.filename or "file", f.read(IMP.MAX_FILE + 1), user=ST.TOKEN)
    except IMP.ImportRefused as e:
        return _err("not-a-card", str(e))
    if src["kind"] not in ("st", "lorebook"):
        return _err("not-a-card", "not a SillyTavern card or lorebook")
    who = src.get("who") or re.sub(r"\.[^.]*$", "", f.filename or "")
    try:
        return jsonify({"ok": True, "kind": src["kind"], "name": who, "campaign": ST.free_name(who)})
    except ST.Refused as e:
        return _err("name-taken", str(e), 409)


@bp.route("/import/upload", methods=["POST"])
def import_upload():
    """8F · a file the author attached (multipart `file` + room · cut · lang · deep) → the import round as SSE (like /send).
    A source the pipe refuses → 400 import_refused with the reason (nothing is sent to a model)."""
    from . import orchestrator as O, importer as IMP
    db, bad = _db()
    if bad:
        return bad
    room, bad = _room_arg(request.form.get("room"), required=True)
    if bad:
        return bad
    f = request.files.get("file")
    if f is None:
        return _err("no_file", "file required")
    data = f.read(IMP.MAX_FILE + 1)
    try:
        pc = (json.loads((db / "Actors" / "pc" / "identity.json").read_text(encoding="utf-8")).get("name")
              if (db / "Actors" / "pc" / "identity.json").exists() else None) or _no_name(db)
        src = IMP.from_bytes(f.filename or "file", data, user=pc)
        src["file_sha"] = hashlib.sha256(data).hexdigest()
    except IMP.ImportRefused as e:
        return _err("import_refused", str(e))
    cut = (request.form.get("cut") or "").strip()
    if cut:
        src["cut"] = cut[:300]
    lang, deep = request.form.get("lang") or "th", request.form.get("deep") in ("1", "true")
    if (job := _card_job(db, room, src, lang)) is not None:
        return job
    llm = O.real_llm

    def gen():
        for ev in O.run(db, room, src["label"], skill="import_src", deep=deep, lang=lang, llm=llm, source=src):
            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"

    return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@bp.route("/import/card", methods=["POST"])
def import_card():
    """SHAREKIT ④ (12-05 · Q8) · a .ppcard (multipart `file` + as=pc|npc) → waiting cards (no model) + the card's picture.
    The page then puts a question for the Wingman in the field — a home, a job and a routine that fit THIS world —
    and the author sends it (talk first: nothing is set until the author says so)."""
    from . import importer as IMP, cards as C
    from web.v2 import portrait as PT
    db, bad = _db()
    if bad:
        return bad
    f = request.files.get("file")
    if f is None:
        return _err("no_file", "file required")
    as_pc = request.form.get("as") == "pc"
    try:
        writes, notes, nid, pic = IMP.from_ppcard(f.read(IMP.MAX_FILE + 1), db, as_pc=as_pc)
    except IMP.ImportRefused as e:
        return _err("import_refused", str(e))
    from web.v2 import readcheck as RCK                # FB9 F2 · what the machine cannot read is not brought in
    writes, rn = RCK.filter_writes(db, writes)
    notes = list(notes or []) + rn
    room = "pc" if as_pc else "npc"
    prov = {"via": "import", "src": f"การ์ด .ppcard › {f.filename or nid}", "kind": "card"}
    cards = C.build(db, writes, skill="import_src", room=room, run="card_" + nid)
    for c in cards:
        c["prov"] = prov
    new = [c for c in cards if c.get("status") != "noop"]
    C.add(db, new)
    if pic:
        PT.stage(db, nid, pic[1])              # lands when the person does (portrait.adopt) — a rejected card leaves no picture
    name = next((w["value"] for w in writes if w["file"].endswith("/identity.json") and w["key"] == "name"), nid)
    return jsonify({"ok": True, "id": nid, "name": name, "room": room, "cards": new, "notes": notes, "picture": bool(pic)})


@bp.route("/import/image", methods=["POST"])
def import_image():
    """SHAREKIT ④ (12-05 · Q10) · a picture the author attached (multipart `file` = the file as it is · `pic` = the page's
    shrunk JPEG data-URL · room · who · lang · cut):
      a SillyTavern card PNG  → the card's text as /import/upload reads it + the picture kept for that person
      any other picture       → who given: it becomes their card picture · the Wingman's model sees pictures → it
                                describes the looks and the room reads that back (SSE, like /import/upload) · it does not
                                → an SSE {type: no_vision, model, saved, who} — the page asks the author to describe the looks"""
    from . import orchestrator as O, importer as IMP, vision as V
    from web.v2 import portrait as PT
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    room, bad = _room_arg(request.form.get("room"), required=True)
    if bad:
        return bad
    f = request.files.get("file")
    if f is None:
        return _err("no_file", "file required")
    raw = f.read(IMP.MAX_FILE + 1)
    pic_url = str(request.form.get("pic") or "")
    try:
        pic = PT.decode(pic_url) if pic_url else b""
    except PT.PortraitError:
        pic = b""
    if not PT.kind_of(pic or b""):
        pic = raw if PT.kind_of(raw) and len(raw) <= PT.MAX else b""
    who = str(request.form.get("who") or "").strip()
    lang = request.form.get("lang") or "th"
    deep = request.form.get("deep") in ("1", "true")
    cut = (request.form.get("cut") or "").strip()[:300]
    fname = f.filename or "image"
    llm = O.real_llm
    card_raw = None
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        tx = IMP.png_text(raw)
        card_raw = tx.get("ccv3") or tx.get("chara")
    if card_raw:                                           # a SillyTavern card: the text as before + its picture
        try:
            pc = (json.loads((db / "Actors" / "pc" / "identity.json").read_text(encoding="utf-8")).get("name")
                  if (db / "Actors" / "pc" / "identity.json").exists() else None) or _no_name(db)
            src = IMP.from_bytes(f.filename or "card.png", raw, user=pc)
            src["file_sha"] = hashlib.sha256(raw).hexdigest()
        except IMP.ImportRefused as e:
            return _err("import_refused", str(e))
        if pic:
            PT.stage_name(db, src.get("who") or "", pic)
        if cut:
            src["cut"] = cut
        if (job := _card_job(db, room, src, lang)) is not None:
            return job

        def gen_card():
            for ev in O.run(db, room, src["label"], skill="import_src", deep=deep, lang=lang, llm=llm, source=src):
                yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        return Response(gen_card(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    if not pic:
        return _err("import_refused", "รูปนี้อ่านไม่ได้ — ใช้ไฟล์ PNG, JPG หรือ WebP")
    saved = False
    if who and (db / "Actors" / who).is_dir():
        try:
            PT.put(db, who, pic)
            saved = True
        except PT.PortraitError:
            saved = False
    _, sec = A.get_model_info(A.load_cfg())
    see, why = V.can_see(sec)
    if not see:                                            # one shape for the page: SSE, a no_vision event, done
        def gen_blind():
            yield "data: " + json.dumps({"type": "no_vision", "model": sec.get("model") or "", "why": why, "saved": saved,
                                         "who": who}, ensure_ascii=False) + "\n\n"
            yield "data: " + json.dumps({"type": "done"}) + "\n\n"
        return Response(gen_blind(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    import base64 as _b64
    data_url = "data:" + PT._MIME[PT.kind_of(pic)] + ";base64," + _b64.b64encode(pic).decode()

    def gen():
        try:
            text = V.describe(sec, data_url, lang=lang)
        except V.Blind:
            yield "data: " + json.dumps({"type": "no_vision", "model": sec.get("model") or "", "why": "refused", "saved": saved, "who": who}, ensure_ascii=False) + "\n\n"
            yield "data: " + json.dumps({"type": "done"}) + "\n\n"
            return
        except V.VisionError as ex:
            yield "data: " + json.dumps({"type": "error", "code": "vision_failed", "error": str(ex)[:200]}, ensure_ascii=False) + "\n\n"
            yield "data: " + json.dumps({"type": "done"}) + "\n\n"
            return
        name = ""
        if who:
            try:
                name = json.loads((db / "Actors" / who / "identity.json").read_text(encoding="utf-8")).get("name") or who
            except Exception:
                name = who
        head = (f"รูปลักษณ์ของ {name} (id: {who}) จากรูปที่ผู้เขียนแนบ:\n" if name else "รูปลักษณ์จากรูปที่ผู้เขียนแนบ:\n")
        src = IMP._src(head + text, f"รูป · {fname}", "image", who=name or None)
        if cut:
            src["cut"] = cut
        for ev in O.run(db, room, src["label"], skill="import_src", deep=deep, lang=lang, llm=llm, source=src):
            yield "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"

    return Response(gen(), mimetype="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@bp.route("/import/campaigns", methods=["GET"])
def import_campaigns():
    """8F · the other v2 campaigns and their people — what /import/person can copy from (read only, never selects)."""
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    out = []
    root = A.campaigns_root()
    for d in sorted(root.iterdir()) if root.is_dir() else []:
        if d.resolve() == db.resolve() or d.name.startswith("__") or not d.is_dir() or not A.is_v2_save(d):
            continue
        people = []
        for a in sorted((d / "Actors").iterdir()) if (d / "Actors").is_dir() else []:
            if a.name != "pc" and (a / "identity.json").is_file():
                try:
                    people.append({"id": a.name, "name": json.loads((a / "identity.json").read_text(encoding="utf-8")).get("name") or a.name})
                except Exception:
                    pass
        out.append({"name": d.name, "people": people})
    return jsonify({"ok": True, "campaigns": out})


@bp.route("/import/person", methods=["POST"])
def import_person():
    """8F · copy one person from another v2 campaign → waiting cards in the NPC room (no model). {from, id}"""
    from . import importer as IMP, cards as C
    A = _A()
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    name, aid = str(b.get("from") or ""), str(b.get("id") or "")
    src_db = A.campaigns_root() / name
    if not name or "/" in name or ".." in name or not src_db.is_dir() or not A.is_v2_save(src_db) or src_db.resolve() == db.resolve():
        return _err("bad_source", "from: another v2 campaign")
    try:
        writes, notes, nid = IMP.copy_actor(src_db, aid, db)
    except IMP.ImportRefused as e:
        return _err("import_refused", str(e))
    from web.v2 import readcheck as RCK                # FB9 F2
    writes, rn = RCK.filter_writes(db, writes)
    notes = list(notes or []) + rn
    prov = {"via": "import", "src": f"แคมเปญอื่น › {aid}", "kind": "campaign"}
    cards = C.build(db, writes, skill="import_src", room="npc", run="imp_" + aid)
    for c in cards:
        c["prov"] = prov
    new = [c for c in cards if c.get("status") != "noop"]
    C.add(db, new)
    return jsonify({"ok": True, "id": nid, "cards": new, "notes": notes})


@bp.route("/wizard", methods=["GET"])
def wizard_get():
    """WIZARD W1 (12-14) · the questionnaire: categories · questions · campaign options · the draft · per-category status.
    v1 = the NPC room only (`?room=` defaults to npc). `?who=` = an existing person; empty = a person this draft makes."""
    from . import wizard as WZ, registry as RG
    db, bad = _db()
    if bad:
        return bad
    room = (request.args.get("room") or "npc").strip()
    if room != "npc":
        return _err("bad_room", "wizard v1 is the NPC room only")
    who = (request.args.get("who") or "").strip() or None
    if who is not None and (not RG.who_ok(who) or not (db / "Actors" / who).is_dir()):
        return _err("bad_who", "who: an NPC id, NPC room only (empty = a new person)")
    try:
        meta = json.loads((db / "Meta.json").read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    row = WZ.draft(db, who)
    return jsonify({"ok": True, "room": room, "who": who, "min_age": WZ.min_age(),
                    "mature": bool(meta.get("mature")),
                    "categories": WZ.categories(), "questions": WZ.questions(),
                    "options": WZ.all_options(db), "draft": row.get("answers") if row else {},
                    "prefill": WZ.prefill(db, who) if who else {},
                    "status": WZ.status(db, who), "drafts": WZ.all_drafts(db)})


@bp.route("/wizard/answers", methods=["POST"])
def wizard_answers():
    """WIZARD W1 · take one category's answers into the draft (nothing is written to a card here)."""
    from . import wizard as WZ, registry as RG
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    who = str(b.get("who") or "").strip() or None
    if who is not None and not RG.who_ok(who):
        return _err("bad_who", "who: an NPC id, NPC room only")
    cat = str(b.get("cat") or "").strip()
    if not WZ.cat_of(cat):
        return _err("bad_cat", "cat: a bank category id")
    answers = b.get("answers") if isinstance(b.get("answers"), dict) else {}
    errs = WZ.validate(db, answers, who)
    if errs:
        return jsonify({"ok": False, "error_code": "invalid", "errors": errs, "status": WZ.status(db, who)}), 400
    row = WZ.save_answers(db, who, cat, answers)
    return jsonify({"ok": True, "draft": row.get("answers") or {}, "status": WZ.status(db, who)})


@bp.route("/wizard/discard", methods=["POST"])
def wizard_discard():
    from . import wizard as WZ
    db, bad = _db()
    if bad:
        return bad
    who = str(_body().get("who") or "").strip() or None
    WZ.clear_draft(db, who)
    return jsonify({"ok": True, "status": WZ.status(db, who)})


@bp.route("/wizard/apply", methods=["POST"])
def wizard_apply():
    """WIZARD W1 · the draft → the real skills' writes → cards → confirm the plain ones → read back. Big cards wait."""
    from . import wizard as WZ
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    who = str(b.get("who") or "").strip() or None
    res = WZ.apply(db, who, lang=b.get("lang") or "th")
    return jsonify(res), (200 if res.get("ok") or res.get("pending") else 400)


@bp.route("/wizard/propose", methods=["POST"])
def wizard_propose():
    """WIZARD W4 · the model's first pass at one category (tagged อนุมาน on the page; nothing saved)."""
    from . import wizard as WZ
    db, bad = _db()
    if bad:
        return bad
    b = _body()
    who = str(b.get("who") or "").strip() or None
    res = WZ.propose(db, who, cat=str(b.get("cat") or "identity"), answers=b.get("answers") or {},
                     lang=b.get("lang") or "th")
    return jsonify(res), (200 if res.get("ok") else 400)


@bp.route("/npcs", methods=["GET"])
def npcs():
    """8D · the NPC room's right panel: the roster + the selected person's 12 completeness rows (`?who=`)."""
    from . import npcs as NP, registry as RG
    db, bad = _db()
    if bad:
        return bad
    who = (request.args.get("who") or "").strip()
    lang = request.args.get("lang") or "th"
    out = {"ok": True, "people": NP.roster(db)}
    if who and RG.who_ok(who) and who in NP.ids(db):
        out["who"], out["rows"] = who, NP.rows(db, who, lang)
    return jsonify(out)


@bp.route("/sheet", methods=["GET"])
def sheet():
    """W11 (10-10) · one character's whole sheet, the author's view (`?who=pc|<npc id>`) — read-only, never walks a clock."""
    from . import sheet as SH
    db, bad = _db()
    if bad:
        return bad
    if request.args.get("list") == "1":       # 10-10 · the panel tab's picker: the PC first, then the cast
        return jsonify({"ok": True, "people": SH.people_list(db)})
    A = _A()
    out = SH.build(db, (request.args.get("who") or "pc").strip(), A.absolute_minutes(A.load_index(db)),
                   raw=request.args.get("raw") == "1",          # W11 ② · + every file as on disk (the play screen's deeper layer)
                   layout=request.args.get("layout") or "")    # W19 · "v1" = v1's sheet order (the people pane's deep press)
    return jsonify(out), (200 if out.get("ok") else 404)


@bp.route("/portrait", methods=["GET", "POST", "DELETE"])
def portrait():
    """SHAREKIT ③ (12-05 · Q10) · a character's picture (PP_Page/portraits/<who>.<ext>). GET ?who= → the image (404 none) ·
    POST {who, image: data-URL (the page shrank it to ≤ 1024 px)} · DELETE ?who= / {who}."""
    from web.v2 import portrait as PT
    from flask import send_file
    db, bad = _db()
    if bad:
        return bad
    body = request.get_json(silent=True) or {}
    who = str(request.args.get("who") or body.get("who") or "").strip()
    if request.method == "GET":
        fp = PT.find(db, who)
        if not fp:
            return jsonify({"ok": False, "error": "none"}), 404
        r = send_file(str(fp), mimetype=PT.mime(fp), max_age=0)
        r.headers["Cache-Control"] = "no-cache"
        return r
    if request.method == "DELETE":
        return jsonify({"ok": True, "gone": PT.drop(db, who)})
    try:
        ext = PT.put(db, who, PT.decode(body.get("image")))
    except PT.PortraitError as ex:
        return jsonify({"ok": False, "code": str(ex)}), 400
    return jsonify({"ok": True, "ext": ext, "v": PT.version(db, who)})


@bp.route("/card/export", methods=["GET"])
def card_export():
    """SHAREKIT ③ (12-05 · Q3/Q17) · ?who= → <name>.ppcard — the author's card without anything tied to this world."""
    from web.v2 import cardshare as CS
    from . import registry as RG
    from urllib.parse import quote
    db, bad = _db()
    if bad:
        return bad
    who = (request.args.get("who") or "").strip()
    if not (who == "pc" or RG.who_ok(who)):            # the PC's card can be shared too (Q17: PC + NPC)
        return jsonify({"ok": False, "code": "no-person"}), 400
    try:
        data, man, fname = CS.build(db, who)
    except CS.CardError as ex:
        return jsonify({"ok": False, "code": str(ex)}), 404
    r = Response(data, mimetype="application/zip")
    r.headers["Content-Disposition"] = "attachment; filename=card.ppcard; filename*=UTF-8''" + quote(fname)
    return r


@bp.route("/book", methods=["GET"])
def book():
    """BOOK BK1 (10-22) · the 📖 story book window: the whole save read-only + every gap across the rooms (book.py)."""
    from . import book as BK
    db, bad = _db()
    if bad:
        return bad
    return jsonify({"ok": True, **BK.build(db)})


@bp.route("/book/marks", methods=["GET"])
def book_marks():
    """MKUL MK4b (10-23) · the 📖 window's "ป้าย + ปลดล็อก" tab — every person's marks and unlocks in plain words, each one
    played by the machine (condsim), with what is wrong with it (never fires · twin names · a judge for ever · …)."""
    from . import book as BK
    db, bad = _db()
    if bad:
        return bad
    return jsonify({"ok": True, **BK.marks_view(db)})


try:                                   # W4 · /job/* (contract §9) — absent module = no job routes, not a crash
    from . import jobs as _jobs
    _jobs.register(bp)
except ImportError:
    pass
