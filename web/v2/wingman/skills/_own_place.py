"""v2 W6 (10-10 · เจ้านาย "จัดการเลยเพราะเร่งด่วน") · a person's OWN places, made from the PC / NPC room — a home, a
room, a vehicle (a family's transport ship) — without walking to the world room. One logic, two rooms (pc/place.py ·
npc/place.py), the same cards the world room's /แผนที่ writes:

    World/places/<id>/place.json  {id, name, parent, layer_name, about, can[], env{outdoor}, mobile, owner{actual,…}}
    Actors/<who>/identity.json    home = the place they live in (skipper.base_of for the PC · routine/scene for an NPC)

Found on the real model (10-10, "ไซไฟแฟนตาซี"): the author's PC lives on his mother's ship — the PC room could not make
the ship (no place skill), the world room did not know who the PC or the mother were, and /แผนที่ had no owner/mobile.

Rules: a new place hangs under a place the map HAS (a home with no parent joins nothing — atlas walks the tree) · the
owner is a person of this story (an Actors id, "self" = this person) or a faction, never a made-up id · `mobile` = it
moves with its inside (atlas relocate) · a place already on the map is only given what is asked (owner · mobile · home)."""
import re

_S = lambda n: {"type": "string", "maxLength": n}
PC = "pc"

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["places", "note"],
    "properties": {
        "places": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name"],
            "properties": {"id": _S(40), "name": _S(80), "parent": {"type": ["string", "null"], "maxLength": 40},
                           "layer_name": _S(30), "about": _S(400),
                           "can": {"type": "array", "maxItems": 8, "items": _S(20)},
                           "outdoor": {"type": ["boolean", "null"]},
                           "mobile": {"type": ["boolean", "null"]},
                           "owner": {"type": ["string", "null"], "maxLength": 40},
                           "home": {"type": ["boolean", "null"]}}}},
        "note": _S(600),
    },
}

_F = {"id": ("รหัส", "Id"), "name": ("ชื่อ", "Name"), "parent": ("อยู่ใน", "Inside"), "layer_name": ("ชั้น", "Layer"),
      "about": ("คำบรรยาย", "About"), "can": ("ทำอะไรได้", "Can"), "env.outdoor": ("กลางแจ้ง", "Outdoor"),
      "mobile": ("เคลื่อนที่ได้", "Moves"), "owner": ("เจ้าของ", "Owner")}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def owner_card(oid: str) -> dict:
    """The atlas owner shape (atlas.owner_of reads `actual`; seize appends to history)."""
    return {"actual": oid, "claims": [], "status": "set", "history": []}


def writes(proposal: dict, ctx: dict, who: str, who_name: str, addr) -> list:
    """→ Writes. `who` = the person this call is about ("pc" in the PC room · the selected NPC · "" = nobody: places
    only, no home). `addr(th, en)` labels a person's own field; a place's cards are labelled แผนที่ › <place>."""
    reads = (ctx or {}).get("reads") or {}
    known = {str(p.get("id")): p for p in reads.get("places") or [] if isinstance(p, dict)}
    people = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)}
    facs = {str(f.get("id")) for f in reads.get("factions") or [] if isinstance(f, dict)}
    if who:
        people.add(who)
    rows = [dict(p, id=slug(p.get("id"))) for p in proposal.get("places") or [] if isinstance(p, dict) and slug(p.get("id"))]
    ids = set(known) | {p["id"] for p in rows}
    checked = reads.get("places") is not None           # no reader (registry.validate) = nothing to check the parent against
    out, home = [], None
    for p in rows:
        pid, new = p["id"], p["id"] not in known
        name = str(p.get("name") or "").strip() or (known.get(pid) or {}).get("name") or pid
        par = slug(p.get("parent"))
        if new and not (par and par != pid and (par in ids or not checked)):
            continue                                   # a new place nobody can walk into is never made
        o = str(p.get("owner") or "").strip()
        o = who if o == "self" and who else o
        fields = {}
        if new:
            fields = {"id": pid, "name": name, "parent": par, "layer_name": str(p.get("layer_name") or "").strip(),
                      "about": str(p.get("about") or "").strip(),
                      "can": [w for w in (slug(x) for x in p.get("can") or []) if w]}
            if isinstance(p.get("outdoor"), bool):
                fields["env.outdoor"] = p["outdoor"]
        if p.get("mobile") is True:
            fields["mobile"] = True
        if o and (o in people or o in facs or reads.get("actors") is None):
            fields["owner"] = owner_card(o)
        fp = f"World/places/{pid}/place.json"
        for k, v in fields.items():
            if v in ("", [], None):
                continue
            th, en = _F[k]
            out.append({"file": fp, "key": k, "value": v, "big": False,
                        "address": {"th": f"แผนที่ › {name} › {th}", "en": f"Map › {name} › {en}"}})
        if p.get("home") is True and home is None:
            home = pid
    if who and home:
        out.append({"file": f"Actors/{who}/identity.json", "key": "home", "value": home, "big": False,
                    "address": addr("บ้าน", "Home")})
    return out
