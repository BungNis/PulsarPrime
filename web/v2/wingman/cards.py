"""v2 phase 8A · §3 — edit cards: a skill's Writes turned into what the author sees and confirms (contract §3).

    build(db, writes, *, skill, room, run, job=None) -> [Card]     before (the file as it is now) · after · op · status
    pending(db) / add(db, cards) / drop(db, ids)                    _Durable/wingman/pending.json {"cards": [...]}

⭐ A value whose stamp says the AUTHOR set it is never overwritten by a skill: the card is `blocked_author` (shown grey,
   "the author already set this") — and a write that would replace a whole table holding an author-set key below it is
   blocked the same way. A card that changes nothing is `noop` (never shown, never stored).
"""
import json
import secrets
import threading
from datetime import datetime
from pathlib import Path

from . import registry as REG
from . import src as SRC

PENDING = ("_Durable", "wingman", "pending.json")
STATUSES = ("pending", "blocked_author", "noop", "applied", "rejected", "failed")
_LOCK = threading.Lock()


class CardError(ValueError):
    pass


def _jsonish(v):
    """The value as it will read back from disk (tuples → lists, int keys → str …)."""
    return json.loads(json.dumps(v, ensure_ascii=False))


def op_of(before, after) -> str:
    if after is None:
        return "remove"
    if before is None:
        return "add"
    return "edit"


def src_before(db, file: str, key: str):
    """Who set it — the key's stamp (or its parent's) · "author" when any key BELOW it is the author's (a whole-table
    write would overwrite that too) · None = never asked."""
    s = SRC.get(db, file, key)
    if s and s.get("by") == "author":
        return "author"
    if any(x.get("by") == "author" for x in SRC.under(db, file, key)):
        return "author"
    return s.get("by") if s else None


LOOK_WORDS = ("skin", "face", "beard", "note")


def shaped(file: str, key: str, value):
    """BEARDFIX 12-18 · a looks.json words field written in another shape (live: the agent's Set sent beard as
    {color, style} like hair — the narrator then died on every turn) lands as the words the engine reads."""
    if not (str(file).startswith("Actors/") and str(file).endswith("/looks.json")):
        return value
    from .. import looks as LK
    if key in LOOK_WORDS and not isinstance(value, str) and value is not None:
        return LK.words(value)
    if key == "" and isinstance(value, dict):
        return {k: (LK.words(v) if k in LOOK_WORDS and not isinstance(v, str) and v is not None else v)
                for k, v in value.items()}
    return value


def build(db, writes, *, skill: str, room: str, run: str, job=None) -> list:
    """One Card per Write. A malformed Write (§2) raises CardError — the skill's output is wrong, not the save."""
    from . import apply as AP
    db = Path(db)
    out = []
    now = datetime.now().isoformat(timespec="seconds")
    from . import readable as RD                 # MAPFIX B 12-04 · the card in words a newcomer reads
    names = RD.Names(db, writes)
    for i, w in enumerate(writes or []):
        errs = REG.write_errors(w)
        if errs:
            raise CardError(f"write[{i}]: " + "; ".join(errs))
        rb = AP.read_back(db, w["file"], w["key"])
        before = rb["value"] if rb["exists"] else None
        after = _jsonish(shaped(w["file"], w["key"], w["value"]))
        sb = src_before(db, w["file"], w["key"])
        op = op_of(before, after)
        bundle = w.get("bundle") if isinstance(w.get("bundle"), dict) else None
        if sb == "author" and not bundle:       # RSET · a removal the author ASKED for (/ลบ) is not blocked by their stamp
            status = "blocked_author"
        elif before == after:
            status = "noop"
        else:
            status = "pending"
        out.append({"id": "c_" + secrets.token_hex(4), "run": run, "job": job, "skill": skill, "room": room,
                    "file": w["file"], "key": w["key"], "op": op, "before": before, "after": after,
                    "address": dict(w["address"]),
                    # removing · a whole file — one at a time, never inside "confirm all" (§2)
                    # a whole file is big — except a story beat's schedule card (8E real model: 6 of them waited for a press
                    # nobody makes, so no beat ever reached play): it is derived from the beat the author sees on its own card ·
                    # W9 (real model, same trap): a /กำหนดการ card (wa_) is one small card the author just agreed to
                    "big": bool(w.get("big")) or op == "remove" or (w["key"] == "" and not str(w["file"]).startswith(
                        ("Schedule/active/pb_", "Schedule/active/wa_"))),
                    "src_before": sb, "status": status, "created": now,
                    **({"view": vw} if (vw := RD.view(db, w["file"], w["key"], after, before, names)) else {}),
                    **({"bundle": _jsonish(bundle)} if bundle else {})})
    return out


