"""v2 UNLK L4 · conditions — one general expression, read against the variable registry (vars.py) — the ONE judge of
"is it so?" for unlocks, plot beats and whatever comes next (แผน UNLK 2.2).

    {"v": "rel.like", "to": "pc", "gte": 50}            a value compared (gte lte gt lt eq ne in · several = all)
    {"v": "count.rel.insult", "to": "pc", "gte": 3, "days": 7}      a count (days = within the last N story days)
    {"all": [..]} · {"any": [..]} · {"not": {..}}       combined, nested
    {"hold": {..}, "min": 120} · "days": 2              stayed true for that long (as seen at each check)
    {"within": {..}, "min": 60}                         was true at some check in the last N minutes
    {"rise": {"v": "rel.like", "to": "pc"}, "n": 20}    went up by n since the condition was first read (fall: down)
    {"seq": [{..}, {..}]}                               each came true, in that order
    {"judge": "เมื่อเห็นเขาร้องไห้"}                        🟡 the Auditor says it happened (a `cond` label) — a model decides
    {"c": "alive", "who": "gerd"} …                     the plot room's closed words (plot.cond_ok) still work inside

`who` defaults to the condition's owner and `to` to the one it is toward; a node may name either. True · False — or None
when a value cannot be read (absent · the adult wall · a pair with nobody): an unlock waits on None, it never fires.
Stateful nodes (hold · within · rise · fall · seq · judge) keep their memory in `mem` — the unlock's own state, so undo
and reset carry it.
"""
from fractions import Fraction

from . import vars as V

OPS = ("gte", "lte", "gt", "lt", "eq", "ne", "in")
OP_TH = {"gte": "≥", "lte": "≤", "gt": ">", "lt": "<", "eq": "=", "ne": "≠", "in": "∈"}
JOIN = ("all", "any")
TIMED = ("hold", "within")
MOVE = ("rise", "fall")
MAX_DEPTH, MAX_NODES = 6, 40


def _cmp(cur, op, want) -> bool:
    if isinstance(cur, list):                            # MKUL MK3d · a list value: eq/in = it holds that item (any of) · ne = not
        ws = want if isinstance(want, list) else [want]
        has = any(w in cur for w in ws)
        return has if op in ("eq", "in") else (not has) if op == "ne" else False
    if op == "in":
        return cur in (want if isinstance(want, list) else [want])
    a, b = V.as_num(cur), V.as_num(want)
    if a is not None and b is not None:
        return {"gte": a >= b, "lte": a <= b, "gt": a > b, "lt": a < b, "eq": a == b, "ne": a != b}[op]
    if isinstance(cur, bool) or isinstance(want, bool):
        cur, want = bool(cur), bool(want)
        return {"eq": cur == want, "ne": cur != want}.get(op, False)
    if op in ("eq", "ne"):
        return (str(cur) == str(want)) == (op == "eq")
    return False


# ── FB9 F2 · the machine reads what was meant ───────────────────────────────────────────────────────────────────
# A value the Wingman wrote that the machine cannot read used to be silently false forever (now.peak gte 2 · now.ar ·
# scene.cervix_hit). `canon` rewrites only where the meaning is certain (data/core/cond_alias.json) — the SAME function is
# used when a condition is read and when it is saved; anything else it cannot rewrite is an error in `errors`.
NUM_OPS = ("gte", "lte", "gt", "lt")
_ALIAS = {}


def alias_table() -> dict:
    if not _ALIAS:
        import json
        from pathlib import Path
        try:
            _ALIAS.update(json.loads((Path(__file__).resolve().parent / "data" / "core" / "cond_alias.json").read_text(encoding="utf-8")))
        except Exception:
            _ALIAS.update({"rename": {}, "bool_word": {}, "bool_count": {}})
    return _ALIAS


