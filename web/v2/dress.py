"""v2 · DRESS (10-16 · เจ้านาย: "ระบบเสื้อผ้ายังอยู่ไหมจาก V1 รู้สึกว่าระบบลืมเรื่องเสื้อผ้าตลอด") — what each person is
wearing RIGHT NOW: v1's six slots, carried into v2 (PulsarPrime_v1 web/app.py OUTFIT_SLOTS · ST-Outfits' shape).

    Actors/<id>/dress.json   {"slots": {slot: worn|open|off|none}, "left": "<where the pieces taken off lie>",
                              "look": "<wardrobe look id>", "wear": "<an outfit outside the wardrobe>", "since",
                              "t_min", "turn"}  — no file = fully dressed (v1's OUTFIT_INIT), never naked
    10-18 WARDROBE: `look`/`wear` say WHICH clothes (wardrobe.py picks them · a dress label can name them); the slots
    still say what of them is on.

Why slots and not the worn items: the items say what someone OWNS on the body (ชุดอวกาศ@body) and never changed when it
came off — the save 'ไซไฟแฟนตาซี 2' T8 had กัส naked and T10's prose still found "ขอบกางเกงที่ยังสวมอยู่", because the
items block kept telling every model he wore the suit. Underwear is no item at all. The slots are enums, so they cannot
drift the way a free-text outfit line does, and the machine derives the one word (v1's dress_state) instead of asking.

One way only, unless someone puts it back on (v1 08-01: pass one walked two slots BACKWARDS, removed → displaced): a slot
that is off can only go back to worn by a `dress … to:on` — `open` on an off slot is refused at the label (beat/types/dress).
Lives under Actors/, so undo (whole-campaign checkpoint) and reset-play (Start/) carry it with no code of their own.
"""
from pathlib import Path

from .scene import read, write

SLOTS = ("head", "top", "top_under", "bottom", "bottom_under", "feet")
UNDER = ("top_under", "bottom_under")
STATES = ("worn", "open", "off", "none")
INIT = {"head": "none", "top": "worn", "top_under": "worn", "bottom": "worn", "bottom_under": "worn", "feet": "worn"}
# what a label may name: one slot, or a group of them
PARTS = {**{s: (s,) for s in SLOTS},
         "all": SLOTS, "outer": ("top", "bottom"), "under": UNDER, "upper": ("top", "top_under"),
         "lower": ("bottom", "bottom_under")}
TO = {"on": "worn", "open": "open", "off": "off"}

# DRESS2 12-14 · the words the prose uses for a clothes change, by DIRECTION. The old list only knew undressing,
# so "ถกกระโปรงขึ้น" (pulled aside for access — still ON) was never recorded and the state stayed worn while the page
# showed skin (measured 12-14: 482 such sentences in 2,542 turns). A sentence must name a garment too (turn.GARMENT_WORDS).
DETECT_OFF = ("ถอด", "ปลด", "รูดลง", "ดึงลง", "หลุด", "เปลือย", "กระชาก", "ดึงออก", "ถอดออก")
DETECT_OPEN = ("ถก", "รั้ง", "เลิก", "ชัน", "ช้อน", "ดึงขึ้น", "รูดขึ้น", "แหวก", "เปิดทาง", "เปิดออก")
DETECT_ON = ("ใส่กลับ", "สวมกลับ", "ใส่", "สวม", "แต่งตัว", "ติดกระดุม", "รัดเข็มขัด", "ดึงกลับ", "รูดกลับ", "ปิด")

import re as _re

# DRESS2 · Thai puts the garment between the verb and its particle ("ดึง + กางเกงใน + ลง"), so a plain substring list
# missed "ดึงกางเกงในลง" (off) and "ดึงกางเกงขึ้น" (raise). Patterns read the verb + particle with the garment between.
_OFF_RE = _re.compile(r"ถอด|ปลด|หลุด|เปลือย|กระชาก|(?:ดึง|รูด|เลื่อน)[^.!?…\n]{0,14}ลง")
_OPEN_RE = _re.compile(r"ถก|รั้ง|เลิก|ชัน(?!\S)|ช้อน|แหวก|เปิดทาง|เปิดออก")
_ON_RE = _re.compile(r"ใส่กลับ|สวมกลับ|แต่งตัว|ติดกระดุม|รัดเข็มขัด|(?:ใส่|สวม)[^.!?…\n]{0,10}(?:เสื้อ|กางเกง|กระโปรง|ชุด|บรา|ซิป)|ปิด(?:กระดุม|ซิป)")
_UP_RE = _re.compile(r"(?:ดึง|รูด|เลื่อน)[^.!?…\n]{0,14}ขึ้น")


