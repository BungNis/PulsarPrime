"""v2 · Wingman skill npc/skills (8D-D4 · /ทักษะ) — a person's skills with levels: Actors/<who>/skills.json skills.
The PC room's rule (_common.mirror — the same level ceiling at the start)."""
from ._common import mirror
from ..pc import skills as PCK

ID = "skills"
ROOM = "npc"
NAME = PCK.NAME
GROUP = PCK.GROUP
DESC = PCK.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:skills"]
PROMPT = "npc/skills.txt"
GATE = "white"
SCHEMA = PCK.SCHEMA
EXAMPLE = PCK.EXAMPLE


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCK, proposal, ctx)
