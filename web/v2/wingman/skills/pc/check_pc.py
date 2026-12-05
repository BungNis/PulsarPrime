"""v2 · Wingman skill pc/check_pc (8C-C5 · /ตรวจตัวละคร) — KIND "read": what does not fit, each with the skill that
fixes it — the PC's name (🔴) · an age past the race's lifespan / under its adult age · a starting skill too high for the
age · a race the world has not given a body (races.stand_ins) · gear that is not in the catalog · a faction or rank that
does not exist. No model, no cards."""
from pathlib import Path

ID = "check_pc"
ROOM = "pc"
KIND = "read"
NAME = {"th": "ตรวจตัวละคร", "en": "check character"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "ข้อที่ไม่เข้ากัน (อายุ · ทักษะ · เผ่า · ของ · สังกัด) + สกิลที่แก้", "en": "what does not fit (age · skills · race · gear · faction) + the fix"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def problems(db) -> list:
    """[{level: red|yellow, th, en, fix}] — the answer's rows (tests read them)."""
    from web.v2 import skills as SK, items as IT, races as RACES, factions as F
    from web.v2.bodies import rules, race_of
    from web.v2.scene import read
    db = Path(db)
    A_ = db / "Actors" / "pc"
    card = read(A_ / "identity.json", {}) or {}
    out = []
    add = lambda lvl, th, en, fix: out.append({"level": lvl, "th": th, "en": en, "fix": fix})
    if not str(card.get("name") or "").strip():
        add("red", "ยังไม่มีชื่อ", "No name yet", "pc/identity")
    life = ((rules().registry.races.get(race_of(card, db)) or {}).get("life") or {})
    age = card.get("age")
    if isinstance(age, int):
        top = (life.get("lifespan") or [0, 0])[-1]
        if top and age > top:
            add("yellow", f"อายุ {age} เกินอายุขัยของร่าง ({top})", f"Age {age} past the body's lifespan ({top})", "pc/identity")
        if life.get("age_adult") and age < int(life["age_adult"]):
            add("yellow", f"อายุ {age} ยังไม่เป็นผู้ใหญ่ของเผ่า ({life['age_adult']}) — ตั้งใจให้เป็นเด็กไหม", f"Age {age} is under adult ({life['age_adult']}) — meant as a child?", "pc/identity")
        for sid, e in SK.load(db, "pc")["skills"].items():
            if int(e.get("lvl") or 0) >= 30 and age < 18:
                add("yellow", f"ทักษะ {e.get('name') or sid} ระดับเชี่ยวชาญ ตั้งแต่อายุ {age}", f"Skill {e.get('name') or sid} at expert at age {age}", "pc/skills")
    if card.get("race"):
        for s in RACES.stand_ins(db, [card["race"]]):
            if s["id"] == card["race"] and not s["declared"]:
                add("yellow", f"เผ่า {s['name']} ยังไม่มีร่างกายในโลก (ใช้ร่างมนุษย์ไปก่อน)", f"Race {s['name']} has no body in this world yet (human for now)", "world/races")
    cat = IT.catalog(db)
    for r in (read(A_ / "items.json", {}) or {}).get("rows") or []:
        if r.get("k") not in cat:
            add("yellow", f"ของ {r.get('k')} ไม่มีในแคตตาล็อกของโลก", f"Item {r.get('k')} is not in the world's catalog", "world/items")
    if card.get("faction"):
        f = F.all_(db).get(card["faction"])
        if not f:
            add("yellow", f"ฝ่าย {card['faction']} ไม่มีในโลก", f"Faction {card['faction']} does not exist", "pc/belong")
        elif card.get("rank") and card["rank"] not in (f.get("ranks") or []):
            add("yellow", f"ยศ {card['rank']} ไม่มีใน {f.get('name') or card['faction']}", f"Rank {card['rank']} is not one of {card['faction']}", "pc/belong")
    return out


def answer(db, ctx: dict) -> str:
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    pb = problems(db)
    if not pb:
        return "✓ " + ("ตัวละครไม่มีข้อขัดกัน" if lang == "th" else "Nothing about the character clashes")
    from web.v2.wingman import registry as R
    reg = R.load()
    def name(fix):                                    # the name the / menu shows, not the bare id
        room, _, sid = fix.partition("/")
        sk = (reg.get(room) or {}).get(sid)
        return ((sk.name or {}).get(lang) if sk else None) or sid
    lines = [f"**{'ตรวจตัวละคร' if lang == 'th' else 'Character check'}** · {len(pb)}"]
    for p in pb:
        lines.append(f"- {'🔴' if p['level'] == 'red' else '🟡'} {p[lang]} → `/{name(p['fix'])}`")
    return "\n".join(lines)
