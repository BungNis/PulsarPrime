"""CLIMAX_DETAIL (11-10c · round 2 = CLIMAXDETAIL2 11-10) · a male climax gets a passage of its own, seen through the body.

เจ้านาย 11-10c: "เมื่อตัวละครชายเสร็จแล้วบรรยายการเสร็จโดยละเอียด … น้ำเชื้อพุ่งแบบไหน เข้าไปข้างในหรือโดนผิด บรรยายสไตล์
Xray เพราะว่าฉากเสร็จส่วนใหญ่มันบรรยายน้อยไม่ถึงใจ และสั้นเกินไป"
เจ้านาย 11-10 round 2: *"ยังไม่ถูกใจเลย และต้องทำให้รองรับหลายคนได้ด้วย"* · *"ตอนเสร็จยังไม่ต้องบรรยายให้ตัวละครดึงออกก่อน
ปล่อยให้เทิร์นถัดไปตัดสินตามระบบปกติ"* · *"เน้นไปที่เสียงครางผู้หญิงตอนเสร็จ"* · *"บางทีถุงยางมันก็ยังอยู่ข้างใน"*

วัฒน์ก่อน: the turn carried only the SOUND of finishing (`_climax_part`) and the cum facts rode on the size directive
(`FIT_CUM`, which fires on a big/deep act). Round 1 added `[CLIMAX_DETAIL]` but asked for "4-6 sentences, 400-600
characters" — live T87 (11-10, 1,451 chars) still ended in two short paragraphs, and the narrator **withdrew at the
climax** ("แล้วเขาก็ค่อย ๆ ถอยออกมาช้า ๆ") although the load was caught in the condom.

Round 2 makes the passage a SEQUENCE, not a paragraph: short beats, the engine's climax sound repeated at each pulse,
the taker's voice on its own lines (คำคราง from `vox.json`), the X-ray through her body (or through the condom that stays
where it is), NO withdrawal in the finishing turn, and every male who finishes gets his own passage — up to four, each
still carrying the body receiving it. Engine facts stay binding.

It is a directive, not core text: the BODYSIGN/DETAIL lesson — a rule inside [INTIMATE] is read as one more fact, a
per-turn directive naming the point is what reaches the page.
"""
import hashlib

from .scene import PC

MAX_BODIES = 4                                  # Q6a · every male who finishes gets a passage; 5+ = one sentence each
LEN_BAND = {1: (600, 1000), 2: (600, 1000), 3: (550, 850), 4: (500, 700)}   # DETAIL3 11-13 (Q8a): one male keeps the
#                                                 full band, and a second no longer shrinks it; 3-4 taper only slightly
TOTAL_CAP = 3400                                # DETAIL3 · the turn's whole climax section (Q8a: was 2,400)
MOANS_TAKER = 1                                 # VOICEFIX · one taker moan at his climax; the cap is 1 normally, 2 at a peak
MOAN_MALE = 1                                   # Q4a/Q9 · the male's own voice is small at a climax

WHERE_WORD = {"vagina": "inside the vagina", "uterus": "in the womb", "rectum": "deep in the rectum",
              "colon": "in the colon", "mouth": "in the mouth", "throat": "at the back of the throat",
              "stomach": "swallowed down to the stomach", "outside": "spilled outside the body",
              "condom": "caught in the condom"}
AT_WORD = {"mouth": "into the mouth", "hands": "into their hands", "chest": "across the chest", "thighs": "on the thighs",
           "hair": "in the hair", "buttocks": "over the buttocks", "elsewhere": "off the body, lost",
           "inside": "left inside", "in_condom": "caught in the condom"}
BAND_WORD = {"": "its usual load", "น้อย": "a little", "ปกติ": "a normal load", "มาก": "a lot",
             "มหาศาล": "more than the body should hold"}
