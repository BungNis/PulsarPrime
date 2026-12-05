"""v2 · SHAREKIT ① ล็อกโลก (12-05 · เจ้านาย: "สร้างโลกจนถึงเทิร์นหนึ่งแล้วสั่งล็อกโลก … รีเซ็ททุกอย่างจนเหลือแค่โลก
โลกจะไม่เพี้ยนไปตามตัวละครหรือผู้เล่น").

lock(db)   — freeze the world as it stands NOW into _Durable/WorldLock/ (once per press; a new press replaces it — the
             page asks first). What a lock holds (เคาะ Q1): World/ without World/plot/ · Schedule/ (the world room's
             deadlines) · PP_Page/ (cover, blurb) · the Wingman's between-turn files (todo · onboard · brief · pending ·
             offers · src · the old rooms' chat_*.jsonl) + which run of the thread was the last one before the lock.
             After a lock the world stays editable as before (เคาะ Q2) — the lock is a point to come back to, not a wall.
reset(db)  — "รีเซ็ตเหลือแค่โลก" (เคาะ Q5): everything outside the world goes — the main character, the cast, the plot,
             the playthrough — the world comes back exactly as it was locked, and the Wingman thread is taken back to
             the lock's run (the rounds after it are rewound — the file stays append-only), its between-turn files
             back to the lock's. The cover the author has now stays (W23). One backup first, like every reset button.

World/ and Schedule/ are hardlinked in and out like _Durable/Start/ (every writer there replaces atomically —
tests/atomic_save_test.py), so a lock costs almost no disk. PP_Page/ and the Wingman files are real copies: a cover
is written with write_bytes and the Wingman's files are small.
share.py reads a lock too: "share the world as locked" packs WorldLock/, not the live folders.
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

LOCK_DIR = "WorldLock"
LOCK_META = "worldlock.json"
WING = "_wingman"                                  # inside WorldLock/: the Wingman's between-turn files
_WING_LOGS = ("thread.jsonl", "agent.jsonl")       # the thread itself is append-only — rewound, never copied back
LINKED = ("World", "Schedule")
COPIED = ("PP_Page",)
SKIP_WORLD = ("plot",)                             # World/plot/ is the plot layer (reset_cast.blank_plot), not the world
SAID = "ผู้เขียนกดรีเซ็ตเหลือแค่โลกในเมนู — โลกกลับไปตามที่ล็อกไว้ ตัวละครหลัก ตัวละครทั้งหมด และพล็อตถูกลบแล้ว"


class NoLock(ValueError):
    pass


def root(db) -> Path:
    return Path(db) / "_Durable" / LOCK_DIR


def info(db):
    """The lock's facts for the page, or None when the world was never locked."""
    fp = Path(db) / "_Durable" / LOCK_META
    if not root(db).is_dir() or not fp.is_file():
        return None
    try:
        m = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return None
    return m if isinstance(m, dict) else None


def _dump(fp: Path, obj):
    tmp = fp.with_name(fp.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, fp)


def _ignore_world(top: Path):
    def ig(d, names):
        out = {n for n in names if ".tmp" in n}
        if Path(d) == top:
            out |= {n for n in names if n in SKIP_WORLD}
        return out
    return ig


def _put_tree(src: Path, dst: Path, link: bool, ignore=None):
    import web.app as A
    if not src.is_dir():
        return
    if link:
        shutil.copytree(src, dst, copy_function=A._snap_copy, ignore=ignore or A._snap_ignore_tmp)
    else:
        shutil.copytree(src, dst, ignore=ignore or A._snap_ignore_tmp)


def _places(db) -> int:
    d = Path(db) / "World" / "places"
    return sum(1 for p in d.iterdir() if p.is_dir()) if d.is_dir() else 0


