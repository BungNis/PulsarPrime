"""BODYSIGN (2026-11-10) · the body's own sign when the meter is up.

เจ้านาย: *"ถ้าระดับอารมณ์ของตัวละครชายถึงจุดหนึ่ง ให้บังคับบรรยายว่า เขาเริ่มแข็ง หรือใส่เสื้อผ้าอยู่ก็จะนูนขึ้นมา
อะไรประมาณนั้น บังคับทั้ง PC และ NPC ตัวอื่นๆที่อยู่ในฉาก"* and *"กรณีผู้หญิงให้ตามธรรมชาติ หัวนมแข็งและอื่นๆ"*.

    data/npc/bodysign.json   the phrases: sex × band × dress × start/keep, 4 each (the offer is 4 a turn, like vox.json)

The engine decides WHO and WHEN; the Narrator gets four short phrases and must show one of them this turn (one
clause, the prose's own words around it — never a number, never the PC's decision). Rules that were settled with
the boss (/grill-me 2026-11-09, Q1–Q16):

  · threshold = intimacy.json arousal.dial.warm (55) — no second number lives in this file
  · an act that touches the genitals or penetrates = every turn, whatever the meter says (both sexes)
  · start (crossed the band / just came into the scene) vs keep (same band, re-mentioned every `repeat_every` turns)
  · clothes come from dress.json — clothed = a shape through the fabric, open/bare = seen; a female's wetness words
    exist only in open/bare cells (the engine cannot know it through fabric)
  · a card whose sex is unknown (None on old cards) never gets a sign — the engine does not guess
  · at most `per_turn` bodies (in-act first, then the highest meter), so the prose does not become a body report
  · the state is ONE field on Actors/<id>/intim.json: sign:{turn, band} (undo/reset carry it — the file lives under Actors/)

Stateless selection: turn + person + cell seed the rotation, so an undo replays the same offer.
"""
import hashlib
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "npc" / "bodysign.json"
_CACHE = {}

# the acts whose label means the genitals are in play (their row's `on` names genitals, or the act penetrates)
def _acts_in_play(row: dict) -> bool:
    return "genitals" in (row.get("on") or []) or bool(row.get("pen"))


def table() -> dict:
    global _CACHE
    if "t" not in _CACHE:
        try:
            _CACHE["t"] = json.loads(DATA.read_text(encoding="utf-8"))
        except Exception:
            _CACHE["t"] = {"cells": {}, "legacy": {}, "repeat_every": 3, "in_act_every": 1, "per_turn": 2}
    return _CACHE["t"]


def clear_cache():
    """Tests only — the data file is edited by hand."""
    _CACHE.clear()


def cells() -> dict:
    return table().get("cells") or {}


def sex_of(save, aid: str) -> str:
    """'m' · 'f' · '' — the card's own sex only (None/'other' = the engine does not guess)."""
    raw = str((save.actors.get(aid) or {}).get("sex") or "").strip().lower()
    if raw in ("male", "m", "ชาย", "ผู้ชาย"):
        return "m"
    if raw in ("female", "f", "หญิง", "ผู้หญิง"):
        return "f"
    return ""


def dress_state(db, aid: str) -> str:
    """'clothed' · 'open' · 'bare' — off dress.json's six slots, the lower body deciding exposure."""
    from . import dress as DR
    try:
        slots = DR.load(db, aid)["slots"]
    except Exception:
        return "clothed"
    b, u = slots.get("bottom"), slots.get("bottom_under")
    if (b == "off" and u != "worn") or (b == "open" and u == "off"):
        return "bare"                       # the pants are gone (and no underwear left in the way)
    if any(slots.get(s) in ("off", "open") for s in ("top", "top_under", "bottom", "bottom_under")):
        return "open"
    return "clothed"


def band_of(ar) -> str:
    """'' · 'warm' · 'high' — the meter's own dial (intimacy.json), never a number of its own."""
    from . import intim as IN
    d = IN.table()["arousal"]["dial"]
    try:
        ar = int(ar or 0)
    except (TypeError, ValueError):
        return ""
    if ar >= int(d["high"]):
        return "high"
    if ar >= int(d["warm"]):
        return "warm"
    return ""


def in_act(tc, aid: str) -> bool:
    """True when THIS turn's labels put the genitals in play for this body (an act or its own solo)."""
    from . import intim as IN
    acts = IN.acts()
    for o in getattr(tc, "intim_out", None) or []:
        if aid not in (o.get("roles") or {}) and o.get("solo") != aid:
            continue
        if _acts_in_play(acts.get(str(o.get("act") or "")) or {}):
            return True
    return False


