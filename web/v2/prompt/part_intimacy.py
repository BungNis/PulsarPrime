"""Intimacy, positions, finish, body signs

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from .. import circle as CIRCLE
from .. import peakcatch as PEAKCATCH
from web.engine._host import BUILD as H

# ── moved code ──
def intimacy_block(tc) -> str:
    """5F.1 · the Auditor (mature campaigns): each person here toward the PC (and toward each other on a ladder) — the
    rung, the consent cell, desire and the meter as words, past-it or not, and the axes. The machine says what CAN
    happen; the Auditor chooses what does, inside it."""
    from .. import intim as IN, rel as REL, restraint as RS, depth as DP, cutaway as CUT
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_min):
        return ""
    day = tc.now_min // 1440
    st = IN.table()["stages"]["th"]
    rows = []
    pcb = IN.tick(IN.body(save.db, "pc"), tc.now_min)
    # PCPEAK2 (11-14 · เจ้านาย: 'ระบบเสร็จของผู้เล่น … ต้องการมันกลับมา') · the PC's near-finish is shown to the Auditor
    # only on the warning turn (cl at max − 1 = 99), so it can write the body barely holding; never at 80 or below.
    pc_bits = [f"มิเตอร์ {IN.band(pcb['ar']) or 'สงบ'}"]
    if int(pcb.get("cl") or 0) >= int(IN.ctable()["max"]) - 1:
        pc_bits.append(f"ใกล้เสร็จ {IN.cl_band(int(pcb['cl']))} (ขอบ — เทิร์นนี้ยังไม่เสร็จ)")
    if IN.in_refractory(pcb, tc.now_min, IN.refractory_len(save.actors.get("pc"), True, IN.body(save.db, "pc"))):
        pc_bits.append("เพิ่งถึงจุดสุดยอด (ยังไม่ถึงอีกได้)")
    elif IN.chain_live(pcb, tc.now_min):
        pc_bits.append(chain_note(pcb))
    rows.append("pc: " + " · ".join(pc_bits))
    for a in tc.present:
        if a not in save.actors or not IN.adult(save, a, tc.now_min):    # a minor is never on this list
            continue
        b = IN.tick(IN.body(save.db, a), tc.now_min)
        p = IN.pair(save.db, a, "pc")
        bits = [f"→pc ขั้น {st[int(p['stage'])]}", f"ยินยอม: {IN.compliance(save.db, a, 'pc', day)}",
                f"ปรารถนา {int(p['desire'])}", f"มิเตอร์ {IN.band(b['ar']) or 'สงบ'}", f"ยอมรับการแบ่งปัน: {IN.sharing_word(save, a)}"]
        if b.get("cl"):
            bits.append(f"ใกล้เสร็จ {IN.cl_band(b['cl'])}")          # CLIMAX · the body's own nearness (the machine's call)
        if IN.sex_worker(save, a):
            bits.append("โสเภณี (จ่ายเงินด้วยป้าย trade = ไม่ต้องไต่บันได)")
        if IN.in_refractory(b, tc.now_min, IN.refractory_len(save.actors.get(a), False, IN.body(save.db, a))):
            bits.append("เพิ่งถึง")
        elif IN.chain_live(b, tc.now_min):
            bits.append(chain_note(b))
        tw = CIRCLE.tie_word(save, a, "pc", day)             # TRUEHEART 12-27 ง4 · body, person or love — a grudge may stand beside it
        if tw:
            bits.append(f"ต่อ PC: {tw}")
        ax = IN.axes_words(save.db, a, "pc")
        if ax:
            bits.append(ax)
        preg = IN.pregnancy(save.db, a)
        if preg:
            bits.append(f"ตั้งครรภ์ {(tc.now_min - int(preg['at'])) // 1440} วัน")
        rs = (getattr(tc, "restrain", None) or {}).get(a)
        bits += RS.auditor_bits(save, a, rs)                 # RESTRAIN · how well they hold back, toward whom, their style
        rows.append(f"{a}: " + " · ".join(bits))
    # NPCPAIR 11-13 (Q1–Q2) · two people here toward EACH OTHER — a pair with a live signal only (desire either way · a
    # break aimed at them · an act still running), at most 3 pairs, both directions in one line (consent is directional:
    # the label's `with` is whose consent it is). The engine already accepts such a label (sex.py needs only two adults
    # here); before this the Auditor only ever saw each person → pc, so two NPCs had no data to act on.
    from .. import shortplan as SP
    adults = [a for a in tc.present if a != "pc" and a in save.actors and IN.adult(save, a, tc.now_min)]
    cand = []
    for i, a in enumerate(adults):
        for b in adults[i + 1:]:
            pa, pb = IN.pair(save.db, a, b), IN.pair(save.db, b, a)
            da, db_ = int(pa.get("desire") or 0), int(pb.get("desire") or 0)
            ra = (getattr(tc, "restrain", None) or {}).get(a) or {}
            rb = (getattr(tc, "restrain", None) or {}).get(b) or {}
            try:
                acting = SP.scene_live(save, a, b, tc.now_min) or SP.scene_live(save, b, a, tc.now_min)
            except Exception:
                acting = False
            trying = ra.get("to") == b or rb.get("to") == a
            if da or db_ or trying or acting:
                cand.append((da + db_ + (60 if acting else 0) + (20 if trying else 0), a, b))
    cand.sort(key=lambda x: -x[0])
    for _n, a, b in cand[:3]:
        pa, pb = IN.pair(save.db, a, b), IN.pair(save.db, b, a)
        rows.append(f"{a}↔{b} (ระหว่างกัน · not the PC): {a}→{b} ขั้น {st[int(pa['stage'])]} · "
                    f"{b} ยอมรับ{a}: {IN.compliance(save.db, b, a, day)} · ปรารถนา {int(pa['desire'])} · "
                    f"{b}→{a} ขั้น {st[int(pb['stage'])]} · {a} ยอมรับ{b}: {IN.compliance(save.db, a, b, day)} · "
                    f"ปรารถนา {int(pb['desire'])}" + "".join(f" · {x}ต่อ{y}: {w}" for x, y in ((a, b), (b, a)) for w in [CIRCLE.tie_word(save, x, y, day)] if w))
    if any((getattr(tc, "restrain", None) or {}).values()):
        rows.append("ยับยั้ง: ยั้งได้ = keep it inside · สั่นคลอน = let it show (a long look, coming close, a double meaning, a light "
                    "touch — they do not start) · หลุด = they make the move · someone deliberately seducing a person: send arouse "
                    "(or the sex label) with cause seduced and by = the seducer, its level as strong as it was")
    # CONDOMSTATE 11-13 (Q4) · the Auditor plans penetration, so it must see the condom the body really wears.
    _here = [a for a in tc.present if a in save.actors]
    _intimate_prev = bool(CUT.scene(save.db).get("intimate")) \
        or any((IN.body(save.db, a).get("joined") or {}).get("with") for a in ["pc"] + _here)
    _cond = []
    for a in ["pc"] + _here:
        if (save.actors.get(a) or {}).get("sex") != "male":
            continue
        cv = DP.condom_view(save, a, _intimate_prev)
        stt = "used" if cv.get("used") else ("broke" if cv.get("broken") else ("on" if cv.get("on") else ""))
        if not stt:
            continue
        _cond.append(f"{a}: " + ("ถุงใช้แล้ว — ต้องถอด/เปลี่ยนก่อนสอดครั้งถัดไป" if stt == "used"
                                 else "ถุงแตกแล้ว" if stt == "broke" else "ใส่ถุงอยู่"))
    if _cond:
        rows.append("ถุง: " + " · ".join(_cond))
    ch = channels_line(tc)                               # BODYCHANNELS 11-13 · what is in use / open (Q5 A: one line)
    return ("[INTIMACY] (mature layer · the stage climbs one step with the desire for it — an act above it still happens and "
            "is labelled as it happened · 'ไม่ยอม'/'ขัดขืน' = never willing)\n" + "\n".join(rows)
            + (("\n" + ch) if ch else ""))


def channels_line(tc) -> str:
    """BODYCHANNELS 11-13 · one honest line at the plan point: each adult's open channels and the key parts already in
    use, with who holds them. Built from the previous turn's engine-accepted labels + the live `joined` record, never
    from the prose. A stale record is silence, not a guess (Q14). Shows free parts + occupied genitals/mouth/anus only
    (Q15 A) — hands/chest busy are not worth the tokens unless they are the whole story."""
    from .. import intim as IN
    save = tc.save
    if not IN.mature(save) or H.away(tc):
        return ""
    ids = ["pc"] + [a for a in tc.present if a in save.actors and IN.adult(save, a, tc.now_min)]
    th = IN.channel_table()["th"]
    turn = int(getattr(tc, "turn", 0) or 0)
    rows, known = [], 0
    for a in ids[:5]:
        st = IN.channel_state(save, a, turn)
        if not st:
            continue
        known += 1
        bits = [f"{th.get(c, c)}ว่าง" for c in st["free"]]
        for c in ("genitals", "mouth", "anus"):
            if c not in st["busy"]:
                continue
            if c in (st.get("got") or {}):
                bits.append(f"{th.get(c, c)}ถูกใช้โดย {st['got'][c]}")
            elif c in (st.get("used") or set()):
                bits.append(f"{th.get(c, c)}กำลังใช้งาน")
            else:                                        # joined · direction not trusted (side finding)
                bits.append(f"{th.get(c, c)}ถูกใช้อยู่")
        rows.append(f"{a}: " + (" · ".join(bits) if bits else "ไม่มีช่องว่าง"))
    if known < 2:
        return ""
    return ("ตอนนี้: " + " · ".join(rows) +
            " (ช่องว่าง = ใช้ได้ถ้าอีกฝ่ายยอม · ไม่ใช่คำสั่งให้ทุกคนเข้าฉาก)")


def positions_block(tc) -> str:
    """POSES (10-19) · the Auditor, in an intimate stretch only (a pose held from last turn · the player named one · an adult
    here at stage เลยเถิด or past toward the PC): what is held, what the player locked, each NPC's favourites/refusals, the
    poses open to each pair (ids by category — the label's `pose`), and the supports this room has (the label's `on`)."""
    from .. import intim as IN, poses as PO
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_min) or H.away(tc):   # CUTAWAY · built around the PC: not off-page
        return ""
    adults = [a for a in tc.present if a in save.actors and IN.adult(save, a, tc.now_min)]
    if not adults:
        return ""
    pk = getattr(tc, "pose_pick", None) or {}
    held, rows = [], []
    for a in ["pc"] + adults:
        st = PO.state(save.db, a)
        now = st["now"]
        last = (st["seen"].get(now.get("pose")) or {}).get("last_turn") if now.get("pose") else None
        if last is not None and int(tc.turn) - int(last) <= 1 and (now.get("with") in adults + ["pc"]) and a < str(now.get("with")):
            held.append(f"{a}+{now['with']} = {now['pose']} (since T{now.get('since_turn')})")
    hot = held or pk.get("pose") or any(int(IN.pair(save.db, a, "pc").get("stage") or 0) >= 3 for a in adults)
    if not hot:
        return ""
    if held:
        rows.append("held: " + " · ".join(held))
    # BODYCHANNELS 11-13 (Q6 A) · the 3-4 person arrangement: which roles the labels filled, which are empty.
    grp = {}
    for a in ["pc"] + adults:
        now = PO.state(save.db, a)["now"]
        pid = now.get("group")
        if not pid or int(tc.turn) - int(now.get("group_since_turn") or 0) > 1:
            continue
        g = grp.setdefault(pid, {"filled": set(), "missing": set()})
        if now.get("group_role"):
            g["filled"].add(now["group_role"])
        g["missing"] |= set(now.get("group_missing") or [])
    if grp:
        rows.append("group: " + " · ".join(
            f"{pid} roles {','.join(sorted(v['filled'])) or '-'} filled"
            + (f" · {','.join(sorted(v['missing']))} empty (no label does that role — fill it or do not write it)"
               if v["missing"] else "")
            for pid, v in grp.items()))
    if pk.get("pose") or pk.get("mods") or pk.get("at") or pk.get("described"):
        bits = []
        if pk.get("pose"):
            bits.append(f"pose={pk['pose']} LOCKED (the player named it — send exactly this on the PC's label)")
        if pk.get("mods"):
            bits.append("mods=" + ",".join(pk["mods"]))
        if pk.get("at"):
            bits.append(f"at={pk['at']}")
        if pk.get("described"):                           # 10-19 เจ้านาย: the closest pose, else the player's own
            bits.append("the player DESCRIBED the arrangement in their own words — on the PC's label send the CLOSEST pose "
                        "id below with pose_by=player (LOCKED like a named one); if no pose below is close, send no pose and "
                        "pose_free = the player's arrangement in a few English words — the prose follows the player exactly")
        rows.append("player: " + " · ".join(bits))
    for a in adults:
        pf = PO.prefs(save.db, a)
        bits = []
        if pf.get("fav"):
            bits.append("fav " + " ".join(sorted(pf["fav"])))
        if pf.get("never"):
            bits.append("never " + " ".join(sorted(pf["never"])) + " (put in one = not willing: consent pressed/forced/resisted)")
        if bits:
            rows.append(f"{a}: " + " · ".join(bits))
    memo, people = {}, 1 + len(adults)
    pairs = [("pc", a) for a in adults] + [(a, b) for i, a in enumerate(adults) for b in adults[i + 1:]]
    for a, b in pairs[:4]:
        ids = PO.allowed(save, a, b, people=2, memo=memo)
        by = {}
        for k in ids:
            by.setdefault(PO.spec(k, save.db).get("cat"), []).append(k)
        rows.append(f"{a}+{b}: " + " | ".join(f"{c}: {' '.join(v)}" for c, v in by.items()))
    if people >= 3:
        sx = "".join({"male": "M", "female": "F"}.get((save.actors.get(a) or {}).get("sex"), "") for a in ["pc"] + adults)
        g = [k for k in PO.allowed(save, "pc", adults[0], people=people, memo=memo, sexes=sx) if PO.spec(k, save.db).get("cat") == "group"]
        if g:
            rows.append(f"group ({people} here, max {PO.table()['group_max']} in it — every role the id names must be filled "
                        "by a label this turn; only people beyond the pose's capacity watch/wait · when 3-4 are in it, put the "
                        "group id as `pose` on EACH pair's label): " + " ".join(g))
    rp = PO.room_props(save, tc.here)
    if rp:
        rows.append("supports here: " + " · ".join(f"{k}" for k in list(rp)[:14]))
    return ("[POSITIONS] (POSES · a sex label's `pose` = one of these ids; `on` = a support here or any thing named in the "
            "scene; `mods`/`at` see the sex label) " + " || ".join(rows))


def position_narr(tc) -> str:
    """POSES · the Narrator: the arrangement of each act this turn — the pose's own line, the support, the how, each body's
    skill, the traits that change it, first time / favourite / unwilling, where it flows next."""
    from .. import poses as PO
    out, seen = [], set()
    for res in getattr(tc, "pose_out", None) or []:
        if res.get("group"):                             # 10-19 · the 3-4 person arrangement this turn's pairs make
            out.append(PO.group_line(tc.save, res))
            continue
        if not (res.get("pose") or res.get("free")):
            continue
        key = (res.get("pose") or res.get("free"), frozenset((res.get("give"), res.get("get"))))
        if key in seen:
            continue
        seen.add(key)
        # V1FEEL B2 · an arrangement the last turn already had is not described again (วัฒน์: missionary for 21 turns —
        # the full line every turn kept the same hands/knees/weight on the page)
        if res.get("changed") is False and not res.get("described") and not res.get("first") \
                and not res.get("never") and not res.get("fav") and not res.get("free"):
            g, t = res.get("give"), res.get("get")
            line = (f"{tc.save.name(g) if g else ''}+{tc.save.name(t) if t else ''}: the same arrangement as last turn "
                    "— do not describe it again; show only what moves or changes")
            if res.get("locked"):
                line += " · the player chose this arrangement"
        else:
            line = PO.say_line(tc.save, res, named=PO.asks_name(getattr(tc, "player_input", "")))
        if res.get("described"):                          # 10-19 · the closest catalog pose to the player's OWN words
            line += " · the player described this arrangement themselves — where the player's words and this line differ, the player's words win"
        elif res.get("locked") and not res.get("free"):
            line += " · the player chose this position — write exactly this arrangement"
        out.append(line)
    if not out:
        return ""
    return ("[POSITION] (how the bodies are arranged THIS turn — show it through where hands, knees, weight and faces are; "
            "a change from last turn is shown happening; the narration DESCRIBES the arrangement and never names it — no "
            "position name, Thai or English, in the prose) " + " || ".join(out))


def chain_note(b: dict) -> str:
    """PACE · the Auditor: a chain is open — another climax is possible, only on a turn the act goes on hard enough."""
    return f"เพิ่งถึง ครั้งที่ {int(b.get('chain') or 1)} ในชุด (ถึงซ้ำได้ถ้ายังทำต่อแรงพอ · ฉากที่กำลังจบ = ไม่ต้องส่ง peak)"


def names_block(tc) -> str:
    """5F.2 · newborns here (or whose mother is here) still waiting for a name."""
    save = tc.save
    rows = []
    for a, c in save.actors.items():
        if not c.get("needs_name"):
            continue
        if a in tc.present or any(p in tc.present for p in c.get("parents") or []):
            who = "the player names this child (only from the player's line)" if c["needs_name"] == "player" else "the parents name this child"
            rows.append(f"{a} ({c.get('sex')}, ลูกของ{' และ'.join(save.name(p) for p in c.get('parents') or [] if p)}): {who}")
    return ("[NAMES] " + " · ".join(rows)) if rows else ""


def restrain_narr(tc) -> str:
    """RESTRAIN R5 · someone who was with a third person, now beside their partner: shown in what they do (and whether a
    straight question gets a lie) — never said outright by the prose."""
    from .. import intim as IN, restraint as RS
    save = tc.save
    if not IN.mature(save):
        return ""
    present = ["pc"] + list(tc.present_after)
    rows = [RS.hide_line(save, a, tc.now_after, present) for a in tc.present_after if a in save.actors]
    rows = [r for r in rows if r]
    return ("[SECRET] (show it in behaviour only — never name it: " + " || ".join(rows) + ")") if rows else ""


def _joined_line(tc, a) -> str:
    from .. import joined as JD
    here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present_after", None) or [])))
    return JD.line(tc.save, a, here, int(getattr(tc, "turn", 0) or 0))


def finish_block(tc) -> str:
    """FB9 F1 · [FINISH] — one line per adult body in this turn's intimate acts / arouse labels (the PC included), in the same
    per-turn place as [INTIMATE] (never block A, never a card): `<name>: <stage> (<pace>) · <rule> · if they finish: <receipt>`.
    The Narrator chooses who finishes; the rule says what is forbidden / ordered; the receipt is what that finish WOULD be (an
    advance, pure — peakcatch confirms who really finished after the prose). Words: intimacy.json `finish`."""
    from .. import intim as IN, vox as VX
    save = getattr(tc, "save", None)
    if not save or not IN.mature(save):
        return ""
    ids = PEAKCATCH.scene_people(tc)
    if not ids:
        return ""
    w = PEAKCATCH.fwords()
    plan = PEAKCATCH.planned(tc)
    now = int(getattr(tc, "now_after", 0) or 0)
    th = IN.ctable()["stages"]["th"]
    rows = []
    wire = PEAKCATCH.wired(tc)                               # CLIMAXWIRE 12-13 · who gets the conditional passage (≤ wire.max)
    for x in ids:
        rule = PEAKCATCH.finish_rule(tc, x)
        rt = w["rules"][rule]
        if rule == "free" and x in plan:
            rt += " · " + w["rules"]["plan"]
        if (rule == "free" and w["rules"].get("edge_fast") and PEAKCATCH.stage_now(save, x) == 3
                and PEAKCATCH.pace_word(save, x) == w["pace"]["fast"] and any(x in o["pair"] for o in PEAKCATCH._outs(tc))):
            rt = w["rules"]["edge_fast"]                     # GENDERFEEL G3 · a quick body at the edge, still in an act with someone: it finishes now
            #   (live 12-18: PC เร็วมาก held at ขอบ 4 turns with "เลือกเองตามฉาก" while the man finished 3 times) · a player's hold still wins (rule "hold")
        out = next((o for o in reversed(PEAKCATCH._outs(tc)) if x in o["pair"]), {})
        rc = PEAKCATCH.receipt(
            save, x, out, now, labels=[r for r in getattr(tc, "recs", None) or [] if r.get("tag") == "v2_sex"],
            present=list(getattr(tc, "present_after", None) or []), turn=int(getattr(tc, "turn", 0) or 0),
            recent=VX.recent_of(tc))
        rec = PEAKCATCH.receipt_text(rc)
        if x in wire:                                        # CLIMAXWIRE · the climax passage the prose no longer gets from [CLIMAX_DETAIL]
            rec += w["receipt"]["join"] + PEAKCATCH.passage(tc, x, out, rc)
        rows.append(w["line"].format(who=save.name(x), stage=th[PEAKCATCH.stage_now(save, x)], pace=PEAKCATCH.pace_word(save, x),
                                     rule=rt, receipt=rec))
    return w["head"] + "\n" + "\n".join(rows)


def body_state_bit(save, a: str, bd: dict, now: int, turn: int = 0) -> str:
    """FB9 F3 · the one compact per-body bit of the intimate line: `แรง: <สดชื่น|เริ่มล้า|หอบ|หมดแรง> · หน้า: <ปกติ|เคลิ้ม|หลุด|ahegao>`.
    The face is held between turns (intim.face_level) and never given for the PC (the body only — wall [1]). The fixed rules
    for using it are ONCE in Narrator/mature.txt. Words: intimacy.json stamina · face."""
    from .. import stamina as STM, intim as IN
    parts = []
    sb = STM.bit(save, a)
    if sb:
        parts.append(sb)
    if a != "pc":
        ft = IN.face_table()
        lv = IN.face_level(save, a, bd, now)
        txt = ft["text"][lv] if lv else ""
        if lv:                                               # FACEHAB H3 12-12 · pieces from data/npc/face.json (stateless) · none = the old text
            fall = int((bd.get("face") or {}).get("lv") or 0) > lv
            pc = IN.face_pieces(save, a, lv, turn, fall)
            txt = "; ".join(pc) or txt
        parts.append(ft["bit"].format(word=IN.face_word(lv, IN.face_style_of(save, a)), text=ft["text_fmt"].format(text=txt) if lv else ""))
    tt = IN.tremor_table()                                   # FACEHAB H2 12-12 · the held tremor: any body incl. the PC (the body only — wall [1])
    tl = IN.tremor_level(save, a, bd, now)
    if tl >= 1:
        parts.append(tt["bit"].format(word=IN.tremor_word(tl), text=tt["text_fmt"].format(text=tt["text"][tl]))
                     + (tt["weak_note"] if a != "pc" and tl >= int(tt["weak_lv"]) else ""))   # FACEHAB H4 12-12 · say the legs outright
    return " · ".join(parts)


def intimate_narr(tc) -> str:
    """FACEHAB H2 12-12 · the wrapper: leaves `tc.intimate_said` (did this turn's intimate line carry anything) for tremor_narr."""
    r = _intimate_narr(tc)
    tc.intimate_said = bool(r)
    return r


def _intimate_narr(tc) -> str:
    """5F.1 · the Narrator: only in an intimate scene (a sex label this turn · a romantic/erotic tone · someone here past
    the stir line) — the meters as words, the voice ladder, how a peak landed. The PC gets the BODY only (wall [1]).
    Outside one, an NPC's axes are said only once they show in behaviour (corrupt ≥ 60 · broken)."""
    from .. import intim as IN, marks as MK, vox as VX
    from .. import bodysign as BS
    from .. import anatomy as AN
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_after):
        return ""
    out = getattr(tc, "intim_out", []) or []
    tone = tc.plan["tone"]                                   # W22 · the sub mode counts too (T7-T8: tense / romantic)
    hot = bool(out) or tone["mode"] in ("erotic", "romantic") or tone.get("sub") in ("erotic", "romantic")
    t = IN.table()
    rows = []
    # CLARITY5 C2 · `tc.vox_moan` is gone: no body is told it must moan this turn (the pool is an offer)
    tc.vox_offer = []                                        # VOICEFIX · every hot body offered a voice (choose or none)
    here = H.scene_ids(tc, [x for x in tc.present_after if x in save.actors and IN.adult(save, x, tc.now_after)])
    signs = sign_plan(tc, here)                              # BODYSIGN 11-10 · who must show a body sign this turn
    for a in here:
        b = IN.body(save.db, a)                              # CLIMAX · as the turn left it (cl was set at the act's end)
        b = IN.tick(b, tc.now_after) if not any(a in (o.get("cl") or {}) for o in out) else b
        peaked = any(a in o["peaked"] for o in out)
        in_act = a in ((getattr(tc, "intim_once", None) or {}).get("cl") or ())
        hot_a = hot or b["ar"] >= t["arousal"]["dial"]["stir"]
        bits = []
        if hot_a:
            w = IN.band(b["ar"])
            if w:
                bits.append(("ร่างกาย: " if a == "pc" else "") + "อารมณ์ " + w)
            sbit = body_state_bit(save, a, b, tc.now_after, int(getattr(tc, "turn", 0) or 0))      # FB9 F3 · strength word + the held face level — ONE bit, every hot turn
            if sbit:
                bits.append(sbit)
            # PCPEAK2 · the PC's reading reaches the page only on the warning turn (99); everyone else while touching
            pc_edge = a == "pc" and int(b.get("cl") or 0) >= int(IN.ctable().get("near") or IN.ctable()["max"] - 1)   # PEAKINFER · from ใกล้
            clw = IN.cl_band(b.get("cl")) if not peaked and ((in_act and a != "pc") or pc_edge) else ""
            if clw:                                  # CLIMAX · how near the body is — only while something touches it
                bits.append(f"ใกล้เสร็จ: {clw}")
            vs = IN.vox_of(b["ar"], b.get("cl"), in_act, peaked)
            act_line = act_words(tc, a)
            if act_line:                             # ACTS · what the act is for this body (gave / got · with whom)
                bits.append(act_line)
            # VOICEFIX ANATOMY-DESC · the part in use, named (วัฒน์: 15/19 lower-body turns never named it)
            parts_now = []
            for o in out:
                r = (o.get("roles") or {}).get(a) or {}
                if not (r.get("get") or r.get("inside")):
                    continue
                pw = AN.words(save, o.get("act"), a, int(getattr(tc, "turn", 0) or 0))
                if pw:
                    parts_now.append(pw)
            if parts_now:
                bits.append("ส่วนที่ใช้: " + " · ".join(dict.fromkeys(parts_now)))
            # VOICEFIX · the depth words (ปากช่องคลอด/ปากมดลูก) are a FACT, never a lens the budget can drop
            dep = []
            try:
                from .. import depth as DP
                for o in out:
                    f = (o.get("fit") or {}).get(a) or {}
                    if f.get("depth"):
                        dep.append(DP.line(save.name(a), f["depth"]))
            except Exception:
                pass
            if dep:
                bits.append(" · ".join(dict.fromkeys(dep)))
            # CLARITY5 C2 · the engine gives the WORDS and the FACTS, never the verdict. It used to set a rhythm per
            # body (a moan one turn in three, breath on the rest) and let a hot body outside any act moan every turn
            # (วัฒน์: *"มักจะเจอเสียงตลอดทั้งๆ ที่ฉากนั้นไม่ควรจะมี"*). Now only a body this turn's acts move gets the
            # pool, and the page decides from the facts whether any voice breaks at all.
            if in_act or peaked:                     # PEAKINFER · IKIGOE gone: any body in the act may be offered a voice
                _stg = IN.stage_of(b.get("cl"))                  # FB9 F4 · the voice stage = the body's near-finish stage
                bits.append(H.vox_cue(save, a, vs, int(getattr(tc, "turn", 0) or 0),
                                    VX.ctx_for(tc, a), VX.density(save, a), stage=_stg, recent=VX.recent_of(tc),
                                    panting=bool(PEAKCATCH.after_line(save, a, int(getattr(tc, "turn", 0) or 0))),
                                    stage_name=IN.ctable()["stages"]["th"][_stg]))
                tc.vox_offer.append(a)
                if _roles_of(tc, a)[2]:                  # the mouth is busy: an obstructed sound or none
                    bits.append("ปากไม่ว่าง — ถ้าเลือกมีเสียง จะเป็นเสียงอู้อี้ในลำคอ หรือเงียบไปเลย ไม่ใช่เสียงครางเต็มเสียง")
            for o in out:
                if a in o["rungs"]:
                    rung = o["rungs"][a]
                    if a != "pc" and rung == "ahegao" and MK.has_rung(save.db, a, rung):
                        rung = "peak-undone"         # MARK · the author's own ahegao for them rides on [MARK] (or did not come on)
                    if a == "pc" or not (MK.has_rung(save.db, a, rung) or MK.ladder_on(save.db, a, int(getattr(tc, "turn", 0) or 0))):
                        bits.append(("ถึงจุดสุดยอด" if a == "pc" else IN.rung_note(save, a, rung)))   # MKUL MK4a · the author's ladder speaks
                        pts = ((o.get("overwhelm") or {}).get(a) or {}).get("parts") or {}
                        if a != "pc" and rung == "ahegao" and pts:   # AHEGAO2 12-07 · what overwhelmed them, in words only
                            top = max(pts, key=lambda k: pts[k])
                            bits.append("เหตุที่ท่วม: " + t["overwhelm"]["cause_th"].get(top, ""))
                    n = int((o.get("chain") or {}).get(a) or 1)
                    if n >= 2:                       # PACE · ไม่รู้จบ: the next one is not the last one again
                        bits.append(f"ครั้งที่ {n} ติดกัน (ให้เห็นจากร่างกายว่าไวขึ้นและหลุดง่ายขึ้นกว่าครั้งก่อน — ไม่ต้องบอกเป็นคำ · ห้ามเล่าภาพเดิมซ้ำ)")
                f = (o.get("fit") or {}).get(a)
                if f and f.get("word"):                # 10-13 SIZE · what the other's size does to this body, this turn
                    bits.append(f"รับขนาดของ{save.name(f['of'])} ({f['size']}): {f['word']}")
                cw = H.cause_word(b, o.get("cause"), (o.get("sides") or {}).get(a))
                if cw and a in (o.get("vox") or {}):   # only the bodies in this label (vox keys them)
                    bits.append(cw)
            # FB9 F1 · no 'not yet / do not write the finish' line here any more: the rule per body is in [FINISH]
            for fr in getattr(tc, "frames", None) or []:     # 10-13 FRAME · what the height difference does in this posture
                if a in fr["lines"]:
                    bits.append(f"ร่างต่างกัน ({fr['note']}): {fr['lines'][a]}")
            if not peaked and IN.in_refractory(b, tc.now_after, IN.refractory_len(save.actors.get(a), a == "pc", IN.body(save.db, a))):
                bits.append("เพิ่งผ่านจุดสุดยอดไป — ห้ามเล่าว่าถึงอีก ห้ามเล่าซ้ำครั้งก่อน")
            _pc = PEAKCATCH.after_line(save, a, int(getattr(tc, "turn", 0) or 0))   # PEAKCATCH P4 · a finish booked after last turn's prose
            if _pc and not peaked:
                bits.append(_pc)
            if a != "pc":
                ax = IN.axes_words(save.db, a)
                if ax:
                    bits.append(ax)
            # W13 · the author's words for this body — stored by /เพศ · /ใกล้ชิด, never sent before, so a 9-inch the
            # author wrote met no reaction at all. W18: an NPC's appetite rides on their card now (every scene).
            if str(b.get("form") or "").strip():
                bits.append(f"{H.FORM_TAG} {str(b['form']).strip()}")
            sz = IN.size_of(b, (save.actors.get(a) or {}).get("sex"))
            if sz:                                       # 10-13 SIZE · the scale as a word the prose shows, never a number
                bits.append(f"ขนาด: {sz}")
            from .. import heft as HF                    # 10-13 HEFT · the weight of the body and of its parts, as words
            ww = HF.weight_word(save, a)
            hv = ([f"ตัว: {ww}"] if ww else []) + HF.parts(save, a, b)
            if hv:
                bits.append("น้ำหนัก: " + " · ".join(hv))
            if a in signs:                               # BODYSIGN · the offer the prose must show (one clause)
                bits.append(BS.text(save, signs[a]))
        jl = _joined_line(tc, a)                         # JOINED · still inside someone / still worn, this turn
        if jl:
            bits.append(jl)
        elif a != "pc" and IN.visible_axes(save.db, a):
            bits.append(IN.axes_words(save.db, a))
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    return ("[INTIMATE] (fact — the prose shows it, never names a number · ขนาด/รับขนาด = scale and strain: when that part is "
            "seen, held or in use, it shows in what the other sees and feels · อาการ: = a body sign the prose MUST show this "
            "turn, one clause, the body only — never what the PC decides about it · คติป้องกัน (`contra` / the card's "
            "'always protected') governs PENETRATION only — oral and other non-penetrative acts do not require a condom; "
            "the player's own line overrides and a condom the player asks for with the mouth is allowed) " + " || ".join(rows)) if rows else ""


