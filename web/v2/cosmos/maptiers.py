"""SPACE3D S2 (12-19) · map tiers and what the PC knows of an ARMBAND galaxy (a disc galaxy has none of this: every function answers "all known").

    table(db)                       the tier table: data/cosmos/map_tiers.json, each tier replaced by World/cosmos/map_tiers.json's row when that file has one
    lanes(c)                        the lane classes of the galaxy (deterministic from the seed; cached in memory and under Cache/cosmos/<seed>/)
    held(save)                      the held-map entries that count NOW (the PC's own, the ship's nav computer, an NPC who is with the PC)
    known_systems(db, held)         int8[n]  2 (ST_KNOWN) for every surveyed system + every system of a frontier cluster a held map opens, else 0
    known_edges(db, held, flown)    bool[E]  public lanes + lanes of the held tiers + lanes already flown. Nothing else is ever drawn or routed
    known_mask(save)                the two above for the PC at this moment (what screen.py / journey.py ask)
    marks_of(db, held)              the set of mark-type ids the held maps see (S3 places them)
    grant(save, tier, faction, holder, why, t_min)   a map obtained in the story -> overrides.maps (the `place` label op `map`)
    record_flown(db, edge_ids)      a lane the PC has flown is known from then on -> overrides.flown

Lane classes (code per lane): 0 public (both ends surveyed, not secret) · 1 frontier (touches an unexplored system) · 2 smuggle (underground) ·
10+f secret_military of faction f. Lanes are never added - existing ones are only sorted. A secret / smuggle lane is never in the spanning tree
of the surveyed lanes, so it is never a bridge or a choke and the public graph (tree + the rest) stays connected whatever is hidden.
"""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np

from . import galaxy as GX, world as W
from .seedrng import nprng

VERSION = 1
ST_KNOWN = 2
C_PUBLIC, C_FRONTIER, C_SMUGGLE, C_SECRET = 0, 1, 2, 10
DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos" / "map_tiers.json"
FILE = "map_tiers.json"
PC = "pc"


# ── the table ───────────────────────────────────────────────────────────────────────────────────
@lru_cache(maxsize=1)
def _default() -> dict:
    d = json.loads(DATA.read_text(encoding="utf-8"))
    from . import marks as MK                                 # SPACE3D S3 · the mark lists are DERIVED from the catalogue (data/cosmos/galaxy_marks.json `tiers`)
    for t, row in d["tiers"].items():
        row["marks"] = MK.tier_marks(t)
    return d


def table(db=None) -> dict:
    """{"params": {...}, "tiers": {id: row}} - the default, each tier row (and the params) replaced by the campaign file's when it has one."""
    d = _default()
    out = {"params": dict(d.get("params") or {}), "tiers": {k: dict(v) for k, v in d["tiers"].items()}}
    if db is not None:
        fp = W.dir_of(db) / FILE
        try:
            x = json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else None
        except Exception:
            x = None                                          # a damaged file never breaks play: the default stands
        if isinstance(x, dict):
            out["params"].update({k: v for k, v in (x.get("params") or {}).items() if isinstance(v, (int, float))})
            for k, v in (x.get("tiers") or {}).items():
                if isinstance(v, dict):
                    out["tiers"][k] = dict(out["tiers"].get(k) or {}, **v)
    return out


def default_card(g) -> dict:
    """the table a NEW armband world gets (World/cosmos/map_tiers.json): the default rows, bound to this galaxy's factions (names from g.faction_name)"""
    d = _default()
    facs = [{"id": f, "name": g.faction_name(f)} for f in range(int(g.meta.get("n_factions", 0)))]
    tiers = {}
    for t, r in d["tiers"].items():
        row = dict(r)
        if row.get("per_faction"):
            row["factions"] = facs
        tiers[t] = row
    return {"schema": "v1.0", "params": dict(d.get("params") or {}), "tiers": tiers}


def is_armband(g) -> bool:
    return getattr(g, "explored", None) is not None


def _stack(tab, tier) -> list:
    """the tier and everything it stacks on (no repeats, no loops)"""
    out, todo = [], [tier]
    while todo:
        t = todo.pop(0)
        if t in out or t not in tab["tiers"]:
            continue
        out.append(t)
        todo += list(tab["tiers"][t].get("stacks_on") or [])
    return out


