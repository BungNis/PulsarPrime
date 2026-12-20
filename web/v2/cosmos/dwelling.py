"""MAPGEN G4a · dwellings: everything with rooms is the same frame - floors -> rooms -> links (study report 20, plan G4 4-5 and 7).

    dw = dwelling.generate("seed", "tn_x_s3_0_h9", "row_house", occupants=5, era="medieval", culture="walled_medieval", wealth="common")
    dw.floors  dw.rooms  dw.links          the frame: a plan in metres (rooms are rectangles that SHARE walls, never overlap, never leave a gap)
    dw.gravity                             {"mode", "g", "down"} (+ per floor g for a spinning ring) - the narrator's "which way is down"
    dw.capacity                            life-support cap on the head-count (spaceborne) and beds >= occupants
    dw.check()                             adjacency rules, shared walls, reachability, public -> private, beds, cap (structured; the tests read it)
    dw.places(parent_id) -> {"places", "routes"}   valid v2 place dicts + routes (minutes from the plan; a pinned value always wins)
    dwelling.dock(a, port_a, b, port_b)    a temporary link between two frames (and `route` for atlas); dropping it removes the way

How a floor is drawn ("room-frame" style of the approved samples): a SPINE of cells (a corridor, a hall, a lift lobby, a module node) with a
row of rooms on each side. Rooms are sorted by privacy and cut into chunks along the spine, so the further from the floor's access cell the
more private the room (BFS depth never falls as privacy rises). Rooms that must touch are put side by side; rooms that must not touch are
kept apart; the layout is tried 40 ways (seeded) and the one with the fewest broken rules wins. Rings / hubs / chains use the same tools
(courtyard ring: rooms around a central courtyard; chain: rooms in a row for a hut or a tent). A hull is never drawn - the shape of a ship
or a house is only the shadow of its rooms (renderer).

Hand-made places (the author's own rooms) are PINS: `pins=` fixes ids, kinds, floors and any link minutes; the generator only decides where
they sit. Nothing in this file names a campaign, a ship or a room: all names come from the data and the pins.
"""
import json
import math
from functools import lru_cache
from pathlib import Path

from . import adjust as ADJ
from .seedrng import rng
from .settle import Rnd, era_index, ERA_ORDER, _dwell_templates, template as _town_template  # noqa: F401

DATA = Path(__file__).resolve().parent.parent / "data" / "cosmos"
MPM = 70.0                                 # metres per minute inside a building (dwellings/common.json walk_model)


