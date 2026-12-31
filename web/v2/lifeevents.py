"""LIVINGWORLD W2 (12-12) — life events (storylets) for the people near the player: the machine rolls, a model judges only the big turns.

    data/npc/lifeevents.json     ~33 types (small | big) · the closed vocabulary of conditions and effects (see "vocab" in the file)
    data/npc/gate.json           the big types are also gate events (`life_<type>`, "life": "<type>") — the judge picks one of them
    Turn/shadow_life.json        {id: {happy|money|ties: delta}} — the coarse life store for EVERYONE (actors too); shadow.life() reads it
    Turn/life_state.json         {"s": {id: {ill|debt|jobless: day, partner|feud: id, gone: day}}, "cool": {"id|type": day}}

Once per game day (the day boundary — turn.spread_news and skipper.days_pass call day_pass right after lifecycle.day_pass):
for every person of the NEAR set a seeded roll per type — hash(seed, "life", day, who, type), never a turn number or a clock, so a
walk cut anywhere gives the same bytes. A type that rolls and whose `who`/`with` conditions hold happens (the first by type id;
one event per person per day). small → the machine applies the effect now + a fact (people involved who are actors witness it)
and a `v2_life` record. big → the person is touched if still a shadow (the gate needs a card) and the item is queued for the
day's ONE gate call (life.queue_add, key "life:<type>[:<with>]", reason "stakes:life"); gate.apply then calls apply_effect.

NEAR (LOD): main + support actors · every touched shadow (identity "shadow") · untouched shadows whose post lies inside the PC's
REGION (the nearest ancestor of the PC's place whose layer kind is "region"; none → no untouched shadow rolls). Nobody dead, never
the PC. Not the people in the PC's scene (the scene is the player's).
TODO (W6+ / MAPGEN): shadows far from the PC are not rolled; when the PC comes near they should catch up COARSELY (a few seeded
life deltas for the days missed, no per-day events) — not built here.

L6 (plot): an effect that removes or moves a person (away · move_home) first reads the plot beats: a `lock` beat not yet decided
makes every person/place its roles and conditions name off-limits (the event is skipped, recorded v2_life_skip); a `flex` beat
lets it happen and records v2_life_flex_hit (plot's own stand-in logic reacts to the world as it is); `cut` is allowed.
L7: nothing here ever reaches the PC (no PC as who/with/about of a fact, no rel/heart/life of the PC); someone who comes to see
the PC is an `arrival` schedule card — the visit itself is a scene.
Pace: the daily chance is scaled by the world's pace (gate.json pace[level] / pace[mid]) and by `mult` (W4's director sets it).
"""
import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "lifeevents.json"
STATE = ("Turn", "life_state.json")
LIFEF = ("Turn", "shadow_life.json")
_T = None
_NAMES = {}
_OPS = re.compile(r"^\s*(>=|<=|==|>|<)\s*(-?\d+)\s*$")


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _h(*parts) -> int:
    return int.from_bytes(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()[:8], "big")


def _u(*parts) -> Fraction:
    return Fraction(_h(*parts), 1 << 64)


def _cmp(v, expr) -> bool:
    m = _OPS.match(str(expr))
    if not m:
        return False
    n = int(m.group(2))
    return {">=": v >= n, "<=": v <= n, ">": v > n, "<": v < n, "==": v == n}[m.group(1)]


# ── the two small stores ─────────────────────────────────────────────────────────────────────────────────────────
def _st(db) -> dict:
    d = read(Path(db).joinpath(*STATE), {}) or {}
    return {"s": dict(d.get("s") or {}), "cool": dict(d.get("cool") or {})}


def _st_put(db, st: dict):
    write(Path(db).joinpath(*STATE), st)


_MC = {}                                              # (db, who) → roster mates, cleared at the start of every day pass
_LB = {}                                              # str(db) → the shadow_life.json rows held in memory during a day pass (None = not holding)


