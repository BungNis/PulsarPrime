"""v2 · Wingman skill plot/import_src (8F · /นำเข้าเนื้อเรื่อง) — KIND "draft" + IMPORT: the author names a source — a Wikipedia /
Fandom page link, or text pasted after the command (a file comes through the composer's attach button) — and the
import pipe (wingman/importer.py) turns it into clean text + where it came from; this room's talker reads it back and
the save bar stores it through this room's own skills, every field stamped with its source (via import)."""
ID = "import_src"
ROOM = "plot"
KIND = "draft"
IMPORT = True
NAME = {"th": "นำเข้าเนื้อเรื่อง", "en": "import"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "นำเข้าจากลิงก์ Wikipedia/Fandom หรือข้อความที่วาง (ไฟล์/การ์ด SillyTavern ใช้ปุ่มแนบ)",
        "en": "import from a Wikipedia/Fandom link or pasted text (files / SillyTavern cards: the attach button)"}
READS = ["draft:plot"]
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []
