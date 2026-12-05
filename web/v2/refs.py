"""v2 · RSET (10-13) — who points at what, and what has to go with a thing that goes.

เจ้านาย 10-13: "ทำให้วิงแมนลบเฉพาะส่วนได้ เช่น สั่งลบสตาร์อีเกิ้ล ส่วนที่เกี่ยวข้องก็จะหายหมด" — and the reset buttons
left a deleted person's secrets, story beats and ship rooms behind (W24). ONE place answers "what goes with it", for
every caller: the Wingman's /ลบ skill (cards), reset-character, reset-plot, and the sweep after an undo/rewind.

    index(db)                       [{kind, id, name}] — every thing the author can delete by name
    plan(db, targets)               {"writes": [Write], "gone": {kind: [id]}, "items": [{kind, id}]}
                                    targets = [(kind, id)] · the Writes are §2-shaped (file/key/value/address/big) and
                                    computed from disk — nothing is written here
    apply(db, writes)               write them now (the caller holds the author block — reset buttons · sweep)
    name_hits(db, names, skip=())   [{file, key, text}] — a gone thing's name still in free text (reported, never
                                    rewritten: the author decides · plan ❓1 ก.)
    remember_gone(db, gone) · sweep(db)
                                    _Durable/gone.json keeps what was removed; sweep() unlinks anything that points at a
                                    remembered id that does not exist again (an undo of an OLD card wrote a stale value
                                    back — the ship's owner came back as the deleted mother, 10-13)

Kinds and what goes with them (removed = the thing's own files · unlinked = the pointer only, the holder stays):
    place    removed: its rooms below (parent) · routes ending there        unlinked: home/where/routine/map_known of
             people (where → the nearest place that stays) · tags · opening.place · calendar/jobs/crimes place · beat role
    actor    removed: Actors/<id> (*.json) · secrets only they knew · their schedule cards · others' rel/ intim/ on them ·
             others' unlocks toward them (UNLK)
             unlinked: known_by · opening.who · place owner · beat role · crimes · knows.chars
    faction  removed: World/factions/<id>                                    unlinked: people's faction · place owner ·
             other factions' relations · law books · beat role
    lore · secret   removed: the entry
    arc      removed: the arc · World/plot/beats/<arc>.json · its beats' state · their pb_ schedule cards
    beat     removed: the beat · its state · its pb_ card                  unlinked: other beats' feeds
"pc" is never a target here — the main character is reset as a whole (reset-character) and a new one is "pc" again.
"""
import copy
import json
import re
from pathlib import Path

PC = "pc"
KINDS = ("place", "actor", "faction", "lore", "secret", "arc", "beat")
GONE = ("_Durable", "gone.json")
LABEL = {"place": ("สถานที่", "place"), "actor": ("ตัวละคร", "person"), "faction": ("ฝ่าย", "faction"),
         "lore": ("สมุดโลก", "world book"), "secret": ("ความลับ", "secret"), "arc": ("อาร์ค", "arc"),
         "beat": ("บีต", "beat")}
_ID = re.compile(r"[A-Za-z0-9_\-]{1,64}")
_TEXT_SCAN = ("World", "Actors", "Schedule")
_NAME_MIN = 2                      # a shorter name token would match everywhere


def _read(fp: Path):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def _rel(db: Path, fp: Path) -> str:
    return Path(fp).relative_to(db).as_posix()


# ── what exists ─────────────────────────────────────────────────────────────────────────────────────
def _places(db):
    from . import atlas
    return atlas.load_places(db)


def _actors(db) -> dict:
    """{id: identity} — a person exists while their identity.json does (scene.py reads them the same way)."""
    out, d = {}, Path(db) / "Actors"
    for a in sorted(d.iterdir()) if d.is_dir() else []:
        card = _read(a / "identity.json")
        if isinstance(card, dict):
            out[card.get("id") or a.name] = card
    return out


def _factions(db) -> dict:
    out, d = {}, Path(db) / "World" / "factions"
    for f in sorted(d.iterdir()) if d.is_dir() else []:
        c = _read(f / "faction.json")
        if isinstance(c, dict):
            out[c.get("id") or f.name] = c
    return out


def _lore(db) -> dict:
    e = (_read(Path(db) / "World" / "lore.json") or {}).get("entries")
    return e if isinstance(e, dict) else {}


def _secrets(db) -> list:
    s = (_read(Path(db) / "World" / "secrets.json") or {}).get("secrets")
    return [x for x in s if isinstance(x, dict)] if isinstance(s, list) else []


