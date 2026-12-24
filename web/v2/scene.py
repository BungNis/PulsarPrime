"""v2 phase 2 · what a v2 save says about the scene — read it, derive who is where, write the few
small files a turn changes.

    World/town.json · World/places/<id>.json · World/secrets.json · World/opening.json
    Actors/<id>/identity.json      author's card (bio · looks · speech)       — never written here
    Actors/<id>/where.json         {"place"} — one small file, rewritten only when that actor moves
    World/fills.json               slots locked the first time the story used them (plan 4.3)
    Turn/index.json                {"seed"} — the turn number + clock live in Index/Turn_Index.json
    Turn/cast_seen.json            NPC ids in the order they first entered a scene (layer A order)

Who is present is DERIVED (where == the PC's place), never stored: a stored list beside the where
files would be the second copy that goes stale (plan 0.4 ④). Every file carries `schema` (rule ⑥).
"""
import json
from pathlib import Path

SCHEMA = "v2.0"
PC = "pc"
# Slots a `fill` may lock, per owner kind. Only these can be "open"; a slot outside the list is not a
# gap the story is allowed to fill (it is a question for a later phase's own schema).
ACTOR_SLOTS = ("hair", "eyes", "build", "clothes", "beard", "voice", "skin", "scar")
PLACE_SLOTS = ("light", "smell", "sound", "furniture", "floor", "walls")
FILL_MAX_CH = 80
# NPCGEN N3 · the narrative slots npcgen leaves empty on a card it made (src "gen"): identity.about · looks.face · speech.narr.
# Not in ACTOR_SLOTS on purpose — the Auditor never fills them before the prose (`open_slots` is the Auditor's list);
# the Narrator describes the person the first time, the Tagger's net reads it and locks it (`gen_open` is the net's list).
GEN_SLOTS = ("about", "face", "narr")


class SaveError(Exception):
    pass


def read(fp: Path, default=None):
    fp = Path(fp)
    if not fp.exists():
        return default
    d = json.loads(fp.read_text(encoding="utf-8"))
    if not isinstance(d, dict) or "schema" not in d:
        raise SaveError(f"{fp}: no schema (v2 rule ⑥)")
    return d


def write(fp: Path, obj: dict):
    from web.engine.storage import _atomic_write_path
    fp = Path(fp)
    fp.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps({"schema": SCHEMA, **{k: v for k, v in obj.items() if k != "schema"}},
                      ensure_ascii=False, sort_keys=True, indent=1).encode("utf-8")
    _atomic_write_path(fp, lambda f: f.write(data))


def flat_fills(slots) -> dict:
    """SAVEFIX 12-23 · {"<owner>.<slot>": {v, turn, by}} whatever shape is on disk. The Wingman once wrote "slots.pc.clothes"
    as nested tables {"pc": {"clothes": {…}}}; the key without a dot killed every turn (IndexError in locked_details).
    A nested row is the later, hand-made one, so it wins; a row that is not a fill is left out."""
    out, nested = {}, {}
    for k, v in (slots.items() if isinstance(slots, dict) else ()):
        if not isinstance(v, dict):
            continue
        if "." in k:
            out[k] = v
        else:
            nested.update({f"{k}.{s}": x for s, x in v.items() if isinstance(x, dict) and "v" in x})
    return {**out, **nested}


