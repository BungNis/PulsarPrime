"""Scene ops: picks, leaving, consent, sex_op, poses

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import away as AWAY
from . import brain as BRAIN
from . import depth as DEPTH
from . import intim as INTIM
from . import knows as KNOWS
from . import lewd as LEWD
from . import mess as MESS
from . import poses as POSES
from . import powers as POWERS
from . import restraint as RESTRAIN
from . import store
from . import tiers as TI
from .beat import registry as REG
from .scene import PC
import json
from web.engine._host import TURN as H

# ── moved code ──
def brain_picks(host, tc, bc):
    """5D.4 ⑤ · the cast line's `pick` against the menu each NPC was given at ①. A pick (decided by the machine, or chosen
    by the Auditor from a close menu) that goes somewhere becomes an exit label, a body act a need label — checked by
    the same registry as the Auditor's own labels (a label the engine writes is not trusted more). A person the Auditor
    left out of the cast keeps doing the machine's pick quietly — no exit with no prose behind it (lesson routine_lane:
    the model that sees the scene has the last word)."""
    if not tc.minds:
        return
    save = tc.save
    types = REG.load_types()
    cast = {c["id"]: c for c in tc.plan["cast"] if c.get("id")}
    labels = tc.checked["labels"]
    had = [e for p in labels.values() for e in p]
    bc.path = "always"
    tr = TI.tiers(save)
    for a, d in tc.minds.items():
        keys = {o["key"]: o for o in d["options"]}
        c = cast.get(a)
        pk = (c or {}).get("pick")
        chosen = keys.get(pk)
        if c is None:
            how = "not_in_cast"
        elif pk is None:
            how = "no_pick"
        elif pk == "other":
            how = "other"
        elif chosen is None:
            how = "bad_pick"
        elif d["mode"] == "ai":
            how = "ai_pick"
        else:
            how = "followed" if pk == d["pick"] else "overridden"
        added = []
        if chosen and chosen.get("act") == "pursue" and how in ("followed", "ai_pick", "other") and a != PC:
            from . import shortplan as SP                # PLANSHORT P7 · the pick starts their own short plan
            pl = SP.start_auto(save, a, chosen.get("target") or PC, tc.now_min, tc.turn)
            if pl:
                host.record({"tag": "v2_shortplan", "turn": tc.turn, "op": "start", "who": a,
                             "id": pl.get("pid"), "name": pl.get("title")})
                b = H._badge(tc, a, "🎯", f"แผน: {pl.get('title')}")
                if b:
                    tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]
        if chosen:
            for ev in H._effect_labels(tc, a, chosen, had):
                why = REG.check_label(ev, bc, types)
                if why is None:
                    mod = types[ev["t"]]
                    if hasattr(mod, "claim"):
                        mod.claim(ev, bc)
                    labels["always"].append(ev)
                    added.append(ev["t"])
                    if ev["t"] == "exit":
                        # live 5D run a T6: the Auditor echoed gerd's meal@inn but its beats kept him at his post — the
                        # exit moved him, the prose did not. Like a forced beat (3.5.1), the machine says it in `end`.
                        tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} — แล้ว{save.name(a)}ออกไปที่{save.place_name(ev['to'])} ({chosen['th']})"
                        host.record({"tag": "beat_brain_exit_appended", "turn": tc.turn, "who": a, "to": ev["to"]})
                else:
                    host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": ev["t"], "why": f"brain:{why}", "path": "always"})
        if c and "need" not in added and _talks_asleep(tc, a, c, had):   # TRUEHEART 12-27 · ยานขนส่ง: she drank coffee and talked for 13 turns, "asleep" all the while
            up = {"t": "need", "who": a, "act": BRAIN.table()["asleep"]["end_event"]}
            if REG.check_label(up, bc, types) is None:
                labels["always"].append(up)
                added.append("need")
        top = keys.get(d["pick"]) if d["mode"] == "machine" else None
        if top and top.get("force") and not added and pk != d["pick"]:
            forced = _force_out(host, tc, bc, types, labels, a, top, had)   # 10-20 AWAY · arousal past 90: they go anyway
            if forced:
                added, how, chosen = forced, "forced", top
        left = _leave_fallback(host, tc, bc, types, labels, a, c, had) if c and how != "forced" else None   # 10-20 LEAVE
        if left:
            added += left
            how = "leave_fallback"
        bg = keys.get(d["pick"]) if how == "not_in_cast" and d["mode"] in ("machine", "held") and tr.get(a) == "extra" else None
        if bg and bg.get("go"):
            # 5.10 live run (2026-10-02): a lunchtime crowd of extras nobody cast stayed in the inn till midnight — 12 of
            # them had 'bed@home' decided at 22:00. An extra in the background has no card and no lines (one entry on
            # [ALSO HERE]), so leaving needs no prose: the machine's exit goes through the same registry. Main/support
            # people still leave only when the Auditor casts them (the lesson above).
            for ev in [e for e in H._effect_labels(tc, a, bg, had) if e["t"] == "exit"]:
                why = REG.check_label(ev, bc, types)
                if why is None:
                    types["exit"].claim(ev, bc)
                    labels["always"].append(ev)
                    added.append("exit")
                    how = "background_exit"
                else:
                    host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "exit", "why": f"brain:{why}", "path": "always"})
        doing = chosen or (keys.get(d["pick"]) if how in ("not_in_cast", "background_exit") and d["mode"] in ("machine", "held") else None)
        if how == "leave_fallback":
            doing = None                                 # LEAVE · gone: never held as 'with the PC' (W17) on the way out
        elif how == "other" and tr.get(a) != "extra" and _with_pc(c, a, labels):
            # W17 · the Auditor kept them with the PC against their menu (probe 10-10: liz walked into the forest with
            # the PC 4/4 turns on 'other', and nothing remembered it — the next turn the routine was 'decided' again):
            # held as attend:pc for its hour, so the scene goes on until it gives them a reason to leave
            doing = keys.get(f"attend:{PC}") or BRAIN.option("attend", urg=1, target=PC)
        cur = BRAIN.state(save.db, a).get("doing") or {}
        if doing and doing["key"] == f"attend:{PC}" and cur.get("key") == doing["key"] and tc.now_min >= int(cur.get("until", 0)):
            cur = {}                                         # W17 · still with the PC after the hour: chosen again = held again
        if doing and cur.get("key") != doing["key"]:
            BRAIN.commit(save.db, a, doing, tc.now_min, tc.turn, "ai" if how in ("ai_pick", "other") else "machine")
        else:
            BRAIN.seen(save.db, a, tc.turn)
            bst = BRAIN.state(save.db, a) if doing and doing.get("slot") else None
            if bst is not None and BRAIN.mark_slot(bst, doing, tc.now_min):   # STABLE 3 · the same act, a new slot
                BRAIN.save_state(save.db, a, bst)
        tc.brain.append({"who": a, "mode": d["mode"], "how": how, "pick": pk, "decided": d["pick"], "labels": added})
        host.record({"tag": "v2_brain", "turn": tc.turn, **tc.brain[-1]})


def _talks_asleep(tc, a, c, had) -> bool:
    """The plan gives lines to someone whose body still says asleep → they are up. Not when they fall asleep in this very turn, are
    taken in their sleep, or are held under by a power."""
    says = c.get("say") if isinstance(c.get("say"), list) else [c.get("say")]
    if not any(isinstance(x, dict) and str(x.get("gist") or "").strip() or isinstance(x, str) and x.strip() for x in says):
        return False
    if not BRAIN.is_asleep((getattr(tc, "states_pre", {}).get(a) or {}).get("values")):
        return False
    if any(e.get("who") == a and e.get("t") == "need" or e.get("consent") == "asleep" and a in (e.get("who"), e.get("with")) for e in had):
        return False
    return not any(e.get("by") not in (None, a) for e in POWERS.active(tc.save, a, tc.now_min).values())


def _force_out(host, tc, bc, types, labels, a, o, had) -> list:
    """10-20 AWAY · the machine's pick was forced (lewd.json force: arousal ≥ 90) and the plan kept them here (other ·
    no pick · left out of the cast): the exit goes in anyway, said in `end` — unless the plan has a sex label for them
    this turn (เจ้านาย's one exception: a sex scene)."""
    save = tc.save
    if any(e.get("t") == "sex" and a in (e.get("who"), e.get("with"), e.get("into")) for e in had):
        host.record({"tag": "v2_force_skip", "turn": tc.turn, "who": a, "why": "sex_label"})
        return []
    # 12-07 (เจ้านาย: "ข้ามเวลา ... ขึ้นป้ายแต่ตัวละครยังอยู่กับเรา") · a time skip or a sleep is not the moment to slip
    # away mid-scene: the skip/sleep systems own where people are then
    if int(tc.skip_min or 0) + int(getattr(tc, "jumped", 0) or 0) >= H.JUMP_FLOAT_MIN:
        host.record({"tag": "v2_force_skip", "turn": tc.turn, "who": a, "why": "time_skip"})
        return []
    if any(BRAIN.is_asleep((store.load(save.db, "actor", x) or {}).get("values")) for x in (a, PC)):
        host.record({"tag": "v2_force_skip", "turn": tc.turn, "who": a, "why": "asleep"})
        return []
    out = []
    for ev in H._effect_labels(tc, a, o, had):
        why = REG.check_label(ev, bc, types)
        if why is not None:
            host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": ev["t"], "why": f"force:{why}", "path": "always"})
            continue
        mod = types[ev["t"]]
        if hasattr(mod, "claim"):
            mod.claim(ev, bc)
        labels["always"].append(ev)
        out.append(ev["t"])
        if ev["t"] == "exit":
            tc.plan["beats"]["end"] = (f"{tc.plan['beats']['end']} — แล้ว{save.name(a)}ก็ทนไม่ไหว ขอตัวด้วยข้ออ้างสั้นๆ "
                                       f"แล้วรีบออกไปที่{save.place_name(ev['to'])} (อารมณ์ค้างจนต้องไปจัดการตัวเองที่ลับตา — ห้ามเล่าสิ่งที่ทำข้างใน)")
    host.record({"tag": "v2_force_out", "turn": tc.turn, "who": a, "added": out})
    return out


def gone_in_beats(tc) -> list:
    """10-20 AWAY · people out on an errand (not back yet) whom the plan's beats or cast still have here — live probe A4:
    the enter was refused, yet `mid` had Liz walk out of the kitchen with a towel, and the prose followed the beats."""
    save, plan = tc.save, tc.checked.get("plan") or {}
    text = json.dumps([plan.get("beats"), [{k: c.get(k) for k in ("do", "say")} for c in plan.get("cast") or []]], ensure_ascii=False)
    out = []
    for a in save.npcs():
        if a in (tc.present or []) or not AWAY.until(save.db, a, tc.now_min):
            continue
        card = save.actors.get(a) or {}
        if any(n and len(str(n)) >= 2 and str(n) in text for n in {save.name(a), card.get("short"), card.get("alias")}):
            out.append(a)
    return out


def intent_marks(host, tc):
    """STABLE 2 (10-24) · each cast line's `next` → the person's brain file (brain.set_intent): the clock's schedule does
    not take them anywhere else until it is done (เจ้านาย: "ระบบดันพยายามส่ง NPC กลับมาทั้งที่ก่อนหน้านี้บอกว่าจะไปนอนแล้ว")."""
    save = tc.save
    for c in tc.plan.get("cast") or []:
        a, nx = c.get("id"), c.get("next")
        if not nx or a == PC or a not in save.actors:
            continue
        it = BRAIN.set_intent(save.db, a, nx, tc.now_min, tc.turn)
        host.record({"tag": "v2_intent", "turn": tc.turn, "who": a, **{k: v for k, v in it.items() if k != "turn"}})


def next_unlabelled(tc) -> list:
    """STABLE 2 · ป้ายใหม่ต้องมีถามซ้ำ: a named person whose own plan line leaves the scene or goes to bed (leave.read — the
    words only ASK, the planner answers) with no `next` → their ids. A forced or brain-made exit is added later and
    never asked here."""
    from . import leave as LV
    out = []
    for c in tc.checked["plan"].get("cast") or []:
        a = c.get("id")
        if a and a != PC and not c.get("next") and LV.read(c.get("do")):
            out.append(a)
    return out


def away_marks(host, tc, labels):
    """10-20 AWAY · after the where-ops: each NPC exit gets its errand time (away.json floor · the label's min) — and a
    forced lewd exit its release at once, in the room it went to (the time is the act's)."""
    save = tc.save
    cast = {c["id"]: c for c in tc.plan.get("cast") or [] if c.get("id")}
    forced = {b["who"] for b in getattr(tc, "brain", None) or [] if str(b.get("decided") or "").startswith("seek_private")}
    for ev in labels:
        if ev.get("t") != "exit" or ev.get("who") == PC:
            continue
        a = ev["who"]
        if a in (getattr(tc, "where_held", None) or []):    # LWFIX 12-13 · their where-op had no way: they never left, no errand
            continue
        if a in (getattr(tc, "tremor_held", None) or []):   # FACEHAB H2 12-12 · their exit was held (weak legs): no errand, no forced release
            continue
        if a in forced:
            lw = AWAY.table()["lewd"]
            e = LEWD.release_now(save, a, tc.now_min, tc.seed, tc.turn, record=host.record) if LEWD.forced(save, a, tc.now_min) \
                or LEWD.seeking(save, a) else {}
            mins, what = max(int(lw["min"]), int(e.get("mins") or 0)), lw["th"]
        else:
            mins, what = AWAY.minutes(ev.get("for"), ev.get("min"), (cast.get(a) or {}).get("do"))
            if not mins and not ev.get("for") and H._asked(tc, a):   # probe A3: "ช่วยไปเอาน้ำในครัวมาให้หน่อย" — her line
                mins, what = AWAY.minutes(None, None, tc.player_input)   # only 'went toward the kitchen'
        if mins and AWAY.until(save.db, a, tc.now_min) >= int(tc.now_min) + mins:
            continue                                      # LWFIX 12-13 · already on a longer hold (a far where-op): an errand never shortens it
        if mins:
            AWAY.mark(save.db, a, tc.now_min, mins, what, ev.get("to"))
            if a not in forced:
                tc.away_new = getattr(tc, "away_new", []) + [(a, ev.get("to"), what, int(tc.now_min) + mins)]
            host.record({"tag": "v2_away", "turn": tc.turn, "who": a, "to": ev.get("to"), "min": mins, "for": what})
    _lodge_marks(host, tc, labels)


def _moved_in(save, ev, now_min: int) -> bool:
    """The exit came bare (no `stay`, no errand — 1 of 4 live send-offs): walking to somebody else's home for nothing named = staying there."""
    if ev.get("stay") or str(ev.get("for") or "").strip() or ev.get("min") or AWAY.until(save.db, ev["who"], now_min) or AWAY.at_home(save, ev["who"], ev["to"]):
        return False
    return any(x != ev["who"] and AWAY.at_home(save, x, ev["to"]) for x in {PC, *save.actors})


def _lodge_marks(host, tc, labels):
    """ZOMFIX 12-30 · who stays the nights elsewhere (`lodge`) · back in their own home with the PC = the stay is over."""
    save, held = tc.save, set(getattr(tc, "where_held", None) or []) | set(getattr(tc, "tremor_held", None) or [])
    told = {ev["who"]: ev["at"] for ev in labels if ev.get("t") == "lodge"}
    told.update({ev["who"]: ev["to"] for ev in labels if ev.get("t") == "exit" and ev.get("who") != PC and (ev.get("stay") == "nights" or _moved_in(save, ev, tc.now_min))})
    for a, at in told.items():
        if a not in held or save.where(a) == at:
            host.record({"tag": "v2_lodge", "turn": tc.turn, "who": a, "at": AWAY.set_lodge(save, a, at)})
    for a in save.present(save.here()):
        if a != PC and a not in told and AWAY.lodge(save, a) and AWAY.at_home(save, a, save.where(a)) \
                and not AWAY.until(save.db, a, tc.now_min):   # … not while they are only there on an errand
            AWAY.set_lodge(save, a)
            host.record({"tag": "v2_lodge", "turn": tc.turn, "who": a, "at": ""})


def _leave_fallback(host, tc, bc, types, labels, a, c, had) -> list:
    """10-20 LEAVE · the cast line says `a` leaves (or goes to bed) and no exit/move came for them → the machine's exit
    (their bedroom at night · home · next door) and, going to bed in the evening/night, the sleep itself (sleep.start —
    not sleepy yet does not matter: they were sent to bed and went). → the label kinds added."""
    from . import leave as LV
    if any(e.get("who") == a and e.get("t") in ("exit", "move") for p in labels.values() for e in p):
        return []
    kind = LV.read(c.get("do"))
    if not kind and AWAY.row_of(c.get("do")) and LV.named(tc.save, tc.here, c.get("do"), a):
        kind = "leave"                                   # 10-20 AWAY · an errand to a room the line names ('ไปเอาน้ำในครัว')
    if not kind:
        return []
    if kind == "leave" and LV.sent_to_bed(tc.player_input):
        kind = "bed"                                     # live T23: "ขึ้นไปนอนเถอะ" … and he went up
    save = tc.save
    to = LV.target(save, a, kind, tc.here, tc.now_min, c.get("do"))
    if not to:
        return []
    out = []
    ev = {"t": "exit", "who": a, "to": to}
    why = REG.check_label(ev, bc, types)
    if why is not None:
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "exit", "why": f"leave:{why}", "path": "always"})
        return []
    types["exit"].claim(ev, bc)
    labels["always"].append(ev)
    out.append("exit")
    if kind == "bed" and LV.night(tc.now_min) and not any(e.get("who") == a and e.get("t") == "need" for e in had) \
            and not BRAIN.is_asleep((getattr(tc, "states_pre", {}).get(a) or {}).get("values")):
        sl = {"t": "need", "who": a, "act": BRAIN.table()["asleep"]["start_event"]}
        if REG.check_label(sl, bc, types) is None:
            labels["always"].append(sl)
            out.append("need")
            bst = BRAIN.state(save.db, a)                # held asleep till morning: the schedule's alarm does not call them
            bst.pop("doing", None)
            BRAIN.save_state(save.db, a, dict(bst, bed_until=LV.morning(tc.now_min)))
    host.record({"tag": "v2_leave_fallback", "turn": tc.turn, "who": a, "to": to, "kind": kind, "added": out})
    return out


