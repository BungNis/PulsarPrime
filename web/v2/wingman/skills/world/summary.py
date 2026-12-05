"""v2 · Wingman skill world/summary (8B-B5 · /สรุปโลก) — KIND "read": writes nothing, calls no model.

The completeness panel (gate.evaluate → completeness) printed as one answer: every group the right-hand panel shows,
one line per row with what is set and who set it. The panel and this answer read the SAME function, so they never
disagree.
"""
from pathlib import Path

ID = "summary"
ROOM = "world"
KIND = "read"
NAME = {"th": "สรุปโลก", "en": "world summary"}
GROUP = {"th": "ตรวจ/สรุป", "en": "Check & summary"}
DESC = {"th": "สรุปว่าโลกนี้ตั้งอะไรไว้แล้วบ้าง ใครตั้ง (ไม่แก้อะไร)",
        "en": "what this world has set so far and who set it (changes nothing)"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


_STATUS = {"set": "✓", "default": "·", "unset": "–", "missing": "🔴", "check": "⚠️"}
_BY = {"th": {"author": "คุณตั้ง", "wingman": "วิงแมนเสนอ คุณยืนยัน", "play": "เกิดระหว่างเล่น"},
       "en": {"author": "you", "wingman": "Wingman, confirmed by you", "play": "born in play"}}
_WORD = {"th": {"default": "ค่าตั้งต้น", "unset": "ยังไม่ตั้ง", "missing": "ยังไม่มี (จำเป็น)", "check": "ต้องตรวจ"},
         "en": {"default": "default", "unset": "not set", "missing": "missing (required)", "check": "needs a look"}}


def answer(db, ctx: dict) -> str:
    from web.v2.wingman import gate as G
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    g = G.evaluate(Path(db))
    lvl = {"red": ("🔴 ยังเริ่มเรื่องไม่ได้", "🔴 Not ready to start"), "yellow": ("🟡 เริ่มได้ แต่ยังขาดบางอย่าง", "🟡 Can start, a few things missing"),
           "ok": ("✓ พร้อมเริ่มเรื่อง", "✓ Ready to start")}[g["level"]]
    lines = [f"**{'สรุปโลก' if lang == 'th' else 'World summary'}** · {lvl[0] if lang == 'th' else lvl[1]}"]
    for grp in g["completeness"]:
        if grp["id"] == "pc":                         # the PC room's own summary (8C) — not this room's
            continue
        lines += ["", f"**{grp['label'][lang]}**"]
        rows = grp["items"]
        if grp["id"] == "rulebook":                   # 16 kinds, most of them the machine's default — one line for those
            rest = [r for r in rows if r.get("status") in ("default", "unset")]
            rows = [r for r in rows if r.get("status") not in ("default", "unset")]
            if rest:
                lines.append(f"- · {len(rest)} ชนิดใช้ค่าตั้งต้นของเครื่อง/ยังไม่ตั้ง ({', '.join(r['label']['th'].split(' (')[0] for r in rest)})"
                             if lang == "th" else
                             f"- · {len(rest)} kinds on the machine's default / not set ({', '.join(r['label']['en'].split(' (')[0] for r in rest)})")
        for r in rows:
            st = r.get("status") or "unset"
            val = str(r.get("summary") or "").strip()
            bits = [val] if st == "set" and val else ([] if st == "set" else [_WORD[lang].get(st, st)] + ([val] if val else []))
            if r.get("by"):
                bits.append(f"({_BY[lang].get(r['by'], r['by'])})")
            lines.append(f"- {_STATUS.get(st, '·')} {r['label'][lang]}" + (f": {' '.join(bits)}" if bits else ""))
    return "\n".join(lines)