# ── BODYSIGN (11-10) · the body's visible state — เจ้านาย "ถ้าระดับอารมณ์ของตัวละครชายถึงจุดหนึ่ง ให้บังคับบรรยายว่า เขา
# เริ่มแข็ง หรือใส่เสื้อผ้าอยู่ก็จะนูนขึ้นมา … บังคับทั้ง PC และ NPC ตัวอื่นๆที่อยู่ในฉาก". Buried inside [INTIMATE] the model
# read it as one more fact (probe T16-T20: the engine decided it 5/5 turns, the male's state reached the page 1/5) — the
# NARRDETAIL lesson again: a PER-TURN directive that names the point is what moves it. Same shape as [TURN_DIRECTIVE].
BODY_SIGN_DIRECTIVE = (
    "[BODY_SIGN — governs THIS turn on the body's visible state]\n"
    "{rows}. The body's visible state this turn: one clause for each, placed where that body is seen, pressed against or "
    "brushed by someone — clothed = the shape through the fabric, open or bare = seen. Even when {pc} is not looking "
    "there, the body is still there: give it through what is seen, touched or felt through the cloth. It is a fact of "
    "the body, not a number and not a summary of how aroused they are — and for the player-character, the body only, "
    "never what they decide about it."
)


def sign_plan(tc, here=None):
    """BODYSIGN · this turn's sign plan, computed once (both the [INTIMATE] fact and the directive read it)."""
    cache = getattr(tc, "_sign_plan", None)
    if cache is None:
        from .. import bodysign as BS, intim as IN
        save = tc.save
        if here is None:
            here = H.scene_ids(tc, [x for x in tc.present_after if x in save.actors and IN.adult(save, x, tc.now_after)])
        cache = BS.plan(tc, here)
        tc._sign_plan = cache
    return cache


