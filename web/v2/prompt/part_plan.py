"""Worn phrases, crowd, plan text

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from .. import circle as CIRCLE
from .. import verdict as VERDICT
from web.engine._host import BUILD as H

# ── moved code ──
def _ride_words(save, travel) -> str:
    """FARPLACE 12-29 · what carried them on a long way (steamer, railway), when the map says so."""
    from .. import farplace as FAR
    w = FAR.ride(save, travel.get("legs"))
    return f" (โดย{w})" if w else ""


def worn_waks_block(ws: list) -> str:
    """วรรค guard · the phrases (between spaces) this narrator wrote in 2 of its last 4 turns. ROOM tier, like
    [WORN_PHRASING] (a hard NEVER on wording leaked 13/30 there): the fact stays, the words go."""
    if not ws:
        return ""
    return ("[WORN_WAK] These phrases are yours, written in at least 2 of your last 4 turns: " + " · ".join(f"“{w}”" for w in ws) +
            " — the reader already has them. What is still true (a posture held, a sound still going, the room) stays true "
            "WITHOUT being written again: write only what changed this turn, or bring it back through a new image, sense or "
            "angle. Never contradict it; never swap one word to keep the same line.")


def shape_line(tc) -> str:
    """6E · the PC in another shape: how they look now, and who here sees a stranger (knowledge decides, 14.2)."""
    from .. import powers as P
    f, fd = P.form_of(tc.save.db, "pc")
    if not f:
        return ""
    s = P.strangers_to(tc.save, "pc", tc.present_after)
    return (f"[SHAPE] {tc.save.name('pc')}อยู่ในร่าง: {fd.get('looks', f)}"
            + (f" — {', '.join(tc.save.name(a) for a in s)} เห็นเป็นคนแปลกหน้า ไม่รู้ว่าเป็นเขา (ห้ามให้เรียกชื่อหรือปฏิบัติแบบคนรู้จัก)" if s else ""))


def crowd_role(tc, role) -> str:
    """6D.4 · a cast role "crowd:s3" = that slot's person as the machine drew them (the same face as last time)."""
    r = str(role or "")
    if r.startswith("crowd:"):
        c = next((x for x in getattr(tc, "crowd", None) or [] if x["slot"] == r[6:]), None)
        if c:
            return c["th"] + (f", {c['look']}" if c["look"] else "")
    return r


def intimate_now(tc) -> bool:
    """FB7 12-05 · this turn is an intimate one (an act ran, a pose was set, or two bodies are still joined)."""
    if getattr(tc, "intim_out", None) or getattr(tc, "pose_out", None):
        return True
    try:
        from .. import joined as JD
        return any(JD.get(tc.save, a) for a in ["pc"] + list(getattr(tc, "present_after", None) or []))
    except Exception:
        return False


POSE_ANCHOR = ("[TURN_DIRECTIVE — governs THIS turn on posture] ฉากใกล้ชิด: ผู้อ่านต้องรู้ทุกเทิร์นว่าแต่ละคนอยู่ท่าไหน · "
               "เขียนท่าของทุกคนในฉากให้เห็นบนหน้าอย่างน้อยคนละหนึ่งประโยค: ยืน/นั่ง/คุกเข่า/นอน/คร่อม · หันหน้าไปทางไหน · "
               "ใครอยู่สูงกว่า · ส่วนไหนของใครแนบหรืออยู่ตรงไหนของอีกคน (มือ ปาก สะโพก ขา) · ท่าเดิม = บอกสั้นๆ ด้วยภาพใหม่ "
               "ห้ามลอกประโยคเดิม · เปลี่ยนท่า = เขียนการขยับทีละจังหวะว่าใครพาใครไปอยู่ท่าไหน · ห้ามใส่ตัวเลข · "
               "ความยาวเทิร์นนี้ราว 1,500–2,000 ตัวอักษร ส่วนที่เพิ่มให้ร่างกาย (ท่า ส่วนไหนทำอะไร ขนาดและความลึกทำอะไรกับร่างที่รับ "
               "อาการที่ห้ามไม่ได้) ไม่ใช่ห้อง ไม่ใช่สรุป")
# FB7 live 12-05: in plan_text the anchor was obeyed 3/6 turns (pose named) and the turns stayed 915–1,412 chars —
# moved to the per-turn directive layer (exempt from the lens cap), where the size directive is obeyed every turn


