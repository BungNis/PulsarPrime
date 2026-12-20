"""LIVINGWORLD W3 channel 2 (12-12) — the world's media: a big, public fact becomes a headline that reaches the PC after a delay.

    data/world/media.json        eras (notice board · town crier · newspaper · broadcast · star network): label, delivery delay by
                                 distance (same settlement · same region · other region = the era's max) · which kinds may make the
                                 news · headline frames. World/rules/media.json overrides it; its `era` key is the world's medium.
    Turn/media_state.json        {"cur": facts scanned, "size": facts.jsonl bytes at the last scan, "pend": [{f, due, place, dist}]}
    Turn/news.json               {"items": [{id, fact, day, headline, seen}]}  (the seen flag is UI state — see seen())

Once per game day (the same two spots as lifeevents: turn.spread_news and skipper.days_pass) `day_pass` reads the facts made since
the last scan: every big fact of a public kind whose people stand somewhere (an actor's place · a shadow's post) is scheduled for
the PC's REGION as the PC stands now — due day = the fact's day + a delay seeded by hash(seed, fact, distance), never a turn or a
clock, so one 10-day pass and ten 1-day passes agree. When due (at most `max_per_day` a day, newest first; one overdue by more than
`drop_after_days` is dropped) the headline — a template, no model — is appended to Turn/news.json and the PC LEARNS the fact
(`rumor`: the headline is what the PC read or heard). A world with no era makes no headlines; a model guesses the era ONCE from the
world's Meta.json genre/era/tone (never the long world prose): guess_messages → guess_check → guess_apply, stored in
World/rules/media.json where the author can edit it.
"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC
from . import rulebook as RB, knows as KN

STATE = ("Turn", "media_state.json")
NEWS = ("Turn", "news.json")
KEEP_ITEMS = 60
GUESS_FIELDS = ("genre", "era", "tone")


def rules(db) -> dict:
    return RB.get(db, "media")


def _u(*parts) -> Fraction:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()
    return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)


def era(save) -> str:
    """The world's medium id, '' when the world has none (no headlines then)."""
    R = rules(save.db)
    e = str(R.get("era") or "")
    return e if e in (R.get("eras") or {}) else ""


# ── places and distance ─────────────────────────────────────────────────────────────────────────────────────────────
def _kind(save, pid):
    from . import shadow as SH
    return SH.layers(save).get((save.places.get(pid) or {}).get("layer_name"))


def settlement_of(save, pid):
    """The settlement a place belongs to (layer kind settlement; a vessel in between breaks it) — else the nearest place that
    keeps a population. None = none."""
    from . import atlas, population as POP
    for q in atlas.chain(save, pid):
        k = _kind(save, q)
        if k == "vessel":
            return None
        if k == "settlement":
            return q
    return POP.settlement_of(save, pid)


def region_of(save, pid):
    from . import atlas
    for q in atlas.chain(save, pid):
        if _kind(save, q) == "region":
            return q
    return None


def distance(save, a: str, b: str) -> str:
    """same (one settlement) · region (one region) · far — from the layer map; a world with no layers falls back to the tree."""
    from . import atlas
    sa, sb = settlement_of(save, a), settlement_of(save, b)
    if sa and sa == sb:
        return "same"
    ra, rb = region_of(save, a), region_of(save, b)
    if ra and ra == rb:
        return "region"
    ca, cb = atlas.chain(save, a), atlas.chain(save, b)
    if not ra and not rb:
        lca = next((q for q in ca if q in cb), None)
        if lca is None:
            return "far"
        return "same" if max(ca.index(lca), cb.index(lca)) <= 2 else "region"
    return "far"


def delay_days(save, e: str, dist: str, fid: str) -> int:
    d = rules(save.db)["eras"][e]["delay"]
    if dist == "far":
        return int(d["max"])
    lo, hi = d[dist]
    return int(lo) + int(_u(save.seed(), "media", fid, dist) * (int(hi) - int(lo) + 1))


