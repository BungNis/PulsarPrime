"""v2 · Wingman skill npc/tier (8D-D5 · /ระดับ) — how important a person is: identity.tier (main · support · extra — the
author's start; tiers.py moves it by play after hysteresis) and tier_lock (the author's word that wins over play). The tier
decides who the models are told about each turn (5.10: main people ride in the cached layer). Unlock = tier_lock dropped."""
from ._common import who_of, addr

ID = "tier"
ROOM = "npc"
NAME = {"th": "ระดับ", "en": "tier"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "หลัก · รอง · ประกอบ · ล็อกไม่ให้เลื่อนเอง", "en": "main · support · extra · lock it against play"}
READS = ["meta", "draft:npc", "actor:@:identity"]
PROMPT = "npc/tier.txt"
GATE = "white"
TIERS = ["main", "support", "extra"]
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["tier", "note"],
          "properties": {"tier": {"type": "string", "enum": TIERS}, "lock": {"type": "boolean"},
                         "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"tier": "main", "lock": True, "note": "ตัวหลักของเรื่อง ล็อกไว้"}
WORD = {"main": "หลัก", "support": "รอง", "extra": "ประกอบ"}


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    t = proposal.get("tier")
    if not who or t not in TIERS:
        return []
    fp = f"Actors/{who}/identity.json"
    out = [{"file": fp, "key": "tier", "value": t, "big": False, "address": addr(ctx, f"ระดับ › {WORD[t]}", f"Tier › {t}")}]
    card = ((ctx or {}).get("reads") or {}).get("actor:@:identity") or {}
    if proposal.get("lock") is True:
        out.append({"file": fp, "key": "tier_lock", "value": t, "big": False, "address": addr(ctx, f"ล็อกระดับ › {WORD[t]}", f"Tier lock › {t}")})
    elif proposal.get("lock") is False and card.get("tier_lock"):
        out.append({"file": fp, "key": "tier_lock", "value": None, "big": False, "address": addr(ctx, "ปลดล็อกระดับ", "Tier unlocked")})
    return out
