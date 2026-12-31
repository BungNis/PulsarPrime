"""Stages 6-8: postcheck, record, skip gate, gaze

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import bodysign as BS
from . import circle as CIRCLE
from . import cutaway as CUT
from . import death as DEATH
from . import depth as DEPTH
from . import gate as GATE
from . import goals as GOALS
from . import intim as INTIM
from . import joined as JOINED
from . import lewd as LEWD
from . import life as LIFE
from . import media as MEDIA
from . import peakcatch as PEAKCATCH
from . import postcheck
from . import shadow as SHADOW
from . import skipper as SKIP
from . import speech as SPEECH
from . import tally as TALLY
from . import tiers as TI
from .prompt import build as PB
from .scene import PC
from .scene import read as save_read
from .scene import write as save_write
from pathlib import Path
import re
from web.engine._host import TURN as H

# ── moved code ──
# ── ⑥ ─────────────────────────────────────────────────────────────────────────────────────────
def s6_postcheck(host, tc):
    moved = [op[2] for op in tc.ops if op[0] == "where"]
    tc.post = postcheck.check(tc.save, tc.narration, here=tc.here_after, present=tc.present_after,
                              cast_ids=[c["id"] for c in tc.plan["cast"] if c.get("id")], moved_to=moved + [tc.here],
                              near=tc.save.near(tc.here_after), told=tc.revealed)
    # 5B · who said which line is read by the Tagger at ⑦ (rules reached 67% on held-out lines · the Tagger 59/59);
    # the endings are then counted by code against each card (speech.check_lines) — recorded as `v2_speech`.
    # V1IN B1 · the closing picture reprinted from one of the last five closes — kept for next turn's [LAST_SLIP]
    tc.post["close_repeat"] = postcheck.close_repeat(tc.narration, [t.get("narrator") or "" for t in host.recent_turns(postcheck.CLOSE_BACK)])
    tc.post["wak_repeat"] = len(postcheck.wak_repeat(tc.narration, [t.get("narrator") or "" for t in host.recent_turns(1)]))
    # CLARITY5 C4 · "ถอดซ้ำ" — a sentence undressing a part that was already off before this turn. Recorded only.
    tc.post["dress"] = postcheck.dress_repeat(tc.save, tc.narration, tc.turn,
                                              [a for a in tc.present_after if a != PC] + ([PC] if PC in tc.present_after else []))
    # DRESS2 · the other direction: "ใส่กลับ" while off/open · "ถกขึ้น" while worn. Recorded only.
    tc.post["dress_mismatch"] = postcheck.dress_mismatch(tc.save, tc.narration, tc.turn,
                                                         [a for a in tc.present_after if a != PC] + ([PC] if PC in tc.present_after else []))
    try:                                                   # STATFREEZE 12-21 · S7 · foreign-word leak: logged, the prose is never touched
        fw = H.foreign_words(tc, tc.narration or "")
        if fw:
            host.record({"tag": "foreign_leak", "turn": tc.turn, "words": fw[:30]})
            tc.post["foreign"] = fw[:8]                    # PLOTFIX 12-26 · what the repair could not mend → next turn's [LAST_SLIP]
    except Exception:
        pass
    host.record({"tag": "v2_postcheck", "turn": tc.turn, **tc.post})


# ── ⑧ (+⑦ handed off) ──────────────────────────────────────────────────────────────────────────
def auditor_out_for_log(tc) -> dict:
    """The turn log keeps v1's shape (recall/undo/screen read it) + the whole v2 plan under `v2`."""
    return {"turn_summary": {"player_action": tc.plan["act"]["intent"] or tc.player_input[:80]},
            "directors_briefing": {"npc_profiles": [{"npc_id": a, "name": tc.save.name(a)} for a in tc.present_after]},
            "v2": {"plan": tc.plan, "path": tc.path, "roll": tc.roll, "labels": tc.checked["labels"],
                   "rejected": tc.checked["rejected"], "notes": tc.checked["notes"], "fallback": tc.fallback,
                   "risk": tc.risk, "risk_why": tc.risk_why, "ops": [list(o) for o in tc.ops],
                   "here": tc.here, "here_after": tc.here_after, "elapsed_min": tc.elapsed_min,
                   "skip_min": tc.skip_min, "post": tc.post, "stage_secs": tc.stage_secs,
                   "now": tc.now_after,                         # V1IN A5 · the spine's clock
                   **({"skip": skip_card(tc)} if tc.skip_res and not getattr(tc, "road", False) else {}),   # FARPLACE 12-29 · a journey on the ground tells itself on the away card
                   **({"away": tc.away_card} if getattr(tc, "away_card", None) else {}),   # LIVINGWORLD W3 ④ · the away card (never "skip": that one fixes the turn's time)
                   **({"auto": tc.auto} if getattr(tc, "auto", "") else {})}}


