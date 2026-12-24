"""SAVEGUARD S3 (12-23) · the rehearsal — "can this save still be PLAYED once these writes are in?"

guard.py asks whether the files still load and health.py whether the readers open them; neither builds a turn, so a save
whose every turn died (12-22: `World/fills.json › slots.pc.clothes` nested) passed both. Here the real turn
(turn.run_turn: world step → recall → Auditor prompt → apply → Narrator prompt → record) runs on a throw-away copy with
canned model answers: no network, no cost, nothing written to the save, no background job, no timing row.

    check(db, writes, base=())   [reason, …] for one batch — [] = still playable
    crash(root, …)               the same question for one prepared copy → {"sig","where","error"} | None

A save that already cannot be played is never held against the batch: the write may be the repair.
Who the batch touches stands in the scene while it is rehearsed (up to CAST people), and a second pass goes through the
places it touches (up to PLACES) — a broken person three towns away would only show on the day the player meets them.
"""
import json
import re
import shutil
import tempfile
import traceback
from pathlib import Path

CAST = 4
PLACES = 2
DIRS = ("World", "Actors", "Plot", "Schedule", "Turn", "Index")
LINE = "มองไปรอบ ๆ"
PLAN = {"act": {"intent": "look around", "diff": None, "size": "beat", "min": 5},
        "beats": {"start": "a", "mid": "b", "end": "c"}, "cast": [], "ev": {"always": []},
        "tone": {"mode": "calm", "lvl": 1}}


def _copy(db: Path) -> Path:
    tmp = Path(tempfile.mkdtemp(prefix="wa_rehearse_"))
    ign = shutil.ignore_patterns("*.bak*", "*.tmp*", "*.png", "*.jpg", "*.jpeg", "*.webp", "*.mp3", "*.ogg")
    for p in Path(db).iterdir():
        if p.is_dir() and p.name in DIRS:
            shutil.copytree(p, tmp / p.name, ignore=ign)
        elif p.is_file() and p.suffix == ".json":
            shutil.copy2(p, tmp / p.name)
    return tmp


def _host(root: Path):
    from web.engine import v2host as VH

    class Stage(VH.V2Host):
        """The real host with every way out closed: models, background jobs, checkpoints, logs."""
        def record(self, rec): pass
        def record_blocks(self, *a, **k): pass
        def snapshot(self, turn): pass
        def restore(self, turn): pass
        def recall(self, *a, **k): return []
        def recall_ask(self, *a, **k): return []
        def recap_call(self, msgs): return ""
        def gate_call(self, msgs): return None
        def peak_call(self, msgs): return None
        def gate_day(self, *a, **k): pass
        def shadow_layers(self, *a, **k): pass
        def media_era(self, *a, **k): pass
        def grow_jobs(self, *a, **k): return []
        def after_turn(self, *a, **k): pass
        def auditor_json(self, msgs, attempt): return json.loads(json.dumps(PLAN))
        def narrate_stream(self, msgs, turn): return iter(["เธอ", "มองไปรอบ ๆ"])

    cfg = {"recall": False, "primary_model": "", "secondary_model": ""}
    return Stage(root, cfg)


def _why(e: Exception) -> dict:
    tb = traceback.extract_tb(e.__traceback__)
    ours = [f for f in tb if "/web/" in f.filename.replace("\\", "/")] or list(tb)
    f = ours[-1] if ours else None
    at = f"{Path(f.filename).name}:{f.name}" if f else "?"
    return {"sig": f"{type(e).__name__}@{at}", "where": at, "error": f"{type(e).__name__}: {str(e)[:160]}"}


def _put(root: Path, aid: str, place: str):
    from web.v2.scene import write
    fp = root / "Actors" / aid / "where.json"
    if (root / "Actors" / aid / "dead.json").exists():
        return
    write(fp, {"place": place})


def crash(root: Path, who=(), place: str = ""):
    """One rehearsed turn + the pages that read people. None = it plays."""
    try:
        from web.v2 import people as PP, turn as T
        from web.v2.scene import Save, PC
        from . import sheet as SH
        s = Save(root)
        if PC not in s.actors or not s.places:
            return None                                   # nothing to play yet (a world still being built)
        here = place or s.here()
        if place:
            _put(root, PC, place)
        for a in who:
            if a != PC and a in s.actors:
                _put(root, a, here)
        now = int(getattr(_host(root), "abs_min")(_host(root).load_index()) or 0)
        PP.people(root, now, "author")
        for a in list(who) or [PC]:
            if a in s.actors:
                SH.build(root, a, now)
        for ev in T.run_turn(_host(root), LINE):
            pass
        return None
    except Exception as e:
        return _why(e)


def _touched(writes):
    who, places = [], []
    for w in writes:
        m = re.match(r"(Actors|World/places)/([^/]+?)(?:\.json|/)", str(w.get("file") or ""))
        if m:
            box = who if m.group(1) == "Actors" else places
            if m.group(2) not in box:
                box.append(m.group(2))
    return who, places


def _try(db: Path, writes, who, place):
    from .apply import _write_one
    root = _copy(db)
    try:
        for w in writes:
            try:
                _write_one(root, w["file"], w["key"], w.get("value"), by="author")
            except Exception:
                pass                                      # a write that cannot land is guard's to report
        return crash(root, who, place)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def check(db, writes, base=(), sound=None) -> list:
    """`sound` (sift) = {(cast, place): was it unplayable before the batch} — asked once: what sift lays later is already proven."""
    sound = {} if sound is None else sound
    db, writes, base = Path(db), [w for w in writes or [] if str(w.get("file") or "").endswith(".json")], list(base or [])
    if not writes:
        return []
    who, places = _touched(writes)
    passes = [(who[i:i + CAST], "") for i in range(0, min(len(who), CAST * 3), CAST)] or [([], "")]
    passes += [([], p) for p in places[:PLACES]]
    out = []
    for cast, place in passes:
        bad = _try(db, base + writes, cast, place)
        if not bad:
            continue
        k = (tuple(cast), place)
        if k not in sound:
            sound[k] = bool(_try(db, base, cast, place))
        if sound[k]:                                      # it did not play before this batch either
            continue
        files = sorted({w["file"] for w in writes})
        out.append(f"ซ้อมเล่นแล้วเทิร์นล้ม ({bad['error']} · {bad['where']}) — ค่าที่เพิ่งเสนอใน " + ", ".join(files[:6])
                   + " มีรูปที่เกมอ่านไม่ได้ ตรวจชนิดค่าแล้วเสนอใหม่")
    return list(dict.fromkeys(out))


def sift(db, groups: dict, base=()) -> tuple:
    """groups = {id: [write, …]} → ({id: reason} of the ones that stop play, [reasons]). Halves the batch until the
    culprits stand alone, so one bad card never takes the good ones down with it."""
    bad, sound = {}, {}

    def go(ids, laid):
        ws = [w for i in ids for w in groups[i]]
        errs = check(db, ws, laid, sound)
        if not errs:
            return ws
        if len(ids) == 1:
            bad[ids[0]] = errs[0]
            return []
        m = len(ids) // 2
        left = go(ids[:m], laid)
        return left + go(ids[m:], laid + left)

    if groups:
        go(list(groups), list(base or []))
    return bad, list(dict.fromkeys(bad.values()))