class Save:
    """One v2 campaign folder. Cheap to build (a handful of small files) — one per turn."""

    def __init__(self, db: Path, *, cache_where: bool = False):
        self.db = Path(db)
        self._where, self._defer = ({} if cache_where else None), None
        w = self.db / "World"
        self.town = read(w / "town.json", {}) or {}
        from . import atlas                        # 6A · both card forms (flat <id>.json · folder <id>/place.json)
        self.places = atlas.load_places(self.db)
        if (w / "cosmos" / "pins.json").is_file():        # STARTPIN 12-22 · a hand-made place carries its address in the universe (in memory only)
            from .cosmos import pinaddr
            pinaddr.attach(self)
        self.secrets = (read(w / "secrets.json", {}) or {}).get("secrets") or []
        self.opening = read(w / "opening.json", {}) or {}
        self.actors = {}
        for d in sorted((self.db / "Actors").iterdir()) if (self.db / "Actors").is_dir() else []:
            card = read(d / "identity.json")
            if card:
                self.actors[card.get("id") or d.name] = card
        self.meta = json.loads((self.db / "Meta.json").read_text(encoding="utf-8")) \
            if (self.db / "Meta.json").exists() else {}

    # ── identity ────────────────────────────────────────────────────────────────────────────
    def force_mode(self) -> bool:
        """PCFORCE P0 · is the campaign's forced-PC-scene mode on? (data only; no turn path reads this yet)"""
        from . import force as F
        return F.enabled(self)

    def name(self, aid: str) -> str:
        return (self.actors.get(aid) or {}).get("name") or aid

    def npcs(self):
        return [a for a in self.actors if a != PC]

    def place_name(self, pid: str) -> str:
        return (self.places.get(pid) or {}).get("name") or pid

    # ── where ───────────────────────────────────────────────────────────────────────────────
    def _where_fp(self, aid):
        return self.db / "Actors" / aid / "where.json"

    def where(self, aid: str) -> str:
        # 5.10 · the turn's own Save (cache_where) reads each file once — the 50-NPC town asked 1,400 times a turn, a
        # file read each; every move of the turn goes through this Save's set_where, which keeps the copy true. Any
        # other Save (a request, a test holding one across turns) reads the file every time.
        if self._where is None:
            return self._where_disk(aid)
        if aid not in self._where:
            self._where[aid] = self._where_disk(aid)
        return self._where[aid]

    def _where_disk(self, aid: str) -> str:
        if aid != PC and (self.db / "Actors" / aid / "dead.json").is_file():
            return ""                              # SAVEFIX 12-23 · the dead stand nowhere, also when only the author's card says so
        return self._resolve(aid, read(self._where_fp(aid)))

    def _resolve(self, aid: str, d) -> str:
        if d and "place" in d and (d["place"] or aid != PC):
            return d["place"]                  # "" = in no place the PC can walk into (dead · left town — 5E.2/5F.2)
        if aid == PC:
            return self.opening.get("place") or next(iter(self.places), "")
        return (self.actors.get(aid) or {}).get("home") or ""

    def _cosmos_guard(self, aid: str, place: str) -> bool:
        """MAPGEN G5.10 · the ONE choke point of an NPC's move (routines, APPROACH, away, shortplan, the Auditor's where-op all end here):
        in a cosmos campaign an NPC is never walked from one planet/station/ship to another — it stays where it is (True = refused).
        A campaign without World/cosmos/rules.json answers False at once: no other file is read."""
        on = getattr(self, "_cosmos_on", None)
        if on is None:
            on = self._cosmos_on = (self.db / "World" / "cosmos" / "rules.json").is_file()
        if not on:
            return False
        from .cosmos import journey as _jr
        if aid == PC:
            self._pc_prev = self.where(PC)                 # who stood with the PC before this move may follow it (companions)
            return False
        if _jr.npc_move_ok(self, aid, self.where(aid), place):
            return False
        self.blocked_moves = list(getattr(self, "blocked_moves", [])) + [(aid, self.where(aid), place)]
        return True

    def set_where(self, aid: str, place: str):
        if self._cosmos_guard(aid, place):
            return
        if self._defer is not None:                    # 5.10 · inside an off-screen walk: written once, at the end
            self._defer[aid] = place
            self._where[aid] = self._resolve(aid, {"place": place})
            return
        write(self._where_fp(aid), {"place": place})
        if self._where is not None:
            self._where[aid] = self._where_disk(aid)

    def defer_where(self):
        """Hold every set_where in memory until flush_where() — an hour-by-hour walk moved 23 people a few times each,
        a durable write per move. Reads see the held value (the copy in self._where — so only on a caching Save)."""
        if self._where is not None:
            self._defer = {}

    def flush_where(self):
        held, self._defer = self._defer or {}, None
        for aid, place in held.items():
            write(self._where_fp(aid), {"place": place})

    def here(self) -> str:
        return self.where(PC)

    def present(self, place: str = None) -> list:
        place = place or self.here()
        return [a for a in self.npcs() if self.where(a) == place]

    def near(self, place: str = None) -> list:
        """6A · one step away and close enough to walk in from during a scene (atlas.next_door) — on the older flat
        saves exactly their `near` list."""
        from . import atlas
        return atlas.next_door(self, place or self.here())

    def eligible(self, place: str = None) -> list:
        """Who may enter this scene this turn (Beat Plan 3.1 ①): named NPCs in an adjacent place.
        Phase 5/6 add routines and due appointments to this list; the door is the same."""
        near = set(self.near(place))
        return [a for a in self.npcs() if self.where(a) in near]

    # ── fills (plan 4.3 "first seen, then locked") ─────────────────────────────────────────
    def _fills_fp(self):
        return self.db / "World" / "fills.json"

    def fills(self) -> dict:
        return flat_fills((read(self._fills_fp(), {}) or {}).get("slots"))

    def slot_value(self, owner: str, slot: str):
        """owner = actor id, or 'place:<id>'. Authored looks win; then a locked fill; else None."""
        if owner.startswith("place:"):
            base = ((self.places.get(owner[6:]) or {}).get("looks") or {}).get(slot)
        elif slot in GEN_SLOTS:                           # NPCGEN N3 · the card's own field first, then the lock
            base = self._gen_base(owner, slot)
        else:
            base = ((self.actors.get(owner) or {}).get("looks") or {}).get(slot)
            if not base:                                   # 5A.2 · the structured look, then worn clothes (phase 4)
                from . import looks as LK
                base = LK.slot_value(LK.load(self.db, owner), slot)
                if not base and slot == "clothes":
                    from . import items as I
                    if I.has_box(self.db, owner) and any(r["at"].startswith("wear:")
                                                         for r in (read(I.box_fp(self.db, owner), {}) or {}).get("rows") or []):
                        base = "(ชุดที่สวมอยู่)"
        if base:
            return base
        f = self.fills().get(f"{owner}.{slot}")
        return f.get("v") if isinstance(f, dict) else None

    def _gen_base(self, owner: str, slot: str) -> str:
        c = self.actors.get(owner) or {}
        if slot == "about":
            return str(c.get("about") or "").strip()
        if slot == "face":
            from . import looks as LK
            return str(LK.load(self.db, owner).get("face") or (c.get("looks") or {}).get("face") or "").strip()
        from . import speech as SPC
        return str(SPC.load(self, owner).get("narr") or "").strip()

    def gen_open(self, owner: str) -> list:
        """NPCGEN N3 · the narrative slots still empty on a person npcgen made — [] for anyone else (an author's card
        keeps its blanks blank, exactly as before)."""
        if owner.startswith("place:") or (self.actors.get(owner) or {}).get("src") != "gen":
            return []
        return [s for s in GEN_SLOTS if not self.slot_value(owner, s)]

    def open_slots(self, owner: str) -> list:
        kinds = PLACE_SLOTS if owner.startswith("place:") else ACTOR_SLOTS
        return [s for s in kinds if not self.slot_value(owner, s)]

    def set_fill(self, owner: str, slot: str, value: str, turn: int, by: str):
        cur = read(self._fills_fp(), {}) or {}
        slots = flat_fills(cur.get("slots"))
        slots[f"{owner}.{slot}"] = {"v": value, "turn": turn, "by": by}
        write(self._fills_fp(), {"slots": slots})

    # ── turn-level small files ──────────────────────────────────────────────────────────────
    def seed(self) -> str:
        fp = self.db / "Turn" / "index.json"
        d = read(fp, {}) or {}
        if not d.get("seed"):                 # an older test save made before the seed was minted
            import secrets
            d["seed"] = secrets.token_hex(8)
            write(fp, d)
        return str(d["seed"])

    def cast_seen(self) -> list:
        return list((read(self.db / "Turn" / "cast_seen.json", {}) or {}).get("ids") or [])

    def note_seen(self, ids) -> list:
        """Append NPCs seeing their first scene, in order. Returns the list after."""
        seen = self.cast_seen()
        add = [i for i in dict.fromkeys(ids) if i in self.actors and i != PC and i not in seen]   # 🩸 dup in one call → two cards
        if add:
            seen += add
            write(self.db / "Turn" / "cast_seen.json", {"ids": seen})
        return seen
