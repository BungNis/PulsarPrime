"""v2 1.12 · run a link row's own `example` — the per-row test, and (without that row) its mutant.

    {"given": {id: v}, "after_min": N, "expect": {id: v}}              walk N game minutes from 00:00
                                                                        (or from "at_min") · "body": [wounds]
    {"given": …, "event": true, "other": "x", "expect": …,
     "witness": {"given": …, "expect": …}}                              apply this event row once
    {"given": …, "after_min": 0, "expect_blocks": [action, …]}          what the filter blocks now
Every other link of the graph is live while an example runs — an example is a claim about the real
graph, so a row whose effect is masked by another row fails here instead of passing in isolation.
"""
from .values import num
from .walker import Ctx, new_state, walk, apply_event, _start_cell
from .derive import DERIVE


def _set(state, given):
    for k, v in (given or {}).items():
        state["values"][k] = v if isinstance(v, bool) else num(v)


def _same(a, b):
    if isinstance(b, bool) or isinstance(a, bool):
        return bool(a) == bool(b)
    return a is not None and num(a) == num(b)


def run(rules, link: dict, *, race="human", links=None, owner="actor"):
    """→ (ok, report dict). `links` overrides the live link set (the mutant passes the set minus X)."""
    ex = link.get("example") or {}
    view = rules.view(race)
    live = links if links is not None else rules.links_for(owner, view)
    ctx = Ctx(view, live, has=rules.has_fn(race), derive=DERIVE, seed=ex.get("seed", "example"))
    st = new_state(owner, "ex", view, race, int(ex.get("at_min", 0)))   # at_min: start the walk at this minute
    _set(st, ex.get("given"))
    if ex.get("body"):                    # phase 3: a wound list the derived body values read
        st["_body"] = {"wounds": ex["body"], "lost": []}
    got, want = {}, dict(ex.get("expect") or {})
    if ex.get("event"):
        wit = None
        if ex.get("witness"):
            wit = new_state(owner, "wit", view, race, 0)
            _set(wit, ex["witness"].get("given"))
        apply_event(link, st, ctx, other=ex.get("other"), witnesses=[wit] if wit else [])
        ok = all(_same(st["values"].get(k), v) for k, v in want.items())
        got = {k: st["values"].get(k) for k in want}
        if wit is not None:
            wwant = ex["witness"].get("expect") or {}
            wgot = {k: wit["values"].get(k) for k in wwant}
            ok = ok and all(_same(wgot[k], v) for k, v in wwant.items())
            got["witness"] = wgot
        return ok, {"got": got, "expect": ex.get("expect"), "witness": (ex.get("witness") or {}).get("expect")}
    after = int(ex.get("after_min", 0))
    if after:
        walk(st, st["t_min"] + after, ctx)
    if "expect_blocks" in ex:
        if st.get("cell") is None:
            _start_cell(st, ctx, st["t_min"] - st["t_min"] % 60, 60)
        blocks = set(st["cell"]["blocks"])
        return set(ex["expect_blocks"]) <= blocks, {"blocks": sorted(blocks), "expect": ex["expect_blocks"]}
    got = {k: st["values"].get(k) for k in want}
    return all(_same(got[k], v) for k, v in want.items()), {"got": got, "expect": want}
