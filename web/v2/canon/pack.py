"""FANFIC2 12-23 (H5–H7) · the finished draft of a set-up → one page to look over → one press → the writes.

    view(db, draft)               what the page shows: people · unsure powers · places · groups · how many events (no future)
    writes(db, draft, choice)     [{file, key, value, …}] for wingman.cards.build; choice = {drop: [id], on: {id: [power]}, edit: {id: {…}}}
    repair_powers(old, rec, ch)   an older card's canon.json, each entry put on the side of the start it belongs to

What is in the save already is never replaced: a blank field is filled, a missing file is made. The exceptions are the
machine's own files of an earlier set-up (canon.json's sides, the original's beats that have not happened), and there too
what the author answered or stamped stays.
"""
import re
from pathlib import Path

from . import people as P
from . import timeline as TL

BLANK = (None, "", [], {})
LATER = ("_Durable", "wingman", "canon_later.json")
DISTS, WAYS = ("adjacent", "near", "cross_town", "far", "cross_realm"), ("road", "path", "water", "inside")


def rd(fp):
    from ..scene import read
    d = read(Path(fp), None)
    return d if isinstance(d, dict) else {}


def slug(x) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(x or "").strip().lower()).strip("_")[:40]


T = lambda v, n: re.sub(r"\s+", " ", str(v or "")).strip()[:n] if isinstance(v, (str, int, float)) else ""


def have(db) -> dict:
    """What the save holds now, in the short form the model and the checks use."""
    db, out = Path(db), {}
    for k, pat in (("places", "World/places/*/place.json"), ("factions", "World/factions/*/faction.json"), ("actors", "Actors/*/identity.json")):
        out[k] = {f.parent.name: rd(f) for f in sorted(db.glob(pat))}
    out["jobs"] = [j for j in rd(db / "World/jobs.json").get("jobs") or [] if isinstance(j, dict) and j.get("id")]
    out["races"] = {k: (v or {}).get("name") or k for k, v in (rd(db / "World/races.json").get("races") or {}).items()} or {"human": "มนุษย์"}
    return out


# ── an older card ───────────────────────────────────────────────────────────────────────────────
def later(db) -> dict:
    return rd(Path(db).joinpath(*LATER))


def alive(db) -> bool:
    """BUGHUNT 4 · the campaign is still there: a background job must never write its folder back after a delete."""
    return (Path(db) / "Meta.json").is_file()


def save_later(db, d):
    from web.engine.storage import _atomic_write_json
    if not alive(db):
        return
    _atomic_write_json(Path(db).joinpath(*LATER), {"schema": "v2.0", **d})


def repair_powers(old: dict, rec: dict, ch) -> dict:
    sp = P.split(rec, ch)
    side = {P.norm(x["name"]): (k, x) for k in ("later", "ask", "have") for x in sp[k]}     # have wins over a later improvement
    out, seen = {"have": [], "later": [], "ask": [], "lost": list(old.get("lost") or [])}, {P.norm(x.get("name")) for x in old.get("lost") or []}
    for k in ("have", "later", "ask"):
        for x in old.get(k) or []:
            n = P.norm(x.get("name"))
            if not n or n in seen:
                continue
            seen.add(n)
            to, new = side.get(n, (k, {}))
            if x.get("by") == "author" and k != "ask":
                to = k                                      # they were asked, and this was the answer
            e = {**{f: v for f, v in x.items() if f not in ("why", "guess") and v not in BLANK}}
            e.update({f: new[f] for f in ("ch", "guess", "facet", "change") if new.get(f) not in BLANK and f not in e})
            if to != "later" and to != "ask":
                e.pop("ch", None) if (e.get("ch") or 0) > ch else None
            out[to].append(e)
    for k in ("have", "later", "ask"):
        for x in sp[k]:
            n = P.norm(x["name"])
            if n not in seen:
                seen.add(n)
                out[k].append(x)
    return {**{f: v for f, v in old.items() if f not in out}, **out, "as_of": ch}