def slip_of(tc) -> dict:
    """V1IN B1 · what this turn's prose got wrong that the next turn should not repeat — {} when nothing (no line)."""
    post = getattr(tc, "post", None) or {}
    slip = {k: post[k] for k in ("close_repeat", "absent_person", "other_place", "foreign") if post.get(k)}
    # desync fix (10-12 long run): a move the way refused — the next plan must know the PC is still here and why
    ref = [dict(i, why=i.get("why")) for p, c, i in (getattr(tc, "checked", None) or {}).get("refusals") or []
           if c == "travel" and p in ("always", tc.path)]
    if ref:
        slip["refused"] = [{k: r[k] for k in ("to", "why", "opens") if k in r} for r in ref[:2]]
    if slip.get("close_repeat"):
        slip["close_repeat"] = slip["close_repeat"][:120]
    return slip


def where_record(host, tc):
    """STABLE 1c (10-24) · the place was wrong, and silent: ชนบท had the PC in the bath for 16 turns and Aoi cut from 6
    plans in a row, with nothing on the screen (เจ้านาย: "ไม่รู้เลยว่าหลุดหรือมีปัญหาตั้งแต่ตอนไหน"). Every turn: the log
    line (v2_where) and Turn/where.json — the place the game has the PC at, who the final plan had in its cast but the
    game could not place (cut), and for how many turns in a row someone was."""
    notes = (tc.checked or {}).get("notes") or []
    cut = list(dict.fromkeys(n.split(":", 1)[1] for n in notes if n.startswith("cast_not_in_scene:")))
    last = save_read(tc.save.db.joinpath(*H.WHERE_FILE), {}) or {}
    streak = int(last.get("streak", 0) or 0) + 1 if cut else 0
    pa = tc.plan.get("pc_at")
    rec = {"turn": tc.turn, "here": tc.here_after, "from": tc.here, "pc_at": pa, "cut": cut, "streak": streak,
           "missing": "pc_at_missing" in notes}
    save_write(tc.save.db.joinpath(*H.WHERE_FILE), rec)
    host.record({"tag": "v2_where", **rec, "moved_by": next((n.split(":", 1)[0] for n in notes if n.startswith("pc_at_move:")), None)})


