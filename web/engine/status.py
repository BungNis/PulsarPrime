"""Status bands, stages

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from web.engine._host import H

# ── moved code ──
# ════════════════════════════════════════════════════════════════════════════
#  สถานะพิเศษ — the engine reads the numbers and hands the model WORDS
#  (P5, เจ้านายออกแบบ 2026-08-08)
# ════════════════════════════════════════════════════════════════════════════
# "ค่านั้นเป็นตัวเลข ตัวเลขเราจะให้ระบบอ่านแล้วแจกสถานะออกมาแทนการให้เอไออ่าน … เมื่อค่าสเตตัสถึงจุด
#  ที่เรากำหนดเอาไว้มันจะส่งค่าสถานะที่อ่านแล้วเข้าใจได้เลยแทนตัวเลขไปให้เอไออ่าน"
#
# The engine already works this way in ONE place — compliance_of reads affection × fear off a grid
# and never stores the answer — and that one place is the only status the model has never once got
# wrong. This generalises it. Three reasons it is the right direction and not merely เจ้านาย's
# preference, all of them measured on this codebase:
#
#   · The model cannot read a threshold it was never told. The compliance grid turns on affection
#     65/35 and fear 60/30; what actually reached the model was `aff:80|fear:0`, and every attempt
#     to act on that was the model guessing where our lines are.
#   · Four separate rounds moved a value from model-held to engine-held (the clock, plan_step,
#     trust/affection, the stage ladder) and every one of them fixed the value. None went back.
#   · A band name is STABLE where a number is not. `trs:88` changes most turns and the prompt
#     prefix changes with it; "ไว้ใจมาก" survives dozens of turns untouched, and the worncache
#     round proved the cost of a prompt that moves is paid on every single turn.
#
# 🇬🇧 ENGLISH, and that is a decision about reliability rather than taste (เจ้านายเคาะ 2026-08-09:
# "ใช้อังกฤษล้วนเลยจะได้เสถียร"). Three things forced it, each measured on this codebase before the
# change rather than argued afterwards:
#
#   · NOTHING EVER TOLD THE MODEL WHAT THE WORDS MEAN. `grep` for any Thai band name across the
#     whole of Prompts/ returned zero files, while Narrator/Core/55_npc_bonds.txt was still
#     teaching "all 0-100" — the prompt described the numeric bar this layer had already replaced.
#     A band name therefore has to carry its own definition, which is the job an ordinary English
#     adjective does and a coined Thai label does not.
#   · THE BAR HAS NO FIELD NAMES AND ITS ORDER CANNOT BE TRUSTED. status_words emits bare words,
#     and encode_most drops the empty ones — so a silent axis shifts every later word one place
#     left. `กลางๆ·เฉยๆ·เฉยๆ` (a stranger, measured) was unreadable to anyone: two axes shared one
#     name and position could not tell them apart. Every name below is unique ACROSS axes and says
#     which axis it belongs to on its own.
#   · ONE COMPOSITE COLLIDED WITH A CONSENT LABEL. `ยอมเพราะกลัว` was both a STATUS_COMBOS name and
#     COMPLY_FEAR, so the bar printed the identical string twice from two unrelated mechanisms
#     (measured: `|ยอมเพราะกลัว·…|cns:ยอมเพราะกลัว`). English composites end that by construction.
#
# ⛔ The consent/compliance labels (COMPLY_*), the move labels (ขึ้น/ลง…) and the stage names stay
# THAI and are deliberately untouched: those are the vocabulary the model SENDS BACK, taught across
# several prompt files. This layer is one-way — engine → model — which is exactly why it can switch
# languages without anything having to be re-taught.
#
# Band widths follow Masters of Raana's shape, which is the most-played reference we found: bands
# are NOT of equal width — they crowd where the story actually spends its time and stay wide across
# the stretches that are only ever passed through. Each entry is (floor, name), read from the TOP.
#
# 🔑 TWO RULES DECIDE THE NUMBERS, and both are about the engine rather than about English:
#   (a) A BOUNDARY SITS ON A THRESHOLD THE ENGINE ALREADY ACTS ON. affection 35/65 and fear 30/60
#       are the compliance grid; desire 20/40/60/80 is STAGE_DESIRE_FLOOR; shame 80 is
#       SHAME_BREAKS_AT. The word the model reads now changes on the same turn the machine's own
#       behaviour changes, instead of a few points before or after it.
#   (b) A BOUNDARY NEVER SITS ON A RESTING PLACE. BOND_DECAY_ABOVE is 85 and the old brake parked
#       every campaign at 88, so a boundary at 85 (which is what the draft had on all three bond
#       axes) makes the label flicker 84↔86 with the daily drift while nothing in the story moved.
#       The bond axes now break at 90 — above both.
STATUS_BANDS = {
    "trust":      ((90, "unguarded"), (75, "confiding"), (60, "trusting"), (45, "guarded"),
                   (25, "wary"), (10, "distrustful"), (0, "suspicious")),
    "affection":  ((90, "devoted"), (75, "loving"), (65, "warm"), (45, "indifferent"),
                   (35, "cold"), (20, "bitter"), (0, "hateful")),
    # `liking`'s middle band is SILENT, unlike the other two neutral-start axes. It is the newest
    # axis and sits at REL_NEUTRAL for every character in every save — so a word here would print
    # on every character on every turn while carrying nothing, and it was one half of the
    # `เฉยๆ·เฉยๆ` collision. trust and affection keep their middle word because a stranger being
    # neither trusted nor disliked IS the fact worth stating about them.
    "liking":     ((90, "charmed"), (70, "fond"), (60, "amiable"), (45, ""),
                   (30, "irritated"), (15, "annoyed"), (0, "repelled")),
    # 🔑 The bottom band of anything that STARTS at zero is "" and not a word. Every character in
    # a story without threats has fear 0, and printing "unafraid" beside all of them on every turn
    # is a line that grows with the cast while carrying no information. The axes that start at
    # REL_NEUTRAL are the exception — "guarded" about a stranger IS the fact.
    #
    # desire's four floors ARE STAGE_DESIRE_FLOOR (20/40/60/80): the label changes on the same turn
    # the ladder unlocks its next rung, so "wanting" is not a description of the number, it is the
    # news that ยังไม่มีอะไร→จีบ→จูบ→เลยเถิด just became reachable. Below 20 unlocks nothing, so
    # below 20 says nothing.
    "desire":     ((80, "aching"), (60, "wanting"), (40, "drawn"), (20, "curious"), (0, "")),
    # 60 and 30 are REL_HI_FEAR / REL_LO_FEAR — the columns of the compliance grid. At `afraid`
    # the engine is already turning consent into ยอมเพราะกลัว; the model now sees the word on the
    # same turn instead of inferring the line from a number nobody explained to it.
    "fear":       ((80, "terrified"), (60, "afraid"), (30, "uneasy"), (15, "tense"), (0, "")),
    "submission": ((85, "obedient"), (65, "yielding"), (45, "pliant"), (25, "bending"), (0, "")),
    # 80 is SHAME_BREAKS_AT, where a day ending in shame costs a point of mindbreak.
    "shame":      ((80, "mortified"), (60, "ashamed"), (35, "embarrassed"), (15, "flustered"),
                   (0, "")),
    "mindbreak":  ((80, "broken"), (55, "unravelling"), (30, "fraying"), (10, "strained"), (0, "")),
    "corruption": ((85, "depraved"), (60, "corrupted"), (35, "slipping"), (15, "tempted"), (0, "")),
    # ⚪ `arousal` is TRANSLATED BUT STILL NOT WIRED: encode_most sends `ar:<n>` as a figure and no
    # caller asks for this row. Kept in English so the table is one language if it is ever switched
    # on — and deliberately left off the bar (เจ้านายเคาะ 2026-08-09), because arousal moves every
    # single turn, which is the one case where a band buys none of the stability that motivates
    # this layer, while the voice/peak machinery genuinely needs the resolution of the number.
    # Its floors are AR_STIR (10) and AR_WARM (55), the two thresholds the voice layer turns on.
    "arousal":    ((85, "overwhelmed"), (55, "heated"), (20, "warming"), (10, "stirring"), (0, "")),
}
# Multi-axis states. "บางค่าอาจมาในรูปแบบที่ผสมกัน เช่น ไว้ใจ 70 ผูกพัน 80 ความชอบ 80 สถานะ
# รักเชิงเพศ" — เจ้านาย's own example is the first row. Read IN ORDER and the FIRST match wins, so
# the most specific combinations have to be listed first: a rule that fires on two axes will
# otherwise shadow the three-axis rule that describes the same character better.
#
# A composite REPLACES the per-axis names it is made of, rather than being appended to them. Both
# at once is how a status bar turns into a paragraph, and the whole point of this layer is that the
# model reads a short phrase instead of doing arithmetic.
#
# English here for the same reason as the bands, plus one specific to this table: `ยอมเพราะกลัว`
# was ALSO COMPLY_FEAR, so a coerced character's segment carried that exact string twice, once as
# a composite and once as `cns:`, from two mechanisms that can disagree. The thresholds and the
# membership of this table are NOT touched in this round — เจ้านาย reserved the composite rules as
# a separate conversation, and this is a rename, not a redesign.
#
# A hyphenated composite is allowed where one word cannot carry the contradiction (the ban is on
# SPACES, not on length); `drawn-but-distrustful` deliberately reuses two band names the model has
# already read on other characters, so it needs no separate explanation.
STATUS_COMBOS = (
    # (name, {field: minimum}, {field: maximum}, [fields it speaks for])
    #
    # 🔑 `liking` was REMOVED from `impassioned` and `steadfast` on 2026-08-09 (P1), and `steadfast`'s
    # two floors moved 85 → 90. Measured on all 312 deep relationship rows in the eight real saves:
    #   · The two that gated on `liking` COULD NOT FIRE. The axis was added on 2026-08-09 and no save
    #     carries the key at all, so `_v()` hands back the REL_NEUTRAL default of 50 against a floor
    #     of 80/70, forever. A condition no save can satisfy is not a strict rule, it is a disabled
    #     one — and dropping the gate took `impassioned` from 0 to 249 of 312 rows.
    #   · 85 was the other half of the same mistake, and it is the one statusen already fixed for the
    #     BANDS without anyone noticing this table had it too: BOND_DECAY_ABOVE is 85 and the old
    #     brake parked every campaign at 88, so `trust >= 85` was true on ~95% of real rows
    #     (88×101 · 100×101 · 86×51 · 92×50) and selected nothing. 90 is above both, and matches the
    #     band edge.
    #
    # ── 2026-08-09 (P2) · six added, and every one of them exists because the six that were here
    # could not say the thing. What the table did before was one shape repeated: EVERY axis over a
    # floor, all pointing the same way, so the only states it could name were degrees of a good
    # bond. Measured against the eight real saves, five of the six had never fired once. The two
    # references we checked both do something this table could not, and the six new rows are those
    # two moves in our units:
    #
    #   · Masters of Raana SPLITS one axis by a second. Willpower −10..0 is "Broken" when Happiness
    #     is under 35 and "Devoted" when it is over — the same number, and the second axis decides
    #     what it MEANS. `hollowed` / `cowed` / `surrendered` are that split on `submission`: she
    #     yields equally in all three, and what differs is whether there is anything left of her,
    #     whether she is afraid, or whether she chose it.
    #   · Free Cities makes the rule NON-MONOTONIC. With devotion low, obedience depends on trust:
    #     trust high and the slave resists, trust low enough and she obeys out of fear. `cowed` and
    #     `defiant` are that pair — at the same low affection, MORE fear buys compliance and less
    #     fear buys a fight. Nothing in this engine bent that way before.
    #
    # ⚠️ ORDER IS LOAD-BEARING — status_combo returns the FIRST match. The specific and the unusual
    # sit above the general, or a coerced character gets described by the composite that also fits
    # two hundred ordinary ones. The three at the bottom are the widest and must stay there.
    ("hollowed",              {"mindbreak": 55, "submission": 65}, {},
     ["mindbreak", "submission"]),
    # ── 2026-08-15 (voxtimbre) · five added, and every threshold below was set AFTER sweeping all
    # 920 relationship rows on disk (16 live + 904 in snapshots) rather than reasoned and shipped.
    # What that sweep found, and what it changed:
    #   · `mindbreak` has NEVER EXCEEDED 1 and `corruption` has never exceeded 9 in the history of
    #     every campaign — all eight band names on those two axes have fired zero times. The reason
    #     is not that the numbers are unreachable: the intake filter that dropped these fields was
    #     only repaired on 2026-08-14, and nobody has played since.
    #     🔄 **ล้าสมัยแล้ว — วัดใหม่ 2026-09-26**: `corruption` ขึ้นถึง **42** (`ไปไหนดี (copy)`)
    #        และแถบ `tempted`/`slipping` จุดติดแล้วจริง ๆ ⇒ ประโยค "ยังไม่มีแถบไหนเคยยิง" ใช้ได้
    #        เฉพาะกับสองแถบบน (60 `corrupted` · 85 `depraved`) ซึ่งยังไม่มีใครเคยแตะ.
    #        🩸 เก็บบรรทัดเดิมไว้ให้อ่าน เพราะตัวเลขที่ล้าสมัยของแกนนี้เคยถูกจดเป็น *เหตุผล* ไม่ให้
    #        ใครไปแตะมันอีก (ดู `REL_LABEL_FIELDS` ที่ `corruption` ถูกกันออกเมื่อ 08-08) —
    #        ไม้บรรทัดที่รันได้คือคำตอบที่ถูก ไม่ใช่เลขที่ใครพิมพ์ทิ้งไว้:
    #        `tests/corruption_lane_measure.py` So the rows below that read
    #     those axes are REACHABLE-BUT-UNPROVEN, which is a different thing from the 2026-08-09
    #     failure — those two gated on `liking`, a key no save carried at all, so the default was
    #     measured against the floor forever and no amount of play could have fired them.
    #   · `submission` HAS moved and tops out at 54 across every save, so `conditioned` sits at 45
    #     (`pliant`) and not at the 65 the first draft had — 65 is above everything play has ever
    #     produced, and a floor above the ceiling is the disabled rule again by another route.
    #   · `her_peaks` tops out at 3, so `addicted` asks for 3 and not the 5 first drafted.
    ("numbed",                {"mindbreak": 30}, {"desire": 20, "fear": 15},
     ["mindbreak", "desire", "fear"]),
    ("cowed",                 {"fear": 60, "submission": 45}, {"affection": 35},
     ["fear", "submission"]),
    ("venomous",              {}, {"affection": 20, "trust": 25, "fear": 29},
     ["affection", "trust"]),
    # Above `surrendered` because it is the stricter row: same axis, plus a virtual one. Both
    # describe a will that no longer resists, and they differ in WHY — surrendered chose it and
    # trusts, this one no longer needs telling. `obedient` (the band at 85) says neither, and is
    # a name play has never once reached.
    ("conditioned",           {"submission": 45, "skill": 15}, {"shame": 15},
     ["submission", "shame"]),
    ("surrendered",           {"submission": 65, "trust": 60}, {"fear": 29},
     ["submission", "trust"]),
    # ⚠️ THESE THREE ARE ORDERED BY SPECIFICITY AND THE ORDER WAS FIXED BY A FAILING TEST, not by
    # inspection. `shameless` reads two axes and `feral` reads three, and with shameless placed
    # first (the original draft) a character at desire 80 / corruption 60 / submission 0 / shame 0
    # matched BOTH and was described by the weaker one — feral could not fire at all. That is the
    # header's own rule ("a rule that fires on two axes will otherwise shadow the three-axis rule
    # that describes the same character better") reproducing itself on the day it was quoted.
    # `addicted` sits above `feral` on the same principle: both read three, and repetition
    # evidence (her_peaks) is the narrower claim.
    ("addicted",              {"desire": 80, "her_peaks": 3, "corruption": 35}, {},
     ["desire", "corruption"]),
    ("feral",                 {"desire": 80, "corruption": 60}, {"submission": 25},
     ["desire", "corruption"]),
    # The counterpart of `torn`, and unsayable before this row: shame at nothing is SILENT by
    # design (the bottom band of an axis that starts at zero prints ""), so "corrupt enough that
    # none of it costs her anything" had a word for neither half and no word for the pair.
    ("shameless",             {"corruption": 60}, {"shame": 15},
     ["corruption", "shame"]),
    # 60 is one band under SHAME_BREAKS_AT: the state worth naming is wanting it while it still
    # costs her something, not the point where the shame has already begun breaking things.
    ("torn",                  {"desire": 60, "shame": 60}, {}, ["desire", "shame"]),
    # 🔑 "เกลียดแต่รัก" — เจ้านาย's own example, and the reason it needed a second AXIS rather than a
    # cleverer threshold: `affection` is ONE axis from hateful to devoted, so 30 and 50 cannot both
    # be true of it. `resentment` is the other axis. It already exists, it already GROWS on its own
    # while the cause of it goes unaddressed, and 10 is RESENT_CUE_AT — the point the engine already
    # starts cueing on. This is the first thing on the bar that has ever read it.
    # (10 is written out rather than referenced: RESENT_CUE_AT is defined further down the file, and
    # a forward reference in a module-level literal is an import crash, not a lint warning.)
    ("grudging",              {"affection": 65, "resentment": 10}, {}, ["affection"]),
    ("drawn-but-distrustful", {"desire": 70}, {"trust": 40}, ["desire", "trust"]),
    ("craving",               {"desire": 80}, {"affection": 35}, ["desire", "affection"]),
    ("defiant",               {}, {"affection": 35, "fear": 29, "submission": 25},
     ["affection", "submission"]),
    # ── ความชำนาญ (P4, 2026-08-09) · ONE row, not the three that were planned ─────────────────
    # The other two were dropped after the layer was wired, and by its own evidence: skill got its
    # own bar segment (`skl:assured(mouth)`), so `practised-but-cold` would have printed beside the
    # very facts it was made of — the bar would carry `practised-but-cold` AND `skl:assured(mouth)`,
    # which is the "two descriptions of one thing" this whole layer exists to end. A composite earns
    # its place only where it says something no segment already says.
    #
    # 🔑 This one does, and the reason is exactly that ZERO IS SILENT. A character who has never done
    # any of it carries no `skl:` at all — correctly, since a word for every untouched channel on
    # every character is the noise the band tables were trimmed to avoid. But silence cannot be told
    # from absence, so "she wants this badly and has no idea what she is doing" is a state the bar
    # could not express in any other way.
    ("eager-but-green",       {"desire": 60}, {"skill": 2}, ["desire"]),
    ("impassioned",           {"trust": 70, "affection": 80, "desire": 70}, {},
     ["trust", "affection", "desire"]),
    ("steadfast",             {"trust": 90, "affection": 90}, {"desire": 40},
     ["trust", "affection"]),
    ("platonic",              {"trust": 70, "affection": 65}, {"desire": 20},
     ["trust", "affection", "desire"]),
)
# ⛔ NO SPACES in any name above. The [N:…] group of the bar separates CHARACTERS with spaces
# (see encode_most / rin_seg in npc_body_test), so a band called "เฉย ๆ" splits one character's
# segment into two and every reader downstream — the model included — sees a cast that does not
# exist. Checked at import rather than in a test, because the failure is silent in the prose and
# would be found weeks later by someone wondering who "ๆ" is.
#
# The other two guards are here for the same reason — they fail at import, on the developer, in
# the second it takes to load the module, rather than in a campaign weeks later:
#   · UNIQUE ACROSS AXES. The bar carries no field names and encode_most drops empty words, so
#     position identifies nothing; a name repeated on two axes is genuinely unreadable, and that
#     is not hypothetical — `เฉยๆ` sat on both affection and liking until 2026-08-09.
#   · NEVER A WORD THE MODEL SENDS BACK. Move labels, demand labels, consent labels and stage
#     names travel the other way. A name shared with one of those makes a value the engine
#     COMPUTED look like a value the model REPORTED, in a bar that is read on every turn.
for _f, _rows in STATUS_BANDS.items():
    for _floor, _name in _rows:
        assert " " not in _name, f"ชื่อสถานะห้ามมีช่องว่าง: {_f} {_name!r}"
for _nm, _mins, _maxs, _cov in STATUS_COMBOS:
    assert " " not in _nm, f"ชื่อสถานะผสมห้ามมีช่องว่าง: {_nm!r}"
_seen_status_names = {}
for _f, _rows in STATUS_BANDS.items():
    for _floor, _name in _rows:
        if not _name:
            continue
        assert _name not in _seen_status_names, (
            f"ชื่อสถานะซ้ำข้ามแกน: {_name!r} อยู่ทั้ง {_seen_status_names[_name]} และ {_f}")
        _seen_status_names[_name] = _f
for _nm, _mins, _maxs, _cov in STATUS_COMBOS:
    assert _nm not in _seen_status_names, f"ชื่อสถานะผสมซ้ำกับชื่อแถบ: {_nm!r}"
    _seen_status_names[_nm] = "combo"
# ── ยามตัวที่ 4 · คอมโบที่ยิงไม่ได้ต้องแดงตอนโหลด (2026-08-09, P2) ────────────────────────────
# This one is here because the failure it catches ALREADY HAPPENED and nothing said a word: five of
# the six composites in this table had never fired once across 312 real relationship rows, and two
# of them were impossible by construction — they gated on `liking`, an axis no save carries, so the
# default of 50 was measured against a floor of 80 on every row forever. Tests were green
# throughout, because a composite that never matches produces no wrong output, only silence.
#
# So: a name that cannot be reached is a bug, and it fails on the developer at import.
#   · a field nobody has = a typo or a retired axis (`submision`, `corruption_level`)
#   · min above max on ONE field = a row that can never match anything
#   · a covered field that never rides the bar = a word that would print beside its own composite
# `skill` is admitted by name because it is virtual — status_combo computes it rather than reading
# it, so it has no key in either table and would otherwise look exactly like a typo.
_STATUS_FIELDS_OK = set(STATUS_BANDS) | set(H.REL_DEEP_INIT) | {"skill"}
for _nm, _mins, _maxs, _cov in STATUS_COMBOS:
    for _f in list(_mins) + list(_maxs) + list(_cov):
        assert _f in _STATUS_FIELDS_OK, f"คอมโบ {_nm!r} อ้างแกนที่ไม่มีอยู่จริง: {_f!r}"
    for _f, _lo in _mins.items():
        _hi = _maxs.get(_f)
        assert _hi is None or _lo <= _hi, (
            f"คอมโบ {_nm!r} ยิงไม่ได้: {_f} ต้อง >= {_lo} และ <= {_hi} พร้อมกัน")
    assert _mins or _maxs, f"คอมโบ {_nm!r} ไม่มีเงื่อนไขเลย — จะกลืนทุกตัวละคร"
# ⤵ the fourth check of this guard needs STATUS_BAR_FIELDS, which is defined below; it runs there.
# Same rule as the third guard and as `grudging`'s threshold: in a file whose tables are read top to
# bottom, a forward reference is an import crash rather than a missed check.
# ⤵ The third guard cannot run here: half the tables it has to check (STAGE_MOVES, EXP_DEMAND) are
# defined further down the file, and a forward reference at import time is a crash rather than a
# missed check. It runs from _assert_status_names_free() at the point where the last of them
# exists — this dict is kept alive for it instead of being deleted here.
STATUS_ALL_NAMES = dict(_seen_status_names)
del _seen_status_names

STATUS_ARROWS = {1: "↑", -1: "↓", 0: ""}
# Which axes the model-facing bar speaks for, and in this order. `trust` first because it is the
# one axis every campaign has whether or not the deeper layer was ever switched on.
STATUS_BAR_FIELDS = ("trust", "affection", "liking", "desire", "fear",
                     "submission", "shame", "mindbreak", "corruption")
# ⤴ the deferred half of the fourth combo guard. A composite that claims to speak for an axis the
# bar never prints would leave that axis' own word beside it — the "two descriptions of one thing"
# this layer exists to end. `grudging` is the shape to watch: it READS `resentment`, which is not a
# bar axis, and therefore must not claim to cover it.
for _nm, _mins, _maxs, _cov in STATUS_COMBOS:
    for _f in _cov:
        assert _f in STATUS_BAR_FIELDS, (
            f"คอมโบ {_nm!r} บอกว่าพูดแทน {_f!r} แต่แกนนั้นไม่ได้อยู่บนบาร์")


def status_mode(cfg: dict) -> bool:
    """Does the bar carry WORDS instead of figures? Ships ON (เจ้านายเคาะ 2026-08-08).

    A switch rather than a rewrite, and the reason is the one rellabels wrote down: a button that
    claims to turn a feature off has to restore the previous behaviour exactly, or it is a second
    untested mode pretending to be the old one. Off here means the numeric bar, byte for byte."""
    return bool((cfg or {}).get("status_mode", True))


def status_band(field: str, value) -> str:
    """The name this number falls under. "" when the axis has nothing to say at this level —
    which is the correct answer for the bottom band of anything that starts at zero, and is what
    keeps a quiet character's line short."""
    try:    v = int(value)
    except (TypeError, ValueError): return ""
    for floor, name in STATUS_BANDS.get(field, ()):
        if v >= floor:
            return name
    return ""


