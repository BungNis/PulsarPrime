"""v2 · WARDROBE (10-18 · เจ้านาย: "การแต่งตัวของตัวละครตามสถานที่ … ให้ตอนเล่นมีการบรรยายชุดที่ใส่ตามที่ตั้งค่าไว้ในวิงแมน")
— WHICH clothes a person has on: the author's looks, picked by the machine from where and when they are.

    Actors/<id>/wardrobe.json   the author's (author_write → survives a reset):
        {"looks": {lid: {name, text, when, start, rank, slots}}}
            text   what the clothes look like — the Narrator's words (🟠)
            when   a cond.py expression (any value in vars.py: at.home · within.<place> · outdoor · season · doing ·
                   clock.hour …) · {} = no condition (the everyday look)
            start  worn as the story opens (pinned — it wins over every condition until the first change)
            rank   lower comes first when several looks fit (default 50)
            slots  {slot: worn|none} the pieces this look has over the fully-dressed start (no bra → top_under: none ·
                   a hat → head: worn) — dress.py keeps what of them is still on
    Actors/<id>/dress.json      play's: `look` (the look worn now) · `wear` (clothes outside the wardrobe, from a label)

Found on the real save 'หาทำ' (10-18 04:33-04:35): the Wingman wrote three looks for มิยาบิ, the press saved her skin and hair
and dropped every piece of clothing — no file held clothes, and DRESS (10-16) knew only on/open/off.

The machine changes a look only when nobody is watching it happen wrong: the person is dressed (nothing open or off), in
no intimate act this turn, no label named the clothes this turn — and they moved, or are out of the player's sight, or
the turn took an hour or more. The first look of a story goes on at once (the start look, else the one that fits).
"""
from pathlib import Path

from . import cond as C
from . import persontext as PT
from . import dress as DR
from .scene import read

DEFAULT_RANK = 50
TEXT_MAX = 400
NAME_MAX = 60
LONG_TURN_MIN = 60
STATEFUL = ("hold", "within", "rise", "fall", "seq", "judge")    # a look is read fresh each turn — no memory to keep


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "wardrobe.json"


def defs(db, aid) -> dict:
    try:
        return {k: v for k, v in ((read(_fp(db, aid), {}) or {}).get("looks") or {}).items()
                if isinstance(v, dict) and str(v.get("text") or "").strip()}
    except Exception:
        return {}


def owners(db) -> list:
    d = Path(db) / "Actors"
    return sorted(p.parent.name for p in d.glob("*/wardrobe.json") if defs(db, p.parent.name)) if d.is_dir() else []


def _stateful(node) -> bool:
    if isinstance(node, dict):
        return any(k in node for k in STATEFUL) or any(_stateful(v) for v in node.values())
    if isinstance(node, list):
        return any(_stateful(x) for x in node)
    return False


def def_errors(d: dict, *, mature: bool, cx=None, who=None) -> list:
    if not isinstance(d, dict):
        return ["not an object"]
    errs = []
    if not str(d.get("name") or "").strip():
        errs.append("name: needed")
    if not str(d.get("text") or "").strip():
        errs.append("text: what the clothes look like — needed")
    w = d.get("when") or {}
    if w:
        if _stateful(w):
            errs.append("when: a look reads where/when it is now — hold/within/rise/fall/seq/judge do not fit")
        else:
            errs += C.errors(w, mature=mature, has_to=False, cx=cx, who=who)
    for k, v in (d.get("slots") or {}).items():
        if k not in DR.SLOTS or v not in ("worn", "none"):
            errs.append(f"slots.{k}: a slot of {DR.SLOTS} → worn|none")
    if not isinstance(d.get("rank", DEFAULT_RANK), int):
        errs.append("rank: a whole number")
    return errs


def _fits(cx, d, who):
    w = d.get("when") or {}
    return True if not w else C.ev(cx, w, who, None, {}) is True


def order(looks: dict) -> list:
    """The looks in the order they are tried: a condition before the everyday look · rank · id."""
    return sorted(looks, key=lambda k: (not (looks[k].get("when") or {}), int(looks[k].get("rank", DEFAULT_RANK) or 0), k))


def want(save, aid: str, now_min: int, first: bool = False):
    """(lid, why) the look this person should have on now · (None, '') with no wardrobe. `first` = nothing worn yet: the
    start look wins."""
    from . import vars as V
    looks = defs(save.db, aid)
    if not looks:
        return None, ""
    if first:
        st = [k for k in order(looks) if looks[k].get("start")]
        if st:
            return st[0], "ชุดตอนเริ่มเรื่อง"
    cx = V.Cx(save, now_min)
    for k in order(looks):
        d = looks[k]
        if _fits(cx, d, aid):
            w = d.get("when") or {}
            return k, (f"เมื่อ {C.words(w, save)}" if w else "ชุดประจำ (ไม่มีเงื่อนไข)")
    return None, "ไม่มีชุดไหนเข้าเงื่อนไข"


