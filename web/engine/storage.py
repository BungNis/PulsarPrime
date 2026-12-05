"""Storage layer — durable JSON I/O, the per-turn write-set, prompt reads, and small utils.

Bottom-of-the-stack base module (File-Structure Reorg F1): depends only on the stdlib. Every other
engine module + the routes go through load_json / save_json here, so this is extracted first. No
business logic and no imports back into web.app → no cycles.

Behaviour is byte-identical to the former in-app definitions (C2 write-set, S5 atomic+durable writes,
S9 _swallow logging, O2 prompt cache) — this is a pure relocation.
"""
import io
import json
import os
import sys
import threading
from pathlib import Path


def _swallow(tag, exc):
    """Log-and-continue for a deliberately non-fatal failure. Same control flow as `except: pass`
    (the error is still swallowed so one subsystem can't crash the whole turn), but the failure now
    leaves a one-line trace on stderr/.server.log instead of vanishing — turning a 'silent' bug into
    a findable one. Logging itself must never raise."""
    try:
        sys.stderr.write(f"[swallow:{tag}] {type(exc).__name__}: {exc}\n")
        sys.stderr.flush()
    except Exception:
        pass


# ─── Per-turn write-set (Centralization C2 / Stability S6) ───────────────────────────────────────
# Within one turn's apply phase, many apply_*() each load→mutate→save the same World/PC files. That is
# redundant disk I/O and, worse, NOT atomic across the phase: an exception partway leaves state stranded
# half-applied. A thread-local write-set fixes both — saves are batched in memory and flushed atomically
# as a group on success, or dropped entirely on failure (all-or-nothing). It is active ONLY on the
# request thread inside _apply_turn(); background workers (Tagger/reference, other threads) keep their
# own empty thread-local and so write straight to disk exactly as before. Reads consult the write-set so
# read-after-write within the turn is consistent, but a pure read is NOT cached (so no behaviour change
# for code that loads a file without saving it).
_turn_io = threading.local()

def _turn_writeset():
    return getattr(_turn_io, "writeset", None)

def _turn_cache_begin():
    _turn_io.writeset = {}            # str(path) -> data   (pending writes, newest wins)
    _turn_io.paths    = {}            # str(path) -> Path

def _turn_cache_commit():
    """Flush all batched writes to disk atomically (each via the same temp→fsync→replace path)."""
    ws = getattr(_turn_io, "writeset", None) or {}
    for key, data in ws.items():
        _atomic_write_json(_turn_io.paths[key], data)

def _turn_cache_end():
    _turn_io.writeset = None
    _turn_io.paths    = None


def load_json(path: Path):
    ws = _turn_writeset()
    if ws is not None and str(path) in ws:        # read-after-write: see this turn's pending value
        return ws[str(path)]
    if not path.exists() or path.stat().st_size == 0:
        return {}
    with open(path, encoding="utf-8") as f:
        return json.load(f)

