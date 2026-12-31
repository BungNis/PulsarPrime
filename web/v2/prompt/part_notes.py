"""Knows, body, dress and the note lines

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from web.engine._host import BUILD as H

# ── moved code ──
def offered_line(tc) -> str:
    from .. import tidings as TD
    return TD.auditor_line(tc.save, tc.turn, set(tc.present), here=tc.here)


def quest_line(tc) -> str:
    """QUEST Q2 · open job offers and the label for the answer — '' on every other turn."""
    from .. import quest as Q
    try:
        return Q.auditor_line(tc)
    except Exception:                                    # a broken quest file never costs the plan
        return ""


def knows_block(tc) -> str:
    """5E.3 · what each person here has on their mind (saw · heard · rumor, how sure) — the Auditor plays what they
    know and nothing else; a `tell` label passes a fact on (the PC hears news only this way)."""
    from .. import knows as KN
    pc_known = set(KN.lines(tc.save.db, "pc"))
    rows = [KN.words(tc.save, a, tc.now_min, pc_known=pc_known) for a in tc.present if a in tc.save.actors]
    rows = [r for r in rows if r]
    return ("[KNOWS] (what each person here knows — they can tell only these; ids for tell)\n" + "\n".join(rows)) if rows else ""


NARR_WOUNDS = 5          # ร่างตัวเลข A: the Narrator sees 5 wounds one by one, the rest in one line
MIND_BODY = {"ใกล้แตก": "มือสั่น ใจเต้นแรง หายใจไม่ทั่วท้อง", "แตกสลาย": "ตัวสั่นควบคุมไม่ได้ หายใจติดขัด",
             "เครียดหนัก": "ไหล่เกร็ง นอนไม่ค่อยหลับ", "ตึงเครียด": "กรามเกร็ง"}


def body_block(tc, ids, *, truth: bool, now: int) -> str:
    """[BODY] — the Auditor (truth) sees every wound with its id and what is hidden; the Narrator sees the
    known ones as words (5, then one line), what a hidden one FEELS like, and what the body can't do.
    Sent as fact with its status: data alone is only half the way (turn_directive lesson)."""
    from .. import body as BODY
    from ..bodies import rules
    from ..values import band_of
    save, rows = tc.save, []
    for a in ids:
        bd = BODY.load(save.db, a)
        pain = BODY.pain(bd["wounds"], now)
        caps = BODY.cap_words(BODY.caps(bd["wounds"], bd["lost"], now))
        ws = sorted(bd["wounds"], key=lambda w: (BODY.SEV_ORDER.get(w["sev"], 9), w["id"]))
        bits = []
        pw = band_of(rules().view("human")["body.pain"], pain)
        if pw:
            bits.append(pw)
        if caps:
            bits.append("ทำได้: " + ", ".join(caps))
        if truth:
            bits += [f"{w['id']} {BODY.words(w, now)}" + ("" if w.get("known") else " [ยังไม่มีใครรู้]") for w in ws]
        else:
            if a != "pc":                                # 5A.3 · a wound under someone's clothes is not seen
                cov = covered_parts(save, a)
                ws = [w for w in ws if (w.get("stump_of") or w["part"]) not in cov]
            shown = [BODY.words(w, now, truth=False) for w in ws]
            bits += shown[:NARR_WOUNDS] + ([f"และแผลเล็กอีก {len(shown) - NARR_WOUNDS} แผล"] if len(shown) > NARR_WOUNDS else [])
        if a == "pc":
            m = (tc.words_after if not truth else tc.words).get("pc") or []
            mw = next((w for lab, w in m if lab == "สภาพจิต"), "")
            if mw:
                bits.append(("สภาพจิต " + mw) if truth else ("อาการ: " + MIND_BODY.get(mw, mw)))
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    if not rows:
        return ""
    head = "[BODY] (fact — the prose may not contradict it)" if not truth else "[BODY] (wound ids for treat/diagnose)"
    return head + " " + " || ".join(rows)


# 10-16 DRESS · v1 PC_APPEARANCE: "authoritative: honor it exactly and never re-dress or undress the PC on your own" — for
# everyone here now, not the PC alone (the save 'ไซไฟแฟนตาซี 2': เนบิวล่า's trousers were down from T1 and no file knew)
def _force_line(tc) -> str:
    """PCFORCE P1 · the Auditor's tendency instruction — "" when the campaign's mode is off (byte-identical prompts)."""
    from .. import force as FORCE
    return FORCE.tendency_line(tc.save)


def force_safe_block(tc) -> str:
    """PCFORCE P3 · the author used the safe word this turn: the scene ends now and no forced action continues."""
    if not getattr(tc, "force_safe", False):
        return ""
    return ("[SAFE_WORD] The author used the campaign's safe word. End the forced scene at once: the people in it stop "
            "and back off; there is no forced action this turn and no punishment or chase after it. Write the stop "
            "plainly and leave the scene open for ordinary play.")


def force_block(tc) -> str:
    """PCFORCE P2 · the Narrator's rights inside a forced-PC scene: the body, never the player's words/choices."""
    if not getattr(tc, "force_scene", False):
        return ""
    return ("[FORCE] This turn is the campaign's forced-PC scene. You may show the PC's body being held, positioned, "
            "moved or used, and involuntary physical responses (breath, trembling, physical arousal), as the beats show. "
            "You must NOT write the PC's words, thoughts, feelings-as-decisions, consent or choices — those belong to "
            "the player. Do not go past the aim of the beats. A safe word ends the scene at once.")


def dress_block(tc, ids, view: str) -> str:
    from .. import dress as DR
    ids = list(dict.fromkeys(a for a in ids if a == "pc" or a in tc.save.actors))
    if view == "auditor":
        head = ("[DRESS] (fact — what each person wears NOW; it changes only through a dress label: a beat that takes "
                "something off, opens it or puts it back on carries one)")
    else:
        head = ("[DRESS] (ข้อเท็จจริงหลังเทิร์นนี้ — เขียนเสื้อผ้าตามนี้เท่านั้น ห้ามแต่งตัวหรือถอดให้ใครเอง "
                "ชิ้นที่ `ถอดแล้ว` = ไม่มีอยู่บนตัว — ห้ามบรรยายว่าถูกถอดอีก และห้ามเขียนว่ายังสวมอยู่ · "
                "ชิ้นที่ `เปิด/เลื่อนอยู่` = ยังสวมอยู่แต่ถูกถก/เปิดทาง — เขียนตามนั้นตลอดฉาก ห้ามปิดหรือใส่กลับเองจนกว่าจะมี label)")
    from .. import wardrobe as WD                       # 10-18 WARDROBE · which clothes, before what of them is on
    now = tc.now_after if view != "auditor" else tc.now_min
    if view == "auditor":
        outfit = lambda a: WD.words(tc.save, a, now) + (lambda m: f" [ตู้: {m}]" if m else "")(WD.menu(tc.save.db, a))
    else:
        outfit = lambda a: WD.words(tc.save, a, now)
    txt = DR.block(tc.save.db, ids, tc.save.name, head=head, outfit=outfit)
    if view != "auditor" and txt:
        extra = [x for x in (dress_open_line(tc, ids), dress_off_line(tc, ids)) if x]
        if extra:
            txt += "\n" + "\n".join(extra)
    return txt


def dress_open_line(tc, ids) -> str:
    """DRESS2 · what is pulled aside/up RIGHT NOW — still on the body, and the page must keep it that way until a label
    closes it (วัฒน์ 12-14: "ถกขึ้นเพื่อเปิดทางไปฉากอื่น" was forgotten between scenes)."""
    from .. import dress as DR
    rows = []
    for a in ids:
        d = DR.load(tc.save.db, a)
        op = [DR.SLOT_TH[s] for s, v in (d.get("slots") or {}).items() if v == "open"]
        if not op:
            continue
        t = int(d.get("turn") or 0)
        rows.append(f"{tc.save.name(a)}: " + ", ".join(op) + (f" (ตั้งแต่ T{t})" if t else ""))
    return (("[DRESS_OPEN] ยังสวมอยู่แต่เปิด/ถกไว้: " + " · ".join(rows)
             + " — เขียนตามนี้จนกว่าจะมี label ปิด (to:on) หรือถอด (to:off)") if rows else "")


def dress_off_line(tc, ids) -> str:
    """CLARITY5 C4 · what has been off since an earlier turn — the page must not undress it a second time."""
    from .. import dress as DR
    rows = []
    for a in ids:
        d = DR.load(tc.save.db, a)
        off = [DR.SLOT_TH[s] for s, v in (d.get("slots") or {}).items() if v == "off"]
        if not off:
            continue
        t = int(d.get("turn") or 0)
        rows.append(f"{tc.save.name(a)}: " + ", ".join(off) + (f" (ตั้งแต่ T{t})" if t else ""))
    return (("[DRESS_OFF] ถอดไปแล้วตั้งแต่ก่อนเทิร์นนี้: " + " · ".join(rows)
             + " — ไม่มีอยู่บนตัว ห้ามบรรยายว่าเพิ่งถูกถอด") if rows else "")


# 10-18 WARDROBE · the author's clothes reach the page only when a directive names who and THIS turn (W27 · FIT: a broad
# rule — "describe the clothes" — is skipped). Only the turns the clothes are new to the reader: the first turn, a change,
# someone who just came in. Every other turn [DRESS] alone keeps the prose from contradicting them.
DRESS_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on clothes]\n"
    "The clothes of {who} are new to the reader this turn: SHOW them in the prose — what [DRESS] says they wear, in one or "
    "two concrete images woven into the action (fabric · fit · what it leaves bare · how it moves on the body), never as a "
    "list. Keep to [DRESS]: nothing is added, taken off or put on that it does not say.{pc}"
)
DRESS_PC = (" For {pc} the clothes are seen as they are — the player's character is never shown choosing or changing "
            "them unless the player wrote it.")


def dress_directive(tc) -> str:
    who = [a for a in getattr(tc, "dress_show", None) or []]
    if not who:
        return ""
    pc = DRESS_PC.replace("{pc}", tc.save.name("pc")) if "pc" in who else ""
    return DRESS_DIRECTIVE.replace("{who}", ", ".join(tc.save.name(a) for a in who)).replace("{pc}", pc)


def pose_block(tc, ids) -> str:
    """10-16 DRESS ข้อ B · each person's posture at the end of the last turn they were planned in (turn.last_pos)."""
    lp = getattr(tc, "last_pos", None) or {}
    rows = [f"{tc.save.name(a)}: {lp[a][0]} (T{lp[a][1]})" for a in dict.fromkeys(ids) if a in lp]
    if not rows:
        return ""
    return ("[POSE] (where each person already is — keep it unless this turn's beats move them; a change is told as it "
            "happens, and a posture already held is never set up again, e.g. no second 'stands up from the chair') "
            + " || ".join(rows))


def covered_parts(save, aid: str) -> set:
    """The body parts this person's worn things cover (kind `covers`, else the slot's parts) — what nobody sees."""
    from .. import items as I, body as BODY
    if not I.has_box(save.db, aid):
        return set()
    led = I.ledger_for(save, 0, 0)
    wt = I.wear_table()
    out = set()
    from .. import dress as DR
    for r in led.box(aid)["rows"]:
        if not r["at"].startswith("wear:") or DR.item_off(save.db, aid, r["at"][5:]) == DR.STATE_TH["off"]:
            continue                                     # 10-16 DRESS · taken off covers nothing
        k = led.cat.get(r["k"]) or {}
        parts = list(k.get("covers") or (wt.get("slots") or {}).get(r["at"][5:], {}).get("needs_any") or [])
        regions = {BODY.parts().get(p, {}).get("region") for p in parts}
        out |= set(parts) | {d for p in parts for d in BODY.descendants(p) if BODY.parts().get(d, {}).get("region") in regions}
    return out


def event_line(tc, e) -> str:
    if e.get("text"):
        return e["text"]
    who = tc.save.name(e.get("who"))
    if e.get("label") == "healed":
        from .. import body as BODY
        return f"{who}: แผล{BODY.parts().get(e.get('part'), {}).get('th', '')}หายแล้ว"
    if e.get("label") in ("infected", "infection_worse"):
        return f"{who}: แผล {e.get('wound')} ติดเชื้อขั้น {e.get('stage')}"
    return f"{who}: {e.get('label')}"


