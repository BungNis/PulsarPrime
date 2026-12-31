"""Snapshots, epoch, play baseline, author scope

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import g, jsonify, request
from pathlib import Path
import json
import os
import threading
from web.engine.storage import _atomic_write_json
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ─── Turn snapshots (undo / rewind) ──────────────────────────────────────────
SNAP_DIR = "Snapshots"
SNAP_MAX = 100  # how many turns back the player can rewind — the boss's stated floor, do not lower.
                # A checkpoint is a full VIEW of the campaign but shares storage with the turns
                # before it (hardlinks, see _snap_copy), so the ring costs disk roughly once, not
                # once per turn. Nothing here is ever sent to a model.

# v2 0.5.1 · _Durable/ holds what was made OUTSIDE the story (bench captures now; the author's edit
# log, the epoch and the frozen start later) and so must outlive a rewind: never copied into a
# checkpoint, never wiped by a restore — exactly like Snapshots/ itself. A campaign without the
# folder behaves byte-for-byte as before.
DURABLE_DIR = "_Durable"
SNAP_KEEP_OUT = (SNAP_DIR, DURABLE_DIR)
# Everything that may live in _Durable/ — fixed on purpose (plan 0.5.1): a room that outlives every
# rewind must not become the place things get dropped. Nothing in it is story state, except Start/,
# which is a frozen copy nobody writes. storage_rules_test fails on any other name.
DURABLE_ALLOWED = ("author_log.jsonl", "epoch.json", "start.json", "Start", "Start.partial", "Bench",
                   "pending_turn.json", "branch.json",
                   "WorldLock", "WorldLock.partial", "worldlock.json")   # SHAREKIT ① the locked world (web/v2/worldlock.py)      # v2 3.7: the near-death turn waiting for an answer (plan 0.5.1)

def _snap_root(db: Path) -> Path:
    return db / SNAP_DIR

# v2 0.5.3 · epoch — which timeline a background job was started in. +1 on every restore (undo, a
# failed turn rolling itself back) and every reset-play. A job takes a ticket when it is enqueued and
# may write only while the epoch still matches: after a rewind, a job still running is describing a
# story that no longer exists (the in-memory plot_generation answers the same question for the
# Showrunner alone, and forgets it on restart). Lives in _Durable/ so a restore cannot rewind it.
EPOCH_FILE = "epoch.json"
_CAMP_LOCKS: dict = {}
_CAMP_LOCKS_LOCK = threading.Lock()

def campaign_lock(db) -> "threading.RLock":
    """One re-entrant lock per campaign folder, held by restore_snapshot and bg_write_guard, so a
    rewind can never land between a job's epoch check and its write."""
    with _CAMP_LOCKS_LOCK:
        return _CAMP_LOCKS.setdefault(str(db), threading.RLock())

def read_epoch(db) -> int:
    d = H.load_json(Path(db) / DURABLE_DIR / EPOCH_FILE)
    return int(d.get("epoch", 0) or 0) if isinstance(d, dict) else 0

def bump_epoch(db) -> int:
    with campaign_lock(db):
        n = read_epoch(db) + 1
        _atomic_write_json(Path(db) / DURABLE_DIR / EPOCH_FILE, {"schema": "v2.durable.1", "epoch": n})
        return n

def bg_ticket(db, turn=None) -> dict:
    """Take at enqueue time; hand to bg_write_guard at write time."""
    return {"campaign": Path(db).name, "epoch": read_epoch(db), "turn": turn}

def bg_write_guard(db, ticket: dict, write_fn):
    """Run write_fn() only if no restore/reset happened since the ticket was taken. Otherwise drop
    the write and say so in llm_timing.jsonl (`stale_job_dropped`) — visible, never silent."""
    with campaign_lock(db):
        now = read_epoch(db)
        if now != int((ticket or {}).get("epoch", -1)):
            H.record_call_timing({"tag": "stale_job_dropped", "turn": (ticket or {}).get("turn"),
                                "ticket_epoch": (ticket or {}).get("epoch"), "epoch": now})
            return None
        return write_fn()

