"""FANFIC2 FF1 · which work this is, where in it the save starts, and whether the PC knows the original story.

World/canon/source.json {schema, title, wiki, start_ch, arc, start, pc_knows: "none"|"reader"|"own", pc_knows_note, au: [text]} — written by the author's
card only. An oc campaign, or a fanfic with no file and no title, puts nothing into the prompt.
"""
import json
import re
from pathlib import Path

FILE = "World/canon/source.json"
STATE = ("_Durable", "wingman", "canon.json")   # the steps so far {wiki, wiki_name, no_wiki, found} — not story content
SCHEMA = "v2.0"
AU_MAX = 12
KNOWS = ("none", "reader", "own")          # own = the author's own words, in pc_knows_note

QUESTIONS = {
    "title": {"q": {"th": "แฟนฟิคนี้มาจากเรื่องอะไร", "en": "Which work is this fan fiction of?"}, "options": []},
    "start": {"q": {"th": "เริ่มเล่นช่วงไหนของเรื่อง {title}", "en": "Where in {title} does the story start?"},
              "options": [
                  {"id": "first", "th": "ต้นเรื่อง", "en": "The beginning",
                   "d_th": "เริ่มพร้อมเหตุการณ์แรกของเรื่อง", "d_en": "With the first events of the work"},
                  {"id": "before", "th": "ก่อนเนื้อเรื่องเริ่ม", "en": "Before the story",
                   "d_th": "เหตุการณ์หลักยังไม่เกิดเลย", "d_en": "None of the main events has happened"},
                  {"id": "after", "th": "หลังเรื่องจบ", "en": "After the ending",
                   "d_th": "เหตุการณ์หลักเกิดไปหมดแล้ว", "d_en": "All the main events are in the past"}]},
    "pc_knows": {"q": {"th": "ตัวเอกเคยรู้เนื้อเรื่องต้นฉบับมาก่อนไหม", "en": "Does the player character know the original story?"},
                 "options": [
                     {"id": "none", "th": "ไม่รู้", "en": "No",
                      "d_th": "เป็นคนในโลกนั้น รู้เท่าที่เจอ", "d_en": "A person of that world, knows what they meet"},
                     {"id": "reader", "th": "เคยรู้มาก่อน", "en": "Yes",
                      "d_th": "เช่น ทะลุมิติมา จำเนื้อเรื่องได้", "d_en": "For example, came from outside and remembers it"}]},
}


NO_WIKI = {"th": "ไม่ใช้วิกิ", "en": "No wiki", "d_th": "ไปต่อด้วยความรู้ของโมเดลอย่างเดียว ข้อมูลอาจผิดช่วง",
           "d_en": "Go on with what the model knows; it can be off for this point in time"}


def _read(fp):
    try:
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _s(v, n=200) -> str:
    return " ".join(str(v or "").split())[:n]


def state(db) -> dict:
    return _read(Path(db).joinpath(*STATE))


def state_put(db, **kw):
    from web.engine.storage import _atomic_write_json
    fp = Path(db).joinpath(*STATE)
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, {**state(db), **kw})


def is_fanfic(meta) -> bool:
    return str((meta or {}).get("campaign_type") or "") == "fanfic"


def load(db, meta=None) -> dict:
    """The source of this save ({} for an oc one). The title falls back to what was typed when the save was made."""
    meta = meta if meta is not None else _read(Path(db) / "Meta.json")
    if not is_fanfic(meta):
        return {}
    d = _read(Path(db) / FILE)
    return {"title": _s(d.get("title") or meta.get("source"), 120), "start": _s(d.get("start")),
            "wiki": _s(d.get("wiki"), 80), "arc": _s(d.get("arc"), 120),
            "start_ch": d.get("start_ch") if isinstance(d.get("start_ch"), int) else None,
            "pc_knows": d.get("pc_knows") if d.get("pc_knows") in KNOWS else "",
            "pc_knows_note": _s(d.get("pc_knows_note")),
            "au": [_s(x, 160) for x in (d.get("au") if isinstance(d.get("au"), list) else []) if _s(x)][:AU_MAX]}


def missing(db) -> list:
    s = load(db)
    return [k for k in ("title", "start", "pc_knows") if not s.get(k)] if s else []


