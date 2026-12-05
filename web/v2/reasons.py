"""v2 1.8 · the reason log — why a value moved, folded per turn per value.

The walker reports (owner, value, link, Δ) for every cell; 72 cells of a catch-up become ONE line per
value here. It is an explanation, never a store: values live in store.py only, and deleting every
reasons file changes nothing that is played (tested).

    vital.stamina −12 ← sleep.slows_regen ×1/2 · vital.stamina.regen +2 · [cap] −10
Stored as Turn/reasons/T{n}.json (small, one per turn, rewound with the turn · rule 0.4 ②), the last
KEEP turns only — the same depth as the undo ring.
"""
import json
from fractions import Fraction
from pathlib import Path

from .values import num, dump_num

KEEP = 100


class Collector:
    """Pass `collector.add` as Ctx(reasons=…); read `collector.folded()` after the walk."""

    def __init__(self):
        self.acc = {}                              # (owner, value) → {link: ΣΔ}

    def add(self, owner, vid, lid, d):
        row = self.acc.setdefault((owner, vid), {})
        row[lid] = row.get(lid, Fraction(0)) + num(d)

    def folded(self) -> dict:
        out = {}
        for (owner, vid), parts in sorted(self.acc.items()):
            total = sum(parts.values(), Fraction(0))
            main = sorted(((l, d) for l, d in parts.items() if d), key=lambda x: (-abs(x[1]), x[0]))
            out.setdefault(owner, {})[vid] = {"total": dump_num(total),
                                              "by": [[l, dump_num(d)] for l, d in main]}
        return out


def line(vid: str, rec: dict) -> str:
    def f(x):
        x = num(x)
        s = f"{float(x):+.4g}"
        return s
    return f"{vid} {f(rec['total'])} ← " + " · ".join(f"{l} {f(d)}" for l, d in rec["by"])


def top_reasons(rec: dict, n: int = 2) -> list:
    """The one or two causes phase 2 hands the Auditor/Narrator when a band changes."""
    return [l for l, _d in rec["by"][:n] if not l.startswith("[")]


def save(campaign: Path, turn: int, folded: dict):
    from web.engine.storage import _atomic_write_path
    d = Path(campaign) / "Turn" / "reasons"
    d.mkdir(parents=True, exist_ok=True)
    data = json.dumps({"schema": "v2.reasons.1", "turn": turn, "owners": folded},
                      ensure_ascii=False, sort_keys=True).encode("utf-8")
    _atomic_write_path(d / f"T{turn}.json", lambda f: f.write(data))
    old = sorted((int(p.stem[1:]) for p in d.glob("T*.json") if p.stem[1:].isdigit()))
    for t in old[:-KEEP]:
        (d / f"T{t}.json").unlink(missing_ok=True)