def s8_record(host, tc):
    fin = []
    try:                                                 # PEAKCATCH · FB9 F1 · who REALLY finished on the page (the PC too) — FIRST in
        fin = PEAKCATCH.run(host, tc)                    # the record, so every reader below (log · JOINED · marks · tally) sees them
    except Exception as _e:                              # …never costs the turn: nothing changed, the log says why
        host.record({"tag": "v2_peakcatch", "turn": tc.turn, "who": [], "why": f"crash:{type(_e).__name__}: {_e}"[:160]})
    try:                                                 # QUEST Q2 · was the job really offered on the page? only then the card appears
        from . import quest as QUEST
        QUEST.after_prose(host, tc)
    except Exception as _e:
        host.record({"tag": "v2_quest", "turn": tc.turn, "op": "error", "why": f"after: {type(_e).__name__}: {_e}"[:200]})
    try:
        from . import skipper as _SKP                    # SIAMFIX 12-29 · where the PC lives of late (skipper.lodging)
        _SKP.note_stay(tc.save, int(tc.now_after) - int(getattr(tc, "clock0", tc.now_after)))
    except Exception as _e:
        host.record({"tag": "v2_stay", "turn": tc.turn, "why": f"{type(_e).__name__}: {_e}"[:160]})
    BS.commit(tc)                                        # BODYSIGN · sign:{turn,band} for the bodies the prose was told to show
    moved = tc.here_after != tc.here
    in_out = any(op[0] == "where" and op[1] != PC for op in tc.ops)
    last = save_read(tc.save.db.joinpath(*H.RISK_FILE), {}) or {}
    streak = int(last.get("thin_streak", 0) or 0) + 1 if tc.risk == "thin" else 0
    end = (tc.plan.get("beats") or {}).get("end") or ""
    save_write(tc.save.db.joinpath(*H.RISK_FILE), {"moved": moved, "in_out": in_out, "thin_streak": streak,
                                                 "end_wait": H.end_waits(end, H.turn_intimate(tc)), "end": str(end)[:200], "slip": slip_of(tc)})
    TI.record_turn(tc.save, tc.now_after // 1440, list(tc.present_after) + [c.get("id") for c in tc.plan["cast"] if c.get("id")],
                   tc.player_input)                                   # 5A.1 · who is important — counted per game day
    for a in dict.fromkeys(list(tc.present) + list(tc.present_after)):   # 5D.4 · the machine closes the steps that are done
        for gid, kind in GOALS.advance(tc.save, a, tc.now_after, tc.turn):
            host.record({"tag": "v2_goal_step", "turn": tc.turn, "who": a, "goal": gid, "step": kind})
    where_record(host, tc)
    LIFE.engage_turn(tc)                                  # ACTIONWINS · the plan's part with the PC holds the routine out
    ao = auditor_out_for_log(tc)
    host.log_turn(tc.turn, tc.player_input, ao, tc.narration, tc.index)
    LEWD.set_mood(tc.save, ((getattr(tc, "plan", None) or {}).get("tone") or {}).get("mode"), tc.now_after)   # TRUEHEART · the next turn asks it
    if not CUT.away(getattr(tc, "cut", None)) and not getattr(tc, "asleep_turn", False):
        from . import plot as PLOT_
        for pid in PLOT_.heard_places(tc.save, tc.narration, tc.player_input, tc.now_after):
            host.record({"tag": "v2_place_heard", "turn": tc.turn, "place": pid})
    CIRCLE.after_turn(tc.save, tc.turn, tc.now_after, tc.ops or [], list(tc.present_after or []),
                      {a for a in tc.present_after or [] if not H.BRAIN.is_asleep((tc.states_after.get(a) or {}).get("values"))}, host.record)
    H.cut_record(host, tc)                                 # CUTAWAY · this turn away from the PC · the mode strip's scene
    grow = getattr(host, "grow_jobs", None)              # GROW A · a person who matters now gets their card written —
    if grow:                                             # after the log (the sheet reads this turn too), in the background
        grow(tc.save, [c.get("id") for c in tc.plan["cast"] if c.get("id")] + list(tc.present_after), tc.now_after, tc.turn)
    JOINED.after_prose(tc.save, tc, text=tc.narration)   # JOINEDNEXT · a withdrawal the Narrator wrote ends the state
    # CONDOMSTATE 11-13 (Q3) · outside an intimate scene a condom is not worn: close it at the end of the turn.
    _intimate = bool(getattr(tc, "intim_out", None)) \
        or any(JOINED.get(tc.save, a) for a in [PC] + list(getattr(tc, "present_after", None) or [])) \
        or str((getattr(tc, "tone", None) or {}).get("mode") or "") in ("erotic", "romantic") \
        or bool(getattr(tc, "pose_out", None))
    DEPTH.condom_sweep(tc.save, tc, _intimate)
    if getattr(tc, "recs", None) is not None:          # UNLK · what happened after ④ is counted too (goal steps …)
        noted_late = TALLY.note(tc.save, tc.recs[getattr(tc, "recs_noted", 0):] + fin, tc.now_after)
        if PEAKCATCH.machine_done(tc):                   # FB9 F1 · a finish only the read of the prose confirmed: the unlocks/marks
            H.peak_events_after(host, tc, noted_late, fin)  # that wait on "a climax this turn" see it now, not a turn late
    try:                                                 # WORLDLINE 12-29 · what this turn did to the wider world, written before any of it is settled
        from . import worldline as WL
        if not tc.fallback:
            WL.after_turn(tc.save, getattr(tc, "auditor_raw", None), tc.turn, tc.now_after, failed=tc.path == "fail", record=host.record)
        wd = getattr(host, "worldline_day", None)
        if wd and (WL.due(tc.save.db, tc.now_after) or WL.needs_more(tc.save.db, tc.now_after)):
            wd(tc.save, tc.now_after, tc.turn)
    except Exception as _e:
        host.record({"tag": "v2_worldline", "turn": tc.turn, "ok": False, "err": f"{type(_e).__name__}: {_e}"[:200]})
    try:                                                 # REALFOLK 12-30 · a state the register lacks is queued
        from . import realfolk as RF
        RF.note(host, tc)
    except Exception as _e:
        host.record({"tag": "v2_real_named", "turn": tc.turn, "ok": False, "err": f"{type(_e).__name__}: {_e}"[:200]})
    gate = getattr(host, "gate_day", None)               # 5E.2 · a closed day with queued matters → one call, after the turn
    if gate and GATE.due(tc.save.db, tc.now_after // 1440) != ([], []):
        gate(tc.save, tc.now_after, tc.turn)
    me = getattr(host, "media_era", None)                # LIVINGWORLD W3 · a world with no medium → one guess from its Meta.json, once
    if me and MEDIA.needs_guess(tc.save):
        me(tc.save, tc.turn)
    sl = getattr(host, "shadow_layers", None)            # LIVINGWORLD W1 · author layer names no model has classified yet → one call, once
    if sl and SHADOW.unclassified(tc.save):
        sl(tc.save, tc.turn)
    fp = getattr(host, "far_places", None)               # FARPLACE 12-29 · real places the story named that the map lacks → one call, once each
    if fp:
        fp(tc.save, tc.turn, tc.now_after)
    open_slots = {o: tc.save.open_slots(o) + tc.save.gen_open(o) for o in [f"place:{tc.here_after}", PC] + tc.present_after}   # N3 · + a made person's blanks
    quotes = SPEECH.quotes_of(tc.narration)
    tc.speech_job = {"quotes": quotes, "speakers": sorted(tc.styles),
                     "cast": {PC: SPEECH.cast_line(tc.save, PC)} | {a: SPEECH.cast_line(tc.save, a)
                                                                     for a in dict.fromkeys(list(tc.styles) + list(tc.present_after))}} \
        if quotes and tc.styles else None
    host.after_turn(tc.turn, tc.player_input, tc.narration, ao, {k: v for k, v in open_slots.items() if v},
                    speech=tc.speech_job) if tc.speech_job else \
        host.after_turn(tc.turn, tc.player_input, tc.narration, ao, {k: v for k, v in open_slots.items() if v})


# ── 3.7 · near death: stop before ⑤ and ask ─────────────────────────────────────────────────────
COLLAPSE = "— แล้ว{n}ล้มลงหมดสติ (ร่างกายถึงขีด: {why}) · หยุดตรงนั้น ห้ามเขียนว่าตายหรือรอด"


def pause_for_death(host, tc):
    """The turn is held, not logged: its plan, with `end` replaced by the collapse, and the Narrator's
    messages are kept in _Durable/pending_turn.json so a reload shows the question again. Undo drops it."""
    why = DEATH.reason_th(tc.near_death)
    tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} {COLLAPSE.format(n=tc.save.name(PC), why=why)}"
    tc.worn_text = host.worn_block() if hasattr(host, "worn_block") else ""
    H.wak_guard(host, tc)
    msgs, _blocks = PB.narrator_messages(tc, host.history_messages())
    DEATH.set_pending(tc.save.db, {"turn": tc.turn, "reason": tc.near_death, "reason_th": why,
                                   "player_input": tc.player_input, "auditor_out": auditor_out_for_log(tc),
                                   "narr_msgs": msgs, "helpers": DEATH.helpers(tc.save, tc.here_after),
                                   "stage": "ask"})
    host.record({"tag": "v2_death_prompt", "turn": tc.turn, "reason": tc.near_death})
    yield {"type": "death_prompt", "turn": tc.turn, "reason": tc.near_death, "reason_th": why}


