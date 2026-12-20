"""v2 · Wingman skill world/cast (NPCGEN N4 · /โทนนักแสดง) — how this world's random people are drawn: the cast tone
(`default_tone`: one of the tones the maker knows — anime · drama · gritty …) and the twist rate (`twist_rate`: how often a
person's inside differs from their outside, a fraction 0 … 1/2), in World/rules/npcgen.json through rulebook.lock. A proposal
only: it is a card until the author presses confirm. Code validates — a tone the rule book does not list and a rate outside
0 … 1/2 are refused, never written. Only NEW random people follow it (npcgen.make reads RB.get(db, "npcgen")); cards that
exist are untouched."""
from fractions import Fraction

ID = "cast"
ROOM = "world"
NAME = {"th": "โทนนักแสดง", "en": "cast tone"}
GROUP = {"th": "สิ่งมีชีวิต/ค่า", "en": "Values"}
DESC = {"th": "โทนหน้าตาของคนที่ระบบสุ่ม (อนิเมะ · ละคร · ดิบ) + อัตราหักมุม (นิสัยข้างในต่างจากข้างนอก)",
        "en": "the look of the people the machine draws (anime · drama · gritty) + the twist rate (inside unlike outside)"}
READS = ["meta", "draft:world"]
PROMPT = "world/cast.txt"
GATE = "white"
FILE = "World/rules/npcgen.json"
MAX_TWIST = Fraction(1, 2)

_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"tone": _S(30), "twist": {"type": "number", "minimum": 0, "maximum": 0.5}, "note": _S(600)}}
EXAMPLE = {"tone": "drama", "twist": 0.2, "note": "ตั้งโทนละคร (หน้าตาผสม) และหักมุมประมาณหนึ่งในห้า — มีผลกับคนที่สุ่มใหม่"}


def prep(db, message, who, reads) -> dict:
    from web.v2 import npcgen as NG
    T = NG.rules(db)
    return {"current": {"default_tone": T.get("default_tone"), "twist_rate": T.get("twist_rate")},
            "tones": {k: (v or {}).get("th") for k, v in (T.get("tones") or {}).items()}}


def rate_of(x):
    """A twist rate as the rule file keeps it ("a/b" or 0) — None when it is not a number in 0 … 1/2."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    f = Fraction(x).limit_denominator(100)
    if f < 0 or f > MAX_TWIST:
        return None
    return int(f) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import npcgen as NG
    T = NG.rules((ctx or {}).get("db"))
    out, bad = [], []
    tone = str(proposal.get("tone") or "").strip()
    if tone:
        if tone in (T.get("tones") or {}):
            out.append({"file": FILE, "key": "default_tone", "value": tone, "big": False,
                        "address": {"th": f"โทนนักแสดง › โทนตั้งต้น = {tone}", "en": f"Cast tone › default tone = {tone}"}})
        else:
            bad.append(f"โทน \"{tone}\" ไม่มีในโลกนี้ (มี: {' · '.join(sorted(T.get('tones') or {}))})")
    if proposal.get("twist") is not None:
        r = rate_of(proposal["twist"])
        if r is None:
            bad.append(f"อัตราหักมุม {proposal['twist']} อยู่นอก 0 ถึง 0.5")
        else:
            out.append({"file": FILE, "key": "twist_rate", "value": r, "big": False,
                        "address": {"th": f"โทนนักแสดง › อัตราหักมุม = {r}", "en": f"Cast tone › twist rate = {r}"}})
    if bad:
        proposal["note"] = (str(proposal.get("note") or "") + "\n🔴 " + " · ".join(bad)).strip()
    return out
