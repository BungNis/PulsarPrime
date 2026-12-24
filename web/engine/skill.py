"""Skill seeds, voice status, PC timbre

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import jsonify
from flask import request
from pathlib import Path
import hashlib
import random
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ── ยามชื่อสถานะตัวที่สาม (ดู STATUS_BANDS · statusen 2026-08-09) ─────────────────────────────
def _assert_status_names_free():
    """No band or composite may share a string with any label the model SENDS BACK.

    Why it is an import-time assertion and not a test: a collision is invisible in play. The bar
    would simply carry a word twice, once computed by the engine and once reported by the model,
    and the only symptom is prose that acts on a state nobody set. `ยอมเพราะกลัว` was exactly this
    — a STATUS_COMBOS name and COMPLY_FEAR at once — and it shipped unnoticed from 2026-08-08 to
    2026-08-09 with every test green throughout.

    ⚠️ IT LIVES AT THE BOTTOM OF THE FILE, and that is load-bearing rather than untidy. Several
    tests read this module as TEXT and exec a slice of it in a namespace of their own
    (exp_gate_test takes `EXP_TRACKS` → `def arousal_step`; worn_ban_test takes another). Anything
    inside such a slice runs there too, where none of the tables it reads exist. The first draft
    sat just after EXP_DEMAND and broke exp_gate_test twice over — first a NameError, then, once
    only the call was moved, a SyntaxError from a docstring cut in half. The tail belongs to no
    slice, so nothing here can be executed out of context."""
    reserved = set(H.REL_MOVES) | set(H.BOND_MOVES) | set(H.LIKING_MOVES) | set(H.EXP_DEMAND)
    reserved |= set(H.STAGE_MOVES) | set(H.CONSENT_LABELS) | set(H.REL_STAGES)
    reserved |= {H.COMPLY_WILLING, H.COMPLY_LEANING, H.COMPLY_CONFLICT, H.COMPLY_NORMAL, H.COMPLY_GUARDED,
                 H.COMPLY_RELUCTANT, H.COMPLY_DEFIANT, H.COMPLY_TENSE, H.COMPLY_FEAR, H.COMPLY_REFUSED}
    for name, where in H.STATUS_ALL_NAMES.items():
        assert name not in reserved, f"ชื่อสถานะชนกับคำที่โมเดลส่งกลับ: {name!r} ({where})"


_assert_status_names_free()


# ════════════════════════════════════════════════════════════════════════════════════════════
#  ความชำนาญ — skill, 2026-08-09 (P3)  ·  เจ้านายเคาะ: "อยากให้เพิ่มค่าความชำนาญ"
# ════════════════════════════════════════════════════════════════════════════════════════════
# 🔑 THE ONE AXIS THAT COSTS THE MODEL NOTHING. Every other value added in v5 needs a `*_move`
# label back from the Auditor, and adding five at once measurably cost the existing fields ~15% of
# their delivery. This one is arithmetic over a ledger the engine ALREADY fills on its own, so it
# asks the Auditor for nothing, cannot be under-reported, and has real data in the saves today —
# 366 rows of it — while `liking`/`submission`/`shame`/`mindbreak` still have no key anywhere.
#
# It is her side of the ledger, `r`. ACT_SIDES is written from the PC's point of view — `g` is what
# the PC did, `r` is what was done TO the PC — so `r` is the count of turns SHE was the one acting.
# เจ้านายเคาะ "ทางเดียว": skill is what a person can DO, never what has been done to them.
#
# ── THE NUMBERS COME FROM THE LOGS, and they are small ─────────────────────────────────────
# Her highest count across every real save, after 244 turns of the most intimate campaign, is 14
# (`mouth`, and the same 14 in the second campaign). The table this replaces read 1/5/15/40, so its
# third band had never been reached by anyone and its top band was three times beyond the ceiling of
# real play — the same disease as the `ขึ้นมาก` label that never arrived once in 694 turns.
#
# เจ้านายเคาะ the anchor directly: *"ชำนาญ หายากไปเลยเจอได้น้อย แม้แต่กับคนแต่งงานแล้วก็นับได้แค่ว่า
# มีทักษะเฉยๆ"* — so `assured` is where a married character sits, and `expert` is above everything
# ordinary play produces.
SKILL_BANDS = (
    (60, "expert",       "ชำนาญ"),
    (30, "accomplished", "เชี่ยวชาญ"),
    (15, "assured",      "มีทักษะ"),      # ⬅ คนแต่งงานแล้วอยู่แถวนี้ (เจ้านายกำหนด)
    (7,  "practised",    "ทำเป็น"),       # ⬅ แคมเปญยาวสุดวันนี้ (14) อยู่แถวนี้
    (3,  "learning",     "เริ่มจับทาง"),
    (1,  "fumbling",     "หัดใหม่"),
)
# 🔒 WHAT MAKES `expert` RARE IS NOT THE NUMBER. A seed can never reach the top band: a sheet may
# describe a lifetime and still only buy `accomplished`. The last band exists solely to be earned in
# play, which makes it rare BY CONSTRUCTION rather than by picking a threshold nobody reaches — the
# mistake this whole table is a correction of.
SKILL_SEED_CEIL = 59

# Which channels a described past may seed. `anal` is deliberately absent: nothing in 694 logged
# turns across six campaigns ever showed it, and a seed is a claim about a character's history —
# inventing that particular one from the word "married" would be the engine writing fiction.
SKILL_SEED_CHANNELS = ("touch", "kiss", "hand", "mouth", "chest", "body", "sex")

# Read MOST experienced first. Ranges are inclusive and land inside one band each.
SKILL_SHEET_TIERS = (
    ((30, 45), ("โสเภณี", "หญิงบริการ", "ขายบริการ", "นางโลม", "คณิกา", "หญิงงามเมือง",
                "courtesan", "prostitute", "escort", "sex worker", "brothel")),
    ((15, 25), ("แต่งงาน", "สามี", "ภรรยา", "เมีย", "ผัว", "แม่ม่าย", "ม่าย", "หย่า",
                "อยู่กินกัน", "ครองรัก", "married", "husband", "wife", "widow", "divorced")),
    ((3, 6),   ("แฟนเก่า", "คนรักเก่า", "เคยมีแฟน", "ชู้", "คบกับ",
                "ex-boyfriend", "ex-girlfriend", "former lover", "previous lover")),
)
# 🔑 THE THAI NEGATION TRAP, AND WHY THIS ONE IS A WINDOW RATHER THAN A STRIP. `"ไม่ชอบ"` contains
# `"ชอบ"`, and roll_body_sens already had to work around that; its answer — delete the negatives from
# the whole text, then look for a positive in what is left — cannot work here, because deleting
# `"ไม่เคย"` out of `"ไม่เคยแต่งงาน"` leaves `"แต่งงาน"` standing and seeds a virgin as a wife. So a
# negation only counts when it sits IMMEDIATELY BEFORE the cue, and the window is what makes that
# precise instead of global.
# 💥 …and the window has to INCLUDE THE CUE, not stop at it. Thai negations overlap the words they
# negate: the cue `เคยมีแฟน` sits inside `ไม่เคยมีแฟน`, so a window that ends where the cue begins
# holds only `ไม่` and the negation is cut in half by the very boundary meant to find it. Measured:
# "เธอยังบริสุทธิ์ ไม่เคยมีแฟนมาก่อน" seeded a virgin at `learning` until the span was widened.
SKILL_NEG_WORDS  = ("ไม่เคย", "ไม่ได้", "ไม่ใช่", "ยังไม่", "ไม่มี", "ไม่", "เลิก",
                    "never", "not ", "no ")
SKILL_NEG_WINDOW = 14
# A stated virginity OVERRIDES every tier below, in either direction of phrasing — เจ้านายเคาะ
# *"ตัวละครที่ซิงอยู่หรือไม่เคยผ่านอะไรมาเลยก็ให้ไม่มีความชำนาญเลย"*. It is checked first and it is
# absolute, because these words are the author saying the thing outright, and no amount of "เคยมีแฟน"
# elsewhere in a backstory outranks it.
SKILL_VIRGIN_CUES = ("บริสุทธิ์", "ซิง", "พรหมจรรย์", "ยังไม่เคยมีอะไร", "ไม่เคยมีอะไรกับใคร",
                     "virgin", "chaste", "untouched")


def skill_band(n) -> str:
    """The English name the MODEL reads. "" below the first band — a character who has never done
    a thing carries no word for it, which is เจ้านาย's rule for a virgin stated as arithmetic."""
    try:    v = int(n)
    except (TypeError, ValueError): return ""
    for edge, en, _th in H.SKILL_BANDS:
        if v >= edge:
            return en
    return ""


