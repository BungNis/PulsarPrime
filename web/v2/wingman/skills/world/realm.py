"""v2 · Wingman skill world/realm (8B · /ค่าของโลก · 6D.3 · plan 18 สเตตัส 12) — the numbers of factions, places and the
world: World/rules/realm.json through rulebook.lock (realm.table):
  presets               the genre sets this world uses (data/presets/<id>.json with `values` — politics_small …)
  init.<kind>:<id>      {value id: start number} — a faction's power/treasury/soldiers, a town's food/unrest …
Only value ids of the presets this world uses (after this answer), only owners that exist, numbers clamped to the
value's range — a value the machine does not have is never written (it would be a number nobody walks).
"""
import json
from pathlib import Path

ID = "realm"
ROOM = "world"
NAME = {"th": "ค่าของโลก", "en": "realm values"}
GROUP = {"th": "สิ่งมีชีวิต/ค่า", "en": "Values"}
DESC = {"th": "ชุดค่าตามแนว (การเมือง …) · ค่าเริ่มของฝ่าย/เมือง", "en": "genre value sets (politics …) · start values of factions/towns"}
READS = ["meta", "draft:world", "rules:realm", "factions", "places"]
PROMPT = "world/realm.txt"
GATE = "white"

PRESETS_DIR = Path(__file__).resolve().parents[3] / "data" / "presets"


def presets() -> dict:
    """{id: preset} of the genre sets that carry values (settlements.json is population's, not a value set)."""
    out = {}
    for fp in sorted(PRESETS_DIR.glob("*.json")):
        d = json.loads(fp.read_text(encoding="utf-8"))
        if d.get("values"):
            out[d.get("id") or fp.stem] = d
    return out


_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["presets", "init", "note"],
    "properties": {
        "presets": {"type": "array", "maxItems": 4, "items": {"type": "string", "enum": sorted(presets())}},
        "init": {"type": "array", "maxItems": 30, "items": {
            "type": "object", "additionalProperties": False, "required": ["owner", "value", "n"],
            "properties": {"owner": _S(60), "value": _S(40), "n": {"type": "number"}}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["presets", "init"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"presets": ["politics_small"],
           "init": [{"owner": "faction:guild", "value": "faction.power", "n": 65},
                    {"owner": "faction:guild", "value": "faction.treasury", "n": 3000},
                    {"owner": "faction:council", "value": "faction.power", "n": 55}],
           "note": "ใช้ชุดการเมืองเล็ก สมาคมพ่อค้ามีอำนาจและคลังมากกว่าสภาเมือง", "conflicts": []}


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    allp = presets()
    cur = list(((reads.get("rules:realm") or {}).get("presets") or []))
    want = [p for p in dict.fromkeys(cur + list(proposal.get("presets") or [])) if p in allp]
    out = []
    if want != cur:
        out.append({"file": "World/rules/realm.json", "key": "presets", "value": want, "big": False,
                    "address": {"th": "ค่าของโลก › ชุดค่า", "en": "Realm › Value sets"}})
    vals = {v["id"]: v for p in want for v in allp[p]["values"]}
    owners = {f"faction:{f.get('id')}" for f in reads.get("factions") or [] if isinstance(f, dict)}
    owners |= {f"place:{p.get('id')}" for p in reads.get("places") or [] if isinstance(p, dict)}
    owners.add("world:world")
    by_owner = {}
    for row in proposal.get("init") or []:
        o, vid, n = str(row.get("owner") or ""), str(row.get("value") or ""), row.get("n")
        v = vals.get(vid)
        if o not in owners or v is None or not isinstance(n, (int, float)) or o.split(":", 1)[0] != v.get("owner"):
            continue                                # an owner nobody has · a value the machine does not walk · wrong kind
        lo, hi = (v.get("range") or [None, None])[:2]
        n = max(lo, n) if lo is not None else n
        n = min(hi, n) if hi is not None else n
        by_owner.setdefault(o, {})[vid] = int(n) if float(n).is_integer() else n
    for o, row in by_owner.items():
        out.append({"file": "World/rules/realm.json", "key": f"init.{o}", "value": row, "big": False,
                    "address": {"th": f"ค่าของโลก › ค่าเริ่ม › {o}", "en": f"Realm › Start values › {o}"}})
    return out
