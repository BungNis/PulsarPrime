"""`promote` — an unnamed extra becomes a person the world keeps (phase 5 · 5A.1 · แผน NPC มาตรฐาน 11): the player
asked their name, came back to them, talked at length. The machine makes the card (src born · support), puts them
here, and logs them for the author to review (phase 8)."""
import re

T = "promote"
PROMPT_LINE = ("an unnamed extra in this scene becomes a named person the world keeps (the player asked their name / "
               "comes back to them) — a new short English id, their name, role, and age (or stage when no number is known); "
               "told=false if the PC does not hear the name")
EXAMPLE = {"t": "promote", "id": "baker_anna", "name": "แอนนา", "role": "แม่ค้าขนมปังในตลาด", "sex": "female", "age": 52}
ID = re.compile(r"^[a-z][a-z0-9_]{2,30}$")


def schema():
    return {"id": ("text", 31), "name": ("text", 40), "role": ("text", 80), "sex": ("enum", ["male", "female"]),
            "age": ("opt_int", 120), "stage": ("opt_enum", ["baby", "child", "teen", "adult", "elder"]),
            "signature": ("opt_text", 80), "told": ("opt_enum", [True, False])}


def validate(ev, bc):
    if not ID.match(ev["id"]):
        return "id must be a short lowercase English id"
    if ev["id"] in bc.save.actors or ev["id"] == "pc":
        return f"{ev['id']} already exists"
    if any((c or {}).get("name") == ev["name"] for c in bc.save.actors.values()):
        return f"someone is already called {ev['name']}"
    if ev.get("age") is None and not ev.get("stage"):
        return "give their age, or their life stage (stage) if no number is known"   # เจ้านาย 10-02 · never ageless
    if bc.claimed("promote", ev["id"]):
        return "promoted twice"
    return None


def claim(ev, bc):
    bc.claim("promote", ev["id"], True)


def apply(ev, bc):
    return [("promote", ev)]


def narr(ev, bc):
    return None