def with_later(db, draft) -> list:
    """Everyone with a card once this lands: [{id, page, name, role, about, age, later, at}]."""
    out = {}
    for fp in sorted((Path(db) / "Actors").glob("*/canon.json")):
        i = rd(fp.parent / "identity.json")
        out[fp.parent.name] = (i, rd(fp))
    for p in draft.get("people") or []:
        f = p["files"]
        i, c = f.get(f"Actors/{p['id']}/identity.json"), f.get(f"Actors/{p['id']}/canon.json")
        was = out.get(p["id"], ({}, {}))
        disk = rd(Path(db) / "Actors" / p["id"] / "identity.json")
        out[p["id"]] = ({**(i or {}), **{k: v for k, v in disk.items() if v not in BLANK}} or was[0], c or was[1])
    rows = []
    for a, (i, c) in out.items():
        if not c.get("page"):
            continue
        lt = [x for k in ("later", "ask") for x in c.get(k) or [] if x.get("name")]
        rows.append({"id": a, "page": c["page"], "name": i.get("name") or c["page"], "role": i.get("role") or "", "about": i.get("about") or "",
                     "age": i.get("age"), "later": [x["name"] for x in lt], "at": {x["name"]: x["ch"] for x in lt if isinstance(x.get("ch"), int)}})
    return rows


# ── proposals → files ───────────────────────────────────────────────────────────────────────────
def _place(p, pid, parent, owner="", guess=False) -> dict:
    from web.v2.wingman.skills import _own_place as OP
    can = list(dict.fromkeys(slug(x) for x in (p.get("can") if isinstance(p.get("can"), list) else []) if slug(x)))[:8]
    return {"schema": "v2.0", "id": pid, "name": T(p.get("name"), 80) or pid, "layer_name": T(p.get("layer_name"), 30) or "สถานที่",
            "about": T(p.get("about"), 400), "can": can or ["walk", "talk"], **({"parent": parent} if parent else {}),
            "env": {"outdoor": p.get("outdoor") is True}, **({"links": "routes"} if p.get("container") is True else {}),
            **({"owner": OP.owner_card(owner)} if owner else {}), **({"guess": True} if guess else {})}


def places(db, draft, ids, homes=True) -> tuple:
    """({id: place card that stands now}, {id: {ch, card}} not yet, {aid: home id}). A parent nobody has → the nearest city;
    none at all → the place is left out (it would hang in the air)."""
    w, h = draft.get("world") or {}, have(db)
    ch = draft.get("ch") or 0
    facs = set(h["factions"]) | {slug(f.get("id")) for f in w.get("factions") or []}
    known, now, later = set(h["places"]), {}, {}
    rows = [(p, False) for p in w.get("places") or []] + [(p, True) for p in w.get("around") or []]
    tops = 0 if known else 1                                # an empty map may start with one root
    for _pass in range(3):                                  # a child listed before its parent gets another turn
        for p, guess in rows:
            pid, par = slug(p.get("id")), slug(p.get("parent"))
            if not pid or pid in known or pid in now or pid in later:
                continue
            root = not par and (not known and not now or (not guess and p.get("container") is True and tops))
            if not root and par not in known and par not in now and par not in later:
                continue
            o = slug(p.get("owner"))
            card = _place(p, pid, None if root else par, o if o in facs else "", guess)
            at = p.get("opens_ch")
            if (isinstance(at, int) and not isinstance(at, bool) and at > ch) or par in later:
                later[pid] = {"ch": max(at if isinstance(at, int) else 0, (later.get(par) or {}).get("ch", 0)), "card": card}
            else:
                now[pid] = card
    all_ = known | set(now)
    city = next((k for k in [*now, *known] if (now.get(k) or h["places"].get(k) or {}).get("parent")), next(iter(all_), None))
    home, fill = {}, draft.get("fill") or {}
    parents = {c.get("parent") for c in [*now.values(), *h["places"].values()]}
    for a in (ids if homes else ()):
        f = fill.get(a)
        x = f["home"] if isinstance((f or {}).get("home"), dict) else None
        old = (h["actors"].get(a) or {}).get("home")
        if old in all_:
            home[a] = old
        elif x and slug(x.get("at")) in all_ and slug(x.get("at")) not in {*parents, city}:      # a ward is where, not the home
            home[a] = slug(x["at"])
    for a in (ids if homes else ()):
        x = (fill.get(a) or {}).get("home")
        if a in home or not isinstance(x, dict):
            continue
        mate = slug(x.get("with"))
        if mate in home:
            home[a] = home[mate]
            continue
        area = next((k for k in (slug(x.get("area")), slug(x.get("at"))) if k in all_), city)
        if not area:
            continue
        hid, kind = f"home_{a}"[:40], T(x.get("kind"), 24) or "บ้าน"
        nm = draft["_names"].get(a) or a
        now[hid] = _place({"name": f"{kind}ของ{nm}", "layer_name": kind, "about": x.get("about"), "can": ["talk", "eat", "sleep", "wash"], "outdoor": False},
                          hid, area, a, True)
        all_.add(hid)
        home[a] = hid
    work, named = {}, {}
    for a in (ids if homes else ()):                       # a school or office of their own; the same name = the same place
        f = fill.get(a) or {}
        nm, pupil = T(f.get("work_new"), 60), "student" in (slug((w.get("holds") or {}).get(a)), slug(f.get("job")))
        if slug(f.get("work")) in all_ or not (nm or pupil) or a == "pc":
            continue
        if nm not in named:
            same = next((k for k, v in {**h["places"], **now}.items() if v.get("name") == nm), None) if nm else None
            par = (now.get(home.get(a)) or h["places"].get(home.get(a)) or {}).get("parent") or city
            if not nm:                                     # nobody says which: one plain school per neighbourhood, shared by strangers
                nm = "โรงเรียนมัธยมใน" + T((now.get(par) or h["places"].get(par) or {}).get("name") or "ละแวกบ้าน", 40)
                if nm in named:
                    work[a] = named[nm]
                    continue
                same = next((k for k, v in {**h["places"], **now}.items() if v.get("name") == nm), None)
            if not same and not par:
                continue
            named[nm] = same or f"work_{a}"[:40]
            if not same:
                now[named[nm]] = _place({"name": nm, "layer_name": "โรงเรียน" if slug((w.get("holds") or {}).get(a)) == "student" else "ที่ทำงาน",
                                         "about": "", "can": ["walk", "talk", "study", "work"], "outdoor": False}, named[nm], par, "", True)
        work[a] = named[nm]
    draft["_work"] = work
    return now, later, home


def placed(db, draft, folk) -> list:
    """The people with where they work or study and their job, as this draft has it."""
    d = {**draft, "_names": {r["id"]: r["name"] for r in folk}}
    now, _l, _h = places(db, d, [r["id"] for r in folk])
    h, fill = have(db), draft.get("fill") or {}
    name = {k: v.get("name") or k for k, v in {**h["places"], **now}.items()}
    out = []
    for r in folk:
        i, f = h["actors"].get(r["id"]) or {}, fill.get(r["id"]) or {}
        w = (rd(Path(db) / "Actors" / r["id"] / "routine.json").get("places") or {}).get("work") or d["_work"].get(r["id"]) or slug(f.get("work"))
        job = i.get("job") or slug(((draft.get("world") or {}).get("holds") or {}).get(r["id"])) or slug(f.get("job"))
        guessed = job == "student" and w and ({**h["places"], **now}.get(w) or {}).get("guess")      # a school the machine made up makes no classmates
        out.append({**r, "work": "" if guessed else name.get(w, ""), "job": job})
    return out