def bench_capture_path(db, turn: int):
    """v2 0.2.5 · where to keep what the Narrator was SENT this turn, or None when capture is off.

    The over-invention judge must read the prompt that went out, never the state on disk — a fact on
    disk that was not sent and still came out right was guessed, not known (feedback_measure_what_is_sent).
    On only with BOTH `"bench_capture": true` in Meta.json AND the .test_campaign marker: a capture is
    ~130k ch per turn, so a real campaign must be unable to switch it on by a stray key. Read straight
    off the file, no setdefault — a default written into every Meta is how a flag stops meaning
    anything (pulsarprime_cal_gate)."""
    if db is None:
        return None
    try:
        if not (db / H.TEST_CAMPAIGN_MARKER).exists() or H.load_json(H.campaign_meta_path(db)).get("bench_capture") is not True:
            return None
    except Exception:
        return None
    return db / DURABLE_DIR / "Bench" / f"T{turn}.json"

def bench_capture_write(fp: Path, payload: dict, prose: str):
    """One turn's capture. The retry of a rejected attempt writes again, so the file ends up holding
    the attempt that was kept."""
    try:
        fp.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(fp, {"schema": "v2.bench.1", "model": payload.get("model"),
                                "messages": payload.get("messages") or [], "prose": prose})
    except Exception as e:
        _swallow("bench.capture", e)

def list_snapshots(db: Path) -> list:
    """Turn numbers that currently have a checkpoint, ascending."""
    root = _snap_root(db)
    if not root.exists():
        return []
    return sorted(int(p.name[1:]) for p in root.iterdir()
                  if p.is_dir() and p.name.startswith("T") and p.name[1:].isdigit())

def _snap_ignore_tmp(src, names):
    """copytree `ignore`: an atomic writer's temp (<name>.tmp<pid>.<tid>) is a write in flight, not
    state — a background job (the Tagger of the previous turn) can be mid-write when a checkpoint is
    taken, and since v2 0.5.2 the checkpoint comes first thing in the next turn, so that is not rare."""
    return {n for n in names if ".tmp" in n}

def _snap_copy(src, dst):
    """Put `src` into a checkpoint. Hardlinks when the filesystem allows it, copies when it doesn't.

    A checkpoint is read-only by construction: nothing writes into Snapshots/ except this function,
    and every writer inside a campaign folder replaces atomically (temp + os.replace, see
    engine/storage.py) rather than truncating in place — so a later turn always gets a NEW inode and
    can never reach back through a link to alter a checkpoint that was already taken.

    That invariant is what makes this safe, and it is not self-evident, so it is tested twice:
    tests/atomic_save_test.py refuses any new in-place writer, and tests/snapshot_fidelity_test.py
    group H proves a taken checkpoint stays byte-identical while the live campaign is rewritten.

    The fallback is not decorative — os.link fails with EXDEV/EPERM on FAT32 and exFAT, which is
    exactly where the Windows pack lands when someone runs it from a USB stick. shutil is imported
    inside the except branch on purpose: this module has no top-level shutil (every user imports it
    locally), so naming it here would raise NameError on exactly the filesystems the fallback exists
    for — a bug that no test on ext4 could ever reach."""
    try:
        os.link(src, dst)
    except FileNotFoundError:
        return                                  # replaced/removed between listing and linking — skip it
    except OSError:
        import shutil
        try:
            shutil.copy2(src, dst)
        except FileNotFoundError:
            return


