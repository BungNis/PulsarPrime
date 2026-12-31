"""10-20 LEAVE — the plan says someone leaves (or goes to bed) but no exit label came: the machine moves them itself.

Live หาทำ T18/T23: ยูจิ 'ถอยกลับเข้าทางเดินไปห้องนอน' / 'เดินขึ้นบันไดไป' with exit null → still in the room for the machine,
so the next turns wrote him back in ('แอบอยู่ที่เชิงบันได', 'ลงมาเพราะได้ยินเสียง'). The same lesson as the PC's sleep
fallback (sneak.says_sleep): a thing the prose did that no label carried never happened. Words: data/npc/leave_say.json.

    read(do_text) → "bed" · "leave" · None         (the person's own cast line, after the `not` phrases are out)
    sent_to_bed(player_line)                        a leaving after the player said "ไปนอน" is going to bed (T23)
    target(save, aid, kind, here, now_min, text)    a room the line names (AWAY 10-20: 'ในครัว') · bed (evening/night,
                                                     bed_hours) → their sleep place · else their home · else the first
                                                     place next door — never the room they are in
"""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "npc" / "leave_say.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def read(text: str):
    t = str(text or "")
    for n in table()["not"]:
        t = re.sub(n, " ", t, flags=re.I)
    leave = any(re.search(w, t, re.I) for w in table()["leave"])
    bed = any(re.search(w, t, re.I) for w in table()["bed"])
    if bed and leave or bed and re.search(r"ห้องนอน|bedroom", t, re.I):
        return "bed"
    return "leave" if leave else None


def sent_to_bed(player_line: str) -> bool:
    """The player's line sends someone to bed ("ขึ้นไปนอนเถอะ" — quotes included: it is said to them)."""
    return any(re.search(w, str(player_line or ""), re.I) for w in table()["bed"])


def night(now_min: int) -> bool:
    a, b = table()["bed_hours"]
    h = int(now_min) % 1440 // 60
    return h >= int(a) or h < int(b)


def morning(now_min: int) -> int:
    """The end of the night (bed_hours' second number) after `now_min` — a sent-to-bed sleeper is held till then."""
    end = int(table()["bed_hours"][1]) * 60
    day, m = divmod(int(now_min), 1440)
    return day * 1440 + end if m < end else (day + 1) * 1440 + end


def _strangers_flat(save, top, q, here, aid) -> str:
    """ZOMFIX 12-30 · `q` is inside somebody else's flat of the block (`top`) → that flat · "" = open to `aid`. ตึกปิดตาย: the landlord on
    the eighth floor excused himself to "ห้องน้ำ" and the only one drawn was in 304."""
    from . import atlas, lewd as LW, shortplan as SP
    ch = atlas.chain(save, q)
    if not top or top not in ch or ch.index(top) == 0:
        return ""
    flat = ch[ch.index(top) - 1]
    if flat in atlas.chain(save, here) or flat in atlas.chain(save, LW.home_of(save, aid, raw=True) or "") or not SP._own_flat(save, top, (flat, flat)):
        return ""
    return flat


def named(save, here: str, text: str, aid: str = None, shut: list = None):
    """10-20 AWAY · a room/place the plan line names ('ไปเอาน้ำในครัว') among next door and the rooms of the same
    building — the longest name wins · None."""
    from . import atlas
    t = str(text or "")
    if not t:
        return None
    ch = atlas.chain(save, here)
    top = ch[1] if len(ch) > 1 else None                  # the building the room is in (not the town around it)
    pool = set(save.near(here)) | ({q for q in save.places if top and top in atlas.chain(save, q)})
    best = None
    for q in sorted(pool - {here}):
        nm = str(save.place_name(q) or "")
        for w in {nm, re.sub(r"^ห้อง", "", nm)}:
            if len(w) >= 3 and w in t and (best is None or len(w) > best[0]):
                flat = _strangers_flat(save, top, q, here, aid) if aid else ""
                if flat and q != flat and str(save.place_name(flat) or flat) not in t:
                    if shut is not None:
                        shut.append(q)
                    continue
                best = (len(w), q)
    return best[1] if best else None


def target(save, aid: str, kind: str, here: str, now_min: int, text: str = None):
    from . import routine as R
    if kind != "bed":
        shut = []
        q = named(save, here, text, aid, shut)
        if q:
            return q
        if shut:                                          # a room of their own that the map does not draw: they are still here, not out of the door
            return None
    fns = ("sleep", "home") if kind == "bed" else ("home", "sleep")
    for fn in fns:
        p = R.place_for(save, aid, fn)
        if p and p != here and p in save.places:
            return p
    near = [p for p in save.near(here) if p != here]
    return near[0] if near else None
