"""Voice pools and cues, PC words, fit

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from ..scene import read
from pathlib import Path
import hashlib
import re

# ── moved code ──
# ── W12 (10-10) · the mature voice, as v1 had it (voxtimbre 2026-08-15 · voxlane 2026-09-03) ──────────────────────
# Rung (how much of the voice its owner still governs — IN.vox_state) · REGISTER (whose voice: speech.json timbre, set
# by the Wingman's /น้ำเสียง) · STATE colour (the mind axes [INTIMATE] already carries) · two or three CANDIDATES.
# v1 measured why each part exists: asking for no repeats moved nothing (10 sounds = 55% of all) — handing different
# sounds did; the cue alone was obeyed 14% — the [TURN_DIRECTIVE] took it to 3.3×. Strings are v1's, unchanged.
VOX_TIMBRE = {
    "resonant": "a low voice with the chest in it — it carries, and it keeps its body when it breaks. Back vowels, low "
                "tones, length rather than height",
    "bright": "a high clear voice, forward in the mouth — it rings rather than carries. Front vowels and high tones; at "
              "the top it goes thin without going harsh",
    "reedy": "a small, narrow voice with an edge on it — nasal, closer to a whistle than to a note. It is the register that "
             "becomes a shriek at the top rather than a cry",
}
VOX_MELODIC_NOTE = ("this voice stays musical as it comes apart — pitch carries and slides rather than breaking flat, so a "
                    "bent word (see [VOICE_SPELLING]) belongs to it")
VOX_POOL_SOUNDS = {
    "shame": ("อึก", "งึก", "หึ่ม", "มึ", "งืม", "อื้มม", "อึน", "งื้อ", "มึมม", "อึ่ม"),
    "yielded": ("อื้อ", "อ่าาา", "ฮืออ", "อือออ", "หื้ออ", "อ๋าาา", "อือ้าา", "ฮื้ออ", "อื้ออา"),
    "afraid": ("ฮึก", "ฮื่อ", "ฮึบ", "ฮุก", "อึก", "ฮึ่ก", "อ๊ะ", "ฮืก", "อึ๊บ"),
    "undone": ("อ๊าห์", "อาห์", "หงิงง", "อ๋อยยย", "อี๊ดดด", "อ๊าาน", "อื๊อออ", "ฮืออาา", "อ้าาาห์", "อ๋ายยย"),
    "unheld": ("อ๊าาาห์", "อี๊ยยยย", "อ๋ายยย", "เอ๊าะ", "ง่ำ", "ฟี้", "อึ๋ยย", "อ๊ะอาาา", "อี๊ยาาา", "อ๊าาน"),
    "numb": ("ฮึ", "ฮื่อ", "อึ", "ฮึม", "อื่อ"),
}
# MALEVOX 10-18 · เจ้านาย: "คลังเสียงครางของผู้ชายมันจะใช้ของผู้หญิง" — v1's sets above are one bank for every body and
# their top is a woman's (อี๊ยยยย · อ๋ายยย · หงิงง). A male body draws from these instead: chest, throat, teeth — it
# deepens, grunts, hisses and cracks; it does not ring or shriek. Same states, same rotation.
VOX_POOL_SOUNDS_M = {
    "shame": ("อึก", "ฮึ่ก", "ฮึ่ม", "อึ่ม", "งึก", "ฮึด", "อืด", "หึ่ม", "อึ่ก"),
    "yielded": ("อ่าาา", "ฮ่าาา", "อื้ออ", "อู้วว", "ฮ้าาา", "เฮ่ออ", "อือออ", "ฮืออ"),
    "afraid": ("ฮึก", "เฮือก", "ฮุก", "อึก", "ฮึบ", "ฮืด", "อึ๊บ"),
    "undone": ("อ่าาาห์", "ฮ้าาา", "ครื้ดด", "อึ่กก", "อู้ววว", "ฮึ่มมม", "อ๊ากก", "ฮ่าาห์", "อื้ออออ"),
    "unheld": ("อ๊ากก", "ฮ้าาาห์", "อ่าาาา", "ซี้ดดด", "อู้ววว", "ครื้ดดอ่า", "ฮึ่กอ้าา", "ฮ่าาาาห์", "อึ่กกก"),
    "numb": ("ฮึ", "เฮ่อ", "ฮื่อ", "อึ", "หึ"),
}
VOX_MALE_NOTE = ("a man's voice — chest and throat: it deepens, grunts, hisses through the teeth and cracks; it never rings "
                 "or shrieks, and his top is lower and rougher than his speaking voice, not higher ([VOICE_MALE])")
VOX_POOL_NOTE = {
    "shame": "this voice is being CAUGHT and swallowed back, not held back before it starts",
    "yielded": "nothing in this voice is arguing any more — it runs long and open",
    "afraid": "short, broken, and stumbling on the intake rather than the release",
    "undone": "this voice has stopped forming words",
    "unheld": "nothing is being kept back at all, and it is loud",
    "numb": "almost nothing comes out — breath where a sound should be",
}
VOX_OFFER_N = 3


def male_voice(save, aid: str) -> bool:
    """MALEVOX · a male body moans from the male bank — the card's sex, nothing guessed."""
    return ((getattr(save, "actors", None) or {}).get(aid) or {}).get("sex") == "male"


