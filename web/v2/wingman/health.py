"""WINGCLAUDE W4 (12-16) · save health — run the game's own readers over the save and report what breaks it.

No model call, no writes (except broken.json bookkeeping). check(db) ->
    {"ok": bool, "errors": [file: key — what is wrong], "warnings": [...], "gate": {level, red, yellow} | None, "at": ...}

Checked:
  · every JSON file in the author scope parses and is an object (skip .bak / _Durable)
  · files the game loads carry `schema` (scene.read raises without it)
  · atlas.load_places works · every parent / route endpoint exists
  · scene.Save(db) constructs · lore.core_lines works
  · World/opening.json: place exists in the map · `when` is readable (the same reader v2_begin uses)
  · gate.evaluate(db) (its result rides along; red gate items are NOT health errors by themselves)

broken.json (`_Durable/wingman/broken.json`) is written after a confirm that leaves the save broken and cleared when
a later check passes; the agent sees it as [SAVE BROKEN] on its next turn.
"""
import json
from datetime import datetime
from pathlib import Path

SCOPE_DIRS = ("World", "Actors", "Plot", "Schedule", "PP_Page")
BROKEN = ("_Durable", "wingman", "broken.json")
SCHEMA_FILES = ("Meta.json", "Setup_Flags.json", "World/town.json", "World/opening.json", "World/secrets.json",
                "World/routes.json", "World/lore.json", "World/calendar.json", "World/races.json",
                "World/jobs.json", "World/currency.json")
SCHEMA_SUFFIX = ("/identity.json", "/where.json", "/looks.json", "/persona.json", "/speech.json", "/goals.json",
                 "/intim.json", "/faction.json")


def _needs_schema(rel: str) -> bool:
    if rel in SCHEMA_FILES:
        return True
    if rel.startswith("World/places/") and rel.endswith(".json"):
        return True
    if rel.startswith("World/factions/") and rel.endswith("/faction.json"):
        return True
    if rel.startswith("Actors/") and rel.endswith(SCHEMA_SUFFIX):
        return True
    if rel.startswith(("Plot/", "Schedule/")) and rel.endswith(".json"):
        return True
    return False


def _iter_json(db: Path):
    for top in SCOPE_DIRS:
        root = db / top
        if not root.is_dir():
            continue
        for fp in sorted(root.rglob("*.json")):
            if ".bak" in fp.name or "_Durable" in fp.parts:
                continue
            yield fp.relative_to(db).as_posix(), fp
    for f in ("Meta.json", "Setup_Flags.json"):
        fp = db / f
        if fp.is_file():
            yield f, fp


