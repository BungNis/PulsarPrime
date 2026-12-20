"""v2 phase 6 · 6D.4 — population: a town is a number and its shares, never a list of people (แผนมาตรฐานโลก 4).

    data/presets/settlements.json            templates per kind of settlement · rates · checks · words (World/rules/population.json)
    World/places/<id>/pop.json               {template, age: {child, adult, elder}, shares: {job|wealth|race: {k: "a/b"}},
                                              carry: {…: "a/b"}, last: {births, deaths, moved_in, moved_out, month}}

The age counts are the truth; the total is their sum (derived, never stored — spine_day_derive). Jobs, wealth and race
are SHARES of whoever lives there, multiplied when asked (trade 12% × 120,000 ≈ 14,400).

The month (realm.py calls `month_step` at each month boundary of the world's calendar): births · deaths by age group ·
growing up · leaving when pushed (hunger · unrest · war) along the roads to a town that pulls. Exact: every count is
an integer and the part of a person a month leaves over is kept as a Fraction in `carry` — so a year stepped month by
month IS a year caught up later, and a town of 10⁹ costs what a village does (the same dozen multiplications).

People are made when looked at (4.2): `crowd` draws who is around a public place from the town's shares with
hash(seed, place, slot) — come back tomorrow and the same slot is the same face; a hungry town draws thin people.
"""
import hashlib
from fractions import Fraction
from pathlib import Path

from .scene import read, write
from .values import num, dump_num
from . import rulebook as RB

AGES = ("child", "adult", "elder")


def table(db=None) -> dict:
    return RB.get(db, "population")


def _fp(db, pid):
    return Path(db) / "World" / "places" / pid / "pop.json"


def load(db, pid):
    d = read(_fp(db, pid), None)
    if d is None:
        return None
    return {"template": d.get("template"), "age": {a: int((d.get("age") or {}).get(a, 0)) for a in AGES},
            "shares": {k: {x: num(v) for x, v in (s or {}).items()} for k, s in (d.get("shares") or {}).items()},
            "carry": {k: num(v) for k, v in (d.get("carry") or {}).items()}, "last": dict(d.get("last") or {})}


def save(db, pid, pop):
    write(_fp(db, pid), {"template": pop["template"], "age": {a: int(pop["age"][a]) for a in AGES},
                         "shares": {k: {x: dump_num(v) for x, v in sorted(s.items())} for k, s in sorted(pop["shares"].items())},
                         "carry": {k: dump_num(v) for k, v in sorted(pop["carry"].items()) if v},
                         "last": pop.get("last") or {}})


def total(pop) -> int:
    return sum(int(pop["age"][a]) for a in AGES)


def settlements(save_) -> list:
    """Places that keep a population (have a pop.json) — the place owners of realm.py."""
    d = Path(save_.db) / "World" / "places"
    return sorted(p for p in save_.places if (d / p / "pop.json").exists())


def settlement_of(save_, pid):
    """The nearest place up the tree (itself first) that keeps a population."""
    from .atlas import chain
    have = set(settlements(save_))
    return next((q for q in chain(save_, pid) if q in have), None)


def _split(n: int, shares: dict) -> dict:
    """n people by shares, whole people, summing to n exactly (largest remainder, ties by key)."""
    tot = sum(shares.values()) or Fraction(1)
    raw = {k: Fraction(n) * v / tot for k, v in shares.items()}
    out = {k: int(v) for k, v in raw.items()}
    left = n - sum(out.values())
    for k in sorted(raw, key=lambda k: (-(raw[k] - int(raw[k])), k))[:left]:
        out[k] += 1
    return out


def make(db, template: str, n: int, shares: dict = None) -> dict:
    """A new town of n people on a template (the author's numbers: Wingman /ประชากร, phase 8)."""
    t = table(db)["templates"][template]
    pop = {"template": template, "age": _split(int(n), {a: num(t["age"][a]) for a in AGES}),
           "shares": {k: {x: num(v) for x, v in s.items()} for k, s in (shares or {}).items()}, "carry": {}, "last": {}}
    return pop


def shares_of(db, pop, key: str, chain=None) -> dict:
    """job · wealth · race shares: the town's own over its template's (race default: everyone human).
    NR · R3: with `chain` (the place and the places it sits in) a race the world has not met (contact unknown/rumor)
    is taken out of the race shares unless this is its home; the rest renormalise (nothing left = human)."""
    t = table(db)["templates"].get(pop["template"]) or {}
    base = {x: num(v) for x, v in (t.get(key) or ({"human": 1} if key == "race" else {})).items()}
    sh = pop["shares"].get(key) or base
    if key == "race" and chain is not None:
        from . import races as RACES
        gone = RACES.hidden(db, chain)
        if gone & set(sh):
            sh = {k: v for k, v in sh.items() if k not in gone}
            if sum(sh.values()) <= 0:
                sh = {"human": Fraction(1)}
            else:
                tot = sum(sh.values())
                sh = {k: v / tot for k, v in sh.items()}
    return sh