# ── 6C · a time skip longer than a day ─────────────────────────────────────────────────────────
def skip_gate(host, tc):
    """After ⓪: a stated skip over a day is not walked hour by hour. Without an answer → the window to show (the turn
    stops here, nothing but the pause is written) · with one (/api/v2/skip_choice) → tc.skip_plan for s1_skip."""
    if not (tc.skip and tc.skip[2]) or tc.auto or getattr(tc, "morning_min", None) or not hasattr(host, "peek_skip"):
        return None
    minutes = int(host.peek_skip(tc.index, tc.player_input) or 0)
    if SKIP.size_of(minutes, tc.save.db) == "short":
        return None
    t0 = host.abs_min(tc.index)
    choice = getattr(host, "skip_choice", None)
    if choice is not None:
        tc.skip_plan = {"t0": t0, "minutes": minutes, "choice": choice}
        return None
    return SKIP.window(tc.save, t0, minutes)


def skip_from(host, tc) -> int:
    """LORDFIX 12-29 · where in the player's line the skip itself begins: what stands before it was said and done before the span. The
    shortest tail (cut at a space, outside quotes) the clock still reads as the very same skip. 0 = the line opens with it."""
    raw, now = str(tc.player_input or ""), host.abs_min(tc.index) % 1440
    whole = host.parse_skip(raw, now_clock=now)
    if not whole[2]:
        return 0
    quoted = [m.span() for m in PB.SPEECH_QUOTE.finditer(raw)]
    cuts = sorted({m.end() for m in re.finditer(r"\s+", raw) if not any(a < m.end() < b for a, b in quoted)} | {b for _a, b in quoted})
    return next((i for i in reversed(cuts) if host.parse_skip(raw[i:], now_clock=now) == whole), 0)


