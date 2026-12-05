"""v2 · Wingman skill pc/wardrobe (10-18 WARDROBE · /ชุด ห้อง PC) — the player-character's clothes by where and when:
Actors/pc/wardrobe.json. The PC's clothes are seen, never chosen for them on the page (the machine changes a look off
the page, when they move). Logic: skills/npc/wardrobe.py."""
from ..npc.wardrobe import SCHEMA, EXAMPLE, DESC, writes

ID = "wardrobe"
ROOM = "pc"
NAME = {"th": "ชุด", "en": "wardrobe"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:looks", "places", "vars", "wardrobe"]
PROMPT = "pc/wardrobe.txt"
GATE = "white"


def to_writes(proposal: dict, ctx: dict) -> list:
    return writes(proposal, ctx, "pc", lambda th, en: {"th": f"ตัวละครของคุณ › {th}", "en": f"Your character › {en}"})
