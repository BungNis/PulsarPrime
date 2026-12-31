"""Routes: send, history, schedule, spine, play begin, undo

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import Response
from flask import g
from flask import jsonify
from flask import request
from pathlib import Path
import difflib
import json
import time
from web.engine.clock import DATE_BY_STORY
from web.engine.clock import TIME_MODE_CAL
from web.engine.clock import absolute_minutes
from web.engine.clock import date_source
from web.engine.clock import ingame_date_str
from web.engine.clock import parse_player_timeskip_ex
from web.engine.clock import set_story_clock
from web.engine.storage import _swallow
from web.engine.storage import save_text
from web.engine._host import H

# ── moved code ──
@H.app.route("/api/send", methods=["POST"])
def api_send():
    _t_turn = time.perf_counter()     # wall clock for the whole turn → LLM legs vs our own overhead
    body = request.get_json(force=True, silent=True)          # S8: malformed body → polite 400, never a raw 500
    if not isinstance(body, dict):
        return jsonify({"error":"invalid JSON body"}), 400
    player_input = (body.get("input") or "").strip()
    if not player_input:
        return jsonify({"error":"empty"}), 400

    cfg      = H.load_cfg()                                     # O3: load config once per turn, thread it downstream
    cap      = int(cfg.get("input_char_cap", H.INPUT_CHAR_CAP))
    if len(player_input) > cap:                               # clamp at the edge so one giant input
        player_input = player_input[:cap]                     # can't blow the token/context budget downstream
    db       = H.get_db(cfg)
    if H.is_v2_save(db):                                    # v2 1-i: the v1 turn never touches a v2 save
        from web.v2.wingman import jobs as _wm_jobs        # 8A §9 · a Wingman long job owns the save until it pauses
        _jid = _wm_jobs.busy(db)
        if _jid:
            return jsonify({"error_code": "wingman_job", "job": _jid,
                            "error": "a Wingman long job is running on this campaign"}), 409
        return H.v2_send(db, cfg, player_input, _t_turn)    # v2 phase 2: it plays the v2 turn instead

    # Claimed HERE: before migrate/snapshot/PREP, i.e. before this request writes its first byte to
    # disk or spends its first satang on a model call.
    _turn_key, _held_by = H._claim_turn(str(db))
    if _turn_key is None:
        return jsonify({"error_code": "turn_in_flight",
                        "error": "a turn is already running for this campaign",
                        "elapsed": round(time.time() - _held_by["since"], 1)}), 409
    g._turn_claim = (str(db), _turn_key)      # freed by teardown until the stream takes ownership

    cfg      = H.effective_cfg(cfg, db)                     # B2: fanfic campaigns force the Showrunner fan-canon layer ON
    pri, sec = H.get_model_info(cfg)

    # v2 0.5.2 · the undo checkpoint is taken FIRST — before migrate_on_load, which can stamp and
    # rewrite the index, and before any later stage of this turn writes. A checkpoint is a hardlinked
    # view, so a file written before it would land INSIDE it and the undo target would already hold
    # this turn. load_index only reads (it heals in memory), so it can name the turn without writing.
    H.snapshot_turn(db, H.load_index(db).get("current_turn", 0))
    H.migrate_on_load(db)                                  # K2: stamp/upgrade old saves before reading them
    state    = H.load_state(db)
    index    = H.load_index(db)
    turn     = index.get("current_turn", 0)
    _tctx    = {**H.timing_snapshot(db), "turn": turn}     # 0-a: every line of this turn says which campaign/turn
    H.timing_bind(_tctx)                                   #      (PREP's own calls run here, in the request)
    _first   = {"secs": None}                            # 0-a: filled by guarded() when prose first leaves
    prior_error = index.get("last_error", "")            # V7-style: last turn's flag, fed back for correction
    _all_npcs = state["npcs"]
    state["npcs"] = H.relevant_npcs(_all_npcs, turn)       # curated in-scene window (full set stays on disk)
    state["known_cast"] = H.known_cast_digest(             # built cast not in scene → Auditor can introduce them
        _all_npcs, exclude_ids={n.get("npc_id") for n in state["npcs"] if isinstance(n, dict)})
    # P6 · [A:] ถามคำถามที่หน้าต่าง 12 เทิร์นตอบไม่ได้ ("ยังอยู่แถวนี้ไหม" = เรื่องของเวลาโลก
    #      ไม่ใช่ของจำนวนเทิร์น) ⇒ ฝากรายชื่อเต็มไว้ให้มัน · เส้นทางที่ส่ง load_state ตรง ๆ
    #      ถือของเต็มอยู่แล้ว จึงไม่ต้องมีคีย์นี้ และ _away_cast ตกไปใช้ state["npcs"] เอง
    state["cast_all"] = _all_npcs
    most     = H.encode_most(state, index, cfg)
    history  = H.get_recent_history(index, cfg.get("history_turns", 5))
    query    = H.build_query(player_input, state, db)
    cross_ref = H.build_cross_recall(db, player_input, cfg)   # RAW author drafts from the World/Character build tabs → both cores
    _ab = H._auditor_recall_budget(cfg, sec) if cfg.get("recall", True) else 0
    if _ab > 0:                                          # give the Auditor a relevant slice of the past too
        _snip = int(cfg.get("recall_snippet_chars", 1200))
        _rb, _ = H.recall_block(db, query[0], query[1], query[2],
                              _ab, set(), H.recall_k_for(_ab, _snip, cfg), _snip,
                              query_text=(query[3] if len(query) > 3 else ""), cfg=cfg,
                              q_tags=(query[4] if len(query) > 4 else None))
        if _rb:
            history = _rb + "\n[RECENT]\n" + history
    active_events = H._events_view(H.load_json(db/"Events"/"World_Chronicles.json").get("active_events", []),
                                 H.clock_day(index), int(index.get("current_turn", 0) or 0),
                                 now_min=absolute_minutes(index))
    flags    = H.load_flags(db)
    if flags.get("game_started"):                        # engine free-will nudges → Auditor (world_ctx)
        state["npc_nudges"] = H.npc_plan_nudges(state["npcs"], turn, index, cfg)
    # Who is NOT in the scene, and for how long in story time. The Auditor is the core that answers
    # `present` and rewrites the profile of whoever walks back in, so it is the one that has to know
    # this. Computed here, beside the nudges, because _npc_brief has neither the clock nor the turn
    # in scope — and recomputing it per character would re-read the index once per roster row.
    _away_now = absolute_minutes(index)
    state["npc_away"] = {n.get("npc_id"): H._away_minutes(n, _away_now)
                         for n in (state.get("npcs") or [])
                         if isinstance(n, dict) and n.get("npc_id") and not H.in_scene_now(n, turn)}

    H.record_call_timing({"tag": "PREP", "turn": turn, "secs": time.perf_counter() - _t_turn})  # state+recall, pre-LLM

    def generate():
        yield f"data: {json.dumps({'type':'auditor_start','turn':turn})}\n\n"

        fixed_response = None   # when set, skip the Narrator LLM and emit this text verbatim
        _cal_declared = None    # set when THIS turn is the one that dated the world
        _lang_pinned  = ""      # set when THIS turn is the one that pinned the narration language

        # 0. Auto-start: the first Play turn IS the story's opening — there is no [start] command. If the
        # world and player-character aren't built yet, refuse politely (the Play UI gates this too);
        # otherwise begin the game here (distill pre-game lore into canon once) and let THIS turn's input
        # drive the opening scene the Narrator expands.
        if not flags.get("game_started"):
            _miss = [m for m, k in (("world", "world_created"), ("character", "pc_created")) if not flags.get(k)]
            if _miss:
                yield f"data: {json.dumps({'type':'narrator_chunk','text':'ยังเริ่มเรื่องไม่ได้ — ยังสร้างไม่ครบ: ' + ', '.join(_miss) + '. กลับไปสร้างในโหมด World / Character ให้เสร็จก่อนนะ'})}\n\n"
                yield f"data: {json.dumps({'type':'done','stats':H.get_stats(db)})}\n\n"
                return
            flags["game_started"] = True
            flags["start_created"] = True
            if not flags.get("worldbook_compiled"):
                try:
                    if H.compile_worldbook(db, sec):
                        flags["worldbook_compiled"] = True
                except Exception as _e:
                    _swallow("worldbook.compile", _e)
            H.save_flags(db, flags)

        # 1. Command detection ([update_lore] only; [start]/[pause]/[resume] retired — see detect_command)
        lore_text  = H.parse_lore_command(player_input)
        cmd_result = "update_lore" if lore_text is not None else H.detect_command(player_input, flags)
        if cmd_result:
            auditor_out, fixed_response = H._run_command_phase(cmd_result, lore_text, player_input, flags, db, turn, sec)
            yield f"data: {json.dumps({'type':'auditor_ok', 'new_law': None, 'changes': H._auditor_change_digest(auditor_out), 'summary': H._auditor_summary_view(auditor_out)})}\n\n"
        else:
            # 2. Normal flow: Auditor (secondary model, multi-provider)
            # The burst cap bounds SCENES. When the previous turn skipped a block of story time the
            # whole backlog is freed at once instead, and travels as news rather than as arrivals —
            # decided here, once, and carried to the cue builder so both halves agree.
            _skipped = H.skip_release_all(index, cfg)
            due_events = H.tick_events(db, H.clock_day(index),
                                     cfg.get("event_burst_cap", H.EVENT_BURST_CAP),
                                     turn=int(index.get("current_turn", 0) or 0),
                                     now_min=absolute_minutes(index),
                                     shifted=H.pressure_shifted_due(db, cfg),
                                     release_all=_skipped) \
                if flags.get("game_started") else []
            auditor_out = H.call_auditor(player_input, most, state, history, sec, flags, due_events, active_events, prior_error, cross_ref, cfg, index=index)
            if not auditor_out:
                auditor_out = H._make_fallback(player_input, most)
                yield f"data: {json.dumps({'type':'auditor_fail'})}\n\n"
            else:
                # ⏳ ตัวคุมเวลา — ช่องระหว่าง Auditor กับนาฬิกา. ต้องอยู่ *ก่อน* `_apply_turn` เพราะ
                #    นั่นคือจุดที่ `apply_pacing → clock_advance` เดินนาฬิกา และ Nara อ่านแทรกเกอร์
                #    ที่ได้จากนาฬิกานั้นต่อ ⇒ แก้ตรงนี้ = เทิร์นนี้ถูกเลย ไม่ต้องรอเทิร์นหน้า
                # ⛔ ยิงเฉพาะเทิร์นเล่นจริง: เกมเริ่มแล้ว · ไม่ใช่ OOC · ไม่ใช่เทิร์นที่ผู้เล่นสั่งข้าม
                #    ด้วยตัวเลขของตัวเอง (นั่นคือคำตอบที่แน่กว่าอยู่แล้ว — ลำดับ ผู้เล่น > ตัวคุมเวลา)
                if flags.get("game_started") and not auditor_out.get("is_ooc"):
                    _tj_kind = parse_player_timeskip_ex(player_input, cfg)[3]
                    # 📊 **ประตูนี้ถูกหุบด้วยตัวเลข ไม่ใช่ด้วยความเห็น** — เจ้านายอนุมัติให้ยิงทุกเทิร์น
                    #    แต่วัดจริงบนบรรทัดผู้เล่น 60 ใบที่ตัวแกะบอกว่า "ไม่ใช่การข้ามเวลา":
                    #    **ตอบพร้อมใบเสร็จที่ผ่านยาม 0/60 = 0.0%** ⇒ ยิงทั้ง 1,681 ใบ = จ่ายเต็มได้ศูนย์.
                    #    เหตุผลเชิงโครงสร้าง: ยามใบเสร็จบังคับว่าเวลาต้องมาจาก *คำที่ผู้เล่นพิมพ์เอง*
                    #    และบนเทิร์นธรรมดาผู้เล่นไม่ได้พิมพ์อะไรเกี่ยวกับเวลาเลย ⇒ ไม่มีอะไรให้ตอบ
                    #    ⛔ ทางเดียวที่จะได้เวลาจากเทิร์นธรรมดาคือให้โมเดล *เดาปริมาณ* จากฉาก ซึ่งคือ
                    #       สิ่งที่ `action_minutes` เคยทำแล้วตายสนิท 0/22 (หลักการแม่ของ GameClock:
                    #       เครื่องเป็นเจ้าของอัตรา โมเดลส่งแค่ป้าย)
                    # ⇒ ยิงเฉพาะกอง `bare` = **ผู้เล่นสั่งข้ามเวลา แต่ตารางวัดไม่ได้** (37/1,806 = 2.0%)
                    #    ซึ่งเป็นกองเดียวที่คำตอบถูกใช้จริง (กอง measured/vague/landing ผู้เล่นชนะอยู่แล้ว)
                    if _tj_kind == "bare":
                        try:
                            _tj = H.time_judge_ask(player_input, index, cfg, sec,
                                                 place=str((state.get("location") or {}).get("name") or ""),
                                                 last_tail=H.get_last_scene(db, H.TIME_JUDGE_TAIL_CH),
                                                 declared_skip=bool(_tj_kind))
                        except Exception as _e:
                            _tj = None
                            _swallow("time_judge.ask", _e)   # เทิร์นของผู้เล่นห้ามพังเพราะลู่นี้
                        if _tj:
                            auditor_out["time_passed"] = _tj["time_passed"]
                            if _tj.get("skip_to"):
                                auditor_out["skip_to"] = _tj["skip_to"]
                            # ใบเสร็จติดไปกับเทิร์น — `apply_pacing` อ่านคีย์นี้เพื่อรู้ว่า *อย่าทับ*
                            # คำตอบนี้ด้วยค่าตั้งต้น 30 นาทีของกอง `bare` (ซึ่งไม่ใช่คำของผู้เล่น
                            # แต่เป็นค่าที่ตารางยอมแพ้แล้วเดาให้)
                            auditor_out["time_judge"] = {"why": _tj["why"], "kind": _tj_kind}
                _cal_src0 = date_source(index)          # …so the turn can SAY it dated the world
                fixed_response = H._apply_turn(auditor_out, flags, db, turn, index, cfg, due_events, player_input, sec,
                                             skipped=_skipped)
                # A calendar arriving on its own is a real change to how every later turn reads, so
                # it is announced rather than left for the author to notice. Read off `index`, which
                # _apply_turn mutates in place — the flip itself happens two frames down in
                # _apply_turn_inner, and passing a flag back up through two signatures to say what
                # the shared object already knows is how a second source of truth gets born.
                # …and only when the world is actually going to SHOW them. `shown` below is built in
                # forced calendar mode, so this announcement prints a real date — which in a mode-R
                # world is the one thing the switch exists to prevent, and a date once read cannot be
                # unread. Harmless while the transition always turned the display on; the moment an
                # author's off began to be honored (date_display_earned) this became the leak that
                # walked around it. Read from meta, which _apply_turn has already written.
                if (not _cal_src0 and date_source(index) == DATE_BY_STORY
                        and H.load_campaign_meta(db).get("ingame_date")):
                    _cal_declared = {"start_date": H.story_start_date(index),
                                     "shown": ingame_date_str(index, TIME_MODE_CAL)}
                yield f"data: {json.dumps({'type':'auditor_ok', 'new_law': auditor_out.get('new_law'), 'changes': H._auditor_change_digest(auditor_out), 'summary': H._auditor_summary_view(auditor_out)})}\n\n"

        # 3. Narrator (primary model, multi-provider) — stream deltas
        _nud = state.get("npc_nudges") or []             # echo the free-will nudges to the Narrator too
        if _nud and isinstance(auditor_out, dict) and not auditor_out.get("is_ooc"):
            _br = auditor_out.setdefault("directors_briefing", {})
            _sig = _br.get("signals") if isinstance(_br.get("signals"), list) else []
            _br["signals"] = _sig + _nud
        briefing, narr_msgs, recalled, tracker, canon, pc_name, mode_extra, digest, pc_profile = \
            H._build_narrator_context(auditor_out, flags, db, index, query, cfg, pri, prior_error, player_input, cross_ref)
        _dnote = H.director_note_block(db, cfg)         # Showrunner's private steering for this turn (off → "")
        if _dnote:
            mode_extra = (mode_extra + "\n" + _dnote) if mode_extra else _dnote
        # The one beat in this engine that is MANDATORY rather than suggested rides its own system
        # message instead of brief.signals — see peak_directive for why the channel matters.
        _peak = H.peak_directive((auditor_out.get("directors_briefing", {}) or {}).get("signals") or []) \
            if isinstance(auditor_out, dict) else ""
        if _peak:
            mode_extra = (mode_extra + "\n" + _peak) if mode_extra else _peak
        # …and so does the world's calendar, for the same reason: measured live, the cue alone lost.
        _evd = H.event_due_directive((auditor_out.get("directors_briefing", {}) or {}).get("signals") or []) \
            if isinstance(auditor_out, dict) else ""
        if _evd:
            mode_extra = (mode_extra + "\n" + _evd) if mode_extra else _evd
        # …and so does the continuity rule. Same gate as the two above (story turns only): on an OOC
        # or pre-game turn there is no scene to carry forward and the previous narration is not
        # something the answer should be moving past. See echo_guard_directive for the measurement.
        if flags.get("game_started") and not (auditor_out or {}).get("is_ooc"):
            _echo = H.echo_guard_directive(db, cfg)
            if _echo:
                mode_extra = (mode_extra + "\n" + _echo) if mode_extra else _echo
            # …and so does the knowledge boundary, for the third time and the same measured reason:
            # the rule that governs it lives in the Auditor's core, and the core that writes every
            # character's dialogue never had it at all. Same story-turn gate — an OOC aside has no
            # cast to keep honest. See the knowledge-wall note above knowledge_wall_directive.
            _kwall = H.knowledge_wall_directive(cfg)
            if _kwall:
                mode_extra = (mode_extra + "\n" + _kwall) if mode_extra else _kwall
            # …and the inner voice, for the same measured reason a fourth time: the rule is in the
            # mature core and the core alone did not reach the turn. See inner_voice_directive.
            # Same story-turn gate — an OOC aside has nobody in a scene to be thinking anything.
            _ivd = H.inner_voice_directive(cfg)
            if _ivd:
                mode_extra = (mode_extra + "\n" + _ivd) if mode_extra else _ivd
            # …and the cast's faces, for the same measured reason a fifth time. `briefing` here is the
            # post-enrichment one _build_narrator_context just filled, so the names it lists are exactly
            # the records the model is holding this turn. See card_appearance_directive.
            _card = H.card_appearance_directive(briefing)
            if _card:
                mode_extra = (mode_extra + "\n" + _card) if mode_extra else _card
            # …and the same axis from the other side: who the Narrator is NOT holding a record for.
            # The rule above can only govern the cards that arrived; this one governs every roster
            # character that did not, whatever the reason — which is where the measured errors were.
            _unc = H.uncarded_cast_directive(briefing, db)
            if _unc:
                mode_extra = (mode_extra + "\n" + _unc) if mode_extra else _unc
            # …และแกนที่สาม: คนที่การ์ดยังมาถึง แต่เขาตายไปแล้ว. ทั้งเครื่องมี 2 ใบ ⇒ เกือบทุกเทิร์น
            # ของทุกแคมเปญได้ "" · ดู dead_cast_directive
            _dcd = H.dead_cast_directive(briefing)
            if _dcd:
                mode_extra = (mode_extra + "\n" + _dcd) if mode_extra else _dcd
            # …และแผนที่ว่า "ที่ทำได้อยู่ตรงไหน" เป็นครั้งที่หก ด้วยเหตุผลที่วัดได้เหมือนกันทุกครั้ง.
            # ที่นี่ต่างจากห้าตัวข้างบนตรงที่มันไม่ใช่ *กฎ* ที่คอร์เขียนไว้แล้วไปไม่ถึง — มันคือ
            # *ข้อมูล* ที่คอร์ไม่มีทางรู้ได้เลย เพราะมันเป็นแผนที่ของแคมเปญนี้ใบเดียว. ดู
            # where_to_directive: เงียบสนิทจนกว่าจะมีคนถึงแถบที่มีชื่อจริง ๆ
            _wto = H.where_to_directive(state, turn)
            if _wto:
                mode_extra = (mode_extra + "\n" + _wto) if mode_extra else _wto
            # …และลู่เสียง เป็นครั้งที่เจ็ด ด้วยรอยเดียวกันทุกครั้ง — แต่รอบนี้มีหลักฐานชัดที่สุด
            # ในบรรดาทั้งเจ็ด: `48_voice.txt` 13.9KB โหลดครบทุกเทิร์น คิว VOX ถึงมือผู้เล่า 88.3%
            # ของเทิร์นร้อน และผลลัพธ์ยังนิ่งอยู่ที่ 0.444 เสียง/เทิร์น เท่ากับก่อนไฟล์นั้นจะมีอยู่.
            # ⇒ ของถึงแล้ว แต่ไม่ถูกลงมือ ซึ่งเป็นสิ่งเดียวที่ directive แก้ได้ ดู voice_directive
            _vcd = H.voice_directive(cfg, (auditor_out.get("directors_briefing", {}) or {}).get("signals") or []) \
                if isinstance(auditor_out, dict) else ""
            if _vcd:
                mode_extra = (mode_extra + "\n" + _vcd) if mode_extra else _vcd
        narrator_full = ""
        completed = False                                 # for finalize-on-abort: did the turn finish cleanly?
        try:
            if fixed_response is not None:                # deterministic reply (bare stop) — skip the LLM
                narrator_full = fixed_response
                yield f"data: {json.dumps({'type':'narrator_chunk','text':fixed_response})}\n\n"
            elif cfg.get("anti_repeat"):                  # stream live, THEN guard a verbatim repeat
                # This used to buffer the whole narration so the repeat check had something to compare,
                # and emit it as ONE chunk — which meant the guard silently cost every player the
                # word-by-word stream on EVERY turn, to catch a near-verbatim repeat on a few. The
                # player reads that as the app hanging and then dumping a wall of text (reported
                # 2026-08-28); the other branch a few lines down had been streaming live all along.
                #
                # The check does not actually need the text withheld — only finished. So the attempt
                # streams as it arrives, and on the rare turn the finished text IS the previous scene
                # again, the client is told to clear what it has and the second attempt streams over
                # it. Worst case the reader sees a false start; before, everyone saw no stream at all.
                #
                # close_guard now trims the STORED text only, exactly as the live branch below already
                # does — the client's end-of-turn reload re-renders from what log_turn saved.
                prev_scene = H.get_last_scene(db, 4000)
                def _attempt(extra=""):
                    """Stream one narration attempt as SSE frames; returns the text it produced."""
                    full_extra = mode_extra if not extra else (f"{mode_extra}\n{extra}" if mode_extra else extra)
                    b = ""
                    for d in H.narrate(auditor_out, player_input, narr_msgs, recalled, pri, flags, turn, tracker, canon, full_extra, lang=H.narration_lang(cfg), pc_name=pc_name, digest=digest, pc_profile=pc_profile, mature=H.mature_on(cfg), cfg=cfg, db=db):
                        b += d
                        yield f"data: {json.dumps({'type':'narrator_chunk','text':d})}\n\n"
                    return b
                narrator_full = yield from _attempt()
                if prev_scene and difflib.SequenceMatcher(None, prev_scene, narrator_full).ratio() >= 0.95:
                    # Tell the client to drop the false start BEFORE the retry's first delta lands,
                    # so the two attempts can never appear concatenated.
                    yield f"data: {json.dumps({'type':'narrator_restart'})}\n\n"
                    narrator_full = yield from _attempt(
                        "[ANTI-REPEAT] Your previous attempt repeated the last turn almost verbatim. "
                        "Write a DIFFERENT continuation that responds to THIS turn's input and director's briefing.")
                if cfg.get("close_guard", True):          # stored text only — the stream stays live
                    narrator_full = H.neutralize_closing_poll_prose(narrator_full)
            else:
                for delta in H.narrate(auditor_out, player_input, narr_msgs, recalled, pri, flags, turn, tracker, canon, mode_extra, lang=H.narration_lang(cfg), pc_name=pc_name, digest=digest, pc_profile=pc_profile, mature=H.mature_on(cfg), cfg=cfg, db=db):
                    narrator_full += delta
                    yield f"data: {json.dumps({'type':'narrator_chunk','text':delta})}\n\n"
                # Stream stays fully live (word-by-word). Trim a trailing next-move poll from the STORED text
                # only: log_turn saves this trimmed version, and the client's end-of-turn reload
                # (ensureLoaded → /api/history) re-renders from it — so the closing poll is dropped on settle
                # without ever buffering the stream. Softest form of the fix (see close_guard notes at [6]).
                if cfg.get("close_guard", True):
                    narrator_full = H.neutralize_closing_poll_prose(narrator_full)

            # 4. Verify pass (Auditor checks Narrator) — non-blocking, stamps [E:] for next turn
            err_code = ""
            if cfg.get("narrator_audit") and cmd_result is None and flags.get("game_started") and not auditor_out.get("is_ooc"):
                # INTENTIONAL re-load: this reads the POST-apply state (apply_* already ran this turn)
                # so the verify pass checks the Narrator against the world as it now stands, not the
                # pre-turn snapshot loaded at the top of api_send (O3: kept on purpose, not redundant).
                v = H.verify_narration(narrator_full, H.load_state(db), sec, auditor_out, player_input)
                if v:
                    err_code = H._as_text(v.get("error_code"))
                    if cfg.get("audit_notify") and v.get("severity") == "hard":
                        details = "; ".join(x.get("detail", "") for x in (v.get("violations") or []) if x.get("detail"))
                        if details:
                            note = "\n\n---\n[ตรวจสอบ] " + details[:240]
                            narrator_full += note
                            yield f"data: {json.dumps({'type':'narrator_chunk','text':note})}\n\n"
            index["last_error"] = err_code                # cleared (="") on clean / OOC / command turns

            # 4b. NPC label pass — the second look that exists because these fields never arrive in
            # the first one (see npc_label_pass). Same gate as the verify pass above: real story
            # turns only. Failure is silent by design — a bond that did not move is the state this
            # campaign has had all along, so a missed pass costs nothing that was working before.
            if cfg.get("npc_label_pass", True) and cmd_result is None \
               and flags.get("game_started") and not auditor_out.get("is_ooc"):
                try:
                    # This turn's own skip, not last turn's: apply_date already ran (17772) and
                    # stamped the gap it actually moved, so the pass is told about the jump that
                    # relocated THIS scene rather than the previous one.
                    _lab = H.npc_label_pass(db, sec, cfg, briefing, player_input, narrator_full, turn,
                                          time_gap_hours=int(index.get("last_time_gap_hours", 0) or 0))
                    if _lab:
                        H.apply_npc_labels(db, _lab, briefing, index, turn, cfg,
                                         r1_location=H._as_text((auditor_out.get("location_update")
                                                               or {}).get("name")),
                                         # ช่องที่รอบแรกพูดแล้ว = ช่องที่รอบสองห้ามแตะ (กันนับซ้ำ)
                                         r1_needs=auditor_out.get("body_needs") or {},
                                         narration=narrator_full)
                        # Kept in the turn log because it is now the WRITER of the visible layer:
                        # without it, "who set this posture" is unanswerable after the fact, and
                        # reading pass one's output alone reports the opposite of what happened.
                        auditor_out["npc_label_pass"] = _lab
                except Exception as _e:
                    _swallow("npc_labels", _e)

            # 5. Finalize turn
            _lang_pinned = H.log_turn(turn, player_input, most, auditor_out, narrator_full, index, db, err_code)
            # Hand the finished turn to the background Tagger (concept tags for recall).
            # Real story turns only; returns immediately — never delays the 'done' below.
            if cmd_result is None and flags.get("game_started") and not auditor_out.get("is_ooc"):
                H.enqueue_tag_job(db, turn, player_input, narrator_full, auditor_out, sec, cfg)
                # fold older turns into chapters/acts + update the bonds of whoever was on screen
                # (both no-ops until due; the worker decides, this call is just the nudge)
                _scene_ids = [p.get("npc_id") for p in
                              ((auditor_out.get("directors_briefing") or {}).get("npc_profiles") or [])
                              if isinstance(p, dict) and p.get("npc_id")]
                H.enqueue_fold_job(db, sec, cfg, _scene_ids,
                                 H.pov_short_name((H.load_state(db).get("mental") or {})))
                if H.showrunner_should_run(H.load_plot(db), turn, cfg):   # hidden third core (default OFF)
                    H.enqueue_showrunner_job(db, sec, cfg)
            completed = True
            H.record_call_timing({"tag": "TURN", "turn": turn, "secs": time.perf_counter() - _t_turn,
                                "first_chunk_secs": _first["secs"]})   # null = no prose ever reached the player
            _done = {'type': 'done', 'stats': H.get_stats(db)}
            if _cal_declared:
                _done['calendar'] = _cal_declared      # the screen says what date it just adopted
            if _lang_pinned:
                _done['lang_pinned'] = _lang_pinned    # …and what language it just settled on
            yield f"data: {json.dumps(_done)}\n\n"
        finally:
            # Client hit Stop / disconnected mid-turn (Werkzeug throws GeneratorExit at the open yield).
            # State changes already applied this turn must stay consistent with the log:
            #   • some narration emitted → persist the partial turn so it can be read/undone/regenerated
            #   • nothing emitted yet    → roll the whole turn back to its pre-turn checkpoint
            if not completed:
                if narrator_full.strip():
                    index["last_error"] = ""
                    H.log_turn(turn, player_input, most, auditor_out, narrator_full, index, db, "")
                else:
                    H.restore_snapshot(db, turn)
                    H.bump_plot_generation(db)      # stream aborted → this turn is being un-happened

    def guarded():
        """Owns the campaign's turn claim for the whole stream. Wrapping instead of editing
        generate() keeps the release outside every `return` and `raise` inside it — including the
        early exits (world not built yet) that never reach generate's own finally.

        0-a `first_chunk_secs`: request in → the first prose chunk HANDED OFF to the socket — what the
        player actually waits for (PREP + Auditor + … + the Narrator's ttft), unlike `narrate.ttft`,
        which starts at the Narrator call. Stamped when the server asks for the NEXT chunk, i.e. after
        the first one was written out. Explicit loop instead of `yield from` so each chunk can be seen;
        gen.close() in finally keeps the old order: generate's rollback runs BEFORE the claim is freed."""
        H.timing_bind(_tctx)                     # the body runs outside the request — carry the labels in
        gen = generate()
        try:
            for chunk in gen:
                yield chunk
                if _first["secs"] is None and '"narrator_chunk"' in chunk:
                    _first["secs"] = round(time.perf_counter() - _t_turn, 3)
        finally:
            gen.close()
            H._release_turn(str(db), _turn_key)

    g._turn_claim_streaming = True            # ownership moves to guarded(); teardown steps back
    return Response(guarded(), mimetype="text/event-stream",
                    headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

def rewind_keepable(db: Path, turns: list) -> list:
    """Which of the on-screen turns "ย้อนกลับมาเทิร์นนี้" can keep (10-16 rewindto): T qualifies when the
    turn logged right after it still has its checkpoint — restoring that one leaves T as the newest turn.
    Read off the screen slice the caller already has, so it costs no second pass over the logs. A turn
    whose successor fell out of the SNAP_MAX ring is left out rather than kept-to approximately."""
    snaps = set(H.list_snapshots(db))
    return [a["turn"] for a, b in zip(turns, turns[1:]) if b["turn"] in snaps]

def _int_arg(name: str):
    v = request.args.get(name)
    try:
        return int(v) if v not in (None, "") else None
    except ValueError:
        return None

@H.app.route("/api/history")
def api_history():
    """?before=<turn> → the page older than that turn (10-18 older) · ?since=<turn> → from that turn to
    the newest · neither → the newest history_show turns. `more` = older turns exist above this page."""
    cfg = H.load_cfg()
    db  = H.get_db(cfg)
    raw, more = H._screen_slice(db, cfg, _int_arg("before"), _int_arg("since"))
    turns = H._screen_rows(raw)
    # an older page's last turn can be kept only if its successor (the first turn already on screen)
    # still has its checkpoint — so judge the page with that successor appended, then drop it
    nxt = [] if _int_arg("before") is None else H._screen_rows(
        [t for t in H.all_logged_turns(db) if t.get("turn_id", 0) >= _int_arg("before")][:1])
    return jsonify({"turns": turns, "more": more, "rewind": rewind_keepable(db, turns + nxt)})

def _rewrite_turn_txt(db: Path, tid: int, player_input: str, narrator_out: str):
    """Rewrite the [PLAYER]/[NARRATOR] blocks of a turn's permanent .txt after a transcript edit,
    keeping its [TRACKER] block verbatim. The tracker (and its signed [Chk:]) covers only the MOST
    ledger line, never the prose — so swapping the prose leaves the checksum valid. No-op if the turn
    has no .txt. Recall reads these files (_turn_snippet), so this keeps retrieval on the edited text."""
    f = db / "Events" / "Eternal_Logs" / "txt" / f"T{tid}.txt"
    if not f.exists():
        return
    old    = f.read_text(encoding="utf-8")
    header = old.split("\n", 1)[0]                                    # === TURN N | ts ===
    trk    = old.split("\n[TRACKER]\n", 1)[1].rstrip("\n") if "\n[TRACKER]\n" in old else ""
    save_text(f, f"{header}\n[PLAYER]\n{player_input}\n\n[NARRATOR]\n{narrator_out}\n\n[TRACKER]\n{trk}\n")

def _propagate_text_edit(db: Path, tid: int, entry: dict):
    """After a transcript edit lands in Eternal_Logs, carry the new text into every OTHER store that
    mirrors it so the whole transcript layer stays consistent (before, only the .json was updated):
      • the per-turn .txt archive (recall snippets)          → _rewrite_turn_txt
      • the recall index postings (lexical terms)            → update_recall_index (preserves Tagger tags)
      • the Turn_Index history summary line                  → recomputed like log_turn does
    Canon (PC/World/NPCs) is intentionally NOT touched — a text edit never re-derives world state
    ('ตอบใหม่' does that, safely, at the tip). Best-effort: a failure here never fails the edit."""
    pi = entry.get("player_input", "") or ""
    no = entry.get("narrator_output", "") or ""
    ao = entry.get("auditor_output", {}) or {}
    try:
        _rewrite_turn_txt(db, tid, pi, no)
    except Exception as _e:
        _swallow("edit.txt", _e)
    try:                                                             # re-tokenise postings from the new text,
        ridx = H.load_json(H.recall_index_path(db)) or {"turns": []}    # reusing the turn's original date fields
        prev = next((e for e in ridx.get("turns", []) if e.get("turn") == tid), {})
        H.update_recall_index(db, tid, prev.get("date", ""), prev.get("game_date", ""), pi, no, ao)
    except Exception as _e:
        _swallow("edit.recall", _e)
    try:                                                             # summary = auditor's action label, else input head
        idx = H.load_index(db)
        summary = H._as_text((ao.get("turn_summary", {}) or {}).get("player_action")) or pi[:80]
        changed = False
        for h in idx.get("history", []):
            if h.get("turn") == tid and h.get("summary") != summary:
                h["summary"] = summary; changed = True
        if changed:
            H.save_json(db / "Index" / "Turn_Index.json", idx)
    except Exception as _e:
        _swallow("edit.summary", _e)

@H.app.route("/api/edit", methods=["POST"])
def api_edit():
    """Overwrite the TEXT of one play-turn field (player/narrator) in place — the chat 'Edit' action.
    Text-only for CANON: it corrects the recorded transcript, it does NOT re-run the dual core or
    re-derive the world state that turn produced ('ตอบใหม่' regenerates instead). But the new text is
    now propagated across the whole transcript layer (.txt archive + recall postings + history summary)
    so retrieval and continuity read the edit, not the stale original. Targets the turn by turn_id.
    Returns is_latest so the UI can offer 'ตอบใหม่' (the safe way to also change what the turn did)."""
    b = request.get_json(force=True, silent=True) or {}
    field = b.get("field")
    if field not in ("player", "narrator"):
        return jsonify({"ok": False, "error": "bad field"}), 400
    try:
        tid = int(b.get("turn"))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "bad turn"}), 400
    key = "player_input" if field == "player" else "narrator_output"
    db  = H.get_db(H.load_cfg())
    log_dir = db / "Events" / "Eternal_Logs"
    if not log_dir.exists():
        return jsonify({"ok": False, "error": "no log"}), 404
    text = b.get("text", "") or ""
    for f in sorted(log_dir.glob("*.json")):
        d = H.load_json(f)
        edited = None
        for t in d.get("turns", []):
            if t.get("turn_id") == tid:
                t[key] = text; edited = t
        if edited is not None:
            H.save_json(f, d)
            _propagate_text_edit(db, tid, edited)                    # keep .txt / recall / summary in sync
            latest = max((tt.get("turn_id", 0) for tt in H.all_logged_turns(db)), default=tid)
            return jsonify({"ok": True, "is_latest": tid == latest})
    return jsonify({"ok": False, "error": "turn not found"}), 404

@H.app.route("/api/play/status")
def api_play_status():
    """Readiness for the Play tab's opening gate: has the story begun, and (if not) is it startable?
    started → the campaign already has a running story (skip the centered Play button).
    missing → which build steps remain before the story can begin (world / character / opening).
    The opening is authored in Edit → Opening now, so a saved opening_setting.md is required too."""
    cfg   = H.load_cfg()
    db    = H.get_db(cfg)
    if H.is_v2_save(db):                 # v2: the v2 turn plays it (phase 2) — ready once it has an opening
        return jsonify({**H.v2_status(db), "recovered": H.take_recovered(db)})     # CRASH 12-29 · the page says so once
    flags = H.load_flags(db)
    started = bool(flags.get("game_started")) or bool(H.all_logged_turns(db))
    missing = [m for m, k in (("world", "world_created"), ("character", "pc_created")) if not flags.get(k)]
    if not H._opening_text(db):
        missing.append("opening")
    return jsonify({"started": started, "ready": not missing, "missing": missing,
                    "world_created": bool(flags.get("world_created")),
                    "pc_created":    bool(flags.get("pc_created")),
                    "opening_created": bool(H._opening_text(db))})

def _schedule_rows_view(tl: dict) -> list:
    """Stored events → the author-facing rows. Storage keeps due_day (absolute game_day, 0-based);
    the author reads and edits `day` (1-based story day). One conversion, one direction, here."""
    rows = []
    for e in (tl.get("events") or []):
        if not isinstance(e, dict) or not isinstance(e.get("due_day"), int):
            continue
        rows.append({"id": e.get("id", ""), "title": e.get("title", ""),
                     "summary": e.get("summary", ""), "when_text": e.get("when_text", ""),
                     "day": e["due_day"] + 1, "impact": e.get("impact", "medium"),
                     "cast": e.get("cast", []), "status": e.get("status", "scheduled")})
    return rows

