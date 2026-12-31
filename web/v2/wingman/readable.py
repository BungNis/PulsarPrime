"""v2 · Wingman · MAPFIX B (12-04) — a card in words a newcomer reads (เจ้านาย: "แผนที่ที่ขึ้นป้ายมายืนยัน ถ้าคนใช้คงอ่านไม่ออก …
ถ้าเป็นคนใหม่ที่ดูโค๊ดไม่เป็นก็มึนเหมือนกัน"). The card kept its raw value (`after`) — this adds `view`:

    {"title": "ดาวคาลิสต์", "kind": "สถานที่ · ดาวเคราะห์", "lines": [["อยู่ใน", "ระบบคาลิสต์"], ["ทำได้", "เดิน · คุย"], …],
     "place": {"id", "parent", "name", "layer"}}        ← place cards only: the page draws the tree of a map round

Ids are said by name (a place · a person · a group — on disk, in this batch or still waiting), words of the game's
lists in Thai (sex · can · dist · way · traits · lines · lore topic), numbers of the hidden kind (persona axes) as band
words. Unknown keys keep their own name — the page still shows the raw value under "ดูแบบละเอียด". Never raises:
a card is made with no view rather than not at all.
"""
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SKIP = {"schema", "_example", "by", "created", "status", "history", "claims", "_src", "src", "why", "engine",
        "narration_lang_set", "i", "peak", "bank", "xp"}
MAX_LINES = 40
MAX_TEXT = 600