# ─── Derived recall sidecars: rebuilt by trimming, never copied (snapdisk P4, 2026-09-07) ────
# Index/Recall_Index.json is {"turns":[…]} and Index/Recall_Vectors.json is {"vecs":{turn:…}} —
# both are keyed BY TURN and only ever gain this turn's entry, but each is rewritten WHOLE every
# turn. Copying them into the ring therefore stores 100 copies of a file that grows every turn:
# cost O(turns²), and hardlinks cannot help because no two copies are ever identical. Measured
# 2026-09-07 they were 3.583 GB = 80% of everything left after deduplication.
#
# Since they are keyed by turn, the state "as it stood before turn T" is exactly "the entries with
# turn < T" — reconstructible from the LIVE file, so the checkpoint needs to carry nothing.
#
# ⚠️ ONE behavioural difference, deliberate: if the async Tagger attaches tags to an OLD turn's
# entry after turn T has passed, rewinding to T no longer removes those tags. Tags are retrieval
# hints, not story state, so this is accepted — but it is a difference, not zero.
SNAP_DERIVED = ("Recall_Index.json", "Recall_Vectors.json")


def _trim_recall(name: str, data: dict, turn: int) -> dict | None:
    """`data` as it stood before `turn` ran. None → the file should not exist at that point
    (nothing had been indexed yet), which is how a fresh campaign genuinely looked."""
    if name == "Recall_Index.json":
        kept = [e for e in (data.get("turns") or []) if isinstance(e, dict) and e.get("turn", 0) < turn]
        return {**data, "turns": kept} if kept else None
    vecs = {k: v for k, v in (data.get("vecs") or {}).items() if str(k).isdigit() and int(k) < turn}
    return {**data, "vecs": vecs} if vecs else None


def _snap_skip_derived(item: Path):
    """copytree `ignore` that drops the derived sidecars — but ONLY at this Index/ folder itself,
    never at some nested directory that happens to share a filename."""
    root = os.path.abspath(item)
    def _ig(src, names):
        if os.path.abspath(src) != root:
            return set()
        return {n for n in names if n in SNAP_DERIVED}
    return _ig


def snapshot_turn(db: Path, turn: int, keep: int = SNAP_MAX):
    """Full checkpoint of the campaign BEFORE `turn` mutates anything — the undo target. Takes in every state item except the Snapshots folder itself, then prunes to the last `keep` checkpoints (ring buffer).

    Storage is shared with the previous checkpoints (see _snap_copy), which is why the ring can be
    100 turns deep without costing 100 copies: measured 2026-09-07, Snapshots/ was 97.6% of all
    campaign data (12.34 GB) because every turn duplicated the whole campaign — 99.1% of the Build/
    bytes were byte-identical across checkpoints. The VIEW each checkpoint presents is unchanged;
    only the bytes behind it are shared.
    """
    import shutil
    root = _snap_root(db); root.mkdir(parents=True, exist_ok=True)
    dest = root / f"T{turn}"
    if dest.exists():
        shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True, exist_ok=True)
    for item in db.iterdir():
        if item.name in H.SNAP_KEEP_OUT:
            continue
        tgt = dest / item.name
        if item.is_dir():
            _skip = _snap_skip_derived(item) if item.name == "Index" else None
            shutil.copytree(item, tgt, copy_function=_snap_copy,
                            ignore=(lambda d, n, _s=_skip: _snap_ignore_tmp(d, n) | (_s(d, n) if _s else set())))
        elif ".tmp" not in item.name:
            _snap_copy(item, tgt)
    # 10-18 GHOST · the author-log seq this checkpoint already holds — a restore replays only what came after
    # it (by seq, not by after_turn: turn numbers start over after reset-play, an old row's after_turn 17
    # looked "after" a new checkpoint T3 and brought a deleted NPC back as a schema-less shell → every turn 500)
    (root / f"T{turn}.seq").write_text(str(H.author_seq_now(db)), encoding="utf-8")
    # Pruning stays a plain rmtree: it unlinks NAMES, and an inode with links left in other
    # checkpoints survives — so dropping the oldest turn frees only what nothing else still shows.
    for old in H.list_snapshots(db)[:-keep] if keep > 0 else []:
        shutil.rmtree(root / f"T{old}", ignore_errors=True)
        (root / f"T{old}.seq").unlink(missing_ok=True)