def _fix(old: dict, new: dict) -> dict:
    """The keys of `new` that `old` leaves blank."""
    return {k: v for k, v in new.items() if v not in BLANK and old.get(k) in BLANK}


def files(db, draft, choice=None) -> tuple:
    """({file: whole value}, extra writes, {id: place not built yet})."""
    db, c = Path(db), choice or {}
    drop = set(c.get("drop") or [])
    ppl = [p for p in draft.get("people") or [] if p["id"] not in drop]
    folk = [r for r in with_later(db, draft) if r["id"] not in drop]
    ids = [r["id"] for r in folk]
    draft = {**draft, "_names": {r["id"]: r["name"] for r in folk}}
    w, h, out = draft.get("world") or {}, have(db), {}
    now, later, home = places(db, draft, ids)
    for pid, card in now.items():
        out[f"World/places/{pid}/place.json"] = card
    here = set(h["places"]) | set(now)
    facs = {k: dict(v) for k, v in h["factions"].items()}
    for f in w.get("factions") or []:
        fid = slug(f.get("id"))
        if fid and fid not in facs and T(f.get("name"), 80):
            facs[fid] = {"schema": "v2.0", "id": fid, "name": T(f["name"], 80), "kind": T(f.get("kind"), 40), "about": T(f.get("about"), 400),
                         "ranks": [T(x, 40) for x in f.get("ranks") or [] if T(x, 40)][:6] if isinstance(f.get("ranks"), list) else [], "_new": f}
    for fid, f in facs.items():
        src = f.pop("_new", None)
        if src is not None:
            rel = {slug(r.get("to")): max(-100, min(100, r["value"])) for r in src.get("relations") or [] if isinstance(r, dict)
                   and slug(r.get("to")) in facs and slug(r.get("to")) != fid and isinstance(r.get("value"), int)}
            out[f"World/factions/{fid}/faction.json"] = {k: v for k, v in {**f, "relations": rel}.items() if v not in BLANK}
    from web.v2.wingman.skills.world import jobs as WJ
    jobs = {j["id"]: j for j in h["jobs"]}
    fresh = [j for j in (WJ.job_of({**j, "skill_cats": j.get("skill_cats") or ["knowledge"], "services": j.get("services") or []})
                         for j in w.get("jobs") or []) if j and j["id"] not in jobs]
    extra = []
    if fresh:
        jobs.update({j["id"]: j for j in fresh})
        extra.append({"file": "World/jobs.json", "key": "jobs", "value": h["jobs"] + fresh} if h["jobs"] or (db / "World/jobs.json").exists()
                     else {"file": "World/jobs.json", "key": "", "value": {"schema": "v2.0", "jobs": fresh}})
    rows = [r for r in rd(db / "World/routes.json").get("routes") or [] if isinstance(r, dict)]
    pairs, more = {frozenset((r.get("a"), r.get("b"))) for r in rows}, []
    for r in w.get("routes") or []:
        a, b = slug(r.get("a")), slug(r.get("b"))
        if a in here and b in here and a != b and frozenset((a, b)) not in pairs:
            pairs.add(frozenset((a, b)))
            more.append({"id": f"{a}__{b}", "a": a, "b": b, "dist": r["dist"] if r.get("dist") in DISTS else "cross_town", "way": r["way"] if r.get("way") in WAYS else "road"})
    if more:
        extra.append({"file": "World/routes.json", "key": "routes", "value": rows + more} if (db / "World/routes.json").exists()
                     else {"file": "World/routes.json", "key": "", "value": {"schema": "v2.0", "routes": more}})
    # the people
    for p in ppl:
        for rel, v in p["files"].items():
            out[rel] = {"schema": "v2.0", **v}
    order = [r["id"] for r in folk]
    main = set((draft.get("main") or [])[:14])
    for a in order:
        f = (draft.get("fill") or {}).get(a) or {}
        base = f"Actors/{a}/"
        ident, guess = {}, [g for g in f.get("guess") or [] if isinstance(g, str)][:12] if isinstance(f.get("guess"), list) else []
        if home.get(a):
            ident["home"] = home[a]
            if home[a].startswith("home_") and "home" not in guess:
                guess.append("home")
        fid = slug(f.get("faction"))
        at = draft["_work"].get(a) or slug(f.get("work"))
        school = fid in here or any(facs.get(fid, {}).get("name") == (now.get(x) or h["places"].get(x) or {}).get("name") for x in here)
        if fid in facs and (not school or at == fid or (now.get(at) or h["places"].get(at) or {}).get("name") == facs[fid].get("name")):
            ident["faction"] = fid
            if f.get("rank") in (facs[fid].get("ranks") or []):
                ident["rank"] = f["rank"]
        job = next((x for x in (slug((w.get("holds") or {}).get(a)), slug(f.get("job"))) if x in jobs), None)
        if job:
            ident["job"] = job
        ident["race"] = f["race"] if f.get("race") in h["races"] else "human" if "human" in h["races"] else None
        if a != "pc":
            ident["tier"] = "main" if a in main else "support"
        out[base + "identity.json"] = {"schema": "v2.0", "id": a, **(out.get(base + "identity.json") or {}), **{k: v for k, v in ident.items() if v}}
        pl = {k: slug(f.get(k)) for k in ("work", "eat", "leisure") if slug(f.get(k)) in here}
        if draft["_work"].get(a):
            pl["work"] = draft["_work"][a]
        if home.get(a):
            pl = {"home": home[a], "eat": home[a], **pl}
        if pl and a != "pc":
            out[base + "routine.json"] = {"schema": "v2.0", "places": pl}
        sk = {}
        for s in (f.get("skills") if isinstance(f.get("skills"), list) else [])[:6]:
            if isinstance(s, dict) and slug(s.get("id")) and T(s.get("name"), 60) and s.get("cat") in ("combat", "craft", "social", "knowledge", "body", "animal") \
                    and isinstance(s.get("lvl"), int):
                lv = max(1, min(30, s["lvl"]))
                sk[slug(s["id"])] = {"name": T(s["name"], 60), "cat": s["cat"], "lvl": lv, "peak": lv, "bank": 0}
        if sk:
            out[base + "skills.json"] = {"schema": "v2.0", "skills": sk}
        it = _gear(db, a, f, out[base + "identity.json"], draft.get("things"))
        if it:
            out[base + "items.json"] = {"schema": "v2.0", "rows": it}
        v = {k: x for k, x in (("tics", [T(f.get("tic"), 60)] if T(f.get("tic"), 60) else None), ("stance", T(f.get("stance"), 140)),
                               ("length", f.get("length") if f.get("length") in ("short", "medium", "long") else None)) if x}
        if v:
            out[base + "speech.json"] = {"schema": "v2.0", **(out.get(base + "speech.json") or {}), "voice": v}
        cn = out.get(base + "canon.json")
        if cn is None and guess and rd(db / base / "canon.json"):
            cn = out[base + "canon.json"] = rd(db / base / "canon.json")
        if cn is not None and guess:
            cn["guess"] = list(dict.fromkeys([*(cn.get("guess") or []), *guess]))
    for a, names in (c.get("on") or {}).items():           # an unsure power the author switched on
        cn = out.get(f"Actors/{a}/canon.json")
        if cn and isinstance(names, list):
            mv = [x for x in cn.get("ask") or [] if x["name"] in names]
            cn["ask"] = [x for x in cn.get("ask") or [] if x["name"] not in names]
            cn["have"] = (cn.get("have") or []) + [dict(x, by="author") for x in mv]
    from .. import rel as REL
    from ..values import dump_num
    for r in draft.get("bonds") or []:
        if r["a"] not in ids or r["b"] not in ids:
            continue
        for a, b, lab, words in ((r["a"], r["b"], r["label"], r["words_a"]), (r["b"], r["a"], r["back"], r["words_b"])):
            if a != "pc":
                n = REL.fresh(0, lab)
                out[f"Actors/{a}/rel/{b}.json"] = {"schema": "v2.0", "axes": {k: dump_num(x) for k, x in n["axes"].items()}, "label": lab,
                                                   "like_base": dump_num(n["like_base"]), **({"words": words} if words else {})}
    return out, extra, later


