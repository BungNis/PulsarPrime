"""v2 1.4-1.6 · the reason graph: link rows, the condition language, the checker, one cell's plan.

Six kinds (แผนผังเหตุผลกลาง 3):
    rate     +/- per `unit` of game time        per | per_table {"of": id, "steps": [[thr, per], …]}
                                                   | per_of id + x   (rate = x × that value · phase 3: bleeding)
    mult     multiplies the RATE flowing into its target (never the value)            x
    cap      temporary ceiling/floor while `when` holds                                max | min
    trigger  `when` true at a cell end while armed → `then` effects, queued to the next cell;
             disarms; re-arms when `rearm` holds (no rearm = once per story, and the checker says so)
             at: on_cross (default) | end_of_day · chance (seeded, see walker.py)
             hold_min (STATUSCORE S2): `when` must hold at every cell end for this many minutes before it fires
    event    a label chosen by the Auditor → deltas / set, across owners with @{other}, witness_x
    filter   `when` true → `blocks` these action ids (the engine only evaluates true/false)

Conditions (`when`) are a small language with NO eval — data the Wingman or a world writes must
never be able to run code (plan 1.4.2):
    {"v": id, "ge|gt|le|lt|eq|ne": x} · {"band": id, "is": word} · {"flag": id}
    {"has": "<race list>", "x": item} · {"all": [...]} · {"any": [...]} · {"not": cond}
A condition that names a value the owner does not have is FALSE — the link sleeps, it never errors.
"""
import json
from fractions import Fraction

from .values import num, band_of

KINDS = ("rate", "mult", "cap", "trigger", "event", "filter")
UNITS = {"minute": 1, "hour": 60, "day": 1440}
CMP = {"ge": lambda a, b: a >= b, "gt": lambda a, b: a > b, "le": lambda a, b: a <= b,
       "lt": lambda a, b: a < b, "eq": lambda a, b: a == b, "ne": lambda a, b: a != b}


class LinkError(Exception):
    pass


# ── conditions ──────────────────────────────────────────────────────────────────────────────────
def cond_refs(c) -> set:
    """Every value id a condition reads."""
    if not c:
        return set()
    if "all" in c or "any" in c:
        out = set()
        for x in c.get("all", c.get("any")) or []:
            out |= cond_refs(x)
        return out
    if "not" in c:
        return cond_refs(c["not"])
    for k in ("v", "band", "flag"):
        if k in c:
            return {c[k]}
    return set()


def cond_ok(c) -> bool:
    """Shape check — the whole language, nothing else is accepted."""
    if c is None:
        return True
    if not isinstance(c, dict) or len(c) == 0:
        return False
    if "all" in c or "any" in c:
        xs = c.get("all", c.get("any"))
        return len(c) == 1 and isinstance(xs, list) and all(cond_ok(x) for x in xs)
    if "not" in c:
        return len(c) == 1 and cond_ok(c["not"])
    if "v" in c:
        ops = [k for k in c if k != "v"]
        return len(ops) == 1 and ops[0] in CMP
    if "band" in c:
        return set(c) == {"band", "is"}
    if "flag" in c:
        return set(c) == {"flag"}
    if "has" in c:
        return set(c) == {"has", "x"}
    return False


def eval_cond(c, get, has=None) -> bool:
    """get(id) → value or None (absent) · has(list_name, item) → bool."""
    if c is None:
        return True
    if "all" in c:
        return all(eval_cond(x, get, has) for x in c["all"])
    if "any" in c:
        return any(eval_cond(x, get, has) for x in c["any"])
    if "not" in c:
        return not eval_cond(c["not"], get, has)
    if "v" in c:
        v = get(c["v"])
        if v is None:
            return False
        op = next(k for k in c if k != "v")
        return CMP[op](num(v), num(c[op]))
    if "band" in c:
        v = get(c["band"])
        row = get.row(c["band"]) if hasattr(get, "row") else None
        return v is not None and row is not None and band_of(row, v) == c["is"]
    if "flag" in c:
        return bool(get(c["flag"]))
    if "has" in c:
        return bool(has and has(c["has"], c["x"]))
    raise LinkError(f"unknown condition {c!r}")