def combo_is_mature(mins: dict, maxs: dict, covers) -> bool:
    """Does this composite READ anything the mature layer owns? Checks the floors and ceilings, not
    just `covers` — `grudging`'s note is the precedent: a row may read an axis it does not claim to
    speak for, and a composite built out of an axis the campaign is not running would put an
    intimate word on the bar of a campaign that has the switch off. `skill` counts: it is derived
    from the act ledger. 6 of the 13 rows are mature by this test, and the 7 that remain
    (venomous · grudging · drawn-but-distrustful · craving · impassioned · steadfast · platonic)
    are exactly the ordinary-relationship half."""
    return bool((set(mins or {}) | set(maxs or {}) | set(covers or [])) & H._MATURE_COMBO_KEYS)

def status_combo(rel: dict, mature: bool = True) -> tuple:
    """First matching multi-axis state, as (name, fields it speaks for). ("", []) when none.

    `mature` defaults True so every existing caller and test keeps the behaviour it was written
    against; the gate is opt-in at the sites that know the campaign's switch."""
    rel = rel or {}
    def _v(f):
        # `skill` is the one VIRTUAL field here: it has no key of its own because it is a result
        # (her sheet + what this pair has done), and a value that is a conclusion must not get a
        # home where it can drift away from what produced it. Computed on the spot, from the top
        # channel — the same one the bar names.
        if f == "skill":
            return H.skill_top(rel)[1]
        try:    return int(rel.get(f, H.REL_NEUTRAL if f in H.REL_NEUTRAL_START else 0) or 0)
        except (TypeError, ValueError): return 0
    for name, mins, maxs, covers in STATUS_COMBOS:
        if not mature and combo_is_mature(mins, maxs, covers):
            continue
        if all(_v(f) >= n for f, n in mins.items()) and all(_v(f) <= x for f, x in maxs.items()):
            return name, list(covers)
    return "", []


