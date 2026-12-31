"""v2 phase 8A · §1 — the skill registry (contract `v2 เฟส 8A · สัญญากลาง` §1 · §2).

A skill is ONE file, `web/v2/wingman/skills/<room>/<id>.py`, declaring
    ID · ROOM · NAME{th,en} · GROUP{th,en} · DESC{th,en} · READS · PROMPT · SCHEMA · GATE · EXAMPLE · to_writes(proposal, ctx)
The skill never touches a file: `to_writes` returns Writes (§2) and the cards → confirm → author_write lane does the rest.

    load()                  {room: {id: Skill}} — every module under skills/<room>/ (a module that fails to import is
                            listed in LOAD_ERRORS, never crashes the menu)
    validate(skill)         [problem, …] — missing part · twin name in the room · no prompt file · EXAMPLE off its
                            SCHEMA · to_writes(EXAMPLE) not a list of well-formed Writes · an unknown READ
    schema_errors(s, obj)   the JSON-schema subset of §1.1
    write_errors(w)         one Write against §2 (shape + inside the v2 author scope)
    gather(db, reads)       {read: value} — what a skill call puts in its prompt (§1.2)

KIND (8B-B5 · optional, default "write"):
    "write"   the §1 skill above — one model call → proposal → to_writes → cards
    "read"    writes nothing and calls no model: `answer(db, ctx) -> str` (markdown in ctx["lang"]) — /ตรวจโลก /สรุปโลก.
              PROMPT may be None · SCHEMA/EXAMPLE {} · to_writes(EXAMPLE) must be [] (a read skill that writes is a bug)
    "draft"   writes nothing itself: the round takes the room's draft (READS draft:<room>) as the message and routes
              it over the room's WRITE skills — /อ่านโลก. Same relaxed parts as "read", no `answer`.
"""
import importlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SKILLS_DIR = Path(__file__).resolve().parent / "skills"
PROMPT_DIR = ROOT / "Prompts" / "v2" / "Wingman"
ROOMS = ("world", "pc", "npc", "plot")
GATES = ("red", "yellow", "white")
DRAFTS = ("world", "pc", "npc", "plot")
PARTS = ("ID", "ROOM", "NAME", "GROUP", "DESC", "READS", "PROMPT", "SCHEMA", "GATE", "EXAMPLE", "to_writes")
WRITE_KEYS = ("file", "key", "value", "address", "big")
WRITE_OPTIONAL = ("bundle",)     # RSET 10-13 · /ลบ: the cards of one removal are confirmed/rejected as one (cards.build)
KINDS = ("write", "read", "draft")
LOAD_ERRORS = []                 # [(module path, error)] from the last load()
WHO_RE = re.compile(r"[a-z0-9_]{1,40}")   # 8D · a person id the NPC room may work on (never "pc" — checked by who_ok)
SAMPLE_WHO = "sample_npc"         # validate() runs an NPC skill's EXAMPLE as if about this person


def who_ok(who) -> bool:
    """8D · an NPC-room target: ascii id, not the PC."""
    return isinstance(who, str) and bool(WHO_RE.fullmatch(who)) and who != "pc"


@dataclass
class Skill:
    id: str
    room: str
    name: dict
    group: dict
    desc: dict
    reads: list
    prompt: str
    schema: dict
    gate: str
    example: dict
    fn: object
    module: str = ""             # dotted module name ("" = built in memory)
    folder: str = ""             # the skills/<room>/ it was found in ("" = not from disk)
    missing: list = field(default_factory=list)   # parts the module did not declare
    kind: str = "write"          # KIND (8B-B5) — write · read · draft
    answer: object = None        # a read skill's answer(db, ctx) -> str
    mature_only: bool = False    # 8C · MATURE_ONLY = on the menu / offered only when the campaign's mature mode is on
    importer: bool = False       # 8F · IMPORT = a draft skill whose text comes through the import pipe (wingman/importer.py)
    prep: object = None          # CLONE 10-17 · prep(db, message, who, reads) -> {extra input fields} — what the reads cannot name ahead

    # the contract spells the parts in capitals (the module's names) — both spellings read the same field
    ID = property(lambda s: s.id)
    ROOM = property(lambda s: s.room)
    NAME = property(lambda s: s.name)
    GROUP = property(lambda s: s.group)
    DESC = property(lambda s: s.desc)
    READS = property(lambda s: s.reads)
    PROMPT = property(lambda s: s.prompt)
    SCHEMA = property(lambda s: s.schema)
    GATE = property(lambda s: s.gate)
    EXAMPLE = property(lambda s: s.example)
    KIND = property(lambda s: s.kind)

    def to_writes(self, proposal, ctx=None):
        return self.fn(proposal, ctx if ctx is not None else {})