def voice_timbre(save, aid: str) -> tuple:
    """(register, melodic) off Actors/<id>/speech.json — ("", False) when nobody set it, and a value outside the table is
    unset (an Auditor/Wingman typo must never become an instruction — v1 voice_timbre). MALEVOX · a man nobody gave a
    register to is `resonant` (the narrator otherwise drew the shared top — a woman's); one the author set stays."""
    sp = read(Path(save.db) / "Actors" / aid / "speech.json", {}) or {}
    t = str(sp.get("timbre") or "").strip().lower()
    t = t if t in VOX_TIMBRE else ""
    return (t or ("resonant" if male_voice(save, aid) else "")), sp.get("melodic") is True


def vox_pool(save, aid: str) -> str:
    """The state that colours this voice, off the v2 mind axes (v1's order: mind-break > corruption > fear > shame >
    submission — the one that changes the SHAPE of a sound most wins). "" = no state speaks to the voice."""
    from .. import intim as IN
    if aid == "pc":
        return ""
    b = IN.body(save.db, aid)
    ax = IN.table()["axes"]
    broken = int(b.get("broken") or 0)
    if broken >= len(ax["broken"]["ladder"]) - 1:
        return "numb"
    if broken >= 1:
        return "undone"
    if int(b.get("corrupt") or 0) >= int(ax["corrupt"]["openly_at"]):
        return "unheld"
    from ..values import num                # rel axes sit on disk as "a/b" (10-14 · int("288/25") killed the turn)
    fear = num(((read(Path(save.db) / "Actors" / aid / "rel" / "pc.json", {}) or {}).get("axes") or {}).get("fear") or 0)
    if fear >= 50:
        return "afraid"
    if int(b.get("shame") or 0) >= ax["shame"]["bands"][1][0]:
        return "shame"
    if int(IN.pair(save.db, aid, "pc").get("submit") or 0) >= ax["submit"]["bands"][1][0]:
        return "yielded"
    return ""