# ── lane classes (deterministic, cached) ────────────────────────────────────────────────────────
class Lanes:
    def __init__(self, code, g, seed):
        self.code = code
        self.seed = seed
        self._order = {}
        self._g = g

    def factions(self) -> list:
        return sorted(int(x) - C_SECRET for x in np.unique(self.code[self.code >= C_SECRET]))

    def count(self) -> dict:
        out = {"public": int((self.code == C_PUBLIC).sum()), "frontier": int((self.code == C_FRONTIER).sum()),
               "smuggle": int((self.code == C_SMUGGLE).sum())}
        for f in self.factions():
            out[f"secret_military:{f}"] = int((self.code == C_SECRET + f).sum())
        return out

    def frontier_order(self, f) -> list:
        """the unexplored clusters in the order faction f's maps open them: those next to f's clusters first (seeded shuffle), then the rest by distance"""
        key = -1 if f is None else int(f)
        if key in self._order:
            return self._order[key]
        g = self._g
        expl, clu, owner = g.explored > 0, g.clu, g.owner
        fr = sorted({int(x) for x in clu[~expl]})
        if not fr:
            self._order[key] = []
            return []
        r = nprng(self.seed, "maptiers", "frontier", key)
        if key < 0:
            order = [fr[i] for i in r.permutation(len(fr))]
        else:
            mine = {int(x) for x in clu[expl & (owner == key)]}
            a, b = g.edges[:, 0], g.edges[:, 1]
            cross = clu[a] != clu[b]
            near = set()
            for x, y in zip(clu[a][cross].tolist(), clu[b][cross].tolist()):
                if x in mine and y not in mine:
                    near.add(y)
                if y in mine and x not in mine:
                    near.add(x)
            near = [c for c in fr if c in near]
            rest = [c for c in fr if c not in near]
            mem = np.nonzero(expl & (owner == key))[0]
            if len(mem):
                ctr = g.pos[mem].mean(0)
                cc = {c: g.pos[clu == c].mean(0) for c in rest}
                rest.sort(key=lambda c: (float(np.hypot(*(cc[c] - ctr))), c))
            order = [near[i] for i in r.permutation(len(near))] + rest
        self._order[key] = order
        return order


def _classify(g, seed, params) -> np.ndarray:
    E = len(g.edges)
    code = np.zeros(E, np.int16)
    if not E:
        return code
    a, b = g.edges[:, 0], g.edges[:, 1]
    fr = (g.eflag & GX.EDGE_FRONTIER) > 0
    code[fr] = C_FRONTIER
    # a spanning forest of the surveyed lanes (index order): every lane outside it is a loop lane, so hiding loop lanes never disconnects anything
    par = list(range(g.n))

    def find(x):
        while par[x] != x:
            par[x] = par[par[x]]
            x = par[x]
        return x
    tree = np.zeros(E, bool)
    for e in np.nonzero(~fr)[0].tolist():
        ra, rb = find(int(a[e])), find(int(b[e]))
        if ra != rb:
            par[ra] = rb
            tree[e] = True
    nofix = (g.eflag & (GX.EDGE_BRIDGE | GX.EDGE_CHOKE | GX.EDGE_LINK | GX.EDGE_LONG)) > 0
    cand = (~fr) & (~tree) & (~nofix)
    own = g.owner
    n_f = int(g.meta.get("n_factions", 0))
    sm = float(params.get("secret_military_share", 0.015))
    inf_n = [int(((~fr) & (own[a] == f) & (own[b] == f)).sum()) for f in range(n_f)]
    for f in range(n_f):
        inf = (~fr) & (own[a] == f) & (own[b] == f)
        pool = np.nonzero(inf & cand)[0]
        k = min(len(pool), int(round(sm * int((~fr).sum()) * inf_n[f] / max(sum(inf_n), 1))))     # ~sm of ALL surveyed lanes, split by how many lanes each faction holds
        if k > 0:
            pick = nprng(seed, "maptiers", "secret", f).permutation(len(pool))[:k]
            code[pool[pick]] = C_SECRET + f
    # smuggling lanes: loop lanes that cross a border, or that sit at a system beside a dead end
    dead = (g.flags & GX.FL_DEAD) > 0
    dead_nb = np.zeros(g.n, bool)
    dead_nb[a[dead[b]]] = True
    dead_nb[b[dead[a]]] = True
    near_edge = (own[a] != own[b]) | dead_nb[a] | dead_nb[b]
    pool = np.nonzero(cand & near_edge & (code == C_PUBLIC))[0]
    k = min(len(pool), int(round(float(params.get("smuggle_share", 0.01)) * int((~fr).sum()))))
    if k > 0:
        code[pool[nprng(seed, "maptiers", "smuggle").permutation(len(pool))[:k]]] = C_SMUGGLE
    return code