def from_module(mod, folder: str = "") -> Skill:
    """A Skill from a loaded module (or any object with the parts as attributes)."""
    g = lambda k: getattr(mod, k, None)
    miss = [p for p in PARTS if not hasattr(mod, p)]
    sid = g("ID") or (getattr(mod, "__name__", "") or "").rsplit(".", 1)[-1]
    return Skill(id=sid, room=g("ROOM"), name=g("NAME"), group=g("GROUP"), desc=g("DESC"), reads=g("READS"),
                 prompt=g("PROMPT"), schema=g("SCHEMA"), gate=g("GATE"), example=g("EXAMPLE"), fn=g("to_writes"),
                 module=getattr(mod, "__name__", ""), folder=folder, missing=miss,
                 kind=g("KIND") if g("KIND") is not None else "write", answer=g("answer"),
                 mature_only=bool(g("MATURE_ONLY")), importer=bool(g("IMPORT")), prep=g("prep"))


def load() -> dict:
    """{room: {id: Skill}} for every room (an empty room is {})."""
    del LOAD_ERRORS[:]
    out = {r: {} for r in ROOMS}
    for room in ROOMS:
        d = SKILLS_DIR / room
        for fp in sorted(d.glob("*.py")) if d.is_dir() else []:
            if fp.name.startswith("_"):
                continue
            name = f"web.v2.wingman.skills.{room}.{fp.stem}"
            try:
                mod = importlib.import_module(name)
            except Exception as e:                     # a half-written skill must not take the menu down
                LOAD_ERRORS.append((name, f"{type(e).__name__}: {e}"))
                continue
            sk = from_module(mod, folder=room)
            if sk.id in out[room]:                     # two files, one ID: the menu would silently show only the last
                LOAD_ERRORS.append((name, f"ID {sk.id!r}: twin of {out[room][sk.id].module}"))
                continue
            out[room][sk.id] = sk
    return out


def get(room: str, sid: str):
    return load().get(room, {}).get(sid)


# ── §1.1 · the JSON-schema subset ───────────────────────────────────────────────────────────────────
_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def schema_errors(schema, obj, path: str = "$") -> list:
    """Problems of `obj` against `schema` ([] = fits). Supports type (one or a list) · properties · required ·
    additionalProperties:false · enum · items · minimum/maximum · maxLength · minItems/maxItems."""
    if not isinstance(schema, dict):
        return [f"{path}: schema is not an object"]
    errs = []
    t = schema.get("type")
    if t is not None:
        ts = t if isinstance(t, list) else [t]
        bad = [x for x in ts if x not in _TYPES]
        if bad:
            return [f"{path}: unknown type {bad}"]
        if not any(_TYPES[x](obj) for x in ts):
            return [f"{path}: expected {'|'.join(ts)}, got {type(obj).__name__}"]
    if "enum" in schema and obj not in schema["enum"]:
        errs.append(f"{path}: {obj!r} not in enum {schema['enum']}")
    if isinstance(obj, dict):
        props = schema.get("properties") or {}
        for k in schema.get("required") or []:
            if k not in obj:
                errs.append(f"{path}: missing required {k!r}")
        for k, v in obj.items():
            if k in props:
                errs += schema_errors(props[k], v, f"{path}.{k}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{path}: unexpected key {k!r}")
            elif isinstance(schema.get("additionalProperties"), dict):
                errs += schema_errors(schema["additionalProperties"], v, f"{path}.{k}")
    if isinstance(obj, list):
        if "minItems" in schema and len(obj) < schema["minItems"]:
            errs.append(f"{path}: {len(obj)} items < minItems {schema['minItems']}")
        if "maxItems" in schema and len(obj) > schema["maxItems"]:
            errs.append(f"{path}: {len(obj)} items > maxItems {schema['maxItems']}")
        if isinstance(schema.get("items"), dict):
            for i, v in enumerate(obj):
                errs += schema_errors(schema["items"], v, f"{path}[{i}]")
    if isinstance(obj, str) and "maxLength" in schema and len(obj) > schema["maxLength"]:
        errs.append(f"{path}: length {len(obj)} > maxLength {schema['maxLength']}")
    if _TYPES["number"](obj):
        if "minimum" in schema and obj < schema["minimum"]:
            errs.append(f"{path}: {obj} < minimum {schema['minimum']}")
        if "maximum" in schema and obj > schema["maximum"]:
            errs.append(f"{path}: {obj} > maximum {schema['maximum']}")
    return errs


# ── §2 · a Write ─────────────────────────────────────────────────────────────────────────────────────
def _scope():
    from web import app as A                       # lazy: web.app imports half the world
    return A.AUTHOR_SCOPE_V2, A.AUTHOR_EXTS


