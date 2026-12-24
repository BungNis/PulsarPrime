"""Point of view, prose cleaning, the narrate call

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import hashlib
import json
import os
import re
import time
from web.engine.clock import age_now
from web.engine.clock import date_source
from web.engine.clock import days_to_birthday
from web.engine.clock import world_calendar
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ─── Narrator Stream ─────────────────────────────────────────────────────────

# ─── POV guard (part E): kill 2nd-person 'คุณ' momentum at its source ─────────
# The Narrator copies the style of the prior turns fed back to it. Once a campaign's
# history narrates the PC in 2nd person ("คุณ"), late prompt rules can't overcome that
# in-context momentum. So we neutralize 'คุณ' -> the PC's name in the COPY of the history
# sent to the model (never in stored logs or the player's view). Proven in live A/B:
# raw history ≈9 leaks/turn -> neutralized history = 0.
_POV_QUOTE = re.compile(r'[“"][^”"]*[”"]')
_POV_HONORIFIC = ("ชาย", "นาย", "นาง", "ยาย", "หนู", "หมอ", "พ่อ", "แม่",
                  "ครู", "น้า", "ป้า", "ลุง", "อา", "ท่าน", "พี่", "น้อง")

def pov_short_name(mental: dict) -> str:
    """The short third-person referent the narration should use for the PC.
    Prefers a nickname ('ชื่อเล่น X' in the profile description); else the full name
    (supports both the old top-level `name` and the newer `profile.name` schema)."""
    if not isinstance(mental, dict):
        return ""
    full = (mental.get("name") or (mental.get("profile") or {}).get("name") or "").strip()
    desc = ((mental.get("profile") or {}).get("description") or "")
    m = re.search(r"ชื่อเล่น\s*[:：]?\s*(\S+)", desc)
    if m:
        return m.group(1).strip(" .,:：—-\"'")
    return full

# ─── Age: one reader, three render sites (2026-08-22-agelane) ────────────────────────────────────
# Every place that tells anyone how old a character is comes through here, so the answer cannot
# disagree with itself. The engine holds the LABEL an author gave (a birthday, or an age on day one)
# and works out today's number from the clock at read time; nothing writes the current age back.
#
# Two shapes arrive from the two sides of the app and both are read, never rewritten:
#   NPC — core.identity.birth {year,month,day}  and  core.identity.age  (the age when it was written,
#         i.e. an age_at_start; 42 of the 55 live characters already had one, mostly plain integers
#         but some deliberately vague — "50s", "30s ต้นๆ (ไม่ยืนยัน)")
#   PC  — profile.birth / profile.age_at_start
# A vague age is passed through verbatim and never advanced. It is what the author chose to say, and
# turning "50s" into 51 would be the engine inventing a fact it was pointedly not given.

def strip_bio_age(bio: str, age) -> str:
    """Remove ONLY the age from a stored bio's identity head. Everything else is left byte-identical.

    The obvious move is to recompose the bio from `core` — apply_char_build writes exactly that, so
    the stored string looks like a cache of a derived value, and this project's own rule is that such
    a value is derived on read rather than kept. Measured against the live saves, that rule does not
    hold here: 18 of 60 stored bios differ from what their core recomposes to by MORE than the age.
    `Space science fiction-EN` is the clear case — its bios were rewritten by the campaign-translation
    lane while `core` kept the older wording, so the file says "Dr. Elara Wainwright … direct research
    background" and core recomposes to "Elara Wainwright … Direct research line". Recomposing would
    silently throw that translation away, and the honorific with it. So the surgery is exactly as wide
    as the change: one comma-separated field, in the parenthesised head of the first line, whose text
    is the age. Nothing matches → nothing happens."""
    bio = str(bio or "")
    a = str(age if age is not None else "").strip()
    if not bio or not a:
        return bio
    head, sep, rest = bio.partition("\n")
    i = head.rfind("(")                                   # the LAST group: a name may hold its own
    if i < 0 or not head.rstrip().endswith(")"):
        return bio
    inner = head.rstrip()[i + 1:-1]
    parts = [x for x in inner.split(", ")]
    for n, x in enumerate(parts):
        if x.strip() == a:                                # one field, exactly the age
            del parts[n]
            break
    else:
        return bio
    new_head = head[:i] + ("(" + ", ".join(parts) + ")" if parts else "").rstrip()
    return (new_head.rstrip() + sep + rest) if parts else (head[:i].rstrip() + sep + rest)

def _age_cal(db: Path):
    """This campaign's own calendar object, or None when it keeps the ordinary one."""
    return world_calendar(H.load_json(db / "World" / "01_Geography.json"))

def age_display(record: dict, index: dict, cal=None, dated: bool = True) -> str:
    """What to PRINT for this character's age right now — "" when it cannot be known.

    `record` is whatever dict holds the labels (an NPC identity block, or the PC profile). Returns a
    string because the honest answer is sometimes prose: an author who wrote "50s" gets "50s" back."""
    if not isinstance(record, dict):
        return ""
    raw = record.get("age_at_start")
    if raw in (None, ""):
        raw = record.get("age")                       # the NPC field that has always held this
    n = age_now(index, cal, record.get("birth"), raw, dated=dated,
                stated_day=record.get("age_day") or 0)   # 0 = a save from before the stamp existed,
                                                         # which is also what those saves meant
    if n is not None:
        return str(n)
    txt = str(raw or "").strip()                      # vague but authored — print it as given
    return txt

def birthday_row(record: dict, index: dict, cal=None) -> dict:
    """{"date": "14/03/1892", "in_days": 67} for the sheet — {} when no birthday was ever given.

    Data, not a sentence: the wording ("อีก 67 วัน" / "in 67 days" / "today") belongs to the UI's
    i18n table like every other label on that panel, and a phrase composed here would be one more
    place a Thai string can leak into an English campaign — the exact trap _compose_bio's labels
    were rewritten to escape. Read on demand, never sent to a model: it is the author's receipt
    that the date they typed landed somewhere the engine keeps."""
    if not isinstance(record, dict):
        return {}
    b = record.get("birth")
    if not isinstance(b, dict) or not b.get("year"):
        return {}
    mo, dy = b.get("month"), b.get("day")
    try:
        date = (f"{int(dy):02d}/{int(mo):02d}/{int(b['year'])}" if mo and dy
                else (f"{int(mo):02d}/{int(b['year'])}" if mo else str(int(b["year"]))))
    except (TypeError, ValueError):
        return {}
    row = {"date": date}
    n = days_to_birthday(b, index, cal) if (mo and dy) else None
    if n is not None:
        row["in_days"] = n
    return row

