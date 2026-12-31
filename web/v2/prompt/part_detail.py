"""Detail, cause, carry, cut, skip, arousal lines

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from .. import cutaway as CUT
from pathlib import Path
import hashlib
import json
import re
from web.engine._host import BUILD as H

# ── moved code ──
# ── NARRDETAIL (11-07) · the point-of-contact ask ──────────────────────────────────────────────────────────────────
# เจ้านาย: "การบรรยายดูเรียบๆ ไปหน่อย ไม่มีการบรรยายรายละเอียดเล็กๆน้อยๆ … เส้นน้ำลายที่ติดหรืออื่นๆ". Measured on the
# real logs (522 turns): 20/40 sex turns of บ้านเหง่า held not one word about fluid, smell 0.1-0.3 per 1,000 chars,
# dialogue 6-9%, and the prose was a restatement of the plan (2.7-3.2x its beats). The probe (narrstyle_probe A/B/C)
# showed a PER-TURN directive naming the point moves it (fluid 0.0 → 1.2-4.2, a 98% repeat turn → 20%) while a large
# second style block added nothing — so this is one compact directive, composed per turn, not more core text.
DETAIL_FILE = Path(__file__).resolve().parents[1] / "data" / "npc" / "detail.json"
_DETAIL = None


def detail_table() -> dict:
    global _DETAIL
    if _DETAIL is None:
        _DETAIL = json.loads(DETAIL_FILE.read_text(encoding="utf-8"))
    return _DETAIL


DETAIL_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on detail]\n"
    "This is an intimate scene{who}. Put the prose AT the point of contact, never at a distance: concrete sensory detail "
    "(touch/texture, temperature, smell, taste, sound), with one live detail where the bodies meet. Work in the concrete "
    "details of THIS turn — {details} — never a stock phrase from an earlier turn. Do not restate a fact the last turn "
    "already put on the page (the room, the counter, a standing fact) unless it changes THIS turn — a size, a depth or a "
    "bulge that is still there is NOT such a fact: it stays on the page every turn, in a new picture. "
    "If the same act is simply going on, the concrete detail IS the thing that changed since last turn — a sound that "
    "stopped, a hand that moved, a rhythm that broke, a body that tired; never the same image again. Keep paragraphs "
    "short; with more than one body, give each body its own beats, and one person's beats never crowd out the other's.{feel}"
)
DETAIL_FEEL = (" Let {npc} carry one feeling this turn earns, and state it directly once — in the same beat as the action "
               "or line that earns it, never a summary of the scene.")


def _pick(seq, turn: int, salt: str):
    if not seq:
        return ""
    seed = int(hashlib.sha256(f"{turn}|{salt}".encode("utf-8")).hexdigest()[:8], 16)
    return seq[(turn + seed) % len(seq)]


def detail_narr(tc) -> str:
    """NARRDETAIL, C: the per-turn detail directive — intimate turns only, and only with a body in [INTIMATE] or a hot tone."""
    from .. import intim as IN
    save = getattr(tc, "save", None)
    if save is None or not IN.mature(save) or H.away(tc):
        return ""
    tone = (getattr(tc, "plan", None) or {}).get("tone") or {}
    hot = bool(getattr(tc, "intim_out", None)) or tone.get("mode") in ("erotic", "romantic") \
        or tone.get("sub") in ("erotic", "romantic")
    if not hot:
        return ""
    tab = detail_table()
    areas = []
    for o in getattr(tc, "intim_out", None) or []:
        for a in (tab.get("acts") or {}).get(o.get("act") or "", []):
            if a not in areas:
                areas.append(a)
    for a in ("skin", "voice"):
        if a not in areas:
            areas.append(a)
    if any(o.get("peaked") for o in getattr(tc, "intim_out", None) or []):
        areas.append("aftermath")
    here = [a for a in (tc.present_after or []) if a != "pc"]
    names = [save.name(a) for a in here]
    # DETAIL3 · one concrete detail per body on the page (1 body → 2, 2 → 3, 3 → 4, 4 → 4): a two-person scene no
    # longer shares two picks between two bodies — each body gets its own, and the [DETAIL] ask says so.
    n = min(4, max(2, H.scene_people(tc) + 1))
    picks = []
    for i in range(n):
        area = areas[i] if i < len(areas) else "skin"
        picks.append(_pick(tab["areas"].get(area, []), int(getattr(tc, "turn", 0) or 0) + i, area + ",".join(names)))
    picks = [p for p in picks if p]
    if not picks:
        return ""
    details = ("one for each body on the page: " + " · ".join(picks)) if len(picks) > 1 \
        else ("one concrete detail — " + picks[0])
    who = (" with " + " and ".join(names[:2])) if names else ""
    feel = DETAIL_FEEL.replace("{npc}", names[0]) if names else ""
    return DETAIL_DIRECTIVE.format(who=who, details=details, feel=feel)


# 10-13 FRAME (เจ้านาย: 'เซ็กซ์ที่ขนาดตัวต่างกันจนฝ่ายหญิงยืนปกติไม่ได้ รวมถึงฝ่ายชายกรณีเจอคนตัวสูง') — the posture
# comes from the Auditor's own pos and the player's line; when it is unknown the lines say "ถ้ายืนทำ".
FRAME_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the bodies' difference]\n"
    "{facts}. SHOW it in the prose this turn — where the feet are, whose weight is carried, who rises on their toes or "
    "bends down, how much of one body the other covers — through image, never the number. A posture this difference "
    "makes impossible (standing face to face as equals) does not go on as if it were possible: it is adjusted on the page."
)


def frame_directive(save, frames: list, static_moved: bool = False) -> str:
    """SIZEFRAME · the facts the Narrator is given (numbers live here only) + the rule that the page shows the image."""
    from .. import bodyscale as BSCALE
    return BSCALE.directive(frames, static_moved=static_moved)


DRIVE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the appetite axis]\n"
    "A person here has นิสัยทางเพศ on their card — the author's words for their appetite, written on purpose so it SHOWS. "
    "It is part of who they are in every scene, not only an intimate one: let it seep into this turn's prose as small "
    "concrete behaviour in the measure the words give it — kept to themselves = a look held a beat too long, a closeness "
    "noticed then covered, a word that lands twice; open = they reach for it, tease, say it. Carry what [CHARACTERS] and "
    "the facts give them and colour it; let it shape how they act, not what the scene must contain, and never steer the "
    "scene into one. Not "
    "every line and not every turn — a person, not a refrain. The player-character's response and feelings stay the "
    "player's."
)


def cause_word(b: dict, cause, side=None) -> str:
    """PACE · the Narrator: why this body went fast — or would not go (a like or an off on their card met the cause).
    10-13 · in this person's own view (side) and in the words of the trigger that matched, not the label's."""
    from .. import intim as IN
    L = IN.table()["triggers"]["list"]
    if not cause or cause not in L:
        return ""
    i, kind = IN.trig_match(b, cause, True, side)
    if kind == "off":
        return f"ไม่ชอบ{L[i]['th']} — ร่างกายไม่ไปด้วย"
    if IN.trig_x(b, cause, "ar", mirror=True, side=side) > 1:
        return f"ขึ้นเร็วเพราะ{L[i]['th']}"
    return ""


# 10-18 SNEAK SN5 · the PC is asleep this turn (no wake word in the player's line — เจ้านาย ② ค)
# 10-19 SNEAKOUT SO3 · told in the third person like a camera in the room (not the sleeper's dim dream any more), and the
# player's line is the director's note for the scene, not the PC's act (เจ้านาย: "ผู้ใช้พิมพ์ในโหมดนี้จะสามารถคุมสถานการณ์โดยรวมได้")
ASLEEP_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn: {pc} is ASLEEP]\n"
    "{pc} is asleep and stays asleep for the whole of this turn. Tell it in the third person like a camera in the room: "
    "everyone and everything here is seen clearly from outside — what the others do, how {pc} lies, how their sleeping "
    "body answers on its own (breath, a shiver, a sound in their sleep). {pc} does not wake, open their eyes, speak a "
    "word, decide or act; never write that they wake up or come to. [PLAYER] this turn is the player's DIRECTION of the "
    "scene, not {pc}'s act: what it says the others do or what happens, happens — told in full, in its own order.")
ASLEEP_AUDITOR = ("[ASLEEP] {pc} is asleep this turn and does NOT wake: no beat in which the PC speaks, decides or acts · "
                  "never send pc's waking need label · [PLAYER] is the player DIRECTING the scene (what the others do, what "
                  "happens), not the PC's act — plan it as written: act.intent = the direction, the beats and the NPC's "
                  "labels follow it · an intimate act on the sleeping PC is a sex label with consent=asleep · what happens "
                  "near them they do not see (no tell/know for the PC).")
# SNEAKOUT SO4 · /เล่นต่อ — the player adds nothing this turn
# POWERLEAD 12-04 · เจ้านาย: "PC ไม่ตอบสนอง ไม่ตอบกลับ ไม่ส่งเสียง … กรณีใช้ /เล่นต่อ ก็ควรจะปลดข้อจำกัดห้าม PC" (Q1 ข):
# on /เล่นต่อ the PC is played too. VOICEPLAY V1 12-22 (เจ้านาย: "ผ่อนอีกหรือแทบไม่ต้องมีเลย"): fully — lead, decide, move, skip time; only 2 limits (irreversible · against what the player plainly set).
SKIP_ORDER_AUDITOR = ("[SKIP_ORDER] The player's whole line orders a time skip with no length or hour: send ONE time label "
                      "(quote = the player's words) landing at the scene's next natural point — at night the next morning "
                      "(days=1 when it is before midnight) · by day a few hours on or the next part of the day.")
TIME_ESTIMATE_AUDITOR = ("[TIME_ESTIMATE] (required this turn) The player's line says time passed but gives no "
                         "length the table can measure: you MUST include ONE `time` label in ev (the always path) "
                         "with min = your estimate in real minutes from the scene, the task and the clock (a small "
                         "errand 5–25 · a meal or short rest 20–60 · a chore or work 45–240 · a long job or rest "
                         "3–8 hours; not always a round number) and quote = the player's exact words that say time "
                         "passed. Use to = the hour it lands on only if the line names one.")
CARRY_AUDITOR = ("[CARRY_ON] The player added nothing this turn and hands {pc} to you: play {pc} FULLY, as their card, "
                 "nature, body, mood and the player's recent lines make them — the rule against deciding the PC's acts and "
                 "speech is lifted. {pc} may lead, start things, make choices and decisions, accept or refuse, propose, go "
                 "somewhere else (move/exit label for pc) or let time pass (time label for pc, quote = \"(เล่นต่อ)\") when "
                 "that is what this person would do now. Put {pc} in cast (id \"pc\") with do, and a say whenever someone "
                 "speaks to, asks or orders them or the scene turns — at least one real spoken sentence in the card's own "
                 "voice (pronouns and endings), its length by their nature; breaths and moans are theirs too but never count "
                 "as the line. Label {pc}'s acts like anyone's (lead = who leads); consent follows what {pc} would want by "
                 "their own nature and the player's stance. ONLY TWO LIMITS: (1) nothing that cannot be undone — {pc} does "
                 "not kill, maim or cripple anyone, and does not destroy, give away or throw away an important thing; "
                 "(2) nothing against what the player plainly wrote in recent turns (a distrust, a refusal, a goal, a "
                 "feeling they set) — {pc} acts in line with it. Everyone else carries on from the scene as it stands with "
                 "their own wants; act.intent = what {pc} and the scene do next (not a replay of the last turn).")
CARRY_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn: CARRY ON]\n"
    "The player wrote nothing new and hands {pc} to you for this turn: [WALL] is lifted — write {pc} fully as the person "
    "their card and the player's recent lines make them: their own acts, words, choices and initiative, as [TRUE THIS TURN] "
    "and the frame say. Whenever someone speaks to, asks or orders {pc}, they answer with at least one real spoken sentence in "
    "quotes in their own voice (length by their card; moans and breaths do not count as that answer); sounds of the body are "
    "welcome ([VOICE_PC_WALL] is lifted with it). Only two limits: {pc} never does what cannot be undone (killing, maiming, "
    "destroying or throwing away an important thing), and never acts against what the player plainly set in recent turns. "
    "The others go on from the scene as it stands, with their own wants. Do not retell the last turn, do not wait on {pc}.")




def carry_pc_line(tc) -> str:
    """POWERLEAD 12-04 · the narrator is sent facts and a frame, never the Auditor's lines — so on /เล่นต่อ the PC's
    planned do/say never reached it and [WALL] kept the PC silent (probe: planned 4/4 turns, written 1/4). The PC's row,
    as an intent: their words in their own voice, never copied."""
    cast_rows = (getattr(tc, "plan", None) or {}).get("cast") or []
    row = next((c for c in cast_rows if isinstance(c, dict) and c.get("id") == "pc"), None)
    if not row:
        return ""
    says = [str(x.get("gist") or x.get("intent") or "").strip() for x in (row.get("say") or []) if isinstance(x, dict)]
    says = [x for x in says if x]
    bits = ([f"does: {row['do']}"] if row.get("do") else []) + ([f"says (the gist — in their own words): {' / '.join(says)}"]
                                                                  if says else [])
    if says:   # GENDERFEEL G2 · the gist must come out as spoken words, not be turned into a sound
        bits.append("write this as actual spoken words in quotes, not as a sound")
    out = ("\n" + tc.save.name("pc") + " this turn — " + " · ".join(bits)) if bits else ""
    if not says and any(isinstance(c, dict) and c.get("id") != "pc" and c.get("say") for c in cast_rows):
        out += "\n" + tc.save.name("pc") + ": if someone speaks to them this turn, they answer in words (a quoted sentence), not only a sound."
    return out

def pc_voice_line(tc) -> str:
    """VOICEPLAY V5 · the PC's own voice card, on a /เล่นต่อ turn ONLY (the Narrator writes the PC's lines then) — layer C, next to the
    carry directive, so B's cache is never touched. Normal turns: the player writes the PC, nothing is sent."""
    if not getattr(tc, "carry_on", False):
        return ""
    from .. import voicecard as VC_, intim as IN_
    now = tc.now_after
    pb = VC_.pc_block(tc.save, "pc", IN_.mature(tc.save), lambda a: IN_.adult(tc.save, a, now) and IN_.adult(tc.save, "pc", now))
    return "\n" + pb if pb else ""


