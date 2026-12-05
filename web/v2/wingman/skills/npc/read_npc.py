"""v2 · Wingman skill npc/read_npc (8D-D5 · /อ่านตัวละคร) — KIND "draft": a draft of the story's people (text pasted after
the command, else PP_Page/npc_setting.md) goes to the NPC room's talker, which reads it back (who · what it settles ·
what is unclear · what is missing) with the save bar under it — the same lane as /อ่านโลก and the PC room's."""
ID = "read_npc"
ROOM = "npc"
KIND = "draft"
NAME = {"th": "อ่านตัวละคร", "en": "read people draft"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "วางร่างตัวละครต่อท้ายคำสั่ง วิงแมนอ่านกลับแล้วเสนอบันทึก", "en": "paste a people draft after the command — read back, then a save offer"}
READS = ["draft:npc"]
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []
