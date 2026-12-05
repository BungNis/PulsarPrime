"""v2 · Wingman skill pc/stats (8C-C2 · /ค่าพื้นฐาน) — the six base values. They are DERIVED in v2 (skills.base_stats:
the race's base_mods + 1 per base_per_cat_xp XP in the category that feeds each — combat→str · craft→agi · social→cha ·
knowledge→int · body→end · animal→per), so this skill writes the category XP that gives the value asked (10.2-1: the
Wingman proposes from the background with a reason per value; numbers the author types are taken as given)."""
ID = "stats"
ROOM = "pc"
NAME = {"th": "ค่าพื้นฐาน", "en": "base values"}
GROUP = {"th": "ความสามารถ", "en": "Abilities"}
DESC = {"th": "พลัง · ว่องไว · ทนทาน · ปัญญา · รับรู้ · เสน่ห์ (6 ค่า + เหตุผล)", "en": "str · agi · end · int · per · cha (with a reason each)"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:skills"]
PROMPT = "pc/stats.txt"
GATE = "white"
FILE = "Actors/pc/skills.json"
STATS = ["str", "agi", "end", "int", "per", "cha"]
TH = {"str": "พลัง", "agi": "ว่องไว", "end": "ทนทาน", "int": "ปัญญา", "per": "รับรู้", "cha": "เสน่ห์"}
_V = {"type": "integer", "minimum": 0, "maximum": 10}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["values", "note"],
          "properties": {"values": {"type": "object", "additionalProperties": False, "properties": {s: _V for s in STATS}},
                         "why": {"type": "object", "additionalProperties": False,
                                 "properties": {s: {"type": "string", "maxLength": 200} for s in STATS}},
                         "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"values": {"str": 6, "agi": 5, "end": 6, "int": 3, "per": 4, "cha": 2},
           "why": {"str": "ทหารรับจ้างแบกของและฟันดาบทุกวัน", "cha": "พูดน้อย ไม่ค่อยเข้าหาคน"},
           "note": "เสนอจากภูมิหลังทหารรับจ้าง: แรงและความทนเด่น เสน่ห์ต่ำ"}


def _cat_of(stat):
    from web.v2 import skills as SK
    return next((c for c, e in SK.table()["cats"].items() if e.get("base") == stat), None)


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import skills as SK
    from web.v2.bodies import rules, race_of
    root = (ctx or {}).get("db")
    card = ((ctx or {}).get("reads") or {}).get("actor:pc:identity") or {}
    race = race_of(card, root) if root is not None else "human"
    mods = (((rules().registry.races.get(race) or {}).get("life") or {}).get("base_mods") or {})
    per = int(SK.table()["base_per_cat_xp"])
    why = proposal.get("why") or {}
    out = []
    for s in STATS:
        v = (proposal.get("values") or {}).get(s)
        cat = _cat_of(s)
        if not isinstance(v, int) or isinstance(v, bool) or not cat:
            continue
        xp = max(0, (v - int(mods.get(s, 0)))) * per
        reason = str(why.get(s) or "").strip()
        out.append({"file": FILE, "key": f"cats.{cat}.xp", "value": xp, "big": False,
                    "address": {"th": f"ตัวละครของคุณ › ค่าพื้นฐาน › {TH[s]} = {v}" + (f" ({reason})" if reason else ""),
                                "en": f"Your character › Base values › {s} = {v}" + (f" ({reason})" if reason else "")}})
    return out
