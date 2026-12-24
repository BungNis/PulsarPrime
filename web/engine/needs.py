"""Status effects, needs, vitals

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
from web.engine.clock import COLLAPSE_HOURS
from web.engine.clock import absolute_minutes
from web.engine.clock import clock_advance
from web.engine.clock import time_label_min
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
# ─── PC status effects (hybrid state layer) ──────────────────────────────────
# Numbers (hp/st/mn) stay the engine's hidden hard resource — thresholds, death, mechanics.
# STATES are what the story reads: structured lasting conditions ("bleeding แขนซ้าย/severe")
# the Auditor adds/removes via status_updates and the Narrator sees in the MOST [P:fx:] field.
# The engine — not the model's memory — runs their lifecycle: bleeding/poison drain hp each
# turn until treated, light wounds self-heal by the in-game calendar. This closes the classic
# "forgotten wound / eternal bleeding" failure of free-text states.
STATUS_TYPES     = ("aroused", "spent", "sore", "marked", "bound", "drugged", "shaken",
                    "bleeding", "fracture", "burn", "poison", "sickness",
                    "exhaustion", "stun", "impaired", "other")
STATUS_SEVERITY  = ("light", "moderate", "severe")
# Per-turn toll while active: (which meter it grinds, how hard each severity bites). Wounds bleed
# hp; a fever or deep fatigue doesn't wound — it grinds the body's RESERVES (stamina) down every
# turn until treated/rested, so a sick PC genuinely can't keep exerting. (mental_state has no
# draining type yet — add a ("mental_state", …) entry here when one earns it; note it lives in
# 02_Mental.json, not Physical, so tick_statuses would need to load that file too.)
STATUS_DRAIN     = {"bleeding":   ("hp",      {"light": 1, "moderate": 3, "severe": 6}),
                    "poison":     ("hp",      {"light": 1, "moderate": 2, "severe": 4}),
                    "sickness":   ("stamina", {"light": 1, "moderate": 2, "severe": 4}),
                    "exhaustion": ("stamina", {"light": 1, "moderate": 3, "severe": 5}),
                    # จุด ข (2026-07-29): the first conditions that grind the MIND. The comment
                    # right above predicted this and warned that mental_state lives in a different
                    # file — tick_statuses now loads it, so the prediction is paid off rather than
                    # worked around.
                    "spent":      ("stamina",      {"light": 1, "moderate": 2, "severe": 3}),
                    "drugged":    ("mental_state", {"light": 1, "moderate": 2, "severe": 4}),
                    "shaken":     ("mental_state", {"light": 1, "moderate": 2, "severe": 3})}
STATUS_HEAL_DAYS = {"light": 2, "moderate": 6}          # in-game days to self-heal; severe needs treatment
# จุด ก (2026-07-29) — the day-grained clock above is right for a broken bone and useless for the
# conditions this layer adds, which resolve in HOURS. Types listed here heal on in-game MINUTES
# instead; everything else keeps the day clock byte-for-byte unchanged. The game clock has run in
# minutes since 2026-07-25, so this needed no new plumbing, only somewhere to read it.
STATUS_HEAL_MIN = {
    "aroused": {"light":  30, "moderate":   90, "severe":  180},
    "spent":   {"light":  45, "moderate":  120, "severe":  240},
    "sore":    {"light": 240, "moderate":  720, "severe": 1440},
    "drugged": {"light": 120, "moderate":  360, "severe":  720},
    "marked":  {"light": 720, "moderate": 2880, "severe": 7200},
    "shaken":  {"light": 180, "moderate":  600, "severe": 1440},
}
# Conditions no amount of waiting resolves — someone has to act. `bound` joins `impaired` here:
# a tied character does not come untied because six in-game hours went by.
STATUS_NO_SELF_HEAL = ("impaired", "bound")

MARKET_NOTES_CAP = 600   # chars — market_notes is a bounded register (newest whole notes kept)

# hp thresholds — the layer that makes the meter's bottom end MEAN something (2026-07-22).
# Before this, hp drained correctly all the way to 0 and nothing happened: the PC kept walking,
# talking, climbing at 0 hp (seen live on the test copy). Now the number crossing a line surfaces
# as story facts the Narrator must honor: worn down → on the edge → out cold. Collapse is a
# knockout, never death (เจ้านายเคาะ 2026-07-22): the blackout costs time/position/possessions,
# the story continues.
HP_WEAK = 30            # ≤ → badly worn down; actions still happen but visibly cost
HP_CRIT = 10            # ≤ → edge of collapse; survival-level effort only
HP_WAKE = 15            # hp floor restored on waking — the body rested, the wounds did not
UNCON_ID = "unconscious"

# 💥💥 เพดานกองสถานะ — เคยเขียนเป็น `if len(eff) >= 12: break` **ในลูปของคำขอเดียว** ⇒ มันกันได้
# เฉพาะเทิร์นที่โมเดลส่งมาทีเดียวหลายใบ ส่วนทางที่เกิดจริง (เติมทีละใบ เทิร์นละใบ) ไม่เคยแตะมันเลย
# — เทสยิง 20 คำขอติดกันได้ 20 ใบครบ. นี่คือ *"ช่องที่โตไม่หยุดในลู่ที่จ่ายเต็มราคา"* ที่ `ค้าง_2`
# เปิดข้อไว้ และมันเป็นบั๊กจริง ไม่ใช่ความกังวลล่วงหน้า
# 🔑 ย้ายมาเช็ค **ก่อนต่อใบใหม่** ⇒ เพดานผูกกับ *ความยาวของกอง* ไม่ใช่กับรูปของคำขอ
# ⚠️ การ *ยกระดับใบเดิม* ไม่โดนเพดาน เพราะมันไม่ทำให้กองโตขึ้นสักใบ — เลือดที่หนักขึ้นต้องรายงานได้
#    เสมอแม้กองจะเต็ม · วัดของจริงแล้วทั้งเครื่องมีมากสุด 2 ใบต่อการ์ด ⇒ 12 ยังห่างมาก
STATUS_FX_MAX = 12

# ════════════════════════════════════════════════════════════════════════════
#  §18 · STATUS EFFECTS · HP · INVENTORY · CURRENCY
#       สถานะติดตัว · เลือด/บาดเจ็บ · กระเป๋าของ · เงิน
# ════════════════════════════════════════════════════════════════════════════
def _fx_entries(phys: dict) -> list:
    """Normalized status list: structured dicts pass through; legacy plain strings become type:other."""
    out = []
    for e in phys.get("status_effects", []) or []:
        if isinstance(e, dict) and e.get("type"):
            out.append(e)
        elif isinstance(e, str) and e.strip():
            out.append({"id": H._safe_name(e)[:24], "type": "other", "part": "", "severity": "moderate",
                        "note": e.strip()})
    return out

def _fx_str(phys: dict) -> str:
    """Compact tracker form: 'bleeding:แขนซ้าย/severe|fracture:ข้อเท้าขวา/moderate' (or 'none')."""
    parts = []
    for e in _fx_entries(phys):
        seg = e["type"] + (f":{e['part']}" if e.get("part") else "") + f"/{e.get('severity','moderate')}"
        parts.append(seg)
    return "|".join(parts) or "none"

def _apply_status_updates(su: dict, db: Path, turn: int, game_day: int, now_min: int = None) -> dict:
    """Apply the Auditor's status_updates {add:[{type,part,severity,note}], remove:[id|type|part]}.
    Dedup key = (type, part): re-adding an active condition UPDATES its severity/note instead of
    stacking a duplicate (its since_* stamps are kept, so healing clocks don't reset). Remove matches
    id, type, or part — fiction-driven only (the Auditor removes when the story treats the wound)."""
    if not isinstance(su, dict) or not (su.get("add") or su.get("remove")):
        return {"added": [], "removed": []}
    pp = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    eff = _fx_entries(phys)
    added, removed = [], []
    # REMOVE FIRST, then add. Models express a downgrade as the pair remove["fracture:แขนขวา/severe"]
    # + add[{...severity:moderate}] (observed live, DeepSeek 2026-07-22): with add-first the add merged
    # into the old entry and the remove then deleted it — the condition vanished instead of easing.
    # Remove-then-add gives natural replace semantics, and the re-added entry gets fresh since_* stamps
    # (the healing clock restarts at the treatment, which is the honest reading).
    for r in (su.get("remove") or []):
        key = str(r or "").strip()
        if not key:
            continue
        # Models echo the tracker's own display form back ("bleeding:แขนซ้าย/severe" — observed live
        # with DeepSeek on 2026-07-22), so accept it alongside plain id / type / part keys:
        # strip the "/severity" suffix, then split an optional "type:part" pair and match on both.
        base = key.split("/", 1)[0].strip()
        ktype, _, kpart = base.partition(":")
        ktype, kpart = ktype.strip().lower(), kpart.strip()
        hit = [e for e in eff
               if key in (e.get("id"), e.get("type"))
               or (e.get("part") and key == e.get("part"))
               or (e.get("type") == ktype and (not kpart or e.get("part", "") == kpart))]
        for e in hit:
            eff.remove(e); removed.append(e.get("id"))
    for a in (su.get("add") or []):
        if not isinstance(a, dict):
            continue
        typ = str(a.get("type", "") or "").strip().lower()
        if typ not in STATUS_TYPES:
            typ = "other"
        part = str(a.get("part", "") or "").strip()[:40]
        sev  = str(a.get("severity", "") or "").strip().lower()
        if sev not in STATUS_SEVERITY:
            sev = "moderate"
        note = str(a.get("note", "") or "").strip()[:120]
        cur = next((e for e in eff if e.get("type") == typ and e.get("part", "") == part), None)
        if cur:                                       # escalate/de-escalate in place, keep the clocks
            cur["severity"] = sev
            if note: cur["note"] = note
        elif len(eff) < STATUS_FX_MAX:
            eff.append({"id": f"{typ}-{H._safe_name(part) or 'gen'}-{turn}", "type": typ, "part": part,
                        "severity": sev, "note": note, "since_turn": turn, "since_day": game_day,
                        # minute stamp for the hours-scale conditions (จุด ก); harmless for the rest
                        "since_min": int(game_day * 1440 if now_min is None else now_min)})
            added.append(eff[-1]["id"])
    phys["status_effects"] = eff
    H.save_json(pp, phys)
    return {"added": added, "removed": removed}

def tick_statuses(db: Path, index: dict) -> list:
    """Engine-run lifecycle, once per committed turn: bleeding/poison drain hp (the model must NOT
    also drain — one authority), light/moderate conditions self-heal once the in-game calendar has
    moved far enough. Returns short backstage cues for directors_briefing.signals so the Narrator
    surfaces what the body feels without being reminded by the player."""
    pp = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    eff = _fx_entries(phys)
    if not eff:
        return []
    game_day = H.clock_day(index)
    now_min  = game_day * 1440 + H.clock_minutes(index)
    cues, keep, drains = [], [], {}                   # drains: meter -> total bite this turn
    for e in eff:
        typ, sev = e.get("type"), e.get("severity", "moderate")
        healed = False
        if typ not in STATUS_NO_SELF_HEAL:
            if typ in STATUS_HEAL_MIN:                # hours-scale condition → minute clock (จุด ก)
                after = STATUS_HEAL_MIN[typ].get(sev)
                # since_min is stamped at add-time; a condition carried over from before this
                # existed only knows its day, which is the right floor to fall back to.
                start = e.get("since_min")
                if start is None:
                    start = int(e.get("since_day", game_day)) * 1440
                healed = after is not None and now_min >= int(start) + after
            else:
                after  = STATUS_HEAL_DAYS.get(sev)
                healed = after is not None and game_day >= int(e.get("since_day", game_day)) + after
        if healed:
            cues.append(f"STATUS_HEALED[{typ}:{e.get('part','')}] — this condition has healed naturally; "
                        "reflect the recovery, do not re-injure")
            continue                                  # healed → dropped
        stat, rates = STATUS_DRAIN.get(typ) or ("", {})
        d = rates.get(sev, 0)
        if d:
            drains[stat] = drains.get(stat, 0) + d
            cues.append(f"STATUS_ACTIVE[{typ}:{e.get('part','')}/{sev}] — untreated and taking its toll; "
                        "let the body show it (weakness, pain, blood) without deciding the PC's actions")
        keep.append(e)
    # hp and stamina live in 01_Physical.json; mental_state does not — hence จุด ข.
    mp, ment, m_dirty = db / "PC" / "02_Mental.json", None, False
    for stat, amt in drains.items():
        if stat == "mental_state":
            if ment is None:
                ment = H.load_json(mp)
            ment["mental_state"] = clamp(int(ment.get("mental_state", 100)) - amt)
            m_dirty = True
        else:
            phys[stat] = clamp(int(phys.get(stat, 100)) - amt)
    if m_dirty:
        H.save_json(mp, ment)
    if len(keep) != len(eff) or any(s != "mental_state" for s in drains):
        phys["status_effects"] = keep
        H.save_json(pp, phys)
    return cues

# ── The way back up (2026-08-03) ─────────────────────────────────────────────────────────────
# Every meter above had two ways DOWN — the Auditor's stat_changes and a condition grinding it each
# turn — and no way up at all. Nothing in the engine ever returned a point of hp, stamina or
# mental_state; the only rise anywhere was the +1 inside _apply_experience, which is gated behind
# the mature layer, so a campaign without it could never recover a single point of composure.
# Measured on the real saves 2026-08-03: `ไปเรื่อยๆ` sat at stamina 0 for 54 consecutive turns
# (36 turns of the fiction describing sleep or rest in between), and `ไปเรื่อย` — mature switched
# OFF — reached stamina 5 / mental 15 in 39 turns. Across 98 stat_changes the model sent `st` down
# 46 times and up ONCE, which is not the model failing: Prompts/Auditor/Core/45_status.txt tells it
# in so many words that "natural healing … is the engine's (by in-game days)". The engine was
# clearing the CONDITION on that calendar and never giving back the points the condition had taken,
# so the promise was half-kept and nobody was doing the other half.
#
# So the engine owns the rate, exactly as it owns the game clock and the arousal decay: the model
# is never asked how fast a body recovers, because a value the model estimates is a value that
# drifts. Rest is not modeled as an ACTION — it is modeled as elapsed time without something
# actively grinding you, which is why sleep needs no special case: eight in-game hours is eight
# hours whether the PC spent it asleep, walking, or arguing.
# Rates measured against the real saves rather than guessed. Attrition on `ไปเรื่อยๆ` T94-193 came to
# 70 points of stamina across 149 in-game hours — about 0.47/hour — so anything at or below that can
# never catch up. The ceiling was the surprise: replaying the real 99-turn timeline (elapsed clock,
# active conditions and the Auditor's own deltas, all from the log) through these rules showed 4/hour
# and 8/hour land almost identically — stamina pinned at 100 for 9% of turns vs 11%, floor-bound for
# 22 vs 21 — because the guard below is what actually shapes the curve: attrition arrives in bursts,
# and a meter under active drain does not refill during the burst. So the rate sets how fast rest
# WORKS, not whether the meter means anything.
#   Confirmed live 2026-08-03 (11 turns, DeepSeek, fixture): stamina 10 → 100 across one night's
#   sleep (24 in-game hours), mental_state 10 → 35 → 40, matching the arithmetic exactly.
# ═══════════════════════════════════════════════════════════════════════════════════════════
#  ค่าสถานะมนุษย์ · P4 — เจ้านายเคาะ ⑧⑩⑪ 2026-08-22
#  เจ้านาย: *"เรายังขาดค่าสำคัญไปคือค่า หิว กระหาย ปวดฉี่ ปวดอึ ความเหนื่อย ความเจ็บ อารมณ์
#            สถานะร่างกาย จิตวิทยา"*
# ═══════════════════════════════════════════════════════════════════════════════════════════
# 🔑 หกจากเก้าตัวไม่ต้องขอฟิลด์ใหม่จากเอไอเลย. ความเหนื่อยมี stamina อยู่แล้ว · ความเจ็บคำนวณจาก
# บาดแผล+hp · ปวดเบา/ปวดหนักคำนวณจากชุ่มคอ/อิ่มโดยตรง · การใช้แรงอ่านจาก stat_changes.st ที่โมเดล
# ส่งอยู่แล้ว. ที่ขอเพิ่มมีช่องเดียวคือ body_needs — ป้ายปิด ไม่ใช่ตัวเลข.
#
# 🔑 และนี่คือเหตุผลเดียวที่ลงได้ทั้ง PC และ NPC: **ทุกช่องเงียบตอนค่าปกติ** เทิร์นธรรมดาจ่าย 0
# ตัวอักษร. ค่าที่ไม่มีอะไรจะพูดไม่ควรพิมพ์คำออกมา — บทเรียนเดียวกับ liking ที่ช่วงกลางเงียบ.

# อัตราต่อชั่วโมงในเกม. ถังสำรองนับลง (ค่าติดลบ) — ถังแรงดันคิดจากอีกสองตัว ดู _need_pressure_rate.
NEED_DRAIN_PER_HOUR = {"satiety": -4, "hydration": -6}
# *"กินน้ำเยอะขึ้นเร็ว กินน้ำน้อยขึ้นช้า · กินเยอะปวด กินน้อยไม่ค่อยปวด"* → เลขคณิตบนค่าที่เครื่อง
# ถืออยู่แล้ว. ไม่มีฟิลด์ใหม่ ไม่มีการถามโมเดลสักคำ.
NEED_PRESSURE_FROM = {"bladder": ("hydration", ((80, 16), (40, 10), (0, 4))),
                      "bowel":   ("satiety",   ((80, 6),  (40, 3),  (0, 1)))}

def _need_pressure_rate(meter: str, store: dict) -> int:
    """ปวดเบา/ปวดหนัก ขึ้นเร็วแค่ไหนต่อชั่วโมง — เป็นฟังก์ชันของถังสำรองอีกใบ ไม่ใช่ค่าที่เก็บไว้."""
    src, table = NEED_PRESSURE_FROM[meter]
    try:    v = int(store.get(src, H.NEED_INIT.get(src, 100)) or 0)
    except (TypeError, ValueError): v = H.NEED_INIT.get(src, 100)
    for floor, rate in table:
        if v >= floor:
            return rate
    return table[-1][1]

# ── §7 แถบคำ · โค้ด EN เข้าพรอมต์ · คำไทยขึ้นจอผ่าน i18n ──────────────────────────────────────
# ⚠️ สองกลุ่มวิ่งคนละทาง: satiety/hydration สูง=ดี · bladder/bowel สูง=แย่. ตารางเรียงจากมากไปน้อย
# เสมอ และช่วงที่ "ปกติ" คืนค่า "" — เงียบ ไม่ใช่คำว่าปกติ.
NEED_BANDS = {
    # 🩸 `stuffed` (91-100 "อิ่มแปล้") ถูกตัดออกตอนลงมือ แม้แผนจะเขียนไว้ — เพราะ **ค่าเริ่มต้นของ
    # มิเตอร์นี้คือ 100**. คำนั้นจึงไม่ได้แปลว่า "เพิ่งกินมาอิ่มมาก" แต่แปลว่า "ยังไม่มีใครหิว" และ
    # มันจะถูกพิมพ์ทุกเทิร์นของทุกแคมเปญตั้งแต่เทิร์นแรกไปตลอดกาล. §7 ของแผนเองเขียนกฎข้อนี้ไว้ว่า
    # *"ช่วงปกติต้องเงียบเสมอ — คำที่พิมพ์ทุกเทิร์นโดยไม่มีข้อมูลคือค่าใช้จ่ายเปล่า"* ⇒ ช่วงบนเงียบ
    # ทั้งหมด และคำแรกที่โผล่คือ `peckish` ซึ่งแปลว่ามีอะไรเกิดขึ้นจริง.
    "satiety":   ((61, "",           ""),
                  (41, "peckish",   "เริ่มหิว"), (21, "hungry",     "หิว"),
                  (6,  "ravenous",  "หิวจัด"),  (0,  "starving",   "อดอยาก")),
    "hydration": ((71, "",          ""),        (46, "dry",        "คอแห้ง"),
                  (26, "thirsty",   "กระหาย"),  (11, "parched",    "กระหายจัด"),
                  (0,  "dehydrated", "ขาดน้ำ")),
    "bladder":   ((95, "bursting",       "กลั้นไม่อยู่แล้ว"), (85, "urgent_light",   "แทบกลั้นไม่อยู่"),
                  (70, "pressing_light", "ปวดเบามาก"),      (50, "needs_light",    "ปวดเบา"),
                  (0,  "",               "")),
    "bowel":     ((95, "cramping",       "ปวดบิด"),         (85, "urgent_heavy",   "แทบกลั้นไม่ไหว"),
                  (70, "pressing_heavy", "ปวดหนักมาก"),     (50, "needs_heavy",    "ปวดหนัก"),
                  (0,  "",               "")),
}
# มิเตอร์ที่มีอยู่แล้วแต่ยังส่งเป็นเลขดิบให้เอไอมาตลอด. 🩸 ตัวที่มีกลไกครบคือตัวที่ไม่เคยขยับ:
# hp มี cue สามระดับแต่ = 100 ใน 17/18 แคมเปญ ขณะที่ stamina/mental_state ที่ลงถึง 0 จริงไม่มี cue
# เลยสักตัว — `ไปไหนดี` เล่น 207 เทิร์นโดย mn = 0 และไม่มีอะไรบอกผู้เล่าเลยสักคำ.
VITAL_BANDS = {
    "stamina":      ((81, "", ""), (61, "winded",   "เริ่มล้า"),  (41, "weary",    "เหนื่อย"),
                     (21, "flagging", "อ่อนแรง"),   (6,  "drained",  "หมดแรง"),
                     (0,  "collapsing", "แทบทรุด")),
    "mental_state": ((81, "", ""), (61, "unsettled", "เริ่มไม่นิ่ง"), (41, "rattled", "ใจสั่น"),
                     (21, "brittle",  "ใจเปราะ"),   (6,  "reeling",  "ใจแทบแตก"),
                     (0,  "unmoored", "ใจแตกสลาย")),
    "pain":         ((80, "agony",   "เจ็บทรมาน"), (55, "in_pain", "เจ็บมาก"),
                     (30, "hurting", "เจ็บ"),      (10, "twinge",  "เจ็บระบม"), (0, "", "")),
}

# 🔒 ลงทะเบียนเข้ายามชื่อชน. `ยอมเพราะกลัว` เคยเป็นทั้งชื่อคอมโบและ COMPLY_FEAR พร้อมกัน แล้วรอด
# มาหนึ่งวันเต็มโดยเทสเขียวทุกตัว — เพราะอาการของมันคือ "บาร์มีคำเดียวกันสองครั้ง" ซึ่งมองไม่เห็น
# ตอนเล่น. แถบไม่มีชื่อฟิลด์ติดไปด้วย ชื่อจึงต้อง unique ข้ามทุกแกน และ _assert_status_names_free()
# ที่ท้ายไฟล์จะตรวจให้ตั้งแต่ตอน import แทนที่จะรอให้ใครสังเกตเอง.
for _tbl, _where in ((NEED_BANDS, "NEED_BANDS"), (VITAL_BANDS, "VITAL_BANDS")):
    for _axis, _rows in _tbl.items():
        for _floor, _code, _th in _rows:
            if _code:
                assert _code not in H.STATUS_ALL_NAMES, \
                    f"ชื่อสถานะซ้ำ: {_code!r} ({_where}.{_axis} ชนกับ {H.STATUS_ALL_NAMES.get(_code)})"
                H.STATUS_ALL_NAMES[_code] = f"{_where}.{_axis}"

def need_label(meter: str, value, thai: bool = False) -> str:
    """คำของมิเตอร์ที่ค่านี้ — "" เมื่ออยู่ในช่วงปกติ (เงียบ ไม่ใช่คำว่าปกติ)."""
    table = NEED_BANDS.get(meter) or VITAL_BANDS.get(meter)
    if not table:
        return ""
    try:    v = int(value)
    except (TypeError, ValueError): return ""
    for floor, code, th in table:
        if v >= floor:
            return (th if thai else code)
    return ""

# ── §6.6 ความเจ็บ: คำนวณสด ห้ามเก็บ ────────────────────────────────────────────────────────────
PAIN_BY_SEVERITY = {"severe": 60, "moderate": 30, "light": 12}

# 🩸🩸 2026-08-24 · น้ำหนักต่อ *ชนิด*. เดิมสูตรบวก status_effects ทุกใบเท่ากันโดยไม่ดูว่ามันคืออะไร —
# และ `STATUS_TYPES` มี 16 ชนิดที่ครึ่งหนึ่งไม่ใช่บาดแผลเลย. ผลคือฉากผู้ใหญ่ที่จบสวย ๆ ทำให้
# ตัวละคร "เจ็บทรมาน" เพราะเครื่อง *เอง* เป็นคนติดใบให้ตอนจบฉาก: `spent` (§ถึงจุดสูงสุด) +30 และ
# `shaken` (§เกินระดับที่รับไหว) +30 ⇒ 60 = "เจ็บมาก" ทั้งที่ hp เต็ม 100 ไม่มีแผลสักรอย. วัดของจริง
# แล้วเจอ 6 แคมเปญติดกับดักนี้พร้อมกัน และ **ทั้ง 6 ใบ hp=100 · ไม่มีใบไหนมีชนิดบาดแผลจริงเลย**.
#
# 🔑 นี่ไม่ใช่ "สูตรคำนวณผิด" แต่คือ *ถามผิดคำถาม*: `STATUS_DRAIN` ข้างบนแยกมาตั้งนานแล้วว่าใครกัด hp
# ใครกัด stamina ใครกัด mental_state — ความเจ็บเป็นแกนที่ห้าที่ลืมถามคำถามเดียวกัน. ตารางนี้คือ
# คำถามนั้น: *ชนิดนี้ทำให้ "เจ็บ" จริงไหม และแค่ไหน*.
#
# ชนิดที่ไม่อยู่ในตาราง = 0 โดยตั้งใจ (aroused/spent/shaken/bound/drugged/impaired/exhaustion) —
# มันมีลู่ของตัวเองอยู่แล้ว (`STATUS_DRAIN` กัด stamina/mental_state และ vox modifiers) การให้มัน
# พูดผ่านช่องความเจ็บอีกช่องคือเลขชุดที่สองของเรื่องเดียวกัน ซึ่งคือรอยที่ whenbar เพิ่งสอนไป.
PAIN_WEIGHT = {
    "bleeding": 1.0, "fracture": 1.0, "burn": 1.0,      # แผลเปิด/กระดูก/ไฟไหม้ = เจ็บเต็มราคา
    "poison":   1.0, "sickness": 1.0, "stun":  1.0,     # พิษ/ป่วย/โดนน็อค ก็เจ็บตัวจริง
    "sore":     0.4,                                    # ระบม: เจ็บจริงแต่คนละชั้นกับบาดแผล
    "marked":   0.2,                                    # รอยช้ำ/รอยกัด: เห็นชัดกว่าที่รู้สึก
    # `other` = ถังรับทุกอย่างที่ Auditor จัดหมวดไม่ได้ (`_apply_status_updates` เขียน "other" ทับให้
    # เองเมื่อชนิดไม่อยู่ในลิสต์) จึงเป็นช่องที่ *ของไม่ใช่แผล* ไหลเข้ามามากที่สุด — เซฟที่เจอปัญหามี
    # ใบ other ที่เป็นโน้ตฉากผู้ใหญ่ล้วน ๆ. ให้น้ำหนักต่ำพอที่ moderate จะเงียบ (30×0.2=6) แต่ severe
    # ยังกระซิบได้ (60×0.2=12 = "เจ็บระบม") ⇒ ของที่จัดหมวดไม่ได้จะดังได้ก็ต่อเมื่อมันแรงจริง.
    "other":    0.2,
}
# 🔒 คีย์ที่พิมพ์ผิดในตารางนี้จะ *เงียบ* — ชนิดนั้นได้ 0 แล้วไม่มีใครรู้ ซึ่งเป็นอาการเดียวกับบั๊กที่
# ตารางนี้เกิดมาเพื่อแก้พอดี. ตรวจตั้งแต่ import แทนที่จะรอให้ใครสังเกตเอง (ท่าเดียวกับ
# _assert_status_names_free ข้างบน).
assert not (set(PAIN_WEIGHT) - set(STATUS_TYPES)), \
    f"PAIN_WEIGHT มีชนิดที่ไม่มีใน STATUS_TYPES: {sorted(set(PAIN_WEIGHT) - set(STATUS_TYPES))}"

def pain_now(phys: dict) -> int:
    """ความเจ็บตอนนี้ จากบาดแผลที่ยังไม่หาย + เลือดที่หายไป. **ไม่เก็บเป็นฟิลด์**.

    🔑 ค่าที่อนุมานได้ ห้ามเก็บเป็นเลขคู่ขนาน — รอยเดียวกับ due_day/story_start_date/อายุใน
    description ที่โปรเจกต์นี้โดนมาแล้วสามรอบ. ตัวป้อนมีอยู่ครบทั้งสองตัว (status_effects กับ hp)
    จึงคำนวณทุกครั้งที่อ่านแทนที่จะเขียนลงดิสก์ให้มันดริฟต์.

    🩸 และมันต้องนับเฉพาะใบที่ *เป็นบาดแผล* — ดู `PAIN_WEIGHT` ข้างบน. "ทุกอย่างที่ติดตัวอยู่ = ความ
    เจ็บ" คือคำถามที่ผิด และมันเดินทางถึงผู้เล่าจริงทุกเทิร์นผ่านแถบ MOST (`|pain:agony`) คู่กับคำสั่ง
    *"let the body show it (weakness, pain, blood)"* ⇒ ผู้เล่าบรรยายทรมานตามอย่างถูกต้อง เพราะเครื่อง
    บอกมันแบบนั้นจริง ๆ. ความผิดอยู่ที่ตัวเลข ไม่ใช่ที่พรอมต์.

    ผลพลอยได้: ประโยคที่โค้ดพูดกับผู้เล่าอยู่แล้ว — *"let the body show it (weakness, pain,
    blood)"* — เพิ่งมีตัวเลขรองรับเป็นครั้งแรก."""
    if not isinstance(phys, dict):
        return 0
    total = 0.0
    for e in (phys.get("status_effects") or []):
        if not isinstance(e, dict):
            continue
        # ชนิดที่หายไป/อ่านไม่ออก อ่านเป็น "other" — ทางเดียวกับที่ _apply_status_updates เขียนลงดิสก์
        w = PAIN_WEIGHT.get(str(e.get("type") or "other").strip().lower(), 0.0)
        if w:
            total += PAIN_BY_SEVERITY.get(str(e.get("severity") or "moderate"), 0) * w
    try:    hp = int(phys.get("hp", 100) or 0)
    except (TypeError, ValueError): hp = 100
    # เลือดที่หายไปยังนับเต็มเหมือนเดิม: hp ที่หายคือความเสียหายที่เกิดกับร่างกายจริงตามนิยาม
    return max(0, min(100, int(total + (100 - hp) * 0.4)))

