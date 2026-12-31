"""`promote` — an unnamed extra becomes a person the world keeps (phase 5 · 5A.1 · แผน NPC มาตรฐาน 11): the player
asked their name, came back to them, talked at length. The machine makes the card (src born · support), puts them
here, and logs them for the author to review (phase 8)."""
import re

T = "promote"
PROMPT_LINE = ("an unnamed extra in this scene becomes a named person the world keeps (the player asked their name / "
               "comes back to them) — a new short English id, their name, role, and age only when the story states a number (never from looks); "
               "stage=child when the prose describes a childlike body (a height hint only, never the age); "
               "told=false if the PC does not hear the name; crowd=its [CROWD] tag (s3) when it is one of those; tmpl=the closest of "
               "bar_owner soldier merchant doctor mechanic pilot noble_exec smuggler priest scholar laborer faction_leader engineer bounty_hunter "
               "idol journalist farmer chef ship_captain hacker nurse teacher diplomat shopkeeper miner; race=a race id, only when the story says it")
EXAMPLE = {"t": "promote", "id": "baker_anna", "name": "แอนนา", "role": "แม่ค้าขนมปังในตลาด", "sex": "female", "age": 52}
ID = re.compile(r"^[a-z][a-z0-9_]{2,30}$")


def schema():
    return {"id": ("text", 31), "name": ("text", 80), "role": ("text", 80), "sex": ("enum", ["male", "female"]),
            "age": ("opt_int", 120), "stage": ("opt_enum", ["baby", "child", "teen", "adult", "elder"]),
            "signature": ("opt_text", 80), "told": ("opt_enum", [True, False]), "crowd": ("opt_text", 20),
            "tmpl": ("opt_text", 20), "race": ("opt_text", 24), "real": ("opt_enum", [True, False])}


def fix(ev):
    """NPCGEN N2 · `crowd:s3` / `S3` → `s3` (a tag the [CROWD] line showed); anything else is dropped (not a slot)."""
    if ev.get("crowd") not in (None, ""):
        from ... import npctouch
        ev["crowd"] = npctouch.norm_slot(ev["crowd"]) or None


def validate(ev, bc):
    if not ID.match(ev["id"]):
        return "id must be a short lowercase English id"
    if ev["id"] in bc.save.actors or ev["id"] == "pc":
        return f"{ev['id']} already exists"
    sh = False
    if ev.get("crowd") and str(ev["crowd"]).startswith("sh"):     # LIVINGWORLD W1 · a regular of this place (a shadow sid), or a miss
        from ... import shadow
        if ev["crowd"] in {r["sid"] for r in shadow.at(bc.save, bc.here)}:
            sh = True
        else:                                          # not here (or already met): today's road — a named new person; the apply records the miss
            ev["_shadow_miss"], ev["crowd"] = ev["crowd"], None
    if not sh and any((c or {}).get("name") == ev["name"] for c in bc.save.actors.values()):
        return f"someone is already called {ev['name']}"
    if sh:                                             # the card is the shadow's own: the label's age/tmpl/race are not read
        if bc.claimed("promote_crowd", ev["crowd"]) or bc.claimed("promote", ev["id"]):
            return "that crowd slot is promoted twice"
        return None
    if bc.claimed("promote", ev["id"]):
        return "promoted twice"
    if ev.get("tmpl"):                                 # N2b · the AI picks the template, code validates it
        from ... import npcgen
        ids = sorted(npcgen.rules(bc.save.db)["roles"])
        if ev["tmpl"] not in ids:
            return f"tmpl {ev['tmpl']!r} is not a role template ({' '.join(ids)})"
    if ev.get("race"):
        from ... import npctouch
        why = npctouch.race_why(bc.save, ev["race"], bc.here)
        if why:
            return "race: " + why
    if ev.get("crowd"):                                # NPCGEN N2 · a crowd person is made ONCE (the slot is the person)
        from ... import npctouch
        had = npctouch.actor_for(bc.save, npctouch.seed_key(bc.here, ev["crowd"]))
        if had:
            return f"that crowd person is already {bc.save.name(had)} ({had}) — use their id"
        if not npctouch.slot_row(bc.save, bc.here, ev["crowd"], bc.now_min):
            return f"no crowd slot {ev['crowd']} here"
        if bc.claimed("promote_crowd", ev["crowd"]):
            return "that crowd slot is promoted twice"
    return None


def claim(ev, bc):
    bc.claim("promote", ev["id"], True)
    if ev.get("crowd"):
        bc.claim("promote_crowd", ev["crowd"], True)


def apply(ev, bc):
    return [("promote", ev)]


def narr(ev, bc):
    return None