def _with_pc(c, a, labels) -> bool:
    """W17 · a cast line that is WITH the PC: something said or done toward the PC (`to` pc, or no `to`), or a move
    to where the PC moves this turn."""
    if (c.get("say") or c.get("do")) and c.get("to", PC) in (PC, None, ""):
        return True
    moves = {e.get("who"): e.get("to") for p in labels.values() for e in p if e.get("t") == "move"}
    return a in moves and moves.get(PC) is not None and moves[a] == moves[PC]


def _effect_labels(tc, a, o, had) -> list:
    """What the machine does for a pick: going somewhere → exit · a body act the place allows → need. Never a second
    label of the same kind for the same person (the Auditor's own wins)."""
    save = tc.save
    mine = [e for e in had if e.get("who") == a]
    if o.get("go") and o["go"] in save.places:
        if not any(e.get("t") in ("exit", "move") for e in mine):
            return [{"t": "exit", "who": a, "to": o["go"]}]
        return []
    act = o.get("need")
    if act and not any(e.get("t") == "need" for e in mine) and BRAIN.can_do(save, a, tc.here, act):
        return [{"t": "need", "who": a, "act": act}]
    if o["act"] not in BRAIN.SLEEP_ACTS and BRAIN.is_asleep((getattr(tc, "states_pre", {}).get(a) or {}).get("values")) \
            and not any(e.get("t") == "need" for e in mine):
        return [{"t": "need", "who": a, "act": BRAIN.table()["asleep"]["end_event"]}]   # a sleeper who picked something else gets up first
    return []


