"""Routes: campaign list / create / codex / branch / select

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from flask import Response
from flask import jsonify
from flask import request
from pathlib import Path
import json
import queue
import threading
import uuid
from web.engine.storage import _atomic_write_json
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
@H.app.route("/api/campaigns")
def api_campaigns_list():
    import shutil
    cfg     = H.load_cfg()
    root    = H.campaigns_root()
    active  = H.configured_db(cfg)   # the shared pointer itself — "active" is a property of the server,
                                   # not of whoever is asking, so a ?campaign= override must not relabel it
    folders = H.list_campaign_folders(root, active, bool(cfg.get("show_test_campaigns", False)))
    # One shared cache dict for the whole request: read once, filled in on any miss, written back
    # once below. total_b then reuses those very numbers — the second full walk this endpoint used
    # to do (it re-summed every file just to produce total_mb) is gone.
    # CLICKLAG 12-19: the miss walk stays (a campaign never opened yet), but the write-back merges
    # only the names this request measured and has not seen forgotten/rekeyed, under the same lock
    # as the background pp-size walker — so it cannot clobber their newer results.
    with H._CAMPAIGN_SIZE_LOCK:
        cache = H._size_cache_read()
        gens  = {f.name: H._CAMPAIGN_SIZE_GEN.get(f.name, 0) for f in folders}
    before  = dict(cache)
    camps   = [H._campaign_stats(f, active, cache) for f in folders]
    measured = {k: v for k, v in cache.items() if before.get(k) != v}
    with H._CAMPAIGN_SIZE_LOCK:
        fresh = H._size_cache_read()
        for k, v in measured.items():
            if H._CAMPAIGN_SIZE_GEN.get(k, 0) == gens.get(k):
                fresh[k] = v
        if measured:
            H._size_cache_write(fresh)
        cache = fresh
    total_b = sum(int(cache.get(d.name, 0)) for d in folders)
    _, _, free = shutil.disk_usage(str(root))
    return jsonify({
        "campaigns": camps,
        "count":     len(camps),
        "total_mb":  round(total_b / 1024 / 1024, 1),
        "free_gb":   round(free / 1024 / 1024 / 1024, 1),
    })

@H.app.route("/api/campaigns/create", methods=["POST"])
def api_campaigns_create():
    body = request.get_json(force=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"ok":False,"error":"Name required"}), 400
    bad = H.campaign_name_reason(name)
    if bad:
        return jsonify({"ok":False,"error":"Bad name","code":bad}), 400
    ctype  = body.get("campaign_type", "oc")
    ctype  = ctype if ctype in ("oc", "fanfic") else "oc"
    source = (body.get("source") or "").strip()      # fanfic: the source work being played in
    # 10-09 (เจ้านาย: "V1 ตอนนี้ปิดไปเลยไม่ใช้ ทำให้ทั้งแอปเป็นของ V2") — every new campaign is a v2 save, whichever
    # door made it (the menu's create box, an old script): the Wingman's own maker, never v1's _init_campaign.
    from web.v2.wingman import newsave as _ns
    try:
        d = _ns.create(name, ctype, source)
    except _ns.NewSaveError as e:
        if e.code == "exists":
            return jsonify({"ok":False,"error":"Already exists","code":"exists"}), 400
        return jsonify({"ok":False,"error":"Bad name","code":e.code}), 400
    return jsonify({"ok":True, "campaign_type": ctype, "engine": "v2", "name": d.name})

# Codex job registry — lets a running build/deepen be stopped mid-way. Each SSE run mints a token,
# emits it as the first event, and checks the token's Event between characters (run_codex_* already
# poll should_stop). The client hits /api/codex/stop with the token; a dropped connection sets it too.
_codex_jobs = {}                       # token → threading.Event (set == "please stop")
_codex_jobs_lock = threading.Lock()

def _codex_job_start():
    token = uuid.uuid4().hex
    ev = threading.Event()
    with _codex_jobs_lock:
        _codex_jobs[token] = ev
    return token, ev

def _codex_job_end(token):
    with _codex_jobs_lock:
        _codex_jobs.pop(token, None)

@H.app.route("/api/codex/stop", methods=["POST"])
def api_codex_stop():
    """Signal a running Codex build/deepen (by its token) to stop. Cooperative: the loop halts at the
    next character boundary and keeps whatever it has already researched. Idempotent — an unknown or
    finished token is a no-op."""
    body = request.get_json(force=True, silent=True) or {}
    token = (body.get("token") or "").strip()
    with _codex_jobs_lock:
        ev = _codex_jobs.get(token)
    if ev is not None:
        ev.set()
    return jsonify({"ok": True, "stopping": ev is not None})

@H.app.route("/api/codex/build", methods=["POST"])
def api_codex_build():
    """Run the Fanfic Codex research loop on the ACTIVE campaign and stream progress (SSE). The
    heavy work runs in a background thread whose emitted events drain to the client through a
    queue, mirroring api_build_send. The active campaign should be a fanfic campaign; the endpoint
    doesn't hard-require it (the loop is harmless on any campaign) but stamps the source on meta.
    Mints a stop token (first event) so the run can be cancelled mid-way; a dropped client stops it."""
    body = request.get_json(force=True, silent=True) or {}
    source = (body.get("source") or "").strip()
    if not source:
        return jsonify({"error": "source required"}), 400
    cfg = H.load_cfg(); db = H.get_db(cfg); db.mkdir(parents=True, exist_ok=True)
    _, sec = H.get_model_info(cfg)
    # Remember what this campaign researches — and arm the web-lookup switch while we are here.
    # Not a hidden default: naming a source work and pressing Build IS the explicit request for web
    # grounding, and without this the researched canon would be written and then never sent (the
    # prompt block is gated on the same switch), which is a silent trap rather than a safe default.
    H.save_campaign_meta(db, {"source": source, "reference_lookup": True})
    opts = {k: body.get(k) for k in ("density", "depth", "count", "must_include", "rounds",
                                     "entry_point", "timeline")}

    def sse(d):
        return "data: " + json.dumps(d, ensure_ascii=False) + "\n\n"

    token, stop_ev = _codex_job_start()

    def generate():
        evq: "queue.Queue" = queue.Queue()
        done = {}
        def worker():
            try:
                done["report"] = H.run_codex_build(db, source, cfg, sec, opts=opts,
                                                 emit=lambda ev: evq.put(ev),
                                                 should_stop=stop_ev.is_set)
            except Exception as e:
                import traceback; traceback.print_exc()
                done["error"] = f"{type(e).__name__}: {e}"
            finally:
                evq.put(None)                           # sentinel: worker finished
        threading.Thread(target=H.timing_carry(worker, db), daemon=True, name="codex").start()
        try:
            yield sse({"type": "codex", "phase": "start", "source": source, "token": token})
            while True:
                ev = evq.get()
                if ev is None:
                    break
                yield sse(ev)
            if done.get("error"):
                yield sse({"type": "error", "text": done["error"]})
            else:
                yield sse({"type": "codex", "phase": "report", "report": done.get("report", {})})
            yield sse({"type": "done"})
        finally:
            stop_ev.set()          # client gone / stream closed → tell the worker to wind down
            _codex_job_end(token)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

@H.app.route("/api/codex/deepen", methods=["POST"])
def api_codex_deepen():
    """Deepen an EXISTING campaign's cast in place (Phase 5) and stream progress (SSE). Targets the
    NAMED campaign (not necessarily the active one), so it runs from a campaign card. Reuses the
    full-page raw store, so it upgrades characters the old lead-only build left shallow — and skips any
    already deep-researched, making repeated runs progressive. `count` bounds one run (shallowest first)."""
    body = request.get_json(force=True, silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name required"}), 400
    db = H.campaigns_root() / name
    if not db.exists():
        return jsonify({"error": "Not found"}), 404
    cfg = H.load_cfg()
    _, sec = H.get_model_info(cfg)
    opts = {"count": body.get("count")}

    def sse(d):
        return "data: " + json.dumps(d, ensure_ascii=False) + "\n\n"

    token, stop_ev = _codex_job_start()

    def generate():
        evq: "queue.Queue" = queue.Queue()
        done = {}
        def worker():
            try:
                done["report"] = H.run_codex_deepen_existing(db, cfg, sec, opts=opts,
                                                           emit=lambda ev: evq.put(ev),
                                                           should_stop=stop_ev.is_set)
            except Exception as e:
                import traceback; traceback.print_exc()
                done["error"] = f"{type(e).__name__}: {e}"
            finally:
                evq.put(None)
        threading.Thread(target=H.timing_carry(worker, db), daemon=True, name="codex-deepen").start()
        try:
            yield sse({"type": "codex", "phase": "start", "mode": "deepen", "token": token})
            while True:
                ev = evq.get()
                if ev is None:
                    break
                yield sse(ev)
            if done.get("error"):
                yield sse({"type": "error", "text": done["error"]})
            else:
                yield sse({"type": "codex", "phase": "report", "report": done.get("report", {})})
            yield sse({"type": "done"})
        finally:
            stop_ev.set()
            _codex_job_end(token)

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

_codex_probe_cache = {}                # source(lower) → {wiki,aliases,count}; the resolve step is an LLM call
_codex_probe_lock = threading.Lock()

@H.app.route("/api/codex/probe", methods=["POST"])
def api_codex_probe():
    """Preflight for the Create flow (staged research): given a source title, resolve its Fandom wiki and
    report HOW MANY characters that wiki documents — so the player sees the real roster size before
    choosing how many to research. Cached per title. count=0 = no reachable character category (research
    will fall back to model discovery). Read-only: never writes a campaign."""
    body = request.get_json(force=True, silent=True) or {}
    source = (body.get("source") or "").strip()
    if not source:
        return jsonify({"error": "source required"}), 400
    key = source.lower()
    with _codex_probe_lock:
        cached = _codex_probe_cache.get(key)
    if cached:
        return jsonify({"ok": True, "source": source, **cached})
    cfg = H.load_cfg(); _, sec = H.get_model_info(cfg)
    ctx  = H.resolve_source_ctx(source, sec, cfg) or {}
    wiki = ctx.get("fandom_wiki") or ""
    count = 0
    if wiki:
        for cat in H._FANDOM_CHAR_CATS:
            n = len(H._fandom_category_members(wiki, cat, cap=H.CODEX_ALL_MAX))
            if n:
                count = n; break
    res = {"wiki": wiki, "aliases": ctx.get("aliases", []), "count": count}
    with _codex_probe_lock:
        _codex_probe_cache[key] = res
    return jsonify({"ok": True, "source": source, **res})

@H.app.route("/api/campaigns/delete", methods=["POST"])
def api_campaigns_delete():
    import shutil
    name = request.get_json(force=True).get("name","").strip()
    path = H._campaign_path(name)
    if path is None:
        return jsonify({"ok":False,"error":"Bad name"}), 400
    if not path.exists():
        return jsonify({"ok":False,"error":"Not found"}), 404
    if _is_branch_trunk(name):                 # BRANCH 11-13 · the tab bar would lose its anchor
        return jsonify({"ok":False,"code":"has_branches",
                        "error":"แคมเปญนี้มีกิ่งอยู่ — ลบกิ่งก่อนจึงจะลบต้นหลักได้"}), 400
    shutil.rmtree(str(path))
    H.campaign_size_forget(name)
    cfg = H.load_cfg()
    if cfg.get("db_path","") == str(path):
        cfg["db_path"] = ""
        H.save_cfg(cfg)
    return jsonify({"ok":True})

@H.app.route("/api/campaigns/rename", methods=["POST"])
def api_campaigns_rename():
    d    = request.get_json(force=True)
    old  = (d.get("old","")).strip()
    new  = (d.get("new","")).strip()
    old_p, new_p = H._campaign_path(old), H._campaign_path(new)
    if old_p is None or new_p is None: return jsonify({"ok":False,"error":"Bad name"}), 400
    bad = H.campaign_name_reason(new)          # only the NEW name is held to it — the old folder
    if bad:                                  # may predate the guard and must stay renameable
        return jsonify({"ok":False,"error":"Bad name","code":bad}), 400
    if not old_p.exists(): return jsonify({"ok":False,"error":"Not found"}), 404
    if new_p.exists():     return jsonify({"ok":False,"error":"Name taken"}), 400
    old_p.rename(new_p)
    H.campaign_size_rekey(old, new)
    _rekey_branch_tree(old, new)               # BRANCH 11-13 · trunk/parent pointers follow the name
    cfg = H.load_cfg()
    if cfg.get("db_path","") == str(old_p):
        cfg["db_path"] = str(new_p)
        H.save_cfg(cfg)
    return jsonify({"ok":True})

def _unique_copy_name(src_name: str) -> str:
    """A free campaign folder name for a copy of src_name: '<name> (copy)', then '<name> (copy 2)',
    '(copy 3)'… until one is unused. Folder-safe whenever src_name is (adds only spaces/parens), so
    the result stays valid for _campaign_path. The stem is trimmed when needed so the suffix cannot
    push a legally-named campaign over CAMPAIGN_NAME_MAX — the suffix is ours, so blaming the player
    for a name they never typed would be wrong."""
    root = H.campaigns_root()
    def _mk(suffix: str) -> str:
        stem = src_name[:max(1, H.CAMPAIGN_NAME_MAX - len(suffix))].rstrip(". ")
        return f"{stem}{suffix}"
    base = _mk(" (copy)")
    if not (root / base).exists():
        return base
    i = 2
    while (root / _mk(f" (copy {i})")).exists():
        i += 1
    return _mk(f" (copy {i})")

@H.app.route("/api/campaigns/duplicate", methods=["POST"])
def api_campaigns_duplicate():
    """Clone an ENTIRE campaign folder — world, cast, play state, snapshots, cover, baseline: everything —
    into a fresh '<name> (copy)' campaign. The copy is inert: it is NOT made active and the original is
    untouched. Names are folder-safe (guarded by _campaign_path)."""
    import shutil
    name = (request.get_json(force=True) or {}).get("name","").strip()
    src  = H._campaign_path(name)
    if src is None:
        return jsonify({"ok":False,"error":"Bad name"}), 400
    if not src.exists():
        return jsonify({"ok":False,"error":"Not found"}), 404
    new_name = _unique_copy_name(name)
    bad = H.campaign_name_reason(new_name)     # a campaign predating the guard can still be opened
    if bad:                                  # and played — but its copy has to be portable, so it
        return jsonify({"ok":False,          # gets renamed first rather than cloned into the same
                        "error":"Bad name","code":bad}), 400   # unportable name forever
    dst = H._campaign_path(new_name)
    if dst is None or dst.exists():
        return jsonify({"ok":False,"error":"Name taken"}), 400
    shutil.copytree(str(src), str(dst))
    H.campaign_size_copy(name, new_name)
    return jsonify({"ok":True, "name": new_name})

# ─── BRANCH · แตกกิ่งเส้นเรื่อง (2026-11-13) ─────────────────────────────────
# A branch is a REAL campaign folder beside its trunk, seeded from one turn checkpoint of the
# source campaign. Nothing in the engine learns about it: undo, reset-play, the Wingman, the Book
# and recall all work unchanged because a branch IS a campaign. The play screen's tab bar is only
# a view over the `branch` block in each folder's Meta.json.
#
# The fork rule (เจ้านายเคาะ Q1): branching at turn T keeps T — exactly what "rewind to this turn"
# leaves on screen — and the two timelines diverge from T+1. A fork at the newest turn needs no
# checkpoint (the live state already IS "after the last turn"), so it is allowed even at the tip.
#
# Copy semantics: state files are plain copies, never hardlinks. Checkpoints may be hardlinked
# safely, but `_Durable/author_log.jsonl` is append-only IN PLACE — a shared inode would let one
# branch's author edit appear in another's log (and the checkpoint ring is cheap enough at ~200
# files per fork to just copy).
#
# WHERE the identity lives: `_Durable/branch.json`, NOT Meta.json. Meta is story state and a
# checkpoint restores it — the first draft put the branch block there and an undo inside a branch
# silently erased it (caught by B14: the folder stopped being a branch mid-test). `_Durable/` is
# the room both restore_snapshot and restore_start leave alone, exactly like epoch.json.
BRANCH_FILE = "branch.json"

def branch_entry_path(db) -> Path:
    return Path(db) / H.DURABLE_DIR / BRANCH_FILE

def _branch_entry(db) -> dict | None:
    b = H.load_json(branch_entry_path(db))
    if not isinstance(b, dict) or not b.get("root"):
        # pre-durable branches (the first afternoon of this feature) kept it in Meta
        m = H.load_json(H.campaign_meta_path(Path(db)))
        b = m.get("branch") if isinstance(m, dict) else None
    return b if isinstance(b, dict) and b.get("root") else None

def _is_branch_folder(f: Path) -> bool:
    """Cheap-enough "is this a branch?" for the grid: the durable file is the normal answer, but a
    branch made in the first version of this feature has `.branch`/Meta.branch and no durable file
    yet — it must stay hidden (and deletable) exactly like a new one."""
    return branch_entry_path(f).exists() or (f / ".branch").exists() or bool(_branch_entry(f))

def _migrate_branch_entry(db) -> dict | None:
    """Bring a legacy branch's identity into _Durable/ once, then drop the Meta copy. Idempotent;
    never fails a read — the caller already has the entry either way."""
    db = Path(db)
    b = _branch_entry(db)
    if not b:
        return None
    if not branch_entry_path(db).exists():
        b.setdefault("schema", "v2.branch.1")
        b.setdefault("created", datetime.now().isoformat(timespec="seconds"))
        try:
            branch_entry_path(db).parent.mkdir(parents=True, exist_ok=True)
            H.save_json(branch_entry_path(db), b)
        except Exception as e:
            _swallow("branch.migrate", e)
    meta = H.load_json(H.campaign_meta_path(db))
    if isinstance(meta, dict) and "branch" in meta:
        meta.pop("branch", None)
        try:    H.save_json(H.campaign_meta_path(db), meta)
        except Exception as e: _swallow("branch.migrate.meta", e)
    return b

def branch_root_name(db) -> str:
    """The trunk this campaign belongs to — its own name when it is not a branch."""
    b = _branch_entry(db)
    return str(b["root"]) if b else Path(db).name

def _branch_order(root_name: str) -> int:
    n = 0
    root = H.campaigns_root()
    if root.is_dir():
        for f in root.iterdir():
            if f.is_dir():
                b = _branch_entry(f)
                if b and str(b.get("root")) == root_name:
                    n = max(n, int(b.get("order") or 0))
    return n + 1

def _write_branch_meta(dst: Path, *, root_name: str, parent: str, fork_turn: int, order: int):
    """The branch's identity, written into _Durable/ so no undo/reset can take it away."""
    fp = branch_entry_path(dst)
    fp.parent.mkdir(parents=True, exist_ok=True)
    H.save_json(fp, {"schema": "v2.branch.1", "root": root_name, "parent": parent,
                   "fork_turn": int(fork_turn), "order": int(order),
                   "created": datetime.now().isoformat(timespec="seconds")})
    meta = H.load_json(H.campaign_meta_path(dst))
    if isinstance(meta, dict) and "branch" in meta:   # the first draft's home — never both
        meta.pop("branch", None)
        H.save_json(H.campaign_meta_path(dst), meta)