def status_bar_fields(mature: bool) -> tuple:
    """STATUS_BAR_FIELDS minus whatever the mature layer owns. Same shape as mature_axes and for
    the same reason — one list, filtered at the point of use, never a second copy kept by hand."""
    return tuple(f for f in STATUS_BAR_FIELDS if mature or f not in H.MATURE_ONLY_AXES)

def status_words(rel: dict, fields, moves: dict = None, mature: bool = True) -> list:
    """The model-facing description of a bond: composite first, then whatever it did not cover.

    `moves` is the direction each axis went THIS turn, recorded by _apply_rel_deep. It is here
    because a band alone cannot say that anything happened: 88 → 94 is "ไว้ใจสุดใจ" both times, and
    a scene that earned something would read as a scene where nothing did. One arrow costs three
    bytes and is the difference between a state and a story."""
    moves = moves or {}
    out, done = [], set()
    combo, covers = status_combo(rel, mature)
    if combo:
        out.append(combo)
        done.update(covers)
    for f in fields:
        if f in done:
            continue
        name = status_band(f, rel.get(f))
        if not name:
            continue
        out.append(name + STATUS_ARROWS.get(moves.get(f, 0), ""))
    return out
# The two that go through bond_step. Named rather than inferred from the table so that adding a
# third axis to BOND_MOVES later cannot silently opt it into the brake as well.
BOND_BRAKED = frozenset({"trust", "affection"})
STAGE_UP, STAGE_HOLD, STAGE_BACK = "ขอขึ้น", "อยู่ที่เดิม", "ถอย"
STAGE_MOVES = {STAGE_UP: 1, STAGE_HOLD: 0, STAGE_BACK: -1,
               "up": 1, "hold": 0, "back": -1, "down": -1}
