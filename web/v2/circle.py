"""TRUEHEART 12-27 · people who share one partner (docs/plans TRUEHEART จ2–จ6).

    deals     Actors/<a>/intim pair toward the PC `deals` {other|"*": {kind, at, turn, told}} — what `a` said about the PC having
              that person; it came from talk (the `circle` label), and it can change
    jealousy  how much it hurts = what was agreed × how they came to know × what they feel for the other × how much they love;
              how it shows and what heals it = who they are (`hurt` on the same pair)
    ready     every directed line in a group, NPC ↔ NPC too: love × trust, no open grudge
    group     Turn/group.json: who joins, watches, waits, left; who nobody has turned to; what stays after
    tie       what one person has become to another: ติดกาย · ติดคน · รัก — a grudge may stand beside any of them
The Auditor reads what happened; the numbers are in data/npc/circle.json. Adults only: every road goes through intim.adult."""
import json
from fractions import Fraction
from pathlib import Path

from .scene import PC, read, write

_T = None
GROUP = ("Turn", "group.json")


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads((Path(__file__).resolve().parent / "data" / "npc" / "circle.json").read_text(encoding="utf-8"))
    return _T


# ── what they agreed (จ2) ───────────────────────────────────────────────────────────────
def deals(db, a) -> dict:
    from . import intim as IN
    d = IN.pair(db, a, PC).get("deals")
    return d if isinstance(d, dict) else {}


def set_deal(db, a, about: str, kind: str, now_min: int, turn: int, told: str = None):
    from . import intim as IN
    p = IN.pair(db, a, PC)
    d = dict(p.get("deals") or {})
    d[about] = {"kind": kind, "at": int(now_min), "turn": int(turn), **({"told": told} if told else {})}
    p["deals"] = d
    if kind != "refuse":
        p.pop("hurt", None)                               # they talked it through and chose
    IN.save_pair(db, a, PC, p)


def kind_of(save, a, other) -> str:
    """What `a` has said about the PC and `other` — else what the author's number or an old save says, else refuse."""
    from . import intim as IN
    d = deals(save.db, a)
    got = d.get(other) or d.get("*")
    if got and other not in d and got.get("kind") == "refuse" and other and _with_pc(save, other):
        got = None                                        # "nobody else" is said about the next one, not about who is already here
    if got and got.get("kind") in table()["kinds"]:
        return got["kind"]
    t, v = IN.table()["sharing"], IN.sharing(save, a)
    card = isinstance((save.actors.get(a) or {}).get("sharing"), (int, float))
    if v >= int(t["all_from"]):
        return "glad" if card else "bear"
    if v >= int(t["group_from"]) and other and _with_pc(save, other):
        return "only" if card else "bear"
    b, p = IN.body(save.db, a), IN.pair(save.db, a, PC)     # a save from before the talk counted: worn down is bearing it, not agreeing
    old = v + int(p.get("submit") or 0) * Fraction(str(t["old_x"])) + int(b.get("corrupt") or 0) * Fraction(str(t["old_x"]))
    return "bear" if old >= int(t["group_from"]) and other and _with_pc(save, other) and not card else "refuse"


def _with_pc(save, x) -> bool:
    from . import intim as IN
    return x in save.actors and (int(IN.pair(save.db, x, PC)["stage"]) >= 2 or IN.close_heart(save.db, x, PC))


def said(save, a) -> str:
    """The agreements of `a` in words ('' = they have never talked about it)."""
    k = table()["kinds"]
    return " · ".join(f"{'คนอื่นทั่วไป' if o == '*' else save.name(o)}: {k[d['kind']]['th']}" for o, d in deals(save.db, a).items()
                      if d.get("kind") in k)


# ── how it hurts, shows and heals (จ3) ──────────────────────────────────────────────────
def style(save, a) -> dict:
    from . import restraint as RS
    ax = RS._persona(save, a)["axes"]
    for row in table()["styles"]:
        if all((ax[k[:-4]] >= v) if k.endswith("_min") else (ax[k[:-4]] <= v) for k, v in row["when"].items()):
            return row
    return table()["styles"][-1]