# ── §6.3 ป้ายปิดจากโมเดล: ช่องเดียวในสคีมา ────────────────────────────────────────────────────
# ตัวเลขทุกตัวเป็นของเครื่อง โมเดลส่งได้แค่ป้าย — หลักการแม่ของนาฬิกาที่พิสูจน์แล้วว่ากันความพัง
# ได้จริง (action_scale 17/17 vs action_minutes 0/22). คำนอกลิสต์ = ทิ้ง.
NEED_ACTS = {
    "ate":   {"full":  {"satiety": +100, "hydration": +5, "bowel": +18},
              "meal":  {"satiety": +55,  "hydration": +3, "bowel": +12},
              "snack": {"satiety": +25,                   "bowel": +5},
              "bite":  {"satiety": +10,                   "bowel": +2}},
    "drank": {"deep":  {"hydration": +60, "bladder": +30},
              "cup":   {"hydration": +30, "bladder": +15},
              "sip":   {"hydration": +12, "bladder": +6}},
}
NEED_RELIEF = {"bladder": {"bladder": 0, "hydration": -4},
               "bowel":   {"bowel": 0,   "hydration": -2}}

def apply_body_needs(store: dict, labels: dict) -> bool:
    """พับป้าย body_needs ลงมิเตอร์. คืน True เมื่อมีอะไรขยับ.

    `relieved` เซ็ตเป็นศูนย์ ไม่ใช่ลบทีละนิด — คนที่เข้าห้องน้ำแล้วโล่ง ไม่ได้โล่งลงครึ่งเดียว."""
    if not isinstance(store, dict) or not isinstance(labels, dict):
        return False
    moved = False
    for field, table in NEED_ACTS.items():
        eff = table.get(str(labels.get(field) or "").strip())
        if not eff:
            continue                                   # คำนอกลิสต์ = ทิ้งเงียบ ๆ
        for meter, delta in eff.items():
            if meter not in H.NEED_METERS:
                continue          # แกนที่ปลดระวางแล้ว: กินข้าวไม่ดันมันอีกต่อไป (ตารางยังเก็บเลขไว้)
            store[meter] = clamp(int(store.get(meter, H.NEED_INIT[meter]) or 0) + delta)
            moved = True
    rel = labels.get("relieved")
    if isinstance(rel, str):
        rel = [rel]                                    # a bare string is one item, not iterable chars
    for which in (rel or []):
        which = str(which).strip()
        eff = NEED_RELIEF.get(which) if which in H.NEED_METERS else None
        if not eff:
            continue          # ทั้งคำนอกลิสต์ และแกนที่ปลดระวาง ถูกทิ้งเงียบ ๆ ทางเดียวกัน
        for meter, val in eff.items():
            if meter == which:
                store[meter] = 0                       # relieved is relieved: empty, not reduced
            else:
                store[meter] = clamp(int(store.get(meter, H.NEED_INIT[meter]) or 0) + val)
            moved = True
    return moved

