"""v2 CLONE (10-17) · the author's layer of one person, as the author set it — what /โคลน copies.

เจ้านาย: "ยูมิมีแฝด … โคลนตัวละครอีกตัวชื่อยูมิเนะมา โดยลอกทั้งหมดแล้วปรับแก้ไขเพิ่มเติมเล็กน้อย" · "บางครั้งแค่อยากได้แค่
ค่าสถานะ ป้าย และปลดล็อคที่คล้ายกัน". A copy takes what the AUTHOR set, never what play moved (her exp · a meter · a skill
that grew · an unlock already fired): the clone did not live the source's story.

The author's layer = the frozen start (_Durable/Start/, taken at ▶) + every author edit logged after it, replayed in a
scratch folder with the same applier reset-play uses (web.app._author_apply_entry) — so it is exactly what a reset-play
would give back. A save never played has no Start: its live files ARE the author's. A person born in play (no Start
folder, no logged edit) has only live files: those are used (GROW wrote them as card, not as play).

PARTS — what a copy can take, each = files (or keys of identity.json) of Actors/<id>/:"""
import json, re, shutil, tempfile
from pathlib import Path

PARTS = {
    "identity": ("identity", "ตัวตน (เพศ · อายุ · เผ่า · บทบาท · ภูมิหลัง)"),
    "looks": ("looks", "หน้าตา"),
    "persona": ("persona", "นิสัย (แกน + นิสัยเด่น)"),
    "speech": ("speech", "น้ำเสียง/การพูด"),
    "skills": ("skills", "ทักษะ/ค่าสถานะ"),
    "intim": ("intim", "ชั้นผู้ใหญ่ (🔞 อายุ 18+ · โหมดผู้ใหญ่)"),
    "goals": ("goals", "เป้าหมาย"),
    "items": ("items", "ของติดตัว"),
    "marks": ("special_marks", "ป้ายพิเศษ"),
    "unlocks": ("unlocks", "ตัวปลดล็อก"),
    "wardrobe": ("wardrobe", "ตู้เสื้อผ้า (ชุดตามที่/เวลา)"),
    "relations": ("rel", "ความสัมพันธ์กับคนอื่น"),
    "home": (None, "ที่อยู่ + กิจวัตร + งาน"),
}
FILES = ("identity", "looks", "persona", "speech", "skills", "intim", "goals", "items", "special_marks", "unlocks", "wardrobe",
         "routine", "body")
HOME_KEYS = ("home", "job")                        # identity.json keys that are the "home" part, not "identity"
SKIP_ID = ("schema", "id", "name", "short", "tier")   # identity keys a copy never takes (who they are · the tier is earned)


def _j(fp: Path):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def author_files(db, aid: str) -> dict:
    """{"identity": {...}, …, "rel": {other_id: {...}}} — the author's layer of `aid` (see the module doc)."""
    import web.app as A
    db = Path(db)
    start = A.start_root(db)
    live = db / "Actors" / aid
    rows = [r for r in A.read_author_log(db) if any(str(e.get("target") or "").startswith(f"Actors/{aid}/")
                                                   for e in r.get("edits") or [])]
    if not start.is_dir():
        src = live                                   # never played: the live files are the author's
        tmp = None
    elif not (start / "Actors" / aid).is_dir() and not rows:
        src, tmp = live, None                        # born in play: only live files exist
    else:
        tmp = Path(tempfile.mkdtemp(prefix="v2_clone_", dir="/dev/shm" if Path("/dev/shm").is_dir() else None))
        (tmp / "Actors").mkdir()
        if (start / "Actors" / aid).is_dir():
            shutil.copytree(start / "Actors" / aid, tmp / "Actors" / aid)
        since = int((A.load_json(db / A.DURABLE_DIR / A.START_META) or {}).get("seq", 0) or 0)
        for r in sorted(rows, key=lambda r: r.get("seq", 0)):
            if int(r.get("seq", 0)) <= since:
                continue
            for e in r.get("edits") or []:
                if str(e.get("target") or "").startswith(f"Actors/{aid}/"):
                    try:
                        A._author_apply_entry(tmp, e)
                    except Exception:
                        pass
        src = tmp / "Actors" / aid
    try:
        out = {}
        for f in FILES:
            d = _j(src / f"{f}.json")
            if isinstance(d, dict):
                out[f] = d
        rel = {}
        for fp in sorted((src / "rel").glob("*.json")) if (src / "rel").is_dir() else []:
            d = _j(fp)
            if isinstance(d, dict):
                rel[fp.stem] = d
        out["rel"] = rel
        return out
    finally:
        if tmp is not None:
            shutil.rmtree(tmp, ignore_errors=True)