def acts_grade(n) -> str:
    """The Thai name the SCREEN reads, off the same table — which is what the original stub asked
    for when it said it existed "so the tracker and any later skill work share one definition"."""
    try:    v = int(n)
    except (TypeError, ValueError): return ""
    for edge, _en, th in H.SKILL_BANDS:
        if v >= edge:
            return th
    return ""


def skill_seed_of(rel: dict) -> dict:
    """Her past with OTHER people, per channel. Sparse: a character with no described history has
    no key here at all."""
    s = (rel or {}).get("skill_seed")
    return s if isinstance(s, dict) else {}


# ── ACT_KEYS → FIN_KEYS · หน่วยของ "ครั้ง" (เจ้านายสั่ง 2026-08-30) ────────────────────────────
# เจ้านาย: *"ใช้ส่วนไหนช่วยให้เสร็จหนึ่งครั้งจะนับเป็นครั้ง … ไม่ใช่เปลี่ยนไปช่วยส่วนอื่นแล้วกลับมา
# ทำต่อแล้วยังนับเหมือนเดิม"*
#
# วัดก่อนแก้ (เซฟจริงทั้งระบบ, อ่านอย่างเดียว): `ไปๆ` ยูมิ ได้ `mouth` = **18** จาก acts รายเทิร์น
# ทั้งที่ทำให้เขาเสร็จด้วยปากจริง **2 ครั้ง** ⇒ การ์ดขึ้น "มีทักษะ" ซึ่งเป็นแถบที่ตารางนี้จองไว้ให้
# คนแต่งงานแล้ว · ทั่วทั้งระบบ เทิร์นที่มี acts 271 ต่อเทิร์นที่มีคนเสร็จ 20 = ~13.6 : 1
#
# 🔑 ไม่มีตัวนับใหม่ถูกสร้าง — `finish[chan]` มีอยู่แล้วและนับเฉพาะเทิร์นที่ **เครื่อง** (ไม่ใช่โมเดล)
# ตัดสินว่าถึงจุดสูงสุด ผ่านยามช่วงพักของ arousal_step ⇒ นี่คือการเปลี่ยน *ตัวหาร* ไม่ใช่กลไก
#
# หกช่องนี้จับคู่ 1:1 พอดี เพราะ `touch` ไม่ได้อยู่ในตาราง ⇒ `body` เป็นตัวเดียวที่ชี้ `ผิว`
# และไม่มีสองท่าไหนแย่งช่องทางเดียวกัน
SKILL_FIN_CHANNEL = {
    "hand":  "มือ",
    "mouth": "ปาก",
    "chest": "หน้าอก",
    "body":  "ผิว",
    "sex":   "ช่องคลอด",
    "anal":  "ทวาร",
}
# ⛔ `touch` / `kiss` ไม่มีช่องทางทำให้เสร็จใน FIN_KEYS เลย — จูบไม่เคยเป็นสิ่งที่ปิดจ๊อบ ⇒ สองท่านี้
# ยังนับรายเทิร์นเหมือนเดิม (เจ้านายเคาะ 2026-08-30) · ทางเลือกอื่นคือให้มันค้างที่เมล็ดตลอดกาล
# ซึ่งเป็นรูปเดียวกับ `มือ` ที่ไม่มีจุดความไว และครั้งนั้นตัดสินว่า "ช่องว่างที่ซื่อสัตย์ดีกว่าตัวเลข
# ที่หามาให้ตาราง" — แต่ที่นี่ตัวเลขเดิมมีความหมายอยู่จริง จึงเก็บไว้แทนที่จะทิ้ง


