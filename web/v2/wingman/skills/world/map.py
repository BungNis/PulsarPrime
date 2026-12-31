"""v2 · Wingman skill world/map (8B · /แผนที่ · plan 6A + แผนระบบแผนที่ 10) — the places tree and the roads between them:
World/places/<id>/place.json {id, name, parent, layer_name, about, can[], env{outdoor}} · World/routes.json {routes[]}
(atlas.load_places · atlas.table — the map keeps CONNECTIONS, not shapes).

Decide first: big → small, the top 2-3 layers in one go (a realm › its towns › the buildings the story names); deeper
when looked at (plan 12.1). A place already on the map is kept: only the fields the model gives are proposed (a card
per field, so an author-set one is blocked, never overwritten). `can` is free words — the machine acts on the ones
tied to a meter (eat · drink · sleep · talk …) and the narrator reads the rest (loc_afford: an unknown word is not
refused). Siblings under one parent are already "near" each other (atlas) — routes are for what the tree cannot say
(a road between towns, a hidden path). ⚠️ A region of towns must be `links: "routes"` (atlas: a container only) or
the towns are "near" through it — two towns 40 km apart walked in 2 minutes via the region (found 10-04, B2 test M4).
The model may say so; and any parent whose children a far/cross_realm road joins gets it here regardless. routes.json is one list → one card with the whole list (old routes kept).
"""
import re

from .. import _own_place as OP

ID = "map"
ROOM = "world"
NAME = {"th": "แผนที่", "en": "map"}
GROUP = {"th": "พื้นที่/เวลา", "en": "Space & time"}
DESC = {"th": "สถานที่ใหญ่→เล็ก · เส้นทาง", "en": "places big→small · routes"}
READS = ["meta", "draft:world", "places", "file:World/routes.json", "opening", "actors", "factions",   # W6: owner ids
         "rules:travel"]                                                                         # W9: speeds for `hours`
PROMPT = "world/map.txt"
GATE = "yellow"

DISTS = ["adjacent", "near", "cross_town", "far", "cross_realm"]          # = data/world/travel.json dist_km
WAYS = ["road", "path", "water", "inside"]                                 # the ways travel.json methods run on
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["places", "routes", "note"],
    "properties": {
        "places": {"type": "array", "maxItems": 40, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name"],
            "properties": {"id": _S(40), "name": _S(80), "parent": {"type": ["string", "null"], "maxLength": 40},
                           "layer_name": _S(30), "about": _S(400), "area": _S(300),      # WINGCRAFT 12-25 · the narrator reads it; no builder wrote it (0 of 70 places)
                           "can": {"type": "array", "maxItems": 8, "items": _S(20)},
                           "outdoor": {"type": ["boolean", "null"]},
                           # WEATHERPLACE 12-07 · the sky of a top-level region (inherited by everything inside it)
                           "sky": {"type": ["object", "null"], "additionalProperties": False, "required": ["kind"],
                                   "properties": {"kind": {"enum": ["world", "climate", "fixed", "vacuum", "controlled"]},
                                                  "climate": {"type": ["string", "null"], "maxLength": 20},
                                                  "weather": {"type": ["array", "null"], "maxItems": 6, "items": _S(30)},
                                                  "note": {"type": ["string", "null"], "maxLength": 60}}},
                           "routes_only": {"type": ["boolean", "null"]},
                           "mobile": {"type": ["boolean", "null"]},                       # W6 (10-10): a ship · a caravan
                           "owner": {"type": ["string", "null"], "maxLength": 40},     # W6: a person or faction id
                           # MAPFIX C 12-04 · what it holds and how many (the checker counts its children against it ·
                           # a count above FULL_MAX is declared: samples made, the rest is the number) · a region
                           # nobody charted is `unexplored` (exempt — made when reached)
                           "holds": {"type": "array", "maxItems": 6, "items": {
                               "type": "object", "additionalProperties": False, "required": ["what", "n"],
                               "properties": {"what": _S(30), "n": {"type": "integer", "minimum": 0, "maximum": 1000000000}}}},
                           "unexplored": {"type": ["boolean", "null"]}}}},
        "routes": {"type": "array", "maxItems": 24, "items": {
            "type": "object", "additionalProperties": False, "required": ["a", "b", "dist", "way"],
            "properties": {"a": _S(40), "b": _S(40), "dist": {"type": "string", "enum": DISTS},
                           "way": {"type": "string", "enum": WAYS}, "hidden": {"type": "boolean"},
                           # W9 · how long the trip takes, by which travel method (a hyperlane of 2 days was 300 km
                           # = 9 minutes by FTL) → stored as km = hours × that method's speed, so atlas stays one ruler
                           "hours": {"type": ["number", "null"], "minimum": 0.02, "maximum": 100000},
                           "by": {"type": ["string", "null"], "maxLength": 30}}}},
        "note": _S(600),
        "plan_total": {"type": ["integer", "null"], "minimum": 0, "maximum": 100000},   # MAPFIX C2 · the agent's size of the whole ask
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["places", "routes"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"places": [
    {"id": "valley", "name": "หุบเขาแม่น้ำเงิน", "parent": None, "layer_name": "แคว้น", "about": "หุบเขาริมแม่น้ำ มีเมืองการค้าสองเมือง",
     "can": ["walk"], "outdoor": True, "routes_only": True, "holds": [{"what": "เมือง", "n": 2}]},
    {"id": "hollowford", "name": "ฮอลโลว์ฟอร์ด", "parent": "valley", "layer_name": "เมือง",
     "about": "เมืองการค้าเล็ก ๆ มีกำแพงไม้ล้อม", "can": ["walk", "talk"], "outdoor": True},
    {"id": "silverwharf", "name": "ท่าน้ำเงิน", "parent": "valley", "layer_name": "เมือง", "about": "เมืองท่าของสมาคมพ่อค้า",
     "can": ["walk", "talk"], "outdoor": True, "owner": "merchant_guild"},
    {"id": "grey_horse_inn", "name": "โรงเตี๊ยมม้าเทา", "parent": "hollowford", "layer_name": "อาคาร",
     "about": "โรงเตี๊ยมไม้สองชั้นกลางเมือง", "can": ["eat", "drink", "sleep", "talk"], "outdoor": False}],
    "routes": [{"a": "hollowford", "b": "silverwharf", "dist": "far", "way": "road", "hidden": False}],
    "note": "วางแผนที่สามชั้น: หุบเขา › สองเมือง › โรงเตี๊ยมที่เรื่องเริ่ม และถนนเชื่อมสองเมือง",
    "conflicts": []}