def bodysign_narr(tc) -> str:
    """BODYSIGN · the standalone point-of-decision directive (DETAIL's shape) — "" when no body is due this turn.
    V1FEEL B2: a sign that is only still there (mode `keep`) is a fact in [CHANGES]; its must-directive comes every
    `cadence` turns (default 3), never on the same two bodies turn after turn. A peak/edge turn always shows it."""
    signs = sign_plan(tc)
    if not signs:
        return ""
    peak = any(o.get("peaked") for o in getattr(tc, "intim_out", None) or [])
    fresh = any(c.get("mode") != "keep" for c in signs.values())
    cad = max(0, int(H.directive_table().get("cadence_default", 3)))
    if not fresh and not peak and (cad == 0 or int(getattr(tc, "turn", 0) or 0) % cad != 0):
        return ""
    rows = []
    for a, c in signs.items():
        words = " / ".join(c.get("words") or [])
        if not words:
            continue
        head = "still there — say it short, a new image, not a repeat" if c.get("mode") == "keep" else "show it"
        rows.append(f"{tc.save.name(a)} ({head}): {words}")
    if not rows:
        return ""
    return BODY_SIGN_DIRECTIVE.format(rows=" || ".join(rows), pc=tc.save.name("pc"))


def climaxdetail_narr(tc) -> str:
    """CLIMAX_DETAIL 11-10c · a male's climax gets its own passage, seen through the body (X-ray) — "" when nobody
    finished. Built from the engine's own facts (load band/ml · destination · condom · depth/bulge)."""
    from .. import climaxdetail as CD
    return CD.facts(tc)