def step(db) -> dict:
    """Where the set-up is: {} (nothing to do) · ask (questions are ready) · find (look for the wiki) · wait (it is
    being fetched). A wiki the author chose is fetched once per work; without one the questions go on as before."""
    from . import wiki as W
    s = load(db)
    if not s:
        return {}
    if not s["title"]:
        return {"step": "ask"}
    st = state(db)
    host = s["wiki"] or st.get("wiki") or ""
    if not host and not st.get("no_wiki"):
        return {"step": "find"}
    if host:
        w = W.state(host)
        if w["status"] == "none":
            W.start(host)
            w = W.state(host)
        if missing(db) and w["status"] == "busy" and not w.get("arcs_ready"):
            return {"step": "wait", "wiki": {k: w.get(k) for k in ("stage", "done", "total")}}
    if missing(db):
        return {"step": "ask"}
    if not s["wiki"]:                                      # no wiki, or the card was saved before one was chosen
        return {}
    from . import setup as SET                             # FF3 · who you play → the people → what is unsure
    return SET.step(db)


def wiki_question(db, found, lang="th") -> dict:
    lang = lang if lang in ("th", "en") else "th"
    t = load(db).get("title") or ""
    rows = [{"label": f"{x['name']} ({x['host']})", "desc": (f"{x['articles']:,} หน้า" if lang == "th" else f"{x['articles']:,} pages")}
            for x in found]
    q = {("th", True): f"ใช้ข้อมูลจากวิกิไหนสำหรับเรื่อง {t}", ("en", True): f"Which wiki should {t} be read from?",
         ("th", False): f"หาวิกิของเรื่อง {t} ไม่เจอ ถ้ามีที่อยู่ พิมพ์ในช่องอื่น ๆ ได้",
         ("en", False): f"No wiki was found for {t}. If you have its address, type it under Other"}[(lang, bool(found))]
    return {"id": "wiki", "q": q, "options": rows + [{"label": NO_WIKI[lang], "desc": NO_WIKI["d_" + lang]}]}


def take_wiki(db, answer) -> bool:
    """The author's pick → the state file, and the fetch begins. False = the text is not a wiki this can read."""
    from . import wiki as W
    v = _s(answer)
    if v in (NO_WIKI["th"], NO_WIKI["en"]):
        state_put(db, no_wiki=True, wiki="", wiki_name="")
        return True
    host = W.host_of(v)
    hit = next((x for x in state(db).get("found") or [] if x.get("host") == host), None) or (W.info(host) if host else None)
    if not hit:
        return False
    state_put(db, wiki=hit["host"], wiki_name=hit["name"], no_wiki=False)
    W.start(hit["host"])
    return True


def arc_label(a, lang="th") -> str:
    if not a.get("from"):
        return a["title"]
    return f"{a['title']} ({'ตอน' if lang == 'th' else 'ch.'} {a['from']}–{a['to']})"


def _arcs(db) -> list:
    from . import wiki as W
    host = load(db).get("wiki") or state(db).get("wiki")
    return W.arcs(host)[:80] if host else []


def questions(db, lang="th") -> list:
    """What the Wingman page still has to ask, in the shape its question popup takes."""
    lang = lang if lang in ("th", "en") else "th"
    s = load(db)
    if s and not missing(db) and s.get("wiki"):
        from . import setup as SET
        return SET.questions(db, lang)
    title = s.get("title") or ("ต้นฉบับ" if lang == "th" else "the original")
    return [{"id": k, "q": QUESTIONS[k]["q"][lang].replace("{title}", title),
             "options": [{"label": o[lang], "desc": o["d_" + lang]} for o in QUESTIONS[k]["options"]]
             + ([{"label": arc_label(a, lang), "desc": ""} for a in _arcs(db)] if k == "start" else [])}
            for k in missing(db)]


def from_answers(db, answers) -> dict:
    """The popup's answers → the whole file. A button's label maps to its id; free text is kept word for word (it is
    never searched for words to guess what the author meant)."""
    s = load(db)
    out = {"title": s.get("title") or "", "start": s.get("start") or "", "pc_knows": s.get("pc_knows") or "",
           "pc_knows_note": s.get("pc_knows_note") or "", "au": s.get("au") or []}
    a = answers if isinstance(answers, dict) else {}
    if _s(a.get("title")):
        out["title"] = _s(a["title"], 120)
    host = s.get("wiki") or state(db).get("wiki") or ""
    if _s(a.get("ch")):                                    # the chapter of a start the author wrote in their own words
        v = _s(a["ch"])
        arc = next((x for x in _arcs(db) if v in (arc_label(x, "th"), arc_label(x, "en"))), None)
        num = re.search(r"\d+", v)
        s = {**s, "arc": arc["title"] if arc else "", "start_ch": arc["from"] if arc else int(num[0]) if num else None}
    out.update(wiki=host, arc=s.get("arc") or "", start_ch=s.get("start_ch"))
    if _s(a.get("start")):
        v = out["start"] = _s(a["start"])
        out["arc"], out["start_ch"] = "", None
        arc = next((x for x in _arcs(db) if v in (arc_label(x, "th"), arc_label(x, "en"))), None)
        opt = next((o["id"] for o in QUESTIONS["start"]["options"] if v in (o["id"], o["th"], o["en"])), None)
        num = re.search(r"(?:ตอน(?:ที่)?|chapter|ch\.?)\s*(\d+)", v, re.I)
        if arc:
            out["arc"], out["start_ch"] = arc["title"], arc["from"] or None
        elif opt and host:
            from . import wiki as W
            out["start_ch"] = {"first": 1, "before": 0}.get(opt, W.last_chapter(host) + 1)
        elif num:
            out["start_ch"] = int(num[1])
    if _s(a.get("pc_knows")):
        v = _s(a["pc_knows"])
        hit = next((o["id"] for o in QUESTIONS["pc_knows"]["options"] if v in (o["id"], o["th"], o["en"])), None)
        out["pc_knows"], out["pc_knows_note"] = (hit, "") if hit else ("own", v)
    return {"schema": SCHEMA, **{k: v for k, v in out.items() if v not in ("", [], None)}}


