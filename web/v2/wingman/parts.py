"""FIX5 12-04 · what a person has / lacks / can be given — listed by CODE from the files themselves, never from the
model's memory (เจ้านาย: "ลิสมาเป็นข้อๆ … หมวดผู้ใหญ่ไม่รู้เลยว่าต้องใส่อะไรบ้าง … ตอบมาแบบ มีนะ").

parts_text(db, who, mature) → a markdown list the app puts under the answer (and the model reads as the tool result).
The adult block lists EVERY field the builder can set (from the kind's own schema), with its value now and its choices.
"""
import json
from pathlib import Path

_W = 70


def _read(fp):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def _has(d, keys=None) -> bool:
    if not isinstance(d, dict):
        return False
    ks = keys or [k for k in d if k not in ("schema", "id", "note")]
    return any(d.get(k) not in (None, "", [], {}) for k in ks)


def _short(v) -> str:
    if isinstance(v, bool):
        return "ใช่" if v else "ไม่"
    if isinstance(v, (list, tuple)):
        v = " · ".join(_short(x) for x in v)
    elif isinstance(v, dict):
        v = " · ".join(f"{k}: {_short(x)}" for k, x in v.items() if k not in ("schema",))
    s = " ".join(str(v).split())
    return s if len(s) <= _W else s[:_W - 1] + "…"


