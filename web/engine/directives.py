"""Narrator directives, tracker encoding

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import re
from web.engine.clock import SLOT_EMPTY
from web.engine.clock import absolute_minutes
from web.engine.clock import date_source
from web.engine.clock import ingame_date_str
from web.engine.clock import ingame_time_str
from web.engine.clock import time_mode
from web.engine.clock import world_calendar
from web.engine.clock import world_time_line
from web.engine.clock import world_time_parts
from web.engine._host import H

# ── moved code ──
# ── The echo guard: the anti-repeat rule, moved to a channel that can win ─────────────────────────
# The rule itself is NOT new. `Prompts/Narrator/Core/20_input_context.txt` has said this since the
# beginning: "The earlier user/assistant messages are the story SO FAR — already shown to the
# player. Continue FROM them; NEVER repeat, re-narrate, or re-render their ending." Measured
# 2026-08-10, the model breaks it constantly — on the stretch the player complained about, the
# whole turn re-covers the previous turn's ground (Thai-trigram overlap 62.5 / 67.9 / 58.9% across
# the turn's three thirds, against 37 / 34 / 31% on a healthy 67-turn campaign), and there is no
# head-to-tail gradient: it is not a recap followed by fresh motion, it is a turn that stands still.
#
# So this is not a missing rule, it is a LOSING one, and this project has measured why twice:
#   · one line of instruction loses to the data sitting in front of the model (the translate round)
#   · "delivered" is not "carries weight" — the channel matters as much as the words (the eventcue
#     round, same day: the cue alone lost, the same text as its own system message won)
# Both winners here (PC_PEAK, EVENT_DUE) won by the same move: lift the instruction out of the big
# frozen core prompt and hand it over as its own system message next to the current turn. This does
# that for the continuity rule, and names the exact passage that is finished so the instruction has
# a referent instead of a principle.
#
# Cache: ~500 chars in the tail, the same order as peak_directive. That is the shape measured to
# keep the prefix at 87% — unlike [WORN_PHRASING], which was a large tail block that changed every
# turn and was switched off on 2026-08-04 for exactly that reason.
ECHO_GUARD_CHARS = 320          # how much of the previous turn's ENDING to quote back

ECHO_GUARD_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the continuity axis]\n"
    "The passage between the markers below is the ENDING of the previous turn. The player has "
    "ALREADY read it. It is your STARTING LINE, not your material.\n"
    "Do NOT restate it, paraphrase it, re-render that same moment in different words, or open by "
    "re-establishing where everyone is standing and what they are wearing or feeling — all of that "
    "is on the player's screen already. Your FIRST sentence must carry the scene PAST this passage: "
    "the next thing that actually happens.\n"
    "Reusing a sentence, image, gesture, or closing beat from it is a failed turn. So is a turn that "
    "ends where this passage already ended: by the close of THIS turn something in the scene must "
    "have CHANGED from what the passage describes — someone has moved, decided, spoken, arrived, or "
    "the situation has turned. Deepening the same frozen moment is not continuation.\n"
    "SCOPE — advance ONE beat, not the scene: this turn is the NEXT moment, never a run through the "
    "next several. Do not chase the change to its resolution, do not play out what the player would "
    "obviously do next, and keep this turn about the same length as the passage above. Close it "
    "mid-motion per [CLOSE] and hand control back. Moving too far is as wrong as not moving.")

def previous_close(db: Path, chars: int = ECHO_GUARD_CHARS) -> str:
    """The TAIL of the previous turn's narration — the beat it actually closed on.
    get_last_scene() takes the HEAD for scene continuity; the echo guard needs the other end,
    because the ending is what a turn replays when it opens by re-establishing the moment."""
    turns = H.all_logged_turns(db)
    if not turns:
        return ""
    txt = (turns[-1].get("narrator_output", "") or "").strip()
    return txt[-chars:] if len(txt) > chars else txt

def echo_guard_directive(db: Path, cfg: dict = None) -> str:
    """The directive for this turn, or "" when there is nothing to guard against (first turn) or
    the campaign switched it off. Empty string = block omitted entirely — never an empty system
    message, which would cost a cache line for nothing."""
    if not (cfg or {}).get("echo_guard", True):
        return ""
    tail = previous_close(db)
    if not tail:
        return ""
    return f"{ECHO_GUARD_DIRECTIVE}\n--- ALREADY SHOWN ---\n{tail}\n--- END ---"

# ── The knowledge wall: what the NARRATOR knows is not what the CAST knows ────────────────────────
# Found live on `Rattanakosin Empire` 2026-08-14, reported as "ตัวละครรู้สิ่งที่ฉันทำทั้งที่ยังไม่เคยบอกเลย".
# The player spent T18-T26 alone in his room designing a steam locomotive. Checked turn by turn,
# nobody saw it: the nurse knocked and stayed OUTSIDE the door (T26), the privy councillor looked at
# the bamboo drawing-tube and deliberately did not ask (T27), and the PC told no one. At T35 a letter
# arrived from a prince who has never been in a single scene, opening "ทราบว่าเริ่มต้นทำงานออกแบบ
# รถจักรไอน้ำแล้ว" — he knew.
#
# The model did not invent it. `Index/Stable_digest.json` hands the Narrator a [STORY SO FAR] block
# that states, in plain Thai, that the PC keeps a notebook of knowledge from the future and means to
# build Siam's first steam locomotive. It goes up every single turn, and the only thing its header
# forbids is RE-NARRATING it. Nothing anywhere told the Narrator that a fact in there is not a fact
# the cast has.
#
# And the rule that should have caught this DOES exist — in the other core. Auditor/Core/40_npc.txt:
# "knowledge = ONLY what this NPC currently knows/remembers (what it witnessed or was told) … never
# give an NPC knowledge it could not have." The Auditor obeyed it perfectly: at T34/T35 the
# councillor's `knowledge` holds nothing about the locomotive, and his shared_history even records
# that he does not know what was in the previous letter. But the Auditor does not write dialogue.
# grep `knowledge` across Prompts/Narrator/Core/*.txt returns exactly one hit — inside the word
# "acknowledgements". The core that speaks for every character in the world was never told the rule.
#
# 🔑 The failure shape is the one this project keeps meeting: not a missing rule, a rule shelved
# where it cannot act. So the fix is two halves, because either alone fails:
#   · the engine already KNOWS who was in the room — `present` is answered per NPC per turn — so the
#     engine is the one that must say so, and it marks the unwitnessed turns [UNSEEN] in the digest
#     and in recall, at the exact place the secret is written down (same move as event_due_directive
#     and coerced_gain: what the machine knows, the machine states)
#   · the rule itself rides its own system message beside the current turn rather than the 35KB
#     frozen core, because a rule buried in the core is a rule that loses — measured twice already
#     (eventcue, echoguard)
UNSEEN_TAG = "[UNSEEN]"

def scene_present_ids(auditor_out: dict) -> list:
    """The npc_ids the Auditor marked `present` for a turn — who was physically in the room.
    Emitting a profile row keeps a character TRACKED; `present` is the separate question of whether
    they were there (Auditor/Core/40_npc.txt [SCENE_PRESENCE]), and only the second one matters here."""
    br = (auditor_out or {}).get("directors_briefing") or {}
    return [p.get("npc_id") for p in (br.get("npc_profiles") or [])
            if isinstance(p, dict) and p.get("present") and p.get("npc_id")]

def presence_since(turns: list):
    """The first turn id whose briefing ANSWERS `present` at all — or None when this campaign never
    recorded it. Privacy is claimed only from that turn onward.

    This gate is the whole reason the feature is safe to switch on for existing saves. `present`
    arrived 2026-08-09; every turn played before it carries npc_profiles WITHOUT the key, so "no row
    says present" means "nobody asked", not "the player was alone". Measured over all 10 logged
    campaigns, reading the absence as evidence would have branded 247 of Zombie Apocalypse's 249
    turns, 241 of ไปเรื่อยๆ and all 103 of ไซไฟอวกาศ2 as private. With this gate: ZA's window is
    T247-248, ไซไฟอวกาศ's is T64-67, the three pre-field campaigns are left alone entirely, and the
    campaigns that DO carry the data mark 4-22% of their turns — which is what real play looks like."""
    for t in turns or []:
        tid = t.get("turn_id")
        if not isinstance(tid, int):
            continue
        profs = (((t.get("auditor_output") or {}).get("directors_briefing") or {}).get("npc_profiles") or [])
        if any(isinstance(p, dict) and "present" in p for p in profs):
            return tid
    return None

def unwitnessed_turns(db: Path, turns: list = None) -> set:
    """Turn ids that happened with NO other character in the room — the turns whose contents nobody
    in the world can know. Empty set for a campaign that never recorded presence (see presence_since),
    which is what keeps this a no-op on every save played before the field existed.

    Costs one log read (~14 ms on the 249-turn campaign, measured) — the same read echo_guard and
    the scene-weighted canon query already make each turn, and nothing next to an LLM call."""
    turns = H.all_logged_turns(db) if turns is None else turns
    start = presence_since(turns)
    if start is None:
        return set()
    out = set()
    for t in turns:
        tid = t.get("turn_id")
        if not isinstance(tid, int) or tid < start:
            continue
        ao = t.get("auditor_output") or {}
        # An OOC aside and a turn the Auditor was offline for (_make_fallback) never had presence
        # judged at all — same absence-of-data trap as the pre-field campaigns, one turn wide.
        if ao.get("is_ooc") or "[FALLBACK]" in H._as_text((ao.get("turn_summary") or {}).get("important_notes")):
            continue
        if not scene_present_ids(ao):
            out.add(tid)
    return out

def _turn_ranges(ids) -> str:
    """[3,4,5,9] → 'T3-5,T9'. Compact enough to ride inside a chapter's bracket, where the chapter
    itself is one folded paragraph covering ~10 turns and cannot be marked line by line."""
    ids = sorted(set(int(i) for i in ids))
    if not ids:
        return ""
    out, a, b = [], ids[0], ids[0]
    for i in ids[1:]:
        if i == b + 1:
            b = i
            continue
        out.append(f"T{a}" if a == b else f"T{a}-{b}")
        a = b = i
    out.append(f"T{a}" if a == b else f"T{a}-{b}")
    return ",".join(out)

# The wall itself. A CONSTANT string on purpose: it sits in the tail beside the echo guard, and a
# tail block that changes between turns is what killed [WORN_PHRASING]'s prompt cache on 2026-08-04.
# The turn-level detail is not repeated here — the [UNSEEN] tags in the digest and recall ARE the
# referent, the same way the echo guard quotes the passage it is talking about instead of describing it.
KNOWLEDGE_WALL_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the knowledge axis]\n"
    "The story-so-far digest, the recalled turns, the history and the world canon are what YOU know "
    "as narrator. They are NOT what the cast knows. A character may act on a fact ONLY if they were "
    "present when it happened, were told it on screen, or it stands in their own "
    "npc_profiles[].knowledge. When in doubt, that character does NOT know.\n"
    "This binds hardest on anyone NOT in this scene: a letter, a messenger, a summons, an order or a "
    "report can only carry what someone actually took to them. A character who turns up already "
    "knowing what the player did in private is a failed turn — it is the most common way this rule "
    "breaks, and it costs the player the secret they were still holding.\n"
    "A fact in the [SECRET REGISTRY] is known ONLY to characters whose secrets_known carries its "
    "code; for everyone else it does not exist — not in their mouth, letter or thoughts, on screen "
    "or off. Same for a turn tagged [UNSEEN]: nobody was there. You may narrate consequences in the "
    "world, never the fact itself, until the player has someone learn it in play.")

def knowledge_wall_directive(cfg: dict = None) -> str:
    """The wall for this turn, or "" when the campaign switched it off (cfg['knowledge_wall'])."""
    return "" if not (cfg or {}).get("knowledge_wall", True) else KNOWLEDGE_WALL_DIRECTIVE

# ── Inner voice — the same lesson, for the fourth time ────────────────────────────────────────────
# [INNER_VOICE] lives in Prompts/Narrator/Mature/49_inner_voice.txt and IS in the prompt the server
# sends: telemetry (`narrate_blocks`) shows core=60593 on mature turns against 37792 with the switch
# off, so the layer, the gate and the assembly were all correct from the first run. The model still
# wrote zero thoughts across three live turns while honouring the identical rule 6/8 in a bare probe.
#
# Measured, same scene and model, N=8 per condition, stripping the difference one block at a time:
#   bare prompt ....................................... 8/8
#   + one real thought-free prior turn (momentum) ..... 7/8
#   + canon / lang / POV blocks ....................... 6/8   ← still nothing like 0/3
#   repeating the whole rule as the last system block . 6/8   ← position alone buys nothing
#   real block shape, extra = knowledge_wall only ..... 4/8
#   …plus this directive .............................. 7/8
#
# So it is not the gate, not the switch, and not where the text sits — it is that a rule stated once
# in a 60k core loses to everything the turn stacks after it, and the shape that survives is the one
# the engine already uses for exactly this: a short [TURN_DIRECTIVE] in `extra`, last before the
# history. The comment above KNOWLEDGE_WALL_DIRECTIVE says the knowledge boundary needed this for the
# third time; the inner voice is the fourth. 🔑 A rule the model must ACT on every turn needs a line
# at the point of decision — the core states it, the directive asks for it.
#
# Deliberately a pointer, not a second copy: the bounds (who may not be read, what may not be
# thought, why an owner is mandatory) stay in the prompt file, and this repeats only what has to
# happen THIS turn plus the two walls that are dangerous to forget. Static text, so it costs the
# prompt cache nothing — the worncache trap is a tail that CHANGES between turns, not one that is
# merely present.
INNER_VOICE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the inner-voice axis]\n"
    "The mature layer is on, so [INNER_VOICE] applies to this turn: where a character present in the "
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
    "lines because the listener's half is gone — but length is an outcome, not a target: both the "
    "flinch ('อย่าเซ็น...') and the one with weight in it ('ถ้าเขาเซ็นตอนนี้ ฉันคือคนที่ปล่อยให้มันเกิด') are "
    "correct, and clipping every thought to two words is its own failure. The examples here are "
    "SHAPES, never lines to reuse — write this character's words for this moment. "
    "❌'เขาไม่ใช่พ่อค้าที่โง่... ถ้าถามถึงข้อห้าตรง ๆ แบบนี้ แปลว่าเขาอ่านละเอียดมาหมดแล้ว' → ✅'...รู้ทันนี่หว่า'. "
    "Under fear, pain or arousal it degrades further — repeats, breaks off, one syllable ('ไม่...' · "
    "'อีก...อีกแล้ว'); a tidy paragraph of introspection at that moment is the layer failing.\n"
    "Ceiling two per turn, one per character, and none at all when nobody present is concealing "
    "anything. NEVER the player character's — their head belongs to the player. Never a plan, never "
    "anything that character has no way of knowing, and nobody in the scene hears it.")

def inner_voice_directive(cfg: dict = None) -> str:
    """The inner-voice ask for this turn, or "" when the mature layer is off for this campaign.

    Gated on the SWITCH (mature_on), never on a data marker that merely tends to accompany it —
    that is the maturegate trap: a gate testing a value which used to imply the switch fails
    silently the day the implication is retired, and nothing announces it."""
    return INNER_VOICE_DIRECTIVE if H.mature_on(cfg or {}) else ""

# (ingame_date_str / ingame_time_str → engine/clock.py)

def get_stats(db: Path) -> dict:
    phys = H.load_json(db / "PC" / "01_Physical.json")
    mn   = H.load_json(db / "PC" / "02_Mental.json")
    inv  = H.load_json(db / "PC" / "03_Inventory.json")
    idx  = H.load_index(db)
    geo  = H.load_json(db / "World" / "01_Geography.json")
    laws = H.load_json(db / "World" / "06_Active_Laws.json")
    fx   = [(H._fx_str({"status_effects": [e]}) if isinstance(e, dict) else e)
            for e in phys.get("status_effects", []) if e]
    return {
        "turn":     idx.get("current_turn", 0),
        "hp":       phys.get("hp", 100),
        "stamina":  phys.get("stamina", 100),
        "mental":   mn.get("mental_state", 100),
        "location": geo.get("current_location", {}).get("name", "—"),
        # Every campaign owns a calendar internally now, so what the panel shows is decided by the
        # author's switch, not by whether a date happens to exist. An R world sees its day count —
        # showing it the engine's private ruler would be the leak the whole design avoids.
        # ⬇️ ส่ง `wcal` ด้วย ⇒ แผงนี้พูดวันเดียวกับแถบ [T:] ของผู้เล่า (2026-09-04-drawer)
        "gdate":    ingame_date_str(idx, time_mode(H.load_campaign_meta(db)), world_calendar(geo)),
        "gtime":    ingame_time_str(idx),                 # in-game clock HH:MM
        "fx":       "|".join(fx),                         # status effects ("" when none)
        "items":    len(inv.get("items", [])),
        "currency": inv.get("currency", 0),
        "pc":       (mn.get("profile", {}) or {}).get("name", ""),
        "laws":     len([l for l in laws.get("laws",[]) if l.get("is_active",True)]),
        "undo":     len(H.list_snapshots(db)),
    }

# ─── MOST Encoder ────────────────────────────────────────────────────────────

def _pc_state_bits(phys: dict, st, mn_v, mood: str = "") -> str:
    """The PC's body as WORDS, and silent when there is nothing to say.

    💥 What this replaces: `[P:hp:100|st:55|mn:0]` — three bare numbers, on every turn of every
    campaign, while the NPC side had been speaking in words for weeks
    (`[N:rena/rel:แม่|impassioned|stg:ถึงที่สุด]`). Measured across the saves, the asymmetry had a
    cost that showed: `ไปไหนดี` played **207 turns with mn = 0** and nothing in the prompt ever said
    a word about it, because a 0 among other integers is not a sentence. The axis with the fullest
    machinery was also the one that never moved — hp = 100 in 17 of 18 campaigns — while the two
    that really did bottom out had no cue at all.

    🔑 SILENT IN THE NORMAL BAND. Every field here disappears when the value is unremarkable, so an
    ordinary turn pays nothing and a word appearing at all means something happened. That is the
    only reason this could be afforded on both sides of the cast (เจ้านายเคาะ ⑧) — and it is the
    same lesson `liking`'s silent middle band taught.

    `hp` keeps its number: it is the one meter with mechanical meaning at exact values (death,
    unconsciousness) and it already has working cues of its own. What it gains is `pain`, which
    reads the wounds AND the missing blood, so the sentence the code has always spoken to the
    Narrator — "let the body show it (weakness, pain, blood)" — finally has a figure behind it."""
    bits = []
    for tag, meter, val in (("st", "stamina", st), ("mn", "mental_state", mn_v)):
        code = H.need_label(meter, val)
        if code:
            bits.append(f"|{tag}:{code}")
    _pain = H.need_label("pain", H.pain_now(phys))
    if _pain:
        bits.append(f"|pain:{_pain}")
    if mood:
        bits.append(f"|mood:{mood}")
    for meter, tag in H.NEED_PANEL_TAGS:
        code = H.need_label(meter, phys.get(meter, H.NEED_INIT[meter]))
        if code:
            bits.append(f"|{tag}:{code}")
    return "".join(bits)

# ─── "เมื่อไหร่" — ตัวสร้างเดียว ทั้งฝั่งพรอมต์และฝั่งจอ (2026-08-23-whenbar) ────────────────
# เจ้านายสั่ง: *"นำปฏิทินโลก และเวลาโลกมาขึ้นฝั่งสเตตัส… ถ้าวันในเกมเปลี่ยน บนหน้าจอต้องเปลี่ยนไป
# ตามเหมือนกันอย่างแม่นยำ รวมถึงเวลาด้วย ต้องแม่นยำฉันจะได้จับได้"*
#
# 🔑 คำว่า *แม่นยำ* ในที่นี้ไม่ได้แปลว่า "คำนวณให้ถูก" — เลขมันถูกอยู่แล้ว. มันแปลว่า **ห้ามมีเลข
#    ชุดที่สอง**. ทันทีที่หน้าจอเป็นผู้อ่านรายที่สองของ "ตอนนี้กี่โมงวันไหน" ความเสี่ยงคือสองฝั่ง
#    คำนวณเองคนละที แล้ววันหนึ่งเลื่อนไม่พร้อมกัน — รูปเดียวกับ due_day ที่วิ่งคู่ game_day
#    (spine_day_derive ใช้ 5 รอบกว่าจะขุดออก) และรูปเดียวกับคำไทยบนจอที่ดริฟต์จากคอลัมน์ในตาราง
#    (needs_ui U4.3). ⇒ ที่นี่จึงเป็น *ทางเดียว* ที่ตอบคำถามนี้ได้ และ [T:] กับการ์ดบนจอต่างก็
#    เรนเดอร์จาก dict ก้อนเดียวกันนี้ ไม่มีใครมีเลขของตัวเอง.
#
# ที่รับ `geo`/`hist_name` เข้ามาแทนที่จะอ่านดิสก์เอง เพราะ encode_most ถือ state ในมืออยู่แล้ว —
# ให้มันอ่านซ้ำจะกลายเป็นสองครั้งต่อเทิร์นบนเส้นทางที่ร้อนที่สุดของระบบ.
def world_when(geo: dict, index: dict, cfg: dict, hist_name: str = "") -> dict:
    """ทุกฟิลด์ของ "ตอนนี้เมื่อไหร่" — วันที่ · เวลา · ฤดู · อากาศ · วันที่นับได้ — เรนเดอร์แล้ว.

    อินพุตทั้งสามตัว (ปฏิทินของโลกเอง · ฤดู · อากาศ) คิดที่นี่ที่เดียว แล้วส่งต่อให้
    world_time_parts เป็นคนเรนเดอร์ ⇒ แถบ [T:] ที่ผู้เล่าได้รับ กับแผงสถานะที่เจ้านายอ่าน
    เป็นตัวเลขก้อนเดียวกันจริง ๆ ไม่ใช่สองก้อนที่บังเอิญตรงกัน."""
    _iso     = str(index.get("game_date") or "")
    _wcal    = world_calendar(geo)
    _season  = H.season_of(geo, _iso, H.clock_day(index))
    # เมล็ดสุ่มอากาศต้องเป็นตัวเดิมกับที่ encode_most ใช้ ไม่งั้นจอกับพรอมต์จะรายงานฟ้าคนละแบบ
    # ในเทิร์นเดียวกัน — ซึ่งเป็นอาการที่ดูเหมือน "เครื่องมั่ว" ทั้งที่เป็นแค่เมล็ดคนละเมล็ด
    _seed    = hist_name or H.story_start_date(index)
    _weather = H.weather_of(geo, _iso, H.clock_day(index), _seed)
    return world_time_parts(index, cfg or {}, _season, _weather, _wcal)

# ─── P6 · [A:] คนที่ไม่ได้อยู่ในฉาก แต่โลกยังควรรู้ว่าเขาทำอะไรอยู่ (2026-08-28-awaycast) ──────
# 💥 อาการที่วัดได้บนเซฟจริง `ไปๆ` T249: เรย์อยู่ `ห้องของตัวเอง` เรนะอยู่ `ห้องเครื่อง` — **ห้องข้าง ๆ
#    บนยานลำเดียวกัน** และการ์ดของทั้งคู่ก็จดไว้ครบ แต่แทรกเกอร์ที่ผู้เล่าได้รับมีแค่
#    `[N:yumi-warkner…]` ใบเดียว: `relevant_npcs` (หน้าต่าง 12 เทิร์น) คัดทั้งคู่ทิ้งก่อนถึงแทรกเกอร์
#    ⇒ ผู้เล่า **ไม่มีทางรู้เลยว่ามีใครอยู่บนยานอีก** โลกนอกห้องที่ยืนอยู่จึงตายสนิท
#
# 🔑🔑 หน้าต่าง 12 เทิร์นเป็นไม้บรรทัดที่ถูกสำหรับ `[N:]` (ใครกำลังอยู่ในบทสนทนา) แต่**ผิดสำหรับคำถามนี้**
#      — "ยังอยู่แถวนี้ไหม" เป็นคำถามของ *เวลาโลก* ไม่ใช่ของ *จำนวนเทิร์น*. คนที่ไม่มีใครพูดถึงมา 68
#      เทิร์น แต่ยืนอยู่ห้องเครื่องของยานที่เรานั่งอยู่ คือคนที่อยู่ใกล้ที่สุดในเรื่อง
#      (รอยเดียวกับที่ทำให้ `PLAN_STALL` ถูกถอดเมื่อ 07-28: เทิร์นวัดบทสนทนา ไม่ได้วัดโลก)
#
# ⚠️ ทำไมไม่ยัดเข้า `[N:]` เฉย ๆ: `[N:]` แปลว่า "คนที่อยู่ตรงนี้" ทั้งแถบ ถ้าเอาคนไม่อยู่ไปปนโดยไม่มี
#    ป้าย ผู้เล่าจะเขียนให้เขาพูดขึ้นมากลางฉาก — ซึ่งคืออาการเดิมที่ presence_lock ใช้เวลาทั้งวันไล่
#    ⇒ กลุ่มแยก คำถามแยก. และมันเงียบทั้งกลุ่มเมื่อไม่มีใครเข้าเกณฑ์ — เทิร์นสองคนจ่าย 0 ตัวอักษร
AWAY_CAST_MAX = 3        # เพดานคน (Rattanakosin มี 10 ใบ — ไม่งั้นได้แถบยาว 10 บรรทัดทุกเทิร์น)
AWAY_DO_CHARS = 40       # เพดานความยาวของ "กำลังทำอะไร"

def _away_cast(state: dict, index: dict) -> list:
    """คนที่ *ไม่ได้* อยู่ในฉาก แต่การ์ดของเขาบอกได้ว่าอยู่ไหน/ทำอะไร — ใกล้สุดก่อน.

    🔑 `do:` ดึงจาก `todo`/`plan_step` ที่การ์ดถืออยู่เท่านั้น **ห้ามให้ผู้เล่าคิดเอง** ไม่งั้นเรนะจะ
       "ตรวจเครื่องยนต์" ตอนเช้าแล้ว "ซ่อมท่อ" ตอนสาย โดยไม่มีอะไรเชื่อมกัน — คนละคนกันทุกเทิร์น
    🔑 คัดด้วยข้อมูลที่ *มีอยู่จริง*: ไม่มีทั้ง `where` ทั้ง `todo`/`plan_step` = ไม่มีอะไรจะพูด ⇒ ไม่เข้าแถว
       (ตรงข้ามกับการเดา ซึ่งจะกลายเป็นผู้เล่าแต่งที่อยู่ให้คนที่เครื่องไม่รู้จัก)"""
    cast = state.get("cast_all")
    if not isinstance(cast, list):
        cast = state.get("npcs") or []          # เส้นทางที่ถือรายชื่อเต็มอยู่แล้ว (load_state ตรง ๆ)
    turn = int((index or {}).get("current_turn", 0) or 0)
    # 🩸🩸 R3 (2026-09-03-countdown P1): เคยเป็น `clock_minutes(index)` เปล่า ๆ ซึ่งเป็น *เวลาของวัน*
    #    0-1439 แต่ `away_clock` ถูกประทับแบบ *ข้ามวัน* `day*1440+min` (apply_npcs :15580) ⇒ ทุกแคมเปญ
    #    ที่ `game_day ≥ 1` คำนวณผิด 100%: วัดจริง **17/25 การ์ดได้ away ผิด** และ 18 ใบได้ 0 ทั้งที่
    #    ของจริงไม่ใช่ 0 ⇒ ป้าย `|away:` หายไปเฉย ๆ และลำดับคัด 3 คนของ `[A:]` มั่ว (ทุกคนเสมอกันที่ 0).
    #    ผู้เรียก `_away_minutes` อีกสามรายเขียนนิพจน์นี้ถูกมาตลอด — ที่นี่คือรายเดียวที่หลุด.
    #    🔒 ห้ามแก้ให้ต่างจากอีกสามราย: `tests/countdown/p1_test.py` ล็อกว่าทั้งสี่ต้องเหมือนกัน
    now_min = absolute_minutes(index or {})
    rows = []
    for n in cast:
        # deadstate: `[A:]` แปลว่า "อยู่ที่อื่น กำลังทำอะไรอยู่" — คนตายไม่ตอบคำถามนั้น
        # ⚠️ E0 วัดแล้วว่าฟัน*ไม่*ติดแถวนี้วันนี้ แต่เป็นเพราะ AWAY_CAST_MAX=3 มีคนเป็นนั่งเต็มพอดี
        #    ไม่ใช่เพราะมียามกัน — คนเป็นหลุดไปคนเดียว คนตายได้ที่นั่งนั้นทันที
        if not isinstance(n, dict) or not n.get("npc_id") or H.in_scene_now(n, turn) or H.is_dead_row(n):
            continue
        where = str(n.get("where") or "").strip()
        # P4 · คำถาม "ตอนนี้เขาทำอะไรอยู่" มีคำตอบเดียวทั้งระบบ (npc_todo_now) — เดิมบรรทัดนี้
        # อ่าน `todo[0]` เองซึ่งเป็นกฎคนละใบกับที่ `enrich_npc_profiles` ใช้ แล้วสองที่ก็ตอบต่างกัน
        todo  = H.npc_todo_now(n)
        step  = str(_plan_step_of(n) or "").strip()
        do    = todo or step
        if not where and not do:
            continue                            # ไม่มีอะไรจะพูดถึงเขา
        aw = H._away_minutes(n, now_min)
        rows.append(((aw if aw is not None else 10**9), -H.npc_row_turn(n), n, where, do))
    rows.sort(key=lambda r: (r[0], r[1]))
    out = []
    for aw, _rt, n, where, do in rows[:AWAY_CAST_MAX]:
        seg = str(n.get("npc_id"))
        _nm = str(n.get("name") or n.get("descriptor") or "").strip()
        if _nm:                 seg += f"({_nm})"
        if where:               seg += f"|at:{where}"
        if do:                  seg += f"|do:{do[:AWAY_DO_CHARS]}"
        if aw not in (None, 10**9) and aw:
            seg += f"|away:{H.fmt_away(aw)}"
        out.append(seg)
    return out

def _plan_step_of(n: dict) -> str:
    """ขั้นที่ตัวละครกำลังทำอยู่ตามแผนของเขา — ตัวอ่านเดียว ไม่ให้ใครไปนับ index เอง.

    🩸 ร่างแรกผมอ่าน `plan_index` ซึ่ง **ไม่มีอยู่ในเครื่องนี้เลย** — ชื่อจริงคือ `plan_step` และมันเก็บ
    *เลขลำดับขั้น* ไม่ใช่ข้อความ (ดู app.py:6671 ที่ `_npc_brief` ใช้อยู่). ถ้าปล่อยไว้ `do:` จะตกไปที่
    ขั้นแรกเสมอ = คนที่เดินแผนมาถึงขั้น 3 ถูกรายงานว่ายังทำขั้น 1 อยู่ตลอดกาล"""
    pl = n.get("plan") or []
    if not isinstance(pl, list) or not pl:
        return ""
    try:    i = int(n.get("plan_step", 0) or 0)
    except (TypeError, ValueError): i = 0
    return str(pl[i]) if 0 <= i < len(pl) else str(pl[0])

# ════════════════════════════════════════════════════════════════════════════
#  เคาน์ดาวน์ในแทรกเกอร์ — [X:] (2026-09-07-cdtracker)
# ════════════════════════════════════════════════════════════════════════════
# 💥💥 ผู้บรรยายไม่เคยได้รับเคาน์ดาวน์เลยสักช่องจนถึงวันนี้. พรอมต์ `Prompts/Narrator/Core/`
#    ทั้ง 14 ไฟล์ไม่มีคำว่า deadline/countdown/days_left แม้แต่คำเดียว และป้ายอีเวนต์เพียงสองตัว
#    ที่ส่งถึงมัน (`EVENT_DUE` · `EVENT_PASSED` — ดู event_due_cues) **ยิงหลังเกิดแล้วทั้งคู่**
#    ⇒ แหล่งเวลาเดียวของมันคือ [T:] ซึ่งบอกแค่ "ตอนนี้กี่โมง" ไม่ได้บอก "อีกนานแค่ไหน"
#    ⇒ ถูกถามเมื่อไหร่ก็เดาสด ๆ. วัดบนเซฟจริง `ไปๆ (copy)` บีต p1 จากสแนปช็อต:
#         T107 (d7 13:30) เหลือจริง **13 ชม.** → เขียนว่า "เหลือไม่ถึงชั่วโมง"
#         T154 (d7 21:04) เหลือจริง **2 ชม. 56 น.** → เขียนว่า "อีกไม่ถึงสิบชั่วโมง"
#       วันเดียวกัน เวลาเดินไป 7 ชม. ครึ่ง แต่เคาน์ดาวน์ที่มันพูด *เพิ่มขึ้น* 10 เท่า
#    🔑 รูปเดียวกับ pulsarprime_narr_time: **"รู้ว่าตอนนี้กี่โมง" ≠ "รู้ว่าอีกนานแค่ไหน"**
#
# 🔑🔑 ความละเอียดหยาบลงตามระยะ **โดยตั้งใจ** (เจ้านายถามเองว่าเคาน์ดาวน์ระดับพลอตควรทำยังไง
#    "เพราะเป็นตัวที่นานมากอยู่แล้ว"). วัดของจริง 9 แคมเปญ 23 อีเวนต์: **61% เหลือเกิน 30 วัน**
#    และใบไกลสุด **996 วัน**. ถ้าส่งเลขดิบ `279d` เข้าไป กำแพงของ [T:] ("เมื่อพูดเวลา ต้องตรง
#    แทรกเกอร์เป๊ะ") จะทำให้ผู้บรรยาย *พูดมันออกมาจริง* ⇒ ตัวละครกลายเป็นคนรู้อนาคต และพลอต
#    สปอยล์ตัวเอง — ซึ่งเป็นเหตุผลเดียวกับที่ event_due_cues ไม่ยอมอ้างเนื้อ codex spine.
#    ⇒ ส่ง **ทุกใบ** ตามที่เจ้านายสั่ง แต่ใบที่ไกลได้ป้าย `far` แทนตัวเลข: ผู้บรรยายรู้ว่า
#      *มีอะไรรออยู่และยังอีกนาน* ซึ่งคือสิ่งเดียวที่มันใช้จริงในการวางน้ำหนักฉาก.
#    หลักการแม่เดิม (pulsarprime_gameclock): เครื่องเป็นเจ้าของ*อัตรา* โมเดลได้แค่*ป้าย* —
#    ที่นี่คือ เครื่องเป็นเจ้าของ *ความละเอียด* โมเดลได้เท่าที่ตัวละครควรรู้.
CD_FAR_DAYS   = 60     # เกินนี้ = `far` (ไม่ให้ตัวเลข) · ปรับได้ที่ Config/Settings.json
CD_MAX_ROWS   = 5      # ของจริงมากสุด 5 ใบต่อแคมเปญ (Spider Man 1) ⇒ เพดานนี้ไม่เคยตัดใครวันนี้
CD_LABEL_CH   = 28     # ชื่อบีตในแถบ — สั้นพอให้ทั้งกลุ่มอยู่ราว 120-200 ch


def countdown_far_days(cfg: dict = None) -> int:
    try:    return max(1, int((cfg or {}).get("countdown_far_days", CD_FAR_DAYS)))
    except (TypeError, ValueError): return CD_FAR_DAYS


def countdown_span(left_min, far_days: int = CD_FAR_DAYS) -> str:
    """นาทีที่เหลือ → ป้ายที่ผู้บรรยายจะได้เห็น. "" = ไม่ต้องแสดง (ถึงกำหนดแล้ว/ไม่มีนาฬิกา).

    ⛔ **ห้ามปัดลงเป็น 0** — "0h" อ่านว่า "ถึงแล้ว" ซึ่งเป็นคนละความหมาย และเป็นรอยเดียวกับที่
       Auditor เคยปัด due_in ที่สั้นกว่าหนึ่งวันลงเป็น 0 แล้วปิดเคาน์ดาวน์ทันทีที่เพิ่งเปิด
       (ดูกำแพงใน Prompts/Auditor/Core/70_events_time.txt)."""
    if not isinstance(left_min, int) or isinstance(left_min, bool) or left_min <= 0:
        return ""
    if left_min >= far_days * H.EVENT_MIN_PER_DAY:
        return "far"
    if left_min < 90:                       return f"{left_min}m"
    if left_min < H.EVENT_MIN_PER_DAY:        return f"{max(1, round(left_min / 60))}h"
    if left_min < 7 * H.EVENT_MIN_PER_DAY:    return f"{max(1, round(left_min / H.EVENT_MIN_PER_DAY))}d"
    return f"{max(1, round(left_min / (7 * H.EVENT_MIN_PER_DAY)))}w"


def countdown_rows(db: Path, index: dict, cfg: dict = None) -> list:
    """แถว `<id>:<ชื่อย่อ>/<span>` ของเคาน์ดาวน์ที่ *ยังไม่ถึงกำหนด* — ใกล้สุดก่อน.

    ⛔ **ไม่คิดเลขเอง** — ยืม `upcoming_events()` ทั้งดุ้น ซึ่งเป็นตัวเดียวกับที่แผง "Still to
       come" บนจอใช้. จอกับพรอมต์ต้องไม่มีวันบอกคนละเลข (pulsarprime_spine_day_derive:
       กฎเดียวกันที่เขียนสองฝั่ง ต้องแก้พร้อมกัน — และวิธีที่ไม่ต้องแก้พร้อมกันคืออย่ามีสองฝั่ง).
       มันยังพก overlay ของ spine (normalize_spine_days) มาให้ฟรีด้วย.

    ⛔ ใบที่ถึงกำหนดแล้ว (`left_min <= 0`) **ไม่อยู่ที่นี่** — `EVENT_DUE` ดูแลมันด้วยคำสั่งที่
       ชัดกว่า และการพูดถึงมันสองทางคือวิธีที่ฉากหนึ่งถูกเล่นซ้ำสองรอบ.
    READ-ONLY เหมือน upcoming_events — ไม่เปิดไฟล์เขียน ไม่ขยับนาฬิกา."""
    far = countdown_far_days(cfg)
    out = []
    for r in H.upcoming_events(db, index, CD_MAX_ROWS):
        span = countdown_span(r.get("left_min"), far)
        if not span:
            continue
        label = re.sub(r"[\[\]\|\s]+", " ", str(r.get("text") or "")).strip()[:CD_LABEL_CH]
        out.append(f"{r.get('id','?')}:{label}/{span}" if label else f"{r.get('id','?')}/{span}")
    return out


def encode_most(state: dict, index: dict, cfg: dict = None, db: Path = None) -> str:
    """(cfg added 2026-08-08 for status_mode. Optional and defaulting to None so every existing
    caller keeps working — with no cfg the switch reads its own default, which is ON.)

    `db` เพิ่ม 2026-09-07-cdtracker และวางไว้ **ท้าย signature** โดยตั้งใจ: การเพิ่มพารามิเตอร์
    *ตรงกลาง* คือสิ่งที่ทำให้ผู้เรียกแบบ positional พังเงียบในรอบ cardlane. ผู้เรียกที่ไม่ส่ง
    `db` มาได้แถบ **ไบต์เดิมเป๊ะ** — ไม่มี [X:] และไม่มีอะไรเปลี่ยน."""
    geo  = state["geography"]
    phys = state["physical"]
    mn   = state["mental"]
    inv  = state["inventory"]
    laws = state["laws"].get("laws", [])
    npcs = H.relevant_npcs(state["npcs"], index.get("current_turn", 0))   # footer shows the bounded working set; full NPC set stays on disk

    loc  = geo.get("current_location", {}).get("id", "unknown")
    # (time-of-day and the calendar now ride world_time_str; `current_date` — the real-world date —
    #  was already dead here and is not resurrected: a tracker the model reads must never carry it.)
    hp   = phys.get("hp", 100)
    st   = phys.get("stamina", 100)
    mn_v = mn.get("mental_state", 100)
    fx   = H._fx_str(phys)
    # Mature meters ride the bar only once they are non-zero. A campaign that never turns the layer
    # on never moves them, so it never pays a character for them — the same "cost nothing when
    # unused" contract as the NPC deep fields below.
    _it   = state.get("intimate") or {}
    _ar   = int(_it.get("arousal", 0) or 0)
    _ar_s = f"|ar:{_ar}" if (_ar or _it.get("peak_at_min") is not None) else ""
    # `|tr:` (trauma) was removed 2026-08-08 (pcslim). Saves written before that keep the key on
    # disk and it is simply never read — the bar stops mentioning a number nothing acts on.
    _tr_s = ""

    items = inv.get("items", [])
    inv_s = "|".join(i.get("id", i.get("name","?")) + (f" ×{i.get('qty',1)}" if i.get("qty",1) > 1 else "")
                     for i in items) or "none"

    npc_parts = []
    for n in npcs:
        rel = n.get("relationship", {})
        seg = f"{n.get('npc_id','?')}/rel:{rel.get('rel_type','neutral')}"
        # ── สถานะพิเศษ (P5) — words, not figures ────────────────────────────────────────────
        # The whole bond in named bands, with the composite state replacing the axes it speaks for.
        # The numbers are NOT sent alongside: two descriptions of one thing is how a model ends up
        # trusting the one we did not mean, and the arithmetic they would be used for is exactly
        # what this layer exists to have already done.
        if H.status_mode(cfg):
            # ⚠️ The `"fear" in rel` gate is the SAME one the numeric bar used, and it has to stay.
            # Without it a shallow character — a shopkeeper with a trust value and nothing else —
            # gets composites and bands built out of DEFAULTS, and the bar reports an intimate
            # state ("สนิทแต่ไม่มีใจ") about someone the story has recorded nothing about. Caught
            # by compliance_test C9.4, which has guarded exactly this line since the deep fields
            # were added: a shallow row must add nothing but its trust.
            _deep = "fear" in rel
            # …and a SECOND gate beside it, on the switch (2026-08-14). The bar is the model's own
            # reading of the bond, so leaving the mature bands in it with the layer off was the
            # other half of เจ้านาย's report: the card showed them and this line put them in front
            # of the narrator, in a campaign that never asked for either.
            _mat = H.mature_on(cfg)
            _fields = H.status_bar_fields(_mat) if _deep else ("trust",)
            words = H.status_words(rel, _fields, rel.get("mv") or {}, _mat) if _deep else \
                [H.status_band("trust", rel.get("trust", H.REL_NEUTRAL))]
            words = [w for w in words if w]
            if words:
                seg += "|" + "·".join(words)
            if _deep:
                # stage + compliance stay in every campaign: the ladder's low rungs are ordinary
                # romance and `cns` names WHY they go along, which is what consent is for.
                seg += f"|stg:{rel.get('stage', H.REL_STAGES[0])}|cns:{H.compliance_of(rel)}"
                # ── ความชำนาญ · ONE channel, the strongest (P3) ────────────────────────────────
                # Silent at zero, which is the honest answer for a character who has never done any
                # of it and is the common case for most of a cast. The channel is named because the
                # level alone would be the less useful half: `assured` says how, `(mouth)` says at
                # what, and the pair is what lets the narration write her as somebody with a history
                # in one thing rather than generically experienced.
                _sk_key, _sk_n, _sk_word = H.skill_top(rel)
                if _mat and _sk_word:      # derived from the act ledger — mature layer, by origin
                    seg += f"|skl:{_sk_word}({_sk_key})"
        else:
            # Deep fields ride the bar only for characters that HAVE them — which is to say, only
            # in a campaign that turned the mature layer on, and only for the handful of characters
            # with a real bond. No flag needed and no cost anywhere else: the keys simply do not
            # exist. `cns` is derived on the spot (compliance_of), never read from disk.
            seg += f"|trs:{rel.get('trust', H.REL_NEUTRAL)}"
            if "fear" in rel:
                seg += (f"|aff:{rel.get('affection', H.REL_NEUTRAL)}|des:{rel.get('desire', 0)}"
                        f"|fear:{rel.get('fear', 0)}|stg:{rel.get('stage', H.REL_STAGES[0])}"
                        f"|cns:{H.compliance_of(rel)}")
        # The body, and only once it has something to say. A fully dressed character standing at
        # rest is the default the narration already assumes, so spending characters restating it
        # every turn would buy nothing — this bar is read on every single turn of the campaign.
        _now = n.get("now")
        if isinstance(_now, dict) and _now:
            _dr = H.dress_state_of(_now)
            if _dr != H.DRESS_TIDY:      seg += f"|dr:{_dr}"
            if int(_now.get("arousal", 0) or 0): seg += f"|ar:{int(_now['arousal'])}"
            if _now.get("posture"):    seg += f"|pos:{_now['posture']}"
        npc_parts.append(seg)

    law_ids = [l.get("law_id","?") for l in laws if l.get("is_active", True)]

    # WHEN lives in one group now (2026-08-21). It used to be spread across three shapes — `t:` and
    # `date:` inside [W:], plus a whole separate [D:] that appeared only for calendar campaigns —
    # so the reader had to assemble the moment itself and the layout changed between campaigns.
    # [T:...] is fixed-position and always present; [W:] keeps only WHERE.
    # WHERE, as a chain from the outermost place inward, plus who the scene is following. `loc:` is
    # the stable id recall keys on and stays first; the readable half rides beside it rather than
    # replacing it. ⚠️ [L:] is already laws — the scene path lives inside [W:] because [W:] is
    # exactly what "where" means, and a second group for the same fact is how a tracker grows two
    # answers to one question.
    _away_row = _away_cast(state, index)
    _wpath = " › ".join(H._scene_path_from(geo))
    _who   = H.pov_short_name(mn) if isinstance(mn, dict) else ""
    # Season and weather, filled from the world itself. The slots were reserved as "-" when the
    # [T:] line landed, precisely so this could arrive without moving a single position.
    # Since 2026-08-23-whenbar the three inputs are gathered by world_when() rather than here, so
    # the status panel reads THIS moment instead of assembling a second one of its own.
    _when = world_when(geo, index, cfg or {},
                       str((state.get("history") or {}).get("world_name") or ""))
    base = (f"[W:loc:{loc}"
            + (f"|who:{_who}" if _who else "")
            + (f"|at:{_wpath}" if _wpath else "") + "]"
            f"{world_time_line(_when)}"
            f"[P:hp:{hp}"
            f"{_pc_state_bits(phys, st, mn_v, str(mn.get('mood') or '') if isinstance(mn, dict) else '')}"
            f"{_ar_s}{_tr_s}|dr:{H.dress_state_of(phys)}|fx:{fx}|cur:{inv.get('currency',0)}]"
            f"[I:{inv_s}]"
            f"[N:{' '.join(npc_parts) or 'none'}]"
            # P6 · เงียบทั้งกลุ่มเมื่อไม่มีใครเข้าเกณฑ์ — กลุ่มที่พิมพ์ `none` ทุกเทิร์นคือค่าใช้จ่าย
            # เปล่า ต่างจาก [N:] ที่ `none` มีความหมายจริง ("ไม่มีใครอยู่กับคุณ")
            + (f"[A:{' '.join(_away_row)}]" if _away_row else "")
            + f"[L:{','.join(law_ids) or 'none'}]")
    # ⏱️ [X:] เคาน์ดาวน์ที่กำลังนับ — **ท้ายสุด ก่อน [Chk:]** (เจ้านายสั่ง 2026-09-07:
    #    "จัดลำดับไว้ท้ายเลยเพราะเปลี่ยนแปลงตลอดเวลา").
    #    · ท้ายสุดถูกแล้วและ **ไม่มีค่าแคชเพิ่ม**: แถบนี้เดินทางใน `final_user` ซึ่งเป็นข้อความ
    #      สุดท้ายของพรอมต์และขยับทุกเทิร์นอยู่แล้ว (มี `_n` nonce). กติกาที่ narrate() ตั้งไว้เอง
    #      คือ "nothing **large** may sit after the history" — 5 แถว ≈ 120-200 ch ไม่ใช่ large.
    #    · **ต้องอยู่ก่อน [Chk:]** ไม่งั้นเช็คซัมไม่ครอบมัน (compute_chk เซ็นทุกอย่างข้างหน้า)
    #      ⇒ แถบที่ถูกแก้กลางทางจะตรวจไม่พบ.
    #    · **เงียบทั้งกลุ่มเมื่อไม่มีอะไรนับ** — แบบเดียวกับ [A:] (กลุ่มที่พิมพ์ `none` ทุกเทิร์น
    #      คือค่าใช้จ่ายเปล่า) และแบบเดียวกับที่ทำให้เซฟที่ไม่มีอีเวนต์ได้แถบไบต์เดิมเป๊ะ.
    #    · ตัว `X` เป็นของ Echo V7 เดิม (`[X:T:name/5d]` — คอมเมนต์ใน tick_events และ
    #      upcoming_events อ้างถึงอยู่แล้ว) จึงไม่ชนกับกลุ่มไหนในแถบนี้.
    #    · 🩸 `except` ตรงนี้เคยกว้างเป็น `Exception` เฉย ๆ — มิวเทนต์ M9 พิสูจน์ว่ามันกลืน
    #      ยาม `db is not None` ไว้ทั้งตัว: เปลี่ยนยามเป็น `if True` แล้ว **ไม่มีเทสใบไหนตาย**
    #      เพราะ db=None ไปตายข้างในแล้วถูกจับเงียบ ⇒ "ผู้เรียกเก่าไม่กระทบ" ถูกค้ำด้วยตัวจับ
    #      ข้อผิดพลาด ไม่ใช่ด้วยยาม. 🔑 **ยามที่ถูกยามอีกตัวบังไว้ ≠ ยามที่ไม่จำเป็น** — และ
    #      `except Exception` กว้าง ๆ คือวิธีที่บั๊กของโปรแกรมกลายเป็น "ไม่มีอะไรเกิดขึ้น".
    if db is not None:
        try:
            _cd = H.countdown_rows(db, index, cfg)
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            _cd = []                          # ข้อมูลบนดิสก์พัง — แถบต้องออก เทิร์นห้ามล้ม
        if _cd:
            base += f"[X:{' '.join(_cd)}]"
    # Signed checksum over everything before it — verifiable + tamper-evident.
    return base + f"[Chk:{H.compute_chk(base)}]"

def decode_most(s: str) -> dict:
    """Parse a MOST tracker string into readable fields for the tracker window."""
    groups = dict(re.findall(r"\[([A-Za-z]+):(.*?)\]", s or ""))
    def kv(body):
        d = {}
        for part in body.split("|"):
            if ":" in part:
                k, v = part.split(":", 1); d[k] = v
        return d
    w = kv(groups.get("W", "")); p = kv(groups.get("P", ""))
    # WHEN moved into [T:mode|date|HHMM|season|weather|dN] on 2026-08-21. Bars logged before that
    # carry it as [W:...|t:|date:] instead, and this function's whole job is reading bars that were
    # already written — so both shapes are parsed, new one first. (Same reason `tr` stayed below.)
    _t = (groups.get("T", "") or "").split("|")
    def _slot(i):
        v = _t[i].strip() if len(_t) > i else ""
        return "" if v == SLOT_EMPTY else v
    return {
        "location":  w.get("loc", ""),
        "who":       w.get("who", ""),          # whose scene this is (the PC today)
        "scene_path": w.get("at", ""),          # outermost › innermost; "" on a pre-2026-08-21 bar
        "time":      _slot(2) or w.get("t", ""),
        "date":      _slot(1) or w.get("date", ""),
        "mode":      _slot(0),          # C/R — "" for a pre-2026-08-21 bar
        "season":    _slot(3),
        "weather":   _slot(4),
        "day":       _slot(5),          # "d47"
        # P5a · ""  บนแถบที่ถูกบันทึกก่อน 2026-08-28 (มี 6 ช่อง) — เหตุผลเดียวกับที่ `tr` ยังอยู่ใน
        # ตัวอ่านนี้: ฟังก์ชันนี้อ่านแถบที่ *ถูกเขียนไปแล้ว* ทิ้งช่องไปคือทำให้เครื่องมือย้อนหลังตาบอด
        "daypart":   _slot(6),          # "morning" — คำชุดเดียวกับ TIME_ANCHORS/start_time
        "hp":        p.get("hp", ""), "stamina": p.get("st", ""), "mental": p.get("mn", ""),
        "dress":     p.get("dr", ""),          # derived label; absent on turns logged before 2026-07-29
        "arousal":   p.get("ar", ""),          # mature layer; "" unless in use
        # `tr` is LEGACY: nothing writes it since 2026-08-08 (pcslim). Kept in the reader on
        # purpose — this parses bars that were already logged, and dropping it would blind every
        # backward-looking tool to turns that do carry the field.
        "trauma":    p.get("tr", ""),
        "fx":        p.get("fx", ""), "currency": p.get("cur", ""),
        "inventory": groups.get("I", ""), "npcs": groups.get("N", ""), "laws": groups.get("L", ""),
        # P6 · "" ทั้งบนแถบที่ยังไม่มีกลุ่มนี้ (ทุกเทิร์นก่อน 2026-08-28) และบนเทิร์นที่ไม่มีใครอยู่
        # นอกฉาก — สองอย่างนี้อ่านออกมาเหมือนกันโดยตั้งใจ: ผู้อ่านแถบไม่มีเรื่องต้องทำต่างกัน
        "away_cast": groups.get("A", ""),
        # ⏱️ "" ทั้งบนแถบที่ยังไม่มีกลุ่มนี้ (ทุกเทิร์นก่อน 2026-09-07) และบนเทิร์นที่ไม่มีอะไร
        # นับถอยหลัง — เหตุผลเดียวกับ [A:]. ต้องอยู่ในตัวอ่านด้วย ไม่งั้นหน้าต่างแทรกเกอร์บนจอ
        # กลืนกลุ่มนี้เงียบ ๆ และเจ้านายตรวจด้วยตาไม่ได้ว่ามันถูกส่งจริง.
        "countdowns": groups.get("X", ""),
        "chk":       groups.get("Chk", ""), "error": groups.get("E", ""),
    }

# ─── Prompts ─────────────────────────────────────────────────────────────────

# (read_prompt + _PROMPT_CACHE → engine/storage.py)

# ─── Auditor ─────────────────────────────────────────────────────────────────

_REQUIRED = {"intent","action_success","stat_changes","flag_changes",
             "most_updated","directors_briefing","turn_summary"}

# ════════════════════════════════════════════════════════════════════════════
#  §15 · AUDITOR — call, verify, round-2 label pass
#       ผู้ตรวจ: เรียก · ตรวจงานผู้เล่า · ถามป้ายรอบ 2
# ════════════════════════════════════════════════════════════════════════════
# The Auditor is the one blocking leg with nothing on screen while it runs: the player stares at a
# spinner until it returns. Its HTTP `timeout` cannot bound that wait (it is an idle guard — see
# llm._read_json_by_deadline), so the wait gets its own wall-clock ceiling, spent across every
# attempt. Chosen from this engine's own 1,683 logged calls: p50 5.8s, p99 20.4s — 60s is 3× p99 and
# would have abandoned 0.71% of the calls that eventually succeeded, all of them ones the player had
# long since given up on. Past the ceiling the turn takes the fallback Auditor it already has for a
# failed call, so the story continues instead of hanging.
AUDITOR_DEADLINE = 60

# ─── The small in-play countdown, and why it needed a turn directive (2026-08-17) ────────────────
# 💥💥 Measured across this project's ENTIRE history — 1,134 logged turns in 12 campaigns — the
# Auditor opened **2** live events, and BOTH carried `days_left: null`. The countdown machinery is
# not broken and never was: events_countdown_test.py drives tick_events/apply_events/_events_view
# deterministically and they are green. What was missing is the INTAKE. Same scar as voxtimbre and
# Showrunner phase B — a complete mechanism with nothing feeding it.
#
# The control case is as clean as this project will ever get. Rattanakosin T23: the player has the
# servant post a letter to Nikola Tesla in the United States, and the Narrator writes, in that same
# turn, *"อีกไม่กี่สัปดาห์เขาจะได้อ่านมัน"* — the fiction states its own clock out loud. Replayed
# from the real snapshot against the real prompt: **0 events in 3/3 runs**. With this directive
# appended to the SAME call: **3/3 runs, days_left=30 every time** (a 1905 steamship crossing —
# the model even names เรือกลไฟ). 0/3 → 3/3 on one turn's worth of text.
#
# 🔑 Why the core prompt could not carry it, for the FIFTH time (see the comment above
# KNOWLEDGE_WALL_DIRECTIVE, which already counted to three, and inner_voice_directive which made
# four): 70_events_time.txt DOES instruct this — it defines days_left, in-game days, "set days_left
# honestly to the fiction's timescale". It is simply outnumbered. That one paragraph sits inside a
# ~35k-character core, wrapped in prohibitions (`WALL: ONLY from three legitimate sources`,
# `NEVER fabricate`, `never invent churn`, `DEFAULTS to impact:small`) written to stop railroading —
# and they work, on the honest case too. A rule that must be ACTED ON every turn has to travel WITH
# the turn. The engine cannot gate this on detection, because "did the scene start a clock" is
# exactly the thing only the model can see — so it rides every play turn, like the other four.
EVENT_INTAKE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the countdown axis] WALL: if the fiction THIS TURN set "
    "something in motion that resolves LATER — a letter/message/order sent, a journey begun, a "
    "delivery or reply awaited, a repair/build/study started, an appointment or deadline agreed, an "
    "NPC dispatched on an errand — you MUST open exactly one event in event_updates.new for it and "
    "give it due_in = how long that takes in THIS world's era and geography, in the unit the "
    "fiction used: {n:4,unit:\"hours\"} for a jump point four hours out, {n:10,unit:\"minutes\"} "
    "for supper, {n:3,unit:\"weeks\"} for a letter by steamship. Report the span as stated; never "
    "convert to days yourself, never round a short one down. This is bookkeeping the engine "
    "CANNOT do for itself — it cannot see what the scene "
    "set running — and it is NOT a plot hook: the anti-railroad wall does not apply, because you "
    "are recording a consequence the player's own action just created, not inventing one to steer "
    "them. If this turn set nothing in motion, add nothing."
)

KNOWLEDGE_REVIEW_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the knowledge axis] WALL: read PC_known_facts above. If "
    "anything in THIS TURN has made one of those entries FALSE — the thing described as unfinished "
    "was finished, the character described as unconscious woke, the place described as locked was "
    "opened — you MUST list that entry in turn_summary.stale_knowledge, copying a distinctive "
    "fragment of its wording. The engine drops what you name and cannot work this out for itself: "
    "every entry it keeps is re-read to the Narrator next turn as a present-tense truth, so a fact "
    "the story has already overturned does not merely sit there — it gets written into the prose "
    "again. If nothing this turn overturned any of them, add nothing."
)

# The Narrator gets a character's looks through exactly one channel — brief.npc_profiles[].bio, filled
# from disk by enrich_npc_profiles — and measured live on 2026-08-28 it read that channel as background
# rather than as a record to honour. A/B on ไปๆ, 8 turns per arm, same save, same input, DeepSeek:
# with no card the Narrator contradicted the disk on 7 of 8 turns and matched it on 0; with the card in
# hand it still contradicted on 3 and matched on 3. The card halved the error and could not close it,
# because nothing in the prompt ever said the card OUTRANKS the Narrator's own earlier prose — and its
# own prose is what it had been drawing faces from for the 121 turns the roster was empty.
#
# So this rides `extra` like the five before it. That is the [TURN_DIRECTIVE] scar for the EIGHTH time:
# a rule that must be acted on every turn does not reach the turn from the core alone (see memory
# pulsarprime_turn_directive). It silences itself when no profile this turn carries a bio, because a
# directive that cannot apply is not free — it is prompt the model still reads and pays for.
#
# The wording deliberately makes SILENCE the safe answer rather than invention: a character described
# in less detail is correct, one given the wrong hair is not. That is the boss's own standard for this
# bug — the complaint was never "it didn't mention her hair", it was "it said brown when the record
# says red".
CARD_APPEARANCE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the appearance axis] WALL: brief.npc_profiles[].bio is the "
    "AUTHORITATIVE record of how these characters look — hair, eyes, skin, build, height, scars, age. "
    "Every physical detail you state about one of them MUST match that record. Where the record "
    "disagrees with your OWN earlier prose, the record wins and the earlier line was wrong: it was "
    "written on a turn when this record was not in front of you, and repeating it now makes the error "
    "permanent canon. NEVER invent a feature the record does not state — where it is silent, leave that "
    "feature unmentioned rather than filling it in: a character described in less detail is correct, a "
    "character given the wrong hair is not. Never quote, announce, or list the record itself — it is "
    "what you KNOW, and it reaches the reader only through what the scene can see. Characters whose "
    "record you hold THIS turn: {names}. Anyone not on that list is not covered by this directive."
)

# ─── P4 · ตัวอ่านของป้ายห้อง — "ที่นี่ทำไม่ได้ ที่ทำได้ชื่อนี้" (2026-08-28-locafford) ──────────
# 🔑🔑 ช่องใหม่ต้องมีคนอ่านตั้งแต่วันที่ลง ไม่ใช่รอเฟสถัดไป. โปรเจคนี้เจอรอย "มีคนเขียนแต่ไม่มีคน
#     อ่าน" มาแล้วอย่างน้อยสองครั้ง (voxtimbre: กลไกครบ เทสเขียว ใช้จริงได้ 11/46 ใบ · ธง source
#     บนการ์ดที่ถูกเก็บลง core แล้วไม่มีใครเรนเดอร์) ⇒ P4 จึงลงพร้อมผู้อ่าน ไม่ใช่ลงเป็นข้อมูลเปล่า.
#
# ทำไมผู้อ่านคนนี้ *จำเป็นวันนี้* ไม่ใช่รอ P5:
#   ① P3 เพิ่งปิดวงจรความต้องการของ NPC เมื่อวานนี้ ⇒ มิเตอร์เดินถึงแถบที่มีชื่อได้จริงแล้ว
#   ② พอถึงแถบนั้น ผู้เล่าจะพาตัวละครไปหาห้อง — และวันนี้มันไม่มีแผนที่ในมือ มันจึง *เสกชื่อห้อง*
#   ③ ชื่อที่เสกขึ้นใหม่ทำให้ apply_location แตกใบใหม่บนแผนที่ (จับคู่ด้วยชื่อเป๊ะ ๆ) — วัดของจริง
#      ทั้งเครื่องแล้ว **46 คู่ใน 201 ห้องมีชื่อซ้อนทับกัน** · `ไปเรื่อยๆ` มีครัวสามใบ
# ⇒ การยื่นชื่อห้องที่ *อยู่บนแผนที่แล้ว* ให้ผู้เล่า จึงแก้สองอย่างพร้อมกัน: เรื่องเดินถูก และแผนที่ไม่แตกใบ
#
# 🔇 เงียบตอนทุกอย่างปกติ — ท่าเดียวกับ _pc_state_bits: ไม่มีใครถึงแถบ = 0 ตัวอักษร · ถึงแถบแต่
#    ห้องนี้ทำได้อยู่แล้ว = 0 ตัวอักษร · ยังไม่มีห้องไหนถูกติดป้าย = 0 ตัวอักษร.
WHERE_TO_MAX = 3        # กี่ความต้องการต่อเทิร์น — เกินนี้คือฉากที่มีปัญหาใหญ่กว่าเรื่องหาห้อง

def _needs_wanting(store: dict) -> list:
    """แกนที่คนนี้ "ถึงแถบที่มีชื่อ" แล้ว เรียงจากเดือดร้อนที่สุด — ใช้ไม้บรรทัดอันเดียวกับที่
    แถบ [P:] และการ์ดบนจอใช้ (need_label) ไม่มีเกณฑ์ชุดที่สอง."""
    out = []
    for meter in H.need_live(H.NEED_AFFORD):
        val  = int((store or {}).get(meter, H.NEED_INIT[meter]) or 0)
        code = H.need_label(meter, val)
        if not code:
            continue                         # ช่วงปกติ = ไม่มีอะไรจะพูด
        # ความเดือดร้อน: มิเตอร์ที่ *ต่ำ* คือขาด (อิ่ม/ชุ่มคอ) · ที่ *สูง* คือปวด (ปวดเบา)
        urg = val if H.NEED_INIT[meter] == 0 else (100 - val)
        out.append((urg, meter, H.NEED_AFFORD[meter]))
    return sorted(out, reverse=True)

def where_to_directive(state: dict, turn: int = 0) -> str:
    """คำสั่งต่อเทิร์น: ใครในฉากต้องการอะไร · ที่นี่ทำไม่ได้ · ห้องที่ทำได้ชื่อว่าอะไร.

    รับ `state` ที่คนเรียกถืออยู่แล้ว ไม่อ่านดิสก์ซ้ำ — เส้นทางนี้ร้อนที่สุดของระบบ.

    🩸 รอบแรกผมกรอง "ใครอยู่ในห้อง" ด้วย `n.get("present")` แล้วมันเงียบทุกเทิร์น: **`present` ไม่ใช่
    คีย์บน `Profile.json` เลย** (เช็คของจริงสามใบใน `ไปๆ` = `None` ทั้งหมด) ⇒ ประตูกรองทุกคนทิ้ง
    = ตัวอ่านที่ไม่เคยพูด ซึ่งคือรอยเดียวกับที่ทั้งงานนี้ตั้งใจจะไม่ทำซ้ำ. ไม้บรรทัดจริงของเครื่อง
    คือ `in_scene_now(prof, turn)` ที่นับจาก `last_seen_turn` — และมันมีที่อยู่ที่เดียวโดยตั้งใจ
    (ดู in_scene_during) ⇒ เรียกตัวนั้น ไม่เขียนเงื่อนไขชุดที่สอง."""
    if not isinstance(state, dict):
        return ""
    geo = state.get("geography") or {}
    here = H._room_can(geo.get("current_location") or {})
    lines = []
    # ตัวผู้เล่นก่อน แล้วค่อยคนที่อยู่ในห้องเดียวกันจริง ๆ — คนที่ไม่ได้อยู่ตรงนี้ไม่ใช่เรื่องของฉากนี้
    _who = [(H.pov_short_name(state.get("mental") or {}) or "ตัวผู้เล่น", state.get("physical") or {})]
    for n in (state.get("npcs") or []):
        if not isinstance(n, dict):
            continue
        now = n.get("now")
        if isinstance(now, dict) and now and H.in_scene_now(n, turn):
            _who.append((str(n.get("name") or n.get("npc_id") or "?"), now))
    for name, store in _who:
        # ป้ายที่คนนี้ต้องการ *และ* ห้องนี้ตอบไม่ได้ — เรียงจากเดือดร้อนสุด
        want = [tag for _u, _m, tag in _needs_wanting(store) if tag not in here]
        if not want:
            continue                         # ที่นี่ทำได้อยู่แล้ว ⇒ ไม่ต้องบอกทาง
        # คนหนึ่งคนเดินไปได้ที่เดียว ⇒ ถามหา *ห้องที่คุ้มที่สุดของเขา* ไม่ใช่ถามทีละป้าย
        # (ดู best_place_for — จำลองบนเซฟจริงแล้วการถามทีละป้ายให้ครัวคนละใบในประโยคเดียว)
        place, hit = H.best_place_for(geo, want)
        if not place:
            continue                         # ยังไม่มีห้องไหนถูกติดป้ายว่าทำได้ ⇒ เงียบ ไม่เดา
        if len(lines) >= WHERE_TO_MAX:
            break
        lines.append(f"{name} needs to {' and '.join(hit)} — the nearest place on the map that "
                     f"serves that is \"{place}\", and this scene's place does not")
    if not lines:
        return ""
    return ("[TURN_DIRECTIVE — governs THIS turn on the where-to axis] " + " · ".join(lines)
            + ". These places are ALREADY ON THE MAP: if the scene goes to one, name it with that "
              "EXACT spelling. Inventing a second name for the same room splits it into two places "
              "the engine can never merge again. This is a fact about the map, not an instruction to "
              "move anyone — the scene goes there only if the story would take it there.")

def card_appearance_directive(briefing: dict) -> str:
    """The appearance rule, emitted only on turns that actually carry a record to honour.

    Named off the briefing rather than off cfg because the gate IS the data: the directive is worth its
    tokens exactly when at least one profile arrived with a bio, and on a turn with an empty roster it
    would be a rule about nothing. Returns "" then, which the call site drops."""
    names = []
    for p in (briefing or {}).get("npc_profiles") or []:
        if not isinstance(p, dict) or not str(p.get("bio") or "").strip():
            continue
        n = str(p.get("name") or p.get("descriptor") or p.get("npc_id") or "").strip()
        if n and n not in names:
            names.append(n)
    if not names:
        return ""
    # Capped for the reason every roster in this prompt is capped, and sorted by nothing — the order is
    # the briefing's own, which enrich_npc_profiles already fixed.
    return CARD_APPEARANCE_DIRECTIVE.format(names=", ".join(names[:6]))

# ─── deadstate · กฎความตาย ที่เงียบสนิทเมื่อไม่มีคนตายอยู่ในไบรฟ์ ────────────────────────────
# รูปเดียวกับ card_appearance_directive เป๊ะ และด้วยเหตุผลเดียวกัน: **ประตูคือข้อมูลเอง**.
# ⛔ ไม่เขียนกฎนี้ไว้ในคอร์อย่างเดียว เพราะการ์ดของคนตายมีหน้าตาเหมือนการ์ดคนเป็นทุกประการ ยกเว้น
#    ฟิลด์เดียว — และ "ฟิลด์เดียวในก้อน JSON" คือสิ่งที่โมเดลมองข้ามได้ง่ายที่สุด (รอยเดิมของโปรเจกต์:
#    ข้อมูลอย่างเดียวได้แค่ครึ่งทาง ต้องบอกด้วยว่าข้อมูลนั้นมีสถานะอะไร ชนะอะไร)
# ⛔ และไม่ยิงทุกเทิร์น เพราะ "directive ที่ใช้ไม่ได้ไม่ฟรี" — วัดแล้วทั้งเครื่องมีคนตาย 2 ใบ
#    ⇒ เทิร์นเกือบทั้งหมดของทุกแคมเปญจ่าย 0 ตัวอักษร
DEAD_CAST_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the life axis] A profile carrying life:\"dead\" belongs to "
    "a character who is DEAD. They are in your material because the living remember them, not because "
    "they can act. WALL: they may not speak, appear, arrive, be met, act, or be reported as doing "
    "anything now — not on screen, not off screen, not in a message, and not in another character's "
    "plan for later. Nothing about their present state exists to describe: no mood, no errand, no "
    "location, no intention. ROOM: they live fully in the past tense and in other people's heads — "
    "memory, grief, a story told about them, a possession they left, a resemblance in their child, a "
    "flashback the prose marks as the past. Write those freely. If the player addresses them as though "
    "living, the world answers that they are gone; do not quietly bring them back to make the line "
    "work. Dead this turn: {names}."
)

def dead_cast_directive(briefing: dict) -> str:
    """กฎความตายสำหรับเทิร์นนี้ หรือ "" เมื่อไม่มีคนตายอยู่ในไบรฟ์เลย

    อ่านจาก `briefing` หลัง enrich (ที่เดียวกับ card_appearance_directive) เพราะนั่นคือชุดที่โมเดล
    *ถืออยู่จริง* เทิร์นนี้ — ไม่ใช่รายชื่อคนตายทั้งแคมเปญ ซึ่งจะเป็นกฎเรื่องคนที่ไม่ได้อยู่ในมือ."""
    names = []
    for p in (briefing or {}).get("npc_profiles") or []:
        if not isinstance(p, dict) or str(p.get("life") or "") != H.LIFE_DEAD:
            continue
        n = str(p.get("name") or p.get("descriptor") or p.get("npc_id") or "").strip()
        if n and n not in names:
            names.append(n)
    return DEAD_CAST_DIRECTIVE.format(names=", ".join(names[:6])) if names else ""


# The negative twin of the rule above, and the half that makes the pair hold up over time. That one
# governs the characters whose record the Narrator HAS; this one governs the ones it does not — and
# the second group is where every measured error actually came from. Two deterministic guards decide
# who gets a card (force_named_npcs on the player's wording, force_present_npcs on the save's
# presence), and both were built to be widened; neither can ever be complete. A nickname the author
# never wrote down, "the red-haired one", somebody the story invents this minute — each of those
# lands outside both guards, and until now the Narrator's only way to write such a person was to
# invent how they look. Measured: 159 of 1,718 real turns (9.3%) describe the face or age of a
# roster character whose card was not in that turn's briefing, and in `ไปๆ` one character was given
# three different eye colours across one campaign.
#
# So the wall is aimed at the CLASS, not at any one hole: whoever the engine failed to hand over,
# for whatever reason, degrades to "may be named, may not be described" instead of "invented". That
# is what keeps the next miss from becoming the next wrong hair — including misses in code not
# written yet.
#
# The list is names and roles, never cards: measured on `ไปๆ (copy)` it is 297 characters against
# 6,839 for the same cast as real profiles — 23× cheaper — and it rides `extra`, the tail block the
# caching note in narrate() names as the safe place for a few hundred characters. Silent whenever
# the roster is fully carded, for the reason every directive here is: one that cannot apply is not
# free, it is prompt the model still reads and pays for.
UNCARDED_CAST_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the appearance axis] These people EXIST in this world "
    "and you are holding NO record of them this turn: {names}. Name them, let them speak, let them "
    "act, put them in the scene if the story takes it there — but you MUST NOT state how any of "
    "them LOOKS or how old they are: not hair, eyes, skin, build, height, age, scars or clothing. "
    "You do not have that record in front of you, and whatever you seem to remember about their "
    "face is your own earlier guess, not this world's record — writing it again is how a guess "
    "becomes permanent canon. Describe what the scene can see them DO instead. A character the "
    "reader is told nothing about is correct; a character given the wrong hair is not."
)

def uncarded_cast_directive(briefing: dict, db: Path, cap: int = 12) -> str:
    """The wall above, built for THIS turn — or "" when every built character already has a card.

    Reads the same digest the Auditor has been given since the cast lane existed (known_cast_digest,
    id(name|role) rows) — which until now the Narrator had never once been shown, though it is the
    Narrator that writes the faces. Excluding whoever IS carded is what keeps the two appearance
    directives from ever naming the same person, one saying "match the record" and the other "state
    nothing": a name appears on exactly one of the two lists, every turn."""
    profs = (briefing or {}).get("npc_profiles") or []
    carded = {str(p.get("npc_id")) for p in profs if isinstance(p, dict) and p.get("npc_id")}
    rows = H.known_cast_digest(H._load_npcs(db), exclude_ids=carded, cap=cap)
    return UNCARDED_CAST_DIRECTIVE.format(names=rows) if rows else ""

