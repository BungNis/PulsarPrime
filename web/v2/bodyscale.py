"""SIZEFRAME (11-12) · the bodies' size difference in this turn's arrangement.

เจ้านาย: "เอไอมีการบรรยายเรื่องของขนาดตัวที่แตกต่างออกมาน้อยมากหรือแทบไม่มีเลย … อยากให้มันบรรยายเรื่องนี้โดยอัตโนมัติใน
ฉากใกล้ชิด … ชาย 160 หญิง 180 หัวของผู้ชายจะอยู่ตรงไหนของผู้หญิง" · "ให้เอไอเห็นข้อมูลด้วย … ถ้าต่างจากนั้นนิดหน่อยให้มัน
อนุมานเพิ่มเอาเอง".

What it is: heights (Actors/<id>/looks.json) × posture ratios → the height of nine landmarks (top · eyes · chin · mouth ·
shoulder · chest · navel · groin · hand) in cm above the support, plus widths (shoulder · hip · arm span · chest depth) and,
lying, body lengths. A pose (labels[].pose, registry id) supplies the arrangement (28 codes, data/npc/pose_align.json) and
its support (`on` → props.json's real height: bed 55 · sofa 45 · table 75 …). The pair function returns the facts the
Narrator is told (numbers live there only), the prose lines for [INTIMATE], and who must adjust what.

NOT here: no save writes, no meters, no prose. The number never reaches the page — build.BODY_SCALE_DIRECTIVE says so.
"""
import json
import re
from pathlib import Path

from .scene import PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "bodyscale.json"
ALIGN = Path(__file__).resolve().parent / "data" / "npc" / "pose_align.json"
_T = {}


def table() -> dict:
    if "t" not in _T:
        _T["t"] = json.loads(DATA.read_text(encoding="utf-8"))
    return _T["t"]


def align_map() -> dict:
    if "a" not in _T:
        try:
            _T["a"] = (json.loads(ALIGN.read_text(encoding="utf-8")) or {}).get("map") or {}
        except Exception:
            _T["a"] = {}
    return _T["a"]


def height(save, aid):
    from . import intim as IN
    return IN.height_of(save, aid)


def sex(save, aid) -> str:
    return "M" if (save.actors.get(aid) or {}).get("sex") == "male" else "F"


def weight(save, aid):
    try:
        from . import heft as HF
        return HF.weight_kg(save, aid)
    except Exception:
        return None


# ── supports ───────────────────────────────────────────────────────────────────────────────────────
def support_cm(save, place=None, on=None, pose_row=None, posture=None) -> dict:
    """The surface under the bodies in cm. `on` = pose_out's resolved support ({id, level, ...}) · else the room's own
    furniture for a lying/sitting posture · else the pose's `on` class (floor 0 · low 20 · seat 45 …)."""
    t = table()
    if isinstance(on, dict) and on.get("id"):
        h = _prop_h(save, place, on["id"])
        if h is not None:
            return {"cm": int(h), "id": on.get("id"), "th": on.get("th") or on.get("id")}
        if on.get("level") in t["support_class"]:
            return {"cm": int(t["support_class"][on["level"]]), "id": on.get("id"), "th": on.get("th") or on.get("id")}
    if isinstance(on, str) and on:
        h = _prop_h(save, place, on)
        if h is not None:
            return {"cm": int(h), "id": on, "th": on}
        for k, v in t["support_class"].items():
            if k in on:
                return {"cm": int(v), "id": k, "th": k}
    if place:
        try:
            from . import poses as PO
            props = PO.room_props(save, place)
        except Exception:
            props = {}
        cand = [(int((r or {}).get("h") or 0), k) for k, r in props.items()
                if (r or {}).get("shape") != "vertical" and 20 <= int((r or {}).get("h") or 0) <= 85]
        if cand and (posture or "") in ("lying", "sitting"):
            h, k = max(cand)
            return {"cm": h, "id": k, "th": k}
    if posture == "lying":
        return {"cm": 55, "id": "bed", "th": "เตียง"}
    if posture == "sitting":
        return {"cm": 45, "id": "seat", "th": "ที่นั่ง"}
    return {"cm": 0, "id": "floor", "th": "พื้น"}


def _prop_h(save, place, pid):
    try:
        from . import poses as PO
        room = PO.room_props(save, place) if place else {}
        row = (room or {}).get(pid) or (PO.all_props(save.db) or {}).get(pid) or {}
        h = row.get("h")
        return int(h) if isinstance(h, (int, float)) and not isinstance(h, bool) else None
    except Exception:
        return None


