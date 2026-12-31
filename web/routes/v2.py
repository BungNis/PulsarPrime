"""Routes: /api/v2/*

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import Response
from flask import jsonify
from flask import request
import time
from web.engine.clock import absolute_minutes
from web.engine.clock import clock_advance
from web.engine._host import H

# ── moved code ──
@H.app.route("/api/v2/death_choice", methods=["POST"])
def api_v2_death_choice():
    """3.7.2 · the answer to "อยากมีชีวิตอยู่ต่อไหม?" — writes the collapse as THIS turn, then leaves the
    automatic next turn for /api/v2/continue. A turn that is not the one waiting → 409 (double/stale click)."""
    from web.v2 import death as _death
    b = request.get_json(force=True, silent=True) or {}
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "not a v2 save"}), 400
    p = _death.pending(db)
    try:
        asked = int(b.get("turn"))
    except (TypeError, ValueError):
        asked = None
    if not p or p.get("stage") != "ask" or asked != int(p["turn"]):
        return jsonify({"ok": False, "error_code": "death_turn_mismatch", "pending": bool(p)}), 409
    choice = b.get("choice")
    if choice not in ("live", "die"):
        return jsonify({"ok": False, "error": "choice must be live|die"}), 400

    def gen(host):
        text, shown = "", False
        for d in host.narrate_stream(p["narr_msgs"], p["turn"]):
            if d.lstrip().startswith("[Error:"):
                continue
            text += d
            shown = True
            yield {"type": "narrator_chunk", "text": d}
        if not text.strip():
            yield {"type": "narrator_chunk", "text": "⚠️ ผู้เล่าไม่ตอบ — ลองกดตอบใหม่อีกครั้ง"}
            yield {"type": "done", "stats": host.stats(), "retry": True}
            return
        ao = dict(p["auditor_out"])
        ao["v2"] = dict(ao.get("v2") or {}, death={"reason": p["reason"], "choice": choice})
        host.log_turn(p["turn"], p["player_input"], ao, text, H.load_index(db))
        _death.set_pending(db, {**p, "stage": "auto", "auto": "wake" if choice == "live" else "death", "narr_msgs": None})
        host.record({"tag": "v2_death_choice", "turn": p["turn"], "choice": choice})
        if choice == "live":                                 # 10-18 SNEAK · a faint is a sleep too (เจ้านาย ④: รวมหมด)
            from web.v2 import turn as _v2turn
            from web.v2.scene import Save as _Save
            sp = _v2turn.sneak_prompt(host, _Save(db), absolute_minutes(H.load_index(db)), int(p["turn"]), "faint")
            if sp:
                yield sp                                     # the screen asks first; the wake turn comes after the answer
        yield {"type": "done", "stats": host.stats(), "auto_next": True}
    return H.v2_stream(db, cfg, time.perf_counter(), gen)


@H.app.route("/api/v2/sneak_held", methods=["GET"])
def api_v2_sneak_held():
    """10-19 SNEAKOUT SO3 · {held: {pc, npc} | null} — the held sleep's note over the play input (read-only)."""
    from web.v2 import sneak as _sneak
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": True, "held": None})
    return jsonify({"ok": True, "held": _sneak.held(db)})


@H.app.route("/api/v2/modes", methods=["GET"])
def api_v2_modes():
    """10-19 CUTAWAY CV8/CV10 · the play screen's strip over the input + its / menu (read-only):
    {modes: [{id: cutaway|held|asleep|intimate|dying, …}], commands: [{id, icon, words, pick}], people: [{id, name, place}],
    people_why: ""|nobody|with_you|not_ready (CUTPEND · why the list is empty)}"""
    from web.v2 import cutaway as _cut
    from web.v2.scene import Save
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": True, "modes": [], "commands": [], "people": [], "people_why": ""})
    modes = _cut.modes(db)
    try:
        from web.v2 import death as _death
        if (_death.pending(db) or {}).get("stage"):
            modes.append({"id": "dying"})
    except Exception:
        pass
    on = any(m["id"] == "cutaway" for m in modes)
    save = Save(db)
    cmds = _cut.commands("cutaway" if on else "")
    voice_style = None
    try:                                       # VOXSTYLE 11-09 · Thai + mature only; the command hides elsewhere
        from web.v2 import vox as _vox, intim as _intim
        if _intim.mature(save) and _vox.thai(save):
            voice_style = {"id": _vox.style_of(save), "options": _vox.styles()}
    except Exception:
        voice_style = None
    if voice_style is None:
        cmds = [c for c in cmds if c.get("id") != "voice_style"]
    return jsonify({"ok": True, "modes": modes, "commands": cmds, "voice_style": voice_style,
                    "people": _cut.pickable(save), "people_why": _cut.why_empty(save)})


@H.app.route("/api/v2/voice_style", methods=["POST"])
def api_v2_voice_style():
    """VOXSTYLE 11-09 · FB9 F4 · /สไตล์เสียง — set the moan style. Instant: no turn is played.
    {text: "<แกน>" | "<ชื่อ> <แกน>"} (what the player typed after the command) or {style, who?} → {ok, scope: story|person, style,
    who?, name?, options}. The whole story writes Meta.voice_style; a person writes their card's `moan_style` (overrides the
    story). Axes: ปกติ · เกินจริง · โดจิน (an old ikigoe reads as เกินจริง). Thai + mature only; anything else is refused."""
    from web.v2 import vox as _vox, intim as _intim
    from web.v2.scene import Save
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "not_v2"}), 400
    save = Save(db)
    if not (_intim.mature(save) and _vox.thai(save)):
        return jsonify({"ok": False, "error": "not_available"}), 400
    body = request.get_json(silent=True) or {}
    text = body.get("text")
    if text is None:
        text = ((str(body.get("who") or "").strip() + " ") if body.get("who") else "") + str(body.get("style") or "")
    r = _vox.apply_command(save, text)
    if not r.get("ok"):
        return jsonify(r), 400
    if r["scope"] == "story":
        H.save_campaign_meta(db, {"voice_style": r["style"]})
    return jsonify(r)


