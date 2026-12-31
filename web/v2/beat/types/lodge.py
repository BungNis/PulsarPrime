"""ZOMFIX 12-30 · `lodge` — someone stays the nights at a place that is not their home, until they go back.

ตึกปิดตาย T5: the wife was sent up to the owner's flat to stay; the exit's errand was over in minutes and the night's
timetable walked her home, while the page said she was upstairs. The label writes away.lodge; routine.place_for reads it."""
T = "lodge"
PROMPT_LINE = ("already at `at` (left there) and now sleeps there, not at home, until further notice; at = own home = that ends. Moves nobody")
EXAMPLE = {"t": "lodge", "who": "marta", "at": "inn"}


def schema():
    return {"who": ("actor",), "at": ("place",)}


def validate(ev, bc):
    who = ev["who"]
    if who == "pc":
        return "only for others — the PC sleeps where the player says"
    if not bc.in_scene(who) and bc.save.where(who) != ev["at"]:
        return f"{who} is neither in the scene nor at {ev['at']}"
    if bc.claimed("lodge", who):
        return f"{who} already has a place to stay this turn"
    return None


def claim(ev, bc):
    bc.claim("lodge", ev["who"], ev["at"])


def apply(ev, bc):
    return []                                            # written after the where-ops (turn_ops_body.away_marks)


def narr(ev, bc):
    return ""
