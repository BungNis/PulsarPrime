"""v2 2.6 · the three layers, for the Auditor and the Narrator.

    A  core · rule/label list · world · cards     — changes only when the author edits or a new person
                                                     first enters (appended, never inserted: a new order
                                                     = full price, pulsarprime_canon_order_cost)
    B  place · details · recall (append-only)      — changes when the scene changes
       history (the live window, appended at the end)
    C  time · plan · state as words · forbid · player line   — every turn
No nonce, wall-clock time or random value may reach A or B (phase 0 rule ⑤): tests build the prompt
twice from one state and compare A+B byte for byte.
"""
import hashlib
import json
import re
from pathlib import Path

from ..beat import registry as REG
from .. import circle as CIRCLE
from .. import sneak as SNEAK
from .. import scene as S
from .. import persontext as PT
from ..scene import read
from .. import tiers as TI
from .. import cutaway as CUT
from .. import peakcatch as PEAKCATCH                  # PEAKCATCH 12-07

PROMPTS = Path(__file__).resolve().parents[3] / "Prompts" / "v2"
DAYPART_TH = (("กลางดึก", 0), ("ใกล้รุ่ง", 240), ("เช้า", 360), ("สาย", 540), ("เที่ยง", 690),
              ("บ่าย", 780), ("เย็น", 1020), ("ค่ำ", 1140), ("ดึก", 1320))
TAIL_CH = 700
# Whose body words a model hears. NPCs are walked by the calculator, but nothing feeds them yet — no
# meals, no sleep, no routine (that is phase 5) — so after a time skip every NPC read "asleep, dehydrated,
# starving" while standing in the scene (first real run, T20). Words that contradict the scene are worse
# than none: until an NPC's needs have a feeder, only the PC's are said.
BODY_SHOWN = ("pc",)             # STATEALL 12-03: the status lines name everyone in the scene (shown_ids) — kept for turn.py FORCED


# LORDFIX 12-29 · asked three times for its verdict, the council three times answered with a question (เจ้าเมืองน้อย T18)
# (as a rule in words it was ignored 1 of 1; as a key the answer must carry, see verdict.py)
from ..verdict import ASK as VERDICT_ASK
from ..worldline import ask as worldline_ask            # WORLDLINE 12-29


def named_line(tc) -> str:
    from .. import whois as WHO
    return WHO.line(tc)


def real_line(tc) -> str:
    from .. import realfolk as RF
    return RF.planner_line(tc)


def far_line(tc) -> str:
    from .. import farplace as FAR
    return FAR.NOTE if FAR.enabled(tc.save, tc.now_min) else ""


def shown_ids(tc, after=False) -> list:
    """STATEALL · whose body the status line may name: the PC + everyone present (STATUSCORE §4 · NARALEAD: both cores)."""
    return ["pc"] + [a for a in (tc.present_after if after else tc.present) if a != "pc"]


def core(kind: str) -> str:
    return (PROMPTS / kind / "core.txt").read_text(encoding="utf-8").strip()


_LAYER_CACHE = {}


def layer(name: str) -> str:
    return (PROMPTS / "Narrator" / f"{name}.txt").read_text(encoding="utf-8").strip()


def sound_spelling() -> str:
    """HISTSOUND 12-21 · the long spelling guide, read once; sent only on turns whose budget offers a sound (sound_directive)."""
    if "sound_spelling" not in _LAYER_CACHE:
        _LAYER_CACHE["sound_spelling"] = layer("sound_spelling")
    return _LAYER_CACHE["sound_spelling"]


def inner_voice_on(save) -> bool:
    """W12 · the author's box "ความคิดในใจ" (Meta.inner_voice) — on or off with the mature layer either way (เจ้านาย 10-10)."""
    return (save.meta or {}).get("inner_voice") is True


def narrator_core(save) -> str:
    """W12 (10-10) · v1's three narration layers, brought into v2 (the v2 Narrator read core.txt alone and lost them):
    sound.txt (v1 Core/62_sound — every campaign) · voice.txt (v1 Mature/48_voice — mature only) · inner_voice.txt
    (v1 Mature/49_inner_voice — the author's box). All static text in the first system message, so the prompt cache
    keeps them: the prefix changes only on the day a switch is flipped."""
    from .. import intim as IN
    parts = [core("Narrator"), layer("craft"), layer("sound")]      # V1IN A3 · v1's HOW rules (craft.NOTES.md: lifted · cut)
    if IN.mature(save):
        parts.append(layer("voice"))
        parts.append(layer("mature"))                  # W22 · v1 Mature/00_mature + 46 [PEAK] + 47 NPC body, static (cached)
    else:                                              # CARDSTANDARD C2 · K8 — the card's intimate side still rides; written at
        parts.append(layer("service"))                 # fan-service level (adults only · cut away before explicit)
    if inner_voice_on(save):
        parts.append(layer("inner_voice"))
    return "\n".join(parts)


def daypart(minute_of_day: int) -> str:
    word = DAYPART_TH[0][0]
    for w, m in DAYPART_TH:
        if minute_of_day >= m:
            word = w
    return word


def time_line(t_min: int) -> str:
    day, m = divmod(int(t_min), 1440)
    return f"วันที่ {day + 1} ของเรื่อง · {m // 60:02d}:{m % 60:02d} ({daypart(m)})"


# ── cards ───────────────────────────────────────────────────────────────────────────────────────
def _looks(d: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in (d or {}).items() if v)


def short(save, aid: str, real: bool = False) -> str:
    """5.10 · a background extra in a few words: the role (the alias first — what a stranger is called by), and the
    real name only for the Auditor."""
    c = save.actors.get(aid) or {}
    role = c.get("alias") or c.get("role") or ""
    return (f"{c.get('name') or aid}({role})" if role else (c.get("name") or aid)) if real else (role or "ผู้คน")


