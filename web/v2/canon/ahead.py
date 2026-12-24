"""FANFIC2 12-23 (H1/H3/H5) · what the original brings next is made ready behind the play, without a press.

    after_turn(db)     called when a turn has ended: cheap checks, then at most one background job per save
        · somebody without a card takes part in an event within LEAD days → their card
        · an event as late as a place's first chapter has happened → the place appears on the map
        · most of the prepared events are behind → the next stretch: its events, its people, its places
    news(db)           {people, places, events} made since the player was last told, once — counts only, never names

It only ever adds: a file that exists is left alone (pack fills blanks), and it writes through the same doors as a card.
"""
import re
import threading
import time
from pathlib import Path

from . import fill as F
from . import pack as K
from . import people as P
from . import setup as SET
from . import source as S
from . import timeline as TL
from . import wiki as W

LEAD, FAILS = 4, 3                                       # game days before an event · tries before it stops until the next stretch
_RUN = {}


def _day(db) -> int:
    from web.v2.wingman.registry import now_of
    return now_of(db) // 1440 + 1


def due(db) -> dict:
    """What there is to do now (no model, no write)."""
    from .. import plot as PL
    c = SET.cast(db)
    if c.get("phase") != "done" or c.get("v") != SET.V:
        return {}
    lt, tl = K.later(db), TL.load(db)
    if (lt.get("fails") or 0) >= FAILS:
        return {}
    st, beats, now = PL.load_state(db), PL.load_beats(db), _day(db)
    out = {}
    ppl = [n for n, bid in (lt.get("people") or {}).items() if bid in beats and PL.state_of(st, bid) != "cancelled"
           and ((beats[bid].get("when") or {}).get("day") or 0) <= now + LEAD]
    if ppl:
        out["people"] = ppl[:8]
    at = _at(st, beats)
    pls = {k: v for k, v in (lt.get("places") or {}).items() if isinstance(v, dict) and (v.get("ch") or 0) <= at}
    if pls:
        out["places"] = pls
    s = S.load(db)
    if tl.get("upto") and s.get("wiki") and tl["upto"] < W.last_chapter(s["wiki"]) and TL.spent(db):
        out["more"] = tl["upto"] + 1
    return out


def _at(st, beats) -> int:
    """The latest chapter whose event has happened in this play."""
    from .. import plot as PL
    return max([int(m[1]) for k in beats if PL.state_of(st, k) in ("fired", "adapted") and (m := re.match(r"c(\d+)_", k))] or [0])


def before_rewind(db) -> dict:
    """BUGHUNT 5 · {place: {ch, card}} of the places an event opened, as they stand now (the author's edits included)."""
    if not (Path(db) / S.FILE).exists():
        return {}
    return {k: {"ch": ch, "card": K.rd(Path(db) / "World/places" / k / "place.json")} for k, ch in (K.later(db).get("opened") or {}).items()}


def after_rewind(db, was: dict):
    """An undo or a reset-play took the event back: its place waits again, and opens when the event happens again. The author
    log replays the place each time, so this runs after every restore. A place something else now stands on is left."""
    if not was:
        return
    from .. import plot as PL
    at, lt = _at(PL.load_state(db), PL.load_beats(db)), K.later(db)
    wait = dict(lt.get("places") or {})
    shut = {k for k, v in was.items() if (v.get("ch") or 0) > at}
    root = Path(db) / "World/places"
    parents = {f.parent.name: K.rd(f).get("parent") for f in root.glob("*/place.json")} | {f.stem: K.rd(f).get("parent") for f in root.glob("*.json")}
    homes = {K.rd(f).get("home") for f in (Path(db) / "Actors").glob("*/identity.json")}
    while keep := {k for k in shut if k in homes or any(p == k and c not in shut for c, p in parents.items())
                   or any(f.name != "place.json" for f in (root / k).glob("*"))}:
        shut -= keep
    for k in shut:
        card = was[k]["card"] or K.rd(root / k / "place.json")
        if card:
            wait[k] = {**(wait.get(k) or {}), "ch": was[k]["ch"], "card": card}
        (root / k / "place.json").unlink(missing_ok=True)
        if (root / k).is_dir():
            (root / k).rmdir()
    if wait != (lt.get("places") or {}):
        K.save_later(db, {**lt, "places": wait})


def after_turn(db):
    db = Path(db)
    if S.load(db).get("wiki") is None or not (db / S.FILE).exists():
        return
    j = _RUN.get(str(db))
    if (j and j.is_alive()) or SET.busy(db):
        return
    todo = due(db)
    if todo:
        _RUN[str(db)] = t = threading.Thread(target=_job, args=(db, todo), daemon=True, name="canon-ahead")
        t.start()


def _job(db, todo):
    try:
        n = run(db, todo, still=lambda: due(db).get("places") or {})
        lt = K.later(db)
        old = lt.get("news") or {}
        K.save_later(db, {**lt, "fails": 0, "news": {k: (old.get(k) or 0) + (n.get(k) or 0) for k in ("people", "places", "events")}})
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("canon.ahead", e)
        lt = K.later(db)
        K.save_later(db, {**lt, "fails": (lt.get("fails") or 0) + 1})