def canon_leaf(node):
    """A value leaf, as the machine reads it: a known misname → the real value · a yes/no value asked with a number →
    its true/false or the run count it stands for. The SAME object back when nothing needs rewriting."""
    if not isinstance(node, dict) or "v" not in node:
        return node
    t = alias_table()
    p = str(node["v"])
    ops = [o for o in OPS if o in node]
    rest = {k: x for k, x in node.items() if k not in OPS and k != "v"}
    out = node
    if p in (t.get("rename") or {}):
        out = dict(node, v=t["rename"][p])
        p = str(out["v"])
    bw = (t.get("bool_word") or {}).get(p)
    if bw:
        truth = None
        if not ops:
            truth = True
        elif len(ops) == 1 and ops[0] in ("eq", "ne") and isinstance(node[ops[0]], bool):
            truth = node[ops[0]] if ops[0] == "eq" else not node[ops[0]]
        if truth is not None:
            leaf = dict(rest, **bw)
            return leaf if truth else {"not": leaf}
        return out
    bc = (t.get("bool_count") or {}).get(p)
    if bc and len(ops) == 1 and ops[0] in NUM_OPS + ("eq",) and not isinstance(node[ops[0]], bool):
        o, n = ops[0], V.as_num(node[ops[0]])
        if n is not None and n == int(n):
            n = int(n)
            if (o == "gte" and n == 1) or (o == "gt" and n == 0) or (o == "eq" and n == 1):
                return dict(rest, v=p, eq=True)
            if (o in ("gte", "eq") and n >= 2) or (o == "gt" and n >= 1):
                return dict(rest, v=bc["count"], **{o: n})
    return out


def canon(node):
    """The whole expression, every leaf through canon_leaf (the input is never changed)."""
    if not isinstance(node, dict):
        return node
    if "v" in node:
        c = canon_leaf(node)
        return node if c is node else canon(c)
    out = dict(node)
    for k in ("all", "any", "seq"):
        if isinstance(node.get(k), list):
            out[k] = [canon(x) for x in node[k]]
    for k in ("not", "hold", "within"):
        if isinstance(node.get(k), dict):
            out[k] = canon(node[k])
    return out


def _words_hint(prov, cx=None) -> str:
    """" (a · b · c)" — the words a value can be, or "" when they are not known."""
    try:
        ws = [str(w) for w in (prov["words"](cx) if prov.get("words") else []) or [] if w]
    except Exception:
        ws = []
    return f" ({' · '.join(ws[:40])})" if ws else ""


def _near(p: str, cx=None) -> str:
    """DEPTHMARK 12-28 · an unknown name → the real ones that start the same (now.depth.vagina → now.depth · now.depth_zone)
    with their words, else the closest spellings. Live: the Wingman guessed names for four runs, nobody told it the real one."""
    import difflib
    pats = {x["pat"]: x for x in V.PROVIDERS if "{" not in x["pat"]}
    parts = str(p).split(".")
    got = []
    for i in range(len(parts) - 1, 1, -1):               # at least two parts: "now." alone would name everything
        base = ".".join(parts[:i])
        got = [x for x in pats if x == base or x.startswith((base + "_", base + "."))]
        if got:
            break
    got = got or difflib.get_close_matches(str(p), list(pats), n=3, cutoff=0.75)
    if not got:
        return ""
    return " — ค่าที่มีจริง: " + " | ".join(
        f"{x} [{pats[x]['type']}]" + (f" ใช้ eq / in{_words_hint(pats[x], cx)}" if pats[x]["type"] == "word" else "") for x in got[:4])


def _bool_numeric(node, prov) -> str:
    """"" or what is wrong: a yes/no value compared with a number (false forever) that the rewrite does not cover."""
    if prov["type"] != "bool":
        return ""
    bad = [o for o in NUM_OPS if o in node]
    if not bad:
        return ""
    p = str(node["v"])
    hint = "ใช้ now.chain gte 2 แทน (ครั้งที่ N ในชุด) หรือ eq true (เสร็จเทิร์นนี้)" if p == "now.peak" else "ใช้ eq true / eq false"
    return f"{p}: เป็นค่าใช่/ไม่ใช่ เทียบด้วยตัวเลข ({'/'.join(bad)}) ไม่ได้ — เครื่องอ่านเป็นเท็จตลอด · {hint}"


def _who(node, who, to):
    w = node.get("who") or who
    t = node.get("to", to)
    if t == "@to":                                        # WANT W8 · the one this check is about (sneak · lewd: the target)
        t = to
    return w, (None if t in ("*", "", None) else t)


ROLES = ("@partner", "@not_partner", "@pc", "@wanted")


