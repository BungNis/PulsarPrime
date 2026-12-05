"""v2 W6 (10-10) · Wingman skill npc/place (/ที่อยู่) — one person's own places: home · room · vehicle (+ who owns it,
whether it moves) → World/places/<id>/place.json + Actors/<who>/identity.json home. Runs before /ตารางชีวิต so the
routine can name the new home in the same press. Logic shared with the PC room: skills/_own_place.py."""
from .. import _own_place as OP
from ._common import who_of, addr

ID = "place"
ROOM = "npc"
NAME = {"th": "ที่อยู่", "en": "own places"}
GROUP = {"th": "ชีวิต", "en": "Life"}
DESC = {"th": "บ้าน · ห้อง · ยาน/พาหนะของคนนี้ · ใครเป็นเจ้าของ", "en": "home · room · vehicle · who owns it"}
READS = ["meta", "draft:npc", "actor:@:identity", "places", "actors", "factions"]
PROMPT = "npc/place.txt"
GATE = "white"
SCHEMA = OP.SCHEMA
EXAMPLE = {"places": [{"id": "sample_shop_room", "name": "ห้องหลังร้าน", "parent": "sample_shop", "layer_name": "ห้อง",
                       "about": "ห้องนอนเล็กหลังร้าน", "can": ["sleep"], "outdoor": False, "owner": "self", "home": True}],
           "note": "นอนห้องหลังร้านของตัวเอง"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return OP.writes(proposal, ctx, who_of(ctx), "", lambda th, en: addr(ctx, th, en))
