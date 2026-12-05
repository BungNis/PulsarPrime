"""v2 · Wingman skill npc/gear (8D-D3 · /ของติดตัว) — what a person carries, wears and holds: Actors/<who>/items.json rows.
The PC room's rule (_common.mirror — catalog kinds only · money one row · worn/held as pieces) + a shop's stock rows
(at "stock", /อาชีพ's) kept as they are: the carried list never empties the shop."""
from ._common import mirror
from ..pc import gear as PCG

ID = "gear"
ROOM = "npc"
NAME = {"th": "ของติดตัว", "en": "gear"}
GROUP = {"th": "ชีวิต", "en": "Life"}
DESC = PCG.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:items", "catalog"]
PROMPT = "npc/gear.txt"
GATE = "white"
SCHEMA = PCG.SCHEMA
EXAMPLE = {"items": [{"k": "bread", "n": 1, "at": "bag"}, {"k": "cloak", "n": 1, "at": "wear:outer"}], "money": 40,
           "note": "ผ้ากันเปื้อน กุญแจห้อง เงินทอนนิดหน่อย"}


def to_writes(proposal: dict, ctx: dict) -> list:
    ws = mirror(PCG, proposal, ctx)
    cur = (((ctx or {}).get("reads") or {}).get("actor:@:items") or {}).get("rows") or []
    stock = [r for r in cur if isinstance(r, dict) and r.get("at") == "stock"]
    for w in ws:
        if w.get("key") == "rows" and stock:
            w["value"] = list(w["value"]) + stock
    return ws