@H.app.route("/api/schedule")
def api_schedule_get():
    """What this campaign already has on its calendar, for the pre-start confirm panel.
    `origin` says who wrote it: "author" = read from the build notes (editable here), "codex" =
    a researched fanfic spine (this panel must leave it alone), "" = nothing yet."""
    db = H.get_db(H.load_cfg())
    if H.is_v2_save(db):                 # v2: the central schedule is phase 6 — ▶ skips this step
        return jsonify({"ok": False, "code": "v2_not_yet"})
    tl = H.load_timeline(db)
    wc = H.load_json(db / "Events" / "World_Chronicles.json")
    return jsonify({"ok": True, "origin": tl.get("origin", ""),
                    "fanfic": H.schedule_is_fanfic(db),
                    "started": bool(H.load_flags(db).get("game_started")),
                    "seeded": bool(isinstance(wc, dict) and wc.get("timeline_seeded")),
                    "events": _schedule_rows_view(tl)})

def _spine_rows_view(tl: dict) -> list:
    """Stored spine beats → author-facing rows. `day` is 1-based story day — the only "when" there
    is since 2026-08-17-daysonly. A `due_turn` still stored on an older beat is NOT surfaced: it
    fires nothing, and showing it would offer the author a schedule the engine will not keep."""
    rows = []
    for e in (tl.get("events") or []):
        if not isinstance(e, dict) or not str(e.get("id") or "").strip():
            continue
        r = {"id": e["id"], "title": e.get("title", ""), "summary": e.get("summary", ""),
             "when_text": e.get("when_text", ""), "impact": e.get("impact", "medium"),
             "weight": e.get("weight", e.get("impact", "medium")), "tier": e.get("tier", "beat"),
             "cast": e.get("cast", []), "feeds": e.get("feeds", []),
             "status": e.get("status", "scheduled")}
        if e.get("phase"):
            r["phase"] = e["phase"]
        if e.get("when_date"):
            r["when_date"] = e["when_date"]        # the date the day number was measured from
        if isinstance(e.get("due_day"), int):
            r["day"] = e["due_day"] + 1
        rows.append(r)
    return rows

def apply_spine_upsert(db: Path, rows: list, remove: list = None, pace: str = "") -> dict:
    """Add or amend spine beats ONE AT A TIME, and delete by id. The whole reason this exists next
    to /api/schedule/save instead of reusing it: that door does `tl.update({"events": events})` —
    it replaces the entire list, which is right for "the author confirmed the whole scanned table"
    and catastrophic for "the Wingman lane added one midpoint". One co-building exchange would take
    an authored schedule off the calendar with nothing to say it had happened.

    A row with a known `id` amends that beat in place (fields omitted from the row keep their old
    values, so a partial edit is a partial edit); a row without one becomes a new beat with a fresh
    never-reused id. Returns a report naming what changed, plus whatever edges beat_edges refused."""
    tl = H.load_timeline(db)
    index  = H.load_index(db)
    events = [e for e in (tl.get("events") or []) if isinstance(e, dict)]
    by_id  = {str(e.get("id") or "").strip(): e for e in events if str(e.get("id") or "").strip()}
    created, updated, removed, touched, refmap, refused = [], [], [], [], {}, []
    for rid in [str(r).strip() for r in (remove or []) if str(r).strip()]:
        if rid in by_id:
            events.remove(by_id.pop(rid)); removed.append(rid)
    for row in (rows or []):
        if not isinstance(row, dict):
            continue
        rid  = str(row.get("id") or "").strip()
        prev = by_id.get(rid)
        if prev is None and len(events) >= H.SPINE_MAX_BEATS:
            refused.append({"title": str(row.get("title") or "")[:60], "why": "spine_full"})
            break                                     # refuse growth, keep what the author has
        beat = H.sanitize_spine_beat(row, tl, existing=prev, index=index, why=refused)
        if beat is None:
            continue
        if prev is None:
            events.append(beat); by_id[beat["id"]] = beat; created.append(beat["id"])
        else:
            prev.clear(); prev.update(beat); updated.append(beat["id"])
            beat = prev
        touched.append(beat)
        # `ref` is a LOCAL label a proposer uses to point one brand-new beat at another brand-new one
        # in the same batch, before either has an id. It is resolved here and never stored: two
        # separate exchanges may both use "war" for different beats, so a ref that outlived its batch
        # would silently re-point an edge at the wrong event.
        ref = str(row.get("ref") or "").strip()
        if ref:
            refmap[ref] = beat["id"]
    for beat in touched:
        beat["feeds"] = [refmap.get(f, f) for f in (beat.get("feeds") or [])]
    # A deleted beat leaves dangling edges behind. beat_edges drops them at READ time, but leaving
    # them on disk means the author sees a line in their file that the engine silently ignores.
    alive = set(by_id)
    for e in events:
        kept = [f for f in (e.get("feeds") or []) if str(f).strip() in alive]
        if kept != (e.get("feeds") or []):
            e["feeds"] = kept
    tl["events"] = events
    if pace and str(pace) in H.SPINE_PACE:
        tl["pace"] = str(pace)
    dealt = H.assign_phase_clocks(tl)                    # phase → an actual DAY, once the batch is known
    # A dated beat's day is DERIVED, so it is re-derived here — before the order check reads it, and
    # before the sort below puts the batch in firing order. Without this the batch could be ordered
    # by a number that its own dates contradict, which is precisely what shipped.
    H.normalize_spine_days(tl, index)
    conflicts = H.enforce_graph_order(tl, index)         # a cause must not land after its effect
    unmeasurable = H.spine_day_conflicts(tl, index)      # dated, but the date cannot become a day
    events.sort(key=lambda e: e.get("due_day") if isinstance(e.get("due_day"), int) else 10 ** 9)
    tl["events"] = events
    tl.setdefault("entry_point", {"label": "story start", "game_day": 0})
    if not str(tl.get("origin") or "").strip():
        tl["origin"] = "author"                       # an OC spine written here is the author's own
    H.save_timeline(db, tl, index)
    graph = H.beat_edges(db)
    return {"created": created, "updated": updated, "removed": removed, "refused": refused,
            # ชื่อคีย์คงไว้เพื่อความเข้ากันได้ แต่ตั้งแต่ 2026-08-17-daysonly มันนับ *วัน* ที่แจกไป
            "phase_turns": dealt, "order_conflicts": conflicts, "unmeasurable_dates": unmeasurable,
            "dropped_edges": graph["dropped"], "count": len(events)}

@H.app.route("/api/plot/spine")
def api_plot_spine_get():
    """The spine as the author edits it: every beat, its two clocks, and the graph between them."""
    db = H.get_db(H.load_cfg())
    tl = H.load_timeline(db)
    graph = H.beat_edges(db)
    return jsonify({"ok": True, "origin": tl.get("origin", ""), "fanfic": H.schedule_is_fanfic(db),
                    "started": bool(H.load_flags(db).get("game_started")),
                    "events": _spine_rows_view(tl),
                    "edges": graph["edges"], "majors": graph["majors"], "dropped": graph["dropped"]})

@H.app.route("/api/plot/spine", methods=["POST"])
@H.author_endpoint("spine.upsert")
def api_plot_spine_post():
    """body {events:[row,…], remove:[id,…]} — amend the spine WITHOUT replacing it. Same fanfic
    guard as the author-schedule door: a researched Codex spine carries canon this cannot rebuild.

    Beats added after the story began are seeded onto the live clock right away, matching what
    /api/schedule/save already does — otherwise a beat written mid-play would sit inert until a
    reset, which is not what the author asked for when they added it."""
    b   = request.get_json(force=True, silent=True) or {}
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if H.schedule_is_fanfic(db):
        return jsonify({"ok": False, "code": "fanfic"}), 409
    rows, rem = b.get("events"), b.get("remove")
    if rows is None and rem is None:
        return jsonify({"ok": False, "code": "bad_body"}), 400
    if rows is not None and not isinstance(rows, list):
        return jsonify({"ok": False, "code": "bad_body"}), 400
    if rem is not None and not isinstance(rem, list):
        return jsonify({"ok": False, "code": "bad_body"}), 400
    rep = apply_spine_upsert(db, rows or [], rem or [])
    if H.load_flags(db).get("game_started"):
        rep["seeded"] = H._seed_new_spine_beats(db)
    tl = H.load_timeline(db)
    graph = H.beat_edges(db)
    return jsonify({"ok": True, **rep, "events": _spine_rows_view(tl),
                    "edges": graph["edges"], "majors": graph["majors"]})

