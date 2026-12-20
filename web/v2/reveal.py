"""v2 phase 5 · 5A.3 — two views of every person: what the PC knows, and what is true (plan v2 เฟส 5 5A.3 ·
แผน NPC มาตรฐาน 12).

    data/npc/reveal.json            the default state of each kind of field: open · learn · secret · author
    Actors/<id>/identity.json       `reveal`: {field: state} overrides for this person · `alias`: how a stranger is
                                    called before their name is known (else their role)
    Actors/<id>/known_by_pc.json    {"fields": {field: {"v": what the PC believes, "turn", "true": bool}}}

The PC learns a field when the story tells it in the PC's presence — the Auditor's `reveal` label, set by the machine.
The PC can believe something false (a fake name): `v` differs from the truth and the player's screen shows the lie
until the truth is revealed. The Narrator gets everything plus "do not reveal" marks; the player's screen gets only
what the PC knows; the author's screen everything.
"""
import json
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc"


def table() -> dict:
    return json.loads((DATA / "reveal.json").read_text(encoding="utf-8"))


def state_of(card: dict, field: str) -> str:
    t = table()
    return ((card or {}).get("reveal") or {}).get(field) or t["fields"].get(field) or t["default"]


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "known_by_pc.json"


def known(db, aid) -> dict:
    return dict((read(_fp(db, aid), {}) or {}).get("fields") or {})


def learn(db, aid: str, field: str, v: str, turn: int, truth=None) -> dict:
    k = known(db, aid)
    k[field] = {"v": v, "turn": int(turn), "true": truth is None or str(v) == str(truth)}
    write(_fp(db, aid), {"fields": k})
    return k[field]


# W10 (10-10, real save) · the PC's own mother was a stranger with no name: /ความสัมพันธ์ wrote rel/pc.json "ครอบครัว"
# but nothing wrote known_by_pc, so name/about/home stayed `learn`. Someone the author tied to the PC with a label is
# someone the PC already knows — DERIVED on read (memory spine_day_derive), never written: old saves heal at once.
KNOWN_BY_LABEL = {"name"}                                  # any label → the PC knows their name
CLOSE_LABELS = {"ครอบครัว": {"about", "home"}, "คู่ครอง": {"about", "home"}}   # family / partner → their story and home too


def known_by_label(save, aid: str) -> set:
    rel = read(Path(save.db) / "Actors" / aid / "rel" / "pc.json", {}) or {}
    lab = str(rel.get("label") or "").strip()
    from . import rel as REL                           # GROW B · a heart with `close` (คนรัก · คู่หมั้น …) opens the same
    h = REL.heart_of(rel, save.db)
    close = (REL.heart_row(save.db, h["id"]) or {}).get("close") if h else False
    if not (lab or h):
        return set()
    return KNOWN_BY_LABEL | CLOSE_LABELS.get(lab, set()) | ({"about", "home"} if close else set())


def pc_knows(save, aid: str, field: str) -> bool:
    """open fields are known on sight; learn needs a reveal or a relation label (W10); secret needs a reveal; author never."""
    st = state_of(save.actors.get(aid) or {}, field)
    if st == "open":
        return True
    if st == "author":
        return False
    if st == "learn" and field in known_by_label(save, aid):
        return True
    return field in known(save.db, aid)


def pc_name(save, aid: str):
    """What the PC calls this person: the name they believe (true or not), else None (a stranger)."""
    if aid == PC:
        return save.name(PC)
    if pc_knows(save, aid, "name"):
        k = known(save.db, aid).get("name")
        return (k or {}).get("v") or save.name(aid)
    return None


def alias(save, aid: str) -> str:
    c = save.actors.get(aid) or {}
    return c.get("alias") or c.get("role") or "คนแปลกหน้า"


def strangers(save) -> dict:
    """{id: alias} — everyone whose name the PC has not learned."""
    return {a: alias(save, a) for a in save.npcs() if pc_name(save, a) is None}


def proper_nouns(save) -> list:
    """12-19 MASKWORD · names of places / planet regions / sites the prompt may carry — shielded in mask() so a stranger's
    name inside one is left whole (PLANET P7 live: city "อลิซาเอลา" + stranger "ลิซ" → "อช่างตีเหล็กสาวาเอลา"; Thai has no
    word spaces, so the shield is the only safe boundary). Cached on the save object for one build; never raises."""
    try:
        here = save.where(PC)
    except Exception:
        here = None
    hit = getattr(save, "_rv_proper", None)
    if hit is not None and hit[0] == (here, len(getattr(save, "places", None) or {})):
        return hit[1]
    out = []
    try:
        out += [p.get("name") for p in (getattr(save, "places", None) or {}).values() if isinstance(p, dict)]
    except Exception:
        pass
    try:
        from .cosmos import planet as _P
        gr = _P._ground_of(save, here) if here else None
        if gr:
            pid = gr[0]
            out += list((_P.site_names(save.db, pid) or {}).values())
            out += [g.get("name") for g in ((_P.summary(save.db, pid) or {}).get("regions") or [])]
    except Exception:
        pass
    out = [n for n in out if isinstance(n, str) and len(n) >= 2]
    try:
        save._rv_proper = ((here, len(getattr(save, "places", None) or {})), out)
    except Exception:
        pass
    return out


