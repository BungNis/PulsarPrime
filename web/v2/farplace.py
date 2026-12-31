"""FARPLACE 12-29 — a real place the story names and the map does not have (docs/plans/แผนแผนที่ผสมความรู้โมเดล (FARPLACE 12-29).md).

    World/farplace.json   {"want": {name: turn}, "no": {name: why}, "tries": {name: n}, "alias": {name: place id}}
    Prompts/v2/Chronicle/far.txt

The model knows the world, the map remembers it. The Auditor names the place (the `far` list its answer begins with → `place` op `far`), the turn
queues it, and after the turn ONE background call says where it lies, who holds it that year and how one travels there. From then
on it is an ordinary place with ordinary routes: the way and its hours are the map's, never asked again, and nothing already on the
map is changed. The code owns the ids, the links (only to places that exist), the speed of the age and the count.
Every world: on the real Earth exact to the date, in an invented one by its own lore; a cosmos or a fanfic has its own makers of places. All of it lies in World/, so an
undo takes the places back with the turn.
"""
import re
from pathlib import Path

from . import atlas
from .scene import read, write, PC

FP = ("World", "farplace.json")
PROMPT = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Chronicle" / "far.txt"
ASK_MAX, WANT_MAX, TRIES, MAP_MAX, LINKS = 3, 6, 2, 60, 3
NAME, ABOUT = 40, 300
CLIMATES = ("temperate4", "tropical3", "dry2", "none")
SPEED = ((1830, 25), (1935, 110), (9999, 950))           # km/h nobody outran on a public way, by year


def load(db) -> dict:
    d = read(Path(db).joinpath(*FP), {}) or {}
    return {k: dict(d.get(k) or {}) for k in ("want", "no", "tries", "alias")}


def _save(db, d):
    write(Path(db).joinpath(*FP), d)


def _key(name) -> str:
    return re.sub(r"\s+", " ", str(name or "")).strip().casefold()


