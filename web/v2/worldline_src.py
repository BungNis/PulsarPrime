"""WORLDLINE 12-29 — where a real-history worldline comes from: Wikipedia pages, never a model's memory.

    gather(db, ask, start, until) → {"doc": the file's content, "period": [{text, link}], "gaps": [category], "pages": [...], "cut": [...]}

A model names the pages; the code opens them. A model copies dated facts out; the code keeps only those whose quote stands on the page,
and dates them no closer than the quote does. A model ties them into causes; whatever it adds there is marked `inferred`: it may send an
event to be judged, never settle one. One sentence from the author is enough: what is missing is named in `gaps`, not made up.
"""
import re
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from .scene import read, write
from . import worldline as WL

DIR = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Worldline"
DRAFT = ("_Durable", "worldline_draft.json")
CATS = {"ruler": "ผู้ปกครองและคนในตำแหน่ง", "neighbours": "ท่าทีของประเทศเพื่อนบ้าน", "war": "สงคราม", "treaty": "สนธิสัญญา", "money": "เงินตรา",
        "trade": "การค้าและเทคโนโลยี", "home": "เหตุการณ์ในประเทศ", "world": "ข่าวใหญ่ของโลก"}
PAGES_MAX, PAGE_KEEP, EVENTS_MAX = 20, 13000, 60
MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december")


def _prompt(n):
    return (DIR / f"{n}.txt").read_text(encoding="utf-8").strip()


def _flat(s) -> str:
    s = re.sub(r"[‐-―−]", "-", str(s or "")).replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", s).strip().lower()


def dated(iso: str, quote: str, title: str) -> str:
    """The date as far as the page's own words carry it: day → month → year → '' (the year is neither in the quote nor in the title)."""
    m = re.fullmatch(r"(\d{3,4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", str(iso or "").strip())
    q = _flat(quote)
    if not m or not WL._ends(iso) or not (re.search(rf"\b{m[1]}\b", q) or re.search(rf"\b{m[1]}\b", str(title))):
        return ""
    y = m[1].zfill(4)
    if not m[2]:
        return y
    name = MONTHS[int(m[2]) - 1]
    if not (re.search(rf"\b{name}\b|\b{name[:3]}\b", q)):
        return y
    if not m[3] or not re.search(rf"(?<!\d){int(m[3])}(?:st|nd|rd|th)?(?!\d)", re.sub(rf"\b{m[1]}\b", " ", q)):
        return f"{y}-{int(m[2]):02d}"
    return f"{y}-{int(m[2]):02d}-{int(m[3]):02d}"


def relevant(text: str, title: str, y0: int, y1: int) -> str:
    """The parts of a long page that speak of the span (a page about one year is taken from its top)."""
    if len(text) <= PAGE_KEEP or re.match(r"\d{4}\b", title):
        return text[:PAGE_KEEP]
    years, rows, out, n = re.compile("|".join(str(y) for y in range(y0, y1 + 1))), text.splitlines(), [], 0
    for i, r in enumerate(rows):
        if i < 3 or years.search(r):
            if n + len(r) > PAGE_KEEP:
                break
            out.append(r)
            n += len(r)
    return "\n".join(out)


def _fetch(title: str):
    from .wingman import websearch as WS
    r = WS.safe_fetch("https://en.wikipedia.org/wiki/" + re.sub(r"\s+", "_", title.strip()), max_chars=250_000)
    return {"title": title, "url": r["url"], "text": r["text"]} if r.get("ok") else None


def _search(q: str) -> list:
    """English article titles for a query, best first."""
    from .wingman import websearch as WS
    return [str(x.get("title") or "").replace("Wikipedia: ", "", 1) for x in WS.wiki_search(q, langs=("en",), limit=2)]


def _draft(db) -> str:
    out = []
    for n in ("world_setting.md", "character_setting.md"):
        try:
            out.append((Path(db) / "PP_Page" / n).read_text(encoding="utf-8")[:2500])
        except OSError:
            pass
    pc = read(Path(db) / "Actors" / "pc" / "identity.json", {}) or {}
    out.append(" · ".join(str(pc.get(k)) for k in ("name", "role", "about", "occupation") if pc.get(k))[:600])
    return "\n".join(x for x in out if x)


