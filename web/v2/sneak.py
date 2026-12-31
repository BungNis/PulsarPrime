"""v2 · 10-18 SNEAK (docs/plans/แผนลักหลับ (SNEAK).md) — an NPC may come to the PC while the PC sleeps.

    data/npc/sneak.json      the words (the Wingman's field) · the derived score · the flexible gates · cap · who can reach
    data/npc/wake_say.json   the player's words that wake the PC (no such word = still asleep — เจ้านาย ② ค)
    Actors/<id>/intim.json   "sneak": the author's word (Wingman /ใกล้ชิด · an unlock may set it)
    Turn/sneak.json          the asked-and-waiting prompt ({turn, npc, pct, stage}) · and the sleeps already rolled

One roll per sleep (a night · a nap · a faint), never again inside it · the seed is the turn's, so an undo replays the same
roll. Skip = nothing happened (no value moves, the sleep is not rolled again). Mature campaigns and adults only (intim.adult
— the same wall as every sexual label).
WANT W4/W5 (10-25 · ข้างบ้าน: the landlord rolled 8% on the PC — a man he never looks at — and could never reach the wife
asleep beside him) · the target is whoever they want who sleeps where they can get to (want.py), the PC or an NPC; the
chance is figured TOWARD that target (sneak.json "@to") × how much they want them (want.score / min_want, at most 1).
"""
import json
import random
import re
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc"
_T, _W = None, None
PENDING = ("Turn", "sneak.json")
AUTO_LINE = "(หลับอยู่)"            # the machine's player line of the watch turn (no wake word — the PC stays asleep)


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads((DATA / "sneak.json").read_text(encoding="utf-8"))
    return _T


def words() -> list:
    return list(table()["words"])


# ── the chance ─────────────────────────────────────────────────────────────────────────────────
def author_word(save, npc: str):
    from . import intim as IN
    w = IN.body(save.db, npc).get("sneak")
    return w if w in table()["words"] else None


def chance(save, npc: str, now_min: int, target: str = PC) -> dict:
    """{pct, base, from: author|derived, word, gates: [names], why: [short words]} — what the 📊 tab and [ENGINE] show.
    UNLK3 · an unlock that is on: the % × its speed, inside its floor/cap (like lewd.pct). WANT · toward `target` (default
    the PC), × want_x: 0 when they are not drawn to them at all."""
    c = _chance(save, npc, now_min, target)
    wx = want_x(save, npc, target, now_min)
    if c.get("from") == "author":                        # the author's own word stands whole — only "not drawn to them" stops it
        wx = Fraction(1) if wx > 0 else Fraction(0)
    if wx < 1:
        c = dict(c, pct=int(round(Fraction(c["pct"]) * wx)), why=list(c.get("why") or []) + (
            ["ไม่สนใจคนนี้"] if wx == 0 else [f"อยากได้คนนี้ ×{float(wx):.2g}"]))
    from . import unlock as UL
    m = UL.mods(save.db, npc, None, "sneak.pct")
    if m["up"] == 1 and m["floor"] is None and m["cap"] is None:
        return c
    pct = UL.held(m, Fraction(c["pct"]) * m["up"])
    pct = max(Fraction(0), min(Fraction(str(table()["cap"])), Fraction(pct)))
    return dict(c, pct=int(round(pct)), why=list(c.get("why") or []) + [f"ปลดล็อก ×{float(m['up']):g}" if m["up"] != 1 else "ปลดล็อกคุมพื้น/เพดาน"])


def want_x(save, npc, target, now_min) -> Fraction:
    """WANT · how much the chance counts toward this target: want.score / min_want, at most 1 (0 = not drawn to them)."""
    from . import want as WT
    sc = WT.score(save, npc, target, now_min)
    return min(Fraction(1), Fraction(sc, max(1, int(WT.table()["score"]["min_want"]))))


