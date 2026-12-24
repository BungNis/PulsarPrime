"""Routes: drafts, NPC list, NPC sheet, secrets

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import jsonify
from flask import request
from pathlib import Path
import json
from web.engine.clock import absolute_minutes
from web.engine.encounter import ENC_COOLDOWN
from web.engine.storage import _swallow
from web.engine.storage import clamp
from web.engine.storage import save_text
from web.engine._host import H

# ── moved code ──
# ════════════════════════════════════════════════════════════════════════════
#  §29 · SETTING PAGES · NPC/PC CARDS · API KEYS
#       หน้าตั้งค่าแคมเปญ · การ์ดตัวละคร · คีย์ API · สลับโมเดล
# ════════════════════════════════════════════════════════════════════════════
@H.app.route("/api/campaigns/world-setting")
def api_world_setting():
    """The Edit → Manual → World hand-authored 'World Setting' draft, stored IN the campaign folder
    (PP_Page/world_setting.md) so it is remembered per-campaign and travels with the campaign files —
    open it anywhere and the same text is there. Kept separate from the engine's structured Worldbook;
    it only becomes canon when the author sends it through the World-mode Auditor."""
    db = H.get_db(H.load_cfg())
    f  = H._pp_page_dir(db) / "world_setting.md"
    try:    text = f.read_text(encoding="utf-8") if f.exists() else ""
    except Exception: text = ""
    return jsonify({"text": text})

@H.app.route("/api/campaigns/world-setting", methods=["POST"])
@H.author_endpoint("draft.world")
def api_world_setting_save():
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    save_text(H._pp_page_dir(db) / "world_setting.md", b.get("text", "") or "")
    return jsonify({"ok": True})

@H.app.route("/api/campaigns/character-setting")
def api_character_setting():
    """The Edit → Manual → Character hand-authored 'Character Setting' draft, stored IN the campaign
    folder (PP_Page/character_setting.md) — same pattern as the World Setting draft. It travels with
    the campaign and is kept separate from the engine's structured PC/cast; it only becomes canon when
    the author sends it through the Character-mode Auditor."""
    db = H.get_db(H.load_cfg())
    f  = H._pp_page_dir(db) / "character_setting.md"
    try:    text = f.read_text(encoding="utf-8") if f.exists() else ""
    except Exception: text = ""
    return jsonify({"text": text})

@H.app.route("/api/campaigns/character-setting", methods=["POST"])
@H.author_endpoint("draft.character")
def api_character_setting_save():
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    save_text(H._pp_page_dir(db) / "character_setting.md", b.get("text", "") or "")
    return jsonify({"ok": True})

@H.app.route("/api/recall-status")
def api_recall_status():
    """Read-only: is the recall lane actually carrying anything yet, and how far is the CROSSOVER?

    Answers without playing a turn, by sizing the live window the same way the real turn does
    (recency_budget_chars → the same walk over logged turns). Before the crossover the whole story
    is live and recall contributes nothing by design; after it, recall is what holds the past. That
    flip used to be invisible from inside the app — the audit that found it had to read campaigns
    off disk. `last_turn` replays the most recent line of recall telemetry for the same campaign."""
    cfg = H.load_cfg()
    db  = H.get_db(cfg)
    cfg = H.effective_cfg(cfg, db)
    pri, _ = H.get_model_info(cfg)
    snip   = int(cfg.get("recall_snippet_chars", 1200))
    budget = H.history_budget_chars(pri, cfg, H.context_demand(db), 3000)
    rb     = H.recency_budget_chars(budget, snip, cfg)
    turns  = H.all_logged_turns(db)
    live, total = [], 0
    for t in reversed(turns):
        cost = len(t.get("player_input", "") or "") + len(t.get("narrator_output", "") or "")
        if total + cost > rb and live:
            break
        live.append(t); total += cost
    out = H._live_window_stats(turns, live, total, rb, budget)
    out.update({"campaign": db.name, "recall_on": bool(cfg.get("recall", True)),
                "history_live_fill": float(cfg.get("history_live_fill", H.HISTORY_LIVE_FILL_DEFAULT)),
                "recall_ceiling_chars": H.recall_ceiling_chars(snip, cfg),
                "recall_budget": max(0, budget - total)})
    last = None
    try:                                         # the newest telemetry line for THIS campaign
        if H.RECALL_TELEMETRY_PATH.exists():
            for line in H.RECALL_TELEMETRY_PATH.read_text(encoding="utf-8").splitlines()[-400:]:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("campaign") == db.name:
                    last = r
    except Exception as e:
        _swallow("recall.status_tail", e)
    out["last_turn"] = last
    return jsonify(out)

@H.app.route("/api/npcs")
def api_npcs():
    """Read-only view of the cast's ENGINE state. Two readers, two views.

    Its reason to exist is the agenda stack (2026-07-28): goal → plan(step) → todo now drive what
    an NPC does on its own, and until this endpoint there was no way to SEE any of it — the plans
    lived only inside prompts. A window on them has to come BEFORE letting NPCs act offscreen,
    or a character wandering off in a wrong direction is undebuggable.

    `view` (2026-07-29, for the Play cast drawer):
      author (default) — the cast as the AUTHOR knows them. Unchanged from before this parameter
        existed, so the Edit → Character roster keeps working untouched: the real name is returned
        even while name_known is false (the story still hides it — that flag rides alongside so the
        UI can mark it), and the private agenda + the interior relationship values come with it.
      player — the cast as the PLAYER has actually met them. This is not a CSS-level hiding: the
        spoilers never leave the server. An unknown name is replaced by the descriptor rather than
        merely flagged, and everything the character has not shown — goal, the private plan, what
        they are secretly working off, desire/fear/resentment, and the derived `compliance` (which
        names WHY they go along, the one thing the whole two-axis table exists to keep interior) —
        is simply not in the payload.

    What stays visible in BOTH views is what the player lived through: mood (outward demeanour),
    trust/affection (the bars a reader is entitled to), `stage` and `encounters` (things that
    happened, and the player was there), and a spoken refusal — `consent`/`boundaries` are words
    the character SAID out loud, so hiding them from the player would be hiding their own story.

    Never writes; the cast is edited through the Character tab and the Auditor, exactly as before."""
    _cfg = H.load_cfg()
    db  = H.get_db(_cfg)
    # Read once, outside the cast loop: `status_mode` decides whether the composite below is
    # meaningful, and asking per character would re-read the campaign's config on every row.
    _eff       = H.effective_cfg(_cfg, db)
    _status_on = H.status_mode(_eff)
    # The mature half of a card asks the SWITCH now, not `"fear" in rel`. That marker meant "this is
    # a mature campaign" only until 2026-07-31 made bonds universal; since then it has been true for
    # every cast, which is how a campaign with the layer off ended up showing the whole intimate
    # readout (เจ้านายรายงาน 2026-08-14). Both questions still have to be asked — the switch says
    # whether the layer runs, the record says whether this character has one — so they travel as two
    # names from here down instead of one overloaded one.
    _mature_on = H.mature_on(_eff)
    idx = H.load_index(db)
    turn = int(idx.get("current_turn", 0) or 0)
    author = (request.args.get("view", "author") or "author").strip().lower() != "player"
    # "In the scene" is a far tighter question than "in the prompt's working set": relevant_npcs
    # keeps a 12-turn window so the model does not forget someone who stepped out, but a drawer
    # that called all twelve "here" would be lying to the reader. Present = in_scene_now().
    cast = H._load_npcs(db)
    recent_ids = {n.get("npc_id") for n in H.relevant_npcs(cast, turn)}
    _now_min = absolute_minutes(idx)   # for "how long have they been gone"
    out = []
    for x in cast:
        if not isinstance(x, dict):
            continue
        plan = x.get("plan") or []
        step = max(0, min(int(x.get("plan_step", 0) or 0), len(plan) - 1)) if plan else 0
        rel  = x.get("relationship") or {}
        nid  = x.get("npc_id", "")
        seen = int(x.get("last_seen_turn", 0) or 0)
        known = bool(x.get("name_known"))
        row = {
            "npc_id":     nid,
            # Player view never receives a name the story has not told them — the descriptor is
            # what they would call this person ("the technician in the grey coat").
            "name":       x.get("name", "") if (author or known) else "",
            "name_known": known,
            "descriptor": x.get("descriptor", ""),
            "mood":       x.get("mood", ""),
            "relation":   rel.get("rel_type", "neutral"),
            "trust":      rel.get("trust", H.REL_NEUTRAL),
            "affection":  rel.get("affection", H.REL_NEUTRAL),
            "last_seen_turn": seen,
            "in_scene":   H.in_scene_now(x, turn),
            "recent":     nid in recent_ids,
        }
        # deadstate: ส่งขึ้นจอ **ก่อน** บล็อกนอกฉากข้างล่าง เพราะคนตายไม่ใช่ทั้ง "อยู่ตรงนี้" และ
        # "อยู่ที่อื่นกำลังทำอะไร" — จอต้องแยกสาขาที่สาม ไม่ใช่วาดการ์ดนอกฉากแบบจาง ๆ
        if H.is_dead_row(x):
            row["life"] = H.LIFE_DEAD
            if isinstance(x.get("life_turn"), int): row["life_turn"] = x["life_turn"]
            if str(x.get("life_note") or "").strip(): row["life_note"] = str(x["life_note"])[:200]
        elif isinstance(x.get("life_pending"), dict):
            row["life_pending"] = x["life_pending"]     # กล่องยืนยันของผู้เขียน
        # 🆕 "การ์ดใบนี้เพิ่งเกิดระหว่างเล่น" — อนุมานสด ไม่เก็บ (ท่าเดียวกับ `unmet` ข้างล่าง).
        # สองเงื่อนไข และทั้งคู่มีอยู่แล้ว ไม่ได้สร้างสัญญาณใหม่:
        #   · ไม่มี bio/build_status = ไม่มีใครเขียนเขาในแท็บตัวละคร ⇒ เกิดจากบท — ใบเดียวกับที่
        #     `known_cast_digest` ใช้แยก "คาสต์ที่ผู้เขียนสร้าง" ออกจากคนที่เรื่องพาเข้ามา
        #   · `born_turn` ยังอยู่ในหน้าต่าง ⇒ ป้ายหมดอายุเอง ไม่ต้องเก็บสถานะ "อ่านแล้ว" ที่ไหนเลย
        _bt = x.get("born_turn")
        if (isinstance(_bt, int) and not x.get("build_status") and not x.get("bio")
                and 0 <= turn - _bt <= H.CAST_FRESH_TURNS):
            row["fresh"] = True
        # ── the offscreen half of the drawer (เจ้านายเคาะ 2026-08-09) ─────────────────────────────
        # A character who is not here gets a different KIND of readout, not a dimmer copy of the
        # same one: bars describing a bond nobody is currently in are noise, and what a reader
        # actually wants to know about someone who walked out is what they are doing and how long
        # they have been gone. Sent only for them, so an in-scene cast pays nothing for it.
        if not row["in_scene"]:
            _away = H._away_minutes(x, _now_min)
            if _away is not None:
                row["away_minutes"] = _away
            # WHERE they went. The engine has held this since P5 (apply_npcs stamps it from the
            # second pass and deletes it the moment they walk back in, so it can never rot into a
            # contradiction with Geography) — and it had never been sent to anyone: measured
            # 2026-08-30 on the live save, `ไปๆ (copy)` held ห้องครัว / ห้องนักบิน / ชั้นกลาง ›
            # โถงทางเดิน for four characters while /api/npcs returned no such key and the drawer
            # had no row to draw it in. That is the "มีคนเขียน ไม่มีคนอ่าน" trace again, and the
            # reader saw it as the away pane telling them nothing about half the cast.
            #
            # Both views get it: the second pass is told to send `where` only when the turn SHOWED
            # where they went, so it is something that happened on screen — the two-view rule
            # guards the interior, and a place the story named is the opposite of interior.
            _wh = str(x.get("where") or "").strip()
            if _wh:
                row["where"] = _wh
            _td = [t for t in (x.get("todo") or []) if str(t).strip()]
            if _td:
                row["todo_now"] = str(_td[0])
            _dn = [t for t in (x.get("todo_done") or []) if str(t).strip()]
            if _dn:
                row["todo_done"] = [str(t) for t in _dn[-H.TODO_DONE_KEEP:]]
            # "We have never had this person in a room" is an ANSWER, and the drawer has to be able
            # to say it. Without this the card for an author-built character the story has not met
            # yet renders as a bare name — no place, no clock, no errand — which reads as a broken
            # panel rather than as an honest blank: measured 22 of the 32 offscreen cards on disk,
            # every one of them last_seen_turn 0. Derived, never stored: it is exactly the state
            # the two fields above are already missing for, and a third copy could only drift.
            # `not in row` rather than a falsy test: away_minutes 0 means "they just walked out",
            # which is knowledge, and the ordinary truthiness check would call it ignorance.
            if "away_minutes" not in row and not seen:
                row["unmet"] = True
        # The bond is the pair's own history — open threads are what the player is still owed.
        b = H.load_bond(db, nid) if nid else {}
        threads = [t for t in (b.get("open_threads") or []) if isinstance(t, str)]
        if threads:            row["threads"]    = threads[:4]
        if b.get("encounters"): row["encounters"] = int(b.get("encounters") or 0)
        # Mature layer, visible half: what was said and what has happened between them. Present
        # only for characters that HAVE the deep fields — i.e. only in a campaign that turned the
        # layer on. The keys simply do not exist otherwise, so nothing here costs a normal save.
        if "fear" in rel:
            # Bond-record fields, shown in EVERY campaign — the ladder's lower rungs are ordinary
            # romance (REL_STAGE_CAP_BASE caps it at จูบ without the switch, which is the gate that
            # belongs on it) and consent/boundaries are words the character said out loud.
            row["stage"] = rel.get("stage", H.REL_STAGES[0])
            if rel.get("consent"):    row["consent"]      = rel.get("consent")
            if rel.get("consent_note"): row["consent_note"] = rel.get("consent_note")
            if rel.get("boundaries"): row["boundaries"]   = list(rel.get("boundaries") or [])[:6]
            # The pair's ledger. Both views get it for the same reason `encounters` and `stage` are
            # in both: these are things that HAPPENED and the player was there. Sparse — a pair with
            # nothing counted adds no key, so an ordinary campaign pays nothing for this.
            # Mature-gated as of 2026-08-14: the counters keep counting either way (they feed VOX,
            # the ladder and the sensitivity multiplier) — it is the SHEET that stops showing them,
            # the same split statfilter drew: ยุบสมุดที่โชว์ ไม่ใช่สิ่งที่นับ.
            _acts = H.acts_of(rel) if _mature_on else {}
            if _acts:
                row["acts"] = {k: dict(v) for k, v in _acts.items() if isinstance(v, dict)}
            if _mature_on and rel.get("firsts"):
                row["firsts"] = dict(rel.get("firsts") or {})
        # The body (2026-07-29). Both views get it: what someone is wearing and how they are
        # standing is what the reader can SEE — the two-view rule guards the interior, and a
        # visible body is the opposite of interior. Their arousal rides along for the same reason
        # the fiction shows it: breath and colour are not secrets.
        # A stored `now` is not required — a BOND is. npc_now() reads an absent record as fully
        # dressed and neutral, which is not a guess: it is the same default the tracker bar relies
        # on when it omits `dr:` for a tidy character, and what the narration has always been told
        # to assume. Requiring the record instead of the default left the drawer blank for anyone
        # whose clothes had not yet moved — a character who has simply been standing there politely
        # for nine scenes read, on this panel, as having no body at all. Two seeders now make sure
        # the record exists (save_bond, and the mature switch); this makes the panel truthful even
        # for a save that predates both, without writing a byte to fix a display.
        # The marker is `fear in rel`, the SAME one the mature-visible block above uses, and not
        # `bool(load_bond(...))` — that returns a filled default for a character with no bond file
        # at all, so it is true for everyone and would have handed the whole cast a body.
        if ("fear" in rel) or (isinstance(x.get("now"), dict) and x.get("now")):
            nw = H.npc_now(x)
            body = {"dress": H.dress_state_of(nw), "outfit": nw["outfit"]}
            if nw.get("posture"):    body["posture"]    = nw["posture"]
            if nw.get("removed_at"): body["removed_at"] = nw["removed_at"]
            # Clothing and posture stay in every campaign — a visible body is not a mature field
            # (Auditor 48_npc_continuity says so in as many words). Arousal is: it rides here only
            # because breath and colour are not secrets, and that argument holds only where the
            # layer that produces it is running.
            if _mature_on and int(nw.get("arousal", 0) or 0): body["arousal"] = int(nw["arousal"])
            row["body"] = body
        if author:
            row.update({
                "goal":      x.get("goal", ""),
                "plan":      plan,
                "plan_meta": [H._plan_meta_at(x, i) for i in range(len(plan))],
                "plan_step": step,
                "blocked":   int(x.get("blocked_count", 0) or 0),
                "todo":      x.get("todo") or [],
                "todo_done": x.get("todo_done") or [],   # worked off offscreen, not yet told in a scene
            })
            # P2 · เคาน์ดาวน์ของขั้นที่กำลังเดิน — คำนวณสด ไม่เก็บ (ค่าที่อนุมานได้ห้ามเป็นเลขคู่ขนาน)
            # 🩸 บทเรียนที่เจอมาแล้วแปดครั้ง: กลไกครบแต่ไม่มีตัวป้อน = ผู้ใช้เห็นเป็น "ฟีเจอร์พัง"
            #    ⇒ ช่องนี้ต้องถูก *ส่ง* ไม่ใช่แค่ถูกคำนวณได้
            if plan:
                row["plan_spent"] = max(0, _now_min - int(x.get("plan_step_clock", _now_min) or _now_min))
            # ร่องรอยของอาร์คที่จบไปแล้ว (R1) — ลิ้นชักเคยแสดงแผนที่เดินจนจบเป็น "ว่าง" เฉย ๆ
            _pdone = [d for d in (x.get("plan_done") or []) if isinstance(d, dict)]
            if _pdone:
                row["plan_done"] = _pdone[-H.PLAN_DONE_KEEP:]
            # ⏱️ 2026-09-04-drawer · เคาน์ดาวน์ของ **ลู่งาน** — ลู่เดียวในเครื่องที่มีนาฬิกาเดินจริง
            #    (`tick_todo_clock` หักนาทีให้ทุกเทิร์น) แต่ไม่เคยมีตัวเลขไหนออกจากเซิร์ฟเวอร์เลย
            #    จอเคยได้แค่ *ชื่องาน* (`todo`/`todo_now`) ⇒ ผู้อ่านเห็นว่าเขาทำอะไรอยู่ แต่ไม่มีทาง
            #    รู้ว่าอีกนานไหม ซึ่งเป็นครึ่งเดียวของคำถามที่เจ้านายถามว่า "นับถอยหลังอะไรอยู่บ้าง"
            # 🔑 คำนวณสดจากตัวอ่านของลู่นั้นเอง (`_todo_meta_at` + `_todo_cost`) ไม่เก็บเลขใหม่
            #    และไม่ตีความเอง — ราคาเดียวกับที่ `tick_todo_clock` ใช้หัก จึงเถียงกันไม่ได้
            # 🔒 เงียบเมื่อไม่มีงาน: การ์ดที่ไม่มี `todo` ไม่มีคีย์นี้เลยสักไบต์
            _todo_list = x.get("todo") or []
            if _todo_list:
                _flat = max(1, int(_eff.get("npc_todo_min", 120) or 120))
                _tm = []
                for _t in _todo_list[:H.TODO_PROMPT_MAX]:
                    _m = H._todo_meta_at(x, _t)
                    _tm.append({"text":  str(_t),
                                "state": str(_m.get("state") or "doing"),
                                "spent": max(0, int(_m.get("clock") or 0)),
                                "total": H._todo_cost(_m, _flat),
                                # รูปเดียวกับ `waits_for` ของชั้นแผน — ประตูเดียวกัน ไอคอนเดียวกัน
                                "blocked_by": str(_m.get("blocked_by") or "")})
                if _tm:
                    row["todo_meta"] = _tm
            # The interior of the relationship. `compliance` is derived on the spot, never stored
            # and never asked of the model (compliance_of) — the same rule the tracker bar follows.
            if "fear" in rel:
                row["hidden"] = {
                    "desire":     int(rel.get("desire", 0) or 0),
                    "fear":       int(rel.get("fear", 0) or 0),
                    "resentment": int(rel.get("resentment", 0) or 0),
                    "compliance": H.compliance_of(rel),
                }
                # The composite state, and ONLY the composite — one short string, usually empty.
                # The full band list stays on the sheet: this payload is rebuilt for the entire
                # cast on every settled turn, and the drawer is a list of people, not a readout.
                # The composite earns the exception because it is the one line that says what kind
                # of thing this bond currently IS, which is what a reader scans the list for.
                # The composite speaks for `submission` and `mindbreak` among others, so with the
                # mature layer off it would be the one line that still reports axes the campaign
                # is no longer running.
                _cmb = H.status_combo(rel)[0] if (_status_on and _mature_on) else ""
                if _cmb:
                    row["hidden"]["combo"] = _cmb
        out.append(row)
    # Most recently active first — the cast the reader is actually with floats to the top.
    out.sort(key=lambda n: -n["last_seen_turn"])
    # 🎲 คูลดาวน์การพบโดยบังเอิญ — **ตัวเดียวในเครื่องที่นับเป็นเทิร์น ไม่ใช่เวลาในเกม**
    #    (`ENC_COOLDOWN = 3`, encounter.py:9) และเป็นแบบนั้นโดยตั้งใจ: มันคุมความถี่ของ *ลูกเต๋า*
    #    ไม่ใช่ของ *เรื่อง* ⇒ ตอนวาด ต้องมีคำว่า "เทิร์น" ติดอยู่กับเลขเสมอ ไม่งั้นมันจะถูกอ่านปนกับ
    #    วัน/นาทีในแท็บเดียวกัน ซึ่งเป็นรูปเดียวกับ `turns_left` ที่ถูกถอดออกจากช่องอีเวนต์ไปแล้ว
    # 🔒 เงียบเมื่อพ้นคูลดาวน์แล้ว (ค่าปกติ) — ไม่ส่งคีย์ ⇒ แท็บไม่มีแถวนี้ ซึ่งถูกต้อง ไม่ใช่บั๊ก
    _last_enc = idx.get("last_encounter_turn")
    if isinstance(_last_enc, int):
        _cool_left = ENC_COOLDOWN - (turn - _last_enc)
        if _cool_left > 0:
            out_enc = _cool_left
        else:
            out_enc = 0
    else:
        out_enc = 0
    _resp = {"turn": turn, "view": "author" if author else "player",
             "when": H._when_card(db, idx, _eff, author),
             "pc": H._pc_card(db), "npcs": out}
    if out_enc:
        _resp["enc_cooldown_left"] = out_enc
    return jsonify(_resp)

@H.app.route("/api/npcs/<npc_id>/sex", methods=["POST"])
def api_npc_sex_save(npc_id):
    """เจ้านายเลือกเพศให้ตัวละครเอง — ทับสิ่งที่เครื่องอ่านจากใบ และทับถาวร.

    ต้องมีทางนี้เพราะการอ่านใบ *ตั้งใจ* ให้เงียบเมื่อไม่แน่ใจ: วัดกับคาสต์จริง 26 ตัว ได้เดาถูก 10
    **เดาผิด 0** และไม่เดา 16 — ซึ่งเป็นสัดส่วนที่ถูกต้องแล้ว (ใบที่เขียนว่า "พนักงานเงินเดือน"
    ไม่ได้บอกเพศ และการเดาจากชื่อคือวิธีที่ทำให้ทั้งคาสต์ได้ร่างกายผิดมาแต่แรก) ⇒ ส่วนที่เหลือ
    ต้องมีคนบอก และคนที่รู้คือเจ้านาย

    เขียน `sex_src: "manual"` ซึ่งเป็นค่าที่ ensure_sex ห้ามแตะอีกเลย — ไม่งั้นเทิร์นถัดไปเครื่อง
    จะเดาทับของที่คนเลือกไว้ · ส่งค่าว่างมาได้ แปลว่า "กลับไปเป็นไม่ระบุ" และก็ยังล็อกเหมือนกัน"""
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    if H.is_v2_save(db):          # 8G · a v1 lane: on a v2 save say so (it 404'd on NPCs/ — a silent dead end)
        return jsonify({"ok": False, "error_code": "not_v1", "error": "v2 save: set this in the Wingman's NPC room"}), 400
    d  = db / "NPCs" / H._safe_name(npc_id)
    pp = d / "Profile.json"
    if not pp.exists():
        return jsonify({"ok": False, "error": "no such character"}), 404
    raw = str(b.get("sex") or "").strip()
    val = H.sex_of({"sex": raw})
    if raw and not val:
        return jsonify({"ok": False, "error": "bad sex (want f / m / empty)"}), 400
    # ผ่านประตูเดียวของผู้เขียน — `author_write` จดลง _Durable/author_log.jsonl ให้รอดทั้งย้อนและรีเซ็ต
    def _apply(root: Path) -> dict:
        _pp  = root / "NPCs" / H._safe_name(npc_id) / "Profile.json"
        prof = H.load_json(_pp)
        if not isinstance(prof, dict) or not prof:
            raise H._AuthorWriteUnreadable("profile")
        prof["sex"] = val
        prof["sex_src"] = "manual"
        H.save_json(_pp, prof)
        return {}
    try:
        H.author_write(db, _apply, op="npc.sex")
    except H._AuthorWriteUnreadable:
        return jsonify({"ok": False, "error": "unreadable profile"}), 500
    return jsonify({"ok": True, "npc_id": npc_id, "sex": val, "sex_src": "manual", "durable": True})

# ── แผงตั้งค่าสถานะในวิงแมน · เฟส A (เจ้านายสั่ง 2026-08-30) ──────────────────────────────────
# เจ้านาย: *"ตัวละครที่ฉันสร้างให้มีสถานะตาย ในระบบยังถือว่ามีชีวิตอยู่ เพราะวิงแมนกำหนดสถานะไม่ได้
# รวมไปถึงเวลาสร้างก็ยังกำหนดสเตตัสตามข้อมูลตัวละครไม่ได้เลย"*
#
# 🔑 รอย "กลไกครบ แต่ไม่มีตัวป้อน" อีกครั้ง — ค่าทุกตัวมีที่เก็บ มีตัวเดิน มีตัวอ่าน มีแผงที่ลากได้
# ครบ แต่ไม่มี endpoint ให้คนเขียน · วัดก่อนเขียน: `statskill.js` ทั้งไฟล์มี `fetch` สองจุดและ
# **ทั้งคู่เป็น GET** · `REL_DEEP_INIT` ให้ trust/affection/liking = 50 กับทุกคน ⇒ แม่ที่รักลูก
# สุดหัวใจ กับคนที่เกลียดเข้าไส้ ได้เลขชุดเดียวกันเป๊ะ
#
# เจ้านายเคาะรูปของมันไว้ 2 ข้อ: **เครื่องเขียนตรง AI ไม่แตะ** และ **ค่าที่ตั้งคือจุดเริ่มต้น
# เล่นแล้วขยับต่อได้ตามปกติ** ⇒ ที่นี่จึงไม่มีการล็อกค่าไว้ มีแต่การประทับ *ที่มา*
# หมวดที่แผงส่งมาได้ · สองหมวดบนพิมพ์ชื่อไว้ตรงนี้เพราะไม่มีค่าคงที่ใบไหนหมายถึง "แกนที่ผู้เขียน
# ตั้งได้" อยู่ก่อน — `REL_DEEP_INIT` มีฟิลด์ที่ไม่ใช่ตัวเลขปนอยู่ด้วย (stage/consent/boundaries)
STAT_WRITE_GROUPS = ("rel", "state", "sens", "skill")
STAT_WRITE_DEST   = {"rel": "rel", "state": "rel", "sens": "prof", "skill": "rel"}

def stat_write_axes(g: str) -> tuple:
    """คีย์ที่หมวดนี้ยอมรับ — อ่านค่าคงที่ **ตอนเรียก** ไม่ใช่ตอน import.

    💥 ตารางที่ผูกค่าไว้ตอน import ระเบิดทันทีที่โหลดโมดูล: `BODY_SENS_POINTS` อยู่เหนือบรรทัดนี้
    แต่ `SKILL_SEED_CHANNELS` อยู่ *ท้ายไฟล์* เพราะชั้นความชำนาญถูกย้ายลงไปทั้งก้อนเมื่อ 08-09
    (ดูโน้ตเหนือ `acts_grade` — มันต้องอยู่นอกช่วงที่ exp_gate_test อ่านเป็นข้อความแล้ว exec)
    ⇒ ที่นี่จึงอ้างชื่อ ไม่ใช่อ้างค่า และยังคงมีนิยามชุดเดียวอยู่ดี"""
    if g == "sens":
        return tuple(H.BODY_SENS_POINTS)
    if g == "skill":
        return tuple(H.SKILL_SEED_CHANNELS)
    return {"rel":   ("trust", "affection", "liking"),
            "state": ("desire", "fear", "submission", "shame", "corruption")}.get(g, ())

@H.app.route("/api/npcs/<npc_id>/stats", methods=["POST"])
def api_npc_stats_save(npc_id):
    """ผู้เขียนตั้งค่าสถานะให้ตัวละครเอง — **เครื่องเขียนตรง ไม่ผ่านโมเดล** (เจ้านายเคาะ 2026-08-30).

    รับรูปที่ `draftPayload()` ประกอบอยู่แล้ว: `{stats:{rel|state|sens|skill:{axis:0-100}}, birth:{}}`

    ⚠️ **ปฏิเสธคีย์ที่ไม่รู้จักแบบดัง ๆ ไม่ใช่ข้ามเงียบ** — แผงนี้เป็นทางเดียวที่ค่าพวกนี้ถูกตั้งได้
    เลย ถ้าพิมพ์ชื่อแกนผิดแล้วได้ `ok:true` กลับไป เจ้านายจะเชื่อว่าตั้งแล้วทั้งที่ไม่มีอะไรเกิดขึ้น
    ซึ่งแย่กว่าพังดัง ๆ (รอยเดิมของโปรเจกต์นี้ทั้งหมดคือกลไกที่เงียบ ไม่ใช่กลไกที่พัง)

    🔑🔑 **ต้องล้าง `pools[lane]` ของแกนที่ถูกตั้งใหม่** — กระปุก XP ที่ค้างอยู่จะจ่ายตัวเองออกมา
    ในเทิร์นถัดไป แล้วค่าที่เจ้านายเพิ่งตั้งจะเด้งขึ้นเองโดยไม่มีใครสั่ง (`pool_gain` คิดราคาจาก
    ระยะห่างจาก `POOL_LANES[lane]` — ตั้ง 80 บนลู่ที่เริ่มที่ 50 คือเข้าไปอยู่ช่วง 4× ทันที ซึ่ง
    *ถูกต้อง* ตามที่เจ้านายเคาะว่า "เป็นจุดเริ่มต้น เดินต่อตามเรื่องปกติ" — แต่กระปุกค้างไม่ใช่)

    ⛔ `fear`/`shame` เขียนตรงและ **ห้ามเอาเข้ากระปุก** — เคยทำให้ช่อง `fear>=60` เอื้อมไม่ถึง
    ตลอดกาล แก้ไปแล้ว 08-02 · ที่นี่แค่ตั้งเลข ไม่ได้แตะเส้นทางที่ *เดิน* มัน

    ⛔ เพศไม่รับที่นี่ — มี `/sex` ที่เขียน `sex_src:"manual"` ถูกอยู่แล้ว สองประตูเขียนฟิลด์เดียวกัน
    คือสองนิยามที่รอวันเถียงกัน · เงื่อนไข +/- เป็นของเฟส B: รับมาแล้ว **บอกตรง ๆ ว่ายังไม่ได้ลง**
    แทนที่จะกลืนเงียบ"""
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    if H.is_v2_save(db):          # 8G · a v1 lane: on a v2 save say so (it 404'd on NPCs/ — a silent dead end)
        return jsonify({"ok": False, "error_code": "not_v1", "error": "v2 save: set this in the Wingman's NPC room"}), 400
               # ?campaign= ถูกจัดการใน _requested_campaign แล้ว
    nid = H._safe_name(npc_id)
    d   = db / "NPCs" / nid
    pp, rp = d / "Profile.json", d / "Relationships.json"
    if not pp.exists():
        return jsonify({"ok": False, "error": "no such character"}), 404
    stats = b.get("stats")
    if stats is not None and not isinstance(stats, dict):
        return jsonify({"ok": False, "error": "stats must be an object"}), 400
    stats = stats or {}
    for g in stats:
        if g not in STAT_WRITE_GROUPS:
            return jsonify({"ok": False,
                            "error": f"unknown group {g!r} "
                                     f"(want {'/'.join(STAT_WRITE_GROUPS)})"}), 400
        if not isinstance(stats[g], dict):
            return jsonify({"ok": False, "error": f"group {g!r} must be an object"}), 400
        for k in stats[g]:
            if k not in stat_write_axes(g):
                return jsonify({"ok": False, "error": f"unknown axis {g}.{k!r}"}), 400
            try:    int(stats[g][k])
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": f"{g}.{k} is not a number"}), 400
    # ── เงื่อนไขของผู้เขียน (เฟส B) — ตรวจด้วยยามชุดเดียวกับตัวเลข ────────────────────────
    # 🔑 แกนที่ตั้งเงื่อนไขได้ = แกนที่ *ขยับด้วยป้าย* เท่านั้น. ความไว/ความชำนาญเป็น **เมล็ด**
    #    ที่เครื่องไม่แตะอีกเลยหลังตั้ง ⇒ ไม่มีเทิร์นให้เงื่อนไขเดิน การรับไว้คือรับของที่ตายแน่นอน
    conds  = b.get("conditions") or {}
    unlock = b.get("unlock") or {}
    for _name, _blob, _shape in (("conditions", conds, list), ("unlock", unlock, str)):
        if not isinstance(_blob, dict):
            return jsonify({"ok": False, "error": f"{_name} must be an object"}), 400
        for g in _blob:
            if g not in STAT_WRITE_GROUPS or STAT_WRITE_DEST[g] != "rel":
                return jsonify({"ok": False,
                                "error": f"{_name}: group {g!r} cannot hold conditions"}), 400
            if not isinstance(_blob[g], dict):
                return jsonify({"ok": False, "error": f"{_name}.{g} must be an object"}), 400
            for k, v in _blob[g].items():
                if k not in stat_write_axes(g) or k not in H.REL_LABEL_FIELDS:
                    return jsonify({"ok": False,
                                    "error": f"{_name}: {g}.{k!r} is not an axis that moves "
                                             f"by label"}), 400
                if not isinstance(v, _shape):
                    return jsonify({"ok": False,
                                    "error": f"{_name}.{g}.{k} must be a "
                                             f"{'list' if _shape is list else 'string'}"}), 400
                if _shape is list and len(v) > H.GATE_COND_MAX * 2:
                    return jsonify({"ok": False,
                                    "error": f"{_name}.{g}.{k}: at most "
                                             f"{H.GATE_COND_MAX} per direction"}), 400
    # ── วันเกิด: ยามอยู่ตรงนี้ ไม่ใช่ในบล็อกเขียน ─────────────────────────────────────────
    # 0 จาก 112 ใบในระบบมีวันเกิดครบ y+m+d ⇒ เส้นทางที่แม่นที่สุดของ age_now แทบไม่เคยถูกใช้เลย
    # ปีเปล่า ๆ ไม่แม่นกว่าอายุที่ตัวละครพูดเอง — สามช่องครบถึงจะได้อะไรใหม่จริง
    # 🔑 ยกขึ้นมาจากบล็อกเขียนเมื่อ 09-04 เพราะบล็อกนั้นกลายเป็นตัวที่ถูกเรียก **สองรอบ**
    #    (ของจริง + สำเนา baseline) · ยามที่ตอบ 400 กลางรอบสอง = ยามที่ตอบ *หลัง* ของจริงถูกเขียนแล้ว
    born = b.get("birth")
    birth_keep = None                        # None = ไม่ได้ส่งมา · {} = สั่งลบ · มีคีย์ = สั่งตั้ง
    if born is not None:
        if not isinstance(born, dict):
            return jsonify({"ok": False, "error": "birth must be an object"}), 400
        keep = {}
        for k in ("year", "month", "day"):
            if born.get(k) in (None, ""):
                continue
            try:    keep[k] = int(born[k])
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": f"birth.{k} is not a number"}), 400
        if set(born) - {"year", "month", "day"}:
            return jsonify({"ok": False,
                            "error": f"unknown birth field(s) "
                                     f"{sorted(set(born) - {'year', 'month', 'day'})}"}), 400
        if not 1 <= keep.get("month", 1) <= 12 or not 1 <= keep.get("day", 1) <= 31:
            return jsonify({"ok": False, "error": "birth month/day out of range"}), 400
        birth_keep = keep
    # ── ตัวเขียน — ถูกเรียก **สองรอบ**: ของจริง แล้วสำเนา `Play_Baseline` ────────────────────
    # 🩸🩸 ก่อน 2026-09-04 มีรอบเดียว ⇒ **ทุกค่าที่ผู้เขียนตั้งจากแผงนี้ ถูก "รีเซ็ตการเล่น" ลบทิ้ง**
    #    `reset-play` rmtree ชั้น `NPCs/` ทั้งชั้นแล้วก๊อป baseline ทับ · แต่ baseline ไม่เคยมี
    #    `Relationships.json` สักใบ (ไม่มีใครเขียนให้) ⇒ **ไฟล์หายทั้งใบ** แล้ว `REL_DEEP_INIT`
    #    คืน trust/affection/liking = `REL_NEUTRAL` (50) มาแทน — คืออาการที่เจ้านายรายงานเป๊ะ
    #    ยืนยันจากเซฟจริงก่อนแก้: 5 ใบ / 2 แคมเปญ · โฟลเดอร์ใน baseline มีแต่ `Profile.json`
    # 🔑🔑 **replay การเขียน ไม่ใช่ก๊อปไฟล์** — เหตุผลที่ author_log (v2 0.6) จดเป็นค่าสุดท้าย *ระดับใบ*:
    #    ไฟล์นี้มีของ*การเล่น*ปนอยู่ (`encounters` `first_turn` `resentment` `pools` `stage`)
    #    ก๊อปทั้งใบ = ยกความคืบหน้าของรอบนี้ไปเป็นจุดเริ่มต้นของรอบหน้า ⇒ รีเซ็ตแล้วไม่ได้เริ่มใหม่จริง
    def _apply(root: Path) -> dict:
        pp = root / "NPCs" / nid / "Profile.json"
        rp = root / "NPCs" / nid / "Relationships.json"
        prof = H.load_json(pp)
        if not isinstance(prof, dict) or not prof:
            raise H._AuthorWriteUnreadable("profile")
        rel = H.load_json(rp) if rp.exists() else {}
        if not isinstance(rel, dict):
            rel = {}
        wrote = {}
        # ── ความสัมพันธ์ + สภาพภายใน → Relationships.json ─────────────────────────────────────
        for g in ("rel", "state", "skill"):
            vals = stats.get(g) or {}
            if not vals:
                continue
            if g == "skill":
                seed = rel.get("skill_seed")
                if not isinstance(seed, dict):
                    seed = rel["skill_seed"] = {}
                for k, v in vals.items():
                    seed[k] = clamp(int(v))
                # ตราที่บอกว่า "ตัดสินแล้ว" — กัน ensure_skill_seed มาสุ่มทับในเทิร์นถัดไป
                rel["skill_src"] = "author"
            else:
                pools = rel.get("pools")
                if not isinstance(pools, dict):
                    pools = rel["pools"] = {}
                src = rel.get("stat_src")
                if not isinstance(src, dict):
                    src = rel["stat_src"] = {}
                for k, v in vals.items():
                    rel[k] = clamp(int(v))
                    pools.pop(k, None)          # ← กระปุกค้าง = ค่าเด้งเองเทิร์นถัดไป (ดู docstring)
                    src[k] = "author"
            wrote[g] = len(vals)
        # ── ความไว → Profile.json ────────────────────────────────────────────────────────────
        if stats.get("sens"):
            smap = H.body_sens_of(prof)           # ทำให้ครบสิบสามจุดก่อน แล้วค่อยทับเฉพาะที่ส่งมา
            for k, v in stats["sens"].items():
                smap[k] = clamp(int(v))
            prof["body_sens"] = smap
            prof["body_sens_src"] = "author"
            wrote["sens"] = len(stats["sens"])
        # ── วันเกิด → core.identity.birth ────────────────────────────────────────────────────
        # 0 จาก 112 ใบในระบบมีวันเกิดครบ y+m+d ⇒ เส้นทางที่แม่นที่สุดของ age_now แทบไม่เคยถูกใช้เลย
        # ปีเปล่า ๆ ไม่แม่นกว่าอายุที่ตัวละครพูดเอง — สามช่องครบถึงจะได้อะไรใหม่จริง
        if birth_keep is not None:                # ยามอยู่ข้างบนแล้ว ที่นี่เหลือแต่การเขียน
            keep = birth_keep
            core = prof.setdefault("core", {})
            if not isinstance(core, dict):
                core = prof["core"] = {}
            ident = core.setdefault("identity", {})
            if not isinstance(ident, dict):
                ident = core["identity"] = {}
            if keep:
                ident["birth"] = keep
                # ตราวันที่ *เล่าถึง* ค่านั้น — ตัวเดียวกับที่ apply_npcs ประทับ ไม่ใช่นิยามที่สอง
                ident["age_day"] = H.clock_day(H.load_index(db))
                ident["birth_src"] = "author"
            else:                                # ส่งมาแต่ว่างทุกช่อง = "ลบวันเกิดที่เคยตั้งไว้"
                ident.pop("birth", None)
                ident.pop("birth_src", None)
            wrote["birth"] = len(keep)
        # ── ประตู: +/- และบรรทัดปลดล็อก ────────────────────────────────────────────────────────
        # ⚠️ **ทับทั้งแกน ไม่ใช่ต่อท้าย** — ต่างจาก `boundaries`/`scar_add` ที่สะสมอย่างเดียว เพราะนี่คือ
        #    กฎที่ผู้เขียนกำลัง *แก้* อยู่ในแผง: ลบชิปออกแล้วกดส่ง ต้องแปลว่าลบจริง ไม่ใช่ลบไม่ออกตลอดกาล
        # 🔑 `opened` ไม่ถูกแตะเมื่อบรรทัดปลดล็อกยังเป็นข้อความเดิม — ผู้เขียนแก้เงื่อนไข +/- ไม่ควร
        #    ล็อกแกนที่ปลดไปแล้วกลับ · แต่ *เปลี่ยนคำ* ของบรรทัดปลดล็อก = ตั้งประตูใหม่ ⇒ ล็อกใหม่
        _ng = 0
        if conds or unlock:
            gates = rel.get("gates")
            if not isinstance(gates, dict):
                gates = rel["gates"] = {}
            for g in set(conds) | set(unlock):
                for k in set((conds.get(g) or {})) | set((unlock.get(g) or {})):
                    node = gates.get(k)
                    if not isinstance(node, dict):
                        node = gates[k] = {}
                    if g in conds and k in conds[g]:
                        plus, minus = [], []
                        for raw in conds[g][k]:
                            t = str(raw).strip()[:H.GATE_TEXT_MAX]
                            if not t.lstrip("+-").strip():
                                continue
                            (minus if t.startswith("-") else plus).append(
                                t if t[:1] in "+-" else "+" + t)
                        node["plus"], node["minus"] = plus[:H.GATE_COND_MAX], minus[:H.GATE_COND_MAX]
                        _ng += len(node["plus"]) + len(node["minus"])
                    if g in unlock and k in unlock[g]:
                        _u = str(unlock[g][k]).strip()[:H.GATE_TEXT_MAX]
                        if _u != str(node.get("unlock") or ""):
                            node["unlock"] = _u
                            node.pop("opened", None)      # ประตูใหม่ = ล็อกใหม่
                        if _u:
                            _ng += 1
                    if not (node.get("plus") or node.get("minus") or node.get("unlock")):
                        gates.pop(k, None)                # ลบจนหมด = ไม่เหลือประตู ไม่ใช่ประตูเปล่า
            if not gates:
                rel.pop("gates", None)
            wrote["gates"] = _ng
        if any(g in wrote for g in ("rel", "state", "skill", "gates")):
            H.save_json(rp, rel)
        if "sens" in wrote or "birth" in wrote:
            H.save_json(pp, prof)
        return wrote
    try:
        wrote = H.author_write(db, _apply, op="npc.stats")
    except H._AuthorWriteUnreadable:
        return jsonify({"ok": False, "error": "unreadable profile"}), 500
    if not wrote:
        return jsonify({"ok": False, "error": "nothing to write"}), 400
    return jsonify({"ok": True, "npc_id": nid, "wrote": wrote, "durable": True})

@H.app.route("/api/npcs/<npc_id>/timbre", methods=["POST"])
def api_npc_timbre_save(npc_id):
    """ปักน้ำเสียงประจำตัวให้ตัวละครเอง (voxtimbre 2026-08-15).

    ทางนี้ต้องมีด้วยเหตุผลเดียวกับ `/sex` เป๊ะ ๆ แต่แรงกว่า: ตัวปัก (Auditor) ทำงานอยู่ที่แท็บ
    สร้างตัวละคร ⇒ ตัวละคร **ที่มีอยู่แล้ว** จะไม่ได้ป้ายเลยจนกว่าจะมีคนไปแก้ใบมัน และคาสต์ที่
    เจ้านายเล่นด้วยจริงคือคาสต์เก่าทั้งหมด ⇒ ถ้าไม่มีปุ่มนี้ ฟีเจอร์จะเงียบสนิทกับทุกคนที่มีอยู่

    ⛔ จงใจไม่มีตัวเดาจาก `tone` — วัดกับคาสต์จริง 26 ตัวก่อนสร้าง: กรอก `tone` ไว้ 13 ตัว และมี
    แค่ **5 ตัวที่บอกระดับเสียงจริง** ที่เหลือเขียนบุคลิก ("สง่างามแต่แฝงความเก็บตัว") ⇒ ตัวเดาจะ
    ถูก 5 และมโน 8 · ส่งค่าว่าง = ถอดป้ายออก กลับไปเงียบเหมือนก่อนมีเลเยอร์นี้"""
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    pp = db / "NPCs" / H._safe_name(npc_id) / "Profile.json"
    if not pp.exists():
        return jsonify({"ok": False, "error": "no such character"}), 404
    raw = str(b.get("timbre") or "").strip().lower()
    if raw and raw not in H.VOX_TIMBRE:
        return jsonify({"ok": False,
                        "error": f"bad timbre (want {'/'.join(H.VOX_TIMBRE_ORDER)} or empty)"}), 400
    # ผ่านประตูเดียวของผู้เขียน — `author_write` จดลง _Durable/author_log.jsonl ให้รอดทั้งย้อนและรีเซ็ต
    # (ก่อน 09-04 ป้ายนี้ถูก `reset-play` ย้อนกลับเงียบ ๆ เหมือนค่าสถานะในแผงข้าง ๆ)
    def _apply(root: Path) -> dict:
        _pp  = root / "NPCs" / H._safe_name(npc_id) / "Profile.json"
        prof = H.load_json(_pp)
        if not isinstance(prof, dict) or not prof:
            raise H._AuthorWriteUnreadable("profile")
        # `core.voice` may legitimately not exist yet — 10 of the 26 carry no voice block at all.
        core = prof.setdefault("core", {})
        if not isinstance(core, dict):
            core = prof["core"] = {}
        vo = core.setdefault("voice", {})
        if not isinstance(vo, dict):
            vo = core["voice"] = {}
        vo["timbre"] = raw
        if "melodic" in b:
            vo["melodic"] = bool(b.get("melodic"))
        H.save_json(_pp, prof)
        return {"melodic": bool(vo.get("melodic"))}
    try:
        got = H.author_write(db, _apply, op="npc.timbre")
    except H._AuthorWriteUnreadable:
        return jsonify({"ok": False, "error": "unreadable profile"}), 500
    return jsonify({"ok": True, "npc_id": npc_id, "timbre": raw,
                    "melodic": got["melodic"], "durable": True})

@H.app.route("/api/npcs/<npc_id>/life", methods=["POST"])
def api_npc_life_save(npc_id):
    """ประตูเดียวในเครื่องที่เขียน `life_state` ได้ — ของผู้เขียนเท่านั้น (deadstate 2026-09-05)

    เจ้านายเคาะ: *"ผู้เขียน + AI เสนอ ต้องยืนยัน"* ⇒ พาสสองเขียนได้แค่ `life_pending`
    ที่ไม่มีผลกับลู่ไหนเลย · การยืนยันเกิดขึ้นที่นี่ที่เดียว

    ⚠️ ทางกลับต้องมีด้วย (`state:"alive"`) ไม่ใช่เพื่อ "ชุบชีวิต" แต่เพราะการกดผิดต้องแก้ได้ —
    ถ้าไม่มีทางกลับ ปุ่มนี้จะกลายเป็นปุ่มที่คนกลัวจะกด และฟีเจอร์ก็ตายเงียบเหมือนลู่อื่นที่ไม่มีตัวป้อน

    🩸 เขียนสองรอบเสมอ — ของจริง แล้ว `Play_Baseline` — ไม่งั้นกด "รีเซ็ตการเล่น" แล้ว **คนตายฟื้น**
       (บทเรียน statbaseline 09-04: กลไกมีอยู่แล้ว แต่มีตัวเรียกน้อยเกินไป · นี่คือประตูที่ 5)"""
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    nid = H._safe_name(npc_id)
    if not (db / "NPCs" / nid / "Profile.json").exists():
        return jsonify({"ok": False, "error": "no such character"}), 404
    # ตรวจคีย์เสียงดัง เหมือน /stats — คีย์ที่สะกดผิดต้องเป็น 400 ไม่ใช่ no-op เงียบ ๆ
    unknown = sorted(set(b) - {"state", "turn", "note"})
    if unknown:
        return jsonify({"ok": False, "error": f"unknown keys: {', '.join(unknown)}"}), 400
    state = str(b.get("state") or "").strip().lower()
    if state not in (H.LIFE_DEAD, "alive"):
        return jsonify({"ok": False, "error": f'bad state (want "{H.LIFE_DEAD}" or "alive")'}), 400
    turn_in = b.get("turn")
    if turn_in is not None and not (isinstance(turn_in, int) and not isinstance(turn_in, bool) and turn_in >= 0):
        return jsonify({"ok": False, "error": "turn must be a non-negative integer"}), 400
    note = str(b.get("note") or "").strip()[:200]

    def _apply(root: Path) -> dict:
        _pp  = root / "NPCs" / nid / "Profile.json"
        prof = H.load_json(_pp)
        if not isinstance(prof, dict) or not prof:
            raise H._AuthorWriteUnreadable("profile")
        prof.pop("life_pending", None)              # ตัดสินแล้ว ไม่ว่าทางไหน ข้อเสนอก็จบ
        if state == H.LIFE_DEAD:
            prof["life_state"] = H.LIFE_DEAD
            prof["life_src"]   = "author"
            if isinstance(turn_in, int): prof["life_turn"] = turn_in
            if note:                     prof["life_note"] = note
            # ลู่ที่ตอบคำถาม "ตอนนี้เขากำลังทำอะไร" ต้องถูกล้าง ไม่ใช่แค่ถูกกัน — ยามกันของใหม่
            # ไม่ให้งอก แต่ของที่ค้างบนดิสก์อยู่แล้วยังอ่านได้จากทางอื่น
            # 🔑 `routine` ไม่ถูกล้าง: นั่นคือของที่ผู้เขียนตั้งไว้ว่าเขา *เคย* เป็นคนแบบไหน
            #    ไม่ใช่ของที่การเล่นสร้าง — ลบทิ้งคือลบงานของคน
            for k in ("todo", "todo_meta", "todo_clock", "todo_done", "todo_log",
                      "routine_fed", "away_clock", "where", "goal", "intent", "mood",
                      "plan", "plan_meta", "plan_step", "plan_step_clock", "plan_step_turn"):
                prof.pop(k, None)
        else:
            for k in ("life_state", "life_src", "life_turn", "life_note"):
                prof.pop(k, None)
        H.save_json(_pp, prof)
        return {"life_state": prof.get("life_state", "")}
    try:
        got = H.author_write(db, _apply, op="npc.life")
    except H._AuthorWriteUnreadable:
        return jsonify({"ok": False, "error": "unreadable profile"}), 500
    return jsonify({"ok": True, "npc_id": npc_id, "life_state": got["life_state"], "durable": True})

@H.app.route("/api/secrets", methods=["GET"])
def api_secrets_list():
    """ทะเบียนความลับทั้งใบ — สำหรับแผงของผู้เขียน (อ่านอย่างเดียว)

    แถม `known_by` ต่อใบ เพราะคำถามที่ผู้เขียนถามจริง ๆ ไม่ใช่ "มีความลับอะไรบ้าง" แต่คือ
    **"ตอนนี้ใครรู้เรื่องนี้บ้าง"** — และคำตอบนั้นกระจายอยู่ในการ์ดทุกใบ ไม่ได้อยู่ในทะเบียน
    ⇒ ถ้าไม่รวมให้ที่นี่ จอต้องยิงทีละการ์ดแล้วประกอบเอง ซึ่งคือรอย "ของถูกส่งมาครบ
    แต่ไม่มีใครอ่าน" กลับด้าน (บทเรียน story_panel)."""
    db  = H.get_db(H.load_cfg())
    reg = H.load_secrets(db)
    holders = {}
    base = db / "NPCs"
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if not d.is_dir():
                continue
            prof = H.load_json(d / "Profile.json")
            for sid in H.row_secrets(prof):
                holders.setdefault(sid, []).append(
                    {"npc_id": d.name, "name": prof.get("name") or d.name,
                     "dead": H.is_dead_row(prof)})
    pc_ids = H.row_secrets(H.load_json(db / "PC" / "02_Mental.json"))
    out = []
    for e in reg["entries"]:
        sid = str(e.get("id")).strip()
        out.append({**e, "id": sid, "known_by": holders.get(sid, []),
                    "pc_knows": sid in pc_ids})
    return jsonify({"ok": True, "entries": out, "shipped": sorted(H.shipped_secret_ids(db)),
                    "max": H.SECRETS_MAX, "prompt_max": H.SECRETS_PROMPT_MAX})

