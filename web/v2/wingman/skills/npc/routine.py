"""v2 · Wingman skill npc/routine (8D-D3 · /ตารางชีวิต) — where a person's week happens: Actors/<who>/routine.json
(routine.py 5D.2) + identity.home. The hours come from their JOB's pattern (jobs.json patterns · day/night/on_call …);
what is theirs alone is the map: places{work · home · sleep · eat · leisure · near → a place id on the map} and, only when
the brief says so, their own week (["work"×6,"rest"]) or a day of their own ({"rest": [[from_h, to_h, act, fn], …]}).
A place the map does not have is dropped (routine.place_for would never find it)."""
from ._common import who_of, addr

ID = "routine"
ROOM = "npc"
NAME = {"th": "ตารางชีวิต", "en": "daily life"}
GROUP = {"th": "ชีวิต", "en": "Life"}
DESC = {"th": "บ้าน · ที่ทำงาน · ที่กิน · ที่เที่ยว · สัปดาห์ของคนนี้", "en": "home · work · eats · leisure · their week"}
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:routine", "places", "file:World/jobs.json"]
PROMPT = "npc/routine.txt"
GATE = "white"
FNS = ["work", "home", "sleep", "eat", "leisure", "near"]                 # = routine.FNS
ACTS = ["bed", "meal", "work", "leisure", "home"]                          # = the acts of jobs.json patterns
KINDS = ["work", "rest"]
_PID = {"type": "string", "maxLength": 60}
_SLOT = {"type": "array", "minItems": 4, "maxItems": 4}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["places", "note"],
          "properties": {"places": {"type": "object", "additionalProperties": False, "properties": {f: _PID for f in FNS}},
                         "week": {"type": "array", "minItems": 1, "maxItems": 14, "items": {"type": "string", "enum": KINDS}},
                         "days": {"type": "object", "additionalProperties": False,
                                  "properties": {k: {"type": "array", "maxItems": 12, "items": _SLOT} for k in KINDS}},
                         "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"places": {"work": "inn", "home": "inn", "sleep": "inn", "eat": "inn", "leisure": "market"},
           "note": "อยู่และทำงานที่โรงเตี๊ยม ว่างไปเดินตลาด"}


def _slots(rows) -> list:
    """[[from_h, to_h, act, fn]] that cover hours in order — a bad row drops the whole day (a day with a hole would send
    the person nowhere for those hours: routine.slot_at finds no slot)."""
    out, h = [], 0
    for r in rows or []:
        if not (isinstance(r, list) and len(r) == 4):
            return []
        a, b, act, fn = r
        if not (isinstance(a, int) and isinstance(b, int) and a == h and a < b <= 24 and act in ACTS and fn in FNS):
            return []
        out.append([a, b, act, fn])
        h = b
    return out if h == 24 else []


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    known = {p.get("id") for p in reads.get("places") or [] if isinstance(p, dict)} if reads.get("places") is not None else None
    fp = f"Actors/{who}/routine.json"
    out = []
    pl = {f: str(v).strip() for f, v in (proposal.get("places") or {}).items()
          if f in FNS and str(v or "").strip() and (known is None or str(v).strip() in known)}
    if pl:
        out.append({"file": fp, "key": "places", "value": pl, "big": False, "address": addr(ctx, "ตารางชีวิต › สถานที่", "Daily life › Places")})
        home = pl.get("home") or pl.get("sleep")
        if home:
            out.append({"file": f"Actors/{who}/identity.json", "key": "home", "value": home, "big": False,
                        "address": addr(ctx, "บ้าน", "Home")})
    wk = [k for k in proposal.get("week") or [] if k in KINDS]
    if wk:
        out.append({"file": fp, "key": "week", "value": wk, "big": False, "address": addr(ctx, "ตารางชีวิต › สัปดาห์", "Daily life › Week")})
    days = {k: s for k, s in ((k, _slots(v)) for k, v in (proposal.get("days") or {}).items() if k in KINDS) if s}
    if days:
        out.append({"file": fp, "key": "days", "value": days, "big": False, "address": addr(ctx, "ตารางชีวิต › ชั่วโมง", "Daily life › Hours")})
    return out