def _targets(save, npc: str, pool, now_min: int) -> list:
    """SNEAK W10 (11-13) · who they would actually go to: only the one(s) they want PAST min_want (want.json's own rule
    for the sneak). A base attraction alone — the same sex guessed at ×0.2 = 2 points — is not a reason to single a person
    out; an author's sneak word is a chance, not a target. The PC stays the old case (any interest at all): the player's
    scene is theirs to handle. Live หาทำ (copy) T213: yuji's 34% rolled onto his twin brother kuroe on 2 points, and the
    off-page trace read as an act."""
    from . import want as WT
    m = int(WT.table()["score"]["min_want"])
    return [x for x, sc in WT.wanted(save, npc, pool, now_min) if x == PC or int(sc) >= m]


def _chance(save, npc: str, now_min: int, target: str = PC) -> dict:
    from . import vars as V, cond as C, intim as IN
    t = table()
    cx = V.Cx(save, now_min)
    word = author_word(save, npc)
    why, gates = [], []
    if word is not None:
        base, src = Fraction(t["words"][word]), "author"
        why.append(f"ตั้งไว้: {word}")
        if word in t.get("fixed") or []:
            return {"pct": int(base), "base": int(base), "from": src, "word": word, "gates": [], "why": why}
    else:
        src, base = "derived", Fraction(0)
        for row in t["weights"]:
            v = V.as_num(V.read(cx, row["v"], npc, target if row.get("toward") == "@to" else row.get("toward")))
            if v is not None:
                base += v * Fraction(str(row["w"]))
        for row in t["adds"]:
            if C.ev(cx, row["when"], npc, target):
                base += Fraction(str(row["add"]))
                why.append(row["name"])
        base += Fraction(str((t.get("pent_add") or {}).get(IN.body(save.db, npc).get("pent") or "", 0)))
        base = max(Fraction(0), min(Fraction(str(t["derived_max"])), base))
        why.insert(0, "คิดจากตัวละคร")
        nx = nature_x(save, npc, target, now_min)            # TRUEHEART 12-27 ง1 · who they are first; the want only says when
        base *= nx
        why.append(f"นิสัย ×{float(nx):.2g}")
    pct = base
    for g in t["gates"]:
        if C.ev(cx, g["when"], npc, target):
            pct *= Fraction(str(g["x"]))
            gates.append(g["name"])
    pct = max(Fraction(0), min(Fraction(str(t["cap"] if src == "author" else t["derived_cap"])), pct))
    return {"pct": int(round(pct)), "base": int(round(base)), "from": src, "word": word, "gates": gates, "why": why + gates}


def nature_x(save, npc, target, now_min) -> Fraction:
    """0 = a person who would never do this to a sleeper (a harm line · kind and conscientious) … up to nature.max for one who takes."""
    from . import restraint as RS
    t, ps = table()["nature"], RS._persona(save, npc, target, now_min)
    if "harm" in ps["lines"]:
        return Fraction(0)
    good = Fraction(ps["axes"]["agree"] + ps["axes"]["consc"]) / 2
    return max(Fraction(0), min(Fraction(str(t["max"])), (int(t["never_from"]) - good) / int(t["span"])))


def beloved(save, npc, target, now_min) -> bool:
    """They are lovers who share a bed: not a sneak at all — a lover wakes the other, or asks."""
    from . import restraint as RS, intim as IN
    day = int(now_min) // 1440
    return (IN.close_heart(save.db, npc, target) or RS.partner_of(save, npc, day) == target) and RS.willing(save, target, npc, now_min)


def can_reach(save, npc: str, now_min: int, target: str = PC) -> bool:
    from . import atlas as ATLAS
    here = save.here() if target == PC else save.where(target)
    at = save.where(npc)
    if not here or not at:
        return False
    ways = table()["reach"]
    if "here" in ways and at == here:
        return True
    if "home" in ways and (save.actors.get(npc) or {}).get("home") == here:
        return True
    return "step" in ways and ATLAS.can_step(save, at, here, who=npc, t_min=now_min)


def asleep(save, x) -> bool:
    from . import store, brain as B
    return B.is_asleep((store.load(save.db, "actor", x) or {}).get("values"))


def sleepers(save, now_min: int, pc_asleep: bool = True) -> list:
    """Who sleeps right now where the PC sleeps — the PC (when asleep) and every adult NPC asleep in the same room or house
    (the wife beside him · the sister down the hall)."""
    from . import intim as IN, lewd as LW
    here = save.here()
    out = [PC] if pc_asleep else []
    for x in save.npcs():
        if IN.adult(save, x, now_min) and asleep(save, x) and save.where(x) and (
                save.where(x) == here or LW.same_home(save, LW.building_of(save, save.where(x)), LW.building_of(save, here))):
            out.append(x)
    return out


def candidates(save, now_min: int, targets=None) -> list:
    """[(npc, chance)] who could come tonight — the fixed walls first: mature · adults · alive · awake (or wanting it past
    wakes_for) · can reach the target's bed · a chance above 0. Highest first. WANT W5 · each chance carries its `target`:
    the one they want most among `targets` (default: the PC alone — the old call)."""
    from . import intim as IN, lifecycle as LC, store, brain as B, want as WT
    targets = [PC] if targets is None else list(targets)
    if not IN.mature(save) or not targets:
        return []
    out = []
    for a in save.npcs():
        if a in targets or LC.is_dead(save.db, a) or not IN.adult(save, a, now_min):
            continue
        best = None
        tgt = _targets(save, a, targets, now_min)
        if not tgt and PC in targets:                        # the old case: the PC is still considered at base interest
            tgt = [PC]                                       # (the chance is graded by want_x; an NPC target is not)
        for x in tgt:
            if not IN.adult(save, x, now_min) or not can_reach(save, a, now_min, x):
                continue
            c = dict(chance(save, a, now_min, x), target=x)
            if c.get("from") != "author" and beloved(save, a, x, now_min):
                continue
            if best is None or c["pct"] > best["pct"]:
                best = c
        if best is None or best["pct"] <= 0:
            continue
        st = store.load(save.db, "actor", a) or {}
        if B.is_asleep(st.get("values")) and best["pct"] < int(table()["wakes_for"]):
            continue
        out.append((a, best))
    return sorted(out, key=lambda x: -x[1]["pct"])


def roll(save, now_min: int, turn: int, targets=None) -> dict:
    """One roll for this sleep → {npc, target, pct, chance} or {} · each candidate rolls its own chance (the seed is the
    turn's, an undo replays the same night); several hit → the highest chance."""
    for a, c in candidates(save, now_min, targets):
        r = random.Random(f"{save.seed()}:{turn}:sneak:{a}").random() * 100
        if r < c["pct"]:
            return {"npc": a, "target": c.get("target", PC), "pct": c["pct"], "chance": c}
    return {}


def bedside_line(tc) -> str:
    """The night after: the one beside the PC, for the turn that follows (once)."""
    d = read(Path(tc.save.db) / "Turn" / "bedside.json", {}) or {}
    if not d or int(d.get("turn") or -9) != int(getattr(tc, "turn", 0) or 0) - 1 or tc.save.where(d.get("who")) != tc.save.here():
        return ""
    return (f"[BESIDE] {d['who']} ({tc.save.name(d['who'])}), the PC's own partner, lies awake beside them and wants them close: if the player's line has not already moved on to "
            "the morning, they wake the PC gently or ask, in their own way, and wait — the answer is the player's, and a no is simply a no. Nothing is done to the PC asleep.")


def bedside(save, now_min: int, turn: int) -> str:
    """TRUEHEART 12-27 ง1 · the lover who lies beside the sleeping PC and wants them tonight ('' = nobody): they wake the PC, never use the sleep."""
    from . import intim as IN
    if not IN.mature(save) or not asleep(save, PC):
        return ""
    for a in sorted(save.npcs()):
        if save.where(a) != save.here() or not IN.adult(save, a, now_min) or not IN.close_heart(save.db, a, PC) or not beloved(save, a, PC, now_min):
            continue
        b = IN.body(save.db, a)
        pct = min(Fraction(str(table()["bedside"]["max"])), Fraction(int(IN.pair(save.db, a, PC)["desire"])) * Fraction(str(table()["bedside"]["desire_x"]))
                  + IN.pent_floor(b, now_min) * Fraction(str(table()["bedside"]["pent_x"])))
        if random.Random(f"{save.seed()}:{turn}:bedside:{a}").random() * 100 < pct:
            return a
    return ""


# ── the prompt that waits ─────────────────────────────────────────────────────────────────────
def pending(db) -> dict:
    d = read(Path(db).joinpath(*PENDING), {}) or {}
    return d if d.get("stage") else {}


def set_pending(db, d: dict):
    old = read(Path(db).joinpath(*PENDING), {}) or {}
    write(Path(db).joinpath(*PENDING), {"rolled": old.get("rolled") or [], **({"watching": True} if old.get("watching") else {}), **d})


def clear_pending(db):
    old = read(Path(db).joinpath(*PENDING), {}) or {}
    write(Path(db).joinpath(*PENDING), {"rolled": old.get("rolled") or [], **({"watching": True} if old.get("watching") else {})})


def mark_rolled(db, sleep_id: int):
    """This sleep has had its roll (hit or not) — never rolled again (a skip says 'nothing happened' for the night)."""
    p = Path(db).joinpath(*PENDING)
    d = read(p, {}) or {}
    d["rolled"] = sorted(set(int(x) for x in (d.get("rolled") or [])) | {int(sleep_id)})[-50:]
    write(p, d)


def rolled(db, sleep_id: int) -> bool:
    return int(sleep_id) in set(int(x) for x in ((read(Path(db).joinpath(*PENDING), {}) or {}).get("rolled") or []))


def set_watching(db, on: bool, npc: str = None, turn: int = None):
    """SN5 · the player chose to watch: from here the PC stays asleep until their own line wakes them. Only this sleep —
    an ordinary night ("เช้าแล้ว ไปอาบน้ำ" with no wake word) is not held asleep (the body walk wakes it as before).
    SNEAKOUT · the hold keeps who came ({npc, since}) so it can end when they leave (an older save's `true` still reads)."""
    p = Path(db).joinpath(*PENDING)
    d = read(p, {}) or {}
    if on:
        d["watching"] = {"npc": npc, "since": turn} if npc else True
    else:
        d.pop("watching", None)
    write(p, d)


def watching(db) -> bool:
    return bool((read(Path(db).joinpath(*PENDING), {}) or {}).get("watching"))


def watch_npc(db):
    """Who came into this held sleep — None on an older save's bare `true`."""
    w = (read(Path(db).joinpath(*PENDING), {}) or {}).get("watching")
    return w.get("npc") if isinstance(w, dict) else None


def held(db):
    """SNEAKOUT SO3 · the screen's note over the input: {pc, npc} while the hold is on and the PC sleeps · None otherwise."""
    from . import store, brain as B
    from .scene import Save
    if not watching(db) or not B.is_asleep((store.load(db, "actor", PC) or {}).get("values")):
        return None
    save, npc = Save(db), watch_npc(db)
    return {"pc": save.name(PC), "npc": save.name(npc) if npc else ""}


# ── 10-19 SNEAKOUT · the ways out of the hold, the morning landing, /เล่นต่อ ─────────────────────────
def release_why(skip_min: int, woke: bool, wake_word: bool, npc, present_after) -> str:
    """Why the hold on this sleep ends this turn ('' = it holds): the player's wake word · a time skip (the PC wakes) ·
    the body woke on its own · the one who came is no longer here (the PC sleeps on as on any night). An older save
    without the npc: nobody but the PC left here."""
    if wake_word:
        return "wake_word"
    if int(skip_min or 0) > 0:
        return "skip"
    if woke:
        return "body"
    here = [a for a in (present_after or []) if a != PC]
    if (npc and npc not in here) or (not npc and not here):
        return "left"
    return ""


def morning_minutes(skip, text: str, now_min: int):
    """ข้อ ง · the PC asleep: a next-day line with no hour of its own (วันต่อมา · ผ่านไปอีกวัน = one day, no landing) or a
    morning word → the minutes to the next wake_at (07:00 by the table) instead of a full day. None = the usual clock."""
    t = table()
    one_day = bool(skip and skip[2] and not skip[1] and isinstance(skip[0], dict)
                   and set(skip[0]) == {"days"} and float(skip[0]["days"]) == 1)
    said = str(text or "").lower()
    if not one_day and not any(w.lower() in said for w in t.get("morning_words") or []):
        return None
    if skip and skip[2] and not one_day:                 # a counted span of its own ("สามวันต่อมา…ตอนเช้า") keeps the old rule
        return None
    at = int(t.get("wake_at", 420))
    day = int(now_min) % 1440
    return (at - day) % 1440 or 1440


def is_carry_on(text: str) -> bool:
    """SO4 · the whole line is /เล่นต่อ (or one of its words, with or without the slash) — the player adds nothing."""
    t = str(text or "").strip().lower().lstrip("/").strip().rstrip(".!…").strip()
    return t in [w.lower() for w in table().get("carry_on") or []]


# ── awake or asleep (SN5) ─────────────────────────────────────────────────────────────────────
def _wake_table() -> dict:
    global _W
    if _W is None:
        _W = json.loads((DATA / "wake_say.json").read_text(encoding="utf-8"))
    return _W


QUOTED = re.compile(r'"[^"]*"|“[^”]*”|「[^」]*」|『[^』]*』|\'[^\']*\'')


def says_sleep(text: str, names=()) -> bool:
    """The player's line puts the PC to sleep (live: the Auditor narrated it but sent no sleep label) — a sleep word,
    once every 'sleep_not' phrase is out, and no wake word in the same line.
    10-20 (live หาทำ T18: "คุโรเอะหันไปตอบน้องชายว่า ให้ยูกิไปนอนก่อนได้เลย" put the PC to sleep): only a sleep that is
    the PC's — never one inside quotes (someone's words), never one right after an NPC's name (`names`, within 25
    letters) or after a form in wake_say.json `sleep_other` (ให้… / บอก… / เขา / เธอ … = someone else goes to bed)."""
    W = _wake_table()
    t = QUOTED.sub(" ", str(text or "").lower())
    for n in W["sleep_not"]:
        t = re.sub(n.lower(), " ", t)
    others = [str(n).lower() for n in names or () if n and len(str(n)) >= 2]
    for w in W["sleep"]:
        for m in re.finditer(w.lower(), t):
            before = t[max(0, m.start() - 25):m.start()]
            if any(re.search(x, before[-12:], re.I) for x in W.get("sleep_self") or []):   # re.I, never .lower(): \S → \s
                return not says_wake(text)                  # ฉัน… / ตัวเอง… right before it: the PC's own
            if any(n in before for n in others):
                continue
            if any(re.search(o, before.rstrip(), re.I) for o in W.get("sleep_other") or []):
                continue
            return not says_wake(text)
    return False


def says_no_sleep(text: str) -> bool:
    """The player's line says the PC did NOT sleep (the same `sleep_not` phrases `says_sleep` already strips) —
    SLEEPSKIP 11-08: a long skip then keeps the night awake instead of putting the PC to bed. No new switch: the
    words are the ones the sleep detector already owns ("ไม่นอน" · "นอนไม่หลับ" · "ไม่ได้นอน" …)."""
    W = _wake_table()
    t = QUOTED.sub(" ", str(text or "").lower())
    return any(re.search(w.lower(), t) for w in W["sleep_not"])