def _today(save, now_min: int) -> str:
    from .chronicle import date_of
    return date_of(save.db, int(now_min) // 1440 + 1)


def enabled(save, now_min: int = 0) -> bool:
    from .canon import setup as SET
    from .cosmos import world as W
    return not (W.enabled(save.db) or (SET.cast(save.db) or {}).get("phase"))


def on_map(save, name: str):
    k = _key(name)
    al = load(save.db)["alias"].get(k)
    if al in save.places:
        return al
    return next((pid for pid, p in save.places.items() if _key((p or {}).get("name")) == k), None)


def want(save, name: str, turn: int, now_min: int) -> dict:
    """④ · the Auditor named it: a place already on the map becomes known, another waits for the call after the turn."""
    pid = on_map(save, name)
    if pid:
        for q in reversed(atlas.chain(save, pid)):
            atlas.learn(save, place=q, how="heard", t_min=now_min)
        return {"op": "far", "id": pid, "had": True}
    d, k = load(save.db), str(name).strip()
    if _key(k) in {_key(x) for x in list(d["want"]) + list(d["no"])} or len(d["want"]) >= WANT_MAX:
        return {"op": "far", "id": None, "queued": False}
    d["want"][k] = int(turn)
    _save(save.db, d)
    return {"op": "far", "id": None, "queued": True}


def due(save, now_min: int) -> list:
    return list(load(save.db)["want"])[:ASK_MAX] if enabled(save, now_min) else []


def _anchors(save) -> list:
    """What a journey may start from: countries, towns and what stands beside them — never the rooms inside a town."""
    from . import shadow as SH
    lay, out = SH.layers(save), []
    far = lambda q: (save.places[q] or {}).get("links") == "routes" or lay.get((save.places[q] or {}).get("layer_name")) == "region"
    for pid in save.places:
        if all(far(q) for q in atlas.chain(save, pid)[1:]):
            out.append(pid)
    return out[:MAP_MAX]


def _said(names, turns) -> str:
    """The sentences of the last pages that name it: in an invented world they are all there is to go by."""
    out = []
    for t in turns or []:
        for x in re.split(r"[\n]+", " \n".join(str(t.get(k) or "") for k in ("player", "narrator")) if isinstance(t, dict) else str(t)):
            if any(n in x for n in names):
                out.append(x.strip()[:300])
    return " / ".join(dict.fromkeys(out[-6:]))


def messages(save, names: list, now_min: int, turns=()) -> list:
    from . import chronicle as CH, lore as LORE
    real = CH.load(save.db)["real"]
    m = save.meta or {}
    row = lambda q: f"{q} = {save.place_name(q)} · {(save.places[q] or {}).get('layer_name') or '?'}" + \
        (f" · in {(save.places[q] or {})['parent']}" if (save.places[q] or {}).get("parent") else "")
    layers = sorted({str((save.places[q] or {}).get("layer_name") or "") for q in save.places} - {""})
    user = "\n".join([
        f"[LANG] {m.get('narration_lang') or 'Thai'}", f"[DATE] {_today(save, now_min) or 'unknown'}",
        f"[WORLD IS] {'the real Earth' if real else 'invented' if real is False else 'unknown'}",
        "[WORLD] " + " · ".join(str(m.get(k)) for k in ("genre", "era") if m.get(k)),
        "[LORE] " + ((LORE.core_block(save.db) or "-")[:2500]),
        "[CHANGED] " + (" · ".join(CH.load(save.db)["changed"]) or "-"),
        "[MAP]\n" + "\n".join(row(q) for q in _anchors(save)),
        "[LAYERS] " + (" · ".join(layers) or "-"),
        "[SAID] " + (_said(names, turns) or "-"),
        "[WANTED] " + " · ".join(names), "Write the JSON only."])
    return [{"role": "system", "content": PROMPT.read_text(encoding="utf-8").strip()}, {"role": "user", "content": user}]


def _txt(v, n) -> str:
    from .dedupe import FOREIGN
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    return "" if FOREIGN.search(s) else s[:n].strip()


def _links(save, raw, year, wanted=()) -> list:
    """The ways the answer gives that the age allows · a pair that would cut an old journey short loses its longer half."""
    cap, far = (next(v for y, v in SPEED if year < y), 40000) if year else (float("inf"), 1e9)     # year None = an invented world: gates and dragons keep their own pace
    out, ok = [], set(_anchors(save)) | set(wanted)
    for r in raw if isinstance(raw, list) else []:
        try:
            to, km, h = str(r["to"]).strip(), float(r["km"]), float(r["hours"])
        except (TypeError, KeyError, ValueError):
            continue
        if to in ok and to not in [x["to"] for x in out] and 0 < km <= far and 0 < h <= 24 * 200 and km / h <= cap:
            out.append({"to": to, "km": round(km, 1), "minutes": max(1, round(h * 60)), "by": _txt(r.get("by"), 60)})
    out.sort(key=lambda x: x["minutes"])
    keep = []
    for x in out[:LINKS]:
        for y in keep if x["to"] in save.places else ():
            if y["to"] not in save.places:
                continue
            old = atlas.find(save, y["to"], x["to"])
            if old["ok"] and x["minutes"] + y["minutes"] < old["min"] * 0.5:
                break
        else:
            keep.append(x)
    return keep


def check(raw, save, names: list, now_min: int) -> dict:
    """{wanted name: {"same"} | {"no"} | {"card", "country", "arrive", "links"}} — a name the answer left out is absent (asked again)."""
    from . import chronicle as CH
    day = _today(save, now_min)
    out, year = {}, int(day[:4]) if day and CH.load(save.db)["real"] is not False else None     # the age caps the speed, not in an invented world
    by_key = {_key(n): n for n in names}
    for r in (raw or {}).get("places") or [] if isinstance(raw, dict) else []:
        n = by_key.get(_key(r.get("wanted"))) if isinstance(r, dict) else None
        if not n or n in out:
            continue
        if isinstance(r.get("same_as"), str) and r["same_as"] in save.places:
            out[n] = {"same": r["same_as"]}
            continue
        if r.get("real") is False:
            out[n] = {"no": "not_real"}
            continue
        if r.get("real") is not True:                    # a crooked row is asked again, never a ban
            continue
        name, kind = _txt(r.get("name"), NAME) or n, r.get("kind") if r.get("kind") in ("city", "country", "site") else "city"
        links = _links(save, r.get("links"), year, [w for w in names if w != n])
        arrive = _txt(r.get("arrive"), NAME)
        if on_map(save, name):
            out[n] = {"same": on_map(save, name)}
            continue
        if not any(x["to"] in save.places for x in links) or (kind == "country" and not arrive):
            continue
        clim = r.get("climate") if r.get("climate") in CLIMATES else None
        out[n] = {"name": name, "kind": kind, "layer": _txt(r.get("layer"), 30), "about": _txt(r.get("about"), ABOUT),
                  "area": _txt(r.get("mood"), ABOUT), "outdoor": r.get("outdoor") is not False, "climate": clim,
                  "country": _txt(r.get("country"), NAME) if kind != "country" else "",
                  "country_about": _txt(r.get("country_about"), ABOUT), "arrive": arrive, "links": links}
    return out


def _layer(save, kind: str) -> str:
    """The word this map already uses for a country / a town (the kind its layers were classified as)."""
    from . import shadow as SH
    lay = SH.layers(save)
    used = {(p or {}).get("layer_name") for p in save.places.values()}
    want_ = {"country": "region", "city": "settlement"}.get(kind)
    return next((w for w, k in lay.items() if k == want_ and w in used), {"country": "ประเทศ", "city": "เมือง"}.get(kind, "สถานที่"))


def _make(save, turn, now_min, name, *, kind, layer="", about="", area="", parent=None, climate=None, outdoor=True) -> str:
    pid = atlas.new_id(save, turn)
    p = {"id": pid, "name": name, "layer_name": layer if kind == "site" and layer else _layer(save, kind), "src": "far", "born_turn": int(turn),
         "env": {"outdoor": bool(outdoor)}, "can": ["walk", "talk", *(["ride", "buy", "eat", "sleep"] if kind == "city" else [])]}   # a town has inns: whoever comes finds food and a bed
    p.update({k: v for k, v in (("about", about), ("area", area), ("parent", parent)) if v})
    if climate:
        p["env"]["sky"] = {"kind": "climate", "climate": climate}
    if kind == "country":
        p["links"] = "routes"
    atlas.save_place(save, p)
    atlas.learn(save, place=pid, how="heard", t_min=now_min)
    return pid


def apply(save, got: dict, names: list, turn: int, now_min: int) -> list:
    """Under the epoch guard. → [{"name", "id"}] put on the map. Existing cards and routes are only added to."""
    made, d = [], load(save.db)
    for pid, p in atlas.load_places(save.db).items():    # the turn after this one may have added places while the call was out
        save.places.setdefault(pid, p)
    fp = Path(save.db) / "World" / "routes.json"
    book = read(fp, {}) or {}
    rows = list(book.get("routes") or [])
    n0, ends, among = len(rows), {}, []
    alias = lambda n, pid: d["alias"].__setitem__(_key(n), pid) if _key(n) != _key((save.places.get(pid) or {}).get("name")) else None
    names = [n for n in names if n in d["want"]]         # another call was quicker, or the turn that asked was undone
    for n in sorted(names, key=lambda n: (got.get(n) or {}).get("kind") != "country"):     # a country first, with the city one arrives in
        g = got.get(n)
        if g is None:                                    # nothing usable: once more on a later turn, then never
            d["tries"][n] = int(d["tries"].get(n) or 0) + 1
            if d["tries"][n] >= TRIES:
                d["want"].pop(n, None)
                d["no"][n] = "no_answer"
            continue
        d["want"].pop(n, None)
        d["tries"].pop(n, None)
        if "no" in g:
            d["no"][n] = g["no"]
            continue
        had = g.get("same") or on_map(save, g["name"])
        fresh = had in [m["id"] for m in made if save.places[m["id"]].get("links") != "routes"] and g.get("kind") in ("city", "site")      # its country came first and could only name it
        if had and not fresh:
            ends[n] = had
            alias(n, had)
            atlas.learn(save, place=had, how="heard", t_min=now_min)
            continue
        land = g["country"] if g["kind"] != "country" else g["name"]
        par = on_map(save, land) if land else None
        if land and not par:
            par = _make(save, turn, now_min, land, kind="country", climate=g["climate"],
                        about=g["about"] if g["kind"] == "country" else g["country_about"],
                        area=g["area"] if g["kind"] == "country" else "")
            made.append({"name": land, "id": par})
        town = g["arrive"] if g["kind"] == "country" else g["name"]
        pid = on_map(save, town)
        if not pid:
            pid = _make(save, turn, now_min, town, kind="city" if g["kind"] == "country" else g["kind"], layer=g["layer"], parent=par,
                        climate=g["climate"], outdoor=g["outdoor"], **({} if g["kind"] == "country" else {"about": g["about"], "area": g["area"]}))
            made.append({"name": town, "id": pid})
        elif fresh and not save.places[pid].get("about"):
            p = dict(save.places[pid], **{k: v for k, v in (("about", g["about"]), ("area", g["area"])) if v})
            if g["climate"]:
                p["env"] = dict(p.get("env") or {}, sky={"kind": "climate", "climate": g["climate"]})
            atlas.save_place(save, p)
        have = {frozenset((r.get("a"), r.get("b"))) for r in rows}
        new = [{"id": f"{x['to']}__{pid}", "a": x["to"], "b": pid, "dist": "cross_realm" if x["km"] > 300 else "far", "way": "line",
                "km": x["km"], "minutes": x["minutes"], **({"by": x["by"]} if x["by"] else {}), "src": "far"} for x in g["links"] if x["to"] in save.places]
        ends[n] = pid
        alias(n, par if g["kind"] == "country" else pid)
        among += [(n, x) for x in g["links"] if x["to"] not in save.places]
        if par and par in [m["id"] for m in made[-2:]]:  # a country just made is reached through this city
            new.append({"id": f"{par}__{pid}", "a": par, "b": pid, "dist": "near", "way": "line", "minutes": 1, "src": "far"})
        rows += [r for r in new if r["a"] != r["b"] and frozenset((r["a"], r["b"])) not in have]
    for n, x in among:                                   # two new places on one line of railway: Paris and London named together
        a, b = ends.get(x["to"]), ends.get(n)
        if a and b and a != b and not any({r.get("a"), r.get("b")} == {a, b} for r in rows):
            rows.append({"id": f"{a}__{b}", "a": a, "b": b, "dist": "cross_realm" if x["km"] > 300 else "far", "way": "line", "km": x["km"],
                         "minutes": x["minutes"], **({"by": x["by"]} if x["by"] else {}), "src": "far"})
    if len(rows) > n0:
        write(fp, dict(book, routes=rows))
    _save(save.db, d)
    return made


def ride(save, legs) -> str:
    """What carried the traveller, for the Narrator: the `by` of the routes on the way."""
    by = {atlas.route_id(r): r["by"] for r in atlas.routes(save.db) if r.get("by")}
    return " แล้ว".join(dict.fromkeys(by[x[4]] for x in legs or [] if len(x) > 4 and x[4] in by))


# A key the answer must begin with, never one more optional label: Haiku named both towns 12 times of 12 (and [] 4 of 4 when there
# was none); as a label it was 2 of 5 inside [CHECK], 4 of 5 right above [PLAYER] and still missed two real turns of three.
NOTE = ('[FAR] The map holds only a little of this world. Your JSON this turn has one more key and it comes FIRST, always, even when empty: "far":[...] — every town, city, region or '
        "country (never a building or a room) named in the [PLAYER] line below or in your beats that is not in [PLACES], names only; [] when there is none. The machine "
        "adds them to the map after this turn (no label for it, never op new); nobody arrives there this turn.")


def into_labels(tc, raw):
    """③ · the answer's `far` list → `place` labels, checked like any other. A name given before a repair is kept through it."""
    if not isinstance(raw, dict):
        return
    said = raw.get("far") if isinstance(raw.get("far"), list) else []
    tc.far_named = list(dict.fromkeys([*(getattr(tc, "far_named", None) or []), *(x.strip()[:NAME] for x in said if isinstance(x, str) and x.strip())]))[:WANT_MAX]
    if not tc.far_named or not enabled(tc.save, tc.now_min):
        return
    ev = raw["ev"] = dict(raw.get("ev") or {}) if isinstance(raw.get("ev"), dict) or not raw.get("ev") else raw["ev"]
    if not isinstance(ev, dict):
        return
    named = {_key(n) for n in tc.far_named}
    rows = [e for e in ev.get("always") or [] if not (isinstance(e, dict) and e.get("t") == "place" and (
        e.get("op") == "far" or e.get("op") == "new" and _key(e.get("name")) in named))] \
        if isinstance(ev.get("always"), list) or not ev.get("always") else []
    ev["always"] = rows + [{"t": "place", "op": "far", "name": n} for n in tc.far_named]