def vox_offer(pool: str, aid: str, turn: int, male: bool = False) -> list:
    """2-3 candidates that ROTATE by turn — derived, nothing stored (v1 kept an LRU in the profile; a rotation over a
    per-person shuffle gives the same promise without a write): n ≤ half the set, so two turns in a row never share one."""
    words = (VOX_POOL_SOUNDS_M if male else VOX_POOL_SOUNDS).get(pool) or ()
    if not words:
        return []
    n = min(VOX_OFFER_N, max(1, len(words) // 2))
    order = sorted(words, key=lambda w: hashlib.sha256(f"{aid}|{w}".encode("utf-8")).hexdigest())
    start = (int(turn) * n) % len(order)
    return [order[(start + i) % len(order)] for i in range(n)]


def vox_cue(save, aid: str, state: str, turn: int, ctx: str = "general", n: int = 4, stage: int = 0, recent=(), panting: bool = False,
            stage_name: str = "") -> str:
    """NPC_VOX[name:rung|register|state|male] / PC_VOX[rung|register|male] — the tag voice.txt reads. The PC gets no state colour
    (their mind is the player's) — rung and register are the body's, [VOICE_PC_WALL].
    VOXSTYLE 11-09: the draw-from list comes from data/npc/vox.json (Thai campaigns), with the entry's own
    'when' note; the old pools stay as the fallback for a non-Thai campaign or a missing library."""
    from .. import intim as IN
    from .. import vox as VX
    tb, mel = voice_timbre(save, aid)
    pool = vox_pool(save, aid)
    male = male_voice(save, aid)
    # PEAKINFER 12-05 · IKIGOE removed: no rung in the tag, no rung note — the scene decides the voice
    bits_t = [x for x in ((tb or ""), (pool or ""), ("male" if male else "")) if x]
    tag = ("PC_VOX[" if aid == "pc" else f"NPC_VOX[{save.name(aid)}" + ("|" if bits_t else "")) + "|".join(bits_t) + "]"
    out = f"{tag} — a voice the scene may draw on"
    if tb:
        out += f" · {VOX_TIMBRE[tb]}" + (f" · {VOX_MELODIC_NOTE}" if mel else "")
    if male:
        out += f" · {VOX_MALE_NOTE}"
    if pool:
        out += f" · {VOX_POOL_NOTE[pool]}"
    # FB9 F4 · the machine picks 1-2 sounds by this body's near-finish stage × its moan style, never one the last 3 turns' prose
    # carries; the style's rules and the broken-speech gate ride in the same per-body line (never block A, never a card)
    cue = VX.sound_cue(save, aid, stage, turn, recent, ctx, male, panting, stage_name)
    if cue:
        out += cue
    elif pool and not VX.thai(save):                     # no library for this language (English stays empty): the old pools
        offer = vox_offer(pool, aid, turn, male)
        if offer:
            out += " · draw from: " + " · ".join(offer)
    if aid == "pc":                                      # IKIGOE Q12 · the PC's body is the narration's too
        out += " · this body belongs to the page this turn: its sound and breath are yours to write (its words stay the player's)"
    return out


INNER_VOICE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the inner-voice axis]\n"
    "The inner-voice layer is on, so [INNER_VOICE] applies to this turn: where a character present in the "
    "scene is holding something back — feeling one thing and showing another — put ONE line of what "
    "they are actually thinking on the page, in 'single quotes', with the thinker identifiable — "
    "'เขาโกหก...' เธอคิด, or any wording that names the head it came from ('เสียงในหัวของเธอดังขึ้น'). "
    "You may lean on the surrounding sentences ONLY while they are plainly about that same "
    "character; name the thinker outright for the scene's first thought, whenever more than one "
    "person present could be thinking it, and whenever the sentence before or after the thought is "
    "about somebody else — a thought the reader has to stop and assign has already cost more than "
    "it gave.\n"
    "Writing the concealment from the OUTSIDE only — a tight grip, a level voice, a glance away — is "
    "what this narration did before the layer existed, and it is not a substitute for the line inside "
    "their head.\n"
    "The marks are 'single quotes' and nothing else. NOT *asterisks* — those are already this "
    "narration's mark for a sound no throat made (*แคร่ก*, *ก๊อก*), and a thought written in them is "
    "indistinguishable from a floorboard. Not italics, not em-dashes, not a lead-in like "
    "\"ในใจของเธอคิดว่า…\" left unquoted. If a thought needs to quote something inside itself, that "
    "inner quotation takes \"double quotes\" so the outer 'single quotes' still bound the thought.\n"
    "A thought has NO LISTENER, so it is not worded like speech: no ครับ/ค่ะ/นะคะ or honorifics even "
    "from a character who is polite out loud, no explaining what they already know, no แปลว่า/ดังนั้น/"
    "\"which means\" working-out, no obligation to finish the sentence. Inside the quotes they are an "
    "I, never a she — and the pronoun is the one they use in their own head (ผม/ดิฉัน spoken → กู/ฉัน/"
    "เรา thought), which is usually not the one in their mouth. Usually shorter than their spoken "
    "lines because the listener's half is gone — but length is an outcome, not a target. The examples "
    "here are SHAPES, never lines to reuse — write this character's words for this moment. "
    "Under fear, pain or arousal it degrades further — repeats, breaks off, one syllable; a tidy "
    "paragraph of introspection at that moment is the layer failing.\n"
    "Ceiling two per turn, one per character, and none at all when nobody present is concealing "
    "anything. NEVER the player character's — their head belongs to the player. Never a plan, never "
    "anything that character has no way of knowing, and nobody in the scene hears it.")

