"""v2 · the campaign menu's "reset main character" / "reset characters" on a v2 save (10-10 · เจ้านาย: "ปุ่มรีเซ็ท
ตัวละครหลัก และตัวละครไม่ทำงาน").

🩸 The two buttons were v1's: they blanked PC/ and NPCs/ — folders a v2 save never reads — and answered ok, so the page
said "reset" and every person was still there. A v2 save keeps each person under Actors/<id>/ ("pc" = the main
character) and a brand-new save has no Actors/pc at all (newsave.py), so the blank slate is: the folder gone.
  scope pc  → Actors/pc · every NPC's rel/pc.json + intim/pc.json
  scope npc → every Actors/<id> but pc · rel/<id> + intim/<id> in whoever is left · live Schedule cards they own ·
              a place's owner.actual that names them (the place stays; its owner is read up the tree again)
  both      → the Wingman room that built the layer: chat_<room> · its waiting cards · its offers · src stamps of the
              files that went (a thread is wiped only with its own layer — memory reset_scope)
Schedule cards owned by "pc" stay on a pc reset: the new main character is "pc" too, and those are the world room's
deadlines (W9), not the old PC's.
The caller (web/app.py api_campaigns_reset_character): backup() → the playthrough back to the start (outside an
author block — a rollback is not an author edit) → blank() inside one author block, so it is logged like every edit.
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

PC = "pc"
ROOM = {"pc": "pc", "npc": "npc"}
BACKUP = ("_Durable", "reset_backup")          # ONE copy, the newest — the reset buttons kept none before
_NOT_BACKED = ("Snapshots",)                     # the undo ring: dropped by the reset itself, and the biggest folder


def _load(fp: Path):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def _dump(fp: Path, obj):
    fp = Path(fp)
    tmp = fp.with_name(fp.name + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, fp)


def backup(db, scope: str, slot: str = None) -> Path:
    """The whole save as it stands, into _Durable/reset_backup/ (the previous backup is replaced). → that folder.
    10-18 · slot = another folder name starting with reset_backup (reset-play keeps its own: reset_backup_play) — so a
    reset-play never replaces the reset-character copy; every reset_backup* folder is left out of every backup."""
    db = Path(db)
    dst = db / BACKUP[0] / (slot if slot and slot.startswith(BACKUP[1]) else BACKUP[1])
    tmp = dst.with_name(dst.name + ".partial")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)

    def skip(d, names):                          # never a backup inside the backup
        return [n for n in names if Path(d) == db / BACKUP[0] and n.startswith(BACKUP[1])]

    for item in db.iterdir():
        if item.name in _NOT_BACKED:
            continue
        if item.is_dir():
            shutil.copytree(item, tmp / item.name, ignore=skip)
        elif not item.name.endswith(".tmp"):
            shutil.copy2(item, tmp / item.name)
    _dump(tmp / "reset_backup.json", {"at": datetime.now().isoformat(timespec="seconds"), "scope": scope,
                                      "how": "copy every folder back over the save (stop the server first)"})
    shutil.rmtree(dst, ignore_errors=True)
    os.replace(tmp, dst)
    return dst


def gone_ids(db, scope: str) -> list:
    """The Actors ids a reset of `scope` removes."""
    actors = Path(db) / "Actors"
    have = sorted(d.name for d in actors.iterdir() if d.is_dir()) if actors.is_dir() else []
    return [a for a in have if a == PC] if scope == "pc" else [a for a in have if a != PC]


def blank(db, scope: str, say: bool = True) -> dict:
    """Remove the layer and everything that points at it. → counts (for the reply and the tests).
    RSET 10-13 (W24): what goes with a removed person is refs.plan's — the same rule the Wingman's /ลบ uses — so their
    secrets, story-beat roles, opening line-up, routes and crimes go too (only Actors/ + schedule + owners did before).
    Names they leave in free text are reported (`names_left`), never rewritten."""
    from . import refs as REFS
    if scope not in ROOM:
        raise ValueError(f"bad scope {scope!r}")
    db = Path(db)
    actors = db / "Actors"
    gone = gone_ids(db, scope)
    names = REFS.names_of(db, [("actor", a) for a in gone])
    p = REFS.plan(db, [("actor", a) for a in gone if a != PC]) if scope == "npc" else {"writes": [], "gone": {}}
    w = p["writes"]
    cards = sum(1 for x in w if x["file"].startswith("Schedule/active/") and x["key"] == "" and x["value"] is None)
    places = sum(1 for x in w if x["file"].startswith("World/places/") and x["key"] == "owner.actual")
    plot = any(x["file"].startswith("World/plot/") for x in w)
    REFS.apply(db, w)
    for a in gone:
        shutil.rmtree(actors / a, ignore_errors=True)      # what refs cannot write: knows.jsonl and the folder itself
    links = 0
    for d in (actors.iterdir() if actors.is_dir() else []):
        for sub in ("rel", "intim"):
            for a in gone:
                fp = d / sub / f"{a}.json"
                if fp.is_file():
                    fp.unlink()
                    links += 1
    links += sum(1 for x in w if "/rel/" in x["file"] or "/intim/" in x["file"])
    for junk in ("PC", "NPCs"):                  # what the v1 buttons left in a v2 save — nothing reads them
        shutil.rmtree(db / junk, ignore_errors=True)
    if p["gone"]:
        REFS.remember_gone(db, p["gone"])
    out = {"scope": scope, "removed": gone, "links": links, "cards": cards, "places": places,
           "wingman": wipe_room(db, ROOM[scope], gone), "agent": wipe_agent(db, scope, gone, say=say),
           "names_left": REFS.name_hits(db, names)}
    if plot:                                     # the plot room's talk was about people who are gone
        out["wingman_plot"] = wipe_room(db, "plot", [])
    return out


# ── R1 12-04 · the agent Wingman keeps ONE thread (thread.jsonl) + what it carries between turns (todo · onboard · the
# work order) — the reset buttons knew only the old rooms' chat_<room>.jsonl, so after a reset the agent still read the
# old PC/cast in its history and its open tasks could build them again. The same rule as the old rooms: the talk goes
# with its layer. A run tagged ONLY with the layer → taken out of the thread (a kind:rewind row · the file stays
# append-only) · a run that also touched another layer stays · one row says the reset happened (the agent reads it) ·
# the task list goes (เคาะ Q2: all of it) · the onboarding "leave it" answers of the layer go · an open work order of
# the layer is cancelled · a waiting card that names a removed person goes.
LAYER = {"pc": ("pc",), "npc": ("npc",), "plot": ("plot",)}
SAID = {"pc": "ผู้เขียนกดรีเซ็ตตัวละครหลักในเมนู — ตัวละครหลักเดิมถูกลบแล้ว",
        "npc": "ผู้เขียนกดรีเซ็ตตัวละครในเมนู — ตัวละครทั้งหมด (ยกเว้นตัวละครหลัก) ถูกลบแล้ว",
        "plot": "ผู้เขียนกดรีเซ็ตพล็อตในเมนู — พล็อตเดิมทั้งหมดถูกลบแล้ว"}
SLOT = {"pc": ("pc.",), "npc": ("npc.", "npc:"), "plot": ("plot", "arc", "beat")}
BRIEF_KIND = {"pc": ("player",), "npc": ("person",), "plot": ("plot",)}


def _in_layer(tag: str, layer: str) -> bool:
    return any(tag == t or tag.startswith(t + ":") for t in LAYER[layer])


def wipe_agent(db, layer: str, gone=(), say: bool = True) -> dict:
    """SHAREKIT 12-05 · say=False: no "the author reset X" row — the world reset (worldlock.py) writes ONE row of its
    own instead of three that each name a different button."""
    from .wingman import agent as AG
    db = Path(db)
    w = db / "_Durable" / "wingman"
    out = {"runs": 0, "todo": False, "skipped": 0, "brief": False, "cards": 0}
    if not w.is_dir():
        return out
    now = datetime.now().isoformat(timespec="seconds")
    from .wingman import runs as RU
    RU.clear(db)                                   # WINGKEEP · a paused job was about what is now gone
    rows = AG.thread_rows(db)
    drop = [r["run"] for r in rows if r.get("tags") and all(_in_layer(t, layer) for t in r["tags"])]
    if drop:
        AG._log(db, {"kind": "rewind", "at": now, "runs": drop, "reason": "reset." + layer})
    out["runs"] = len(drop)
    if say and (rows or drop):
        AG._log(db, {"run": "reset_" + datetime.now().strftime("%H%M%S%f"), "at": now, "room": "all", "kind": "reset",
                     "message": "(รีเซ็ตจากเมนู)", "answer": SAID[layer], "tags": [layer], "cards": [], "trace": [
                         {"type": "answer", "text": SAID[layer]}]})
    fp = w / "todo.json"
    if fp.is_file():
        fp.unlink()
        out["todo"] = True
    ob = _load(w / "onboard.json")
    if isinstance(ob, dict):
        sk = [x for x in ob.get("skipped") or [] if not str(x).startswith(SLOT[layer])]
        out["skipped"] = len(ob.get("skipped") or []) - len(sk)
        _dump(w / "onboard.json", {**ob, "skipped": sk, "asks": 0, "ask": None})
    b = AG.brief_open(db)
    if b and b.get("kind") in BRIEF_KIND[layer]:
        AG.brief_write(db, {**b, "status": "cancel", "why": "reset." + layer})
        out["brief"] = True
    if gone:
        pend = _load(w / "pending.json")
        if isinstance(pend, dict) and isinstance(pend.get("cards"), list):
            ids = [f'"{g}"' for g in gone]
            keep = [c for c in pend["cards"] if not any(i in json.dumps(c.get("after"), ensure_ascii=False) for i in ids)]
            out["cards"] = len(pend["cards"]) - len(keep)
            if out["cards"]:
                _dump(w / "pending.json", {**pend, "cards": keep})
    return out


def wipe_room(db, room: str, gone) -> dict:
    """The Wingman room that built the layer — its chat, its waiting cards, its offers — and the src stamps of the
    files that no longer exist. _Durable/ is outside the author log on purpose (chatlog.py), so this is not logged."""
    w = Path(db) / "_Durable" / "wingman"
    out = {"chat": False, "cards": 0, "offers": 0, "stamps": 0}
    if not w.is_dir():
        return out
    prefixes = tuple(f"Actors/{a}/" for a in gone)
    fp = w / f"chat_{room}.jsonl"
    if fp.is_file():
        fp.unlink()
        out["chat"] = True
    pend = _load(w / "pending.json")
    if isinstance(pend, dict) and isinstance(pend.get("cards"), list):
        keep = [c for c in pend["cards"] if not (isinstance(c, dict) and
                (c.get("room") == room or str(c.get("file") or "").startswith(prefixes)))]
        out["cards"] = len(pend["cards"]) - len(keep)
        if out["cards"]:
            _dump(w / "pending.json", {**pend, "cards": keep})
    offers = _load(w / "offers.json")
    if isinstance(offers, dict):
        keep = {k: v for k, v in offers.items() if not (isinstance(v, dict) and v.get("room") == room)}
        out["offers"] = len(offers) - len(keep)
        if out["offers"]:
            _dump(w / "offers.json", keep)
    src = _load(w / "src.json")
    if isinstance(src, dict):
        keep = {k: v for k, v in src.items() if not str(k).startswith(prefixes)}
        out["stamps"] = len(src) - len(keep)
        if out["stamps"]:
            _dump(w / "src.json", keep)
    return out


def blank_plot(db, say: bool = True) -> dict:
    """RSET 10-13 · the menu's "reset plot" (เจ้านาย: "เพิ่มปุ่มรีเซ็ตพล็อต" · ❓2 ก. = everything, premise too): the arcs
    file (premise · tempo · arcs) · every beat file · what play did with them (state.json) · their schedule cards (pb_ ·
    or any card tied to a beat) · the plot room's chat/cards/offers. The world, the people, the cover stay. The caller
    holds the author block (logged like any edit — a reset-play afterwards does not bring the plot back)."""
    from . import refs as REFS
    db = Path(db)
    plot = db / "World" / "plot"
    beats = sorted(REFS._beats(db))
    removed = []
    for fp in [plot / "arcs.json", plot / "state.json"] + sorted((plot / "beats").glob("*.json") if (plot / "beats").is_dir() else []):
        if fp.is_file():
            fp.unlink()
            removed.append(fp.relative_to(db).as_posix())
    cards = 0
    live = db / "Schedule" / "active"
    for fp in sorted(live.glob("*.json")) if live.is_dir() else []:
        c = _load(fp)
        tied = isinstance(c, dict) and (fp.stem.startswith("pb_") or c.get("kind") == "beat"
                                        or isinstance(c.get("plot"), dict))
        if tied:
            fp.unlink()
            cards += 1
    if beats:
        REFS.remember_gone(db, {"beat": beats})
    return {"files": removed, "beats": len(beats), "cards": cards, "wingman": wipe_room(db, "plot", []),
            "agent": wipe_agent(db, "plot", beats, say=say)}
