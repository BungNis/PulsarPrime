"""v2 · Wingman — the conversation of one room (8A contract §7 /history).

`_Durable/wingman/chat_<room>.jsonl`, one row per round: {run, at, message, skill?, deep, answer, summary, cards:[ids],
trace:[events]}. _Durable/ because the conversation is not story state: a rewind of a play turn must not erase what the
author and the Wingman said (the edits themselves live in the author log, not here).
"""
import json, threading
from pathlib import Path

DIR = ("_Durable", "wingman")
ROOMS = ("world", "pc", "npc", "plot")
_LOCK = threading.Lock()


def path(db, room) -> Path:
    if room not in ROOMS:
        raise ValueError(f"unknown room: {room}")
    return Path(db).joinpath(*DIR) / f"chat_{room}.jsonl"


def append(db, room, row: dict) -> None:
    fp = path(db, room)
    line = json.dumps(row, ensure_ascii=False) + "\n"
    with _LOCK:
        fp.parent.mkdir(parents=True, exist_ok=True)
        with fp.open("a", encoding="utf-8") as f:     # append-only log: a torn last line is skipped on read
            f.write(line)


def _raw(db, room) -> list:
    fp = path(db, room)
    if not fp.is_file():
        return []
    rows = []
    for ln in fp.read_text(encoding="utf-8").splitlines():
        try:
            r = json.loads(ln)
        except Exception:
            continue
        if isinstance(r, dict):
            rows.append(r)
    return rows


def history(db, room, limit: int = 50) -> list:
    """The room's rounds, oldest first (the last `limit`). A round the author rewound (a `kind: rewind` row names it)
    is gone from here — the page, the talker's memory and the offerer all read this, so a rewound round is forgotten
    everywhere at once while the file itself stays append-only."""
    rows = _raw(db, room)
    gone = {x for r in rows if r.get("kind") == "rewind" for x in r.get("runs") or []}
    rows = [r for r in rows if r.get("kind") != "rewind" and r.get("run") not in gone]
    return rows[-int(limit):] if limit else rows


PAGE_ROUNDS = 100     # 10-18 older · the page opens on the newest 100 rounds; "load the 100 before" pages back


def page(db, room, rounds: int = PAGE_ROUNDS, before: str = None, since: str = None) -> tuple:
    """(rows, more) for the page — counted in ROUNDS the author started, not rows: a [save] (`kind: accept`) row rides
    with the round before it (it used to count against the old 50-row window, which is why round 1 was out of reach).
    `before` = the page older than that run · `since` = every row from that run on (a reload after a rewind keeps what
    the author paged back to; a run that is gone falls back to the newest page). `more` = older rows exist above."""
    rows = history(db, room, limit=0)
    ids = [r.get("run") for r in rows]
    if since is not None and since in ids:
        start = ids.index(since)
        return rows[start:], start > 0
    end = ids.index(before) if before is not None and before in ids else len(rows)
    start, n = end, 0
    while start > 0 and n < rounds:
        start -= 1
        if rows[start].get("kind") != "accept":
            n += 1
    while start > 0 and rows[start].get("kind") == "accept":   # a save row never opens a page without its round
        start -= 1
    return rows[start:end], start > 0