# COST 11-11 · the two long asks above are STATIC text. Kept at the tail they were cache-miss on every turn
# (measured: narrator D ≈ 10k chars, 5.8k of it these two). `MOVE_STATIC` puts the full text in the cached
# scene prefix (B) and leaves these short pointers at the point of decision, next to the per-turn ceiling.
# W12 warns a rule stated far from the decision can lose force — hence the A/B (tools/probes/cost_cache_probe.py).
MOVE_STATIC = True
INNER_VOICE_POINTER = (
    "[TURN_DIRECTIVE — governs THIS turn on the inner-voice axis] The inner-voice layer is on and its full "
    "rule is in your instructions above — apply it exactly: where someone here is holding something back, "
    "ONE line of what they actually think, in 'single quotes', thinker named; at most two per turn, and NEVER "
    "the player character's.")
VOICE_POINTER = (
    "[TURN_DIRECTIVE — governs THIS turn on the voice axis] If a sound is made this turn its full rule "
    "is in your instructions above — apply it exactly: TRANSCRIBE the sound itself in \"quotes\", using the "
    "sounds the body's cue gives, shaped by its style's rules; never a report about the sound instead of it.")

VOICE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the voice axis]\n"
    "A body here is in an act this turn, so [VOICE] applies IF a sound is made. The measured failure this "
    "exists to stop: across 187 intimate turns this narration wrote a sentence ABOUT a sound 86% of the time "
    "and the sound itself 14% of the time — \"เสียงครางแผ่วเบา\" is a report, and a turn that "
    "makes a sound and renders it only as \"เสียง\"+adjective has skipped this layer entirely. "
    "So: TRANSCRIBE the sound, inside \"quotes\", in the language this scene is being narrated in, "
    "and let the sentence hold it rather than replace it.\n"
    "The body's cue names what its voice is made of: the register (whose voice this is — it never changes), the STATE "
    "colouring it, and the 1-2 SOUNDS the engine picked for this body at its stage in its style (FB9 F4). Use exactly those "
    "sounds when that body voices — bend the stretch and the tone by the style's rules in the cue, never swap in a sound it "
    "did not give, never write a heart symbol. Broken speech (the character's own words bent) only when the cue says it is "
    "allowed for that body now. A state's colour outranks volume: a voice being swallowed by shame near the top is quieter "
    "and more broken than one that has stopped keeping anything back.\n"
    "Nothing here is a quota: decide from the facts whether any voice breaks this turn — most turns have none. "
    "If one does, at most ONE transcription; a second ONLY when a body is at its peak (the peaker, and no one else). "
    "NEVER give every body a sound. Silence or breath is a correct answer. A male NPC's voice often stays breath, "
    "a grunt, a hiss or silence — never force a full moan every turn. If a sound IS made, someone here hears it; an unusual sound draws a reaction by common sense, not by a rule. For everyone whose body this turn's acts move (when "
    "that is more than one, the sound budget names them, and each gets their own) — and the density rule in "
    "[SOUND_PLACEMENT] still counts it. A turn where nobody's voice would break is a turn with no "
    "transcription in it — that is a correct answer, not a skipped one. The PC's wall in "
    "[VOICE_PC_WALL] is unchanged, but it governs the PC's WORDS: the sound a body makes when it is "
    "moved is the narration's to write exactly like anyone else's, even when the player chose to be "
    "moved. A body that stays silent through its own peak reads as an empty room, not as restraint.")


FORM_TAG = "ร่างกายทางเพศ:"
# ── PLAYER SPEECH (IKIGOE Q5/Q17/Q18, 2026-11-10) ────────────────────────────────────────────────────
# Measured on บ้านเหง่า (copy) 93 turns: the player typed quoted speech on 41 turns and it came back as
# direct speech on 16 (39%) — the rest were summarised away ("ยูกิโตะชะงักกับคำถามนั้น"). The narrator was
# only ever told to COPY the player's words when it happened to feel like it; nothing marked them as fixed.
# QUOTE = double-quote forms only. A single-quoted passage is the player writing their character's THOUGHT
# (rule [8]), and a speech verb with no quotes ("he asks what happened") is not a line to copy — guessing
# there would put words in the player's mouth, which is the one thing this layer must never do.
SPEECH_QUOTE = re.compile(r'"[^"\n]{1,300}"|“[^”\n]{1,300}”|「[^」\n]{1,300}」|『[^』\n]{1,300}』')