def pause_for_skip(host, tc, win: dict):
    SKIP.set_pending(tc.save.db, {"turn": tc.turn, "player_input": tc.player_input, "t0": host.abs_min(tc.index),
                                  "minutes": win["minutes"], "window": win, "stage": "ask"})
    host.record({"tag": "v2_skip_prompt", "turn": tc.turn, "minutes": win["minutes"], "size": win["size"]})
    yield {"type": "skip_prompt", "turn": tc.turn, "window": win}


def s1_skip(host, tc):
    """The skip itself, in a worker so the stream can say how far it is (3 years ≈ 22 s) · leaving mid-skip stops it
    between pieces and joins it BEFORE the turn's rollback restores the checkpoint (no write lands after the restore).
    The clock then moves through the one gate: the whole span by advance_clock (the same number peek_skip priced) — a
    skip cut short (a card it stopped at · death's door) by add_minutes to where it stopped."""
    import queue, threading
    plan = tc.skip_plan
    tc.skip_from = skip_from(host, tc)                   # LORDFIX 12-29 · read before the clock moves
    t0, t1 = int(plan["t0"]), int(plan["t0"]) + int(plan["minutes"])
    q, stop, box = queue.Queue(), threading.Event(), {}

    def work():
        try:
            box["res"] = SKIP.run(tc.save, t0, t1, tc.save.seed(), tc.turn, plan["choice"],
                                  call_json=getattr(host, "gate_call", None), record=host.record,
                                  progress=lambda d, n: q.put((d, n)), cancel=stop.is_set,
                                  sleep_through=bool(getattr(tc, "said_sleep", False)),
                                  no_sleep=bool(getattr(tc, "says_no_sleep", False)))
        except BaseException as e:            # re-raised in the turn's own thread
            box["err"] = e
        finally:
            q.put(None)
    th = threading.Thread(target=work, daemon=True, name="v2-skip")
    th.start()
    try:
        while True:
            item = q.get()
            if item is None:
                break
            yield {"type": "skip_progress", "done": item[0], "of": item[1]}
    finally:
        stop.set()
        th.join()
    if "err" in box:
        raise box["err"]
    res = box["res"]
    went = int(res["to"]) - t0
    if went == int(plan["minutes"]):
        tc.skip_min = host.advance_clock(tc.index, "skip", "none", tc.player_input)
        if tc.skip_min != went:
            host.record({"tag": "v2_skip_clock_mismatch", "turn": tc.turn, "peek": went, "moved": tc.skip_min})
    else:
        host.add_minutes(tc.index, went)
        tc.skip_min = went
    tc.skip_res = res
    chronicle_skip(host, tc)
    card = skip_card(tc)
    tc.events.append({"label": "time_skip", "who": PC, "text": skip_line(card)})
    tc.forced.append(("skip", f"เปิดฉากหลังเวลาผ่านไป{card['words']}" + (f" (ไม่ใช่{card['asked']}ที่ผู้เล่นพิมพ์)" if card.get("asked") else "")
                      + (f" — หยุดที่: {card['stopped_th']}" if card.get("stopped_th") else ""),
                      ("ผ่านไป", "ต่อมา", "หลายวัน", "หลายเดือน", "หลายปี", "สัปดาห์")))
    yield {"type": "skip_news", "turn": tc.turn, **card}


