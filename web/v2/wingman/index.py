"""WINGAGENT W1 (12-03) · the per-save index — the agent's map of a save (แผน §7: file → what it is for → keys → who
reads it · 2–4k chars · generated, never hand-kept).

    build(db)        {"schema", "made", "chars", "text", "actors", "files", "empty"} — computed from disk + the registry
                     (data/core/fields.json › card for a person's card fields · › files for the rest of a person's files)
    text(db)         the "text" part alone (what goes in the agent's fixed prefix in W2)
    write(db)        build + save to <db>/_Durable/wingman/index.json — ONLY when called (tools/spec_compile.py); nothing
                     calls it on a real save in W1

Readers of a World file are found in the code each time (a file under web/v2 that names the file) — a ruler that tracks
the code, not a list typed once. The adult card group (intim) is left out when the save is not mature: hidden from the
author, still known to the system (CARDSTANDARD 12-03).
"""
import json
import re
from datetime import datetime
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
V2 = ROOT / "web" / "v2"
REG_FP = V2 / "data" / "core" / "fields.json"
OUT = ("_Durable", "wingman", "index.json")
MAX_CHARS = 4000

# World / Plot / Schedule families: (glob under the save, what it is for, the token a reader names)
WORLD = (
    ("Meta.json", "ภาพรวมเรื่อง แนว โทน ภาษา โหมดผู้ใหญ่", "Meta.json"),
    ("World/places/*/place.json", "สถานที่ (ต้นไม้ห้องผ่าน parent)", "load_places"),
    ("World/routes.json", "เส้นทางระหว่างที่ a↔b", "routes.json"),
    ("World/opening.json", "ฉากเปิดเรื่อง", "opening.json"),
    ("World/canon/source.json", "แฟนฟิค: ต้นฉบับ จุดเริ่ม ตัวเอกรู้เนื้อเรื่องไหม (title start pc_knows=none|reader|own pc_knows_note au[])", "canon/source.json"),
    ("World/calendar.json", "ปฏิทิน สัปดาห์ เดือน วันเริ่ม", "calendar.json"),
    ("World/lore.json", "สมุดโลก (entries)", "lore.json"),
    ("World/secrets.json", "ความลับ + ใครรู้", "secrets.json"),
    ("World/races.json", "เผ่าพันธุ์", "races.json"),
    ("World/jobs.json", "อาชีพ", "jobs.json"),
    ("World/currency.json", "เงินตรา เศรษฐกิจ", "currency.json"),
    ("World/catalog/*.json", "ของขาย/ของใช้ตามหมวด", "catalog"),
    ("World/factions/*/faction.json", "ฝ่าย/องค์กร", "faction.json"),
    ("World/factions/*/standing.json", "ท่าทีระหว่างฝ่าย", "standing.json"),
    ("World/rules/*.json", "กฎโลก (law/travel/world…) ผ่าน rulebook", "rulebook"),
    ("World/plot/arcs.json", "พล็อต: เรื่องย่อ + อาร์ค", "arcs.json"),
    ("World/plot/beats/*.json", "พล็อต: บีตของแต่ละอาร์ค", "beats"),
    ("World/plot/state.json", "พล็อต: สถานะบีตตอนเล่น", "state.json"),
    ("Schedule/active/*.json", "นัด/เหตุการณ์ที่ตั้งเวลาไว้", "Schedule"),
)
LV = {"hard": "!", "soft": "~", "optional": ""}


def _read(fp: Path):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


@lru_cache(maxsize=1)
def _sources() -> tuple:
    out = []
    for fp in sorted(V2.rglob("*.py")):
        if ".bak" in fp.name or "__pycache__" in fp.parts or fp.parent.name == "tests":
            continue
        try:
            out.append((fp.relative_to(V2).as_posix(), fp.read_text(encoding="utf-8")))
        except Exception:
            pass
    return tuple(out)


def readers(token: str, limit: int = 3) -> list:
    """Files under web/v2 that name `token` (the wingman's own files and this one left out — they read everything)."""
    hits = [rel for rel, src in _sources()
            if token in src and not rel.startswith("wingman/") and rel != "refs.py"]
    return hits[:limit] + (["…"] if len(hits) > limit else [])


def _registry():
    reg = _read(REG_FP) or {}
    return reg.get("card", {}).get("groups", {}), reg.get("files", {})