def restore_snapshot(db: Path, turn: int) -> bool:
    """Restore the campaign to the checkpoint taken before `turn`, discarding that turn and any later ones — like loading a save. Returns True on success."""
    with campaign_lock(db):                         # v2 0.5.3: no background write lands mid-restore
        from web.v2.canon import ahead as CAH
        opened = CAH.before_rewind(db)                # BUGHUNT 5
        cut = H.snapshot_author_cut(db, turn)         # read BEFORE the restore drops this checkpoint
        ok = H._restore_snapshot_locked(db, turn)
        if ok:
            # v2 0.6.3: the author's edits made after this checkpoint · 10-18 GHOST: "after" = by seq (or, for a
            # checkpoint older than the seq file, by the time it was taken) — never by after_turn
            H.replay_author_log(db, after_seq=cut["seq"]) if cut.get("seq") is not None else \
                H.replay_author_log(db, since_at=cut.get("at"))
            CAH.after_rewind(db, opened)                  # a place opened by an event that is undone waits again
            (Path(db) / DURABLE_DIR / "pending_turn.json").unlink(missing_ok=True)   # v2 3.7: its turn is gone
            H.bump_epoch(db)                          # every job started before this now writes to a dead timeline
        return ok

def _restore_snapshot_locked(db: Path, turn: int) -> bool:
    import shutil
    src = _snap_root(db) / f"T{turn}"
    if not src.is_dir():
        return False
    # Read the derived sidecars off the LIVE campaign before the wipe — they are rebuilt by
    # trimming rather than copied (SNAP_DERIVED). A checkpoint taken before 2026-09-07 still
    # carries its own copies; those win, so old rings keep restoring exactly as they always did.
    rebuild = {n: H.load_json(db / "Index" / n)
               for n in SNAP_DERIVED if not (src / "Index" / n).exists()}
    for item in db.iterdir():                       # wipe current state (keep the Snapshots folder)
        if item.name in H.SNAP_KEEP_OUT:
            continue
        shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
    for item in src.iterdir():                      # copy the checkpoint back
        tgt = db / item.name
        shutil.copytree(item, tgt) if item.is_dir() else shutil.copy2(item, tgt)
    for name, data in rebuild.items():
        fp = db / "Index" / name
        trimmed = _trim_recall(name, data or {}, turn)
        if trimmed is None:
            fp.unlink(missing_ok=True)              # nothing was indexed yet at that point
        else:
            _atomic_write_json(fp, trimmed)         # write-through: restore runs outside a turn
    for t in H.list_snapshots(db):                    # drop this checkpoint and any newer (no redo)
        if t >= turn:
            shutil.rmtree(_snap_root(db) / f"T{t}", ignore_errors=True)
            (_snap_root(db) / f"T{t}.seq").unlink(missing_ok=True)
    return True

# ─── CRASH 12-29 · a turn cut off by the machine (power, a killed server) ─────────────────────
# Python's own `finally` rolls a broken turn back; a dead process has no finally. The save then stood half-way (people lived three
# months, the clock had not moved), nothing said so, and the next line sent took a NEW checkpoint of that half state over the good one.
# While a turn may be writing, Snapshots/running.json names it. A marker nobody alive holds = that turn was cut off.
RUNNING = "running.json"
_running = {}                    # str(db) → the open, locked marker of a turn running in THIS process
_recovered = {}                  # str(db) → what was put back and not told to the player yet

def _hold(fh) -> bool:
    """True = the marker is ours now. The lock dies with its process, so a second server never takes a living turn's marker."""
    try:
        import fcntl
    except ImportError:                              # Windows: no flock — one server per save there, as the port already forces
        return True
    try:
        fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False

def turn_open(db: Path, turn: int, line: str = "") -> None:
    """Called right after the checkpoint of `turn` is complete, before anything of the turn is written."""
    with campaign_lock(db):
        turn_close(db)
        fh = open(_snap_root(db) / RUNNING, "a+", encoding="utf-8")
        if not _hold(fh):
            fh.close()
            return
        _running[str(db)] = fh
        fh.seek(0); fh.truncate()
        json.dump({"turn": int(turn), "line": str(line or "")}, fh, ensure_ascii=False)
        fh.flush(); os.fsync(fh.fileno())

