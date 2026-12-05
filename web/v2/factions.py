"""v2 phase 6 · 6D.2 — factions: who they are, how they stand with each other, and how the PC stands with each.

    World/factions/<id>/faction.json   {id, name, kind, about, relations: {other id: -100..100}, ranks: [..], pardon: [ranks]}
                                       — the author's card, never written in play
    World/factions/<id>/standing.json  {rep: {actor: n}, bounty: {actor: n}} — written only when one changes
    World/factions/<id>/state.json     the faction's own values (power · treasury … — realm.py)
    Actors/<id>/identity.json          "faction" + "rank" on a person's card = membership (no second list to go stale)

What a faction HOLDS is never stored here: the map's live owner (atlas.owner_of) is the one answer — a seized town is
the new holder's at once, its law and its taxes with it (6D gate).
"""
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC
from .values import num
from . import rulebook as RB


def table(db=None) -> dict:
    return RB.get(db, "faction")


def _dir(db):
    return Path(db) / "World" / "factions"


def all_(db) -> dict:
    """{id: card} for every faction the world declares."""
    out = {}
    d = _dir(db)
    for fp in sorted(d.glob("*/faction.json")) if d.is_dir() else []:
        c = read(fp, {}) or {}
        out[c.get("id") or fp.parent.name] = c
    return out


def get(db, fid):
    return all_(db).get(fid) if fid else None


def name_of(save, oid) -> str:
    """A holder's name — a faction's, else a person's, else the id."""
    c = get(save.db, oid)
    return c.get("name", oid) if c else save.name(oid)


def of(save, aid):
    """The faction a person belongs to (their card), else None."""
    f = (save.actors.get(aid) or {}).get("faction")
    from .unlock import latest
    e = latest(save.db, aid, "faction")                # UNLK2 U3 · an unlock that is on moved them to another side
    f = e["id"] if e else f
    return f if f and get(save.db, f) else None


def of_db(db, aid):
    """The same as `of`, from the card on disk — for code that holds only the folder (rel.meet · prices)."""
    if not aid or aid == PC or str(aid).startswith("place:"):
        return None
    c = read(Path(db) / "Actors" / aid / "identity.json", {}) or {}
    f = c.get("faction")
    from .unlock import latest
    e = latest(db, aid, "faction")                     # UNLK2 U3
    f = e["id"] if e else f
    return f if f and get(db, f) else None


def members(save, fid) -> list:
    return [a for a, c in save.actors.items() if (c or {}).get("faction") == fid]


def relation(db, a, b) -> Fraction:
    """How faction a stands toward b (-100..100, 0 = never said). Symmetric unless a world says each side."""
    if not a or not b or a == b:
        return Fraction(0)
    ca, cb = get(db, a) or {}, get(db, b) or {}
    r = (ca.get("relations") or {}).get(b)
    if r is None:
        r = (cb.get("relations") or {}).get(a)
    return num(r or 0)


def _band(rows, v):
    word = rows[0][1]
    for thr, w in rows:
        if num(v) >= num(thr):
            word = w
    return word


def relation_word(db, a, b) -> str:
    return _band(table(db)["relation_words"], relation(db, a, b))


# ── standing: reputation + bounty, per faction ──────────────────────────────────────────────────
def _sfp(db, fid):
    return _dir(db) / fid / "standing.json"


def standing(db, fid) -> dict:
    d = read(_sfp(db, fid), {}) or {}
    return {"rep": {k: num(v) for k, v in (d.get("rep") or {}).items()},
            "bounty": {k: int(v) for k, v in (d.get("bounty") or {}).items()}}


def _save_standing(db, fid, st):
    from .values import dump_num
    write(_sfp(db, fid), {"rep": {k: dump_num(v) for k, v in sorted(st["rep"].items()) if v},
                          "bounty": {k: int(v) for k, v in sorted(st["bounty"].items()) if v}})


def rep(db, fid, aid=PC) -> Fraction:
    from . import unlock as UL                           # UNLK3 · an unlock holds it inside a floor/cap (read live)
    return UL.held(UL.mods(db, aid, None, f"faction.{fid}.rep"), standing(db, fid)["rep"].get(aid, Fraction(0)))


def rep_word(db, fid, aid=PC) -> str:
    return _band(table(db)["rep_words"], rep(db, fid, aid))


def move_rep(db, fid, aid, d) -> Fraction:
    """Reputation moves (clamped) → the new value. Nothing written when it does not change."""
    if not get(db, fid):
        return Fraction(0)
    lo, hi = (num(x) for x in table(db)["rep_range"])
    st = standing(db, fid)
    old = st["rep"].get(aid, Fraction(0))
    from . import unlock as UL                           # UNLK3 · × an unlock's speed by direction · inside its floor/cap
    m = UL.mods(db, aid, None, f"faction.{fid}.rep")
    new = max(lo, min(hi, UL.held(m, old + UL.scaled(m, num(d)))))
    if new != old:
        st["rep"][aid] = new
        _save_standing(db, fid, st)
    return new


def bounty(db, fid, aid=PC) -> int:
    return standing(db, fid)["bounty"].get(aid, 0)


def set_bounty(db, fid, aid, n: int):
    st = standing(db, fid)
    if st["bounty"].get(aid, 0) != int(n):
        st["bounty"][aid] = max(0, int(n))
        _save_standing(db, fid, st)


def wanted(db, aid=PC) -> dict:
    """{faction: bounty} for every faction that wants `aid`."""
    return {f: b for f in all_(db) if (b := bounty(db, f, aid)) > 0}


# ── what standing does elsewhere ───────────────────────────────────────────────────────────────
def first_meet_bias(db, a, b) -> dict:
    """5C · a stranger's first feelings carry their faction's view: faction ↔ faction relation for two members ·
    the faction's reputation of the PC when b is the PC. → {axis: delta} (empty = no faction in it)."""
    fa = of_db(db, a)
    if not fa:
        return {}
    t = table(db)
    out = {}
    if b == PC:
        r = rep(db, fa, PC)
        for ax, k in t["rel_from_rep"].items():
            out[ax] = r * num(k)
    else:
        fb = of_db(db, b)
        if fb and fb != fa:
            r = relation(db, fa, fb)
            for ax, k in t["rel_from_relation"].items():
                out[ax] = r * num(k)
    return {k: v for k, v in out.items() if v}


def price_mult(db, seller, buyer) -> Fraction:
    """4.4 · the seller's faction's view of the buyer moves the price: −1/500 per point of reputation, within
    −10% … +30% (a hated name pays more) — only a seller who belongs to a faction."""
    f = of_db(db, seller)
    if not f or buyer == seller:
        return Fraction(1)
    t = table(db)["price_from_rep"]
    x = -rep(db, f, buyer) * num(t["per_point"])
    return Fraction(1) + max(-num(t["max_discount"]), min(num(t["max_surcharge"]), x))