def gather(db, ask, start: str, until: str, *, focus: str = "", fetch=_fetch, search=_search, known=(), workers: int = 4) -> dict:
    """`ask(messages)` → JSON dict | None. `known` = what the file already holds (an extension never brings it twice)."""
    m = read(Path(db) / "Meta.json", {}) or {}
    lang, y0, y1 = m.get("narration_lang") or "Thai", int(start[:4]), int(until[:4])
    span = f"{start} to {until}"
    p = ask([{"role": "system", "content": _prompt("pages")}, {"role": "user", "content": "\n".join([
        f"[SPAN] {span}", "[WORLD] " + " · ".join(str(m.get(k)) for k in ("genre", "era", "tone") if m.get(k)), "[STORY]\n" + (_draft(db) or "-"),
        "[FOCUS] " + (focus or "-"), "Write the JSON only."])}])
    p = p if isinstance(p, dict) else {}
    country = [str(c) for c in p.get("country") or [] if isinstance(c, str) and c.strip()][:2] if isinstance(p.get("country"), list) else []
    want = [f"{y} in {c}" for y in range(y0, y1 + 1) for c in country] + [str(x["title"]) for x in p.get("pages") or [] if isinstance(x, dict) and isinstance(x.get("title"), str) and x["title"].strip()] \
        if isinstance(p.get("pages"), list) else [f"{y} in {c}" for y in range(y0, y1 + 1) for c in country]
    # what a model forgets to name is what matters most here (first try, Siam: not a word of the convention of February 1904): looked for by year
    qs = [f"{c} {k} {y}" for c in country[:1] for y in range(y0, y1 + 1) for k in ("treaty convention",)] + [f"{c} {k} {y0}" for c in country[:1] for k in ("border dispute", "currency", "foreign relations")]
    with ThreadPoolExecutor(6) as ex:
        found = [t for ts in ex.map(search, qs[:14]) for t in ts if t and not re.match(r"(?:List|Lists|Outline|Index) of|Unequal treat", t)]
    found = list(dict.fromkeys(found))[:6]
    lead = len(country) * (y1 - y0 + 1) + 9
    want = list(dict.fromkeys(want[:lead] + found + want[lead:]))
    with ThreadPoolExecutor(6) as ex:
        got = [x for x in ex.map(fetch, want[:PAGES_MAX * 2]) if x and x["text"].strip()]
    pages = list({x["text"][:400]: x for x in got}.values())[:PAGES_MAX]      # two titles that lead to one article
    cut = []

    def one(pg):
        body = relevant(pg["text"], pg["title"], y0, y1)
        r = ask([{"role": "system", "content": _prompt("extract")}, {"role": "user", "content": "\n".join([
            f"[LANG] {lang}", f"[SPAN] {span}", f"[COUNTRY] {' / '.join(country) or '-'}", f"[PAGE] {pg['title']}", body, "[END OF PAGE] Write the JSON only."])}])
        return pg, _flat(body), r if isinstance(r, dict) else {}
    with ThreadPoolExecutor(workers) as ex:
        read_ = list(ex.map(one, pages))
    events, period, lo, hi = [], [], WL._ends(start), WL._ends(until)
    for pg, flat, r in read_:
        for x in r.get("events") or [] if isinstance(r.get("events"), list) else []:
            if not isinstance(x, dict) or not WL._txt(x.get("what")):
                continue
            q = str(x.get("quote") or "")
            if len(_flat(q)) < 25 or _flat(q) not in flat:
                cut.append({"why": "quote not on the page", "what": WL._txt(x.get("what")), "page": pg["title"]})
                continue
            d = dated(x.get("date"), q, pg["title"])
            e = WL._ends(d) if d else None
            if not e or e[1] < lo[0] or e[0] > hi[1]:
                cut.append({"why": "date not in the quote or outside the span", "what": WL._txt(x.get("what")), "page": pg["title"], "date": x.get("date")})
                continue
            events.append({"when": {"from": d, "to": d, "precision": {4: "year", 7: "month"}.get(len(d), "day")}, "what": WL._txt(x["what"]), "where": WL._txt(x.get("where"), 60),
                           "who": [str(w)[:60] for w in x.get("doers") or [] if isinstance(w, str)][:4] if isinstance(x.get("doers"), list) else [], "near": x.get("near") is True,
                           "reach": "secret" if x.get("reach") == "secret" else "public", "cat": x["cat"] if isinstance(x.get("cat"), str) and x["cat"] in CATS else "world",
                           "src": {"kind": "recorded", "link": pg["url"], "quote": q[:300]}})
        for x in r.get("period") or [] if isinstance(r.get("period"), list) else []:
            if isinstance(x, dict) and any(y > y0 for y in years(x.get("text"))):
                continue                                   # it speaks of a year still to come
            if isinstance(x, dict) and WL._txt(x.get("text")) and len(_flat(x.get("quote"))) >= 15 and _flat(x["quote"]) in flat:
                period.append({"text": WL._txt(x["text"]), "link": pg["url"], "quote": str(x["quote"])[:300]})
    events.sort(key=lambda e: (e["when"]["to"], not e["near"]))
    seen, keep = {re.sub(r"\s+", "", k.split(" · ", 1)[-1]) for k in known}, []
    for e in events:
        k = re.sub(r"\s+", "", e["what"])
        if k not in seen:
            seen.add(k)
            keep.append(e)
    if len(keep) > EVENTS_MAX:                             # the PC's own country first, then the exactly dated
        keep = sorted(sorted(keep, key=lambda e: (not e["near"], -len(e["when"]["to"])))[:EVENTS_MAX], key=lambda e: e["when"]["to"])
    for i, e in enumerate(keep):
        e["id"] = f"e{i + 1}"
    period = period[:12]
    period = true_to_quote(ask, keep, period, lang, cut, y0)
    doc = link(ask, keep, lang, start, until, known)
    have = {e["cat"] for e in doc["events"]} | ({"money"} if any(re.search(r"baht|tical|att|money|currency|เงิน|บาท|อัฐ", x["text"] + x["quote"], re.I) for x in period) else set())
    return {"doc": doc, "period": period, "gaps": [c for c in CATS if c not in have], "pages": [{"title": x["title"], "url": x["url"]} for x in pages], "cut": cut}


