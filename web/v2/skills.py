"""v2 phase 4 · skills, the roll, XP, rust (docs/plans/v2 เฟส 4 · ของ + ทักษะ 4.5-4.7).

    data/skills/skills.json        categories · word ladder · difficulty · curve · XP · rust — every number
    Actors/<id>/skills.json        {"skills": {id: {name, cat, lvl, bank, peak, last_min, day}}, "cats": {cat: {xp, lvl, bank}}}

A skill belongs to the IDENTITY (5.2 ข้อ 8: it travels with the person) and the BODY is its ceiling: the level
used in a roll is level × the weakest body function the skill's category needs / 100 (a lost hand still
knows how — it just does it badly).

Why skills are not rows in the reason graph (plan 4.7 said they would be): a world names its own skills
during play, so there is no fixed value id to hang a row on. Every number is still data, mutated one at a
time by tests/v2/skills_test.py, and the parts that ARE fixed values (the muscle a fight trains) go
through the graph (event `skill.trained` → day.trained → muscle.gain).

Rust is derived, never walked: the level a skill shows NOW is its stored level minus whole idle weeks,
never below half its peak — computed on read, written only when the skill is used again. Reading it daily
or after a year gives the same answer (the catch-up rule of phase 1).

The die is hashed from the ACTION, not the words (plan 8.4): (seed, turn, actor, skill, diff, target).
Undo and type the same attempt differently → the same result; change the skill, the target or the tool →
a new roll.
"""
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path

from .scene import read, write
from .values import num, dump_num

DATA = Path(__file__).resolve().parent / "data"
_CACHE = {}


def table() -> dict:
    if "t" not in _CACHE:
        _CACHE["t"] = json.loads((DATA / "skills" / "skills.json").read_text(encoding="utf-8"))
    return _CACHE["t"]


# ── the sheet ──────────────────────────────────────────────────────────────────────────────────
def _fp(db, aid):
    return Path(db) / "Actors" / aid / "skills.json"


def load(db, aid) -> dict:
    d = read(_fp(db, aid), None) or {}
    sk = {}
    for sid, e in (d.get("skills") or {}).items():
        sk[sid] = dict(e, bank=num(e.get("bank", 0)))
    cats = {c: _cat_in(e) for c, e in (d.get("cats") or {}).items()}
    return {"skills": sk, "cats": cats}


def _cat_in(e: dict) -> dict:
    """A category as stored. 10-24 (ชนบท T22 · KeyError 'lvl' killed the turn twice): an authored sheet can carry only
    {"xp": 250}. Its level is 0 — like a category never met (cat_entry's default) — and NOT climbed from that xp: read
    with _gain it would be level 78, a new skill starting at 23 beside the PC's authored 1-3."""
    return dict(e, bank=num(e.get("bank", 0)), xp=num(e.get("xp", 0)), lvl=int(e.get("lvl", 0)))


def save(db, aid, sheet: dict):
    def enc(e):
        return {k: (dump_num(v) if isinstance(v, Fraction) else v) for k, v in e.items()}
    write(_fp(db, aid), {"skills": {s: enc(e) for s, e in sorted(sheet["skills"].items())},
                         "cats": {c: enc(e) for c, e in sorted(sheet["cats"].items())}})


# ── words ───────────────────────────────────────────────────────────────────────────────────────
def band(lvl) -> str:
    w = ""
    for thr, word in table()["bands"]:
        if int(lvl) >= thr:
            w = word
    return w


def next_band(lvl):
    for thr, word in table()["bands"]:
        if int(lvl) < thr:
            return thr, word
    return None, None


def manner(lvl) -> str:
    return table()["manner"].get(band(lvl), table()["manner"][""])


# ── levels: the pool (v1 POOL_SHAPE — each quarter of the way to the top costs double) ─────────
def point_cost(lvl: int) -> int:
    t = table()
    shape, top = t["xp"]["pool_shape"], int(t["max"])
    q = Fraction(top, len(shape))
    return shape[max(0, min(len(shape) - 1, int(Fraction(int(lvl)) / q)))]


def _gain(entry: dict, xp: Fraction):
    top = int(table()["max"])
    lvl, bank = int(entry.get("lvl", 0)), num(entry.get("bank", 0)) + num(xp)
    while lvl < top and bank >= point_cost(lvl):
        bank -= point_cost(lvl)
        lvl += 1
    if lvl >= top:
        bank = Fraction(0)
    entry["lvl"], entry["bank"] = lvl, bank


def rusted(entry: dict, now_min: int) -> int:
    """The level as of now: −per_weeks per whole idle week, never below ⌈peak × floor_of_peak⌉ (and never
    raised by it — a seeded level under that floor stays where it is)."""
    t = table()
    lvl, last = int(entry.get("lvl", 0)), entry.get("last_min")
    if last is None:
        return lvl
    weeks = max(0, int(now_min) - int(last)) // int(t["week_min"])
    drop = weeks * int(t["rust"]["per_weeks"])
    floor = math.ceil(Fraction(int(entry.get("peak", lvl))) * Fraction(str(t["rust"]["floor_of_peak"])))
    return max(min(lvl, floor), lvl - drop)


def cat_entry(sheet, cat):
    return sheet["cats"].setdefault(cat, {"xp": Fraction(0), "lvl": 0, "bank": Fraction(0)})


def ensure(sheet: dict, sid: str, *, name: str = None, cat: str = None) -> dict:
    """A skill the person does not have yet starts at 0 + what their category already knows (4.7)."""
    if sid in sheet["skills"]:
        return sheet["skills"][sid]
    t = table()
    cat = cat if cat in t["cats"] else None
    start = int(Fraction(cat_entry(sheet, cat)["lvl"]) * Fraction(str(t["cat_new_start"]))) if cat else 0
    e = {"name": name or sid, "cat": cat, "lvl": start, "bank": Fraction(0), "peak": start}
    sheet["skills"][sid] = e
    return e


def seed(sheet: dict, sid: str, name: str, cat: str, lvl: int):
    """The author's starting level — capped at seed_ceil: the top word is earned in play only (v1 rule)."""
    e = ensure(sheet, sid, name=name, cat=cat)
    e["lvl"] = e["peak"] = max(0, min(int(lvl), int(table()["seed_ceil"])))
    return e


# ── the roll ────────────────────────────────────────────────────────────────────────────────────
def diff_num(diff: str) -> int:
    return int(table()["diff"][diff])


def chance(value, diff) -> Fraction:
    """P(success) = logistic((value − difficulty) / scale), clamped to [min_pct, max_pct] — as a Fraction of 1
    rounded to 1/10000 so it serialises and compares exactly."""
    c = table()["curve"]
    x = (float(value) - float(diff if isinstance(diff, (int, float, Fraction)) else diff_num(diff))) / float(c["scale"])
    p = 1.0 / (1.0 + math.exp(-x))
    p = min(max(p, c["min_pct"] / 100.0), c["max_pct"] / 100.0)
    return Fraction(round(p * 10000), 10000)


def die(seed: str, turn: int, actor: str, sid: str, diff: str, target: str = "") -> Fraction:
    h = hashlib.sha256(f"{seed}|{turn}|{actor}|{sid}|{diff}|{target or ''}".encode("utf-8")).digest()
    return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)


def grade(u: Fraction, p: Fraction) -> str:
    g = table()["grades"]
    if u < p:
        return "crit_ok" if u < p * Fraction(str(g["crit_ok_share"])) else "ok"
    return "crit_fail" if u >= 1 - (1 - p) * Fraction(str(g["crit_fail_share"])) else "fail"


def func_cap(cat: str, caps: dict) -> Fraction:
    """The weakest body function this category needs, 0-100 (an alias = the mean of its sides)."""
    t = table()
    funcs = (t["cats"].get(cat) or {}).get("funcs") or []
    vals = []
    for f in funcs:
        sides = t["func_alias"].get(f, [f])
        got = [num(caps[s]) for s in sides if s in caps]
        if got:
            vals.append(sum(got, Fraction(0)) / len(got))
    return min(vals) if vals else Fraction(100)