def scope_errors(rel) -> list:
    """`rel` must be a relative path inside the v2 author scope (contract §5) with an author extension."""
    if not isinstance(rel, str) or not rel:
        return ["file: not a non-empty string"]
    tops, exts = _scope()
    parts = rel.split("/")
    if rel.startswith("/") or "\\" in rel or any(p in ("", ".", "..") for p in parts):
        return [f"file {rel!r}: not a clean relative path"]
    if parts[0] not in tops:
        return [f"file {rel!r}: outside the v2 author scope {tops}"]
    is_file_top = Path(parts[0]).suffix != ""         # Meta.json · Setup_Flags.json are files, the rest folders
    if (len(parts) == 1) != is_file_top:
        return [f"file {rel!r}: outside the v2 author scope"]
    if Path(rel).suffix not in exts or rel.endswith(".tmp"):
        return [f"file {rel!r}: extension not one of {exts}"]
    return []


def write_errors(w) -> list:
    """One Write (§2): exactly file/key/value/address/big · file in scope · a non-JSON file is written whole as text ·
    a World/rules/<kind>.json write names a known kind and a key (it goes through rulebook.lock)."""
    if not isinstance(w, dict):
        return ["write: not an object"]
    errs = []
    miss = [k for k in WRITE_KEYS if k not in w]
    extra = [k for k in w if k not in WRITE_KEYS and k not in WRITE_OPTIONAL]
    if miss:
        errs.append(f"write: missing {miss}")
    if extra:
        errs.append(f"write: unexpected {extra}")
    f, key = w.get("file"), w.get("key")
    errs += scope_errors(f)
    from web.v2 import agedoor
    errs += agedoor.mark_errors(None, f, key, w.get("value"))
    if not isinstance(key, str):
        errs.append("key: not a string")
    elif key and any(not p for p in key.split(".")):
        errs.append(f"key {key!r}: empty part")
    a = w.get("address")
    if not (isinstance(a, dict) and all(isinstance(a.get(x), str) and a.get(x) for x in ("th", "en"))):
        errs.append("address: needs non-empty th and en")
    if "big" in w and not isinstance(w.get("big"), bool):
        errs.append("big: not a boolean")
    b = w.get("bundle")
    if b is not None and not (isinstance(b, dict) and isinstance(b.get("id"), str) and b["id"]
                              and isinstance(b.get("head"), bool)):
        errs.append("bundle: needs a non-empty id and a boolean head")
    try:
        json.dumps(w.get("value"), ensure_ascii=False)
    except Exception:
        errs.append("value: not JSON")
    if isinstance(f, str) and not errs:
        if not f.endswith(".json"):
            if key != "":
                errs.append(f"{f}: a text file is written whole (key must be \"\")")
            if not (w.get("value") is None or isinstance(w.get("value"), str)):
                errs.append(f"{f}: a text file takes a string (or None)")
        elif key == "" and not (w.get("value") is None or isinstance(w.get("value"), dict)):
            errs.append(f"{f}: a whole JSON file takes an object (or None)")
        from . import src as SRC
        kind = SRC.rules_kind(f)
        if kind is not None:
            from .. import rulebook as RB
            if kind not in RB.kinds():
                errs.append(f"{f}: unknown rule kind {kind!r}")
            if not key:
                errs.append(f"{f}: a rule is written one key at a time (rulebook.lock)")
    return errs


# ── §1.2 · READS ─────────────────────────────────────────────────────────────────────────────────────
def read_errors(r) -> list:
    if not isinstance(r, str) or not r:
        return [f"read {r!r}: not a string"]
    if r in ("meta", "actors", "places", "opening", "factions", "powers", "bodies", "races", "race_library", "catalog", "plot", "people", "book", "schedule",
             "entities", "days", "vars", "unlocks", "unlock_presets", "special_marks", "all_marks", "mark_presets", "wardrobe", "lewd", "poses", "props", "life", "short_plan", "lore_index"):
        return []
    head, _, rest = r.partition(":")
    if head == "draft":
        return [] if rest in DRAFTS else [f"read {r!r}: draft is one of {DRAFTS}"]
    if head == "rules":
        from .. import rulebook as RB
        return [] if rest in RB.kinds() else [f"read {r!r}: unknown rule kind"]
    if head == "actor":
        aid, _, f = rest.partition(":")
        ok = bool(re.fullmatch(r"[A-Za-z0-9_\-]+|@", aid or "")) and bool(re.fullmatch(r"[A-Za-z0-9_\-]+", f or ""))
        return [] if ok else [f"read {r!r}: actor:<id|@>:<file>"]
    if head == "file":
        return [f"read {r!r}: {e}" for e in scope_errors(rest)]
    return [f"read {r!r}: unknown reader"]


READERS = ("meta", "draft:<world|pc|npc|plot>", "rules:<kind>", "actor:<id|@>:<file>", "actors", "places", "opening",
           "factions", "powers", "bodies", "races", "race_library", "catalog", "plot", "people", "book", "schedule", "entities", "days",
           "vars", "unlocks", "unlock_presets", "special_marks", "all_marks", "mark_presets", "wardrobe", "lewd", "poses", "props", "life", "short_plan", "lore_index", "file:<rel>")


