"""Last turn, solo, mind, idle, stall, closing lines

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from ..scene import read
from pathlib import Path

# ── moved code ──
# W14 (10-10) · live: a willing lover at the top of the ladder kissed and asked to stay the night — the plan sent her to
# work ("ต้องไปแผงก่อน มีงานค้าง") because her routine was [decided]; the next two turns the PC reached for empty air.
# A schedule is what someone does when nothing else is going on; a willing partner in the PC's arms is something going on.
CLOSE_WORDS = ("กอด", "จูบ", "โอบ", "หอม", "ลูบ", "ซบ", "ถอด", "เตียง", "ร่วมรัก", "นอนด้วย", "ค้างคืน", "อยู่ด้วยกัน",
               "มีอะไรกัน", "kiss", "hug", "caress", "bed", "make love", "stay the night")
FAMILY_LABELS = ("ครอบครัว",)
WILLING_CELLS = ("hi", "lo"), ("hi", "mid")              # เต็มใจ · เอนเข้าหา — never a costly or blocking cell


def close_moment(tc, a) -> str:
    """The cell's word when the PC's line THIS turn reaches for a close moment with `a` (named, or the only other person
    here) and `a` is plainly willing toward the PC — else "". Consent comes from the tables, never from the line."""
    from .. import intim as IN
    low = str(getattr(tc, "player_input", "") or "").lower()
    save = tc.save
    # UNLK2 10-20 · the last turn was already an intimate one with them (cutaway.set_scene): the scene goes on even when
    # THIS line has no close word ("เร็วอีก") — K5 (POSES 10-19): the plan sent ลิซ to the market mid-scene, 1 in 4
    from .. import cutaway as CUT
    sc = CUT.scene(save.db)
    going = bool(sc.get("intimate")) and a in (sc.get("with") or []) and save.where(a) == save.here()
    if not going:
        if not any(w in low for w in CLOSE_WORDS):
            return ""
        others = [x for x in (getattr(tc, "present", None) or []) if x != "pc"]
        card = save.actors.get(a) or {}
        names = [n for n in (save.name(a), card.get("alias"), card.get("name")) if n]
        if not (any(str(n).lower() in low for n in names) or others == [a]):
            return ""
    if not (IN.adult(save, a, tc.now_min) and IN.adult(save, "pc", tc.now_min)):
        return ""
    rel = read(Path(save.db) / "Actors" / a / "rel" / "pc.json", {}) or {}
    if str(rel.get("label") or "") in FAMILY_LABELS:      # family never gets this — the schedule stands as it was
        return ""
    cells = IN.table()["consent"]["cells"]
    word = IN.compliance(save.db, a, "pc", tc.now_min // 1440)
    return word if word in {cells[r][c] for r, c in WILLING_CELLS} else ""


def said_block(tc) -> str:
    """10-13 SAID · ข: what the people here already said, and the วรรค the prose keeps rewriting — the planner's own
    memory of it (T16-T19: เรนะ's two lines planned four turns running, beats copied from the last prose)."""
    said = getattr(tc, "said_recent", None) or {}
    worn = getattr(tc, "worn_auditor", None) or []
    rows = [f"{tc.save.name(a)}: " + " · ".join(f'"{x}"' for x in lines[-6:]) for a, lines in said.items() if a in tc.present]
    if not rows and not worn:
        return ""
    out = []
    if rows:
        out.append("[SAID] (already spoken in the last turns — spent) " + " || ".join(rows) + ". A line here is never "
                   "planned again, not even reworded by a word: a person moves on — something NEW to say (a demand, a "
                   "confession, a question that changes things, an answer to what just happened), or silence the body "
                   "carries. emo moves when the scene moves.")
    if worn:
        out.append("[WORN] the prose already wrote these วรรค: " + " · ".join(f"«{w}»" for w in worn) + ". beats never "
                   "copy them — write what CHANGED this turn.")
    return "\n".join(out)


def rewrite_messages(msgs: list, hits: dict) -> list:
    """10-13 SAID · ค: the narrator's messages once more, with what its draft copied named — the same beats and facts.
    POSES 10-19 · or a position named in the prose (hits.names) — the same turn, the arrangement described instead."""
    got = [f'"{q}"' for q in hits.get("quotes") or []] + [f"«{w}»" for w in (hits.get("waks") or [])[:10]]
    if hits.get("names") and not got:
        note = ("\n\n[REWRITE — your draft named a position]\nThese names came out in the prose: "
                + " · ".join(f"«{w}»" for w in hits["names"]) + ". Write the turn again: the same beats and facts, but the "
                "narration DESCRIBES how the bodies are arranged (where knees, hands, hips, weight and faces are) and never "
                "names the position, in any language.")
        out = [dict(m) for m in msgs]
        i = max(i for i, m in enumerate(out) if m.get("role") == "user")
        out[i]["content"] = str(out[i].get("content") or "") + note
        return out
    note = ("\n\n[REWRITE — your draft of THIS turn copied the last turns]\nThese came out again: " + " · ".join(got) +
            ". Write the turn again: the same beats and the same facts, but none of these. A line already spoken is not "
            "spoken again — say something new with the same intent, or let the body answer instead. A picture already "
            "drawn is not drawn again — show only what changed.")
    out = [dict(m) for m in msgs]
    i = max(i for i, m in enumerate(out) if m.get("role") == "user")
    out[i]["content"] = str(out[i].get("content") or "") + note
    return out


def event_again(msgs: list) -> list:
    """PLOTFIX 12-26 · the draft of an event's turn stopped at the signs: the same turn once more, with the event in it."""
    out = [dict(m) for m in msgs]
    i = max(i for i, m in enumerate(out) if m.get("role") == "user")
    out[i]["content"] = str(out[i].get("content") or "") + (
        "\n\n[REWRITE — your draft stopped before the event]\nIt showed only signs, or ended before it was over. Write the turn again: the "
        "player's line in one or two sentences, then [EVENT] happens in full, then where it has left everyone.")
    return out


def last_end_line(tc) -> str:
    """W16 · last turn ended on someone asking the PC / waiting for the PC — say it where the plan is decided, so this
    turn ends on something that moved instead (a rule alone lost: 8 of 12 ends were a question or a wait)."""
    e = getattr(tc, "last_end_wait", "") or ""
    if not e:
        return ""
    return ("[LAST_END] last turn already ended on someone asking the PC or waiting on the PC's answer (\"" + e[:140] + "\"). "
            "Do NOT end this turn that way again: end on something that MOVED — a person here getting on with their own "
            "business, a piece of news, someone arriving or leaving, a change in the place — something the player can "
            "react to without being asked. Whoever was waiting does the next thing THEY would do (their card, their [MIND] "
            "pick, their goal) instead of waiting again — only someone whose card says they hold back or defer may stay "
            "still. The PC still does only what the player typed.")


def first_visit_line(tc) -> str:
    """V1IN A3 · v1 [14]: a place gets its fuller establishing picture the first time the PC is there — the machine knows
    (the map's fog: 'been'), the Narrator does not."""
    if not getattr(tc, "first_visit", False):
        return ""
    return f"[FIRST_VISIT] ครั้งแรกที่{tc.save.name('pc')}มาถึง{tc.save.place_name(tc.here_after)} — วาดภาพสถานที่ให้เต็มจากการ์ดสถานที่ (ผัง แสง เสียง กลิ่น ผู้คน)"


def last_slip_line(tc, who: str) -> str:
    """V1IN B1 · v1's PRIOR_ERROR, measured by machine at ⑥: last turn closed on a picture it already used, or named
    someone / somewhere not in the scene. One line in C, to both callers; nothing went wrong = no line."""
    s = getattr(tc, "last_slip", None) or {}
    if not s:
        return ""
    save = tc.save
    people = [save.name(a) for a in s.get("absent_person") or [] if a in save.actors]
    places = [save.place_name(p) for p in s.get("other_place") or [] if p in save.places]
    close = str(s.get("close_repeat") or "")
    refused = s.get("refused") or []

    if who == "auditor":
        ref = [f"the PC's move to {r.get('to')} was REFUSED by the way ({r.get('why')}"
               + (f"; it opens at {int(r['opens']) // 60:02d}:{int(r['opens']) % 60:02d}" if r.get("opens") is not None else "")
               + f") — the PC is still at {save.place_name(tc.here)}. Until the way is open, beats never take the PC there; "
               "to go once it opens, use a move label (the machine checks it again)" for r in refused]
        bits = ref + ([f"closed on a picture already used to close a recent turn (\"{close}\") — plan this turn's end on a NEW "
                 "image or event"] if close else []) \
            + ([f"named people not in the scene ({', '.join(people)})"] if people else []) \
            + ([f"named places that were not here ({', '.join(places)})"] if places else [])
        return ("[LAST_SLIP] last turn — " + " · ".join(bits)) if bits else ""
    bits = ([f"ปิดด้วยภาพที่เคยใช้ปิดมาแล้ว \"{close}\" — ห้ามปิดด้วยภาพนี้หรือภาพคล้ายกันอีก"] if close else []) \
        + ([f"เอ่ยชื่อ {', '.join(people)} ซึ่งไม่ได้อยู่ในฉาก — พูดถึงได้ แต่ห้ามให้มาพูด/ทำอะไรในฉาก"] if people else []) \
        + ([f"มีคำต่างประเทศปนในบท ({', '.join(s['foreign'])}) — เขียนเป็นคำไทยทั้งหมด"] if s.get("foreign") else []) \
        + ([f"เอ่ยถึง {', '.join(places)} ซึ่งไม่ใช่ที่นี่ — ห้ามบรรยายเหมือนอยู่ที่นั่น"] if places else [])
    return ("[LAST_SLIP] เทิร์นก่อน" + " · ".join(bits)) if bits else ""     # a refused move alone → no Narrator line


def away_line(tc) -> str:
    from .. import away as AW
    save = tc.save
    return AW.line(save, tc.now_min, [a for a in save.npcs() if a not in (tc.present or []) and save.where(a) != tc.here])


def solo_line(tc) -> str:
    """PEEK · someone at their own hand in another room — the planner must not walk them in.

    The only solo line the cores got was the suffix on an AWAY row (`away.line`), so a hand going on in their own room
    with no errand was invisible to both (live หาทำ (copy) T153: kuroe's solo rolled at 2160, the plan `enter kuroe at
    end` was accepted and moved him to the hall, and the Narrator — told nothing — wrote him calm in the study for
    three turns while the status still said กำลังช่วยตัวเอง). Names who, where, and how long is left; the enter guard in
    beat/types/enter.py is the machine half of the same fix."""
    from .. import away as AW, intim as IN
    save, rows = tc.save, []
    for a in save.npcs():
        if a in (tc.present or []) or save.where(a) == tc.here or AW.until(save.db, a, tc.now_min):
            continue                                       # present / here: this line is about people elsewhere
        if not IN.solo_on(save.db, a, tc.now_min):         # one file read per person; the tick only for the few at it
            continue
        sv = IN.solo_view(save.db, a, tc.now_min)
        if not sv:
            continue
        left = "เพิ่งไปถึง เริ่มเทิร์นหน้า" if sv.get("armed") else f"ใกล้เสร็จ {IN.cl_band(sv['cl']) or 'ยังไกล'} · อีก ~{sv['left']} นาที"
        rows.append(f"{a}={save.name(a)} @{save.where(a)} — กำลังช่วยตัวเอง ({left})")
    return ("[SOLO] " + " · ".join(rows) + " — อยู่คนละที่กับฉาก: ห้ามให้เดินเข้ามา (enter), ห้ามมีบทพูดหรือการกระทำในฉากนี้; "
            "PC ไปหาเองได้ (เครื่องจะบอกการเห็น/เสียงแว่วเอง)") if rows else ""


def mind_block(tc) -> str:
    """5D.4 · what each person here would do on their own this turn — the machine's menu, in the Beat Plan call (no
    extra call). Decided: the one pick (the Auditor plays it). Close / high stakes / a life event: the top options with
    their share of the best score, and the Auditor picks. A pick that goes somewhere is an exit the engine adds."""
    save, rows, same = tc.save, [], {}
    for a, d in (getattr(tc, "minds", None) or {}).items():
        if not d.get("options"):
            continue
        top = d["options"][0]["score"]

        def ow(o):
            go = o.get("go")
            th = o["why"] if o.get("src") == "intent" else o["th"]       # STABLE 2 · "ตั้งใจไว้: …" (what they said)
            return f"{o['key']}={th}" + (f"@{go}" if go else "")
        held = close_moment(tc, a)
        o0 = next((x for x in d["options"] if x["key"] == d.get("pick")), None)
        if o0 and o0.get("force"):                       # 10-20 AWAY · arousal past 90: no [can wait], no AI pick
            rows.append(f"{a}: {ow(o0)} [forced] — their arousal is past 90 and nothing here can end it: THIS turn they make a "
                        "short excuse and leave (echo the pick; the engine adds the exit — never keep them in the scene)")
            continue
        if d["mode"] in ("machine", "held") and not d.get("life") and not held:
            o = next(x for x in d["options"] if x["key"] == d["pick"])
            same.setdefault(f"{ow(o)} [decided]", []).append(a)   # 5.10 · a lunchtime crowd eating: one row, not nine
            continue
        if d["mode"] in ("machine", "held") and held:
            o = next(x for x in d["options"] if x["key"] == d["pick"])
            row = (f"{a}: {ow(o)} [can wait] — the PC is reaching for a close moment with them THIS turn and they are "
                   f"{held} toward the PC: staying in it is their natural pick (\"other\", say why in do); they leave only "
                   f"if the scene itself gives them a reason")
        elif d["mode"] in ("machine", "held"):
            o = next(x for x in d["options"] if x["key"] == d["pick"])
            row = f"{a}: {ow(o)} [decided]"
        else:
            row = f"{a}: choose " + " | ".join(f"{ow(o)} {float(o['score'] / top):.2f}" for o in d["options"]) + f" ({d['reason']})"
            if d["reason"] == "intent pc_engaged":           # STABLE 2 · they said they would go and do it
                row += (f" — they SAID they would {d['options'][0]['why']}; the PC is engaging them now: they go and do it unless "
                        "THIS player line gives them a real reason to stay (then echo \"other\" and set next {\"act\":\"stay\"})")
            elif "pc_engaged" in d["reason"].split():        # W17 · the routine waits while the PC turns to them
                row += f" — the PC is engaging them now: their {d['options'][0]['act']} can wait unless the scene gives it a reason"
        if d.get("life"):
            ev, who = (d["life"].split(":", 1) + [""])[:2]
            row += f" · life: {ev} ({who}) — they may set a goal label"
        rows.append(row)
    rows = [f"{','.join(ids)}: {txt}" for txt, ids in same.items()] + rows
    from .. import restraint as RS                       # RESTRAIN · a break of self-control: they make the move
    for a, d in (getattr(tc, "minds", None) or {}).items():
        adv = next((o for o in d.get("options") or [] if o.get("act") == "advance" and o.get("restrain")), None)
        if adv and adv["key"] in (d.get("pick"), d["options"][0]["key"]):
            rows.append(RS.mind_line(save, a, adv["restrain"], led=bool(adv.get("yield_lead"))))
    from .. import shortplan as SP                       # PLANSHORT P7 · their own short plan, the step it is on
    _now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0
    # PLANPACE 11-10 · at ③ `present_after` is still empty (it is set in ④): the union is what is here NOW, so the
    # [SHORTPLAN] line actually reaches the Auditor (before this the plan only ever moved on the machine's own tick).
    _here = list(dict.fromkeys(list(getattr(tc, "present", None) or []) + list(getattr(tc, "present_after", None) or [])))
    sp = SP.aud_lines(save, _here, _now)
    tail = ("\n[PLAN] (the aim this person is working toward — the HOW of this turn is YOURS: choose the move, the words "
            "and the pace from the scene. The aim is a direction, never a script; if the player's line names an act or "
            "directs their body, the PLAYER leads: play theirs, label theirs, and report it in lead{act,who} — the engine "
            "adapts the aim. Label the act the prose actually shows, by its own name (oral is oral, not touch) — the aim's "
            "finish is read from your labels. The player's DIALOGUE in quotes never stops the aim; only a hard halt — an "
            "explicit narrated stop, a leaving, or the NPC's own body stopping in the prose — ends it. Never name the aim "
            "as a label) "
            + " · ".join(sp)) if sp else ""
    body = ("[MIND] (what each person here would do on their own — the engine's menu; echo it as cast.pick, and play it unless "
            "THIS player line changes things: then pick \"other\" and say why in do)\n" + "\n".join(rows)) if rows else ""
    return (body + tail).strip()


def talk_now(tc) -> str:
    """NARRDETAIL · the Auditor, at the point of decision: an intimate scene is where the plan went silent (the replay
    T65-T68 held one `say` a turn, then none). A core rule loses to the turn's own stack, so this is sent only on a turn
    whose bodies are already warm."""
    from .. import intim as IN
    save = getattr(tc, "save", None)
    if save is None or not IN.mature(save):
        return ""
    people = ["pc"] + [a for a in (getattr(tc, "present", None) or []) if a in save.actors]
    warm = False
    for a in people:
        try:
            if int(IN.tick(IN.body(save.db, a), tc.now_min).get("ar") or 0) >= 55:   # the engine's own 'warm'
                warm = True
                break
        except Exception:
            continue
    if not warm:
        return ""
    if _closing_rows(tc):                                # V1FEEL A2 · the aftercare turn is a turn: it gets a line
        return ("[TALK_NOW] This scene is CLOSING / has just closed — the aftercare line IS the change. Give the people "
                "here ONE real line each for what just happened (a word, a breath, a question, a refusal, a name), not "
                "the same-act silence; the body still shows, but the talk carries this turn.")
    return ("[TALK_NOW] This scene is intimate — talk here is not conversation and there is no quota. "
            "Leave `say` EMPTY on a turn that only continues what is already happening: the same act, more of it, "
            "faster or deeper, is not a change. Give a line ONLY where the scene TURNS this turn — a different act, "
            "a garment off, a threshold crossed, a body at its peak, a refusal or change of mind, someone entering "
            "or leaving, or the player speaking to someone (then that person answers). Never add a line that only "
            "restates what the bodies are already doing.")


def _idle_people(tc):
    """The idle candidates, cached for this prompt build (stall_line and idle_line ask the same question)."""
    if not hasattr(tc, "_idle_cache"):
        from .. import intim as IN
        if getattr(tc, "asleep_turn", False):            # SNEAK · a sleeping PC is never pushed into a joining act
            tc._idle_cache = []
            return tc._idle_cache
        from .. import shortplan as SP
        if SP.stop_words(getattr(tc, "player_input", "")):   # a clear stop from the player is never overridden
            tc._idle_cache = []
            return tc._idle_cache
        try:
            tc._idle_cache = IN.idle_people(tc.save, list(getattr(tc, "present", None) or []),
                                            getattr(tc, "stall_each", None), getattr(tc, "restrain", None),
                                            int(getattr(tc, "turn", 0) or 0),
                                            int(getattr(tc, "now_min", 0) or 0) // 1440)
        except Exception:
            tc._idle_cache = []
    return tc._idle_cache


def idle_line(tc) -> str:
    """BODYCHANNELS 11-13 (Q10 C · Q11 A · Q12 A · Q13) · after a body has repeated one act class `idle_n` turns while
    an open channel exists toward the PC, name the person and the open channels. An option, not an order: the words
    that would be forced (consent, restraint, asleep, a new partner) are filtered before it is written."""
    from .. import intim as IN
    people = _idle_people(tc)
    if not people:
        return ""
    th = IN.channel_table()["th"]
    rows, examples = [], []
    for p in people[:2]:
        free = "/".join(th.get(c, c) for c in p["free"] if c in ("mouth", "hands", "genitals", "anus"))
        pcf = "/".join(th.get(c, c) for c in p["pc_free"] if c in ("mouth", "hands", "genitals", "anus", "chest"))
        rows.append(f"{p['id']} ว่าง: {free} · ของ pc ที่ว่าง: {pcf}")
        if "genitals" in p["can"] and "mouth" in p["pc_free"]:
            examples.append(f"oral who=pc with={p['id']} (ปากของ pc ว่าง)")
        if "genitals" in p["can"] and "genitals" in p["pc_free"]:
            examples.append(f"sex who={p['id']} with=pc")
        if "mouth" in p["can"] and ("chest" in p["pc_free"] or "mouth" in p["pc_free"]):
            examples.append(f"breast who={p['id']} with=pc")
        if "hands" in p["can"] and "genitals" in p["pc_free"]:
            examples.append(f"hand who={p['id']} with=pc")
    return ("[IDLE — governs THIS turn on who joins] " + " || ".join(rows)
            + (" · ส่งได้ เช่น " + " · ".join(dict.fromkeys(examples)) if examples else "")
            + ". This person has stood in the same act class while an open channel exists: THIS TURN he TAKES one — the "
              "scene is already running (no new partner, never a scene start) and the body in his arms outranks [MIND]'s "
              "sleep/routine. A low-tier act repeated while an open channel exists is not a change. The PC's own action "
              "stays the player's.")


def stall_line(tc) -> str:
    """V1FEEL A1 · the Auditor, at the point of decision. A carry-on turn after a turn that changed nothing is a scene
    standing still; `channels.close_n` of them and the act itself must wind down. BODYCHANNELS 11-13: if a person is
    idle and an open channel exists, that channel is the change to take BEFORE closing (Q11 A)."""
    n = int(getattr(tc, "stall_n", 0) or 0)
    if not getattr(tc, "stalled", False):
        return ""
    if getattr(tc, "force_close", False):
        return ("[STALLED — signal on the scene's change: CLOSING] The scene has stood still " + str(n) + " turns. If the "
                "player's line does not change it, begin the close-out: if the bodies are still joined they come apart; then "
                "aftercare — a held breath, a hand, a word, water, clothes, sleep — and the turn ends the act. Otherwise no "
                "new penetration, no new thrust, no replay.")
    if n >= 3 and _idle_people(tc):
        return ("[STALLED — signal on the scene's change] The scene has stood still " + str(n) + " turn(s): the same act, "
                "the same arrangement, nothing moved — and [IDLE] names a body with an open channel. If the player's line "
                "does not change it, the change this turn is that channel: a different act or arrangement for the idle "
                "person (an open mouth, hands, a free part), or begin the close-out — stay in this scene, never jump to "
                "another place, time or scene. Do not repeat the same continuation.")
    return ("[STALLED — signal on the scene's change] The scene has stood still " + str(n) + " turn(s): the same act, the "
            "same arrangement, nothing moved. If the player's line does not change it, let the next moment move by ONE "
            "natural small step from where it is — a different touch or arrangement the characters choose, a garment off, "
            "a real line spoken, a body reaching its limit — STAY in this scene, the same place and people; never jump to "
            "another place, time or scene. Do not repeat the same continuation.")


def climax_sound_line(tc) -> str:
    """VOICEFIX · the male release has ONE primary sound (เจ้านาย: "ตั้งให้เสียง พรวด เป็นเสียงหลักของเสียงหลั่งของชาย").
    A per-turn must so the page cannot skip it (วัฒน์ T50: he finished, the line was there, the prose had no *พรวด*)."""
    save = getattr(tc, "save", None)
    ne = getattr(tc, "now_ev", None) or {}
    if not save or not ne:
        return ""
    rows = [save.name(a) for a, s in ne.items()
            if isinstance(s, dict) and s.get("peak") and ((save.actors.get(a) or {}).get("sex") == "male")]
    if not rows:
        return ""
    return ("[CLIMAX_SOUND — governs THIS turn on the male release] " + ", ".join(rows) + ": the release sound is *พรวด* — a "
            "fact/offer; if the prose writes the release, use it in *asterisks* inside the sentence of the climax (a "
            "second pulse may be *พรวด ๆ*).")


def condom_narr(tc) -> str:
    """VOICEFIX · the body state's condom while the scene is intimate (วัฒน์: the AI put one on at T36 in prose, the
    engine never recorded it, and the next turns forgot it). CONDOMSTATE 11-13: it is NOT injected forever — outside an
    intimate scene the sweep treats it as taken off; a spent condom taken off this turn is shown as the change it is.
    FB9 F1 (Q2): every turn of an intimate scene with a male present says plainly `ถุงยาง: <name> ใส่อยู่ / ไม่ได้ใส่` — prompt
    only, never on screen."""
    from .. import intim as IN, depth as DP, cutaway as CUT
    save = getattr(tc, "save", None)
    if not save:
        return ""
    here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present_after", None) or [])))
    now = int(getattr(tc, "now_after", 0) or 0)
    fresh = any(int(((IN.body(save.db, a) or {}).get("condom") or {}).get("at") or -1) == now for a in here)
    intimate = bool(getattr(tc, "intim_out", None)) or bool(CUT.scene(save.db).get("intimate")) or fresh \
        or any((((IN.body(save.db, a) or {}).get("joined") or {}).get("with")) for a in here)
    rows, lines = [], []
    cw = IN.table()["finish"]["condom"]
    for a in here:
        c = DP.condom_view(save, a, intimate)
        state = "used" if c.get("used") else ("broke" if c.get("broken") else ("on" if c.get("on") else ""))
        if intimate and (save.actors.get(a) or {}).get("sex") == "male" and IN.adult(save, a, now):
            lines.append(cw["on" if state in ("on", "used") else "off"].replace("{who}", save.name(a)))
        if not state:
            continue
        if state == "broke":
            rows.append(f"{save.name(a)}: the condom BROKE — nothing was caught; what was inside went inside")
        else:
            rows.append(f"{save.name(a)}: ใส่ถุงยางอยู่ ({'ใช้แล้ว' if state == 'used' else 'ยังไม่เสร็จ'}) — "
                        "น้ำถูกเก็บในถุง ไม่เข้าในตัว; ถุงยังอยู่ตอนเสร็จ")
    # CONDOMSTATE Q2 · the spent condom was taken off under this turn's penetration — show the change, not a silent reuse
    for who in dict.fromkeys(o.get("condom_off") for o in (getattr(tc, "intim_out", None) or [])
                             if isinstance(o, dict) and o.get("condom_off")):
        rows.append(f"{save.name(who)}: ถอดถุงที่ใช้แล้วออก/เปลี่ยนใหม่ก่อนสอด — เขียนการถอดหรือการเปลี่ยนถุงให้เห็นในเทิร์นนี้")
    if not rows and not lines:
        return ""
    head = "[CONDOM] " + " · ".join(lines)
    if not rows:
        return head
    return (head + (" " if lines else "") + "(fact — the body's own state; the prose must honour it: " + " || ".join(rows) + ". ") + \
        "A condom on does not change the shape of what is inside her, but the load is caught — never write it inside, " \
        "and never forget to show the condom on the climax turn. A broken one caught nothing.)"


def change_narr(tc) -> str:
    """V1FEEL B3 · the Narrator: the change comes first on the page, and the last turn's image is spent."""
    if not getattr(tc, "stalled", False):
        return ""
    if getattr(tc, "force_close", False):
        return ("[CHANGE — governs THIS turn on the scene's change: CLOSING] This scene is ending. Show the bodies coming apart (if they are still joined), then "
                "ONE concrete aftercare beat — a hand, a breath, a word, water, cloth, sleep. No new thrust, and never "
                "re-render the last turn's image.")
    return ("[CHANGE — governs THIS turn on the scene's change] This scene has stood still a turn or more: let the next "
            "moment move by ONE small natural step from where it is — a different gesture or arrangement the characters "
            "choose, a garment off, a real line spoken, a body reaching its limit — STAY in this place with these people; "
            "do not jump to another place, time or scene. If nothing moves, end the turn on the smallest thing that stopped. "
            "Never re-render the last turn's image.")


def _closing_rows(tc):
    """INTENT 11-14 · the plan no longer has a scripted close-out: a finished aim is closed by `tick` (and the next aim
    opens in the same turn), so neither axis ever reads a [CLOSING] line on the plan's account. The stall rule keeps its
    own [CHANGE … CLOSING] line in `change_narr`."""
    return []


def closing_line(tc) -> str:
    """V1FEEL A2 · the Auditor: a run that is closing (or just closed) does not plan a new act. Probe T2–T6: the
    withdraw played, then the very next beat re-joined them and the scene restarted."""
    rows = _closing_rows(tc)
    if not rows:
        return ""
    closing = [n for _a, n, ph in rows if ph == "closing"]
    closed = [n for _a, n, ph in rows if ph == "closed"]
    bits = []
    if closing:
        bits.append(", ".join(closing) + ": this run is CLOSING — the step is withdraw/aftercare unless the player's own "
                              "line asks for a new act; otherwise no new act, no new penetration, no re-joining, and the "
                              "turn stops on aftercare.")
    if closed:
        bits.append(", ".join(closed) + ": the run has CLOSED — do not start or re-join an act unless the player's own "
                              "line asks for one; the next thing is a real change (a word, clothes, moving, sleep, "
                              "leaving) and the world moves on.")
    return "[CLOSING — governs THIS turn on the end of an act] " + " · ".join(bits)


def closing_narr(tc) -> str:
    """V1FEEL A2 · the Narrator: the same fact at the page."""
    rows = _closing_rows(tc)
    if not rows:
        return ""
    closing = [n for _a, n, ph in rows if ph == "closing"]
    closed = [n for _a, n, ph in rows if ph == "closed"]
    bits = []
    if closing:
        bits.append(", ".join(closing) + ": the act is ENDING — show the withdrawal or the aftercare unless the player's "
                              "own line asks for a new act; otherwise no new thrust, no re-joining. The one who is done "
                              "may say so, but leave the PC's own next move to the player and end on a beat they can answer")
    if closed:
        bits.append(", ".join(closed) + ": the act is OVER — do not restart or re-join it unless the player's own line "
                              "asks; show what comes after (a word, cloth, moving, sleep). The PC's own next move is the "
                              "player's to write, never yours")
    return "[CLOSING — governs THIS turn on the end of an act] " + " · ".join(bits)


def eligible_line(tc, a) -> str:
    """APPROACH 11-13 · the person next door with the pull they carry: `yuji=ยูจิ@kuro_house (อยากได้ 61 · ใกล้หลุด)`.
    The Auditor is the only axis that sees this — the want itself never reaches the Narrator; `save.name` is the same
    name the line already printed, so the mask/shortening of the prompt still applies downstream."""
    from .. import want as W, restraint as RS, intim as IN
    save = tc.save
    base = f"{a}={save.name(a)}@{save.where(a)}"
    if not IN.mature(save):
        return base
    bits = []
    try:
        from .. import shortplan as SP
        sc = int(W.score(save, a, "pc", tc.now_min))
        if sc >= int(SP.WANT_PURSUE):
            bits.append(f"อยากได้ {sc}")
    except Exception:
        pass
    try:
        rs = RS.state_of(save, a, tc.now_min) or {}
        if rs.get("st") == "break" and rs.get("to") == "pc":
            bits.append("ใกล้หลุด")
    except Exception:
        pass
    return base + (f" ({' · '.join(bits)})" if bits else "")


def in_building_narr(tc) -> str:
    """APPROACH 11-13 · who shares this building but stands in another room — the Narrator may write a footstep, a
    door, a voice from the next room; it never moves them into the scene by itself (that is a label). Facts only, no
    want: the desire stays on the Auditor's axis."""
    from .. import shortplan as SP
    save = tc.save
    here = getattr(tc, "here_after", None) or getattr(tc, "here", None)
    if not here:
        return ""
    out = []
    seen = set(getattr(tc, "present_after", None) or [])
    for a in save.npcs():
        if a in seen or not save.where(a):
            continue
        try:
            if SP.same_dwelling(save, save.where(a), here):
                out.append(f"{save.name(a)}@{save.place_name(save.where(a))}")
        except Exception:
            continue
    return ("[IN THIS BUILDING] " + ", ".join(out) + " — in this building, another room: they may be heard or felt "
            "through the house, but they do not walk into this scene unless a label brings them (enter/move).") if out else ""