def shape_problems(kv: dict) -> list:
    """What is wrong with a value the agent wants to put in source.json."""
    p = []
    if "pc_knows" in kv and kv["pc_knows"] not in KNOWS:
        p.append('pc_knows is "none", "reader" or "own" (own = the author\'s words in pc_knows_note)')
    if "au" in kv and not (isinstance(kv["au"], list) and all(isinstance(x, str) for x in kv["au"])):
        p.append("au is a list of short texts")
    p += [f"{k} is a text" for k in ("title", "start", "pc_knows_note") if k in kv and not isinstance(kv[k], str)]
    return p


def block(db, meta=None) -> str:
    """Layer A, both models. It changes only when the author changes the file, so the cached prefix holds."""
    s = load(db, meta)
    if not s.get("title"):
        return ""
    out = [f"[SOURCE] Fan fiction of: {s['title']}." + (f" Play began at this point of it: {s['start']}." if s.get("start") else "")
           + " The people, powers and places of that work are real here, each as it was at that point; from there only what "
             "happens in this save is true. This save's own text wins over the original."]
    out.append("[NO FUTURE] What the original only shows later has not happened: never state, hint or foreshadow a later "
               "event, death, betrayal, hidden identity or power as fact, and nobody acts on it. Not sure someone already "
               "has a power, item or piece of knowledge at this point = they do not show it.")
    from . import timeline as TL
    if TL.so_far(db):
        out.append("[SO FAR] What has just happened there: " + TL.so_far(db))
    if s.get("au"):
        out.append("[CHANGED BY THE AUTHOR] (wins over the original) " + " · ".join(s["au"]))
    if s.get("pc_knows") == "reader":
        out.append("[PC KNOWS THE ORIGINAL] The player character remembers the original story"
                   + (f" ({s['pc_knows_note']})" if s.get("pc_knows_note") else "")
                   + ": private memory nobody else has, and it can be wrong once this save has gone another way. Bring it up "
                     "only when the player does.")
    elif s.get("pc_knows") == "own" and s.get("pc_knows_note"):
        out.append(f"[PC AND THE ORIGINAL] What the player character knows of the original story, in the author's words: "
                   f"{s['pc_knows_note']}. Nobody else knows it from outside.")
    elif s.get("pc_knows") == "none":
        out.append("[PC KNOWS] The player character does not know the original story, only what they meet here.")
    return "\n".join(out)


def agent_line(db) -> str:
    """One background line for the Wingman's turn."""
    s = load(db)
    if not s:
        return ""
    m = missing(db)
    from . import timeline as TL
    au = ""
    if not m:
        n = len(TL.load(db).get("gains") or {})
        au = (" · The author may change ANYTHING of the original (sex, age, looks, past, bonds, powers, events); their word wins. "
              "When they ask for such a change, propose it whole in one go: Set every card it touches (identity · looks · speech · "
              "about, and the cards of those whose bond with that person changes) and add one short line to `au` in " + FILE +
              " (keep the lines already there). Then say in plain words which coming events of the original it alters"
              + (" (World/plot/beats/canon_*.json), without telling what else lies ahead" if n or TL.load(db) else "") +
              ". Actors/<id>/canon.json holds their powers: have = now · later = not yet · ask = unsure; to give or take one, move its entry. "
              "canon_minor stays as it is whatever the age says.")
    return ("[FANFIC] " + " · ".join(f"{k}: {s[k]}" for k in ("title", "start", "pc_knows", "pc_knows_note") if s.get(k))
            + (f" · still unknown: {', '.join(m)} (ask when it fits, then Set {FILE})" if m else f" · file {FILE}") + au)