def _life_add(db, who: str, d: dict):
    """Add deltas (clamped ±state_cap). During a day pass the rows are held in memory and written once at the end (_life_flush)."""
    cap = int(table()["state_cap"])
    fp = Path(db).joinpath(*LIFEF)
    held = _LB.get(str(db))
    allv = held if held is not None else (read(fp, {}) or {})
    row = dict(allv.get(who) or {})
    for k, v in (d or {}).items():
        row[k] = max(-cap, min(cap, int(row.get(k) or 0) + int(v)))
    allv[who] = row
    if held is None:
        write(fp, allv)


def _life_flush(db):
    held = _LB.get(str(db))
    if held is not None:
        write(Path(db).joinpath(*LIFEF), held)


# ── who is who ───────────────────────────────────────────────────────────────────────────────────────────────────
def _adult(save, who, now_min) -> bool:
    """The one adult rule (intim.adult_card). An untouched shadow is an adult by construction (shadow S10)."""
    from . import intim as IN
    if who not in save.actors:
        return True
    return IN.adult(save, who, int(now_min))


ROMANCE = ("crush", "start_dating", "marriage")


def _family(save, a, b) -> bool:
    """Either side's pair file says family (relations.json label ครอบครัว)."""
    from . import rel as REL
    for x, y in ((a, b), (b, a)):
        if x in save.actors and y in save.actors and str((REL.load(save.db, x, y) or {}).get("label") or "") == "ครอบครัว":
            return True
    return False


def _dead(save, who) -> bool:
    from . import lifecycle as LC
    return who in save.actors and LC.is_dead(save.db, who)


def _name(save, who) -> str:
    if who in save.actors:
        return save.name(who)
    from . import shadow as SH
    row = SH.row_of(save, who)
    if not row:
        return str(who)
    k = (row["seed_key"], row["role"], row["post"], save.seed())
    n = _NAMES.get(k)
    if n is None:
        if len(_NAMES) > 4000:
            _NAMES.clear()
        n = _NAMES[k] = SH.card(save, row)["identity.json"].get("name") or row["label"] or who
    return n


def _region(save, place):
    from . import atlas, shadow as SH
    L = SH.layers(save)
    for q in atlas.chain(save, place):
        if L.get((save.places.get(q) or {}).get("layer_name")) == "region":
            return q
    return None


def _busy(save) -> set:
    """The PC's scene: who stands with the PC (actors) and the untouched shadows posted where the PC is."""
    from . import shadow as SH
    p = save.where(PC)
    if not p:
        return set()
    return set(save.present(p)) | {r["sid"] for r in SH.at(save, p)}


def near(save, day: int) -> list:
    """The ids that may live a life event today (sorted): main/support actors · touched shadows · untouched shadows in the PC's region."""
    from . import tiers as TI, atlas, shadow as SH
    tr = TI.tiers(save)
    out = set()
    from . import realfolk as RF                         # REALFOLK 12-30 · a real person's life is history's or play's, never the dice's
    for a in save.npcs():
        if _dead(save, a) or RF.real(save.db, a):
            continue
        if tr.get(a) in ("main", "support") or (save.actors.get(a) or {}).get("shadow"):
            out.add(a)
    pc_at = save.where(PC)
    reg = _region(save, pc_at) if pc_at else None
    if reg:
        idx = SH._index(save)
        taken = SH._taken(save)
        memo = {}
        for sid, row in idx["by_sid"].items():
            if row["seed_key"] in taken or not row["post"]:
                continue
            p = row["post"]
            if p not in memo:
                memo[p] = reg in atlas.chain(save, p)
            if memo[p]:
                out.add(sid)
    return sorted(_few_strangers(save, day, out, tr))