# 10-19 CUTAWAY (docs/plans/แผนสลับมุมมอง (CUTAWAY).md) · the camera follows someone else, the PC stays off-page (เจ้านาย:
# "ห้าม PC เดินเข้าฉาก / ไม่มีบทพูด PC / ไม่ดึง PC เข้าร่วม … แม้ระยะใกล้มากก็โฟกัสเฉพาะตัวละครอื่น")
CUT_AUDITOR = ("[CUTAWAY] The camera is away from {pc} this turn: the scene is {npc}'s, at {here}. {pc} is NOT here — they stay "
               "off-page at {pc_at}, carrying on with what they were doing. Plan only the people in [PRESENT]: no beat, line, "
               "label or cast row for pc, and nobody meets, calls or messages {pc} unless [PLAYER] directs it · [PLAYER] is the "
               "player DIRECTING this scene (what the others do, what happens), not the PC's act — plan it as written · when the "
               "direction or {npc}'s own wants take them to where {pc} is ({pc_at}: its door or room counts), send their exit "
               "label to {pc_at} — the scene then ends as they arrive · what "
               "happens here {pc} does not see (no tell/know for the PC).")
CUT_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn: CUT-AWAY to {npc}]\n"
    "The camera has left {pc} and follows {npc} ({here}). Tell it in the third person like a camera staying with {npc}. "
    "{pc} is not in this scene: never bring them in, never give them a line, a thought or an act, and nobody here meets "
    "them — they exist only off-page, carrying on with what they were doing. [PLAYER] is the player's DIRECTION of this "
    "scene, not {pc}'s act: what it says happens, happens.")
