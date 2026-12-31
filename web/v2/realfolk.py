"""REALFOLK 12-30 (เจ้านาย: "ไม่ใช้การสุ่มทั้งหมด แต่เล่นกับสิ่งที่มีอยู่แล้ว") — real people in a story that stands in real history.

    step(db)            the edit page asks: {} | wait | review | error. Whoever lacks a card gets one prepared by itself; the author presses once
    accept(db, choice)  that press: everything on the page as ONE author-log row (canon/pack.py + canon/setup.land, the fanfic doors)
    after_turn(db)      play: a real person met this turn gets their card behind the play, laid without a press · the register is kept fresh
    block(db)           layer A of both models: who is in office and who is of note TODAY, as the records say
    real(db, aid)       a real person's life is history's or play's, never the dice's

    World/figures.json          {"asof", "until", "countries": [name], "want": [name], "offices": [{c, o, n, en, q, from, to}],
                                 "people": [{n, en, q, field, known, was, at, born, died}]}
    Actors/<id>/canon.json      {"real": bool, "page", "url", "qid", "as_of", "guess": [field]}     where the card comes from
    _Durable/wingman/history.json · history_draft.json                                          what is done · what waits for the press

A model names a page; the code opens it and compares birth, death, sex and the author's age with the dated record (Wikidata). A post is
in the register only when the record gives it with its dates. Somebody with no recorded death is never carded: no living person is played.
Only blanks are filled. Nothing here ever writes an intimate card.
"""
import hashlib
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from difflib import SequenceMatcher
from pathlib import Path

from .scene import read, write, PC
from .canon import fill as F, pack as K, people as P, setup as SET, wiki as W
from .worldline_src import years

DIR = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "History"
FP = ("World", "figures.json")
STATE, DRAFT = ("_Durable", "wingman", "history.json"), ("_Durable", "wingman", "history_draft.json")
SILENT, WAIT = "โมเดลไม่ตอบ ดูคีย์ในหน้าตั้งค่าแล้วลองใหม่", 1.0
BATCH, WORKERS, PAGE_CHARS, AHEAD_YEARS, FAILS = 30, 6, 9000, 3, 3
_JOBS, _RUN, _LOCK = {}, {}, threading.RLock()
_llm = lambda *a, **k: SET._llm(*a, **k)                  # tests replace it
S = lambda v, n=300: re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:n] if isinstance(v, (str, int, float)) else ""
_rows = lambda d, k: [x for x in d.get(k) or [] if isinstance(x, dict)] if isinstance(d, dict) and isinstance(d.get(k), list) else []
_map = lambda d, k: d[k] if isinstance(d, dict) and isinstance(d.get(k), dict) else {}


def _prompt(n) -> str:
    return (DIR / f"{n}.txt").read_text(encoding="utf-8").strip()


def _ask(name, obj, llm=None) -> dict:
    for _try in range(2):                                 # an answer now and then runs on until it is cut off (live: the map, 56 s, nothing)
        d = (llm or _llm)(_prompt(name), obj, deep=False, tag=f"history.{name}")
        if isinstance(d, dict) and any(v for k, v in d.items() if k != "_think") or name in ("then", "bonds") and isinstance(d, dict):
            return d
    return {}


# ── when it runs ────────────────────────────────────────────────────────────
def enabled(db) -> bool:
    """An own story, on the real Earth, on a real date. Without that nothing here runs and no prompt grows."""
    from . import storydate as SD, worldline as WL, chronicle as CH
    if (read(Path(db) / "Meta.json", {}) or {}).get("campaign_type") == "fanfic":
        return False
    doc = WL.load(db)
    real = doc.get("base") == "earth" if doc else CH.load(db).get("real") is True
    return bool(real and SD.known(db))


def today(db) -> str:
    from .chronicle import date_of
    from .wingman.registry import now_of
    try:
        return date_of(db, now_of(db) // 1440) or ""
    except (KeyError, TypeError, ValueError):
        return ""


def canon(db, aid) -> dict:
    d = read(Path(db) / "Actors" / str(aid) / "canon.json", None)
    return d if isinstance(d, dict) else {}


def real(db, aid) -> bool:
    if canon(db, aid).get("real") is True:
        return True
    return bool((read(Path(db) / "Actors" / str(aid) / "identity.json", None) or {}).get("real_ask"))


def state(db) -> dict:
    d = read(Path(db).joinpath(*STATE), None)
    return d if isinstance(d, dict) else {}


def _put_state(db, **kw):
    if K.alive(db):
        with _LOCK:
            write(Path(db).joinpath(*STATE), {**state(db), **kw})


def draft(db) -> dict:
    d = read(Path(db).joinpath(*DRAFT), None)
    return d if isinstance(d, dict) and d.get("v") == 1 else {}


def _save(db, d):
    if not K.alive(db):
        raise RuntimeError("the campaign is gone")        # stops the job: nothing more is asked of the model
    with _LOCK:
        write(Path(db).joinpath(*DRAFT), {k: v for k, v in d.items() if not k.startswith("_")})


def due(db) -> list:
    """The author's people whose card is not whole and who were not looked at yet. A person play made is after_turn's."""
    from .wingman import npcs as NP
    seen, out = set(state(db).get("done") or []), []
    for aid in NP.ids(db):
        c = K.rd(Path(db) / "Actors" / aid / "identity.json")
        if aid == PC or aid in seen or c.get("gen") or c.get("real_ask") or c.get("dead") or canon(db, aid) or (Path(db) / "Actors" / aid / "dead.json").exists():
            continue
        comp = NP.completeness(db, aid)
        if not all(comp[k] for k in ("looks", "persona", "speech", "routine", "job")):
            out.append(aid)
    return out


# ── the records (every door to the network is canon/wiki._get) ──────────────────────────────────
class Offline(RuntimeError):
    """The records could not be opened: nothing may be concluded about anybody."""


_LINE, _LAST = threading.Lock(), [0.0]
KEEP_DAYS = 30                                            # a record can be corrected (a wrong date of death): never kept for good


def _polite(fn):
    """One request at a time and never close together: the encyclopedia turns a burst away (live: 429 on the second register)."""
    with _LINE:
        time.sleep(max(0.0, _LAST[0] + WAIT / 3 - time.time()))
        try:
            return fn()
        finally:
            _LAST[0] = time.time()


def _net(url, params) -> dict:
    for n in range(4):
        try:
            return _polite(lambda: W._get(url, params)[0])
        except Exception as e:
            if n == 3:
                raise Offline("เปิดบันทึกจากวิกิพีเดียไม่ได้ ลองใหม่อีกครั้ง") from e
            said = str(getattr(getattr(e, "response", None), "headers", {}).get("Retry-After") or "")
            time.sleep(min(30, int(said)) if said.isdigit() else WAIT * 3 ** n)


def _kept(kind, key, val=None):
    """What was opened once stays on this computer (beside the fan-fiction wikis, shared by every campaign): None = not here yet."""
    fp = W.root() / "history" / kind / (hashlib.sha1(str(key).encode("utf-8")).hexdigest() + ".json")
    if val is None:
        d = read(fp, None)
        return d.get("v") if isinstance(d, dict) and d.get("key") == key and time.time() - (d.get("at") or 0) < KEEP_DAYS * 86400 else None
    write(fp, {"key": key, "at": int(time.time()), "v": val})
    return val


def pages(titles) -> dict:
    """{asked title: {title, qid, intro}} from the English Wikipedia, redirects followed."""
    ts = list(dict.fromkeys(S(t, 120) for t in titles if S(t, 120)))
    got = {t: v for t in ts if (v := _kept("page", t)) is not None}
    ask = [t for t in ts if t not in got]
    for i in range(0, len(ask), 20):
        part = ask[i:i + 20]
        d = _net("https://en.wikipedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "redirects": 1, "prop": "pageprops|extracts",
                                                      "ppprop": "wikibase_item|disambiguation", "exintro": 1, "explaintext": 1, "exlimit": 20, "titles": "|".join(part)})
        q = d.get("query") or {}
        to = {x["from"]: x["to"] for k in ("normalized", "redirects") for x in q.get(k) or []}
        by = {p.get("title"): p for p in q.get("pages") or [] if not p.get("missing")}
        for t in part:
            x = t
            for _n in range(3):
                x = to.get(x, x)
            p = by.get(x)
            pp = (p or {}).get("pageprops") or {}
            ok = pp.get("wikibase_item") and "disambiguation" not in pp
            got[t] = _kept("page", t, {"title": x, "qid": pp["wikibase_item"], "intro": S(p.get("extract"), 900)} if ok else {})
    return {t: got[t] for t in ts if got.get(t)}


