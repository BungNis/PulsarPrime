"""Ratio mesh (study section 15): every number of the universe is a node tied to others by ratios.

Rules (never broken):
  1. What the author states is LOCKED (source `ratio_locked_by_author`); it is never changed here.
  2. Everything else is derived from the mesh (`ratio_derived`); a still-free ratio takes the pack default (`ratio_default`).
     If the author states two numbers that a ratio ties together, the middle RATIO is adjusted (noted in `adjusted`).
  3. If the locks cannot all be true the result carries a conflict with suggested fixes (`ratio_conflict`) - nothing is
     corrected silently, and the conflicting node keeps the author's value.

    r = solve(pack, {"systems_occupied": 10000, "expansion_years": 300})
    sheet = summary_sheet(r)            # data + text for the author ("จากที่เขียนไว้ คำนวณได้ ...") - writes nothing
"""
import math

TOL = 0.01                      # relative tolerance for "all values agree"

LABELS = {
    "systems_total": ("ระบบทั้งหมดในเขต", "ระบบ"), "systems_occupied": ("ระบบที่มีคนครอบครอง", "ระบบ"),
    "occupied_share": ("สัดส่วนที่มีคนอยู่", "ratio"), "area_per_system_ly2": ("พื้นที่ต่อระบบ", "ตร.ปีแสง"),
    "area_ly2": ("พื้นที่เขต", "ตร.ปีแสง"), "radius_ly": ("รัศมีเขต", "ปีแสง"), "tier_factor": ("ตัวคูณต่อขั้น", "เท่า"),
    "n_centre": ("ศูนย์กลาง", "แห่ง"), "n_core_world": ("โลกแกน", "แห่ง"), "n_city": ("เมือง", "แห่ง"),
    "n_colony": ("อาณานิคม", "แห่ง"), "n_outpost": ("ด่าน/เหมือง", "แห่ง"),
    "population_total": ("ประชากรรวม", "คน"), "expansion_years": ("อายุการขยายตัว", "ปี"),
    "expansion_ly_per_year": ("ความเร็วขยายตัว", "ปีแสง/ปี"),
}
ORDER = list(LABELS)
SOFT = ["tier_factor", "occupied_share", "area_per_system_ly2", "expansion_years"]   # default order when still free
TIERS = [("n_outpost", 1, "outpost"), ("n_colony", 2, "colony"), ("n_city", 3, "city"), ("n_core_world", 4, "core_world")]


def _pop_a(P, t):
    """population contributed per occupied system (centre excluded): linear in systems_occupied"""
    pp = P["pop_per_tier"]
    return (t - 1) * sum(pp[name] / t ** k for _, k, name in TIERS)


