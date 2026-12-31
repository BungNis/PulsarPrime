"""v2 phase 5 · 5B — how each person talks (docs/plans/v2 เฟส 5 5B · แผน NPC มาตรฐาน 15).

    data/npc/speech.json          the machine's shared rules: who is called พี่/น้อง · which emotions trigger a mode ·
                                  the marker lists the after-writing check counts
    Actors/<id>/speech.json       one person:
        {"lang_gender": "m|f|n|mix", "identity": "<short>", "narr": "เขา|เธอ|<nickname>", "register": "สุภาพ|กันเอง|หยาบ|โบราณ",
         "base": {"self": "ผม", "end": "ครับ", "freq": "often|sometimes|never"},
         "alt":  {...same...},  "alt_share": 0.4,  "on_shock": "base|alt", "on_trust": "base|alt",
         "call": {"<other id>": "<word>", "older": "...", "younger": "...", "peer": "..."}}

Body sex never decides speech (15.1 · เจ้านาย: "เครื่องมักจะเข้าใจว่าพูดครับ"): a field that is empty stays empty
— the Narrator is not handed a guess. Each turn, ④ picks the mode for every speaker from who they talk to, how they
feel and a seeded share (a mixed speaker's 40% is a die from seed · turn · speaker — the same on a replay).
"""
import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

from .scene import read, PC

DATA = Path(__file__).resolve().parent / "data" / "npc"
_CACHE = {}


def table() -> dict:
    if "t" not in _CACHE:
        _CACHE["t"] = json.loads((DATA / "speech.json").read_text(encoding="utf-8"))
    return _CACHE["t"]


def load(save, aid) -> dict:
    """The person's profile. An old card with only `self`/`ending` text becomes a one-mode profile (nothing guessed)."""
    sp = read(Path(save.db) / "Actors" / aid / "speech.json", None)
    if sp:
        return dict(sp)
    c = save.actors.get(aid) or {}
    if c.get("self") or c.get("ending"):
        end = c.get("ending") or ""
        never = "ไม่มีคำลงท้าย" in end or end.strip().startswith("(")
        return {"base": {"self": c.get("self") or "", "end": "" if never else end, "freq": "never" if never else "often"}}
    return {}


def _age(card):
    try:
        return int((card or {}).get("age"))
    except (TypeError, ValueError):
        return None


CALL_GROUPS = ("older", "younger", "peer")


def person_key(db, key: str):
    """10-14 CALL · a `call` key → the person's id: an id as it is, else a card's full name or first name ("โกด้า" →
    pc), case-blind · None = nobody (the Wingman wrote "goda" for the PC, whose id is pc — the word never reached play)."""
    k = str(key or "").strip()
    if not k or k in CALL_GROUPS:
        return k or None
    d = Path(db) / "Actors"
    names = {}
    for a in sorted(d.iterdir()) if d.is_dir() else []:
        idc = read(a / "identity.json", None) or {}
        aid = idc.get("id") or a.name
        if aid == k:
            return aid
        nm = str(idc.get("name") or "").strip()
        for n in {nm, nm.split(" ")[0] if nm else ""} - {""}:
            names.setdefault(n.lower(), aid)
    return names.get(k.lower())


def play_call(db, speaker) -> dict:
    """UNLK 9 · Actors/<id>/speech_play.json {call: {to: word}, alt: {to: word}} — the play layer (snapshot · reset)."""
    try:
        d = read(Path(db) / "Actors" / speaker / "speech_play.json", None) or {}
    except Exception:
        d = {}
    return {"call": dict(d.get("call") or {}), "alt": dict(d.get("alt") or {})}


def _kin(db, speaker) -> bool:
    """Family and friends keep their own way of talking."""
    from . import rel as REL
    return str((REL.load(db, speaker, PC) or {}).get("label") or "") in ("ครอบครัว", "คู่ครอง", "คนรัก", "เพื่อน", "เพื่อนสนิท")