# ── bodies ────────────────────────────────────────────────────────────────────────────────────────
def landmarks(save, aid, posture="standing", support=0) -> dict:
    """Nine landmarks in cm above the floor (lying: above the support). Unknown posture reads as standing."""
    t = table()
    h = height(save, aid)
    if not h:
        return {}
    p = posture if posture in t["ratios"] else "standing"
    r = t["ratios"][p][sex(save, aid)]
    out = {k: round(support + float(v) * h, 1) for k, v in r.items() if k not in ("hand",)}
    out["hand"] = round(support + float(r.get("hand", 0.55)) * h, 1)
    out["lap"] = round(support + 0.16 * h, 1)
    out["_support"], out["_height"], out["_posture"] = support, h, p
    return out


def widths(save, aid) -> dict:
    """Shoulder/hip/arm span/chest depth in cm. Bone from height × sex; depth moves with the body's weight (HEFT)."""
    t = table()
    h = height(save, aid)
    if not h:
        return {}
    w = dict(t["width"][sex(save, aid)])
    out = {k: round(float(v) * h, 1) for k, v in w.items()}
    kg = weight(save, aid)
    if kg:
        exp = 22.0 * (h / 100.0) ** 2
        f = max(0.85, min(1.3, 1 + (kg - exp) / max(1.0, exp) * 0.18))
        out["chest_depth"] = round(out["chest_depth"] * f, 1)
        out["_weight"] = kg
    return out


def lengths(save, aid) -> dict:
    t, h = table(), height(save, aid)
    return {k: round(float(v) * h, 1) for k, v in t["lengths"].items()} if h else {}


# ── arrangement ──────────────────────────────────────────────────────────────────────────────────
_FALLBACK_BY_PAIR = {
    ("standing", "standing"): "stand_face",
    ("standing", "held"): "stand_carry",
    ("held", "standing"): "stand_carry",
    ("kneeling", "standing"): "kneel_front_stand",
    ("standing", "kneeling"): "kneel_front_stand",
    ("sitting", "kneeling"): "sit_receive_kneel",
    ("kneeling", "sitting"): "sit_receive_kneel",
    ("kneeling", "kneeling"): "kneel_behind_lie",
    ("kneeling", "lying"): "kneel_over_lie",
    ("lying", "kneeling"): "kneel_over_lie",
    ("lying", "lying"): "lie_front_above",
    ("sitting", "sitting"): "sit_face_face",
    ("sitting", "lying"): "sit_on_lie",
    ("lying", "sitting"): "sit_straddle_lap",
    ("sitting", "standing"): "sit_edge_dangle",
    ("standing", "sitting"): "sit_edge_dangle",
}


def code_of(pose=None, postures=None, pose_row=None) -> str:
    if pose_row and pose_row.get("cat") == "group":
        return "group_primary"
    m = align_map().get(pose) if pose else None
    if m:
        return m
    f = (pose_row or {}).get("frame") or {}
    pa, pb = postures or (f.get("give"), f.get("get"))
    return _FALLBACK_BY_PAIR.get((pa, pb)) or "stand_face"


def _cm(land: dict, part: str) -> float:
    t = table()
    p = t["part_alias"].get(str(part or ""), str(part or ""))
    if p in land:
        return land[p]
    return land.get("chest", 0.0)


def _posture_class(postures: dict) -> str:
    vals = {v for v in (postures or {}).values() if v}
    if "held" in vals:
        return "held"
    if vals == {"standing"}:
        return "standing"
    if "kneeling" in vals and "standing" in vals:
        return "kneeling"
    if "lying" in vals:
        return "lying"
    if "sitting" in vals:
        return "sitting"
    return ""


def _nearest(land: dict, cm: float) -> tuple:
    """(part, its cm) on this body nearest the given height."""
    parts = ("top", "eyes", "chin", "shoulder", "chest", "navel", "groin")
    return min(((p, _cm(land, p)) for p in parts), key=lambda x: abs(x[1] - cm))


def _roles_pair(roles, a, b) -> tuple:
    """(giver, getter) from either shape: poses.apply's {give: id, get: id} or intim.apply_sex's {id: {give, get}}."""
    if not isinstance(roles, dict):
        return None, None
    g, t = roles.get("give"), roles.get("get")
    if isinstance(g, str) and isinstance(t, str):
        return g, t
    giver = next((x for x, r in roles.items() if isinstance(r, dict) and r.get("give") and not r.get("get")), None)
    getter = next((x for x, r in roles.items() if isinstance(r, dict) and r.get("get") and not r.get("give")), None)
    return giver, getter