def directions(text) -> set:
    """{"off"|"open"|"on"|"up"} — "up" = pulled up (open when worn · on when off/open: the state decides)."""
    t = str(text or "")
    out = set()
    if _OFF_RE.search(t):
        out.add("off")
    if _OPEN_RE.search(t):
        out.add("open")
    if _ON_RE.search(t):
        out.add("on")
    if _UP_RE.search(t):
        out.add("up")
    return out


def resolve_direction(dirs, slots: dict, named=()) -> str:
    """One direction from the words + the state, or "" when it cannot be told (two real actions named, or the named
    slots make the action a no-op: nothing to open/take off when they are already off, nothing to put on when worn)."""
    d = set(dirs or ())
    if "up" in d:
        d.discard("up")
        names = tuple(named) or tuple(slots)
        d.add("on" if all(slots.get(s) in ("off", "open", "none") for s in names) else "open")
    if len(d) != 1:
        return ""
    got = next(iter(d))
    if named and got == "on" and all(slots.get(s) == "worn" for s in named):
        return ""                                      # putting on what is already on — nothing to move
    return got


# which slot a garment word names — so "ถกกระโปรงขึ้น" does not fire when the skirt is already off but the shirt is on
GARMENT_SLOT = {"เสื้อ": ("top",), "กระโปรง": ("bottom",), "กางเกงใน": ("bottom_under",), "กกน": ("bottom_under",),
                "กางเกง": ("bottom",), "บรา": ("top_under",), "ชุดชั้นใน": ("top_under", "bottom_under"),
                "ซิป": ("bottom",), "กระดุม": ("top", "bottom")}


def slots_named(text) -> tuple:
    out = []
    for w, ss in GARMENT_SLOT.items():
        if str(w) in str(text or ""):
            out += [s for s in ss if s not in out]
    return tuple(out)
SLOT_TH = {"head": "หมวก/ของบนศีรษะ", "top": "เสื้อ", "top_under": "ชั้นในท่อนบน", "bottom": "กางเกง/กระโปรง",
           "bottom_under": "ชั้นในท่อนล่าง", "feet": "รองเท้า"}
STATE_TH = {"worn": "สวมอยู่", "open": "เปิด/เลื่อนอยู่", "off": "ถอดแล้ว"}
# a worn item's wear slot (data/races/human.json) → the dress slot that says whether it is still on
ITEM_SLOT = {"head": "head", "neck": "top", "body": "top", "outer": "top", "waist": "bottom", "back": "top",
             "legs": "bottom", "feet": "feet"}
LEFT_MAX = 60
WEAR_MAX = 80
TIDY, OPEN, MESS, BARE = "แต่งตัวครบ", "เปิดบางส่วน", "หลุดลุ่ย", "เปลือย"


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "dress.json"


_ACTS = None


def acts_table() -> dict:
    """CLARITY5 C4 · data/npc/dress_act.json — act → the slots in the way (() = the act works fully clothed)."""
    global _ACTS
    if _ACTS is None:
        import json
        _ACTS = json.loads((Path(__file__).resolve().parent / "data" / "npc" / "dress_act.json").read_text(encoding="utf-8"))
    return _ACTS


def need_for(act) -> tuple:
    """The slots that must be open or off for this act — ('all' → every slot) · () = nothing in the way."""
    v = acts_table().get(str(act or "")) or []
    return tuple(SLOTS) if "all" in v else tuple(s for s in SLOTS if s in v)


def missing_for(db, aid, act) -> tuple:
    """The slots this body still WEARS that the act needs open/off — () when it can be done as dressed."""
    need = need_for(act)
    if not need:
        return ()
    d = load(db, aid)
    return tuple(s for s in need if d["slots"].get(s) == "worn")


# the words a reader would use for each slot — the postcheck counts "taken off" sentences against them
SLOT_WORDS = {"head": ("หมวก",), "top": ("เสื้อ",), "top_under": ("บรา", "ชุดชั้นใน", "ชั้นใน"),
              "bottom": ("กางเกง", "กระโปรง"), "bottom_under": ("กางเกงใน", "ชั้นใน"), "feet": ("รองเท้า",)}


