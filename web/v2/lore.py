"""v2 · the world book (แผนวิงแมนคุยได้ K3 · answers 8B's question C) — what the world IS in words: how magic works, its
history, gods, cultures, races (as text), creatures, legends, notable places, anything else. The engine computes with the
machine files (map, money, calendar…); the narrator reads THIS as text (K4).

    World/lore.json  {"schema": "v2.0", "entries": {<id>: {topic, title, text, by: author|wingman, core: bool}}}

One file, one key per entry ("entries.<id>") — so a Wingman card writes one entry, an undo puts one entry back, and the
author lock (src) stamps each entry on its own. It lives in World/ (author scope) — play never writes it (K4: the
Tagger/Auditor do not touch the world book; it belongs to the author).
"""
import json
import re
from pathlib import Path

FILE = "World/lore.json"
TOPICS = {   # id → (th, en) · the order the panel and the prompts list them in
    # BOOK BK2 (10-22) · society · org · people · tech added: the nine fantasy topics left 74 of มาสเตอร์เทมเมอร์2's
    # 142 entries in "other" (companies, an order and its ranks, TEK gear, the 2030 economy, named people)
    "magic":    ("กฎโลก · เวท", "World rules · magic"),
    "history":  ("ประวัติศาสตร์", "History"),
    "society":  ("สังคม · เศรษฐกิจ", "Society · economy"),
    "org":      ("องค์กร · กลุ่ม", "Organisations · groups"),
    "people":   ("บุคคลสำคัญ", "Notable people"),
    "tech":     ("เทคโนโลยี · อุปกรณ์", "Technology · equipment"),
    "culture":  ("วัฒนธรรม", "Culture"),
    "race":     ("เผ่าพันธุ์", "Races"),
    "creature": ("สัตว์ · สิ่งมีชีวิต", "Creatures"),
    "legend":   ("ตำนาน", "Legends"),
    "place":    ("สถานที่สำคัญ", "Notable places"),
    "religion": ("ศาสนา · เทพ", "Religion · gods"),
    "other":    ("อื่นๆ", "Other"),
}


def entries(db) -> dict:
    """{id: entry} in file order · a missing or broken file = {} (the world book is optional)."""
    fp = Path(db) / FILE
    try:
        d = json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else {}
    except Exception:
        return {}
    e = d.get("entries") if isinstance(d, dict) else None
    return {k: v for k, v in e.items() if isinstance(v, dict)} if isinstance(e, dict) else {}


def narr_entries(db) -> dict:
    """NR · R3 — what the Narrator may be sent: the book without any entry that names a race the world has not met
    (contact unknown/rumor — its title carries the race's name or id). The author's editor still sees all (entries)."""
    from . import races as RACES
    book = entries(db)
    gone = RACES.hidden(db)
    if not gone:
        return book
    tab = RACES.table(db)
    words = [w for r in gone for w in (r, str((tab.get(r) or {}).get("name") or "")) if len(w) >= 2]
    def names_it(e):
        ti = str(e.get("title") or "").strip()
        return any(w in ti or (len(ti) >= 2 and ti in w) for w in words)
    return {k: e for k, e in book.items() if not names_it(e)}


def counts(db) -> dict:
    """{topic: n} for every topic (0 included) — an unknown topic counts as other."""
    out = {t: 0 for t in TOPICS}
    for e in entries(db).values():
        t = e.get("topic")
        out[t if t in TOPICS else "other"] += 1
    return out


def topic_label(t, lang="th") -> str:
    th, en = TOPICS.get(t, TOPICS["other"])
    return th if lang == "th" else en


# ── K4 · the reader at play time ─────────────────────────────────────────────────────────────────────────
# Two layers, the way the cache wants them (prompt_cache_cost · recall freeze lessons):
#   core  → layer A (world_block): changes only when the author edits the book, so the prefix survives every turn.
#           A cap keeps a book full of "core" from swelling every turn's price; past it the gate says so (🟡).
#   scene → layer B: entries the scene touches (the place and the places it sits in · the people here and their races ·
#           a title the player wrote), "append, never drop" within one scene (recall.py's rule) — a new scene or a full
#           budget starts over. Turn/lore_keep.json rewinds with undo like Turn/recall_keep.json.
CORE_CAP = 2400                  # chars of core entries in layer A
SCENE_CAP = 4000                 # chars of scene entries in layer B
# K6 (real model, 10-09): the player asked "about the gods people here worship" — no entry's title is in that sentence,
# so none was sent and the narrator invented two gods in a world whose book holds twelve. A topic word the player uses
# brings that topic's entries (after the entries matched by name, so a full budget keeps the specific ones).
TRIGGERS = {
    "magic":    ("เวท", "มนตร์", "มนต์", "ร่าย", "magic", "spell"),
    "religion": ("เทพ", "ศาสนา", "วิหาร", "บูชา", "สวด", "ศาล", "god", "temple", "pray"),
    "history":  ("สงคราม", "อดีต", "ประวัติ", "war", "history"),
    "race":     ("เผ่า", "race"),
    "creature": ("สัตว์", "มังกร", "อสูร", "creature", "dragon", "monster", "beast"),
    "legend":   ("ตำนาน", "legend", "myth"),
    "culture":  ("ประเพณี", "เทศกาล", "ธรรมเนียม", "custom", "festival", "tradition"),
    "society":  ("สังคม", "เศรษฐกิจ", "การเมือง", "รัฐบาล", "society", "economy", "politic", "government"),     # BOOK BK2
    "org":      ("องค์กร", "บริษัท", "สมาคม", "กิลด์", "organization", "organisation", "company", "guild"),
    "tech":     ("เทคโนโลยี", "อุปกรณ์", "technology", "device", "gadget"),
}
KEEP_FILE = ("Turn", "lore_keep.json")


