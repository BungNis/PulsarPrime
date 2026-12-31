"""Turn stage 3: the Auditor and where-ops

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import farplace as FAR
from . import atlas as ATLAS
from . import away as AWAY
from . import intim as INTIM
from . import skipper as SKIP
from . import verdict as VERDICT
from . import whois as WHO
from .beat import registry as REG
from .prompt import build as PB
from .scene import PC
import json
from web.engine._host import TURN as H

# ── moved code ──
def _story_who(tc):
    """PLOTFIX 12-26 · who a story event of this turn (due · forced · placed, not yet seen on the page) takes with it: the people
    of its roles who are here, or everyone here when it names none. None = no story event this turn."""
    sch = getattr(tc, "sched", None) or {}
    beats = [c["plot"]["beat"] for k in ("due", "force", "placed") for c in sch.get(k) or [] if c.get("plot")]
    if not beats:
        return None
    from . import plot as PLOT
    book = PLOT.load_beats(tc.save.db)
    named = {x for b in beats for x in ((book.get(b) or {}).get("role") or {}).values()}
    who = [a for a in tc.present if a in named]
    return who or list(tc.present)


def _story_line(save, c) -> str:
    """The event told to the Narrator as a thing that happens now, not as its signs (live: only a tilting plane)."""
    return (f"เหตุการณ์นี้เกิดขึ้นจริงจนจบในเทิร์นนี้ เขียนให้เห็นตอนเกิดและตอนที่จบแล้ว ครั้งเดียว ไม่ซ้ำ: {c['what']}"
            + (f" · ฉากจบที่{save.place_name(c['to'])}" if c.get("to") else ""))


def _story_move(tc, raw):
    """PLOTFIX 12-26 · an event that must happen this turn and leaves its people elsewhere (card `to`): when the plan has no
    move of the PC there, the machine writes it — before the check, so it is checked like any other label."""
    ev = raw.get("ev") if isinstance(raw, dict) else None
    sch = getattr(tc, "sched", None) or {}
    landed = {x.get("id") for x in ((ev or {}).get("always") if isinstance((ev or {}).get("always"), list) else [])
              if isinstance(x, dict) and x.get("t") == "appt" and x.get("op") == "land"} if isinstance(ev, dict) else set()
    for k in ("due", "placed"):                          # live rerun T4: the plan crashed the plane itself, on time — and left the
        for c in list(sch.get(k) or []):                 # PC's place in the air. Landed = this turn, so it goes the same road
            # SHIPPLAY 12-27 · one with no `to` as well, on the turn it is due: b13 was "landed", never told, and closed as played
            if c.get("plot") and (c.get("to") or k == "due") and not c.get("carried") and c["id"] in landed:
                sch[k].remove(c)
                sch.setdefault("force", []).append(c)
                tc.forced.append((f"appt:{c['id']}", H._story_line(tc.save, c), ()))
    to = next((c["to"] for c in sch.get("force") or [] if c.get("plot") and c.get("to")), None)
    save = getattr(tc, "save", None)
    if not to or to == tc.here or not isinstance(ev, dict) or (save and to in ATLAS.chain(save, tc.here)):
        return raw                                       # SHIPPLAY · a room of the place is the place already
    ship = ATLAS.ship_goes(save, tc.here, to) if save else None
    mine = lambda x: isinstance(x, dict) and x.get("t") == "move" and x.get("who") == PC
    for p in ("always", "ok", "fail"):
        if isinstance(ev.get(p), list):
            ev[p] = [x for x in ev[p] if not mine(x)]
    ev["always"] = (ev.get("always") if isinstance(ev.get("always"), list) else []) + [{"t": "move", "who": PC, "to": to}]
    if ship:                                             # their own ship arrives: they stay aboard, in the room the plan has them in
        at = raw.get("pc_at")
        raw["pc_at"] = at if isinstance(at, str) and ship in ATLAS.chain(save, at) else tc.here
    elif raw.get("pc_at"):
        raw["pc_at"] = to
    return raw


def s3_auditor(host, tc):
    H.stall_begin(tc)                                    # V1FEEL A1 · the scene has been standing still — say so now
    H.said_prep(host, tc)
    # PLANFREE 11-14 · move the plan's current step on the player's NARRATION before the Auditor sees it, so the
    # Auditor writes one coherent turn against the adapted step instead of adapting a turn late.
    try:
        from . import shortplan as _sp
        for _ev in _sp.pre_adapt(tc.save, tc.present, tc.player_input, tc.now_min, tc.turn):
            host.record({"tag": "v2_shortplan", "turn": tc.turn, **_ev})
    except Exception as _e:
        host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "pre_adapt_error",
                     "why": f"{type(_e).__name__}: {_e}"[:200]})
    msgs, blocks = PB.auditor_messages(tc)
    host.record_blocks("auditor", tc.turn, msgs, blocks)
    first = None                                                    # a usable plan held while repair is asked
    for attempt in (1, 2):                                          # 2.4.3: one retry
        tc.auditor_tries = attempt
        bc = REG.BeatCtx(tc.save, tc.turn, tc.here, tc.present, tc.eligible, tc.now_min)
        bc.player_input = tc.player_input
        bc.eligible += [a for a in WHO.near(tc) if a not in bc.eligible]      # LORDFIX 12-29 · sent for, minutes away
        _last = host.recent_turns(1) if hasattr(host, "recent_turns") else []
        bc.said_before = str((_last[-1].get("narrator") if _last else "") or "")   # SIAMFIX · the sum agreed on the last page (items.stated_sum)
        bc.story_who = _story_who(tc)                              # PLOTFIX · a story event may carry people off the map's roads
        bc.story_to = {c["to"] for k in ("due", "force", "placed") for c in (getattr(tc, "sched", None) or {}).get(k) or []
                       if c.get("plot") and c.get("to") and not c.get("carried")}
        bc.skip_read = bool(tc.skip and tc.skip[2])                 # TSKIP T6 · the table already moved the clock
        bc.time_est = bool(getattr(tc, "time_est", None))           # PLAYAID T · the Auditor estimates the length
        bc.waking = getattr(tc, "auto", "") == "wake"
        bc.carry_on = bool(getattr(tc, "carry_on", False))          # VOICEPLAY V1 · /เล่นต่อ: the PC may skip time on their own
        raw = host.auditor_json(msgs, attempt)
        if attempt == 1 and not getattr(tc, "recall_asked", False) and hasattr(host, "recall_ask"):
            from . import recap as _RC
            _rq = H._recall_request(raw, _RC.table().get("recall_ask_max", 2))
            if _rq:
                tc.recall_asked = True
                _parts, _hit = [], set()
                for _it in _rq:
                    try:
                        _got = host.recall_ask(_it["q"], tc.save, tc.here)
                    except Exception:
                        _got = []
                    for _t, _ln in _got or []:
                        _hit.add(_t)
                        _parts.append(f"[T{_t}] {_ln}")
                tc.ai_recall_text = "\n".join(_parts)[: int(_RC.table().get("recall_ask_chars", 1800))]
                host.record({"tag": "v2_recall_ask", "turn": tc.turn, "queries": len(_rq),
                             "p": [round(x["p"], 2) for x in _rq], "turns": len(_hit),
                             "chars": len(tc.ai_recall_text)})
                _res = tc.ai_recall_text or "(nothing found in the earlier turns)"
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": "[RECALLED]\n" + _res
                                + "\n\nNow answer with the plan JSON only."}]
                continue
        if REG.plan_ok(raw):
            raw = _story_move(tc, raw)
            tc.auditor_raw = raw
            bc.final = attempt == 2
            H.skip_together(tc, raw, bc)
            FAR.into_labels(tc, raw)                            # FARPLACE 12-29 · real towns the map lacks, named in the answer's own list
            from . import realfolk as RF                       # REALFOLK 12-30 · the minister in the cast is that one person of the register
            for a in RF.into_labels(tc, raw):
                host.record({"tag": "v2_real_met", "turn": tc.turn, "id": a})
            for made, a in WHO.into_labels(tc, raw):            # LORDFIX 12-29 · a second card for someone who has one
                host.record({"tag": "v2_promote_dup", "turn": tc.turn, "id": a, "wanted": made})
            tc.checked = REG.check_plan(raw, bc)
            far = PB.voyage_of(tc, raw) if attempt == 1 and not bc.story_to else None      # SIAMFIX · before every other question: it costs weeks
            if far:
                host.record({"tag": "beat_repair", "turn": tc.turn, "voyage": list(far)})
                first = None
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.voyage_note(tc, far)}]
                continue
            away = [n.split(":", 1)[1] for n in tc.checked["notes"] if n.startswith("cast_not_in_scene:")]
            away += [a for a in H.gone_in_beats(tc) if a not in away]   # 10-20 AWAY (probe A4: the beats walked her back in)
            things = H.things_unlabelled(tc)
            names = H.names_unlabelled(tc)
            # STABLE 1b · the planner said where the PC ends up (pc_at) → that answer stands, the word reader is only for a
            # plan without it (เจ้านาย 10-24: not "ระบบที่ไม่ได้ฉลาดเรื่องจับคำ")
            goes = H.place_unlabelled(tc) if not tc.checked["plan"].get("pc_at") else []
            clash = [n.split(":", 1)[1] for n in tc.checked["notes"] if n.startswith("pc_at_conflict:")]
            nexts = H.next_unlabelled(tc)
            errand = H.errand_unlabelled(tc)                    # 10-20 AWAY (probe A3)
            close = H.intimacy_unlabelled(tc)
            trig = H.trigger_unlabelled(tc)
            selfh = H.solo_unlabelled(tc)                       # CLIMAX C5 · her own hand while she gives
            realm = H.realm_unlabelled(tc)
            power = H.power_unlabelled(tc)
            call = H.call_unlabelled(tc)
            heart = H.heart_unlabelled(tc)
            need = H.need_unlabelled(tc)                        # NEEDFIX · the player wrote a body act, the plan has no need label
            dress = H.dress_unlabelled(tc)                      # DRESSFIX2 · the beats undress with no dress label
            putdown = H.putdown_unlabelled(tc)                  # CLARITY5 C3 · the beats put a held thing down, no item label
            dact = H.dress_for_act(tc)                          # CLARITY5 C4 · the act needs skin, the clothes are still worn
            # GROW live (DeepSeek 10-17): "จับมือเธอ…ผมรักคุณ เป็นคนรักกันนะ" — the hand on hers took the one retry as an
            # intimacy question and the standing was never asked (2/2). The heart question rides with any other repair.
            short = H.heart_short(tc)                           # SHIPPLAY 12-27
            hx = ("\n" + PB.heart_note(tc, heart)) if heart else ("\n" + PB.heart_short_note(short)) if short else ""
            nx = ("\n" + PB.need_note(tc, need)) if need else ""
            vd = VERDICT.missing(raw)                            # LORDFIX 12-29 · asked to decide, nothing decided: rides with any other repair
            hx += ("\n" + VERDICT.FIX.replace("{asked}", vd)) if vd else ""
            if (close or trig or selfh) and attempt == 1 and not away and not goes:
                # PACE (pacerate 10-12): a card's trigger met by the player's own line, no label for it — asked in the same
                # one retry as the intimacy question (DeepSeek labelled it alone 1 turn in 5)
                host.record({"tag": "beat_repair", "turn": tc.turn, **({"intimate": close} if close else {}),
                             **({"trigger": [list(x) for x in trig]} if trig else {}), **({"solo": selfh} if selfh else {})})
                first = (tc.checked, bc, raw)
                note = "\n".join(x for x in (PB.intimacy_note(tc, close) if close else "", PB.trigger_note(tc, trig) if trig else "",
                                             PB.solo_note(tc, selfh) if selfh else "") if x)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": note + hx}]
                continue
            when = H.appt_unlabelled(tc)
            if when and attempt == 1 and not away and not goes:
                host.record({"tag": "beat_repair", "turn": tc.turn, "appt": list(when)})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.appt_note(tc, *when) + hx}]
                continue
            if goes and attempt == 1 and not away:
                host.record({"tag": "beat_repair", "turn": tc.turn, "goes": goes,
                             **({"need": [a for a, _w in need]} if need else {})})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.move_note(tc, goes) + nx + hx}]
                continue
            if need and attempt == 1 and not away and not goes:
                host.record({"tag": "beat_repair", "turn": tc.turn, "need": [a for a, _w in need]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.need_note(tc, need) + hx}]
                continue
            if dress and attempt == 1 and not away and not goes:
                # VOICEFIX DRESSFIX2 · the beats undress but no label: the state would stay "worn" and the next turn
                # undresses again. Asked once, in the same retry language as every other missing label.
                host.record({"tag": "beat_repair", "turn": tc.turn,
                             "dress": [[a, d] for a, _w, d in dress]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.dress_note(tc, dress) + hx}]
                continue
            if putdown and attempt == 1 and not away and not goes:
                # CLARITY5 C3 · the state moves only through the label; asked once, beside every other missing label.
                host.record({"tag": "beat_repair", "turn": tc.turn, "putdown": [a for a, _w, _m, _n in putdown]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.putdown_note(tc, putdown) + hx}]
                continue
            if dact and attempt == 1 and not away and not goes:
                # CLARITY5 C4 · asked once: the act's label says skin is needed, [DRESS] says the clothes are still on.
                host.record({"tag": "beat_repair", "turn": tc.turn, "dress_act": [a for a, _x, _s in dact]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.dress_act_note(tc, dact) + hx}]
                continue
            if errand and attempt == 1 and not away and not goes:
                # 10-20 AWAY live probe A3: "ไปตักน้ำจากไหในครัวมายกให้ แล้วยืนกอดอกอยู่ข้างโต๊ะ" — no exit, the errand done
                # and back in one turn (เจ้านาย: "ไปเอาน้ำ เทิร์นต่อมามันกลับมาเลย"). The plan's own line says they go; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "errand": [e[0] for e in errand]})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.errand_note(tc, errand) + hx}]
                continue
            if nexts and attempt == 1 and not away and not goes and not errand:
                host.record({"tag": "beat_repair", "turn": tc.turn, "next": nexts})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.next_note(tc, nexts) + hx}]
                continue
            if names and attempt == 1 and not away and not things:
                # 5A run a (2026-10-01 T35): the baker "told her name" in the beats with no promote label; two turns
                # later the Narrator called her "ฮันนา" — a named person with no card. Seen, so asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "names": names})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.names_note(names) + hx}]
                continue
            if things and attempt == 1 and not away:
                # 4-i run a (2026-10-01): with [ITEMS] in plain view the Auditor still wrote "he bites the bread"
                # with no label on 4 of 6 thing-turns — the same shape as the cast drift above: a contradiction
                # the machine can see (the player handles a thing, the plan moves nothing), so it asks once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "things": things, **({"realm": realm} if realm else {})})
                first = (tc.checked, bc, raw)
                # 6D live run b (T7): "help the guard catch the THIEF" — the thing repair took the one retry, the faction
                # favor was never asked: one repair message carries both questions
                note = PB.things_note(things) + (("\n" + PB.realm_note(tc, realm)) if realm else "")
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": note + hx}]
                continue
            if power and attempt == 1 and not away:
                # 6E live run a (10-03): "use my gift to read marta" · "blink back to the inn" — no power label on any of 3
                # (the blink became a 2-minute walk). The player's own words say a power is used; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "power": power})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.power_note(tc, power) + hx}]
                continue
            if call and attempt == 1 and not away and not goes:
                # UNLK 9 live (DeepSeek 10-15): "เรียกผมว่า 'พี่' เถอะ" with the `call` type listed — no label (0/1),
                # the asked word would live only as long as the history. The player's own words say it; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "call": call})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.call_note(tc, call) + hx}]
                continue
            if short and attempt == 1 and not away and not goes:
                host.record({"tag": "beat_repair", "turn": tc.turn, "heart_short": short})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.heart_short_note(short)}]
                continue
            if heart and attempt == 1 and not away and not goes:
                # GROW B · "เป็นแฟนกันนะ" with the status type listed — the same trap as every new label (ป้ายใหม่ต้องมี
                # ถามซ้ำ): the player's own words say the standing may change; asked once, the Auditor may say no.
                host.record({"tag": "beat_repair", "turn": tc.turn, "heart": heart})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.heart_note(tc, heart)}]
                continue
            if realm and attempt == 1 and not away and not goes and not things:
                # 6D live run a (10-03): a crate kicked over in front of the guard · a fine "paid" · the guard helped to
                # catch a thief — not one law/faction label (7/14). The player's own words say it; asked once.
                host.record({"tag": "beat_repair", "turn": tc.turn, "realm": realm})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.realm_note(tc, realm) + hx}]
                continue
            if clash and attempt == 1 and not away:
                host.record({"tag": "beat_repair", "turn": tc.turn, "pc_at": clash})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.pc_at_note(tc, clash[0]) + hx}]
                continue
            if away and attempt == 1:
                # Measured on the first real run (2026-09-30 T1): the beats walked the PC downstairs to
                # Marta with no move label → state kept the PC upstairs, the cast lost Marta, and two
                # turns later the plan (rightly, by state) had the PC alone in the room the prose had
                # left. A cast member the machine cannot place is a contradiction it CAN see, so it asks
                # once more with the reason, instead of cutting silently and letting the two drift.
                host.record({"tag": "beat_repair", "turn": tc.turn, "away": away})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": PB.repair_note(tc, away) + hx}]
                continue
            if vd and attempt == 1:
                host.record({"tag": "beat_repair", "turn": tc.turn, "verdict": vd})
                first = (tc.checked, bc, raw)
                msgs = msgs + [{"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                               {"role": "user", "content": hx.strip()}]
                continue
            break
        host.record({"tag": "v2_auditor_bad", "turn": tc.turn, "attempt": attempt,
                     "why": "no_reply" if raw is None else "shape"})
    else:
        if first:                    # the repair came back broken → the first plan (cut + noted) still stands
            tc.checked, bc, tc.auditor_raw = first
        else:
            tc.fallback = True
            tc.checked = REG.fallback_plan(tc.player_input)
            host.record({"tag": "beat_fallback", "turn": tc.turn})
    for r in tc.checked["rejected"]:
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, **r})
    for n in tc.checked["notes"]:
        if n != "fallback":
            host.record({"tag": "beat_note", "turn": tc.turn, "note": n})
    tc.plan = tc.checked["plan"]
    from . import force as FORCE                         # PCFORCE P1 · tendency plan → veto / cool-down / cap
    tc.plan, finfo = FORCE.screen_plan(tc.save, tc.plan, present=tc.present, now=tc.now_min,
                                       turn=tc.turn, here=tc.here)
    tc.force_scene = bool(tc.plan.get("force"))          # P2 · this turn plays a forced-PC scene
    if finfo:
        host.record({"tag": "v2_force_plan", "turn": tc.turn, **finfo})
    return REG.BeatCtx(tc.save, tc.turn, tc.here, tc.present, tc.eligible, tc.now_min) if tc.fallback else bc


def _where_far(host, tc, op, was, wops) -> bool:
    """LWFIX 12-13 · an Auditor where-op of an NPC is a walk, not a teleport: the machine's way (gates as if open) decides.
    → True when there is no way at all (not moved · tc.where_held). The far-but-possible case moves and is held by _where_hold."""
    save, who, to = tc.save, op[1], op[2]
    frm = was.get(who)
    tc.where_far = getattr(tc, "where_far", {})
    if who == PC or not frm or frm == to or frm not in save.places or to not in save.places:
        return False
    if any(w == PC and d == to and was.get(PC) == frm for w, d in wops) \
            or any(o[0] == "travel" and o[2] == to for o in tc.ops) and getattr(tc, "here", None) == frm:
        return False                                      # carried with the PC: the PC's own travel already counts the minutes
    r = ATLAS.find(save, frm, to, who=who, t_min=tc.now_min, _free=True)
    if not r["ok"]:
        tc.where_held.append(who)
        host.record({"tag": "v2_where_noway", "turn": tc.turn, "who": who, "from": frm, "to": to, "why": r["why"]})
        return True
    if int(r["min"]) > int(ATLAS.table(save.db)["in_turn_max_min"]):
        tc.where_far[who] = int(r["min"])
    return False


def _where_hold(host, tc, op, was):
    """LWFIX 12-13 · …the far one arrives, and is on an arrival hold (away) for the minutes of the way."""
    mins = (getattr(tc, "where_far", None) or {}).get(op[1])
    if not mins:
        return
    save = tc.save
    what = "เดินทางไป" + str((save.places.get(op[2]) or {}).get("name") or op[2])
    AWAY.mark(save.db, op[1], tc.now_min, mins, what, op[2])
    tc.where_travel = getattr(tc, "where_travel", []) + [(op[1], op[2], what, int(tc.now_min) + mins)]
    tc.away_new = getattr(tc, "away_new", []) + [(op[1], op[2], what, int(tc.now_min) + mins)]   # same end-of-turn line as an errand: still gone
    host.record({"tag": "v2_where_travel", "turn": tc.turn, "who": op[1], "from": was.get(op[1]), "to": op[2], "min": mins})


def apply_where_ops(host, tc):
    """④ · the where-ops (they decide who is here) and the PC's travel. FACEHAB H2 12-12: the one place an Auditor/brain walk moves an NPC."""
    save = tc.save
    wops = [(op[1], op[2]) for op in tc.ops if op[0] == "where"]
    tc.tremor_held = []
    tc.where_held = []                                    # LWFIX 12-13 · no way there at all: the where-op is dropped
    was = {w: save.where(w) for w, _d in wops}            # where each stood BEFORE any move of this turn (the PC's move may come first)
    for op in tc.ops:
        if op[0] == "where":
            # FACEHAB H2 12-12 · weak legs (tremor >= weak_lv): an NPC is not walked off on their own — unless carried: another body
            # that stood in the same place goes to the same place this turn (the PC's own where-op counts)
            carried = [w for w, d in wops if w != op[1] and d == op[2] and was[w] == was[op[1]]]
            if INTIM.weak_stay(save, op[1], op[2], tc.now_min, carried):
                tc.tremor_held.append(op[1])
                host.record({"tag": "v2_tremor_hold", "turn": tc.turn, "who": op[1], "path": "auditor_where"})
                continue
            if _where_far(host, tc, op, was, wops):       # LWFIX 12-13 · no way there → stays · far → moved, but gone for the way's minutes
                continue
            save.set_where(op[1], op[2])
            _where_hold(host, tc, op, was)
        elif op[0] == "travel":                          # 6A.2 · the machine's minutes for the way the PC went
            tc.travel = {"to": op[2], "min": op[3], "by": op[4], "legs": op[5]}
            from .cosmos import journey as _jr           # MAPGEN G5.1 · fuel moves with the journey (no-op without World/cosmos)
            _jr.after_travel(save, tc.travel)