def _unique_branch_name(name: str) -> str:
    """`name`, or `name (2)`, `name (3)`… until free — folder-safe whenever `name` is (the suffix
    is ours, so it is the suffix that gets trimmed to stay under CAMPAIGN_NAME_MAX)."""
    name = (name or "").strip()
    root = H.campaigns_root()
    if not (root / name).exists():
        return name
    def _mk(i: int) -> str:
        suffix = f" ({i})"
        return name[:max(1, H.CAMPAIGN_NAME_MAX - len(suffix))].rstrip(". ") + suffix
    i = 2
    while (root / _mk(i)).exists():
        i += 1
    return _mk(i)

def _copy_state(src: Path, dst: Path):
    """Every state item from a checkpoint (or a live campaign) into a fresh branch folder.
    Snapshots/ and _Durable/ are the caller's own steps; temp files are writes in flight."""
    import shutil
    for item in src.iterdir():
        if item.name in (H.SNAP_DIR, H.DURABLE_DIR) or ".tmp" in item.name:
            continue
        if item.name == "Index":
            # Recall_Index/Recall_Vectors are rebuilt by trimming the LIVE files (SNAP_DERIVED);
            # the checkpoint may carry an old copy, so keep only the non-derived index files here.
            (dst / "Index").mkdir(parents=True, exist_ok=True)
            for f in item.iterdir():
                if f.name in H.SNAP_DERIVED or ".tmp" in f.name:
                    continue
                shutil.copytree(f, dst / "Index" / f.name, copy_function=shutil.copy2) if f.is_dir() \
                    else shutil.copy2(f, dst / "Index" / f.name)
        elif item.is_dir():
            shutil.copytree(item, dst / item.name, copy_function=shutil.copy2)
        else:
            shutil.copy2(item, dst / item.name)

