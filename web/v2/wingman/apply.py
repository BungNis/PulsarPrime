"""v2 phase 8A · §4 — confirm · read back · undo (contract `v2 เฟส 8A · สัญญากลาง` §4).

    confirm(db, ids, *, by="author", edits=None) -> [Result]   cards → author_write (ONE log row per skill confirmed
                                                               together) → read every value back from the real file
    reject(db, ids)                                            rejected · out of pending
    undo(db, seq)                                              the row's `before` written back through author_write
                                                               (a new row, op "wingman.undo") · stamps put back too
    read_back(db, file, key)                                   what the file holds right now ("open the real thing")
    log(db, room=None)                                         the Wingman's rows of _Durable/author_log.jsonl, newest first

⭐ Read back EVERY time (card_lane lesson: "told to write" ≠ "on disk") — the value read from the file after the write is
   compared with the card's `after` as it passed through JSON; a mismatch is a red "write failed", never a green tick.
⭐ One log: the Wingman's rows ARE author-log rows (8A.3) — so they survive an undo of a turn and a reset-play the same
   way every author edit does. World/rules/<kind>.json always goes through rulebook.lock (6D: the stamp in `_src`).
"""
import json
import re
from datetime import datetime
from pathlib import Path

from .. import rulebook as RB
from ..scene import SCHEMA as V2_SCHEMA
from . import cards as CARDS
from . import src as SRC

OP_PREFIX = "wingman."
UNDO_OP = "wingman.undo"
CONFIRMABLE = ("pending", "failed")


def _app():
    from web import app as A                       # lazy: web.app imports this package's callers
    return A


def _jsonish(v):
    return json.loads(json.dumps(v, ensure_ascii=False))


# ── the file, as it is ───────────────────────────────────────────────────────────────────────────────
def read_back(db, file: str, key: str) -> dict:
    """{"file","key","value","exists"} straight from disk (rules files: the world's own file, not the default)."""
    fp = Path(db) / file
    out = {"file": file, "key": key, "value": None, "exists": False}
    if not fp.is_file():
        return out
    txt = fp.read_text(encoding="utf-8")
    if not file.endswith(".json"):
        return dict(out, value=txt, exists=True) if key == "" else out
    try:
        node = json.loads(txt)
    except Exception:
        return dict(out, value=txt, exists=True) if key == "" else out
    for part in key_parts(file, key, node):
        if not isinstance(node, dict) or part not in node:
            return out
        node = node[part]
    return dict(out, value=node, exists=True)


def key_parts(file: str, key: str, obj=None) -> list:
    """SAVEFIX 12-23 · the ONE way a dot path is cut. Some tables have a dot INSIDE their keys (World/fills.json slots
    "pc.clothes" · state.json values "body.hp" · tally.json c …): a plain split wrote them as nested tables no reader knows.
    A key that is there is taken whole (the longest match); a new fill is always one key "<owner>.<slot>"."""
    ps = key.split(".") if key else []
    if file == "World/fills.json" and len(ps) >= 3 and ps[0] == "slots":
        return ["slots", ".".join(ps[1:3])] + ps[3:]
    out, node, i = [], obj, 0
    while i < len(ps):
        n = 1
        if isinstance(node, dict) and ps[i] not in node:
            n = next((j for j in range(len(ps) - i, 1, -1) if ".".join(ps[i:i + j]) in node), 1)
        p = ".".join(ps[i:i + n])
        out.append(p)
        node = node.get(p) if isinstance(node, dict) else None
        i += n
    return out


def _write_one(root, file: str, key: str, value, *, by: str) -> bool:
    """Put `value` at `file`/`key` under `root` (None = drop the key · the file when key ""). False = the rule book kept
    a higher-ranked value (rulebook.lock). Raises on a path that cannot hold the value."""
    from web.engine.storage import _atomic_write_json, save_text
    root = Path(root)
    kind = SRC.rules_kind(file)
    if kind is not None:
        return RB.lock(root, kind, key, value, by=by)
    fp = root / file
    if not file.endswith(".json") or key == "":
        if value is None:
            fp.unlink(missing_ok=True)
        elif file.endswith(".json"):
            _atomic_write_json(fp, value)
        else:
            save_text(fp, value)
        return True
    if fp.exists():
        obj = json.loads(fp.read_text(encoding="utf-8"))
        if not isinstance(obj, dict):
            raise ValueError(f"{file}: not a JSON object")
    elif value is None:
        return True
    else:
        obj = {"schema": V2_SCHEMA}               # v2 rule ⑥: a new file carries its schema (scene.read refuses one without)
    parts = key_parts(file, key, obj)
    node = obj
    for p in parts[:-1]:
        if p not in node:
            if value is None:
                return True
            node[p] = {}
        node = node[p]
        if not isinstance(node, dict):
            raise ValueError(f"{file}: {p} is not a table")
    if value is None:
        node.pop(parts[-1], None)
        # K6 (real model, 10-09): undoing a place the map skill CREATED took its keys away one by one and left
        # {"schema", "env": {}} on disk — the next play turn died in atlas.load_places (KeyError 'id'). A table emptied
        # by a removal goes too, and a file left with nothing but its schema is the file that did not exist before.
        for depth in range(len(parts) - 1, 0, -1):
            parent = obj
            for p in parts[:depth - 1]:
                parent = parent.get(p) if isinstance(parent, dict) else None
            if isinstance(parent, dict) and parent.get(parts[depth - 1]) == {}:
                parent.pop(parts[depth - 1])
            else:
                break
        if not any(k != "schema" for k in obj):
            fp.unlink(missing_ok=True)
            return True
    else:
        node[parts[-1]] = value
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, obj)
    return True


