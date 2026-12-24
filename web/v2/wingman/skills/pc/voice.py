"""v2 W12 (10-10) · Wingman skill pc/voice (/น้ำเสียง) — the register of a voice (v1 voxtimbre 2026-08-15, brought back):
Actors/pc/speech.json timbre = resonant | bright | reedy (+ melodic). Read ONLY by the mature voice cue
(prompt/build.intimate_narr → PC_VOX[...|timbre]): it says WHOSE voice a sound is, never how loud.
A small skill of its own — not inside /ภูมิหลัง — so a long `about` (W3) can never take the voice down with it.
v1's lesson (memory pulsarprime_voxtimbre): a field with no writer the author can reach is a feature that does not exist —
this skill IS that writer, in both rooms.
VOICEPLAY V5 (12-22) · the SAME skill now also writes the card's voice SECTION (speech.json "voice": example lines · tics · signature
lines · words never said · length · stance — web/v2/voicecard.py): the Narrator is sent it as [VOICE CARDS]. Only what the brief
(or the card, when it is asked to fill a voice) supports is written; a field it says nothing about stays; `intimate` lines are
never written for a world that is not mature or a person who is not an adult.
"""
ID = "voice"
ROOM = "pc"
NAME = {"th": "น้ำเสียง", "en": "voice"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "เสียงทุ้ม · ใส/แหลม · เล็กแหลม(หวีด) · ไพเราะ (ฉากผู้ใหญ่) + หมวดเสียง: ตัวอย่างบทพูด · คำติดปาก · คำที่ไม่พูด · ท่าที",
        "en": "deep · bright · reedy · melodic (mature scenes) + the voice section: sample lines · tics · words never said · stance"}
READS = ["meta", "draft:pc", "actor:pc:identity", "actor:pc:speech", "actor:pc:persona"]
PROMPT = "pc/voice.txt"
GATE = "white"
TIMBRES = ["resonant", "bright", "reedy"]          # = prompt/build.VOX_TIMBRE (v1 VOX_TIMBRE_ORDER)
SP_FILE = "Actors/pc/speech.json"
_VC = __import__("web.v2.voicecard", fromlist=["x"])
_STR = lambda n: {"type": "string", "maxLength": n}
VOICE_SCHEMA = {"type": ["object", "null"], "additionalProperties": False,
                "properties": {"examples": {"type": "array", "maxItems": _VC.MAX_EX,
                                            "items": {"type": "object", "additionalProperties": False, "required": ["when", "line"],
                                                      "properties": {"when": {"enum": list(_VC.WHENS)}, "line": _STR(_VC.MAX_LINE)}}},
                               "tics": {"type": "array", "maxItems": _VC.MAX_TICS, "items": _STR(_VC.MAX_WORD)},
                               "signature": {"type": "array", "maxItems": _VC.MAX_SIG, "items": _STR(_VC.MAX_LINE)},
                               "never": {"type": "array", "maxItems": _VC.MAX_NEVER, "items": _STR(_VC.MAX_WORD)},
                               "length": {"type": ["string", "null"], "enum": list(_VC.LENGTHS) + [None]},
                               "stance": _STR(_VC.MAX_STANCE),
                               "merge": {"type": "boolean"}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"timbre": {"type": ["string", "null"], "enum": TIMBRES + [None]},
                         "melodic": {"type": ["boolean", "null"]},
                         "voice": VOICE_SCHEMA,
                         "note": {"type": "string", "maxLength": 400}}}
EXAMPLE = {"timbre": "bright", "melodic": True,
           "voice": {"examples": [{"when": "normal", "line": "อ้าว มาแล้วเหรอ *เงยหน้าจากแผนที่* นั่งก่อนสิ ชาเพิ่งต้ม"},
                                  {"when": "pressure", "line": "พอเถอะ ฉันไม่อยากพูดเรื่องนี้อีก"}],
                     "tics": ["เอาน่า"], "never": ["ขอโทษ"], "length": "short", "stance": "ใจเย็น พูดตรง ไม่ประจบใคร"},
           "note": "เสียงใส แหลม ร้องเพลงเพราะ พูดสั้นตรง ๆ"}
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
    vp = proposal.get("voice")
    if isinstance(vp, dict):
        w = _voice_write(vp, ctx)
        if w:
            out.append(w)
    return out


def _intimate_ok(ctx) -> bool:
    """`intimate` lines only in a mature world for an adult — the intim wall (no age = an adult · a number under 18 = not)."""
    reads = (ctx or {}).get("reads") or {}
    meta, db = reads.get("meta"), (ctx or {}).get("db")
    if not (meta or {}).get("mature"):
        return False
    from web.v2 import intim as IN
    return IN.adult_card(reads.get("actor:pc:identity") or {}, None, db)


LIM = {"tics": _VC.MAX_TICS, "signature": _VC.MAX_SIG, "never": _VC.MAX_NEVER}


def _voice_write(vp: dict, ctx: dict):
    """The proposed `voice` object → ONE write of the whole section: what the brief said over what the card has (nothing it said
    nothing about is lost). Lists replace the card's list; `merge` (the wizard's one-answer-per-field form) adds to it instead."""
    reads = (ctx or {}).get("reads") or {}
    old = _VC.clean((reads.get("actor:pc:speech") or {}).get("voice"))
    new = _VC.clean({k: v for k, v in vp.items() if k != "merge"})
    if not _intimate_ok(ctx):                          # never INVENT an intimate line for a non-mature world / a non-adult
        new["examples"] = [e for e in new.get("examples") or [] if e["when"] != "intimate"]
        new = {k: v for k, v in new.items() if v}
    if not new:
        return None
    merge = bool(vp.get("merge"))
    cur = dict(old)
    for k in ("stance", "length"):
        if new.get(k):
            cur[k] = new[k]
    for k in ("tics", "signature", "never"):
        if new.get(k):
            cur[k] = list(dict.fromkeys(list(old.get(k) or []) + new[k]))[-LIM[k]:] if merge else new[k]
    if new.get("examples"):
        if merge:
            whens = {e["when"] for e in new["examples"]}
            cur["examples"] = [e for e in old.get("examples") or [] if e["when"] not in whens] + new["examples"]
        else:
            cur["examples"] = new["examples"]
    cur = _VC.clean(cur)
    if not cur or cur == old:
        return None
    bits = [f"{len(cur['examples'])} บทพูด" if cur.get("examples") else "", cur.get("stance") or "", "ติดปาก " + "/".join(cur["tics"]) if cur.get("tics") else ""]
    return {"file": SP_FILE, "key": "voice", "value": cur, "big": any(e["when"] == "intimate" for e in cur.get("examples") or []),
            "address": {"th": "ตัวละครของคุณ › น้ำเสียง › หมวดเสียง: " + " · ".join(b for b in bits if b)[:80],
                        "en": "Your character › Voice › voice section"}}
