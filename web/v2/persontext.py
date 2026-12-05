"""v2 LOOPWING LW8 (10-18) · words about a person with no person's name in them — {self} · {to} · {<id>}.

เจ้านาย 10-18: "การโคลนมาเหมือนทั้งหมดรวมถึงชื่อคนที่โคลนซึ่งผู้ใช้แก้ไขยาก … อยากได้แบบสอง ทำให้ข้อมูลไม่มีชื่อตัวละครปนเข้าไป เป็นการ
บรรยายยืดหยุ่นที่หมายถึงได้ทุกคนที่ได้ป้าย หรือการปลดล็อคไป". The real save: คุโรเอะ, cloned from ยูจิ, carried ยูจิ's ids
(yuji_big_load) and words written for one twin; every copy had to be re-read by hand.

So the words a mark, an unlock's narrate or an outfit carries are STORED neutral and NAMED where they are used:
    {self}  the one it belongs to          (stored for their full name · their short name · {<their id>})
    {to}    the one it is toward           (an unlock's / a mark's `toward`)
    {<id>}  anyone else by id              ({pc} = the player-character)
neutral() runs where the words are written (the Wingman's skills · /โคลน), render() where they are read (the Narrator's
[MARK] · the card's unlock lines · the outfit · the 📊 sheet). Words written before this (names inside) still read as
they were — render() leaves plain text alone."""
import json, re
from pathlib import Path

TOK = re.compile(r"\{([a-z0-9_]{1,40})\}")