def repair_note(tc, away) -> str:
    """The one corrective retry (turn.s3_auditor): say exactly what the machine could not place."""
    from .. import away as AW, brain as BR
    save = tc.save
    gone = [a for a in away if AW.until(save.db, a, tc.now_min)]
    rest = [a for a in away if a not in gone]
    out = []
    if rest:
        who = ", ".join(f"{a}={save.name(a)}@{save.where(a) or '?'}" for a in rest)
        out.append(f"[FIX] Your cast has {who}, who is not in the scene ({tc.here}). Choose ONE and answer the whole "
                   "corrected JSON: an enter label (listed in ELIGIBLE, or in another room of this same building — at mid, walking in), OR — when the story already has the PC with "
                   "them and the game's [HERE] is what is wrong — pc_at = the place they are at (the engine moves the PC there; "
                   "write it in the beats), OR drop them from cast AND from the beats.")
    for a in gone:                                       # 10-20 AWAY · out on an errand: no enter can bring them back yet
        u = AW.until(save.db, a, tc.now_min)
        out.append(f"[FIX] Your plan has {a}={save.name(a)} back in the scene, but they are away "
                   f"({BR.state(save.db, a).get('away_for') or 'an errand'} @{save.where(a) or '?'}) and cannot be back before "
                   f"{u // 60 % 24:02d}:{u % 60:02d}. Answer the whole corrected JSON: keep them OUT of the cast and of the "
                   "beats (a sound from where they are, or the PC wondering about them, is fine), OR a move label taking the "
                   "PC to them.")
    return "\n".join(out)


def intimacy_note(tc, who) -> str:
    """The one corrective retry for the mature layer (turn.s3_auditor): a romantic moment, no sex label."""
    from .. import intim as IN
    save = tc.save
    acts = " · ".join(f"{k}={v['th']}" for k, v in IN.table()["acts"].items() if k != "about")
    return ("[FIX] This turn reads as a romantic/intimate moment between the PC and " + ", ".join(f"{a}={save.name(a)}" for a in who) +
            " but your plan has no sex label. Flirting, teasing with intent, a kiss, a caress — each IS one, with the act "
            f"from the list ({acts}) and the partner's consent; a willing partner is never refused for the "
            "ladder — label what actually happened, the engine decides whether the stage climbs. If nothing intimate "
            "happens this turn, keep the plan as it was. Answer the whole corrected JSON.")


def solo_note(tc, ids) -> str:
    """CLIMAX C5 · the one corrective retry when a giver touches herself too and no solo label says so."""
    rows = ", ".join(f"{a}={tc.save.name(a)}" for a in ids)
    return ("[FIX] " + rows + " gives to someone in your plan and the scene says they touch themselves at the same time — "
            "but there is no solo label for them. If their own hand is on their own body this turn, add "
            '{"t":"sex","who":"<id>","with":"<id>","act":"solo",...} (who = with = them) beside the label already there; '
            "if not, keep the plan as it was. Answer the whole corrected JSON.")


