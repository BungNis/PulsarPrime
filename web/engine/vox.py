"""Voice cues, acts ledger, finish

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
ACT_CUE_CAP     = 3    # how many act cues one turn may spend; a whole scene of them is noise

# ─── Voice layer (VOX) — 2026-08-04 ───────────────────────────────────────────────────────────
# เจ้านาย: "อยากเพิ่มระบบเสียงครางเข้ามาเป็นส่วนหนึ่งของโหมดผู้ใหญ่ … ไม่เอา อ่า แล้วนะ น่าเบื่อ".
#
# Measured on ไปเรื่อยๆ T164-193 (tests/vox_layer_measure.py, free, reads Eternal_Logs only) before
# any of this existed — 27 intimate turns:
#     voice track           93% of turns, but SEVEN distinct words, and the most frequent of them
#                           (กระซิบ, 26×) is a speaking volume rather than a vocalisation at all
#     obstructed voice      0 occurrences — the axis เจ้านาย called mandatory did not exist
#     action track          ~0 as SOUND. What registered was adjectives of state (เปียก/ชื้น);
#                           every actual onomatopoeic form scored zero
#     locked phrasing       กระซิบ in 67% of turns, เสียงแหบ 43%, สั่นระริก 40%
#
# So the deficit is not "not enough words" and the fix is NOT a word list. Two independent results
# say a list loses here: [WORN_PHRASING] handed the Narrator its own recycled phrases and was
# violated on 13 of 30 turns while the metric got WORSE (0.77→1.05), and the same block cost 64,000
# re-billed tokens a turn by sitting at the tail (2026-08-04-worncache). What has worked on this
# engine every time is the GameClock shape: the engine owns the STATE, the model owns the WORDS.
#
# Hence: the taxonomy and every rule live in Prompts/Narrator/Mature/48_voice.txt — static bytes in
# the `core` block, which is cached and, being under Mature/, is never even read by a campaign with
# 18+ switched off. Only the per-turn STATE is computed here, and it rides brief.signals, a channel
# that already changes every turn, so it adds nothing to the prompt-cache bill.
#
# The backbone (PC_VOX/NPC_VOX) is derived from the arousal meter the engine holds itself, so it
# fires on 100% of qualifying turns. The enrichment cues below it read this turn's acts, which the
# Auditor lands ~75% of the time — they are therefore strictly OPTIONAL detail. Nothing degrades
# when they are absent, which is the whole reason the ladder is not built out of them.
VOX_CUE_CAP = 2        # ACT-derived enrichment cues per turn; the ladder cue is always allowed, and
                       # VOX_ROOM has its own slot outside this cap — see vox_scene_cues for why

def vox_mode(cfg: dict) -> bool:
    """Is the voice layer on? เจ้านาย 2026-08-04 — "ตามปุ่มเนื้อหาผู้ใหญ่": it follows the mature
    switch, so there is no second thing to remember to turn on. Every caller sits inside a branch
    the mature layer already gates, so a campaign with 18+ off never reaches this at all. The key
    exists to let an A/B run on a fixture while a real session is being played (the same reason
    narrate_worn_ban is whitelisted). Off is a true and SILENT revert — checked before anything is
    built, so no cue is produced and no byte is spent."""
    v = (cfg or {}).get("narrate_vox", True)
    return not (v is False or str(v).strip().lower() in ("false", "0", "off", "no"))

def vox_state(ar: int, dial: dict, peaked: bool = False) -> str:
    """Where a meter sits on the voice ladder: stirring → held → slipping → breaking.

    The top three run on deliberately the SAME ar_warm/ar_high/ar_peak thresholds that
    PC_AROUSED/PC_URGENT/PC_PEAK already use. A second set of numbers would drift out of step with
    the cues they sit directly beside — a turn telling the model both "composure slips" and "the
    voice is fully controlled" is worse than no cue at all — and it would mean two dials to retune
    instead of one.

    `stirring` is the exception to that rule and does not break it: it sits BELOW every arousal cue
    in the system, so there is nothing at its height for it to contradict (see AR_STIR). It says the
    voice is entirely under control and only breath and throat are showing — which is exactly what
    the four turns after a peak actually are, and what the narration had no way to be told."""
    if peaked or ar >= dial["peak"]:
        return "breaking"
    if ar >= dial["high"]:
        return "slipping"
    if ar >= dial["warm"]:
        return "held"
    if ar >= dial.get("stir", H.AR_STIR):
        return "stirring"
    return ""

# Short on purpose. The full definition of each rung is in 48_voice.txt, which is cached; repeating
# it here would pay for the same text every turn in the one channel that is never cached.
# 2026-08-07 (voxrender): the plan for that round was to append "and here is how to SPELL that rung"
# to each line below, because these three read as pure description and that is what the narration
# was copying. Not done, and deliberately: [VOICE_SOUND_SHAPE] in 48_voice.txt now maps every rung
# to its written form in the block that IS cached, which buys the same instruction for nothing.
# Adding it here as well would pay per turn for text the model is already holding.
VOX_LADDER_NOTE = {
    "stirring": "nothing is being fought yet — what shows is breath (deeper, slower, arriving "
                "where it did not before) and what the throat does between words. Small, closed, "
                "easily mistaken for nothing.",
    "held":     "the voice is still theirs — what shows is breath, depth and timing, and a sound "
                "that begins is stopped before it becomes one.",
    "slipping": "control is failing at the edges — sound escapes between words or on an intake, "
                "and is cut the moment it is noticed.",
    "breaking": "control is gone — the sound is continuous and no longer being managed.",
}
# Which family of action-sound is physically live, by act slot. Mouth acts are listed in both maps
# on purpose: a mouth that is busy is simultaneously a source of sound and a thing in the way of one.
VOX_CONTACT_FAMILY = {"touch": "skin", "hand": "skin", "chest": "skin", "body": "skin",
                      "kiss": "mouth", "mouth": "mouth", "sex": "sex", "anal": "sex"}
VOX_MUFFLERS = ("kiss", "mouth")

# ─── น้ำเสียงประจำตัว · TIMBRE (เจ้านายสั่ง 2026-08-15, voxtimbre) ────────────────────────────
# เจ้านาย: "อยากให้เพิ่มลักษณะการส่งเสียง … เสียงทุ้ม เสียงแหลม หวีด ไพเราะ"
#
# WHAT THIS FIXES. The ladder above says how much of a voice its owner still governs, and
# [VOICE_BANK] hands out the sounds — but the bank is ONE set shared by the whole cast, so every
# character in every campaign has been drawing from the same twelve syllables. The ladder answers
# "how far gone", nothing has ever answered "who is making this sound".
#
# 🔑 THE FIELD IT READS IS NEW, AND THAT IS DELIBERATE — `core.voice.tone` ALREADY EXISTS AND IS
# THE WRONG FIELD. Measured on all 26 distinct cast members on disk before this was built: 13 carry
# a non-empty `tone`, and only FIVE of those describe a register at all ("เสียงทุ้มต่ำ กังวาน",
# "เสียงสูง ใส"). The other eight describe bearing — "สง่างามแต่แฝงความเก็บตัว", "มั่นใจเมื่อถนัด",
# "ลดพิธีเมื่อตรัสกับผู้ใกล้ชิด". Inferring a register out of that prose would be right about five
# characters and inventing for eight, which is the `Active_Laws` mistake exactly: the thing is not
# in the field named after it, and reading the wrong field returns emptiness that looks like data.
# So the register gets its own key, and the Auditor STATES it — the same shape as `sex_src:"manual"`.
#
# ⛔ NEVER PATTERN-MATCH THIS OUT OF THE STORY'S OWN LANGUAGE. VOX_MOD_STATUS says the rule two
# hundred lines up and it holds here for the same reason, with live examples: "สูง" is inside
# "รูปร่างสูง" and "ต่ำ" is inside "ต่ำต้อย". Every value below is a system key the Auditor picked.
#
# The names say TIMBRE and cannot be misread as INTENSITY — that mattered more than elegance,
# because this rides in the same bracket as the ladder rung (`NPC_VOX[name:breaking|reedy]`) and a
# tag that reads as both "fully gone" and "low" at once is worse than no tag at all.
VOX_TIMBRE = {
    "resonant": "a low voice with the chest in it — it carries, and it keeps its body when it "
                "breaks. Back vowels, low tones, length rather than height",
    "bright":   "a high clear voice, forward in the mouth — it rings rather than carries. Front "
                "vowels and high tones; at the top it goes thin without going harsh",
    "reedy":    "a small, narrow voice with an edge on it — nasal, closer to a whistle than to a "
                "note. It is the register that becomes a shriek at the top rather than a cry",
}
VOX_TIMBRE_ORDER = ("resonant", "bright", "reedy")
# ไพเราะ. A MODIFIER rather than a fourth register, because it is a quality and not a height: a
# resonant voice and a reedy one can each be musical or not, and folding it into the enum would
# have forced a choice between the two facts. What it switches on is the one device 48_voice.txt
# already calls this language's own — bending a real Thai word into a sound (อ้อย→อ้อยส์) — which
# needs a voice that stays musical while it comes apart, and is wrong for one that does not.
VOX_MELODIC_NOTE = ("this voice stays musical as it comes apart — pitch carries and slides rather "
                    "than breaking flat, so a bent word (see [VOICE_SPELLING]) belongs to it")

def voice_timbre(prof: dict) -> tuple:
    """(register, melodic) for one character, off `core.voice`. ("", False) when nobody set it.

    Silent when unknown, and that is the whole contract: an unset register must leave the cue byte
    for byte what it was before this layer existed, so a cast nobody has tagged behaves exactly as
    it did yesterday. A value outside the table is treated as unset rather than passed through —
    this string goes into a prompt, and an Auditor typo becoming an instruction is the failure mode
    that matters here."""
    core = (prof or {}).get("core")
    vo   = core.get("voice") if isinstance(core, dict) else None
    if not isinstance(vo, dict):
        return "", False
    t = str(vo.get("timbre") or "").strip().lower()
    return (t if t in VOX_TIMBRE else ""), bool(vo.get("melodic"))

def vox_ladder_cue(state: str, who: str = "", timbre: str = "", melodic: bool = False,
                   pool: str = "", offer=None) -> str:
    """One cue for one meter. `who` empty = the PC.

    `timbre` is APPENDED to the rung rather than replacing it, and the order is not cosmetic: the
    rung is what changed this turn and the register is what never changes, so the rung reads first
    and the register qualifies it. Both default off, which keeps every existing caller and every
    test written before 2026-08-15 producing the identical string.

    `pool`/`offer` (voxlane 2026-09-03) are the THIRD selector and they were appended at the END of
    the signature for the reason cardlane learned the hard way: a parameter inserted in the middle
    of a signature breaks every caller that passes positionally, silently. Both default off, so a
    caller that knows nothing about them still produces the pre-voxlane string byte for byte.

    🔑 สามตัวเลือกนี้ไม่ขัดกัน เพราะถามคนละคำถาม — และลำดับในสตริงคือคำตอบว่าใครคุมอะไร:
       รุ่ง = *เหลือการควบคุมแค่ไหน* · register = *เสียงนี้เป็นของใคร* · ถัง = *เสียงนี้สีอะไร*
       ส่วนตัวที่เลือก **ใบสุดท้าย** ยังเป็น 4 มิติเดิมของ [VOICE_VARY] ที่โมเดลถืออยู่."""
    if not state:
        return ""
    tb  = timbre if timbre in VOX_TIMBRE else ""
    # ถังก็ถูกกรองด้วย enum เหมือน timbre — ค่าที่เครื่องไม่รู้จักต้องถูกทิ้งเงียบ ๆ ไม่ใช่หลุดเข้า
    # พรอมต์ให้โมเดลเดาความหมายเอง (รอยเดียวกับ `voice_timbre` ที่ทิ้งค่านอกตารางมาตั้งแต่ 08-15)
    pl  = pool if pool in H.VOX_POOL_NOTE else ""
    tag = f"NPC_VOX[{who}:{state}" if who else f"PC_VOX[{state}"
    if tb:
        tag += f"|{tb}"
    if pl:
        tag += f"|{pl}"
    tag += "]"
    out = f"{tag} — {VOX_LADDER_NOTE[state]}"
    if tb:
        out += f" · {VOX_TIMBRE[tb]}"
        if melodic:
            out += f" · {VOX_MELODIC_NOTE}"
    return out + H.vox_pool_suffix(pl, offer or [])

def vox_scene_cues(db: Path, iu: dict, cfg: dict) -> list:
    """The optional half: what is in the way of the voice, what the bodies are doing, and what the
    scene is happening on. All three are DETAIL — the ladder carries the layer on its own, and each
    of these simply does not appear when its source is missing. Capped, because a turn that arrives
    carrying five sound cues is the stacking failure 48_voice.txt exists to forbid."""
    if not vox_mode(cfg):
        return []
    cues = []
    parts = _acts_named(iu, "g") + [k for k in _acts_named(iu, "r") if k not in _acts_named(iu, "g")]
    muffled = [k for k in parts if k in VOX_MUFFLERS]
    if muffled:
        cues.append(f"VOX_MUFFLED[{muffled[0]}] — a voice with something in the way of it is a "
                    "DIFFERENT sound, not a quieter one. Write what the obstruction does to it.")
    fam = [VOX_CONTACT_FAMILY[k] for k in parts if k in VOX_CONTACT_FAMILY]
    if fam:
        seen = sorted(set(fam))
        cues.append(f"VOX_CONTACT[{'|'.join(seen)}] — this contact makes sound nobody is choosing "
                    "to make. One such sound, inside the sentence describing what made it.")
    cues = cues[:VOX_CUE_CAP]
    # The surface is read from the world rather than inferred from the prose: a sofa answers
    # differently from a bed, and the Narrator has never once been told to let it answer at all
    # (B5 scored 3.7% in the pre-VOX baseline, on a single word).
    #
    # It gets its own slot, OUTSIDE the cap above. First version put it last and inside the cap,
    # and the live A/B (2026-08-04, 12 turns/arm) measured the consequence: kiss or mouth in a turn
    # produces MUFFLED + CONTACT, which fills a cap of two, so in an intimate scene — where those
    # acts are the norm — VOX_ROOM was never sent at all. B5 came back 0% and the honest reading
    # was not "the model ignored the cue" but "the model never received it". The surface is a
    # different AXIS from what the bodies are doing; it was never meant to compete with them.
    geo = H.load_json(db / "World" / "01_Geography.json")
    loc = ((geo or {}).get("current_location") or {}).get("name", "") if isinstance(geo, dict) else ""
    if loc:
        cues.append(f"VOX_ROOM[{loc}] — the surface under or against them answers the movement "
                    "on it. Let it, once, where it belongs.")
    return cues


# ─── Situation modifiers for the voice — 2026-08-07 (voxrender) ──────────────────────────────────
# เจ้านาย: "เสียงปกติที่ใช้กันในสื่อเอไอยังไม่ได้เอามาเลยด้วยในบางสถานการณ์".
#
# The ladder above answers exactly one question — how much of the voice its owner still holds — and
# nothing else about the situation reaches the model. Measured on Zombie Apocalypse, 198 turns: the
# turn where the PC is restrained, the turn after it is over, and an ordinary turn all arrive
# carrying the SAME cue set, so the same sound comes back on all three. That is the real reason the
# sounds repeat, and it is not a vocabulary problem: every field that separates those turns is
# already on disk and has never once been sent.
#
# ONE per turn, never a stack. 48_voice.txt forbids stacked sound cues in its own text, and
# VOX_CUE_CAP exists because that failure was measured live — so this is a PRIORITY LIST, not a set.
# Order = how hard the state overrides a voice: something done TO the body, then how the body is
# being held, then where the scene sits relative to the act.
#
# NOT here, deliberately: "the scene has to stay quiet" (someone in the next room, something outside
# that hunts by sound) would be the richest modifier of the lot, and the engine holds NO field for
# it — `tension` belongs to the NPC agenda's arc, not to the room. Reading it off the prose would be
# inventing state, so it waits for a real field instead of a guess.
#
# Every value below is a system key (STATUS_TYPES) or an engine constant (COMPLY_*), never a phrase
# matched out of the story's own language: `posture` IS free text in whatever language the campaign
# is written in, so it is passed through verbatim for the model to read rather than pattern-matched.
# That is the bug the Thai-hardcoded encounter table taught, and it does not get repeated here.
VOX_MOD_STATUS = {
    "bound":   "restrained: the voice is the one thing still getting out, so it carries what the "
               "body is not free to do",
    "drugged": "blurred: the sound loses its edges, arrives behind the thing that caused it, and "
               "does not resolve cleanly",
    "sore":    "hurt is mixed into it: the sound catches on itself partway through instead of "
               "running clean",
    "shaken":  "unsteady: it will not hold one line — it breaks, stops, and starts again",
}
VOX_MOD_ORDER = ("bound", "drugged", "sore", "shaken")   # hardest override first

# How long "just after" lasts, in TURNS. `spent` itself runs on the game clock (120 minutes at
# moderate), and that is right for a status — but it is far too long for a voice cue: an hour of
# game time later the PC is doing something else entirely and does not need to be told their breath
# has not settled. The status answers "is the body still worn out"; this answers "is this still the
# same moment", and only the second one belongs to a sound.
VOX_AFTERMATH_TURNS = 3

def _pc_status_and_posture(db: Path) -> tuple:
    """(status rows, posture) for the PC, off the one file the tracker already prints from."""
    phys = H.load_json(db / "PC" / "01_Physical.json")
    if not isinstance(phys, dict):
        return [], ""
    fx = [s for s in (phys.get("status_effects") or []) if isinstance(s, dict)]
    return fx, str(phys.get("posture") or "").strip()

def vox_modifier(db: Path, cfg: dict, vox: str, npc_id: str = "", prof: dict = None,
                 turn: int = -1) -> str:
    """The ONE situation cue that reshapes this turn's sound, or "" when nothing applies.

    `npc_id` empty = the PC. The two sides do not read the same fields, because the engine does not
    hold the same things about them: statuses and posture live on the PC's own sheet, while for a
    character the two facts that change a voice are where their consent stands and how they are
    being held.

    Sent only on a turn where the ladder itself fired, with ONE exception — `spent` once the meter
    has come back down. That is the aftermath: exactly the turn the ladder has nothing to say about,
    and the first situation เจ้านาย named. Without the exception the layer would go quiet on it.

    `turn` is what bounds that exception to VOX_AFTERMATH_TURNS; -1 means "caller does not know the
    turn", which skips the window rather than silently swallowing the cue.
    """
    if not vox_mode(cfg):
        return ""
    if npc_id:
        # `prof` is passed in by the one caller that already holds it, so the common path adds no
        # disk read at all; the fallback keeps the function callable on its own (which is what the
        # tests do).
        if not isinstance(prof, dict):
            prof = H.load_json(db / "NPCs" / npc_id / "Profile.json")
        posture = str(H.npc_now(prof if isinstance(prof, dict) else {}).get("posture") or "").strip()
        # Relationships.json, NOT load_bond: that one reads Bond.json (the prose summary), which has
        # no `consent` key at all, so it returns "" for every character alive. Caught by R9.1 — the
        # modifier was silently dead on the one axis it was added for.
        _rel = H.load_json(db / "NPCs" / H._safe_name(npc_id) / "Relationships.json")
        cs   = str((_rel or {}).get("consent") or "").strip() if isinstance(_rel, dict) else ""
        if vox and cs and cs != H.COMPLY_WILLING:
            # Held back for a REASON, and the reason changes the sound. A voice kept down because
            # its owner is unsure is not the voice of someone who simply wants to stay quiet.
            return (f"NPC_VOICE_MOD[{npc_id}:consent:{cs}] — what is holding this voice back is not "
                    "only the body: write a sound shaped by that stance, never one that reads as "
                    "agreement the tracker does not record.")
        if vox and posture:
            return (f"NPC_VOICE_MOD[{npc_id}:posture:{posture}] — a sound made in this position is "
                    "shaped by it; let the way the body is held show in the sound, once.")
        return ""
    rows, posture = _pc_status_and_posture(db)
    types = {str(s.get("type") or "") for s in rows}
    for t in VOX_MOD_ORDER:
        if t in types and vox:
            return f"PC_VOICE_MOD[{t}] — {VOX_MOD_STATUS[t]}."
    if vox and posture:
        return (f"PC_VOICE_MOD[posture:{posture}] — a sound made in this position is shaped by it; "
                "let the way the body is held show in the sound, once.")
    if "spent" in types and not vox:
        # The aftermath rung, and it is bounded in TURNS rather than by the status's own lifetime —
        # see VOX_AFTERMATH_TURNS. Panting is not a quieter moan: it is a different track (breath
        # with no voice in it), which is why this says so in the words [VOICE_SPELLING] uses for the
        # ONSET rule.
        _since = [int(s.get("since_turn") or 0) for s in rows
                  if str(s.get("type") or "") == "spent"]
        if turn < 0 or (_since and turn - max(_since) <= VOX_AFTERMATH_TURNS):
            return ("PC_VOICE_MOD[spent] — this is after, not during: what the body makes now is "
                    "breath rather than voice, and it is still settling. Write the breath, not a "
                    "moan.")
    return ""


def acts_of(store: dict) -> dict:
    """The ledger on a PC file or a Relationships row. Absent until something is actually counted —
    a campaign that never turns this on carries no key at all, exactly like the mature layer."""
    a = (store or {}).get("acts")
    return a if isinstance(a, dict) else {}

def _acts_named(iu: dict, side: str) -> list:
    """Which parts the turn used, for one side. Names only — the model never sends a count."""
    raw = (iu or {}).get(H.ACT_SIDES[side])
    if isinstance(raw, str):
        raw = [raw]
    out = []
    for x in (raw or []):
        s = str(x).strip()
        k = H.ACT_ALIASES.get(s.lower(), H.ACT_ALIASES.get(s, s.lower()))
        if k in H.ACT_KEYS and k not in out:
            out.append(k)
    return out

def acts_count(store: dict, key: str, side: str = None) -> int:
    """How many times this part has been used. `side` None totals both directions."""
    row = acts_of(store).get(key) or {}
    if not isinstance(row, dict):
        return 0
    try:
        if side:
            return int(row.get(side, 0) or 0)
        return int(row.get("g", 0) or 0) + int(row.get("r", 0) or 0)
    except (TypeError, ValueError):
        return 0

# ⤵ `acts_grade` moved to the BOTTOM of this file on 2026-08-09 (P3), along with the rest of the
# skill layer it now shares a table with. The move is not tidying: this line sits inside a span that
# exp_gate_test reads as TEXT and exec's in a namespace of its own, where module-level tables
# defined elsewhere do not exist. See the note above `_assert_status_names_free`.
#
# 💥 AND DO NOT NAME THE SPAN'S END MARKER IN A COMMENT INSIDE THE SPAN. The first version of this
# note quoted the marker verbatim to explain itself, `str.index` found the QUOTATION first, and the
# slice was cut off here — taking eleven functions with it, including the one the test then failed
# to look up. Writing about the boundary moved the boundary.

def _bump_act(store: dict, key: str, side: str) -> None:
    """+1 in place, creating the sparse row on first use."""
    acts = store.setdefault("acts", {})
    if not isinstance(acts, dict):
        acts = store["acts"] = {}
    row = acts.setdefault(key, {})
    if not isinstance(row, dict):
        row = acts[key] = {}
    try:    row[side] = int(row.get(side, 0) or 0) + 1
    except (TypeError, ValueError): row[side] = 1

def _exp_tracks_named(iu: dict) -> list:
    """Which permanent tracks this turn exercised. Names only — never amounts."""
    raw = (iu or {}).get("exp")
    if isinstance(raw, str):
        raw = [raw]
    out = []
    for x in (raw or []):
        k = H.EXP_ALIASES.get(str(x).strip().lower(), str(x).strip())
        if k in H.EXP_TRACKS and k not in out:
            out.append(k)
    return out

def _apply_experience(db: Path, it: dict, ment: dict, label: str, iu: dict, turn: int,
                      index: dict, now_min: int) -> tuple:
    """Returns (cues, intimate_dirty, mental_dirty). Mutates `it`/`ment` in place."""
    tracks = _exp_tracks_named(iu)
    demand = H.EXP_DEMAND.get(label, H.EXP_DEMAND.get(label.lower(), 0)) if label else 0
    if not tracks or not demand:
        return [], False, False
    cues, worst = [], 0
    for t in tracks:
        try:    lvl = int(it.get(t, 0) or 0)
        except (TypeError, ValueError): lvl = 0
        gap = demand - lvl
        # 🔑 Being overwhelmed by a scene does not un-live it: the track creeps either way, just
        # SLOWER for what went past them. Crediting nothing at all made this a gate that locked
        # itself — a track starts at 0, `ขึ้น` demands 35, so gap is 35 > OVERLEVEL_GAP on the very
        # first intimate turn, nothing was credited, the track was still 0 next turn, and every
        # scene for the rest of the campaign read as "past what they can carry". Measured on the
        # real save `ไปเรื่อยๆ` 2026-08-03: 58/58 exp turns over T108-192 all billed as over-level,
        # tracks still 0/0/0 and mental_state at 0 from T162 on, with no path back out because
        # mental_state only recovers on the within-reach path below — so the state was unescapable.
        # DoL, which this round is modeled on, credits the body part in use whether or not the scene
        # was welcome; the original intent (what overwhelms you teaches you less than what you can
        # meet) survives as the smaller step, not as a zero.
        #
        # Both branches run their step through the XP pool (2026-08-09) instead of adding it
        # straight on. These are rise-only lanes with no decay of any kind, which is the exact
        # shape that arrives at its ceiling and stays there — and unlike the bond axes there was
        # never even a brake here, so the climb was flat all the way up. The demand cap is applied
        # AFTER the pool, so "never past what the scene actually asked for" still holds.
        _step = 0
        if gap > H.OVERLEVEL_GAP:
            worst = max(worst, gap)
            _step = H.EXP_OVER_STEP
        elif gap > 0:
            # Within reach: the track creeps toward what was actually done, never past it.
            _step = H.EXP_STEP
        if _step:
            _new = H.pool_gain(H.pools_of(it), t, lvl, _step, 0)
            it[t] = min(H.EXP_MAX, min(demand, _new))
    if worst:
        ment["mental_state"] = clamp(int(ment.get("mental_state", 100)) - worst // 10)
        H._apply_status_updates({"add": [{"type": "shaken", "part": "",
                                        "severity": "moderate" if worst >= 50 else "light",
                                        "note": "เกินระดับที่รับไหว"}]},
                              db, turn, H.clock_day(index), now_min)
        cues.append("PC_OVERWHELMED — emotionally this went well past anything the PC has been "
                    "through before: the body keeps going but the person does not quite keep up "
                    "(hands that will not settle, a delayed reaction, a stretch of it they cannot "
                    "account for afterwards). This is being overwhelmed by the EXPERIENCE, not "
                    "sickness or injury — nobody checks the PC's temperature. Show the aftermath, "
                    "never a verdict about them.")
        return cues, True, True
    # Staying within reach is itself restorative — DoL's "the well-judged thing heals control".
    ment["mental_state"] = clamp(int(ment.get("mental_state", 100)) + 1)
    return cues, True, True

def acts_mode(cfg: dict) -> bool:
    """Is the act ledger on? Default ON — เจ้านาย asked for it, and a counter that is off records
    nothing it can ever backfill, unlike a display toggle. Off is a true and SILENT revert: the
    check happens BEFORE anything is read, so no key is written and no cue is built."""
    v = (cfg or {}).get("intimacy_acts", True)
    return not (v is False or str(v).strip().lower() in ("false", "0", "off", "no"))

def _deep_tracked(db: Path, nid: str) -> bool:
    """Does this character carry a real relationship row — the only kind a pair ledger may be
    written to? Same test the on-screen sweep below uses, lifted out so the body rung shares it."""
    rel = H.load_json(db / "NPCs" / H._safe_name(nid) / "Relationships.json")
    return isinstance(rel, dict) and "fear" in rel

def _acts_with_names(iu: dict) -> list:
    """`acts_with`, normalised, whether the Auditor sent one name or several (B2, 2026-08-09).

    The field shipped as a bare string and every save on disk was written by that version, so a
    string must keep meaning exactly what it always meant — one name, one pair, one ledger row.
    A list is the widening: a scene with two people in it can finally say so, instead of the model
    picking one and the other silently ceasing to have been there.

    Read through this everywhere rather than off `iu` directly. `str(["rena","paul"])` is the string
    `"['rena', 'paul']"`, which resolves to nobody — so a prompt change alone, without this, would
    have turned every named multi-partner turn into a refusal and LOST the history it was meant to
    widen. That failure would have looked exactly like the model misbehaving."""
    v = (iu or {}).get("acts_with")
    items = v if isinstance(v, (list, tuple)) else ([] if v is None else [v])
    out = []
    for x in items:
        s = str(x or "").strip()
        if s and s not in out:
            out.append(s)
    return out

def _resolves(db: Path, nid: str) -> bool:
    """Is this a name the roster actually carries? Same test `_partner_id` step (1) applies."""
    d = db / "NPCs" / H._safe_name(nid)
    return bool(nid) and d.is_dir() and (d / "Relationships.json").exists()

def _ledger_partners(db: Path, iu: dict, turn: int, body_npcs=None) -> list:
    """Who this turn's HISTORY should be written to — the ledger's own list (B2, 2026-08-09).

    `_partner_id` below is unchanged and still answers the question it was built for: which single
    character is the pair. This wraps it with the one case that question cannot express — the
    Auditor naming more than one — and answers with a list.

    Naming several is NOT the ambiguity the refusal exists to guard against. The refusal protects
    against the engine GUESSING between two people; a model that says "this was with rena and paul"
    has removed the guess, and writing both rows is simply recording what it reported. Ambiguity is
    still ambiguity: when nothing resolves, this falls straight through to the old ladder, which
    answers with one name or with nothing, exactly as it did before.

    One name in, one name out, byte-identical to the old path — which is what every existing save
    and every A8/P-series test is written against."""
    named = [H._safe_name(n) for n in _acts_with_names(iu)]
    named = [n for n in named if _resolves(db, n)]
    if named:
        return named
    lead = _partner_id(db, iu, turn, body_npcs)
    return [lead] if lead else []

def _partner_id(db: Path, iu: dict, turn: int, body_npcs=None) -> str:
    """Who the counted acts were with. The model may name them; when it does not, the engine falls
    back — first to the one deep-tracked character the Auditor moved a BODY for this same turn, then
    to the one who was actually on screen. It refuses to guess between two: a wrong id writes
    history onto the wrong person, which is worse than not counting.

    A name that resolves to nobody on the roster is not automatically a hallucinated third party.
    Measured over 197 real turns (2026-08-06): the Auditor answered `acts_with` with the PC's own id
    on 5 of the 47 counted turns — every one of them a turn where the NPC was the one acting on the
    PC. It is a flipped frame ("who did rena do this with? — with gus"), not a stranger. Those five
    turns lost the pair's whole row: no acts, no `firsts`, no `encounters`, and FIRST_TIME/DONE_BEFORE
    then spoke from the PC's lifetime total instead of that pair's history.

    The body rung recovers them WITHOUT loosening the refusal, because it is evidence rather than a
    tie-break: on those same 197 turns it agreed with the model 26 times and contradicted it never.
    Which is exactly why the weaker "somebody was standing there" rung still may not answer a name
    that resolved to nobody — presence is not evidence, and A8.6 keeps that line drawn."""
    _names = _acts_with_names(iu)
    # Several names is not a pair, and a pair is the only thing this function has ever answered
    # with. It declines instead of picking one — `_ledger_partners` is where a multi-name turn is
    # answered properly, and silently taking [0] here would put a second person's history on the
    # first person's sheet, which is the exact failure the refusal below exists to prevent.
    if len(_names) > 1:
        return ""
    nid = _names[0] if _names else ""
    base = db / "NPCs"
    if not base.is_dir():
        return ""
    if nid:
        d = base / H._safe_name(nid)
        if d.is_dir() and (d / "Relationships.json").exists():
            return H._safe_name(nid)
    # The Auditor reported a body change for exactly one tracked character this turn → that is who.
    moved = [n for n in dict.fromkeys(H._safe_name(str(x)) for x in (body_npcs or []) if str(x).strip())
             if _deep_tracked(db, n)]
    if len(moved) == 1:
        return moved[0]
    if nid:
        return ""                  # named someone off the roster and no body to corroborate it
    here = []
    for d in sorted(base.iterdir()):
        rp = d / "Relationships.json"
        if not d.is_dir() or not rp.exists():
            continue
        rel = H.load_json(rp)
        if not isinstance(rel, dict) or "fear" not in rel:     # shallow row → not deep-tracked
            continue
        prof = H.load_json(d / "Profile.json")
        if isinstance(prof, dict) and int(prof.get("last_seen_turn", 0) or 0) >= turn - 1:
            here.append(d.name)
    return here[0] if len(here) == 1 else ""

def _act_participants(db: Path, iu: dict, turn: int, body_npcs=None) -> list:
    """Everyone this turn's contact has EVIDENCE for — the second pipe (เจ้านายเคาะ 2026-08-09).

    เจ้านาย: *"การที่ท่อนั้นโฟกัสที่คนเดียวดีแล้วเพราะจะทำให้มีความถูกต้องสูง … เราควรแยกท่อเพิ่มเติม
    เพื่อให้การทำงานค่อยๆ จัดการเรื่องนั้นให้ถูกต้อง"* — so `_partner_id` above is untouched and stays
    the authority on WHO THE PAIR IS. It answers with one name or refuses, because what it feeds is
    history: `firsts` cannot be un-written, `encounters` only counts up, and a wrong id there puts a
    life event on the wrong person's sheet. Refusing is the right answer for that pipe.

    It is the wrong answer for the values that merely accrue. Measured on the real save: gus,
    paul-warkner and rena all carry last_seen_turn 246, so every crowded turn resolved to "" and the
    thirteen sensitivity points of everyone in the room stayed exactly where they were rolled — not
    because the engine judged the evidence insufficient, but because a function returning one string
    had nowhere to put the second name.

    Two rules keep this honest:

    It is a SUPERSET of pipe A by construction — pipe A's answer, when it has one, is always first.
    That is what makes this incapable of regressing a scene that already worked: nothing that was
    counted before stops being counted, and `[0]` still means "the pair".

    Presence is still not evidence. Only names the Auditor filed a BODY for this turn join the lead,
    and A8.6's line holds exactly where it was — somebody standing in the room is not somebody the
    scene touched. The body rung is admissible for the reason recorded in `_partner_id`: over 197
    real turns it agreed with the model 26 times and contradicted it never. What changes here is
    only that a second agreeing name is no longer thrown away for being a second.

    And it widens ONLY into ambiguity. A turn where the Auditor named a real character outright is
    not a turn with a question on it, so the answer is returned alone and whatever it feeds is
    undiluted. Caught by running this against the real save rather than a fixture: with the first
    version, `acts_with=rena` in a room where paul-warkner's body had also moved split rena's
    training in half and handed the other half to someone the model had just declined to name — a
    turn that used to be exactly right made worse by a change meant for the turns that were wrong."""
    named = [n for n in (H._safe_name(x) for x in _acts_with_names(iu)) if _resolves(db, n)]
    if named:
        return named
    out = list(_ledger_partners(db, iu, turn, body_npcs))
    for n in dict.fromkeys(H._safe_name(str(x)) for x in (body_npcs or []) if str(x).strip()):
        if n not in out and _deep_tracked(db, n):
            out.append(n)
    return out

def _npc_display(db: Path, nid: str) -> str:
    """The name the Narrator writes with, not the folder it is filed under."""
    prof = H.load_json(db / "NPCs" / H._safe_name(nid) / "Profile.json")
    return str((prof or {}).get("name") or nid)

def _spend_lanes(lanes: list, cap: int) -> list:
    """Share a cue budget round-robin across lanes, then emit grouped by lane.

    Same rule as rank_npc_cues, for the same reason: whoever is last in the list must not be the
    one who is always cut. Kept separate because that one also ranks within a lane, and this one's
    lanes arrive already in the order they should be read."""
    kept, n = [[] for _ in lanes], 0
    for depth in range(max((len(l) for l in lanes), default=0)):
        for i, lane in enumerate(lanes):
            if depth < len(lane) and n < cap:
                kept[i].append(lane[depth])
                n += 1
    return [c for lane in kept for c in lane]

def _act_cue_lane(ledger: dict, keys: list, who: str) -> list:
    """One pair's FIRST_TIME/DONE_BEFORE cues, read BEFORE the ledger is bumped.

    `who` names the partner (D, 2026-08-09). The cues used to say "these two" and nothing else,
    which is unreadable the moment a scene has more than two people in it — the Narrator was being
    told a pair had never done this before without being told WHICH pair. When there is no pair at
    all the wording changes rather than naming nobody: the count then comes from the PC's lifetime
    total, and calling that "these two" was the engine stating something it did not know."""
    out = []
    for key in keys:
        n = acts_count(ledger, key)
        if n == 0:
            out.append(
                f"FIRST_TIME[{key}{('|' + who) if who else ''}] — this is the first time "
                f"{('the PC and ' + who) if who else 'the PC'} "
                f"{'have' if who else 'has'} gone here. Write it as unfamiliar ground: hesitation, "
                "misjudged timing, the small awkwardness of not yet knowing how the other one "
                "responds. Do NOT narrate it with the ease of a practised routine, and do not "
                "comment on it being a first — show it, never label it.")
        elif n >= H.ACT_FAMILIAR_AT:
            out.append(
                f"DONE_BEFORE[{key}:{n}{('|' + who) if who else ''}] — "
                f"{(who + ' and the PC have') if who else 'the PC has'} been here {n} times "
                "already. Write from that history: they know what works, what is asked for without "
                "asking, what is skipped. Do NOT re-introduce it as discovery, do not re-describe "
                "it in the same beats as the first time, and do not have them hesitate over ground "
                "they have covered.")
    return out

def _apply_acts(db: Path, it: dict, iu: dict, turn: int, index: dict, cfg: dict, body_npcs=None) -> tuple:
    """Count what the turn physically did, both for the PC and for every pair it named. Returns
    (cues, intimate_dirty). The cues are read from the ledger BEFORE it is bumped, so a first time
    is announced as a first time on the turn it happens rather than the turn after.

    Walks a LIST of partners (B2, 2026-08-09) because `acts_with` can now name more than one. One
    name behaves exactly as it always did; the list only ever adds rows that used to be dropped on
    the floor. What has NOT changed is the refusal underneath it — when nothing resolves, no pair
    row is written at all, because a guess here is a life event on the wrong person's sheet."""
    if not acts_mode(cfg):
        return [], False
    give, take = _acts_named(iu, "g"), _acts_named(iu, "r")
    if not give and not take:
        return [], False
    rows = []
    for _nid in _ledger_partners(db, iu, turn, body_npcs):
        _rp  = db / "NPCs" / H._safe_name(_nid) / "Relationships.json"
        _rel = H.load_json(_rp) if _rp.exists() else None
        if isinstance(_rel, dict) and "fear" in _rel:
            rows.append((H._safe_name(_nid), _rp, _rel))
    seen = []
    for key in give + [k for k in take if k not in give]:
        if key not in seen:
            seen.append(key)
    # The pair's own ledger is what the cue speaks from when there is one: "you two have done this"
    # is the fact the narration is missing, and the PC's lifetime total cannot say it.
    cues = _spend_lanes([_act_cue_lane(r, seen, _npc_display(db, n)) for n, _p, r in rows]
                        or [_act_cue_lane(it, seen, "")], ACT_CUE_CAP)
    for key in give:
        _bump_act(it, key, "g")
    for key in take:
        _bump_act(it, key, "r")
    for nid, rp, rel in rows:
        for key in give:
            _bump_act(rel, key, "g")
        for key in take:
            _bump_act(rel, key, "r")
        firsts = rel.setdefault("firsts", {})
        if isinstance(firsts, dict):
            for key in seen:
                if key not in firsts:
                    # The first time is stored with the CONSENT that was on record for it, because
                    # DoL's own lesson is that a first is not one fact but two: what happened, and
                    # what it was like. The pair's later scenes read differently for it.
                    # `with` added v5 (เจ้านายเคาะ 2026-08-08): from this side the partner is the
                    # player by construction, but writing it down makes the row readable on its own
                    # instead of only in the context of the folder it happens to live in.
                    firsts[key] = {"turn": turn, "day": H.clock_day(index),
                                   "cns": str(rel.get("consent") or ""), "with": "pc"}
        # `encounters` used to tick only when the stage ladder MOVED, so it capped at 4 forever and
        # said nothing after the ladder topped out (the real save sat at exactly 4 for 90 turns).
        # It is a count of what happened; count what happened.
        try:    rel["encounters"] = int(rel.get("encounters", 0) or 0) + 1
        except (TypeError, ValueError): rel["encounters"] = 1
        if rel.get("first_turn") is None:
            rel["first_turn"] = turn
        # ทำทั้งที่ไม่เต็มใจ ⇒ ยอมจำนน + ละอาย ขยับเอง โดยไม่ต้องรอให้ตัวตรวจสังเกตเห็น
        # (ดู coerced_gain — เครื่องคำนวณ compliance อยู่แล้วทุกเทิร์น การรอโมเดลรายงานสิ่งที่
        #  ตัวเองรู้แน่กว่า คือวิธีที่ลู่นี้ค้างอยู่ที่ 0 ทั้ง 16 ตัวมาตลอด)
        # อ่านค่าคู่นี้จาก `rel` ตัวเดิมก่อนบันทึก — ไม่มีการโหลด/เซฟรอบที่สอง
        # …but only where those two axes are running at all. This is the engine's OWN writer for
        # them (it does not wait for a label), so leaving it ungated would have kept ยอมจำนน/ละอาย
        # climbing in a campaign with the layer off — a switch that stops the model and not the
        # engine is not a switch. (เจ้านายเคาะ 2026-08-14: both axes are mature-only.)
        _sub_up, _shm_up = H.coerced_gain(rel) if H.mature_on(cfg) else (0, 0)
        if _sub_up or _shm_up:
            for _f, _up in (("submission", _sub_up), ("shame", _shm_up)):
                try:    _cur = int(rel.get(_f, 0) or 0)
                except (TypeError, ValueError): _cur = 0
                rel[_f] = clamp(_cur + min(_up, H.COERCED_TURN_CAP))
        H.save_json(rp, rel)
    # The PLAYER's own firsts (v5, เจ้านายเคาะ 2026-08-08). Until now this side carried `acts` and
    # nothing else, so "who was this with" had no home at all on the player's sheet — the pair files
    # could each answer for themselves, and no one could answer for the player.
    #
    # Written OUTSIDE the `rel is not None` block on purpose: an act with a partner the engine could
    # not resolve still happened, and the turn it happened on is a fact worth more than the partner
    # is worth losing it over. `with` is then "" — honestly unknown, rather than quietly attributed.
    #
    # Taken explicitly from the FIRST row rather than from whatever the loop above left behind: with
    # a list of partners the leaked loop variable is simply the last one walked, and with no partner
    # at all it does not exist. Row order is meaningful — `_ledger_partners` puts the model's own
    # first name, or the resolved pair, at [0] — so the player's sheet records the partner the turn
    # was primarily with, and the per-pair files each carry the full truth from their own side.
    _lead_nid = rows[0][0] if rows else ""
    _lead_rel = rows[0][2] if rows else None
    pc_firsts = it.setdefault("firsts", {})
    if isinstance(pc_firsts, dict):
        for key in seen:
            if key not in pc_firsts:
                pc_firsts[key] = {"turn": turn, "day": H.clock_day(index),
                                  "cns": str((_lead_rel or {}).get("consent") or ""),
                                  "with": _lead_nid}
    return cues, True