def call_word(save, speaker: str, listener: str, sp: dict = None) -> str:
    """What the speaker calls the listener: their own card first (per person, then by age group), else the shared rule
    from the age gap (พี่ · น้อง · คุณ) — relationship words arrive with 5C."""
    play = play_call(save.db, speaker)                 # UNLK 9 · what play agreed on (the `call` label · an unlock) wins
    if play.get("call", {}).get(listener):
        return play["call"][listener]
    sp = sp if sp is not None else load(save, speaker)
    call = sp.get("call") or {}
    if listener in call:
        return call[listener]
    for k, w in call.items():                          # 10-14 CALL · a card keyed by name (older saves) still counts
        if k not in CALL_GROUPS and w and person_key(save.db, k) == listener:
            return w
    if listener == PC:                                 # SIAMFIX 12-29 · a prince is not "แก" to a stable hand: rank's own word, below any word
        said = str((save.actors.get(PC) or {}).get("called") or "").strip()      # an author or play gave this very speaker
        if said and not _kin(save.db, speaker):
            return said
    t = table()["call_by_age"]
    a, b = _age(save.actors.get(speaker)), _age(save.actors.get(listener))
    if a is None or b is None:
        return call.get("peer", "")
    if a < 13 <= b and b - a >= t["older_min"]:
        sex = {"male": "m", "female": "f"}.get((save.actors.get(listener) or {}).get("sex"), "m")
        return call.get("older") or t["child_to_adult"][sex]
    if b - a >= t["older_min"]:
        return call.get("older") or t["older"]
    if a - b >= t["younger_min"]:
        return call.get("younger") or t["younger"]
    return call.get("peer") or t["peer"]


def _trig(emo) -> set:
    labels = {str(e).split(":", 1)[0].strip().lower() for e in (emo or [])}
    return {k for k, words in table()["emo_triggers"].items() if labels & {w.lower() for w in words}}


def _die(seed, turn, speaker) -> Fraction:
    h = hashlib.sha256(f"{seed}|speech|{turn}|{speaker}".encode("utf-8")).digest()
    return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)


def style(save, speaker: str, listener: str, emo, seed: str, turn: int) -> dict:
    """This turn's way of talking: {"mode", "self", "end", "freq", "call", "why"} — or {} when the card says nothing."""
    sp = load(save, speaker)
    if not sp.get("base"):
        return {}
    trig = _trig(emo)
    mode, why = "base", "ปกติ"
    if sp.get("alt"):
        if "shock" in trig or "anger" in trig:
            mode, why = sp.get("on_shock", "base"), "ตกใจ/โกรธ"
        elif "trusted" in trig:
            mode, why = sp.get("on_trust", "alt"), "ผ่อนคลาย"
        elif _die(seed, turn, speaker) < Fraction(str(sp.get("alt_share", 0))):
            mode, why = "alt", "แบบผสม"
    m = sp[mode]
    return {"mode": mode, "self": m.get("self", ""), "end": m.get("end", ""), "freq": m.get("freq", "often"),
            "call": call_word(save, speaker, listener, sp), "why": why}


def style_words(save, speaker: str, listener: str, st: dict) -> str:
    """'แทนตัว "ผม" · ลงท้าย "ครับ" (แทบทุกประโยค) · เรียกเอเรนว่า "พี่"' — the line the Narrator gets per speaker."""
    if not st:
        return ""
    bits = []
    if st.get("self"):
        bits.append(f'แทนตัว "{st["self"]}"')
    if st.get("end"):
        bits.append(f'ลงท้าย "{st["end"]}" ({table()["freq_th"].get(st.get("freq"), "")})')
    elif st.get("freq") == "never":
        bits.append("ไม่ลงท้าย")
    if st.get("call"):
        bits.append(f'เรียก{save.name(listener) if listener != PC else save.name(PC)}ว่า "{st["call"]}"')
        alt = play_call(save.db, speaker)["alt"].get(listener)
        if alt and alt != st["call"]:                    # UNLK 9 · "ยอมบางที" — the asked-for word when the mood allows
            bits.append(f'บางครั้ง (อารมณ์ดี/ใจอ่อน) เรียกว่า "{alt}"')
    sp = load(save, speaker)
    if st.get("why") in ("ตกใจ/โกรธ", "ผ่อนคลาย", "แบบผสม") and st.get("mode") == "base" and sp.get("alt"):
        bits.append(f"({st['why']}: หลุดเป็นแบบเดิม)")
    # the endings the BODY would tempt the Narrator into, when the card has none of them (5B A/B: ลิซ startled → 'ค่ะ')
    sex = {"female": "female", "male": "male"}.get((save.actors.get(speaker) or {}).get("sex"))
    on_card = {m.get("end") for m in (sp.get("base") or {}, sp.get("alt") or {}) if m.get("end")}
    tempt = [e for e in (table().get("body_guess") or {}).get(sex or "", []) if e not in on_card]
    if tempt and (sp.get("base") or {}).get("end") is not None:
        bits.append("ห้ามใช้ " + "/".join(tempt))
    return " · ".join(bits)