PATH_WORD = {"vagina": "filling the canal, its wall the end of it",
             "uterus": "through the womb's mouth, filling the womb",
             "rectum": "filling the rectum",
             "colon": "past the bend, into the colon",
             "mouth": "pooling in the mouth, some of it down the throat",
             "throat": "through the throat, part of it swallowed",
             "stomach": "all of it swallowed down to the stomach",
             "condom": "caught in the condom — NOTHING of it enters the body; the condom itself stays where it is",
             "outside": "none of it enters the body; it lands where the row says"}
ZONE_WORD = {"introitus": "the entrance", "lower": "the lower canal", "mid": "in the middle of the canal",
             "fornix": "the end of the canal", "cervix": "the mouth of the womb", "cervix_press": "pressed at the womb's mouth",
             "through": "past the womb's mouth", "uterus": "inside the womb", "anus_out": "the ring",
             "sphincter": "the sphincter", "rectum": "the rectum", "rectum_deep": "deep in the rectum", "bend": "the bend",
             "colon": "the colon", "lips": "lips", "palate": "palate", "oropharynx": "the throat", "larynx": "the voice box",
             "esophagus": "the gullet", "esophagus_deep": "deep down the gullet"}
CTX_OF = {"vagina": "penetration", "uterus": "penetration", "rectum": "anal", "colon": "anal",
          "mouth": "oral", "throat": "throat", "stomach": "oral"}
CONDOM_TEXT = {
    "broke": "the condom BROKE — nothing was caught",
    "on": ("a condom is on — the load is caught inside it, and the condom stays exactly where it is (on him, or "
           "inside her while he is joined); it is never removed or taken off this turn"),
    "used": ("a condom was used — the load is caught inside it, and it stays exactly where it is (on him, or inside "
             "her while he is joined); it is never removed or taken off this turn"),
}

DIRECTIVE = (
    "[CLIMAX_DETAIL — governs THIS turn on a male climax]\n"
    "{rows}\n"
    "THIS TURN ENDS WITH THE BODIES STILL TOGETHER — no withdrawal, no standing up, no dressing, no cleaning up, no one "
    "leaving. Any planned beat after the climax (a withdrawal, dressing, cleaning up, someone leaving) is DROPPED this "
    "turn and moves to the next one.\n"
    "{n} male bod{s} finish this turn. Each gets a passage of its own — a scene inside the turn, not a clause in the "
    "paragraph that was already running. {length}, in 3-5 short paragraphs, and the passages together stay under {cap} "
    "characters. The rhythm breaks at the climax: short sentences, then breathe.\n"
    "① THE EDGE — the last seconds before it: his posture, what his hands hold, his breath, the muscles that lock.\n"
    "② THE PULSES — the release itself, {pulses}; each pulse on its own short line, and the sound word the budget gave "
    "repeated at each one (2-5 times, its own line), the body jerking with each, the grip tightening.\n"
    "③ THE LOAD — the amount, the force and the road in the row, written as a picture, not an adjective: how much, how far it "
    "goes, what swells, what leaks, what is caught. Outside: the TRAJECTORY — each spurt's flight and where it lands, "
    "from the row's reach list (the first farthest), the weight and heat of it on skin, hair, sheets; a big load is many "
    "ropes and a puddle, never a few drops. Inside past what the place holds: it spills while he is still pulsing.\n"
    "④ THE X-RAY — one or two sentences, and the prose sees THROUGH the body: where the seed travels and settles, the wall it "
    "reaches, the shape it makes under the skin — or, when a condom is on, the condom itself (full, heavy, still where "
    "it is) and the place the seed does NOT reach. It is seen through HER body, and what it does to her is in the same "
    "breath.\n"
    "⑤ THE TAKER'S VOICE — the body receiving it and its voice carry the climax: {voice}. Each transcribed moan is its "
    "own short line, one per line, with the body's answer in the narration between them — the words are given, use them "
    "as written. Her breath breaks, her hips, her hands, her belly, what tightens and gives, what runs. She is not a prop. His own voice: at most one short line, "
    "and at most one moan of his own — her voice is the loudest thing on the page. When the taker is male, his voice is "
    "the small one and the row says so. A row that says alone has no ⑤ of that kind: his body and one short line are all.\n"
    "⑥ STILL JOINED — while the row says it lands inside, he stays joined through the whole passage: never pull him "
    "out, never take the condom off, never tidy the scene. The condom stays on him or inside her exactly where it is. "
    "If the row says outside, write the landing where it happened — not a withdrawal scene. The passage ends at ⑦ and "
    "the turn ends there: no withdrawal, no dressing, no cleaning up, no one leaving before the turn ends — even when the "
    "plan moves someone, that belongs to a later turn.\n"
    "⑦ THE AFTER — both bodies after it: trembling at the degree the row gives (ตัวหลังเสร็จ), breath, what leaks or drips, how they stay.\n"
    "BOTH BODIES ARE ON THE PAGE in every beat — the one finishing and the one taking it: what his body does, and what "
    "hers does and receives. This passage MAY TAKE THE WHOLE TURN: the length above is a floor, not a ceiling — never "
    "hurry it to leave room for something else.\n"
    "END THE TURN WITH THE BODIES STILL TOGETHER: no withdrawal, no one standing up, dressing, cleaning up or leaving — "
    "even when the plan says so; that happens next turn. "
    "When she also finishes this turn, give her one short paragraph after his passage. When more than one male "
    "finishes, each gets his own passage and each keeps the body receiving him in it. When one male finishes into more "
    "than one body, it is one passage with the receivers in the row's order. Watchers get one sentence of reaction "
    "each, never more. The engine's amount, destination, condom and depth are binding and are written as given, never "
    "contradicted; a small load means less happens on the page, not a shorter passage. The player-character's body is "
    "told, never their decision about it.")