# Desire needed to ENTER each stage. The CPFSM paper's point in our idiom: a request to advance is
# an input to the machine, not the transition itself — the ladder decides, and it can say no.
STAGE_DESIRE_FLOOR = (0, 20, 40, 60, 80)
REL_DELTA_CAP_DEFAULT = 15   # armed via cfg['rel_delta_cap']; 0 = off (ships OFF — it changes how
                             # trust/affection have behaved in every campaign to date)
FEAR_DECAY_PER_DAY       = 1   # fear fades if nothing renews it (Raana: states drift daily)
RESENT_GROW_PER_DAY      = 1   # …while resentment GROWS if the cause is never addressed
# ── A high bond is something you KEEP, not something you reached (เจ้านายเคาะ 2026-08-08) ──────
# The measured complaint: every axis that could move had stopped. Across the two long campaigns
# desire sat at 100/96/100, trust at 100/88/92, and the stage ladder was topped out — so the last
# stretch of the story ran on values that could no longer say anything, because there was nothing
# left for them to say.
#
# Masters of Raana's answer to the identical problem, and the reason a ceiling is not the thing to
# raise: above Loving (75) affection has a 50% chance of dropping a point a day and settles back at
# 74 unless it is actively maintained, and only Undying (110+) stops decaying at all. High is a
# STATE THAT COSTS SOMETHING TO HOLD, not a milestone that was passed.
#
# เจ้านายเลือกตัวเลือกที่ ② — เบากว่า Raana: the floor sits at 85 rather than 75, so an ordinary
# strong bond is left completely alone and only the very top of the range has to be kept up.
#
# Deliberately NOT random, unlike Raana's coin flip: this engine's whole discipline is that a value
# is reproducible from the log, and a probabilistic drift would make every regression run disagree
# with the last one for no gain in feel.
#
# The interesting half is how this meets the brake that was already there. bond_step truncates a
# fractional gain to zero, so at 88 an ordinary "ขึ้น" is worth 4 × (100−88)/50 = 0.96 → 0, while
# the drift is worth a whole −1. The two settle at the point where warmth can still pay for itself
# (~87 for trust, ~79 for affection with its ×0.6) and only "ขึ้นมาก" — something a person would
# actually remember — buys anything above that. That is Raana's design conclusion arrived at from
# our own arithmetic, and it is why the floor did not need to be paired with a new gain rule.
BOND_DECAY_ABOVE   = 85
BOND_DECAY_PER_DAY = 1
# Losses are never taken below the floor, so a bond sitting at or under it is untouched forever —
# this can only ever remove the part of a value that was above the line.
# `liking` rides along from the day it starts moving (P3); it begins at REL_NEUTRAL, so until then
# the loop simply never reaches it. Listed now rather than later because the omission would be
# invisible: a new axis that quietly never decays looks exactly like one that is holding steady.
BOND_DECAY_FIELDS  = ("trust", "affection", "liking", "desire")
RESENT_MAX               = 30  # hidden, Raana's Anger range
RESENT_CUE_AT            = 10
# ขอบที่ความเสื่อมเริ่มเปลี่ยน *พฤติกรรม* ไม่ใช่แค่เปลี่ยนตัวเลข — ผูกกับ STATUS_BANDS["corruption"]
# ทั้งคู่ (60 = corrupted · 85 = depraved) เพื่อให้คำที่โมเดลอ่านเปลี่ยนพร้อมกับสิ่งที่เครื่องสั่ง
CORRUPT_OPENLY_AT        = 60
CORRUPT_PUBLIC_AT        = 85

