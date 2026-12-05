"""`rescue` — on the turn the PC wakes after near death (3.7.3), who it was that saved them: one of the helpers the
engine listed. The machine records it (phase 5 5G): the rescuer's bond with the one they saved, and a DEBT of a life
the PC now owes them — kept on the rescuer's side of the pair, where the story can call it in."""
T = "rescue"
PROMPT_LINE = ("ONLY on the turn the PC wakes after near death ([EVENTS] survived): who saved them — an id from the "
               "helpers the event lists (an unnamed passer-by needs no label)")
EXAMPLE = {"t": "rescue", "who": "marta"}


def schema():
    return {"who": ("actor",)}


def validate(ev, bc):
    if ev["who"] == "pc":
        return "the PC did not save themselves"
    if not getattr(bc, "waking", False):
        return "only on the waking turn after near death"
    if bc.claimed("rescue", "pc"):
        return "one rescuer"
    return None


def claim(ev, bc):
    bc.claim("rescue", "pc", ev["who"])


def apply(ev, bc):
    return [("rescue", ev)]


def narr(ev, bc):
    return f"คนที่ช่วยชีวิตไว้คือ {bc.save.name(ev['who'])}"