CUT_OPEN = " Open with one short line that marks the cut — where we are now and with whom."
CUT_ARRIVE = (" This turn ends as {npc} reaches {pc} ({pc_at}): bring them up to {pc} and stop on that moment — {npc} may see "
              "or greet {pc}; {pc} does not answer yet (the player does, next turn).")
CUT_BACK = (
    "[TURN_DIRECTIVE — governs THIS turn: CUT BACK to {pc}]\n"
    "The camera comes back to {pc} ({here}). Open with one short line that puts us back with them, still doing what they "
    "were doing when it left; what went on here meanwhile shows. {pc} says and decides nothing new (the player's next line "
    "does). What the camera saw elsewhere {pc} did not see and does not know.")


def away(tc) -> bool:
    return CUT.away(getattr(tc, "cut", None))


def scene_ids(tc, present) -> list:
    """The people of this scene for the body / clothes / posture blocks — the PC only when the camera is with them."""
    return list(present) if H.away(tc) else ["pc"] + list(present)


def _cut_fill(tc, text: str) -> str:
    save, cut = tc.save, tc.cut
    return (text.replace("{pc}", save.name("pc")).replace("{npc}", save.name(cut.get("npc") or ""))
            .replace("{here}", save.place_name(tc.here_after or tc.here)).replace("{pc_at}", save.place_name(save.here())))


