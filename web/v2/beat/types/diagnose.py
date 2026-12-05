"""`diagnose` — someone examines a region; hidden (known:false) wounds there become known (phase 3 · 3.6).
Phase 3 does not judge whether the examiner CAN diagnose (skills — phase 4): the plan must say why."""
from ... import body as B

T = "diagnose"
# 3-h 2026-09-30: a person examining themself got no label, and a part written in free words ("หลังซ้ายใต้สะบัก")
# was rejected — the line never said which ids exist (probe: docs/reports/v2p3h_treat_*.json).
PROMPT_LINE = ("someone (the person themself included) examines a region or part of a person this turn and finds what "
               "was hidden there (internal or back wounds) — part = a region id (" + " · ".join(B.body_map()["regions"])
               + ") or a part id, never free words — only when the beats say they examine it")
EXAMPLE = {"t": "diagnose", "who": "pc", "by": "marta", "part": "torso"}


def schema():
    return {"who": ("actor",), "by": ("actor",), "part": ("text", 40)}


def validate(ev, bc):
    if not bc.in_scene(ev["who"]) or not bc.in_scene(ev["by"]):
        return "patient or examiner not in the scene"
    if ev["part"] not in B.parts() and ev["part"] not in B.body_map()["regions"]:
        return f"unknown part/region {ev['part']!r}"
    return None


def apply(ev, bc):
    return [("diagnose", ev["who"], ev["part"], ev["by"])]


def narr(ev, bc):
    return f"{bc.save.name(ev['by'])} ตรวจ{B.body_map()['regions'].get(ev['part']) or B.parts().get(ev['part'], {}).get('th', ev['part'])}ของ{bc.save.name(ev['who'])}"