def value(entry: dict, now_min: int, *, caps: dict = None, pain=0, mind=None, tool: str = None, needs_tool=False) -> tuple:
    """→ (the number the roll uses, [(why, ±)]) — level after rust × the body ceiling + modifiers (4.6)."""
    t, m = table(), table()["mods"]
    lvl = rusted(entry, now_min) if entry else int(t["untrained"])
    parts = [("lvl", lvl)]
    cap = func_cap((entry or {}).get("cat"), caps or {})
    v = Fraction(lvl) * cap / 100
    if cap < 100:
        parts.append(("body", float(v - lvl)))
    if pain:
        d = num(pain) * Fraction(str(m["pain_per"]))
        v += d
        parts.append(("pain", float(d)))
    if mind is not None:                                # the lowest threshold the mind is under wins
        hit = next((d for thr, d in sorted(m["mind"]) if num(mind) < thr), 0)
        if hit:
            v += hit
            parts.append(("mind", hit))
    if tool == "good":
        v += m["tool_good"]
        parts.append(("tool", m["tool_good"]))
    elif tool is None and needs_tool:
        v += m["no_tool"]
        parts.append(("no_tool", m["no_tool"]))
    return v, parts


# ── XP (4.7) ────────────────────────────────────────────────────────────────────────────────────
def award(sheet: dict, sid: str, diff: str, grade_: str, now_min: int, *, rate=1) -> dict:
    """XP to the skill AND its category, always. → {xp, from, to, band_from, band_to, cat_to}."""
    t = table()
    e = sheet["skills"][sid]
    day = int(now_min) // 1440
    d = e.get("day") or [day, 0]
    uses = d[1] if d[0] == day else 0
    fresh = t["xp"]["fresh"][min(uses, len(t["xp"]["fresh"]) - 1)]
    ce = cat_entry(sheet, e["cat"]) if e.get("cat") else None
    learn = 1 + Fraction(ce["lvl"]) * Fraction(str(t["cat_learn_per"])) if ce else Fraction(1)
    xp = (Fraction(t["xp"]["base"][diff]) * Fraction(str(t["xp"]["grade"][grade_])) * Fraction(str(fresh))
          * Fraction(str(t["xp"]["scale"])) * num(rate) * learn)
    before = rusted(e, now_min)
    e["lvl"] = before                                   # rust becomes real only when the skill is used again
    _gain(e, xp)
    e["peak"] = max(int(e.get("peak", 0)), e["lvl"])
    e["last_min"], e["day"] = int(now_min), [day, uses + 1]
    if ce is not None:
        ce["xp"] = num(ce["xp"]) + xp
        _gain(ce, xp)
    return {"xp": xp, "from": before, "to": e["lvl"], "band_from": band(before), "band_to": band(e["lvl"]),
            "cat_to": ce["lvl"] if ce else None}


def base_stats(db, aid, race: str = "human") -> dict:
    """4.7 · the six base values: the race's starting mods + 1 per base_per_cat_xp of XP in the categories
    that feed each one. Derived from the sheet, never stored (rule ④)."""
    from .bodies import rules
    t = table()
    out = dict(((rules().registry.races.get(race) or {}).get("life") or {}).get("base_mods") or {})
    sheet = load(db, aid)
    for cat, ce in sheet["cats"].items():
        b = (t["cats"].get(cat) or {}).get("base")
        if b:
            out[b] = int(out.get(b, 0)) + int(num(ce.get("xp", 0)) // int(t["base_per_cat_xp"]))
    return out


def words(sheet: dict, now_min: int) -> list:
    """[(id, name, word, cat_th)] for the Auditor (layer B). The Narrator never gets this list (13.2)."""
    t = table()
    out = []
    for sid, e in sorted(sheet["skills"].items()):
        out.append((sid, e.get("name") or sid, band(rusted(e, now_min)) or "ยังไม่เป็น",
                    (t["cats"].get(e.get("cat")) or {}).get("th", "")))
    return out
