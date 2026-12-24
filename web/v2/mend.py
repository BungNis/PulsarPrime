"""SAVEGUARD S5 (12-23) · play goes on with a damaged field: before a turn, a field holding a type the game cannot read is SET ASIDE
(taken out of its file, kept word for word in _Durable/setaside.json) and the player sees one small bar with a button to have the
Wingman mend it. Every reader is covered at once — the damage is gone from the file before anyone opens it.

    look(db)            [{file, key, value, stop}] — read only. The types are data/core/kinds.json, the same table the save guard uses
    set_aside(db, turn) (rows set aside, rows that stop play)

STOP — never set aside, the turn does not run: what the adult rule reads (intim.adult_card: **no age = an adult**, so dropping a broken
age would open the adult layer for a child; the height is its other signal), a person's own limits and refusal, and who the file belongs to.
Damage deeper than the table sees (a row inside a table) still stops the turn; v2host says so in the same bar.
"""
import json
import re
from datetime import datetime
from pathlib import Path

LOG = ("_Durable", "setaside.json")
KEEP = 200
STOP = {"identity.json": ("id", "age", "born_min", "race", "canon_minor"), "looks.json": ("height_cm",), "intim.json": ("offs", "refusal")}
_SEEN = {}


def _bad(rel: str, obj: dict, folder: str) -> list:
    from .wingman.guard import _typed
    out = [k for k, v in obj.items() if k != "schema" and _typed(rel, k, v)]
    vals = obj.get("values")
    if rel.endswith("/state.json") and isinstance(vals, dict):       # one spoiled number, not the whole body
        out += [("values", k) for k, v in vals.items() if isinstance(v, (dict, list)) or (isinstance(v, str) and not _number(v))]
    return out


def _number(s: str) -> bool:
    from .values import num
    try:
        num(s)
        return True
    except Exception:
        return False


def look(db) -> list:
    db, out = Path(db), []
    for top in ("Actors", "World", "Schedule"):
        for fp in sorted((db / top).rglob("*.json")) if (db / top).is_dir() else []:
            if ".bak" in fp.name:
                continue
            st = fp.stat()
            mark = (st.st_mtime_ns, st.st_size)
            if _SEEN.get(str(fp)) == mark:                          # known sound, unchanged since
                continue
            try:
                obj = json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                continue                                            # not JSON at all: the turn itself says so
            if not isinstance(obj, dict):
                continue
            rel = fp.relative_to(db).as_posix()
            bad = _bad(rel, obj, fp.parent.name)
            if not bad:
                if len(_SEEN) > 20000:
                    _SEEN.clear()
                _SEEN[str(fp)] = mark
            for k in bad:
                v = obj["values"][k[1]] if isinstance(k, tuple) else obj[k]
                key = ".".join(k) if isinstance(k, tuple) else k
                out.append({"file": rel, "key": key, "value": v, "stop": key in STOP.get(fp.name, ()) if rel.startswith("Actors/") else False,
                            "_path": k})
    return out


def _derive(rel: str, key, now_min: int):
    """What a body file cannot be without, when it can be told from where the file lies."""
    if rel.startswith("Actors/") and rel.endswith("/state.json"):
        return {"id": rel.split("/")[1], "owner": "actor", "t_min": int(now_min)}.get(key)
    return {} if re.match(r"Actors/[^/]+/rel/", rel) and key == "axes" else None


def set_aside(db, turn: int = 0, now_min: int = 0) -> tuple:
    from web.engine.storage import save_json
    db = Path(db)
    rows = look(db)
    stop = [r for r in rows if r["stop"]]
    if stop or not rows:
        return [], stop
    fp = db.joinpath(*LOG)
    try:
        log = json.loads(fp.read_text(encoding="utf-8")).get("rows") or []
    except Exception:
        log = []
    at = datetime.now().isoformat(timespec="seconds")
    log += [{"file": r["file"], "key": r["key"], "value": r["value"], "turn": turn, "at": at} for r in rows]
    fp.parent.mkdir(parents=True, exist_ok=True)
    save_json(fp, {"schema": "v2.0", "rows": log[-KEEP:]})          # the value is safe first, only then does it leave the file
    for rel in sorted({r["file"] for r in rows}):
        obj = json.loads((db / rel).read_text(encoding="utf-8"))
        for r in (r for r in rows if r["file"] == rel):
            k = r["_path"]
            if isinstance(k, tuple):
                obj[k[0]].pop(k[1], None)
                continue
            put = _derive(rel, k, now_min)
            if put is None:
                obj.pop(k, None)
            else:
                obj[k] = put
        save_json(db / rel, obj)
    return rows, []


def shown(db, rows: list) -> list:
    """The bar's rows: whose, which field, the old value short enough to hand to the Wingman."""
    out = []
    for r in rows[:12]:
        p = r["file"].split("/")
        who = p[1] if p[0] == "Actors" and len(p) > 2 else ""
        name = who
        try:
            name = str(json.loads((Path(db) / "Actors" / who / "identity.json").read_text(encoding="utf-8")).get("name") or who) if who else ""
        except Exception:
            pass
        out.append({"file": r["file"], "key": r["key"], "who": who, "name": name if isinstance(name, str) else who,
                    "was": json.dumps(r["value"], ensure_ascii=False)[:160]})
    return out