def due(tc, aid: str, b: dict, band: str, acting: bool):
    """"start" · "keep" · None — whether this body shows a sign this turn (and which kind).

    start = the band changed, the body was not in the scene last turn (walked in already there), or it is the first
    sign; keep = same band, still in the scene, re-mentioned every `repeat_every` turns."""
    reg = table()
    turn = int(getattr(tc, "turn", 0) or 0)
    prev = b.get("sign") if isinstance(b.get("sign"), dict) else {}
    try:
        prev_turn = int(prev.get("turn"))
    except (TypeError, ValueError):
        prev_turn = -99
    prev_band = str(prev.get("band") or "")
    was_here = aid in (getattr(tc, "present", None) or [])
    fresh = (prev_turn != turn - 1) or (not was_here)
    if acting:
        mode = "start" if (fresh or prev_band != band) else "keep"
        every = max(1, int(reg.get("in_act_every") or 1))
        if mode == "keep" and every > 1 and (turn - prev_turn) % every:
            return None
        return mode
    if not band:
        return None
    if not prev_band or prev_band != band:
        return "start"
    every = max(1, int(reg.get("repeat_every") or 3))
    if turn - prev_turn >= every:
        return "keep" if was_here else "start"
    if not was_here:
        return "start"                       # came into the scene already at this band
    return None


def _seed(tc) -> str:
    return str(getattr(tc, "seed", "") or (getattr(getattr(tc, "save", None), "db", "")) or "")


# ACTIONWINS B (11-13) · a sign is an IMAGE, not a sentence. The prose kept rewriting the same nipple-against-tile
# picture in new words every turn (วัฒน์: T134-T146, 13 turns); exact-wording dedupe cannot see that. Each phrase is
# tagged with the body part it pictures, and a part shown in the last 3 turns is not offered again.
TAG_WORDS = (
    # CLARITY5 C1 · the plain words the anatomy block now offers are tagged too, or the same picture comes back at
    # once — bare "หี" is left out on purpose (it is a substring of หีบ, a chest), "ร่อง"/"น้องสาว" carry the tag.
    ("chest", ("หัวนม", "ยอดอก", "เนินอก", "หน้าอก", "เต้า", "นม")),
    ("wet", ("ความชื้น", "หว่างขา", "เปียก", "แฉะ", "น้ำหล่อลื่น", "ไหลย้อย", "น้องสาว", "ร่อง")),
    ("breath", ("หายใจ", "ลมหายใจ", "หอบ", "ฟืด", "ฮึก", "ถี่")),
    ("thigh", ("ต้นขา", "หว่างขา", "เข่า", "สะโพก")),
    ("hands", ("มือ", "นิ้ว", "กำ", "เกาะ", "กด")),
    ("voice", ("เสียง", "คราง", "ครวญ", "อือ", "ฮึด", "ในลำคอ")),
    ("belly", ("หน้าท้อง", "สะดือ", "ท้อง")),
    ("neck", ("ลำคอ", "ซอกคอ", "คอ")),
    ("lips", ("ริมฝีปาก", "ปาก")),
    ("eyes", ("เปลือกตา", "ขอบตา", "ดวงตา", "สายตา")),   # bare "ตา" is a substring of ตาม/เต็มตา — not an image
    ("shoulders", ("ไหล่", "บ่า")),
    ("back", ("สันหลัง", "หลัง")),
    ("hair", ("เส้นผม", "ปลายผม", "ผม")),
    ("feet", ("ปลายเท้า", "เท้า")),
    ("waist", ("เอว", "สะเอว")),
    ("skin", ("ผิว", "แดง", "ร้อนผ่าว", "เหงื่อ")),
)


def _tag(text: str) -> str:
    """The body image a phrase pictures — the rotation key. First match wins; '' = a neutral line."""
    t = str(text or "")
    for tag, words in TAG_WORDS:
        if any(w in t for w in words):
            return tag
    return "body"


def _item(w) -> dict:
    """One phrase as {t: text, tag: part} — accepts the old string form and the tagged object form."""
    if isinstance(w, dict):
        t = str(w.get("t") or w.get("text") or "").strip()
        return {"t": t, "tag": str(w.get("tag") or _tag(t))} if t else {}
    t = str(w or "").strip()
    return {"t": t, "tag": _tag(t)} if t else {}


def _items(sex: str, cell: str) -> list:
    """This cell's phrases + the shared `extra` pool for the sex — the pool keeps a small cell from having to repeat."""
    out = []
    for w in (cells().get(cell) or {}).get("words") or []:
        it = _item(w)
        if it:
            out.append(it)
    for w in (table().get("extra") or {}).get(sex) or []:
        it = _item(w)
        if it and it["t"] not in (x["t"] for x in out):
            out.append(it)
    return out