@H.app.route("/api/v2/sneak_choice", methods=["POST"])
def api_v2_sneak_choice():
    """10-18 SNEAK SN4 · the answer to "⚠️ ฉากลักหลับ": {turn, choice: skip|watch}. skip → nothing happened (no value
    moves, this sleep is not rolled again) · watch → the machine's next turn: the PC still asleep ("(หลับอยู่)", hidden
    like the death's auto line), the NPC comes in to them — the Narrator tells it from the sleeper's side and the PC
    stays asleep until the player's own line wakes them (SN5). A turn that is not the one waiting → 409."""
    from web.v2 import sneak as _sneak, turn as _v2turn
    from web.v2.scene import Save
    b = request.get_json(force=True, silent=True) or {}
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "not a v2 save"}), 400
    p = _sneak.pending(db)
    try:
        asked = int(b.get("turn"))
    except (TypeError, ValueError):
        asked = None
    if not p or p.get("stage") != "ask" or asked != int(p["turn"]):
        return jsonify({"ok": False, "error_code": "sneak_turn_mismatch", "pending": bool(p)}), 409
    choice = b.get("choice")
    if choice not in ("watch", "skip"):
        return jsonify({"ok": False, "error": "choice must be watch|skip"}), 400
    _sneak.clear_pending(db)
    tgt = p.get("target") or "pc"
    if tgt != "pc":                                       # WANT W5 · the one they came for sleeps beside the PC
        save = Save(db)
        now = absolute_minutes(H.load_index(db))
        e = _sneak.npc_open(save, p["npc"], tgt, now, int(p["turn"]), "pc_asleep")
        if choice == "skip":                              # it really happens — the PC just does not see it
            r = _sneak.apply_npc(save, e, now, save.seed(), int(p["turn"]), record=H.record_call_timing)
            return jsonify({"ok": True, "choice": "skip", "pc_woke": bool(r.get("pc_woke"))})
        from web.v2 import cutaway as _cut               # watch = the view cuts to the one doing it (CUTAWAY)
        _sneak.npc_mark(db, e["id"], watched=True)
        if save.where(p["npc"]) != save.where(tgt):
            save.set_where(p["npc"], save.where(tgt))
        _cut.start(db, p["npc"], int(p["turn"]), doing=f"ย่องเข้าหา{save.name(tgt)}ที่หลับอยู่")
        forced = [("sneak_npc", f"{save.name(p['npc'])}ย่องเข้าหา{save.name(tgt)}ที่หลับอยู่ข้าง{save.name('pc')} (ที่ยังหลับ ไม่รู้ตัว) "
                                f"และลงมือกับ{save.name(tgt)}ที่ยังหลับ (ป้าย sex who={p['npc']} with={tgt} consent=asleep)",
                   ("หลับ", save.name(p["npc"])))]

        def gen_npc(host):
            host.inject_events, host.inject_forced = [], forced
            host.auto_turn = "sneak"
            yield from _v2turn.run_turn(host, _sneak.AUTO_LINE)
        return H.v2_stream(db, cfg, time.perf_counter(), gen_npc)
    if choice == "skip":
        return jsonify({"ok": True, "choice": "skip"})
    _sneak.set_watching(db, True, npc=p["npc"], turn=int(p["turn"]))   # SN5 · asleep until woken · SNEAKOUT: or they leave
    save = Save(db)
    npc, pc = p["npc"], save.name("pc")
    if save.where(npc) != save.here():
        save.set_where(npc, save.here())                     # they came to where the PC sleeps
    forced = [("sneak", f"{save.name(npc)}เข้ามาหา{pc}ที่กำลังหลับอยู่ ด้วยความต้องการทางกาย และลงมือกับ{pc}ที่ยังหลับ "
                         f"(ป้าย sex consent=asleep · {pc}ไม่ตื่นในเทิร์นนี้)", ("หลับ", save.name(npc)))]
    if p.get("kind") == "morning":                       # FB8 Q9 · the skip stopped for this visit: dawn, the PC half-wakes to it
        forced = [("sneak", f"ใกล้รุ่งสาง {save.name(npc)}เข้ามาหา{pc}ที่ยังหลับอยู่ ด้วยความต้องการทางกาย และลงมือกับ{pc}ที่ยังหลับ "
                             f"— {pc}เริ่มรู้สึกตัวครึ่งหลับครึ่งตื่นขณะ{save.name(npc)}กำลังทำ (ป้าย sex consent=asleep · "
                             f"{pc}ยังไม่ตื่นเต็มที่ · ปฏิกิริยาของ{pc}เป็นของผู้เล่น)", ("หลับ", save.name(npc), "รู้สึกตัว"))]

    if p.get("kind") == "faint":                         # unconscious: asleep for the turn, and death's door is not asked again
        from web.v2 import store as _store, bodies as _bodies, brain as _brain
        st = _store.load(db, "actor", "pc")
        if st and not _brain.is_asleep(st.get("values")):
            _bodies.apply(db, st, _brain.table()["asleep"]["start_event"], save.seed())

    def gen(host):
        host.inject_events, host.inject_forced = [], forced
        host.no_death_check = p.get("kind") == "faint"
        host.auto_turn = "sneak"            # logged under v2.auto → the screen hides the machine's line
        yield from _v2turn.run_turn(host, _sneak.AUTO_LINE)
    return H.v2_stream(db, cfg, time.perf_counter(), gen)