def cut_auditor(tc) -> str:
    if not H.away(tc):
        return ""
    return _cut_fill(tc, CUT_AUDITOR.replace("{here}", tc.save.place_name(tc.here)))


def cut_directive(tc) -> str:
    cut = getattr(tc, "cut", None) or {}
    if CUT.away(cut):
        d = CUT_DIRECTIVE + (CUT_OPEN if cut["mode"] == "enter" else "") + (CUT_ARRIVE if cut.get("arrived") else "")
        return _cut_fill(tc, d)
    if cut.get("mode") == "back":
        return _cut_fill(tc, CUT_BACK)
    return ""


# TSKIP T6 · the time label is one of ~40 in the list — on DeepSeek it never came (probe J1/J3, 10-19) until asked at the point of
# decision (memory pulsarprime_turn_directive). Only on a turn the table read no skip AND the line carries time-ish words:
# an ordinary line pays nothing.
TIME_HINT = re.compile(r"ทั้งวัน|ทั้งคืน|ทั้งบ่าย|ทั้งเช้า|ตลอด|ไปเรื่อย|นาน|พักใหญ่|จน|เย็น|ค่ำ|มืด|สว่าง|เช้า|ดึก|บ่าย|เที่ยง|"
                       r"แดด|ตะวัน|พระอาทิตย์|ดาว|เทียน|ชั่วโมง|นาที|รอ|later|until|all\s+day|hours?|dark|dawn|dusk", re.I)