def skill_count(rel: dict, key: str) -> int:
    """How practised she is at one channel = what her sheet said + how many times she has FINISHED
    him with it. Not how many turns it appeared in — see SKILL_FIN_CHANNEL.

    ⚠️ THE TWO HALVES MUST STAY APART ON DISK, and this is the whole reason `skill_seed` exists as a
    field instead of the seed being poured into `acts`. That ledger is the PAIR's: _apply_acts reads
    it to decide FIRST_TIME[...] versus DONE_BEFORE[key:n], and those cues speak in the exact words
    "these two have been here n times already". Seeding a married character's history into it would
    have the narrator write two strangers as old lovers on the turn they meet — and delete the first
    time it actually was one.

    🔒 SKILL_BANDS AND SKILL_SHEET_TIERS ARE DELIBERATELY UNTOUCHED by the 2026-08-30 unit change,
    and that was measured rather than assumed. Re-pricing the bands down to the new unit was the
    obvious move and it is WRONG: eleven cards across the real campaigns already carry a
    `skill_seed` and every one of them sits at 15-25 (the "married" tier of the table below), so
    lowering the edges promoted 11 of 11 of them a band — the exact opposite of the complaint this
    change answers. Leaving the table alone keeps every anchor เจ้านาย set: a married character
    stays `assured`, the busiest channel of the most intimate campaign in the system (7 finishes in
    182 turns) still climbs about two bands from zero, and `expert` stays out of reach of a seed."""
    try:    seed = int(skill_seed_of(rel).get(key, 0) or 0)
    except (TypeError, ValueError): seed = 0
    chan = H.SKILL_FIN_CHANNEL.get(key)
    if chan:
        fin = (rel or {}).get("finish")
        fin = fin if isinstance(fin, dict) else {}
        try:    earned = int(fin.get(chan, 0) or 0)
        except (TypeError, ValueError): earned = 0
    else:
        earned = H.acts_count(rel, key, "r")
    return max(0, seed) + max(0, earned)


def skill_top(rel: dict) -> tuple:
    """Her strongest channel as (key, count, english). ("", 0, "") when she has none.

    ONE channel, not eight, and not an average — the same choice body sensitivity makes when it
    takes the most sensitive point rather than the mean. Eight channels on the bar would multiply
    the line by eight for a cast that mostly sits at zero, and an average of eight numbers where six
    are zero describes nobody."""
    best_k, best_n = "", 0
    for k in H.ACT_KEYS:
        n = H.skill_count(rel, k)
        if n > best_n:
            best_k, best_n = k, n
    return best_k, best_n, skill_band(best_n)


