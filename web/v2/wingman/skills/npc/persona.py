"""v2 · Wingman skill npc/persona (8D-D2 · /นิสัย · CARDSTANDARD C3 12-03) — a person's sides in words: the PC room's rule
(pc/persona · _common.mirror). Before C3 this skill set the Big Five numbers + one traits list; the numbers are now hidden and
come from the words (K3) — an old card's numbers stay as the base (persona.load), its traits read as the normal face."""
from ._common import mirror
from ..pc import persona as PCP

ID = "persona"
ROOM = "npc"
NAME = PCP.NAME
GROUP = PCP.GROUP
DESC = PCP.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:persona", "actor:@:goals", "file:World/rules/traits.json"]
PROMPT = "npc/persona.txt"
GATE = "white"
SCHEMA = PCP.SCHEMA
EXAMPLE = {"faces": {"normal": {"traits": ["gossipy", "generous", "hot_tempered"], "text": "ช่างพูด ใจกว้าง ขี้โมโห"},
                     "close": {"traits": ["kind"], "text": "ใจอ่อนกับคนที่ไว้ใจ"}},
           "lines": ["harm_child"], "goal_short": "เก็บเงินซ่อมหลังคาก่อนหน้าฝน", "note": "ช่างพูด ใจกว้าง ขี้โมโห · กับคนสนิทใจอ่อน"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCP, proposal, ctx)
