"""VOICEPLAY V5 (12-22) · the card's "voice" section — how a person TALKS, taught by example (what roleplay platforms call
mes_example: the thing that makes a small model stay in character).

    Actors/<id>/speech.json  "voice": {
        "examples": [{"when": "normal|stranger|close|pressure|intimate", "line": "<Thai dialogue, may hold a short *action*>"}]  3-5 · ≤160 chars
        "tics": [...] ≤3 · "signature": [...] ≤2 · "never": [...] ≤4
        "length": "short|medium|long" · "stance": "<one short sentence: the default attitude toward others>"}

It lives inside speech.json so a clone, a .ppcard and an import carry it with the rest of the card. A card without it plays
exactly as before: every function here returns ""/{} and nothing else changes.

    load(save, aid)                         → the validated, trimmed section or {}
    narr_block(save, aids, mature, adult)   → [VOICE CARDS] for the Narrator's per-scene layer (B)
    pc_block(save, aid, mature, adult)      → the PC's own card, for a /เล่นต่อ turn only (the Narrator writes the PC then)
    auditor_words(save, aid)                → "เสียง: <stance> · ติดปาก <tic>" — one short bit for the Auditor's card

`adult(aid) -> bool` is the caller's own wall (the same adult checks the card's drive uses); the `intimate` example rides
only when the campaign is mature AND adult(aid) — otherwise it is dropped, never sent."""
from pathlib import Path

from .scene import read

WHENS = ("normal", "stranger", "close", "pressure", "intimate")
LENGTHS = {"short": "สั้น", "medium": "ปานกลาง", "long": "ยาว"}
MAX_EX, MAX_LINE = 5, 160
MAX_TICS, MAX_SIG, MAX_NEVER = 3, 2, 4
MAX_WORD, MAX_STANCE = 60, 140

HEADER = ("[VOICE CARDS] How each person below TALKS — match their wording, length and attitude in every spoken line; the examples "
          "show the shape, never reuse them verbatim; a person with no line here talks per the rest of their card.")
PC_HEADER = ("[VOICE CARD — PC] This turn you write {pc}'s lines: they must sound like this — wording, length and attitude; "
             "the examples show the shape, never reuse them verbatim.")


def _s(x, cap) -> str:
    return " ".join(str(x or "").split())[:cap].strip()


def _list(x, n, cap) -> list:
    if not isinstance(x, list):
        return []
    out = []
    for v in x:
        t = _s(v, cap)
        if t and t not in out:
            out.append(t)
    return out[:n]


def clean(v) -> dict:
    """The section as the engine reads it: unknown keys gone, over-long text cut, bad `when` / `length` dropped, empties removed."""
    if not isinstance(v, dict):
        return {}
    ex = []
    for e in v.get("examples") or []:
        if isinstance(e, dict) and str(e.get("when") or "").strip() in WHENS and _s(e.get("line"), MAX_LINE):
            ex.append({"when": str(e["when"]).strip(), "line": _s(e["line"], MAX_LINE)})
    out = {"examples": ex[:MAX_EX], "tics": _list(v.get("tics"), MAX_TICS, MAX_WORD),
           "signature": _list(v.get("signature"), MAX_SIG, MAX_LINE), "never": _list(v.get("never"), MAX_NEVER, MAX_WORD),
           "length": str(v.get("length") or "").strip() if str(v.get("length") or "").strip() in LENGTHS else "",
           "stance": _s(v.get("stance"), MAX_STANCE)}
    return {k: x for k, x in out.items() if x}


def load_db(db, aid) -> dict:
    """Same as load(), from a save folder (the Wingman reads files, it has no Save object)."""
    try:
        sp = read(Path(db) / "Actors" / str(aid) / "speech.json", None)
    except Exception:
        return {}
    return clean(sp.get("voice")) if isinstance(sp, dict) else {}


def load(save, aid) -> dict:
    """The person's voice section ({} when the card has none) — read straight from Actors/<id>/speech.json."""
    return load_db(save.db, aid)


