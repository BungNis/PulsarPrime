"""WINGAGENT W1 (12-03) · the save guard — "may this write go to disk without breaking the save?" and nothing else.

แผน WINGAGENT §4: the validator stops being a content gate and becomes a BREAKAGE gate. Odd values, new content, things
the game has no mechanism for, values that fight the game's defaults — all of those are the author's and go through.
Refused (with a reason a person and the agent can read) only what makes a save not load or a turn die:

  J  broken JSON / no schema          an existing file that does not parse · is not an object · has no `schema`
                                      (scene.read raises SaveError) · a whole-file write that is not an object with a
                                      schema · a write that drops/overwrites `schema` · a value that is not JSON
  R  a removed id still pointed at    a place / person / faction / beat / arc the batch makes disappear while something
                                      else still points at it — refs.py (RSET 10-13) is the one map of who points at
                                      what, so the guard asks refs.plan_dangling on the AFTER state. The /ลบ lane
                                      (refs.plan → its cascade writes, as one batch) passes; a raw single removal does
                                      not. `pc` is never removed raw (reset-character owns that)
  T  a value of the wrong shape       the value at that key today is an object/list and the new one is another shape
                                      (a reader that walks a table gets a string → the turn dies) · a list of objects
                                      gets a non-object row · a key path runs through a non-object

  K  a value of the wrong type        SAVEGUARD S2 · text where the game always holds a number, a table where it holds
                                      text … (data/core/kinds.json)

Not wired into apply.py in W1 (no behaviour change — W2 puts it in front of the tool layer). Read-only on the save:
the batch is tried on a shadow copy (World/Actors/Plot/Schedule/Meta only) in a temp folder.

    check(db, writes, base=())        [reason, …] — [] = safe · writes = [{file, key, value}, …] as ONE batch ·
                                      base = proposed-not-written writes laid first (W2 agent loop)
    check_write(db, file, key, value) the same for one write
Ids refs.py does not know (race · job · catalog item · mark · unlock) are not guarded here — their readers fall back
(no race = human); see docs/reports/W1_coverage.md.
"""
import json
import re
import shutil
import tempfile
from pathlib import Path

from .. import refs as REFS

SHADOW = ("World", "Actors", "Plot", "Schedule")
SHADOW_FILES = ("Meta.json", "Setup_Flags.json")
_MISSING = object()


def _kind(v) -> str:
    return "object" if isinstance(v, dict) else "list" if isinstance(v, list) else "value"


def _load(fp: Path):
    """(obj, reason) — reason when the file is there but cannot be a v2 file."""
    try:
        obj = json.loads(fp.read_text(encoding="utf-8"))
    except Exception as e:
        return None, f"ไฟล์เดิมอ่านเป็น JSON ไม่ได้ ({type(e).__name__})"
    if not isinstance(obj, dict):
        return None, "ไฟล์เดิมไม่ใช่ object"
    if "schema" not in obj:
        return None, "ไฟล์เดิมไม่มี schema (scene.read จะปฏิเสธ)"
    return obj, None


def _at(obj, parts):
    node = obj
    for p in parts:
        if not isinstance(node, dict) or p not in node:
            return _MISSING
        node = node[p]
    return node


def _shape(file: str, key: str, old, new) -> list:
    """T — the new value keeps the shape the readers walk today."""
    if new is None or old is _MISSING or old is None:
        return []
    where = f"{file} › {key or '(ทั้งไฟล์)'}"
    if isinstance(old, (dict, list)) and _kind(old) != _kind(new):
        return [f"{where}: ค่าเดิมเป็น {_kind(old)} แต่ค่าใหม่เป็น {_kind(new)} — ตัวอ่านที่วนตารางนี้จะพัง"]
    if isinstance(old, list) and old and all(isinstance(x, dict) for x in old) \
            and any(not isinstance(x, dict) for x in new):
        return [f"{where}: ทุกแถวเดิมเป็น object แต่ค่าใหม่มีแถวที่ไม่ใช่ object"]
    if isinstance(old, dict) and isinstance(new, dict):
        rows = [v for v in old.values() if isinstance(v, dict)]
        if len(old) >= 2 and len(rows) == len(old) and any(not isinstance(v, dict) for v in new.values()):
            return [f"{where}: ทุกแถวเดิมเป็น object แต่ค่าใหม่มีแถวที่ไม่ใช่ object"]
    return []


_KINDS = None
_KIND_TH = {"num": "ตัวเลข", "text": "ข้อความ", "list": "รายการ", "table": "ตาราง", "bool": "จริง/เท็จ"}


def _kind5(v):
    return "bool" if isinstance(v, bool) else "num" if isinstance(v, (int, float)) else "text" if isinstance(v, str) \
        else "list" if isinstance(v, list) else "table" if isinstance(v, dict) else None


def _pattern(f: str) -> str:
    f = re.sub(r"^Actors/[^/]+/rel/.*", "Actors/*/rel/*.json", f)
    f = re.sub(r"^Actors/[^/]+/", "Actors/*/", f)
    f = re.sub(r"^World/(places|factions)/[^/]+/", r"World/\1/*/", f)
    return re.sub(r"^World/places/[^/]+\.json", "World/places/*.json", f)