def _copy_recall_trimmed(src_live: Path, dst: Path, turn: int):
    """The recall sidecars as they stood before `turn` — same rule restore_snapshot uses. If the
    live campaign has no such file (a very old save), the checkpoint's own copy, if any, stands."""
    for name in H.SNAP_DERIVED:
        data = H.load_json(src_live / "Index" / name)
        if not data:
            continue
        fp = dst / "Index" / name
        fp.parent.mkdir(parents=True, exist_ok=True)
        trimmed = H._trim_recall(name, data, turn)
        if trimmed is None:
            fp.unlink(missing_ok=True)
        else:
            _atomic_write_json(fp, trimmed)

def create_branch(db, name: str, keep_turn=None) -> dict:
    """Create one branch of `db` at `keep_turn` (default: its newest turn). Pure storage work —
    no model call — and the source campaign is never mutated. Returns the endpoint's payload."""
    import shutil
    db = Path(db)
    name = (name or "").strip()
    bad = H.campaign_name_reason(name)
    if bad:
        return {"ok": False, "error": "Bad name", "code": bad}
    turns = [int(t.get("turn_id", 0) or 0) for t in H.all_logged_turns(db)]
    last = max(turns) if turns else 0
    try:
        keep = int(keep_turn) if keep_turn is not None else last
    except (TypeError, ValueError):
        return {"ok": False, "error": "keep_turn ต้องเป็นเลขเทิร์น", "code": "bad_turn"}
    if keep < 0 or keep > last:
        return {"ok": False, "error": "ไม่มีเทิร์นนี้ในเรื่อง", "code": "bad_turn"}
    # The checkpoint that leaves `keep` as the newest turn is the one taken before the turn
    # after it — the same target /api/undo {keep_turn} restores (10-16 rewindto).
    succ = None
    if keep < last:
        succ = min(t for t in turns if t > keep)
        if succ not in set(H.list_snapshots(db)):
            return {"ok": False, "code": "too_old",
                    "error": f"ย้อนได้ไกลสุด {H.SNAP_MAX} เทิร์น"}
    # Refuse mid-turn: the live state (or a checkpoint being taken) is not a consistent fork point.
    token, _held = H._claim_turn(str(db))
    if token is None:
        return {"ok": False, "code": "turn_in_flight",
                "error": "เทิร์นกำลังทำงานอยู่ — รอให้จบก่อนแล้วค่อยแตกกิ่ง"}
    dst = None
    try:
        with H.campaign_lock(db):
            new_name = _unique_branch_name(name)
            dst = H._campaign_path(new_name)
            if dst is None:
                return {"ok": False, "error": "Bad name", "code": "bad-chars"}
            if dst.exists():
                return {"ok": False, "error": "Name taken", "code": "exists"}
            root_name = branch_root_name(db)
            order = _branch_order(root_name)
            src = (H._snap_root(db) / f"T{succ}") if succ is not None else db
            if not src.is_dir():
                return {"ok": False, "code": "too_old",
                        "error": f"ย้อนได้ไกลสุด {H.SNAP_MAX} เทิร์น"}
            dst.mkdir(parents=True)
            _copy_state(src, dst)
            if succ is not None:
                _copy_recall_trimmed(db, dst, succ)
            # _Durable is made OUTSIDE the story (author canon, the frozen start), so a branch
            # inherits the CURRENT one, not the fork-time one. Bench captures are test-only.
            if (db / H.DURABLE_DIR).is_dir():
                shutil.copytree(db / H.DURABLE_DIR, dst / H.DURABLE_DIR, copy_function=shutil.copy2,
                                ignore=lambda d, names: {n for n in names
                                                         if ".tmp" in n or n == "Bench"})
                (dst / H.DURABLE_DIR / "pending_turn.json").unlink(missing_ok=True)
            # One checkpoint: the first press of undo inside the branch. For a fork at the tip it
            # is the checkpoint of the last turn (state before it); for an older fork it is the
            # fork checkpoint itself, which is already "state after keep".
            snap_turn = succ if succ is not None else last
            snap_src = H._snap_root(db) / f"T{snap_turn}"
            if snap_turn and snap_src.is_dir():
                snap_dst = H._snap_root(dst) / f"T{snap_turn}"
                shutil.copytree(snap_src, snap_dst, copy_function=shutil.copy2)
                seq = H._snap_root(db) / f"T{snap_turn}.seq"
                if seq.exists():
                    shutil.copy2(seq, H._snap_root(dst) / f"T{snap_turn}.seq")
            _write_branch_meta(dst, root_name=root_name, parent=db.name, fork_turn=keep, order=order)
            if (db / H.TEST_CAMPAIGN_MARKER).exists():
                (dst / H.TEST_CAMPAIGN_MARKER).write_text("", encoding="utf-8")
            H.campaign_size_refresh(dst)
            return {"ok": True, "name": new_name, "root": root_name, "fork_turn": keep}
    except Exception as e:
        if dst is not None and dst.exists():        # never leave a half-written campaign behind
            shutil.rmtree(dst, ignore_errors=True)
        return {"ok": False, "code": "create_failed", "error": str(e)}
    finally:
        H._release_turn(str(db), token)