def role_of(cx, w, t):
    """WANT W8 · a role in place of an id (the same condition fits every save): @partner (their partner now) · @pc ·
    @wanted (whom they want most now) → that id (None = nobody) · @not_partner stays (only count.* reads it: everyone
    but the partner)."""
    if t == "@pc":
        return "pc"
    if t == "@partner":
        from . import restraint as RS
        return RS.partner_of(cx.save, w, cx.day)
    if t == "@wanted":
        from . import want as WT
        return WT.top(cx.save, w, [x for x in ["pc"] + list(cx.save.npcs()) if x != w], cx.now_min, at_least=1)
    return t


def _leaf(cx, node, who, to, trace):
    w, t = _who(node, who, to)
    path = str(node["v"])
    if t in ROLES:
        t = role_of(cx, w, t)
        if t is None:                                     # @partner/@wanted with nobody: the value is not there
            if trace is not None:
                trace.append({"v": path, "who": w, "to": node.get("to"), "cur": None, "ops": [], "ok": None})
            return None
    if t == "@not_partner":                               # count.* only: every finish with anyone but the partner
        if not path.startswith("count."):
            return None
        from . import tally as TL, restraint as RS
        p = RS.partner_of(cx.save, w, cx.day)
        kw = dict(days=node.get("days"), now_day=cx.day, since_day=node.get("since_day"))
        cur = Fraction(TL.count(cx.save.db, w, path[6:], to=None, **kw) - (TL.count(cx.save.db, w, path[6:], to=p, **kw) if p else 0))
        ops = [(o, node[o]) for o in OPS if o in node]
        ok = all(_cmp(cur, o, x) for o, x in ops) if ops else bool(cur)
        if trace is not None:
            trace.append({"v": path, "who": w, "to": "@not_partner", "cur": V.dumpv(cur), "ops": [[o, x] for o, x in ops], "ok": ok})
        return ok
    if path.startswith("count.") and (node.get("days") or node.get("since_day") is not None):
        if getattr(cx, "sim_counts", None) is not None:   # MKUL MK2b · condsim plays a window too: all on one day, or
            cur = V.read(cx, path, w, t)                  # one a day (sim_spread) — the real tally is never read then
            if cur is not None and getattr(cx, "sim_spread", False) and node.get("days"):
                cur = min(cur, Fraction(int(node["days"])))
        else:
            from . import tally as TL
            cur = Fraction(TL.count(cx.save.db, w, path[6:], to=t, days=node.get("days"), now_day=cx.day,
                                    since_day=node.get("since_day")))
    else:
        cur = V.read(cx, path, w, t)
    ops = [(o, node[o]) for o in OPS if o in node]
    ok = None if cur is None else all(_cmp(cur, o, x) for o, x in ops) if ops else bool(cur)
    if trace is not None:
        trace.append({"v": path, "who": w, "to": t, "cur": V.dumpv(cur), "ops": [[o, x] for o, x in ops], "ok": ok})
    return ok


