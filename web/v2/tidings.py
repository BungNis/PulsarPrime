"""LIVINGWORLD W3 (12-12) — three of the four ways the player learns what the world did (channel 2, the media, is media.py).

    ① [HEARSAY]  0-1 fact on the Narrator's tail: a person here and awake knows it, the PC does not, and it is big or about someone
                 the PC knows. OPTIONAL for the Narrator ("use it if it fits, never forced"); if the prose has them tell it, the
                 Auditor's existing `tell` label records it (beat/types/tell.py) — the Auditor's tail names the fact id that was
                 on offer last turn. Turn/hearsay.json {"offers": [{f, by, turn}]} · cooldown COOL turns per fact id.
    ③ [CHANGED]  when the PC leaves a place, Turn/seen.json keeps a snapshot of it (owner · open-state · realm/pop bands · regulars ·
                 people there · the facts about it the PC knows); on entering a place whose snapshot is over a game day old the diff
                 becomes 1-3 Thai lines on the Narrator's tail. Only the diff — never invented, never a fact the PC does not know.
    ④ the away card  the skip news card (skipper.build_news — only what the PC knows) also after a ≥ 1 game-day travel inside a normal
                 turn and when the PC returns to a settlement they left ≥ 3 game days ago (Turn/seen.json "towns").
Everything is written inside the turn (Turn/…), so an undo rewinds it with the turn. The Narrator never gets a fact nobody present knows.
"""
from pathlib import Path

from .scene import read, write, PC
from . import knows as KN

HEAR = ("Turn", "hearsay.json")
SEEN = ("Turn", "seen.json")
SHADOW_DAYS = 14                           # a shadow only tells news of the last two weeks
COOL = 3                                   # a fact id is not offered again for this many turns
KEEP_OFFERS = 20
KEEP_PLACES = 40
STALE_MIN = 1440                           # a snapshot must be over a game day old to be diffed
RETURN_DAYS = 3
TRAVEL_CARD_MIN = 1440
WHAT_MAX = 80
LINE_MAX = 70
MAX_CHANGED = 3


def _jp(db, parts):
    return Path(db).joinpath(*parts)


# ══ ① HEARSAY ═══════════════════════════════════════════════════════════════════════════════════════════════════════
def offers(db) -> list:
    return list((read(_jp(db, HEAR), {}) or {}).get("offers") or [])


def _related(save, f) -> bool:
    """About a person the PC has a bond with, or someone who stands at a place the PC knows (a world with no fog: every place)."""
    from . import rel as REL, atlas, shadow as SH
    k = atlas.known(save)
    for a in f.get("about") or []:
        if a == PC:
            continue
        if a in save.actors and REL.load(save.db, a, PC):
            return True
        if k is not None:
            p = save.where(a) if a in save.actors else (SH.row_of(save, a) or {}).get("post")
            if p and atlas.pc_knows_place(save, p):
                return True
    return False


def pick_hearsay(save, present, asleep, turn: int, here=None, now_min=None):
    place = here
    """The one fact (or None) a person here could mention: → {"f": fact, "by": teller, "line": their knows row}. Pure — writes nothing."""
    db = save.db
    pcl = set(KN.lines(db, PC))
    fs = KN.facts(db)
    recent = {o["f"] for o in offers(db) if int(turn) - int(o["turn"]) < COOL}
    here = {a for a in present if a != PC}
    cand = []
    for a in sorted(here):
        if a not in save.actors or a in asleep:
            continue
        for fid, r in KN.lines(db, a).items():
            f = fs.get(fid)
            if not f or fid in pcl or fid in recent:
                continue
            about = set(f.get("about") or [])
            if PC in about or a in about or (about & here):
                continue                                   # the PC's own affairs · their own · about someone standing right there
            if f.get("weight") != "big" and not _related(save, f):
                continue
            cand.append((-int(f["t_min"]), fid, -int(r["conf"]), a, f, r))
    if not cand:
        return _shadow_offer(save, present, turn, place, now_min, pcl, fs, recent)
    cand.sort(key=lambda c: c[:4])
    _t, _fid, _c, a, f, r = cand[0]
    return {"f": f, "by": a, "line": r}


def _fact_settlements(save, f) -> set:
    from . import shadow as SH, media as MD
    out = set()
    for a in f.get("about") or []:
        p = save.where(a) if a in save.actors else (SH.row_of(save, a) or {}).get("post")
        s = MD.settlement_of(save, p) if p and p in save.places else None
        if s:
            out.add(s)
    return out


