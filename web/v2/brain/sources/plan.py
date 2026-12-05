"""② plan — the open goal's current step (class 4) · the machine walks the steps (goals.py), the AI never counts."""
from fractions import Fraction

from .. import option
from ... import goals as G

SRC = "plan"


def options(m) -> list:
    out = []
    from ... import shortplan as SP                     # PLANSHORT P7 · a short plan walks its own next step
    p, st = SP.current(m.save, m.aid)
    if p and st:
        o = option("plan_step", urg=Fraction(str(p.get("prio") or "0.85")), target=p.get("target"),
                   why=f"แผน: {p.get('title')}")
        o["key"] = "plan_step:sp"
        o["plan"], o["step"] = p.get("pid"), 0          # INTENT 11-14 · no ladder: the aim is the whole plan
        o["th"] = f"{p.get('title')}: {SP.step_words(m.save, st)}"
        o["go"] = m.save.where(p.get("target")) if st.get("kind") in ("move",) else None
        out.append(o)
    for g, step in G.current_steps(m.save, m.aid, m.now):
        kind = step["kind"]
        if kind == "wait" or (kind == "avoid" and step.get("who") not in m.present):
            continue                       # a step that only lets time pass is nothing to DO (it closes by itself)
        o = option("plan_step", urg=Fraction(str(g.get("prio", "0.6"))), target=step.get("who"), why=G.step_words(m.save, g, step))
        o["key"] = f"plan_step:{g['id']}"
        o["goal"], o["step"] = g["id"], step
        o["th"] = G.step_words(m.save, g, step)
        o["stakes"] = sorted(set(step.get("stakes") or []) | set(g.get("stakes") or []))
        o["fn"] = None
        o["go"] = m.place("home") if kind == "avoid" else G.step_place(m.save, step)   # avoiding = leaving where they are
        out.append(o)
    return out
