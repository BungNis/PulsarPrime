"""STARTPIN (12-22) · the address of a HAND-MADE place in the generated universe. One source: World/cosmos/pins.json

    {"pins": {place_id: {"at": "is"|"ground"|"orbit"|"space", "sys": i, "body": "p3", "cell": [c, r], "t": "town", "secret": bool, "diff": [...]}}}

  is      the place IS that system (no body) / that planet or moon (body)      ground  it stands on the body (cell = the hex; an armband world only)
  orbit   a station / ship around the body                                     space   a station / ship in the open system, at its outer edge
A row without `at` is an older pin (system / anchor pins): untouched, read exactly as before.

attach(save) puts the address on the IN-MEMORY card (`cosmos`, and the generated body as parent when the place has none), so every reader - map
layers, travel minutes, Narrator lines - sees one truth. The author's own file is never changed: atlas.save_place strips it again (strip()).
A ship that has moved (its card got a parent) is no longer held by its pin."""
import numpy as np

from . import world as W

AT = ("is", "ground", "orbit", "space")
MARK = "_pin"                                     # on the in-memory card: what attach() added -> what strip() removes


def rows(db) -> dict:
    """{place_id: row} of the deep pins only"""
    return {k: v for k, v in W.pins(db).items() if isinstance(v, dict) and v.get("at") in AT and v.get("sys") is not None}


def alias(db) -> dict:
    """{"cs7" | "cs7_p3": place_id} - the generated system / body that a hand-made place IS"""
    return {W.pid_of_ref(r): k for k, r in rows(db).items() if r["at"] == "is"}


# ── the in-memory card ──────────────────────────────────────────────────────────────────────────
def _cosmos(c, r) -> dict | None:
    from . import materialize as M
    i = int(r["sys"])
    if not 0 <= i < c.g.n:
        return None
    if r["at"] == "is":
        card = M.body_card(c, i, r["body"]) if r.get("body") else M.system_card(c, i)
        return dict(card["cosmos"]) if card else None
    if r["at"] == "space":
        return {"layer": "station", "sys": i, "au": float(c.system(i)["edge_au"])}
    b = M.body_card(c, i, r.get("body"))
    if b is None:
        return None
    if r["at"] == "orbit":
        return {"layer": "station", "sys": i, "body": r["body"], "au": b["cosmos"]["au"]}
    out = {"layer": "site", "sys": i, "body": r["body"], "pid": W.body_pid(i, r["body"]), "gravity_g": b["cosmos"]["gravity_g"], "t": r.get("t") or "town"}
    if r.get("cell"):
        out["cell"] = [int(r["cell"][0]), int(r["cell"][1])]
    return out


def _attach_one(save, c, pid, r, al):
    p = save.places.get(pid)
    if not isinstance(p, dict) or MARK in p:
        return
    ship = bool(p.get("mobile"))
    if ship and (p.get("parent") or (p.get("cosmos") or {}).get("sys") is not None):
        return                                    # it has moved since: where it is now is on its own card
    cs = _cosmos(c, r)
    if cs is None:
        return
    if ship:
        cs.pop("layer", None)                     # a ship stays a ship (journey reads `mobile`)
    mark = {"cosmos": p.get("cosmos"), "had": "cosmos" in p, "parent": None}
    i = int(r["sys"])
    if not p.get("parent"):
        up = None
        if r["at"] == "ground":
            up = W.body_pid(i, r["body"])
        elif r["at"] in ("orbit", "space") or r.get("body"):
            up = W.sys_pid(i)
        up = al.get(up, up)
        if up and up in save.places and up != pid:
            p["parent"] = up
            mark["parent"] = up
    p["cosmos"] = {**(p.get("cosmos") or {}), **cs, "hand": True}
    mark["now"] = dict(p["cosmos"])
    p[MARK] = mark


def attach(save, only=None):
    """called when a Save is built (and after one card is written). Never raises: a broken pin must not cost the save."""
    try:
        if not W.enabled(save.db):
            return
        rs = rows(save.db)
        if not rs:
            return
        c, al = W.ctx(save.db), alias(save.db)
        for pid in ([only] if only else rs):
            if pid in rs:
                _attach_one(save, c, pid, rs[pid], al)
    except Exception as e:
        try:
            from web.engine.storage import _swallow
            _swallow("cosmos.pinaddr.attach", e)
        except Exception:
            pass


