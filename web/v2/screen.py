"""v2 phase 3 · 3.10 — what the PC tab on the play screen shows (`/api/v2/pc_body`).

    pc_body(db, now_min, view="player") → one dict the screen paints as is: wounds · lost parts · scars ·
                                           the three bars (blood · strength · mind) · need chips · pain ·
                                           bleeding · what the body can't do · the "!" on the button

Read-only: nothing here walks a clock or writes a file (a GET must not move the story). Every word comes from
the same tables the prompts use (body.words · band words) — the screen never has a second set of numbers.

Two views, one filter (plan 3.10 "มุมผู้เล่น = กรอง known"):
    player  a wound nobody has found (known:false) is only "something is wrong in <region>" — no part, no type,
            the same thing the Narrator is told (body.words truth=False)
    author  everything, with the hidden ones marked
"""
from fractions import Fraction

from . import body as B
from . import bodies
from . import races as RACES
from .bodies import rules
from .scene import Save, PC
from .values import band_of

DRAWN = ("adult_m", "adult_f", "teen_m", "teen_f", "child_m", "child_f")   # 3-g step two: all six drawn


def shapes(race: str = "human") -> dict:
    """body_shapes.json — the proportions the X-ray drawer re-maps its adult_m figure with."""
    fp = B.DATA / "races" / race / "body_shapes.json"
    fp = fp if fp.is_file() else B.DATA / "races" / "human" / "body_shapes.json"           # NR: no own sheet → human's
    return (B._load(fp) or {}).get("shapes") or {}


def screen_rows(race: str) -> dict:
    """Which values the PC tab shows — the race's own data (races/<race>.json "screen"), never ids in code
    (rule H1): a race with no blood simply lists no blood bar."""
    return (rules().registry.races.get(race) or {}).get("screen") or {}


def shape_of(card: dict) -> str:
    """The body shape this character should be drawn with (body_shapes.json keys)."""
    sex = {"male": "m", "female": "f", "m": "m", "f": "f"}.get((card or {}).get("sex"), "m")
    try:
        age = int((card or {}).get("age"))
    except (TypeError, ValueError):
        age = 30
    stage = "child" if age < 13 else "teen" if age < 18 else "adult"
    return f"{stage}_{sex}"


def heal_left_days(w: dict, now_min: int):
    """Days until the wound closes at the pace it is going now (untreated open wounds heal at half speed —
    body.stage_of) · None for a permanent one."""
    if w.get("permanent"):
        return None
    elapsed = Fraction(max(0, int(now_min) - int(w["since_min"])))
    slow = bool((B.wtype(w["type"]) or {}).get("open")) and not w.get("treat")
    if slow:
        elapsed /= 2
    left = max(Fraction(0), int(w["heal_min"]) - elapsed)
    return {"days": float(round(left / 1440 * (2 if slow else 1), 1)), "slow": slow}


def _wound_row(w: dict, now_min: int, ps: dict, regions: dict, *, hidden_view: bool) -> dict:
    part = ps.get(w["part"], {})
    reg = part.get("region")
    if hidden_view:                                 # the player's view of a wound nobody has found yet
        return {"id": w["id"], "hidden": True, "region": reg, "region_th": regions.get(reg, ""),
                "words": B.words(w, now_min, truth=False)}
    wt, tr = B.wound_table(), {t["id"]: t["th"] for t in B.treatment_table()["treatments"]}
    t = B.wtype(w["type"]) or {}
    inf = int(w.get("infect") or 0)
    return {"id": w["id"], "part": w["part"], "part_th": part.get("th", w["part"]), "region": reg,
            "region_th": regions.get(reg, ""), "type": w["type"], "type_th": t.get("th", w["type"]),
            "cat": t.get("cat", ""), "sev": w["sev"], "sev_th": wt["severity"][w["sev"]]["th"],
            "stage": B.stage_of(w, now_min),
            "stage_th": dict((a, b) for a, b, _c in wt["stages"]).get(B.stage_of(w, now_min), ""),
            "infect": inf, "infect_th": wt["infection"]["th"][min(inf, 4) - 1] if inf else "",
            "treat": list(w.get("treat") or []), "treat_th": [tr.get(m, m) for m in w.get("treat") or []],
            "back": bool(w.get("back")), "known": bool(w.get("known")), "stump_of": w.get("stump_of"),
            "stump_th": ps.get(w.get("stump_of"), {}).get("th", "") if w.get("stump_of") else "",
            "bleeding": B.bleed_rate([w], now_min) > 0, "heal_left": heal_left_days(w, now_min),
            "words": B.words(w, now_min)}


def pc_body(db, now_min: int, view: str = "player", aid: str = PC) -> dict:
    save = Save(db)
    card = save.actors.get(aid) or {}
    race = bodies.race_of(card, db)                       # K3b · the body it walks with (a stand-in for a race with none)
    ps, regions = B.parts(race), B.body_map(race)["regions"]
    bd = B.load(db, aid)
    author = view == "author"
    ws = sorted(bd["wounds"], key=lambda w: (B.SEV_ORDER.get(w["sev"], 9), w["id"]))
    wounds = [_wound_row(w, now_min, ps, regions, hidden_view=not author and not w.get("known")) for w in ws]

    roots = [p for p in bd["lost"] if not any(a in bd["lost"] for a in B.ancestors(p, race))]
    kind = {w.get("stump_of") or w["part"]: w["type"] for w in bd["wounds"]}
    lost = [{"part": p, "part_th": ps.get(p, {}).get("th", p),
             "verb": {"blind": "บอด", "deaf": "หูหนวก", "tooth_loss": "หัก/หลุด"}.get(kind.get(p), "ขาด"),
             "all": [p] + [d for d in B.descendants(p, race) if d in bd["lost"]]} for p in sorted(roots)]
    marks = [{"part": m["part"], "part_th": ps.get(m["part"], {}).get("th", m["part"]),
              "kind": m["kind"], "kind_th": B.wound_table()["marks"].get(m["kind"], m["kind"])}
             for m in B.marks(db, aid)]

    st = bodies.load(db, aid, race, now_min)      # never walked yet → the race's starting values (not saved)
    rv = rules().view(race)
    vals = (st or {}).get("values") or {}

    def meter(vid):
        row = rv.get(vid)
        if not row or vals.get(vid) is None:
            return None
        v = vals[vid]
        lo, hi = (row.get("range") or [0, 100])
        return {"id": vid, "label": row.get("label") or vid, "value": float(v), "min": lo, "max": hi,
                "word": band_of(row, v) or "", "worse": row.get("worse", "")}

    rows = screen_rows(race)
    bars = [m for m in (meter(v) for v in rows.get("bars") or []) if m]
    # 7-c · every chip row, always (เจ้านาย 09-04 for the old card: "โชว์เสมอ แต่ยุบเป็นแถวเดียว") — a word when it has left
    # the normal band, else the number dimmed: the way down from full to hungry is seen, not only its end
    needs = [m for m in (meter(v) for v in rows.get("chips") or []) if m]
    pain_row = rv.get(rows.get("pain") or "")
    pain = B.pain(bd["wounds"], now_min)
    bleed = B.bleed_rate(bd["wounds"], now_min)
    caps = B.caps(bd["wounds"], bd["lost"], now_min, race)
    fn = B.body_map(race)["functions"]
    shape = shape_of(card)
    sh = shapes(race)
    from .rail import pc_why                       # 7-a · the one rule for the "!" (wounds · bleeding · worst words)
    why = pc_why(ws, bleed, [(rv.get(v), vals.get(v)) for v in (rows.get("bars") or []) + (rows.get("chips") or [])
                             if rv.get(v) and vals.get(v) is not None])
    out = {"ok": True, "engine": "v2", "view": "author" if author else "player", "aid": aid,
            "name": save.name(aid), "race": race, "race_name": RACES.name(db, card.get("race")), "shape": shape,
            "drawn": shape if shape in DRAWN and shape in sh else DRAWN[0], "shape_ready": shape in DRAWN and shape in sh,
            "shape_dims": sh.get(shape if shape in DRAWN and shape in sh else DRAWN[0]), "shape_ref": sh.get(DRAWN[0]),
            "sex": {"male": "m", "female": "f"}.get(card.get("sex"), "m"),
            "now_min": int(now_min), "wounds": wounds, "lost": lost, "marks": marks, "bars": bars, "needs": needs,
            "pain": {"value": float(pain), "word": band_of(pain_row, pain) if pain_row else ""},
            "bleed": {"per_h": float(bleed)},
            "caps": [{"id": f, "th": fn[f], "value": int(v)} for f, v in sorted(caps.items()) if v < 70],
            "alert": bool(why), "alert_why": why,
            "parts": {pid: {"th": p.get("th", pid), "region": p.get("region")} for pid, p in ps.items()}}
    out["gear"] = gear(save, now_min, aid, race)
    return out


def gear(save, now_min: int, aid: str = PC, race: str = "human") -> dict | None:
    """4.11 · what the PC tab shows under the body: worn (with the parts it covers, for the X-ray outline) ·
    in hand · the bag (stacks and pieces, weight / what can be carried) · money in the world's units · the
    skills as words with the way to the next word. Read-only: the ledger is built in memory and never
    flushed (a shop's restock or a born-on-touch purse is not written by looking)."""
    from . import items as I
    from . import skills as SK
    if not I.has_box(save.db, aid):
        return None
    led = I.ledger_for(save, now_min, 0)
    money_id = I.economy()["money"]["id"]
    wt = I.wear_table(race)
    worn, hands, bag, covered = [], [], [], set()

    def row(r):
        k = led.cat.get(r["k"]) or {}
        d = {"id": r.get("i") or r["k"], "name": r.get("name") or k.get("name") or r["k"], "n": int(r["n"]),
             "kg": float(k.get("kg", 0)) * int(r["n"]), "cat": k.get("cat", ""),
             "cat_th": I.economy()["cats"].get(k.get("cat"), ""), "broken": bool(r.get("broken"))}
        if r.get("dur") is not None and k.get("dur_max"):
            d["dur"], d["dur_max"] = int(r["dur"]), int(k["dur_max"])
        return d
    for r in led.box(aid)["rows"]:
        if r["k"] == money_id:
            continue
        if r["at"].startswith("wear:"):
            slot = r["at"][5:]
            k = led.cat.get(r["k"]) or {}
            parts = list(k.get("covers") or (wt.get("slots") or {}).get(slot, {}).get("needs_any") or [])
            region = {B.parts(race).get(p, {}).get("region") for p in parts}
            parts += [d for p in list(parts) for d in B.descendants(p, race) if B.parts(race).get(d, {}).get("region") in region]
            parts = [p for p in parts if not B.parts(race).get(p, {}).get("internal")]     # cloth is drawn on the skin
            covered |= set(parts)
            worn.append(dict(row(r), slot=slot, slot_th=(wt.get("slots") or {}).get(slot, {}).get("th", slot)))
        elif r["at"].startswith("hand:"):
            hands.append(dict(row(r), hand=r["at"][5:], hand_th=I.at_th(r["at"], race)))
        elif r["at"] in ("bag", "stock"):
            bag.append(row(r))
    cap = led.capacity(aid)
    sheet = SK.load(save.db, aid)
    skills = []
    for sid, e in sorted(sheet["skills"].items(), key=lambda x: (-SK.rusted(x[1], now_min), x[0])):
        lvl = SK.rusted(e, now_min)
        word = SK.band(lvl)
        lo = max([t for t, w in SK.table()["bands"] if t <= lvl] or [0])
        nxt, nword = SK.next_band(lvl)
        pct = 100 if nxt is None else round((lvl - lo) * 100 / max(1, nxt - lo))
        skills.append({"id": sid, "name": e.get("name") or sid, "cat_th": (SK.table()["cats"].get(e.get("cat")) or {}).get("th", ""),
                       "word": word or "ยังไม่เป็น", "next": nword, "pct": pct,
                       "rusty": lvl < int(e.get("lvl", 0))})
    m = led.money(aid)
    return {"money": m, "money_th": I.money_words(save.db, m), "worn": worn, "hands": hands, "bag": bag,
            "load": {"kg": round(float(led.weight(aid)), 1), "cap": None if cap is None else int(cap)},
            "covered": sorted(covered), "skills": skills}
