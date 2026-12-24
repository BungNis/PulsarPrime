"""PCSWAP 12-24 · move the "PC badge" to an NPC (เจ้านาย: "เอาป้าย PC ออกแล้วสลับไปให้ NPC ที่อยากเล่นแทน").

The player character is whoever lives in Actors/pc, so the badge moves by renaming ids: the NPC becomes `pc`, the old
PC gets an id of their own. Every pointer follows the PERSON (secrets, appointments, owners, plot roles, feelings);
the opening scene stays the old PC's and the card says it must be rewritten. No model, no cost.

    check(db, who)                 (npc id | None, why not)          only a save reset to its start can swap
    swap(root, who, old_id)        rename in one folder → info       the way back is the same call: swap(root, X, N)
    propose(db, who, old_id, run)  the one card (cards.pending) | an error text
    confirm(db, card) · undo(db, row)   one author-log row each (`pcswap` = {"who", "old"}) · Start/ is dropped, so the
                                   next ▶ freezes the new cast
    ids_moved(rows, seq)           True = ids were renamed after that row: its `before` names other people now

Actors/<id>/pcswap.json holds what only one side of the badge has:
  on a former PC   known_by (what they knew of each person: Actors/*/known_by_pc.json) · mirrored (feelings made here)
  on a PC who was an NPC   npc: true (going back needs no mirrored feelings)
"""
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

from .scene import PC, SCHEMA

SIDE = "pcswap.json"
KB = "known_by_pc.json"
# keys whose value is a word, a place or a thing — never a person, even when it reads like somebody's id
NOT_PEOPLE = {"kind", "type", "place", "home", "parent", "faction", "job", "race", "sex", "tags", "item", "k", "skill", "src",
              "source", "state", "name", "short", "alias", "text", "label", "region", "seed_key", "skills", "items", "places",
              "marks", "unlocks", "beats", "plans", "workplace", "title", "tier", "words"}
SAME_LABELS = {"ครอบครัว", "คู่ครอง", "เพื่อน", "เพื่อนร่วมงาน", "ศัตรู"}          # the same word seen from both sides
FLIP = {"เจ้านาย": "ลูกน้อง", "ลูกน้อง": "เจ้านาย"}
_PATH = re.compile(r"(?<![A-Za-z0-9_])(Actors|rel|intim)/([a-z0-9_]{1,40})(?=[/.])")


def _j(fp):
    try:
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _w(fp, d):
    from web.engine.storage import _atomic_write_json
    Path(fp).parent.mkdir(parents=True, exist_ok=True)        # atomic: a live file may share its bytes with Start/
    _atomic_write_json(Path(fp), d)


def _people(root) -> list:
    a = Path(root) / "Actors"
    return sorted(d.name for d in a.iterdir() if (d / "identity.json").is_file()) if a.is_dir() else []


# ── the rename ───────────────────────────────────────────────────────────────────────────────────
def _str(s: str, m: dict) -> str:
    if s in m:
        return m[s]
    if len(s) > 200 or " " in s:
        return s
    s = _PATH.sub(lambda g: f"{g[1]}/{m.get(g[2], g[2])}", s)
    head, sep, tail = s.rpartition(":")                       # "KEY:pc" · "npc:gus"
    return head + sep + m[tail] if sep and tail in m and re.fullmatch(r"\w+", head) else s


def _knows(k: dict, m: dict) -> dict:
    """A schedule card's `knows`: `pc` is a flag (the player knows), `chars` a list. Each side keeps what it knew."""
    new = next(a for a, b in m.items() if b == PC)
    chars = [c for c in k.get("chars") or []] if isinstance(k.get("chars"), list) else []
    out = [m.get(c, c) for c in chars]
    if k.get("pc") and PC not in chars:
        out.append(m[PC])
    return {**k, "pc": new in chars, "chars": out}


def _walk(x, m, key=""):
    if isinstance(x, dict):
        if key == "knows" and "pc" in x:
            return _knows(x, m)
        keep = key in NOT_PEOPLE
        return {(k if keep else _str(k, m)): _walk(v, m, k) for k, v in x.items()}
    if isinstance(x, list):
        return [_walk(v, m, key) for v in x]
    if isinstance(x, str) and key not in NOT_PEOPLE and key != "role":     # role: a text on a card (a beat's is a table)
        return _str(x, m)
    return x


def _dotted(k: str, m: dict) -> str:
    return ".".join(m.get(p, p) for p in k.split("."))


