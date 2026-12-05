"""② social — the people here: talk (class 5 · a stranger adds the 'stranger' tag) · help someone hurt · keep away
from someone feared or resented · have it out over an open grudge. The relationship weighs each (brain.rel_mult)."""
from fractions import Fraction

from .. import actions, option, _state
from ...scene import PC

SRC = "social"


def _hurt(m, who) -> bool:
    from ... import body as B
    k = ("hurt", who, m.now)                                 # 5.10 · a crowd of 16 loaded each body 15 times
    if k not in m.memo:
        hurt = False
        if who == PC or who in m.save.actors:
            bd = B.load(m.save.db, who)
            hurt = bool(bd["wounds"]) and B.pain(bd["wounds"], m.now) >= 45
        m.memo[k] = hurt
    return m.memo[k]


def named(m) -> bool:
    """The player's line names this person (name · alias · role) — talking to them now, not a conversation going on."""
    c = m.card
    return any(x and x in m.player_input for x in (c.get("name"), c.get("short"), c.get("alias"), c.get("role")))


def bored(m, a) -> Fraction:
    """10-20 BORED (เจ้านาย: "ยูกิมันอยู่ตลอดเลยแทบไม่ไปไหน" — หาทำ T33-T35: attend:pc 59 vs breakfast 20, renewed every
    hour because he spoke to the PC the turn before) · hanging on the PC with nobody turning to them: each full hour of it
    × bored_x (hour 2 ½ · hour 3 ¼ …) so the day takes them back · named in the player's line = full again."""
    d = _state(m).get("doing") or {}
    if not a.get("bored_x") or d.get("key") != f"attend:{PC}" or named(m):
        return Fraction(1)
    hours = max(0, int(m.now) - int(d.get("from", d.get("since", m.now)))) // 60
    return Fraction(str(a["bored_x"])) ** hours


def addressed(m) -> bool:
    """The player turns to this person: their name / alias / role in the line, or they were talking with the PC on the
    last turn (a conversation goes on until someone ends it)."""
    c = m.card
    if any(x and x in m.player_input for x in (c.get("name"), c.get("alias"), c.get("role"))):
        return True
    if m.aid in m.talking:
        return True
    # W17 · going along with the PC (a held attend — the Auditor's pick, or its 'other' with the PC): it lasts its hour
    # though nobody says their name (walking into the forest together in silence)
    d = _state(m).get("doing") or {}
    return d.get("key") == f"attend:{PC}" and m.now < int(d.get("until", 0))


def options(m) -> list:
    out = []
    for who in m.present:
        if who in m.asleep_ids:                              # nobody chats with, helps or confronts a sleeper
            continue
        rec = m.rel_now(who)
        for a in actions().values():
            if a["src"] != SRC:
                continue
            if a.get("when") == "target_hurt" and not _hurt(m, who):
                continue
            if a.get("when") == "grudge_open" and not (rec and rec.get("open")):
                continue
            if a.get("when") == "addressed" and not (who == PC and addressed(m)):
                continue
            urg = Fraction(str(a.get("urg", 0.5)))
            bx = bored(m, a) if a.get("when") == "addressed" else Fraction(1)
            urg *= bx
            if a.get("again_x") and rec and rec.get("together") == m.day:
                urg *= Fraction(str(a["again_x"]))           # already spent time together today
            o = option(a["id"], urg=urg, target=who)
            if bx < 1:
                o["bored"] = True                            # 10-20 BORED · not the PC engaging them any more (decide W17)
            if a["id"] == "chat" and not (rec and rec["axes"]["bond"] > 0):
                o["tags"] = o["tags"] + ["stranger"]
            if who == PC and a["id"] in ("confront",):
                o["stakes"] = sorted(set(o["stakes"]) | {"touch_pc"})
            out.append(o)
    return out
