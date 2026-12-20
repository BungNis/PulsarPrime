"""VOICEFIX ANATOMY-DESC (2026-11-10) · the part in use, in words.

วัฒน์: `บ้านเหง่าๆ` T20–T38 — 15/19 turns that act on the lower body never named it; every one named the hips,
thighs or belly instead. The words were not forbidden (`mature.txt` says no euphemism) — they were never OFFERED:
`detail.json`'s `sex` area held only contact/wet/skin phrases, and the depth words lived in a size directive the
per-turn budget could drop.

    data/npc/anatomy.json   parts in three registers (clinical · direct · crude) and the act → part map

Register: direct is the default ("ตรงแต่ไม่หยาบ"). Crude ("หี", "ควย") is allowed only at dirt level 4 with the
doujin/overdone style — the author's own ceiling, never forced. The narrator chooses a synonym from the offered words
and names the part at least once on a turn that acts on it; it does not have to name it in every paragraph.
"""
import json
from pathlib import Path

_T = None


def table() -> dict:
    global _T
    if _T is None:
        try:
            _T = json.loads((Path(__file__).resolve().parent / "data" / "npc" / "anatomy.json").read_text(encoding="utf-8"))
        except Exception:
            _T = {"parts": {}, "acts": {}}
    return _T


def part_of(act: str, receiver_sex: str = "") -> str:
    """The body part the act is done TO (the taker's), not the giver's mouth/hand."""
    a = str(act or "")
    male = str(receiver_sex or "") == "male"
    if a in ("anal", "rim", "buttjob"):
        return "anus"
    if a in ("breast", "paizuri", "armpit"):
        return "breast"
    if a in ("kiss", "kiss_deep"):
        return "mouth"
    if a == "sex":
        return "anus" if male else "vagina"
    if a in ("oral", "hand", "finger", "grind", "thigh", "toy", "sixty_nine"):
        return "penis" if male and a in ("oral", "hand", "finger", "grind", "thigh", "toy") else "vagina"
    return str((table().get("acts") or {}).get(a) or "")


def words(save, act: str, receiver: str, turn: int = 0) -> str:
    """2-3 words for the part, in the register this body's dirt level + style allow. '' = no part for this act."""
    from . import vox as VX
    sex = str(((getattr(save, "actors", None) or {}).get(receiver) or {}).get("sex") or "")
    part = part_of(act, sex)
    if not part:
        return ""
    row = (table().get("parts") or {}).get(part) or {}
    try:
        lvl = VX.level_of(save, receiver)
        style = VX.style_of(save, receiver)
    except Exception:
        lvl, style = 2, "normal"
    crude = row.get("crude") or []
    if lvl >= 4 and style in ("doujin", "overdone") and crude:
        picks = list(crude) + list(row.get("direct") or [])[:2]
    else:
        # CLARITY5 C1 · the default is PLAIN first — the reader must know which part is meant ("เนินนุ่ม" for หน้าอก
        # read as a puzzle), with one direct word for colour. Crude stays locked behind dirt 4 + doujin/overdone.
        plain = list(dict.fromkeys(w for w in (row.get("plain") or []) if w))
        picks = plain[:2] + [w for w in (row.get("direct") or []) if w not in plain[:2]][:1]
        picks = picks or [row.get("clinical") or ""]
    return " / ".join(dict.fromkeys(w for w in picks if w))
