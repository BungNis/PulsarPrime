"""v2 · the races of one world and the body each one uses (แผนวิงแมนคุยได้ K3b · เคาะ §6 ข้อ 3).

Bodies live app-wide in web/v2/data/races/<id>.json (today: human + a test robot). A world can name races that have no
body file of their own (elves, orcs…): before this, such a race read as {} everywhere — no near-death numbers, no
skip care, no body map — and nothing said so (found 10-09: "พังเงียบ").

    World/races.json  {"schema": "v2.0", "races": {<id>: {name, about, body_as, why, by}}}

`body(db, race)` is the one door every body lookup goes through (bodies.race_of):
    ① the race has its own body file → that (an elf file added later wins at once — cards keep the real id)
    ② the world says `body_as` and that body exists → that
    ③ anything else → "human", and `stand_ins(db)` lists it for the start gate (🟡) instead of breaking quietly

NR · R3 contact: a race row may say `contact` — "unknown" | "rumor" | "known" (missing = known) — how far the PC's
civilisation has met it — and `home_places: [place ids]` (a race shows normally inside its own home). Only the author
(/เผ่า) and the beat label `first_contact` change it; nothing the machine does on its own (LIVINGWORLD · the Wingman) may.
"""
import json
from pathlib import Path

FILE = "World/races.json"
FALLBACK = "human"


def _bodies() -> set:
    from .bodies import rules
    return set(rules().registry.races)


def _table(db) -> dict:
    if db is None:
        return {}
    fp = Path(db) / FILE
    try:
        d = json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else {}
    except Exception:
        return {}
    r = d.get("races") if isinstance(d, dict) else None
    return {k: v for k, v in r.items() if isinstance(v, dict)} if isinstance(r, dict) else {}


def table(db) -> dict:
    """{id: {name, about, body_as, why, by}} — the world's races as the author set them."""
    return _table(db)


def body(db, race) -> str:
    """The body file id this race walks with in this world."""
    race = str(race or "").strip() or FALLBACK
    have = _bodies()
    if race in have:
        return race
    alt = str((_table(db).get(race) or {}).get("body_as") or "").strip()
    return alt if alt in have else FALLBACK


def known(race) -> str:
    """No world at hand (a walked state): the race's own body when it has one, else human — never {} (K3b)."""
    race = str(race or "").strip()
    return race if race in _bodies() else FALLBACK


def child_until(race, db=None) -> int:
    """NR · years a race stays a child: its sheet's life.age_adult / gen.life_stages.child_until (the larger), 0 when it
    says nothing usable. A race without a sheet reads as human's. The adult-content gate no longer reads this
    (owner 12-25: one wall of 18 for every race) — it shapes normal play (life stages, npcgen).
    NR-b · `db` given = the world's own sheet counts too (World/races.json row: gen.life_stages.child_until, and the library
    sheets its `like` / `body_as` name): the largest of them all — a world sheet can only make the wall longer."""
    out = [_sheet_child(known(race))]
    if db is not None:
        row = _table(db).get(str(race or "").strip()) or {}
        have = _bodies()
        for k in ("like", "body_as"):
            lib = str(row.get(k) or "").strip()
            if lib in have:
                out.append(_sheet_child(lib))
        try:
            out.append(int((((row.get("gen") or {}).get("life_stages") or {}).get("child_until"))))
        except (TypeError, ValueError):
            pass
    return max(out or [0])


def _sheet_child(rid) -> int:
    t = _sheet(rid)
    out = []
    for v in (((t.get("life") or {}).get("age_adult")), (((t.get("gen") or {}).get("life_stages") or {}).get("child_until"))):
        try:
            out.append(int(v))
        except (TypeError, ValueError):
            pass
    return max(out or [0])


def library() -> list:
    """NR-b · the library race sheets in one compact line each — what /เผ่า reads to pick `like` and fill unspoken parts:
    [{id, label, child_until, lifespan, height, parts: [short th]}]. `_`-ids (test files) are left out."""
    out = []
    for rid in sorted(_bodies()):
        if rid.startswith("_"):
            continue
        t = _sheet(rid)
        g = t.get("gen") or {}
        out.append({"id": rid, "label": t.get("label"), "child_until": _sheet_child(rid),
                    "lifespan": (t.get("life") or {}).get("lifespan"), "height": g.get("height"),
                    "parts": [(f'{x["id"]}:' if x.get("id") else "") + str(x.get("th") or "")[:18] for x in (g.get("parts") or []) if isinstance(x, dict)]})
    return out


def library_ids() -> list:
    return [r["id"] for r in library()]


def _sheet(race) -> dict:
    from .bodies import rules
    return rules().registry.races.get(race) or {}


CONTACTS = ("unknown", "rumor", "known")


def contact(db, race) -> str:
    """NR · R3 — how far this world has met the race: unknown | rumor | known. A race with no row, or a bad word = known."""
    v = str((_table(db).get(str(race or "")) or {}).get("contact") or "").strip()
    return v if v in CONTACTS else "known"


def home_places(db, race) -> list:
    h = (_table(db).get(str(race or "")) or {}).get("home_places")
    return [str(x) for x in h if x] if isinstance(h, list) else []


def hidden(db, chain=None) -> set:
    """NR · R3 — race ids that must not show: contact unknown/rumor, except in their own home. `chain` = the place and
    every place it sits in ([pid, parent, …]); None = no place (the Narrator's world-wide view: every unmet race)."""
    here = set(chain or ())
    return {rid for rid in _table(db) if contact(db, rid) != "known" and not (here & set(home_places(db, rid)))}


def set_contact(db, race, to) -> dict:
    """NR · R3 — the one writer of `contact` (the beat label `first_contact`; the author goes through /เผ่า cards).
    → the row after, {} when the race has no row or `to` is not a contact word."""
    from .scene import read, write
    fp = Path(db) / FILE
    d = read(fp, None) or {"races": {}}
    row = (d.get("races") or {}).get(str(race or ""))
    if not isinstance(row, dict) or to not in CONTACTS:
        return {}
    row["contact"] = to
    write(fp, d)
    return row


def name(db, race, lang="th") -> str:
    """The race as the story says it (the world's own name), else its id."""
    r = _table(db).get(str(race or "")) or {}
    return str(r.get("name") or race or FALLBACK)


def stand_ins(db, used=()) -> list:
    """[{id, name, body, why, declared}] — every race of this world (declared, or `used` on a card) that walks with a
    body that is not its own. declared False = no row in World/races.json at all (the human body is a guess)."""
    have = _bodies()
    t = _table(db)
    out = []
    for rid in list(t) + [u for u in used if u and u not in t]:
        if rid in have:
            continue
        r = t.get(rid) or {}
        out.append({"id": rid, "name": str(r.get("name") or rid), "body": body(db, rid), "why": str(r.get("why") or ""),
                    "declared": rid in t and str(r.get("body_as") or "") in have})
    return out
