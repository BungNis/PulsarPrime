"""Routes: reset, world lock, share, import, health

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from flask import Response
from flask import jsonify
from flask import request
from pathlib import Path
import json
import requests as http
import time
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ════════════════════════════════════════════════════════════════════════════
#  §30 · RESET · SHARE · IMPORT · HEALTH CHECK
#       รีเซ็ต · แชร์/นำเข้าแคมเปญ · เช็คสุขภาพการต่อโมเดล
# ════════════════════════════════════════════════════════════════════════════
@H.app.route("/api/campaigns/reset", methods=["POST"])
def api_campaigns_reset():
    import shutil
    name = request.get_json(force=True).get("name","").strip()
    path = H.campaigns_root() / name
    if not path.exists():
        return jsonify({"ok":False,"error":"Not found"}), 404
    if H.is_v2_save(path):                             # R1 12-04 (เคาะ Q3) · _init_campaign lays out a v1 save — on a v2 save
        return jsonify({"ok": False, "error": "v1_only"}), 400   # this would leave a half-v1 folder; no button calls it
    cover = H._cover_take(path)                        # W23 10-13 · the cover stays (เจ้านาย 10-13: "แก้ให้ด้วย")
    for item in list(path.iterdir()):
        if item.name == H.TEST_CAMPAIGN_MARKER:        # keep the hide-marker so a soak reset stays hidden (F4)
            continue
        shutil.rmtree(str(item)) if item.is_dir() else item.unlink()
    H._init_campaign(path)
    H._cover_put(path, cover)
    return jsonify({"ok":True})

@H.app.route("/api/campaigns/reset-play", methods=["POST"])
def api_campaigns_reset_play():
    """Reset a campaign's PLAYTHROUGH while KEEPING the world & characters the author built. If a
    pre-game baseline exists, canon (World/PC/NPCs) is rolled back to how it stood before play began —
    so play-spawned NPCs/lore and drained vitals are undone; otherwise (legacy campaign with no
    baseline) it's a best-effort reset that can't fully restore canon. Either way the play layer
    (transcript, recall index, undo ring, arcs, event/turn ledgers) is wiped and the session flags go
    back to 'ready to play'. Targets the named campaign, not necessarily the active one. See A/B/C.

    The Wingman co-builder threads are KEPT. They are only orphaned when the layer they describe is
    blanked (that is reset-character's job); here the canon they built is restored intact, so wiping
    them would delete authoring work the button itself promises to preserve."""
    name = (request.get_json(force=True, silent=True) or {}).get("name", "").strip()
    if not name:
        return jsonify({"ok": False, "error": "no name"}), 400
    db = H.campaigns_root() / name
    if not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if H.is_v2_save(db):                            # 10-18 · the playthrough it wipes is kept once (_Durable/reset_backup/)
        from web.v2 import reset_cast as _rc
        _rc.backup(db, "play", slot="reset_backup_play")
    if H.restore_start(db):                         # v2 0.6.4 way ก: frozen start + author log (epoch moves inside)
        H.bump_plot_generation(db)
        return jsonify({"ok": True, "baseline": True, "start": True})
    had_baseline = H.restore_play_baseline(db)     # legacy (began before v2): canon ← pre-game baseline
    if not had_baseline:
        H._reset_vitals_besteffort(db)             # legacy: no baseline → best-effort vitals/state reset
    H._wipe_play_layer(db)                          # Build/ is deliberately NOT touched — see the docstring
    H.replay_author_log(db)                         # v2 0.6: every author edit logged since → back on top
    H.bump_plot_generation(db)                      # any in-flight Showrunner plan is about a story that no longer exists
    H.bump_epoch(db)                                # v2 0.5.3: …and so is every other background job
    flags = H.load_flags(db)                        # back to 'ready to play' — keep readiness + setup payloads
    for k in ("game_started", "game_paused", "start_created", "worldbook_compiled"):
        flags[k] = False
    H.save_flags(db, flags)
    return jsonify({"ok": True, "baseline": had_baseline})

@H.app.route("/api/campaigns/reset-character", methods=["POST"])
def api_campaigns_reset_character():
    """Targeted reset from the campaign menu: empty ONE character category to a blank slate so the author
    can rebuild it, while the OTHER canon (World + the untouched character layer) is kept. scope='pc'
    clears the Main Character (PC/), scope='npc' clears the whole cast (NPCs/). The same layer is also
    blanked in the Play_Baseline so a later 'reset play' won't resurrect the old content (legacy saves);
    since v2 0.6 the whole reset is also one author edit, so a frozen Start/ + author-log replay removes
    the same layer again on reset-play. Because a blanked PC/cast leaves
    the transcript referencing characters that no longer exist, the play layer is wiped too and the
    campaign returns to a 'ready to build/play' state. Targets the named campaign, not necessarily the
    active one. See reset-play for the full-canon variant."""
    body  = request.get_json(force=True, silent=True) or {}
    name  = (body.get("name") or "").strip()
    scope = (body.get("scope") or "").strip()
    if not name:
        return jsonify({"ok": False, "error": "no name"}), 400
    if scope not in ("pc", "npc"):
        return jsonify({"ok": False, "error": "bad scope"}), 400
    db = H.campaigns_root() / name
    if not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if H.is_v2_save(db):
        return _reset_character_v2(db, scope)
    with H.author_recording(db, op="reset.character"):   # was @author_endpoint — v2 needs its rollback OUTSIDE the block
        return _reset_character_v1(db, scope)

@H.app.route("/api/campaigns/reset-plot", methods=["POST"])
def api_campaigns_reset_plot():
    """RSET 10-13 · the menu's "reset plot" (เจ้านาย: "เพิ่มปุ่มรีเซ็ตพล็อต"): the plot the author built goes — arcs,
    premise, beats, their schedule cards, the plot room — while the world, the people and the cover stay. Same lane as
    reset-character v2: one backup → a played save goes back to ▶ and Start is dropped (a later reset-play must not bring
    the old plot back from the frozen copy) → the removal inside ONE author block. v2 saves only (v1 has no plot layer)."""
    import shutil
    from web.v2 import reset_cast as _rc
    name = ((request.get_json(force=True, silent=True) or {}).get("name") or "").strip()
    if not name:
        return jsonify({"ok": False, "error": "no name"}), 400
    db = H.campaigns_root() / name
    if not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "v2_only"}), 400
    bk = _rc.backup(db, "plot")
    played = H.restore_start(db)
    if played:
        shutil.rmtree(H.start_root(db), ignore_errors=True)
        (Path(db) / H.DURABLE_DIR / H.START_META).unlink(missing_ok=True)
    elif H.all_logged_turns(db):
        H._wipe_play_layer(db)
        H.bump_epoch(db)
    with H.author_recording(db, op="reset.plot"):
        out = _rc.blank_plot(db)
    H.bump_plot_generation(db)
    return jsonify({"ok": True, "engine": "v2", "played": played, "backup": bk.relative_to(db).as_posix(), **out})

def _reset_character_v2(db: Path, scope: str):
    """10-10 · a v2 save keeps its people in Actors/, not PC/ NPCs/ — the v1 body below blanked folders v2 never reads
    and said ok (เจ้านาย: "ปุ่มรีเซ็ทตัวละครหลัก และตัวละครไม่ทำงาน"). Here: one backup → a played save goes back to
    ▶ (Start + the author log, as reset-play does) and Start is dropped, so the next ▶ freezes the NEW cast — kept, a
    later reset-play would bring the old one back → the layer removed inside ONE author block (logged like any edit)."""
    import shutil
    from web.v2 import reset_cast as _rc
    bk = _rc.backup(db, scope)
    played = H.restore_start(db)                    # epoch moves inside
    if played:
        shutil.rmtree(H.start_root(db), ignore_errors=True)
        (Path(db) / H.DURABLE_DIR / H.START_META).unlink(missing_ok=True)
    elif H.all_logged_turns(db):                    # played before Start existed — no frozen start to go back to
        H._wipe_play_layer(db)
        H.bump_epoch(db)
    with H.author_recording(db, op="reset.character", extra={"scope": scope}):
        out = _rc.blank(db, scope)
    H.bump_plot_generation(db)                      # an in-flight Showrunner plan is about the old cast
    return jsonify({"ok": True, "engine": "v2", "played": played, "backup": bk.relative_to(db).as_posix(), **out})

# ─── SHAREKIT ① world lock: freeze the world, come back to it with everything else gone (web/v2/worldlock.py) ───
@H.app.route("/api/campaigns/world-lock")
def api_world_lock_info():
    db = H._campaign_path(request.args.get("name", ""))
    if db is None or not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    from web.v2 import worldlock as _wl
    return jsonify({"ok": True, "lock": _wl.info(db)})

@H.app.route("/api/campaigns/world-lock", methods=["POST"])
def api_world_lock():
    db = H._campaign_path(((request.get_json(force=True, silent=True) or {}).get("name") or "").strip())
    if db is None or not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "v2_only"}), 400
    from web.v2 import worldlock as _wl
    try:
        return jsonify({"ok": True, "lock": _wl.lock(db)})
    except H.AuthorTurnInFlight:
        return jsonify({"ok": False, "error": "turn_in_flight"}), 409

@H.app.route("/api/campaigns/reset-world", methods=["POST"])
def api_campaigns_reset_world():
    """SHAREKIT ① · the menu's "reset to the world": the world back as it was locked, everyone and the plot and the
    playthrough gone, the Wingman thread back to the lock's run. v2 saves with a lock only."""
    db = H._campaign_path(((request.get_json(force=True, silent=True) or {}).get("name") or "").strip())
    if db is None or not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if not H.is_v2_save(db):
        return jsonify({"ok": False, "error": "v2_only"}), 400
    from web.v2 import worldlock as _wl
    try:
        out = _wl.reset(db)
    except _wl.NoLock:
        return jsonify({"ok": False, "error": "no_lock"}), 400
    except H.AuthorTurnInFlight:
        return jsonify({"ok": False, "error": "turn_in_flight"}), 409
    return jsonify({"ok": True, "engine": "v2", **out})

def _reset_character_v1(db: Path, scope: str):
    layer = "PC" if scope == "pc" else "NPCs"
    blank = H._blank_pc_layer if scope == "pc" else H._blank_npc_layer
    blank(db)                                     # empty the live layer
    if H.baseline_exists(db):                       # keep the baseline in step so reset-play can't undo this
        blank(H._baseline_root(db))
    H._wipe_play_layer(db)                          # transcript/recall/arcs/undo → gone (canon layer now blank)
    H.bump_plot_generation(db)                      # …and the background planner must not write the old one back
    H._wipe_build_mode(db, "maincharacter" if scope == "pc" else "character")   # …and the Wingman thread that
                                                  # built this layer, so no orphan chat about the blanked PC/cast
    flags = H.load_flags(db)
    for k in ("game_started", "game_paused", "start_created", "worldbook_compiled"):
        flags[k] = False
    if scope == "pc":                             # a blank PC must be re-authored before play can begin
        flags["pc_created"] = False
    H.save_flags(db, flags)
    return jsonify({"ok": True, "scope": scope})

# ─── Share bundles: pack a campaign into one .ppcamp file, import one back ───────
# "Share" packages a campaign into a SINGLE portable file a friend can import and play.
# The bundle is a plain zip (named .ppcamp) holding a manifest plus the selected slices of
# the campaign folder — so it stays inspectable, survives being mailed around, and carries
# cover images as real files instead of base64.
#
# What ships is opt-in per part (the Share page's checkboxes):
#   world → World/          worldbook, geography/politics/economy/tech/history/laws, fanfic spine
#   npcs  → NPCs/           the whole cast
#   pc    → PC/             the main character
#   page  → PP_Page/        cover image, opening scene, author blurbs
#   play  → Index/ Events/ Plot/ Play_Baseline/   the playthrough (transcript, ledgers, arcs)
# Meta.json + Setup_Flags.json always ride along (campaign identity + readiness), with the
# flags rewritten to match what was ACTUALLY included — otherwise the receiver could land in
# a campaign that claims to be mid-game with no transcript, or "world ready" with no world.
#
# Never shipped, whatever is ticked: Build/ (author-side build chat + its snapshot ring — 31MB
# on a big campaign), Snapshots/ (per-turn undo ring), World/Raw_Sources/ (deep-research raw
# pages: tens of MB and re-fetchable any time with "ค้นลึกเพิ่ม"), and the .test_campaign marker.
SHARE_EXT         = ".ppcamp"
SHARE_FORMAT      = 1                        # bump only on a breaking bundle-layout change
SHARE_PARTS       = ("world", "npcs", "pc", "page", "play")
SHARE_PREFIX      = "campaign/"              # every campaign file sits under this zip folder
SHARE_MANIFEST    = "manifest.json"
SHARE_MAX_BYTES   = 300 * 1024 * 1024        # import ceiling, uncompressed (zip-bomb guard)
SHARE_MAX_MEMBERS = 40000                    # ~459 NPCs + world + play is well under this

_SHARE_DIR_PART = {"World": "world", "NPCs": "npcs", "PC": "pc", "PP_Page": "page",
                   "Index": "play", "Events": "play", "Plot": "play", "Play_Baseline": "play"}
_SHARE_CORE_FILES = ("Meta.json", "Setup_Flags.json")

def _share_part_for(rel: str):
    """Which share part a campaign-relative path belongs to, or None if it never ships. Path-based
    so export (what to pack) and import (what to accept) answer from the SAME rule — a hostile or
    corrupt bundle can only ever write inside these subtrees, never into Build/ or outside."""
    parts = [p for p in str(rel).replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return None
    head = parts[0]
    if len(parts) == 1:                                   # loose file at the campaign root
        return "core" if head in _SHARE_CORE_FILES else None
    if head == "World" and parts[1] == "Raw_Sources":     # research dumps: heavy + re-fetchable
        return None
    if head == "NPCs" and parts[-1] == "Bond.json":       # shared history with the ORIGINAL player's PC —
        return None                                       # the recipient plays their own character
    # (Story_Summary.json needs no rule here: it lives under Index/, i.e. the 'play' part, so it
    #  ships only when the author deliberately includes their playthrough.)
    return _SHARE_DIR_PART.get(head)

def _share_scan(db: Path) -> dict:
    """Walk the campaign once → {part: [(relpath, size), …]} for every file that may ship."""
    out = {p: [] for p in SHARE_PARTS}
    out["core"] = []
    for f in db.rglob("*"):
        if f.is_symlink() or not f.is_file():             # symlink check FIRST (is_file follows links)
            continue
        rel  = f.relative_to(db).as_posix()
        part = _share_part_for(rel)
        if part:
            out[part].append((rel, f.stat().st_size))
    return out

def _share_flags(db: Path, parts: set) -> dict:
    """The receiver's Setup_Flags. Readiness that claims a layer the bundle does NOT carry would
    strand them (Play resuming a game with no transcript, or refusing to build a world it thinks
    already exists), so every flag is cleared unless its layer is in the bundle."""
    f = H.load_flags(db)
    if "play" not in parts:
        f["game_started"] = f["game_paused"] = False
    if "world" not in parts:
        f["world_created"] = False; f["world_data"] = {}; f["worldbook_compiled"] = False
    if "pc" not in parts:
        f["pc_created"]    = False; f["pc_data"]    = {}
    if "page" not in parts:                               # the opening scene lives in PP_Page/
        f["start_created"] = False; f["start_data"] = {}
    return f

def _share_counts(db: Path, parts: set) -> dict:
    """Human-facing tallies for the manifest + the Share page ("459 characters", "12 turns")."""
    c = {}
    if "npcs" in parts and (db / "NPCs").is_dir():
        c["npcs"] = sum(1 for d in (db / "NPCs").iterdir() if d.is_dir())
    if "world" in parts:
        wb = H.load_json(db / "World" / "00_Worldbook.json")
        c["worldbook"] = len(wb.get("entries", []) if isinstance(wb, dict) else [])
        tl = H.load_timeline(db)
        if tl.get("events"):
            c["timeline"] = len(tl["events"])
    if "play" in parts:
        c["turns"] = H.load_json(db / "Index" / "Turn_Index.json").get("current_turn", 0)
    return c

def share_preview(db: Path) -> dict:
    """What each checkbox would cost, without building anything — drives the Share page's
    per-part size labels and the running total."""
    scan  = _share_scan(db)
    meta  = H.load_campaign_meta(db)
    return {
        "name":          db.name,
        "campaign_type": meta.get("campaign_type", "oc"),
        "source":        meta.get("source", ""),
        "has_cover":     bool(H._pp_cover_name(db)),
        "parts": {p: {"files": len(v), "bytes": sum(s for _, s in v)} for p, v in scan.items()},
        "counts": _share_counts(db, set(SHARE_PARTS)),
    }

def build_share_bundle(db: Path, parts, note: str = "") -> tuple:
    """Pack the selected parts into a .ppcamp bundle in memory → (bytes, manifest)."""
    import io, zipfile
    sel   = {p for p in (parts or []) if p in SHARE_PARTS}
    scan  = _share_scan(db)
    meta  = H.load_campaign_meta(db)
    files = [(rel, sz) for p in sorted(sel) for rel, sz in scan[p]]
    manifest = {
        "format":  SHARE_FORMAT,
        "app":     "PulsarPrime",
        "created": datetime.now().isoformat(timespec="seconds"),
        "campaign": {"name": db.name,
                     "campaign_type": meta.get("campaign_type", "oc"),
                     "source":        meta.get("source", "")},
        "parts":   [p for p in SHARE_PARTS if p in sel],   # stable order, not set order
        "note":    (note or "").strip()[:2000],
        "files":   len(files) + len(_SHARE_CORE_FILES),
        "bytes":   sum(sz for _, sz in files),
        "counts":  _share_counts(db, sel),
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr(SHARE_MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr(SHARE_PREFIX + "Meta.json",
                   json.dumps(meta, ensure_ascii=False, indent=2))
        z.writestr(SHARE_PREFIX + "Setup_Flags.json",     # rewritten to match what shipped
                   json.dumps(_share_flags(db, sel), ensure_ascii=False, indent=2))
        for rel, _sz in files:
            z.write(str(db / rel), SHARE_PREFIX + rel)
    return buf.getvalue(), manifest

def _share_folder_name(raw: str) -> str:
    """A campaign name from an untrusted manifest → a safe folder name (the bundle author picked
    it, not us, so this SANITIZES rather than rejects — unlike create/rename, where the player is
    right there and gets told what's wrong). Shares _WIN_FORBIDDEN with campaign_name_reason() so
    the two can never disagree about what a portable name is; the result always passes it."""
    name = "".join(ch for ch in (raw or "")
                   if ch.isprintable() and ch not in H._WIN_FORBIDDEN).strip().strip(". ")
    name = name[:H.CAMPAIGN_NAME_MAX].rstrip(". ")     # truncation can expose a new trailing dot
    if not name or name.split(".")[0].upper() in H._WIN_RESERVED:
        return "Shared campaign"
    return name

def _unique_import_name(base: str) -> str:
    """A free folder name for an imported campaign: '<name>', then '<name> (2)', '(3)'… — an
    import must never overwrite a campaign the player already has. Like _unique_copy_name, the
    stem is trimmed so our own suffix cannot push the name past CAMPAIGN_NAME_MAX."""
    root = H.campaigns_root()
    if not (root / base).exists():
        return base
    def _mk(i: int) -> str:
        suffix = f" ({i})"
        return f"{base[:max(1, H.CAMPAIGN_NAME_MAX - len(suffix))].rstrip('. ')}{suffix}"
    i = 2
    while (root / _mk(i)).exists():
        i += 1
    return _mk(i)

def install_share_bundle(data: bytes, rename: str = "") -> dict:
    """Validate a .ppcamp bundle and install it as a NEW campaign (never overwrites an existing
    one). Raises ValueError with a short machine code the UI translates. Every member is checked
    BEFORE anything touches disk, and a failure part-way through removes the half-written folder."""
    import io, zipfile, shutil, stat as _stat
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise ValueError("not-a-bundle")
    infos = z.infolist()
    if len(infos) > H.SHARE_MAX_MEMBERS:
        raise ValueError("too-many-files")
    if sum(i.file_size for i in infos) > H.SHARE_MAX_BYTES:       # uncompressed size → zip-bomb guard
        raise ValueError("too-big")
    try:
        manifest = json.loads(z.read(SHARE_MANIFEST).decode("utf-8"))
    except Exception:
        raise ValueError("not-a-bundle")
    if not isinstance(manifest, dict) or manifest.get("format") != SHARE_FORMAT:
        raise ValueError("bad-format")
    plan = []
    for i in infos:
        nm = i.filename.replace("\\", "/")
        if nm == SHARE_MANIFEST or nm.endswith("/"):
            continue
        if _stat.S_ISLNK(i.external_attr >> 16):                # a symlink member could escape the folder
            raise ValueError("bad-entry")
        if not nm.startswith(SHARE_PREFIX):
            continue                                            # unknown extras: ignored, not fatal
        rel = nm[len(SHARE_PREFIX):]
        if _share_part_for(rel):                                # same whitelist the export packs by
            plan.append((i, rel))
    if not plan:
        raise ValueError("empty")
    cmeta = manifest.get("campaign") if isinstance(manifest.get("campaign"), dict) else {}
    name  = _unique_import_name(_share_folder_name(rename or cmeta.get("name", "")))
    dest  = H._campaign_path(name)
    if dest is None or dest.exists():
        raise ValueError("name-taken")
    dest.mkdir(parents=True)
    try:
        for i, rel in plan:
            fp = dest / rel
            fp.resolve().relative_to(dest.resolve())            # belt & braces: never escape dest
            fp.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(fp, "wb") as out:
                shutil.copyfileobj(src, out, 256 * 1024)
        ctype = cmeta.get("campaign_type", "oc")
        H._init_campaign(dest, ctype, cmeta.get("source", ""))    # fill in whatever the bundle left out
        H.save_campaign_meta(dest, {"campaign_type": ctype,
                                  "imported":    datetime.now().isoformat(timespec="seconds"),
                                  "shared_from": _share_folder_name(cmeta.get("name", ""))})
        H.save_flags(dest, H.load_flags(dest))                      # materialize flags if none shipped
    except Exception:
        shutil.rmtree(str(dest), ignore_errors=True)            # no half-imported campaign left behind
        raise
    return {"name": name, "manifest": manifest, "files": len(plan)}

@H.app.route("/api/campaigns/share/preview")
def api_share_preview():
    """Per-part file counts + sizes for the Share page, so the checkboxes can show what each costs."""
    db = H._campaign_path(request.args.get("name", ""))
    if db is None:
        return jsonify({"ok": False, "error": "Bad name"}), 400
    if not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if H.is_v2_save(db):                                   # SHAREKIT ② · the v2 share (web/v2/share.py)
        from web.v2 import share as _sh
        return jsonify({"ok": True, **_sh.preview(db)})
    return jsonify({"ok": True, **share_preview(db)})

@H.app.route("/api/campaigns/share/export", methods=["POST"])
def api_share_export():
    """Build the bundle and send it as a file download. Body: {name, parts:[…], note}."""
    d  = request.get_json(force=True, silent=True) or {}
    db = H._campaign_path(d.get("name", ""))
    if db is None:
        return jsonify({"ok": False, "error": "Bad name"}), 400
    if not db.exists():
        return jsonify({"ok": False, "error": "Not found"}), 404
    if H.is_v2_save(db):                                   # SHAREKIT ② · body {name, kind: world|campaign, from: lock|now, wing}
        from web.v2 import share as _sh
        try:
            blob, manifest = _sh.build(db, (d.get("kind") or "").strip(), (d.get("from") or "now").strip(),
                                       bool(d.get("wing")), d.get("note", ""))
        except _sh.ShareError as e:
            return jsonify({"ok": False, "error": str(e), "code": str(e)}), 400
        except H.AuthorTurnInFlight:
            return jsonify({"ok": False, "error": "turn_in_flight", "code": "turn_in_flight"}), 409
        from urllib.parse import quote
        tag = {"world": "โลก", "campaign": "แคมเปญ"}.get(manifest["kind"], "")
        fname = _share_folder_name(f"{db.name} ({tag})") + _sh.EXT
        ascii_fallback = "".join(c if 32 < ord(c) < 127 and c != '"' else "_" for c in fname)
        return Response(blob, mimetype="application/zip", headers={
            "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; filename*=UTF-8''{quote(fname)}",
            "Content-Length": str(len(blob)), "X-PP-Kind": manifest["kind"]})
    sel = [p for p in (d.get("parts") or []) if p in SHARE_PARTS]
    if not sel:
        return jsonify({"ok": False, "error": "Nothing selected"}), 400
    blob, manifest = build_share_bundle(db, sel, d.get("note", ""))
    from urllib.parse import quote
    fname = _share_folder_name(db.name) + SHARE_EXT
    ascii_fallback = "".join(c if 32 < ord(c) < 127 and c != '"' else "_" for c in fname)
    return Response(blob, mimetype="application/zip", headers={
        "Content-Disposition": f"attachment; filename=\"{ascii_fallback}\"; "
                               f"filename*=UTF-8''{quote(fname)}",
        "Content-Length": str(len(blob)),
        "X-PP-Parts":     ",".join(manifest["parts"]),   # lets the UI report what it just packed
    })

@H.app.route("/api/campaigns/import/peek", methods=["POST"])
def api_campaigns_import_peek():
    """SHAREKIT ② · read a bundle's manifest only (multipart 'file') — the import dialog asks "with the Wingman chat or
    fresh" only when the bundle carries one. Nothing is written."""
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"ok": False, "error": "no file", "code": "no-file"}), 400
    from web.v2 import share as _sh
    try:
        m = _sh.read_manifest(file.read(H.SHARE_MAX_BYTES + 1))
    except _sh.ShareError as e:
        return jsonify({"ok": False, "error": str(e), "code": str(e)}), 400
    return jsonify({"ok": True, "kind": m.get("kind"), "wing": bool(m.get("wing")), "from": m.get("from"),
                    "campaign": m.get("campaign") or {}, "counts": m.get("counts") or {}, "note": m.get("note", "")})

@H.app.route("/api/campaigns/import", methods=["POST"])
def api_campaigns_import():
    """Install a .ppcamp bundle a friend sent (multipart 'file', optional 'name' override) as a new
    campaign. The import is inert: it is NOT made active and never touches an existing campaign."""
    # SHAREKIT ② (12-05) · the v2 bundle (format 2 · web/v2/share.py). A v1 bundle (format 1) is refused with
    # old-format: the app is v2 only and installing one would make a v1 campaign again (10-09).
    # Form: file · name (optional) · chat ("0" = leave the Wingman thread behind, start the Wingman at round 1).
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"ok": False, "error": "no file", "code": "no-file"}), 400
    data = file.read(H.SHARE_MAX_BYTES + 1)
    if len(data) > H.SHARE_MAX_BYTES:
        return jsonify({"ok": False, "error": "bundle too large", "code": "too-big"}), 413
    from web.v2 import share as _sh
    try:
        res = _sh.install(data, (request.form.get("name") or "").strip(), (request.form.get("chat") or "1") != "0")
    except _sh.ShareError as e:
        return jsonify({"ok": False, "error": str(e), "code": str(e)}), 400
    except Exception as e:
        _swallow("share.import.v2", e)
        return jsonify({"ok": False, "error": "import failed", "code": "failed"}), 500
    m = res["manifest"] or {}
    return jsonify({"ok": True, "name": res["name"], "kind": m.get("kind"), "chat": res["chat"],
                    "counts": m.get("counts", {}), "note": m.get("note", ""), "unreadable": res.get("unreadable", 0)})
    try:
        res = install_share_bundle(data, (request.form.get("name") or "").strip())
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e), "code": str(e)}), 400
    except Exception as e:
        _swallow("share.import", e)
        return jsonify({"ok": False, "error": "import failed", "code": "failed"}), 500
    return jsonify({"ok": True, "name": res["name"],
                    "parts": (res["manifest"] or {}).get("parts", []),
                    "counts": (res["manifest"] or {}).get("counts", {}),
                    "note":   (res["manifest"] or {}).get("note", "")})