def _gear(db, a, f, ident, things=None) -> list:
    """things = kinds this same draft adds to the catalog (REALFOLK 12-30): not in the save yet, they land with it."""
    from web.v2.wingman.skills.npc import gear as G
    from web.v2.wingman import registry as REG
    items = [{"k": slug(x.get("k")), "n": x["n"] if isinstance(x.get("n"), int) and 0 < x["n"] < 100 else 1, "at": str(x.get("at") or "bag")}
             for x in (f.get("gear") if isinstance(f.get("gear"), list) else [])[:8] if isinstance(x, dict) and slug(x.get("k"))]
    money = f.get("money") if isinstance(f.get("money"), int) and 0 < f["money"] < 10 ** 8 else 0
    if not items and not money:
        return []
    try:
        cat = REG.gather(db, ["catalog"])["catalog"]
        if things:
            cat = {**cat, "items": [*(cat.get("items") or []), *things]}
        ws = G.to_writes({"items": items, "money": money, "note": ""}, {"db": Path(db), "who": a, "reads": {
            "catalog": cat, "actor:@:identity": ident, "actor:@:items": None}})
    except Exception:
        return []
    return next((w["value"] for w in ws if w.get("key") == "rows"), [])


# ── the writes ──────────────────────────────────────────────────────────────────────────────────
KIND = {"identity": ("ตัวตน", "Identity"), "looks": ("รูปลักษณ์", "Looks"), "persona": ("นิสัย", "Persona"), "speech": ("การพูด", "Speech"),
        "goals": ("เป้าหมาย", "Goals"), "canon": ("พลังตามช่วงเวลา", "Powers at this point"), "routine": ("กิจวัตร", "Daily life"),
        "skills": ("ทักษะ", "Skills"), "items": ("ของติดตัว", "Gear")}