def build_relations(P):
    """each relation: id, vars, and `solve[var] = fn(values) -> number` for every var it can be solved for"""
    pp = P["pop_per_tier"]
    R = []

    def rel(rid, vars_, solve, reasons=()):
        R.append({"id": rid, "vars": vars_, "solve": solve, "reasons": list(reasons)})

    rel("occupied", ["systems_occupied", "systems_total", "occupied_share"], {
        "systems_occupied": lambda v: v["systems_total"] * v["occupied_share"],
        "systems_total": lambda v: v["systems_occupied"] / v["occupied_share"],
        "occupied_share": lambda v: v["systems_occupied"] / v["systems_total"]})
    rel("area", ["area_ly2", "systems_total", "area_per_system_ly2"], {
        "area_ly2": lambda v: v["systems_total"] * v["area_per_system_ly2"],
        "systems_total": lambda v: v["area_ly2"] / v["area_per_system_ly2"],
        "area_per_system_ly2": lambda v: v["area_ly2"] / v["systems_total"]})
    rel("radius", ["radius_ly", "area_ly2"], {
        "radius_ly": lambda v: math.sqrt(v["area_ly2"] / math.pi),
        "area_ly2": lambda v: math.pi * v["radius_ly"] ** 2})
    # tiers: the occupied systems form a pyramid, each step up is 1/t as many (centre is always exactly 1)
    for var, k, _ in TIERS:
        rel("tier_" + var[2:], [var, "systems_occupied", "tier_factor"], {
            var: (lambda k: lambda v: v["systems_occupied"] * (v["tier_factor"] - 1) / v["tier_factor"] ** k)(k),
            "systems_occupied": (lambda var, k: lambda v: v[var] * v["tier_factor"] ** k / (v["tier_factor"] - 1))(var, k)})
    rel("tier_centre", ["n_centre"], {"n_centre": lambda v: 1.0})
    rel("pop_total", ["population_total", "systems_occupied", "tier_factor"], {
        "population_total": lambda v: pp["centre"] + v["systems_occupied"] * _pop_a(P, v["tier_factor"]),
        "systems_occupied": lambda v: (v["population_total"] - pp["centre"]) / _pop_a(P, v["tier_factor"])},
        ["civ_pop_split_by_tier"])
    rel("speed", ["expansion_ly_per_year", "radius_ly", "expansion_years"], {
        "expansion_ly_per_year": lambda v: v["radius_ly"] / v["expansion_years"],
        "radius_ly": lambda v: v["expansion_ly_per_year"] * v["expansion_years"],
        "expansion_years": lambda v: v["radius_ly"] / v["expansion_ly_per_year"]},
        ["ratio_expansion_ok", "ratio_expansion_too_fast"])
    return R


def _agree(a, b):
    return abs(a - b) <= TOL * max(abs(a), abs(b), 1e-12)


def _valid(var, x):
    """a derived value outside what can exist is a conflict, not a number to keep"""
    if x is None or isinstance(x, complex) or x != x or x in (math.inf, -math.inf):
        return False
    if var == "occupied_share":
        return 0 < x <= 1 + 1e-9
    if var == "tier_factor":
        return x > 1
    return x >= 0