def _few_strangers(save, day: int, ids: set, tr: dict) -> set:
    """CHRONICLE 12-29 · every big event gives a passer-by a card, and a card used to be rolled every day for ever: eight
    game months made 370 of them against a cast of 10, and 98% of all facts were about people the player never met. The
    cast and whoever knows the PC live every day; of the strangers a seeded handful does (another one each day)."""
    from . import rel as REL
    cap = int(table().get("strangers_per_day", 40))
    lock, flex = _beat_names(save.db)                    # whoever the plot names is no stranger
    odd = [a for a in ids if a not in lock and a not in flex and tr.get(a) not in ("main", "support") and not (a in save.actors and REL._fp(save.db, a, PC).exists())]
    if len(odd) <= cap:
        return ids
    seed = save.seed()
    odd.sort(key=lambda a: (_h(seed, "strangers", int(day), a), a))
    return ids - set(odd[cap:])


def _pace_factor(db) -> Fraction:
    from . import gate as GT
    cap = GT.table()["pace"]
    return Fraction(int(cap[GT.pace(db)]), int(cap[table()["pace_ref"]]))


def partner_of(save, who):
    """The id of someone's partner (a close heart: lover · fiancé · spouse) or None. An actor who loves the PC counts as partnered
    (never decided off-screen); an untouched shadow's partner is in life_state."""
    from . import rel as REL
    hearts = set(table()["partner_hearts"])
    if who in save.actors:
        for b in REL.others(save.db, who):
            h = REL.heart_toward(save.db, who, b)
            if h and h["id"] in hearts:
                return b
    p = (_st(save.db)["s"].get(who) or {}).get("partner")
    return p or None


def _is_jobless(st, who) -> bool:
    return bool((st["s"].get(who) or {}).get("jobless"))


def _has_job(save, st, who) -> bool:
    if _is_jobless(st, who):
        return False
    c = save.actors.get(who)
    if c is None:
        return True                                    # an untouched shadow works at its post
    return bool(c.get("job")) or bool(c.get("shadow"))


def _who_ok(save, st, who, cond: dict, tier: str, day: int, now_min: int) -> bool:
    from . import shadow as SH, rel as REL
    for k, v in cond.items():
        if k == "tier":
            if tier not in v:
                return False
        elif k == "adult":
            if bool(v) != _adult(save, who, now_min):
                return False
        elif k == "life":
            _life_flush(save.db)
            lv = SH.life(save, who, day)
            if not all(_cmp(lv.get(a, 0), e) for a, e in v.items()):
                return False
        elif k == "partner":
            if bool(partner_of(save, who)) != bool(v):
                return False
        elif k == "job":
            if _has_job(save, st, who) != bool(v):
                return False
        elif k == "jobless":
            if _is_jobless(st, who) != bool(v):
                return False
        elif k in ("ill", "debt"):
            if bool((st["s"].get(who) or {}).get(k)) != bool(v):
                return False
        elif k == "pc_friend":
            r = REL.load(save.db, who, PC) if who in save.actors else None
            if not r or int(r["axes"]["bond"]) < int(v):
                return False
        else:
            return False                                # a word outside the closed vocabulary never passes
    return True


# ── the other person ─────────────────────────────────────────────────────────────────────────────────────────────
def _mates(save, who) -> list:
    """Same-roster shadows (colleagues · neighbours · fellow townspeople) of a shadow-born person (ids, sorted, not self)."""
    from . import shadow as SH
    k = (str(save.db), who)
    if k in _MC:
        return _MC[k]
    row = SH.row_of(save, who)
    out = sorted(r["sid"] for r in SH.roster(save, tuple(row["owner"])) if r["sid"] != who) if row else []
    _MC[k] = out
    return out


def _axes(save, st, a, b, day) -> dict:
    from . import rel as REL
    if a in save.actors and b in save.actors:
        rec = REL.now(save.db, a, b, day)
        if rec:
            return {k: int(rec["axes"].get(k, 0)) for k in ("bond", "like", "resent", "trust")}
    seed = save.seed()
    lo, hi = sorted((a, b))
    feud = (st["s"].get(a) or {}).get("feud") == b or (st["s"].get(b) or {}).get("feud") == a
    return {"bond": 15 + int(_u(seed, "pair", lo, hi, "bond") * 70), "like": 20 + int(_u(seed, "pair", lo, hi, "like") * 70),
            "trust": 20 + int(_u(seed, "pair", lo, hi, "trust") * 70), "resent": 60 if feud else int(_u(seed, "pair", lo, hi, "resent") * 25)}