def years(text) -> set:
    """The years a text names, in our era (2448 of the Buddhist one = 1905)."""
    return {y - 543 if y >= 2300 else y for y in map(int, re.findall(r"(?<!\d)(1\d{3}|2[0-6]\d{2})(?!\d)", str(text or "")))}


def true_to_quote(ask, events: list, period: list, lang: str, cut: list, y0: int = 9999) -> list:
    """The quote is the page's; the sentence made of it is a model's (live: one prince's name put for another's). Read once more beside the quote.
    An event keeps its place and gets the better sentence. A period fact goes into every turn, so one nobody checked stays out → the period list."""
    rows = [(e["id"], e, e["src"]["quote"], e["what"]) for e in events] + [(f"p{i + 1}", x, x["quote"], x["text"]) for i, x in enumerate(period)]
    if not rows:
        return []
    r = ask([{"role": "system", "content": _prompt("check")}, {"role": "user", "content": "\n".join([f"[LANG] {lang}"] + [
        f"{i} · {str(o.get('link') or o['src']['link']).rsplit('/', 1)[-1].replace('_', ' ')}" + (f"\n  D: {o['when']['to']}" if i[0] == "e" else "") + f"\n  Q: {q}\n  T: {t}" for i, o, q, t in rows] + ["Write the JSON only."])}])
    fix = {x["id"]: WL._txt(x.get("text")) for x in r["fix"] if isinstance(x, dict) and isinstance(x.get("id"), str)} if isinstance(r, dict) and isinstance(r.get("fix"), list) else None
    ok = {i for i in r.get("ok") or [] if isinstance(i, str)} if isinstance(r, dict) and isinstance(r.get("ok"), list) else set()
    out = []
    for i, o, q, t in rows:
        new = (fix or {}).get(i, t)
        if i[0] == "e":
            o["what"] = new or t
            if any(y > int(o["when"]["to"][:4]) for y in years(o["what"])):      # live: the war's first day in the paper, with the day it would end
                cut.append({"why": "tells of a later year", "what": o["what"], "page": o["src"]["link"].rsplit("/", 1)[-1]})
                events.remove(o)
            continue
        if fix is None or i not in fix and i not in ok or not new or years(new) - years(q) or any(y > y0 for y in years(new)):      # nor may it tell the narrator of a year to come
            cut.append({"why": "the page does not say so", "what": t, "page": o["link"].rsplit("/", 1)[-1]})
            continue
        out.append(dict(o, text=new))
    return out


