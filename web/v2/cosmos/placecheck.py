"""Checker for place data an author / the Wingman already wrote (MAPGEN G3.4): reads World/places/**/place.json + World/routes.json
(+ World/rules/travel.json for the world's own speeds) of a campaign folder and PROPOSES fixes. It never writes anything: it opens
files for reading only, returns structured findings, and a proposal is just data ({"action", "th", ...}) for a human or the Wingman
to apply with the owner's say-so.

    r = placecheck.check_campaign("/path/to/Database/Campaigns/<name>")      # a COPY when testing
    r["findings"]    [{"code", "severity", "where": {...}, "th", "detail", "proposal": {"action", "th", ...}}]

Generic rules (no place name or id is written here; layer words come from data/cosmos/civ_gen.json `checker`):
  planet_walk_route      a route between two celestial bodies (planet / moon) that the world's own speeds cover in minutes
  route_scale            a route whose minutes / km do not fit the scale of what it links (planet<->planet, station<->surface, system<->system)
  celestial_siblings     planets / moons that are siblings under a parent that is not `links: routes`: the engine makes them "near" by itself
  self_named_nest        a place whose name is (or starts) like its parent's own name, nested under it with no route to it
  orphan                 a place no route / parent edge connects to the main map, or whose parent does not exist
  holds_mismatch         `holds` says N of a layer but the folder has a different number
  route_dangling         a route that names a place that does not exist / links a place to itself / is listed twice
"""
import json
import math
from pathlib import Path

from . import civ as CV

READ_ONLY = True


def _rd(fp, default=None):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def load_world(db):
    """(places {id: card}, routes [route], travel {methods, dist_km, tree_edge, sibling_edge, siblings_near}) - read only"""
    root = Path(db) / "World" / "places"
    places = {}
    if root.is_dir():
        for fp in sorted(root.glob("*.json")) + sorted(root.glob("*/place.json")):
            p = _rd(fp)
            if isinstance(p, dict) and p.get("id"):
                places[p["id"]] = p
    routes = list((_rd(Path(db) / "World" / "routes.json", {}) or {}).get("routes") or [])
    base = _rd(Path(__file__).resolve().parent.parent / "data" / "world" / "travel.json", {}) or {}
    over = _rd(Path(db) / "World" / "rules" / "travel.json", {}) or {}
    methods = dict(base.get("methods") or {})
    for k, v in (over.get("methods") or {}).items():
        if isinstance(v, dict) and v.get("kmh"):
            methods[k] = v
    t = {"methods": methods, "dist_km": base.get("dist_km") or {}, "tree_edge": base.get("tree_edge") or {"dist": "adjacent", "way": "inside"},
         "sibling_edge": base.get("sibling_edge") or {"dist": "near", "way": "path"}, "siblings_near": base.get("siblings_near", True),
         "default_way": base.get("default_way", "path")}
    return places, routes, t


def _kind(cfg, layer_name):
    for kind, words in cfg["layers"].items():
        if layer_name in words:
            return kind
    return None


def _core(name, cfg):
    """the name without the generic leading words (เมือง, สถานี, ท่า ...)"""
    gw = sorted(cfg["generic_name_words"], key=len, reverse=True)
    s = (name or "").strip()
    changed = True
    while changed:
        changed = False
        for w in gw:
            if s.startswith(w) and len(s) > len(w):
                s = s[len(w):].strip()
                changed = True
    return s


def _route_km(r, t):
    if r.get("km") is not None:
        return float(r["km"])
    if r.get("dist") in t["dist_km"]:
        return float(t["dist_km"][r["dist"]])
    return None


def _speed(t, way):
    """the fastest speed (km/h) any method of the world offers on this way (walking if none does)"""
    ms = t["methods"]
    cand = [float(m["kmh"]) for m in ms.values() if way in (m.get("on") or [])]
    return max(cand) if cand else float(ms.get("walk", {}).get("kmh", 5))


def _chain(places, pid):
    out, seen = [], set()
    while pid in places and pid not in seen:
        seen.add(pid)
        out.append(pid)
        pid = places[pid].get("parent")
    return out