def check(db) -> dict:
    db = Path(db)
    errors, warnings = [], []

    # 1 · JSON parses + object + schema on the files the game loads
    for rel, fp in _iter_json(db):
        try:
            obj = json.loads(fp.read_text(encoding="utf-8"))
        except Exception as e:
            errors.append(f"{rel}: JSON is broken — {str(e)[:100]}")
            continue
        if not isinstance(obj, dict):
            errors.append(f"{rel}: top level is {type(obj).__name__}, must be a JSON object")
            continue
        if _needs_schema(rel) and "schema" not in obj:
            errors.append(f"{rel}: missing `schema` (the v2 reader refuses a file without it)")

    # 2 · places + routes
    places = {}
    try:
        from web.v2 import atlas
        places = atlas.load_places(db) or {}
    except Exception as e:
        errors.append(f"map: atlas.load_places failed — {type(e).__name__}: {str(e)[:180]}")
    for pid, p in (places or {}).items():
        par = p.get("parent") if isinstance(p, dict) else None
        if par and par not in places:
            errors.append(f"World/places/{pid}/place.json: parent {par!r} does not exist")
    rfp = db / "World" / "routes.json"
    if rfp.is_file():
        try:
            raw = json.loads(rfp.read_text(encoding="utf-8"))
            for r in (raw.get("routes") or []) if isinstance(raw, dict) else []:
                if not isinstance(r, dict):
                    continue
                for end in ("a", "b"):
                    if r.get(end) and r.get(end) not in places:
                        errors.append(f"World/routes.json: route {r.get('id') or '?'} points to unknown place {r.get(end)!r}")
        except Exception as e:
            if "JSON is broken" not in " ".join(errors):
                errors.append(f"World/routes.json: cannot be read — {type(e).__name__}: {str(e)[:120]}")

    # 3 · the game's own Save reader
    try:
        from web.v2 import scene
        scene.Save(db)
    except Exception as e:
        errors.append(f"save readers failed (scene.Save) — {type(e).__name__}: {str(e)[:200]}")

    # 4 · lore core lines
    try:
        from web.v2 import lore
        _lines, need = lore.core_lines(db)
        if need > getattr(lore, "CORE_CAP", 10 ** 9):
            warnings.append(f"World/lore.json: core entries are {need}/{getattr(lore, 'CORE_CAP', '?')} chars — the narrator misses the tail")
    except Exception as e:
        errors.append(f"World/lore.json: reader failed — {type(e).__name__}: {str(e)[:160]}")

    # 5 · opening (place exists · when is readable · text)
    ofp = db / "World" / "opening.json"
    if ofp.is_file():
        try:
            op = json.loads(ofp.read_text(encoding="utf-8"))
            if isinstance(op, dict):
                pl = str(op.get("place") or "").strip()
                if pl and pl not in places:
                    errors.append(f"World/opening.json: place {pl!r} does not exist in the map")
                try:
                    from web.v2.wingman import gate
                    w = gate.opening_when(op)
                    if w.get("bad"):
                        errors.append("World/opening.json: `when` cannot be read — " + ", ".join(map(str, w["bad"])))
                except Exception:
                    pass
        except Exception as e:
            if "World/opening.json: JSON is broken" not in " ".join(errors):
                errors.append(f"World/opening.json: {type(e).__name__}: {str(e)[:120]}")

    # 6 · start gate (context, not an error by itself)
    gate_ev = None
    try:
        from web.v2.wingman import gate
        gate_ev = gate.evaluate(db)
    except Exception as e:
        errors.append(f"start gate failed — {type(e).__name__}: {str(e)[:140]}")

    gate_sum = None
    if isinstance(gate_ev, dict):
        L = lambda x: (x or {}).get("th") or (x or {}).get("en") or ""
        gate_sum = {"level": gate_ev.get("level"),
                    "red": [L(i.get("label")) for i in gate_ev.get("items") or [] if i.get("level") == "red" and i.get("missing")],
                    "yellow": [L(i.get("label")) for i in gate_ev.get("items") or [] if i.get("level") == "yellow" and i.get("missing")]}
    return {"ok": not errors, "errors": errors, "warnings": warnings, "gate": gate_sum,
            "at": datetime.now().isoformat(timespec="seconds")}


# ── broken.json bookkeeping ────────────────────────────────────────────────────────────────────────────────────
def broken_path(db) -> Path:
    return Path(db).joinpath(*BROKEN)


def broken_read(db):
    try:
        d = json.loads(broken_path(db).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def broken_write(db, errors, warnings=None, run=None):
    fp = broken_path(db)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps({"errors": list(errors or [])[:20], "warnings": list(warnings or [])[:10],
                              "at": datetime.now().isoformat(timespec="seconds"), "run": run},
                             ensure_ascii=False, indent=1), encoding="utf-8")


def broken_clear(db):
    try:
        broken_path(db).unlink(missing_ok=True)
    except Exception:
        pass


def after_write(db, run=None) -> dict:
    """Run after a confirm: healthy → clear broken.json · broken → write it for the agent/UI."""
    res = check(db)
    if res.get("ok"):
        broken_clear(db)
    else:
        broken_write(db, res.get("errors") or [], res.get("warnings") or [], run=run)
    return res
