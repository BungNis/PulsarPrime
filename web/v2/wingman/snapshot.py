"""WINGCLAUDE W4 (12-16) · snapshots before a confirmed write, restore when a save breaks.

take(db, tag="confirm") copies World/Actors/Plot/Schedule/PP_Page + Meta.json + Setup_Flags.json into
_Durable/wingman/snapshots/<timestamp>_<tag>/ and keeps the newest 5. restore(db, name=None) puts the newest
(or the named) snapshot back. _Durable (cards, thread, sessions, snapshots) is never touched.
"""
import shutil
from datetime import datetime
from pathlib import Path

SNAP = ("_Durable", "wingman", "snapshots")
DIRS = ("World", "Actors", "Plot", "Schedule", "PP_Page")
FILES = ("Meta.json", "Setup_Flags.json")
KEEP = 5


def snap_root(db) -> Path:
    return Path(db).joinpath(*SNAP)


def list_snapshots(db) -> list:
    root = snap_root(db)
    if not root.is_dir():
        return []
    return sorted(p.name for p in root.iterdir() if p.is_dir())


def take(db, tag="confirm", keep=KEEP) -> str:
    db = Path(db)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    dest = snap_root(db) / f"{ts}_{tag}"
    dest.mkdir(parents=True, exist_ok=True)
    for top in DIRS:
        src = db / top
        if src.is_dir():
            shutil.copytree(src, dest / top, ignore=shutil.ignore_patterns("*.bak*", "*.tmp"))
    for f in FILES:
        src = db / f
        if src.is_file():
            shutil.copy2(src, dest / f)
    # keep the newest `keep`
    rows = sorted(p for p in snap_root(db).iterdir() if p.is_dir())
    for old in rows[:-keep]:
        shutil.rmtree(old, ignore_errors=True)
    return dest.name


def restore(db, name=None) -> dict:
    """Put a snapshot back. No name = the newest. Returns {"ok", "restored"|"errors", "snapshots"}."""
    db = Path(db)
    root = snap_root(db)
    names = list_snapshots(db)
    if not names:
        return {"ok": False, "error": "no_snapshot", "snapshots": []}
    if name is None:
        name = names[-1]
    src = root / str(name)
    if not src.is_dir():
        return {"ok": False, "error": "unknown_snapshot", "snapshots": names}
    try:
        for top in DIRS:
            cur = db / top
            if cur.is_dir():
                shutil.rmtree(cur)
            if (src / top).is_dir():
                shutil.copytree(src / top, cur)
        for f in FILES:
            dst = db / f
            if (src / f).is_file():
                shutil.copy2(src / f, dst)
            else:
                dst.unlink(missing_ok=True)
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "snapshots": names}
    return {"ok": True, "restored": name, "snapshots": list_snapshots(db)}
