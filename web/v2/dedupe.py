"""NARRDETAIL Phase 1 (11-07) · the deterministic cutters, run on the finished prose just before it is saved and shown.

เจ้านาย: *"เห็นคำซ้ำในตอนเล่นที่มันขึ้นมาไม่หยุดไหม นั่นแหละคือสิ่งที่หมาย … ให้ระบบเริ่มตัดคำออกระหว่างบรรยาย
ไม่ต้องให้เขียนใหม่ แล้วแสดงผลต่อ"* and *"ตัวจับหลังเขียนไม่ต้องสั่งเขียนใหม่ ให้ระบบตัดคำแปลกๆ จากภาษาหลักออก"*.

Two jobs, no model call:
  · cut   — a วรรค (the Thai phrase between spaces/punctuation) of ≥ MIN_CUT characters that the narrator already used in
            ≥2 of its last CUT_BACK turns is cut from THIS turn's prose; a วรรค that repeats inside the same turn keeps
            only its first occurrence. Double-quoted speech is never cut, nor a name; at most CAP_SHARE of the turn goes.
            Whole วรรค only — postcheck's shared-run cores can start mid-word ("งอยู่ตรงนั้น"), which would leave broken text.
  · strip — characters of a script that is not the story's language (CJK · Hangul · Cyrillic · Arabic · Devanagari)
            are removed always: v2 logs had "她也" 434-670 times inside Thai prose. A Latin word in Thai prose is left
            alone (it may be a name or a term) and only counted; the caller logs it.

The prose the player reads is the prose that is saved: the turn pipeline re-chunks the cut text for the held draft.
"""
import re
from collections import Counter

FOREIGN = re.compile(r"[぀-ヿ㐀-䶿一-鿿豈-﫿가-힯"
                     r"Ѐ-ӿ԰-֏֐-׿؀-ۿऀ-ॿ຀-໿]")
LATIN = re.compile(r"[A-Za-z]{3,}")
QUOTED = re.compile(r'"[^"\n]*"|“[^”\n]*”')
WAK = re.compile(r'[^\s"\'“”‘’…—\-.!?,:;()\[\]*~]+')
MIN_CUT = 12          # a วรรค shorter than this is a modifier ("ครั้งหนึ่ง"), not a picture worth cutting
CUT_BACK = 4          # the turns whose prose the cut compares against (the same window as [WORN_PHRASING])
CAP_SHARE = 1 / 3     # never cut more than this share of the turn
_WS = re.compile(r"[ \t]{2,}")


def _spans(text: str) -> list:
    """[(start, end)] of the double-quoted speech in the turn — the wall around a cut."""
    return [m.span() for m in QUOTED.finditer(text or "")]


def _inside(pos: int, spans: list) -> bool:
    return any(a <= pos < b for a, b in spans)


def _tidy(text: str) -> str:
    """After a cut: no doubled spaces, no space before punctuation or at a line's edge; paragraph blank lines stay."""
    text = _WS.sub(" ", text)
    text = re.sub(r"[ \t]+([,.;:!?…)])", r"\1", text)
    text = re.sub(r"([(\[])[ \t]+", r"\1", text)
    kept = []
    for ln in (x.strip() for x in text.split("\n")):
        if not ln and kept and not kept[-1]:
            continue
        kept.append(ln)
    return "\n".join(kept).strip()


def strip_foreign(text: str) -> tuple:
    """(text without foreign-script characters, how many were removed, Latin words left as they are)."""
    n = len(FOREIGN.findall(text or ""))
    latin = len(LATIN.findall(text or ""))
    if not n:
        return text, 0, latin
    return _tidy(re.sub(r'""|“”', "", FOREIGN.sub("", text))), n, latin


def mostly_foreign(text: str) -> bool:
    """SIAMFIX 12-29 · a draft whose foreign script cannot simply be taken out: over a quarter of its letters, or a whole spoken line
    ("，，，。" and "" were all the player got)."""
    n = len(FOREIGN.findall(text or ""))
    if not n:
        return False
    letters = len(re.findall(r"[^\W\d_]", text))
    return n * 4 > letters or any(FOREIGN.search(q) and not re.search(r"[^\W\d_]", FOREIGN.sub("", q)) for q in QUOTED.findall(text))


def repeated(before: list, names=()) -> set:
    """The วรรค this narrator already wrote in ≥2 of its last CUT_BACK turns (whole phrases only)."""
    cnt = Counter()
    for t in (before or [])[-CUT_BACK:]:
        for w in set(WAK.findall(t or "")):
            if len(w) >= MIN_CUT and not any(x and (x in w and len(w) - len(x) < 6) for x in names):
                cnt[w] += 1
    return {w for w, k in cnt.items() if k >= 2}


def cut_repeats(text: str, worn: set, names=(), protect=()) -> tuple:
    """(text with the worn วรรค and the turn's own repeats cut, info). Cuts whole วรรค, never inside speech.
    `protect` = the phrases the turn was TOLD to show (BODYSIGN · a forced body line is never cut before the screen)."""
    if not text:
        return text, {}
    worn = worn or set()
    pw = set()
    for p in (protect or ()):
        if p:
            pw.update(WAK.findall(str(p)))                # a phrase with spaces protects its own waks, not the whole string
    protect = tuple(pw)
    spans = _spans(text)
    cap = int(len(text) * CAP_SHARE)
    removed, spent, seen = [], 0, set()
    drops = []
    for m in WAK.finditer(text):
        w = m.group(0)
        if len(w) < MIN_CUT or _inside(m.start(), spans):
            continue
        if any(x and (x == w or (x in w and len(w) - len(x) < 6)) for x in names):
            continue
        if protect and any(p in w for p in protect):
            continue
        if (w in worn or w in seen) and spent + len(w) <= cap:
            drops.append(m.span())
            spent += len(w)
            removed.append(w)
        seen.add(w)
    if not drops:
        return text, {}
    out, last = [], 0
    for a, b in drops:
        out.append(text[last:a])
        last = b
    out.append(text[last:])
    return _tidy("".join(out)), {"removed": removed[:8], "removed_chars": spent}


def apply(text: str, before: list, names=(), protect=()) -> tuple:
    """The whole pass: strip foreign script, then cut what the narrator already wrote. Info is logged as `v2_dedupe`.
    `protect` (BODYSIGN) = this turn's forced body phrases, which are never cut."""
    out, foreign, latin = strip_foreign(text)
    info = {}
    if foreign:
        info["foreign"] = foreign
    if latin:
        info["latin"] = latin                       # left on purpose (a name or a term): counted, never cut
    out, cut = cut_repeats(out, repeated(before, names), names, protect)
    info.update(cut)
    return out, info
