"""v2 · 10-19 LEWD (docs/plans/แผนการกระทำลามกแบบสุ่ม (LEWD).md) — an NPC does lewd things on their own when they think
nobody sees: the machine rolls, picks the act, the place, the one it is about, leaves a trace or takes a thing for real;
the PC walking in on it is a scene. เจ้านาย 10-19: "เรายังไม่มีการกระทำลามกแบบสุ่มเลย" → arousal ≥ 70 = 100 · many acts
and the Wingman adds a world's own · behind the back or caught · "thinks nobody sees", not "alone in the house".

    data/npc/lewd.json            the chance (urge rows · words · derived · gates) · the acts · privacy · notice · tokens
    World/lewd_acts.json          the world's own acts {"acts": {id: row}, "off": {id: true}} (Wingman /ลามก in the world room)
    Actors/<id>/lewd.json         the author's per person: word · bold · fav {act: ×} · never {act: true}  (Wingman /ลามก)
    Actors/<id>/lewd_state.json   play's: {t (last hour rolled), seeking {since, why}, log [...], traces [...], taken [...],
                                  bed} — under Actors/, so an undo (checkpoint) and a reset-play (Start/) carry it

One roll per hour mark (the off-screen walk's grid · the in-scene check at ①) · the seed is the turn's, an undo replays it.
A hit = SEEKING until a release act (เจ้านาย ข้อ 2 "หาทางจนกว่าจะปลดปล่อย"): every hour the act that can be done where they
are, or the brain's `lust` source takes them somewhere private (brain/sources/lust.py). Nothing else is pushed (เจ้านาย
09:47 "ไม่ต้องดันค่าอะไรเลย") — the meter moves through intim.arouse like any other stir; an act row may carry its own.
Mature campaigns, adults only (intim.adult — every one in it). The PC's body is the SNEAK system's — never touched here.
"""
import json
import re
import random
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc"
STEP = 60
_T = None
SLACK_MIN = 15                     # an act that just ended is still on the bed when the door opens


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads((DATA / "lewd.json").read_text(encoding="utf-8"))
    return _T


def words() -> list:
    return list(table()["words"])


# ── the files ─────────────────────────────────────────────────────────────────────────────────────
def _cfg_fp(db, a):
    return Path(db) / "Actors" / a / "lewd.json"


def _st_fp(db, a):
    return Path(db) / "Actors" / a / "lewd_state.json"


def world_fp(db):
    return Path(db) / "World" / "lewd_acts.json"


def cfg(db, a) -> dict:
    return read(_cfg_fp(db, a), {}) or {}


def set_cfg(db, a, key: str, v):
    d = cfg(db, a)
    if v is None or v == {} or v is False and key == "bold":
        d.pop(key, None)
    else:
        d[key] = v
    if any(k != "schema" for k in d):
        write(_cfg_fp(db, a), d)
    else:
        _cfg_fp(db, a).unlink(missing_ok=True)


def state(db, a) -> dict:
    return read(_st_fp(db, a), {}) or {}


def save_state(db, a, st: dict):
    write(_st_fp(db, a), st)


def acts(db) -> dict:
    """{id: row} — the table's acts, the world's added/overridden, the world's `off` taken out."""
    out = {r["id"]: dict(r) for r in table()["acts"]}
    w = read(world_fp(db), {}) or {}
    for k, r in (w.get("acts") or {}).items():
        if isinstance(r, dict):
            out[k] = dict(r, id=k, world=True)
    for k in (w.get("off") or {}):
        out.pop(k, None)
    return out


def table_act(aid: str):
    return next((r for r in table()["acts"] if r["id"] == aid), None)


def act_errors(r: dict) -> list:
    """What is wrong with one act row before it is saved (the Wingman's world skill)."""
    errs = []
    if not str(r.get("th") or "").strip():
        errs.append("th: what they do (words)")
    for w in r.get("where") or []:
        if w not in WHERE and not str(w).startswith("can:"):
            errs.append(f"where {w!r}: one of {', '.join(WHERE)} or can:<tag>")
    if not r.get("where"):
        errs.append("where: at least one")
    if r.get("target", "person") not in ("person", "none"):
        errs.append("target: person or none")
    if r.get("target_state", "any") not in TSTATES:
        errs.append(f"target_state: one of {', '.join(TSTATES)}")
    if r.get("ar", "spark") not in ("spark", "rise", "surge", "peak"):
        errs.append("ar: spark rise surge peak")
    if r.get("release") and r.get("ar") != "peak":
        errs.append("release needs ar peak")
    if not isinstance(r.get("mins", 10), int) or not 1 <= int(r.get("mins", 10)) <= 240:
        errs.append("mins: 1-240")
    tr = r.get("trace")
    if tr is not None and (not isinstance(tr, dict) or not str(tr.get("text") or "").strip()):
        errs.append("trace: {text, at, lasts_min, hidden?, words?}")
    if r.get("when") is not None:
        from . import cond as C
        errs += [f"when: {e}" for e in C.errors(r["when"])]
    return errs


WHERE = ("private", "own_bed", "target_bed", "home", "next_to_target", "with_target")
TSTATES = ("any", "away", "asleep", "washing", "present", "present_room")


# ── who, where ────────────────────────────────────────────────────────────────────────────────────
def _asleep_store(save, x) -> bool:
    from . import store, brain as B
    return B.is_asleep((store.load(save.db, "actor", x) or {}).get("values"))


def building_of(save, pid: str) -> str:
    """The topmost place up the tree that is someone's home (the house a room is in) — else the place's parent."""
    from . import atlas
    ch = atlas.chain(save, pid) if pid else []
    homes = {home_of(save, a, raw=True) for a in [PC] + list(save.npcs())} - {""}
    for q in ch:
        if q in homes:
            return q
    return ch[1] if len(ch) > 1 else (ch[0] if ch else "")


def home_of(save, a: str, raw: bool = False) -> str:
    """The card's home · the routine's home · (raw=False) the house they stand in when it is someone's home."""
    if a == PC:
        from .skipper import base_of
        return base_of(save) or ""
    from .unlock import latest
    e = latest(save.db, a, "home")                       # UNLK2 U3 · moved in by an unlock
    h = e["place"] if e else (save.actors.get(a) or {}).get("home") or ""
    if not h:
        from . import routine as R
        h = ((R.load(save, a) or {}).get("places") or {}).get("home") or ""
    if h or raw:
        return h
    here = save.where(a)
    return building_of(save, here) if here else ""


def same_home(save, h: str, hx: str) -> bool:
    """10-23 ชนบท (live): อาโออิ's home is the house `kuro_mi_house`, the PC's base is the room he was given in it
    (`kuro_mi_house_ground_room`) — an exact match said they did not live together, the household came out empty, every
    solo act (each one "thinking of" someone at hand) had no one to run with, and she sat at 99 for eight turns with no
    way to see to it. One home a room of the other's house (its parent or grandparent, a place one can sleep in) = the
    same home — never a town (no "sleep") and never further up the tree."""
    if not h or not hx:
        return False
    if h == hx:
        return True
    from . import atlas
    for inner, outer in ((hx, h), (h, hx)):
        if outer in atlas.chain(save, inner)[1:3] and "sleep" in _can(save, outer):
            return True
    return False


def household(save, a: str, now_min: int) -> list:
    """The adults who live where `a` lives (PC included) — the ones whose things and beds are at hand."""
    from . import intim as IN, lifecycle as LC
    h = home_of(save, a)
    if not h:
        return []
    out = []
    for x in [PC] + list(save.npcs()):
        if x == a or (x != PC and LC.is_dead(save.db, x)) or not IN.adult(save, x, now_min):
            continue
        if same_home(save, h, home_of(save, x)):
            out.append(x)
    return out