def turn_close(db: Path) -> None:
    """The turn is over: kept, stopped or rolled back."""
    with campaign_lock(db):
        fh = _running.pop(str(db), None)
        if fh is not None:
            fp = _snap_root(db) / RUNNING
            if os.name != "nt":                      # gone while still locked: nobody can take the file that is about to vanish
                fp.unlink(missing_ok=True)
            fh.close()
            fp.unlink(missing_ok=True)               # Windows cannot delete an open file

def recover_turn(db: Path) -> dict | None:
    """Put back the checkpoint of a turn a dead process left half-written → {"turn", "line"} · None = nothing was cut off.
    Safe to die in: the marker goes last, so the next start does it again."""
    if not (_snap_root(db) / RUNNING).is_file():     # every request passes here: one stat, no lock
        return None
    with campaign_lock(db):                          # whoever comes meanwhile waits, and then reads a whole save
        return _recover_locked(db)

def take_recovered(db: Path) -> dict | None:
    """What was put back, told once."""
    return _recovered.pop(str(db), None)

@H.app.before_request
def _recover_first():
    """Before ANY route reads the save: a page fires several requests at once, and one that read a half-restored save
    answered "the story has not begun"."""
    if not request.path.startswith("/api/"):
        return
    try:
        db = H.get_db(H.load_cfg())
        cut = recover_turn(db)
        if cut:
            _recovered[str(db)] = cut
            H.record_call_timing({"tag": "v2_turn_recovered", "turn": cut["turn"]})
    except H.CampaignNotFound:
        g.pop("_pp_campaign", None)                  # not this door's to answer — and the cached None would send the route to the ACTIVE save
    except Exception as e:
        _swallow("turn.recover", e)
        if request.method != "GET":                  # a half-written save may be read, never played on: the next turn's checkpoint would keep the damage
            return {"ok": False, "error": "recover_failed"}, 503

def _recover_locked(db: Path) -> dict | None:
    fp = _snap_root(db) / RUNNING
    if str(db) in _running or not fp.is_file():
        return None
    with open(fp, "a+", encoding="utf-8") as fh:
        if not _hold(fh):
            return None
        fh.seek(0)
        try:
            m = json.loads(fh.read()); turn = int(m["turn"])
        except (ValueError, TypeError, KeyError):
            m = None                                 # died while writing the marker itself: the turn had written nothing yet
        out = None
        if m is not None and int(H.load_index(db).get("current_turn", 0) or 0) <= turn and (_snap_root(db) / f"T{turn}").is_dir():
            if not H.restore_snapshot(db, turn):
                raise RuntimeError(f"checkpoint T{turn} could not be put back")   # the marker stays: tried again on the next request
            H.bump_plot_generation(db)
            out = {"turn": turn, "line": str(m.get("line") or "")}
    fp.unlink(missing_ok=True)
    return out

# ─── Play baseline: pre-game canon backup that powers "reset play" ────────────
# Play mode writes into the SAME canon files the Build tabs author (World/, PC/, NPCs/): vitals
# drain, the worldbook grows, NPCs spawn, the party moves. So "reset the playthrough while keeping
# the world & characters you built" needs a snapshot of that canon taken BEFORE play began — the
# per-turn Snapshots/ ring buffer can't serve as it (it prunes to the last SNAP_MAX turns). We keep
# this baseline outside Snapshots/, capture it once at game begin, and keep it in sync with any
# mid-play edits made through the Build tabs (decision A) so those survive a reset.
PLAY_BASELINE_DIR = "Play_Baseline"
CANON_LAYERS = ("World", "PC", "NPCs")   # the dirs Play mutates → exactly what the baseline guards