def joined_narr(tc) -> str:
    """JOINED 11-10 · still inside whom · a spent condom due to come off before the next penetration — "" when the
    bodies are not connected. V1FEEL B2: the plain connection is a fact in [INTIMATE] every turn; this per-turn
    directive is only for a turn with a DECISION on it (a condom spent/inside/broken, the withdrawal due, or JOINEDNEXT:
    a male finished inside and the bodies have not come apart — the page must show the withdrawal or the deliberate
    stay instead of cutting away) or a change of arrangement — otherwise it taught the page to re-state the same
    connection every turn."""
    from .. import joined as JD
    save = getattr(tc, "save", None)
    if not save:
        return ""
    here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present_after", None) or [])))
    urgent = any(JD.needs_say(save, a, int(getattr(tc, "turn", 0) or 0)) for a in here)
    changed = any((r or {}).get("changed") for r in getattr(tc, "pose_out", None) or [])
    peak = any(o.get("peaked") for o in getattr(tc, "intim_out", None) or [] if isinstance(o, dict))
    if not (urgent or changed or peak):
        return ""
    return JD.directive(tc)


# ── BOTH SIDES (11-10d) · เจ้านาย: "การบรรยายต้องบรรยายทั้งสองฝ่ายที่กำลังทำ ทั้งรับและรุก" — live T87: the climax turn
# follows the giver (his body, his breath, his seed) and gives the taker one line ("หัวนมแข็ง/ตัวสั่น"); nothing of what
# the receiving body does or receives. Same shape as BODY_SIGN: a per-turn directive naming the point.
BOTH_SIDES_DIRECTIVE = (
    "[BOTH_SIDES — governs THIS turn on an act between two bodies]\n"
    "{rows}. This turn has a doer and a taker, and the prose gives BOTH: the doer — posture, hands, rhythm, breath, what "
    "he does with the body under him; the taker — what that body does and receives: where it tightens and gives, the "
    "hips, the hands, the belly, the breath, how full or deep it is, what runs or leaks. Name the part in use where the "
    "act is done to it (the parentheses in the rows are the allowed words); do not slide to the hips or the belly and "
    "leave the part itself unnamed. When both give, both are shown from both sides. For the player-character, the body "
    "only — never what they decide about it.")