def age_display_for(db: Path, record: dict, index: dict = None, cfg: dict = None) -> str:
    """age_display with this campaign's calendar and dating status looked up for you."""
    index = index if index is not None else H.load_index(db)
    # effective_cfg, not load_cfg: `ingame_date` is one of the per-campaign overrides, and the global
    # value answers for the wrong campaign the moment two saves disagree about keeping a calendar.
    cfg   = cfg if cfg is not None else H.effective_cfg(H.load_cfg(), db)
    return age_display(record, index, _age_cal(db),
                       dated=bool(date_source(index) or (cfg or {}).get("ingame_date")))

def format_pc_profile(db: Path, budget: int = 1500, *, mature: bool = False) -> str:
    """Authoritative PC identity block for the Narrator: name + the author's own
    free-text description (appearance, build, dress, nature) from PC/02_Mental.profile.
    Until now this lived at ONE read site (call_showrunner) that only runs for
    Showrunner-driven fanfic/OC campaigns, so a plain campaign's Narrator had no
    anchor for the PC's looks and hallucinated them (silver hair/blue eyes for a
    red-haired/red-eyed PC in a mirror scene). Fed as a stable system block, so it
    also sits in the cacheable prefix. Head-slice to budget: appearance leads the
    author's profile, so the front is what matters most when a profile runs long."""
    prof = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
    name = str(prof.get("name") or "").strip()
    desc = str(prof.get("description") or "").strip()
    # ONE renderer for both roles (2026-08-28-p1cardcore). The PC and the cast used to be composed by
    # two unrelated functions, so every field added to a character had to be added twice, forever —
    # and the two were not even the same KIND of thing: the cast has a structured `core`, the PC had
    # a single paragraph of the author's prose and nothing else. A PC that has since been given a
    # core renders through _compose_bio exactly like a cast member; one that has not keeps composing
    # byte-for-byte what it always did, which is every PC on disk today (26 of them).
    core = prof.get("core") if isinstance(prof.get("core"), dict) else {}
    # `description` is NEVER deleted — it is the author's own words and the way back if the
    # structured core turns out worse (age_lane came within one command of destroying 18 translated
    # cards by trusting a migration over the text it replaced). It is simply not RE-SENT once the
    # core carries it: whoever fills the core folds the paragraph into core.notes, and paying for
    # the same sentences in two places on every turn is how a prompt gets expensive quietly.
    body_core = H._compose_bio(core, mature=mature) if core else ""
    if body_core and str(core.get("notes") or "").strip():
        desc = ""
    if not name and not desc and not body_core:
        return ""
    if budget and len(desc) > budget:
        desc = desc[:budget].rstrip() + " …"
    L = H._label_row(name + "\n" + desc)                   # label follows the profile's own language
    # The age goes in as its own line rather than being left to the description, because the
    # description is the author's prose from the day they wrote it: "อายุ 13 ปี" stays 13 forever
    # while the story walks on. Sent last of the header lines so it sits next to the prose it
    # corrects, and only when the campaign holds a birthday or a starting age to derive it from.
    age = age_display_for(db, prof)
    body = (((f"{L['name']}: " + name + "\n") if name else "")
            + ((f"{L['age']}: " + age + "\n") if age else "")
            + ((body_core + "\n") if body_core else "") + desc)
    return ("[PLAYER CHARACTER — the PC's canonical identity & appearance, authoritative; "
            "honor it in every description of the PC (especially mirror/reflection or "
            "'what they look like' moments); reference only — do not recite it as exposition]\n"
            + body.strip())

def neutralize_pov_prose(text: str, name: str) -> str:
    """Replace a bare 2nd-person 'คุณ' (addressing the PC) with `name`, ONLY in narration
    prose — never inside dialogue quotes, never 'ขอบคุณ', never an honorific 'คุณ'+title."""
    if not text or not name or "คุณ" not in text:
        return text or ""
    parts, idx = [], 0
    for mm in _POV_QUOTE.finditer(text):
        parts.append((text[idx:mm.start()], True))            # prose gap → editable
        parts.append((text[mm.start():mm.end()], False))      # quoted span → keep
        idx = mm.end()
    parts.append((text[idx:], True))
    out = []
    for seg, editable in parts:
        if not editable or "คุณ" not in seg:
            out.append(seg); continue
        def _sub(m, _seg=seg):
            i = m.start()
            if _seg[max(0, i - 3):i] == "ขอบ":                # ขอบคุณ
                return "คุณ"
            if _seg[i + 3:i + 8].startswith(_POV_HONORIFIC):  # คุณ+title (names an NPC)
                return "คุณ"
            return name
        out.append(re.sub("คุณ", _sub, seg))
    return "".join(out)

def neutralize_pov_history(messages: list, name: str) -> list:
    """Copy of the history with assistant (narration) turns POV-neutralized."""
    if not name:
        return messages
    return [({**m, "content": neutralize_pov_prose(m.get("content", ""), name)}
             if m.get("role") == "assistant" else m)
            for m in (messages or [])]


# ─── Closing-poll guard: kill the "end every turn by asking the player what to do" momentum ────
# Same lesson as the POV guard above: once a campaign's recent turns habitually END by polling the
# player for their next move ("อยากแวะไหม","จะเอายังไง","เริ่มจากตรงไหนก่อน"), the Narrator imitates that
# rhythm no matter what the system prompt says — live A/B showed the [6] rewrite (positive OR
# prohibitive) leaves the rate unchanged at ~50% because the momentum lives in the history, not the
# rules. So we strip the trailing next-move POLL from the COPY of the narration history sent to the
# model (never from stored logs or the player's view). The modeled rhythm becomes "turns end on the
# world moving," which the [6] guidance can then reinforce. A genuine in-character question about a
# fact (a greeting/challenge — "เพิ่งมาถึงเหรอ?","นายเป็นใคร?") is LEFT ALONE: only a decision-poll
# (a question + a choose/go/do/stop-by marker) is removed.
_POLL_MARK = re.compile(
    r'(ไหม|มั้ย|ไหน|หรือจะ|หรือว่าจะ|ยังไง|ว่าไง|เอาไง|ทำอะไร|จะเอา|อยากจะ|อยากได้|อยากไป|'
    r'จะไป|จะเริ่ม|จะแวะ|จะเข้า|เริ่มจาก|what (do|will|would) you|which way|where to|shall we)',
    re.IGNORECASE)

def _is_nextmove_poll(line: str) -> bool:
    """True when a line's effect is to poll the player for their NEXT MOVE — a question plus a
    choose/go/do/stop-by marker, sitting at the close. A question about a fact (เหรอ/หรือเปล่า, no
    move-marker) is not a poll and returns False, so in-character dialogue survives."""
    s = line.strip()
    if not s or ("?" not in s and "？" not in s):
        return False
    if not _POLL_MARK.search(s):
        return False
    tail = s.rstrip(' 　.”"\'’—-）)')
    if tail.endswith("?") or tail.endswith("？"):   # the line lands ON the question
        return True
    return len(s) <= 80                             # short line that is basically the poll + a tag