def _pick_with(save, st, who, spec: dict, tid: str, day: int, now_min: int, busy: set):
    """→ (id | None for kind none, ok). Candidates are sorted; the pick is seeded."""
    from . import rel as REL, shadow as SH, atlas
    w = spec["with"]
    kind = w.get("kind", "none")
    if kind == "none":
        return None, True
    seed = save.seed()
    cand = []
    if kind == "partner":
        p = partner_of(save, who)
        cand = [p] if p and p != PC else []
    elif kind == "known":
        pool = set(REL.others(save.db, who)) if who in save.actors else set()
        pool |= set(_mates(save, who))
        cand = sorted(pool)
    elif kind == "stranger":
        mates = _mates(save, who)
        if mates:
            cand = mates
        else:
            at = save.where(who)
            L = SH.layers(save)
            sett = next((q for q in atlas.chain(save, at) if L.get((save.places.get(q) or {}).get("layer_name")) == "settlement"), None) if at else None
            if sett:
                taken = SH._taken(save)
                cand = sorted(r["sid"] for r in SH.roster(save, ("place", sett)) if r["seed_key"] not in taken)
    out = []
    for b in cand:
        if b in (PC, who) or b in busy or _dead(save, b) or (b in save.actors and b != who and (st["s"].get(b) or {}).get("gone")):
            continue
        if (st["s"].get(b) or {}).get("gone"):
            continue
        if w.get("adult") and not _adult(save, b, now_min):
            continue
        if w.get("no_partner") and partner_of(save, b):
            continue
        if tid in ROMANCE and _family(save, who, b):         # SIAMFIX 12-29 · a father and his son became lovers off the page
            continue
        if w.get("heart"):
            from . import rel as R2
            h = R2.heart_toward(save.db, who, b) if (who in save.actors and b in save.actors) else None
            sp = (st["s"].get(who) or {}).get("partner") == b
            if not (sp or (h and h["id"] in w["heart"])):
                continue
        ax = _axes(save, st, who, b, day)
        if all(_cmp(ax[a], w[a]) for a in ("bond", "like", "resent", "trust") if a in w):
            out.append(b)
    if not out:
        return None, False
    return out[int(_u(seed, "life.with", day, who, tid) * len(out))], True


# ── plot (L6) ────────────────────────────────────────────────────────────────────────────────────────────────────
def _beat_names(db) -> tuple:
    """({name: beat id} of undecided `lock` beats, {name: beat id} of undecided `flex` beats): every id a beat's roles/conds name."""
    from . import plot as PL
    if not PL.has_plot(db):
        return {}, {}
    beats, st = PL.load_beats(db), PL.load_state(db)
    lock, flex = {}, {}
    for bid in sorted(beats):
        b = beats[bid]
        if PL.state_of(st, bid) in PL.DECIDED:
            continue
        names = {str(v) for v in (b.get("role") or {}).values() if v}
        for c in b.get("conds") or []:
            if isinstance(c, dict):
                names |= {str(c[k]) for k in ("who", "actor", "place") if c.get(k)}
        tgt = lock if b.get("hard") == "lock" else flex if b.get("hard") == "flex" else None
        if tgt is not None:
            for n in names:
                tgt.setdefault(n, bid)
    return lock, flex


def _removes(spec) -> bool:
    e = spec["effect"]
    return bool(e.get("away") or e.get("move_home"))


def _guard(save, who, places, record, turn, tid, day):
    """→ None (free to go) or the lock beat id. A flex hit is recorded and passes."""
    lock, flex = _beat_names(save.db)
    for n in [who] + list(places):
        if n in lock:
            return lock[n]
    for n in [who] + list(places):
        if n in flex and record:
            record({"tag": "v2_life_flex_hit", "turn": turn, "day": day, "who": who, "type": tid, "beat": flex[n], "name": n})
    return None