def _rekey_branch_tree(old: str, new: str):
    """A rename must follow the trunk/parent pointers, or the tab bar would list a campaign that
    no longer exists. `old`/`new` are folder names."""
    root = H.campaigns_root()
    if not root.is_dir():
        return
    for f in root.iterdir():
        b = _branch_entry(f) if f.is_dir() else None
        if not b:
            continue
        changed = False
        if str(b.get("root")) == old:
            b["root"] = new; changed = True
        if str(b.get("parent")) == old:
            b["parent"] = new; changed = True
        if changed:
            b.setdefault("schema", "v2.branch.1")
            H.save_json(branch_entry_path(f), b)

def _is_branch_trunk(name: str) -> bool:
    root = H.campaigns_root()
    if not root.is_dir():
        return False
    for f in root.iterdir():
        if not f.is_dir() or f.name == name:
            continue
        b = _branch_entry(f)
        if b and str(b.get("root")) == name:
            return True
    return False

def _reparent_branch_children(old_parent: str, new_parent: str):
    """A deleted branch's children keep their timeline; their parent pointer moves up one level
    (or to the trunk), so the tree never points at a folder that no longer exists."""
    root = H.campaigns_root()
    if not root.is_dir():
        return
    for f in root.iterdir():
        b = _branch_entry(f) if f.is_dir() else None
        if not b or str(b.get("parent")) != old_parent:
            continue
        b["parent"] = new_parent
        b.setdefault("schema", "v2.branch.1")
        H.save_json(branch_entry_path(f), b)