def _line(e) -> str:
    return f"- {e.get('title', '')}: {' '.join(str(e.get('text') or '').split())}"


def core_lines(db) -> tuple:
    """→ (lines that fit the cap, chars the core entries need in all)."""
    rows = [_line(e) for e in narr_entries(db).values() if e.get("core")]
    out, used = [], 0
    for ln in rows:
        if used + len(ln) > CORE_CAP:
            break
        out.append(ln); used += len(ln)
    return out, sum(len(x) for x in rows)


def core_block(db) -> str:
    lines, _ = core_lines(db)
    return ("[LORE CORE] (how this world works — true in every scene)\n" + "\n".join(lines)) if lines else ""


_THAI = re.compile(r"[\u0e00-\u0e7f]")
SHORT = 3                        # a Thai name this short is also a piece of other words


def _named(name: str, text: str) -> bool:
    """PLOTFIX 12-26 · is this name in the text. A short Thai one (กร · ฝน) counts only where it stands as its own word:
    nothing Thai before it, and after it nothing Thai or the front vowel of a new word (live: กร matched กระบี่ กรุงเทพ กระท่อม
    and the narrator got the island while the plane was still flying)."""
    if len(name) > SHORT or not _THAI.search(name):
        return name in text
    i = text.find(name)
    while i >= 0:
        a, b = text[i - 1:i], text[i + len(name):i + len(name) + 1]
        if not (a and _THAI.match(a)) and (not b or not _THAI.match(b) or b in "เแโใไ"):
            return True
        i = text.find(name, i + 1)
    return False


def hits(db, *, names=(), said="") -> list:
    """Ids of the non-core entries this scene touches: a name of the scene (place · people · race) in the entry's title
    or text, or the entry's title in what the player wrote. Book order."""
    names = [n for n in dict.fromkeys(str(x or "").strip() for x in names) if len(n) >= 2]
    said = str(said or "")
    low = said.lower()
    topics = {t for t, ws in TRIGGERS.items() if any(w in low for w in ws)}
    out, by_topic = [], []
    for eid, e in narr_entries(db).items():
        if e.get("core"):
            continue
        title, text = str(e.get("title") or ""), str(e.get("text") or "")
        if (len(title) >= 2 and title in said) or any(_named(n, title) or _named(n, text) for n in names):
            out.append(eid)
        elif e.get("topic") in topics:
            by_topic.append(eid)
    return out + by_topic


def keep(db, scene: str, found: list) -> tuple:
    """found = ids this turn → (ids to send, stats) · append, never drop, within one scene."""
    from . import scene as S
    fp = Path(db).joinpath(*KEEP_FILE)
    cur = S.read(fp, {}) or {}
    book = narr_entries(db)
    ids = [i for i in cur.get("ids") or [] if i in book] if cur.get("scene") == scene else []
    reset = cur.get("scene") != scene
    merged = ids + [i for i in found if i not in ids and i in book]
    size = lambda xs: sum(len(_line(book[i])) for i in xs)
    if size(merged) > SCENE_CAP:
        merged, reset = [i for i in found if i in book], True
        while merged and size(merged) > SCENE_CAP:
            merged.pop()
    if merged != (cur.get("ids") or []) or cur.get("scene") != scene:
        S.write(fp, {"scene": scene, "ids": merged})
    return merged, {"found": len(found), "sent": len(merged), "reset": reset, "chars": size(merged)}


def scene_block(db, ids) -> str:
    book = narr_entries(db)
    rows = [_line(book[i]) for i in ids if i in book]
    # K6 (real model): with the twelve gods in layer B the narrator still had a villager name "a god of fire" — say what
    # the block IS: canon, the names to use, nothing of the same kind made up beside it
    return ("[LORE] (the world book — canon for what this scene touches: use these names and facts; never invent another "
            "god, people, event or rule of the same kind beside them — a character who does not know says so)\n"
            + "\n".join(rows)) if rows else ""
