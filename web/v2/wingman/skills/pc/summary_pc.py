"""v2 · Wingman skill pc/summary_pc (8C-C5 · /สรุปตัวละคร) — KIND "read": the PC's card as the machine holds it plus
the panel's "ตัวละครของคุณ" rows (gate.evaluate — the same function, so they never disagree). No model, no cards."""
from pathlib import Path

ID = "summary_pc"
ROOM = "pc"
KIND = "read"
NAME = {"th": "สรุปตัวละคร", "en": "character summary"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "การ์ดสรุปตัวละครของคุณ (ไม่แก้อะไร)", "en": "your character's summary card (changes nothing)"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}
_STATUS = {"set": "✓", "default": "·", "unset": "–", "missing": "🔴", "check": "⚠️"}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def answer(db, ctx: dict) -> str:
    from web.v2.wingman import gate as G
    from web.v2 import skills as SK, items as IT, races as RACES
    from web.v2.bodies import race_of
    from web.v2.scene import read
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    db = Path(db)
    A_ = db / "Actors" / "pc"
    card = read(A_ / "identity.json", {}) or {}
    th = lang == "th"
    lines = [f"**{card.get('name') or ('(ยังไม่มีชื่อ)' if th else '(no name yet)')}**"
             + (f" · {RACES.name(db, card['race'])}" if card.get("race") else "")
             + (f" · {card['age']} {'ปี' if th else 'y'}" if card.get("age") is not None else "")
             + (f" · {card['role']}" if card.get("role") else "")]
    if card.get("about"):
        lines.append(card["about"])
    lk = read(A_ / "looks.json", {}) or {}
    if lk.get("signature"):
        lines.append(("**จุดเด่น:** " if th else "**Signature:** ") + ", ".join(lk["signature"]))
    bs = SK.base_stats(db, "pc", race_of(card, db))
    lines.append(("**ค่าพื้นฐาน:** " if th else "**Base values:** ") + " · ".join(f"{k} {v}" for k, v in bs.items()))
    sk = SK.load(db, "pc")["skills"]
    if sk:
        lines.append(("**ทักษะ:** " if th else "**Skills:** ") + ", ".join(f"{e.get('name') or k} ({SK.band(e.get('lvl', 0)) or e.get('lvl')})" for k, e in sk.items()))
    rows = (read(A_ / "items.json", {}) or {}).get("rows") or []
    if rows:
        cat = IT.catalog(db)
        money = IT.economy()["money"]["id"]
        things = [f"{(cat.get(r['k']) or {}).get('name') or r['k']}×{r['n']}" for r in rows if r.get("k") != money]
        coins = sum(int(r["n"]) for r in rows if r.get("k") == money)
        lines.append(("**ของติดตัว:** " if th else "**Gear:** ") + ", ".join(things) + (f" · {'เงิน' if th else 'money'} {IT.money_words(db, coins)}" if coins else ""))
    g = G.evaluate(db)
    grp = next((x for x in g["completeness"] if x["id"] == "pc"), {"items": []})
    lines += ["", "**" + ("ความครบ" if th else "Completeness") + "**"]
    for r in grp["items"]:
        st = r.get("status") or "unset"
        lines.append(f"- {_STATUS.get(st, '·')} {r['label'][lang]}" + (f": {r['summary']}" if r.get("summary") else ""))
    return "\n".join(lines)