def strip(p: dict) -> dict:
    """the card as the author wrote it (what may go to disk)"""
    if not isinstance(p, dict) or MARK not in p:
        return p
    q = dict(p)
    m = q.pop(MARK)
    if q.get("cosmos") != m.get("now"):            # the game changed it (a ship under way): that is the card's own now
        q["cosmos"] = {k: v for k, v in (q.get("cosmos") or {}).items() if k != "hand"}
    elif m.get("had"):
        q["cosmos"] = m["cosmos"]
    else:
        q.pop("cosmos", None)
    if m.get("parent") and q.get("parent") == m["parent"]:
        q.pop("parent", None)
    return q


# ── what the character may see ──────────────────────────────────────────────────────────────────
def hidden(save, pid) -> bool:
    """a place pinned secret that the PC has not learned of / been to"""
    r = rows(save.db).get(pid)
    if not r or not r.get("secret"):
        return False
    from .. import atlas
    k = atlas.known(save)
    if k is not None and pid in k["places"]:
        return False
    return pid not in W.overrides(save.db)["touched"] and pid not in atlas.chain(save, save.here())


def hand_sites(save, body_pid, view="player") -> list:
    """the hand-made places that stand on this body, shaped like planet.sites rows (an addition: no generated site is replaced)"""
    from . import planet as PL
    out = []
    for pid, r in sorted(rows(save.db).items()):
        if r["at"] != "ground" or not r.get("cell") or W.body_pid(int(r["sys"]), r["body"]) != body_pid or pid not in save.places:
            continue
        if view != "author" and hidden(save, pid):
            continue
        t = r.get("t") if r.get("t") in PL._SITES_BY() else "town"
        T = PL._stype(t)
        out.append({"id": f"h_{pid}", "t": t, "th": save.place_name(pid), "icon": T["icon"], "tiers": ["public"], "restricted": False,
                    "region": PL.region_of(save.db, body_pid, r["cell"]), "cell": [int(r["cell"][0]), int(r["cell"][1])], "hook": T["hook"], "faction": -1, "src": "hand", "place_id": pid})
    return [x for x in out if x["region"] is not None]


# ── making it real ──────────────────────────────────────────────────────────────────────────────
def ensure(save, turn: int = 0, t_min: int = 0) -> list:
    """the generated bodies the pins stand on become places (once), and a secret place the PC is in stops being secret. Called at ▶ and at the
    start of a turn. A secret place's body waits until the PC gets there. -> [body / system place ids made]"""
    try:
        if not W.enabled(save.db):
            return []
        rs = rows(save.db)
        if not rs:
            return []
        from .. import atlas
        from . import materialize as M
        al, made, here = alias(save.db), [], set(atlas.chain(save, save.here()))
        for pid, r in rs.items():
            if pid not in save.places or (pid not in here and hidden(save, pid)):
                continue
            if pid in here and r.get("secret"):
                M._lock(save, pid, "been", turn, "pin")
            i = int(r["sys"])
            ref = {"sys": i, "body": r["body"]} if r["at"] == "ground" else {"sys": i} if (r["at"] != "is" or r.get("body")) else None
            if ref is None:
                continue
            up = W.pid_of_ref(ref)
            if up in al or up in save.places:
                continue
            if M.touch(save, ref, "been" if pid in here else "heard", turn, "pin", t_min):
                made.append(up)
        if made:
            for pid in rs:                                  # the parent exists now: attach again
                if MARK in (save.places.get(pid) or {}):
                    save.places[pid] = strip(save.places[pid])
            attach(save)
        return made
    except Exception as e:
        try:
            from web.engine.storage import _swallow
            _swallow("cosmos.pinaddr.ensure", e)
        except Exception:
            pass
        return []


# ── checking a proposed address (never guesses: an address that is not real is refused with why) ────────────────────────────────
CELESTIAL = ("planet", "moon", "system")


def tops(places: dict) -> list:
    """the places that need an address of their own: the highest hand-made card of every branch"""
    return sorted(q for q, p in places.items() if (p or {}).get("src") != "cosmos" and not (p or {}).get("_example")
                  and ((p or {}).get("parent") not in places))