def _age_day(root, file: str, key: str, value) -> int | None:
    """AGEAT 12-29 · an age written in the middle of a story is true TODAY → the story minute to keep beside it (identity.json age_at,
    lifecycle.age_of). Without it the years since day 0 were added: a child made in the fifth year came of age years early."""
    if not re.fullmatch(r"Actors/[A-Za-z0-9_]{1,40}/identity\.json", str(file)):
        return None
    if not ((key == "age" and value is not None) or (key == "" and isinstance(value, dict) and value.get("age") is not None and "age_at" not in value)):
        return None
    from web.engine.clock import absolute_minutes
    fp = Path(root) / "Index" / "Turn_Index.json"
    now = int(absolute_minutes(json.loads(fp.read_text(encoding="utf-8")))) if fp.is_file() else 0
    return now if now >= 1440 else None                    # the first day is day 0


def _same(rb: dict, value) -> bool:
    return (not rb["exists"]) if value is None else (rb["exists"] and rb["value"] == value)


def _row_of(db, op: str, cards) -> dict:
    for r in sorted(_app().read_author_log(db), key=lambda r: r.get("seq", 0), reverse=True):
        if r.get("op") == op and r.get("cards") == cards:
            return r
    return {}


def _hms() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ── confirm ──────────────────────────────────────────────────────────────────────────────────────────
def confirm(db, ids, *, by: str = "author", edits=None) -> list:
    """Write the cards. `edits` {card_id: value} = the author changed the value first → that card's value is the
    author's (stamped `author`); an unchanged card is stamped `wingman`. Cards of one skill confirmed together are one
    author-log row. AuthorTurnInFlight (a play turn is running) is raised, nothing written."""
    A = _app()
    db = Path(db)
    edits = dict(edits or {})
    store = {c["id"]: c for c in CARDS.pending(db)}
    badge = [cid for cid in ids or [] if (store.get(cid) or {}).get("pcswap")]
    if badge:                               # PCSWAP 12-24 · the badge moves last and alone: it renames ids in the whole save
        from .. import pcswap as PS
        rest = [cid for cid in ids if cid not in badge]
        return (confirm(db, rest, by=by, edits=edits) if rest else []) + [PS.confirm(db, store[badge[-1]])]
    results, groups, order = {}, {}, []
    for cid in ids or []:
        c = store.get(cid)
        if c and c.get("import") and "<PC>" in json.dumps(edits.get(cid, c.get("after")), ensure_ascii=False):    # STCARD 12-31
            results[cid] = {"id": cid, "ok": False, "read_back_ok": False, "actual": None, "seq": None,
                            "at": _hms(), "error": "ใส่ชื่อตัวเอกในหน้าสรุปของการ์ดก่อน"}
            continue
        if c is None:
            results[cid] = {"id": cid, "ok": False, "read_back_ok": False, "actual": None, "seq": None,
                            "at": _hms(), "error": "unknown"}
            continue
        # the author may have set this since the card was built — check again, at the moment of writing
        if cid not in edits and not c.get("bundle") and (c.get("status") == "blocked_author"
                                 or CARDS.src_before(db, c["file"], c["key"]) == "author"):
            if c.get("status") != "blocked_author":
                CARDS.update(db, [dict(c, status="blocked_author", src_before="author")])
            results[cid] = {"id": cid, "ok": False, "read_back_ok": False, "actual": None, "seq": None,
                            "at": _hms(), "error": "blocked_author"}
            continue
        if c.get("status") not in CONFIRMABLE and not (cid in edits and c.get("status") == "blocked_author"):
            results[cid] = {"id": cid, "ok": False, "read_back_ok": False, "actual": None, "seq": None,
                            "at": _hms(), "error": "unknown"}
            continue
        if cid not in edits:                    # STALECARD 12-19 · the file moved on since the card was made / the value is already there
            fr = CARDS.freshness(db, c)         # (an author-edited value is the author's choice — it still writes)
            if fr == "stale":
                live = read_back(db, c["file"], c["key"])
                err = "stale: the value changed after this card was made"
                CARDS.update(db, [dict(c, status="failed", error=err)])
                results[cid] = {"id": cid, "ok": False, "read_back_ok": False,
                                "actual": live["value"] if live["exists"] else None, "seq": None,
                                "at": _hms(), "error": "stale"}
                continue
            if fr == "landed":
                CARDS.drop(db, [cid])
                results[cid] = {"id": cid, "ok": True, "read_back_ok": True, "actual": c.get("after"), "seq": None,
                                "at": _hms(), "error": None}
                continue
        g = (c.get("room"), c.get("skill"))
        if c.get("skill") == "agent":           # WINGAGENT W4 · G9 · one agent run confirmed together = ONE author-log row
            g = ("*", "agent", c.get("run"))    # across rooms (one "undo the whole task")
        if g not in groups:
            groups[g] = []
            order.append(g)
        groups[g].append(c)

    if order:                               # SAVEGUARD S3 · the last door: cards that would stop the game are not written
        try:                                # (every skill's cards and an author-edited value alike)
            from . import rehearse as RH
            stop, _ = RH.sift(db, {c["id"]: [{"file": c["file"], "key": c["key"],
                                              "value": _jsonish(edits[c["id"]]) if c["id"] in edits else c["after"]}]
                                   for g in order for c in groups[g]})
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.rehearse", e)
            stop = {}
        if stop:
            for g in list(order):
                for c in [c for c in groups[g] if c["id"] in stop]:
                    results[c["id"]] = {"id": c["id"], "ok": False, "read_back_ok": False, "actual": None, "seq": None,
                                        "at": _hms(), "error": stop[c["id"]]}
                    CARDS.update(db, [dict(c, status="failed", error=stop[c["id"]])])
                groups[g] = [c for c in groups[g] if c["id"] not in stop]
                if not groups[g]:
                    order.remove(g)

    if order:                               # WINGCLAUDE W4 · snapshot before a confirmed write (restore = ย้อนกลับ)
        try:
            from . import snapshot as SNAP
            SNAP.take(db, "confirm")
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.snapshot", e)
    for g in order:
        room, skill = g[0], g[1]
        group = groups[g]
        if room == "*":                         # W4 · the run's rooms: one → that room · several → "multi"
            rooms = sorted({c.get("room") for c in group})
            room = rooms[0] if len(rooms) == 1 else "multi"
        if skill == "agent":                    # WINGAGENT W2 · the agent's cards pass the save guard again at the moment
            from . import guard as G            # of writing (the save may have moved since they were proposed)
            errs = G.check(db, [{"file": c["file"], "key": c["key"],
                                 "value": _jsonish(edits[c["id"]]) if c["id"] in edits else c["after"]} for c in group])
            if errs:
                err = "guard: " + " · ".join(errs[:4])
                for c in group:
                    results[c["id"]] = {"id": c["id"], "ok": False, "read_back_ok": False, "actual": None, "seq": None,
                                        "at": _hms(), "error": err}
                CARDS.update(db, [dict(c, status="failed", error=err) for c in group])
                continue
        op = f"wingman.{room}.{skill}"
        extra = {"skill": skill, "room": room, "confirmed_by": by, "read_back_ok": False,
                 "cards": [c["id"] for c in group], "before": []}
        if skill == "agent":
            extra["run"] = group[0].get("run")
            extra["rooms"] = sorted({c.get("room") for c in group})
        part = {}

        def fn(root, group=group, extra=extra, part=part, skill=skill):
            for c in group:
                cid = c["id"]
                value = _jsonish(edits[cid]) if cid in edits else c["after"]
                stamp_by = "author" if cid in edits else "wingman"
                try:                                # FB9 F2 · the one door: a mark/unlock/outfit/card word the machine cannot
                    from .. import readcheck as RCK  # read is refused (with what to write instead) · a certain rewrite is saved AS it
                    value, gerrs = RCK.guard_write(root, c["file"], c["key"], value)
                except Exception:
                    gerrs = []
                if gerrs:
                    part[cid] = {"ok": False, "read_back_ok": False, "actual": None,
                                 "error": "🔴 ไม่บันทึก — เครื่องอ่านไม่ออก: " + " · ".join(dict.fromkeys(gerrs))[:600]}
                    continue
                was = read_back(root, c["file"], c["key"])
                was_src = SRC.exact(root, c["file"], c["key"])       # the stamp an undo must put back — read BEFORE
                try:
                    wrote = _write_one(root, c["file"], c["key"], value, by=stamp_by)
                except Exception as e:
                    part[cid] = {"ok": False, "read_back_ok": False, "actual": None, "error": f"{type(e).__name__}: {e}"}
                    continue
                if not wrote:
                    part[cid] = {"ok": False, "read_back_ok": False, "actual": None, "error": "blocked_author"}
                    continue
                extra["before"].append({"file": c["file"], "key": c["key"], "value": was["value"], "exists": was["exists"],
                                        "src": was_src, "card": cid})
                got = read_back(root, c["file"], c["key"])         # ⭐ from the real file, after the write
                rb_ok = _same(got, value)
                if rb_ok and SRC.rules_kind(c["file"]) is None:      # rules files: rulebook.lock stamped `_src`
                    # 8F · a card born of an import carries where it came from (via · src · url · revid) into the stamp
                    SRC.set(root, c["file"], c["key"], stamp_by, skill=skill, **(c.get("prov") or {}))
                part[cid] = {"ok": rb_ok, "read_back_ok": rb_ok, "actual": got["value"],
                             "error": None if rb_ok else "read_back_mismatch", "value": value}
            for c in group:                          # AGEAT 12-29 · a copied card keeps its source's day (skills/npc/clone.py)
                p = part.get(c["id"]) or {}
                day = _age_day(root, c["file"], c["key"], p.get("value")) if p.get("ok") and skill != "clone" else None
                if day is not None:
                    was, was_src = read_back(root, c["file"], "age_at"), SRC.exact(root, c["file"], "age_at")
                    _write_one(root, c["file"], "age_at", day, by="wingman")
                    extra["before"].append({"file": c["file"], "key": "age_at", "value": was["value"], "exists": was["exists"],
                                            "src": was_src, "card": c["id"]})
            # NPCGEN N3+ · a person the system drew (/สุ่มตัวละคร) gets its adult group even when mature mode hides it
            for c in group:
                m = re.fullmatch(r"Actors/([a-z0-9_]{1,40})/identity\.json", str(c["file"]))
                if skill == "gen" and m and c["key"] == "gen" and (part.get(c["id"]) or {}).get("ok"):
                    try:
                        from .skills.npc import gen as _GEN
                        hid = _GEN.hidden_intim(root, m.group(1))
                    except Exception:
                        hid = []
                    for k, v in hid:
                        f_ = f"Actors/{m.group(1)}/intim.json"
                        was = read_back(root, f_, k)
                        was_src = SRC.exact(root, f_, k)
                        if _write_one(root, f_, k, v, by="wingman"):
                            SRC.set(root, f_, k, "wingman", skill=skill)
                            extra["before"].append({"file": f_, "key": k, "value": was["value"], "exists": was["exists"],
                                                    "src": was_src, "card": c["id"]})
            extra["read_back_ok"] = bool(part) and all(p["read_back_ok"] for p in part.values())

        A.author_write(db, fn, op=op, by="wingman", extra=extra)     # AuthorTurnInFlight rises from here
        row = _row_of(db, op, extra["cards"])
        at = _hms()
        done, failed = [], []
        for c in group:
            p = part.get(c["id"]) or {"ok": False, "read_back_ok": False, "actual": None, "error": "not_written"}
            results[c["id"]] = {"id": c["id"], "ok": p["ok"], "read_back_ok": p["read_back_ok"], "actual": p["actual"],
                                "seq": row.get("seq"), "at": at, "error": p["error"]}
            if p["ok"]:
                done.append(c["id"])
            else:
                failed.append(dict(c, status="failed", error=p["error"]))
        CARDS.update(db, failed)
        CARDS.drop(db, done)
        gone = {}                               # RSET · a /ลบ bundle written → remember what went (refs.sweep after undos)
        for c in group:
            b = c.get("bundle") or {}
            if c["id"] in done and b.get("head"):
                for k, v in (b.get("gone") or {}).items():
                    gone.setdefault(k, []).extend(v or [])
        if gone:
            from .. import refs as REFS
            REFS.remember_gone(db, gone)
    if any((results.get(cid) or {}).get("ok") for cid in ids or []):   # W4 · health after the write batch
        try:
            from . import health as HE
            run_ = next((c.get("run") for c in store.values()
                         if c.get("skill") == "agent" and c.get("id") in (ids or [])), None)
            HE.after_write(db, run=run_)
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.health.after_confirm", e)
    return [results[cid] for cid in ids or [] if cid in results]