# ── the count after writing (who said each line is read by the Tagger — net.speakers_prompt) ─────────────
# Rules for attribution were tried and dropped: 67% on 27 held-out lines (tests/v2/fixtures/speech_attrib.json); the
# Tagger read 59/59 (tools/v2_speaker_probe.py). What stays in code is the part code does exactly: the count.
QUOTE = re.compile(r'[“"]([^”"]{1,400})[”"]')


def markers(text: str) -> dict:
    """{"self": [..], "end": [..]} — every self-pronoun / ending particle in this spoken line, by the rule lists."""
    t = table()["markers"]
    out = {"self": [], "end": []}
    for kind in ("self", "end"):
        for w, ex in t[kind].items():
            for m in re.finditer(re.escape(w), text):
                after, before = text[m.end():m.end() + 8], text[max(0, m.start() - 6):m.start()]
                if any(after.startswith(x) for x in ex.get("after") or []):
                    continue
                if any(before.endswith(x) for x in ex.get("before") or []):
                    continue
                out[kind].append(w)
    return out


def cast_line(save, aid: str) -> str:
    """How a person shows up in the prose, for the model that attributes lines: the name the story uses (or how a
    stranger is called), the real name, role, sex, age, signature looks."""
    from . import reveal as RV
    from . import looks as LK
    c = save.actors.get(aid) or {}
    if aid == PC:
        return f"{save.name(PC)} (the player character, {c.get('sex', '')}, {c.get('age', '')})"
    nm = RV.pc_name(save, aid)
    bits = [nm or RV.alias(save, aid)]
    if nm is None or nm != save.name(aid):
        bits.append(f"real name {save.name(aid)}")
    bits += [c.get("role") or "", c.get("sex") or "", f"age {c['age']}" if c.get("age") else ""]
    bits += (LK.view(save.db, aid).get("signature") or [])[:2]
    return ", ".join(b for b in bits if b)


def quotes_of(prose: str) -> list:
    """Every quoted line, in order — what the Tagger is asked to attribute."""
    return [m.group(1) for para in re.split(r"\n", prose or "") for m in QUOTE.finditer(para)]


def check_lines(save, quotes: list, who: list, speakers: list) -> dict:
    """5B ⑥/⑦ · the count, by code: each attributed line of a planned speaker against their card (both modes allowed
    for a mixed speaker). → {"lines": n attributed to planned speakers, "miss": [{who, line, got, want}]}"""
    miss, n = [], 0
    for line, w in zip(quotes, who):
        if w not in speakers:
            continue
        n += 1
        sp = load(save, w)
        allowed_self = {m.get("self") for m in (sp.get("base") or {}, sp.get("alt") or {}) if m.get("self")}
        allowed_end = {m.get("end") for m in (sp.get("base") or {}, sp.get("alt") or {}) if m.get("end")}
        if "ค่ะ" in allowed_end:
            allowed_end.add("คะ")                     # ค่ะ / คะ are one ending (statement / question)
        if "จ้ะ" in allowed_end:
            allowed_end.add("จ๊ะ")
        mk = markers(line)
        bad = [x for x in mk["self"] if allowed_self and x not in allowed_self] + [x for x in mk["end"] if x not in allowed_end]
        if bad:
            miss.append({"who": w, "line": line[:120], "got": bad, "want": sorted(allowed_self | allowed_end)})
    return {"lines": n, "miss": miss}
