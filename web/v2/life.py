"""v2 phase 5 · 5E.1 — life off the scene (แผน NPC มาตรฐาน 7 · plan v2 เฟส 5 5E.1).

Everyone the PC is NOT with is walked to "now" at ① of each turn, by tier (11 · the detail follows importance):
    main      the whole brain, hour by hour (needs · schedule · plans · the people around them · danger)
    support   schedule + needs only (no plans, no social choices)
    extra     not walked — they stand where their schedule says (a place, no meters)
The machine CARRIES OUT each pick (where they go · eat · sleep · the toilet) the same way the in-scene brain does through
labels — so an innkeeper first met at noon has eaten breakfast, and one met at night is asleep in her bed (the 5D dry
run: Marta asleep at 7 am in her own hall because nobody had walked her through the night).

⭐ No AI during the catch-up (5E.1): a pick the brain would hand to the AI is QUEUED for the day's one call (5E.2) and the
machine plays its top option meanwhile — held like any other pick.
Money (5D.3 · 4.9): at each day boundary a main/support person with a purse pays their day's living and, on a work day,
is paid their wage. An extra's purse is born when touched (items.touch_rows) and never drained.

Same bytes however it is cut: a walk to 15:00 then to 16:00 equals a walk straight to 16:00 (steps are the hour grid).
"""
import json
from fractions import Fraction

from . import bodies, store
from . import brain as B
from . import body as BODY
from . import tiers as TI
from . import lifecycle as LC
from .scene import read, write, PC

STEP = 60
SOURCES = {"main": None, "support": ("need", "schedule", "idle", "lust")}     # LEWD · lust: a support NPC seeks too
QUEUE = ("Turn", "brain_queue.json")