@H.app.route("/api/secrets", methods=["POST"])
def api_secrets_save():
    """สร้าง/แก้/ลบความลับในทะเบียน — ประตูเดียวที่เขียน `World/Secrets.json` ได้

    `op:"add"`  {text, born_turn?, present?} → คืน id ที่ออกให้
    `op:"edit"` {id, text}
    `op:"del"`  {id}   — ถอนออกจากทะเบียน **และเก็บ id ไว้ใน `retired`** เพื่อไม่ให้ถูกใช้ซ้ำ
                          (รหัสที่ลบแล้วเกิดใหม่เป็นความลับคนละเรื่อง = การ์ดที่ยังถือรหัสนั้น
                           ได้ความลับใบใหม่ฟรีโดยไม่มีใครสั่ง) · และล้างรหัสออกจากการ์ดทุกใบ

    🩸 ประตูที่ 6 (ตอนนี้ผ่าน `author_write` ประตูเดียว) — ไม่งั้นกดรีเซ็ตแล้ว **ความลับรั่ว**
       (ทะเบียนอยู่ชั้น World ซึ่ง reset-play ก๊อป baseline ทับ ⇒ ของที่ผู้เขียนเพิ่งเขียนหายไป
        พร้อมกับรหัสบนการ์ด แต่ *เนื้อเรื่อง* ที่ผู้เล่าเคยเขียนไปแล้วไม่หาย)"""
    b   = request.get_json(force=True, silent=True) or {}
    db  = H.get_db(H.load_cfg())
    unknown = sorted(set(b) - {"op", "id", "text", "born_turn", "present"})
    if unknown:
        return jsonify({"ok": False, "error": f"unknown keys: {', '.join(unknown)}"}), 400
    op = str(b.get("op") or "").strip().lower()
    if op not in ("add", "edit", "del"):
        return jsonify({"ok": False, "error": 'op must be "add", "edit" or "del"'}), 400
    text = str(b.get("text") or "").strip()[:H.SECRET_TEXT_CHARS]
    sid  = str(b.get("id") or "").strip()
    bt   = b.get("born_turn")
    if bt is not None and not (isinstance(bt, int) and not isinstance(bt, bool) and bt >= 0):
        return jsonify({"ok": False, "error": "born_turn must be a non-negative integer"}), 400
    if op in ("edit", "del") and not sid:
        return jsonify({"ok": False, "error": "id required"}), 400
    if op in ("add", "edit") and not text:
        return jsonify({"ok": False, "error": "text required"}), 400
    if op == "add" and len(H.load_secrets(db)["entries"]) >= H.SECRETS_MAX:
        return jsonify({"ok": False, "error": f"registry full ({H.SECRETS_MAX})"}), 400
    # ⛔ ไม่รับ id ที่ยังไม่มีจริง — คีย์ที่สะกดผิดต้องเป็น 400 ไม่ใช่ no-op เงียบ ๆ (กติกาเดียวกับ /life)
    if op in ("edit", "del") and sid not in H.secret_ids(db):
        return jsonify({"ok": False, "error": f"no such secret: {sid}"}), 404

    new_id = {"v": sid}
    def _apply(root: Path) -> dict:
        reg  = H.load_secrets(root)
        ents = reg["entries"]
        if op == "add":
            _id = new_id["v"] or H.next_secret_id(reg)
            new_id["v"] = _id
            ents.append({"id": _id, "text": text, "src": H.SECRET_SRC_AUTHOR,
                         **({"born_turn": bt} if isinstance(bt, int) else {})})
        elif op == "edit":
            for e in ents:
                if str(e.get("id")).strip() == sid:
                    e["text"] = text
                    if isinstance(bt, int):
                        e["born_turn"] = bt
        else:
            reg["entries"] = [e for e in ents if str(e.get("id")).strip() != sid]
            reg["retired"] = sorted({*(str(x.get("id") if isinstance(x, dict) else x).strip()
                                       for x in (reg.get("retired") or [])), sid} - {""})
            # รหัสตายแล้วต้องไม่ค้างอยู่บนการ์ดใคร — ไม่งั้น `row_secrets` กรองทิ้งทุกเทิร์นเงียบ ๆ
            # ซึ่ง *ถูก* แต่ผู้เขียนจะเปิดแฟ้มแล้วเห็นรหัสผีที่ลบไม่ออก
            _bs = root / "NPCs"
            if _bs.is_dir():
                for d in sorted(_bs.iterdir()):
                    _pp = d / "Profile.json"
                    if not d.is_dir() or not _pp.exists():
                        continue
                    prof = H.load_json(_pp)
                    keep = [x for x in H.row_secrets(prof) if x != sid]
                    if keep != H.row_secrets(prof):
                        if keep: prof["secrets_known"] = keep
                        else:    prof.pop("secrets_known", None)
                        H.save_json(_pp, prof)
            _mp = root / "PC" / "02_Mental.json"
            if _mp.exists():
                mn   = H.load_json(_mp)
                keep = [x for x in H.row_secrets(mn) if x != sid]
                if keep != H.row_secrets(mn):
                    if keep: mn["secrets_known"] = keep
                    else:    mn.pop("secrets_known", None)
                    H.save_json(_mp, mn)
        H.save_json(H.secrets_path(root), reg)
        return {"id": new_id["v"]}

    got = H.author_write(db, _apply, op="secret." + op)
    # ตัวป้อนของเครื่อง ทางที่ ① — คนที่อยู่ในห้องตอนความลับเกิด ได้รหัสอัตโนมัติ (ฟรี ไม่มีคอลโมเดล)
    seeded = []
    if op == "add" and b.get("present") is not False:
        seeded = H.seed_secret_to_present(db, got["id"])
    return jsonify({"ok": True, "id": got["id"], "seeded": seeded, "durable": True})