def ev(cx, node, who, to=None, mem=None, key="r", trace=None):
    """Evaluate `node` → True / False / None. `mem` (a dict, edited in place) holds the stateful nodes' memory."""
    mem = mem if mem is not None else {}
    if not isinstance(node, dict):
        return None
    if "recipe" in node:                                  # MKUL MK2a · a recipe node read as the condition it stands for
        from . import recipes as RC
        try:
            node = RC.build(node)
        except Exception:
            return None
    if "v" in node:
        c = canon_leaf(node)                              # FB9 F2 · read what was meant
        if c is not node:
            return ev(cx, c, who, to, mem, key, trace)
        return _leaf(cx, node, who, to, trace)
    if "c" in node:                                       # the plot's closed words (8E · B6)
        from . import plot as PL
        r = PL.cond_ok(cx.save, node, cx.now_min)
        if trace is not None:
            trace.append({"c": node.get("c"), "ok": r})
        return r
    for j in JOIN:
        if j in node:
            rs = [ev(cx, x, who, to, mem, f"{key}.{i}", trace) for i, x in enumerate(node[j] or [])]
            if j == "all":
                return False if False in rs else None if None in rs else bool(rs)
            return True if True in rs else None if None in rs else False
    if "not" in node:
        r = ev(cx, node["not"], who, to, mem, key + ".n", trace)
        return None if r is None else not r
    span = int(node.get("min") or 0) + int(node.get("days") or 0) * 1440
    for t_ in TIMED:
        if t_ in node:
            r = ev(cx, node[t_], who, to, mem, key + ".h", trace)
            m = mem.setdefault(key, {})
            if t_ == "hold":
                if r:
                    m.setdefault("since", cx.now_min)
                    ok = cx.now_min - int(m["since"]) >= span
                else:
                    m.pop("since", None)
                    ok = False if r is False else None
                if trace is not None:
                    trace.append({"hold": span, "since": m.get("since"), "now": cx.now_min, "ok": ok})
                return ok
            if r:
                m["last"] = cx.now_min
            ok = m.get("last") is not None and cx.now_min - int(m["last"]) <= span
            if trace is not None:
                trace.append({"within": span, "last": m.get("last"), "ok": ok})
            return ok
    for mv in MOVE:
        if mv in node:
            sub = node[mv] if isinstance(node[mv], dict) else {"v": node[mv]}
            w, t = _who(sub, who, to)
            cur = V.as_num(V.read(cx, str(sub.get("v")), w, t))
            m = mem.setdefault(key, {})
            if cur is None:
                return None
            if "base" not in m:
                m["base"] = V.dumpv(cur)
            d = cur - V.as_num(m["base"])
            ok = (d if mv == "rise" else -d) >= V.as_num(node.get("n") or 1)
            if trace is not None:
                trace.append({mv: sub.get("v"), "who": w, "to": t, "base": m["base"], "cur": V.dumpv(cur), "n": node.get("n"), "ok": ok})
            return ok
    if "seq" in node:
        m = mem.setdefault(key, {})
        i = int(m.get("i") or 0)
        steps = node["seq"] or []
        while i < len(steps):
            if ev(cx, steps[i], who, to, mem, f"{key}.{i}", None) is True:
                i += 1
            else:
                break
        m["i"] = i
        if trace is not None:
            trace.append({"seq": len(steps), "at": i, "ok": i >= len(steps)})
        return i >= len(steps)
    if "judge" in node:
        hit = (mem.get("judge") or {}).get(key)
        if trace is not None:
            trace.append({"judge": str(node["judge"])[:160], "key": key, "ok": bool(hit), "turn": hit})
        return bool(hit)
    return None


def judges(node, key="r") -> list:
    """[(key, text)] every 🟡 judge node in the expression, in order."""
    out = []
    if not isinstance(node, dict):
        return out
    if "judge" in node:
        return [(key, str(node["judge"]))]
    for j in JOIN:
        for i, x in enumerate(node.get(j) or []):
            out += judges(x, f"{key}.{i}")
    if "not" in node:
        out += judges(node["not"], key + ".n")
    for t_ in TIMED:
        if t_ in node:
            out += judges(node[t_], key + ".h")
    for i, x in enumerate(node.get("seq") or []):
        out += judges(x, f"{key}.{i}")
    return out


def paths_in(node) -> list:
    """Every value name the expression reads."""
    out = []
    if not isinstance(node, dict):
        return out
    if "v" in node:
        c = canon_leaf(node)
        if c is not node and "v" not in c:
            return paths_in(c)
        out.append(str(c["v"]))
    for k in ("all", "any", "seq"):
        for x in node.get(k) or []:
            out += paths_in(x)
    for k in ("not", "hold", "within"):
        if isinstance(node.get(k), dict):
            out += paths_in(node[k])
    for k in MOVE:
        if k in node:
            out += paths_in(node[k] if isinstance(node[k], dict) else {"v": node[k]})
    return out


def tier(node) -> str:
    """🟢 machine (every leaf is the machine's) · 🟡 a model judges some part (judge)."""
    return "yellow" if judges(node) else "green"


