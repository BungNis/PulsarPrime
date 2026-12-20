"""MAPGEN G5.3 / G5.5 · the cosmos' record of what the STORY did to it: rumours heard, maps held, places made up during play (Q17, locked
at once, reviewable in World/cosmos/born.json), and a warning with counts before the rules are changed after the start (Q4).

    overrides.hear(save, ref, t_min)            the character heard of a place (the generator's name/about are what the rumour says - see
                                                materialize.rumour); a heard place is locked: a rule change will not move it
    overrides.grant_map(save, center, radius_ly) a map the character holds that covers a region
    overrides.born_place(save, pid, ev, turn)   the Auditor made up a place: find its plot (tavern -> inn / port district, never the palace),
                                                lock it, log who/turn/plot, run the small ruler on it
    overrides.rule_change_report(db, new_rules) what WOULD change if the rules were replaced (counts) - writes nothing
    overrides.apply_rule_change(save, new, confirm) the same, and with confirm=True: heard places are frozen into cards, rules are replaced
"""
import json
from pathlib import Path

from .. import atlas
from . import world as W, materialize as M

_USES = {}


def uses() -> dict:
    if not _USES:
        _USES.update(json.loads((Path(__file__).resolve().parent.parent / "data" / "cosmos" / "born_uses.json").read_text(encoding="utf-8")))
    return _USES


# ── heard / maps ────────────────────────────────────────────────────────────────────────────────
def hear(save, ref: dict, t_min: int = 0, by: str = "rumour") -> dict | None:
    """Record that the character heard of `ref`. Returns what the rumour says (same builders as the card)."""
    if not W.enabled(save.db):
        return None
    r = M.rumour(save, ref)
    if r is None:
        return None
    o = W.overrides(save.db)
    if r["pid"] not in o["heard"]:
        o["heard"][r["pid"]] = {"t_min": int(t_min), "by": by, "name": r["name"]}
        W.write_overrides(save.db, o)
    return r


def grant_map(save, center: int, radius_ly: float, why: str = "") -> None:
    o = W.overrides(save.db)
    o["maps"].append({"center": int(center), "radius_ly": float(radius_ly), "why": why})
    W.write_overrides(save.db, o)


# ── born during play ────────────────────────────────────────────────────────────────────────────
def use_of(name: str, about: str = "") -> dict | None:
    """The use whose LONGEST word is in the name (ตลาดมืด beats ตลาด); else the same in the about (a plain word table - never a guess)."""
    for text in (name or "", about or ""):
        t = text.replace(" ", "")
        if not t:
            continue
        best = None
        for u in uses()["uses"]:
            for w in u["words"]:
                if w in t and (best is None or len(w) > best[0]):
                    best = (len(w), u)
        if best:
            return best[1]
    return None


def _town_above(save, pid):
    for q in atlas.chain(save, pid):
        p = save.places.get(q) or {}
        if (p.get("cosmos") or {}).get("layer") == "town" or ((p.get("gen") or {}).get("template") and not (p.get("gen") or {}).get("district")):
            return q
    return None


def _district_kind(save, pid):
    for q in atlas.chain(save, pid):
        g = (save.places.get(q) or {}).get("gen") or {}
        if g.get("district"):
            return q, g["district"]
    return None, None


def use_by_id(use_id):
    """MAPGEN G5b · the use the AUDITOR named (`use` on the place label: what the place is for - the AI infers it from the story); None when it is not
    one of the table's ids. The word table (use_of) stays only as the fallback for a label that carried no usable `use`."""
    if not isinstance(use_id, str):
        return None
    return next((u for u in uses()["uses"] if u["id"] == use_id.strip().lower()), None)


def plot_for(save, name: str, about: str, parent: str, use_id=None):
    """→ (town place, district place id | None, district kind | None, use id | None, moved) — the plot a new place of this name sits on.
    `use_id` (from the label) wins over the word table."""
    town = _town_above(save, parent)
    if not town:
        return None, None, None, None, False
    ids = M.town_places(save, town)
    kinds = {}
    for d in ids:
        g = (save.places.get(d) or {}).get("gen") or {}
        if g.get("district"):
            kinds[g["district"]] = d
    cur_pid, cur_kind = _district_kind(save, parent)
    u = use_by_id(use_id) or use_of(name, about)
    if not u:
        return town, cur_pid, cur_kind, None, False
    prefer = [k for k in u["prefer"] if k in kinds]
    avoid = set(u["avoid"])
    if cur_kind in u["prefer"] or (cur_kind and cur_kind not in avoid and cur_kind in kinds and not prefer):
        return town, cur_pid, cur_kind, u["id"], False
    pool = prefer or [k for k in sorted(kinds) if k not in avoid]
    if not pool:
        return town, cur_pid, cur_kind, u["id"], False
    pick = atlas.seed_pick(W.seed(save.db), "born", town, name) % (min(len(pool), 2) if prefer else len(pool))   # the first two preferences; else any fitting
    k = pool[pick]
    return town, kinds[k], k, u["id"], kinds[k] != cur_pid