def lanes(c) -> Lanes:
    """the lane classes of Ctx c's galaxy (armband only). Cached on the Ctx, and on disk beside the galaxy (deletable, recomputable)."""
    L = getattr(c, "_maptiers", None)
    if L is not None:
        return L
    g = c.g
    params = table(c.db)["params"]
    key = GX.cache_key(c.seed, int(c.rules["n_systems"]), c.pack, c.rules.get("params"))
    cp = Path(c.db) / "Cache" / W.DIRN / c.seed / f"maptiers_{key}_{VERSION}_{int(1e4 * params['secret_military_share'])}_{int(1e4 * params['smuggle_share'])}.npz"
    code = None
    if cp.exists():
        try:
            code = np.load(cp)["code"]
            if len(code) != len(g.edges):
                code = None
        except Exception:
            cp.unlink(missing_ok=True)
    if code is None:
        code = _classify(g, c.seed, params)
        try:
            cp.parent.mkdir(parents=True, exist_ok=True)
            tmp = Path(str(cp) + ".tmp.npz")
            np.savez(tmp, code=code)
            tmp.replace(cp)
        except Exception:
            pass
    L = c._maptiers = Lanes(code, g, c.seed)
    return L


# ── held maps ───────────────────────────────────────────────────────────────────────────────────
def _entries(db) -> list:
    return [m for m in W.overrides(db)["maps"] if isinstance(m, dict) and m.get("tier")]


def held(save, view: str = "player") -> list:
    """the tiered map entries that count right now: holder pc · holder ship (the PC's ship nav computer) · an NPC in the same place as the PC
    (or aboard the same ship). An NPC elsewhere carries a map nobody here can read. The implicit public map is not listed (always held)."""
    out = []
    tab = None
    for m in _entries(save.db):
        who = str(m.get("holder") or PC)
        if who not in (PC, "pc", "ship"):
            if not _with_pc(save, who):
                continue
        tab = tab or table(save.db)
        if m["tier"] in tab["tiers"]:
            out.append(m)
    return out


def _with_pc(save, aid) -> bool:
    if aid not in save.actors:
        return False
    from ..scene import PC as PCID
    try:
        a, b = save.where(aid), save.where(PCID)
        if not a or not b:
            return False
        if a == b:
            return True
        from . import journey as J
        ra, rb = J.range_of(save, a), J.range_of(save, b)
        return ra == rb and J._kind_of_card(save.places.get(ra)) == "ship"     # aboard the same ship
    except Exception:
        return False


def _opened(c, held_, tab) -> np.ndarray:
    """bool[n]: systems of the frontier clusters the held maps open"""
    g = c.g
    L = lanes(c)
    out = np.zeros(g.n, bool)
    for m in held_:
        row = tab["tiers"].get(m["tier"]) or {}
        f = m.get("faction")
        if row.get("per_faction") and f is None:
            continue
        for t in _stack(tab, m["tier"]):
            tr = tab["tiers"][t]
            k = int(tr.get("frontier_clusters") or 0)
            if k <= 0:
                continue
            if tr.get("per_faction") and f is None:
                continue
            order = L.frontier_order(int(f) if (tr.get("per_faction") and f is not None) else None)
            s = int(tr.get("frontier_from") or 0)
            cl = order[s:s + k]
            if cl:
                out |= np.isin(g.clu, cl)
    return out & ~(g.explored > 0)


def known_system_mask(c, held_, db=None) -> np.ndarray:
    g = c.g
    if not is_armband(g):
        return np.ones(g.n, bool)
    tab = table(db if db is not None else c.db)
    return (g.explored > 0) | _opened(c, held_, tab)


def known_systems(db, held_) -> np.ndarray:
    c = W.ctx(db)
    return np.where(known_system_mask(c, held_, db), ST_KNOWN, 0).astype(np.int8)