def link(ask, events: list, lang: str, start: str, until: str, there=()) -> dict:
    """Causes over the dated facts. Every id is checked; with no usable answer the events stand alone and each is judged on its day."""
    doc = {"base": "earth", "until": until, "diverged": "", "asleep": False, "last": 0, "forces": [], "standing": [], "names": [], "events": [], "deeds": [], "mail": []}
    r = ask([{"role": "system", "content": _prompt("link")}, {"role": "user", "content": "\n".join([f"[LANG] {lang}", f"[START] {start}"] + (["[THERE] (laid before, not yours to change)"] + [f"- {t}" for t in list(there)[-30:]] if there else []) + ["[EVENTS]"] + [
        f"{e['id']} · {e['when']['to']} · {e['what']} · {', '.join(e['who']) or '-'}" for e in events] + ["Write the JSON only."])}]) if events else None
    r = r if isinstance(r, dict) else {}
    rows = lambda k: [x for x in r.get(k) or [] if isinstance(x, dict)] if isinstance(r.get(k), list) else []
    good = lambda i, p: isinstance(i, str) and re.fullmatch(p + r"[a-z0-9_]{1,40}", i)
    for x in rows("standing")[:24]:
        if good(x.get("id"), "s_") and WL._txt(x.get("text")) and not WL._any(doc, x["id"]):
            doc["standing"].append({"id": x["id"], "text": WL._txt(x["text"]), "on": x["on"] if isinstance(x.get("on"), bool) else None, "by": "start"})
    st = {s["id"] for s in doc["standing"]}
    for x in rows("forces")[:10]:
        if good(x.get("id"), "f_") and WL._txt(x.get("who")) and not WL._any(doc, x["id"]):
            doc["forces"].append({"id": x["id"], "who": WL._txt(x["who"], 60), "wants": WL._txt(x.get("wants"), 160), "means": [i for i in x.get("means") or [] if isinstance(i, str) and i in st] if isinstance(x.get("means"), list) else [],
                                  "limits": [], "state": "active"})
    for x in rows("names")[:30]:
        if good(x.get("id"), "n_") and WL._txt(x.get("name")) and not WL._any(doc, x["id"]):
            doc["names"].append({"id": x["id"], "name": WL._txt(x["name"], 60), "alive": x["alive"] if isinstance(x.get("alive"), bool) else None})
    ids, tie = {e["id"]: e for e in events}, {x["id"]: x for x in rows("events") if isinstance(x.get("id"), str)}
    drop = {i for i in r.get("drop") or [] if isinstance(i, str)} if isinstance(r.get("drop"), list) else set()
    drop = drop if len(drop) <= len(events) // 2 else set()
    who = {f["id"] for f in doc["forces"]} | {n["id"] for n in doc["names"]}
    pick = lambda x, k, ok: [i for i in x.get(k) or [] if isinstance(i, str) and i in ok] if isinstance(x.get(k), list) else []
    for e in events:
        if e["id"] in drop:
            continue
        x = tie.get(e["id"]) or {}
        prior = {i for i, o in ids.items() if i not in drop and i != e["id"] and o["when"]["to"][:len(e["when"]["to"])] <= e["when"]["to"] and (o["when"]["to"], int(i[1:])) < (e["when"]["to"], int(e["id"][1:]))}
        same, sets = False, []
        for s in x.get("sets") or [] if isinstance(x.get("sets"), list) else []:
            if isinstance(s, dict) and isinstance(s.get("id"), str) and s["id"] in st and isinstance(s.get("on"), bool):
                first = s.get("same") is True and not same
                same = same or first
                sets.append({"id": s["id"], "on": s["on"], **({} if first else {"inferred": True})})
        needs = [{"id": n["id"], "on": n.get("on") is not False, "inferred": True} for n in x.get("needs") or [] if isinstance(n, dict) and isinstance(n.get("id"), str) and n["id"] in st] if isinstance(x.get("needs"), list) else []
        needs = [n for n in needs if not any(s["id"] == n["id"] and s["on"] == n["on"] for s in sets)]      # it cannot rest on its own outcome
        doc["events"].append({**{k: e[k] for k in ("id", "when", "what", "where", "near", "reach", "cat", "src")}, "by": x["by"] if isinstance(x.get("by"), str) and x["by"] in who else "",
                              "doers": pick(x, "doers", who), "after": pick(x, "after", prior), "needs": needs, "sets": sets, "status": "plan"})
    _true_to_itself(doc)
    return doc