@H.app.route("/api/v2/skip_choice", methods=["POST"])
def api_v2_skip_choice():
    """6C.3 · the answer to the pre-skip window: {turn, choice: {acts: [{id, share, skill|place|who}], stop}} runs the
    paused turn with the skip · {turn, cancel: true} drops it and hands the player's line back (nothing was written).
    A turn that is not the one waiting → 409 (a double/stale click)."""
    from web.v2 import skipper as _skip, death as _death, turn as _v2turn
    from web.v2.scene import Save
    b = request.get_json(force=True, silent=True) or {}
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "not a v2 save"}), 400
    p = _skip.pending(db)
    try:
        asked = int(b.get("turn"))
    except (TypeError, ValueError):
        asked = None
    if not p or asked != int(p["turn"]):
        return jsonify({"ok": False, "error_code": "skip_turn_mismatch", "pending": bool(p)}), 409
    if b.get("cancel"):
        _death.clear_pending(db)
        H.record_call_timing({"tag": "v2_skip_choice", "turn": p["turn"], "cancel": True})
        return jsonify({"ok": True, "cancelled": True, "text": p["player_input"]})
    choice = _skip.check_choice(Save(db), b.get("choice") or {}, p["window"])

    def gen(host):
        if not _skip.pending(db):            # a second click that got the claim after the first finished
            yield {"type": "done", "stats": host.stats(), "stale": True}
            return
        _death.clear_pending(db)
        host.record({"tag": "v2_skip_choice", "turn": p["turn"], "choice": choice})
        host.skip_choice = choice
        yield from _v2turn.run_turn(host, p["player_input"])
    return H.v2_stream(db, cfg, time.perf_counter(), gen)


@H.app.route("/api/v2/continue", methods=["POST"])
def api_v2_continue():
    """3.7.2 · the automatic turn after the answer: waking up (time lost · someone stopped the bleeding ·
    a scar) or the death (the story ends; undo = "ย้อนก่อนตาย")."""
    from web.v2 import death as _death, turn as _v2turn, bodies as _bodies, body as _body, store as _store
    from web.v2.scene import Save, write as _vw
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "not a v2 save"}), 400
    p = _death.pending(db)
    if not p or p.get("stage") != "auto":
        return jsonify({"ok": False, "error_code": "nothing_to_continue"}), 409
    from web.v2 import sneak as _sneak
    if (_sneak.pending(db) or {}).get("kind") == "faint":
        _sneak.clear_pending(db)                             # 10-18 SNEAK · waking up answers a faint's warning left open (= skip)
    save = Save(db)
    pc = save.name("pc")
    if p["auto"] == "wake":
        seed = save.seed()
        index = H.load_index(db)
        bd = _body.load(db, "pc")
        st = _bodies.load(db, "pc", "human", absolute_minutes(index))
        cost = _death.survival_cost(bd, seed, int(p["turn"]))
        _death.apply_survival(db, "pc", st, bd, cost, absolute_minutes(index))
        _store.save(db, st)
        clock_advance(index, hours=cost["hours"])
        H.save_json(db / "Index" / "Turn_Index.json", index)
        # Walk the lost hours NOW, then the rescuer's care lands on the result: 🩸 without it the PC lay
        # 2-3 days with no water and dehydration walked them straight back to the question (death_test C6).
        _bodies.walk_all(db, save.actors, ["pc"], absolute_minutes(index), seed)
        st = _store.load(db, "actor", "pc")
        _death.cared_for(st)
        _store.save(db, st)
        events = [{"label": "survived", "who": "pc",
                   "text": f"{pc}รอดมาได้ — หมดสติไปราว {cost['hours']} ชม. · มีคนห้ามเลือดและพันแผลให้แล้วแต่แผลยังไม่หาย · "
                           f"ได้แผลเป็นถาวร · ผู้ที่อาจเป็นคนช่วย (เลือกหนึ่ง): {', '.join(p.get('helpers') or [])}"}]
        forced = [("wake", f"{pc}ฟื้นขึ้นมาหลังหมดสติไปราว {cost['hours']} ชม.", ("ฟื้น", "ลืมตา", "รู้สึกตัว"))]
        text, after = _death.AUTO_WAKE, None
    else:
        events = [{"label": "died", "who": "pc", "text": f"{pc}ไม่ขอสู้ต่อ — ร่างกายหมดแรงและสิ้นใจ ({p.get('reason_th')})"}]
        forced = [("death", f"{pc}สิ้นใจ", ("สิ้นใจ", "ตาย", "ลมหายใจสุดท้าย"))]
        text = _death.AUTO_DEATH

        def after(host):
            _vw(db / "Turn" / "ended.json", {"turn": int(p["turn"]) + 1, "reason": p.get("reason")})
    _death.clear_pending(db)

    def gen(host):
        host.inject_events, host.inject_forced = events, forced
        host.no_death_check = p["auto"] == "death"
        host.auto_turn = p["auto"]          # logged under v2.auto → the screen hides this line (not the player's)
        yield from _v2turn.run_turn(host, text)
    return H.v2_stream(db, cfg, time.perf_counter(), gen, after=after)