def current(save, aid: str, now_min: int) -> dict:
    """{look, name, text, wear, set, why} — what is on now; before the first turn (nothing set) the look that WOULD go on."""
    d = DR.load(save.db, aid)
    looks = defs(save.db, aid)
    if d.get("wear"):
        return {"look": "", "name": "", "text": d["wear"], "wear": d["wear"], "set": True, "why": "ชุดที่ใส่ในเรื่อง (นอกตู้)"}
    if d.get("look") in looks:
        x = looks[d["look"]]
        return {"look": d["look"], "name": x.get("name") or d["look"], "text": PT.render(x.get("text"), save.db, aid), "wear": "", "set": True,
                "why": ""}
    lid, why = want(save, aid, now_min, first=True)
    if not lid:
        return {"look": "", "name": "", "text": "", "wear": "", "set": False, "why": why}
    x = looks[lid]
    return {"look": lid, "name": x.get("name") or lid, "text": PT.render(x.get("text"), save.db, aid), "wear": "", "set": False, "why": why}


def words(save, aid: str, now_min: int) -> str:
    """'ชุด "อยู่บ้านหน้าร้อน" — เสื้อกล้าม…' · or the clothes outside the wardrobe · '' = nobody set any."""
    c = current(save, aid, now_min)
    if not c["text"]:
        return ""
    return (f'ชุด "{c["name"]}" — ' if c["name"] else "ชุด: ") + c["text"]


def menu(db, aid: str) -> str:
    """'home_summer=อยู่บ้านหน้าร้อน · work=ชุดทำงาน' — what a label may name."""
    looks = defs(db, aid)
    return " · ".join(f"{k}={looks[k].get('name') or k}" for k in order(looks))


def wear_look(save, aid: str, lid: str, now_min: int, turn: int):
    looks = defs(save.db, aid)
    return DR.put_on(save.db, aid, look=lid, slots=(looks.get(lid) or {}).get("slots") or {}, now_min=now_min, turn=turn)


def redress(save, aid: str, now_min: int, turn: int):
    """FB8 P3 (เจ้านาย 12-05: "เสื้อผ้าก็ยังถอดอยู่ไม่ใส่เองแม้จะข้ามวัน … ถอดเองได้แต่ไม่ยอมใส่กลับ") · someone with clothes
    off/open is dressed again, whole: the look that fits now (their wardrobe) · the words they wore outside it · their
    last look · else fully dressed. The caller decides WHEN (time passed · left the scene). → {who, look, why} or None."""
    d = DR.load(save.db, aid)
    if not any(v in ("open", "off") for v in d["slots"].values()):
        return None
    looks = defs(save.db, aid)
    lid = want(save, aid, now_min)[0] if looks else None
    if lid:
        wear_look(save, aid, lid, now_min, turn)
    elif d.get("wear"):
        DR.put_on(save.db, aid, wear=d["wear"], now_min=now_min, turn=turn)
    elif d.get("look") in looks:
        wear_look(save, aid, d["look"], now_min, turn)
        lid = d["look"]
    else:
        DR.put_on(save.db, aid, now_min=now_min, turn=turn)
    return {"who": aid, "look": lid or "", "was": {k: v for k, v in d["slots"].items() if v in ("open", "off")}}


def may_change(d: dict, *, moved: bool, unseen: bool, long_turn: bool, busy: bool, labeled: bool) -> str:
    """'' = the machine may change the look now · else why not (for the log)."""
    if labeled:
        return "ป้ายเทิร์นนี้ตั้งชุดเอง"
    if busy:
        return "อยู่ในท่าใกล้ชิด"
    if any(v in ("open", "off") for v in d["slots"].values()):
        return "เสื้อผ้าเปิด/ถอดอยู่"
    if not (moved or unseen or long_turn):
        return "ยังอยู่ที่เดิมต่อหน้าผู้เล่น"
    return ""


def step(save, now_min: int, turn: int, *, moved=(), seen=(), elapsed: int = 0, busy=(), labeled=()) -> list:
    """Every person with a wardrobe: the first look of the story goes on, a look that no longer fits is changed when
    may_change allows. `seen` = the people in the player's sight this turn (the PC always). → [{who, look, name, from,
    why, first}] the changes made."""
    out = []
    for aid in owners(save.db):
        if aid != "pc" and aid not in save.actors:
            continue
        d = DR.load(save.db, aid)
        looks = defs(save.db, aid)
        first = not d.get("look") and not d.get("wear")
        if not first and d.get("look") and d["look"] not in looks:
            first = True                                   # the author removed the look worn — pick again
        lid, why = want(save, aid, now_min, first=first)
        if not lid or lid == d.get("look"):
            continue
        if not first:
            no = may_change(d, moved=aid in moved, unseen=aid != "pc" and aid not in seen,
                            long_turn=int(elapsed or 0) >= LONG_TURN_MIN, busy=aid in busy, labeled=aid in labeled)
            if no:
                continue
        old = d.get("look") or ""
        if first and d["slots"] != DR.INIT:
            # a story already mid-undress keeps its slots — only the clothes get a name
            DR._save(save.db, aid, dict(d, look=lid, wear="", since=int(now_min)), now_min, turn)
        else:
            wear_look(save, aid, lid, now_min, turn)
        out.append({"who": aid, "look": lid, "name": looks[lid].get("name") or lid, "from": old, "why": why,
                    "first": first})
    return out