def pair(save, a, b, *, pose=None, postures=None, pose_row=None, act=None, place=None,
         support=None, roles=None, changed=False) -> dict:
    """The size difference between two bodies in this arrangement — {} when a height is missing or the gap < min_gap."""
    t = table()
    ha, hb = height(save, a), height(save, b)
    if not ha or not hb:
        return {}
    gap = abs(int(ha) - int(hb))
    if gap < int(t["min_gap"]):
        return {}
    (tall, ht), (short, hs) = sorted(((a, ha), (b, hb)), key=lambda x: -x[1])
    post = dict(postures or {})
    giver, getter = _roles_pair(roles, a, b)
    if pose_row:
        f = pose_row.get("frame") or {}
        if giver and getter:                              # give/get are the pose's own roles, not necessarily a/b order
            if giver in (a, b) and not post.get(giver):
                post[giver] = f.get("give")
            if getter in (a, b) and not post.get(getter):
                post[getter] = f.get("get")
        else:
            post.setdefault(a, f.get("give"))
            post.setdefault(b, f.get("get"))
    code = code_of(pose, (post.get(a), post.get(b)), pose_row)
    arr = (t["arrangements"].get(code) or {})
    if isinstance(support, dict) and "cm" in support:
        sup = support
    else:
        sup = support_cm(save, place, support, pose_row, post.get(a) or post.get(b))
    sup_cm = int(sup.get("cm") or 0)
    la = landmarks(save, a, post.get(a) or "standing", sup_cm)
    lb = landmarks(save, b, post.get(b) or "standing", sup_cm)
    wa, wb = widths(save, a), widths(save, b)
    nm = save.name
    facts, adjust, lines = [], [], {}
    # raw baseline — every number the model is allowed to infer from
    facts.append(f"ข้อมูลฐาน: {nm(a)} {ha} ซม. ({'ช' if sex(save, a) == 'M' else 'ญ'}) {_th(post.get(a))} · "
                 f"{nm(b)} {hb} ซม. ({'ช' if sex(save, b) == 'M' else 'ญ'}) {_th(post.get(b))} · "
                 f"ต่าง {gap} ซม. · ที่รองรับ {sup.get('th') or sup.get('id') or 'พื้น'} {sup_cm} ซม. · ท่า {arr.get('th') or code}")
    facts.append(f"สัดส่วน: ไหล่ {nm(a)} {wa.get('shoulder')} / {nm(b)} {wb.get('shoulder')} ซม. · "
                 f"สะโพก {wa.get('hip')} / {wb.get('hip')} ซม. · ช่วงแขน {wa.get('arm_span')} / {wb.get('arm_span')} ซม.")
    # contact of the act (use → on), else the arrangement's own rows
    contacts = []
    if act:
        try:
            from . import intim as IN
            sp = IN.act_spec(act)
            for u in sp.get("use") or []:
                for o in sp.get("on") or []:
                    contacts.append((u, o))
        except Exception:
            contacts = []
    if not contacts:
        contacts = [(x, y) for x, y in (arr.get("contact") or [])]
    giver = giver if giver in (a, b) else None
    getter = getter if getter in (a, b) else None
    if not giver or not getter:
        giver, getter = (a, b) if post.get(a) in ("standing", "kneeling") else (b, a)
    for gp, rp in contacts[:2]:
        if not gp or not rp:
            continue
        lg, lr = (la, lb) if giver == a else (lb, la)
        if (post.get(a) or post.get(b)) == "lying" and (post.get(a) == post.get(b)) and arr.get("axis") == "length":
            continue                                     # lying together: the vertical contact is the mattress, not a fact
        d = round(_cm(lg, gp) - _cm(lr, rp), 1)
        hi_ = f"{_th_part(gp)}ของ{nm(giver)}" if d > 0 else f"{_th_part(rp)}ของ{nm(getter)}"       # SIZECARD · say WHOSE is higher
        facts.append(f"จุดสัมผัส: {_th_part(gp)}ของ{nm(giver)} {_cm(lg, gp)} ซม. กับ {_th_part(rp)}ของ{nm(getter)} {_cm(lr, rp)} ซม. "
                     f"— {'ตรงระดับกัน' if abs(d) <= int(t['tol']) else (hi_ + 'สูงกว่า ' + str(abs(d)) + ' ซม.')}")
        if abs(d) <= int(t["tol"]) and code in ("kneel_front_stand", "sit_receive_kneel", "kneel_side_lie"):
            lines[giver] = "คุกเข่าแล้วอยู่ระดับพอดี"
        elif abs(d) > int(t["tol"]):
            hi, lo = (giver, getter) if d > 0 else (getter, giver)
            adjust.append(f"{nm(hi)}ต้อง{_lower_word(post.get(hi) or 'standing')} หรือ{nm(lo)}ต้อง{_raise_word(post.get(lo) or 'standing')}")
            if code in ("kneel_front_stand", "sit_receive_kneel", "kneel_side_lie"):
                lines[hi if hi in (giver, getter) else giver] = (
                    "คุกเข่าแล้วยังสูงเกินระดับ ต้องก้มต่ำหรือนั่งทับส้น" if d > 0
                    else "คุกเข่าแล้วยังต่ำไม่ถึงระดับ ต้องยืดตัวขึ้นบนเข่า")
    # where the taller head sits on the shorter body
    short_land = lb if tall == a else la
    tall_land = la if tall == a else lb
    tp, tc = _nearest(short_land, _cm(tall_land, "chin"))
    if abs(tc - _cm(tall_land, "chin")) <= 18:
        facts.append(f"คางของ{nm(tall)}อยู่ระดับ{_th_part(tp)}ของ{nm(short)}")
        lines[short] = f"คางของ{nm(tall)}อยู่แค่ระดับ{_th_part(tp)}ของ{nm(short)}"
    # SIZECARD 12-22 · where the shorter head and eyes come to on the taller body (any upright pair, any gap)
    if all((post.get(x) or "standing") in ("standing", "sitting", "kneeling") for x in (a, b)):
        for k, th in (("top", "หัว"), ("eyes", "สายตา")):
            facts.append(f"{th}ของ{nm(short)}{level_word(tall_land, _cm(short_land, k), nm(tall))}")
        lines.setdefault(short, f"หัวของ{nm(short)}{level_word(tall_land, _cm(short_land, 'top'), nm(tall))}")
    text, fresh = written(save.db, a, b)
    if text and fresh:
        facts.append(f"ภาพเทียบของคู่นี้ตอนยืน (ผู้เขียนกำหนด ยึดตามนี้): {text}")
    # widths
    for k, th in (("shoulder", "ไหล่"), ("hip", "สะโพก")):
        d = round(wa.get(k, 0) - wb.get(k, 0), 1)
        if abs(d) >= 4:
            wide, narrow = (a, b) if d > 0 else (b, a)
            facts.append(f"ความกว้าง: {th}ของ{nm(wide)}กว้างกว่า{nm(narrow)} {abs(d)} ซม.")
            extra = (f"ไหล่ของ{nm(wide)}กว้างกว่าโอบตัวไว้ได้มิด" if k == "shoulder"
                     else f"สะโพกของ{nm(wide)}กว้างกว่า")
            lines[narrow] = (lines.get(narrow, "") + " · " + extra).strip(" ·")
    # lengths (lying arrangements)
    if any((post.get(x) or "") == "lying" for x in (a, b)):
        laa, lbb = lengths(save, a), lengths(save, b)
        for k, th in (("torso", "ลำตัว"), ("arm", "แขน"), ("leg", "ขา")):
            d = round(laa.get(k, 0) - lbb.get(k, 0), 1)
            if abs(d) >= 3:
                big, small = (a, b) if d > 0 else (b, a)
                facts.append(f"ความยาว: {th}ของ{nm(big)}ยาวกว่า{nm(small)} {abs(d)} ซม.")
    # posture rules
    impossible = False
    if code in ("stand_face", "stand_side"):
        if not _joined(act, pose):                       # SIZECARD · a hug, a kiss, a talk: nobody has to be carried for it
            if gap >= int(t["strong_gap"]):
                adjust[:] = [f"{nm(tall)}ก้มหรือย่อตัวลงหา หรือ{nm(short)}เงยหน้าขึ้น"]
            else:
                sb, tb = _stand_lines(gap)
                lines[short] = (lines.get(short, "") + " · " + sb).strip(" ·")
                lines[tall] = (lines.get(tall, "") + " · " + tb).strip(" ·")
        elif gap >= int(t["strong_gap"]):
            impossible = True
            lines[short] = (lines.get(short, "") + " · ยืนปกติไม่ได้ — ถ้ายืนทำต้องถูกอุ้มทั้งตัว หรือเปลี่ยนท่า").strip(" ·")
            lines[tall] = (lines.get(tall, "") + " · ต้องอุ้มอีกฝ่ายทั้งตัว หรือก้มลงต่ำมาก").strip(" ·")
            try:                                         # 10-13 HEFT · the band says "must be lifted" — can they
                from . import heft as HF
                lw = HF.lift_word(save, tall, short)
                if lw:
                    lines[tall] += f" · ถ้าต้องยก: {lw}"
            except Exception:
                pass
            adjust.append(f"ยืนชนกันตรง ๆ ไม่ได้ — {nm(tall)}ต้องอุ้ม{nm(short)}หรือเปลี่ยนท่า")
        else:
            sb, tb = _stand_lines(gap)
            lines[short] = (lines.get(short, "") + " · " + sb).strip(" ·")
            lines[tall] = (lines.get(tall, "") + " · " + tb).strip(" ·")
    elif code == "stand_behind":
        d = round(_cm(la, "groin") - _cm(lb, "hip"), 1)
        if abs(d) > int(t["tol"]):
            facts.append(f"ยืนซ้อน: เป้าของคนยืนกับสะโพกของคนก้มต่าง {abs(d)} ซม.")
            adjust.append(f"คนยืนต้อง{_lower_word('standing')} หรือคนก้มต้อง{_raise_word('kneeling')}")
    elif code in ("kneel_front_stand", "kneel_behind_stand", "sit_receive_kneel", "kneel_side_lie", "sit_edge_dangle",
                  "lie_edge_hang"):
        pass
    elif code in ("sit_on_lie", "lie_under_ride"):
        sitter = getter if post.get(getter) == "sitting" else (a if post.get(a) == "sitting" else b)
        lying = b if sitter == a else a
        d = round(_cm(la if sitter == a else lb, "groin") - _cm(lb if lying == b else la, "mouth"), 1)
        facts.append(f"คนนั่ง: เป้าสูงกว่าปากคนนอน {abs(d)} ซม." if abs(d) > int(t["tol"]) else "คนนั่ง: เป้าอยู่ระดับปากคนนอนพอดี")
        if abs(d) > int(t["tol"]):
            adjust.append(f"{nm(sitter)}ต้องก้มตัวลง/คุกเข่าคร่อม หรือ{nm(lying)}ต้องเงยหน้า/ยกศีรษะ")
        lines[lying] = "ลิ้นกับปากอยู่ใต้สะโพกของอีกฝ่าย"
    elif code in ("lie_front_above", "lie_back_above", "lie_side_spoon"):
        lines[short] = (lines.get(short, "") + " · " + f"ร่างเล็กกว่าจมอยู่ในอ้อม/ใต้ร่าง{nm(tall)} สัดส่วนต่างให้เห็นในภาพ").strip(" ·")
        lines.setdefault(tall, "ต้องยันแขนรับน้ำหนัก ไม่ให้ทับอีกฝ่ายทั้งตัว" if code != "lie_side_spoon"
                         else "ตัวใหญ่กอดอีกฝ่ายไว้ทั้งตัว จมูกแตะท้ายทอย")
        try:
            from . import heft as HF
            pw = HF.press_word(save, a, b) if code in ("lie_front_above", "lie_back_above") else ""
            if pw:
                lines[short] += " · " + pw
        except Exception:
            pass
    elif code == "stand_carry":
        held = b if post.get(b) == "held" else a
        other = a if held == b else b
        lines[held] = f"ลอยจากพื้น น้ำหนักทั้งตัวอยู่ในแขน{nm(other)} ขาเกี่ยวรอบตัวไว้"
        try:
            from . import heft as HF
            lw = HF.lift_word(save, other, held)
            lines[other] = f"แบก{nm(held)}ไว้ทั้งตัว แขนและหลังรับน้ำหนัก" + (f" — {lw}" if lw else "")
        except Exception:
            lines[other] = f"แบก{nm(held)}ไว้ทั้งตัว แขนและหลังรับน้ำหนัก"
    elif code == "over_lap":
        giver = giver if post.get(giver) == "sitting" else getter
        lines[short] = f"ตัวพาดตัก{nm(giver)} — ลำตัวยาวกว่าตักจนขาห้อยหรือต้องงอ"
    elif code in ("restrained_lying", "tied_stand"):
        lines[short] = "ขนาดตัวเทียบจุดยึดแล้ว — ข้อยังไม่ถึง/ถึงพอดี ขึ้นกับความสูง"
    # no posture known: the old conditional, still honest
    if not any(post.get(x) for x in (a, b)):
        sb, tb = _stand_lines(gap)
        lines = {short: "ถ้ายืนทำ: " + sb, tall: "ถ้ายืนทำ: " + tb}
    # prose lines: never a number
    for x in (a, b):
        lines.setdefault(x, "สัดส่วนต่างกันจนต้องปรับตัวเข้าหากัน")
    strong = gap >= int(t["strong_gap"]) or impossible
    return {
        "pair": [a, b], "gap": gap, "tall": tall, "short": short, "pose": _posture_class(post),
        "code": code, "arrangement": arr.get("th") or code, "postures": post, "support": sup,
        "act": act, "landmarks": {a: la, b: lb}, "widths": {a: wa, b: wb},
        "contacts": contacts, "facts": facts, "adjust": list(dict.fromkeys(adjust)), "lines": lines,
        "note": f"{nm(tall)}สูงกว่า{nm(short)} {gap} ซม.", "strong": strong,
        "impossible": impossible, "changed": bool(changed),
        "raw": {"heights": {a: ha, b: hb}, "support_cm": sup_cm, "support": sup.get("th") or sup.get("id"),
                "landmarks": {a: {k: v for k, v in la.items() if not str(k).startswith("_")},
                              b: {k: v for k, v in lb.items() if not str(k).startswith("_")}}},
    }


