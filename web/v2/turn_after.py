"""After the plan: wardrobe, plans, badges, marks, floats

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import brain as BRAIN
from . import intim as INTIM
from . import peakcatch as PEAKCATCH
from . import population as POP
from . import realm as REALM
from . import rel as REL
from . import store
from . import tally as TALLY
from . import tiers as TI
from . import unlock as UNLOCK
from .scene import PC
from .scene import read as save_read
from .scene import write as save_write
from pathlib import Path
import json
from web.engine._host import TURN as H

# ── moved code ──
def close_pairs(tc, plan) -> list:
    """FB9 F3 ข้อ 9 · who is together WITHOUT an act this turn (a hug · standing talking · walking side by side), read from the
    Auditor's plan — never from words: a cast member here whose line/act is aimed at someone here (`to`, the PC by default).
    Pairs with an act or a pose are framed by their own labels already; the size gate (min_gap) is the frame's."""
    save = tc.save
    here = set(getattr(tc, "present_after", None) or []) | {PC}
    out = []
    for c in (plan or {}).get("cast") or []:
        a = c.get("id")
        if not a or a == PC or a not in save.actors or a not in here:
            continue
        to = c.get("to") if c.get("to") in save.actors or c.get("to") == PC else PC
        if to in here and to != a and (a, to) not in out and (to, a) not in out:
            out.append((a, to))
    return out


def wardrobe_now(host, tc):
    """10-18 WARDROBE · each person with a wardrobe: the story's first look goes on · a look that no longer fits where and
    when they are is changed — only off the page (they moved · out of the player's sight · an hour or more went by) and
    never on someone half-undressed, in an act, or whose clothes a label just named. The Narrator sees the new clothes."""
    from . import wardrobe as WD
    recs = getattr(tc, "recs", None) or []
    busy = {x for r in recs if r.get("tag") in ("v2_sex", "v2_arouse") for x in (r.get("who"), r.get("to")) if x}
    labeled = {r.get("who") for r in recs if r.get("tag") == "v2_dress" and (r.get("look") or r.get("wear"))}
    before = set(tc.present or [])
    moved = set(a for a in tc.present_after if a not in before) | ({PC} if tc.here_after != tc.here else set())
    seen = set(tc.present_after) | {PC}
    redress_now(host, tc, busy, labeled, seen)            # FB8 P3 · clothes go back on after time passes / off the page
    got = WD.step(tc.save, tc.now_after, tc.turn, moved=moved, seen=seen,
                  elapsed=int(tc.elapsed_min or 0) + int(tc.skip_min or 0), busy=busy, labeled=labeled)
    for c in got:
        if c["who"] in seen and not c["first"]:
            tc.change_lines.append(f"{tc.save.name(c['who'])}: " + ("ใส่" if c["who"] == PC else "เปลี่ยนมาใส่")
                                   + WD.words(tc.save, c["who"], tc.now_after)
                                   + (" (เปลี่ยนไว้ก่อนแล้ว — ไม่ต้องเล่าการเปลี่ยน)" if c["who"] == PC else ""))
        host.record({"tag": "v2_wardrobe", "turn": tc.turn, **c})
    shown = set(getattr(tc, "dress_fresh", None) or []) | {c["who"] for c in got}
    shown |= set(a for a in tc.present_after if a not in before)        # someone who just came in
    tc.dress_show = [a for a in [PC] + list(tc.present_after) if a in shown and WD.words(tc.save, a, tc.now_after)]


REDRESS_MIN = 60                                        # FB8 Q4 · an hour or more passed (a skip · a jump)


