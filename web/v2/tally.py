"""v2 UNLK L1 · the event counter — how many times something happened to a person (count.<event> in vars.py).

    Actors/<id>/tally.json   {"c": {event: {toward|"*": {"t": total, "d": {day: n}}}}}   (play layer: snapshot · reset)

Fed once per turn from that turn's own records (turn.run_turn taps host.record), mapped by data/core/tally.json — a tag
there only names fields; any other record that carries `who` is still counted under its own name, so a kind of event
added later is countable the day it is recorded (แผน UNLK 2.1 "ตัวนับเหตุการณ์ทั่วไป"). Days keep `keep_days` back.

10-18 TIMES (เจ้านาย: "1 ครั้ง คือ การเสร็จ 1 ครั้ง") · `sex` / `sex.<act>` = TIMES, not turns: one time is the MAN
finishing (a woman PC: the man with her · woman-woman with the PC: the PC · two NPCs of one sex: whichever of them came
more that day) — counted for everyone in it (a threesome he finishes in once = 1 for each of the three) and toward each
other one · an act nobody finished in counts nothing · `sex.peak` / `sex.peak.<act>` = this person's own climaxes with a
partner (every source: a label · the first sight · the player's words). The old per-turn counts (v < 2) are dropped
on read and `sex` is rebuilt from the climaxes they kept (_migrate).

10-19 PCACT (เจ้านาย: "มิยาบิใช้ปากให้คุโรเอะครบ 3 ครั้ง" — the Wingman: "no value counts which side gave") · TIMES had
dropped ACTS' sex.give.<act> / sex.get.<act>; they are TIMES now too: a time in which this person GAVE / GOT that act
(intim.roles: a penetrative act — the one who enters gives · mutual rows both). Counted from 10-19 on; nothing older.
"""
import json
from pathlib import Path

from .scene import read, write

DATA = Path(__file__).resolve().parent / "data" / "core" / "tally.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


VERSION = 2                    # 10-18 TIMES · files below it carry the old per-turn sex counts (_migrate)


def _fp(db, who):
    return Path(db) / "Actors" / who / "tally.json"


def load(db, who) -> dict:
    d = read(_fp(db, who), {}) or {}
    c = d.get("c") or {}
    return c if not c or int(d.get("v") or 0) >= VERSION else _migrate(db, who, c)   # nothing yet = nothing old


def _sex_of(db, who):
    return (read(Path(db) / "Actors" / who / "identity.json", {}) or {}).get("sex")


def _anchor(x, y, sx, sy):
    """Whose finishing makes a TIME for the pair x·y: the man · else the PC · else None (two NPCs of one sex: the max rule)."""
    if sx != sy and "male" in (sx, sy):
        return x if sx == "male" else y
    if "pc" in (x, y):
        return "pc"
    return None


def _migrate(db, who, c: dict) -> dict:
    """A tally written before TIMES: `sex` / `sex.<act>` / `sex.give*` / `sex.get*` counted TURNS — dropped. `sex` is
    rebuilt from the climaxes kept per partner (`sex.peak` toward them, by day) where this person or the partner is the
    pair's anchor (acts were not kept per climax — only the plain `sex` comes back). Read-only: the file is rewritten by
    the next note()."""
    c = {k: v for k, v in c.items() if not (k == "sex" or (k.startswith("sex.") and not k.startswith(("sex.peak", "sex.fin"))))}
    me = _sex_of(db, who)
    out = {}
    mine = (c.get("sex.peak") or {})
    for to, cell in mine.items():                       # my climaxes toward a partner where I am the anchor
        if to == "*" or _anchor(who, to, me, _sex_of(db, to)) != who:
            continue
        for d, n in (cell.get("d") or {}).items():
            for k in ("*", to):
                o = out.setdefault(k, {"t": 0, "d": {}})
                o["t"] += int(n); o["d"][d] = o["d"].get(d, 0) + int(n)
    # the partner's climaxes toward me, where the partner is the anchor
    for f in (Path(db) / "Actors").glob("*/tally.json"):
        other = f.parent.name
        if other == who:
            continue
        cell = (((read(f, {}) or {}).get("c") or {}).get("sex.peak") or {}).get(who) or {}
        if not cell or _anchor(who, other, me, _sex_of(db, other)) != other:
            continue
        for d, n in (cell.get("d") or {}).items():
            for k in ("*", other):
                o = out.setdefault(k, {"t": 0, "d": {}})
                o["t"] += int(n); o["d"][d] = o["d"].get(d, 0) + int(n)
    if out:
        c["sex"] = out
    return c