def _shadow_offer(save, present, turn, here, now_min, pcl, fs, recent):
    """No actor here knows anything to tell: the first shadow standing at the PC's place tells community news — a big fact of
    the last SHADOW_DAYS days about someone of this settlement. Deterministic (roster order). Pure."""
    from . import shadow as SH, media as MD
    if not here or here not in save.places or now_min is None:
        return None
    s_here = MD.settlement_of(save, here)
    rows = SH.locals_at(save, here)
    if not s_here or not rows:
        return None
    row = rows[0]
    near = set(present)
    cand = []
    for fid, f in fs.items():
        about = set(f.get("about") or [])
        if f.get("weight") != "big" or fid in pcl or fid in recent or PC in about or (about & near):
            continue
        if int(now_min) - int(f["t_min"]) > SHADOW_DAYS * 1440 or s_here not in _fact_settlements(save, f):
            continue
        cand.append((-int(f["t_min"]), fid, f))
    if not cand:
        return None
    cand.sort(key=lambda c: c[:2])
    return {"f": cand[0][2], "by": "crowd:" + row["sid"], "row": row,
            "line": {"src": "rumor", "conf": int(KN.table()["spread"]["min_conf"]), "twist": 0}}


def hearsay_text(save, offer: dict) -> str:
    f, a, r = offer["f"], offer["by"], offer["line"]
    t = KN.table()
    how = t["src_th"].get(r["src"], r["src"]) + (f" จาก{save.name(r['from'])}" if r.get("from") else "")
    unsure = " · ไม่แน่ใจ" if int(r["conf"]) < int(t["sure_from"]) else ""
    bent = " · อาจผิดเพี้ยน" if int(r.get("twist", 0)) else ""
    pc = save.name(PC)
    if str(a).startswith("crowd:"):
        from . import shadow as SH
        row = offer.get("row") or SH.row_of(save, a[6:]) or {}
        who = f"a local ({row.get('label') or a[6:]})"
    else:
        who = save.name(a)
    return (f"[HEARSAY] If this turn has talk, a greeting or an idle moment with {who}, have {who} bring this up briefly in their own voice, "
            f"as they know it ({pc} learns only what is said); skip it in a tense or intimate moment or when the player is steering elsewhere. "
            f"It is the only world news for this turn: invent no other events about the wider world or named people. "
            f"{who} ({how}{unsure}{bent}): «{str(f['what'])[:WHAT_MAX]}»")


def commit_offer(db, offer: dict, turn: int):
    o = offers(db) + [{"f": offer["f"]["id"], "by": offer["by"], "turn": int(turn)}]
    write(_jp(db, HEAR), {"offers": o[-KEEP_OFFERS:]})


def _offered_text(save, o, who) -> str:
    """LWFIX 12-13 · live: the Auditor saw the old one-line [OFFERED] every turn and tagged `tell` 0/10 times the Narrator used
    the news — it now carries the news itself, points at the Narrator's last reply, and gives the exact label."""
    what = str((KN.facts(save.db).get(o["f"]) or {}).get("what") or "")[:WHAT_MAX]
    lab = '{"t":"tell","from":"%s","to":"pc","fact":"%s"}' % (o["by"], o["f"])
    return (f"[OFFERED] Check the Narrator's LAST reply (history above): did {who} ({o['by']}) tell {save.name(PC)} this news — «{what}»? "
            f"If yes, even in passing or in other words, add the label {lab} to always this turn "
            f"(= tag tell from={o['by']} to=pc fact={o['f']}). If the news was not said, no label.")


def auditor_line(save, turn: int, present, here=None) -> str:
    """The Auditor's tail: the fact the Narrator could use LAST turn — so a `tell` it sees in the prose carries that id."""
    for o in reversed(offers(save.db)):
        if int(o["turn"]) == int(turn) - 1:
            if str(o["by"]).startswith("crowd:"):
                from . import shadow as SH
                sid = o["by"][6:]
                if here and any(r["sid"] == sid for r in SH.at(save, here)) and o["f"] in KN.facts(save.db) \
                        and o["f"] not in KN.lines(save.db, PC):
                    return _offered_text(save, o, "a local")
                return ""
            if o["by"] in present and o["f"] in KN.facts(save.db) and o["f"] not in KN.lines(save.db, PC):
                return _offered_text(save, o, save.name(o["by"]))
            return ""
    return ""


# ══ ③ CHANGED ═══════════════════════════════════════════════════════════════════════════════════════════════════════
def _seen(db) -> dict:
    d = read(_jp(db, SEEN), {}) or {}
    return {"places": dict(d.get("places") or {}), "towns": dict(d.get("towns") or {})}


def _gone(save, a) -> str:
    """'' | 'dead' | 'left' — a person who is no longer part of the place's life."""
    from . import lifecycle as LC, lifeevents as LE
    if a in save.actors and LC.is_dead(save.db, a):
        return "dead"
    if (LE._st(save.db)["s"].get(a) or {}).get("gone"):
        return "left"
    if a in save.actors and not save.where(a):
        return "left"
    return ""