def _files(root):
    for top in ("Actors", "World", "Schedule"):
        for fp in sorted((root / top).rglob("*.json*")) if (root / top).is_dir() else []:
            rel = fp.relative_to(root).as_posix()
            if fp.suffix in (".json", ".jsonl") and not rel.startswith(("World/catalog/", "World/cosmos/", "World/rules/")):
                yield rel, fp


def _rename(root: Path, m: dict):
    from web.engine.storage import save_text
    for rel, fp in _files(root):
        try:
            txt = fp.read_text(encoding="utf-8")
            if fp.suffix == ".jsonl":
                rows = [json.loads(l) for l in txt.splitlines() if l.strip()]
                new = [_walk(r, m) for r in rows]
                if new != rows:
                    save_text(fp, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in new))
                continue
            d = json.loads(txt)
        except ValueError:
            continue                                          # unreadable before the swap: left as it is
        if rel == "World/opening.json":                       # the scene is the old PC's: whoever stood in it with them
            new = {**d, "who": [m[PC] if m.get(w) == PC else w for w in d["who"]]} if isinstance(d.get("who"), list) else d
        elif rel == "World/fills.json" and isinstance(d.get("slots"), dict):
            new = {**d, "slots": {".".join([m.get(k.split(".")[0], k.split(".")[0]), *k.split(".")[1:]]): v
                                  for k, v in d["slots"].items()}}
        else:
            new = _walk(d, m)
        if new != d:
            _w(fp, new)
    ids = {a: f"__swap_{i}" for i, a in enumerate(m)}         # two steps: the ids trade places
    back = {t: m[a] for a, t in ids.items()}
    actors = root / "Actors"
    for step in (ids, back):
        spots = [d / s for d in actors.iterdir() for s in ("rel", "intim")] + [root / "PP_Page" / "portraits", actors]
        for d in spots:                                       # the folders themselves last: the paths above name them
            for p in sorted(d.iterdir()) if d.is_dir() else []:
                stem, dot, ext = p.name.partition(".")
                if stem in step:
                    p.rename(p.with_name(step[stem] + dot + ext))


# ── what only the badge holder has ───────────────────────────────────────────────────────────────
def _mirror(root, a, b) -> dict:
    """What b feels for a, read the other way round (owner: the old PC starts with the same feelings). {} = strangers."""
    from . import intim as IN, rel as REL
    r = _j(root / "Actors" / b / "rel" / f"{a}.json")
    if not isinstance(r.get("axes"), dict):
        return {}
    lab = str(r.get("label") or "").strip()
    out = {"schema": SCHEMA, "axes": dict(r["axes"]), "label": lab if lab in SAME_LABELS else FLIP.get(lab, "")}
    if "like_base" in r:
        out["like_base"] = r["like_base"]
    h = r.get("heart")
    if isinstance(h, dict) and h.get("id") and (not (REL.heart_row(root, h["id"]) or {}).get("mature") or all(
            IN.adult_card(_j(root / "Actors" / x / "identity.json"), None, root) for x in (a, b))):
        out["heart"] = {k: v for k, v in h.items() if k != "turn"}
    return out


def _known_seed(root) -> dict:
    """{person: known_by_pc} for whoever the new PC already has feelings for: they know the name."""
    out = {}
    for a in _people(root):
        if a != PC and ((root / "Actors" / PC / "rel" / f"{a}.json").is_file() or (root / "Actors" / a / "rel" / "pc.json").is_file()):
            n = _j(root / "Actors" / a / "identity.json").get("name")
            if n:
                out[a] = {"schema": SCHEMA, "fields": {"name": {"v": n, "turn": 0, "true": True}}}
    return out


def _map_seed(root) -> dict:
    """The places an NPC knew by living there: home, routine, places they own, the opening — and what those lie in."""
    from . import atlas
    pl = atlas.load_places(root)
    me = root / "Actors" / PC
    got = [_j(me / "identity.json").get("home"), _j(root / "World" / "opening.json").get("place")]
    ro = _j(me / "routine.json").get("places")
    got += list(ro.values()) if isinstance(ro, dict) else []
    got += [p for p, c in pl.items() if isinstance(c.get("owner"), dict) and c["owner"].get("actual") == PC]
    out = {}
    for p in got:
        while isinstance(p, str) and p in pl and p not in out:
            out[p] = {"how": "been", "t_min": 0}
            p = pl[p].get("parent")
    return {"schema": SCHEMA, "places": out, "routes": []}