def redress_now(host, tc, busy, labeled, seen):
    """FB8 P3 (Q4) · (ก) an hour or more went by this turn (the player's skip · the Auditor's time jump): everyone awake and
    not in an act puts their clothes back on — the PC too; who the PC sees gets a line ("dressed again in the time that
    passed", nothing to narrate) · (ข) an NPC who left the scene this turn dresses off the page · asleep at the end =
    as they lie. Before WD.step, so a look that changed with the hour goes on whole."""
    from . import wardrobe as WD
    save = tc.save
    passed = int(getattr(tc, "elapsed_min", 0) or 0) + int(getattr(tc, "skip_min", 0) or 0)
    left = set(tc.present or []) - set(tc.present_after or []) - {PC}
    who = ([PC] + [a for a in save.npcs()]) if passed >= REDRESS_MIN else sorted(left)
    for a in who:
        if a in busy or a in labeled or (a != PC and a not in save.actors) or LIFE_dead(save, a):
            continue
        if BRAIN.is_asleep((store.load(save.db, "actor", a) or {}).get("values")) \
                or (a != PC and BRAIN.in_bed(save.db, a, tc.now_after)):        # an NPC's sleep is their place/schedule
            continue
        r = WD.redress(save, a, tc.now_after, tc.turn)
        if not r:
            continue
        host.record({"tag": "v2_redress", "turn": tc.turn, "who": a, "look": r["look"], "was": r["was"],
                     "why": "time" if passed >= REDRESS_MIN else "left"})
        if a in seen and passed >= REDRESS_MIN:
            tc.change_lines.append(f"{save.name(a)}: ใส่เสื้อผ้ากลับครบแล้วในช่วงเวลาที่ผ่านไป — "
                                   f"{WD.words(save, a, tc.now_after) or 'แต่งตัวตามปกติ'} (ไม่ต้องเล่าการใส่)")
            tc.dress_fresh = list(dict.fromkeys(list(getattr(tc, "dress_fresh", None) or []) + [a]))


def LIFE_dead(save, a) -> bool:
    from . import lifecycle as LC
    return a != PC and LC.is_dead(save.db, a)


def unlocks_now(host, tc):
    """UNLK L5 · count this turn's events (tally) · then every unlock: what came true fires, what its undo says turns
    back. The moments ride to the Narrator ([MOMENT]) · a toast floats on the play screen · the log keeps why."""
    recs = getattr(tc, "recs", None)
    noted = {}
    if recs is not None:
        # FB9 F1 · no climax is booked before the prose any more: a finish is counted by peakcatch after it (v2_times caught)
        noted = TALLY.note(tc.save, recs, tc.now_after)
        tc.recs_noted = len(recs)
    from . import marks as MK
    ne = MK.now_events(tc.save, getattr(tc, "intim_out", None) or [], noted,      # ACTS AC3 · every act, both sides
                       labels=[r for r in recs or [] if r.get("tag") == "v2_sex"], present=list(tc.present_after or []))
    tc.now_ev = ne
    acted = {a: {k: (sorted(v) if isinstance(v, set) else v) for k, v in x.items() if k not in ("ev", "consent") and v not in ("", 0, False)
                 and v != set()} for a, x in ne.items() if x.get("acts") or x.get("peak")}
    if acted:                                          # ACTS · what the turn's acts were for each body (now.* — read from the log)
        host.record({"tag": "v2_now", "turn": tc.turn, "who": acted})
    evs = UNLOCK.check(tc.save, tc.now_after, tc.turn, record=host.record, now_ev=ne)
    tc.unlock_events = evs
    tc.unlock_moments = [m for e in evs if e["op"] == "on" for m in e.get("moments") or []]
    tc.unlock_say = UNLOCK.narrate_now(tc.save, list(tc.present_after or []), tc.turn)   # V1FEEL M3 · cadenced narrate
    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b for e in evs if e.get("show") == "toast"
                        for b in [H._badge(tc, e["who"], "🔓", e["name"] + ("" if e["op"] == "on" else " (ย้อนกลับ)"))] if b]
    marks_now(host, tc, recs, noted, ne)
    plans_now(host, tc, recs, ne)
    stall_update(tc)                                   # V1FEEL A1 · was this carry-on turn a repeat of the last?


STALL_TURNS = 4            # V1FEEL A1 · carry-on turns with nothing changed before the scene must close
                           # BODYCHANNELS 11-13 · read live from intimacy.json `channels.close_n` (Q11 A: 4; the
                           # fallback here only guards an old save without the key)


def channels_save(tc):
    """BODYCHANNELS 11-13 · after the ops: who used / had used which coarse channel this turn (Q3 B). No sex label =
    no write, so the next turn sees an old stamp and stays silent rather than guessing (Q14)."""
    from . import intim as IN
    try:
        IN.channels_save_turn(tc.save, getattr(tc, "intim_out", None) or [], tc.turn, tc.now_after)
    except Exception:
        pass


def _stall_path(db):
    return Path(db) / "Turn" / "stall.json"


