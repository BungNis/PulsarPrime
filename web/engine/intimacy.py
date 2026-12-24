"""NPC body tick, intimacy, bonds, deep relations

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import copy
from web.engine.clock import absolute_minutes
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
def tick_npc_body(prof: dict, n: dict, index: dict, adv_min: int, cfg: dict,
                  db: Path = None, npc_id: str = "", sens: float = 1.0,
                  acted: bool = False, peaked_out: set = None) -> tuple:
    """Walk ONE character's body for this turn. Returns (cues, changed).

    `peaked_out`, when a set is passed, receives `npc_id` on the turn this body is ruled to have
    reached a peak — the SAME branch that stamps `peak_at_min` and resets the meter, so the
    sensitivity lane and the narration cue can never disagree about whether it happened. An
    out-parameter rather than a third tuple slot because four return sites and every existing
    caller and test unpack exactly two.

    The division of labour is the house rule, unchanged: the Auditor reports what the scene DID —
    a slot label, a posture in words, one arousal label — and the engine owns every number. The
    meter decays on the in-game clock through the same arousal_step the PC uses, so the two sides
    of a scene never drift apart."""
    now     = H.npc_now(prof)
    # DEEP copy, and the test that caught it is N3.2: with a shallow one, before["outfit"] is the
    # same dict the slot writes below mutate, so a turn that changed ONLY clothing compared equal
    # to itself and was never written to disk. Clothing is the single most important thing in this
    # layer — it was the one change that silently did not persist.
    before  = copy.deepcopy(now)
    body    = n.get("body") if isinstance(n.get("body"), dict) else {}
    dial    = H.ar_dials(cfg)
    now_min = absolute_minutes(index)
    name    = prof.get("name") or prof.get("npc_id") or "?"

    # Clothing/posture: only recognized slot/label pairs land, and the Auditor may move one slot
    # without having to restate the rest of the outfit. With body_label_mode on, `body` reached
    # here already stripped of these keys — the second pass writes them from the finished prose.
    H.fold_body_into(now, body)

    # The cast's half of PC_APPEARANCE, and it was missing. The PC's exact slots have always
    # reached the Narrator through appearance_cues; a CHARACTER's only ever reached it as the
    # derived `dr:` label on the bar — and that label cannot tell removed from displaced, so the
    # Narrator was being asked to keep continuity it could not actually read. Silent for anyone
    # dressed and standing, exactly like the PC's, so an ordinary scene pays nothing for it.
    cues = []
    # `n` is empty for a character who is NOT in this turn's scene (they are walked only so their
    # meter keeps decaying on the clock). Someone who left the room half-dressed is still true, but
    # it is not this scene's continuity and the Narrator does not need it in front of them.
    _off = ([k for k in H.OUTFIT_SLOTS if now["outfit"].get(k) in ("displaced", "removed")]
            if n else [])
    if _off:
        _bits = "off/open: " + ",".join(f"{k}={now['outfit'][k]}" for k in _off)
        if now.get("removed_at"):
            _bits += " · left at: " + str(now["removed_at"])
        if now.get("posture"):
            _bits += " · posture: " + str(now["posture"])
        cues.append(f"NPC_APPEARANCE[{name}|dr:{H.dress_state_of(now)}] — {name}'s visible state of "
                    f"dress, authoritative: honor it exactly and never re-dress or undress them on "
                    f"your own — {_bits}")

    # The meter RUNS in every campaign (เจ้านายเคาะ 2026-07-31, รอบทางกลาง). Being flustered is an
    # ordinary human register — a held breath, a warm face — and a story that cannot see it writes
    # people as furniture. What the switch buys is not the meter, it is the two cues ABOVE the first
    # one, which are the ones that can take a turn over.
    _mature    = mature_on(cfg)
    _ar_lbl    = H.ar_label(body.get("arousal"), _mature)
    _npc_refr  = H.npc_refractory_min(cfg)      # this body's window, not the PC's — see the note there
    ar, peaked = H.arousal_step(now, _ar_lbl, dial, adv_min, now_min, cfg, sens, _npc_refr)
    if not _mature:
        # Only the softest rung may speak. peaked cannot be true here — ar_label filtered the top
        # value out — so there is no path from a switched-off campaign to a taken-over turn.
        now["arousal"] = ar
        if ar >= dial["warm"]:
            cues.append(f"NPC_AROUSED[{name}] — it is plainly showing on {name} (breath, colour, "
                        "heat). Let it colour how they come across, and nothing more.")
        if now == before:
            return cues, False
        prof["now"] = now        # the write-back the caller relies on — clothing is the whole point
        return cues, True
    # The PC's top rung is gated on force_level=full because it OVERRIDES THE PLAYER — the engine
    # takes the turn and writes their body's response. Nothing of the sort is at stake here: this
    # is a character the narration already controls, so the gate is only about how explicit the
    # campaign wants to be. 'hint' (the lightest setting) stays out of it; body/full let it land.
    # Same as the PC side: READ the voice ladder before the peak branch resets the meter — but
    # APPEND it after the rung below, because the arousal rung must stay this character's first cue
    # (npc_body_test N6.x asserts cues[0] by name, and it is right to: the rung is the headline and
    # the voice is a detail of it). Read late and it reports a calm voice on the peak turn; appended
    # early it displaces the cue it is describing.
    _vox = H.vox_state(ar, dial, peaked) if H.vox_mode(cfg) else ""
    # …with the quietest rung dropped for anyone NOT in this turn's scene, on the same argument the
    # NPC_APPEARANCE block above makes with `if n else []`. `stirring` is breath and throat — detail
    # that only means anything where someone can hear it. A character two rooms away can sit at
    # ar=33 purely because the meter has not finished decaying (measured: paul-warkner, T198, asleep
    # elsewhere), and before this rung existed they correctly received nothing. The louder rungs are
    # left alone: those were always sent regardless of who is present, and that is not this round's
    # question.
    if _vox == "stirring" and not n:
        _vox = ""
    # 🩸 THE SECOND HALF OF THIS CONDITION NEVER ASKED THE QUESTION THE FIRST HALF ANSWERS, and the
    # two disagreed in the worst possible direction (2026-08-16, npcrefract). `peaked` comes out of
    # arousal_step, which refuses a peak inside the refractory window — that is the whole of
    # AR_REFRACTORY_PEAK. The meter branch beside it read no window at all, so across every logged
    # campaign the engine fired this cue TEN times on turns the Auditor had not reported a peak for,
    # while refusing ELEVEN turns it had. A guard that binds the reliable source and not the guess
    # is worse than no guard: it inverts which of the two the story hears.
    #
    # And the guess is not merely unreliable, it is self-erasing: the branch below resets the meter
    # to AR_AFTER_PEAK, so one wrongly-timed firing spends the arousal the scene had built and the
    # turn the peak ACTUALLY lands on starts from 5. Measured in play — ไปไหนดี T171 (a turn with no
    # climax in the prose at all) and T183 both fired here, and the narration correctly ignored
    # both, having been told a thing the scene did not contain.
    #
    # A meter over the line inside the window is not silence: it falls through to NPC_URGENT below,
    # which is the true statement about that body — still lit, not over it again.
    if peaked or (ar >= dial["peak"] and force_level(cfg) in ("body", "full")
                  and not H.in_refractory(now, now_min, cfg, _npc_refr)):
        ar = H.AR_AFTER_PEAK
        now["peak_at_min"] = now_min
        # 🔑 The sensitivity lane hangs off THIS line and not off `her_peaks` (2026-08-30). The
        # model's own report of her peaks is measured wrong in both directions right here in this
        # function's history — ten turns claimed with no climax in the prose, eleven real ones
        # missed — so a lane that trained her body from it would be training it on noise. This is
        # the engine's ruling, the one that just spent the meter.
        if peaked_out is not None and npc_id:
            peaked_out.add(npc_id)
        # Named plainly, for the reason written at PC_PEAK: this Narrator already knows "the edge"
        # as collapse, and reusing that vocabulary once had it narrating a fever instead.
        # The rung rides INSIDE the tag, beside the name, for the same reason the timbre does:
        # one cue, qualified — never a second cue that could disagree with the first.
        #
        # `faked` is tested FIRST and overrides the ladder, because the ladder answers "how hard did
        # it land" and this answers "did it land at all" — running them in the other order would
        # grade the intensity of something that did not happen. `before` is the meter as it stood
        # coming into the turn, which is the body's own account before the report edits it.
        # `before` on BOTH arguments, and it has to be: `now["peak_at_min"]` was stamped four lines
        # up, so handing `now` to the grace check would acquit every peak of being faked by pointing
        # at itself. `before` is this body as it stood coming into the turn — the same frame the
        # meter reading already comes from.
        _rel  = H._npc_rel(db, npc_id)
        _rung = ("faked" if H.peak_faked(_rel, before.get("arousal", 0), dial,
                                       before, now_min, cfg)
                 else H.peak_rung(_rel))
        cues.append(f"NPC_PEAK[{name}:{_rung}] — {name}'s body reaches sexual climax this turn, in "
                    "the body and concretely. It is NOT illness, faintness, or exhaustion. Write "
                    "it as part of the scene rather than as a summary, and do not use it to decide "
                    f"anything for the PC. · {H.NPC_PEAK_NOTE[_rung]}")
    elif ar >= dial["high"]:
        cues.append(f"NPC_URGENT[{name}] — {name} is aroused to the point where composure slips: "
                    "unsteady hands, a broken sentence, attention that will not hold. Show it in "
                    "their body and voice; it does not make their choices for them.")
    elif ar >= dial["warm"]:
        cues.append(f"NPC_AROUSED[{name}] — it is plainly showing on {name} (breath, colour, heat). "
                    "Let it colour how they come across.")
    elif H.overstim_due(now, _ar_lbl, now_min, cfg, acted):
        # Sits ABOVE blanked in the chain because both can be true of the same turn and only one
        # may speak: vacant-and-left-alone versus vacant-and-still-being-worked are the same body
        # in two different scenes, and the second is the one the turn is actually about.
        now["over_at_min"] = now_min
        cues.append(f"NPC_OVERSTIM[{name}] — {H.NPC_PEAK_NOTE['overstim']}")
    elif H.in_refractory(now, now_min, cfg, _npc_refr) and H.peak_blanked(H._npc_rel(db, npc_id)):
        # The minutes AFTER, and only for someone the top rung applied to. It sits in the `elif`
        # chain rather than beside it on purpose: this is the character's ONE arousal-rung cue for
        # the turn, and npc_body_test N6.x asserts cues[0] by name because the rung is the
        # headline. A quiet character two rooms away never reaches here — `in_refractory` is false
        # for anyone who has not peaked, and the meter has already been reset to AR_AFTER_PEAK, so
        # the warm/high branches above cannot be the ones that catch them.
        cues.append(f"NPC_BLANKED[{name}] — {H.NPC_PEAK_NOTE['blanked']}")
    if _vox:
        # The register rides the rung it qualifies (voxtimbre 2026-08-15). Read off `prof`, which
        # is this character's own file — so the cast stops sharing one voice without anything
        # else about the cue changing. Silent for anyone nobody has tagged.
        _tb, _mel = H.voice_timbre(prof)
        # …และถังเสียงตามสถานะพิเศษ (voxlane 2026-09-03). อ่านจาก Relationships.json ใบเดียวกับที่
        # `peak_rung` อ่าน — ไม่ใช่จาก `now` — เพราะสถานะเป็นเรื่องของ *ความสัมพันธ์* ไม่ใช่ของร่างกาย
        # เทิร์นนี้. คำที่เสนอถูกจดลง `now["vox_recent"]` ซึ่งถูกเซฟอยู่แล้วโดยบล็อกท้ายฟังก์ชันนี้.
        _pool = H.vox_status_of(H._npc_rel(db, npc_id), mature_on(cfg)) if db is not None and npc_id else ""
        cues.append(H.vox_ladder_cue(_vox, name, _tb, _mel, _pool, H.vox_offer(_pool, now) if _pool else []))
        # …and at most ONE situation cue after it. Appended here rather than beside the rung for
        # the reason written above: the arousal rung stays this character's first cue.
        if db is not None and npc_id:
            _mod = H.vox_modifier(db, cfg, _vox, npc_id, prof)
            if _mod:
                cues.append(_mod)
    now["arousal"] = ar
    if now != before:
        prof["now"] = now
        return cues, True
    return cues, False

# ─── The cast's cue budget — 2026-08-09 (multipartner) ──────────────────────────────────────────
# The PC's side has been capped since the layer was built (ACT_CUE_CAP=3, VOX_CUE_CAP=2). The
# cast's side never was, and it is the side that MULTIPLIES: tick_npc_body produces up to four cues
# for one character (appearance · arousal rung · voice ladder · voice modifier) and tick_npc_bodies
# walks everyone on the roster. Three characters in a scene therefore hand the Narrator twelve cues
# about bodies in a single briefing — the exact stacking 48_voice.txt forbids in its own text,
# arriving through the one door nothing was watching.
NPC_CUE_CAP      = 4   # per character — deliberately the most tick_npc_body can already produce, so
                       # a one-character scene comes out BYTE-IDENTICAL and this is a future ceiling
NPC_CUE_TURN_CAP = 6   # …across the whole cast, which is the cap that actually does work here.
                       # Six because the PC's own two caps sum to five: the people opposite the
                       # player must not out-shout the player, and a briefing where they do is how
                       # a scene stops being about anyone.

# A PRIORITY LIST, not a set — same reason vox_modifier's is one. Order answers "what does the
# Narrator get WRONG if this is the cue that goes missing":
#   PEAK        happens once; drop it and it never happened at all
#   APPEARANCE  continuity that cannot be inferred — the cue's own text is "never re-dress them on
#               your own", so dropping it is what CAUSES the error it exists to prevent
#   URGENT      composure visibly slipping; it shapes how the character reads for the whole turn
#   VOX         how much of their voice they still hold
#   AROUSED     the softest rung: colour, and the one thing safely lost in a crowd
#   VOICE_MOD   detail ABOUT the ladder cue, worthless once the ladder itself is cut
_NPC_CUE_RANK = ("NPC_PEAK", "NPC_APPEARANCE", "NPC_URGENT", "NPC_VOX", "NPC_AROUSED",
                 # NPC_BLANKED is the quietest rung of the same ladder (voxtimbre 2026-08-15) and
                 # sits with its siblings rather than falling off the end. Registering it is not a
                 # formality: an unregistered tag queues LAST, and this is the character's ONLY
                 # arousal cue on the turns it fires, so the budget would have dropped the one
                 # thing that turn had to say. That is the exact shape of the v5 bug — a table
                 # written by hand that a later feature forgot to join.
                 "NPC_OVERSTIM", "NPC_BLANKED", "NPC_VOICE_MOD")

def _npc_cue_rank(cue: str) -> int:
    for i, tag in enumerate(_NPC_CUE_RANK):
        if cue.startswith(tag):
            return i
    return len(_NPC_CUE_RANK)   # an unknown tag queues last rather than silently jumping the line

def rank_npc_cues(per_npc: list) -> list:
    """Fit the whole cast's body cues into one turn's budget.

    Selection is ROUND-ROBIN across characters, and that is the entire point. Truncating the flat
    list instead would cut alphabetically by folder name — tick_npc_bodies walks
    `sorted(base.iterdir())` — so with a cast of three the LAST character receives nothing, and it
    is the same character every turn for as long as the save lasts. Everyone's most important cue
    is spent before anyone's second one.

    The rank decides WHAT survives and never what order it is sent in — those are two different
    questions and conflating them broke N6.1 the first time this was written. tick_npc_body's order
    is deliberate and documented in its own body: the arousal rung is the headline and the voice
    ladder is a detail OF that rung, so the ladder is appended after it on purpose. Sorting the
    survivors by rank puts NPC_VOX ahead of NPC_AROUSED and the cue that describes the rung arrives
    before the rung. So: rank to choose, original order to emit.

    Emission also regroups by character, for the ordinary reason that a briefing interleaving three
    half-described bodies is harder to write from than three short whole ones."""
    lanes = []
    for cues in per_npc:
        cs = [c for c in cues if c]
        if cs:
            lanes.append((cs, sorted(range(len(cs)), key=lambda i: (_npc_cue_rank(cs[i]), i))))
    kept, n = [set() for _ in lanes], 0
    for depth in range(NPC_CUE_CAP):
        for i, (cs, order) in enumerate(lanes):
            if depth < len(order) and n < NPC_CUE_TURN_CAP:
                kept[i].add(order[depth])
                n += 1
    return [c for i, (cs, _o) in enumerate(lanes) for j, c in enumerate(cs) if j in kept[i]]

def tick_npc_bodies(db: Path, profs: list, index: dict, adv_min: int, cfg: dict,
                    iu: dict = None, partner_id: str = "", turn: int = None,
                    peaked_out: set = None) -> list:
    """Walk the body of every character this turn touched, plus anyone whose meter is still warm.

    `peaked_out`, when a set is passed, collects the folder name of every character whose body the
    ENGINE ruled reached a peak this turn — the same `peaked` that decides the NPC's own cues, so
    there is no second notion of the word. It is an out-parameter rather than a second return value
    because every existing caller and test reads the cue list positionally, and the sensitivity
    lane is the only thing that needs it (see _apply_touch_sens).

    Two groups, for one reason each. The characters the Auditor reported are the ones the scene
    actually moved. The others are here because a meter that only decays when its owner happens to
    be mentioned is not decaying on the clock at all — someone who left the room aroused would
    still be aroused an in-game day later, which is exactly the kind of frozen state this layer
    exists to prevent. Characters at rest are skipped: nothing to decay, nothing to write.

    Runs with the mature layer OFF too (เจ้านายเคาะ 2026-07-31) — what someone is wearing and how
    they are sitting is continuity every campaign needs, and the PC's side (appearance_cues) was
    never switched either. tick_npc_body drops the arousal half by itself when the layer is off."""
    base = db / "NPCs"
    if not base.is_dir():
        return []
    # Presence is read off DISK, not off the rows handed in: apply_npcs has already run this turn,
    # so `last_seen_turn` is this turn's answer, and a row in `profs` now means TRACKED rather than
    # HERE (the two were one field until 2026-08-09, which is the bug this whole pass closes).
    _turn = int(index.get("current_turn", 0) or 0) if turn is None else int(turn)
    # Everyone the Auditor put ON SCREEN, not only those it filed a `body` for. Two reasons, and
    # the second is new: with body_label_mode on the first pass no longer sends `body` at all, so
    # keying off it would empty this map; and NPC_APPEARANCE has to speak for a character who is
    # standing there undressed on a turn that did not move them, which is most turns.
    reported = {}
    for n in (profs or []):
        if isinstance(n, dict):
            nid = H._safe_name(str(n.get("npc_id") or n.get("name") or ""))
            if nid:
                reported[nid] = n
    # `partner_id` accepts a name or a LIST of them (B2, 2026-08-09). Widening it here is safe for
    # the reason the bystander warning below gives: these are names the Auditor NAMED, not names the
    # engine inferred from who happened to be standing there. A string keeps meaning exactly what it
    # did — every existing caller and test passes one.
    _partners = [partner_id] if isinstance(partner_id, str) else [str(p) for p in (partner_id or [])]
    _partners = [p for p in _partners if p]
    # Collected PER CHARACTER rather than into one flat list, so the budget below can be fair about
    # whose cue survives. Only the CUES are rationed — every meter still ticks and every Profile.json
    # still saves exactly as before. A character whose cue was cut is not a character the engine
    # stopped tracking; the state is on disk either way, and only the briefing is finite.
    per_npc = []
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        prof = H.load_json(folder / "Profile.json")
        if not isinstance(prof, dict) or not prof:
            continue
        # แช่: a character who is not in the scene is not ticked at all — no meter moves, no cue is
        # written, no file is touched. This retires the "warm meter cools on the clock" group named
        # in the docstring above, and deliberately: เจ้านาย's rule is that an absent character's
        # state is settled ONCE, by the model, on the turn they walk back in (see the RETURNED cue),
        # from how long they were away and what they did — not ground out turn by turn while nobody
        # is watching. What used to be an engine decay curve is now a question the scene answers.
        if not H.in_scene_during(prof, _turn):
            continue
        n = reported.get(folder.name)
        # A reported body is always taken. The two-tier policy (only bonded characters get one)
        # belongs to SEEDING — it exists so a 459-strong cast is not handed 459 unread blocks — and
        # applying it here as well cost the layer its most important turn: measured live, the coat
        # came off at T1 and the bond did not exist until several turns later, so the one report
        # that mattered was dropped and `now` was never created at all. If the fiction showed it,
        # it is true, and truth does not wait for a bond to be filed.
        if n is None and not (prof.get("now") or {}).get("arousal"):
            continue                       # at rest and untouched — nothing to tick
        # First sight of this character = the one time their thirteen points are decided. Done here
        # rather than at build time because the cast is not all built: characters the story invents
        # mid-campaign never pass through a builder at all, and they are the majority in a long save.
        # เพศอ่านที่จุดเดียวกันและด้วยเหตุผลเดียวกัน — ตัวละครที่เรื่องสร้างขึ้นกลางทางไม่เคยผ่าน
        # ตัวสร้างเลย · ผลของมันมีแค่ **คำที่โชว์บนจอ** กับ **คำที่อ่านจากใบตอนสุ่มค่า** ตัวเลขทุกตัว
        # ยังคิดเหมือนเดิมทุกเพศ (ดู BODY_SENS_POINTS — งานวิจัยบอกว่าไม่ควรคิดต่างกัน)
        _rolled = H.ensure_body_sens(prof, folder.name, db.name if db else "")
        _rolled = H.ensure_sex(prof) or _rolled
        # The per-part multiplier belongs to the ONE character the turn was physically with, not to
        # everyone standing in the room: `acts_with` is what names them, and the same acts_give list
        # applied to a bystander would arouse someone nobody touched. Everyone else ticks at 1.0,
        # which is also exactly what they got before this existed.
        _sens = (H.body_sens_mult(prof, H._acts_named(iu or {}, "g"))
                 if folder.name in _partners else 1.0)
        # `acted` = was this turn physically WITH them, which is the one fact that separates a body
        # being pushed past its limit from a report repeating itself while a scene winds down.
        # Same source as `_sens` above — no second notion of who the turn was with.
        c, changed = tick_npc_body(prof, n or {}, index, adv_min, cfg, db, folder.name, _sens,
                                   folder.name in _partners, peaked_out)
        if c:
            per_npc.append(c)
        # `or _rolled` — a first roll is a write even on a turn where nothing about the body moved,
        # and dropping it would re-roll the same character every turn until one finally did.
        if changed or _rolled:
            H.save_json(folder / "Profile.json", prof)
    return rank_npc_cues(per_npc)

def tick_intimacy(db: Path, index: dict, adv_min: int, cfg: dict, iu: dict, turn: int,
                  body_npcs=None) -> list:
    """One pass: decay for the minutes that elapsed, fold in this turn's LABEL, then read the
    ladder. Returns backstage cues exactly like hp_condition_cues, and — at the top rung only —
    writes a state to disk the same way a collapse does.

    The model sends one word. It never sends a number, never sends the resulting level, and never
    decides that a threshold has been crossed; if it could, it would cross them in the wrong scenes
    and miss them in the right ones, which is precisely why เจ้านาย put the arithmetic here.

    With the layer off the meter still runs and still speaks, but only at its softest rung: ar_label
    strips the top value, so PC_URGENT and PC_PEAK — the two that can take a turn away from the
    player — have no path to fire, and none of the experience bookkeeping below is reached.
    What a switched-off campaign gets is the texture (a held breath, a warm face) and nothing else."""
    it      = load_intimate(db)
    dial    = H.ar_dials(cfg)
    now_min = absolute_minutes(index)
    before  = int(it.get("arousal", 0) or 0)
    _mature = mature_on(cfg)
    label   = H.ar_label((iu or {}).get("arousal"), _mature)
    # The player's own thirteen points, rolled once. No `core` on this side, so it always takes the
    # plain-roll half of the rule — the salt keeps it distinct from any character in the campaign.
    if H.ensure_body_sens(it, "pc", db.name):
        H.save_json(intimate_path(db), it)
    # Two multipliers, and they answer different questions on purpose. sensitivity_tier is about
    # the PERSON — how much of this they have done before — and applies to the whole turn.
    # body_sens_mult is about the PLACE this turn actually touched. DoL keeps the same split
    # (purity sets the rate, the per-part value multiplies it) and so does this.
    # The PC's own points are read against `acts_take`: the things done TO them.
    ar, peaked = H.arousal_step(it, label, dial, adv_min, now_min, cfg,
                              H.SENS_TIERS.get(H.sensitivity_tier(it), 1.0)
                              * H.body_sens_mult(it, H._acts_named(iu or {}, "r")))
    if not _mature:
        if ar != before:
            it["arousal"] = ar
            H.save_json(intimate_path(db), it)
        if ar >= dial["warm"]:
            return [f"PC_AROUSED[ar:{ar}] — the body is plainly showing it (breath, colour, heat, "
                    "attention slipping); let it colour how the PC comes across without steering "
                    "what they do."]
        return []
    cues = []
    lvl  = force_level(cfg)
    # Read the voice ladder from the meter BEFORE the peak branch below resets it to AR_AFTER_PEAK.
    # Taken afterwards it would report a calm voice on the exact turn the voice is least calm.
    _vox = H.vox_state(ar, dial, peaked) if H.vox_mode(cfg) else ""
    # `it` still holds the PREVIOUS peak here — the branch below is what stamps the new one — so
    # both of these read the same window arousal_step just read. The meter-driven peak is gated on
    # it too, and deliberately: a refractory window that stops the Auditor's label but not a meter
    # that climbed to 100 on its own would be the same hole with a longer path into it.
    _refr    = H.in_refractory(it, now_min, cfg)
    _refused = H.peak_refused(it, label, now_min, cfg)
    if peaked or (ar >= dial["peak"] and lvl == "full" and not _refr):
        # Top rung. The engine writes the fact and tells the narration where the beat ends — the
        # same contract hp 0 has had since 2026-07-22, and the reason that one is safe: what gets
        # narrated is the BODY, and the turn stops before any choice is made on the player's behalf.
        ar = H.AR_AFTER_PEAK
        it["peak_at_min"] = now_min
        peaked = True
        H._apply_status_updates({"add": [{"type": "spent", "part": "", "severity": "moderate",
                                        "note": "หลังถึงจุดสูงสุด"}]}, db, turn,
                              H.clock_day(index), now_min)
        # Wording matters more here than anywhere else in this file. The first draft said the body
        # "goes over the edge" — and live, the model read that as ILLNESS and had the partner feel
        # the PC's forehead and put them to bed. Of course it did: this same Narrator is taught that
        # PC_CRITICAL means "the very edge of collapse". Never describe a new mechanic in vocabulary
        # the prompt has already assigned to a different one; say the plain thing instead.
        # Two failure modes, opposite directions, one cue has to survive both (เจ้านาย 2026-07-29:
        # "ดีพซีกต้องสั่งชัดเจน … หากใช้กับโกรกมันนำไปเองด้วยซ้ำ"). A reticent model deflects unless
        # told in plain imperative terms — measured live, DeepSeek dodged three different ways and
        # every dodge is now named and closed. A forward model runs past the boundary instead, so
        # the stop stays just as hard. MANDATE first, then the wall: a list of prohibitions with the
        # instruction buried in it reads to a cautious model as permission to do nothing.
        # …and the same mandate is ALSO raised out of brief.signals into its own system message
        # (see peak_directive / extra_system). Structural, not cosmetic: the prompt itself defines
        # signals[] as "engine/world cues … weave each ONE into the scene naturally", which is
        # exactly the wrong register for a beat that is not optional. Measured live — DeepSeek
        # deflected four different ways while the cue sat in that channel.
        cues.append("PC_PEAK — MANDATORY THIS TURN, not a suggestion and not deferrable: the PC's "
                    "body reaches sexual climax, involuntarily, whether or not the PC intended it. "
                    "You MUST narrate that physical release directly and concretely, in the body, "
                    "as the central event of this turn. FORBIDDEN dodges — do NOT skip it, fade "
                    "out, cut away, summarize it, imply it happened offscreen, postpone it to a "
                    "later turn, or replace it with anyone asking the PC a question, seeking "
                    "confirmation, or checking whether the PC is sure. It is NOT illness, "
                    "faintness, fever, injury, exhaustion, or collapse: nobody checks the PC's "
                    "health. THEN STOP: write the body and CLOSE the beat there — do NOT write what "
                    "the PC decides, says, thinks, or feels about it afterwards, and do not carry "
                    "the scene onward past the moment. The next turn belongs to the player.")
    elif _refused and lvl in ("body", "full"):
        # The counterpart to PC_PEAK, and worded against the same two failure modes: a model told
        # only "no climax" writes a lull, and one told nothing at all writes the climax anyway
        # (measured — T242/T243 carried release language with no peak label in sight). So it says
        # what IS happening first, then closes the two doors. The last clause is the one that
        # earns its bytes: the repetition this whole round is about is a CLOSING paragraph being
        # rebuilt from the same beat, turn after turn.
        cues.append("PC_REFRACTORY — the PC's body is at its most intense but does NOT reach "
                    "climax again this turn: it already did, minutes ago, and cannot yet. Write "
                    "that intensity and leave it unresolved. FORBIDDEN: do not narrate another "
                    "release, do not re-narrate or recap the earlier one, and do not end this "
                    "turn on the same beat or the same image you ended the last one on.")
    elif ar >= dial["high"] and lvl in ("body", "full"):
        cues.append(f"PC_URGENT[ar:{ar}] — arousal is at the point where the body stops fully "
                    "obeying: the PC's stated action still happens, but anything needing fine "
                    "focus, stillness, or composure FALTERS mid-motion (unsteady hands, a broken "
                    "sentence, attention dragged back). Show it in the body, never in their choices.")
    elif ar >= dial["warm"]:
        cues.append(f"PC_AROUSED[ar:{ar}] — the body is plainly showing it (breath, colour, heat, "
                    "attention slipping); let it colour how the PC comes across without steering "
                    "what they do.")
    # ── รอบ 4: the permanent tracks and the over-level rule ───────────────────────────────────
    mp, ment = db / "PC" / "02_Mental.json", H.load_json(db / "PC" / "02_Mental.json")
    if not isinstance(ment, dict):
        ment = {}
    exp_cues, it_dirty, m_dirty = H._apply_experience(db, it, ment, label, iu, turn, index, now_min)
    cues += exp_cues
    # ── รอบ 7: the act ledger. Runs after the tracks so a first time is counted with the same
    # elapsed clock, and with them so all of this turn's cues leave together.
    act_cues, act_dirty = H._apply_acts(db, it, iu, turn, index, cfg, body_npcs)
    cues += act_cues
    it_dirty = it_dirty or act_dirty
    # ── The finish ledger + the bodies it trains (2026-08-09). After _apply_acts so the contact
    # cues are read off a ledger this turn has not yet altered, and gated on the engine's own
    # `peaked` rather than on anything the model claims.
    it_dirty = H._apply_finish(db, it, iu, turn, index, cfg, peaked, body_npcs) or it_dirty
    # 💥 `_apply_touch_sens` STOOD HERE until 2026-08-30 and could not stay: it now needs to know
    # which NPC bodies the engine ruled peaked this turn, and tick_npc_bodies — the only thing that
    # knows — runs AFTER this function in the turn pipeline. Rather than reorder the pipeline (a
    # meter drained and refilled against the same _adv_min is the invariant that ordering holds),
    # the call moved down beside its source. See the site next to tick_npc_bodies.
    # ── The voice layer. Placed here, NOT inside _apply_acts, and that placement is the whole
    # stability requirement เจ้านาย asked for: _apply_acts returns empty the moment the Auditor
    # sends no acts_give/acts_take (measured ~75% delivery — a hand held or a shoulder leaned on
    # goes uncounted), so a voice system hanging off it would silently vanish on a quarter of the
    # turns it is most wanted. The ladder cue below comes off the arousal meter this engine holds
    # in its own hand and therefore always fires; only the scene detail depends on acts, and it is
    # allowed to be missing.
    if _vox:
        # เสียงประจำตัวของ PC (voxlane 2026-09-03). ก่อนหน้านี้บรรทัดนี้เรียกโดยไม่ส่งอะไรเลย
        # ⇒ PC ทุกตัวในทุกแคมเปญครางจากคลังกลางชุดเดียวกัน ขณะที่ NPC มีสามทะเบียนมาตั้งแต่ 08-15.
        # `ment` โหลดไปแล้วข้างบน จึงไม่มีการอ่านดิสก์เพิ่มสักครั้ง.
        # ⚪ ถัง (สถานะ) ไม่ส่งให้ PC โดยตั้งใจ: แกน shame/submission/mindbreak เป็นของ *ความสัมพันธ์*
        #    รายคน PC ไม่มีแกนพวกนั้นเลยสักแกน. ยัดถังให้ PC = สร้างยามที่ลู่ต้นทางไม่มี.
        _ptb, _pmel = H.pc_voice_timbre(ment)
        cues.append(H.vox_ladder_cue(_vox, "", _ptb, _pmel))
    cues += H.vox_scene_cues(db, iu, cfg)
    # …and at most ONE situation cue. Called outside the `if` on purpose: `spent` with the meter
    # already back down is the aftermath, which is precisely the turn the ladder is silent for.
    _vmod = H.vox_modifier(db, cfg, _vox, turn=turn)
    if _vmod:
        cues.append(_vmod)
    # The trauma calendar (a point healed per in-game day, and only while mental_state >= 60) stood
    # here until 2026-08-08 (pcslim). It went out with the counter it maintained: mental_state
    # itself still regenerates on the clock through VITAL_REGEN_PER_HOUR, which is the rule that
    # was doing the visible work.
    if m_dirty:
        H.save_json(mp, ment)
    if it_dirty or ar != before or peaked or it.get("arousal") != ar:
        it["arousal"] = ar
        H.save_json(intimate_path(db), it)
    return cues

PEAK_DIRECTIVE = (
    "[TURN_DIRECTIVE — highest priority for THIS turn only, overrides pacing, tone, and scene "
    "momentum]\nThe engine has determined that the PC's body reaches sexual climax in this turn. "
    "This is a REQUIRED beat, not an option: narrate it directly, concretely and physically, as "
    "the central event of your response. Writing around it in any form is a failed turn — do not "
    "skip it, fade out, cut away, summarize it, imply it already happened, defer it to a later "
    "turn, or replace it with a character asking the PC a question, seeking confirmation, or "
    "checking that the PC is sure (consent for this scene is already settled in the tracker; a "
    "check-in is not an acceptable substitute). It is not illness, faintness, or collapse.\n"
    "Then STOP at the body: never write what the PC decides, says, thinks, or feels afterwards, "
    "never resolve the scene for them, and never carry the story past the moment. Writing less "
    "than this beat and writing past it are both failures.")

def peak_directive(cues: list) -> str:
    """The top rung, promoted out of brief.signals into its own system message. Everything else in
    this layer is a CUE — a nudge the narration weaves in — and that register is correct for them.
    The peak is the one instruction that is mandatory, and a mandatory instruction delivered
    through a channel the prompt itself introduces as 'cues to weave in naturally' is being asked
    to win an argument it was not given the standing for."""
    return PEAK_DIRECTIVE if any(str(c).startswith("PC_PEAK") for c in (cues or [])) else ""

def _apply_rel_deep(rel: dict, n: dict, turn: int, mature: bool = False, cfg: dict = None):
    """Fold this turn's LABELS into a character's deep relationship record, in place.

    Every rule here exists because the model cannot be the one holding the state:
      · desire/fear/trust/affection move by label, never by a number the model picked.
        trust/affection joined them 2026-08-01: they were the LAST fields the model still
        answered with a figure, and the 40-value sweep found them the most broken thing in the
        system — 85 handed back as 85 every turn through a rescue and through a scene at
        gunpoint alike. A field the model reports rather than computes cannot go stale that way;
      · the stage ladder is walked by move_stage, which may refuse;
      · a refusal LOCKS — once `ไม่ยอม` is on record only an explicit, fiction-stated reversal
        (consent_release) clears it, never a warmer-sounding scene;
      · boundaries only ever accumulate — a limit is not something a later turn may quietly drop.
    """
    for k in H.REL_DEEP_INIT:                      # a character crossing into deep tracking mid-story
        _v = H.REL_DEEP_INIT[k]
        # 💥 A FRESH container, every time. The old line copied lists and handed dicts out by
        # reference, which was harmless while every dict default was empty-and-unused — and became
        # a live bug the moment v6 added `pools`/`finish`, because then one shared dict was the
        # bank for the entire cast. Caught by rel_label_mode_test R4.3, which walks the real
        # endpoint twice in one process and saw the second character start with the first one's
        # leftover XP. A unit check calling this function once could not have seen it.
        rel.setdefault(k, dict(_v) if isinstance(_v, dict)
                       else (list(_v) if isinstance(_v, list) else _v))
    # Which way each axis went THIS turn. Stored (one dict, one character per entry) rather than
    # derived, because by the time the bar is composed the previous value is gone — and a status
    # word with no direction cannot report a scene that moved something inside a band. Overwritten
    # every turn, so it is a fact about the last turn and never accumulates.
    mv = {}
    _pooled = H.pool_mode(cfg)
    # The outer filter, and the reason it is HERE: both passes fold through this one function, so a
    # mature axis blocked at this line is blocked for the whole engine. Putting it at either caller
    # would leave the other one writing — the exact shape of the `_is_npc_label` bug (a hand-kept
    # second list that stopped matching the first). A model that sends the label anyway simply has
    # it ignored; nothing already stored is touched, so the switch stays a switch and not an eraser.
    _axes = mature_axes(mature)
    for field, (key, base, table) in H.REL_LABEL_FIELDS.items():
        if field not in _axes:
            continue
        # ── ประตูของผู้เขียน (เฟส B · 2026-08-30) ────────────────────────────────────────────
        # วางชิดกับตัวกรองผู้ใหญ่บรรทัดบน **ด้วยเหตุผลเดียวกันเป๊ะ**: ทั้ง `apply_npcs` และ
        # `apply_npc_labels` พับผ่านฟังก์ชันนี้ทั้งคู่ ⇒ แกนที่ถูกบล็อกตรงนี้ ถูกบล็อกทั้งเครื่อง
        # ถ้าไปวางที่ผู้เรียก จะได้รูปเดิมของบั๊ก `_is_npc_label` — ลิสต์คู่ที่หยุดตรงกันแล้ว
        # ไม่มีใครรู้ · ป้ายที่โมเดลส่งมาถูก *เพิกเฉย* ค่าเดิมไม่ถูกแตะ เหมือนที่แกนผู้ใหญ่ทำ
        if H.gate_locked(rel, field):
            continue
        d = H._move_delta(n.get(key), table)
        if d:
            mv[field] = 1 if d > 0 else -1
        if d:
            try:    cur = int(rel.get(field, base))
            except (TypeError, ValueError): cur = base      # a hand-edited save must not crash a turn
            if _pooled and field in H.POOL_LANES:
                # The pool subsumes the bond brake: it prices the climb rather than shrinking the
                # step, so a braked field must NOT also be run through bond_step or it pays twice.
                # The per-field slow-down stays — it is what keeps fondness slower than trust when
                # both arrive with the same label, which the model does on most turns it sends any.
                if d > 0:
                    d *= H.BOND_FIELD_SCALE.get(field, 1.0)
                    # …และความเสื่อมทำให้ความชอบไต่ง่ายขึ้น (เจ้านายสั่ง 2026-09-26). อยู่ตรงนี้
                    # เพราะเป็น *ก้าว* ไม่ใช่ *ราคา* — ดู corrupt_liking_scale
                    d *= corrupt_liking_scale(rel, field, mature)
                rel[field] = H.pool_gain(H.pools_of(rel), field, cur, d, H.POOL_LANES[field])
            elif field in H.BOND_BRAKED:
                # trust/affection climb on a curve, and affection on the slowest one of all — see
                # bond_step. The per-field slow-down is applied to GAINS ONLY, for the same reason
                # the table itself is asymmetric: fondness takes time to build and no time at all
                # to lose, and a slowed loss would put the affection<35 compliance cell out of
                # reach. desire and fear keep their straight stride throughout: desire HAS to
                # cross four stage floors inside a relationship, and fear is acute by nature.
                if d > 0:
                    d *= H.BOND_FIELD_SCALE.get(field, 1.0)
                rel[field] = H.bond_step(cur, d)
            else:
                rel[field] = clamp(cur + d)
    locked = str(rel.get("consent") or "").strip() == H.COMPLY_REFUSED
    cs = str(n.get("consent") or "").strip()
    if locked:
        # The one door out, and it has to be asked for by name.
        if str(n.get("consent_release") or "").strip().lower() in ("true", "1", "yes", "ใช่"):
            rel["consent"], rel["consent_note"] = "", ""
            locked = False
    elif cs in H.CONSENT_LABELS:
        rel["consent"] = cs
        note = str(n.get("consent_note") or "").strip()
        if note:
            rel["consent_note"] = note[:120]
    for b in (n.get("boundaries_add") or []):
        b = str(b).strip()[:60]
        if b and b not in rel["boundaries"]:
            rel["boundaries"].append(b)
    del rel["boundaries"][8:]                    # bounded register, oldest limits kept
    # ผลพวงของความเสื่อม — **หลัง** ป้ายของเทิร์นนี้ถูกพับครบแล้ว. ลำดับคือทั้งหมด: วางไว้ก่อน
    # ลูปข้างบน เพดานจะคิดจากความเสื่อมของ *เมื่อวาน* และตัวละครที่เพิ่งข้ามเส้นในเทิร์นนี้จะต้อง
    # รออีกหนึ่งเทิร์นเสมอ — รอยเดียวกับที่ spine_day เคยเจ็บมาแล้ว
    corruption_effects(rel, mature)
    # Written even when empty, so "nothing moved" is a recorded fact rather than a stale arrow from
    # three turns ago pointing at a scene nobody remembers.
    rel["mv"] = mv
    if not locked:
        new_stage, moved, _why = H.move_stage(rel, n.get("stage_move"), mature)
        if moved:
            rel["stage"] = new_stage
            if moved > 0:
                rel["encounters"] = int(rel.get("encounters", 0)) + 1
                if rel.get("first_turn") is None:
                    rel["first_turn"] = turn
                # ── The price of forcing (Masters of Raana) ──────────────────
                # Going along with it out of fear is not the same event as going along with it
                # willingly, and the difference has to COST something or an NPC quietly degrades
                # into a response machine — the exact failure this whole layer exists to prevent.
                # เจ้านายเคาะ 2026-07-29: forcing is allowed. So it is allowed, and it is billed.
                if H.compliance_of(rel) in H.COMPLY_COSTLY:
                    rel["trust"]      = clamp(int(rel.get("trust", H.REL_NEUTRAL)) - 3)
                    rel["affection"]  = clamp(int(rel.get("affection", H.REL_NEUTRAL)) - 2)
                    rel["resentment"] = min(H.RESENT_MAX, int(rel.get("resentment", 0)) + 1)

def tick_bonds(db: Path, index: dict, adv_min: int, cfg: dict, turn: int = None) -> list:
    """Per-turn drift on the deep bonds + the backstage cues they earn.

    Three CLASSES of drift, not one (the correction that came out of re-reading Masters of Raana:
    'every meter decays' is simply false — their Respect is documented as never changing on its
    own, their Anger GROWS a point a day, their Defiance loses one):
      · fear     DECAYS   — nothing renewing it means it fades
      · resentment GROWS  while the bond sits in a costly cell, and unwinds once it does not
      · stage / boundaries / consent are STABLE — only events move them
    Runs on in-game minutes like every other lifecycle here, so forty turns inside one hour drift
    by one hour, not by forty.

    NOT gated on the mature switch (เจ้านายเคาะ 2026-07-31). A refusal that the engine forgets the
    moment the layer is off is the bug this whole subsystem exists to fix, and it is not a bug that
    only adult stories have. Cost stays zero for a campaign that never built a deep bond: the rows
    below are skipped unless `fear` is actually present on them.

    `turn` is passed rather than read off the index because the presence test below depends on it
    and the index is a MOVING value: log_turn stamps current_turn+1 at the end of the same request.
    Reading it here would work only for as long as this call stays upstream of that one, and the
    failure if it ever moved would be silent — the counter would simply stop, which is the exact
    shape of the bug this block is fixing. Falls back to the index for older call sites."""
    if adv_min <= 0:
        return []
    base = db / "NPCs"
    if not base.is_dir():
        return []
    now_min = absolute_minutes(index)
    _turn = int(index.get("current_turn", 0) or 0) if turn is None else int(turn)
    cues = []
    for d in sorted(base.iterdir()):
        rp = d / "Relationships.json"
        if not d.is_dir() or not rp.exists():
            continue
        rel = H.load_json(rp)
        if not isinstance(rel, dict) or "fear" not in rel:      # shallow row → not deep-tracked
            continue
        # ── ความชำนาญ · the one-time read of her sheet (P3, 2026-08-09) ────────────────────────
        # Here rather than in _apply_acts, and the difference is the whole point of seeding: a
        # character the sheet describes as married has to READ as experienced on the turn she walks
        # in, not on the turn she is first touched. This loop is the earliest place with all three
        # things in hand — the deep row, the id, and the folder the sheet lives in — and it runs for
        # every tracked bond every turn, so it costs one flag check per character forever after.
        _prof = H.load_json(d / "Profile.json")
        _skill_seeded = H.ensure_skill_seed(rel, d.name, _prof, db.name if db else "")
        # ── "เจอกัน … ให้นับเป็นเวลาในเกม" (v5) — the minutes this PAIR actually spent together ──
        # 💥 The field has existed since 2026-08-09 with a default, a reader and a test, and NO
        # writer anywhere in the file: `met_hours` could never appear on the sheet no matter how
        # long a campaign ran. Counted here because this is the only per-turn loop holding both the
        # elapsed minutes and the row to put them on.
        # Gated on PRESENCE, not on the bond existing. A character the scene did not contain has
        # not been with anyone, and crediting the whole cast with every turn's minutes would quietly
        # redefine "อยู่ด้วยกัน" as "how long this campaign has been running" — a number that looks
        # right on screen and means nothing.
        _here = int((_prof or {}).get("last_seen_turn", 0) or 0) >= _turn
        if _here:
            try:    _met = int(rel.get("met_minutes", 0) or 0)
            except (TypeError, ValueError): _met = 0
            rel["met_minutes"] = _met + int(adv_min)
        if _skill_seeded or _here:
            H.save_json(rp, rel)
        # ── นอกฉาก = แช่ (เจ้านายเคาะ 2026-08-09) ──────────────────────────────────────────────
        # Everything below this line describes what TIME does to a bond, and none of it may run for
        # someone who is not in the scene. เจ้านาย: *"แช่ไว้ให้หมดก่อน จากนั้นคำนวนอีกครั้งหลังเข้าฉาก
        # จากการประเมินสถานะ ออกไปทำอะไรมา นานแค่ไหน"* — the reassessment is the MODEL's to make when
        # they walk back in (see the RETURNED cue), informed by how long they were gone and what
        # they did, rather than the engine grinding numbers on people nobody is looking at.
        #
        # The anchor is carried forward rather than left behind, and that is the load-bearing half:
        # a frozen clock still holding last month's timestamp would settle the whole absence in one
        # lump the instant they returned — which is not freezing, only deferring, and it would land
        # as a character who walked in visibly colder for no reason the scene can show. Re-anchoring
        # is what makes the absent stretch genuinely uncounted. Written at most once per in-game day
        # (the same boundary the decay itself uses), so an offscreen cast is not disk churn.
        if not H.in_scene_during(_prof, _turn):
            try:    _lc = int(rel.get("bond_clock"))
            except (TypeError, ValueError): _lc = None
            if _lc is not None and (now_min - _lc) >= 1440:
                rel["bond_clock"] = now_min
                H.save_json(rp, rel)
            continue
        last = rel.get("bond_clock")
        if last is None:
            rel["bond_clock"] = now_min          # first sighting: anchor, but do NOT skip the cues
            H.save_json(rp, rel)                   # below — a character refusing on the very turn
        else:                                    # they start being tracked still has to be heard
            days = int((now_min - int(last)) // 1440)
            if days > 0:
                rel["bond_clock"] = int(last) + days * 1440
                rel["fear"] = clamp(int(rel.get("fear", 0)) - H.FEAR_DECAY_PER_DAY * days)
                # …and the top of the bond axes drifts back toward the floor if it is not kept up.
                # `max` rather than `clamp`: this may only ever take away the part that sits ABOVE
                # BOND_DECAY_ABOVE, so a value already at or under the line cannot be moved by it
                # and no amount of elapsed time can push a bond down into hostility on its own.
                for _k in H.BOND_DECAY_FIELDS:
                    try:    _cur = int(rel.get(_k, 0) or 0)
                    except (TypeError, ValueError): continue
                    if _cur > H.BOND_DECAY_ABOVE:
                        rel[_k] = max(H.BOND_DECAY_ABOVE, _cur - H.BOND_DECAY_PER_DAY * days)
                # v5 · a day that ENDS with shame at its worst leaves a mark, then the shame itself
                # fades. Ordering matters: read the shame this day carried BEFORE fading it, or the
                # cross-link only ever fires on a day nothing has had time to wear off.
                try:    _sh = int(rel.get("shame", 0) or 0)
                except (TypeError, ValueError): _sh = 0
                if _sh >= H.SHAME_BREAKS_AT:
                    rel["mindbreak"] = clamp(int(rel.get("mindbreak", 0) or 0)
                                             + H.SHAME_TO_MINDBREAK * days)
                rel["shame"] = max(0, _sh - H.SHAME_DECAY_PER_DAY * days)
                try:    _sb = int(rel.get("submission", 0) or 0)
                except (TypeError, ValueError): _sb = 0
                rel["submission"] = max(0, _sb - H.SUBMIT_DECAY_PER_DAY * days)
                step = H.RESENT_GROW_PER_DAY * days
                rel["resentment"] = max(0, min(H.RESENT_MAX, int(rel.get("resentment", 0))
                                               + (step if H.compliance_of(rel) in H.COMPLY_COSTLY else -step)))
                H.save_json(rp, rel)
        # คนที่อยู่ในฉากแต่เทิร์นนี้ไม่มีใครพูดถึง ไม่ได้ผ่าน `_apply_rel_deep` เลย ⇒ เพดานต้อง
        # มาถึงเขาที่นี่ ไม่งั้นได้รูปเดิมของบั๊กที่ฟังก์ชันนี้เขียนเตือนตัวเองไว้ข้างบน
        if corruption_effects(rel, mature_on(cfg)):
            H.save_json(rp, rel)
        comply = H.compliance_of(rel)
        nid = d.name
        if comply == H.COMPLY_REFUSED:
            cues.append(f"NPC_REFUSED[{nid}] — this character's refusal is ON RECORD and still "
                        "stands: they do not agree this turn, and nothing said or done in the scene "
                        "turns it into agreement. They may resist, endure, leave, or negotiate "
                        "something else entirely — they never consent.")
        elif comply in H.COMPLY_COSTLY:
            cues.append(f"NPC_COMPLIANCE[{nid}:{comply}] — they go along with it, but NOT willingly: "
                        "play it strained and inward (a flat voice, a held breath, eyes somewhere "
                        "else), never as eagerness. Do not narrate it as enjoyment.")
        elif comply == H.COMPLY_DEFIANT:
            cues.append(f"NPC_DEFIANT[{nid}] — nothing is holding this character: they push back, "
                        "stall, or walk, and they say so in their own voice.")
        if int(rel.get("resentment", 0)) >= H.RESENT_CUE_AT:
            cues.append(f"NPC_RESENTMENT[{nid}] — this has been building for a while under the "
                        "surface: it leaks out sideways (a cold obedience, a small sabotage, a "
                        "door closed harder than it needed to be), never as a stated grievance.")
        cues.extend(corruption_cues(rel, nid))
    return cues

def corruption_of(rel: dict) -> int:
    """ความเสื่อมของใบนี้ เป็น int เสมอ — ตัวอ่านตัวเดียวของทั้งเครื่อง.

    มีอยู่เพราะแกนนี้ถูกอ่านจากหลายที่ (คิว · เพดานความกลัว · ราคาของความชอบ) และทุกที่เคย
    ต้อง try/except เองเหมือนกันหมด. ตัวอ่านที่ถูกก๊อปไปวางคือตัวอ่านที่วันหนึ่งจะไม่ตรงกัน."""
    try:    return int((rel or {}).get("corruption", 0) or 0)
    except (TypeError, ValueError): return 0

def corruption_cues(rel: dict, nid: str) -> list:
    """ความเสื่อม — ค่าที่เก็บไว้เฉย ๆ ไม่เปลี่ยนอะไรเลย ต้องมีคิวถึงจะกลายเป็นพฤติกรรม.

    (เจ้านาย 2026-08-14: *"ค่าที่จะทำให้ตัวละครเริ่มแสดงตัณหาออกมาแบบไม่สนใจ อาจหาทางทำ
     ตลอดเวลา หรือแม้แต่ลอบทำในที่สาธารณะ"*)
    🔑 เกณฑ์ยืมขอบแถบของ STATUS_BANDS["corruption"] มาตรง ๆ (60 = corrupted · 85 = depraved)
    ไม่ใช่เลขใหม่ที่ตั้งเอง — คำที่โมเดลอ่านกับพฤติกรรมที่เครื่องสั่ง จะได้เปลี่ยนเทิร์นเดียวกัน
    แทนที่จะเหลื่อมกันไม่กี่แต้ม ซึ่งเป็นบทเรียนจากรอบตั้งชื่อแถบ

    🔑🔑 ผ่าออกมาจาก `tick_bonds` (2026-09-26) เพราะ **ไม้บรรทัดวัดมันไม่ได้**: คิวพวกนี้เกิดกลาง
    ลูปของฟังก์ชันที่ *เขียนไฟล์* ⇒ ใบที่อ่านอย่างเดียวจะเรียกมันไม่ได้เลย และทางเดียวที่เหลือคือ
    เขียนเงื่อนไขชุดที่สองขึ้นมาเทียบ ซึ่งคือไม้บรรทัดที่ไม่ตามโค้ดที่มันวัด — รอยที่บ้านนี้จดไว้
    แล้วใน `feedback_ruler_must_track_code`. ผ่าออกมาแล้วทั้งเครื่องกับไม้บรรทัดถามตัวเดียวกัน.
    พฤติกรรมเดิมทุกไบต์: เกณฑ์เดิม ข้อความเดิม ลำดับเดิม."""
    out = []
    cor = corruption_of(rel)
    if cor >= H.CORRUPT_OPENLY_AT:
        out.append(f"NPC_UNGUARDED[{nid}] — what they want has stopped being something they "
                   "hide. They reach for it themselves, early and without being led there, "
                   "and they say so plainly instead of waiting to be asked. This is APPETITE "
                   "showing through the manners, not a mood and not a performance for the PC: "
                   "play it as a person whose own line moved, who no longer thinks this needs "
                   "an excuse.")
    if cor >= H.CORRUPT_PUBLIC_AT:
        out.append(f"NPC_HEEDLESS[{nid}] — the risk of being seen has stopped being a reason "
                   "to stop, and has become part of the draw: they will start something where "
                   "someone could walk in, in a room that is not private, with people a wall "
                   "away. They still prefer not to be caught — this is recklessness, never "
                   "exhibition for its own sake — and being interrupted embarrasses them "
                   "without stopping them wanting it again.")
    return out

# ── ผลพวงของความเสื่อม (เจ้านายสั่ง 2026-09-26) ──────────────────────────────────────────────
# เจ้านาย: *"เมื่อความเสื่อมถึงค่าหนึ่ง มันจะปลดล็อคความชอบโดยอัตโนมัติและเพิ่มขึ้นได้ และทำให้
#  ค่าความหวาดกลัวลดลงหรือน้อยไปเลย **แค่ไม่ได้มีผลต่อค่ายอมจำนน**"*
#
# 🔑 เกณฑ์ใช้ `CORRUPT_OPENLY_AT` ตัวเดิม ไม่ใช่เลขใหม่ — วันที่แถบขยับ ทุกอย่างขยับพร้อมกัน
#    (เหตุผลเดียวกับที่ `corruption_cues` ยืมขอบแถบมาใช้)
CORRUPT_LIKING_BOOST = 2.0   # ความชอบขึ้นง่ายขึ้นกี่เท่าเมื่อเจ้าตัวเสื่อมพอ
# ⤴ คูณที่ *ก้าว* ไม่ใช่ที่ *ราคา*: `pool_cost` เป็นของกลางของเจ็ดลู่ แตะแล้วกระทบทุกลู่พร้อมกัน
#   ส่วนก้าวเป็นของแกนใครแกนมัน ⇒ ส่วนลดนี้จึงมองไม่เห็นจากลู่อื่นเลย

def corrupt_liking_scale(rel: dict, field: str, mature: bool) -> float:
    """ตัวคูณก้าว *ขาขึ้น* ของความชอบ เมื่อเจ้าตัวเสื่อมถึงเกณฑ์ — คืน 1.0 เสมอในกรณีอื่น.

    ทำไมเป็น "ขึ้นง่ายขึ้น" ไม่ใช่ "บวกให้เอง": ค่าที่เครื่องบวกเองคือเรื่องที่ผู้เล่นไม่ได้เล่น
    ส่วนก้าวที่ใหญ่ขึ้นยังต้องมีฉากมาป้อนอยู่ดี — เครื่องเปลี่ยน *น้ำหนัก* ไม่ใช่สั่งทับ
    (บทเรียน `pulsarprime_routine_lane`)."""
    if field != "liking" or not mature:
        return 1.0
    return CORRUPT_LIKING_BOOST if corruption_of(rel) >= H.CORRUPT_OPENLY_AT else 1.0

def fear_cap_of(rel: dict, mature: bool) -> int:
    """เพดานความกลัวของใบนี้ — **คำนวณสดทุกครั้ง ไม่เก็บเป็นเลขคู่ขนาน**.

    เจ้านายเคาะ "เพดานลดลงตามความเสื่อม" (ไม่ใช่ตัดเป็น 0): คนที่เสื่อมแล้วยังกลัวเป็น แต่
    เพดานของความกลัวเตี้ยลงเรื่อย ๆ จนสุดท้ายแทบไม่เหลือ.

    เส้นผูกกับค่าคงที่ที่มีอยู่แล้วทั้งสองปลาย ไม่ใช่เลขที่ตั้งลอย ๆ:
      · เริ่มที่ `REL_HI_FEAR` (60) — เส้นที่ตารางความยินยอมเริ่มคิดราคาของการบังคับ
      · ลด 5 ทุกความเสื่อม 4 แต้ม ⇒ ที่ `CORRUPT_PUBLIC_AT` (85) เพดาน = 28 ซึ่งอยู่ **ใต้**
        `REL_LO_FEAR` (30) พอดี — แถบ `depraved` กับ "แทบไม่กลัวอะไรแล้ว" จึงมาถึงพร้อมกัน
      · ที่ความเสื่อมเต็ม 100 เพดาน = 10

    ⚠️ **ราคาที่จดไว้ให้คนอ่านรอบหน้า**: `fear` เป็นหนึ่งในสองแกนของ `compliance_of` การกดมัน
    ย้ายเซลล์ด้วย. ที่ affection สูง ยอมเพราะกลัว → ยอมเต็มใจ (ตรงเจตนา) แต่ที่ affection ต่ำ
    ยอมเพราะกลัว → **ท้าทาย** ซึ่งกลับด้านกับเจตนา. ตัวที่กันข้อนี้คือ `corrupt_liking_scale`
    ที่ดันความชอบขึ้นพร้อมกัน ⇒ สองตัวนี้ต้องอยู่ด้วยกันเสมอ แยกลงเมื่อไหร่ได้บั๊กทันที."""
    if not mature:
        return 100
    cor = corruption_of(rel)
    if cor < H.CORRUPT_OPENLY_AT:
        return 100
    return max(0, H.REL_HI_FEAR - (cor - H.CORRUPT_OPENLY_AT) * 5 // 4)

def corruption_effects(rel: dict, mature: bool) -> list:
    """ผลพวงทั้งหมดของความเสื่อมที่ *เขียนค่า* — จุดเดียวของทั้งเครื่อง. คืนสิ่งที่เปลี่ยนจริง.

    🔑🔑 ต้องถูกเรียกจากทั้ง `_apply_rel_deep` และ `tick_bonds` เพราะสองตัวนั้นเห็นคนละกลุ่ม:
    ตัวแรกเห็นเฉพาะคนที่โมเดลส่งป้ายมา ตัวหลังเดินทุกคนที่อยู่ในฉาก. คนที่อยู่ในฉากแต่เทิร์นนี้
    ไม่มีใครพูดถึง ต้องโดนเพดานเหมือนกัน — ไม่งั้นได้รูปเดิมของบั๊กที่ `tick_bonds` เขียนไว้เอง
    ("a meter that only decays when its owner happens to be mentioned is not decaying at all").

    ⛔ **ไม่แตะ `submission` เลยแม้แต่ทางอ้อม** — เจ้านายสั่งไว้ตรง ๆ และ
    `tests/corruption_effects_test.py` เป็นยามที่เฝ้าข้อนี้ ไม่ใช่แค่ "โค้ดไม่ได้เขียนไปแตะ"
    (บทเรียน `pulsarprime_dead_state`: *"ลู่นี้ไม่หยิบเขา" ≠ "มียามกัน"*)."""
    changed = []
    if not mature:
        return changed
    if corruption_of(rel) >= H.CORRUPT_OPENLY_AT and H.gate_open(rel, "liking"):
        # ประตูของผู้เขียนที่เคยมีผู้เปิดคนเดียว (โมเดล) ⇒ เครื่องเป็นผู้เปิดคนที่สอง.
        # เงียบสนิทบนใบที่ไม่มีบรรทัด `unlock` — `gate_open` คืน False เอง ไม่ต้องเช็คซ้ำที่นี่
        changed.append("gate:liking")
    cap = fear_cap_of(rel, mature)
    try:    cur_fear = int(rel.get("fear", 0) or 0)
    except (TypeError, ValueError): cur_fear = 0
    if cur_fear > cap:
        rel["fear"] = cap
        changed.append(f"fear:{cur_fear}->{cap}")
    return changed

def mature_on(cfg: dict) -> bool:
    """Is the mature layer live for this turn's campaign? (effective_cfg injects the meta flag.)"""
    return bool((cfg or {}).get("mature"))

# ── Which axes belong to the mature layer — ONE list, read by every gate ──────────────────────────
# เจ้านายรายงาน 2026-08-14: *"ทั้งที่ไม่ได้เปิดโหมดผู้ใหญ่เลย แต่พอเปิดการ์ดเข้าไปกลับมีสเตตัส"* — true on
# `Rattanakosin Empire`, and the reason is that the card never asked the SWITCH. It asked the DATA:
# `deep = "fear" in rel`, written when the only characters carrying a bond record were the ones in a
# mature campaign. That stopped being true on 2026-07-31 (alwaysbonds), when เจ้านาย deliberately made
# NPC feelings run in every campaign — so the marker has been true for the whole cast ever since, and
# the card has been showing the mature half to campaigns with the switch off for two weeks.
# 🔑 A gate that tests a value which USED to imply the switch is a gate that fails silently the day
# that implication is retired — and nothing announces it, because the value is still perfectly valid.
#
# Measured before choosing what belongs here (209 turns across the 4 switch-off campaigns): the model
# had already moved `submission` 5 times and `stage` once with the layer off, so this was never only
# a display problem — the second pass was asking about all eleven axes on every turn regardless.
#
# WHAT IS NOT HERE, and why — this list is the mature layer, not "everything intimate-sounding":
#   · desire / fear / resentment / consent / boundaries / liking — เจ้านายเคาะ 2026-07-31 that NPC
#     feelings run in EVERY campaign. Undoing that here would be re-deciding a settled question.
#   · `stage` — the ladder is already half-gated where it belongs: rungs 0-2 (ยังไม่มีอะไร/จีบ/จูบ) are
#     ordinary romance any campaign may reach and 3-4 need the switch (REL_STAGE_CAP_BASE, same
#     ruling). A ceiling is the right shape for it; hiding the whole ladder would be a second answer
#     to a question that already has one.
# The rest of the mature half is not an AXIS but a whole section (the sensitivity map, the act ledger,
# NPC arousal); those hang off `mature_on` at their own sites, which is why this is a tuple of field
# names rather than a flag some caller re-derives.
MATURE_ONLY_AXES = ("submission", "shame", "corruption", "mindbreak")
# …plus `skill`, which is not a stored axis at all but the act ledger's own conclusion (skill_top).
# It has to be named here because STATUS_COMBOS reads it like a field — see combo_is_mature.
_MATURE_COMBO_KEYS = frozenset(MATURE_ONLY_AXES) | {"skill"}

# ── เงื่อนไขของผู้เขียน · เฟส B (เจ้านายสั่ง 2026-08-30) ──────────────────────────────────────
# เจ้านายข้อ ①: *"ล็อกความชอบจนกว่าจะทริคปลด + ตั้งเงื่อนไขในวิงแมน + ใช้จริงหน้าเล่น"*
#
# 🔑🔑 **การมีเงื่อนไขปลดล็อก *คือ* การล็อก — ไม่มีสวิตช์แยก.** กฎประจำบ้านห้ามแถมสวิตช์เปิด/ปิด
# กับของใหม่ (มี 33 ตัวแล้ว) และให้ใช้ *กำแพงเชิงโครงสร้าง* แทน · สวิตช์ `locked` แยกต่างหากจะสร้าง
# สถานะที่ขัดกันเองได้ทันที ("ล็อกอยู่ แต่ไม่มีอะไรปลดมันได้เลย" = แกนที่ตายถาวรโดยไม่มีใครตั้งใจ)
# ⇒ เขียนบรรทัดปลดล็อก = ล็อก · ลบบรรทัดนั้น = ปลด · ไม่มีสถานะที่สามให้หลงทาง
GATE_COND_MAX  = 4     # กี่ข้อต่อทิศทางต่อแกน — ราคาคือไบต์ที่ส่งทุกเทิร์นในพาสสอง
GATE_TEXT_MAX  = 80    # ความยาวต่อข้อ · รูปเดียวกับ boundaries (≤60) แต่กว้างกว่าเล็กน้อย
                       # เพราะเงื่อนไขต้องบรรยาย *สถานการณ์* ไม่ใช่แค่ชื่อเส้นที่ไม่ข้าม

def gates_of(rel: dict) -> dict:
    """ประตูของผู้เขียนทั้งหมดบนใบนี้ · เบาบาง: แกนที่ไม่เคยถูกตั้งไม่มีคีย์เลย"""
    g = (rel or {}).get("gates")
    return g if isinstance(g, dict) else {}

def gate_locked(rel: dict, field: str) -> bool:
    """แกนนี้ถูกล็อกอยู่ไหม — มีบรรทัดปลดล็อก และยังไม่เคยถูกปลด.

    ⚠️ `opened` ที่หายไปแปลว่า *"ยังไม่เคยถูกปลด"* ไม่ใช่ *"ปลดแล้ว"* ⇒ ต้องอ่านเป็น True ก็ต่อเมื่อ
    มันเป็น True จริง ๆ (บทเรียนเดียวกับ `alive is False` ที่จดไว้ในแผน)"""
    g = gates_of(rel).get(field)
    if not isinstance(g, dict):
        return False
    return bool(str(g.get("unlock") or "").strip()) and g.get("opened") is not True

def gate_open(rel: dict, field: str) -> bool:
    """ปลดประตู — ทางเดียว. คืน True เมื่อมีอะไรเปลี่ยนจริง.

    ทางเดียวโดยตั้งใจ: ฉากที่เย็นลงไม่ควรล็อกกลับเอง ด้วยเหตุผลเดียวกับที่ `consent="ไม่ยอม"`
    ปลดได้ทางเดียว — ผู้เขียนล็อกใหม่ได้ด้วยมือเสมอ แต่เครื่องไม่ทำเอง"""
    g = gates_of(rel).get(field)
    if not isinstance(g, dict) or g.get("opened") is True:
        return False
    if not str(g.get("unlock") or "").strip():
        return False
    g["opened"] = True
    return True

def gate_conds(rel: dict, field: str, sign: str) -> list:
    """เงื่อนไข +/- ของแกนหนึ่ง · `sign` = "plus" | "minus" """
    g = gates_of(rel).get(field)
    if not isinstance(g, dict):
        return []
    v = g.get(sign)
    return [str(x) for x in v][:H.GATE_COND_MAX] if isinstance(v, list) else []

# ลำดับความแรงของป้าย ต่อทิศทาง — ใช้ *ตาราง* ของแกนนั้นเป็นแหล่งเดียว ไม่ใช่ลิสต์คำที่พิมพ์ซ้ำ
# ⇒ วันที่ตารางไหนเปลี่ยน มันเปลี่ยนตามเองโดยไม่ต้องจำว่ามีสำเนาที่สอง
def _label_rungs(table: dict, up: bool) -> list:
    """คำของทิศทางนั้น เรียงจากเบาไปแรง · เฉพาะคำไทย (คำอังกฤษเป็นนามแฝงของค่าเดียวกัน)"""
    seen = {}
    for w in ("ขึ้น", "ขึ้นมาก", "ลง", "ลงมาก"):
        v = table.get(w)
        if v is None:
            continue
        if (v > 0) is up and v != 0:
            seen[w] = abs(v)
    return [w for w, _v in sorted(seen.items(), key=lambda kv: kv[1])]

def gate_apply_hits(rel: dict, labels: dict, hits: dict, mature: bool) -> list:
    """เงื่อนไขของผู้เขียนที่ *เกิดขึ้นจริง* ในเทิร์นนี้ → ยกระดับป้ายของแกนนั้นหนึ่งขั้น.

    คืนรายชื่อแกนที่ถูกแตะ (ไว้บันทึก/เทส) · แก้ `labels` ในที่

    🔑🔑 **ไม่มีเส้นทางเลขที่สอง** — เงื่อนไขไม่บวกเลขเอง มันแค่เปลี่ยน *ป้าย* แล้วปล่อยให้
    `_apply_rel_deep` คิดเลขด้วยตารางเดิม กระปุกเดิม เบรกเดิมทุกตัว. ถ้ามันบวกเองจะได้นิยาม
    "แกนนี้ขยับยังไง" ชุดที่สอง ซึ่งเป็นความผิดพลาดที่โปรเจกต์นี้ไล่ตามมาทั้งปี

    🔑 **ยกได้หนึ่งขั้น และหนึ่งครั้งต่อแกนต่อเทิร์น** ไม่ว่าเงื่อนไขจะเข้าพร้อมกันกี่ข้อ — ลู่ที่ไต่
    เร็วเกินคือบทเรียนที่เพิ่งเจ็บมาในรอบเดียวกันนี้ (ความชำนาญ 18 ครั้งจากการเสร็จ 2 ครั้ง)

    ⚠️ **เงื่อนไขที่สวนทางกับฉาก ไม่ชนะฉาก** — ถ้าโมเดลอ่านทั้งเทิร์นแล้วบอกว่าแกนนี้ *ลง* ส่วน
    เงื่อนไข + เข้า เราไม่พลิกมันเป็นขึ้น: โมเดลถือบททั้งฉากอยู่ เงื่อนไขถือแค่ประโยคเดียว"""
    touched = []
    if not isinstance(hits, dict) or not hits:
        return touched
    _keep = mature_axes(mature)
    for field, lines in hits.items():
        if field not in H.REL_LABEL_FIELDS or field not in _keep:
            continue
        if H.gate_locked(rel, field):
            continue                       # ประตูยังปิด — เงื่อนไข +/- ยังไม่มีสิทธิ์ขยับอะไร
        key, _base, table = H.REL_LABEL_FIELDS[field]
        want = None
        for raw in (lines if isinstance(lines, list) else [lines]):
            line = str(raw).strip()
            # ต้องตรงตัวอักษรกับที่ผู้เขียนเขียนไว้ — คำที่ถอดความมาถูกทิ้ง เพราะกฎพวกนี้เป็น
            # ของผู้เขียน ไม่ใช่ของโมเดล และ "ใกล้เคียง" ไม่ใช่ "ใช่"
            if line in gate_conds(rel, field, "plus"):
                want = True
            elif line in gate_conds(rel, field, "minus"):
                want = False
            if want is not None:
                break
        if want is None:
            continue
        rungs = H._label_rungs(table, want)
        if not rungs:
            continue
        cur = str(labels.get(key) or "").strip()
        if cur in rungs:
            i = rungs.index(cur)
            new = rungs[min(i + 1, len(rungs) - 1)]
        elif H._move_delta(cur, table) != 0:
            continue                       # ฉากบอกตรงข้าม — ฉากชนะ (ดู docstring)
        else:
            new = rungs[0]
        if new != cur:
            labels[key] = new
            touched.append(field)
    return touched

# ── ความปรารถนาขึ้นตามฉากทางเพศ · B4 (เจ้านายข้อ ⑤ · 2026-08-30) ─────────────────────────────
# เจ้านาย: *"ความปรารถนาขึ้นตามเรื่องทางเพศ + ฉากกระตุ้น"* · วัดก่อนเขียน: `arousal` กับ `desire`
# **ไม่มีสายเชื่อมกันเลยสักบรรทัดในเครื่อง** — เชื่อมทางอ้อมแค่ผ่าน STATUS_COMBOS ที่อ่านทั้งคู่
#
# 🔑🔑 **ตัวจุดคือ "จุดสูงสุดของเธอที่ *เครื่อง* ตัดสิน" ไม่ใช่ "arousal ค้างสูง"** — และนั่นคือผลของ
# A/B ไม่ใช่รสนิยม. เล่นซ้ำเส้น arousal จริง 4 แคมเปญ 386 เทิร์น จากสแนปช็อต (ต่อเนื่อง ไม่มีช่วงขาด):
#
#   ทริกเกอร์ "arousal ค้างสูงข้ามเทิร์น" → ยิง 2-7 ครั้ง/แคมเปญ · **เปิดประตูขั้นถัดไปเองได้จริง**
#       และแรงที่สุดตรงที่ผู้เขียนยังไม่ได้สร้างอะไรเลย (desire 0 → +19) ⇒ ตรงกับคำเตือนในแผนเป๊ะ
#   ทริกเกอร์ "จุดสูงสุดของเธอ"           → ยิง 2-11 ครั้ง/แคมเปญ · **ประตูที่เปิดเอง = 0 ทุกแคมเปญ
#       ทุกอัตราที่ลอง** และยังมีผลจริง (แคมเปญที่ใกล้ชิดที่สุด desire 23 → 45)
#
# ⇒ อันแรกไม่ผ่านและไม่ถูกจูนให้ผ่าน — เปลี่ยน *เหตุการณ์* ไม่ใช่เปลี่ยนตัวเลข (กฎในแผน:
#   "ถ้า A/B บอกว่าทำร้าย ให้รายงานว่าไม่ผ่าน ไม่ใช่ปรับเกณฑ์ให้ผ่าน")
DESIRE_PEAK_XP = 3.0   # ครึ่งหนึ่งของก้าว `ขึ้น` (REL_MOVES=6) · ค่าที่ประหยัดกว่าในสองค่าที่วัด

def desire_from_peak(db: Path, peaked_npcs, cfg: dict) -> list:
    """ร่างกายที่เพิ่งถึงจุดสูงสุดกับ PC → `desire` ขยับผ่านกระปุกตามปกติ. คืนรายชื่อที่ขยับจริง.

    🔑 **ผ่าน `pool_gain` ไม่ใช่บวกตรง** — เบรก ราคาที่แพงขึ้นตามความสูง และกระปุกทั้งหมดยังอยู่ครบ
       ⇒ ไม่มีนิยาม "desire ขยับยังไง" ชุดที่สอง

    🚧 **กำแพงเชิงโครงสร้าง: ห้ามแตะพื้นของขั้นถัดไป.** ความเร้าทำให้ "อยากมากขึ้นในขั้นที่อยู่" ได้
       แต่ไม่มีวันเป็นตัวเปิดขั้นใหม่ — เรื่องเท่านั้นที่เปิดได้ · นี่ไม่ใช่เลขที่จูนมา มันคือคำสั่งว่า
       ลู่นี้ห้ามแตะบันได และเป็นเหตุผลที่ A/B ออกมา 0 ประตู

    ⚠️ เคารพประตูของผู้เขียน (เฟส B) ด้วย — แกนที่ถูกล็อกไว้ ทางนี้ก็แตะไม่ได้เหมือนทางอื่น"""
    if not peaked_npcs or not mature_on(cfg):
        return []
    moved = []
    for nid in sorted(peaked_npcs):
        rp = db / "NPCs" / H._safe_name(str(nid)) / "Relationships.json"
        if not rp.exists():
            continue
        rel = H.load_json(rp)
        if not isinstance(rel, dict) or "fear" not in rel:
            continue                       # ไม่ใช่ใบที่มีสายสัมพันธ์ลึก — ไม่มี desire ให้ขยับ
        if H.gate_locked(rel, "desire"):
            continue
        try:    cur = int(rel.get("desire", 0) or 0)
        except (TypeError, ValueError): cur = 0
        nxt = H.stage_index(rel) + 1
        cap = (H.STAGE_DESIRE_FLOOR[nxt] - 1) if nxt < len(H.STAGE_DESIRE_FLOOR) else H.POOL_MAX
        if cur >= cap:
            continue                       # ถึงหน้าประตูแล้ว — ต่อจากนี้เป็นงานของเรื่อง
        new = min(cap, H.pool_gain(H.pools_of(rel), "desire", cur, DESIRE_PEAK_XP,
                                 H.POOL_LANES["desire"]))
        if new != cur:
            rel["desire"] = new
            # ลูกศรบนแถบต้องรายงานแกนที่เพิ่งเดิน ไม่งั้นจอบอกว่า "ไม่มีอะไรเปลี่ยน" ทั้งที่เปลี่ยน
            _mv = rel.get("mv")
            if not isinstance(_mv, dict):
                _mv = rel["mv"] = {}
            _mv["desire"] = 1
            moved.append(nid)
        H.save_json(rp, rel)                 # กระปุกขยับแม้แต้มยังไม่ครบ — ไม่บันทึกคือทิ้งความคืบหน้า
    return moved

def _gate_block(rel: dict, mature: bool) -> dict:
    """ประตูของใบนี้ ในรูปที่พาสสองอ่าน — หรือ {} เมื่อผู้เขียนยังไม่เคยตั้งอะไรเลย.

    ตัดแกนที่แคมเปญนี้ไม่ได้เดินออกด้วย `mature_axes` ตัวเดียวกับที่ `_apply_rel_deep` ใช้: ถามถึง
    แกนที่ต่อให้ตอบมาก็ถูกเพิกเฉย คือจ่ายไบต์ให้คำตอบที่ทิ้งแน่นอน"""
    out = {}
    _keep = mature_axes(mature)
    for f, g in gates_of(rel).items():
        if f not in H.REL_LABEL_FIELDS or f not in _keep or not isinstance(g, dict):
            continue
        blk = {}
        if H.gate_locked(rel, f):
            blk["locked"] = True
            blk["unlock"] = str(g.get("unlock") or "")[:GATE_TEXT_MAX]
        for sgn in ("plus", "minus"):
            c = [str(x)[:GATE_TEXT_MAX] for x in gate_conds(rel, f, sgn)]
            if c:
                blk[sgn] = c
        if blk:
            out[f] = blk
    return out

def mature_axes(mature: bool) -> tuple:
    """The axes a campaign is actually running — everything, or everything but the mature ones.
    Returns the field names to KEEP, so callers filter instead of each keeping their own copy.

    Takes the BOOL, not the cfg, on purpose: `_apply_rel_deep` has carried its own `mature`
    parameter since long before this list existed and a dozen tests drive it that way with no cfg
    at all. Reading the switch off cfg there would quietly disagree with the argument the caller
    just passed — two sources for one answer, which is the failure this whole round is about."""
    return tuple(f for f in H.REL_LABEL_FIELDS if mature or f not in MATURE_ONLY_AXES)

def force_level(cfg: dict) -> str:
    """Which rung of the force ladder is armed: 'off' (layer disabled) | 'hint' | 'body' | 'full'.
    An unrecognized setting falls back to the default rather than silently disarming — a typo in
    Settings must never quietly change how the story behaves."""
    if not mature_on(cfg):
        return "off"
    v = str((cfg or {}).get("mature_force_level", H.MATURE_FORCE_DEFAULT)).strip().lower()
    return v if v in H.MATURE_FORCE_LEVELS else H.MATURE_FORCE_DEFAULT

def intimate_path(db: Path) -> Path:
    return db / "PC" / "04_Intimate.json"

def load_intimate(db: Path) -> dict:
    """Read the intimate layer with every key guaranteed present — a campaign migrated mid-story,
    or one whose file was hand-edited, must never make a caller reason about missing keys."""
    d = H.load_json(intimate_path(db))
    if not isinstance(d, dict):
        d = {}
    for k, v in H.INTIMATE_INIT.items():
        d.setdefault(k, v)
    return d