# ── the effects (the closed registry) ───────────────────────────────────────────────────────────────────────────
def _home_pick(save, who, day):
    from . import routine as RT, shadow as SH, atlas
    c = save.actors.get(who) or {}
    cur = c.get("home") or save.where(who)
    L = SH.layers(save)
    anc = lambda p: next((q for q in atlas.chain(save, p) if L.get((save.places.get(q) or {}).get("layer_name")) in ("settlement", "district")), None) if p else None
    sett = anc(cur)
    homes = {(a or {}).get("home") for a in save.actors.values()}
    avoid = homes | {save.where(PC), cur}
    cand = sorted(p for p, pl in save.places.items() if "sleep" in (pl.get("can") or []) and p not in avoid and anc(p) == sett and sett)
    cand = [p for p in cand if RT.nearest(save, who, p, {"sleep"}) == p]
    if not cand:
        return None
    return cand[int(_u(save.seed(), "life.home", day, who) * len(cand))]


def _other_job(save, who, day):
    from . import jobs as J
    cur = (save.actors.get(who) or {}).get("job")
    ids = sorted(j for j in J.world_jobs(save.db) if j != cur)
    return ids[int(_u(save.seed(), "life.job", day, who) * len(ids))] if ids else None


def _set_card(save, who, **kv):
    c = dict(read(Path(save.db) / "Actors" / who / "identity.json", {}) or {})
    c.update(kv)
    write(Path(save.db) / "Actors" / who / "identity.json", c)
    save.actors[who] = c