PC_WORDS_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the player's speech]\n"
    "The player wrote these words for {pc} to say this turn: {words}\n"
    "Put them on the page THIS turn as direct speech in \"double quotes\", in {pc}'s own voice and in the "
    "language the player wrote them — close to the player's wording, never translated, never turned into "
    "reported speech (\"he asked her whether…\"), never summarised, never quietly dropped. The action around "
    "them is narrated as always; the words inside the quotes are the fixed part. Do not add words to them, "
    "do not answer on the player's behalf, and do not decide what {pc} meant by them."
)


def player_words(tc) -> list:
    """The player's own quoted speech this turn — returned verbatim, quotes included."""
    raw = str(getattr(tc, "player_input", "") or "")
    return [m.group(0) for m in SPEECH_QUOTE.finditer(raw) if len(m.group(0)) > 2]


def pc_words_directive(tc) -> str:
    words = player_words(tc)
    if not words:
        return ""
    return PC_WORDS_DIRECTIVE.replace("{pc}", tc.save.name("pc")).replace("{words}", " / ".join(words))


BODY_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the body axis]\n"
    "[INTIMATE] carries the author's words for a body here (" + FORM_TAG + " …) and, for a non-player character, their "
    "appetite (นิสัยทางเพศ: … on their card). These are facts of the story the author chose on purpose — a scene that never lets "
    "them matter has dropped them. So, when this turn reaches that body (clothes come off, a hand finds it, it is "
    "seen, it is felt): (1) SHOW it in the prose — how it looks, fits, fills, how it feels against the other — through "
    "image and sensation, never a measurement or a number read out; (2) let the OTHER person REACT to it on the page "
    "in their own way, from their nature, experience and state in [INTIMATE] — a caught breath, a stare, nerves, a "
    "laugh, a hesitation, hunger, a word said aloud — and let it change what they do next. Only a non-player "
    "character reacts: when the body is an NPC's, describe it and leave the player-character's feelings to the "
    "player. Their นิสัยทางเพศ shapes how they move, ask and answer. The first time a body is met the reaction is "
    "the strongest; after that it carries on (getting used to it, still awed, teasing) instead of repeating. Where "
    "[INTIMATE] gives a weight (น้ำหนัก: …), let it be FELT when that part is held, lifted, pressed or moves — a hand "
    "that takes the weight, a sway, a drag, a body pressed down — now and then, not in every line."
)


# 10-13 SIZE · live ไซไฟแฟนตาซี 3 T14: BODY_DIRECTIVE ("when this turn reaches that body…") was in the prompt with the
# 9-inch form in [INTIMATE], and the prose gave "ของอุ่นหนัก" and a woman who never looked. v1's lesson (voxlane): a cue
# alone is obeyed rarely, a directive naming who/what/this turn is obeyed — so the first meeting is named.
FIRST_SIGHT = (
    "[TURN_DIRECTIVE — governs THIS turn: a first meeting]\n"
    "{viewer} meets {owner}'s sexual body for the first time THIS turn{size}. It is a beat of this turn, not a passing word "
    "or a vague 'something warm': (1) SHOW its scale as {viewer} meets it — against what is right next to it (a face, a "
    "hand, their own body), its weight, heat, length, what it would fill — through image and sensation, never a number "
    "or a measurement read out{form}; (2) {viewer} REACTS on the page, visibly{taste} — eyes held on it a beat too long, "
    "a breath caught, a word, the body answering before the mouth does — and that reaction changes what they do next."
)
FIRST_SIGHT_PC = (
    "[TURN_DIRECTIVE — governs THIS turn: a first meeting]\n"
    "{owner}'s sexual body is bared to the player-character for the first time THIS turn. SHOW it fully in image and "
    "sensation as it is met{form} — never a number — and let {owner} react to being seen from who they are (shame, "
    "pride, defiance, hunger). The player-character's own feelings stay the player's."
)
FIRST_SIGHT_TASTE = {
    "like": " — this is the size their card says they want (ขึ้นเมื่อ › ขนาดใหญ่): the pull shows in the body even if the mouth denies it",
    "off": " — this is a size their card says puts them off: wariness, a flinch, a pulling back",
}
FIRST_SIGHT_STRAIN = {
    2: " · for their body it is more than they have known — awe and nerves together",
    1: " · it is bigger than they are used to",
}


