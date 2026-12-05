"""v2 · Wingman skill npc/secret (8D-D2 · /ความลับ) — what a person hides: a row of World/secrets.json, the machine's own
secret registry ({id, about, known_by}) — the Auditor sees every row with who knows it, and a mind-read moves the PC
into known_by (turn._learn_secret). The row's id is s_<who>_<n>; known_by always holds the owner (+ anyone who shares it).
Writes the whole list (key "secrets"): this person's rows replaced, everyone else's kept as they were."""
from ._common import who_of, addr

ID = "secret"
ROOM = "npc"
NAME = {"th": "ความลับ", "en": "secrets"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "เรื่องที่คนนี้ปิดไว้ · ใครรู้ด้วย", "en": "what they hide · who else knows"}
READS = ["meta", "draft:npc", "actor:@:identity", "file:World/secrets.json", "actors"]
PROMPT = "npc/secret.txt"
GATE = "white"
FILE = "World/secrets.json"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["secrets", "note"],
          "properties": {"secrets": {"type": "array", "maxItems": 4, "items": {
              "type": "object", "additionalProperties": False, "required": ["about"],
              "properties": {"about": {"type": "string", "maxLength": 300},
                             "known_by": {"type": "array", "maxItems": 8, "items": {"type": "string", "maxLength": 40}}}}},
              "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"secrets": [{"about": "มาร์ธาซื้อโรงเตี๊ยมด้วยเงินที่ขโมยจากสามีที่ตายไป", "known_by": ["gerd"]}],
           "note": "ความลับเรื่องเงินซื้อโรงเตี๊ยม แกร์ดรู้ด้วย"}


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    people = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)} or None
    rows = [r for r in ((reads.get(f"file:{FILE}") or {}).get("secrets") or []) if isinstance(r, dict)]
    mine = f"s_{who}_"
    others = [r for r in rows if not str(r.get("id") or "").startswith(mine)]
    new = []
    for i, x in enumerate(proposal.get("secrets") or [], 1):
        about = str(x.get("about") or "").strip()
        if not about:
            continue
        kb = [who] + [k for k in dict.fromkeys(str(y).strip() for y in x.get("known_by") or [])
                      if k and k != who and (people is None or k in people)]
        new.append({"id": f"{mine}{i}", "about": about, "known_by": kb})
    if not new and "secrets" not in proposal:
        return []
    return [{"file": FILE, "key": "secrets", "value": others + new, "big": False, "address": addr(ctx, "ความลับ", "Secrets")}]