def _nm(places, pid):
    return (places.get(pid) or {}).get("name") or pid


def _fmt_time(minutes):
    if minutes < 90:
        return f"{minutes:.0f} นาที"
    if minutes < 60 * 48:
        return f"{minutes / 60:.0f} ชั่วโมง"
    return f"{minutes / 1440:.0f} วัน"


def check_campaign(db, cfg=None) -> dict:
    cfg = (cfg or CV._base())["checker"]
    places, routes, t = load_world(db)
    out = []
    mk = cfg["min_km"]
    walk_kmh = float(t["methods"].get("walk", {}).get("kmh", 5))

    def add(code, severity, where, detail, proposal):
        from . import reasons as RS
        out.append({"code": code, "severity": severity, "where": where, "th": RS.th(code), "detail": detail, "proposal": proposal})

    explicit = {}
    seen_ids = set()
    for r in routes:
        a, b = r.get("a"), r.get("b")
        rid = r.get("id") or "~".join(sorted(map(str, (a, b))))
        if a not in places or b not in places or a == b or rid in seen_ids:
            why = "missing_place" if (a not in places or b not in places) else "self_loop" if a == b else "duplicate"
            add("civ_check_route_dangling", "error", {"route": rid, "a": a, "b": b}, {"why": why},
                {"action": "remove_route", "th": f"ลบเส้นทาง {rid} หรือแก้ปลายทางให้ชี้ที่ที่มีอยู่จริง (ไม่แก้ให้เอง)", "route": rid})
            seen_ids.add(rid)
            continue
        seen_ids.add(rid)
        explicit[frozenset((a, b))] = r

    # ---- celestial scale of every explicit route
    for key, r in explicit.items():
        a, b = r["a"], r["b"]
        km = _route_km(r, t)
        way = r.get("way") or t["default_way"]
        ka, kb = _kind(cfg, places[a].get("layer_name")), _kind(cfg, places[b].get("layer_name"))
        mins_given = r.get("minutes")
        if km is None and mins_given is None:
            continue
        # minutes the engine will say for a walker (km / walk speed) or the explicit minutes
        minutes = float(mins_given) if mins_given else max(1.0, math.ceil(km / walk_kmh * 60))
        rid = r.get("id") or "~".join(sorted((a, b)))
        required, why_kind = None, None
        if ka in ("planet", "moon") and kb in ("planet", "moon"):
            required = mk["planet_moon"] if "moon" in (ka, kb) else mk["planet_planet"]
            code, why_kind = "civ_check_planet_walk_route", "planet_planet"
        else:
            lca = _lca(places, a, b)
            ca, cb = _child_under(places, a, lca), _child_under(places, b, lca)
            kl = _kind(cfg, (places.get(lca) or {}).get("layer_name")) if lca else None
            if kl == "system" and ca and cb and ca != cb:
                k1, k2 = _kind(cfg, places[ca].get("layer_name")), _kind(cfg, places[cb].get("layer_name"))
                if k1 in ("planet", "moon") and k2 in ("planet", "moon"):
                    required, why_kind = mk["planet_planet"], "planet_planet"
                elif {k1, k2} & {"planet", "moon", "station"} and (k1 == "station" or k2 == "station"):
                    required, why_kind = mk["station_surface"], "station_surface"
                code = "civ_check_route_scale"
            elif ka == "system" and kb == "system":
                required, why_kind, code = mk["system_system"], "system_system", "civ_check_route_scale"
        if required is None:
            continue
        km_eff = km if km is not None else minutes / 60.0 * walk_kmh
        if mins_given:                                    # explicit minutes: km at the fastest speed of that way
            km_eff = float(mins_given) / 60.0 * _speed(t, way)
        if km_eff >= required:
            continue
        fast = _speed(t, way)
        need_min = required / fast * 60.0
        add(code, "error" if why_kind == "planet_planet" else "warn",
            {"route": rid, "a": a, "b": b, "a_name": _nm(places, a), "b_name": _nm(places, b)},
            {"km_given": km, "minutes_walk": minutes, "way": way, "scale": why_kind, "min_km": required, "fastest_kmh_on_way": fast, "minutes_needed": need_min},
            {"action": "set_route_minutes", "route": rid, "minutes": int(math.ceil(need_min)), "way": way,
             "th": (f"เส้นทาง {_nm(places, a)} ↔ {_nm(places, b)} ตอนนี้ {_fmt_time(minutes)} (เดิน) แต่ระยะจริงอย่างน้อย ~{required:,.0f} กม. "
                    f"ด้วยความเร็วสูงสุดของเส้นแบบ {way} ({fast:,.0f} กม./ชม.) ต้องใช้อย่างน้อย ~{_fmt_time(need_min)} · เสนอ: ตั้ง minutes ≈ {int(math.ceil(need_min))} "
                    "หรือเปลี่ยนเป็นเส้นแบบยานระหว่างดาว/วงโคจร (ยังไม่แก้ให้)")})

    # ---- siblings made "near" by the engine: planets / moons under a parent that is not links:routes
    kids = {}
    for pid, p in places.items():
        if p.get("parent") in places:
            kids.setdefault(p["parent"], []).append(pid)
    if t.get("siblings_near"):
        for par, ks in sorted(kids.items()):
            if places[par].get("links") == "routes":
                continue
            cel = [k for k in ks if _kind(cfg, places[k].get("layer_name")) in ("planet", "moon")]
            if len(cel) >= 2:
                add("civ_check_celestial_siblings", "warn", {"parent": par, "parent_name": _nm(places, par), "children": cel},
                    {"count": len(cel), "implicit_edge": t["sibling_edge"]},
                    {"action": "set_parent_links_routes", "parent": par, "value": "routes",
                     "th": f"ตั้ง links: \"routes\" ที่ {_nm(places, par)} เพื่อให้ดาว/ดวงจันทร์ลูกไปถึงกันได้เฉพาะตามเส้นทางที่เขียนไว้ (ยังไม่แก้ให้)"})

    # ---- self-named nesting without a route to the parent
    mn = cfg["name_min_len"]
    for pid, p in sorted(places.items()):
        par = p.get("parent")
        if par not in places:
            continue
        cc, pc = _core(p.get("name"), cfg), _core(places[par].get("name"), cfg)
        if len(cc) < mn or len(pc) < mn:
            continue
        same = cc == pc or pc.startswith(cc)
        if _kind(cfg, places[par].get("layer_name")) == "system" and (p.get("name") or "") != (places[par].get("name") or ""):
            same = False                                   # "<system> station" / "<system> Prime" under the system: the normal naming, not a nest
        if same and frozenset((pid, par)) not in explicit:
            sib = [q for q in places if frozenset((pid, q)) in explicit]
            add("civ_check_self_named_nest", "error", {"place": pid, "name": p.get("name"), "parent": par, "parent_name": _nm(places, par)},
                {"core": cc, "parent_core": pc, "its_routes": sib},
                {"action": "add_route_or_rename", "route": {"a": par, "b": pid, "dist": "near", "way": "inside"}, "rename_hint": f"{_nm(places, par)} · {p.get('name')}",
                 "th": (f"{p.get('name')} ซ้อนอยู่ใต้ {_nm(places, par)} ซึ่งชื่อเดียวกัน แต่ไม่มีเส้นทางระหว่างสองที่นี้ "
                        f"(ตอนนี้ไปได้ผ่านประตูภายในเท่านั้น และเชื่อมกับ {', '.join(_nm(places, q) for q in sib) or 'ที่ไหนไม่ได้เลย'}) · เสนอ: เพิ่มเส้นทางระหว่างกัน "
                        "หรือเปลี่ยนชื่อให้ต่างจากที่แม่ หรือย้ายไปอยู่ใต้ที่ที่ต่อด้วยเส้นทางจริง (ยังไม่แก้ให้)")})

    # ---- orphans: a graph like the engine's (routes + tree edges + siblings unless links:routes)
    adj = {p: set() for p in places}
    for key in explicit:
        a, b = tuple(key)
        adj[a].add(b)
        adj[b].add(a)
    for pid, p in places.items():
        par = p.get("parent")
        if par in places and places[par].get("links") != "routes":
            adj[pid].add(par)
            adj[par].add(pid)
    if t.get("siblings_near"):
        for par, ks in kids.items():
            if places[par].get("links") != "routes":
                for a in ks:
                    for b in ks:
                        if a != b:
                            adj[a].add(b)
    for pid, p in sorted(places.items()):
        par = p.get("parent")
        if par and par not in places:
            add("civ_check_orphan", "error", {"place": pid, "name": p.get("name"), "parent": par}, {"why": "parent_missing"},
                {"action": "set_parent", "th": f"ที่ {p.get('name')} อ้างพ่อแม่ \"{par}\" ที่ไม่มีอยู่ · เสนอ: แก้ parent ให้ชี้ที่ที่มีจริง (ยังไม่แก้ให้)"})
    comps, seen = [], set()
    for s in sorted(places):
        if s in seen:
            continue
        comp, q = [], [s]
        seen.add(s)
        while q:
            x = q.pop()
            comp.append(x)
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    q.append(y)
        comps.append(sorted(comp))
    comps.sort(key=len, reverse=True)
    for comp in comps[1:]:
        # nearest place of the main map by the name tree: the component's top ancestor's parent chain is empty, so propose the first place
        tops = sorted({places[q]["parent"] for q in comp if places[q].get("parent") in places and places[places[q]["parent"]].get("links") == "routes"})
        add("civ_check_orphan", "error", {"place": comp[0], "name": _nm(places, comp[0]), "component": comp[:12], "size": len(comp)},
            {"why": "disconnected_component", "main_size": len(comps[0]), "routes_only_parents": tops},
            {"action": "add_route", "from": comp[0], "to_hint": comps[0][0],
             "th": (f"กลุ่มที่ {_nm(places, comp[0])} ({len(comp)} ที่) ไม่มีเส้นทางไปถึงจากแผนที่หลัก ({len(comps[0])} ที่)"
                    + (f" · สาเหตุ: {', '.join(_nm(places, q) for q in tops)} ตั้ง links: \"routes\" จึงไม่มีทางเดินจากตัวระบบลงไปหาลูก" if tops else "")
                    + " · เสนอ: เพิ่มเส้นทางจากตัวระบบ (หรือจากที่หลัก) ลงไปยังที่ใดที่หนึ่งของกลุ่มนี้ (ยังไม่แก้ให้)")})

    # ---- holds vs reality
    for pid, p in sorted(places.items()):
        for h in p.get("holds") or []:
            what, n = h.get("what"), h.get("n")
            if not what or not isinstance(n, int):
                continue
            real = [k for k in kids.get(pid, []) if places[k].get("layer_name") == what]
            if len(real) != n:
                add("civ_check_holds_mismatch", "warn", {"place": pid, "name": p.get("name")}, {"what": what, "declared": n, "actual": len(real), "children": real},
                    {"action": "set_holds", "what": what, "n": len(real), "th": f"{p.get('name')} ประกาศว่ามี{what} {n} แห่ง แต่มีจริง {len(real)} แห่ง · เสนอ: แก้ holds เป็น {len(real)} (ยังไม่แก้ให้)"})
    order = {"error": 0, "warn": 1, "info": 2}
    out.sort(key=lambda f: (order.get(f["severity"], 3), f["code"], json.dumps(f["where"], ensure_ascii=False, sort_keys=True)))
    return {"findings": out, "stats": {"places": len(places), "routes": len(routes), "components": len(comps)}, "read_only": True}


def _lca(places, a, b):
    ca = _chain(places, a)
    cb = set(_chain(places, b))
    return next((x for x in ca if x in cb), None)


def _child_under(places, pid, anc):
    """the ancestor-or-self of pid that is a direct child of `anc` (None when pid is anc itself or anc is not above it)"""
    ch = _chain(places, pid)
    if anc not in ch:
        return None
    k = ch.index(anc)
    return ch[k - 1] if k > 0 else None


def summary(r) -> dict:
    out = {}
    for f in r["findings"]:
        out[f["code"]] = out.get(f["code"], 0) + 1
    return out
