"""v2 · SHAREKIT ③ — a character's picture (12-05 · เคาะ Q10: "รูปประจำการ์ด").

Where: PP_Page/portraits/<actor id>.<ext> — beside the cover, not inside Actors/<id>/: a reset-play rebuilds the save from
the copy frozen at ▶ and the author log replays only text (AUTHOR_EXTS), so a picture set after ▶ would vanish; the
reset path keeps PP_Page/portraits/ the way it keeps the cover (web.app._cover_take/_cover_put, W23). PP_Page/ rides in
every share already.
The page shrinks the picture before it sends it (a canvas, ≤ 1024 px — the Windows pack has no image library), so the
server only checks: a real PNG/JPEG/WebP by its first bytes, ≤ MAX bytes, a plain actor id. Nothing here reads a picture
with a model — that is the Wingman's (④).
"""
import base64
import re
from pathlib import Path

DIR = ("PP_Page", "portraits")
EXTS = ("png", "jpg", "webp")
MAX = 3 * 1024 * 1024
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_MIME = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


class PortraitError(ValueError):
    pass


def kind_of(data: bytes):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def folder(db) -> Path:
    return Path(db).joinpath(*DIR)


def find(db, who: str):
    """→ the picture's Path, or None."""
    if not _ID.match(who or ""):
        return None
    for ext in EXTS:
        fp = folder(db) / f"{who}.{ext}"
        if fp.is_file():
            return fp
    return None


def version(db, who: str) -> int:
    fp = find(db, who)
    try:
        return int(fp.stat().st_mtime) if fp else 0
    except OSError:
        return 0


def mime(fp: Path) -> str:
    return _MIME.get(fp.suffix.lstrip("."), "application/octet-stream")


def decode(data_url: str) -> bytes:
    """A data: URL (what the page's canvas gives) or bare base64 → bytes."""
    s = str(data_url or "")
    if s.startswith("data:"):
        s = s.split(",", 1)[1] if "," in s else ""
    try:
        return base64.b64decode(s, validate=False)
    except Exception:
        raise PortraitError("bad-image")


def put(db, who: str, data: bytes) -> str:
    """Write the picture (any older one of another type goes). → the ext. Raises PortraitError(code)."""
    if not _ID.match(who or ""):
        raise PortraitError("bad-who")
    if not (Path(db) / "Actors" / who).is_dir():
        raise PortraitError("no-person")
    if not data or len(data) > MAX:
        raise PortraitError("too-big" if data else "bad-image")
    ext = kind_of(data)
    if not ext:
        raise PortraitError("bad-image")
    d = folder(db)
    d.mkdir(parents=True, exist_ok=True)
    for e in EXTS:
        (d / f"{who}.{e}").unlink(missing_ok=True)
    tmp = d / f".{who}.{ext}.tmp"
    tmp.write_bytes(data)
    tmp.replace(d / f"{who}.{ext}")
    return ext


def drop(db, who: str) -> bool:
    fp = find(db, who)
    if fp:
        fp.unlink(missing_ok=True)
        return True
    return False


# SHAREKIT ④ · a picture that came with a card waits until its person exists (the cards are applied by the author):
# _Durable/wingman/pics/id_<id>.<ext> (a .ppcard: the id is known) · name_<sha1 of the name>.<ext> (a SillyTavern PNG:
# only the name is known until the Wingman builds the person). adopt() moves it in the first time the card is drawn.
def _stage_dir(db) -> Path:
    return Path(db) / "_Durable" / "wingman" / "pics"


def _name_key(name: str) -> str:
    import hashlib
    return "name_" + hashlib.sha1(str(name or "").strip().lower().encode("utf-8")).hexdigest()[:16]


def _stage(db, key: str, data: bytes) -> bool:
    ext = kind_of(data or b"")
    if not ext or len(data) > MAX:
        return False
    d = _stage_dir(db)
    d.mkdir(parents=True, exist_ok=True)
    for e in EXTS:
        (d / f"{key}.{e}").unlink(missing_ok=True)
    (d / f"{key}.{ext}").write_bytes(data)
    return True


def stage(db, who: str, data: bytes) -> bool:
    return bool(_ID.match(who or "")) and _stage(db, "id_" + who, data)


def stage_name(db, name: str, data: bytes) -> bool:
    return bool(str(name or "").strip()) and _stage(db, _name_key(name), data)


def stage_move(db, name: str, who: str) -> bool:
    """STCARD 12-31 · the picture that waits under the card's own name now waits for `who` (their name here may be written in another language)."""
    if not _ID.match(who or ""):
        return False
    for e in EXTS:
        fp = _stage_dir(db) / f"{_name_key(name)}.{e}"
        if fp.is_file():
            fp.replace(_stage_dir(db) / f"id_{who}.{e}")
            return True
    return False


def adopt(db, who: str) -> bool:
    """The person `who` has no picture yet and one is waiting for them (by id, else by their name) → it becomes theirs."""
    import json
    if not _ID.match(who or "") or find(db, who) or not (Path(db) / "Actors" / who).is_dir():
        return False
    d = _stage_dir(db)
    if not d.is_dir():
        return False
    keys = ["id_" + who]
    try:
        nm = json.loads((Path(db) / "Actors" / who / "identity.json").read_text(encoding="utf-8")).get("name")
        if nm:
            keys.append(_name_key(nm))
    except Exception:
        pass
    for k in keys:
        for e in EXTS:
            fp = d / f"{k}.{e}"
            if fp.is_file():
                folder(db).mkdir(parents=True, exist_ok=True)
                fp.replace(folder(db) / f"{who}.{e}")
                return True
    return False
