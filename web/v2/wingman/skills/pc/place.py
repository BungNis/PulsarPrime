"""v2 W6 (10-10) · Wingman skill pc/place (/ที่อยู่) — the PC's own places: home · room · vehicle (+ who owns it, whether
it moves) → World/places/<id>/place.json + Actors/pc/identity.json home (skipper.base_of: where a time skip sends the PC).
Logic shared with the NPC room: skills/_own_place.py."""
from .. import _own_place as OP

ID = "place"
ROOM = "pc"
NAME = {"th": "ที่อยู่", "en": "own places"}
GROUP = {"th": "ชีวิตรอบตัว", "en": "Life around them"}
DESC = {"th": "บ้าน · ห้อง · ยาน/พาหนะของตัวละคร · ใครเป็นเจ้าของ", "en": "home · room · vehicle · who owns it"}
READS = ["meta", "draft:pc", "actor:pc:identity", "places", "actors", "factions"]
PROMPT = "pc/place.txt"
GATE = "white"
SCHEMA = OP.SCHEMA
EXAMPLE = {"places": [{"id": "sample_ship", "name": "ยานขนส่งครอบครัว", "parent": "sample_dock", "layer_name": "ยาน",
                       "about": "ยานขนส่งเล็กของครอบครัว มีห้องเครื่องกับห้องนอนสองห้อง", "can": ["sleep", "eat", "talk"],
                       "outdoor": False, "mobile": True, "owner": "self", "home": True}],
           "note": "ยานขนส่งของครอบครัวเป็นบ้านของตัวละคร"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return OP.writes(proposal, ctx, OP.PC, "",
                     lambda th, en: {"th": f"ตัวละครของคุณ › {th}", "en": f"Your character › {en}"})