def errors(node, *, mature: bool = True, has_to: bool = False, cx=None, who=None, depth=0, n=None) -> list:
    """What is wrong with an expression before it is saved — unknown names, a missing number, a pair value with nobody
    to be toward, the adult layer in a campaign without it, too deep / too big."""
    if isinstance(node, dict) and "recipe" in node:      # MKUL MK2a · a recipe: its own words, then what it stands for
        from . import recipes as RC
        try:
            node = RC.build(node)
        except Exception as e:
            return [f"recipe: {e}"]
    n = n if n is not None else [0]
    n[0] += 1
    if depth > MAX_DEPTH:
        return ["too deep"]
    if n[0] > MAX_NODES:
        return ["too many parts"]
    if not isinstance(node, dict) or not node:
        return ["a part is not an object"]
    errs = []
    rec = lambda x: errors(x, mature=mature, has_to=has_to, cx=cx, who=who, depth=depth + 1, n=n)
    if "v" in node:
        c = canon_leaf(node)                              # FB9 F2 · a certain rewrite is fine (saved as the rewrite) ·
        if c is not node:                                 # anything else the machine cannot read is refused below
            return rec(c)
        p = str(node["v"])
        prov = V.info(p)
        if not prov:
            return [f"{p}: no such value (ยังไม่มีในเครื่อง)" + _near(p, cx)]
        bn = _bool_numeric(node, prov)
        if bn:
            return [bn]
        if prov["type"] == "word" and any(o in node for o in NUM_OPS):     # a word is asked eq/ne/in — a number is never it
            return [f"{p}: เป็นคำ เทียบด้วยตัวเลข ({'/'.join(o for o in NUM_OPS if o in node)}) ไม่ได้ — ใช้ eq / ne / in กับคำในรายการ{_words_hint(prov, cx)}"]
        if cx is not None and not V.known(p, cx, node.get("who") or who):
            errs.append(f"{p}: this person has no such value")
        if prov["adult"] and not mature:
            errs.append(f"{p}: the adult layer is off in this story")
        if prov["per"] == "pair" and not (node.get("to") or has_to) and not p.startswith("count."):
            errs.append(f"{p}: needs `to` (toward whom)")
        if node.get("to") == "@not_partner" and not p.startswith("count."):   # WANT W8 · a sum over people: counts only
            errs.append(f"{p}: @not_partner works only on count.* (everyone but the partner, added up)")
        ops = [o for o in OPS if o in node]
        if prov["type"] == "list" and any(o not in ("eq", "in", "ne") for o in ops):
            errs.append(f"{p}: a list is asked eq/in (holds) or ne (does not hold)")
        if not ops and prov["type"] != "bool":
            errs.append(f"{p}: needs a comparison ({'/'.join(OPS)})")
        for o in ops:
            if prov["type"] == "number" and o != "in" and V.as_num(node[o]) is None:
                errs.append(f"{p}: {o} needs a number")
        if cx is not None and prov["type"] in ("word", "list") and prov.get("words"):
            allowed = prov["words"](cx)                   # 10-18 · a word the value can never hold never comes true
            if allowed:
                for o in ops:
                    for x in (node[o] if o == "in" and isinstance(node[o], list) else [node[o]]):
                        if x not in allowed:
                            errs.append(f"{p}: {x!r} is not one of {allowed}")
        return errs
    if "c" in node:
        from . import plot as PL
        return [] if node.get("c") in PL.CONDS else [f"unknown plot word {node.get('c')!r}"]
    for j in JOIN:
        if j in node:
            if not isinstance(node[j], list) or not node[j]:
                return [f"{j}: needs a list"]
            for x in node[j]:
                errs += rec(x)
            return errs
    if "not" in node:
        return rec(node["not"])
    for t_ in TIMED:
        if t_ in node:
            if not (node.get("min") or node.get("days")):
                errs.append(f"{t_}: needs min or days")
            return errs + rec(node[t_])
    for mv in MOVE:
        if mv in node:
            sub = node[mv] if isinstance(node[mv], dict) else {"v": node[mv]}
            prov = V.info(str(sub.get("v")))
            if not prov or prov["type"] != "number":
                errs.append(f"{mv}: needs a number value")
            elif prov["per"] == "pair" and not (sub.get("to") or has_to):
                errs.append(f"{mv}: {sub.get('v')} needs `to`")
            if V.as_num(node.get("n")) is None:
                errs.append(f"{mv}: needs n")
            return errs
    if "seq" in node:
        if not isinstance(node["seq"], list) or len(node["seq"]) < 2:
            return ["seq: needs two or more steps"]
        for x in node["seq"]:
            errs += rec(x)
        return errs
    if "judge" in node:
        return [] if str(node["judge"] or "").strip() else ["judge: needs the words"]
    return [f"unknown part {sorted(node)}"]