def trigger_note(tc, trig) -> str:
    """PACE · the one corrective retry when the player's line meets a trigger on someone's card with no label for it."""
    from .. import intim as IN
    save, L = tc.save, IN.table()["triggers"]["list"]
    rows = ", ".join(f"{a}={save.name(a)}: {i} ({L[i]['th']})" for a, i in trig)
    return ("[FIX] The player's line is a moment on a card's ขึ้นเมื่อ/ดับเมื่อ — " + rows + " — but no arouse/sex label in your plan "
            "carries that cause. If it really happens to them this turn, send arouse for them (spark or rise, as the moment "
            "gives) with cause=<that id>, or add cause to the sex label that is already there; the machine does the speed"
            + (" (seduced: by = the one seducing them)" if any(i == "seduced" for _a, i in trig) else "") + ". "
            "If it does not happen to them, keep the plan as it was. Answer the whole corrected JSON.")


def errand_note(tc, errand) -> str:
    """10-20 AWAY · the one corrective retry for an errand with no exit label (turn.errand_unlabelled)."""
    save = tc.save
    rows = [f"{a}={save.name(a)} ({what}" + (f" → {room}={save.place_name(room)}" if room else "") + f", ≈{mins} min)"
            for a, what, mins, room in errand]
    return ("[FIX] Your plan sends " + ", ".join(rows) + " out of this room on an errand with no exit label. An errand takes "
            "real time — longer than this turn — so they cannot go and come back (or hand the thing over) in the same turn. "
            "If they go: add {\"t\":\"exit\",\"who\":\"<id>\",\"to\":\"<place id>\",\"for\":\"<what for>\",\"min\":<minutes>} and let the "
            "beats END with them still gone. If the thing is right here in this room (no leaving), rewrite the line so they "
            "do not leave. Answer the whole corrected JSON.")


def next_note(tc, ids) -> str:
    """STABLE 2 · the one repair when someone leaves in the plan with no cast `next` (turn.next_unlabelled)."""
    who = ", ".join(f"{a}={tc.save.name(a)}" for a in ids)
    return (f"[FIX] Your plan has {who} leaving the scene (or going to bed) but no cast next. If they SAY or plainly show what "
            "they go off to do (to bed, back to work, a bath, an errand to a named place), add next {\"act\":\"sleep|work|eat|leisure|"
            "home|errand\",\"at\":\"<place id>\"} on their cast line — the engine keeps them to it over their daily schedule. If "
            "nothing was said about it, answer the same plan. Answer the whole JSON.")


def need_note(tc, hits) -> str:
    """NEEDFIX (2026-11-07) · the one repair when the player's line says the PC does a body act and the plan has no
    `need` label for it (turn.need_unlabelled). The words only ask — the planner decides whether it really happened."""
    from ..bodies import event_links
    lab = {L["id"]: (L.get("label") or L["id"]) for L in event_links("need")}
    rows = ", ".join(f"{lab.get(a) or a} (“{word}”)" for a, word in hits)
    acts = "|".join(a for a, _w in hits)
    return ("[FIX] The player's line says the PC does a body act this turn — " + rows + " — but your plan has no need "
            "label for it. The need label is the ONLY way the engine moves that body's meters. If the act really happens "
            "in this turn's beats, add {\"t\":\"need\",\"who\":\"pc\",\"act\":\"" + acts + "\"} (one label per act) and let the beats "
            "show it. If the line only mentions it, plans it for later, or the act does not happen this turn, answer the "
            "same plan. Answer the whole JSON.")


def dress_note(tc, hits) -> str:
    """DRESS2 · the one repair when the beats change a garment with no `dress` label (turn.dress_unlabelled).
    The words only ask; the planner may send the label or take the change out of the beats. Direction matters:
    off = taken off · open = pulled aside/up, still ON · on = put back on. A 2-tuple old hit means off."""
    rows = []
    from .. import dress as DR
    for h in hits:
        a, w = h[0], h[1]
        d = h[2] if len(h) > 2 else "off"
        verb = {"off": "takes it off", "open": "pulls it aside or up (still on)", "on": "puts it back on"}.get(d, "changes it")
        note = ""
        names = DR.slots_named(w)
        if names:
            try:
                slots = DR.load(tc.save.db, a)["slots"]
                if all(slots.get(s) in ("off", "none") for s in names) and d in ("off", "open"):
                    note = " · [DRESS] already shows it OFF — take this out of the beats, do not undress it again"
            except Exception:
                pass
        rows.append(f"{tc.save.name(a)} ({w} — {verb}){note}")
    return ("[FIX] The beats change someone's clothes but the plan carries no `dress` label: " + "; ".join(rows) +
            ". The state only moves through the label: send {\"t\":\"dress\",\"who\":\"<id>\",\"part\":\"head|top|"
            "top_under|bottom|bottom_under|feet|all\",\"to\":\"off|open|on\"} with the DIRECTION the beats show — "
            "open = pulled aside/up and still on · off = taken off · on = put back on — or take the change out of the "
            "beats. Never undress a part that [DRESS] already shows off. Answer the whole JSON.")