def unpinned(db, places: dict) -> list:
    return unpinned_in(places, W.pins(db)) if W.enabled(db) else []


def unpinned_in(places: dict, have: dict) -> list:
    kids, out = {}, []
    for q, p in places.items():
        kids.setdefault((p or {}).get("parent"), []).append(q)
    from .journey import _kind_of_card
    todo = tops(places)
    while todo:
        q = todo.pop(0)
        if (have.get(q) or {}).get("sys") is None and not ((places[q] or {}).get("cosmos") or {}).get("sys") is not None:
            out.append(q)
        if _kind_of_card(places[q]) in ("system", "planet", "moon"):     # a hand-made system / planet: what is inside has its own spot too
            todo += [x for x in sorted(kids.get(q, [])) if (places[x] or {}).get("src") != "cosmos"]
    return out


def check(db, pid, r: dict, places: dict, others: dict = None) -> str:
    """'' = a real, free address · else what is wrong (one line, for the Wingman). `others` = the pins it will live beside."""
    from . import materialize as M, planet as PL
    if not W.enabled(db):
        return "this campaign has no generated universe (World/cosmos/rules.json)"
    if pid not in places:
        return f"{pid}: no such place"
    at = r.get("at")
    if at not in AT:
        return f"{pid}: at must be one of {' · '.join(AT)}"
    c = W.ctx(db)
    i = r.get("sys")
    if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < c.g.n:
        return f"{pid}: sys {i!r} is not a system of this galaxy (0–{c.g.n - 1}) — Read(galaxy:) to find one"
    bid = r.get("body")
    if at in ("ground", "orbit") and not bid:
        return f"{pid}: at={at} needs body (Read galaxy:sys={i})"
    if at == "space" and bid:
        return f"{pid}: at=space is the open system — no body"
    if bid and (M._find_body(c.system(i), bid)[0] is None):
        return f"{pid}: system {i} has no body {bid!r} — Read(galaxy:sys={i})"
    others = {k: v for k, v in (W.pins(db) if others is None else others).items() if k != pid and isinstance(v, dict)}
    if at == "is" and any(v.get("at", "is") == "is" and v.get("sys") == i and (v.get("body") or None) == (bid or None) for v in others.values()):
        return f"{pid}: another hand-made place already is {W.pid_of_ref({'sys': i, 'body': bid})}"
    up = (places.get(pid) or {}).get("parent")
    if up in places and at != "is":
        u = others.get(up)
        from .journey import _kind_of_card
        if _kind_of_card(places[up]) not in ("system", "planet", "moon"):
            return f"{pid}: it is inside {up} — give {up} the address, what is inside follows"
        if u and u.get("sys") != i:
            return f"{pid}: its parent {up} is in system {u.get('sys')}, not {i}"
        if u and u.get("body") and bid and u["body"] != bid:
            return f"{pid}: its parent {up} is the body {u['body']}, not {bid}"
    if at != "ground":
        return f"{pid}: cell is only for at=ground" if r.get("cell") else ""
    if r.get("t") and r["t"] not in PL._SITES_BY():
        return f"{pid}: t {r['t']!r} is not a site type"
    if not PL.enabled(c):
        return f"{pid}: this older galaxy has no ground map — leave cell out" if r.get("cell") else ""
    bpid = W.body_pid(i, bid)
    bu = PL._bundle(db, bpid)
    if bu is None:
        return f"{pid}: {bpid} has no ground to stand on (gas giant / tiny moon) — use at=orbit or another body"
    cell = r.get("cell")
    if not (isinstance(cell, (list, tuple)) and len(cell) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in cell)):
        return f"{pid}: at=ground needs cell [col,row] — Read(galaxy:body={bpid}) lists free ones"
    s = bu["s"]
    if not (0 <= cell[0] < s.cols and 0 <= cell[1] < s.rows):
        return f"{pid}: cell {list(cell)} is off the map ({s.cols}×{s.rows})"
    if any(list(x["cell"]) == list(cell) for x in bu["sites"]):
        return f"{pid}: a generated place already stands on {list(cell)} — take a free cell (Read galaxy:body={bpid})"
    if any(v.get("at") == "ground" and v.get("sys") == i and v.get("body") == bid and list(v.get("cell") or []) == list(cell) for v in others.values()):
        return f"{pid}: another hand-made place already stands on {list(cell)}"
    sea = bool(np.asarray(s.is_sea)[cell[1], cell[0]])
    if sea and not PL._stype(r.get("t") or "town").get("sea"):
        return f"{pid}: {list(cell)} is sea — take a land cell (or t=floating / seafloor)"
    return ""