@H.app.route("/api/schedule/scan", methods=["POST"])
def api_schedule_scan():
    """Read the author's setup notes and PROPOSE a schedule. Writes NOTHING — the proposal goes to
    the author to correct first, and a scan that wrote would defeat that. Safe to run twice."""
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if H.is_v2_save(db):
        return jsonify({"ok": False, "code": "v2_not_yet"})
    if H.schedule_is_fanfic(db):
        return jsonify({"ok": False, "code": "fanfic"}), 409
    _, sec = H.get_model_info(cfg)
    if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return jsonify({"ok": False, "code": "no_model"}), 400
    notes = H._schedule_notes_text(db)
    if not notes.strip():
        return jsonify({"ok": True, "events": [], "code": "no_notes"})
    events = H._distill_schedule(notes, H._lang_directive(notes), sec, cfg)
    return jsonify({"ok": True, "events": events, "notes_chars": len(notes)})

def _premise_blocked(db: Path) -> str:
    """Why this campaign may not have a premise generated, or "" when it may.

    Gated on the Showrunner switch (เจ้านาย's call): a campaign that is not running the hidden third
    core has nothing to DO with a long game — no pressure, no verdicts, no re-planning — so paying
    for a model call and putting a war on its calendar would be a cost with no feature behind it."""
    if H.schedule_is_fanfic(db):
        return "fanfic"                       # its spine is the source's canon; not ours to invent
    meta = H.load_campaign_meta(db)
    if not (bool(meta.get("showrunner", False)) or meta.get("campaign_type") == "fanfic"):
        return "showrunner_off"
    if any(isinstance(e, dict) and e.get("tier") == "major"
           for e in (H.load_timeline(db).get("events") or [])):
        return "has_major"                    # a long game already exists — never overwrite one
    return ""

