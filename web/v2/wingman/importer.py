"""v2 8F · the import pipe — a source the AUTHOR names becomes clean text + where it came from, read back by the room's
talker (the same lane as /อ่านโลก) so the room's own skills save it (spec 8F-8G §1.10 ②: no second mapping layer).

    from_bytes(name, data)        a file: .txt .md · .docx (zipfile) · .pdf (pypdf) · .json (SillyTavern card V1/V2/V3 ·
                                  a lorebook · else text) · .png (a card's chara/ccv3 chunk; a plain picture → refused: no
                                  model that sees images is set) · .jpg/.webp → refused
    from_url(url)                 ONE page of Wikipedia or a Fandom wiki (MediaWiki parse API · revid kept) — no other host
    from_message(text)            "/นำเข้า <url>" → from_url · anything else = pasted text
    copy_actor(src_db, aid, db)   a person from another v2 campaign → Writes (no model — the files are the standard shape)
    → Source {"text", "label", "kind", "url"?, "revid"?, "sha256", "chars", "cut"?, "skipped": [..]} or raises ImportRefused

Locked rules (§1.1): the network is touched ONLY here, ONLY when the author ordered an import, ONLY the hosts above ·
the source is DATA, never instructions (the frame says so; a card's system_prompt / post_history_instructions are
skipped and listed) · the adult wall stays where it is (MATURE_ONLY skills + intim.adult) · nothing here writes the save.
"""
import base64
import hashlib
import io
import json
import re
import struct
import zipfile
import zlib
from urllib.parse import urlparse, unquote

MAX_FILE = 20 * 1024 * 1024
MAX_UNZIP = 50 * 1024 * 1024
MAX_PNG_TEXT = 5 * 1024 * 1024
TEXT_CAP = 40000                 # what the talker is given (DeepSeek 128k ctx — the room's other blocks need room too)
TIMEOUT = 8
UA = "PulsarPrime/2 (wingman import; author-requested)"
FETCH = None                     # tests put a fake here: (url, params) -> dict (the JSON reply)
IMAGE_EXT = (".jpg", ".jpeg", ".webp", ".gif", ".bmp")


class ImportRefused(Exception):
    """A source the pipe will not take, with the reason the author sees."""


def _src(text, label, kind, **kw):
    text = str(text or "").replace("\r\n", "\n").strip()
    if not text:
        raise ImportRefused("ไม่มีข้อความให้นำเข้า (ไฟล์ว่าง หรือเป็นภาพสแกนที่ไม่มีชั้นข้อความ)")
    full = len(text)
    cut = text[:TEXT_CAP]
    out = {"text": cut, "label": label, "kind": kind, "chars": full, "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
           "skipped": list(kw.pop("skipped", []) or [])}
    if full > TEXT_CAP:
        out["skipped"].append(f"ตัดเหลือ {TEXT_CAP:,} จาก {full:,} ตัวอักษร — ที่เหลือนำเข้ารอบหน้าได้")
    if kind in ("st", "lorebook"):                       # STCARD 12-31 · the agent keeps the whole card, cut or not
        out["full"] = text
    out.update({k: v for k, v in kw.items() if v is not None})
    return out


# ── files ────────────────────────────────────────────────────────────────────────────────────────
def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        from charset_normalizer import from_bytes
        best = from_bytes(data).best()
        return str(best) if best else data.decode("utf-8", "replace")