def _skill_text_fields(prof: dict) -> str:
    """The parts of a sheet that may legitimately describe a sexual history.

    ⚠️ DELIBERATELY NOT _sens_text_fields, and the difference is `backstory`. That function excludes
    it on purpose because it is long and mentions body parts for unrelated reasons — "หูดี" is about
    hearing, not about an ear being sensitive. Every reason for that exclusion is a reason to INCLUDE
    it here: a marriage, a widowhood, a profession is exactly the kind of fact a backstory carries
    and a `likes` list never will. Measured on the real saves, reusing the body's selector found a
    past in zero characters out of eight, including the ones whose backstory says so in the first
    sentence. `psyche` and `identity` come along for the same reason; `skills` and `appearance` do
    not, because a swordswoman's skills are noise here exactly as body parts are noise there."""
    core = (prof or {}).get("core") or {}
    bits = [str(core.get(k) or "") for k in ("backstory", "notes", "psyche")]
    ident = core.get("identity")
    if isinstance(ident, dict):
        bits += [str(ident.get(k) or "") for k in ("role", "occupation", "title", "summary")]
    elif ident:
        bits.append(str(ident))
    for k in ("likes", "dislikes"):
        v = core.get(k)
        bits.append(" ".join(str(x) for x in v) if isinstance(v, list) else str(v or ""))
    return " ".join(b for b in bits if b)


def _skill_tier_from_text(text: str):
    """(lo, hi) for the most experienced past the sheet actually claims, or None."""
    low = (text or "").lower()
    if not low:
        return None
    if any(v.lower() in low for v in SKILL_VIRGIN_CUES):
        return None                              # stated outright — nothing below outranks it
    for span, cues in H.SKILL_SHEET_TIERS:
        for c in cues:
            c = c.lower()
            i = low.find(c)
            while i >= 0:
                # the span covers the cue itself, or an overlapping negation gets cut in two
                near = low[max(0, i - SKILL_NEG_WINDOW):i + len(c)]
                if not any(w in near for w in SKILL_NEG_WORDS):
                    return span
                i = low.find(c, i + 1)
    return None


def roll_skill_seed(npc_id: str, prof: dict = None, salt: str = "") -> tuple:
    """A character's starting competence, once, for good. Returns (map, source).

    `source` is "bio" when the sheet described a past and "none" when it did not. There is no third
    case on purpose: unlike the body, skill is NEVER invented by a roll. A sheet that says nothing
    leaves her at zero, because zero is a real and common answer here — เจ้านายเคาะ *"ตัวละครที่ซิงอยู่
    หรือไม่เคยผ่านอะไรมาเลยก็ให้ไม่มีความชำนาญเลย"* — and guessing would put a history on a character
    the author never gave one to."""
    prof = prof or {}
    span = _skill_tier_from_text(_skill_text_fields(prof))
    if not span:
        return {}, "none"
    lo, hi = span
    rng = random.Random(int(hashlib.sha256(
        f"skill|{salt}|{npc_id}".encode("utf-8")).hexdigest()[:12], 16))
    out = {}
    for k in SKILL_SEED_CHANNELS:
        v = rng.randint(lo, hi)
        if v > 0:
            out[k] = min(v, SKILL_SEED_CEIL)
    return out, "bio"


def ensure_skill_seed(rel: dict, npc_id: str, prof: dict = None, salt: str = "") -> bool:
    """Seed this character's starting competence if it has never been decided. True if it wrote.

    Keyed on the marker rather than on the map being empty, for the reason ensure_body_sens learned:
    without it there is no way to tell "never looked at the sheet" from "looked, and she has no
    past", and the second is the common case."""
    if not isinstance(rel, dict) or rel.get("skill_src"):
        return False
    smap, src = roll_skill_seed(npc_id, prof, salt)
    if smap:
        rel["skill_seed"] = smap
    rel["skill_src"] = src
    return True

# ════════════════════════════════════════════════════════════════════════════
#  §VOX-STATUS · เสียงครางผูกกับสถานะพิเศษ — 2026-09-03 (voxlane)
#      บันไดคุม *ความดัง* · สถานะคุม *สีของเสียง* · เครื่องคุม *ความซ้ำ*
# ════════════════════════════════════════════════════════════════════════════
# โจทย์ที่วัดได้ก่อนลงของนี้ (`tests/voxlane/ruler.py --baseline --since 2026-08-15`, 187 เทิร์นร้อน):
#   · เสียงครางที่ถอดออกมาจริง **0.444 ครั้ง/เทิร์นร้อน** · ต่างแบบ 50 แบบ · 10 อันดับแรกกิน 54.9%
#   · ประโยคที่บอกว่า "เธอคราง" มีเสียงจริงเขียนคู่มาแค่ **13.6%** — อีก 86.4% รายงานว่ามีเสียงเฉย ๆ
#   · `แผ่วเบา/เบาๆ` ที่ ar>=80 ยังถี่ **1.415/เทิร์น** เท่ากับตอน ar<25 ⇒ **น้ำเสียงไม่ขยับตามอะไรเลย**
#   · แต่คิว VOX ถึงมือผู้เล่าแล้ว **88.3%** และ `48_voice.txt` (13.9KB) โหลดครบทุกเทิร์น
#     ⇒ นี่ไม่ใช่รอย "ไม่มีตัวป้อน" — ของถึงแล้ว แต่ไม่ถูกลงมือ ซึ่งเป็นรอยของ [TURN_DIRECTIVE]
#       ที่พิสูจน์มาแล้ว 8 ครั้ง และลู่เสียงเป็นลู่เดียวในระบบที่ไม่เคยได้ directive
#
# 🔑 ทำไมคลังเสียงอยู่ *ในโค้ด* ไม่ใช่ในพรอมต์: เพราะเครื่องต้อง **หมุนคำเสนอเอง** ถึงจะตัดความซ้ำได้
#    จริง. กำแพง "ห้ามใช้ตัวเดิมสองเทิร์นติด" ที่เขียนไว้ในพรอมต์ตั้งแต่ 08-07 วัดแล้ว **ไม่ได้ผล** —
#    10 คำแรกยังกิน 54.9% ของเสียงทั้งหมด. การขอให้โมเดลไม่ซ้ำ กับการยื่นคำที่ไม่ซ้ำให้มัน เป็นคนละเรื่อง.
#    ราคา: 2-3 คำ ~60 ไบต์ ต่อเทิร์น และมันไปอยู่ใน *คิว* ซึ่งเดินทางใน `final_user` ที่เปลี่ยนทุกเทิร์น
#    อยู่แล้ว ⇒ **แคชไม่เสียสักโทเคน** และถูกกว่าการแบกตารางทั้งใบไว้ในคอร์ที่แคชด้วยซ้ำ.