def stall_load(db) -> dict:
    try:
        d = save_read(_stall_path(db), {}) or {}
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _stall_fp(tc, who) -> str:
    """What counts as 'something changed' for one body: the act CLASS (BODYCHANNELS · kiss/touch/breast are one band —
    10 turns of Breast→Touch→Kiss was read as 10 changes and reset the count every turn), the arrangement, the
    connection, the clothes, who is here, and whether the plan gave anyone a line. NOT the meters — a cl ticking up is
    not the story moving."""
    from . import intim as IN
    db = tc.save.db
    out = {}
    try:
        now = (save_read(Path(db) / "Actors" / who / "pose_state.json", {}) or {}).get("now") or {}
        out["pose"] = [IN.channel_band(now.get("act")), now.get("pose"), now.get("with"), now.get("on")]
    except Exception:
        out["pose"] = []
    try:
        j = (save_read(Path(db) / "Actors" / who / "intim.json", {}) or {}).get("joined") or {}
        out["joined"] = [j.get("with"), j.get("kind"), bool(j.get("condom"))]
    except Exception:
        out["joined"] = []
    try:
        d = save_read(Path(db) / "Actors" / who / "dress.json", {}) or {}
        out["dress"] = sorted((d.get("slots") or {}).items())
    except Exception:
        out["dress"] = []
    out["present"] = sorted(tc.present_after or [])
    cast = (getattr(tc, "plan", None) or {}).get("cast") or []
    out["say"] = sum(len(c.get("say") or []) for c in cast if isinstance(c, dict))
    return json.dumps(out, ensure_ascii=False, sort_keys=True)


def stall_begin(tc):
    """Read last turn's count for the people here: `stalled` = a carry-on turn after a turn that changed nothing;
    `stall_each` keeps the count per body (BODYCHANNELS: the idle push names a person, not the scene maximum);
    `force_close` = the scene has stood still `channels.close_n` turns (Q11 A: the Auditor must begin the close-out)."""
    from . import intim as IN
    st = stall_load(tc.save.db)
    here = ["pc"] + list(tc.present or [])
    each = {a: int((st.get(a) or {}).get("n") or 0) for a in here}
    tc.stall_each = each
    tc.stall_n = max(each.values() or [0])
    tc.stalled = bool(getattr(tc, "carry_on", False) and tc.stall_n >= 1)
    close_n = int(IN.channel_table().get("close_n") or STALL_TURNS)
    # PEAKCLOSE 11-14 · a scene whose intimate aim is still waiting for a climax is not "stood still": the engine
    # must not force it shut on the stall rule while the rows themselves say someone has not finished yet.
    try:
        from . import shortplan as SP
        waiting = SP.awaiting_peak(tc.save.db, list(dict.fromkeys((getattr(tc, "present", None) or [])
                                                                + (getattr(tc, "present_after", None) or []))))
    except Exception:
        waiting = False
    tc.force_close = bool(getattr(tc, "carry_on", False) and tc.stall_n >= close_n and not waiting)


def stall_update(tc):
    st = stall_load(tc.save.db)
    carry = bool(getattr(tc, "carry_on", False))
    for a in ["pc"] + list(tc.present_after or []):
        rec = st.get(a) or {}
        fp = _stall_fp(tc, a)
        n = int(rec.get("n") or 0) + 1 if (carry and rec.get("fp") == fp) else 0
        st[a] = {"n": n, "fp": fp, "turn": int(tc.turn)}
    try:
        Path(tc.save.db, "Turn").mkdir(parents=True, exist_ok=True)
        save_write(_stall_path(tc.save.db), st)
    except Exception:
        pass