def spend_effort_on_needs(store: dict, st_drop: int) -> bool:
    """§6.4 ใช้กำลังกาย: stat_changes.st ติดลบ N แต้ม ⇒ อิ่ม −N×0.5 · ชุ่มคอ −N×0.8.

    เสียเหงื่อมากกว่าเสียแรง. โมเดลส่ง `st` อยู่แล้วทุกเทิร์น — ไม่ต้องขอฟิลด์ใหม่สักช่อง."""
    n = int(st_drop or 0)
    if n <= 0 or not isinstance(store, dict):
        return False
    store["satiety"]   = clamp(int(store.get("satiety", 100) or 0)   - int(n * 0.5))
    store["hydration"] = clamp(int(store.get("hydration", 100) or 0) - int(n * 0.8))
    return True

VITAL_REGEN_PER_HOUR = {"stamina": 4, "mental_state": 1, "hp": 1}
# …and the rule that keeps it honest: time alone is not the healer,
# time spent not being ground down is. A meter with an active condition draining it does not tick up
# in the same hour that condition is taking from it — otherwise a `severe` bleed and the clock would
# quietly cancel out and the story would show a wound that never gets worse.
VITAL_FILES = {"hp": "01_Physical.json", "stamina": "01_Physical.json",
               "mental_state": "02_Mental.json"}

