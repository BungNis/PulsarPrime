"""V2Host: what web/v2 asks of the app; the v2 turn stream

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import Response
from flask import g
from flask import jsonify
from pathlib import Path
import hashlib
import json
import threading
import time
from web.engine.clock import absolute_minutes
from web.engine.clock import apply_pacing as apply_date
from web.engine.clock import parse_player_timeskip_ex
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ─── v2 phase 2 · the host the v2 turn runs against (web/v2/turn.py never imports this file) ──────
# Every v1 service the new turn reuses — snapshot/undo, the clock gate, the recall finder, the model
# transport, log_turn, the Tagger — is handed over here as one small object, so web/v2 stays free of
# Flask and of app.py (phase 1 rule), and a test drives the whole turn with a stub host.
V2_AUDITOR_TIMEOUT = 78        # same ceiling as the v1 Auditor (slow providers take 30-70s) — an IDLE guard only
V2_AUDITOR_BUDGET  = 90        # wall clock for ALL Auditor calls of one turn (first + repair) → then the fallback plan.
                               # 2026-10-02 03:12: DeepSeek trickled keep-alive for 13+ min under timeout=78 and the turn
                               # never ended — the v1 lesson (2026-08-07-hangguard, 526s) the v2 host had not carried over.
V2_NARR_FIRST      = 90        # wall clock until the Narrator's first word; the stream is cut and retried once after
V2_RECALL_CHARS    = 7200      # plan 2.6.2: measured 2026-09-30 — at 3,600 a real snippet (~1,000 ch) filled
                               # the kept block in about one turn → it reset on 22/30 turns and layer B changed
                               # every turn. 7,200 lets it grow append-only through a scene (cached ≈ 2% price).

_FAR_OUT = set()                                          # FARPLACE 12-29 · (save, epoch, name) being asked about right now

class V2Host:
    def __init__(self, db: Path, cfg: dict):
        self.db, self.cfg = Path(db), dict(cfg)
        self.pri, self.sec = H.get_model_info(cfg)
        # 6C ⑤ · the vague-skip numbers come from the world's rule book (skip.json → vague), read by the v1 parser
        # through cfg — every reader (parse_skip · peek_skip · advance_clock) gets the same numbers
        from web.v2 import skipper as _skip
        _vg = _skip.table(self.db).get("vague") or {}
        self.cfg.update({k: v for k, v in (("time_vague_qty", _vg.get("qty")), ("time_bare_skip_min", _vg.get("bare_min")),
                                            ("time_long_skip_min", _vg.get("long_min"))) if v is not None})
        _rd = _skip.table(self.db).get("read") or {}            # TSKIP · the narrating player's numbers (soft · wake · nap)
        self.cfg.update({f"time_{k}": v for k, v in _rd.items() if not k.startswith("_") and k != "about" and v is not None})
        # 2.9 A/B: which [TURN_DIRECTIVE] variant this save runs (none | short | short_forbid). Read off
        # the save's own Meta so a bench run can pin it per test save; unset = none (plan: A/B before on).
        _meta = H.load_campaign_meta(self.db)
        _d = _meta.get("v2_directive")
        if _d:
            self.cfg["v2_directive"] = _d
        # 2.6.4 cache A/B: "recall_b" (recall in layer B, sliding history window) | "anchored" (history
        # window anchored in steps of N so its head stays put for N turns; recall rides at the tail)
        _l = _meta.get("v2_layout")
        if _l:
            self.cfg["v2_layout"] = _l

    # bookkeeping
    def record(self, rec: dict):
        H.record_call_timing(rec)

    def record_blocks(self, who: str, turn: int, msgs: list, blocks: dict):
        """2.6.4 · `v2_blocks`: size per layer + the prefix hash after each system block — A, A+B —
        which is the only number that says whether the provider could serve the cache."""
        run, pfx = hashlib.sha1(), {}
        for i, m in enumerate(msgs):
            run.update((m.get("role", "") + "\x00" + (m.get("content") or "") + "\x01").encode("utf-8"))
            if i < 2:
                pfx["A" if i == 0 else "AB"] = run.hexdigest()[:12]
        H.record_call_timing({"tag": "v2_blocks", "who": who, "turn": turn, "blocks": blocks,
                            "total_chars": sum(len(m.get("content") or "") for m in msgs), "prefix_hash": pfx})

    def save_reasons(self, turn: int, folded: dict):
        from web.v2 import reasons as _rs
        try:
            _rs.save(self.db, turn, folded)
        except Exception as _e:
            _swallow("v2.reasons", _e)

    # turn ledger + clock (Index/Turn_Index.json stays the one turn counter and clock)
    def load_index(self) -> dict:
        return H.load_index(self.db)

    def save_index(self, index: dict):
        H.save_json(self.db / "Index" / "Turn_Index.json", index)

    def abs_min(self, index: dict) -> int:
        return absolute_minutes(index)

    def _calendar_now(self, index: dict):
        """SIAMFIX 12-29 · the world's own months and today's date for the time parser (a skip to "วันที่ 13 มีนาคม")."""
        try:
            from web.v2 import worldcal, routine
            d = worldcal.date_of(self.db, self.abs_min(index) // 1440)
            months = [m for m in routine.calendar(self.db).get("months") or [] if int(m.get("days", 0)) > 0]
            self.cfg["time_calendar"] = {"months": months, "today": {"month": d["month"], "dom": d["dom"], "year": d["year"]}} if "month" in d else None
        except Exception:
            self.cfg["time_calendar"] = None

    def parse_skip(self, text: str, now_clock: int = None):
        self._calendar_now(self.load_index())
        return parse_player_timeskip_ex(text, self.cfg, now_clock=now_clock)   # TSKIP · the hour reads soft/wake lines

    def jump_clock(self, index: dict, ev: dict) -> int:
        """TSKIP T6 · the Auditor's `time` label (receipt-checked) → the same gate a stated skip goes through: the hour it
        lands on (+ the next day), or a length. Returns the minutes moved."""
        tp = {"days": 1} if ev.get("days") else ({"minutes": int(ev["min"])} if ev.get("min") else {})
        m = apply_date({"pacing": "skip", "time_passed": tp, "skip_to": ev.get("to") or ""}, index, self.cfg,
                       player_input="", debt_min=H.clock_debt(self.db))
        if int(index.get("last_debt_paid_min", 0) or 0) > 0:      # SHIPPLAY 12-27 · paid here too — it was charged again next turn
            H.clear_clock_debt(self.db)
        return int(m or 0)

    def advance_clock(self, index: dict, pace: str, size: str, player_input: str, minutes=None) -> int:
        """THE clock gate, once per turn: v1's apply_pacing (the player's stated skip outranks the
        label; `minutes` — the director's own act.min — outranks the size rung; the engine prices
        the ladder only when no number came; last turn's narration debt rides along on a turn that
        spends time — and is cleared only when it was really paid)."""
        payload = {"pacing": pace, "action_scale": size}
        if minutes is not None:                          # NODETIME · an explicit 0 belongs to an observation turn
            payload["action_minutes"] = int(minutes)
        self._calendar_now(index)
        m = apply_date(payload, index, self.cfg,
                       player_input=player_input, debt_min=H.clock_debt(self.db))
        if int(index.get("last_debt_paid_min", 0) or 0) > 0:
            H.clear_clock_debt(self.db)
        return int(m or 0)

    def peek_skip(self, index: dict, player_input: str) -> int:
        """6C · the minutes advance_clock WOULD move for this line — on a copy of the index, nothing written (the size
        decides whether the turn stops for the pre-skip window first)."""
        import copy
        self._calendar_now(index)
        return int(apply_date({"pacing": "skip", "action_scale": "none"}, copy.deepcopy(index), self.cfg,
                              player_input=player_input, debt_min=H.clock_debt(self.db)) or 0)

    def add_minutes(self, index: dict, minutes: int):
        """6A.2 · the machine's travel minutes, through the same gate (midnight carries into the day, the calendar
        moves with it) — never a second clock."""
        from web.engine.clock import clock_advance
        clock_advance(index, minutes=int(minutes), calendar=True)

    def snapshot(self, turn: int):
        H.snapshot_turn(self.db, turn)
        H.turn_open(self.db, turn, getattr(self, "turn_line", ""))      # CRASH 12-29

    def turn_over(self):
        H.turn_close(self.db)

    def restore(self, turn: int):
        H.restore_snapshot(self.db, turn)      # replays the author log + bumps the epoch (phase 0)
        H.bump_plot_generation(self.db)

    # history + recall
    def recent_turns(self, n: int = 3) -> list:
        from web.v2.turn import end_waits                     # CLARITY5 C5 · the same ruler the engine logs `end_wait` with
        return [{"turn": t.get("turn_id", 0), "player": t.get("player_input", ""),
                 "narrator": t.get("narrator_output", ""),
                 # CLARITY5 C5 · how the plan said the turn would end (the last turn's stop is what this turn answers)
                 "end": str((((t.get("auditor_output") or {}).get("v2") or {}).get("plan") or {})
                            .get("beats", {}).get("end") or "").strip(),
                 "end_wait": end_waits(str((((t.get("auditor_output") or {}).get("v2") or {}).get("plan") or {})
                                           .get("beats", {}).get("end") or "")),
                 # วรรค guard (10-12) · each person's posture the plan gave that turn — an unchanged one is not re-told
                 "pos": {**{c["id"]: c["pos"] for c in ((((t.get("auditor_output") or {}).get("v2") or {}).get("plan") or {})
                                                     .get("cast") or []) if isinstance(c, dict) and c.get("id") and c.get("pos")},
                         # 10-16 DRESS ข้อ B · the PC's own posture the plan wrote (pc_pos)
                         **({"pc": _pp} if (_pp := (((t.get("auditor_output") or {}).get("v2") or {}).get("plan") or {}).get("pc_pos")) else {})},
                 # 10-13 SAID · each person's planned lines that turn (a line the machine dropped keeps its words in `was`)
                 "said": {c["id"]: [str(x.get("was") or x.get("gist") or "") for x in (c.get("say") if isinstance(c.get("say"), list)
                                    else [c.get("say")] if isinstance(c.get("say"), dict) else []) if isinstance(x, dict)
                                    and (x.get("was") or x.get("gist"))]
                          for c in ((((t.get("auditor_output") or {}).get("v2") or {}).get("plan") or {}).get("cast") or [])
                          if isinstance(c, dict) and c.get("id")}}
                for t in H.all_logged_turns(self.db)[-n:]]

    def story_log(self) -> list:
        """V1IN A5 · every logged turn (the spine is sorted from it)."""
        return H.all_logged_turns(self.db)

    def window_start(self) -> int:
        """V1IN A5 · the first turn id history_messages shows as prose (the spine covers what comes before it)."""
        n = H.history_prose_turns(self.cfg)
        turns = H.all_logged_turns(self.db)
        if not turns or n <= 0:
            return 0
        last = int(turns[-1].get("turn_id", 0) or 0)
        if self.cfg.get("v2_layout", "anchored") == "anchored":
            return max(0, ((last + 1 - n) // n) * n)
        return int(turns[-n:][0].get("turn_id", 0) or 0)

    def history_messages(self) -> list:
        n = H.history_prose_turns(self.cfg)
        turns = H.all_logged_turns(self.db)
        if n > 0 and self.cfg.get("v2_layout", "anchored") == "anchored" and turns:
            # The window's first turn moves in steps of n, not every turn: it grows n → 2n-1 turns and then
            # jumps, so for n turns in a row everything before the newest prose is the same bytes (cacheable).
            last = int(turns[-1].get("turn_id", 0) or 0)
            anchor = max(0, ((last + 1 - n) // n) * n)
            turns = [t for t in turns if int(t.get("turn_id", 0) or 0) >= anchor]
        else:
            turns = turns[-n:] if n > 0 else turns
        out = []
        from web.v2 import cutaway as _cut               # 10-19 CUTAWAY 7ก · a turn told away from the PC says so
        from web.v2 import sneak as _sneak
        cuts = _cut.turns_map(self.db)
        pc = (H.load_json(self.db / "Actors" / "pc" / "identity.json") or {}).get("name") or "PC"
        for t in turns:
            p = (t.get("player_input") or "").strip()
            a = (t.get("narrator_output") or "").strip()
            c = cuts.get(int(t.get("turn_id", -1) or -1))
            if c and p:
                cn = (H.load_json(self.db / "Actors" / c / "identity.json") or {}).get("name") or c
                p = f"(cut-away to {cn} — {pc} was not there and does not know it) {p}"
            elif p and _sneak.is_carry_on(p):            # PCLEAD 12-23 · the PC's lines below are the AI's, not a pattern for normal turns
                p = f"(the player handed {pc} over for this one turn: {pc}'s words and choices below were written for them) {p}"
            if p: out.append({"role": "user", "content": p})
            if a: out.append({"role": "assistant", "content": a})
        return self.history_guard(out)

    def pov_name(self) -> str:
        """The PC's short third-person referent for the POV guard — v1's pov_short_name (a 'ชื่อเล่น X' in the
        about wins, else the name), read off the v2 card instead of v1's PC/02_Mental.json."""
        idt = H.load_json(self.db / "Actors" / "pc" / "identity.json") or {}
        return H.pov_short_name({"name": idt.get("name") or "", "profile": {"description": idt.get("about") or ""}})

    def history_guard(self, msgs: list) -> list:
        """V1IN A4 · v1's five history guards (_build_narrator_context), same functions, same order — on the COPY
        sent to the Narrator; the log and the player's view are never rewritten (v1's close_guard-at-save is not
        carried: v2 does not rewrite stored prose). Pure text in → text out, no clock, no dice: the same log gives
        the same bytes every turn, so the anchored window stays cacheable. No switch — v2's [VOICE] is always
        third person with no closing question, so there is no campaign where 'คุณ' or a next-move poll is wanted."""
        name = self.pov_name()
        if name:
            msgs = H.neutralize_pov_history(msgs, name)
        msgs = H.neutralize_closing_poll_history(msgs)
        msgs = H.strip_dialogue_polls_history(msgs)
        msgs = H.normalize_dash_history(msgs)
        return H.dedupe_repeated_closers(msgs)     # last: compares what the Narrator will really read (v1 note)

    def recall_guard(self, text: str) -> str:
        """The same guards on one recalled snippet — all but the closer de-dupe, which needs a run of turns
        (v1 left recall out of it for that reason)."""
        name = self.pov_name()
        if name:
            text = H.neutralize_pov_prose(text, name)
        return H.normalize_dash_prose(H.strip_dialogue_polls(H.neutralize_closing_poll_prose(text)))

    def worn_block(self) -> str:
        """W15 · v1's [WORN_PHRASING] for the v2 Narrator: lines this narrator reused across ≥4 of its own last 20
        turns (memory pulsarprime_repetition_lock). Read off the log, not the 4-7 turn prose window — a groove is
        measured over 20. No switch: v2 always sends it when a groove exists (a fresh story pays nothing)."""
        turns = H.all_logged_turns(self.db)[-H.WORN_WINDOW:]
        return H.worn_ban_block([{"role": "assistant", "content": t.get("narrator_output") or ""} for t in turns],
                              H.V2_WORN_MIN_TURNS)

    def recall_budget(self) -> int:
        return int(self.cfg.get("v2_recall_chars", V2_RECALL_CHARS))

    def recall_query(self, text: str, save, here: str) -> str:
        """AUDIT 11-14 · the text the recall finder searches with.

        A line that carries content is its own query. A line that adds nothing — `/เล่นต่อ`, an empty line, a
        bare command — must NOT be the query: it tokenises to ~5 words and no tags, so the lane returns the same
        opening scene every turn (measured T41 `ไซไฟอวกาศต้นฉบับ`: T5,6,8,13,15,21). Those lines search with the
        scene they are continuing instead: the last two turns' narrator prose, the last line the player actually
        wrote, and the open threads (a stated intent · a short plan's aim · a card about to come due).
        This text is a private retrieval key — it is never sent to either model and never becomes a fact, so it
        cannot force the player character to do anything."""
        raw = (text or "").strip()
        from web.v2 import sneak as _snk
        carry = (not raw) or _snk.is_carry_on(raw)
        if raw and not carry and raw.startswith("/"):
            # a command that names its own subject (/มุมมอง คุโรเอะ ยูจิ · /กลับ): search on that subject, not on the
            # scene the camera is leaving — the last two turns belong to the old viewpoint.
            _bits = raw.split(None, 1)
            arg = _bits[1].strip() if len(_bits) > 1 else ""
            return arg[:600] if arg and not _snk.is_carry_on(arg) else self._scene_query(save, here)
        if not carry:
            return raw
        return self._scene_query(save, here)

    def _scene_query(self, save, here: str) -> str:
        """The scene a continue (or a bare command) is carrying: the last two turns' prose + the last real player
        line + the open threads. Retrieval key only — never sent to a model, never a fact."""
        parts = []
        from web.v2 import sneak as _snk
        turns = H.all_logged_turns(self.db)
        for t in turns[-2:]:
            n = (t.get("narrator_output") or "").strip()
            if n:
                parts.append(n[-1200:])
        for t in reversed(turns[-8:]):                # the last line the player actually wrote (a run of
            p = (t.get("player_input") or "").strip()  # /เล่นต่อ carries the scene, not the player's words)
            if p and not _snk.is_carry_on(p):
                parts.append(p[:300])
                break
        try:                                             # open threads — words the scene is still carrying
            from web.v2 import brain as _BR, shortplan as _SP, schedule as _SCH
            now = absolute_minutes(self.load_index())
            for a in save.present(here):
                st = _BR.state(self.db, a) or {}
                it = st.get("intent") or {}
                if it.get("act") and int(it.get("until") or 0) > now and it.get("why"):
                    parts.append(f"{save.name(a)} ตั้งใจไว้: {it['why']}")
                p = _SP.state(self.db, a) or {}
                g = (p.get("goal") or {}).get("act") if isinstance(p.get("goal"), dict) else ""
                if g:
                    parts.append(f"{save.name(a)} กำลังทำ: {g}")
            for r in _SCH.upcoming(save, now, "player"):
                if r.get("status") in ("near", "due") and r.get("what"):
                    parts.append(f"ใกล้ถึง: {r['what']}")
        except Exception:
            pass
        return "\n".join(x for x in parts if x).strip() or ""

    def recall_covered(self) -> set:
        """COSTCUT P1 · the turns the spine already shows line-by-line: the newest `full_chapters` COMPLETE chapters
        before the prose window. Computed fresh every turn (window_start moves in anchored steps)."""
        try:
            from web.v2 import spine as SP
            tb = SP.table()
            n, full = max(1, int(tb["chapter_turns"])), max(0, int(tb["full_chapters"]))
        except Exception:
            return set()
        ws = self.window_start()
        done = (ws - 1) // n                                 # chapters 1..done are complete and before the window
        if done <= 0 or full <= 0:
            return set()
        start = max(1, (done - full) * n + 1)
        return set(range(start, done * n + 1))

    def recall_keep_max(self) -> int:
        """COSTCUT P1 · the append lane may not grow past the same k the picker uses — shorter snippets would otherwise
        let the kept list swell. The cap is sized from the LONG snippet, i.e. the lane's old shape."""
        return H.recall_k_for(self.recall_budget(), int(self.cfg.get("recall_snippet_chars", 1200)), self.cfg)

    def recall(self, text: str, save, here: str) -> list:
        """The v1 finder, unchanged (plan: ไม่แก้ตัวค้น) — only its query is built from the v2 scene
        (names of who is here, the place's name) instead of the v1 state that a v2 save does not have."""
        from web.v2.prompt import recall as _rk
        if not self.cfg.get("recall", True):
            return []
        qtxt = self.recall_query(text, save, here)
        q = H.build_query(qtxt, {"npcs": [], "geography": {}}, self.db)
        names = [save.name(a) for a in save.present(here)]
        # AUDIT 11-14 · exclude the WHOLE anchored prose window (4–7 turns), not just the last n: with the old
        # `turns[-n:]` recall sent turns the Narrator was already reading (9/39 snapshots on ไซไฟอวกาศ).
        ws = self.window_start()
        recent = {int(t.get("turn_id") or 0) for t in H.all_logged_turns(self.db)
                  if int(t.get("turn_id") or 0) >= ws}
        snip = int(self.cfg.get("recall_snippet_chars", 1200))
        budget = self.recall_budget()
        block, _ids = H.recall_block(self.db, q[0], names, save.place_name(here), budget, recent,
                                   H.recall_k_for(budget, snip, self.cfg), snip,
                                   query_text=qtxt, cfg=self.cfg, q_tags=(q[4] if len(q) > 4 else None),
                                   short_turns=self.recall_covered())
        return [(t, self.recall_guard(ln)) for t, ln in _rk.split_block(block)]   # V1IN A4 · copy only

    def recall_ask(self, query: str, save, here: str, budget_chars: int = None) -> list:
        """PLAYAID R (12-16) · a recall the Auditor asked for itself instead of a plan — the same finder, the
        Auditor's own query (`q`), its own small budget. Excludes the anchored prose window like recall()."""
        from web.v2.prompt import recall as _rk
        from web.v2 import recap as RC
        if not self.cfg.get("recall", True):
            return []
        qtxt = str(query or "").strip()
        if not qtxt:
            return []
        tb = RC.table()
        budget = int(budget_chars or tb["recall_ask_chars"])
        k = max(1, int(tb["recall_ask_k"]))
        snip = max(80, int(tb["recall_ask_snippet"]))
        q = H.build_query(qtxt, {"npcs": [], "geography": {}}, self.db)
        names = [save.name(a) for a in save.present(here)]
        ws = self.window_start()
        recent = {int(t.get("turn_id") or 0) for t in H.all_logged_turns(self.db)
                  if int(t.get("turn_id") or 0) >= ws}
        block, _ids = H.recall_block(self.db, q[0], names, save.place_name(here), budget, recent, k, snip,
                                   query_text=qtxt, cfg=self.cfg, q_tags=(q[4] if len(q) > 4 else None))
        return [(t, self.recall_guard(ln)) for t, ln in _rk.split_block(block)]

    def recap_call(self, msgs: list) -> str:
        """PLAYAID R (12-16) · one compact story recap from the secondary model. Failures return "" — the caller
        (V2Host.after_turn) swallows them; a turn is never lost to its memory."""
        payload = {"model": self.sec["model"], "temperature": 0.2, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        obj = H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                         timeout=60, retries=0, tag="v2_recap",
                         valid=lambda o: isinstance(o, dict) and isinstance(o.get("recap"), str))
        return str((obj or {}).get("recap") or "").strip()

    def prev_scene(self) -> str:
        return H.get_last_scene(self.db, 4000)

    def lang(self) -> str:
        return H.narration_lang(self.cfg) or "Thai"

    # the two model calls
    def auditor_json(self, msgs: list, attempt: int):
        payload = {"model": self.sec["model"], "temperature": 0.1, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        if attempt == 1:
            self._aud_t0 = time.perf_counter()
        budget = float(self.cfg.get("v2_auditor_budget", V2_AUDITOR_BUDGET) or 0)
        left = budget - (time.perf_counter() - getattr(self, "_aud_t0", time.perf_counter())) if budget else None
        if attempt > 1 and left is not None and left < 5:   # no time left for a repair → keep what we have / fallback
            self.record({"tag": "v2_auditor_budget", "attempt": attempt, "left": round(left, 1)})
            return None
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                          timeout=V2_AUDITOR_TIMEOUT, retries=0, tag="v2_auditor", deadline=left)

    def narrate_stream(self, msgs: list, turn: int):
        payload = {"model": self.pri["model"], "temperature": 0.8, "messages": msgs, "stream": True}
        headers = {"Authorization": f"Bearer {self.pri['api_key']}"}
        bench = H.bench_capture_path(self.db, turn)
        if bench is None:
            yield from H._chat_stream(self.pri["url"], payload, headers, timeout=60, tag="narrate",
                                      first_deadline=float(self.cfg.get("v2_narr_first", V2_NARR_FIRST) or 0) or None)
            return
        prose = []
        try:                                             # STATFREEZE 12-21 · a loop-cut closes this generator early: still capture what was sent
            for d in H._chat_stream(self.pri["url"], payload, headers, timeout=60, tag="narrate",
                                          first_deadline=float(self.cfg.get("v2_narr_first", V2_NARR_FIRST) or 0) or None):
                prose.append(d)
                yield d
        finally:
            H.bench_capture_write(bench, payload, "".join(prose))

    # end of turn
    def log_turn(self, turn, player_input, auditor_out, narration, index):
        H.log_turn(turn, player_input, "", auditor_out, narration, index, self.db, "")

    def after_turn(self, turn, player_input, narration, auditor_out, open_slots: dict, speech: dict = None):
        circle = None                                    # TRUEHEART 12-27 · what they said about sharing is in the prose, not in the plan made before it
        try:
            from web.v2 import circle as _CI
            from web.v2.scene import Save as _S
            circle = _CI.reader(_S(self.db), H.absolute_minutes(H.load_index(self.db)))
        except Exception as _e:
            _swallow("v2.circle", _e)
        H.enqueue_tag_job(self.db, turn, player_input, narration, auditor_out, self.sec, self.cfg,
                        v2_net={"ticket": H.bg_ticket(self.db, turn), "open": open_slots, "speech": speech, "circle": circle})
        try:                                             # PLAYAID R · one recap every `every` (5) logged turns
            from web.v2 import recap as _RC
            _RC.ensure(self, self.db, H.all_logged_turns(self.db))
        except Exception as _e:
            _swallow("v2.recap", _e)
        # 8G · v1's Showrunner never runs on a v2 save: the plot room (web/v2/plot.py · 8E) is the story's director —
        # left on, it spent extra calls every few turns writing a v1-shape Plot/ the v2 engine never reads.

    def stats(self) -> dict:
        return H.get_stats(self.db)

    def gate_call(self, msgs):
        """The gate's one JSON call (5E.2) — in the background after a turn, in line through a time skip (6C: one a day
        mid, one a chunk long)."""
        payload = {"model": self.sec["model"], "temperature": 0.2, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                          timeout=V2_AUDITOR_TIMEOUT, retries=1, tag="v2_gate",
                          deadline=float(self.cfg.get("v2_auditor_budget", V2_AUDITOR_BUDGET) or 0) or None)

    def chronicle_call(self, msgs):
        """CHRONICLE 12-29 · the ledger's one JSON call after a skip (web/v2/chronicle.py) — same model as the gate's."""
        if (self.db / H.TEST_CAMPAIGN_MARKER).exists() and not getattr(self, "chronicle_test", False):
            return None                                   # a test save spends no call unless the test asks for it
        payload = {"model": self.sec["model"], "temperature": 0.3, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                          timeout=V2_AUDITOR_TIMEOUT, retries=1, tag="v2_chronicle",
                          valid=lambda o: isinstance(o, dict) and any(isinstance(o.get(k), list) for k in ("projects", "answers", "ripples")))

    def worldline_call(self, msgs):
        """WORLDLINE 12-29 · what became of the events that play has touched (web/v2/worldline.py) — same model as the ledger's."""
        if (self.db / H.TEST_CAMPAIGN_MARKER).exists() and not getattr(self, "chronicle_test", False):
            return None
        payload = {"model": self.sec["model"], "temperature": 0.3, "messages": msgs, "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"}, timeout=V2_AUDITOR_TIMEOUT, retries=1,
                            tag="v2_worldline", valid=lambda o: isinstance(o, dict) and isinstance(o.get("rows"), list))

    def worldline_ask(self, msgs):
        """WORLDLINE 12-29 · naming pages, copying dated facts out of one, tying them into causes (web/v2/worldline_src.py)."""
        payload = {"model": self.sec["model"], "temperature": 0.1, "messages": msgs, "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"}, timeout=V2_AUDITOR_TIMEOUT, retries=1, tag="v2_worldline_src")

    def worldline_day(self, save, now_min: int, turn: int):
        """The day's settling after an ordinary turn: in the background, dropped when the turn is undone (as gate_day)."""
        from web.v2 import worldline as WL
        ticket = H.bg_ticket(self.db, turn)

        def job():
            try:
                WL.advance(save, now_min, turn, self.worldline_call, self.record, guard=lambda fn: H.bg_write_guard(self.db, ticket, fn))
            except Exception as e:
                _swallow("v2.worldline", e)
            try:                                             # nearly played out: the next years, from their pages, while the player plays on
                llm = getattr(self, "worldline_llm", None) or (None if (self.db / H.TEST_CAMPAIGN_MARKER).exists() else self.worldline_ask)
                if llm and H.bg_write_guard(self.db, ticket, lambda: WL.asked(self.db, now_min)):
                    from web.v2 import worldline_src as SRC
                    got = SRC.more(save, llm, now_min)
                    if got:
                        H.bg_write_guard(self.db, ticket, lambda: bool(SRC.lay(self.db, got, reviewed=False)))
                    self.record({"tag": "v2_worldline_more", "turn": turn, "got": len(got["doc"]["events"]) if got else 0})
            except Exception as e:
                _swallow("v2.worldline_more", e)
        if getattr(self, "gate_sync", False):
            job()
            return
        threading.Thread(target=job, daemon=True, name="v2-worldline").start()

    def peak_call(self, msgs):
        """PEAKCATCH 12-07 · the one short JSON read after the prose of an intimate turn (v2/peakcatch.py). Same model and
        timeout as the gate's call, but no retry: it runs in the player's wait, so a miss costs nothing and waits once."""
        payload = {"model": self.sec["model"], "temperature": 0.0, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                          timeout=min(V2_AUDITOR_TIMEOUT, 30), retries=0, tag="v2_peakcheck")

    def mend_call(self, msgs):
        """PLOTFIX 12-26 · Thai words for the foreign ones that slipped into the prose — only on a turn that has some. In the
        player's wait: short timeout, no retry, a miss leaves the prose as it was."""
        payload = {"model": self.sec["model"], "temperature": 0.0, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                          timeout=3, retries=0, tag="v2_mend", deadline=3)   # owner 12-26: no added call may hold the player over 3 s

    def gate_day(self, save, now_min: int, turn: int):
        """v2 5E.2 · the day's ONE off-scene call (web/v2/gate.py), after the turn and in the background: the player never
        waits, and what comes back after an undo/reset is dropped by the epoch guard (phase 0) — visible as
        stale_job_dropped. `gate_sync` (tests) runs it in line."""
        from web.v2 import gate as GT
        ticket = H.bg_ticket(self.db, turn)
        tctx = dict(H.timing_snapshot(self.db), turn=turn, engine="v2")

        def job():
            H.timing_bind(tctx)
            try:
                GT.run_day(save, self.gate_call, now_min, turn, record=self.record,
                           guard=lambda fn: H.bg_write_guard(self.db, ticket, fn))
            except Exception as e:
                _swallow("v2.gate", e)
            try:                                             # CHRONICLE 12-29 · a game week played day by day
                from web.v2 import chronicle as CH
                if CH.weekly_due(self.db, now_min):
                    last = CH.load(self.db)["day"]
                    CH.update(save, self.chronicle_call, t0=int(last or 0) * 1440, t1=now_min, turn=turn, turns=self.recent_turns(8),
                              record=self.record, guard=lambda fn: H.bg_write_guard(self.db, ticket, fn))
            except Exception as e:
                _swallow("v2.chronicle", e)
        if getattr(self, "gate_sync", False):
            job()
            return
        threading.Thread(target=job, daemon=True, name="v2-gate").start()


    def far_places(self, save, turn: int, now_min: int):
        """FARPLACE 12-29 · where the real places the story named lie (web/v2/farplace.py): one call for all of them, in the
        background behind the epoch guard, never twice in one turn. A test save spends no call unless it hands a model (`far_llm`)."""
        from web.v2 import farplace as FP
        names = FP.due(save, now_min)
        ticket = H.bg_ticket(self.db, turn)
        key = (str(self.db), ticket["epoch"])            # one call per name: a fast next turn must not ask again while the first is out
        names = [n for n in names if (*key, n) not in _FAR_OUT]
        if not names:
            return
        llm = getattr(self, "far_llm", None)
        if llm is None:
            if (self.db / H.TEST_CAMPAIGN_MARKER).exists():
                return
            llm = self.far_call
        tctx = dict(H.timing_snapshot(self.db), turn=turn, engine="v2")
        msgs = FP.messages(save, names, now_min, self.recent_turns(4))
        _FAR_OUT.update((*key, n) for n in names)

        def job():
            try:
                ask()
            finally:
                _FAR_OUT.difference_update((*key, n) for n in names)

        def ask():
            H.timing_bind(tctx)
            try:
                raw = llm(msgs)
            except Exception as e:                        # the line is down: nothing is counted against the names
                _swallow("v2.far_places", e)
                return
            try:
                got = FP.check(raw, save, names, now_min)
                made = H.bg_write_guard(self.db, ticket, lambda: FP.apply(save, got, names, turn, now_min))
                self.record({"tag": "v2_far_places", "turn": turn, "names": names, "got": sorted(got), "made": made})
            except Exception as e:
                _swallow("v2.far_places", e)
        if getattr(self, "gate_sync", False):
            job()
            return
        threading.Thread(target=job, daemon=True, name="v2-far").start()

    def far_call(self, msgs):
        """FARPLACE 12-29 · the one JSON call that says where a real place lies — same model as the gate's."""
        payload = {"model": self.sec["model"], "temperature": 0.0, "messages": msgs,
                   "response_format": {"type": "json_object"}, "stream": False}
        return H._chat_json(self.sec["url"], payload, {"Authorization": f"Bearer {self.sec['api_key']}"},
                          timeout=V2_AUDITOR_TIMEOUT, retries=1, tag="v2_far",
                          valid=lambda o: isinstance(o, dict) and isinstance(o.get("places"), list))

    def shadow_layers(self, save, turn: int):
        """LIVINGWORLD W1 · which author layer names are settlements (web/v2/shadow.py): ONE call with the secondary model per
        world per new name, in the background behind the epoch guard. A failed call writes nothing and is retried next turn
        (not twice in one turn). A test save never spends a call unless the test hands a model (`shadow_llm`: msgs → raw
        JSON text or dict); `gate_sync` runs it in line. Until a layer is classified its places own no shadows."""
        from web.v2 import shadow as SH
        names = SH.unclassified(save)
        if not names or getattr(self, "_shadow_turn", None) == (str(self.db), turn):
            return
        llm = getattr(self, "shadow_llm", None)
        if llm is None:
            if (self.db / H.TEST_CAMPAIGN_MARKER).exists():
                return
            llm = self.gate_call
        self._shadow_turn = (str(self.db), turn)
        ticket = H.bg_ticket(self.db, turn)
        tctx = dict(H.timing_snapshot(self.db), turn=turn, engine="v2")
        msgs = SH.classify_messages(save, names)

        def job():
            H.timing_bind(tctx)
            try:
                got = SH.classify_check(llm(msgs), names)
            except Exception as e:
                _swallow("v2.shadow_layers", e)
                got = {}
            if got:
                H.bg_write_guard(self.db, ticket, lambda: SH.classify_apply(save.db, got))
            self.record({"tag": "v2_shadow_classify", "turn": turn, "names": names, "n": len(got), "ok": bool(got),
                         "kinds": sorted(set(got.values()))})
        if getattr(self, "gate_sync", False):
            job()
            return
        threading.Thread(target=job, daemon=True, name="v2-shadow").start()

    def media_era(self, save, turn: int):
        """LIVINGWORLD W3 · a world with no news medium (World/rules/media.json `era`): ONE call with the secondary model, from the
        world's Meta.json genre/era/tone only (web/v2/media.py) — validated by code, stored where the author can edit it. Background,
        behind the epoch guard; a failed call writes nothing and is retried next turn (not twice in one turn). A test save never
        spends a call unless the test hands a model (`media_llm`: msgs → raw JSON text or dict); `gate_sync` runs it in line."""
        from web.v2 import media as MD
        if not MD.needs_guess(save) or getattr(self, "_media_turn", None) == (str(self.db), turn):
            return
        llm = getattr(self, "media_llm", None)
        if llm is None:
            if (self.db / H.TEST_CAMPAIGN_MARKER).exists():
                return
            llm = self.gate_call
        self._media_turn = (str(self.db), turn)
        ticket = H.bg_ticket(self.db, turn)
        tctx = dict(H.timing_snapshot(self.db), turn=turn, engine="v2")
        msgs = MD.guess_messages(save)

        def job():
            H.timing_bind(tctx)
            try:
                got = MD.guess_check(llm(msgs))
            except Exception as e:
                _swallow("v2.media_era", e)
                got = ""
            if got:
                H.bg_write_guard(self.db, ticket, lambda: MD.guess_apply(save.db, got))
            self.record({"tag": "v2_media_era", "turn": turn, "era": got, "ok": bool(got)})
        if getattr(self, "gate_sync", False):
            job()
            return
        threading.Thread(target=job, daemon=True, name="v2-media").start()

    def grow_jobs(self, save, ids, now_min: int, turn: int):
        """GROW A (10-17) · a card that grows with the story (web/v2/grow.py): who is due now → their sheet + the Wingman's
        skills, after the turn and in the background behind the epoch guard (an undo meanwhile drops the writes, loudly).
        A test save never spends a call unless the test hands its own model (`grow_llm`); `grow_sync` runs it in line."""
        from web.v2 import grow as GR
        llm = getattr(self, "grow_llm", None)
        if llm is None:
            if (self.db / H.TEST_CAMPAIGN_MARKER).exists():
                return []
            from web.v2.wingman import orchestrator as WO
            llm = WO.real_llm
        jobs = GR.due(save, ids, now_min, turn)
        if not jobs:
            return []
        ticket = H.bg_ticket(self.db, turn)
        tctx = dict(H.timing_snapshot(self.db), turn=turn, engine="v2")

        def job():
            H.timing_bind(tctx)
            for j in jobs:
                try:
                    GR.run(self.db, j, llm=llm, now_min=now_min, turn=turn, record=self.record,
                           guard=lambda fn: H.bg_write_guard(self.db, ticket, fn))
                except Exception as e:
                    _swallow("v2.grow", e)
        if getattr(self, "grow_sync", False):
            job()
            return jobs
        threading.Thread(target=job, daemon=True, name="v2-grow").start()
        return jobs