def beds(save, h: str) -> dict:
    """{person: their bed} in the house h — the routine's sleep place · where they were last seen asleep · else the
    house's sleeping rooms nobody holds, in order (the PC first). ⚠️ a guess for someone with neither: shown on 📊."""
    from . import atlas, routine as R
    rooms = sorted(q for q in save.places if h in atlas.chain(save, q) and "sleep" in ((save.places[q] or {}).get("can") or []))
    if len(rooms) > 1:                                   # 10-23 ชนบท · the house itself is no one's bed when it has bedrooms
        rooms = [q for q in rooms if q != h]
    people = [x for x in [PC] + list(save.npcs()) if same_home(save, h, home_of(save, x))]
    out = {}
    for x in people:
        b = state(save.db, x).get("bed") or (((R.load(save, x) or {}).get("places") or {}).get("sleep") if x != PC else None) \
            or home_of(save, x)                          # 10-23 · a home that is a bedroom of this house (the PC's given room)
        if b in rooms:                                   # a bed outside this house is not one here (ลิซ's routine: the forge)
            out[x] = b
    free = [q for q in rooms if q not in out.values()]
    for x in people:
        if x not in out and free:
            out[x] = free.pop(0)
    return out


def bed_of(save, x: str):
    h = home_of(save, x)
    return beds(save, h).get(x) if h else None


def _can(save, pid) -> set:
    return set((save.places.get(pid) or {}).get("can") or [])


def _parent(save, pid):
    return (save.places.get(pid) or {}).get("parent")


def others_awake(save, a: str, place: str, asleep_of=None) -> list:
    asleep_of = asleep_of or (lambda x: _asleep_store(save, x))
    here = [x for x in save.present(place) if x != a] + ([PC] if save.here() == place and a != PC else [])
    return [x for x in dict.fromkeys(here) if not asleep_of(x)]


def private(save, a: str, place: str, asleep_of=None) -> bool:
    """"คิดว่าไม่มีใครเห็น" (เจ้านาย ข้อ 4) — nobody else awake in this room (the sleeping see nothing)."""
    return not others_awake(save, a, place, asleep_of)


# ── the chance ────────────────────────────────────────────────────────────────────────────────────
def chance(save, a: str, now_min: int) -> dict:
    """{pct, base, from: urge|author|derived, word, urge, gates, why} — what the 📊 tab, [ENGINE] and the roll read.
    Unlock effects on lewd.pct (speed ×x · floor · cap) apply last."""
    from . import vars as V, cond as C, intim as IN
    t = table()
    cx = V.Cx(save, now_min)
    why, gates = [], []
    for row in t.get("urge") or []:
        when = row["when"]
        if row.get("restraint_x") and "gte" in when:     # RESTRAIN · the urge line moves with how well they hold back
            from . import restraint as RS
            if RS.applies(save, a, now_min):
                when = dict(when, gte=round(float(when["gte"]) + (RS.base(save, a) - 60) * float(row["restraint_x"])))
        if C.ev(cx, when, a, PC):
            pct = Fraction(str(row["pct"]))
            return _mods(save, a, {"pct": pct, "base": pct, "from": "urge", "word": None, "urge": True, "gates": [],
                                   "why": [row["name"]]})
    word = cfg(save.db, a).get("word")
    word = word if word in t["words"] else None
    if word is not None:
        base, src = Fraction(t["words"][word]), "author"
        why.append(f"ตั้งไว้: {word}")
        if word in t.get("fixed") or []:
            return _mods(save, a, {"pct": base, "base": base, "from": src, "word": word, "urge": False, "gates": [], "why": why})
    else:
        src, base = "derived", Fraction(0)
        for row in t["weights"]:
            v = V.as_num(V.read(cx, row["v"], a, row.get("toward")))
            if v is not None:
                base += v * Fraction(str(row["w"]))
        for row in t["adds"]:
            if C.ev(cx, row["when"], a, PC):
                base += Fraction(str(row["add"]))
                why.append(row["name"])
        if not any(C.ev(cx, row["when"], a, PC) for row in t["adds"]) and int(IN.body(save.db, a).get("corrupt") or 0) < int(t["calm"]["lean_corrupt"]):
            return _mods(save, a, {"pct": Fraction(0), "base": Fraction(0), "from": src, "word": None, "urge": False, "gates": [],
                                   "why": ["ไม่มีแนวนี้ในนิสัย"]})
        base += Fraction(str((t.get("pent_add") or {}).get(IN.body(save.db, a).get("pent") or "", 0)))
        base = max(Fraction(0), min(Fraction(str(t["derived_max"])), base))
        why.insert(0, "คิดจากตัวละคร")
    pct = base
    for g in t["gates"]:
        if C.ev(cx, g["when"], a, PC):
            pct *= Fraction(str(g["x"]))
            gates.append(g["name"])
    return _mods(save, a, {"pct": pct, "base": base, "from": src, "word": word, "urge": False, "gates": gates, "why": why + gates})


def _mods(save, a, c: dict) -> dict:
    from . import unlock as UL
    m = UL.mods(save.db, a, None, "lewd.pct")
    pct = c["pct"] * m["up"]
    if m["up"] != 1:
        c["why"] = c["why"] + [f"ปลดล็อก ×{float(m['up']):g}"]
    if m["floor"] is not None and pct < m["floor"]:
        pct = Fraction(m["floor"])
        c["why"] = c["why"] + [f"ปลดล็อก ไม่ต่ำกว่า {V_show(m['floor'])}"]
    if m["cap"] is not None and pct > m["cap"]:
        pct = Fraction(m["cap"])
        c["why"] = c["why"] + [f"ปลดล็อก ไม่เกิน {V_show(m['cap'])}"]
    pct = max(Fraction(0), min(Fraction(str(table()["cap"])), pct))
    return dict(c, pct=int(round(pct)), base=int(round(c["base"])))


def V_show(n) -> str:
    from . import vars as V
    return V.show(Fraction(n))


# ── the pick ──────────────────────────────────────────────────────────────────────────────────────
def _target_w(save, a, x) -> Fraction:
    """Who it is about: the author's own (lewd.json `to`) when set for x · else desire toward them, ×pc_x for the PC,
    ×same_sex_x for one of their own sex (no orientation on the card — the table's guess, the author's `to` wins)."""
    from . import intim as IN
    own = (cfg(save.db, a).get("to") or {})
    if x in own:
        return max(Fraction(0), Fraction(str(own[x])))
    t = table()["target"]
    d = Fraction(int(IN.pair(save.db, a, x).get("desire") or 0))
    w = Fraction(str(t["base"])) + d * Fraction(str(t["desire_w"]))
    from . import want as WT                             # WANT W1 · the card's attract (not drawn to them = 0) · not set = the
    w *= WT.attract_x(save, a, x)                        # table's guess (want.json guess_same_x, was lewd same_sex_x)
    return w * (Fraction(str(t["pc_x"])) if x == PC else 1)


def _pc_sex(save):
    return (read(Path(save.db) / "Actors" / PC / "identity.json", {}) or {}).get("sex")


def _like_x(bd: dict, likes) -> Fraction:
    out = Fraction(1)
    for k in likes or []:
        v = (bd.get("likes") or {}).get(k)
        out *= Fraction(2) if v == "ชอบมาก" else Fraction(3, 2) if v == "ชอบ" else 1
    return out


def _aff_x(save, a) -> Fraction:
    """BADGEFX · what a favourite act does to the private acts (daydream · solo: the mind on that act): ×1 … ×2,
    never a script — the machine still rolls, the taste only weighs the odds."""
    try:
        from . import shortplan as SP
        top = max(list(SP.liked_aff(save, a).values()) or [0])
        return Fraction(1) + Fraction(min(100, int(top)), 100)
    except Exception:
        return Fraction(1)


def _aff_w(save, a, r: dict) -> Fraction:
    """BADGEFX · the weight a private act (daydream · solo) gets from a taste — 1 for everything else."""
    return _aff_x(save, a) if (r.get("group") or "") == "ตัวเอง" else Fraction(1)


def holding(st: dict, to=None) -> list:
    return [x for x in st.get("taken") or [] if to is None or x.get("owner") == to]