def place_of_fact(save, f: dict):
    """Where the fact happened: the first person it is about who stands somewhere (an actor's place, a shadow's post)."""
    from . import shadow as SH
    for a in f.get("about") or []:
        if a == PC:
            continue
        p = save.where(a) if a in save.actors else ((SH.row_of(save, a) or {}).get("post"))
        if not p and a in save.actors:
            p = (save.actors[a] or {}).get("home")
        if p in save.places:
            return p
    return None


def family(save, kind: str):
    """(family, type) if this fact kind may make the news, else None."""
    P = rules(save.db)["public"]
    k = str(kind or "")
    if k.startswith("life:"):
        return ("life", k[5:]) if k[5:] in P["life"] else None
    if k.startswith("gate:"):
        return ("gate", k[5:]) if k[5:] in P["gate"] else None
    if k in P["families"]:
        return (k, k)
    if any(k.startswith(x) for x in P["prefixes"]):
        return (k.split(":")[0], k)
    return None


def headline(save, e: str, fam: str, what: str) -> str:
    R = rules(save.db)
    body = (R["family"].get(fam) or R["family"]["life"])["body"].format(what=what)
    return R["frame"].format(label=R["eras"][e]["label"], body=body)


# ── the day ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _st(db) -> dict:
    d = read(Path(db).joinpath(*STATE), {}) or {}
    return {"cur": int(d.get("cur") or 0), "size": int(d.get("size") or 0), "pend": list(d.get("pend") or [])}


def items(db) -> list:
    return list((read(Path(db).joinpath(*NEWS), {}) or {}).get("items") or [])


def _facts_rows(db) -> list:
    return KN._jsonl(KN.facts_fp(db))


def day_pass(save, day: int, record=None, turn: int = 0) -> list:
    """One game day boundary → the items delivered today. Cheap when nothing is new and nothing is pending."""
    e = era(save)
    if not e:
        return []
    db, day = save.db, int(day)
    R = rules(db)
    st = _st(db)
    fp = KN.facts_fp(db)
    size = fp.stat().st_size if fp.exists() else 0
    if size == st["size"] and not st["pend"]:
        return []
    here = save.where(PC)
    rows = _facts_rows(db) if size != st["size"] else None
    new_n = 0
    if rows is not None:
        pc_has = set(KN.lines(db, PC))
        for f in rows[st["cur"]:]:
            if int(f["t_min"]) // 1440 > day:
                break                                          # not yet (a fact stamped ahead of this day): leave it for its day
            new_n += 1
            fam = family(save, f.get("kind"))
            if f.get("weight") != "big" or not fam or f["id"] in pc_has or not here:
                continue
            pl = place_of_fact(save, f)
            if not pl:
                continue
            dist = distance(save, pl, here)
            st["pend"].append({"f": f["id"], "due": int(f["t_min"]) // 1440 + delay_days(save, e, dist, f["id"]),
                               "place": pl, "dist": dist, "fam": fam[0]})
        st["cur"] += new_n
        st["size"] = size if st["cur"] >= len(rows) else st["size"]
    due = [p for p in st["pend"] if p["due"] <= day]
    keep = [p for p in st["pend"] if p["due"] > day]
    out = []
    if due:
        fs = KN.facts(db)
        pc_has = set(KN.lines(db, PC))
        due.sort(key=lambda p: (-int(fs[p["f"]]["t_min"]) if p["f"] in fs else 0, p["f"]))
        cap = int(R["max_per_day"])
        news = items(db)
        have = {i["fact"] for i in news}
        for p in due:
            f = fs.get(p["f"])
            if not f or p["f"] in pc_has or p["f"] in have:
                continue
            if len(out) >= cap:
                if day - p["due"] <= int(R["drop_after_days"]):
                    keep.append(p)                              # over the day's cap: tomorrow, unless it is stale by then
                continue
            it = {"id": "n" + p["f"], "fact": p["f"], "day": day, "headline": headline(save, e, p["fam"], f["what"]), "seen": False}
            out.append(it)
            KN.learn(db, PC, p["f"], "rumor", day * 1440)
            if record:
                record({"tag": "v2_media", "turn": turn, "day": day, "fact": p["f"], "era": e, "dist": p["dist"], "due": p["due"]})
        if out:
            write(Path(db).joinpath(*NEWS), {"items": (news + out)[-KEEP_ITEMS:]})
    st["pend"] = keep
    write(Path(db).joinpath(*STATE), st)
    return out


