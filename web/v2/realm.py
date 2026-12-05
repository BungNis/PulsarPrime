"""v2 phase 6 · 6D.3 — values owned by a faction, a place or the world (แผนสเตตัสมาตรฐาน 12), and the realm's clock.

    data/presets/<id>.json        a genre's set of values + links + flows (politics_small …) — DATA, not a module (12.4)
    World/rules/realm.json        which presets this world uses · its own values/links/flows · start values per owner
                                  (`init` {"faction:council": {"faction.soldiers": 40}})
    World/factions/<id>/state.json · World/places/<id>/state.json · World/world/state.json    the walked values (store.py)
    World/realm/clock.json        {"t_min"} — the start of the day the realm was last walked to

The registry and the walker are phase 1's, unchanged: the same rows, the same condition language, the same exact
Fractions — only the cell is a whole day (`walker` mode "day"): a realm moves by days, and is walked only to the START
of today, so ten turns in one afternoon walk it once. Day by day, every owner together, so what crosses owners (the
town's tax into its holder's treasury · a town in uproar costing its holder legitimacy) lands at the day's end or the
month's start the same way however the days are cut (1.4.3 · 1.7.2). The population's month runs here too (6D.4).

Who holds a town is asked of the map at that moment (atlas.owner_of): seize it and next month's tax goes to the new
holder by itself (6D gate).
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write
from .values import assemble, num, clamp, band_of, start_value
from .walker import Ctx, new_state, walk, apply_event, _getter
from .links import eval_cond
from .derive import DERIVE
from . import rulebook as RB
from . import store
from . import population as POP
from . import factions as F

PRESETS = Path(__file__).resolve().parent / "data" / "presets"
_CACHE = {}


def table(db=None) -> dict:
    return RB.get(db, "realm")


def preset(pid: str) -> dict:
    return json.loads((PRESETS / f"{pid}.json").read_text(encoding="utf-8"))


def rules(db) -> dict:
    """{view, links, flows, events} for this world: its presets, then its own rows (a world row overrides a preset's
    numbers/words only — never its kind or owner, the registry's rule)."""
    fp = Path(db) / "World" / "rules" / "realm.json"
    key = (str(db), fp.stat().st_mtime_ns if fp.exists() else 0)
    if key in _CACHE:
        return _CACHE[key]
    t = table(db)
    vals, links, flows = [], [], []
    for pid in t.get("presets") or []:
        p = preset(pid)
        vals += p.get("values") or []
        links += [dict(L, layer=f"preset:{pid}") for L in p.get("links") or []]
        flows += p.get("flows") or []
    over = [v for v in t.get("values") or [] if v.get("id") in {x["id"] for x in vals}]
    new = [v for v in t.get("values") or [] if v.get("id") not in {x["id"] for x in vals}]
    reg = assemble([], {}, set(), {}, world=vals + new, author=over)
    links += [dict(L, layer="world") for L in t.get("links") or []]
    flows += t.get("flows") or []
    view = reg.for_race(None)
    out = {"view": view, "links": [L for L in links if L["kind"] != "event"],
           "events": {L["id"]: L for L in links if L["kind"] == "event"}, "flows": flows}
    _CACHE.clear()
    _CACHE[key] = out
    return out


def on(db) -> bool:
    return bool(rules(db)["view"])


def _links_for(R, kind):
    out = []
    for L in R["links"]:
        tgt = L.get("target")
        row = R["view"].get(tgt.split("@", 1)[0]) if tgt else None
        if tgt and (row is None or row.get("owner") != kind):
            continue
        if not tgt and L["kind"] == "trigger":
            reads = [R["view"].get(e) for eff in L.get("then") or [] for e in list((eff.get("add") or {})) + list((eff.get("set") or {}))]
            if not any(r and r.get("owner") == kind for r in reads):
                continue
        out.append(L)
    return out


def ctx(db, kind, seed):
    R = rules(db)
    return Ctx(R["view"], _links_for(R, kind), derive=DERIVE, seed=seed)


def owners(save) -> list:
    """[(kind, id)] that keep values in this world: every faction · every town that keeps a population · the world."""
    R = rules(save.db)
    kinds = {r.get("owner") for r in R["view"].values()}
    out = []
    if "faction" in kinds:
        out += [("faction", f) for f in F.all_(save.db)]
    if "place" in kinds:
        out += [("place", p) for p in POP.settlements(save)]
    if "world" in kinds:
        out.append(("world", "world"))
    return out


def _init(db, kind, oid, st):
    for vid, v in ((table(db).get("init") or {}).get(f"{kind}:{oid}") or {}).items():
        row = rules(db)["view"].get(vid)
        if row and row.get("owner") == kind:
            st["values"][vid] = clamp(row, num(v))


def load_state(save, kind, oid, t_min: int) -> dict:
    st = store.load(save.db, kind, oid)
    if st is None:
        st = new_state(kind, oid, rules(save.db)["view"], None, int(t_min))
        _init(save.db, kind, oid, st)
    return st


# ── the clock ──────────────────────────────────────────────────────────────────────────────────
def _cfp(db):
    return Path(db) / "World" / "realm" / "clock.json"


def clock(db):
    d = read(_cfp(db), None)
    return None if d is None else int(d["t_min"])


def month_start(db, day: int) -> bool:
    from .worldcal import date_of
    d = date_of(db, day)
    if "dom" in d:
        return d["dom"] == 1
    return int(day) % int(table(db)["month_days_default"]) == 0


def _target(save, kind, oid, where: str):
    """'{self}' → this owner · '{ruler}' → the faction holding this town now (the map's live owner)."""
    if where == "{self}":
        return (kind, oid)
    if where == "{ruler}" and kind == "place":
        from .law import ruler_of
        r = ruler_of(save, oid)
        return ("faction", r) if r else None
    return None


def _amount(save, flow, st, kind, oid):
    a = flow["amount"]
    vals = st["values"]
    if "n" in a:
        return num(a["n"])
    if "pop" in a:
        pop = POP.load(save.db, oid) if kind == "place" else None
        if not pop:
            return Fraction(0)
        n = pop["age"].get(a["pop"], 0) if a["pop"] in POP.AGES else POP.total(pop)
        if "per_ladder" in a:
            lv = int(vals.get(a["per_ladder"]["of"], 0))
            tab = a["per_ladder"]["table"]
            return Fraction(n) * num(tab[max(0, min(lv, len(tab) - 1))])
        return Fraction(n) * num(a.get("x", 1))
    if "of" in a:
        return num(vals.get(a["of"], 0)) * num(a.get("x", 1))
    return Fraction(0)


def _apply_flows(save, flows, every, states, now, stats):
    R = rules(save.db)
    for fl in flows:
        if fl["every"] != every:
            continue
        for (kind, oid), st in list(states.items()):
            if kind != fl["from"]:
                continue
            if fl.get("when") and not eval_cond(fl["when"], _getter(st, ctx(save.db, kind, ""), now)):
                continue
            vid, _, where = fl["to"].partition("@")
            tgt = _target(save, kind, oid, where)
            if not tgt or R["view"].get(vid, {}).get("owner") != tgt[0]:
                continue
            ts = states.get(tgt)
            if ts is None:
                ts = states[tgt] = load_state(save, tgt[0], tgt[1], now)
            x = _amount(save, fl, st, kind, oid)
            if not x:
                continue
            row = R["view"][vid]
            cur = num(ts["values"].get(vid, start_value(row)))
            lo = num((row.get("range") or [None])[0]) if row.get("range") else None
            if lo is not None and cur + x < lo and fl.get("short"):
                for svid, d in fl["short"].items():
                    sv, _, sw = svid.partition("@")
                    stg = _target(save, kind, oid, sw)
                    if stg:
                        ss = states.setdefault(stg, load_state(save, stg[0], stg[1], now))
                        srow = R["view"].get(sv)
                        if srow:
                            ss["values"][sv] = clamp(srow, num(ss["values"].get(sv, start_value(srow))) + num(d))
                stats["short"].append((fl["id"], tgt[1]))
            ts["values"][vid] = clamp(row, cur + x)
            stats["flows"][fl["id"]] = stats["flows"].get(fl["id"], Fraction(0)) + x


def _pop_month(save, states, now, stats):
    """The month of every town (6D.4): conditions from its own values and the world's, then who leaves goes along
    the roads to the towns that pull (food > the pull line, not in uproar), split evenly — or off the map."""
    from .atlas import chain
    world = states.get(("world", "world"))
    tension = (world or {}).get("values", {}).get("world.tension") if world else None
    towns = POP.settlements(save)
    pops, moving = {}, {}
    for p in towns:
        pop = POP.load(save.db, p)
        st = states.get(("place", p))
        v = (st or {}).get("values", {})
        cond = {"food": v.get("place.food"), "unrest": v.get("place.unrest"), "tension": tension}
        r = POP.month_step(save.db, pop, cond)
        pops[p], moving[p] = pop, r["leaving"]
        s = stats["pop"].setdefault(p, {"births": 0, "deaths": 0, "left": 0, "came": 0})
        s["births"] += r["births"]
        s["deaths"] += r["deaths"]
        s["left"] += sum(r["leaving"].values())
    rr = POP.table(save.db)["rates"]
    for p, people in moving.items():
        if not sum(people.values()):
            continue
        pulls = []
        for q in _neighbours(save, p, towns):
            v = (states.get(("place", q)) or {}).get("values", {})
            if num(v.get("place.food", 60)) > num(rr["pull_food_gt"]) and num(v.get("place.unrest", 0)) < num(rr["push"]["unrest_ge"]):
                pulls.append(q)
        if not pulls:
            continue
        for g, n in people.items():
            for q, k in POP._split(n, {q: Fraction(1) for q in pulls}).items():
                pops[q]["age"][g] += k
                stats["pop"].setdefault(q, {"births": 0, "deaths": 0, "left": 0, "came": 0})["came"] += k
    for p, pop in pops.items():
        POP.save(save.db, p, pop)


def _neighbours(save, p, towns) -> list:
    """Towns one road away (a road's ends inside each town, or through one place that is no town)."""
    from .atlas import routes, chain
    towns = set(towns)

    def town_of(x):
        return next((q for q in chain(save, x) if q in towns), None)
    hop = {}
    for r in routes(save.db):
        a, b = r.get("a"), r.get("b")
        for x, y in ((a, b), (b, a)):
            hop.setdefault(town_of(x) or x, set()).add(town_of(y) or y)
    out = set()
    for n in hop.get(p, ()):
        if n in towns and n != p:
            out.add(n)
        elif n not in towns:
            out |= {m for m in hop.get(n, ()) if m in towns and m != p}
    return sorted(out)


def catch_up(save, to_min: int, seed: str, record=None) -> dict:
    """Walk the realm to the start of the day `to_min` falls in — day by day, every owner together. → stats
    {days, flows, short, pop} (empty days 0 when nothing was due). The first call starts the realm at that day."""
    if not on(save.db) and not POP.settlements(save):
        return {"days": 0}
    target = (int(to_min) // 1440) * 1440
    t = clock(save.db)
    stats = {"days": 0, "flows": {}, "short": [], "pop": {}}
    if t is None:
        for kind, oid in owners(save):
            store.save(save.db, load_state(save, kind, oid, target))
        write(_cfp(save.db), {"t_min": target})
        return stats
    if target <= t:
        return stats
    R = rules(save.db)
    states = {(k, o): load_state(save, k, o, t) for k, o in owners(save)}
    ctxs = {k: ctx(save.db, k, seed) for k in {k for k, _o in states}}
    for b in range(t + 1440, target + 1, 1440):
        for (k, o), st in states.items():
            if st["t_min"] < b:
                walk(st, b, ctxs[k], "day")
        _apply_flows(save, R["flows"], "day", states, b, stats)
        if month_start(save.db, b // 1440):
            _apply_flows(save, R["flows"], "month", states, b, stats)
            _pop_month(save, states, b, stats)
        stats["days"] += 1
    for st in states.values():
        st["t_min"] = max(int(st["t_min"]), target)
        store.save(save.db, st)
    write(_cfp(save.db), {"t_min": target})
    if record and stats["days"]:
        record({"tag": "v2_realm", "days": stats["days"], "flows": {k: str(v) for k, v in stats["flows"].items()},
                "short": stats["short"], "pop": stats["pop"]})
    return stats


# ── events (the `faction` label) · direct adds ─────────────────────────────────────────────────
def events(db) -> dict:
    return {k: L for k, L in rules(db)["events"].items() if L.get("beat")}


def owner_of_event(save, ev_id: str, of: str):
    """(kind, id) the event lands on, or (None, why)."""
    L = events(save.db).get(ev_id)
    if not L:
        return None, f"unknown event {ev_id!r}"
    k = L.get("owner_kind")
    if k == "world":
        return ("world", "world"), None
    if k == "faction":
        return (("faction", of), None) if F.get(save.db, of) else (None, f"{of!r} is not a faction")
    if k == "place":
        st = POP.settlement_of(save, of) if of in save.places else None
        return (("place", st), None) if st else (None, f"{of!r} is not (inside) a town that keeps values")
    return None, "event without owner_kind"


def apply_label(save, ev_id: str, of: str, t_min: int, seed: str) -> dict:
    """A catalog event from the Auditor's `faction` label → the owner's values (at the realm's clock: start of today)."""
    tgt, why = owner_of_event(save, ev_id, of)
    if not tgt:
        return {"ok": False, "why": why}
    catch_up(save, t_min, seed)
    st = load_state(save, tgt[0], tgt[1], clock(save.db) or t_min)
    before = dict(st["values"])
    apply_event(events(save.db)[ev_id], st, ctx(save.db, tgt[0], seed))
    store.save(save.db, st)
    return {"ok": True, "owner": tgt, "moved": {k: (str(before.get(k)), str(v)) for k, v in st["values"].items() if before.get(k) != v}}


def add_to(save, kind, oid, vid, n):
    """A direct add the machine owns (a fine paid into a treasury). Nothing when the world keeps no such value."""
    row = rules(save.db)["view"].get(vid)
    if not row or row.get("owner") != kind:
        return False
    st = load_state(save, kind, oid, clock(save.db) or 0)
    st["values"][vid] = clamp(row, num(st["values"].get(vid, start_value(row))) + num(n))
    store.save(save.db, st)
    return True


# ── words ──────────────────────────────────────────────────────────────────────────────────────
def values_of(save, kind, oid) -> dict:
    st = store.load(save.db, kind, oid)
    return dict((st or {}).get("values") or {})


def bands(save, kind, oid) -> dict:
    """{short key: band word} — food · unrest · power … (the key after the dot)."""
    view = rules(save.db)["view"]
    return {vid.split(".", 1)[1]: band_of(view[vid], v) for vid, v in values_of(save, kind, oid).items() if vid in view}


def words(save, kind, oid, *, exact: bool) -> str:
    """'อำนาจ: มีอำนาจ · คลัง 1,240 · …' — a counter marked exact shows its number only when `exact` (the Auditor; the
    Narrator only when a character knows — 12.3)."""
    view = rules(save.db)["view"]
    out = []
    for vid, v in sorted(values_of(save, kind, oid).items()):
        row = view.get(vid)
        if not row:
            continue
        if row.get("exact") and exact:
            out.append(f"{row.get('label', vid)} {int(num(v)):,}")
            continue
        w = band_of(row, v)
        if w:
            out.append(f"{row.get('label', vid)}: {w}")
    return " · ".join(out)
