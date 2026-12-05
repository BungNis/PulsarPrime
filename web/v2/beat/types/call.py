"""`call` — UNLK 9 (เจ้านาย 10-14: "ผู้เล่นขอให้เรียกแบบที่ต้องการระบบจะเก็บไหม" → "ขึ้นกับนิสัย"): the player's line asks an
NPC to call them (or someone) by a word. The Auditor decides from who that person is — the card's personality, traits,
drive and how they feel now — whether they agree (yes), refuse (no: nothing is kept, the refusal is played) or give in
only sometimes (sometimes: the word is kept as a second one). The machine keeps it in the play layer (undo · reset);
an unlock the author set on that word decides instead (the label is refused while it is on)."""
T = "call"
PROMPT_LINE = ("the player's line THIS turn asks someone to call them (or another) by a word — who = the one asked · "
               "to = who is to be called it (pc for the player) · word = the asked word · accept = yes|no|sometimes "
               "decided from who they are ([PEOPLE] card · how they feel now): a proud or hostile person refuses, a "
               "warm or yielding one agrees, a guarded one gives in only sometimes")
EXAMPLE = {"t": "call", "who": "liz", "to": "pc", "word": "พี่", "accept": "sometimes"}


def schema():
    return {"who": ("actor",), "to": ("actor",), "word": ("text", 24), "accept": ("enum", ["yes", "no", "sometimes"])}


def validate(ev, bc):
    if ev["who"] == "pc":
        return "the PC's words are the player's"
    if ev["who"] == ev["to"]:
        return "what one calls oneself is the self-word, not a call"
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    from ... import unlock as UL
    for uid, d in UL.defs(bc.save.db, ev["who"]).items():
        on = ((UL.state(bc.save.db, ev["who"]).get("u") or {}).get(uid) or {}).get("on")
        if on and any(isinstance(e, dict) and e.get("kind") == "set" and e.get("v") == f"speech.call.{ev['to']}"
                      for e in d.get("then") or []):
            return f"an unlock ({uid}) decides what {ev['who']} calls {ev['to']}"
    if bc.claimed("call", f"{ev['who']}>{ev['to']}"):
        return "already asked this turn"
    return None


def claim(ev, bc):
    bc.claim("call", f"{ev['who']}>{ev['to']}", ev["word"])


def apply(ev, bc):
    return [("call", ev)]


def narr(ev, bc):
    return None            # the machine's change line says it (turn.call_op)
