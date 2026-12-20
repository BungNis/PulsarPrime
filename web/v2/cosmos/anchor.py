"""COSMOSVAR B2 (12-16) · the anchor (จุดตรึง) of a system's jump point and the station that may stand there.

    anchor.cfg(pack)             {enabled, every_system, share, template, services, name_prefix} — baseline = off
    anchor.station_sys(c, i)     does system i have an anchor station? (deterministic from the seed; every_system or share 0–1)
    anchor.services(c, i)        the services of that station (subset of civ service ids)
    anchor.card(c, i)            the place card `cs<i>_anchor` (a child of the system, at its edge_au)
    anchor.gate(overrides, i)    the per-system anchor gate {blocked, by, note} or None

Values come from the campaign's rules.override.extra.anchor_gen (pack extra) — adjust registry ids extra.anchor_gen.*.
With the baseline (nothing set) no station exists and nothing in the game changes."""
from . import adjust as ADJ
from .seedrng import unit

DEFAULT = {"enabled": False, "every_system": False, "share": 0.0, "template": "mid_station",
           "services": ["refuel", "customs", "market"], "name_prefix": "สถานี"}


def cfg(pack) -> dict:
    over = ADJ.extra_of(pack, "anchor_gen") or {}
    d = dict(DEFAULT)
    if isinstance(over, dict):
        d = ADJ.deep_override(d, over, safe=True)
    if not isinstance(d.get("services"), list):
        d["services"] = list(DEFAULT["services"])
    return d


def station_sys(c, i) -> bool:
    cf = cfg(c.pack)
    if not cf.get("enabled"):
        return False
    ex = getattr(c.g, "explored", None)                         # armband: nobody has built anything on an unexplored frontier system
    if ex is not None and 0 <= int(i) < len(ex) and not ex[int(i)]:
        return False
    if cf.get("every_system"):
        return True
    sh = float(cf.get("share") or 0.0)
    if sh <= 0.0:
        return False
    if sh >= 1.0:
        return True
    return unit(c.seed, "anchor_station", int(i)) < sh


def services(c, i) -> list:
    if not station_sys(c, i):
        return []
    cf = cfg(c.pack)
    return [s for s in (cf.get("services") or []) if isinstance(s, str)]


def card(c, i: int) -> dict:
    from . import materialize as M
    from . import world as W
    cf = cfg(c.pack)
    sysd = c.system(i)
    edge = float(sysd.get("edge_au") or 0.0)
    name = f"{cf.get('name_prefix') or 'สถานี'}{c.name_of(i)}"
    sv = services(c, i)
    can = ["walk", "talk"] + [x for x in ("eat", "sleep", "trade") if x in sv or not sv]
    return {"id": W.body_pid(i, "anchor"), "name": name, "parent": W.sys_pid(i), "layer_name": "สถานีกลาง", "src": "cosmos",
            "about": f"สถานีที่จุดตรึงของ{c.name_of(i)} · ห่างจากดาว {edge:g} AU · บริการ: {', '.join(sv) or 'ไม่มี'}",
            "can": can, "tags": ["station", "anchor"],
            "cosmos": {"layer": "station", "sys": int(i), "body": "anchor", "au": round(edge, 4), "gravity_g": 0.0}}


def gate(overrides: dict, i: int):
    g = (overrides or {}).get("anchor_gate") or {}
    e = g.get(str(i))
    if e is None:
        e = g.get(int(i)) if isinstance(g, dict) else None
    return e if isinstance(e, dict) else None


def blocked(overrides: dict, i: int) -> bool:
    e = gate(overrides, i)
    return bool(e and e.get("blocked"))