@H.app.route("/api/npcs/<npc_id>/secrets", methods=["POST"])
def api_npc_secrets_save(npc_id):
    """ให้/ถอนรหัสความลับกับคนหนึ่งคน — รูปเดียวกับ `/life` ที่ลงเมื่อวาน

    `npc_id` = `pc` ⇒ เขียนที่ `PC/02_Mental.json` (id สงวนตัวเดียวกับที่ pcwall ใช้ชี้ผู้เล่น)
    ⛔ ผู้เขียนถอนได้ · โมเดลถอนไม่ได้ (ดู `secrets_learned` ในพาสสอง) — การลืมเป็นการตัดสินใจ
       ของคน ไม่ใช่ผลข้างเคียงของการที่โมเดลไม่ได้พูดถึงใครสักเทิร์น"""
    b   = request.get_json(force=True, silent=True) or {}
    db  = H.get_db(H.load_cfg())
    unknown = sorted(set(b) - {"add", "remove"})
    if unknown:
        return jsonify({"ok": False, "error": f"unknown keys: {', '.join(unknown)}"}), 400
    add = [str(x).strip() for x in (b.get("add") or []) if str(x).strip()]
    rem = [str(x).strip() for x in (b.get("remove") or []) if str(x).strip()]
    if not isinstance(b.get("add", []), list) or not isinstance(b.get("remove", []), list):
        return jsonify({"ok": False, "error": "add/remove must be lists"}), 400
    if not add and not rem:
        return jsonify({"ok": False, "error": "nothing to do"}), 400
    valid = H.secret_ids(db)
    bad   = sorted(set(add) - valid)
    if bad:                       # รหัสผีต้องเป็น 400 ไม่ใช่เขียนลงไปแล้วให้ยามกรองทิ้งทีหลัง
        return jsonify({"ok": False, "error": f"no such secret: {', '.join(bad)}"}), 404
    is_pc = H._safe_name(npc_id) == "pc"
    nid   = H._safe_name(npc_id)
    rel   = "PC/02_Mental.json" if is_pc else f"NPCs/{nid}/Profile.json"
    if not (db / rel).exists():
        return jsonify({"ok": False, "error": "no such character"}), 404

    def _apply(root: Path) -> dict:
        f   = root / rel
        doc = H.load_json(f)
        if not isinstance(doc, dict) or not doc:
            raise H._AuthorWriteUnreadable("profile")
        cur = H.row_secrets(doc)
        for s in add:
            if s not in cur:
                cur.append(s)
        cur = [s for s in cur if s not in rem]
        if cur: doc["secrets_known"] = cur
        else:   doc.pop("secrets_known", None)
        H.save_json(f, doc)
        return {"secrets_known": cur}
    try:
        got = H.author_write(db, _apply, op="npc.secrets")
    except H._AuthorWriteUnreadable:
        return jsonify({"ok": False, "error": "unreadable profile"}), 500
    return jsonify({"ok": True, "npc_id": npc_id, "secrets_known": got["secrets_known"], "durable": True})

