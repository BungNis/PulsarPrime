"""v2 · Wingman skill npc/fill (8D-D5 · /รอเติม) — KIND "read": who is still waiting to be filled (a skeleton from the PC
room's /ความสัมพันธ์, or anyone short of identity · looks · personality — npcs.roster's derived "pending") and what each
one lacks, with the skill that fills it. The author then picks a name (or says "เติมทุกคนเลย") and the talker builds them.
No model, no cards."""
ID = "fill"
ROOM = "npc"
KIND = "read"
NAME = {"th": "รอเติม", "en": "to fill"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "คนที่ยังรอเติม และแต่ละคนขาดอะไร", "en": "who still waits to be filled, and what each one lacks"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def answer(db, ctx: dict) -> str:
    from web.v2.wingman import npcs as NP
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    rows = [r for r in NP.roster(db) if r["pending"]]
    if not rows:
        return "ไม่มีใครรอเติมแล้ว ✓" if lang == "th" else "Nobody is waiting to be filled ✓"
    out = [f"**รอเติม {len(rows)} คน**" if lang == "th" else f"**{len(rows)} waiting to be filled**", ""]
    for i, r in enumerate(rows, 1):
        miss = [row["label"] for row in NP.rows(db, r["id"], lang) if not row["ok"]]
        out.append(f"{i}. **{r['name']}** ({r['role'] or r['id']}) · {r['done']}/{r['total']} — "
                   + ("ขาด: " if lang == "th" else "missing: ") + ", ".join(miss))
    out += ["", "คลิกชื่อในแผงขวาแล้วบอกว่า \"เติมให้เลย\" หรือพิมพ์ \"เติมทุกคนเลย\"" if lang == "th"
            else "Click a name on the right and say \"fill them in\", or type \"fill everyone\""]
    return "\n".join(out)