def v2_stream(db: Path, cfg: dict, t_turn: float, make_gen, after=None, mend: bool = False):
    """One claim · one SSE wire · the v2 labels — shared by /api/send and the two death routes (3.7)."""
    key, held = H._claim_turn(str(db))
    if key is None:
        return jsonify({"error_code": "turn_in_flight", "error": "a turn is already running for this campaign",
                        "elapsed": round(time.time() - held["since"], 1)}), 409
    g._turn_claim = (str(db), key)
    cfg = H.effective_cfg(cfg, db)
    host = V2Host(db, cfg)
    tctx = {**H.timing_snapshot(db), "turn": H.load_index(db).get("current_turn", 0), "engine": "v2"}
    H.timing_bind(tctx)                  # the Tagger's job takes its labels from here → it says v2 too
    first = {"secs": None}

    def stream():
        H.timing_bind(tctx)
        try:                                 # BUGHUNT 6 · the page can hang up on the bar below: the claim is given back there too
            if mend:                             # SAVEGUARD S5 · a field the game cannot read leaves the file before anyone opens it
                from web.v2 import mend as MD
                try:
                    index = H.load_index(db)
                    rows, stop = MD.set_aside(db, tctx["turn"], host.abs_min(index))
                except Exception as e:
                    _swallow("v2.mend", e)
                    rows, stop = [], []
                if rows or stop:
                    host.record({"tag": "v2_setaside", "turn": tctx["turn"], "stop": bool(stop), "keys": [f"{r['file']} {r['key']}" for r in (stop or rows)][:20]})
                    yield f"data: {json.dumps({'type': 'save_trouble', 'stop': bool(stop), 'rows': MD.shown(db, stop or rows)}, ensure_ascii=False)}\n\n"
                if stop:                         # nothing ran, nothing was billed — the page gives the line back
                    H._release_turn(str(db), key)
                    return
            cut = H.take_recovered(db)           # CRASH 12-29 · put back at the door of this request (snapshots._recover_first), not told yet
            if cut:
                yield f"data: {json.dumps({'type': 'turn_recovered', 'turn': cut['turn']}, ensure_ascii=False)}\n\n"
            try:                                 # FANFIC2 H5 · what the background made since the last turn: one small line, counts only
                from web.v2.canon import ahead as CAH
                made = CAH.news(db)
            except Exception as e:
                _swallow("canon.news", e)
                made = {}
            try:                                 # REALFOLK 12-30 · the same line for real people whose card came in
                from web.v2 import realfolk as RF
                made = made or {**RF.news(db)}
                if made and RF.enabled(db):
                    made["real"] = True
            except Exception as e:
                _swallow("realfolk.news", e)
            gen = make_gen(host)
        except BaseException:
            H._release_turn(str(db), key)
            raise
        try:
            if made:
                yield f"data: {json.dumps({'type': 'canon_news', **made}, ensure_ascii=False)}\n\n"
            for ev in gen:
                if ev.get("type") == "narrator_chunk" and first["secs"] is None:
                    first["secs"] = round(time.perf_counter() - t_turn, 3)
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            if after:
                after(host)
            H.record_call_timing({"tag": "TURN", "turn": tctx["turn"],
                                "secs": time.perf_counter() - t_turn, "first_chunk_secs": first["secs"]})
        except Exception as e:               # SAVEGUARD S5 · damage the table does not see: say so, do not just drop the line
            if not mend:
                raise
            import traceback
            traceback.print_exc()
            tb = [f for f in traceback.extract_tb(e.__traceback__) if "/web/" in f.filename.replace("\\", "/")]
            at = f"{Path(tb[-1].filename).name}:{tb[-1].name}" if tb else "?"
            host.record({"tag": "v2_turn_broken", "turn": tctx["turn"], "at": at, "error": type(e).__name__})
            yield f"data: {json.dumps({'type': 'save_trouble', 'stop': True, 'rows': [], 'at': at, 'error': type(e).__name__, 'kept': first['secs'] is not None}, ensure_ascii=False)}\n\n"
        finally:
            gen.close()
            H._release_turn(str(db), key)
            try:                             # FANFIC2 H5 · then what comes next is made ready behind the play
                from web.v2.canon import ahead as CAH
                CAH.after_turn(db)
            except Exception as e:
                _swallow("canon.ahead", e)
            try:                             # REALFOLK 12-30 · whoever truly lived and was met now gets their card from the records
                from web.v2 import realfolk as RF
                RF.after_turn(db)
            except Exception as e:
                _swallow("realfolk.after_turn", e)

    g._turn_claim_streaming = True
    res = Response(stream(), mimetype="text/event-stream",
                   headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
    res.call_on_close(lambda: H._release_turn(str(db), key))     # hung up before the first line: the generator never ran
    return res


def v2_blocked(db: Path):
    """A paused near-death turn or an ended story refuses new player turns (3.7)."""
    from web.v2 import death as _death
    p = _death.pending(db)
    if p:
        return jsonify({"error_code": "death_pending", "turn": p.get("turn"), "stage": p.get("stage"),
                        "reason_th": p.get("reason_th"), "error": "answer the near-death question first"}), 409
    from web.v2 import skipper as _skip
    sp = _skip.pending(db)
    if sp:
        return jsonify({"error_code": "skip_pending", "turn": sp.get("turn"), "window": sp.get("window"),
                        "error": "answer the time-skip window first (or cancel it)"}), 409
    from web.v2 import sneak as _sneak
    snp = _sneak.pending(db)
    if snp:                                                  # 10-18 SNEAK · the watch/skip warning waits for an answer
        return jsonify({"error_code": "sneak_pending", "turn": snp.get("turn"), "name": snp.get("name"), "tname": snp.get("tname"),
                        "error": "answer the sleep warning first (watch or skip)"}), 409
    if (db / "Turn" / "ended.json").exists():
        return jsonify({"error_code": "ended", "error": "the story has ended — undo to go back before the death"}), 409
    return None


def v2_send(db: Path, cfg: dict, player_input: str, t_turn: float):
    """/api/send for a v2 save: same turn claim, same SSE wire, the v2 turn behind it."""
    from web.v2 import turn as _v2turn
    blocked = v2_blocked(db)
    if blocked:
        return blocked
    return v2_stream(db, cfg, t_turn, lambda host: _v2turn.run_turn(host, player_input), mend=True)
