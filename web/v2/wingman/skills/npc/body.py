"""v2 · Wingman skill npc/body (8D-D4 · /ร่างกาย) — what a person's body carries from before the story: lost parts ·
lasting wounds (blind/deaf) · scars and marks — Actors/<who>/body.json + marks.json, built by body.py's own functions.
The PC room's rule (_common.mirror)."""
from ._common import mirror
from ..pc import body as PCB

ID = "body"
ROOM = "npc"
NAME = PCB.NAME
GROUP = PCB.GROUP
DESC = PCB.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:body", "actor:@:marks"]
PROMPT = "npc/body.txt"
GATE = "white"
SCHEMA = PCB.SCHEMA
EXAMPLE = PCB.EXAMPLE


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCB, proposal, ctx)