def _card(db, aid) -> dict:
    try:
        d = json.loads((Path(db) / "Actors" / aid / "identity.json").read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _names(card: dict) -> list:
    full = str(card.get("name") or "").strip()
    out = [full, str(card.get("short") or "").strip()]
    out += [w for w in full.split() if len(w) >= 3]
    return [w for w in dict.fromkeys(out) if w and len(w) >= 2]


def short_of(db, aid) -> str:
    c = _card(db, aid)
    return str(c.get("short") or "").strip() or (str(c.get("name") or "").split() or [aid])[-1]


def _people(db) -> list:
    d = Path(db) / "Actors"
    return sorted(p.name for p in d.iterdir() if p.is_dir() and (p / "identity.json").is_file()) if d.is_dir() else []


# MKUL MK1c (ไซไฟแฟนตาซี 4: the PC กัส → "ตาปรือไม่โฟ{self}" — โฟกัส cut in two). Thai has no spaces between words, so a
# name is a token only where it can be a whole word: never right before a mark that cannot start a word (a following
# vowel · a tone mark) or right after one that cannot end one (a leading vowel) · and a SHORT name (≤ 2 consonants:
# กัส · ยูจิ) only with a clear edge on its left (not a Thai letter, or a small word that goes before a name). A name
# left as it is stays readable (render() leaves plain text alone); a word cut in two does not.
_THAI = re.compile(r"[\u0e01-\u0e4e]")
_NO_START = set("\u0e30\u0e31\u0e32\u0e33\u0e34\u0e35\u0e36\u0e37\u0e38\u0e39\u0e3a\u0e45\u0e47\u0e48\u0e49\u0e4a\u0e4b\u0e4c\u0e4d\u0e4e")
_NO_END = set("\u0e40\u0e41\u0e42\u0e43\u0e44")
_CONS = re.compile(r"[\u0e01-\u0e2e]")
_BEFORE = ("ให้", "กับ", "ของ", "ว่า", "และ", "หรือ", "ที่", "ถึง", "จาก", "ต่อ", "แก่", "หา", "คุณ", "ท่าน", "เห็น", "มอง",
           "ตาม", "ถาม", "บอก", "เรียก", "รัก", "ชอบ", "กอด", "จูบ", "พา", "ใส่", "โดย", "เมื่อ", "ตอน", "ทั้ง", "แต่", "ส่วน",
           "จ้อง", "แตะ", "ลูบ", "จับ", "ดึง", "ผลัก", "ตบ", "กัด", "เลีย", "ขอ", "ช่วย", "รอ", "ทัก", "ยั่ว", "ปลุก", "สบตา",
           "หอม", "ดู", "ฟัง", "นึกถึง", "คิดถึง", "เพื่อน", "พี่", "น้อง", "แม่", "พ่อ", "ลูก", "สามี", "ภรรยา")


def _short(name: str) -> bool:
    return " " not in name and len(_CONS.findall(name)) <= 2 and bool(_THAI.search(name))


def _whole(s: str, i: int, j: int, name: str) -> bool:
    """Is s[i:j] (a name) a word of its own here?"""
    if j < len(s) and s[j] in _NO_START:
        return False
    if i > 0 and s[i - 1] in _NO_END:
        return False
    if not _short(name):
        return True
    left = s[:i]                                   # a word STARTS at a short name only after an edge or a small word —
    return not left or not _THAI.match(left[-1]) or left.endswith(_BEFORE)    # the right side is any verb, so it says nothing


def neutral(x, db, owner: str, toward: str = None, also=None):
    """Deep: every string with the owner's names → {self}, the toward's → {to}, anyone else's → {<id>} (longest name
    first, one pass). A family name two people share (คุโรมิ) is never replaced on its own. `also` = {word: token} for
    names no card holds yet (a clone's new name before its identity.json exists)."""
    rows = {w: t for w, t in (also or {}).items() if w and len(w) >= 2}
    shared = {}
    people = _people(db)
    for a in people:
        for w in _names(_card(db, a)):
            shared[w] = shared.get(w, 0) + 1
    for a in people:
        tok = "{self}" if a == owner else "{to}" if toward and a == toward else "{" + a + "}"
        for w in _names(_card(db, a)):
            if shared.get(w, 0) > 1 and w != str(_card(db, a).get("name") or "").strip():
                continue
            if a == owner or w not in rows:
                rows[w] = tok if a == owner or w not in rows else rows[w]
    if owner:
        rows["{" + owner + "}"] = "{self}"
    if toward:
        rows["{" + toward + "}"] = "{to}"
    if not rows:
        return x
    pat = re.compile("|".join(re.escape(o) for o in sorted(rows, key=len, reverse=True)))

    def go(v):
        if isinstance(v, str):
            return pat.sub(lambda m: rows[m.group(0)] if m.group(0).startswith("{") or _whole(m.string, m.start(), m.end(), m.group(0))
                           else m.group(0), v)
        if isinstance(v, list):
            return [go(i) for i in v]
        if isinstance(v, dict):
            return {k: (bare(go(i)) if k == "name" and isinstance(i, str) else
                        go(i) if k in TEXT_KEYS or isinstance(i, (dict, list)) else i) for k, i in v.items()}
        return v
    return go(x)


def bare(label: str) -> str:
    """UNLK2 U4 (10-20 เจ้านาย: "การตั้งชื่อป้าย หรือตัวปลดล็อกต้องไม่มีชื่อคนหรือตัวละคร") · a label (a mark's · an unlock's ·
    an outfit's · a duty's name) names nobody, not even as a token: {self} goes, anyone else is "อีกฝ่าย" — "ติดใจ{to}" →
    "ติดใจอีกฝ่าย", "{self}ติดใจ" → "ติดใจ". Run after neutral() (which made the names tokens). "" when nothing is left."""
    s = TOK.sub(lambda m: "" if m.group(1) == "self" else "อีกฝ่าย", str(label or ""))
    s = re.sub(r"(อีกฝ่าย)(\s*\1)+", r"\1", s)
    return re.sub(r"\s{2,}", " ", s).strip(" ·-_,:")


TEXT_KEYS = ("text", "note", "name", "what", "why", "frame")   # PLANSHORT P3 · a mark's frame is words too   # the words of a def (UNLK2: an unlock's know/schedule/goal words too) — never an id, a value name or a condition's word


def render(text, db, owner: str, toward: str = None) -> str:
    """{self} → the owner's short name · {to} → the toward's (none: "อีกฝ่าย") · {<id>} → that person's · {pc} → the PC's."""
    s = str(text or "")
    if "{" not in s:
        return s

    def one(m):
        k = m.group(1)
        if k == "self":
            return short_of(db, owner) if owner else m.group(0)
        if k == "to":
            return short_of(db, toward) if toward else "อีกฝ่าย"
        if (Path(db) / "Actors" / k / "identity.json").is_file():
            return short_of(db, k)
        return m.group(0)
    return TOK.sub(one, s)


def neutral_id(mid: str, db, owner: str) -> str:
    """'yuji_big_load' · 'big_load_yuji' → 'big_load' — an id never carries a person (a copy kept the twin's). An id that is
    nothing but a name stays as it is (nothing else to call it)."""
    s = str(mid or "")
    people = set(_people(db)) - {"pc"}                    # "pc" is a role, not a name (with_pc stays)
    words = {w.lower() for a in people for w in _names(_card(db, a))} | people
    parts = [x for x in s.split("_") if x and x.lower() not in words]    # UNLK2 U4 · anywhere in it, not only in front
    out = "_".join(parts)
    return out or s