def _grid(t0: int, t1: int) -> list:
    """The hour marks in (t0, t1] — the only minutes a decision is made. The rest of the way to t1 only walks the
    meters: deciding at whatever minute a turn happened to stop would make a walk cut at 19:20 differ from one
    straight through (test L4 caught it on the first run)."""
    return list(range((int(t0) // STEP + 1) * STEP, int(t1) + 1, STEP))


def queue_load(db) -> list:
    return list((read(db.joinpath(*QUEUE), {}) or {}).get("items") or [])


def queue_add(db, item: dict) -> bool:
    items = queue_load(db)
    if any(i["who"] == item["who"] and i["day"] == item["day"] and i["key"] == item["key"] for i in items):
        return False
    items.append(item)
    write(db.joinpath(*QUEUE), {"items": items})
    return True


def _carry_out(save, aid, st, o, ctx, now, away=0, engaged=0):
    """The machine does what was picked: go there, then the body act if the place allows it (brain.can_do).

    ACTIONWINS 11-13 · `engaged` = the brain's engaged_until (set by a turn where the plan gave this person a part with
    the PC). While it is live and they are still in the PC's place, the routine does not carry them out of the scene:
    the action in front of the player outranks the schedule. It expires on its own (scene gap), so a long skip lets the
    routine resume instead of freezing the day.
    STABLE 4 (10-24) · out on an errand = they stay where it took them — not only "not back where the PC is": ชนบท T21
    walked Aoi (away to her bedroom, 30 min) to the living room for the 19:00 leisure slot, and the PC listening at her
    door heard her from across the house."""
    from . import intim as IN                         # PEEK P2 (peek_test T1-T4): at their own hand, off the page and with no
    busy = IN.solo_on(save.db, aid, now)              # errand on it (an hour's roll), the 19:00 slot walked her to the market
    with_pc = int(engaged or 0) > int(now) and save.where(aid) == save.where(PC)   # ACTIONWINS · the scene they are in wins
    if o.get("go") and o["go"] in save.places and save.where(aid) != o["go"] \
            and not int(away or 0) > int(now) and not busy and not with_pc \
            and not IN.weak_stay(save, aid, o["go"], now):          # FACEHAB H2 12-12 · weak legs: the routine does not walk them off
        save.set_where(aid, o["go"])
    act = o.get("need")
    asleep = B.is_asleep(st["values"])
    sl = B.table()["asleep"]
    if act and B.can_do(save, aid, save.where(aid), act) and not (act == sl["start_event"] and asleep):
        bodies.apply_event(bodies._link(act), st, ctx)
        asleep = B.is_asleep(st["values"])
    if asleep and o["act"] not in B.SLEEP_ACTS:
        bodies.apply_event(bodies._link(sl["end_event"]), st, ctx)


def _money_day(save, aid, tier, day: int):
    """A day boundary: a main/support person pays the day's living and earns a work day's wage (jobs.json living)."""
    from . import items as I, jobs as J, routine as R
    if tier == "extra" or not I.has_box(save.db, aid):
        return None
    job = J.job_of(save, aid)
    r = R.load(save, aid, day)
    work_day = bool(r) and R.day_kind(save, r, day) == "work" and bool(job)
    led = I.ledger_for(save, day * 1440, 0)
    cost, wage = J.living_cost(job), (J.wage(job) if work_day else 0)
    mid = I.economy()["money"]["id"]
    pay = min(cost, led.money(aid))
    if wage:
        led.create(aid, mid, wage, why="wage")
    if pay:
        led.consume(aid, mid, pay, why="living")
    led.flush()
    return {"wage": wage, "paid": pay}


def walk_offscreen(save, now_min: int, seed: str, turn: int, *, exclude=(), record=None) -> dict:
    """① · everyone not with the PC, to now — in LOCKSTEP: at each hour mark everyone's meters reach it first, then each
    decides in turn (sorted ids), so who they find around them is where people are AT that hour. Walked one person at a
    time, the innkeeper met the smith at 18:00 on one cutting and not on the other (test L4: same bytes however cut).
    → {"walked", "moved", "steps", "queued", "money", "placed"} (the ruler reads it)."""
    tr = TI.tiers(save)
    stats = {"walked": 0, "moved": [], "steps": 0, "queued": 0, "money": 0, "placed": 0}
    skip = set(exclude) | {PC}
    from . import trip as TRIP                           # FARPLACE 12-29 · who came along on a long journey
    along = TRIP.before(save)
    walkers, memo = {}, {}
    for aid in save.npcs():
        if aid in skip or LC.is_dead(save.db, aid):
            continue
        tier = tr.get(aid, "support")
        if tier == "extra":
            _place_extra(save, aid, now_min, stats)
            continue
        card = save.actors.get(aid) or {}
        if not card.get("home") and save.where(aid) in save.places:       # HOMES 12-29 · met before homes were given out
            from . import routine as R
            fp = save.db / "Actors" / aid / "identity.json"
            own = (R.load(save, aid) or {}).get("places") or {}
            if not (own.get("home") or own.get("sleep")) and (h := R.settle(save, aid, save.where(aid))) and (disk := read(fp)):
                write(fp, {**disk, "home": h})
                card["home"] = h
        race = bodies.race_of(save.actors.get(aid), save.db)
        st = store.load(save.db, "actor", aid)
        if st is None:                                     # never looked at: starts existing now (bodies.load) — nothing
            st = bodies.load(save.db, aid, race, now_min)  # to catch up, but they stand where their schedule says
            _place_extra(save, aid, now_min, stats)
            store.save(save.db, st)
            continue
        if not _grid(st["t_min"], now_min):            # 5.10 · lazy: no hour mark crossed = no decision to make; the
            continue                                   # meters catch up on the next mark (a walk cut anywhere = same bytes)
        walkers[aid] = {"st": st, "bd": BODY.load(save.db, aid), "ctx": bodies.ctx_for(race, seed, None, save.db, aid), "tier": tier,
                        "m": B.Mind(save, aid, st["t_min"], seed=seed, turn=turn, values=st["values"], present=[], tier=tier, memo=memo),
                        "before": save.where(aid), "day": st["t_min"] // 1440}
        walkers[aid]["m"].st = B.state(save.db, aid)
    marks = sorted({x for w in walkers.values() for x in _grid(w["st"]["t_min"], now_min)})
    save.defer_where()
    try:
        _walk_marks(save, walkers, marks, seed, turn, stats, record)
    finally:
        save.flush_where()
    for a, w in walkers.items():
        if w.get("dirty"):
            B.save_state(save.db, a, w["m"].st)
        if w["st"]["t_min"] < now_min:
            bodies.walk_state(w["st"], w["bd"], now_min, seed, w["ctx"])   # the minutes after the last mark: meters only
        for mk in w["bd"].pop("new_marks", []):
            BODY.add_mark(save.db, a, mk)
        BODY.save(save.db, a, w["bd"])
        store.save(save.db, w["st"])
        stats["walked"] += 1
        if save.where(a) != w["before"]:
            stats["moved"].append([a, w["before"], save.where(a)])
    TRIP.keep(save, along, now_min)
    if record:
        record({"tag": "v2_offscreen", "turn": turn, **stats})
    return stats


def _walk_marks(save, walkers, marks, seed, turn, stats, record=None):
    """The hour grid of walk_offscreen: at each mark everyone due first reaches it, then each decides in turn.
    10-19 LEWD · after each pick, the hour's lewd roll (lewd.hour) — who sleeps is read off the walk's own meters."""
    from . import intim as IN, lewd as LEWD
    lewd_on = IN.mature(save)
    asleep_of = (lambda o: B.is_asleep(walkers[o]["st"]["values"]) if o in walkers else LEWD._asleep_store(save, o))
    if record is None and lewd_on:                         # a long skip walks with no turn record: count it straight in
        from . import tally as TL
        record = lambda r: TL.note(save, [r], r.get("at") or 0) if r.get("tag") == "v2_lewd" else None
    for x in marks:
        due = [a for a, w in walkers.items() if w["st"]["t_min"] < x]
        for a in due:
            w = walkers[a]
            bodies.walk_state(w["st"], w["bd"], x, seed, w["ctx"])
            if x // 1440 != w["day"]:
                for d in range(w["day"] + 1, x // 1440 + 1):
                    if _money_day(save, a, w["tier"], d):
                        stats["money"] += 1
                w["day"] = x // 1440
        for a in due:
            w, m = walkers[a], walkers[a]["m"]
            m.now, m.day, m.values, m.here = x, x // 1440, w["st"]["values"], save.where(a)
            m.present = [o for o in save.npcs() if o != a and save.where(o) == m.here] + ([PC] if save.here() == m.here else [])
            d = B.decide(m, in_scene=False, only=SOURCES.get(w["tier"]))
            stats["steps"] += 1
            if not d["options"]:
                continue
            o = next((y for y in d["options"] if y["key"] == d["pick"]), None) or d["options"][0]
            if d["mode"] == "ai" and ("stakes" in d["reason"] or d.get("life")):
                # 5E.1 ⭐ never called here — queued for the day's one call, the top stands in. Only what can change a
                # life (high stakes · a big event): a close hour between lunch and a chat hours ago is the machine's
                queue_add(save.db, {"who": a, "day": x // 1440, "t_min": x, "key": o["key"], "reason": d["reason"],
                                    "life": d.get("life", ""), "options": [[y["key"], y["th"], float(y["score"]), y.get("go"), y.get("stakes")]
                                                                           for y in d["options"]]})
                stats["queued"] += 1
            _carry_out(save, a, w["st"], o, w["ctx"], x, m.st.get("away_until"), m.st.get("engaged_until"))
            if o["act"] == "advance" and o.get("target") and lewd_on:   # RESTRAIN · broke toward someone here, nobody watching
                from . import restraint as RS
                r = RS.offscreen(save, a, o["target"], x, seed, turn, record=record)
                stats.setdefault("restrain", []).append([a, o["target"], r.get("act"), r.get("consent"), r["why"]])
            if (B.actions().get(o["act"]) or {}).get("quick"):  # a toilet trip does not take the hour: then the real choice
                m.values = w["st"]["values"]
                d2 = B.decide(m, in_scene=False, only=SOURCES.get(w["tier"]))
                o2 = next((y for y in d2["options"] if not (B.actions().get(y["act"]) or {}).get("quick")), None)
                if o2:
                    _carry_out(save, a, w["st"], o2, w["ctx"], x, m.st.get("away_until"), m.st.get("engaged_until"))
                    o = o2
            if (m.st.get("doing") or {}).get("key") != o["key"]:
                m.st, w["dirty"] = B.held(o, x, turn, "offscreen", m.st), True
            elif B.mark_slot(m.st, o, x):                    # STABLE 3 · the same act, the next slot of the day (lunch → dinner)
                w["dirty"] = True
            if lewd_on:
                # FORCE 11-13 · ar past the force line AND a willing person they want inside the same dwelling: the
                # offscreen hour does NOT roll a solo this time — they are going to them. The turn's `pursue_scan`
                # starts the approach and ④'s `plans_now` walks them in before the prose is written.
                from . import shortplan as SP
                going = SP.force_target(save, a, x) if LEWD.forced(save, a, x) else None
                e = LEWD.hour(save, a, x, seed, turn, asleep_of=asleep_of, record=record) if not going else {}
                if e.get("act"):
                    stats["lewd"] = stats.get("lewd", 0) + 1
                from . import sneak as SNEAK                 # WANT W5 · someone they want asleep within reach, the PC away
                if SNEAK.offpage(save, a, x, seed, turn, asleep_of, lambda y: save.where(y) == save.here(), record=record):
                    stats["sneak_npc"] = stats.get("sneak_npc", 0) + 1


def _place_extra(save, aid, now_min, stats):
    from . import routine as R
    s = R.slot_at(save, aid, now_min)
    if not s:
        return
    p = R.place_for(save, aid, s[1])
    from . import intim as IN, away as AW               # PEEK P2 · an extra at their own hand / out on an errand stays put
    if IN.solo_on(save.db, aid, now_min) or AW.until(save.db, aid, now_min):
        return
    # ACTIONWINS · an extra in the PC's scene does not slip out; read the brain only for the few in that room
    if save.where(aid) == save.where(PC) \
            and int(B.state(save.db, aid).get("engaged_until") or 0) > int(now_min):
        return
    if p and p in save.places and save.where(aid) != p and not IN.weak_stay(save, aid, p, now_min):   # FACEHAB H2 12-12 · weak legs stay
        before = save.where(aid)
        save.set_where(aid, p)
        stats["placed"] += 1
        stats["moved"].append([aid, before, p])


def engage_turn(tc) -> dict:
    """ACTIONWINS 11-13 · who this turn's plan gave a part with the PC → brain `engaged_until = now + scene gap`.

    A part = the plan's cast (its `do`/`say`/`pos` are what they do in the scene) · the act's target · anyone in an
    intimate label with the PC. It is the lock `_carry_out`/`_place_extra` respect: the routine may not walk them out
    while it is live and they are in the PC's place. Every turn with a part refreshes it; a turn without one lets it
    run out (scene gap), then the hour grid owns them again. No AI call, no new switch.
    """
    from . import depth as DP
    save = tc.save
    plan = getattr(tc, "plan", None) or {}
    ids = {c.get("id") for c in (plan.get("cast") or []) if isinstance(c, dict) and c.get("id")}
    tgt = (plan.get("act") or {}).get("target")
    if isinstance(tgt, str) and tgt in save.actors:
        ids.add(tgt)
    for o in getattr(tc, "intim_out", None) or []:
        if not isinstance(o, dict) or o.get("solo"):
            continue
        roles = {o.get("who"), o.get("with")} | set((o.get("roles") or {}).keys())
        if PC in roles:
            ids.update(x for x in roles if x and x != PC)
    ids.discard(PC)
    ids = {a for a in ids if a in save.actors}
    if not ids:
        return {}
    until = int(getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0) + DP.scene_gap()
    out = {}
    for a in sorted(ids):
        st = B.state(save.db, a)
        if int(st.get("engaged_until") or 0) < until:
            st.setdefault("schema", "v2.0")
            st["engaged_until"] = until
            B.save_state(save.db, a, st)
        out[a] = until
    return out