def _move_delta(v, table: dict = None) -> int:
    """Label → signed step. Unknown or absent label = 0 — never a guess, never a partial credit."""
    t = table or H.REL_MOVES
    s = str(v or "").strip()
    return t.get(s, t.get(s.lower(), 0))

def stage_index(rel: dict) -> int:
    try:    return H.REL_STAGES.index(str((rel or {}).get("stage") or H.REL_STAGES[0]))
    except ValueError: return 0

def stage_ceiling(mature: bool) -> int:
    """Highest rung this campaign may CLIMB to. One definition, because the second pass has to
    describe the same ladder move_stage enforces — the two drifting apart is exactly the bug this
    replaced: NpcLabels.txt spelled the rungs out as ยังไม่มีอะไร→จีบ→จูบ and so never asked to
    climb past จูบ even in a campaign whose ceiling was two rungs higher."""
    return len(H.REL_STAGES) - 1 if mature else H.REL_STAGE_CAP_BASE

def stage_next_name(rel: dict, mature: bool) -> str:
    """The rung a ขอขึ้น would ask for, or "" when there is nowhere left to climb."""
    cur = stage_index(rel)
    return H.REL_STAGES[cur + 1] if cur < stage_ceiling(mature) else ""

def move_stage(rel: dict, label, mature: bool = False) -> tuple:
    """Engine-owned ladder step. Returns (new_stage, moved:int, reason).

    Advancing is gated; retreating never is — a character may always pull back. Gates, in order:
    the mature ceiling, a recorded refusal or open defiance blocks outright, a boundary naming the
    next rung blocks it permanently, and the rung itself has a desire floor. One rung per turn,
    maximum, always.

    The ceiling is what the switch actually buys here (เจ้านายเคาะ 2026-07-31): the first three
    rungs are ordinary storytelling and run in every campaign, the last two are the adult ones and
    need the layer on. Retreat is never capped — a save that already sits above the ceiling because
    the layer was on earlier keeps its stage and can always walk back down. It just cannot climb."""
    cur  = stage_index(rel)
    step = _move_delta(label, STAGE_MOVES)
    if step <= 0:
        if step < 0 and cur > 0:
            return H.REL_STAGES[cur - 1], -1, "retreat"
        return H.REL_STAGES[cur], 0, "hold"
    ceiling = stage_ceiling(mature)
    if cur >= ceiling:
        return H.REL_STAGES[cur], 0, "top" if cur >= len(H.REL_STAGES) - 1 else "mature-off"
    comply = H.compliance_of(rel)
    if comply in H.COMPLY_BLOCKING:
        return H.REL_STAGES[cur], 0, "blocked:" + comply
    nxt = H.REL_STAGES[cur + 1]
    if any(nxt in str(b) for b in (rel.get("boundaries") or [])):
        return H.REL_STAGES[cur], 0, "boundary"
    try:    desire = int(rel.get("desire", 0))
    except (TypeError, ValueError): desire = 0
    if desire < STAGE_DESIRE_FLOOR[cur + 1]:
        return H.REL_STAGES[cur], 0, f"desire<{STAGE_DESIRE_FLOOR[cur + 1]}"
    return nxt, 1, "advance"