def _rd(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _base_common() -> dict:
    return _rd(DATA / "dwellings" / "common.json")


@lru_cache(maxsize=1)
def _base_gen() -> dict:
    return _rd(DATA / "dwelling_gen.json")


def common() -> dict:
    return ADJ.table("dwellings_common", _base_common)


def gen() -> dict:
    return ADJ.table("dwelling_gen", _base_gen)


def ROOM() -> dict:
    return {k["id"]: k for k in common()["room_kinds"]}


def LINK() -> dict:
    return {k["id"]: k for k in common()["link_kinds"]}


def _kind_th() -> dict:
    return {k["id"]: k["th"] for k in common()["room_kinds"]}


def templates() -> dict:
    return _dwell_templates()


def _eps():
    return gen()["geometry"]["eps"]


# ------------------------------------------------------------------------------------------------ rect helpers
def _wall(a, b):
    """shared wall of two rects: (length, door_x, door_y) or (0, 0, 0). Rects are dicts with x y w h (top-left)."""
    e = 0.02
    best = (0.0, 0.0, 0.0)
    for (p, q) in ((a, b), (b, a)):
        if abs((p["x"] + p["w"]) - q["x"]) < e:                       # p's east wall = q's west wall
            lo, hi = max(p["y"], q["y"]), min(p["y"] + p["h"], q["y"] + q["h"])
            if hi - lo > best[0]:
                best = (hi - lo, q["x"], (lo + hi) / 2)
        if abs((p["y"] + p["h"]) - q["y"]) < e:                       # p's south wall = q's north wall
            lo, hi = max(p["x"], q["x"]), min(p["x"] + p["w"], q["x"] + q["w"])
            if hi - lo > best[0]:
                best = (hi - lo, (lo + hi) / 2, q["y"])
    return best


def _overlap(a, b) -> float:
    ox = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
    oy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
    return ox * oy if ox > _eps() and oy > _eps() else 0.0


def _ctr(r):
    return (r["x"] + r["w"] / 2, r["y"] + r["h"] / 2)


# ------------------------------------------------------------------------------------------------ the frame
class Dwelling:
    """floors (ordered top -> bottom by level), rooms {id: room}, links [link]; every room: {id, kind, th, floor, x, y, w, h, area, zone, privacy, cell, structural, pinned}"""

    def __init__(self, ident, tid, T):
        self.pack = ADJ.active_pack()
        self.id, self.tid, self.T = ident, tid, T
        self.floors, self.rooms, self.links = [], {}, []
        self.notes, self.compartments = [], []
        self.gravity, self.capacity, self.pins = {}, {}, None
        self.occupants = 0
        self.entry = None
        self.era = self.culture = None
        self.wealth = "common"
        self.view = T["view"]
        self.circulation = T["circulation"]

    # ---- structure -------------------------------------------------------------------------------------------
    def floor(self, fid):
        return next(f for f in self.floors if f["id"] == fid)

    def rooms_on(self, fid):
        return [r for r in self.rooms.values() if r["floor"] == fid]

    def real_rooms(self):
        return [r for r in self.rooms.values() if not r.get("structural")]

    def link_graph(self, blocked=()):
        """{room: [(other, link)]} of the walkable, not-blocked links (links to 'outside' are not edges)"""
        g = {k: [] for k in self.rooms}
        for l in self.links:
            if not l["walkable"] or l["id"] in blocked or l.get("temporary_off"):
                continue
            if l["a"] in g and l["b"] in g:
                g[l["a"]].append((l["b"], l))
                g[l["b"]].append((l["a"], l))
        return g

    def reachable(self, start=None, blocked=()):
        """rooms a person can walk to from `start` (default: the entry) without using the blocked (sealed) links"""
        start = start or self.entry
        g = self.link_graph(blocked)
        seen, st = {start}, [start]
        while st:
            q = st.pop()
            for o, _ in g[q]:
                if o not in seen:
                    seen.add(o)
                    st.append(o)
        return seen

    def link_minutes(self, l):
        return l["minutes"]

    def minutes(self, a, b, blocked=()):
        """walking minutes a -> b over the plan (links' minutes; pinned ones win). None when not reachable."""
        import heapq
        g = self.link_graph(blocked)
        best, h = {a: 0.0}, [(0.0, a)]
        while h:
            d, q = heapq.heappop(h)
            if q == b:
                return d
            if d > best.get(q, 1e18):
                continue
            for o, l in g[q]:
                nd = d + l["minutes"]
                if nd < best.get(o, 1e18):
                    best[o] = nd
                    heapq.heappush(h, (nd, o))
        return None

    def depth(self, fid):
        """BFS hops inside one floor from its access cell: {room: hops}"""
        acc = self.floor(fid)["access"]
        g = {k: [] for k in self.rooms if self.rooms[k]["floor"] == fid}
        for l in self.links:
            if l["walkable"] and l["a"] in g and l["b"] in g:
                g[l["a"]].append(l["b"])
                g[l["b"]].append(l["a"])
        d, q = {acc: 0}, [acc]
        for x in q:
            for o in g[x]:
                if o not in d:
                    d[o] = d[x] + 1
                    q.append(o)
        return d

    def gravity_at(self, fid=None) -> dict:
        """{"mode", "g", "down"} for a floor (a ring is lighter near the axis)"""
        g = dict(self.gravity)
        if fid is not None and "floor_g" in g:
            g = dict(g, g=g["floor_g"].get(fid, g.get("g")))
        g.pop("floor_g", None)
        return g

    # ---- check: what the tests (and the ruler later) read ---------------------------------------------------------
    def check(self) -> dict:
        out = {"overlaps": [], "adjacency": [], "unreachable": [], "privacy": [], "pins_moved": [], "gaps": [], "beds": None, "cap": None, "walk": []}
        rs = self.rooms
        ids = sorted(rs)
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                if rs[a]["floor"] == rs[b]["floor"] and _overlap(rs[a], rs[b]) > 0:
                    out["overlaps"].append((a, b))
        reach = self.reachable()
        out["unreachable"] = sorted(k for k in rs if k not in reach and not rs[k].get("shaft"))
        out["adjacency"] = self.adjacency_report()
        for f in self.floors:
            if f.get("style") == "ring":
                continue                                    # a courtyard plan: every room opens onto the court (depth is equal by design)
            d = self.depth(f["id"])
            lst = [(rs[k]["privacy"], d.get(k, 99), k) for k in d if rs[k]["privacy"] >= 1 and not rs[k].get("cell") and not rs[k].get("cellroom") and not rs[k].get("structural") and k != f["access"]]
            bad = [(a, b) for a in lst for b in lst if a[0] < b[0] and a[1] > b[1]]
            out["privacy"] += [(f["id"], a[2], b[2]) for a, b in bad]
        # gaps: a floor's rooms must form one block with no empty row inside the spine's length (rooms flush)
        for f in self.floors:
            for r in self.rooms_on(f["id"]):
                if r.get("annex"):
                    continue
                if not any(_wall(r, o)[0] > 0 for o in self.rooms_on(f["id"]) if o["id"] != r["id"]) and len(self.rooms_on(f["id"])) > 1:
                    out["gaps"].append(r["id"])
        for l in self.links:
            if l["walkable"] and not l.get("pinned") and l["a"] in rs and l["b"] in rs and rs[l["a"]]["floor"] == rs[l["b"]]["floor"] and l["kind"] in ("door", "archway", "hatch"):
                if l["minutes"] > common()["walk_model"]["adjacent_rooms_max_minutes"] + 1e-9:
                    out["walk"].append((l["id"], l["minutes"]))
        out["beds"] = self.capacity.get("beds")
        out["cap"] = self.capacity
        return out

    def adjacency_report(self) -> list:
        """[{rule, kind, ok, applicable, a, b}] for every adjacency rule whose group applies and whose rooms exist on one floor"""
        grp = set(self.T["adjacency_groups"])
        rep = []
        rs = self.rooms
        by_kind = {}
        for r in rs.values():
            if not r.get("structural"):
                by_kind.setdefault(r["kind"], []).append(r)
        for ru in common()["adjacency_rules"]:
            if ru["applies_to"] not in grp:
                continue
            A = [r for r in by_kind.get(ru["a"], []) if not r.get("annex")]
            if not A:
                continue
            kind = ru["kind"]
            if kind == "position":
                for a in A:
                    rep.append({"rule": ru["id"], "kind": kind, "a": a["id"], "b": ru["position"], "ok": self._position_ok(a, ru["position"]), "applicable": True})
                continue
            B = [r for r in by_kind.get(ru.get("b"), []) if not r.get("annex")]
            if not B:
                continue
            ok = None
            pair = None
            for a in A:
                for b in B:
                    if a["floor"] != b["floor"]:
                        continue
                    t = self._touch(a, b)
                    pair = (a["id"], b["id"])
                    hops = self._hops(a["id"], b["id"])
                    if kind in ("must_touch", "should_touch"):
                        ok = (ok or False) or t
                    elif kind == "must_not_touch":
                        ok = (True if ok is None else ok) and not t
                    elif kind == "near":
                        ok = (ok or False) or (hops is not None and hops <= ru["steps"])
                    elif kind == "far":
                        ok = (True if ok is None else ok) and (hops is None or hops >= ru["steps"])
            if ok is None:
                continue
            rep.append({"rule": ru["id"], "kind": kind, "a": pair[0], "b": pair[1], "ok": bool(ok), "applicable": True})
        return rep

    def _touch(self, a, b) -> bool:
        w = _wall(a, b)[0]
        if w >= gen()["geometry"]["door_min_wall_m"]:
            return True
        return any((l["a"], l["b"]) in ((a["id"], b["id"]), (b["id"], a["id"])) and l["kind"] in ("door", "archway", "hatch") for l in self.links)

    def _hops(self, a, b):
        g = {k: [] for k in self.rooms}
        for l in self.links:
            if l["walkable"] and l["a"] in g and l["b"] in g:
                g[l["a"]].append(l["b"])
                g[l["b"]].append(l["a"])
        d, q = {a: 0}, [a]
        for x in q:
            for o in g[x]:
                if o not in d:
                    d[o] = d[x] + 1
                    q.append(o)
        return d.get(b)

    def _position_ok(self, r, pos) -> bool:
        f = self.floor(r["floor"])
        xs = [q for q in self.rooms_on(f["id"]) if not q.get("annex")]
        x0 = min(q["x"] for q in xs)
        x1 = max(q["x"] + q["w"] for q in xs)
        L = max(x1 - x0, 1e-6)
        fx = (_ctr(r)[0] - x0) / L
        if pos == "bow":
            return fx >= 0.6
        if pos in ("stern", "street_front", "entry_side"):
            return fx <= 0.4
        if pos == "deepest":
            d = self.depth(f["id"])
            return d.get(r["id"], 0) >= max(d.values())
        if pos == "ground_floor":
            return f["level"] == min(q["level"] for q in self.floors)
        if pos == "top_floor":
            return f["level"] == max(q["level"] for q in self.floors)
        if pos == "below_ground":
            return f["level"] < 0
        if pos == "outer_rim":
            return fx <= 0.15 or fx >= 0.85 or f["level"] == min(q["level"] for q in self.floors)
        return True

    # ---- v2 places -------------------------------------------------------------------------------------------------
    def _room_name(self, r):
        n = r.get("name")
        if n:
            return n
        th = _kind_th().get(r["kind"], r["kind"])
        same = [q for q in self.rooms.values() if q["kind"] == r["kind"] and not q.get("structural")]
        if len(same) > 1:
            return f"{th} {sorted(x['id'] for x in same).index(r['id']) + 1}"
        return th

    def places(self, root_id, name=None, card=None, base=None) -> dict:
        """-> {"places": [root, floors (when >1), rooms], "routes": [...]}.
        card: the dwelling's own place dict (the house the town drew) - it is returned with the gravity of this frame added.
        base: {id: existing card} of a campaign: an id found there is a PATCH (the card kept, `parent`/`frame` set), so a hand-made room keeps its name and text."""
        g = gen()
        base = base or {}
        P, Rt = [], []
        multi = len(self.floors) > 1
        root = dict(base.get(root_id) or card or {"id": root_id, "name": name or root_id, "layer_name": "บ้าน", "src": "cosmos"})
        root["id"] = root_id
        env = dict(root.get("env") or {})
        env["gravity"] = dict(self.gravity_at(), note_th=g["gravity_note_th"].get(self.gravity.get("mode"), ""))
        root["env"] = env
        if self.view:
            root.setdefault("looks", {})
            root["looks"] = dict(root["looks"], view=self.view)
        if self.capacity.get("cap") is not None:
            root["cap"] = {"people": self.capacity["cap"], "reason": "dwell_life_support_cap"}
        P.append(root)
        space = self.T["group"] in ("space",)
        fl_layer = g["floor_layer"]["space" if space else "ground"]
        pid = {}
        long_floor = {}
        for f in self.floors:
            rooms = [r for r in self.rooms_on(f["id"]) if not r.get("structural")]
            far = max([self.minutes(f["access"], r["id"]) or 0 for r in rooms] or [0])
            long_floor[f["id"]] = far > 1.0 and not self.pins
        if multi:
            for f in self.floors:
                fid = f["id"] if self.pins else f"{root_id}_{f['id']}"
                pid[f["id"]] = fid
                lvl_rank = sorted(x["level"] for x in self.floors).index(f["level"]) + 1
                fname = f["th"] if space else f"ชั้น {lvl_rank} · {f['th']}"        # the floor's name never starts like one of its rooms (placecheck self_named_nest)
                card_f = dict(base.get(fid) or {"id": fid, "name": fname, "layer_name": fl_layer, "src": "cosmos", "can": ["walk"], "about": fname})
                card_f["id"], card_f["parent"] = fid, root_id
                gf = self.gravity_at(f["id"])
                if self.gravity.get("floor_g"):
                    card_f["env"] = dict(card_f.get("env") or {}, gravity=dict(gf, note_th=g["gravity_note_th"].get(gf.get("mode"), "")))
                if long_floor[f["id"]]:
                    card_f["links"] = "routes"
                P.append(card_f)
        else:
            if long_floor.get(self.floors[0]["id"]):
                P[0]["links"] = "routes"
        for r in self.rooms.values():
            if r.get("structural"):
                continue
            rid = r["id"] if self.pins else f"{root_id}_{r['id']}" if not r["id"].startswith(root_id) else r["id"]
            r["_pid"] = rid
        for r in self.rooms.values():
            if r.get("structural"):
                continue
            rid = r["_pid"]
            parent = pid[r["floor"]] if multi else root_id
            zone = r["zone"]
            card_r = dict(base.get(rid) or {"id": rid, "name": self._room_name(r), "layer_name": "ห้อง", "src": "cosmos", "tags": [r["kind"]],
                                           "about": f"{self._room_name(r)} ราว {round(r['area'])} ตารางเมตร", "can": list(g["can"].get(zone, ["walk"]))})
            card_r["id"], card_r["parent"] = rid, parent
            card_r["frame"] = {"floor": r["floor"], "x": round(r["x"], 2), "y": round(r["y"], 2), "w": round(r["w"], 2), "h": round(r["h"], 2), "kind": r["kind"],
                               "privacy": r["privacy"], "area": round(r["area"], 1)}
            if r.get("annex"):
                card_r["frame"]["annex"] = True
            P.append(card_r)
        # routes: floors are the places stairs / lifts / ladders join (a pinned minute wins); a long floor (> 1 min across) keeps its doors as routes
        def pl(room_id):
            r = self.rooms.get(room_id)
            return None if r is None or r.get("structural") else r["_pid"]

        cross = {}
        for l in self.links:
            ra, rb = self.rooms.get(l["a"]), self.rooms.get(l["b"])
            if ra and rb and ra["floor"] != rb["floor"] and multi:
                key = tuple(sorted((ra["floor"], rb["floor"])))
                cross.setdefault(key, []).append(l)
        for (fa, fb), ls in sorted(cross.items()):
            l = min(ls, key=lambda x: x["minutes"])
            fa, fb = self.rooms[l["a"]]["floor"], self.rooms[l["b"]]["floor"]            # the link's own direction (a pinned route keeps its id)
            rt = {"id": f"{pid[fa]}__{pid[fb]}", "a": pid[fa], "b": pid[fb], "minutes": max(1, math.ceil(l["minutes"] - 1e-9)),
                  "way": "inside", "kind": l["kind"], "sealed": bool(l["sealed"])}
            if l.get("pinned"):
                rt["pinned"] = True
            Rt.append(rt)
        for f in self.floors:
            if not long_floor.get(f["id"]):
                continue
            holder = pid[f["id"]] if multi else root_id
            acc = self.rooms[f["access"]]
            acc_id = acc["_pid"] if not acc.get("structural") else None
            for l in self.links:
                ra, rb = self.rooms.get(l["a"]), self.rooms.get(l["b"])
                if ra and rb and ra["floor"] == f["id"] == rb["floor"] and l["walkable"] and not ra.get("structural") and not rb.get("structural"):
                    Rt.append({"id": f"{ra['_pid']}__{rb['_pid']}", "a": ra["_pid"], "b": rb["_pid"], "minutes": max(1, math.ceil(l["minutes"] - 1e-9)), "way": "inside",
                               "kind": l["kind"], "sealed": bool(l["sealed"])})
            if acc_id:
                Rt.append({"id": f"{holder}__{acc_id}", "a": holder, "b": acc_id, "minutes": 1, "way": "inside", "kind": "door", "sealed": False})
        return {"places": P, "routes": Rt}


# ------------------------------------------------------------------------------------------------ building the room list
def _room_spec_list(r, T, occ, era, culture, wealth, size, tid):
    g = gen()
    w = g["wealth"][wealth]
    floors = []
    for fl in T["floors"]:
        rooms = []
        for spec in fl["rooms"]:
            lo, hi = spec["n"]
            if "per_occupants" in spec:
                n = max(lo, min(hi, math.ceil(occ / spec["per_occupants"])))
            else:
                n = lo
            if not spec.get("required", False):
                p = w["optional"] + (0.25 if (size or 0) > 0.7 else 0)
                if r.u() >= min(p, 1.0):
                    n = 0
            for _ in range(n):
                rooms.append({"kind": spec["kind"]})
        floors.append({"id": fl["id"], "th": fl["th"], "level": fl["level"], "rooms": rooms})
    return floors


def _apply_rules(floors, T, tid, era, culture, wealth, notes):
    circ = T["circulation"]
    for ru in common()["era_culture_rules"]:
        w = ru["when"]
        if "eras" in w and era not in w["eras"]:
            continue
        if "cultures" in w and culture not in w["cultures"]:
            continue
        if "templates" in w and tid not in w["templates"]:
            continue
        if "wealth" in w and wealth not in w["wealth"]:
            continue
        ef = ru["effect"]
        if "move_room" in ef:
            for f in floors:
                for rm in f["rooms"]:
                    if rm["kind"] == ef["move_room"]:
                        rm["kind"], rm["annex"] = ef["to"], True
                        notes.append((ru["reasons"][0], f"{ef['move_room']}->{ef['to']}"))
        elif "detach_room" in ef:
            for f in floors:
                for rm in f["rooms"]:
                    if rm["kind"] == ef["detach_room"]:
                        rm["annex"] = True
                        notes.append((ru["reasons"][0], ef["detach_room"]))
        elif "add_room" in ef:
            kind = ef["add_room"]
            if not any(rm["kind"] == kind for f in floors for rm in f["rooms"]):
                tgt = min(floors, key=lambda f: f["level"]) if kind == "stilt_space" else next((f for f in floors if f["level"] == 0), floors[0])
                tgt["rooms"].append({"kind": kind})
                notes.append((ru["reasons"][0], f"+{kind}"))
        elif "circulation" in ef:
            circ = ef["circulation"]
            notes.append((ru["reasons"][0], f"circulation={circ}"))
    return circ


# ------------------------------------------------------------------------------------------------ layout
def _pref(rooms_rules, kind):
    """-1 stern side, +1 bow side, 0 none (from adjacency position rules of the dwelling's groups)"""
    return rooms_rules.get(kind, 0)


def _layout_floor(r, fl, T, circ, rules, dep_override=None):
    """place one floor's rooms. fl = {"id","level","rooms":[room dicts with area/privacy/kind/id]} -> mutates rooms (x,y,w,h), returns (cells, access_id)"""
    G = gen()["geometry"]
    rooms = [q for q in fl["rooms"] if not q.get("annex")]
    side = [q for q in rooms if not q.get("cellroom")]
    cellrooms = [q for q in rooms if q.get("cellroom")]
    if not rooms:
        return {"style": "empty"}
    areas = sorted(q["area"] for q in rooms)
    med = areas[len(areas) // 2]
    dep = dep_override or max(G["row_depth"][0], min(G["row_depth"][1], math.sqrt(med * 1.1)))
    tot = sum(q["area"] for q in rooms)
    sw = G["spine_w"][0] if tot < 120 else G["spine_w"][1] if tot < 600 else G["spine_w"][2]
    if circ in ("single_space", "linked_chain", "enfilade", "compound_decks", "tree") and not any(q["kind"] == "module_node" for q in rooms):
        return _layout_chain(r, fl, rooms, dep, rules, T)
    if circ in ("courtyard_ring", "hub") and len(side) >= 3:
        return _layout_ring(r, fl, rooms, dep, rules, T)
    return _layout_spine(r, fl, rooms, dep, sw, rules, T)


def _score(fl, rooms, cells, rules, T):
    """smaller is better: broken must_touch / must_not_touch (hard) and should_touch / position (soft) rules on this floor"""
    sc = 0.0
    byk = {}
    for q in rooms:
        byk.setdefault(q["kind"], []).append(q)
    x0 = min(q["x"] for q in rooms)
    x1 = max(q["x"] + q["w"] for q in rooms)
    L = max(x1 - x0, 1e-6)
    for ru in rules:
        A = byk.get(ru["a"], [])
        if not A:
            continue
        if ru["kind"] == "position":
            for a in A:
                fx = (_ctr(a)[0] - x0) / L
                pos = ru["position"]
                if pos == "bow" and fx < 0.6:
                    sc += 2
                elif pos in ("stern", "street_front", "entry_side") and fx > 0.4:
                    sc += 2
                elif pos == "outer_rim" and 0.15 < fx < 0.85:
                    sc += 1.5
                elif pos == "deepest" and 0.2 < fx < 0.8:
                    sc += 1.5
            continue
        B = byk.get(ru.get("b"), [])
        for a in A:
            for b in B:
                t = _wall(a, b)[0] >= gen()["geometry"]["door_min_wall_m"]
                if ru["kind"] == "near" and math.hypot(*(a_ - b_ for a_, b_ in zip(_ctr(a), _ctr(b)))) > 14.0 * ru["steps"]:
                    sc += 0.6
                if ru["kind"] == "must_touch" and not t:
                    sc += 5
                elif ru["kind"] == "should_touch" and not t:
                    sc += 1
                elif ru["kind"] == "must_not_touch" and t:
                    sc += 6
    return sc


def _cut(items, n):
    """split a list into n consecutive near-equal chunks"""
    n = max(1, min(n, len(items))) if items else 0
    out, k = [], 0
    for i in range(n):
        m = len(items) * (i + 1) // n - k
        out.append(items[k:k + m])
        k += m
    return out


def _tie_key(rooms, rules):
    """{room id: -1|0|1}: inside one privacy level the partner of a must_touch rule that is MORE private goes first, the less private one last,
    so that the two meet at the seam between the levels"""
    out = {q["id"]: 0 for q in rooms}
    for ru in rules:
        if ru["kind"] not in ("must_touch", "should_touch"):
            continue
        for a in rooms:
            if a["kind"] != ru["a"]:
                continue
            for b in rooms:
                if b["kind"] == ru.get("b") and a["privacy"] != b["privacy"]:
                    lo, hi = (a, b) if a["privacy"] < b["privacy"] else (b, a)
                    out[lo["id"]], out[hi["id"]] = 1, -1
    return out


def _pair_fix(levels, rules):
    """keep must_touch partners in ONE level of a spine (so they can sit side by side)"""
    for ru in rules:
        if ru["kind"] not in ("must_touch", "should_touch"):
            continue
        ia = ib = None
        for i, lv in enumerate(levels):
            for q in lv:
                if q["kind"] == ru["a"] and ia is None:
                    ia = (i, q)
                if q["kind"] == ru.get("b") and ib is None:
                    ib = (i, q)
        if ia and ib and ia[0] != ib[0]:
            levels[ib[0]].remove(ib[1])
            levels[ia[0]].append(ib[1])
    return levels


def _pull_pairs(lists, rules):
    """lists = [row, row...] of one cell: partners of a must_touch rule end up adjacent in ONE row"""
    for ru in rules:
        if ru["kind"] not in ("must_touch", "should_touch"):
            continue
        pa = next(((li, q) for li, lst in enumerate(lists) for q in lst if q["kind"] == ru["a"]), None)
        pb = next(((li, q) for li, lst in enumerate(lists) for q in lst if q["kind"] == ru.get("b")), None)
        if pa and pb:
            lists[pb[0]].remove(pb[1])
            tgt = lists[pa[0]]
            tgt.insert(tgt.index(pa[1]) + 1, pb[1])
    return lists


def _layout_spine(r, fl, rooms, dep, sw, rules, T):
    cfg = gen()["geometry"]
    MINW = cfg["min_room_w"]
    cellrooms = [q for q in rooms if q.get("cellroom")]
    access = next((q for q in cellrooms if q["kind"] in ("entry_hall",)), None) or next((q for q in cellrooms if q["kind"] in ("lift_lobby", "stair_hall")), None)
    nodes = [q for q in cellrooms if q["kind"] == "module_node"]
    corridors = [q for q in cellrooms if q["kind"] == "corridor"]
    side = [q for q in rooms if q is not access and q not in nodes and q not in corridors]
    acc_partners = []
    if access is not None:                      # rooms that must touch the entry hall / lobby sit in ITS rows (depth 1), the others hang off later cells
        for ru in rules:
            if ru["kind"] in ("must_touch", "should_touch"):
                other = ru.get("b") if ru["a"] == access["kind"] else ru["a"] if ru.get("b") == access["kind"] else None
                if other:
                    q = next((q for q in side if q["kind"] == other and q not in acc_partners), None)
                    if q:
                        acc_partners.append(q)
        side = [q for q in side if q not in acc_partners]
    tie = _tie_key(side, rules)
    sep_a = {ru["a"] for ru in rules if ru["kind"] == "must_not_touch"}
    sep_b = {ru.get("b") for ru in rules if ru["kind"] == "must_not_touch"} - sep_a
    prefs = {}
    for ru in rules:
        if ru["kind"] == "position":
            prefs[ru["a"]] = {"stern": -1, "bow": 1, "street_front": -1, "entry_side": -1, "outer_rim": 1}.get(ru["position"], 0)
    shipish = T["group"] in ("space",) or "ship" in T["adjacency_groups"]
    best = None
    for att in range(cfg["candidates"] * 5):
        if att >= cfg["candidates"] and best is not None and best[0] < 5:
            break                                   # only a broken HARD rule earns the extra tries
        rr = Rnd(r.r.random(), "layout", fl["id"], att)
        order = sorted(side, key=lambda q: (q["privacy"], 0 if q.get("entry") else 1, 1 if q["kind"] in ("vault", "treasury") else 0, tie[q["id"]], rr.u() if att else 0.0, q["id"]))
        if nodes:
            n_lv = len(nodes)
        else:
            per = 4 if len(order) > 6 else 3
            if shipish and len(order) >= 4:
                per *= 2
            n_lv = max(1, math.ceil(len(order) / per)) if order else 0
        levels = [list(x) for x in _cut(order, n_lv)] if order else []
        levels = _pair_fix(levels, rules)
        Wl, El = [], []
        for lv in levels:
            w_, e_ = [], []
            for q in lv:
                p = prefs.get(q["kind"], 0)
                if nodes:
                    e_.append(q)
                elif p < 0:
                    w_.append(q)
                elif p > 0:
                    e_.append(q)
                elif shipish and len(order) >= 4:
                    (w_ if (len(w_) < len(e_) or (len(w_) == len(e_) and rr.u() < 0.5)) else e_).append(q)
                else:
                    e_.append(q)
            for ru in rules:                                           # a must_touch pair split by the W/E choice: B follows A
                if ru["kind"] in ("must_touch", "should_touch"):
                    for src, dst in ((w_, e_), (e_, w_)):
                        qa = next((q for q in dst if q["kind"] == ru["a"]), None)
                        qb = next((q for q in src if q["kind"] == ru.get("b")), None)
                        if qa and qb:
                            src.remove(qb)
                            dst.append(qb)
            Wl.append(w_)
            El.append(e_)
        if not nodes:
            while Wl and not Wl[-1]:
                Wl.pop()
            while El and not El[-1]:
                El.pop()
        if nodes:
            order_cells = ([{"room": access, "rooms": list(acc_partners)}] if access is not None else []) + [{"room": n_, "rooms": list(lv)} for n_, lv in zip(nodes, El)]
            acc_idx = 0
        else:
            corr = list(corridors)
            order_cells = [{"room": None, "rooms": lv} for lv in reversed(Wl)] + [{"room": access, "rooms": list(acc_partners)}] + [{"room": None, "rooms": lv} for lv in El]
            acc_idx = len(Wl)
            for c in order_cells:                                    # a corridor the template lists becomes one of the spine cells
                if c["room"] is None and corr:
                    c["room"] = corr.pop(0)
        for c in order_cells:
            ns, ss = [], []
            sn = ssum = 0.0
            for q in sorted(c["rooms"], key=lambda q: -q["area"]):
                wq = max(q["area"] / dep, MINW)
                if att >= cfg["candidates"] and q["kind"] in sep_a:        # extra tries: partners of a must_not_touch rule on opposite rows
                    ns.append(q)
                    sn += wq
                elif att >= cfg["candidates"] and q["kind"] in sep_b:
                    ss.append(q)
                    ssum += wq
                elif sn <= ssum:
                    ns.append(q)
                    sn += wq
                else:
                    ss.append(q)
                    ssum += wq
            keyf = lambda q: (prefs.get(q["kind"], 0), q["privacy"], 0 if q.get("entry") else 1, 1 if q["kind"] in ("vault", "treasury") else 0)
            ns.sort(key=keyf)
            ss.sort(key=keyf)
            _pull_pairs([ns, ss], rules)
            c["N"], c["S"] = ns, ss
        x = 0.0
        for c in order_cells:
            ln_ = sum(max(q["area"] / dep, MINW) for q in c["N"])
            ls_ = sum(max(q["area"] / dep, MINW) for q in c["S"])
            room = c["room"]
            Lk = max(ln_, ls_, cfg["min_cell_m"])
            if room is not None and room["area"] / sw > Lk:
                Lk = room["area"] / sw
            c["x"], c["L"] = x, Lk
            for lst, ln_s, y in ((c["N"], ln_, -sw / 2 - dep), (c["S"], ls_, sw / 2)):
                xx = x
                for q in lst:
                    wq = max(q["area"] / dep, MINW) * (Lk / ln_s)
                    q.update(x=xx, y=y, w=wq, h=dep)
                    xx += wq
            if room is not None:
                room.update(x=x, y=-sw / 2, w=Lk, h=sw)
            x += Lk
        flat = [q for c in order_cells for q in c["N"] + c["S"]]
        sc = _score(fl, flat + [c["room"] for c in order_cells if c["room"] is not None], order_cells, rules, T)
        if best is None or sc < best[0]:
            best = (sc, [dict(x=q["x"], y=q["y"], w=q["w"], h=q["h"], id=q["id"]) for q in flat], [(c["x"], c["L"]) for c in order_cells],
                    [(c["room"]["id"] if c["room"] else None, [q["id"] for q in c["N"]], [q["id"] for q in c["S"]]) for c in order_cells], acc_idx)
        if sc == 0:
            break
    sc, geo, cxs, cinfo, acc_idx = best
    gm = {g_["id"]: g_ for g_ in geo}
    for q in side + acc_partners:
        g_ = gm[q["id"]]
        q.update(x=g_["x"], y=g_["y"], w=g_["w"], h=g_["h"], area=g_["w"] * g_["h"])
    cells = []
    for (x, L), (rid, nn, ss) in zip(cxs, cinfo):
        cells.append({"x": x, "L": L, "room": rid, "N": nn, "S": ss})
    used = {c["room"] for c in cells if c["room"]}
    fl["rooms"][:] = [q for q in fl["rooms"] if not (q["kind"] == "corridor" and q.get("cellroom") and q["id"] not in used)]
    return {"style": "spine", "cells": cells, "acc_idx": acc_idx, "sw": sw, "dep": dep, "score": sc}


def _layout_chain(r, fl, rooms, dep, rules, T):
    """rooms in one row (hut, tent, chain of modules, linked houses): entry first, by privacy; every neighbour pair gets a door"""
    cfg = gen()["geometry"]
    best = None
    for att in range(cfg["candidates"]):
        rr = Rnd(r.r.random(), "chain", fl["id"], att)
        tie = _tie_key(rooms, rules)
        order = sorted(rooms, key=lambda q: (0 if q.get("entry") else 1, q["privacy"], tie[q["id"]], rr.u() if att else 0.0, q["id"]))
        for ru in rules:
            if ru["kind"] in ("must_touch", "should_touch") and next((q for q in order if q["kind"] == ru["a"]), {"privacy": -1})["privacy"] == next((q for q in order if q["kind"] == ru.get("b")), {"privacy": -2})["privacy"]:
                qa = next((q for q in order if q["kind"] == ru["a"]), None)
                qb = next((q for q in order if q["kind"] == ru.get("b")), None)
                if qa and qb:
                    order.remove(qb)
                    order.insert(order.index(qa) + 1, qb)
        x = 0.0
        for q in order:
            wq = max(q["area"] / dep, cfg["min_room_w"])
            q.update(x=x, y=-dep / 2, w=wq, h=dep, area=wq * dep)
            x += wq
        sc = _score(fl, order, [], rules, T)
        if best is None or sc < best[0]:
            best = (sc, [(q["id"], q["x"], q["w"]) for q in order])
        if sc == 0:
            break
    sc, geo = best
    gm = {i: (x, w) for i, x, w in geo}
    for q in rooms:
        q.update(x=gm[q["id"]][0], w=gm[q["id"]][1], y=-dep / 2, h=dep)
    return {"style": "chain", "order": [i for i, _, _ in geo], "dep": dep, "score": sc}


def _layout_ring(r, fl, rooms, dep, rules, T):
    """rooms around a central courtyard / hall (courtyard house, palace, farmhouse, temple, castle): N and S rows, W and E columns"""
    cfg = gen()["geometry"]
    center = next((q for q in rooms if q["kind"] in ("courtyard", "garden", "plaza", "hall", "grand_hall", "temple_hall", "throne_room")), None)
    side = [q for q in rooms if q is not center]
    tot = sum(q["area"] for q in side)
    carea = center["area"] if center else max(12.0, 0.2 * tot)
    if center is None:
        center = {"id": f"{fl['id']}_court", "kind": "courtyard", "floor": fl["id"], "area": carea, "privacy": 1, "zone": "outdoor", "th": ROOM()["courtyard"]["th"], "cellroom": False}
        fl["rooms"].append(center)
    best = None
    for att in range(cfg["candidates"]):
        rr = Rnd(r.r.random(), "ring", fl["id"], att)
        order = sorted(side, key=lambda q: (q["privacy"], 0 if q.get("entry") else 1, rr.u() if att else 0.0, q["id"]))
        cw = ch = math.sqrt(carea)
        while True:
            cap = dep * (2 * (cw + 2 * dep) + 2 * ch)
            if cap >= tot * 0.98:
                break
            cw *= 1.1
            ch *= 1.1
        L = {"S": cw + 2 * dep, "N": cw + 2 * dep, "W": ch, "E": ch}
        sides = {"S": [], "N": [], "W": [], "E": []}
        used = {k: 0.0 for k in sides}
        seq = ["S", "E", "N", "W"]
        for q in order:                                   # public rooms on the entry (south) side first, private ones round to the north
            wq = max(q["area"] / dep, cfg["min_room_w"])
            for s_ in seq:
                if used[s_] + wq <= L[s_] * 1.02 or s_ == seq[-1]:
                    sides[s_].append(q)
                    used[s_] += wq
                    break
        for ru in rules:
            if ru["kind"] in ("must_touch", "should_touch"):
                sa = next((k for k, v in sides.items() if any(q["kind"] == ru["a"] for q in v)), None)
                sb = next((k for k, v in sides.items() if any(q["kind"] == ru.get("b") for q in v)), None)
                if sa and sb:
                    qa = next(q for q in sides[sa] if q["kind"] == ru["a"])
                    qb = next(q for q in sides[sb] if q["kind"] == ru.get("b"))
                    sides[sb].remove(qb)
                    sides[sa].insert(sides[sa].index(qa) + 1, qb)
        cx, cy = dep, dep                                 # courtyard top-left
        # scale each side to its length, flush
        def put(s_, lst):
            if not lst:
                return
            tot_w = sum(max(q["area"] / dep, cfg["min_room_w"]) for q in lst)
            f = L[s_] / tot_w
            pos = 0.0
            for q in lst:
                wq = max(q["area"] / dep, cfg["min_room_w"]) * f
                if s_ == "N":
                    q.update(x=cx - dep + pos, y=cy - dep, w=wq, h=dep)
                elif s_ == "S":
                    q.update(x=cx - dep + pos, y=cy + ch, w=wq, h=dep)
                elif s_ == "W":
                    q.update(x=cx - dep, y=cy + pos, w=dep, h=wq)
                else:
                    q.update(x=cx + cw, y=cy + pos, w=dep, h=wq)
                pos += wq
        for s_, lst in sides.items():
            put(s_, lst)
        center.update(x=cx, y=cy, w=cw, h=ch, cell=True)
        sc = _score(fl, side + ([center] if center else []), [], rules, T)
        if best is None or sc < best[0]:
            best = (sc, {q["id"]: (q["x"], q["y"], q["w"], q["h"]) for q in side}, (cx, cy, cw, ch), {k: [q["id"] for q in v] for k, v in sides.items()})
        if sc == 0:
            break
    sc, geo, (cx, cy, cw, ch), sides = best
    for q in side:
        q["x"], q["y"], q["w"], q["h"] = geo[q["id"]]
        q["area"] = q["w"] * q["h"]
    return {"style": "ring", "center": center["id"], "court": (cx, cy, cw, ch), "sides": sides, "dep": dep, "score": sc}


# ------------------------------------------------------------------------------------------------ generate
def generate(seed, ident, tid, *, occupants=None, era="medieval", culture=None, wealth="common", size=None, pins=None, planet_g=1.0, gravity=None, view=None, pack=None) -> Dwelling:
    with ADJ.using(pack if pack is not None else ADJ.active_pack()):
        return _generate(seed, ident, tid, occupants=occupants, era=era, culture=culture, wealth=wealth, size=size, pins=pins,
                         planet_g=planet_g, gravity=gravity, view=view)


def _generate(seed, ident, tid, *, occupants=None, era="medieval", culture=None, wealth="common", size=None, pins=None, planet_g=1.0, gravity=None, view=None) -> Dwelling:
    T = templates()[tid]
    G = gen()
    r = Rnd(seed, "dwell", ident)
    dw = Dwelling(ident, tid, T)
    dw.pins = pins
    lo, hi = T["era_range"]
    if era_index(era) < era_index(lo) or era_index(era) > era_index(hi):
        dw.notes.append(("civ_dwell_era_clamped", era))
        era = lo if era_index(era) < era_index(lo) else hi
    dw.era, dw.culture, dw.wealth = era, culture, wealth
    occ = occupants if occupants is not None else max(T["occupants"][0], int(sum(T["occupants"]) / 2))
    occ = int(max(1, occ))
    # ---- room list -----------------------------------------------------------------------------------------
    notes = dw.notes
    if pins:
        floors = []
        for f in sorted(pins["floors"], key=lambda f: -f["level"]):
            floors.append({"id": f["id"], "th": f.get("name") or f["id"], "level": f["level"], "rooms": []})
        fm = {f["id"]: f for f in floors}
        for pr in pins["rooms"]:
            fm[pr["floor"]]["rooms"].append({"kind": pr["kind"], "id": pr["id"], "name": pr.get("name"), "pinned": True})
        circ = T["circulation"]
        notes.append(("civ_dwell_pin_kept", f"{len(pins['rooms'])} rooms"))
        if pins.get("occupants"):
            occ = pins["occupants"]
    else:
        floors = _room_spec_list(r, T, occ, era, culture, wealth, size, tid)
        circ = _apply_rules(floors, T, tid, era, culture, wealth, notes)
        notes.append(("civ_dwell_room_list", f"{sum(len(f['rooms']) for f in floors)} rooms"))
    dw.circulation = circ
    # beds >= occupants
    beds_of = lambda kind: G["beds"].get(kind, 0)
    bedrooms = [rm for f in floors for rm in f["rooms"] if beds_of(rm["kind"])]
    if bedrooms or any(beds_of(sp["kind"]) for fl_ in T["floors"] for sp in fl_["rooms"]):
        beds = sum(beds_of(rm["kind"]) for rm in bedrooms)
        spec_bed = next((sp for fl_ in T["floors"] for sp in fl_["rooms"] if beds_of(sp["kind"]) and sp["kind"] in ("bedroom", "cabin", "crew_quarters", "habitat_block", "dormitory", "sleeping_nook", "main_room")), None)
        guard = 0
        while beds < occ and spec_bed and not pins and guard < 40:
            fl_ = next((f for f in floors if any(rm["kind"] == spec_bed["kind"] for rm in f["rooms"])), floors[-1])
            if sum(1 for rm in fl_["rooms"] if rm["kind"] == spec_bed["kind"]) >= spec_bed["n"][1]:
                break
            fl_["rooms"].append({"kind": spec_bed["kind"]})
            beds += beds_of(spec_bed["kind"])
            notes.append(("civ_dwell_beds_added", spec_bed["kind"]))
            guard += 1
        if pins:
            beds = sum(beds_of(rm["kind"]) for f in floors for rm in f["rooms"])
        dw.capacity["beds"] = {"beds": beds, "occupants": occ, "ok": beds >= occ, "reason": "dwell_beds_cover_occupants"}
        if beds < occ and not pins:
            occ = max(beds, 1)
            dw.capacity["beds"].update(occupants=occ, ok=True)
            notes.append(("civ_dwell_cap_clamped", f"beds {beds}"))
    # ---- life support cap ---------------------------------------------------------------------------------------
    if T.get("life_support"):
        ls = G["life_support"]
        eff = ls["efficiency"].get(era, ls["default_eff"])
        units = []
        for f in floors:
            units += [rm for rm in f["rooms"] if rm["kind"] == "life_support"]
        integrated = False
        if not units:
            for f in floors:
                units += [rm for rm in f["rooms"] if rm["kind"] in ls["integrated_units_from"]]
            units = units[:max(1, len(units))] or [{"kind": "hull"}]
            integrated = True
            notes.append(("civ_dwell_cap_integrated_life", "no life_support room: the engine plant carries it"))
        # persons per unit from the unit's size (bigger plant = more people); pinned / unsized -> the middle of the range
        ppu_lo, ppu_hi = ls["ppu"]
        cap = 0.0
        for u in units:
            a = ROOM().get(u["kind"], {"area_m2": [10, 60]})["area_m2"]
            f_ = (G["wealth"][wealth]["area_f"] if u["kind"] != "life_support" else 0.5)
            cap += (ppu_lo + (ppu_hi - ppu_lo) * f_) * eff
        cap = max(1, int(round(cap)))
        dw.capacity.update({"cap": cap, "units": len(units), "efficiency": eff, "integrated": integrated, "reason": "dwell_life_support_cap"})
        if occ > cap:
            notes.append(("civ_dwell_cap_clamped", f"{occ}->{cap}"))
            occ = cap
    dw.occupants = occ
    # ---- areas + ids -------------------------------------------------------------------------------------------
    kc = {}
    wf = G["wealth"][wealth]["area_f"]
    sf = size if size is not None else wf
    for f in floors:
        for rm in f["rooms"]:
            k = rm["kind"]
            ri = ROOM()[k]
            lo_, hi_ = ri["area_m2"]
            fr = max(0.0, min(1.0, 0.5 * wf + 0.5 * sf + r.uni(-0.15, 0.15) + (min(0.25, occ / 60.0) if ri["zone"] in ("living", "public", "work") else 0.0)))
            rm["area"] = lo_ + (hi_ - lo_) * fr
            rm["privacy"], rm["zone"], rm["th"] = ri["privacy"], ri["zone"], ri["th"]
            rm["floor"] = f["id"]
            rm["cellroom"] = k in ("entry_hall", "lift_lobby", "stair_hall", "module_node", "corridor")
            if "id" not in rm:
                kc[k] = kc.get(k, 0) + 1
                rm["id"] = f"{k}{kc[k]}" if (kc[k] > 1 or sum(1 for ff in floors for q in ff["rooms"] if q["kind"] == k) > 1) else k
    # fix ids of single-instance kinds (the first got a bare id when more came later)
    # the entry room: the template's entry kind on the ground floor (a person arrives there)
    ent_kind = T["entry"]
    ground = min(floors, key=lambda f: abs(f["level"])) if not pins else None
    ent = None
    for f in ([ground] + floors if ground else floors):
        ent = next((rm for rm in f["rooms"] if rm["kind"] == ent_kind), None)
        if ent:
            break
    if ent:
        ent["entry"] = True
        if ent["kind"] in ("entry_hall",):
            ent["cellroom"] = True
    # ---- rules of this dwelling's groups ---------------------------------------------------------------------------
    grp = set(T["adjacency_groups"])
    rules = sorted((ru for ru in common()["adjacency_rules"] if ru["applies_to"] in grp), key=lambda ru: ru["kind"] == "must_touch")      # must_touch moves LAST: it has the last word on who sits next to whom
    # ---- layout per floor -------------------------------------------------------------------------------------------
    floors = [f for f in floors if f["rooms"]]
    layouts = {}
    for f in floors:
        dw.floors.append({"id": f["id"], "th": f["th"], "level": f["level"], "rooms": [], "access": None})
        fl = {"id": f["id"], "level": f["level"], "rooms": f["rooms"]}
        floor_rules = [ru for ru in rules if ru["a"] in {q["kind"] for q in f["rooms"]}]
        dep_over = None
        rr = Rnd(seed, "dwell", ident, "floor", f["id"])
        lay = _layout_floor(rr, fl, T, circ, floor_rules)
        layouts[f["id"]] = lay
    _assemble(dw, floors, layouts, T, circ, rules, notes, pins, seed, ident)
    # ---- gravity -------------------------------------------------------------------------------------------------------
    gv = dict(T["gravity"])
    if gravity:
        gv.update(gravity)
    gm = gv.get("mode")
    g_val = gv.get("g")
    if gv.get("g") == "planet" or gm == "planet_surface":
        g_val = planet_g
    elif gm == "zero_g":
        g_val = 0.0
    dw.gravity = {"mode": gm, "g": g_val, "down": gv.get("down"), "reasons": ["dwell_gravity_for_narrator"]}
    if gm == "spin" and T.get("view") == "ring_section":
        dw.gravity["floor_g"] = {f["id"]: round((g_val or 1.0) * G["ring_r_frac"].get(f["id"], 1.0), 3) for f in floors}
        notes.append(("civ_dwell_floor_gravity", "spin: g falls toward the axis"))
    if view:
        dw.view = view
    return dw


# ------------------------------------------------------------------------------------------------ assemble: rooms, cells, links
def _assemble(dw, floors, layouts, T, circ, rules, notes, pins, seed, ident):
    G = gen()
    cfg = G["geometry"]
    rooms = dw.rooms
    pinned_links = {tuple(sorted((l["a"], l["b"]))): l for l in (pins or {}).get("links", [])}
    have = {f["id"] for f in floors}
    cross = [c for c in T["links"] if c["from"] in have and c["to"] in have] if not pins else [{"kind": l["kind"], "from": l["a"], "to": l["b"], "minutes": l.get("minutes"), "pinned": True} for l in pins.get("links", [])]
    # which floors does a lift pass through? their shaft cell is structural
    level = {f["id"]: f["level"] for f in floors}
    lift_cols = []
    for cl in cross:
        if cl["kind"] in ("lift", "shaft"):
            lo_, hi_ = sorted((level[cl["from"]], level[cl["to"]]))
            lift_cols.append((cl, lo_, hi_))
    for f in floors:
        lay = layouts[f["id"]]
        fd = next(x for x in dw.floors if x["id"] == f["id"])
        fr = {q["id"]: q for q in f["rooms"]}
        sw = lay.get("sw", 1.4)
        if lay["style"] == "spine":
            cells = lay["cells"]
            # create the cell rooms
            made = []
            for i, c in enumerate(cells):
                if c["room"] is not None:
                    q = fr[c["room"]]
                    q.update(x=c["x"], y=-sw / 2, w=c["L"], h=sw, cell=True)
                    cid = q["id"]
                else:
                    cid = f"{f['id']}_cell{i}"
                    q = {"id": cid, "kind": "corridor", "floor": f["id"], "x": c["x"], "y": -sw / 2, "w": c["L"], "h": sw, "area": c["L"] * sw, "privacy": 0, "zone": "circulation",
                         "th": ROOM()["corridor"]["th"], "cell": True, "structural": bool(pins)}
                    f["rooms"].append(q)
                    fr[cid] = q
                made.append(cid)
            lay["cell_ids"] = made
            acc = made[lay["acc_idx"]]
            # a shaft that passes (not stops at) this floor: a structural cell, no doors
            passes = [cl for cl, lo_, hi_ in lift_cols if lo_ < level[f["id"]] < hi_]
            if passes:
                # put it right after the access cell: widen the plan by shifting everything east of it
                ax = fr[acc]
                dp = lay.get("dep", 3.0)
                shaft = {"id": f"{f['id']}_shaft", "kind": "lift_lobby", "floor": f["id"], "x": ax["x"] + ax["w"], "y": -sw / 2 - dp, "w": 2.2, "h": sw + 2 * dp, "area": 2.2 * (sw + 2 * dp),
                         "privacy": 0, "zone": "circulation", "th": "ปล่องลิฟต์", "cell": True, "structural": True, "shaft": True}
                for q in f["rooms"]:
                    if q is not shaft and q["x"] >= ax["x"] + ax["w"] - 1e-9 and q["id"] != acc:
                        q["x"] += 2.2
                f["rooms"].append(shaft)
                fr[shaft["id"]] = shaft
                lay["shaft"] = shaft["id"]
            fd["access"] = acc
            lay["acc_id"] = acc
        else:
            fd["access"] = None
    # ---- per-floor links + finish -----------------------------------------------------------------------------------------
    for f in floors:
        lay = layouts[f["id"]]
        fd = next(x for x in dw.floors if x["id"] == f["id"])
        for q in f["rooms"]:
            q.setdefault("structural", False)
            q["floor"] = f["id"]
            q.setdefault("cell", False)
            q["pinned"] = bool(q.get("pinned"))
            rooms[q["id"]] = q
        # annexes (detached kitchen, outhouse): beyond the east end, a gap of 2 m, joined by a covered passage
        ann = [q for q in f["rooms"] if q.get("annex")]
        main = [q for q in f["rooms"] if not q.get("annex")]
        if ann and main:
            x1 = max(q["x"] + q["w"] for q in main)
            dep = lay.get("dep", 3.0)
            xx = x1 + 2.0
            for q in ann:
                wq = max(q["area"] / dep, cfg["min_room_w"])
                q.update(x=xx, y=-dep / 2, w=wq, h=dep, area=wq * dep)
                xx += wq + 1.0
        elif ann:
            for q in ann:
                q["annex"] = False
        fd["rooms"] = [q["id"] for q in f["rooms"]]
        fd["style"] = lay["style"]
        if lay["style"] != "spine":
            fd["access"] = None
    # chain / ring floors: access = entry (ground) or first room
    for f in floors:
        fd = next(x for x in dw.floors if x["id"] == f["id"])
        lay = layouts[f["id"]]
        if lay["style"] == "chain":
            fd["access"] = next((q["id"] for q in f["rooms"] if q.get("entry")), lay["order"][0])
        elif lay["style"] == "ring":
            ents = [q for q in f["rooms"] if q.get("entry")]
            fd["access"] = ents[0]["id"] if ents else (lay["center"] or next(iter(lay["sides"]["S"] or lay["sides"]["E"] or lay["sides"]["N"] or lay["sides"]["W"])))
    # ---- doors inside floors
    n_link = [0]

    def add(kind, a, b, fid, x, y, minutes=None, pinned=False, sealed=None, extra=None):
        lk = LINK()[kind]
        ra, rb = rooms.get(a), rooms.get(b)
        if minutes is None:
            if ra and rb:
                ca, cb = _ctr(ra), _ctr(rb)
                d = min(15.0, math.hypot(ca[0] - x, ca[1] - y)) + min(15.0, math.hypot(x - cb[0], y - cb[1]))   # from a room's far side you walk to the door, never more than 15 m of it
            else:
                d = 0.0
            minutes = d / MPM + lk["default_minutes"]
        n_link[0] += 1
        l = {"id": f"L{n_link[0]}", "kind": kind, "a": a, "b": b, "minutes": float(minutes), "walkable": lk["walkable"],
             "sealed": lk["sealed"] if sealed is None else sealed, "floor": fid, "x": round(x, 2), "y": round(y, 2), "pinned": pinned, "temporary": False}
        if extra:
            l.update(extra)
        dw.links.append(l)
        return l

    sealed_floor = bool(T.get("compartments"))
    for f in floors:
        lay = layouts[f["id"]]
        fr = {q["id"]: q for q in f["rooms"]}
        main = [q for q in f["rooms"] if not q.get("annex")]
        made = set()
        doors = []

        def door(a, b, kind="door"):
            key = tuple(sorted((a, b)))
            if key in made:
                return
            w, x, y = _wall(fr[a], fr[b])
            if w < cfg["door_min_wall_m"]:
                return
            made.add(key)
            doors.append((kind, a, b, x, y))

        if lay["style"] == "spine":
            cid = lay["cell_ids"]
            for i, (c, cr) in enumerate(zip(lay["cells"], cid)):
                for rid in c["N"] + c["S"]:
                    door(rid, cr)
            for ca, cb in zip(cid[:-1], cid[1:]):
                door(ca, cb, "archway")
            if lay.get("shaft"):               # the shaft cell sits right after the access cell: chain around it by bridging access -> next cell through the corridor wall gap
                sh = fr[lay["shaft"]]
                acc = fr[lay["acc_id"]]
                i = cid.index(lay["acc_id"])
                if i + 1 < len(cid):
                    nxt = fr[cid[i + 1]]
                    # the shaft separates them: the walkway runs along the shaft's north side (a corridor jog): model as a direct archway
                    made.add(tuple(sorted((lay["acc_id"], cid[i + 1]))))
                    doors.append(("archway", lay["acc_id"], cid[i + 1], sh["x"] + sh["w"] / 2, sh["y"], True))
        elif lay["style"] == "chain":
            od = lay["order"]
            for a, b in zip(od[:-1], od[1:]):
                door(a, b, "archway" if T["circulation"] == "single_space" else "door")
        else:
            cen = lay["center"]
            sides = lay["sides"]
            allr = [q for s_ in sides.values() for q in s_]
            for rid in allr:
                if cen and cen in fr:
                    door(rid, cen)
            for s_ in sides.values():
                for a, b in zip(s_[:-1], s_[1:]):
                    door(a, b)
            for ca, cb in [(sides[a_][-1], sides[b_][0]) for a_, b_ in (("S", "E"), ("E", "N"), ("N", "W")) if sides[a_] and sides[b_]]:
                door(ca, cb)
        # rules that want a direct door (must_touch pairs that share a wall)
        byk = {}
        for q in main:
            if not q.get("structural"):
                byk.setdefault(q["kind"], []).append(q)
        for ru in rules:
            if ru["kind"] == "must_touch":
                for a in byk.get(ru["a"], []):
                    for b in byk.get(ru.get("b"), []):
                        door(a["id"], b["id"])
        # compartments: a sealed bulkhead between halves of a big deck; every module a compartment on a zero-g chain
        comp_of = {}
        if sealed_floor:
            cells = lay.get("cell_ids") or []
            if dw.view == "linked_graph" and lay["style"] == "spine":
                for i, c in enumerate(lay["cells"]):
                    for rid in [cells[i]] + c["N"] + c["S"]:
                        comp_of[rid] = f"{f['id']}_c{i}"
            elif lay["style"] == "spine" and len([q for q in main if not q.get("structural")]) >= 6 and len(cells) >= 3:
                ai = lay["acc_idx"]
                for i, c in enumerate(lay["cells"]):
                    tag = "a" if i < ai else "m" if i == ai else "b"
                    for rid in [cells[i]] + c["N"] + c["S"]:
                        comp_of[rid] = f"{f['id']}_{tag}"
            else:
                for q in main:
                    comp_of[q["id"]] = f"{f['id']}_c0"
        for kind, a, b, x, y, *jg in doors:
            seal = False
            k2 = kind
            if sealed_floor and comp_of.get(a) != comp_of.get(b):
                k2, seal = "hatch", True
            elif sealed_floor and (fr[a]["kind"] in ("airlock",) or fr[b]["kind"] in ("airlock",)):
                seal = True
            add(k2, a, b, f["id"], x, y, sealed=seal, extra={"jog": True} if jg else None)
        for rid, cp in comp_of.items():
            rooms[rid]["comp"] = cp
        for q in f["rooms"]:
            if q.get("annex"):
                tgt = max((o for o in main if not o.get("structural")), key=lambda o: o["x"] + o["w"])
                x1 = max(o["x"] + o["w"] for o in main)
                cell = lay.get("cell_ids", [None])[-1] if lay["style"] == "spine" else None
                a_id = cell or tgt["id"]
                add("gangway", a_id, q["id"], f["id"], x1 + 1.0, _ctr(q)[1])
    # ---- outside doors (airlocks / docking ports): a sealed link to 'outside' (the way a ship meets another frame) ------------------------
    for q in dw.rooms.values():
        if q["kind"] in ("airlock", "docking_port") and not q.get("structural"):
            add("airlock", q["id"], "outside", q["floor"], q["x"] + q["w"] / 2, q["y"], minutes=LINK()["airlock"]["default_minutes"], extra={"outside": True})
    # ---- align floors on the access column and add the links between floors ----------------------------------------------------------------
    for f in floors:
        fd = next(x for x in dw.floors if x["id"] == f["id"])
        if fd["access"] is None:
            continue
        acc = rooms[fd["access"]]
        sx = _ctr(acc)[0]
        sy = 0.0
        if acc["kind"] != "corridor" or True:
            for q in f["rooms"]:
                q["x"] -= sx
        for l in dw.links:
            if l["floor"] == f["id"]:
                l["x"] = round(l["x"] - sx, 2)
        lay = layouts[f["id"]]
        if lay["style"] != "spine":
            continue
    for cl in cross:
        fa, fb = cl["from"], cl["to"]
        if fa == fb:
            continue                       # module_station's hatch f0->f0 = the doors between cells (already sealed hatches)
        a = next(x for x in dw.floors if x["id"] == fa)["access"]
        b = next(x for x in dw.floors if x["id"] == fb)["access"]
        if a is None or b is None:
            a = a or next(q for q in dw.rooms if dw.rooms[q]["floor"] == fa)
            b = b or next(q for q in dw.rooms if dw.rooms[q]["floor"] == fb)
        ra, rb = rooms[a], rooms[b]
        lk = LINK()[cl["kind"]]
        pin_min = cl.get("minutes")
        pinned = pin_min is not None
        dz = abs(level[fa] - level[fb])
        base = lk["default_minutes"] * dz if cl["kind"] in ("stairs", "ladder") else lk["default_minutes"] + 0.5 * dz
        # a pinned minute is the author's; geometry (access to access across floors) is recorded for the report
        geo_min = base + (math.hypot(*[_ctr(ra)[i] - _ctr(rb)[i] for i in (0, 1)]) / MPM)
        l = add(cl["kind"], a, b, f"{fa}>{fb}", _ctr(ra)[0], _ctr(ra)[1], minutes=float(pin_min) if pinned else geo_min, pinned=pinned,
                sealed=bool(T.get("compartments")) or lk["sealed"], extra={"geo_minutes": round(geo_min, 3), "cross": True})
        if pinned:
            notes.append(("civ_dwell_walk_pinned", f"{fa}->{fb} {pin_min} min (plan says {geo_min:.2f})"))
    # ---- compartments (summary) -------------------------------------------------------------------------------------------------------------
    comps = {}
    for rid, q in rooms.items():
        if q.get("comp"):
            comps.setdefault(q["comp"], []).append(rid)
    dw.compartments = [{"id": c, "rooms": sorted(v)} for c, v in sorted(comps.items())]
    dw.entry = next((q["id"] for q in rooms.values() if q.get("entry")), None)
    if dw.entry is None:
        top = min(dw.floors, key=lambda f: abs(f["level"]))
        dw.entry = top["access"] or next(q for q in rooms if rooms[q]["floor"] == top["id"])
    # vertical stack: each floor's y offset is its level (renderers stack by level)


# ------------------------------------------------------------------------------------------------ docking / sealing
def dock(a: "Dwelling", port_a: str, b: "Dwelling", port_b: str, kind: str = "docking_collar") -> dict:
    """Two frames meet: a TEMPORARY link between a port room of each (dwellings/common.json docking_model). Returns {"link", "route"}.
    The link is data only; undock = drop it (nothing in either frame changes). `route` is the atlas edge between the two port places."""
    lk = LINK()[kind]
    ra, rb = a.rooms[port_a], b.rooms[port_b]
    if ra["kind"] not in templates()[a.tid].get("docking", ()) and ra["kind"] not in ("airlock", "docking_port"):
        raise ValueError(f"{port_a} is not a docking room")
    minutes = lk["default_minutes"]
    link = {"id": f"dock__{a.id}__{b.id}", "kind": kind, "a": f"{a.id}:{port_a}", "b": f"{b.id}:{port_b}", "minutes": minutes, "walkable": True, "sealed": lk["sealed"],
            "temporary": True, "reason": "dwell_docking_temp_link"}
    route = {"id": link["id"], "a": ra.get("_pid") or port_a, "b": rb.get("_pid") or port_b, "minutes": max(1, math.ceil(minutes)), "way": "inside", "kind": kind, "temp": True, "sealed": lk["sealed"]}
    return {"link": link, "route": route}


def joined_reachable(a: "Dwelling", b: "Dwelling", dockings: list, start: str, blocked=()) -> set:
    """rooms of both frames a person can reach from `start` (a room of a) while the given dockings are in place ([] = undocked)"""
    ga, gb = a.link_graph(blocked), b.link_graph(blocked)
    g = {f"{a.id}:{k}": [f"{a.id}:{o}" for o, _ in v] for k, v in ga.items()}
    g.update({f"{b.id}:{k}": [f"{b.id}:{o}" for o, _ in v] for k, v in gb.items()})
    for d in dockings:
        l = d["link"]
        if l["id"] in blocked:
            continue
        g[l["a"]].append(l["b"])
        g[l["b"]].append(l["a"])
    s0 = f"{a.id}:{start}"
    seen, st = {s0}, [s0]
    while st:
        q = st.pop()
        for o in g[q]:
            if o not in seen:
                seen.add(o)
                st.append(o)
    return seen


def isolate(dw: "Dwelling", comp_id: str) -> list:
    """the sealed links to close to cut one compartment off (a leak is held to its own compartment)"""
    rooms = {r for c in dw.compartments if c["id"] == comp_id for r in c["rooms"]}
    out = []
    for l in dw.links:
        if l["sealed"] and l["walkable"] and ((l["a"] in rooms) != (l["b"] in rooms)):
            out.append(l["id"])
    return out


# COSMOSVAR A1 · every Dwelling method runs with the pack its dwelling was built under
def _dw_with_pack(fn):
    def w(self, *a, **k):
        with ADJ.using(getattr(self, "pack", None) or ADJ.active_pack()):
            return fn(self, *a, **k)
    w.__name__ = getattr(fn, "__name__", "dwelling")
    w.__doc__ = getattr(fn, "__doc__", None)
    return w


for _n in list(vars(Dwelling)):
    if not _n.startswith("__") and callable(getattr(Dwelling, _n)):
        setattr(Dwelling, _n, _dw_with_pack(getattr(Dwelling, _n)))
