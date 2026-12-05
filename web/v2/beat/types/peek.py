"""`peek` — the PC secretly watches or listens to a room next door this turn (10-25 PEEK P2 · แผนช่วยตัวเองต่อเนื่อง
แอบดู และทะเบียนประเภทพลัง).

    who (the PC) · at (the room watched: next door, or the one the PC creeps into) · how (ear · crack · inside)

The machine reads the player's stealth words at ① already (lewd.peeks); this label is the planner's word for a line those
words missed ("เลื่อนประตูออกนิดเดียวแล้วมองเข้าไป"). Whoever is at something in that room: the ENGINE rolls whether they
notice (lewd.peek_resolve) and tells the Narrator — the plan never decides it. Offered in mature mode only.
"""
T = "peek"
PROMPT_LINE = ("the PC secretly watches/listens to a room next door THIS turn (not walking in openly): at = that room, how = "
               "ear (listening at the door) · crack (peeking through a gap) · inside (creeping into it) — the engine decides "
               "whether anyone there notices; never write that yourself")
EXAMPLE = {"t": "peek", "who": "pc", "at": "room", "how": "crack"}


def offered(save) -> bool:
    from ... import intim as IN
    return IN.mature(save)


def schema():
    return {"who": ("actor",), "at": ("place",), "how": ("enum", ["ear", "crack", "inside"])}


def validate(ev, bc):
    from ... import lewd as L
    if ev["who"] != "pc":
        return "only the PC peeks with this label"
    s = bc.save
    at = ev["at"]
    if at == bc.here:
        return "that is the room the PC is in — no peeking needed"
    par = L._parent(s, bc.here)
    if not ((par and L._parent(s, at) == par) or L._parent(s, at) == bc.here):
        return f"{at} is not next door to the PC (same building/place, or a room inside where the PC stands)"
    if bc.claimed("peek", "pc"):
        return "one peek per turn"
    return None


def claim(ev, bc):
    bc.claim("peek", "pc", ev["at"])


def apply(ev, bc):
    return []                                   # the turn reads the label at ④ (lewd_arrive) — no op of its own


def narr(ev, bc):
    return None                                 # the [LEWD] line the engine writes after its roll says it