# SPLIT ⇢ web/v2/prompt/part_world.py · Cards, places, realm, plot, marks, travel
from web.v2.prompt.part_world import (
    AHEAD_MAX, DRIVE_TAG, FACE_TH, MARK_DIRECTIVE, _counterpart, _g5b_facts, _g5b_notes, _leaves_at, _live_bits, _marks_here,
    affinity_of, ahead_narr, appetite_of, card, drive_narr, drive_of, due_block, face_block, habit_of,
    live_card_block, locked_details, mark_line, moment_line, normal_face_words, permanent, place_card, plot_block,
    powers_block, realm_block, realm_events_line, substance_directive, substance_of, town_words, travel_line,
    watch_block, world_block,
)


# SPLIT ⇢ web/v2/prompt/part_recap.py · Skeleton, relations, mood, history tail, counts
from web.v2.prompt.part_recap import (
    GEN_OPEN_HEAD, GEN_PART_TH, RECALL_ASK, _last_sentence, counts_line, gen_block, gen_skeleton, history_tail,
    last_turn_line, marks_brief, mess_line, mood_line, recap_block, rel_block,
)


# ── Auditor ─────────────────────────────────────────────────────────────────────────────────────
SHIP_TO_MAX = 10


def ship_bit(save, here) -> str:
    """SHIPPLAY 12-27 · only aboard the PC's own ship: how the plan says that the ship goes somewhere."""
    from .. import atlas
    ship = atlas.own_ship(save, here)
    if not ship:
        return ""
    dock = (save.places.get(ship) or {}).get("parent")
    far = [(m, q) for q, m in atlas.reach(save, dock or ship, gates=False).items() if atlas.pc_knows_place(save, q)]
    to = [q for _m, q in sorted(far) if atlas.ship_goes(save, here, q)][:SHIP_TO_MAX]
    return (f" · aboard the PC's own ship {ship}={save.place_name(ship)}" + (f", which lies at {dock}={save.place_name(dock)}" if dock else "")
            + ". When the player flies/takes the ship to a place this turn: ev.always MUST carry one move label of pc `to` that place's id, and "
            "pc_at = the room aboard they are in (the ship goes there with everyone in it; no label = the ship has not left)."
            + (" Places it can go: " + " · ".join(f"{q}={save.place_name(q)}" for q in to) if to else ""))