# ── ถังเสียง: สถานะ → ถัง ────────────────────────────────────────────────────
# เลือกเฉพาะสถานะที่ **ยิงจริงในเซฟ** (นับจากบาร์ [N:] ทั้ง 18 แคมเปญ: mortified 151 · surrendered 94 ·
# bending 80 · ashamed 67 · embarrassed 60) ไม่ใช่ทั้ง 48 แบนด์ + 18 คอมโบ. แกน trust/liking ไม่มี
# ที่นี่โดยตั้งใจ — ความไว้ใจไม่เปลี่ยน *เสียง* มันเปลี่ยนว่าจะพูดอะไร ซึ่งเป็นคนละลู่.
VOX_POOL_OF_STATUS = {
    # ความอาย — เสียงถูกจับได้แล้วกลืนกลับ
    "mortified": "shame", "ashamed": "shame", "embarrassed": "shame",
    # ยอมแล้ว — ไม่มีอะไรค้านอีก เสียงจึงยาวและเปิด
    "surrendered": "yielded", "obedient": "yielded", "yielding": "yielded",
    "pliant": "yielded", "bending": "yielded",
    # ความกลัว — เสียงสั้น ขาด สะดุดที่ลมหายใจเข้า
    "terrified": "afraid", "afraid": "afraid",
    # กำลังแตก — เสียงเลิกเป็นคำ
    "unravelling": "undone", "broken": "undone", "hollowed": "undone",
    # ไม่กลั้นอีกแล้ว — ทะเบียนโดจินเต็มที่อยู่ตรงนี้
    "shameless": "unheld", "depraved": "unheld", "feral": "unheld", "addicted": "unheld",
    # ด้านชา — ที่เดียวในตารางที่คำตอบคือ "เกือบเงียบ"
    "numbed": "numb",
}

# 🔑 ถัง ①③⑥ ตั้งใจให้ **เงียบกว่า** ของเดิม. ความหลากหลายที่เจ้านายขอมาจาก *ระยะห่างระหว่างถัง*
#    ไม่ใช่จากการดังขึ้นอย่างเดียว — ถ้าทุกถังดังหมด ก็กลับไปเป็นเสียงเดียวกันอีกแบบ.
# 🩸 ทุกคำต้องเป็นคำที่คนไทยอ่านออกว่าเป็นเสียง ไม่ใช่คำทับศัพท์ญี่ปุ่น. `อ๊าห์ ฮืออ หงิง อ๋อย หื้อ`
#    วัดแล้วว่า **ไม่เคยปรากฏในบทเลยสักครั้ง** ใน 2.8 ล้านตัวอักษร ⇒ ของใหม่จริง ไม่ใช่ของที่มีอยู่แล้ว.
VOX_POOL_SOUNDS = {
    "shame":   ("อึก", "งึก", "หึ่ม", "มึ", "งืม", "อื้มม", "อึน", "งื้อ", "มึมม", "อึ่ม"),
    "yielded": ("อื้อ", "อ่าาา", "ฮืออ", "อือออ", "หื้ออ", "อ๋าาา", "อือ้าา", "ฮื้ออ", "อื้ออา"),
    "afraid":  ("ฮึก", "ฮื่อ", "ฮึบ", "ฮุก", "อึก", "ฮึ่ก", "อ๊ะ", "ฮืก", "อึ๊บ"),
    "undone":  ("อ๊าห์", "อาห์", "หงิงง", "อ๋อยยย", "อี๊ดดด", "อ๊าาน", "อื๊อออ", "ฮืออาา",
                "อ้าาาห์", "อ๋ายยย"),
    "unheld":  ("อ๊าาาห์", "อี๊ยยยย", "อ๋ายยย", "เอ๊าะ", "ง่ำ", "ฟี้", "อึ๋ยย", "อ๊ะอาาา",
                "อี๊ยาาา", "อ๊าาน"),
    "numb":    ("ฮึ", "ฮื่อ", "อึ", "ฮึม", "อื่อ"),
}