@H.app.route("/api/v2/pc_body", methods=["GET"])
def api_v2_pc_body():
    """3.10 · the PC tab: wounds · lost parts · scars · bars · needs, already computed (web/v2/screen.py).
    Read-only — no clock is walked. ?view=player (default: hidden wounds only as "something is wrong in
    <region>") | author (everything)."""
    from web.v2 import screen as _screen, death as _death
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    view = "author" if request.args.get("view") == "author" else "player"
    out = _screen.pc_body(db, absolute_minutes(H.load_index(db)), view)
    p = _death.pending(db)
    out["pending_death"] = {"turn": p.get("turn"), "stage": p.get("stage"), "reason_th": p.get("reason_th")} if p else None
    from web.v2 import skipper as _skip
    sp = _skip.pending(db)
    out["pending_skip"] = {"turn": sp.get("turn"), "window": sp.get("window")} if sp else None
    from web.v2 import sneak as _sneak
    snp = _sneak.pending(db)                                 # 10-18 SNEAK · a reload asks the warning again
    out["pending_sneak"] = {"turn": snp.get("turn"), "name": snp.get("name"), "kind": snp.get("kind"),
                            "tname": snp.get("tname")} if snp else None
    out["ended"] = (db / "Turn" / "ended.json").exists()
    out["turn"] = H.load_index(db).get("current_turn", 0)
    return jsonify(out)


@H.app.route("/api/v2/npcs", methods=["GET"])
def api_v2_npcs():
    """5.9 · the 👥 tab: people by presence (talking · here · nearby · met). Read-only. ?view=player|author."""
    from web.v2 import people as _people
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    view = "author" if request.args.get("view") == "author" else "player"
    return jsonify(_people.people(db, absolute_minutes(H.load_index(db)), view))


@H.app.route("/api/v2/map", methods=["GET"])
def api_v2_map():
    """6A.6 · the 🌍 pane's map: the place tree + roads as the PC knows them (?view=author: all, hidden ways marked).
    Read-only — never walks a clock, never writes the fog."""
    from web.v2 import atlas as _atlas
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    view = "author" if request.args.get("view") == "author" else "player"
    # MAPGEN G4 item 6 · MAPSCALE M3: ?root=<id>&depth=N asks for one branch; ?full=1 forces the whole tree; with neither a big world
    # (> atlas.MAP_FULL_MAX places) answers with the default branch and a small one with everything, as before.
    dp = request.args.get("depth")
    return jsonify(_atlas.screen(db, absolute_minutes(H.load_index(db)), view, root=request.args.get("root") or None,
                                 depth=int(dp) if (dp or "").isdigit() else None, full=request.args.get("full") in ("1", "true")))


@H.app.route("/api/v2/cosmos/screen", methods=["GET"])
def api_v2_cosmos_screen():
    """MAPGEN G6 · the data one on-screen map layer draws (web/v2/cosmos/screen.py): ?layer=here|space|system|surface|town|dwelling &id=<place or system id>
    [&zoom=&cx=&cy= for space] [&lane=<soi key> for town] [&view=author]. Read-only and fog-aware: an unheard-of system has no name in any answer.
    A save without World/cosmos/rules.json answers {"ok": true, "cosmos": false} (the screen then draws the old place tree)."""
    from web.v2.cosmos import screen as _screen
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    view = "author" if request.args.get("view") == "author" else "player"
    def _f(k):
        try:
            return float(request.args.get(k)) if request.args.get(k) not in (None, "") else None
        except ValueError:
            return None
    return jsonify(_screen.answer(db, absolute_minutes(H.load_index(db)), request.args.get("layer") or "here", request.args.get("id") or None, view,
                                  _f("zoom") or 1.0, _f("cx"), _f("cy"), request.args.get("lane") or None))


@H.app.route("/api/v2/cosmos/raster", methods=["GET"])
def api_v2_cosmos_raster():
    """MAPGEN G6 · the planet's surface raster (PNG, the character's era style; labels are drawn on screen as SVG). ?id=<body place id>.
    Cached under <campaign>/Cache/cosmos/raster (deletable)."""
    from web.v2.cosmos import screen as _screen, world as _w
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db) or not _w.enabled(db):
        return jsonify({"ok": False, "error_code": "not_cosmos", "error": "no cosmos in this save"}), 404
    try:
        png = _screen.surface_png(db, request.args.get("id") or "")
    except _screen.NoLayer as e:
        return jsonify({"ok": False, "error_code": str(e)}), 404
    return Response(png, mimetype="image/png", headers={"Cache-Control": "private, max-age=600"})


@H.app.route("/api/v2/clock", methods=["GET"])
def api_v2_clock():
    """6B.6 · the clock on the top edge + the 🌍 pane's clock/plot tabs: time · the world's date · the table (only what
    the PC knows; ?view=author: all). Read-only — never walks a clock or a card."""
    from web.v2 import schedule as _sched
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    view = "author" if request.args.get("view") == "author" else "player"
    return jsonify(_sched.screen(db, absolute_minutes(H.load_index(db)), view))