def events_of(rec: dict, actors) -> list:
    """[(who, event, toward)] one record counts as — toward may be None. Only people with a card."""
    t = table()
    tag = str(rec.get("tag") or "")
    if not tag or tag in t["skip"]:
        return []
    m = t["tags"].get(tag) or {"name": tag[3:] if tag.startswith("v2_") else tag, "who": "who", "to": "to"}
    who = rec.get(m.get("who") or "who")
    to = m.get("to_value") or rec.get(m.get("to") or "to")
    if not isinstance(who, str) or who not in actors:
        return []
    to = to if isinstance(to, str) and to in actors and to != who else None
    names = [m["name"]] if m.get("base", True) else []      # TIMES · v2_sex counts only its ids (the label is not a time)
    kind = rec.get(m["kind"]) if m.get("kind") else None
    if isinstance(kind, (str, bool)) and str(kind):
        names.append(f"{m['name']}.{str(kind).lower()}")
    for field, suffix in (m.get("flags") or {}).items():
        if rec.get(field):
            names.append(f"{m['name']}.{suffix}")
    out = [(who, n, to) for n in names]
    if m.get("both") and to:
        out += [(to, n, who) for n in names]
    for field, suffix in (m.get("ids") or {}).items():
        ids = rec.get(field)
        words = ids if isinstance(ids, dict) else {}       # ACTS · {id: word} → name.suffix and name.suffix.<word>
        ids = [ids] if isinstance(ids, str) else list(ids) if isinstance(ids, (list, dict)) else []
        for a in ids:
            if a in actors:
                other = to if a == who else who if a == to else None
                out.append((a, f"{m['name']}.{suffix}", other))
                w = words.get(a) if words else (str(kind).lower() if m.get("ids_kind") and isinstance(kind, str) and kind else "")
                if w:
                    out.append((a, f"{m['name']}.{suffix}.{w}", other))
    return out


def times(save, outs, labels, now_min: int) -> dict:
    """TIMES · this turn's climaxes (every intim out: a label · the first sight · the player's words) and the pairs its
    sex labels made → the `v2_times` record note() counts: {"peaks": [{who, to:[partners], acts}], "times": [{who:
    [everyone in it], acts: {id: [acts]}}]}. A climax with nobody in a label with them this turn is no time (alone)."""
    peaked = {a for o in outs or [] for a in (o.get("peaked") or [])}
    acts = {}                                            # x → {y: {acts}} both ways, from this turn's labels
    side = {}                                            # PCACT · x → {y: {"give": {acts}, "get": {acts}}} (intim.roles)
    from . import intim as IN
    for r in labels or []:
        x, y, act = r.get("who"), r.get("with"), r.get("act")
        if not x or not y or x == y:
            continue
        acts.setdefault(x, {}).setdefault(y, set()).add(act)
        acts.setdefault(y, {}).setdefault(x, set()).add(act)
        for me, rl in (IN.roles(save, r) or {}).items():
            sd = side.setdefault(me, {}).setdefault(rl.get("with"), {"give": set(), "get": set()})
            for k in ("give", "get"):
                if rl.get(k):
                    sd[k].add(act)

    def sides(p, qs):
        """{"give": [acts], "get": [acts]} — what p gave / got with these partners."""
        return {k: sorted({a for q in qs for a in ((side.get(p) or {}).get(q) or {}).get(k, ())}) for k in ("give", "get")}
    sx = {a: (save.actors.get(a) or {}).get("sex") for a in acts}
    day = int(now_min) // 1440
    peaks = [{"who": p, "to": sorted(acts[p]), "acts": sorted({a for q in acts[p] for a in acts[p][q]})}
             for p in sorted(peaked) if p in acts]
    out = []
    for p in sorted(peaked & set(acts)):                 # an anchor's climax: one time, with every partner it anchors
        with_ = [q for q in sorted(acts[p]) if _anchor(p, q, sx[p], sx[q]) == p]
        if with_:
            out.append({"who": [p] + with_, "acts": {p: sorted({a for q in with_ for a in acts[p][q]}),
                                                     **{q: sorted(acts[p][q]) for q in with_}},
                        "sides": {p: sides(p, with_), **{q: sides(q, [p]) for q in with_}}})
    done = set()
    for x in sorted(acts):                               # two NPCs of one sex: the one who came more that day sets it
        for y in sorted(acts[x]):
            if (y, x) in done or _anchor(x, y, sx[x], sx[y]) is not None:
                continue
            done.add((x, y))
            a0 = count(save.db, x, "sex.peak", to=y, since_day=day)
            b0 = count(save.db, y, "sex.peak", to=x, since_day=day)
            for _ in range(max(a0 + (x in peaked), b0 + (y in peaked)) - max(a0, b0)):
                out.append({"who": [x, y], "acts": {x: sorted(acts[x][y]), y: sorted(acts[x][y])},
                            "sides": {x: sides(x, [y]), y: sides(y, [x])}})
    return {"peaks": peaks, "times": out} if peaks or out else {}