def reject(db, ids) -> list:
    """The author said no: rejected, out of pending."""
    store = {c["id"]: c for c in CARDS.pending(db)}
    out = [{"id": cid, "ok": cid in store, "status": "rejected" if cid in store else None,
            "error": None if cid in store else "unknown"} for cid in ids or []]
    CARDS.drop(db, [cid for cid in ids or [] if cid in store])
    return out


# ── undo ─────────────────────────────────────────────────────────────────────────────────────────────
def undo(db, seq) -> dict:
    """Write back the `before` of one Wingman row — a NEW row (op "wingman.undo", extra.undo_of = seq), history kept.
    Each value's stamp goes back to what it was (no stamp = never asked again). A row that is not the Wingman's (no
    `before`), or one already undone, is refused."""
    A = _app()
    db = Path(db)
    try:
        seq = int(seq)
    except Exception:
        return {"ok": False, "error": "unknown", "seq": None, "undo_of": seq, "read_back_ok": False, "results": [], "at": _hms()}
    rows = A.read_author_log(db)
    row = next((r for r in rows if r.get("seq") == seq), None)
    fail = lambda e: {"ok": False, "error": e, "seq": None, "undo_of": seq, "read_back_ok": False, "results": [], "at": _hms()}
    if row is None:
        return fail("unknown")
    if not str(row.get("op") or "").startswith(OP_PREFIX) or not isinstance(row.get("before"), list):
        return fail("not_wingman")
    if any(r.get("undo_of") == seq for r in rows):
        return fail("already_undone")
    from .. import pcswap as PS
    if PS.ids_moved(rows, seq):                 # PCSWAP 12-24 · its ids name other people now
        return fail("ย้ายป้าย PC ไปแล้วหลังงานนี้ ย้อนการย้ายป้ายก่อน")
    if isinstance(row.get("pcswap"), dict):
        return PS.undo(db, row)
    extra = {"skill": row.get("skill"), "room": row.get("room"), "confirmed_by": "author", "undo_of": seq,
             "read_back_ok": False, "cards": list(row.get("cards") or []), "before": []}
    res = []

    def fn(root):
        for b in reversed(row["before"]):                 # last write first — two cards on one key unwind in order
            f, k = b["file"], b["key"]
            value = b.get("value") if b.get("exists", b.get("value") is not None) else None
            was = read_back(root, f, k)
            extra["before"].append({"file": f, "key": k, "value": was["value"], "exists": was["exists"],
                                    "src": SRC.exact(root, f, k)})
            try:
                _write_one(root, f, k, value, by="author")      # the author's own undo — the rule book never refuses it
                SRC.put(root, f, k, b.get("src"))               # the stamp it had (None = never asked)
            except Exception as e:
                res.append({"file": f, "key": k, "value": value, "actual": None, "read_back_ok": False,
                            "error": f"{type(e).__name__}: {e}"})
                continue
            got = read_back(root, f, k)
            res.append({"file": f, "key": k, "value": value, "actual": got["value"], "read_back_ok": _same(got, value),
                        "error": None if _same(got, value) else "read_back_mismatch"})
        extra["read_back_ok"] = bool(res) and all(r["read_back_ok"] for r in res)

    A.author_write(db, fn, op=UNDO_OP, by="author", extra=extra)
    new = next((r for r in sorted(A.read_author_log(db), key=lambda r: r.get("seq", 0), reverse=True)
                if r.get("op") == UNDO_OP and r.get("undo_of") == seq), {})
    ok = extra["read_back_ok"]
    if ok:                                      # W4 · undo may have repaired a broken save
        try:
            from . import health as HE
            HE.after_write(db)
        except Exception:
            pass
    return {"ok": ok, "read_back_ok": ok, "seq": new.get("seq"), "undo_of": seq, "results": res, "at": _hms(),
            "error": None if ok else "read_back_mismatch"}


def log(db, room=None) -> list:
    """The Wingman's author-log rows (op "wingman.…"), newest first · `undone_by` = the seq of the row that undid it."""
    rows = [r for r in _app().read_author_log(db) if str(r.get("op") or "").startswith(OP_PREFIX)]
    undone = {r.get("undo_of"): r.get("seq") for r in rows if r.get("undo_of") is not None}
    out = [dict(r, undone_by=undone.get(r.get("seq"))) for r in rows if room is None or r.get("room") == room]
    return sorted(out, key=lambda r: r.get("seq", 0), reverse=True)