def _arcs(db) -> dict:
    a = (_read(Path(db) / "World" / "plot" / "arcs.json") or {}).get("arcs")
    return a if isinstance(a, dict) else {}


def _beats(db) -> dict:
    """{beat id: (arc id, beat)}"""
    out, d = {}, Path(db) / "World" / "plot" / "beats"
    for fp in sorted(d.glob("*.json")) if d.is_dir() else []:
        b = (_read(fp) or {}).get("beats")
        for bid, v in (b.items() if isinstance(b, dict) else []):
            if isinstance(v, dict):
                out[bid] = (fp.stem, v)
    return out


def exists(db, kind: str, tid: str) -> bool:
    db = Path(db)
    if kind == "place":
        return tid in _places(db)
    if kind == "actor":
        return tid in _actors(db)
    if kind == "faction":
        return tid in _factions(db)
    if kind == "lore":
        return tid in _lore(db)
    if kind == "secret":
        return any(s.get("id") == tid for s in _secrets(db))
    if kind == "arc":
        return tid in _arcs(db)
    if kind == "beat":
        return tid in _beats(db)
    return False


def index(db) -> list:
    """Everything deletable by name — what the /ลบ skill shows the model to pick from."""
    db = Path(db)
    out = []
    for pid, p in _places(db).items():
        out.append({"kind": "place", "id": pid, "name": p.get("name") or pid, "parent": p.get("parent")})
    for aid, c in _actors(db).items():
        if aid != PC:
            out.append({"kind": "actor", "id": aid, "name": c.get("name") or aid})
    for fid, c in _factions(db).items():
        out.append({"kind": "faction", "id": fid, "name": c.get("name") or fid})
    for lid, e in _lore(db).items():
        out.append({"kind": "lore", "id": lid, "name": (e or {}).get("title") or lid})
    for s in _secrets(db):
        out.append({"kind": "secret", "id": s.get("id"), "name": str(s.get("about") or "")[:80],
                    "known_by": s.get("known_by") or []})
    for aid, a in _arcs(db).items():
        out.append({"kind": "arc", "id": aid, "name": (a or {}).get("title") or aid})
    for bid, (arc, b) in _beats(db).items():
        out.append({"kind": "beat", "id": bid, "arc": arc, "name": str(b.get("what") or bid)[:80]})
    return out


def name_of(db, kind: str, tid: str) -> str:
    return next((x["name"] for x in index(db) if x["kind"] == kind and x["id"] == tid), tid)


# ── the overlay: every file the plan touches, loaded once, changed in memory, diffed into Writes ─────
class _Overlay:
    def __init__(self, db: Path):
        self.db = Path(db)
        self.orig, self.cur, self.dead = {}, {}, set()

    def get(self, rel: str):
        """The file as the plan leaves it so far (None = no such file / removed)."""
        if rel in self.dead:
            return None
        if rel not in self.cur:
            o = _read(self.db / rel)
            self.orig[rel] = copy.deepcopy(o)
            self.cur[rel] = o
        return self.cur[rel]

    def kill(self, rel: str):
        if (self.db / rel).is_file():
            self.get(rel)
            self.dead.add(rel)

    def files(self, pattern: str) -> list:
        return sorted(_rel(self.db, fp) for fp in self.db.glob(pattern) if fp.is_file() and ".bak" not in fp.name)

    def writes(self) -> list:
        out = []
        for rel in sorted(set(self.cur) | self.dead):
            if rel in self.dead:
                out.append((rel, "", None))
                continue
            old, new = self.orig.get(rel), self.cur.get(rel)
            if old != new and isinstance(old, dict) and isinstance(new, dict):
                d = _diff(old, new, "")
                out += [(rel, "", new)] if d is None else [(rel, k, v) for k, v in d]
        return out


def _diff(old: dict, new: dict, pre: str):
    """(dotted key, new value | None) for each change — as deep as dict keys go. A table with a key that has a dot in it
    cannot be addressed by a dotted key → None (the caller writes one level up). `_src` is the rule book's own
    bookkeeping (rulebook.lock keeps it)."""
    if any("." in str(k) for k in set(old) | set(new)):
        return None
    out = []
    for k in sorted(set(old) | set(new), key=str):
        if k == "_src":
            continue
        key = f"{pre}{k}"
        if k not in new:
            out.append((key, None))
        elif k not in old:
            out.append((key, new[k]))
        elif old[k] != new[k]:
            sub = _diff(old[k], new[k], key + ".") if isinstance(old[k], dict) and isinstance(new[k], dict) and new[k] \
                else None
            out += sub if sub is not None else [(key, new[k])]
    return out