def _leave(root):
    """Before the rename: put away what belongs to the badge for the person who gives it up."""
    me = root / "Actors" / PC
    was_npc = _j(me / SIDE).get("npc")
    seed = _known_seed(root)
    kb = {}
    for a in _people(root):
        fp = root / "Actors" / a / KB
        if fp.is_file():
            if _j(fp) != seed.get(a) or not was_npc:
                kb[a] = _j(fp)
            fp.unlink()
    if was_npc and _j(me / "map_known.json") == _map_seed(root):
        (me / "map_known.json").unlink(missing_ok=True)
    made = []
    if not was_npc:
        for a in _people(root):
            fp = me / "rel" / f"{a}.json"
            if a != PC and not fp.is_file() and (d := _mirror(root, PC, a)):
                _w(fp, d)
                made.append(a)
    if was_npc and not kb:
        (me / SIDE).unlink(missing_ok=True)
    else:
        _w(me / SIDE, {"schema": SCHEMA, "known_by": kb, "mirrored": made, **({"npc": True} if was_npc else {})})


def _enter(root, fog: bool):
    """After the rename: the new holder gets what a PC has."""
    me = root / "Actors" / PC
    side = _j(me / SIDE)
    first = not side or side.get("npc")                       # an NPC by birth, not the original PC coming back
    kb = {**(_known_seed(root) if first else {}), **(side.get("known_by") or {})}
    for a, d in kb.items():
        if (root / "Actors" / a / "identity.json").is_file():
            _w(root / "Actors" / a / KB, d)
    for a in side.get("mirrored") or []:
        fp = me / "rel" / f"{a}.json"
        if fp.is_file() and _j(fp) == _mirror(root, PC, a):
            fp.unlink()
    if (me / "rel").is_dir() and not any((me / "rel").iterdir()):
        (me / "rel").rmdir()
    if first:
        _w(me / SIDE, {"schema": SCHEMA, "npc": True})
        if fog and not (me / "map_known.json").is_file():     # no file = every place known: only where the old PC had no fog
            _w(me / "map_known.json", _map_seed(root))
    else:
        (me / SIDE).unlink(missing_ok=True)


def swap(root, who: str, old_id: str) -> dict:
    """`who` becomes the PC and the PC becomes `old_id`, in the folder `root`. The caller holds the author block."""
    root = Path(root)
    m = {PC: old_id, who: PC}
    fog = (root / "Actors" / PC / "map_known.json").is_file()
    _leave(root)
    _rename(root, m)
    _enter(root, fog)
    return m


def _durable(db, m: dict):
    """The Wingman's own notes that name people: who set a value · the fanfic draft and what waits · waiting cards."""
    w = Path(db) / "_Durable" / "wingman"
    src = _j(w / "src.json")
    if src:
        _w(w / "src.json", {_str(f, m): ({_dotted(k, m): v for k, v in t.items()} if isinstance(t, dict) else t) for f, t in src.items()})
    for n in ("canon_draft.json", "canon_later.json"):
        d = _j(w / n)
        if d:
            _w(w / n, _walk(d, m))
    c = _j(w / "canon.json")
    if isinstance(c.get("cast"), dict) and "pc" in c["cast"]:  # cast.pc = the original's person being played (a page name)
        page = _j(Path(db) / "Actors" / PC / "canon.json").get("page") or ""
        _w(w / "canon.json", {**c, "cast": {**c["cast"], "pc": page, **(
            {"answered": [m.get(a, a) for a in c["cast"]["answered"]]} if isinstance(c["cast"].get("answered"), list) else {})}})


# ── asking ───────────────────────────────────────────────────────────────────────────────────────
def _name(db, a) -> str:
    return str(_j(Path(db) / "Actors" / a / "identity.json").get("name") or a)


def _played(db) -> bool:
    import web.app as A
    return bool(A.all_logged_turns(Path(db)))


RESET_FIRST = "เซฟนี้เล่นไปแล้ว กดรีการเล่นก่อน แล้วค่อยสั่งย้ายป้าย PC อีกครั้ง"


def check(db, who: str):
    db, who = Path(db), str(who or "").strip()
    ids = _people(db)
    if PC not in ids:
        return None, "ยังไม่มีตัวละครหลักในเซฟนี้"
    hit = [a for a in ids if a == who] or [a for a in ids if who and who in (
        _name(db, a), str(_j(db / "Actors" / a / "identity.json").get("short") or ""))]
    if len(hit) != 1:
        return None, f"หาตัวละคร {who!r} ไม่เจอ หรือชื่อซ้ำกัน ให้ใช้ id จากรายชื่อตัวละคร"
    if hit[0] == PC:
        return None, "คนนี้เป็น PC อยู่แล้ว"
    if _played(db):
        return None, RESET_FIRST
    if (db / "Actors" / hit[0] / "dead.json").is_file():
        return None, f"{_name(db, hit[0])}ตายแล้วในเซฟนี้ เล่นเป็นคนนี้ไม่ได้"
    return hit[0], ""