_POST_TH = {"standing": "ยืน", "sitting": "นั่ง", "kneeling": "คุกเข่า", "lying": "นอน", "held": "ถูกอุ้ม", None: "ท่าไม่ชัด"}
_PART_TH = {"top": "หัว", "eyes": "ตา", "chin": "คาง", "mouth": "ปาก", "shoulder": "ไหล่", "chest": "อก", "navel": "สะดือ",
            "groin": "เป้า", "genitals": "อวัยวะ", "hip": "สะโพก", "buttocks": "สะโพก", "back": "หลัง", "hand": "มือ",
            "mid_thigh": "ต้นขา", "knee": "เข่า", "lap": "ตัก", "wrists": "ข้อมือ", "face": "หน้า", "bed": "เตียง",
            "wall": "ผนัง", "torso": "ลำตัว"}


def _th(p):
    return _POST_TH.get(p, p or "ท่าไม่ชัด")


def _joined(act, pose) -> bool:
    """Do these bodies have to meet hip to hip? A held pose, or an act whose parts are genitals on both sides — else no."""
    if pose:
        return True
    if not act:
        return False
    from . import intim as IN
    sp, low = IN.act_spec(act), {"genitals", "genital", "buttocks", "anus", "vagina", "penis"}
    return bool(low & set(sp.get("use") or []) and low & set(sp.get("on") or []))