def _pulses(a, turn) -> int:
    """2-4 pulses, fixed for this turn and body — the engine sets the shape, the model does not invent a rhythm."""
    h = int(hashlib.sha256(f"{turn}|pulse|{a}".encode("utf-8")).hexdigest(), 16)
    return 2 + h % 3


def _is_male(save, a) -> bool:
    return (getattr(save, "actors", {}) or {}).get(a, {}).get("sex") == "male"


def _name(save, a) -> str:
    return "the player-character" if a == PC else (save.name(a) if save else str(a))


def _ctx_of(where, act) -> str:
    return CTX_OF.get(str(where or "")) or {"anal": "anal", "oral": "oral"}.get(str(act or ""), "penetration")


def _moans(save, tc, who, where, act, n, male=False) -> list:
    """Transcribed moans for this body from the engine's own bank (Q13a) — never the model's invention."""
    try:
        from . import vox as VX
        ne = getattr(tc, "now_ev", None) or {}
        rung = (ne.get(who) or {}).get("rung") or ("peak" if male else "breaking")
        return VX.moan_candidates(save, who, rung, "", "", _ctx_of(where, act),
                                  int(getattr(tc, "turn", 0) or 0), n, male=bool(male))
    except Exception:
        return []


def _voice_lines(save, tc, who, where, act, n=None, male=False) -> str:
    rows = _moans(save, tc, who, where, act, n or (MOAN_MALE if male else MOANS_TAKER), male=male)
    if not rows:
        return ("his voice breaks — the words the scene gives him" if male
                else "her voice breaks — the words the scene gives her")
    return " · ".join(f'"{r["w"]}"' + (f" ({r['when']})" if r.get("when") else "") for r in rows)


def _male_moan(save, tc, a, where, act) -> str:
    rows = _moans(save, tc, a, where, act, MOAN_MALE, male=True)
    return f" ({', '.join(chr(34) + r['w'] + chr(34) for r in rows)})" if rows else ""


def _condom_text(state) -> str:
    return CONDOM_TEXT.get(str(state or ""), "no condom")


