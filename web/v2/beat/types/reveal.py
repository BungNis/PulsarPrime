"""`reveal` — the PC learns something about a person THIS turn, in the scene: a name said aloud, a job, where they live,
their past (phase 5 · 5A.3). `v` = what the PC is told when it is not the truth (a fake name) — the PC believes it."""
from ... import reveal as RV

T = "reveal"
PROMPT_LINE = ("the PC learns a fact about someone this turn (told, overheard, read): field name|about|home|secret · "
               "v only when what the PC is told is NOT the truth (a fake name)")
EXAMPLE = {"t": "reveal", "who": "gerd", "field": "name"}


def schema():
    return {"who": ("actor",), "field": ("enum", ["name", "about", "home", "secret", "role", "age"]), "v": ("opt_text", 60)}


def validate(ev, bc):
    if ev["who"] == "pc":
        return "the PC knows themself"
    if RV.state_of(bc.save.actors.get(ev["who"]) or {}, ev["field"]) == "author":
        return f"{ev['field']} is the author's only"
    return None


def apply(ev, bc):
    return [("reveal", ev)]


def narr(ev, bc):
    c = bc.save.actors.get(ev["who"]) or {}
    v = ev.get("v") or c.get(ev["field"]) or ""
    return f"{bc.save.name('pc')}ได้รู้{ {'name': 'ชื่อ', 'about': 'เรื่องราว', 'home': 'ที่อยู่', 'secret': 'ความลับ', 'role': 'อาชีพ', 'age': 'อายุ'}[ev['field']] }ของ{RV.alias(bc.save, ev['who']) if RV.pc_name(bc.save, ev['who']) is None else RV.pc_name(bc.save, ev['who'])}: {v}"