# ── The meter, and the ladder that lets it push back ─────────────────────────────────────────
# Degrees of Lewdity's actual shape, in our units. Two things are borrowed and one is refused:
#   BORROWED · the meter moves on in-game MINUTES, not per turn. Forty turns of conversation
#     inside twenty minutes must move it twenty minutes' worth, or a talky scene reads as hours.
#   BORROWED · experience sets the RATE, not the value. DoL's purity does not gate anything; it
#     multiplies (+1/min at 7/7 vs +7/min at 1/7, a 7× spread). Ours does the same through
#     sensitivity_tier, which is DERIVED from the permanent tracks and never stored.
#   REFUSED  · a single universal refractory period. DoL and The Company both assume the linear
#     excitement→plateau→peak→resolution model; the circular (Basson) model that superseded it for
#     half the population says desire can FOLLOW arousal and that a refractory phase is not
#     universal at all. So ours is per-character and may legitimately be 0.
AR_LABELS = {"ไม่มี": 0, "จุดประกาย": 8, "ขึ้น": 18, "พุ่ง": 35, "ถึงจุดสูงสุด": -1,
             "none": 0, "spark": 8, "rise": 18, "surge": 35, "peak": -1}
AR_PEAK_SENTINEL   = -1

def ar_label(raw, mature: bool) -> str:
    """The label an arousal step is allowed to act on, for this campaign.

    เจ้านายเคาะ 2026-07-31 (รอบทางกลาง): the METER runs everywhere — being flustered is ordinary
    human texture and a story that cannot see it writes people as furniture. The top value is the
    one that is not ordinary, so it is the one the switch buys. Filtering here rather than at each
    call site means there is exactly ONE place where a switched-off campaign could ever reach the
    peak path, and it is this return: with the layer off the top label degrades to the rung below
    it rather than being thrown away, because the fiction did still escalate — the engine simply
    will not take the turn over about it."""
    s = str(raw or "").strip()
    if not s:
        return ""
    if mature:
        return s
    return "พุ่ง" if AR_LABELS.get(s, AR_LABELS.get(s.lower(), 0)) == AR_PEAK_SENTINEL else s
AR_DECAY_PER_HOUR  = 25
AR_AFTER_PEAK      = 5
AR_REFRACTORY_DIV  = 3        # inside the refractory window an incoming label is worth a third
# …and a REPEATED peak inside that window is not a peak at all. The divisor above says the body
# cannot climb at full rate again so soon; the peak sentinel returned out of arousal_step BEFORE
# it was ever reached, so the one label that matters most was the one thing refractory never
# touched. Measured on real play (Zombie Apocalypse T230-244, 2026-08-08): the Auditor sent
# ถึงจุดสูงสุด on SEVEN of the fourteen turns after a peak, each one firing PC_PEAK — a cue that is
# mandatory by construction ("MANDATORY THIS TURN … as the central event of this turn"). The
# narration obeyed all seven, which is the structural repetition three previous rounds chased at
# the level of words (freq_penalty, the worn-phrase list, ROOM) without ever looking here.
# Demoted rather than dropped: the Auditor did see the scene at its most intense, so the meter
# still takes the strongest ORDINARY label (and the voice ladder still speaks) — what it no longer
# does is replay the beat.
AR_REFRACTORY_PEAK = "พุ่ง"
SENS_TIERS  = {"ไม่คุ้นเคย": 0.6, "ปกติ": 1.0, "ไวง่าย": 1.5}
SENS_COLD_BELOW, SENS_EASY_AT = 20, 60
# The ladder. Deliberately the same three-rung shape as hp (HP_WEAK / HP_CRIT / collapse), because
# that shape has been live and uncontested for a week and the Narrator prompt already teaches it.
# These are DEFAULTS: every rung and rate is read live from cfg each turn, so the feel can be
# retuned mid-story without a restart (and a test campaign can move a rung into reach without
# waiting on the model to climb there).
AR_WARM, AR_HIGH, AR_PEAK = 55, 85, 100
AR_MAX = 100                       # the meter's hard range — the rung is tunable, the scale is not
# A fourth rung, BELOW all of the above and belonging to the voice layer alone (2026-08-07,
# voxlist). Everything from AR_WARM up is shared with PC_AROUSED/URGENT/PEAK, and that sharing is
# deliberate — see vox_state. This one is not shared with anything, because there IS nothing down
# here: no arousal cue fires below AR_WARM, so a rung placed under it cannot contradict a cue that
# does not exist.
#
# It is here because of a gap measured on real play (T197-200, Zombie Apocalypse). AR_AFTER_PEAK
# drops the meter to 5 the moment a peak lands, and an ordinary "ขึ้น" is worth 18, so a scene that
# simply CONTINUES afterwards spends 3-4 turns climbing back to 55 — during which the engine sends
# no voice cue at all and the narration falls back to "เสียงคราง…" every time. Those four turns are
# not silent in the story; they were only silent in the wiring.
#
# 2026-08-08 (peakloop): 20 → 10, and the first number here chosen from a sweep rather than picked.
# 20 was reasoned from AR_AFTER_PEAK(5) + one "ขึ้น"(18) = 23, which is what the meter does OUTSIDE
# the refractory window. Inside it — which is precisely the window this rung exists for — the same
# label is worth a third, so the meter parks at 13-19 and the rung never fired: measured over the
# 14 turns after the T230 peak, `stirring` fired ZERO times. Swept every candidate against all 176
# metered turns of Zombie Apocalypse: every turn in the campaign sitting at ar≥10 is within two
# turns of a labelled intimate turn, i.e. the tail of a live scene rather than an ordinary one, so
# 10 costs no quiet turn its quiet. Below it lies 1-9, where AR_AFTER_PEAK(5) parks a body that is
# genuinely done — and that state already has a voice of its own in PC_VOICE_MOD[spent].
AR_STIR = 10

def ar_dials(cfg: dict) -> dict:
    """The ladder's live numbers. Kept ordered and in range whatever lands in Settings: a typo
    must not be able to put PC_PEAK below PC_AROUSED and silently rewire which rung fires."""
    def _i(k, d):
        try:    return int((cfg or {}).get(k, d))
        except (TypeError, ValueError): return d
    warm = max(1, min(AR_MAX, _i("ar_warm", AR_WARM)))
    high = max(warm + 1, min(AR_MAX, _i("ar_high", AR_HIGH)))
    peak = max(high + 1, min(AR_MAX, _i("ar_peak", AR_PEAK)))
    # Clamped UNDER warm for the same reason the three above are ordered: a typo must not be able to
    # put the quietest rung over a louder one and silently rewire which cue fires.
    stir = max(1, min(warm - 1, _i("ar_stir", AR_STIR)))
    return {"stir": stir, "warm": warm, "high": high, "peak": peak,
            "decay": max(0, _i("ar_decay_per_hour", AR_DECAY_PER_HOUR))}

def sensitivity_tier(it: dict) -> str:
    """Derived from the permanent tracks, never stored (class ④ — a stored conclusion is a
    conclusion that can drift away from what produced it).

    A fresh PC lands in the SLOWEST band, and that is the mechanic working, not a bug: DoL's
    characters start at maximum purity and build at +1/min, reaching +7/min only at the far end.
    The band is named ไม่คุ้นเคย rather than เย็นชา (as first drafted) because what it measures is
    inexperience, not coldness — the number rises with what the story has actually been through."""
    try:    exp = int((it or {}).get("exp_intimacy", 0))
    except (TypeError, ValueError): exp = 0
    return "ไม่คุ้นเคย" if exp < SENS_COLD_BELOW else ("ไวง่าย" if exp >= SENS_EASY_AT else "ปกติ")