def putdown_note(tc, hits) -> str:
    """CLARITY5 C3 · the one repair when the beats put a held thing down with no `item` label (turn.putdown_unlabelled).
    The words only ask; the planner may send the label or take the putting-down out of the beats."""
    rows = ", ".join(f"{tc.save.name(a)} holds {nm} (id {what}, {'put down' if mode == 'drop' else 'put away'})"
                     for a, what, mode, nm in hits)
    return ("[FIX] The beats put down or put away what someone is holding, but the plan carries no `item` label for it: "
            + rows + ". The state only moves through the label: send {\"t\":\"item\",\"op\":\"drop\",\"who\":\"<id>\","
            "\"what\":\"<id from [ITEMS]>\"} (the thing goes to this place) or {\"op\":\"unequip\"} (it goes into the "
            "bag), or take the action out of the beats. Answer the whole JSON.")


def dress_act_note(tc, hits) -> str:
    """CLARITY5 C4 · the one repair when a sex label's act needs skin while [DRESS] still has it covered.
    The words only ask; the planner may send the dress labels or take the act out of the beats."""
    from .. import dress as DR
    rows = ", ".join(f"{tc.save.name(a)} ({act}: " + ", ".join(DR.SLOT_TH[s] for s in slots) + " still worn)"
                     for a, act, slots in hits)
    return ("[FIX] An act that needs skin is planned, but [DRESS] still has it covered: " + rows + ". Clothes change only "
            "through a label: send {\"t\":\"dress\",\"who\":\"<id>\",\"part\":\"top|top_under|bottom|bottom_under|all\","
            "\"to\":\"open|off\"} for what moves THIS turn (opened or off before the act is written), or take the act out "
            "of the beats. Never undress a part [DRESS] already shows off. Answer the whole JSON.")


def voyage_of(tc, plan: dict):
    """SIAMFIX 12-29 · (place id, minutes) when the plan ends the PC over two days' journey from here, else None. "To the Siamese legation in
    Berlin" had no place of its own, the plan took the German embassy in Bangkok, and forty days at sea were charged."""
    from .. import atlas as ATLAS
    save, here = tc.save, getattr(tc, "here", None)
    ev = (plan or {}).get("ev") if isinstance((plan or {}).get("ev"), dict) else {}
    to = [x.get("to") for k in ("always", "ok") for x in ev.get(k) or [] if isinstance(x, dict) and x.get("t") == "move" and x.get("who") == "pc"]
    for p in to + [(plan or {}).get("pc_at")]:
        if not isinstance(p, str) or p == here or p not in save.places or here not in save.places:
            continue
        w = ATLAS.find(save, here, p, who="pc", t_min=int(getattr(tc, "now_min", 0) or 0))
        if w.get("ok") and int(w.get("min") or 0) > 2 * 1440:
            return p, int(w["min"])
    return None


def voyage_note(tc, far) -> str:
    save, (p, mins) = tc.save, far
    up = lambda x: save.place_name((save.places.get(x) or {}).get("parent") or "") or "?"
    return (f"[FIX] Your plan ends the PC at {p}={save.place_name(p)}, which lies in {up(p)}: {round(mins / 1440)} days of travel from here ({save.place_name(tc.here)}, "
            f"in {up(tc.here)}). Keep it only if the player's line really sets out on that voyage. If the line means a place near here that the map "
            "lacks, do not borrow a far one with a like name: add a place label {\"t\":\"place\",\"op\":\"new\",\"name\":\"<its name>\"} and end the PC in the "
            "nearest place of [PLACES] that holds it (the city itself), pc_at and the move label the same. Answer the whole corrected JSON.")


def pc_at_note(tc, clash: str) -> str:
    """STABLE 1b · the one repair when pc_at and the PC's move label disagree (turn.s3_auditor)."""
    save = tc.save
    to, at = (clash.split("|", 1) + [""])[:2]
    return (f"[FIX] Your move label takes the PC to {to}={save.place_name(to)} but pc_at says {at}={save.place_name(at)}. "
            "pc_at is where the PC is when THIS turn ends. Make them agree: the move's `to` and pc_at the same place, OR no "
            "move and pc_at the place the PC really stays. Answer the whole corrected JSON.")


def move_note(tc, goes) -> str:
    """The one corrective retry for a move (turn.s3_auditor): the player's line goes next door, the plan moves nobody."""
    save = tc.save
    where = ", ".join(f"{p}={save.place_name(p)}" for p in goes)
    return (f"[FIX] The player's line or your own beats take the PC to another place ({where}) but your plan has no move "
            "label — without one the game keeps the PC HERE and the story and the game drift apart. If the "
            "PC goes there THIS turn, add {\"t\":\"move\",\"who\":\"pc\",\"to\":\"<id>\"} (each companion going along: their own move to "
            "the same place) and let the beats end there. If the PC stays here (moving inside this place, or only talking "
            "about it, or the way was refused), rewrite the beats so the PC stays here. Answer the whole corrected JSON.")