def neutralize_closing_poll_prose(text: str) -> str:
    """Remove a trailing next-move poll from ONE narration turn (copy sent to the model only).
    Peels up to two trailing poll lines so the turn now ends on its last action/sensory/NPC beat."""
    if not text or ("?" not in text and "？" not in text):
        return text or ""
    lines = text.rstrip().split("\n")
    while lines and not lines[-1].strip():
        lines.pop()
    changed = False
    for _ in range(2):                    # a poll is usually the final short line; allow two
        if not lines:
            break
        if _is_nextmove_poll(lines[-1]):
            lines.pop(); changed = True
            while lines and not lines[-1].strip():
                lines.pop()
        else:
            break
    out = "\n".join(lines).rstrip()
    return out if (changed and out) else text   # never blank a whole turn

def neutralize_closing_poll_history(messages: list) -> list:
    """Copy of the history with the trailing poll stripped from each assistant (narration) turn."""
    return [({**m, "content": neutralize_closing_poll_prose(m.get("content", ""))}
             if m.get("role") == "assistant" else m)
            for m in (messages or [])]


# ─── Dialogue-poll guard: the closing-poll guard above killed "end the turn by asking" — but
# measured live (2026-07-23) the polling MIGRATED into mid-turn NPC dialogue, where that guard
# never looks: ไซไฟอวกาศ (old campaign) had 67% of its polls in the last 2 lines; ไซไฟอวกาศ3 (newest)
# has 0% at the close yet 44% of turns still poll — now spoken mid-scene ("คุณจะให้ผมไปไล่เขากลับ
# ไหมครับ","หรือว่าผมจะช่วยคุณถอดให้เลยดีไหม","มีอะไรให้ช่วยอีกไหมครับ"). Same momentum mechanism,
# same cure: strip the decision-poll SENTENCES from quoted dialogue in the COPY of the history/recall
# sent to the model (stored logs & player view untouched). Only a sentence polling the player's next
# move / opinion / permission-to-act is removed; a factual in-character question ("นายเป็นใคร?",
# "มันเจ็บไหม?","จำได้ไหม?","คุณโอเคไหมครับ?") carries no such marker and survives, so dialogue stays
# alive. Granularity is the ?-terminated segment (Thai has no sentence periods), so a statement
# sharing a segment with a poll goes with it — acceptable for a model-facing copy.
_DLG_POLL_MARK = re.compile(
    r'(เอายังไง|เอาไง|ว่าไงต่อ|ยังไงต่อ|ไงต่อดี|ทำอะไรต่อ|ทำยังไงต่อ|เริ่มจาก(ตรง)?ไหน|ไปทางไหน|ไปไหนต่อ|ไปไหนก่อน|'
    r'คิดว่า(ยัง)?ไง|คิดยังไง|คิดเห็นว่า(ยัง)?ไง|แผนคืออะไร|มีแผน(ว่า)?(ยัง)?ไง|'
    r'อยากให้(ผม|ฉัน|เรา|หนู)|จะให้(ผม|ฉัน|เรา|หนู)|ให้(ผม|ฉัน)[^\s"”]{0,18}(ไหม|มั้ย)|มีอะไรให้(ช่วย|ทำ)|'
    r'หรือว่า(คุณ|นาย|เธอ|ท่าน|จะ|อยาก)|หรือจะ|ดีไหม|ดีมั้ย|เอาไหม|เอามั้ย|'
    r'อยาก(ไป|ได้|ทำ|ลอง)[^\s"”]{0,25}(ไหม|มั้ย)|ต้องการ(อะไร|ให้)|'
    r'(want|would you like) me to|what (do|will|would|should) (you|we)|shall (we|i)|which way|where to)',
    re.IGNORECASE)

def strip_dialogue_polls(text: str) -> str:
    """Remove decision-poll sentences from quoted dialogue — copy sent to the model only.
    A quote that was ONLY the poll disappears; mixed dialogue keeps its non-poll segments.
    Handles both "..." and “...” quote styles (live logs use the typographic pair).
    Never blanks a whole turn: if stripping empties the text, the original is returned."""
    if not text or ("?" not in text and "？" not in text):
        return text or ""
    def _clean(m):
        q, inner, qq = m.group(1), m.group(2), m.group(3)
        if "?" not in inner and "？" not in inner:
            return m.group(0)
        parts = re.split(r'(?<=[?？!])', inner)
        kept = [p for p in parts
                if not (("?" in p or "？" in p) and _DLG_POLL_MARK.search(p))]
        out = "".join(kept).strip("  ")
        if not re.sub(r'[\s.…]+', '', out):        # nothing left but dots/space → drop the quote
            return ""
        return q + out + qq
    cleaned = re.sub(r'([“"])([^”"\n]{1,600})([”"])', _clean, text)
    cleaned = re.sub(r'[ \t]+\n', '\n', cleaned)   # tidy lines whose quote vanished
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned).rstrip()
    return cleaned if cleaned.strip() else text

def strip_dialogue_polls_history(messages: list) -> list:
    """Copy of the history with mid-turn dialogue polls stripped from assistant turns."""
    return [({**m, "content": strip_dialogue_polls(m.get("content", ""))}
             if m.get("role") == "assistant" else m)
            for m in (messages or [])]


# ─── Dash-chain guard: the Narrator's prose stops being sentences and becomes a skeleton ───────
# Third instance of the same lesson as the POV and closing-poll guards above, and the worst of the
# three. Measured on `Zombie Apocalypse`, T0-24 → T175-197 (2026-08-06):
#     em dashes per 1,000 ch          5.84 → 21.38
#     paragraphs that are dash chains    2% → 69%
#     fragments per paragraph           1.9 → 5.7   (worst paragraph: 22)
#     longest VERBATIM block lifted from the previous 20 turns   16 ch → 137 ch (worst 348)
#     turns lifting >= 40 ch wholesale                            2/24 → 23/23
# The complaint reads as "it keeps writing the same lines", and three rounds were spent attacking
# it as VOCABULARY (narrate_frequency_penalty · the [WORN_PHRASING] ban list · the ROOM rewording)
# — all measured as no help. They could not have helped: a ban list of PHRASES cannot see a 234-ch
# paragraph being copied whole, which is what T196 and T197 did. The dash is what makes that
# possible. Once a paragraph is a chain of noun phrases with no finite sentence in it, any fragment
# can be pasted next to any other, so the model reuses whole runs instead of composing.
#
# Two sources fed it, and BOTH are fixed together — the rules that taught the habit are in
# Prompts/Narrator/Core/50_roleplay_rules.txt ([2] and [8], corrected in the same round), and this
# is the other half: the history the model imitates. Removing the instruction alone would leave
# ~30 turns of worked examples still demonstrating it, which is the 1:211 ratio that beat the
# ban list.
#
# Threshold chosen from the data, not taste. Paragraphs with >= DASH_CHAIN_AT dashes are the
# disease; one or two are ordinary writing (an aside, the parenthetical [8] used to mandate).
#     >= 2 dashes: catches 99% of the diseased dashes but also 71% of healthy T0-49 prose — too broad
#     >= 3 dashes: catches 92% of the diseased dashes and only 7% of healthy T0-49 prose  ← chosen
# Quoted spans are never touched (a dash inside dialogue is an interruption, not a chain), exactly
# as the POV guard leaves quotes alone.
DASH_CHAIN_AT = 3
_DASH = "—–"
_DASH_RE = re.compile(f"[{_DASH}]")