def short(node, save=None, who: str = None) -> str:
    """BADGEFX 11-12 · the same condition in ONE short line for the badge page (the Wingman still reads `words`).
    A count says the act in a few words, a number stays a number, no [ids], no long registry notes."""
    nm = (lambda a: save.name(a) if save and a else a or "")
    if not isinstance(node, dict) or not node:
        return "?"
    if "v" in node:
        p = str(node["v"])
        lab = V.short_label(p, save, who) + (f"→{nm(node['to'])}" if node.get("to") else "")
        ops = " ".join(f"{OP_TH[o]} {node[o]}" for o in OPS
                       if o in node and not (o in ("eq", "ne") and isinstance(node[o], bool)))
        return (lab + (" " + ops if ops else "") + (f" (ใน {node['days']} วัน)" if node.get("days") else "")).strip()
    if "c" in node:
        return f"[{node.get('c')}]"
    if "all" in node:
        return " และ ".join(short(x, save, who) for x in node["all"])
    if "any" in node:
        return " หรือ ".join(short(x, save, who) for x in node["any"])
    if "not" in node:
        return "ไม่ใช่ " + short(node["not"], save, who)
    span = int(node.get("min") or 0) + int(node.get("days") or 0) * 1440
    sp = f"{span // 1440} วัน" if span and span % 1440 == 0 else f"{span} นาที"
    if "hold" in node:
        return f"{short(node['hold'], save, who)} ค้าง {sp}"
    if "within" in node:
        return f"{short(node['within'], save, who)} ภายใน {sp}"
    for mv, th in (("rise", "ขึ้น"), ("fall", "ลง")):
        if mv in node:
            sub = node[mv] if isinstance(node[mv], dict) else {"v": node[mv]}
            return f"{short(sub, save, who)} {th} {node.get('n')}"
    if "seq" in node:
        return " → ".join(short(x, save, who) for x in node["seq"])
    if "judge" in node:
        return f"ผู้ตรวจ: \"{str(node['judge'])[:50]}\""
    return "?"


def words(node, save=None) -> str:
    """The expression in plain Thai for the author (the Wingman · the sheet)."""
    nm = (lambda a: save.name(a) if save and a else a or "")
    if not isinstance(node, dict):
        return "?"
    if "v" in node:
        lab = V.label(str(node["v"])) + f" [{node['v']}]"
        bits = [lab] + ([f"→{nm(node['to'])}"] if node.get("to") and node.get("to") != "*" else []) \
            + ([f"({nm(node['who'])})"] if node.get("who") else [])
        ops = " ".join(f"{OP_TH[o]} {node[o]}" for o in OPS if o in node)
        return " ".join(bits) + (f" {ops}" if ops else "") + (f" ใน {node['days']} วัน" if node.get("days") else "")
    if "c" in node:
        return f"[{node.get('c')}]"
    if "all" in node:
        return "(" + " และ ".join(words(x, save) for x in node["all"]) + ")"
    if "any" in node:
        return "(" + " หรือ ".join(words(x, save) for x in node["any"]) + ")"
    if "not" in node:
        return "ไม่ใช่ " + words(node["not"], save)
    span = int(node.get("min") or 0) + int(node.get("days") or 0) * 1440
    sp = f"{span // 1440} วัน" if span and span % 1440 == 0 else f"{span} นาที"
    if "hold" in node:
        return f"{words(node['hold'], save)} ค้างไว้ {sp}"
    if "within" in node:
        return f"{words(node['within'], save)} ภายใน {sp} ล่าสุด"
    for mv, th in (("rise", "เพิ่มขึ้น"), ("fall", "ลดลง")):
        if mv in node:
            sub = node[mv] if isinstance(node[mv], dict) else {"v": node[mv]}
            return f"{words(sub, save)} {th} {node.get('n')}"
    if "seq" in node:
        return "ตามลำดับ: " + " → ".join(words(x, save) for x in node["seq"])
    if "judge" in node:
        return f"🟡 ผู้ตรวจเห็นว่า \"{node['judge']}\""
    return "?"