def plans_now(host, tc, recs, ne=None):
    """PLANSHORT P7 · after the labels: every person with an open short plan advances — the step it showed on the page is
    done, or it is played and the plan moves on at the end of the turn (PLANPACE 11-10: the step is binding, so it does
    not wait for a label the Auditor forgot). P7b: an NPC OUT of the scene comes to where the target is (same building)
    and the [CHANGES] line says so — any step kind now, not only `move`; a target in another building ends the plan.
    PLANPACE also: a clear stop in the player's own line ends it, and a badge goes out only at start and end."""
    from . import shortplan as SP
    if not SP.ENABLED:                                  # TEMP 11-14 · short plan removed for the comparison run
        return
    present = list(tc.present_after or [])
    scene = present + ([PC] if PC not in present else [])      # the PC is always in the scene (present_after is the cast)
    plan = (getattr(tc, "checked", None) or {}).get("plan") or {}
    cast = {c.get("id"): c for c in plan.get("cast") or [] if isinstance(c, dict) and c.get("id")}
    said = getattr(tc, "player_input", "") or ""
    fscene = bool(getattr(tc, "force_scene", False))     # PCFORCE P2 · "หยุด" is in-scene here; the safe word stops (P3)
    # PLANFREE 11-14 · the Auditor's `halt` is the semantic stop, read from narration/prose only (dialogue in quotes
    # is inert). hard=true ends the plan now; a soft resist (hard=false) is a cue for the NPC, never a stop.
    halt = plan.get("halt") if isinstance(plan.get("halt"), dict) else {}
    halted = set()
    if halt and halt.get("hard") and not (fscene and str(halt.get("who") or PC) == PC):
        hw = str(halt.get("who") or PC)
        # a stop from the PC applies to everyone who was here this turn — present_after may already have lost the
        # one who was about to leave, and their plan must end too.
        here = list(dict.fromkeys(list(getattr(tc, "present", None) or []) + present))
        for a in (here if hw == PC else [hw]):
            if a == PC or a not in tc.save.actors:
                continue
            p0 = SP.state(tc.save.db, a)
            if not p0 or (p0.get("target") or PC) != PC:
                continue
            ev = SP.interrupt(tc.save, a, tc.turn, f"halt:{halt.get('kind') or 'stop'}", tc.now_after)
            host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev, "halt": halt})
            halted.add(a)
        if hw == PC:
            for a in here:
                if a != PC:
                    try:
                        INTIM.clear_lead(tc.save.db, a)
                    except Exception:
                        pass
                    try:                                   # a hard stop buys the same six quiet hours as a stop word
                        SP.set_pursue_cool(tc.save, a, tc.now_after)
                    except Exception:
                        pass
    # PLAYERLEAD 11-13 · the player's own lead is kept on every NPC here, plan or no plan (the two who took the scene
    # back in `หาทำ (copy)` T200 had no short plan at all), and a clear stop ends it for everyone.
    scene_lead = {}
    if (said or "").strip() and not getattr(tc, "carry_on", False) and isinstance(plan.get("lead"), dict):
        scene_lead = plan.get("lead") or {}
    if SP.stop_words(said) and not fscene:
        for a in present:
            if a != PC:
                try:
                    INTIM.clear_lead(tc.save.db, a)
                except Exception:
                    pass
                try:                                   # APPROACH 11-13 · the stop buys six game hours of quiet
                    if SP.state(tc.save.db, a):
                        SP.set_pursue_cool(tc.save, a, tc.now_after)
                except Exception:
                    pass
    elif scene_lead and str(scene_lead.get("who") or PC) == PC:
        for a in present:
            if a != PC:
                try:
                    INTIM.set_lead(tc.save.db, a, tc.turn)
                except Exception:
                    pass
    for a in SP.owners(tc.save.db):
        if a == PC or not tc.save.where(a) or a in halted:
            continue
        try:
            p = SP.state(tc.save.db, a)
            if not p:                                         # V1FEEL A3 · a closed run stays closed: /เล่นต่อ hands the
                continue                                      # scene to [MIND]/routine, never another act tier
            if p.get("migrated") and not p.get("migrated_reported"):     # PLANGOAL Q18 · say what the migration dropped
                host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "migrate", "who": a, **p["migrated"]})
                p["migrated_reported"] = True
                SP.save_state(tc.save.db, a, p)
            target = p.get("target") or PC
            if target == PC and SP.stop_words(said) and not fscene:   # Q10 · the player's own stop ends it (not in force)
                SP.set_pursue_cool(tc.save, a, tc.now_after)  # APPROACH · and keeps them from opening another
                ev = SP.interrupt(tc.save, a, tc.turn, "ผู้เล่นสั่งหยุด", tc.now_after)
                host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev})
                continue
            cur_present = scene
            if a not in present:
                if not SP.walk_toward(tc.save, a, target, tc.now_after):
                    ev = SP.interrupt(tc.save, a, tc.turn, "เป้าอยู่ไกลเกินกว่าจะตาม", tc.now_after)
                    host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev})
                    continue
                cur_present = scene + [a]
                tc.change_lines.append(f"{tc.save.name(a)}: เดินเข้ามาในที่เดียวกับ{tc.save.name(target)}")
                host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "move", "who": a,
                             "id": p.get("pid"), "to": target})
            # PLANGOAL Q2/Q3 · a lead only exists when the player's line said something; a bare /เล่นต่อ cannot name an
            # act, so a lead reported on it is the model over-reaching (probe T10) and is dropped.
            lead = {}
            if (said or "").strip() and not getattr(tc, "carry_on", False) and isinstance(plan.get("lead"), dict):
                lead = plan.get("lead") or {}
            if not lead:                                # Q3 · the label itself when it went deeper than the step
                lead = SP.lead_from_turn(recs, p)
            if lead:                                    # the player's own direction outranks the plan this turn
                lev = SP.apply_lead(tc.save, a, p, lead, tc.turn)
                if lev:
                    host.record({"tag": "v2_shortplan", "turn": tc.turn, **lev})
            ev = SP.tick(tc.save, a, tc.now_after, tc.turn, ne or getattr(tc, "now_ev", None) or {},
                         recs or [], cur_present, cast.get(a))
        except Exception as ex:
            host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "error", "who": a, "why": f"{type(ex).__name__}: {ex}"[:200]})
            continue
        if ev:
            host.record({"tag": "v2_shortplan", "turn": tc.turn, **ev})
            if ev.get("op") in ("done", "end"):               # Q6 · start is badged where the plan starts (start_auto)
                b = H._badge(tc, a, "🎯", f"แผน: {ev.get('name')}" + (f" · {ev.get('th')}" if ev.get("th") else ""))
                if b:
                    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]


