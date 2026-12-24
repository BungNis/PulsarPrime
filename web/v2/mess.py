"""VOICEPLAY V3 12-22 · the SCENE COUNTER and the MESS.

The engine never knew how many times it happened in this scene, nor that semen stays inside and makes a mess, so the prose
read like the first time every time. Three facts, kept as small numbers and sent to both models (never a command):

  scene counter   per person, on the intim body (`scene`): {"peaks", "inside", "last", "place", "start"} — peaks = how many
                  times they finished in this scene · inside = loads put inside them in this scene. A scene ends after
                  `scene_gap_min` game minutes with no sex act involving that person, or when they change place; the next
                  act starts a new scene (0 again). Separate from the lifetime tally (tally.py · [COUNTS]).
  inside          already stored by depth.py (`cum` on the body, each load leaves after its own stay_h). Here: the loads
                  still inside are a fact EVERY turn, and once the partner is no longer joined they are "leaking out".
  mess            on the body (spots) · on the worn clothes (a slot) · on the place (a surface). Body/cloth live on the intim
                  body (`mess`), the place in World/mess.json keyed by place id. Body → until washed · cloth → until
                  changed/washed · place → until cleaned, or by itself after `place_life_min` game minutes.

All words and numbers live in data/npc/mess.json. A cleaning is the Auditor's `clean` label (beat/types/clean.py), the
`need` act bathe, or the wash of a ≥5 h care skip (bodies.py) — never a word of the player's line caught here.
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "npc" / "mess.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _IN():
    from . import intim as IN
    return IN


def _place_of(save, who):
    try:
        return save.where(who)
    except Exception:
        return None


# ── the scene counter ───────────────────────────────────────────────────────────────────────────
def _alive(sc, now, place) -> bool:
    if not sc or sc.get("last") is None:
        return False
    if int(now) - int(sc["last"]) >= int(table()["scene_gap_min"]):
        return False
    return not (place and sc.get("place") and sc["place"] != place)


def scene_of(bd: dict, now, place=None) -> dict:
    """The person's counter as it reads NOW: zeros once the scene is over (a gap · another place)."""
    sc = bd.get("scene") or {}
    if _alive(sc, now, place):
        return {"peaks": int(sc.get("peaks") or 0), "inside": int(sc.get("inside") or 0)}
    return {"peaks": 0, "inside": 0}


def _touch(db, who, now, place, peaks=0, inside=0):
    IN = _IN()
    bd = IN.body(db, who)
    sc = bd.get("scene") or {}
    if not _alive(sc, now, place):
        sc = {"peaks": 0, "inside": 0, "start": int(now)}
    sc["peaks"] = int(sc.get("peaks") or 0) + int(peaks)
    sc["inside"] = int(sc.get("inside") or 0) + int(inside)
    sc["last"], sc["place"] = int(now), place
    bd["scene"] = sc
    IN.save_body(db, who, bd)


def note_act(save, who, now, place=None):
    """A sex act involves this person now: the scene goes on (or a new one starts)."""
    _touch(save.db, who, now, place or _place_of(save, who))


def note_peak(save, who, now, place=None):
    """This person finished (called where the tally books a `sex.peak`)."""
    _touch(save.db, who, now, place or _place_of(save, who), peaks=1)


def note_load(save, target, entry: dict, now, place=None):
    """One load went inside `target` (called from depth._cum_add; the later pulses of one release are not new loads)."""
    if entry.get("run"):
        return
    _touch(save.db, target, now, place or _place_of(save, target), inside=1)


# ── where the mess goes ─────────────────────────────────────────────────────────────────────────
def _mess(bd: dict) -> dict:
    m = bd.get("mess")
    if not isinstance(m, dict):
        m = {}
    m.setdefault("body", {})
    m.setdefault("cloth", {})
    bd["mess"] = m
    return m


def spot_of(label: str):
    for sub, sid in table()["label_to_spot"]:
        if sub in str(label):
            return sid
    return None


