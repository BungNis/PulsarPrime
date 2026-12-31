"""v2 phase 5 · 5D.2 — the weekly schedule (แผน NPC มาตรฐาน 6).

    Actors/<id>/routine.json   {"days": {kind: [[from_h, to_h, act, fn], …]}, "week": [kind per weekday],
                                "places": {fn: place id}}  — every key optional; a missing one comes from the job
    World/calendar.json        {"week_start": 0, "special": [{"day": n, "kind": "<day kind>"}]} — optional

A slot is an OFFER on the brain's menu (work = class 3 duty · the rest = class 6), never an order (lesson
routine_lane: "a full meter changes a weight, it does not overwrite" — a robot that walks to the toilet every time
puts the player in the toilet with everyone). "Where" is a place FUNCTION (work · eat · sleep · home · leisure ·
near) the machine turns into a real place, so a schedule never names a room that the map may rename.
"""
import hashlib
from fractions import Fraction
from pathlib import Path

from . import jobs as J
from .scene import read

FNS = ("work", "eat", "sleep", "home", "leisure", "near")


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "routine.json"


def calendar(db) -> dict:
    return read(Path(db) / "World" / "calendar.json", {}) or {}


def load(save, aid, day: int = 0) -> dict:
    """The person's schedule for the week containing `day`: their own file over their job's pattern. {} = none
    (a person with neither has no schedule offers — the menu still has needs, people and idling)."""
    own = read(_fp(save.db, aid), {}) or {}
    job = J.job_of(save, aid)
    lay = layers(save.db, aid)
    if not own and not job and not lay:
        return {}
    base = J.schedule(job, int(day) // 7) if (own or job) else {"days": {}, "week": ["rest"]}
    days = dict(base["days"])
    days.update(own.get("days") or {})
    places = dict(own.get("places") or {})
    for _uid, _d, e, _rec in lay:                  # UNLK2 U2 · an unlock that is on moves a place function (the later wins)
        places.update({str(k): str(v) for k, v in (e.get("places") or {}).items()})
        if e.get("kind") == "home":                # U3 · moved in: home and bed both there
            places.update({"home": str(e["place"]), "sleep": str(e["place"])})
    return {"days": days, "week": list(own.get("week") or base["week"]), "places": places, "job": job, "lay": lay}


# ── UNLK2 U2 (10-20) · an unlock changes the routine ─────────────────────────────────────────────────────
# เจ้านาย: "กิจวัตร เมื่อปลดแล้ว กิจวัตรจะเปลี่ยน … ให้หน้าที่อื่นทำได้ด้วย". The routine effect is read here, on top of
# routine.json and the job — never written into them, so an unlock turned back (undo · a rewound turn) leaves the
# schedule as it was. Several unlocks on one hour: the one that came on LATER wins.
def layers(db, aid) -> list:
    """[(uid, def, effect, state rec)] the routine effects of `aid`'s unlocks that are on — oldest first."""
    from . import unlock as UL
    out = []
    st = None
    for uid, d, e in UL.active(db, aid):
        if e.get("kind") not in ("routine", "home"):
            continue
        st = st if st is not None else (UL.state(db, aid).get("u") or {})
        rec = st.get(uid) or {}
        i = (d.get("then") or []).index(e) if e in (d.get("then") or []) else 0
        f = e.get("for") or "unlock"
        if isinstance(f, dict) and "min" in f and rec.get("at") is not None and \
                _now_of(db) >= int(rec["at"]) + int(f["min"]):
            continue
        if str(i) in (rec.get("rt_end") or {}):       # its `until` came true at a check — over for good
            continue
        out.append((uid, d, e, rec))
    return sorted(out, key=lambda x: (int(x[3].get("at") or 0), int(x[3].get("turn") or 0)))


def _now_of(db) -> int:
    try:
        from .wingman.registry import now_of
        return int(now_of(db))
    except Exception:
        return 0


def hm(x) -> int:
    """"19:30" · 19.5 · 19 → minutes of the day."""
    if isinstance(x, str) and ":" in x:
        h, m = x.split(":", 1)
        return int(h) * 60 + int(m)
    return int(round(float(x) * 60))


DAY_WORDS = {"วันหยุด": "rest", "หยุด": "rest", "วันทำงาน": "work", "ทำงาน": "work"}
SLOT_ACTS = {"work": "work", "meal": "meal", "eat": "meal", "bed": "bed", "sleep": "bed", "leisure": "leisure",
             "home": "home", "duty": "duty"}         # what an unlock's slot may offer (the brain's schedule actions)


def _day_ok(save, aid, days, r, day) -> bool:
    if days in (None, "", "all") or days == ["all"]:
        return True
    from . import worldcal as WC
    want = [DAY_WORDS.get(str(x), x) for x in (days if isinstance(days, list) else [days])]
    have = {day_kind(save, r, day) if r and r.get("days") is not None else None, WC.date_of(save.db, day).get("dow_name")}
    return bool(set(map(str, want)) & {str(x) for x in have if x})


def lay_slot(save, aid, t_min: int, r: dict):
    """The unlock slot at this minute (the later unlock wins) → (act, fn, start, end, slot) · ("drop", …) when an unlock
    cancels the hour · None when no unlock speaks for it."""
    lay = (r or {}).get("lay")
    if not lay:
        return None
    day, m = divmod(int(t_min), 1440)
    got = None
    for uid, d, e, _rec in lay:
        for sl in e.get("slots") or []:
            a, b = hm(sl.get("from", 0)), hm(sl.get("to", 24))
            inside = a <= m < b if a < b else (m >= a or m < b)        # 22:00-02:00 runs past midnight
            if not inside or not _day_ok(save, aid, sl.get("days"), r, day if a < b or m >= a else day - 1):
                continue
            if sl.get("if"):
                from . import cond as C, vars as V
                if C.ev(V.Cx(save, t_min), sl["if"], aid, d.get("toward"), {}) is not True:
                    continue
            st = day * 1440 + a if a <= m else (day - 1) * 1440 + a
            en = st + ((b - a) % 1440 or 1440)
            act = "drop" if sl.get("drop") else ("duty" if sl.get("duty") else SLOT_ACTS.get(str(sl.get("act")), "duty"))
            got = (act, str(sl.get("at") or ""), st, en, dict(sl, uid=uid, toward=d.get("toward")))
    return got


def duty_at(save, aid, t_min: int, r: dict = None):
    """The duty an unlock gave for this minute → {"name", "text", "uid"} or None."""
    r = r if r is not None else load(save, aid, int(t_min) // 1440)
    g = lay_slot(save, aid, t_min, r)
    if not g or g[0] != "duty":
        return None
    du = g[4].get("duty") or {}
    from .persontext import render
    return {"name": render(du.get("name") or "หน้าที่", save.db, aid, g[4].get("toward")),
            "text": render(du.get("text") or "", save.db, aid, g[4].get("toward")), "uid": g[4]["uid"]}


def day_kind(save, r: dict, day: int) -> str:
    cal = calendar(save.db)
    for s in cal.get("special") or []:
        if int(s.get("day", -1)) == int(day) and s.get("kind") in r["days"]:
            return s["kind"]
    week = r["week"] or ["work"]
    return week[(int(day) + int(cal.get("week_start", 0))) % len(week)]


def slot_at(save, aid, t_min: int, r: dict = None):
    """(act, fn, start_min, end_min) of the slot at this minute, or None."""
    day, m = divmod(int(t_min), 1440)
    r = r if r is not None else load(save, aid, day)
    if not r:
        return None
    g = lay_slot(save, aid, t_min, r)                    # UNLK2 U2 · an unlock's hour first
    if g:
        return None if g[0] == "drop" else g[:4]
    for a, b, act, fn in r["days"].get(day_kind(save, r, day)) or []:
        if hm(a) <= m < hm(b):
            return act, fn, day * 1440 + hm(a), day * 1440 + hm(b)
    return None


# ── STABLE 3 (10-25) · the day is a sequence, not a clock ──────────────────────────────────────────────────
# เจ้านาย: "กิจวัตรที่มีอำนาจมากไปและเปลี่ยนแปลงระหว่างทางไม่ได้". slot_at is the clock; due() is where the person's day IS:
# a flexible slot they started runs its own length (the 19:00 leisure slot does not pull them from a dinner begun at
# 18:50) · one they could not start (with the PC, on an errand) comes late while it still means something · a fixed slot
# (actions.json flex.fixed: work · an unlock's duty · bed) is on time and cuts what slid onto it — bed is the anchor.
# What they started is in brain.json `rt` {"done": {slot start: minute begun}, "cur": the flexible slot running}.
def flex() -> dict:
    from .brain import table as BT
    return BT().get("flex") or {"fixed": ["work", "duty", "bed"], "late_max_x": 1}


def day_slots(save, r: dict, day: int) -> list:
    """[(start_min, end_min, act, fn)] the day's own schedule in absolute minutes, in order (an unlock's hours are not
    in it — they are the author's, always on time)."""
    out = [(day * 1440 + hm(a), day * 1440 + hm(b), act, fn) for a, b, act, fn in (r["days"].get(day_kind(save, r, day)) or [])]
    return sorted(out)


def _next_fixed(save, r, t: int):
    fixed = set(flex()["fixed"])
    for d in (t // 1440, t // 1440 + 1):
        for a, _b, act, _fn in day_slots(save, r, d):
            if a > t and act in fixed:
                return a
    return None


def due(save, aid, t_min: int, r: dict = None, rt: dict = None, values: dict = None):
    """(act, fn, start, end, how) · how '' = the clock's slot · 'running' = a flexible slot they began goes on for its
    length · 'late' = a slot they missed, offered now. None = no schedule here. `values` (the body meters): a late slot
    whose reason is gone (a meal when full · actions only_if_meter) is skipped."""
    t = int(t_min)
    day = t // 1440
    r = r if r is not None else load(save, aid, day)
    if not r:
        return None
    clock = slot_at(save, aid, t, r)
    fx = flex()
    fixed = set(fx["fixed"])
    if lay_slot(save, aid, t, r) is not None or (clock and clock[0] in fixed):
        return clock + ("",) if clock else None
    rt = rt or {}
    done = {int(k) for k in (rt.get("done") or {})}
    nf = _next_fixed(save, r, t)
    cur = rt.get("cur") or {}
    if cur and cur.get("act") not in fixed and int(cur["at"]) <= t < int(cur["at"]) + int(cur["len"]) \
            and not (clock and clock[2] == int(cur["key"])):
        end = int(cur["at"]) + int(cur["len"])
        end = min(end, nf) if nf is not None else end
        if t < end:
            return cur["act"], cur.get("fn"), int(cur["key"]), end, "running"
    slots = day_slots(save, r, day)
    started_later = lambda a: any(k > a for k in done)
    from .brain import actions as BA
    late = None
    for a, b, act, fn in slots:
        if b > t:
            break
        if act in fixed:
            late = None                                  # a fixed slot came between: what was missed before it is over
            continue
        if late or a in done or started_later(a) or t >= b + int((b - a) * fx.get("late_max_x", 1)):
            continue
        gone = any(_meter(values, v) is not None and _meter(values, v) >= hi
                   for v, hi in ((BA().get(act) or {}).get("only_if_meter") or {}).items())
        if not gone:
            late = (a, b, act, fn)
    if late:
        a, b, act, fn = late
        end = t + (b - a)
        end = min(end, nf) if nf is not None else end
        if t < end:
            return act, fn, a, end, "late"
    return clock + ("",) if clock else None


def _meter(values, vid):
    from .values import num
    x = (values or {}).get(vid)
    return None if x is None or isinstance(x, bool) else num(x)


def due_of(save, aid, t_min: int):
    """due() with the person's own brain file — what the card and the conditions show as their schedule now."""
    from . import brain as B
    return due(save, aid, t_min, None, B.state(save.db, aid).get("rt"))


_REACH = {}


def nearest(save, aid, frm, need_can=(), *, tag=None, only=None):
    """The closest place `aid` can WALK to from `frm` (itself counts, 0 min) whose can ⊇ need_can — or that carries `tag`.
    WHY: the fallbacks below used to scan the whole world alphabetically (fine in a one-town world; in a 350-place galaxy a
    spaceship crew walked to the first bar by name, on another planet). Beyond table()['errand_max_min'] it is not an errand
    → None (the person stays put). Ties broken by place id so a replay picks the same place."""
    from . import atlas
    from .brain import table
    if frm not in save.places:
        return None
    key = (str(save.db), frm, aid, atlas._routes_stamp(save.db), len(save.places))
    d = _REACH.get(key)
    if d is None:
        if len(_REACH) > 512:
            _REACH.clear()
        d = _REACH[key] = dict(atlas.reach(save, frm, who=aid, method="walk", gates=False), **{frm: 0})
    cap = table().get("errand_max_min")
    need = set(need_can or ())
    best = None
    for p in sorted(d):
        m = d[p]
        if p not in save.places or (cap is not None and m > cap) or (only is not None and p not in only):
            continue
        pl = save.places[p]
        if (tag and tag in (pl.get("tags") or [])) or (not tag and need <= set(pl.get("can") or [])):
            if best is None or m < best[0]:
                best = (m, p)
    return best[1] if best else None


def settle(save, aid, place):
    """HOMES 12-29 · where a person met at `place` lives: the nearest bed, else the town around the place (a school or a palace on a map with no
    bed drawn: a girl met there had no home, never ate, never slept, and was dying after a two-week skip). None in the wild: nobody lives there."""
    h = nearest(save, aid, place, {"sleep"})
    if h:
        return h
    from . import atlas, population as POP, shadow as SH
    kinds, towns = SH.layers(save), set(POP.settlements(save))
    up = [p for p in atlas.chain(save, place) if p in save.places
          and (p in towns or kinds.get(save.places[p].get("layer_name")) == "settlement")]
    return up[-1] if up else None                        # the outermost: a world may label its buildings lived-in too


def place_for(save, aid, fn: str, r: dict = None):
    """Where `fn` takes them — and, while they stay somewhere else (away.lodge), there instead of anywhere in their own home."""
    p = _place_for(save, aid, fn, r)
    if str(fn or "").startswith("with:") or fn == "work":
        return p
    from . import away as AW
    lod = AW.lodge(save, aid)
    return lod if lod and (p is None or fn in ("sleep", "home") or AW.at_home(save, aid, p)) else p


def _place_for(save, aid, fn: str, r: dict = None):
    """A place function → a real place id (or None when the world has no such place):
    the person's own map first · work → a place tagged with the job's workplace · sleep/home → their home ·
    eat → somewhere that serves food (where they work first) · leisure → somewhere to talk."""
    r = r if r is not None else load(save, aid)
    own = (r or {}).get("places") or {}
    if fn in save.places:                                # UNLK2 U2 · an unlock's slot may name the place itself …
        return fn
    if str(fn or "").startswith("with:"):                # … or a person: wherever they are now (ไปหา PC)
        p = save.where(fn[5:])
        return p if p in save.places else None
    if own.get(fn) in save.places:
        return own[fn]
    card = save.actors.get(aid) or {}
    job = (r or {}).get("job") or {}
    here = save.where(aid)                              # where they stand now: every fallback is measured from here
    if here not in save.places:
        here = card.get("home") if card.get("home") in save.places else None
    if fn == "work":
        tag = J.part(job, "workplace")
        hit = nearest(save, aid, here, tag=tag) if tag and here else None
        return hit or (card.get("home") if job else None)
    if fn in ("sleep", "home"):
        alt = own.get("home" if fn == "sleep" else "sleep")
        return alt if alt in save.places else (card.get("home") if card.get("home") in save.places else None)
    if fn == "eat":
        work = place_for(save, aid, "work", r)
        for p in [work, own.get("home"), card.get("home")]:
            if p in save.places and "eat" in (save.places[p].get("can") or []):
                return p
        # somewhere public that serves food (eats + talks: an inn, a canteen) before someone else's kitchen — the first
        # dry run sent the apple boy to eat at the smith's house because 'forge' sorts before 'inn'
        # HOMES 12-29 · no food place on this part of the map: the household feeds its own, when it is within an errand's walk
        return (nearest(save, aid, here, {"eat", "talk"}) or nearest(save, aid, here, {"eat"})
                or nearest(save, aid, here, only={own.get("home"), own.get("sleep"), card.get("home")} - {None})) if here else None
    if fn == "leisure":
        if "talk" in (save.places.get(card.get("home")) or {}).get("can", []):
            return card.get("home")
        return nearest(save, aid, here, {"talk"}) if here else None
    return None


def drift_day(seed: str, aid: str, day: int, p: dict) -> bool:
    """6 · off the schedule 1-2 times a week × personality (open ↑ more · conscientious ↓ less) — a seeded die per
    person per day, so an undo or a replay finds the same days."""
    from .brain import table as BT
    d = BT()["drift"]
    rate = Fraction(str(d["per_week"])) / 7
    rate *= max(Fraction(0), 1 + Fraction(str(d["open"])) * (p["axes"]["open"] - 50) / 50
                + Fraction(str(d["consc"])) * (p["axes"]["consc"] - 50) / 50)
    u = Fraction(int.from_bytes(hashlib.sha256(f"{seed}|drift|{aid}|{int(day)}".encode("utf-8")).digest()[:8], "big"), 2 ** 64)
    return u < rate
