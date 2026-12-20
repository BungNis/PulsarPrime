"""`mark` — PLAYAID M (12-16): a special state of someone here that the Auditor judged has come to its moment.

The `[MARKS]` line lists the marks of the people here that are not on yet, with the author's own description (a
tendency — not an exact machine condition). When THIS turn's moment clearly reaches one, the Auditor sends this
label; the machine still enforces its guards (adult wall · switch · spent · cooldown · group/rung) and turns the
mark on. The Narrator hears the author's words through [MARK] later, never this label.
"""
T = "mark"
PROMPT_LINE = ("a special state of a person here that [MARKS] lists is NOT on yet and THIS turn's moment clearly "
               "reaches (its description happens on the page, not maybe) — who = its owner id · id = the mark id "
               "exactly as [MARKS] gives it. Only for a mark listed in [MARKS], at most 2 per turn")
EXAMPLE = {"t": "mark", "who": "marta", "id": "example"}


def offered(save) -> bool:
    from ... import marks as MK
    return bool(MK.owners(save.db))


def schema():
    return {"who": ("actor",), "id": ("text", 80)}


def validate(ev, bc):
    from ... import marks as MK
    who = ev["who"]
    if who != "pc" and who not in bc.present:
        return f"{who} is not in the scene"
    elig = {m for m, _d in MK.eligible_for_ai(bc.save, who, bc.now_min, bc.turn)}
    if ev["id"] not in elig:
        return f"{ev['id']} is not a [MARKS] item of {who} this turn"
    if bc.claimed("mark", ev["id"]):
        return f"{ev['id']} already named this turn"
    if sum(1 for _p, k, _kk, _v in bc.claims if k == "mark") >= 2:
        return "at most 2 mark labels per turn"
    return None


def claim(ev, bc):
    bc.claim("mark", ev["id"], ev["who"])


def apply(ev, bc):
    return [("mark", {"who": ev["who"], "id": ev["id"]})]


def narr(ev, bc):
    return None            # the Narrator gets the author's words via [MARK] once the mark is on