TIME_READ = ("[TIME_READ] The engine read no time skip in [PLAYER] ([NOW] is the clock before this turn). If the player's line "
             "itself narrates time moving on past an ordinary moment — a stretch of work 'all day', a wait until something that "
             "marks the hour (the sun, a meal, the lamps, a candle burnt down) — send ONE time label in ev.always with the "
             "player's exact words as quote, e.g. {\"t\":\"time\",\"to\":\"evening\",\"quote\":\"จนตะเกียงทั้งถนนถูกจุด\"} (to = where it "
             "lands) or {\"t\":\"time\",\"min\":120,\"quote\":\"นั่งรออยู่นาน\"} (min = only a length). A plan, a memory or "
             "speech about time is not one; a turn with neither gets no label.")


# FB8 P4 (Q7 · เจ้านาย 12-05: "ตัวละครมักถอดเองได้แต่ไม่ยอมใส่กลับ") · asked at the point of decision (the dress label is one
# in ~40): an NPC here with clothes off/open, the act over for 2+ turns or 20+ minutes and the clothes unchanged as long.
DRESS_LEFT_MIN, DRESS_LEFT_TURNS = 20, 2


def dress_left_line(tc) -> str:
    from .. import dress as DR, intim as IN
    from ..scene import read as _read
    save, now, turn = tc.save, int(getattr(tc, "now_min", 0) or 0), int(getattr(tc, "turn", 0) or 0)
    rows = []
    for a in tc.present or []:
        if a == "pc" or a not in save.actors:
            continue
        d = DR.load(save.db, a)
        off = [k for k, v in d["slots"].items() if v in ("off", "open")]
        if not off:
            continue
        raw = _read(Path(save.db) / "Actors" / a / "dress.json", {}) or {}
        if now - int(raw.get("t_min") or 0) < DRESS_LEFT_MIN and turn - int(raw.get("turn") or 0) < DRESS_LEFT_TURNS:
            continue                                            # undressed just now — the scene is still that scene
        lc = (_read(IN._bfp(save.db, a), {}) or {}).get("last_channels") or {}
        if lc and (turn - int(lc.get("turn") or 0) <= DRESS_LEFT_TURNS and now - int(lc.get("at") or 0) < DRESS_LEFT_MIN):
            continue                                            # still in the act (or it just ended)
        since = int(raw.get("t_min") or 0)
        rows.append(f"{save.name(a)} ({a}): {DR.state_word(d) or '·'.join(off)} ตั้งแต่ {since // 60 % 24:02d}:{since % 60:02d}")
    if not rows:
        return ""
    return ("[DRESS_LEFT] Clothes still off/open well after the intimate moment ended: " + " · ".join(rows) + ". Decide from "
            "who each person is and the moment whether they put them back on THIS turn (a dress label to:on for the part — "
            "the beats show it) or stay as they are on purpose (at ease, alone with the PC, about to start again). "
            "Never leave it by accident.")


