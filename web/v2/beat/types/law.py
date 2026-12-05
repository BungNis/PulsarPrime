"""`law` — a crime, a fine paid, a pardon (phase 6 · 6D.2).

    crime    a deed that breaks the law, done in the open THIS turn — act = a crime id from [LAW] (or a new short id +
             what, when the world has no word for it yet: the machine writes it down as a rule, once) · by · to (victim)
             The machine already catches a theft (item steal/loot), a wound with `by` and a death with `by` — no label
             for those. A theft caught in the act (the fail path of a rolled steal) is this label.
    pay      the PC pays what they owe faction `of` — someone of that faction must be here
    pardon   `who` (of faction `of`, a rank that may) lets the PC off

Who saw it is the machine's (everyone here and awake); when the holder of this place comes to know is the knowledge
system's (a guard who saw it = now · a rumour that reaches the watch = later). Offered only where factions exist.
"""
import re

T = "law"
OPS = ("crime", "pay", "pardon")
PROMPT_LINE = ("the law this turn: crime (a crime done openly now that no other label already shows — act from [LAW], "
               "or a new short id + what; by, to; a rolled theft/attack that FAILS and is caught = law crime on the fail path) · pay (the PC pays the bounty of faction `of`, one of them here) · "
               "pardon (`who`, of faction `of` with the rank to, lets the PC off)")
EXAMPLE = {"t": "law", "op": "crime", "act": "trespass", "by": "pc", "what": "ปีนรั้วเข้าโกดังของสมาคม"}
ID = re.compile(r"^[a-z][a-z_]{2,30}$")


def offered(save) -> bool:
    from ... import factions as F
    return bool(F.all_(save.db))


def schema():
    return {"op": ("enum", list(OPS)), "act": ("opt_text", 31), "by": ("opt_actor",), "to": ("opt_actor",),
            "what": ("opt_text", 120), "of": ("opt_text", 40), "who": ("opt_actor",)}


def validate(ev, bc):
    from ... import factions as F, law as LAW
    s = bc.save
    if not offered(s):
        return "this world has no factions"
    op = ev["op"]
    if op == "crime":
        if not ev.get("act") or not ID.match(ev["act"]) or not ev.get("by"):
            return "crime needs act (a short lowercase id) and by"
        if not LAW.known_act(s.db, ev["act"]) and not ev.get("what"):
            return f"{ev['act']!r} is not in [LAW] — a new crime needs `what`"
        if not bc.in_scene(ev["by"]):
            return f"{ev['by']} is not here"
        if bc.claimed("crime", f"{ev['act']}|{ev['by']}|{ev.get('to')}"):
            return "the same crime twice"
        return None
    fid = ev.get("of") or LAW.ruler_of(s, bc.here)
    if not fid or not F.get(s.db, fid):
        return "of: a faction id"
    ev["of"] = fid
    if op == "pay":
        if F.bounty(s.db, fid, "pc") <= 0:
            return f"the PC owes {fid} nothing"
        if not any(F.of(s, a) == fid for a in bc.present):
            return f"nobody of {fid} is here to pay"
        return None
    if not ev.get("who") or not bc.in_scene(ev["who"]):
        return "pardon needs who (here)"
    if not LAW.can_pardon(s, ev["who"], fid):
        return f"{ev['who']} may not pardon for {fid}"
    if F.bounty(s.db, fid, "pc") <= 0:
        return f"the PC owes {fid} nothing"
    return None


def claim(ev, bc):
    if ev["op"] == "crime":
        bc.claim("crime", f"{ev['act']}|{ev['by']}|{ev.get('to')}", True)


def apply(ev, bc):
    return [("law", ev)]


def narr(ev, bc):
    return None          # the sentence is made when the label runs (④): what was paid, who let them off
