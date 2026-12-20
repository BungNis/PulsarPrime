"""MAPGEN G4 item 6 · MAPSCALE M1-M2 — a place may DECLARE how many of something it holds without having a file for each.

    place.json  "bulk": {"kind": "houses", "n": 300, "pattern": "row", "seed": "<optional>"}

M1 (declare): the card is the only record; `declared()` is the one reader (atlas.screen shows it as a count, the Wingman/prompt
   layers read it through the same function — 300 houses cost 0 files and 0 prompt lines until one is looked at).
M2 (materialize): child number k (1..n) is `<parent>_h<k>` — the id is a pure function of (parent, k). `make()` builds the card from
   a hash of (seed, parent, k) ONLY (no clock, no day: Q2 answer (a)), `materialize()` writes it ONCE as a normal place and returns
   the existing card on every later call (a card an author edited is never overwritten). k outside 1..n is refused: never more
   than declared. Old saves have no `bulk` anywhere, so none of this ever runs for them.

Town houses made by cosmos/settle.py (`<town>_<lane>_h<number>`, places(houses=True)) keep their own ids and are NOT bulk: they are
written whole by settle. A bulk parent that wants settle's richer house can be wired in G5; the id rule here is the same `_h<number>`.
⭐ No place name is written here — the name words come from the card's own layer/kind (the loc_afford rule).
"""
import re

from . import atlas

KIND_TH = {"houses": ("บ้าน", "บ้านเลขที่"), "rooms": ("ห้อง", "ห้องเลขที่"), "shops": ("ร้าน", "ร้านเลขที่"), "units": ("หน่วย", "หน่วยที่"),
           "stalls": ("แผง", "แผงที่"), "huts": ("กระท่อม", "กระท่อมหลังที่")}
ID_RE = re.compile(r"^(?P<parent>.+)_h(?P<k>[1-9]\d*)$")


def declared(card) -> dict | None:
    """The valid `bulk` declaration of a place card, normalized, else None (a malformed one is ignored, never an error)."""
    b = (card or {}).get("bulk")
    if not isinstance(b, dict):
        return None
    try:
        n = int(b.get("n"))
    except (TypeError, ValueError):
        return None
    if n < 1 or n > 100000:
        return None
    return {"kind": str(b.get("kind") or "houses"), "n": n, "pattern": str(b.get("pattern") or ""), "seed": str(b.get("seed") or "")}


def child_id(parent: str, k: int) -> str:
    return f"{parent}_h{int(k)}"


def made(save, parent: str) -> int:
    """How many of the declared children already exist as real places."""
    return sum(1 for q, p in save.places.items() if (p or {}).get("parent") == parent and (p or {}).get("src") == "bulk")


def _world_seed(save) -> str:
    from .scene import read
    try:
        return str((read(save.db / "Turn" / "index.json", {}) or {}).get("seed") or "")
    except Exception:
        return ""


def make(save, parent: str, k: int) -> dict:
    """The card of child k — a pure function of (declaration, world seed, parent, k). Does not write. KeyError/ValueError if refused."""
    pc = save.places.get(parent)
    b = declared(pc)
    if b is None:
        raise KeyError(parent)
    k = int(k)
    if not 1 <= k <= b["n"]:
        raise ValueError(f"{parent}: {k} is outside the declared 1..{b['n']}")
    seed = b["seed"] or _world_seed(save)
    word, numword = KIND_TH.get(b["kind"], (b["kind"], b["kind"]))
    pick = atlas.seed_pick(seed, "bulk", parent, k)
    here = (pc.get("name") or parent)
    card = {"id": child_id(parent, k), "name": f"{numword} {k} {here}", "parent": parent, "layer_name": word, "src": "bulk",
            "about": f"{word}หมายเลข {k} ใน{here}" + (f" ({b['pattern']})" if b["pattern"] else ""),
            "can": ["walk", "talk", "sleep", "eat"],
            "gen": {"number": k, "bulk_kind": b["kind"], "pick": pick % 1_000_000, "reasons": ["bulk_child_from_seed"]}}
    if isinstance(pc.get("env"), dict) and pc["env"].get("outdoor") is False:
        card["env"] = {"outdoor": False}
    return card


def materialize(save, parent: str, k: int) -> dict:
    """Child k as a real place: written ONCE, identical on every later call. → the card as stored."""
    cid = child_id(parent, k)
    if cid in save.places:
        return save.places[cid]
    card = make(save, parent, k)
    atlas.save_place(save, card)
    return save.places[cid]


def materialize_range(save, parent: str, lo: int, hi: int) -> list:
    b = declared(save.places.get(parent))
    if b is None:
        return []
    return [materialize(save, parent, k)["id"] for k in range(max(1, int(lo)), min(b["n"], int(hi)) + 1)]


def touch(save, pid: str) -> bool:
    """`pid` is looked at / entered: if it is the id of a not-yet-made child of a declared bulk, make it. → made now?
    Anything else (an unknown id, a number past the declared count, a parent without `bulk`) is left alone — old answer stands."""
    m = ID_RE.match(str(pid or ""))
    if not m or pid in save.places:
        return False
    parent = m.group("parent")
    if declared(save.places.get(parent)) is None:
        return False
    try:
        materialize(save, parent, int(m.group("k")))
    except (KeyError, ValueError):
        return False
    return True
