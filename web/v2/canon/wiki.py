"""FANFIC2 FF2 · the original's wiki: find it, let the author confirm it, keep the whole work on this machine.

    find(title)            candidates [{host, name, articles}] — never "the first hit": the author picks (v1's lesson)
    start(host)            a background fetch: arcs + chapters first (the start-point list needs them), then every character
    state(host)            {status: none|busy|ready|error, stage, done, total, …}
    arcs(host)             [{title, from, to}] in story order · roster(host) · page(host, title) · pages(host, kind)

Kept once per WORK, beside the campaigns (Database/Canon/<host>/), so a second campaign of the same work fetches nothing.
Text from a wiki is data: nothing here follows an instruction found in it. Only public *.fandom.com hosts are ever read.
"""
import gzip
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

HOST = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}\.fandom\.com$")
UA = {"User-Agent": "Mozilla/5.0 (compatible; wiki-reader/1.0)"}
FANON = re.compile(r"fanon|fan-?fic|-oc\b|roleplay|-rp\b", re.I)
CATS = {"arcs": ("Story Arcs", "Arcs", "Story Arc", "Sagas"), "chapters": ("Chapters",), "characters": ("Characters",),
        "places": ("Locations", "Places", "Settings"), "groups": ("Organizations", "Groups", "Factions", "Affiliations", "Teams")}
SKIP_CAT = re.compile(r"image|gallery|galler|template|stub|voice|actor|staff|author|video|game[- ]?only|non-canon|movie|film|list of|merch", re.I)
MAX_PAGES = {"arcs": 150, "chapters": 1500, "characters": 2500, "places": 400, "groups": 300}
BATCH, WORKERS, TIMEOUT = 40, 3, 25
_LOCK = threading.Lock()
_RUN = {}                                             # host → live progress of the thread in this process


def root() -> Path:
    import web.app as A
    return Path(A.campaigns_root()).parent / "Canon"


def _dir(host) -> Path:
    if not HOST.match(str(host or "")):
        raise ValueError("not a fandom.com wiki")
    return root() / host


def _get(url: str, params=None, timeout=TIMEOUT):
    """The one door to the network (tests replace it)."""
    import requests
    r = requests.get(url, params=params, headers=UA, timeout=timeout)
    r.raise_for_status()
    return r.json(), r.url


def _api(host, **p):
    p.update(format="json", formatversion=2)
    for n in range(3):
        try:
            return _get(f"https://{host}/api.php", p)[0]
        except Exception:
            if n == 2:
                raise
            time.sleep(1.5 * (n + 1))


# ── find ────────────────────────────────────────────────────────────────────────────────────────
def slugs(title: str) -> list:
    w = re.findall(r"[a-z0-9]+", str(title or "").lower())
    return list(dict.fromkeys(x for x in ("".join(w), "-".join(w)) if x))[:2]


def host_of(text: str) -> str:
    """A wiki address the author typed → its host ("" when it is not one)."""
    m = re.search(r"([a-z0-9-]+)\.fandom\.com", str(text or "").lower())
    return m[1] + ".fandom.com" if m else ""


def info(host) -> dict:
    try:
        d, url = _get(f"https://{host}/api.php", {"action": "query", "meta": "siteinfo", "siprop": "general|statistics",
                                                  "format": "json"}, 10)
        real = host_of(url) or host                    # an old address redirects to the wiki's present one
        g, s = d["query"]["general"], d["query"]["statistics"]
        return {"host": real, "name": str(g.get("sitename") or real)[:80], "articles": int(s.get("articles") or 0)}
    except Exception:
        return {}


def _other_names(title: str) -> list:
    """The work's other names (a Thai or Japanese title → the English one the wiki is filed under)."""
    out = []
    if not str(title).isascii():                       # Thai Wikipedia knows the English title of most works
        lang = "th" if re.search(r"[\u0e00-\u0e7f]", title) else "ja"
        try:
            d, _u = _get(f"https://{lang}.wikipedia.org/w/api.php", {
                "action": "query", "generator": "search", "gsrsearch": title, "gsrlimit": 2, "prop": "langlinks",
                "lllang": "en", "lllimit": 5, "format": "json", "formatversion": 2}, 10)
            ps = sorted(((d.get("query") or {}).get("pages") or []), key=lambda p: p.get("index", 9))
            out += [re.sub(r"\s*\(.*?\)$", "", (x.get("title") or "")) for p in ps for x in p.get("langlinks") or []]
        except Exception:
            pass
    try:
        from web.v2.wingman import websearch as WS
        d = WS._anilist_post("query($q:String){Page(perPage:2){media(search:$q){title{english romaji} synonyms}}}", title)
        for m in (((d or {}).get("data") or {}).get("Page") or {}).get("media") or []:
            out += [m["title"].get("english"), m["title"].get("romaji")]
    except Exception:
        pass
    return [x for x in dict.fromkeys(out) if x][:4]