def _stand_lines(gap: int) -> tuple:
    """(short, tall) prose lines for two standing bodies — no numbers."""
    if gap >= 25:
        return ("ยืนปกติไม่ได้ — ถ้ายืนทำต้องถูกอุ้มทั้งตัว หรือเปลี่ยนท่า",
                "ต้องอุ้มอีกฝ่ายทั้งตัว หรือก้มลงต่ำมาก")
    if gap >= 15:
        return ("ต้องเขย่งปลายเท้า", "ต้องย่อเข่าลงมา")
    return ("ต้องเขย่งเล็กน้อย", "ต้องย่อเข่าเล็กน้อย")


def _th_part(p):
    return _PART_TH.get(str(p or ""), str(p or ""))


def _lower_word(posture) -> str:
    return {"standing": "ย่อเข่าหรือก้มตัวลง", "kneeling": "ก้มต่ำหรือนั่งทับส้น", "sitting": "เอนตัวลง",
            "lying": "ยกสะโพกขึ้น", "held": "ปล่อยตัวลง"}.get(posture or "", "ปรับท่า")


def _raise_word(posture) -> str:
    return {"standing": "เขย่งปลายเท้าหรือยกขา", "kneeling": "ยืดตัวขึ้นบนเข่า", "sitting": "ลุกขึ้นหรือยกสะโพก",
            "lying": "เงยหน้าหรือยกศีรษะ", "held": "ยืดตัวขึ้น"}.get(posture or "", "ปรับท่า")


