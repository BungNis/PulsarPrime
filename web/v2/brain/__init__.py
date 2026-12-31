"""v2 phase 5 · 5D.4 — an NPC's brain (แผน NPC มาตรฐาน 5 · plan v2 เฟส 5 5D.4).

    ① state → ② menu from six sources (brain/sources/*: need · schedule · plan · social · danger · idle — one plugin
    each) → ③ score = class weight × urgency × personality × relationship × race, after the lines they never cross
    → clear win: the machine picks · close (gap < close_gap AND a different source or target) / high stakes / a new
    goal: the AI picks from the menu → ⑤ the machine acts (labels through the same registry) and keeps the reason.
    A pick is HELD for ≥ hold_min game minutes, unless a class 1-2 matter comes up (no flip-flopping at every tick).

    data/npc/actions.json      the action catalog, class weights, thresholds, drift, goals
    Actors/<id>/brain.json     {"doing": {key, act, target, cls, since, until, by}, "seen_turn"} — rewinds with the turn

In the scene there is NO extra call: the menu rides in the Beat Plan call ([MIND] in layer C) and the Auditor
echoes `pick` on the cast line. Off the scene (5E) a close call waits in the day's queue.
"""
import importlib
import json
import pkgutil
from fractions import Fraction
from pathlib import Path

from ..scene import read, write, PC
from ..values import num

DATA = Path(__file__).resolve().parents[1] / "data" / "npc" / "actions.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


_ACTS = [None, None]          # (the table it was built from, the dict) — rebuilt when the table is reloaded
_SRCS = None


def actions() -> dict:
    t = table()
    if _ACTS[0] is not t:
        _ACTS[:] = [t, {a["id"]: a for a in t["actions"]}]
    return _ACTS[1]


def menu_sources() -> dict:
    global _SRCS
    if _SRCS is not None:                                      # 5.10 · scanned once (it was a folder scan per decision)
        return _SRCS
    pkg = importlib.import_module(__name__ + ".sources")       # importing the subpackage sets brain.sources = it, so the
                                                               # function cannot share that name
    out = {}
    for m in pkgutil.iter_modules(pkg.__path__):
        mod = importlib.import_module(f"{pkg.__name__}.{m.name}")
        out[mod.SRC] = mod
    _SRCS = out
    return out


class Mind:
    """What one person's menu is built from — read once per decision (cheap: the turn already walked them)."""

    def __init__(self, save, aid, now_min: int, *, seed: str = "", turn: int = 0, values=None, player_input: str = "",
                 present=None, tier: str = None, asleep_ids=(), talking=(), memo: dict = None):
        from .. import persona as P, routine as R, tiers as TI
        self.save, self.aid, self.now = save, aid, int(now_min)
        self.day = self.now // 1440
        self.seed, self.turn = seed, int(turn)
        self.card = save.actors.get(aid) or {}
        from ..bodies import race_of
        self.race = race_of(self.card, save.db)
        self.values = dict(values or {})
        self.player_input = player_input or ""
        self.here = save.where(aid)
        self.present = [a for a in (present if present is not None else ([PC] if save.here() == self.here else []) + save.present(self.here))
                        if a != aid]
        self.persona = P.load(save.db, aid, self.race)
        self.routine = R.load(save, aid, self.day)
        self.tier = tier or TI.tier_of(save, aid)
        self.asleep_ids = set(asleep_ids or ())
        self.talking = set(talking or ())               # who spoke to the PC on the last turn (social.addressed)
        self._pm = {}
        self.memo = memo if memo is not None else {}   # shared by every Mind of one scene / one off-screen walk (5.10)

    # 5.10 · each relationship file is read once per scene / off-screen walk (the memo all its Minds share — nothing
    # writes a feeling between their decisions); the 50-NPC town read 16k rel files in 20 turns
    def rel_now(self, b):
        from .. import rel as REL
        k = ("rel", self.aid, b, self.day)            # in the shared memo: a crowd of 16 reads each pair once
        if k not in self.memo:
            self.memo[k] = REL.now(self.save.db, self.aid, b, self.day)
        return self.memo[k]

    def rel_raw(self, b):
        from .. import rel as REL
        k = ("raw", self.aid, b)
        if k not in self.memo:
            self.memo[k] = REL.load(self.save.db, self.aid, b)
        return self.memo[k]

    def pmult(self, tags):
        from .. import persona as P
        k = tuple(tags or ())
        if k not in self._pm:
            self._pm[k] = P.mult(self.persona, k)
        return self._pm[k]

    @property
    def asleep(self) -> bool:
        return is_asleep(self.values)

    def v(self, vid):
        x = self.values.get(vid)
        return None if x is None or isinstance(x, bool) else num(x)

    def place(self, fn):
        from .. import routine as R
        if fn == "near":                                       # wandering goes somewhere public, never into a stranger's
            pub = set(table().get("public_can") or [])          # house (dry run: liz 'wandered' into the guards' barracks)
            near = [p for p in self.save.near(self.here) if pub & set((self.save.places.get(p) or {}).get("can") or [])]
            if not near:
                return None
            import hashlib
            u = int.from_bytes(hashlib.sha256(f"{self.seed}|wander|{self.aid}|{self.day}".encode()).digest()[:4], "big")
            return near[u % len(near)]
        return R.place_for(self.save, self.aid, fn, self.routine) if fn else None