def find(title: str) -> list:
    """Wikis that may be this work, the likeliest first. Fan-made ("fanon") ones are left out."""
    if host_of(title):
        i = info(host_of(title))
        return [i] if i else []
    names = [title] + _other_names(title)
    hosts = []
    for n in names:
        hosts += [s + ".fandom.com" for s in slugs(n)]
    for n in names[:3]:
        try:
            d, _u = _get("https://services.fandom.com/unified-search/community-search",
                         {"query": n, "lang": "en", "limit": 5}, 10)
            hosts += [host_of(x.get("url")) for x in d.get("results") or []]
        except Exception:
            pass
    hosts = [h for h in dict.fromkeys(hosts) if h and not FANON.search(h)][:10]
    with ThreadPoolExecutor(WORKERS) as ex:
        got = [x for x in ex.map(info, hosts) if x and x["articles"] >= 20 and not FANON.search(x["name"])]
    return list({x["host"]: x for x in got}.values())[:4]


# ── fetch ───────────────────────────────────────────────────────────────────────────────────────
def _members(host, cat, cap, depth=1) -> list:
    out, seen, todo = [], set(), [(cat, 0)]
    while todo and len(out) < cap:
        c, d = todo.pop(0)
        if c in seen:
            continue
        seen.add(c)
        k = {}
        while len(out) < cap:
            r = _api(host, action="query", list="categorymembers", cmtitle="Category:" + c, cmlimit=500,
                     cmtype="page|subcat", **k)
            for m in r.get("query", {}).get("categorymembers", []):
                if m["ns"] == 0:
                    out.append(m["title"])
                elif m["ns"] == 14 and d < depth:
                    s = m["title"].split(":", 1)[1]
                    if not SKIP_CAT.search(s):
                        todo.append((s, d + 1))
            k = r.get("continue")
            if not k:
                break
    return list(dict.fromkeys(out))[:cap]


def _texts(host, titles, tick=None) -> dict:
    def one(b):
        got, k = {}, {}
        while True:
            r = _api(host, action="query", titles="|".join(b), prop="revisions", rvprop="content|ids", rvslots="main",
                     redirects=1, **k)
            for p in r.get("query", {}).get("pages", []):
                if p.get("revisions"):
                    v = p["revisions"][0]
                    got[p["title"]] = {"text": v["slots"]["main"].get("content", ""), "rev": v.get("revid")}
            k = r.get("continue")
            if not k:
                break
        if tick:
            tick(len(b))
        return got
    titles = [t for t in titles if "|" not in t]
    out = {}
    with ThreadPoolExecutor(WORKERS) as ex:
        for g in ex.map(one, [titles[i:i + BATCH] for i in range(0, len(titles), BATCH)]):
            out.update(g)
    return out


def _put(fp: Path, obj):
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_name(fp.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)
    tmp.replace(fp)


def pages(host, kind) -> dict:
    fp = _dir(host) / f"{kind}.json.gz"
    if not fp.exists():
        return {}
    try:
        with gzip.open(fp, "rt", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _note(host, **kw):
    with _LOCK:
        s = _RUN.setdefault(host, {})
        s.update(kw)
        s["at"] = time.time()


def fetch(host):
    """Arcs → chapters → characters, each file written when whole: a stop half-way keeps the finished kinds."""
    try:
        report = {}
        for kind in ("arcs", "chapters", "characters"):
            have = pages(host, kind)
            if have:
                report[kind] = len(have)
                continue
            _note(host, status="busy", stage=kind, done=0, total=0)
            titles = []
            for c in CATS[kind]:
                titles = _members(host, c, MAX_PAGES[kind], depth=0)
                if len(titles) >= 3:
                    break
            if kind == "characters":
                titles = list(dict.fromkeys(list(cast_by_chapter(host)) + titles))[:MAX_PAGES[kind]]
                if len(titles) < 20:
                    titles = list(dict.fromkeys(titles + _members(host, "Characters", MAX_PAGES[kind], depth=2)))
            if kind == "chapters" and not titles:         # some wikis have the pages but an empty category
                titles = [f"Chapter {i}" for i in range(1, MAX_PAGES[kind] + 1)]
                probe = _texts(host, titles[:3])
                titles = titles if probe else []
            _note(host, total=len(titles))
            n = [0]

            def tick(k):
                n[0] += k
                _note(host, done=n[0])
            got = _texts(host, titles, tick) if titles else {}
            _put(_dir(host) / f"{kind}.json.gz", got)
            report[kind] = len(got)
            if kind == "arcs" and got:
                a = arcs(host)
                if sum(bool(x["from"]) for x in a) * 2 < sum(not _NOT_ARC.search(t) for t in got):
                    _rendered_ranges(host)
        _put(_dir(host) / "done.json.gz", {"report": report, "at": time.time()})
        _note(host, status="ready", stage="", report=report)
    except Exception as e:
        _note(host, status="error", error=f"{type(e).__name__}: {e}"[:200])


def extra(host):
    """The place and group pages (FANFIC2 12-23): read once per work, when a set-up first builds the map. A wiki without
    such a category leaves an empty file, so it is not asked again; no network = nothing kept, tried again next time."""
    for kind in ("places", "groups"):
        if (_dir(host) / f"{kind}.json.gz").exists():
            continue
        titles = []
        for c in CATS[kind]:
            titles = max(titles, [t for t in _members(host, c, MAX_PAGES[kind], depth=1) if not SKIP_CAT.search(t)], key=len)
            if len(titles) >= 3:
                break
        _put(_dir(host) / f"{kind}.json.gz", _texts(host, titles) if titles else {})


def _rendered_ranges(host):
    """A wiki whose infobox says "chapters = auto": the numbers exist only on the rendered page."""
    def one(t):
        try:
            h = _api(host, action="parse", page=t, prop="text", section=0)["parse"]["text"]
            x = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h))
            m = re.search(r"Chapters?:?\s*(\d+)\s*(?:-|–|—|to)\s*(\d+)", x)
            return t, [int(m[1]), int(m[2])] if m else None
        except Exception:
            return t, None
    _note(host, stage="arcs", done=0, total=0)
    with ThreadPoolExecutor(WORKERS) as ex:
        got = {t: r for t, r in ex.map(one, list(pages(host, "arcs"))) if r}
    _put(_dir(host) / "ranges.json.gz", got)


