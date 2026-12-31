"""v2 phase 8A · §6 — "who set this" for every value the Wingman can touch (contract `v2 เฟส 8A · สัญญากลาง` §6).

    World/rules/<kind>.json        the stamp lives in that file's own `_src` (rulebook · 6D) — one store per rule
    every other file               _Durable/wingman/src.json  {"<file>": {"<key>": {"by", "skill"?, "at"?, "turn"?}}}
                                   (key "" = the whole file)

A stamp has the 6D shape `{"by": "author"|"wingman"|"play", ...}` ranked by `rulebook.RANK`.
⚠️ No stamp = NEVER ASKED — not "the author set it empty" (calendar_declare lesson).
⚠️ The stamps never go into a card or Meta.json: those are sent into prompts; _Durable/ is not (and is outside the
   author scope, so a reset-play or an undo of a turn does not move it — the author log carries the values, this
   file carries who chose them).
"""
import json
from datetime import datetime
from pathlib import Path

from .. import rulebook as RB

DURABLE = "_Durable"
FP = ("wingman", "src.json")
BYS = ("author", "wingman", "play")


def _fp(db) -> Path:
    return Path(db).joinpath(DURABLE, *FP)


def rules_kind(file: str):
    """`World/rules/<kind>.json` → kind · anything else → None."""
    parts = str(file or "").split("/")
    if len(parts) == 3 and parts[0] == "World" and parts[1] == "rules" and parts[2].endswith(".json"):
        return parts[2][:-5]
    return None


def _load(db) -> dict:
    fp = _fp(db)
    if not fp.exists():
        return {}
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _save(db, d: dict):
    from web.engine.storage import _atomic_write_json
    fp = _fp(db)
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, d)


def _rules_src(db, kind) -> dict:
    try:
        return dict((RB.own(db, kind).get("_src") or {}))
    except Exception:
        return {}


def _chain(key: str) -> list:
    """"a.b.c" → ["a.b.c", "a.b", "a", ""] — a stamp on a parent covers its children."""
    parts = str(key or "").split(".") if key else []
    return [".".join(parts[:i]) for i in range(len(parts), 0, -1)] + [""]


def exact(db, file: str, key: str):
    """The stamp written on exactly this key (no parent lookup) — what an undo must put back."""
    kind = rules_kind(file)
    if kind is not None:
        s = _rules_src(db, kind).get(key)
    else:
        s = (_load(db).get(file) or {}).get(key)
    return dict(s) if isinstance(s, dict) else None


def is_repair(s) -> bool:
    """DEPTHMARK 12-28 · the "ซ่อมให้" button's stamp: the MACHINE wrote the words, the owner only pressed yes — it is not a
    value the owner typed, so it locks nothing (live: three marks repaired 12-11 could never be edited by the Wingman again)."""
    return isinstance(s, dict) and s.get("skill") == "repair"


def get(db, file: str, key: str):
    """The stamp that governs `file`/`key`: the key's own → its parent's → the whole file's ("") · None = never asked."""
    kind = rules_kind(file)
    table = _rules_src(db, kind) if kind is not None else (_load(db).get(file) or {})
    for k in _chain(key):
        s = table.get(k)
        if isinstance(s, dict) and s.get("by") and not is_repair(s):
            return dict(s)
    return None


def under(db, file: str, key: str) -> list:
    """Stamps on keys BELOW `key` in `file` (key "" = every key) — a write of a whole table would overwrite them."""
    kind = rules_kind(file)
    table = _rules_src(db, kind) if kind is not None else (_load(db).get(file) or {})
    pre = (key + ".") if key else ""
    return [dict(v, key=k) for k, v in table.items()
            if isinstance(v, dict) and k != key and k.startswith(pre) and not is_repair(v)]


def set(db, file: str, key: str, by: str, **kw) -> dict:
    """Stamp `file`/`key`. kw: skill · at (default now) · turn. Returns the stamp written."""
    if by not in BYS:
        raise ValueError(f"bad source {by!r}")
    stamp = {"by": by, **{k: v for k, v in kw.items() if v is not None}}
    stamp.setdefault("at", datetime.now().isoformat(timespec="seconds"))
    _put(db, file, key, stamp)
    return stamp


def put(db, file: str, key: str, stamp):
    """Write a stamp back exactly as it was (an undo) — None drops it."""
    if stamp is None:
        drop(db, file, key)
    else:
        _put(db, file, key, dict(stamp))


def _put(db, file, key, stamp):
    kind = rules_kind(file)
    if kind is not None:
        # the rulebook's own `_src` (6D): rulebook.lock writes it on every rule write; this path only puts a stamp back
        from ..scene import read, write
        fp = Path(db) / "World" / "rules" / f"{kind}.json"
        w = read(fp, {}) or {}
        w.setdefault("_src", {})[key] = {k: v for k, v in stamp.items() if k != "key"}
        write(fp, w)
        return
    d = _load(db)
    d.setdefault(file, {})[key] = {k: v for k, v in stamp.items() if k != "key"}
    _save(db, d)


def drop(db, file: str, key: str):
    kind = rules_kind(file)
    if kind is not None:
        from ..scene import read, write
        fp = Path(db) / "World" / "rules" / f"{kind}.json"
        w = read(fp, None)
        if w and key in (w.get("_src") or {}):
            w["_src"].pop(key, None)
            write(fp, w)
        return
    d = _load(db)
    if key in (d.get(file) or {}):
        d[file].pop(key, None)
        if not d[file]:
            d.pop(file, None)
        _save(db, d)


def all(db) -> list:
    """Every stamp: [{"file","key","by",...}] — the src.json ones, then each rules file's `_src`."""
    out = []
    for file, table in sorted(_load(db).items()):
        for key, s in sorted((table or {}).items()):
            if isinstance(s, dict):
                out.append({"file": file, "key": key, **s})
    for r in RB.sources(db):
        out.append({"file": f"World/rules/{r['kind']}.json", **{k: v for k, v in r.items() if k != "kind"}})
    return out