def _badge(tc, who, icon, what):
    """BADGES 11-09 · one mark/unlock badge, or None when it would not match what the player is seeing.
    Measured on real play: these popped for people who were not in the scene and for names the PC had
    never learned. A badge goes out for anyone IN the scene, and for a MAIN/support character elsewhere
    (saying where they are) — an extra off-screen or a person the PC cannot name is recorded, never shown."""
    from . import reveal as RV, tiers as TI
    save = tc.save
    if who == PC:
        nm, where = save.name(PC), ""
    else:
        nm = RV.pc_name(save, who)
        if not nm:
            return None                                # a stranger: the name must not leak through a badge
        where = ""
        if who not in (getattr(tc, "present_after", None) or []):
            if TI.tier_of(save, who) not in ("main", "support"):
                return None                            # an extra off-screen is not this scene's news
            pid = save.where(who)
            where = f" (อยู่ที่{save.place_name(pid)})" if pid else " (อยู่ที่อื่น)"
    return {"type": "unlock", "text": f"{icon} {nm}: {what}{where}"}


def peak_events_after(host, tc, noted, extra=()):
    """FB9 F1 · after the prose: peakcatch booked climaxes AFTER unlocks_now/marks_now had read this turn's events, so those
    two readers run once more with the caught finishes in `now.*` (peak · chain · rung) and the tally's own counts. An
    unlock/mark that already came on this turn stays as it is (their own once-a-turn guards)."""
    from . import marks as MK
    recs = getattr(tc, "recs", None) or []
    ne = MK.now_events(tc.save, getattr(tc, "intim_out", None) or [], noted,   # + the caught rows (fat = where it landed)
                       labels=[r for r in list(recs) + list(extra or ()) if r.get("tag") == "v2_sex"],
                       present=list(tc.present_after or []))
    tc.now_ev = ne
    evs = UNLOCK.check(tc.save, tc.now_after, tc.turn, record=host.record, now_ev=ne)
    tc.unlock_events = list(getattr(tc, "unlock_events", None) or []) + evs
    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [
        b for e in evs if e.get("show") == "toast"
        for b in [H._badge(tc, e["who"], "🔓", e["name"] + ("" if e["op"] == "on" else " (ย้อนกลับ)"))] if b]
    marks_now(host, tc, recs, noted, ne)
    # PEAKCLOSE × FB9 F1 · an open intimate aim waits for a climax (shortplan._peak_done) — the climax is now known only
    # after the prose, so the caught ones go into each open plan's own memory; the next turn's plans_now moves it on.
    from . import shortplan as SP
    caught = PEAKCATCH.machine_done(tc)
    if caught and SP.ENABLED:
        for a in dict.fromkeys(list(tc.present_after or []) + list(getattr(tc, "present", None) or [])):
            p = SP.state(tc.save.db, a) if a != PC else None
            if p:
                got = p.setdefault("peak_people", {})
                for x in caught:
                    got[x] = True
                SP.save_state(tc.save.db, a, p)