def hurt(save, a, other, fact_id: str, day: int, turn: int) -> Fraction:
    """× of the catalog's `jealous` for `a` learning of the PC with `other` (0 = it does not hurt). Remembers why."""
    from . import intim as IN, knows as KN, rel as REL
    t = table()
    kind = kind_of(save, a, other)
    d = deals(save.db, a)
    ln = (KN.lines(save.db, a) or {}).get(fact_id) or {}
    cause = "saw" if ln.get("src", "saw") == "saw" else "told" if ln.get("from") in (PC, other) else "heard"
    if kind == "refuse" and other not in d and any(x.get("kind") == "only" for x in d.values()):
        cause = "broke"                                   # they had agreed to that one, not to this one
    x = Fraction(str(t["kinds"][kind]["hurt"])) * Fraction(str(t["cause_x"][cause]))
    if cause == "saw" and kind != "refuse" and a in taking_part(save.db, turn):
        return Fraction(0)                                # they are in this scene of their own will: seeing it is no blow
    if x <= 0:
        return Fraction(0)
    rec = REL.now(save.db, a, other, day) if other else None
    if rec:
        ax = rec["axes"]
        if ax["resent"] >= int(t["tie"]["grudge"]):
            x *= Fraction(str(t["other_x"]["grudge"]))
        elif ax["like"] >= int(t["tie"]["love"]["like"]) and ax["trust"] >= int(t["tie"]["love"]["trust"]):
            x *= Fraction(str(t["other_x"]["fond"]))
    p = IN.pair(save.db, a, PC)
    p["hurt"] = {"with": other, "cause": cause, "day": int(day), "turn": int(turn)}
    IN.save_pair(save.db, a, PC, p)
    return x


PART = ("Turn", "partake.json")


def taking_part(db, turn: int) -> set:
    rows = (read(Path(db).joinpath(*PART), {}) or {}).get("who") or {}
    return {a for a, t in rows.items() if 0 <= int(turn) - int(t) <= int(table()["group"]["over_after_turns"])}


def note_part(save, ops, turn: int):
    """TRUEHEART 12-27 · before the labels run: who is with the PC willingly this turn (live: the three of them held hands, and both women
    were booked as hurt by seeing it). One on one it changes nothing — only somebody who is there AND in it."""
    who = [x for op in ops if op[0] in ("sex", "tender") and (op[1].get("consent") or "willing") == "willing" and PC in (op[1].get("who"), op[1].get("with"))
           for x in (op[1].get("who"), op[1].get("with")) if x and x != PC]
    who += [op[1]["who"] for op in ops if op[0] == "circle" and op[1].get("ev") in ("join", "watch")]
    if who:
        fp = Path(save.db).joinpath(*PART)
        rows = (read(fp, {}) or {}).get("who") or {}
        write(fp, {"who": {**{a: t for a, t in rows.items() if int(turn) - int(t) <= 10}, **{a: int(turn) for a in who}}})


def ease(save, frm, to, ev_id: str):
    """What someone did for them closes it (rel events eased_by) — a grudge itself is closed by rel's own rules."""
    from . import intim as IN
    if to != PC or frm not in save.actors or ev_id not in table()["eased_by"]:
        return
    p = IN.pair(save.db, frm, PC)
    if p.get("hurt") and (p["hurt"].get("cause") not in ("heard", "broke") or ev_id == "make_amends"):   # hidden or broken: only being owned up to
        p.pop("hurt")
        IN.save_pair(save.db, frm, PC, p)


def hurt_now(save, a, day: int) -> dict:
    from . import intim as IN
    h = IN.pair(save.db, a, PC).get("hurt")
    return h if isinstance(h, dict) and 0 <= int(day) - int(h.get("day") or 0) <= int(table()["hurt_days"]) else {}


CAUSE_TH = {"saw": "เห็นเอง", "told": "ได้รับการบอกตรง ๆ", "heard": "รู้จากทางอื่น ไม่มีใครบอก", "broke": "เกินจากที่ตกลงกันไว้", "left_out": "ถูกลืมในฉากที่อยู่ด้วยกัน"}


def hurt_line(save, a, day: int) -> str:
    h = hurt_now(save, a, day)
    if not h:
        return ""
    s = style(save, a)
    about = f"เรื่อง{save.name(h['with'])}" if h.get("with") in save.actors else ""
    return f"ยังเจ็บ{about} ({CAUSE_TH.get(h['cause'], '')}) — แสดงออกแบบ: {s['show']} · จะดีขึ้นด้วย: {s['cure']}"