def auditor_messages(tc) -> tuple:
    save = tc.save
    # 5A.1 · the cached layer carries the PC + MAIN people only (v1 sent every card, no ceiling — the cost grew with
    # the cast); anyone else rides in B while they are here or next door.
    # 5.10 · next door: only main/support get a card (an extra next door is a name in [ELIGIBLE]) · an extra HERE is one
    # short line in [EXTRAS HERE] — either way the cast can still name them
    tr = TI.tiers(save)
    cards, extras = TI.crowd(save, list(tc.present))
    ros = TI.roster(save, here_ids=cards + [a for a in tc.eligible if tr.get(a) != "extra"])
    from .. import emo as EMO, rel as REL
    from .. import intim as IN
    relev = " · ".join(f"{e['id']}={e['th']}" for e in REL.table()["events"]
                       if not e.get("machine") and (IN.mature(save) or not e.get("mature")))
    day0 = (tc.now_min // 1440) * 1440               # W18 · the drive on a card asks adult() — a day, so the cache holds
    A = "\n".join(x for x in [core("Auditor").replace("{LABELS}", REG.prompt_section(REG.for_campaign(save), mature=IN.mature(save)) + _g5b_notes(save))
                   .replace("{EMO}", "|".join(EMO.ids())).replace("{RELEV}", relev),
                   hearts_line(save),                                                                       # GROW B
                   (PROMPTS / "Auditor" / "appetite.txt").read_text(encoding="utf-8").strip() if IN.mature(save) else "",  # W18
                   AROUSAL_READ if IN.mature(save) else "",                                                # COST 12-27 · fixed words belong in the cached part, the pointer stays in C
                   world_block(save),
                   realm_events_line(save),
                   "[PEOPLE]\n" + "\n".join(card(save, a, "auditor", day0, tc.now_after, live=False) for a in ["pc"] + ros["A"]),
                   "[SECRETS]\n" + ("\n".join(f"- {s['id']}: {s['about']} (known by {','.join(s.get('known_by') or [])})"
                                                for s in save.secrets) or "-"),
                   recap_block(tc, "auditor"),                   # PLAYAID R · frozen recap (changes once per 5 turns)
                   spine_of(tc, "auditor")[0]] if x)            # V1IN A5 · last in A: its bytes move once a chapter
    # The recent-history tail changes EVERY turn, so it rides in C: measured on the first A/B runs, with it
    # in B the Auditor's A+B prefix never repeated once in 29 turns — B has to be what changes per SCENE.
    # phase 4 4.10 · things + skills ride at the END of B: they change when a thing moves, so only the tail of the
    # per-scene prefix is lost then, never the place card before it.
    # COST 11-11 · recall is chosen fresh EVERY turn (6 snippets); inside B it made A+B repeat 7/107 turns
    # (v2_blocks prefix_hash), so the whole scene prefix after it missed on every call. It rides at the end of C now.
    here_cards = ("[PEOPLE HERE]\n" + "\n".join(card(save, a, "auditor", day0, tc.now_after, live=False) for a in ros["B"])) if ros["B"] else ""
    if extras:
        here_cards += ("\n" if here_cards else "") + "[EXTRAS HERE] " + ", ".join(f"{a}={short(save, a, real=True)}" for a in extras)
    B = "\n".join(x for x in (place_card(save, tc.here), _g5b_facts(save, tc.here, "auditor"), here_cards, getattr(tc, "build_text", ""),  # V1IN A2
                              items_block(tc), skills_block(tc),
                              rel_block(save, tc.present, tc.now_min, "auditor")) if x)
    opens = []
    for owner in [f"place:{tc.here}", "pc"] + cards:   # 5.10 · not next door, not the background: a fill is for the prose
        sl = save.open_slots(owner)
        if sl:
            opens.append(f"{owner}: {','.join(sl)}")
    told = getattr(tc, "told", None) or tc.words      # STATEALL · out of band only · nobody = no line (ปกติ = เงียบ)
    status = [f"{save.name(a)}: {', '.join(w for _l, w in told.get(a, []))}" for a in shown_ids(tc) if told.get(a)]
    C = "\n".join(x for x in [
        spine_of(tc, "auditor")[1],
        history_tail(tc.history, tc.auditor_hist_n, save, full_n=2)
        + ("\n" + last_turn_line(tc) if last_turn_line(tc) else ""),      # CLARITY5 C5 · what this turn answers
        f"[NOW] {time_line(tc.now_min)}" + climate_bit(save, tc.here, tc.now_min)
        + (f" · the player's time skip already moved the clock {tc.skip_min} min" if tc.skip_min else ""),
        f"[HERE] {tc.here}={save.place_name(tc.here)} (where the GAME has the PC — pc_at says where the story has them)" + ship_bit(save, tc.here),
        "[PRESENT] " + (", ".join(f"{a}={save.name(a)}" for a in tc.present) or "nobody but the PC"),
        live_card_block(save, ["pc"] + ros["A"] + ros["B"], "auditor", day0, tc.now_after),   # COST2 · the tail
        face_block(save, list(tc.present), tc.now_min),   # CARDSTANDARD C2 · the face toward whom they are with
        cut_auditor(tc),                               # CUTAWAY CV4 · the camera is with someone else
        "[ELIGIBLE] " + (", ".join(eligible_line(tc, a) for a in tc.eligible) or "-"),
        away_line(tc),                                 # 10-20 AWAY · out on an errand: when they can be back
        solo_line(tc),                                 # PEEK · their own hand going in another room: not an entrant
        "[ELSEWHERE] " + (", ".join(f"{a}@{save.where(a)}" for a in save.npcs() if a not in tc.present and a not in tc.eligible
                                    and tr.get(a) in TI.table(save.db)["elsewhere_tiers"]) or "-"),
        real_line(tc),                                 # REALFOLK 12-30 · a real person met last turn who has no card yet
        named_line(tc),                                # LORDFIX 12-29 · whom the player's line names, somewhere else, with a card
        travel_line(tc),
        realm_block(tc),
        powers_block(tc),
        due_block(tc),
        plot_block(tc),
        "[OPEN] " + (" · ".join(opens) or "-"),
        "" if away(tc) or not status else "[STATE] " + " · ".join(status),
        mood_line(save, tc.present, tc.now_min, ids=True),
        mind_block(tc),
        knows_block(tc),
        offered_line(tc),                              # LIVINGWORLD W3 · the news the Narrator could use last turn (for `tell`)
        quest_line(tc),                                # QUEST Q2 · open job offers (only here, never in the cached part)
        intimacy_block(tc),
        SNEAK.bedside_line(tc),                        # TRUEHEART 12-27 ง1 · a lover wakes the PC, never uses the sleep
        CIRCLE.auditor_block(tc),                      # TRUEHEART 12-27 · agreements, hurts, who is what to whom, a scene of several
        talk_now(tc),                                  # NARRDETAIL · an intimate turn still has talk in it
        positions_block(tc),                           # POSES · only in an intimate stretch
        names_block(tc),
        body_block(tc, scene_ids(tc, tc.present), truth=True, now=tc.now_min),
        dress_block(tc, scene_ids(tc, tc.present), "auditor"),
        ASLEEP_AUDITOR.replace("{pc}", save.name("pc")) if getattr(tc, "asleep_turn", False) else "",   # SNEAK SN5
        CARRY_AUDITOR.replace("{pc}", save.name("pc")) if getattr(tc, "carry_on", False) else "",       # SNEAKOUT SO4
        SKIP_ORDER_AUDITOR if getattr(tc, "skip_order", False) else "",                                 # 12-11 BARESKIP
        weak_legs_line(tc),                                                                                # FACEHAB H4 12-12
        pose_block(tc, scene_ids(tc, tc.present)),
        missing_line(tc),                              # LEWD L4 · the PC's things taken for real
        ("[EVENTS] " + " · ".join(event_line(tc, e) for e in tc.events)) if tc.events else "",
        ("[FORCED] (facts the turn must not lose: " + " · ".join(t for _k, t, _w in tc.forced) + ")") if tc.forced else "",
        ("[MAYBE_HEARD] " + tc.heard_maybe + " — going on right now in another room of this building. Use it ONLY if that room shares a "
         "wall or a door with [HERE] in this story, it is quiet enough here, and it fits what the turn is about; otherwise leave it out "
         "entirely (engines, a corridor or a floor between = nobody hears).") if getattr(tc, "heard_maybe", "") else "",
        _force_line(tc),                               # PCFORCE P1 · "" unless the campaign's mode is on
        force_safe_block(tc),                          # PCFORCE P3 · the safe word used this turn
        f"[DEPTH] {tc.risk}" + (f" ({', '.join(tc.risk_why)})" if tc.risk_why else ""),
        "[CHECK] cast = only people in PRESENT, people you bring in with enter (ELIGIBLE only), or people at the "
        "place a move label takes the PC to. A beat that takes anyone somewhere else needs its move/exit label. "
        # COSTCUT P2 · the three repairs that fire most (measured 11-19: intimate 72%, dress 22%, need/away the rest
        # of the last 100) said here, on the FIRST pass — the same sentences the retry would send, 300 characters
        # against a whole second planner call.
        # 12-12 FACEHAB · tightened to stay under 500 characters (costcut_repair C2b) — same four checks, fewer words
        "Before you answer, check the labels that carry most repairs: "
        "① intimate — any intimate act the beats show (a reaching touch, undressing for it, a kiss going further) "
        "needs its sex label in ev, or it did not happen. "
        "② dress — clothes off, open or changed need a dress label; skin needed → open what is in the way first. "
        "③ present/away — who leaves needs exit; who acts here is in PRESENT or enters by label. "
        # 12-11 BARESKIP2 · a line that moves time on in words the table could not read got no label 9/10 (live, /dev/shm)
        "④ time — the player moves time past the scene (waits, works all day, \"later\") → time label.",
        last_end_line(tc),
        said_block(tc),
        last_slip_line(tc, "auditor"),
        stall_line(tc),                                # V1FEEL A1 · the scene is standing still — turn it or close it
        idle_line(tc),                                 # BODYCHANNELS 11-13 · a body with an open channel is named
        closing_line(tc),                              # V1FEEL A2 · a run that is closing / just closed — no new act
        watch_block(tc),                               # UNLK · next to the player's line: read THIS turn against it
        time_read_line(tc),                            # TSKIP T6 · only when the table read nothing and the line hints at time
        skip_split_line(tc),                           # FB8 P1 · who went their own way during the skip (stay = bring back)
        dress_left_line(tc),                           # FB8 P4 · clothes left off long after the act ended — the Auditor decides
        arousal_read_line(tc),                         # GAZE G1 · mature + another adult here
        counts_line(tc),                               # PLAYAID R3 · what has already happened (machine tally facts)
        mess_line(tc),                                 # VOICEPLAY V3 · scene count · what is inside · the mess
        tc.recall_text,                                # COST 11-11 · per-turn, so it must not split the cached scene prefix
        marks_brief(tc),                               # PLAYAID M · the author's off marks here, as descriptions to infer from
        TIME_ESTIMATE_AUDITOR if getattr(tc, "time_est", None) else "",   # PLAYAID T · estimate the unmeasured skip
        RECALL_ASK if not getattr(tc, "recall_asked", False) else "",   # PLAYAID R · the AI may ask for past detail
        worldline_ask(save),                           # WORLDLINE 12-29 · "" without World/worldline.json
        VERDICT_ASK,
        far_line(tc),                                  # FARPLACE 12-29 · a real-Earth story only: a town the map lacks
        player_line(tc),
    ] if x)
    msgs = [{"role": "system", "content": A}, {"role": "system", "content": B}, {"role": "user", "content": C}]
    return msgs, {"A": len(A), "B": len(B), "C": len(C)}


# SPLIT ⇢ web/v2/prompt/part_scene.py · Last turn, solo, mind, idle, stall, closing lines
from web.v2.prompt.part_scene import (
    CLOSE_WORDS, FAMILY_LABELS, WILLING_CELLS, _closing_rows, _idle_people, away_line, change_narr, climax_sound_line, event_again,
    close_moment, closing_line, closing_narr, condom_narr, eligible_line, first_visit_line, idle_line,
    in_building_narr, last_end_line, last_slip_line, mind_block, rewrite_messages, said_block, solo_line, stall_line,
    talk_now,
)


# SPLIT ⇢ web/v2/prompt/part_intimacy.py · Intimacy, positions, finish, body signs
from web.v2.prompt.part_intimacy import (
    BODY_SIGN_DIRECTIVE, BOTH_SIDES_DIRECTIVE, _intimate_narr, _joined_line, _roles_of, act_words, body_state_bit,
    bodysign_narr, both_sides_narr, chain_note, channels_line, climaxdetail_narr, finish_block, intimacy_block,
    intimate_narr, joined_narr, names_block, position_narr, positions_block, restrain_narr, sign_plan,
)


# SPLIT ⇢ web/v2/prompt/part_voxfit.py · Voice pools and cues, PC words, fit
from web.v2.prompt.part_voxfit import (
    BODY_DIRECTIVE, CUM_RUN, FIRST_SIGHT, FIRST_SIGHT_PC, FIRST_SIGHT_STRAIN, FIRST_SIGHT_TASTE, FIT_BULGE,
    FIT_CONDOM, FIT_CONDOM_BROKE, FIT_CUM, FIT_DEPTH, FIT_DIRECTIVE, FIT_ENTRY, FIT_FIRST, FIT_FULL_RULE, FIT_GRIP,
    FIT_HOW, FIT_HOW_DEPTH, FIT_OPEN_RULE, FIT_STOP, FORM_TAG, FRICTION_PRESSURE, FRICTION_RULE,
    INNER_VOICE_DIRECTIVE, INNER_VOICE_POINTER, MOVE_STATIC, PC_WORDS_DIRECTIVE, SPEECH_QUOTE, inner_ask,
    VOICE_DIRECTIVE, VOICE_POINTER, VOX_MALE_NOTE, VOX_MELODIC_NOTE, VOX_OFFER_N, VOX_POOL_NOTE, VOX_POOL_SOUNDS,
    VOX_POOL_SOUNDS_M, VOX_TIMBRE, _CUM_WORD, _WHERE_WORD, cum_run_directive, first_sight_directive, fit_directive,
    fit_how_act, male_voice, pc_words_directive, player_words, voice_timbre, vox_cue, vox_offer,
    vox_pool,
)


# SPLIT ⇢ web/v2/prompt/part_detail.py · Detail, cause, carry, cut, skip, arousal lines
from web.v2.prompt.part_detail import (
    AROUSAL_READ, ASLEEP_AUDITOR, ASLEEP_DIRECTIVE, CARRY_AUDITOR, CARRY_DIRECTIVE, CUT_ARRIVE, CUT_AUDITOR, CUT_BACK,
    CUT_DIRECTIVE, CUT_OPEN, DETAIL_DIRECTIVE, DETAIL_FEEL, DETAIL_FILE, DRESS_LEFT_MIN, DRESS_LEFT_TURNS,
    DRIVE_DIRECTIVE, FRAME_DIRECTIVE, LEWD_DIRECTIVE, MISSING_LINE, SKIP_ORDER_AUDITOR, TIME_ESTIMATE_AUDITOR,
    TIME_HINT, TIME_READ, _DETAIL, _cut_fill, _pick, arousal_read_line, away, carry_pc_line, cause_word, cut_auditor,
    cut_directive, detail_narr, detail_table, dress_left_line, frame_directive, lewd_directive, missing_line,
    pc_voice_line, player_line, scene_ids, skip_split_line, time_read_line,
)


# SPLIT ⇢ web/v2/prompt/part_sound.py · Sound plan
from web.v2.prompt.part_sound import (
    ORAL_LABEL, PEAK_DIRECTIVE, SOUND_EXTRA, _climax_part, _drivers, _oral_sexes, _snd_pick, _voice_part, _voiced,
    sound_contact, sound_directive, sound_plan,
)


# ── V1FEEL B1 · the per-turn directive budget ───────────────────────────────────────────────────────
# Measured on บ้านเหง่าๆ 11-10: one intimate turn stacked [MARK] + [BODY_SIGN] + [BOTH_SIDES] + [STILL_JOINED] +
# [DETAIL] + [POSITION], each saying "must be on the page THIS turn" about the same two bodies. The page obeyed and
# re-rendered the same image. Facts/events and their own creative axes are exempt (peak, forced, voice, player speech,
# carry, cut, first meeting, asleep); the body/description "lenses" share a small cap and the losers become one light
# reminder. Numbers live in data/core/directive.json — data-only, no switch.
_DIRECTIVE_TABLE = None


def directive_table() -> dict:
    global _DIRECTIVE_TABLE
    if _DIRECTIVE_TABLE is None:
        try:
            _DIRECTIVE_TABLE = json.loads((Path(__file__).resolve().parent.parent / "data" / "core" / "directive.json")
                                          .read_text(encoding="utf-8"))
        except Exception:
            _DIRECTIVE_TABLE = {"must_max": 2, "must": {}, "labels": {}}
    return _DIRECTIVE_TABLE


def _must_rank(text: str, tc=None):
    """(rank, label) when this block is a per-turn 'governs' instruction; None otherwise. rank 0 = exempt."""
    head = str(text or "")[:240]
    if "governs THIS turn" not in head:
        return None
    t = directive_table()
    for pre in sorted((t.get("must") or {}), key=len, reverse=True):
        if head.startswith(pre):
            rank = int(t["must"][pre])
            if rank == 0 and pre.startswith("[TURN_DIRECTIVE — governs THIS turn on a special state]") \
                    and getattr(tc, "_mark_hard", False):
                rank = 0
            return rank, (t.get("labels") or {}).get(pre, pre)
    if head.startswith("[TURN_DIRECTIVE — governs THIS turn: ") \
            and any(x in head for x in ("ASLEEP", "CUT-AWAY", "CUT BACK", "CARRY ON", "a first meeting")):
        return 0, "FACT"                                   # exempt event/axis directives with names filled in
    return 9, (head.split("—")[0].strip() or "DIRECTIVE")


def scene_people(tc) -> int:
    """DETAIL3 11-13 · the bodies on the page this turn, the PC included (1-4). Every lens budget in this file scales
    with it: a solo keeps the old two, a two-person scene keeps three, three keeps four, four keeps five — so
    `[BOTH_SIDES]` survives beside `[DETAIL]` instead of being dropped into `[LIGHT]` in the scenes that need it most."""
    ids = set(getattr(tc, "present_after", None) or []) | set(getattr(tc, "present", None) or [])
    ids = {a for a in ids if a}
    return max(1, min(4, 1 + len(ids)))


def _budget(out: list, tc=None) -> list:
    """Keep at most `must_max` lens instructions; the rest become one [LIGHT] reminder. Facts/events stay.
    DETAIL3 · the cap is read per scene size (`must_max_by_people`), falling back to `must_max`."""
    t = directive_table()
    by = (t.get("must_max_by_people") or {}).get(str(scene_people(tc) if tc is not None else 1))
    cap = max(0, int(by if by is not None else t.get("must_max", 2)))
    rows, lens = [], []
    for i, x in enumerate(out):
        r = _must_rank(x, tc)
        rows.append((i, x, r))
        if r and r[0] > 0:
            lens.append((r[0], i, r[1]))
    if len(lens) <= cap:
        return out
    lens.sort()
    keep = {i for _r, i, _l in lens[:cap]}
    drop = {i: lab for _r, i, lab in lens[cap:]}
    new = []
    for i, x, _r in rows:
        if i in drop:
            continue
        new.append(x)
    names = list(dict.fromkeys(drop.values()))
    if names:
        new.append("[LIGHT] (" + ", ".join(names) + " — light reminders this turn: show them only where they fit the "
                   "beat, never at the cost of what CHANGES, and never re-render the last turn's image)")
    return new


TIME_PASSED = ("[TIME_PASSED]{words} went by before this scene{now}. The state of each thing now (it outranks older pages; a summary the player can open "
               "carries all of it, so most stays out of your page): {facts}\n"
               "What the PC ordered before the span is long done; nobody asks about it again. Open with the span as a brief passage of fiction, 2 short paragraphs: follow ONE "
               "thread, what the PC set going, as things people did and saw (who carried it, where it arrived, what somebody noticed), and let the months show in one concrete "
               "change of an action, a place or a person beside the PC. Never a report or a checklist: no string of results, prices, weights, percentages, headings. Each thing at the "
               "state given, no further. Then one moment now{table}. World news enters only in somebody's mouth. "
               "Never speak, think or decide for the PC, and never finish an undertaking that is not finished.")
TABLE = (" where somebody SAYS this to the PC in plain words, what is asked and what each way costs (no sealed letter, no 'news has come' left unread), and the turn stops there for the PC to choose: {d}",
         ", holding something new the PC can decide — never a question the player's line already answered")


def time_passed(tc) -> str:
    """CHRONICLE 12-29 · the Narrator is told what a skip brought. It used to get only "open after N days" — the news went to the
    player's card and the Auditor, so four months abroad opened on the same yard as the day before."""
    n = (getattr(tc, "skip_res", None) or {}).get("news") or {}
    rows = [x for k in ("projects", "waiting", "world", "close", "pc") for x in (n.get(k) or [])]
    if not rows and not getattr(tc, "skip_decision", ""):
        return ""
    from ..skipper import span_words
    from ..worldcal import date_of
    d = date_of(tc.save.db, int(tc.skip_res["to"]) // 1440)
    put = getattr(tc, "skip_decision", "") or ""
    return TIME_PASSED.format(now=f" (it is now {d['text']}, no other date)" if "month" in d else "", table=TABLE[0].format(d=put) if put else TABLE[1], words=" " + span_words(tc.skip_res["to"] - tc.skip_res["from"]), facts=" | ".join(rows))


def layer_directives(tc, final_user: str, static_moved: bool = False) -> list:
    """W12 · the two asks at the point of decision (memory pulsarprime_turn_directive — a rule stated once in the core
    loses to everything the turn stacks after it). Silent when the turn has nothing for them: the voice ask only when a
    VOX cue is in THIS turn's plan; the inner-voice ask only with the box on and someone besides the PC here.

    `static_moved` (COST 11-11): the caller already put the full static text in the cached prefix (B); only the
    short pointer + the per-turn ceiling ride here, so the ask still faces the prose it governs."""
    out = [x for x in (time_passed(tc),) if x]
    # anyone here at the turn's start OR end — found on the real model (10-10): the PC walked out mid-turn, [PRESENT]
    # at the end was empty, the ask went missing although the mother was in the first half of the very prose it governs
    here = set(getattr(tc, "present", None) or []) | set(tc.present_after or [])
    if inner_voice_on(tc.save) and any(a != "pc" for a in here):
        out.append(inner_ask(tc, sorted(here)) if static_moved else INNER_VOICE_DIRECTIVE)
    pw = pc_words_directive(tc)                          # IKIGOE · the player's own quoted speech, verbatim
    if pw:
        out.append(pw)
    if "NPC_VOX[" in final_user or "PC_VOX[" in final_user:
        from .. import vox as VX
        from .. import climaxdetail as CDX          # CLIMAXDETAIL2 · the taker's extra moans this climax turn
        out.append((VOICE_POINTER if static_moved else VOICE_DIRECTIVE)
                   + (VX.voice_ceiling(tc.save, CDX.moan_grant(tc)) if VX.thai(tc.save) else ""))
    out.append(sound_directive(tc))                      # MARK M4 · the turn's sound budget, every turn
    try:                                                 # VOICEPLAY V5 live fix · the voice reminder at the end (post-history)
        from .. import voicecard as _VC
        vn = _VC.now_line(tc.save, [a for a in here if a != "pc"], getattr(tc, "last_pages", "") or "")
        if vn:
            out.append(vn)
    except Exception:
        pass
    if getattr(tc, "asleep_turn", False):                # SNEAK SN5 · asleep: at the point of decision, every such turn
        out.append(ASLEEP_DIRECTIVE.replace("{pc}", tc.save.name("pc")))
    cd = cut_directive(tc)
    if cd:                                               # CUTAWAY · the camera away / back — instead of CARRY ON
        out.append(cd)
    elif getattr(tc, "carry_on", False):                 # SNEAKOUT SO4 · /เล่นต่อ
        out.append(CARRY_DIRECTIVE.replace("{pc}", tc.save.name("pc")) + carry_pc_line(tc) + pc_voice_line(tc))
    ch = change_narr(tc)                                 # V1FEEL B3 · a stalled scene: the change comes first
    if ch:
        out.append(ch)
    sd = substance_directive(tc)
    if sd:
        out.append(sd)
    us = getattr(tc, "unlock_say", None) or []
    if us:                                               # V1FEEL M3 · a long narrate line, at its cadence
        out.append("[UNLOCK_SAY] (a state that is on — let these words colour the scene once, lightly, never a block): "
                   + " · ".join(us))
    cl = closing_narr(tc)                                # V1FEEL A2 · the act is ending / over — no new thrust
    if cl:
        out.append(cl)
    cn = condom_narr(tc)                                 # VOICEFIX · the condom the body really wears
    if cn:
        out.append(cn)
    cs = climax_sound_line(tc)                           # VOICEFIX · *พรวด* is the male release, on the page
    if cs:
        out.append(cs)
    ld = lewd_directive(tc)
    if ld:                                               # LEWD L5 · caught · found · heard · a covert act here
        out.append(ld)
    from .. import intim as _IN                          # CARDSTANDARD C2 · K8: the drive rides on the card with the mature
    drivers = _drivers(tc) if _IN.mature(tc.save) else []   # layer off, but the turn directives that push it stay mature-only
    plan = getattr(tc, "plan", None) or {}
    tone = plan.get("tone") or {}
    hot = bool(getattr(tc, "intim_out", None)) or tone.get("mode") in ("erotic", "romantic") or tone.get("sub") in ("erotic", "romantic")
    if FORM_TAG in final_user or (hot and drivers):      # W13 · a body in [INTIMATE] (hot only) · W18: or an appetite in a hot scene
        out.append(BODY_DIRECTIVE)
    elif drivers:                                        # W18 · an ordinary scene: the appetite shows as behaviour
        out.append(DRIVE_DIRECTIVE)
    for f in getattr(tc, "first_sight", None) or []:     # 10-13 SIZE · the first meeting is this turn's beat
        d = first_sight_directive(tc.save, f)
        try:                                             # 10-13 HEFT · and what it weighs
            from .. import heft as HF
            hv = HF.parts(tc.save, f["owner"])
        except Exception:
            hv = []
        out.append(d + (" Its weight shows too: " + " · ".join(hv) + "." if hv else ""))
    fd = fit_directive(tc)
    if fd:                                               # 10-16 FIT · the size in use, every turn it strains someone
        out.append(fd)
    if getattr(tc, "plan", None) is not None and intimate_now(tc):
        out.append(pose_anchor(tc, tc.plan))             # FB7 · every posture on the page + the intimate length
    cr = cum_run_directive(tc)
    if cr:                                               # CUMFX · a release still going from an earlier turn
        out.append(cr)
    dd = dress_directive(tc)
    if dd:                                               # 10-18 WARDROBE · clothes new to the reader this turn
        out.append(dd)
    due = getattr(tc, "frames_due", None)
    if due is None:                                      # SIZEFRAME · no cadence state (old callers): every frame this turn
        due = getattr(tc, "frames", None) or []
    if due:                                              # SIZEFRAME · the size difference, at its cadence
        out.append(frame_directive(tc.save, due, static_moved=static_moved))
    mrows = _marks_here(tc)
    tc._mark_hard = any(bool(d.get("hard")) for _a, _m, d, _r, _x in mrows)
    fresh = [a for a, _m, d, rec, act in mrows
             if (d.get("role") or "lens") != "state" and (act or (d.get("hard") and rec.get("remind")))]
    if fresh:                                            # MARK · a special state comes on: at the point of decision
        out.append(MARK_DIRECTIVE.replace("{who}", ", ".join(dict.fromkeys(tc.save.name(a) for a in fresh))))
    peaked = [a for o in getattr(tc, "intim_out", None) or [] for a in o.get("peaked") or []]
    if peaked:                                           # W22 · v1 PC_PEAK/NPC_PEAK: the climax at the point of decision
        d = PEAK_DIRECTIVE.replace("{who}", ", ".join(dict.fromkeys(tc.save.name(a) for a in peaked)))
        from .. import intim as IN
        styles = [(a, IN.peak_style(IN.body(tc.save.db, a))) for a in dict.fromkeys(peaked)]
        styles = [(a, w) for a, w in styles if w]
        if styles:                                       # 10-13 PEAKSTYLE ก · the author's words, per person, this turn
            d += (" HOW each body comes is the author's, set on purpose — when the scene reaches it, show it as image, "
                  "sound and sensation (never a number read out): " + " · ".join(f"{tc.save.name(a)}: «{w}»" for a, w in styles)
                  + ". If the scene reaches it, it is a fact of this person.")
        again = {a: n for o in getattr(tc, "intim_out", None) or [] for a, n in (o.get("chain") or {}).items() if int(n) >= 2}
        if again:                                        # PACE · ไม่รู้จบ — a repeat climax is a new one, never a replay
            d += (" It is not the first in this run (" + ", ".join(f"{tc.save.name(a)}: #{n}" for a, n in again.items()) +
                  "): a body already past one goes faster and further — write what is different this time, never the last one again"
                  + (" (the same way of coming, stronger: more, harder, longer, less held back)" if styles else "") + ".")
        out.append(d)
    return _budget(out, tc)                              # V1FEEL B1 · lens directives share a cap


# SPLIT ⇢ web/v2/prompt/part_notes.py · Knows, body, dress and the note lines
from web.v2.prompt.part_notes import (
    DIRECTIVES, DRESS_DIRECTIVE, DRESS_PC, MIND_BODY, NARR_WOUNDS, _force_line, _ledger, _stock, appt_note,
    body_block, call_note, climate_bit, covered_parts, dress_act_note, dress_block, dress_directive, dress_note,
    dress_off_line, dress_open_line, errand_note, event_line, force_block, force_safe_block, heart_note, heart_short_note, hearts_line,
    holding_narr, intimacy_note, items_block, knows_block, legacy_holding, looks_now, move_note, names_note, voyage_note, voyage_of,
    need_note, next_note, offered_line, quest_line, outcome_line, pc_at_note, pose_block, power_note, putdown_note, realm_note,
    repair_note, skills_block, solo_note, spine_of, things_note, trigger_note,
)


def narrator_messages(tc, history_msgs: list) -> tuple:
    save = tc.save
    seen = [a for a in tc.cast_seen if a in save.actors]
    cast = [c.get("id") for c in tc.plan["cast"] if c.get("id")]
    cards, extras = TI.crowd(save, list(tc.present_after), keep=cast)          # 5.10 · background extras: one line
    ros = TI.roster(save, here_ids=cast + cards, seen=seen)
    day0 = (tc.now_after // 1440) * 1440               # hair grows by days: the words change at most once a day
    from .. import vox as _VXH                       # SNDUNIT 12-21 · units/debris in past prose carried by recap / recall / gap (see _snd)
    from ..soundgate import sound_gate as _sg
    _thai = _VXH.thai(save)

    def _snd(x):                                     # cap 99 = keep every sound, only normalise `-*W* -*` → *W* and sweep debris; deterministic
        return _sg(x, 99)[0] if (_thai and isinstance(x, str) and x) else x
    A = "\n".join(x for x in [narrator_core(save), world_block(save), "[PEOPLE]\n" + "\n".join(card(save, a, "narrator", day0, tc.now_after, live=False) for a in ["pc"] + ros["A"]),
                              _snd(recap_block(tc, "narrator")),         # PLAYAID R · frozen recap (PC-witnessed only)
                              spine_of(tc, "narrator")[0]] if x)          # V1IN A5 · last in A: moves once a chapter
    tail_recall = tc.layout == "anchored"          # 2.6.4 A/B — see V2Host.history_messages
    here_cards = ("[PEOPLE HERE]\n" + "\n".join(card(save, a, "narrator", day0, tc.now_after, live=False) for a in ros["B"])) if ros["B"] else ""
    if extras:
        here_cards += ("\n" if here_cards else "") + "[ALSO HERE] (background — no lines this turn) " + ", ".join(short(save, a) for a in extras)
    from .. import voicecard as VC_, intim as IN_      # VOICEPLAY V5 · [VOICE CARDS] — how each person here TALKS, in B (cached per scene)
    _vnow = tc.now_after
    voice_cards = VC_.narr_block(save, [a for a in dict.fromkeys(list(ros["A"]) + list(ros["B"])) if a in set(cast + cards)
                                        or a in (tc.present_after or [])], IN_.mature(save),
                                 lambda a: IN_.adult(save, a, _vnow) and IN_.adult(save, "pc", _vnow))
    C = plan_text(tc)                              # COST 11-11 · built first: the VOX flag below reads it
    _live = live_card_block(save, ["pc"] + ros["A"] + ros["B"], "narrator", day0, tc.now_after)   # COST2 · the tail
    if _live:
        C += "\n" + _live
    _face = face_block(save, list(dict.fromkeys(list(getattr(tc, "present", None) or []) + list(tc.present_after or []))),
                       tc.now_min)                     # CARDSTANDARD C2 · the face toward whom they are with (both cores)
    if _face:
        C += "\n" + _face
    # COST 11-11 · the two long STATIC asks ride in the cached scene prefix (B) when MOVE_STATIC; the pointer and the
    # per-turn ceiling stay at the decision point (layer_directives(static_moved=...)). Content is unchanged — the same
    # bytes reach the model, only their position moves out of the every-turn-miss tail.
    _here = set(getattr(tc, "present", None) or []) | set(tc.present_after or [])
    _static = ""
    if MOVE_STATIC:
        if inner_voice_on(save) and any(a != "pc" for a in _here):
            _static += INNER_VOICE_DIRECTIVE + "\n"
        if "NPC_VOX[" in C or "PC_VOX[" in C:
            _static += VOICE_DIRECTIVE + "\n"
        from .. import bodyscale as BSCALE             # SIZEFRAME · the rules stay in the cached prefix, facts stay per-turn
        _static += BSCALE.BODY_SCALE_RULES + "\n"
    B = "\n".join(x for x in (place_card(save, tc.here_after, "narrator"), _g5b_facts(save, tc.here_after, "narrator"), getattr(tc, "lore_text", ""), here_cards, voice_cards,
                              _static,
                              locked_details(save, ["pc"] + cards), gen_block(save, cards),   # NPCGEN N3
                              "" if tail_recall else _snd(tc.recall_text), rel_block(save, tc.present_after, tc.now_after, "narrator")) if x)
    from .. import reveal as RV                       # 5A.3 · no stranger's real name reaches the Narrator in any message
    strange = RV.strangers(save)
    A, B, C = (RV.mask(save, x, strange) for x in (A, B, C))
    # 10-14 NAME · only the card (A) keeps the full name; everything after it carries the prose name — the narrator's own
    # past prose and the recall too (they echoed "เรนะ วาร์คเนอร์" back each turn) · same text → same transform → cache holds
    B, C = RV.shorten(save, B, strange), RV.shorten(save, C, strange)
    # HISTSOUND 12-21 · the Narrator imitates its own last turns: strip transcribed sounds from the PAST narrator prose in the copy
    # that is SENT (keep ≤1 per message, dash forms → *word*). Saved data / logs / screen are never touched.
    if _thai:
        _cl = []
        for m in history_msgs:
            if m.get("role") == "assistant" and isinstance(m.get("content"), str):
                m = dict(m, content=_sg(m["content"], 1)[0])
            _cl.append(m)
        history_msgs = _cl
    history_msgs = [dict(m, content=RV.shorten(save, RV.mask(save, m["content"], strange), strange)) for m in history_msgs]
    # SNDUNIT 12-21 · the recap / recall / gap blocks carry past prose too (`-*WORD* -*` inside): normalise units + sweep debris, keep every sound
    # (cap 99). Deterministic — same input, same output — so the cached prefix is unaffected.
    msgs = [{"role": "system", "content": A}, {"role": "system", "content": B}] + history_msgs
    gap = _snd(spine_of(tc, "narrator")[1])
    if gap:                                           # V1IN A5 · the turns between the last chapter and the prose
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, gap, strange), strange)})
    if tail_recall and tc.recall_text:
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, _snd(tc.recall_text), strange), strange)})
    ai_r = getattr(tc, "ai_recall_text", "") or ""     # PLAYAID R · detail the Auditor asked the engine to recall
    if ai_r:
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, "[RECALLED]\n" + _snd(ai_r), strange), strange)})
    d = DIRECTIVES.get(tc.directive or "none", "")
    if d:
        msgs.append({"role": "system", "content": RV.mask(save, d.replace("{forbid}", tc.forbid_line), strange)})
    for x in layer_directives(tc, C, static_moved=MOVE_STATIC):   # W12 · pointer + per-turn asks at the decision point
        msgs.append({"role": "system", "content": RV.mask(save, x, strange)})   # FB9 F3 · [BODY_SCALE] now every close turn: a stranger's name never leaks here either
        d += x
    worn = getattr(tc, "worn_text", "") or ""         # W15 · v1's [WORN_PHRASING]: the narrator's own reused lines
    if worn:
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, worn, strange), strange)})
        d += worn
    wk = worn_waks_block(getattr(tc, "worn_waks", None) or [])
    if wk:                                            # วรรค guard (10-12) — the short phrases [WORN_PHRASING] cannot see
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, wk, strange), strange)})
        d += wk
    for x in (getattr(tc, "hearsay_line", "") or "", getattr(tc, "changed_line", "") or "",
              getattr(tc, "quest_news", "") or "", getattr(tc, "quest_line", "") or ""):   # QUEST Q2 · the last two   # LIVINGWORLD W3 · [HEARSAY] [CHANGED] — the very tail, after every cached part
        if x:
            msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, x, strange), strange)})
            d += x
    from .. import realfolk as RF                     # REALFOLK 12-30 · at the decision point: real names come from the register only
    rf_ = RF.tail(save)
    if rf_:
        msgs.append({"role": "system", "content": rf_})
        d += rf_
    msgs.append({"role": "user", "content": C})
    return msgs, {"A": len(A), "B": len(B), "hist": sum(len(m["content"]) for m in history_msgs),
                  "R": len(tc.recall_text) if tail_recall else 0, "D": len(d), "C": len(C),
                  "V": len(voice_cards)}                 # VOICEPLAY V5 · the voice cards' share of B (already inside B)


# SPLIT ⇢ web/v2/prompt/part_plan.py · Worn phrases, crowd, plan text
from web.v2.prompt.part_plan import (
    END_HAND_OVER, END_OPEN, POSE_ANCHOR, VERDICT, _ride_words, crowd_role, event_block, hand_over_end, intimate_now, pc_lines_line, plan_text, player_holds_pc, pose_anchor, refused_facts, shape_line, story_event, worn_waks_block,
)


# SPLIT ⇢ web/v2/prompt/part_fx.py · Face flash, weak legs, tremor, away, forbid
from web.v2.prompt.part_fx import (
    away_narr, face_flash_narr, forbid_line, tremor_narr, weak_legs_line,
)
