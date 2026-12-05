"""v2 · Wingman skill pc/mark (MARK M3 · /ป้ายพิเศษ ห้อง PC) — the same special marks for the player-character
(Actors/pc/special_marks.json), body only: the PC's mind is the player's ([VOICE_PC_WALL] · เจ้าของใจ PC คือผู้เล่น) — the words
say what the body does, never what the PC decides or feels. Logic: skills/npc/mark.py."""
from ..npc.mark import SCHEMA, EXAMPLE, writes

ID = "mark"
ROOM = "pc"
NAME = {"th": "ป้ายพิเศษ", "en": "special marks"}
GROUP = {"th": "ร่างกาย", "en": "Body"}
DESC = {"th": "สถานะพิเศษของร่างกาย PC — ติดเมื่อเข้าเงื่อนไข ผู้เล่าเขียนเฉพาะร่างกาย (ใจเป็นของผู้เล่น)",
        "en": "a special state of the PC's body — on when its condition is true, the Narrator writes the body only"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actors", "vars", "special_marks", "mark_presets"]
PROMPT = "pc/mark.txt"
GATE = "yellow"


def to_writes(proposal: dict, ctx: dict) -> list:
    return writes(proposal, ctx, "pc")