def solve(pack, locked=None) -> dict:
    """locked = {var: number} the author stated. Returns
    {values: {var: {value, source, th, unit, from, default?}}, conflicts: [...], adjusted: [...], checks: [...]}"""
    P = pack["ratios"]
    rels = build_relations(P)
    defaults = {"tier_factor": P["tier_factor"], "occupied_share": P["occupied_share"],
                "area_per_system_ly2": P["area_per_system_ly2"], "expansion_years": P["expansion_years"]}
    val, info, conflicts, bad = {}, {}, [], set()
    for k, x in (locked or {}).items():
        if k not in LABELS:
            conflicts.append({"kind": "unknown_var", "vars": [k], "reason": "ratio_conflict",
                              "th": f"ไม่รู้จักค่า {k} ในตาข่ายอัตราส่วน (เก็บเป็นข้อความในสมุดโลกแทน)"})
            continue
        val[k] = float(x)
        info[k] = {"source": "ratio_locked_by_author", "from": []}

    def propagate():
        changed = True
        while changed:
            changed = False
            for r in rels:
                if any(v in bad for v in r["vars"]):
                    continue
                unknown = [v for v in r["vars"] if v not in val]
                if len(unknown) == 1:
                    u = unknown[0]
                    fn = r["solve"].get(u)
                    if fn is None:
                        continue
                    try:
                        x = fn(val)
                    except (ZeroDivisionError, ValueError, OverflowError):
                        continue
                    if not _valid(u, x):
                        conflicts.append({"kind": "impossible", "relation": r["id"], "vars": r["vars"], "var": u, "value": x,
                                          "reason": "ratio_conflict", **_fixes(r, u, val, locked or {}, _BOUND.get(u, 0.0)),
                                          "th": f"ค่าที่ล็อกทำให้ {LABELS[u][0]} เป็นไปไม่ได้ ({_fmt(x)})"})
                        bad.add(u)             # stop re-solving through this var (no duplicate reports)
                        info[u] = {"source": "ratio_conflict", "from": [v for v in r["vars"] if v != u]}
                        continue
                    val[u] = x
                    info[u] = {"source": "ratio_derived", "from": [v for v in r["vars"] if v != u], "relation": r["id"]}
                    changed = True

    rels = [r for r in rels]
    propagate()
    for s in SOFT:                           # still-free ratios take the pack default, one at a time, re-deriving in between
        if s not in val and not any(c.get("var") == s for c in conflicts):
            val[s] = float(defaults[s])
            info[s] = {"source": "ratio_default", "from": [], "default": float(defaults[s])}
            propagate()
    # a soft ratio the mesh derived AFTER the author fixed its neighbours: it was adjusted away from the default
    adjusted = [{"var": s, "default": defaults[s], "now": val[s]} for s in SOFT
                if s in val and info[s]["source"] == "ratio_derived" and not _agree(val[s], defaults[s])]
    # every relation with all values known must agree
    for r in rels:
        if all(v in val for v in r["vars"]):
            for out in r["vars"]:
                fn = r["solve"].get(out)
                if fn is None:
                    continue
                try:
                    x = fn(val)
                except (ZeroDivisionError, ValueError, OverflowError):
                    continue
                if not _agree(x, val[out]) and not any(c.get("var") == out and c.get("relation") == r["id"] for c in conflicts):
                    conflicts.append({"kind": "disagree", "relation": r["id"], "vars": r["vars"], "var": out, "value": val[out],
                                      "expected": x, "reason": "ratio_conflict", **_fixes(r, out, val, locked or {}),
                                      "th": f"{LABELS[out][0]} = {_fmt(val[out])} แต่ค่าอื่นที่ผูกกันให้ {_fmt(x)}"})
                    break
    checks = []
    vmax = P.get("max_expansion_ly_per_year")
    if "expansion_ly_per_year" in val and vmax:
        v = val["expansion_ly_per_year"]
        if v > vmax:
            c = {"kind": "too_fast", "relation": "speed", "vars": ["expansion_ly_per_year", "radius_ly", "expansion_years"],
                 "var": "expansion_ly_per_year", "value": v, "max": vmax, "reason": "ratio_expansion_too_fast",
                 "fixes": [{"var": "radius_ly", "set_to": vmax * val["expansion_years"], "th": f"ลดรัศมีเขตเหลือไม่เกิน {_fmt(vmax * val['expansion_years'])} ปีแสง"},
                           {"var": "expansion_years", "set_to": val["radius_ly"] / vmax, "th": f"ขยายอายุการขยายตัวเป็นอย่างน้อย {_fmt(val['radius_ly'] / vmax)} ปี"}],
                 "th": f"ขยายตัวเร็ว {_fmt(v)} ปีแสง/ปี เกินที่ไดรฟ์ของยุคทำได้ ({_fmt(vmax)})"}
            conflicts.append(c)
            checks.append({"id": "speed", "ok": False, "reason": "ratio_expansion_too_fast"})
        else:
            checks.append({"id": "speed", "ok": True, "reason": "ratio_expansion_ok"})
    out = {}
    for k in ORDER:
        if k in val:
            out[k] = {"value": val[k], "source": info[k]["source"], "th": LABELS[k][0], "unit": LABELS[k][1], "from": info[k].get("from", [])}
            if "default" in info[k]:
                out[k]["default"] = info[k]["default"]
    for k, i in info.items():
        if k not in out and i["source"] == "ratio_conflict":
            out[k] = {"value": None, "source": "ratio_conflict", "th": LABELS[k][0], "unit": LABELS[k][1], "from": i["from"]}
    return {"values": out, "conflicts": conflicts, "adjusted": adjusted, "checks": checks, "pack": pack.get("id")}


_BOUND = {"occupied_share": 1.0, "tier_factor": 2.0}