def _old_id(db, want: str = "") -> str:
    """The id the old PC lives under from now on: the one they had before, else the asked one, else from their name."""
    import web.app as A
    taken = {d.name for d in (Path(db) / "Actors").iterdir() if d.is_dir()}
    slug = lambda s: re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:36]
    had, undone = "", {r.get("undo_of") for r in A.read_author_log(Path(db))}
    for r in A.read_author_log(Path(db)):
        if isinstance(r.get("pcswap"), dict) and r.get("undo_of") is None and r.get("seq") not in undone:
            had = r["pcswap"]["who"]                          # whoever holds the badge now was this id
    if had and had not in taken:
        return had
    ident = _j(Path(db) / "Actors" / PC / "identity.json")
    base = next((s for s in (slug(want), slug(ident.get("short")), slug(ident.get("name"))) if len(s) > 1 and s != PC), "former_pc")
    out, n = base, 2
    while out in taken or out == PC:
        out, n = f"{base}_{n}", n + 1
    return out


def propose(db, who: str, old_id: str, run: str):
    """→ (card, note) or (None, why not). The swap is rehearsed on a copy first: one whole turn must play."""
    from .wingman import cards as CARDS, rehearse as RH
    db = Path(db)
    aid, why = check(db, who)
    if not aid:
        return None, why
    old = _old_id(db, old_id)
    tmp = RH._copy(db)
    try:
        swap(tmp, aid, old)
        bad = RH.crash(tmp, [old])
        if bad and not RH._try(db, [], [aid], ""):            # it played before the swap and does not after it
            return None, f"ซ้อมเล่นหลังสลับแล้วเทิร์นล้ม ({bad['error']} · {bad['where']}) ยังไม่แตะเซฟ"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    new_n, old_n = _name(db, aid), _name(db, PC)
    ident = _j(db / "Actors" / PC / "identity.json")
    lack = [w for w, no in (("บ้าน", not ident.get("home")), ("กิจวัตร", not (db / "Actors" / PC / "routine.json").is_file())) if no]
    lab = lambda t, e: {"th": t, "en": e}
    items = [{"kind": "actor", "id": aid, "name": new_n, "label": lab("ขึ้นเป็น PC", "becomes the PC")},
             {"kind": "actor", "id": old, "name": old_n, "label": lab("กลายเป็น NPC", "becomes an NPC")},
             {"kind": "note", "id": "opening", "label": lab("ฉากเปิด", "Opening"), "name": f"ยังเป็นของ{old_n} ต้องเขียนใหม่ให้{new_n}ก่อนเริ่มเล่น"}]
    if lack:
        items.append({"kind": "note", "id": "lack", "label": lab("ยังขาด", "Missing"), "name": f"{old_n}ยังไม่มี" + "และ".join(lack)})
    others = [c["id"] for c in CARDS.pending(db) if not c.get("pcswap")]
    if others:
        items.append({"kind": "note", "id": "cards", "label": lab("การ์ดที่รออยู่", "Waiting cards"), "name": f"{len(others)} ใบจะถูกปิด เพราะทำไว้ก่อนสลับ"})
    import secrets
    title = lab(f"ย้ายป้าย PC: {old_n} → {new_n}", f"Move the PC badge: {old_n} → {new_n}")
    card = {"id": "c_" + secrets.token_hex(4), "run": run, "job": None, "skill": "agent", "room": "pc", "file": "Meta.json",
            "key": "_pcswap", "op": "edit", "before": None, "after": {"who": aid, "old": old}, "address": title, "big": True,
            "src_before": None, "status": "pending", "created": datetime.now().isoformat(timespec="seconds"),
            "pcswap": {"who": aid, "old": old},
            "bundle": {"id": "b_" + secrets.token_hex(4), "head": True, "kind": "edit", "title": title, "items": items, "gone": {}}}
    CARDS.drop(db, [c["id"] for c in CARDS.pending(db) if c.get("pcswap")])
    CARDS.add(db, [card])
    return card, " · ".join(f"{i['label']['th']}: {i['name']}" for i in items)