def like(title: str) -> list:
    """The model wrote a title nobody has: up to three real ones that share a proper word with it. The dated record still decides."""
    had = _kept("near", title)
    if had is not None:
        return had
    words = {w for w in re.findall(r"\w{5,}", title.lower())} - {"prince", "princess", "queen", "count", "baron", "general", "admiral", "duchess", "emperor"}
    near = lambda t: any(SequenceMatcher(None, w, x).ratio() >= .8 for w in words for x in re.findall(r"\w{5,}", str(t).lower()))      # one name, two spellings
    look = lambda q: _net("https://en.wikipedia.org/w/api.php", {"action": "query", "format": "json", "formatversion": 2, "list": "search", "srlimit": 5, "srinfo": "suggestion", "srsearch": q})
    d = look(title)
    did = ((d.get("query") or {}).get("searchinfo") or {}).get("suggestion")
    if did and not (d.get("query") or {}).get("search"):          # the site's own "did you mean"
        d = look(did)
    long = re.findall(r"\w{4,}", title)
    for q in (" ".join(w + "~" for w in long), max(long, key=len, default="") + "~"):      # a name spelt another way (Chudhadhuj / Chudadhuj)
        if len(q) > 5 and not any(near(x.get("title")) for x in (d.get("query") or {}).get("search") or []):
            d = look(q)
    return _kept("near", title, [x["title"] for x in (d.get("query") or {}).get("search") or [] if near(x.get("title"))][:3])


def entities(ids, props="claims") -> dict:
    ids = list(dict.fromkeys(i for i in ids if re.fullmatch(r"Q\d+", str(i))))
    got = {i: v for i in ids if (v := _kept(props, i)) is not None}
    ask = [i for i in ids if i not in got]
    for n in range(0, len(ask), 50):
        d = _net("https://www.wikidata.org/w/api.php", {"action": "wbgetentities", "format": "json", "languages": "en|th", "props": props, "ids": "|".join(ask[n:n + 50])})
        for k, v in (d.get("entities") or {}).items():
            if "missing" not in v:                        # only what is read here: a whole record is megabytes
                got[k] = _kept(props, k, {"claims": {p: v["claims"][p] for p in ("P31", "P21", "P39", "P569", "P570") if p in v["claims"]}} if props == "claims" else {props: v.get(props) or {}})
    return got


def _time(v) -> str:
    """A record's time as far as it is known: YYYY, YYYY-MM or YYYY-MM-DD ("" = none, or before our era)."""
    v = v if isinstance(v, dict) else {}
    m = re.match(r"\+0*(\d{1,4})-(\d\d)-(\d\d)", str(v.get("time") or ""))
    if not m or (v.get("precision") or 0) < 9:
        return ""
    y = m[1].zfill(4)
    return y if v["precision"] == 9 or m[2] == "00" else f"{y}-{m[2]}" if v["precision"] == 10 or m[3] == "00" else f"{y}-{m[2]}-{m[3]}"


