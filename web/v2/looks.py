"""v2 phase 5 · 5A.2 — how a person LOOKS, for the prose (docs/plans/แผนรูปพรรณสัณฐาน · v2 เฟส 5 5A.2).

    data/races/<race>/looks.json   the race: height by age stage and sex · word ladders · how fast hair grows
    Actors/<id>/looks.json         the permanent look (the author's, or locked the first time the story used it):
        {"height_cm", "skin", "hair": {"color", "cm", "texture", "style", "cut_min"}, "eyes": {"l": {"color"},
         "r": {"color"}}, "face", "beard", "signature": [1-3, ranked], "note"}

Rules from the plan (3 · 7): pick from a ladder + a short note, so the prose uses the same word every time · a
measured value is kept as a number and turned into a word here (158 cm → "ตัวเล็ก" for the race · "เตี้ยกว่า
มาร์ธาราวหนึ่งหัว" against who is in the scene) · left and right apart · NOT stored here: weight/build (fat and
muscle, phase 3), clothes (worn items, phase 4), scars/tattoos (marks.json, phase 3) — one home for each.
Hair grows by game time from the last cut; nothing walks it — the length is derived when it is read.
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write

DATA = Path(__file__).resolve().parent / "data" / "races"
_CACHE = {}


def race_table(race: str = "human") -> dict:
    if race not in _CACHE:
        fp = DATA / race / "looks.json"
        _CACHE[race] = json.loads(fp.read_text(encoding="utf-8")) if fp.exists() else {}
    return _CACHE[race]


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "looks.json"


def load(db, aid) -> dict:
    return dict(read(_fp(db, aid), {}) or {})


def view(db, aid) -> dict:
    """MKUL MK3d · the look as the page shows it now: the card + what an on mark / unlock adds to or takes from the
    signature (never saved — `load` stays the file, so a load-edit-save never keeps an overlay)."""
    lk = load(db, aid)
    from . import unlock as UL
    sig = UL.list_now(db, aid, "looks.signature", lk.get("signature") or [])
    if sig != list(lk.get("signature") or []):
        lk["signature"] = sig
    return lk


def save(db, aid, lk: dict):
    write(_fp(db, aid), {k: v for k, v in lk.items() if k != "schema"})


def stage_sex(card: dict):
    sex = {"male": "m", "female": "f"}.get((card or {}).get("sex"), "m")
    try:
        age = int((card or {}).get("age"))
    except (TypeError, ValueError):
        age = 30
    return ("child" if age < 13 else "teen" if age < 18 else "adult"), sex


def _ladder(ladder, x, *, signed=False):
    word = ""
    for thr, w in sorted(ladder, key=lambda r: r[0]):
        if x >= thr:
            word = w
    return word


def height_word(card: dict, lk: dict, race: str = "human") -> str:
    t = race_table(race)
    h = lk.get("height_cm")
    if not h or not t:
        return ""
    st, sx = stage_sex(card)
    z = (Fraction(str(h)) - t["height_avg"][st][sx]) / t["height_sd"]
    lows = sorted((r for r in t["height_words"] if r[0] < 0), key=lambda r: r[0])
    highs = sorted((r for r in t["height_words"] if r[0] > 0), key=lambda r: -r[0])
    return next((w for thr, w in lows if z <= thr), "") or next((w for thr, w in highs if z >= thr), "")


def hair_cm(lk: dict, now_min: int, race: str = "human"):
    hr = lk.get("hair") or {}
    if hr.get("cm") is None:
        return None
    grown = Fraction(max(0, int(now_min) - int(hr.get("cut_min", 0))), 30 * 1440) * Fraction(str(race_table(race)["hair_cm_per_30d"]))
    return Fraction(str(hr["cm"])) + grown


def hair_words(lk: dict, now_min: int, race: str = "human") -> str:
    hr = lk.get("hair") or {}
    if not hr:
        return ""
    cm = hair_cm(lk, now_min, race)
    bits = [f"ผม{hr['color']}" if hr.get("color") else "ผม"]
    if cm is not None:
        bits.append(_ladder(race_table(race)["hair_length"], cm))
    if hr.get("texture"):
        bits.append(hr["texture"])
    if hr.get("style"):
        bits.append(hr["style"])
    return " ".join(b for b in bits if b)


def eye_words(lk: dict) -> str:
    e = lk.get("eyes") or {}
    l, r = (e.get("l") or {}).get("color"), (e.get("r") or {}).get("color")
    if l and r and l != r:
        return f"ตาซ้าย{l} ตาขวา{r}"
    return f"ตา{l or r}" if (l or r) else ""


def words(v) -> str:
    """BEARDFIX 12-18 · a words field (skin · face · beard · note) as words, whatever shape was saved — live (ไซไฟอวกาศ 2):
    the Wingman agent's Set wrote beard as {color, style} like hair and every narrator turn died ("Error in input stream")."""
    if isinstance(v, dict):
        return " ".join(words(v[k]) for k in ("color", "style") if v.get(k)) or " ".join(words(x) for x in v.values() if x)
    if isinstance(v, (list, tuple)):
        return " ".join(words(x) for x in v if x)
    return "" if v is None else str(v).strip()


