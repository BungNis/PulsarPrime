"""`trade` — buying and selling (phase 4 · 4.4 · 4.8). The machine prices it (base × the world's economy ×
the shop's markup · a shop buys back at its buyback), checks the money and the stock, and moves both in one
step. Who agrees to sell a treasured thing is phase 5 (the NPC's brain)."""
from ... import goods as G
from ...items import Refuse

T = "trade"
PROMPT_LINE = ("someone in the scene buys from a seller here (a person, or place:<id> for a stall) THIS turn — what = an id "
               "from the seller's goods in [ITEMS]; the engine sets the price and checks the money; never state a price yourself. "
               "pay=barter with offer:{what,n} to swap goods instead of money")
EXAMPLE = {"t": "trade", "buyer": "pc", "seller": "marta", "what": "meal", "n": 1}


def schema():
    return {"buyer": ("actor",), "seller": ("owner",), "what": ("text", 60), "n": ("opt_int", 999),
            "pay": ("opt_enum", ["money", "barter"]), "offer": ("opt_obj", ("what",))}


def validate(ev, bc):
    led = bc.ledger()
    try:
        G.run_trade(ev, led, bc)
    except Refuse as r:
        bc.refusals.append((bc.path, r.code, r.info))
        return f"refused:{r.code}"
    return None


def claim(ev, bc):
    bc.claim("trade", (ev["buyer"], ev["seller"]), ev["what"])    # a paid intimate act looks for this (sex.validate)


def apply(ev, bc):
    return [("trade", ev)]


def narr(ev, bc):
    return None