STORY_DATE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the calendar axis] WALL: this campaign has no calendar "
    "of its own yet. If this world's era implies a concrete one — any real, historical or "
    "dated-future setting (Victorian London, 1905 Siam, the 25th century) — or the fiction has "
    "NAMED a specific date, you MUST put a specific ISO date (YYYY-MM-DD) inside that era in "
    "explicit_date THIS TURN, inferring a concrete day and month even if none was stated. Judge the "
    "era from the canon and the scene, never from a default. If this world's people keep NO "
    "calendar a reader would recognise — an invented realm with no reckoning of its own, a nameless "
    "future — leave explicit_date \"\" and say nothing: an unset world honestly reports no date, and "
    "a date invented for such a world becomes permanent canon the moment it lands."
)

def story_date_directive(index: dict = None, cfg: dict = None) -> str:
    """The per-turn calendar directive — sent ONLY while the campaign still has no real calendar.

    📊 A/B on the real pipe, fresh Victorian-London campaign each run, DeepSeek, nothing configured
    by hand: WITHOUT this directive the world got dated in 1 of 4 runs; WITH it, 5 of 5. The core
    rule alone is a coin toss, which is the same finding the other six directives produced.

    💥 The core already carries this rule ([GAME_TIME] in Core/70_events_time.txt, which names
    explicit_date six times and orders the model to "keep setting it on the first in-play turns").
    It is ignored. Measured live on a fresh Victorian-London campaign, 1888 stated plainly in its
    own canon: explicit_date came back "" on all three turns — including the turn where the player
    asked outright what the date was and the NARRATOR answered "14 กันยายน 1888" in the prose. The
    rule sits inside a 35,707-character core. That is the [TURN_DIRECTIVE] scar for the SEVENTH
    time, and it is why removing the engine's gate alone changed nothing end to end.

    ⛔ Gated on `date_source` being empty, not sent every turn: a directive that cannot apply is not
    free (EVENT_PASSED + EVENT_DUE landing together is what killed both, plotclock 08-15). Once any
    date lands, this stops for the life of the campaign — so it costs a handful of turns once, and
    the [GAME_TIME] rule in the core goes on governing every correction afterwards.

    ⛔ NO on/off switch, per เจ้านาย's standing rule (33 already, ของใหม่เปิดตายตัว). The two
    sibling directives above each carry one; this deliberately does not, and the structural wall
    that replaces it is the gate on the line below — the directive cannot keep running, because the
    very thing it asks for is what silences it. `cfg` is accepted and unread so the three read
    alike at the call site and a future rule here has it to hand."""
    if date_source(index or {}):
        return ""                                  # already dated — the core's rule owns it now
    return STORY_DATE_DIRECTIVE

