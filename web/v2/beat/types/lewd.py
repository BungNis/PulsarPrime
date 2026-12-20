"""`lewd` — FB9 F5 (12-11 · เจ้านาย: "🫣 ควรรู้ฉาก") · someone in the PC's scene does something lewd of their own accord THIS
turn. Before: an hourly die picked from 32 acts filtered only by room/who is here — a 'brush past' ×3 in one minute during sex,
a tease show right after a finish. Now the Auditor reads the scene in its existing call (no new model call); the 32 acts are
examples. Optional: no label = nothing happened; a missing label is never repaired. Off-screen keeps the die (lewd.hour)."""
from ... import intim as IN
from ... import lewd as LEWD

T = "lewd"
MATURE = True
PROMPT_LINE = ("an ADULT NPC in the scene does something lewd on their own THIS turn, because of who they are, their mood and "
               "arousal, the place and what is happening (mature layer) — rare: only when this person would really do it now; "
               "never the PC; never someone in a sex act (that is sex); never in a scene that just ended in a climax. act = a "
               "catalog id when one fits (stare_parts · brush_past · inhale_near · touch_under_cover · daydream · bold_flash · "
               "peek_change · listen_door · smell_towel · sniff_worn_under …) or a few plain words · to = whom it is about "
               "(optional) · open = hidden (they think nobody sees) | open (done to be seen)")
EXAMPLE = {"t": "lewd", "who": "marta", "act": "stare_parts", "to": "pc", "open": "hidden"}


def schema():
    return {"who": ("actor",), "act": ("text", 60), "to": ("opt_actor",), "open": ("opt_enum", ["hidden", "open"])}


def validate(ev, bc):
    if ev["who"] == "pc":
        return "the PC's own lewd acts are the player's"
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    if not IN.adult(bc.save, ev["who"], bc.now_min):
        return f"{ev['who']} is not an adult"
    if bc.claimed("lewd", ev["who"]) is not None:
        return "one lewd label per person per turn"
    if any(k == "sex" and ev["who"] in kk for _p, k, kk, _v in bc.claims):
        return f"{ev['who']} is in a sex label this turn — that is the act"
    if not str(ev.get("act") or "").strip():
        return "act: needed"
    return None


def claim(ev, bc):
    bc.claim("lewd", ev["who"], ev["act"])


def apply(ev, bc):
    return [("lewd", ev)]


def narr(ev, bc):
    return None            # the plan carries it; the 🫣 badge says it to the player
