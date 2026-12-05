"""② schedule — the slot the clock is in offers its activity (work = class 3 duty · the rest class 6), an offer and
never an order. A drift day (1-2 a week × personality) halves the slot and offers a wander instead."""
from fractions import Fraction

from .. import actions, option, table
from ... import routine as R

SRC = "schedule"


def options(m) -> list:
    if not m.routine:
        return []
    from .. import _state
    s = R.due(m.save, m.aid, m.now, m.routine, _state(m).get("rt"), m.values)   # STABLE 3 · the day's sequence, not the clock
    if not s:
        return []
    act, fn, a, b, how = s
    urg = Fraction(1)
    uf = (actions().get(act) or {}).get("urg_from")
    if uf:                                                   # a meal slot is as pressing as the person is hungry
        from .need import urgency
        need = actions()[uf["need"]]
        v = m.v(need["meter"])
        urg = min(Fraction(1), Fraction(str(uf["base"])) + (urgency(need, v) if v is not None else 0))
    o = option(act, urg=urg, why=f"ตาราง {a % 1440 // 60:02d}-{(b - 1) % 1440 // 60 + 1:02d}"
               + {"running": " · ทำต่อจนครบ", "late": " · เลื่อนมา (ยังไม่ได้ทำ)"}.get(how, ""),
               slot={"key": int(a), "act": act, "fn": fn, "len": int(b - m.now if how == "late" else b - a)})   # late: from now
    o["fn"] = fn or o["fn"]
    if act == "duty":                                        # UNLK2 U2 · a duty an unlock gave: its own words on the menu
        du = R.duty_at(m.save, m.aid, m.now, m.routine)
        if du:
            o["th"] = du["name"] + (f" ({du['text'][:80]})" if du["text"] else "")
            o["why"] += " · ปลดล็อก"
    for vid, hi in ((actions().get(act) or {}).get("only_if_meter") or {}).items():
        v = m.v(vid)
        if v is not None and v >= hi:                        # a meal slot when not hungry is only the place, not food
            o["need"] = None
    if act in (table()["drift"].get("slots") or []) and R.drift_day(m.seed, m.aid, m.day, m.persona):
        d = table()["drift"]
        o["urg"] = urg * Fraction(str(d["x"]))
        o["why"] += " · วันออกนอกตาราง"
        return [o, option("wander", urg=Fraction(str(d["wander_urg"])), why="วันออกนอกตาราง")]
    return [o]