def _addr(rel, names) -> dict:
    m = re.match(r"Actors/([^/]+)/(?:rel/([^/]+)|([^/]+))\.json", rel)
    if m:
        n = names.get(m[1], m[1])
        th, en = (f"ความสัมพันธ์กับ {names.get(m[2], m[2])}", f"Relation to {names.get(m[2], m[2])}") if m[2] else KIND.get(m[3], (m[3], m[3]))
        return {"th": f"{n} › {th}", "en": f"{n} › {en}"}
    k = rel.split("/")
    return {"th": f"โลก › {k[2] if len(k) > 3 else k[-1]}", "en": f"World › {k[2] if len(k) > 3 else k[-1]}"}


def hidden(db, draft) -> list:
    """The places of the save the original has not built yet at the start — only one nothing else points at, and never one
    the author set themselves."""
    from web.v2.wingman import src as SRC
    db, out = Path(db), []
    for pid in draft.get("early_places") or []:
        fp = db / "World/places" / pid / "place.json"
        if not fp.exists() or (SRC.get(db, f"World/places/{pid}/place.json", "") or {}).get("by") == "author" \
                or any(x.get("by") == "author" for x in SRC.under(db, f"World/places/{pid}/place.json", "")):
            continue
        if not any(f'"{pid}"' in f.read_text(encoding="utf-8") for d in ("World", "Actors", "Schedule", "Turn") for f in (db / d).rglob("*.json") if f != fp):
            out.append(pid)
    return out