@H.app.route("/api/v2/news", methods=["GET"])
def api_v2_news():
    """LIVINGWORLD W3 · the world's headlines the PC has received (web/v2/media.py): {"items": [{id, day, words, headline, seen}], "unseen": n},
    newest first. Read-only."""
    from web.v2 import media as _media
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    from web.v2 import chronicle as _chron                  # 12-29 · the dated news a skip brought: it left the story's card, it lives here
    got = _media.listing(db, absolute_minutes(H.load_index(db)))
    return jsonify({**got, "items": sorted(got["items"] + _chron.headlines(db), key=lambda i: -int(i["day"]))})


@H.app.route("/api/v2/news/seen", methods=["POST"])
def api_v2_news_seen():
    """LIVINGWORLD W3 · the player looked at these headlines: body {"ids": [...]} → {"ok": true, "marked": n, "unseen": n}. The flag sits in
    Turn/news.json (snapshot state: see media.seen)."""
    from web.v2 import media as _media
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    ids = (request.get_json(silent=True) or {}).get("ids")
    if not isinstance(ids, list):
        return jsonify({"ok": False, "error_code": "bad_ids", "error": "ids must be a list"}), 400
    with H.campaign_lock(db):
        n = _media.seen(db, [str(i) for i in ids])
    return jsonify({"ok": True, "marked": n, "unseen": _media.listing(db, absolute_minutes(H.load_index(db)))["unseen"]})


_WL_JOBS = {}                                              # str(db) → {"state": running|done|failed, "why"} (this process only; the draft is on disk)


@H.app.route("/api/v2/worldline", methods=["GET"])
def api_v2_worldline():
    """WORLDLINE 12-29 · for the author's screen, never the player's: {"has", "job", "draft": card, "rows": [event], "true": [fact], "forces"}."""
    from web.v2 import worldline as _wl, worldline_src as _src, storydate as _sd
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    doc, dr = _wl.load(db), _src.draft(db)
    of = _src.offer(db)
    return jsonify({"ok": True, "has": bool(doc), "day1": {"iso": _sd.known(db), "text": _sd.words(db), "fixed": _sd.begun(db)} if dr else None, "asleep": bool(doc and doc.get("asleep")), "job": _WL_JOBS.get(str(db)), "offer": of if of and not of.get("off") and not doc and not dr else None, "draft": dict(_src.summary(dr), key=dr.get("key")) if dr else None,
                    "until": doc.get("until") if doc else "", "forces": doc["forces"] if doc else [], "true": doc["standing"] if doc else [],
                    "rows": [{k: e.get(k) for k in ("id", "what", "near", "status", "result", "why", "unread", "src")} | {"when": _wl.when_words(e)} for e in doc["events"]] if doc else []})


