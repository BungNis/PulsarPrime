"""Rule packs: load data/cosmos/packs/<id>.json, follow `extends`, merge the per-campaign override like a rulebook
(same shape as the pack, only the keys that differ), apply tables.<t>.add / patch, read the realism / strangeness sliders.

    pack = load_pack("spaceopera", override={"ratios": {"occupied_share": 0.1}}, sliders={"realism": 60})
    kinds(pack)                    -> catalog kinds after add / patch / kinds_disabled
    group_probs(pack, "star_main") -> (ids, probs) with the sliders applied (sums to 1)
"""
import copy
import json
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
# where a table's `add` goes (open slot): catalog.kinds · travel.methods · otherwise merged into the table root
ADD_TARGET = {"catalog": "kinds", "travel": "methods"}


def _read(p: Path) -> dict:
    return json.loads(p.read_text(encoding="utf-8"))


def deep_merge(base, over):
    """dicts merge key by key, everything else (lists, numbers, strings) in `over` replaces. Returns a new object."""
    if isinstance(base, dict) and isinstance(over, dict):
        out = {k: copy.deepcopy(v) for k, v in base.items()}
        for k, v in over.items():
            out[k] = deep_merge(out[k], v) if k in out else copy.deepcopy(v)
        return out
    return copy.deepcopy(over)


def list_packs() -> list:
    return sorted(p.stem for p in (DATA / "packs").glob("*.json"))


@lru_cache(maxsize=None)
def _raw_pack(pack_id: str) -> str:
    return (DATA / "packs" / f"{pack_id}.json").read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def _catalog_raw() -> str:
    return (DATA / "catalog.json").read_text(encoding="utf-8")


def _chain(pack_id, seen=()):
    if pack_id in seen:
        raise ValueError(f"pack extends loop: {pack_id}")
    p = json.loads(_raw_pack(pack_id))
    if p.get("extends"):
        return deep_merge(_chain(p["extends"], seen + (pack_id,)), {k: v for k, v in p.items() if k != "extends"}) | {"extends": p["extends"]}
    return p


def load_pack(pack_id="spaceopera", override=None, sliders=None) -> dict:
    """resolved pack (a fresh dict, safe to mutate). override = campaign rules (same shape as a pack);
    sliders = {"realism": 0-100, "strangeness": 0-100} (default = the pack's own default)."""
    p = _chain(pack_id)
    if override:
        from . import adjust as ADJ
        p = ADJ.deep_override(p, override, safe=False)      # COSMOSVAR: lists of id-rows merge by id, same as data tables
    sl = {k: v["default"] for k, v in p["sliders"].items() if isinstance(v, dict) and "default" in v}
    sl.update({k: v for k, v in (sliders or {}).items() if k in sl})
    for k, v in sl.items():
        lim = p["sliders"][k]
        sl[k] = max(lim.get("min", 0), min(lim.get("max", 100), v))
    p["sliders_now"] = sl
    p["catalog_kinds"] = _build_kinds(p)
    return p


def _build_kinds(p) -> dict:
    cat = json.loads(_catalog_raw())
    kinds = copy.deepcopy(cat["kinds"])
    t = p["tables"]["catalog"]
    for kid, k in (t.get("add") or {}).items():
        kinds[kid] = copy.deepcopy(k)
    for kid, patch in (t.get("patch") or {}).items():
        if kid in kinds:
            kinds[kid] = deep_merge(kinds[kid], patch)
    for kid in t.get("kinds_disabled") or []:
        kinds.pop(kid, None)
    return kinds


def catalog_groups() -> dict:
    return json.loads(_catalog_raw())["groups"]


def kinds(p) -> dict:
    return p["catalog_kinds"]


def strangeness_mult(p, s=None) -> float:
    """piecewise-linear over the pack's strangeness_curve (at_0 / at_50 / at_100)"""
    s = p["sliders_now"]["strangeness"] if s is None else s
    c = p["sliders"]["strangeness_curve"]
    a0, a50, a100 = c["at_0"], c["at_50"], c["at_100"]
    return a0 + (a50 - a0) * (s / 50.0) if s <= 50 else a50 + (a100 - a50) * ((s - 50) / 50.0)


def kind_freq(p, kid) -> float:
    k = p["catalog_kinds"][kid]
    base = k.get(p["tables"]["catalog"].get("freq_base", "freq_game"))
    real = k.get("freq_real")
    base = 0.0 if base is None else base
    real = base if real is None else real
    r = p["sliders_now"]["realism"] / 100.0
    f = base * (1 - r) + real * r
    if k.get("odd"):
        f *= strangeness_mult(p)
    return max(0.0, f)


def group_probs(p, group):
    """(ids, probs) of a catalog group with realism / strangeness applied and disabled kinds dropped; sums to 1"""
    members = [m for m in catalog_groups()[group]["members"] if m in p["catalog_kinds"]]
    ws = [kind_freq(p, m) for m in members]
    tot = sum(ws)
    if tot <= 0:
        return members, [1.0 / len(members)] * len(members) if members else []
    return members, [w / tot for w in ws]


def signature(p) -> str:
    """short hash of what changes a generated universe (used in cache keys)"""
    import hashlib
    keep = {k: p[k] for k in ("id", "tables", "ratios", "sliders_now", "catalog_kinds", "fuel", "extra") if k in p}
    return hashlib.sha1(json.dumps(keep, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]