def writes(db, draft, choice=None) -> list:
    from .. import plot as PL
    db = Path(db)
    whole, extra, _later = files(db, draft, choice)
    drop = set((choice or {}).get("drop") or [])
    folk = [r for r in with_later(db, draft) if r["id"] not in drop]
    names = {**{r["id"]: r["name"] for r in folk}, "pc": "ตัวละครของคุณ"}
    mine = {f"Actors/{p['id']}/canon.json" for p in draft.get("people") or []}
    played = {f for p in draft.get("people") or [] if p["id"] == "pc" for f in p["files"]}    # the original's person the player
    out = []                                                                                      # chose: replaces the empty card
    for rel, v in whole.items():
        ad, fp = _addr(rel, names), db / rel
        if not fp.exists():
            out.append({"file": rel, "key": "", "value": v, "big": False, "address": ad})
        elif rel in mine or rel.endswith("/canon.json") or (rel.startswith("Actors/pc/") and rel in played):
            old = rd(fp)
            out += [{"file": rel, "key": k, "value": x, "big": False, "address": ad} for k, x in v.items() if k != "schema" and old.get(k) != x]
        else:
            out += [{"file": rel, "key": k, "value": x, "big": False, "address": ad} for k, x in _fix(rd(fp), v).items() if k not in ("schema", "id", "guess")]
    out += [{**w, "big": False, "address": _addr(w["file"], names)} for w in extra]
    for pid in hidden(db, draft):                           # made too early by hand: it comes back when its chapter comes
        out.append({"file": f"World/places/{pid}/place.json", "key": "", "value": None, "big": False, "address": _addr(f"World/places/{pid}/place.json", names)})
    tl = draft.get("timeline") or {}
    if tl.get("events"):
        new = TL.writes(db, tl, folk, draft.get("host"))
        ids = {w["key"].split(".", 1)[1] for w in new if w["key"].startswith("beats.")}
        if draft.get("repair"):                             # the original's beats of the earlier set-up that have not happened yet
            st = PL.load_state(db)
            for bid, b in PL.load_beats(db).items():
                if str(b.get("arc")).startswith("canon_") and bid not in ids and PL.state_of(st, bid) not in PL.DECIDED:
                    out.append({"file": f"World/plot/beats/{b['arc']}.json", "key": f"beats.{bid}", "value": None, "big": False, "address": {"th": "เส้นเวลาเดิม", "en": "Old timeline"}})
                    if (db / f"Schedule/active/pb_{bid}.json").exists():
                        out.append({"file": f"Schedule/active/pb_{bid}.json", "key": "", "value": None, "big": False, "address": {"th": "เส้นเวลาเดิม", "en": "Old timeline"}})
        out += new
    for f, k, v in edits(db, choice):                       # typed on the page: in the same row, so one undo takes it back too
        w = next((w for w in out if w["file"] == f and w["key"] in ("", k)), None)
        if w is None:
            if (db / f).exists():
                out.append({"file": f, "key": k, "value": v, "big": False, "address": _addr(f, names)})
        elif w["key"] == "":
            w["value"] = {**w["value"], k: v}
        else:
            w["value"] = v
    return out


def edits(db, choice) -> list:
    """[(file, key, value)] the author typed on the page: stamped as theirs afterwards."""
    out = []
    for a, d in ((choice or {}).get("edit") or {}).items():
        if not re.fullmatch(r"[a-z0-9_]{1,40}", str(a)) or not isinstance(d, dict) or a in set((choice or {}).get("drop") or []):
            continue
        for k in ("name", "role", "about"):
            if T(d.get(k), 600):
                out.append((f"Actors/{a}/identity.json", k, T(d[k], 600 if k == "about" else 120)))
        if isinstance(d.get("age"), int) and 0 < d["age"] < 100000:
            out.append((f"Actors/{a}/identity.json", "age", d["age"]))
    return out