def _atomic_write_path(path: Path, write) -> None:
    """THE definition of a durable write here — serialize into a sibling temp via `write(fileobj)`,
    fsync, then os.replace into place. A crash / kill / power loss mid-write can never leave the
    real file half-written or truncated (the old failure mode that bricked a whole campaign on
    load), and a concurrent reader (next turn's recall, background Tagger) never sees a partial
    file. The temp is written first, so if serialization raises the original is left untouched.

    JSON, text and bytes all route through here so their crash guarantees cannot drift apart.

    The os.replace is load-bearing beyond crash safety (snapdisk, 2026-09-07): it makes the target
    a NEW inode, so a snapshot that hardlinks the old one is left untouched. A writer that
    truncates in place would silently rewrite every checkpoint sharing that inode — which is
    exactly what tests/snapshot_fidelity_test.py group H exists to catch."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".tmp{os.getpid()}.{threading.get_ident()}")
    try:
        with open(tmp, "wb") as f:
            write(f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)            # atomic on POSIX: reader sees either the old or the new file
    finally:
        if tmp.exists():                 # write failed before replace → drop the partial temp, keep original
            try: tmp.unlink()
            except OSError: pass


def _atomic_write_json(path: Path, data):
    """Atomic, durable JSON write. Streams through a TextIOWrapper instead of building the whole
    document as one string — Recall_Index.json runs to megabytes on a long campaign and this is the
    hottest write in the app."""
    def _dump(f):
        w = io.TextIOWrapper(f, encoding="utf-8", newline="", write_through=True)
        try:
            json.dump(data, w, ensure_ascii=False, indent=2)
            w.flush()
        finally:
            w.detach()                   # leave the binary file open for _atomic_write_path's fsync
    _atomic_write_path(path, _dump)


def save_text(path: Path, text: str, encoding: str = "utf-8") -> None:
    """Atomic replacement for `Path.write_text` on anything inside a campaign folder."""
    _atomic_write_path(path, lambda f: f.write((text or "").encode(encoding)))


def save_bytes(path: Path, data) -> None:
    """Atomic replacement for `Path.write_bytes` / a werkzeug `file.save()` inside a campaign."""
    _atomic_write_path(path, lambda f: f.write(data))


def save_stream(path: Path, src, chunk: int = 1 << 20) -> None:
    """Atomic write of a file-like source (uploads) without loading it all into memory."""
    def _pump(f):
        while True:
            buf = src.read(chunk)
            if not buf:
                break
            f.write(buf)
    _atomic_write_path(path, _pump)


def save_json(path: Path, data):
    """Persist JSON. Inside a turn's write-set (request thread, _apply_turn) the write is BATCHED and
    flushed atomically as a group at turn end; otherwise it is written through atomically right away.
    ALL state writes go through here."""
    ws = _turn_writeset()
    if ws is not None:
        ws[str(path)] = data             # defer: newest value wins, flushed atomically at _turn_cache_commit()
        _turn_io.paths[str(path)] = path
        return
    _atomic_write_json(path, data)

# Back-compat alias: callers that explicitly asked for atomic sidecar writes (recall index / Tagger /
# reference) share the one implementation — save_json is atomic (and write-set aware), no second path.
save_json_atomic = save_json

def clamp(val, lo=0, hi=100) -> int:
    return int(max(lo, min(hi, val)))


# ─── Prompt reads (Optimization O2: cache by mtime) ──────────────────────────────────────────────
_PROMPT_CACHE: dict = {}     # str(path) -> (mtime_ns, size, text); re-read only when the file changes

def read_prompt(path: Path) -> str:
    """Cached prompt read keyed on (mtime_ns, size). Prompt files are read every turn for
    Auditor/Narrator/Verify but almost never change at runtime; re-reading + .strip() each
    time is wasted disk I/O (O2). The mtime key still picks up live prompt edits during dev
    without a restart — a changed file invalidates its own entry."""
    try:
        st = path.stat()
    except OSError:
        _PROMPT_CACHE.pop(str(path), None)
        return ""
    if st.st_size == 0:
        return ""
    key = str(path)
    cached = _PROMPT_CACHE.get(key)
    if cached and cached[0] == st.st_mtime_ns and cached[1] == st.st_size:
        return cached[2]
    text = path.read_text(encoding="utf-8").strip()
    _PROMPT_CACHE[key] = (st.st_mtime_ns, st.st_size, text)
    return text


# A monolithic Core.txt can be split into a Core/ folder of ordered part files
# (00_*.txt, 10_*.txt, …) so each section is edited on its own. The parts are read
# in filename order, each .strip()ped, and concatenated with '' — byte-identical to
# the old single-line Core.txt when the split kept section boundaries clean.
_PROMPT_DIR_CACHE: dict = {}   # (str(dir), skip) -> (signature, text)

# Part files this release no longer ships, because their rules moved elsewhere. An update that is
# unzipped over an existing install replaces same-named files but CANNOT delete one the new release
# dropped — and this loader reads every *.txt it finds, so a retired part would be concatenated
# alongside its replacement and the model would receive the same rule twice, in two versions, with
# nothing anywhere to flag it. Skipping them by name is what lets "unzip over the top" be a
# complete update with no manual delete step (เจ้านายเคาะ 2026-08-08).
# Identity is <role>/<dir>/<file> so a future part that reuses a retired name somewhere else is not
# caught by accident. ADDITIVE ONLY: add a line when a part file is dropped from the package, never
# remove one, and never delete the user's copy — an unread file costs nothing but a deleted file
# cannot be recovered. tests/retired_parts_test.py fails if a part is dropped without a line here.
_RETIRED_PARTS = frozenset({
    "Narrator/Mature/40_npc_bonds.txt",   # → Narrator/Core/{41_npc_bonds,55_npc_bonds}.txt  2026-07-31
    "Auditor/Mature/40_npc_bonds.txt",    # → Auditor/Core/41_npc_bonds.txt                  2026-07-31
})

def _is_retired_part(d: Path, p: Path) -> bool:
    """True when part file `p` in prompt directory `d` was retired from the package."""
    return f"{d.parent.name}/{d.name}/{p.name}" in _RETIRED_PARTS

def read_prompt_dir(d: Path, skip: frozenset = frozenset()) -> str:
    """Concatenate the ordered *.txt part files in a prompt directory.
    Cached on the combined (name, mtime_ns, size) signature of the parts, so editing
    one part invalidates and re-joins without a restart (same live-edit behavior as
    read_prompt). Retired parts left behind by an over-the-top update are skipped
    (see _RETIRED_PARTS). Returns '' if the directory is absent or empty.

    `skip` drops named part files for THIS call only — a rule whose answer the engine throws away
    under the current settings costs nothing to stop teaching (see core_prompt). It is part of the
    cache key rather than applied after the join, because one directory now has more than one
    correct text: keying on the path alone would hand a caller that skips nothing the shorter
    string it found in the cache, or the reverse, depending only on who asked first."""
    try:
        parts = sorted(p for p in d.iterdir()
                       if p.suffix == ".txt" and p.is_file() and not _is_retired_part(d, p)
                       and p.name not in skip)
    except OSError:
        return ""
    key = (str(d), frozenset(skip))
    try:
        sig = tuple((p.name, (s := p.stat()).st_mtime_ns, s.st_size) for p in parts)
    except OSError:
        _PROMPT_DIR_CACHE.pop(key, None)
        return ""
    cached = _PROMPT_DIR_CACHE.get(key)
    if cached and cached[0] == sig:
        return cached[1]
    text = "".join(p.read_text(encoding="utf-8").strip() for p in parts)
    _PROMPT_DIR_CACHE[key] = (sig, text)
    return text
