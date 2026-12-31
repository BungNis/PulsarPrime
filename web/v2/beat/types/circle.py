"""`circle` — TRUEHEART 12-27 (จ2 · จ5): what a person who shares the PC says or decides about it. Mature campaigns only.
The Auditor reads it from the talk; nothing here is guessed from a number."""
from ... import circle as CI
from ... import intim as IN

T = "circle"
MATURE = True
KINDS, ROLES = ["refuse", "bear", "only", "glad"], ["join", "watch", "wait", "leave"]
PROMPT_LINE = ("someone who is with the PC says or shows where they stand THIS turn · about the PC having another person (about = that "
               "person's id, or anyone): refuse (no) | bear (gives in, it still hurts) | only (yes, to this one) | glad (yes, gladly) — from "
               "what they themselves say or clearly show, never because it would be convenient; they may change their mind later · in a scene of "
               "several: join | watch | wait | leave = what they choose now, for themselves ([CIRCLE])")
EXAMPLE = {"t": "circle", "who": "marta", "ev": "only", "about": "liz"}


def schema():
    return {"who": ("actor",), "ev": ("enum", KINDS + ROLES), "about": ("opt_text", 60)}


def validate(ev, bc):
    who, about = ev["who"], ev.get("about")
    if who == "pc":
        return "the PC's own decisions are the player's"
    if not bc.in_scene(who):
        return f"{who} is not in the scene"
    if not IN.adult(bc.save, who, bc.now_min):
        return f"{who} is not an adult"
    if ev["ev"] in KINDS:
        if about in (who, "pc") or about not in (None, "anyone") and about not in bc.save.actors:
            return "about must be the other person's id, or anyone"
        if about in (None, "anyone") and ev["ev"] == "only":
            return "only needs about = which person"
    elif ev["ev"] == "join":
        for x in CI.sharers(bc.save, bc.present, bc.now_min):
            ok, why = (True, "") if x == who else CI.ready(bc.save, who, x, bc.now_min // 1440)
            if not ok and why in ("ยังแค้นอยู่", "กลัวอยู่"):
                return f"{who} would not share this with {x} ({why}): watch, wait or leave"
    if bc.claimed("circle", (who, ev["ev"] in ROLES)):
        return "one of each kind per person per turn"
    return None


def claim(ev, bc):
    bc.claim("circle", (ev["who"], ev["ev"] in ROLES), ev["ev"])


def apply(ev, bc):
    return [("circle", ev)]


def narr(ev, bc):
    return None                                           # the cast's own words say it