# ── the Wingman's look at the galaxy: Read(file="galaxy:…") ────────────────────────────────────────────────────────────────
HELP = ("galaxy:<filters joined by ;> · name=<part of a name> · faction=<name part> · sector=<name part> · kind=hub|frontier|empty|habitable|capital · "
        "planet=<form / temp / atmosphere / water / life word, e.g. garden · desert · ocean · frozen · breathable> · moons=<at least n> · page=<n> — systems | galaxy:sys=<i> — its bodies | galaxy:body=<cs7_p3> — regions + free cells "
        "(;land=<biome or region word>)")
PAGE, SCAN, FOUND = 20, 4000, 200


def _seat(c, i):
    from . import civ
    return civ.system_civ(c.cg, i)


def _body_line(c, i, b, al) -> str:
    from . import planet as PL
    f = PL.form_of(b)
    bits = [f"{b['id']}={b.get('name') or b['id']}", f"{f} ({PL.form_th(b, f)})", " ".join(f"{k}:{b[k]}" for k in ("temp_class", "atmosphere", "water", "life") if b.get(k)),
            f"{b.get('gravity_g')} g", f"moons {len(b.get('moons') or [])}"]
    if b.get("habitable"):
        bits.append("habitable")
    if W.body_pid(i, b["id"]) in al:
        bits.append(f"IS {al[W.body_pid(i, b['id'])]}")
    return " · ".join(str(x) for x in bits if x)


def _planet_hits(c, i, word, moons):
    from . import planet as PL
    out = []
    for b in c.system(i)["bodies"]:
        if b.get("type", "planet") != "planet" or len(b.get("moons") or []) < moons:
            continue
        f = PL.form_of(b)
        hay = " ".join([f, str(PL.form_th(b, f))] + [str(b.get(k)) for k in ("kind", "temp_class", "atmosphere", "water", "life")]).lower()
        if not word or word in hay:
            out.append((b["id"], f))
    return out