def appt_note(tc, kind: str, ids: list) -> str:
    """6B · the one repair for the schedule (turn.appt_unlabelled)."""
    from .. import schedule as SCH
    cards = " · ".join(f"{i}: {(SCH.get(tc.save.db, i) or {}).get('what', '')}" for i in ids)
    if kind == "change":
        return (f"[FIX] The player changes something already on the schedule ({cards}) — add appt move (id, in) or appt cancel (id) "
                "for the card it is about, or answer the same plan if none of them is meant. Same JSON shape.")
    if kind == "done":
        return (f"[FIX] The player's line carries out something on the schedule ({cards}) — if it is really done in this turn's "
                "beats, add appt done (id); if not yet, answer the same plan. Same JSON shape.")
    return ("[FIX] The player names a time for later with someone (a promise / an appointment) — add appt new (who, what, "
            "in {n,unit}, at \"HH:MM\" if a clock time was said) so the engine keeps it, or answer the same plan if nothing "
            "was agreed. Same JSON shape.")


def power_note(tc, ids: list) -> str:
    """6E · the one repair for powers (turn.power_unlabelled)."""
    from .. import powers as P
    lst = " · ".join(f"{i}={(P.get(tc.save.db, i) or {}).get('name', i)}" for i in ids)
    return (f"[FIX] The player uses a special power ({lst} — see [POWERS]) — add a power label (who pc, id, target for a "
            "person / to for a place) instead of acting it out: the engine checks rest and cost and tells the Narrator what it "
            "shows (a warp is not a walk — no move label for it). If the power is NOT NOW in [POWERS], still send the label "
            "(the engine refuses it and says why). Same JSON shape.")


def realm_note(tc, kinds: list) -> str:
    """6D · the one repair for the law and the factions (turn.realm_unlabelled)."""
    from .. import law as LAW
    bits = []
    if "crime" in kinds:
        r = LAW.ruler_of(tc.save, tc.here)
        bits.append(f"the player's deed may break {r}'s law ([LAW]) in front of people — if the beats have them do it, add "
                    "law crime (act from [LAW], by, to) — a theft is item steal on the ok path, and if the roll FAILS and they "
                    "are caught, law crime act theft on the fail path")
    if "pay" in kinds:
        bits.append("the player pays what they owe — law pay (of = the faction) if someone of it is here to take it")
    if "favor" in kinds or "offend" in kinds:
        bits.append("the player helps / wrongs a faction's people — faction favor/offend (of, size)")
    if "event" in kinds:
        bits.append("something from [REALM EVENTS] happens in the scene — faction event (ev, of)")
    return ("[FIX] " + " · ".join(bits) + ". Add the label(s) only for what the beats really show this turn; otherwise "
            "answer the same plan. Same JSON shape.")


def things_note(verbs) -> str:
    """The one corrective retry for things (turn.s3_auditor): the player handled something, the plan moved nothing."""
    return ("[FIX] The player's line handles things (" + ", ".join(verbs[:4]) + ") but your plan has no item/trade label. "
            "Every thing eaten, drunk, bought, sold, paid, given, taken, picked up, drawn into a hand, put on or used up THIS "
            "turn needs its label, with ids from [ITEMS] (something found that is not in [ITEMS]: a new short id + new). "
            "If nothing really changes hands (the seller refuses, there is nothing there), keep it out of ev and make the "
            "beats say so plainly. Answer the whole corrected JSON.")


def call_note(tc, call: dict) -> str:
    """UNLK 9 · the one repair for a call the player asked for (turn.call_unlabelled)."""
    who = ", ".join(f"{a}={tc.save.name(a)}" for a in call["who"])
    w = f' "{call["word"]}"' if call.get("word") else ""
    return (f"[REPAIR] The player's line asks to be called{w} ({who}). Return the same plan with ONE `call` label in "
            "ev.always: {\"t\":\"call\",\"who\":\"<the one asked>\",\"to\":\"pc\",\"word\":\"<the word>\",\"accept\":"
            "\"yes|no|sometimes\"} — accept from who they are (their card, how they feel about the PC now); let the beats show it.")


def hearts_line(save) -> str:
    """GROW B · [HEARTS] the heart ids this world has (a world may add its own) with where each can go — in layer A: it
    changes only when the world's table does. The mature ones only where the layer is on."""
    from .. import rel as REL, intim as IN
    t = REL.hearts(save.db)
    rows = {k: v for k, v in (t.get("hearts") or {}).items() if IN.mature(save) or not v.get("mature")}
    if not rows:
        return ""
    start = [k for k in t.get("start") or [] if k in rows]
    return ("[HEARTS] (status label · heart) from no heart: " + " · ".join(start) + " | "
            + " · ".join(f"{k}→{'/'.join(x for x in v.get('to') or [] if x in rows) or '-'}" for k, v in rows.items())
            + " | none = end it")