def _regulars(save, place) -> list:
    from . import shadow as SH
    ids = {r["sid"] for r in (SH._index(save)["by_post"].get(place) or [])}
    ids |= {a for a, c in save.actors.items() if a != PC and (c or {}).get("home") == place}
    return sorted(ids)


def _known_facts_here(save, place) -> list:
    """Ids of the big facts about people who stand at / belong to this place that the PC knows."""
    from . import shadow as SH
    pcl = set(KN.lines(save.db, PC))
    out = []
    for fid, f in KN.facts(save.db).items():
        if fid not in pcl or f.get("weight") != "big":
            continue
        for a in f.get("about") or []:
            if a == PC:
                continue
            p = save.where(a) if a in save.actors else (SH.row_of(save, a) or {}).get("post")
            if p == place:
                out.append(fid)
                break
    return sorted(out)


def snapshot(save, place: str, t_min: int, people=()) -> dict:
    from . import atlas, population as POP, realm as RM, media as MD
    s = MD.settlement_of(save, place)
    pop = POP.load(save.db, s) if s else None
    b = RM.bands(save, "place", s) if pop else {}
    return {"t": int(t_min), "owner": atlas.owner_of(save, place), "state": atlas.state_of(save, place),
            "n": POP.total(pop) if pop else None, "food": b.get("food", ""), "unrest": b.get("unrest", ""),
            "regulars": _regulars(save, place), "people": sorted(a for a in people if a != PC),
            "facts": _known_facts_here(save, place)}


def _who(save, a) -> str:
    from . import shadow as SH
    if a in save.actors:
        return save.name(a)
    r = SH.row_of(save, a)
    return (r or {}).get("label") or a


_STATE_TH = {"closed": "ปิดอยู่", "destroyed": "ถูกทำลายไปแล้ว", "open": "เปิดทำการอยู่"}


def diff(save, place: str, old: dict, now_min: int) -> list:
    """The old snapshot against the place as it is now → up to MAX_CHANGED Thai lines. Empty when nothing changed (or it is not stale)."""
    from . import factions as FA, skipper as SK
    if int(now_min) - int(old.get("t", 0)) < STALE_MIN:
        return []
    cur = snapshot(save, place, now_min)
    pr, nm = [], save.place_name(place)
    if old.get("owner") != cur["owner"]:
        pr.append(f"ผู้ถือครอง{nm}เปลี่ยนไปแล้ว: จาก{FA.name_of(save, old['owner']) if old.get('owner') else 'ไม่มีใคร'}"
                  f"เป็น{FA.name_of(save, cur['owner']) if cur['owner'] else 'ไม่มีใคร'}")
    if old.get("state") != cur["state"]:
        pr.append(f"{nm}{_STATE_TH.get(cur['state'], cur['state'])}")
    for a in dict.fromkeys(list(old.get("regulars") or []) + list(old.get("people") or [])):
        g = _gone(save, a)
        if g:
            pr.append(f"{_who(save, a)}{'เสียชีวิตไปแล้ว' if g == 'dead' else 'ไม่ได้อยู่ที่นี่แล้ว (ย้ายออกไป)'}")
    for fid in cur["facts"]:
        if fid not in (old.get("facts") or []):
            pr.append(f"เรื่องที่คุณรู้: {str(KN.facts(save.db)[fid]['what'])[:WHAT_MAX]}")
    t = SK.table(save.db)
    if old.get("n") and cur["n"] is not None and abs(cur["n"] - old["n"]) * 100 >= old["n"] * int(t.get("town_news_pct", 5)):
        pr.append(f"ผู้คนแถวนี้{'เพิ่มขึ้น' if cur['n'] > old['n'] else 'ลดลง'}ราว {abs(cur['n'] - old['n']) * 100 // old['n']}%")
    for k in ("food", "unrest"):
        if cur[k] and old.get(k) and cur[k] != old[k]:
            pr.append(f"{nm}: {cur[k]}")
    for a in cur["regulars"]:
        if a not in (old.get("regulars") or []) and not _gone(save, a):
            pr.append(f"มีคนประจำคนใหม่ที่นี่: {_who(save, a)}")
    return [x[:LINE_MAX] for x in pr[:MAX_CHANGED]]