SLEEP_ACTS = ("bed", "sleep", "sleep_on")


def is_asleep(values) -> bool:
    """The race's sleep flag, named in the data (rule H1: no value id of a race in the code)."""
    return (values or {}).get(table()["asleep"]["flag"]) is True


def option(act_id: str, *, urg=1, target=None, cls=None, why: str = "", **extra) -> dict:
    a = actions()[act_id]
    o = {"key": act_id + (f":{target}" if target else ""), "act": act_id, "th": a["th"], "src": a["src"],
         "cls": int(cls or a["cls"]), "urg": num(urg), "tags": list(a.get("tags") or []), "stakes": list(a.get("stakes") or []),
         "target": target, "fn": a.get("fn"), "need": a.get("need"), "why": why}
    o.update(extra)
    return o


def rel_mult(m: Mind, o: dict) -> Fraction:
    a = actions().get(o["act"]) or {}
    w = a.get("rel")
    if not w or not o.get("target"):
        return Fraction(1)
    from .. import rel as REL
    rec = m.rel_now(o["target"]) if o["target"] in m.save.actors or o["target"] == PC else None
    ax = rec["axes"] if rec else {k: Fraction(REL.table()["first_meet"].get(k, 0)) for k in REL.AXES}
    x = num(w.get("base", 0)) + sum(num(k) * ax[axis] for axis, k in w.items() if axis in REL.AXES)
    return max(Fraction(0), x)


def race_mult(m: Mind, o: dict) -> Fraction:
    from ..bodies import rules
    tpl = rules().registry.races.get(m.race) or {}
    out = Fraction(1)
    for tag in o["tags"]:
        x = ((tpl.get("brain") or {}).get("tags") or {}).get(tag)
        if x is not None:
            out *= num(x)
    return out


def score(m: Mind, o: dict) -> Fraction:
    w = num(table()["classes"][str(o["cls"])]["w"])
    return w * o["urg"] * m.pmult(o["tags"]) * o.get("relm", Fraction(1)) * race_mult(m, o) * act_mult(m, o)


def act_mult(m: Mind, o: dict) -> Fraction:
    """MKUL MK3f · brain.act.<act>: a mark / an unlock that is on scales how much they want this act ("ขอบ่อยขึ้น · รุกเอง ·
    ทำทุกครั้งที่ทำได้") — the speed of that value, read live (1 when nothing touches it)."""
    from .. import unlock as UL
    return UL.mods(m.save.db, m.aid, None, f"brain.act.{o['act']}")["up"]


def can_do(save, aid, place: str, act: str, r: dict = None) -> bool:
    """Can this body act happen at this place? The place's `can` tags (need_can), or the person's own schedule says it
    is where they do it (the street kid sleeps under his stall — the market has no 'sleep' tag)."""
    rule = (table().get("need_can") or {}).get(act)
    if not rule or rule.get("anywhere"):
        return bool(rule)
    if set(rule["can"]) & set((save.places.get(place) or {}).get("can") or []):
        return True
    from .. import routine as R
    r = r if r is not None else R.load(save, aid)
    # HOMES 12-29 · …or it is where the engine itself sends them for it: "home" with no 'sleep' tag was slept in by nobody (a cadet at his
    # school, a merchant over his shop: awake for years)
    fn = rule.get("fn")
    return bool(fn) and (((r or {}).get("places") or {}).get(fn) == place or R.place_for(save, aid, fn, r or {}) == place)


def menu(m: Mind, only=None) -> list:
    """All options, lines applied, scored, best first (ties: class, then key — never dict order).
    Asleep: only class 1-2 matters reach them, and 'sleep on' (they wake by themselves when rested — the rule row)."""
    from .. import persona as P
    out = []
    raw = [o for src, mod in sorted(menu_sources().items()) if only is None or src in only for o in mod.options(m)]
    if m.asleep:
        sl = m.v(table()["asleep"]["sleep_meter"])
        rested = sl is not None and sl < table()["asleep"]["wake_below"] \
            and not m.now < int(_state(m).get("bed_until") or 0)   # 10-20 LEAVE · sent to bed: no schedule alarm till morning
        raw = [o for o in raw if o["cls"] <= int(table()["hold_breaks_at_class"])
               or (rested and o["src"] == "schedule" and o["act"] not in SLEEP_ACTS)] + \
              [option("sleep_on", urg=Fraction(str(table()["asleep"]["keep_urg"])))]
    elif m.now < int(_state(m).get("bed_until") or 0):
        # 10-20 LEAVE · sent to bed and awake again before morning (the body woke, not rested enough to stay): back to their
        # own bed — only a class 1-2 matter takes them anywhere else
        raw = [o for o in raw if o["cls"] <= int(table()["hold_breaks_at_class"])] + \
              [option("bed", urg=Fraction(1), why="ถูกส่งเข้านอน — ยังไม่เช้า")]
    elif intent_now(_state(m), m.now):
        # STABLE 2 (10-24) · what they said they go off to do (the plan's cast `next`) stands over the clock's slot until it
        # is done — only a class 1-2 matter comes first, and in the scene the PC turning to them (attend:pc) stays on the
        # menu so the Auditor may let them be talked out of it (next = stay). ชนบท T20-T21: "น้าจะไปนอน" → the 19:00
        # leisure slot sent her to the living room.
        it = intent_now(_state(m), m.now)
        raw = [o for o in raw if o["cls"] <= int(table()["hold_breaks_at_class"]) or o["key"] == f"attend:{PC}"
               or o["act"] in ("advance", "plan_step")] + \
              [option(it["act"], urg=Fraction(1), src="intent", why=f"ตั้งใจไว้: {it.get('why') or actions()[it['act']]['th']}",
                      **({"go": it["go"]} if it.get("go") else {}))]
    for o in raw:
        o["relm"] = rel_mult(m, o)
        minr = (actions().get(o["act"]) or {}).get("min_rel")
        if minr is not None and o["relm"] < num(minr):
            continue
        crossed = P.crosses(m.persona, o["tags"])
        if crossed:
            if o["cls"] > 1:
                continue                                   # a line never crossed — the option is not on the menu
            o["stakes"] = sorted(set(o["stakes"]) | {"crosses_line"})   # only to stay alive, and only by the AI
        o["score"] = score(m, o)
        if "go" not in o:                                  # where the pick takes them (None = they stay here)
            o["go"] = m.place(o["fn"]) if o.get("fn") else None
        if o["go"] == m.here:
            o["go"] = None
        if o["score"] > 0:
            out.append(o)
    out.sort(key=lambda o: (-o["score"], o["cls"], o["key"]))
    sp = next((o for o in out if o.get("key") == "plan_step:sp"), None)
    if sp and out[0] is not sp and out[0]["cls"] > int(table()["hold_breaks_at_class"]):
        # PLANSHORT P7 · their own short plan stands over the routine and a stated intent (a class 1-2 matter still first)
        out.remove(sp)
        out.insert(0, sp)
    adv = next((o for o in out if o["act"] == "advance"), None)
    if adv and out[0] is not adv and out[0]["cls"] > int(table()["hold_breaks_at_class"]):
        out.remove(adv)                                    # RESTRAIN · self-control gave way: over the day, a plain intent and
        out.insert(0, adv)                                 # anything else of class 3+ (a class 1-2 matter still comes first)
    seen_keys = set()                                          # two sources offering the same act (a drift-day wander
    return [o for o in out if not (o["key"] in seen_keys or seen_keys.add(o["key"]))]   # and idle's): the best stays