def heart_note(tc, who) -> str:
    """GROW B · the one retry: the player's words speak of the pair's standing, the plan has no status label."""
    names = ", ".join(f"{a}={tc.save.name(a)}" for a in who[:3])
    return ("[REPAIR] The player's line speaks of love or a pair's standing (" + names + ") but your plan has no `status` "
            "label. If the standing changes THIS turn (a confession accepted · engaged · married · broke up), return the "
            "same plan with one status label in ev.always for each person whose standing changes ({\"t\":\"status\",\"who\":\"<npc>\",\"to\":\"pc\",\"heart\":\"<an id "
            "from [HEARTS]>\"}) — decided from who they are and how they feel; if it does not change (refused · not yet), "
            "let the beats show that and return the plan unchanged. Answer the whole JSON.")


def heart_short_note(why: list) -> str:
    """SHIPPLAY 12-27 · the one retry when a status label was refused only for want of a `why`."""
    return ("[REPAIR] The engine refused your status label(s): " + " · ".join(why[:3]) + ". If the story really carried them there this "
            "turn, return the same plan with the same status label(s) and `why` = that reason in a few words; if it did not, leave the label "
            "out and let the beats show how things stand. Answer the whole JSON.")


def names_note(who) -> str:
    """The one corrective retry for names (turn.s3_auditor): the player asked a name, the plan revealed nobody."""
    return ("[FIX] The player asks someone's name (" + ", ".join(who[:3]) + " is still nameless to the PC) but your plan "
            "has no reveal/promote label. If the name is told THIS turn: a reveal label for a person on the cards, or a promote "
            "label for an unnamed extra (a new short id + name + role). If it is not told, the beats must say so plainly — "
            "and nobody may be given a name in the beats or lines without its label. Answer the whole corrected JSON.")


def legacy_holding(save) -> str:
    """A v2 save made before phase 4 (no Actors/pc/items.json): the card's free-text money and bag, as before."""
    pc = save.actors.get("pc") or {}
    m = pc.get("money") or {}
    money = " ".join(f"{v} {k}" for k, v in m.items())
    return f"[HOLDING] {save.name('pc')}: เงิน {money or '-'} · ของ: {', '.join(pc.get('bag') or []) or '-'}"


def _ledger(tc, now):
    from .. import items as I
    return I.ledger_for(tc.save, now, tc.turn)


def items_block(tc) -> str:
    """4.10 · the Auditor (layer B): every thing the PC has with its id and the real money number; what people in
    the scene visibly hold or wear; what lies here; what a shop here sells, priced by the machine."""
    from .. import items as I
    from .. import goods as G
    save = tc.save
    if not I.has_box(save.db, "pc"):
        return legacy_holding(save) if (save.actors.get("pc") or {}).get("bag") or (save.actors.get("pc") or {}).get("money") else ""
    led = _ledger(tc, tc.now_min)
    money_id = I.economy()["money"]["id"]
    rows = []
    m = led.money("pc")
    pc_bits = [f"money={m} ({I.money_words(save.db, m)})"]
    for where, ws in (("bag", ("bag",)), ("hands", ("hand:",)), ("worn", ("wear:",))):
        got = [I.row_words(led, "pc", r, ids=True) + (f"@{r['at'][5:]}" if r["at"].startswith(("hand:", "wear:")) else "")
               for r in led.box("pc")["rows"] if r["k"] != money_id and any(r["at"].startswith(w) for w in ws)]
        pc_bits.append(f"{where}: " + (", ".join(got) or "-"))
    w, cap = led.weight("pc"), led.capacity("pc")
    if cap is not None:
        pc_bits.append(f"load {float(w):.1f}/{int(cap)} kg")
    rows.append(f"pc: " + " · ".join(pc_bits))
    for a in tc.present:
        if not I.has_box(save.db, a):
            continue
        seen = I.holding_words(led, a, ids=True)
        bits = [f"{k}: {', '.join(v)}" for k, v in seen.items()]
        if led.box(a).get("shop"):
            bits.append("sells: " + _stock(led, a, G))
        if bits:
            rows.append(f"{a}: " + " · ".join(bits))
    if (getattr(save, "meta", None) or {}).get("mature") is True:   # ZOMFIX 12-30 · the bag is not seen, so nobody told the
        from ..beat.types import dose as DOSE                          # planner who carries a drug (ตึกปิดตาย T7: drunk, no label)
        for a in ["pc"] + [x for x in tc.present if x != "pc" and I.has_box(save.db, x)]:
            got = DOSE.drugs_of(led, a)
            if got:
                rows.append(f"{a} carries (hidden from the others): " + ", ".join(f"{i}={k.get('name') or i}" for i, k in got)
                            + " — when anyone's body takes it this turn, that turn carries a `dose` label with this item id")
    here = f"place:{tc.here}"
    if I.has_box(save.db, here):
        b = led.box(here)
        lying = [I.row_words(led, here, r, ids=True) for r in b["rows"] if r["at"] == "here" and r["k"] != money_id]
        bits = [f"lying here: {', '.join(lying)}"] if lying else []
        if b.get("shop"):
            bits.append("stall sells: " + _stock(led, here, G))
        if bits:
            rows.append(f"{here}: " + " · ".join(bits))
    return "[ITEMS] (ids for item/trade labels · money is the engine's number — never state a different amount)\n" + "\n".join(rows)