def pose_anchor(tc, plan) -> str:
    """FB7 · the postures of this turn as one line the Narrator must put on the page (the PC's from plan.pc_pos too —
    it is often not a cast row)."""
    save = tc.save
    rows = []
    seen = set()
    for c in plan.get("cast") or []:
        if c.get("id") and c.get("pos"):
            rows.append(f"{save.name(c['id'])}: {c['pos']}")
            seen.add(c["id"])
    if "pc" not in seen and str(plan.get("pc_pos") or "").strip():
        rows.append(f"{save.name('pc')}: {plan['pc_pos']}")
    return POSE_ANCHOR + (" · ท่าตอนนี้ — " + " || ".join(rows) if rows else "")


# PCLEAD 12-23 · เจ้านาย: "ลดลงสักหน่อยให้ผู้เล่นมีบทบาทมากขึ้น" → ก. = the others talk on naturally, but the turn stops where one of
# them asks / invites the PC. Measured on real turns (docs/reports/pclead_2026-12-23): the [WALL] in the core alone lost to the turn's stack,
# so the end of the turn and the PC's own words are said again in the frame, last. /เล่นต่อ, a cut-away and a sleeping PC keep END_OPEN.
END_OPEN = ("[END] จบเทิร์นที่จุดที่ผู้เล่นตอบได้ · ห้ามตัดสินใจแทนผู้เล่น · จบได้ทั้งการเปลี่ยนแปลง บทพูด หรือภาพ — "
            "ไม่ต้องเป็นคำถาม · จบที่ขอบเขตสมบูรณ์ ห้ามทิ้งประโยคค้างหรือเศษวรรค")
# PCTALK 12-24 · เจ้านาย: ก. was too quiet — the PC chats back again; the turn stops at a CHOICE, not at every question.
# 12-25 · replayed on the owner's real turns: an invitation / "come in" / a condition was answered by a nod or by walking along → named here.
END_HAND_OVER = ("[END] คุยโต้ตอบกันต่อได้ตามธรรมชาติ · คำถามทั่วไปไม่ต้องหยุด {pc}ตอบเองสั้น ๆ ได้ ทั้งเทิร์นรวมกันหนึ่งหรือสองประโยค ห้ามเกินสอง · แต่ทันทีที่มีเรื่องที่{pc}ต้องตัดสินใจ "
                 "(ชวน เรียกให้ตามไปหรือเข้าบ้าน เสนอที่พักหรืองาน ขอ สั่ง ให้เลือก ให้สัญญา ถามความรู้สึก ความลับ หรือเรื่องตัวตนและอดีตที่ผู้เล่นยังไม่ได้เล่า) บทพูดนั้นคือจุดจบของเทิร์น "
                 "{pc}ยังไม่ตอบ ไม่พยักหน้า ไม่เดินตาม · คนอื่นเดินนำหรือเปิดประตูรอได้ แต่{pc}ยังอยู่ที่เดิม · ถ้าไม่มี "
                 "จบเมื่อบทสนทนาถึงจังหวะพัก · จบด้วยประโยคสมบูรณ์ ห้ามทิ้งประโยคค้างหรือเศษวรรค")


def player_holds_pc(tc) -> bool:
    """The PC is on the page and the player is the one playing them this turn."""
    return not (getattr(tc, "carry_on", False) or getattr(tc, "asleep_turn", False) or H.away(tc))


def hand_over_end(tc) -> str:
    return END_HAND_OVER.replace("{pc}", tc.save.name("pc")) if player_holds_pc(tc) else ""


def pc_lines_line(tc) -> str:
    """PCTALK · the very last line of the frame: the PC may chat, the player decides and acts."""
    if not player_holds_pc(tc):
        return ""
    from . import wants as W
    pc, words = tc.save.name("pc"), H.player_words(tc)
    have = f"{pc} says these once, as written: {' / '.join(words)}. " if words else ""
    if not W.held(tc):                                   # WANTS 12-26 · their line went missing: it opened on the answer
        have = W.typed_words(pc, words)
    return (f"[PC LINES] {have}When someone here talks with {pc}, {pc} talks back: one or two short spoken lines of small talk in the whole turn, never more than two (the typed words are not counted), in \"quotes\", in their own voice, "
            f"spread through the exchange (none when nobody talks to {pc}), before any point of choice. They make up no fact about {pc}'s past or life. "
            f"The talk is words only: beside a line {pc} gets at most a look or a smile, never handles, moves or takes a thing. "
            f"{pc} does no action [PLAYER] did not give, and never agrees, refuses, promises, invites or decides: at such a point the "
            f"turn ends and the player answers. An invitation, an order or a condition (come with me, come in, work for it, answer me honestly) is such a "
            f"point even when nobody asks a question: a nod, a yes, a thank-you for the offer or walking along IS deciding. Whoever leads may go ahead; "
            f"{pc} is still standing where [PLAYER] left them when the turn ends.")


def story_event(tc) -> list:
    """PLOTFIX 12-26 · the story events that happen THIS turn (the machine's: led up to, or landed by the plan)."""
    return [c for c in (getattr(tc, "sched", None) or {}).get("force") or [] if c.get("plot")]


def event_block(tc) -> str:
    """The event as an order of its own. Live rerun T4: as one more line among the facts it lost to the postures (everyone still
    strapped in) and to "hand the turn over" — the plane only shook while the map already had them on the beach."""
    ev = story_event(tc)
    if not ev:
        return ""
    to = next((c["to"] for c in ev if c.get("to")), None)
    return ("[EVENT] (this turn's main thing — it outranks the postures, the length and where a turn usually stops) "
            + " · ".join(str(c["what"]) for c in ev)
            + " → first the player's own line, briefly; then the event ITSELF happens on the page, start to finish; "
            + (f"the last paragraphs are AFTER it, at {tc.save.place_name(to)}: what is seen, heard and felt there, and who is there. " if to
               else "the last paragraph is after it. ")
            + "Signs that it is coming are not the event. Told as it is lived, never announced or explained.")


def refused_facts(tc) -> list:
    """LORDFIX 12-29 · a thing the world does not have fails alone: the whole ride out of the city was dropped because of one paper."""
    rows = list(getattr(tc, "refused", None) or [])
    return rows + ["มีแค่ข้อข้างต้นที่ไม่สำเร็จ การกระทำและคำพูดอื่นใน [PLAYER] เกิดขึ้นตามปกติ"] if rows else []