def delete_branch(db, name: str) -> dict:
    """Delete ONE branch of `db`'s tree. The trunk and ordinary campaigns are never deletable from
    here — the endpoint only knows how to remove a folder that says `.branch` and belongs to this
    trunk. A branch's own children survive with their parent moved up; their story is theirs."""
    import shutil
    name = (name or "").strip()
    target = H._campaign_path(name)
    if target is None:
        return {"ok": False, "error": "Bad name", "code": "bad-name"}
    if not target.is_dir():
        return {"ok": False, "error": "Not found", "code": "not_found"}
    entry = _branch_entry(target)
    if not entry:
        return {"ok": False, "code": "not_a_branch",
                "error": "ลบได้เฉพาะกิ่ง — ต้นหลักลบจากเมนูหลัก"}
    root_name = branch_root_name(db)
    if str(entry.get("root")) != root_name:
        return {"ok": False, "code": "wrong_tree",
                "error": "กิ่งนี้ไม่ได้อยู่ในต้นไม้ของแคมเปญนี้"}
    token, _held = H._claim_turn(str(target))
    if token is None:
        return {"ok": False, "code": "turn_in_flight",
                "error": "กิ่งนี้กำลังเล่นอยู่ — รอเทิร์นให้จบก่อน"}
    try:
        with H.campaign_lock(target):
            parent = str(entry.get("parent") or root_name)
            shutil.rmtree(target)
            H.campaign_size_forget(name)
            _reparent_branch_children(name, parent)
            cfg = H.load_cfg()
            if cfg.get("db_path", "") == str(target):
                cfg["db_path"] = str(H.campaigns_root() / root_name) if (H.campaigns_root() / root_name).is_dir() else ""
                H.save_cfg(cfg)
        return {"ok": True, "name": name, "root": root_name}
    finally:
        H._release_turn(str(target), token)