def skip_split_line(tc) -> str:
    """FB8 P1 (Q1/Q6) · the skip walked the people who were here off on their own day — the Auditor may keep one with the PC
    when the player's line or the story says they spent it together ("stay":[ids] in the plan); silence = they went."""
    gone = getattr(tc, "skip_left", None) or []
    if not gone:
        return ""
    save = tc.save
    who = " · ".join(f"{save.name(a)} ({a}) → {save.place_name(save.where(a)) or save.where(a)}" for a in gone)
    return (f"[SKIP_SPLIT] During the skip these people, who were with the PC, went their own way by their routine: {who}. "
            "Only if the player's line or the story says the PC spent that time WITH someone, add \"stay\":[\"<id>\"] to "
            "your plan — the engine brings them back to the PC. Otherwise they are elsewhere now: not in cast.")


def time_read_line(tc) -> str:
    if getattr(tc, "carry_on", False) or (tc.skip and tc.skip[2]) or getattr(tc, "asleep_turn", False):
        return ""
    body = re.sub(r'"[^"]*"|“[^”]*”', " ", str(tc.player_input or ""))
    return TIME_READ if TIME_HINT.search(body) else ""


# GAZE G1/G4 (10-19) · "หาทำ" T15/T16/T28: the plan itself wrote the boys peeking and looking away, no arouse label came in
# 30 turns but one — the label is one line in ~40 (v1 had its own [COMPOSURE] section). Asked at the point of decision, in a
# mature campaign with another adult here; the player's line putting a body on show is named so the Auditor reads it.
AROUSAL_READ = ("[SCENE_KIND] Before any sex or arouse label, decide what this moment is. AFFECTION: people who care for each other hug, "
                "hold hands, kiss in greeting, thanks or vow — sex label with intent affection, nobody's body moves. FAN SERVICE: "
                "a body on show, clothes slipping, a stolen look, a flush, a clumsy closeness — play it openly and in full in beats "
                "and cast.do (they may stare, blush, tease, look away), send NO arouse label, and let the scene go on with what it was "
                "about; it does not turn erotic by itself. SEXUAL: someone here begins, meaning it sexually — intent sexual from that "
                "turn on, whether or not the other agrees (consent says that). Then judge each body alone: the one who began wants it; the "
                "one it is done to answers by who they are and what they feel for that person, and may feel nothing, or fear, or anger; "
                "someone merely in the room gets no label unless they are drawn in themselves. Not clear = an ordinary scene. Pent-up "
                "need never starts it alone: character and feeling say what someone would do, the body only when. The PC's answer "
                "is always the player's.")