def known_edges(db, held_, flown=None) -> np.ndarray:
    c = W.ctx(db)
    g = c.g
    E = len(g.edges)
    if not is_armband(g):
        return np.ones(E, bool)
    tab = table(db)
    L = lanes(c)
    code = L.code
    K = known_system_mask(c, held_, db)
    mask = code == C_PUBLIC
    a, b = g.edges[:, 0], g.edges[:, 1]
    fr_ok = (code == C_FRONTIER) & K[a] & K[b]
    for m in held_:
        f = m.get("faction")
        for t in _stack(tab, m["tier"]):
            tr = tab["tiers"][t]
            if tr.get("per_faction") and f is None:
                continue
            for name in tr.get("lanes") or []:
                if name == "frontier":
                    mask |= fr_ok
                elif name == "smuggle":
                    mask |= code == C_SMUGGLE
                elif name == "secret_military" and f is not None:
                    mask |= code == C_SECRET + int(f)
    if flown is None:
        flown = W.overrides(db).get("flown") or []
    fl = [int(e) for e in flown if 0 <= int(e) < E]
    if fl:
        mask[fl] = True
    return mask


def known_mask(save):
    """(edge mask, system mask) the PC has now - the implicit public map + the held ones + the lanes flown. Disc galaxy: (None, None) = all."""
    c = W.ctx(save.db)
    if not is_armband(c.g):
        return None, None
    h = held(save)
    return known_edges(save.db, h), known_system_mask(c, h, save.db)


def marks_of(db, held_) -> set:
    tab = table(db)
    out = set(tab["tiers"]["public"].get("marks") or []) if "public" in tab["tiers"] else set()
    for m in held_:
        for t in _stack(tab, m["tier"]):
            out |= set(tab["tiers"][t].get("marks") or [])
    return out


# ── story gain / flown ──────────────────────────────────────────────────────────────────────────
def faction_ids(c) -> dict:
    """{faction id: name} of this galaxy"""
    return {f: c.g.faction_name(f) for f in range(int(c.g.meta.get("n_factions", 0)))}


def resolve_faction(c, v):
    """an id (2 · "2") or a faction's name (whole or the tail after 'เขต') -> its id, else None"""
    if v is None or v == "":
        return None
    fs = faction_ids(c)
    try:
        i = int(str(v).strip())
        return i if i in fs else None
    except ValueError:
        pass
    s = W.norm(v)
    for f, nm in fs.items():
        if s and (W.norm(nm) == s or W.norm(nm.removeprefix("เขต")) == s):
            return f
    return None


def check_grant(save, tier, faction, holder):
    """None = fine, else the reason it cannot be written (used by the label's validator)"""
    c = W.ctx(save.db)
    if not is_armband(c.g):
        return "this world has no map tiers (not an armband galaxy)"
    tab = table(save.db)
    row = tab["tiers"].get(str(tier))
    if not row or tier == "public":
        return f"tier {tier!r} is not a higher map (ids: {' | '.join(t for t in tab['tiers'] if t != 'public')})"
    f = None
    if row.get("per_faction"):
        f = resolve_faction(c, faction)
        if f is None:
            return f"tier {tier} is per faction: name one of " + " | ".join(f"{k}={v}" for k, v in faction_ids(c).items())
    h = str(holder or PC)
    if h not in (PC, "ship") and h not in save.actors:
        return f"holder {h!r} is not pc or an NPC id"
    if any(m.get("tier") == tier and m.get("faction") == f and str(m.get("holder") or PC) == h for m in _entries(save.db)):
        return f"{h} already holds that map"
    return None


def grant(save, tier, faction, holder, why="", t_min=0):
    """write the held map. Returns the entry, or None when it is refused / already held."""
    if check_grant(save, tier, faction, holder):
        return None
    c = W.ctx(save.db)
    row = table(save.db)["tiers"][tier]
    f = resolve_faction(c, faction) if row.get("per_faction") else None
    e = {"tier": tier, "faction": f, "holder": str(holder or PC), "why": str(why or "")[:160], "t_min": int(t_min)}
    o = W.overrides(save.db)
    o["maps"].append(e)
    W.write_overrides(save.db, o)
    return e


def record_flown(db, edge_ids) -> int:
    """lanes the PC flew become known for good (overrides.flown, sorted unique edge indices). Returns how many were new."""
    o = W.overrides(db)
    have = set(int(x) for x in o.get("flown") or [])
    new = {int(e) for e in edge_ids} - have
    if new:
        o["flown"] = sorted(have | new)
        W.write_overrides(db, o)
    return len(new)


def summary_th(m: dict, c=None) -> str:
    """one Thai line for a held map"""
    try:
        tab = table(c.db if c is not None else None)
        th = (tab["tiers"].get(m["tier"]) or {}).get("th") or m["tier"]
    except Exception:
        th = m.get("tier")
    fn = ""
    if m.get("faction") is not None and c is not None:
        try:
            fn = " ของ" + c.g.faction_name(int(m["faction"]))
        except Exception:
            pass
    return th + fn
