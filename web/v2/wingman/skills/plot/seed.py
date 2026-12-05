"""v2 · Wingman skill plot/seed (8E-E4 · /ปลูกเมล็ด · 13.6) — KIND "read": for each beat still ahead, what its duty needs
that the save does not hold yet (a betrayal needs a motive and a secret · an arrival needs a way there · a role needs a
person) and the room + skill that plants it ("ปลูกจากบีต N"). The author then plants by talking in that room — this skill
writes nothing itself (one room never writes another's files behind the author's back). No model."""
from pathlib import Path

ID = "seed"
ROOM = "plot"
KIND = "read"
NAME = {"th": "ปลูกเมล็ด", "en": "seed"}
GROUP = {"th": "เส้นเรื่อง", "en": "Story line"}
DESC = {"th": "บีตข้างหน้าต้องมีอะไรก่อน (แรงจูงใจ · ความลับ · ทาง · คน) และไปปลูกที่ห้องไหน",
        "en": "what the beats ahead need first (motive · secret · route · people) and which room plants it"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}
ROOM_TH = {"npc": "ห้อง NPC", "world": "ห้องโลก", "plot": "ห้องพล็อต", "pc": "ห้อง PC"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def rows(db) -> list:
    from web.v2 import plot as PL
    from web.v2.scene import Save
    s = Save(Path(db))
    beats, st = PL.load_beats(s.db), PL.load_state(s.db)
    out = []
    for bid, b in sorted(beats.items(), key=lambda x: ((x[1].get("when") or {}).get("day") or 999, x[0])):
        if PL.state_of(st, bid) in PL.DECIDED or b.get("far"):
            continue
        for n in PL.needs(s, b):
            out.append(dict(n, beat=bid, what=b.get("what")))
    return out


def answer(db, ctx: dict) -> str:
    from web.v2 import plot as PL
    from web.v2.scene import Save
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    th = lang == "th"
    if not PL.has_plot(db):
        return "ยังไม่มีพล็อต" if th else "No plot yet"
    rs = rows(db)
    if not rs:
        return "✓ " + ("บีตข้างหน้ามีของที่ต้องใช้ครบ" if th else "The beats ahead have what they need")
    s = Save(Path(db))
    from web.v2.wingman import registry as R
    reg = R.load()
    nm = lambda room, sid: (((reg.get(room) or {}).get(sid).name or {}).get(lang) if (reg.get(room) or {}).get(sid) else None) or sid
    lines = [f"**{'ต้องปลูกก่อน' if th else 'To plant first'}** · {len(rs)}"]
    for r in rs:
        who = f" ({s.name(r['who']) or r['who']})" if r.get("who") else ""
        lines.append(f"- {r['beat']} \"{str(r['what'])[:40]}\": {r['th']}{who} → {ROOM_TH.get(r['room'], r['room']) if th else r['room']} `/{nm(r['room'], r['skill'])}`")
    return "\n".join(lines)
