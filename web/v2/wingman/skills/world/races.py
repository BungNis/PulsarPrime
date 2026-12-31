"""v2 · Wingman skill world/races (แผนวิงแมนคุยได้ K3b · /เผ่า) — the races of this world and the body each one walks
with: World/races.json {"races": {<id>: {name, about, body_as, why, by}}} (web/v2/races.py reads it for every body
lookup). A race with its own body file needs no stand-in; one without gets the CLOSEST body that exists (today: human)
and a one-line why — what the stand-in body cannot do (wings, long life) is text for the world book, not a number here.
One card per race (key "races.<id>"). POSES ⑦ (10-19): `bodytraits` = what the race's body has (tail · horns · wings ·
animal_ears · fur · scales · tentacles · extra_arms · slime) — the poses read it; a person's own override is /ท่า in the NPC room.
NR · R3: `contact` (unknown | rumor | known; missing = known) says how far the PC's world has met the race — an unmet race
never appears in the crowd (population) or the Narrator's book outside its `home_places` (place ids). Only this card (the
author) and the beat label `first_contact` change it; a rewrite that does not say it keeps what the row had.
NR-b: a row may also carry a world-local race sheet — `like` (the closest library race id) · `gen` (the same shape as the
library sheets' `gen`: height · skin/hair/eyes · parts · life_stages.child_until · persona nudges · names · cross) ·
`filled` (the gen keys the Wingman took from `like` because the author did not say them — shown on the card so the
author sees what was guessed). A rewrite that omits them keeps what the row had. gen.life_stages.child_until is the
life stage in normal play only — the adult-content gate uses one wall of 18 for every race (owner 12-25).
"""
import re

from web.v2 import races as RACES

ID = "races"
ROOM = "world"
NAME = {"th": "เผ่า", "en": "races"}
GROUP = {"th": "สิ่งมีชีวิต/ค่า", "en": "Values"}
DESC = {"th": "เผ่าของโลก · ร่างกายที่แต่ละเผ่าใช้ (ไม่มีร่างตรง → ร่างที่ใกล้สุด)",
        "en": "the world's races · the body each one uses (none of its own → the closest)"}
READS = ["meta", "draft:world", "bodies", "races", "race_library"]
PROMPT = "world/races.txt"
GATE = "yellow"

_S = lambda n: {"type": "string", "maxLength": n}
AXES = ("open", "consc", "extra", "agree", "neuro")
GEN_KEYS = ("height", "skin", "hair", "eyes", "parts", "life_stages", "persona", "names", "adult_body", "cross")
try:
    LIKE_IDS = RACES.library_ids()
except Exception:                                         # no library at import (never in a real run) — validate() then fails loud
    LIKE_IDS = []