def knowledge_review_directive(state: dict, cfg: dict = None) -> str:
    """The per-turn knowledge-retirement directive — and only on turns where it could possibly apply.

    💥 The core already carries this rule (Core/61_pc_knowledge.txt) and the model ignored it: replayed
    against the real turn where Spider-Girl wakes, with "she is unconscious" sitting in PC_known_facts,
    the Auditor used the channel 0 times out of 3. The rule sits 70% of the way into a 52,500-character
    core. That is the [TURN_DIRECTIVE] scar for the SIXTH time — a rule written only in the core does
    not reach the model's hands.

    ⛔ Gated on there being facts at all, rather than sent every turn like the countdown one. A
    directive that cannot apply is not free: `EVENT_PASSED_DIRECTIVE` and `EVENT_DUE_DIRECTIVE`
    landing together is what killed both (plotclock, 08-15), and this shares their slot.
    ⚠️ Not the `or` idiom — an explicit `false` must switch it off (the `recall_auditor_chars` scar)."""
    if not [f for f in ((state or {}).get("mental", {}) or {}).get("known_facts") or [] if H.fact_text(f)]:
        return ""
    v = (cfg or {}).get("knowledge_review_directive", True)
    return KNOWLEDGE_REVIEW_DIRECTIVE if v is None or bool(v) else ""