@H.app.route("/api/npcs/<npc_id>")
def api_npc_sheet(npc_id):
    """ONE character, in full — the drawer's card opened up (เจ้านายเคาะ 2026-08-04).

    Its own endpoint rather than more keys on /api/npcs, and that is the whole design decision:
    the drawer repaints on every settled turn and holds the entire cast, so anything added there
    is paid for by every character on every turn forever. A character sheet is read when someone
    asks for it — once, for one person — so it is fetched then.

    What it adds over the drawer row is everything the engine has been holding and never showing:
    the authored sheet (`core` — appearance, voice, the four-facet psyche, contradictions, the
    lines they will not cross, skills, backstory), the bond's own NARRATIVE (Bond.text, which is
    the story of these two and until now reached the screen only as four open threads), the act
    ledger as a table rather than a count, and the ties this character has to the REST of the cast.

    Both gates from /api/npcs are honoured, unchanged and for the same reasons:
      · view=player hides the interior (goal, the private plan, desire/fear/resentment/compliance,
        and the psyche — a personality sheet IS the spoiler, more than any single number is);
      · the mature half appears only where the deep fields exist, i.e. only for a campaign that
        turned the layer on. `acts`/`firsts` ride that same gate.
    Read-only, like the endpoint it hangs off: nothing here writes."""
    _cfg0 = H.load_cfg()
    db  = H.get_db(_cfg0)
    _mature_on = H.mature_on(H.effective_cfg(_cfg0, db))   # the SWITCH — see the note in api_npcs
    idx = H.load_index(db)
    nid = H._safe_name(npc_id or "")
    folder = db / "NPCs" / nid
    if not nid or not folder.is_dir():
        return jsonify({"ok": False, "error": "npc not found"}), 404
    prof = H.load_json(folder / "Profile.json")
    if not isinstance(prof, dict) or not prof:
        return jsonify({"ok": False, "error": "npc not found"}), 404
    author = (request.args.get("view", "author") or "author").strip().lower() != "player"
    turn   = int(idx.get("current_turn", 0) or 0)
    rel    = H.load_json(folder / "Relationships.json") or {}
    bond   = H.load_bond(db, nid) if (folder / "Bond.json").exists() else {}
    known  = bool(prof.get("name_known"))
    bonded = "fear" in rel                  # does this character carry a bond record at all
    deep   = bonded and _mature_on          # …and is the mature layer actually running
    core   = prof.get("core") if isinstance(prof.get("core"), dict) else {}
    seen   = int(prof.get("last_seen_turn", 0) or 0)

    sheet = {
        "npc_id":     nid,
        "name":       prof.get("name", "") if (author or known) else "",
        "name_known": known,
        "descriptor": prof.get("descriptor", ""),
        "mood":       prof.get("mood", ""),
        "relation":   rel.get("rel_type", "neutral"),
        "trust":      rel.get("trust", H.REL_NEUTRAL),
        "affection":  rel.get("affection", H.REL_NEUTRAL),
        "last_seen_turn": seen,
        "in_scene":   H.in_scene_now(prof, turn),
        "turn":       turn,
        "view":       "author" if author else "player",
        "mature":     bool(deep),
    }
    # deadstate: ทั้งสองมุมมองได้ `life` — ความตายไม่ใช่ของภายในของตัวละคร มันเป็นข้อเท็จจริงของโลก
    # ที่ผู้เล่นในเรื่องก็รู้ · แต่ `life_pending` (ข้อเสนอที่ยังไม่ตัดสิน) เป็นของ**ผู้เขียนเท่านั้น**
    # เพราะมันคือกลไกหลังฉาก ไม่ใช่สิ่งที่เกิดขึ้นในเรื่อง
    if H.is_dead_row(prof):
        sheet["life"] = H.LIFE_DEAD
        if isinstance(prof.get("life_turn"), int): sheet["life_turn"] = prof["life_turn"]
        if str(prof.get("life_note") or "").strip(): sheet["life_note"] = str(prof["life_note"])[:200]
        if author and prof.get("life_src"):        sheet["life_src"]  = prof["life_src"]
    elif author and isinstance(prof.get("life_pending"), dict):
        sheet["life_pending"] = prof["life_pending"]
    # 🔐 ความลับ (2026-09-05) — **ผู้เขียนเท่านั้น**. ต่างจาก `life` ตรงที่ความตายเป็นข้อเท็จจริง
    # ของโลกที่ทุกคนในเรื่องก็รู้ ส่วน "ใครรู้ความลับอะไร" คือแผนที่ของสิ่งที่ *ยังไม่ถูกเปิด* —
    # ส่งไปมุมผู้เล่น = สปอยล์ตัวเรื่องเอง ซึ่งคือของที่ฟีเจอร์นี้ทั้งใบมีไว้ปกป้อง
    # ⭐ ส่งข้อความเต็มมาด้วย ไม่ใช่แค่รหัส: จอที่ได้แต่ `s3` ต้องยิงคำขอที่สองไปถามทะเบียน หรือ
    #    ไม่ก็แสดงรหัสดิบให้คนอ่าน — ซึ่งเป็นรอยเดียวกับที่ `I18N.t()` เคยพิมพ์คีย์เปล่าลงจอ
    if author:
        _known = H.row_secrets(prof)
        if _known:
            _reg = {str(e.get("id")).strip(): str(e.get("text") or "")
                    for e in H.load_secrets(db)["entries"]}
            sheet["secrets"] = [{"id": i, "text": _reg.get(i, "")} for i in _known]
    # 🔑 `liking` ย้ายออกจาก `hidden` มาอยู่ตรงนี้ (2026-08-24-skillsens) และยังเป็นของผู้เขียน
    # เท่านั้นเหมือนเดิมทุกประการ — ที่เปลี่ยนคือมันไม่ต้องรอ `bonded` อีกแล้ว.
    # เหตุผล: `hidden` ปิดทั้งก้อนเมื่อยังไม่มีสายสัมพันธ์ ⇒ ตัวละครที่ยังไม่เคยเจอกันไม่มีคีย์นี้เลย
    # ทั้งที่ `trust`/`affection` ข้างบนตอบค่ากลางให้ตามปกติ. สามตัวนี้อยู่ใน REL_NEUTRAL_START
    # ชุดเดียวกัน — เริ่มพร้อมกัน แต่ตอบไม่พร้อมกัน. ปลายทางที่อยากได้ครบสามจึงต้อง *เดา* ตัวที่หาย
    # 🩸 และการเดาที่บังเอิญถูก (เดา 50 แล้ว REL_NEUTRAL เป็น 50 พอดี) แย่กว่าเดาผิด: มันถูกด้วย
    #    เหตุผลที่ผิด แล้ววันที่ค่ากลางขยับ ไม่มีใครรู้ว่ามีสำเนาที่สองซ่อนอยู่ที่ปลายทาง.
    # ⚠️ ต้องอยู่ *หลัง* dict และใต้ `if author` — วางไว้ในตัว dict คือส่งให้มุมผู้เล่นด้วย ซึ่งเป็น
    #    การรั่วของค่าภายใน (เขียนผิดแบบนั้นมาแล้วรอบหนึ่ง จับได้ด้วย npc_sheet_test P4.4)
    if author:
        sheet["liking"] = int(rel.get("liking", H.REL_NEUTRAL) or 0)

        # ── เมล็ดที่ผู้เขียนเป็นคนตั้ง: อยู่ตรงนี้ ไม่ใช่ใน `hidden` (เจ้านายสั่ง 2026-08-24) ────
        # 🔑🔑 ประตูเดิมถามผิดคำถาม. มันเคยอยู่ใต้ `deep = bonded and mature_on` ซึ่งแปลว่า
        #      *"ชั้นผู้ใหญ่กำลังเดินอยู่ และสองคนนี้เคยเจอกันแล้ว"* — คำถามที่ถูกสำหรับ **ลิ้นชัก
        #      ตอนเล่น** และผิดสนิทสำหรับ **แผงตอนสร้าง**: ตอนปั้นตัวละครยังไม่มีใครเจอใครทั้งนั้น
        #      และแคมเปญอาจยังไม่ได้เปิดสวิตช์อะไรเลย ⇒ ค่าที่ *ผู้เขียนเป็นเจ้าของ* ถูกล็อกไว้
        #      จนกว่าจะเล่นไปแล้ว = ตั้งได้เฉพาะตอนที่สายเกินจะตั้ง.
        # ⇒ คำถามที่ถูกคือ **"คนที่ดูอยู่เป็นผู้เขียนหรือเปล่า"** เท่านั้น. ส่วน "ชั้นผู้ใหญ่เดินอยู่ไหม"
        #    ยังส่งไปเป็น `mature` อยู่แล้ว — ให้ *จอที่ไม่ควรโชว์* เป็นคนไม่โชว์เอง (npcpanel ทำ)
        #    ซึ่งเป็นที่ที่การตัดสินใจนั้นควรอยู่. หนึ่งสำเนา หนึ่งประตู คนละหน้าที่.
        # ⚠️ ห้ามเรียก ensure_body_sens/ensure_skill_seed ตรงนี้: endpoint นี้ประกาศตัวเองว่า
        #    "Read-only … nothing here writes". ยังไม่เคยถูกกลิ้ง = `*_src` ว่าง แล้ว body_sens_of
        #    คืนค่ากลางตามสัญญาของมันเอง — ซึ่งอ่านว่า *"ยังไม่มีใครตัดสิน"* ไม่ใช่ *"ตัดสินแล้วว่า
        #    ธรรมดา"* และ `*_src` ที่ว่างคือสิ่งที่บอกความต่างนั้นให้จอ
        sheet["body_sens"]     = H.body_sens_of(prof)
        sheet["body_sens_src"] = str(prof.get("body_sens_src") or "")
        # เพศ — ให้จอเรียกสองจุดล่างด้วยคำที่ถูก (ตัวเลขไม่ขึ้นกับเพศเลย ดู BODY_SENS_POINTS)
        sheet["sex"]        = H.sex_of(prof)
        sheet["sex_src"]    = str(prof.get("sex_src") or "")
        # ความชำนาญตั้งต้นทั้งเจ็ดช่อง. 🔑 ทำไมต้องส่ง ทั้งที่ `acts[]` มี `seed` ติดไปแล้ว: acts มี
        # เฉพาะช่องที่ *เคยเกิดขึ้นแล้ว* ⇒ ตัวละครที่ยังไม่เคยแตะกันจะไม่มีสักช่อง และแผงที่ต้องแสดง
        # ครบเจ็ดต้องเดาที่เหลือเอง — ซึ่งเป็นรอยที่กัดไปแล้วรอบหนึ่งวันนี้
        sheet["skill_seed"] = {k: int((rel.get("skill_seed") or {}).get(k, 0) or 0)
                               for k in H.SKILL_SEED_CHANNELS}
        sheet["skill_src"]  = str(rel.get("skill_src") or "")
        # ── สภาพภายในทั้งห้า (เฟส A · 2026-08-30) ────────────────────────────────────────
        # อยู่ตรงนี้ด้วยเหตุผลเดียวกับ `body_sens`/`skill_seed` เป๊ะ: มันเคยอยู่ใน `hidden` ซึ่ง
        # ปิดจนกว่า **ชั้นผู้ใหญ่จะเดิน และสองคนนี้เคยเจอกันแล้ว** — คำถามที่ถูกสำหรับลิ้นชักตอนเล่น
        # และผิดสนิทสำหรับแผงตอนสร้าง ที่ยังไม่มีใครเจอใครทั้งนั้น ⇒ ตั้งได้เฉพาะตอนที่สายเกินจะตั้ง
        # ⚠️ `hidden` ยังส่งค่าเดิมของมันครบเหมือนเดิมทุกประการ — นี่คือสำเนาที่สอง *ของเลขชุดเดียวกัน*
        #    ไม่ใช่ที่เก็บที่สอง และทั้งคู่อ่านจาก `rel` ใบเดียวกันในคำขอเดียวกัน
        # 🔑 `stat_src` บอกว่าแกนไหน "ผู้เขียนตั้งเอง" — ให้จอแยกค่าที่คนตั้ง ออกจากค่าที่เครื่องเดินมา
        sheet["state"] = {k: int(rel.get(k, H.REL_DEEP_INIT.get(k, 0)) or 0)
                          for k in stat_write_axes("state")}
        _ssrc = rel.get("stat_src")
        sheet["stat_src"] = {k: str(v) for k, v in _ssrc.items()} if isinstance(_ssrc, dict) else {}
        # ประตูของผู้เขียน (เฟส B) — แผงต้องอ่านกลับได้ ไม่งั้นเปิดใบใหม่แล้วเงื่อนไขที่ตั้งไว้หายไป
        # ต่อหน้าต่อตา · ส่งเสมอแม้ว่าง เพื่อให้จอแยก "ยังไม่เคยตั้ง" ออกจาก "อ่านไม่ได้"
        sheet["gates"] = {f: {"plus":   list(H.gate_conds(rel, f, "plus")),
                              "minus":  list(H.gate_conds(rel, f, "minus")),
                              "unlock": str((H.gates_of(rel).get(f) or {}).get("unlock") or ""),
                              "locked": H.gate_locked(rel, f)}
                          for f in H.gates_of(rel) if f in H.REL_LABEL_FIELDS}

    # ── the authored sheet ─────────────────────────────────────────────────────────────────
    # Split by what the player has WATCHED versus what only the author was ever told. Appearance,
    # voice and the way someone behaves in a given situation are things a reader sees for
    # themselves across a few scenes; the psyche block is the character's own explanation of
    # itself, and handing that over is handing over the plot.
    ident = core.get("identity") if isinstance(core.get("identity"), dict) else {}
    if ident:
        sheet["identity"] = {k: ident.get(k) for k in ("role", "origin", "aliases")
                             if ident.get(k)}
        _age = H.age_display_for(db, ident, idx, H.effective_cfg(_cfg0, db))   # same clock the prompt reads,
        if _age:                               # so a sheet opened mid-story cannot contradict the scene
            sheet["identity"]["age"] = _age
        _bd = H.birthday_row(ident, idx, H._age_cal(db))
        if _bd:
            sheet["identity"]["birthday"] = _bd
    for key in ("appearance", "voice"):
        blk = core.get(key)
        if isinstance(blk, dict):
            trimmed = {k: v for k, v in blk.items() if str(v or "").strip()}
            if trimmed:
                sheet[key] = trimmed
    if core.get("skills"):    sheet["skills"]    = core["skills"][:12]
    if core.get("likes"):     sheet["likes"]     = core["likes"][:12]
    if core.get("dislikes"):  sheet["dislikes"]  = core["dislikes"][:12]
    psy = core.get("psyche") if isinstance(core.get("psyche"), dict) else {}
    if psy.get("behavior_by_context"):
        sheet["behavior"] = psy["behavior_by_context"][:8]     # watched, not confided
    if author:
        if core.get("backstory"): sheet["backstory"] = core["backstory"]
        if core.get("notes"):     sheet["notes"]     = core["notes"]
        keep = {k: psy[k][:8] for k in ("moral_shading", "contradictions", "motivations",
                                        "wounds", "moral_lines") if psy.get(k)}
        if keep:
            sheet["psyche"] = keep
        if prof.get("relationships"):                          # this character's ties to the cast
            # `to` เก็บเป็น **id** เพราะมันคือ cross-reference (อยู่ใน TRANSLATE_SKIP_KEYS ด้วย
            # เหตุผลนั้น) — แต่จอเอา `t.to` ไปพิมพ์ตรง ๆ ⇒ ผู้เขียนเห็น slug ดิบ. แปลงตรงชั้นแสดงผล
            # ชั้นเดียว ไม่แตะของที่เก็บ: id สงวน `pc` → ชื่อผู้เล่น, id ของคาสต์ → ชื่อคน.
            _pcm  = H.load_json(db / "PC" / "02_Mental.json")
            _pcnm = ((_pcm.get("profile") or {}).get("name") or _pcm.get("name") or "").strip() \
                    or "ผู้เล่น"      # ⚠️ ไม่ใช้ pov_short_name ตรงนี้ — ดูหมายเหตุที่ตัวมันเอง
            _nm = {n.get("npc_id"): (n.get("name") or n.get("npc_id")) for n in H._load_npcs(db)}
            sheet["ties"] = [{**t, "to": (_pcnm if t.get("to") == H.PC_REL_ID
                                          else _nm.get(t.get("to"), t.get("to")))}
                             for t in prof["relationships"] if isinstance(t, dict)][:10]
        for k in ("goal", "intent", "knowledge"):
            if prof.get(k):
                sheet[k] = prof[k]
        plan = prof.get("plan") or []
        if plan:
            sheet["plan"]      = plan
            sheet["plan_meta"] = [H._plan_meta_at(prof, i) for i in range(len(plan))]
            sheet["plan_step"] = max(0, min(int(prof.get("plan_step", 0) or 0), len(plan) - 1))
            sheet["blocked"]   = int(prof.get("blocked_count", 0) or 0)
            # 🩸 2026-09-04-drawer · ช่องนี้เคยมีอยู่เฉพาะฝั่ง *การ์ด* (`api_npcs`) ทั้งที่ตัววาด
            #    `steps()` ตัวเดียวกันเป็นคนวาดทั้งสองที่ ⇒ กางแฟ้มดูแผน แล้วเวลาที่ใช้ไปหายเกลี้ยง
            #    เจอตอนจะย้ายบล็อกแผนออกจากการ์ดพอดี — ถ้าย้ายก่อนเติม ของจะหายไปทั้งสองที่
            # ⚠️ นิพจน์ต้องเป็น **ข้ามวัน** `day*1440+minute` ตัวเดียวกับที่ `api_npcs` ใช้ และ
            #    ตัวเดียวกับที่ `plan_step_clock` ถูกประทับไว้ — นี่คือรอย R3 ของรอบเคาน์ดาวน์เป๊ะ
            #    (เคยใช้ `clock_minutes()` เปล่า ๆ ซึ่งเป็นเวลาของวัน 0-1439 แล้วผิด 100% ทุกแคมเปญ
            #     ที่ `game_day ≥ 1`) ⇒ คัดลอกนิพจน์ ไม่ใช่คิดใหม่
            _sheet_now_min = absolute_minutes(idx)
            sheet["plan_spent"] = max(
                0, _sheet_now_min - int(prof.get("plan_step_clock", _sheet_now_min) or _sheet_now_min))
        _pdone_sheet = [d for d in (prof.get("plan_done") or []) if isinstance(d, dict)]
        if _pdone_sheet:
            sheet["plan_done"] = _pdone_sheet[-H.PLAN_DONE_KEEP:]
        for k in ("todo", "todo_done"):
            if prof.get(k):
                sheet[k] = prof[k]
        # 🗓️ P3 · ตารางกิจวัตร — เจ้านายเลือกเอาเข้ามา 2026-09-04. เครื่องถือไว้ครบทุกใบตั้งแต่ P5
        #    (`apply_routine`) และแจกให้ผู้เล่าอยู่ทุกเทิร์น แต่ **ไม่เคยถูกส่งมาที่จอเลยสักครั้ง**
        #    ⇒ รอย "กลไกครบ ไม่มีตัวป้อน" ในรูปที่ตรงที่สุด: ไม่มีใครส่ง จอจึงไม่มีอะไรให้วาด
        # 🔑 อยู่ใน *แฟ้ม* ไม่ใช่บนการ์ด — เป็นของอ้างอิงที่เปิดดูเมื่อสงสัย ไม่ใช่ของที่สแกนทุกเทิร์น
        #    (การ์ดตอบว่า "ตอนนี้เขาทำอะไร" ซึ่ง `todo_now`/`plan_step` ตอบอยู่แล้ว)
        _rt = prof.get("routine")
        if isinstance(_rt, dict) and (_rt.get("by_part") or _rt.get("wake") or _rt.get("sleep")):
            sheet["routine"]     = _rt
            # ผู้เขียนเขียนเอง หรือ AI เดาให้ — คนละน้ำหนักในสายตาคนอ่าน จึงต้องบอก ไม่ใช่ให้เดา
            sheet["routine_src"] = str(prof.get("routine_src") or "")
    # ── the bond: what these two have actually been through ───────────────────────────────
    if bond:
        b = {}
        if bond.get("text"):           b["text"]    = bond["text"]
        if bond.get("open_threads"):   b["threads"] = [str(x) for x in bond["open_threads"]][:6]
        for k in ("encounters", "first_met_turn", "covered_turn"):
            if bond.get(k) is not None:
                b[k] = bond[k]
        if b:
            sheet["bond"] = b
    # ── the body, on the same terms the drawer shows it ───────────────────────────────────
    # Clothing/posture run in every campaign (`bonded`, not `deep`) — the visible layer is not a
    # mature field; only the arousal reading that rides with it is.
    if bonded or (isinstance(prof.get("now"), dict) and prof.get("now")):
        nw = H.npc_now(prof)
        body = {"dress": H.dress_state_of(nw), "outfit": nw["outfit"]}
        for k in ("posture", "removed_at", "outfit_desc"):
            if nw.get(k):
                body[k] = nw[k]
        if _mature_on and int(nw.get("arousal", 0) or 0):
            body["arousal"] = int(nw["arousal"])
        sheet["body"] = body
    # ── the bond record: ladder + what they said out loud. Every campaign (see api_npcs). ──
    if bonded:
        sheet["stage"] = rel.get("stage", H.REL_STAGES[0])
        for k in ("consent", "consent_note"):
            if rel.get(k):
                sheet[k] = rel[k]
        if rel.get("boundaries"):
            sheet["boundaries"] = list(rel["boundaries"])[:8]
    # ── the mature half proper: the act ledger and everything derived from it ──────────────
    if deep:
        # The ledger as a TABLE. `grade` is derived here and nowhere stored (acts_grade), which is
        # the rule for anything that is a conclusion rather than a fact — it existed unused until
        # now precisely so this screen and any later skill work would read the same definition.
        _acts = H.acts_of(rel)
        if _acts:
            sheet["acts"] = [
                {"key": k,
                 "give":  H.acts_count(rel, k, "g"),
                 "take":  H.acts_count(rel, k, "r"),
                 "total": H.acts_count(rel, k),
                 "grade": H.acts_grade(H.acts_count(rel, k)),
                 # ความชำนาญ = her side only, plus whatever her sheet said she could already do.
                 # `seed` is shown separately so the screen can never be read as claiming the pair
                 # did something they did not — it is her history, not their ledger.
                 "seed":  int(H.skill_seed_of(rel).get(k, 0) or 0),
                 "skill": H.skill_count(rel, k),
                 "skill_grade": H.acts_grade(H.skill_count(rel, k))}
                # 🔑 `skill_count` is in the test because as of 2026-08-30 it no longer derives
                # from the other two: a channel can hold finishes with no contact row behind it,
                # since _apply_finish runs SEPARATELY from _apply_acts precisely because the
                # Auditor omits acts on about a quarter of turns. Asking the old question here
                # would have let the one number this card is now built on go unrendered — the
                # "กลไกครบ ไม่มีตัวป้อน" trace in its reversed form, where the value exists and
                # nothing draws it. Measured: 0 channels in the real saves today, and that is luck
                # rather than design — every finish so far happened to land on a reported turn.
                for k in H.ACT_KEYS
                if H.acts_count(rel, k) or H.skill_seed_of(rel).get(k) or H.skill_count(rel, k)
            ]
        if rel.get("firsts"):
            sheet["firsts"] = dict(rel["firsts"])
        # สมุดที่โชว์ — สองบรรทัดแทนตาราง (เจ้านายเคาะ 2026-08-14) · ดู finish_summary
        # ส่งคู่ไปกับ `acts`/`firsts` ที่ยังอยู่ครบ ไม่ใช่แทนที่มัน: ตัวนับดิบยังเป็นของกลไก
        # (เสียง · บันไดขั้น · ตัวคูณความไว) จอเป็นฝ่ายเลือกว่าจะวาดอันไหน
        _fs = H.finish_summary(rel)
        if _fs["times"] or _fs["first"]:
            sheet["finish_summary"] = _fs
        if rel.get("encounters"):  sheet["encounters"] = int(rel["encounters"])
        if rel.get("first_turn") is not None: sheet["first_turn"] = rel["first_turn"]
        # ── v5 · the detail layer (เจ้านายออกแบบ 2026-08-08) ──────────────────────────────────
        # "จำนวนครั้ง … นับเป็นตัวเลข/วันในเกม". Derived here rather than stored: the count is
        # already in `acts` and the day the pair started is already in `firsts`, so a rate is a
        # division, and a stored copy of it would be a second thing that can go stale.
        _today = H.clock_day(H.load_json(db / "Index" / "Turn_Index.json") or {})
        if _acts:
            for row in sheet.get("acts", []):
                _first = (rel.get("firsts") or {}).get(row["key"]) or {}
                _d0 = _first.get("day")
                if isinstance(_d0, int):
                    _span = max(1, _today - _d0 + 1)
                    row["days"] = _span
                    row["per_day"] = round(row["total"] / float(_span), 2)
        # "สเตตัส เจอกัน ให้นับตัวเลขเช่นกัน แต่เป็นเวลาในเกม" — the count of scenes was already
        # here as `encounters`; this is the other axis, in whole in-game hours because minutes on a
        # screen read as noise.
        if rel.get("met_minutes"):
            sheet["met_hours"] = round(int(rel["met_minutes"]) / 60.0, 1)
        # ── v6 · the finish ledger (เจ้านายเคาะ 2026-08-09) ───────────────────────────────────
        # Sent as its own list rather than folded into `acts`, because the two count different
        # events and a screen that stacked them would be inviting the reader to add a column of
        # contacts to a column of climaxes. Same /day derivation, off `fin_firsts`.
        _fin = rel.get("finish") if isinstance(rel.get("finish"), dict) else {}
        if _fin:
            rows = []
            for k in H.FIN_KEYS:
                try:    n = int(_fin.get(k, 0) or 0)
                except (TypeError, ValueError): n = 0
                if not n:
                    continue
                row = {"key": k, "total": n, "grade": H.acts_grade(n)}
                _d0 = ((rel.get("fin_firsts") or {}).get(k) or {}).get("day")
                if isinstance(_d0, int):
                    _span = max(1, _today - _d0 + 1)
                    row["days"] = _span
                    row["per_day"] = round(n / float(_span), 2)
                rows.append(row)
            if rows:
                sheet["finish"] = rows
        if rel.get("her_peaks"):
            try:    sheet["her_peaks"] = int(rel["her_peaks"])
            except (TypeError, ValueError): pass
    # ── the interior. AUTHOR VIEW ONLY, and deliberately: what a body responds to is not something
    # a character has told anyone, and the whole two-view split exists to keep the reader from
    # seeing through people they have not actually read yet.
    # Hangs off `bonded`, NOT `deep`: desire/fear/resentment/compliance/liking run in every campaign
    # (เจ้านายเคาะ 2026-07-31), so nesting them under the mature gate would have swung this round's
    # fix straight past the target and blanked the panel for an ordinary save.
    if bonded and author:
        prof_now = H.load_json(db / "NPCs" / H._safe_name(npc_id) / "Profile.json")
        sheet["hidden"] = {
            "desire":     int(rel.get("desire", 0) or 0),
            "fear":       int(rel.get("fear", 0) or 0),
            "resentment": int(rel.get("resentment", 0) or 0),
            "compliance": H.compliance_of(rel),
            # `liking` ไม่อยู่ที่นี่แล้ว — ขึ้นไปอยู่ชั้นบนใต้ `if author` (ดูหมายเหตุตรงนั้น).
            # ประตูเท่าเดิม สำเนาเดียวเท่าเดิม ต่างแค่ไม่ต้องรอ `bonded`
            # How far each pooled axis has got toward its NEXT point, 0-100. The bank itself
            # is meaningless on a screen (its scale changes with the band), the fraction is
            # not — and this is the one thing the old brake could never show: at 88 it was
            # not "almost there", it was "nothing is happening and nothing will".
            "pool_pct":   H._pool_pct(rel),
        }
        # แกนของชั้นผู้ใหญ่ เฉพาะที่ที่ลู่นั้นเดินอยู่จริง.
        # (สิบสามจุดกับความชำนาญย้ายขึ้นไปอยู่ใต้ `if author` แล้ว 2026-08-24 — ดูหมายเหตุตรงนั้น)
        if deep:
            for _f in H.MATURE_ONLY_AXES:
                sheet["hidden"][_f] = int(rel.get(_f, 0) or 0)
        # ── สถานะพิเศษ · the words the MODEL is reading, on the screen for once ─────────────────
        # Everything above is the integer the engine keeps. Since 2026-08-09 the model is not
        # sent any of those: it is sent bands and a composite (status_words), and NOTHING in
        # the UI ever showed them — so the panel and the Narrator have been describing the same
        # bond in two different vocabularies, and only one of them was the one in play.
        # Derived, never stored, for the same reason `compliance` and `grade` are: a conclusion
        # with a home of its own is a conclusion that can drift from what produced it.
        # Author view only, and that is not a formality — the composite speaks for `submission`
        # and `mindbreak`, so a player-view copy would leak the interior the whole split exists
        # to keep. It sits inside the `if author` block that already holds those numbers.
        # Gated on status_mode as well: with the switch off the engine sends figures, and a
        # panel still showing words would be reporting a layer that is not running.
        # …and on the mature switch, through the SAME two helpers the model-facing bar uses
        # (status_bar_fields / status_words(mature=)) rather than a second filter written here —
        # a panel and a prompt describing one bond by two different rules is the bug this whole
        # status layer was built to end.
        if H.status_mode(H.effective_cfg(H.load_cfg(), db)):
            _combo, _covers = H.status_combo(rel, _mature_on)
            sheet["hidden"]["status"] = [w for w in
                                         H.status_words(rel, H.status_bar_fields(_mature_on),
                                                      rel.get("mv") or {}, _mature_on) if w]
            if _combo:
                sheet["hidden"]["combo"]        = _combo
                sheet["hidden"]["combo_covers"] = _covers
            # ความชำนาญ, as the bar states it: one channel, the strongest, silent at zero.
            _sk_key, _sk_n, _sk_word = H.skill_top(rel)
            if _mature_on and _sk_word:
                sheet["hidden"]["skill_top"] = {"key": _sk_key, "n": _sk_n, "word": _sk_word}
    return jsonify({"ok": True, "npc": sheet})