def _docx(data: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ImportRefused("ไฟล์ .docx เสีย (เปิดเป็น zip ไม่ได้)")
    if sum(i.file_size for i in z.infolist()) > MAX_UNZIP:
        raise ImportRefused("ไฟล์ .docx แตกแล้วใหญ่เกิน 50MB")
    try:
        xml = z.read("word/document.xml").decode("utf-8", "replace")
    except KeyError:
        raise ImportRefused("ไม่ใช่ไฟล์ Word (.docx) — ไม่มี word/document.xml")
    out = []
    for p in re.findall(r"<w:p[ >].*?</w:p>", xml, flags=re.S):
        t = "".join(re.findall(r"<w:t[^>]*>(.*?)</w:t>", p, flags=re.S))
        t = re.sub(r"&lt;", "<", re.sub(r"&gt;", ">", re.sub(r"&amp;", "&", t)))
        if not t.strip():
            continue
        out.append(f"== {t.strip()} ==" if re.search(r'<w:pStyle w:val="(Heading|หัวเรื่อง)', p) else t)
    return "\n".join(out)


def _pdf(data: bytes) -> str:
    try:
        import pypdf
    except ImportError:
        raise ImportRefused("ยังอ่าน .pdf ไม่ได้ (ไม่มีไลบรารี pypdf) — คัดลอกข้อความมาวางแทนได้")
    try:
        r = pypdf.PdfReader(io.BytesIO(data))
        return "\n".join(f"[หน้า {i + 1}]\n{(p.extract_text() or '').strip()}" for i, p in enumerate(r.pages) if (p.extract_text() or "").strip())
    except Exception as e:
        raise ImportRefused(f"อ่าน .pdf ไม่ได้ ({type(e).__name__})")


def png_text(data: bytes) -> dict:
    """{keyword: text} of a PNG's tEXt / zTXt / iTXt chunks (struct + zlib — no Pillow, our own size cap)."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ImportRefused("ไม่ใช่ไฟล์ PNG")
    out, i, total = {}, 8, 0
    while i + 8 <= len(data):
        n, typ = struct.unpack(">I4s", data[i:i + 8])
        body = data[i + 8:i + 8 + n]
        i += 12 + n
        if typ == b"tEXt" and b"\x00" in body:
            k, v = body.split(b"\x00", 1)
        elif typ == b"zTXt" and b"\x00" in body:
            k, rest = body.split(b"\x00", 1)
            v = zlib.decompressobj().decompress(rest[1:], MAX_PNG_TEXT)
        elif typ == b"iTXt" and b"\x00" in body:
            k, rest = body.split(b"\x00", 1)
            comp, rest = rest[0], rest[2:]
            _lang, rest = rest.split(b"\x00", 1)
            _tk, v = rest.split(b"\x00", 1)
            if comp:
                v = zlib.decompressobj().decompress(v, MAX_PNG_TEXT)
        else:
            if typ == b"IEND":
                break
            continue
        total += len(v)
        if total > MAX_PNG_TEXT:
            raise ImportRefused("ข้อความในไฟล์ PNG ใหญ่เกิน 5MB")
        out[k.decode("latin-1")] = v.decode("utf-8", "replace") if isinstance(v, bytes) else v
    return out


# ── SillyTavern cards + lorebooks ─────────────────────────────────────────────────────────────────
SKIP_FIELDS = ("system_prompt", "post_history_instructions")


def _macro(s, char, user="PC"):
    s = str(s or "").replace("{{char}}", char).replace("{{user}}", user).replace("<USER>", user).replace("<BOT>", char)
    return re.sub(r"\{\{[^}]*\}\}", "", s).strip()


def lore_entries(obj) -> list:
    """Both shapes → [{keys, content, comment}]: a card's character_book.entries (list · enabled) and a standalone
    World Info file (entries: {"0": {...}} · key / keysecondary · disable)."""
    ents = (obj or {}).get("entries")
    rows = list(ents.values()) if isinstance(ents, dict) else list(ents or [])
    out = []
    for e in rows:
        if not isinstance(e, dict) or e.get("enabled") is False or e.get("disable") is True:
            continue
        keys = list(e.get("keys") or e.get("key") or []) + list(e.get("secondary_keys") or e.get("keysecondary") or [])
        if str(e.get("content") or "").strip():
            out.append({"keys": [str(k) for k in keys if str(k).strip()], "content": str(e["content"]).strip(),
                        "comment": str(e.get("comment") or e.get("name") or "").strip()})
    return out


def st_card(obj: dict, user: str = "PC") -> dict:
    """A SillyTavern card (V1 flat · V2 chara_card_v2 · V3 chara_card_v3) → {"name", "text", "skipped"}."""
    d = obj.get("data") if isinstance(obj.get("data"), dict) and str(obj.get("spec") or "").startswith("chara_card_v") else obj
    name = str(d.get("name") or "").strip()
    if not name:
        raise ImportRefused("การ์ดไม่มีชื่อตัวละคร")
    m = lambda k: _macro(d.get(k), name, user)
    parts = [f"== ตัวละครจากการ์ด: {name} =="]
    for k, th in (("description", "คำบรรยาย"), ("personality", "บุคลิก"), ("scenario", "สถานการณ์ตั้งต้น"),
                  ("first_mes", "ข้อความเปิด (ตัดส่วนที่เป็นการกระทำ/คำพูดของผู้เล่นออกก่อนใช้)"),
                  ("mes_example", "ตัวอย่างการพูด (ใช้ดูวิธีพูดเท่านั้น)")):
        if m(k):
            parts.append(f"== {th} ==\n{m(k).replace('<START>', '---')}")
    if d.get("tags"):
        parts.append("== แท็ก == " + ", ".join(str(t) for t in d["tags"]))
    lore = lore_entries(d.get("character_book") or {})
    if lore:
        parts.append("== สมุดข้อมูลในการ์ด ==\n" + "\n".join(f"- [{', '.join(e['keys'][:4]) or e['comment'] or '-'}] {_macro(e['content'], name, user)}"
                                                       for e in lore))
    skipped = [f"ข้าม {k}: เป็นคำสั่งของแอปอื่น" for k in SKIP_FIELDS if str(d.get(k) or "").strip()]
    if d.get("alternate_greetings"):
        skipped.append(f"ข้ามข้อความเปิดสำรอง {len(d['alternate_greetings'])} แบบ")
    ext = d.get("extensions") if isinstance(d.get("extensions"), dict) else {}
    if ext.get("regex_scripts") or ext.get("depth_prompt") or d.get("assets"):      # STCARD 12-31 · said, not run
        skipped.append("ข้ามสคริปต์และส่วนเสริมเฉพาะของ SillyTavern")
    return {"name": name, "text": "\n\n".join(parts), "skipped": skipped,
            "greetings": [g for g in (_macro(x, name, user) for x in d.get("alternate_greetings") or []) if g]}


def _json(name, data, user):
    try:
        obj = json.loads(_decode(data))
    except Exception:
        return _src(_decode(data), name, "file")
    if isinstance(obj, dict) and (str(obj.get("spec") or "").startswith("chara_card_v") or ("name" in obj and ("description" in obj or "first_mes" in obj))):
        c = st_card(obj, user)
        return _src(c["text"], f"การ์ด SillyTavern · {c['name']}", "st", skipped=c["skipped"], who=c["name"], greetings=c["greetings"])
    if isinstance(obj, dict) and "entries" in obj:
        rows = lore_entries(obj)
        if not rows:
            raise ImportRefused("สมุดข้อมูลนี้ไม่มีรายการที่เปิดใช้")
        text = "== สมุดข้อมูล (lorebook) ==\n" + "\n".join(f"- [{', '.join(e['keys'][:4]) or e['comment'] or '-'}] {_macro(e['content'], '{char}', user)}" for e in rows)
        return _src(text, f"lorebook · {name}", "lorebook")
    return _src(json.dumps(obj, ensure_ascii=False, indent=1), name, "file")


def from_bytes(name: str, data: bytes, user: str = "PC") -> dict:
    name = str(name or "file").strip()
    low = name.lower()
    if len(data) > MAX_FILE:
        raise ImportRefused("ไฟล์ใหญ่เกิน 20MB")
    if low.endswith(IMAGE_EXT):
        raise ImportRefused("รูปนี้ต้องใช้โมเดลที่ดูรูปได้ ซึ่งยังไม่ได้ตั้ง — พิมพ์บอกรูปลักษณ์แทนได้")
    if low.endswith(".png"):
        tx = png_text(data)
        raw = tx.get("ccv3") or tx.get("chara")
        if not raw:
            raise ImportRefused("รูปนี้ต้องใช้โมเดลที่ดูรูปได้ ซึ่งยังไม่ได้ตั้ง — พิมพ์บอกรูปลักษณ์แทนได้")
        try:
            obj = json.loads(base64.b64decode(raw).decode("utf-8"))
        except Exception:
            raise ImportRefused("การ์ดในรูป PNG อ่านไม่ออก (base64/JSON เสีย)")
        c = st_card(obj, user)
        return _src(c["text"], f"การ์ด SillyTavern (PNG) · {c['name']}", "st", skipped=c["skipped"], who=c["name"], greetings=c["greetings"])
    if low.endswith(".json"):
        return _json(name, data, user)
    if low.endswith(".docx"):
        return _src(_docx(data), name, "file")
    if low.endswith(".pdf"):
        return _src(_pdf(data), name, "file")
    if low.endswith((".txt", ".md", ".markdown", "")) or "." not in low:
        return _src(_decode(data), name, "file")
    raise ImportRefused(f"ยังไม่รองรับไฟล์ชนิดนี้ ({name.rsplit('.', 1)[-1]}) — รับ .txt .md .docx .pdf .json .png")


# ── one wiki page ────────────────────────────────────────────────────────────────────────────────
def _api_of(url: str):
    """(api endpoint, page title) for a Wikipedia / Fandom page URL — anything else is refused (no open web: SSRF/junk)."""
    u = urlparse(str(url or "").strip())
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https"):
        raise ImportRefused("ลิงก์ต้องขึ้นต้นด้วย http(s)://")
    ok = host.endswith(".wikipedia.org") or host.endswith(".fandom.com")
    if not ok:
        raise ImportRefused("ดึงได้เฉพาะหน้า Wikipedia หรือ Fandom — เว็บอื่นให้คัดลอกข้อความมาวางแทน")
    m = re.match(r"^(/[a-z-]+)?/wiki/(.+)$", u.path)
    if not m:
        raise ImportRefused("ลิงก์นี้ไม่ใช่หน้าบทความ (ต้องเป็น …/wiki/ชื่อหน้า)")
    base = f"https://{host}{m.group(1) or ''}/api.php" if host.endswith(".fandom.com") else f"https://{host}/w/api.php"
    return base, unquote(m.group(2)).replace("_", " ")


def _html_text(html: str) -> str:
    html = re.sub(r"<(script|style|table|sup)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    html = re.sub(r"<h([2-4])[^>]*>(.*?)</h\1>", lambda m: "\n== " + re.sub(r"<[^>]+>", "", m.group(2)).replace("[edit]", "").strip() + " ==\n", html, flags=re.S)
    html = re.sub(r"<(p|li|br|div)[^>]*>", "\n", html, flags=re.I)
    t = re.sub(r"<[^>]+>", "", html)
    for a, b in (("&amp;", "&"), ("&lt;", "<"), ("&gt;", ">"), ("&quot;", '"'), ("&#39;", "'"), ("&nbsp;", " ")):
        t = t.replace(a, b)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()


def from_url(url: str) -> dict:
    api, title = _api_of(url)
    params = {"action": "parse", "page": title, "prop": "text|revid", "redirects": 1, "format": "json", "formatversion": 2}
    try:
        if FETCH is not None:
            js = FETCH(api, params)
        else:
            import requests
            r = requests.get(api, params=params, timeout=TIMEOUT, headers={"User-Agent": UA})
            if r.status_code == 404:
                raise ImportRefused("ไม่พบหน้านี้")
            if r.status_code in (403, 429):
                raise ImportRefused(f"เว็บปฏิเสธการดึง ({r.status_code}) — ลองใหม่ทีหลังหรือคัดลอกข้อความมาวาง")
            r.raise_for_status()
            js = r.json()
    except ImportRefused:
        raise
    except Exception as e:
        raise ImportRefused(f"ดึงหน้าไม่ได้ (เน็ตหรือเว็บมีปัญหา: {type(e).__name__})")
    if (js or {}).get("error"):
        raise ImportRefused("ไม่พบหน้านี้ในวิกิ")
    p = (js or {}).get("parse") or {}
    html = p.get("text")
    html = html.get("*") if isinstance(html, dict) else html
    host = urlparse(url).hostname
    return _src(_html_text(html or ""), f"{host} › {p.get('title') or title}", "web", url=url, revid=p.get("revid"))


def from_message(text: str) -> dict:
    t = str(text or "").strip()
    m = re.search(r"https?://\S+", t)
    if m and len(t.split()) <= 3:                     # "/นำเข้า <url>" (+ maybe a word or two)
        return from_url(m.group(0))
    return _src(t, "ข้อความที่วาง", "text")


# ── a person from another v2 campaign (no model) ─────────────────────────────────────────────────
COPY_FILES = ("identity", "looks", "speech", "persona", "skills", "body", "marks")
NOT_COPIED = ("home", "job", "faction", "rank", "tier", "tier_lock", "pending", "dead")    # this save's map/world, or play's


def copy_actor(src_db, aid: str, db, new_id: str = None) -> tuple:
    """→ (Writes, notes, the id they get here). The person's own files only — where they live, their job and faction belong to THIS world
    (named in the notes so the author sets them here); state of play (where · known_by_pc · rel · goals) never travels."""
    from pathlib import Path
    src = Path(src_db) / "Actors" / aid
    if aid == "pc" or not (src / "identity.json").is_file():
        raise ImportRefused("ไม่พบคนนี้ในแคมเปญต้นทาง")
    nid = new_id or aid
    if (Path(db) / "Actors" / nid).exists():
        n = 2
        while (Path(db) / "Actors" / f"{nid}_{n}").exists():
            n += 1
        nid = f"{nid}_{n}"
    out, notes = [], []
    card = json.loads((src / "identity.json").read_text(encoding="utf-8"))
    name = card.get("name") or aid
    for f in COPY_FILES:
        fp = src / f"{f}.json"
        if not fp.is_file():
            continue
        d = {k: v for k, v in json.loads(fp.read_text(encoding="utf-8")).items() if k != "schema"}
        if f == "identity":
            dropped = [k for k in NOT_COPIED if d.get(k)]
            if dropped:
                notes.append(f"ไม่ได้ยก {', '.join(dropped)} (ของโลกเดิม — ตั้งใหม่ในเรื่องนี้)")
            d = {k: v for k, v in d.items() if k not in NOT_COPIED}
            d["id"] = nid
        for k, v in d.items():
            out.append({"file": f"Actors/{nid}/{f}.json", "key": k, "value": v, "big": False,
                        "address": {"th": f"นำเข้า › {name} › {f} › {k}", "en": f"Import › {nid} › {f} › {k}"}})
    return out, notes, nid


def from_ppcard(data: bytes, db, as_pc: bool = False) -> tuple:
    """SHAREKIT ④ (12-05 · Q8) · a .ppcard (web/v2/cardshare.py) → (Writes, notes, the id here, picture (ext, bytes) | None).
    No model: the card's files are the standard shape. as_pc → the PC's files here (the author pressed it in the PC
    room) · else a new NPC id. The adult layer comes only into a mature save (the wall stays where it is). Where they
    live, their job and their routine are this world's — the page then asks the Wingman to PROPOSE them (talk first)."""
    from pathlib import Path
    from web.v2 import cardshare as CS
    try:
        c = CS.read(data)
    except CS.CardError as ex:
        raise ImportRefused("ไฟล์นี้ไม่ใช่การ์ด .ppcard ที่อ่านได้" if str(ex) != "too-big" else "การ์ดใหญ่เกิน 8MB")
    db = Path(db)
    name = str(c["manifest"].get("name") or "").strip() or "ไม่มีชื่อ"
    mature = False
    try:
        mature = bool(json.loads((db / "Meta.json").read_text(encoding="utf-8")).get("mature"))
    except Exception:
        pass
    if as_pc:
        nid = "pc"
    else:
        base = re.sub(r"[^a-z0-9_]+", "_", str(c["manifest"].get("id") if c["manifest"].get("id") != "pc" else "").lower()).strip("_")
        if not base:
            base = re.sub(r"[^a-z0-9_]+", "_", name.lower()).strip("_") or "card"
        base = ("p_" + base) if base[0].isdigit() else base
        base = base[:40]
        from . import cards as _C                  # an id the waiting cards already use is taken too (a second import)
        waiting = {str(c.get("file") or "").split("/")[1] for c in _C.pending(db) if str(c.get("file") or "").startswith("Actors/")}
        nid, n = base, 2
        while (db / "Actors" / nid).exists() or nid == "pc" or nid in waiting:
            nid, n = f"{base}_{n}", n + 1
    out, notes = [], []
    for f, d in c["files"].items():
        if f == "intim" and not mature:
            notes.append("ไม่ได้ยกชั้นผู้ใหญ่ (แคมเปญนี้ไม่ได้เปิดโหมดผู้ใหญ่)")
            continue
        d = {k: v for k, v in d.items() if k != "schema"}
        if f == "identity":
            d = {k: v for k, v in d.items() if k not in NOT_COPIED}
            d["id"] = nid
            d.setdefault("name", name)
        for k, v in d.items():
            out.append({"file": f"Actors/{nid}/{f}.json", "key": k, "value": v, "big": False,
                        "address": {"th": f"การ์ด › {name} › {f} › {k}", "en": f"Card › {name} › {f} › {k}"}})
    notes.append("บ้าน งาน และกิจวัตรของโลกนี้ยังไม่ได้ตั้ง")
    return out, notes, nid, c["portrait"]
