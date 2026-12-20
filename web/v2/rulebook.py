"""v2 phase 6 · 6D.1 — the world's rule book (docs/plans/แผนมาตรฐานโลก 1 · v2 เฟส 6 · โลก 6D.1).

    data/world/rulebook.json       the KINDS of rule the machine knows (it knows kinds, never the rules themselves)
    data/<default>                 each kind's default numbers
    World/rules/<kind>.json        the world's own — a key here wins over the default · `_src` says who set each key

Four ways a rule becomes known, the first wins (1.1):  ① the author (locked) · ② the Wingman proposed and the author
confirmed · ③ met for the first time in play → the AI judged → the machine wrote it down and locked it · ④ the default.
A rule ③ wrote is listed by `born_during_play` (the author reviews it — phase 8) and the author may change or drop
any of them (4.4): from the next turn on, never rewriting old prose.

Kinds whose `use` is "stored" are kept with their source but the machine does not read them yet (the day length of a
planet: the whole clock still counts 1,440-minute days) — `check` says so out loud instead of pretending.
"""
import json
from pathlib import Path

from .scene import read, write

DATA = Path(__file__).resolve().parent / "data"
RANK = {"author": 0, "wingman": 1, "play": 2, "default": 3}


class RuleError(Exception):
    pass


def catalog() -> dict:
    return json.loads((DATA / "world" / "rulebook.json").read_text(encoding="utf-8"))


def kinds() -> dict:
    return catalog()["kinds"]


def _fp(db, kind):
    return Path(db) / "World" / "rules" / f"{kind}.json"


def default(kind: str) -> dict:
    k = kinds().get(kind)
    if k is None:
        raise RuleError(f"unknown rule kind {kind!r}")
    if not k.get("default"):
        return {}
    d = json.loads((DATA / k["default"]).read_text(encoding="utf-8"))
    return {x: v for x, v in d.items() if x not in ("schema", "about")}


# FB8 12-05 · live โลกไซไฟอวกาศต้นแบบ (copy) T13: the Wingman agent's whole-file Set wrote law.json the skill's PROPOSAL way
# ("crimes": [{id, th, sev}] · "books": [{faction, crime, sev, legal}]) instead of tables — the list replaced the whole
# default catalog (assault · theft … gone) and the first crime in play (the sneak scene's sexual_assault) crashed the turn:
# "law.crimes.sexual_assault: crimes is not a table" — the watched sneak never played. Read and written as tables, always.
def _crimes_tbl(v):
    if not isinstance(v, list):
        return v
    return {str(c["id"]): {k: x for k, x in c.items() if k != "id"} for c in v if isinstance(c, dict) and c.get("id")}


def _books_tbl(v):
    if not isinstance(v, list):
        return v
    out = {}
    for b in v:
        if not (isinstance(b, dict) and b.get("faction") and b.get("crime")):
            continue
        val = "legal" if b.get("legal") else b.get("sev")
        if val == "legal" or isinstance(val, int):
            out.setdefault(str(b["faction"]), {})[str(b["crime"])] = val
    return out


# FB8 12-08 · World/rules/travel.json (two real saves): the Wingman agent's whole-key Set wrote "methods" the skill's
# PROPOSAL way (a list of {id, th, kmh, on}) — atlas.leg_min then called .get() on the list and the SSE broke
# ("Error in input stream"). Read and written as the table {id: row}, always.
def _methods_tbl(v):
    if not isinstance(v, list):
        return v
    return {str(m["id"]): {k: x for k, x in m.items() if k != "id"} for m in v if isinstance(m, dict) and m.get("id")}


SHAPES = {"law": {"crimes": _crimes_tbl, "books": _books_tbl},
          "travel": {"methods": _methods_tbl}}


def shaped(kind: str, key: str, value):
    """A top-level key of `kind` in the table shape the engine reads (a list of rows → {id: row})."""
    f = SHAPES.get(kind, {}).get(key)
    return f(value) if f else value


