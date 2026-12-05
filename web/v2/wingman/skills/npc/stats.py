"""v2 · Wingman skill npc/stats (8D-D4 · /ค่าพื้นฐาน) — a person's six base values, stored as xp per skill category in
Actors/<who>/skills.json (skills.py: base = race base_mods + category xp ÷ 50 — no direct field). The PC room's rule
(_common.mirror)."""
from ._common import mirror
from ..pc import stats as PCS

ID = "stats"
ROOM = "npc"
NAME = PCS.NAME
GROUP = PCS.GROUP
DESC = PCS.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:skills"]
PROMPT = "npc/stats.txt"
GATE = "white"
SCHEMA = PCS.SCHEMA
EXAMPLE = PCS.EXAMPLE


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCS, proposal, ctx)