@H.app.route("/api/v2/worldline/build", methods=["POST"])
def api_v2_worldline_build():
    """Look the real events up (web/v2/worldline_src.gather) in the background → a draft the author looks at. body {"focus", "years": 1-6, "year": the story's year when the card asked for it}.
    WLDATE 12-30 · a story without a calendar gets the real one here, by itself (web/v2/storydate.py); state "need_year" = nobody ever said when it is."""
    import threading, time
    from web.v2 import worldline as _wl, worldline_src as _src, chronicle as _chron, storydate as _sd
    b = request.get_json(silent=True) or {}
    if not isinstance(b, dict):
        return jsonify({"ok": False, "error_code": "bad_body"}), 400
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    said = _sd.common(b["year"]) if b.get("year") is not None else None
    if b.get("year") is not None and said is None:
        return jsonify({"ok": False, "error_code": "bad_year", "error": "ปีนี้ใช้ไม่ได้ ใส่เป็นตัวเลข เช่น 1900 หรือ 2443"}), 400
    key = str(db)
    years = min(6, max(1, b["years"])) if type(b.get("years")) is int else 3
    host = H.V2Host(db, cfg)
    ask = getattr(host, "worldline_llm", None) or host.worldline_ask
    mine = {"state": "running"}                            # this very dict is the job: once another stands in its place, it writes nothing
    with H.campaign_lock(db):
        if (_WL_JOBS.get(key) or {}).get("state") == "running":
            return jsonify({"ok": False, "error_code": "running"}), 409
        was = _WL_JOBS.get(key) or {}
        _WL_JOBS[key] = mine
        ticket = H.bg_ticket(db)

    def end(**st):
        with H.campaign_lock(db):
            if _WL_JOBS.get(key) is mine:
                _WL_JOBS[key] = st

    def job():
        nonlocal ticket
        try:
            focus = str(b.get("focus") or (_src.offer(db) or {}).get("focus") or "")[:600]
            if not _sd.known(db):
                at = {"year": said, "month": was.get("month"), "day": was.get("day")} if said else _sd.find(db, ask, focus)
                if not at.get("year"):
                    end(**dict(at, state="need_year"))      # a day the author did give is kept for when the year comes
                    return

                def put():                                  # under the campaign's lock: no "no" and no restore lands in between
                    if _WL_JOBS.get(key) is not mine:
                        return None
                    return _sd.lay(db, **at), H.bg_ticket(db)
                for n in range(6):                         # a turn or another save of the author's is being written: wait for it
                    try:
                        laid = H.bg_write_guard(db, ticket, put)
                        break
                    except H.AuthorTurnInFlight:
                        if n == 5:
                            end(state="failed", why="เกมกำลังบันทึกเรื่องอื่นอยู่ ลองใหม่อีกครั้ง")
                            return
                        time.sleep(2)
                if laid is None:                            # turned down (this end says nothing then), or the save was taken back
                    end(state="failed", why="เซฟถูกย้อนระหว่างค้น ลองใหม่อีกครั้ง")
                    return
                if not laid[0]:
                    end(state="failed", why="ตั้งวันที่จริงลงปฏิทินของเรื่องนี้ไม่ได้")
                    return
                ticket = laid[1]
            start = _chron.date_of(db, absolute_minutes(H.load_index(db)) // 1440)
            if not start:
                end(state="failed", why="ปฏิทินของเรื่องนี้เทียบกับวันที่จริงไม่ได้")
                return
            got = _src.gather(db, ask, start, f"{int(start[:4]) + years}-12-31", focus=focus)
            if not got["doc"]["events"]:
                end(state="failed", why="ไม่พบหน้าเว็บที่บอกเหตุการณ์ของช่วงนี้")
                return
            kept = H.bg_write_guard(db, ticket, lambda: _WL_JOBS.get(key) is mine and (_src.put_draft(db, dict(got, start=start)) or True))       # a restore since: the draft is of another clock
            end(**({"state": "done"} if kept else {"state": "failed", "why": "เซฟถูกย้อนระหว่างค้น ลองใหม่อีกครั้ง"}))
        except Exception as e:                             # noqa: BLE001 — told on the screen, nothing half-written
            end(state="failed", why=f"{type(e).__name__}: {e}"[:200])
    threading.Thread(target=job, daemon=True, name="v2-worldline-src").start()
    return jsonify({"ok": True, "years": years})


@H.app.route("/api/v2/worldline/act", methods=["POST"])
def api_v2_worldline_act():
    """The author's word: {"act": "lay", "key": the draft's, "skip": [ids]} the draft becomes the file · "drop" the draft is thrown away · "no" the offer is turned down · "remove", "id" one event still to come ·
    "date", "key", "date": "1900-06-15" another first day → {"again": true} when what was found no longer covers it (the draft is gone: build again)."""
    from web.v2 import worldline as _wl, worldline_src as _src, storydate as _sd
    b = request.get_json(silent=True) or {}
    if not isinstance(b, dict):
        return jsonify({"ok": False, "error_code": "bad_body"}), 400
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    with H.campaign_lock(db), _wl._LOCK:
        if b.get("act") in ("lay", "drop", "date"):
            dr = _src.draft(db)
            if not dr:
                return jsonify({"ok": False, "error_code": "no_draft"}), 404
            if b.get("key") != dr.get("key"):
                return jsonify({"ok": False, "error_code": "other_draft", "error": "ร่างนี้ไม่ใช่ฉบับที่เปิดดูอยู่"}), 409
            if b["act"] == "date":
                if _sd.begun(db):
                    return jsonify({"ok": False, "error_code": "begun", "error": "เริ่มเล่นแล้ว เปลี่ยนวันเริ่มจากตรงนี้ไม่ได้"}), 409
                try:
                    new = _sd.change(db, b.get("date"))
                except H.AuthorTurnInFlight:
                    return jsonify({"ok": False, "error_code": "turn", "error": "เทิร์นกำลังเดินอยู่ รอให้จบก่อน"}), 409
                if not new:
                    return jsonify({"ok": False, "error_code": "bad_date", "error": "วันที่นี้ใช้ไม่ได้"}), 400
                was = str(dr.get("start") or "")
                again = not was or new[:4] != was[:4] or new < was
                if again:
                    db.joinpath(*_src.DRAFT).unlink(missing_ok=True)
                return jsonify({"ok": True, "again": again})
            if b["act"] == "lay":
                _src.lay(db, dr, skip=[str(i) for i in b.get("skip") or []] if isinstance(b.get("skip"), list) else [], now_min=absolute_minutes(H.load_index(db)))
            db.joinpath(*_src.DRAFT).unlink(missing_ok=True)
            _WL_JOBS.pop(str(db), None)
            _src.put_offer(db, {"off": True})
            return jsonify({"ok": True})
        if b.get("act") == "no":
            _WL_JOBS.pop(str(db), None)
            _src.put_offer(db, {"off": True})
            return jsonify({"ok": True})
        doc = _wl.load(db)
        e = _wl._by(doc["events"], b.get("id")) if doc else None
        if b.get("act") != "remove" or not e or e.get("status") not in _wl.OPEN:
            return jsonify({"ok": False, "error_code": "bad_act"}), 400
        doc["events"].remove(e)
        for x in doc["events"]:
            x["after"] = [i for i in x.get("after") or [] if i != e["id"]]
        _wl.put(db, doc)
    return jsonify({"ok": True})


@H.app.route("/api/v2/quests", methods=["GET"])
def api_v2_quests():
    """QUEST Q2 · the job cards: {"campaign", "offers": [card], "active": [card], "unseen"} (web/v2/quest.py listing). Read-only."""
    from web.v2 import quest as _quest
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    from web.v2 import chronicle as _chron                  # CHRONICLE 12-29 · the undertakings stand under the jobs
    now = absolute_minutes(H.load_index(db))
    return jsonify({**_quest.listing(db, now), "chronicle": _chron.listing(db, now)})


@H.app.route("/api/v2/quests/act", methods=["POST"])
def api_v2_quests_act():
    """QUEST Q2 · the player's answer on a card: {"campaign", "id", "act": accept|decline|seen}. `campaign` = the one the card came from;
    another one open now = refused. Holds the turn slot, so it can never land inside a running turn (whose rollback would lose it)."""
    from web.v2 import quest as _quest
    from web.v2.scene import Save as _Save
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    b = request.get_json(silent=True) or {}
    if str(b.get("campaign") or "") != db.name:
        return jsonify({"ok": False, "error_code": "wrong_campaign", "error": "the card belongs to another campaign"}), 409
    what = b.get("act")
    if what not in ("accept", "decline", "seen") or not b.get("id"):
        return jsonify({"ok": False, "error_code": "bad_act", "error": "id and act (accept|decline|seen) are required"}), 400
    key, _held = H._claim_turn(str(db))
    if key is None:
        return jsonify({"ok": False, "error_code": "turn_in_flight", "error": "a play turn is running"}), 409
    try:
        with H.campaign_lock(db):
            index = H.load_index(db)
            now = absolute_minutes(index)
            r = _quest.act(db, str(b["id"]), what, now_min=now, seed=_Save(db).seed(), turn=int(index.get("current_turn", 0) or 0), by="button")
            out = _quest.listing(db, now)
    finally:
        H._release_turn(str(db), key)
    if not r["ok"]:
        return jsonify({**out, "ok": False, "error_code": r["why"], "error": r["why"]}), 409
    return jsonify(out)


@H.app.route("/api/v2/rail", methods=["GET"])
def api_v2_rail():
    """7-a · the marks on the three right-edge buttons — the people count and THE one rule for the orange "!"
    (web/v2/rail.py). ?news_seen=<turn>: the newest time-skip news this viewer has looked at (the screen keeps it).
    Read-only."""
    from web.v2 import rail as _rail
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    ns = request.args.get("news_seen")
    return jsonify(_rail.rail(db, absolute_minutes(H.load_index(db)), int(ns) if (ns or "").lstrip("-").isdigit() else None))


@H.app.route("/api/v2/rules", methods=["GET", "POST"])
def api_v2_rules():
    """6D.1 · the world's rule book. GET: the kinds the machine knows · every rule a world/author/play set with its
    source · the rules born in play (for the author to review) · warnings. POST {kind, key, value} (value null = drop):
    the AUTHOR sets/changes/drops one rule through author_write (survives undo/reset · counts from the next turn · 4.4)."""
    from web.v2 import rulebook as _rb
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    if request.method == "GET":
        return jsonify({"ok": True, "kinds": _rb.kinds(), "sources": _rb.sources(db), "born": _rb.born_during_play(db),
                        "warnings": _rb.check(db)})
    b = request.get_json(force=True, silent=True) or {}
    kind, key = str(b.get("kind") or ""), str(b.get("key") or "")
    if kind not in _rb.kinds() or not key or any(not p for p in key.split(".")):
        return jsonify({"ok": False, "error": "kind (a known rule kind) and key (dotted) are required"}), 400
    try:
        H.author_write(db, lambda root: _rb.lock(root, kind, key, b.get("value"), by="author"), op=f"rules.{kind}")
    except H.AuthorTurnInFlight:
        return jsonify({"ok": False, "error_code": "turn_in_flight", "error": "a play turn is running"}), 409
    except _rb.RuleError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    return jsonify({"ok": True, "kind": kind, "key": key, "source": _rb.source_of(db, kind, key)})


@H.app.route("/api/v2/realm", methods=["GET"])
def api_v2_realm():
    """6D · factions (standing · bounty · values) and towns (people · how they read) — words for the player, numbers for
    the author (?view=author). Read-only: never walks the realm."""
    from web.v2.scene import Save as _Save
    from web.v2 import factions as _F, realm as _RM, population as _POP, atlas as _atlas
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    author = request.args.get("view") == "author"
    s = _Save(db)
    facs = [{"id": f, "name": c.get("name", f), "kind": c.get("kind", ""), "standing": _F.rep_word(db, f),
             **({"rep": float(_F.rep(db, f)), "bounty": _F.bounty(db, f)} if author else {}),
             "values": _RM.words(s, "faction", f, exact=author)} for f, c in _F.all_(db).items()]
    towns = [{"id": p, "name": s.place_name(p), "words": _POP.words(s, p, _RM.bands(s, "place", p)),
              **({"people": _POP.total(_POP.load(db, p)), "values": _RM.words(s, "place", p, exact=True),
                  "balance": _POP.balance(db, _POP.load(db, p))} if author else {})}
             for p in _POP.settlements(s) if author or _atlas.pc_knows_place(s, p)]
    return jsonify({"ok": True, "factions": facs, "towns": towns})


@H.app.route("/api/v2/npc", methods=["GET"])
def api_v2_npc():
    """5.9 · one person's file (two views — only what the PC knows / everything). Read-only."""
    from web.v2 import people as _people
    cfg = H.load_cfg(); db = H.get_db(cfg)
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    view = "author" if request.args.get("view") == "author" else "player"
    out = _people.person(db, absolute_minutes(H.load_index(db)), str(request.args.get("id") or ""), view)
    return jsonify(out), (200 if out.get("ok") else 404)


@H.app.route("/api/v2/npc_mark", methods=["POST"])
def api_v2_npc_mark():
    """AFFAIR 12-30 · the heart on a person: {id, on} → {ok, on}. The player's own setting, not story (an undo leaves it)."""
    from web.v2 import affair as _af
    from web.v2.scene import Save
    db = H.get_db(H.load_cfg())
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    b = request.get_json(force=True, silent=True) or {}
    b = b if isinstance(b, dict) else {}
    save, aid = Save(db), str(b.get("id") or "")
    if not isinstance(b.get("on"), bool) or aid not in save.actors:
        return jsonify({"ok": False, "error": "id, on: true|false"}), 400
    on = _af.set_mark(save, aid, b["on"], absolute_minutes(H.load_index(db)))
    return jsonify({"ok": on == b["on"], "on": on}), (200 if on == b["on"] else 400)


@H.app.route("/api/v2/affair_let", methods=["POST"])
def api_v2_affair_let():
    """AFFAIR 12-30 · "let it be" on a chip: {id} → {ok}."""
    from web.v2 import affair as _af
    db = H.get_db(H.load_cfg())
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    b = request.get_json(force=True, silent=True)
    return jsonify({"ok": _af.let(db, str((b if isinstance(b, dict) else {}).get("id") or ""))})


@H.app.route("/api/v2/unreadable", methods=["GET"])
def api_v2_unreadable():
    """FB9 F2 · every mark/unlock/outfit condition and card word of ONE campaign that the machine cannot read, each with the
    proposed fix (or none). `?campaign=` is ALWAYS explicit. Read-only. ?who= narrows to one person."""
    from web.v2 import readcheck as _rck
    db = H._campaign_path(request.args.get("campaign", ""))
    if db is None or not db.is_dir() or not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "campaign_needed", "error": "name the campaign (?campaign=)"}), 400
    who = str(request.args.get("who") or "")
    rows = [f for f in _rck.scan(db) if not who or f["who"] == who]
    for f in rows:
        f["proposal"] = _rck.proposed(f)
    return jsonify({"ok": True, "campaign": db.name, "count": len(rows), "items": rows})