@H.app.route("/api/branches")
def api_branches():
    """The tab bar's data: this campaign's trunk first, then every branch of it in creation order."""
    db = H.get_db(H.load_cfg())
    root_name = branch_root_name(db)
    root_dir = H.campaigns_root() / root_name
    tabs = []
    if root_dir.is_dir():
        tabs.append({"name": root_name, "root": True, "fork_turn": None,
                     "active": root_dir.resolve() == db.resolve()})
    branches = []
    root = H.campaigns_root()
    if root.is_dir():
        for f in root.iterdir():
            b = _branch_entry(f) if f.is_dir() else None
            if b and str(b.get("root")) == root_name:
                _migrate_branch_entry(f)          # legacy Meta.branch → _Durable, once
                b = _branch_entry(f) or b
                branches.append((int(b.get("order") or 0), str(b.get("created") or ""), f))
    for _order, _created, f in sorted(branches, key=lambda x: (x[0], x[1], x[2].name)):
        b = _branch_entry(f)
        tabs.append({"name": f.name, "root": False, "fork_turn": b.get("fork_turn"),
                     "active": f.resolve() == db.resolve()})
    if not root_dir.is_dir() and tabs:   # the trunk is gone: the oldest branch anchors the tree
        tabs[0]["root"] = True
    return jsonify({"ok": True, "root": root_name, "active": db.name, "tabs": tabs})