# ป้ายที่เขียนต่อท้ายรุ่งบันได — สั้น เพราะนิยามเต็มอยู่ใน [VOICE_STATUS_BANK] ที่แคชแล้ว
VOX_POOL_NOTE = {
    "shame":   "this voice is being CAUGHT and swallowed back, not held back before it starts",
    "yielded": "nothing in this voice is arguing any more — it runs long and open",
    "afraid":  "short, broken, and stumbling on the intake rather than the release",
    "undone":  "this voice has stopped forming words",
    "unheld":  "nothing is being kept back at all, and it is loud",
    "numb":    "almost nothing comes out — breath where a sound should be",
}

VOX_RECENT_CAP = 6     # กี่คำที่ "เพิ่งเสนอไป" ที่จะไม่เสนอซ้ำ · 6 ≈ สองรอบของถังเล็กสุด
VOX_OFFER_N = 3        # เสนอกี่คำต่อเทิร์น · 3 ให้โมเดลได้เลือก แต่ยังแคบพอที่จะเปลี่ยนของจริง


def vox_status_of(rel: dict, mature: bool = True) -> str:
    """ถังเสียงของคนคนนี้ตอนนี้ — คืน "" เมื่อไม่มีสถานะไหนพูดถึงเสียงเลย.

    ใช้ `status_combo()` และ `status_band()` **ตัวเดิม** ไม่เขียนตัวอ่านสถานะใหม่ — ถ้าเขียนใหม่
    ขอบแถบสองชุดจะเลื่อนออกจากกันวันที่ใครสักคนแก้ตารางเดียว (บทเรียน spine_day_derive:
    กฎเดียวกันเขียนสองฝั่ง ต้องแก้พร้อมกัน — ซึ่งแปลว่าสักวันจะไม่ได้แก้).

    ลำดับ: **คอมโบชนะแบนด์เสมอ** เพราะคอมโบอ่านหลายแกนพร้อมกันอยู่แล้ว (`status_combo` เรียงตาม
    ลำดับที่มีความหมาย first-match-wins) · ในบรรดาแบนด์ ตัวที่ *เปลี่ยนรูปเสียง* มากกว่าชนะ:
    ใจแตก > ไม่กลั้น > กลัว > อาย > ยอม. คนที่ทั้งอายทั้งใจแตก เสียงเป็นของใจแตก."""
    if not isinstance(rel, dict):
        return ""
    try:
        combo, _covers = H.status_combo(rel, mature)
    except Exception as e:
        _swallow("vox.status.combo", e)
        combo = ""
    if combo and combo in VOX_POOL_OF_STATUS:
        return VOX_POOL_OF_STATUS[combo]
    for field in ("mindbreak", "corruption", "fear", "shame", "submission"):
        try:
            name = H.status_band(field, int(rel.get(field, 0) or 0))
        except Exception as e:
            _swallow("vox.status.band", e)
            continue
        if name and name in VOX_POOL_OF_STATUS:
            return VOX_POOL_OF_STATUS[name]
    return ""