def _claims(e, p) -> list:
    return [c for c in (e.get("claims") or {}).get(p) or [] if c.get("rank") != "deprecated" and ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") is not None]


def _val(c):
    return c["mainsnak"]["datavalue"]["value"]


def _qual(c, p) -> str:
    return next((t for q in (c.get("qualifiers") or {}).get(p) or [] if (t := _time((q.get("datavalue") or {}).get("value")))), "")


def life(e) -> dict:
    """{human, born, died, sex, posts: [{q, from, to}]} of one record."""
    first = lambda p: next((t for c in sorted(_claims(e, p), key=lambda c: c.get("rank") != "preferred") if (t := _time(_val(c)))), "")
    gid = next((_val(c).get("id") for c in _claims(e, "P21")), "")
    return {"human": any(_val(c).get("id") == "Q5" for c in _claims(e, "P31")), "born": first("P569"), "died": first("P570"),
            "sex": {"Q6581097": "male", "Q6581072": "female"}.get(gid, ""),
            "posts": [{"q": _val(c)["id"], "from": _qual(c, "P580"), "to": _qual(c, "P582")} for c in _claims(e, "P39") if isinstance(_val(c), dict) and _val(c).get("id")]}


def _on(frm, to, iso) -> bool:
    """Did it cover this day, as far as the dates are known? An undated start covers nothing."""
    return bool(frm) and frm <= iso[:len(frm)] and (not to or to >= iso[:len(to)])


def alive_on(l: dict, iso: str) -> bool:
    return bool(l["human"] and l["born"] and l["died"]) and _on(l["born"], l["died"], iso)


def age_on(born: str, iso: str):
    if not born or not iso:
        return None
    n = int(iso[:4]) - int(born[:4])
    return n - 1 if len(born) == 10 and born[5:] > iso[5:] else n


MONTHS = "january february march april may june july august september october november december".split()


def _later(s: str, iso: str) -> bool:
    """Every dated thing in the sentence with a month lies after the day (a bare year of the same year says too little)."""
    got = []
    for d, m, d2, y in re.findall(r"(?:(\d{1,2}) )?\b(" + "|".join(MONTHS) + r")\b(?: (\d{1,2}),)? (\d{4})", s, re.I):
        got.append(f"{y}-{MONTHS.index(m.lower()) + 1:02d}" + (f"-{int(d or d2):02d}" if d or d2 else ""))
    return bool(got) and all(g > iso[:len(g)] for g in got) and min(years(s)) >= int(iso[:4])


def until_now(text: str, iso: str) -> str:
    """An encyclopedia page without what came later: a sentence whose every year lies after `year` goes, and what follows it in the
    same paragraph with no earlier year of its own; a later year inside a sentence that stays is masked."""
    out, n, year = [], 0, int(iso[:4])
    for para in str(text or "").splitlines():
        keep, late = [], False
        for s in re.split(r"(?<=[.!?])\s+", para.strip()):
            ys = years(s)
            late = min(ys) > year or _later(s, iso) if ys else late
            if s and not late:
                keep.append(re.sub(r"(?<!\d)(1\d{3}|20\d{2})(?!\d)", lambda m: m[0] if int(m[0]) <= year else "[later]", s))
        if keep:
            out.append(" ".join(keep))
            n += len(out[-1])
            if n > PAGE_CHARS:
                break
    return "\n".join(out)[:PAGE_CHARS]


def _page_text(title) -> str:
    from .worldline_src import _fetch
    had = _kept("text", title)
    if had:
        return had
    for n in range(3):
        try:
            t = str((_polite(lambda: _fetch(title)) or {}).get("text") or "")
        except Exception:
            t = ""
        if t:
            return _kept("text", title, t[:120_000])
        time.sleep(WAIT * 2 ** n)
    raise Offline(f"เปิดหน้า {title} ไม่ได้ ลองใหม่อีกครั้ง")     # a card from memory alone would look like one from the records


# ── who is who ────────────────────────────────────────────────────────────────
def _who(db) -> list:
    """[{id, name, role, about, age, sex}] as the save has them now; age = today's."""
    from .lifecycle import age_of
    from .wingman.registry import now_of
    now, out = now_of(db), []
    for f in sorted((Path(db) / "Actors").glob("*/identity.json")):
        c = K.rd(f)
        out.append({"id": f.parent.name, "name": S(c.get("name"), 80), "role": S(c.get("role"), 160), "about": S(c.get("about"), 400), "age": age_of(c, now), "sex": c.get("sex") or ""})
    return out


def _changed(db) -> str:
    from . import worldline as WL
    return WL.truths(db)[-3000:]


_url = lambda t: "https://en.wikipedia.org/wiki/" + t.replace(" ", "_")


def match(db, who, iso, llm=None) -> dict:
    """{id: {"title", "qid", "url", life…} | {"real": False} | {"real": False, "doubt": why}}"""
    d = _map(_ask("match", {"DATE": iso, "PEOPLE": who}, llm), "people")
    if not d:                                              # silence is no answer: nobody is called invented for it
        raise RuntimeError(SILENT)
    asked = {w["id"]: [t for t in (d.get(w["id"]) or {}).get("titles") or [] if S(t)][:3] if isinstance(d.get(w["id"]), dict) and d[w["id"]].get("real") is True
             and isinstance(d[w["id"]].get("titles"), list) else [] for w in who}
    pg = pages([t for ts in asked.values() for t in ts])
    for i, ts in asked.items():
        if ts and not any(t in pg for t in ts):
            asked[i] = ts + like(ts[0])
    pg.update(pages([t for ts in asked.values() for t in ts if t not in pg]))
    ent = entities([p["qid"] for p in pg.values()])
    out, taken = {}, {canon(db, w["id"]).get("qid") for w in _who(db)} - {None, ""}
    for w in who:
        fit = []
        for t in asked[w["id"]]:
            p = pg.get(t)
            l = life(ent[p["qid"]]) if p and p["qid"] in ent else None
            if not l or not alive_on(l, iso) or p["qid"] in taken or p["qid"] in {x["qid"] for x in fit}:
                continue
            if w["sex"] and l["sex"] and w["sex"] != l["sex"]:
                continue
            a = age_on(l["born"], iso)
            if w.get("age") is not None and abs(a - int(w["age"])) > 3:
                continue                                  # another person of that name, or nobody
            fit.append({**p, **l, "real": True, "age": a, "url": _url(p["title"])})
        if fit:
            out[w["id"]] = fit[0]
            taken.add(fit[0]["qid"])
            if len(fit) > 1:
                out[w["id"]]["or"] = [x["title"] for x in fit[1:]]
        else:
            out[w["id"]] = {"real": False, **({"doubt": asked[w["id"]][0], "lost": not any(t in pg for t in asked[w["id"]])} if asked[w["id"]] else {})}
    return out


# ── one card ────────────────────────────────────────────────────────────────
def card(db, w: dict, m: dict, iso: str, llm=None) -> dict:
    """{id, page, name, files, ask} in the fanfic pack's shape; {} when the model gave nothing."""
    aid, year = w["id"], int(iso[:4])
    tr = P.traits()
    d = _ask("card", {"DATE": iso, "CARD": {k: v for k, v in w.items() if v not in ("", None)}, "PAGE": until_now(_page_text(m["title"]), iso) if m.get("real") else "",
                      "CHANGED": _changed(db), "TRAITS": tr}, llm)
    if not d.get("persona") and not d.get("looks"):
        return {}
    age = w.get("age") if w.get("age") is not None else m.get("age")
    lk, sy = _map(d, "looks"), _map(d, "speech")
    T = lambda v, n=300: "" if any(y > year for y in years(v)) or P.FIGURE.search(str(v or "")) else S(v, n)      # it tells the future, or eyes a real person's body
    clean = lambda v, n=80: T(v, n)
    sex = w["sex"] or m.get("sex") or (d.get("sex") if d.get("sex") in ("male", "female") else "")
    ident = {"id": aid, "name": w["name"], "short": T(d.get("short"), 40), "alias": T(d.get("alias"), 80), "sex": sex, "role": T(d.get("role"), 120), "about": T(d.get("about"), 600),
             **({"age": age} if age is not None else {})}
    h = lk.get("height_cm")
    eye = clean(lk.get("eyes_color"), 60)
    looks = {"height_cm": h if isinstance(h, int) and not isinstance(h, bool) and 45 <= h <= 220 else None, "build": clean(lk.get("build")), "skin": clean(lk.get("skin")),
             "hair": {k: v for k, v in (("color", clean(lk.get("hair_color"), 60)), ("style", clean(lk.get("hair_style")))) if v},
             "eyes": {"l": {"color": eye}, "r": {"color": eye}} if eye else None,
             "signature": [x for v in (lk.get("signature") if isinstance(lk.get("signature"), list) else []) if (x := clean(v, 60))][:3]}
    ts = d.get("traits") if isinstance(d.get("traits"), list) else []
    persona = {"faces": {"normal": {"text": T(d.get("persona"), 400), "traits": [t for t in ts if isinstance(t, str) and t in tr][:4]}}}
    speech = {"register": S(sy.get("register"), 20), "identity": T(sy.get("manner"), 160), "narr": {"female": "เธอ", "male": "เขา"}.get(sex, ""),
              "base": {"self": S(sy.get("self"), 30), "end": S(sy.get("end"), 20), "freq": "sometimes" if S(sy.get("end")) else "never"}}
    goals = {"short": T(d.get("goal_short"), 200), "long": T(d.get("goal_long"), 200)}
    said = {x for x in d.get("from_page") or [] if isinstance(x, str)} if m.get("real") and isinstance(d.get("from_page"), list) else set()
    src = {"schema": "v2.0", "real": bool(m.get("real")), "page": m.get("title") or w["name"], "as_of": iso,
           **{k: m[k] for k in ("url", "qid", "born", "died") if m.get(k)}, "guess": [k for k in ("looks", "persona", "speech", "goals", "about") if k not in said]}
    drop = lambda o: {k: v for k, v in o.items() if v not in (None, "", [], {})}
    files = {f"Actors/{aid}/{n}.json": drop(v) for n, v in (("identity", ident), ("looks", looks), ("persona", persona), ("speech", speech), ("goals", goals)) if drop(v)}
    return {"id": aid, "page": src["page"], "name": w["name"], "files": {**files, f"Actors/{aid}/canon.json": src}, "ask": []}


def _then(db, d, iso, llm=None, own=None) -> dict:
    """The new cards once more, all together: whatever ran ahead of the day is put back. What the author wrote themselves is read too,
    and never changed: a better wording of it comes back as {id: {role|about: words}} for the page to offer."""
    own, hints = own or {}, {}
    get = lambda p, f: p["files"].get(f"Actors/{p['id']}/{f}.json") or {}
    face = lambda p: ((get(p, "persona").get("faces") or {}).get("normal") or {})
    rows = {p["id"]: {**{k: (own.get(p["id"]) or {}).get(k) or get(p, "identity").get(k) for k in ("role", "about")}, **{k: get(p, "goals").get(k) for k in ("short", "long")}, "persona": face(p).get("text")} for p in d["people"]}
    if not rows:
        return hints
    for aid, x in _map(_ask("then", {"DATE": iso, "CHANGED": _changed(db), "CARDS": rows}, llm), "fix").items():
        p = next((p for p in d["people"] if p["id"] == aid), None)
        for k, v in (x.items() if p and isinstance(x, dict) else ()):
            v = S(v, {"role": 120, "about": 600, "persona": 400}.get(k, 200))
            if not v or P.FIGURE.search(v) or not rows[aid].get(k) or any(y > int(iso[:4]) for y in years(v)):
                continue
            if (own.get(aid) or {}).get(k):
                if k in ("role", "about") and v != own[aid][k]:
                    hints.setdefault(aid, {})[k] = v
                continue
            (face(p) if k == "persona" else get(p, "identity") if k in ("role", "about") else get(p, "goals"))["text" if k == "persona" else k] = v
    return hints


# ── the whole batch: the same draft shape the fanfic pack turns into files ──────────────────────
def prepare(db, ids, d=None, llm=None, *, world=True, tick=None, save=None, ready=None) -> dict:
    """Every stage reads what the draft holds and adds to it, so a stop half-way pays for nothing twice."""
    db, iso = Path(db), today(db)
    if not iso:
        raise RuntimeError("the story has no real date")
    d = d or {"v": 1, "people": [], "fill": {}, "bonds": [], "main": [], "failed": [], "bonded": []}
    d.update(ch=0, start=iso)
    keep, ready = save or (lambda _d: None), ready or {}
    tick = tick or (lambda stage, done, total: None)
    for a in [a for a in d["people"] if not (db / "Actors" / a["id"] / "identity.json").exists()]:      # deleted since: it stays deleted
        _forget(d, a["id"])
    who = {w["id"]: w for w in _who(db)}
    todo = [i for i in ids if i in who and i not in {p["id"] for p in d["people"]}][:BATCH]
    if todo:
        tick("people", 0, len(todo))
        m = {k: v for k, v in (d.get("match") or {}).items() if k in todo}
        m.update({i: {**c["files"][f"Actors/{i}/canon.json"], "title": c["page"], "real": True, "age": c["files"].get(f"Actors/{i}/identity.json", {}).get("age")} for i, c in ready.items() if i in todo})
        if set(todo) - set(m):
            m.update(match(db, [who[i] for i in todo if i not in m], iso, llm))
            d["match"] = {**(d.get("match") or {}), **m}
        d["invented"] = sorted({*(d.get("invented") or []), *(i for i in todo if not m[i].get("real"))})
        for i in todo:
            if m[i].get("doubt"):
                d["failed"].append(f"{who[i]['name']} (อาจเป็นคนจริง แต่หาหน้าบันทึกชื่อ {m[i]['doubt']} ไม่เจอ)" if m[i].get("lost") else f"{who[i]['name']} (อาจเป็น {m[i]['doubt']} แต่อายุ เพศ หรือวันเกิดในบันทึกไม่ตรงกับการ์ด)")
            elif m[i].get("real") and who[i].get("age") is not None and who[i]["age"] != m[i]["age"]:
                d["failed"].append(f"{who[i]['name']} (การ์ดเขียนอายุ {who[i]['age']} บันทึกว่า {m[i]['age']} คงตามการ์ด)")
        todo = [i for i in todo if m[i].get("real")]
        keep(d)
        n = [0]

        def one(i):
            c = ready.get(i) or card(db, who[i], m[i], iso, llm)
            with _LOCK:
                n[0] += 1
                if c:
                    d["people"].append(c)
                else:
                    d["failed"].append(who[i]["name"])
                keep(d)
            tick("people", n[0], len(todo))
            return c
        with ThreadPoolExecutor(WORKERS) as ex:
            new = [c for c in ex.map(one, todo) if c]
        if todo and not new and not d["people"]:
            raise RuntimeError(SILENT)
        d["hints"] = {**(d.get("hints") or {}), **_then(db, {"people": [c for c in new if c["id"] not in ready]}, iso, llm, {i: {k: who[i][k] for k in ("role", "about")} for i in todo})}
        keep(d)
    folk = [r for r in K.with_later(db, d) if r["id"] != PC]
    short = lambda r: {k: r.get(k) for k in ("id", "name", "role", "about", "age")}
    left = [r for r in folk if r["id"] in {p["id"] for p in d["people"]} and r["id"] not in d["fill"]]
    if world and {r["id"] for r in left} - set(d.get("worlded") or []):      # new people may belong to places nobody drew yet
        tick("world", 0, 0)
        h, had = K.have(db), d.get("world") or {}
        got = _ask("world", {"DATE": iso, "CHANGED": _changed(db), "PEOPLE": [short(r) for r in left], "EXISTING": {
            "factions": [{"id": k, "name": v.get("name")} for k, v in h["factions"].items()] + [{k: f.get(k) for k in ("id", "name")} for f in _rows(had, "factions")],
            "jobs": [{"id": j["id"], "name": j.get("name")} for j in [*h["jobs"], *_rows(had, "jobs")] if j.get("id")],
            "places": [{"id": k, "name": v.get("name"), "parent": v.get("parent")} for k, v in h["places"].items()] + [{k: p.get(k) for k in ("id", "name", "parent")} for p in _rows(had, "places")]}}, llm)
        if not _rows(got, "places") and not had.get("places") and not h["places"]:
            raise RuntimeError("วางแผนที่ไม่สำเร็จ เปิดหน้านี้ใหม่เพื่อทำต่อ")      # the people are kept in the draft: only this is asked again
        ids_, w = {r["id"] for r in left}, {k: _rows(had, k) + _rows(got, k) for k in ("factions", "places", "around", "routes")}
        jobs = [j for j in _rows(got, "jobs") if j.get("id")]
        w["jobs"] = _rows(had, "jobs") + [{k: v for k, v in j.items() if k != "for"} for j in jobs]
        w["holds"] = {**_map(had, "holds"), **{a: j["id"] for j in jobs for a in (j.get("for") if isinstance(j.get("for"), list) else []) if a in ids_}}
        d["world"], d["worlded"] = w, sorted({*(d.get("worlded") or []), *ids_})
        keep(d)
    if world and left and "things" not in d:               # nothing to wear or carry in this world yet: the everyday things of the time
        from .items import catalog
        from .wingman.skills.world import items as WI
        d["things"] = [] if len(catalog(db)) > 8 else _rows(_ask("things", {"DATE": iso, "PEOPLE": [short(r) for r in left]}, llm), "items")[:24]
        d["kinds"] = [k for x in d["things"] if (k := WI.kind_of(x)) and k["id"] not in catalog(db)]
        keep(d)
    if left:
        lists = {k.upper(): v for k, v in SET._lists(db, d).items()}
        lists["CATALOG"] = lists["CATALOG"] + [{k: x[k] for k in ("id", "name", "slots") if x.get(k)} for x in d.get("kinds") or []]
        tick("fill", 0, len(left))
        groups, n = [left[i:i + 5] for i in range(0, len(left), 5)], [0]

        def some(part):
            out = {}
            for _try in range(2):
                miss = [r for r in part if r["id"] not in out]
                if miss:
                    out.update({k: v for k, v in _map(_ask("fill", {"DATE": iso, "CHANGED": _changed(db), "WHO": [short(r) for r in miss], "ALL": [{"id": r["id"], "name": r["name"]} for r in folk], **lists}, llm), "people").items()
                                if k in {r["id"] for r in miss} and isinstance(v, dict)})
            n[0] += len(part)
            tick("fill", n[0], len(left))
            return out
        with ThreadPoolExecutor(WORKERS) as ex:
            for g in ex.map(some, groups):
                for x in g.values():
                    for n_, sk in enumerate(_rows(x, "skills")):
                        sk["id"] = K.slug(sk.get("id")) or f"skill_{n_ + 1}"
                    if not isinstance(x.get("home"), dict):
                        x["home"] = {"at": x["home"], "area": x["home"]} if isinstance(x.get("home"), str) else {}
                d["fill"].update(g)
        d["failed"] += [r["name"] + " (ข้อมูลชีวิตประจำวัน)" for r in left if r["id"] not in d["fill"]]
        keep(d)
    fresh = [r for r in folk if r["id"] in {p["id"] for p in d["people"]} and r["id"] not in d["bonded"]]
    if fresh and len(folk) > 1:
        tick("bonds", 0, len(fresh))
        d["bonds"] += _bonds(d["bonds"], fresh, folk, iso, llm)
        d["bonded"] += [r["id"] for r in fresh]
        keep(d)
    return d


def _bonds(had, fresh, folk, iso, llm=None) -> list:
    ids, new = {r["id"] for r in folk}, {r["id"] for r in fresh}
    seen, out = {frozenset((b["a"], b["b"])) for b in had}, []
    for r in _rows(_ask("bonds", {"DATE": iso, "FROM": sorted(new), "ALL": [{k: r.get(k) for k in ("id", "name", "role", "about")} for r in folk]}, llm), "pairs"):
        a, b = r.get("a"), r.get("b")
        if not isinstance(a, str) or not isinstance(b, str) or a == b or a not in ids or b not in ids or not {a, b} & new or r.get("label") not in F.LABELS or frozenset((a, b)) in seen:
            continue
        seen.add(frozenset((a, b)))
        back = r["back"] if r.get("back") in F.LABELS else r["label"]
        out.append({"a": a, "b": b, "label": r["label"], "back": F.BACK.get(r["label"], back), "words_a": S(r.get("words_a"), 120), "words_b": S(r.get("words_b"), 120)})
    return out


def choose(db, aid: str, title: str) -> dict:
    """The page asked "which one?" and the author answered: the other person of that name ("" = none of them, an invented one)."""
    d = draft(db)
    m = (d.get("match") or {}).get(aid)
    if not m or busy(db) or (title and title not in (m.get("or") or [])):
        raise ValueError("เลือกคนนี้ไม่ได้")
    who = next((w for w in _who(db) if w["id"] == aid), None)
    _forget(d, aid)
    d["failed"] = [x for x in d.get("failed") or [] if not (who and x.startswith(who["name"]))]
    if title:
        p = pages([title]).get(title) or {}
        l = life(entities([p["qid"]]).get(p["qid"]) or {}) if p else {}
        if not l or not alive_on(l, today(db)):
            raise ValueError("เปิดหน้าของคนนี้ไม่ได้ ลองใหม่อีกครั้ง")
        d["match"][aid] = {**p, **l, "real": True, "age": age_on(l["born"], today(db)), "url": _url(p["title"])}
        d["tried"] = [a for a in d.get("tried") or [] if a != aid]
    else:
        d["invented"] = sorted({*(d.get("invented") or []), aid})
    d["whole"] = False
    _save(db, d)
    return step(db)


def _forget(d, aid):
    d["people"] = [p for p in d["people"] if p["id"] != aid]
    d["bonds"] = [b for b in d["bonds"] if aid not in (b["a"], b["b"])]
    for k in ("fill", "match", "hints"):
        (d.get(k) or {}).pop(aid, None)


def _lands(w) -> dict:
    """Only a country holds its towns by roads alone; a city or a palace marked the same way would cut off every house in it."""
    fix = lambda rows: [{**p, "container": p.get("container") is True and not p.get("parent")} for p in rows]
    return {**w, **{k: fix(_rows(w, k)) for k in ("places", "around")}}


def _joined(db, ws) -> list:
    """Every new place can be reached: a group of them with no way to the rest gets one road to the busiest place there is
    (live: the ministry stood on the map and nobody could go there)."""
    at = {f.parent.name: K.rd(f) for f in sorted((Path(db) / "World/places").glob("*/place.json"))}
    new = {w["value"]["id"]: w["value"] for w in ws if w["file"].startswith("World/places/") and w["file"].endswith("/place.json") and not w.get("key") and isinstance(w["value"], dict) and w["value"].get("id")}
    at = {**at, **{k: v for k, v in new.items() if k not in at}}
    was = [r for r in K.rd(Path(db) / "World/routes.json").get("routes") or [] if isinstance(r, dict)]
    mine = next((w for w in ws if w["file"] == "World/routes.json"), None)
    rows = (mine["value"] if mine and mine.get("key") else (mine["value"].get("routes") if mine else was)) or []
    root = {k: k for k in at}

    def top(k):
        while root[k] != k:
            k = root[k]
        return k
    for k, p in at.items():
        for q in [p.get("parent") if (at.get(p.get("parent")) or {}).get("links") != "routes" else None, *(p.get("near") or [])]:
            if q in root:
                root[top(k)] = top(q)
    for r in rows:
        if r.get("a") in root and r.get("b") in root and not r.get("hidden"):
            root[top(r["a"])] = top(r["b"])
    groups = {}
    for k, p in at.items():
        if p.get("links") != "routes":                    # a country is where its towns are, not a spot to walk to
            groups.setdefault(top(k), []).append(k)
    if len(groups) < 2:
        return ws
    kids = lambda k: sum(1 for p in at.values() if p.get("parent") == k)
    head = lambda g: max(g, key=lambda k: (kids(k), k not in new, k))

    def land(k):
        seen = set()
        while k in at and k not in seen:
            seen.add(k)
            if not at[k].get("parent"):
                break
            k = at[k]["parent"]
        return k
    hub = head(max(groups.values(), key=lambda g: (any(k not in new for k in g), len(g))))      # the map that was there comes first
    more = []
    for t, g in groups.items():
        if t == top(hub) or not any(k in new for k in g):
            continue
        a = head([k for k in g if k in new])
        far = land(a) != land(hub)
        more.append({"id": f"{hub}__{a}", "a": hub, "b": a, "dist": "cross_realm" if far else "far", "way": "water" if far else "road"})
    if not more:
        return ws
    if (Path(db) / "World/routes.json").exists():
        w = {"file": "World/routes.json", "key": "routes", "value": rows + more}
    else:
        w = {"file": "World/routes.json", "key": "", "value": {"schema": "v2.0", "routes": rows + more}}
    if mine:
        return [{**x, **w} if x is mine else x for x in ws]
    return ws + [{"big": False, "address": {"th": "โลก › แผนที่ › เส้นทาง", "en": "World › map › roads"}, **w}]


def _writes(db, d, choice=None) -> list:
    """What the pack makes, less anything that touches how they feel about the player: that is the author's and play's."""
    from .wingman.skills.world import items as WI
    from .items import catalog
    d, has = {**d, "things": d.get("kinds") or [], "_raw": d.get("things") or []}, set(catalog(db))
    mine = [x for x in _rows(d, "_raw") if K.slug(x.get("id")) not in has]
    cat = [{"file": w["file"], "key": w.get("key") or "", "value": w["value"], "big": False, "address": {"th": "โลก › ของ", "en": "World › items"}}
           for w in (WI.to_writes({"items": mine, "note": ""}, {"reads": {}, "db": Path(db)}) if mine else [])]
    d["world"] = _lands(d.get("world") or {})
    return cat + [w for w in _joined(db, K.writes(db, d, choice)) if not w["file"].endswith("/rel/pc.json") and not w["file"].startswith("Actors/pc/")]


# ── the edit page ────────────────────────────────────────────────────────────
def busy(db) -> bool:
    j = _JOBS.get(str(db))
    return bool(j and j["t"].is_alive())


def step(db) -> dict:
    if not enabled(db):
        return {}
    j = _JOBS.get(str(db))
    if j and not j["t"].is_alive() and j["error"]:
        _JOBS.pop(str(db), None)                          # said once; the next visit goes on from what the draft holds
        return {"step": "error", "error": j["error"]}
    if not busy(db):
        d = draft(db)
        if d and d.get("start") != today(db):              # the author moved the story's day: what was prepared tells another year
            d = {}
            _save(db, d)
        gone = _gone(db, d)
        if gone:
            for a in gone:
                _forget(d, a)
            _save(db, d)
        have = {p["id"] for p in d.get("people") or []}
        if not [a for a in due(db) if a not in have and a not in (d.get("tried") or [])] and not (have and not d.get("whole")):
            if d and not have:                            # nobody of them was real: the usual way of filling a card is theirs
                _finish(db, d, set())
            return {"step": "review"} if have else {}
        j = _launch(db)
    return {"step": "wait", "wiki": {"stage": j["stage"], "done": j["done"], "total": j["total"]}}


def _launch(db) -> dict:
    with _LOCK:
        if busy(db):
            return _JOBS[str(db)]
        j = {"done": 0, "total": 0, "stage": "people", "error": None}

        def tick(stage, done, total):
            j.update(stage=stage, done=done, total=total)

        def run():
            try:
                if reg_due(db) and (state(db).get("register") or {}).get("asof") != today(db):
                    j["stage"] = "register"
                    _look_up(db)
                    j["stage"] = "people"
                for _round in range(4):                   # cards confirmed while this ran join the same page
                    d = draft(db) or None
                    todo = [a for a in due(db) if a not in {p["id"] for p in (d or {}).get("people") or []} and a not in ((d or {}).get("tried") or [])]
                    if not todo and (not d or d.get("whole")):
                        break
                    if d:
                        d["whole"] = False
                    d = prepare(db, todo, d, tick=tick, save=lambda x: _save(db, x))
                    d["tried"] = sorted(set(d.get("tried") or []) | set(todo[:BATCH]))
                    d["whole"] = True
                    _save(db, d)
            except Exception as e:
                from web.engine.storage import _swallow
                _swallow("realfolk.setup", e)
                j["error"] = str(e)[:200] or type(e).__name__
        j["t"] = threading.Thread(target=run, daemon=True, name="history-setup")
        _JOBS[str(db)] = j
        j["t"].start()
        return j


def view(db) -> dict:
    d = draft(db)
    v = K.view(db, d)
    ids, src = {p["id"] for p in d["people"]}, {p["id"]: p["files"][f"Actors/{p['id']}/canon.json"] for p in d["people"]}
    v["people"] = [{**p, "new": True, "real": bool(src[p["id"]].get("real")), "link": src[p["id"]].get("url") or "", "hint": (d.get("hints") or {}).get(p["id"]) or {}, "or": ((d.get("match") or {}).get(p["id"]) or {}).get("or") or [],
                    "guess": list(dict.fromkeys([*(src[p["id"]].get("guess") or []), *(p.get("guess") or [])]))} for p in v["people"] if p["id"] in ids]
    v["history"], v["invented"] = True, [w["name"] for w in _who(db) if w["id"] in (d.get("invented") or [])]
    return v


def _gone(db, d) -> list:
    return [p["id"] for p in d.get("people") or [] if not (Path(db) / "Actors" / p["id"] / "identity.json").exists()]


def _finish(db, d, drop):
    """These are not looked at again by themselves: turned down, landed, or invented. Whoever failed stays due."""
    _put_state(db, done=sorted(set(state(db).get("done") or []) | {p["id"] for p in d.get("people") or []} | set(d.get("invented") or []) | drop))
    Path(db).joinpath(*DRAFT).unlink(missing_ok=True)


def accept(db, choice: dict) -> dict:
    d = draft(db)
    if not d.get("people") or not d.get("whole") or busy(db):
        raise ValueError("ร่างยังไม่พร้อมให้ลง")
    if d.get("start") != today(db):
        _save(db, {})
        raise ValueError("วันในเรื่องเปลี่ยนไปหลังจากเตรียมร่าง เปิดหน้านี้ใหม่เพื่อเตรียมตามวันใหม่")
    for a in _gone(db, d):
        _forget(d, a)
    drop = {a for a in (choice or {}).get("drop") or [] if isinstance(a, str)}
    ws = _writes(db, d, choice)                            # built from the save as it is at the press: only what is still blank
    res = SET.land(db, ws, "author")
    if not res["applied"]:
        return {"ok": False, **res}
    from .wingman import src as SRC
    for f, k, v in K.edits(db, choice):
        if K.rd(Path(db) / f).get(k) == v:
            SRC.set(db, f, k, "author", skill="canon")
    if (state(db).get("register") or {}).get("asof") == today(db) and not load(db):
        write(Path(db).joinpath(*FP), state(db)["register"])
        _put_state(db, register=None)
    if res["failed"] and not d.get("again"):              # part of it did not land: the draft stays for one more press
        _save(db, {**d, "again": True})
    else:
        _finish(db, d, drop)
    return {"ok": True, **res}


# ── the register ─────────────────────────────────────────────────────────────
def load(db) -> dict:
    d = read(Path(db).joinpath(*FP), None)
    return d if isinstance(d, dict) and isinstance(d.get("offices"), list) else {}


def want(db, names):
    """A state the story has come to and the register does not know: looked up after the turn."""
    d = load(db)
    new = [n for x in names if (n := S(x, 40)) and n not in (d.get("countries") or []) and n not in (d.get("want") or []) and n not in (d.get("no") or [])]
    if d and new:
        write(Path(db).joinpath(*FP), {**d, "want": ((d.get("want") or []) + new)[:6]})


def reg_due(db) -> bool:
    iso = today(db)
    if not iso or (state(db).get("reg_fails") or 0) >= FAILS:
        return False
    d = load(db)
    return not d or bool(d.get("want")) or iso[:4] != str(d.get("asof"))[:4]       # != : an undo may have taken the year back


def _name(r) -> str:
    """A name in letters the reader can read; a stray Chinese or Korean one falls back to the page's own title."""
    n = S(r.get("name"), 80)
    return "" if re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", n) else n


def register(db, iso: str, old=None, llm=None) -> dict:
    """The file's new content. Whole when there is none or a year has passed; only the wanted states otherwise."""
    from .worldline_src import _draft
    from . import worldline as WL
    old, year = old or {}, int(iso[:4])
    add = list(old.get("want") or []) if old and iso[:4] == str(old.get("asof"))[:4] else []
    until = (date(year, 1, 1) + timedelta(days=366 * AHEAD_YEARS)).isoformat()
    m = read(Path(db) / "Meta.json", {}) or {}
    pc = K.rd(Path(db) / "Actors" / PC / "skills.json").get("skills") or {}
    forces = [f.get("who") for f in (WL.load(db) or {}).get("forces") or []][:12]
    d = _ask("register", {"DATE": iso, "UNTIL": until, "STORY": " · ".join(str(m.get(k)) for k in ("genre", "era", "tone") if m.get(k)) + "\n" + _draft(db), "FORCES": forces,
                          "PROTAGONIST": [x.get("name") for x in pc.values() if isinstance(x, dict)][:8], "CHANGED": _changed(db), "COUNTRIES": add or (old.get("countries") or [])}, llm)
    if not _rows(d, "countries"):
        raise RuntimeError("no register came back")
    folk = _rows(d, "people")[:16]
    if old and not add:                                   # a new year: whoever was of note is looked at again, with the new names
        folk = ([{"title": p["en"], "field": p.get("field")} for p in old.get("people") or []] + folk)[:24]
    seats = [(S(c.get("name"), 40), S(o.get("th"), 60), S(o.get("en"), 80), S(t, 120)) for c in _rows(d, "countries")[:9] for o in _rows(c, "offices")[:5]
             for t in (o.get("holders") if isinstance(o.get("holders"), list) else [])[:4]]
    pg = pages([s[3] for s in seats] + [S(p.get("title"), 120) for p in folk])
    for t in [t for t in dict.fromkeys(s[3] for s in seats) if t not in pg][:6]:      # a title nobody has: the site's own search, the dated record still decides
        hit = pages(like(t))
        if hit:
            pg[t] = next(iter(hit.values()))
    ent = entities([p["qid"] for p in pg.values()])
    lf = {q: life(e) for q, e in ent.items()}
    near = {q: [x for x in l["posts"] if x["from"] and x["from"] <= until[:len(x["from"])] and (not x["to"] or x["to"] >= iso[:len(x["to"])])][:14] for q, l in lf.items() if l["human"] and l["died"]}
    lab = entities([x["q"] for v in near.values() for x in v], "labels")
    name = lambda q: (((lab.get(q) or {}).get("labels") or {}).get("en") or {}).get("value") or q
    office, people = {}, {}
    for s in seats:
        q = (pg.get(s[3]) or {}).get("qid")
        if near.get(q):
            office[str(len(office) + 1)] = {"s": s, "q": q, "posts": near[q]}
    for p in folk:
        g = pg.get(S(p.get("title"), 120)) or {}
        if g.get("qid") in lf and alive_on(lf[g["qid"]], iso) and g["qid"] not in {x["q"] for x in people.values()}:
            people[str(len(people) + 1)] = {"q": g["qid"], "en": g["title"], "field": S(p.get("field"), 30), "intro": g["intro"], "life": lf[g["qid"]]}
    base = {"DATE": iso, "CHANGED": _changed(db)}
    lands = [n for x in _rows(d, "countries")[:9] if (n := S(x.get("name"), 40)) and n not in (old.get("folk") or {})]
    jobs = {"offices": ("check", {**base, "PEOPLE": {}, "OFFICES": {k: {"office": f"{v['s'][2]} ({v['s'][0]})", "person": v["s"][3], "posts": [f"{i}: {name(x['q'])} {x['from']}..{x['to'] or '?'}" for i, x in enumerate(v["posts"])]} for k, v in office.items()}}),
            "people": ("check", {**base, "OFFICES": {}, "PEOPLE": {k: {"person": v["en"], "age": age_on(v["life"]["born"], iso), "page": v["intro"]} for k, v in people.items()}}),
            "folk": ("folk", {"DATE": iso, "COUNTRIES": lands})}
    want_ = {"offices": office, "people": people, "folk": lands}
    with ThreadPoolExecutor(3) as ex:                     # three short calls at once: one long answer ran into the time limit
        got = {k: ex.submit(_ask, n, o, llm) for k, (n, o) in jobs.items() if want_[k]}
        c = {k: _map(f.result(), k) for k, f in got.items()}
    if not _map(c, "offices") and office:
        raise RuntimeError("the register could not be checked")
    seen, off, of_note = set(), [], []
    try:
        off = _from_pages(iso, [s for s in seats if s[3] in pg and not any(v["s"] == s and isinstance((_map(c, "offices").get(k) or {}).get("post"), int) for k, v in office.items())], pg, lf, llm)
    except Offline:
        off = []                                          # the second source is a help, never a reason to lose the first
    seen |= {(r["c"], r["o"], r["q"], r["from"]) for r in off}
    for k, v in office.items():
        r = _map(c, "offices").get(k)
        i = r.get("post") if isinstance(r, dict) else None
        if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(v["posts"]):
            continue
        x, s = v["posts"][i], v["s"]
        if (s[0], s[1], v["q"], x["from"]) in seen:
            continue
        seen.add((s[0], s[1], v["q"], x["from"]))
        end = min(z for z in (x["to"], lf[v["q"]]["died"]) if z)
        off.append({"c": s[0], "o": s[1], "n": _name(r) or s[3], "en": pg[s[3]]["title"], "q": v["q"], "from": x["from"], "to": end})
    for k, v in people.items():
        r = _map(c, "people").get(k)
        if isinstance(r, dict) and r.get("known") in ("world", "circle", "none") and S(r.get("was")) and not any(y > year for y in years(r["was"])):
            of_note.append({"n": _name(r) or v["en"], "en": v["en"], "q": v["q"], "field": v["field"], "known": r["known"], "was": S(r["was"], 120), "at": S(r.get("at"), 60), "born": v["life"]["born"], "died": v["life"]["died"]})
    got = [S(x.get("name"), 40) for x in _rows(d, "countries")[:9]]
    if add:
        off, of_note, got = old["offices"] + off, old.get("people") or [], (old.get("countries") or []) + add
    folks = {n: {k: [x for v in f.get(k) or [] if (x := S(v, 60)) and not P.FIGURE.search(x)][:12] for k in FOLK if isinstance(f.get(k), list)}
             for n, f in _map(c, "folk").items() if n in lands and isinstance(f, dict)}
    folks = {**(old.get("folk") or {}), **{k: v for k, v in folks.items() if v}}
    return {"schema": "v2.0", "folk": folks, "asof": old["asof"] if add else iso, "until": until, "countries": got, "want": [], "offices": off, "people": of_note}


def _from_pages(iso, seats, pg, lf, llm=None) -> list:
    """Offices the dated record says nothing of (live: Siam's foreign minister of 38 years): the person's own page is read, the sentence that
    says so must stand on it, and the year comes out of that sentence, never from the model."""
    rows, texts = {}, {}
    for s in seats:
        q = pg[s[3]]["qid"]
        l = lf.get(q)
        if len(rows) >= 8 or not l or not alive_on(l, iso):
            continue
        texts[q] = texts.get(q) or _page_text(pg[s[3]]["title"])
        words = {w for w in re.findall(r"[a-z]{5,}", s[2].lower())}
        hit = [x for x in re.split(r"(?<=[.!?])\s+|\n+", texts[q]) if words & set(re.findall(r"[a-z]{5,}", x.lower()))]
        if hit:
            rows[str(len(rows) + 1)] = {"s": s, "q": q, "say": " ".join(hit)[:1600]}
    if not rows:
        return []
    got, out = _map(_ask("office", {"DATE": iso, "ROWS": {k: {"office": f"{v['s'][2]} ({v['s'][0]})", "person": v["s"][3], "sentences": v["say"]} for k, v in rows.items()}}, llm), "rows"), []
    for k, v in rows.items():
        r, l = got.get(k), lf[v["q"]]
        quote = S(r.get("quote"), 400) if isinstance(r, dict) and r.get("held") is True else ""
        if len(quote) < 25 or quote not in re.sub(r"\s+", " ", texts[v["q"]]):
            continue
        ys, m = sorted(y for y in years(quote) if y >= int(l["born"][:4]) + 15), re.search(r"\bage[d]? (?:of )?(\d{1,2})\b", quote)
        span = re.search(r"\b(?:from|between) (?:\w+ |\d{1,2} )*(\d{4}) (?:to|until|till|and) (?:\w+ |\d{1,2} )*(\d{4})|(\d{4})\s?[-–—]\s?(\d{4})", quote)
        till = str(r.get("until") or "")
        till = till if re.fullmatch(r"1\d{3}|20\d{2}", till) and till in texts[v["q"]] else ""
        if span:
            frm, end = (span[1], span[2]) if span[1] else (span[3], span[4])
        elif ys and ys[-1] > int(iso[:4]):                # several things in one sentence, one of them still to come: which year is the office's?
            continue
        else:
            frm, end = str(ys[-1]) if ys else str(int(l["born"][:4]) + int(m[1])) if m else "", till
        end = min(x for x in (end, l["died"]) if x)
        if frm and frm < iso[:4] and end[:4] > iso[:4]:      # a bare year says nothing of the day: taking office in the story's own year proves nothing
            out.append({"c": v["s"][0], "o": v["s"][1], "n": _name(r) or v["s"][3], "en": pg[v["s"][3]]["title"], "q": v["q"], "from": frm, "to": end, "src": "page"})
    return out


def _look_up(db, llm=None) -> dict:
    """The register as of now, kept beside the save: the press or the first turn lays it, and it is not asked for twice."""
    try:
        new = register(db, today(db), load(db), llm)
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("realfolk.register", e)
        _put_state(db, reg_fails=(state(db).get("reg_fails") or 0) + 1)
        return {}
    _put_state(db, register=new, reg_fails=0)
    return new


def refresh(db, llm=None) -> bool:
    import web.app as A
    ticket, old, kept = A.bg_ticket(db), load(db), state(db).get("register") or {}
    new = kept if kept and kept["asof"][:4] == today(db)[:4] != str(old.get("asof") or "")[:4] else _look_up(db, llm)
    if not new:
        return False
    more = [w for w in load(db).get("want") or [] if w not in (old.get("want") or []) and w not in new["countries"]]      # named while this ran
    done = _guarded(lambda: A.bg_write_guard(db, ticket, lambda: write(Path(db).joinpath(*FP), {**new, "want": more}) or True))
    if done:
        _put_state(db, register=None)
    return bool(done)


def _guarded(fn, tries=60):
    """A turn is being told: wait for it, never write under it."""
    for n in range(tries):
        try:
            return fn()
        except Exception as e:
            if type(e).__name__ != "AuthorTurnInFlight" or n == tries - 1:
                raise
            time.sleep(3)


def _struck(db) -> set:
    """Wikidata ids and names of those this story has already killed."""
    from . import worldline as WL
    out = {S(n.get("name"), 80) for n in (WL.load(db) or {}).get("names") or [] if n.get("alive") is False}
    for f in (Path(db) / "Actors").glob("*/dead.json"):
        out |= {canon(db, f.parent.name).get("qid"), S(K.rd(f.parent / "identity.json").get("name"), 80)}
    return out - {None, ""}


def current(db, iso=None) -> tuple:
    """([office rows of today: n = "" when play has ended the real course of that office], [people of note alive today])"""
    d, iso, dead = load(db), iso or today(db), _struck(db)
    hit = lambda r: bool({r.get("q"), r.get("n"), r.get("en")} & dead)
    broken = {(r["c"], r["o"]): min(x["from"] for x in d["offices"] if (x["c"], x["o"]) == (r["c"], r["o"]) and hit(x)) for r in d.get("offices") or [] if hit(r)}
    out = {}
    for r in sorted(d.get("offices") or [], key=lambda r: r["from"]):
        if _on(r["from"], r["to"], iso):
            k = (r["c"], r["o"])
            out[k] = {**r, "n": ""} if k in broken and r["from"] >= broken[k] else r      # whom history put there next owed it to a death or a fall that went otherwise
    return list(out.values()), [p for p in d.get("people") or [] if not hit(p) and _on(p["born"], p["died"], iso)]


RULES = ("When the story touches one of these states, trades or sciences (a newspaper, a letter, gossip, a visit), bring in the right one of them by yourself, "
         "without the player naming anybody. An office or person that is not here: say only the office (\"รัฐบาลอังกฤษ\"), never guess a name. Nobody says or hints what a real "
         "person will later become. Words you give a real person are written for this story: never call them a recorded quotation. What play has changed wins over this list.")


def block(db) -> str:
    """It changes only when an office changes hands or the year turns, so the cached prefix holds."""
    if not load(db) or not enabled(db):
        return ""
    off, folk = current(db)
    if not off and not folk:
        return ""
    by = {}
    for r in off:
        by.setdefault(r["c"], []).append(f"{r['o']} {r['n'] or '(changed by this story: name only the office)'}")
    out = ["[IN OFFICE NOW] (from dated records) " + " | ".join(f"{c}: " + ", ".join(v) for c, v in by.items())] if by else []
    word = {"world": "known abroad", "circle": "known only in their field", "none": "unknown to everyone yet"}
    if folk:
        out.append("[OF NOTE NOW] " + " | ".join(f"{p['n']} ({p['field']}, {word[p['known']]}): {p['was']}" + (f", {p['at']}" if p.get("at") and p["at"] not in p["was"] else "") for p in folk))
    out.append("[REAL PEOPLE] " + RULES + " For the planner: a `promote` label for somebody who truly lived carries \"real\":true; when this turn touches a state that is not listed, "
               "add the top-level key \"look_up\":[\"<its Thai name>\"].")
    return "\n".join(out)


def tail(save) -> str:
    """The one line beside the turn: the long list sits far up in the cached part, and live a name was guessed all the same."""
    if not load(save.db) or not enabled(save.db):
        return ""
    return ("[REAL NAMES] A real person is named only if they stand in [IN OFFICE NOW], [OF NOTE NOW] or this scene's own cards. Anybody else in news, letters or talk is their "
            "office alone (\"รัฐมนตรีอาณานิคม\"), no name, no family. No illness, death, dismissal or battle result of real people unless a block above states it.")


def planner_line(tc) -> str:
    """Beside the planner's turn, the same words every time: whether somebody of the register stands there is the planner's reading, never a
    word match (live: a minister received the PC for two turns and stayed nobody; then the king's card played the minister)."""
    db = tc.save.db
    if not load(db) or not enabled(db):
        return ""
    d, off, have = load(db), current(db)[0], {(known(db, c.get("name") or "") or {}).get("q") for c in tc.save.actors.values()} | {canon(db, x).get("qid") for x in tc.save.actors}
    home = (d.get("countries") or [""])[0]                 # the story's own state stands first; the rest is in the long list
    near = [f"{r['o']} = {r['n']}" for r in off if r["n"] and r["c"] == home and r.get("q") not in have][:6]
    return ("[REAL PEOPLE MET] Whoever holds an office in [IN OFFICE NOW] is that one person, never a nameless extra and never played by another person's card. When somebody of [IN OFFICE NOW] or "
            "[OF NOTE NOW] who has no card acts or speaks in this scene, their cast entry is {\"id\":null,\"role\":\"<office>\",\"real\":\"<their exact name from the list>\",...}; the engine makes the card."
            + (" In office here, no card yet: " + " · ".join(near) + "." if near else ""))


def into_labels(tc, raw) -> list:
    """The cast entry that says which person of the register it is becomes the `promote` the planner left out (live: three meetings, no label)."""
    db = tc.save.db
    if not isinstance(raw, dict) or not isinstance(raw.get("cast"), list) or not load(db) or not enabled(db):
        return []
    ev = raw.get("ev") if isinstance(raw.get("ev"), dict) else {"always": raw["ev"]} if isinstance(raw.get("ev"), list) else {}
    off, folk = current(db)
    now = {r.get("q") for r in off + folk if r.get("n")}
    have = {canon(db, a).get("qid"): a for a in tc.save.actors if canon(db, a).get("qid")}
    have.update({(known(db, c.get("name") or "") or {}).get("q"): a for a, c in tc.save.actors.items() if known(db, c.get("name") or "")})
    asked = {(known(db, str(x.get("name") or "")) or {}).get("q"): x.get("id") for k in ("always", "ok", "fail") for x in (ev.get(k) if isinstance(ev.get(k), list) else [])
             if isinstance(x, dict) and x.get("t") == "promote"}

    def put(c, aid):
        """The entry is this person; whoever's card stood there by mistake does not walk in for them either."""
        was, c["id"] = c.get("id"), aid
        if was and was != aid and not any(isinstance(x, dict) and x.get("id") == was for x in raw["cast"]):
            for k in ("always", "ok", "fail"):
                if isinstance(ev.get(k), list):
                    ev[k] = [x for x in ev[k] if not (isinstance(x, dict) and x.get("t") == "enter" and x.get("who") == was)]
            if ev:
                raw["ev"] = ev
    made = []
    for c in raw["cast"]:
        r = known(db, S(c.get("real"), 80)) if isinstance(c, dict) and isinstance(c.get("real"), str) else {}
        if not r or r.get("q") not in now or c.get("id") == PC:
            continue                                      # an id of somebody else's card beside this name is put right below
        if r["q"] in have:                                # they have a card already: the extra is them
            put(c, have[r["q"]])
            continue
        if r["q"] in asked:
            put(c, asked[r["q"]])
            continue
        l = life(_kept("claims", r["q"]) or {})
        aid = K.slug(r.get("en"))[:28].strip("_")
        if not l.get("sex") or not re.match(r"^[a-z][a-z0-9_]{2,30}$", aid) or aid in tc.save.actors or (Path(db) / "Actors" / aid).exists():
            continue                                      # an emptied folder = the author removed them: they stay away
        row = {"t": "promote", "id": aid, "name": r["n"][:80], "role": S(r.get("o") or r.get("was") or r.get("field"), 80), "sex": l["sex"], "real": True}
        if l.get("born"):
            row["age"] = age_on(l["born"], today(db))
        ev["always"] = (ev.get("always") if isinstance(ev.get("always"), list) else []) + [row]
        put(c, aid)
        asked[r["q"]] = aid
        made.append(aid)
    if made:
        raw["ev"] = ev
    return made


def person_line(db, aid) -> str:
    if not (read(Path(db) / "Actors" / str(aid) / "identity.json", None) or {}).get("real_ask") or canon(db, aid):
        return ""
    return "คนจริงในประวัติศาสตร์ การ์ดกำลังเตรียม: เขียนเฉพาะที่แน่ใจว่าจริง ณ วันนี้ อย่าแต่งนิสัยหรือประวัติเพิ่ม"


# ── play ──────────────────────────────────────────────────────────────────────
def known(db, name: str) -> dict:
    """The register's row for a name the story used ({} = nobody it knows)."""
    n = _flat(name)
    if len(n) < 4:
        return {}
    d = load(db)
    hits = {r["q"]: r for r in (d.get("offices") or []) + (d.get("people") or []) if n in (_flat(r["n"]), _flat(r["en"]))}
    return next(iter(hits.values())) if len(hits) == 1 else {}


def is_real(db, ev: dict) -> bool:
    return enabled(db) and not ev.get("crowd") and bool(ev.get("name")) and (ev.get("real") is True or bool(known(db, ev["name"])))


def bare(save, aid: str, ev: dict, place: str, turn: int) -> dict:
    """The card of a real person on the turn they are met: what the story said and nothing drawn. The rest comes from the records."""
    from .routine import settle
    nm = S(ev["name"], 80)
    c = {"schema": "v2.0", "id": aid, "name": nm, "short": nm.split()[0], "role": S(ev.get("role"), 120), "sex": ev.get("sex"), "race": "human", "src": "canon", "tier": "support", "turn": int(turn), "real_ask": True}
    if str(ev.get("age") or "").isdigit():
        c["age"] = int(ev["age"])
    pre = {k.rsplit("/", 1)[-1]: v for k, v in (waiting(save.db, nm) or {}).get("files", {}).items()}
    for k, v in (pre.get("identity.json") or {}).items():        # prepared ahead of an event: known from the first line
        if k not in ("id", "name", "short") and v not in (None, ""):
            c.setdefault(k, v) if k in ("age", "sex") else c.update({k: v}) if k in ("about", "alias") else None
    h = place if "sleep" in ((save.places.get(place) or {}).get("can") or []) else settle(save, aid, place)
    if h:
        c["home"] = h
    more = {k: {"schema": "v2.0", **pre[k]} for k in ("looks.json", "persona.json", "speech.json", "goals.json") if pre.get(k)}
    return {"identity.json": {k: v for k, v in c.items() if v not in (None, "")}, **more} if more else \
        {"identity.json": {k: v for k, v in c.items() if v not in (None, "")}, **({"looks.json": {"schema": "v2.0", "signature": [S(ev["signature"], 60)]}} if ev.get("signature") else {})}


FOLK = ("hair", "eyes", "skin", "dress", "male", "female")


def townsfolk(save, place, key: str, files: dict, named=False) -> dict:
    """A person drawn by the dice in a story of real history looks like the people of that country and that time. Which of them, the
    dice still say; hair, eyes, skin, dress and an invented name come from the register's short lists."""
    F_ = load(save.db).get("folk") or {}
    if not F_ or not enabled(save.db):
        return files
    from . import atlas, npcgen as NG
    names = [str((save.places.get(p) or {}).get("name") or "") for p in atlas.chain(save, place)] if place else []
    f = next((F_[c] for n in names for c in F_ if _flat(c) == _flat(n)), None) or next(iter(F_.values()))
    d = NG._D(save.seed(), key)
    pick = lambda k: f[k][int(d.u("folk", k) * len(f[k]))] if f.get(k) else None
    lk, i = files.get("looks.json") or {}, files.get("identity.json") or {}
    if pick("hair") and isinstance(lk.get("hair"), dict):
        lk["hair"]["color"] = pick("hair")
    if pick("eyes"):
        lk["eyes"] = {"l": {"color": pick("eyes")}, "r": {"color": pick("eyes")}}
    if pick("skin"):
        lk["skin"] = pick("skin")
    odd = {x.get("th") for x in ((NG.rules(save.db)["signatures"].get("odd") or {}).get("items") or [])}
    sig = [s for s in lk.get("signature") or [] if s not in odd]
    if lk:
        lk["signature"] = [*sig[:2], *([pick("dress")] if pick("dress") else [])]
    pool = f.get(i.get("sex") if i.get("sex") in ("male", "female") else "male") or []
    taken, at = {c.get("name") for c in save.actors.values()}, int(d.u("folk", "name") * len(pool))
    new = next((n for n in pool[at:] + pool[:at] if n not in taken), None)
    if new and not named:
        i["name"] = i["short"] = new
    return files


AHEAD, AHEAD_DAYS, AHEAD_MAX = ("_Durable", "wingman", "history_ahead.json"), 14, 3
_flat = lambda s: re.sub(r"[\s.\-]+", "", str(s or "")).casefold()


def waiting(db, name) -> dict:
    """The card kept ready for somebody of a coming event ({} = none). It is no actor of the save until they are met."""
    n = _flat(name)
    rows = (read(Path(db).joinpath(*AHEAD), None) or {}).get("people") or {}
    hit = [r["card"] for k, r in rows.items() if r.get("card") and str(r.get("as_of")) <= today(db) and n and n in (_flat(k), _flat(r["card"].get("page")))]
    return hit[0] if len(hit) == 1 else {}


def soon(db) -> list:
    """Names in the events near the story within the next days, without a card and not tried yet: at most a few at a time."""
    from . import worldline as WL
    from .wingman.registry import now_of
    doc = WL.load(db)
    if not doc or doc.get("asleep"):
        return []
    day, out = now_of(db) // 1440, []
    had = set((read(Path(db).joinpath(*AHEAD), None) or {}).get("people") or {})
    have = {_flat(w["name"]) for w in _who(db)} | {_flat(canon(db, w["id"]).get("page")) for w in _who(db)}
    for e in doc["events"]:
        at = WL.due_day(db, e)
        if e.get("status") not in WL.OPEN or not e.get("near") or e.get("reach") == "secret" or at is None or not day <= at <= day + AHEAD_DAYS:
            continue
        for i in [*(e.get("who") or []), *(e.get("doers") or [])]:
            n = WL._by(doc["names"], i)
            if n and n.get("alive") is not False and n["name"] not in had and _flat(n["name"]) not in have and n["name"] not in out:
                out.append(n["name"])
    return out[:AHEAD_MAX]


def get_ready(db, names, llm=None):
    """Their cards, kept beside the save's content. A name that is no recorded person is remembered and not asked again."""
    iso = today(db)
    who = [{"id": f"x{n}", "name": x, "role": "", "about": "", "age": None, "sex": ""} for n, x in enumerate(names)]
    m = match(db, who, iso, llm)
    made = {w["name"]: card(db, w, m[w["id"]], iso, llm) if m[w["id"]].get("real") else {} for w in who}
    _then(db, {"people": [c for c in made.values() if c]}, iso, llm)
    if K.alive(db):
        with _LOCK:
            old = (read(Path(db).joinpath(*AHEAD), None) or {}).get("people") or {}
            write(Path(db).joinpath(*AHEAD), {"people": {**old, **{k: {"card": v, "as_of": iso} for k, v in made.items()}}})


def note(host, tc):
    """End of a turn: a state the planner says the register lacks is queued · who of the register the prose gave words or deeds to is
    noted as written for this story, never as a source."""
    db = tc.save.db
    if not load(db) or not enabled(db):
        return
    raw = getattr(tc, "auditor_raw", None)
    if isinstance(raw, dict) and isinstance(raw.get("look_up"), list):
        want(db, raw["look_up"][:3])
    off, folk = current(db)
    prose = _flat(tc.narration)
    said = sorted({r["n"] for r in off + folk if len(_flat(r["n"])) >= 4 and _flat(r["n"]) in prose})
    if said:
        host.record({"tag": "v2_real_named", "turn": tc.turn, "names": said, "words": "composed"})


def _met(db) -> list:
    tries = state(db).get("tries") or {}
    return [f.parent.name for f in sorted((Path(db) / "Actors").glob("*/identity.json")) if K.rd(f).get("real_ask") and not canon(db, f.parent.name) and (tries.get(f.parent.name) or 0) < FAILS]


def after_turn(db):
    """Called when a turn has ended: cheap checks, then at most one background job per save."""
    db = Path(db)
    if not enabled(db):
        return
    if (db / ".test_campaign").exists():
        return
    with _LOCK:
        t = _RUN.get(str(db))
        if (t and t.is_alive()) or busy(db) or not (_met(db) or reg_due(db) or soon(db)):
            return
        _RUN[str(db)] = t = threading.Thread(target=play_job, args=(db,), daemon=True, name="history-play")
        t.start()


def play_job(db, llm=None):
    try:
        if reg_due(db):
            refresh(db, llm)
        ids = _met(db)
        if not ids:
            names = soon(db)
            if names:
                get_ready(db, names, llm)
            return
        tries = state(db).get("tries") or {}
        _put_state(db, tries={**tries, **{i: (tries.get(i) or 0) + 1 for i in ids}})      # counted before the call: a crash may not ask for ever
        import web.app as A
        ticket = A.bg_ticket(db)
        ready = {}
        for i in ids:
            c = waiting(db, K.rd(Path(db) / "Actors" / i / "identity.json").get("name"))
            if c:
                ready[i] = {**c, "id": i, "files": {f"Actors/{i}/" + k.rsplit("/", 1)[-1]: {**v, **({"id": i} if k.endswith("identity.json") else {})} for k, v in c["files"].items()}}
        d = prepare(db, ids, llm=llm, world=False, ready=ready)
        if d.get("match") and d.get("invented"):          # the records know nobody like that: an ordinary person from here on
            _guarded(lambda: A.bg_write_guard(db, ticket, lambda: [_plain(db, i) for i in d["invented"]]))
        d["people"] = [p for p in d["people"] if (Path(db) / "Actors" / p["id"] / "identity.json").exists()]
        res = _guarded(lambda: _land_play(db, d, ticket))
        if res and res["applied"]:
            _put_state(db, news=(state(db).get("news") or 0) + len(d["people"]))
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("realfolk.play", e)


def _plain(db, aid):
    fp = Path(db) / "Actors" / aid / "identity.json"
    c = K.rd(fp)
    if c.pop("real_ask", None):
        write(fp, c)


def _land_play(db, d, ticket):
    """Nothing is laid when the turn that brought them was taken back meanwhile."""
    import web.app as A
    return A.bg_write_guard(db, ticket, lambda: _land_now(db, d))


def _land_now(db, d):
    d["people"] = [p for p in d["people"] if K.rd(Path(db) / "Actors" / p["id"] / "identity.json").get("real_ask")]
    ws = _writes(db, d) if d["people"] else []
    return SET.land(db, ws, "wingman") if ws else None


def news(db) -> dict:
    n = state(db).get("news") or 0
    if n:
        _put_state(db, news=0)
    return {"people": n} if n else {}
