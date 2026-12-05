"""v2 · Wingman skill npc/population (8D-D5 · /ประชากร · plan 11 ② · 12.1 · แผนมาตรฐานโลก 4) — a town is a NUMBER and its
shares, never a list of people: World/places/<id>/pop.json {template, age, shares} made by population.make (the age split
from the template, whole people summing to n). Faces are drawn when the player looks (population.crowd, seeded). Not
about a person — no `who`. Only places on the map; templates of the world's population rules."""
from web.v2.values import dump_num

ID = "population"
ROOM = "npc"
NAME = {"th": "ประชากร", "en": "population"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "จำนวนคนในเมือง/หมู่บ้าน + สัดส่วนอาชีพ ฐานะ เผ่า (ไม่สร้างทีละคน)", "en": "how many live in a town + job/wealth/race shares (no one-by-one)"}
READS = ["meta", "draft:npc", "places", "races", "rules:population"]
PROMPT = "npc/population.txt"
GATE = "white"
TEMPLATES = ["farm_village", "trade_town", "port_town", "mine_town", "fortress", "capital", "space_station"]  # settlements.json
KEYS = ("job", "wealth", "race")
_PCT = {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 100}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["towns", "note"],
          "properties": {"towns": {"type": "array", "maxItems": 12, "items": {
              "type": "object", "additionalProperties": False, "required": ["place", "template", "n"],
              "properties": {"place": {"type": "string", "maxLength": 60}, "template": {"type": "string", "maxLength": 40},
                             "n": {"type": "integer", "minimum": 1, "maximum": 1000000000},
                             "job": _PCT, "wealth": _PCT, "race": _PCT}}},
              "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"towns": [{"place": "hollowford", "template": "trade_town", "n": 2400, "race": {"human": 90, "dwarf": 10}}],
           "note": "ฮอลโลว์ฟอร์ด เมืองค้าขาย 2,400 คน คนแคระหนึ่งในสิบ"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from fractions import Fraction
    from web.v2 import population as POP
    reads = (ctx or {}).get("reads") or {}
    root = (ctx or {}).get("db")
    places = {p.get("id"): p for p in reads.get("places") or [] if isinstance(p, dict)}
    tpls = set(((reads.get("rules:population") or {}).get("templates") or {}).keys()) or set(TEMPLATES)
    if root is None and not places:                    # validate(EXAMPLE) — no save
        places = {"hollowford": {"name": "ฮอลโลว์ฟอร์ด"}}
    out = []
    for t in proposal.get("towns") or []:
        pid, tpl, n = str(t.get("place") or ""), str(t.get("template") or ""), t.get("n")
        if pid not in places or tpl not in tpls or not isinstance(n, int) or n < 1:
            continue
        shares = {}
        for k in KEYS:
            row = {x: int(v) for x, v in (t.get(k) or {}).items() if isinstance(v, int) and v > 0}
            if row:
                shares[k] = {x: dump_num(Fraction(v, sum(row.values()))) for x, v in sorted(row.items())}
        pop = POP.make(root, tpl, n) if root is not None else {"template": tpl, "age": {"child": 0, "adult": n, "elder": 0}}
        fp = f"World/places/{pid}/pop.json"
        name = places[pid].get("name") or pid
        a = lambda th, en: {"th": f"ประชากร › {name} › {th}", "en": f"Population › {pid} › {en}"}
        out.append({"file": fp, "key": "template", "value": tpl, "big": False, "address": a(f"แบบ {tpl}", f"template {tpl}")})
        out.append({"file": fp, "key": "age", "value": {x: int(v) for x, v in pop["age"].items()}, "big": False,
                    "address": a(f"{n:,} คน (เด็ก/ผู้ใหญ่/คนแก่)", f"{n:,} people by age")})
        if shares:
            out.append({"file": fp, "key": "shares", "value": shares, "big": False,
                        "address": a("สัดส่วน " + " · ".join(shares), "shares " + " · ".join(shares))})
    return out