def galaxy_text(db, q: str) -> str:
    if not W.enabled(db):
        return "error: this campaign has no generated universe — nothing to look up (Make world/cosmos turns it on)"
    from . import planet as PL
    c, g = W.ctx(db), W.ctx(db).g
    a = {}
    for part in [x.strip() for x in str(q or "").split(";") if x.strip()]:
        if "=" not in part:
            return f"error: {part!r} is not key=value · {HELP}"
        k, v = [x.strip() for x in part.split("=", 1)]
        if k not in ("name", "faction", "sector", "kind", "planet", "moons", "page", "sys", "body", "land"):
            return f"error: unknown filter {k!r} · {HELP}"
        a[k] = v
    al = alias(db)
    for k in ("sys", "page", "moons"):
        if k in a and not a[k].isdigit():
            return f"error: {k} is a whole number"
    if "body" in a:
        return _ground_text(db, c, a["body"], a.get("land", "").lower())
    secs = g.meta.get("sector_names") or []
    if "sys" in a:
        i = int(a["sys"])
        if not i < g.n:
            return f"error: no system {i} (0–{g.n - 1})"
        sc = _seat(c, i)
        head = f"system {i} = {c.name_of(i)} · star {g.kind_of(i, 'star')} · {sc.get('owner_name') or 'no owner'} · {sc['tier']}"
        return head + "\n" + "\n".join(_body_line(c, i, b, al) for b in c.system(i)["bodies"] if b.get("type", "planet") == "planet")
    if not a:
        facs = [g.faction_name(f) for f in sorted({int(x) for x in g.owner if int(x) >= 0})[:20]]
        return f"{g.n} systems · factions: {' · '.join(facs)}" + (f" · sectors: {' · '.join(secs)}" if secs else "") + f"\n{HELP}"
    idx = list(range(g.n))
    if a.get("name"):
        w = W.norm(a["name"])
        idx = [i for i in idx if w in W.norm(c.name_of(i))]
    if a.get("faction"):
        idx = [i for i in idx if int(g.owner[i]) >= 0 and a["faction"].lower() in str(g.faction_name(int(g.owner[i]))).lower()]
    if a.get("sector"):
        idx = [i for i in idx if g.explored is not None and 0 <= int(g.sec[i]) < len(secs) and a["sector"].lower() in secs[int(g.sec[i])].lower()]
    kind = a.get("kind")
    if kind and kind not in ("hub", "frontier", "empty", "habitable", "capital"):
        return "error: kind = hub · frontier · empty · habitable · capital"
    from . import galaxy as GX
    if kind == "hub":
        idx = [i for i in idx if hasattr(g, "hub") and g.hub[i] >= 1.0]
    elif kind == "capital":
        idx = [i for i in idx if int(g.flags[i]) & GX.FL_CAPITAL]
    elif kind == "frontier":
        idx = [i for i in idx if (not g.explored[i] if g.explored is not None else int(g.owner[i]) < 0)]
    elif kind == "empty":
        idx = [i for i in idx if _seat(c, i)["tier"] == "none"]
    page, note = max(1, int(a.get("page") or 1)), ""
    deep = kind == "habitable" or "planet" in a or "moons" in a
    found = {}
    if deep:                                               # worlds are built one system at a time: read a fair spread of the candidates, never the whole galaxy
        if len(idx) > SCAN:
            step = len(idx) / SCAN
            idx = [idx[int(k * step)] for k in range(SCAN)]
            note = f" · looked at {SCAN} systems spread over the matches: narrow with faction / sector / name for the rest"
        for i in idx:
            h = _planet_hits(c, i, a.get("planet", "").lower(), int(a.get("moons") or 0))
            if kind == "habitable":
                ok_ = {b["id"] for b in c.system(i)["bodies"] if b.get("habitable")}
                h = [x for x in h if x[0] in ok_]
            if h:
                found[i] = h
                if len(found) >= FOUND:
                    note = f" · stopped at the first {FOUND}: narrow for the rest"
                    break
        idx = list(found)
    if not idx:
        return "nothing matches" + note + " — try a wider filter"
    out = []
    for i in idx[(page - 1) * PAGE:page * PAGE]:
        sc = _seat(c, i)
        bits = [f"{i}={c.name_of(i)}", str(g.kind_of(i, "star")), sc.get("owner_name") or "no owner", sc["tier"]]
        if g.explored is not None and 0 <= int(g.sec[i]) < len(secs):
            bits.append(secs[int(g.sec[i])])
        if i in found:
            bits.append("worlds " + ", ".join(f"{b}:{f}" for b, f in found[i][:6]))
        if W.sys_pid(i) in al:
            bits.append(f"IS {al[W.sys_pid(i)]}")
        out.append(" · ".join(bits))
    return f"{len(idx)} systems{note} · page {page}/{(len(idx) - 1) // PAGE + 1}\n" + "\n".join(out)