def load(db, aid) -> dict:
    """{"slots", "left", "look", "wear", "since"} — an unknown slot/state in the file is ignored, so a hand-edited file
    cannot undress anyone."""
    raw = read(_fp(db, aid), {}) or {}
    slots = dict(INIT)
    for k, v in (raw.get("slots") or {}).items():
        if k in SLOTS and v in STATES:
            slots[k] = v
    return {"slots": slots, "left": str(raw.get("left") or "")[:LEFT_MAX], "look": str(raw.get("look") or ""),
            "wear": str(raw.get("wear") or "")[:WEAR_MAX], "since": raw.get("since"),
            "turn": int(raw.get("turn") or 0)}          # CLARITY5 C4 · when the slots last moved (the off-since line)


def _save(db, aid, d, now_min, turn):
    write(_fp(db, aid), {"slots": d["slots"], "left": d["left"], "look": d.get("look") or "", "wear": d.get("wear") or "",
                         "since": d.get("since"), "t_min": int(now_min), "turn": int(turn)})


def put_on(db, aid: str, *, look: str = "", wear: str = "", slots: dict = None, now_min: int = 0, turn: int = 0) -> dict:
    """10-18 WARDROBE · a whole outfit goes on: the wardrobe look `look` (its own pieces — `slots` {slot: worn|none} over
    the fully-dressed start) or the words `wear` for clothes outside the wardrobe. Nothing is left off any more."""
    d = load(db, aid)
    new = dict(INIT)
    for k, v in (slots or {}).items():
        if k in SLOTS and v in ("worn", "none"):
            new[k] = v
    d.update(slots=new, left="", look=str(look or ""), wear=str(wear or "")[:WEAR_MAX], since=int(now_min))
    _save(db, aid, d, now_min, turn)
    return d


def apply(db, aid: str, part: str, to: str, at: str = "", now_min: int = 0, turn: int = 0) -> list:
    """The `dress` label → the slots that really changed [(slot, new)]. `at` = where the pieces taken off now lie;
    once nothing is off any more the engine clears it (v1 _apply_appearance: the one field that needs clearing never
    waits for the model to remember)."""
    d = load(db, aid)
    new = TO[to]
    changed = []
    for s in PARTS[part]:
        cur = d["slots"][s]
        if new == "open" and cur in ("off", "none"):
            continue                                    # nothing to open — never walk an off slot backwards
        if new == "off" and cur == "none":
            continue
        if cur != new:
            d["slots"][s] = new
            changed.append((s, new))
    if at and new == "off":
        d["left"] = str(at)[:LEFT_MAX]
    if not any(v == "off" for v in d["slots"].values()):
        d["left"] = ""
    if changed or at:
        _save(db, aid, d, now_min, turn)
    return changed


def state_word(d: dict) -> str:
    """v1 dress_state_of: tidy → partly open → dishevelled → bare. Underwear coming off outranks any outer mess."""
    active = {k: v for k, v in d["slots"].items() if v != "none"}
    if not active:
        return BARE
    off = [k for k, v in active.items() if v == "off"]
    opened = [k for k, v in active.items() if v == "open"]
    if len(off) == len(active) or any(k in UNDER for k in off):
        return BARE
    if not off and not opened:
        return TIDY
    return MESS if (len(off) + len(opened) >= 2 or off) else OPEN


def words(d: dict) -> str:
    """'เปลือย (เสื้อ ถอดแล้ว · …) · ที่ถอดไว้: พื้นห้อง' — or just 'แต่งตัวครบ'."""
    w = state_word(d)
    bits = [f"{SLOT_TH[s]} {STATE_TH[v]}" for s, v in d["slots"].items() if v in ("open", "off")]
    s = w + (f" ({' · '.join(bits)})" if bits else "")
    if d.get("left"):
        s += f" · ที่ถอดไว้: {d['left']}"
    return s


def item_off(db, aid: str, wear_slot: str) -> str:
    """'' if a worn item on this wear slot is still on · else the state word (off/open) — for the items blocks."""
    s = ITEM_SLOT.get(wear_slot)
    if not s:
        return ""
    v = load(db, aid)["slots"][s]
    return STATE_TH[v] if v in ("off", "open") else ""


def block(db, ids, name, *, head: str, outfit=None) -> str:
    """One line for the people given: everybody's state, the dressed ones in one word. 10-18 WARDROBE · `outfit(aid)` →
    the clothes' own words ('' = nobody set them), put before the state."""
    rows = []
    for a in ids:
        o = outfit(a) if outfit else ""
        rows.append(f"{name(a)}: " + (f"{o} · " if o else "") + words(load(db, a)))
    return (head + " " + " || ".join(rows)) if rows else ""
