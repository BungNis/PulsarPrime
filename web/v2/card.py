"""CARDSTANDARD C1 (12-03) — one card for everyone (PC = NPC), read from the files a person already has.

The registry is data/core/fields.json › "card" (C0): six groups, each field naming its file. This module only READS —
it never writes a save, never moves a field between files (the files stay where they are through C0–C2).

    load(save, aid)                  {"identity": {...}, "looks": {...}, "persona": {...}, "speech": {...}, "goals": {...},
                                      "intim": {...}, "empty": [group.field, ...]} — every registry field present (None when
                                      the file has nothing) · persona.faces.normal falls back to the old `traits` list
    face(save, aid, toward, now_min) which face `aid` shows `toward` right now (data/npc/persona.json › face_rules)
    face_words(save, aid, name)      "ขี้ระแวง·เจ้าเล่ห์ — พูดน้อย สังเกตทุกอย่าง" (words only, never a number)
    axes(db, aid, race, face)        the hidden Big Five at that face (persona.load + the face's word shifts)

Faces (K5–K7): normal is required, the others optional — an empty face falls back to normal, never to another face.
The intimate face needs an intimate scene with `toward`, both adults and a willing stance — there is no face for an
unwilling scene (cut 12-03). The numbers behind a face are the machine's; the author and the model see only words.
"""
from fractions import Fraction
from functools import lru_cache
import json
from pathlib import Path

from .scene import read

DATA = Path(__file__).parent / "data"
FACES = ("normal", "close", "lover", "intimate", "pressure")


@lru_cache(maxsize=1)
def registry() -> dict:
    return json.loads((DATA / "core" / "fields.json").read_text(encoding="utf-8"))["card"]


def rules() -> dict:
    from . import persona as PS
    return PS.table()["face_rules"]


def _file(db, aid, name):
    return read(Path(db) / "Actors" / aid / name, {}) or {}


def _get(d: dict, dotted: str):
    cur = d
    for k in dotted.split("."):
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def _face_of(raw: dict, name: str):
    """A face as written, or None. faces.normal falls back to the persona's old `traits` (a save from before C1)."""
    f = (raw.get("faces") or {}).get(name)
    if isinstance(f, dict) and (f.get("traits") or str(f.get("text") or "").strip()):
        return {"traits": [str(t) for t in (f.get("traits") or [])], "text": str(f.get("text") or "").strip()}
    if name == "normal" and raw.get("traits"):
        return {"traits": [str(t) for t in raw["traits"]], "text": ""}
    return None


def load(save, aid: str) -> dict:
    """The card of `aid` as the registry sees it — the PC exactly like an NPC (K2)."""
    db = save.db
    files = {}
    out, empty = {}, []
    for g, grp in registry()["groups"].items():
        sec = {}
        for k, r in grp["fields"].items():
            fn = r.get("file") or grp["file"]
            if fn not in files:
                files[fn] = (save.actors.get(aid) or _file(db, aid, fn)) if fn == "identity.json" else _file(db, aid, fn)
            if g == "persona" and k.startswith("faces."):
                v = _face_of(files[fn], k.split(".", 1)[1])
                from . import unlock as UL                       # MARKCARD 12-07 · traits an unlock added/took away show here
                _fc = k.split(".", 1)[1]
                _w, _src = UL.list_src(db, aid, "persona.traits", (v or {}).get("traits") or [], face=_fc)
                if _w != list((v or {}).get("traits") or []):
                    v = {**(v or {"text": ""}), "traits": _w}
                if _src and v:
                    v = {**v, "from": {t: n for t, n in _src.items() if t in _w}}
            else:
                v = _get(files[fn], k)
            if g == "intim" and k == "refractory_min" and _empty(v):     # C4 · moved to intim.json; the old home still reads
                v = (save.actors.get(aid) or {}).get("refractory_min")
            sec[k] = None if _empty(v) else v
            if _empty(v):
                empty.append(f"{g}.{k}")
        out[g] = sec
    out["empty"] = empty
    return out


# ── which face ─────────────────────────────────────────────────────────────────────────────────
def _intimate_with(save, aid, toward, now_min: int) -> bool:
    """`aid` is in an intimate scene with `toward`: joined with them, or their last act was with them a moment ago."""
    from . import intim as IN
    b = IN.body(save.db, aid)
    j = b.get("joined") if isinstance(b.get("joined"), dict) else {}
    if j.get("with") == toward:
        return True
    win = int(rules().get("scene_window_min", 60))
    return b.get("last_act_with") == toward and int(now_min) - int(b.get("last_act_at") or -10 ** 9) <= win


def _willing(save, aid, toward, day: int) -> bool:
    from . import intim as IN
    c = IN.table()["consent"]
    return IN.compliance(save.db, aid, toward, day) not in set(c["costly"]) | set(c["blocking"]) | {c["refused"]}