def _entry_facts(save, tc, a, o, t, e) -> str:
    """One receiver's facts in the words the prose must honour: the destination, its road, the load, the condom."""
    s = (getattr(tc, "now_ev", None) or {}).get(a) or {}
    where = str((e or {}).get("where") or "")
    landing = WHERE_WORD.get(where, where)
    fin = str(s.get("finish_at") or "")
    if fin and fin not in ("inside",) and where in ("", "outside", "condom"):
        landing = AT_WORD.get(fin, f"onto the {fin}")       # the deposit is not a real inside road: the body says where
    elif fin in ("inside", "in_condom") and not landing:
        landing = AT_WORD[fin]
    if not landing:
        landing = "no destination was named — the scene says it"
    band = str((e or {}).get("band") or "")
    ml = (e or {}).get("ml")
    load = BAND_WORD.get(band, band or "its usual load") + (f" ({ml} ml)" if ml else "")
    cond = o.get("condom") or {}
    c = cond.get(a) if isinstance(cond, dict) else None
    c = c or s.get("condom")
    if not c:                                            # VOICEFIX · the body's own state, even when the label did not say
        try:
            from . import intim as IN
            cc = (IN.body(save.db, a) or {}).get("condom") or {}
            c = "on" if cc.get("on") else ("used" if cc.get("used") else ("broke" if cc.get("broken") else None))
        except Exception:
            c = None
    depth = ""
    d = ((o.get("fit") or {}).get(t) or {}).get("depth") if t else None
    if isinstance(d, dict):
        z = ZONE_WORD.get(str(d.get("key") or d.get("alias") or ""), str(d.get("key") or ""))
        if z:
            depth = f" · he is {z}" + (f" ({d.get('bulge')} shows)" if d.get("bulge") else "")
    path = PATH_WORD.get(where, "")
    return (f"load {load} · lands {landing}" + (f" · road: {path}" if path else "")
            + f" · {_condom_text(c)}{depth}" + _fx(e))


FORCE_WORD = {"ไหลเบา": "it wells and runs rather than shoots", "ปกติ": "it spurts in ordinary pulses",
              "พุ่งแรง": "it SHOOTS hard — each spurt a rope that flies", "พุ่งไกล": "it shoots FAR — the first ropes clear the body"}


def _fx(e) -> str:
    """CUMFX 12-05 · the card's force and reach, where it can land, an overflow, a swelling condom, a release that goes on."""
    e = e or {}
    out = []
    if e.get("force"):
        out.append(f"force: {FORCE_WORD.get(e['force'], e['force'])}")
    if e.get("spots"):
        out.append("it can reach (nearest → farthest): " + " · ".join(e["spots"]) +
                   " — choose the landings from this list: the FIRST spurt flies farthest, the later ones land nearer and "
                   "weaker, the last ones run over the hand or the shaft" +
                   (" · it is strong: never only on the hand that holds it" if e.get("strong") else ""))
    if e.get("over"):
        out.append("MORE than the place holds: it overflows WHILE he is still pulsing — out around the base (or the "
                   "corners of the mouth: she cannot swallow fast enough, it chokes her, it may come from her nose), down "
                   "her thighs, dripping onto what is under them")
    if e.get("swell"):
        out.append(f"the condom fills and swells heavy with it ({e['swell']}) — still on, still where it is")
    if e.get("run"):
        out.append(f"it does NOT stop this turn: it keeps coming for {e['run']} more turn(s) — end this turn still pulsing")
    return (" · " + " · ".join(out)) if out else ""


