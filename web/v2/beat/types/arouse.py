"""`arouse` — W22 (10-11): one ADULT's own arousal moving THIS turn with no partner act on them (alone with their
body · watching · overhearing · a thought). Mature campaigns only. v2 moved a meter only through `sex` (two people),
so a person alone never warmed at all — [INTIMATE], the voice cue and the body lines never came (ไซไฟแฟนตาซี 4
T7-T9). The machine moves the meter by the same tables as `sex`; the label names how far the fiction went."""
from ... import intim as IN

T = "arouse"
MATURE = True
PROMPT_LINE = ("an ADULT's own arousal moving THIS turn with no partner act on them (mature layer) — alone with their "
               "own body, watching or overhearing, a thought that takes hold. level = how far the fiction took it THIS "
               "turn: spark (a flicker) | rise (clearly building) | surge (near the edge) | peak (they climax THIS "
               "turn, in the fiction). Send it from the FIRST turn it shows (sounds through a door count) and let it "
               "build turn by turn; a climax comes only once the body got there. Someone in a sex label this turn "
               "needs none. The PC: their body only. NOT for an ordinary scene: a blush, a stolen look, a body on show, a kind "
               "touch are behaviour in cast.do, not this label ([SCENE_KIND]); if you send one for such a moment mark it intent "
               "passing and the engine lets it go. cause (optional) = what set it off, from the trigger list · "
               "cause seduced = someone deliberately seduces them (by = that person: the PC included) — RESTRAIN reads it "
               "against their self-control")
EXAMPLE = {"t": "arouse", "who": "marta", "level": "rise", "intent": "sexual"}


def schema():
    return {"who": ("actor",), "level": ("enum", list(IN.AROUSE_LEVELS)), "cause": ("opt_enum", IN.trigger_ids()),
            "intent": ("opt_enum", ["passing", "sexual"]),
            "by": ("opt_actor",)}                         # RESTRAIN 10-25 · who seduced them (cause seduced)


def validate(ev, bc):
    if not (bc.in_scene(ev["who"]) or getattr(bc, "met_there", lambda a: False)(ev["who"])):
        return f"{ev['who']} is not in the scene"
    if not IN.adult(bc.save, ev["who"], bc.now_min):
        return f"{ev['who']} is not an adult"
    if bc.claimed("arouse", ev["who"]) is not None:
        return "one arouse label per person per turn"
    if any(k == "sex" and ev["who"] in kk for _p, k, kk, _v in bc.claims):
        return f"{ev['who']} is in a sex label this turn — that one moves their meter"
    return None


def claim(ev, bc):
    bc.claim("arouse", ev["who"], ev["level"])


def apply(ev, bc):
    return [] if ev.get("intent") == "passing" else [("arouse", ev)]      # TRUEHEART 12-27 · fan service: seen, never counted


def narr(ev, bc):
    return None            # the [INTIMATE] block words it (meter → words), never the label