def _times_events(rec: dict, actors) -> list:
    """The v2_times record → [(who, event, [toward])] — one person's '*' counts once per time however many are in it."""
    out = []
    for t in rec.get("times") or []:
        ppl = [a for a in t.get("who") or [] if a in actors]
        for p in ppl:
            others = [q for q in ppl if q != p]
            out.append((p, "sex", others))
            out += [(p, f"sex.{a}", others) for a in (t.get("acts") or {}).get(p) or [] if a]
            sd = (t.get("sides") or {}).get(p) or {}             # PCACT · which side of each act they were on
            out += [(p, f"sex.{k}.{a}", others) for k in ("give", "get") for a in sd.get(k) or [] if a]
    for pk in rec.get("peaks") or []:
        p = pk.get("who")
        if p in actors:
            to = [q for q in pk.get("to") or [] if q in actors and q != p]
            out.append((p, "sex.peak", to))
            out += [(p, f"sex.peak.{a}", to) for a in pk.get("acts") or [] if a]
    return out


def note(save, recs, now_min: int) -> dict:
    """Count one turn's records. → {who: [events]} (for the turn's own record)."""
    actors = set(save.actors) | {"pc"}
    keep = int(table()["keep_days"])
    day = int(now_min) // 1440
    by = {}
    for r in recs or []:
        if r.get("tag") == "v2_times":                   # TIMES · one entry may point at several partners
            for who, ev, tos in _times_events(r, actors):
                by.setdefault(who, []).append((ev, tos))
            continue
        for who, ev, to in events_of(r, actors):
            by.setdefault(who, []).append((ev, [to] if to else []))
    for who, evs in by.items():
        for _ in range(sum(1 for ev, _t in evs if ev == "sex.peak")):    # VOICEPLAY V3 · the scene's own finish count
            try:
                from . import mess as MESS
                MESS.note_peak(save, who, now_min)
            except Exception:
                pass
        c = load(save.db, who)
        for ev, tos in evs:
            for k in ["*"] + list(dict.fromkeys(tos)):
                cell = c.setdefault(ev, {}).setdefault(k, {"t": 0, "d": {}})
                cell["t"] = int(cell.get("t") or 0) + 1
                d = cell.setdefault("d", {})
                d[str(day)] = int(d.get(str(day)) or 0) + 1
                for old in [x for x in d if int(x) < day - keep]:
                    d.pop(old)
        write(_fp(save.db, who), {"c": c, "v": VERSION})
    return {w: [e for e, _t in evs] for w, evs in by.items()}


def count(db, who, ev, to=None, days=None, now_day=None, since_day=None) -> int:
    """How many times `ev` happened to `who` (from `to`, or from anyone) — all time, or within the last `days` days
    (≤ keep_days), or since a story day (0-based)."""
    cell = (load(db, who).get(ev) or {}).get(to or "*") or {}
    if days is None and since_day is None:
        return int(cell.get("t") or 0)
    lo = since_day if since_day is not None else (int(now_day or 0) - int(days) + 1)
    return sum(int(n) for d, n in (cell.get("d") or {}).items() if int(d) >= int(lo))


def keys(db, who) -> list:
    return sorted(load(db, who))