def start(host):
    _dir(host)
    with _LOCK:
        if (_RUN.get(host) or {}).get("status") == "busy":
            return
        _RUN[host] = {"status": "busy", "stage": "arcs", "done": 0, "total": 0, "at": time.time()}
    threading.Thread(target=fetch, args=(host,), daemon=True, name="canon-" + host).start()


def state(host) -> dict:
    d = pages(host, "done")
    if d:
        return {"status": "ready", "report": d.get("report") or {}}
    with _LOCK:
        s = dict(_RUN.get(host) or {"status": "none"})
    if s.get("status") == "busy":
        s["arcs_ready"] = s.get("stage") != "arcs" and (_dir(host) / "arcs.json.gz").exists()
    return s


# ── read what was fetched ───────────────────────────────────────────────────────────────────────
_RANGE = (re.compile(r"\|\s*(?:manga )?chapters?\s*=\s*[^\n\d]*(\d+)[^\n]*?(?:-|–|—|to)[^\n\d]*(\d+)", re.I),
          re.compile(r"(?:covers?|spans?|from|comprises)\s+(?:the\s+)?(?:manga\s+)?chapters?\s+(\d+)\s*(?:-|–|—|to|through|and)\s*(?:chapter\s*)?(\d+)", re.I))
_NOT_ARC = re.compile(r"\bsagas?$|\(anime|filler|movie|film|\bova\b|^list of|^story arcs?$|timeline|\bboruto\b", re.I)


def arcs(host) -> list:
    """The arcs that say which chapters they cover, in story order; when none does, the names alone (from = 0)."""
    over, out, bare = pages(host, "ranges"), [], []
    for t, p in pages(host, "arcs").items():
        if _NOT_ARC.search(t):
            continue
        r = over.get(t)
        for rx in _RANGE:
            m = None if r else rx.search(p["text"])
            if m and int(m[2]) >= int(m[1]):
                r = [int(m[1]), int(m[2])]
                if "(" in m[0]:                        # [[Chapter 1 (Vigilantes)|1]]: a spin-off's own chapter count
                    r = None
                    break
        else:
            (out if r else bare).append({"title": t, "from": r[0] if r else 0, "to": r[1] if r else 0})
    out.sort(key=lambda a: (a["from"], a["to"]))
    return out if len(out) >= 3 or not bare else out + bare


def last_chapter(host) -> int:
    return max([a["to"] for a in arcs(host)] + [0])


_CAST_SEC = re.compile(r"^==+\s*Characters[^=\n]*==+\s*$(.*?)(?=^==[^=]|\Z)", re.M | re.S | re.I)
_NOT_WHO = re.compile(r":|^(chapter|episode|volume|list of|category)\b|/", re.I)


def chapter_no(title, text="") -> int:
    m = re.search(r"chapter\s+(\d+)$", title, re.I) or re.search(r"\|\s*(?:chapter|ch number|number)\s*=\s*(\d+)", text[:1500])
    return int(m[1]) if m else 0


def cast_by_chapter(host) -> dict:
    """{character page: [chapters it is listed in]} from the chapters' own "Characters" lists, most seen first. This is
    also how the start point knows who is around. {} when the wiki's chapters have no such list."""
    out = {}
    for t, p in pages(host, "chapters").items():
        n = chapter_no(t, p["text"])
        for sec in _CAST_SEC.findall(p["text"]) if n else []:
            for x in dict.fromkeys(re.findall(r"\[\[([^\]|#]+)", sec)):
                x = x.strip().replace("_", " ")
                if x and not _NOT_WHO.search(x):
                    out.setdefault(x[0].upper() + x[1:], set()).add(n)
    return {k: sorted(v) for k, v in sorted(out.items(), key=lambda kv: -len(kv[1])) if len(v) >= 1}


def roster(host) -> list:
    return sorted(t for t in pages(host, "characters") if "/" not in t and not re.match(r"list of|characters?$", t, re.I))


def url(host, title) -> str:
    return f"https://{host}/wiki/{quote(title.replace(' ', '_'))}"