@H.app.route("/api/premise/scan", methods=["POST"])
def api_premise_scan():
    """PROPOSE this world's long game — one major event plus the 2-4 steps toward it — read off the
    canon the author just finished building. Writes NOTHING: the proposal goes through the same
    confirm-before-commit shape the schedule scan uses, because a spine the author never agreed to is
    a story they did not choose."""
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if H.is_v2_save(db):                 # v2: no premise lane yet (a model call on a save it cannot read)
        return jsonify({"ok": False, "code": "v2_not_yet"})
    why = _premise_blocked(db)
    if why:
        return jsonify({"ok": False, "code": why}), (409 if why == "fanfic" else 200)
    _, sec = H.get_model_info(cfg)
    if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return jsonify({"ok": False, "code": "no_model"}), 400
    rows, tempo = H.build_premise(db, sec, cfg)
    return jsonify({"ok": True, "events": rows, "tempo": tempo})

@H.app.route("/api/premise/save", methods=["POST"])
@H.author_endpoint("spine.premise")
def api_premise_save():
    """Commit the CONFIRMED premise. body {events:[row,…], tempo:"…"}.

    Written through apply_spine_upsert, never through /api/schedule/save: that door replaces the
    whole event list, so committing a premise there would delete an author schedule saved seconds
    earlier in the same ▶ press. Upsert also mints the stable `p{n}` ids the `feeds` edges need."""
    b   = request.get_json(force=True, silent=True) or {}
    cfg = H.load_cfg(); db = H.get_db(cfg)
    why = _premise_blocked(db)
    if why:
        return jsonify({"ok": False, "code": why}), (409 if why in ("fanfic", "has_major") else 200)
    rows = b.get("events")
    if not isinstance(rows, list) or not rows:
        return jsonify({"ok": False, "code": "bad_body"}), 400
    tl = H.load_timeline(db)
    if not str(tl.get("origin") or "").strip():
        tl["origin"] = "author"               # this world's own standing plan, not a source's canon
        H.save_timeline(db, tl)
    rep = apply_spine_upsert(db, rows, [], pace=str(b.get("tempo") or ""))
    if H.load_flags(db).get("game_started"):
        rep["seeded"] = H._seed_new_spine_beats(db)
    graph = H.beat_edges(db)
    return jsonify({"ok": True, **rep, "majors": graph["majors"],
                    "events": _spine_rows_view(H.load_timeline(db))})

@H.app.route("/api/schedule/save", methods=["POST"])
@H.author_endpoint("spine.schedule")
def api_schedule_save():
    """Commit the author's CONFIRMED schedule to World/07_Timeline.json — the only write in this
    feature. body: {events:[{title,summary,when_text,day,impact,cast}]} (day = 1-based story day).
    An empty list is a valid answer ("nothing is scheduled"): it clears an author schedule rather
    than being ignored, so a mistaken scan can be taken back off the clock.

    If the story has already begun, the beats are also seeded onto the live clock right away —
    otherwise they would sit in the spine until a reset-play, which is not what saving means. Days
    already behind the current in-game day are reported back as `stale`: they are still seeded (the
    engine fires an overdue beat at the next turn, which is the honest reading of "it was due"), but
    the author is told, because a schedule written for day 3 lands very differently on day 40."""
    b   = request.get_json(force=True, silent=True) or {}
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if H.schedule_is_fanfic(db):
        return jsonify({"ok": False, "code": "fanfic"}), 409
    rows = b.get("events")
    if not isinstance(rows, list):
        return jsonify({"ok": False, "code": "bad_body"}), 400
    events = H.author_schedule_events(rows)
    tl = H.load_timeline(db)
    tl.update({"origin": "author", "source": "", "sources": [],
               "entry_point": {"label": "story start", "game_day": 0},
               "events": events})
    H.save_timeline(db, tl)
    seeded, stale = 0, 0
    if H.load_flags(db).get("game_started"):
        today  = H.clock_day(H.load_index(db))
        stale  = sum(1 for e in events if e["due_day"] < today)
        seeded = H.seed_timeline_events(db)
    return jsonify({"ok": True, "count": len(events), "seeded": seeded, "stale": stale,
                    "events": _schedule_rows_view(tl)})