def permanent_words(card: dict, lk: dict, now_min: int, race: str = "human") -> list:
    """The look that does not change scene to scene (it may still change over days: hair). Signature first."""
    sig = lk.get("signature") or []
    out = [w for w in (words(x) for x in ([sig] if isinstance(sig, str) else sig)[:3]) if w]
    for w in (height_word(card, lk, race), hair_words(lk, now_min, race), eye_words(lk),
              f"ผิว{words(lk['skin'])}" if words(lk.get("skin")) else "", f"หน้า{words(lk['face'])}" if words(lk.get("face")) else "",
              words(lk.get("beard")), words(lk.get("note"))):
        if not w or any(w in o for o in out):           # already said
            continue
        same = next((i for i, o in enumerate(out) if o in w), None)
        if same is not None:                            # the signature "หนวดสีทอง" + the field "หนวดสีทองหนา" →
            out[same] = w                               # one entry, the fuller words, in the signature's rank
        else:
            out.append(w)
    return out


FAR_CM = 60          # owner 12-24: past two and a half heads nobody counts heads — "มาก", and where the shorter head comes to


def heads_word(gap, head_cm) -> str:
    """SIZECARD 12-22 · a height gap in heads, to the nearest half (12 cm is half a head, 45 cm is two)."""
    if gap > FAR_CM:
        return "มาก"
    n = round(float(gap) / float(head_cm) * 2)
    return ("ราวครึ่งหัว" if n <= 1 else {2: "ราวหนึ่งหัว", 3: "ราวหัวครึ่ง", 4: "ราวสองหัว"}.get(n, "ราวสองหัวครึ่ง"))


def compare(save, ids, race: str = "human") -> list:
    """'เอเรนสูงกว่ามาร์ธาราวหนึ่งหัว' — only for pairs in the scene that differ by at least compare_min_cm."""
    t = race_table(race)
    hs = [(a, load(save.db, a).get("height_cm")) for a in ids]
    hs = [(a, h) for a, h in hs if h]
    out = []
    for i in range(len(hs)):
        for j in range(i + 1, len(hs)):
            (a, ha), (b, hb) = hs[i], hs[j]
            d = abs(int(ha) - int(hb))
            if d < int(t["compare_min_cm"]):
                continue
            tall, short = (a, b) if ha > hb else (b, a)
            amount = heads_word(d, t["head_cm"])
            where = ""
            if d > FAR_CM:
                from . import bodyscale as BS
                where = " " + BS.levels(save, tall, short).get("head", "")
            out.append(f"{save.name(tall)}สูงกว่า{save.name(short)}{amount}{where}".rstrip())
    return out


def slot_value(lk: dict, slot: str, now_min: int = 0):
    """The phase-2 fill slots read from the structured look (hair · eyes · skin · beard) — so an authored looks.json
    closes those slots, and a fill is only asked for what is really empty."""
    if slot == "hair":
        return hair_words(lk, now_min) or None
    if slot == "eyes":
        return eye_words(lk) or None
    if slot == "skin":
        return words(lk.get("skin")) or None
    if slot == "beard":
        return words(lk.get("beard")) or None
    if slot == "build" and lk:                 # plan 5A.2: build is the body's (fat · muscle), never a look field
        return "(จากร่างกาย)"
    return None


CHANGES = ("haircut", "dye", "style", "tattoo")


def apply_change(db, aid: str, change: str, v: str, now_min: int, part: str = None, cm=None) -> str:
    """The `look` label (5A.2 · plan 7.2): a permanent change happens as an event in the game. → the [CHANGES] words.
    haircut: hair length set (cm, or a ladder word) and the growth clock restarts · dye: hair colour · style: how
    the hair is worn · tattoo: a mark on a body part (marks.json — the one home of marks, phase 3)."""
    lk = load(db, aid)
    if change == "tattoo":
        from . import body as B
        B.add_mark(db, aid, {"part": part, "kind": "tattoo", "v": v, "t_min": int(now_min), "from": "made"})
        return f"รอยสัก{v}ที่{B.parts().get(part, {}).get('th', part)}"
    hr = dict(lk.get("hair") or {})
    if change == "haircut":
        if cm is None:
            ladder = race_table()["hair_length"]
            cm = next((thr for thr, w in ladder if w and w in str(v)), None)
        if cm is not None:
            hr["cm"] = cm
        hr["cut_min"] = int(now_min)
        if v and cm is None:
            hr["style"] = v
    elif change == "dye":
        hr["color"] = v
    elif change == "style":
        hr["style"] = v
    lk["hair"] = hr
    save(db, aid, lk)
    return hair_words(lk, now_min)
