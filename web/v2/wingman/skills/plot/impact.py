"""v2 · Wingman skill plot/impact (8E-E4 · /ผลกระทบ · F7) — KIND "read": "what if…" on a copy in memory, never the save.
The message names people (or places/factions) and what happens to them — ตาย/died → dead · หาย/ออกจากเรื่อง/gone → gone ·
ย้ายไป/อยู่ที่ <place> → at — and plot.simulate runs the SAME check the turn uses over every beat not yet decided: which
would adapt (and to whom), which would drop (with what falls after them), and the gauge as it would read. No model."""
import re
from pathlib import Path

ID = "impact"
ROOM = "plot"
KIND = "read"
NAME = {"th": "ผลกระทบ", "en": "impact"}
GROUP = {"th": "วิเคราะห์", "en": "Analyze"}
DESC = {"th": "ถ้า…จะเกิดอะไรกับพล็อต (เช่น \"ถ้าไคตาย\") — จำลอง ไม่แตะเซฟ", "en": "what the plot does if… (\"if Kai dies\") — simulated, the save untouched"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}
DEAD = ("ตาย", "ถูกฆ่า", "dies", "died", "dead", "killed")
GONE = ("หาย", "ออกจากเรื่อง", "ไม่อยู่แล้ว", "gone", "leaves", "vanish")
MOVE = ("ย้ายไป", "ไปอยู่ที่", "อยู่ที่", "moves to", "goes to")


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def now_min(db) -> int:
    """The story clock now (Index/Turn_Index.json — the one clock); 0 before ▶."""
    try:
        import web.app as A
        return int(A.absolute_minutes(A.load_index(Path(db))))
    except Exception:
        return 0


def overlay_of(save, text: str) -> dict:
    """The message → an overlay: each named person gets the fate words that follow their name (up to the next name)."""
    t = str(text or "")
    names = sorted(((save.name(a) or a, a) for a in save.npcs()), key=lambda x: -len(x[0]))
    hits = sorted((m.start(), a, n) for n, a in names for m in re.finditer(re.escape(n), t))
    ov = {"dead": [], "gone": [], "at": {}}
    for i, (pos, a, n) in enumerate(hits):
        seg = t[pos + len(n): hits[i + 1][0] if i + 1 < len(hits) else len(t)]
        if any(w in seg for w in DEAD):
            ov["dead"].append(a)
        elif any(w in seg for w in GONE):
            ov["gone"].append(a)
            ov["dead"].append(a)
        elif any(w in seg for w in MOVE):
            for pid in save.places:
                if (save.place_name(pid) or pid) in seg:
                    ov["at"][a] = pid
    return ov


def answer(db, ctx: dict) -> str:
    from web.v2 import plot as PL
    from web.v2.scene import Save
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    th = lang == "th"
    s = Save(Path(db))
    if not PL.has_plot(s.db):
        return "ยังไม่มีพล็อตให้จำลอง" if th else "No plot to simulate yet"
    ov = overlay_of(s, (ctx or {}).get("message"))
    if not (ov["dead"] or ov["at"]):
        return ("บอกว่าใครเป็นอะไร เช่น \"ถ้าไคตาย\" \"ถ้ามาร์ธาย้ายไปตลาด\" — ชื่อต้องตรงกับคนในเรื่อง" if th
                else "Say who and what, e.g. \"if Kai dies\" — the name must be a person in the story")
    now = now_min(db)
    r = PL.simulate(s, ov, now)
    beats = PL.load_beats(s.db)
    nm = lambda a: s.name(a) or a
    what = ", ".join([f"{nm(a)} {'ตาย' if th else 'dies'}" for a in ov["dead"]] + [f"{nm(a)} → {s.place_name(p) or p}" for a, p in ov["at"].items()])
    lines = [f"**{'ถ้า' if th else 'If'} {what}** ({'จำลอง ไม่แตะเซฟ' if th else 'simulated — the save is untouched'})"]
    for bid, roles in r["adapt"].items():
        lines.append(f"- 🔀 {bid} \"{beats[bid].get('what')}\" — " + "; ".join(f"{ro}: {', '.join(nm(x) for x in xs)}" for ro, xs in roles.items())
                     + (" รับบทแทนได้" if th else " can take over"))
    for bid in r["cancel"]:
        fall = r["cascade"].get(bid) or []
        lines.append(f"- ❌ {bid} \"{beats[bid].get('what')}\" {'ไม่เกิด' if th else 'drops'}"
                     + (f" → {'ลากตามไปด้วย' if th else 'takes with it'}: {', '.join(fall)}" if fall else ""))
    if not r["adapt"] and not r["cancel"]:
        lines.append("- ✓ " + ("ไม่กระทบบีตไหน" if th else "no beat is touched"))
    if r["gauge"]:
        lines.append(("ความต่างจากแผนจะเป็น " if th else "Divergence would be ") + f"{round(r['gauge'].get('all', 0) * 100)}%")
    return "\n".join(lines)