def free_cells(db, bpid, region_id, n=3) -> list:
    """land hexes of a region nobody stands on, the ones nearest its centre first"""
    from . import planet as PL
    bu = PL._bundle(db, bpid)
    s = bu["s"]
    reg = np.asarray(PL._members(s, bu["b"], bu["c"].seed, bpid))
    idx = np.nonzero((reg == region_id) & ~np.asarray(s.is_sea).ravel())[0]
    taken = {(int(x["cell"][0]), int(x["cell"][1])) for x in bu["sites"]}
    taken |= {tuple(r["cell"]) for r in rows(db).values() if r.get("cell") and W.body_pid(int(r["sys"]), r["body"]) == bpid}
    g = next((x for x in bu["summ"]["regions"] if x["id"] == region_id), None)
    if g is None or not len(idx):
        return []
    P = PL._dirs(s)[0].reshape(-1, 3)
    order = idx[np.argsort(-(P[idx] @ P[int(g["center"][1]) * s.cols + int(g["center"][0])]), kind="stable")]
    out = []
    for j in order.tolist():
        cr = (int(j % s.cols), int(j // s.cols))
        if cr not in taken:
            out.append(list(cr))
        if len(out) >= n:
            break
    return out


def _ground_text(db, c, bpid, land) -> str:
    from . import planet as PL
    if not PL.enabled(c):
        return "error: this older galaxy has no ground map — an address goes down to the body only"
    ref = PL.parse_pid(bpid)
    if ref is None:
        return f"error: {bpid!r} is not a body id (like cs7_p3)"
    bu = PL._bundle(db, bpid)
    if bu is None:
        return f"{bpid}: no ground to stand on (gas giant / tiny moon / no such body) — at=orbit works around a planet"
    th = PL._T()["biome_th"]
    head = f"{bpid} = {bu['b'].get('name') or bpid} · {bu['summ']['form']} ({bu['summ']['form_th']}) · " + " ".join(f"{k}:{v}" for k, v in bu["summ"]["climate"])
    out, near = [], {}
    for x in bu["sites"]:
        near.setdefault(x["region"], []).append(x["th"])
    for r in bu["summ"]["regions"]:
        hay = f"{r['name']} {r['main']} {th.get(r['main'], '')} {' '.join(str(m) for m in r.get('mix') or [])}".lower()
        if land and land not in hay:
            continue
        cells = free_cells(db, bpid, r["id"])
        if cells:
            out.append(f"{r['name']} · {r['main']} ({th.get(r['main'], r['main'])}) · free cells {cells}" + (f" · near {', '.join(near[r['id']][:3])}" if r["id"] in near else ""))
    return head + "\n" + ("\n".join(out[:30]) if out else "no land matches — drop land=")


# ── an address in a proposal (skills world/opening and world/cosmos) ────────────────────────────────────────────────────────
KEYS = ("at", "sys", "body", "cell", "t", "secret", "diff")


def norm_row(v: dict) -> dict:
    """the pin row as it is stored: known keys only"""
    r = {k: v[k] for k in KEYS if v.get(k) not in (None, "", [])}
    if str(r.get("body") or "").startswith(f"cs{r.get('sys')}_"):      # the place id of the body (cs7_p3) names the same body
        r["body"] = str(r["body"]).split("_", 1)[1]
    r["secret"] = bool(v.get("secret"))
    if r.get("cell") and r.get("at") != "ground":
        r.pop("cell")
    if r.get("at") == "ground":
        r.setdefault("t", "town")
    return r


def target(places: dict, pid) -> str:
    """the place that carries the address of `pid`: the highest hand-made one that is not itself a system / planet / moon"""
    from .journey import _kind_of_card
    seen, q = set(), pid
    while q in places and q not in seen:
        seen.add(q)
        up = (places[q] or {}).get("parent")
        if up not in places or _kind_of_card(places[up]) in ("system", "planet", "moon"):
            return q
        q = up
    return pid


def plan(db, pid, v: dict, places: dict, have: dict):
    """-> ({place_id: row}, error). The row for `pid`'s address carrier + the hand-made planet / system above it, which IS the body the address names."""
    from .journey import _kind_of_card
    t = target(places, pid)
    out, row = {}, norm_row(v)
    if (places.get(t) or {}).get("name"):
        row["name"] = places[t]["name"]
    out[t] = row
    up = (places.get(t) or {}).get("parent")
    while up in places and up not in out:
        kind = _kind_of_card(places[up])
        if not (have.get(up) or {}).get("sys") is not None:
            if kind in ("planet", "moon") and row.get("body"):
                out[up] = {"at": "is", "sys": row.get("sys"), "body": row["body"], "secret": False, "name": places[up].get("name") or up}
            elif kind == "system":
                out[up] = {"at": "is", "sys": row.get("sys"), "secret": False, "name": places[up].get("name") or up}
        up = (places[up] or {}).get("parent")
    merged = {**have, **out}
    for q in reversed(list(out)):                            # the planet before the town on it
        e = check(db, q, out[q], places, merged)
        if e:
            return {}, e
    return out, ""


def missing_note(db, view_db) -> str:
    """for the Wingman, after it made places: which ones still have no address"""
    if not W.enabled(db):
        return ""
    from .. import atlas
    places, have = atlas.load_places(view_db), W.pins(view_db)
    q = [x for x in unpinned_in(places, have)]
    if not q:
        return ""
    return (f"[NO ADDRESS] {len(q)} hand-made places have no spot in the generated galaxy: {', '.join(q[:12])}{' …' if len(q) > 12 else ''} — find a real one "
            "(Read galaxy:) and propose Make(kind=\"world/cosmos\", data={pins:{…}}); ask the author when the lore does not say where")
