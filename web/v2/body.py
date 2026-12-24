"""v2 phase 3 · the body — parts map (race data), wounds, and the values derived from them.

    data/races/<race>/body.json      parts: parent · region · weight · function shares · vital/internal/sex/back
    data/body/wounds.json            wound types (9 categories) · severity rows · heal stages · infection
    data/body/treatments.json        treatment methods · what they fit · their effect

Stored per actor (plan 3.3 · one owner, small files by how often they change):
    Actors/<id>/body.json   {"wounds": [...], "lost": [...]}      — absent until the first wound (10.1)
    Actors/<id>/marks.json  {"marks": [...]}                     — scars etc., the body's permanent record
The meters (hp · stamina · needs · mind) stay in the phase-1 walker state (Actors/<id>/state.json).

Derived, never stored (rule ④): pain · function caps · bleed rate · shape words. They are recomputed
from the wound list every time they are read, so a stored copy can never disagree with its source.
"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
_CACHE = {}


def _load(fp: Path):
    key = str(fp)
    if key not in _CACHE:
        _CACHE[key] = json.loads(fp.read_text(encoding="utf-8"))
    return _CACHE[key]


def body_map(race: str = "human") -> dict:
    fp = DATA / "races" / race / "body.json"
    return _load(fp if fp.is_file() else DATA / "races" / "human" / "body.json")      # NR: a race sheet without its own map walks with human's


def wound_table() -> dict:
    return _load(DATA / "body" / "wounds.json")


def treatment_table() -> dict:
    return _load(DATA / "body" / "treatments.json")


def parts(race="human") -> dict:
    return {p["id"]: p for p in body_map(race)["parts"]}


def children(race="human") -> dict:
    out = {}
    for p in body_map(race)["parts"]:
        out.setdefault(p["parent"], []).append(p["id"])
    return out


def descendants(pid: str, race="human") -> list:
    ch, out, todo = children(race), [], [pid]
    while todo:
        x = todo.pop()
        for c in ch.get(x, []):
            out.append(c)
            todo.append(c)
    return out


def ancestors(pid: str, race="human") -> list:
    ps, out = parts(race), []
    x = ps.get(pid, {}).get("parent")
    while x and x in ps:
        out.append(x)
        x = ps[x].get("parent")
    return out


# ── 3.2 gate: the structure of a race's body ────────────────────────────────────────────────────
def check(race="human") -> list:
    """→ [problem, …] (empty = the map is sound)."""
    b = body_map(race)
    ps = {p["id"]: p for p in b["parts"]}
    root, bad = b["root"], []
    if len(ps) != len(b["parts"]):
        bad.append("duplicate part id")
    for pid, p in ps.items():
        seen, x = set(), pid
        while x != root:
            if x in seen or x not in ps:
                bad.append(f"{pid}: parent chain does not reach {root}")
                break
            seen.add(x)
            x = ps[x]["parent"]
        if p["region"] not in b["regions"]:
            bad.append(f"{pid}: unknown region {p['region']}")
        for f in p.get("tags") or {}:
            if f not in b["functions"]:
                bad.append(f"{pid}: unknown function {f}")
        grouping = bool(children(race).get(pid)) and not p.get("weight") and not p.get("tags")
        if not p.get("internal") and not grouping and not p.get("tags") and not p.get("no_function"):
            bad.append(f"{pid}: external part with no function tag and no explicit no_function")
    for reg in b["regions"]:
        tot = sum(Fraction(str(p["weight"])) for p in ps.values() if p["region"] == reg and not p.get("internal"))
        if tot != 100:
            bad.append(f"region {reg}: weights sum to {float(tot)}, not 100")
    for f in b["functions"]:
        tot = sum(Fraction(str((p.get("tags") or {}).get(f, 0))) for p in ps.values())
        if tot != 100:
            bad.append(f"function {f}: shares sum to {float(tot)}, not 100")
    return bad


# ── choosing a part (3.4.1) ────────────────────────────────────────────────────────────────────
def unit(seed: str, *what) -> Fraction:
    """A die in [0, 1) from the seed — same inputs, same answer, on every replay (phase 0 0.5.4)."""
    h = hashlib.sha256("|".join(str(x) for x in (seed,) + what).encode("utf-8")).digest()
    return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)


def pick_in_region(region: str, u: Fraction, race="human", sex=None) -> str:
    """Weighted pick of an external part of `region` by the die u (plan: arm → upper 40 · forearm 35 …)."""
    pool = [(p["id"], Fraction(str(p["weight"]))) for p in body_map(race)["parts"]
            if p["region"] == region and not p.get("internal") and p["weight"]
            and (not p.get("sex") or p.get("sex") == sex)]
    tot = sum(w for _i, w in pool)
    x = u * tot
    for pid, w in pool:
        if x < w:
            return pid
        x -= w
    return pool[-1][0]


# ── the wound rows ────────────────────────────────────────────────────────────────────────────
def wtype(tid: str) -> dict:
    return next((t for t in wound_table()["types"] if t["id"] == tid), None)


def part_fits(part: dict, on: str) -> bool:
    """May a wound whose type says `on` land on this part?"""
    pid = part["id"]
    return {"surface": not part.get("internal"),
            "bone": bool(part.get("bone")),
            "internal": bool(part.get("internal")),
            "severable": bool(part.get("severable")),
            "eye": pid.startswith("eye_"), "ear": pid.startswith("ear_"), "teeth": pid == "teeth",
            "brain": pid == "brain", "lung": pid.startswith("lung_"), "spine": pid.startswith("spine_"),
            "any": True}.get(on, False)


def heal_minutes(tid: str, sev: str, u: Fraction) -> int:
    """Rolled ONCE when the wound happens, then stored (plan 3.3) — never re-rolled on read."""
    t = wtype(tid) or {}
    lo, hi = t.get("heal_days") or wound_table()["severity"][sev]["heal_days"]
    days = Fraction(lo) + (Fraction(hi) - Fraction(lo)) * u
    return int(days * 1440)


def stage_of(w: dict, now_min: int) -> str:
    """fresh → healing → closing → healed by the fraction of heal_min elapsed · untreated open ×0.5 speed
    (the elapsed time is counted at half rate while an open wound has no dressing)."""
    if w.get("permanent"):
        return "fresh" if not w.get("treat") else "closing"
    elapsed = Fraction(max(0, int(now_min) - int(w["since_min"])))
    t = wtype(w["type"]) or {}
    if t.get("open") and not w.get("treat"):
        elapsed /= 2
    frac = elapsed / max(1, int(w["heal_min"]))
    name = "fresh"
    for st, _th, at in wound_table()["stages"]:
        if frac >= Fraction(str(at)):
            name = st
    if name == "fresh" and tended(w):               # VOICEPLAY V2 · first aid that holds = past fresh at once
        name = "healing"
    if int(w.get("infect") or 0) >= 2 and name in ("closing", "healed"):
        name = "healing"                          # an infected wound does not close (found by the sim, 3.9)
    return name


# VOICEPLAY V2 (12-22) · เจ้านาย: "บาดเจ็บ แล้วเริ่มทำแผลทั้งทำเองหรือตัวละครอื่นช่วยทำ มันไม่หาย" — live repro: the treat
# label landed (pressure) but stage_of moves only by elapsed time (fresh for 25% of 10–14 days on a moderate cut), so the
# wound kept bleeding HP and full pain. Tended first aid now lifts the wound out of `fresh` at once: bleeding stops
# (bleed_rate counts fresh only) and pain drops to the healing rate; the full heal still takes its days.
INTERNAL = ("internal_bleed", "organ_tear", "lung_collapse")
INTERNAL_FIX = ("surgery", "field_care")


def tended(w: dict) -> bool:
    """A treatment that controls the bleeding was applied: light/moderate — any first aid (bleed_x ≤ 0.5 or a dressing) ·
    severe/critical — one that stops it (bleed_x ≤ 0.25: a bandage, stitch, cautery, tourniquet…) · internal — surgery."""
    ms = list(w.get("treat") or [])
    if not ms:
        return False
    if w.get("type") in INTERNAL:
        return any(m in INTERNAL_FIX for m in ms)
    tr = {t["id"]: t for t in treatment_table()["treatments"]}
    cap = Fraction(1, 2) if w.get("sev") in ("light", "moderate") else Fraction(1, 4)
    for m in ms:
        eff = (tr.get(m) or {}).get("effect") or {}
        if eff.get("bandage") or ("bleed_x" in eff and Fraction(str(eff["bleed_x"])) <= cap):
            return True
    return False


def _treat_effect(w, key, default=Fraction(1)):
    """The strongest (lowest) multiplier among the treatments applied to this wound."""
    tr = {t["id"]: t for t in treatment_table()["treatments"]}
    vals = [Fraction(str(tr[m]["effect"][key])) for m in w.get("treat") or [] if m in tr and key in tr[m]["effect"]]
    return min(vals) if vals else default


def wound_pain(w: dict, now_min: int) -> Fraction:
    wt, sev = wound_table(), wound_table()["severity"][w["sev"]]
    st = stage_of(w, now_min)
    inf = int(w.get("infect") or 0)
    if st == "healed" and not inf:
        return Fraction(0)
    base = Fraction(sev["pain"]) * Fraction(str((wtype(w["type"]) or {}).get("pain", 1)))
    base *= Fraction(str(wt["stage_pain"].get(st, 0 if st == "healed" else 1)))
    if inf:
        base += wt["infection"]["pain_add"][min(inf, 4) - 1]
    return base


def pain(wounds: list, now_min: int) -> Fraction:
    """3.4.3 · the worst wound + ¼ of all the others · cap 100."""
    ps = sorted((wound_pain(w, now_min) for w in wounds), reverse=True)
    if not ps:
        return Fraction(0)
    return min(Fraction(100), ps[0] + sum(ps[1:], Fraction(0)) / 4)


def bleed_rate(wounds: list, now_min: int) -> Fraction:
    """3.4.3 · hp lost per hour: Σ severity rate × type factor × strongest treatment multiplier (+ infection)."""
    wt, tot = wound_table(), Fraction(0)
    for w in wounds:
        if stage_of(w, now_min) not in ("fresh",) and not w.get("infect"):
            continue                               # past the fresh stage a wound has stopped bleeding
        clot = wt["severity"][w["sev"]].get("clot_h")
        if clot is not None and now_min - int(w["since_min"]) >= clot * 60 and not w.get("infect"):
            continue                               # a minor wound stops bleeding on its own (clot_h)
        r = Fraction(wt["severity"][w["sev"]]["bleed_h"]) * Fraction(str((wtype(w["type"]) or {}).get("bleed", 0)))
        r *= _treat_effect(w, "bleed_x")
        inf = int(w.get("infect") or 0)
        if inf:
            r += wt["infection"]["bleed_h"][min(inf, 4) - 1]
        tot += r
    return tot


def part_damage(w: dict, now_min: int) -> Fraction:
    st = stage_of(w, now_min)
    if st == "healed":
        return Fraction(0)
    d = Fraction(str(wound_table()["severity"][w["sev"]]["dmg"])) * Fraction(str((wtype(w["type"]) or {}).get("dmg", 1)))
    d *= {"fresh": 1, "healing": Fraction(7, 10), "closing": Fraction(4, 10)}.get(st, 1)
    return min(Fraction(1), d * _treat_effect(w, "dmg_x"))


def caps(wounds: list, lost: list, now_min: int, race="human") -> dict:
    """3.4.3 · 0-100 per function: 100 − Σ(share × damage of that part) · a lost part = its whole share."""
    ps = parts(race)
    dmg = {}
    for w in wounds:
        dmg[w["part"]] = max(dmg.get(w["part"], Fraction(0)), part_damage(w, now_min))
    for pid in lost:
        dmg[pid] = Fraction(1)
    out = {}
    for f in body_map(race)["functions"]:
        loss = sum((Fraction(str((ps[pid].get("tags") or {}).get(f, 0))) * d for pid, d in dmg.items() if pid in ps), Fraction(0))
        out[f] = max(Fraction(0), Fraction(100) - loss)
    return out


# ── the store ──────────────────────────────────────────────────────────────────────────────────
def _fp(db, aid, name):
    return Path(db) / "Actors" / aid / name


def load(db, aid) -> dict:
    """{"wounds": [...], "lost": [...]} — an actor never hurt has no file (and gets the empty body)."""
    from .scene import read
    d = read(_fp(db, aid, "body.json"), None)
    return {"wounds": list((d or {}).get("wounds") or []), "lost": list((d or {}).get("lost") or [])}


def save(db, aid, body: dict):
    from .scene import write
    write(_fp(db, aid, "body.json"), {"wounds": body["wounds"], "lost": sorted(set(body["lost"]))})


def marks(db, aid) -> list:
    from .scene import read
    return list((read(_fp(db, aid, "marks.json"), {}) or {}).get("marks") or [])


def add_mark(db, aid, mark: dict):
    from .scene import write
    write(_fp(db, aid, "marks.json"), {"marks": marks(db, aid) + [mark]})


def is_lost(body: dict, pid: str, race="human") -> bool:
    lost = set(body["lost"])
    return pid in lost or any(a in lost for a in ancestors(pid, race))


# ── putting a wound on (3.4.1 · 3.4.2) ─────────────────────────────────────────────────────────
def resolve_part(where: str, seed: str, turn: int, n: int, race="human", sex=None):
    """An exact part id is used AS GIVEN (10.3 — never re-rolled); a region is rolled by weight with the
    seed; anything else → None (the label is dropped and logged by the caller)."""
    ps = parts(race)
    if where in ps:
        return where
    if where in body_map(race)["regions"]:
        return pick_in_region(where, unit(seed, turn, "wound_part", n), race, sex)
    return None


def add_wound(body: dict, *, where: str, tid: str, sev: str, back: bool, seed: str, turn: int, n: int,
              now_min: int, race="human", sex=None):
    """→ (wound, None) or (None, why). Mutates `body` only on success."""
    t = wtype(tid)
    if t is None:
        return None, f"unknown wound type {tid!r}"
    if sev not in wound_table()["severity"]:
        return None, f"unknown severity {sev!r}"
    pid = resolve_part(where, seed, turn, n, race, sex)
    if pid is None:
        return None, f"unknown part/region {where!r}"
    p = parts(race)[pid]
    if p.get("sex") and sex and p["sex"] != sex:
        return None, f"{pid} is not on a {sex} body"
    if is_lost(body, pid, race):
        return None, f"{pid} is already lost (no ghost rows)"
    if not part_fits(p, t["on"]):
        return None, f"{tid} cannot be on {pid} (needs {t['on']})"
    back = bool(back) and bool(p.get("back_ok"))
    w = {"id": f"w{turn}_{n}", "part": pid, "type": tid, "sev": sev, "back": back, "treat": [],
         "since_min": int(now_min), "heal_min": heal_minutes(tid, sev, unit(seed, turn, "wound_heal", n)),
         "known": not (p.get("internal") or back), "infect": 0}
    if t.get("permanent"):
        w["permanent"] = True
    severs = tid == "sever" or (sev == "critical" and t.get("can_sever") and p.get("severable"))
    if severs:
        gone = [pid] + descendants(pid, race)
        body["wounds"] = [x for x in body["wounds"] if x["part"] not in gone]
        body["lost"] = sorted(set(body["lost"]) | set(gone))
        stump_at = p["parent"]
        w.update({"type": "sever", "part": stump_at, "stump_of": pid, "permanent": True, "known": True})
    elif t.get("keeps_part"):                     # blind / deaf / a lost tooth: the part stays, its use goes
        body["lost"] = sorted(set(body["lost"]) | {pid})
    body["wounds"].append(w)
    return w, None


# ── the wound clock (3.5) — at absolute day boundaries only ────────────────────────────────────
# Wounds change at the END of each game day: infection may start, an infection moves a stage, a wound that
# has healed leaves the list (and a scar when it was deep). Day boundaries are absolute minutes, the dice
# are seeded by (seed, owner, wound, day) — so walking 5 days in one go gives the same bytes as 5 walks of
# one day (the phase-1 promise, now for the wound list too).
def _treated(w, key):
    tr = {t["id"]: t for t in treatment_table()["treatments"]}
    return [tr[m] for m in w.get("treat") or [] if m in tr and key in tr[m]["effect"]]


def infect_chance(w: dict, day_end: int) -> Fraction:
    t, inf = wtype(w["type"]) or {}, wound_table()["infection"]
    if not t.get("open") or w.get("infect"):
        return Fraction(0)
    ch = Fraction(inf["chance_per_day_open_untreated"]) * Fraction(str(t.get("infect_mult", 1)))
    ch *= _treat_effect(w, "infect_x")
    bm = w.get("bandage_min")
    if bm is not None and "bandage_clean" in (w.get("treat") or []) and \
            day_end - int(bm) > inf["bandage_stale_days"] * 1440:
        ch *= inf["dirty_bandage_x"]                  # a dressing left on too long works like a dirty one
    return min(Fraction(1), ch)


def day_tick(body: dict, day_end: int, seed: str, owner: str) -> list:
    """Advance every wound across the day boundary `day_end`. Mutates `body`; returns events (dicts)."""
    events, keep = [], []
    day = day_end // 1440
    for w in body["wounds"]:
        t = wtype(w["type"]) or {}
        if stage_of(w, day_end) == "healed" and not w.get("infect"):
            if w["sev"] in ("severe", "critical") or t.get("scars") or "cauterize" in (w.get("treat") or []):
                body.setdefault("new_marks", []).append({"part": w["part"], "kind": "burn_scar" if w["type"].startswith("burn") else "scar",
                                                         "from": w["type"], "t_min": day_end})
            events.append({"label": "healed", "wound": w["id"], "part": w["part"], "type": w["type"], "sev": w["sev"]})
            continue
        inf = int(w.get("infect") or 0)
        if inf == 0:
            if unit(seed, owner, w["id"], day, "infect") < infect_chance(w, day_end):
                w["infect"] = 1
                events.append({"label": "infected", "wound": w["id"], "part": w["part"], "stage": 1})
        else:
            if any(x["effect"].get("infect_reverse_per_day") for x in _treated(w, "infect_reverse_per_day")):
                w["infect"] = inf - 1
            elif not (inf <= 1 and _treated(w, "infect_stop")):
                if inf < 4 and unit(seed, owner, w["id"], day, "spread") < Fraction(1, 2):   # ~1-3 days a stage
                    w["infect"] = inf + 1
                    events.append({"label": "infection_worse", "wound": w["id"], "part": w["part"], "stage": inf + 1})
        keep.append(w)
    body["wounds"] = keep
    return events


# ── what a turn does with the body labels (turn.s4_apply) ──────────────────────────────────────
def in_area(pid: str, area: str, race="human") -> bool:
    """Is part `pid` the part `area`, under it, or in the region `area`?"""
    ps = parts(race)
    if area in body_map(race)["regions"]:
        return ps.get(pid, {}).get("region") == area
    return pid == area or area in ancestors(pid, race)


def treat(body: dict, wid: str, method: str, now_min: int, by: str) -> dict:
    """Apply a treatment to wound `wid` (validated already). Returns the wound."""
    w = next(x for x in body["wounds"] if x["id"] == wid)
    t = next(x for x in treatment_table()["treatments"] if x["id"] == method)
    eff = t["effect"]
    if method not in w["treat"]:
        w["treat"].append(method)
    if eff.get("bandage"):
        w["bandage_min"] = int(now_min)
        w["treat"] = [m for m in w["treat"] if m not in ("bandage_clean", "bandage_dirty")] + \
                     ["bandage_clean" if eff["bandage"] == "clean" else "bandage_dirty"]
        w["treat"] = [m for m in w["treat"] if m != "change_bandage"]
    if eff.get("becomes"):
        w["type"] = eff["becomes"]
    if eff.get("unlodge"):
        w["unlodged"] = True
    if "infect_to" in eff:
        w["infect"] = min(int(w.get("infect") or 0), int(eff["infect_to"]))
    w.setdefault("treated_by", []).append({"method": method, "by": by, "t_min": int(now_min)})
    return w


def diagnose(body: dict, area: str, race="human") -> list:
    found = []
    for w in body["wounds"]:
        if not w.get("known") and in_area(w["part"], area, race):
            w["known"] = True
            found.append(w["id"])
    return found


def words(w: dict, now_min: int, race="human", *, truth=True) -> str:
    """One wound as words: 'แขนท่อนล่างซ้าย · แผลฉีก ปานกลาง · กำลังหาย · ติดเชื้อ'. truth=False (the Narrator,
    a wound nobody has found yet) → only that something is wrong in that area."""
    ps, wt = parts(race), wound_table()
    part_th = ps.get(w["part"], {}).get("th", w["part"])
    if not truth and not w.get("known"):
        reg = body_map(race)["regions"].get(ps.get(w["part"], {}).get("region"), "")
        return f"มีบางอย่างผิดปกติที่{reg} (ยังไม่มีใครรู้ว่าอะไร)"
    if w["type"] == "sever":
        s = f"ตอที่{part_th} ({ps.get(w.get('stump_of'), {}).get('th', '')}ขาด)"
    else:
        s = f"{part_th}{' (ด้านหลัง)' if w.get('back') else ''} · {(wtype(w['type']) or {}).get('th', w['type'])} {wt['severity'][w['sev']]['th']}"
    st = dict((a, b) for a, b, _c in wt["stages"]).get(stage_of(w, now_min), "")
    bits = [s, st]
    if w.get("infect"):
        bits.append(wt["infection"]["th"][min(int(w["infect"]), 4) - 1])
    tr = {t["id"]: t["th"] for t in treatment_table()["treatments"]}
    if w.get("treat"):
        bits.append("รักษาแล้ว: " + ", ".join(tr.get(m, m) for m in w["treat"]))
    return " · ".join(b for b in bits if b)


SEV_ORDER = {"critical": 0, "severe": 1, "moderate": 2, "light": 3}


def cap_words(caps_: dict, race="human", below=70) -> list:
    fn = body_map(race)["functions"]
    return [f"{fn[f]} {int(v)}%" for f, v in sorted(caps_.items()) if v < below]