LABEL = {   # the keys an author meets — everything else shows its own name
    "name": "ชื่อ", "short": "ชื่อสั้น", "alias": "ชื่ออื่น", "about": "คำบรรยาย", "title": "หัวข้อ", "text": "เนื้อหา",
    "parent": "อยู่ใน", "layer_name": "ชั้น", "can": "ทำได้", "env": "สภาพ", "outdoor": "กลางแจ้ง", "links": "การเชื่อม",
    "owner": "เจ้าของ", "actual": "ผู้ครองจริง", "mobile": "เคลื่อนที่ได้", "hours": "เวลาเปิด", "area": "บรรยากาศย่าน",
    "holds": "ข้างในมี", "unexplored": "ยังไม่สำรวจ", "tags": "ป้าย", "looks": "หน้าตา", "state": "สภาพ",
    "routes": "เส้นทาง", "a": "จาก", "b": "ถึง", "dist": "ระยะ", "way": "ทาง", "hidden": "ทางลับ", "km": "ระยะ (กม.)",
    "minutes": "นาที", "by": "โดย", "size": "ขนาดตัวเทียบกัน",
    "kind": "ประเภท", "ranks": "ยศ/ตำแหน่ง", "relations": "ความสัมพันธ์", "rank": "ยศ", "faction": "สังกัด",
    "tier": "ชั้น", "role": "บทบาท", "sex": "เพศ", "age": "อายุ", "race": "เผ่า", "home": "บ้าน", "job": "อาชีพ",
    "height_cm": "ส่วนสูง (ซม.)", "build": "รูปร่าง", "muscle": "กล้าม", "skin": "ผิว", "hair": "ผม", "color": "สี",
    "cm": "ยาว (ซม.)", "texture": "ลักษณะเส้น", "style": "ทรง", "eyes": "ตา", "l": "ซ้าย", "r": "ขวา", "face": "ใบหน้า",
    "beard": "หนวดเครา", "signature": "จุดเด่น", "wear": "ชุด", "faces": "หน้า (นิสัยต่อคน)", "normal": "ปกติ",
    "close": "คนสนิท", "lover": "คนรัก", "intimate": "ตอนใกล้ชิด", "pressure": "ตอนถูกกดดัน", "traits": "นิสัยเด่น",
    "lines": "เส้นที่ไม่ข้าม", "axes": "บุคลิก", "register": "ระดับภาษา", "base": "พื้นฐาน", "self": "เรียกตัวเอง",
    "freq": "ความถี่", "call": "เรียกคนอื่น", "older": "คนแก่กว่า", "younger": "คนอ่อนกว่า", "peer": "คนรุ่นเดียวกัน",
    "pc": "ผู้เล่น", "narr": "สรรพนามบรรยาย", "lang_gender": "เพศทางภาษา", "timbre": "น้ำเสียง", "alt": "แบบอื่น",
    "on_shock": "ตอนตกใจ", "on_trust": "ตอนไว้ใจ", "goals": "เป้าหมาย", "long": "ระยะยาว", "goal": "เป้าหมาย",
    "skills": "ทักษะ", "items": "ของติดตัว", "money": "เงิน", "bag": "กระเป๋า", "secrets": "ความลับ",
    "genre": "แนวเรื่อง", "tone": "โทน", "pace": "จังหวะโลก", "narration_lang": "ภาษาเล่าเรื่อง", "mature": "โหมดผู้ใหญ่",
    "campaign_type": "ชนิดเรื่อง", "era": "ยุค", "place": "สถานที่", "who": "ใคร", "when": "เมื่อ", "topic": "หมวด",
    "core": "เรื่องหลัก", "entries": "เรื่องในสมุดโลก", "races": "เผ่าพันธุ์", "body_as": "ร่างกายแบบ", "jobs": "อาชีพ",
    "parts": "รายละเอียด", "pattern": "รูปแบบงาน", "workplace": "ที่ทำงาน", "income": "รายได้", "services": "บริการ",
    "skill_cats": "หมวดทักษะ", "risk": "ความเสี่ยง", "units": "หน่วยเงิน", "th": "ชื่อไทย", "v": "ค่า",
    "economy": "ระดับเศรษฐกิจ", "arcs": "ช่วงใหญ่ของเรื่อง", "order": "ลำดับ", "fn": "หน้าที่ในเรื่อง", "detail": "รายละเอียด",
    "what": "อะไร", "n": "จำนวน", "known_by": "คนที่รู้", "price_tier": "ระดับราคา", "kg": "น้ำหนัก (กก.)",
    "drive": "แรงขับ", "likes": "ชอบ", "offs": "ไม่ชอบ", "size": "ขนาด", "form": "รูปทรง", "start": "เริ่ม",
    "months": "เดือน", "year": "ปี", "days": "วัน", "climate": "ภูมิอากาศ", "seasons": "ฤดู", "weather": "อากาศ",
    "rows": "รายการ", "k": "ของ", "at": "อยู่ที่", "cat": "หมวด", "lvl": "ระดับ", "exp": "ประสบการณ์", "contra": "คุมกำเนิด",
}
WORD = {   # values of the game's own lists
    "sex": {"male": "ชาย", "female": "หญิง"},
    "can": {"walk": "เดิน", "talk": "คุย", "buy": "ซื้อ", "sell": "ขาย", "eat": "กิน", "drink": "ดื่ม", "sleep": "นอน",
            "travel": "เดินทาง", "work": "ทำงาน", "rest": "พัก", "bathe": "อาบน้ำ", "wash": "ล้าง", "trade": "ค้าขาย",
            "fight": "ต่อสู้", "pray": "สวดมนต์", "train": "ฝึก", "read": "อ่าน", "heal": "รักษา", "hide": "ซ่อนตัว",
            "repair": "ซ่อม", "dock": "จอดยาน", "swim": "ว่ายน้ำ", "study": "เรียน", "play": "เล่น", "shop": "ช็อปปิ้ง",
            "craft": "ประดิษฐ์", "cook": "ทำอาหาร", "dance": "เต้น", "watch": "ดู", "drive": "ขับ", "fly": "บิน"},
    "dist": {"adjacent": "ติดกัน", "near": "ใกล้", "cross_town": "ข้ามเมือง", "far": "ไกล", "cross_realm": "ข้ามแดน"},
    "way": {"road": "ถนน", "path": "ทางเดิน", "water": "ทางน้ำ", "inside": "ทางใน", "space": "อวกาศ"},
    "pace": {"calm": "เนิบ", "mid": "กลาง ๆ", "hot": "เดือด"},
    "narration_lang": {"Thai": "ไทย", "English": "อังกฤษ"},
    "links": {"routes": "ไปมาได้ทางเส้นทางเท่านั้น"},
    "lang_gender": {"m": "ชาย", "f": "หญิง"},
    "freq": {"always": "เสมอ", "often": "บ่อย", "sometimes": "บางครั้ง", "rarely": "นาน ๆ ที", "never": "ไม่เลย"},
    "campaign_type": {"oc": "โลกของตัวเอง", "fanfic": "แฟนฟิค"},
}
WORD["services"] = WORD["skill_cats"] = {"craft": "งานช่าง", "transport": "ขนส่ง", "knowledge": "ความรู้", "combat": "ต่อสู้",
                                         "social": "สังคม", "body": "ร่างกาย", "animal": "สัตว์", "food": "อาหาร",
                                         "heal": "รักษา", "trade": "ค้าขาย"}