def ruler(save, pid: str) -> list:
    """The small plausibility rules a made-up place must pass (codes; [] = passes): parent exists and is no descendant of itself ·
    a use with an avoid list is not placed in an avoided district · no twin name under one parent · the town it joins really exists."""
    p = save.places.get(pid) or {}
    bad = []
    par = p.get("parent")
    if par and par not in save.places:
        bad.append("orphan")
    if par and pid in atlas.chain(save, par):
        bad.append("self_nest")
    c = p.get("cosmos") or {}
    u = next((x for x in uses()["uses"] if x["id"] == c.get("use")), None)
    if u and c.get("district") in u["avoid"]:
        bad.append("born_in_avoided_district")
    if sum(1 for q, x in save.places.items() if (x or {}).get("parent") == par and (x or {}).get("name") == p.get("name")) > 1:
        bad.append("twin_name")
    return bad


def born_place(save, pid: str, ev: dict, turn: int, who: str = "auditor") -> dict | None:
    """Q17. Called by atlas.apply_op after a `place new/found` card is written. Cosmos saves only."""
    if not W.enabled(save.db) or pid not in save.places:
        return None
    p = dict(save.places[pid])
    town, dpid, dkind, use, moved = plot_for(save, p.get("name") or "", p.get("about") or "", p.get("parent"), ev.get("use"))
    plot = None
    if town:
        if moved and dpid:
            p["parent"] = dpid
        p["cosmos"] = {"layer": "born", "use": use, "district": dkind, "town": town, "reason": "town_born_during_play"}
        plot = {"town": town, "district": dkind, "district_place": dpid, "use": use, "moved": bool(moved)}
    p["locked"] = True
    atlas.save_place(save, p)
    par = save.places.get(p.get("parent")) or {}
    if par.get("links") == "routes":                    # a district is a container (its children meet by roads alone): the new place needs its road
        M.add_route(save, p["parent"], pid, 2 + atlas.seed_pick(W.seed(save.db), "born_road", pid) % 6)
    entry = {"id": pid, "name": p.get("name"), "who": who, "turn": int(turn), "parent": p.get("parent"), "plot": plot, "ruler": ruler(save, pid)}
    W.write_born(save.db, W.born(save.db) + [entry])
    o = W.overrides(save.db)
    o["touched"][pid] = {"how": "born", "turn": int(turn), "by": who}
    W.write_overrides(save.db, o)
    return entry


# ── rules changed after the start (Q4) ──────────────────────────────────────────────────────────
def _locked_systems(db) -> set:
    o = W.overrides(db)
    out = set()
    for pid in list(o["touched"]) + list(o["heard"]):
        r = W.ref_of_id(pid)
        if r:
            out.add(r["sys"])
    for pid, p in W.pins(db).items():
        if isinstance(p, dict) and p.get("sys") is not None:
            out.add(int(p["sys"]))
    return out


def rule_change_report(db, new_rules: dict) -> dict:
    """Writes nothing. How many systems the new rules would change in the generator, and how many of those stay as they are because the
    story has touched / heard / pinned them."""
    from . import galaxy, packs
    import numpy as np
    c = W.ctx(db)
    r = dict(c.rules)
    r.update({k: v for k, v in (new_rules or {}).items() if k != "schema"})
    pack = packs.load_pack(r["pack"], override=r.get("override"), sliders=r.get("sliders") or None)
    gn = galaxy.build(c.seed, int(r["n_systems"]), pack, r.get("params"), None)
    go = c.g
    n = min(go.n, gn.n)
    diff = (go.star[:n] != gn.star[:n]) | (np.abs(go.pos[:n] - gn.pos[:n]).max(axis=1) > 1e-6) | (go.owner[:n] != gn.owner[:n])
    changed = set(np.nonzero(diff)[0].tolist()) | set(range(n, max(go.n, gn.n)))
    locked = _locked_systems(db)
    kept = changed & locked
    o = W.overrides(db)
    would = len(changed) - len(kept)
    return {"warn": would > 0, "changed": len(changed), "would_change": would, "locked_kept": len(kept), "touched": len(o["touched"]),
            "heard": len(o["heard"]), "pins": len(W.pins(db)), "systems_old": int(go.n), "systems_new": int(gn.n),
            "th": (f"เปลี่ยนกฎแล้วจะมี {would:,} ระบบเปลี่ยนหน้าตา (จาก {len(changed):,}) · {len(kept):,} ระบบที่เคยแตะ/ได้ยิน/ปักหมุดคงเดิม"
                   if would else "เปลี่ยนกฎนี้ไม่กระทบระบบที่ยังไม่เคยแตะ")}


def apply_rule_change(save, new_rules: dict, confirm: bool = False) -> dict:
    rep = rule_change_report(save.db, new_rules)
    if not confirm:
        return dict(rep, applied=False)
    for pid in list(W.overrides(save.db)["heard"]):             # a heard place is frozen into a card NOW, with the OLD rules
        ref = W.ref_of_id(pid)
        if ref and pid not in save.places:
            M.touch(save, ref, how="heard", by="rule_change")
    from ..scene import write
    cur = {k: v for k, v in W.rules(save.db).items()}
    cur.update({k: v for k, v in (new_rules or {}).items() if k != "schema"})
    write(W.dir_of(save.db) / "rules.json", cur)
    W.drop_cache(save.db)
    return dict(rep, applied=True)
