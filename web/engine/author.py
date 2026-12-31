"""Author log, story start, cover, wipe

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from flask import jsonify
from pathlib import Path
import contextlib
import json
import os
from web.engine.clock import set_story_clock
from web.engine.clock import set_story_start
from web.engine.storage import _atomic_write_json
from web.engine.storage import _swallow
from web.engine.storage import save_text
from web.engine._host import H

# ── moved code ──
def v2_begin(db: Path):
    """/api/play/begin for a v2 save: the authored opening becomes turn 0's narration, verbatim —
    no model call (same promise as v1's ▶). Idempotent."""
    from web.v2.scene import Save
    index = H.load_index(db)
    if H.all_logged_turns(db):
        return jsonify({"ok": True, "already": True})
    from web.v2.wingman import gate as _gate            # 8A · the start gate: a red item refuses ▶ before Start is captured
    g = _gate.evaluate(db)
    if g["level"] == "red":
        return jsonify({"ok": False, "error_code": "gate_red",
                        "missing": [i["id"] for i in g["items"] if i["level"] == "red" and i["missing"]]}), 409
    text = (Save(db).opening or {}).get("text") or ""
    if not text:
        return jsonify({"ok": False, "missing": ["opening"]})
    # W8 (10-10) · v1's ▶ ran the Auditor once to put the opening's people in the scene; v2 had only their routines (the
    # mother in the galley was luck). The opening's `who` (the ids its text names) stands at the opening place now —
    # before the start is captured, so a reset of play puts them back there too. The turn's off-screen walk skips
    # whoever is with the PC, so they are still there for turn 1.
    _s = Save(db)
    _op = _s.opening or {}
    _here = _op.get("place") or ""
    if _here in _s.places:
        for _who in _op.get("who") or []:
            if _who != "pc" and _who in _s.npcs():
                _s.set_where(_who, _here)
    from web.v2.cosmos import pinaddr as _pinaddr       # STARTPIN 12-22 · the start's planet / system become places before the start is captured
    _pinaddr.ensure(_s)
    capture_start(db)
    H.snapshot_turn(db, 0)
    # 10-03 · the author's `when` (World/opening.json) — set at turn 0 through v1's two doors, so after ▶ the clock is the
    # one truth again. The gate already refused an unreadable one (red), so this only meets values gate.opening_when read.
    _w = _gate.opening_when(Save(db).opening or {}, H.load_cfg())
    if _w["time_min"] is not None:
        set_story_clock(index, f"{_w['time_min'] // 60:02d}:{_w['time_min'] % 60:02d}", cfg=H.load_cfg(), authored=True)
    if _w["date"]:
        set_story_start(index, _w["date"])
    H.log_turn(0, "", "", {"turn_summary": {"player_action": "(opening)"}, "v2": {"opening": True}},
             text, index, db, "")
    return jsonify({"ok": True})


def v2_status(db: Path) -> dict:
    from web.v2.scene import Save
    from web.v2 import death as _death, skipper as _skip
    started = bool(H.all_logged_turns(db))
    try:
        has_opening = bool((Save(db).opening or {}).get("text"))
    except Exception as ex:                           # 10-18 GHOST · one bad file must not turn a v2 save into "v1" on screen
        return {"started": started, "ready": False, "missing": [], "engine": "v2", "broken": str(ex)[-300:],
                "world_created": True, "pc_created": True, "opening_created": False, "pending_death": None,
                "pending_skip": None, "pending_sneak": None, "ended": False}
    p = _death.pending(db)
    from web.v2.wingman import gate as _gate            # 8A · ▶ is ready unless a red gate item is missing
    g = _gate.evaluate(db)
    red = [i["id"] for i in g["items"] if i["level"] == "red" and i["missing"]]
    return {"started": started, "ready": g["level"] != "red", "missing": red, "gate": g,
            "engine": "v2", "world_created": True, "pc_created": True, "opening_created": has_opening,
            "pending_death": {"turn": p.get("turn"), "stage": p.get("stage"), "reason_th": p.get("reason_th")} if p else None,
            "pending_skip": (lambda sp: {"turn": sp.get("turn"), "window": sp.get("window")} if sp else None)(_skip.pending(db)),
            "pending_sneak": (lambda sn: {"turn": sn.get("turn"), "name": sn.get("name"), "kind": sn.get("kind"), "tname": sn.get("tname")} if sn else None)(
                __import__("web.v2.sneak", fromlist=["x"]).pending(db)),           # 10-18 SNEAK · a reload asks again
            "ended": (db / "Turn" / "ended.json").exists()}

class AuthorTurnInFlight(Exception):
    """An author write refused because a turn is running on this campaign: the diff around the
    writer would otherwise swallow the turn's own writes and replay them as the author's forever."""

def _author_files(root: Path) -> dict:
    """{rel: content} for every author-scope file — parsed JSON, or text. Unparseable JSON is kept
    as its text so a later write is still seen as a change."""
    out = {}
    for top in H.author_scope(root):
        base = root / top
        paths = [base] if base.is_file() else (sorted(base.rglob("*")) if base.is_dir() else [])
        for fp in paths:
            if not fp.is_file() or fp.suffix not in H.AUTHOR_EXTS or fp.name.endswith(".tmp"):
                continue
            rel = fp.relative_to(root).as_posix()
            try:
                txt = fp.read_text(encoding="utf-8")
            except Exception:
                continue
            if fp.suffix == ".json":
                try:
                    out[rel] = ("json", json.loads(txt))
                    continue
                except Exception:
                    pass
            out[rel] = ("text", txt)
    return out

def _leaf_diff(a, b, path=()):
    """(sets, dels) turning a into b. Dicts recurse; anything else (lists, scalars) is one leaf."""
    if isinstance(a, dict) and isinstance(b, dict):
        sets, dels = [], []
        for k, v in b.items():
            if k not in a:
                sets.append([list(path + (k,)), v])
            else:
                s2, d2 = _leaf_diff(a[k], v, path + (k,))
                sets += s2; dels += d2
        dels += [list(path + (k,)) for k in a if k not in b]
        return sets, dels
    return ([], []) if a == b else ([[list(path), b]], [])

def _author_dirs(root: Path) -> set:
    """Every directory under AUTHOR_SCOPE — whether an ENTITY (an NPC folder) existed before an edit
    decides how the edit replays at a point in the story where that folder may not exist."""
    out = set()
    for top in H.author_scope(root):
        base = root / top
        if base.is_dir():
            out.add(top)
            out |= {p.relative_to(root).as_posix() for p in base.rglob("*") if p.is_dir()}
    return out

def _author_entries(before: dict, after: dict, dirs_before: set = frozenset()) -> list:
    ents = []
    for rel in sorted(set(before) | set(after)):
        b, a = before.get(rel), after.get(rel)
        if a == b:
            continue
        if a is None:
            ents.append({"op": "rm", "target": rel})
        elif b is None or b[0] != a[0] or a[0] == "text" or not isinstance(b[1], dict) or not isinstance(a[1], dict):
            parent = rel.rsplit("/", 1)[0] if "/" in rel else ""
            ents.append({"op": "put", "target": rel, "kind": a[0], "value": a[1], "created": b is None,
                         # the author made the folder too (a new NPC) — it comes back after a rewind
                         "new_entity": bool(parent) and parent not in dirs_before})
        else:
            sets, dels = _leaf_diff(b[1], a[1])
            ents.append({"op": "set", "target": rel, "set": sets, "del": dels})
    return ents

def _author_apply_entry(root: Path, e: dict) -> bool:
    """Apply one logged edit to `root`. The question is whether the ENTITY exists at this point of the
    story — its folder — not whether this one file does (the 09-04 bug: Relationships.json is born in
    play, so a reset takes the file away while the NPC stays, and the author's trust went back to 50).
      · folder there, file missing → the file is created holding the author's values
      · folder missing (an NPC born at turn 45, edited at 50, rewound to 40) → skipped, False —
        unless the author created that folder (new_entity): the author made it, not the story."""
    fp = root / e["target"]
    if e["op"] == "rm":
        fp.unlink(missing_ok=True)
        return True
    here = fp.parent.is_dir()
    if e["op"] == "put":
        if not here and not e.get("new_entity"):
            return False
        if e.get("kind") == "json":
            _atomic_write_json(fp, e["value"])
        else:
            save_text(fp, e["value"])
        return True
    if not here:
        return False
    if not fp.exists() and fp.parent.parent.name == "Actors" and not (fp.parent / "identity.json").exists():
        return False        # 10-18 GHOST · a person with no card (deleted) is not brought back as a shell
    obj = H.load_json(fp) if fp.exists() else {}
    if not isinstance(obj, dict):
        return False
    if not fp.exists() and fp.suffix == ".json" and H.is_v2_save(root):
        obj = {"schema": "v2.0"}                       # 10-18 GHOST · a v2 file is never born without its schema
    for path, val in e.get("set") or []:
        if not path:
            obj = val
            continue
        cur = obj
        for k in path[:-1]:
            if not isinstance(cur.get(k), dict):
                cur[k] = {}
            cur = cur[k]
        cur[path[-1]] = val
    for path in e.get("del") or []:
        cur = obj
        for k in path[:-1]:
            cur = cur.get(k) if isinstance(cur, dict) else None
        if isinstance(cur, dict):
            cur.pop(path[-1], None)
    _atomic_write_json(fp, obj)
    return True

def author_log_path(db: Path) -> Path:
    return Path(db) / H.DURABLE_DIR / H.AUTHOR_LOG

def read_author_log(db: Path) -> list:
    fp = author_log_path(db)
    if not fp.exists():
        return []
    out = []
    for line in fp.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            pass
    return out

@contextlib.contextmanager
def author_recording(db: Path, *, op: str, by: str = "manual", extra: dict = None):
    """Everything written to AUTHOR_SCOPE inside the block is one author edit: claimed like a turn
    (so no play turn interleaves its own writes), diffed on the way out, logged only if the block
    finished. For writers that cannot be one apply_fn — the Wingman harvest commits canon, history
    and readiness flags as one block and yields progress in between.
    `extra` (8A · the Wingman's skill/room/confirmed_by/read_back_ok/cards/before) is merged into the
    log row — it never replaces seq/at/op/by/edits/after_turn."""
    db = Path(db)
    key = str(db)
    token, _held = H._claim_turn(key)
    if token is None:
        raise AuthorTurnInFlight(key)
    try:
        with H.campaign_lock(db):
            before, dirs0 = _author_files(db), _author_dirs(db)
            yield
            ents = _author_entries(before, _author_files(db), dirs0)
            if ents:
                log = read_author_log(db)
                seq = (max((l.get("seq", 0) for l in log), default=0)) + 1
                row = {"seq": seq, "after_turn": int(H.load_index(db).get("current_turn", 0) or 0) - 1,
                       "at": datetime.now().isoformat(timespec="seconds"), "op": op, "by": by,
                       "edits": ents}
                if extra:
                    row.update({k: v for k, v in dict(extra).items() if k not in row})
                fp = author_log_path(db)
                fp.parent.mkdir(parents=True, exist_ok=True)
                with fp.open("a", encoding="utf-8") as f:     # append-only; replay reads it in seq order
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
                    f.flush(); os.fsync(f.fileno())
    finally:
        H._release_turn(key, token)

def author_write(db: Path, apply_fn, *, op: str, by: str = "manual", extra: dict = None):
    """THE way an author edit reaches story state: apply_fn(db) inside author_recording.
    Returns apply_fn's own return value. Raises AuthorTurnInFlight while a turn runs."""
    with author_recording(db, op=op, by=by, extra=extra):
        return apply_fn(Path(db))

# v2 0.6.4 · reset-play, way ก: the campaign as it stood when ▶ was pressed, frozen once in
# _Durable/Start/ (hardlinked, like a checkpoint — nothing writes into it and every writer replaces
# atomically, so it cannot drift), plus the author log replayed on top. One mechanism for undo and
# reset; Play_Baseline + the second write per panel are gone for every campaign that begins from now.
START_DIR  = "Start"
START_META = "start.json"                   # {"seq": last author-log seq already inside Start/}
START_KEEP = (H.SNAP_DIR, H.DURABLE_DIR, "Build")   # a reset leaves these live: undo ring (wiped on its
                                                # own), this room, and the Wingman threads v1 kept too

def start_root(db: Path) -> Path:
    return Path(db) / H.DURABLE_DIR / START_DIR

def capture_start(db: Path) -> bool:
    """Freeze the pre-play campaign — once. False when it already exists (a reset-play → ▶ again
    must keep the ORIGINAL start, or the second playthrough would begin where the first ended)."""
    import shutil
    root = start_root(db)
    if root.is_dir():
        return False
    tmp = root.with_name(START_DIR + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    for item in Path(db).iterdir():
        if item.name in START_KEEP:
            continue
        if item.is_dir():
            shutil.copytree(item, tmp / item.name, copy_function=H._snap_copy, ignore=H._snap_ignore_tmp)
        elif ".tmp" not in item.name:
            H._snap_copy(item, tmp / item.name)
    seq = max((r.get("seq", 0) for r in read_author_log(db)), default=0)
    _atomic_write_json(Path(db) / H.DURABLE_DIR / START_META,
                       {"schema": "v2.durable.1", "seq": seq, "at": datetime.now().isoformat(timespec="seconds")})
    os.replace(tmp, root)                   # appears whole or not at all
    return True

def _cover_take(db: Path):
    """W23 10-13 (เจ้านาย: "รีเซ็ทการเล่น ตัวละครหลัก หรือตัวละคร ทำให้รูปหน้าปกหาย") · a reset rebuilds the save from a
    copy frozen at ▶ — a cover set after ▶ is not in it, and the author log replays only text (AUTHOR_EXTS). → (name,
    bytes, portraits) of the live cover (name None when there is none) + SHAREKIT ③ the card pictures
    (PP_Page/portraits/, same reason), or None when there is neither."""
    d = Path(db) / "PP_Page"
    cov = None
    for ext in H.PP_PAGE_COVER_EXTS:
        fp = d / f"cover.{ext}"
        if fp.is_file():
            try:
                cov = (fp.name, fp.read_bytes())
            except Exception as ex:
                _swallow("pp.cover_take", ex)
            break
    pics = {}
    pd = d / "portraits"
    if pd.is_dir():
        for fp in pd.iterdir():
            if fp.is_file() and not fp.name.startswith("."):
                try:
                    pics[fp.name] = fp.read_bytes()
                except Exception as ex:
                    _swallow("pp.portrait_take", ex)
    from web.v2.wingman.orders import NAME        # WINGRULES 12-25 · the standing orders: the live ones stay, same reason
    fp = d / NAME
    orders = fp.read_bytes() if fp.is_file() else None
    if not cov and not pics and orders is None:
        return None
    return (cov[0] if cov else None, cov[1] if cov else b"", pics, orders)


def _cover_put(db: Path, cover):
    """Put the cover (and the card pictures) taken by _cover_take back — the author's, never older ones from the frozen copy."""
    if not cover:
        return
    d = Path(db) / "PP_Page"
    d.mkdir(parents=True, exist_ok=True)
    if cover[0]:
        for ext in H.PP_PAGE_COVER_EXTS:
            (d / f"cover.{ext}").unlink(missing_ok=True)
        (d / cover[0]).write_bytes(cover[1])
    if len(cover) > 3 and cover[3] is not None:
        from web.v2.wingman.orders import NAME
        (d / NAME).write_bytes(cover[3])
    pics = cover[2] if len(cover) > 2 else {}
    if pics:
        import shutil as _sh
        pd = d / "portraits"
        _sh.rmtree(pd, ignore_errors=True)
        pd.mkdir(parents=True, exist_ok=True)
        for n, b in pics.items():
            (pd / n).write_bytes(b)


def restore_start(db: Path) -> bool:
    """Put the frozen start back (hardlinks — Start/ itself is never written) and replay every author
    edit made since ▶. The undo ring is dropped and the epoch moves on."""
    import shutil
    root = start_root(db)
    if not root.is_dir():
        return False
    with H.campaign_lock(db):
        from web.v2.canon import ahead as CAH
        opened = CAH.before_rewind(db)            # BUGHUNT 5
        cover = _cover_take(db)                   # W23 10-13 · the cover is the author's, not the playthrough's
        for item in list(Path(db).iterdir()):
            if item.name in START_KEEP:
                continue
            shutil.rmtree(item, ignore_errors=True) if item.is_dir() else item.unlink(missing_ok=True)
        for item in root.iterdir():
            tgt = Path(db) / item.name
            if item.is_dir():
                shutil.copytree(item, tgt, copy_function=H._snap_copy)
            else:
                H._snap_copy(item, tgt)
        since = int((H.load_json(Path(db) / H.DURABLE_DIR / START_META) or {}).get("seq", 0) or 0)
        H.replay_author_log(db, after_seq=since)
        for fp in (Path(db) / "Actors").glob("*/identity.json"):   # AGEAT 12-29 · the story is at day 0 again: every age is true today
            card = H.load_json(fp)
            if isinstance(card, dict) and card.pop("age_at", None) is not None:
                H._atomic_write_json(fp, card)
        CAH.after_rewind(db, opened)
        _cover_put(db, cover)
        shutil.rmtree(Path(db) / H.SNAP_DIR, ignore_errors=True)
        H.bump_epoch(db)
    return True

def author_seq_now(db: Path) -> int:
    return max((int(l.get("seq", 0) or 0) for l in read_author_log(db)), default=0)


def snapshot_author_cut(db: Path, turn: int) -> dict:
    """10-18 GHOST · what checkpoint T{turn} already holds of the author log: {"seq": n} from its .seq file ·
    a checkpoint from before the file → {"at": the time it was taken} (the folder's mtime) · none → {}."""
    root = H._snap_root(db)
    try:
        return {"seq": int((root / f"T{turn}.seq").read_text(encoding="utf-8").strip())}
    except (OSError, ValueError):
        pass
    d = root / f"T{turn}"
    if d.is_dir():
        return {"at": datetime.fromtimestamp(d.stat().st_mtime).isoformat(timespec="seconds")}
    return {}


def replay_author_log(db: Path, from_turn=None, after_seq: int = 0, since_at: str = None) -> dict:
    """Re-apply logged author edits in seq order: all of them (reset), or only those after `after_seq`, or
    (a checkpoint with no seq file) those logged at/after `since_at`. `from_turn` (after_turn >= from_turn) is
    the old rule, kept for callers outside the restore — 10-18 GHOST: never use it for a restore, turn numbers
    start over after reset-play."""
    done = skipped = 0
    for row in sorted(read_author_log(db), key=lambda r: r.get("seq", 0)):
        if from_turn is not None and int(row.get("after_turn", -1)) < int(from_turn):
            continue
        if since_at is not None and str(row.get("at") or "") < str(since_at):
            continue
        if int(row.get("seq", 0)) <= after_seq:
            continue                          # already inside the frozen start
        for e in row.get("edits") or []:
            try:
                ok = H._author_apply_entry(Path(db), e)
            except Exception as ex:
                _swallow("author.replay", ex)
                ok = False
            if ok:
                done += 1
            else:
                skipped += 1
                H.record_call_timing({"tag": "author_replay_skip", "seq": row.get("seq"), "target": e.get("target")})
    return {"applied": done, "skipped": skipped}

def _present_ids_last_turn(db: Path) -> list:
    """ใครอยู่ในห้องในเทิร์นล่าสุดที่ *ตอบคำถามนั้นได้* — อ่านจากพาสสอง (`npc_label_pass`)

    🩸 จงใจอ่านพาสสอง ไม่ใช่ `scene_present_ids` ที่กำแพงเดิมใช้ — ผู้อ่านตัวนั้นยืนรอบ้านเก่า
       ตั้งแต่ cardlane (08-24) ย้ายฟิลด์ไป และคืน `None` มาตลอด. วัด 2026-09-05:
       ในแคมเปญที่เล่นอยู่ พาสสองตอบ 85-99% ของเทิร์น ส่วนพาสแรกตอบ **0%**.
       🔑 ตัวป้อนใหม่ต้องกินจากที่ที่ข้อมูล *อยู่จริง* ไม่ใช่ที่ที่โค้ดเก่าเคยหา — ไม่งั้นลู่ใหม่
          เกิดมาตายทันทีด้วยเหตุผลเดียวกับลู่ที่มันมาแทน.

    ไล่ย้อนจากท้าย เพราะเทิร์น OOC / เทิร์นที่ Auditor ล่ม ไม่ได้ตอบ `present` เลย — เทิร์นพวกนั้น
    ต้องข้าม ไม่ใช่ถูกอ่านเป็น "ไม่มีใครอยู่" (รูปเดียวกับที่ `unwitnessed_turns` ข้ามมันไป)."""
    for t in reversed(H.all_logged_turns(db)):
        lp = ((t.get("auditor_output") or {}).get("npc_label_pass") or {})
        rows = lp.get("npcs") or []
        if not any(isinstance(n, dict) and "present" in n for n in rows):
            continue                      # เทิร์นนี้ไม่มีใครถูกถาม — ไม่ใช่คำตอบว่า "ไม่มีใคร"
        return [str(n.get("npc_id") or n.get("id")).strip() for n in rows
                if isinstance(n, dict) and n.get("present") and (n.get("npc_id") or n.get("id"))]
    return []

def seed_secret_to_present(db: Path, sid: str) -> list:
    """ตัวป้อนของเครื่อง ทางที่ ① — ความลับที่เกิดตอนนี้ คนที่อยู่ในห้องตอนนี้ย่อมรู้

    💰 **ไม่มีคอลโมเดลเพิ่มสักคอล**: พาสสองตอบ `present` ให้ทุกคนทุกเทิร์นอยู่แล้วตาม [WALL_ECHO]
       ⇒ คำตอบมีอยู่บนดิสก์แล้ว แค่ไม่เคยมีใครเอามาใช้ตอบคำถามนี้.

    ⛔ **คนตายไม่ได้รหัส** — `is_dead_row` ใบเดียวกับ deadstate. คนตายที่ยังค้าง `present=true`
       อยู่ในล็อกเก่า (ก่อนกำแพง 09-05) จะได้ความลับใหม่ทุกใบ ถ้าไม่กันตรงนี้
       🔑 ยามที่ลู่อื่นมี ห้ามหายไปตอนลู่ใหม่เกิด (บทเรียนลู่เคาน์ดาวน์ กลับด้าน)

    ⭐ PC ได้เสมอ ไม่ต้องถาม `present`: ความลับของผู้เล่นเกิดจากสิ่งที่ผู้เล่นทำ — และ "PC อยู่ใน
       ฉากของตัวเองไหม" ไม่ใช่คำถามที่ใครตอบไว้ให้.
    คืนรายชื่อที่ได้รหัสจริง (ผู้เรียกเอาไปแสดงให้ผู้เขียนเห็นว่าเพิ่งแจกให้ใครบ้าง)."""
    got = []
    def _apply(root: Path) -> dict:
        del got[:]
        _mp = root / "PC" / "02_Mental.json"
        if _mp.exists():
            mn  = H.load_json(_mp)
            cur = H.row_secrets(mn)
            if sid not in cur:
                mn["secrets_known"] = cur + [sid]
                H.save_json(_mp, mn)
            got.append("pc")
        for pid in _present_ids_last_turn(root):
            _pp = root / "NPCs" / H._safe_name(pid) / "Profile.json"
            if not _pp.exists():
                continue
            prof = H.load_json(_pp)
            if H.is_dead_row(prof):
                continue
            cur = H.row_secrets(prof)
            if sid not in cur:
                prof["secrets_known"] = cur + [sid]
                H.save_json(_pp, prof)
            got.append(pid)
        return {}
    # 🩸 ประตูที่ 6 (ต่อ) — ของที่เครื่องแจกตอนผู้เขียนกดสร้าง ก็เป็นของผู้เขียนเหมือนกัน ⇒ ประตูเดียวกัน
    author_write(db, _apply, op="secret.seed")
    return list(got)

def restore_play_baseline(db: Path) -> bool:
    """Roll the canon layers (World/PC/NPCs) back to the pre-game baseline, discarding everything play
    wrote into them. Returns False if there is no baseline (legacy campaign) so the caller can fall back."""
    import shutil
    if not H.baseline_exists(db):
        return False
    root = H._baseline_root(db)
    for layer in H.CANON_LAYERS:
        live, snap = db / layer, root / layer
        if live.exists():
            shutil.rmtree(live, ignore_errors=True)
        if snap.exists():
            shutil.copytree(snap, live)
    return True

def _reset_vitals_besteffort(db: Path):
    """Legacy campaigns (played before baselines existed) have no pre-game canon to restore. We can't
    tell authored values from play-driven ones, so we only reset the unambiguous runtime vitals to
    their engine defaults and clear transient combat state — worldbook/NPCs/inventory are left as-is."""
    pp = db / "PC" / "01_Physical.json"; phys = H.load_json(pp)
    if isinstance(phys, dict):
        phys.update({"hp": 100, "stamina": 100, "status_effects": [], "posture": "standing",
                     **H.NEED_INIT, "need_clock": None,
                     "outfit": dict(H.OUTFIT_INIT), "removed_at": "", "position_with": []})
        # outfit_desc/grooming are AUTHORED description, not runtime state — left alone here.
        H.save_json(pp, phys)
    mp = db / "PC" / "02_Mental.json"; ment = H.load_json(mp)
    if isinstance(ment, dict):
        ment["mental_state"] = 100
        H.save_json(mp, ment)

def _wipe_play_layer(db: Path):
    """Delete everything that is purely a PLAYTHROUGH artifact (transcript, recall/tag index, undo ring,
    Showrunner arcs) and reset the turn/date/event ledgers to their freshly-initialized empty form. The
    canon layers (World/PC/NPCs) are left alone — the caller restores those from the baseline."""
    import shutil
    shutil.rmtree(db / "Events" / "Eternal_Logs", ignore_errors=True)   # transcript + per-day raw logs
    shutil.rmtree(db / H.SNAP_DIR, ignore_errors=True)                    # per-turn undo ring
    shutil.rmtree(db / "Plot", ignore_errors=True)                      # Showrunner arcs
    for f in ("Recall_Index.json", "Tag_Aliases.json", "Tag_Postings.json",
              "Recall_Vectors.json",      # semantic sidecar — turn ids are per-playthrough, so vectors
                                          # from the old run must not survive into the new one
              "Story_Summary.json",       # folded chapters/acts describe a story that no longer happened
              "Canon_Rejected.json"):     # guard diagnostics are per-playthrough, like the transcript
        (db / "Index" / f).unlink(missing_ok=True)                      # recall/tag index → rebuilt lazily
    H.save_json(db / "Index" / "Turn_Index.json",                         # turn/date/day ledger → init default
              {"current_turn": 0, "current_date": "", "history": [], "schema_version": H.SCHEMA_VERSION})
    H.save_json(db / "Events" / "World_Chronicles.json", {"major_events": []})   # event ledger → init default
    # Bonds live under NPCs/ (a canon layer) but describe THIS playthrough's shared history, so a
    # baseline restore wouldn't necessarily clear them — a replay must start as strangers again.
    for bf in (db / "NPCs").glob("*/Bond.json"):
        bf.unlink(missing_ok=True)

def _wipe_build_mode(db: Path, mode: str):
    """Remove one Wingman co-builder thread and ALL its artifacts: the chat history, the per-turn
    raw build logs, and the undo snapshots. So a targeted reset clears the Wingman conversation
    that built a layer together with the layer itself — the canon and its build thread go as a pair,
    never leaving an orphan thread describing content that was just blanked (the 'reset Main Character
    → PC gone but Wingman history stays' report). mode ∈ BUILD_MODES (world/character/maincharacter)."""
    import shutil
    H.build_hist_path(db, mode).unlink(missing_ok=True)                   # Build/<mode>_history.json
    shutil.rmtree(H.build_root(db) / "Logs" / mode, ignore_errors=True)   # Build/Logs/<mode>/
    shutil.rmtree(H._build_snap_base(db, mode), ignore_errors=True)       # Build/Snapshots/<mode>/

def _blank_pc_layer(db: Path):
    """Empty the Main Character: rewrite PC/01,02,03 to the same blank slate a fresh campaign starts
    with (vitals reset, no name/profile/known_facts/inventory) so the author can rebuild the PC from
    scratch. Does NOT touch World or NPCs."""
    for rel, data in H.PC_INIT_LAYERS.items():
        fp = db / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        H.save_json(fp, json.loads(json.dumps(data)))   # deep copy so callers can't mutate the template

def _blank_npc_layer(db: Path):
    """Empty the cast: delete every NPC folder so no characters remain. Does NOT touch World or PC."""
    import shutil
    base = db / "NPCs"
    if base.is_dir():
        shutil.rmtree(base, ignore_errors=True)
    base.mkdir(parents=True, exist_ok=True)
