"""v2 W12 (10-10) · Wingman skill npc/voice (/น้ำเสียง) — one person's voice register (speech.json timbre · melodic).
The PC room's rule (_common.mirror)."""
from ._common import mirror
from ..pc import voice as PCV

ID = "voice"
ROOM = "npc"
NAME = PCV.NAME
GROUP = PCV.GROUP
DESC = PCV.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:speech"]
PROMPT = "npc/voice.txt"
GATE = "white"
SCHEMA = PCV.SCHEMA
EXAMPLE = {"timbre": "resonant", "melodic": False, "note": "เสียงทุ้มต่ำ มีลมอก"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCV, proposal, ctx)