@H.app.route("/api/play/begin", methods=["POST"])
def api_play_begin():
    """Start the story WITHOUT running the Narrator. The authored opening scene is committed verbatim as the
    first turn's narration (player_input empty) — so it shows as the opening AI message and future turns read
    it back as prior assistant context — then the game is marked started. The Auditor DOES run once over the
    opening: it summarizes the scene and records the initial state (location, NPCs present, date/time, world
    facts introduced) so the world reflects the opening before the player's first move. The Narrator stays
    silent — the opening is authored, not generated — and the first *real* player turn (POST /api/send) is
    what drives it. If the AI is offline the opening still commits (no state changes). Idempotent: if the
    story already began, it's a no-op."""
    cfg   = H.load_cfg()
    db    = H.get_db(cfg)
    if H.is_v2_save(db):                 # v2 phase 2: the opening is committed by the v2 side
        return H.v2_begin(db)
    cfg   = H.effective_cfg(cfg, db)     # B2: fanfic campaigns seed + plan with the Showrunner from the opening
    flags = H.load_flags(db)
    if flags.get("game_started"):
        return jsonify({"ok": True, "already": True})
    # readiness: world + player-character built, and an opening scene authored
    missing = [m for m, k in (("world", "world_created"), ("character", "pc_created")) if not flags.get(k)]
    opening = H._opening_text(db)
    if not opening:
        missing.append("opening")
    if missing:
        return jsonify({"ok": False, "error": "not ready", "missing": missing}), 400

    H.capture_start(db)                  # v2 0.6.4: freeze the pre-play campaign once — the "reset play" target
                                       # (first line that touches disk: before the T0 checkpoint and compile)

    pri, sec = H.get_model_info(cfg)
    index = H.load_index(db)
    turn  = index.get("current_turn", 0)
    H.snapshot_turn(db, turn)            # checkpoint BEFORE the opening mutates flags/state → the undo target

    # distill pre-game lore into canon once (same one-time step the old auto-start did)
    if not flags.get("worldbook_compiled"):
        try:
            if H.compile_worldbook(db, sec):
                flags["worldbook_compiled"] = True
        except Exception as _e:
            _swallow("worldbook.compile", _e)
    flags["game_started"]  = True      # mark started BEFORE the Auditor runs so it audits a STORY turn, not setup
    flags["start_created"] = True
    H.save_flags(db, flags)
    # Fanfic: seed the source's future story beats into the live countdown (idempotent; re-seeds
    # after a reset-play from the kept spine). No-op for OC campaigns / no timeline.
    try:
        H.seed_timeline_events(db)
    except Exception as _e:
        _swallow("timeline.seed", _e)

    # Auditor pass over the AUTHORED opening — it summarizes the scene and records the initial state
    # (location, NPCs present, date/time, world facts introduced) so the world is set up before the player's
    # first move. The Narrator is NOT called; the opening prose is committed verbatim below as this turn's
    # narration. AI offline → fall back to the deterministic no-op output (opening still commits, no changes).
    H.migrate_on_load(db)
    state = H.load_state(db)
    prior_error = index.get("last_error", "")
    _all_npcs = state["npcs"]
    state["npcs"] = H.relevant_npcs(_all_npcs, turn)
    state["known_cast"] = H.known_cast_digest(
        _all_npcs, exclude_ids={n.get("npc_id") for n in state["npcs"] if isinstance(n, dict)})
    # P6 · [A:] ถามคำถามที่หน้าต่าง 12 เทิร์นตอบไม่ได้ ("ยังอยู่แถวนี้ไหม" = เรื่องของเวลาโลก
    #      ไม่ใช่ของจำนวนเทิร์น) ⇒ ฝากรายชื่อเต็มไว้ให้มัน · เส้นทางที่ส่ง load_state ตรง ๆ
    #      ถือของเต็มอยู่แล้ว จึงไม่ต้องมีคีย์นี้ และ _away_cast ตกไปใช้ state["npcs"] เอง
    state["cast_all"] = _all_npcs
    most    = H.encode_most(state, index, cfg)
    history = H.get_recent_history(index, cfg.get("history_turns", 5))
    query   = H.build_query("", state, db)
    _ab = H._auditor_recall_budget(cfg, sec) if cfg.get("recall", True) else 0
    if _ab > 0:
        _snip = int(cfg.get("recall_snippet_chars", 1200))
        _rb, _ = H.recall_block(db, query[0], query[1], query[2],
                              _ab, set(), H.recall_k_for(_ab, _snip, cfg), _snip,
                              query_text=(query[3] if len(query) > 3 else ""), cfg=cfg,
                              q_tags=(query[4] if len(query) > 4 else None))
        if _rb:
            history = _rb + "\n[RECENT]\n" + history
    active_events = H._events_view(H.load_json(db/"Events"/"World_Chronicles.json").get("active_events", []),
                                 H.clock_day(index), int(index.get("current_turn", 0) or 0),
                                 now_min=absolute_minutes(index))
    due_events = H.tick_events(db, H.clock_day(index), cfg.get("event_burst_cap", H.EVENT_BURST_CAP),
                             turn=int(index.get("current_turn", 0) or 0),
                             shifted=H.pressure_shifted_due(db, cfg),
                             now_min=absolute_minutes(index))

    scene_msg = (
        "[OPENING_SCENE] The text below is the story's AUTHORED opening scene — it establishes the starting "
        "situation, it is NOT a player action. Read it and record ONLY the initial state it sets up: current "
        "location, any NPCs present, the in-game date/time, and any world facts it introduces. Treat it as "
        "in-character scene-setting (is_ooc=false), advance NO in-game time (pacing=\"observation\", "
        "time_passed={days:0,hours:0}), and "
        "do NOT plan a next move — there is no player turn yet. "
        # The one turn on which the starting HOUR can still be declared, so the ask lives here rather
        # than in the core: a rule that applies once must not be paid for on all 180 turns after it.
        # The field it answers into does live in the core schema — a rule the model can read but has
        # no slot to answer in is the body_needs shape, where a perfectly-delivered instruction
        # scored 0 of 26 turns.
        "IF the scene names the time of day it opens on — a clock reading (\"สิบเจ็ดนาฬิกาตรง\", "
        "\"half past eight\") or a part of the day (\"ช่วงเย็น\", \"ก่อนรุ่งสาง\", \"late at night\") — "
        "set world_updates.start_time to it: \"HH:MM\" when the scene is that precise, otherwise one of "
        "\"dawn\",\"morning\",\"noon\",\"afternoon\",\"evening\",\"night\",\"midnight\". This is the ONE turn on "
        "which it can be recorded. Leave it \"\" if the scene does not say what time it is — do not guess "
        "an hour the author did not write.\nScene:\n" + opening
    )
    cross_ref = H.build_cross_recall(db, opening, cfg)   # ground the opening harvest on the author's raw build-tab notes
    a_out = H.call_auditor(scene_msg, most, state, history, sec, flags, due_events, active_events,
                         prior_error, cross_ref, cfg, intake=False,   # authored opening — no clock starts here
                         index=index)                                 # …but it IS where a world gets dated
    if a_out:
        a_out["is_ooc"] = False                        # the opening is always in-story scene-setting
        a_out["time_passed"] = {"days": 0, "hours": 0} # turn 0 — no story time has elapsed yet
        a_out["pacing"] = "observation"                # …and the authored scene costs no base-rate time
        # The hour the opening scene names ("นาฬิกาโรงเรียนดังบอกเวลา สิบเจ็ดนาฬิกาตรง" → 17:00).
        # Applied to THIS index object rather than through apply_world's own load→save, and that is
        # not a style choice: log_turn below writes this very dict straight to disk AFTER the
        # write-set _apply_turn opened has already been flushed, so a clock set on any other copy
        # is overwritten by the stale one a few lines later. The one place a turn's index may be
        # edited is the copy the turn is holding.
        # authored=False — an hour the author typed in the build tab outranks one read from prose.
        set_story_clock(index, (a_out.get("world_updates") or {}).get("start_time"), cfg=cfg)
        # narrating=False: this lane commits the AUTHORED opening verbatim and never calls the
        # Narrator, so a beat due on day 0 has no one to announce it — it must keep its full grace
        # for the player's first real turn instead of being spent on a turn that cannot carry it.
        H._apply_turn(a_out, flags, db, turn, index, cfg, due_events, "", sec, narrating=False)
    else:
        a_out = H._make_fallback("", most)               # AI offline → commit opening with no state changes
    a_out.setdefault("turn_summary", {})["player_action"] = "(ฉากเปิด)"

    # commit the opening as this turn's narration — authored, not generated. player_input="" → history shows an
    # AI-only opening bubble, and build_history_messages feeds it to later turns as prior assistant context.
    H.log_turn(turn, "", most, a_out, opening, index, db, "")
    if H.showrunner_should_run(H.load_plot(db), turn, cfg):   # seed long-term arcs off the opening (hidden core, default OFF)
        H.enqueue_showrunner_job(db, sec, cfg)
    return jsonify({"ok": True, "opening": opening, "turn": turn})

@H.app.route("/api/state")
def api_state():
    cfg = H.load_cfg()
    return jsonify(H.get_stats(H.get_db(cfg)))

@H.app.route("/api/tracker")
def api_tracker():
    """Previous turn's tracker (raw MOST string + decoded fields + turn summary) for the slide-out tracker window."""
    cfg = H.load_cfg(); db = H.get_db(cfg)
    turns    = H.all_logged_turns(db)
    if not turns:
        return jsonify({"empty": True})
    last = turns[-1]
    raw  = last.get("most_snapshot", "")
    return jsonify({
        "empty":   False,
        "turn":    last.get("turn_id", 0),
        "player":  last.get("player_input", ""),
        "raw":     raw,
        "decoded": H.decode_most(raw),
        "summary": last.get("auditor_output", {}).get("turn_summary", {}) or {},
    })

def _undo_target(db: Path, snaps: list, keep) -> tuple:
    """(checkpoint to restore, refusal) for /api/undo. No keep_turn = the latest checkpoint (one turn back)."""
    if keep is None:
        return max(snaps), ""                          # checkpoint = state before the latest turn
    try:
        keep = int(keep)
    except (TypeError, ValueError):
        return None, "keep_turn ต้องเป็นเลขเทิร์น"
    after = [t.get("turn_id", 0) for t in H.all_logged_turns(db) if t.get("turn_id", 0) > keep]
    if not after:
        return None, "เทิร์นนี้เป็นเทิร์นล่าสุดอยู่แล้ว"
    last = min(after)                                  # the turn right after T — its checkpoint is "T is the newest"
    if last not in snaps:                              # fell out of the ring: never land somewhere near T instead
        return None, f"ย้อนได้ไกลสุด {H.SNAP_MAX} เทิร์น"
    return last, ""

# {"keep_turn": T} (10-16 rewindto · เจ้านาย "ย้อนหลายเทิร์นต่อครั้ง") rewinds many at once: T stays as the
# newest turn, everything after it goes. It is the same restore one press of undo does, aimed at the
# checkpoint of the turn logged right after T — restore_snapshot already drops every newer checkpoint,
# so N presses and one jump land on the same bytes (tests/v2/rewind_to_test.py R2).
@H.app.route("/api/undo", methods=["POST"])
def api_undo():
    """Rewind one turn: restore the checkpoint taken before the most recent turn, discarding it — like loading a save. Repeatable up to SNAP_MAX turns back. {"keep_turn": T} = back to T in one jump (see above)."""
    cfg = H.load_cfg()
    db  = H.get_db(cfg)
    snaps = H.list_snapshots(db)
    if not snaps:
        return jsonify({"ok": False, "error": "ไม่มีเทิร์นให้ย้อน"}), 400
    last, why = _undo_target(db, snaps, (request.get_json(silent=True) or {}).get("keep_turn"))
    if why:
        return jsonify({"ok": False, "error": why}), 400
    if not H.restore_snapshot(db, last):
        return jsonify({"ok": False, "error": "restore failed"}), 500
    # 🔑 The rewind itself is what invalidates any Showrunner pass still in the model. Bumping here
    # rather than inside restore_snapshot keeps the counter tied to the PLAYER's act of rewinding.
    H.bump_plot_generation(db)
    return jsonify({
        "ok":          True,
        "undone_turn": last,
        "undo_left":   len(H.list_snapshots(db)),
        "stats":       H.get_stats(db),
        "turns":       (turns := H.recent_turns_for_screen(db, cfg)),   # O3: reuse cfg, don't reload
        "more":        H._screen_slice(db, cfg)[1],
        "rewind":      rewind_keepable(db, turns),
    })