@H.app.route("/api/v2/unreadable/fix", methods=["POST"])
def api_v2_unreadable_fix():
    """FB9 F2 · "ซ่อมให้" — without `confirm: true` only shows the proposal; with it, saves it (through the Wingman's own door:
    log row · read-back · undo). {campaign, id, confirm}. Never runs by itself."""
    from web.v2 import readcheck as _rck
    b = request.get_json(silent=True) or {}
    db = H._campaign_path(str(b.get("campaign") or ""))
    if db is None or not db.is_dir() or not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "campaign_needed", "error": "name the campaign (campaign)"}), 400
    hit = next((f for f in _rck.scan(db) if f["id"] == str(b.get("id") or "")), None)
    if hit is None:
        return jsonify({"ok": False, "error_code": "not_broken", "error": "ไม่เสียแล้ว"}), 404
    prop = _rck.proposed(hit)
    if b.get("confirm") is not True:
        return jsonify({"ok": True, "confirmed": False, "id": hit["id"], "fix": hit["fix"], "proposal": prop})
    if hit["fix"] is None:
        return jsonify({"ok": False, "error_code": "no_fix", "error": prop}), 409
    try:
        res = _rck.apply_fix(db, hit)
    except H.AuthorTurnInFlight:
        return jsonify({"ok": False, "error_code": "turn_in_flight", "error": "กำลังเล่นเทิร์นอยู่ ลองใหม่"}), 409
    return jsonify(dict(res, confirmed=True, id=hit["id"])), (200 if res.get("ok") else 500)