# ── rows ────────────────────────────────────────────────────────────────────────────────────────
def base_id(target: str) -> str:
    """'axis.x@{other}' → 'axis.x' (the registry id behind a cross-owner address)."""
    return target.split("@", 1)[0]


def writes_of(link: dict) -> list:
    """(value_id, sign, how) for everything this link can change. sign: +1 up · -1 down · 0 both/unknown."""
    k, out = link["kind"], []
    if k == "rate":
        if "per" in link:
            p = num(link["per"])
            out.append((link["target"], 1 if p > 0 else -1 if p < 0 else 0, "rate"))
        elif "per_of" in link:                    # the value it scales is ≥ 0 (a rate, a pain) → sign of x
            x = num(link.get("x", 1))
            out.append((link["target"], 1 if x > 0 else -1 if x < 0 else 0, "rate"))
        else:
            steps = [num(s[1]) for s in (link.get("per_table") or {}).get("steps") or []]
            sign = (1 if steps and all(s > 0 for s in steps) else -1 if steps and all(s < 0 for s in steps)
                    else "both" if any(s != 0 for s in steps) else 0)
            out.append((link["target"], sign, "rate"))
    elif k in ("mult", "cap"):
        out.append((link["target"], 0, k))
    elif k in ("trigger", "event"):
        eff = link.get("then") or [] if k == "trigger" else [{"add": link.get("deltas") or {}}, {"set": link.get("set") or {}}]
        for e in eff:
            for t, d in (e.get("add") or {}).items():
                d = num(d)
                out.append((t, 1 if d > 0 else -1 if d < 0 else 0, k))
            for t, v in (e.get("set") or {}).items():
                out.append((t, ("set", v), k))
    return out


def reads_of(link: dict) -> set:
    r = set(cond_refs(link.get("when"))) | set(cond_refs(link.get("rearm")))
    pt = link.get("per_table")
    if pt:
        r.add(pt["of"])
    if link.get("per_of"):
        r.add(link["per_of"])
    return r


def check(links: list, view: dict, *, strict_layers=("core", "module")) -> list:
    """Plan 1.6. Returns [(level, link_id or value_id, message)] · level: error | warn | sleep | info."""
    issues = []
    seen = {}
    for L in links:
        lid, lay = L.get("id", "?"), L.get("layer", "core")
        strict = lay == "core" or lay.startswith("module")
        if L.get("kind") not in KINDS:
            issues.append(("error", lid, f"unknown kind {L.get('kind')!r}")); continue
        if not cond_ok(L.get("when")) or not cond_ok(L.get("rearm")):
            issues.append(("error", lid, "condition outside the language")); continue
        # ① ids that do not exist
        missing = sorted({i for i in reads_of(L) | {base_id(w[0]) for w in writes_of(L)}
                          | ({base_id(L["target"])} if "target" in L else set()) if i not in view
                          and not i.startswith("time.")})
        if missing:
            issues.append(("error" if strict else "sleep", lid, f"names values that do not exist: {missing}"))
        # ② writes into a derived value
        for t, _s, _h in writes_of(L):
            row = view.get(base_id(t))
            if row and "derive" in row:
                issues.append(("error", lid, f"writes into derived value {t!r}"))
        # ⑦ rate/mult across owners
        if L["kind"] in ("rate", "mult") and "@" in str(L.get("target", "")):
            issues.append(("error", lid, "rate/mult may not cross owners (plan 1.4.3)"))
        # ⑥ duplicates in one layer
        key = (lay, L["kind"], L.get("target"), json.dumps(L.get("when"), sort_keys=True), L.get("label"))
        if key in seen:
            issues.append(("error", lid, f"duplicate of {seen[key]} (same kind, target, condition, layer)"))
        seen[key] = lid
        # ⑨ example required in core/module
        if strict and not L.get("example"):
            issues.append(("error", lid, "no example (required in core/module)"))
    # ③ every meter with a way up needs a way down, and the other way round
    ways = {}
    for L in links:
        for t, s, _h in writes_of(L):
            vid = base_id(t)
            row = view.get(vid)
            if not row or row.get("kind") != "meter":
                continue
            up = down = False
            if isinstance(s, tuple):            # ("set", x): a way up if x is above the floor, down if below the top
                lo, hi = (num(row["range"][0]), num(row["range"][1])) if row.get("range") else (None, None)
                x = num(s[1])
                up, down = (lo is None or x > lo), (hi is None or x < hi)
            elif s == "both":
                up = down = True
            else:                               # 0: mult/cap shape a flow, and a zero step moves nothing
                up, down = s == 1, s == -1
            w = ways.setdefault(vid, [False, False])
            w[0] |= up; w[1] |= down
    for vid, (up, down) in sorted(ways.items()):
        if up != down:
            issues.append(("error", vid, f"one-way meter: only a way {'up' if up else 'down'} "
                                         f"(npc_needs_loop: a meter that can only rise locks at its end)"))
    # ⑤ trigger without rearm on a value that moves both ways (an end_of_day row is never disarmed — walker._finish_cell)
    for L in links:
        if L["kind"] == "trigger" and not L.get("rearm") and L.get("at") != "end_of_day":
            if any(all(ways.get(r, [False, False])) for r in cond_refs(L.get("when"))):
                issues.append(("warn", L["id"], "no rearm on a value that goes up and down — fires once per story"))
    # ⑧ trigger loops (info)
    trig = {L["id"]: L for L in links if L["kind"] == "trigger"}
    feeds = {tid: {base_id(t) for t, _s, _h in writes_of(L)} for tid, L in trig.items()}
    reads = {tid: cond_refs(L.get("when")) for tid, L in trig.items()}
    for a in trig:
        for b in trig:
            if a < b and feeds[a] & reads[b] and feeds[b] & reads[a]:
                issues.append(("info", a, f"trigger loop with {b} (runs one cell per hop — see step ⑦)"))
    return issues