def count(db, pop, key: str, val: str) -> int:
    """How many: adults with that job / everyone of that wealth or race (the machine multiplies, 4.1)."""
    sh = shares_of(db, pop, key)
    base = pop["age"]["adult"] if key == "job" else total(pop)
    return _split(base, sh).get(val, 0)


# ── the month ──────────────────────────────────────────────────────────────────────────────────
def _take(pop, key, x):
    """floor(x + carry) people; the rest of a person carries to next month."""
    v = x + pop["carry"].get(key, Fraction(0))
    n = int(v)                                     # v ≥ 0 always (rates and counts are non-negative)
    pop["carry"][key] = v - n
    return n


def push(db, cond: dict) -> bool:
    p = table(db)["rates"]["push"]
    return (cond.get("food") is not None and num(cond["food"]) <= num(p["food_le"])) \
        or (cond.get("unrest") is not None and num(cond["unrest"]) >= num(p["unrest_ge"])) \
        or (cond.get("tension") is not None and num(cond["tension"]) >= num(p["tension_ge"]))


def month_step(db, pop: dict, cond: dict) -> dict:
    """One month (in place) → {births, deaths, grew, aged, leaving}. `cond`: the town's food/unrest and the world's
    tension now (realm values — None when the world keeps none: no famine, no push). Leaving people are taken off
    here; realm.py hands them to the towns that pull."""
    r = table(db)["rates"]
    famine = cond.get("food") is not None and num(cond["food"]) <= num(r["famine_food_le"])
    a = pop["age"]
    tot = total(pop)
    births = _take(pop, "births", Fraction(tot) * num(r["birth"]) / 12 * (num(r["birth_famine_x"]) if famine else 1))
    dx = num(r["famine_x"]) if famine else Fraction(1)
    deaths = {g: min(a[g], _take(pop, f"death_{g}", Fraction(a[g]) * num(r["death"][g]) / 12 * dx)) for g in AGES}
    grew = min(a["child"] - deaths["child"], _take(pop, "grow", Fraction(a["child"]) / (int(r["child_years"]) * 12)))
    aged = min(a["adult"] - deaths["adult"], _take(pop, "age", Fraction(a["adult"]) / (int(r["adult_years"]) * 12)))
    a["child"] += births - deaths["child"] - grew
    a["adult"] += grew - deaths["adult"] - aged
    a["elder"] += aged - deaths["elder"]
    leaving = {g: 0 for g in AGES}
    if push(db, cond):
        n = min(total(pop), _take(pop, "migrate", Fraction(total(pop)) * num(r["migrate"])))
        leaving = _split(n, {g: Fraction(a[g]) for g in AGES}) if n else leaving
        for g in AGES:
            a[g] -= leaving[g]
    return {"births": births, "deaths": sum(deaths.values()), "grew": grew, "aged": aged, "leaving": leaving}


def arrive(pop, people: dict):
    for g in AGES:
        pop["age"][g] += int(people.get(g, 0))


def adjust(db, pid, group: str, n: int) -> bool:
    """A named person was born / died / moved: the town's count follows (4.3 ⭐ ตัวเลข ↔ ตัวบุคคล)."""
    pop = load(db, pid)
    if pop is None or group not in AGES:
        return False
    pop["age"][group] = max(0, pop["age"][group] + int(n))
    save(db, pid, pop)
    return True


def balance(db, pop) -> list:
    """Warnings, never a refusal (a strange world may mean it): enough people growing food · guards per thousand."""
    t = table(db)
    out = []
    tpl = t["templates"].get(pop["template"]) or {}
    jobs = shares_of(db, pop, "job")
    tot = sum(jobs.values()) or Fraction(1)
    food_jobs = tpl.get("food_jobs") or t["food_jobs"]
    food = sum(v for k, v in jobs.items() if k in food_jobs) / tot
    c = t["checks"]
    if food < num(c["food_share_min"]):
        out.append({"warn": "food", "th": f"คนผลิตอาหาร {float(food) * 100:.0f}% — น้อยกว่า {float(num(c['food_share_min'])) * 100:.0f}% (เมืองต้องนำเข้าอาหาร?)"})
    g = jobs.get("guard", Fraction(0)) / tot * 1000
    if g < num(c["guards_per_1000_min"]) or g > num(c["guards_per_1000_max"]):
        out.append({"warn": "guards", "th": f"ทหารยาม {float(g):.0f} ต่อพันคน — นอกช่วง {c['guards_per_1000_min']}-{c['guards_per_1000_max']}"})
    for key in ("job", "wealth", "race"):
        s = pop["shares"].get(key)
        if s and sum(s.values()) != 1:
            out.append({"warn": "sum", "th": f"สัดส่วน {key} รวมได้ {float(sum(s.values())) * 100:.1f}% ไม่ใช่ 100%"})
    return out