# (label, file, keys or None = any value · who: both / npc / pc)
PARTS = [
    ("ตัวตน (ชื่อ เพศ อายุ เผ่า บทบาท)", "identity.json", ["name", "sex", "age", "race", "role"], "both"),
    ("หน้าตา รูปร่าง", "looks.json", None, "both"),
    ("ภูมิหลัง", "identity.json", ["about"], "both"),
    ("วิธีพูด น้ำเสียง", "speech.json", None, "both"),
    ("นิสัยหลายหน้า · เส้นที่ไม่ข้าม", "persona.json", None, "both"),
    ("เป้าหมาย", "goals.json", None, "both"),
    ("ทักษะ", "skills.json", ["skills"], "both"),
    ("ค่าสถานะ 6 ค่า", "skills.json", ["cats"], "both"),
    ("ของติดตัว · เงิน", "items.json", ["rows"], "both"),
    ("บ้าน / ที่อยู่", "identity.json", ["home"], "both"),
    ("อาชีพ", "identity.json", ["job"], "npc"),
    ("สังกัด / ยศ", "identity.json", ["faction"], "both"),
    ("กิจวัตรรายวัน", "routine.json", None, "npc"),
    ("ตู้เสื้อผ้า", "wardrobe.json", None, "both"),
    ("ความสัมพันธ์กับคนอื่น", "rel/", None, "both"),
    ("ระดับตัวละคร", "identity.json", ["tier"], "npc"),
    ("แผนระยะสั้น", "plans.json", None, "npc"),
    ("สภาพร่างกาย (แผลเป็น อวัยวะที่ขาด)", "body.json", None, "both"),
    ("สถานะพิเศษ", "special_marks.json", None, "both"),
    ("เงื่อนไขปลดล็อก", "unlocks.json", None, "npc"),
]
ADULT_PARTS = [
    ("การกระทำลามกที่ทำเอง", "lewd.json", None, "npc"),
    ("ท่าที่ชอบ / ไม่เอา", "pose_prefs.json", None, "both"),
]
# intim.json fields → (label, how to set when not an enum) · the order an author thinks in
INTIM = [
    ("exp", "ประสบการณ์ (จำนวนครั้ง)", "ตัวเลข 0–10000"),
    ("attract", "ชอบเพศไหน", None),
    ("drive", "ความต้องการ / นิสัยทางเพศ", "ข้อความ"),
    ("size", "ขนาด", None),
    ("cum_vol", "ปริมาณการหลั่ง (ชาย)", None),
    ("cum_force", "แรงหลั่ง — ไหลเบาถึงพุ่งไกล (ชาย)", None),
    ("cum_len", "ความยาวการหลั่ง — นาน/ไม่หยุด ต่อหลายเทิร์น (ชาย)", None),
    ("known_size.vagina", "ขนาดที่เคยชิน — ช่องคลอด", None),
    ("known_size.anus", "ขนาดที่เคยชิน — ก้น", None),
    ("known_size.mouth", "ขนาดที่เคยชิน — ปาก", None),
    ("form", "ร่างกายทางเพศ (รูปทรง จุดไว ความอึด)", "ข้อความ"),
    ("pace.cl", "ความอึด — ถึงจุดเสร็จเร็วแค่ไหน", None),
    ("refractory_min", "ช่วงพักหลังเสร็จ (นาที)", "ตัวเลข 0–600"),
    ("pent", "ความอัดอั้น", None),
    ("pent_days", "อั้นมากี่วัน", "ตัวเลข 0–30"),
    ("ar_start", "อารมณ์ตอนเริ่มเรื่อง", None),
    ("pace.ar", "ติดอารมณ์เร็วแค่ไหน", None),
    ("pace.ar_cool", "อารมณ์ลดเร็วแค่ไหน", None),
    ("pace.desire", "ความอยากได้คนโตเร็วแค่ไหน", None),
    ("pace.submit", "ยอมตามเร็วแค่ไหน", None),
    ("pace.shame", "อายเร็วแค่ไหน", None),
    ("pace.shame_cool", "หายอายเร็วแค่ไหน", None),
    ("pace.corrupt", "เสื่อมเร็วแค่ไหน", None),
    ("likes", "สิ่งที่ชอบ (รสนิยม) — ตั้งทีละข้อ", None),
    ("offs", "สิ่งที่ไม่เอาเลย", None),
    ("shame", "ความอายสะสม", "ตัวเลข 0–100"),
    ("corrupt", "ความเสื่อมสะสม", "ตัวเลข 0–100"),
    ("restraint", "ความยับยั้งชั่งใจ", None),
    ("refusal", "เมื่อถูกปฏิเสธ", None),
    ("loyal", "ความซื่อสัตย์ต่อคนรัก", None),
    ("sneak", "ลักหลับ", None),
    ("contra", "คุมกำเนิด", "ใช่ / ไม่"),
    ("sti", "มีโรคติดต่อ", "ใช่ / ไม่"),
    ("cycle_start", "วันของรอบเดือนตอนเริ่ม", "ตัวเลข 0–27"),
    ("sex_worker", "ขายบริการ", "ใช่ / ไม่"),
    ("desire_to", "ความอยากได้ต่อแต่ละคน", "คน: 0–100"),
    ("notes", "หมายเหตุอื่น", "ข้อความ"),
]
LIKE = {"big": "ของใหญ่", "commanded": "ถูกสั่ง", "danger": "ความอันตราย", "dominating": "ได้เป็นฝ่ายคุม",
        "gazed": "ถูกจ้องมอง", "humiliated": "ถูกทำให้อับอาย", "jealous": "ความหึง", "pain": "ความเจ็บ",
        "praised": "ถูกชม", "risk_seen": "เสี่ยงโดนเห็น", "scent_touch": "กลิ่นและสัมผัส", "seduced": "ถูกยั่ว",
        "tipsy": "ตอนเมา", "voyeur": "แอบดู"}


def resolve(db, who) -> str:
    """pc · an actor id · or a name/short name → the actor id ("" when no such person)."""
    w = str(who or "").strip()
    act = Path(db) / "Actors"
    if not w:
        return ""
    if w.lower() in ("pc", "player", "ผู้เล่น") or (act / w).is_dir():
        return "pc" if w.lower() in ("pc", "player", "ผู้เล่น") else w
    for d in sorted(act.iterdir()) if act.is_dir() else []:
        idn = _read(d / "identity.json") or {}
        names = [str(idn.get(k) or "") for k in ("name", "short")] + [str(a) for a in (idn.get("alias") or []) if isinstance(idn.get("alias"), list)]
        if any(n and (n == w or n.split()[0] == w) for n in names):
            return d.name
    return ""


