"""The v1 turn pipe

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import g
from flask import jsonify
import hashlib
import threading
import time
import uuid
from web.engine.clock import absolute_minutes
from web.engine.clock import apply_pacing as apply_date
from web.engine.clock import date_source
from web.engine.encounter import roll_encounter
from web.engine.storage import _swallow
from web.engine.storage import _turn_cache_begin
from web.engine.storage import _turn_cache_commit
from web.engine.storage import _turn_cache_end
from web.engine.storage import save_json_atomic
from web.engine._host import H

# ── moved code ──
# Fields the engine forcibly clears when a turn arrives while the game is PAUSED, so "pause" always
# means pause regardless of how the model classified the message. Each value is a factory → a fresh
# object every turn (never share a mutable default across turns). Single source of truth: add a new
# Auditor result field here and it is auto-frozen on pause — no scattered hand-edit to forget.
PAUSE_NEUTRALIZE = {
    "is_ooc":            lambda: True,
    "stat_changes":      dict,
    "appearance_updates": dict,                   # a paused turn never re-dresses the PC
    "intimacy_updates":   dict,                   # …nor moves the meter
    "inventory_changes": lambda: {"remove": [], "add": [], "currency": 0},
    "currency_change":   lambda: 0,
    "new_law":           lambda: None,
    "flag_changes":      dict,
    "updated_flags":     dict,
    "world_updates":     dict,
    "location_update":   dict,
    "event_updates":     dict,
    "time_passed":       lambda: {"days": 0, "hours": 0},
    "pacing":            lambda: "observation",   # a paused turn freezes the clock (base rate off)
    "action_scale":      lambda: "",              # …and carries no action cost or skip landing time
    "action_minutes":    lambda: 0,
    "skip_to":           lambda: "",
    "explicit_date":     lambda: "",
}

# ─── Turn-pipeline phases (extracted from generate() so the central loop reads as a sequence of
#     named phases and each phase is unit-testable in isolation). Behaviour is unchanged: every SSE
#     `yield` stays in generate(); these helpers only do the non-yielding compute/side-effects. ───

# ════════════════════════════════════════════════════════════════════════════
#  §31 · ★ THE PLAY LOOP — one turn end to end (/api/send)
#       ★ หัวใจการเล่น: วงจรหนึ่งเทิร์นตั้งแต่ผู้เล่นกดส่งจนได้เรื่องกลับ
# ════════════════════════════════════════════════════════════════════════════
def _run_command_phase(cmd_result, lore_text, player_input, flags, db, turn, sec):
    """Deterministic command turns ([start]/[pause]/[resume]/[update_lore]). Persists flags, may
    compile the worldbook or write manual canon. Returns (auditor_out, fixed_response).
    The 'auditor_ok' SSE event stays in the caller so the stream protocol is identical."""
    fixed_response = None
    H.save_flags(db, flags)
    if cmd_result == "update_lore":          # manual canon override — deterministic, no LLM, anytime
        if lore_text:
            H.add_canon_entries(db, [{"topic": "lore", "text": lore_text}], turn, source="manual")
            fixed_response = f'📌 บันทึกลงคลังความรู้โลกแล้ว: "{lore_text}"'
        else:
            fixed_response = 'พิมพ์ข้อเท็จจริงตามหลังคำสั่งด้วย เช่น  [update_lore: แร่เอเลเมนต์เรืองแสงในที่มืด]'
        briefing = {"scene_context": "", "tone": "calm", "is_ooc": True, "npc_profiles": []}
    elif cmd_result == "start_game":
        if not flags.get("worldbook_compiled"):   # distill all pre-game lore into permanent canon (once)
            try:
                if H.compile_worldbook(db, sec):
                    flags["worldbook_compiled"] = True
                    H.save_flags(db, flags)
            except Exception as _e:
                _swallow("worldbook.compile", _e)   # never let canon compilation block [start]
        briefing = {"scene_context": "Game starting", "tone": "calm", "is_ooc": False, "npc_profiles": []}
    elif cmd_result.startswith("cannot_start"):
        missing = cmd_result.split(":", 1)[1] if ":" in cmd_result else "world,character,starting point"
        briefing = {"scene_context": f"Cannot start. Missing: {missing}", "tone": "calm", "is_ooc": True, "npc_profiles": []}
    elif cmd_result == "pause":
        briefing = {"scene_context": "Game paused", "tone": "calm", "is_ooc": True, "npc_profiles": []}
        fixed_response = H.PAUSE_MSG          # bare "หยุด" → short, deterministic, no LLM
    elif cmd_result == "resume":
        briefing = {"scene_context": "Game resumed", "tone": "calm", "is_ooc": False, "npc_profiles": []}
    else:
        briefing = {"scene_context": "", "tone": "calm", "is_ooc": True, "npc_profiles": []}
    auditor_out = {
        "directors_briefing": briefing,
        "is_ooc":         briefing.get("is_ooc", True),
        "intent":         player_input,
        "action_success": True,
        "new_law":        None,
    }
    return auditor_out, fixed_response


def _apply_turn(auditor_out, flags, db, turn, index, cfg, due_events, player_input, sec, narrating=True,
                skipped=False):
    """Apply one turn's state mutations as an ALL-OR-NOTHING write-set: every save in this phase is
    batched and flushed atomically on success; any exception drops the whole batch, so disk is never
    left half-applied (Centralization C2 / Stability S6). Returns fixed_response."""
    _turn_cache_begin()
    try:
        fixed_response = _apply_turn_inner(auditor_out, flags, db, turn, index, cfg, due_events, player_input, sec,
                                           narrating=narrating, skipped=skipped)
        _turn_cache_commit()        # success → flush all batched writes to disk atomically
        return fixed_response
    finally:
        _turn_cache_end()           # always clear the write-set; an uncommitted batch is discarded


def _apply_turn_inner(auditor_out, flags, db, turn, index, cfg, due_events, player_input, sec, narrating=True,
                      skipped=False):
    """Body of the normal Auditor branch: pause-freeze neutralization, then stat/inventory/canon/
    world/knowledge/location/encounter/NPC/event/date, plus optional web grounding.
    All save_json calls here are batched by the surrounding _apply_turn() write-set."""
    fixed_response = None
    # The game is STOPPED → the engine (not the model) freezes the turn: OOC only, no narration,
    # no time/MOST/stat/world/lore advance. The model sometimes misreads a paused 'edit my
    # character' message as an in-character action (is_ooc=false) and would narrate AND emit
    # stat/world/canon deltas — neutralize all of that here so pause always means pause. Only
    # the NPC-authoring payload (directors_briefing.npc_profiles + char_authoring) survives.
    if flags.get("game_started") and flags.get("game_paused"):
        for _field, _fresh in PAUSE_NEUTRALIZE.items():
            auditor_out[_field] = _fresh()
        _ts = auditor_out.get("turn_summary")           # keep the log summary, but capture no world lore while paused
        if isinstance(_ts, dict):
            _ts["world_changes"] = []; _ts["new_knowledge"] = []; _ts["important_notes"] = ""
    if auditor_out.get("updated_flags"):
        # game_started/game_paused are command-only (set by detect_command), never by the Auditor
        safe = {k: v for k, v in auditor_out["updated_flags"].items()
                if k not in ("game_started", "game_paused")}
        if safe:
            flags.update(safe)
            H.save_flags(db, flags)
    _tx_cues = H.apply_changes(auditor_out, db, cfg)
    # Hand the visible layer to the second pass BEFORE anything reads it, so there is exactly one
    # writer for the turn rather than a first write this pass would then have to correct. Both the
    # PC path below and tick_npc_bodies further down read the same dicts this edits in place.
    H.strip_round1_body(auditor_out,
                      bool(flags.get("game_started") and not auditor_out.get("is_ooc")), cfg)
    H._apply_appearance(auditor_out.get("appearance_updates") or {}, db)   # visible layer (clothes/posture/who is close)
    H.apply_setup(auditor_out.get("updated_flags") or {}, db)
    H.apply_canon(auditor_out, db, turn, flags.get("game_started", False), bool(cfg.get("chrysalis")))
    if cfg.get("chrysalis"):
        H.promote_and_expire_provisional(db, turn, player_input, cfg)
        if cfg.get("chrysalis_semantic"):
            H.apply_canon_review(db, auditor_out.get("canon_review") or {}, turn, cfg)
    H.apply_world(auditor_out.get("world_updates") or {}, db)
    if flags.get("game_started") and not auditor_out.get("is_ooc"):
        H.apply_knowledge(auditor_out, db, turn)   # accumulate learned facts → mental.known_facts
    if flags.get("game_started") and not auditor_out.get("is_ooc"):
        H.apply_location(auditor_out.get("location_update") or {}, db)
        # Engine rolls a rare area encounter — only on calm exploration/travel/idle turns
        _br = auditor_out.get("directors_briefing", {}) or {}
        if auditor_out.get("allow_encounter", True) and _br.get("tone") != "tense":
            _loc = H.load_json(db/"World"/"01_Geography.json").get("current_location", {})
            _cue = roll_encounter(_loc, index, turn)
            if _cue:
                _br.setdefault("signals", []).append(_cue)
                auditor_out["directors_briefing"] = _br
    # Persist NPCs. In-scene: always. Setup phase (pre-start): always (auto-create).
    # A PAUSED OOC turn that carries NPC data is deliberate character authoring (the player
    # stopped to add/update a character) — persist it EVEN if the model forgot to set
    # char_authoring (it often does on update-by-reveal phrasings), so the edit is never lost.
    # Ordinary OOC chat mid-play (not paused) never mutates characters.
    _ab        = auditor_out.get("directors_briefing", {}) or {}
    _char_auth = _ab.get("char_authoring") if isinstance(_ab.get("char_authoring"), dict) else None
    _profs     = _ab.get("npc_profiles") or []
    H.drop_pc_profiles(_profs, db)     # ceiling guard BEFORE the write gate (and before the
                                     # authoring summary below, so it never claims a PC "save")
    # Who the Auditor itself moved a body for this turn — snapshotted HERE, ahead of apply_npcs and
    # enrich_npc_profiles, so it stays the model's own report and never picks up a `body` that the
    # engine filled in from disk. _partner_id leans on it when `acts_with` names nobody on the
    # roster, which is what the Auditor does when the NPC is the one acting on the PC.
    _body_npcs = [H._safe_name(str(p.get("npc_id") or p.get("name") or ""))
                  for p in _profs
                  if isinstance(p, dict) and isinstance(p.get("body"), dict) and p.get("body")]
    _authoring = bool(auditor_out.get("is_ooc") and flags.get("game_started")
                      and flags.get("game_paused") and (_char_auth or _profs))
    _existing  = {p.name for p in (db / "NPCs").iterdir()} if (db / "NPCs").exists() else set()
    _ret_cues  = []
    if (not auditor_out.get("is_ooc")) or (not flags.get("game_started")) or _authoring:
        # position_with rides along as the one-directional corroboration for `present` (see
        # row_present): same response, same turn, and its own prompt defines it as who is within
        # touching distance right now — so it can only ever confirm someone IS here.
        _ret_cues = H.apply_npcs(_profs, db, turn, frozen=(_authoring or not flags.get("game_started")),
                               pos_with=(auditor_out.get("appearance_updates") or {}).get("position_with")) or []
    # Deterministic confirmation for a paused character-authoring turn — skip the Narrator LLM,
    # reply verbatim, stay OOC (no narration / no time advance), exactly like [update_lore].
    if _authoring:
        if _char_auth:
            _act  = "อัพเดท" if str(_char_auth.get("action", "")).lower().startswith("upd") else "สร้าง"
            _nm   = (_char_auth.get("name") or _char_auth.get("npc_id") or "ตัวละคร").strip()
            _sm   = (_char_auth.get("summary") or "").strip()
            _line = f'✅ {_act}ตัวละคร "{_nm}" แล้ว' + (f": {_sm}" if _sm else "")
        else:                              # model omitted char_authoring → summarize from the profiles
            _bits = []
            for _p in _profs:
                if not isinstance(_p, dict):
                    continue
                _id = H._safe_name(str(_p.get("npc_id") or _p.get("name") or _p.get("descriptor") or ""))
                _nm = (_p.get("name") or _p.get("descriptor") or _id or "ตัวละคร").strip()
                _ac = "อัพเดท" if _id in _existing else "สร้าง"
                _ex = [x for x in (f"อารมณ์ {_p.get('mood')}" if _p.get("mood") else "",
                                   f"ความสัมพันธ์ {_p.get('relation')}" if _p.get("relation") else "") if x]
                _bits.append(f'{_ac} "{_nm}"' + (f" ({', '.join(_ex)})" if _ex else ""))
            _line = "✅ " + ("; ".join(_bits) if _bits else "บันทึกการแก้ตัวละครแล้ว")
        fixed_response = _line + '\n\nพิมพ์ "เล่นต่อ" เพื่อกลับเข้าเล่น'
    # Advance game_day/date/clock FIRST so new events anchor their due_day to this turn's elapsed
    # in-game time. Before the game starts there is no story time yet → freeze (a setup/OOC message
    # must not creep the clock forward at the base rate).
    # player_input rides along so a skip the PLAYER stated outranks the Auditor's pacing label.
    # Measured before this: of 53 turns where the player wrote an unmistakable skip, 32 were
    # dropped — a bare "วันต่อมา" always landed, the same words inside a sentence never did.
    _cal_before = date_source(index)
    # Last turn's narration said more time passed than the clock charged → collect the difference
    # now. Kept in its OWN file, not in the index: the Tagger writes it from a background thread
    # while the next turn may be saving the index on the request thread, and two writers on one
    # file is how a value gets silently clobbered. One writer each, and they never touch the same
    # bytes. Read-and-clear so a debt can be paid exactly once.
    _debt = H.clock_debt(db)
    _adv_min = apply_date(auditor_out, index, cfg, frozen=not flags.get("game_started"),
                          player_input=player_input, debt_min=_debt)
    if int(index.get("last_debt_paid_min", 0) or 0) > 0:
        H.clear_clock_debt(db)          # paid — and only now. An OOC turn leaves it standing.
    # The fiction just said what year it is, on a campaign that had never been dated → start SHOWING
    # dates instead of "Day 12". This fires on the TRANSITION only, so it happens at most once per
    # campaign: an author who later switches the display back off keeps that choice forever, because
    # date_source is already set and the transition can never come round again. That one-shot shape
    # is the whole reason this is not another switch to manage — the calendar arrives with the story
    # that needs it, which is what the play screen's date row could never do from the world tab.
    #
    # …but "later" was doing all the work in that sentence. An author who turns the display OFF
    # BEFORE the story ever names a year is not protected by date_source, because there is nothing
    # stamped yet — the fiction volunteers a date two turns on and the switch they just set comes
    # back on under them. The whole rule now lives in date_display_earned, where a test can see it.
    if H.date_display_earned(_cal_before, index, cfg, H.load_campaign_meta(db)):
        H.save_campaign_meta(db, {"ingame_date": True})
        cfg = {**cfg, "ingame_date": True}       # this turn's tracker prints the date it just earned
    # Remember the story time that ACTUALLY elapsed → next turn's TIME_GAP nudge (npc_plan_nudges
    # reads it before the next Auditor call). Measured from what the clock moved, not from the
    # model's raw time_passed, so base-rate minutes are counted too.
    index["last_time_gap_hours"] = _adv_min // 60
    # …and now that the clock has moved, everyone the PC is NOT with gets on with their own day.
    # Runs after apply_date so it spends the time this turn actually cost, and only on real play
    # turns — a paused/OOC exchange is not story time and must not finish anyone's errands.
    if flags.get("game_started") and not auditor_out.get("is_ooc"):
        # 💥 This set used to be "everyone the Auditor wrote a row for", which is why the offscreen
        # layer barely ever ran: the prompt asks for a row for anyone MENTIONED, and the engine's own
        # TIME_GAP nudge asks for one for anyone whose plan moved OFFSCREEN — so the very characters
        # this loop exists to advance were the ones being marked as in the room and skipped. Measured
        # on the real save: paul-warkner finished 2 errands in 247 turns, and only on the turns the
        # model happened not to mention him. It reads presence off disk now (apply_npcs ran above).
        _scene_ids = H._in_scene_ids(db, turn)
        # ข้ามเวลาแรง ๆ ⇒ P6: เผาใบที่ทำอยู่จบแล้วหยุด (ไม่ไล่ปิดทั้งคิวรวดเดียว)
        H.tick_todo_clock(db, _scene_ids, index, cfg,
                        one_only=int(index.get("last_time_gap_hours") or 0) >= H.SKIP_GAP_HOURS)
        # 2026-09-03-offscene-plan · ชั้น `plan` ของคนที่เทิร์นนี้ *ไม่มีแถว*. `apply_npcs` (รันไปแล้ว
        # ข้างบน) เดินพื้นเวลาให้เฉพาะแถวที่ Auditor เขียนถึง ⇒ คนนอกฉากไม่เคยได้ ตัวนี้ปิดช่องนั้น
        # 🔒 หลัง `tick_todo_clock` ไม่ใช่ก่อน: สองชั้นอ่านนาฬิกาเรือนเดียวกัน แต่คนละคิว ไม่แย่งกัน
        H.tick_plan_clock(db, index, turn)
        # P4① · กิจวัตร → คิวงาน. หลังนาฬิกา ไม่ใช่ก่อน — ไม่งั้นงานที่เพิ่งป้อนจะถูกนาฬิกาของ
        # เทิร์นนี้จ่ายค่าให้ทันที ทั้งที่ตัวละครยังไม่ได้เริ่มทำสักนาที
        H._routine_feed(db, index, cfg, turn)
        # ── P8 · ผู้เขียนแผนหลัก — พาสแยก ยิงเฉพาะตอนมีคนที่ยังไม่มีแผน แล้ว **ดับตัวเองต่อคน** ──
        # วัดแล้ว 84% ของคาสต์ไม่มีแผนหลักที่เดินได้ ⇒ ทุกคนตกลงมาวนอยู่ที่แผนย่อยใบเดียว.
        # ครั้งละ 2 ใบ เพื่อกระจายต้นทุนแทนที่จะจ่ายก้อนเดียว — คาสต์ 62 ใบใช้ ~26 เทิร์นก็ครบ
        # แล้วเงียบไปเอง. ⚠️ พาสนี้ให้ *ความตั้งใจ* เท่านั้น ไม่เลื่อนขั้นให้ใครสักคน — การเลื่อน
        # เป็นงานของพื้นเวลา (`apply_npcs` + `tick_plan_clock`) ซึ่งเดินตามงบที่โมเดลตั้งเอง
        # ⛔ ไม่มีสวิตช์เปิด/ปิด (กติกาประจำ: มี 33 ตัวแล้ว · ของใหม่เปิดตายตัว) — กำแพงที่คุมต้นทุน
        #    เป็น *เชิงโครงสร้าง*: ไม่มีคนที่ไม่มีแผน = ไม่มีคำขอ. คาสต์ที่ถูกเขียนครบแล้วจ่าย 0
        _pa = H._plan_author_targets(db, _scene_ids, turn, H.PLAN_AUTHOR_PER_TURN)
        if _pa:
            _pa_out = H.plan_author_pass(db, sec, cfg, index, turn, _pa)
            if _pa_out is not None:
                H.apply_plan_author(db, _pa_out, index, turn, _pa)
    # PC status states: apply the Auditor's add/remove, then run the engine lifecycle (drain/self-heal).
    # After apply_date so a fresh wound's since_day anchors to this turn's elapsed in-game time.
    # Wake-up runs FIRST (a collapse on an earlier turn ends now), then the Auditor's add/remove,
    # then drain — and only after ALL hp mutations does the threshold check read the meter.
    # Collapse/wake are gated to real play turns: an OOC chat must never narrate a blackout.
    _play_turn = flags.get("game_started") and not auditor_out.get("is_ooc")
    _wake_cues = H.wake_from_collapse(db, turn, index, cfg) if _play_turn else []
    H._apply_status_updates(auditor_out.get("status_updates") or {}, db, turn, H.clock_day(index),
                          absolute_minutes(index))
    _fx_cues = H.tick_statuses(db, index)
    # …and the way back up, right after the way down, so a meter is drained and refilled against the
    # same elapsed minutes and the two can never disagree about how much time this turn was.
    _vt_cues = H.tick_vitals(db, index, _adv_min, cfg) if _play_turn else []
    # P4 · ความต้องการของร่างกายเดินตามนาฬิกาชุดเดียวกับสองบรรทัดบน — วางไว้ติดกันเพื่อให้ทั้งการหัก
    # และการคืนอ่านนาทีชุดเดียว และไม่มีทางเถียงกันว่าเทิร์นนี้ยาวเท่าไร
    _nd_cues = H.tick_needs(db, index, cfg) if _play_turn else []
    if _play_turn:
        H.tick_npc_needs(db, index, cfg=cfg)
    _hp_cues = H.hp_condition_cues(db, index, turn) if _play_turn else []
    _ap_cues = H.appearance_cues(db) if _play_turn else []
    _in_cues = H.tick_intimacy(db, index, _adv_min, cfg,
                             auditor_out.get("intimacy_updates") or {}, turn,
                             _body_npcs) if _play_turn else []
    # The cast's bodies walk HERE rather than inside apply_npcs, which ran before apply_date and so
    # had no elapsed-minutes figure yet. Every meter in the turn therefore decays against the same
    # _adv_min — the player and the character opposite them cannot drift apart by construction.
    _iu_now  = auditor_out.get("intimacy_updates") or {}
    _peaked_npcs = set()
    _nb_cues = H.tick_npc_bodies(db, _profs, index, _adv_min, cfg, _iu_now,
                               H._ledger_partners(db, _iu_now, turn, _body_npcs),
                               turn=turn, peaked_out=_peaked_npcs) if _play_turn else []
    # …and the sensitivity map is trained HERE rather than inside tick_intimacy, where it lived
    # until 2026-08-30: it pays out only for a body the line above just ruled peaked, so it has to
    # read that ruling, and this is the first line in the turn where the ruling exists.
    if _play_turn:
        H._apply_touch_sens(db, _iu_now, turn, cfg, _peaked_npcs, _body_npcs)
        # …และ B4 อ่านคำตัดสินใบเดียวกัน — "เธอถึงจุดสูงสุด" มีนิยามเดียวในเครื่องนี้
        H.desire_from_peak(db, _peaked_npcs, cfg)
    _bd_cues = H.tick_bonds(db, index, _adv_min, cfg, turn) if _play_turn else []
    # _tx_cues rides here rather than being gated on _play_turn like the body layers: the refusal
    # it carries is the ONLY thing that reaches the Narrator (nothing downstream reads
    # action_success), and a turn where the engine silently withheld goods must never be narrated
    # as a completed purchase.
    # The world's calendar speaks in the engine's voice like every other cue here. Built BEFORE
    # apply_events, which is what stamps due_turns — read it after and every beat looks announced.
    # A beat the Auditor resolved THIS turn is already done: announcing it here would order the
    # Narrator to stage a scene the story just finished, on its way to the archive.
    _res_now = set((auditor_out.get("event_updates") or {}).get("resolve") or [])
    _can_announce = _play_turn and narrating
    # 🩸 `skipped` is passed in, never re-derived here: apply_date above has already overwritten
    # index['last_time_gap_hours'] with THIS turn's advance, while the backlog being announced was
    # released against the PREVIOUS turn's gap. Recomputing would put the cue and the release on two
    # different clocks — the beat would be freed as news and announced as an arrival.
    _ev_cues = H.event_due_cues([e for e in due_events if e.get("id") not in _res_now], db,
                              skipped=skipped, turn=turn) \
        if _can_announce else []
    _all_cues = (_tx_cues + _wake_cues + _fx_cues + _vt_cues + _nd_cues + _hp_cues + _ap_cues
                 + _in_cues + _nb_cues + _bd_cues + _ret_cues + _ev_cues)
    if _all_cues:
        _br = auditor_out.setdefault("directors_briefing", {})
        _sig = _br.get("signals") if isinstance(_br.get("signals"), list) else []
        _br["signals"] = _sig + _all_cues      # backstage cues → the Narrator lets the body show it
    H.apply_events(auditor_out.get("event_updates") or {}, due_events, db, turn, H.clock_day(index),
                 delivered=_can_announce, now_min=absolute_minutes(index))
    # Both web lanes below are behind the campaign's web-lookup switch (OFF by default), for the same
    # reason the entity lane is: an invented world has nothing to ground against, so a lookup can only
    # bring back something unrelated. This one never actually fired on any existing campaign
    # (web_context is empty in all 8), so gating it costs nothing and closes the same class of hole.
    if H.reference_enabled(cfg) and cfg.get("web_source", "wikipedia") == "wikipedia" \
            and auditor_out.get("wiki_query"):
        _hp = db / "World" / "05_History.json"; _h = H.load_json(_hp)
        if not _h.get("web_context"):                       # fetch once, at setup
            _ref = H.wiki_lookup(auditor_out["wiki_query"])
            if _ref:
                _h["web_context"] = _ref; H.save_json(_hp, _h)
    # Fan/derivative world → resolve the source universe to lookup handles once.
    if H.reference_enabled(cfg) and auditor_out.get("fanfic_source") \
            and not (H.load_reference(db).get("source_ctx") or {}).get("name"):
        _ctx = H.resolve_source_ctx(auditor_out["fanfic_source"], sec, cfg)   # resolve once, at setup
        if _ctx:
            with H._ref_lock:
                _rf = H.load_reference(db); _rf["source_ctx"] = _ctx
                save_json_atomic(H.reference_path(db), _rf)
    return fixed_response


def _build_narrator_context(auditor_out, flags, db, index, query, cfg, pri, prior_error, player_input, cross_ref=""):
    """Assemble everything the Narrator needs: briefing enrichment + prior-error signal,
    POV-neutralized history & recall, fresh post-apply tracker, canon/provisional/reference blocks,
    and the narration-mode directive. Returns (briefing, narr_msgs, recalled, tracker, canon, pc_name,
    mode_extra, digest, pc_profile)."""
    briefing = auditor_out.get("directors_briefing", {})
    briefing["is_ooc"] = auditor_out.get("is_ooc", False)
    if flags.get("game_started") and not briefing.get("is_ooc"):
        H.force_named_npcs(briefing, db, player_input)  # floor: a roster NPC the player names is never missing
        H.force_present_npcs(briefing, db,              # floor: …and so is one the SAVE says is standing here,
                           int(index.get("current_turn", 0) or 0))   # which since 2026-08-22 is the only floor
                                                      # there is — the first pass is no longer asked for a roster
        H.drop_pc_profiles(briefing.get("npc_profiles") or [], db)  # ceiling: the floors above can re-inject
                                                      # the PC from a roster an earlier miss polluted
        H.enrich_npc_profiles(briefing, db, cfg, index)  # give the Narrator full, continuous NPC personality
                                                      # (index → each NPC's age on THIS story-day)
    if prior_error and not briefing.get("is_ooc"):    # surface last turn's flag so the Narrator self-corrects
        briefing.setdefault("signals", []).append(f"PRIOR_ERROR {prior_error}: correct it this turn, do not repeat")

    # Size the blocks from what this campaign actually holds, so the room the worldbook and the
    # digest don't need goes to history/recall instead of sitting reserved and empty.
    _demand   = H.context_demand(db)
    _ovh      = H.turn_overhead_chars(briefing)     # measured: this scene's briefing, not a flat guess
    bud       = H.context_budgets(pri, cfg, "narrator", _demand, _ovh)
    _rstats = {}
    narr_msgs, recalled, _recent_ids = H.build_history_messages(
        db, H.history_budget_chars(pri, cfg, _demand, _ovh), query, cfg, stats=_rstats)
    H.record_recall_telemetry(db, index.get("current_turn", 0), _rstats)
    # Spine of everything before the live window (free — reuses the Auditor's per-turn summaries)
    # Which turns nobody was in the room for — computed once here and handed to the digest, so the
    # player's private turns are labelled in the very block that reads them back (knowledge wall).
    _unseen   = H.unwitnessed_turns(db)
    digest    = H.format_story_digest(index, bud["digest"], _recent_ids, H.load_story_summary(db),
                                    private=_unseen)
    # Frozen on the same cadence as canon, and for the same reason: it sits in front of the live
    # window, so if it moves the whole history behind it is billed at full price. It DOES move —
    # it is rebuilt against `_recent_ids`, which grows every turn, and every summarizer run rewrites
    # a chapter. Measured on ไซไฟอวกาศ T54-57 right after the switch went on: canon froze correctly
    # from T55 but the digest kept growing (0 → 2,624 → 3,721), and the narrator's cache stayed at
    # the core prompt until the turn where BOTH held still — then it jumped to 39,040 tokens. An
    # earlier check called the digest stable, but that was one turn pair on a campaign whose
    # summarizer happened to be idle; real play says otherwise.
    # The [UNSEEN] marks are part of this block's identity, so they belong in its freeze key. Caught
    # by the send-layer probe and by nothing else: the unit tests were green while the turn actually
    # going out carried the STALE untagged digest, because the freeze had been written before the
    # marks existed and `canon_refresh_turns` is 10. 🔑 A cached block whose key ignores a new input
    # does not go wrong — it goes SILENT, for as many turns as the cadence allows.
    digest    = H.stable_head_block(db, "digest", digest, index.get("current_turn", 0), cfg,
                                  key=f"{bud['digest'] // 4000}:"
                                      f"{hashlib.sha1(repr(sorted(_unseen)).encode()).hexdigest()[:8]}")
    _state    = H.load_state(db)
    # ⏱️ `db` ⇒ แถบนี้พก [X:] เคาน์ดาวน์ไปด้วย. **นี่คือแถบใบเดียวที่ผู้บรรยายได้เห็น** — ทุกใบ
    #    อื่นข้างล่างเป็นล็อก ไม่ใช่พรอมต์ (2026-09-07-cdtracker)
    tracker   = H.encode_most(_state, index, cfg, db)  # fresh (post-apply) so [T:] carries THIS turn's clock
    pc_name   = H.pov_short_name(_state.get("mental") or {})   # POV anchor: short 3rd-person referent for the PC
    pc_profile = H.format_pc_profile(db, int(cfg.get("pc_profile_budget", 1500)),
                                   mature=H.mature_on(cfg))   # full identity/appearance anchor
    if cfg.get("pov_guard", True) and pc_name:        # part E: strip 2nd-person 'คุณ' momentum from the
        narr_msgs = H.neutralize_pov_history(narr_msgs, pc_name)   # in-context history sent to the Narrator
        recalled  = H.neutralize_pov_prose(recalled or "", pc_name)   # (copy only — stored logs & player view untouched)
    if cfg.get("close_guard", True):                  # strip trailing next-move POLL momentum so the Narrator
        narr_msgs = H.neutralize_closing_poll_history(narr_msgs)      # doesn't imitate "end every turn by asking"
        recalled  = H.neutralize_closing_poll_prose(recalled or "")   # (copy only — logs & player view untouched)
    if cfg.get("dialogue_poll_guard", True):          # …and the mid-turn NPC-dialogue polls the close guard
        narr_msgs = H.strip_dialogue_polls_history(narr_msgs)         # never sees (same momentum, new hiding place —
        recalled  = H.strip_dialogue_polls(recalled or "")            # see strip_dialogue_polls; copy only, logs untouched)
    if cfg.get("dash_guard", True):                   # break the dash-CHAIN skeleton that lets whole
        narr_msgs = H.normalize_dash_history(narr_msgs)               # paragraphs be lifted between turns (2%→69% of
        recalled  = H.normalize_dash_prose(recalled or "")            # paragraphs by T197; copy only, logs untouched)
    if cfg.get("repeat_guard", True):                 # …and the half dash_guard could not reach: a closing
        narr_msgs = H.dedupe_repeated_closers(narr_msgs)              # paragraph reprinted turn after turn (76.5% of
                                                                    # T211-244). Runs LAST so it compares the text the
                                                                    # Narrator will really read, after every other
                                                                    # guard has already reshaped it — comparing before
                                                                    # them would miss a paragraph the dash pass had
                                                                    # just made look new. `recalled` is deliberately
                                                                    # untouched: it is one snippet per remembered turn,
                                                                    # never a run of consecutive closes, so there is no
                                                                    # drumbeat there to break (copy only, logs intact).
    # The recall block is NOT frozen, and that is the whole point of this lane: it is re-selected
    # against every turn's query, so a frozen copy answers the question the player asked SOME OTHER
    # TURN. Measured on ไปๆ 2026-08-27 by diffing what the re-ranker CHOSE (recall_telemetry.jsonl)
    # against what was actually SENT (the frozen Index/Stable_recall.json captured in Snapshots/):
    # 85.9% of turns shipped a stale block, and 74.2% of every memory the engine picked was thrown
    # away unsent. Across six real campaigns the stale rate ran 86-100%. The symptom reaching the
    # player is the Narrator inventing what it was never told: on T237 the player typed "เข้าห้องน้ำ",
    # recall correctly picked the five earlier bathroom turns (T61/T88/T92/T111/T182), and the prompt
    # carried a two-turn-old block about something else entirely — not one id in common.
    #
    # The freeze was added believing the head had to hold still as a unit ("leaving it live would
    # break the prefix one message after canon was frozen"). That premise is wrong, and the block
    # hashes say so: on the 180 frozen turns measured, `history`/`pov`/`extra` — every block that
    # sits AFTER this one — already changed on 98.9% of turns, while canon/digest changed on ≤1.7%.
    # The shared prefix therefore already ended right here. Letting recall move costs its own 6,786
    # chars (≈2,176 tokens) of cache credit and nothing downstream: +$0.00061/turn, +4.1% of the real
    # bill, against the $0.00064/turn already being spent to re-rank memories that were then discarded.
    #
    # 🔑 A block whose whole job is to answer THIS turn's query can never belong in the frozen head.
    # The freeze stays on canon and digest, which are long memory and genuinely do hold still.
    # always-on world facts, weighted toward what is ON SCREEN this turn: the player's line plus the
    # scene it answers (the input alone averages ~100 chars — far too thin a query to rank 159 facts).
    _scene = ((player_input or "") + "\n" + H.get_last_scene(db, 1200)).strip()
    canon     = H.format_canon(db, bud["canon"], _scene)
    if cfg.get("chrysalis"):                                                # + provisional (tagged unverified)
        _prov = H.render_provisional(db, int(cfg.get("chrysalis_prov_budget", 600)))
        if _prov:
            canon = (canon + "\n" + _prov).strip()
    # + cached source-canon for active entities — only for a campaign that asked for web lookup
    # (reference_enabled; OFF by default). Short-circuited before load_reference so an OC campaign
    # does not even read the stale file it may be carrying from the old always-on behaviour.
    _refblk = ""
    if H.reference_enabled(cfg):
        _ref_concepts = list(query[4] or []) if len(query) > 4 else []      # q_tags concepts (mapped via aliases)
        _ref_concepts = [tg.split(":", 1)[1] for tg in _ref_concepts if ":" in tg]
        for _k in (H.load_reference(db).get("entries") or {}):                # also any cached entity named in the input
            if _k.lower() in (player_input or "").lower():
                _ref_concepts.append(_k)
        _refblk = H.format_reference(db, _ref_concepts, bud["reference"], cfg)
    if _refblk:
        canon = (canon + "\n" + _refblk).strip()
    if cross_ref:                                                           # raw author drafts from the
        canon = (canon + "\n" + cross_ref).strip()                         # World/Character build tabs (reference-only, self-labeled)
    # 🔐 + the secret registry (2026-09-05). It rides the frozen head on purpose: the TEXT of a
    # secret is long-lived world fact and changes only when the author writes one, while the codes
    # that say WHO knows it ride the per-turn cards — the same "storage vs sending" split as
    # TODO_MAX/TODO_PROMPT_MAX. Putting the text on the cards instead would re-send every secret
    # once per character per turn, which is the quiet way a storage change doubles the bill.
    _secblk = H.format_secrets_block(db)
    if _secblk:
        canon = (canon + "\n" + _secblk).strip()
    # Hold the assembled head still for a few turns (cfg["canon_refresh_turns"], default off) so the
    # prompt cache can serve it. Frozen as ONE unit deliberately: `_refblk` above is picked from this
    # turn's tags and moves as often as canon does, so freezing canon alone would leave the reference
    # block to break the same prefix one line later — the exact mistake that made the 07-29 and 07-30
    # reorder attempts measure nothing. Which terms force a rebuild — and which deliberately do not,
    # `cross_ref` above all — is written down in canon_freeze_key(); read it before adding one.
    # Measured on ไปเรื่อยๆ T55-T103 (2026-07-30): turns that kept this head still billed ~$0.0043 of
    # narrator input, turns that broke it billed ~$0.0097, and 20 of 49 turns were breaking it.
    _wb_n = len((H.load_worldbook(db).get("entries") or []))
    canon = H.stable_head_block(db, "canon", canon, index.get("current_turn", 0), cfg,
                              key=H.canon_freeze_key(_state, _wb_n, bud, _secblk))
    # Narration-mode axis (composer toggle): advance-from-frame vs render-within-frame.
    # Only meaningful inside STORY_MODE; pre-game/OOC turns get no axis.
    mode_extra = ""
    nmode = cfg.get("narration_mode", "continue")
    if flags.get("game_started") and not briefing.get("is_ooc"):
        mode_extra = H.narration_mode_directive(nmode)
        if nmode == "reframe":
            # REFRAME renders ONLY the player's current frame (rewrite/expand within it, never advance).
            # The advancing story-so-far (sent as real user/assistant turns) plus recalled past turns create
            # an overwhelming "continue the story" momentum that buries the directive — verified live: with the
            # full real history the model ignored the frame entirely and just continued the prior scene.
            # The frame is self-contained, so drop those momentum sources; canon + POV + language still anchor
            # detail and continuity. This momentum-suppression — not the prompt wording — is the load-bearing fix.
            # The story digest is dropped for the same reason: it is a chronological "and then, and then"
            # spine, i.e. exactly the advance-momentum this mode exists to suppress.
            narr_msgs, recalled, digest = [], "", ""
    return briefing, narr_msgs, recalled, tracker, canon, pc_name, mode_extra, digest, pc_profile


# ─── One turn at a time, per campaign ────────────────────────────────────────
# Nothing used to stop a second /api/send from starting while the first was still running. The
# client's own `busy` flag is not that guard: reloading the page clears it, and on 2026-08-07 a
# stalled provider had a player resend five times — five full Auditor calls billed for ONE turn,
# five snapshots written over each other, and five racing writers for the same state. So the guard
# belongs on the server, before any of that work begins.
#
# The TTL is a deadlock net, not the mechanism: the claim is released in a finally when the stream
# ends, but a caller that never reads the body never runs the generator at all (see the /api/send
# streaming lesson), and a claim nobody can release would lock the campaign out for good. 300s sits
# far above the worst real turn ever logged (173s, itself the pathological one this round fixes).
_turn_inflight      = {}                    # campaign key -> {"since": float, "token": str}
_turn_inflight_lock = threading.Lock()
TURN_INFLIGHT_TTL   = 300

def _claim_turn(key: str):
    """Claim the turn slot for one campaign. Returns (token, None) on success, or (None, holder)
    when a turn is already running — the holder dict carries `since` so the caller can say how long."""
    now = time.time()
    with _turn_inflight_lock:
        cur = _turn_inflight.get(key)
        if cur and (now - cur["since"]) < TURN_INFLIGHT_TTL:
            return None, dict(cur)
        token = uuid.uuid4().hex
        _turn_inflight[key] = {"since": now, "token": token}
        return token, None

def _release_turn(key: str, token: str) -> None:
    """Release a claim — only if it is still ours. After a TTL expiry someone else may hold the slot,
    and the late finisher must not free a turn that is currently running."""
    with _turn_inflight_lock:
        cur = _turn_inflight.get(key)
        if cur and cur.get("token") == token:
            _turn_inflight.pop(key, None)

@H.app.errorhandler(H.AuthorTurnInFlight)
def _author_turn_in_flight(_e):
    """An author edit arrived while a turn runs on this campaign — same answer /api/send gives."""
    return jsonify({"ok": False, "error_code": "turn_in_flight",
                    "error": "a turn is running for this campaign — try again when it finishes"}), 409

@H.app.teardown_request
def _release_unhandled_turn_claim(exc):
    """Free a claim whose stream never got built — i.e. the setup between claiming and returning the
    Response raised. Once the Response IS handed back, ownership moves to the generator's finally and
    this must keep its hands off: teardown fires when the request context ends, which for a streamed
    response is long BEFORE the turn is done."""
    claim = getattr(g, "_turn_claim", None)
    if claim and not getattr(g, "_turn_claim_streaming", False):
        _release_turn(claim[0], claim[1])
