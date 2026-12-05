"""`look` — a permanent change to how someone looks, made in the story this turn (phase 5 · 5A.2 · plan รูปพรรณ 7.2):
a haircut, dyed hair, the hair worn a new way, a tattoo. Wet hair, dirt, a flush are NOT labels — the machine
derives those. A scar comes from a healed wound (phase 3), never from this label."""
from ... import looks as LK

T = "look"
PROMPT_LINE = ("someone's look changes for good this turn: haircut (v = how it is cut, cm optional) · dye (v = new colour) · "
               "style (v = how the hair is worn) · tattoo (v = what, part = a body part id) — never for wet/dirty/flushed")
EXAMPLE = {"t": "look", "who": "pc", "change": "haircut", "v": "สั้น"}


def schema():
    return {"who": ("actor",), "change": ("enum", list(LK.CHANGES)), "v": ("text", 60), "part": ("opt_text", 30),
            "cm": ("opt_int", 200)}


def validate(ev, bc):
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    if ev["change"] == "tattoo":
        from ... import body as B
        if ev.get("part") not in B.parts():
            return "tattoo needs part = a body part id"
    return None


def apply(ev, bc):
    return [("look", ev)]


def narr(ev, bc):
    return None          # the sentence comes from applying it (④) — the new words, from the data