# ── the API's two reads/writes ──────────────────────────────────────────────────────────────────────────────────────
def day_words(diff: int) -> str:
    """Thai day words like the news card: วันนี้ · เมื่อวาน · N วันก่อน … (SKIP.span_words's units)."""
    from .skipper import span_words
    if diff <= 0:
        return "วันนี้"
    if diff == 1:
        return "เมื่อวาน"
    return span_words(diff * 1440) + "ก่อน"


def listing(db, now_min: int) -> dict:
    today = int(now_min) // 1440
    its = items(db)
    out = [{"id": i["id"], "day": int(i["day"]), "words": day_words(today - int(i["day"])), "headline": i["headline"],
            "seen": bool(i.get("seen"))} for i in reversed(its)]
    return {"items": out, "unseen": sum(1 for i in out if not i["seen"])}


def seen(db, ids) -> int:
    """Mark items seen → how many changed. The flag lives INSIDE Turn/news.json, so it is part of the snapshot: an undo that rewinds
    past the delivery drops the item (it never happened) and one that rewinds only past the reading shows it unread again — the
    honest rewind. (_Durable/ holds a fixed list of names and is for author/author-log state, not play state.)"""
    ids = set(ids or [])
    d = read(Path(db).joinpath(*NEWS), {}) or {}
    n = 0
    for i in d.get("items") or []:
        if i["id"] in ids and not i.get("seen"):
            i["seen"] = True
            n += 1
    if n:
        write(Path(db).joinpath(*NEWS), d)
    return n


# ── the era guess (one model call per world) ────────────────────────────────────────────────────────────────────────
def _meta(db) -> dict:
    m = read(Path(db) / "Meta.json", {}) or {}
    return {k: str(m.get(k) or "").strip()[:int(rules(db)["guess"]["max_chars"])] for k in GUESS_FIELDS}


def needs_guess(save) -> bool:
    return not era(save) and any(_meta(save.db).values())


def guess_messages(save) -> list:
    R = rules(save.db)
    eras = " ".join(f"[{k}] {v['en']}." for k, v in R["eras"].items())
    sysm = ("[ROLE] You pick how big news reaches ordinary people in a fiction world. [ERAS] " + eras +
            " [RULE] Choose exactly one era id, judged by the world's technology and society as the fields describe them; "
            "a fantasy or medieval world without printing is notice or crier; print and telegraph is newspaper; radio and "
            "television is broadcast; interstellar or networked space is network. "
            "[OUT] Minified JSON only, no prose: {\"era\":\"<id>\"}.")
    m = _meta(save.db)
    return [{"role": "system", "content": sysm}, {"role": "user", "content": "[WORLD] " + " | ".join(f"{k}: {v}" for k, v in m.items() if v)}]


def guess_check(raw, db=None) -> str:
    """The model's answer → an era id, or '' (anything else is dropped, never guessed)."""
    d = raw
    if isinstance(raw, str):
        a, b = raw.find("{"), raw.rfind("}")
        try:
            d = json.loads(raw[a:b + 1]) if a >= 0 <= b else {}
        except ValueError:
            d = {}
    e = str((d or {}).get("era") or "") if isinstance(d, dict) else ""
    ids = json.loads((Path(__file__).resolve().parent / "data" / "world" / "media.json").read_text(encoding="utf-8"))["eras"]
    return e if e in ids else ""


def guess_apply(db, e: str) -> bool:
    """Write World/rules/media.json {era} — only when the world has none (the author's own is never overwritten)."""
    if not e:
        return False
    w = RB.own(db, "media")
    if w.get("era"):
        return False
    src = dict(w.get("_src") or {})
    w["era"], src["era"] = e, {"by": "play"}
    w["_src"] = src
    write(RB._fp(db, "media"), w)
    return True