def both_sides_narr(tc) -> str:
    """BOTH SIDES · the per-turn ask for any act between two bodies (a solo arouse has one body and gets nothing)."""
    from .. import intim as IN
    from .. import anatomy as AN
    save = getattr(tc, "save", None)
    if not save or not IN.mature(save):
        return ""
    rows = []
    for o in getattr(tc, "intim_out", None) or []:
        if not isinstance(o, dict):
            continue
        pair = [a for a in (o.get("pair") or []) if a]
        if len(pair) < 2:
            continue
        roles = o.get("roles") or {}
        give = [a for a in pair if (roles.get(a) or {}).get("give")]
        take = [a for a in pair if (roles.get(a) or {}).get("get")]
        act = str(o.get("act") or "")
        pw = AN.words(save, act, (take[0] if take else pair[-1]), int(getattr(tc, "turn", 0) or 0))
        tail = f" ({pw})" if pw else ""
        if give and take:
            rows.append(f"{' และ'.join(save.name(a) for a in give)} → {' และ'.join(save.name(a) for a in take)}: {act}{tail}")
        else:
            rows.append(f"{' · '.join(save.name(a) for a in pair)}: {act}{tail}")
    if not rows:
        return ""
    # V1FEEL B2 · both sides on the turn the arrangement changes or a body peaks, else every `cadence` turns — the same
    # doer/taker pair described every turn is how the page stopped moving (วัฒน์ T24–T38)
    changed = any((r or {}).get("changed") for r in getattr(tc, "pose_out", None) or [])
    peak = any(o.get("peaked") for o in getattr(tc, "intim_out", None) or [] if isinstance(o, dict))
    cad = max(0, int(H.directive_table().get("cadence_default", 3)))
    if not changed and not peak and (cad == 0 or int(getattr(tc, "turn", 0) or 0) % cad != 0):
        return ""
    return BOTH_SIDES_DIRECTIVE.format(rows=" || ".join(dict.fromkeys(rows)), pc=save.name("pc"))