# ── people made when looked at (4.2) ───────────────────────────────────────────────────────────
def _u(*parts) -> Fraction:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode()).digest()
    return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)


def _pick(u, shares: dict):
    tot = sum(shares.values()) or Fraction(1)
    acc = Fraction(0)
    for k in sorted(shares):
        acc += shares[k] / tot
        if u < acc:
            return k
    return sorted(shares)[-1] if shares else None


def _public(save_, pid) -> bool:
    from .atlas import inherit
    t = table(save_.db)["crowd"]
    p = save_.places.get(pid) or {}
    if set(p.get("tags") or []) & set(t["public_tags"]):
        return True
    return bool(inherit(save_, pid, "env").get("outdoor", t["outdoor_default"])) and not p.get("private")


def crowd(save_, pid, t_min: int, cond: dict = None) -> list:
    """Who is around here now — [{slot, age, sex, job, wealth, race, th, look}] · [] in a private room or outside any
    town. The slot's face is fixed by (seed, place, slot); how many are out depends on the hour; how they look follows
    the town NOW (a hungry town: thin)."""
    st = settlement_of(save_, pid)
    if not st or not _public(save_, pid):
        return []
    pop = load(save_.db, st)
    if not pop or total(pop) == 0:
        return []
    t = table(save_.db)
    c = t["crowd"]
    cap = int((save_.places.get(pid) or {}).get("cap") or 12)
    n = min(int(c["max"]), int(Fraction(cap) * num(c["per_cap"])), total(pop))
    hour = (int(t_min) % 1440) // 60
    a, b = c["night"]
    if hour >= a or hour <= b:
        n = int(Fraction(n) * num(c["night_x"]))
    seed = save_.seed()
    ages = {g: Fraction(pop["age"][g]) for g in AGES if pop["age"][g]}
    food_band = (cond or {}).get("food_band") or ""
    from .atlas import chain as _chain
    where = _chain(save_, pid)                         # NR · R3 · an unmet race shows only inside its own home
    out = []
    taken = {(c.get("gen") or {}).get("seed_key") for c in save_.actors.values() if isinstance(c.get("gen"), dict)}
    for i in range(1, n + 1):
        slot = f"s{i}"
        if f"{pid}:{slot}" in taken:                       # NPCGEN N2 · this slot became a person (their own card) — not a stranger any more
            continue
        age = _pick(_u(seed, pid, slot, "age"), ages)
        job = _pick(_u(seed, pid, slot, "job"), shares_of(save_.db, pop, "job")) if age == "adult" else None
        wealth = _pick(_u(seed, pid, slot, "wealth"), shares_of(save_.db, pop, "wealth"))
        race = _pick(_u(seed, pid, slot, "race"), shares_of(save_.db, pop, "race", chain=where))
        sex = "female" if _u(seed, pid, slot, "sex") < Fraction(1, 2) else "male"
        who = t["jobs_th"].get(job, job) if job else t["age_th"][age]
        sx = "หญิง" if sex == "female" else "ชาย"
        look = [x for x in (t["looks"]["food"].get(food_band), t["looks"]["wealth"].get(wealth)) if x]
        out.append({"slot": slot, "age": age, "sex": sex, "job": job, "wealth": wealth, "race": race,
                    "th": f"{who}{sx}" + (f" ({t['age_th'][age]})" if job else "") + f" {t['wealth_th'].get(wealth, '')}".rstrip(),
                    "look": ", ".join(look)})
    return out


def words(save_, pid, bands: dict = None) -> str:
    """The Narrator's words for a town (no number): its size, and how its food and unrest show (realm bands)."""
    pop = load(save_.db, pid)
    if not pop:
        return ""
    t = table(save_.db)["words"]
    n = total(pop)
    size = t["size"][0][1]
    for thr, w in t["size"]:
        if n >= thr:
            size = w
    bits = [size]
    for key in ("food", "unrest"):
        w = t[key].get((bands or {}).get(key) or "")
        if w:
            bits.append(w)
    return " · ".join(bits)
