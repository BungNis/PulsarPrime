"""NPCGEN N2 (12-12) — the way up: a person who enters the roster during play is made by npcgen, once.

Two roads, ONE door (the Auditor's `promote` label → turn.promote → build/write_card here):
  · a crowd person touched    the label carries `crowd: "<slot>"` (the tag the [CROWD] line already shows: s3). The
                              slot is read again from population.crowd (age band · sex · job · wealth · race = LOCKS),
                              the card is npcgen.make(db, "<place>:<slot>", ctx). The same slot is the same person for
                              ever: actor_for() looks the seed_key up before anything is made, and population.crowd no
                              longer lists a slot that became a person.
  · a person the story made   no slot. The card is npcgen.make(db, "<place>:<id>", ctx) with ONLY what the label states
                              locked (name · sex · age · the role words). Adults now get the whole card
                              (intim included — the age gate is npcgen's, never decided here).
What the label states always wins over a drawn value (name · role · sex · age · the first signature).
The age gate reads only a numeric age and the card's height: a number under the adult wall, or a height under 100 cm, is
a minor. The label's life stage is not used for that and is not written on the card (owner 12-20): an adult can look
young or short. When the label says child it is only a build hint for the height (childlike_height, 120-140 cm), never
the age. Nothing else is guessed from the prose or from a crowd slot's age band.
All writes are made inside the turn (after the s0 checkpoint), so undoing the turn takes the person away with it.
"""
import re
from pathlib import Path

from . import npcgen as NG
from .scene import write

SLOT = re.compile(r"^(?:s[0-9]{1,3}|sh[0-9a-f]{10})$")      # a crowd slot, or LIVINGWORLD W1: a shadow person's sid
FILES = ("identity.json", "looks.json", "persona.json", "speech.json", "goals.json", "intim.json")


def seed_key(place: str, slot: str) -> str:
    return f"{place}:{slot}"


def norm_slot(raw) -> str:
    """`s3` · `crowd:s3` · ` S3 ` → `s3` · a shadow sid (sh + 10 hex) stays as is ("" when it is not a slot tag)."""
    s = str(raw or "").strip().lower()
    s = s[6:] if s.startswith("crowd:") else s
    return s if SLOT.match(s) else ""


def actor_for(save, key: str):
    """The person already made for this seed_key (a crowd slot touched before), or None."""
    for a, c in save.actors.items():
        g = c.get("gen")
        if isinstance(g, dict) and g.get("seed_key") == key:
            return a
    return None


def slot_row(save, place: str, slot: str, now_min: int):
    """The crowd slot as the machine draws it now ({slot, age, sex, job, wealth, race, …}) or None."""
    from . import population as POP
    return next((c for c in POP.crowd(save, place, int(now_min), None) if c["slot"] == slot), None)


def avoid_sig(save, place: str, present=()) -> list:
    """Signature items already worn by the people at this place (npcgen avoids them while the library has others)."""
    from . import looks as LK
    out = []
    for a in dict.fromkeys(list(present) + [x for x in save.npcs() if save.where(x) == place]):
        if a == "pc" or a not in save.actors:
            continue
        out += [s for s in (LK.load(save.db, a).get("signature") or []) if s not in out]
    return out


def race_why(save, race: str, place: str):
    """Why a stated race cannot be made here (None = fine): not of this world / library, or unmet and away from its home."""
    from . import races as RACES, atlas
    if race not in RACES.table(save.db) and race not in RACES.library_ids():
        return f"{race!r} is not a race of this world"
    if race in RACES.hidden(save.db, atlas.chain(save, place)):
        return f"{race!r} has not been met and does not live here — it cannot appear outside its home"
    return None


def ctx_for(save, place: str, ev: dict, slot=None, present=(), now_min: int = 0) -> dict:
    """The npcgen ctx: locks = the slot (when there is one) + what the label states; nothing else is locked."""
    ctx = {"place": place, "save": save, "avoid_sig": avoid_sig(save, place, present)}
    if slot:
        ctx.update({"sex": slot["sex"], "age_band": slot["age"], "wealth": slot["wealth"], "race": slot["race"]})
        if slot.get("job"):
            ctx["job"] = slot["job"]
    if ev.get("sex") in ("male", "female"):
        ctx["sex"] = ev["sex"]
    if ev.get("name"):
        ctx["name"] = str(ev["name"])
    if ev.get("role"):
        ctx["role"] = str(ev["role"])
    if ev.get("tmpl"):
        ctx["tmpl"] = str(ev["tmpl"])
    if ev.get("race"):                                    # N2b · stated race (validated by the label) — beside a slot's, the stated wins
        ctx["race"] = str(ev["race"])
    if ev.get("stage") == "child":                        # owner 12-20 · "body looks like a child" → 120-140 cm, not an age
        ctx["height_range"] = [int(x) for x in (NG.rules(save.db)["ages"].get("childlike_height") or (120, 140))]
    age = ev.get("age")
    if age not in (None, ""):
        try:
            age = int(age)
        except (TypeError, ValueError):
            age = None
    if age is not None:
        ctx["age"] = age                                  # a stated number stands
    return ctx


def build(save, aid: str, ev: dict, place: str, now_min: int, turn: int, present=()) -> dict:
    """{file: content} for a new person — the card npcgen draws, with the label's own words laid over it."""
    slot_tag = norm_slot(ev.get("crowd"))
    slot = slot_row(save, place, slot_tag, now_min) if slot_tag else None
    if slot_tag and not slot:
        raise KeyError(f"no crowd slot {slot_tag} at {place}")
    key = seed_key(place, slot_tag) if slot_tag else seed_key(place, aid)
    ctx = ctx_for(save, place, ev, slot, present, now_min)
    out = NG.make(save.db, key, ctx)
    ident = out["identity.json"]
    ident.update({"id": aid, "turn": int(turn)})
    if "age" in ctx:
        ident["age"] = int(ctx["age"])
    if not ident.get("home"):                             # a person born somewhere has somewhere to sleep (the life loop sends them home)
        pl = save.places.get(place) or {}
        h = place if "sleep" in (pl.get("can") or []) else None
        if not h:
            from .routine import settle
            h = settle(save, aid, place)
        if h:
            ident["home"] = h
    if ev.get("name"):
        ident["short"] = str(ev["name"]).split()[0] if str(ev["name"]).split() else str(ev["name"])
    if ev.get("signature"):
        sig = [str(ev["signature"])] + [s for s in (out["looks.json"].get("signature") or []) if s != ev["signature"]]
        out["looks.json"]["signature"] = sig[:3]
    from . import realfolk as RF                          # REALFOLK 12-30 · in real history: hair, eyes, dress of that country and time
    return RF.townsfolk(save, place, key, out, named=bool(ev.get("name")))


def write_card(db, aid: str, files: dict):
    """Every file of a made person, once, under Actors/<id>/ (the turn's checkpoint was taken before this)."""
    base = Path(db) / "Actors" / aid
    for f in FILES:
        if f in files:
            write(base / f, files[f])