# ── decide ──────────────────────────────────────────────────────────────────────────────────────
def _fp(db, aid):
    return Path(db) / "Actors" / aid / "brain.json"


def state(db, aid) -> dict:
    return read(_fp(db, aid), {}) or {}


def close(a: dict, b: dict) -> bool:
    """5.3.1 'สูสี' — less than close_gap apart AND a different source or a different target ('eat at A or B' is not)."""
    if b is None or a["score"] <= 0:
        return False
    gap = (a["score"] - b["score"]) / a["score"]
    return gap < Fraction(str(table()["close_gap"])) and (a["src"] != b["src"] or a.get("target") != b.get("target"))


def life_event(m: Mind) -> str:
    """5.3.1 'สร้างเป้าหมายใหม่' — a big life event since the brain last looked: a catalog event toward them, or a
    feeling that crossed its line. '' = none. The machine finds it in the relationship files, never in words."""
    from .. import rel as REL
    g = table()["goals"]["big_events"]
    seen = int(_state(m).get("seen_turn", -1))
    for b in REL.others(m.save.db, m.aid):
        rec = m.rel_raw(b)
        last = (rec or {}).get("last") or {}
        # >= : the turn's own ④ stamps seen_turn BEFORE that turn's feelings move (rel_effects runs after brain_picks),
        # so an event of turn T is shown at T+1 and is old from T+2 on (the first test caught a betrayal never shown)
        if last.get("ev") in g["rel_events"] and int(last.get("turn", -1)) >= seen and not last.get("seen"):
            return f"{last['ev']}:{b}"
        for axis, lo in (g.get("rel_cross") or {}).items():
            if rec and rec["axes"][axis] >= lo and int(last.get("turn", -1)) >= seen:
                return f"{axis}_high:{b}"
    return ""


def decide(m: Mind, *, in_scene: bool = True, only=None) -> dict:
    """→ {"aid", "mode": machine|ai|held, "reason", "options": [top menu_size], "pick": key|None, "life": str}
    mode ai: in the scene the Auditor picks (no extra call) · off the scene it is queued (5E) with the top as a stand-in.
    Extras never go to the AI (11: ประกอบ = ไม่เรียก)."""
    t = table()
    ms = menu(m, only)
    top = ms[: int(t["menu_size"])]
    out = {"aid": m.aid, "options": top, "pick": None, "mode": "machine", "reason": "", "life": life_event(m)}
    if not top:
        out["reason"] = "empty"
        return out
    st = _state(m)
    it = next((o for o in ms if o["src"] == "intent"), None)
    brk = top[0]["act"] == "advance"                                   # RESTRAIN · self-control gave way: over an intent / a hold
    if it and top[0]["cls"] > int(t["hold_breaks_at_class"]) and not brk:   # STABLE 2 · what they said they would do
        eng = next((o for o in ms if o["key"] == f"attend:{PC}" and not o.get("bored")), None)
        if eng and m.tier != "extra":
            out.update(mode="ai", reason="intent pc_engaged", options=[it, eng])
        else:
            out.update(mode="machine", pick=it["key"], reason="intent", options=[it] + [o for o in top if o is not it][: int(t["menu_size"]) - 1])
        return out
    doing = st.get("doing") or {}
    held = next((o for o in ms if o["key"] == doing.get("key")), None)
    # W17 · the PC turns to them (attend:pc is on the menu): a routine slot is not the machine's call any more — real
    # play 10-10 (ไซไฟแฟนตาซี 2): the mother's work@the same ship scored 160 against her son's 107 for 14 turns, was
    # [decided] (and held) every turn, and the plan had her 'turn back to her own work' while he spoke to her
    engage = next((o for o in ms if o["key"] == f"attend:{PC}" and not o.get("bored")), None)   # BORED · an hour on with no name: the day's
    if held and engage and held["src"] == "schedule":
        held = None
    if held and m.now < int(doing.get("until", 0)) and top[0]["cls"] > int(t["hold_breaks_at_class"]) and not (brk and held is not top[0]):
        if held not in top:
            top = (top[:-1] + [held]) if len(top) >= int(t["menu_size"]) else top + [held]
            out["options"] = top
        out.update(mode="held", pick=held["key"], reason=f"held_until:{doing.get('until')}")
        return out
    a, b = top[0], (top[1] if len(top) > 1 else None)
    if a.get("force"):                                 # 10-20 AWAY · arousal past the force line: never the AI's call
        out.update(mode="machine", pick=a["key"], reason="force")
        return out
    why = []
    if close(a, b):
        why.append("close")
    if engage and a["src"] == "schedule":
        why.append("pc_engaged")                       # the scene decides, V1's way (lesson routine_lane: a weight, not an order)
        if engage not in top:
            top = top[:-1] + [engage] if len(top) >= int(t["menu_size"]) else top + [engage]
            out["options"] = top
    if a["stakes"]:
        why.append("stakes:" + ",".join(a["stakes"]))
    if out["life"]:
        why.append("life:" + out["life"])
    if why and m.tier != "extra":
        out.update(mode="ai", reason=" ".join(why), pick=None)
    else:
        out.update(mode="machine", pick=a["key"], reason=("extra_no_ai " + " ".join(why)).strip() if why else "clear")
    return out


