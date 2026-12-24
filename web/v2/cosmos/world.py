"""MAPGEN G5 · the cosmos of ONE campaign (opt-in): which saves have it, its rules / ship / pins / overrides / born files, and the
galaxy + civilization the seed makes for it (cached in memory, and on disk under Cache/cosmos/<seed>/ — deletable, recomputable).

    World/cosmos/rules.json       {"pack", "n_systems", "tech", "seed"?, "sliders"?, "override"?, "params"?}   <- its presence turns the cosmos ON
    World/cosmos/pins.json        {"pins": {place_id: {"sys": i, "x", "y", ...}}}   hand-made places the generator sits (never moves them)
    World/cosmos/overrides.json   {"touched": {place_id: {...}}, "heard": {ref: {...}}, "maps": [...], "npc_ships": {...}, "flown": [lane index]}
    World/cosmos/map_tiers.json   (armband, optional) this world's map tiers: replaces the default rows of data/cosmos/map_tiers.json (SPACE3D S2)
    World/cosmos/born.json        {"born": [{id, name, who, turn, plot}]}   places the story made up (Q17), locked at once
    World/cosmos/ship.json        {"range_ly", "tank", "fuel" (null = unlimited), "crew": [...]}

No World/cosmos/rules.json  =>  enabled() is False and NOTHING in this package is consulted: the old behaviour, byte for byte.
Nothing here names a place or a campaign.
"""
import json
import re
from pathlib import Path

from ..scene import read, write, PC
from . import packs

DIRN = "cosmos"
RULES_DEFAULT = {"pack": "spaceopera", "n_systems": 2000, "tech": "interstellar", "sliders": {}, "override": None, "params": None, "seed": None}
SYS_RE = re.compile(r"^cs(?P<i>\d+)(?:_(?P<b>.+))?$")


def dir_of(db) -> Path:
    return Path(db) / "World" / DIRN


def enabled(db) -> bool:
    return (dir_of(db) / "rules.json").is_file()


def _rd(db, name, default):
    d = read(dir_of(db) / name, None)
    return default if d is None else d


# ── the files ───────────────────────────────────────────────────────────────────────────────────
def rules(db) -> dict:
    r = dict(RULES_DEFAULT)
    r.update({k: v for k, v in (_rd(db, "rules.json", {}) or {}).items() if k != "schema"})
    return r


def seed(db) -> str:
    r = rules(db)
    if r.get("seed"):
        return str(r["seed"])
    return str((read(Path(db) / "Turn" / "index.json", {}) or {}).get("seed") or "0")


def pins(db) -> dict:
    return dict((_rd(db, "pins.json", {}) or {}).get("pins") or {})


def overrides(db) -> dict:
    d = _rd(db, "overrides.json", {}) or {}
    return {"touched": dict(d.get("touched") or {}), "heard": dict(d.get("heard") or {}), "maps": list(d.get("maps") or []),
            "npc_ships": dict(d.get("npc_ships") or {}), "anchor_gate": dict(d.get("anchor_gate") or {}),
            "flown": [int(x) for x in (d.get("flown") or [])]}      # SPACE3D S2 · lane indices the PC has flown (armband worlds; [] otherwise)


def write_overrides(db, o: dict):
    if not o.get("flown"):                              # SPACE3D S2 · an empty list is not written: a disc campaign's file stays as it was
        o = {k: v for k, v in o.items() if k != "flown"}
    write(dir_of(db) / "overrides.json", o)


def born(db) -> list:
    return list((_rd(db, "born.json", {}) or {}).get("born") or [])


def write_born(db, rows: list):
    write(dir_of(db) / "born.json", {"born": rows})


def ship(db) -> dict:
    """The player's ship. No ship.json = a stock ship with a full tank of the pack's. fuel None = unlimited."""
    c = ctx(db)
    f = c.pack.get("fuel") or {}
    jr = (c.pack["tables"]["travel"].get("jump_range_ly") or {}).get("default", 7)
    s = {"range_ly": float(jr), "tank": f.get("tank"), "fuel": f.get("tank"), "crew": [], "aboard": None, "per_ly": float(f.get("per_ly", 1.0))}
    d = _rd(db, "ship.json", None)
    if d:
        for k in ("range_ly", "tank", "crew", "aboard", "per_ly", "profile", "warmup_min", "charge_h"):
            if k in d:
                s[k] = d[k]
        if "fuel" in d:
            s["fuel"] = d["fuel"]                      # an explicit null stays null: unlimited
        prof = (c.pack["tables"].get("ship_profiles") or {}).get(s.get("profile")) if s.get("profile") else None
        if isinstance(prof, dict):
            for k, v in prof.items():
                if k in ("range_ly", "tank", "per_ly", "warmup_min", "charge_h", "flight_au_day", "flight_h_per_au", "lane_ly_h") and k not in (d or {}):
                    s.setdefault(k, v)
    return s


