"""v2 · Wingman skill world/law (8B · /กฎหมาย · 6D.2) — what is a crime, and where: World/rules/law.json through
rulebook.lock (law.table = rulebook.get "law"):
  crimes.<id>            {th, sev 1-10}   a crime this world adds to the catalog (assault · murder · theft · … are given)
  books.<faction>.<crime> sev 1-10 | "legal"   how the faction that holds an area judges it (no book = the catalog's sev)
A book belongs to a faction that exists (World/factions) — a book for nobody is dropped. Play locks a crime it meets for
the first time (source play) — this skill is the author's way in before that.
"""
import re

ID = "law"
ROOM = "world"
NAME = {"th": "กฎหมาย", "en": "law"}
GROUP = {"th": "สังคม", "en": "Society"}
DESC = {"th": "อะไรผิด · ผิดแค่ไหน · ต่อฝ่าย", "en": "what is a crime · how grave · per faction"}
READS = ["meta", "draft:world", "rules:law", "factions"]
PROMPT = "world/law.txt"
GATE = "white"

_S = lambda n: {"type": "string", "maxLength": n}
_SEV = {"type": "integer", "minimum": 1, "maximum": 10}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["crimes", "books", "note"],
    "properties": {
        "crimes": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "th", "sev"],
            "properties": {"id": _S(30), "th": _S(60), "sev": _SEV}}},
        "books": {"type": "array", "maxItems": 30, "items": {
            "type": "object", "additionalProperties": False, "required": ["faction", "crime", "sev", "legal"],
            "properties": {"faction": _S(40), "crime": _S(30), "sev": {"type": ["integer", "null"], "minimum": 1, "maximum": 10},
                           "legal": {"type": "boolean"}}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["crimes", "books"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"crimes": [{"id": "magic_use", "th": "ใช้เวทในเขตเมือง", "sev": 4}],
           "books": [{"faction": "guild", "crime": "smuggling", "sev": None, "legal": True},
                     {"faction": "guild", "crime": "theft", "sev": 3, "legal": False}],
           "note": "เพิ่มความผิดใช้เวทในเมือง · สมาคมพ่อค้าถือว่าลักลอบขนของไม่ผิด แต่ลงโทษขโมยหนักกว่าปกติ", "conflicts": []}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    known_crimes = set(((reads.get("rules:law") or {}).get("crimes") or {}))
    facs = {f.get("id"): f.get("name") or f.get("id") for f in reads.get("factions") or [] if isinstance(f, dict)}
    out = []
    for c in proposal.get("crimes") or []:
        cid, th = slug(c.get("id")), str(c.get("th") or "").strip()
        if cid and th and isinstance(c.get("sev"), int):
            known_crimes.add(cid)
            out.append({"file": "World/rules/law.json", "key": f"crimes.{cid}", "value": {"th": th, "sev": c["sev"]},
                        "big": False, "address": {"th": f"กฎหมาย › ความผิด › {th}", "en": f"Law › Crimes › {cid}"}})
    for b in proposal.get("books") or []:
        fid, cid = slug(b.get("faction")), slug(b.get("crime"))
        if fid not in facs or cid not in known_crimes:
            continue                                # a book for nobody, or for a crime nobody declared
        v = "legal" if b.get("legal") else b.get("sev")
        if v != "legal" and not isinstance(v, int):
            continue
        out.append({"file": "World/rules/law.json", "key": f"books.{fid}.{cid}", "value": v, "big": False,
                    "address": {"th": f"กฎหมาย › {facs[fid]} › {cid}", "en": f"Law › {fid} › {cid}"}})
    return out
