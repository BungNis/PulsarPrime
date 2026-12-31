"""v2 · SHAREKIT ② — share a world or a whole campaign as ONE .ppcamp file, import one back (12-05).

The v1 share packed World/ NPCs/ PC/ PP_Page/ Index/ … — folders a v2 save does not keep its people or appointments
in — and the import route was shut (`v2-not-yet`, 10-09). This is the v2 door (format 2). What ships (เคาะ Q6–Q13):

  kind world     the world only: World/ (no plot) · Schedule/ (the world room's deadlines) · PP_Page/ (cover, blurb)
                 from = "lock" → the world as locked (worldlock.py) · "now" → the live world, with whatever in it
                 named a person cut the same way a reset cuts it
  kind campaign  everything the author built, NO playthrough (Q9): World/ (plot too) · Actors/ · Schedule/ · PP_Page/
                 · Turn/ as it stood at ▶ · the world lock if there is one
  wing           the Wingman thread + its between-turn files ride along only when ticked (Q13 · default off)

How: the bundle is built from a TEMP COPY of the save, cut with the very functions the reset buttons use
(worldlock.reset · reset_cast.blank/blank_plot · restore_start) — one rule for "what is the world without its
people", never a second packer that could drift from the resets. The live save is only read.
Never shipped: Snapshots/ · Events/ · Index/ (the play layer) · the author log · Start/ · reset backups · Bench/ ·
anything named *.tmp. Keys never live in a save (Config/ is outside every campaign).

Import (install): a NEW campaign, never over an existing one, never made active. chat=False drops the Wingman files
even when the bundle has them (Q6 B: the world only, the Wingman starts at round 1). A world import is locked at once
(so the receiver can always come back to it with "reset to the world"). Every member is checked before anything
touches disk; a failure part-way removes the half-written folder.
"""
import io
import json
import secrets
import shutil
import stat as _stat
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

FORMAT = 2
EXT = ".ppcamp"
MANIFEST = "manifest.json"
PREFIX = "campaign/"
KINDS = ("world", "campaign")
MAX_BYTES = 300 * 1024 * 1024
MAX_MEMBERS = 40000

_COPY_TOP = ("World", "Actors", "Schedule", "PP_Page", "Turn", "Meta.json")
_COPY_DURABLE = ("author_log.jsonl", "epoch.json", "start.json", "Start", "wingman", "WorldLock", "worldlock.json")
SHIP = {"world": ("World", "Schedule", "PP_Page", "Meta.json"),
        "campaign": ("World", "Actors", "Schedule", "PP_Page", "Turn", "Meta.json",
                     "_Durable/WorldLock", "_Durable/worldlock.json")}
WING = "_Durable/wingman"
KEEPS = "wingman_keeps.json"     # WINGPICK 12-26 · what the author said to "remember this?": same reason as below
ORDERS = "wingman_rules.md"      # never shipped, never taken in: it would steer the receiver's Wingman
META_DROP = ("bench_capture", "imported", "shared_from")


class ShareError(ValueError):
    pass


def _skip_tmp(d, names):
    return {n for n in names if ".tmp" in n or n.startswith("reset_backup")}


def _temp_copy(db: Path) -> Path:
    """The parts of the save a share can need, into a temp folder (real copies — the cut writes into it)."""
    tmp = Path(tempfile.mkdtemp(prefix="ppshare_")) / db.name
    tmp.mkdir()
    for name in _COPY_TOP:
        src = db / name
        if src.is_dir():
            shutil.copytree(src, tmp / name, ignore=_skip_tmp)
        elif src.is_file():
            shutil.copy2(src, tmp / name)
    (tmp / "_Durable").mkdir()
    for name in _COPY_DURABLE:
        src = db / "_Durable" / name
        if src.is_dir():
            shutil.copytree(src, tmp / "_Durable" / name, ignore=_skip_tmp)
        elif src.is_file():
            shutil.copy2(src, tmp / "_Durable" / name)
    for fp in list(tmp.rglob(ORDERS)) + list(tmp.rglob(KEEPS)):            # WINGRULES 12-25 · the author's own orders to the Wingman (the lock's copy too)
        fp.unlink()
    for name in ("Index", "Events"):
        (tmp / name).mkdir(exist_ok=True)
    il = db / "Index" / "Turn_Index.json"            # all_logged_turns / author rows read the turn counter
    if il.is_file():
        shutil.copy2(il, tmp / "Index" / "Turn_Index.json")
    return tmp