# ── the cascade ─────────────────────────────────────────────────────────────────────────────────────
def _drop_ids(lst, ids) -> list:
    return [x for x in lst if x not in ids] if isinstance(lst, list) else lst


def _place_tree(places: dict, roots: set) -> set:
    out, grew = set(roots), True
    while grew:
        grew = False
        for pid, p in places.items():
            if pid not in out and p.get("parent") in out:
                out.add(pid)
                grew = True
    return out


def plan(db, targets) -> dict:
    """targets = [(kind, id)] → the Writes that remove them and everything that goes with them (see the module doc)."""
    db = Path(db)
    O = _Overlay(db)
    want = {k: set() for k in KINDS}
    for kind, tid in targets or []:
        if kind in want and isinstance(tid, str) and _ID.fullmatch(tid) and not (kind == "actor" and tid == PC):
            want[kind].add(tid)
    places = _places(db)
    P = _place_tree(places, {p for p in want["place"] if p in places})
    A = {a for a in want["actor"] if a in _actors(db)}
    F = {f for f in want["faction"] if f in _factions(db)}
    arcs = _arcs(db)
    beats = _beats(db)
    R = {a for a in want["arc"] if a in arcs}
    B = {b for b in want["beat"] if b in beats} | {b for b, (arc, _) in beats.items() if arc in R}
    L = {l for l in want["lore"] if l in _lore(db)}
    S = {s for s in want["secret"] if any(x.get("id") == s for x in _secrets(db))}
    return _cascade(db, O, places, P, A, F, R, B, L, S)


def plan_dangling(db, gone: dict) -> dict:
    """The sweep's plan: only the POINTERS at remembered ids that do not exist now (nothing of theirs is left to remove,
    and a thing that came back — the author undid its removal — is left alone)."""
    db = Path(db)
    places = _places(db)
    P = {p for p in gone.get("place") or [] if p not in places}
    A = {a for a in gone.get("actor") or [] if a != PC and a not in _actors(db)}
    F = {f for f in gone.get("faction") or [] if f not in _factions(db)}
    beats = _beats(db)
    B = {b for b in gone.get("beat") or [] if b not in beats}
    return _cascade(db, _Overlay(db), places, P, A, F, set(), B, set(), set())


