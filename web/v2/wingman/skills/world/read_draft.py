"""v2 · Wingman skill world/read_draft (8B-B5 · /อ่านโลก) — KIND "draft": writes nothing itself.

The round takes the world draft — the text pasted after the command, else PP_Page/world_setting.md — as the message and the router sends it to every WRITE skill
it touches (router.txt: "a long draft→every skill it touches") — the same cards → confirm lane as any message. An empty
draft answers the error `no_draft` (nothing to read). The orchestrator does the work (orchestrator._round); this file
only puts the command in the / menu.
"""
ID = "read_draft"
ROOM = "world"
KIND = "draft"
NAME = {"th": "อ่านโลก", "en": "read world draft"}
GROUP = {"th": "ตรวจ/สรุป", "en": "Check & summary"}
DESC = {"th": "วางร่างโลกทั้งก้อนต่อท้ายคำสั่ง แล้วทุกสกิลที่เกี่ยวจะเสนอการ์ด",
        "en": "paste the whole world draft after the command and every skill it touches proposes cards"}
READS = ["draft:world"]
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []
