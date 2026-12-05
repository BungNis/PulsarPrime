"""v2 phase 6 · 6D.2 — the law: what is a crime where, who saw it, and when the holder of the place comes to know.

    data/world/law.json + World/rules/law.json    the crimes (catalog) · each faction's book · enforcement per place
    World/law/crimes.json                         {crimes: [{id, act, by, to, place, ruler, sev, enforce, fact, t_min,
                                                  turn, reported}]} — one row per crime, `reported` once the ruler knew

A crime is a FACT (phase 5 knowledge): everyone here and awake saw it, big news travels the social graph by itself.
The law does not invent a messenger: the ruling faction "knows" the moment one of its own people holds the fact (a
guard saw it · the rumour reached the watch two days later) — then the bounty and the reputation move, once.

Where the law applies is the map's LIVE holder (atlas.owner_of): seize the town and its streets keep the new holder's
book from the next crime on (6D gate). No holder (the wilds) = no one to report to — the fact still travels.
"""
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC
from .values import num
from . import rulebook as RB
from . import factions as F


def table(db=None) -> dict:
    return RB.get(db, "law")


def _fp(db):
    return Path(db) / "World" / "law" / "crimes.json"


def crimes(db) -> list:
    return list((read(_fp(db), {}) or {}).get("crimes") or [])


def _save(db, rows):
    write(_fp(db), {"crimes": rows})


def ruler_of(save, place):
    """The faction that holds `place` now (the map's live owner, when it is a faction)."""
    from .atlas import owner_of
    o = owner_of(save, place) if place else None
    return o if o and F.get(save.db, o) else None


def book(save, ruler) -> dict:
    """{crime: severity | "legal"} under this holder: the catalog's severities, the holder's own book over them."""
    t = table(save.db)
    out = {c: x["sev"] for c, x in t["crimes"].items()}
    out.update((t.get("books") or {}).get(ruler) or {})
    return out


def enforce(save, place) -> Fraction:
    """How hard the law bites here: the place's own `enforce` (inherited up the tree), else its tags, else default ·
    0 where nobody holds the place."""
    from .atlas import inherit, chain
    t = table(save.db)["enforce"]
    if not ruler_of(save, place):
        return num(t["no_ruler"])
    v = inherit(save, place, "enforce")
    if v is not None:
        return num(v)
    for q in chain(save, place):
        for tag in (save.places.get(q) or {}).get("tags") or []:
            if tag in t["tags"]:
                return num(t["tags"][tag])
    return num(t["default"])


def severity(save, act, place):
    """(ruler, sev) — sev None = not a crime here (legal under this holder, or nobody holds the place)."""
    r = ruler_of(save, place)
    if not r:
        return None, None
    s = book(save, r).get(act)
    if s is None or s == "legal":
        return r, None
    return r, int(s)


def known_act(db, act) -> bool:
    return act in table(db)["crimes"]


def first_meet(db, act, th, turn) -> bool:
    """③ · a deed the catalog does not name, judged a crime by the AI → the machine writes it down and locks it (src
    play — the author reviews and may change or drop it: 4.4). The same deed later = the same rule."""
    if known_act(db, act):
        return False
    return RB.lock(db, "law", f"crimes.{act}", {"th": str(th or act)[:40], "sev": int(table(db)["unknown_sev"])},
                   by="play", turn=turn, why="เจอครั้งแรกระหว่างเล่น")


def commit(save, act, by, to, place, t_min, turn, *, seen_by, asleep=(), record=None) -> dict:
    """A crime happened: a fact everyone in `seen_by` (awake) saw, and a row in the ledger. → the row."""
    from . import knows as KN
    t = table(save.db)
    th = (t["crimes"].get(act) or {}).get("th", act)
    ruler, sev = severity(save, act, place)
    who = save.name(by)
    what = f"{who}{th}" + (f"ต่อ{save.name(to)}" if to and to in save.actors or to == PC else "")
    f = KN.add_fact(save.db, f"crime:{act}", [by] + ([to] if to else []), what, "big", t_min, turn)
    KN.witness(save, f, [by] + list(seen_by), t_min, asleep=set(asleep) - {by})
    rows = crimes(save.db)
    row = {"id": f"c{len(rows) + 1}", "act": act, "by": by, "to": to, "place": place, "ruler": ruler,
           "sev": sev, "enforce": str(enforce(save, place)), "fact": f["id"], "t_min": int(t_min), "turn": int(turn),
           "reported": False}
    rows.append(row)
    _save(save.db, rows)
    if record:
        record({"tag": "v2_crime", "turn": turn, **{k: row[k] for k in ("id", "act", "by", "to", "place", "ruler", "sev")}})
    return row


def sync(save, t_min, turn, record=None) -> list:
    """Every crime the ruling faction has come to know since: one of its people holds the fact → bounty (sev ×
    bounty_per_sev × enforce) and reputation (sev × rep_per_sev), once. → the rows reported now."""
    from . import knows as KN
    rows = crimes(save.db)
    t = table(save.db)
    done = []
    for r in rows:
        if r["reported"] or not r.get("ruler") or not r.get("sev"):
            continue
        knowers = [m for m in F.members(save, r["ruler"]) if r["fact"] in KN.lines(save.db, m) and m != r["by"]]
        if not knowers:
            continue
        r["reported"] = {"by": knowers[0], "t_min": int(t_min)}
        add = int(num(r["sev"]) * int(t["bounty_per_sev"]) * num(r["enforce"]))
        if add:
            F.set_bounty(save.db, r["ruler"], r["by"], F.bounty(save.db, r["ruler"], r["by"]) + add)
        F.move_rep(save.db, r["ruler"], r["by"], int(r["sev"]) * int(t["rep_per_sev"]))
        done.append(r)
        if record:
            record({"tag": "v2_crime_reported", "turn": turn, "id": r["id"], "ruler": r["ruler"], "by": r["by"],
                    "via": knowers[0], "bounty": F.bounty(save.db, r["ruler"], r["by"])})
    if done:
        _save(save.db, rows)
    return done


def pay(save, fid, aid, led, why="fine") -> int:
    """`aid` pays what they owe `fid` (as much as they hold) → paid. Into the faction's treasury when it keeps one."""
    from .items import economy
    owe = F.bounty(save.db, fid, aid)
    have = led.money(aid)
    n = min(owe, have)
    if n <= 0:
        return 0
    led.consume(aid, economy()["money"]["id"], n, why=why)
    F.set_bounty(save.db, fid, aid, owe - n)
    from . import realm as RM
    RM.add_to(save, "faction", fid, "faction.treasury", n)
    return n


def pardon(save, fid, aid) -> int:
    owe = F.bounty(save.db, fid, aid)
    F.set_bounty(save.db, fid, aid, 0)
    return owe


def can_pardon(save, who, fid) -> bool:
    return F.of(save, who) == fid and (save.actors.get(who) or {}).get("rank") in table(save.db)["pardon_ranks"]


def pc_crimes_known_by(save, people) -> dict:
    """{person: [crime acts]} — who here holds a crime of the PC's (the guard who will recognise them)."""
    from . import knows as KN
    out = {}
    mine = [r for r in crimes(save.db) if r["by"] == PC]
    for a in people:
        if a == PC:
            continue
        ln = KN.lines(save.db, a)
        acts = [r["act"] for r in mine if r["fact"] in ln]
        if acts:
            out[a] = list(dict.fromkeys(acts))
    return out


def auditor_line(save, here, present) -> str:
    """[LAW] for the Auditor: who holds here and how hard they enforce · what is a crime here (and legal) · whom the PC
    is wanted by · who here knows a crime of the PC's."""
    t = table(save.db)
    r = ruler_of(save, here)
    bits = []
    if r:
        b = book(save, r)
        crimes_here = [f"{c}({t['crimes'].get(c, {}).get('th', c)})={s}" for c, s in b.items() if s != "legal"]
        legal = [c for c, s in b.items() if s == "legal"]
        bits.append(f"here the law is {r}'s (enforce ×{enforce(save, here)}): " + ", ".join(crimes_here)
                    + (f" · legal here: {', '.join(legal)}" if legal else ""))
    else:
        bits.append("nobody holds this place: no one to report a crime to (people still talk)")
    w = F.wanted(save.db, PC)
    if w:
        from .items import money_words
        bits.append("the PC is WANTED by " + ", ".join(f"{f} (bounty {money_words(save.db, n)})" for f, n in w.items()))
    k = pc_crimes_known_by(save, present)
    if k:
        bits.append("here, who knows a crime of the PC's: " + ", ".join(f"{a} ({'/'.join(x)})" for a, x in k.items()))
    return "[LAW] " + " · ".join(bits)
