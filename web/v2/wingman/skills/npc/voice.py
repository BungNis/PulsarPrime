"""v2 W12 (10-10) · Wingman skill npc/voice (/น้ำเสียง) — one person's voice register (speech.json timbre · melodic) and, since VOICEPLAY V5
(12-22), the card's voice SECTION (speech.json "voice"). The PC room's rule (_common.mirror)."""
from ._common import mirror
from ..pc import voice as PCV

ID = "voice"
ROOM = "npc"
NAME = PCV.NAME
GROUP = PCV.GROUP
DESC = PCV.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:speech", "actor:@:persona"]
PROMPT = "npc/voice.txt"
GATE = "white"
SCHEMA = PCV.SCHEMA
EXAMPLE = PCV.EXAMPLE | {"timbre": "resonant", "melodic": False, "note": "เสียงทุ้มต่ำ มีลมอก"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCV, proposal, ctx)
