"""v2 · Wingman skill npc/check_npc (8D-D5 · /ตรวจตัวละคร) — KIND "read": what does not fit among the story's people, each
with the skill that fixes it — the selected person only, else everyone: two people with one name · no name · age past
the race's lifespan / under its adult age (meant as a child?) · expert skill on a child · a race with no body · a home or
routine place not on the map · a job the world lacks · a faction / rank that does not exist · gear not in the catalog ·
a relation, goal or secret that names someone with no card · still waiting to be filled. No model, no cards."""
from pathlib import Path

ID = "check_npc"
ROOM = "npc"
KIND = "read"
NAME = {"th": "ตรวจตัวละคร", "en": "check people"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "ข้อที่ไม่เข้ากัน (ชื่อซ้ำ · อายุ · ที่อยู่ · อาชีพ · สังกัด · คนที่ไม่มีการ์ด) + สกิลที่แก้",
        "en": "what does not fit (twin names · age · places · job · faction · people with no card) + the fix"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def problems(db, who=None) -> list:
    """[{level, who, th, en, fix}] — the answer's rows (tests read them)."""
    from web.v2 import skills as SK, items as IT, races as RACES, factions as F, atlas, jobs as J
    from web.v2.bodies import rules, race_of
    from web.v2.scene import read
    from web.v2.wingman import npcs as NP
    db = Path(db)
    ids = NP.ids(db)
    everyone = set(ids) | {"pc"}
    cards = {a: read(db / "Actors" / a / "identity.json", {}) or {} for a in ids}
    try:
        places = set(atlas.load_places(db))
    except Exception:
        places = set()
    jobs = set(J.world_jobs(db))
    facs = F.all_(db)
    cat = IT.catalog(db)
    out = []
    names = {}
    for a, c in cards.items():
        names.setdefault(str(c.get("name") or "").strip(), []).append(a)
    for a in ([who] if who in cards else ids):
        c = cards[a]
        nm = str(c.get("name") or "").strip() or a
        add = lambda lvl, th, en, fix: out.append({"level": lvl, "who": a, "th": f"{nm}: {th}", "en": f"{nm}: {en}", "fix": "npc/" + fix})
        from web.v2 import grow as GR                   # GROW A · a pack the story could not write (it gave up after retries)
        for p, r in sorted(GR.state(db, a)["packs"].items()):
            if r.get("result") == "fail":
                add("yellow", f"การ์ดโตตามเรื่อง {p} ล้ม ({'; '.join(r.get('errors') or [])[:120]})",
                    f"grown card {p} failed", "fill")
        if not str(c.get("name") or "").strip():
            add("red", "ยังไม่มีชื่อ", "no name yet", "identity")
        elif len(names.get(nm, [])) > 1:
            add("yellow", f"ชื่อซ้ำกับ {', '.join(x for x in names[nm] if x != a)}", f"same name as {', '.join(x for x in names[nm] if x != a)}", "identity")
        life = ((rules().registry.races.get(race_of(c, db)) or {}).get("life") or {})
        age = c.get("age")
        if isinstance(age, int):
            top = (life.get("lifespan") or [0, 0])[-1]
            if top and age > top:
                add("yellow", f"อายุ {age} เกินอายุขัยของร่าง ({top})", f"age {age} past the body's lifespan ({top})", "identity")
            if life.get("age_adult") and age < int(life["age_adult"]):
                add("yellow", f"อายุ {age} ยังไม่เป็นผู้ใหญ่ ({life['age_adult']}) — ตั้งใจให้เป็นเด็กไหม", f"age {age} under adult ({life['age_adult']}) — meant as a child?", "identity")
                for sid, e in SK.load(db, a)["skills"].items():
                    if int(e.get("lvl") or 0) >= 30:
                        add("yellow", f"ทักษะ {e.get('name') or sid} ระดับเชี่ยวชาญตอนเด็ก", f"expert {e.get('name') or sid} as a child", "skills")
        if c.get("race"):
            for s in RACES.stand_ins(db, [c["race"]]):
                if s["id"] == c["race"] and not s["declared"]:
                    add("yellow", f"เผ่า {s['name']} ยังไม่มีร่างกายในโลก", f"race {s['name']} has no body in this world", "identity")
        rt = read(db / "Actors" / a / "routine.json", {}) or {}
        for fn, pid in sorted(((rt.get("places") or {}) | ({"home": c["home"]} if c.get("home") else {})).items()):
            if places and pid not in places:
                add("yellow", f"ที่ ({fn}) {pid} ไม่มีในแผนที่", f"place ({fn}) {pid} is not on the map", "routine")
        if c.get("job") and c["job"] not in jobs:
            add("yellow", f"อาชีพ {c['job']} ไม่มีในโลก", f"job {c['job']} does not exist", "job")
        if c.get("faction"):
            f = facs.get(c["faction"])
            if not f:
                add("yellow", f"ฝ่าย {c['faction']} ไม่มีในโลก", f"faction {c['faction']} does not exist", "belong")
            elif c.get("rank") and c["rank"] not in (f.get("ranks") or []):
                add("yellow", f"ยศ {c['rank']} ไม่มีใน {f.get('name') or c['faction']}", f"rank {c['rank']} is not one of {c['faction']}", "belong")
        for r in (read(db / "Actors" / a / "items.json", {}) or {}).get("rows") or []:
            if r.get("k") not in cat:
                add("yellow", f"ของ {r.get('k')} ไม่มีในแคตตาล็อก", f"item {r.get('k')} not in the catalog", "gear")
        rel = db / "Actors" / a / "rel"
        for fp in sorted(rel.glob("*.json")) if rel.is_dir() else []:
            if fp.stem not in everyone:
                add("yellow", f"ความสัมพันธ์กับ {fp.stem} ซึ่งไม่มีการ์ด", f"relation to {fp.stem}, who has no card", "relations")
        for g in (read(db / "Actors" / a / "goals.json", {}) or {}).get("goals") or []:
            if g.get("state", "open") == "open" and g.get("who") and g["who"] not in everyone:
                add("yellow", f"เป้าหมายชี้ไปที่ {g['who']} ซึ่งไม่มีการ์ด", f"a goal aims at {g['who']}, who has no card", "goals")
    for s in (read(db / "World" / "secrets.json", {}) or {}).get("secrets") or []:
        bad = [k for k in s.get("known_by") or [] if k not in everyone]
        own = str(s.get("id") or "")
        if bad and (who is None or own.startswith(f"s_{who}_")):
            out.append({"level": "yellow", "who": None, "th": f"ความลับ {own}: {', '.join(bad)} ไม่มีการ์ด",
                        "en": f"secret {own}: {', '.join(bad)} have no card", "fix": "npc/secret"})
    for r in NP.roster(db):
        if r["pending"] and (who is None or r["id"] == who):
            out.append({"level": "yellow", "who": r["id"], "th": f"{r['name']}: ยังรอเติม ({r['done']}/{r['total']})",
                        "en": f"{r['name']}: still to fill ({r['done']}/{r['total']})", "fix": "npc/fill"})
    return out


def answer(db, ctx: dict) -> str:
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    pb = problems(db, (ctx or {}).get("who"))
    if not pb:
        return "✓ " + ("ตัวละครไม่มีข้อขัดกัน" if lang == "th" else "Nothing about the people clashes")
    from web.v2.wingman import registry as R
    reg = R.load()
    def name(fix):
        room, _, sid = fix.partition("/")
        sk = (reg.get(room) or {}).get(sid)
        return ((sk.name or {}).get(lang) if sk else None) or sid
    lines = [f"**{'ตรวจตัวละคร' if lang == 'th' else 'People check'}** · {len(pb)}"]
    for p in pb:
        lines.append(f"- {'🔴' if p['level'] == 'red' else '🟡'} {p[lang]} → `/{name(p['fix'])}`")
    return "\n".join(lines)