def act_mins(tc) -> int:
    """EXPMIN · the game minutes this turn's acts took: not the road, and not the night they slept after it (TRUEHEART 12-27 · ยานขนส่ง
    T110: one embrace, "we sleep, I wake at seven" — 689 minutes of experience)."""
    m = max(0, int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0))
    sleep = BRAIN.table()["asleep"]["start_event"]
    labels = (getattr(tc, "checked", None) or {}).get("labels") or {}
    slept = getattr(tc, "said_sleep", False) or any(e.get("t") == "need" and e.get("act") == sleep
                                                    for p in ("always", getattr(tc, "path", None)) for e in labels.get(p) or [])
    return min(m, int(INTIM.ctable()["act_turn_cap_min"])) if slept else m


def act_cl_mins(tc) -> int:
    """CLIMAX C7 (live ข้างบ้าน T24-T32: an act going on was sized 'task' = 30 min every other turn — 174 game minutes for
    nine beats) · the minutes a turn's act counts into the near-finish meter: at most climax.act_turn_cap_min, unless the
    player skipped the time themselves (jump) — then all of it."""
    m = act_mins(tc)
    return m if getattr(tc, "jumped", None) else min(m, int(INTIM.ctable()["act_turn_cap_min"]))


def power_consent(host, tc, ev):
    """PEEK P4 (consent: void) · one of the pair is under the other's charm/control/sleep power and would not have taken
    it on their own (RESTRAIN.willing) → the label is forced, and the power's holder is the one who did it (power_by ·
    machine_crimes → sexual_assault). The PC's own yes is the player's (14.4): never rewritten."""
    save = tc.save
    a, b = ev.get("who"), ev.get("with")
    if not a or not b or a == b or ev.get("power_by"):
        return
    for x, y in ((a, b), (b, a)):
        if y == PC:
            continue
        for pid, e in POWERS.active(save, y, tc.now_after).items():
            if e.get("consent") == "void" and e.get("by") == x and not RESTRAIN.willing(save, y, x, tc.now_after):
                ev["consent"], ev["power_by"], ev["power_to"] = "forced", x, y
                host.record({"tag": "v2_power_consent", "turn": tc.turn, "by": x, "to": y, "id": pid})
                tc.power_lines = (getattr(tc, "power_lines", None) or []) + [
                    f"{save.name(y)}ไม่ได้เต็มใจจริง — ยอมเพราะพลังของ{save.name(x)} (เท่ากับไม่ยินยอม)"]
                return