def _true_to_itself(doc: dict):
    """What happened did happen: walk the real course once, and a need the real course itself breaks was tied wrong (its sense turned round, live) → out."""
    now = {s["id"]: s["on"] for s in doc["standing"]}
    rows = sorted(doc["events"], key=lambda e: (WL._ends(e["when"]["to"]) or (date.max, date.max))[1])
    for n, e in enumerate(rows):
        end = (WL._ends(e["when"]["to"]) or (date.max, date.max))[1]
        loose = {s["id"] for o in rows if o is not e and (WL._ends(o["when"]["to"]) or (date.max, date.max))[1] == end for s in o["sets"]}   # the same day or only the same year: the order is not known
        e["needs"] = [x for x in e["needs"] if x["id"] in loose or now.get(x["id"]) is None or now[x["id"]] == x["on"]]
        for s in e["sets"]:
            now[s["id"]] = s["on"]


# ── the draft the author looks at, and laying it down ──────────────────────────────────────────
def summary(got: dict) -> dict:
    """What fits on one card."""
    ev = got["doc"]["events"]
    return {"events": len(ev), "near": sum(e["near"] for e in ev), "from": ev[0]["when"]["to"] if ev else "", "to": ev[-1]["when"]["to"] if ev else "",
            "gaps": [CATS[c] for c in got["gaps"]], "forces": [f"{f['who']}: {f['wants']}" for f in got["doc"]["forces"]], "period": [x["text"] for x in got["period"]],
            "rows": [{"id": e["id"], "when": WL.when_words(e), "what": e["what"], "near": e["near"], "link": e["src"]["link"], "quote": e["src"].get("quote") or ""} for e in ev]}


OFFER = ("_Durable", "worldline_offer.json")               # {"focus"} the Wingman's offer · {"off": true} the author said no


def offer(db) -> dict | None:
    d = read(Path(db).joinpath(*OFFER), None)
    return d if isinstance(d, dict) else None


def put_offer(db, o: dict):
    write(Path(db).joinpath(*OFFER), o)


def put_draft(db, got: dict):
    write(Path(db).joinpath(*DRAFT), dict(got, key=uuid.uuid4().hex[:12]))          # the author's yes names the draft they saw


def draft(db) -> dict | None:
    d = read(Path(db).joinpath(*DRAFT), None)
    return d if isinstance(d, dict) and isinstance(d.get("doc"), dict) else None