# ── the waiting cards (survive a reload) ─────────────────────────────────────────────────────────────
def _fp(db) -> Path:
    return Path(db).joinpath(*PENDING)


def _load(db) -> list:
    fp = _fp(db)
    if not fp.exists():
        return []
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return []
    return [c for c in (d.get("cards") or []) if isinstance(c, dict)] if isinstance(d, dict) else []


def _save(db, cards: list):
    from web.engine.storage import _atomic_write_json
    fp = _fp(db)
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, {"cards": cards})


def pending(db, room=None) -> list:
    """The cards waiting for the author (oldest first) — `room` narrows to one room. BOOK BK3 · a card another room's
    skill made for this room's press (`via`) waits here too: the round that asked for it shows it, saves it, rewinds it."""
    return [c for c in _load(db) if room is None or c.get("room") == room or c.get("via") == room]


def get(db, cid: str):
    return next((c for c in _load(db) if c.get("id") == cid), None)


def add(db, cards) -> list:
    """Store cards to wait for the author (a noop is never stored; a card with the same id is replaced). Returns the
    cards stored."""
    keep = [dict(c) for c in cards or [] if c.get("status") != "noop"]
    with _LOCK:
        cur = _load(db)
        ids = {c["id"] for c in keep}
        _save(db, [c for c in cur if c.get("id") not in ids] + keep)
    return keep


def update(db, cards) -> None:
    """Replace stored cards by id (a status change) — a card not stored is left out."""
    by = {c["id"]: dict(c) for c in cards or []}
    with _LOCK:
        cur = _load(db)
        _save(db, [by.get(c.get("id"), c) for c in cur])


def drop(db, ids) -> int:
    """Take cards out of pending. Returns how many went."""
    ids = set(ids or [])
    with _LOCK:
        cur = _load(db)
        keep = [c for c in cur if c.get("id") not in ids]
        if len(keep) != len(cur):
            _save(db, keep)
    return len(cur) - len(keep)


# STALECARD 12-19 · a card is judged against the live file: its value already there (landed) or the file moved on
# since the card was made (stale) — a stale card must never be laid on the agent's view nor overwrite newer data.
def freshness(db, card) -> str:
    """"fresh" | "landed" (live == after) | "stale" (live != before). A bundle card is never judged; an error = fresh."""
    try:
        if not isinstance(card, dict) or card.get("bundle"):
            return "fresh"
        from . import apply as AP
        rb = AP.read_back(db, card["file"], card["key"])
        live = _jsonish(rb["value"]) if rb["exists"] else None
        after, before = card.get("after"), card.get("before")
        if live == after:
            return "landed"
        if live != before:
            return "stale"
        return "fresh"
    except Exception:
        return "fresh"


def sweep(db) -> list:
    """STALECARD 12-19 · drop pending cards whose value already landed. Returns the dropped ids."""
    with _LOCK:
        cur = _load(db)
        gone = [c["id"] for c in cur if c.get("status") == "pending" and freshness(db, c) == "landed"]
        if gone:
            _save(db, [c for c in cur if c.get("id") not in set(gone)])
    return gone