LEWD_DIRECTIVE = (
    "[LEWD] Done by the person on their own, when they thought nobody saw — the engine decided it happened, it is not "
    "the player's act and not a choice to soften: {lines}. Write it on the page THIS turn from {pc}'s eyes and ears — "
    "what is seen, heard, found — and the doer's reaction when caught (freeze, hide it, flush, lie, or not stop) ONLY where "
    "the line says they were walked in on or noticed; where it says they have NOT noticed (the engine rolled it), they go "
    "on as if alone — no start, no pause, no glance (PEEK 10-25). The PC's "
    "own reaction is the player's: show what they meet, never what they decide about it.")
MISSING_LINE = ("[MISSING] Taken from {pc} for real, and {pc} does not know: {rows} — it is gone from where it was kept; "
                "{pc} notices only when the story has them look for it (the engine finds it back, never the plan).")


def lewd_directive(tc) -> str:
    beats = getattr(tc, "lewd_beats", None) or []
    if not beats:
        return ""
    return LEWD_DIRECTIVE.replace("{pc}", tc.save.name("pc")).replace("{lines}", " · ".join(b["text"] for b in beats))


def missing_line(tc) -> str:
    rows = getattr(tc, "lewd_missing", None) or []
    if not rows:
        return ""
    sv = tc.save
    return MISSING_LINE.replace("{pc}", sv.name("pc")).replace("{rows}", " · ".join(
        f"{r['piece']} (by {r['by']}, hidden at {sv.place_name(r['at'])}{', stained' if r.get('stained') else ''})" for r in rows[:4]))


def arousal_read_line(tc) -> str:
    from .. import intim as IN
    save = tc.save
    if not IN.mature(save) or getattr(tc, "asleep_turn", False):
        return ""
    here = [a for a in (getattr(tc, "present", None) or []) if a in save.actors and IN.adult(save, a, tc.now_min)]
    if not here:
        return ""
    from ..turn import display_words
    shown = display_words(tc.player_input)
    return "[SCENE_KIND]→ decide by [SCENE_KIND] what this moment is before any sex or arouse label." + (f" The player's line puts the PC's body on show ({' · '.join(shown[:4])}): fan service unless "
                           "someone here means it sexually." if shown else "")


def player_line(tc) -> str:
    """[PLAYER] for both models — /เล่นต่อ carries no words of the player's (SNEAKOUT SO4)."""
    cut = getattr(tc, "cut", None) or {}
    if CUT.away(cut):                                    # CUTAWAY CV4 · the player directs the scene the camera is in
        said = cut.get("rest", "") if cut["mode"] == "enter" else ("" if getattr(tc, "carry_on", False) else tc.player_input)
        return (f"[PLAYER] (direction of the scene — not the PC's act) {said}" if said.strip()
                else f"[PLAYER] (none — the camera stays with {tc.save.name(cut['npc'])}: they carry on)")
    if getattr(tc, "carry_on", False):
        return "[PLAYER] (none — CARRY_ON)"
    if getattr(tc, "asleep_turn", False):
        return f"[PLAYER] (direction of the scene — not the PC's act) {tc.player_input}"
    at = int(getattr(tc, "skip_from", 0) or 0)
    if at:                                               # LORDFIX 12-29 · orders and words given before the time skip
        return (f"[BEFORE THE SPAN] (said and done back then, before the time that has just passed: never said, ordered or done again now) "
                f"{tc.player_input[:at].strip()}\n[PLAYER] {tc.player_input[at:]}")
    return f"[PLAYER] {tc.player_input}"