def _row(save, tc, a, o, peaked_all) -> str:
    """One male's facts and his receivers, in the words the prose must honour."""
    ne = getattr(tc, "now_ev", None) or {}
    cum = o.get("cum") or {}
    acts = [x for x in (o.get("pair") or []) if x != a]
    entries = [(t, e) for t, e in cum.items() if isinstance(e, dict) and e.get("by") == a]
    if not entries:                                     # no deposit recorded: the label still names who he is with
        role = (o.get("roles") or {}).get(a) or {}
        t = role.get("with") or (acts[0] if acts else None)
        entries = [(t, {})] if t else []
    act = str(o.get("act") or "")
    where0 = str((entries[0][1] or {}).get("where") or "") if entries else ""
    who = _name(save, a)
    head = f"{who} (male{', ' + act if act else ''}{_male_moan(save, tc, a, where0, act)})"
    if not entries:
        return f"{head}: alone — no taker; the X-ray beat is his own body."
    parts = []
    for t, e in entries:
        tname = _name(save, t)
        tm = _is_male(save, t)
        bits = [f"to {tname} — {_entry_facts(save, tc, a, o, t, e)}",
                f"{'his' if tm else 'her'} moan lines: "
                f"{_voice_lines(save, tc, t, str((e or {}).get('where') or ''), act, MOAN_MALE if tm else MOANS_TAKER, tm)}"]
        if t in peaked_all and t != a and not tm:
            bits.append("SHE FINISHES TOO — one short paragraph of hers after his passage")
        parts.append(" · ".join(bits))
    return head + ": " + " ; ".join(parts) + _tremor_after(save, a, [t for t, _e in entries], peaked_all)


def _tremor_after(save, a, takers, peaked_all) -> str:
    """FACEHAB H2 12-12 · ⑦ reads the tremor the finish left each peaking body at (held on the body file by the booking) — the word, not a
    generic tremble. Only bodies that finished this turn · level 0 says nothing."""
    try:
        from . import intim as IN
        rows = []
        for x in dict.fromkeys([a] + list(takers)):
            if x not in peaked_all:
                continue
            lv = int((IN.body(save.db, x).get("tremor") or {}).get("lv") or 0)
            if lv >= 1:
                rows.append(f"{_name(save, x)} {IN.tremor_word(lv)}")
        return (" · ตัวหลังเสร็จ: " + " ; ".join(rows)) if rows else ""
    except Exception:
        return ""


def _participants(tc, outs) -> set:
    here = set()
    for o in outs:
        if isinstance(o, dict):
            here.update(x for x in (o.get("pair") or []) if x)
            here.update(x for x in (o.get("peaked") or []) if x)
    return here


def _peak_males(tc, outs) -> list:
    """[(actor, out)] for every male who finished this turn, in intim_out order, deduped."""
    save = getattr(tc, "save", None)
    seen, rows = set(), []
    for o in outs:
        if not isinstance(o, dict):
            continue
        for a in o.get("peaked") or []:
            if a in seen or not save or not _is_male(save, a):
                continue
            seen.add(a)
            rows.append((a, o))
    return rows


def moan_grant(tc) -> dict:
    """{taker: n} — transcribed moans the engine grants the takers on a male-climax turn (Q13a).
    The voice ceiling adds these on top of the style's own count so the two directives never disagree."""
    save = getattr(tc, "save", None)
    outs = getattr(tc, "intim_out", None) or []
    if not save or not outs:
        return {}
    peaked_all = {a for o in outs if isinstance(o, dict) for a in (o.get("peaked") or [])}
    out = {}
    for a, o in _peak_males(tc, outs):
        cum = o.get("cum") or {}
        takers = [t for t, e in cum.items() if isinstance(e, dict) and e.get("by") == a]
        if not takers:
            role = (o.get("roles") or {}).get(a) or {}
            t = role.get("with") or next((x for x in (o.get("pair") or []) if x != a), None)
            takers = [t] if t else []
        for t in takers:
            if t and t != a and not _is_male(save, t):
                out[t] = max(out.get(t, 0), MOANS_TAKER)
    return out


def facts(tc) -> str:
    """[CLIMAX] facts only (2026-11-14 fact+frame cut): who finished, load, landing, road, condom, depth and the
    taker's moan lines. No length band, no paragraph structure, no 'no withdrawal' command — those were the script
    the Narrator now chooses for itself."""
    save = getattr(tc, "save", None)
    outs = getattr(tc, "intim_out", None) or []
    if not save or not outs:
        return ""
    peak = _peak_males(tc, outs)
    if not peak:
        return ""
    peaked_all = {a for o in outs if isinstance(o, dict) for a in (o.get("peaked") or [])}
    rows = [_row(save, tc, a, o, peaked_all) for a, o in peak[:MAX_BODIES]]
    extra = [a for a, _ in peak[MAX_BODIES:]]
    if extra:
        rows.append("also finishing (one sentence each): " + ", ".join(_name(save, a) for a in extra))
    return "[CLIMAX] " + " || ".join(rows)


