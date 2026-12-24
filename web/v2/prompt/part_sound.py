"""Sound plan

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
import hashlib
from web.engine._host import BUILD as H

# ── moved code ──
PEAK_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the climax]\n"
    "[INTIMATE] reports a climax THIS turn for: {who}. It is the central event of this turn — write it directly, "
    "physically and fully, at its moment in the beats — then stop. It is not skippable, not summarized, not deferred, "
    "not implied offscreen, and not replaced by a question. For the player-character: the body only."
)


def _drivers(tc) -> list:
    """W18 · who here (turn start or end) has an appetite on their card."""
    here = set(getattr(tc, "present", None) or []) | set(getattr(tc, "present_after", None) or [])
    now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0
    return [a for a in sorted(here) if H.drive_of(tc.save, a, (now // 1440) * 1440)]


# MARK M4 (10-15) · เจ้านาย: "เอไอจะพยายามนิยามเสียงทุกแบบมาให้ครบในเทิร์นเดียว … มันเยอะไม่จนเสียอรรถรส … สิ่งที่ตายตัว
# และต้องเขียนแน่นอนคือ ครางและการกระทำ ส่วนเสียงอื่นๆ ให้สลับใช้หรือไม่ใช้ในระหว่างเทิร์น". The machine decides each turn
# which kinds of sound the page gets — never the model's appetite for completeness. Stateless (seed + turn): an undo
# replays the same budget, and the extra slot never repeats the last turn's kind. v1's per-turn contact cue
# (VOX_CONTACT · VOX_MUFFLED) rides on the action slot.
SOUND_EXTRA = {"room": "SURFACE (what the room/furniture under or against them answers with)",
               "cloth": "CLOTH (clothing or bedding shifting)",
               "impact": "IMPACT (one solid thing meeting another)",
               "world": "WORLD (outside the people: wind, water, a door, machinery, rain)"}
def sound_contact(act):
    """ACTS · (the contact's sound, a mouth in the way) off the catalog row — None = the act has no sound of its own."""
    from .. import intim as IN
    sp = IN.act_spec(act)
    if not sp or not sp.get("sound"):
        return None
    return sp["sound"], bool(sp.get("mouth"))


def _snd_pick(seed, turn: int):
    """The extra slot for a turn: none about half the time, else the kind a strict rotation gives this turn — so two
    turns running never share a kind, and nothing has to be remembered."""
    h = hashlib.sha256(f"{seed}|sound|{int(turn)}".encode("utf-8")).digest()
    if h[0] % 2:
        return None
    order = list(SOUND_EXTRA)
    k = hashlib.sha256(f"{seed}|sound-rot".encode("utf-8")).digest()[0]
    return order[(int(turn) + k) % len(order)]


def _voiced(tc) -> list:
    """MULTI (10-16) · the non-player bodies this turn's sex/arouse labels moved, in label order."""
    out = []
    for o in getattr(tc, "intim_out", None) or []:
        for x in list(o.get("pair") or []) + ([o["solo"]] if o.get("solo") else []):
            if x and x != "pc" and x not in out:
                out.append(x)
    return out


def sound_plan(tc) -> dict:
    """{body, lead, contact, contacts, voices, muffled, extra} — this turn's sound budget. MULTI (10-16) · เจ้านาย
    "ปรับให้ยืดหยุ่นกรณีมีมากกว่า 1": every act this turn has its contact (not only the last label's), and every body the
    acts moved has its own voice — one person = the budget it always was."""
    recs = getattr(tc, "recs", None) or []
    acts = [r.get("act") for r in recs if r.get("tag") == "v2_sex" and sound_contact(r.get("act"))]
    solo = any(r.get("tag") == "v2_arouse" for r in recs)
    tone = (getattr(tc, "plan", None) or {}).get("tone") or {}
    body = bool(acts or solo or getattr(tc, "intim_out", None)) or "erotic" in (tone.get("mode"), tone.get("sub"))
    contact = sound_contact(acts[-1])[0] if acts else ("skin and fingers" if solo else "")
    muffled = any(sound_contact(a)[1] for a in acts)
    lead = None
    if not body:
        lead = "impact" if tone.get("mode") in ("action", "tense") else "world"
    seed, turn = getattr(tc, "seed", ""), int(getattr(tc, "turn", 0) or 0)
    extra = _snd_pick(seed, turn)
    if extra == lead:
        extra = None                                     # the lead already is that kind — one of it is the budget
    contacts = list(dict.fromkeys(sound_contact(a)[0] for a in acts))
    return {"body": body, "lead": lead, "contact": contact, "contacts": contacts, "voices": _voiced(tc), "muffled": muffled,
            "extra": extra}



def _voice_part(tc) -> str:
    """CLARITY5 C2 · VOICE is an INFERENCE, not a slot to fill: the facts ([INTIMATE]) decide whether any voice breaks
    this turn, and most turns have none. The pool below is a word bank for the moment a sound IS chosen.
    "" = no [INTIMATE] was built."""
    offer = getattr(tc, "vox_offer", None)
    if offer is None:
        return ""
    save = getattr(tc, "save", None)
    names = [save.name(x) if save else x for x in offer]
    if not names:
        return ("VOICE — no body here is in an act this turn: nothing is required, and most turns carry no voice at all. "
                "A body that is hot but untouched breathes; it does not moan.")
    cap = 0
    try:
        from .. import vox as VX
        cap = max(int(VX.density(save, offer[0])) if save else 1,
                  max((int(VX.density(save, a)) for a in offer), default=1) if save else 1)
    except Exception:
        cap = 2
    return ("VOICE — the engine gives you the words, not a quota. Read the facts: who gives, who receives, a mouth busy "
            "or free, how high the body is, how near the finish. From them decide whether any voice breaks this turn — "
            "most turns have none — and which voice it is (" + ", ".join(names) + " are the bodies the act moves). "
            "A receiving body may voice; a giving body usually only breathes; a busy mouth is muffled or silent. "
            "Nothing is required: if no voice breaks, write none. At most ONE transcribed voice line" +
            ("; a second ONLY when a body is at its peak (the peaker and one other, never more)" if cap > 1 else "") +
            ". If a sound IS made, someone here hears it — common sense decides who reacts, especially to a strange one.")


def _climax_part(tc, save, turn: int) -> str:
    """PLANSHORT 11-09 (เจ้านาย: "เพิ่มเสียงการหลั่งด้วย เช่นตอนผู้ชายเสร็จ พรวดดๆ ตอนหญิงเสร็จก็ ฉีด หรือ ฉ่ำ") · the sound
    OF the climax on the turn it happens — male (the seed leaving) and female (the wet / squirt) in different words, in
    *asterisks* (no throat made it). It is one more item of THIS turn's budget, never a replacement for the voice."""
    ne = getattr(tc, "now_ev", None) or {}
    if not ne or not save:
        return ""
    from .. import vox as VX
    rows = []
    for a, s in ne.items():
        if not a or not (s or {}).get("peak"):
            continue
        male = (save.actors.get(a) or {}).get("sex") == "male"
        where = str((s or {}).get("cum_where") or (s or {}).get("finish_at") or "").replace("in_condom", "condom")
        c = VX.climax_candidates(save, a, male, where, turn, 1)
        if not c:
            continue
        rows.append(f"{save.name(a)} ({'ชาย' if male else 'หญิง'}): *{c[0]['w']}* — {c[0]['when']}")
        if len(rows) >= 2:
            break
    if not rows:
        return ""
    return ("CLIMAX — the sound of finishing this turn: " + " · ".join(rows) +
            ". If the release is written, its sound belongs in *asterisks* (no throat made it), inside the sentence "
            "of the climax; it is NOT a moan and never replaces the VOICE slot.")


ORAL_LABEL = {"oral_m": "ORAL (mouth on him)", "oral_f": "ORAL (mouth on her)"}


def _oral_sexes(tc) -> set:
    """VOXTHAI 12-13 · the sexes a mouth is ON this turn ({'m','f'}) — the receiver of an oral act, off its roles
    (the doer's `mouth` is busy; the other body is the one being sucked). rim = a wet-lick act whatever the receiver's sex.
    Empty = no oral this turn; action_candidates then keeps the generic mouth bank."""
    save = getattr(tc, "save", None)
    out = set()
    for o in getattr(tc, "intim_out", None) or []:
        act = str(o.get("act") or "")
        if act not in ("oral", "sixty_nine", "rim"):
            continue
        roles = o.get("roles") or {}
        ids = list(o.get("pair") or []) + ([o["solo"]] if o.get("solo") else [])
        if act == "rim":                        # a wet-lick act whatever the receiver's sex
            out.add("f")
            continue
        for a in ids:
            if act == "oral" and (roles.get(a) or {}).get("mouth"):
                continue                    # the doer's mouth is busy; the other body is the one being sucked
            sx = ((getattr(save, "actors", None) or {}).get(a) or {}).get("sex") if save else None
            if sx == "male":
                out.add("m")
            elif sx == "female":
                out.add("f")
    return out


def sound_directive(tc) -> str:
    sp = sound_plan(tc)
    voices, contacts = sp.get("voices") or [], sp.get("contacts") or []
    save = getattr(tc, "save", None)
    from .. import vox as VX
    acts = [r.get("act") for r in (getattr(tc, "recs", None) or []) if r.get("tag") == "v2_sex" and r.get("act")]
    here = getattr(tc, "here", "") or ""
    turn = int(getattr(tc, "turn", 0) or 0)
    bank = VX.action_candidates(save, acts, here, turn, 2, oral=_oral_sexes(tc)) if save else {}
    glabel = lambda g: ORAL_LABEL.get(g, g.upper())
    oral_note = (" · the ORAL (mouth on him) sounds are throat-made — write those in \"quotes\"; the wet mouth "
                 "sounds stay in *asterisks*") if (bank and "oral_m" in bank) else ""

    def fmt(rows):
        return " · ".join((f"{e['w']} ({e['when']})" if e.get("when") else e["w"]) for e in (rows or []))

    if sp["body"] and (len(voices) > 1 or len(contacts) > 1):   # MULTI · more than one body / act this turn
        names = [save.name(x) if save else x for x in voices]
        action = ("ACTION — " + " · ".join(f"{glabel(g)}: {fmt(rows)}" for g, rows in bank.items())) if bank else \
            (f"ACTION — the sound each contact makes, *transcribed* inside the sentence of what made it (one per act, 1-{max(2, len(contacts))})"
             + (": " + " · ".join(contacts) if contacts else ""))
        action += oral_note
        parts = [H._voice_part(tc) or (("VOICE — EACH of " + ", ".join(names) + " is moved by this turn's act and may voice — or not: "
                  "nothing is required, and two bodies never share one sound. If a voice breaks, TRANSCRIBE it in \"quotes\" "
                  "in their own VOX cue's register")
                 if len(voices) > 1 else
                 "VOICE — the body the scene is happening to may voice, or not — nothing is required. If it does, TRANSCRIBE it in \"quotes\" as [VOICE] and the VOX cue say"),
                 action + (" · a voice with a mouth in the way is a DIFFERENT sound, not a quieter one" if sp["muffled"] else "")]
    elif sp["body"]:
        action = ("ACTION — " + " · ".join(f"{glabel(g)}: {fmt(rows)}" for g, rows in bank.items())) if bank else \
            ("ACTION — the sound the contact itself makes, *transcribed* inside the sentence of what made it (1-2)"
             + (f": {sp['contact']}" if sp["contact"] else ""))
        action += oral_note
        parts = [H._voice_part(tc) or "VOICE — the body the scene is happening to may voice, or not — nothing is required. If it does, TRANSCRIBE it in \"quotes\" as [VOICE] and the VOX cue say",
                 action + (" · a voice with a mouth in the way is a DIFFERENT sound, not a quieter one" if sp["muffled"] else "")]
    else:
        lead = VX.action_extra(save, sp["lead"], here, turn) if save else []
        # STATFREEZE 12-21 · S5 · non-body turn: at most ONE transcribed sound, only when the moment turns on it; no EXTRA slot
        parts = [f"at most ONE transcribed sound, only if the moment turns on it — most turns have none (if one: {SOUND_EXTRA[sp['lead']]}" + (f"; {fmt(lead)}" if lead else "") + ")"]
    extra = VX.action_extra(save, sp["extra"], here, turn) if (sp["extra"] and save and sp["body"]) else []
    if not sp["body"]:
        sp = dict(sp, extra=None)
    else:
        parts.append("CAP — at most 2 action/scene transcribed sounds in total this turn (plus the climax sound, if any); never in two consecutive paragraphs")
    parts.append((f"EXTRA — at most ONE {SOUND_EXTRA[sp['extra']]}" + (f": {fmt(extra)}" if extra else "")) if sp["extra"] else "EXTRA — none this turn") if sp["body"] else None
    parts = [x for x in parts if x]
    climax = _climax_part(tc, save, turn)                  # PLANSHORT · the sound of finishing, by sex
    if climax:
        parts.append(climax)
    offers = bool(sp["body"] or bank or (sp.get("lead") and not sp["body"] and lead))   # HISTSOUND 12-21 · spelling guide only when a sound is on offer
    spell = ("\n" + H.sound_spelling()) if offers else ""
    return ("[TURN_DIRECTIVE — governs THIS turn on sound]\n"
            "This turn's sound budget, set by the engine: " + " · ".join(parts) + ". Every other kind of sound stays OFF the page "
            "this turn — it gets its turn later. A turn that spells out voice, contact, surface, cloth and world together reads "
            "as a sound catalogue and kills the scene; one that writes none of its budget is flat. Write the budget, nothing more, "
            "each sound inside the sentence of what made it. A sound a PERSON made goes in \"quotes\"; a sound no throat made "
            "goes in *asterisks* — never the other way round." + spell)
