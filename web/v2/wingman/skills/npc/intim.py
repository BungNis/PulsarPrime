"""v2 · Wingman skill npc/intim (8D-D4 · /ใกล้ชิด) — a person's body and mind in the sexual layer before the story:
Actors/<who>/intim.json exp · shame (0-100) · corrupt (0-100) · broken (0-4, the mind-break ladder) · sti · contra — an NPC
HAS the mind fields (the PC's are the player's) — + identity.json cycle_start (a body with a cycle) · refractory_min (their
own window, 0 = none) · sex_worker (intim.sex_worker) · W13 `form` (the sexual body as words) + `drive` (how much they want
it, their habits, what draws them, how they are in bed) — the Narrator shows both and the partner REACTS. ⛔ Mature mode only (MATURE_ONLY) and never for anyone under the
adult age (intim.adult — the card's age on day 0; no age and no adult life stage = not an adult). Every card is `big`."""
from ._common import who_of, addr

ID = "intim"
ROOM = "npc"
MATURE_ONLY = True
NAME = {"th": "ใกล้ชิด", "en": "intimacy"}
GROUP = {"th": "ความสามารถ", "en": "Abilities"}
DESC = {"th": "ประสบการณ์ · ร่างกายทางเพศ (ขนาด/รูปทรง/จุดไว) · นิสัยทางเพศ (ความต้องการ/สิ่งที่ชอบ/สเปก) · ความอัปยศ/ความเสื่อมสะสม · คุมกำเนิด · รอบเดือน (โหมดผู้ใหญ่)",
        "en": "experience · the sexual body (size/shape/sensitive spots — as words) · sexual drive (how much they want it, "
              "habits, tastes, their type) · shame/corruption so far · birth control · cycle (mature mode)"}
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:intim", "actor:@:goals", "people"]   # WANT W3 · whom the card names
PROMPT = "npc/intim.txt"
GATE = "white"
from web.v2 import intim as _IN                       # PACE (10-12) · pace · pent-up · likes/offs — words, the machine counts
_I = lambda lo, hi: {"type": "integer", "minimum": lo, "maximum": hi}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"exp": _I(0, 10000), "shame": _I(0, 100), "corrupt": _I(0, 100), "broken": _I(0, 4),
                         "contra": {"type": "boolean"}, "sti": {"type": "boolean"}, "cycle_start": _I(0, 27),
                         "refractory_min": _I(0, 600), "sex_worker": {"type": "boolean"},
                         "form": {"type": "string", "maxLength": 600}, "drive": {"type": "string", "maxLength": 600}, "notes": {"type": "string", "maxLength": 600},   # C3 notes · LOOPWING · 300 cut a card + its climax style (live 452)
                         "note": {"type": "string", "maxLength": 600}, **_IN.pace_schema(),
                         "sneak": {"enum": __import__("web.v2.sneak", fromlist=["x"]).words() + ["คิดเอง"]},   # 10-18 SNEAK
                         **{k: {"enum": ws() + ["คิดเอง"]} for k, ws in (                                        # 10-25 RESTRAIN
                             ("restraint", lambda: __import__("web.v2.restraint", fromlist=["x"]).words()),
                             ("refusal", lambda: __import__("web.v2.restraint", fromlist=["x"]).style_words()),
                             ("loyal", lambda: __import__("web.v2.restraint", fromlist=["x"]).loyal_words()))},
                         # WANT W3 (10-25) · the sexes they are drawn to · how much they want named people (0-100)
                         "attract": {"enum": list(__import__("web.v2.want", fromlist=["x"]).table()["attract"]["words"]) + ["คิดเอง"]},
                         "desire_to": {"type": "object", "additionalProperties": {"type": "integer", "minimum": 0, "maximum": 100}}}}
EXAMPLE = {"exp": 12, "corrupt": 20, "contra": True, "form": "อกอิ่ม ไวที่ต้นคอ", "drive": "ต้องการบ่อย ชอบคนที่อ่อนโยน",
           "pace": {"ar": "เร็ว", "shame": "ช้า"}, "pent": "สูง", "likes": {"gazed": "ชอบมาก"}, "offs": ["pain"],
           "note": "มีประสบการณ์ เริ่มหลงใหล ใช้สมุนไพรคุมกำเนิด"}
INTIM = ("exp", "shame", "corrupt", "broken", "contra", "sti", "refractory_min")
WORDS = {"form": ("ร่างกายทางเพศ", "sexual body"), "drive": ("นิสัยทางเพศ", "sexual drive"),
         "notes": ("บันทึกเรื่องเพศ", "intimacy notes")}          # CARDSTANDARD C3 · the intim group's free note
CARD = ("sex_worker",)                          # CARDSTANDARD C4 · refractory_min lives in intim.json now