def first_sight_directive(save, f: dict) -> str:
    form = f" (the author's words: {f['form']})" if f.get("form") else ""
    if f["viewer"] == "pc":
        return FIRST_SIGHT_PC.replace("{owner}", save.name(f["owner"])).replace("{form}", form)
    taste = FIRST_SIGHT_TASTE.get(f.get("taste"), "") + FIRST_SIGHT_STRAIN.get(f.get("strain"), "")
    return (FIRST_SIGHT.replace("{viewer}", save.name(f["viewer"])).replace("{owner}", save.name(f["owner"]))
            .replace("{size}", f" (ขนาด: {f['size']})" if f.get("size") else "").replace("{form}", form)
            .replace("{taste}", taste))


# 10-16 FIT (เจ้านาย: "สัมผัสไม่ได้ถึงขนาดที่กำหนดไว้ให้กัสเลย") — the size had a directive on the FIRST meeting only;
# after it the strain was one word inside [INTIMATE] and the prose let it go (save 'ไซไฟแฟนตาซี 2' T14: lips "closed around
# him slowly", nothing in the way). W27's lesson again: a broad fact is skipped, a directive naming who and THIS turn is not.
FIT_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on size]\n"
    "{facts}. When this body is seen, held or in use, show it through image and sensation — never a number: {how}"
)
FIT_HOW = {
    0: "it fits — yet the size is still FELT: the fullness, the stretch around it, its weight, how far it reaches; no "
       "struggle is invented",
    1: "it does not go easily — the body has to adjust, there is a moment of stretch and pause before it gives",
    2: "it is more than this body can simply take — the jaw/body strains, it goes slowly a little at a time, there is a "
       "sting of too much and only part of it fits; the effort is visible and it changes how they move",
}
def fit_how_act(act) -> str:
    """ACTS · how the size is taken in this act, off the catalog row (fit mouth → by mouth · into the anus → anally)."""
    from .. import intim as IN
    sp = IN.act_spec(act)
    if sp.get("fit") == "mouth":
        return "by mouth"
    return "anally" if sp.get("pen") and "anus" in (sp.get("on") or []) else ""


# 10-23 SIZEPLAY (เจ้านาย: 'ฉากออรัล มักจะละลายเรื่องขนาดเสมอ … เข้าไปได้ไหม มากแค่ไหน รูปทรงลำคอเป็นอย่างไร … หน้าท้องนูน')
# — a size that fits (strain ≤ 0) had no directive at all, and none ever said how far in. Now a big size is said every turn
# it is taken, with the depth (web/v2/depth.py): the stage, the shape showing from outside, what is left out, the reaction.
FIT_DEPTH = ("The DEPTH is decided — it reaches exactly this far (no less, no more), what is left out stays out, and the "
             "reaction named here HAPPENS on the page: {depth}")
# live sizeplay_live_deep run 1: the strain-2 picture said "only part of it fits" while the depth said all of it — the prose
# took it all and showed no shape. With a depth, how far it gets is the depth's to say.
FIT_HOW_DEPTH = {k: v.replace(" and only part of it fits", "") for k, v in FIT_HOW.items()}
FIT_BULGE = ("A shape shows from outside this turn (the throat / the belly) — a fact when it does, and it is shown EVERY "
             "turn it is there, never once and dropped: where it rises (under the chin, down the throat, below or above the "
             "navel), how big and how clear its outline is, how it climbs with each push and sinks back as it draws out, "
             "the skin stretched over it; someone sees it, or a hand — hers or his — lies on it and feels it move. Each turn a "
             "NEW picture of it (a different angle, a different moment of the stroke), never last turn's sentence")
# FB7 12-05 · the size is felt from the first moment (เจ้านาย: "ถ้าใหญ่จริงมันส่งผลตั้งแต่สอดแล้ว")
FIT_ENTRY = ("ENTRY ({who}): this is the first going-in of the scene and the size is big — it shows from the very first "
             "moment, before any depth: the opening (the lips and jaw / the entrance) stretched to its limit around the "
             "head, a stop to breathe and adjust, it goes in a little at a time, the fullness and pressure felt at once. "
             "It never slides in the way an ordinary size would.")
FIT_FIRST = ("{who} has never taken a size like this before — no part of the body knows it yet: write the surprise, the "
             "care, the slow going, and the pain where the strain says so; experience with ordinary sizes does not help here.")
FIT_GRIP = ("GRIP ({who} — {of}'s size in the hand): {th} — show it through the hand and the eye, never a number.")
# ANATOMY 11-08 · the cervix (or the bend) is a wall, not a point on a line: without the force named, the tip stops there.
FIT_STOP = ("The depth named here is this turn's ceiling. If the force it needed was not given, it stops at the cervix "
            "(or the bend) and does not pass without that force. Passing needs force two turns running (less with "
            "experience; once the gate is open this scene it passes).")
