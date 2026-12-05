"""v2 · Wingman skill npc/lewd (10-19 LEWD · /ลามก) — how ONE adult NPC does lewd things on their own when they think nobody
sees (web/v2/lewd.py): Actors/<who>/lewd.json `word` (the chance per game hour below the urge — the urge itself, arousal
≥ 70 = 100, is the world's table) · `bold` (in front of others too) · `fav.<act>` (× how often that act is picked) ·
`never.<act>` · `to.<id>` (× who it is about — 0 = never them). Everything here is 🟢: the machine rolls, picks, leaves
the trace, takes the thing for real; the Narrator only writes what the PC meets. ⛔ Mature mode, adults only."""
from ._common import who_of, addr
from .intim import allowed

ID = "lewd"
ROOM = "npc"
MATURE_ONLY = True
NAME = {"th": "ลามก", "en": "lewd acts"}
GROUP = {"th": "ความสามารถ", "en": "Abilities"}
DESC = {"th": "ทำเรื่องลามกเองตอนคิดว่าไม่มีใครเห็น — โอกาสต่อชั่วโมง · ชอบ/ไม่ทำท่าไหน · นึกถึงใคร · กล้าทำต่อหน้าคน (โหมดผู้ใหญ่ · เครื่องสุ่มเอง)",
        "en": "lewd things on their own when they think nobody sees — chance per hour · favourite / never acts · who it is about · bold in front of others (mature mode · the machine rolls)"}
READS = ["meta", "actor:@:identity", "lewd"]
PROMPT = "npc/lewd.txt"
GATE = "white"
_X = {"type": "number", "minimum": 0, "maximum": 10}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"word": {"enum": __import__("web.v2.lewd", fromlist=["x"]).words() + ["คิดเอง"]},
                         "bold": {"type": "boolean"},
                         "fav": {"type": "object", "additionalProperties": _X},
                         "never": {"type": "array", "maxItems": 40, "items": {"type": "string", "maxLength": 40}},
                         "to": {"type": "object", "additionalProperties": _X},
                         "drop": {"type": "array", "maxItems": 40, "items": {"type": "string", "maxLength": 50}},
                         "note": {"type": "string", "maxLength": 900}}}
EXAMPLE = {"word": "บ่อย", "fav": {"steal_under": 3}, "never": ["bold_flash"], "to": {"pc": 3},
           "note": "ชอบขโมยชุดชั้นใน · นึกถึง PC เป็นหลัก"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import lewd as LW
    who = who_of(ctx)
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    if not who or not allowed({"meta": reads.get("meta"), "actor:@:identity": reads.get("actor:@:identity")}, db):
        return []
    known = set(LW.acts(db)) if db is not None else {r["id"] for r in LW.table()["acts"]}
    people = {x["id"] for x in ((reads.get("lewd") or {}).get("household") or [])} | {"pc"} if db is not None else {"pc"}
    fp = f"Actors/{who}/lewd.json"
    ad = lambda th, en: addr(ctx, f"ลามก › {th}", f"lewd › {en}")
    out, notes = [], []
    w = proposal.get("word")
    if isinstance(w, str) and w in LW.words() + ["คิดเอง"]:
        out.append({"file": fp, "key": "word", "value": None if w == "คิดเอง" else w, "big": False,
                    "address": ad(f"โอกาสต่อชั่วโมง {w}", f"chance {w}")})
        notes.append(f"🟢 โอกาส {w}" + (f" = {LW.table()['words'][w]}% ต่อชั่วโมงเกม" if w in LW.table()["words"] else " (เครื่องคิดจากตัวละคร)")
                     + " · อารมณ์ ≥ 70 = 100% เสมอ (ตารางโลก)")
    if isinstance(proposal.get("bold"), bool):
        b = proposal["bold"]
        out.append({"file": fp, "key": "bold", "value": True if b else None, "big": False,
                    "address": ad("ทำต่อหน้าคนได้" if b else "ทำเฉพาะตอนไม่มีใครเห็น", "bold" if b else "not bold")})
    for k, x in (proposal.get("fav") or {}).items():
        if k not in known:
            notes.append(f"🔴 ไม่มีท่า {k!r} ในรายการ (เพิ่มท่าใหม่ได้ที่ห้องโลก /ลามก)")
            continue
        out.append({"file": fp, "key": f"fav.{k}", "value": None if float(x) == 1 else x, "big": False,
                    "address": ad(f"{k} ×{x}", f"{k} ×{x}")})
    for k in proposal.get("never") or []:
        if k not in known:
            notes.append(f"🔴 ไม่มีท่า {k!r} ในรายการ")
            continue
        out.append({"file": fp, "key": f"never.{k}", "value": True, "big": False, "address": ad(f"ไม่ทำ {k}", f"never {k}")})
    for k, x in (proposal.get("to") or {}).items():
        if k not in people:
            notes.append(f"🔴 {k!r} ไม่ได้อยู่บ้านเดียวกัน — เป้าได้แค่คนในบ้าน: {', '.join(sorted(people))}")
            continue
        out.append({"file": fp, "key": f"to.{k}", "value": x, "big": False, "address": ad(f"เป้า {k} ×{x}", f"about {k} ×{x}")})
    for d in proposal.get("drop") or []:
        d = str(d).strip()
        head, _, rest = d.partition(".")
        if d in ("word", "bold") or (head in ("fav", "never", "to") and rest):
            out.append({"file": fp, "key": d, "value": None, "big": False, "address": ad(f"ลบ {d}", f"drop {d}")})
        else:
            notes.append(f"🔴 drop {d!r}: word · bold · fav.<ท่า> · never.<ท่า> · to.<id>")
    if notes:
        proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\nเครื่องตรวจแล้ว: " + "\n".join(notes)).strip()
    return out