def _schema(kind):
    from . import agent as AG
    k = AG.kinds(True).get(kind)
    return k.schema if k else {}


def _get(d, dotted):
    for p in dotted.split("."):
        if not isinstance(d, dict):
            return None
        d = d.get(p)
    return d


def _prop(sch, dotted):
    for p in dotted.split("."):
        sch = ((sch or {}).get("properties") or {}).get(p)
    return sch


def parts_text(db, who, mature=False) -> str:
    aid = resolve(db, who)
    if not aid:
        return ""
    base = Path(db) / "Actors" / aid
    side = "pc" if aid == "pc" else "npc"
    idn = _read(base / "identity.json") or {}
    name = str(idn.get("name") or aid)
    out = [f"**{name} — มีอะไรแล้ว ยังว่างอะไร** (จากการ์ดจริง)"]
    n = 0
    for label, f, keys, s in PARTS + (ADULT_PARTS if mature else []):
        if s not in ("both", side):
            continue
        n += 1
        if f.endswith("/"):
            have = (base / f).is_dir() and any((base / f).glob("*.json"))
            val = "กับ " + ", ".join(_short((_read(Path(db) / "Actors" / x.stem / "identity.json") or {}).get("name") or x.stem)
                                    for x in sorted((base / f).glob("*.json"))[:6]) if have else ""
        elif keys == ["home"] or keys == ["rows"]:
            d = _read(base / f) or {}
            have = _has(d, keys)
            if keys == ["home"]:
                pl = _read(Path(db) / "World" / "places" / str(d.get("home")) / "place.json") or {}
                val = _short(pl.get("name") or d.get("home")) if have else ""
            else:
                val = f"{len(d.get('rows') or [])} รายการ" if have else ""
        else:
            d = _read(base / f)
            have = _has(d, keys)
            val = _short({k: d[k] for k in keys if d.get(k) not in (None, "", [], {})} if keys and len(keys) > 1 and have
                         else (d.get(keys[0]) if keys and have else "")) if have else ""
        out.append(f"{n}. {label} — " + (f"มีแล้ว{(': ' + val) if val and len(val) < _W else ''}" if have else "**ยังว่าง**"))
    if mature:
        sch = _schema(f"{side}/intim")
        d = _read(base / "intim.json") or {}
        out.append("")
        out.append(f"**หมวดผู้ใหญ่ของ{name} — ตั้งได้ทุกข้อนี้** (ค่าตอนนี้ · ตัวเลือก)")
        for key, label, how in INTIM:
            p = _prop(sch, key)
            if p is None:
                continue
            v = _get(d, key) if key not in ("sex_worker", "cycle_start") or key in d else idn.get(key)   # these two live in identity.json
            if key == "likes":
                now = " · ".join(f"{LIKE.get(k, k)} {x}" for k, x in (v or {}).items()) if isinstance(v, dict) else ""
                out.append(f"- {label}: {now or '**ยังว่าง**'}")
                out.append("  - ตั้งได้ทีละข้อ (ชอบ / ชอบมาก / ไม่): " + " · ".join(LIKE.values()))
                continue
            if key == "offs":
                if isinstance(v, dict):
                    v = [k for k, x in v.items() if x]
                now = " · ".join(LIKE.get(k, k) for k in v) if isinstance(v, list) else ""
                out.append(f"- {label}: {now or '**ยังว่าง**'} · เลือกได้จากรายการเดียวกับสิ่งที่ชอบ")
                continue
            enum = p.get("enum") or ((p.get("items") or {}).get("enum"))
            opts = " / ".join(enum) if enum else (how or "")
            now = "" if v in (None, "", [], {}) else _short(v)
            out.append(f"- {label}: {now or '**ยังว่าง**'}" + (f" · ตัวเลือก {opts}" if opts else ""))
        if side == "pc":
            out.append("- นิสัยทางเพศ/ความต้องการของตัวละครผู้เล่น = ผู้เล่นคิดเองตอนเล่น เกมไม่เก็บ")
    return "\n".join(out)