# §6.5 ผลย้อนกลับ — ลงมิเตอร์เดิม ไม่สร้างกลไกใหม่. พรอมต์เขียน `hunger-harm DOWN` ไว้ตั้งแต่
# 60_world_state.txt แต่ไม่เคยมีใครยิง เพราะไม่มีมิเตอร์ให้ยิง.
NEED_HARM = (
    # (มิเตอร์, ถึงระดับนี้หรือต่ำกว่า, กัดอะไร, กี่แต้ม, cue)
    ("satiety",   0,  "hp", 3, "starving"),
    ("satiety",   5,  "hp", 1, "starving"),
    ("hydration", 0,  "hp", 5, "dehydrated"),   # ขาดน้ำตายก่อนขาดข้าว
    ("hydration", 10, "hp", 2, "dehydrated"),
)
NEED_PRESSURE_HARM = 95      # ปวดเบา/ปวดหนักถึงระดับนี้ ⇒ สมาธิแตก
PC_MOOD_CHARS      = 40      # ⑩ อารมณ์ของ PC เป็นวลีสั้น ไม่ใช่ประโยค

# ── §6.5 ช่วงเวลาที่ไม่มีใครเล่า — ตัวละครใช้ชีวิตของตัวเองไปแล้ว (2026-08-30-skipcare) ──────
# 💥 อาการที่เจ้านายเจอ: ข้ามเวลาเที่ยง→เย็น *หลังทานข้าวค่ำ* แล้วมาถึงฉากใหม่ด้วย ปวดฉี่ 100 ·
#    ชุ่มคอ 28 · อิ่ม 52. วัดจากเซฟจริงแล้วเป็นเลขของสูตรเป๊ะ ๆ (80−7×4=52 · 70−7×6=28 · 80+7×4→ตัน)
#    ⇒ ไม่ใช่โมเดลพลาด แต่ tick_needs เป็น **เฟืองทางเดียว**: มันรู้แค่ว่าผ่านไปกี่ชั่วโมงแล้วหักลง
#    ท่าเดียว ไม่ว่าจะ 20 นาทีหรือ 20 ชั่วโมง — ไม่มีบรรทัดไหนทั้งเครื่องที่บอกว่าคนปกติย่อมกินข้าว
#    และเข้าห้องน้ำระหว่างนั้น. รอย "กลไกครบ ไม่มีตัวป้อน" ในรูปกลับด้าน: มีแต่ตัวที่ทำให้แย่ลง
#
# 🔑🔑 ที่นี่ **ไม่เสกตัวเลขใหม่สักตัว** — มันประกอบ *ป้ายปิดชุดเดิม* แล้วส่งเข้า apply_body_needs
#      ตัวเดียวกับที่โมเดลใช้ ⇒ "มื้อหนึ่งมีค่าเท่าไร" ยังมีคำตอบอยู่ที่เดียวคือ NEED_ACTS. เวลาของ
#      มื้อก็อ่านผ่าน time_label_min ซึ่งเป็นตัวเดียวกับ daypart()/skip_to (บทเรียน [TWO_CLOCKS]:
#      เขียนเกณฑ์ใหม่ที่นี่ = เครื่องมีนิยามของคำว่า "เที่ยง" สองชุด แล้ววันหนึ่งจะเลื่อนไม่พร้อมกัน)
#
# 🚧 กำแพงเป็น **เชิงโครงสร้าง ไม่ใช่สวิตช์** (กติกาประจำ: มี 33 ตัวแล้ว): ทำงานเฉพาะช่องว่างที่ยาว
#    ถึงขั้นที่เครื่องนับว่าเป็น "การข้ามเวลา" อยู่แล้ว (SKIP_GAP_HOURS) — เทิร์นปกติที่ผู้เล่นอยู่ใน
#    ฉาก ห้ามแตะเด็ดขาด เพราะสั่งให้ตัวละครกินข้าวกลางฉากคือการตัดสินใจแทนผู้เล่น (กำแพงข้อ [1])
#
# ✅ เจ้านายเคาะ 2026-08-30: ① กิน **ตามมื้อ** ② กลับ **สภาพปกติเลย** ไม่ต้องคิดครึ่ง ๆ กลาง ๆ
#    ③ ยังไม่กันกรณี "ที่นั่นไม่มีข้าว/ไม่มีห้องน้ำ" — ปล่อยไว้ก่อน แต่จดไว้ในสถานะว่ารู้อยู่
#
# ⚠️ ถังสองกลุ่มเดินคนละกติกา และนั่นตั้งใจ:
#    · **ถังสำรอง** (อิ่ม/ชุ่มคอ) ผูกกับมื้อ — ข้ามเวลาที่ไม่ผ่านมื้อไหนเลย = ไม่ได้กิน หักเต็มเหมือนเดิม
#    · **ถังแรงดัน** (ปวดฉี่) ไม่ผูกกับมื้อ — ห้องน้ำไม่มีตารางเวลา และ "อั้น" คือคำแรกที่เจ้านายบ่น
#      ⇒ ปลดที่ *ปลายช่วง* เสมอ: มาถึงฉากใหม่ = เพิ่งไปมา. ข้ามคืน 22:00→06:00 ไม่ผ่านมื้อไหนเลย
#      แต่ต้องไม่ตื่นมาในสภาพกลั้นไม่อยู่
SKIP_CARE_MEALS = ("morning", "noon", "evening")    # มื้ออาหาร — เวลาอ่านจาก TIME_ANCHORS/cfg
SKIP_CARE_MEAL  = {"ate": "full", "drank": "deep"}  # ป้ายปิดชุดเดิม ไม่ใช่ตัวเลขชุดใหม่
SKIP_CARE_DAYS  = 3     # ย้อนไกลสุดกี่วัน — มิเตอร์ตันที่ 100 อยู่แล้ว มื้อที่เก่ากว่านี้เปลี่ยนอะไรไม่ได้