def long_trip_of(save, travel) -> bool:
    """MAPGEN G5b · a cosmos journey longer than the table's long_trip_min (hours to days)."""
    from .cosmos import world as _cw, journey as _jr
    # FARPLACE 12-29 · any journey that long, not a cosmos one only: 34 days by steamer were added to the clock in one lump, nobody ate or slept
    # … and a night boat of eight hours landed the prince in London in his nightclothes: on the ground four hours is already a journey
    from . import trip as _trip
    return int(travel.get("min") or 0) > (int(_jr.cfg()["long_trip_min"]) if _cw.enabled(save.db) else _trip.FAR)


def run_long_trip(host, tc):
    """MAPGEN G5b (G5.9) · the PC's journey over long_trip_min lives through skipper.run - the code a player's time skip uses - for exactly the
    journey's minutes: bodies, routines, away, off-screen life advance day by day, NPCs cross space only by the part-A guard (never earlier
    than real time). The PC is already at the destination (the where-op) and the fuel already moved (after_travel); the `travel` act keeps the
    skipper from sending them 'home'. The clock moves ONCE, by what the skipper lived; the Narrator opens on the arrival like after a skip."""
    save, mins = tc.save, int(tc.travel["min"])
    from .cosmos import world as _cw
    from . import farplace as _far
    from . import trip as TRIP                           # FARPLACE 12-29 · the friend on the same train is not walked home by his timetable
    TRIP.start(save, [op[1] for op in tc.ops if op[0] == "where" and op[1] != PC and op[2] == tc.travel["to"]])
    t0 = host.abs_min(tc.index)
    choice = {"acts": [{"id": "travel", "share": 1, "place": save.here()}], "stop": None}
    res = SKIP.run(save, t0, t0 + mins, save.seed(), tc.turn, choice,
                   call_json=getattr(host, "gate_call", None) if mins >= 1440 else None, record=host.record, fate=False)   # the PC is already at the far end: no stop on the road · a walk of hours spends no call: the gate after the turn takes the day
    went = int(res["to"]) - t0
    host.add_minutes(tc.index, went)
    tc.elapsed_min += went
    tc.skip_min = (tc.skip_min or 0) + went
    tc.skip_plan, tc.skip_res, tc.long_trip = {"t0": t0, "minutes": mins, "choice": choice}, res, True
    tc.road = not _cw.enabled(save.db)
    card = H.skip_card(tc)
    tc.events.append({"label": "time_skip", "who": PC, "text": H.skip_line(card)})
    how = "การกระโดด" if _cw.enabled(save.db) else (_far.ride(save, tc.travel.get("legs")) or "ทางไกล")
    tc.forced.append(("skip", f"เปิดฉากเมื่อมาถึง{save.place_name(save.here())}หลังเดินทางด้วย{how}นาน{card['words']} (การเดินทางจบแล้ว ตัวละครอยู่ที่หมายแล้ว)",
                      ("เดินทาง", *(["กระโดด"] if how == "การกระโดด" else ["ระหว่างทาง"]), "มาถึง", "ถึงแล้ว", "ผ่านไป")))
    host.record({"tag": "v2_long_trip", "turn": tc.turn, "to": tc.travel["to"], "min": mins, "lived": went})
