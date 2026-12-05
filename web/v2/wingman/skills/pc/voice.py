"""v2 W12 (10-10) · Wingman skill pc/voice (/น้ำเสียง) — the register of a voice (v1 voxtimbre 2026-08-15, brought back):
Actors/pc/speech.json timbre = resonant | bright | reedy (+ melodic). Read ONLY by the mature voice cue
(prompt/build.intimate_narr → PC_VOX[...|timbre]): it says WHOSE voice a sound is, never how loud.
A small skill of its own — not inside /ภูมิหลัง — so a long `about` (W3) can never take the voice down with it.
v1's lesson (memory pulsarprime_voxtimbre): a field with no writer the author can reach is a feature that does not exist —
this skill IS that writer, in both rooms."""
ID = "voice"
ROOM = "pc"
NAME = {"th": "น้ำเสียง", "en": "voice"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "เสียงทุ้ม · ใส/แหลม · เล็กแหลม(หวีด) · ไพเราะ — ใช้ตอนฉากผู้ใหญ่",
        "en": "deep · bright · reedy · melodic — used in mature scenes"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:speech"]
PROMPT = "pc/voice.txt"
GATE = "white"
TIMBRES = ["resonant", "bright", "reedy"]          # = prompt/build.VOX_TIMBRE (v1 VOX_TIMBRE_ORDER)
SP_FILE = "Actors/pc/speech.json"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"timbre": {"type": ["string", "null"], "enum": TIMBRES + [None]},
                         "melodic": {"type": ["boolean", "null"]},
                         "note": {"type": "string", "maxLength": 400}}}
EXAMPLE = {"timbre": "bright", "melodic": True, "note": "เสียงใส แหลม ร้องเพลงเพราะ"}
_TH = {"resonant": "ทุ้ม", "bright": "ใส/แหลม", "reedy": "เล็กแหลม"}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    t = proposal.get("timbre")
    if t in TIMBRES:
        out.append({"file": SP_FILE, "key": "timbre", "value": t, "big": False,
                    "address": {"th": f"ตัวละครของคุณ › น้ำเสียง › {_TH[t]}", "en": f"Your character › Voice › {t}"}})
    if isinstance(proposal.get("melodic"), bool):
        out.append({"file": SP_FILE, "key": "melodic", "value": proposal["melodic"], "big": False,
                    "address": {"th": "ตัวละครของคุณ › น้ำเสียง › ไพเราะ", "en": "Your character › Voice › melodic"}})
    return out