def rooms_from(save, place: str) -> list:
    """Where an act can be done from here: the room itself · standing in a whole house (the routine's `home` puts an
    off-screen person on the building), any room of it — the act takes them into that room (found on the copy of
    'หาทำ': traces left on kuro_house itself, a place the PC never stands on)."""
    from . import atlas
    kids = [q for q in atlas.children(save, place) if q in save.places]
    return sorted(kids) if kids else [place]


def options(save, a: str, now_min: int, place: str = None, asleep_of=None, rooms=True) -> list:
    """Every (act, target, room) `a` could do from here, right now → [(w, act_row, target, room)] — the walls first: the
    act's own condition · never · bold · covert when someone awake is in that room · the target's state · the room.
    A just-done act weighs repeat_x (the same daydream three hours running read as a loop)."""
    from . import cond as C, vars as V, intim as IN
    asleep_of = asleep_of or (lambda x: _asleep_store(save, x))
    place = place or save.where(a)
    if not place:
        return []
    c = cfg(save.db, a)
    st = state(save.db, a)
    never, fav, bold = set(c.get("never") or {}), c.get("fav") or {}, bool(c.get("bold"))
    # RESTRAIN R4 (10-25) · the author's bold stays a yes; otherwise how well they hold back now decides: 🟢 only where
    # nobody awake sees · 🟡 a covert act in front of people · 🔴 any act in front of people (the bold acts too)
    from . import restraint as RS
    rst = (RS.state_of(save, a, now_min) or {}).get("st") or ((RS.state(save, a, now_min) or {}).get("st") if RS.applies(save, a, now_min) else None) or "hold"
    covert_ok = bold or rst in ("shaky", "break")
    bold_own = bold                                      # a RELEASE in front of people stays the author's bold alone: past
    bold = bold or rst == "break"                        # 90 and broken, with nobody willing here, they still go (AWAY)
    cx = V.Cx(save, now_min)
    bd = IN.body(save.db, a)
    hh = household(save, a, now_min)
    # WANT W4 (10-25 · ข้างบ้าน: the landlord's household was empty — no peeping at the wife, no daydream of her) · beyond
    # the household: the people they want whom they can get to (want.reach_pool) · the author's own `to` too. Acts bound to
    # a bed / a room / things in the house still need the place (_fits), so only what reaches them comes up
    from . import want as WT
    own_to = {k for k, v in (c.get("to") or {}).items() if Fraction(str(v)) > 0}
    hh = hh + [x for x in WT.reach_pool(save, a, now_min) if x not in hh
               and (x in own_to or WT.score(save, a, x, now_min) >= int(WT.table()["score"]["min_want"]))]
    my_bed = bed_of(save, a)
    recent = {e["act"] for e in (st.get("log") or [])[-3:]}
    rep = Fraction(str(table().get("repeat_x", 1)))
    out = []
    for room in (rooms_from(save, place) if rooms else [place]):
        alone = private(save, a, room, asleep_of)
        for aid, r in acts(save.db).items():
            if aid in never or (r.get("needs_bold") and not bold):
                continue
            if not alone and not (bold_own if r.get("release") else bold) and not (r.get("covert") and covert_ok):
                continue
            if r.get("when") and not C.ev(cx, r["when"], a, PC):
                continue
            targets = [x for x in hh if x in own_to or int(IN.pair(save.db, a, x).get("desire") or 0) >= int(table()["calm"]["interest"])] \
                if r.get("target", "person") == "person" else [None]     # TRUEHEART · about someone they already want, never whoever is near
            if not targets and _alone_ok(r):
                targets = [None]                         # 10-23 · nobody at hand: a solo act thinks of no one in particular
            for x in targets:
                if not _fits(save, a, r, x, room, my_bed, st, asleep_of, now_min):
                    continue
                w = Fraction(str(r.get("w", 1))) * Fraction(str(fav.get(aid, 1))) * _like_x(bd, r.get("likes"))
                w *= _aff_w(save, a, r)                 # BADGEFX · the mind on the act they like (private acts only)
                if x is not None:
                    w *= _target_w(save, a, x)
                if aid in recent:
                    w *= rep
                if w > 0:
                    out.append((w, r, x, room))
    return out


PEEK_HOW = {"listen_door": "ear", "stare_parts": "inside", "inhale_near": "inside", "peek_sleep": "inside", "smell_sleeper": "inside"}


