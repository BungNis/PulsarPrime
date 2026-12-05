"""v2 · Wingman skill npc/looks (8D-D1 · /รูปพรรณ) — how a person looks: Actors/<who>/looks.json. The PC room's
/รูปพรรณ rule for any person (_common.mirror): height · skin · hair · eyes · face · beard · signature 1-3."""
from ._common import mirror
from ..pc import looks as PCL

ID = "looks"
ROOM = "npc"
NAME = {"th": "รูปพรรณ", "en": "looks"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = PCL.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:looks"]
PROMPT = "npc/looks.txt"
GATE = "white"
SCHEMA = PCL.SCHEMA
EXAMPLE = {"height_cm": 158, "skin": "ขาวอมชมพู", "hair": {"color": "แดงอมทอง", "cm": 40, "texture": "หยักศก", "style": "เกล้ามวย"},
           "eyes": {"l": "เขียว", "r": "เขียว"}, "face": "แก้มกลม ตาเรียว", "signature": ["ผมแดงเกล้ามวย", "ร่างท้วม"],
           "note": "เตี้ยท้วม ผมแดงเกล้ามวย ตาเขียว"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCL, proposal, ctx)