FIT_CUM = ("A RELEASE went inside this turn: {cum} — it stays where it landed, it may leak out, and its amount is what "
           "swells the belly when it is large. If it landed in the throat it goes to the stomach; nothing shows for that.")
FIT_CONDOM = ("A CONDOM is on ({who}): nothing goes inside — no seed, no swelling from it — but the shape of what is inside "
              "still shows exactly as it would. On the way out the condom is seen: full, dripping, being rolled off or tied.")
FIT_CONDOM_BROKE = ("The condom BROKE this turn ({who}): what was inside went inside — write it as the failure it is.")
# DEPTHFIX 11-12 · "สุดลำ" means the man's whole length is inside; until then the prose may not say it.
FIT_FULL_RULE = ("'สุดลำ', 'โคนแนบ', 'มิดด้าม', 'to the hilt', 'full length', 'base pressed against her' are only for the "
                 "whole length inside. If any part stays outside, write 'ลึกสุดเท่าที่ไปได้' and name what stays outside.")
FIT_OPEN_RULE = ("The way is OPEN this scene: what was stopped at the barrier now passes without a new force — write it "
                 "sliding past where it stopped before.")
FRICTION_RULE = ("RUB: {what} — how far it reaches is decided; write exactly that and no more.")
FRICTION_PRESSURE = ("RUB: {act} · {pressure} — a friction act, no depth; write the contact and the pressure it makes.")
_CUM_WORD = {"น้อย": "a little", "ปกติ": "a normal load", "มาก": "a lot", "มหาศาล": "more than the body should hold"}
_WHERE_WORD = {"vagina": "inside the vagina", "uterus": "inside the womb", "rectum": "deep in the rectum",
               "colon": "in the colon", "mouth": "in the mouth", "throat": "at the back of the throat", "stomach": "swallowed"}


CUM_RUN = ("[TURN_DIRECTIVE — governs THIS turn on a release still going] {rows}. It began on an earlier turn and has NOT "
           "stopped. The FIRST paragraph of this turn is that release still going: two or three more pulses written one by "
           "one, each weaker and shorter than the last, more of it landing or running out where the row says (on top of "
           "what is already there — the amount keeps growing), his body still jerking with each, the other body feeling it. "
           "Only after that does the player's line go on. Never write that it had already stopped. No numbers.")


def cum_run_directive(tc) -> str:
    """CUMFX · the rows DEPTH.cum_run_turn left on the turn (a long release: นาน / ไม่หยุด on the card)."""
    rows = getattr(tc, "cum_runs", None) or []
    save = getattr(tc, "save", None)
    if not rows or not save:
        return ""
    bits = []
    for r in rows:
        where = {"outside": "outside, over skin and sheets", "condom": "into the condom, swelling it"}.get(r["where"], f"inside ({r['where']})")
        b = f"{save.name(r['who'])} is STILL coming{(' into ' + save.name(r['to'])) if r.get('to') and r['where'] not in ('outside', 'condom') else ''} — {where}"
        if r.get("visual"):                              # FB9 F3 · the picture climbs one step a turn while it runs
            b += f" — what shows now: {r['visual']}"
        if r.get("spots"):
            b += " (near where the first ones landed: " + " · ".join(r["spots"][:3]) + ")"
        if r.get("over"):
            b += " — already more than it holds: it spills out around him as he pulses"
        b += " — it ends this turn" if int(r.get("left") or 0) <= 0 else f" — it goes on {r['left']} more turn(s)"
        bits.append(b)
    return CUM_RUN.replace("{rows}", " ; ".join(bits))