# ── writing ──────────────────────────────────────────────────────────────────────────────────────
def _write(db, who, old, op, extra) -> int:
    import web.app as A
    from .wingman import agent as AG, cards as CARDS, snapshot as SNAP
    db = Path(db)
    new_n, old_n = _name(db, who), _name(db, PC)
    with A.author_recording(db, op=op, by="author" if extra.get("undo_of") is not None else "wingman",
                            extra={**extra, "pcswap": {"who": who, "old": old}}):
        if _played(db):                                       # asked again inside the block: no turn can slip in between
            raise ValueError(RESET_FIRST)
        snap = SNAP.take(db, "pcswap")
        try:
            m = swap(db, who, old)
        except Exception:
            SNAP.restore(db, snap)
            raise
    _durable(db, m)
    shutil.rmtree(A.start_root(db), ignore_errors=True)       # frozen with the old PC: the next ▶ freezes the new cast
    (db / A.DURABLE_DIR / A.START_META).unlink(missing_ok=True)
    CARDS.drop(db, [c["id"] for c in CARDS.pending(db)])      # made for the old ids
    A.bump_plot_generation(db)
    say = f"ย้ายป้าย PC แล้ว: {new_n} (เดิม id {who}) เป็น pc · {old_n} เป็น NPC id {old} — id ในข้อความก่อนหน้านี้หมายถึงคนเดิมก่อนย้าย"
    AG._log(db, {"run": "swap_" + datetime.now().strftime("%H%M%S%f"), "at": datetime.now().isoformat(timespec="seconds"), "room": "all",
                 "kind": "reset", "swap": True, "message": "(ย้ายป้าย PC)", "answer": say, "tags": ["pc"], "cards": [],
                 "trace": [{"type": "answer", "text": say}], "sess": AG.current_session(db).get("id")})
    row = next((r for r in reversed(A.read_author_log(db)) if isinstance(r.get("pcswap"), dict)), {})
    return row.get("seq")


def confirm(db, card: dict) -> dict:
    from .wingman import apply as AP, cards as CARDS
    p = card["pcswap"]
    res = {"id": card["id"], "ok": False, "read_back_ok": False, "actual": None, "seq": None, "at": AP._hms(), "error": None}
    aid, why = check(db, p["who"])
    if not why and (Path(db) / "Actors" / p["old"]).exists():
        why = f"มีตัวละคร id {p['old']} แล้ว สั่งย้ายป้ายใหม่อีกครั้ง"
    if why:
        CARDS.update(db, [dict(card, status="failed", error=why)])
        return {**res, "error": why}
    try:
        seq = _write(db, aid, p["old"], "wingman.pc.agent", {"skill": "agent", "room": "pc", "confirmed_by": "author", "read_back_ok": True,
                                                             "cards": [card["id"]], "before": [], "run": card.get("run"), "rooms": ["pc"]})
    except ValueError as e:                                   # a turn began in between
        return {**res, "error": str(e)}
    good = _j(Path(db) / "Actors" / PC / "identity.json").get("id") == PC and (Path(db) / "Actors" / p["old"] / "identity.json").is_file()
    return {**res, "ok": good, "read_back_ok": good, "seq": seq, "error": None if good else "read_back_mismatch"}


def undo(db, row: dict) -> dict:
    """The badge back where it was — the same swap the other way; edits made since stay with their person."""
    from .wingman import apply as AP
    p = row["pcswap"]
    out = {"ok": False, "error": None, "seq": None, "undo_of": row["seq"], "read_back_ok": False, "results": [], "at": AP._hms()}
    if _played(db):
        return {**out, "error": RESET_FIRST}
    if not (Path(db) / "Actors" / p["old"] / "identity.json").is_file() or (Path(db) / "Actors" / p["who"]).exists():
        return {**out, "error": "ตัวละครที่เคยสลับไม่อยู่แล้ว ย้อนไม่ได้"}
    seq = _write(db, p["old"], p["who"], AP.UNDO_OP, {"skill": "agent", "room": "pc", "confirmed_by": "author", "undo_of": row["seq"],
                                                      "read_back_ok": True, "cards": list(row.get("cards") or []), "before": []})
    return {**out, "ok": True, "read_back_ok": True, "seq": seq}


def ids_moved(rows, seq) -> bool:
    at = {}
    for r in sorted(rows, key=lambda r: r.get("seq", 0)):
        p = r.get("pcswap")
        if r.get("seq", 0) > seq and isinstance(p, dict):
            m = {PC: p["old"], p["who"]: PC}
            at = {**{a: m.get(b, b) for a, b in at.items()}, **{a: b for a, b in m.items() if a not in at.values() and a not in at}}
    return any(a != b for a, b in at.items())