def mask(save, text: str, strange: dict = None) -> str:
    """The Narrator never receives a stranger's real name (5B run e: the Auditor's beats named strangers in 18/20
    turns, the card said "do not use it", the prose used it anyway — a name it never sees it cannot write).
    Names the PC knows are shielded first, so a stranger's name inside a longer known name is left whole."""
    strange = strangers(save) if strange is None else strange
    if not text or not strange:
        return text
    shield = {}
    keep = [save.name(a) for a in save.actors if a not in strange] + proper_nouns(save)
    for nm in sorted(set(keep), key=lambda n: -len(n)):
        if len(nm) >= 2 and nm in text and not any(nm == save.name(a) for a in strange):
            key = f"\x00{len(shield)}\x00"
            shield[key] = nm
            text = text.replace(nm, key)
    for a in sorted(strange, key=lambda a: -len(save.name(a))):
        nm = save.name(a)
        if len(nm) >= 2:
            text = text.replace(nm, strange[a])
    for key, nm in shield.items():
        text = text.replace(key, nm)
    return text


def said_aloud(save, cast: list, present: list) -> list:
    """Strangers here whose real name is in a line someone in the cast says this turn — the PC hears it, so the PC
    learns it (5B run f: "พี่ลิซ" from the boy, "ลิซครับ" from her — no reveal label either time)."""
    here = set(present) | {c.get("id") for c in cast if c.get("id")}
    gists = " ".join(str(x.get("gist") or "") for c in cast
                     for x in ([c["say"]] if isinstance(c.get("say"), dict) else c.get("say") or []))
    return [a for a in save.npcs() if a in here and pc_name(save, a) is None and len(save.name(a)) >= 2
            and save.name(a) in gists]


def narrator_tags(save, aid: str) -> list:
    """The marks the Narrator's card carries: how to call someone whose name the PC has not learned · a false name
    the PC believes · fields it must not reveal yet."""
    if aid == PC:
        return []
    c = save.actors.get(aid) or {}
    out = []
    nm = pc_name(save, aid)
    if nm is None:
        out.append(f"PC ยังไม่รู้ชื่อ — ในบทเรียกตามบทบาท/ลักษณะ (\"{alias(save, aid)}\") ห้ามตั้งชื่อให้เอง")
    elif nm != save.name(aid):
        out.append(f"PC รู้จักในชื่อ \"{nm}\" (ไม่ใช่ชื่อจริง) — ในบทใช้ \"{nm}\"")
    hide = [f for f in ("about", "home") if c.get(f) and not pc_knows(save, aid, f)]
    if hide:
        out.append("ห้ามเผย: " + ", ".join(hide))
    return out


def player_view(save, aid: str) -> dict:
    """The player's screen: each field the PC knows, with what the PC believes."""
    c = save.actors.get(aid) or {}
    out = {}
    for f in ("name", "role", "age", "about", "home"):
        if c.get(f) is None:
            continue
        if not pc_knows(save, aid, f):
            continue
        k = known(save.db, aid).get(f)
        out[f] = (k or {}).get("v") if k else c.get(f)
        if f == "age" and not k:                  # seen, not told: a rough age, never the number on the card
            try:
                a = int(c["age"])
                out[f] = f"ราว {a // 10 * 10} ต้น ๆ" if a % 10 < 4 else f"ราว {a // 10 * 10} ปลาย ๆ" if a % 10 >= 7 else f"ราว {a // 10 * 10} กลาง ๆ"
            except (TypeError, ValueError):
                pass
    if "name" not in out:
        out["called"] = alias(save, aid)
    return out


def prose_name(save, aid: str) -> str:
    """10-14 NAME · what the prose calls a person after they are introduced: the card's `short` (the Wingman sets it ·
    a nickname, a rank) · else the first word of the name ("เรนะ วาร์คเนอร์" → "เรนะ") · else the name. A short name two
    people share stays full for both (the reader must still tell them apart)."""
    c = save.actors.get(aid) or {}
    nm = str(c.get("name") or aid)
    sh = str(c.get("short") or "").strip()
    if not sh:
        first = nm.split(" ")[0]
        sh = first if " " in nm and len(first) >= 2 else nm
    if sh != nm:
        others = [b for b in save.actors if b != aid]
        if any(str((save.actors[b] or {}).get("short") or str(save.actors[b].get("name") or b).split(" ")[0]) == sh for b in others):
            return nm
    return sh


def shorten(save, text: str, strange: dict = None) -> str:
    """10-14 NAME · every full name of a person the PC knows → their prose name, in the per-turn blocks (the card keeps
    the full name once). Real (ไซไฟแฟนตาซี 3): 13 full names a turn in what the Narrator read → "เรนะ วาร์คเนอร์" in
    24 of 26 turns' prose; the save played before 10-13 (fewer such blocks): 0 of 47."""
    if not text:
        return text
    strange = strangers(save) if strange is None else strange
    for a in sorted((a for a in save.actors if a not in strange), key=lambda a: -len(save.name(a))):
        nm, sh = save.name(a), prose_name(save, a)
        if sh != nm and len(nm) >= 2 and nm in text:
            text = text.replace(nm, sh)
    return text