def plan_text(tc) -> str:
    """The Narrator's frame: facts + goal + boundaries. The Auditor's beats/cast do/say are NOT sent — the
    Narrator chooses the how. (2026-11-14 fact+frame cut; see docs/reports/constraint_audit_2026-11-14.)"""
    from . import wants as W
    save, plan = tc.save, tc.plan
    signs = H.sign_plan(tc)                                    # BODYSIGN · a fact of this turn
    sign_chg = [f"ร่างกายของ{save.name(a)}: {(c.get('words') or [''])[0]}"
                for a, c in (signs or {}).items() if c.get("words")]
    changes = VERDICT.fact(tc) + list(tc.change_lines) + sign_chg + refused_facts(tc) \
              + [line for _k, line, _w in (getattr(tc, "forced", None) or []) if line and not _k.startswith("appt:pb_")]
    event = event_block(tc)
    goal = str((plan.get("act") or {}).get("intent") or "").strip() or tc.player_input
    chars = []
    close = intimate_now(tc)                               # FB7 12-05 · in an intimate scene every posture is on the page
    for c in plan.get("cast") or []:
        who = save.name(c["id"]) if c.get("id") else f"({crowd_role(tc, c.get('role'))} — ไม่มีชื่อ)"
        bits = [who]
        if c.get("pos") and not event:                    # PLOTFIX · where they sat before the event is not where it leaves them
                                                          # วรรค guard · an unchanged posture is already on the page
            from .. import postcheck as PC_
            same = c.get("id") and PC_.same_pos(c["pos"], (getattr(tc, "prev_pos", None) or {}).get(c["id"]))
            if close:                                     # FB7 (เจ้านาย: "อ่านแล้วไม่แน่ใจว่ากำลังอยู่ท่าไหน") — DeepSeek
                bits.append(("ท่า (เดิม — บอกซ้ำสั้นๆ ด้วยคำใหม่): " if same else "ท่า: ") + str(c["pos"]))   # 12/15 turns no pose
            else:
                bits.append(("อยู่ (ท่าเดิมจากเทิร์นก่อน — ผู้อ่านรู้แล้ว ไม่ต้องบรรยายซ้ำ): " if same else "อยู่: ") + str(c["pos"]))
        if c.get("emo"):                                 # 5C.3 · the catalog's words, not the ids
            from .. import emo as EMO
            bits.append("อารมณ์: " + "·".join(EMO.word(k, l) for k, l in EMO.parse(c["emo"])[0]))
        # how this person talks — a fact, not a planned line (the old [CAST] style_th rode on the say item)
        if c.get("id"):
            try:
                from .. import speech as SPEECH
                st = SPEECH.style(save, c["id"], "pc", c.get("emo"), tc.seed, tc.turn)
                w = SPEECH.style_words(save, c["id"], "pc", st) if st else ""
                if w:
                    bits.append("พูด: " + w)
            except Exception:
                pass
        chars.append(" · ".join(bits))
    must_not = [
        "ห้ามเพิ่มคนที่มีชื่อนอกจาก [PRESENT]/[CHARACTERS]",
        f"ห้ามย้ายออกจาก{save.place_name(tc.here_after)} เว้นแต่บรรทัดผู้เล่นพาออก",
        "ห้ามให้เวลาผ่านเกิน [TIME]" + (" — เวลาที่ผู้เล่นพิมพ์ยังไม่มาถึง" if getattr(tc, "skip_cut", None) or getattr(tc, "skip_held", None) else ""),
        "ห้ามเปลี่ยนสถานะที่ไม่อยู่ใน [TRUE THIS TURN]",
    ]
    try:
        from .. import joined as JD
        if any(JD.get(save, a) for a in ["pc"] + list(tc.present_after or [])):
            must_not.append("ห้ามถอน/ถอดถุงเอง เว้นแต่บรรทัดผู้เล่นทำ")
    except Exception:
        pass
    try:
        from .. import depth as DP
        for a in ["pc"] + list(tc.present_after or []):
            st = DP.condom_view(save, a, True)
            if st.get("on") or st.get("used") or st.get("broken"):
                must_not.append(f"ห้ามเขียนว่าหลั่งในตัวเมื่อถุงยังอยู่ ({save.name(a)})")
                break
    except Exception:
        pass
    end = "" if event else hand_over_end(tc) or END_OPEN
    told = getattr(tc, "told_after", None) or tc.words_after
    status = [f"{save.name(a)}: {', '.join(w for _l, w in told.get(a, []))}" for a in H.shown_ids(tc, after=True) if told.get(a)]
    t = plan["tone"]
    skip_note = ""
    if getattr(tc, "skip_res", None):
        try:
            from .. import skipper as SKIP
            r = tc.skip_res
            words = " " + SKIP.span_words(r["to"] - r["from"])
            asked = int((getattr(tc, "skip_plan", None) or {}).get("minutes") or 0)
            skip_note = f" · เวลาผ่านไป{words.strip()}"
            if asked and asked != r["to"] - r["from"]:
                skip_note += f" (ไม่ใช่{' ' + SKIP.span_words(asked).strip()} ที่ผู้เล่นพิมพ์)"
            st = r.get("stopped") or {}
            if st.get("why") == "card":
                skip_note += f" · หยุดที่ {st.get('what', '')}"
        except Exception:
            skip_note = ""
    pcn = save.name("pc")
    if getattr(tc, "skip_cut", None):                    # FB8 P5 · the skip stopped short for a visit (asked after the prose)
        skip_note += (f" · การข้ามเวลาหยุดก่อนเวลาที่ผู้เล่นพิมพ์ — ยังไม่ถึงเวลานั้น · {pcn}ยังหลับอยู่ในยามใกล้รุ่ง"
                      f" · จบเทิร์นขณะ{pcn}ยังหลับ ห้ามเล่าการตื่น ห้ามเล่าว่ามีใครเข้ามา")
    if getattr(tc, "skip_held", None):                   # FB8 P5 (Q5) · a skip typed in the hold did not move the clock
        skip_note += f" · ผู้เล่นสั่งข้ามเวลา แต่เวลาไม่ข้าม (มีคนอยู่กับ{pcn}ขณะหลับ) — ห้ามเล่าว่าเวลาผ่านไป"
    lines = [
        f"[TIME] {H.time_line(tc.now_after)} · เทิร์นนี้กินเวลา" + (f"ราว {tc.elapsed_min} นาที" if tc.elapsed_min else "แทบไม่มีเวลาผ่าน")
        + " · เวลานี้คือเวลาจริงของเรื่อง: ถ้าบทจะเอ่ยวัน เวลา หรือช่วงของวัน ต้องตรงกับบรรทัดนี้ ห้ามเขียนวัน/เวลาอื่น"
        + (f" (ผู้เล่นข้ามเวลามา {tc.skip_min} นาทีก่อนเริ่มฉากนี้)" if tc.skip_min else "")
        + skip_note
        + (f" · รวมการเดินทางไป{save.place_name(tc.travel['to'])} {tc.travel['min']} นาที{_ride_words(save, tc.travel)}" if getattr(tc, "travel", None) and tc.travel.get("min") else "")
        + H.climate_bit(save, tc.here_after, tc.now_after),          # V1IN B5
        f"[SCENE] {save.place_name(tc.here_after)}",
        "[PRESENT] " + (", ".join(save.name(a) for a in tc.present_after) or f"ไม่มีใครนอกจาก{save.name('pc')}")
        + (f" ({save.name('pc')}ไม่อยู่ในฉากนี้)" if H.away(tc) else ""),
        ("[ผู้คนแถวนี้] (ไม่มีชื่อ เป็นฉากหลัง) " + ", ".join(c["th"] + (f" ({c['look']})" if c["look"] else "")
                                                         for c in tc.crowd[:4])) if getattr(tc, "crowd", None) else "",
        H.in_building_narr(tc),                          # APPROACH · same building, another room — a fact, never a want
        f"[GOAL] {goal}",
        ("[CHARACTERS] " + (" || ".join(chars) or "-")),
        W.wants_line(tc, lambda c: save.name(c["id"]) if c.get("id") else f"({crowd_role(tc, c.get('role'))})", bool(H.drive_narr(tc))),   # WANTS 12-26
        "[TRUE THIS TURN] " + (" · ".join(changes) or "ไม่มีอะไรเปลี่ยน"),
        "[DO NOT CONTRADICT] " + " · ".join(must_not),
        end,
        H.mood_line(save, [a for a in tc.present_after if a not in {c.get("id") for c in plan.get("cast") or []}], tc.now_after),
        H.away_narr(tc),                                 # 10-20 AWAY · out on an errand: not back this turn
        "\n".join("[POWER] " + x for x in getattr(tc, "power_lines", []) or []),
        shape_line(tc),
        ("[STATUS] " + " · ".join(status)) if status and not H.away(tc) else "",
        H.body_block(tc, H.scene_ids(tc, tc.present_after), truth=False, now=tc.now_after),
        H.dress_block(tc, H.scene_ids(tc, tc.present_after), "narrator"),
        H.force_block(tc),                               # PCFORCE P2 · "" unless this turn plays a forced scene
        H.force_safe_block(tc),                          # PCFORCE P3 · the safe word used this turn
        H.intimate_narr(tc),
        H.face_flash_narr(tc),                           # FACEHAB H1 · a habit face slips outside the act (its own line — never gated by intimate_narr)
        H.tremor_narr(tc),                               # FACEHAB H2 · weak legs (tremor >= weak_lv) on a turn the intimate line did not carry them
        H.finish_block(tc),                              # FB9 F1 · who may / must / may not finish, and what it would be
        H.restrain_narr(tc),                             # RESTRAIN · NTR · a secret shows as behaviour beside the partner
        CIRCLE.narr_block(tc),                           # TRUEHEART 12-27 · a hurt that shows · everyone's place in a scene of several
        H.position_narr(tc),                             # POSES · the arrangement of this turn's acts
        H.looks_now(tc),
        H.holding_narr(tc),
        H.outcome_line(tc),
        H.moment_line(tc),
        H.mark_line(tc),
        H.drive_narr(tc),                                # PLANSHORT P6 · an NPC's own aim, so they act without being told
        H.ahead_narr(tc),
        H.first_visit_line(tc),
        H.last_slip_line(tc, "narrator"),
        f"[TONE] {t['mode']} {t['lvl']}" + (f" / {t['sub']}" if t.get("sub") else ""),
        f"[LANG] {tc.lang}",
        H.player_line(tc),
        H.detail_narr(tc),                                # NARRDETAIL · the point-of-contact ask for this turn
        H.bodysign_narr(tc),                              # BODYSIGN · the body's state must reach the page this turn
        H.both_sides_narr(tc),                            # BOTH SIDES · an act has a doer and a taker — both on the page
        H.climaxdetail_narr(tc),                          # CLIMAX · the engine's load/landing/condom/depth facts
        H.joined_narr(tc),                                # JOINED · still inside whom · the spent condom's next-turn rule
        H.counts_line(tc),                                # PLAYAID R3 · machine tally counts (facts, never a command)
        H.mess_line(tc),                                  # VOICEPLAY V3 · scene count · what is inside · the mess
        pc_lines_line(tc),                                # PCLEAD 12-23 · last on purpose: whose words are whose
        W.typed_last(save.name("pc"), H.player_words(tc)) if player_holds_pc(tc) and not W.held(tc) else "",   # WANTS 12-26 · the very last
        event,                                            # PLOTFIX 12-26 · …but on the turn of a story event, that
    ]
    return "\n".join(x for x in lines if x)