def _meal_minutes(last_min: int, now_min: int, cfg: dict = None) -> list:
    """นาทีสัมบูรณ์ของทุกมื้อที่ตกอยู่ในช่วง (last, now] เรียงเก่า→ใหม่.

    อ่านเวลามื้อผ่าน time_label_min ⇒ แคมเปญที่ตั้ง cfg["time_anchors"] ของตัวเอง ได้เวลามื้อของ
    ตัวเองตามไปด้วยโดยไม่ต้องแก้อะไรที่นี่ — จุดยึดมีเจ้าของที่เดียวเหมือนเดิม."""
    out, d0 = [], int(now_min) // 1440
    for day in range(max(0, d0 - SKIP_CARE_DAYS), d0 + 1):
        for name in H.SKIP_CARE_MEALS:
            at = time_label_min(name, cfg)
            if at is None:
                continue
            v = day * 1440 + int(at)
            if int(last_min) < v <= int(now_min):
                out.append(v)
    return sorted(out)

def needs_walk(store: dict, last_min: int, now_min: int, cfg: dict = None) -> tuple:
    """เดินมิเตอร์ความต้องการของ *คนหนึ่งคน* จาก last → now. คืน (need_clock ใหม่, ชั่วโมงที่หักจริง).

    ตัวเดียวใช้ทั้ง PC และ NPC — กฎของร่างกายมีชุดเดียว และวันที่อัตราเปลี่ยน มันต้องเปลี่ยนพร้อมกัน
    ทั้งสองฝั่งโดยไม่ต้องจำว่ามีอีกที่หนึ่ง (รอยเดิมของลู่นี้: NPC เคยไม่มีช่องให้ค่าลงเลยทั้งลู่).

    ชั่วโมงที่คืนไปคือชั่วโมงที่ *ถูกหักจริง* ไม่ใช่ความยาวช่วง — คนที่เพิ่งกินมื้อค่ำเมื่อชั่วโมงที่แล้ว
    ไม่ได้อดมาทั้งวัน และ NEED_HARM ต้องอ่านเลขตัวนั้น ไม่ใช่เลขของช่องว่างทั้งก้อน.

    ไม่แตะดิสก์ ไม่อ่าน index — รับนาทีมาแล้วคืนนาทีกลับ ⇒ เทสยิงตรงได้โดยไม่ต้องมีแคมเปญ."""
    last_min, now_min = int(last_min), int(now_min)
    hours = (now_min - last_min) // 60
    if hours <= 0:
        return last_min, 0
    skipped, start = (now_min - last_min) >= H.SKIP_GAP_HOURS * 60, last_min
    if skipped:
        # ① ถังสำรอง — กินตามมื้อที่ผ่านมาจริง แล้วเริ่มนับการหักใหม่จากมื้อสุดท้าย
        meals = H._meal_minutes(last_min, now_min, cfg)
        for _ in meals:
            H.apply_body_needs(store, SKIP_CARE_MEAL)
        if meals:
            start = meals[-1]
            hours = (now_min - start) // 60
    base = {m: int(store.get(m, H.NEED_INIT[m]) or 0) for m in H.NEED_METERS}
    for meter, rate in NEED_DRAIN_PER_HOUR.items():
        store[meter] = clamp(base[meter] + hours * rate)
    for meter in H.need_live(NEED_PRESSURE_FROM):
        # อัตราคิดจากค่า*หลัง*ดื่ม/กินของชั่วโมงนี้ — คนที่เพิ่งดื่มน้ำเยอะ ปวดเร็วขึ้นทันที
        store[meter] = clamp(base[meter] + hours * _need_pressure_rate(meter, store))
    if skipped:
        # ② ถังแรงดัน — ปลดที่ปลายช่วง **หลัง**การหักเสมอ ไม่งั้นชั่วโมงที่เหลือจะดันกลับขึ้นไปอีก
        H.apply_body_needs(store, {"relieved": list(H.need_live(NEED_PRESSURE_FROM))})
    return start + hours * 60, hours

