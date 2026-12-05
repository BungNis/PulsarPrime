"""v2 MKUL MK2a (10-23) · the condition recipe book — the author's common phrases → the machine's own tested conditions.

    data/core/cond_recipes.json     every recipe: id · th (the phrase) · params · adult · tpl (a cond.py node with $params)

The real saves (รายงาน MKUL): the model wrote every condition as fresh JSON, and the same Thai phrases came out wrong again
and again — "มือ ปาก หรือสอดใส่ อย่างใดอย่างหนึ่ง" saved as hand only, "ทำอะไรก็ได้ 6 ครั้ง" as six per-act counters, "3 ครั้ง
ในวันเดียว" as a judge that fires for ever. A skill now writes {"recipe": "finish_total", "n": 6} anywhere a condition
node goes (inside all/any too); expand() turns it into the machine's JSON before anything is checked or saved, so the
stored condition is plain cond.py and reads the same as one written by hand. A new phrase = a new row.

Template words: "$n" a param · "$n-1" one less (this turn's own climax is counted after the marks are checked) · a key
whose optional param was not given goes · {"each": "$acts", "as": "act", "join": "any"|"all", "do": node} one node per
item · {"side": give|get|any, "act": id} → now.give.<act> / now.get.<act> / either · count.sex.any.<act> → count.sex.<act>.
"""
import copy
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "core" / "cond_recipes.json"
_T = None


class RecipeError(ValueError):
    pass


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def recipes() -> dict:
    return {r["id"]: r for r in table()["recipes"]}


def _acts() -> list:
    from . import intim as IN
    return list(IN.acts())


def _param(name, raw, spec):
    t = spec.get("type")
    if t == "int":
        try:
            v = int(raw)
        except (TypeError, ValueError):
            raise RecipeError(f"{name} ต้องเป็นตัวเลข (ได้ {raw!r})")
        if v < int(spec.get("min", 0)):
            raise RecipeError(f"{name} ต้องไม่ต่ำกว่า {spec.get('min', 0)}")
        return v
    if t == "act":
        v = str(raw or "").strip()
        if v not in _acts():
            raise RecipeError(f"ท่า {v!r} ไม่มีใน catalog ({' '.join(_acts())})")
        return v
    if t == "acts":
        vs = raw if isinstance(raw, list) else [x for x in re.split(r"[\s,·]+", str(raw or "")) if x]
        bad = [v for v in vs if v not in _acts()]
        if not vs or bad:
            raise RecipeError(f"acts ต้องเป็นรายการท่าจาก catalog" + (f" (ไม่มี: {' '.join(map(str, bad))})" if bad else ""))
        return list(dict.fromkeys(vs))
    if t == "enum":
        v = str(raw if raw is not None else spec.get("default", "")).strip()
        if v not in spec["of"]:
            raise RecipeError(f"{name} ต้องเป็น {' | '.join(spec['of'])}")
        return v
    return str(raw).strip()


def _sub(x, vals):
    if isinstance(x, str):
        m = re.fullmatch(r"\$([a-z_]+)(-1)?", x)
        if m:
            if m.group(1) not in vals:
                return _GONE
            v = vals[m.group(1)]
            return max(0, int(v) - 1) if m.group(2) else v
        s = re.sub(r"\$([a-z_]+)", lambda mm: str(vals.get(mm.group(1), mm.group(0))), x)
        return s.replace("count.sex.any.", "count.sex.")
    if isinstance(x, list):
        return [y for y in (_sub(i, vals) for i in x) if y is not _GONE]
    if isinstance(x, dict):
        if "each" in x:
            items = vals.get(str(x["each"]).lstrip("$")) or []
            nodes = [_sub(x["do"], dict(vals, **{x.get("as", "item"): it})) for it in items]
            return nodes[0] if len(nodes) == 1 else {x.get("join", "any"): nodes}
        if set(x) == {"side", "act"}:
            side, act = _sub(x["side"], vals), _sub(x["act"], vals)
            give, get = {"v": f"now.give.{act}", "eq": True}, {"v": f"now.get.{act}", "eq": True}
            return give if side == "give" else get if side == "get" else {"any": [give, get]}
        out = {}
        for k, v in x.items():
            r = _sub(v, vals)
            if r is not _GONE:
                out[k] = r
        return out
    return x


_GONE = object()


def build(node: dict, who=None, toward=None) -> dict:
    """One {"recipe": id, …params} → the cond.py node (raises RecipeError with words the author can read)."""
    rid = str(node.get("recipe") or "").strip()
    r = recipes().get(rid)
    if r is None:
        raise RecipeError(f"ไม่มีสูตร {rid!r}")
    specs = table()["params"]
    vals = {}
    for p in r.get("params") or []:
        if p not in node and "default" not in specs[p]:
            raise RecipeError(f"สูตร {rid} ต้องมี {p} ({specs[p]['th']})")
        vals[p] = _param(p, node.get(p), specs[p])
    for p in ("to", "days", "side"):                      # optional everywhere a template names them
        if p not in vals and node.get(p) not in (None, "", "*"):
            vals[p] = _param(p, node.get(p), specs[p])
    if "side" not in vals and "side" in specs:
        vals["side"] = specs["side"].get("default", "any")
    return _sub(copy.deepcopy(r["tpl"]), vals)


def expand(node, who=None, toward=None, used=None):
    """Every recipe node inside `node` (all/any/not/hold/within/seq …) → plain cond.py. `used` (a list) collects the ids."""
    if isinstance(node, list):
        return [expand(x, who, toward, used) for x in node]
    if not isinstance(node, dict):
        return node
    if "recipe" in node:
        if used is not None:
            used.append(str(node.get("recipe")))
        return build(node, who, toward)
    return {k: (expand(v, who, toward, used) if isinstance(v, (dict, list)) else v) for k, v in node.items()}


def expand_def(d: dict, who=None, notes=None) -> dict:
    """A mark / an unlock / an outfit definition: its `when` and `undo` expanded. A bad recipe → RecipeError."""
    used = []
    for k in ("when", "undo"):
        if isinstance(d.get(k), dict):
            d[k] = expand(d[k], who, d.get("toward"), used)
    if used and notes is not None:
        notes.append(f"📗 \"{d.get('name') or ''}\": ใช้สูตร " + " · ".join(dict.fromkeys(used)))
    return d


def lines(mature: bool = True) -> list:
    """For the prompts ([RECIPES]): one line per recipe — id(params) · the phrase."""
    out = []
    for r in table()["recipes"]:
        if r.get("adult") and not mature:
            continue
        ps = ",".join(r.get("params") or [])
        out.append(f"{r['id']}({ps}) — {r['th']}")
    return out