# ── SIZECARD 12-22 · where the SHORTER body comes to on the taller one (เจ้านาย: 160 กับ 205 เทียบไม่สมจริง — the old line
# only asked where the taller chin sits on the shorter body, and past the crown it said "หัว" for 180 and 300 alike) ─────────
_LEVEL_PARTS = ("top", "eyes", "mouth", "chin", "shoulder", "chest", "navel", "groin", "mid_thigh", "knee")


def level_word(land: dict, cm: float, name: str) -> str:
    """Where a height falls on this body: เสมอ… · ต่ำกว่า/สูงกว่า…เล็กน้อย · ระหว่าง…กับ… — no number."""
    rows = [(p, _cm(land, p)) for p in _LEVEL_PARTS]
    part, at = min(rows, key=lambda x: abs(x[1] - cm))
    if abs(at - cm) <= 3:
        return f"เสมอ{_th_part(part)}ของ{name}"
    if abs(at - cm) <= 8:
        return f"{'สูงกว่า' if cm > at else 'ต่ำกว่า'}{_th_part(part)}ของ{name}เล็กน้อย"
    up = [p for p, v in rows if v > cm]
    dn = [p for p, v in rows if v <= cm]
    if not up:
        return f"พ้นหัวของ{name}"
    if not dn:
        return f"ต่ำกว่า{_th_part(up[-1])}ของ{name}"
    return f"อยู่ระหว่าง{_th_part(up[-1])}กับ{_th_part(dn[0])}ของ{name}"


def _grown(save, *who) -> bool:
    """A stated age of 18 or more for everyone — an age that is missing or cannot be read is not one."""
    from . import intim as IN
    from .lifecycle import age_of
    return all((age_of(c) or 0) >= 18 and IN.adult_card(c, None, save.db) for c in (save.actors.get(x) or {} for x in who))


