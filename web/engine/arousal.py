"""Sensitivity gain, arousal

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
from web.engine._host import H

# ── moved code ──
def sens_gain(prof: dict, points, xp: float) -> bool:
    """Train a body. Adds `xp` to each named point's own pool and spends it at the going rate.
    Returns whether anything moved. In place; the caller owns the save.

    เจ้านายถาม 2026-08-09: "ชื่อนอกเหนือจากนั้นเราสามารถให้มันเพิ่มเองจากทุกครั้งที่มีฉากเล่นส่วนนั้นๆ
    ได้ไหม" — yes, and this is it. Every point runs on the same escalating price as the bond axes,
    for the same reason: a lane that only rises, at a flat rate, arrives at its ceiling and stops
    being a lane. This engine has shipped that mistake twice (`exp_intimacy` is still parked at 80
    today, and the bond axes at 88), and both times the symptom took weeks to notice because a
    value that has stopped moving looks exactly like a value nothing is happening to.

    Only the NPC side is trained. The PC keeps a map, but the thirteen points are a female body's
    and the player character is male in every save we have, so growing it would be arithmetic on a
    row that describes nobody."""
    if not isinstance(prof, dict) or not points or xp <= 0:
        return False
    smap = prof.get("body_sens")
    if not isinstance(smap, dict):
        smap = prof["body_sens"] = dict(H.BODY_SENS_INIT)
    pools = prof.get("sens_pool")
    if not isinstance(pools, dict):
        pools = prof["sens_pool"] = {}
    moved = False
    for pt in points:
        if pt not in H.BODY_SENS_POINTS:
            continue
        cur = smap.get(pt, H.BODY_SENS_NEUTRAL)
        new = H.pool_gain(pools, pt, cur, xp, H.BODY_SENS_NEUTRAL)
        moved = True                       # the pool changed even when the whole point did not
        if new != cur:
            smap[pt] = new
    return moved

def _apply_touch_sens(db: Path, iu: dict, turn: int, cfg: dict, peaked_npcs, body_npcs=None) -> None:
    """The other half of เจ้านาย's growth rule: the points a scene merely PLAYED WITH creep up too —
    but only on the turns that body actually finished (เจ้านายเคาะ 2026-08-30).

    เจ้านาย: *"ทำให้อีกฝ่ายเสร็จ 1 ครั้งถึงจะเริ่มนับ ไม่ใช่เปลี่ยนไปช่วยส่วนอื่นแล้วกลับมาทำต่อ
    แล้วยังนับเหมือนเดิม"* — and this lane was the loudest offender: it paid out every single turn a
    contact was reported, so a twenty-turn scene that switched between two channels and finished
    once trained the map twenty times. Measured on the real logs: `ไปไหนดี (copy)` paid on 54 turns
    where the engine ruled a peak on 7, and `ไปๆ` on 37 against 3.

    `peaked_npcs` is REQUIRED and has no default on purpose. A gate with a permissive default is a
    gate that silently stops existing the first time a caller forgets it, and this engine has
    shipped that exact failure before (a guard bound to the model's guess instead of the engine's
    ruling, ten false firings against eleven missed ones — see the note in tick_npc_body). Missing
    it now is a TypeError, which is a thing a test can see.

    ⚠️ Whose peak: HERS. The lane trains the body that was touched, so the event that qualifies is
    that body reaching its own peak — not the PC's, which is what `_apply_finish` already prices
    through FIN_SENS_POINTS for the organ she USED. Two directions, two triggers, still two lanes.

    This is what reaches the six points no channel names — หู · ท้อง · ต้นขา · สะโพก and the rest —
    and it matters more than it looks. Measured on the real logs (P0.2, 694 turns): seven of the
    thirteen points had never been reached ONCE, because the contact vocabulary the Auditor is
    asked for never included จูบ, หน้าอก or ทวาร in practice. Without this half those points would
    have kept whatever they were rolled and the map would be decorative for half the body.
    🔑 Which is exactly why the gate went HERE rather than on ACT_SENS_POINTS: narrowing the map to
    the channels a finish can be filed under would have left ท้อง/ต้นขา/สะโพก with no source at all.
    Slower is a rate; unreachable is a hole.

    Deliberately a fraction of what a finish is worth: being touched is not the same event as
    being the thing that finished him, and pricing them the same would make the ledger's headline
    number irrelevant to the body it is supposed to describe."""
    if not H.acts_mode(cfg):
        return
    pts = []
    for k in H._acts_named(iu or {}, "g"):        # `g` = what the PC did TO her; her points, hers
        for p in H.ACT_SENS_POINTS.get(k, ()):
            if p not in pts:
                pts.append(p)
    if not pts:
        return
    # Pipe B, and this is the layer it was built for: sensitivity accrues at 0.5 xp a turn against
    # an escalating price, so being a little wrong about it costs almost nothing while being SILENT
    # about it costs the whole map — which is what a crowded scene got until now.
    #
    # SPLIT rather than handed to each. `acts_give` is one list for the whole turn and carries no
    # per-person breakdown, so with two names in the room the honest statement is "this contact
    # happened with one of these two" — and dividing says exactly that, where copying would claim it
    # happened twice. The turn's total stays what it always was, so no crowd can inflate a body's
    # training; each name simply gets the fraction the evidence supports. One participant divides by
    # one, which is the ordinary case and is byte-identical to what this line did before.
    who = H._act_participants(db, iu, turn, body_npcs)
    if not who:
        return
    # 🔑 …and the SHARE is still divided by everyone the turn was with, not by the shortlist below.
    # Someone else failing to peak is not evidence that this contact happened harder, so promoting
    # a half-share to a whole one because the other name dropped out would be inventing the very
    # thing the split was written to avoid stating.
    share = H.SENS_TOUCH_XP / len(who)
    for nid in who:
        if nid not in peaked_npcs:
            continue                       # ← the 2026-08-30 gate. See the docstring.
        pp = db / "NPCs" / nid / "Profile.json"
        prof = H.load_json(pp)
        if isinstance(prof, dict) and prof and sens_gain(prof, pts, share):
            H.save_json(pp, prof)

def finish_summary(rel: dict) -> dict:
    """สมุดนับที่ **โชว์บนจอ** — สองบรรทัด ไม่ใช่ตาราง (เจ้านายเคาะ 2026-08-14).

    เจ้านาย: *"จำนวนครั้งนับแค่อย่างเดียวคือ ครั้ง ไม่มีเขาทำให้ เราทำให้ หรือรวม เอาออก นับแค่ว่า
    เธอใช้ร่างกายทำให้เขาไปกี่ครั้งเท่านั้นพอ สั้น ๆ นับง่าย … ครั้งแรกเก็บเป็นสถานะสั้น ๆ แค่ว่า
    ทำกับใคร/ที่ไหน/อย่างไร … การทำให้เสร็จนับรวมกับจำนวนครั้งไปเลย นับเฉพาะที่เสร็จ"*

    ⚠️ นี่คือ **ชั้นแสดงผลล้วน ๆ** — ไม่มีอะไรถูกลบออกจากเซฟ และไม่มีตัวนับไหนหยุดเดิน
    `acts` (แปดท่า × ให้/รับ) ยังนับครบเหมือนเดิมทุกเทิร์น เพราะมันไม่ได้มีไว้โชว์: มันเป็นท่อป้อน
    ระบบเสียง VOX · บันไดขั้นความสัมพันธ์ · และตัวคูณความไวของแต่ละจุด ⇒ ยุบ *สมุดที่โชว์*
    ไม่ใช่ยุบ *สิ่งที่นับ* (เจ้านายเคาะทางนี้เอง เมื่อถามว่าจะยุบแค่ไหน)

    "จำนวนครั้ง" = ผลรวมของทุกช่องทางใน `finish` ซึ่งตามนิยามของสมุดนั้นนับเฉพาะเทิร์นที่
    **เครื่อง** ยืนยันว่าถึงจุดสูงสุดแล้วเท่านั้น ⇒ ข้อ "นับเฉพาะที่เสร็จ" ได้มาฟรีจากโครงเดิม"""
    fin = (rel or {}).get("finish")
    fin = fin if isinstance(fin, dict) else {}
    # ต่อช่องทาง เรียงมากไปน้อย — เจ้านายยืนยันรูปนี้ 2026-08-14: *"ฉันต้องการเห็นแค่จำนวนครั้งที่
    # ทำให้อีกฝ่ายเสร็จแค่นั้น … เช่น เรนะ มือ 3 ครั้ง"* ⇒ ไม่ใช่เลขรวมก้อนเดียว และไม่ใช่ตาราง
    # ให้/รับ/รวม/ต่อวัน · หนึ่งแถวคือหนึ่งช่องทาง จบ
    by = []
    times = 0
    for k, v in fin.items():
        try:    c = int(v or 0)
        except (TypeError, ValueError): c = 0
        if c > 0:
            by.append({"key": k, "times": c})
            times += c
    by.sort(key=lambda r: (-r["times"], r["key"]))
    ff = (rel or {}).get("fin_firsts")
    ff = ff if isinstance(ff, dict) else {}
    first = None
    for chan, row in ff.items():
        if not isinstance(row, dict):
            continue
        try:    t = int(row.get("turn") or 0)
        except (TypeError, ValueError): t = 0
        # เทิร์นแรกสุดชนะ — ห้ามพึ่งลำดับคีย์ของ dict เพราะมันคือลำดับที่ *ช่องทาง* ถูกเปิด
        # ไม่ใช่ลำดับเวลา และเซฟที่แก้ด้วยมือจะสลับได้เงียบ ๆ
        if first is None or t < first["turn"]:
            first = {"turn": t, "how": chan, "with": str(row.get("with") or ""),
                     "where": str(row.get("loc") or ""), "day": row.get("day")}
    return {"by_channel": by, "times": times, "first": first}

def _apply_finish(db: Path, it: dict, iu: dict, turn: int, index: dict, cfg: dict,
                  peaked: bool, body_npcs=None) -> bool:
    """The finish ledger (เจ้านายออกแบบ 2026-08-09). Returns whether PC/04_Intimate.json is dirty.

    Runs SEPARATELY from _apply_acts and not inside it, because that one returns early the moment
    the Auditor sends no acts_give/acts_take — which it does on about a quarter of turns. A ledger
    that silently skipped a quarter of the finishes would be worse than no ledger, since the number
    it showed would look complete.

    `peaked` is the engine's own ruling, taken from the arousal meter after the refractory guard.
    The model is never asked whether a climax happened — only what did it and how many times — so
    the field it cannot be wrong about is the field it is not consulted on. It can under- or
    over-count a real event; it cannot invent one."""
    if not H.acts_mode(cfg):
        return False
    chan = H._fin_named(iu)
    her  = H._fin_count((iu or {}).get("her_peaks"), H.FIN_PEAK_MAX) \
        if (iu or {}).get("her_peaks") else 0
    his  = H._fin_count((iu or {}).get("finish_n"), H.FIN_N_MAX) if peaked else 0
    if not peaked:
        chan = ""                          # …no engine-confirmed climax, no channel to file under
    if not chan and not her:
        return False

    # Deliberately the LEAD only, where _apply_acts walks every named partner — because these two
    # ledgers count different kinds of thing. A contact can honestly have happened with two people
    # in one turn, so two `acts` rows are two true statements. A finish is one event with one
    # destination, and `finish[chan]` is a whole number: writing it to both rows would state that
    # it happened twice, and there is no half of it to split. `_ledger_partners`[0] is the name the
    # model reported first, which is the best available answer to "with whom" and is exactly what
    # this line resolved to before the field could hold more than one name.
    _lp = H._ledger_partners(db, iu, turn, body_npcs)
    nid = _lp[0] if _lp else ""
    rp  = (db / "NPCs" / nid / "Relationships.json") if nid else None
    rel = H.load_json(rp) if (rp and rp.exists()) else None
    if not isinstance(rel, dict) or "fear" not in rel:
        rel, rp = None, None

    for store in ([it] + ([rel] if rel is not None else [])):
        if chan:
            fin = store.setdefault("finish", {})
            if not isinstance(fin, dict):
                fin = store["finish"] = {}
            try:    fin[chan] = int(fin.get(chan, 0) or 0) + his
            except (TypeError, ValueError): fin[chan] = his
        if her:
            try:    store["her_peaks"] = int(store.get("her_peaks", 0) or 0) + her
            except (TypeError, ValueError): store["her_peaks"] = her
    if chan and rel is not None:
        # A rate per in-game day needs the day the channel opened, and nothing else already holds
        # it — `firsts` is keyed on the CONTACT vocabulary and means a different event.
        ff = rel.setdefault("fin_firsts", {})
        if isinstance(ff, dict) and chan not in ff:
            # `loc` เพิ่ม 2026-08-14 — เจ้านายขอให้ครั้งแรกเก็บ **ทำกับใคร / ที่ไหน / อย่างไร**
            # และสามข้อนั้นมีอยู่แล้วสองข้อ (`with` และตัวคีย์ `chan`) ขาดแค่สถานที่
            # อ่านตอนเขียนเท่านั้น เพราะที่ที่เกิดขึ้นเป็นข้อเท็จจริงของ *วันนั้น* — ไปอ่านทีหลัง
            # จะได้ห้องที่เรื่องเดินไปถึงในภายหลัง ซึ่งเป็นคนละที่และไม่มีอะไรฟ้อง
            ff[chan] = {"turn": turn, "day": H.clock_day(index), "with": "pc",
                        "loc": str((H.load_json(db / "World" / "01_Geography.json")
                                    .get("current_location") or {}).get("name") or "")}
    if rp is not None:
        # เจ้านายเคาะ (ก): the organ she USED is the one that grows. Priced per finish, not per
        # turn — this is the event the whole ledger is now defined around.
        prof_p = db / "NPCs" / nid / "Profile.json"
        prof = H.load_json(prof_p)
        if chan and isinstance(prof, dict) and prof:
            if sens_gain(prof, H.FIN_SENS_POINTS.get(chan, ()), H.SENS_FINISH_XP * max(1, his)):
                H.save_json(prof_p, prof)
        H.save_json(rp, rel)
    return True

# `trauma_cues()` stood here until 2026-08-08 (pcslim). It turned a banked number into a behaviour
# cue whenever trauma >= 30 and composure was under 60 — the same shape as hp_condition_cues, which
# does work. This one did not, and the measurement is the reason it is gone rather than tuned:
# across the campaign where it fired MOST (105 of 241 turns), the density of the very behaviours it
# asked for came out at 1.37 per 1,000 characters against 1.35 on the turns it stayed silent, and
# the turns it fired on were the heavy ones that should have scored higher anyway. In the other
# long campaign it never fired at all in 245 turns, because trauma peaked at 21 and the gate is 30.
# A cue the narrator does not answer is prompt weight that buys nothing.

def arousal_step(state: dict, label: str, dial: dict, adv_min: int, now_min: int,
                 cfg: dict, sens: float = 1.0, refr_default: int = None) -> tuple:
    """Decay for the minutes that passed, then fold in this turn's LABEL. Returns (level, peaked).

    Shared by the PC and by every NPC body (tick_npc_body) on purpose: if the two walked their
    meters with separate arithmetic, one of them would eventually drift — the same scene would
    move the player and the character opposite them at different rates, and nothing would report
    that. One function, one rate, whoever is being ticked.

    `state` only has to carry `arousal` (and optionally peak_at_min/refractory_len_min for the
    refractory check), which is true of both the PC's Intimate file and an NPC's `now` block.

    `refr_default` is the ONE thing the two sides no longer share — see npc_refractory_min. Passing
    nothing keeps the PC's behaviour byte-identical, which is what every existing caller and test
    is written against."""
    ar = int(state.get("arousal", 0) or 0)
    if adv_min > 0 and ar > 0:                                   # decay on the in-game clock
        ar = max(0, ar - int(round(dial["decay"] * adv_min / 60.0)))
    refr = H.in_refractory(state, now_min, cfg, refr_default)
    gain = H.AR_LABELS.get(label, H.AR_LABELS.get(label.lower(), 0)) if label else 0
    if gain == H.AR_PEAK_SENTINEL:
        if not refr:
            return ar, True
        # Still inside the window — the body does not go again. See AR_REFRACTORY_PEAK.
        gain = H.AR_LABELS.get(H.AR_REFRACTORY_PEAK, 0)
    if gain:
        step = int(round(gain * sens))
        if refr:
            step = int(step / H.AR_REFRACTORY_DIV)
        ar = min(H.AR_MAX, ar + step)
    return ar, False

# ── NPC bodies (2026-07-29) ───────────────────────────────────────────────────────────────────
# Until now only the PC had a body: clothing slots, a posture, an arousal meter. The cast had a
# mind — desire, fear, a consent record — and nothing physical at all, which left the ONE thing
# research said models lose first (who took what off, who is in what position) with nowhere to
# live but the model's own memory of the last few turns. `now` is that missing half.
#
# It sits in Profile.json rather than Relationships.json because it is a fact about the CHARACTER,
# not about their bond with the player: a character is dressed or not dressed regardless of who is
# in the room. Same two-tier policy as the deep fields — only characters with a Bond.json get one.
# ═══ ค่าสถานะมนุษย์ · เจ้านายเคาะ ⑧⑩⑪ 2026-08-22 (P2 schema · P4 กลไก) ═════════════════════
# เจ้านาย: *"เรายังขาดค่าสำคัญไปคือค่า หิว กระหาย ปวดฉี่ ปวดอึ ความเหนื่อย ความเจ็บ อารมณ์
# สถานะร่างกาย จิตวิทยา"* — สี่ตัวนี้คือของที่ไม่มีเลย ที่เหลืออีกห้ามีมิเตอร์อยู่แล้วหรือคำนวณได้.
#
# ⚠️ ทิศทางไม่เหมือนกัน และนี่คือกับดักของทั้งชุด: satiety/hydration เป็น**ถังสำรอง** (100=ดี
# นับลง) ส่วน bladder/bowel เป็น**ถังแรงดัน** (100=แย่ นับขึ้น). ตารางคำของสองกลุ่มจึงวิ่งคนละทาง
# และทุกจุดที่อ่านต้องรู้ว่ากำลังอ่านกลุ่มไหน — ดู NEED_BANDS.
# ── แกนที่ยังเดินอยู่ กับแกนที่ปลดระวางแล้ว ────────────────────────────────────────────────────
# 🚫 เจ้านายเคาะ 2026-08-23: *"เอาค่า ปวดอึ ออก แค่ปิดใช้งาน มันทำให้การเล่นยุ่งยากไป เหลือแค่
#    ปวดฉี่ก็พอแล้ว"* — `bowel` ถูกยกออกจากลู่ที่เดิน แต่**ไม่ได้ถูกลบ**: ตารางทุกใบข้างล่างยังมี
#    แถวของมันครบ ชื่อสถานะยังจองไว้ในยามชื่อชน และค่าที่ค้างในเซฟจริงไม่ถูกแตะสักไบต์.
#    เปิดกลับ = ย้ายชื่อจาก NEED_RETIRED ขึ้นมา NEED_METERS บรรทัดเดียว จบ.
#
# 🔑 ไม่ใช่สวิตช์ (กฎ ① ห้ามแถมสวิตช์เปิด/ปิด — มี 33 ตัวแล้ว): ไม่มีคีย์ใน Settings.json ไม่มีปุ่ม
#    บนจอ ไม่มีทางพลิกตอนรัน. เป็นกำแพงเชิงโครงสร้างที่ทุกลู่อ่าน**จุดเดียว** ผ่าน need_live().
# 🔑 ทำไมต้องจุดเดียว: แกนนี้มีคนเดินถึง **ห้าจุด** — ไหลตามเวลา · แรงดัน · สมาธิแตก · ป้ายเข้า
#    พรอมต์ · การ์ดบนจอ. ปิดไปสี่จุดแล้วลืมจุดที่ห้า คือรูปเดียวกับ npc_refractory เป๊ะ
#    (ยามที่คุมแค่ทางเดียว) และอาการของมันคือ "ปิดแล้วแต่ยังโผล่" ซึ่งมองไม่เห็นจนกว่าจะเจอเอง.
NEED_METERS  = ("satiety", "hydration", "bladder")
NEED_RETIRED = ("bowel",)
NEED_INIT    = {"satiety": 100, "hydration": 100, "bladder": 0, "bowel": 0}

def need_live(meters) -> tuple:
    """กรองรายชื่อแกนให้เหลือเฉพาะตัวที่ยังเดินอยู่ — คำถาม "ตัวนี้ยังใช้อยู่ไหม" ถูกถามที่นี่ที่เดียว."""
    return tuple(m for m in meters if m in NEED_METERS)

# ชื่อที่แกนนี้ใช้เรียกตัวเองนอกเครื่อง — ทั้งใน [P:] ที่ผู้เล่าอ่าน และบนการ์ดที่ผู้เล่นอ่าน. เดิม
# ตารางนี้เขียนคาอยู่กลาง _pc_state_bits ตอนที่มีคนอ่านรายเดียว; พอการ์ดมาเป็นรายที่สอง (2026-08-23)
# มันก็เข้าเงื่อนไข "กฎเดียวกันเขียนสองฝั่ง" ทันที ⇒ ยกออกมาให้ทั้งคู่อ่านตัวเดียวกัน.
# ตารางเก็บชื่อไว้ครบทุกแกนรวมตัวที่ปลดระวาง แล้วค่อยกรองด้วย need_live() — ป้ายของ bowel จึงไม่หาย
# ไปจากโค้ด และวันที่เปิดกลับก็ไม่ต้องมานั่งนึกว่ามันเคยชื่ออะไร
NEED_TAGS_ALL   = {"satiety": "food", "hydration": "water", "bladder": "bladder", "bowel": "bowel"}
NEED_PANEL_TAGS = tuple((m, NEED_TAGS_ALL[m]) for m in need_live(NEED_TAGS_ALL))

NPC_NOW_INIT = {
    "outfit":      None,     # filled with OUTFIT_INIT at seed time (a fresh dict per character)
    "outfit_desc": "",
    "removed_at":  "",
    "posture":     "",
    "arousal":     0,
    "peak_at_min": None,
    # ⑧ ลงทั้ง PC และ NPC. จ่ายไหวเพราะทุกช่องเงียบตอนค่าปกติ (ดู NEED_BANDS) — เทิร์นธรรมดา
    # จ่าย 0 ตัวอักษร และค่าพวกนี้เครื่องเดินเอง ไม่ขอฟิลด์ใหม่จากโมเดลสักตัว
    "satiety":     100,
    "hydration":   100,
    "bladder":     0,
    "bowel":       0,
    "need_clock":  None,     # นาทีในเกมที่เดินมิเตอร์พวกนี้ครั้งล่าสุด (None = ยังไม่เคยเดิน)
}

def npc_now(prof: dict) -> dict:
    """The character's physical state, normalized. Absent keys read as FULLY DRESSED and neutral —
    never as undressed — the same defensive default `_outfit_of` takes for the PC."""
    now = prof.get("now")
    if not isinstance(now, dict):
        now = {}
    out = {k: (dict(H.OUTFIT_INIT) if k == "outfit" else v) for k, v in NPC_NOW_INIT.items()}
    for k, v in now.items():
        if k in out:
            out[k] = v
    out["outfit"] = H._outfit_of(out)          # reuse the PC's slot validator — same slots, same labels
    return out

def fold_body_into(now: dict, body: dict) -> dict:
    """Write one `body` report onto a normalized `now`, in place, and return it.

    Split out of tick_npc_body so the second pass folds clothing through THIS function rather than
    a copy of it: unrecognized slot/label pairs are ignored (never a wipe), an omitted slot keeps
    what it had, and the engine clears its own removed_at note once everything is back on. Two
    writers of the same field with two implementations is how the guards quietly stop matching."""
    if not isinstance(body, dict):
        return now
    moved = body.get("outfit")
    if isinstance(moved, dict):
        for k, v in moved.items():
            lv = str(v).strip().lower()
            if k in H.OUTFIT_SLOTS and lv in H.OUTFIT_STATES:
                now["outfit"][k] = lv
    for key in ("posture", "removed_at", "outfit_desc"):
        val = str(body.get(key) or "").strip()
        if val:
            now[key] = val[:H.APPEAR_CAPS.get(key, 60)]
    # Clothes back on ⇒ there is nothing lying anywhere any more. The engine clears its own note
    # rather than waiting for the model to remember to (the PC side learned this the same way).
    if all(v != "removed" for v in now["outfit"].values()):
        now["removed_at"] = ""
    return now

# ─── ระดับของจุดสูงสุด (เจ้านายสั่ง 2026-08-15, voxtimbre) ────────────────────────────────────
# เจ้านาย: "อยากเพิ่มสถานะ Ahegao และอื่นๆ เข้าไป"
#
# NPC_PEAK has been ONE flat cue since it was written: every character, in every state, at every
# point in a campaign, receives the identical sentence. The thing that differs between a first time
# and a four-hundredth is not the event, it is how much of the person is still holding — and the
# engine already tracks exactly that, on four axes, and had never once read them here.
#
# 🔑 ANY-OF, NOT ALL-OF — and this is the one design decision in the block that was MEASURED rather
# than reasoned. STATUS_COMBOS rows are conjunctions, and a conjunction here would have been dead on
# arrival: swept all 920 relationship rows on disk (16 live + 904 in snapshots) and `mindbreak` has
# NEVER EXCEEDED 1 while `corruption` has never exceeded 9 — every band name on both axes has fired
# zero times in the history of every campaign.
# 🔄 วัดใหม่ 2026-09-26: `corruption` ถึง 42 แล้ว (แถบล่างสองแถบจุดติด · สองแถบบนยังไม่เคย) ⇒
#    ข้อสรุป ANY-OF ยังถูกและยิ่งถูกกว่าเดิม แต่ตัวเลขในประโยคข้างบนอย่าเอาไปใช้ซ้ำ —
#    `tests/corruption_lane_measure.py` คือที่ที่อ่านค่าปัจจุบันได้ Gating ahegao on `mindbreak >= 55` (the first draft)
# would have reproduced the `liking` failure exactly: a rule no save can satisfy is not a strict
# rule, it is a disabled one, and it fails SILENTLY because a cue that never fires produces no wrong
# output. The three axes are alternative EVIDENCE of one thing — how far past herself she is — so
# any one of them is enough, and the layer works today on the axes that actually move.
#
# Every floor sits on a band edge the engine already acts on: shame 80 is SHAME_BREAKS_AT, shame 35
# is `embarrassed`, submission 45/25 are `pliant`/`bending` (the only two submission names that have
# ever fired), mindbreak 30/10 are `fraying`/`strained`.
NPC_PEAK_RUNGS = (
    ("ahegao",      {"mindbreak": 30, "shame": 80, "submission": 45}),
    ("peak-undone", {"mindbreak": 10, "shame": 35, "submission": 25}),
)
NPC_PEAK_NOTE = {
    "peak-held":   "She keeps her face and her voice through it — what gives it away is the body, "
                   "not the expression. Composed is not the same as unmoved.",
    "peak-undone": "Her composure does not survive it: face, breath and voice all go at once, and "
                   "she cannot gather any of them back while it lasts.",
    # เจ้านายขอมาตรงตัว และคำนี้เป็นคำที่โมเดลรู้จักอยู่แล้วจากคลังของมัน — ไม่ต้องนิยามใหม่
    # ทั้งหมด แต่ต้องบอก *ขอบเขต* เพราะมันเป็นภาพที่เขียนเลยเถิดได้ง่ายที่สุดในทั้งเลเยอร์
    "ahegao":      "The expression itself goes: eyes unfocused or rolled up, mouth open and not "
                   "closed again, tongue loose, nothing about the face under her control at all — "
                   "the hentai/doujin register by name. Write the FACE as the scene's subject "
                   "here, which is the one thing the other two rungs never do.",
    "blanked":     "She has not come back yet: present, breathing, and not assembling a thought — "
                   "answers arrive late or not at all, and her body is doing the settling without "
                   "her. This is the minutes AFTER, not a second peak.",
    "faked":       "She is PERFORMING this, not having it — the sounds and the shape of it are "
                   "produced on purpose, and her body is not where they say it is. Write the "
                   "performance and what does not match underneath it (timing that is a beat too "
                   "early, a breath that never went); never write it as a real climax, and never "
                   "state outright that it was faked — that is hers to reveal or keep.",
    "overstim":    "Her body is still down from the last one and is being worked anyway — past "
                   "where it can answer cleanly, so what comes out is closer to overload than to "
                   "pleasure: flinching toward and away from the same touch, sound with no shape "
                   "to it. Do NOT write this as another climax; the previous one has not finished "
                   "leaving. Consent still governs whether any of it happens (cns decides), and "
                   "nothing here decides anything for the PC.",
}

# ── overstimulated · ถูกทำจนเลยขีด (เจ้านายสั่งเอา ทั้งที่ผมแจ้งความเสี่ยงแล้ว 2026-08-15) ────
# ⚠️ THIS ONE REOPENS SOMETHING THAT WAS CLOSED ON PURPOSE, so what it may and may not do is
# narrower than the rest of the block. The 2026-08-08 fix (peakloop) exists because the Auditor sent
# ถึงจุดสูงสุด on SEVEN of the fourteen turns after one peak, each firing a cue that is MANDATORY by
# construction, and the narration dutifully replayed the same beat seven times. That was never a
# body doing something remarkable — it was a REPORT repeating while the scene settled.
#
# 🔑 The separation this uses is not "how strong" but "is anything still being DONE to her". The
# measured failure was a scene winding DOWN: the label kept arriving while the acts had stopped.
# Being driven past the limit is the opposite shape — the acts are still landing. `acted` is that
# question, and it is already computed one frame up (`_partners` = who this turn was physically
# with), so this reads a fact the engine had rather than inventing a new one.
#
# ⛔ AND IT DOES NOT RESTAGE THE PEAK. No meter reset, no `peak_at_min` restamp, no NPC_PEAK. It is
# its own quieter cue about a body that is already past it and still being worked, which is the
# state เจ้านาย asked for — while the beat that caused the seven-fold repetition stays suppressed
# exactly as it has been. Capped at once per refractory window on top of that, so even a scene that
# holds acts open for twenty turns cannot turn this into the loop it replaced.
def overstim_due(now: dict, label: str, now_min: int, cfg: dict, acted: bool) -> bool:
    """Is this a body being pushed past its limit, rather than a report repeating itself?

    Reads the CAST's window (npc_refractory_min) at both of its questions, because both are about a
    character's body and neither was ever about the PC's. Before 2026-08-16 they silently used the
    PC's 60, which is what made this cue the answer to eleven turns the Auditor had reported as
    genuine peaks — the window it defers to was simply too long for the scenes it sits in."""
    _win = H.npc_refractory_min(cfg)
    if not acted or not H.peak_refused(now, label, now_min, cfg, _win):
        return False
    prev = (now or {}).get("over_at_min")
    if prev is None:
        return True
    ln = (now or {}).get("refractory_len_min")
    if ln is None:
        ln = _win
    return int(ln) > 0 and (now_min - int(prev)) >= int(ln)

# ── faked · แสดงว่าถึง ทั้งที่ไม่ถึง (เจ้านายสั่งเอา 2026-08-15) ─────────────────────────────
# 🔑 THE ONE THING IN THIS BLOCK THE MODEL CANNOT KNOW AND THE ENGINE CAN. Everything else here
# reads state the Narrator is also shown; this reads a CONTRADICTION between two sources — the
# Auditor reporting a climax, and the meter that has been walking her body all scene saying she was
# not within thirty points of one. The model cannot see that gap because it never sees the number.
#
# ⚠️ WHY IT NEEDS A MOTIVE AND NOT JUST THE GAP. A low meter under a peak label is ALSO what a
# sloppy report looks like, and those two readings are indistinguishable from the mismatch alone.
# Calling every mismatch a performance would quietly overwrite real peaks with fake ones in exactly
# the scenes the Auditor is weakest at — so the gap alone is not enough. She must also have a REASON
# to perform: a will already bending to the PC's, or a compliance the engine has itself priced as
# costly. With no reason on file the mismatch is treated as a report to be trusted, which is what
# the engine did before this existed and is the safe direction to be wrong in.
#
# 🩸🔑🔑 AND THE GAP HAS A SECOND INNOCENT EXPLANATION, which only became reachable on 2026-08-16
# when the cast's refractory window was cut to ~2 turns (npcrefract). A meter can also sit under
# `warm` because THE ENGINE ITSELF PUT IT THERE: every peak resets it to AR_AFTER_PEAK=5, and with
# `warm`=55 and an ordinary ขึ้น worth 18 it takes THREE full turns to climb back over the line.
# A second genuine peak two turns into the same scene therefore arrives with ar_before=41 — below
# warm, on a character whose submission is high precisely because the scene has been going well —
# and every one of them would have been rewritten as a performance she was putting on.
#
# That is the plotclock shape exactly: two rules, each correct where it was written, fatal together.
# The fix is to notice that `ar_before` stops being "the body's own account" the moment the engine
# has overwritten it — a low meter is only evidence of absence if nothing else explains it, and a
# peak this engine recorded minutes ago explains it completely. Three windows of grace: long enough
# to cover the climb back over warm, short enough that a scene which genuinely went cold still
# reaches the test it was built for.
FAKE_SUBMIT_AT     = 25      # `bending` — the lowest submission band that has ever fired in play
FAKE_PEAK_GRACE_X  = 3       # …times the refractory window, measured from the last recorded peak
def peak_faked(rel: dict, ar_before: int, dial: dict,
               now: dict = None, now_min: int = None, cfg: dict = None) -> bool:
    """Was that climax performed rather than had?

    `ar_before` is the meter as it stood BEFORE this turn's label was applied — the body's own
    account of the scene, unedited by the report being tested against it.

    `now`/`now_min`/`cfg` are optional and only ever ADD an acquittal: pass them and a body the
    engine reset itself, recently, is no longer accused on the strength of that reset. Omit them
    and this answers exactly what it answered before."""
    rel = rel or {}
    if int(ar_before or 0) >= int((dial or {}).get("warm", H.AR_WARM)):
        return False                        # her body was plainly there; nothing to explain
    # …and neither is there anything to explain when the engine is the reason the number is low.
    if now and now_min is not None and (now or {}).get("peak_at_min") is not None:
        _grace = H.npc_refractory_min(cfg or {}) * FAKE_PEAK_GRACE_X
        try:    _since = int(now_min) - int(now["peak_at_min"])
        except (TypeError, ValueError): _since = None
        if _since is not None and 0 <= _since < _grace:
            return False
    try:    sub = int(rel.get("submission", 0) or 0)
    except (TypeError, ValueError): sub = 0
    return sub >= FAKE_SUBMIT_AT or H.compliance_of(rel) in H.COMPLY_COSTLY

def peak_rung(rel: dict) -> str:
    """Which rung of the peak this character is on. Always returns a name — `peak-held` is the
    floor, not an absence, because a climax always happened and the rung only says how it landed.

    Reads `rel` (Relationships.json), not the body profile: how far past herself she is belongs to
    the bond, while the meter that decides THAT there was a peak belongs to the body."""
    rel = rel or {}
    def _v(f):
        try:    return int(rel.get(f, 0) or 0)
        except (TypeError, ValueError): return 0
    for name, anyof in NPC_PEAK_RUNGS:
        if any(_v(f) >= n for f, n in anyof.items()):
            return name
    return "peak-held"

def peak_blanked(rel: dict) -> bool:
    """Do the turns just after a peak read as vacant, for THIS character?

    Only for someone the top rung applied to. An ordinary peak is followed by an ordinary few
    minutes, and `stirring` (added 2026-08-07 for exactly those turns) already says everything true
    about them — a second cue there would be the stacking 48_voice.txt forbids."""
    return peak_rung(rel) == "ahegao"

def _npc_rel(db: Path, npc_id: str) -> dict:
    """This character's bond row, or {} — read lazily and only where a rung is actually being
    decided, so an ordinary turn pays no extra file read for a peak that is not happening."""
    if db is None or not npc_id:
        return {}
    r = H.load_json(db / "NPCs" / H._safe_name(npc_id) / "Relationships.json")
    return r if isinstance(r, dict) else {}