def lock(db) -> dict:
    """→ the new lock's facts. Raises web.app.AuthorTurnInFlight while a play turn or an author edit runs."""
    import web.app as A
    from .wingman import agent as AG
    db = Path(db)
    key = str(db)
    token, _held = A._claim_turn(key)
    if token is None:
        raise A.AuthorTurnInFlight(key)
    try:
        with A.campaign_lock(db):
            dst = root(db)
            tmp = dst.with_name(LOCK_DIR + ".partial")
            shutil.rmtree(tmp, ignore_errors=True)
            tmp.mkdir(parents=True)
            for name in LINKED:
                _put_tree(db / name, tmp / name, True, _ignore_world(db / name) if name == "World" else None)
            for name in COPIED:
                _put_tree(db / name, tmp / name, False)
            w = db / "_Durable" / "wingman"
            (tmp / WING).mkdir()
            if w.is_dir():
                for f in w.iterdir():
                    if f.is_file() and f.name not in _WING_LOGS and ".tmp" not in f.name:
                        shutil.copy2(f, tmp / WING / f.name)
            rows = AG.thread_rows(db)
            meta = {"schema": "v2.worldlock.1", "at": datetime.now().isoformat(timespec="seconds"),
                    "run": rows[-1].get("run") if rows else None, "rounds": len(rows),
                    "seq": A.author_seq_now(db), "places": _places(db)}
            shutil.rmtree(dst, ignore_errors=True)
            os.replace(tmp, dst)                   # appears whole or not at all
            _dump(db / "_Durable" / LOCK_META, meta)
            return meta
    finally:
        A._release_turn(key, token)


def _wing_back(db: Path, meta: dict) -> dict:
    """The thread back to the lock's run · the between-turn files back to the lock's."""
    from .wingman import agent as AG
    w = db / "_Durable" / "wingman"
    rows = AG.thread_rows(db)
    ids = [r.get("run") for r in rows]
    cut = meta.get("run")
    after = ids[ids.index(cut) + 1:] if cut in ids else ([] if cut else ids)
    # a lock run that is no longer in the thread (rewound by hand after the lock) → keep what is there: nothing
    # after a run that is gone can be told apart from what came before it
    if after:
        AG._log(db, {"kind": "rewind", "at": datetime.now().isoformat(timespec="seconds"), "runs": after,
                     "reason": "reset.world"})
    saved = root(db) / WING
    if w.is_dir():
        for f in w.iterdir():
            if f.is_file() and f.name not in _WING_LOGS:
                f.unlink()
    if saved.is_dir():
        w.mkdir(parents=True, exist_ok=True)
        for f in saved.iterdir():
            shutil.copy2(f, w / f.name)
    return {"rounds_back": len(after)}


def reset(db) -> dict:
    """→ what went. Raises NoLock when the world was never locked, web.app.AuthorTurnInFlight while a turn runs."""
    import web.app as A
    from . import reset_cast as RC
    from .wingman import agent as AG
    db = Path(db)
    meta = info(db)
    if not meta:
        raise NoLock("no_lock")
    bk = RC.backup(db, "world")
    played = A.restore_start(db)                    # the playthrough goes the way reset-character takes it (epoch moves)
    if played:
        shutil.rmtree(A.start_root(db), ignore_errors=True)
        (db / A.DURABLE_DIR / A.START_META).unlink(missing_ok=True)
    elif A.all_logged_turns(db):
        A._wipe_play_layer(db)
        A.bump_epoch(db)
    wing = _wing_back(db, meta)
    with A.author_recording(db, op="reset.world"):
        cover = A._cover_take(db)
        for name in LINKED + COPIED:
            shutil.rmtree(db / name, ignore_errors=True)
            _put_tree(root(db) / name, db / name, name in LINKED)
            (db / name).mkdir(parents=True, exist_ok=True)
        (db / "World" / "places").mkdir(parents=True, exist_ok=True)
        A._cover_put(db, cover)
        npc = RC.blank(db, "npc", say=False)      # the world is the lock's → whatever in it named a person goes with them
        pc = RC.blank(db, "pc", say=False)
        plot = RC.blank_plot(db, say=False)
    now = datetime.now().isoformat(timespec="seconds")
    AG._log(db, {"run": "reset_" + datetime.now().strftime("%H%M%S%f"), "at": now, "room": "all", "kind": "reset",
                 "message": "(รีเซ็ตจากเมนู)", "answer": SAID, "tags": ["world"], "cards": [],
                 "trace": [{"type": "answer", "text": SAID}]})
    A.bump_plot_generation(db)
    A.bump_epoch(db)
    return {"played": played, "backup": bk.relative_to(db).as_posix(), "lock": meta, **wing,
            "removed": (npc.get("removed") or []) + (pc.get("removed") or []), "plot_files": len(plot.get("files") or []),
            "names_left": (npc.get("names_left") or []) + (pc.get("names_left") or [])}