def surface_for(place_id) -> str:
    t = table()
    pid = str(place_id or "").lower()
    for sub, word in t["surface_by_place"]:
        if sub in pid:
            return word
    return t["surface_default"]


def _add_spot(db, who, spot, now):
    """A spot gets wet: the worn garment over it takes it (a slot worn) — else the skin does."""
    from . import dress as DR
    IN = _IN()
    t = table()
    bd = IN.body(db, who)
    m = _mess(bd)
    slots = DR.load(db, who)["slots"]
    cover = next((s for s in t["cover"].get(spot) or [] if slots.get(s) == "worn"), None)
    if cover:
        m["cloth"][cover] = {"at": int(now), "spot": spot}
    else:
        m["body"][spot] = {"at": int(now)}
    IN.save_body(db, who, bd)


def _place_fp(db) -> Path:
    return Path(db) / "World" / "mess.json"


def _place_read(db) -> dict:
    from .scene import read
    return (read(_place_fp(db), {}) or {}).get("places") or {}


def _place_write(db, places: dict):
    from .scene import write
    write(_place_fp(db), {"places": places})


def add_place(db, place, now, surface=None):
    if not place:
        return
    places = _place_read(db)
    surf = surface or surface_for(place)
    cell = places.setdefault(place, {}).setdefault(surf, {"n": 0})
    cell["n"] = int(cell.get("n") or 0) + 1
    cell["at"] = int(now)
    _place_write(db, places)


def place_mess(db, place, now) -> dict:
    """{surface: {"n", "at"}} at this place that has not worn off (place_life_min after the last drop)."""
    life = int(table()["place_life_min"])
    return {s: c for s, c in (_place_read(db).get(place) or {}).items() if int(now) - int(c.get("at") or 0) < life}


def note_outside(save, who, target, entry: dict, act, now, place=None):
    """A release that landed OUTSIDE: the spots it could reach (the act's usual arrangement, cut at his reach) — the nearest
    and the farthest body spot of the taker (or his own), and the place when the reach carries it there."""
    from . import depth as DP
    place = place or _place_of(save, target or who)
    rows = DP.spots_for(act, int(entry.get("reach") or 30))
    taker = [r for r in rows if r[1] != "place" and spot_of(r[0])]
    picks = []
    if taker:
        picks = [taker[0]] + ([taker[-1]] if len(taker) > 1 else [])
    for r in picks:
        owner = who if r[1] == "self" else (target or who)
        _add_spot(save.db, owner, spot_of(r[0]), now)
    if any(r[1] == "place" for r in rows):
        add_place(save.db, place, now)


def tick(save, ids, now, turn, place=None, joined_fn=None):
    """Each turn: a load deposited on an EARLIER turn that is no longer joined starts leaking — thighs (or the garment over
    them) and the place surface take it, once per load. Old place mess is dropped."""
    from . import depth as DP
    IN = _IN()
    if joined_fn is None:
        from . import joined as JD
        joined_fn = lambda s, a: JD.get(s, a)
    leaks = set(table()["leak_wheres"])
    for a in dict.fromkeys(ids or []):
        bd = IN.body(save.db, a)
        act = DP.cum_active(bd, now)
        fresh = [x for x in act if not x.get("leaked") and x.get("where") in leaks and int(x.get("t") or 0) < int(turn)]
        if not fresh or joined_fn(save, a):
            continue
        for x in fresh:
            x["leaked"] = True
        bd["cum"] = [x for x in (bd.get("cum") or [])]
        IN.save_body(save.db, a, bd)
        _add_spot(save.db, a, "thigh", now)
        add_place(save.db, place or _place_of(save, a), now)
    if place:
        live = place_mess(save.db, place, now)
        allp = _place_read(save.db)
        if (allp.get(place) or {}) != live:
            if live:
                allp[place] = live
            else:
                allp.pop(place, None)
            _place_write(save.db, allp)