INTENT_ACTS = {"sleep": "bed", "work": "work", "eat": "eat", "leisure": "leisure", "home": "home", "errand": "idle"}
INTENT_MIN = {"default": 120, "max": 720, "nap": 90, "bed_soon": 180}   # bed_soon · "to bed" this close to bed_hours = the night


def intent_now(st: dict, now_min: int) -> dict:
    """STABLE 2 · the intent in a brain file while it runs ({act, go, until, why, since, turn}) · {} when none / over."""
    it = (st or {}).get("intent") or {}
    return it if it.get("act") in actions() and int(it.get("until") or 0) > int(now_min) else {}


def set_intent(db, aid, nxt: dict, now_min: int, turn: int) -> dict:
    """STABLE 2 · the plan's cast `next` → the brain file. stay = they changed their mind (clears it and a bed hold) ·
    sleep = the LEAVE bed hold till morning at night (a nap by day) · the rest: an intent for `min` (default 2 h)."""
    from .. import leave as LV
    st = state(db, aid)
    kind = nxt.get("act")
    now = int(now_min)
    if kind == "stay":
        st.pop("intent", None)
        st.pop("bed_until", None)
        save_state(db, aid, st)
        return {"act": "stay"}
    act = INTENT_ACTS[kind]
    n = int(nxt.get("min") or 0)
    if kind == "sleep":
        # to bed in the evening = for the night: ชนบท T20 "น้าจะไปนอน" came at 18:58, two minutes before bed_hours —
        # read as a 90-minute nap it gave her back to the 20:00 slot
        night = LV.night(now) or LV.night(now + INTENT_MIN["bed_soon"])
        until = (LV.morning(now) if LV.night(now) else LV.morning(now + INTENT_MIN["bed_soon"])) if night \
            else now + (n or INTENT_MIN["nap"])
        if night:
            st["bed_until"] = until
    else:
        until = now + min(n or INTENT_MIN["default"], INTENT_MIN["max"])
    it = {"act": act, "until": until, "since": now, "turn": int(turn), "why": str(nxt.get("why") or "")[:60]}
    if nxt.get("at"):
        it["go"] = nxt["at"]
    st["intent"] = it
    save_state(db, aid, st)
    return it


def in_bed(db, aid, now_min: int) -> bool:
    """10-20 · asleep, or sent to bed and the morning not come yet (LEAVE bed_until) — off [ELIGIBLE], no enter."""
    from .. import store
    return is_asleep((store.load(db, "actor", aid) or {}).get("values")) or int(state(db, aid).get("bed_until") or 0) > int(now_min)


