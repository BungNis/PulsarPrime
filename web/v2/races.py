"""v2 · the races of one world and the body each one uses (แผนวิงแมนคุยได้ K3b · เคาะ §6 ข้อ 3).

Bodies live app-wide in web/v2/data/races/<id>.json (today: human + a test robot). A world can name races that have no
body file of their own (elves, orcs…): before this, such a race read as {} everywhere — no near-death numbers, no
skip care, no body map — and nothing said so (found 10-09: "พังเงียบ").

    World/races.json  {"schema": "v2.0", "races": {<id>: {name, about, body_as, why, by}}}

`body(db, race)` is the one door every body lookup goes through (bodies.race_of):
    ① the race has its own body file → that (an elf file added later wins at once — cards keep the real id)
    ② the world says `body_as` and that body exists → that
    ③ anything else → "human", and `stand_ins(db)` lists it for the start gate (🟡) instead of breaking quietly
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
