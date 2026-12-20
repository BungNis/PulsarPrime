"""v2 phase 5 · 5D.1 — personality: Big Five + catalog traits + lines never crossed (แผน NPC มาตรฐาน 5.5 · 9).

    data/npc/persona.json        axes · bands · how each axis weighs each action tag · the trait catalog · lines ·
                                 slow shifts · how personality scales relationship moves (5C) and how fast feelings pass
    World/rules/traits.json      a world's own traits ({"traits": [...]}, same shape) — added to the catalog
    races/<race>.json persona    the race's start values for the five axes (🟡 the race only shifts numbers)
    Actors/<id>/persona.json     {"axes": {open, consc, extra, agree, neuro}, "traits": [ids], "lines": [ids],
                                  "shifted": {axis: total moved so far}}

No file = every axis 50, no trait, no line: a person nobody described is not guessed from their card (the 5B lesson —
"never guess from the body"). The numbers are the machine's; a model reads the traits as words on the card.
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write
from .values import num

DATA = Path(__file__).resolve().parent / "data" / "npc" / "persona.json"
AXES = ("open", "consc", "extra", "agree", "neuro")
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def traits(db=None) -> dict:
    out = {t["id"]: t for t in table()["traits"]}
    if db is not None:
        for t in (read(Path(db) / "World" / "rules" / "traits.json", {}) or {}).get("traits") or []:
            if t.get("id"):
                out[t["id"]] = t
    return out


def _race_axes(race: str) -> dict:
    from .bodies import rules
    tpl = rules().registry.races.get(race or "human") or {}
    return {k: Fraction(v) for k, v in ((tpl.get("persona") or {}).get("axes") or {}).items() if k in AXES}


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "persona.json"


def has(db, aid) -> bool:
    return _fp(db, aid).exists()


def load(db, aid, race: str = "human", face: str = None) -> dict:
    """`face` (CARDSTANDARD C1 · card.face picks it): the axes and the trait words of that face. None/"normal" = what
    every reader read before C1 — a pre-C1 save (axes numbers + a `traits` list) gives the same numbers byte for byte."""
    from . import card as CD
    d = read(_fp(db, aid), {}) or {}
    ax = {k: Fraction(50) for k in AXES}
    ax.update(_race_axes(race))
    for k, v in (d.get("axes") or {}).items():
        if k in AXES:
            ax[k] = max(Fraction(0), min(Fraction(100), num(v)))
    for k, v in {**CD.base_shift(db, aid)}.items():             # a card written as faces, no author numbers: the words move the race base
        if k in AXES:
            ax[k] = max(Fraction(0), min(Fraction(100), ax[k] + v))
    for k, v in CD.face_shift(db, aid, face).items():           # another face: only the difference from normal
        if k in AXES:
            ax[k] = max(Fraction(0), min(Fraction(100), ax[k] + v))
    fw = CD._face_of(d, face) if face and face != "normal" else None
    words = (fw or CD._face_of(d, "normal") or {}).get("traits") or []
    from . import unlock as UL
    for k, m in UL.mods_all(db, aid, "persona.").items():      # UNLK3 · an unlock holds an axis inside its floor/cap
        if k in ax:
            ax[k] = UL.held(m, ax[k])
    known = traits(db)
    # MKUL MK3d · a mark / an unlock that is on may add or take away a trait or a line (read live — never written here)
    allw = UL.list_now(db, aid, "persona.traits", words, face=face or "normal")
    tr = [t for t in allw if t in known]                         # numbers read the catalog words only
    free = [t for t in allw if t not in known and t not in words]   # MARKCARD 12-07 · an author's own word: card/Narrator only
    lines = list(d.get("lines") or []) + [l for t in tr for l in (known.get(t) or {}).get("lines") or []]
    return {"axes": ax, "traits": tr, "free": free,
            "lines": list(dict.fromkeys(UL.list_now(db, aid, "persona.lines", lines))),
            "shifted": {k: num(v) for k, v in (d.get("shifted") or {}).items()}, "_known": known}


def _axis_mult(ax: dict, k_by_axis: dict) -> Fraction:
    m = Fraction(1)
    for axis, k in (k_by_axis or {}).items():
        if axis in AXES:
            m += num(k) * (ax[axis] - 50) / 50
    return m


def mult(p: dict, tags) -> Fraction:
    """The personality's weight on an action with these tags: Big Five per tag (persona.json tag_axes) × every trait's
    own multiplier for the tag. Never below the floor — a shy person still talks when spoken to."""
    t = table()["tag_axes"]
    floor = num(t["floor"])
    m = Fraction(1)
    for tag in tags or ():
        m *= max(floor, _axis_mult(p["axes"], t.get(tag)))
        for tid in p["traits"]:
            x = (p["_known"].get(tid) or {}).get("mult", {}).get(tag)
            if x is not None:
                m *= num(x)
    return max(floor, min(num(t.get("ceil", 1000)), m))


def crosses(p: dict, tags) -> list:
    """The person's lines an action with these tags would cross (5.5 · values = a menu filter)."""
    return [l for l in p["lines"] if l in set(tags or ())]