def marks_now(host, tc, recs, noted, ne=None):
    """MARK M2 · after the unlocks: this turn's own events (a climax · its rung · the act · whatever was counted) → every
    special mark: what came true comes on, what ran out goes off. The Narrator reads the on-ones ([MARK]); the turn
    one came on carries its directive; a toast floats when the author asked for one."""
    from . import marks as MK
    if ne is None:
        ne = MK.now_events(tc.save, getattr(tc, "intim_out", None) or [], noted,
                           labels=[r for r in recs or [] if r.get("tag") == "v2_sex"], present=list(tc.present_after or []))
    evs = MK.check(tc.save, tc.now_after, tc.turn, ne, record=host.record,
                   forced=getattr(tc, "mark_ask", None))     # PLAYAID M · marks the Auditor judged this turn
    tc.mark_events = evs
    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + mark_badges(tc, evs)


def mark_badges(tc, evs) -> list:
    """PLANSHORT P2 · every mark shows, and one person's marks of a turn are ONE badge (anna had 6 at once → six 10 s
    cards; the queue would hold the screen for a minute). `show:"hidden"` is the author's own silence, not the default."""
    by = {}
    for e in evs or []:
        if e.get("op") != "on" or e.get("show") == "hidden" or e.get("repeat"):
            continue
        by.setdefault(e.get("who"), []).append(e.get("name") or e.get("id"))
    return [b for who, names in by.items()
            for b in [H._badge(tc, who, "🏷", " · ".join(dict.fromkeys(names)))] if b]


def lewd_floats(tc) -> list:
    """10-23 (เจ้านาย: "เมื่อค่าลามกติดให้เด้งเหมือนป้ายพิเศษ") · this turn's lewd acts float like a special mark's toast —
    one line per person (the release first, else their last act), and the one forced out by arousal past 90."""
    from . import lewd as LEWD
    save, by, out, n = tc.save, {}, [], {}
    for r in getattr(tc, "recs", None) or []:
        if r.get("tag") == "v2_lewd" and r.get("who") and r.get("act"):
            n[r["who"]] = n.get(r["who"], 0) + 1           # FB9 F5 · a time skip's many acts: ONE badge per person, ×count
            if not (by.get(r["who"]) or {}).get("release"):
                by[r["who"]] = r
    bw = LEWD.table().get("badge") or {}
    for a, r in by.items():
        bits = [LEWD.act_text(save, a, r["act"], r.get("to"))]
        if r.get("place") and r["place"] in save.places:   # FB9 F5 · where · hidden or open
            bits.append(bw.get("at", "ที่") + save.place_name(r["place"]))
        bits.append(bw.get("open", "เปิดเผย") if r.get("open") else bw.get("hidden", "แอบ"))   # off-screen = they think nobody sees
        if n.get(a, 0) > 1:
            bits.append(bw.get("times", "×{n}").replace("{n}", str(n[a])))
        b = H._badge(tc, a, "🫣", " · ".join(x for x in bits if x))
        if b:
            out.append(b)
    for r in getattr(tc, "recs", None) or []:
        # 12-07 · only when the exit really went in — a forced try whose exit was refused left them in the scene
        if r.get("tag") == "v2_force_out" and r.get("who") and r["who"] not in by and "exit" in (r.get("added") or []):
            b = H._badge(tc, r["who"], "🫣", (LEWD.table().get("force") or {}).get("name", "") + " — ขอตัวออกไปช่วยตัวเอง")
            if b:
                out.append(b)
    return out


def call_op(host, tc, ev):
    """UNLK 9 · `call` — the player asked to be called something: yes → the word from now on · sometimes → kept as the
    second word (when the mood allows) · no → nothing is written, the refusal is played. The play layer
    (Actors/<who>/speech_play.json) — undo/reset carry it; the author's card is never touched."""
    from . import vars as V
    fp = tc.save.db / "Actors" / ev["who"] / "speech_play.json"
    d = V.speech_play(tc.save.db, ev["who"])
    acc = ev.get("accept") or "yes"
    if acc in ("yes", "sometimes"):
        slot = "call" if acc == "yes" else "alt"
        d[slot] = dict(d.get(slot) or {}, **{ev["to"]: ev["word"]})
        save_write(fp, d)
    who, to = tc.save.name(ev["who"]), tc.save.name(ev["to"])
    tc.change_lines.append({"yes": f'{who}ยอมเรียก{to}ว่า "{ev["word"]}" ตั้งแต่นี้',
                            "sometimes": f'{who}ยอมเรียก{to}ว่า "{ev["word"]}" แค่บางครั้ง (ยังติดคำเดิม)',
                            "no": f'{who}ไม่ยอมเรียก{to}ว่า "{ev["word"]}" — เล่นการปฏิเสธตามนิสัย'}[acc])
    host.record({"tag": "v2_call", "turn": tc.turn, "who": ev["who"], "to": ev["to"], "word": ev["word"], "accept": acc})