# ── ACTS AC6 (10-17) · the moan rhythm — เจ้านาย "เสียงครางในแต่ละเทิร์นบ่อยเกิน เทิร์นนี้ เทิร์นต่อไป และอีกหลายเทิร์นต่อเนื่อง"
# (ไซไฟแฟนตาซี 2 T15-T17: เนบิวล่า giving him her mouth moaned every turn in the same sentence). The machine decides whose
# voice breaks this turn — never the model's appetite for a sound: the one it is done to (or a mutual act, or alone),
# a giver only from doer_from up, a climax always; the held band (warm → high) one turn in held_every, the rest breath.
def _roles_of(tc, a) -> tuple:
    """(in a label, stimulated, mouth busy) for one body this turn, off the labels' roles."""
    inl = stim = mouth = False
    for o in getattr(tc, "intim_out", None) or []:
        r = (o.get("roles") or {}).get(a)
        if r:
            inl, stim, mouth = True, stim or bool(r.get("get")), mouth or bool(r.get("mouth"))
        elif o.get("solo") == a:
            inl, stim = True, True
    return inl, stim, mouth


# CLARITY5 C2 · `voice_mode` (the per-body moan rhythm) is GONE: the engine used to decide who may moan and how
# often — a rhythm table, a doujin override, and a hot body outside any act moaning every turn. The pool and the
# facts are enough; `voice.txt [VOICE_CONTROL]` says how the page infers it.

def act_words(tc, a) -> str:
    """ACTS · 'ท่า: ใช้ปากให้ (อมให้) กัส' — this turn's acts for one body, in the words the receiver's body gives them."""
    from .. import intim as IN
    save, out = tc.save, []
    for o in getattr(tc, "intim_out", None) or []:
        r = (o.get("roles") or {}).get(a)
        if not r or not o.get("act"):
            continue
        other = r.get("with")
        got = other if (r.get("give") and not r.get("get")) else a
        w = IN.act_th(o["act"], (save.actors.get(got) or {}).get("sex"))
        if not other:
            out.append(w)
        elif r.get("give") and r.get("get"):
            out.append(f"{w} กับ{save.name(other)}")
        elif r.get("give"):
            out.append(f"{w} → {save.name(other)} (ฝั่งให้" + (" · เป็นฝ่ายสอดใส่)" if (o.get("roles") or {}).get(other, {}).get("inside") else ")"))
        else:
            out.append(f"{save.name(other)} {w} (ฝั่งรับ" + (" · ถูกสอดใส่)" if r.get("inside") else ")"))
        if r.get("lead") and other:
            out[-1] += " · คุมจังหวะเอง"
    return ("ท่า: " + " · ".join(dict.fromkeys(out))) if out else ""
