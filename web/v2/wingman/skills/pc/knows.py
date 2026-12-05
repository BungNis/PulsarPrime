"""v2 · Wingman skill pc/knows (8C-C3 · /ความรู้) — what the PC knows as the story starts: the places and roads on their
own map (Actors/pc/map_known.json — the 6A.5 fog: "been" = was there · "heard" = knows of it) and the people they already
know by name (Actors/<id>/known_by_pc.json — reveal.py: a name the PC knows is never masked). Languages and world lore
the PC knows have no store in v2 (8C spec ข้อ C)."""
ID = "knows"
ROOM = "pc"
NAME = {"th": "ความรู้", "en": "knowledge"}
GROUP = {"th": "ชีวิตรอบตัว", "en": "Life around them"}
DESC = {"th": "ที่/ทางที่รู้จัก · คนที่รู้จักชื่ออยู่แล้ว", "en": "places/roads they know · people they already know by name"}
READS = ["meta", "draft:pc", "places", "actors", "file:Actors/pc/map_known.json"]
PROMPT = "pc/knows.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"places": {"type": "array", "maxItems": 40, "items": {
              "type": "object", "additionalProperties": False, "required": ["id", "how"],
              "properties": {"id": _S(40), "how": {"type": "string", "enum": ["been", "heard"]}}}},
              "people": {"type": "array", "maxItems": 20, "items": _S(40)},
              "note": _S(600)}}
EXAMPLE = {"places": [{"id": "inn", "how": "been"}, {"id": "forest", "how": "heard"}], "people": ["marta"],
           "note": "รู้จักโรงเตี๊ยมกับป่า รู้จักมาร์ธาอยู่แล้ว"}


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    nodb = (ctx or {}).get("db") is None
    places = {p["id"] for p in reads.get("places") or [] if isinstance(p, dict) and not p.get("pending")} or ({"inn", "forest"} if nodb else set())
    people = {a["id"]: a for a in reads.get("actors") or [] if isinstance(a, dict) and a.get("id") != "pc"} or ({"marta": {"name": "มาร์ธา"}} if nodb else {})
    have = ((reads.get("file:Actors/pc/map_known.json") or {}).get("places") or {})
    out = []
    for p in proposal.get("places") or []:
        if p.get("id") in places and (have.get(p["id"]) or {}).get("how") != "been":   # never demote "been" to "heard"
            out.append({"file": "Actors/pc/map_known.json", "key": f"places.{p['id']}", "value": {"how": p["how"], "t_min": 0},
                        "big": False, "address": {"th": f"ตัวละครของคุณ › รู้จักที่ › {p['id']} ({'เคยไป' if p['how'] == 'been' else 'เคยได้ยิน'})",
                                                  "en": f"Your character › Knows place › {p['id']} ({p['how']})"}})
    for aid in proposal.get("people") or []:
        a = people.get(aid)
        if a and a.get("name"):
            out.append({"file": f"Actors/{aid}/known_by_pc.json", "key": "fields.name", "value": {"v": a["name"], "turn": 0, "true": True},
                        "big": False, "address": {"th": f"ตัวละครของคุณ › รู้จักคน › {a['name']}", "en": f"Your character › Knows › {a['name']}"}})
    return out