def own(db, kind: str) -> dict:
    """The world's own file for `kind` (with `_src`), {} when it has none."""
    return {k: shaped(kind, k, v) for k, v in (read(_fp(db, kind), {}) or {}).items() if k != "schema"}


def _merge(base, over):
    """A world key replaces the default's — a dict merges key by key (law.books.council.theft overrides one crime)."""
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base.get(k), v) if k in base else v
        return out
    return over


def get(db, kind: str) -> dict:
    """default ⊕ the world's file (the `_src` bookkeeping stripped)."""
    w = own(db, kind) if db is not None else {}
    return _merge(default(kind), {k: v for k, v in w.items() if k != "_src"})


def source_of(db, kind: str, key: str) -> str:
    """Who set `key` (a dotted path): author · wingman · play · world (in the file, no note) · default."""
    w = own(db, kind)
    src = (w.get("_src") or {}).get(key)
    if src:
        return src["by"]
    node = w
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return "default"
        node = node[part]
    return "world"


def lock(db, kind: str, key: str, value, *, by: str, turn: int = None, why: str = "") -> bool:
    """Write one rule (dotted key) into the world's file and note who set it. A rule set by someone who ranks higher is
    kept (play never overwrites the author) → False. The ONE writer of World/rules/<kind>.json for new kinds."""
    if kind not in kinds():
        raise RuleError(f"unknown rule kind {kind!r}")
    if by not in RANK or by == "default":
        raise RuleError(f"bad source {by!r}")
    cur = source_of(db, kind, key)
    if cur in RANK and RANK[cur] < RANK[by]:
        return False
    w = own(db, kind)
    node = w
    parts = key.split(".")
    if len(parts) == 1:
        value = shaped(kind, parts[0], value)        # FB8 · a list-shaped crimes/books lands as a table
    for part in parts[:-1]:
        node = node.setdefault(part, {})
        if not isinstance(node, dict):
            raise RuleError(f"{kind}.{key}: {part} is not a table")
    if value is None:
        node.pop(parts[-1], None)                     # 4.4 · the author drops a rule: back to the default
    else:
        node[parts[-1]] = value
    src = w.setdefault("_src", {})
    if value is None:
        src.pop(key, None)
    else:
        src[key] = {"by": by, **({"turn": int(turn)} if turn is not None else {}), **({"why": str(why)[:120]} if why else {})}
    write(_fp(db, kind), w)
    return True


def sources(db) -> list:
    """Every rule a world/author/play set, with where it came from — the /ตรวจโลก list."""
    out = []
    for kind in kinds():
        w = own(db, kind)
        for key, s in sorted((w.get("_src") or {}).items()):
            out.append({"kind": kind, "key": key, **s})
    return out


def born_during_play(db) -> list:
    return [r for r in sources(db) if r["by"] == "play"]


def check(db) -> list:
    """Warnings, never errors (a strange world may mean it): a rules file of a kind the machine does not know · a
    stored-only kind the world changed from its default (the machine does not act on it yet)."""
    out = []
    folder = Path(db) / "World" / "rules"
    known = kinds()
    for fp in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        k = fp.stem
        if k not in known:
            out.append({"kind": k, "warn": "unknown_kind", "th": f"ไฟล์กฎ {fp.name} ไม่ใช่ชนิดที่เครื่องรู้จัก — ไม่มีใครอ่าน"})
            continue
        if known[k]["use"] == "stored":
            dflt = default(k)
            mine = {x: v for x, v in own(db, k).items() if x != "_src"}
            if any(dflt.get(x) != v for x, v in mine.items()):
                out.append({"kind": k, "warn": "stored_only",
                            "th": f"กฎ{known[k]['th']}ถูกตั้งไว้แล้ว แต่เครื่องยังไม่ได้ใช้ (เก็บพร้อมที่มา รอระบบที่อ่านมัน)"})
    return out
