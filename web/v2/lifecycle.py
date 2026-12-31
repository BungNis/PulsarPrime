"""v2 phase 5 · 5F.2 — birth · growing up and old · death (แผน NPC มาตรฐาน 13 · plan v2 เฟส 5 5F.2).

    data/npc/lifecycle.json      year length · life stages · lifespan and old-age odds · mourning · inheritance
    identity.json age            the age on day 0 of the story (the author's) · `age_lock` = never ages (a god, a ghost)
                                 · `born_min` for someone born during play — an age is DERIVED, never stored
                                 (lesson spine_day_derive: a number that can be computed and is also kept drifts)
    Actors/<id>/born.json        the machine's card for a child born in play (the author's identity.json is never written
                                 by the engine — a child gets one written ONCE, at birth, with src born)
    Actors/<id>/dead.json        {"t_min", "cause", "by"} — they stop: no walk, no brain, no place; still remembered
    Actors/<id>/mourning.json    {"for", "until"}

Main and support people die only through a gate (the Auditor's `die` label in a scene, the daily gate off it); an extra
dies by the rule. Death reaches the living: mourning for the close ones, the things go to the family, a fact for news.
"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "lifecycle.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def age_of(card: dict, now_min=None):
    """Years old at `now_min` (None = the card's day-0 age). None when the card says nothing."""
    card = card or {}
    year = int(table()["year_days"]) * 1440
    if card.get("born_min") is not None:
        return max(0, (int(now_min or 0) - int(card["born_min"])) // year)
    from .agedoor import number
    a = number(card.get("age"))
    if a is None:
        return None
    if now_min is None or card.get("age_lock"):
        return a
    # AGEAT 12-29 · a person met in the middle of the story: the card's number was true THAT day, not on day 0 (a girl of eleven met in
    # the fifth year read as fifteen, and would have come of age four years early)
    try:
        at = int(card["age_at"]) if card.get("age_at") is not None else 0
    except (TypeError, ValueError):
        at = int(now_min)                                  # unreadable = no years added: never older than the card says
    return max(0, a + (int(now_min) - at) // year)


def stage_of(age) -> str:
    out = "adult"
    if age is None:
        return out
    for lo, name in table()["stages"]:
        if age >= lo:
            out = name
    return out


def dead(db, aid):
    return read(Path(db) / "Actors" / aid / "dead.json")


def is_dead(db, aid) -> bool:
    return bool(dead(db, aid))


def _u(*parts) -> Fraction:
    return Fraction(int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode("utf-8")).digest()[:8], "big"), 2 ** 64)


# ── death ────────────────────────────────────────────────────────────────────────────────────────
def die(save, aid: str, cause: str, now_min: int, turn: int, by=None, record=None) -> dict:
    """Someone dies. → {"mourners", "heir", "fact"}. Never the PC (the PC's death is phase 3's question, 3.7)."""
    from . import rel as REL, knows as KN, items as I, emo as EMO
    if aid == PC or is_dead(save.db, aid):
        return {}
    t = table()
    here = save.where(aid)                          # before dead.json: the dead stand nowhere
    write(Path(save.db) / "Actors" / aid / "dead.json", {"t_min": int(now_min), "cause": str(cause)[:60], "by": by})
    save.set_where(aid, "")
    day = int(now_min) // 1440
    mourners = []
    for b in save.npcs():
        if b == aid or is_dead(save.db, b):
            continue
        rec = REL.now(save.db, b, aid, day)
        if rec and rec["axes"]["bond"] >= t["mourning"]["bond_from"]:
            write(Path(save.db) / "Actors" / b / "mourning.json", {"for": aid, "until": int(now_min) + int(t["mourning"]["days"]) * 1440})
            EMO.set_from_cast(save.db, b, [("sad", 3)], now_min, save.actors.get(b))
            mourners.append(b)
    heir = None
    if I.has_box(save.db, aid):
        fam = [b for b in REL.others(save.db, aid) if b in save.actors and not is_dead(save.db, b)
               and ((REL.load(save.db, aid, b) or {}).get("label") in t["inherit"]["labels"]
                    or (REL.heart_toward(save.db, aid, b) or {}).get("id") in t["inherit"]["labels"])]   # GROW B · a spouse is a heart
        fam.sort(key=lambda b: (-REL.load(save.db, aid, b)["axes"]["bond"], b))
        heir = fam[0] if fam else (f"place:{here}" if here else None)
        if heir:
            led = I.ledger_for(save, now_min, turn)
            for r in list(led.box(aid)["rows"]):
                led.move(aid, heir, r.get("i") or r["k"], int(r["n"]), why="inherit")
            led.flush()
    f = KN.add_fact(save.db, "death", [aid] + ([by] if by else []), f"{save.name(aid)}เสียชีวิต ({cause})", "big", now_min, turn)
    if here:
        KN.witness(save, f, save.present(here) + ([PC] if save.here() == here else []), now_min)
    town_count(save, here or (save.actors.get(aid) or {}).get("home"), save.actors.get(aid), -1, now_min)
    if record:
        record({"tag": "v2_death", "turn": turn, "who": aid, "cause": cause, "mourners": mourners, "heir": heir})
    return {"mourners": mourners, "heir": heir, "fact": f["id"]}


def town_count(save, place, card, n: int, now_min) -> bool:
    """6D.4 ⭐ · a named person born or dead: the town they live in counts one more / one fewer (by their age group)."""
    from . import population as POP
    st = POP.settlement_of(save, place) if place else None
    if not st:
        return False
    stage = stage_of(age_of(card or {}, now_min))
    group = "child" if stage in ("baby", "child", "teen") else "elder" if stage == "elder" else "adult"
    return POP.adjust(save.db, st, group, n)


def mourning_word(db, aid, now_min: int) -> str:
    m = read(Path(db) / "Actors" / aid / "mourning.json")
    return table()["mourning"]["word"] if m and int(now_min) < int(m["until"]) else ""


# ── birth ────────────────────────────────────────────────────────────────────────────────────────
def _mix(seed, kid, a, b, key):
    """A trait from one parent or the other — a seeded coin per trait (hair from the mother, eyes from the father …)."""
    return a if _u(seed, "inherit", kid, key) < Fraction(1, 2) else b


def birth(save, mother: str, now_min: int, seed: str, turn: int, record=None):
    """A pregnancy at term → a child (5F.2 ✅): race from the mother · looks mixed by trait · personality half from the
    parents half seeded · a name the AI gives (or the player, for the PC's child) — until then 'ลูกของ<mother>'."""
    from . import intim as IN, looks as LK, persona as P, rel as REL, knows as KN
    preg = IN.pregnancy(save.db, mother)
    if not preg or int(now_min) < int(preg["due"]):
        return None
    father = preg.get("by")
    n = sum(1 for a in save.actors if a.startswith(f"child_{mother}_")) + 1
    kid = f"child_{mother}_{n}"
    mc, fc = save.actors.get(mother) or {}, save.actors.get(father) or {}
    sex = "female" if _u(seed, "sex", kid) < Fraction(1, 2) else "male"
    card = {"id": kid, "name": "", "sex": sex, "born_min": int(preg["due"]), "race": mc.get("race") or "human",
            "role": "ทารก", "home": mc.get("home") or save.where(mother), "src": "born", "turn": int(turn),
            "needs_name": "player" if PC in (mother, father) else "ai", "parents": [mother, father], "tier": "support"}
    write(Path(save.db) / "Actors" / kid / "identity.json", card)
    save.actors[kid] = card
    save.set_where(kid, save.where(mother) or card["home"])
    lm, lf = LK.load(save.db, mother), LK.load(save.db, father)
    lk = {k: _mix(seed, kid, lm.get(k), lf.get(k), k) for k in ("hair", "eyes", "skin") if lm.get(k) or lf.get(k)}
    if isinstance(lk.get("hair"), dict):
        lk["hair"] = dict(lk["hair"], cm=1)
    if lk:
        LK.save(save.db, kid, lk)
    if P.has(save.db, mother) or P.has(save.db, father):
        pm, pf = P.load(save.db, mother), P.load(save.db, father)
        ax = {k: int((pm["axes"][k] + pf["axes"][k]) / 4 + _u(seed, "persona", kid, k) * 50) for k in P.AXES}
        write(Path(save.db) / "Actors" / kid / "persona.json", {"axes": ax, "traits": []})
    for p in (mother, father):
        if p and p != PC and p in save.actors:
            REL.meet(save.db, p, kid, int(now_min) // 1440, label="ครอบครัว", seed={"bond": 90, "like": 80})
    Path(save.db, "Actors", mother, "pregnancy.json").unlink(missing_ok=True)
    from . import items as I
    I.log_born(save.db, [{"what": "person", "id": kid, "name": "", "role": "ทารก", "turn": int(turn), "parents": [mother, father]}])
    f = KN.add_fact(save.db, "birth", [mother, kid] + ([father] if father else []), f"{save.name(mother)}คลอดลูก", "big", now_min, turn)
    KN.witness(save, f, [mother] + ([father] if father else []), now_min)
    town_count(save, save.where(kid), card, 1, now_min)
    if record:
        record({"tag": "v2_birth", "turn": turn, "mother": mother, "father": father, "kid": kid})
    return kid


def name_child(save, kid: str, name: str):
    card = dict(save.actors.get(kid) or {})
    if not card.get("needs_name"):
        return False
    card["name"] = str(name)[:40]
    card.pop("needs_name", None)
    write(Path(save.db) / "Actors" / kid / "identity.json", card)
    save.actors[kid] = card
    return True


# ── the day boundary ─────────────────────────────────────────────────────────────────────────────
def day_pass(save, day: int, seed: str, turn: int, record=None) -> dict:
    """Once per game day (①): births at term · old age — an extra dies by the rule, a main/support person's death waits
    for the daily gate (queued, stakes 'death')."""
    from . import intim as IN, tiers as TI, life as L
    t = table()
    out = {"born": [], "died": [], "queued": []}
    now = int(day) * 1440
    for m in list(save.actors):
        if IN.pregnancy(save.db, m) and int(IN.pregnancy(save.db, m)["due"]) <= now + 1439:
            k = birth(save, m, max(now, int(IN.pregnancy(save.db, m)["due"])), seed, turn, record)
            if k:
                out["born"].append(k)
    tr = TI.tiers(save)
    for a in save.npcs():
        if is_dead(save.db, a):
            continue
        age = age_of(save.actors.get(a), now)
        old = t["old_age"]
        if age is None or age < old["from"]:
            continue
        from .realfolk import real                       # REALFOLK 12-30 · nor their death
        if real(save.db, a):
            continue
        p = Fraction(str(old["per_year"])) / int(t["year_days"])
        if _u(seed, "old_age", a, day) >= p:
            continue
        if tr.get(a) == "extra":
            die(save, a, "ชราภาพ", now, turn, record=record)
            out["died"].append(a)
        else:
            L.queue_add(save.db, {"who": a, "day": int(day), "t_min": now, "key": "die:old_age", "reason": "stakes:death", "life": "",
                                  "options": [["die:old_age", "จากไปด้วยวัยชรา", 1.0, None, ["death"]]]})
            out["queued"].append(a)
    return out