def changed_text(save, place: str, old: dict, now_min: int, lines: list) -> str:
    days = max(1, (int(now_min) - int(old["t"])) // 1440)
    return f"[CHANGED] since {save.name(PC)} was last here ({days}d ago): " + " · ".join(lines)


# ══ ④ the away card ═════════════════════════════════════════════════════════════════════════════════════════════════
def away_card(save, t0: int, t1: int, went: dict, kind: str):
    """build_news over (t0, t1] with `before` = what the PC knew at t0 (facts learned by then); nothing else changed by definition.
    → the skip-card shape + "kind", or None when the card would be empty."""
    from . import skipper as SK
    before = SK._snapshot(save)
    before["facts"] = {f for f, r in KN.lines(save.db, PC).items() if int(r["t_min"]) <= int(t0)}
    n = SK.build_news(save, int(t0), int(t1), before, {"earned": 0, "paid": 0, "went": went, "missed": []}, town=True)
    if not any(n.values()):
        return None
    return {"kind": kind, "from": int(t0), "to": int(t1), "size": "away", "words": " " + SK.span_words(int(t1) - int(t0)),
            "asked": "", "news": n, "stopped": None, "stopped_th": ""}


# ══ the turn hook ═══════════════════════════════════════════════════════════════════════════════════════════════════
def prepare(host, tc):
    """After ④ (the PC's place, the people there and the clock are final), before the Narrator is built. Sets tc.hearsay_line /
    tc.changed_line / tc.away_card (all '' / None when there is nothing) and writes Turn/hearsay.json + Turn/seen.json."""
    from . import brain as BRAIN, cutaway as CUT, media as MD
    save = tc.save
    tc.hearsay_line, tc.changed_line, tc.away_card = "", "", None
    if CUT.away(getattr(tc, "cut", None)):
        return
    db = save.db
    here0, here1 = getattr(tc, "here0", None) or tc.here, tc.here_after
    t_start = int(getattr(tc, "clock0", None) if getattr(tc, "clock0", None) is not None else int(tc.now_min) - int(getattr(tc, "skip_min", 0) or 0))
    S = _seen(db)
    moved = bool(here1) and here1 != here0
    if moved and here0 in save.places:                                  # ③ leaving: remember the place as it was
        S["places"][here0] = snapshot(save, here0, t_start, people=getattr(tc, "present", None) or [])
        if len(S["places"]) > KEEP_PLACES:
            for k in sorted(S["places"], key=lambda q: S["places"][q]["t"])[:len(S["places"]) - KEEP_PLACES]:
                S["places"].pop(k)
    if moved and here1 in S["places"]:                                  # ③ entering: the diff
        old = S["places"][here1]
        ls = diff(save, here1, old, tc.now_after)
        if ls:
            tc.changed_line = changed_text(save, here1, old, tc.now_after, ls)
            host.record({"tag": "v2_changed", "turn": tc.turn, "place": here1, "n": len(ls)})
    # ④ the away card: a long road in this turn, or back to a settlement left ≥ 3 days ago
    s0, s1 = MD.settlement_of(save, here0) if here0 in save.places else None, MD.settlement_of(save, here1) if here1 in save.places else None
    t0, kind, went = None, "", None
    tv = getattr(tc, "travel", None)
    if tv and int(tv.get("min") or 0) >= TRAVEL_CARD_MIN:
        t0, kind, went = t_start, "travel", {"to": here1, "min": int(tv["min"])}
    last = S["towns"].get(s1) if s1 else None
    if s1 and s1 != s0 and last is not None and int(tc.now_after) - int(last) >= RETURN_DAYS * 1440:
        t0, kind, went = (min(t0, int(last)) if t0 is not None else int(last)), "return", {"to": here1, "min": 0}
    if t0 is not None:
        tc.away_card = away_card(save, t0, tc.now_after, went, kind)
        if tc.away_card:
            host.record({"tag": "v2_away_card", "turn": tc.turn, "kind": kind, "from": t0, "to": int(tc.now_after),
                         "n": sum(len(v) for v in tc.away_card["news"].values())})
    if s0 and s1 != s0:
        S["towns"][s0] = max(int(S["towns"].get(s0) or 0), t_start)
    if s1:
        S["towns"][s1] = int(tc.now_after)
    write(_jp(db, SEEN), S)
    # ① hearsay — only people here and awake, only when the PC is awake to hear it
    states = getattr(tc, "states_after", None) or {}
    pc_asleep = BRAIN.is_asleep(((states.get(PC) or {}).get("values")))
    if not pc_asleep and not getattr(tc, "quest_line", ""):             # QUEST 12-28 · a job is offered this turn: one new thing at a time
        present = list(getattr(tc, "present_after", None) or [])
        asleep = {a for a in present if BRAIN.is_asleep(((states.get(a) or {}).get("values")))}
        o = pick_hearsay(save, present, asleep, tc.turn, here=here1, now_min=tc.now_after)
        if o:
            tc.hearsay_line = hearsay_text(save, o)
            commit_offer(db, o, tc.turn)
            host.record({"tag": "v2_hearsay", "turn": tc.turn, "fact": o["f"]["id"], "by": o["by"]})
