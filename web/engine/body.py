"""Body record, sensitivity seeds, pools

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
import hashlib
import random
import re
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
# ─── Mature layer — switch, scaffolding, force ladder (2026-07-29) ───────────
# Off by default and off for every campaign that existed before this date. When off the engine
# reads no extra prompt bytes at all (see core_prompt) and every function below early-returns, so
# the cost of the whole subsystem to a campaign that never enables it is zero.
#
# `mature` is a property of the CAMPAIGN (Meta.json) — a story either is this kind of story or it
# is not — while `mature_force_level` is a DIAL (Settings, per-campaign overridable), because how
# hard the body is allowed to override the player is a taste question the player may retune mid-
# story without touching their save.
MATURE_FORCE_LEVELS  = ("hint", "body", "full")
MATURE_FORCE_DEFAULT = "full"     # เจ้านายเคาะ 2026-07-29: forcing is allowed, so the top rung is
                                  # the default once the campaign opts in — 'hint'/'body' step down.
DESIRE_STYLES = ("spontaneous", "responsive")   # Basson: desire may FOLLOW arousal, not only precede it
# The per-PC intimate layer. Its own file so the whole thing can be ignored, backed up, or deleted
# without touching a byte of the vitals the rest of the engine depends on.
INTIMATE_INIT = {
    "arousal":            0,      # 0-100, engine-owned; decays on the in-game clock
    "peak_at_min":        None,   # absolute in-game minute of the last peak (None = never)
    "refractory_len_min": None,   # per-character; None = use the Settings default, 0 = none at all
    # `desire_style` sat here from v5 until 2026-08-22 as a write-only field: this line set it,
    # nothing anywhere — app.py, Prompts/, ui/ — ever read it back. Dropped rather than wired up,
    # because nothing had asked for it in the meantime.
    "exp_intimacy":       0,      # the permanent, rise-only tracks (รอบ 4)
    "exp_exposure":       0,
    # The player's own firsts (v5). Same row shape as the pair-side `firsts`, plus `with` — which
    # is the whole reason this exists, since the pair files can only ever answer for themselves.
    # A rate "per in-game day" needs no separate storage: the day is already in the row, and
    # `acts` already holds the count.
    "firsts":             {},
    # The player's own thirteen points. The cast got theirs in the v5 migrator and the PC was very
    # nearly left out — which would have been the worse half to miss, since `acts_take` (things done
    # TO the player) is the side the meter reads most often.
    "body_sens":          None,   # filled with BODY_SENS_INIT at seed time (a fresh dict per save)
    # v6 — the player's lifetime side of the finish ledger, summed across every partner, plus the
    # XP banks for the two permanent tracks.
    "finish":             {},
    "her_peaks":          0,
    "pools":              {},
    # `exp_deviancy` was the third track. Removed 2026-08-08 (pcslim): across 694 logged turns the
    # Auditor named it 0 times out of the 175 turns it sent `exp` at all, so it never once moved.
}

# The deep relationship fields (รอบ 5). Only characters that already have a Bond.json — i.e. a
# relationship the story actually built — get them; a long campaign's cast measured 459 rows, and
# rows nobody will read still cost disk and still have to be migrated forever after.
REL_STAGES     = ("ยังไม่มีอะไร", "จีบ", "จูบ", "เลยเถิด", "ถึงที่สุด")
# How far the ladder climbs without the mature layer. Rungs 0-2 are ordinary romance beats that any
# campaign may reach; 3-4 are the adult ones and need the switch. Read by move_stage only — the
# stage a save already HOLDS is never rewritten by this, so turning the layer off never edits data.
REL_STAGE_CAP_BASE = 2
CONSENT_LABELS = ("เต็มใจ", "ลังเล", "จำใจ", "กลัว", "ไม่ยอม")
# trust/affection scale (declared 0-100 in Auditor 40_npc since 2026-07-22; 50 = neutral stranger).
# Defined HERE rather than beside the compliance table below because REL_DEEP_INIT now needs it:
# `liking` joined the axes that start neutral rather than at nothing (v5), and a forward reference
# in a module-level dict literal is an import-time crash, not a lint warning.
REL_NEUTRAL = 50
REL_DEEP_INIT  = {
    "desire":       0,     # 0-100 — a separate axis from trust: an enemy may want and not trust
    "fear":         0,     # 0-100 — "complies because afraid" is not "complies because willing"
    "resentment":   0,     # 0-30, hidden — the price of forcing; GROWS on its own if left alone
    "stage":        REL_STAGES[0],
    "consent":      "",    # "" = not locked; the engine reads it off the table each turn instead
    "consent_note": "",
    "boundaries":   [],
    "encounters":   0,
    "first_turn":   None,
    # ── v5 (เจ้านายออกแบบ 2026-08-08) ────────────────────────────────────────────────────────
    # Five further axes. Storage only at this stage: nothing reads them yet, nothing writes them
    # yet, and the model is not asked for them — so a save that gains these keys behaves exactly
    # as it did before. The paths that MOVE them land in P2, the source that feeds them in P3.
    #
    # The DEFAULT is the load-bearing part here, not the range. desire/fear start at nothing
    # because a stranger wants and fears nothing; trust/affection start at REL_NEUTRAL because a
    # stranger is neither trusted nor distrusted. Getting that wrong once already read an
    # untouched bond as hatred the first time it moved (rellabels, 2026-08-01), so each of these
    # is placed in the family it actually belongs to rather than defaulted to a convenient 0.
    "liking":     REL_NEUTRAL,  # 0-100 ความชอบ — do they ENJOY the PC's company. A person axis
                                # like trust/affection, so it starts neutral, not at nothing.
    "corruption":   0,     # 0-100 ความเสื่อม — how far what they are willing to want has shifted
    "submission":   0,     # 0-100 ยอมจำนน — how far they yield their own will to the PC's
    "shame":        0,     # 0-100 ความละอาย — exposure/degradation they FEEL as such
    "mindbreak":    0,     # 0-100 ใจแตก — reserved for a turn that genuinely broke something
    # "How long have these two actually spent together", in IN-GAME MINUTES. เจ้านายเคาะว่า `เจอกัน`
    # is measured on the world's axis, not the conversation's — which is the same rule that had to
    # replace PLAN_STALL's turn counter, because forty turns in one room is twenty minutes.
    # `encounters` (a count of scenes) stays exactly as it is; this is the other half of the answer.
    # Seeded at 0 for every existing save: the past is not reconstructible in minutes and inventing
    # a number here would be worse than starting the clock today.
    "met_minutes":  0,
    # ── v6 (เจ้านายเคาะ 2026-08-09) ──────────────────────────────────────────────────────────
    # The finish ledger, one direction only: how many times SHE finished him, by channel. See
    # FIN_KEYS — this replaces the old two-directional `acts` counter as the number anyone reads.
    # `acts` itself is left on disk untouched and still fed by _apply_acts, because the contact
    # vocabulary is what the voice layer, the stage ladder and the first-time cues run on; what was
    # retired is its role as THE count, not the key.
    "finish":       {},
    "her_peaks":    0,     # จุดสุดยอด — hers alone, deliberately not filed under a channel
    "fin_firsts":   {},    # {channel: {turn, day, with}} — the day a channel opened, for /day
    # The XP banks behind every pooled axis. Sparse and hidden: a lane that has never moved has no
    # key here, and nothing outside pool_gain ever reads one.
    "pools":        {},
    # ── ความชำนาญ (P3, 2026-08-09) ───────────────────────────────────────────────────────────
    # What she could already do BEFORE this pair ever met, per channel, read once off her sheet.
    # ⛔ It is a separate field from `acts` and must stay one. `acts` is the PAIR's ledger and is
    # what _apply_acts reads to choose between FIRST_TIME[key] and DONE_BEFORE[key:n] — cues whose
    # wording is "these two have been here n times already". Pouring a described history into it
    # would have the narrator write two strangers as old lovers on the turn they meet, and would
    # delete the first time that actually was one. Skill adds the two together; the ledger stays
    # a record of what happened on screen.
    "skill_seed":   {},
    # "" = her sheet has never been read · "bio" = it described a past · "none" = it described none.
    # The third value is why this is a marker rather than a test for an empty map: having no past is
    # the ordinary answer, and without the flag it is indistinguishable from never having looked.
    "skill_src":    "",
}
# Which of the five ride the neutral-stranger baseline rather than starting at nothing. Named
# rather than inferred, for the same reason BOND_BRAKED is: adding a sixth axis later must be a
# deliberate choice to join this set, never a side effect of picking a number.
REL_NEUTRAL_START = frozenset({"trust", "affection", "liking"})

# ── ความไว้ของร่างกาย · per-character, thirteen points (เจ้านายออกแบบ 2026-08-08) ──────────────
# NOT the same thing as `sensitivity_tier` further down, and the two must never be conflated:
# that one is the PLAYER's single derived tier (three rungs, computed fresh from the permanent
# tracks, never stored); this is a THIRTEEN-point map that belongs to a character, is rolled once
# when they are built, and then does not change.
#
# Thirteen is three times the granularity of the reference implementation — Degrees of Lewdity
# splits sensitivity into four (chest/mouth/genital/ass) on a 1-4 scale and multiplies arousal gain
# by it. The research behind เจ้านาย's list is the larger of the two: Nummenmaa et al. 2016
# (704 participants, 41 body areas) found the consistent hotspots to be genitals, breasts, anus,
# mouth, buttocks, thighs and neck — and, more importantly for us, found the variation BETWEEN
# individuals to be enormous, with the same area rated intensely pleasurable by one person and
# actively unpleasant by another. A per-character roll is the honest model of that, and a single
# global table would be the dishonest one.
#
# Stored 0-100 rather than DoL's 1-4 so the whole system speaks one scale, and so the low end can
# express an AVERSIVE point (the same study maps those separately) instead of merely a dull one.
#
# เจ้านายเคาะ 2026-08-09: ordinary is **20**, not 50 — "ค่าปกติของคนธรรมดาอยู่ที่ 20 มากกว่านั้นคือเริ่มไวขึ้น".
# That is a statement about the SHAPE of the scale, not a tuning nudge: it says an ordinary body is
# near the bottom and the range above it is headroom a body EARNS, which is what makes the growth
# in sens_gain meaningful. Everything keyed off the midpoint moves with it — the multiplier's
# hinge, the dull band, and what a character sheet's "ด้านตรงนี้" is worth — because a band that
# now sits ABOVE ordinary would read as sensitive, i.e. exactly inverted.
# ── เพศ · ทำไมสิบสามจุดนี้ถึงใช้ได้กับทุกคน (2026-08-14, เจ้านายเคาะ "ทาง ก") ────────────────
# เจ้านาย: *"เรื่องเพศชายแนะนำให้วิจัยเพิ่มว่าควรจะใส่อะไรแทนผู้หญิงนะ"* — ผลวิจัยกลับมาว่าเปลี่ยน
# น้อยกว่าที่ตั้งใจไว้มาก:
#   · Turnbull et al. 2014 (Cortex · 800 คน · 41 จุด) — แผนที่ของชายกับหญิง **ต่างกันน้อยกว่าที่
#     วัฒนธรรมทำให้เชื่อ** · Nummenmaa et al. 2016 (Arch Sex Behav · 704 คน) — hotspot ของทั้งสองเพศ
#     คือชุดเดียวกัน (อวัยวะเพศ · หน้าอก/หัวนม · ปาก · ก้น · ทวาร) และ **ความต่างระหว่างบุคคล
#     ใหญ่กว่าความต่างระหว่างเพศ** ซึ่งเป็นข้อเดียวกับที่ body_sens_mult อ้างไว้อยู่แล้ว
#   · ไล่ทีละจุดแล้ว **มีแค่สองจุดที่เป็นของผู้หญิงจริง ๆ** — สิบเอ็ดจุดที่เหลือใช้ร่วมได้ตามตัว
#     (`chest`/`nipple` รวมอยู่ในนั้น: งานวิจัยวัดแล้วว่าเป็น hotspot ของผู้ชายด้วย)
# ⇒ สองจุดนั้นเปลี่ยนเป็นคีย์กลางที่ **จับคู่กันได้จริงทางคัพภวิทยา** แทนที่จะแตกเป็นสองชุด:
#     `gen_tip`  = glans — ปุ่มปลาย โตมาจาก genital tubercle ปุ่มเดียวกันทั้งสองเพศ
#                  (คลิตอริส ↔ ปลายอวัยวะเพศชาย)
#     `gen_core` = ตัวหลัก — โตมาจากสันเดียวกัน (ช่องคลอด/แคมใหญ่ ↔ ลำและถุง)
#
# 🔑 ที่ทำให้ทางนี้ถูกมาก: แผนที่ความไว **ไม่เคยถูกส่งเข้าพรอมต์เลยสักครั้ง** (grep `Prompts/` = 0) —
# มันเป็นตัวเลขภายในเครื่องล้วน ๆ ที่ป้อน body_sens_mult กับแผงบนจอ ⇒ เปลี่ยนชื่อคีย์ไม่กระทบสิ่งที่
# โมเดลอ่านแม้แต่ตัวอักษรเดียว และป้ายที่ต้องเปลี่ยนตามเพศคือป้ายบน**จอ** ไม่ใช่ป้ายฝั่ง AI
BODY_SENS_POINTS = ("ear", "mouth", "tongue", "skin", "chest", "nipple", "belly",
                    "thigh", "gen_core", "gen_tip", "butt", "hip", "anus")
BODY_SENS_NEUTRAL = 20
BODY_SENS_INIT = {k: BODY_SENS_NEUTRAL for k in BODY_SENS_POINTS}

# ชื่อเดิมของสองจุดนั้น เก็บไว้เพื่ออ่านเซฟเก่าอย่างเดียว — ห้ามเขียนกลับ
BODY_SENS_RENAMED = {"vagina": "gen_core", "clitoris": "gen_tip"}

SEX_FEMALE, SEX_MALE, SEX_UNKNOWN = "f", "m", ""

def sex_of(prof: dict) -> str:
    """เพศที่บันทึกไว้บนใบตัวละคร · "" = ยังไม่รู้ และนั่นเป็นคำตอบที่ถูกต้อง ไม่ใช่ค่าที่ต้องเดาให้เต็ม.

    ใช้ตัดสินแค่ **คำที่โชว์บนจอ** กับ **คำที่อ่านจากใบตัวละครตอนสุ่มค่า** เท่านั้น — ตัวเลข ตัวคูณ
    และก้าวการฝึก ไม่ขึ้นกับเพศเลยสักจุด เพราะงานวิจัยข้างบนบอกว่าไม่ควรขึ้น"""
    v = str((prof or {}).get("sex") or "").strip().lower()
    if v in ("f", "female", "หญิง", "ผู้หญิง", "w", "woman"):
        return SEX_FEMALE
    if v in ("m", "male", "ชาย", "ผู้ชาย", "man"):
        return SEX_MALE
    return SEX_UNKNOWN

# Which of the thirteen points an act reaches ON THE PERSON RECEIVING IT. Keyed by ACT_KEYS, whose
# meanings come from ACT_ALIASES further down: touch=สัมผัส/กอด · kiss=จูบ · hand=มือ · mouth=ปาก/oral
# · chest=หน้าอก · body=ลำตัว/ต้นขา/ขา/เท้า · sex=ร่วมเพศ/vaginal · anal=ทวาร.
#
# ⚠ `hand` and `mouth` name the INSTRUMENT rather than the target, so their rows are the one
# assumption in this table — read here as manual and oral stimulation of the partner. Everything
# else is named directly by its alias list. Nothing depends on it being right yet: every character
# ships with all thirteen points at BODY_SENS_NEUTRAL, which is a multiplier of exactly 1.0, so
# until P3 rolls real values this table cannot change a single number. Worth เจ้านาย correcting
# before it can.
#
# 💥 `skin` ถูกถอดออกจาก `hand` และ `body` เมื่อ 2026-08-14 หลังเจ้านายรายงานว่า *"ความไวของร่างกาย
# ดูไม่มีผลเท่าไหร่ เพราะลองจบตรงไหนมันก็พอ ๆ กัน ทั้งที่แต่ละด้านเด่นกว่าควรรู้สึกมากกว่า"* —
# วัดกับเรนะในเซฟจริง (skin 88 · chest 88 · gen_tip 73 · belly/thigh 14) แล้วเจอว่าถูกต้องทุกคำ:
#
#     touch 2.70 · hand 2.70 · chest 2.70 · body 2.70   ← สี่ท่าได้เลขเดียวกันเป๊ะ
#     mouth 2.33 · sex 2.33                              ← อีกสองท่าก็เท่ากันเป๊ะ
#     ต่างกันจริงแค่ kiss 1.20 กับ anal 0.97
#
# 🔑🔑 ต้นเหตุคือ **จุดที่แรงที่สุดของร่างกายถูกพ่วงเข้าไปในสามท่าจากแปด** แล้วโดน max() คว้าไป
# ทุกครั้ง ⇒ `body` ที่แตะแต่หน้าท้อง/ต้นขา/สะโพก (14/14/26 — จุดด้านทั้งแถว) ยังได้ 2.70 เพราะมี
# `skin` ห้อยอยู่ท้ายลิสต์ · จุดด้านของตัวละครจึงไม่เคยมีผลกับอะไรเลยแม้แต่ครั้งเดียว
# ⇒ ตอนนี้ `touch` เป็นท่าเดียวที่หมายถึงผิวทั้งตัว ส่วนอีกสองท่าชี้ไปที่สิ่งที่มันไปถึงจริง ๆ
ACT_SENS_POINTS = {
    "touch": ("skin",),
    "kiss":  ("mouth", "tongue"),
    "hand":  ("gen_tip", "gen_core"),
    "mouth": ("gen_tip", "gen_core"),
    "chest": ("chest", "nipple"),
    "body":  ("belly", "thigh", "hip"),
    "sex":   ("gen_core", "gen_tip"),
    "anal":  ("anus", "butt"),
}
# What the map is worth as a multiplier on arousal gain. Degrees of Lewdity does the same thing with
# four points on a 1-4 scale and reports roughly a 3× spread between a dull body and a tender one;
# this is that idea on our 0-100 scale, and the spread (0.4 → 2.0) is comparable.
#
# The piecewise shape exists so that BODY_SENS_NEUTRAL maps to EXACTLY 1.0 rather than approximately
# it. That is not tidiness: it is the guarantee that a character nobody has rolled values for yet
# behaves precisely as they did before this feature existed, which is what makes the whole thing
# safe to ship ahead of the roll.
#
# The ceiling went 2.0 → 3.0 with the midpoint move (เจ้านายเคาะ 2026-08-09, option ก). With
# ordinary at 20 the whole 20-100 stretch is "more sensitive than ordinary", and holding the old
# 2.0 there would have spread eighty points of scale across one doubling — a standout at 88 worth
# 1.85 while a dull point at 5 dropped to 0.55, i.e. the aversive half louder than the tender half
# on a scale whose entire purpose is the tender half. 3.0 keeps DoL's roughly-3× spread pointing
# the way the new midpoint says it should.
SENS_MULT_FLOOR, SENS_MULT_CEIL = 0.4, 3.0

# ค่าน้ำหนักของ "จุดที่แรงที่สุด" เทียบกับจุดรองที่การกระทำนั้นไปถึงด้วย.
# ⚖️ ทำไมไม่ใช้ max ล้วนอีกต่อไป และทำไมไม่ใช่ค่าเฉลี่ยล้วน — ทั้งสองอย่างผิดคนละทาง:
#   · max ล้วน (ของเดิม) **ลบจุดด้านทิ้งทั้งหมด** — ท่าที่ไปถึงจุดด้านสองจุดกับจุดธรรมดาหนึ่งจุด
#     ได้เลขเท่ากับท่าที่ไปถึงจุดธรรมดาจุดเดียว ⇒ ครึ่งล่างของสเกลไม่เคยถูกใช้เลย
#   · เฉลี่ยล้วน จะลบ *hotspot* ทิ้งแทน ซึ่งเป็นสิ่งเดียวที่สิบสามจุดนี้มีไว้เพื่อถือ (Nummenmaa 2016)
# ⇒ 0.75 คือคำตอบที่เก็บทั้งสองอย่าง: จุดเด่นยังนำอยู่สามในสี่ส่วน แต่จุดด้านที่อยู่ในฉากเดียวกัน
# ถ่วงลงได้จริงแทนที่จะหายไปเฉย ๆ
SENS_BEST_WEIGHT = 0.75

def body_sens_mult(prof: dict, act_keys) -> float:
    """How much this turn's contact is worth on THIS body. 1.0 when nothing is known.

    Leans on the STRONGEST point the act reached, the way DoL's per-part multiplier does — a scene
    that found a hotspot has to land as that hotspot, and a plain mean would erase exactly the
    individual difference the thirteen points exist to carry (Nummenmaa 2016's finding was that the
    variation BETWEEN people is the large effect). What changed on 2026-08-14 is that the rest of
    the points reached are no longer thrown away entirely: they carry the remaining quarter, so a
    body's DULL places finally push a number down instead of being invisible. See ACT_SENS_POINTS
    for the measurement that prompted it.

    ⚠ Every point equal (which is every character before a roll) still returns EXACTLY 1.0 — a
    weighted average of identical values is that value, so the guarantee the piecewise curve below
    was built for survives the change untouched."""
    keys = [k for k in (act_keys or []) if k in H.ACT_SENS_POINTS]
    if not keys:
        return 1.0
    smap = body_sens_of(prof)
    vals = [smap[pt] for k in keys for pt in H.ACT_SENS_POINTS[k]
            if smap.get(pt) is not None]
    if not vals:
        return 1.0
    best = max(vals)
    # เอาตัวที่แรงสุดออก *หนึ่งตัว* ที่เหลือคือจุดรองที่ฉากนี้ไปถึงด้วย — ใช้ remove() ไม่ใช่ตัวกรอง
    # ค่า เพราะจุดสองจุดที่ค่าเท่ากันพอดีต้องเหลืออีกตัวไว้ถ่วง ไม่ใช่หายไปทั้งคู่
    rest = list(vals)
    rest.remove(best)
    if rest:
        best = SENS_BEST_WEIGHT * best + (1.0 - SENS_BEST_WEIGHT) * (sum(rest) / float(len(rest)))
    if best >= BODY_SENS_NEUTRAL:
        span = max(1, 100 - BODY_SENS_NEUTRAL)
        return 1.0 + (best - BODY_SENS_NEUTRAL) / float(span) * (SENS_MULT_CEIL - 1.0)
    return SENS_MULT_FLOOR + best / float(max(1, BODY_SENS_NEUTRAL)) * (1.0 - SENS_MULT_FLOOR)

# ── Rolling a character's thirteen points (P3, เจ้านายออกแบบ 2026-08-08) ──────────────────────
# "หากมีการสร้างตัวละครครั้งแรกจะมีการสุ่มความไว้ของร่างกายโดยอ้างอิงข้อมูลตัวละคร หากมีความเกี่ยวข้อง
#  จะนำมาใช้ หากไม่เกี่ยวจะสุ่มไปทางใดทางหนึ่ง โดยอาจไม่เด่นเลยสักจุด หรืออาจเด่นจุดใดจุดหนึ่ง"
#
# Two halves, in that order. What the sheet SAYS wins where it says anything; everything it is
# silent about is rolled. The roll is seeded from the character's id so it is reproducible — the
# same character always gets the same body, a re-run of any measurement agrees with the last one,
# and a test can assert an exact map. A random() here would make every one of those false.
#
# The SHAPE of the roll is the finding from Nummenmaa et al. 2016 (704 people, 41 areas): there is
# a population average, and individuals depart from it enormously — some rate a spot intensely
# pleasurable that others find unpleasant. So most characters get one or two places that are
# genuinely theirs rather than a flat sheet of 50s, and a minority get nothing much anywhere,
# which is เจ้านาย's "อาจไม่เด่นเลยสักจุด".
SENS_PROFILE_NONE, SENS_PROFILE_ONE, SENS_PROFILE_TWO = "none", "one", "two"
# Odds of each shape, out of 100. Deliberately weighted toward "one standout": a body with no
# hotspot at all reads the same as the placeholder, and if that were the common case the whole
# feature would be invisible in play.
SENS_SHAPE_ODDS = ((SENS_PROFILE_NONE, 25), (SENS_PROFILE_ONE, 50), (SENS_PROFILE_TWO, 25))
# ⚠ Every band below is expressed RELATIVE to BODY_SENS_NEUTRAL, and that is a correctness
# requirement rather than a convenience. They were absolute numbers written around a midpoint of
# 50, and when เจ้านาย moved ordinary to 20 the dull band (14-34) swallowed the ordinary band
# (8-32) whole while SENS_FROM_TEXT_LO=22 came to sit ABOVE ordinary — so a sheet reading
# "ด้านตรงนี้" would have made a point MORE sensitive than average. Tying them to the midpoint is
# what stops the next move of it from silently inverting them again.
SENS_BASE_SPREAD  = 8     # ordinary points wobble this far either side of neutral (12-28)
SENS_STANDOUT_LO, SENS_STANDOUT_HI = 72, 96      # …and a standout lands here
# A dull point must land BELOW the ordinary band, never overlapping it: "ด้าน" has to be legible
# as its own thing next to a body that is merely average.
SENS_DULL_LO = max(0, BODY_SENS_NEUTRAL - SENS_BASE_SPREAD - 10)          # 2
SENS_DULL_HI = max(SENS_DULL_LO + 1, BODY_SENS_NEUTRAL - SENS_BASE_SPREAD - 1)   # 11
# One point in six characters is DULL rather than merely ordinary — the study maps aversive spots
# as well as erogenous ones, and a body where nothing is ever a let-down is not a body.
SENS_DULL_CHANCE = 16

# What a character sheet has to say for a point to be set from the text rather than rolled. Thai
# first because that is what the sheets are written in; the English is for -EN campaigns.
SENS_TEXT_CUES = {
    "ear":      ("หู", "ติ่งหู", "ear", "earlobe"),
    "mouth":    ("ปาก", "ริมฝีปาก", "lips", "mouth"),
    "tongue":   ("ลิ้น", "tongue"),
    "skin":     ("ผิว", "ผิวหนัง", "ผิวบาง", "skin"),
    "chest":    ("หน้าอก", "อก", "เต้า", "breast", "chest", "bust"),
    "nipple":   ("หัวนม", "nipple"),
    "belly":    ("หน้าท้อง", "ท้อง", "เอว", "belly", "stomach", "waist"),
    "thigh":    ("ต้นขา", "โคนขา", "ขาอ่อน", "thigh"),
    # สองจุดนี้รับคำของทั้งสองเพศ เพราะคีย์เดียวกันหมายถึงอวัยวะที่เป็น homolog กัน (ดู BODY_SENS_POINTS)
    # ⚠ คำที่ใส่ได้ต้อง**เจาะจงพอ** — ภาษาไทยไม่เว้นวรรค คำอย่าง "หัว" หรือ "ปลาย" เดี่ยว ๆ จะไปแมตช์
    # "หัวใจ" กับ "ปลายนิ้ว" ในใบตัวละครทุกใบ ซึ่งเป็นกับดักเดียวกับที่ SENS_NEG_WORDS เจอมาแล้ว
    "gen_core": ("ช่องคลอด", "จุดซ่อนเร้น", "vagina", "pussy",
                 "องคชาต", "อัณฑะ", "ลำอวัยวะ", "penis", "shaft", "scrotum", "testicle"),
    "gen_tip":  ("คริตอริส", "คลิตอริส", "เม็ด", "clitoris", "clit",
                 "ปลายอวัยวะ", "หัวอวัยวะ", "glans"),
    "butt":     ("ก้น", "บั้นท้าย", "butt", "ass", "buttock"),
    "hip":      ("สะโพก", "hip"),
    "anus":     ("ทวาร", "รูทวาร", "anus", "anal"),
}
# Words near a cue that flip its meaning. Checked on the WHOLE field rather than a window, which is
# blunt on purpose: a sheet that says both "ไวที่หู" and "ไม่ชอบให้จับหู" is ambiguous, and the
# honest answer to ambiguity is to leave the point to the roll rather than to pick a side.
#
# 🔑 ORDER MATTERS, and it is not a style preference. Thai does not separate words, so "ไม่ชอบ"
# CONTAINS "ชอบ" and "ไม่ไว" contains "ไว" — testing for the positive first makes every negative
# sentence in the language read as both, which collapses to "ambiguous" and means the negative half
# of this feature could never once have fired. Measured: "ไม่ชอบให้จับก้นเลย ด้านมาก" came back as
# an ordinary roll. So negatives are found first and REMOVED from the text before positives are
# looked for. Same fault the Thai VOX measurement hit in July, in a new place.
SENS_NEG_WORDS = ("ไม่ไว", "ไม่ชอบ", "ไม่รู้สึก", "เกลียด", "ด้าน", "ชา",
                  "insensitive", "numb", "dislikes", "hates", "not sensitive")
SENS_POS_WORDS = ("ไว", "อ่อนไหว", "จุดอ่อน", "ชอบ", "sensitive", "ticklish", "likes", "loves")
SENS_FROM_TEXT_HI = 88     # what a sheet that says "ไวมากตรงนี้" is worth
SENS_FROM_TEXT_LO = max(0, SENS_DULL_LO + 2)   # …and what "ด้านตรงนี้" is worth — below ordinary,
                                               # tied to the dull band so it can never invert


def _sens_text_fields(prof: dict) -> str:
    """The parts of a character sheet that may legitimately describe a body's responses.

    `backstory` and `skills` are excluded on purpose — they are long, they mention body parts for
    unrelated reasons ("ยิงปืนแม่น", "หูดี" as in hearing), and a cue matched there is noise."""
    core = (prof or {}).get("core") or {}
    bits = [str(core.get("notes") or "")]
    for k in ("likes", "dislikes"):
        v = core.get(k)
        bits.append(" ".join(str(x) for x in v) if isinstance(v, list) else str(v or ""))
    ap = core.get("appearance")
    if isinstance(ap, dict):
        bits.append(str(ap.get("features") or ""))
    return " ".join(b for b in bits if b)


def roll_body_sens(npc_id: str, prof: dict = None, salt: str = "") -> tuple:
    """A character's thirteen points, once, for good. Returns (map, source).

    `source` is "bio" when the sheet decided at least one point, otherwise "roll" — recorded so a
    later reader can tell a body that was described from one that was invented, and so this never
    runs twice on the same character."""
    prof = prof or {}
    seed = int(hashlib.sha256(f"{salt}|{npc_id}".encode("utf-8")).hexdigest()[:12], 16)
    rng  = random.Random(seed)
    out, from_text = {}, {}

    text = _sens_text_fields(prof)
    if text:
        low = text.lower()
        for pt, cues in SENS_TEXT_CUES.items():
            if not any(c.lower() in low for c in cues):
                continue
            neg = any(w in low for w in SENS_NEG_WORDS)
            # …then look for a positive in what is LEFT once the negatives are taken out, so
            # "ไม่ชอบ" cannot also count as "ชอบ". See the note on SENS_NEG_WORDS.
            rest = low
            for w in SENS_NEG_WORDS:
                rest = rest.replace(w, " ")
            pos = any(w in rest for w in SENS_POS_WORDS)
            if neg and not pos:
                from_text[pt] = SENS_FROM_TEXT_LO
            elif pos and not neg:
                from_text[pt] = SENS_FROM_TEXT_HI
            # both or neither → ambiguous, leave it to the roll (see SENS_NEG_WORDS)

    # the shape of what is left
    roll, shape = rng.randint(1, 100), SENS_PROFILE_NONE
    acc = 0
    for name, odds in SENS_SHAPE_ODDS:
        acc += odds
        if roll <= acc:
            shape = name
            break
    free = [p for p in BODY_SENS_POINTS if p not in from_text]
    n_out = {SENS_PROFILE_NONE: 0, SENS_PROFILE_ONE: 1, SENS_PROFILE_TWO: 2}[shape]
    standouts = rng.sample(free, min(n_out, len(free))) if free else []
    dull = ""
    if free and rng.randint(1, 100) <= SENS_DULL_CHANCE:
        rest = [p for p in free if p not in standouts]
        if rest:
            dull = rng.choice(rest)

    for pt in BODY_SENS_POINTS:
        if pt in from_text:
            out[pt] = from_text[pt]
        elif pt in standouts:
            out[pt] = rng.randint(SENS_STANDOUT_LO, SENS_STANDOUT_HI)
        elif pt == dull:
            out[pt] = rng.randint(SENS_DULL_LO, SENS_DULL_HI)
        else:
            out[pt] = clamp(BODY_SENS_NEUTRAL
                            + rng.randint(-SENS_BASE_SPREAD, SENS_BASE_SPREAD))
    return out, ("bio" if from_text else "roll")


# ── เดาเพศจากใบตัวละคร (2026-08-14) ──────────────────────────────────────────────────────────
# ⚠ คำที่ใส่ได้ต้องเจาะจงพอที่จะไม่ไปโผล่กลางคำอื่น เพราะภาษาไทยไม่เว้นวรรค — นี่คือกับดักเดียวกับที่
# SENS_NEG_WORDS เจอมาแล้ว ("ไม่ชอบ" มี "ชอบ" อยู่ข้างใน) และรอบนี้อันตรายกว่า เพราะคำที่อยากใช้
# ที่สุดคือคำที่พังที่สุด: **"ชาย" อยู่ใน ชายหาด/ชายแดน/ชายเสื้อ · "แม่" อยู่ใน แม่น้ำ/แม่ทัพ/แม่เหล็ก ·
# "สาว" อยู่ใน สาวก · "เขา" อยู่ใน ภูเขา** ⇒ ทั้งสี่คำนี้จึงไม่มีอยู่ในลิสต์ มีแต่รูปที่ยาวพอจะปลอดภัย
_SEX_WORDS_F = ("ภรรยา", "เมีย", "แม่บ้าน", "พี่สาว", "น้องสาว", "ลูกสาว", "แม่ม่าย",
                "ผู้หญิง", "หญิงสาว", "นางสาว", "สาวใช้", "ราชินี", "เจ้าหญิง", "นักร้องหญิง",
                "แม่เลี้ยง", "แม่ยาย", "หลานสาว", "สะใภ้",
                "wife", "sister", "daughter", "mother", "queen", "princess",
                "woman", "female", "girl", "actress", "waitress",
                "stepmother", "stepsister", "granddaughter", "niece", "aunt")
_SEX_WORDS_M = ("สามี", "ผัว", "พี่ชาย", "น้องชาย", "ลูกชาย", "พ่อบ้าน",
                "ผู้ชาย", "ชายหนุ่ม", "หนุ่มน้อย", "กษัตริย์", "เจ้าชาย", "มกุฎราชกุมาร",
                "พ่อเลี้ยง", "พ่อตา", "หลานชาย", "ลูกเขย",
                "husband", "brother", "son", "father", "king", "prince",
                "man", "male", "boy", "actor",
                "stepfather", "stepbrother", "grandson", "nephew", "uncle")

def _sex_hit(hay: str, words) -> bool:
    """คำใดคำหนึ่งในลิสต์ปรากฏใน `hay` แบบที่นับได้จริงไหม.

    💥 คำอังกฤษต้องเทียบแบบมีขอบคำ ไม่งั้นมันคือกับดัก substring ตัวเดียวกับภาษาไทย และรอบนี้
    วัดจากใบจริงแล้วว่ามันยิงจริง ไม่ใช่ความกังวลลอย ๆ:
        · `man`  ⊂ **hu**man**  ⇒ "Federation of Human Nations" ทำให้รัฐมนตรีทั้งกระทรวงเป็นชาย
        · `male` ⊂ fe**male**   ⇒ คำที่ตั้งใจให้แปลว่าหญิง กลับจุดคำที่แปลว่าชายไปด้วย
        · `son`  ⊂ per**son** · `king` ⊂ wor**king** · `boy` ⊂ cow**boy**
    ภาษาไทยไม่มีขอบคำให้ยึด จึงต้องพึ่งความยาวของคำแทน — ลิสต์ข้างบนจึงไม่มีคำสั้นอย่าง
    "ชาย"/"แม่"/"สาว" อยู่เลย"""
    for w in words:
        w = w.lower()
        if w.isascii():
            if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", hay):
                return True
        elif w in hay:
            return True
    return False

def guess_sex(prof: dict) -> str:
    """เพศที่อ่านออกมาจากใบตัวละคร · "" เมื่ออ่านไม่ออก **หรือเมื่ออ่านได้ทั้งสองอย่าง**.

    อ่านเฉพาะช่องที่ระบุตัวตน (role/descriptor/aliases/notes) ไม่ใช่ทั้ง bio — ประวัติยาว ๆ พูดถึง
    พ่อแม่พี่น้องของคนอื่นเต็มไปหมด และคำว่า "สามี" ในประโยค "สามีของเธอตายไปแล้ว" บอกเพศของคน
    ที่ตายไปแล้ว ไม่ใช่ของเจ้าของใบ

    🔑 กำกวม = คืน "" ไม่ใช่เลือกข้าง — เหมือนที่ roll_body_sens ทำกับใบที่เขียนว่า "ไวที่หู" และ
    "ไม่ชอบให้จับหู" พร้อมกัน · การเดาผิดที่นี่แพงกว่าการไม่เดา เพราะมันจะไปโผล่เป็นอวัยวะบนจอ
    และไม่มีอะไรฟ้องนอกจากตาของเจ้านายเอง — ซึ่งเป็นวิธีที่บั๊กเดิมถูกจับได้พอดี"""
    core = (prof or {}).get("core") or {}
    ident = core.get("identity") if isinstance(core.get("identity"), dict) else {}
    # ถ้าใบมีช่องเพศตรง ๆ อยู่แล้ว (ใบที่คนเขียนเอง หรือรุ่นหลังของ Codex) ให้ช่องนั้นชนะทันที
    for src in (prof or {}, ident, core):
        for k in ("sex", "gender", "เพศ"):
            got = sex_of({"sex": (src or {}).get(k)})
            if got:
                return got
    # 🩸 `notes` ถูกตัดออกหลังวัดกับใบจริง 46 ใบ: เรนะ วอร์คเนอร์ (หญิง มีแมพผู้หญิงครบ) ถูกเดาเป็น
    # ชายเพราะประวัติของเธอมีคำว่า "ลูกชาย" — ซึ่งเป็น**ลูกของเธอ** ไม่ใช่ตัวเธอ · เหลือเฉพาะช่องที่
    # อธิบาย *เจ้าของใบ* เท่านั้น (role/descriptor/aliases) ⇒ "ลูกชายของกำนัน" ใน role ยังนับถูก
    # เพราะที่นั่นมันคือคำอธิบายตัวเขาเอง
    bits = [str(ident.get("role") or ""), str((prof or {}).get("descriptor") or "")]
    al = ident.get("aliases")
    bits.append(" ".join(str(x) for x in al) if isinstance(al, list) else str(al or ""))
    hay = " ".join(b for b in bits if b).lower()
    if not hay:
        return SEX_UNKNOWN
    f = _sex_hit(hay, _SEX_WORDS_F)
    m = _sex_hit(hay, _SEX_WORDS_M)
    if f == m:                      # ไม่เจอเลย หรือเจอทั้งสองฝั่ง — ทั้งคู่แปลว่า "ยังไม่รู้"
        return SEX_UNKNOWN
    return SEX_FEMALE if f else SEX_MALE

def ensure_sex(prof: dict) -> bool:
    """เติมเพศให้ใบที่ยังไม่มี ครั้งเดียว. คืน True เมื่อเขียนจริง.

    ยึดกับ `sex_src` แบบเดียวกับ body_sens_src — ไม่งั้นใบที่อ่านแล้ว *ไม่ออก* จะถูกอ่านซ้ำทุกเทิร์น
    ตลอดไป และที่แย่กว่านั้นคือเพศที่เจ้านายแก้ทับด้วยมือแล้วเปลี่ยนกลับเป็น "" จะถูกเครื่องเดาใส่ให้ใหม่
    ทับของที่คนเลือกไว้ ⇒ `sex_src: "manual"` คือของที่เครื่องห้ามแตะอีกเลย"""
    if not isinstance(prof, dict) or prof.get("sex_src"):
        return False
    got = guess_sex(prof)
    prof["sex"] = got
    prof["sex_src"] = "bio" if got else "unknown"
    return True

def ensure_body_sens(prof: dict, npc_id: str, salt: str = "") -> bool:
    """Roll this character's points if they have never been rolled. Returns True if it wrote.

    Keyed on `body_sens_src` rather than on the map being absent, because the v5 migrator seeded
    every existing character a neutral placeholder — without the marker there would be no way to
    tell "not rolled yet" from "rolled, and came out ordinary", and a character created before the
    roll existed would keep a flat sheet of 50s forever.

    This is also the answer for characters the story invented mid-campaign, who have no `core` at
    all: they simply take the second half of the rule (a plain roll) instead of the first. เรนะ has
    been played for 244 turns without a sheet — waiting for one would mean waiting forever."""
    if not isinstance(prof, dict) or prof.get("body_sens_src"):
        return False
    smap, src = roll_body_sens(npc_id, prof, salt)
    prof["body_sens"] = smap
    prof["body_sens_src"] = src
    return True

def body_sens_of(prof: dict) -> dict:
    """A character's thirteen points, normalized. An absent or partial map reads as ORDINARY —
    never as numb and never as maximally sensitive — the same defensive default npc_now takes."""
    got = (prof or {}).get("body_sens")
    out = dict(BODY_SENS_INIT)
    if isinstance(got, dict):
        for k, v in got.items():
            if k in out:
                try:    out[k] = clamp(int(v))
                except (TypeError, ValueError): pass
    return out

# ── Compliance: read off a 2-axis table, never stored, never asked of the model ──────────────
# The single most useful thing found while researching this (Free Cities): do not store "does this
# character go along with it". Store the two things that CAUSE it and read the answer off a grid.
# Their table is devotion × trust; ours is affection × fear, which is the same axis pair in our
# vocabulary. The payoff is that the same visible behaviour — complying — is a DIFFERENT state
# depending on why, and the engine knows which:
#     low affection + LOW fear  → resists (nothing is making them)
#     low affection + HIGH fear → complies out of fear — and that has a running price
#     high affection            → complies willingly
# It also closes the question "why does the AI forget that this character already said no": until
# now the model was the thing remembering. A value the model never holds is a value it cannot lose
# (arXiv 2505.10571 — LLMs provably cannot carry an unexpressed state across a long exchange).
REL_HI_AFF,  REL_LO_AFF  = 65, 35
REL_HI_FEAR, REL_LO_FEAR = 60, 30
# (REL_NEUTRAL moved up beside CONSENT_LABELS in v5 — REL_DEEP_INIT reads it now.)
COMPLY_WILLING, COMPLY_LEANING, COMPLY_CONFLICT = "เต็มใจ", "เอนเข้าหา", "ขัดแย้งในใจ"
COMPLY_NORMAL,  COMPLY_GUARDED, COMPLY_RELUCTANT = "ปกติ", "ระวังตัว", "จำใจ"
COMPLY_DEFIANT, COMPLY_TENSE,   COMPLY_FEAR      = "ขัดขืน", "ตึงเครียด", "ยอมเพราะกลัว"
COMPLY_REFUSED = "ไม่ยอม"
# Complying for the WRONG reason is not free — these cells bleed the bond every turn they last.
# จำใจ joined them 2026-08-02 (เจ้านายเคาะ): it is the MIDDLE of the fear>=60 column and the cells
# on either side of it were both being billed, so a character who felt nothing much either way and
# went along because they were frightened was the one case coercion came for free. Being coerced
# while neutral is still being coerced — the whole column costs the same now.
COMPLY_COSTLY  = frozenset({COMPLY_CONFLICT, COMPLY_FEAR, COMPLY_RELUCTANT})
# …and these two mean the character is not going along with it at all.
COMPLY_BLOCKING = frozenset({COMPLY_REFUSED, COMPLY_DEFIANT})

def compliance_of(rel: dict) -> str:
    """Where this character stands, derived fresh every read. A recorded refusal outranks the
    table entirely: `consent: ไม่ยอม` is a LOCK, not one more input to be re-weighed."""
    rel = rel or {}
    if str(rel.get("consent") or "").strip() == COMPLY_REFUSED:
        return COMPLY_REFUSED
    try:    aff = int(rel.get("affection", REL_NEUTRAL))
    except (TypeError, ValueError): aff = REL_NEUTRAL
    try:    fear = int(rel.get("fear", 0))
    except (TypeError, ValueError): fear = 0
    hi_f, lo_f = fear >= REL_HI_FEAR, fear < REL_LO_FEAR
    if aff >= REL_HI_AFF:
        return COMPLY_CONFLICT if hi_f else (COMPLY_WILLING if lo_f else COMPLY_LEANING)
    if aff < REL_LO_AFF:
        return COMPLY_FEAR if hi_f else (COMPLY_DEFIANT if lo_f else COMPLY_TENSE)
    return COMPLY_RELUCTANT if hi_f else (COMPLY_NORMAL if lo_f else COMPLY_GUARDED)

# Labels the model may send for the deep fields. It never sends a number: measured on our own
# model, numeric slots come back unusable (action_minutes 0/22, plan_step None 14/14) while label
# slots come back right (action_scale 22/22). BetterSimTracker reached the same conclusion from
# the other direction and had to cap how far a model's number may jump per message.
REL_MOVES = {"ขึ้นมาก": 12, "ขึ้น": 6, "คงที่": 0, "ลง": -6, "ลงมาก": -12,
             "up_strong": 12, "up": 6, "hold": 0, "down": -6, "down_strong": -12}
# Fear gets its own step size (เจ้านายเคาะ 2026-08-02). Same labels, roughly double the stride, and
# the reason is that one table was quietly serving two axes whose natural time-scales are nothing
# alike. REL_MOVES was sized for DESIRE, which has to climb through four stage floors (20/40/60/80)
# across a whole relationship — slow is correct there. Fear has no floors, only the single line at
# REL_HI_FEAR=60 where the price of forcing starts being charged, and fear is acute: it arrives at
# the moment a weapon comes up, not over ten turns of it. At the shared stride, reaching that line
# needed 10 consecutive ขึ้น (or 5 ขึ้นมาก) with nothing softening in between, inside one scene,
# because FEAR_DECAY_PER_DAY only fades it a point a day. Measured live over the npclabels round:
# gun to the head → pressed harder → an apology gave 0→6→12→6, so it oscillated in 0-20 and the
# whole fear>=60 column of the compliance table was unreachable in real play.
#
# Deliberately symmetric: ลง/ลงมาก scale with it, so an apology can still undo what a threat did.
# And the compliance THRESHOLDS are untouched — moving those would have redrawn the meaning of all
# nine cells and squeezed the middle band (30-59) to nothing, which is fixing the wrong end.
FEAR_MOVES = {"ขึ้นมาก": 25, "ขึ้น": 12, "คงที่": 0, "ลง": -12, "ลงมาก": -25,
              "up_strong": 25, "up": 12, "hold": 0, "down": -12, "down_strong": -25}
# …and trust/affection get theirs (เจ้านายเคาะ 2026-08-04). Same argument as FEAR_MOVES above,
# pointed the other way: REL_MOVES is sized for DESIRE, and desire is the axis that is SUPPOSED to
# climb a whole relationship's worth in a scene or two. Trust and fondness are the two axes
# NpcLabels.txt itself calls "the slowest in the system" — and they were the last two still riding
# desire's stride, so the prompt's own description of them was the one thing the arithmetic
# contradicted.
#
# Measured on the real save `Zombie Apocalypse` (T1-33): a stranger met in a kitchen reached
# trust 100 / affection 100 at turn 16 — one hour and twenty-eight minutes of IN-GAME time. The
# stride is only half the story though; the other half is that the second pass reports a move on
# most turns (trust_move and affection_move came back IDENTICAL on 29 of 30 rows), and no fixed
# stride survives that, because a fixed stride is LINEAR and turns are unbounded. Which is why
# the brake below matters more than the numbers here.
# DELIBERATELY ASYMMETRIC, and the asymmetry is the design, not a rounding convenience: only the
# UPWARD half is slowed. The downward half keeps REL_MOVES' original stride untouched, because
# every downward behaviour in the system was tuned against it and is load-bearing — the price of
# forcing, and the affection<35 column of the compliance table, which the npclabels round had to
# go and rescue once already after the fear>=60 column turned out to be unreachable in real play.
# Slowing losses too would have re-created that exact bug on the other axis: measured, four cruel
# turns stopped moving a bond out of the willing cell at all. Trust is hard to earn and ordinary
# to lose; that sentence is now literally what this table says.
# 2026-08-09: the up half was going to go BACK to REL_MOVES' 12/6 when the XP pool took over the
# braking, on the reasoning that a halved stride plus a brake was paying twice for one effect.
# The replay in bond_brake_test B7 said otherwise and it is the only real-data anchor here: with
# 12/6, Zombie Apocalypse's own T1-33 label rows land พอล at trust 86 — and his Bond.json describes
# a man who sheltered the PC, not one who is worshipped. At the shipped 8/4 the same rows land 79,
# inside the window that campaign's own text implies. The stride stays. The pool is the ceiling
# fix; it was never the pacing fix, and the pacing was already measured once.
BOND_MOVES = {"ขึ้นมาก": 8, "ขึ้น": 4, "คงที่": 0, "ลง": -6, "ลงมาก": -12,
              "up_strong": 8, "up": 4, "hold": 0, "down": -6, "down_strong": -12}
# How much headroom still buys a FULL stride. Past that the step shrinks in proportion to what is
# left, so the climb is asymptotic instead of linear: ordinary warmth ("ขึ้น") tops out around 88,
# and only something a person would remember ("ขึ้นมาก") reaches ~94. 100 stops being a number
# repetition can reach at all, which is the point — it is supposed to mean devotion, not tenure.
BOND_BRAKE_SPAN = 50
# Affection is slower again (เจ้านาย: "ไว้ใจยังพอว่าเพราะมีนิสัย แต่ผูกพันมาจากไหนเยอะแยะ"). Trust is
# earned by things visible in a single turn — a promise kept, honesty when a lie was easier — so a
# turn can legitimately settle it. Fondness is made of accumulated hours, and no one turn contains
# those. This also blunts the lockstep above without another rule the model can ignore: when both
# labels arrive identical, the two fields no longer move identically.
BOND_FIELD_SCALE = {"affection": 0.6}

def bond_step(cur: int, delta: float) -> int:
    """One step on a 0-100 bond axis, braked on the way UP only. Returns the NEW value.

    Going up: the closer a value already is to 100, the less a step is worth — so the same label
    that moves a stranger four points moves a devoted friend one, and eventually none. A step
    worth less than a whole point is worth NOTHING and is not rounded up; rounding up would
    restore the linear climb through the back door and with it the whole bug.

    Going down: nothing at all happens here. A loss lands at full stride from any value, which is
    what makes this a curve rather than a ratchet — a betrayal at 90 has to cost 90-worth.

    ⚠ RETIRED as the live path on 2026-08-09 — see the XP-pool block below, which replaces it and
    fixes the flaw documented in the paragraph above ("worth NOTHING and is not rounded up"). It
    stays because `pool_mode` off must be a true revert to the behaviour every existing save was
    played under, not an approximation of it."""
    try:    cur = int(cur)
    except (TypeError, ValueError): cur = REL_NEUTRAL
    if not delta:
        return clamp(cur)
    if delta < 0:
        return clamp(cur + int(delta))                # losses are never slowed — see BOND_MOVES
    eff = delta * min(1.0, max(0, 100 - cur) / float(BOND_BRAKE_SPAN))
    return clamp(cur + int(eff))                      # truncate — never round a fraction up

# ════════════════════════════════════════════════════════════════════════════════════════════
#  กระปุก XP — เจ้านายออกแบบ 2026-08-09
#  "ยิ่งค่าสูงเท่าไหร่ ค่ายิ่งเพิ่มยากเท่านั้น … เหมือนเกม RPG ยิ่งเลเวลสูง XP แม็กจะเพิ่มขึ้นเท่าตัวทุกครั้ง"
# ════════════════════════════════════════════════════════════════════════════════════════════
# The difference between this and the brake above is one line long and decides whether a value can
# reach its own ceiling: a brake makes each STEP smaller, and a step worth less than a whole point
# is discarded — so past a certain value the axis is frozen no matter what the story does. A pool
# keeps the step the same size and makes each POINT cost more, banking whatever does not yet add
# up. Nothing is ever discarded; the climb only slows.
#
# That difference is not theoretical here. Measured on the real saves 2026-08-09 (P0.1, 694 logged
# turns): the ONLY upward label the model has ever sent is `ขึ้น` — `ขึ้นมาก` arrived 0 times,
# across every lane and every campaign. With the brake, `ขึ้น` on a bond at 88 computes to
# 0.96 → int() → 0, so trust and affection have been mathematically frozen at 88 for every save we
# have, and the design note claiming "ขึ้นมาก reaches ~94" described a label that does not occur.
#
# Cost shape: the climb from a lane's OWN starting value to 100 is quartered, and each quarter
# costs double the one before. Quartering per-lane rather than in fixed 20-point bands is what lets
# one table serve axes that start at 0 (desire) and at 50 (the bond axes) without the latter
# beginning life already two bands up.
POOL_SHAPE = (1, 2, 4, 8)
# Which lanes accumulate, and where each one's climb starts. The rule for membership is whether
# the value represents something BUILT UP over a relationship, not something felt right now.
#
# ⛔ `fear`, `shame` and `resentment` are deliberately absent, and this is the one exclusion that
# has already been paid for once: FEAR_MOVES exists because fear needed a BIGGER stride to be
# reachable at all — measured, the whole fear≥60 column of the compliance table was unreachable in
# real play until 2026-08-02. Putting an escalating cost on an acute axis re-creates that bug on
# purpose. Fear arrives when a weapon comes up and fades on its own; it is not an achievement.
POOL_LANES = {"desire": 0, "trust": REL_NEUTRAL, "affection": REL_NEUTRAL, "liking": REL_NEUTRAL,
              "submission": 0, "mindbreak": 0, "corruption": 0}
POOL_MAX = 100

def pool_mode(cfg: dict) -> bool:
    """Is the pool the live path? Per campaign, read fresh each turn, default ON.

    Off is a true revert rather than a softer curve: `bond_step` is still there and the stored
    pools are simply not consulted, so a campaign switched back behaves exactly as it did before
    this existed. That matters more than usual this round, because the bond DECAY floor shipped
    one day earlier (2026-08-08) and has not yet been through real play — two untested mechanics
    on the same axis with no way to separate them is how a round ends unable to say which one did
    what."""
    v = (cfg or {}).get("stat_pool", True)
    return not (v is False or str(v).strip().lower() in ("false", "0", "off", "no"))

def pool_cost(start: int, value: int) -> int:
    """What the NEXT whole point costs, in stride-points, for a lane climbing from `start`.

    Reads the band off the value being left behind, not the one being entered, so the price of a
    point is fixed at the moment it is bought."""
    span = POOL_MAX - int(start)
    if span <= 0:
        return POOL_SHAPE[-1]
    q = span / float(len(POOL_SHAPE))
    idx = int((int(value) - int(start)) // q) if q else 0
    return POOL_SHAPE[max(0, min(len(POOL_SHAPE) - 1, idx))]

def pool_gain(pools: dict, lane: str, cur, delta: float, start: int = 0) -> int:
    """One move on a pooled lane. Returns the NEW value; `pools` is updated in place.

    Up: the stride is banked and spent on whole points at the going rate, so a turn worth less
    than a point is never lost — it is progress toward the next one. Down: full stride at once,
    exactly as before, AND the pool is emptied. Losing the banked progress is the part that makes
    a setback a setback; keeping it would let a relationship be walked down and back up for free.

    The pool is capped at the price of the next point. Without that, a lane sitting at 100 for a
    hundred turns banks a fortune that pays for an instant re-climb the moment it drops."""
    try:    cur = int(cur)
    except (TypeError, ValueError): cur = int(start)
    if not delta:
        return clamp(cur)
    if not isinstance(pools, dict):               # a hand-edited save must not crash a turn
        pools = {}
    if delta < 0:
        pools[lane] = 0.0
        return clamp(cur + int(delta))
    try:    bank = float(pools.get(lane, 0.0) or 0.0)
    except (TypeError, ValueError): bank = 0.0
    bank += float(delta)
    while cur < POOL_MAX:
        price = pool_cost(start, cur)
        if bank < price:
            break
        bank -= price
        cur += 1
    pools[lane] = min(bank, float(pool_cost(start, cur)))
    return clamp(cur)

def _pool_pct(rel: dict) -> dict:
    """{lane: 0-100} — how much of the NEXT point each pooled axis has already banked.

    A lane with an empty bank is omitted rather than sent as 0: on a screen "0%" and "this axis
    has never moved" look identical, and only one of them is worth a row."""
    out = {}
    pools = (rel or {}).get("pools")
    if not isinstance(pools, dict):
        return out
    for lane, start in POOL_LANES.items():
        try:    bank = float(pools.get(lane, 0.0) or 0.0)
        except (TypeError, ValueError): continue
        if bank <= 0:
            continue
        try:    cur = int((rel or {}).get(lane, start))
        except (TypeError, ValueError): cur = start
        price = pool_cost(start, cur)
        out[lane] = int(min(100, bank * 100 // price))
    return out

def pools_of(store: dict) -> dict:
    """The pool block, created on first use. Sparse: a lane that has never moved has no key."""
    p = (store or {}).get("pools")
    if not isinstance(p, dict):
        p = {}
        if isinstance(store, dict):
            store["pools"] = p
    return p

# ── Step tables for the v5 axes (P3, 2026-08-08) ─────────────────────────────────────────────
# Each gets its own stride for the same reason fear and trust needed theirs: one shared table was
# quietly serving axes whose natural time-scales are nothing alike, and the axis that lost was
# always the one the table was not sized for.
#
# ความชอบ — faster than trust and unbraked. Enjoying someone's company is the quickest of these to
# form and to lose (a charming stranger is liked within a scene; a tedious ally is trusted and not
# enjoyed), so it takes desire's stride rather than the bond curve. This is also the axis that
# stops `liking` from becoming a second copy of `affection`: fondness is braked and slow, liking is
# not, so identical labels from the model no longer produce identical numbers.
LIKING_MOVES = REL_MOVES
# ความละอาย — acute, like fear, and for the same reason: shame arrives at the moment of exposure,
# not over ten turns of it. Raana keeps its Humiliation on a 0-15 scale that resets daily; ours is
# 0-100 and fades instead (SHAME_DECAY_PER_DAY), which is the same statement in our units.
SHAME_MOVES = FEAR_MOVES
# ยอมจำนน — slower than liking, faster than trust. Yielding accumulates over a relationship, and
# unlike the bond axes it has no brake: the top of this scale is supposed to be reachable.
SUBMIT_MOVES = {"ขึ้นมาก": 10, "ขึ้น": 5, "คงที่": 0, "ลง": -5, "ลงมาก": -10,
                "up_strong": 10, "up": 5, "hold": 0, "down": -5, "down_strong": -10}
# ความเสื่อม — the slowest thing in the system, and deliberately asymmetric the OTHER way to the
# bond axes: what a person is willing to want shifts by inches and comes back by less. Raana's
# Corruption spans ten named bands across a whole playthrough; nothing here should cross one in an
# evening.
#
# 🔑🔑 ขาขึ้นเป็นสองเท่าเมื่อ 2026-09-26 (เจ้านายสั่ง: *"ปรับให้ความเสื่อมขึ้นง่ายขึ้นด้วย"*) และ
# นี่คือ **รูปเดียวกับ FEAR_MOVES เป๊ะ** — ก้าวที่เล็กเกินไปทำให้ทั้งคอลัมน์บนของตารางเอื้อมไม่ถึง
# ในการเล่นจริง. วัดแล้วก่อนเปลี่ยน (`tests/corruption_lane_measure.py`, 2026-09-26):
#   · 11 แคมเปญโหมดผู้ใหญ่ · >1,700 เทิร์น · **ไม่มีใครเคยแตะ 60 เลยสักตัว** สูงสุดทั้งเครื่อง = 42
#   · อัตรา `ขึ้น` ที่ดีที่สุดที่เคยวัดได้ = **11.0% ของเทิร์น** (`ไปไหนดี (copy)`) ⇒ 200 เทิร์น
#     ผลิตป้ายได้ ~21 ครั้ง ซึ่งที่ก้าว 3 พาไปได้ถึง 43 — ตรงกับ 42 ที่อยู่บนดิสก์จริง
#   · ที่ก้าว 4 ป้ายจำนวนเท่าเดิมพาไปถึง 53 · ที่อัตรา 15% พาไปถึง **61**
#
# 🔑🔑 ทำไม 4 ไม่ใช่ 6 — **เพดานนี้ไม่ได้ตั้งเอง มันมีเทสเฝ้าอยู่**: `npc_axes_test` D5b บังคับว่า
# ก้าวของความเสื่อมต้องน้อยกว่า `SUBMIT_MOVES["ขึ้น"]` (5) เสมอ เพราะเจตนาที่เคาะไว้คือ
# *"คนเปลี่ยนช้ากว่าคนตอบสนอง"*. ร่างแรกของรอบนี้ตั้ง 6 แล้วล้มข้อนั้น — และการแก้เทสให้ผ่าน
# คือการล้มเจตนาที่เคยถูกเคาะแล้วโดยไม่มีใครเคาะใหม่ ⇒ 4 คือค่าที่ *สูงที่สุด* ที่ยังเคารพมัน
# ⇒ ความสำเร็จของรอบนี้จึงขึ้นกับ **ตัวป้อน** (พรอมต์ที่แก้พร้อมกัน) ไม่ใช่ราคาอย่างเดียว ซึ่ง
#   ตรงกับที่ย่อหน้าข้างล่างเตือนไว้เองว่า *"เพิ่มทีละหนึ่ง และวัดจากล็อกจริง"*
# 📌 ถ้าเล่นจริงแล้วอัตราป้ายยังไม่ถึง ~15% ของเทิร์น ให้กลับมาคุยเรื่องเลขนี้ — อย่าขยับเงียบ ๆ
#
# 🩸🩸 ขาลง **คงเดิม** ไม่ใช่เพราะลืม — และเหตุผลคือสิ่งที่เพิ่งวัดเจอ: ความอสมมาตรที่คอมเมนต์
# ข้างบนประกาศไว้ (*"comes back by less"*) **ไม่เคยเป็นจริงในเลขคณิตเลย** เพราะขาขึ้นเดินผ่าน
# `pool_gain` (จ่ายราคาต่อแต้ม) แต่ขาลงไม่ผ่าน — `pool_gain` คืน `cur + delta` เต็มก้าวทันที
# แล้วล้างกระปุกทิ้ง. ที่ค่า 50-74 แต้มหนึ่งราคา 4 ⇒ `ขึ้น` +3 เคยได้ไม่ถึงแต้ม ขณะที่ `ลง` −2
# ได้ −2 แต้มเต็ม ⇒ **ขาลงแรงกว่าขาขึ้นราวสามเท่า ตรงข้ามกับที่เขียนไว้**. ไม่มีใครเห็นมาก่อน
# เพราะโมเดลไม่เคยส่ง `ลง` เลยสักครั้งใน 1,700 เทิร์น (มันเพิ่งมีนิยามในพรอมต์วันนี้).
# ⇒ การขยับขาขึ้นอย่างเดียวจึงไม่ใช่การทำให้อสมมาตรแรงขึ้น แต่เป็นการทำให้มันกลับมา *ใกล้*
#   สิ่งที่บรรทัดบนสุดอ้างว่าทำอยู่ · ⚠️ ถ้าวันหนึ่งขาลงถูกพาเข้ากระปุกด้วย ต้องกลับมาอ่านย่อหน้านี้
CORRUPT_MOVES = {"ขึ้นมาก": 8, "ขึ้น": 4, "คงที่": 0, "ลง": -2, "ลงมาก": -4,
                 "up_strong": 8, "up": 4, "hold": 0, "down": -2, "down_strong": -4}
# ใจแตก — rare, heavy, and hard to walk back. Both reference systems treat this not as its own
# meter but as the far end of one (Raana's Willpower bottoming out at "Drone", DoL's Trauma ≥400
# turning controlled traits uncontrolled), and both leave a way back. So: big steps up, small steps
# down, and never a rung that cannot be climbed out of.
MINDBREAK_MOVES = {"ขึ้นมาก": 20, "ขึ้น": 8, "คงที่": 0, "ลง": -3, "ลงมาก": -6,
                   "up_strong": 20, "up": 8, "hold": 0, "down": -3, "down_strong": -6}

# Fields _apply_rel_deep moves by label: (label key, value when the field is absent, step table).
# desire/fear/resentment start at nothing; trust/affection start at the neutral-stranger baseline,
# and getting that default wrong would read an untouched bond as hatred the first time it moves.
REL_LABEL_FIELDS = {"desire":    ("desire_move",    0,           REL_MOVES),
                    "fear":      ("fear_move",      0,           FEAR_MOVES),
                    "trust":     ("trust_move",     REL_NEUTRAL, BOND_MOVES),
                    "affection": ("affection_move", REL_NEUTRAL, BOND_MOVES),
                    # v5. `liking` starts neutral with the other person-axes; the rest start at
                    # nothing. See REL_NEUTRAL_START.
                    "liking":     ("liking_move",     REL_NEUTRAL, LIKING_MOVES),
                    "submission": ("submission_move", 0,           SUBMIT_MOVES),
                    "shame":      ("shame_move",      0,           SHAME_MOVES),
                    "mindbreak":  ("mindbreak_move",  0,           MINDBREAK_MOVES),
                    # ความเสื่อม — เปิดใช้ 2026-08-14 (เจ้านายสั่ง) หลังพบว่าเหตุผลที่ปิดมันไว้
                    # ถูกวัดในสภาพที่ผิด · ดูบล็อกข้างล่าง
                    "corruption": ("corruption_move", 0,           CORRUPT_MOVES)}
# 🔄 `corruption` เคยถูกกันออกจากตารางนี้โดยตั้งใจ และเหตุผลเดิมเขียนไว้ว่า "วัดแล้ว 2 ครั้งว่าโมเดล
# ไม่ยอมส่ง": `exp_deviancy` ถูกเอ่ยถึง 0 ครั้งใน 175 เทิร์น และโพรบรอบ 2 เมื่อ 2026-08-08 ได้
# `corruption_move` กลับมา 0 ครั้งจาก 18 ขณะที่อีกสี่ฟิลด์ใหม่มาครบ
#
# 🔑🔑 แต่ 2026-08-14 พบว่า **ไม่มีใครเคยบอกโมเดลว่าฟิลด์นี้มีอยู่** — grep `corruption` ทั้ง
# `Prompts/` ได้ **0 บรรทัด** ทั้งใน [FIELDS_V5] และในสคีมา [OUTPUT] ⇒ ที่วัดได้ 0/18 นั้นวัดถูก
# แต่มันบอกแค่ว่า "โมเดลไม่ส่งฟิลด์ที่ไม่มีใครขอ" ซึ่งเป็นคนละข้อสรุปกับ "โมเดลส่งไม่ได้"
# ⇒ ทรงเดียวกับ `met_minutes` และ `brief.reminder` เป๊ะ: มีคนอ่าน ไม่มีคนเขียน — และรอบนี้หนักกว่า
# เพราะข้อสรุปที่ผิดถูกจดไว้เป็นเหตุผลไม่ให้ใครไปแตะมันอีก
# ⚠️ ราคาที่ยังต้องเฝ้า: การเพิ่มฟิลด์พร้อมกันหลายตัวเคยทำให้ของเดิมส่งมาน้อยลง ~15% —
# รอบนี้เพิ่มทีละหนึ่ง และวัดจากล็อกจริงหลังเจ้านายเล่น

# Daily drift for the v5 axes, applied in tick_bonds beside fear/resentment.
SHAME_DECAY_PER_DAY  = 2   # acute and self-limiting — a humiliation nobody renews stops stinging
SUBMIT_DECAY_PER_DAY = 1   # …and a will left alone comes back, which is what makes it a state
# corruption and mindbreak do NOT decay: one is a change in what a person wants, the other is
# damage. Both are supposed to be things the story has to undo on purpose.
# Raana's shape, in our units: a day that ENDS with shame maxed costs a point of resilience.
# Their rule is "Humiliation at 15+ at end of day → Willpower −1, regardless of anything else";
# ours pushes the same direction with the axis we actually have. It is the one cross-link here,
# and it is what stops shame from being a number that only ever describes itself.
SHAME_BREAKS_AT      = 80
SHAME_TO_MINDBREAK   = 1

# ── ยอมจำนน/ละอาย ที่เครื่องเป็นคนบวกเอง (2026-08-14, เจ้านายชี้) ────────────────────────────
# เจ้านาย: "ค่ายอมจำนนตอนเล่นไม่ขึ้นเลย มันควรตอบสนองกรณีทำโดยไม่เต็มใจพร้อมกับหวาดกลัว …
#           ความละอายได้หลายทาง ทั้งการทำสิ่งที่รู้ว่ามันผิดแต่ก็ทำต่อไป ทั้งที่โดนบังคับหรือเต็มใจ"
#
# 🔑🔑 ทำไมเครื่องต้องเป็นคนบวก ไม่ใช่รอโมเดลสังเกตเอง: compliance_of() คำนวณจาก affection × fear
# อยู่แล้วทุกเทิร์น และ COMPLY_COSTLY คือช่อง "ไปกับมันแต่ไม่เต็มใจ" ตรงตัว — เครื่อง**รู้อยู่แล้ว**
# ว่าเทิร์นนี้มีการกระทำเกิดขึ้นกับคนที่อยู่ในช่องนั้น การฝากให้โมเดลรายงานสิ่งที่เครื่องคำนวณเองได้
# คือความผิดพลาดเดียวกับที่ `tick_events` เคยทำ (บีตถึงกำหนดแล้วรอให้ตัวตรวจอาสาเล่าเอง = หายทั้ง 2/2)
# ⇒ ของที่เครื่องรู้ เครื่องต้องเป็นคนพูด
#
# ⚖️ ก้าวเล็กกว่าป้ายของโมเดลมาก (2 ต่อ 5 ของ SUBMIT_MOVES["ขึ้น"]) และนั่นตั้งใจ: ทั้งสองทาง
# วัดคนละอย่าง — โมเดลรายงาน *สิ่งที่เห็นในฉาก* ส่วนนี่คือ *ข้อเท็จจริงเชิงโครงสร้าง* ว่าร่างกาย
# ถูกใช้ทั้งที่เจ้าตัวไม่ได้เต็มใจ เทิร์นที่มาพร้อมกันทั้งคู่จึงควรขยับมากกว่าเทิร์นที่มีอย่างเดียว
# ไม่ใช่การนับซ้ำ · เทส I-group ล็อกเพดานต่อเทิร์นไว้แล้วเพื่อกันไม่ให้มันกลายเป็นทางลัดขึ้น 100
COERCED_SUBMIT_GAIN = 2
COERCED_SHAME_GAIN  = 2
# เพดานที่เครื่องบวกได้เองต่อเทิร์น รวมทุกลู่ — กันเทิร์นที่นับหลายท่าพร้อมกันไม่ให้กลายเป็นก้าวใหญ่
COERCED_TURN_CAP    = 2

def coerced_gain(rel: dict) -> tuple:
    """(ยอมจำนน, ละอาย) ที่เทิร์นนี้ควรบวกให้ตัวละครตัวนี้ เพราะมีอะไรเกิดขึ้นทั้งที่เธอไม่ได้เต็มใจ.

    คืน (0, 0) เมื่อเธอเต็มใจ — และนั่นคือครึ่งที่สำคัญกว่า: ฉากที่ยินยอมต้องไม่จ่ายอะไรเลย
    ไม่งั้นลู่นี้จะกลายเป็นตัวนับความใกล้ชิด แทนที่จะเป็นตัวนับการถูกบังคับ

    `ไม่ยอม` (COMPLY_REFUSED) ไม่ได้อยู่ใน COMPLY_COSTLY โดยตั้งใจ — มันคือการล็อกว่า *ไม่เกิดขึ้น*
    ถ้าเรื่องเดินไปจนมี act จริงทั้งที่ล็อกอยู่ นั่นเป็นเรื่องที่ NPC_REFUSED cue ต้องจัดการ
    ไม่ใช่เรื่องที่จะมาบวกแต้มให้เงียบ ๆ ตรงนี้"""
    if compliance_of(rel or {}) not in COMPLY_COSTLY:
        return 0, 0
    return COERCED_SUBMIT_GAIN, COERCED_SHAME_GAIN
