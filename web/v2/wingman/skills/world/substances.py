"""v2 · Wingman skill world/substances (SUBSTANCE B6 · 11-12) — the drugs this world really has:
World/substances/<id>.json {id, name, kind, onset_min, lasts_min, dose_max, effects[], sign, addict, withdraw, overdose}

Decide first, from the draft and the world's era/tech: what the people here can actually make or buy (a real-world town:
medicine, alcohol, sleeping pills, contraceptives · a fantasy world: herbs, potions, incense · a sci-fi world: its own
chemistry). Never invent a substance the world could not have. Effects are the machine's own values (same rows a mark or
an unlock uses: kind speed|floor|cap + v from the registry) — a drug that moves nothing is dropped.
"""
import json
import re

ID = "substances"
ROOM = "world"
NAME = {"th": "สาร/ยา", "en": "substances"}
GROUP = {"th": "สังคม", "en": "Society"}
DESC = {"th": "ยาของโลก · ฤทธิ์ · เสพติด · ขาดยา · เกินขนาด", "en": "the world's drugs · effects · addiction · withdrawal · overdose"}
READS = ["meta", "draft:world", "vars"]
PROMPT = "world/substances.txt"
GATE = "yellow"

_S = lambda n: {"type": "string", "maxLength": n}


def _kinds() -> list:
    from web.v2 import subs as SB
    return list(SB.kinds())


KINDS = _kinds()
_SFX = lambda: {"type": "object", "additionalProperties": False, "required": ["kind", "v"],
                "properties": {"kind": {"type": "string", "enum": ["speed", "floor", "cap"]},
                               "v": _S(40), "x": {"type": ["number", "null"], "minimum": 0.1, "maximum": 10},
                               "n": {"type": ["integer", "null"], "minimum": 0, "maximum": 100},
                               "dir": {"type": ["string", "null"], "enum": ["up", "down", "both", None]}}}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["substances", "note"],
    "properties": {
        "substances": {"type": "array", "maxItems": 10, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "name", "kind", "onset_min", "lasts_min", "sign"],
            "properties": {"id": _S(40), "name": _S(60), "kind": {"type": "string", "enum": KINDS},
                           "onset_min": {"type": "integer", "minimum": 0, "maximum": 1440},
                           "lasts_min": {"type": "integer", "minimum": 1, "maximum": 10080},
                           "dose_max": {"type": ["integer", "null"], "minimum": 1, "maximum": 10},
                           "effects": {"type": "array", "maxItems": 6, "items": _SFX()},
                           "sign": _S(200),
                           "addict_rate": {"type": ["integer", "null"], "minimum": 0, "maximum": 100},
                           "withdraw_after_min": {"type": ["integer", "null"], "minimum": 0, "maximum": 50000},
                           "withdraw_sign": _S(200),
                           "withdraw_effects": {"type": "array", "maxItems": 6, "items": _SFX()},
                           "overdose_window_min": {"type": ["integer", "null"], "minimum": 1, "maximum": 5000},
                           "overdose_sign": _S(200),
                           "overdose_effects": {"type": "array", "maxItems": 6, "items": _SFX()}}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["substances"]}, "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"substances": [
    {"id": "sleep_draught", "name": "ยานอนหลับ", "kind": "sedative", "onset_min": 15, "lasts_min": 240, "dose_max": 1,
     "effects": [{"kind": "speed", "v": "meter.need.sleep", "x": 3}], "sign": "หนังตาหนัก ร่างกายอ่อน"},
    {"id": "warm_wine", "name": "ไวน์อุ่น", "kind": "aphrodisiac", "onset_min": 10, "lasts_min": 60, "dose_max": 2,
     "effects": [{"kind": "floor", "v": "intim.ar", "n": 40}], "sign": "แก้มร้อน หัวใจเต้นเร็ว",
     "addict_rate": 10, "withdraw_after_min": 1440, "withdraw_sign": "กระสับกระส่าย"}],
    "note": "ตั้งยานอนหลับกับไวน์อุ่นที่โลกนี้มีจริง", "conflicts": []}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def card_of(w: dict):
    from web.v2 import subs as SB
    sid, name = slug(w.get("id")), str(w.get("name") or "").strip()
    if not sid or not name:
        return None
    card = {"id": sid, "name": name, "kind": w.get("kind"), "onset_min": int(w.get("onset_min") or 0),
            "lasts_min": int(w.get("lasts_min") or 0), "sign": str(w.get("sign") or "")[:200],
            "effects": [x for x in (w.get("effects") or []) if isinstance(x, dict)]}
    if w.get("dose_max") is not None:
        card["dose_max"] = int(w["dose_max"])
    if w.get("addict_rate"):
        card["addict"] = {"rate": int(w["addict_rate"])}
    wd = {}
    if w.get("withdraw_after_min") is not None:
        wd["after_min"] = int(w["withdraw_after_min"])
    if w.get("withdraw_sign"):
        wd["sign"] = str(w["withdraw_sign"])[:200]
    if w.get("withdraw_effects"):
        wd["effects"] = [x for x in w["withdraw_effects"] if isinstance(x, dict)]
    if wd:
        card["withdraw"] = wd
    od = {}
    if w.get("overdose_window_min") is not None:
        od["window_min"] = int(w["overdose_window_min"])
    if w.get("overdose_sign"):
        od["sign"] = str(w["overdose_sign"])[:200]
    if w.get("overdose_effects"):
        od["effects"] = [x for x in w["overdose_effects"] if isinstance(x, dict)]
    if od:
        card["overdose"] = od
    errs = SB.def_errors(card, mature=True)
    return (card, errs) if not errs else None


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    for w in proposal.get("substances") or []:
        got = card_of(w) if isinstance(w, dict) else None
        if not got:
            continue
        card, _ = got
        fp = f"World/substances/{card['id']}.json"
        for k, v in card.items():
            out.append({"file": fp, "key": k, "value": v, "big": False,
                        "address": {"th": f"สาร › {card['name']} › {k}", "en": f"Substances › {card['id']} › {k}"}})
    return out