def levels(save, a, b) -> dict:
    """Two people standing: {tall, short, gap, head, eyes, heads, wide: [...]} — words only, but gap. {} without two heights."""
    from . import looks as LK
    ha, hb = height(save, a), height(save, b)
    if not ha or not hb:
        return {}
    (tall, ht), (short, hs) = sorted(((a, ha), (b, hb)), key=lambda x: -x[1])
    nm, lt, ls_ = save.name, landmarks(save, tall), landmarks(save, short)
    at = lambda cm: level_word(lt, cm, nm(tall)) if _grown(save, a, b) else level_word(lt, cm, nm(tall)).replace("เป้า", "สะโพก")
    wide = []
    wa, wb = widths(save, a), widths(save, b)
    for k in ("shoulder", "hip"):
        big, small = (a, b) if wa[k] >= wb[k] else (b, a)
        r = max(wa[k], wb[k]) / max(1.0, min(wa[k], wb[k]))
        if r >= 1.08:
            wide.append(f"{_th_part(k)}ของ{nm(big)}กว้างกว่า{'ชัด' if r >= 1.25 else 'เล็กน้อย'}")
    return {"tall": tall, "short": short, "gap": int(ht) - int(hs),
            "head": f"หัวของ{nm(short)}{at(ls_['top'])}",
            "eyes": f"สายตาของ{nm(short)}{at(ls_['eyes'])}",
            "heads": LK.heads_word(int(ht) - int(hs), LK.race_table("human")["head_cm"]), "wide": wide}


def rel_file(db, a, b):
    """(owner, other) of the relationship file that keeps this pair's written comparison — None when they have none yet.
    PC → anyone is never kept, so a pair with the PC lives on the other person."""
    for x, y in sorted(((a, b), (b, a))):
        if x != PC and (Path(db) / "Actors" / x / "rel" / f"{y}.json").is_file():
            return x, y
    return None


def heights_of(db, a, b) -> dict:
    from . import looks as LK
    out = {}
    for x in (a, b):
        h = (LK.load(db, x) or {}).get("height_cm")
        if isinstance(h, (int, float)) and not isinstance(h, bool) and h > 0:
            out[x] = int(h)
    return out


def written(db, a, b):
    """The Wingman's words for this pair → (text, fresh) · fresh = both heights are still the ones it was written for."""
    from .scene import read
    for x, y in sorted(((a, b), (b, a))):
        if x == PC:
            continue
        s = (read(Path(db) / "Actors" / x / "rel" / f"{y}.json") or {}).get("size")
        if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"].strip():
            return s["text"].strip(), s.get("h") == heights_of(db, a, b)
    return None, False


def measured(save, a, b) -> str:
    """What the Wingman infers from (npc/size without text): numbers + levels + build, both people standing."""
    from . import looks as LK
    lv = levels(save, a, b)
    if not lv:
        return ""
    rows = []
    for x in (a, b):
        lk, w = LK.load(save.db, x) or {}, widths(save, x)
        rows.append(f"{save.name(x)} [{x}]: {height(save, x)} cm · {'male' if sex(save, x) == 'M' else 'female'} · race "
                    f"{(save.actors.get(x) or {}).get('race') or 'human'} · build {lk.get('build') or '-'} · muscle "
                    f"{lk.get('muscle') or '-'} · ~{w.get('_weight') or '?'} kg · shoulders {w['shoulder']} cm · hips {w['hip']} cm")
    lt, ls_ = landmarks(save, lv["tall"]), landmarks(save, lv["short"])
    nm = save.name
    rows.append(f"gap {lv['gap']} cm = {lv['heads']}")
    rows += [lv["head"], lv["eyes"]] + [f"{_th_part(p)}ของ{nm(lv['short'])}{level_word(lt, _cm(ls_, p), nm(lv['tall']))}"
                                        for p in ("shoulder", "navel")] + lv["wide"]
    out = "\n".join("- " + r for r in rows)
    return out if _grown(save, a, b) else out.replace("เป้า", "สะโพก")


def card_line(save, a, b) -> dict:
    """PCARD + SIZECARD · one relationship row → {"v": numbers (author view), "word": the picture} · the Wingman's words when
    they are written for these heights, else the measured line · None: a height missing, or under min_gap and nothing written."""
    lv = levels(save, a, b)
    if not lv:
        return None
    text, fresh = written(save.db, a, b)
    if lv["gap"] < int(table()["min_gap"]) and not text:
        return None
    nm = save.name
    v = f"{nm(a)} {height(save, a)} ซม. · {nm(b)} {height(save, b)} ซม. · ต่าง {lv['gap']} ซม."
    if text and fresh:
        return {"v": v, "word": text}
    if lv["gap"] < int(table()["min_gap"]):
        word = " · ".join(["สูงพอ ๆ กัน"] + lv["wide"])
    else:
        word = " · ".join([f"{nm(lv['tall'])}สูงกว่า{lv['heads']}", lv["head"], lv["eyes"]] + lv["wide"])
    if text:
        word += " · (คำเทียบของวิงแมนเก่าแล้วเพราะส่วนสูงเปลี่ยน สั่งวิงแมนเทียบใหม่ได้)"
    return {"v": v, "word": word}


