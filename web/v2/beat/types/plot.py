"""`plot` — the Auditor's word on a story beat the player has pushed off course (8E · 13.2 case 2 · 13.4): the [PLOT]
block lists each beat waiting for a stand-in with the machine's candidates; the Auditor picks one (`adapt`) or lets the
beat go (`cancel` — the machine cascades). Never a new person (a stand-in is someone the machine listed), never asks the
player, and the Narrator never sees it. Offered only in a save that has a plot (no plot → not even in the prompt)."""
T = "plot"
PROMPT_LINE = ("a story beat in [PLOT] whose actor fell away: adapt (id, role, to = one of its listed stand-ins — the duty "
               "stays, the actor changes) · cancel (id, why — the duty no longer makes sense). Only beats [PLOT] lists")
EXAMPLE = {"t": "plot", "op": "adapt", "id": "b7", "role": "traitor", "to": "thorn"}


def offered(save) -> bool:
    from ... import plot as PL
    return PL.has_plot(save.db)


def schema():
    return {"op": ("enum", ["adapt", "cancel"]), "id": ("text", 40), "role": ("opt_text", 40), "to": ("opt_text", 40),
            "why": ("opt_text", 160)}


def validate(ev, bc):
    from ... import plot as PL
    rec = PL.load_state(bc.save.db)["beats"].get(ev["id"]) or {}
    pend = rec.get("pending") or {}
    if not pend:
        return f"{ev['id']} is not waiting in [PLOT]"
    if ev["op"] == "adapt":
        if ev.get("role") not in pend:
            return f"role must be one of {sorted(pend)}"
        if ev.get("to") not in pend[ev["role"]]:
            return f"to must be one of the listed stand-ins {pend[ev['role']]} (a new person cannot take a beat)"
    if bc.claimed("plot", ev["id"]):
        return f"{ev['id']} already has a plot label this turn"
    return None


def claim(ev, bc):
    bc.claim("plot", ev["id"], ev["op"])


def apply(ev, bc):
    return [("plot", ev)]


def narr(ev, bc):
    return None            # the plan is the author's: the story shows what happens, never the beat