def _cond(save, aid, toward, now_min: int, c: dict) -> bool:
    from . import intim as IN, rel as REL, emo as EMO
    day = int(now_min) // 1440
    if "scene" in c:
        return (c["scene"] == "intimate" and toward is not None
                and (c.get("adult") != "both" or (IN.adult(save, aid, now_min) and IN.adult(save, toward, now_min)))
                and _intimate_with(save, aid, toward, now_min)
                and (c.get("consent") != "willing" or _willing(save, aid, toward, day)))
    if "emo" in c:
        return any(e == c["emo"] and int(l) >= int(c["min"]) for e, l in EMO.now(save.db, aid, now_min))
    if toward is None:
        return False
    rec = REL.now(save.db, aid, toward, day)
    if not rec:
        return False
    if "heart" in c:                                   # lover: a heart that is close (hearts.json · คนรัก/คู่หมั้น/คู่ครอง)
        h = REL.heart_of(rec, save.db)
        return bool(h) and bool(((REL.hearts(save.db).get("hearts") or {}).get(h["id"]) or {}).get(c["heart"]))
    if "label" in c:
        return str(rec.get("label") or "") == c["label"]
    if "rel" in c:
        return rec["axes"].get(c["rel"], 0) >= c["min"]
    return False


def _may_love(save, aid, toward, now_min: int) -> bool:
    """SIAMFIX 12-29 · years side by side take `bond` past 86 between any two people: a twelve-year-old classmate was handed the face
    "with a lover". That face needs two adults, and never family or a plain friend unless their heart says so."""
    from . import intim as IN, rel as REL
    if toward is None:
        return False
    try:
        if not (IN.adult(save, aid, now_min) and IN.adult(save, toward, now_min)):
            return False
    except Exception:
        return False
    rec = REL.now(save.db, aid, toward, int(now_min) // 1440) or {}
    return bool(REL.heart_of(rec, save.db)) or str(rec.get("label") or "") not in ("เพื่อน", "เพื่อนสนิท", "ครอบครัว")


def face(save, aid: str, toward=None, now_min: int = 0) -> str:
    """The face `aid` shows `toward` (K6 · one face per person they are with) — the first rule that matches AND has a
    written face wins; an empty face falls to normal (never to the next rule)."""
    fr = rules()
    raw = _file(save.db, aid, "persona.json")
    for r in fr["rules"]:
        if r["face"] == "lover" and not _may_love(save, aid, toward, now_min):
            continue
        if any(_cond(save, aid, toward, now_min, c) for c in r["any"]):
            return r["face"] if _face_of(raw, r["face"]) else fr["fallback"]
    return fr["fallback"]


def face_words(save, aid: str, name: str = "normal") -> str:
    """The face in words — the catalog's Thai word for each trait, then the author's own line. '' when nothing is written."""
    from . import persona as PS
    from . import unlock as UL
    f = _face_of(_file(save.db, aid, "persona.json"), name) or {}
    known = PS.traits(save.db)
    words = UL.list_now(save.db, aid, "persona.traits", f.get("traits") or [], face=name)   # MARKCARD 12-07 · unlock add/remove
    tr = [(known.get(t) or {}).get("th") or t for t in words]
    return " — ".join(x for x in ("·".join(tr), f.get("text") or "") if x)


# ── the hidden numbers ─────────────────────────────────────────────────────────────────────────
def shift_of(db, words) -> dict:
    """The summed axis shift of trait words (data/npc/persona.json traits[].shift · a world's own trait = 0)."""
    from . import persona as PS
    known = PS.traits(db)
    out = {}
    for t in words or []:
        for k, v in ((known.get(t) or {}).get("shift") or {}).items():
            out[k] = out.get(k, 0) + int(v)
    return out


def face_shift(db, aid: str, name: str) -> dict:
    """What changes on the axes between the normal face and `name` — 0 at normal, so every reader that never asks for a
    face reads exactly what it read before C1. A person with no author numbers gets the normal face's words on top of the
    race base (persona.load adds nothing for words) — that part is `base_shift`."""
    if name in (None, "", "normal"):
        return {}
    raw = _file(db, aid, "persona.json")
    f = _face_of(raw, name)
    if not f:
        return {}
    n = _face_of(raw, "normal") or {"traits": []}
    a, b = shift_of(db, f["traits"]), shift_of(db, n["traits"])
    return {k: a.get(k, 0) - b.get(k, 0) for k in set(a) | set(b) if a.get(k, 0) != b.get(k, 0)}


def base_shift(db, aid: str) -> dict:
    """The normal face's word shift, applied ONLY when the author set no axis numbers (§5 · a written number is the base)
    and the normal face was written as a face (a pre-C1 `traits` list keeps today's numbers byte for byte)."""
    raw = _file(db, aid, "persona.json")
    if raw.get("axes") or not isinstance((raw.get("faces") or {}).get("normal"), dict):
        return {}
    return shift_of(db, (raw["faces"]["normal"].get("traits") or []))


def axes(db, aid: str, race: str = "human", name: str = "normal") -> dict:
    from . import persona as PS
    return PS.load(db, aid, race, face=name)["axes"]