BODY_SCALE_RULES = (
    "SHOW this difference on the page: where a head sits on the other body (a chin at a crown, eyes at a shoulder, a mouth "
    "at a chest), whose hips are at what level, who stoops, rises on their toes, kneels lower, spreads wider, is lifted, or "
    "uses the support. Use the image and the body, never the number — no centimetre, no \"160/180\", no arithmetic in the "
    "prose. If the scene differs slightly from these facts (a cushion, a step, a different angle), extend from this baseline "
    "consistently and never contradict it; if a posture is impossible as given, the page adjusts it. Keep it to 1–2 "
    "sentences for this pair, and do not repeat last turn's phrasing. FB9 F3: whenever [BODY_SCALE] is present the page "
    "carries exactly ONE comparison image of the size difference this turn — choose one of the offered examples and fit it "
    "to the scene's own words (or a better one that matches the pose); never the same image as the turn before."
)
BODY_SCALE_HEAD = "[BODY_SCALE — governs THIS turn: the bodies' size difference]\n{facts}\n"
BODY_SCALE_POINTER = BODY_SCALE_HEAD + "The [BODY_SCALE] rules in the cached scene prefix govern this turn."
BODY_SCALE_DIRECTIVE = BODY_SCALE_HEAD + BODY_SCALE_RULES


def directive(frames: list, static_moved: bool = False) -> str:
    facts = []
    for fr in frames:
        line = " || ".join(fr.get("facts") or [])
        if fr.get("adjust"):
            line += " · ต้องปรับ: " + " · ".join(dict.fromkeys(fr["adjust"]))
        if fr.get("examples"):                               # FB9 F3 · the machine's 2–3 images that fit this pose
            line += " · ภาพเทียบตัวอย่าง (เลือกหนึ่ง): " + " / ".join(fr["examples"])
        facts.append(line)
    text = BODY_SCALE_POINTER if static_moved else BODY_SCALE_DIRECTIVE
    return text.replace("{facts}", " || ".join(dict.fromkeys(facts)))


def due(frames: list, turn: int = 0, cadence=None, first: bool = False, changed: bool = False) -> bool:
    """FB9 F3 (เจ้านาย 12-10 · ข้อ 9): every turn the bodies are close and differ by >= min_gap — no cadence gate. The old
    arguments are kept so older callers still run; they change nothing."""
    return bool(frames)


# ── FB9 F3 · ONE comparison image per turn: the machine offers 2–3 that fit the pose, never the ones offered last turn ─────
def _holder(a: str, b: str) -> str:
    return b if a == PC else a


def last_examples(save, a: str, b: str) -> list:
    """The example ids offered for this pair the turn before (kept on the NPC's body, intim.json scale_last)."""
    from . import intim as IN
    h = _holder(a, b)
    return list(((IN.body(save.db, h).get("scale_last") or {}).get(b if h == a else a)) or [])


def remember_examples(save, a: str, b: str, ids: list) -> None:
    from . import intim as IN
    h = _holder(a, b)
    bd = IN.body(save.db, h)
    sl = dict(bd.get("scale_last") or {})
    sl[b if h == a else a] = list(ids)
    bd["scale_last"] = sl
    IN.save_body(save.db, h, bd)


def pick_examples(fr: dict, last=(), turn: int = 0) -> list:
    """[{id, th}] · 2–3 images of the table (examples.by_class) that fit this frame's posture class, minus the ids offered
    last turn; the start rotates with the turn so the order is not always the same. Pure."""
    t = table()["examples"]
    rows = list(t["by_class"].get(str(fr.get("pose") or "")) or t["by_class"][""])
    skip = set(last or ())
    fresh = [r for r in rows if r["id"] not in skip]
    lo, hi = int(t["pick"]["min"]), int(t["pick"]["max"])
    if len(fresh) < lo:                                    # a class too small to avoid last turn's: keep the unused first
        fresh = fresh + [r for r in rows if r["id"] in skip][:lo - len(fresh)]
    k = int(turn) % len(fresh) if fresh else 0
    fresh = fresh[k:] + fresh[:k]
    return fresh[:hi]


def attach_examples(save, frames: list, turn: int, write: bool = True) -> None:
    """Put `examples` (the formatted lines) and `example_ids` on each frame; remember the ids for the next turn."""
    nm = save.name
    for fr in frames or []:
        a, b = fr["pair"]
        picked = pick_examples(fr, last_examples(save, a, b), turn)
        fr["example_ids"] = [r["id"] for r in picked]
        fr["examples"] = [r["th"].replace("{tall}", nm(fr["tall"])).replace("{short}", nm(fr["short"])) for r in picked]
        if write:
            remember_examples(save, a, b, fr["example_ids"])