def _cascade(db, O, places, P, A, F, R, B, L, S) -> dict:
    # ── the things themselves
    for pid in P:
        O.kill(f"World/places/{pid}.json")
        for rel in O.files(f"World/places/{pid}/*.json"):
            O.kill(rel)
    for a in A:
        for rel in O.files(f"Actors/{a}/**/*.json") + O.files(f"Actors/{a}/*.md") + O.files(f"Actors/{a}/*.txt"):
            O.kill(rel)
    for f in F:
        for rel in O.files(f"World/factions/{f}/*.json"):
            O.kill(rel)
    if L:
        lore = O.get("World/lore.json")
        if isinstance(lore, dict) and isinstance(lore.get("entries"), dict):
            for l in L:
                lore["entries"].pop(l, None)
    if R:
        arcs = O.get("World/plot/arcs.json")
        if isinstance(arcs, dict) and isinstance(arcs.get("arcs"), dict):
            for r in R:
                arcs["arcs"].pop(r, None)
        for r in R:
            O.kill(f"World/plot/beats/{r}.json")

    # ── secrets: the ones asked for · the ones only gone people knew · gone people off the rest
    sec = O.get("World/secrets.json")
    if isinstance(sec, dict) and isinstance(sec.get("secrets"), list):
        keep = []
        for s in sec["secrets"]:
            if not isinstance(s, dict) or s.get("id") in S:
                continue
            kb = s.get("known_by")
            if A and isinstance(kb, list) and kb and set(kb) <= A:
                continue
            if A and isinstance(kb, list) and set(kb) & A:
                s = dict(s, known_by=_drop_ids(kb, A))
            keep.append(s)
        sec["secrets"] = keep

    # ── places that stay
    for pid, p in places.items():
        if pid in P:
            continue
        rel = f"World/places/{pid}.json" if (db / f"World/places/{pid}.json").is_file() else f"World/places/{pid}/place.json"
        c = O.get(rel)
        if not isinstance(c, dict):
            continue
        o = c.get("owner")
        if isinstance(o, dict) and o.get("actual") in (A | F):
            c["owner"] = {**o, "actual": None}
        if P and isinstance(c.get("tags"), list) and set(c["tags"]) & P:
            c["tags"] = _drop_ids(c["tags"], P)

    # ── routes
    rt = O.get("World/routes.json")
    if isinstance(rt, dict) and isinstance(rt.get("routes"), list):
        new = []
        for r in rt["routes"]:
            if isinstance(r, dict) and (r.get("a") in P or r.get("b") in P):
                continue
            if isinstance(r, dict) and A and isinstance(r.get("known_by"), list) and set(r["known_by"]) & A:
                r = dict(r, known_by=_drop_ids(r["known_by"], A))
            new.append(r)
        rt["routes"] = new

    # ── the opening
    op = O.get("World/opening.json")
    if isinstance(op, dict):
        if op.get("place") in P:
            op.pop("place", None)
        if A and isinstance(op.get("who"), list) and set(op["who"]) & A:
            op["who"] = _drop_ids(op["who"], A)

    # ── calendar · jobs · crimes
    cal = O.get("World/calendar.json")
    if P and isinstance(cal, dict) and isinstance(cal.get("recurring"), list):
        cal["recurring"] = [({k: v for k, v in r.items() if k != "place"} if isinstance(r, dict) and r.get("place") in P
                             else r) for r in cal["recurring"]]
    jobs = O.get("World/jobs.json")
    if P and isinstance(jobs, dict) and isinstance(jobs.get("jobs"), list):
        for j in jobs["jobs"]:
            parts = j.get("parts") if isinstance(j, dict) else None
            if isinstance(parts, dict) and parts.get("workplace") in P:
                parts.pop("workplace", None)
    cr = O.get("World/law/crimes.json")
    if isinstance(cr, dict) and isinstance(cr.get("crimes"), list):
        new = []
        for c in cr["crimes"]:
            if isinstance(c, dict) and A and (c.get("to") in A or c.get("by") in A):
                continue
            if isinstance(c, dict):
                if c.get("place") in P:
                    c = {k: v for k, v in c.items() if k != "place"}
                rep = c.get("reported")
                if isinstance(rep, dict) and rep.get("by") in A:
                    c = dict(c, reported={k: v for k, v in rep.items() if k != "by"})
            new.append(c)
        cr["crimes"] = new
    if F:
        law = O.get("World/rules/law.json")
        if isinstance(law, dict) and isinstance(law.get("books"), dict):
            for f in F:
                law["books"].pop(f, None)

    # ── factions that stay
    for rel in O.files("World/factions/*/faction.json"):
        if rel in O.dead or not F:
            continue
        c = O.get(rel)
        if isinstance(c, dict) and isinstance(c.get("relations"), dict):
            for f in F:
                c["relations"].pop(f, None)

    # ── people who stay
    for aid in _actors(db):
        if aid in A:
            continue
        base = f"Actors/{aid}"
        idc = O.get(f"{base}/identity.json")
        if isinstance(idc, dict):
            if idc.get("home") in P:
                idc.pop("home", None)
            if idc.get("faction") in F:
                idc.pop("faction", None)
        mk = O.get(f"{base}/map_known.json") if (db / base / "map_known.json").is_file() else None
        if P and isinstance(mk, dict) and isinstance(mk.get("places"), dict):
            for p in P:
                mk["places"].pop(p, None)
        ro = O.get(f"{base}/routine.json") if (db / base / "routine.json").is_file() else None
        if P and isinstance(ro, dict) and isinstance(ro.get("places"), dict):
            for slot in [s for s, v in ro["places"].items() if v in P]:
                ro["places"].pop(slot, None)
        wh = O.get(f"{base}/where.json") if (db / base / "where.json").is_file() else None
        if P and isinstance(wh, dict) and wh.get("place") in P:
            up = places.get(wh["place"], {}).get("parent")
            while up in P:
                up = places.get(up, {}).get("parent")
            if up:
                wh["place"] = up
            else:
                wh.pop("place", None)
        for sub in ("rel", "intim"):
            for a in A:
                O.kill(f"{base}/{sub}/{a}.json")
        ul = O.get(f"{base}/unlocks.json") if (db / base / "unlocks.json").is_file() else None
        if A and isinstance(ul, dict) and isinstance(ul.get("unlocks"), dict):    # UNLK · an unlock about someone gone
            for uid in [u for u, d in ul["unlocks"].items() if isinstance(d, dict) and d.get("toward") in A]:
                ul["unlocks"].pop(uid)
        mk = O.get(f"{base}/special_marks.json") if (db / base / "special_marks.json").is_file() else None
        if A and isinstance(mk, dict) and isinstance(mk.get("marks"), dict):        # MARK · a mark about someone gone
            for mid in [m for m, d in mk["marks"].items() if isinstance(d, dict) and d.get("toward") in A]:
                mk["marks"].pop(mid)

    # ── plot: beats · their state · their schedule cards
    for rel in O.files("World/plot/beats/*.json"):
        if rel in O.dead:
            continue
        bf = O.get(rel)
        if not isinstance(bf, dict) or not isinstance(bf.get("beats"), dict):
            continue
        for bid in list(bf["beats"]):
            if bid in B:
                bf["beats"].pop(bid)
                continue
            b = bf["beats"][bid]
            if not isinstance(b, dict):
                continue
            role = b.get("role")
            if isinstance(role, dict) and set(role.values()) & (A | F | P):
                b["role"] = {r: v for r, v in role.items() if v not in (A | F | P)}
            if B and isinstance(b.get("feeds"), list) and set(b["feeds"]) & B:
                b["feeds"] = _drop_ids(b["feeds"], B)
    st = O.get("World/plot/state.json") if (db / "World/plot/state.json").is_file() else None
    if B and isinstance(st, dict) and isinstance(st.get("beats"), dict):
        for b in B:
            st["beats"].pop(b, None)

    # ── schedule cards
    for rel in O.files("Schedule/active/*.json"):
        c = O.get(rel)
        if not isinstance(c, dict):
            continue
        cid = c.get("id") or Path(rel).stem
        pl = c.get("plot") if isinstance(c.get("plot"), dict) else {}
        if (A and c.get("owner") in A) or (B and (cid in {f"pb_{b}" for b in B} or pl.get("beat") in B)):
            O.kill(rel)
            continue
        kn = c.get("knows")
        if A and isinstance(kn, dict) and isinstance(kn.get("chars"), list) and set(kn["chars"]) & A:
            kn["chars"] = _drop_ids(kn["chars"], A)

    gone = {"place": sorted(P), "actor": sorted(A), "faction": sorted(F), "arc": sorted(R), "beat": sorted(B),
            "lore": sorted(L), "secret": sorted(S)}
    writes = [_write(db, rel, key, val) for rel, key, val in O.writes()]
    return {"writes": writes, "gone": {k: v for k, v in gone.items() if v}, "items": _items(gone)}