def allowed(reads, db) -> bool:
    """mature on and an adult — the intim.adult wall (the same as the PC room's /เพศ)."""
    meta = (reads or {}).get("meta")
    card = (reads or {}).get("actor:@:identity") or {}
    if db is None and meta is None:                    # validate(EXAMPLE) — no save to ask
        return True
    if not (meta or {}).get("mature"):
        return False
    from web.v2 import intim as IN
    return IN.adult_card(card)                          # one rule: no age = an adult, a number under the wall = not


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    reads = (ctx or {}).get("reads") or {}
    if not who or not allowed(reads, (ctx or {}).get("db")):
        return []
    card = reads.get("actor:@:identity") or {}
    out = []
    good = lambda v, t: isinstance(v, t) and not (t is int and isinstance(v, bool))
    for k in INTIM:
        v = proposal.get(k)
        if good(v, bool if k in ("contra", "sti") else int):
            out.append({"file": f"Actors/{who}/intim.json", "key": k, "value": v, "big": True, "address": addr(ctx, f"ใกล้ชิด › {k} = {v}", f"Intimacy › {k} = {v}")})
    for k, (th, en) in WORDS.items():
        v = proposal.get(k)
        if isinstance(v, str) and v.strip():
            out.append({"file": f"Actors/{who}/intim.json", "key": k, "value": v.strip(), "big": True, "address": addr(ctx, f"ใกล้ชิด › {th}: {v.strip()}", f"Intimacy › {en}: {v.strip()}")})
    for k in CARD:
        v = proposal.get(k)
        if good(v, bool if k == "sex_worker" else int):
            out.append({"file": f"Actors/{who}/identity.json", "key": k, "value": v, "big": True, "address": addr(ctx, f"ใกล้ชิด › {k} = {v}", f"Intimacy › {k} = {v}")})
    if good(proposal.get("cycle_start"), int) and card.get("sex") == "female":
        out.append({"file": f"Actors/{who}/identity.json", "key": "cycle_start", "value": proposal["cycle_start"], "big": True,
                    "address": addr(ctx, f"ใกล้ชิด › รอบเดือนวันที่ {proposal['cycle_start']}", f"Intimacy › cycle day {proposal['cycle_start']}")})
    sw = proposal.get("sneak")                         # 10-18 SNEAK · the chance word ('คิดเอง' = drop it, the machine derives)
    if isinstance(sw, str) and sw in __import__("web.v2.sneak", fromlist=["x"]).words() + ["คิดเอง"]:
        out.append({"file": f"Actors/{who}/intim.json", "key": "sneak", "value": None if sw == "คิดเอง" else sw, "big": True,
                    "address": addr(ctx, f"ใกล้ชิด › โอกาสลักหลับ {sw}", f"Intimacy › sneak-in chance {sw}")})
    from web.v2 import restraint as _RS                # 10-25 RESTRAIN · words only ('คิดเอง' = drop it, the machine derives)
    for k, ws, th, en in (("restraint", _RS.words(), "ความยับยั้งชั่งใจ", "self-restraint"),
                          ("refusal", _RS.style_words(), "แนวเมื่อถูกปฏิเสธ", "when refused"),
                          ("loyal", _RS.loyal_words(), "ความซื่อสัตย์ต่อคู่", "loyalty to the partner")):
        w = proposal.get(k)
        if isinstance(w, str) and w in ws + ["คิดเอง"]:
            out.append({"file": f"Actors/{who}/intim.json", "key": k, "value": None if w == "คิดเอง" else w, "big": True,
                        "address": addr(ctx, f"ใกล้ชิด › {th} {w}", f"Intimacy › {en} {w}")})
    from web.v2 import want as _WT                     # WANT W3 · drawn to (a word · 'คิดเอง' = drop it, the table guesses)
    aw = proposal.get("attract")
    if isinstance(aw, str) and aw in list(_WT.table()["attract"]["words"]) + ["คิดเอง"]:
        out.append({"file": f"Actors/{who}/intim.json", "key": "attract", "value": None if aw == "คิดเอง" else aw, "big": True,
                    "address": addr(ctx, f"ใกล้ชิด › สนใจเพศ {aw}", f"Intimacy › drawn to {aw}")})
    from pathlib import Path as _P
    db = (ctx or {}).get("db")
    known = ({q.name for q in (_P(db) / "Actors").iterdir() if q.is_dir()} if db and (_P(db) / "Actors").is_dir() else set()) | {"pc"}
    for x, n in (proposal.get("desire_to") or {}).items():   # how much they want that person — the pair file (intim/<x>.json)
        if x in known and x != who and good(n, int) and 0 <= n <= 100:
            out.append({"file": f"Actors/{who}/intim/{x}.json", "key": "desire", "value": n, "big": True,
                        "address": addr(ctx, f"ใกล้ชิด › ปรารถนาต่อ {x} = {n}", f"Intimacy › desire toward {x} = {n}")})
    out += _IN.pace_writes(proposal, f"Actors/{who}/intim.json", lambda th, en: addr(ctx, f"ใกล้ชิด › {th}", f"Intimacy › {en}"),
                           db=(ctx or {}).get("db"), has_pent=reads.get("actor:@:intim"))
    return out