@H.app.route("/api/v2/inner_voice", methods=["GET"])
def api_v2_inner_voice_get():
    db = H.get_db(H.load_cfg())
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    return jsonify({"ok": True, "inner_voice": H.load_campaign_meta(db).get("inner_voice") is True})


@H.app.route("/api/v2/inner_voice", methods=["POST"])
@H.author_endpoint("meta.inner_voice")
def api_v2_inner_voice():
    """W12 (10-10 · เจ้านาย "ถ้าติ๊ก ต่อไปจะแสดงความคิดในใจตัวละครฝั่งตรงข้าม ยกเว้นผู้เล่น") · the per-story box: Meta.inner_voice.
    Read live by prompt/build.narrator_core (+ its turn directive) — the very next turn changes, no restart. On or off with
    the mature layer either way. The PC's head is never opened ([WALL] — not a setting)."""
    db = H.get_db(H.load_cfg())
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    b = request.get_json(force=True, silent=True) or {}
    if "inner_voice" not in b:
        return jsonify({"ok": False, "error": "nothing to set"}), 400
    H.save_campaign_meta(db, {"inner_voice": bool(b.get("inner_voice"))})
    return jsonify({"ok": True, "inner_voice": H.load_campaign_meta(db).get("inner_voice") is True})


@H.app.route("/api/v2/mature", methods=["POST"])
@H.author_endpoint("meta.mature")
def api_v2_mature():
    """W5 (10-10 · เจ้านาย "คนใช้ครั้งแรกเจอแบบนี้จะไม่รอ ควรเห็นใน UI") · the Wingman panel's mature row flips Meta.mature in
    one press, no confirm — the same field /ภาพรวม writes. The age wall (intim.adult) still guards every scene: not a setting."""
    db = H.get_db(H.load_cfg())
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error_code": "not_v2", "error": "not a v2 save"}), 400
    b = request.get_json(force=True, silent=True) or {}
    if not isinstance(b.get("mature"), bool):
        return jsonify({"ok": False, "error": "mature: true|false"}), 400
    H.save_campaign_meta(db, {"mature": b["mature"]})
    return jsonify({"ok": True, "mature": H.load_campaign_meta(db).get("mature") is True})


from web.v2.wingman.routes import bp as _wingman_v2_bp; H.app.register_blueprint(_wingman_v2_bp)   # 8A · /api/v2/wingman/*
