"""The Auditor call and its briefing

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
import hashlib
import json
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
def call_auditor(player_input: str, most: str, state: dict,
                 history: str, sec: dict, flags: dict,
                 due_events: list = None, active_events: list = None,
                 prior_error: str = "", cross_ref: str = "", cfg: dict = None,
                 intake: bool = True, index: dict = None) -> dict | None:
    """`index` is the turn/clock ledger, read ONLY to ask whether this campaign has a real calendar
    yet — see story_date_directive. Appended last and defaulting to None so every existing caller
    keeps working: adding a parameter in the MIDDLE of a signature is what broke the positional
    callers in the card-lane round, and this file has one such scar already.

    `intake=False` suppresses the countdown turn directive. The authored-opening lane passes it:
    that call harvests a scene the author WROTE as the starting situation, is forced to
    pacing="observation", and is told there is no player turn yet — so a clock started there would
    be one nobody set running. Every ordinary play turn leaves it on."""
    geo  = state["geography"]
    laws = [l for l in state["laws"].get("laws", []) if l.get("is_active", True)][-25:]  # bounded working window
    pol = state.get("politics", {}); eco = state.get("economy", {}); tech = state.get("tech", {})
    def _npc_brief(x):
        # deadstate: คนตายยังอยู่ในโรสเตอร์ของ Auditor ได้ (เขาเป็นส่วนหนึ่งของเรื่อง) แต่ทุกช่องที่
        # ถามว่า *ตอนนี้* เขาเป็นยังไง — mood, goal, แผน, คิวงาน, อยู่ห่างมากี่นาที — ไม่มีคำตอบ
        # ⇒ เหลือบรรทัดเดียว: เขาคือใคร และตายเมื่อไหร่. ลดโทเคนไปในตัว (สตริงนี้อ้วนที่สุดในพรอมต์
        #   Auditor) แต่เหตุผลหลักคือ *ความถูกต้อง* ไม่ใช่ราคา
        if H.is_dead_row(x):
            _lt = x.get("life_turn")
            _dead_bit = f"|เสียชีวิตแล้ว (T{_lt})" if isinstance(_lt, int) else "|เสียชีวิตแล้ว"
            return (f"{x.get('npc_id')}({x.get('name') or x.get('descriptor','?')}{_dead_bit}"
                    f"|{x.get('descriptor','')})")
        r = x.get("relationship", {}) or {}
        # Per-NPC plan: show the step being enacted (+ the next) so the Auditor advances/revises
        # the stored plan instead of reinventing intent from scratch each turn.
        _pl, _pi = x.get("plan") or [], int(x.get("plan_step", 0) or 0)
        plan_bit = ""
        if _pl:
            _pi = max(0, min(_pi, len(_pl) - 1))
            _m = H._plan_meta_at(x, _pi)
            plan_bit = f"|plan(step {_pi+1}/{len(_pl)},{_m.get('scale','beat')}):{_pl[_pi]}"
            if _m.get("waits_for"):                       # a gated step: patience with a trigger
                plan_bit += f"|waits_for:{_m['waits_for']}"
            if _pi + 1 < len(_pl):
                plan_bit += f"|next:{_pl[_pi+1]}"
        _td = x.get("todo") or []                         # short-term tier: what they are busy with
        if _td:
            plan_bit += "|todo:" + " / ".join(_td[:H.TODO_PROMPT_MAX])
        _dn = x.get("todo_done") or []                    # finished offscreen while the PC was away
        if _dn:
            plan_bit += "|finished_while_away:" + " / ".join(_dn[:H.TODO_DONE_KEEP])
        # NOT in the scene, and how long in story time. Silent for everyone who IS here, so an
        # ordinary two-hander pays nothing — and its absence is itself the signal that they are here.
        _aw = (state.get("npc_away") or {}).get(x.get("npc_id"))
        if _aw:
            plan_bit += f"|away:{H.fmt_away(_aw)}"
        return (f"{x.get('npc_id')}({x.get('name') or x.get('descriptor','?')}"
                f"|known:{x.get('name_known')}|mood:{x.get('mood','') or '?'}"
                f"|rel:{r.get('rel_type','neutral')}|trust:{r.get('trust',H.REL_NEUTRAL)}|aff:{r.get('affection',H.REL_NEUTRAL)}"
                f"|goal:{x.get('goal','') or '?'}{plan_bit}|knows:{x.get('knowledge','')})")
    npc_roster = "; ".join(_npc_brief(x) for x in state.get("npcs", []) if isinstance(x, dict)) or "none"
    # 🔑 Stamped with the turn each was learned (2026-08-21). Sent bare, a fact reads as timeless
    # truth: "สไปเดอร์เกิร์ลหมดสติ" was fed to the Narrator for 85 turns after she woke up, and the
    # Narrator obeyed it because nothing in the line said when it was true. `now` lets the reader see
    # the age. Legacy unstamped facts (every save before this date) simply carry no marker.
    _kf  = [f for f in (state.get("mental", {}).get("known_facts") or []) if H.fact_text(f)][-12:]
    facts = [(f"{H.fact_text(f)} [T{H.fact_turn(f)}]" if H.fact_turn(f) is not None else H.fact_text(f))
             for f in _kf]
    known_facts = " · ".join(facts) or "none"
    # 🩸 The Narrator was handed the DESCRIPTION alone and never the NAME — so two houses described
    # in similar words were, to it, the same place, which is why replayed turns moved the scene home
    # and then named the wrong house. The name (and what contains it) is the cheap half of the fix.
    # 💰 ลำดับของ `world_ctx` = เรื่องเงิน (2026-09-06)
    #    DeepSeek แคชพรีฟิกซ์ที่ตรงกันจากไบต์แรก และแคชเป็นบล็อกละ 64 โทเคน
    #    เดิม: [หัวนิ่ง 71 ch] → [โรสเตอร์ NPC ที่ขยับทุกเทิร์น] → … → [Canon 32,579 ch]
    #    ⇒ ไบต์นิ่งก่อนของที่ขยับมีแค่ 71 ch ≈ 23 tok = **สั้นกว่าหนึ่งบล็อก ⇒ เครดิตแคช 0 เป๊ะ**
    #      ซึ่งอธิบายว่าทำไม `auditor.cache_hit` ค้างที่ system prompt ทุกคอลมาตลอด
    #    ตอนนี้: [Era|World|Tech|Ref] → [Canon] → [Location|Reputation|Economy] → [โรสเตอร์] →
    #            [PC_known_facts] → [ของที่ขยับที่เหลือ]
    #    🔑 **เนื้อเท่าเดิมทุกไบต์ ป้ายเท่าเดิมทุกป้าย ต่างแค่ลำดับ** — คู่กับ render_canon ที่เลิก
    #       สลับลำดับเมื่อไม่มีใครถูกตัด ทำให้ก้อนหน้าของพรอมต์นี้นิ่งจริงข้ามเทิร์น
    #
    # 🩸 รอบสอง (วัดจากการเล่นจริง T92-T107 ด้วย `auditor_blocks`): `Location:` เคยอยู่หน้าสุด
    #    ⇒ **ทุกครั้งที่ตัวละครย้ายห้อง ไบต์แรกเปลี่ยน แล้วก้อน canon 32,579 ch ที่อยู่ข้างหลัง
    #    ถูกทิ้งทั้งก้อน** ต้องอุ่นแคชใหม่ ~2 เทิร์น (T99 ย้ายไปห้องครัว ⇒ hit 24,064 → 4,352)
    #    7 ใน 28 คอลตกด้วยเหตุนี้ · `canon`/`system` เองนิ่งสนิททุกคอล
    #    ⇒ หัวนิ่งเหลือเฉพาะของที่ **ไม่มีวันขยับระหว่างเล่น**: Era · World · Tech · Ref
    #    ⚠️ `Location:` ยังอยู่ **ก่อนโรสเตอร์และก่อน most_current** และยังมีป้ายเดิม — ที่มันอยู่
    #       หน้าสุดแต่เดิมเป็นเพราะบั๊ก "บ้านสองหลังบรรยายคล้ายกันจนเป็นหลังเดียว" ซึ่งแก้ด้วยการ
    #       *มีชื่อห้อง* ไม่ใช่ด้วย *ตำแหน่งในสตริง*
    _wc_head = (
        f"Era: {state['history'].get('era','')} | "
        f"World: {state['history'].get('world_name','')} | "
        f"Tech: {tech.get('tech_level','')} | "
        f"Ref: {(state['history'].get('web_context','') or 'none')[:600]}"
    )
    _wc_moving = (
        f"Location: {H.location_line(geo)} | "
        f"Reputation: {pol.get('pc_reputation',{})} | "
        f"Economy: {eco.get('economic_state','')}"
        + (f" — {eco['market_notes'].replace(' | ', ' · ')}" if eco.get("market_notes") else "")
    )
    # Sized from the SECONDARY model's own window — the two cores can be different models with very
    # different context, and the Auditor used to be handed flat numbers derived from neither.
    # ONE answer, used by the budget below and the prompt further down. Deriving it twice is the
    # bug this variable exists to make impossible (see card_lane_live).
    _live = H.card_lane_live(cfg or {}, flags)
    _bud = H.context_budgets(sec, cfg or {}, "auditor", H.context_demand(state=state), live_turn=_live)
    # scene-weighted too (see render_canon): the player's line plus the recent-turn digest it follows
    canon = H.render_canon((state.get("worldbook") or {}).get("entries", []), _bud["canon"],
                         ((player_input or "") + "\n" + (history or "")).strip())
    world_ctx = _wc_head + (" | Canon (authoritative world facts):\n" + canon if canon else "")
    _stable_head_chars = len(world_ctx)                    # ไบต์ที่ตั้งใจให้นิ่งข้ามเทิร์น
    world_ctx += (f" | {_wc_moving} | NPCs: {npc_roster} | "
                  f"PC_known_facts: {known_facts}")
    # 📏 (2026-09-06) Sizes only — mirrors `narrate_blocks` so the Auditor's prompt can be measured
    # the same way the Narrator's already is. The Narrator has had a per-block size/prefix line since
    # July; the Auditor never did, which is why "the Auditor's cache_hit is pinned at the system
    # prompt" sat unexplained for six weeks. Nothing here changes a byte that is sent.
    # `head_v` = รุ่นของ *องค์ประกอบ* หัวนิ่ง — ไม่ใช่ของโค้ดทั้งไฟล์
    #   1 = Location อยู่ในหัวนิ่ง (09-06 รอบแรก) · 2 = Location ย้ายไปฝั่งที่ขยับ (09-06 รอบสอง)
    #   มีไว้ให้ฮาร์เนส A/B พิสูจน์เชิงพฤติกรรมได้ว่าเซิร์ฟเวอร์อยู่บนโค้ดของแขนไหนจริง
    _wseg = {"head_v": 2, "head_before_roster": _stable_head_chars, "roster": len(npc_roster),
             "moving": len(_wc_moving), "known_facts": len(known_facts),
             "canon": len(canon or ""), "head_total": len(world_ctx)}
    prov = state.get("provisional") or []                  # Chrysalis Phase 2: let the Auditor confirm/contradict
    if prov:
        digest = "; ".join(f"[{e.get('id')}] {e.get('text','')}" for e in prov[-20:] if isinstance(e, dict))
        if digest:
            world_ctx += (" | Provisional (UNCONFIRMED facts — in canon_review.confirm put ids the scene "
                          "restates/is consistent with, .contradict put ids it conflicts with):\n" + digest)
    kc = state.get("known_cast") or ""
    if kc:
        world_ctx += (" | KnownCast (author-built characters that EXIST in this world but are NOT in the "
                      "current scene — you MAY bring one in when the scene naturally calls for it; reuse "
                      "their npc_id, never invent a duplicate):\n" + kc)
    _nud = state.get("npc_nudges") or []                  # engine free-will nudges (TIME_GAP)
    if _nud:
        world_ctx += (" | NPCBeat (engine nudges — reflect them in npc_profiles intent/plan_progress "
                      "THIS turn): " + "; ".join(_nud))
    if prior_error:                                       # V7-style error recovery: steer a correction
        world_ctx += (f" | PriorTurnError: {prior_error} — the previous turn was flagged for this; "
                      f"steer the scene to correct it and do not repeat it")
    if cross_ref:                                         # raw author drafts from the World/Character build tabs —
        world_ctx += (" | CrossModeDrafts (RAW notes the author wrote in the build tabs — reference for "
                      "continuity; NOT authoritative canon, do not auto-write unless the scene confirms):\n"
                      + cross_ref)
    # B4 (phase 1.5, gated): reorder the Auditor's fields for DeepSeek prefix caching when the toggle is on.
    _stable = H._profiles.stable_prefix(sec.get("model", "")) and bool((cfg or {}).get("cache_prefix_order", False))
    user_msg = json.dumps(H._auditor_user_fields(
        player_input, most, laws, world_ctx, history, flags,
        due_events or [], active_events or [], stable=_stable,
        turn_directive="\n".join(d for d in (
            (H.event_intake_directive(cfg) if intake else ""),
            (H.knowledge_review_directive(state, cfg) if intake else ""),
            # NOT gated on `intake`. That flag means "no countdown may start on this turn", which is
            # true of the authored opening — a clock set running there is one nobody started. Dating
            # the world is the opposite kind of act: the opening scene is where a world is
            # established, and it is the single best turn to ask. Measured across live runs, turn 0
            # is where the model volunteers a date when it volunteers one at all.
            H.story_date_directive(index, cfg),
        ) if d)), ensure_ascii=False)

    _sys_msg = H.core_prompt("Auditor", H.mature_on(cfg), cfg, _live)
    # 📏 (2026-09-06) `auditor_blocks` — the Auditor's answer to `narrate_blocks`. Sizes + a
    # cumulative prefix hash per segment, in the order the bytes actually leave here, so the same
    # ruler can say WHERE this prompt's shared prefix ends. `world_ctx` is one string by the time it
    # is serialised, so the segments inside it are recorded as lengths at the points they were
    # appended — that is enough to price a reorder before doing one.
    try:
        _wseg.update({"tail_of_world_ctx": len(world_ctx) - _wseg["head_total"],
                      "system": len(_sys_msg), "user_msg": len(user_msg),
                      "most": len(most or ""), "laws": len(str(laws or "")),
                      "history": len(history or ""), "stable_order": bool(_stable)})
        # แฮชสะสม **ของเนื้อจริง** ตามลำดับไบต์ที่ออกไป — ไม่ใช่แฮชของขนาด
        # (แฮชของขนาดจะบอกว่า "นิ่ง" ทั้งที่ข้อความข้างในเปลี่ยนไปคนละเรื่อง = ยามที่ไม่มีทางตก)
        _pfx, _ph = hashlib.sha1(), {}
        for _k, _txt in (("system", _sys_msg),
                         ("head_before_roster", world_ctx[:_wseg["head_before_roster"]]),
                         ("roster", npc_roster),
                         ("world_ctx_all", world_ctx)):
            _pfx.update(_txt.encode("utf-8"))
            _ph[_k] = _pfx.hexdigest()[:12]
        _ph["canon_text"] = hashlib.sha1((canon or "").encode("utf-8")).hexdigest()[:12]
        H.record_call_timing({"tag": "auditor_blocks", "turn": int((index or {}).get("current_turn", 0) or 0),
                            "blocks": _wseg, "hash": _ph})
    except Exception as e:                                  # telemetry must never break a turn
        _swallow("auditor.blocks", e)
    payload = {
        "model": sec["model"], "temperature": 0.1,
        "messages": [
            {"role": "system", "content": _sys_msg},
            {"role": "user",   "content": user_msg},
        ],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    headers = {"Authorization": f"Bearer {sec['api_key']}"} if sec.get("api_key") else {}

    return H._chat_json(sec["url"], payload, headers, timeout=78, retries=2, tag="auditor",  # 1.3 min: slow models (e.g. WizardLM) can take 30–70s/turn
                      deadline=float((cfg or {}).get("auditor_deadline", H.AUDITOR_DEADLINE) or 0) or None,
                      valid=lambda o: isinstance(o, dict) and H._REQUIRED.issubset(o.keys()))

# ─── Verify: Auditor checks the Narrator (V7-style [E]) ──────────────────────

_VERIFY_REQUIRED = {"error_code", "severity"}

def verify_narration(narrator_text: str, state: dict, sec: dict,
                     auditor_out: dict = None, player_input: str = "") -> dict | None:
    """Post-narration consistency pass: the Auditor (logic core) checks the
    Narrator's prose against canonical state and returns an error_code/violations.
    Non-blocking — the engine records the result; it never rewrites the prose.
    Verify_v2: also receives the turn's INTENT (player command + planned scene) so a
    player-driven move is not mistaken for a contradiction; currency is in canon."""
    if not (narrator_text or "").strip():
        return None
    geo  = state.get("geography", {})
    npc_facts = "; ".join(
        f"{n.get('npc_id')}(name_known:{n.get('name_known')}|knows:{n.get('knowledge','')})"
        for n in state.get("npcs", []) if isinstance(n, dict)
    ) or "none"
    laws = [l.get("law_id", "?") for l in state.get("laws", {}).get("laws", []) if l.get("is_active", True)]
    inv_obj = state.get("inventory", {})
    inv  = "|".join(i.get("id", i.get("name", "?")) for i in inv_obj.get("items", [])) or "none"
    canon = {
        "location":    geo.get("current_location", {}).get("description", "")
                       or geo.get("current_location", {}).get("name", ""),
        "npc_facts":   npc_facts,
        "active_laws": laws,
        "inventory":   inv,
        "currency":    inv_obj.get("currency", 0),
    }
    brief  = (auditor_out or {}).get("directors_briefing", {}) or {}
    intent = {
        "player_action": brief.get("player_last_action") or (player_input or ""),
        "scene_intent":  brief.get("scene_context", ""),
    }
    user_msg = json.dumps({"narrator_text": narrator_text[:4000], "canon": canon, "intent": intent},
                          ensure_ascii=False)
    payload = {
        "model": sec["model"], "temperature": 0.1,
        "messages": [
            {"role": "system", "content": read_prompt(H.PROMPTS/"Auditor"/"Verify_v2.txt")},
            {"role": "user",   "content": user_msg},
        ],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    headers = {"Authorization": f"Bearer {sec['api_key']}"} if sec.get("api_key") else {}
    return H._chat_json(sec["url"], payload, headers, timeout=20, retries=1, tag="verify",
                      valid=lambda o: isinstance(o, dict) and _VERIFY_REQUIRED.issubset(o.keys()))


# ─── Second pass: the labels the main Auditor does not send ──────────────────────────────────
# เจ้านายเคาะ 2026-08-01. The 40-value sweep (2026-07-31) found the NPC half of the state engine
# inert — desire, fear, the relationship ladder and the cast's arousal meter never moved in 29
# turns of real play — and proved the cause was not the engine and not the prompt: the machine
# applied every label it was given, and asked the SAME question on its own, DeepSeek answered it
# 3/3 (Grok 0/3, so no model swap fixes this). What differs in play is the shape of the job: one
# call must fill ~25 fields at once, and these small ones fall out of a crowded answer.
#
# So they get their own call, built to match the probe that scored 3/3 — a small dedicated prompt
# instead of the 37k Core, and a user message of just this scene rather than the world. It runs
# AFTER the narration for two reasons: it can then judge the scene that was actually written
# rather than guessing from the player's input, and the player is reading while it thinks, so it
# costs them no waiting.
#
# It is a GAP FILLER, never an override: a field the main Auditor did send is left exactly as the
# first pass set it (see apply_npc_labels). A turn where the first pass behaved is therefore
# byte-identical with this feature on or off, and there is never a second writer for one value.
NPC_LABEL_MOVES = ("desire_move", "fear_move", "arousal_move", "stage_move",
                   "trust_move", "affection_move",     # the last two: เจ้านายเคาะ 2026-08-01
                   # v5, 2026-08-08 · `corruption_move` เข้ามาสมทบ 2026-08-14 หลังพบว่าที่มันเคย
                   # ถูกกันไว้เพราะ "โมเดลไม่ส่ง" นั้น วัดตอนที่พรอมต์ไม่เคยเอ่ยถึงมันเลยสักบรรทัด
                   # (ดูบล็อก REL_LABEL_FIELDS) — ตอนนี้สอนแล้ว จึงถามได้
                   "liking_move", "submission_move", "shame_move", "mindbreak_move",
                   "corruption_move")

def rel_label_mode(cfg: dict) -> bool:
    """Are trust/affection engine-held (moved by label) rather than model-held (a figure)?

    ON (default) the number the main Auditor sends for them is IGNORED and the second pass moves
    them with the same ขึ้น/ลง labels every other bond field already uses. OFF restores the original
    write path exactly — the prompt is untouched either way, so the Auditor still reports the two
    figures and flipping this back is a true revert, not an approximation of one."""
    return bool((cfg or {}).get("rel_label_mode", True))

def body_label_mode(cfg: dict) -> bool:
    """Is the VISIBLE layer — what is worn and how people are arranged — owned by the second pass?

    ON (default) the outfit slots, posture and removed_at the main Auditor sends are dropped on a
    real story turn and the second pass writes them from the finished prose instead. OFF restores
    the first pass as the only writer, exactly as before. As with rel_label_mode the prompts are
    untouched either way, so flipping this back is a true revert rather than a near one.

    Measured on the campaign that prompted it (`ไปเรื่อยๆ` T103-T111, 2026-08-01): the first pass
    re-sent an identical `posture` on 9 of 9 turns — including the turn whose narration put one
    character on her knees and the other standing — and walked two outfit slots BACKWARDS from
    removed to displaced. Both are the crowding this second pass already exists to answer: the
    visible layer is a handful of optional keys at the end of a 25-field schema, and it loses."""
    return bool((cfg or {}).get("body_label_pass", True))

def loc_label_mode(cfg: dict) -> bool:
    """May the second pass fill in a move the first pass did not report?

    Gap-fill only, never an override: a location_update the main Auditor sent stands untouched.
    Same campaign, same turns — the scene walked from a bedroom into a bathroom and stayed there
    for seven turns while `location_update` came back empty on all nine, so the tracker went on
    naming the bedroom and every posture and removed_at anchored to furniture in the wrong room."""
    return bool((cfg or {}).get("loc_label_pass", True))

BODY_R1_KEYS = ("outfit", "posture", "removed_at")     # what the second pass takes over

def strip_round1_body(auditor_out: dict, play_turn: bool, cfg: dict) -> None:
    """Drop the visible-layer keys from pass ONE's output, in place, on a real story turn.

    Not a wipe of `body`/`appearance_updates`: `arousal` stays (it is a bond label the second pass
    only ever gap-fills), and so do outfit_desc, grooming and position_with, which pass one reports
    perfectly well. Only the three keys the second pass takes over are removed.

    `play_turn` is the whole safety story. A PAUSED turn is the author editing their cast by hand —
    "she is kneeling now", "put his coat back on" — and the second pass does not run then, so
    stripping there would leave the visible layer with NO writer at all. It is the same line
    apply_npcs already draws with `frozen`, and the same mistake the rellabels round made once by
    blocking a value everywhere instead of only where a replacement exists."""
    if not play_turn or not body_label_mode(cfg) or not isinstance(auditor_out, dict):
        return
    au = auditor_out.get("appearance_updates")
    if isinstance(au, dict):
        for k in BODY_R1_KEYS:
            au.pop(k, None)
    for p in ((auditor_out.get("directors_briefing") or {}).get("npc_profiles") or []):
        if isinstance(p, dict) and isinstance(p.get("body"), dict):
            for k in BODY_R1_KEYS:
                p["body"].pop(k, None)
            if not p["body"]:
                p.pop("body", None)