def _stock(led, owner, G) -> str:
    from .. import items as I
    out = []
    for r in led.box(owner)["rows"]:
        if r["at"] != "stock":
            continue
        price = G.trade_price(led, owner, "pc", r.get("i") or r["k"], 1)
        out.append(f"{I.row_words(led, owner, r, ids=True)} @{price} ({I.money_words(led.db, price)})")
    return ", ".join(out) or "-"


def skills_block(tc) -> str:
    """4.10 · 13.2 · the Auditor only: the PC's skills as words + category, so a rolled act can name one."""
    from .. import skills as SK
    sheet = SK.load(tc.save.db, "pc")
    t = SK.table()
    have = " · ".join(f"{sid}={name}({cat}) {word}" for sid, name, word, cat in SK.words(sheet, tc.now_min)) or "-"
    return (f"[SKILLS] pc: {have}\n(a rolled act names act.skill = one of these ids only if it IS that skill — else a new short id + "
            f"act.new_skill{{name,cat}} · cat ∈ {'|'.join(t['cats'])})")


def holding_narr(tc) -> str:
    """4.10 · the Narrator: what is in hand and worn (the PC and people here) every turn, said as fact WITH its
    negative ("no weapon"), the bag only for things a label touched this turn, money only when it changed hands."""
    from .. import items as I
    save = tc.save
    if not I.has_box(save.db, "pc"):
        return legacy_holding(save)
    led = _ledger(tc, tc.now_after)
    rows = []
    for a in H.scene_ids(tc, [x for x in tc.present_after if I.has_box(save.db, x)]):   # CUTAWAY · the PC off-page
        seen = I.holding_words(led, a, ids=False)
        bits = [f"{k}: {', '.join(v)}" for k, v in seen.items()]
        if not [r for r in led.box(a)["rows"] if r["at"].startswith("hand:")]:
            bits.append("มือว่าง")           # CLARITY5 C3 · every body here, not only the PC — the page may not invent
        if a == "pc":
            armed = [r for r in led.box(a)["rows"] if r["at"].startswith(("hand:", "wear:"))
                     and (led.cat.get(r["k"]) or {}).get("cat") == "weapon"]
            if not armed:
                bits.append("ไม่มีอาวุธติดตัว")
            used = [w for o, w in tc.shown if o == a and any(r["at"] == "bag" and (r.get("i") == w or r["k"] == w)
                                                             for r in led.box(a)["rows"])]
            if used:
                bits.append("หยิบจากกระเป๋าในเทิร์นนี้: " + ", ".join(dict.fromkeys(led.name(w, a) for w in used)))
            # 4-i run b T40 "count the money left": nothing was paid, so no money line — and the Narrator counted
            # out "1 silver 8 copper" of its own (the purse held 11 silver 8 copper). The player's line naming money
            # is enough to say it.
            if tc.money_shown or any(w in tc.player_input.lower() for w in I.economy().get("money_words") or []):
                bits.append(f"เงินที่เหลือ {I.money_words(save.db, led.money(a))}")
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    return "[HOLDING] (fact — nobody holds, wears, uses or pays with anything else) " + " || ".join(rows) if rows else ""


def looks_now(tc) -> str:
    """5A.2 · C: what changes with who stands together — height against each other ('a head taller than…')."""
    from .. import looks as LK
    cmp_ = LK.compare(tc.save, H.scene_ids(tc, tc.present_after))        # CUTAWAY · the PC off-page
    if "สูงกว่า" in (getattr(tc, "last_pages", "") or ""):            # SIAMFIX 12-29 · who is taller was told a page ago; it did not change
        return ""
    return ("[LOOKS NOW] " + " · ".join(cmp_)) if cmp_ else ""


def outcome_line(tc) -> str:
    """4.6 · 13.2 · the Narrator gets the result and the manner — never the skill's name or number."""
    r = tc.roll
    if not r:
        return ""
    from .. import skills as SK
    return f"[OUTCOME] {SK.table()['grade_th'][r['grade']]} · ท่าทาง: {r['manner']}"


# ── Narrator ────────────────────────────────────────────────────────────────────────────────────
DIRECTIVES = {
    "none": "",
    "short": "[TURN_DIRECTIVE] Reach [GOAL] within [TRUE THIS TURN] and stop at [END].",
    "short_forbid": "[TURN_DIRECTIVE] Reach [GOAL] within [TRUE THIS TURN] and stop at [END]. {forbid}",
    # 5B A/B (plan 5B: "[TURN_DIRECTIVE] คำลงท้ายตามการ์ด ห้ามเดาจากร่าง — A/B ก่อนเปิด")
    "speech": "[TURN_DIRECTIVE] Every spoken line uses exactly the self-word, ending and call-word on that speaker's card "
              "(the `speech:` line) — never the ones a body's sex would suggest.",
}


def climate_bit(save, pid, t_min) -> str:
    """V1IN B5 · the season and, outdoors, the day's weather · WEATHERPLACE 12-07: per-place sky, never empty (unknown = a line that says so)."""
    from .. import climate as CL
    try:
        s = CL.line(save, pid, t_min)
    except Exception:
        return ""
    return f" · {s}" if s else ""


def spine_of(tc, who) -> tuple:
    return (getattr(tc, "spine", None) or {}).get(who) or ("", "")