def _line(save, aid, v, mature, adult) -> str:
    """One person: `<name>: พูด<length> · ท่าที: … · ติดปาก: … · ประจำตัว: … · ไม่พูด: … · ตัวอย่าง: (<when>) "<line>" | …`."""
    ok_intim = bool(mature) and bool(adult(aid))
    ex = [e for e in v.get("examples") or [] if e["when"] != "intimate" or ok_intim]
    bits = [f"พูด{LENGTHS[v['length']]}" if v.get("length") else "",
            f"ท่าที: {v['stance']}" if v.get("stance") else "",
            "ติดปาก: " + " / ".join(v["tics"]) if v.get("tics") else "",
            "ประจำตัว: " + " / ".join(v["signature"]) if v.get("signature") else "",
            "ไม่พูด: " + " / ".join(v["never"]) if v.get("never") else "",
            "ตัวอย่าง: " + " | ".join(f'({e["when"]}) "{e["line"].replace(chr(34), chr(39))}"' for e in ex) if ex else ""]
    bits = [b for b in bits if b]
    return f"{save.name(aid)}: " + " · ".join(bits) if bits else ""


def narr_block(save, aids, mature: bool, adult) -> str:
    """[VOICE CARDS] for everyone in `aids` that has a voice section (the PC is never here — see pc_block). '' when nobody does."""
    rows = []
    for a in dict.fromkeys(aids or []):
        if a == "pc" or a not in save.actors:
            continue
        v = load(save, a)
        ln = _line(save, a, v, mature, adult) if v else ""
        if ln:
            rows.append(ln)
    return HEADER + "\n" + "\n".join(rows) if rows else ""


def pc_block(save, aid: str, mature: bool, adult) -> str:
    """The PC's own voice card — sent ONLY on a /เล่นต่อ turn, where the Narrator writes the PC's lines. '' when none."""
    v = load(save, aid)
    ln = _line(save, aid, v, mature, adult) if v else ""
    return PC_HEADER.replace("{pc}", save.name(aid)) + "\n" + ln if ln else ""


def now_line(save, aids, said: str = "") -> str:
    """12-22 live fix · [VOICE NOW] at the END of the turn (post-history, the platforms' trick): the [VOICE CARDS] block sits in B,
    before the whole history, and on a long scene the history's old way of talking won (6 live turns, the tic 0 times). One short
    reminder per person here who has a voice section: length · tic · signature · never — no examples. '' when nobody has one."""
    rows = []
    for a in dict.fromkeys(aids or []):
        if a == "pc" or a not in save.actors:
            continue
        v = load(save, a)
        if not v:
            continue
        used = [t for t in v.get("tics") or [] if t in said]          # SIAMFIX · "ว่ากันตามจริง" on every page for twenty turns
        rest = [t for t in v.get("tics") or [] if t not in used]
        bits = [f"พูด{LENGTHS[v['length']]}" if v.get("length") else "",
                "ติดปาก " + " / ".join(rest) if rest and not used else "",
                "เทิร์นนี้งดคำ " + " / ".join(used) if used else "",
                "ประจำตัว " + " / ".join(v["signature"][:1]) if v.get("signature") else "",
                "ไม่พูด " + " / ".join(v["never"]) if v.get("never") else ""]
        bits = [b for b in bits if b]
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    return ("[VOICE NOW] each speaker below keeps the voice of their card in this turn's lines (a tic now and then, never a word "
            "they never say): " + " | ".join(rows)) if rows else ""


def auditor_words(save, aid) -> str:
    """`เสียง: <stance> · ติดปาก <first tic>` (no examples) · '' when the card has no voice section."""
    v = load(save, aid)
    bits = [v.get("stance") or "", f"ติดปาก {v['tics'][0]}" if v.get("tics") else ""]
    if not any(bits) and v.get("length"):
        bits = [f"พูด{LENGTHS[v['length']]}"]
    bits = [b for b in bits if b]
    return "เสียง: " + " · ".join(bits) if bits else ""