def tick_needs(db: Path, index: dict, cfg: dict = None) -> list:
    """เดินมิเตอร์ความต้องการของ PC ตามเวลาในเกม แล้วคืน cue ที่ควรบอกผู้เล่า.

    ท่าเดียวกับ regen_clock เป๊ะ: จุดยึดเป็นนาทีในเกม เศษนาทีทบไปเทิร์นหน้า ไม่ปัดทิ้ง — เทิร์นสั้น ๆ
    จึงสะสมไปเรื่อย ๆ จนครบชั่วโมงแทนที่จะไม่นับเลย. เจอครั้งแรก = ตั้งนาฬิกา ไม่หักอะไร.

    🔑 เครื่องเป็นเจ้าของ*อัตรา* โมเดลส่งแค่*ป้าย* — หลักการแม่ของนาฬิกา. ที่นี่โมเดลไม่ได้ส่งอะไร
    เลยด้วยซ้ำ: ทุกตัวเลขในฟังก์ชันนี้มาจากเวลาที่ผ่านไปกับค่าที่เครื่องถืออยู่แล้ว."""
    pp   = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    if not isinstance(phys, dict) or not phys:
        return []
    now_min = absolute_minutes(index)
    last    = phys.get("need_clock")
    if not isinstance(last, int):
        phys["need_clock"] = now_min          # first sighting anchors the clock and costs nothing
        H.save_json(pp, phys)
        return []
    if int((now_min - int(last)) // 60) <= 0:
        return []
    before = {m: int(phys.get(m, H.NEED_INIT[m]) or 0) for m in H.NEED_METERS}
    # การหักทั้งหมด รวมทั้งการดูแลตัวเองในช่วงที่ไม่มีใครเล่า อยู่ใน needs_walk จุดเดียว — `before`
    # ยังเป็นค่า*ก่อนเทิร์นนี้*จริง ๆ เพื่อให้ตัวเทียบแถบข้างล่างตอบว่าอะไร "เปลี่ยนระดับ" ได้ถูก
    phys["need_clock"], hours = needs_walk(phys, int(last), now_min, cfg)   # เศษนาทีทบไปเทิร์นหน้า

    cues, harmed = [], set()
    for meter, floor, target, bite, code in NEED_HARM:
        if int(phys.get(meter, 100) or 0) <= floor and (meter, target) not in harmed:
            harmed.add((meter, target))
            phys[target] = clamp(int(phys.get(target, 100) or 0) - bite * hours)
            cues.append(f"NEED_HARM[{code}] — the body is being damaged by going without, and the "
                        "prose should show it in what they can manage, never as a number or a "
                        "status line. Do not decide the PC's actions.")
    mp, ment = db / "PC" / "02_Mental.json", None
    # ถังแรงดันคือ NEED_PRESSURE_FROM ตามนิยาม — อ่านจากตารางแทนที่จะพิมพ์ชื่อคาไว้ เพราะรายชื่อ
    # ที่พิมพ์มือคือจุดที่ลืมแก้ตอนแกนถูกปลดระวาง (และมันจะเงียบ ไม่มีใครเห็นจนกว่าจะเจอในเกม)
    for meter in H.need_live(NEED_PRESSURE_FROM):
        if int(phys.get(meter, 0) or 0) >= NEED_PRESSURE_HARM:
            if ment is None:
                ment = H.load_json(mp)
                ment = ment if isinstance(ment, dict) else {}
            ment["mental_state"] = clamp(int(ment.get("mental_state", 100) or 0) - 2 * hours)
            cues.append(f"NEED_URGENT[{need_label(meter, phys[meter])}] — concentration is going; "
                        "let it show in attention and patience, not as a report.")
    # ป้ายที่เปลี่ยน*ระดับ*เท่านั้นที่คุ้มจะพูด — ค่าที่ขยับอยู่ในแถบเดิมไม่ใช่ข่าว
    for meter in H.NEED_METERS:
        was, now = need_label(meter, before[meter]), need_label(meter, phys[meter])
        if now and now != was:
            cues.append(f"NEED_STATE[{meter}:{now}] — this crossed into a new band this turn; show "
                        "it in the body, briefly, and never as a status line.")
    H.save_json(pp, phys)
    if ment is not None:
        H.save_json(mp, ment)
    return cues

def tick_npc_needs(db: Path, index: dict, in_scene: set = None, cfg: dict = None) -> int:
    """เดินมิเตอร์ของ NPC ด้วยกฎเดียวกับ PC — เงียบ ๆ ไม่มี cue.

    ⑧ เจ้านายเคาะให้ลงทั้งสองฝั่ง. ไม่มี cue เพราะผู้เล่าไม่ต้องรู้ว่าคนนอกฉากหิวแค่ไหน — มันจะ
    ไปโผล่ตอนที่ตัวละครนั้นเข้าฉากผ่านป้ายบนการ์ด ซึ่งเป็นที่ที่มันมีความหมาย."""
    base = db / "NPCs"
    if not base.is_dir():
        return 0
    now_min, moved = absolute_minutes(index), 0
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        prof = H.load_json(folder / "Profile.json")
        if not isinstance(prof, dict) or not prof:
            continue
        if H.is_dead_row(prof):
            continue                                # deadstate: คนตายไม่หิว ไม่กระหาย
        now = prof.get("now")
        if not isinstance(now, dict):
            continue
        last = now.get("need_clock")
        if not isinstance(last, int):
            now["need_clock"] = now_min
            H.save_json(folder / "Profile.json", prof)
            continue
        if int((now_min - int(last)) // 60) <= 0:
            continue
        now["need_clock"], _h = needs_walk(now, int(last), now_min, cfg)   # กฎเดียวกับ PC เป๊ะ
        H.save_json(folder / "Profile.json", prof)
        moved += 1
    return moved

def tick_vitals(db: Path, index: dict, adv_min: int, cfg: dict = None) -> list:
    """Give back what the in-game clock has earned. Runs after tick_statuses so this turn's drain is
    already booked and a meter under active drain is correctly skipped. Returns backstage cues only
    when a meter climbs off the floor — the story should notice that, and notice nothing otherwise."""
    if adv_min <= 0:
        return []
    pp, mp = db / "PC" / "01_Physical.json", db / "PC" / "02_Mental.json"
    phys   = H.load_json(pp)
    if not isinstance(phys, dict):
        return []
    ment   = H.load_json(mp)
    if not isinstance(ment, dict):
        ment = {}
    now_min = absolute_minutes(index)
    # Which meters are actively being taken from right now → those do not also heal this turn.
    draining = set()
    for e in _fx_entries(phys):
        stat, rates = STATUS_DRAIN.get(e.get("type")) or ("", {})
        if stat and rates.get(e.get("severity", "moderate"), 0):
            draining.add(stat)
    clocks = phys.get("regen_clock")
    if not isinstance(clocks, dict):
        clocks = {}
    cues, p_dirty, m_dirty = [], False, False
    for stat, rate in VITAL_REGEN_PER_HOUR.items():
        store = phys if VITAL_FILES[stat] == "01_Physical.json" else ment
        last  = clocks.get(stat)
        if last is None:                       # first sighting anchors the clock and grants nothing
            clocks[stat] = now_min; p_dirty = True
            continue
        hours = int((now_min - int(last)) // 60)
        if hours <= 0:
            continue
        clocks[stat] = int(last) + hours * 60   # …carry the leftover minutes into the next turn
        p_dirty = True
        if stat in draining:
            continue
        try:    cur = int(store.get(stat, 100) or 0)
        except (TypeError, ValueError): cur = 100
        new = clamp(cur + hours * rate)
        if new == cur:
            continue
        store[stat] = new
        if store is phys: p_dirty = True
        else:             m_dirty = True
        if cur == 0:
            cues.append(f"VITALS_RECOVERING[{stat}] — the PC is no longer running on empty: the "
                        "time that passed put something back. Let it show in what the body can "
                        "manage again, never as a status report or a number.")
    if p_dirty:
        phys["regen_clock"] = clocks
        H.save_json(pp, phys)
    if m_dirty:
        H.save_json(mp, ment)
    return cues

def wake_from_collapse(db: Path, turn: int, index: dict, cfg: dict = None) -> list:
    """If the PC collapsed on an EARLIER turn, this turn is the wake-up. Runs FIRST in the status
    section so the whole turn processes on the woken body. The engine — not the model — ends the
    blackout: hp comes back to at least HP_WAKE, the unconscious state is lifted, and every
    DRAINING condition steps down one severity (the body clots the worst on its own while out,
    and hours of enforced rest ease a fever/fatigue the same way; without the step-down a severe
    bleed pulls hp straight back to 0 and the story loops in the dark).
    Non-draining wounds (a fracture) keep their severity — sleeping off a broken bone is a lie.
    The blackout also COSTS story time: the clock advances COLLAPSE_HOURS through the central
    gate (seen live 2026-07-22: the tale said "12 ชม. ผ่านไป" while the tracker's clock stood
    still) — and the cue states the figure so the narration and the clock tell the same time."""
    pp = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    downed = phys.get("downed_turn")
    if downed is None or turn <= int(downed):
        return []
    eff = [e for e in _fx_entries(phys) if e.get("id") != UNCON_ID]
    for e in eff:
        if e.get("type") in STATUS_DRAIN:
            sev = e.get("severity", "moderate")
            e["severity"] = {"severe": "moderate", "moderate": "light"}.get(sev, sev)
    phys["status_effects"] = eff
    phys["hp"] = max(int(phys.get("hp", 0) or 0), HP_WAKE)
    phys.pop("downed_turn", None)
    H.save_json(pp, phys)
    clock_advance(index, hours=COLLAPSE_HOURS, calendar=True)   # calendar exists in every campaign now
    return [f"PC_WAKES — the PC regains consciousness NOW: narrate coming to. About "
            f"{COLLAPSE_HOURS} in-game hours have passed (the clock/date already reflect this — "
            "keep the narration consistent with them); the situation may have moved (carried "
            "somewhere, found, robbed, captured — choose what follows naturally from where they "
            "fell). Wounds are still real. Do NOT replay the collapse"]

def hp_condition_cues(db: Path, index: dict, turn: int) -> list:
    """After every hp mutation of the turn (stat_changes + drain): read the meter once and turn
    thresholds into backstage cues. At 0 the engine also WRITES the fact the story reads — an
    'unconscious' status entry in [P:fx:] — so both cores see the knockout through the same
    channel every other condition uses, plus a downed_turn marker for next turn's wake."""
    pp = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    hp = int(phys.get("hp", 100) or 0)
    if hp > 0:
        if hp <= HP_CRIT:
            return [f"PC_CRITICAL[hp:{hp}] — the PC is on the very edge of collapse: barely "
                    "conscious, vision narrowing; anything beyond survival-level effort falters"]
        if hp <= HP_WEAK:
            return [f"PC_WEAKENED[hp:{hp}] — the PC's body is badly worn down: actions still "
                    "happen but visibly cost (trembling, slowed, gritted teeth)"]
        return []
    if phys.get("downed_turn") is not None:               # already down, wake comes next turn
        return ["PC_DOWN[hp:0] — the PC is unconscious; the scene stays dark"]
    eff = _fx_entries(phys)
    if not any(e.get("id") == UNCON_ID for e in eff):
        eff.append({"id": UNCON_ID, "type": "stun", "part": "หมดสติ", "severity": "severe",
                    "note": "ร่างกายทนไม่ไหว หมดสติ", "since_turn": turn,
                    "since_day": H.clock_day(index)})
    phys["status_effects"] = eff
    phys["downed_turn"] = turn
    H.save_json(pp, phys)
    return ["PC_DOWN[hp:0] — the PC loses consciousness THIS TURN: narrate the world tilting and "
            "going dark and END the scene there (a short fade; no dialogue after the blackout, do "
            "not narrate what happens while out, NEVER kill the PC — the story continues at the "
            "next turn's waking)"]