def normalize_dash_prose(text: str) -> str:
    """Break dash CHAINS back into ordinary clauses in narration prose — copy only.

    A Thai sentence boundary is a space, so a chain becomes ordinary prose simply by replacing the
    connective. Nothing is deleted and no wording changes: the model stops being shown a skeleton
    it can refill, and still reads every word that was written."""
    if not text or not _DASH_RE.search(text):
        return text or ""
    out_paras = []
    for para in text.split("\n"):
        # Count only the dashes OUTSIDE quotes — a line of dialogue full of interruptions is not
        # a chain, and must not be pulled apart by the count of somebody else's stammer.
        bare = _POV_QUOTE.sub("", para)
        if len(_DASH_RE.findall(bare)) < DASH_CHAIN_AT:
            out_paras.append(para)
            continue
        parts, idx = [], 0
        for mm in _POV_QUOTE.finditer(para):
            parts.append((para[idx:mm.start()], True))
            parts.append((para[mm.start():mm.end()], False))
            idx = mm.end()
        parts.append((para[idx:], True))
        rebuilt = "".join(_DASH_RE.sub(" ", seg) if editable else seg for seg, editable in parts)
        rebuilt = re.sub(r"[ \t]{2,}", " ", rebuilt).strip()
        out_paras.append(rebuilt if rebuilt else para)
    return "\n".join(out_paras)

def normalize_dash_history(messages: list) -> list:
    """Copy of the history with dash chains normalized in assistant (narration) turns.

    Assistant turns only: the player's own input is theirs, and rewriting it would misreport what
    they typed back to the model."""
    return [({**m, "content": normalize_dash_prose(m.get("content", ""))}
             if m.get("role") == "assistant" else m)
            for m in (messages or [])]

# ── The repeat guard (2026-08-08, peakloop) ──────────────────────────────────────────────────
# The OTHER half of "it keeps writing the same thing". dash_guard broke the punctuation skeleton
# and the dashes went to zero — while verbatim repetition did not move at all (29.5% → 31.6%),
# because the two are different diseases: one is a SHAPE the model refills, the other is a whole
# clause carried forward intact. Measured on Zombie Apocalypse T211-244 (tests/repeat_shape.py):
# 76.5% of turns closed on material already used to close one of the previous three, and one
# 57-character closing clause appears in THIRTEEN separate turns.
#
# Deleting the closer would cost the story real events, so this de-duplicates instead: walking
# newest to oldest, a closing paragraph is dropped from the copy ONLY where a NEWER turn already
# carries the same material. Nothing unique is ever removed — what goes is the second and third
# printing of the same paragraph, which is precisely the drumbeat that teaches the pattern. A
# pattern needs at least two instances to be a pattern; after this pass the model sees one.
REPEAT_CLOSE_MIN = 30    # shared run of characters that counts as "the same closing material".
                         # Same order as dash_guard's threshold and chosen the same way: at 30 the
                         # Thai prose in T0-49 collides with itself on 0 turns, so nothing healthy
                         # is touched, while the T211-244 drumbeat is caught on 26 of 34.
# How much of a closing paragraph has to be reprint before the paragraph goes. A share, never a
# yes/no: the first draft dropped a whole paragraph on ONE 30-character match and quietly deleted
# ten paragraphs that were mostly original — the claim "nothing unique is ever removed" was simply
# false, and the check written to prove it is what caught it. Swept on the real save:
#     0.25 → 16 closers cut, 5 of them carried unique prose
#     0.40 → 11 cut, 3 unique
#     0.50 → 10 cut, ZERO unique lost, closing repeats 76.5% → 55.9%   ← chosen
#     0.70 →  3 cut, and the drumbeat is back
# 0.50 is the most this can take while the promise above stays literally true. The rest of the
# repetition is the Narrator's to stop writing, which is what [CLOSE_FRESH] is for — this pass only
# removes the EXAMPLE it was copying from.
REPEAT_CLOSE_RATIO = 0.50

def _closer_span(text: str):
    """(start, end) of the last paragraph carrying prose, or None. Paragraph = the unit the model
    actually copies; a sentence is too small (it lifts whole beats) and a turn too large."""
    if not text:
        return None
    end = len(text.rstrip())
    if not end:
        return None
    cut = max(text.rfind("\n\n", 0, end), text.rfind("\n", 0, end))
    if cut < 0:
        return None                        # single paragraph: never strip a turn down to nothing
    start = cut + 1
    while start < end and text[start] in "\n \t":
        start += 1
    return (start, end) if end - start >= REPEAT_CLOSE_MIN else None

def _repeat_key(s: str) -> str:
    """Compare CONTENT, not layout — otherwise the guards that run before this one (dash, POV)
    would make a lifted paragraph look freshly written to the very pass meant to catch it."""
    return re.sub(r"[\s—–\-*_\"'“”‘’]+", "", s or "")

def dedupe_repeated_closers(messages: list) -> list:
    """Copy of the history with a closing paragraph removed wherever a NEWER turn repeats it.

    Assistant turns only, for the same reason dash_guard skips the player's own words: rewriting
    the player's input would misreport what they typed back to the model."""
    out  = list(messages or [])
    pool = set()                                   # blocks already carried by a NEWER closer
    for i in range(len(out) - 1, -1, -1):
        m = out[i]
        if m.get("role") != "assistant":
            continue
        body = m.get("content") or ""
        span = _closer_span(body)
        if not span:
            continue
        start, end = span
        key = _repeat_key(body[start:end])
        if len(key) < REPEAT_CLOSE_MIN:
            continue
        here = {key[j:j + REPEAT_CLOSE_MIN] for j in range(len(key) - REPEAT_CLOSE_MIN + 1)}
        if here and len(pool & here) / len(here) >= REPEAT_CLOSE_RATIO:
            trimmed = body[:start].rstrip()
            if _repeat_key(trimmed):               # never empty a turn: an empty assistant message
                out[i] = {**m, "content": trimmed} # reads as a turn that produced nothing at all
        pool |= here
    return out

NARRATION_MODES = ("continue", "reframe")