def event_intake_directive(cfg: dict = None) -> str:
    """The per-turn countdown directive, or "" when switched off.

    ⚠️ Not the `or` idiom — `event_intake_directive: false` must switch it OFF, and `0`/`false` are
    falsey, which is how `recall_auditor_chars` silently kept running at full budget (07-30)."""
    if cfg is None:
        return EVENT_INTAKE_DIRECTIVE
    v = cfg.get("event_intake_directive", True)
    return EVENT_INTAKE_DIRECTIVE if v is None or bool(v) else ""

def _auditor_user_fields(player_input, most, laws, world_ctx, history, flags,
                         due_events, active_events, *, stable: bool,
                         turn_directive: str = "") -> dict:
    """The Auditor's user-message fields. Same CONTENT either way — only the KEY ORDER differs.

    stable=True (B4, DeepSeek prefix-cache path): the large mostly-stable blocks (world/canon, laws,
    history) go FIRST and the per-turn volatile bits (state snapshot, player_input) go LAST, so the
    provider bills a cheap cached prefix from token 0. Measured on deepseek-v4-flash: the auditor
    prompt went from 22% cache-hit to 99% (~97% cheaper input). stable=False = the original order,
    byte-identical to before this change (default).

    `turn_directive` goes LAST in BOTH orderings — that is the position the live A/B actually
    measured, and it is also free of the cache: a CONSTANT string appended after the volatile tail
    changes no prefix, because the prefix already ended before player_input. Omitted entirely when
    empty, so a campaign with the directive off sends byte-identical fields to before."""
    d = {"world_context": world_ctx, "active_laws": laws, "recent_history": history,
         "flags_json": flags, "due_events": due_events, "active_events": active_events,
         "most_current": most, "player_input": player_input} if stable else \
        {"player_input": player_input, "most_current": most,
         "active_laws": laws, "world_context": world_ctx,
         "recent_history": history, "flags_json": flags,
         "due_events": due_events, "active_events": active_events}
    if turn_directive:
        d["turn_directive"] = turn_directive
    return d