@H.app.route("/api/branch/create", methods=["POST"])
def api_branch_create():
    body = request.get_json(silent=True) or {}
    res = create_branch(H.get_db(H.load_cfg()), body.get("name"), body.get("keep_turn"))
    if res.get("ok"):
        return jsonify(res)
    return jsonify(res), (409 if res.get("code") == "turn_in_flight" else 400)

@H.app.route("/api/branch/delete", methods=["POST"])
def api_branch_delete():
    body = request.get_json(silent=True) or {}
    res = delete_branch(H.get_db(H.load_cfg()), body.get("name"))
    if res.get("ok"):
        return jsonify(res)
    return jsonify(res), (409 if res.get("code") == "turn_in_flight" else 400)

@H.app.route("/api/campaigns/select", methods=["POST"])
def api_campaigns_select():
    name = request.get_json(force=True).get("name","").strip()
    if name:
        path = H._campaign_path(name)
        if path is None:
            return jsonify({"ok":False,"error":"Bad name"}), 400
        if not path.is_dir():                  # a misspelled name used to point the whole server at a
            return jsonify({"ok":False,        # folder that doesn't exist, which the next write then
                            "error": f"campaign not found: {name}",   # created as a blank campaign
                            "code": "campaign_not_found"}), 404
    cfg  = H.load_cfg()
    cfg["db_path"] = str(H.campaigns_root() / name) if name else ""
    H.save_cfg(cfg)
    # CLICKLAG 12-19 · do NOT walk the folder here: the endpoint answers now and the walk runs in
    # a pp-size daemon thread (campaign_size_start). The campaign page may therefore show the
    # previously remembered size once; the fresh number lands in the cache for the next read.
    if name and path is not None:
        H.campaign_size_start(path)
    return jsonify({"ok":True})
