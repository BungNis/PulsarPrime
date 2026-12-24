"""ANATOMY 11-08 (เจ้านาย: 'ผู้หญิงจะแบ่งเป็นส่วน การสอดใส่-ปากช่องคลอด-โพรงช่องคลอด-ปากมดลูก-ในมดลูก …
ระบบรู้ว่าถึงไหนแล้วจะได้ตรวจสอบความยาว … ชนปากมดลูกแล้วดันต่อไปไม่ได้ถ้าไม่พยายามอย่างมาก … ส่วนคอ มีกี่ส่วน' ·
'ความสมจริงด้านกายวิภาคเราเน้นจากตรรกะโดจิน' · 'การกระทำนำ ไม่ใช่ EXP อย่างเดียว').
How far the other's size goes this turn: the tip is a POSITION in inches against the taker's own anatomy (computed from
their height — the player cannot set it), turned into named zones (vagina 8 · mouth 6 · anus 6), gated by the ACTION:
the cervix is the first stop EVERY time; pressing it needs force, passing it needs force two turns running and a big
one. The rest stays outside. The prose gets words, never a number. Numbers live in data/npc/depth.json.
Also here: the semen deposit (ml, where it lands, how long it stays, the bulge it makes) and the condom state."""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "npc" / "depth.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def kind_of(act) -> str:
    """The way in this act takes a size: fit mouth → mouth · a penetrative act into the anus → anus · else vagina · '' none."""
    from . import intim as IN
    sp = IN.act_spec(act)
    if sp.get("fit") == "mouth":
        return "mouth"
    if sp.get("fit") == "pen" or sp.get("pen") and "genitals" in (sp.get("use") or []):
        return "anus" if "anus" in (sp.get("on") or []) else "vagina"
    return ""


def length_in(b: dict, size) -> float | None:
    """The length in inches: the author's own number in `form` (นิ้ว · ซม), else the size word's middle."""
    from . import intim as IN
    form = str((b or {}).get("form") or "")
    m, c = IN._INCH.search(form), IN._CM.search(form)
    if m:
        return float(m.group(1))
    if c:
        return float(c.group(1)) / 2.54
    v = table()["length_in"].get(size or "")
    return float(v) if v is not None else None


def scale(height) -> float:
    t = table()
    if not height:
        return 1.0
    return max(float(t["min_scale"]), min(float(t["max_scale"]), int(height) / float(t["ref_cm"])))


def _num(expr, an) -> float:
    """A zone bound: a number is inches at ref_cm (× the taker's scale) · C/CL/UL are the anatomy's own (already scaled)."""
    if isinstance(expr, (int, float)):
        return float(expr) * an["r"]
    total = 0.0
    for part in str(expr).split("+"):
        part = part.strip()
        if part in ("C", "CL", "UL"):
            total += float(an[part])
        elif part == "R":
            total += float(an["r"])
        else:
            total += float(part) * an["r"]
    return total


def anatomy(kind: str, height) -> dict:
    """The taker's own numbers this turn: r (height scale) · C (cervix at) · CL (cervix length) · UL (uterine cavity) ·
    limit (the hard end of the way in). Computed, never authored on the card."""
    t = table()
    an = {"r": scale(height), "C": 0.0, "CL": 0.0, "UL": 0.0}
    if kind == "vagina":
        v = t["anatomy"]["vagina"]
        an["C"] = float(v["cervix_at"]) * an["r"]
        an["CL"] = float(v["cervix_len"]) * an["r"]
        an["UL"] = float(v["uterus_len"]) * an["r"]
        an["limit"] = an["C"] + an["CL"] + an["UL"]
    else:
        an["limit"] = float(t["kinds"][kind]["zones"][-1]["to"]) * an["r"]
    return an


def zones(kind: str, height) -> list:
    """The zones of this way in, with from/to resolved to inches for this body."""
    an = anatomy(kind, height)
    out = []
    for z in table()["kinds"][kind]["zones"]:
        d = dict(z)
        d["from"] = _num(z["from"], an)
        d["to"] = _num(z["to"], an)
        out.append(d)
    return out


def pose_factor(pose_row: dict) -> float:
    """How much of a length a pose lets in: a deep one almost all of it, a shallow one only part."""
    f = table()["pose_factor"]
    r = pose_row or {}
    if r.get("cat") in table()["deep_cats"] or r.get("depth") == "deep":
        return float(f["deep"])
    if r.get("depth") == "shallow":
        return float(f["shallow"])
    return float(f["normal"])


def pose_penalty(pose_row) -> float:
    """DEPTHFIX · the inches a pose takes off the way in (a fixed subtraction, not a multiplier): a long man in a shallow
    pose still reaches deep, a short one loses most of what he had. The row's own `depth`/category decides."""
    t = table().get("pose_penalty_in") or {}
    r = pose_row or {}
    if r.get("cat") in table()["deep_cats"] or r.get("depth") == "deep":
        return float(t.get("deep", 0))
    if r.get("depth") == "shallow":
        return float(t.get("shallow", 2.0))
    return float(t.get("normal", 0.75))


def force_need(exp) -> int:
    """DEPTHFIX · how many force-turns a brutal gate needs from this body's experience (2 fresh · 1 at 30 · 0 at 60 ·
    -1 at 90 = it passes without force)."""
    t = table().get("force_need") or {}
    e = int(exp or 0)
    if e >= 90:
        return int(t.get("exp90", -1))
    if e >= 60:
        return int(t.get("exp60", 0))
    if e >= 30:
        return int(t.get("exp30", 1))
    return int(t.get("fresh", 2))


def size_state(bd: dict, kind: str, rank: int, length: float, ongoing: bool, now_min, small: bool = False) -> dict:
    """FB7 12-05 · experience counted per SIZE (เจ้านาย: "ประสบการณ์ไม่น่าจะเจอใหญ่ขนาดนี้ … ตอนอมก็ฝ่าได้ง่ายๆ เกินไป"
    · เคาะ ชินช้า ไม่มีวันง่าย). General `exp` covers the ordinary sizes only; a size above them is learned scene by scene
    in `size_life[kind][rank] = {n, at}`. → {known, prior (scenes at ≥ this rank before this one), strain (None = the
    general table decides), exp (what the gates see), first (never taken a size like this)}."""
    t = table().get("size_life") or {}
    exp = int((bd or {}).get("exp") or 0)
    known = int(t.get("known_exp20", 2)) if exp >= 20 else int(t.get("known_fresh", 1))
    ks = ((bd or {}).get("known_size") or {}).get(kind)    # DEPTH2 12-07 · the author's word: the size this body has met
    if isinstance(ks, int) and not isinstance(ks, bool) and 0 <= ks <= 4:
        known = ks
    rank = int(rank or 0)
    if rank <= known:
        return {"known": known, "prior": None, "strain": None, "exp": exp, "first": False}
    life = ((bd or {}).get("size_life") or {}).get(kind) or {}
    rows = [(int(r), v) for r, v in life.items() if str(r).isdigit() and isinstance(v, dict)]
    n = sum(int(v.get("n") or 0) for r, v in rows if r >= rank)
    last_at = max([int(v.get("at") or 0) for r, v in rows if r >= rank] or [0])
    if not rows:                                           # FB7 · a save from before: the deepest it ever took counts once
        dl = (((bd or {}).get("depth_life") or {}).get(kind) or {})
        if float(dl.get("max_in") or 0) >= 0.8 * float(length or 0) > 0:
            n, last_at = 1, int(now_min or 0)
    prior = max(0, n - (1 if ongoing else 0))
    if now_min is not None and last_at and prior and int(now_min) - last_at > int(t.get("gap_days", 14)) * 1440:
        prior = max(0, prior - int(t.get("gap_back", 2)))  # a long gap: the body has partly forgotten it
    strain = 2 if prior < int(t.get("adapt_scenes", 3)) else (1 if prior < int(t.get("fit_scenes", 6)) else 0)
    if rank >= int(t.get("never_fit_rank", 4)):
        strain = max(1, strain)
    if small:
        strain = min(2, strain + 1)
    cap = int(t.get("exp_cap_abnormal", 50)) if rank >= int(t.get("never_fit_rank", 4)) else int(t.get("exp_cap", 59))
    return {"known": known, "prior": prior, "strain": strain, "first": prior == 0 and n <= (1 if ongoing else 0),
            "exp": min(exp, prior * int(t.get("exp_per_scene", 20)), cap)}


def size_note(bd: dict, kind: str, rank: int, now_min) -> None:
    """FB7 · a new scene with a size above the ordinary: one more scene of it for this body (written by attach)."""
    sl = dict((bd or {}).get("size_life") or {})
    k = dict(sl.get(kind) or {})
    if not k:                                              # keep the seeded scene of a save from before
        dl = (((bd or {}).get("depth_life") or {}).get(kind) or {})
        if float(dl.get("max_in") or 0) > 0 and dl.get("gates"):
            k[str(int(rank))] = {"n": 1, "at": int(now_min or 0)}
    r = dict(k.get(str(int(rank))) or {})
    r["n"] = int(r.get("n") or 0) + 1
    r["at"] = int(now_min or 0)
    k[str(int(rank))] = r
    sl[kind] = k
    bd["size_life"] = sl


def grip(save, ev: dict, out: dict, act, rl: dict) -> dict:
    """FB7 12-05 · a hand on a big size (เคาะ ผลต่อมือ/การจับ): do the fingers meet around it · how many palms its length
    takes · whether the head still stands out above both hands. {} when the size is ordinary."""
    from . import intim as IN
    if IN.act_id(act) != "hand":
        return {}
    getter = next((x for x, r in (rl or {}).items() if "genitals" in (r.get("got") or [])), None)
    giver = next((x for x, r in (rl or {}).items() if "hand" in (r.get("used") or []) and x != getter), None)
    if not getter or not giver or (save.actors.get(getter) or {}).get("sex") != "male":
        return {}
    g = table().get("grip") or {}
    size = IN.size_of(IN.body(save.db, getter), "male")
    rank = int(IN.table()["size"]["rank"].get(size, 1))
    if rank < int(g.get("min_rank", 2)):
        return {}
    L = length_in(IN.body(save.db, getter), size) or 0
    girth = _girth(rank)
    sc = scale(IN.height_of(save, giver))
    meet = girth <= float(g.get("meet_in", 5.0)) * sc
    palms = L / (float(g.get("palm_in", 3.3)) * sc) if L else 0
    th = ("นิ้วมือกำรอบได้มิด" if meet else "นิ้วมือกำไม่รอบ ปลายนิ้วกับนิ้วโป้งห่างกัน") + " · " + \
        ("มือเดียวกำได้เกือบทั้งลำ" if palms <= 1.3 else
         "ต้องใช้สองมือต่อกัน" + (" แล้วส่วนหัวยังโผล่พ้นมือบนขึ้นมา" if palms > 2.1 else "")) + \
        (" · ยาวเทียบได้กับแขนท่อนล่างของเธอ" if palms > 2.4 else "")
    return {"who": giver, "of": getter, "size": size, "rank": rank, "meet": meet, "palms": round(palms, 2), "th": th}


def scene_gap() -> int:
    return int((table().get("scene") or {}).get("gap_min", 30))


def push(text: str, pose_row: dict) -> tuple:
    """(want, by): want 'deep' | 'shallow' | '' — the player's words first (by 'player'), then the pose (its depth · a deep
    category · by 'pose')."""
    t, low = table(), str(text or "").lower()
    if any(w in low for w in t["shallow_words"]):
        return "shallow", "player"
    if any(w in low for w in t["deep_words"]):
        return "deep", "player"
    r = pose_row or {}
    if r.get("cat") in t["deep_cats"] or r.get("depth") == "deep":
        return "deep", "pose"
    if r.get("depth") == "shallow":
        return "shallow", "pose"
    return "", ""


def force_given(text: str, pose_row: dict, mods=()) -> bool:
    """The ACTION that lets a gate open: his own force words · a rough/fast mod · a deep pose. Never experience alone."""
    low = str(text or "").lower()
    if any(w in low for w in table()["force_words"]):
        return True
    if any(m in ("rough", "fast") for m in (mods or ())):
        return True
    r = pose_row or {}
    return bool(r.get("cat") in table()["deep_cats"] or r.get("depth") == "deep")


def _band(rows, x):
    return next((w for lo, w in rows if x >= lo), rows[-1][1]) if rows else ""


def _upto(rows, x):
    return next((w for hi, w in rows if x <= hi), rows[-1][1]) if rows else ""


def _may_bulge(k: dict, level: str, rank: int, small: bool) -> bool:
    br = k.get("bulge_rank") or {}
    sr = k.get("small_rank") or {}
    return int(rank) >= int(br.get(level, 99)) or (small and level in sr and int(rank) >= int(sr[level]))


def _girth(rank: int) -> float:
    g = table()["girth_in"]
    words = ["เล็ก", "ปกติ", "ใหญ่", "ใหญ่มาก", "ผิดปกติ"]
    return float(g.get(words[max(0, min(4, int(rank)))], 4.3))


def build_of(save, who: str) -> str:
    """FB9 F3 ข้อ 10 · the receiver's build as the bulge table reads it: slim · average · plump — off the card's build word
    (heft.level: ผอม … อ้วน, drifting with play). A body under frame.small_cm counts as slim unless the build says plump."""
    from . import heft as HF, intim as IN
    ba = table()["bulge_axes"]["build"]
    try:
        lv = int(HF.level(save, who, "build"))
    except Exception:
        lv = 50
    h = IN.height_of(save, who)
    small = bool(h) and int(h) < int(IN.table()["frame"]["small_cm"])
    if lv >= int(ba["plump_min"]):
        return "plump"
    return "slim" if (small or lv <= int(ba["slim_max"])) else "average"


def bulge_from_zone(kind: str, rank: int, build) -> str:
    """FB9 F3 ข้อ 10 · the first zone of this canal from which the other's size shows from outside: girth (rank) × the
    receiver's build decide WHETHER and how early, the depth decides WHERE it reaches. '' = nothing new (ใหญ่ลงมา = เดิม)."""
    ba = table()["bulge_axes"]
    row = (ba["from"].get(str(int(rank or 0))) or {}).get(str(build or "average"))
    return ((ba["zone"].get(kind) or {}).get(row) or "") if row else ""


def reach(kind: str, length: float, height, rank: int, exp: int, want: str, by: str = "", prev=None,
          mods=(), pose_row=None, force: bool = False, force_n: int = 0, opened=None, hw_in=None, ar=None,
          pain=None, pace: bool = False, build=None) -> dict:
    """The tip and the zone it reaches this turn → {kind, stage (1-based), key, alias, th, tip_in, zone_from, zone_to,
    gate, stopped, bulge (broad: neck/belly), bulge_level, bulge_th, left_th, react_th, over, by, hw_in, full,
    through_open, opened_new}. The tip = min(length, the anatomy's end) − the pose's penalty, then each zone's gate is
    walked in order: the cervix stops it unless force was given, pressing past needs force, passing needs force two turns
    running. DEPTHFIX: a gate already `opened` this scene passes without force; once `through` is open the way takes the
    whole length (โดจิน); experience lowers the force a gate needs (force_need). DEPTH2 12-07: `pace` = a size above what the
    body knows — a default-full kind then walks prev+step (first on the scene's first turn), `want deep` included."""
    from . import intim as IN
    t, k = table(), table()["kinds"][kind]
    an = anatomy(kind, height)
    zs = zones(kind, height)
    small = bool(height) and int(height) < int(IN.table()["frame"]["small_cm"])
    rank, exp = int(rank or 0), int(exp or 0)
    length = float(length or 0)
    opened = dict(opened or {})
    through_open = ("through" in opened) or ("esophagus_deep" in opened)
    limit = max(float(an["limit"]), length) if through_open else float(an["limit"])   # โดจิน: the opened way takes all
    raw = max(0.0, min(length, limit) - pose_penalty(pose_row) * an["r"])
    paced = bool(pace) and k["default"] == "full"          # DEPTH2 12-07 · a size the body has not met goes in by stages
    if want == "shallow":                                  # the player's 'แค่ปลาย' is the tip · a shallow pose part way
        cap = zs[0]["to"] if (by == "player" or kind == "mouth") else zs[int(k.get("shallow_pose", 1)) - 1]["to"]
        desired = min(raw, cap)
    elif want == "deep" and not paced:
        desired = raw
    elif k["default"] == "full" and not paced:
        desired = raw
    elif prev:
        step = int(k["rough_step"] if "rough" in (mods or ()) else k["step"])
        idx = max(1, int(prev) + step)
        desired = min(raw, zs[min(idx, len(zs)) - 1]["to"])
    else:
        desired = min(raw, zs[int(k["first"]) - 1]["to"])
    need = force_need(exp)
    high = 85
    try:
        high = int(IN.table()["arousal"]["dial"]["high"])
    except Exception:
        pass
    hard = bool(force) or force_given("", pose_row, mods)     # the ACTION only (the caller reads the player's words)
    force_ok = hard or need < 0 or (kind == "mouth" and exp >= 30)
    if not force_ok and need <= 0 and ar is not None and int(ar) >= high:
        force_ok = True                                    # DEPTHFIX · experience + high want: it opens on its own
    brutal_ok = hard and force_n >= max(1, need) and (rank >= 3 or exp >= 60)
    if need < 0:
        brutal_ok = True
    if not brutal_ok and need <= 0 and ar is not None and int(ar) >= high:
        brutal_ok = True                                   # DEPTHFIX · experience + high want passes even the brutal gate
    if kind == "mouth" and exp >= 60:                      # Q15 · a throat that knows the way does not need two turns
        brutal_ok = True
    girth = _girth(rank) / 3.14159                          # circumference → the throat's own diameter
    deep_cap = float(t["anatomy"]["throat"]["deep_capacity"])
    if small:                                               # Q15 · a small body's throat has less room
        deep_cap = deep_cap * 0.9
    tip, stopped, gate_at = desired, False, ""
    for i, z in enumerate(zs):
        if tip <= z["from"] + 1e-9:
            break
        gate, why, ok = z.get("gate") or "normal", "", True
        if z.get("key") in opened:                         # DEPTHFIX · opened earlier in this scene: passes
            ok, why = True, ""
            gate = "opened"
        elif gate == "force" and not force_ok:
            ok, why = False, "force"
        elif gate == "brutal" and not brutal_ok:
            ok, why = False, "brutal"
        if z.get("rank") and rank < int(z["rank"]) and not through_open:
            ok, why = False, why or "rank"
        if kind == "mouth" and i >= 5 and not hard and girth > deep_cap:    # too wide for this throat's deepest room
            ok, why = False, "force"
        if not ok:
            tip, stopped, gate_at = z["from"], True, why
            break
    tip = max(0.0, min(tip, limit))
    idx = len(zs) - 1
    for i, z in enumerate(zs):
        if tip <= z["to"] + 1e-9:                          # a tip ON a boundary stays in the zone it just reached
            idx = i
            break
    z = zs[idx]
    opened_new = {q["key"] for q in zs if q.get("gate") in ("force", "brutal") and tip > q["from"] + 1e-9}
    left = max(0.0, (length - tip) / length) if length else 0.0
    tol = int(_band(list(reversed(k["tol"])), exp))
    over = (idx + 1) > tol
    deep = (idx + 1) >= 4
    rk = k["react"]
    react = rk.get("over_deep") if over and deep and rk.get("over_deep") else rk.get("over") if over else \
        (rk.get("ok_deep") if deep and rk.get("ok_deep") else rk.get("ok") if deep or kind == "mouth" and idx + 1 >= 3 else "")
    broad, level, bulge_th = "", "", ""
    if z.get("bulge") and _may_bulge(k, z["bulge"], rank, small):
        level = z["bulge"]
        if kind == "vagina" and z["key"] == "uterus" and tip >= an["limit"] - 0.28 * an["r"]:
            level = "belly_high"                            # the tip is at the fundus: the shape climbs above the navel
        broad = "neck" if level.startswith("neck") else "belly"
        bulge_th = _upto(k["bulge_th"].get(level) or [], length)
    zf = bulge_from_zone(kind, rank, build)                 # FB9 F3 · girth × build: the shape shows from an earlier zone
    if not level and zf:
        zi = next((i for i, q in enumerate(zs) if q["key"] == zf), None)
        if zi is not None and idx >= zi:
            level = table()["bulge_axes"]["level"]
            broad = "belly"
            bulge_th = _upto(k["bulge_th"].get(level) or [], length)
    return {"kind": kind, "stage": idx + 1, "key": z["key"], "alias": z.get("alias") or "", "th": z["th"],
            "tip_in": round(tip, 3), "zone_from": round(z["from"], 3), "zone_to": round(z["to"], 3),
            "gate": z.get("gate") or "normal", "stopped": stopped, "stop_gate": gate_at,
            "bulge": broad, "bulge_level": level, "bulge_th": bulge_th,
            "left_th": _upto(t["left_th"], left).replace("{out}", k["out"]), "left": round(left, 3),
            "react_th": react, "over": over, "by": by, "force_n": int(force_n or 0), "length": length,
            "hw_in": round(max(float(hw_in or 0), tip), 3), "full": bool(length and tip >= length - 0.25),
            "through_open": through_open, "opened_new": sorted(opened_new), "limit": round(limit, 3)}


def _scene_state(save, a: str, b: str, kind: str, turn: int, now_min=None, place=None):
    """DEPTHFIX · the depth state of THIS scene from either side's file — None when the scene has ended. A scene runs on
    while the game clock has moved at most `scene.gap_min` minutes, the day has not turned over, and the place is the same.
    A turn with no sex label never calls attach, so the state simply stays young. Older saves (no at_min) keep the old
    turn-adjacency rule."""
    from . import intim as IN
    gap = scene_gap()
    best = None
    for p in (IN.pair(save.db, a, b), IN.pair(save.db, b, a)):
        d = p.get("depth")
        if not isinstance(d, dict) or d.get("kind") != kind:
            continue
        if now_min is not None and d.get("at_min") is not None:
            dt = int(now_min) - int(d["at_min"])
            if dt < 0 or dt > gap:
                continue
            if (int(now_min) // 1440) != (int(d["at_min"]) // 1440):
                continue                                   # the day turned over: a new scene
        elif int(turn) - int(d.get("t", -9)) not in (0, 1):
            continue
        if place and d.get("place") and d.get("place") != place:
            continue
        if best is None or int(d.get("t", -1)) >= int(best.get("t", -1)):
            best = d
    return best


def _last_depth(save, a: str, b: str, kind: str, turn: int):
    """The stage this pair reached last turn through either side's file — None when the chain broke (old rule)."""
    return _scene_state(save, a, b, kind, turn)


def _life(save, a: str, kind: str) -> dict:
    from . import intim as IN
    return dict((IN.body(save.db, a).get("depth_life") or {}).get(kind) or {"max_in": 0, "gates": {}})


def _life_open(save, a: str, kind: str) -> dict:
    """The gates this body has ever had opened in this kind — a body that has been through it before needs less."""
    return dict(_life(save, a, kind).get("gates") or {})


def _save_life(save, a: str, kind: str, st: dict) -> None:
    from . import intim as IN
    bd = IN.body(save.db, a)
    life = dict(bd.get("depth_life") or {})
    life[kind] = st
    bd["depth_life"] = life
    IN.save_body(save.db, a, bd)


def _old_stage(kind: str, s) -> int:
    """A saved old stage (1-5) → its zone index in the new list (via the alias)."""
    zs = table()["kinds"][kind]["zones"]
    old = ["tip", "mouthful", "throat", "down", "base"] if kind == "mouth" else \
        ["entrance", "half", "end", "press", "beyond"]
    try:
        key = old[int(s) - 1]
    except (ValueError, IndexError, TypeError):
        return 0
    return next((i + 1 for i, z in enumerate(zs) if z["key"] == key or z.get("alias") == key), 0)


# ── the semen deposit ───────────────────────────────────────────────────────────────────────────────────────────────
def cum_ml(rank_word, now_min, prev_peak, chain_n) -> float:
    """ml this release: base × size × days pent up (cap 4×) × the repeat decay of a chain (0.5 · 0.25 · 0.1 · floor 1)."""
    c = table()["cum"]
    base = float(c["base_ml"]) * float(c["rank_x"].get(rank_word or "", 1))
    days = (int(now_min) - int(prev_peak)) / 1440.0 if prev_peak is not None else 3.0
    fac = min(float(c["pent_cap"]), next((w for lo, w in reversed(c["pent_days"]) if days >= lo), 1.0))
    rep = float(c["repeat_x"][min(max(int(chain_n or 1) - 1, 0), len(c["repeat_x"]) - 1)])
    return max(1.0, base * float(fac) * rep)


def cum_band(ml: float) -> str:
    return next((w for lo, w in reversed(table()["cum"]["bands"]) if float(ml) >= lo), table()["cum"]["bands"][0][1])


def cum_floor_ml(card: dict) -> float:
    """FB9 F3 ข้อ 11 Q3 · the least a card's own amount can fall to when releases repeat: a card มาก never below the ปกติ band,
    มหาศาล never below มาก (cumfx.vol_floor → the band's lower edge). 0 = no floor."""
    fl = (table().get("cumfx") or {}).get("vol_floor") or {}
    band = fl.get(str((card or {}).get("vol") or ""))
    if not band:
        return 0.0
    return next((float(lo) for lo, w in table()["cum"]["bands"] if w == band), 0.0)


def cum_ml_card(size, now_min, prev_peak, chain_n, card: dict) -> float:
    """The release in ml with the card's amount: base release × the card's volume, repeats still reduce it as before — but
    never under the card's floor (cum_floor_ml)."""
    return max(cum_ml(size, now_min, prev_peak, chain_n) * float(card["vol_x"]), cum_floor_ml(card))


def visual_kind(where: str) -> str:
    """The visual table a landing place reads: inside · outside · mouth · condom (cumfx.visual.where)."""
    return ((table().get("cumfx") or {}).get("visual") or {}).get("where", {}).get(str(where or ""), "inside")


def visual(band: str, kind: str = "inside", step: int = 0) -> str:
    """FB9 F3 ข้อ 11 Q2 · the picture for an amount band at a landing kind — `step` climbs it (a long release, one a turn)."""
    v = (table().get("cumfx") or {}).get("visual") or {}
    rows = v.get(kind) or v.get("inside") or []
    names = [w for _lo, w in table()["cum"]["bands"]]
    i = names.index(band) if band in names else 0
    return rows[min(len(rows) - 1, i + max(0, int(step)))] if rows else ""


def cum_player(text: str, ml: float) -> float:
    """Q25 · the player's own words win: 'เต็ม/ทะลัก' lifts the amount to the next band, 'นิดเดียว' drops it."""
    low = str(text or "").lower()
    c = table()["cum"]
    if any(w in low for w in c.get("down_words") or ()):
        return min(float(ml), 9.0)
    if any(w in low for w in c.get("up_words") or ()):
        return max(float(ml), 40.0) if not any(w in low for w in ("ทะลัก", "มหาศาล", "ล้น")) else max(float(ml), 80.0)
    return float(ml)


def cum_outside(text: str) -> bool:
    """The player says it did not land inside (withdrawn · on the belly · in the condom)."""
    low = str(text or "").lower()
    return any(w in low for w in table()["cum"].get("pull_out_words") or ())


def cum_where(kind: str, d: dict, height) -> str:
    """Where it lands: the uterus only once the tip is past the cervix · a throat's own zone decides swallow/stomach."""
    an = anatomy(kind, height)
    tip = float((d or {}).get("tip_in") or 0)
    if kind == "vagina":
        return "uterus" if tip >= an["C"] + an["CL"] - 1e-9 else "vagina"
    if kind == "anus":
        return "colon" if tip >= 9.5 * an["r"] else "rectum"
    idx = int((d or {}).get("stage") or 1)
    if idx <= 2:
        return "mouth"
    if idx == 3:
        return "throat"
    return "stomach"


def cum_active(bd: dict, now_min) -> list:
    """The deposits still inside (each leaks out after its own stay)."""
    c = table()["cum"]
    return [x for x in (bd.get("cum") or [])
            if int(now_min) - int(x.get("at") or 0) <= int(c["stay_h"].get(x.get("where") or "", 2)) * 60]


def cum_bulge(bd: dict, now_min, height) -> tuple:
    """(broad, level, th) for the liquid still inside — the same 3 levels as a body's own depth, one step lower for a small body."""
    c = table()["cum"]
    ml = sum(float(x.get("ml") or 0) for x in cum_active(bd, now_min))
    if ml <= 0:
        return "", "", ""
    small = bool(height) and int(height) < 160
    fac = 0.6 if small else 1.0
    level = ""
    for name, rows in c["bulge"].items():
        lo = float(rows[0][0]) * fac
        if ml >= lo:
            level = name
    if not level:
        return "", "", ""
    return ("neck" if level.startswith("neck") else "belly"), level, c["bulge"][level][0][1]


# ── CUMFX (12-05) · how much, how hard, how long — and where it lands outside ────────────────────────────────────
def cum_card(save, who: str) -> dict:
    """The male body's release off his card (intim.json cum_vol · cum_force · cum_len — words; empty = by his size):
    {vol, vol_x, force, cm, len, more}. more = the turns it keeps coming after the climax turn."""
    from . import intim as IN
    c = table().get("cumfx") or {}
    bd = IN.body(save.db, who) or {}
    size = IN.size_of(bd, (save.actors.get(who) or {}).get("sex")) or ""
    vol = str(bd.get("cum_vol") or "")
    vol = vol if vol in (c.get("vol") or {}) else ""
    force = str(bd.get("cum_force") or "")
    force = force if force in (c.get("force") or {}) else (c.get("force_by_rank") or {}).get(size, "ปกติ")
    ln = str(bd.get("cum_len") or "")
    ln = ln if ln in (c.get("len") or {}) else ""
    more = int((c.get("len") or {}).get(ln, 0))
    if more and vol == "มหาศาล" and ln == "ไม่หยุด":
        more += int(c.get("len_huge_extra") or 0)
    return {"vol": vol, "vol_x": float((c.get("vol") or {}).get(vol, 1)), "force": force,
            "cm": int((c.get("force") or {}).get(force, 30)), "len": ln, "more": more}


def spots_for(act, reach_cm: int) -> list:
    """The places a release can reach from this act's usual arrangement, nearest first, cut at the reach."""
    c = table().get("cumfx") or {}
    sp = c.get("spots") or {}
    aid = str(act or "")
    key = aid if aid in sp else (c.get("spot_alias") or {}).get(aid, "default")
    rows = sp.get(key) or sp.get("default") or []
    got = [r for r in rows if int(r[2]) <= int(reach_cm)]
    return got or rows[:1]


def spray(save, ev: dict, out: dict, player_text: str, turn: int, now_min=None, write: bool = True, only=None) -> dict:
    """CUMFX · after attach: every male who finished this turn — his card's force and reach, where it can land outside
    (any act: a hand, a mouth pulled off, breasts, a pull-out), an inside load past what the place holds (overflow while
    still pulsing), a condom that swells, and a release that keeps coming over the next turns (cum_run)."""
    from . import intim as IN
    c = table().get("cumfx") or {}
    act = out.get("act") or IN.act_id(ev.get("act")) or ev.get("act")
    rl = out.get("roles") or {}
    out.setdefault("cum", {})
    nm = int(now_min or 0)
    for who in (list(only) if only is not None else out.get("peaked") or []):    # PEAKCATCH · `only`: the caught ones
        if (save.actors.get(who) or {}).get("sex") != "male":
            continue
        r = rl.get(who) or {}
        if "genitals" not in (r.get("used") or []) and "genitals" not in (r.get("got") or []):
            continue
        card = cum_card(save, who)
        mine = [(t, e) for t, e in out["cum"].items() if isinstance(e, dict) and e.get("by") == who]
        target = r.get("with") or next((x for x in (out.get("pair") or []) if x != who), None)
        if not mine:                                         # nothing went in (a hand · breasts · thighs …): outside
            size = IN.size_of(IN.body(save.db, who), (save.actors.get(who) or {}).get("sex"))
            ml = cum_ml_card(size, nm, (out.get("_prev_peak") or {}).get(who) or (out.get("_pent_from") or {}).get(who),
                             (out.get("chain") or {}).get(who) or 1, card)
            ml = cum_player(player_text, ml)
            e = {"band": cum_band(ml), "where": "outside", "ml": round(ml, 1), "by": who}
            key = target or who
            out["cum"][key] = e
            mine = [(key, e)]
        for t, e in mine:
            e["force"], e["reach"] = card["force"], card["cm"]
            where = e.get("where") or ""
            # VOICEPLAY V4 12-22 (เจ้านาย: "หลั่งนานมักพ่วงมากับปริมาณที่มากขึ้นขณะที่อยู่ข้างใน") · a long release no longer runs
            # over the next turns (cum_run): its extra pulses are added to THIS load now, and the prose infers the result
            # (it fills, spills while still in). The extra counts as the same load (run=True) for the scene counter.
            if card["more"]:
                xs = c.get("run_x") or [0.5]
                base = float(e.get("ml") or 0)
                extra = round(sum(base * float(xs[min(k, len(xs) - 1)]) for k in range(int(card["more"]))), 1)
                if extra > 0:
                    e["ml"] = round(base + extra, 1)
                    e["band"] = cum_band(e["ml"])
                    e["long"] = True
                    if write and t and where not in ("outside", "condom", ""):
                        _cum_add(save, t, {"ml": extra, "by": who, "where": where, "band": e["band"], "at": nm,
                                           "t": int(turn), "run": True}, nm)
            if where == "condom":
                size = IN.size_of(IN.body(save.db, who), (save.actors.get(who) or {}).get("sex"))
                ml = cum_ml_card(size, nm, (out.get("_prev_peak") or {}).get(who), (out.get("chain") or {}).get(who) or 1, card)
                e["swell"] = cum_band(cum_player(player_text, ml))
            elif where == "outside":
                sp = spots_for(act, card["cm"])
                e["spots"] = [f"{a} ({'เขาเอง' if o == 'self' else 'รอบตัว' if o == 'place' else 'อีกฝ่าย'})" for a, o, _cm in sp]
                e["strong"] = int(card["cm"]) >= int(c.get("strong_cm") or 60)
                if write:                                    # VOICEPLAY V3 · where it landed stays on the body / clothes / place
                    try:
                        from . import mess as MESS
                        MESS.note_outside(save, who, t, e, act, nm)
                    except Exception:
                        pass
            else:
                cap = float((c.get("cap_ml") or {}).get(where, 0) or 0)
                e["over"] = bool(cap) and float(e.get("ml") or 0) > cap
            if False and card["more"]:                       # VOICEPLAY V4 · cum_run retired: the long release lands in one turn (above)
                e["run"] = card["more"]
                if write:
                    bd = IN.body(save.db, who)
                    bd["cum_run"] = {"left": card["more"], "n": 0, "to": t, "where": where, "ml": float(e.get("ml") or 0),
                                     "band": e.get("band") or "", "t": int(turn), "at": nm, "act": act,
                                     "spots": (e.get("spots") or [])[:3]}
                    IN.save_body(save.db, who, bd)
    return out["cum"]


def cum_run_turn(save, tc, write: bool = True) -> list:
    """CUMFX · a release still going from an earlier turn: each turn it pulses again, weaker (run_x), the amount adding
    up where it lands — whatever the player does. A long gap (a skip · a sleep) or the partner gone ends it.
    → rows for the Narrator: {who, to, where, left, band, over}."""
    from . import intim as IN
    c = table().get("cumfx") or {}
    turn = int(getattr(tc, "turn", 0) or 0)
    now = int(getattr(tc, "now_after", 0) or 0)
    here = set(["pc"] + list(getattr(tc, "present_after", None) or []))
    rows = []
    for a in ["pc"] + [x for x in save.npcs() if x != "pc"]:
        if (save.actors.get(a) or {}).get("sex") != "male":
            continue
        bd = IN.body(save.db, a)
        run = bd.get("cum_run") or {}
        if not run or int(run.get("t") or turn) >= turn:
            continue
        to = run.get("to")
        if int(run.get("left") or 0) <= 0 or a not in here or (to and to not in here) or now - int(run.get("at") or now) > 40:
            bd.pop("cum_run", None)
            if write:
                IN.save_body(save.db, a, bd)
            continue
        n = int(run.get("n") or 0)
        xs = c.get("run_x") or [0.5]
        add = round(float(run.get("ml") or 0) * float(xs[min(n, len(xs) - 1)]), 1)
        where = run.get("where") or "outside"
        if where not in ("outside", "condom") and cum_outside(getattr(tc, "player_input", "") or ""):
            where = "outside"                                 # the player pulled out: the rest lands outside
        over = False
        if write and to and where not in ("outside", "condom"):
            tb = IN.body(save.db, to)
            have = sum(float(x.get("ml") or 0) for x in cum_active(tb, now) if x.get("where") == where)
            _cum_add(save, to, {"ml": add, "by": a, "where": where, "band": run.get("band") or "", "at": now, "t": turn, "run": True}, now)
            cap = float((c.get("cap_ml") or {}).get(where, 0) or 0)
            over = bool(cap) and have + add > cap
        left = int(run["left"]) - 1
        vk = visual_kind(where)
        rows.append({"who": a, "to": to, "where": where, "left": left, "band": run.get("band") or "", "over": over,
                     "step": n + 1, "spots": run.get("spots") or [],
                     "visual": visual(run.get("band") or "", vk, n + 1)})   # FB9 F3 · one step up for every turn it runs
        if left <= 0:
            bd.pop("cum_run", None)
        else:
            bd["cum_run"] = dict(run, left=left, n=n + 1, where=where, at=now)
        if write:
            IN.save_body(save.db, a, bd)
    return rows


def _cum_add(save, target: str, entry: dict, now_min) -> None:
    from . import intim as IN
    bd = IN.body(save.db, target)
    bd["cum"] = cum_active(bd, now_min) + [entry]
    bd["cum_band"] = entry.get("band") or ""
    bd["cum_where"] = entry.get("where") or ""
    bd["cum_ml"] = entry.get("ml") or 0
    bd["cum_t"] = entry.get("t")
    IN.save_body(save.db, target, bd)
    if not entry.get("run"):                              # VOICEPLAY V3 · one more load inside this person in this scene
        try:
            from . import mess as MESS
            MESS.note_load(save, target, entry, now_min)
        except Exception:
            pass


# ── the condom ──────────────────────────────────────────────────────────────────────────────────────────────────────
def condom_state(text: str, ev: dict, save, now_min, turn: int = None) -> tuple:
    """(owner, state) after this turn's label: on · off · used · '' — the wearer is the one with the penis.
    FB9 F1: the on/off SIGNAL is the Auditor's `condom` field on the sex label (on | off, inferred from the story + the
    line) — no word of the player's line (`text` is kept for old callers and never read) or of the prose is caught here.
    No field = keep the body's state. CONDOMSTATE: a spent (`used`) condom is never worn into the next penetration — the
    machine takes it off and the narrate pass is told to show the change; every state is stamped with the turn so the
    scene-end sweep and the read-side guard can tell a fresh one from an old one."""
    from . import intim as IN
    c = table()["condom"]
    rl = ev.get("_roles") or {}
    mouth = kind_of(ev.get("act")) == "mouth"
    owner = None
    for x in (ev.get("who"), ev.get("with")):
        if not x:
            continue
        if (save.actors.get(x) or {}).get("sex") != "male":
            continue
        r = rl.get(x) or {}
        side = "got" if mouth else "used"                       # oral: the penis belongs to the one it is done to
        if "genitals" in (r.get(side) or []):
            owner = x
            break
    if not owner:
        return None, ""
    sig = str(ev.get("condom") or "").strip().lower()
    bd = IN.body(save.db, owner)
    st = dict(bd.get("condom") or {})
    pen = kind_of(ev.get("act")) in ("vagina", "anus")   # a new penetration is the line the spent condom cannot cross
    if sig == "broke" and (st.get("on") or st.get("used")):
        st = {"on": False, "used": True, "by": owner, "at": now_min, "turn": turn, "broken": True}   # FB9 F1 · the Auditor read it tear
        state = "broke"
    elif sig == "off":
        st = {"on": False, "used": False, "by": owner, "at": now_min, "turn": turn}   # taken off: no longer worn
        state = "off"
    elif st.get("used") and pen:
        # CONDOMSTATE Q2 · a used condom is not worn into the next penetration: the machine takes it off and the
        # narrate pass is told to show the change (out["condom_off"] in attach), never silently reuse it.
        st = {"on": False, "used": False, "by": owner, "at": now_min, "turn": turn, "why": "used"}
        state = "off"
    elif sig == "on" and not st.get("used"):
        st = {"on": True, "used": False, "by": owner, "at": now_min, "turn": turn}
        state = "on"
    elif st.get("on") and now_min is not None and int(now_min) - int(st.get("at") or 0) > int(c["sweep_h"]) * 60:
        st = {"on": False, "used": False, "by": owner, "at": now_min, "turn": turn}   # the scene is long over
        state = "off"
    else:
        state = "used" if st.get("used") and not st.get("on") else ("on" if st.get("on") else "off")
    if st:
        bd["condom"] = st
        IN.save_body(save.db, owner, bd)
    return owner, state


def condom_turn(save, tc, text: str = None) -> None:
    """ANATOMY Q36 · FB9 F1 · the condom bookkeeping that needs no word-catching: a label/out that already says a condom
    is in use (`at: in_condom` / the `condom` row) is recorded on the body, and a condom left from an old scene is swept
    after the table's hours. The on/off signal itself is the Auditor's `condom` field (condom_state); `text` is kept for
    old callers and never read."""
    from . import intim as IN
    from .scene import PC
    c = table()["condom"]
    now = int(getattr(tc, "now_after", 0) or 0)
    turn = int(getattr(tc, "turn", 0) or 0)
    here = [a for a in dict.fromkeys([PC] + list(getattr(tc, "present_after", None) or []))]
    # VOICEFIX · the label/out already says a condom is in use (`at: in_condom` / the `condom` row) — record it even
    # when the Auditor never sent the field (วัฒน์ T50: the Auditor wrote in_condom, the body state was empty)
    for o in getattr(tc, "intim_out", None) or []:
        if not isinstance(o, dict):
            continue
        rows = dict(o.get("condom") or {})
        at = str(o.get("at") or "")
        if at in ("in_condom", "condom") and not rows:
            who = o.get("who")
            if not ((save.actors.get(who) or {}).get("sex") == "male"):
                pair = [x for x in (o.get("pair") or []) if (save.actors.get(x) or {}).get("sex") == "male"]
                who = pair[0] if pair else None
            if who:
                rows[who] = "used" if at == "in_condom" else "on"
        for who, cstate in rows.items():
            if (save.actors.get(who) or {}).get("sex") != "male" or not cstate:
                continue
            bd = IN.body(save.db, who)
            bd["condom"] = {"on": cstate in ("on", "used"), "used": cstate == "used",
                            "broken": cstate == "broke", "by": who, "at": now, "turn": turn}
            IN.save_body(save.db, who, bd)
    for a in here:                                          # a condom from an old scene does not stay on forever
        bd = IN.body(save.db, a)
        st = bd.get("condom")
        if isinstance(st, dict) and st.get("on") and now and now - int(st.get("at") or 0) > int(c["sweep_h"]) * 60:
            st = dict(st, on=False, used=False, at=now)
            bd["condom"] = st
            IN.save_body(save.db, a, bd)


def condom_sweep(save, tc, intimate: bool) -> list:
    """CONDOMSTATE 11-13 (Q3 · ชั้น 2 ของเจ้านาย) · outside an intimate scene a condom is not worn: the end-of-turn
    sweep closes it, clears the joined record's condom field, and returns whose state it changed. A condom put on THIS
    turn is kept for the act it was put on for; a body that left the scene is swept regardless."""
    from . import intim as IN, joined as JD
    from .scene import PC
    c = table()["condom"]
    if not c.get("scene_off", True):
        return []
    now = int(getattr(tc, "now_after", 0) or 0)
    turn = int(getattr(tc, "turn", 0) or 0)
    here = set([PC] + list(getattr(tc, "present_after", None) or []))
    ids = [PC] + [a for a in save.npcs() if a != PC]
    out = []
    for a in ids:
        if (save.actors.get(a) or {}).get("sex") != "male":
            continue
        bd = IN.body(save.db, a)
        st = dict(bd.get("condom") or {})
        if not (st.get("on") or st.get("used") or st.get("broken")):
            continue
        fresh = (st.get("turn") is not None and int(st.get("turn") or -1) == turn) or (now and st.get("at") == now)
        if a in here and (intimate or fresh):
            continue
        st.update({"on": False, "used": False, "broken": False, "at": now, "turn": turn, "why": "scene_end"})
        bd["condom"] = st
        IN.save_body(save.db, a, bd)
        JD.clear_condom(save, a)
        out.append(a)
    return out


def condom_view(save, a: str, intimate: bool) -> dict:
    """The condom as the page should see it. CONDOMSTATE Q5 · a state left from an older scene is treated as taken off
    even before the sweep writes it: only while the scene is intimate, or the body is still joined, is it real."""
    from . import intim as IN
    st = dict((IN.body(save.db, a).get("condom") or {}))
    if not st:
        return {}
    if (st.get("on") or st.get("used") or st.get("broken")) and not intimate:
        if not (IN.body(save.db, a).get("joined") or {}).get("with"):
            return {}
    return st


def deposit(save, ev: dict, out: dict, whos: list, player_text: str, turn: int, now_min, write: bool, owner, cstate, rl: dict, kind) -> None:
    """The semen deposit: each male in `whos` who finished while his size was in someone (inside · the condom · outside by the
    player's words) → out['cum'][target]. Split out of attach (PEAKCATCH 12-07) so a climax booked after the prose goes the
    same way: attach passes the turn's peaked, intim.catch_peak's caller passes the caught one."""
    from . import intim as IN
    out.setdefault("cum", {})
    now_min = int(now_min or 0)
    for who in whos:
        if (save.actors.get(who) or {}).get("sex") != "male":
            continue
        r = rl.get(who) or {}
        if "genitals" not in (r.get("used") or []) and "genitals" not in (r.get("got") or []):
            continue
        target = r.get("with")
        tf = out.get("fit", {}).get(target) or {}
        d = tf.get("depth")
        if not target or not d or float(d.get("tip_in") or 0) <= 0:
            continue
        if owner == who and cstate in ("on", "used"):        # a broken one is NOT protection: the seed goes in
            bd = IN.body(save.db, who)
            st = dict(bd.get("condom") or {})
            if st.get("on") or st.get("used"):
                st.update({"on": False, "used": True, "by": who, "at": now_min})
                bd["condom"] = st
                if write:
                    IN.save_body(save.db, who, bd)
                out["cum"][target] = {"band": "", "where": "condom", "ml": 0, "by": who}
                continue
        ml = cum_ml_card(tf.get("size"), now_min, (out.get("_prev_peak") or {}).get(who) or (out.get("_pent_from") or {}).get(who),
                         (out.get("chain") or {}).get(who) or 1, cum_card(save, who))          # CUMFX · the card's amount (FB9 F3 floor)
        ml = cum_player(player_text, ml)
        band = cum_band(ml)
        if cum_outside(player_text):                         # the player's words win: it did not land inside
            out["cum"][target] = {"band": band, "where": "outside", "ml": round(ml, 1), "by": who}
            continue
        where = cum_where(d.get("kind") or kind, d, IN.height_of(save, target))
        if write:
            _cum_add(save, target, {"ml": round(ml, 1), "by": who, "where": where, "band": band, "at": now_min, "t": int(turn)}, now_min)
        out["cum"][target] = {"band": band, "where": where, "ml": round(ml, 1), "by": who}
        # the liquid's own bulge can be the one the prose sees
        bd = IN.body(save.db, target)
        b, lvl, th = cum_bulge(bd, now_min, IN.height_of(save, target))
        order = {"": 0, "belly_low": 1, "belly": 2, "belly_high": 3, "neck_low": 1, "neck_mid": 2, "neck_notch": 3, "neck_chest": 4}
        if order.get(lvl, 0) > order.get(d.get("bulge_level") or "", 0):
            d["bulge"], d["bulge_level"], d["bulge_th"] = b, lvl, th


def attach(save, ev: dict, out: dict, player_text: str, turn: int, now_min=None, write: bool = True,
           place: str = None) -> dict:
    """After intim.apply_sex · each body in out['fit'] (it took the other's size this turn) gets its depth · the scene's
    state kept on the pair so the next turn goes on from it · then the semen deposit and the condom.
    `write=False` (PLANSHORT · condsim): compute exactly what a turn would, write nothing — the condition simulator
    must be able to say what `now.depth`/`now.bulge`/`now.cum` would be without touching the save.
    DEPTHFIX: the scene state (high-water mark · opened gates · force turns · where) lives on the pair's `depth`; an NPC
    may push a gate open by their own personality (`push.decide`); a failed try adds pain, a first-ever pass adds experience."""
    from . import intim as IN
    from . import poses as PO
    from . import push as PUSH
    act = out.get("act") or IN.act_id(ev.get("act")) or ev.get("act")
    kind = kind_of(act)
    rl = out.get("roles") or IN.roles(save, dict(ev, act=act))
    ev = dict(ev, _roles=rl)
    _cand = [x for x in (ev.get("who"), ev.get("with"))
             if x and (save.actors.get(x) or {}).get("sex") == "male"]
    _before = {x: dict((IN.body(save.db, x).get("condom") or {})) for x in _cand}
    owner, cstate = condom_state(player_text, ev, save, now_min, turn=turn)
    if owner and cstate == "off" and (_before.get(owner) or {}).get("used"):
        out["condom_off"] = owner          # CONDOMSTATE Q2 · a spent condom taken off before this penetration
    out["condom"] = {owner: cstate} if owner and cstate else {}
    fr = friction(save, ev, out, act, rl)
    if fr:
        out["friction"] = fr
    gp = grip(save, ev, out, act, rl)                      # FB7 · a hand on a big size
    if gp:
        out["grip"] = gp
    if not kind:
        return {}
    row = PO.spec(ev.get("pose"), save.db) if ev.get("pose") else {}
    want, by = push(player_text, row)
    force = force_given(player_text, row, ev.get("mods") or ())
    rank_t = IN.table()["size"]["rank"]
    nm = None if now_min is None else int(now_min)
    pain_add = int(((PUSH.table().get("pain") or {}).get("add", 20)))
    pain_decay = int(((PUSH.table().get("pain") or {}).get("decay", 5)))
    got = {}
    for me, f in (out.get("fit") or {}).items():
        of = f.get("of")
        if not of or f.get("size") not in rank_t:
            continue
        # ANATOMY · a male body on the receiving end of `sex` is entered anally — never down a vagina it has not got
        k2 = "anus" if kind == "vagina" and (save.actors.get(me) or {}).get("sex") != "female" else kind
        L = length_in(IN.body(save.db, of), f["size"])
        if not L:
            continue
        bd_me = IN.body(save.db, me)
        expv = int(bd_me.get("exp") or 0)
        last = _scene_state(save, me, of, k2, turn, nm, place)
        opened = dict((last or {}).get("opened") or {})
        life = _life(save, me, k2)
        rk = int(rank_t[f["size"]])
        small = bool(IN.height_of(save, me)) and int(IN.height_of(save, me)) < int(IN.table()["frame"]["small_cm"])
        ss = size_state(bd_me, k2, rk, L, last is not None, nm, small)      # FB7 · experience with THIS size
        if ss["strain"] is not None:
            st_ = max(-1, min(2, int(ss["strain"]) + int(PO.strain_shift(ev, save.db) or 0)))
            f["strain"], f["word"] = st_, IN.table()["size"]["fit"][str(st_)]
            f["first"] = bool(ss["first"])
        gexp = int(ss["exp"])                              # what the gates see: never more than this size has taught
        if last is None and ss["strain"] is not None:
            size_note(bd_me, k2, rk, nm)
        if gexp >= 90:                                     # DEPTHFIX · a body that has been through it before
            for g in (life.get("gates") or {}):
                opened.setdefault(g, 0)
        hw = float((last or {}).get("hw_in") or 0)
        prev = _old_stage(k2, (last or {}).get("s")) if last and not (last or {}).get("zone") else (last or {}).get("s")
        fprev = int((last or {}).get("force_n") or 0)
        fn = fprev + 1 if force else 0
        pain = max(0, int(bd_me.get("pain") or 0) - pain_decay)
        pace = ss["strain"] is not None and int(f["strain"]) >= 1          # DEPTH2 12-07 · bigger than it knows: stage by stage
        bld = build_of(save, me)                           # FB9 F3 · the receiver's build: slim · average · plump
        d = reach(k2, L, IN.height_of(save, me), int(rank_t[f["size"]]), gexp, want, by, prev=prev,
                  mods=ev.get("mods") or (), pose_row=row, force=force, force_n=fn, opened=opened, hw_in=hw,
                  ar=int(bd_me.get("ar") or 0), pain=pain, pace=pace, build=bld)
        tried = False
        if d["stopped"] and d["stop_gate"] in ("force", "brutal") and not force and of != IN.PC:
            bd_of = IN.body(save.db, of)
            yes, why = PUSH.decide(save, of, me, d["stop_gate"], ar=int(bd_of.get("ar") or 0),
                                   cl=None, pain=pain, text=player_text, turn=turn,
                                   last_try=(last or {}).get("push_turn"))
            tried = True
            if yes:                                        # the giver pushes: recompute with the force he supplies
                fn = fprev + 1
                d = reach(k2, L, IN.height_of(save, me), int(rank_t[f["size"]]), gexp, want, by, prev=prev,
                          mods=ev.get("mods") or (), pose_row=row, force=True, force_n=fn, opened=opened, hw_in=hw,
                          ar=int(bd_me.get("ar") or 0), pain=pain, pace=pace, build=bld)
                d["pushed"] = True
            else:
                d["push_failed"] = why
        d["entry"] = last is None or not float((last or {}).get("hw_in") or 0)   # FB7 · the first going-in of the scene
        d["rank"] = rk
        if d["stopped"]:
            pain = min(100, pain + (pain_add if tried else max(1, pain_add // 2)))
        newly = [g for g in d.get("opened_new") or [] if g not in opened]
        d["opened_this_turn"] = list(newly)
        d["strain"] = f["strain"] if ss["strain"] is not None else None   # DEPTH2 · line() words the struggle from it
        d["gate_key"] = next((z["key"] for z in reversed(zones(k2, IN.height_of(save, me))) if z["key"] in newly), "")
        for g in newly:
            opened[g] = int(turn)
        gates = dict(life.get("gates") or {})
        gain = 0
        for g in newly:
            gates[g] = int(gates.get(g, 0)) + 1
            if gates[g] == 1:                              # DEPTHFIX · the first time this pair ever passes it
                gain += 3
        old_max = float(life.get("max_in") or 0)
        if float(d["tip_in"]) >= old_max - 1e-9:
            life["hw_zone"] = d["key"]
        life["max_in"] = max(old_max, d["tip_in"])
        life["gates"] = gates
        if d["stage"] >= 3 and int(bd_me.get("depth_exp_t") or -1) != int(turn):
            gain += 1                                      # deep enough to teach the body something, once a turn
            bd_me["depth_exp_t"] = int(turn)
        if gain:
            bd_me["exp"] = min(100, expv + gain)
        bd_me["pain"] = pain
        bd_me["depth_life"] = dict(bd_me.get("depth_life") or {})
        bd_me["depth_life"][k2] = life
        mine, theirs = IN.pair(save.db, me, of), IN.pair(save.db, of, me)
        keep = {"kind": k2, "s": d["stage"], "zone": d["key"], "in": d["tip_in"], "t": int(turn),
                "at_min": nm, "place": place or "", "opened": opened, "hw_in": d["hw_in"], "force_n": fn,
                "push_turn": int(turn) if (tried and not d.get("pushed")) else int((last or {}).get("push_turn") or 0)}
        if write:
            IN.save_body(save.db, me, bd_me)
            for a, b, p in ((me, of, mine), (of, me, theirs)):
                p["depth"] = keep
                IN.save_pair(save.db, a, b, p)
        f["depth"] = d
        got[me] = d
    deposit(save, ev, out, list(out.get("peaked") or []), player_text, turn, now_min, write, owner, cstate, rl, kind)
    return got


_CUP = re.compile(r"คัพ\s*([A-K])\b|cup\s*([A-K])\b", re.I)


def _cup(bd: dict) -> str:
    m = _CUP.search(str((bd or {}).get("form") or ""))
    return (m.group(1) or m.group(2)).upper() if m else "C"


def friction(save, ev: dict, out: dict, act, rl: dict) -> dict:
    """DEPTHFIX · the acts that rub rather than enter. paizuri has a reach: how much of the length comes out above the
    cleavage (the cup's own channel) decides whether the tip is buried, at the top of the breasts, the sternum, the
    collarbone, the chin or the mouth. The other friction acts get a pressure word only — no chin/mouth levels."""
    from . import intim as IN
    aid = IN.act_id(act)
    if not aid:
        return {}
    t = table().get("friction") or {}
    if aid == "paizuri":
        giver = next((x for x, r in (rl or {}).items() if "chest" in (r.get("used") or [])), None)
        getter = next((x for x, r in (rl or {}).items() if "genitals" in (r.get("got") or [])), None)
        if not giver or not getter or giver == getter:
            return {}
        size = IN.size_of(IN.body(save.db, getter), (save.actors.get(getter) or {}).get("sex"))
        L = length_in(IN.body(save.db, getter), size)
        if not L:
            return {}
        f = t.get("paizuri") or {}
        cup = _cup(IN.body(save.db, giver))
        channel = float((f.get("cup_in") or {}).get(cup, 2.0))
        exposed = max(0.0, L - channel)
        level = ""
        for lo, w in f.get("levels") or []:
            if exposed >= float(lo):
                level = w
        return {"act": aid, "cup": cup, "length": L, "exposed_in": round(exposed, 2), "level": level,
                "th": (f.get("th") or {}).get(level, "")}
    if aid in ("thigh", "foot", "buttjob", "hairjob", "armpit", "hand", "grind"):
        getter = next((x for x, r in (rl or {}).items() if "genitals" in (r.get("got") or [])), None)
        if not getter:
            return {}
        size = IN.size_of(IN.body(save.db, getter), (save.actors.get(getter) or {}).get("sex"))
        L = length_in(IN.body(save.db, getter), size) or 0
        word = "แน่นหนัก" if L >= 7 else ("แน่น" if L >= 5.25 else "เบา")
        return {"act": aid, "length": L, "pressure": word}
    return {}


def gate_badge(d: dict) -> str:
    """DEPTH2 12-07 · the badge words for a gate the story just opened: 'ผ่าน<name>แล้ว' (the deepest one this turn), else the old text."""
    nm = ((table()["kinds"].get(d.get("kind")) or {}).get("gate_th") or {}).get(d.get("gate_key") or "")
    return table()["gate_badge_th"].replace("{gate}", nm) if nm else "ฝ่าได้แล้ว"


def line(name: str, d: dict) -> str:
    """One body's depth for the size directive, in the words of depth.json — no numbers."""
    parts = [d["th"], d.get("bulge_th"), d.get("left_th"), d.get("react_th")]
    s = f"{name} — how deep this turn: " + " · ".join(p for p in parts if p)
    if d.get("full"):
        s += " · the whole length is inside"
    elif float(d.get("length") or 0):
        s += " · the rest of it stays outside"
        kd = table()["kinds"].get(d.get("kind")) or {}      # DEPTH2 12-07 · no contact yet · still being worked in
        if kd.get("no_contact_th"):
            s += " · " + kd["no_contact_th"].replace("{left}", str(d.get("left_th") or "").strip())
        sw = (kd.get("struggle_th") or {}).get(str(int(d["strain"]))) if d.get("strain") is not None and int(d["strain"]) >= 1 else ""
        if sw:
            s += " · " + sw
    if d.get("through_open"):
        s += " · the way past the barrier is already open this scene"
    if d.get("hw_in") and float(d["hw_in"]) > float(d.get("tip_in") or 0) + 0.5:
        s += " · this scene has been deeper before — re-entry is not a first time"
    if d.get("pushed"):
        s += " · he is pushing it open this turn"
    if d.get("push_failed"):
        s += " · he pushed and could not open it: it stays where it is"
    if d.get("stopped"):
        s += " · the force needed to go further was not given this turn"
    return s
