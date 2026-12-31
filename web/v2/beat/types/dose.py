"""`dose` — SUBSTANCE B3 (11-12): one person gives another a drug THIS turn (a drink, an injection, food, a gas).

The item must really be held by `who` and must really carry a substance the world has. The engine lays the dose on the
receiver's body (`subs.dose`), consumes one, and tells the Narrator the sign — it never chooses the player's words or
decisions (the PC's mind is the player's; the inhibitor kind may only make the BODY/talk slip, and the player may resist
by typing it). Consent is the story's own: willing · pressed · forced · asleep, the same words a sex label uses.
"""
from ... import goods as G
from ... import subs as SB
from ... import items as IT

T = "dose"
MATURE = True
PROMPT_LINE = ("one adult gives another a drug THIS turn — item = a thing in the giver's hands that carries a substance "
               "(ids from [ITEMS]; a drug made in the fiction may be created by an item label first), how = drink|inject|"
               "food|gas|other, consent = willing|pressed|forced|asleep. Only when the story really puts it in someone's "
               "body this turn — not for talk about a drug. The receiver's body responds; the PC's own words and choices "
               "stay the player's.")
EXAMPLE = {"t": "dose", "who": "marta", "to": "pc", "item": "potion", "how": "drink", "consent": "willing"}


def schema():
    return {"who": ("actor",), "to": ("actor",), "item": ("text", 40),
            "how": ("opt_enum", ["drink", "inject", "food", "gas", "other"]),
            "consent": ("opt_enum", ["willing", "pressed", "forced", "asleep"])}


def drugs_of(led, who) -> list:
    """[(thing id, its kind row)] — the things `who` has that carry a substance."""
    out = []
    for r in led.box(who)["rows"]:
        k = led.kind(r["k"]) or {}
        if k.get("substance") and int(r.get("n") or 0) > 0 and r["k"] not in [x for x, _ in out]:
            out.append((r["k"], k))
    return out


def held_drug(led, who, what):
    """ZOMFIX 12-30 · ตึกปิดตาย T6: the planner named the substance ([SUBSTANCES] id) and not the thing in the hand, and the
    dose was thrown away. A substance id or the drug's own name → the thing `who` holds that is it · else `what` as sent."""
    if (led.kind(what) or {}).get("substance") and led.count(who, what) > 0:
        return what
    w = str(what).strip()
    from ... import subs as SB
    drug = lambda k: str((SB.get(led.db, k.get("substance")) or {}).get("name") or "").strip()
    got = [i for i, k in drugs_of(led, who) if w in (str(k.get("substance")), str(k.get("name") or "").strip(), drug(k))]
    return got[0] if len(got) == 1 else what


def validate(ev, bc):
    from ... import intim as IN
    who, to = ev["who"], ev["to"]
    if who == to:
        return "a dose needs a giver and a receiver"
    for a in (who, to):
        if not bc.in_scene(a):
            return f"{a} is not in the scene"
        if not IN.adult(bc.save, a, bc.now_min):
            return f"{a} is not an adult"
    led = bc.ledger()
    ev["item"] = held_drug(led, who, ev["item"])
    kind = led.kind(ev["item"])
    if not kind:
        return f"no thing {ev['item']!r} in the story"
    if not kind.get("substance") or not SB.get(bc.save.db, kind.get("substance")):
        return f"{ev['item']!r} is not a drug"
    if led.count(who, ev["item"]) < 1:
        return f"{who} does not hold {ev['item']!r}"
    if bc.claimed("dose", to) is not None:
        return "one dose per person per turn"
    return None


def claim(ev, bc):
    bc.claim("dose", ev["to"], ev["item"])


def apply(ev, bc):
    return [("dose", ev)]


def narr(ev, bc):
    return None            # the [SUBSTANCE] line is made after the dose really lands