WORD["cat"] = WORD["skill_cats"]
WORD["at"] = {"bag": "กระเป๋า", "hand": "ในมือ"}
WORD["risk"] = WORD["status"] = {"low": "ต่ำ", "mid": "กลาง", "high": "สูง"}
FILE_KIND = {"identity.json": "ตัวตน", "looks.json": "รูปลักษณ์", "persona.json": "นิสัย", "speech.json": "การพูด",
             "goals.json": "เป้าหมาย", "canon.json": "พลังตามช่วงเวลา", "intim.json": "เพศ", "skills.json": "ทักษะ", "items.json": "ของติดตัว",
             "where.json": "ที่อยู่ตอนนี้", "special_marks.json": "ป้ายพิเศษ", "unlocks.json": "ปลดล็อก",
             "wardrobe.json": "ตู้เสื้อผ้า", "ext.json": "ข้อมูลเพิ่ม", "routine.json": "กิจวัตร", "rel": "ความสัมพันธ์"}
WORLD_KIND = {"Meta.json": "ข้อมูลเรื่อง", "World/lore.json": "สมุดโลก", "World/routes.json": "เส้นทาง",
              "World/opening.json": "ฉากเปิด", "World/canon/source.json": "ต้นฉบับแฟนฟิค", "World/races.json": "เผ่าพันธุ์", "World/jobs.json": "อาชีพ",
              "World/currency.json": "เงิน", "World/calendar.json": "ปฏิทิน", "World/secrets.json": "ความลับ",
              "World/rules/world.json": "กฎโลก", "World/rules/travel.json": "การเดินทาง", "World/rules/law.json": "กฎหมาย",
              "World/plot/arcs.json": "ช่วงใหญ่ของเรื่อง", "World/ext.json": "ข้อมูลเพิ่มของโลก"}
_ID_KEYS = {"parent", "home", "place", "faction", "workplace", "a", "b", "actual", "owner", "who", "known_by", "race", "k"}
_persona = None


def _pjson():
    global _persona
    if _persona is None:
        try:
            _persona = json.loads((DATA / "npc" / "persona.json").read_text(encoding="utf-8"))
        except Exception:
            _persona = {}
    return _persona


def _read(fp):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


class Names:
    """Ids → names: the save on disk, then the cards still waiting, then this batch (newest wins)."""

    def __init__(self, db, writes=()):
        self.db, self.m, self._disk = Path(db), {}, False
        self.places = {}
        for w in writes or []:
            self.take(w.get("file") or "", w.get("key") or "", w.get("value"))

    def take(self, file, key, v):
        m = re.fullmatch(r"World/places/([^/]+)/place\.json", file)
        if m:
            pid = m.group(1)
            d = self.places.setdefault(pid, {})
            if key == "" and isinstance(v, dict):
                d.update(v)
            elif key in ("name", "parent", "layer_name"):
                d[key] = v
            if d.get("name"):
                self.m[pid] = str(d["name"])
            return
        m = re.fullmatch(r"(?:Actors|World/factions)/([^/]+)/(?:identity|faction)\.json", file)
        if m:
            if key == "" and isinstance(v, dict) and v.get("name"):
                self.m[m.group(1)] = str(v["name"])
            elif key == "name" and isinstance(v, str):
                self.m[m.group(1)] = v

    def disk(self):
        if self._disk:
            return
        self._disk = True
        keep = dict(self.m)
        try:
            from .. import atlas
            for pid, p in atlas.load_places(self.db).items():
                self.m.setdefault(pid, str((p or {}).get("name") or pid))
                self.places.setdefault(pid, {k: (p or {}).get(k) for k in ("name", "parent", "layer_name")})
        except Exception:
            pass
        rc = (_read(self.db / "World" / "races.json") or {}).get("races")
        for rid, r in (rc.items() if isinstance(rc, dict) else []):
            if isinstance(r, dict) and r.get("name"):
                self.m.setdefault(rid, str(r["name"]))
        self.m.setdefault("human", "มนุษย์")
        self.m.setdefault("money", "เงิน")
        cat = self.db / "World" / "catalog"
        for f in (sorted(cat.glob("*.json")) if cat.is_dir() else []):
            for it in ((_read(f) or {}).get("items") or []) if isinstance(_read(f), dict) else []:
                if isinstance(it, dict) and it.get("id") and it.get("name"):
                    self.m.setdefault(str(it["id"]), str(it["name"]))
        for sub, fn in (("Actors", "identity.json"), ("World/factions", "faction.json")):
            d = self.db / sub
            for x in (sorted(d.iterdir()) if d.is_dir() else []):
                c = _read(x / fn)
                if isinstance(c, dict) and c.get("name"):
                    self.m.setdefault(x.name, str(c["name"]))
        try:
            from . import cards as CARDS
            for c in CARDS.pending(self.db):
                self.take(str(c.get("file") or ""), str(c.get("key") or ""), c.get("after"))
        except Exception:
            pass
        self.m.update(keep)

    def of(self, i):
        if not isinstance(i, str) or not i:
            return i
        if i == "pc":
            return "ผู้เล่น"
        if i not in self.m:
            self.disk()
        return self.m.get(i, i)


def _label(k: str) -> str:
    return LABEL.get(k, k)


def _word(k, v):
    if k == "traits" and isinstance(v, str):
        return next((t.get("th") for t in _pjson().get("traits") or [] if t.get("id") == v), v)
    if k == "lines" and isinstance(v, str):
        return ((_pjson().get("lines") or {}).get("ids") or {}).get(v, v)
    return (WORD.get(k) or {}).get(v, v) if isinstance(v, str) else v


def _band(n):
    try:
        n = float(n)
    except Exception:
        return n
    out = n
    for lo, w in _pjson().get("bands") or []:
        if n >= lo:
            out = w
    return out


def _cut(s) -> str:
    s = str(s)
    return s if len(s) <= MAX_TEXT else s[:MAX_TEXT - 1] + "…"


def _scalar(k, v, names):
    if isinstance(v, bool):
        return "ใช่" if v else "ไม่"
    if k == "at" and isinstance(v, str) and v.startswith("wear:"):
        return "สวมอยู่"
    if k in _ID_KEYS and isinstance(v, str):
        return names.of(v)
    return _cut(_word(k, v))


def _inline(k, v, names) -> str:
    """A value on one line: a list joined with · · a small object as label value pairs · names for ids."""
    if v is None or v == "" or v == [] or v == {}:
        return ""
    if isinstance(v, list):
        return " · ".join(filter(None, (_inline(k, x, names) for x in v)))
    if isinstance(v, dict):
        if k == "axes":
            ax = _pjson().get("axes") or {}
            return " · ".join(f"{(ax.get(a) or {}).get('th', a)} {_band(n)}" for a, n in v.items())
        if k == "env" and set(v) <= {"outdoor"}:
            return {True: "กลางแจ้ง", False: "ในร่ม"}.get(v.get("outdoor"), "")
        if k == "size" and "text" in v:                  # SIZECARD · the words only (h is the machine's)
            return str(v.get("text") or "")
        if k == "relations":
            return " · ".join(f"{names.of(a)} {_inline('', b, names)}" for a, b in v.items())
        if k == "owner" and "actual" in v:
            return _scalar("actual", v.get("actual"), names)
        if k == "holds" or ("what" in v and "n" in v):
            return f"{v.get('what')} {v.get('n')}"
        head = next((v[h] for h in ("name", "title", "th") if isinstance(v.get(h), str) and v.get(h)), None)
        rest = [f"{_label(a)} {_inline(a, b, names)}" for a, b in v.items()
                if a not in SKIP and a not in ("id", "name", "title") and _inline(a, b, names) != ""]
        return (f"{head} ({' · '.join(rest)})" if rest else head) if head else " · ".join(rest)
    return str(_scalar(k, v, names))


def _lines(obj: dict, names, pre="") -> list:
    out = []
    for k, v in obj.items():
        if k in SKIP or k == "id" or v in (None, "", [], {}):
            continue
        lab = pre + _label(k)
        if isinstance(v, dict) and k not in ("axes", "owner") and len(v) > 0 and \
                any(isinstance(x, (dict, list)) for x in v.values()) and not ("what" in v and "n" in v):
            if k in ("entries", "races", "relations", "arcs", "skills"):     # id → one whole thing: a line each
                for i, x in v.items():
                    out.append([lab, f"{names.of(i)} — {_inline('', x, names)}" if k == "relations" else
                                _inline(k, x, names) or str(i)])
            else:
                out += _lines(v, names, lab + " › ")
        elif isinstance(v, list) and v and all(isinstance(x, dict) for x in v) and k != "holds":
            for x in v:
                out.append([lab, _inline(k, x, names)])
        else:
            s = _inline(k, v, names)
            if s != "":
                out.append([lab, s])
        if len(out) >= MAX_LINES:
            return out[:MAX_LINES] + [["…", "ยังมีต่อ — ดูแบบละเอียด"]]
    return out


def _route_line(r, names) -> list:
    bits = [_word("dist", r.get("dist")), _word("way", r.get("way"))]
    if r.get("hours"):
        bits.append(f"{r['hours']:g} ชม." + (f" ({r['by']})" if r.get("by") else ""))
    if r.get("hidden"):
        bits.append("ทางลับ")
    return ["เส้นทาง", f"{names.of(r.get('a'))} ↔ {names.of(r.get('b'))} · " + " · ".join(str(b) for b in bits if b)]


def view(db, file: str, key: str, after, before=None, names: Names = None):
    """The card in words — {title, kind, lines[, place]} · None when there is nothing to say (a removal)."""
    try:
        return _view(db, file, key, after, before, names or Names(db))
    except Exception:
        return None


def _view(db, file, key, after, before, names):
    if after is None:
        return None
    parts = file.split("/")
    leaf = key.rsplit(".", 1)[-1] if key else ""
    pre = "".join(_label(x) + " › " for x in key.split(".")[:-1]) if key else ""   # hair.color → ผม › สี
    whole = after if key == "" else None
    if file == "World/canon/timeline.json" and isinstance(whole, dict):       # FANFIC2 FF4 · the future is not spelt out
        return {"title": "เส้นเวลาต้นฉบับ", "kind": "ต้นฉบับแฟนฟิค", "lines": [["ก่อนเริ่มเล่น", _cut(whole.get("so_far"))],
                                                                  ["เตรียมไว้ถึงตอน", str(whole.get("upto"))]]}
    if key.startswith("beats.c") and file.startswith("World/plot/beats/canon_") and isinstance(after, dict):
        return {"title": f"เหตุการณ์ต้นฉบับ วันที่ {(after.get('when') or {}).get('day')}", "kind": "ซ่อนเนื้อหาไว้",
                "lines": [["", "กด \"ดูแบบละเอียด\" ถ้าอยากเห็นก่อนเล่น"]]}
    if file.startswith("Schedule/active/pb_c") and isinstance(whole, dict) and str((whole.get("plot") or {}).get("arc")).startswith("canon_"):
        return {"title": "นัดหมายของเหตุการณ์ต้นฉบับ", "kind": "ซ่อนเนื้อหาไว้", "lines": [["", "เกิดเองตามวันในเกม"]]}
    if re.fullmatch(r"Actors/[^/]+/canon\.json", file) and isinstance(whole, dict):      # FANFIC2 FF3 · nothing of the future is spelt out
        nm = lambda k: ", ".join(str(x.get("name")) for x in whole.get(k) or [] if isinstance(x, dict))
        rows = [("มีแล้ว ณ จุดเริ่ม", nm("have")), ("เคยมีแต่ใช้ไม่ได้แล้ว", nm("lost")), ("ไม่แน่ใจว่ามีหรือยัง (ถือว่ายังไม่มี)", nm("ask")),
                ("ได้มาทีหลัง", f"{len(whole.get('later') or [])} อย่าง" if whole.get("later") else ""), ("ที่มา", str(whole.get("url") or ""))]
        return {"title": names.of(parts[1]) + " · พลังตามช่วงเวลา", "kind": "ต้นฉบับแฟนฟิค", "lines": [[a, _cut(b)] for a, b in rows if b]}
    # ── a place ──
    m = re.fullmatch(r"World/places/([^/]+)/place\.json", file)
    if m:
        pid = m.group(1)
        cur = dict(names.places.get(pid) or {})
        if isinstance(whole, dict):
            cur.update(whole)
        nm = str(cur.get("name") or names.of(pid))
        layer = str(cur.get("layer_name") or "")
        v = {"title": nm, "kind": "สถานที่" + (f" · {layer}" if layer else "")}
        if isinstance(whole, dict):
            body = {k: x for k, x in whole.items() if k not in ("name", "layer_name")}
            v["lines"] = _lines(body, names)
            v["place"] = {"id": pid, "name": nm, "layer": layer, "parent": whole.get("parent"),
                          "parent_name": names.of(whole.get("parent")) if whole.get("parent") else ""}
        else:
            v["lines"] = _lines({leaf: after}, names, pre)
        return v
    # ── routes (one list: say the ones this card adds) ──
    if file == "World/routes.json":
        rs = (after or {}).get("routes") if isinstance(after, dict) else after if isinstance(after, list) else None
        if isinstance(rs, list):
            old = (before or {}).get("routes") if isinstance(before, dict) else before if isinstance(before, list) else []
            seen = {json.dumps(r, sort_keys=True, ensure_ascii=False) for r in old or [] if isinstance(r, dict)}
            new = [r for r in rs if isinstance(r, dict) and json.dumps(r, sort_keys=True, ensure_ascii=False) not in seen]
            ls = [_route_line(r, names) for r in new[:MAX_LINES]]
            if len(rs) > len(new):
                ls.append(["", f"(เส้นทางเดิม {len(rs) - len(new)} เส้นคงไว้)"])
            return {"title": f"เส้นทางใหม่ {len(new)} เส้น", "kind": "เส้นทาง", "lines": ls}
    # ── a person ──
    if parts[0] == "Actors" and len(parts) >= 3:
        who = parts[1]
        nm = names.of(who) if who != "pc" else (names.m.get("pc") or "ตัวละครผู้เล่น")
        if isinstance(whole, dict) and whole.get("name") and parts[-1] == "identity.json":
            nm = str(whole["name"])
        fk = FILE_KIND.get(parts[-1]) or FILE_KIND.get(parts[2]) or parts[-1].removesuffix(".json")
        body = whole if isinstance(whole, dict) else {leaf: after}
        if parts[-1] == "identity.json" and isinstance(whole, dict):
            body = {k: x for k, x in whole.items() if k != "name"}
        return {"title": nm, "kind": ("ผู้เล่น · " if who == "pc" else "ตัวละคร · ") + fk,
                "lines": _lines(body, names, "" if isinstance(whole, dict) else pre)}
    # ── a group ──
    m = re.fullmatch(r"World/factions/([^/]+)/faction\.json", file)
    if m:
        nm = str((whole or {}).get("name") or names.of(m.group(1))) if isinstance(whole, dict) else names.of(m.group(1))
        body = {k: x for k, x in whole.items() if k != "name"} if isinstance(whole, dict) else {leaf: after}
        return {"title": nm, "kind": "ฝ่าย/กลุ่ม", "lines": _lines(body, names, "" if isinstance(whole, dict) else pre)}
    # ── the world book ──
    if file == "World/lore.json":
        from .. import lore as LORE
        ents = {}
        if key.startswith("entries.") and key.count(".") == 1 and isinstance(after, dict):
            ents = {key.split(".", 1)[1]: after}
        elif key == "" and isinstance(after, dict) and isinstance(after.get("entries"), dict):
            ents = after["entries"]
        if ents:
            if len(ents) == 1:
                e = next(iter(ents.values()))
                tp = (LORE.TOPICS.get(e.get("topic")) or ("",))[0]
                return {"title": str(e.get("title") or ""), "kind": "สมุดโลก" + (f" · {tp}" if tp else ""),
                        "lines": [["", _cut(e.get("text") or "")]] + ([["", "เรื่องหลัก (ผู้เล่าเห็นตลอด)"]] if e.get("core") else [])}
            return {"title": f"สมุดโลก {len(ents)} เรื่อง", "kind": "สมุดโลก",
                    "lines": [[(LORE.TOPICS.get(e.get("topic")) or ("",))[0], f"{e.get('title')}: {_cut(e.get('text') or '')}"]
                              for e in ents.values() if isinstance(e, dict)][:MAX_LINES]}
    if file == "World/canon/source.json" and isinstance(whole, dict):      # FANFIC2 FF1
        kn = {"none": "ไม่รู้", "reader": "เคยรู้มาก่อน"}.get(whole.get("pc_knows")) or whole.get("pc_knows_note")
        ls = [["เรื่อง", whole.get("title")], ["เริ่มเล่นช่วง", whole.get("start")], ["ตัวเอกรู้เนื้อเรื่องเดิม", kn],
              ["ที่ผู้เขียนเปลี่ยน", " · ".join(whole.get("au") or [])]]
        return {"title": "จุดเริ่มของแฟนฟิค", "kind": "ต้นฉบับแฟนฟิค", "lines": [[a, _cut(b)] for a, b in ls if b]}
    # ── anything else ──
    kind = WORLD_KIND.get(file) or ("โครงเรื่อง" if file.startswith("World/plot/") else
                                    "กำหนดการ" if file.startswith("Schedule/") else
                                    "คำสั่งประจำแคมเปญ" if file == "PP_Page/wingman_rules.md" else
                                    "ร่างของผู้เขียน" if file.startswith("PP_Page/") else "")
    if isinstance(after, str) and (key == "" or len(after) > 80):
        return {"title": _label(leaf) if leaf else (kind or file), "kind": kind, "lines": [["", _cut(after)]]}
    body = whole if isinstance(whole, dict) else {leaf or file: after}
    return {"title": kind or _label(leaf) or file, "kind": kind if key == "" else (kind + " › " + _label(leaf)).strip(" ›"),
            "lines": _lines(body, names, "" if isinstance(whole, dict) else pre)}