def narration_mode_directive(mode: str) -> str:
    """The governing 'axis' sent to the Narrator for the active narration mode (cfg['narration_mode']).
    Two independent axes the player swaps between via the composer toggle:
      • continue — the player's input is an already-happened FRAME; advance FORWARD from its end-point,
                   never re-narrate the beats the player wrote (fixes the mirror/echo behavior).
      • reframe  — the player's input is a frame to RENDER richly; expand within it, never advance past it.
    Returned as a [NARRATION_MODE:*] system directive; empty string = no axis (pre-game / OOC)."""
    if mode == "reframe":
        return ("[NARRATION_MODE:REFRAME] This directive GOVERNS this turn under the core's [NARRATION_MODE] rule "
                "and is AUTHORITATIVE over the advance-vs-hold axis. For THIS turn the conflicting advance-rules are "
                "SUSPENDED: [INPUT_MODE] auto-advance is OFF — do NOT classify this input as an ACTION to enact and "
                "let the world react; [PRIORITY]'s enact-and-react is OFF — there is NO world or NPC reaction to "
                "stage; the world/NPC-initiative of [6][7] is OFF — no NPC acts on its own goal and no new beat "
                "enters. You are in RENDER-ONLY mode (the WALLs [1] PC-agency and [11] POV still bind). "
                "The player's CURRENT input is the COMPLETE FRAME for this moment — a "
                "fixed list of beats the player wants painted. Render ONLY those exact beats, in the player's "
                "order, into full immersive prose: enrich them with sensory texture, spatial detail, light, "
                "sound, smell, temperature, and mood, and you MAY give concrete words or appearance to a thing "
                "the player named only generically (e.g. flesh out the actual text of a 'welcome message' the "
                "player referenced). That descriptive enrichment is the ONLY latitude you have. HARD LIMITS: "
                "(1) Add NO new ACTION, movement, step, gesture, reach, breath, decision, or thought BY THE PC "
                "that the player did not write — the PC does EXACTLY and ONLY what the frame states, nothing "
                "between the beats and nothing after them; never insert a connective PC action to bridge two "
                "beats. (2) Add NO new event, NPC move, discovery, or sound-with-a-cause, and no beat beyond the "
                "player's list. (3) Do NOT advance past the player's FINAL beat — the scene ENDS there, mid-image "
                "if need be, and NO story time passes beyond it. You are deepening the SAME frozen moment, not "
                "continuing it: raise only descriptive richness, never the story clock. If the frame restates "
                "earlier prose, render it again as asked. When unsure whether something sits inside the frame, "
                "leave it OUT.")
    # default "continue"
    return ("[NARRATION_MODE:CONTINUE] This directive GOVERNS this turn under the core's [NARRATION_MODE] rule and "
            "is AUTHORITATIVE over the advance-vs-hold axis: it resolves the axis toward ADVANCE — [INPUT_MODE], "
            "[PRIORITY], and [6][7] all apply normally and the story clock moves FORWARD. "
            "The player's CURRENT input may be a long passage of scene/cutscene "
            "narration in which the player has ALREADY authored several beats (the world, a cutscene, the PC's "
            "own moment). Treat everything the player wrote as an already-ESTABLISHED frame that has HAPPENED and "
            "been shown — it is your springboard, NOT your subject to retell. Do NOT re-narrate, restate, "
            "paraphrase, or re-render the beats the player already described (do not replay the same "
            "tunnel/planet/logo/door/etc.). Begin AT THE END-POINT of the player's text and move the story "
            "FORWARD: the very next beat — how the world and NPCs react to where things now stand, the "
            "consequence, what happens next. You may anchor with ONE brief touch on the final image for "
            "continuity, but the BULK of the turn must be new forward motion the player has not yet seen. This "
            "overrides the 'open by restating/reflecting the player's action' guidance whenever the input is "
            "itself narration: advance from it, never echo it.")

NARRATE_FREQ_PENALTY_DEFAULT = 0.0
# Was 0.4 from 2026-08-02 to 2026-08-03, chosen by an A/B that did not survive real play, and now
# zeroed again — 0 means the field is not sent at all, i.e. the exact pre-2026-08-02 payload.
#
# What retired it. The 0.4 was picked from 8 replays of ONE saved turn (2.6 → 0.8 worn phrases per
# reply, 2.4σ). Two independent measurements on real saves then said the effect was not there:
#   · เจ้านาย's own play T111-163 — 0.80 worn phrases/turn BEFORE it shipped, 1.10 at T131-150 after.
#     The 0.20 at T111-130 that looked like a win is the signature of a CHANGED voice, not a cured
#     one: the metric compares each turn against the 20 before it, which were still the old phrasing.
#     Once the window refilled with the new phrasing it locked in tighter than before.
#   · A direct probe of the mechanism — a history whose every turn ends on the same sentence is
#     continued with that sentence 4 times in 5 at penalty 0 AND 4 times in 5 at 2.0, the API's
#     maximum. The lever counts tokens inside the completion it is writing and never reads the
#     prompt, so it is structurally unable to touch repetition ACROSS turns, which is the symptom.
# What it cost meanwhile: replies grew 938 → 1,240 ch (+32%) and narrate slowed 7.7 → 8.9 s.
# It was left on after the verdict only to hold one variable still while the worn-ban round was
# being measured; that round closed on 2026-08-03, so the reason expired with it.
# ⛔ Do not retune this dial against cross-turn repetition again — the probe above rules it out by
# construction, not by effect size.

# ── Worn-phrase ban list (2026-08-02) ────────────────────────────────────────────────────────
# What frequency_penalty could not reach. Probed directly against the model on 2026-08-02: a history
# whose every turn ends on the same sentence is continued with that sentence 4 times in 5 at
# frequency_penalty 0 — and 4 times in 5 at 2.0, the API's maximum. The lever counts tokens inside
# the completion it is writing and never looks at the prompt, so it can suppress repetition WITHIN a
# reply and is structurally unable to touch repetition ACROSS turns, which is the symptom.
#
# Across turns the only thing the model can see is the prompt, so the groove has to go in as data.
# The engine already has everything needed: the phrases it keeps reusing are sitting in the history
# it is about to send. Computing them is pure CPU — no extra model call.
WORN_SEED_CHARS   = 30    # detection window. Long enough that ordinary Thai constructions and names
                          # do not qualify — the failure being treated is whole recycled sentences.
WORN_MIN_TURNS    = 4     # a phrase must span this many SEPARATE turns. Twice is an echo; four times
                          # in twenty turns is a template.
V2_WORN_MIN_TURNS = 3     # W15 (10-10) · v2 shows the narrator only 4-7 turns of its own prose, and on DeepSeek a
                          # whole sentence came back in 3 of 10 turns (the NPC asking the same question three
                          # times) while nothing reached 4 — v1's 4-in-20 never fired in a v2 conversation.
WORN_WINDOW       = 20    # how far back to look, matching the window the metric was measured on.
WORN_MAX_PHRASES  = 8     # cost ceiling. Sent only when grooves exist, so a fresh campaign pays 0.
WORN_MAX_LEN      = 160   # per phrase, after expansion
WORN_MAX_TOTAL    = 700   # ...and across all of them, so one long recycled paragraph cannot make
                          # this block the most expensive thing in the tail.