def directive(tc) -> str:
    """[CLIMAX_DETAIL] for the Narrator this turn — "" when no male body finishes."""
    save = getattr(tc, "save", None)
    outs = getattr(tc, "intim_out", None) or []
    if not save or not outs:
        if tc is not None:
            tc.climax_protect = ()
        return ""
    peak = _peak_males(tc, outs)
    if not peak:
        tc.climax_protect = ()
        return ""
    peaked_all = {a for o in outs if isinstance(o, dict) for a in (o.get("peaked") or [])}
    shown = peak[:MAX_BODIES]
    rows = [_row(save, tc, a, o, peaked_all) for a, o in shown]
    extra = [a for a, _ in peak[MAX_BODIES:]]
    if extra:                                           # beyond four: a sentence each, no passage
        rows.append("also finishing (one sentence each, no passage): " + ", ".join(_name(save, a) for a in extra))
    here = set(getattr(tc, "present_after", None) or getattr(tc, "present", None) or [])
    # JOINEDNEXT 11-13 · the generic ⑥ did not hold on the live save (วัฒน์ T180: he finished and was sitting beside
    # the futon before the turn ended). Name the body and the part: the passage may not end with him out of her.
    try:
        from . import joined as JD
        for i, (a, _o) in enumerate(shown):
            j = JD.get(save, a)
            if j and j.get("role") == "give" and j.get("with") in here:
                rows[i] += (f" · {_name(save, a)} IS STILL INSIDE {_name(save, j.get('with'))} "
                            f"({JD.KIND_TH.get(str(j.get('kind') or ''), '')}) WHEN THE PASSAGE ENDS — the part does not "
                            "leave the body, he does not sit back, stand up or tidy himself, and no one separates them "
                            "before the turn ends")
    except Exception:
        pass
    watchers = [x for x in here if x not in _participants(tc, outs)]
    if watchers:
        rows.append("watchers (one sentence of reaction each, never more): " + ", ".join(_name(save, x) for x in watchers))
    lo, hi = LEN_BAND[min(len(shown), MAX_BODIES)]
    n = len(shown)
    first_a, first_o = shown[0]
    first_t = next((t for t, e in (first_o.get("cum") or {}).items()
                    if isinstance(e, dict) and e.get("by") == first_a), None)
    if first_t is None:
        role = (first_o.get("roles") or {}).get(first_a) or {}
        first_t = role.get("with") or next((x for x in (first_o.get("pair") or []) if x != first_a), None)
    first_where = str(((first_o.get("cum") or {}).get(first_t) or {}).get("where") or "") if first_t else ""
    voice = (_voice_lines(save, tc, first_t, first_where, first_o.get("act")) if first_t
             else "no taker — the passage is his alone")
    d = DIRECTIVE.format(rows=" || ".join(rows), n=n, s="" if n == 1 else "ies", length=f"{lo:,}-{hi:,} characters",
                         cap=f"{TOTAL_CAP:,}", pulses=_pulses(first_a, getattr(tc, "turn", 0)), voice=voice)
    # The sound word the budget gave is allowed to repeat; the moans the engine offered are never cut as repeats.
    protect = []
    for a, o in shown:
        for t, e in (o.get("cum") or {}).items():
            if not isinstance(e, dict) or e.get("by") != a:
                continue
            protect += [r.get("w") for r in _moans(save, tc, t, str(e.get("where") or ""), o.get("act"), MOANS_TAKER)]
        try:
            from . import vox as VX
            c = VX.climax_candidates(save, a, True, "", int(getattr(tc, "turn", 0) or 0), 1)
            protect += [r.get("w") for r in c]
        except Exception:
            pass
    tc.climax_protect = tuple(x for x in dict.fromkeys(protect) if x)
    return d