def _npc_peek(save, a, r, x, now_min, turn):
    """WANT W6 · `a` peeps at an NPC `x` (a peeping act): the same roll as the PC's peeps (notice_pct, watcher = a) — x at
    their own hand → peek_resolve (stops short · pretends not to · unaware) · else unaware (a's secret) / noticed (x knows,
    insult) / shown (x likes being watched and holds back badly: a spark for x). Asleep targets never notice here (their
    waking is SNEAK's). → {result, pct} or None (not a peep)."""
    if r.get("group") != "แอบดู" or r.get("target_state") == "away":
        return None
    from . import knows as KN, rel as REL, intim as IN, restraint as RS
    if _asleep_store(save, x):
        return {"result": "unaware", "pct": 0}
    how = PEEK_HOW.get(r["id"], "crack")
    seed = save.seed()
    going = next((e for e in reversed(state(save.db, x).get("log") or []) if e.get("release") and IN.solo_on(save.db, x, now_min)), None)
    if going:
        got = peek_resolve(save, x, going, how, now_min, seed, turn, watcher=a)
        return {"result": got["result"], "pct": got["pct"]}
    pct, _why = notice_pct(save, x, {"id": f"np{turn}_{a}_{x}"}, how, now_min, watcher=a)
    roll = random.Random(f"{seed}:{turn}:npc_peek:{a}:{x}:{now_min}").random() * 100
    if roll >= pct:
        return {"result": "unaware", "pct": pct}
    b = IN.body(save.db, x)
    likes = (b.get("likes") or {}).get("gazed") in (IN.table()["triggers"].get("like_x") or {})
    s = RS.state(save, x, now_min, present=[a]) if RS.applies(save, x, now_min) else None
    f = KN.add_fact(save.db, "lewd_peeked", [a, x], f"{save.name(a)}แอบ{act_text(save, a, r['id'], x)}", "big", now_min, turn)
    KN.learn(save.db, x, f["id"], "saw", now_min)
    if likes and s and s.get("to") == a and s.get("st") in ("shaky", "break"):
        IN.arouse(save, x, "spark", now_min, cause="gazed")
        return {"result": "shown", "pct": pct}
    if peek_table().get("caught_rel"):
        REL.apply(save.db, x, a, peek_table()["caught_rel"], int(now_min) // 1440, turn, why="จับได้ว่าถูกแอบดู")
    return {"result": "noticed", "pct": pct}


def _grow_desire(save, a, x, now_min, st):
    """want.json grow · desire toward x +solo_desire, at most solo_desire_day_cap a day (lewd state `grew`)."""
    from . import intim as IN, want as WT
    g = WT.table()["grow"]
    day = int(now_min) // 1440
    rec = (st.setdefault("grew", {})).get(x) or [day, 0]
    if rec[0] != day:
        rec = [day, 0]
    if rec[1] >= int(g["solo_desire_day_cap"]):
        return
    p = IN.pair(save.db, a, x)
    IN.save_pair(save.db, a, x, dict(p, desire=min(100, int(p.get("desire") or 0) + int(g["solo_desire"]))))
    st["grew"][x] = [day, rec[1] + 1]


def _alone_ok(r) -> bool:
    """A solo act that needs nobody real — any state, not at/with/next to/stolen from someone (เจ้านาย 10-23: every NPC,
    man or woman, can see to it by hand, whoever lives with them)."""
    return r.get("group") == "ตัวเอง" and r.get("target_state", "any") == "any" and not r.get("needs_taken") \
        and not set(r.get("where") or []) & {"target_bed", "next_to_target", "with_target"}


def _washing(save, x, now_min=0) -> bool:
    """FB9 F5 · being in a room that CAN wash is not washing (ต้นแบบ 2 T31: a peek at a shower in a pressure chamber) — the
    body must also be due a wash (lewd.json washing_when · need.hygiene not clean). No such value on the body = not washing."""
    w = table().get("washing_when")
    if not w or x == PC:
        return True                                         # the PC in a washroom: the player's own scene says it
    from . import vars as V, cond as C
    try:
        return bool(C.ev(V.Cx(save, int(now_min or 0)), w, x, None))
    except Exception:
        return False


def _fits(save, a, r, x, place, my_bed, st, asleep_of, now_min=0) -> bool:
    if r.get("needs_taken") and not holding(st, x):
        return False
    xs = save.where(x) if x and x != PC else (save.here() if x == PC else None)
    ts = r.get("target_state", "any")
    if x is not None and ts != "any":
        if not xs:
            return False
        x_asleep = asleep_of(x)
        if ts == "away" and xs == place:
            return False
        if ts == "asleep" and not (xs == place and x_asleep):
            return False
        if ts == "washing" and not ("wash" in _can(save, xs) and not x_asleep and _washing(save, x, now_min)):
            return False
        if ts == "present" and not (xs == place and not x_asleep):
            return False
        if ts == "present_room" and (xs == place or x_asleep):
            return False
    ok = False
    for w in r.get("where") or []:
        if w == "private":
            ok = True
        elif w == "own_bed":
            ok = bool(my_bed) and place == my_bed
        elif w == "target_bed":
            ok = x is not None and place == bed_of(save, x)
        elif w == "home":
            from . import atlas
            ok = home_of(save, a) in atlas.chain(save, place)
        elif w == "next_to_target":
            ok = bool(xs) and xs != place and _parent(save, xs) is not None and _parent(save, xs) == _parent(save, place)
        elif w == "with_target":
            ok = bool(xs) and xs == place
        elif str(w).startswith("can:"):
            ok = w[4:] in _can(save, place)
        if ok:
            break
    return ok


def pick(save, a, now_min, seed, turn, place=None, asleep_of=None, seeking_urge=False, rooms=True, release_only=False):
    """One (act, target, room) for this hour — release acts weigh release_x while the urge is on (the hour they finally
    get there) · release_only (past the force line): only those, when there is one."""
    opts = options(save, a, now_min, place, asleep_of, rooms=rooms)
    if release_only and any(r.get("release") for _w, r, _x, _q in opts):
        opts = [o for o in opts if o[1].get("release")]
    if not opts:
        return None
    if seeking_urge:
        rx = Fraction(str(table().get("release_x", 2)))
        opts = [(w * (rx if r.get("release") else 1), r, x, q) for w, r, x, q in opts]
    opts.sort(key=lambda o: (o[1]["id"], o[2] or "", o[3]))
    tot = sum(o[0] for o in opts)
    u = Fraction(random.Random(f"{seed}:{turn}:lewd_pick:{a}:{now_min}").random()) * tot
    for w, r, x, q in opts:
        u -= w
        if u < 0:
            return r, x, q
    return opts[-1][1], opts[-1][2], opts[-1][3]


def can_release(save, a, now_min, place, asleep_of=None, rooms=True) -> bool:
    return any(r.get("release") for _w, r, _x, _q in options(save, a, now_min, place, asleep_of, rooms=rooms))


# ── one hour ──────────────────────────────────────────────────────────────────────────────────────
def marks_due(st: dict, now_min: int) -> list:
    t0 = st.get("t")
    t0 = int(t0) if t0 is not None else (int(now_min) // STEP) * STEP - STEP
    return list(range((t0 // STEP + 1) * STEP, int(now_min) + 1, STEP))


def can_lewd(save, a, now_min) -> bool:
    from . import intim as IN
    return a != PC and IN.mature(save) and IN.adult(save, a, now_min)


# ── 10-20 AWAY · past the force line ──────────────────────────────────────────────────────────────
def forced(save, a, now_min) -> bool:
    """lewd.json force.when (intim.ar ≥ 90) — they must go and see to it, whoever is talking to them (not while their own
    hand is still at it · CLIMAX C4)."""
    from . import vars as V, cond as C, intim as IN
    if IN.solo_on(save.db, a, now_min):
        return False
    if int(state(save.db, a).get("reforce_until") or 0) > int(now_min):
        return False                               # PEEK P2 · just caught at it: not sent out again straight away
    f = table().get("force")
    if not f or not can_lewd(save, a, now_min):
        return False
    from . import restraint as RS                    # TRUEHEART 12-27 · who they are says whether they can hold it, the moment says whether they may go
    line = dict(f["when"], gte=max(int(f["when"]["gte"]), int(f["when"]["gte"]) + round((RS.base(save, a) - 60) * float(f["restraint_x"]))))
    return C.ev(V.Cx(save, now_min), line, a, PC) and not situation_closed(save, a, now_min)


MOOD = ("Turn", "mood.json")


def set_mood(save, mode: str, now_min: int):
    """The tone of the turn just played — the next one asks it whether this is a moment anyone could slip away from."""
    write(Path(save.db).joinpath(*MOOD), {"mode": str(mode or "calm"), "at": int(now_min)})


def situation_closed(save, a, now_min: int) -> bool:
    """A fight, a flight, a tense talk, grief — in the PC's scene they hold it, whatever the body says."""
    if save.where(a) != save.here():
        return False
    m, f = read(Path(save.db).joinpath(*MOOD), {}) or {}, table()["force"]
    return m.get("mode") in f["closed_tones"] and 0 <= int(now_min) - int(m.get("at") or -10 ** 6) <= int(f["closed_min"])


def in_sex_scene(save, a, turn, present=()) -> bool:
    """เจ้านาย's one exception: a sex scene — they (or anyone in the room) were in an act this turn or the last, or the
    intimate scene with them is still going (cutaway.scene)."""
    from . import intim as IN, cutaway as CUT
    for x in dict.fromkeys([a] + [p for p in present or [] if p != PC] + ([PC] if PC in (present or []) else [])):
        bd = IN.body(save.db, x)
        if bd.get("act_turn") is not None and int(bd["act_turn"]) >= int(turn) - 1:
            return True
    sc = CUT.scene(save.db)
    return bool(sc.get("intimate")) and a in (sc.get("with") or [])


def release_now(save, a, now_min, seed, turn, record=None) -> dict:
    """Forced out to a private room (AWAY): the release act there, at once — not the next hour mark's roll. → entry | {}."""
    from . import intim as IN
    st = state(save.db, a)
    # live หาทำ T41: the exit went to kuro_house (the building, not a room) — no act fits a building, nothing happened and
    # she stayed at 99 → the rooms inside it, as the hour's roll does (rooms_from), and the act takes them into that room
    opts = [o for o in options(save, a, now_min, save.where(a), rooms=True) if o[1].get("release")]
    if opts:
        opts.sort(key=lambda o: (o[1]["id"], o[2] or "", o[3]))
        tot = sum(o[0] for o in opts)
        u = Fraction(random.Random(f"{seed}:{turn}:lewd_force:{a}:{now_min}").random()) * tot
        r, x, q = opts[-1][1], opts[-1][2], opts[-1][3]
        for w, rr, xx, qq in opts:
            u -= w
            if u < 0:
                r, x, q = rr, xx, qq
                break
    else:                                              # no private room fits any act: still done, alone, where they went
        r = next((y for k, y in sorted(acts(save.db).items()) if y.get("release") and y.get("target", "person") != "person"
                  and not y.get("needs_bold")), None) or next((y for _k, y in sorted(acts(save.db).items()) if y.get("release")), None)
        if r is None:
            return {}
        from . import want as WT                     # WANT W4 (live W2: past 90, no room fit, the hand thought of no one
        x = WT.top(save, a, WT.reach_pool(save, a, now_min), now_min) if r.get("target", "person") == "person" else None
        q = bed_of(save, a) if bed_of(save, a) in save.places else save.where(a)   # while he wanted liz 75)
    if q and q != save.where(a):
        if IN.weak_stay(save, a, q, now_min):                # FACEHAB H2 12-12 · weak legs: they cannot go off to it — nothing half-done
            if record:
                record({"tag": "v2_tremor_hold", "turn": turn, "who": a, "path": "lewd_release"})
            return {}
        save.set_where(a, q)
    st.setdefault("seeking", {"since": int(now_min), "why": "force"})
    entry = _do(save, a, r, x, now_min, st, turn, arm="turn")          # PEEK P1a · the label turn = the walk there
    save_state(save.db, a, st)
    if record:
        record({"tag": "v2_lewd", "turn": turn, "who": a, "to": x, "act": r["id"], "place": entry["place"], "at": int(now_min),
                "release": entry["release"], "covert": False, "in_scene": False, "forced": True})
    return entry


def _rested(st: dict, x_min: int) -> bool:
    """TRUEHEART 12-27 · calm.gap_min since the last one, at most calm.day_max a day (ยานขนส่ง: Went, four in four hours)."""
    c, log = table()["calm"], st.get("log") or []
    if log and int(x_min) - int(log[-1]["at"]) < int(c["gap_min"]):
        return False
    return sum(1 for e in log if int(e["at"]) // 1440 == int(x_min) // 1440) < int(c["day_max"])


def hour(save, a: str, x_min: int, seed: str, turn: int, *, asleep_of=None, record=None, in_scene=False) -> dict:
    """The hour mark x_min for `a` → the act done ({entry}) · {"seeking": True} (wants it, nothing to do here) · {}.
    Off-screen it is called at each mark of the walk; in the scene at ① for the marks since the last."""
    if not can_lewd(save, a, x_min):
        return {}
    from . import intim as IN
    if IN.solo_on(save.db, a, x_min):
        return {}                                  # CLIMAX C4 · still at it from the last mark: no new roll on top
    asleep_of = asleep_of or (lambda x: _asleep_store(save, x))
    st = state(save.db, a)
    if st.get("t") is not None and int(st["t"]) >= int(x_min):
        return {}
    st["t"] = int(x_min)
    _expire(st, x_min)
    if asleep_of(a):
        _learn_bed(save, a, st)
        save_state(save.db, a, st)
        return {}
    if not in_scene and in_sex_scene(save, a, turn):
        save_state(save.db, a, st)                 # FB9 F5 · in an intimate act this turn or the last: no roll on top of it
        return {}
    t = table()
    c = chance(save, a, x_min)
    sk = st.get("seeking")
    if sk and int(x_min) - int(sk.get("since") or x_min) > int(t["give_up_min"]):
        st.pop("seeking", None)
        sk = None
        if record:
            record({"tag": "v2_lewd_giveup", "turn": turn, "who": a})
    rested = in_scene or _rested(st, x_min)
    if not sk and not rested:
        save_state(save.db, a, st)
        return {}
    if not sk:
        r = random.Random(f"{seed}:{turn}:lewd:{a}:{x_min}").random() * 100
        if not (r < c["pct"] or c["urge"] and forced(save, a, x_min)):     # TRUEHEART · an urge is a chance too; past the line it is certain
            save_state(save.db, a, st)
            return {}
        sk = st["seeking"] = {"since": int(x_min), "why": "urge" if c["urge"] else "roll", "pct": c["pct"]}
    got = pick(save, a, x_min, seed, turn, asleep_of=asleep_of, seeking_urge=c["urge"], rooms=not in_scene,
               release_only=not in_scene and (not rested or forced(save, a, x_min)))   # 10-20 RELIEF · ≥ 90 off the scene: the act that ends it
    if not got or not (rested or got[0].get("release")):   # still looking for a way: only the act that ends it, not one small thing an hour
        save_state(save.db, a, st)
        return {"seeking": True}
    r, x, room = got
    if room != save.where(a):                      # off the scene, inside their house: the act takes them into that room
        if IN.weak_stay(save, a, room, x_min):             # FACEHAB H2 12-12 · weak legs: they cannot go off to it — no act, no half-move
            save_state(save.db, a, st)
            if record:
                record({"tag": "v2_tremor_hold", "turn": turn, "who": a, "path": "lewd_room"})
            return {"seeking": True}
        save.set_where(a, room)
    entry = _do(save, a, r, x, x_min, st, turn, in_scene=in_scene,
                arm="turn" if in_scene else int(IN.ctable().get("solo_arm_min", 5)))   # PEEK P1a/P1b
    save_state(save.db, a, st)
    if record:
        record({"tag": "v2_lewd", "turn": turn, "who": a, "to": x, "act": r["id"], "place": entry["place"],
                "at": x_min, "release": entry["release"], "covert": bool(r.get("covert")), "in_scene": in_scene})
    return entry


def scene_label(save, a, act: str, x, open_: bool, now_min: int, turn: int, record=None) -> dict:
    """FB9 F5 · in the PC's scene the Auditor says it (beat type `lewd`, in its existing call) — no dice: the act from the
    catalog when the id is one (its trace/take/release as ever), else the Auditor's own few words as a one-off act."""
    if not can_lewd(save, a, now_min):
        return {}
    st = state(save.db, a)
    r = acts(save.db).get(str(act or ""))
    if r is None:
        r = {"id": str(act or "")[:60], "th": str(act or "")[:60], "ar": "spark", "mins": 10, "free": True}
    entry = _do(save, a, r, x, now_min, st, turn, in_scene=True, arm="turn")
    entry["open"] = bool(open_)
    if not entry.get("release"):
        st["t"] = max(int(st.get("t") or 0), (int(now_min) // STEP) * STEP)   # the hour is spent: the walk does not roll it again
    save_state(save.db, a, st)
    if record:
        record({"tag": "v2_lewd", "turn": turn, "who": a, "to": x, "act": r["id"], "place": entry["place"], "at": int(now_min),
                "release": entry["release"], "covert": not open_, "open": bool(open_), "in_scene": True, "by": "auditor",
                **({"free": True} if r.get("free") else {})})
    return entry


def _do(save, a, r, x, x_min, st, turn, in_scene=False, arm=None) -> dict:
    from . import intim as IN
    place = save.where(a)
    tplace = (save.here() if x == PC else save.where(x)) if x else None
    cause = (r.get("likes") or [None])[0]
    # 10-23 (หาทำ T63 live: ยูจิ solo_bath, the meter had cooled to under warm by then → the climax gate meant for a
    # mislabelled Auditor `peak` said "not reached", release False, and he stayed at 60) · a release act chosen by the
    # machine is a hand that keeps going until it ends: own_hand skips the warm/chain gates (the refractory still holds)
    lv = r.get("ar", "spark")
    ar0 = int(IN.tick(IN.body(save.db, a), x_min)["ar"])
    IN.arouse(save, a, "surge" if lv == "peak" else lv, x_min, cause=cause)   # CLIMAX · the want; the finish is the hand's time
    if not in_scene and not r.get("release"):            # TRUEHEART · done and over: it does not follow them to the table
        b0 = IN.body(save.db, a)
        b0["ar"] = ar0
        IN.save_body(save.db, a, b0)
    mins = int(r.get("mins", 10))
    released = bool(r.get("release"))
    eid = _new_id(st, x_min)
    if released:
        # CLIMAX C4 (เจ้านาย STABLE เรื่อง 5 · ชนบท T20: she 'came' the minute she reached the room) · the hand takes the time
        # it takes — body.solo until then (tick lands the climax and the want drops to after_release · 10-20 RELIEF)
        # PEEK P1a (ชนบท T20-22: it began the minute of the label and was over one turn later) · in the scene the label turn is
        # the walk there (armed, begins next turn) · off the page it begins solo_arm_min after the roll
        st.pop("seeking", None)
        arm = "turn" if arm is None else arm
        mins = max(mins, IN.solo_start(save, a, x_min, cause=cause, after=int(table().get("after_release", 10)),
                                       arm=arm, turn=turn, eid=eid))
    if x and r.get("group") == "ตัวเอง":                  # WANT W4 · a hand thinking of them: the want for them grows a little
        _grow_desire(save, a, x, x_min, st)
    peek_got = _npc_peek(save, a, r, x, x_min, turn) if x and x != PC else None   # WANT W6 · an NPC watched by an NPC
    entry = {"id": eid, "act": r["id"], "to": x, "place": place, "tplace": tplace if r.get("at") == "target" else None,
             "at": int(x_min), "mins": mins, "release": released, "turn": int(turn), "in_scene": in_scene,
             **({"noticed_by_target": peek_got["result"]} if peek_got else {})}
    if r.get("take") and x:
        hide = (bed_of(save, a) or place) if r["take"].get("hide") == "own_bed" else place
        st.setdefault("taken", []).append({"id": entry["id"], "owner": x, "piece": r["take"].get("piece") or "ของชิ้นหนึ่ง",
                                           "from": place, "at": hide or place, "since": int(x_min), "act": r["id"]})
        _trace(st, entry, {"text": "{piece}ของ{to}ซ่อนอยู่ในห้องของ{self}", "at": "hide", "lasts_min": 525600, "hidden": True,
                           "words": ["ซ่อน", "ค้น", "ใต้", "ลิ้นชัก", "ที่นอน"] + list((r.get("trace") or {}).get("words") or [])},
               place=hide or place, piece=r["take"].get("piece"), taken=entry["id"])
    if r.get("returns") and x:
        held = holding(st, x)
        if held:
            back = held[0]
            st["taken"] = [y for y in st["taken"] if y["id"] != back["id"]]
            st["traces"] = [y for y in st.get("traces") or [] if y.get("taken") != back["id"]]
            entry["returned"] = back["id"]
    if r.get("trace"):
        tp = tplace if (r["trace"].get("at") == "target" and tplace) else place
        _trace(st, entry, r["trace"], place=tp)
    if r.get("stain") and x and holding(st, x):
        st["taken"][-1]["stained"] = True
    st.setdefault("log", []).append(entry)
    st["log"] = st["log"][-int(table()["log_keep"]):]
    return entry


def _new_id(st, x_min) -> str:
    n = len(st.get("log") or []) + len(st.get("traces") or []) + 1
    return f"l{int(x_min)}_{n}"


def _trace(st, entry, tr: dict, place, piece=None, taken=None):
    st.setdefault("traces", []).append({"id": f"{entry['id']}_t{len(st.get('traces') or [])}", "act": entry["act"],
                                        "to": entry["to"], "place": place, "text": tr["text"], "piece": piece,
                                        "since": entry["at"], "until": entry["at"] + int(tr.get("lasts_min", 720)),
                                        "hidden": bool(tr.get("hidden")), "words": list(tr.get("words") or []),
                                        **({"taken": taken} if taken else {})})
    st["traces"] = st["traces"][-int(table()["trace_keep"]):]


def _expire(st, now_min):
    keep = {y["id"] for y in st.get("taken") or []}
    st["traces"] = [y for y in st.get("traces") or [] if int(y.get("until") or 0) > int(now_min) or y.get("taken") in keep]


def _learn_bed(save, a, st):
    p = save.where(a)
    if p and "sleep" in _can(save, p):
        st["bed"] = p


def learn_pc_bed(save):
    """The PC asleep in a bedroom = their bed (a guess from the house's free rooms until then)."""
    p = save.here()
    if p and "sleep" in _can(save, p):
        st = state(save.db, PC)
        if st.get("bed") != p:
            st["bed"] = p
            save_state(save.db, PC, st)


# ── what the PC meets ─────────────────────────────────────────────────────────────────────────────
def render(save, text: str, a: str, x=None, piece=None, place=None) -> str:
    from . import persontext as PT
    if x is None and "{to}" in text:                     # 10-23 · thinking of no one in particular: no "นึกถึงอีกฝ่าย"
        text = re.sub(r"\s*นึกถึง\{to\}", "", text)
    s = PT.render(text, save.db, a, x)
    return s.replace("{piece}", piece or "ของชิ้นหนึ่ง").replace("{place}", save.place_name(place) if place else "")


def act_text(save, a, act_id, x=None) -> str:
    r = acts(save.db).get(act_id) or {"th": act_id}          # FB9 F5 · an Auditor's own words (not a catalog id) read as is
    return render(save, r["th"], a, x)


def ongoing(save, place: str, now_min: int) -> list:
    """[(a, entry)] acts going on in this room now (or just over) — the doer's own room, or the room they peep into."""
    out = []
    for a in save.npcs():
        st = state(save.db, a)
        for e in reversed(st.get("log") or []):
            if e.get("caught") is not None or e.get("seen") or save.where(a) != e.get("place"):   # caught on turn 0 = 0
                continue                                 # seen already · or they have left that room since
            if int(e["at"]) <= int(now_min) <= int(e["at"]) + int(e["mins"]) + SLACK_MIN and place in (e.get("place"), e.get("tplace")):
                out.append((a, e))
                break
    return out


def mark(save, a, eid, **kv):
    st = state(save.db, a)
    for e in st.get("log") or []:
        if e["id"] == eid:
            e.update(kv)
    save_state(save.db, a, st)


def traces_at(save, place: str, now_min: int) -> list:
    out = []
    for a in save.npcs():
        for y in state(save.db, a).get("traces") or []:
            if y.get("place") == place and not y.get("found") and int(y.get("until") or 0) > int(now_min):
                out.append((a, y))
    return out


def find(save, a, tid, turn) -> dict:
    """The PC finds a trace → it is gone from the list · a hidden piece found = back to its owner (เจ้านาย ข้อ 3)."""
    st = state(save.db, a)
    got = {}
    for y in st.get("traces") or []:
        if y["id"] == tid:
            y["found"] = int(turn)
            got = y
    if got.get("taken"):
        st["taken"] = [x for x in st.get("taken") or [] if x["id"] != got["taken"]]
        got = dict(got, returned=True)
    save_state(save.db, a, st)
    return got


def missing(save, owner: str) -> list:
    """[{piece, by, at, since, stained}] what was taken from `owner` and not found yet — gone for real."""
    out = []
    for a in save.npcs():
        for x in state(save.db, a).get("taken") or []:
            if x.get("owner") == owner:
                out.append(dict(x, by=a))
    return out


def kind_words(save, pid: str) -> list:
    """The words every room of this kind shares (can → enter_can: ห้องนอน · ห้องน้ำ …) — they name a kind, not a room."""
    out = []
    for tag in _can(save, pid):
        out += table().get("enter_can", {}).get(tag) or []
    return out


def _is_room(save, pid: str) -> bool:
    """A room: a place to sleep with no place inside it (ชนบท: the PC's card home is his room, not the house)."""
    return bool(pid) and "sleep" in _can(save, pid) and _parent(save, pid) is not None \
        and not any((p or {}).get("parent") == pid for p in save.places.values())


def _house(save, pid: str) -> str:
    """The house to look for beds in: the PC's home's house (a room home → the house above it) · else pid's."""
    h = home_of(save, PC)
    if _is_room(save, h):
        return building_of(save, _parent(save, h)) or _parent(save, h)
    return h or building_of(save, pid)


def _sleepers(save, pid: str) -> list:
    """Who sleeps in this room (the PC too)."""
    return [x for x, b in beds(save, _house(save, pid)).items() if b == pid]


def own_rooms(save) -> list:
    """The PC's own room(s): their bed in the house · the home the card gives when it is a room to sleep in."""
    h = home_of(save, PC)
    return [b for x, b in beds(save, _house(save, h)).items() if x == PC] if h else []   # beds: a room home is his bed


def _call_words(save, x: str) -> list:
    """The words a line may call this person by: card names (full · short · parts) · what the PC calls them."""
    from . import persontext as PT, speech as SP
    out = PT._names(PT._card(save.db, x))
    if x != PC:
        try:
            w = str(SP.call_word(save, PC, x) or "").strip()
        except Exception:
            w = ""
        if w and w not in PT._names(PT._card(save.db, PC)):   # ⚠️ a card that has the PC call her by his own name: skip it
            out.append(w)
    return [w for w in out if w and len(w) >= 2]


def room_words(save, pid: str) -> list:
    """The words a player's line may use for this room: its name · the name before '/' or '(' · its kind (can → enter_can)
    · each part split by '/' or '(…)' · ห้อง + the names of whoever sleeps in it (what the PC calls them too)."""
    import re as _re
    nm = str(save.place_name(pid) or "").strip()
    out = [nm] + [w.strip() for w in _re.split(r"[/(（)）]", nm)] + kind_words(save, pid)   # "ห้องนอนหลัก (ห้องอาโออิ)": both
    for x in _sleepers(save, pid):
        if x != PC:
            out += ["ห้อง" + w for w in _call_words(save, x)]
    return [w for w in dict.fromkeys(out) if w and len(w) >= 3 and w.lower() not in ("ห้อง", "room")]


def own_hits(save, body: str) -> list:
    """10-26 ENTERROOM (ชนบท T21 "เดินกลับไปที่ห้องนอนของผม") · where the line says the PC's own room: ห้อง(นอน) + (ของ) +
    a word for oneself · กลับห้อง · my room · ห้อง + the PC's name → [positions]."""
    import re as _re
    t = table().get("own_room") or {}
    me = list(t.get("self_words") or [])
    try:
        from . import speech as SP
        me.append(str(((SP.load(save, PC) or {}).get("base") or {}).get("self") or "").strip())
    except Exception:
        pass
    me = sorted({w for w in me if w}, key=len, reverse=True)
    pats = []
    if me:
        pats.append(r"(?:ห้อง(?:นอน)?|room|bedroom)\s*(?:ของ\s*)?(?:" + "|".join(map(_re.escape, me)) + ")")
    pats += [_re.escape(w) for w in t.get("words") or []]
    pats += [_re.escape("ห้อง" + w) for w in _call_words(save, PC)]
    low = body.lower()
    return sorted({m.start() for p in pats for m in _re.finditer(p, low)})


def _hits(body: str, w: str) -> list:
    """Where `w` is named in the line and not only walked past / turned away from: "เดินผ่านหน้าห้องลิซไปห้องอาบน้ำ" goes
    into the bath · "ไม่เข้าไปห้องลิซ" goes nowhere (a pass or not word within the few characters before the name)."""
    pt = peek_table()
    stop = (pt.get("pass_words") or []) + (pt.get("not_words") or [])
    out, i = [], body.find(w)
    while i >= 0:
        if not any(x in body[max(0, i - 14):i] for x in stop):
            out.append(i)
        i = body.find(w, i + 1)
    return out


def pick_rooms(save, text: str, cands: list, busy=None) -> list:
    """10-26 ENTERROOM · the one room among `cands` the line means (never every room that shares a word):
    ① named by its own words (its name · ห้อง + who sleeps there) or the PC's own room said as one — several named: the
      one named last (where the line ends up: "ออกจากห้องผมไปห้องลิซ" → her room)
    ② only a kind word (ห้องนอน) the rooms share — the PC's own room when it is one of them, then the one busy room
      (`busy` given = a peek: busy first, never one's own room by a kind word) · else the only room of that kind · else none."""
    body = str(text or "")
    kinds = {q: set(kind_words(save, q)) for q in cands}
    own = [q for q in own_rooms(save) if q in cands]
    last, generic = {}, []
    oh = own_hits(save, body)
    for q in cands:
        pos = [i for w in room_words(save, q) if w not in kinds[q] for i in _hits(body, w)]
        if q in own:
            pos += oh
        if pos:
            last[q] = max(pos)
        elif any(_hits(body, w) for w in kinds[q]):
            generic.append(q)
    if last:
        return [max(last, key=last.get)]
    if oh:                                             # the PC's own room said, and it is not beside here: nowhere else
        return []
    if not generic:
        return []
    if busy is not None:                               # a peek looks where something goes on · no one peeps into their own room
        generic = [q for q in generic if q not in own]
        pools = [[q for q in generic if q in busy]]
    else:                                              # a walk goes home first
        pools = [[q for q in generic if q in own]]
    for pool in pools:
        if len(pool) == 1:
            return pool
    return generic if len(generic) == 1 else []


def enters(save, text: str, here: str) -> list:
    """The room beside `here` the player's line walks into (an enter word + the room it means · pick_rooms)."""
    body = str(text or "")
    if not any(v in body for v in table().get("enter_verbs") or []):
        return []
    par = _parent(save, here)
    sib = [q for q, p in save.places.items() if (p or {}).get("parent") == par and q != here] if par else []
    return pick_rooms(save, body, sib)


def _named_not_passed(body: str, w: str) -> bool:
    """PEEK P2 (peek_test T5 · ชนบท T21) · the room is named and not only walked past."""
    return bool(_hits(body, w))


def heard(save, place: str, now_min: int, since_min: int) -> list:
    """[(a, entry)] a loud act going on NOW in a room under the same parent, not offered yet (TRUEHEART 12-27: was the past hour).
    Whether the two rooms really share a wall is the reader's to judge — the map does not say ([MAYBE_HEARD])."""
    out = []
    par = _parent(save, place)
    if not par:
        return out
    for a in save.npcs():
        for e in state(save.db, a).get("log") or []:
            r = acts(save.db).get(e["act"]) or {}
            if not r.get("sound") or e.get("heard") is not None or e.get("caught") is not None or e.get("place") == place or _parent(save, e.get("place")) != par:
                continue
            if int(e["at"]) <= int(now_min) <= int(e["at"]) + int(e["mins"]) and not e.get("cut"):
                out.append((a, e))
    return out


def seeking(save, a) -> dict:
    return state(save.db, a).get("seeking") or {}


def notice_roll(seed, turn, tid) -> float:
    return random.Random(f"{seed}:{turn}:lewd_notice:{tid}").random() * 100


def touched(text: str, y: dict) -> bool:
    """The player's line reaches this trace: a plain one when it names its thing (ชุดชั้นใน · ที่นอน …) · a hidden one only
    when it also searches (ค้น · หา · รื้อ … — data search_words)."""
    body = str(text or "")
    hit = any(w in body for w in y.get("words") or [])
    if not hit:
        return False
    return not y.get("hidden") or any(w in body for w in table().get("search_words") or [])


# ── 10-25 PEEK P2 · walked in on · peeped at · heard — the machine decides who notices, never the prose ───────────
# เจ้านาย: "กรณีที่แอบมองแบบไม่รู้ตัวล่ะ … แม้จะเงียบๆ แต่ NPC ก็ไวอยู่รู้ตัวไว" (ชนบท T21: the PC only walked past, and the
# prose had her go quiet on its own) · lewd.json `peek`
def peek_table() -> dict:
    return table().get("peek") or {}


def peek_how(text: str):
    """How the player's line watches: inside (sneaks into the room) · crack (peeks through a gap) · ear (listens at the
    door) · None (no stealth word — walking in or past is not peeping)."""
    body = str(text or "").lower()
    for how in ("inside", "crack", "ear"):
        if any(w.lower() in body for w in (peek_table().get("how") or {}).get(how) or []):
            return how
    return None


def peeks(save, text: str, here: str, now_min: int, through: bool = False) -> list:
    """[(room, how)] the rooms beside `here` the player's line peeps into: a stealth word + the room named — or, the room
    not named, the one room next door with something going on in it (there is only one place the line can mean)."""
    looks = any(w in str(text or "").lower() for w in peek_table().get("look_words") or [])
    how = peek_how(text) or ("crack" if through and looks else None)   # PEEK P3 · looking through the wall: no door needed
    if not how:
        return []
    par = _parent(save, here)
    sib = [q for q, p in save.places.items() if q != here and ((par and (p or {}).get("parent") == par)
                                                              or (p or {}).get("parent") == here)]   # next door · a room inside
    busy = [q for q in sib if any(e.get("place") == q for _a, e in ongoing(save, q, now_min))]
    named = pick_rooms(save, text, sib, busy=busy)     # "ห้องนอนลิซ" beats the bare kind word "ห้องนอน" both rooms share
    if named:
        return [(named[0], how)]
    if own_hits(save, str(text or "")) or any(_hits(str(text or ""), w) for q in sib for w in room_words(save, q)):
        return []                                      # a room was said, just not one we can tell: no guessing a busy one
    return [(busy[0], how)] if len(busy) == 1 else []


def _dark(now_min: int) -> bool:
    t = peek_table()
    h = int(now_min) % 1440 // 60
    return h >= int(t.get("dark_from", 19)) or h < int(t.get("dark_until", 6))


def peek_power_x(save, watcher, a, now_min: int) -> tuple:
    """(multiplier, [why]) the powers on both sides put on noticing — P3 (power_types notice_x / detect_x)."""
    from . import powers as PW
    return PW.notice_mult(save, watcher, a, now_min)


def notice_pct(save, a, e: dict, how: str, now_min: int, text: str = "", watcher=PC) -> tuple:
    """(percent 0..cap, [why]) that `a` notices the watcher this turn."""
    from . import intim as IN
    from .restraint import _persona
    t = peek_table()
    why = []
    pct = Fraction(int((t.get("base") or {}).get(how, 25)))
    why.append(f"{ {'ear': 'แนบหู', 'crack': 'ส่องช่อง', 'inside': 'อยู่ในห้อง'}.get(how, how)} {int(pct)}")
    ax = (_persona(save, a) or {}).get("axes") or {}
    neuro, consc = int(ax.get("neuro", 50)), int(ax.get("consc", 50))
    if neuro >= int(t["alert_neuro"]) or consc >= int(t["alert_consc"]):
        pct *= Fraction(str(t["alert_x"])); why.append(f"ระแวง/รอบคอบ ×{t['alert_x']}")
    elif neuro <= int(t["calm_neuro"]) and consc <= int(t["calm_consc"]):
        pct *= Fraction(str(t["calm_x"])); why.append(f"สบายๆ ×{t['calm_x']}")
    sv = IN.solo_view(save.db, a, now_min)
    cl = int(sv.get("cl") or 0) if sv else int(IN.tick(IN.body(save.db, a), now_min).get("cl") or 0)
    if cl >= int(t["focus_cl"]):
        pct *= Fraction(str(t["focus_x"])); why.append(f"ใกล้เสร็จ จดจ่อ ×{t['focus_x']}")
    if _dark(now_min):
        pct *= Fraction(str(t["dark_x"])); why.append(f"มืด ×{t['dark_x']}")
    px, pw = peek_power_x(save, watcher, a, now_min)
    if px != 1:
        pct *= px; why += pw
    if any(w.lower() in str(text or "").lower() for w in t.get("noise_words") or []):
        pct += int(t["noise"]); why.append(f"ทำเสียง +{t['noise']}")
    return int(max(0, min(int(t["cap"]), round(pct)))), why


def peek_roll(seed, turn, a, eid) -> float:
    return random.Random(f"{seed}:{turn}:lewd_peek:{a}:{eid}").random() * 100


def react_word(save, a, now_min: int, by=PC) -> str:
    """How they take being caught, from their restraint toward whoever caught them (RESTRAIN · 🟢 hold 🟡 shaky 🔴 break)."""
    from . import restraint as RS
    s = RS.state(save, a, now_min, present=[by]) if RS.applies(save, a, now_min) else None
    st = (s or {}).get("st") if (s or {}).get("to") == by else None
    return (peek_table().get("react") or {}).get(st or "hold", "")


def interrupt(save, a, e: dict, now_min: int, turn: int, by=PC, how="walk_in") -> dict:
    """Caught (walked in on · noticed the watcher): the act stops short. Their own hand: no release, the want stays, the
    near-finish fades from now (intim.solo_stop) · shame · both know · not forced out again for reforce_min · the errand is
    over (they are where the PC is now, or know they were seen). → {stopped, cl}."""
    from . import intim as IN, knows as KN, brain as BR
    t = peek_table()
    mark(save, a, e["id"], caught=int(turn))
    out = {"stopped": False}
    if e.get("release") and IN.solo_on(save.db, a, now_min):
        out.update(IN.solo_stop(save, a, now_min), stopped=True)
    b = IN.body(save.db, a)
    b["shame"] = min(100, int(b.get("shame") or 0) + int(t.get("shame", 10)))
    IN.save_body(save.db, a, b)
    st = state(save.db, a)
    st["reforce_until"] = int(now_min) + int(t.get("reforce_min", 60))
    save_state(save.db, a, st)
    bs = BR.state(save.db, a)
    if int(bs.get("away_until") or 0) > int(now_min):
        BR.save_state(save.db, a, dict(bs, away_until=int(now_min)))
    what = (f"{save.name(by)}เห็น{save.name(a)}กำลัง{act_text(save, a, e['act'], e.get('to'))}" if how != "ear"
            else f"{save.name(by)}ได้ยิน{save.name(a)}กำลัง{act_text(save, a, e['act'], e.get('to'))}")
    f = KN.add_fact(save.db, "lewd_caught", [a, by], what, "big", now_min, turn)
    for x in (a, by):
        KN.learn(save.db, x, f["id"], "saw", now_min)
    return out


def peek_resolve(save, a, e: dict, how: str, now_min: int, seed: str, turn: int, text: str = "", watcher=PC) -> dict:
    """ข · one roll a turn: unaware (goes on, the watcher learns what they saw) · noticed and likes being watched with the
    restraint shaky/broken (pretends not to, goes on faster — shown_x) · noticed (stops like a walk-in, trust/like down).
    → {result: unaware|shown|noticed, pct, why, roll}."""
    from . import intim as IN, knows as KN, rel as REL, restraint as RS
    t = peek_table()
    pct, why = notice_pct(save, a, e, how, now_min, text, watcher)
    r = peek_roll(seed, turn, a, e["id"])
    out = {"pct": pct, "why": why, "roll": round(r, 1), "how": how}
    seen = act_text(save, a, e["act"], e.get("to"))
    if r >= pct:
        f = KN.add_fact(save.db, "lewd_peeked", [a, watcher], f"{save.name(watcher)}แอบ{'ฟัง' if how == 'ear' else 'ดู'}{save.name(a)}{seen}",
                        "big", now_min, turn)
        KN.learn(save.db, watcher, f["id"], "heard" if how == "ear" else "saw", now_min)
        mark(save, a, e["id"], peeked=int(turn))
        return dict(out, result="unaware")
    b = IN.body(save.db, a)
    likes = (b.get("likes") or {}).get("gazed") in (IN.table()["triggers"].get("like_x") or {})
    s = RS.state(save, a, now_min, present=[watcher]) if RS.applies(save, a, now_min) else None
    loose = bool(s) and s.get("to") == watcher and s.get("st") in ("shaky", "break")
    if likes and loose and e.get("release") and IN.solo_on(save.db, a, now_min):
        bd = IN.body(save.db, a)
        so = bd.get("solo") or {}
        if so.get("until") is not None and int(so["until"]) > int(now_min):
            left = int(so["until"]) - int(now_min)
            so["until"] = int(now_min) + max(1, int(left / float(t.get("shown_x", 1.3))))
            bd["solo"] = so
            IN.save_body(save.db, a, bd)
            mark(save, a, e["id"], mins=int(so["until"]) - int(e["at"]))
        IN.arouse(save, a, "spark", now_min, cause="gazed")
        f = KN.add_fact(save.db, "lewd_shown", [a, watcher], f"{save.name(a)}รู้ว่า{save.name(watcher)}แอบดู แต่แกล้งทำเป็นไม่รู้", "big", now_min, turn)
        KN.learn(save.db, a, f["id"], "saw", now_min)
        f2 = KN.add_fact(save.db, "lewd_peeked", [a, watcher], f"{save.name(watcher)}แอบดู{save.name(a)}{seen}", "big", now_min, turn)
        KN.learn(save.db, watcher, f2["id"], "saw", now_min)
        mark(save, a, e["id"], peeked=int(turn), shown=int(turn))
        return dict(out, result="shown")
    out.update(interrupt(save, a, e, now_min, turn, by=watcher, how=how))
    if t.get("caught_rel"):
        REL.apply(save.db, a, watcher, t["caught_rel"], int(now_min) // 1440, turn, why="จับได้ว่าถูกแอบดู")
    return dict(out, result="noticed")