def chronicle_skip(host, tc):
    """CHRONICLE 12-29 · what moved in that span — the undertakings, what is awaited, the world's own history — joins the
    card's news. No answer = the card keeps what the machine alone knows; a skip never fails on it."""
    from . import chronicle as CH
    call, r = getattr(host, "chronicle_call", None), tc.skip_res
    from . import worldline as WL                        # WORLDLINE 12-29 · the world's own events first, in the order of their days
    n = r["news"]
    try:
        told = WL.advance(tc.save, int(r["to"]), tc.turn, getattr(host, "worldline_call", None), host.record, order=str(tc.player_input or ""))
    except Exception as e:
        host.record({"tag": "v2_worldline", "turn": tc.turn, "ok": False, "err": repr(e)[:200]})
        told = []
    if call is None or int(r["to"]) - int(r["from"]) < 1440:
        n["world"] = n["world"] + [t["what"] for t in told]
        return
    acts = SKIP.table(tc.save.db)["activities"]
    did = [acts[a["id"]]["th"] + (f" {a.get('skill') or tc.save.name(a['who']) if a.get('who') or a.get('skill') else ''}")
           for a in (tc.skip_plan or {}).get("choice", {}).get("acts") or [] if a.get("id") in acts]
    try:
        got = CH.update(tc.save, call, t0=r["from"], t1=r["to"], turn=tc.turn, turns=host.recent_turns(8),
                        player=" · ".join(x for x in [str(tc.player_input or "").strip(), *did] if x), engine=n["pc"] + n["close"] + n["world"], record=host.record, told=told)
    except Exception as e:
        host.record({"tag": "v2_chronicle", "turn": tc.turn, "ok": False, "err": repr(e)[:200]})
        got = None
    if not got:
        n["world"] = n["world"] + [t["what"] for t in told]
    if got:
        lines = CH.card_lines(got, r["to"])
        n["projects"], n["waiting"] = lines["projects"], lines["waiting"]
        tc.skip_decision = lines["decision"]              # SIAMFIX · the scene lands on it (prompt/build.time_passed)
        n["world"] = n["world"] + lines["history"]
        tc.skip_recap = got.get("recap") or ""


def skip_card(tc) -> dict:
    """The news card (6C.4) — what the chat shows, the log keeps and the Narrator opens on: built by the machine."""
    r = tc.skip_res
    st = r.get("stopped") or {}
    why = {"card": f"ถึงเวลา {st.get('what', '')}", "near_death": "ร่างกายถึงขีดอันตราย",
           "plot": "มีเรื่องสำคัญเกิดขึ้น"}.get(st.get("why"), "")
    asked = int((tc.skip_plan or {}).get("minutes") or 0)
    return {"from": r["from"], "to": r["to"], "size": r["size"], "words": " " + SKIP.span_words(r["to"] - r["from"]),
            "asked": " " + SKIP.span_words(asked) if asked and asked != r["to"] - r["from"] else "",
            "news": r["news"], "stopped": st or None, "stopped_th": why, "decision": getattr(tc, "skip_decision", "") or "",
            "recap": getattr(tc, "skip_recap", "") or ""}


def skip_line(card: dict) -> str:
    n = card["news"]
    parts = [f"ตัวคุณ: {' · '.join(n['pc'])}" if n["pc"] else "", f"คนใกล้ตัว: {' · '.join(n['close'])}" if n["close"] else "",
             f"โครงการ: {' · '.join(n['projects'])}" if n.get("projects") else "",
             f"กำลังรอ: {' · '.join(n['waiting'])}" if n.get("waiting") else "",
             f"ข่าวในโลก: {' · '.join(n['world'])}" if n["world"] else "",
             f"เรื่องที่วางรอตัวเอกตัดสินตอนเปิดฉาก: {card['decision']}" if card.get("decision") else ""]
    cut = (f"ผู้เล่นขอข้าม{card['asked']} แต่หยุดเมื่อผ่านไป{card['words']} ({card['stopped_th']}) — เล่าว่าผ่านไป{card['words']} "
           f"เท่านั้น ห้ามพูดถึง{card['asked']} · ") if card.get("asked") else ""
    return (cut + f"เวลาผ่านไป{card['words']} (ข่าวสรุปที่ PC รู้ — เล่าเป็นภาพรวม ไม่ไล่ทีละวัน · ฉากก่อนหน้าคือเมื่อ{card['words']}ที่แล้ว "
            f"ไม่ใช่เมื่อครู่) " + " | ".join(x for x in parts if x))