def power_breaks(host, tc):
    """PEEK P4 (breaks_on) · an unseen one who touched someone (a sex label with another) or struck (a wound `by`) shows."""
    save = tc.save
    labels = tc.checked["labels"]["always"] + tc.checked["labels"].get(tc.path, [])
    for a in [PC] + list(tc.present_after or []):
        on = POWERS.is_on(save, a, tc.now_after, "invisible")
        if not on:
            continue
        hit = []
        if "touch" in (on.get("breaks_on") or []):
            hit += [e for e in labels if e.get("t") == "sex" and a in (e.get("who"), e.get("with")) and e.get("who") != e.get("with")]
        if "attack" in (on.get("breaks_on") or []):
            hit += [e for e in labels if e.get("t") == "wound" and e.get("by") == a]
        if hit:
            POWERS.drop_on(save.db, a, on["id"])
            tc.power_lines = (getattr(tc, "power_lines", None) or []) + [f"{save.name(a)}หลุดจากการล่องหน — ปรากฏตัวให้เห็นแล้ว"]
            host.record({"tag": "v2_power_break", "turn": tc.turn, "who": a, "id": on["id"], "by": hit[0].get("t")})


def tender_op(host, tc, ev, states):
    """TRUEHEART 12-27 · affection: no meter, no axis, no experience. The pair may stand one rung closer, and whoever saw it, saw it."""
    power_consent(host, tc, ev)                          # PEEK P4 · a kiss somebody's power made them give is no affection
    if ev.get("consent") == "forced":
        return H.sex_op(host, tc, ev, states)
    save = tc.save
    act = INTIM.act_id(ev["act"]) or ev["act"]
    stage = INTIM.climb(save, ev["who"], ev["with"], min(2, int(INTIM.act_spec(act)["stage"])))
    f = KNOWS.add_fact(save.db, "intimate", [ev["who"], ev["with"]], f"{save.name(ev['who'])}กับ{save.name(ev['with'])}: {INTIM.act_th(act, None)}",
                       "small", tc.now_after, tc.turn)
    here = [a for a in tc.present_after if not BRAIN.is_asleep((states.get(a) or {}).get("values"))]
    seen = KNOWS.witness(save, f, H._pc_eyes(tc) + here, tc.now_after)
    INTIM.jealousy(save, f, seen, tc.now_after // 1440, tc.turn, host.record)
    host.record({"tag": "v2_tender", "turn": tc.turn, "who": ev["who"], "with": ev["with"], "act": act, "stage": stage})


def sex_op(host, tc, ev, states):
    """5F.1 · one sex label: meters, peaks, the ladder, the axes, the cycle — then what people saw (a fact) and the
    jealousy of those on the ladder with the PC who now know."""
    save = tc.save
    asleep = {a for a in tc.present_after if BRAIN.is_asleep((states.get(a) or {}).get("values"))}
    here = [a for a in tc.present_after if a not in asleep]
    pcp, _lift = INTIM.pc_pose(tc.player_input)          # SIZEPLAY S1 · a mouth act the wrong way round is turned first
    INTIM.mouth_side(ev, {**{c.get("id"): INTIM.pose_of(c.get("pos")) for c in (getattr(tc, "plan", None) or {}).get("cast") or []
                             if c.get("id")}, PC: pcp})
    pose_prep(tc, ev)                                    # POSES · the player's pose wins · a held one goes on
    power_consent(host, tc, ev)                          # PEEK P4 · a yes made by a power is no yes
    out = INTIM.apply_sex(save, ev, tc.now_after, tc.seed, tc.turn, witnesses=here,
                          share=getattr(tc, "intim_share", None), once=getattr(tc, "intim_once", None),   # MULTI
                          mins=act_mins(tc),   # EXPMIN · the act's time, not the road
                          cl_mins=act_cl_mins(tc))                                 # CLIMAX C7 · a beat is a few minutes
    DEPTH.attach(save, ev, out, tc.player_input, tc.turn, now_min=tc.now_after, place=tc.here_after)   # SIZEPLAY · ANATOMY · DEPTHFIX
    DEPTH.spray(save, ev, out, tc.player_input, tc.turn, now_min=tc.now_after)   # CUMFX · force · reach · outside · overflow · a long release
    for _p in dict.fromkeys([ev.get("who"), ev.get("with")] + list(out.get("pair") or [])):   # VOICEPLAY V3 · everyone in the act: the scene goes on
        if _p:
            try:
                MESS.note_act(save, _p, tc.now_after, tc.here_after)
            except Exception:
                pass
    tc.intim_out = (getattr(tc, "intim_out", None) or []) + [out]
    INTIM.face_turn(save, ev, out, tc.now_after, tc.turn, mins=max(0, int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0)))   # FB9 F3 · the face level, every intimate turn (held · climbs · never jumps back)
    # DEPTHFIX · a gate the story just opened inside this scene — one badge, the receiver named
    for _who, _f in (out.get("fit") or {}).items():
        if ((_f.get("depth") or {}).get("opened_this_turn")):
            _b = H._badge(tc, _who, "🔓", DEPTH.gate_badge(_f["depth"]))     # DEPTH2 12-07 · names the gate
            if _b:
                tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [_b]
    rl = out.get("roles") or {}                          # ACTS · what the act was for each body (counted: sex.fin · TIMES come from tally.times)
    pres = pose_after(host, tc, ev, out)                 # POSES · held on both bodies · first time · stamina · where it landed
    from . import stamina as STAMINA
    STAMINA.sync_states(tc.save, states)                # FB9 F3 · a later event op must not save the strength from before the act
    group_after(host, tc)                                # POSES · 3-4 people in this turn's labels → their group arrangement
    host.record({"tag": "v2_sex", "turn": tc.turn, **{k: v for k, v in ev.items() if k != "t"}, "act": out.get("act") or ev["act"],
                 "fat": pres.get("fat") or None,
                 "peaked": out["peaked"],
                 "rungs": out["rungs"], "row": out["row"], "stage": out["stage"],
                 "conceived": bool(out["conceived"]), "sti": out["sti"], "moved": out["moved"], "chain": out["chain"],
                 "relabeled": out.get("relabeled"), "fit": out.get("fit"), "cl": out.get("cl"),
                 "cum": out.get("cum"), "condom": out.get("condom"), "face": out.get("face"),
                 "ar": {x: INTIM.body(save.db, x).get("ar") for x in (out.get("cl") or {})},
                 "gave": [a for a, r in rl.items() if r.get("give")], "got": [a for a, r in rl.items() if r.get("get")],
                 "lead": next((a for a, r in rl.items() if r.get("lead")), None),
                 "into": next((a for a, r in rl.items() if r.get("inside")), None)})
    weight = "small" if ev.get("consent") in ("willing", "asleep") else "big"   # SNEAK · asleep: no news of it travels
    got = next((a for a, r in rl.items() if r.get("get")), ev["with"])
    act_w = INTIM.act_th(out.get("act") or ev["act"], (save.actors.get(got) or {}).get("sex"))
    f = KNOWS.add_fact(save.db, "intimate", list(dict.fromkeys([ev["who"], ev["with"]])),
                       f"{save.name(ev['who'])}กับ{save.name(ev['with'])}: {act_w}" if ev["who"] != ev["with"]
                       else f"{save.name(ev['who'])}: {act_w}", weight, tc.now_after, tc.turn)
    seen = KNOWS.witness(save, f, H._pc_eyes(tc) + here, tc.now_after)
    INTIM.jealousy(save, f, seen, tc.now_after // 1440, tc.turn, host.record)
    RESTRAIN.after_sex(save, ev, tc.now_after, tc.turn, witnesses=here, record=host.record)   # RESTRAIN · NTR · the doer's cost


def pose_prep(tc, ev):
    """POSES · before the act is applied: a pose the player named is LOCKED onto a label the PC is in (when the pose is one
    of this act's) · the player's how (mods) and where it lands (at) join it · a label with no pose keeps the one the pair
    already held last turn (the arrangement goes on until something changes it)."""
    save = tc.save
    pk = getattr(tc, "pose_pick", None) or {}
    act = INTIM.act_id(ev.get("act")) or ev.get("act")
    if PC in (ev.get("who"), ev.get("with")):
        r = POSES.spec(pk.get("pose"), save.db)
        if r and (act in (r.get("acts") or []) or r.get("cat") == "group"):
            if ev.get("pose") and ev["pose"] != pk["pose"]:
                ev["pose_auditor"] = ev["pose"]
            ev["pose"], ev["pose_locked"] = pk["pose"], True
        elif pk.get("described") and (ev.get("pose") or ev.get("pose_free")):
            ev["pose_locked"] = True                     # 10-19 · the Auditor matched the player's own description
            ev["pose_described"] = True                  # (live K6: pose_by was left out — the match is still the player's)
        if pk.get("mods"):
            ev["mods"] = list(dict.fromkeys(list(ev.get("mods") or []) + pk["mods"]))
        if pk.get("at"):
            ev["at"] = pk["at"]
    cue = POSES.cue_cat(getattr(tc, "player_input", "")) if PC in (ev.get("who"), ev.get("with")) else None
    r0 = POSES.spec(ev.get("pose"), save.db)
    if cue and act in (POSES.cats().get(cue) or {}).get("acts", []) and r0.get("cat") != cue:
        give, get = POSES.roles_of(save, ev)              # 10-19 live K9: 'ลึกจนสุดคอ' came back as a plain oral pose
        alt = POSES.in_cat(save, ev.get("pose") or "", cue, give, get) if ev.get("pose") else \
            next((k for k, x in POSES.poses(save.db).items() if x.get("cat") == cue and not POSES.blockers(save, x, give, get)), None)
        if alt:
            ev["pose_cue_from"], ev["pose"] = ev.get("pose"), alt
            if getattr(tc, "pose_pick", None) and (tc.pose_pick.get("described") or tc.pose_pick.get("pose")):
                ev["pose_locked"] = True
    r = POSES.spec(ev.get("pose"), save.db)
    if r.get("twin") and ev.get("who") != ev.get("with"):  # live K7: the Auditor sent wall_carry for a small man and a
        give, get = POSES.roles_of(save, ev)              # 190 cm woman — the arrangement only works with HER lifting
        if "lift" in POSES.blockers(save, ev["pose"], give, get) and not POSES.blockers(save, r["twin"], give, get):
            ev["pose_twin_from"], ev["pose"] = ev["pose"], r["twin"]
    if not ev.get("pose") and not ev.get("pose_free") and ev.get("who") != ev.get("with"):
        now = POSES.state(save.db, ev["who"])["now"]
        if now.get("free") and now.get("with") == ev.get("with") and int(tc.turn) - int(now.get("last_turn") or -9) <= 1:
            ev["pose_free"], ev["pose_held"] = now["free"], True      # the player's own arrangement goes on
            return
        held = POSES.spec(now.get("pose"), save.db)
        last = (POSES.state(save.db, ev["who"])["seen"].get(now.get("pose")) or {}).get("last_turn")
        if held and now.get("with") == ev.get("with") and act in (held.get("acts") or []) and last is not None \
                and int(tc.turn) - int(last) <= 1:
            ev["pose"], ev["pose_held"] = now["pose"], True


def group_after(host, tc):
    """Once a turn, after the first sex label: 3-4 people in this turn's sex labels → the group pose that matches them
    (poses.infer_group) — told to the Narrator with each role's name, counted as a start for each of them (pose.<id>)."""
    if getattr(tc, "group_done", False):
        return
    tc.group_done = True
    labels = [op[1] for op in getattr(tc, "ops", None) or [] if op[0] == "sex"]
    # BODYCHANNELS 11-13 (Q6 A) · a group pose the label named wins; else the engine infers one. Either way, report
    # which of its roles this turn's labels actually fill — an empty role is a fact, not something to invent.
    explicit = next((str(ev.get("pose")) for ev in labels
                     if ev.get("pose") and POSES.spec(ev.get("pose"), tc.save.db).get("cat") == "group"), "")
    pid, asg, filled, missing = explicit, {}, set(), set()
    if pid:
        asg, filled, missing = POSES.group_cover(tc.save, labels, pid)
    else:
        g = POSES.infer_group(tc.save, labels)
        if not g:
            return
        pid, asg = g
        _asg2, filled, missing = POSES.group_cover(tc.save, labels, pid)
        if _asg2:
            asg = _asg2
    tc.pose_out = (getattr(tc, "pose_out", None) or []) + [
        {"group": pid, "assign": asg, "pose": None, "roles": sorted(filled), "missing": sorted(missing)}]
    for role, a in asg.items():
        st = POSES.state(tc.save.db, a)
        if st["now"].get("group") != pid:
            host.record({"tag": "v2_pose", "turn": tc.turn, "who": a, "to": None, "pose": pid, "cat": "group",
                         "first": not st["seen"].get(pid), "locked": False})
            st["seen"].setdefault(pid, {"n": 0, "first_turn": tc.turn})["n"] = int(st["seen"].get(pid, {}).get("n") or 0) + 1
            st["now"]["group_since_turn"] = int(tc.turn)
            st["now"]["group_since_min"] = int(getattr(tc, "now_after", 0) or getattr(tc, "now_min", 0) or 0)
        st["now"]["group"] = pid
        st["now"]["group_role"] = role
        st["now"]["group_missing"] = sorted(missing)
        st["seen"][pid]["last_turn"] = int(tc.turn)
        POSES.save_state(tc.save.db, a, st)


_AT_PART = {"mouth": "mouth", "hand": "hands", "chest": "chest", "thighs": "thighs", "feet": "elsewhere", "toy": "elsewhere",
            "hair": "hair", "armpit": "elsewhere", "buttocks": "buttocks", "skin": "elsewhere"}


def pose_after(host, tc, ev, out) -> dict:
    """POSES · after the act: the pose kept on both bodies (poses.apply), a v2_pose record when one starts (counted:
    pose · pose.<id> · pose.first), vital.stamina for the minutes in it, and where a man's climax landed (fat → tally
    sex.finish_at.<x> · now.finish_at): the label's/player's `at`, else what the act says (inside · the mouth · the hand)."""
    save = tc.save
    res = {}
    if ev.get("pose") or ev.get("pose_free"):            # 10-19 · pose_free = the player's own arrangement (no catalog pose)
        res = POSES.apply(save, ev, out, tc.now_after, tc.turn, place=tc.here_after, locked=ev.get("pose_locked"))
    mins = int(getattr(tc, "elapsed_min", 0) or 0) - int((getattr(tc, "travel", None) or {}).get("min") or 0)
    if res:
        tc.pose_out = (getattr(tc, "pose_out", None) or []) + [res]
        res["stamina"] = POSES.stamina_cost(save, res, mins, pre=getattr(tc, "stam_pre", None), now=tc.now_after)
        if res.get("changed"):
            for me, other in ((res["give"], res["get"]), (res["get"], res["give"])):
                if me:
                    host.record({"tag": "v2_pose", "turn": tc.turn, "who": me, "to": other, "pose": res["pose"],
                                 "cat": res.get("cat"), "first": me in res["first"], "locked": res["locked"]})
                    host.record({"tag": "v2_pose_cat", "turn": tc.turn, "who": me, "to": other, "cat": res.get("cat")})
        if res.get("on") and res["on"].get("new"):
            host.record({"tag": "v2_prop_new", "turn": tc.turn, "place": tc.here_after, "prop": res["on"]["id"],
                         "h": ev.get("on_h")})
    else:                                                  # NEEDFIX · no pose applied (the pair's first turns, an act the
        st = POSES.act_stamina_cost(save, ev, out, mins, pre=getattr(tc, "stam_pre", None), now=tc.now_after)   # catalog has no pose for): the act itself still tires them
        if st:
            tc.act_stamina = (getattr(tc, "act_stamina", None) or []) + [st]
    fat = {}
    rl = out.get("roles") or {}
    mods = set(ev.get("mods") or [])
    for me in out.get("peaked") or []:
        if (save.actors.get(me) or {}).get("sex") != "male" or me not in rl:
            continue
        r = rl[me]
        if ev.get("at"):
            fat[me] = ev["at"]
            continue
        o = rl.get(r.get("with")) or {}
        part = ((o.get("got") if r.get("give") else o.get("used")) or [""])[0]
        if r.get("give") and o.get("inside"):
            fat[me] = "in_condom" if "condom" in mods else "inside"
        elif part:
            fat[me] = _AT_PART.get(part, "inside" if part in ("genitals", "anus") else "elsewhere")
    res["fat"] = fat
    return res