_F = {"name": ("ชื่อ", "Name"), "parent": ("อยู่ใน", "Inside"), "layer_name": ("ชั้น", "Layer"),
      "about": ("คำบรรยาย", "About"), "area": ("บรรยากาศย่าน", "Daily life"), "can": ("ทำอะไรได้", "Can"), "id": ("รหัส", "Id"),
      "env.outdoor": ("กลางแจ้ง", "Outdoor"), "env.sky": ("ท้องฟ้า/อากาศ", "Sky"), "links": ("เชื่อมกันด้วยถนนเท่านั้น", "Joined by roads only"),
      "mobile": ("เคลื่อนที่ได้", "Moves"), "owner": ("เจ้าของ", "Owner"), "holds": ("ข้างในมี", "Holds"),
      "unexplored": ("ยังไม่สำรวจ", "Unexplored")}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    known = {str(p.get("id")): p for p in reads.get("places") or [] if isinstance(p, dict)}
    rows = [dict(p, id=slug(p.get("id"))) for p in proposal.get("places") or [] if isinstance(p, dict) and slug(p.get("id"))]
    ids = set(known) | {p["id"] for p in rows}
    # W6 (10-10): who may own a place — a person or a faction of this save (no reader = validate: not checked)
    owners = None if reads.get("actors") is None and reads.get("factions") is None else \
        {str(x.get("id")) for k in ("actors", "factions") for x in reads.get(k) or [] if isinstance(x, dict)}
    parent_of = {k: (v or {}).get("parent") for k, v in known.items()}
    parent_of.update({p["id"]: slug(p.get("parent")) or None for p in rows})
    far_parents = set()                                   # children joined by a long road → their parent is a container
    for r in proposal.get("routes") or []:
        a, b = slug(r.get("a")), slug(r.get("b"))
        if r.get("dist") in ("far", "cross_realm") and parent_of.get(a) and parent_of.get(a) == parent_of.get(b):
            far_parents.add(parent_of[a])
    out = []
    for q in sorted(far_parents - {p["id"] for p in rows}):  # a parent already on the map: just the flag
        if q in known:
            nm = (known[q] or {}).get("name") or q
            out.append({"file": f"World/places/{q}/place.json", "key": "links", "value": "routes", "big": False,
                        "address": {"th": f"แผนที่ › {nm} › {_F['links'][0]}", "en": f"Map › {nm} › {_F['links'][1]}"}})
    for p in rows:
        pid, name = p["id"], str(p.get("name") or "").strip() or p["id"]
        fields = {"name": name, "layer_name": str(p.get("layer_name") or "").strip(),
                  "about": str(p.get("about") or "").strip(), "area": str(p.get("area") or "").strip(),
                  "can": [w for w in (slug(x) for x in p.get("can") or []) if w]}
        par = slug(p.get("parent"))
        if par and par in ids and par != pid:              # a parent nobody has is dropped, never a dangling id
            fields["parent"] = par
        if isinstance(p.get("outdoor"), bool):
            fields["env.outdoor"] = p["outdoor"]
        if isinstance(p.get("sky"), dict):                 # WEATHERPLACE 12-07 · a bad sky is dropped, never written
            from ....climate import sky_clean
            raw = {k: v for k, v in p["sky"].items() if v is not None}
            sk = sky_clean(raw)
            if sk:
                fields["env.sky"] = sk
        if p.get("routes_only") is True or pid in far_parents:
            fields["links"] = "routes"
        if p.get("mobile") is True:
            fields["mobile"] = True
        if isinstance(p.get("holds"), list):               # MAPFIX C · [] is said on purpose: nothing inside
            hs = [{"what": str(h.get("what") or "").strip(), "n": int(h.get("n") or 0)} for h in p["holds"]
                  if isinstance(h, dict) and str(h.get("what") or "").strip() and isinstance(h.get("n"), int)]
            fields["holds"] = hs
        if p.get("unexplored") is True:
            fields["unexplored"] = True
        o = str(p.get("owner") or "").strip()
        if o and (owners is None or o in owners):
            fields["owner"] = OP.owner_card(o)
        if pid not in known:
            fields = {"id": pid, **fields}
        fp = f"World/places/{pid}/place.json"
        for k, v in fields.items():
            if v in ("", None) or (v == [] and k != "holds"):
                continue
            th, en = _F[k]
            out.append({"file": fp, "key": k, "value": v, "big": False,
                        "address": {"th": f"แผนที่ › {name} › {th}", "en": f"Map › {name} › {en}"}})
    old = [dict(r) for r in ((reads.get("file:World/routes.json") or {}).get("routes") or []) if isinstance(r, dict)]
    have = {frozenset((r.get("a"), r.get("b"))): r for r in old}
    new, timed = [], 0
    for r in proposal.get("routes") or []:
        a, b = slug(r.get("a")), slug(r.get("b"))
        if not (a in ids and b in ids and a != b):
            continue
        km = route_km(r, reads, (ctx or {}).get("db"))
        was = have.get(frozenset((a, b)))
        if was is not None:                      # W9 · a route already there changes only its travel time
            if km is not None and was.get("km") != km:
                was["km"] = km
                timed += 1
            continue
        row = {"id": f"{a}__{b}", "a": a, "b": b, "dist": r["dist"] if r.get("dist") in DISTS else "near",
               "way": r["way"] if r.get("way") in WAYS else "path", **({"hidden": True} if r.get("hidden") else {})}
        if km is not None:
            row["km"] = km
        have[frozenset((a, b))] = row
        new.append(row)
    if new or timed:
        what = " · ".join(x for x in (f"+{len(new)}" if new else "", f"เวลาเดินทาง {timed}" if timed else "") if x)
        out.append({"file": "World/routes.json", "key": "routes", "value": old + new, "big": False,
                    "address": {"th": f"แผนที่ › เส้นทาง ({what})", "en": f"Map › Routes (+{len(new)} · {timed} timed)"}})
    return out


def route_km(r, reads, db=None):
    """W9 · `hours` by `by` → km at that method's speed (unknown method → walking speed). None = no time given."""
    try:
        h = float(r.get("hours"))
    except (TypeError, ValueError):
        return None
    if h <= 0:
        return None
    from web.v2 import atlas
    methods = dict(atlas.table(db)["methods"])                 # the defaults + this world's own ways (one merge)
    methods.update((reads.get("rules:travel") or {}).get("methods") or {})
    m = methods.get(str(r.get("by") or "")) or methods.get("walk") or {"kmh": 5}
    return round(h * float(m.get("kmh") or 5), 1)
