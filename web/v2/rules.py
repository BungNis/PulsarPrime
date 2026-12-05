"""v2 · load the rule data (web/v2/data) and assemble one campaign's registry + link set.

    core/*.json            {"values": [...], "links": [...]}
    modules/<mod>/*.json   same shape — present only when the campaign enables the module
    races/<race>.json      race templates (values that are race_dep, capability lists `has`)
A world's own layer (phase 6) and the author's overrides (author_log, phase 0) join as the last two
layers; until then they are simply empty.
"""
import json
from pathlib import Path

from .values import assemble

DATA = Path(__file__).resolve().parent / "data"


def _read(fp: Path) -> dict:
    return json.loads(fp.read_text(encoding="utf-8"))


def load_layer(folder: Path):
    values, links = [], []
    for fp in sorted(folder.glob("*.json")):
        d = _read(fp)
        values += d.get("values") or []
        links += d.get("links") or []
    return values, links


def load_races(folder: Path = None) -> dict:
    folder = folder or DATA / "races"
    return {d["id"]: d for d in (_read(fp) for fp in sorted(folder.glob("*.json")))}


class Rules:
    """One campaign's rules: registry (per-race views), the links in effect, and what sleeps."""

    def __init__(self, *, enabled=(), data: Path = None, world=(), author=(), races: dict = None):
        data = data or DATA
        core_v, core_l = load_layer(data / "core")
        mods_v, mods_l, self.dormant_links = {}, [], {}
        mdir = data / "modules"
        for m in sorted(p for p in mdir.iterdir() if p.is_dir()) if mdir.is_dir() else []:
            mv, ml = load_layer(m)
            mods_v[m.name] = mv
            for L in ml:
                if m.name in enabled:
                    mods_l.append(dict(L, layer=f"module:{m.name}"))
                else:
                    self.dormant_links[L["id"]] = f"module {m.name} is off"
        self.registry = assemble(core_v, mods_v, set(enabled), races if races is not None else load_races(data / "races"),
                                 world=world, author=author)
        self.links = [dict(L, layer="core") for L in core_l] + mods_l

    def view(self, race):
        return self.registry.for_race(race)

    def links_for(self, owner: str, view: dict) -> list:
        """Links whose target (or, for filters/triggers, whose reads) belong to this owner kind."""
        out = []
        for L in self.links:
            tgt = L.get("target")
            if tgt:
                row = view.get(tgt.split("@", 1)[0])
                if row is None or row.get("owner") != owner:
                    continue
            out.append(L)
        return out

    def has_fn(self, race):
        tpl = self.registry.races.get(race) or {}
        caps = tpl.get("has") or {}

        def has(name, item):
            v = caps.get(name.split(".", 1)[-1])
            return item in v if isinstance(v, (list, tuple, set)) else bool(v) and v == item
        return has