def kinds(file: str) -> dict:
    global _KINDS
    if _KINDS is None:
        try:
            _KINDS = json.loads((Path(__file__).resolve().parents[1] / "data" / "core" / "kinds.json")
                                .read_text(encoding="utf-8")).get("files") or {}
        except Exception:
            _KINDS = {}
    return _KINDS.get(_pattern(file)) or {}


def _typed(file: str, key: str, value) -> list:
    """SAVEGUARD S2 (12-23) · a field the game always holds as text gets text, a number a number (data/core/kinds.json,
    read off the real saves). Only a kind never seen there is refused; a field not listed is not judged."""
    want = kinds(file)
    rows = (value or {}).items() if key == "" and isinstance(value, dict) else [(key, value)]
    out = []
    for k, v in rows:
        ok, got = want.get(k), _kind5(v)
        if not ok or got is None or got in ok:
            continue
        if "num" in ok and got == "text":
            try:
                from ..values import num
                num(v)
                continue                            # "170" · SIAMFIX: "65/2" too — values.dump_num writes it, the readers take it
            except (ValueError, ZeroDivisionError):
                pass
        out.append(f"{file} › {k}: ช่องนี้เป็น{'/'.join(_KIND_TH[x] for x in ok)} แต่ค่าใหม่เป็น{_KIND_TH[got]}")
    return out


def _misplaced(f: str, key: str, value) -> list:
    """ZOMFIX 12-30 · `desire_to` is the /ใกล้ชิด form's word, not a field of the file: written there nobody reads it and every
    desire stays 0 (ตึกปิดตาย). Refused with the place it lives in."""
    m = re.fullmatch(r"Actors/([^/]+)/intim\.json", f)
    if not m or value is None or not (key.split(".")[0] == "desire_to" or (key == "" and isinstance(value, dict) and "desire_to" in value)):
        return []
    return [f"{f}: desire_to ไม่ใช่ช่องของไฟล์นี้ เกมไม่อ่าน — เขียนทีละคนที่ Actors/{m.group(1)}/intim/<id ของอีกคน>.json key \"desire\" (0–100)"]


def _one(db: Path, w) -> list:
    """J + T for one write, against the save as it is now (before the batch)."""
    from . import registry as REG, src as SRC
    if not isinstance(w, dict):
        return ["write: ไม่ใช่ object"]
    f, key, value = w.get("file"), w.get("key"), w.get("value")
    errs = list(REG.scope_errors(f))
    if not isinstance(key, str):
        errs.append("key: ไม่ใช่ข้อความ")
    if errs:
        return errs
    try:
        json.dumps(value, ensure_ascii=False)
    except Exception:
        return [f"{f}: ค่าไม่ใช่ JSON"]
    if not f.endswith(".json"):
        return [] if key == "" and (value is None or isinstance(value, str)) else \
            [f"{f}: ไฟล์ข้อความเขียนได้ทั้งไฟล์เท่านั้น (key \"\" · ค่าเป็นข้อความหรือ None)"]
    if SRC.rules_kind(f) is not None:
        return []                                   # rulebook.lock owns World/rules/*.json (rank + its own file)
    typed = _typed(f, key, value) or _misplaced(f, key, value)
    if typed:
        return typed
    if key == "" and value is None:
        return []                                   # removing a whole file is never a broken file (a broken one goes)
    fp = db / f
    old_file = None
    if fp.exists():
        old_file, why = _load(fp)
        if why:
            return [f"{f}: {why}"]
    if key == "":
        if not isinstance(value, dict) or "schema" not in value:
            return [f"{f}: เขียนทั้งไฟล์ต้องเป็น object ที่มี schema"]
        return _shape(f, "", old_file if old_file is not None else _MISSING, value)
    from .apply import key_parts
    parts = key_parts(f, key, old_file)
    if any(not p for p in parts):
        return [f"{f}: key {key!r} มีส่วนว่าง"]
    if parts[0] == "schema":
        return [f"{f}: ห้ามลบ/เขียนทับ schema"]
    if old_file is None:
        return []
    node = old_file
    for p in parts[:-1]:
        if p not in node:
            break
        node = node[p]
        if not isinstance(node, dict):
            return [f"{f} › {key}: {p} ไม่ใช่ตาราง — เขียนค่าลึกลงไปไม่ได้"]
    return _shape(f, key, _at(old_file, parts), value)


def _shadow(db: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="wa_guard_"))
    ign = shutil.ignore_patterns("*.bak*", "*.png", "*.jpg", "*.jpeg", "*.webp")
    for d in SHADOW:
        if (db / d).is_dir():
            shutil.copytree(db / d, tmp / d, ignore=ign)
    for f in SHADOW_FILES:
        if (db / f).is_file():
            shutil.copy2(db / f, tmp / f)
    return tmp


def _ids(db: Path) -> dict:
    return {"place": set(REFS._places(db)), "actor": set(REFS._actors(db)), "faction": set(REFS._factions(db)),
            "arc": set(REFS._arcs(db)), "beat": set(REFS._beats(db))}


def _removes_something(w) -> bool:
    v = w.get("value")
    return v is None or isinstance(v, (dict, list))


def _addresses(db: Path, writes, base) -> list:
    """STARTPIN 12-22 · a NEW or changed pins.json row with `at` must name a real, free spot (every map layer and travel time stands on it)"""
    PINS = "World/cosmos/pins.json"
    if not any(w.get("file") == PINS and w.get("value") is not None for w in writes):
        return []
    from ..cosmos import pinaddr as PA, world as W
    from .. import atlas
    if not W.enabled(db):
        return []
    have = W.pins(db)
    now, places = {k: v for k, v in have.items()}, dict(atlas.load_places(db))
    for w in base + writes:
        f, key, v = str(w.get("file") or ""), w.get("key") or "", w.get("value")
        parts = f.split("/")
        if f.startswith("World/places/") and len(parts) >= 3:
            pid = parts[2].removesuffix(".json")
            if key == "" and isinstance(v, dict):
                places[pid] = v
            elif key and "." not in key:
                places[pid] = dict(places.get(pid) or {}, **{key: v})
        if f == PINS:
            ks = key.split(".")
            if key == "" and isinstance(v, dict):
                now = dict(v.get("pins") or {})
            elif key == "pins" and isinstance(v, dict):
                now = dict(v)
            elif ks[0] == "pins" and len(ks) == 2:
                now = {k: x for k, x in now.items() if k != ks[1]} if v is None else {**now, ks[1]: v}
            elif ks[0] == "pins" and len(ks) == 3 and isinstance(now.get(ks[1]), dict):
                now = {**now, ks[1]: {**now[ks[1]], ks[2]: v}}
    out = []
    for pid, r in now.items():
        if isinstance(r, dict) and r.get("at") and r != have.get(pid):
            e = PA.check(db, pid, r, places, now)
            if e:
                out.append("ที่อยู่ในจักรวาล " + e)
    return out


def check(db, writes, base=()) -> list:
    """[reason, …] for the batch `writes` — [] = safe to write. Nothing under `db` is touched.
    `base` (W2) = writes already proposed and not yet written (the agent's earlier Sets in the same loop): they are laid
    on the shadow FIRST, so "before" is the save as it will be — a place the loop just made and named as a home is
    pointed at."""
    db = Path(db)
    writes, base = list(writes or []), list(base or [])
    errs = []
    from web.v2 import agedoor
    for w in writes:
        errs += _one(db, w) + agedoor.mark_errors(db, w.get("file"), w.get("key"), w.get("value"))
    if not errs:
        errs += _addresses(db, writes, base)
    if errs or not any(_removes_something(w) for w in writes):
        return errs
    from .apply import _write_one
    sh = _shadow(db)
    try:
        for w in base:
            try:
                _write_one(sh, w["file"], w["key"], w.get("value"), by="author")
            except Exception:
                pass                                    # a base write that cannot land changes nothing here
        before = _ids(sh)
        for w in writes:
            try:
                _write_one(sh, w["file"], w["key"], w.get("value"), by="author")             # shadow only · a source rulebook knows
            except Exception as e:
                errs.append(f"{w['file']} › {w['key']}: เขียนไม่ได้ ({e})")
        if errs:
            return errs
        for f in sorted({w["file"] for w in writes if w["file"].endswith(".json")}):
            if (sh / f).exists():                       # J after: every file the batch left is still a v2 file
                _, why = _load(sh / f)
                if why:
                    errs.append(f"{f}: หลังเขียน {why}")
        after = _ids(sh)
        gone = {k: sorted(before[k] - after[k]) for k in before}
        if REFS.PC in gone["actor"]:
            errs.append("ห้ามลบตัวละครหลัก pc ตรง ๆ — ใช้รีเซ็ตตัวละคร")
            gone["actor"].remove(REFS.PC)
        if any(gone.values()):
            p = REFS.plan_dangling(sh, gone)
            refs = sorted({f"{x['file']} › {x['key'] or '(ทั้งไฟล์)'}" for x in p.get("writes") or []})
            if gone["place"]:                          # plan_dangling does not walk the room tree: a room whose
                for pid, pl in REFS._places(sh).items():    # parent went is a pointer too (refs.plan takes it along)
                    if pl.get("parent") in gone["place"]:
                        refs.append(f"place:{pid} › parent")
            for arc in gone["arc"]:
                if (sh / "World" / "plot" / "beats" / f"{arc}.json").exists():
                    refs.append(f"World/plot/beats/{arc}.json (บีตของอาร์คนี้)")
            if refs:
                names = " · ".join(f"{k}:{i}" for k, ids in gone.items() for i in ids)
                errs.append(f"ลบ {names} แต่ยังมีที่อ้างถึงอยู่ {len(refs)} จุด: " + " · ".join(refs[:12])
                            + (" …" if len(refs) > 12 else "") + " — ใช้ทาง /ลบ (refs.plan) ที่เก็บกวาดให้ด้วย")
    finally:
        shutil.rmtree(sh, ignore_errors=True)
    return errs


def check_write(db, file: str, key: str, value) -> list:
    return check(db, [{"file": file, "key": key, "value": value}])
