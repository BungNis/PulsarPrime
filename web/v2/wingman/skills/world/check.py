"""v2 · Wingman skill world/check (8B-B5 · /ตรวจโลก) — KIND "read": writes nothing, calls no model.

Lists what is wrong or missing in the world as the ENGINE reads it, each line pointing at the skill that fixes it:
    ① the start gate (gate.evaluate)          🔴 = ▶ refuses · 🟡 = advice
    ② the map                                 a place whose parent is not on the map · a route to a place that is not
    ③ factions                                a relation to a faction that does not exist
    ④ money                                   the smallest coin not worth 1 · two coins of one value (items count money
                                              as ONE whole number in the smallest unit)
    ⑤ rulebook.check · powers.check           a rule file nobody reads · a stored-only rule · a power the machine cannot use
    ⑥ cards still waiting for the author's OK in this room (they are not in the world yet)
Every check reads through the engine's own loaders (atlas · factions · items · rulebook · powers), never a second copy.
"""
import json
from pathlib import Path

ID = "check"
ROOM = "world"
KIND = "read"
NAME = {"th": "ตรวจโลก", "en": "check world"}
GROUP = {"th": "ตรวจ/สรุป", "en": "Check & summary"}
DESC = {"th": "หาจุดที่ขาดหรือขัดกันในโลก แล้วบอกว่าใช้สกิลไหนแก้ (ไม่แก้เอง)",
        "en": "find what is missing or broken in the world and which skill fixes it (changes nothing)"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def _read(fp):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def _skill_name(sid, lang):
    """'world/economy' → '/เศรษฐกิจ' (the name the / menu shows) · unknown → ''."""
    if not sid:
        return ""
    try:
        from web.v2.wingman import registry
        room, _, i = sid.partition("/")
        sk = registry.load().get(room, {}).get(i)
        return "/" + sk.name.get(lang, sk.name.get("th")) if sk else ""
    except Exception:
        return ""


def problems(db, lang="th") -> list:
    """[{level: red|yellow|info, th, en, fix}] — the list answer() prints (tests read this)."""
    from web.v2.wingman import gate as G, cards as C
    db = Path(db)
    out = []

    def add(level, th, en, fix=None):
        out.append({"level": level, "th": th, "en": en, "fix": fix})

    g = G.evaluate(db)
    for lvl in ("red", "yellow"):
        for i in g["items"]:
            if i["level"] == lvl and i["missing"]:
                add(lvl, f"ยังไม่มี: {i['label']['th']}", f"Missing: {i['label']['en']}", i.get("fix_skill"))

    try:
        from web.v2 import atlas
        places = atlas.load_places(db)
        for pid, p in places.items():
            par = p.get("parent")
            if par and par not in places:
                add("yellow", f"สถานที่ {p.get('name') or pid}: ที่แม่ '{par}' ไม่อยู่ในแผนที่",
                    f"Place {p.get('name') or pid}: parent '{par}' is not on the map", "world/map")
        for r in atlas.routes(db):
            bad = [x for x in (r.get("a"), r.get("b")) if x not in places]
            if bad:
                add("yellow", f"เส้นทาง {atlas.route_id(r)}: ไปที่ที่ไม่อยู่ในแผนที่ ({', '.join(map(str, bad))})",
                    f"Route {atlas.route_id(r)}: leads to a place not on the map ({', '.join(map(str, bad))})", "world/map")
    except Exception as e:
        add("yellow", f"อ่านแผนที่ไม่ได้: {e}", f"Cannot read the map: {e}", "world/map")

    try:
        from web.v2 import factions as F
        facs = F.all_(db)
        for fid, c in facs.items():
            for to in (c.get("relations") or {}):
                if to not in facs:
                    add("yellow", f"ฝ่าย {c.get('name') or fid}: มีความสัมพันธ์กับฝ่าย '{to}' ที่ไม่มีอยู่",
                        f"Faction {c.get('name') or fid}: relation to '{to}', which does not exist", "world/faction")
    except Exception as e:
        add("yellow", f"อ่านฝ่ายไม่ได้: {e}", f"Cannot read factions: {e}", "world/faction")

    cur = _read(db / "World" / "currency.json") or {}
    units = [u for u in cur.get("units") or [] if isinstance(u, dict)]
    if units:
        vs = [u.get("v") for u in units]
        if min((v for v in vs if isinstance(v, int)), default=None) != 1:
            add("yellow", "เงิน: เหรียญเล็กสุดต้องมีค่า 1", "Money: the smallest coin must be worth 1", "world/economy")
        if len(set(vs)) != len(vs):
            add("yellow", "เงิน: มีเหรียญสองชนิดค่าเท่ากัน", "Money: two coins have the same value", "world/economy")

    try:
        from web.v2 import rulebook as RB
        for w in RB.check(db):
            info = w.get("warn") == "stored_only"
            add("info" if info else "yellow", w.get("th") or w.get("kind"),
                (f"Rule '{w.get('kind')}' is set but the machine does not use it yet" if info
                 else f"Rules file '{w.get('kind')}' is not a kind the machine knows — nobody reads it"))
    except Exception as e:
        add("yellow", f"อ่านสมุดกฎไม่ได้: {e}", f"Cannot read the rulebook: {e}")
    try:
        from web.v2 import powers as PW
        for w in PW.check(db):
            add("yellow" if w.get("warn") == "unknown_part" else "info", w.get("th") or w.get("power"),
                (f"Power {w.get('power')}: a part the machine does not know — unusable" if w.get("warn") == "unknown_part"
                 else f"Power {w.get('power')}: fitted to the nearest part by the AI — please review"), "world/powers")
    except Exception as e:
        add("yellow", f"อ่านพลังไม่ได้: {e}", f"Cannot read powers: {e}", "world/powers")

    n = len(C.pending(db, ROOM) or [])
    if n:
        add("info", f"ยังมีการ์ดรอยืนยัน {n} ใบ (ยังไม่เข้าโลกจนกว่าจะยืนยัน)",
            f"{n} card(s) still waiting for your OK (not in the world until confirmed)")
    return out


_MARK = {"red": "🔴", "yellow": "🟡", "info": "ℹ️"}


def answer(db, ctx: dict) -> str:
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    rows = problems(db, lang)
    if not rows:
        return "โลกนี้ไม่มีจุดที่ขาดหรือขัดกัน — เริ่มเรื่องได้" if lang == "th" else \
            "Nothing missing or broken in this world — ready to start."
    n_red = sum(1 for r in rows if r["level"] == "red")
    head = (f"**ตรวจโลก:** เจอ {len(rows)} จุด" + (f" · 🔴 {n_red} จุดต้องแก้ก่อนเริ่มเรื่อง" if n_red else "")) if lang == "th" \
        else (f"**World check:** {len(rows)} point(s)" + (f" · 🔴 {n_red} must be fixed before starting" if n_red else ""))
    lines = [head, ""]
    for r in rows:
        fix = _skill_name(r["fix"], lang)
        tail = (f" → ใช้ {fix}" if lang == "th" else f" → use {fix}") if fix else ""
        lines.append(f"- {_MARK[r['level']]} {r[lang]}{tail}")
    return "\n".join(lines)