def vox_offer(pool: str, state: dict) -> list:
    """คำที่จะ *ยื่นให้* เทิร์นนี้ — หมุนออกจากคำที่เพิ่งเสนอไป แล้วจดว่าเสนออะไรไป.

    🔑 นี่คือส่วนที่ตัดความซ้ำ **เชิงกลไก**. เครื่องรู้ว่ามันเสนออะไรไปแล้ว (ไม่ใช่รู้ว่าโมเดล
    *เขียน* อะไร — อันนั้นรู้ไม่ได้ตอนนี้) ซึ่งพอแล้ว: หมุนสิ่งที่ยื่นให้ ก็หมุนสิ่งที่ถูกหยิบ.
    ⚠️ เขียนลง `state` (คือ `prof["now"]`) ที่เดียวกับ `peak_at_min`/`over_at_min` — ที่ที่มี
       คนบันทึกให้อยู่แล้ว จึงไม่ต้องเพิ่มประตูเซฟใหม่."""
    words = VOX_POOL_SOUNDS.get(pool) or ()
    if not words:
        return []
    # 🩸 ร่างแรกใช้ "ตัดคำที่เพิ่งเสนอทิ้ง แล้วหยิบตัวแรก ๆ ที่เหลือ" — วัดแล้วพัง: ถังเล็กสุด (numb
    #    มี 5 คำ) หมุนได้แค่ 3 คำตลอดกาล เพราะพอของสดเหลือน้อยกว่าโควตา มันล้างประวัติแล้วหยิบ
    #    "ตัวแรก ๆ" ชุดเดิมอีกรอบ ⇒ คำที่ 4 กับ 5 ไม่เคยถูกเสนอเลยสักครั้ง. เครื่องมือที่ตั้งใจ
    #    แก้ความซ้ำ กลับสร้างความซ้ำแบบใหม่ที่เงียบกว่าเดิม.
    # ⇒ LRU เต็มรูปแทน: เรียงตาม "เสนอไปนานสุด" แล้วหยิบหัวแถว — ครบทุกคำแน่นอน และไม่ซ้ำกับ
    #    เทิร์นที่แล้วตราบใดที่ถังใหญ่พอ ซึ่งข้อ n ข้างล่างเป็นตัวรับประกัน
    n = min(VOX_OFFER_N, max(1, len(words) // 2))    # ถังเล็ก = เสนอน้อยลง เพื่อให้สองเทิร์นติดกัน
                                                     # ไม่มีทางทับกันได้เลยเชิงเลขคณิต
    recent = [w for w in (state.get("vox_recent") or []) if isinstance(w, str)]
    last   = [w for w in (state.get("vox_last") or []) if isinstance(w, str)]
    def _age(w):                                     # ยิ่งน้อย = ยิ่งควรถูกเสนอก่อน
        return recent.index(w) if w in recent else -1
    pool_words = [w for w in words if w not in last] or list(words)
    offer = sorted(pool_words, key=lambda w: (_age(w), words.index(w)))[:n]
    state["vox_last"]   = offer
    state["vox_recent"] = [w for w in recent if w not in offer][-VOX_RECENT_CAP:] + offer
    return offer


def vox_pool_suffix(pool: str, offer: list) -> str:
    """ท่อนที่ต่อท้ายคิว. ว่างเมื่อไม่มีถัง — คิวเดิมต้องออกมาเหมือนเป๊ะทุกไบต์ในกรณีนั้น."""
    if not pool or pool not in VOX_POOL_NOTE:
        return ""
    out = f" · {VOX_POOL_NOTE[pool]}"
    if offer:
        out += " · draw from: " + " · ".join(offer)
    return out


# ── [TURN_DIRECTIVE] ลู่เสียง — ครั้งที่ 9 ────────────────────────────────────
# ทำไมต้องมี ทั้งที่ `48_voice.txt` เขียนเรื่องนี้ไว้ครบแล้ว 13.9KB: เพราะวัดแล้วว่ามันไม่ทำงาน.
# บทเรียนเดิมเป๊ะ (inner_voice · knowledge_wall · card_appearance · uncarded_cast · where_to):
# กฎที่ต้องลงมือ *ทุกเทิร์น* ถ้าอยู่ในคอร์ 60KB อย่างเดียว จะแพ้ของที่กองต่อท้ายมัน. คอร์ *บอกกฎ*
# directive *ขอให้ทำ*. ตัวนี้จึงไม่ทำสำเนากฎ — มันชี้ไปที่กฎแล้วขอผลลัพธ์ชิ้นเดียวที่วัดได้.
#
# 🔒 ข้อความคงที่ทั้งก้อน. ของที่ต่างกันทุกเทิร์น (รุ่งบันได · ถัง · คำที่เสนอ) เดินทางใน *คิว* ซึ่ง
#    อยู่ใน `final_user` ที่เปลี่ยนทุกเทิร์นอยู่แล้ว. ถ้าเอาชื่อถังมาใส่ตรงนี้ = หางพรอมต์เปลี่ยน
#    ทุกเทิร์น ⇒ cache hit ร่วงจาก 87% เหลือ 384 โทเคน (วัดไว้ที่ §narrate) — จ่ายแพงกว่าที่ได้.
VOICE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the voice axis]\n"
    "This turn carries a VOX cue, so [VOICE] applies to it. The measured failure this exists to "
    "stop: across 187 intimate turns this narration wrote a sentence ABOUT a sound 86% of the time "
    "and the sound itself 14% of the time — \"เสียงครางแผ่วเบา\" is a report, and a turn that "
    "carries a VOX cue and renders it only as \"เสียง\"+adjective has skipped this layer entirely. "
    "So: TRANSCRIBE the sound, inside \"quotes\", in the language this scene is being narrated in, "
    "and let the sentence hold it rather than replace it.\n"
    "The cue names four things: the rung (how much of the voice its owner still governs), the "
    "register (whose voice this is — it never changes), the STATE colouring it, and two or three "
    "candidate sounds drawn from that state's set. Use one of the candidates, or build one in the "
    "same register — but never the one you used last turn, and never a stronger adjective on the "
    "same construction. A state's colour outranks volume: a voice being swallowed by shame at the "
    "top of the ladder is quieter and more broken than one that has stopped keeping anything back.\n"
    "Ceiling: one transcription per person per turn, at most two people, and the density rule in "
    "[SOUND_PLACEMENT] still counts it. A turn where nobody's voice would break is a turn with no "
    "transcription in it — that is a correct answer, not a skipped one. The PC's wall in "
    "[VOICE_PC_WALL] is unchanged: a sound that escapes them is yours, a sound they choose is not."
)


def voice_directive(cfg: dict, signals) -> str:
    """เงียบสนิทเมื่อเทิร์นนี้ไม่มีคิวเสียง — แบบเดียวกับ `card_appearance_directive`.

    🔑 ประตูถามจาก *ข้อมูลของเทิร์นนี้* (มีคิว VOX ไหม) ไม่ใช่จากสวิตช์ใหม่ — เจ้านายสั่งเลิกแถม
    สวิตช์ตั้งแต่ 08-2x (มี 33 ตัวแล้ว). และไม่ถามจาก `mature_on` อย่างเดียว เพราะคิวเสียงมีได้
    เฉพาะตอนที่ `vox_mode` เปิดอยู่แล้ว ⇒ ถามคิวคือถามทั้งสองอย่างพร้อมกัน โดยไม่ต้องรู้จักทั้งสอง."""
    if not H.mature_on(cfg or {}):
        return ""
    for s in (signals or []):
        if isinstance(s, str) and (s.startswith("NPC_VOX[") or s.startswith("PC_VOX[")):
            return VOICE_DIRECTIVE
    return ""