def peak_refused(state: dict, label: str, now_min: int, cfg: dict,
                 default_min: int = None) -> bool:
    """True when this turn's label says PEAK but the body is still inside its refractory window.

    Lives beside in_refractory rather than inside arousal_step so that the ONE caller which has to
    say something about it (the PC cue chain) asks the same question the meter did, instead of
    re-deriving the rule and drifting from it. See AR_REFRACTORY_PEAK."""
    if not label:
        return False
    gain = AR_LABELS.get(label, AR_LABELS.get(label.lower(), 0))
    return gain == AR_PEAK_SENTINEL and in_refractory(state, now_min, cfg, default_min)

# ── สองร่างกาย สองหน้าต่างพัก (เจ้านายเคาะ 2026-08-16, npcrefract) ────────────────────────────
# The window was ONE number for both sides from the day it was written, and the measurement is why
# it is now two. `refractory_default_min` is 60 in-game minutes; an ordinary conversational turn
# advances ~8, so a character who peaked could not peak again for roughly SEVEN turns — longer than
# most scenes last. Swept every logged turn across all campaigns: the Auditor reported
# ถึงจุดสูงสุด for an NPC 54 times, and ELEVEN of those were refused by this window and turned into
# NPC_OVERSTIM instead, all of them clustered in the two turns after a peak that did land
# (ไปไหนดี T114-118 around T117, T190-196 around T193). The cue เจ้านาย asked for was therefore
# unreachable in exactly the scenes it was built for, and the only way to get it was to write the
# moment by hand in the player's own input.
#
# 🔑 WHAT THE WINDOW IS ACTUALLY FOR, and why 15 keeps it. peakloop (2026-08-08) measured the real
# failure: the Auditor sent the peak label on SEVEN of the fourteen turns after one peak while the
# scene was WINDING DOWN, and the narration replayed the same beat seven times. That is a report
# repeating ACROSS ADJACENT TURNS — two turns of quiet is the whole of what it takes to break it.
# Sixty minutes was never measured against anything; it was the PC's number, borrowed.
NPC_REFRACTORY_DEFAULT_MIN = 15    # ≈2 turns — เจ้านายเคาะ · tune with `npc_refractory_default_min`
def npc_refractory_min(cfg: dict) -> int:
    """How long a CHARACTER's body stays past-it, in in-game minutes. 0 disables the window.

    Read live from cfg like every other dial in this layer, so the feel can be tuned without a
    restart. Deliberately NOT `refractory_default_min or NPC_...` — a configured 0 means "no window
    at all" and the falsy-or idiom would silently restore the default, which is the trap
    `_auditor_recall_budget` was written to close (2026-07-30)."""
    v = (cfg or {}).get("npc_refractory_default_min", NPC_REFRACTORY_DEFAULT_MIN)
    try:    return max(0, int(v))
    except (TypeError, ValueError): return NPC_REFRACTORY_DEFAULT_MIN

def in_refractory(it: dict, now_min: int, cfg: dict, default_min: int = None) -> bool:
    """`default_min` is the fallback for a body that carries no per-character length: the PC's side
    passes nothing and keeps `refractory_default_min` exactly as before, the cast's side passes
    npc_refractory_min(cfg). A per-character `refractory_len_min` still wins over both."""
    peak = (it or {}).get("peak_at_min")
    if peak is None:
        return False
    ln = (it or {}).get("refractory_len_min")
    if ln is None:
        ln = int((cfg or {}).get("refractory_default_min", 60) or 0) \
             if default_min is None else int(default_min)
    ln = int(ln)
    return ln > 0 and (now_min - int(peak)) < ln

# ── The permanent tracks, and the rule that gives a scene weight (รอบ 4) ─────────────────────
# DoL's real engine, and the thing that makes its stories land: the same event does not mean the
# same thing to two characters who have been through different amounts. Two rise-only tracks
# record what this PC has actually done; the gap between what a scene DEMANDS and where the track
# sits decides whether the scene builds them or damages them.
#   demand ≈ level  → within reach: mental_state recovers a little, the track creeps up
#   demand ≫ level  → past what they can carry: mental_state drops, hands shake, `shaken` is added
# The tracks themselves NEVER fall (rule ③): experience is not a mood, and a character does not
# become naive again by waiting.
#
# 🔑 What this block LOST on 2026-08-08 (pcslim), and why — measured over 694 logged turns of real
# play, not argued: the third track `deviancy` was named by the Auditor 0 times out of the 175
# turns that sent `exp` at all, and the trauma counter this rule used to bank into fired its cue
# 105 times in one campaign while the prose it was supposed to bend stayed flat (1.37 vs 1.35
# marker/1,000 ch against the turns where it was silent). What SURVIVED is the half that measured
# as real: the over-level path still drops mental_state and still adds `shaken`, which fired 27
# times across the two long campaigns and moves numbers the story cannot ignore.
EXP_TRACKS      = ("exp_intimacy", "exp_exposure")
EXP_ALIASES     = {"intimacy": "exp_intimacy", "exposure": "exp_exposure",
                   "ความใกล้ชิด": "exp_intimacy", "การเปิดเผย": "exp_exposure"}
# The top rung went 80 → 100 on 2026-08-09, and it closes a documented dead end rather than
# retuning anything: a track may only creep toward what a scene DEMANDED, so a table whose highest
# demand was 80 made 80 the real ceiling of a 0-100 lane. Both long campaigns had been parked there
# for dozens of turns (T241 / T235) with nothing left that could move them.
#
# Nothing below 80 changes shape. The over-level test is `demand - level > OVERLEVEL_GAP`, so at
# every level that could already be reached the branch taken is the same one as before (at lvl 0 a
# peak was over-level at 80 and is over-level at 100; at lvl 75 it was within reach at 80 and is
# within reach at 100). The only levels whose behaviour differs are the ones that were frozen.
EXP_DEMAND      = {"จุดประกาย": 15, "ขึ้น": 35, "พุ่ง": 60, "ถึงจุดสูงสุด": 100,
                   "spark": 15, "rise": 35, "surge": 60, "peak": 100}
EXP_STEP        = 3     # a scene within reach nudges the track; nothing here moves fast
EXP_OVER_STEP   = 1     # …and one that went PAST them still teaches, just less. Never 0: a zero
                        # here is what made the gate unopenable (see _apply_experience).
OVERLEVEL_GAP   = 30    # how far past the track a scene has to reach before it costs
EXP_MAX         = 100   # ceiling on a track itself (the demand table caps the climb well below it)