def apply_effect(save, tid: str, who: str, with_, day: int, now_min: int, turn: int, why: str = "", record=None, *,
                 item=None, st=None) -> dict:
    """Make one life event real: the lock check · the effects of its type · the fact. → {"ok", "facts": [ids], "why"}.
    Never the PC, never the dead. `item` (a queued gate item) supplies the partner when the judge gave none."""
    from . import rel as REL, knows as KN, schedule as SCH
    T = table()["types"]
    spec = T.get(tid)
    if spec is None:
        return {"ok": False, "facts": [], "why": "unknown_type"}
    own = st is None
    st = st if st is not None else _st(save.db)
    w = spec["with"].get("kind", "none")
    if w != "none" and not with_ and item and ":" in str(item.get("key") or ""):
        with_ = str(item["key"]).split(":")[-1]
    if w == "none":
        with_ = None
    if who == PC or with_ == PC or who not in save.actors and not _row(save, who) or (w != "none" and not with_):
        return {"ok": False, "facts": [], "why": "no_pair"}
    if with_ and (with_ == who or (with_ not in save.actors and not _row(save, with_))):
        return {"ok": False, "facts": [], "why": "no_pair"}
    if _dead(save, who) or (with_ and _dead(save, with_)):
        return {"ok": False, "facts": [], "why": "dead"}
    eff = spec["effect"]
    new_home = None
    if eff.get("move_home") and who in save.actors:
        new_home = _home_pick(save, who, day)
        if new_home is None:
            return {"ok": False, "facts": [], "why": "no_home"}
    if _removes(spec):
        lk = _guard(save, who, [new_home] if new_home else [], record, turn, tid, day)
        if lk:
            if record:
                record({"tag": "v2_life_skip", "turn": turn, "day": day, "who": who, "type": tid, "why": "lock", "beat": lk})
            return {"ok": False, "facts": [], "why": "lock:" + lk}
    ends = {"who": who, "with": with_}
    both_act = bool(with_) and who in save.actors and with_ in save.actors
    for r in eff.get("rel") or []:
        a, b = ends[r["feels"]], ends[r["about"]]
        if both_act and a and b:
            REL.apply(save.db, a, b, r["ev"], int(day), int(turn), why=str(why or tid)[:60])
    h = eff.get("heart")
    if h:
        pairs = [(who, with_)] + ([(with_, who)] if h.get("dir") == "both" else [])
        for a, b in pairs:
            if both_act and a in save.actors and a != PC:
                reason, target = REL.heart_check(save, a, b, h["id"], int(day), why="life")
                if reason is None and target:
                    REL.set_heart(save.db, a, b, None if target == "none" else target, "", int(day), int(turn), "life")
    for side, d in (eff.get("life") or {}).items():
        if ends.get(side):
            _life_add(save.db, ends[side], d)
    for side, kv in (eff.get("state") or {}).items():
        a = ends.get(side)
        if not a:
            continue
        other = ends["with" if side == "who" else "who"]
        row = dict(st["s"].get(a) or {})
        for k, v in kv.items():
            if k in ("partner", "feud"):
                if v:
                    row[k] = other
                else:
                    row.pop(k, None)
            elif v:
                row[k] = int(day)
            else:
                row.pop(k, None)
        st["s"][a] = row
    if eff.get("away"):
        row = dict(st["s"].get(who) or {})
        row["gone"] = int(day)
        st["s"][who] = row
        if who in save.actors:
            save.set_where(who, "")
    if new_home:
        _set_card(save, who, home=new_home)
    j = eff.get("job")
    if j and who in save.actors:
        from . import jobs as J
        if j == "lose" and save.actors[who].get("job"):
            _set_card(save, who, job="")
        elif j == "change":
            nj = _other_job(save, who, day)
            if nj and save.actors[who].get("job"):
                _set_card(save, who, job=nj)
        elif j == "find":
            nj = _other_job(save, who, day) if not save.actors[who].get("job") else None
            if nj:
                _set_card(save, who, job=nj)
    arrival = None
    if eff.get("visit_pc") and who in save.actors:
        v = table()["visit"]
        a0, b0 = (int(day) + 1) * 1440 + int(v["from_h"]) * 60, (int(day) + 1) * 1440 + int(v["to_h"]) * 60
        have = [c for c in SCH.active(save.db).values() if c.get("kind") == "arrival" and c.get("owner") == who
                and c.get("state") not in SCH.DONE_STATES]
        if have:
            if record:
                record({"tag": "v2_life_skip", "turn": turn, "day": day, "who": who, "type": tid, "why": "arrival_pending"})
        elif now_min is not None and b0 <= int(now_min):
            if record:
                record({"tag": "v2_life_skip", "turn": turn, "day": day, "who": who, "type": tid, "why": "arrival_stale"})
        else:
            arrival = SCH.create(save.db, kind="arrival", owner=who, what=f"{save.name(who)}แวะมาหา", now_min=int(now_min or day * 1440),
                                 turn=turn, window=(a0, b0), knows={"pc": False}, source="life", seed=save.seed(), cid=f"lw{int(day)}_{who}")
    st["cool"][f"{who}|{tid}"] = int(day)
    if own:
        _st_put(save.db, st)
    facts = []
    what = spec["fact"].format(who=_name(save, who), **{"with": _name(save, with_) if with_ else ""})
    if why:
        what += f" — {why}"
    f = KN.add_fact(save.db, "life:" + tid, [x for x in (who, with_) if x], what, spec["weight"], int(day) * 1440, turn)
    KN.witness(save, f, [x for x in (who, with_) if x and x in save.actors], int(day) * 1440)
    facts.append(f["id"])
    if record:
        record({"tag": "v2_life", "turn": turn, "day": day, "who": who, "type": tid, "with": with_, "stakes": spec["stakes"],
                "arrival": bool(arrival)})
    return {"ok": True, "facts": facts, "why": "", "arrival": arrival["id"] if arrival else None}


def _row(save, sid):
    from . import shadow as SH
    return SH.row_of(save, sid)