# ── every line of the group (จ4) · what they are to each other (จ6 · ง4) ─────────────────
def ready(save, a, b, day: int) -> tuple:
    """(would `a` share a bed-scene with `b` there?, why not)."""
    from . import rel as REL
    t = table()["ready"]
    rec = REL.now(save.db, a, b, day)
    if not rec:
        return False, "ยังไม่รู้จักกัน"
    ax = rec["axes"]
    if ax["resent"] >= t["resent_max"]:
        return False, "ยังแค้นอยู่"
    if ax["fear"] >= t["fear_max"]:
        return False, "กลัวอยู่"
    if ax["trust"] < t["trust_min"]:
        return False, "ยังไม่ไว้ใจ"
    return (True, "") if ax["like"] * ax["trust"] / 100 >= t["love_trust_min"] else (False, "ยังไม่สนิทพอ")


def tie(save, a, b, day: int) -> str:
    """What `b` has become to `a`: รัก · ติดคน · ติดกาย · '' — a grudge is said beside it, never instead of it."""
    from . import intim as IN, rel as REL, want as WT
    t = table()["tie"]
    rec = REL.now(save.db, a, b, day)
    ax = rec["axes"] if rec else {}
    over = lambda row: bool(ax) and all(ax[k] >= v for k, v in row.items())
    if IN.close_heart(save.db, a, b) or (over(t["love"]) and WT.attracted(save, a, b) and not rec.get("open")
                                         and not REL.scar_says(save.db, a, b, rec, day)):
        return "รัก"
    if over(t["person"]):
        return "ติดคน"
    return "ติดกาย" if int(IN.pair(save.db, a, b).get("desire") or 0) >= int(t["body_desire"]) else ""


def tie_word(save, a, b, day: int) -> str:
    """The tie, with the grudge beside it when there is one ('' = nothing worth saying)."""
    from . import rel as REL
    w = tie(save, a, b, day)
    rec = REL.now(save.db, a, b, day)
    sour = bool(rec) and (rec["axes"]["resent"] >= int(table()["tie"]["grudge"]) or bool((rec.get("scar") or {}).get("n")) and rec["scar"].get("mended") is None)
    return f"{w} ทั้งที่ยังแค้น" if w and sour else w


# ── before it happens off the page (ง3) ─────────────────────────────────────────────────
HINTS = ("Turn", "hints.json")


