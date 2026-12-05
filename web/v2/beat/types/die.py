"""`die` — someone in the scene dies THIS turn (phase 5 5F.2): a main or support person dies only through this label
(an Auditor's decision, never a meter alone); the machine does the rest — mourning, inheritance, the news."""
T = "die"
PROMPT_LINE = ("someone here (never pc) dies THIS turn — only when the beats truly end their life (a mortal wound, a "
               "fall, old age at the end); cause in a few words; by = who killed them, if anyone")
EXAMPLE = {"t": "die", "who": "gerd", "cause": "ถูกแทงที่หน้าอก", "by": "pip"}


def schema():
    return {"who": ("actor",), "cause": ("text", 60), "by": ("opt_actor",)}


def validate(ev, bc):
    if ev["who"] == "pc":
        return "the PC's death is the engine's question (3.7), never a label"
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    if bc.claimed("die", ev["who"]):
        return "already dies this turn"
    return None


def claim(ev, bc):
    bc.claim("die", ev["who"], True)


def apply(ev, bc):
    return [("die", ev)]


def narr(ev, bc):
    return f"{bc.save.name(ev['who'])} เสียชีวิต ({ev['cause']})"