@H.app.route("/api/browse", methods=["POST"])
def api_browse():
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw(); root.wm_attributes("-topmost", 1)
        folder = filedialog.askdirectory(title="Select Database Folder")
        root.destroy()
        return jsonify({"path": folder or ""})
    except Exception as e:
        return jsonify({"path":"","error": str(e)})

@H.app.route("/api/check")
def api_check():
    cfg = H.load_cfg()
    db  = H.get_db(cfg)
    pri, sec = H.get_model_info(cfg)

    def generate():
        steps = [
            ("config",    "Loading config",
             lambda: bool(cfg)),
            ("providers", f"Detecting providers",
             lambda: bool(pri["name"] and sec["name"])),
            ("prompts",   "Loading prompts",
             lambda: bool(H.core_prompt("Auditor"))),
            ("auditor",   f"Connecting to Auditor  ({sec['name']})",
             lambda: _ping(sec["url"])),
            ("narrator",  f"Connecting to Narrator ({pri['name']})",
             lambda: bool(pri.get("api_key") and not pri["api_key"].startswith("YOUR_"))),
            ("database",  "Loading database",
             lambda: H.campaigns_root().exists() and (
                 (db / "PC" / "01_Physical.json").exists()
                 or any(H.campaigns_root().iterdir())
             )),
        ]
        total = len(steps)
        for i, (key, label, fn) in enumerate(steps):
            try: ok = fn()
            except Exception: ok = False
            pct = int((i+1)/total*100)
            yield f"data: {json.dumps({'step':key,'label':label,'ok':ok,'pct':pct})}\n\n"
            time.sleep(0.5)
        yield f"data: {json.dumps({'step':'done','pct':100,'pri':pri,'sec':sec})}\n\n"

    return Response(generate(), mimetype="text/event-stream",
                    headers={"Cache-Control":"no-cache","X-Accel-Buffering":"no"})