_NUM = lambda lo, hi: {"type": "number", "minimum": lo, "maximum": hi}
_RANGE = {"type": "array", "minItems": 2, "maxItems": 2, "items": _NUM(30, 1000)}
_WORDS = {"type": "array", "maxItems": 16, "items": _S(30)}
_SYL = {"type": "array", "maxItems": 12, "items": _S(14)}
_NAMES = {"type": "object", "additionalProperties": False, "properties": {"pre": _SYL, "suf": _SYL}}
GEN_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "height": {"type": "object", "additionalProperties": False, "properties": {"m": _RANGE, "f": _RANGE}},
        "skin": _WORDS, "hair": _WORDS, "eyes": _WORDS,
        "parts": {"type": "array", "maxItems": 12, "items": {
            "type": "object", "additionalProperties": False, "required": ["th"], "properties": {"id": _S(30), "th": _S(140)}}},
        "life_stages": {"type": "object", "additionalProperties": False, "properties": {"child_until": {"type": "integer", "minimum": 0, "maximum": 2000}}},
        "persona": {"type": "object", "additionalProperties": False, "properties": {a: {"type": "integer", "minimum": -30, "maximum": 30} for a in AXES}},
        "names": {"type": "object", "additionalProperties": False, "properties": {"male": _NAMES, "female": _NAMES, "family": _NAMES}},
        "cross": {"type": "object", "additionalProperties": False, "properties": {
            "can_breed_with": {"type": "array", "maxItems": 12, "items": _S(40)}, "child_race": _S(20),
            "half_traits": {"type": "object", "additionalProperties": _S(200)}}},
    },
}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["races", "note"],
    "properties": {
        "races": {"type": "array", "maxItems": 40, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "name", "body_as"],
            "properties": {"id": _S(40), "name": _S(60), "about": _S(400), "body_as": _S(40), "why": _S(300),
                           "by": {"type": "string", "enum": ["author", "wingman"]},
                           "contact": {"type": "string", "enum": ["unknown", "rumor", "known"]},
                           "home_places": {"type": "array", "maxItems": 20, "items": _S(60)},
                           "like": {"type": "string", "enum": LIKE_IDS or [""]},
                           "gen": GEN_SCHEMA,
                           "filled": {"type": "array", "maxItems": len(GEN_KEYS), "items": {"enum": list(GEN_KEYS)}},
                           "bodytraits": {"type": "array", "maxItems": 9, "items": {"enum": ["tail", "horns", "wings", "animal_ears",
                                                                                           "fur", "scales", "tentacles", "extra_arms", "slime"]}}}}},
        "note": _S(600),
    },
}

EXAMPLE = {"races": [
    {"id": "elf", "name": "เอลฟ์", "about": "ผู้คนอายุยืนแห่งป่าลึก หูแหลม", "body_as": "human",
     "why": "ร่างกายเหมือนมนุษย์ อายุยืนกับหูแหลมเป็นคำบรรยาย", "by": "author"}],
    "note": "เอลฟ์ใช้ร่างมนุษย์ไปก่อน ความต่างอยู่ในสมุดโลก"}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    have = {b.get("id") for b in reads.get("bodies") or [] if isinstance(b, dict)} or {"human"}
    out = []
    for r in proposal.get("races") or []:
        rid, name = slug(r.get("id")), str(r.get("name") or "").strip()
        if not rid or not name:
            continue
        body = slug(r.get("body_as"))
        if rid in have:
            body = rid                                     # it has its own body — never a stand-in
        elif body not in have:
            body = slug(r.get("like")) if slug(r.get("like")) in have else RACES.FALLBACK                          # a body that does not exist is no stand-in
        value = {"name": name, "about": str(r.get("about") or "").strip(), "body_as": body,
                 "why": str(r.get("why") or "").strip(), "by": r.get("by") if r.get("by") in ("author", "wingman") else "wingman"}
        old = ((reads.get("races") or {}).get("declared") or {}).get(rid) or {}
        bt = r.get("bodytraits") if isinstance(r.get("bodytraits"), list) else old.get("bodytraits")
        if bt:                                             # POSES ⑦ · what this race's body has (a tail, wings …) — kept when not said
            value["bodytraits"] = list(dict.fromkeys(bt))
        ct = r.get("contact") if r.get("contact") in RACES.CONTACTS else old.get("contact")        # NR · R3 · kept when not said
        if ct in RACES.CONTACTS and (ct != "known" or "contact" in old):
            value["contact"] = ct
        hp = r.get("home_places") if isinstance(r.get("home_places"), list) else old.get("home_places")
        if hp:
            value["home_places"] = list(dict.fromkeys(str(x).strip() for x in hp if str(x).strip()))
        _sheet_fields(value, r, old, rid)
        out.append({"file": RACES.FILE, "key": f"races.{rid}", "value": value, "big": False,
                    "address": {"th": f"เผ่า › {name} (ร่าง {body})", "en": f"Races › {name} (body {body})"}})
    return out