def write_ship(db, s: dict):
    write(dir_of(db) / "ship.json", {k: s.get(k) for k in ("range_ly", "tank", "fuel", "crew", "aboard", "per_ly", "profile", "warmup_min", "charge_h")})


# ── the generated cosmos (memory-cached) ────────────────────────────────────────────────────────
_CTX = {}


class Ctx:
    def __init__(self, db):
        from . import galaxy, civ
        self.db = Path(db)
        r = rules(db)
        self.rules = r
        self.seed = seed(db)
        self.pack = packs.load_pack(r["pack"], override=r.get("override"), sliders=r.get("sliders") or None)
        cache = self.db / "Cache" / DIRN / self.seed
        self.g = galaxy.build(self.seed, int(r["n_systems"]), self.pack, r.get("params"), cache)
        self.cg = civ.galaxy_civ(self.g, self.pack, None, cache)
        self._names = None
        self._sys = {}

    def name_of(self, i: int) -> str:
        """The name of system i: a pin's own place name when a hand-made place sits on it, else the generated one."""
        p = self.pinned_by_sys().get(int(i))
        return (p or {}).get("name") or self.g.name(i)

    def pinned_by_sys(self) -> dict:
        out = {}
        for pid, p in pins(self.db).items():
            if isinstance(p, dict) and p.get("sys") is not None and not p.get("body") and p.get("at", "is") == "is":      # STARTPIN · a ship in open space is not the system
                out[int(p["sys"])] = dict(p, place=pid)
        return out

    def pinned_anchor(self, i: int):
        """COSMOSVAR B2 · an author-pinned jump point of system i: pins.<key>.anchor with key 'cs<i>' or {sys: i}"""
        for k, p in pins(self.db).items():
            if not isinstance(p, dict) or not isinstance(p.get("anchor"), dict):
                continue
            si = p.get("sys")
            if si is None:
                r = ref_of_id(str(k))
                si = r["sys"] if r and not r.get("body") else None
            if si is not None and int(si) == int(i):
                return p["anchor"]
        return None

    def system(self, i: int) -> dict:
        if i not in self._sys:
            from . import stellar
            self._sys[i] = stellar.from_galaxy(self.g, i, self.pack, anchor=self.pinned_anchor(i))
        return self._sys[i]

    def names_index(self) -> dict:
        """{normalized name: ref} over every system and (lazily, per system looked up) body — built once per context."""
        if self._names is None:
            idx = {}
            for i in range(self.g.n):
                idx.setdefault(norm(self.g.name(i)), {"sys": i})
            for i, p in self.pinned_by_sys().items():
                if p.get("name"):
                    idx[norm(p["name"])] = {"sys": i}
            self._names = idx
        return self._names


def ctx(db) -> Ctx:
    r = json.dumps(rules(db), sort_keys=True, default=str)
    key = (str(db), seed(db), r, json.dumps(pins(db), sort_keys=True, default=str))
    c = _CTX.get(str(db))
    if c is None or c[0] != key:
        if len(_CTX) > 6:
            _CTX.clear()
        c = _CTX[str(db)] = (key, Ctx(db))
    return c[1]


def drop_cache(db=None):
    if db is None:
        _CTX.clear()
    else:
        _CTX.pop(str(db), None)


# ── ids and names ───────────────────────────────────────────────────────────────────────────────
def norm(s) -> str:
    s = re.sub(r"\s+", "", str(s or "")).lower()
    for w in ("ระบบดาว", "ระบบ", "ดาวเคราะห์", "ดาว", "สถานี"):
        if s.startswith(w) and len(s) > len(w) + 1:
            s = s[len(w):]
            break
    return s


def sys_pid(i: int) -> str:
    return f"cs{int(i)}"


def body_pid(i: int, body: str) -> str:
    return f"cs{int(i)}_{body}"


def ref_of_id(pid: str):
    """'cs12' -> {"sys": 12} · 'cs12_p3' -> {"sys": 12, "body": "p3"} · anything else None. (The id is the whole address.)"""
    m = SYS_RE.match(str(pid or ""))
    if not m:
        return None
    r = {"sys": int(m.group("i"))}
    if m.group("b"):
        r["body"] = m.group("b")
    return r


def pid_of_ref(ref: dict) -> str:
    return body_pid(ref["sys"], ref["body"]) if ref.get("body") else sys_pid(ref["sys"])


def sys_of(save, pid: str):
    """The galaxy system a place stands in: its own pin/cosmos address, or the nearest ancestor's. None = in no known system."""
    from .. import atlas
    pn = pins(save.db)
    for q in atlas.chain(save, pid):
        c = (save.places.get(q) or {}).get("cosmos") or {}
        if c.get("sys") is not None:
            return int(c["sys"])
        if q in pn and pn[q].get("sys") is not None and not pn[q].get("at"):      # STARTPIN · a deep pin speaks through the card (pinaddr.attach): a ship that left it is free
            return int(pn[q]["sys"])
    return None