def pc_voice_timbre(ment: dict) -> tuple:
    """เสียงประจำตัวของ PC — คืน `("", False)` เมื่อยังไม่มีใครตั้ง (เหมือนฝั่ง NPC เป๊ะ).

    PC เก็บตัวตนไว้ที่ `02_Mental.json → profile` ไม่ใช่ `Profile.json → core` แบบ NPC จึงต้อง
    แปลงรูปก่อน แล้ว **ยืม `voice_timbre()` ตัวเดิม** ตัดสิน — ไม่เขียนตัวอ่านที่สอง เพราะ enum
    `resonant/bright/reedy` และกฎ "ค่านอก enum ให้เงียบ" ต้องเป็นชุดเดียวกันทั้งสองฝั่งตลอดไป."""
    prof = (ment or {}).get("profile")
    if not isinstance(prof, dict):
        return "", False
    return H.voice_timbre({"core": {"voice": prof.get("voice") or {}}})


@H.app.route("/api/pc/timbre", methods=["GET", "POST"])
def api_pc_timbre():
    """ปักน้ำเสียงประจำตัวให้ *ตัวผู้เล่น* (voxlane 2026-09-03).

    ทางนี้ต้องมีด้วยเหตุผลเดียวกับ `/api/npcs/<id>/timbre` — และแรงกว่านั้นอีกขั้น เพราะฝั่ง PC
    **ไม่มีตัวปักเลยแม้แต่ตัวเดียว**: `Auditor/Character.txt` ที่ปัก `[TIMBRE]` ให้ NPC ทำงานเฉพาะ
    โหมดสร้างตัวละคร และไม่เคยแตะ PC ⇒ ถ้าไม่มีปุ่มนี้ PC ทุกใบทุกแคมเปญจะครางจากคลังกลางชุด
    เดียวกันตลอดไป ซึ่งเป็นสภาพก่อนหน้านี้พอดี.
    🩸 บทเรียน voxtimbre: endpoint ที่ไม่มีปุ่มบนจอเรียก = ฟีเจอร์ที่ใช้ได้ 11 จาก 46 ใบ
       ⇒ ตัวนี้ลงพร้อมปุ่มใน `ui/app/` เสมอ ห้ามลงลำพัง
    เก็บที่ `02_Mental.json → profile.voice` เพราะ PC ไม่มี `Profile.json/core` แบบ NPC —
    รูปต่างกัน แต่ enum เดียวกัน (`pc_voice_timbre` ยืม `voice_timbre` ตัวเดิมตัดสิน)
    ส่งค่าว่าง = ถอดป้ายออก กลับไปเงียบเหมือนก่อนมีเลเยอร์นี้"""
    db = H.get_db(H.load_cfg())
    mp = db / "PC" / "02_Mental.json"
    ment = H.load_json(mp)
    if not isinstance(ment, dict):
        return jsonify({"ok": False, "error": "unreadable PC"}), 500
    if request.method == "GET":
        tb, mel = pc_voice_timbre(ment)
        return jsonify({"ok": True, "timbre": tb, "melodic": mel,
                        "choices": list(H.VOX_TIMBRE_ORDER)})
    b   = request.get_json(force=True, silent=True) or {}
    raw = str(b.get("timbre") or "").strip().lower()
    if raw and raw not in H.VOX_TIMBRE:
        return jsonify({"ok": False,
                        "error": f"bad timbre (want {'/'.join(H.VOX_TIMBRE_ORDER)} or empty)"}), 400
    # ผ่านประตูเดียวของผู้เขียน — `author_write` จดลง _Durable/author_log.jsonl ให้รอดทั้งย้อนและรีเซ็ต
    # `PC/` เป็นชั้นแคนนอนเหมือน `NPCs/` ⇒ `reset-play` ก๊อป baseline ทับเหมือนกันเป๊ะ
    # (รูปเบากว่าฝั่ง NPC เพราะไฟล์ยังอยู่ครบ — ค่าถูก *ย้อน* ไม่ใช่ *หาย* แต่ผลกับคนเท่ากัน)
    def _apply(root: Path) -> dict:
        _mp   = root / "PC" / "02_Mental.json"
        _ment = H.load_json(_mp)
        if not isinstance(_ment, dict):
            raise H._AuthorWriteUnreadable("PC")
        prof = _ment.setdefault("profile", {})
        if not isinstance(prof, dict):
            prof = _ment["profile"] = {}
        vo = prof.setdefault("voice", {})
        if not isinstance(vo, dict):
            vo = prof["voice"] = {}
        vo["timbre"] = raw
        if "melodic" in b:
            vo["melodic"] = bool(b.get("melodic"))
        H.save_json(_mp, _ment)
        return {"melodic": bool(vo.get("melodic"))}
    try:
        got = H.author_write(db, _apply, op="pc.timbre")
    except H._AuthorWriteUnreadable:
        return jsonify({"ok": False, "error": "unreadable PC"}), 500
    return jsonify({"ok": True, "timbre": raw, "melodic": got["melodic"], "durable": True})