def _fixes(r, var, val, locked, at=None):
    """what the author could change so this relation holds: for each locked var of the relation, the value that would work"""
    fixes = []
    for v in r["vars"]:
        if v in locked and v != var and v in r["solve"]:
            probe = dict(val)
            probe.pop(v, None)
            probe[var] = at if at is not None else val.get(var, probe.get(var))
            try:
                x = r["solve"][v](probe)
            except Exception:
                continue
            if x == x and not isinstance(x, complex):
                fixes.append({"var": v, "set_to": x, "th": f"แก้ {LABELS[v][0]} เป็นประมาณ {_fmt(x)} {LABELS[v][1]}"})
    return {"fixes": fixes}


# ----------------------------------------------------------------------------------------------- Thai text
def thai_big(x) -> str:
    x = float(x)
    for lim, word in ((1e12, "ล้านล้าน"), (1e11, "แสนล้าน"), (1e10, "หมื่นล้าน"), (1e9, "พันล้าน"), (1e6, "ล้าน")):
        if abs(x) >= lim:
            return f"{(x / lim):,.2f}".rstrip("0").rstrip(".") + " " + word
    return f"{x:,.0f}"


def _fmt(x) -> str:
    if x is None:
        return "-"
    x = float(x)
    if abs(x) >= 1e6:
        return thai_big(x)
    if abs(x) >= 100:
        return f"{x:,.0f}"
    if abs(x) >= 10:
        return f"{x:,.1f}".rstrip("0").rstrip(".")
    return f"{x:,.2f}".rstrip("0").rstrip(".")


SOURCE_TH = {"ratio_locked_by_author": "คุณเขียน", "ratio_derived": "คำนวณจาก", "ratio_default": "ค่าตั้งต้น", "ratio_conflict": "ขัดกัน"}


def summary_sheet(result) -> dict:
    """"จากที่เขียนไว้ คำนวณได้ ..." - lines with the source of each (data + text only, nothing is saved here)"""
    from . import reasons
    lines = []
    for k in ORDER:
        v = result["values"].get(k)
        if not v:
            continue
        pct = k == "occupied_share"
        shown = f"{v['value'] * 100:.0f}%" if (pct and v["value"] is not None) else _fmt(v["value"])
        src = SOURCE_TH[v["source"]]
        if v["source"] == "ratio_derived" and v["from"]:
            src += " " + " · ".join(LABELS[f][0] for f in v["from"])
        if v["source"] == "ratio_derived" and not v["from"]:
            src = "กฎ: ศูนย์กลางมี 1 แห่งเสมอ"
        if v["source"] == "ratio_default" and k in ("tier_factor",):
            src += " (กฎขนาดเมือง ×10)" if round(v["value"]) == 10 else ""
        unit = "" if (pct or v["unit"] == "ratio") else " " + v["unit"]
        lines.append({"var": k, "label": v["th"], "value": v["value"], "shown": shown + unit, "source": v["source"],
                      "source_th": src, "reason": v["source"], "reason_th": reasons.th(v["source"])})
    text = ["จากที่เขียนไว้ ระบบคำนวณได้:"]
    for ln in lines:
        text.append(f"  - {ln['label']}: {ln['shown']}   [{ln['source_th']}]")
    for a in result["adjusted"]:
        text.append(f"  * {LABELS[a['var']][0]} ปรับจากค่าตั้งต้น {_fmt(a['default'])} เป็น {_fmt(a['now'])} เพื่อให้เข้ากับตัวเลขที่คุณเขียน")
    if result["conflicts"]:
        text.append("ตัวเลขที่เขียนไว้ขัดกัน (ระบบไม่เลือกข้างเอง):")
        for c in result["conflicts"]:
            text.append(f"  ! {c['th']}")
            for f in c.get("fixes", []):
                text.append(f"      ทางแก้: {f['th']}")
    return {"lines": lines, "conflicts": result["conflicts"], "adjusted": result["adjusted"], "checks": result["checks"],
            "text": "\n".join(text), "ok": not result["conflicts"]}
