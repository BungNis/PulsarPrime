"""v2 · read/write one owner's walked state — atomic, one owner one file (plan 0.4 ② ③).

    Actors/<id>/state.json     {"schema": "v2.state.1", "owner", "id", "race", "t_min", "values",
                                "cell", "armed", "queue", "day", "emitted", "held"?}
Numbers are exact Fractions in memory and int / "a/b" on disk (values.dump_num), so a state read
back is byte-identical to the one written — the property catch-up is tested on.
"""
import json
from fractions import Fraction
from pathlib import Path

from .values import num, dump_num

SCHEMA = "v2.state.1"
OWNER_DIRS = {"actor": "Actors", "faction": "World/factions", "place": "World/places", "world": "World"}


def _enc(v):
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float, Fraction)):
        return dump_num(v)
    if isinstance(v, dict):
        return {k: _enc(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_enc(x) for x in v]
    return v


def _dec_values(d):
    return {k: (v if isinstance(v, bool) else num(v)) for k, v in (d or {}).items()}


def encode(state: dict) -> dict:
    cell = state.get("cell")
    return {"schema": SCHEMA, "owner": state["owner"], "id": state["id"], "race": state.get("race"),
            "t_min": state["t_min"], "values": _enc(state["values"]),
            "cell": None if cell is None else {
                "start": cell["start"], "len": cell["len"], "rate": _enc(cell["rate"]),
                "cap": {k: [_enc(a), _enc(b)] for k, (a, b) in cell["cap"].items()},
                "parts": {k: [[l, p if isinstance(p, str) else dump_num(p)] for l, p in v] for k, v in cell["parts"].items()},
                "blocks": list(cell.get("blocks") or []), "used": _enc(cell.get("used") or {})},
            "armed": dict(state.get("armed") or {}), "queue": [[lid, eff] for lid, eff in state.get("queue") or []],
            "day": {"n": state["day"].get("n"), "acc": _enc(state["day"].get("acc") or {})},
            "emitted": list(state.get("emitted") or []),
            # STATUSCORE S2 · a trigger's hold clock (walker hold_min) — only when running, so a state without one keeps
            # its bytes (body_test W1 caught the first version: store dropped it, a stepped walk restarted the clock)
            **({"held": {k: int(v) for k, v in state["held"].items()}} if state.get("held") else {}),
            **({"said": dict(state["said"])} if state.get("said") else {})}      # STATEALL · the hint words last told


def decode(d: dict) -> dict:
    if d.get("schema") != SCHEMA:
        raise ValueError(f"not a {SCHEMA} file: {d.get('schema')!r}")
    cell = d.get("cell")
    return {"owner": d["owner"], "id": d["id"], "race": d.get("race"), "t_min": int(d["t_min"]),
            "values": _dec_values(d.get("values")),
            "cell": None if cell is None else {
                "start": cell["start"], "len": cell["len"], "rate": _dec_values(cell["rate"]),
                "cap": {k: (None if a is None else num(a), None if b is None else num(b)) for k, (a, b) in cell["cap"].items()},
                "parts": {k: [(l, p if isinstance(p, str) and p.startswith("×") else num(p))
                              for l, p in v] for k, v in cell["parts"].items()},
                "blocks": list(cell.get("blocks") or []), "used": _dec_values(cell.get("used"))},
            "armed": dict(d.get("armed") or {}), "queue": [(lid, eff) for lid, eff in d.get("queue") or []],
            "day": {"n": (d.get("day") or {}).get("n"), "acc": _dec_values((d.get("day") or {}).get("acc"))},
            "emitted": list(d.get("emitted") or []),
            **({"held": {k: int(v) for k, v in d["held"].items()}} if d.get("held") else {}),
            **({"said": dict(d["said"])} if d.get("said") else {})}


def dumps(state: dict) -> str:
    return json.dumps(encode(state), ensure_ascii=False, sort_keys=True, indent=1)


def path_of(campaign: Path, owner: str, oid: str) -> Path:
    return Path(campaign) / OWNER_DIRS[owner] / oid / "state.json"


def save(campaign: Path, state: dict):
    from web.engine.storage import _atomic_write_path
    fp = path_of(campaign, state["owner"], state["id"])
    fp.parent.mkdir(parents=True, exist_ok=True)
    data = dumps(state).encode("utf-8")
    _atomic_write_path(fp, lambda f: f.write(data))


def load(campaign: Path, owner: str, oid: str):
    fp = path_of(campaign, owner, oid)
    if not fp.exists():
        return None
    return decode(json.loads(fp.read_text(encoding="utf-8")))
