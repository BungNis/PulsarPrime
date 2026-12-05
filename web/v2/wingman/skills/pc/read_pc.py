"""v2 · Wingman skill pc/read_pc (8C-C5 · /อ่านตัวละคร) — KIND "draft": the character draft (text pasted after the
command, else PP_Page/pc_setting.md) goes to the PC room's talker, which reads it back (what it settles · what is
unclear · what is missing) with the save bar under it — the same lane as /อ่านโลก (orchestrator._draft_of)."""
ID = "read_pc"
ROOM = "pc"
KIND = "draft"
NAME = {"th": "อ่านตัวละคร", "en": "read character draft"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "วางร่างตัวละครต่อท้ายคำสั่ง วิงแมนอ่านกลับแล้วเสนอบันทึก", "en": "paste the character draft after the command — read back, then a save offer"}
READS = ["draft:pc"]
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []
