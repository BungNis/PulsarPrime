"""Turn stage 4: apply the Auditor's plan

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import atlas as ATLAS
from . import bodies
from . import body as BODY
from . import brain as BRAIN
from . import cutaway as CUT
from . import death as DEATH
from . import depth as DEPTH
from . import emo as EMO
from . import goals as GOALS
from . import goods as GOODS
from . import intim as INTIM
from . import items as ITEMS
from . import joined as JOINED
from . import knows as KNOWS
from . import law as LAW
from . import lewd as LEWD
from . import lifecycle as LIFECYCLE
from . import looks as LOOKS
from . import mess as MESS
from . import population as POP
from . import rel as REL
from . import reveal as RV
from . import schedule as SCH
from . import shadow as SHADOW
from . import skills as SK
from . import sneak as SNEAK
from . import store
from . import tiers as TI
from . import unlock as UNLOCK
from .beat import registry as REG
from .beat.types import timejump as TJ
from .prompt import build as PB
from .scene import PC
from web.engine._host import TURN as H

# ── moved code ──
# ── ④ ─────────────────────────────────────────────────────────────────────────────────────────
def s4_apply(host, tc, bc, collector):
    save, plan = tc.save, tc.plan
    tc.collector = collector                             # STATFREEZE 12-21 · body_op / the skill cost book their reasons here
    types = REG.load_types()
    mid = plan["beats"].get("mid")
    two_way = isinstance(mid, dict)
    if two_way and plan["act"]["diff"]:
        tc.roll = H.skill_roll(host, tc)                   # phase 4 4.6 · the machine rolls the skill
        tc.path = "ok" if tc.roll["grade"] in ("ok", "crit_ok") else "fail"
    else:
        tc.path = "ok"
    tc.mid_text = (mid.get(tc.path) or mid.get("ok") or "") if two_way else (mid or "")
    H.brain_picks(host, tc, bc)                            # 5D ⑤ · the picks the Auditor echoed → the machine's own labels
    if CUT.away(getattr(tc, "cut", None)):               # CUTAWAY CV4 · the PC is off-page: nothing of the plan touches them
        H.cut_off_pc(host, tc)
    labels = tc.checked["labels"]["always"] + tc.checked["labels"][tc.path]   # the path not taken is never seen
    bc.path = tc.path
    for ev in labels:
        tc.ops += types[ev["t"]].apply(ev, bc)
        line = types[ev["t"]].narr(ev, bc)
        if line:
            tc.change_lines.append(line)
    refused = [(c, i) for p, c, i in tc.checked.get("refusals") or [] if p in ("always", tc.path)]
    if refused:                                          # 4.4 · the machine reshapes the beat, no second Auditor call
        tc.refused = list(dict.fromkeys(GOODS.refuse_text(c, i) for c, i in refused))
        tc.mid_text = " · ".join(tc.refused)
        host.record({"tag": "beat_refused", "turn": tc.turn, "codes": [c for c, _i in refused]})
    H.stay_put(host, tc)
    tc.ops = H.drop_double_meals(host, tc, tc.ops)
    # MULTI (10-16) · two partners on one body in one turn split its budget, never deal it twice (intim.share_of)
    tc.intim_share = INTIM.share_of([(op[0], op[1]) for op in tc.ops if op[0] in ("sex", "arouse")], save)
    tc.intim_once = INTIM.new_once()
    tc.intim_once["givers"] = INTIM.givers_of([(op[0], op[1]) for op in tc.ops if op[0] == "sex"], save)   # CLIMAX · solo while giving
    tc.intim_once["getters"], tc.intim_once["solos"] = INTIM.getters_of([(op[0], op[1]) for op in tc.ops if op[0] == "sex"], save)  # PEAKINFER
    # where-ops first (they decide who is here), then events on the actors, then fills
    H.apply_where_ops(host, tc)
    H.away_marks(host, tc, labels)                         # 10-20 AWAY · an errand takes its time
    H.intent_marks(host, tc)                               # STABLE 2 · what they said they go off to do
    H.skip_stay(host, tc)                                  # FB8 P1 · the Auditor kept someone with the PC through the skip
    tc.here_after = save.here()
    if CUT.away(getattr(tc, "cut", None)):               # CUTAWAY CV3/CV6 · the camera follows · reaching the PC ends it
        H.cut_follow(host, tc)
    tc.present_after = save.present(tc.here_after)
    if tc.here_after != tc.here:                         # 6D.4 · the crowd where the PC ends up
        tc.crowd = POP.crowd(save, tc.here_after, tc.now_min, H.town_cond(save, tc.here_after))
        tc.locals = SHADOW.locals_at(save, tc.here_after)
    if not (tc.skip and tc.skip[2]):         # one clock gate per turn: a stated skip already moved it at ①
        size = plan["act"]["size"]
        mins = plan["act"].get("min")        # NODETIME 11-09 · the director's own minutes (0-120), None when it sent none
        # The director's number outranks the rung: min 0 is an observation turn (nothing passes), min > 0 is an
        # action that costs exactly that many minutes. Without a number the six-rung ladder prices it, as before.
        pace = "observation" if ((mins == 0) if mins is not None else size == "none") else "action"
        # 6A live run a (T6): the walk to the village was sized "long" (90) on top of the 72 minutes the machine charged
        # for the road — the journey counted twice. A real journey IS the turn: what else is done rides as one beat.
        if tc.travel and tc.travel["min"] >= int(ATLAS.table(save.db)["scene_near_max_min"]) and size in ("scene", "task", "long"):
            size = "beat"
            mins = None                     # the road is the turn's time: a director's number would charge it twice
        jump = None if getattr(tc, "skip_held", None) else next((op[1] for op in tc.ops if op[0] == "time"), None)   # FB8 P5 · the hold beats a label
        _est = getattr(tc, "time_est", None)
        if not jump and getattr(tc, "skip_order", False):    # 12-11 BARESKIP · ordered, no label came → the machine lands it
            jump = TJ.bare_fallback(host.abs_min(tc.index))
            host.record({"tag": "v2_bare_skip_fallback", "turn": tc.turn, "jump": jump})
        if not jump and _est:                            # PLAYAID T · no estimate came → the table's own default
            jump = {"t": TJ.T, "min": int(_est.get("fallback") or 30), "quote": "(table fallback)"}
            host.record({"tag": "v2_time_est_fallback", "turn": tc.turn, "min": jump["min"], "kind": _est.get("kind")})
        if jump and jump.get("min") is not None:         # PLAYAID T · clamp the estimated length (1 min – 12 h)
            try:
                jump = dict(jump, min=max(1, min(int(jump["min"]), TJ.EST_MAX_MIN)))
            except Exception:
                pass
        if jump and hasattr(host, "jump_clock"):         # TSKIP T6 · the Auditor read a jump the table could not (receipt-checked)
            tc.elapsed_min = host.jump_clock(tc.index, jump)
            tc.jumped = tc.elapsed_min
            host.record({"tag": "v2_time_jump", "turn": tc.turn, "to": jump.get("to"), "days": jump.get("days"),
                         "min": jump.get("min"), "quote": jump.get("quote"), "moved": tc.elapsed_min,
                         **({"est": True, "kind": _est.get("kind")} if _est else {})})
        else:
            tc.elapsed_min = host.advance_clock(tc.index, pace, size, "" if getattr(tc, "skip_held", None) else tc.player_input,
                                                minutes=mins)    # FB8 P5 · the held skip's words must not move it here
    tc.long_trip = False
    if tc.travel and tc.travel["min"] and H.long_trip_of(save, tc.travel):
        H.run_long_trip(host, tc)              # MAPGEN G5b · a journey of hours to days: the skipper lives it (needs, routines, off-screen life)
    elif tc.travel and tc.travel["min"]:     # the way itself, on top of what the turn's action cost
        host.add_minutes(tc.index, tc.travel["min"])
        tc.elapsed_min += tc.travel["min"]
        host.record({"tag": "v2_travel", "turn": tc.turn, **{k: v for k, v in tc.travel.items() if k != "legs"},
                     "legs": len(tc.travel["legs"])})
    if not CUT.away(getattr(tc, "cut", None)):
        H.lewd_arrive(host, tc)                        # LEWD L5 · the PC walked in on someone in the middle of it
    if tc.here_after != tc.here and not CUT.away(getattr(tc, "cut", None)):
        _k = ATLAS.known(save)                       # V1IN A3 · first time here → the Narrator's [FIRST_VISIT]
        tc.first_visit = _k is not None and (_k["places"].get(tc.here_after) or {}).get("how") != "been"
        ATLAS.learn(save, place=tc.here_after, how="been", t_min=tc.now_min)
    tc.now_after = host.abs_min(tc.index)
    for a, to, what, u in getattr(tc, "away_new", None) or []:   # 10-20 AWAY · probe A3: the plan's end had her back with
        if u > tc.now_after:                             # the jug in the same turn — still gone when the turn ends
            tc.plan["beats"]["end"] = f"{tc.plan['beats']['end']} — ({save.name(a)}ยังอยู่ที่{save.place_name(to)} {what} ยังไม่กลับมาในเทิร์นนี้)"
    ids = [PC] + tc.present_after + [op[1] for op in tc.ops if op[0] == "event"] \
        + [op[1]["who"] for op in tc.ops if op[0] == "item"]
    from . import stamina as STAMINA
    tc.stam_pre, _stam_t0 = STAMINA.snapshot(save, ids), STAMINA.starts(save, ids)   # FB9 F3 · strength before the walk: a body at work regains nothing
    states = bodies.walk_all(save.db, save.actors, ids, tc.now_after, tc.seed, collector, care=True,
                             sleep_through={PC} if getattr(tc, "said_sleep", False) else (),
                             no_sleep={PC} if getattr(tc, "says_no_sleep", False) else (),
                             night_sleep={PC})
    if STAMINA.after_walk(save, tc.stam_pre, _stam_t0, tc.now_after):   # …and none for lock_min minutes after the last act
        STAMINA.sync_states(save, states)
    if H.skill_effort(save, tc, collector):                # STATFREEZE 12-21 · S2 · a skilled effort costs strength (once · talk turns pay nothing)
        STAMINA.sync_states(save, states)
    if int(getattr(tc, "skip_min", 0) or 0) > 0:          # FB9 F3 · a time skip = the face is back to normal (sleep: face_level reads asleep as 0)
        INTIM.face_reset(save, ids)
    if tc.travel and not tc.long_trip:               # STATUSCORE S2 (ค) · on the road: only what needs no place (a long trip: the skipper did it)
        H.offscreen_care(host, tc, states, int(tc.travel.get("min") or 0), None, "travel")
    led = ITEMS.ledger_for(save, tc.now_min, tc.turn)
    sl = BRAIN.table()["asleep"]
    if getattr(tc, "asleep_turn", False):            # SNEAK SN5 · no wake word: the PC's waking label is not the player's
        tc.ops = [op for op in tc.ops if not (op[0] == "event" and op[1] == PC and op[2] == sl["end_event"])]
    H.together_hold(tc, carry=True)                    # GAZE G3 · together the whole turn (a skip too): nothing cooled
    from . import circle as CIRCLE0
    CIRCLE0.note_part(save, tc.ops, tc.turn)             # TRUEHEART 12-27 · who is in it of their own will, before anyone is hurt by seeing it
    for n, op in enumerate(tc.ops):
        if op[0] == "event":
            bodies.apply(save.db, states[op[1]], op[2], tc.seed, collector)
            if op[2] == "bathe":                         # VOICEPLAY V3 · a bath takes the mess off the skin and out of the body
                MESS.wash(save.db, op[1])
        elif op[0] == "clean":                           # VOICEPLAY V3 · the Auditor saw someone clean up (body · inside · cloth · place)
            MESS.clean(save.db, op[1], op[2], tc.now_after, place=tc.here_after, surface=op[3] if len(op) > 3 else None)
            host.record({"tag": "v2_clean", "turn": tc.turn, "who": op[1], "what": op[2]})
        elif op[0] == "fill":
            save.set_fill(op[1], op[2], op[3], tc.turn, "auditor")
        elif op[0] in ("item", "trade"):
            H.goods_op(host, tc, bc, led, op, states, collector)
        elif op[0] == "reveal":                          # 5A.3 · the PC learns (or believes) a fact
            ev = op[1]
            truth = (save.actors.get(ev["who"]) or {}).get(ev["field"])
            RV.learn(save.db, ev["who"], ev["field"], ev.get("v") or truth or "", tc.turn, truth=truth)
            tc.revealed.append(ev["who"])
            tc.change_lines.append(REG.load_types()["reveal"].narr(ev, bc))
        elif op[0] == "promote":                         # 5A.1 · an extra becomes someone the world keeps
            H.promote(host, tc, op[1])
        elif op[0] == "sex":                             # 5F.1 · the machine moves every meter and axis by the tables
            H.sex_op(host, tc, op[1], states)
        elif op[0] == "circle":                          # TRUEHEART 12-27 · what they said about sharing (the roles are read at the end of the turn)
            from . import circle as CIRCLE
            if op[1]["ev"] in CIRCLE.table()["kinds"]:
                CIRCLE.set_deal(save.db, op[1]["who"], op[1].get("about") if op[1].get("about") in save.actors else "*", op[1]["ev"], tc.now_after, tc.turn)
                host.record({"tag": "v2_circle", "turn": tc.turn, **{k: op[1].get(k) for k in ("who", "ev", "about")}})
        elif op[0] == "tender":                          # TRUEHEART 12-27 · a hug is a hug
            H.tender_op(host, tc, op[1], states)
        elif op[0] == "arouse":                          # W22 · one adult's own meter (alone · watching · a thought)
            ev = op[1]
            out = INTIM.arouse(save, ev["who"], ev["level"], tc.now_after, cause=ev.get("cause"),
                               by=ev.get("by"), auto=bool(ev.get("auto")),                          # WANTBOOT · ใครเป็นเหตุ
                               share=getattr(tc, "intim_share", None), once=getattr(tc, "intim_once", None))
            tc.intim_out = (getattr(tc, "intim_out", None) or []) + [out]
            if out.get("flash"):                         # FACEHAB H1 12-11 · the face slips outside the act (once a game day)
                tc.face_flash = (getattr(tc, "face_flash", None) or []) + [(ev["who"], out["flash"])]
            host.record({"tag": "v2_arouse", "turn": tc.turn, "who": ev["who"], "level": ev["level"], "cause": ev.get("cause"),
                         "peaked": out["peaked"], "chain": out["chain"], "ar": INTIM.body(save.db, ev["who"]).get("ar"),
                         "cl": INTIM.body(save.db, ev["who"]).get("cl")})
        elif op[0] == "lewd":                            # FB9 F5 · the Auditor's lewd act in the PC's scene (no dice)
            ev = op[1]
            LEWD.scene_label(save, ev["who"], ev["act"], ev.get("to"), ev.get("open") == "open", tc.now_after, tc.turn,
                             record=host.record)
        elif op[0] == "die":                             # 5F.2 · a death decided in the scene
            ev = op[1]
            LIFECYCLE.die(save, ev["who"], ev["cause"], tc.now_after, tc.turn, by=ev.get("by"), record=host.record)
            tc.present_after = save.present(tc.here_after)
        elif op[0] == "rescue":                          # 5G · 3.7.3 the rescuer: their bond, and the PC's debt of a life
            who = op[1]["who"]
            REL.apply(save.db, who, PC, "rescued", tc.now_after // 1440, tc.turn, why="ช่วยชีวิตไว้")
            rec = REL.load(save.db, who, PC)
            rec["debts"] = list(rec.get("debts") or []) + [{"kind": "life", "owed_by": PC, "t_min": tc.now_after, "turn": tc.turn}]
            REL.save(save.db, who, PC, rec)
            f = KNOWS.add_fact(save.db, "rescue", [PC, who], f"{save.name(who)}ช่วยชีวิต{save.name(PC)}ไว้", "big", tc.now_after, tc.turn)
            KNOWS.witness(save, f, [PC, who] + list(tc.present_after), tc.now_after)
            host.record({"tag": "v2_rescue", "turn": tc.turn, "who": who})
        elif op[0] == "name":
            if LIFECYCLE.name_child(save, op[1]["who"], op[1]["name"]):
                host.record({"tag": "v2_named", "turn": tc.turn, "who": op[1]["who"], "name": op[1]["name"]})
        elif op[0] == "goal":                            # 5D.4 · a goal of their own — the machine builds and walks the steps
            ev = op[1]
            g = GOALS.add(save.db, ev["who"], ev["kind"], who=ev.get("to"), n=ev.get("n"), why=ev.get("why") or "",
                          by="ai", now_min=tc.now_after, turn=tc.turn)
            host.record({"tag": "v2_goal", "turn": tc.turn, "who": ev["who"], "kind": ev["kind"], "to": ev.get("to"),
                         "added": bool(g), "id": (g or {}).get("id")})
        elif op[0] == "quest":                           # QUEST Q2 · the player's answer to a job on offer
            from . import quest as QUEST
            got = QUEST.act(save.db, op[1]["id"], op[1]["act"], now_min=tc.now_after, seed=save.seed(), turn=tc.turn, by="story")
            host.record({"tag": "v2_quest", "turn": tc.turn, "op": op[1]["act"], "id": op[1]["id"], "by": "story", **got})
        elif op[0] == "look":                            # 5A.2 · a permanent change of look
            ev = op[1]
            w = LOOKS.apply_change(save.db, ev["who"], ev["change"], ev["v"], tc.now_after, ev.get("part"), ev.get("cm"))
            tc.change_lines.append(f"{save.name(ev['who'])}: {w}")
        elif op[0] == "dress":                           # 10-16 DRESS · what someone wears now (v1's six slots)
            ev = op[1]
            from . import dress as DR
            if ev.get("look") or ev.get("wear"):         # 10-18 WARDROBE · a whole outfit goes on (a look · words)
                from . import wardrobe as WD
                if ev.get("look"):
                    WD.wear_look(save, ev["who"], ev["look"], tc.now_after, tc.turn)
                else:
                    DR.put_on(save.db, ev["who"], wear=ev["wear"], now_min=tc.now_after, turn=tc.turn)
                MESS.clean(save.db, ev["who"], "cloth", tc.now_after)   # VOICEPLAY V3 · a fresh outfit = clean clothes
                tc.change_lines.append(f"{save.name(ev['who'])}: เปลี่ยนเป็น" + WD.words(save, ev["who"], tc.now_after))
                tc.dress_fresh = (getattr(tc, "dress_fresh", None) or []) + [ev["who"]]
                host.record({"tag": "v2_dress", "turn": tc.turn, "who": ev["who"], "part": "all", "to": "on",
                             "look": ev.get("look") or "", "wear": ev.get("wear") or "", "changed": list(DR.SLOTS)})
            else:
                got = DR.apply(save.db, ev["who"], ev["part"], ev["to"], ev.get("at") or "", tc.now_after, tc.turn)
                if got:
                    tc.change_lines.append(f"{save.name(ev['who'])}: " + " · ".join(f"{DR.SLOT_TH[s]} {DR.STATE_TH[v]}" for s, v in got))
                host.record({"tag": "v2_dress", "turn": tc.turn, "who": ev["who"], "part": ev["part"], "to": ev["to"],
                             "changed": [s for s, _v in got]})
        elif op[0] in ("wound", "treat", "diagnose"):
            H.body_op(host, tc, op, n, bc=bc, led=led)
        elif op[0] == "extra":                           # STATFREEZE 12-21 · S4 · a nameless one in the scene is hurt / dies — a note, never a card
            H.extra_op(host, tc, op[1])
        elif op[0] == "appt":                            # 6B.3-6B.4 · the schedule
            H.appt_op(host, tc, op[1])
        elif op[0] == "plot":                            # 8E · the Auditor's stand-in / cancel for a story beat
            from . import plot as PLOT
            ev = op[1]
            if ev["op"] == "adapt":
                PLOT.adapt(tc.save, ev["id"], ev["role"], ev["to"], tc.now_after, tc.turn, by="auditor")
            else:
                PLOT.cancel(tc.save, ev["id"], tc.now_after, tc.turn, ev.get("why") or "", by="auditor")
            host.record({"tag": "v2_plot_label", "turn": tc.turn, **{k: ev.get(k) for k in ("op", "id", "role", "to")}})
        elif op[0] == "place":                           # 6A.3-6A.4 · the map changes
            if op[1]["op"] == "far":                     # FARPLACE 12-29 · a real place the map lacks: queued, asked about after the turn
                from . import farplace as FAR
                r = FAR.want(save, op[1]["name"], tc.turn, tc.now_after)
            else:
                r = ATLAS.apply_op(save, op[1], tc.now_after, tc.turn)
            host.record({"tag": "v2_place", "turn": tc.turn, **r})
        elif op[0] == "faction":                         # 6D.2-6D.3 · the realm's catalog / the PC's standing
            H.faction_op(host, tc, op[1])
        elif op[0] == "first_contact":                   # NR · R3 · the world meets a race: contact moves, a big fact tells everyone here
            from . import races as RACES
            ev = op[1]
            if RACES.set_contact(save.db, ev["race"], ev["to"]):
                f = KNOWS.add_fact(save.db, "first_contact", [PC], f"{RACES.name(save.db, ev['race'])} — พบครั้งแรก ({ev['to']})",
                                   "big", tc.now_after, tc.turn)
                KNOWS.witness(save, f, [PC] + list(tc.present_after), tc.now_after)
                host.record({"tag": "v2_first_contact", "turn": tc.turn, "race": ev["race"], "to": ev["to"]})
        elif op[0] == "law":                             # 6D.2 · a crime · a fine paid · a pardon
            H.law_op(host, tc, op[1], led)
        elif op[0] == "power":                           # 6E · a special power
            H.power_op(host, tc, op[1], states, collector)
        elif op[0] == "cond":                            # UNLK 🟡 · the Auditor saw what an unlock waits for
            ev = op[1]
            if UNLOCK.judge(save, ev["who"], ev["id"], ev["key"], tc.turn):
                host.record({"tag": "v2_cond", "turn": tc.turn, "who": ev["who"], "id": ev["id"], "key": ev["key"]})
        elif op[0] == "mark":                            # PLAYAID M · the Auditor judged a [MARKS] state reached
            ev = op[1]
            tc.mark_ask = (getattr(tc, "mark_ask", None) or []) + [(ev["who"], ev["id"])]
            host.record({"tag": "v2_mark_ask", "turn": tc.turn, "who": ev["who"], "id": ev["id"]})
        elif op[0] == "call":                            # UNLK 9 · the player asked to be called something
            H.call_op(host, tc, op[1])
        elif op[0] == "status":                          # GROW B · a pair's heart / role changes in the story
            H.status_op(host, tc, op[1])
        elif op[0] == "dose":                            # SUBSTANCE B3 · a drug put into someone's body
            H.dose_op(host, tc, op[1], led)
    H.putdown_auto(host, tc, bc, led)                       # CLARITY5 C3 · still in the hand after the labels → move it
    H.channels_save(tc)                                    # BODYCHANNELS 11-13 · what was in use, for next turn's plan
    if tc.roll and tc.roll.get("tool") and tc.path in ("ok", "fail"):
        led.wear_down(PC, tc.roll["tool"])               # 4.2 · a tool used once wears by one
    if tc.roll and tc.roll.get("trains_body") and PC in states:
        bodies.apply(save.db, states[PC], SK.table()["trains_event"], tc.seed, collector)
    led.flush()
    H.together_hold(tc)                                    # GAZE G3 · with the PC, nobody's meter cools
    if PC in states:                                     # SNEAK SN5 · the player's word decides, both ways
        pc_sleeps = BRAIN.is_asleep((states[PC] or {}).get("values"))
        # SLEEPSKIP 11-08 · a stated sleep across a ≥5 h gap was already lived by the body walk (asleep through it,
        # awake at its end) — the label fallback must not put the PC back to bed after it.
        _sleep_handled = bool(getattr(tc, "said_sleep", False)) and \
            int(tc.skip_min or 0) + int(getattr(tc, "elapsed_min", 0) or 0) >= 300
        if getattr(tc, "wakes", False) and pc_sleeps:
            bodies.apply(save.db, states[PC], sl["end_event"], tc.seed, collector)
        elif getattr(tc, "said_sleep", False) and not pc_sleeps and not _sleep_handled and not getattr(tc, "asleep_turn", False) \
                and not getattr(tc, "wakes", False):     # the player's line put them to sleep — the label did not come
            bodies.apply(save.db, states[PC], sl["start_event"], tc.seed, collector)
        if SNEAK.watching(save.db) and not CUT.away(getattr(tc, "cut", None)):   # SNEAKOUT SO1 · the hold ends: wake word · skip · body · they left
            why = SNEAK.release_why(tc.skip_min, getattr(tc, "asleep_turn", False) and not pc_sleeps,
                                    getattr(tc, "wakes", False), SNEAK.watch_npc(save.db), tc.present_after)
            if why or not BRAIN.is_asleep((states[PC] or {}).get("values")):
                SNEAK.set_watching(save.db, False)
                host.record({"tag": "v2_sneak_release", "turn": tc.turn, "why": why or "awake"})
    tc.states_after = states
    for op in tc.ops:                                    # 5E.3 · someone told someone what they know
        if op[0] == "tell":
            ev = op[1]
            crowd = str(ev["from"]).startswith("crowd:")          # LIVINGWORLD W5b · a local (shadow) told it: no card, no name
            line = ({"conf": KNOWS.table()["spread"]["min_conf"]} if crowd else KNOWS.lines(save.db, ev["from"]).get(ev["fact"])) or {}
            conf = min(int(KNOWS.table()["src_conf"]["heard"]), int(line.get("conf", 0)))
            if KNOWS.learn(save.db, ev["to"], ev["fact"], "heard", tc.now_after, frm=None if crowd else ev["from"], conf=conf, twist=int(line.get("twist", 0))):
                host.record({"tag": "v2_tell", "turn": tc.turn, "from": ev["from"], "to": ev["to"], "fact": ev["fact"]})
                f = KNOWS.facts(save.db).get(ev["fact"])
                if f:
                    INTIM.jealousy(save, f, [ev["to"]], tc.now_after // 1440, tc.turn, host.record)
    for a in RV.said_aloud(save, plan["cast"], tc.present_after):   # 5A.3 · a name said aloud here is heard
        RV.learn(save.db, a, "name", save.name(a), tc.turn, truth=save.name(a))
        tc.revealed.append(a)
        tc.change_lines.append(REG.load_types()["reveal"].narr({"who": a, "field": "name"}, bc))
        host.record({"tag": "v2_reveal_said", "turn": tc.turn, "who": a})
    H.rel_effects(host, tc)
    H.restrain_after(host, tc)                           # RESTRAIN · the state this turn's labels left
    H.power_breaks(host, tc)                             # PEEK P4 · the unseen who touched/struck shows
    DEPTH.condom_turn(save, tc)                        # ANATOMY · FB9 F1 · a label's own condom row · the old-scene sweep (on/off = the Auditor's field)
    tc.cum_runs = DEPTH.cum_run_turn(save, tc)         # CUMFX · a release still going from an earlier turn
    try:                                               # VOICEPLAY V3 · loads whose partner has come apart leak out: thighs + the place
        MESS.tick(save, [PC] + list(tc.present_after or []), tc.now_after, tc.turn, tc.here_after)
    except Exception as _e:
        host.record({"tag": "v2_mess_tick", "turn": tc.turn, "why": f"{type(_e).__name__}: {_e}"[:120]})
    H.sneak_npc_close(host, tc)                          # WANT W5 · the watched sneak on an NPC: written, or done by the tables
    H.machine_crimes(host, tc)                           # 6D.2 · theft · a wound · a death by someone = a crime where it is one
    LAW.sync(save, tc.now_after, tc.turn, host.record)
    for c in tc.plan["cast"]:                          # 5C.3 · how an NPC feels — written only when it changes
        if c.get("id") in save.actors and c.get("emo"):
            EMO.set_from_cast(save.db, c["id"], EMO.parse(c["emo"])[0], tc.now_after, save.actors.get(c["id"]))
    H.speech_styles(tc)
    # 10-13 SIZE · the first time someone here meets another's sexual body (a genital act · the player baring the PC)
    tc.first_sight = INTIM.first_sight(save, tc.present_after, tc.player_input, getattr(tc, "intim_out", None) or [], tc.now_after)
    if tc.first_sight:
        tc.intim_out = (getattr(tc, "intim_out", None) or []) + [f["out"] for f in tc.first_sight if f["out"]]
        host.record({"tag": "v2_first_sight", "turn": tc.turn, "pairs": [[f["viewer"], f["owner"], f["size"], f["taste"], f["strain"]]
                                                                          for f in tc.first_sight]})
    JOINED.turn(save, tc)                              # JOINED · after every label: who is still inside whom
    # SIZEFRAME 11-12 · the size difference in this turn's arrangement (pose registry → position → player's line)
    tc.frames = INTIM.frames_for(save, plan["cast"], tc.player_input, getattr(tc, "intim_out", None) or [], tc.first_sight,
                                 pose_out=getattr(tc, "pose_out", None), plan=plan, place=tc.here_after, turn=tc.turn,
                                 last=H.last_pos(host.recent_turns(3)) if hasattr(host, "recent_turns") else None,
                                 close=[p for p in H.close_pairs(tc, plan)          # SIAMFIX 12-29 · a talk with a child needs no body geometry
                                        if all(INTIM.adult(save, a, tc.now_after) for a in p)])
    if tc.frames:
        from . import bodyscale as BSCALE
        log = host.story_log() if hasattr(host, "story_log") else []
        prev = next((t for t in reversed(log) if int(t.get("turn_id") or 0) < int(tc.turn)), None)
        prev_v = ((prev.get("auditor_output") or {}).get("v2") or {}) if prev else {}
        prev_int = any(r.get("t") == "sex" for r in ((prev_v.get("labels") or {}).get("always") or []))
        prev_code = {}
        for r in ((prev_v.get("labels") or {}).get("always") or []):
            if r.get("t") == "sex" and r.get("who") and r.get("with"):
                prev_code[frozenset((r["who"], r["with"]))] = BSCALE.align_map().get(r.get("pose")) or ("?" + str(r.get("pose")))
        for f in tc.frames:                              # a real change = the arrangement changed, not its name
            f["changed"] = prev_code.get(frozenset(f["pair"])) != f["code"]
        changed = any(f.get("changed") for f in tc.frames)
        tc.frames_due = tc.frames if BSCALE.due(tc.frames, tc.turn, first=not prev_int, changed=changed) else []   # FB9 F3 · no cadence
        BSCALE.attach_examples(save, tc.frames_due, tc.turn)      # FB9 F3 · 2–3 images that fit the pose, never last turn's
        tc.scale_waks = tuple(dict.fromkeys(x for f in (tc.frames_due or []) for x in
                                            (list((f.get("lines") or {}).values()) + list(f.get("adjust") or [])) if x))
        host.record({"tag": "v2_frame", "turn": tc.turn, "frames": [{"pair": f["pair"], "gap": f["gap"], "pose": f["pose"],
                                                                     "code": f.get("code"), "poses": f["poses"], "strong": f["strong"],
                                                                     "due": f in (tc.frames_due or []),
                                                                     "ex": f.get("example_ids")} for f in tc.frames]})
    else:
        tc.frames_due = []
    # 6B live run b (T14): a card past its grace was forced AND, in the same turn, moved by a label (the same promise said
    # again) — then closed as 'forced' with its new time, and the next turns' "postpone"/"cancel" had no card left.
    # A card this turn's labels already handle is the plan's, not the machine's.
    touched = {op[1].get("id") or op[1].get("_same") for op in tc.ops if op[0] == "appt"} - {None}
    story = {c["id"] for c in (getattr(tc, "sched", None) or {}).get("force") or [] if c.get("plot")}   # PLOTFIX · live T10: "land" on a
    tc.forced = [f for f in tc.forced if not (f[0].startswith("appt:") and f[0][5:] in touched - story)]   # plan that only tilted the plane
    H.forced_into_plan(host, tc)
    for c in (getattr(tc, "sched", None) or {}).get("force") or []:   # 6B.4 · placed by the machine this turn
        if c["id"] in touched:
            continue
        if c.get("plot"):                             # PLOTFIX · a story event closes when the page is seen to hold it
            hit = SCH.place(save.db, c["id"], tc.now_after, tc.turn, "forced")
        else:
            hit = SCH.finish(save.db, c["id"], "done", tc.now_after, tc.turn, "forced")
        if hit:
            host.record({"tag": "v2_appt", "turn": tc.turn, "op": "forced", "id": c["id"]})
    STAMINA.sync_states(save, states)                  # FB9 F3 · the strength the acts/walk-hold wrote (the file) is the one these states carry
    tc.words_after = {a: bodies.words(st) for a, st in states.items()}
    tc.told_after = {a: bodies.told(st) for a, st in states.items()}   # STATEALL · the Narrator's [STATUS] …
    for a, st in states.items():                                      # …then remember what a hint said (told once)
        now_said = bodies.said_now(st)
        if now_said != (st.get("said") or {}):
            st["said"] = now_said
            store.save(save.db, st)
    for a in (getattr(tc, "told", None) or {}):                       # live probe T2: someone the Auditor was told about
        if a in states:                                               # who left during the turn is not walked at the end —
            continue                                                  # their hint was repeated next turn. Remember it too.
        st = store.load(save.db, "actor", a)
        if st:
            now_said = bodies.said_now(st)
            if now_said != (st.get("said") or {}):
                st["said"] = now_said
                store.save(save.db, st)
    tc.near_death = DEATH.near_death(states[PC], BODY.load(save.db, PC)) if PC in states else None
    tiers_now = TI.tiers(save)
    for a in list(tc.present_after):                     # an extra at death's door dies by the rule (11: ไม่เรียก AI)
        if a in states and tiers_now.get(a) == "extra" and DEATH.near_death(states[a], BODY.load(save.db, a)):
            LIFECYCLE.die(save, a, DEATH.reason_th(DEATH.near_death(states[a], BODY.load(save.db, a))), tc.now_after, tc.turn, record=host.record)
    tc.present_after = save.present(tc.here_after)
    H.wardrobe_now(host, tc)                             # 10-18 WARDROBE · before the unlocks: dress.look is this turn's
    H.unlocks_now(host, tc)                              # UNLK · last in ④: every value of this turn has moved
    tc.cast_seen = save.note_seen([c.get("id") for c in plan["cast"] if c.get("id")] + tc.present_after)
    tc.forbid_line = PB.forbid_line(tc)
    host.save_index(tc.index)