def _items(gone) -> list:
    """What the author reads on the bundle card: each removed thing (kind · id)."""
    return [{"kind": k, "id": i} for k, ids in gone.items() for i in ids]


def _address(db, rel: str, key: str) -> dict:
    parts = rel.split("/")
    th = en = rel
    if parts[:2] == ["World", "places"]:
        pid = parts[2].removesuffix(".json")
        th, en = f"แผนที่ › {pid}", f"Map › {pid}"
    elif parts[0] == "Actors":
        th, en = f"ตัวละคร › {parts[1]} › {'/'.join(parts[2:])}", f"People › {parts[1]} › {'/'.join(parts[2:])}"
    elif parts[:2] == ["World", "factions"]:
        th, en = f"ฝ่าย › {parts[2]}", f"Factions › {parts[2]}"
    elif parts[:2] == ["World", "plot"]:
        th, en = f"พล็อต › {'/'.join(parts[2:])}", f"Plot › {'/'.join(parts[2:])}"
    elif parts[0] == "Schedule":
        th, en = f"กำหนดการ › {parts[-1].removesuffix('.json')}", f"Schedule › {parts[-1].removesuffix('.json')}"
    tail = f" › {key}" if key else ""
    return {"th": th + tail, "en": en + tail}


def _write(db, rel, key, val) -> dict:
    return {"file": rel, "key": key, "value": val, "address": _address(db, rel, key), "big": True}


# ── writing (reset buttons · sweep — the caller holds the author block) ───────────────────────────────
def apply(db, writes) -> int:
    from .wingman import apply as AP
    n = 0
    for w in writes or []:
        if AP._write_one(Path(db), w["file"], w["key"], w["value"], by="author"):
            n += 1
    return n


