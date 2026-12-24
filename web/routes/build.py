"""Routes: build modes, author_endpoint

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import Response
from flask import jsonify
from flask import request
from pathlib import Path
import functools
import json
from web.engine.storage import _swallow
from web.engine.storage import _turn_cache_begin
from web.engine.storage import _turn_cache_commit
from web.engine.storage import _turn_cache_end
from web.engine._host import H

# ── moved code ──
# ════════════════════════════════════════════════════════════════════════════
#  §26 · ★ HTTP LAYER STARTS HERE — build routes & pages
#       ★ ชั้นเว็บเริ่มตรงนี้ — ทุกอย่างเหนือบรรทัดนี้คือเครื่องยนต์ล้วน
# ════════════════════════════════════════════════════════════════════════════
@H.app.route("/api/build/history")
def api_build_history():
    mode = request.args.get("mode", "world")
    if mode not in H.BUILD_MODES:
        mode = "world"
    db = H.get_db()
    return jsonify({"mode": mode, "turns": H.load_build_history(db, mode).get("turns", []),
                    "undo": len(H.list_build_snapshots(db, mode)), "totals": H._build_totals(db)})

@H.app.route("/api/build/edit", methods=["POST"])
def api_build_edit():
    """Overwrite the TEXT of one build-turn field (author/narrator) in place — the chat 'Edit' action.
    Text-only: it corrects the recorded message, it does NOT re-harvest canon (the message hover
    'ตอบใหม่' handles re-running the model). Targets by build_turn, falling back to list index."""
    b = request.get_json(force=True, silent=True) or {}
    mode  = b.get("mode", "world")
    field = b.get("field")
    if mode not in H.BUILD_MODES:              return jsonify({"ok": False, "error": "bad mode"}), 400
    if field not in ("author", "narrator"):  return jsonify({"ok": False, "error": "bad field"}), 400
    db = H.get_db(H.load_cfg())
    h  = H.load_build_history(db, mode)
    turns = h.get("turns", [])
    bt, idx = b.get("build_turn"), b.get("index")
    tgt = next((t for t in turns if bt is not None and t.get("build_turn") == bt), None)
    if tgt is None and isinstance(idx, int) and 0 <= idx < len(turns):
        tgt = turns[idx]
    if tgt is None:
        return jsonify({"ok": False, "error": "turn not found"}), 404
    tgt[field] = b.get("text", "") or ""
    H.save_json(H.build_hist_path(db, mode), h)
    return jsonify({"ok": True})

@H.app.route("/api/build/send", methods=["POST"])
def api_build_send():
    body = request.get_json(force=True, silent=True) or {}
    mode = body.get("mode", "world")
    if mode not in H.BUILD_MODES:
        return jsonify({"error": "bad mode"}), 400
    msg = (body.get("message") or "").strip()
    if not msg:
        return jsonify({"error": "empty"}), 400

    cfg = H.load_cfg()
    db = H.get_db(cfg); db.mkdir(parents=True, exist_ok=True)
    pri, sec = H.get_model_info(cfg)
    turn = H.load_index(db).get("current_turn", 0)

    def sse(d):
        return "data: " + json.dumps(d, ensure_ascii=False) + "\n\n"

    def generate():
        yield sse({"type": "start", "mode": mode})
        narr = ""
        try:
            for delta in H.build_narrator_stream(mode, msg, db, pri):
                narr += delta
                yield sse({"type": "chat_chunk", "text": delta})
        except Exception as e:
            import traceback; traceback.print_exc()
            yield sse({"type": "error", "text": f"{type(e).__name__}: {e}"})

        applied, summary, oos = 0, "", ""
        _lang_pinned = ""      # set when THIS build turn is the one that settled the narration language
        committed = bool(narr.strip()) and not narr.startswith("[Narrator:")
        if committed:
            H.push_build_snapshot(db, mode)        # checkpoint BEFORE harvest/history mutate → undo target
            bturn = H.build_turn_no(db, mode)      # build-local seq (before append) → raw .txt / tracker T{n}
            out = None
            try:
                out = H.build_auditor(mode, msg, narr, db, sec)
            except Exception as e:
                yield sse({"type": "warn", "text": f"harvest call failed: {e}"})
            ledger, tracker = None, ""
            # Canon apply + history append are ONE all-or-nothing write-set (G-D): an exception mid-way
            # drops the whole batch, so the worldbook is never left updated while the tracker/history
            # that indexes it is missing (or vice-versa) — mirrors the Play tab's _apply_turn.
            # v2 0.6.2 · the whole harvest commit is ONE author edit: canon + readiness flags are
            # diffed and logged, so they survive an undo or a reset without a second write.
            try:
                with H.author_recording(db, op="build." + mode, by="wingman"):
                    _turn_cache_begin()
                    try:
                        if isinstance(out, dict):
                            oos = out.get("out_of_scope") or ""
                            summary = ((out.get("briefing") or {}).get("summary")) or ""
                            if mode == "world":
                                ledger  = H.apply_world_build(db, out, turn)
                                applied = len(ledger["created"]) + len(ledger["updated"]) + len(ledger["removed"])
                                tracker = H.encode_world_tracker(ledger, bturn, summary)
                            elif mode == "plot":
                                ledger  = H.apply_plot_build(db, out, turn)
                                applied = len(ledger["created"]) + len(ledger["updated"]) + len(ledger["removed"])
                                # What was REFUSED rides back on the same summary line the screen already
                                # shows, so the author sees it the turn it happens rather than never.
                                # 🩸 It now leads instead of trailing. Appended, it landed after the model's
                                # own ~300-character recap of what it had just saved — and a warning at the
                                # tail of a toast is a warning nobody reads. `Spider Man But-` proved it
                                # five turns running.
                                _note   = H.spine_report_note(ledger)
                                if _note:
                                    summary = _note + (" · " + summary if summary else "")
                                tracker = H.encode_plot_tracker(ledger, bturn, summary)
                            else:
                                scope   = "pc" if mode == "maincharacter" else "npc"   # split the two write targets
                                ledger  = H.apply_char_build(db, out, turn, scope=scope)
                                applied = (1 if ledger.get("pc") else 0) if mode == "maincharacter" \
                                          else len(ledger["touched"]) + len(ledger["removed"])
                                tracker = H.encode_char_tracker(ledger, bturn, summary)
                        H.append_build_turn(db, mode, msg, narr, summary, tracker=tracker, build_turn=bturn)
                        _turn_cache_commit()
                    except Exception as e:
                        yield sse({"type": "warn", "text": f"harvest write failed: {e}"})
                    finally:
                        _turn_cache_end()
                    if ledger is not None:                          # raw .txt mirror (best-effort, after commit)
                        try:
                            H._write_build_txt(db, mode, bturn, msg, narr, tracker)
                        except Exception as e:
                            _swallow("build.raw_txt", e)
                    # Last, and only after append_build_turn: the message this turn just stored is the one
                    # being voted on, so the vote reads the same history the next turn will. Never allowed to
                    # take the build turn down — the canon is already written by the time we get here and a
                    # language setting is not worth losing it over (same shape as the Play feeder in
                    # log_turn, which is the other half of this pair).
                    try:
                        _lang_pinned = H.auto_pin_lang_build(db)
                    except Exception as e:
                        _swallow("lang.autopin_build", e)
                    # Cross-mode bridge: a committed build flips the Play tab's `[start]` readiness flags so a
                    # world/PC built through these tabs is recognized (previously those flags were only settable
                    # from an in-Play setup turn → build-then-play was unstartable). World → world_created once
                    # canon exists; Main Character → pc_created once the author has given their PC a name.
                    try:
                        _f = H.load_flags(db); _changed = False
                        if mode == "world" and H.load_worldbook(db).get("entries") and not _f.get("world_created"):
                            _f["world_created"] = True; _changed = True
                        if mode == "maincharacter" and not _f.get("pc_created") \
                                and (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {}).get("name"):
                            _f["pc_created"] = True; _changed = True
                        if _changed:
                            H.save_flags(db, _f)
                    except Exception as e:
                        _swallow("build.readiness_flag", e)
            except H.AuthorTurnInFlight:
                yield sse({"type": "warn", "text": "a play turn is running on this campaign — canon not saved, send again when it finishes"})


        _h = {"type": "harvest", "applied": applied, "summary": summary,
              "out_of_scope": oos, "totals": H._build_totals(db), "committed": committed,
              "canon_md": H._build_canon_md(db, mode)}
        if _lang_pinned:
            _h["lang_pinned"] = _lang_pinned   # …and what language it just settled on (edit.js says it out loud)
        yield sse(_h)
        yield sse({"type": "done"})

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

def author_endpoint(op: str, db_of=None):
    """Flask view decorator: the whole view is one author edit (author_recording). `db_of` names the
    campaign when the view does not use get_db (the menu's reset-character targets a name in the body).
    Only for views that do NOT call author_write themselves — one claim per request."""
    def deco(fn):
        @functools.wraps(fn)
        def inner(*a, **k):
            # 🩸 no try/except here: get_db caches None on g BEFORE raising CampaignNotFound, so a view
            # called after catching it would resolve to the shared pointer and write into the WRONG
            # campaign (campaign_target_test caught exactly that). Let the 404 happen.
            db = db_of() if db_of else H.get_db(H.load_cfg())
            if not db or not Path(db).is_dir():
                return fn(*a, **k)
            with H.author_recording(db, op=op):
                return fn(*a, **k)
        return inner
    return deco

@H.app.route("/api/build/undo", methods=["POST"])
@author_endpoint("build.undo")
def api_build_undo():
    body = request.get_json(force=True, silent=True) or {}
    mode = body.get("mode", "world")
    if mode not in H.BUILD_MODES:
        return jsonify({"error": "bad mode"}), 400
    db = H.get_db()
    ok = H.pop_build_snapshot(db, mode)
    return jsonify({"ok": ok, "undo": len(H.list_build_snapshots(db, mode)), "totals": H._build_totals(db)})