def says_wake(text: str, director: bool = False) -> bool:
    """The player's line wakes the PC — a wake word, once every 'not' phrase is taken out (ไม่ตื่น is not ตื่น).
    SNEAKOUT · director=True (the held sleep: the line directs the scene, it may tell the NPC standing up or pushing the
    door) → only the plain waking words count (wake_director) and 'afraid they wake' is not a waking."""
    W = _wake_table()
    t = str(text or "").lower()
    for n in W["not"] + (W.get("not_director") or [] if director else []):
        t = re.sub(n.lower(), " ", t)
    return any(re.search(w.lower(), t) for w in (W.get("wake_director") or W["wake"] if director else W["wake"]))


# ── WANT W5 · a sneak on an NPC (docs/plans/แผนความสนใจและเป้าหมายทางเพศ (WANT).md) ─────────────────────────────
# เจ้านาย 10-25: "ลักหลับเป้า NPC ข้าง PC ที่หลับ = เด้งถาม ดู(ตัดไป)/ข้าม · PC ไม่อยู่ในฉาก = ขึ้นป้ายเตือน ให้ผู้เล่นสลับมุมมองไปดู"
# Turn/sneak_npc.json {"open": [{id, npc, target, at, until, turn, how: pc_asleep|off, watched, done, told}], "rolled": [keys]}
NPC_FILE = ("Turn", "sneak_npc.json")


def _npc_fp(db):
    return Path(db).joinpath(*NPC_FILE)


def npc_state(db) -> dict:
    d = read(_npc_fp(db), {}) or {}
    return {"open": list(d.get("open") or []), "rolled": list(d.get("rolled") or []), "tell": list(d.get("tell") or [])}


def _npc_save(db, st):
    st["rolled"] = st["rolled"][-200:]
    write(_npc_fp(db), st)


def npc_open(save, npc, target, at: int, turn: int, how: str) -> dict:
    """A sneak on an NPC begins: it takes npc_scene_min (the player may switch the view to it until then)."""
    st = npc_state(save.db)
    e = {"id": f"sn{int(turn)}_{len(st['open']) + 1}", "npc": npc, "target": target, "at": int(at),
         "until": int(at) + int((table().get("npc") or {}).get("scene_min", 30)), "turn": int(turn), "how": how,
         "watched": False, "done": False, "told": False}
    st["open"].append(e)
    _npc_save(save.db, st)
    return e


def npc_mark(db, eid, **kv):
    st = npc_state(db)
    for e in st["open"]:
        if e["id"] == eid:
            e.update(kv)
    _npc_save(db, st)


def npc_for(db, npc):
    """The sneak `npc` is in the middle of (not done) — the cutaway turn writes it."""
    return next((e for e in npc_state(db)["open"] if e["npc"] == npc and not e["done"]), None)