# ── GAZE (10-19) · the look that moves the body ───────────────────────────────────────────────────
def _gaze_t():
    return INTIM.table().get("gaze") or {}


def display_words(text: str) -> list:
    """G4 · the player's line puts a body/clothes on show ("เสื้อหลวมๆ เปิดเผย" · "ชุดรัดเห็นสัดส่วน") — speech stripped."""
    body = re.sub(r'"[^"]*"|“[^”]*”', " ", str(text or ""))
    return [w for w in _gaze_t().get("display") or [] if w in body]


def together_hold(tc, carry: bool = False):
    """G3 (เจ้านาย 'ลดลงเร็วเกินไป') · ARCOOL 12-14 (เจ้านาย 12-14: 'ค่าอารมณ์ทางเพศไม่สัมพันธ์กับฉาก'): while adults share
    the PC's scene their meters cool at the table's `together_cool` rate (half) — slower, never frozen, and without the
    old stim_at restart that re-fed the clock every together turn. Live ต้นแบบ 4: a night slept in the same room held the
    meter at 90 through 563 minutes and then the first turn apart dropped it 34 points in four minutes.
    The tick still runs (day-boundary shame/broken) and the body is only written when something is left in the meter.
    carry=True (before ④'s labels): those together at the turn's start AND end, over a turn of at most a day ("สามชั่วโมง
    ต่อมา ยังนั่งคุยกันอยู่" moves the clock at ① before anything could hold it) get the same half rate over that gap."""
    save = tc.save
    if not INTIM.mature(save) or not (INTIM.table()["arousal"].get("together_holds")) or CUT.away(getattr(tc, "cut", None)):
        return                                           # CUTAWAY · the people on camera are not with the PC
    here = [a for a in tc.present_after if a in save.actors]
    if carry:
        if int(tc.now_after) - int(getattr(tc, "clock0", tc.now_after)) > 1440:
            return
        here = [a for a in here if a in (tc.present or []) or a in (getattr(tc, "skip_stayed", None) or [])]
    if not here:
        return
    cool = INTIM.table()["arousal"].get("together_cool", 0.5)
    for a in [PC] + here:
        if not INTIM.adult(save, a, tc.now_after):
            continue
        bd = INTIM.tick(INTIM.body(save.db, a), tc.now_after, cool_x=cool)
        if int(bd.get("ar") or 0) > 0:
            INTIM.save_body(save.db, a, bd)


# ── TSKIP T7 · what the machine read: "⏩ 06:00 · <the world's date>" after a turn that jumped ───────────────
JUMP_FLOAT_MIN = 60


def clock_float(host, tc) -> list:
    """A floating line when THIS turn jumped the clock (the player's words or the Auditor's time label) by an hour or
    more — the player sees where the story landed, in the same words the clock on the top edge uses."""
    moved = int(tc.skip_min or 0) + int(getattr(tc, "jumped", 0) or 0)
    held = getattr(tc, "skip_held", None)
    if held:                                             # FB8 P5 · the skip waited for the one who came in
        who = tc.save.name(held["npc"]) if held.get("npc") else "มีคน"
        return [{"type": "clock", "text": f"⏸ ไม่ข้ามเวลา — {who}ยังอยู่กับคุณตอนหลับ"}]
    if moved < JUMP_FLOAT_MIN:
        return []
    from . import worldcal as WC
    now = host.abs_min(tc.index)
    day, m = divmod(int(now), 1440)
    try:                                                 # the same words as the clock pill's title (v2clock.js: date.text)
        d = WC.date_of(tc.save.db, day)
        date = (d.get("text") or d.get("story") or "") + (f" · {d['dow_name']}" if d.get("dow_name") else "")
    except Exception:                                    # a world without a calendar: the clock alone
        date = ""
    cut = getattr(tc, "skip_cut", None)                  # FB8 Q8 · stopped short: say why on the screen
    why = f" · หยุดก่อนเวลาที่สั่ง — มีคนเข้ามาหาตอนหลับ" if cut else ""
    return [{"type": "clock", "text": f"⏩ {m // 60:02d}:{m % 60:02d}" + (f" · {date}" if date else "") + why}]
