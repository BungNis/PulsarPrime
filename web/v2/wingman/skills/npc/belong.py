"""v2 · Wingman skill npc/belong (8D-D4 · /สังกัด) — the faction a person belongs to and their rank there: identity.json
faction + rank (factions.py: the card is the membership list). Only factions that exist, a rank of that faction — the PC
room's rule for membership (_common.mirror). Standing/bounty are the PC's alone (World/factions/<id>/standing.json is
toward the PC), so this skill has no standing."""
from ._common import mirror
from ..pc import belong as PCB

ID = "belong"
ROOM = "npc"
NAME = {"th": "สังกัด", "en": "belonging"}
GROUP = {"th": "สังคม", "en": "Social"}
DESC = {"th": "กลุ่ม/ฝ่ายที่สังกัด · ยศ", "en": "the faction they belong to · rank"}
READS = ["meta", "draft:npc", "actor:@:identity", "factions"]
PROMPT = "npc/belong.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"member": {"type": "object", "additionalProperties": False, "required": ["faction"],
                                    "properties": {"faction": _S(40), "rank": _S(40), "name": _S(80)}}, "note": _S(600)}}
EXAMPLE = {"member": {"faction": "guild", "rank": "ยาม"}, "note": "ยามของสมาคม"}


def to_writes(proposal: dict, ctx: dict) -> list:
    p = {"member": proposal.get("member") or {}, "note": ""}
    out = mirror(PCB, p, ctx)                          # member only — standing is never passed
    if p.get("_need"):                                 # BOOK BK3 · a faction the world lacks → the world room's /ฝ่าย
        proposal["_need"] = p["_need"]
    return out
