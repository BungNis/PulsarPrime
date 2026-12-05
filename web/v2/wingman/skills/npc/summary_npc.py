"""v2 · Wingman skill npc/summary_npc (8D-D5 · /สรุปตัวละคร) — KIND "read": the selected person's card as the machine
holds it (identity · look · mind · goals · life · gear · relations) + their 12 completeness rows (npcs.rows — the panel's
own function); nobody selected → the whole roster, one line each. No model, no cards."""
from pathlib import Path

ID = "summary_npc"
ROOM = "npc"
KIND = "read"
NAME = {"th": "สรุปตัวละคร", "en": "people summary"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "การ์ดสรุปคนที่เลือก หรือรายชื่อทุกคน (ไม่แก้อะไร)", "en": "the selected person's card, or everyone in a line (changes nothing)"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}
TIER = {"main": ("หลัก", "main"), "support": ("รอง", "support"), "extra": ("ประกอบ", "extra")}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def answer(db, ctx: dict) -> str:
    from web.v2 import items as IT, races as RACES, persona as PER, goals as GL, skills as SK
    from web.v2.bodies import race_of
    from web.v2.scene import read
    from web.v2.wingman import npcs as NP
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    th = lang == "th"
    db = Path(db)
    who = (ctx or {}).get("who")
    ro = NP.roster(db)
    if not who or who not in NP.ids(db):
        if not ro:
            return "ยังไม่มีตัวละคร" if th else "No people yet"
        lines = [f"**{'ตัวละคร' if th else 'People'} · {len(ro)}**"]
        for r in ro:
            t = TIER.get(r["tier"], (r["tier"], r["tier"]))[0 if th else 1]
            lines.append(f"- **{r['name']}** · {r['role'] or '—'} · {t}{' 🔒' if r['lock'] else ''} · {r['done']}/{r['total']}"
                         + (" · " + ("รอเติม" if th else "to fill") if r["pending"] else ""))
        return "\n".join(lines)
    A_ = db / "Actors" / who
    c = read(A_ / "identity.json", {}) or {}
    r = next(x for x in ro if x["id"] == who)
    lines = [f"**{c.get('name') or who}**" + (f" · {RACES.name(db, c['race'])}" if c.get("race") else "")
             + (f" · {c['age']} {'ปี' if th else 'y'}" if c.get("age") is not None else "") + (f" · {c['role']}" if c.get("role") else "")
             + f" · {TIER.get(r['tier'], (r['tier'], r['tier']))[0 if th else 1]}{' 🔒' if r['lock'] else ''}"]
    if c.get("about"):
        lines.append(c["about"])
    lk = read(A_ / "looks.json", {}) or {}
    if lk.get("signature"):
        lines.append(("**จุดเด่น:** " if th else "**Signature:** ") + ", ".join(lk["signature"]))
    if (A_ / "persona.json").exists():
        p = PER.load(db, who, race_of(c, db))
        tn = {t: (p["_known"].get(t) or {}).get("th") or t for t in p["traits"]}
        lines.append(("**นิสัย:** " if th else "**Traits:** ") + ", ".join(tn[t] if th else t for t in p["traits"])
                     + (f" · {'ไม่ข้าม' if th else 'never'}: {', '.join(p['lines'])}" if p["lines"] else ""))
    from web.v2.scene import Save
    try:
        s = Save(db)
        gw = [GL.goal_words(s, g) for g in GL.open_goals(db, who)]
    except Exception:
        gw = []
    if gw:
        lines.append(("**เป้าหมาย:** " if th else "**Goals:** ") + " · ".join(gw))
    if c.get("job") or c.get("home"):
        lines.append(("**ชีวิต:** " if th else "**Life:** ") + " · ".join(x for x in (c.get("job"), c.get("home")) if x))
    sk = SK.load(db, who)["skills"]
    if sk:
        lines.append(("**ทักษะ:** " if th else "**Skills:** ") + ", ".join(f"{e.get('name') or k} ({SK.band(e.get('lvl', 0)) or e.get('lvl')})" for k, e in sk.items()))
    rows = (read(A_ / "items.json", {}) or {}).get("rows") or []
    if rows:
        cat, money = IT.catalog(db), IT.economy()["money"]["id"]
        things = [f"{(cat.get(x['k']) or {}).get('name') or x['k']}×{x['n']}{' (' + ('ร้าน' if th else 'shop') + ')' if x.get('at') == 'stock' else ''}"
                  for x in rows if x.get("k") != money]
        coins = sum(int(x["n"]) for x in rows if x.get("k") == money)
        lines.append(("**ของ:** " if th else "**Gear:** ") + ", ".join(things) + (f" · {'เงิน' if th else 'money'} {IT.money_words(db, coins)}" if coins else ""))
    rel = A_ / "rel"
    if rel.is_dir():
        names = {x["id"]: x["name"] for x in ro} | {"pc": "คุณ" if th else "you"}
        rs = [f"{names.get(fp.stem, fp.stem)} ({(read(fp, {}) or {}).get('label') or '—'})" for fp in sorted(rel.glob("*.json"))]
        if rs:
            lines.append(("**ความสัมพันธ์:** " if th else "**Relations:** ") + ", ".join(rs))
    lines += ["", "**" + ("ความครบ" if th else "Completeness") + f"** {r['done']}/{r['total']}"]
    for x in NP.rows(db, who, lang):
        lines.append(f"- {'✓' if x['ok'] else '–'} {x['label']}")
    return "\n".join(lines)