# ── the page ────────────────────────────────────────────────────────────────────────────────────
def view(db, draft) -> dict:
    db = Path(db)
    whole, extra, wait = files(db, draft)
    h = have(db)
    pname = {**{k: v.get("name") or k for k, v in h["places"].items()}, **{r.split("/")[2]: v["name"] for r, v in whole.items() if r.startswith("World/places/")}}
    fname = {**{k: v.get("name") or k for k, v in h["factions"].items()}, **{r.split("/")[2]: v["name"] for r, v in whole.items() if r.startswith("World/factions/")}}
    jname = {j["id"]: j.get("name") or j["id"] for j in h["jobs"] + [j for w in extra if w["file"] == "World/jobs.json" for j in
                                                                   (w["value"] if isinstance(w["value"], list) else w["value"]["jobs"])]}
    folk = {r["id"]: r for r in with_later(db, draft)}
    ppl = []
    for a, r in folk.items():
        get = lambda f: {**(whole.get(f"Actors/{a}/{f}.json") or {}), **{k: v for k, v in rd(db / "Actors" / a / f"{f}.json").items() if v not in BLANK}}
        cn = whole.get(f"Actors/{a}/canon.json") or rd(db / "Actors" / a / "canon.json")
        i, rt = get("identity"), get("routine").get("places") or {}
        lk, face = get("looks"), ((get("persona").get("faces") or {}).get("normal") or {}).get("text") or ""
        rel = sorted({f.split("/")[-1][:-5] for f in whole if f.startswith(f"Actors/{a}/rel/")} | {f.stem for f in (db / "Actors" / a / "rel").glob("*.json")})
        ppl.append({"id": a, "name": i.get("name") or r["name"], "role": i.get("role") or "", "about": i.get("about") or "", "age": i.get("age"),
                    "new": not (db / "Actors" / a / "identity.json").exists(), "guess": cn.get("guess") or [],
                    "have": [{"name": x["name"], "th": x.get("th") or "", "guess": bool(x.get("guess"))} for x in cn.get("have") or []],
                    "unsure": [{"name": x["name"], "th": x.get("th") or ""} for x in cn.get("ask") or []],
                    "rows": [[k, v] for k, v in (
                        ("home", pname.get(i.get("home"), "")), ("work", pname.get(rt.get("work"), "")), ("leisure", pname.get(rt.get("leisure"), "")),
                        ("faction", " · ".join(x for x in (fname.get(i.get("faction"), ""), i.get("rank") or "") if x)), ("job", jname.get(i.get("job"), "")),
                        ("looks", " · ".join(x for x in (f"{lk['height_cm']} ซม." if lk.get("height_cm") else "", *(lk.get("signature") or [])) if isinstance(x, str) and x)),
                        ("persona", face), ("goals", get("goals").get("long") or get("goals").get("short") or ""),
                        ("skills", " · ".join(x.get("name") or "" for x in (get("skills").get("skills") or {}).values() if isinstance(x, dict))),
                        ("bonds", " · ".join(folk[b]["name"] if b in folk else b for b in rel if b != "pc")[:400])) if v]})
    rank = {a: n for n, a in enumerate(draft.get("main") or [])}
    ppl.sort(key=lambda p: (rank.get(p["id"], 999), p["name"]))
    np = [v for r, v in whole.items() if r.startswith("World/places/") and not (db / r).exists()]
    tl = draft.get("timeline") or {}
    return {"people": ppl, "new_people": sum(p["new"] for p in ppl), "unsure": sum(len(p["unsure"]) for p in ppl),
            "places": [{"name": v["name"], "about": v.get("about") or "", "guess": bool(v.get("guess"))} for v in np], "places_later": len(wait),
            "factions": [{"name": v["name"], "about": v.get("about") or ""} for r, v in whole.items() if r.startswith("World/factions/")],
            "events": len(tl.get("events") or []), "days": (tl["events"][-1]["day"] if tl.get("events") else 0),
            "so_far": TL.so_far(db) or tl.get("so_far") or "", "repair": bool(draft.get("repair")),
            "failed": list(draft.get("failed") or []), "hidden": [pname.get(x, x) for x in hidden(db, draft)]}