def _cut_world(tmp: Path, src: str):
    import web.app as A
    from . import reset_cast as RC, worldlock as WL
    if src == "lock":
        if not WL.info(tmp):
            raise ShareError("no-lock")
        WL.reset(tmp)
        return
    with A.author_recording(tmp, op="share.cut"):
        RC.blank(tmp, "npc", say=False)
        RC.blank(tmp, "pc", say=False)
        RC.blank_plot(tmp, say=False)


def _cut_play(tmp: Path):
    import web.app as A
    if A.restore_start(tmp):
        shutil.rmtree(A.start_root(tmp), ignore_errors=True)
        (tmp / A.DURABLE_DIR / A.START_META).unlink(missing_ok=True)
    elif A.all_logged_turns(tmp):
        A._wipe_play_layer(tmp)


def _files(tmp: Path, kind: str, wing: bool) -> list:
    tops = list(SHIP[kind]) + ([WING] if wing else [])
    out = []
    for t in tops:
        p = tmp / t
        if p.is_file():
            out.append(t)
        elif p.is_dir():
            out += [f.relative_to(tmp).as_posix() for f in sorted(p.rglob("*"))
                    if f.is_file() and not f.is_symlink() and ".tmp" not in f.name]
    return out


def _counts(tmp: Path, wing: bool) -> dict:
    from .wingman import agent as AG
    act = tmp / "Actors"
    people = [d.name for d in act.iterdir() if d.is_dir()] if act.is_dir() else []
    pl = tmp / "World" / "places"
    c = {"places": sum(1 for d in pl.iterdir() if d.is_dir()) if pl.is_dir() else 0,
         "people": sum(1 for p in people if p != "pc"), "pc": "pc" in people,
         "plot": (tmp / "World" / "plot" / "arcs.json").is_file()}
    if wing:
        c["rounds"] = len(AG.thread_rows(tmp))
    return c


def preview(db) -> dict:
    """What the page needs before it packs: is there a lock, how big is the save, how long is the Wingman thread."""
    from . import worldlock as WL
    from .wingman import agent as AG
    import web.app as A
    db = Path(db)
    act = db / "Actors"
    people = [d.name for d in act.iterdir() if d.is_dir()] if act.is_dir() else []
    pl = db / "World" / "places"
    return {"name": db.name, "engine": "v2", "lock": WL.info(db),
            "counts": {"places": sum(1 for d in pl.iterdir() if d.is_dir()) if pl.is_dir() else 0,
                       "people": sum(1 for p in people if p != "pc"), "pc": "pc" in people,
                       "plot": (db / "World" / "plot" / "arcs.json").is_file(),
                       "rounds": len(AG.thread_rows(db)),
                       "turns": int(A.load_index(db).get("current_turn", 0) or 0)},
            "has_cover": any((db / "PP_Page").glob("cover.*")) if (db / "PP_Page").is_dir() else False}


def build(db, kind: str, src: str = "now", wing: bool = False, note: str = "") -> tuple:
    """→ (bytes, manifest). Raises ShareError(code): bad-kind · no-lock."""
    import web.app as A
    db = Path(db)
    if kind not in KINDS:
        raise ShareError("bad-kind")
    src = "lock" if (kind == "world" and src == "lock") else "now"
    tmp = _temp_copy(db)
    try:
        if kind == "world":
            _cut_world(tmp, src)
        else:
            _cut_play(tmp)
        pd = tmp / "PP_Page" / "portraits"          # SHAREKIT ③ · a picture rides only with the person it belongs to
        if pd.is_dir():
            for fp in list(pd.iterdir()):
                if not (tmp / "Actors" / fp.name.split(".")[0]).is_dir():
                    fp.unlink(missing_ok=True)
        files = _files(tmp, kind, wing)
        meta = A.load_json(tmp / "Meta.json") if (tmp / "Meta.json").is_file() else {}
        meta = {k: v for k, v in (meta or {}).items() if k not in META_DROP}
        manifest = {"format": FORMAT, "app": "PulsarPrime", "engine": "v2", "kind": kind, "from": src, "wing": bool(wing),
                    "created": datetime.now().isoformat(timespec="seconds"),
                    "campaign": {"name": db.name, "campaign_type": meta.get("campaign_type", "oc"),
                                 "source": meta.get("source", ""), "mature": bool(meta.get("mature")),
                                 "narration_lang": meta.get("narration_lang", "")},
                    "note": (note or "").strip()[:2000], "files": len(files), "counts": _counts(tmp, wing)}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=2))
            for rel in files:
                if rel == "Meta.json":
                    z.writestr(PREFIX + rel, json.dumps(meta, ensure_ascii=False, indent=2))
                else:
                    z.write(str(tmp / rel), PREFIX + rel)
        manifest["bytes"] = buf.tell()
        return buf.getvalue(), manifest
    finally:
        shutil.rmtree(tmp.parent, ignore_errors=True)