def fit_directive(tc) -> str:
    """Each body this turn taking a size its experience cannot simply take (fit strain ≥ 1), or a big one (SIZEPLAY S2: a
    size that fits is still felt), or one reaching a stage that shows (S3) — on every such turn, not the first only. A pair
    the first-sight directive already speaks for keeps only its depth here. DEPTHFIX adds the full-length rule, the opened
    gate, and the friction reach (paizuri)."""
    from .. import intim as IN
    from .. import depth as DP
    seen = {(f["viewer"], f["owner"]) for f in getattr(tc, "first_sight", None) or []}
    facts, deep, top, bulge = [], [], None, False
    stop = cum_lines = condom_lines = ""
    full_rule = opened = False
    fr = []
    entry, first, grips = [], [], []
    for o in getattr(tc, "intim_out", None) or []:
        act = o.get("act")
        g = o.get("grip") or {}
        if g.get("th"):
            grips.append(FIT_GRIP.format(who=tc.save.name(g["who"]), of=tc.save.name(g["of"]), th=g["th"]))
        for me, f in (o.get("fit") or {}).items():
            st, d = f.get("strain"), f.get("depth") or {}
            if d.get("entry") and int(d.get("rank") or 0) >= 2:
                entry.append(tc.save.name(me))
            if f.get("first"):
                first.append(tc.save.name(me))
            if st is None or not (st >= 1 or IN.is_big(f.get("size")) or d.get("bulge") or d.get("stopped")
                                  or int(d.get("stage") or 0) >= 3 or d.get("pushed") or d.get("hw_in")):
                continue
            if d:
                deep.append(DP.line(tc.save.name(me), d))
                bulge = bulge or bool(d.get("bulge"))
                if not d.get("full") and float(d.get("length") or 0):
                    full_rule = True
                if d.get("through_open"):
                    opened = True
                if d.get("stopped") or d.get("key") in ("cervix", "cervix_press", "through", "uterus", "bend", "colon"):
                    stop = FIT_STOP
            if (me, f["of"]) in seen:
                continue
            how = fit_how_act(act)
            facts.append(f"{tc.save.name(me)} takes {tc.save.name(f['of'])}'s size ({f['size']}){(' ' + how) if how else ''} "
                         f"this turn: {f['word']}")
            top = max(top if top is not None else -1, int(st))
        x = o.get("friction") or {}
        if x.get("th"):
            fr.append(FRICTION_RULE.format(what=x["th"]))
        elif x.get("pressure"):
            fr.append(FRICTION_PRESSURE.format(act=x.get("act"), pressure=x["pressure"]))
        for who, c in (o.get("cum") or {}).items():
            if c.get("ml"):
                cum_lines += " " + FIT_CUM.format(cum=f"{tc.save.name(who)}: {_CUM_WORD.get(c.get('band'), c.get('band'))}, "
                                                       f"{_WHERE_WORD.get(c.get('where'), c.get('where'))}")
        for who, s in (o.get("condom") or {}).items():
            condom_lines += " " + (FIT_CONDOM_BROKE.format(who=tc.save.name(who)) if s == "broke"
                                   else FIT_CONDOM.format(who=tc.save.name(who)))
    if not facts and not deep:
        if grips:                                          # FB7 · a hand on a big size: the size directive speaks for it
            return ("[TURN_DIRECTIVE — governs THIS turn on size]\n" + " ".join(dict.fromkeys(grips)) + cum_lines
                    + condom_lines).strip()
        extra = ("[TURN_DIRECTIVE — how the rub lands] " + " ".join(dict.fromkeys(fr)) if fr else "")
        return (cum_lines + condom_lines + (" " + extra if extra else "")).strip()
    if not facts:
        out = "[TURN_DIRECTIVE — governs THIS turn on size]\n" + FIT_DEPTH.replace("{depth}", " · ".join(deep))
    else:
        out = FIT_DIRECTIVE.replace("{facts}", " · ".join(dict.fromkeys(facts))) \
            .replace("{how}", (FIT_HOW_DEPTH if deep else FIT_HOW)[max(0, min(2, top))])
        if deep:
            out += ". " + FIT_DEPTH.replace("{depth}", " · ".join(dict.fromkeys(deep)))

    def _add(s, extra):
        if not extra:
            return s
        return s + ("" if s.rstrip().endswith(".") else ".") + " " + extra

    out = _add(out, stop)
    out = _add(out, FIT_OPEN_RULE if opened else "")
    out = _add(out, FIT_FULL_RULE if full_rule else "")
    out = _add(out, FIT_BULGE if bulge else "")
    out = _add(out, FIT_ENTRY.format(who=", ".join(dict.fromkeys(entry))) if entry else "")
    out = _add(out, FIT_FIRST.format(who=", ".join(dict.fromkeys(first))) if first else "")
    out = _add(out, " ".join(dict.fromkeys(grips)))
    out = _add(out, " ".join(dict.fromkeys(fr)))
    return (out + ("." + cum_lines if cum_lines else "") + ("." + condom_lines if condom_lines else "")).strip()