def status_op(host, tc, ev):
    """GROW B · the heart (and/or the role) of a pair, checked again on the real save (③ checked it already) and written.
    NPC↔NPC: both sides (a lover is a lover both ways) · NPC→PC: their side only (the PC's heart is the player's).
    A heart with a tier floor lifts the NPC at once."""
    save, day = tc.save, tc.now_after // 1440
    a, b = ev["who"], ev["to"]
    heart, role = str(ev.get("heart") or "").strip(), str(ev.get("role") or "").strip()
    out = {"tag": "v2_status", "turn": tc.turn, "who": a, "to": b}
    lines = []
    if heart:
        why, target = REL.heart_check(save, a, b, heart, day, ev.get("why") or "")
        if why and ev.get("_heart"):                     # SHIPPLAY 12-27 · judged at ③ on how things stood when the turn began: the turn's
            why, target = None, ev["_heart"]             # own hug (jealous of the other one) had just undone the wedding it was part of
        if why:
            host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "status", "why": why, "path": "apply"})
            return
        was = REL.heart_toward(save.db, a, b)
        for x, y in ((a, b), (b, a)) if b != PC else ((a, b),):
            REL.set_heart(save.db, x, y, target, ev.get("words") or "", day, tc.turn, "play")
        out.update({"heart": target, "was": (was or {}).get("id")})
        lines.append(f"{save.name(a)}กับ{save.name(b)}: " + ("ไม่มีสถานะหัวใจแล้ว" if target == "none" else
                                                           REL.heart_words(REL.load(save.db, a, b), save.db)))
        if b == PC and target != "none":
            fl = (REL.heart_row(save.db, target) or {}).get("tier_floor")
            if fl and TI.raise_now(save, a, fl):
                out["tier"] = fl
    if role:
        back = {"เจ้านาย": "ลูกน้อง", "ลูกน้อง": "เจ้านาย"}                # the role seen from the other side
        for x, y in ((a, b), (b, a)) if b != PC else ((a, b),):
            rec = REL.meet(save.db, x, y, day)
            if rec is not None:
                rec["label"] = role if x == a else back.get(role, role)
                REL.save(save.db, x, y, rec)
        out["role"] = role
        lines.append(f"{save.name(a)}กับ{save.name(b)}: เป็น{role}")
    tc.change_lines += lines
    host.record(out)


def heart_short(tc) -> list:
    """SHIPPLAY 12-27 · a standing the plan gave that only lacks its reason (within the table's slack): the refusals, to ask once.
    Live: a wedding between three who said yes was dropped for it, and the game kept them as lovers."""
    return [r["why"] for r in tc.checked.get("rejected") or [] if r.get("t") == "status" and "give the story's reason" in str(r.get("why"))]


def heart_unlabelled(tc) -> list:
    """GROW B · the player's words speak of love or the pair's standing (hearts.json ask_words), the plan has no status
    label, and someone with a card is here → who could be meant. [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") == "status" for p in ch["labels"].values() for ev in p):
        return []
    low = tc.player_input.lower()
    if not any(w.lower() in low for w in REL.hearts(tc.save.db).get("ask_words") or []):
        return []
    cast = [c.get("id") for c in (ch.get("plan") or {}).get("cast") or [] if c.get("id")]
    return [a for a in dict.fromkeys(cast + list(tc.present)) if a in tc.save.actors and a != PC]


def town_cond(save, pid) -> dict:
    """6D.4 · the town around `pid`: its realm bands (food · unrest) — how its people look and what the Narrator hears."""
    st = POP.settlement_of(save, pid)
    if not st:
        return {}
    b = REALM.bands(save, "place", st)
    return {"town": st, "food_band": b.get("food", ""), "unrest_band": b.get("unrest", ""), "bands": b}
