"""v2 · Wingman skill npc/reveal (8D-D5 · /การเปิดเผย · plan 11 ③) — what the player may learn about a person and how:
identity.reveal {field: open · learn · secret · author} over the defaults of data/npc/reveal.json (open = seen at once ·
learn = when the story tells it · secret = only when their secret opens · author = never on the player's screen) + alias
(what a stranger calls them before the name is learned). reveal.py: the narrator gets everything with "do not reveal"
marks, the player's screen only what the PC knows. Only fields that differ from the default are written."""
import json
from pathlib import Path

from ._common import who_of, addr

ID = "reveal"
ROOM = "npc"
NAME = {"th": "การเปิดเผย", "en": "reveal"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "ผู้เล่นรู้อะไรได้เมื่อไร (เห็นเลย · รู้ในเรื่อง · ลับ · ผู้เขียนเท่านั้น) · ชื่อที่คนแปลกหน้าเรียก",
        "en": "what the player can learn and when (open · learn · secret · author only) · a stranger's name for them"}
READS = ["meta", "draft:npc", "actor:@:identity"]
PROMPT = "npc/reveal.txt"
GATE = "white"
FIELDS = ["name", "role", "looks", "age", "about", "home", "secret", "tier", "notes"]     # = data/npc/reveal.json fields
STATES = ["open", "learn", "secret", "author"]
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"reveal": {"type": "object", "additionalProperties": False,
                                    "properties": {f: {"type": "string", "enum": STATES} for f in FIELDS}},
                         "alias": {"type": "string", "maxLength": 60}, "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"reveal": {"name": "secret", "about": "secret"}, "alias": "ชายสวมหน้ากากเงิน",
           "note": "ชื่อจริงและอดีตเป็นความลับ คนทั่วไปเรียกว่าชายหน้ากากเงิน"}


def _defaults() -> dict:
    p = Path(__file__).resolve().parents[3] / "data" / "npc" / "reveal.json"
    return json.loads(p.read_text(encoding="utf-8"))["fields"]


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    if not who:
        return []
    fp = f"Actors/{who}/identity.json"
    d = _defaults()
    card = ((ctx or {}).get("reads") or {}).get("actor:@:identity") or {}
    cur = dict(card.get("reveal") or {})
    want = {f: s for f, s in (proposal.get("reveal") or {}).items() if f in FIELDS and s in STATES}
    new = {f: s for f, s in dict(cur, **want).items() if s != d.get(f)}       # a field back at its default needs no override
    out = []
    if want and new != cur:
        words = " · ".join(f"{f}={s}" for f, s in sorted(new.items())) or "ค่าตั้งต้น"
        out.append({"file": fp, "key": "reveal", "value": new or None, "big": False,
                    "address": addr(ctx, f"การเปิดเผย › {words}", f"Reveal › {words}")})
    alias = str(proposal.get("alias") or "").strip()
    if alias:
        out.append({"file": fp, "key": "alias", "value": alias, "big": False, "address": addr(ctx, "ชื่อที่คนแปลกหน้าเรียก", "What strangers call them")})
    return out