def _baseline_root(db: Path) -> Path:
    return db / PLAY_BASELINE_DIR

def baseline_exists(db: Path) -> bool:
    root = _baseline_root(db)
    return root.is_dir() and any((root / layer).exists() for layer in CANON_LAYERS)

def capture_play_baseline(db: Path):
    """Snapshot the authored canon (World/PC/NPCs) as it stands right before play starts. Called once
    at game begin (only when no baseline exists yet). LEGACY since v2 0.6: ▶ now freezes _Durable/Start/
    (capture_start); this remains for campaigns that began before, and for their tests."""
    import shutil
    root = _baseline_root(db); root.mkdir(parents=True, exist_ok=True)
    for layer in CANON_LAYERS:
        src, dst = db / layer, root / layer
        if dst.exists():
            shutil.rmtree(dst, ignore_errors=True)
        if src.exists():
            shutil.copytree(src, dst)

class _AuthorWriteUnreadable(Exception):
    """ไฟล์ปลายทางอ่านไม่ออก — ตอบ 500 ให้คนเห็น (ไม่มีอะไรถูกจดลงล็อก เพราะตัวเขียนไม่สำเร็จ)"""

# ─── v2 0.6 · the author's edits: one door, one log, replayed — never copied ─────────────────────
# v1 kept an author edit alive by running the same writer twice: once on the live campaign, once on
# the Play_Baseline copy (Decision A / statbaseline). That survived a reset and nothing else: an undo
# restored a checkpoint that predated the edit, and every new write path had to remember the second
# call (it took until 2026-09-04 to find the four panels that forgot).
#
# author_write(db, apply_fn) is now the one door. It reads the AUTHOR_SCOPE files, runs the same
# root-parametrised writer on the live campaign, reads them again and appends the difference to
# _Durable/author_log.jsonl as FINAL VALUES at leaf level (idempotent: replaying twice lands the same
# bytes). restore_snapshot replays every line from after the checkpoint; reset-play replays them all.
#
# Order differs from plan 0.6.2 on purpose: the log is written AFTER the writer succeeds, not before
# (with the line removed on failure). Same guarantee — no edit in the log that did not happen — and
# writers that also touch the play layer (a calendar switch syncs live countdown rows) keep doing so
# on the live campaign instead of into a copy that would lose it.
AUTHOR_LOG   = "author_log.jsonl"
AUTHOR_SCOPE = ("World", "PC", "NPCs", "PP_Page", "Meta.json", "Setup_Flags.json")
# 8A · a v2 save keeps its people under Actors/ and its appointments under Schedule/ — not PC/ NPCs/.
# 🩸 With the v1 tuple an edit of Actors/pc/identity.json on a v2 save was never diffed ⇒ never
#    logged ⇒ an undo or a reset-play took it away. v1 saves keep AUTHOR_SCOPE byte for byte.
AUTHOR_SCOPE_V2 = ("World", "Actors", "Schedule", "PP_Page", "Meta.json", "Setup_Flags.json")
AUTHOR_EXTS  = (".json", ".md", ".txt")

def author_scope(root) -> tuple:
    """The top-level names an author edit may touch in this save (contract 8A §5)."""
    return AUTHOR_SCOPE_V2 if H.is_v2_save(root) else AUTHOR_SCOPE

def is_v2_save(db) -> bool:
    """v2 1-i · the one door between the engines: a save written by the v2 test-save maker (or,
    later, by the v2 Wingman) says so in Meta.json. Since phase 2 such a save plays through the v2
    turn (v2_send); routes the v2 turn does not replace yet still answer a clear "not yet" instead of
    feeding it to v1 code it was never shaped for."""
    try:
        return (H.load_json(Path(db) / "Meta.json") or {}).get("engine") == "v2"
    except Exception:
        return False

def _v2_not_yet():
    return jsonify({"ok": False, "error_code": "v2_not_yet",
                    "error": "this save is v2 — the v2 turn is not wired in yet (phase 2)"}), 409