def now_of(db) -> int:
    """The game minute now (0 before the first turn) — the one the Wingman's live readers read at."""
    try:
        import web.app as A_
        return int(A_.absolute_minutes(A_.load_index(Path(db))) or 0) if A_.all_logged_turns(Path(db)) else 0
    except Exception:
        return 0


def _json_or_none(fp: Path):
    if not fp.is_file():
        return None
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return None


def _pending_cards(db, top: str, fname: str) -> dict:
    """8B-B5 · {id: {key: after}} of the things waiting cards in this save would create under World/<top>/<id>/<fname>.
    A round runs its skills one after another and each one's cards go to pending at once — so /อ่านโลก's law skill sees
    the factions its faction skill just proposed (it dropped every book as "a faction nobody has" when only confirmed
    files counted — found on the real model, 10-09). Rows built from these say pending: True."""
    try:
        from . import cards as C
        rows = C.pending(db) or []
    except Exception:
        return {}
    out = {}
    for c in rows:
        parts = str(c.get("file") or "").split("/")
        if c.get("status") == "pending" and len(parts) == 4 and parts[:2] == ["World", top] and parts[3] == fname:
            if c.get("key"):
                out.setdefault(parts[2], {})[c["key"]] = c.get("after")
            elif isinstance(c.get("after"), dict):
                out.setdefault(parts[2], {}).update(c["after"])
    return out


def _run_overlay(db, rel: str, d, run):
    """8D · a person's file as THIS round will leave it: the round's own waiting cards on that file laid over what is on
    disk (top-level keys). Two skills of one press that write the same key (/ของติดตัว's carried rows · /อาชีพ's shop
    stock — both items.json `rows`) would otherwise each be built from the disk, and the one confirmed second would
    erase the other. Only the same run: a card left waiting from an older round is the author's to decide, not a fact."""
    if not run:
        return d
    try:
        from . import cards as C
        rows = [c for c in C.pending(db) or [] if c.get("run") == run and c.get("status") == "pending"
                and c.get("file") == rel and c.get("key") and "." not in str(c["key"])]
    except Exception:
        return d
    if not rows:
        return d
    d = dict(d) if isinstance(d, dict) else {}
    for c in rows:
        if c.get("after") is None:
            d.pop(c["key"], None)
        else:
            d[c["key"]] = c["after"]
    return d


def _run_cards(db, run) -> list:
    """This run's waiting cards (none without a run)."""
    if not run:
        return []
    try:
        from . import cards as C
        return [c for c in C.pending(db) or [] if c.get("run") == run and c.get("status") == "pending"]
    except Exception:
        return []


def _run_people(db, run) -> dict:
    """{id: {name, role}} of the people this run's waiting cards would create (Actors/<id>/identity.json)."""
    if not run:
        return {}
    try:
        from . import cards as C
        rows = C.pending(db) or []
    except Exception:
        return {}
    out = {}
    for c in rows:
        parts = str(c.get("file") or "").split("/")
        if c.get("run") == run and c.get("status") == "pending" and len(parts) == 3 and parts[0] == "Actors" \
                and parts[2] == "identity.json":
            if c.get("key") in ("name", "role"):
                out.setdefault(parts[1], {})[c["key"]] = c.get("after")
            elif not c.get("key") and isinstance(c.get("after"), dict):      # PLOTFIX 12-26 · a new person is ONE card, the whole file
                out.setdefault(parts[1], {}).update({k: c["after"][k] for k in ("name", "role") if c["after"].get(k)})
    return {k: v for k, v in out.items() if v.get("name")}


def _world_facts(db) -> dict:
    """WORLDLINE 12-29 · the lasting facts a beat may rest on ({"c": "world"}) · nothing without a timeline."""
    from web.v2 import worldline as WL
    doc = WL.load(db)
    return {"world": {s["id"]: {"text": s["text"], "on": s.get("on")} for s in doc["standing"]}} if doc else {}