def _ping(url: str) -> bool:
    try:
        base = url.split("/v1/")[0] if "/v1/" in url else url
        r = http.get(base, timeout=3)
        return r.status_code < 500
    except Exception:
        return False

@H.app.route("/api/ai/health")
def api_ai_health():
    """AI connection status for the PulsarPrime status pill. Cheap by default (config only):
    a slot is 'configured' when it has both a URL and a real API key (not a YOUR_ placeholder),
    so a fresh install with no key reads as offline immediately. Pass ?probe=1 to additionally
    live-ping both model endpoints (adds up to ~3s/slot) — used when the user clicks the pill to
    force a real reachability check. `reachable` is null unless probed."""
    cfg = H.load_cfg()
    pri, sec = H.get_model_info(cfg)
    def slot(m):
        key = (m.get("api_key") or "").strip()
        url = (m.get("url") or "").strip()
        configured = bool(url and key and not key.startswith("YOUR_"))
        return {"name": m.get("name") or "", "configured": configured, "url": url}
    p, s = slot(pri), slot(sec)
    configured = p["configured"] and s["configured"]
    reachable = None
    if request.args.get("probe") == "1" and configured:
        try: reachable = bool(_ping(p["url"]) and _ping(s["url"]))
        except Exception: reachable = False
    missing = [lbl for lbl, c in (("Narrator", p["configured"]), ("Auditor", s["configured"])) if not c]
    ok = configured and (reachable is not False)
    return jsonify({"ok": ok, "configured": configured, "reachable": reachable,
                    "primary": p, "secondary": s, "missing": missing})