def apply_npc(save, e: dict, now_min: int, seed: str, turn: int, record=None) -> dict:
    """The player did not watch (skip · the time ran out): it happened off the page — the act by the tables, consent
    asleep (RESTRAIN.act_offpage: trace · secret · the doer's cost · the law), then the target may wake (they know who,
    the harm) and the PC sleeping in the same room may wake (told next turn)."""
    from . import restraint as RS, knows as KN, rel as REL
    a, x = e["npc"], e["target"]
    t = table().get("npc") or {}
    from . import intim as _IN
    if _IN.weak_stay(save, a, save.where(x), now_min):   # FACEHAB H2 12-12 · weak legs at the moment they would walk over: it does not happen
        npc_mark(save.db, e["id"], done=True, woke=False, pc_woke=False)
        if record:
            record({"tag": "v2_tremor_hold", "turn": turn, "who": a, "path": "sneak_npc"})
        return {"why": "tremor_hold", "held": True}
    if save.where(a) != save.where(x) and save.where(x):
        save.set_where(a, save.where(x))
    out = RS.act_offpage(save, a, x, "asleep", now_min, seed, turn, record=record, tag="v2_sneak_npc")
    rnd = lambda k: random.Random(f"{seed}:{turn}:sneak_npc:{e['id']}:{k}").random() * 100
    woke = out.get("why") == "done" and rnd("target") < int(t.get("target_wake_pct", 25))
    if woke:
        f = KN.add_fact(save.db, "sneak_npc", [a, x], f"{save.name(a)}ลักหลับ{save.name(x)}", "big", now_min, turn)
        KN.learn(save.db, x, f["id"], "saw", now_min)
        REL.apply(save.db, x, a, "harm", int(now_min) // 1440, turn, why="ถูกลักหลับ")
    pc_woke = out.get("why") == "done" and save.where(x) == save.here() and asleep(save, PC) \
        and rnd("pc") < int(t.get("pc_wake_pct", 15))
    npc_mark(save.db, e["id"], done=True, woke=bool(woke), pc_woke=bool(pc_woke))
    if pc_woke:
        st = npc_state(save.db)
        st["tell"].append({"id": e["id"], "npc": a, "target": x, "turn": int(turn)})
        _npc_save(save.db, st)
    if record:
        record({"tag": "v2_sneak_npc_done", "turn": turn, "who": a, "to": x, "act": out.get("act"), "why": out.get("why"),
                "target_woke": bool(woke), "pc_woke": bool(pc_woke)})
    return dict(out, target_woke=bool(woke), pc_woke=bool(pc_woke))


def npc_due(save, now_min: int, seed: str, turn: int, record=None) -> list:
    """① of each turn: every sneak on an NPC whose time is up and that nobody watched happens off the page now."""
    out = []
    for e in npc_state(save.db)["open"]:
        if not e["done"] and not e["watched"] and int(e["until"]) <= int(now_min):
            out.append((e, apply_npc(save, e, int(e["until"]), seed, turn, record)))
    return out


def npc_tell(db) -> list:
    """The PC woke in the night and saw it (apply_npc pc_woke) — the next turn's must-hold beat, once."""
    st = npc_state(db)
    got, st["tell"] = st["tell"], []
    if got:
        _npc_save(db, st)
    return got


def offpage(save, a, x_min: int, seed: str, turn: int, asleep_of, pc_near, record=None):
    """The off-screen walk's mark x_min for an awake `a`: someone they want sleeps where they can get to, away from the PC
    → one roll per (a, target, day) → a sneak on them opens (the screen gets a warning the player can switch the view to).
    → the entry or None."""
    from . import intim as IN, want as WT, lifecycle as LC
    if not IN.mature(save) or not IN.adult(save, a, x_min) or asleep_of(a) or IN.solo_on(save.db, a, x_min):
        return None
    if IN.legs_weak(save, a, x_min):                 # FACEHAB H2 12-12 · weak legs: they do not set off to sneak on anyone (picker skips them)
        return None
    pool = [y for y in WT.reach_pool(save, a, x_min) if y != PC and asleep_of(y) and not pc_near(y) and not LC.is_dead(save.db, y)]
    if not pool or npc_for(save.db, a):
        return None
    st = npc_state(save.db)
    for x in _targets(save, a, pool, x_min):
        key = f"{a}>{x}@{int(x_min) // 1440}"
        if key in st["rolled"] or not can_reach(save, a, x_min, x):
            continue
        st["rolled"].append(key)
        _npc_save(save.db, st)
        c = chance(save, a, x_min, x)
        if c["pct"] > 0 and random.Random(f"{seed}:{turn}:sneak_off:{key}").random() * 100 < c["pct"]:
            e = npc_open(save, a, x, x_min, turn, "off")
            if record:
                record({"tag": "v2_sneak_npc_open", "turn": turn, "who": a, "to": x, "pct": c["pct"], "how": "off", "at": int(x_min)})
            return e
        return None
    return None