def held(o: dict, now_min: int, turn: int, by: str, prev: dict = None) -> dict:
    """The brain file after a pick (what commit writes). `prev` · a sent-to-bed hold (bed_until, LEAVE 10-20) still running
    is kept — a new pick never lifts it."""
    hold = int(table()["hold_min"])
    out = {"doing": {"key": o["key"], "act": o["act"], "target": o.get("target"), "cls": o["cls"],
                     "since": int(now_min), "until": int(now_min) + hold, "by": by},
           "seen_turn": int(turn)}
    if prev and int(prev.get("bed_until") or 0) > int(now_min):
        out["bed_until"] = int(prev["bed_until"])
    if prev and intent_now(prev, now_min):                       # STABLE 2 · a new pick keeps what they said they would do
        out["intent"] = dict(prev["intent"])
    if prev and int(prev.get("away_until") or 0) > int(now_min):   # 10-20 AWAY · out on an errand: a new pick keeps it
        out.update({k: prev[k] for k in ("away_until", "away_for", "away_to") if k in prev})
    if prev and int(prev.get("engaged_until") or 0) > int(now_min):  # ACTIONWINS · a scene with the PC outlives the pick
        out["engaged_until"] = int(prev["engaged_until"])
    if prev and prev.get("lodge"):                               # ZOMFIX 12-30 · staying somewhere else lasts until they go back
        out["lodge"] = prev["lodge"]
    if prev and prev.get("rt"):                                  # STABLE 3 · what of the day's schedule they started
        out["rt"] = prev["rt"]
    mark_slot(out, o, now_min)
    pd = (prev or {}).get("doing") or {}
    if pd.get("key") == o["key"]:                       # 10-20 BORED · the same thing on and on: since when (social.options)
        out["doing"]["from"] = int(pd.get("from", pd.get("since", now_min)))
    return out


def mark_slot(st: dict, o: dict, now_min: int) -> bool:
    """STABLE 3 · a schedule pick → brain `rt`: the slot is started (done, by its start minute) and, a flexible one, runs
    from now for its length (routine.due 'running'). A fixed slot ends whatever flexible one was running. A slot already
    started is not re-anchored (the hour marks pick it again and again). → True when `st` changed."""
    sl = o.get("slot")
    if not sl:
        return False
    from .. import routine as R
    now = int(now_min)
    rt = dict(st.get("rt") or {})
    done = {str(k): v for k, v in (rt.get("done") or {}).items() if int(k) >= now - 1440}   # yesterday's and older go
    key = str(int(sl["key"]))
    if key in done and len(done) == len(rt.get("done") or {}):
        return False
    if key not in done:
        done[key] = now
        if sl["act"] in R.flex()["fixed"]:
            rt.pop("cur", None)
        else:
            rt["cur"] = {"key": int(sl["key"]), "act": sl["act"], "fn": sl.get("fn"), "at": now, "len": int(sl["len"])}
    rt["done"] = done
    st["rt"] = rt
    return True


def commit(db, aid, o: dict, now_min: int, turn: int, by: str):
    """⑤ · the pick is held from now (class 1-2 matters still break it — decide() checks)."""
    save_state(db, aid, held(o, now_min, turn, by, state(db, aid)))


def save_state(db, aid, st: dict):
    write(_fp(db, aid), st)


def _state(m: Mind) -> dict:
    """An off-screen walk keeps the brain file in memory (m.st) and writes it once at the end (5.10: one write an
    hour per person was most of a long skip's time); everywhere else it is the file."""
    st = getattr(m, "st", None)
    return st if st is not None else state(m.save.db, m.aid)


def seen(db, aid, turn: int):
    st = state(db, aid)
    if int(st.get("seen_turn", -1)) != int(turn):
        write(_fp(db, aid), dict(st, seen_turn=int(turn)))


def explain(m: Mind) -> str:
    """'why does Marta go to the market' — every option with its factors (risk 5.13: a strange pick is read here)."""
    from .. import persona as P
    lines = []
    for o in menu(m):
        lines.append(f"{o['key']:<22} {float(o['score']):8.2f} = cls{o['cls']}({table()['classes'][str(o['cls'])]['w']}) × urg {float(o['urg']):.2f}"
                     f" × นิสัย {float(P.mult(m.persona, o['tags'])):.2f} × rel {float(o['relm']):.2f} × race {float(race_mult(m, o)):.2f}"
                     + (f"  [{o['why']}]" if o.get("why") else "") + (f"  stakes={o['stakes']}" if o["stakes"] else ""))
    return "\n".join(lines)