# ── the day ──────────────────────────────────────────────────────────────────────────────────────────────────────
def day_pass(save, day: int, seed: str, turn: int, record=None, mult=None, now_min=None) -> dict:
    """One game day for the near set. → {"small": [(who, type, with)], "queued": [...], "skipped": [{who, type, why}]}.
    `mult` scales every chance (W4's director); `now_min` (optional) lets a visit card know it is already stale."""
    from . import life as LF, shadow as SH
    T = table()["types"]
    out = {"small": [], "queued": [], "skipped": []}
    day = int(day)
    now = int(day) * 1440 if now_min is None else int(now_min)
    ids = near(save, day)
    if not ids:
        return out
    if mult is None:                                     # W4 · the director's day (computed from past facts, never stored)
        from . import director as DIR
        mult = DIR.mult(save, day)
        if record:
            record({"tag": "v2_director", "turn": turn, "day": day, "mult": str(mult)})
    _MC.clear()
    _LB[str(save.db)] = dict(read(Path(save.db).joinpath(*LIFEF), {}) or {})
    try:
        from . import knows as KN
        with KN.batch(save.db):                           # one facts.jsonl append per day, not one rewrite per event
            return _day_loop(save, day, seed, turn, record, mult, now, ids, out)
    finally:
        _life_flush(save.db)
        _LB.pop(str(save.db), None)


def _day_loop(save, day, seed, turn, record, mult, now, ids, out):
    from . import life as LF, shadow as SH
    T = table()["types"]
    pf = _pace_factor(save.db) * Fraction(mult)
    thr = {t: int(Fraction(str(s["base"])) * pf * (1 << 64)) for t, s in T.items()}
    types = sorted(T)
    st = _st(save.db)
    busy = _busy(save)
    from . import tiers as TI
    tr = TI.tiers(save)
    for who in ids:
        if who in busy or (st["s"].get(who) or {}).get("gone") or _dead(save, who):
            continue
        tier = "shadow" if who not in save.actors else ("extra" if (save.actors[who].get("shadow")) else tr.get(who, "extra"))
        pre = f"{seed}|life|{day}|{who}|"                 # the same string _h(seed,"life",day,who,tid) hashes
        for tid in types:
            if int.from_bytes(hashlib.sha256((pre + tid).encode("utf-8")).digest()[:8], "big") >= thr[tid]:
                continue
            spec = T[tid]
            last = st["cool"].get(f"{who}|{tid}")
            if last is not None and day - int(last) < int(spec.get("cool", 14)):
                continue
            wc = dict(spec["who"])
            if spec["effect"].get("heart") or wc.get("adult"):
                wc["adult"] = True                     # a romance type is adults only, whatever the table says
            if not _who_ok(save, st, who, wc, tier, day, now):
                continue
            w, ok = _pick_with(save, st, who, spec, tid, day, now, busy)
            if not ok:
                continue
            if spec["effect"].get("heart") and w and not _adult(save, w, now):
                continue
            if _removes(spec):
                lk = _guard(save, who, [], record, turn, tid, day)
                if lk:
                    out["skipped"].append({"who": who, "type": tid, "why": "lock:" + lk})
                    if record:
                        record({"tag": "v2_life_skip", "turn": turn, "day": day, "who": who, "type": tid, "why": "lock", "beat": lk})
                    continue
            if spec["stakes"] == "big":
                for x in (who, w):
                    if x and x not in save.actors:
                        SH.touch(save, x, turn, now_min=day * 1440)
                key = f"life:{tid}" + (f":{w}" if w else "")
                LF.queue_add(save.db, {"who": who, "day": day, "t_min": day * 1440, "key": key, "reason": "stakes:life",
                                       "life": f"{tid}:{w}" if w else "", "options": [[key, spec["th"], 1.0, None, ["life"]]]})
                st["cool"][f"{who}|{tid}"] = day
                out["queued"].append((who, tid, w))
            else:
                r = apply_effect(save, tid, who, w, day, now, turn, record=record, st=st)
                if not r["ok"]:
                    out["skipped"].append({"who": who, "type": tid, "why": r["why"]})
                    continue
                out["small"].append((who, tid, w))
            break
    _st_put(save.db, st)
    return out
