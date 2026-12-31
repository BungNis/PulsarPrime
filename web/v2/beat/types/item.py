"""`item` — a thing changes hands, is eaten/used, or is put on (phase 4 · 4.4). The Auditor names things by
the ids in [ITEMS]; a thing nobody has cannot be used (the label is dropped and the beat becomes "looked for
it and did not find it"). Checked by running it on the plan's ledger — after the labels before it."""
from ... import goods as G
from ...items import Refuse

T = "item"
PROMPT_LINE = ("a thing changes hands or is used THIS turn — ids from [ITEMS] (a kind id, or a piece id with @). "
               "take=from the place here · give/drop · steal=from a person, only on the ok path of a rolled act · "
               "loot=from someone asleep/down · eat · use · equip(slot: a wear slot, or L/R/LR for the hands) · unequip · break · "
               "stow=puts it in their OWN bag or pocket, still theirs (drop is only for leaving it behind in the place) · "
               "fill=refills an empty bottle they carry, at real water · "
               "lose=who no longer has it, though nobody here receives it (confiscated, impounded, stolen behind their back, dropped overboard; "
               "to=place:<id> when it is kept somewhere) — also when they only LEARN of it this turn. "
               "earn=pay for work done or a job's advance reaches who THIS turn (what money, n = the sum agreed in the story in the smallest unit, "
               "from = who pays, if here): once per payment, the only way wages reach the purse · "
               "Something found or handed over that is not in [ITEMS] at all: a new short id + new:{name,cat,price_tier} · a thing that is a DRUG "
               "carries substance:<id from [SUBSTANCES]> (optional; a made-up id is refused)")
EXAMPLE = {"t": "item", "op": "take", "who": "pc", "what": "parcel@0.1", "from": "place:room"}


def schema():
    from ...items import economy
    eco = economy()
    return {"op": ("enum", list(G.OPS)), "who": ("actor",), "what": ("text", 60), "n": ("opt_int", 999),
            "from": ("opt_owner",), "to": ("opt_owner",), "slot": ("opt_text", 20),
            "new": ("opt_obj", ("name", "cat", "price_tier")), "substance": ("opt_text", 40)}


def validate(ev, bc):
    led = bc.ledger()
    try:
        G.run_item(ev, led, bc)
    except Refuse as r:
        bc.refusals.append((bc.path, r.code, r.info))
        return f"refused:{r.code}"
    return None


def apply(ev, bc):
    return [("item", ev)]


def narr(ev, bc):
    return None          # the sentence is made when the label runs on the real ledger (④), from what happened
