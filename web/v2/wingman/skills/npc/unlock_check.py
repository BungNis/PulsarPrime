"""v2 · Wingman skill npc/unlock_check (UNLK L7 · /ตรวจปลดล็อก) — KIND "read": every unlock of the selected person (or
everyone who has one), how far each part is NOW, fired or not and why (the values that made it), and clashes between
them. No model, no cards — the same unlock.progress the 📊 sheet and the talker's [LIVE] read."""
ID = "unlock_check"
ROOM = "npc"
KIND = "read"
NAME = {"th": "ตรวจปลดล็อก", "en": "check unlocks"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "ปลดล็อกแต่ละอันคืบไปแค่ไหน · ติดแล้วเพราะอะไร · ขัดกันไหม", "en": "how far each unlock is · why it fired · clashes"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def answer(db, ctx: dict) -> str:
    from web.v2 import unlock as UL
    from web.v2.scene import Save
    from web.v2.wingman.registry import now_of
    save, now = Save(db), now_of(db)
    who = (ctx or {}).get("who")
    people = [who] if who else UL.owners(db)
    lines = []
    for w in people:
        ps = UL.progress(save, w, now)
        if not ps:
            continue
        lines.append(f"**{save.name(w)}** · ปลดล็อก {len(ps)}")
        for p in ps:
            state = "✅ ติดแล้ว" if p["on"] else "↩️ ย้อนแล้ว (ใช้ครั้งเดียว)" if p["done"] else "⚡ ติดทันทีเทิร์นหน้า" if p["now"] else "⬜ ยังไม่ติด"
            lines.append(f"- {'🟡' if p['tier'] == 'yellow' else '🟢'} **{p['name']}** ({p['id']}) — {state}"
                         + (f" (เทิร์น {p['turn']})" if p["on"] and p.get("turn") is not None else ""))
            for t in p["leaves"]:
                lw = UL.leaf_words(t, save)
                if lw:
                    lines.append(f"  - {lw}")
            if p["then_th"]:
                lines.append("  - ผล: " + " · ".join(p["then_th"]))
        for c in UL.conflicts(UL.defs(db, w)):
            lines.append(f"- ⚠️ {c}")
    return "\n".join(lines) if lines else "ยังไม่มีปลดล็อก — ตั้งได้ที่ /ปลดล็อก"
