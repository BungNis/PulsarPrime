"""`cond` — 🟡 UNLK L6: an unlock waits for something only a reader can see ("when he apologises from the heart"), and the
[WATCH] block lists it while its owner is in the scene. The Auditor names it the turn it HAPPENS in this turn's beats —
never because it might, never for a line [WATCH] did not list. The machine then checks the rest of the unlock's
condition (a judge line is one part of it); the Narrator never sees the label."""
T = "cond"
PROMPT_LINE = ("a [WATCH] line came true in THIS turn's beats (it happens on the page, not maybe) — id = the line's id "
               "exactly as [WATCH] gives it · who = its owner. Nothing for a line not listed")
EXAMPLE = {"t": "cond", "who": "liz", "id": "love#r.1"}


def offered(save) -> bool:
    from ... import unlock as UL
    return bool(UL.owners(save.db))


def schema():
    return {"who": ("actor",), "id": ("text", 80)}


def _split(ev):
    uid, _, key = str(ev.get("id") or "").partition("#")
    return uid, key or "r"


def validate(ev, bc):
    from ... import unlock as UL
    uid, key = _split(ev)
    listed = {(w, u, k) for w, u, k, _t in UL.watch(bc.save, ["pc"] + list(bc.present), bc.now_min)}
    if (ev["who"], uid, key) not in listed:
        return f"{ev['id']} is not a [WATCH] line of {ev['who']} this turn"
    if bc.claimed("cond", ev["id"]):
        return f"{ev['id']} already named this turn"
    return None


def claim(ev, bc):
    bc.claim("cond", ev["id"], ev["who"])


def apply(ev, bc):
    uid, key = _split(ev)
    return [("cond", {"who": ev["who"], "id": uid, "key": key})]


def narr(ev, bc):
    return None            # the author's plan — the story shows it, the label never reaches the prose
