"""v2 · SHAREKIT ③ — one character as a .ppcard file that fits ANY world (12-05 · เคาะ Q3 · Q17).

เจ้านาย: "แชร์ตัวละคร โดยจะแชร์เป็นการ์ดที่ไม่มีพื้นหลังเกี่ยวกับโลกนั้น ก็คือเป็นการ์ดที่สามารถนำไปใช้ได้กับทุกโลก".
What a card carries = the AUTHOR's layer of the person (clone.author_files: the frozen start + the author edits — never what
play moved, the same rule /โคลน copies by), minus everything tied to the world it came from, cut by code (Q17):
  kept     identity (sex · age · race · role · about …) · looks · persona · speech · skills · body · goals · special marks ·
           unlocks · wardrobe · the adult layer (intim, only when the source save is mature) · the picture (portrait.py)
  cut      identity.home / job / id / tier (+ the PC's money and bag) · routine · items · rel/ (people of that world) ·
           known_by_pc · map_known · every live file (state · emo · tally · grow · where)
A name of a place or a faction left inside free text is NOT rewritten here: the Wingman on the receiving side reads the
card and proposes a home, a job and a routine for the new world, and asks before it writes (Q8 · ④ importer).

File: a zip named .ppcard — manifest.json {format 1, kind "card", role, name, mature, files} · card.json {"files": {…}} ·
portrait.<ext> when there is one.
"""
import io
import json
import zipfile
from datetime import datetime
from pathlib import Path

FORMAT = 1
EXT = ".ppcard"
KEEP = ("identity", "looks", "persona", "speech", "skills", "body", "goals", "special_marks", "unlocks", "wardrobe", "intim")
ID_CUT = ("id", "tier", "home", "job", "money", "bag", "short")
MAX_BYTES = 8 * 1024 * 1024


class CardError(ValueError):
    pass


def card_of(db, who: str) -> dict:
    """→ {"role", "name", "files": {name: data}} — the world-free card of `who`."""
    from . import clone as CL
    import web.app as A
    db = Path(db)
    if not (db / "Actors" / who).is_dir():
        raise CardError("no-person")
    src = CL.author_files(db, who)
    mature = bool((A.load_json(db / "Meta.json") or {}).get("mature"))
    files = {}
    for k in KEEP:
        d = src.get(k)
        if not isinstance(d, dict):
            continue
        if k == "intim" and not mature:
            continue
        if k == "identity":
            d = {kk: v for kk, v in d.items() if kk not in ID_CUT}
        files[k] = d
    name = str((src.get("identity") or {}).get("name") or who)
    return {"role": "pc" if who == "pc" else "npc", "name": name, "files": files, "mature": "intim" in files}


def build(db, who: str) -> tuple:
    """→ (bytes, manifest, file name)."""
    from . import portrait as PT
    c = card_of(db, who)
    pic = PT.find(db, who)
    manifest = {"format": FORMAT, "app": "PulsarPrime", "kind": "card", "role": c["role"], "name": c["name"], "id": who,
                "mature": c["mature"], "files": sorted(c["files"]), "portrait": pic.suffix.lstrip(".") if pic else "",
                "created": datetime.now().isoformat(timespec="seconds")}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        z.writestr("card.json", json.dumps({"files": c["files"]}, ensure_ascii=False, indent=1))
        if pic:
            z.write(str(pic), "portrait" + pic.suffix)
    return buf.getvalue(), manifest, c["name"] + EXT


def read(data: bytes) -> dict:
    """A .ppcard → {"manifest", "files", "portrait": (ext, bytes) | None}. Raises CardError(code)."""
    from . import portrait as PT
    if len(data) > MAX_BYTES:
        raise CardError("too-big")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
        m = json.loads(z.read("manifest.json").decode("utf-8"))
        files = json.loads(z.read("card.json").decode("utf-8")).get("files")
    except Exception:
        raise CardError("not-a-card")
    if not isinstance(m, dict) or m.get("kind") != "card" or m.get("format") != FORMAT or not isinstance(files, dict):
        raise CardError("not-a-card")
    files = {k: v for k, v in files.items() if k in KEEP and isinstance(v, dict)}
    pic = None
    for n in z.namelist():
        if n.startswith("portrait.") and "/" not in n:
            b = z.read(n)
            ext = PT.kind_of(b)
            if ext and len(b) <= PT.MAX:
                pic = (ext, b)
            break
    return {"manifest": m, "files": files, "portrait": pic}
