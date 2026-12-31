"""v2 phase 6 · 6C — time skips in three sizes (docs/plans/v2 เฟส 6 · โลก 6C · data/world/skip.json).

    short  ≤ 1 day      the turn's own path: everyone caught up hour by hour (phase 1) — nothing here
    mid    ≤ 14 days    day by day: the off-screen hour walk (5E.1), the day's news and births, the gate's ONE call a day
    long   > 14 days    summary mode, in chunks of a week (a month past a year): the main people and the PC live ordinary
                        days in coarse cells (bodies.live_days) · supporting people jump to the chunk's end having lived
                        ordinary days (bodies.jump_days) · extras stand where their schedule says · money by the chunk ·
                        the main people choose once a day and only what is high-stakes waits for the chunk's ONE call
                        (without levels: 3 years = ~1,000 Auditor calls — 6C.1 ⚠️)

Before a mid or long skip the player is asked how the PC spends it (6C.3 · `window` → `check_choice`): train a skill ·
work · rest · travel · stay with someone · live as usual — the machine splits the days by the shares. After it, ONE news
card the machine builds from what happened and what the PC knows (6C.4 · a fact the PC has not heard of stays off it).
A skip stops early at a card the PC chose to stop at (6C.1 ⭐) or when the PC is at death's door (phase 3).
"""
import json
import time
from fractions import Fraction
from pathlib import Path

from . import bodies, store
from . import life as L
from . import brain as B
from . import body as BODY
from . import tiers as TI
from . import lifecycle as LC
from . import knows as KN
from . import gate as GT
from . import rel as REL
from . import skills as SK
from . import items as I
from . import atlas
from . import schedule as SCH
from . import death as DEATH
from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "world"
NEWS_DAY = ("Turn", "news_day.json")


def table(db=None) -> dict:
    t = json.loads((DATA / "skip.json").read_text(encoding="utf-8"))
    if db is not None:
        over = read(Path(db) / "World" / "rules" / "skip.json", {}) or {}
        t.update({k: v for k, v in over.items() if k != "schema"})
    return t


def size_of(minutes: int, db=None) -> str:
    t = table(db)
    m = int(minutes)
    return "short" if m <= int(t["short_max_min"]) else "mid" if m <= int(t["mid_max_min"]) else "long"