WORN_SAME_GROOVE  = 20    # two phrases sharing a run this long are the same groove seen from two
                          # offsets. Containment alone does not catch them: expansion stops at
                          # WORN_MAX_LEN, so two windows of one long recycled paragraph end up
                          # overlapping heavily without either being a substring of the other.

_WORN_PUNCT = str.maketrans("", "", '"\'“”…—-.!?,')

# ════════════════════════════════════════════════════════════════════════════
#  §23 · WORN PHRASING GUARD + THE NARRATOR CALL
#       กันผู้เล่าใช้วลีเดิมซ้ำข้ามเทิร์น + จุดที่เรียกผู้เล่าจริง
# ════════════════════════════════════════════════════════════════════════════
def _same_groove(a: str, b: str) -> bool:
    """Whether two candidate phrases are really the same recycled sentence. Compared from the middle
    of the shorter one, because the ends are exactly where two views of one groove differ.

    Punctuation is dropped before comparing: a window that happens to open on the tail of a line of
    dialogue ('...น้อง..." เธอกระซิบแผ่วเบา') is the SAME groove as the bare sentence, and letting
    the quote marks defeat the comparison spends two of the eight slots on one phrase."""
    a, b = a.translate(_WORN_PUNCT), b.translate(_WORN_PUNCT)
    if a in b or b in a:
        return True
    # Every offset, not just the middle: the shared run can sit anywhere. One window carried a
    # snippet of the PREVIOUS line of dialogue in front of the groove, which pushed the overlap off
    # centre and let a duplicate through.
    short, long_ = (a, b) if len(a) <= len(b) else (b, a)
    n = min(WORN_SAME_GROOVE, len(short))
    return any(short[j:j + n] in long_ for j in range(len(short) - n + 1))

def _strip_ws(s: str):
    """Whitespace-stripped copy plus the index map back to the original, so a phrase can be DETECTED
    without spacing noise and still be QUOTED to the model the way it was actually written."""
    out, idx = [], []
    for i, ch in enumerate(s or ""):
        if not ch.isspace():
            out.append(ch)
            idx.append(i)
    return "".join(out), idx

def _expand_groove(seed: str, flats: list) -> str:
    """Grow a 30-char detection window out to the whole sentence that is actually being recycled.
    A raw window starts and ends mid-word; the model is being asked not to write a specific string,
    so the string it is shown should be the real one."""
    hits = [t for t in flats if seed in t]
    if not hits:
        return seed
    s = seed
    for step in (1, -1):                                   # extend right, then left
        while len(s) < WORN_MAX_LEN:
            cand = None
            for t in hits:
                i = t.find(s)
                nxt = (t[i:i + len(s) + 1] if step > 0 and i + len(s) < len(t) else
                       t[i - 1:i + len(s)] if step < 0 and i > 0 else None)
                if nxt is None or (cand is not None and nxt != cand):
                    cand = None
                    break
                cand = nxt
            if not cand:
                break
            s = cand
    return s