# ── names left in free text (plan ❓1 ก. — reported, the author decides) ──────────────────────────────
def names_of(db, targets) -> list:
    """The words a gone thing is called by: its name, a person's first name and the name the PC knows them by."""
    db = Path(db)
    out = []
    for kind, tid in targets or []:
        if kind not in ("place", "actor", "faction", "arc"):
            continue
        n = str(name_of(db, kind, tid) or "").strip()
        if kind == "actor":
            idc = _read(db / "Actors" / tid / "identity.json")
            n = str((idc or {}).get("name") or "").strip() if isinstance(idc, dict) else n
            kb = _read(db / "Actors" / tid / "known_by_pc.json")
            for v in ((kb or {}).values() if isinstance(kb, dict) else []):
                if isinstance(v, str):
                    out.append(v.strip())
            if n and " " in n:
                out.append(n.split()[0])
        if n:
            out.append(n)
    seen = []
    for n in out:
        if len(n) >= _NAME_MIN and n not in seen:
            seen.append(n)
    return seen


def name_hits(db, names, skip=(), limit: int = 40) -> list:
    """[{file, key, name, text}] — every string in the author's files (and PP_Page drafts) that still says one of
    `names`. `skip` = files the plan removes (they are going anyway)."""
    db = Path(db)
    names = [n for n in names or [] if isinstance(n, str) and len(n) >= _NAME_MIN]
    if not names:
        return []
    skip = set(skip or ())
    out = []

    def walk(o, path, rel):
        if len(out) >= limit:
            return
        if isinstance(o, dict):
            for k, v in o.items():
                if k not in ("_src", "id", "schema"):
                    walk(v, path + [str(k)], rel)
        elif isinstance(o, list):
            for i, v in enumerate(o):
                walk(v, path + [str(i)], rel)
        elif isinstance(o, str):
            for n in names:
                i = o.find(n)
                if i >= 0:
                    out.append({"file": rel, "key": ".".join(path), "name": n,
                                "text": o[max(0, i - 40): i + len(n) + 40].replace("\n", " ")})
                    break

    for top in _TEXT_SCAN:
        for fp in sorted((db / top).rglob("*.json")) if (db / top).is_dir() else []:
            rel = _rel(db, fp)
            if rel in skip or ".bak" in fp.name:
                continue
            walk(_read(fp), [], rel)
    for fp in sorted((db / "PP_Page").glob("*.md")) if (db / "PP_Page").is_dir() else []:
        rel = _rel(db, fp)
        if rel in skip:
            continue
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        for n in names:
            i = txt.find(n)
            if i >= 0 and len(out) < limit:
                out.append({"file": rel, "key": "", "name": n, "text": txt[max(0, i - 40): i + len(n) + 40].replace("\n", " ")})
                break
    return out


def hits_text(hits, lang: str = "th") -> str:
    """The report the author reads (markdown) — "" when nothing was found."""
    if not hits:
        return ""
    head = (f"ยังเจอชื่อของที่ลบในข้อความ {len(hits)} ที่ — สั่งเกลาในห้องที่เกี่ยวได้เลย:" if lang == "th"
            else f"The removed names still appear in {len(hits)} text(s) — ask the room to rewrite them:")
    rows = [f"- `{h['file']}{(' › ' + h['key']) if h['key'] else ''}` — …{h['text']}…" for h in hits[:15]]
    if len(hits) > 15:
        rows.append(f"- … +{len(hits) - 15}")
    return head + "\n" + "\n".join(rows)


# ── what was removed, remembered (for the sweep) ────────────────────────────────────────────────────
def remember_gone(db, gone: dict):
    from web.engine.storage import _atomic_write_json
    fp = Path(db).joinpath(*GONE)
    cur = _read(fp) if fp.is_file() else {}
    cur = cur if isinstance(cur, dict) else {}
    for k, ids in (gone or {}).items():
        if k in ("place", "actor", "faction", "beat"):
            cur[k] = sorted(set(cur.get(k) or []) | set(ids or []))
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, cur)


def gone_list(db) -> dict:
    g = _read(Path(db).joinpath(*GONE))
    return g if isinstance(g, dict) else {}


def sweep(db, *, op: str = "refs.sweep") -> int:
    """Unlink every pointer at a remembered gone id that does not exist again — one author edit (logged, so a
    reset-play replays it). → how many values changed. Called after a Wingman undo / rewind."""
    db = Path(db)
    gone = gone_list(db)
    if not any(gone.values()):
        return 0
    p = plan_dangling(db, gone)
    if not p["writes"]:
        return 0
    import web.app as A
    with A.author_recording(db, op=op, extra={"gone": gone}):
        n = apply(db, p["writes"])
    return n