# ── one cell: the plan every step of that cell follows ───────────────────────────────────────────
def cell_plan(links: list, get, has, view: dict) -> dict:
    """From the state at the START of the cell (S): {"rate": {id: Fraction per minute},
    "cap": {id: (min|None, max|None)}, "blocks": set}. Rates first (Σ), then mults (a product,
    order-free), then caps — plan 1.5 ① ② ⑤. Links on values the owner lacks sleep."""
    rate, mult, cap, blocks = {}, {}, {}, set()
    for L in links:
        k = L["kind"]
        if k not in ("rate", "mult", "cap", "filter"):
            continue
        tgt = L.get("target")
        if k != "filter" and (tgt not in view or "derive" in view[tgt]):
            continue
        if not eval_cond(L.get("when"), get, has):
            continue
        if k == "rate":
            unit = UNITS[L.get("unit", "hour")]
            if "per" in L:
                per = num(L["per"])
            elif "per_of" in L:
                v = get(L["per_of"])
                if v is None:
                    continue
                per = num(L.get("x", 1)) * num(v)
            else:
                pt = L["per_table"]
                v = get(pt["of"])
                if v is None:
                    continue
                per = None
                for thr, p in sorted(pt["steps"], key=lambda s: num(s[0])):
                    if num(v) >= num(thr):
                        per = num(p)
                if per is None:
                    continue
            rate.setdefault(tgt, []).append((L["id"], per / unit))
        elif k == "mult":
            mult.setdefault(tgt, []).append((L["id"], num(L["x"])))
        elif k == "cap":
            lo, hi = cap.get(tgt, (None, None))
            if "min" in L:
                lo = num(L["min"]) if lo is None else max(lo, num(L["min"]))
            if "max" in L:
                hi = num(L["max"]) if hi is None else min(hi, num(L["max"]))
            cap[tgt] = (lo, hi)
        elif k == "filter":
            blocks |= set(L.get("blocks") or [])
    out_rate, parts = {}, {}
    for tgt, rs in rate.items():
        m = Fraction(1)
        for _lid, x in mult.get(tgt, []):
            m *= x
        out_rate[tgt] = sum((r for _l, r in rs), Fraction(0)) * m
        parts[tgt] = [(lid, r * m) for lid, r in rs] + [(lid, f"×{x}") for lid, x in mult.get(tgt, [])]
    return {"rate": out_rate, "cap": cap, "blocks": blocks, "parts": parts}