def worn_phrases(history_messages: list, min_turns: int = WORN_MIN_TURNS) -> list:
    """Phrases this narrator has already reused across several of its own recent turns.

    Only assistant turns are read — the player's own wording is theirs to repeat, and penalising it
    would be both wrong and a way to leak the player's voice into the ban list."""
    texts = [(m.get("content") or "") for m in (history_messages or [])
             if m.get("role") == "assistant"][-WORN_WINDOW:]
    if len(texts) < min_turns:
        return []
    flats, maps = [], []
    for t in texts:
        f, ix = _strip_ws(t)
        flats.append(f)
        maps.append((t, ix))
    seen = {}
    for i, f in enumerate(flats):
        for j in range(len(f) - WORN_SEED_CHARS + 1):
            seen.setdefault(f[j:j + WORN_SEED_CHARS], set()).add(i)
    # One recycled sentence produces a seed at every offset along it, and they all expand back to the
    # same sentence — so the de-duplication has to compare the EXPANDED phrases, not the seeds. Doing
    # it on seeds (which is what the measurement script did) emits the same line four times.
    out, taken = [], []
    for seed, turns in sorted(seen.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        if len(turns) < min_turns:
            break
        if any(seed in t for t in taken):              # already inside a phrase we kept
            continue
        flat = _expand_groove(seed, flats)
        if any(_same_groove(flat, t) for t in taken):
            continue
        taken.append(flat)
        quote = flat
        for k, f in enumerate(flats):                  # recover the original spacing to quote it
            i = f.find(flat)
            if i >= 0:
                orig, ix = maps[k]
                quote = orig[ix[i]:ix[i + len(flat) - 1] + 1]
                break
        # A window can start or end on dialogue punctuation, which quotes badly and bans nothing
        # useful; the sentence itself is what must not come back.
        quote = quote.strip(' \t\n"\'“”…-—.!?')
        if sum(len(q) for q in out) + len(quote) > WORN_MAX_TOTAL:
            break
        out.append(quote)
        if len(out) >= WORN_MAX_PHRASES:
            break
    return out

def worn_ban_block(history_messages: list, min_turns: int = WORN_MIN_TURNS) -> str:
    """The worn-phrasing block, or "" when the narrator is not repeating itself yet.

    The wording carries two hard-won caveats, and the second one cost a shipped round.

    (1) The first version of this probe banned a phrase that happened to state a FACT about the
    scene ("the TV is still on"), and every arm ignored it equally — correctly, because dropping it
    would drop continuity. The block must therefore say out loud that it governs wording only and
    leaves the facts standing, or it reads as an instruction to contradict the story. That half is
    a real WALL: breaking continuity breaks the game.

    (2) The first shipped version wrote the other half as a WALL too ("Do NOT write any of them
    again") and it simply leaked: measured over T164-193 of real play, the narrator rewrote a
    phrase listed in its own prompt on 13 of 30 turns — one line seven times — and the rate against
    the matched pre-switch window did not move (0.77 -> 1.05, 1.0 sigma). That is the house maxim
    landing exactly where it says it lands: phrasing is the FLEXIBLE tier, hard NEVERs on it leak
    anyway, and stacking prohibition buys brittleness instead of compliance. So the wording half is
    now ROOM: one clear preference plus latitude and an escape hatch, which is what the tier is
    supposed to get.

    The list is also framed as habits rather than strings on purpose. _expand_groove grows a seed
    only as far as every turn agrees, and Thai has no word spaces, so entries routinely start or end
    mid-word ("งคุกเข่าอยู่ระหว่างขา..."). A model told to avoid an exact string it cannot even parse
    as a unit can honour the letter by swapping one word and keep the habit untouched."""
    ph = worn_phrases(history_messages, min_turns)
    if not ph:
        return ""
    lines = "\n".join(f'- "{p}"' for p in ph)
    return ("[WORN_PHRASING] Lines below are your own, reused across several recent turns of THIS "
            "story; they now read as a template. ROOM (your judgment): same beat, different "
            "image/sense/angle/rhythm — or let it pass unspoken. Read each as a HABIT, not a string "
            "to dodge: the same line with one word swapped is the same habit. Vary by default; if "
            "one is genuinely the only way to say a thing, spend it once and vary everything around "
            "it. WALL: this governs WORDING ONLY — every fact, object, character and piece of "
            "continuity they describe is unchanged and still true, and must still be honored.\n"
            + lines)

def narrate_worn_ban(cfg: dict) -> bool:
    """Whether to send the ban list. OFF until an A/B on real history says it earns its ~300 chars —
    the frequency_penalty round shipped on an 8-replay A/B of a single turn and the effect did not
    survive contact with 53 turns of real play."""
    return bool((cfg or {}).get("narrate_worn_ban", False))

def narrate_freq_penalty(cfg: dict) -> float:
    """How hard the Narrator is pushed off its own phrasing, as an OpenAI-style frequency_penalty.

    0 sends no field at all — the exact payload this call made before 2026-08-02 — and that is the
    default again since 2026-08-03: measured against real play the dial did not reduce cross-turn
    repetition (it cannot see the prompt) while costing +32% reply length. See the note on
    NARRATE_FREQ_PENALTY_DEFAULT. The dial itself stays, per-campaign, for anyone who wants to
    suppress repetition WITHIN a single reply — the one thing it can actually do."""
    try:
        v = float((cfg or {}).get("narrate_frequency_penalty", NARRATE_FREQ_PENALTY_DEFAULT))
    except (TypeError, ValueError):
        return NARRATE_FREQ_PENALTY_DEFAULT
    return max(-2.0, min(2.0, v))                 # the API's own range; a typo cannot send garbage

def narrate(auditor_out: dict, player_input: str, history_messages: list, recalled: str,
            pri: dict, flags: dict, turn: int, tracker: str = "", canon: str = "", extra_system: str = "", lang: str = "", pc_name: str = "",
            digest: str = "", pc_profile: str = "", mature: bool = False, cfg: dict = None, db: Path = None):
    """Yield narrator text deltas (plain strings). Caller wraps into SSE.
    Story-so-far is sent as real user/assistant turns (history_messages); the model then replies to the
    final user message (the current input + this turn's directives) as the NEXT turn — no transcript-continuation lag."""
    if not pri.get("api_key") or pri["api_key"].startswith("YOUR_"):
        yield "[Narrator: API key not configured]"
        return

    final_user = json.dumps({                          # the CURRENT turn — what the model must respond to
        "directors_briefing":    auditor_out.get("directors_briefing", {}),
        "player_original_input": player_input,
        "flags_json":            flags,
        "turn_number":           turn,
        "tracker":               tracker,
        "_n":                    f"{turn}:{int(time.time()*1000)}",   # per-request nonce — defeats any identical-completion caching
    }, ensure_ascii=False)

    # ── Block order and prompt caching — SETTLED 2026-07-30, do not re-litigate ────────────────────
    # This order is correct as it stands. Three separate sessions tried to make the narrator's prompt
    # cache by REORDERING these blocks (2026-07-25, 07-29, 07-30); all three measured no gain, and the
    # third finally measured WHY, on fresh cache lineages against the real payloads:
    #
    #   cache credit for the next turn, same 60,900-token shared prefix either way:
    #     this order, canon re-ranked every turn ................  0.0%   ← today's behaviour
    #     this order, canon frozen between turns .................  89.1%  ← the fix
    #     canon moved behind the history, re-ranked ..............  0.5%
    #
    # The provider serves a cached entry when the request repeats it or appends to it, and what
    # decides the lookup is not WHERE the volatile block sits but THAT it is volatile at all, plus how
    # much diverging text trails the live window (a ~9k-token tail behind the history collapses the
    # next turn's hit to 384 tokens; a tail of just the final user message keeps 87%). So:
    #
    #   • the head must not change between turns  → cfg["canon_refresh_turns"] freezes canon
    #   • the history must stay append-only       → cfg["history_evict_chunk"] (build_history_messages)
    #   • nothing large may sit after the history → keep lang/pov/extra small and last
    #
    # Reordering is none of those three, which is why it never paid. Measured hit/miss per call lands
    # in llm_timing.jsonl (tag `narrate` for the bill, `narrate_blocks` for the shape) — read it before
    # believing anything above.
    _sys = lambda s: {"role": "system", "content": s}
    b_core    = _sys(H.core_prompt("Narrator", mature))
    b_canon   = _sys("[WORLD CANON — authoritative, always true; honor it in narration]\n" + canon) if canon else None
    b_pcprof  = _sys(pc_profile) if pc_profile else None      # who the PC IS (looks/build/dress) — the
    b_digest  = _sys(digest) if digest else None              # Narrator's only anchor for describing them
    b_lang    = _sys(f"[LANGUAGE] Narrate STRICTLY in {lang}. Every word of the story output must be in {lang}, "
                     f"regardless of any other instruction, example, or the language of the system prompt.") if lang else None
    b_pov     = _sys(f'[POV] Third-person narration. The player character is "{pc_name}". In narration prose refer to the '
                     f'PC by this name or a title — NEVER a second-person pronoun (Thai "คุณ"/"เธอ", English "you"/"your"). '
                     f'A second-person pronoun for the PC may appear ONLY inside an NPC\'s spoken dialogue (within "..."), never in narration.') if pc_name else None
    b_extra   = _sys(extra_system) if extra_system else None
    b_hist    = list(history_messages or [])                  # story so far, as real turns (already shown)
    b_recall  = _sys("[RECALLED older relevant turns — context only, already happened]\n" + recalled) if recalled else None
    # Computed from the history block directly above it, so it always describes the exact prose this
    # call is sending. It sits in the tail with lang/pov: the tail changes every turn anyway, and a
    # few hundred characters there is the shape measured to keep the prefix cache at 87%.
    _worn     = worn_ban_block(b_hist) if narrate_worn_ban(cfg) else ""
    b_worn    = _sys(_worn) if _worn else None
    ordered = [("core", [b_core]), ("canon", [b_canon]), ("pc_profile", [b_pcprof]),
               ("digest", [b_digest]), ("recalled", [b_recall]), ("history", b_hist),
               ("lang", [b_lang]), ("pov", [b_pov]), ("worn", [b_worn]), ("extra", [b_extra])]

    messages, _blocks, _pfx = [], {}, {}
    _run = hashlib.sha1()
    for _name, _ms in ordered:
        _ms = [m for m in _ms if m]
        if not _ms:
            continue
        messages += _ms
        _blocks[_name] = sum(len(m.get("content", "")) for m in _ms)
        # Cumulative hash of everything sent SO FAR. Comparing two consecutive turns block by block
        # says exactly where the shared prefix ends — which is the only question a prompt cache asks
        # and the one thing two failed reorder attempts could never answer from the outside.
        for _m in _ms:
            _run.update((_m.get("role", "") + "\x00" + (_m.get("content") or "") + "\x01").encode("utf-8"))
        _pfx[_name] = _run.hexdigest()[:12]
    messages.append({"role": "user", "content": final_user})
    _blocks["final_user"] = len(final_user)
    # Per-block accounting: the total was already logged, but "which block grew" was not answerable
    # without a probe — and every cost decision here turns on exactly that. Best-effort, own line.
    H.record_call_timing({"tag": "narrate_blocks", "turn": turn,
                        "blocks": _blocks, "total_chars": sum(_blocks.values()),
                        "hist_msgs": len(b_hist), "prefix_hash": _pfx,
                        # Size of everything AFTER the live window. Logged because it is the number
                        # that decides whether this provider serves the cache at all: measured
                        # 2026-07-30, a ~9k-token tail behind the history drops the next turn's hit
                        # to 384 tokens, while a tail of just the final user message keeps 87%.
                        "tail_chars": sum(v for k, v in _blocks.items()
                                          if k not in ("core", "pc_profile", "history")),
                        "hist_head": hashlib.sha1(
                            "".join((m.get("content") or "") for m in b_hist[:40]).encode("utf-8")
                        ).hexdigest()[:12] if b_hist else ""})

    payload = {
        "model": pri["model"], "temperature": 0.8,
        "messages": messages,
        "stream": True,
    }
    # ── Self-imitation brake (2026-08-02) ────────────────────────────────────────────────────
    # Measured on `ไปเรื่อยๆ`, 112 turns: the share of a turn's 12-character phrases that had
    # already appeared in the previous twenty turns climbs 10.6% (T<40) → 35.8% (T>=92), and single
    # sentences recur VERBATIM in up to 12 different turns. The cause is structural rather than a
    # prompt failure: this call hands the model ~215 messages that are entirely its OWN prose in one
    # register, so the longer a campaign runs the heavier the evidence for "we write like this" —
    # which is also why a written rule cannot win here (the translate round's lesson: one line of
    # instruction loses to the data sitting in front of the model).
    #
    # frequency_penalty is the lever the transport already had and nobody had ever set. It is sent
    # ONLY when non-zero so a model whose API does not know the field is never handed it, and it is
    # a plain config dial so a campaign can still set it without a code change. It defaults to 0
    # again as of 2026-08-03 — real play showed it cannot reach the symptom it was shipped for, so
    # this branch is normally not taken at all (see NARRATE_FREQ_PENALTY_DEFAULT).
    _fp = narrate_freq_penalty(cfg)
    if _fp:
        payload["frequency_penalty"] = _fp
    headers = {"Authorization": f"Bearer {pri['api_key']}"}
    if os.environ.get("PP_DUMP_NARRATE"):        # diagnostic only: exact outgoing prompt, off by default
        try:
            _dp = Path(os.environ["PP_DUMP_NARRATE"]) / f"narrate_{turn}_{int(time.time()*1000)}.json"
            _dp.parent.mkdir(parents=True, exist_ok=True)
            _dp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            _swallow("narrate.dump", e)

    _bench = H.bench_capture_path(db, turn)          # v2 0.2.5 · test saves only, off by default
    if _bench is None:
        yield from H._chat_stream(pri["url"], payload, headers, timeout=60, tag="narrate")
        return
    _prose = []
    for _d in H._chat_stream(pri["url"], payload, headers, timeout=60, tag="narrate"):
        _prose.append(_d)
        yield _d
    H.bench_capture_write(_bench, payload, "".join(_prose))

# ─── Logger ──────────────────────────────────────────────────────────────────

# ════════════════════════════════════════════════════════════════════════════
#  §24 · TURN LOGGING — write the turn to disk
#       บันทึกเทิร์นลงไฟล์
# ════════════════════════════════════════════════════════════════════════════
def encode_play_tracker(state: dict, index: dict, turn: int, auditor_out: dict, error_code: str = "") -> str:
    """Supplementary cross-zone index-ledger for one play turn (Mode3 §4.1). COEXISTS with the MOST
    tracker (which is left byte-for-byte unchanged): a single pipe-delimited line that folds the
    current loc/pc/npc plus THIS turn's world/pc/npc deltas into short handles, so the (longest-lived)
    play history becomes a searchable ledger for tracker-first recall (LANE 1, phase 4). Everything
    here is free — it re-shapes data the Auditor already produced; no extra model call. Signed with
    its OWN [Chk:] (the MOST line keeps its own). `tags:-` on purpose: the Tagger runs in the
    background AFTER finalize, so concept tags are not yet known at write time (never fabricated)."""
    ao   = auditor_out or {}
    ts   = ao.get("turn_summary", {}) or {}
    br   = ao.get("directors_briefing", {}) or {}
    geo  = state.get("geography", {}) or {}
    phys = state.get("physical", {}) or {}
    mn   = state.get("mental", {}) or {}
    loc  = (geo.get("current_location", {}) or {}).get("id", "unknown")
    knew = [str(x).strip() for x in (ts.get("new_knowledge") or []) if str(x).strip()]
    pc   = f"hp{phys.get('hp',100)}/st{phys.get('stamina',100)}/mn{mn.get('mental_state',100)}" + (f",knew+{len(knew)}" if knew else "")
    note = H._as_text(ts.get("important_notes"))                      # str (DeepSeek) or list (Grok) — tolerate both
    wtopics = ([ "world" ] if ts.get("world_changes") else []) + (["lore"] if knew else []) + (["note"] if note else [])
    wc   = len(ts.get("world_changes") or []) + len(knew) + (1 if note else 0)
    world = f"+{wc}({','.join(dict.fromkeys(wtopics))})" if wc else "-"
    npc_parts, ent = [], []
    for p in (br.get("npc_profiles") or []):
        if not isinstance(p, dict):
            continue
        nid = (p.get("npc_id") or p.get("name") or "").strip()
        if not nid:
            continue
        mood = (p.get("mood") or "").strip()
        npc_parts.append(nid + (f"({mood})" if mood else ""))
        nm = (p.get("name") or nid).strip()
        if nm and nm not in ent:
            ent.append(nm)
    gd = index.get("game_date") or ("Day" + str(H.clock_day(index) + 1))
    def _j(xs): return ",".join(str(x) for x in xs) if xs else "-"
    line = (f"play|loc:{loc}|pc:{pc}|npc:{_j(npc_parts)}|world:{world}"
            f"|date:{gd}|ent:{_j(ent)}|tags:-|E:{error_code or '-'}|T{turn}")
    return line + f"[Chk:{H.compute_chk(line)}]"