def run(db, todo, llm=None, still=None) -> dict:
    """Make it and save it. → the counts. Raises when nothing could be made or saved (counted as one failed try)."""
    llm = llm or SET._llm
    s = S.load(db)
    host, start, au = s["wiki"], "", [*s.get("au", []), *TL.changed(db)]
    beats_at = TL.load(db).get("upto") or s.get("start_ch") or 0
    lt = K.later(db)
    d = {"v": SET.V, "host": host, "au": au, "main": [], "people": [], "fill": {}, "bonds": [], "ch": _now_ch(db, s.get("start_ch") or 0)}
    ch = d["ch"]
    names, upto = list(todo.get("people") or []), beats_at
    if todo.get("more"):
        a, upto = TL.span(host, todo["more"])
        have = {r["page"] for r in K.with_later(db, {})} | set(lt.get("drop") or [])
        names = list(dict.fromkeys([*names, *(n for n in P.around(host, a, upto) if n not in have)]))[:SET.CAP]
    paras = P._paras(host)
    if names:
        names = P.living(host, names, ch, llm)
        taken = {p.name for p in (Path(db) / "Actors").iterdir() if p.is_dir()}
        d["people"] = P.cards(host, names, ch, llm, taken, au=au, start=start)
        if not d["people"] and not todo.get("places") and not todo.get("more"):
            raise RuntimeError("no card could be made")
    folk = K.with_later(db, d)
    new = {p["id"] for p in d["people"]}
    if todo.get("more"):
        h = K.have(db)
        d["world"] = F.world(host, ch, upto, folk, llm, start=start, au=au, paras=paras, have={
            "factions": [{"id": k, "name": v.get("name")} for k, v in h["factions"].items()], "jobs": [{"id": x["id"], "name": x.get("name")} for x in h["jobs"]],
            "places": [{"id": k, "name": v.get("name"), "parent": v.get("parent")} for k, v in h["places"].items()]})
        d["world"]["around"] = []                          # the ordinary streets are there already
        pages = {p["page"] for p in folk}
        tl = TL.make(db, host, todo["more"], folk, llm, day0=_day(db) + 1, changed=au, paras=paras, others=[n for n in P.around(host, a, upto, 1) if n not in pages])
        if not tl:
            raise RuntimeError("no events could be read")
        tl["outline"] = TL.outline(host, tl["upto"], llm)
        d["timeline"] = tl
    if new:
        d["fill"] = F.people(host, [p for p in folk if p["id"] in new], folk, ch, llm, start=start, au=au, **SET._lists(db, d))
        SET.then(db, d, llm)
        d["bonds"] = F.bonds(K.placed(db, d, folk), ch, llm, start=start, au=au, new=new)
    ws = K.writes(db, d)
    if still:                                             # BUGHUNT 5 · the turn may have been taken back while this was made
        todo = {**todo, "places": {k: v for k, v in (todo.get("places") or {}).items() if k in still()}}
    pls = {k: v for k, v in (todo.get("places") or {}).items() if not (Path(db) / "World/places" / k / "place.json").exists()}
    ws += [{"file": f"World/places/{k}/place.json", "key": "", "value": v["card"], "big": False, "address": {"th": "แผนที่", "en": "Map"}} for k, v in pls.items()]
    res = _land(db, ws)
    if ws and not res["applied"]:
        raise RuntimeError(f"nothing was saved: {res['failed'][:2]}")
    now = {r["page"] for r in K.with_later(db, {})}
    lt = K.later(db)
    wait = {k: v for k, v in (lt.get("people") or {}).items() if k not in now and k not in set(todo.get("people") or [])}
    for e in (d.get("timeline") or {}).get("events") or []:
        for n in e.get("who") or []:
            if n not in now and n not in set(lt.get("drop") or []):
                wait.setdefault(n, e["id"])
    left = {**{k: v for k, v in (lt.get("places") or {}).items() if k not in (todo.get("places") or {})}, **K.files(db, d)[2]}
    opened = {**(lt.get("opened") or {}), **{k: v.get("ch") or 0 for k, v in pls.items()}}
    K.save_later(db, {**lt, "people": wait, "places": left, **({"opened": opened} if opened else {})})
    return {"people": len(new & {p.parent.name for p in (Path(db) / "Actors").glob("*/identity.json")}), "places": len(pls), "events": len((d.get("timeline") or {}).get("events") or [])}


def _now_ch(db, ch) -> int:
    """How far the original has come in this play: the latest chapter of an event that is behind."""
    from .. import plot as PL
    st = PL.load_state(db)
    return max([ch, *(int(m[1]) for k in PL.load_beats(db) if PL.state_of(st, k) in PL.DECIDED and (m := re.match(r"c(\d+)_", k)))])


def _land(db, ws) -> dict:
    if not K.alive(db):
        raise RuntimeError("the campaign is gone")
    for _n in range(200):                                 # a turn is being told: wait for it, never write under it
        try:
            return SET.land(db, ws, "wingman") if ws else {"applied": 0, "failed": []}
        except Exception as e:
            if type(e).__name__ != "AuthorTurnInFlight":
                raise
            time.sleep(3)
    raise RuntimeError("the story was busy the whole time")


def news(db) -> dict:
    if not (Path(db) / S.FILE).exists():
        return {}
    lt = K.later(db)
    n = {k: v for k, v in (lt.get("news") or {}).items() if v}
    j = _RUN.get(str(db))
    if n and not (j and j.is_alive()):
        K.save_later(db, {k: v for k, v in lt.items() if k != "news"})
        return n
    return {}