def _allowed(rel: str, kind: str, chat: bool) -> bool:
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or ".." in parts or ":" in parts[0] or parts[-1].lower() in (ORDERS, KEEPS):
        return False
    if chat and rel.startswith(WING + "/") and len(parts) == 3:      # flat folder: no sub-paths
        return True
    for top in SHIP[kind]:
        if rel == top or rel.startswith(top + "/"):
            return True
    return False


def read_manifest(data: bytes) -> dict:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        m = json.loads(z.read(MANIFEST).decode("utf-8"))
    except Exception:
        raise ShareError("not-a-bundle")
    if not isinstance(m, dict):
        raise ShareError("not-a-bundle")
    if m.get("format") == 1:
        raise ShareError("old-format")              # a v1 bundle (World/ NPCs/ PC/) — the v2 engine cannot play it
    if m.get("format") != FORMAT or m.get("kind") not in KINDS:
        raise ShareError("bad-format")
    return m


def install(data: bytes, rename: str = "", chat: bool = True) -> dict:
    """→ {name, manifest, files}. Raises ShareError(code)."""
    import web.app as A
    from . import worldlock as WL
    from .wingman.newsave import ROOMS
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except Exception:
        raise ShareError("not-a-bundle")
    infos = z.infolist()
    if len(infos) > MAX_MEMBERS:
        raise ShareError("too-many-files")
    if sum(i.file_size for i in infos) > MAX_BYTES:
        raise ShareError("too-big")
    m = read_manifest(data)
    kind = m["kind"]
    chat = bool(chat) and bool(m.get("wing"))
    plan = []
    for i in infos:
        nm = i.filename.replace("\\", "/")
        if nm == MANIFEST or nm.endswith("/") or not nm.startswith(PREFIX):
            continue
        if _stat.S_ISLNK(i.external_attr >> 16):
            raise ShareError("bad-entry")
        rel = nm[len(PREFIX):]
        if _allowed(rel, kind, chat):
            plan.append((i, rel))
    if not any(rel.startswith("World/") for _, rel in plan):
        raise ShareError("empty")
    cm = m.get("campaign") if isinstance(m.get("campaign"), dict) else {}
    name = A._unique_import_name(A._share_folder_name(rename or cm.get("name", "")))
    dest = A._campaign_path(name)
    if dest is None or dest.exists():
        raise ShareError("name-taken")
    dest.mkdir(parents=True)
    try:
        for i, rel in plan:
            fp = dest / rel
            fp.resolve().relative_to(dest.resolve())
            fp.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as s, open(fp, "wb") as out:
                shutil.copyfileobj(s, out, 256 * 1024)
        for r in ROOMS:
            (dest / r).mkdir(parents=True, exist_ok=True)
        meta = A.load_json(dest / "Meta.json") if (dest / "Meta.json").is_file() else {}
        meta = {k: v for k, v in (meta or {}).items() if k not in META_DROP}
        meta.update({"engine": "v2", "imported": datetime.now().isoformat(timespec="seconds"),
                     "shared_from": A._share_folder_name(cm.get("name", "")), "share_kind": kind})
        from web.v2.scene import write
        write(dest / "Meta.json", meta)
        if not (dest / "Turn" / "index.json").is_file():
            write(dest / "Turn" / "index.json", {"seed": secrets.token_hex(8)})
        if kind == "world":
            WL.lock(dest)                                # the receiver can always come back to the world as it came
    except Exception:
        shutil.rmtree(dest, ignore_errors=True)
        raise
    try:                                                 # FB9 F2 · a bundle's marks/words the machine cannot read are counted,
        from . import readcheck as RCK                   # not rewritten behind the owner's back (the page offers "ซ่อมให้")
        unreadable = len(RCK.scan(dest))
    except Exception:
        unreadable = 0
    return {"name": name, "manifest": m, "files": len(plan), "chat": chat, "unreadable": unreadable}