def rel_scale(p: dict, axis: str) -> Fraction:
    """5C 'personality scales the effect': how much a relationship event moves THIS person's `axis`."""
    t = table()["rel_axes"]
    if axis not in t:
        return Fraction(1)
    return max(num(t["lo"]), min(num(t["hi"]), _axis_mult(p["axes"], t[axis])))


def volatility(p: dict) -> Fraction:
    """5C.3 · how fast this person's feelings pass (× emotions.json fade) — neuroticism, then trait words."""
    t = table()["volatility"]
    v = num(t["base"]) + p["axes"]["neuro"] / 100 * num(t["per"])
    for tid in p["traits"]:
        x = (p["_known"].get(tid) or {}).get("volatility")
        if x is not None:
            v *= num(x)
    return v


def band(v) -> str:
    out = ""
    for lo, w in table()["bands"]:
        if num(v) >= lo:
            out = w
    return out


def words(p: dict) -> str:
    """'ขี้อาย·ขยัน · เปิดตัวต่ำ·รับผิดชอบสูง' — the traits, then the axes that stand out (outside 'กลาง ๆ').
    Stable (it moves only by a big event), so it rides on the card in the cached layer."""
    tr = [p["_known"][t]["th"] for t in p["traits"] if t in p["_known"]]
    mid = table()["bands"][2][1]
    ax = [f"{table()['axes'][a]['th']}{band(p['axes'][a])}" for a in AXES if band(p["axes"][a]) != mid]
    return " · ".join(x for x in ("·".join(tr), "·".join(ax)) if x)


def set_axis(db, aid, axis: str, v) -> Fraction:
    """UNLK3 · an unlock's push/set on one axis (kept apart in `shifted` like a slow shift, so it is seen as one) → the old."""
    from .values import dump_num
    d = read(_fp(db, aid), {}) or {}
    old = num((d.get("axes") or {}).get(axis, 50))
    new = max(Fraction(0), min(Fraction(100), num(v)))
    sh = dict(d.get("shifted") or {})
    sh[axis] = dump_num(num(sh.get(axis, 0)) + (new - old))
    write(_fp(db, aid), dict(d, axes=dict(d.get("axes") or {}, **{axis: dump_num(new)}), shifted=sh))
    return old


def shift(db, aid, ev_id: str, race: str = "human") -> dict:
    """A big event slowly moves who they are (9 · บุคลิกเปลี่ยนช้ามาก): the event's steps, never past `cap` in total
    from what the author set. Only a person with a persona file shifts (no file = not described, not guessed)."""
    if not has(db, aid):
        return {}
    steps = (table()["shifts"]["events"].get(ev_id) or {})
    if not steps:
        return {}
    d = read(_fp(db, aid), {}) or {}
    p = load(db, aid, race)
    cap = Fraction(table()["shifts"]["cap"])
    moved = {}
    shifted = dict(p["shifted"])
    axes = {k: num(v) for k, v in (d.get("axes") or {}).items()}
    from . import unlock as UL
    um = UL.mods_all(db, aid, "persona.")                # UNLK3 · an unlock: the slow shift × its speed (by direction)
    for axis, step in steps.items():
        tot = shifted.get(axis, Fraction(0))
        s = max(-cap - tot, min(cap - tot, UL.scaled(um.get(axis), num(step))))
        if s:
            base = axes.get(axis, p["axes"][axis])
            new = max(Fraction(0), min(Fraction(100), base + s))
            if new != base:
                axes[axis] = new
                shifted[axis] = tot + (new - base)
                moved[axis] = new - base
    if moved:
        from .values import dump_num
        write(_fp(db, aid), dict(d, axes={k: dump_num(v) for k, v in axes.items()},
                                 shifted={k: dump_num(v) for k, v in shifted.items()}))
    return moved