def origin(save, a, x, now_min: int) -> bool:
    """There is a story between `a` and `x`: the author said so, they are something to each other, or they have wanted and known them."""
    from . import intim as IN, lewd as LW, rel as REL
    if x in ((LW.cfg(save.db, a).get("to") or {})):
        return True
    rec, p = REL.now(save.db, a, x, int(now_min) // 1440), IN.pair(save.db, a, x)
    return int(p["stage"]) >= 1 or bool(rec) and (bool(tie(save, a, x, int(now_min) // 1440)) or int(p["desire"]) >= int(table()["off"]["desire"]))


def off_gate(save, a, x, now_min: int, turn: int, record=None) -> str:
    """'' = it may happen off the page · else why not. Someone who is with the PC: signs come first, on different days, and every
    good thing the PC does for them takes one back; one who is content does not stray."""
    from . import rel as REL
    t, day = table()["off"], int(now_min) // 1440
    if not origin(save, a, x, now_min):
        return "no_story"
    mine = [y for y in (a, x) if _with_pc(save, y)]
    if not mine or len(mine) == 2 and "refuse" not in (kind_of(save, a, x), kind_of(save, x, a)):
        return ""
    fp = Path(save.db).joinpath(*HINTS)
    d = read(fp, {}) or {}
    key = "+".join(sorted((a, x)))
    h = d.get(key) or {"days": [], "turn": int(turn)}
    for y in mine:
        rec = REL.now(save.db, y, PC, day) or {}
        ax, last = rec.get("axes") or {}, rec.get("last") or {}
        if ax and ax["bond"] >= t["content"]["bond"] and ax["trust"] >= t["content"]["trust"] and ax["resent"] < t["content"]["resent"] and not hurt_now(save, y, day):
            return "content"
        if h["days"] and last.get("ev") in t["warm"] and int(last.get("turn") or 0) > int(h["turn"]) and int(last["turn"]) != h.get("used"):
            h["days"].pop()                               # the PC was there for them
            h["used"] = int(last["turn"])
    ready_ = len(h["days"]) >= int(t["signs"]) and day > h["days"][-1]
    if not ready_ and day not in h["days"]:
        h["days"].append(day)
        h["turn"] = int(turn)
        if record:
            record({"tag": "v2_hint", "turn": int(turn), "who": a, "to": x, "n": len(h["days"])})
    d[key] = dict(h, who=a, to=x)
    write(fp, d)
    return "" if ready_ else "sign"


def hint_lines(save, here, now_min: int) -> list:
    out = []
    for h in (read(Path(save.db).joinpath(*HINTS), {}) or {}).values():
        if not isinstance(h, dict):
            continue
        a, x = h.get("who"), h.get("to")
        if not h.get("days") or int(now_min) // 1440 - h["days"][-1] > int(table()["off"]["show_days"]) or not {a, x} & set(here):
            continue
        w = table()["off"]["sign_th"]
        out.append(f"{save.name(a)}กับ{save.name(x)}: {w[min(len(w), len(h['days'])) - 1]}")
    return out


def between(save, a, b, day: int) -> str:
    """Two who share the PC, in one phrase."""
    from . import rel as REL
    ta, tb = tie(save, a, b, day), tie(save, b, a, day)
    sour = [x for x, y in ((a, b), (b, a)) if (REL.now(save.db, x, y, day) or {"axes": {"resent": 0}})["axes"]["resent"] >= int(table()["tie"]["grudge"])]
    if ta == tb == "รัก":
        w = "รักกันเอง"
    elif "รัก" in (ta, tb):
        w = f"{save.name(a if ta == 'รัก' else b)}รักข้างเดียว"
    elif "ติดกาย" in (ta, tb):
        w = "ติดกายกัน ยังไม่ใช่ใจ"
    elif "ติดคน" in (ta, tb):
        w = "สนิทกัน"
    else:
        w = "" if sour else "ยังไม่ใกล้กัน"
    return " · ".join(x for x in (w, ("เข้าหน้าไม่ติด: " + ", ".join(save.name(x) for x in sour) + " ยังแค้น") if sour else "") if x)


def sharers(save, ids, now_min: int) -> list:
    from . import intim as IN
    return [a for a in ids if a in save.actors and IN.adult(save, a, now_min) and _with_pc(save, a)]


# ── a scene of several (จ5) ─────────────────────────────────────────────────────────────
def group(db) -> dict:
    return read(Path(db).joinpath(*GROUP), {}) or {}


def after_turn(save, turn: int, now_min: int, ops, present, awake, record=None):
    """End of a turn: who acted, who has been left out, whether it is over; two who shared the moment grow a little closer."""
    from . import intim as IN, rel as REL, want as WT
    if not IN.mature(save):
        return
    t, day = table(), int(now_min) // 1440
    acts = [ev for k, *r in ops for ev in r[:1] if k == "sex" and ev.get("who") != ev.get("with")]
    here = [a for a in dict.fromkeys(present) if a in save.actors and a in awake and IN.adult(save, a, now_min)]
    g = group(save.db)
    on = g.get("on") and int(turn) - int(g.get("last") or 0) <= int(t["group"]["over_after_turns"])
    roles = {op[1]["who"]: op[1]["ev"] for op in ops if op[0] == "circle" and op[1]["ev"] in t["roles"]}
    if acts and (on or len(here) + 1 >= int(t["group"]["min_people"])):
        if not on:
            g = {"on": True, "since": int(turn), "people": {}}
        g["last"], g["at"] = int(turn), int(now_min)
        for a in here:
            g["people"].setdefault(a, {"role": None, "turn": int(turn)})
        for ev in acts + [r[0] for k, *r in ops if k == "tender" and r[0].get("who") != r[0].get("with")]:   # held, in the middle of it, is in it too
            act = IN.act_id(ev["act"]) or ev["act"]
            for me, x in ((ev["who"], ev["with"]), (ev["with"], ev["who"])):
                if me in g["people"]:
                    g["people"][me].update(role="join", turn=int(turn), act=act, to=x)
    elif g.get("on") and (not on or not here):
        g = {"after": {"at": int(g.get("at") or now_min), "people": sorted(a for a, r in g["people"].items() if r.get("role"))}}
    if g.get("on"):
        for a, r in roles.items():
            if a in g["people"]:
                g["people"][a].update(role=r, turn=int(turn))
        _grow(save, [a for a in here if g["people"].get(a, {}).get("role") == "join" and g["people"][a]["turn"] == int(turn)
                     and not any(e.get("consent") not in (None, "willing") and a in (e["who"], e["with"]) for e in acts)], day, turn, record)
        for a in here:                                    # present, wanting in, and nobody turned to them
            r = g["people"].get(a) or {}
            if r.get("role") not in ("watch", "leave") and int(turn) - int(r.get("turn") or turn) > int(t["group"]["forgot_after"]) and not hurt_now(save, a, day):
                p = IN.pair(save.db, a, PC)
                p["hurt"] = {"with": None, "cause": "left_out", "day": day, "turn": int(turn)}
                IN.save_pair(save.db, a, PC, p)
    if g:
        write(Path(save.db).joinpath(*GROUP), g)


def _grow(save, who, day, turn, record=None):
    """จ6 · a tender or shared moment between two who hold the same person: closer, once a day; desire only where the card's
    `attract` allows it. A grudge or a refusal grows nothing."""
    from . import intim as IN, rel as REL, want as WT
    t = table()
    for a in who:
        for b in who:
            if a == b or not _with_pc(save, a) or not _with_pc(save, b) or kind_of(save, a, b) == "refuse" or not ready(save, a, b, day)[0]:
                continue
            moved = REL.apply(save.db, a, b, t["grow"]["ev"], day, turn, "อยู่ในช่วงเวลาเดียวกันกับคนรักคนเดียวกัน").get(a)
            if moved and WT.attract_x(save, a, b) == 1:
                IN.save_pair(save.db, a, b, IN.desire_gain(IN.pair(save.db, a, b), t["grow"]["desire_xp"]))
            if moved and record:
                record({"tag": "v2_circle_grow", "turn": int(turn), "who": a, "to": b, "tie": tie(save, a, b, day)})


# ── the prompts ─────────────────────────────────────────────────────────────────────────
def auditor_block(tc) -> str:
    from . import intim as IN
    save, day = tc.save, tc.now_min // 1440
    if not IN.mature(save):
        return ""
    who = sharers(save, tc.present, tc.now_min)
    t, rows = table(), []
    for a in who:
        bits = [f"ข้อตกลง: {said(save, a) or 'ยังไม่เคยคุยเรื่องคนอื่นของ PC'}", hurt_line(save, a, day)]
        rows.append(f"{a}: " + " · ".join(b for b in bits if b))
    for i, a in enumerate(who):
        for b in who[i + 1:]:
            no = [f"{x} ไม่พร้อมร่วมฉากกับ {y} ({w})" for x, y in ((a, b), (b, a)) for ok, w in [ready(save, x, y, day)] if not ok]
            rows.append(f"{a}↔{b}: {between(save, a, b, day)}" + (" · " + " · ".join(no) if no else " · พร้อมอยู่ฉากเดียวกัน"))
    g = group(save.db)
    if g.get("on"):
        for a, r in g["people"].items():
            if a not in tc.present:
                continue
            ago = int(getattr(tc, "turn", 0) or 0) - int(r.get("turn") or 0)
            rows.append(f"{a}: " + (t["roles"].get(r.get("role")) or "ยังไม่มีบทบาท") + (f" · ล่าสุด {IN.act_th(r['act'])} กับ {r['to']}" if r.get("act") else "")
                        + (f" · ไม่มีใครหันไปหา {ago} เทิร์นแล้ว" if ago > int(t["group"]["forgot_after"]) and r.get("role") not in ("watch", "leave") else ""))
        rows.append("ฉากหลายคน: consent is per person and per pair, and anyone may change their mind mid-way · one main pair at a time, the others join, watch, "
                    "wait or leave as THEY would (send circle with that ev when it changes) · someone not ready with another does not touch them · "
                    "everyone here has a place in the cast this turn, however small")
    if len(who) < 2 and not g.get("on") and not any(hurt_now(save, a, day) for a in who):
        return ""
    return "[CIRCLE] (people who share the PC — what they agreed, what still hurts, what they are to each other)\n" + "\n".join(rows)


def narr_block(tc) -> str:
    from . import intim as IN
    save, now = tc.save, tc.now_after
    if not IN.mature(save):
        return ""
    here = [a for a in tc.present_after if a in save.actors and IN.adult(save, a, now)]
    rows = [f"{save.name(a)}: {ln}" for a in here for ln in [hurt_line(save, a, now // 1440)] if ln]
    sg = hint_lines(save, here, now)
    out = "[HURT] (behaviour only — never explain the feeling, never the word หึง: " + " || ".join(rows) + ")" if rows else ""
    if sg:
        out += ("\n" if out else "") + "[SIGNS] (one small thing the PC could notice, if the scene has room — never say what it means: " + " || ".join(sg) + ")"
    g = group(save.db)
    acts = {}
    for op in getattr(tc, "ops", None) or []:
        if op[0] == "sex" and op[1].get("who") != op[1].get("with"):
            for me, x in ((op[1]["who"], op[1]["with"]), (op[1]["with"], op[1]["who"])):
                acts[me] = f"{IN.act_th(IN.act_id(op[1]['act']) or op[1]['act'])} กับ{save.name(x)}"
    said_ = {op[1]["who"]: op[1]["ev"] for op in getattr(tc, "ops", None) or [] if op[0] == "circle"}
    if acts and len(here) >= 2:
        r = table()["roles"]
        ppl = [f"{save.name(a)}: " + (acts.get(a) or r.get(said_.get(a)) or r.get(((g.get("people") or {}).get(a) or {}).get("role")) or "อยู่ตรงนั้น") for a in here]
        out += ("\n" if out else "") + ("[GROUP] " + " · ".join(ppl) + " — name the person each time the focus or a hand changes bodies; everyone keeps the place they had until "
                                        "the prose shows them move; one pair in focus, each of the others gets at least one line that is theirs; nobody does two things at once")
    aft = g.get("after") or {}
    ids = [a for a in aft.get("people") or [] if a in here]
    if len(ids) >= 2 and 0 <= now - int(aft["at"]) <= int(table()["group"]["after_min"]) and not acts:
        out += ("\n" if out else "") + "[AFTER] ไม่นานมานี้คนเหล่านี้อยู่ในช่วงเวลาเดียวกัน: " + " || ".join(
            f"{save.name(a)}กับ{save.name(b)}: {between(save, a, b, now // 1440)}" for i, a in enumerate(ids) for b in ids[i + 1:]) \
            + " — it left something between them (ease, shyness, distance): one small sign, as each of them would"
    return out


# ── after the prose: what they really said (the background reader's fifth job) ──────────
def reader(save, now_min: int) -> dict:
    """What the reader is asked about this turn's prose — None when nobody here shares the PC with anyone."""
    from . import intim as IN
    if not IN.mature(save):
        return None
    here = [a for a in save.npcs() if save.where(a) == save.here()]
    who = sharers(save, here, now_min)
    every = sharers(save, save.npcs(), now_min)
    if not who or len(every) < 2:
        return None
    now = " · ".join(f"{a}: {said(save, a)}" for a in who if deals(save.db, a)) or "none yet"
    ask = ("[V2_CIRCLE] One more job. These people are each with the player character (pc): " + "; ".join(f"{a} = {save.name(a)}" for a in every)
           + ". If in narrator_output one of them HERSELF/HIMSELF says or plainly shows where they stand on pc also being with another person, add "
           "\"circle\":[{\"who\":\"<id>\",\"about\":\"<id of the other person, or anyone>\",\"ev\":\"refuse|bear|only|glad\",\"quote\":\"<their exact words from narrator_output>\"}]. "
           "refuse = no · bear = goes along with it, and it hurts or they are putting up with it · only = yes to that one person, not to others · glad = at peace with it, warmly. "
           "Known so far: " + now + " — send only what is new or changed. Words that go against what is known ARE a change: known as bear, and now they say they are not merely putting up with it, or ask for it themselves = glad. Most turns there is nothing: then leave circle out. Love for pc, a blush, silence, teasing are not an answer.")
    return {"ask": ask, "who": who, "every": every, "now": int(now_min)}


def take(db, rows, ctx: dict, prose: str, turn: int) -> list:
    """The reader's answer, kept only with a receipt: the words it quotes stand in the prose."""
    squash = lambda s: "".join(ch for ch in str(s or "") if ch.isalnum())
    text, got = squash(prose), []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict) or r.get("who") not in ctx["who"] or r.get("ev") not in table()["kinds"]:
            continue
        about, q = r.get("about"), squash(r.get("quote"))
        if about not in ctx["every"]:
            about = "*"
        if about == r["who"] or len(q) < 6 or q not in text or (about == "*" and r["ev"] == "only"):
            continue
        cur = deals(db, r["who"]).get(about) or {}
        if cur.get("kind") == r["ev"] or cur.get("turn") == int(turn):
            continue
        set_deal(db, r["who"], about, r["ev"], ctx["now"], turn)
        got.append([r["who"], about, r["ev"]])
    return got