def clean_gen(g) -> dict:
    """Loose-but-safe copy of a proposed `gen`: only known keys, right types, bounded lists. Anything off is dropped (the
    card shows what is left) — the schema already refuses most of it; this guards direct callers too."""
    if not isinstance(g, dict):
        return {}
    out = {}
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)
    h = g.get("height")
    if isinstance(h, dict):
        hh = {k: [float(x) if isinstance(x, float) else int(x) for x in v] for k, v in h.items()
              if k in ("m", "f") and isinstance(v, list) and len(v) == 2 and all(num(x) and 30 <= x <= 1000 for x in v) and v[0] <= v[1]}
        if hh:
            out["height"] = hh
    for k in ("skin", "hair", "eyes"):
        v = g.get(k)
        if isinstance(v, list):
            w = [str(x).strip()[:30] for x in v if isinstance(x, str) and x.strip()][:16]
            if w:
                out[k] = w
    if isinstance(g.get("parts"), list):
        ps = [{**({"id": slug(x.get("id"))} if slug(x.get("id")) else {}), "th": str(x["th"]).strip()[:140]}
              for x in g["parts"] if isinstance(x, dict) and isinstance(x.get("th"), str) and x["th"].strip()][:12]
        if ps:
            out["parts"] = ps
    cu = (g.get("life_stages") or {}).get("child_until") if isinstance(g.get("life_stages"), dict) else None
    if isinstance(cu, int) and not isinstance(cu, bool) and 0 <= cu <= 2000:
        out["life_stages"] = {"child_until": cu}
    if isinstance(g.get("persona"), dict):
        pp = {a: int(v) for a, v in g["persona"].items() if a in AXES and isinstance(v, int) and not isinstance(v, bool) and -30 <= v <= 30}
        if pp:
            out["persona"] = pp
    if isinstance(g.get("names"), dict):
        nn = {}
        for k in ("male", "female", "family"):
            d = g["names"].get(k)
            if isinstance(d, dict):
                x = {j: [str(y).strip()[:14] for y in d.get(j) or [] if isinstance(y, str) and y.strip()][:12] for j in ("pre", "suf")}
                if x["pre"] or x["suf"]:
                    nn[k] = x
        if nn:
            out["names"] = nn
    c = g.get("cross")
    if isinstance(c, dict):
        cc = {}
        if isinstance(c.get("can_breed_with"), list):
            cc["can_breed_with"] = [str(x).strip()[:40] for x in c["can_breed_with"] if isinstance(x, str) and x.strip()][:12]
        if isinstance(c.get("child_race"), str) and c["child_race"].strip():
            cc["child_race"] = c["child_race"].strip()[:20]
        if isinstance(c.get("half_traits"), dict):
            cc["half_traits"] = {str(k)[:30]: str(v)[:200] for k, v in c["half_traits"].items() if isinstance(v, str)}
        if cc:
            out["cross"] = cc
    return out


def _sheet_fields(value: dict, r: dict, old: dict, rid: str) -> None:
    """NR-b · `like` · `gen` · `filled` onto the row. Omitted = what the row had. A gen key the proposal lacks is taken from
    the `like` library sheet (the closest race) and named in `filled` — the author sees what was guessed on the card."""
    like = slug(r.get("like")) if slug(r.get("like")) in LIKE_IDS else (old.get("like") if old.get("like") in LIKE_IDS else "")
    if like:
        value["like"] = like
    new = clean_gen(r.get("gen")) if r.get("gen") is not None else {}
    prev = old.get("gen") if isinstance(old.get("gen"), dict) else {}
    if not new and not prev and not like:
        return
    gen = {**prev, **new}
    said = {k for k in (r.get("filled") or []) if k in GEN_KEYS} if isinstance(r.get("filled"), list) else set(old.get("filled") or [])
    kept = {k for k in (old.get("filled") or []) if k in prev and k not in new}          # old guesses the rewrite did not touch
    filled = (said & set(new)) | kept
    if like:
        lib = (RACES._sheet(like).get("gen") or {})
        for k in GEN_KEYS:
            if k not in gen and k in lib:
                gen[k] = lib[k]
                filled.add(k)
    if gen:
        value["gen"] = gen
        value["filled"] = [k for k in GEN_KEYS if k in filled and k in gen]