# ── cleaning ────────────────────────────────────────────────────────────────────────────────────
def clean(db, who, what, now, place=None, surface=None):
    """`what` ∈ body · inside · cloth · place. → True when something was there."""
    IN = _IN()
    had = False
    if what == "place":
        places = _place_read(db)
        cells = places.get(place) or {}
        for s in list(cells):
            if not surface or surface in s or s in surface:
                cells.pop(s)
                had = True
        if not cells:
            places.pop(place, None)
        if had:
            _place_write(db, places)
        return had
    bd = IN.body(db, who)
    if what == "inside":
        had = bool(bd.get("cum"))
        bd["cum"] = []
        for k in ("cum_band", "cum_where", "cum_ml", "cum_t"):
            bd.pop(k, None)
    elif what in ("body", "cloth"):
        m = _mess(bd)
        had = bool(m[what])
        m[what] = {}
    IN.save_body(db, who, bd)
    return had


def wash(db, who, *, cloth=False):
    """Bathed / washed: the skin clean, nothing left inside (a care-skip wash also takes the clothes: cloth=True)."""
    clean(db, who, "body", 0)
    clean(db, who, "inside", 0)
    if cloth:
        clean(db, who, "cloth", 0)


# ── the facts ───────────────────────────────────────────────────────────────────────────────────
def person(save, who, now, place=None, joined_fn=None) -> str:
    from . import depth as DP
    IN = _IN()
    t = table()
    bd = IN.body(save.db, who)
    sc = scene_of(bd, now, place)
    bits = []
    if sc["peaks"]:
        bits.append(f"ฉากนี้เสร็จครั้งที่ {sc['peaks']}")
    act = DP.cum_active(bd, now)
    if act or sc["inside"]:
        if joined_fn is None:
            from . import joined as JD
            joined_fn = lambda s, a: JD.get(s, a)
        k = sum(1 for x in act if not x.get("run"))   # 12-22 live fix · a long release's extra pulses (run=True) are the SAME load, not another
        s = f"หลั่งข้างใน {sc['inside'] or k} รอบ"
        if k:
            band = DP.cum_band(sum(float(x.get("ml") or 0) for x in act))
            s += f" ยังค้างอยู่ {k} รอบ ปริมาณ{band}"
            if not joined_fn(save, who):
                s += " (กำลังไหลออก)"
        else:
            s += " (ไม่เหลือข้างในแล้ว)"
        bits.append(s)
    m = bd.get("mess") or {}
    if m.get("body"):
        bits.append("เลอะ: " + " ".join(t["spots"].get(k, k) for k in m["body"]))
    if m.get("cloth"):
        bits.append("เสื้อผ้าเลอะ: " + " ".join(t["cloth_th"].get(k, k) for k in m["cloth"]))
    return f"{save.name(who)}: " + " · ".join(bits) if bits else ""


def line(save, ids, now, place=None, joined_fn=None) -> str:
    """[MESS] — one line for the people here; '' when nothing exists or the campaign is not mature."""
    IN = _IN()
    if not IN.mature(save):
        return ""
    segs = [x for x in (person(save, a, now, place, joined_fn) for a in dict.fromkeys(ids or [])
                        if a == "pc" or a in save.actors) if x]
    t = table()
    if place:
        for surf, c in place_mess(save.db, place, now).items():
            segs.append(f"{surf}: {t['place_word_many'] if int(c.get('n') or 0) > 1 else t['place_word']}")
    if not segs:
        return ""
    return "[MESS] (facts — write them when they matter, not every line) " + " | ".join(segs)


def kinds(db, who, now, place=None) -> str:
    """now.mess: the first kind that exists — body · cloth · place · ''."""
    m = _mess(_IN().body(db, who))
    if m["body"]:
        return "body"
    if m["cloth"]:
        return "cloth"
    return "place" if place and place_mess(db, place, now) else ""
