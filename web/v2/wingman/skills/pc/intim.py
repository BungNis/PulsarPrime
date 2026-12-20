"""v2 · Wingman skill pc/intim (8C-C3 · /เพศ) — the PC's body in the sexual layer: Actors/pc/intim.json exp (how much
experience — sensitivity is derived from it × the body part) · contra (on birth control) · sti · identity.cycle_start
(day 0-27 of the cycle on day 0, a body that has one) · W13 `form` (the sexual body as words: size · shape · what is
sensitive · stamina · how much — the Narrator shows it and the partner REACTS to it) · identity.refractory_min (their own
minutes between peaks). The PC's mind is the player's: no shame/corruption/consent/wants/tastes here.
⛔ Mature mode only (MATURE_ONLY — not on the menu, not offered, writes nothing otherwise) and never for a PC under the
adult age (the intim.adult wall — memory pulsarprime_adult_wall). Virginity is derived from the first record (10.2-6)."""
ID = "intim"
ROOM = "pc"
MATURE_ONLY = True
NAME = {"th": "เพศ", "en": "intimacy"}
GROUP = {"th": "ชีวิตรอบตัว", "en": "Life around them"}
DESC = {"th": "ประสบการณ์ · ร่างกายทางเพศ (ขนาด/รูปทรง/จุดไว/ความอึด) · ช่วงพักหลังถึง · คุมกำเนิด · รอบเดือน (โหมดผู้ใหญ่)",
        "en": "experience · the sexual body (size/shape/sensitive spots/stamina — as words) · rest minutes between peaks · "
              "birth control · cycle (mature mode) · the PC's desires/tastes are the player's — not stored"}
READS = ["meta", "draft:pc", "actor:pc:identity"]
PROMPT = "pc/intim.txt"
GATE = "white"
from web.v2 import intim as _IN                       # PACE (10-12) · the body's pace · pent-up · what sets it off — set by the player
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"exp": {"type": "integer", "minimum": 0, "maximum": 10000}, "contra": {"type": "boolean"},
                         "sti": {"type": "boolean"}, "cycle_start": {"type": "integer", "minimum": 0, "maximum": 27},
                         "form": {"type": "string", "maxLength": 600},   # LOOPWING · 300 cut the body text + its climax style (live 452)
                         "refractory_min": {"type": "integer", "minimum": 0, "maximum": 600},
                         "notes": {"type": "string", "maxLength": 600},   # CARDSTANDARD C3 · the intim group's free note
                         "note": {"type": "string", "maxLength": 600}, **_IN.pace_schema(True)}}
EXAMPLE = {"exp": 3, "contra": True, "form": "ร่างผอมแต่แข็งแรง อึดกว่าที่ดู", "note": "มีประสบการณ์มาบ้าง ใช้สมุนไพรคุมกำเนิด"}


def allowed(reads, db) -> bool:
    """mature on and an adult PC — the same wall as intim.adult (age from the card on day 0)."""
    meta = (reads or {}).get("meta")
    card = (reads or {}).get("actor:pc:identity") or {}
    if db is None and meta is None:                    # validate(EXAMPLE) — no save to ask
        return True
    if not (meta or {}).get("mature"):
        return False
    from web.v2 import intim as IN
    return IN.adult_card(card, None, db)                          # one rule: no age = an adult, a number under the wall = not


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    if not allowed(reads, (ctx or {}).get("db")):
        return []
    card = reads.get("actor:pc:identity") or {}
    out = []
    a = lambda th, en: {"th": f"ตัวละครของคุณ › เพศ › {th}", "en": f"Your character › Intimacy › {en}"}
    if isinstance(proposal.get("exp"), int) and not isinstance(proposal.get("exp"), bool):
        out.append({"file": "Actors/pc/intim.json", "key": "exp", "value": proposal["exp"], "big": True, "address": a(f"ประสบการณ์ {proposal['exp']}", f"experience {proposal['exp']}")})
    for k, th in (("contra", "คุมกำเนิด"), ("sti", "โรคติดต่อทางเพศ")):
        if isinstance(proposal.get(k), bool):
            out.append({"file": "Actors/pc/intim.json", "key": k, "value": proposal[k], "big": True, "address": a(f"{th}: {'ใช่' if proposal[k] else 'ไม่'}", f"{k}: {proposal[k]}")})
    if isinstance(proposal.get("form"), str) and proposal["form"].strip():
        out.append({"file": "Actors/pc/intim.json", "key": "form", "value": proposal["form"].strip(), "big": True,
                    "address": a(f"ร่างกายทางเพศ: {proposal['form'].strip()}", f"sexual body: {proposal['form'].strip()}")})
    if isinstance(proposal.get("notes"), str) and proposal["notes"].strip():
        out.append({"file": "Actors/pc/intim.json", "key": "notes", "value": proposal["notes"].strip(), "big": True,
                    "address": a("บันทึกเรื่องเพศ", "intimacy notes")})
    r = proposal.get("refractory_min")
    if isinstance(r, int) and not isinstance(r, bool):
        out.append({"file": "Actors/pc/intim.json", "key": "refractory_min", "value": r, "big": True,   # CARDSTANDARD C4 · its home
                    "address": a(f"พักหลังถึง {r} นาที", f"rest after a peak {r} min")})
    if isinstance(proposal.get("cycle_start"), int) and card.get("sex") == "female":
        out.append({"file": "Actors/pc/identity.json", "key": "cycle_start", "value": proposal["cycle_start"], "big": True,
                    "address": a(f"รอบเดือนวันที่ {proposal['cycle_start']}", f"cycle day {proposal['cycle_start']}")})
    out += _IN.pace_writes(proposal, "Actors/pc/intim.json", a, is_pc=True, db=(ctx or {}).get("db"))
    return out