# ── The act ledger (รอบ 7, 2026-08-03) ───────────────────────────────────────────────────────
# What the permanent tracks above CANNOT answer: "has this pair done this before?" The tracks are a
# property of the PC alone and they saturate, so by mid-campaign they say the same thing about every
# scene. The Narrator meanwhile sees ~30 recent messages, which by T190 covers none of what the pair
# did at T110 — so it writes the twentieth time like the first. Every game that does this well
# (DoL's per-act statistics, Free Cities' per-slave counters) keeps three separate layers, and the
# reason is that they answer three different questions: how many times (history), how well
# (competence), and with whom the first time was (story). This is the first layer; competence stays
# DERIVED (see acts_grade) because a stored result is a result that can drift from its source.
#
# Keyed by BODY PART, never by the name of an act — parts are a closed set, act names are not.
ACT_KEYS = ("touch", "kiss", "hand", "mouth", "chest", "body", "sex", "anal")
ACT_ALIASES = {
    "สัมผัส": "touch", "กอด": "touch", "จับมือ": "touch", "hold": "touch", "embrace": "touch",
    "จูบ": "kiss",
    "มือ": "hand",
    "ปาก": "mouth", "oral": "mouth",
    "หน้าอก": "chest", "อก": "chest", "breast": "chest",
    "ลำตัว": "body", "ต้นขา": "body", "ขา": "body", "เท้า": "body", "thigh": "body", "feet": "body",
    "ร่วมเพศ": "sex", "เพศสัมพันธ์": "sex", "vaginal": "sex", "penetrative": "sex",
    "ทวาร": "anal",
}
ACT_SIDES = {"g": "acts_give", "r": "acts_take"}   # g = the PC did it · r = it was done to the PC
ACT_FAMILIAR_AT = 3    # …times before a pair stops being told this is new ground for them

# ════════════════════════════════════════════════════════════════════════════════════════════
#  สมุดนับครั้ง v2 — เจ้านายเคาะใหม่ทั้งชุด 2026-08-09 · ของเก่าโละทิ้ง
# ════════════════════════════════════════════════════════════════════════════════════════════
# "ผิว(ส่วนไหนก็ได้นอกจากที่ระบุ) มือ ปาก หน้าอก ช่องคลอด ทวาร ให้ยึดที่ให้ไปแทนอันเก่าเลยอันเก่าโละทิ้ง
#  วิธีการนับให้นับแค่อย่างเดียวคือ จำนวนครั้งที่ทำให้อีกฝ่ายเสร็จ … ที่เพิ่มมาอีกหนึ่งอันก็คือ จุดสุดยอด
#  หมายถึงเฉพาะจุดสุดยอดของผู้หญิงเท่านั้น"
#
# This is NOT a rename of ACT_KEYS and the two must not be merged. They count different events and
# are asked for separately (เจ้านายเคาะ: "แยกเป็น 2 ชุดคำ"):
#
#   ACT_KEYS   every turn · what the scene TOUCHED · drives the voice layer, the first-time/
#              done-before cues, the stage ladder and the sensitivity multiplier. ~75% delivery,
#              and everything hanging off it is designed to be fine when it is missing.
#   FIN_KEYS   only on a turn the ENGINE has already ruled a climax · what FINISHED him, and how
#              many times. One direction only (เจ้านายเคาะ: "ทางเดียวคือ เธอทำให้ PC เสร็จ").
#
# Counting only finishes is the whole point of the redesign: `ปาก 5` now means she finished him
# with her mouth five times, not that a mouth appeared in five scenes. Fifty turns of oral that
# never finished him leave the row at zero, and that is the intended reading.
FIN_KEYS = ("ผิว", "มือ", "ปาก", "หน้าอก", "ช่องคลอด", "ทวาร")
FIN_ALIASES = {
    "ผิว": "ผิว", "skin": "ผิว", "ต้นขา": "ผิว", "thigh": "ผิว", "ลำตัว": "ผิว", "body": "ผิว",
    "หน้าท้อง": "ผิว", "belly": "ผิว", "ก้น": "ผิว", "หลัง": "ผิว",
    "มือ": "มือ", "hand": "มือ", "handjob": "มือ", "นิ้ว": "มือ",
    "ปาก": "ปาก", "oral": "ปาก", "mouth": "ปาก", "blowjob": "ปาก", "ลิ้น": "ปาก",
    "หน้าอก": "หน้าอก", "อก": "หน้าอก", "เต้า": "หน้าอก", "breast": "หน้าอก", "chest": "หน้าอก",
    "ช่องคลอด": "ช่องคลอด", "vaginal": "ช่องคลอด", "vagina": "ช่องคลอด", "sex": "ช่องคลอด",
    "ร่วมเพศ": "ช่องคลอด", "เพศสัมพันธ์": "ช่องคลอด", "penetrative": "ช่องคลอด",
    "ทวาร": "ทวาร", "anal": "ทวาร", "anus": "ทวาร",
}
FIN_N_MAX = 9          # ceiling on the one numeric slot in the schema — see _fin_count
FIN_PEAK_MAX = 9       # …and on hers

# Which of HER thirteen points a finish trains. เจ้านายเคาะ (ก) 2026-08-09: the organ that was
# USED is the one that grows — "ปากของเธอไวขึ้น" — so this maps a channel to the part of the
# person performing it, which is the opposite direction to ACT_SENS_POINTS (that one maps an act to
# the part of whoever RECEIVED it). Both exist because both questions are real.
#
# `มือ` has no row on purpose: hands are not among the thirteen points, so a hand cannot become
# more sensitive in this model. Better an honest gap than a point picked because the table looked
# incomplete without one.
FIN_SENS_POINTS = {
    "ผิว":       ("skin",),
    "ปาก":       ("mouth", "tongue"),
    "หน้าอก":    ("chest", "nipple"),
    "ช่องคลอด":  ("gen_core", "gen_tip"),
    "ทวาร":      ("anus", "butt"),
}
# What a turn is worth to a point's own pool. Priced off the real logs (P0.2, 694 turns): the
# busiest point in a 245-turn campaign was reached on 76 turns and a finish landed 5.2 times per
# 100 turns. At these two numbers a campaign moves its most-used point roughly 20 → 50 — one and a
# half bands — which is what "เล่นทั้งแคมเปญไต่ได้ 1-2 แถบ" was asked to mean. A point nobody
# plays with stays where it was rolled, which is also correct: a body is not trained by neglect.
SENS_TOUCH_XP  = 0.5   # …for a turn that merely reached the point
SENS_FINISH_XP = 3.0   # …and for the channel that actually finished him

def _fin_named(iu: dict) -> str:
    """Which channel finished him this turn, canonicalised. "" when the model named none."""
    s = str((iu or {}).get("finish_by") or "").strip()
    if not s:
        return ""
    return FIN_ALIASES.get(s.lower(), FIN_ALIASES.get(s, ""))

def _fin_count(raw, cap: int) -> int:
    """How many times, from the ONE numeric slot the schema allows. 1 when unreadable.

    Measured before it was allowed to exist (P0.3, 2026-08-09, 60 live calls): asked for an
    integer, the model got the count right 30/30 including a scene worth 3 and one worth 5, and
    named a channel on 0 of the 9 control reps where nothing finished. That is the opposite of the
    house rule that words beat numbers — and it does not contradict it, because that rule was
    measured on a VALUE THE MODEL HAD TO CARRY ACROSS TURNS. This is a count of events in the
    prose directly in front of it: reading, not remembering.

    Still clamped rather than trusted: a slot that can only ever be 1-9 cannot turn a parse
    accident into a ledger of forty."""
    try:    n = int(raw)
    except (TypeError, ValueError): return 1
    return max(1, min(cap, n))