def _get(obj, dotted: str):
    node = obj
    for p in dotted.split("."):
        if not isinstance(node, dict):
            return None
        node = node.get(p)
    return node


def _empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def build(db) -> dict:
    db = Path(db)
    meta = _read(db / "Meta.json") or {}
    mature = bool(meta.get("mature"))
    groups, files = _registry()
    if not mature:
        groups = {g: v for g, v in groups.items() if g != "intim"}
    lines = [f"[INDEX] {db.name} · engine {meta.get('engine', '?')} · ผู้ใหญ่ {'เปิด' if mature else 'ปิด'}"
             " · ! = ต้องมี (hard) · ~ = ควรมี (soft)"]

    # World / Plot / Schedule — only the families this save holds
    lines.append("[WORLD]")
    fam = []
    for pat, what, tok in WORLD:
        hit = sorted(db.glob(pat))
        if not hit:
            continue
        keys = set()
        for fp in hit[:40]:
            d = _read(fp)
            if isinstance(d, dict):
                keys |= {k for k in d if k not in ("schema", "_src")}
        n = f" ×{len(hit)}" if "*" in pat else ""
        rd = ",".join(readers(tok)) or "—"
        lines.append(f"{pat}{n} — {what} · keys {'·'.join(sorted(keys)[:10]) or '—'} · อ่านโดย {rd}")
        fam.append({"pat": pat, "n": len(hit), "keys": sorted(keys), "readers": readers(tok, limit=99)})

    # People
    actors = []
    adir = db / "Actors"
    for a in sorted(adir.iterdir()) if adir.is_dir() else []:
        ident = _read(a / "identity.json")
        if isinstance(ident, dict):
            actors.append({"id": a.name, "name": ident.get("name") or "",
                           "files": sorted(p.relative_to(a).as_posix() for p in a.rglob("*.json") if ".bak" not in p.name)})
    lines.append(f"[ACTORS] {len(actors)} คน: " + " · ".join(f"{x['id']}={x['name']}" for x in actors))
    lines.append("[CARD] Actors/<id>/<file> — หมวด: ช่อง (ตัวอ่าน)")
    for g, v in groups.items():
        cells = []
        for k, f in v["fields"].items():
            if f.get("planned") and not f.get("used_by"):
                continue
            if not mature and k == "faces.intimate":
                continue                            # the intimate face page: not shown to the author when mature is off
            rd = (f.get("used_by") or ["—"])[0].split(":")[0]
            cells.append(f"{k}{LV.get(f.get('level'), '')}({rd})")
        lines.append(f"{v.get('file')} — {v.get('th')}: " + " · ".join(cells))
    card_files = {v.get("file") for v in groups.values()}
    other = sorted(k for k in files if k not in card_files and (mature or not k.startswith(("intim", "lewd", "pose"))))
    held = {f for x in actors for f in x["files"]}
    held_k = {re.sub(r"^(\w+)/[^/]+\.json$", r"\1/<id>.json", f) for f in held}
    other = [k for k in other if k in held or k in held_k]
    if other:
        lines.append("[STATE] ไฟล์ระบบ/สถานะในตัวละคร (เขียนโดยเกม — แก้เมื่อผู้เขียนสั่งชัด): " + " · ".join(other))

    # What is empty — the completeness map (hard / soft only)
    empty = {}
    for x in actors:
        miss = []
        for g, v in groups.items():
            card = _read(adir / x["id"] / v.get("file", "")) or {}
            for k, f in v["fields"].items():
                if f.get("level") in ("hard", "soft") and _empty(_get(card, k)):
                    miss.append(f"{g}.{k}{LV[f['level']]}")
        if miss:
            empty[x["id"]] = miss
    if empty:
        lines.append("[EMPTY] " + " | ".join(f"{a}: {' '.join(m)}" for a, m in empty.items()))
    else:
        lines.append("[EMPTY] —")

    text = "\n".join(lines)
    if len(text) > MAX_CHARS:                       # trim the long lists, never a heading
        text = "\n".join(l if len(l) <= 400 else l[:397] + "…" for l in lines)
    return {"schema": "v2.0", "made": datetime.now().isoformat(timespec="seconds"), "chars": len(text),
            "text": text, "actors": actors, "files": fam, "empty": empty}


def text(db) -> str:
    return build(db)["text"]


def write(db) -> Path:
    from web.engine.storage import _atomic_write_json
    out = Path(db).joinpath(*OUT)
    out.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(out, build(db))
    return out