def more(save, ask, now_min: int, years: int = 3, **kw) -> dict | None:
    """The next stretch for a story that has nearly played out what was laid: found, not yet written (lay does that)."""
    from .chronicle import date_of, load as ledger
    doc, now = WL.load(save.db), date_of(save.db, int(now_min) // 1440)
    if not doc or not now:
        return None
    end = WL._ends(doc.get("until"))
    start = max(now, (end[1].isoformat() if end else now))
    focus = " · ".join(p["name"] for p in ledger(save.db)["projects"] if p["state"] not in ("done", "failed"))[:600]
    got = gather(save.db, ask, start, f"{int(start[:4]) + years}-12-31", focus=focus, known=[f"{e['when']['to']} · {e['what']}" for e in doc["events"]], **kw)
    return got if got["doc"]["events"] else None


def past(doc: dict, db, now_min: int):
    """Laid over a story already under way: what real history had settled by now is settled, with no news of it."""
    day = int(now_min) // 1440
    for e in sorted(doc["events"], key=lambda e: (e["when"]["to"], e["id"])):
        d = WL.due_day(db, e)
        if e.get("status") == "plan" and d is not None and d < day:
            if any(a is False for a in [(WL._by(doc["names"], i) or {}).get("alive") for i in e.get("doers") or []]):
                e.update(status="lapsed", day=d)           # somebody dead cannot have done it
                continue
            e.update(status="happened", day=d, result=e["what"], why="ก่อนเริ่มเส้นเวลา")
            WL._set(doc, e.get("sets"), d, e["id"])
    doc["last"] = int(now_min)


def lay(db, got: dict, skip=(), reviewed=True, now_min: int = 0) -> dict:
    with WL._LOCK:
        return _lay(db, got, skip, reviewed, now_min)


def _lay(db, got, skip, reviewed, now_min) -> dict:
    """The draft becomes the file (or joins the one there: ids that are taken get new ones, nothing already decided is touched)."""
    new, doc = got["doc"], WL.load(db)
    skip = set(skip)
    tag = {} if reviewed else {"unread": True}
    ev = [dict(e, **tag) for e in new["events"] if e["id"] not in skip]
    if doc is None:
        doc = {**{k: v for k, v in new.items() if k != "schema"}, "events": ev}
        past(doc, db, now_min)
    else:
        m = {}
        texts = {re.sub(r"\s+", "", s["text"]): s["id"] for s in doc["standing"]} | {re.sub(r"\s+", "", f["who"]): f["id"] for f in doc["forces"]} | {re.sub(r"\s+", "", n["name"]): n["id"] for n in doc["names"]}
        for k, t, p in (("standing", "text", "s"), ("names", "name", "n"), ("forces", "who", "f")):
            for x in new[k]:
                old = texts.get(re.sub(r"\s+", "", x[t]))
                m[x["id"]] = old or (x["id"] if not WL._any(doc, x["id"]) else WL._new_id(doc, p))
                if not old:
                    doc[k].append(dict(x, id=m[x["id"]], **({"means": [m.get(i, i) for i in x["means"]]} if k == "forces" else {})))
        there = {re.sub(r"\s+", "", e["what"]) for e in doc["events"]}
        ev = [e for e in ev if re.sub(r"\s+", "", e["what"]) not in there]
        for e in ev:
            m[e["id"]] = WL._new_id(doc, "e")
            doc["events"].append(dict(e, id=m[e["id"]], by=m.get(e["by"], ""), doers=[m[i] for i in e["doers"]], after=[m[i] for i in e["after"] if i in m],
                                      needs=[dict(n, id=m[n["id"]]) for n in e["needs"]], sets=[dict(s, id=m[s["id"]]) for s in e["sets"]]))
        if any(e.get("status") in ("altered", "stopped") for e in doc["events"]):      # history has parted already: what is added is judged on its day
            for e in ev:
                WL._by(doc["events"], m[e["id"]]).update(touched=True, touched_by=["added after the world had changed"])
        doc["until"] = max(str(doc.get("until") or ""), str(new["until"]))
    WL.put(db, doc)
    if reviewed:                                           # the author said yes: what the time was like goes into the world book, where the narrator reads it
        from .chronicle import date_of
        _book(db, got.get("period") or [], (date_of(db, int(now_min) // 1440) or "")[:7])
    return doc


def _book(db, period: list, as_of: str = ""):
    """Each is dated: it was true then, and what the timeline changes later is not denied by the book. Money, measures, what a place was called: World/lore.json, one entry a fact. One that is there (the author's words) is never touched."""
    from . import lore
    fp = Path(db) / lore.FILE
    try:
        raw = read(fp, {}) if fp.is_file() else {}
    except (OSError, ValueError):
        return
    if not isinstance(raw, dict) or not isinstance(raw.get("entries", {}), dict) or (fp.is_file() and not raw):
        return                                              # a book this cannot read is not a book to write over
    have = raw.setdefault("entries", {})
    said, n = {_flat(re.sub(r"^\[[\d-]+\] ", "", str(e.get("text")))) for e in have.values() if isinstance(e, dict)}, 0
    for x in period:
        if not isinstance(x, dict) or not WL._txt(x.get("text")) or _flat(x["text"]) in said:
            continue
        while f"era_{n + 1}" in have:
            n += 1
        said.add(_flat(x["text"]))
        have[f"era_{n + 1}"] = {"topic": "society", "title": x["text"][:40], "text": (f"[{as_of}] " if as_of else "") + x["text"], "by": "wingman", "core": True}
    raw.setdefault("schema", "v2.0")
    if have:
        write(fp, raw)