def offer(save, aid: str, cell: str, turn: int, n: int = 4, seed: str = "", recent=()) -> list:
    """Up to n {t, tag} phrases of this cell, rotated by turn + person, with the parts used in the last 3 turns moved to
    the back (so a new image comes first; when the pool is nearly spent it is still a legitimate offer). [] = empty."""
    sex = str(cell).split("|", 1)[0]
    items = _items(sex, cell)
    if not items:
        return []
    recent = set(str(x) for x in (recent or ()))
    fresh = [x for x in items if x["tag"] not in recent]
    n = max(1, min(int(n), len(items)))
    pool = fresh or items
    take = min(n, len(pool))
    off = int(hashlib.sha256(f"{seed}|{aid}|{cell}".encode("utf-8")).hexdigest(), 16) % len(pool)
    step = max(1, len(pool) // take)
    # No fallback fill: a recent image is never offered, even when the fresh pool is smaller than n. The offer is a
    # choice, not a quota — two new pictures beat four with the old one among them.
    return [pool[(off + int(turn) * step + i) % len(pool)] for i in range(take)]


def _recent_tags(b: dict, turn: int) -> set:
    """The parts this body's signs pictured in the last 3 turns — cadence 3: an image offered at T may come back at
    T+3, not at T+1/T+2. (The same shape as `repeat_every`: three turns between the same image.)"""
    out = set()
    for h in b.get("sign_tags") or []:
        if not isinstance(h, dict):
            continue
        try:
            if int(turn) - int(h.get("turn") or 0) >= 3:
                continue
        except (TypeError, ValueError):
            continue
        out.update(str(t) for t in (h.get("tags") or []) if t)
    return out


def legacy_words(sex: str) -> list:
    return [str(w) for w in ((table().get("legacy") or {}).get(sex) or []) if str(w).strip()]


def plan(tc, ids=None) -> dict:
    """{aid: {mode, band, dress, acting, sex, words}} — the bodies that must show a sign THIS turn (≤ per_turn).
    Also stamps tc.sign_waks (dedupe's protect list) and tc.sign_emit (what ⑧ writes into the body files)."""
    from . import intim as IN
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_after):
        return {}
    ids = list(ids if ids is not None else (getattr(tc, "present_after", None) or []))
    out = getattr(tc, "intim_out", None) or []
    reg = table()
    per = max(1, int(reg.get("per_turn") or 2))
    turn = int(getattr(tc, "turn", 0) or 0)
    cand = []
    for a in ids:
        if a not in save.actors or not IN.adult(save, a, tc.now_after):
            continue
        sx = sex_of(save, a)
        if not sx:
            continue
        b = IN.body(save.db, a)
        if not any(a in (o.get("cl") or {}) for o in out):
            b = IN.tick(b, tc.now_after)
        band = band_of(b.get("ar"))
        acting = in_act(tc, a)
        if not band and not acting:
            continue
        mode = due(tc, a, b, band, acting)
        if not mode:
            continue
        cand.append({"a": a, "sex": sx, "band": band or "warm", "dress": dress_state(save.db, a),
                     "acting": acting, "mode": mode, "_ar": int(b.get("ar") or 0)})
    cand.sort(key=lambda c: (0 if c["acting"] else 1, -c["_ar"], c["a"]))
    chosen = {c["a"]: c for c in cand[:per]}
    waks = set()
    for c in chosen.values():
        cell = f"{c['sex']}|{c['band']}|{c['dress']}|{c['mode']}"
        recent = _recent_tags(IN.body(save.db, c["a"]), turn)          # ACTIONWINS B · parts shown in the last 3 turns
        items = offer(save, c["a"], cell, turn, n=4, seed=_seed(tc), recent=recent)
        if not items:
            items = [{"t": w, "tag": _tag(w)} for w in legacy_words(c["sex"])]
        c["words"] = [x["t"] for x in items]
        c["tags"] = list(dict.fromkeys(x["tag"] for x in items))
        waks.update(c["words"])
    tc.sign_waks = waks
    tc.sign_emit = {c["a"]: {"turn": turn, "band": c["band"], "tags": c.get("tags") or []}
                    for c in chosen.values()}
    return chosen


def text(save, c: dict) -> str:
    """The [INTIMATE] bit for one body — the offer plus what the prose must do with it."""
    words = " / ".join(c.get("words") or [])
    if not words:
        return ""
    head = "อาการ (ค้าง)" if c.get("mode") == "keep" else "อาการ"
    tail = "เป็นอาการที่มองเห็นได้ (หนึ่งอนุประโยค ไม่ใช่ย่อหน้า · ภาพใหม่: ภาพเดิมกลับมาได้เมื่อผ่านไป 3 เทิร์น"
    if c.get("acting"):
        tail += " · ในท่า: ภาพต้องสอดคล้องกับที่กำลังทำอยู่"
    return f"{head}: {words} — {tail})"


def commit(tc) -> dict:
    """⑧ · write sign:{turn,band} for the bodies the narrator was told about this turn ({} = nothing written)."""
    from . import intim as IN
    em = getattr(tc, "sign_emit", None) or {}
    done = {}
    for a, s in em.items():
        try:
            b = IN.body(tc.save.db, a)
            turn = int(s.get("turn") or 0)
            tags = [str(t) for t in (s.get("tags") or []) if t]
            b["sign"] = {"turn": turn, "band": str(s.get("band") or ""), "tags": tags}
            hist = [h for h in (b.get("sign_tags") or [])
                    if isinstance(h, dict) and int(h.get("turn") or 0) >= turn - 3]
            hist.append({"turn": turn, "tags": tags})
            b["sign_tags"] = hist[-6:]
            IN.save_body(tc.save.db, a, b)
            done[a] = b["sign"]
        except Exception:
            continue
    return done
