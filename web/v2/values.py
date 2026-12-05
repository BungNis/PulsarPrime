"""v2 1.3 · the value registry — kind 4 × owner 4, assembled per campaign in layers.

A value is one row: {"id","kind","owner","range","init","bands","narr_from","worse","part_of",
"layer","race_dep","derive","step_max","day_cap","label","src"}.

Layers, later wins, only on the fields a later layer may touch:
    core → enabled modules → race (per race) → world → author
A disabled module's values do not exist — not 0, absent — and every link that names them sleeps.
A race_dep value comes from the race template only: the core row may not give it a start value
("no human numbers in the code"), and a race that does not list it simply does not have it.

Numbers are Fractions end to end (see walker.py: splitting a walk must not change a single byte),
and serialise as int, or "a/b" when they are not whole.
"""
from fractions import Fraction

KINDS = ("meter", "ladder", "counter", "flag")
OWNERS = ("actor", "faction", "place", "world")
PARTS = ("identity", "body")
# what a later layer may change on a row an earlier layer defined — never kind / owner: every link
# that names the value was written for that shape
OVERRIDABLE = {"label", "range", "init", "bands", "narr_from", "worse", "step_max", "day_cap", "src"}
LAYER_ORDER = ("core", "module", "race", "world", "author")


class RegistryError(Exception):
    pass


def num(x):
    """Any stored number → Fraction. Accepts int, float (exactly), "a/b", "1.5"."""
    if isinstance(x, Fraction):
        return x
    if isinstance(x, bool):
        return Fraction(int(x))
    if isinstance(x, (int, float)):
        return Fraction(x).limit_denominator(10**9) if isinstance(x, float) else Fraction(x)
    return Fraction(str(x))


def dump_num(x):
    """Fraction → JSON: int when whole, "a/b" otherwise (exact, and the same bytes every time)."""
    if isinstance(x, bool) or x is None:
        return x
    f = num(x)
    return int(f) if f.denominator == 1 else f"{f.numerator}/{f.denominator}"


def _check_row(row: dict, layer: str):
    for k in ("id", "kind", "owner", "part_of"):
        if k not in row and "derive" not in row:
            raise RegistryError(f"{layer}: value {row.get('id')!r} missing {k!r}")
    if row.get("kind") not in KINDS and "derive" not in row:
        raise RegistryError(f"{layer}: value {row['id']!r} bad kind {row.get('kind')!r}")
    if row.get("owner") not in OWNERS:
        raise RegistryError(f"{layer}: value {row['id']!r} bad owner {row.get('owner')!r}")
    if row.get("part_of") not in PARTS:
        raise RegistryError(f"{layer}: value {row['id']!r} part_of must be one of {PARTS}")
    if row.get("race_dep") and layer in ("core", "module") and "init" in row:
        raise RegistryError(f"{layer}: race_dep value {row['id']!r} may not carry a start value outside the race")


class Registry:
    """The assembled registry of one campaign. `for_race(r)` is the view an actor of that race sees."""

    def __init__(self, base: dict, races: dict, dormant: dict):
        self.base = base            # id → row after core/module/world/author (race_dep rows unresolved)
        self.races = races          # race id → race template dict
        self.dormant = dormant      # id → why it does not exist (module off …) — for `v2_rules check`
        self._views = {}

    def for_race(self, race: str | None) -> dict:
        key = race or ""
        if key in self._views:
            return self._views[key]
        tpl = self.races.get(race) if race else None
        view = {}
        for vid, row in self.base.items():
            if row.get("race_dep"):
                over = ((tpl or {}).get("values") or {}).get(vid)
                if over is None:
                    continue                    # this race does not have it — absent, not zero
                r = dict(row)
                for k, v in over.items():
                    if k not in OVERRIDABLE:
                        raise RegistryError(f"race {race}: may not change {k!r} of {vid!r}")
                    r[k] = v
                view[vid] = r
            else:
                view[vid] = row
        self._views[key] = view
        return view

    def get(self, vid: str, race: str | None = None):
        return self.for_race(race).get(vid)


def assemble(core: list, modules: dict, enabled: set, races: dict, world: list = (), author: list = ()) -> Registry:
    """core: [rows] · modules: {mod_id: [rows]} · enabled: {mod_id} · races: {race: template} ·
    world/author: [rows or partial overrides]."""
    base, dormant = {}, {}
    for row in core:
        _check_row(row, "core")
        if row["id"] in base:
            raise RegistryError(f"core: duplicate value {row['id']!r}")
        base[row["id"]] = dict(row, layer="core")
    for mod, rows in (modules or {}).items():
        for row in rows:
            if mod not in enabled:
                dormant[row["id"]] = f"module {mod} is off"
                continue
            _check_row(row, f"module:{mod}")
            if row["id"] in base:
                raise RegistryError(f"module {mod}: redefines {row['id']!r}")
            base[row["id"]] = dict(row, layer=f"module:{mod}")
    for layer, rows in (("world", world), ("author", author)):
        for row in rows or ():
            vid = row.get("id")
            if vid in base:
                for k in row:
                    if k == "id":
                        continue
                    if k not in OVERRIDABLE:
                        raise RegistryError(f"{layer}: may not change {k!r} of {vid!r} (only {sorted(OVERRIDABLE)})")
                merged = dict(base[vid]); merged.update({k: v for k, v in row.items() if k != "id"})
                base[vid] = merged
            elif vid in dormant:
                continue                        # a world may name a module that is off — it just sleeps
            else:
                _check_row(row, layer)
                base[vid] = dict(row, layer=layer)
    return Registry(base, dict(races or {}), dormant)


def band_of(row: dict, v) -> str:
    """The word for value v — the ONLY way a model ever sees a value (plan 1.3.1)."""
    bands = row.get("bands") or []
    if row.get("kind") == "flag":
        return ""
    word = ""
    x = num(v)
    for thr, w in sorted(bands, key=lambda b: num(b[0])):
        if x >= num(thr):
            word = w
    return word


def narrated(row: dict, v) -> bool:
    """Is this value's band loud enough for the Narrator (narr_from · worse direction)?"""
    nf = row.get("narr_from")
    if not nf:
        return True
    bands = sorted(row.get("bands") or [], key=lambda b: num(b[0]))
    words = [w for _t, w in bands]
    if nf not in words:
        return True
    cut = words.index(nf)
    cur = band_of(row, v)
    if cur not in words:
        return False
    i = words.index(cur)
    return i <= cut if row.get("worse") == "low" else i >= cut


def start_value(row: dict):
    if row.get("kind") == "flag":
        return bool(row.get("init", False))
    return num(row.get("init", 0))


def clamp(row: dict, v):
    if row.get("kind") == "flag":
        return bool(v)
    rng = row.get("range")
    x = num(v)
    if rng:
        lo, hi = num(rng[0]), num(rng[1])
        x = lo if x < lo else hi if x > hi else x
    if row.get("kind") in ("ladder", "counter"):
        x = Fraction(int(x))                   # steps and counts are whole
    return x