def gather(db, reads, who=None, run=None) -> dict:
    """{read: value} for each read (§1.2). An unknown read raises ValueError — validate() turns it red first.
    8D · `actor:@:<file>` = the person this call is about (`who` — the NPC room works on one person per call); no `who`
    (a new person) or no such file = None."""
    db = Path(db)
    out = {}
    for r in reads or []:
        e = read_errors(r)
        if e:
            raise ValueError("; ".join(e))
        head, _, rest = r.partition(":")
        if r == "meta":
            out[r] = _json_or_none(db / "Meta.json") or {}
        elif head == "draft":
            fp = db / "PP_Page" / f"{rest}_setting.md"
            out[r] = fp.read_text(encoding="utf-8") if fp.is_file() else ""
        elif head == "rules":
            from .. import rulebook as RB
            out[r] = RB.get(db, rest)
        elif head == "actor":
            aid, _, f = rest.partition(":")
            if aid == "@":
                aid = who if isinstance(who, str) and WHO_RE.fullmatch(who or "") else None
            out[r] = _run_overlay(db, f"Actors/{aid}/{f}.json", _json_or_none(db / "Actors" / aid / f"{f}.json"), run) \
                if aid else None
        elif r == "actors":
            rows = []
            d = db / "Actors"
            for a in sorted(d.iterdir()) if d.is_dir() else []:
                card = _json_or_none(a / "identity.json")
                if isinstance(card, dict):
                    aid = card.get("id") or a.name
                    rows.append({"id": aid, "name": card.get("name") or aid,
                                 "role": card.get("role") or ("pc" if aid == "pc" else "")})
            # 8D (real model, 10-09): a press that makes a mother and her daughter runs /ความสัมพันธ์ before either card is
            # on disk — the daughter was "someone with no card" and the family tie was dropped. People this round is making
            # (its own waiting identity cards) count as people, marked pending.
            have_ = {x["id"] for x in rows}
            for aid, c in _run_people(db, run).items():
                if aid not in have_:
                    rows.append({"id": aid, "name": c.get("name") or aid, "role": c.get("role") or "", "pending": True})
            out[r] = rows
        elif r == "places":
            from .. import atlas
            have = atlas.load_places(db)
            out[r] = [{"id": pid, "name": p.get("name") or pid, "parent": p.get("parent")} for pid, p in have.items()]
            out[r] += [{"id": pid, "name": p.get("name") or pid, "parent": p.get("parent"), "pending": True}
                       for pid, p in _pending_cards(db, "places", "place.json").items() if pid not in have]
        elif r == "opening":
            out[r] = _json_or_none(db / "World" / "opening.json") or {}
        elif r == "entities":                       # RSET 10-13 · everything /ลบ can remove, by name (refs.index)
            from .. import refs as REFS
            out[r] = REFS.index(db)
        elif r == "factions":                       # 8B · World/factions/<id>/faction.json, as the factions skill sees them
            d = db / "World" / "factions"
            out[r] = [{k: c.get(k) for k in ("id", "name", "kind", "relations", "ranks")} | {"id": c.get("id") or f.name}
                      for f in (sorted(d.iterdir()) if d.is_dir() else [])
                      for c in [_json_or_none(f / "faction.json")] if isinstance(c, dict)]
            have = {x["id"] for x in out[r]}
            mine = {str(c.get("file") or "").split("/")[2] for c in _run_cards(db, run)
                    if str(c.get("file") or "").startswith("World/factions/") and str(c.get("file")).endswith("/faction.json")}
            out[r] += [{k: c.get(k) for k in ("name", "kind", "relations", "ranks")} | {"id": fid, "pending": True}
                       | ({"mine": True} if fid in mine else {})       # BOOK BK3 · made earlier in THIS press (a delegated row)
                       for fid, c in _pending_cards(db, "factions", "faction.json").items() if fid not in have]
        elif r == "powers":                         # 8B · World/powers/<id>.json (powers.all_)
            from .. import powers as PW
            out[r] = [{k: p.get(k) for k in ("id", "name", "part", "kind", "level", "types", "override")} | {"id": p.get("id") or pid}
                      for pid, p in PW.all_(db).items()]
        elif r == "catalog":                        # 8C-C3 · what the world sells/holds (items.catalog) + the money id
            from .. import items as IT
            kinds = dict(IT.catalog(db))
            for rel in sorted({c.get("file") for c in _run_cards(db, run) if str(c.get("file") or "").startswith("World/catalog/")}):
                for k in (_run_overlay(db, rel, None, run) or {}).get("items") or []:   # BOOK BK3 · made earlier in this press
                    if isinstance(k, dict) and k.get("id"):
                        kinds[k["id"]] = k
            out[r] = {"items": [{k: v.get(k) for k in ("id", "name", "cat", "slots", "price", "price_tier", "tags")}
                                for v in kinds.values() if v.get("id") != IT.economy()["money"]["id"]],
                      "money": IT.economy()["money"]["id"],
                      "units": [{"th": u.get("th"), "v": u.get("v")} for u in IT.currency(db).get("units") or []]}
        elif r == "plot":                           # 8E · the plot as the machine holds it (both layers + what play did)
            from .. import plot as PL
            st = PL.load_state(db)
            out[r] = {"arcs": PL.load_arcs(db), "beats": PL.load_beats(db),
                      "state": {k: v.get("s") for k, v in st["beats"].items()},
                      "functions": {k: {"th": v.get("th"), "roles": list((v.get("roles") or {}))}
                                    for k, v in PL.table(db)["functions"].items()}, **_world_facts(db)}
        elif r == "bodies":                         # K3b · the body files that exist (app-wide) — what body_as may name
            from ..bodies import rules
            out[r] = [{"id": k, "label": (v or {}).get("label"), "has": (v or {}).get("has")}
                      for k, v in rules().registry.races.items() if not k.startswith("_")]
        elif r == "race_library":                   # NR-b · the library race sheets, one compact line each (like · filling unspoken parts)
            from .. import races as RACES
            out[r] = RACES.library()
        elif r == "races":                          # K3b · this world's races + the races its people's cards name
            from .. import races as RACES
            used = sorted({str(a.get("race")) for a in (out.get("actors") or []) if a.get("race")} |
                          {str(c.get("race")) for f in ((db / "Actors").iterdir() if (db / "Actors").is_dir() else [])
                           for c in [_json_or_none(f / "identity.json")] if isinstance(c, dict) and c.get("race")})
            out[r] = {"declared": RACES.table(db), "on_cards": used}
        elif r == "people":                         # W8 · the PC + everyone, one line each (age · role · home · about) —
            from . import chat as CH                 # what v1's opening drafter saw and v2's did not
            out[r] = CH.people_block(db)
        elif r == "schedule":                       # W9 · the clock now + the cards on it (what /กำหนดการ builds on)
            from web.v2 import schedule as SCH_
            try:
                import web.app as A_
                now = int(A_.absolute_minutes(A_.load_index(db)) or 0) if A_.all_logged_turns(db) else 0
            except Exception:
                now = 0
            out[r] = {"now_min": now, "now_day": now // 1440 + 1,
                      "cards": [{"id": c.get("id"), "kind": c.get("kind"), "what": c.get("what"), "state": c.get("state"),
                                 "day": int(c["due_min"]) // 1440 + 1 if c.get("due_min") is not None else None}
                                for c in SCH_.active(db).values()]}
        elif r == "days":                           # 10-14 CHK ② · story day ↔ date in words (worldcal.story_days)
            from .. import worldcal as WC
            try:
                import web.app as A_
                now = int(A_.absolute_minutes(A_.load_index(db)) or 0) if A_.all_logged_turns(db) else 0
            except Exception:
                now = 0
            out[r] = WC.story_days(db, now // 1440 + 1)
        elif r == "vars":                           # UNLK · the registries as they are (vars · effects) — never a typed list
            from .. import vars as V, effects as E
            meta = _json_or_none(db / "Meta.json") or {}
            from .. import recipes as RC_
            out[r] = {"values": V.engine_lines(mature=meta.get("mature") is True), "effects": E.engine_lines(mature=meta.get("mature") is True),
                      "countable": V.countable(mature=meta.get("mature") is True),
                      "recipes": RC_.lines(mature=meta.get("mature") is True)}      # MKUL MK2a · the phrase book
        elif r == "unlocks":                        # UNLK · this person's unlocks now + how far each one is (read-only)
            from .. import unlock as UL
            from ..scene import Save as _S
            out[r] = None if not who else {"defs": UL.defs(db, who),
                                           "progress": [{k: v for k, v in p.items() if k in ("id", "name", "on", "done", "now", "when_th")}
                                                        for p in UL.progress(_S(db), who, now_of(db))]}
        elif r == "unlock_presets":                 # UNLK · the ready-made shapes (data, numbers the author may change)
            fp_ = Path(__file__).resolve().parents[1] / "data" / "core" / "unlock_presets.json"
            out[r] = (_json_or_none(fp_) or {}).get("presets") or {}
        elif r == "special_marks":                          # MARK · this person's special marks now (read-only)
            from .. import marks as MK
            from ..scene import Save as _S
            out[r] = None if not who else {"defs": MK.defs(db, who),
                                           "progress": [{k: v for k, v in p.items() if k in ("id", "name", "on", "n", "when_th", "off", "sw_th")}
                                                        for p in MK.progress(_S(db), who, now_of(db))]}
        elif r == "short_plan":                     # PLANSHORT P7 · this person's plans now (author's + the one running)
            from .. import shortplan as SP
            out[r] = None if not who else {"defs": SP.defs(db, who), "now": SP.state(db, who) or {}}
        elif r == "life":                           # 10-20 UNLK2 · what an unlock may move a life to (routine · home · job · …)
            from .. import vars as V_, jobs as J_, factions as FA_, goals as GO_, items as I_, wardrobe as WD_, routine as R_
            from ..scene import Save as _S
            sv, now_ = _S(db), now_of(db)
            cx_ = V_.Cx(sv, now_)
            w_ = who if who_ok(who) else None
            r_ = R_.load(sv, w_, now_ // 1440) if w_ else {}
            kind_ = R_.day_kind(sv, r_, now_ // 1440) if r_ else None
            out[r] = {"places": {p: sv.place_name(p) for p in sorted(sv.places)}, "place_fns": list(R_.FNS),
                      "slot_acts": sorted(R_.SLOT_ACTS), "day_words": R_.DAY_WORDS,
                      "week": V_.week_words(cx_), "day_kinds": V_.daykind_words(cx_), "dayparts": V_._dayparts(cx_),
                      "jobs": {j: d.get("name") or j for j, d in J_.world_jobs(db).items()},
                      "factions": {f: (d or {}).get("name") or f for f, d in FA_.all_(db).items()},
                      "goal_kinds": {k: (v or {}).get("th") or k for k, v in GO_.table()["kinds"].items()},
                      "items": " · ".join(f"{k}={(v or {}).get('name') or k}" for k, v in list(I_.catalog(db).items())[:150]),
                      "who": w_, "looks": {k: d.get("name") or k for k, d in WD_.defs(db, w_).items()} if w_ else {},
                      "today": {"kind": kind_, "slots": (r_.get("days") or {}).get(kind_) if r_ else None,
                                "places": (r_ or {}).get("places")} if w_ else None}
        elif r == "all_marks":                              # MARKSW · everyone's special marks (an unlock may switch anyone's)
            from .. import marks as MK
            out[r] = {w_: {m: (d.get("name") or m) + (" (ปิดไว้ก่อน)" if d.get("start_off") else "") for m, d in MK.defs(db, w_).items()}
                      for w_ in MK.owners(db)}
        elif r == "wardrobe":                       # 10-18 WARDROBE · this person's looks + what is on now (no who = the PC room)
            from .. import wardrobe as WD
            from ..scene import Save as _S
            w_ = who if isinstance(who, str) and WHO_RE.fullmatch(who or "") else "pc"
            sv = _S(db)
            out[r] = {"who": w_, "home": (sv.actors.get(w_) or {}).get("home") if w_ != "pc" else
                      __import__("web.v2.skipper", fromlist=["x"]).base_of(sv),
                      "looks": WD.defs(db, w_), "now": WD.current(sv, w_, now_of(db)),
                      "seasons": __import__("web.v2.vars", fromlist=["x"]).season_words(
                          __import__("web.v2.vars", fromlist=["x"]).Cx(sv, 0))}
        elif r == "lewd":                           # 10-19 LEWD · the acts (table + the world's) · this person's settings now
            from .. import lewd as LW
            from ..scene import Save as _S
            sv, now_ = _S(db), now_of(db)
            w_ = who if who_ok(who) else None
            out[r] = {"acts": [{k: v for k, v in a.items() if k in ("id", "th", "size", "group", "where", "target_state", "covert",
                                                                   "release", "needs_bold", "world")} for a in LW.acts(db).values()],
                      "words": LW.words(), "world": (_json_or_none(LW.world_fp(db)) or {}),
                      "who": w_, "set": LW.cfg(db, w_) if w_ else None,
                      "chance": LW.chance(sv, w_, now_) if w_ and LW.can_lewd(sv, w_, now_) else None,
                      "household": [{"id": x, "name": sv.name(x)} for x in LW.household(sv, w_, now_)] if w_ else []}
        elif r == "poses":                          # POSES 10-19 · the catalog (table + the world's) by category · this person's prefs
            from .. import poses as PO
            w_ = who if who_ok(who) else None
            by = {}
            for k, v in PO.poses(db).items():
                by.setdefault(v.get("cat"), []).append(f"{k}={v.get('en')}")
            out[r] = {"cats": {k: v["th"] for k, v in PO.cats().items()}, "poses": {c: " · ".join(v) for c, v in by.items()},
                      "bodytraits": {k: v["th"] for k, v in PO.table()["bodytraits"].items()},
                      "world": (_json_or_none(PO.world_fp(db)) or {}), "who": w_,
                      "prefs": PO.prefs(db, w_) if w_ else None}
        elif r == "props":                          # POSES ⑧ · supports (table + the world's) · id = th (h cm)
            from .. import poses as PO
            out[r] = {"props": " · ".join(f"{k}={v.get('th')}({v.get('h')})" for k, v in PO.all_props(db).items()),
                      "world": (_json_or_none(Path(db) / "World" / "props.json") or {})}
        elif r == "mark_presets":                   # MARK · ready-made marks (v1 ahegao · blanked · overstim …)
            from .. import marks as MK
            out[r] = {k: v for k, v in MK.presets().items() if k != "src"}
        elif r == "lore_index":                     # BOOK BK2 · every entry short (id · topic · title · 200 chars) — /จัดหมวด
            from . import chat as CH                 # sorts 142 entries without sending 197 KB of text
            out[r] = CH.book_index(db)
        elif r == "book":                           # W8 · the world book as the talker reads it (full while it fits)
            from . import chat as CH
            out[r] = CH.world_book(db, cap=CH.WORLD_BOOK_CAP_IMPORT)
        elif head == "file":
            fp = db / rest
            if rest.endswith(".json"):                # BOOK BK3 · as this press leaves it (a delegated row wrote it first)
                out[r] = _run_overlay(db, rest, _json_or_none(fp), run)
            else:
                out[r] = fp.read_text(encoding="utf-8") if fp.is_file() else None
    return out


# ── validate ─────────────────────────────────────────────────────────────────────────────────────────
def _i18n_errors(part, v) -> list:
    if not isinstance(v, dict) or not all(isinstance(v.get(x), str) and v.get(x).strip() for x in ("th", "en")):
        return [f"{part}: needs non-empty th and en"]
    return []


def validate(skill, others=None) -> list:
    """Every problem of one skill ([] = good). `others` = the skills of its room to check twin names against
    (default: the room as load() finds it — the skill itself, same id, is not its own twin)."""
    if not isinstance(skill, Skill):
        skill = from_module(skill)
    errs = [f"missing {p}" for p in skill.missing]
    if not (isinstance(skill.id, str) and re.fullmatch(r"[a-z0-9_]+", skill.id or "")):
        errs.append(f"ID {skill.id!r}: ascii [a-z0-9_]+")
    if skill.room not in ROOMS:
        errs.append(f"ROOM {skill.room!r}: one of {ROOMS}")
    elif skill.folder and skill.folder != skill.room:
        errs.append(f"ROOM {skill.room!r}: the file sits in skills/{skill.folder}/")
    for part in ("name", "group", "desc"):
        errs += _i18n_errors(part.upper(), getattr(skill, part))
    if isinstance(skill.desc, dict) and any("\n" in str(v) for v in skill.desc.values()):
        errs.append("DESC: one line")
    if not isinstance(skill.reads, list):
        errs.append("READS: not a list")
    else:
        for r in skill.reads:
            errs += read_errors(r)
    if skill.kind not in KINDS:
        errs.append(f"KIND {skill.kind!r}: one of {KINDS}")
    passive = skill.kind in ("read", "draft")       # no model call of its own → no prompt, no proposal
    if skill.kind == "read" and not callable(skill.answer):
        errs.append("answer: a read skill needs answer(db, ctx)")
    if skill.kind == "draft" and not any(isinstance(r, str) and r == f"draft:{skill.room}" for r in skill.reads or []):
        errs.append(f"READS: a draft skill reads draft:{skill.room}")
    if passive and skill.prompt is None:
        pass
    elif not (isinstance(skill.prompt, str) and skill.prompt):
        errs.append("PROMPT: not a path")
    elif not (PROMPT_DIR / skill.prompt).is_file():
        errs.append(f"PROMPT {skill.prompt!r}: no file under Prompts/v2/Wingman/")
    if not isinstance(skill.schema, dict):
        errs.append("SCHEMA: not an object")
    if skill.gate not in GATES:
        errs.append(f"GATE {skill.gate!r}: one of {GATES}")
    if not isinstance(skill.example, dict):
        errs.append("EXAMPLE: not an object")
    elif isinstance(skill.schema, dict):
        errs += [f"EXAMPLE {e}" for e in schema_errors(skill.schema, skill.example)]
    if not callable(skill.fn):
        errs.append("to_writes: not callable")
    elif isinstance(skill.example, dict):
        try:
            ws = skill.fn(skill.example, {"db": None, "room": skill.room, "skill": skill.id, "lang": "th",
                                          "who": SAMPLE_WHO if skill.room == "npc" else None,
                                          "reads": {r: None for r in (skill.reads or []) if isinstance(r, str)}})
        except Exception as e:
            ws = None
            errs.append(f"to_writes(EXAMPLE) raised {type(e).__name__}: {e}")
        else:
            if passive:
                if ws != []:
                    errs.append(f"to_writes(EXAMPLE): a {skill.kind} skill writes nothing (must be [])")
            elif not isinstance(ws, list) or not ws:
                errs.append("to_writes(EXAMPLE): not a non-empty list of Writes")
            else:
                for i, w in enumerate(ws):
                    errs += [f"to_writes(EXAMPLE)[{i}] {e}" for e in write_errors(w)]
    # twin names in the room — th and en both (the / menu types either)
    if skill.room in ROOMS:
        room = others if others is not None else load().get(skill.room, {})
        rows = room.values() if isinstance(room, dict) else room
        for o in rows:
            if o is skill or (o.id == skill.id and o.module == skill.module):
                continue
            if o.id == skill.id:
                errs.append(f"ID {skill.id!r}: twin in room {skill.room}")
            for lang in ("th", "en"):
                a = (skill.name or {}).get(lang) if isinstance(skill.name, dict) else None
                b = (o.name or {}).get(lang) if isinstance(o.name, dict) else None
                if a and b and a.strip().lower() == b.strip().lower():
                    errs.append(f"NAME.{lang} {a!r}: twin of {o.id!r} in room {skill.room}")
    return errs
