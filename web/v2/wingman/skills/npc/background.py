"""v2 · Wingman skill npc/background (8D-D1 · /ภูมิหลัง · plan 11.1) — a person's past (identity.about, on the cast card
every turn they are in the scene) + how they TALK (speech.json · speech.py 5B). The PC room's rule (_common.mirror)."""
from ._common import mirror
from ..pc import background as PCB

ID = "background"
ROOM = "npc"
NAME = {"th": "ภูมิหลัง", "en": "background"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = PCB.DESC
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:speech", "actors"]
PROMPT = "npc/background.txt"
GATE = "white"
SCHEMA = PCB.SCHEMA
EXAMPLE = {"about": "ม่ายจากเมืองหลวง ซื้อโรงเตี๊ยมด้วยเงินมรดกของสามี ปากร้ายแต่ใจดี รู้เรื่องทุกคนในตลาด",
           "speech": {"lang_gender": "f", "narr": "นาง", "register": "กันเอง", "base": {"self": "ข้า", "end": "จ้ะ", "freq": "often"},
                      "call": {"younger": "เจ้าหนู", "peer": "เจ้า"}},
           "note": "ม่ายเจ้าของโรงเตี๊ยม พูดกันเอง ข้า/จ้ะ"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return mirror(PCB, proposal, ctx)