def swap(x, src: str, tgt: str, names):
    """Deep copy of x: the id `src` → `tgt` (an exact string value or a dict key) and each (old, new) name in strings."""
    if isinstance(x, dict):
        return {(tgt if k == src else k): swap(v, src, tgt, names) for k, v in x.items()}
    if isinstance(x, list):
        return [swap(v, src, tgt, names) for v in x]
    if isinstance(x, str):
        if x == src:
            return tgt
        rows = {o: n for o, n in names if o and n and o != n}
        if not rows:
            return x
        # ONE pass, longest first — DeepSeek, real save: "ยูมิ พาร์ค"→"ยูมิเนะ พาร์ค" and then "ยูมิ"→"ยูมิเนะ" again inside
        # it gave "ยูมิเนะเนะ พาร์ค"
        pat = re.compile("|".join(re.escape(o) for o in sorted(rows, key=len, reverse=True)))
        return pat.sub(lambda m: rows[m.group(0)], x)
    return x


def names_map(src_card: dict, tgt_name: str, tgt_short: str = "") -> list:
    """[(old, new)] longest first: the full name, then the short name (ยูมิ พาร์ค → ยูมิเนะ พาร์ค · ยูมิ → ยูมิเนะ)."""
    full, short = str(src_card.get("name") or "").strip(), str(src_card.get("short") or "").strip()
    tgt_name = str(tgt_name or "").strip()
    if not tgt_short:
        tgt_short = tgt_name.split()[0] if tgt_name else ""
    if not short and full:
        short = full.split()[0]
    rows = [(full, tgt_name), (short, tgt_short)]
    return sorted([r for r in rows if r[0] and r[1]], key=lambda r: -len(r[0]))


def free_id(taken, base: str) -> str:
    """base · base_2 · base_3 … — the first one not in `taken` (a copy never lands on what the person already has)."""
    n, out = 1, base
    while out in taken:
        n += 1
        out = f"{base}_{n}"[:40]
    return out


def summary(files: dict, cap: int = 9000) -> str:
    """The source card as the clone skill's model reads it (one JSON line, long texts kept — the model rewrites them)."""
    s = json.dumps(files, ensure_ascii=False, separators=(",", ":"))
    return s if len(s) <= cap else s[:cap] + "…"


def find_people(db, message: str, skip=()) -> list:
    """Ids of people whose id / name / short name the message says — longest match first (ยูมิเนะ before ยูมิ)."""
    msg = str(message or "")
    hits = []
    d = Path(db) / "Actors"
    for a in sorted(d.iterdir()) if d.is_dir() else []:
        if a.name in skip or a.name == "pc":
            continue
        card = _j(a / "identity.json") or {}
        if not isinstance(card, dict):
            continue
        words = [w for w in (str(card.get("name") or "").strip(), str(card.get("short") or "").strip(), a.name) if w]
        best = max((len(w) for w in words if (re.search(rf"\b{re.escape(w)}\b", msg) if w.isascii() else w in msg)), default=0)
        if best:
            hits.append((best, a.name))
    hits.sort(key=lambda h: -h[0])
    out = []
    for _, aid in hits:                                # a name inside a longer hit's name is that person, not another
        out.append(aid)
    return out[:3]