def chunks(t0: int, t1: int, db=None) -> list:
    """The long skip's pieces, on day boundaries: a week each, a month each once the whole skip is over a year."""
    t = table(db)
    days = int(t["month_days"]) if (t1 - t0) > int(t["month_after_days"]) * 1440 else int(t["chunk_days"])
    out, a = [], int(t0)
    while a < t1:
        b = min(int(t1), (a // 1440 + days) * 1440)
        out.append((a, b))
        a = b
    return out


def span_words(minutes: int) -> str:
    """How long the skip is, in words with a number (SCH.left_words says 'อีกนาน' past 60 days — right for a deadline
    a character speaks of, wrong for the span the player just asked for): the unit after rounding, like left_words."""
    m = int(minutes)
    if m < 90:
        return f"{max(1, m)} นาที"
    if round(m / 60) < 24:
        return f"{round(m / 60)} ชั่วโมง"
    d = round(m / 1440)
    if d < 7:
        return f"{d} วัน"
    if d < 28:
        w, r = divmod(d, 7)
        return f"{w} สัปดาห์" + (f" {r} วัน" if r and w < 2 else "")
    if d < 365:
        return f"{round(d / 30)} เดือน"
    y, r = divmod(d, 365)
    mo = round(r / 30)
    return f"{y} ปี" + (f" {mo} เดือน" if 0 < mo < 12 else "") if mo < 12 else f"{y + 1} ปี"


# ── before: the window (6C.3) ─────────────────────────────────────────────────────────────────────
def stops(save, t0: int, t1: int) -> list:
    """Cards the PC knows that fall due inside the skip — the window offers to stop at each."""
    return [c for c in SCH.active(save.db).values() if c.get("state") == "set" and (c.get("knows") or {}).get("pc")
            and c.get("due_min") is not None and int(t0) < int(c["due_min"]) <= int(t1)]


def fate_stop(save, t0: int, t1: int):
    """LORDFIX 12-29 (เจ้านาย: "หยุดเฉพาะนัดชี้ชะตา") · the first day inside the skip when others decide the PC's fate: played, never
    slept through (a council's verdict on the PC was a "พลาด" line in the news). → its card | None."""
    return min((c for c in stops(save, t0, t1) if c.get("sort") == "fate"), key=lambda c: (int(c["due_min"]), c["id"]), default=None)


def window(save, t0: int, minutes: int) -> dict:
    """What the pre-skip window shows: the span in words · the cards inside it · the activities and their choices."""
    from . import reveal as RV
    t = table(save.db)
    sheet = SK.load(save.db, PC)
    reach = atlas.reach(save, save.here(), t_min=t0, gates=False)
    return {"minutes": int(minutes), "words": span_words(minutes), "size": size_of(minutes, save.db),
            "stops": [{"id": c["id"], "what": c["what"], "words": SCH.left_words(int(c["due_min"]) - t0, save.db)}
                      for c in sorted(stops(save, t0, t0 + minutes), key=lambda c: c["due_min"])],
            "acts": [{"id": k, "th": v["th"], "needs": v.get("needs")} for k, v in t["activities"].items()],
            "skills": [{"id": sid, "name": e.get("name") or sid, "band": SK.band(e.get("lvl", 0))} for sid, e in (sheet.get("skills") or {}).items()],
            "places": [{"id": q, "name": save.place_name(q), "words": atlas.dist_word(m)} for q, m in sorted(reach.items(), key=lambda x: x[1])
                       if atlas.pc_knows_place(save, q) and m <= minutes][:12],
            "people": [{"id": a, "name": save.name(a)} for a in save.npcs() if RV.pc_name(save, a) and not LC.is_dead(save.db, a)],
            "max_acts": int(t["max_acts"])}


def check_choice(save, choice, win: dict) -> dict:
    """The player's answer → {acts: [{id, share, skill|place|who}], stop}. Unknown pieces fall back to 'normal'; shares
    are made to add to 1 (6C.3: "ไม่เลือก = ใช้ชีวิตตามปกติ")."""
    ok_skill = {s["id"] for s in win["skills"]}
    ok_place = {p["id"] for p in win["places"]}
    ok_who = {p["id"] for p in win["people"]}
    acts = []
    for a in ((choice or {}).get("acts") or [])[:win["max_acts"]]:
        aid = a.get("id")
        if aid not in {x["id"] for x in win["acts"]}:
            continue
        need = {"skill": ok_skill, "place": ok_place, "who": ok_who}
        n = next((x["needs"] for x in win["acts"] if x["id"] == aid), None)
        if n and a.get(n) not in need[n]:
            continue
        acts.append({"id": aid, "share": max(0.0, float(a.get("share") or 1)), **({n: a[n]} if n else {})})
    if not acts:
        acts = [{"id": "normal", "share": 1.0}]
    tot = sum(a["share"] for a in acts) or 1.0
    for a in acts:
        a["share"] = round(a["share"] / tot, 4)
    stop = (choice or {}).get("stop")
    return {"acts": acts, "stop": stop if stop in {s["id"] for s in win["stops"]} else None}


# ── during ────────────────────────────────────────────────────────────────────────────────────────
def days_pass(save, d_from: int, d_to: int, seed: str, turn: int, record=None) -> int:
    """Each day boundary (d_from, d_to]: big news along the social graph · births at term · old age (the same steps as
    turn.spread_news, and its marker is moved so the turn after the skip does not walk them again)."""
    from . import intim as IN
    fp = save.db.joinpath(*NEWS_DAY)
    last = int((read(fp, {}) or {}).get("day", d_from))
    n = 0
    for d in range(last + 1, int(d_to) + 1):
        moved = KN.spread(save, d, seed, settle=True, to_pc=True)
        if moved and record:
            record({"tag": "v2_news", "turn": turn, "day": d, "passed": moved})
        if moved:
            fs = KN.facts(save.db)
            for f in {m[2] for m in moved}:
                IN.jealousy(save, fs[f], [m[1] for m in moved if m[2] == f], d, turn, record)
        LC.day_pass(save, d, seed, turn, record)
        from . import lifeevents as LE                          # LIVINGWORLD W2 · life events (same d, seed, turn, record)
        LE.day_pass(save, d, seed, turn, record, now_min=int(d_to) * 1440)
        from . import media as MD                               # LIVINGWORLD W3 · the day's headlines (same spot as the life events)
        MD.day_pass(save, d, record, turn)
        n += 1
    write(fp, {"day": max(last, int(d_to))})
    from . import realm as RM, law as LAW                       # 6D · the realm walks with the days (its own clock: no twice)
    RM.catch_up(save, int(d_to) * 1440, seed, record)
    LAW.sync(save, int(d_to) * 1440, turn, record)              # a crime's news that reached the holder on the way
    return n


def money_span(save, aid: str, tier: str, d0: int, d1: int):
    """life._money_day for the days [d0, d1) in ONE ledger write (a long skip day by day = a write per person per day)."""
    from . import jobs as J, routine as R
    if tier == "extra" or not I.has_box(save.db, aid) or d1 <= d0:
        return None
    job = J.job_of(save, aid)
    work = 0
    for d in range(d0, d1):
        r = R.load(save, aid, d)
        work += bool(r) and R.day_kind(save, r, d) == "work" and bool(job)
    led = I.ledger_for(save, d0 * 1440, 0)
    mid = I.economy()["money"]["id"]
    wage, cost = J.wage(job) * work if job else 0, J.living_cost(job) * (d1 - d0)
    if wage:
        led.create(aid, mid, wage, why="wage")
    pay = min(cost, led.money(aid))
    if pay:
        led.consume(aid, mid, pay, why="living")
    led.flush()
    return {"wage": wage, "paid": pay}


def _long_chunk(save, a: int, b: int, seed: str, turn: int, stats: dict):
    t = table(save.db)
    tr = TI.tiers(save)
    from . import trip as TRIP                           # FARPLACE 12-29 · who came along on a long journey
    along = TRIP.before(save)
    memo = {}
    for aid in save.npcs():
        if LC.is_dead(save.db, aid):
            continue
        tier = tr.get(aid, "support")
        if tier == "extra":
            L._place_extra(save, aid, b, stats)
            continue
        st = store.load(save.db, "actor", aid)
        if st is None:
            L._place_extra(save, aid, b, stats)
            continue
        race = bodies.race_of(save.actors.get(aid), save.db)
        ctx = bodies.ctx_for(race, seed, None, save.db, aid)
        bd = BODY.load(save.db, aid)
        if tier == "main":
            # once a day at decide_at: what would they do with their evening — only what can change a life waits for the
            # chunk's ONE call (5E.1: never called in the walk) · queued under the chunk's first day = the gate's cap is per chunk
            for d in range(a // 1440, (b - 1) // 1440 + 1):
                at = d * 1440 + int(t["decide_at"])
                if not (a < at <= b):
                    continue
                bodies.live_days(st, bd, at, seed, ctx)
                m = B.Mind(save, aid, at, seed=seed, turn=turn, values=st["values"], present=[], tier=tier, memo=memo)
                m.st = B.state(save.db, aid)
                dd = B.decide(m, in_scene=False)
                stats["decided"] += 1
                if dd["mode"] == "ai" and ("stakes" in dd["reason"] or dd.get("life")) and dd["options"]:
                    o = next((y for y in dd["options"] if y["key"] == dd["pick"]), None) or dd["options"][0]
                    stats["queued"] += bool(L.queue_add(save.db, {"who": aid, "day": a // 1440, "t_min": at, "key": o["key"], "reason": dd["reason"],
                                          "life": dd.get("life", ""), "options": [[y["key"], y["th"], float(y["score"]), y.get("go"), y.get("stakes")]
                                                                                 for y in dd["options"]]}))   # one per person per chunk
            bodies.live_days(st, bd, b, seed, ctx)
        else:
            bodies.jump_days(st, bd, b, seed, ctx)
        bodies.mess_after(save.db, st)               # VOICEPLAY V3 · a washed person's mess is gone
        for mk in bd.pop("new_marks", []):
            BODY.add_mark(save.db, aid, mk)
        BODY.save(save.db, aid, bd)
        store.save(save.db, st)
        money_span(save, aid, tier, a // 1440, b // 1440)
        L._place_extra(save, aid, b, stats)          # where their schedule has them at the chunk's end
        stats["walked"] += 1
    TRIP.keep(save, along, b)


def exert_minutes(save, a: int, b: int, choice: dict) -> list:
    """10-03 (เจ้านายมอบ "จัดการจนจบเฟส 6"): the days of [a, b) the PC trained their body — the train shares whose skill's
    category trains_body (combat · body), spread evenly over the days (share ½ = every other day, never two weeks then
    nothing) · one minute each at the race-free hour `train.at` of skip.json. Before it a skip spent training gave XP and
    never a day of exercise ⇒ 3 years of it never grew a muscle."""
    t = table(save.db)
    sheet = SK.load(save.db, PC)
    cats = SK.table()["cats"]
    share = sum((Fraction(str(x["share"])) for x in choice["acts"] if x["id"] == "train"
                 and (cats.get(((sheet["skills"].get(x.get("skill")) or {}).get("cat"))) or {}).get("trains_body")), Fraction(0))
    share = min(share, Fraction(1))
    if not share:
        return []
    at = int(t["activities"]["train"].get("at_min", 600))
    out = []
    for k, d in enumerate(range(a // 1440, (b - 1) // 1440 + 1)):
        m = d * 1440 + at
        if a < m <= b and int((k + 1) * share) > int(k * share):     # Bresenham: n·share training days in any n
            out.append(m)
    return out


def _pc_span(save, a: int, b: int, seed: str, size: str, choice: dict, out: dict,
             care_span: bool = False, sleep_through: bool = False, no_sleep: bool = False):
    """The PC through [a, b): the body (an ordinary life — fed, slept), then the shares of the chosen activities.
    SLEEPSKIP 11-08: `care_span` says the whole skip ≥ the race's min_hours even though this midnight piece may be
    shorter · `sleep_through` / `no_sleep` are the player's own sleep words, applied for the whole skip."""
    t = table(save.db)
    st = bodies.load(save.db, PC, bodies.race_of(save.actors.get(PC), save.db), a)
    bd = BODY.load(save.db, PC)
    ctx = bodies.ctx_for(bodies.race_of(save.actors.get(PC), save.db), seed, None)
    exert = exert_minutes(save, a, b, choice)
    if size == "long":
        bodies.live_days(st, bd, b, seed, ctx, exert=exert)
    else:
        bodies.walk_state(st, bd, b, seed, ctx, care=True, wash=True, exert=exert, care_span=care_span,
                          sleep_through=sleep_through, no_sleep=no_sleep)
    bodies.mess_after(save.db, st)                   # VOICEPLAY V3 · the wash of a care skip takes the PC's mess off
    for mk in bd.pop("new_marks", []):
        BODY.add_mark(save.db, PC, mk)
    BODY.save(save.db, PC, bd)
    store.save(save.db, st)
    days = Fraction(b - a, 1440)
    acts = t["activities"]
    sheet, sheet_dirty = None, False
    led = None
    for act in choice["acts"]:
        share = Fraction(str(act["share"]))
        if act["id"] == "train":
            sheet = sheet or SK.load(save.db, PC)
            n = int(days * share * int(acts["train"]["per_day"]))
            for k in range(n):
                SK.award(sheet, act["skill"], acts["train"]["diff"], acts["train"]["grade"], a + (k * (b - a)) // max(1, n))
            sheet_dirty = sheet_dirty or n > 0
        elif act["id"] == "work":
            led = led or I.ledger_for(save, a, 0)
            w = int(days * share * int(acts["work"]["wage_per_day"]))
            if w:
                led.create(PC, I.economy()["money"]["id"], w, why="work")
                out["earned"] += w
        elif act["id"] == "with" and act.get("who"):
            for d in range(a // 1440, (b - 1) // 1440 + 1):
                if a <= d * 1440 + 720 < b:
                    REL.together(save.db, act["who"], PC, d, 0)
                    for f, _r in KN.recalled(save.db, act["who"], d * 1440 + 720):   # a day together: their big news is told
                        if f["weight"] == "big" and KN.learn(save.db, PC, f["id"], "heard", d * 1440 + 720, frm=act["who"]):
                            out["told"] += 1
    if sheet_dirty:
        SK.save(save.db, PC, sheet)
    led = led or I.ledger_for(save, a, 0)
    cost = int(days * int(t["pc_living_per_day"]))
    pay = min(cost, led.money(PC))
    if pay:
        led.consume(PC, I.economy()["money"]["id"], pay, why="living")
        out["paid"] += pay
    led.flush()
    return st, bd


def run(save, t0: int, t1: int, seed: str, turn: int, choice: dict, call_json=None, record=None,
        progress=None, cancel=None, sleep_through: bool = False, no_sleep: bool = False, fate: bool = True) -> dict:
    """The whole skip from t0 to t1 (the clock itself is the turn's: it moves by the returned `to`). → {size, from, to,
    stopped, calls, secs, news, stats}. `progress(done, of)` after each piece · `cancel()` true = stop between pieces
    (the player left mid-skip: the turn is rolled back, so the half-skip is never kept).
    SLEEPSKIP 11-08: `sleep_through` / `no_sleep` are the player's own sleep words for this skip (PC only)."""
    started = time.perf_counter()
    from . import intim as IN
    IN.solo_arm(save, t0, turn)                       # PEEK P1a · a hand armed on the label turn starts with the skip
    size = size_of(t1 - t0, save.db)
    stop_card = SCH.get(save.db, choice.get("stop")) if choice.get("stop") else None
    if stop_card and t0 < int(stop_card["due_min"]) <= t1:
        t1 = int(stop_card["due_min"])
    day = fate_stop(save, t0, t1) if fate else None
    if day:
        stop_card, t1 = day, int(day["due_min"])
    beat_card = plot_stop(save, t0, t1)
    if beat_card:
        t1 = int(beat_card["due_min"])
        if not (stop_card and int(stop_card["due_min"]) == t1):
            stop_card = None
    # SLEEPSKIP · the whole span is a care skip even when a midnight piece alone is shorter than min_hours
    care_span = (t1 - t0) >= bodies.care_min_minutes(bodies.race_of(save.actors.get(PC), save.db))
    stats = {"walked": 0, "moved": [], "steps": 0, "queued": 0, "money": 0, "placed": 0, "decided": 0}
    out = {"earned": 0, "paid": 0, "told": 0}
    before = _snapshot(save)
    travel = next((a for a in choice["acts"] if a["id"] == "travel"), None)
    if travel:
        w = atlas.find(save, save.here(), travel["place"], who=PC, t_min=t0)
        if w["ok"] and w["min"] <= t1 - t0:
            save.set_where(PC, travel["place"])
            atlas.learn(save, place=travel["place"], how="been", t_min=t0 + w["min"])
            out["went"] = {"to": travel["place"], "min": w["min"]}
            from .cosmos import journey as _jr           # MAPGEN G5.1 · the long way goes through the skip: fuel moves with it
            _jr.after_travel(save, {"legs": w["legs"]})
    pieces = chunks(t0, t1, save.db) if size == "long" else [(a, b) for a, b in _days(t0, t1)]
    calls, stopped = 0, None
    for i, (a, b) in enumerate(pieces):
        if cancel and cancel():
            stopped, t1 = {"why": "cancel"}, a
            break
        if size == "long":
            _long_chunk(save, a, b, seed, turn, stats)
        else:
            s = L.walk_offscreen(save, b, seed, turn, exclude=[], record=None)
            for k in ("steps", "queued", "money", "placed"):
                stats[k] += s[k]
        days_pass(save, a // 1440, b // 1440, seed, turn, record)
        st, bd = _pc_span(save, a, b, seed, size, choice, out, care_span=care_span,
                          sleep_through=sleep_through, no_sleep=no_sleep)
        if call_json is not None:
            r = GT.run_day(save, call_json, b, turn, record)
            calls += bool(r.get("called"))
        if progress:
            progress(i + 1, len(pieces))
        why = DEATH.near_death(st, bd)
        if why:
            stopped, t1 = {"why": "near_death", "reason": why}, b
            break
    if not stopped and stop_card and int(stop_card["due_min"]) == t1:
        stopped = {"why": "card", "id": stop_card["id"], "what": stop_card["what"]}
    if not stopped and beat_card and int(beat_card["due_min"]) == t1:
        stopped = {"why": "plot", "id": beat_card["id"]}       # the words stay the scene's to tell
    if not travel and not (stopped and stopped.get("why") in ("card", "cancel", "plot")):
        out["home"] = go_home(save, t1)
        if not stopped and t1 - t0 >= 240:                # cut short (near death) = nobody had time to come
            bring(save, choice, t1)
    out["kept"] = duties_kept(save, t0, t1, turn)
    out["missed"] = close_passed(save, t0, t1, turn, keep=stopped["id"] if stopped and stopped.get("why") in ("card", "plot") else None)
    quiet_lived(save, t1)
    news = build_news(save, t0, t1, before, out)
    res = {"size": size, "from": int(t0), "to": int(t1), "stopped": stopped, "calls": calls,
           "secs": round(time.perf_counter() - started, 2), "news": news, "stats": {k: v for k, v in stats.items() if k != "moved"}}
    if record:
        record({"tag": "v2_skip", "turn": turn, **{k: v for k, v in res.items() if k != "news"}, "news_n": sum(len(v) for v in news.values())})
    return res


def _days(t0, t1):
    a = int(t0)
    while a < t1:
        b = min(int(t1), (a // 1440 + 1) * 1440)
        yield a, b
        a = b


def quiet_lived(save, t1: int):
    """What the body walk noted on the way (fell asleep · relieved …) is the skip's ordinary life, not this minute's —
    left in `emitted`, the next turn forced 'เอเรนหลับไปเองเพราะง่วงจนทนไม่ไหว' (twice) into every scene after a skip
    (live 6C a/b, all three skip turns). What matters reached the news card; the rest is dropped here."""
    for aid in [PC] + list(save.npcs()):
        st = store.load(save.db, "actor", aid)
        if st and st.get("emitted"):
            keep = [e for e in st["emitted"] if int(e.get("t_min") or 0) > int(t1)]
            if len(keep) != len(st["emitted"]):
                st["emitted"] = keep
                store.save(save.db, st)


def base_of(save) -> str:
    """Where the PC lives: the card's `home` when the author gave one, else where the story opened (their lodging)."""
    from .scene import read as _r
    card = _r(save.db / "Actors" / PC / "identity.json", {}) or {}
    return card.get("home") if card.get("home") in save.places else (save.opening.get("place") or "")


def bring(save, choice: dict, t_min: int):
    """SIAMFIX 12-29 · whoever the player chose to spend the time with is there when it ends, unless they are over four hours away."""
    for act in (choice or {}).get("acts") or []:
        who = act.get("who") if isinstance(act, dict) and act.get("id") == "with" else None
        if who not in save.npcs() or save.where(who) == save.here():
            continue
        w = atlas.find(save, save.where(who), save.here(), who=who, t_min=t_min) if save.where(who) in save.places else {}
        if w.get("ok") and int(w.get("min") or 0) <= 240:
            save.set_where(who, save.here())


STAY = ("Turn", "stay.json")


def _stays(save) -> dict:
    """{place: minutes}, {} when the file is missing or damaged — a side note never costs the player a skip."""
    import json
    try:
        at = json.loads(save.db.joinpath(*STAY).read_text(encoding="utf-8")).get("at") or {}
        return {k: int(v) for k, v in at.items() if k in save.places}
    except Exception:
        return {}


def note_stay(save, minutes: int):
    """SIAMFIX 12-29 · the story minutes the PC has spent at each place, the old ones fading (halved past 120 days in all)."""
    from .scene import write as _w
    here, minutes = save.here(), int(minutes)
    if minutes <= 0 or here not in save.places:
        return
    fp = save.db.joinpath(*STAY)
    at = _stays(save)
    at[here] = at.get(here, 0) + minutes
    if sum(at.values()) > 120 * 1440:
        at = {k: v // 2 for k, v in at.items() if v // 2 >= 60}
    _w(fp, {"at": at})


def lodging(save, t_min: int):
    """Where the PC has really been living of late, when it is not home and home is far: at least two days there, within four hours of
    here. A year "at school" ended in the embassy where the skip had been typed."""
    at = _stays(save)
    here = save.here()
    for k in sorted(at, key=lambda k: (-at[k], k)):         # the old home, months away, no longer hides the school down the road
        if k == here or at[k] < 2 * 1440 or k not in save.places:
            if k == here or at[k] < 2 * 1440:
                return None
            continue
        w = atlas.find(save, here, k, who=PC, t_min=t_min)
        if w.get("ok") and int(w.get("min") or 0) <= 240:
            return k
    return None


def go_home(save, t_min: int):
    """Days of ordinary life end where the PC lives, not where they stood when the skip began (live 6C a: three months
    later the PC was still in the forge holding the knife 'just picked up'; the Narrator woke them in their room while the
    machine kept them at the market). A base more than an hour away (moved on to another town) = they live where they are."""
    base, here = base_of(save), save.here()
    if not base or base == here:
        return None
    w = atlas.find(save, here, base, who=PC, t_min=t_min)
    if not w.get("ok") or int(w.get("min") or 0) > 60:
        base = lodging(save, t_min)
        if not base:
            return None
    save.set_where(PC, base)
    return base


def _beats(save) -> dict:
    """{schedule card id: beat} of the story beats not decided yet — {} without a plot or when the author let go of it."""
    from . import plot as PL
    if not PL.has_plot(save.db) or PL.hold(save.db) == "free":
        return {}
    st = PL.load_state(save.db)
    return {f"pb_{bid}": dict(b, id=bid) for bid, b in PL.load_beats(save.db).items() if PL.state_of(st, bid) not in PL.DECIDED}


def _needs_pc(save, b: dict) -> bool:
    """A beat the PC has a part in: a role is theirs, a condition wants them there, or its words name them."""
    text = f"{b.get('what') or ''} {b.get('effect') or ''}"
    return PC in (b.get("role") or {}).values() or any(c.get("c") == "with_pc" or c.get("who") == PC for c in b.get("conds") or []) \
        or (len(save.name(PC)) >= 3 and save.name(PC) in text)


def plot_stop(save, t0: int, t1: int):
    """CHRONICLE 12-29 · the first beat inside the skip that needs the PC: days do not run past it (it used to be closed as
    'happened off screen' with nobody told: two beats of แคมเปญเจ้าชายสยาม were gone after one 60-day skip). → its card | None."""
    from . import plot as PL
    beats, act, st = _beats(save), SCH.active(save.db), PL.load_state(save.db)
    rows = [c for cid, b in beats.items() if (c := act.get(cid)) and c.get("state") == "set" and c.get("due_min") is not None
            and int(t0) < int(c["due_min"]) <= int(t1) and _needs_pc(save, b) and not PL.waiting_on(PL.load_beats(save.db), b, st)
            and not PL.world_open(save, b, int(c["due_min"]))]
    return min(rows, key=lambda c: (int(c["due_min"]), c["id"])) if rows else None


def _beat_passed(save, c: dict, b: dict, t1: int, turn: int) -> bool:
    """A beat whose time ran out inside the skip and needs nobody from the scene: it happened, and the PC hears of it. Not
    possible as written (someone it needs is gone) or waiting for another beat → False: the plot's own rules take it."""
    from . import plot as PL
    beats, st = PL.load_beats(save.db), PL.load_state(save.db)
    at = int(c["due_min"])
    if _needs_pc(save, b) or PL.waiting_on(beats, b, st) or PL.world_open(save, b, at) or PL.check_beat(save, b, at, st, hold_=PL.hold(save.db), due=True)["case"] != "ok":
        return False
    SCH.finish(save.db, c["id"], "done", at, turn, "เกิดขึ้นระหว่างข้ามเวลา")
    who = [a for a in (b.get("role") or {}).values() if a in save.actors and a != PC]
    f = KN.add_fact(save.db, "plot:" + b["id"], who, str(b.get("what") or c["what"]), "big", at, turn)
    KN.witness(save, f, who, at)
    KN.learn(save.db, PC, f["id"], "heard", int(t1))
    PL.tick(save, at, turn, {"due": [], "force": []})       # its own row (fired) now, so a beat that follows it may come next
    return True


def duties_kept(save, t0: int, t1: int, turn: int) -> list:
    """LORDFIX 12-29 · what the PC ordered or owes (wages, an instalment) and whose day came inside the skip was done, on its day, without a
    scene; it used to be "พลาด". → [what] for the news card."""
    kept = []
    for c in sorted(stops(save, t0, t1), key=lambda c: (int(c["due_min"]), c["id"])):
        if c.get("sort") == "duty" and not c.get("plot"):
            SCH.finish(save.db, c["id"], "done", int(c["due_min"]), turn, "ทำตามกำหนดระหว่างข้ามเวลา")
            kept.append(c["what"])
    return kept


def close_passed(save, t0: int, t1: int, turn: int, keep=None) -> list:
    """Cards whose grace ran out inside the skip are not the next turn's beats (SCH.tick would FORCE a 3-month-old
    meeting into the opening scene): one the PC was part of is missed (expired) — on the news card when the PC knew of
    it · one between other people happened off screen (done). A card still inside its grace at the end stays for the
    Auditor to place, as on any turn; the card the skip stopped at (`keep`) is the scene. → [what] the PC missed."""
    missed, beats = [], _beats(save)
    for c in sorted(SCH.active(save.db).values(), key=lambda c: (int(c.get("due_min") or 0), c["id"])):
        if c["id"] in beats and c["id"] != keep and SCH.status(c, t1, save.db) == "over":
            _beat_passed(save, c, beats[c["id"]], t1, turn)      # not possible → it stays, and the turn's plot.tick decides
            continue
        if c["id"] == keep or c.get("due_min") is None or SCH.status(c, t1, save.db) != "over":
            continue
        if not (int(t0) < int(c["due_min"]) + int(c.get("grace_min") or 0) < int(t1)):
            continue
        pcs = c.get("owner") == PC or PC in ((c.get("knows") or {}).get("chars") or [])
        SCH.finish(save.db, c["id"], "expired" if pcs else "done", t1, turn, "ผ่านไประหว่างข้ามเวลา")
        if pcs and (c.get("knows") or {}).get("pc"):
            missed.append(c["what"])
    return missed


# ── the paused turn (6C.3 · the window waits in _Durable/pending_turn.json, like the near-death question) ──────────
def pending(db) -> dict | None:
    p = DEATH.pending(db, kind="skip")
    return p


def set_pending(db, obj: dict):
    DEATH.set_pending(db, {**obj, "kind": "skip"})


# ── after: the news card (6C.4) ──────────────────────────────────────────────────────────────────
def _snapshot(save) -> dict:
    sheet = SK.load(save.db, PC)
    led = I.ledger_for(save, 0, 0)
    bd = BODY.load(save.db, PC)
    return {"skills": {sid: (e.get("name") or sid, SK.band(e.get("lvl", 0))) for sid, e in (sheet.get("skills") or {}).items()},
            "money": led.money(PC), "wounds": {w["id"]: w for w in bd["wounds"]}, "where": save.here(),
            "facts": set(KN.lines(save.db, PC)), "towns": _towns(save)}


def _towns(save) -> dict:
    """6D · each town the PC knows of: its people (a number) and how its food/unrest read — for the news card."""
    from . import population as POP, realm as RM
    out = {}
    for p in POP.settlements(save):
        if atlas.pc_knows_place(save, p):
            b = RM.bands(save, "place", p)
            out[p] = {"n": POP.total(POP.load(save.db, p)), "food": b.get("food", ""), "unrest": b.get("unrest", "")}
    return out


def build_news(save, t0: int, t1: int, before: dict, out: dict, town: bool = False) -> dict:
    """Three headings — the PC · the people close · the world — built from what happened, never written freely, and only
    what the PC knows (a fact it has not heard stays off: it learns later, by rumour or by seeing — 5E.3)."""
    t = table(save.db)
    after = _snapshot(save)
    pc = []
    for sid, (name, band) in after["skills"].items():
        if before["skills"].get(sid, (name, None))[1] != band:
            pc.append(f"ฝีมือ{name}ขึ้นเป็น '{band}'")
    if out.get("went"):
        pc.append(f"เดินทางไปถึง{save.place_name(out['went']['to'])}")
    if out["earned"]:
        pc.append(f"ได้ค่าจ้าง {I.money_words(save.db, out['earned'])}")
    if out["paid"]:
        pc.append(f"จ่ายค่ากินอยู่ {I.money_words(save.db, out['paid'])}")
    for what in out.get("kept") or []:
        pc.append(f"ทำตามกำหนดแล้ว: {what}")
    for what in out.get("missed") or []:
        pc.append(f"พลาด: {what}")
    now_wounds = BODY.load(save.db, PC)["wounds"]
    for w in now_wounds:
        if w["id"] in before["wounds"] and BODY.stage_of(w, t1) == "healed" and BODY.stage_of(before["wounds"][w["id"]], t0) != "healed":
            pc.append(f"แผลที่{(BODY.parts().get(w['part']) or {}).get('th', w['part'])}หายแล้ว")
    fs = KN.facts(save.db)
    new = [fs[f] for f in after["facts"] - before["facts"] if f in fs and int(t0) <= int(fs[f]["t_min"]) <= int(t1)]
    new += [fs[f] for f, r in KN.lines(save.db, PC).items() if f in fs and f not in before["facts"] and fs[f] not in new]
    own = f"{save.name(PC)} → "                          # 12-29 · the record of the PC's own deed ("… → …: ช่วยเหลือ") is no news to the PC
    new = [f for f in new if not str(f["what"]).startswith(own)]
    known = {a for a in save.npcs() if REL.load(save.db, a, PC)}
    close = [f["what"] for f in sorted(new, key=lambda f: f["t_min"]) if set(f.get("about") or []) & known]
    beats = [f["what"] for f in sorted(new, key=lambda f: f["t_min"]) if str(f.get("kind")).startswith("plot:")]
    close = [x for x in close if x not in beats]
    world = beats + [f["what"] for f in sorted(new, key=lambda f: f["t_min"]) if f["weight"] == "big" and f["what"] not in close + beats
                     and (town or not str(f.get("kind")).startswith("life:"))]     # 12-29 · a stranger who lost a job is town talk (told on coming back: town=True), not the world's news
    for p, a in after["towns"].items():                 # 6D · a town the PC knows changed visibly (≥ the news share · its mood)
        b = before["towns"].get(p)
        if not b:
            continue
        nm = save.place_name(p)
        if b["n"] and abs(a["n"] - b["n"]) * 100 >= b["n"] * int(t.get("town_news_pct", 5)):
            world.append(f"ผู้คนใน{nm}{'เพิ่มขึ้น' if a['n'] > b['n'] else 'ลดลง'}ราว {abs(a['n'] - b['n']) * 100 // b['n']}%")
        for k in ("food", "unrest"):
            if a[k] != b[k] and a[k]:
                world.append(f"{nm}: {a[k]}")
    mx = t["news_max"]
    return {"pc": pc[:mx["pc"]], "close": list(dict.fromkeys(close))[:mx["close"]], "world": list(dict.fromkeys(world))[:mx["world"]]}
