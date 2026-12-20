"""v2 UNLK L5 · unlocks — "when this comes true, that changes" per person, set by the author through the Wingman,
made true by play (แผน UNLK 2.4-2.5 · เจ้านาย 10-14 "เรื่องจะปลดล็อคเมื่อเข้าเงื่อนไข … ทำให้มันตั้งค่าได้").

    Actors/<id>/unlocks.json       the author's (author_write → survives a reset):
                                   {"unlocks": {uid: {name, toward?, when, then: [effect], undo?, once, show, note, made}}}
    Actors/<id>/unlock_state.json  play's (snapshot → undo · gone on reset):
                                   {"u": {uid: {on, at, turn, why, mem, umem, done, old, n}}}

check() runs at the end of ④ for every person who has unlocks: `when` (cond.py) → True fires `then` (effects.py); an
unlock that is on and has `undo` → True turns back (a `set` gets its old value back · the while-effects simply stop).
`once` (default) = it never fires twice. Every fire/undo is recorded (`v2_unlock` · the values that made it) so "why
is she in love now" is answered from the log, never guessed.

While-effects are not kept anywhere of their own: mods() is read live by the systems that own the values (rel.py ·
intim.py), so an undo needs nothing put back. A floor/cap holds the value where it reads — when that system next saves
the value, it saves it as held, and after an undo it moves on from there (a floor that kept trust at 60 for a week does
not drop it back to 40 the day it ends). Speeds multiply inside data/core/unlock.json speed_min/max.
"""
import json
from fractions import Fraction
from pathlib import Path

from . import cond as C
from . import effects as E
from . import vars as V
from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "core" / "unlock.json"
_T = None
SHOWS = ("hidden", "story", "toast")


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _dfp(db, who):
    return Path(db) / "Actors" / who / "unlocks.json"


def _sfp(db, who):
    return Path(db) / "Actors" / who / "unlock_state.json"


def defs(db, who) -> dict:
    try:
        return {k: v for k, v in ((read(_dfp(db, who), {}) or {}).get("unlocks") or {}).items() if isinstance(v, dict)}
    except Exception:
        return {}


def state(db, who) -> dict:
    try:
        return read(_sfp(db, who), {}) or {}
    except Exception:
        return {}


def save_state(db, who, st: dict):
    write(_sfp(db, who), {"u": st.get("u") or {}})


def owners(db) -> list:
    d = Path(db) / "Actors"
    return sorted(p.parent.name for p in d.glob("*/unlocks.json")) if d.is_dir() else []


# ── while-effects, read live (rel.py · intim.py) ─────────────────────────────────────────────────────
_MODS = {}


def _mfp(db, who):
    return Path(db) / "Actors" / who / "special_marks.json", Path(db) / "Actors" / who / "special_mark_state.json"


def _sig(db, who):
    out = []
    for fp in (_dfp(db, who), _sfp(db, who)) + _mfp(db, who):
        try:
            s = fp.stat()
            out.append((s.st_mtime_ns, s.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def active(db, who) -> list:
    """[(uid, def, effect)] the while-effects of every unlock of `who` that is on now — and (MKUL MK3c) of every special
    mark of theirs that is on now (uid "mark:<id>"): a mark's effects last exactly as long as it does, so every system that
    reads mods() takes them with nothing written and nothing to undo."""
    has_m = _mfp(db, who)[0].exists()
    if not _dfp(db, who).exists() and not has_m:
        return []
    key = (str(db), who)
    sig = _sig(db, who)
    hit = _MODS.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    ds, st = defs(db, who), (state(db, who).get("u") or {})
    out = []
    for uid, d in ds.items():
        if (st.get(uid) or {}).get("on"):
            for e in d.get("then") or []:
                if is_while(e):
                    out.append((uid, d, e))
    if has_m:
        from . import marks as MK
        mst, sw = MK.state(db, who), MK.switches(db, who)
        for mid, d in MK.defs(db, who).items():
            if (mst.get(mid) or {}).get("on") and not MK.is_off(d, sw.get(mid)):
                for e in d.get("then") or []:
                    if is_while(e) and e.get("kind") in E.MARK_EFFECTS:
                        out.append((f"mark:{mid}", d, e))
    _MODS[key] = (sig, out)
    return out


def list_src(db, who, path: str, base, face=None):
    """MARKCARD 12-07 · `list_now` plus where each added item came from: (items, {item: unlock/mark name}).
    An add/remove on persona.traits may carry `face` (one of card.FACES; none = every face): it applies only when
    `face` is None (every reader that never asks) or equals it."""
    out, src = list(base or []), {}
    for _uid, _d, e in active(db, who):
        if e.get("v") != path or (e.get("who") or who) != who or e.get("kind") not in E.LIST_KINDS:
            continue
        ef = e.get("face")
        if ef and face is not None and ef != face:
            continue
        it = e.get("item")
        if e["kind"] == "add" and it not in out:
            out.append(it)
            src[it] = _d.get("name") or _uid
        elif e["kind"] == "remove":
            out = [x for x in out if x != it]
            src.pop(it, None)
    return out, src


def list_now(db, who, path: str, base, face=None) -> list:
    """MKUL MK3d · a list value as it is now: the stored items, then every on mark's / unlock's add and remove (in order)."""
    return list_src(db, who, path, base, face)[0]


def latest(db, who, kind: str):
    """UNLK2 · the while-effect of `kind` from the unlock that came on LAST (job · faction · home) — None when none is on."""
    if not who or who == PC or not _dfp(db, who).exists():
        return None
    rows = [(uid, e) for uid, _d, e in active(db, who) if e.get("kind") == kind]
    if not rows:
        return None
    st = state(db, who).get("u") or {}
    return max(rows, key=lambda r: (int((st.get(r[0]) or {}).get("at") or 0), int((st.get(r[0]) or {}).get("turn") or 0)))[1]


def is_while(e) -> bool:
    """A while-effect lasts as long as the unlock is on (narrate: unless mode once)."""
    if not isinstance(e, dict) or e.get("kind") not in E.KINDS:
        return False
    if e["kind"] == "narrate":
        return e.get("mode", "while") == "while"
    return E.KINDS[e["kind"]]["mode"] == "while"


def mods(db, who, to, path) -> dict:
    """{up, down, floor, cap} for one value of `who` (toward `to`) from the unlocks that are on. up/down are the speed
    multipliers (product, inside speed_min/max), floor/cap None when nothing sets them."""
    out = {"up": Fraction(1), "down": Fraction(1), "floor": None, "cap": None}
    if not who or who == PC:
        return out
    for _uid, d, e in active(db, who):
        if e.get("kind") == "like":                      # BADGEFX · a favourite act holds its floor while the badge is on
            act = str(e.get("act") or "")
            lv = E.LIKE_LEVELS.get(str(e.get("level") or ""))
            sides = ("give", "get") if e.get("side") == "both" else (str(e.get("side") or ""),)
            if lv is not None and path in tuple(f"intim.aff.{s}.{act}" for s in sides):
                out["floor"] = lv if out["floor"] is None else max(out["floor"], lv)
            continue
        if e.get("v") != path:
            continue
        if (e.get("who") or who) != who:
            continue
        if V.needs_to(path) and (e.get("to") or d.get("toward")) != to:
            continue
        k = e.get("kind")
        if k == "speed":
            x = V.as_num(e.get("x")) or Fraction(1)
            dr = e.get("dir", "up")
            if dr in ("up", "both"):
                out["up"] *= x
            if dr in ("down", "both"):
                out["down"] *= x
        elif k == "floor":
            n = V.as_num(e.get("n"))
            out["floor"] = n if out["floor"] is None else max(out["floor"], n)
        elif k == "cap":
            n = V.as_num(e.get("n"))
            out["cap"] = n if out["cap"] is None else min(out["cap"], n)
    t = table()
    lo, hi = Fraction(str(t["speed_min"])), Fraction(str(t["speed_max"]))
    out["up"], out["down"] = max(lo, min(hi, out["up"])), max(lo, min(hi, out["down"]))
    return out


def mods_all(db, who, prefix: str) -> dict:
    """UNLK3 · {rest of the path: mods} for every value under `prefix` ("meter.") that an unlock now speeds or holds — one
    call per walk cell instead of one per value. {} = nothing touches them (the systems then run exactly as before)."""
    if not who or who == PC or not (_dfp(db, who).exists() or _mfp(db, who)[0].exists()):
        return {}
    paths = {str(e.get("v")) for _u, _d, e in active(db, who)
             if e.get("kind") in ("speed", "floor", "cap") and str(e.get("v") or "").startswith(prefix)
             and (e.get("who") or who) == who}
    return {p[len(prefix):]: mods(db, who, None, p) for p in sorted(paths)}


def scaled(m, d):
    """UNLK3 · a move of size d through mods m (the speed of its direction) — d unchanged when m is None."""
    if not m or not d:
        return d
    return d * (m["up"] if d > 0 else m["down"])


def held(m, v):
    """UNLK3 · v inside the floor/cap of mods m (same type back)."""
    if not m or (m["floor"] is None and m["cap"] is None):
        return v
    x = V.as_num(v)
    if x is None:
        return v
    y = max(x, m["floor"]) if m["floor"] is not None else x
    y = min(y, m["cap"]) if m["cap"] is not None else y
    return v if y == x else (int(y) if isinstance(v, int) else y)


def speed(db, who, to, path, d) -> Fraction:
    """The multiplier for a move of size d (sign decides up/down)."""
    if not d:
        return Fraction(1)
    m = mods(db, who, to, path)
    return m["up"] if d > 0 else m["down"]


def bound(db, who, to, path, v):
    """v held inside the floor/cap the unlocks set (same type back)."""
    m = mods(db, who, to, path)
    if m["floor"] is None and m["cap"] is None:
        return v
    x = V.as_num(v)
    if x is None:
        return v
    y = x
    if m["floor"] is not None and y < m["floor"]:
        y = m["floor"]
    if m["cap"] is not None and y > m["cap"]:
        y = m["cap"]
    if y == x:
        return v
    return int(y) if isinstance(v, int) else y


def card_lines(db, who) -> list:
    """🟠 the words the Narrator/Auditor carry on this person's card while an unlock is on (narrate · mode while).
    V1FEEL M3: a SHORT line is a standing fact and stays on the cached card; a long one goes through `narrate_now` at
    the turn's own cadence instead (a 400-character block on the cached card is re-read as a script every turn)."""
    from .persontext import render                          # LOOPWING LW8 · {self} · {to} named here, never stored
    return [w for w in (render(e.get("text"), db, who, _d.get("toward"))[:240] for _u, _d, e in active(db, who)
                        if e.get("kind") == "narrate" and e.get("text")) if w and len(w) <= 120]


def narrate_now(save, present, turn: int) -> list:
    """V1FEEL M3 · the long `narrate` while-lines that are DUE this turn (cadence, default 3; 0 = only once). The state
    records `said_turn` so the same paragraph is never put on the page turn after turn."""
    from .persontext import render
    out = []
    for who in present or []:
        if not who or who == "pc":
            continue
        ds = defs(save.db, who)
        if not ds:
            continue
        st = state(save.db, who)
        recs = st.setdefault("u", {})
        for uid, d in ds.items():
            rec = recs.get(uid) or {}
            if not rec.get("on"):
                continue
            for e in d.get("then") or []:
                if e.get("kind") != "narrate" or e.get("mode", "while") != "while" or not e.get("text"):
                    continue
                txt = render(e.get("text"), save.db, who, d.get("toward"))[:400]
                if not txt or len(txt) <= 120:
                    continue
                try:
                    cad = max(0, int(d.get("cadence", 3)))
                except (TypeError, ValueError):
                    cad = 3
                last = rec.get("said_turn")
                if last is not None and (cad == 0 or int(turn) - int(last) < cad):
                    continue
                rec["said_turn"] = int(turn)
                out.append(txt)
        save_state(save.db, who, st)
    return out


def locked(db, who, uid) -> bool:
    return any(e.get("kind") == "lock" and e.get("id") == uid for _u, _d, e in active(db, who))


# ── the check (end of ④) ─────────────────────────────────────────────────────────────────────────────
def _short(trace) -> list:
    out = []
    for t in trace or []:
        if "v" in t:
            out.append({"v": t["v"], "to": t.get("to"), "cur": t.get("cur"), "ops": t.get("ops"), "ok": t.get("ok")})
        elif "judge" in t:
            out.append({"judge": t["judge"][:80], "ok": t["ok"]})
        else:
            out.append({k: v for k, v in t.items() if k in ("hold", "within", "seq", "rise", "fall", "since", "at", "ok", "base", "cur")})
    return out[:16]


def _apply_once(cx, who, d, e, rec, out, uid=None):
    """One once-effect. → its undo memory (or None)."""
    k = e.get("kind")
    w = e.get("who") or who
    to = e.get("to") or d.get("toward")
    if k in E.MARK_KINDS:                                # MARKSW · switch a special mark (the later switch wins)
        from . import marks as MK
        by = f"{who}:{uid}"
        f = e.get("for") or "unlock"
        r = MK.switch(cx.save, w, str(e["mark"]), "off" if k == "mark_off" else "on", by=by, for_=f,
                      now_min=cx.now_min, turn=cx.turn)
        out.setdefault("switches", []).append(r["ev"])
        return {"i": "mark", "who": w, "mark": str(e["mark"]), "by": by, "was": r["was"], "for": f}
    if k in ("know", "goal", "give", "take", "wear"):    # UNLK2 U3 · the rest of a life, once
        return _life_once(cx, who, w, d, e, out, uid)
    if k == "push":
        r = V.push(cx, str(e["v"]), w, to, e["n"])
        return {"i": "push", "was": V.dumpv(r[0]) if r else None}
    if k == "set":
        old = V.write(cx, str(e["v"]), w, to, e.get("value"))
        cx._c.clear()
        return {"i": "set", "v": e["v"], "who": w, "to": to, "was": V.dumpv(old)}
    if k == "unlock":
        out.setdefault("chain", []).append(e["id"])
        return None
    if k == "schedule":
        from . import schedule as SCH
        due = cx.now_min + int(e.get("in_min") or 0) if e.get("in_min") is not None else (int(e["day"]) - 1) * 1440 + 8 * 60
        try:
            from .persontext import render                  # UNLK2 · its words are stored neutral now
            c = SCH.create(cx.save.db, kind=e.get("card_kind") or "event", owner=w,
                           what=render(str(e["what"]), cx.save.db, who, d.get("toward"))[:120],
                           now_min=cx.now_min, turn=cx.turn, due_min=max(cx.now_min, due), source="unlock",
                           knows={"pc": bool(e.get("pc_knows")), "chars": [w]})
            return {"i": "schedule", "card": c["id"]}
        except Exception as ex:
            out.setdefault("errors", []).append(f"schedule: {ex}")
            return None
    if k == "beat":
        from . import schedule as SCH
        cid = f"pb_{e['id']}"
        if SCH.get(cx.save.db, cid):
            SCH.move(cx.save.db, cid, cx.now_min, cx.now_min, cx.turn, "unlock")
            return {"i": "beat", "card": cid}
        out.setdefault("errors", []).append(f"beat: no card {cid}")
        return None
    if k in ("moment",) or (k == "narrate" and e.get("mode") == "once"):
        from .persontext import render                      # LOOPWING LW8
        out.setdefault("moments", []).append(render(e.get("text"), cx.save.db, who, d.get("toward"))[:240])
        return None
    return None


def _life_once(cx, who, w, d, e, out, uid):
    """UNLK2 U3 · know · goal · give · take · wear. → undo memory (a goal is dropped on undo; knowledge and things stay —
    a rewound turn puts everything back through the checkpoint)."""
    k = e["kind"]
    db = cx.save.db
    try:
        if k == "know":
            from . import knows as KN
            from .persontext import render
            what = render(e["what"], db, who, d.get("toward"))
            about = e.get("about") or ([d["toward"]] if d.get("toward") else [w])
            f = KN.add_fact(db, "unlock", about if isinstance(about, list) else [about], what,
                            e.get("weight") or "big", cx.now_min, cx.turn)
            KN.learn(db, w, f["id"], e.get("src") or "heard", cx.now_min, frm=f"unlock:{uid}")
            return {"i": "know", "fact": f["id"]}
        if k == "goal":
            from . import goals as GO
            from .persontext import render
            g = GO.add(db, w, e["goal"], who=e.get("to") or d.get("toward"),
                       why=render(str(e.get("why") or d.get("name") or uid), db, who, d.get("toward")),
                       by="unlock", now_min=cx.now_min, turn=cx.turn)
            if g is None:
                out.setdefault("errors", []).append(f"goal {e['goal']}: refused (already open · too many open)")
                return None
            return {"i": "goal", "who": w, "id": g["id"]}
        if k == "intent":                                # PLANSHORT P6/P7 · the author's own aim, walked by the NPC himself
            from .persontext import render
            if e.get("as") == "plan":
                from . import shortplan as SP
                pl = SP.start_from_intent(cx.save, w, render(str(e["title"]), db, who, d.get("toward")),
                                          e.get("steps") or [], e.get("to") or d.get("toward") or PC,
                                          cx.now_min, cx.turn)
                if pl is None:
                    out.setdefault("errors", []).append(f"intent plan {e.get('title')}: refused (steps?)")
                    return None
                return {"i": "plan", "who": w, "id": pl.get("pid")}
            from . import goals as GO
            g = GO.add_custom(db, w, render(str(e["title"]), db, who, d.get("toward")), e.get("steps") or [],
                              who=e.get("to") or d.get("toward"),
                              why=render(str(e.get("why") or d.get("name") or uid), db, who, d.get("toward")),
                              prio=float(V.as_num(e.get("prio")) or 0.85), by="unlock",
                              now_min=cx.now_min, turn=cx.turn)
            if g is None:
                out.setdefault("errors", []).append(f"intent {e.get('title')}: refused (already open · too many open)")
                return None
            return {"i": "goal", "who": w, "id": g["id"]}
        if k in ("give", "take"):
            from . import items as I
            led = I.ledger_for(cx.save, cx.now_min, cx.turn)
            n = int(V.as_num(e.get("n", 1)) or 1)
            if k == "give":
                (led.move(e["from"], w, e["item"], n, why="unlock") if e.get("from") else
                 led.create(w, e["item"], n, why="unlock"))
            else:
                (led.move(w, e["to"], e["item"], n, why="unlock") if e.get("to") else
                 led.consume(w, e["item"], n, why="unlock"))
            led.flush()
            return {"i": k, "item": e["item"], "n": n}
        if k == "wear":
            from . import wardrobe as WD
            WD.wear_look(cx.save, w, e["look"], cx.now_min, cx.turn)
            return {"i": "wear", "look": e["look"]}
    except Exception as ex:                              # the ledger refuses (nothing to take) · a goal kind gone …
        out.setdefault("errors", []).append(f"{k}: {type(ex).__name__}: {ex}"[:200])
    return None


def _undo(cx, who, d, rec, out=None):
    for m in reversed(rec.get("old") or []):
        if m and m.get("i") == "goal":                   # UNLK2 · a goal the unlock gave is dropped while it is still open
            from . import goals as GO
            gs = GO.load(cx.save.db, m["who"])
            for g in gs:
                if g.get("id") == m["id"] and g.get("state", "open") == "open":
                    g["state"] = "dropped"
            GO.save(cx.save.db, m["who"], gs)
            continue
        if m and m.get("i") == "mark":                   # MARKSW 1.7 · only a switch that lasts with the unlock comes back
            if m.get("for", "unlock") == "unlock":
                from . import marks as MK
                if MK.unswitch(cx.save.db, m["who"], m["mark"], by=m["by"], was=m.get("was")) and out is not None:
                    out.append({"who": m["who"], "id": m["mark"], "op": "switch_back", "by": m["by"]})
            continue
        if m and m.get("i") == "plan":                   # PLANSHORT P7 · the plan an unlock started stops with it
            from . import shortplan as SP
            p = SP.state(cx.save.db, m.get("who"))
            if p and p.get("pid") == m.get("id"):
                p.update(state="interrupted", why="ปลดล็อกถูกย้อน")
                SP.save_state(cx.save.db, m.get("who"), p)
            continue
        if m and m.get("i") == "set":
            try:
                V.write(cx, str(m["v"]), m["who"], m.get("to"), m.get("was"))
            except Exception:
                pass
        cx._c.clear()


def _routine_until(cx, who, d, rec):
    for i, e in enumerate(d.get("then") or []):
        f = e.get("for") if isinstance(e, dict) and e.get("kind") == "routine" else None
        if not (isinstance(f, dict) and "until" in f) or str(i) in (rec.get("rt_end") or {}):
            continue
        mem = rec.setdefault("rt_mem", {}).setdefault(str(i), {})
        if C.ev(cx, f["until"], who, d.get("toward"), mem) is True:
            rec.setdefault("rt_end", {})[str(i)] = cx.now_min


def fire(cx, who, uid, d, st, trace, out, via=None):
    rec = st.setdefault(uid, {})
    fx = {}
    old = [_apply_once(cx, who, d, e, rec, fx, uid=uid) for e in d.get("then") or []
           if isinstance(e, dict) and e.get("kind") in E.KINDS and not is_while(e)]
    rec.update(on=True, at=cx.now_min, turn=cx.turn, why=_short(trace), old=old, n=int(rec.get("n") or 0) + 1,
               umem={}, **({"via": via} if via else {}))
    if d.get("once", True):
        rec["done"] = True
    show = d.get("show") or "hidden"
    moments = list(fx.get("moments") or [])
    if show == "story" and not moments:
        moments.append(f"{cx.save.name(who)}: {d.get('name') or uid}")
    out.append({"who": who, "id": uid, "op": "on", "name": d.get("name") or uid, "show": show, "moments": moments,
                "why": rec["why"], "chain": fx.get("chain") or [], "errors": fx.get("errors") or [], "via": via,
                "switches": fx.get("switches") or []})
    return fx.get("chain") or []


def check(save, now_min: int, turn: int, record=None, only=None, now_ev=None) -> list:
    """Every unlock of every owner (or `only`) — fire what came true, turn back what its undo says. → [events]."""
    cx = V.Cx(save, now_min, turn)
    if now_ev is not None:                             # ACTS · this turn's own events (now.*) — before, an unlock on now.peak waited forever
        cx.now_ev = now_ev
    out = []
    for who in (only or owners(save.db)):
        if who not in save.actors:
            continue
        ds = defs(save.db, who)
        if not ds:
            continue
        stf = state(save.db, who)
        st = dict(stf.get("u") or {})
        before = json.dumps(st, sort_keys=True, ensure_ascii=False, default=str)
        queue = []
        for uid, d in ds.items():
            rec = st.setdefault(uid, {})
            if rec.get("on"):
                _routine_until(cx, who, d, rec)              # UNLK2 · a routine effect's `until` ends it for good
                if d.get("undo"):
                    um = rec.setdefault("umem", {})
                    if C.ev(cx, d["undo"], who, d.get("toward"), um) is True:
                        back = []
                        _undo(cx, who, d, rec, back)
                        rec.update(on=False, off_at=now_min, off_turn=turn)
                        if not d.get("once", True):
                            rec["mem"] = {}                  # re-armed: it has to come true again from here
                        out.append({"who": who, "id": uid, "op": "off", "name": d.get("name") or uid, "show": d.get("show") or "hidden",
                                    "switches": back})
                continue
            if rec.get("done") or locked(save.db, who, uid):
                continue
            mem = rec.setdefault("mem", {})
            trace = []
            if C.ev(cx, d.get("when") or {}, who, d.get("toward"), mem, trace=trace) is True:
                queue += fire(cx, who, uid, d, st, trace, out)
                save_state(save.db, who, {"u": st})          # the next unlock's while-effects see this one now
        n = 0
        while queue and n < int(table()["chain_max"]):     # chains · a cycle stops at chain_max
            n += 1
            nxt = []
            for uid in dict.fromkeys(queue):
                d = ds.get(uid)
                rec = st.setdefault(uid, {})
                if d and not rec.get("on") and not rec.get("done"):
                    nxt += fire(cx, who, uid, d, st, [], out, via="chain")
            queue = nxt
        if json.dumps(st, sort_keys=True, ensure_ascii=False, default=str) != before:
            save_state(save.db, who, {"u": st})
    if record:
        for ev in out:
            record({"tag": "v2_unlock", "turn": turn, **{k: v for k, v in ev.items() if k in ("who", "id", "op", "name", "why", "via", "errors")}})
            for sw in ev.get("switches") or []:           # MARKSW 1.8 · who switched which mark, because of what
                record({"tag": "v2_mark", "turn": turn, **sw, "unlock": f"{ev['who']}:{ev['id']}"})
    return out


def judge(save, who, uid, key, turn) -> bool:
    """🟡 the Auditor's `cond` label: the judge node `key` of `who`'s unlock `uid` happened this turn."""
    d = defs(save.db, who).get(uid)
    if not d or key not in dict(C.judges(d.get("when") or {})):
        return False
    st = state(save.db, who)
    u = dict(st.get("u") or {})
    rec = u.setdefault(uid, {})
    if rec.get("on") or rec.get("done"):
        return False
    rec.setdefault("mem", {}).setdefault("judge", {})[key] = int(turn)
    save_state(save.db, who, {"u": u})
    return True


def watch(save, present, now_min: int) -> list:
    """[(who, uid, key, text)] the 🟡 judge lines the Auditor is asked about this turn: their owner is in the scene,
    the unlock has not fired, the line not yet seen — at most watch_max (UNLK 7.2 · the cost)."""
    out = []
    for who in present:
        ds = defs(save.db, who)
        if not ds:
            continue
        st = state(save.db, who).get("u") or {}
        for uid, d in ds.items():
            rec = st.get(uid) or {}
            if rec.get("on") or rec.get("done") or locked(save.db, who, uid):
                continue
            seen = (rec.get("mem") or {}).get("judge") or {}
            for key, text in C.judges(d.get("when") or {}):
                if key not in seen:
                    out.append((who, uid, key, text))
    return out[: int(table()["watch_max"])]


# ── the author's view: progress · would it fire now · conflicts ──────────────────────────────────────
def progress(save, who, now_min: int, uid=None) -> list:
    """[{id, name, on, done, at, when_th, then_th, leaves: [trace], now}] — read on a copy of the memory, writes nothing."""
    cx = V.Cx(save, now_min)
    st = state(save.db, who).get("u") or {}
    out = []
    for u, d in defs(save.db, who).items():
        if uid and u != uid:
            continue
        rec = st.get(u) or {}
        mem = json.loads(json.dumps(rec.get("mem") or {}))
        trace = []
        now = C.ev(cx, d.get("when") or {}, who, d.get("toward"), mem, trace=trace)
        out.append({"id": u, "name": d.get("name") or u, "toward": d.get("toward"), "on": bool(rec.get("on")),
                    "done": bool(rec.get("done")), "at": rec.get("at"), "turn": rec.get("turn"), "why": rec.get("why"),
                    "when_th": C.words(d.get("when") or {}, save),
                    "then_th": [E.words(e, save) for e in d.get("then") or [] if isinstance(e, dict)],
                    "tier": "yellow" if C.judges(d.get("when") or {}) else "green",
                    "leaves": trace, "now": now})
    return out


def leaf_words(t: dict, save=None) -> str:
    nm = (lambda a: save.name(a) if save and a else a or "")
    if "v" in t:
        lab = V.label(t["v"]) + (f"→{nm(t['to'])}" if t.get("to") else "")
        cur = "ไม่มีค่า" if t.get("cur") is None else V.show(V.as_num(t["cur"]) if V.as_num(t["cur"]) is not None else t["cur"])
        want = " ".join(f"{C.OP_TH.get(o, o)}{x}" for o, x in t.get("ops") or [])
        return f"{'✅' if t.get('ok') else '⬜'} {lab} ตอนนี้ {cur}" + (f" (ต้อง {want})" if want else "")
    if "judge" in t:
        return f"{'✅' if t.get('ok') else '🟡'} \"{t['judge']}\" " + ("— ผู้ตรวจเห็นแล้ว" if t.get("ok") else "— รอผู้ตรวจเห็นในฉาก")
    if "hold" in t:
        left = "" if t.get("since") is None else f" (ค้างมา {max(0, int(t['now']) - int(t['since']))}/{t['hold']} นาที)"
        return f"{'✅' if t.get('ok') else '⬜'} ค้างไว้{left}"
    if "seq" in t:
        return f"{'✅' if t.get('ok') else '⬜'} ลำดับ {t['at']}/{t['seq']}"
    for mv in ("rise", "fall"):
        if mv in t:
            return f"{'✅' if t.get('ok') else '⬜'} {mv} จาก {t.get('base')} → {t.get('cur')} (ต้อง {t.get('n')})"
    if "within" in t:
        return f"{'✅' if t.get('ok') else '⬜'} ภายในช่วง"
    if "c" in t:
        return f"{'✅' if t.get('ok') else '⬜'} [{t['c']}]"
    return ""


def def_errors(d: dict, *, mature: bool, cx=None, who=None, ids=()) -> list:
    if not isinstance(d, dict):
        return ["not an object"]
    errs = []
    has_to = bool(d.get("toward"))
    if d.get("toward") and cx is not None and d["toward"] != PC and d["toward"] not in cx.save.actors:
        errs.append(f"toward {d['toward']!r}: nobody with that id")
    errs += C.errors(d.get("when"), mature=mature, has_to=has_to, cx=cx, who=who)
    if d.get("undo"):
        errs += ["undo: " + x for x in C.errors(d["undo"], mature=mature, has_to=has_to, cx=cx, who=who)]
    then = d.get("then")
    if not isinstance(then, list) or not then:
        errs.append("then: needs at least one effect")
    for e in then or []:
        errs += E.errors(e, mature=mature, has_to=has_to, ids=ids, cx=cx, who=who)
    if d.get("show", "hidden") not in SHOWS:
        errs.append(f"show: one of {SHOWS}")
    return errs


def conflicts(ds: dict) -> list:
    """Clashes between the unlocks of one person: a floor above a cap on the same value · a chain that loops back."""
    out = []
    lim = {}
    for uid, d in ds.items():
        for e in d.get("then") or []:
            if isinstance(e, dict) and e.get("kind") in ("floor", "cap"):
                lim.setdefault((e.get("v"), e.get("to") or d.get("toward")), []).append((uid, e["kind"], V.as_num(e.get("n"))))
    for (v, to), rows in lim.items():
        fl = [(u, n) for u, k, n in rows if k == "floor" and n is not None]
        cp = [(u, n) for u, k, n in rows if k == "cap" and n is not None]
        for uf, nf in fl:
            for uc, nc in cp:
                if nf > nc:
                    out.append(f"{uf} ตั้ง {v} ไม่ต่ำกว่า {nf} แต่ {uc} ตั้งไม่เกิน {nc} — ถ้าติดทั้งสองอัน ค่าจะชนกัน")
    # UNLK2 · two unlocks that change the same hours (or the same place function / job / side) — the later one wins
    from .routine import hm
    rt = []
    for uid, d in ds.items():
        for e in d.get("then") or []:
            if not isinstance(e, dict):
                continue
            if e.get("kind") == "routine":
                for sl in e.get("slots") or []:
                    try:
                        rt.append((uid, str(sl.get("days") or "all"), hm(sl.get("from", 0)), hm(sl.get("to", 24))))
                    except Exception:
                        pass
                for fn in e.get("places") or {}:
                    rt.append((uid, "places", fn, fn))
            if e.get("kind") in ("home", "job", "faction"):
                rt.append((uid, e["kind"], 0, 0))
    said = set()
    for i, (u1, d1, a1, b1) in enumerate(rt):
        for u2, d2, a2, b2 in rt[i + 1:]:
            if u1 == u2 or (u1, u2) in said:
                continue
            if d1 in ("places", "home", "job", "faction"):
                hit = d1 == d2 and a1 == a2
            else:
                hit = d2 not in ("places", "home", "job", "faction") and (d1 == d2 or "all" in (d1, d2)) and a1 < b2 and a2 < b1
            if hit:
                said.add((u1, u2))
                out.append(f"{u1} กับ {u2} เปลี่ยนกิจวัตร/ที่อยู่ช่วงเดียวกัน — ถ้าติดทั้งสองอัน อันที่ติดทีหลังชนะ")
    edges = {u: [e["id"] for e in d.get("then") or [] if isinstance(e, dict) and e.get("kind") == "unlock"]
             for u, d in ds.items()}
    for u, d in ds.items():
        for p in C.paths_in(d.get("when") or {}):
            if p.startswith("unlock."):
                edges.setdefault(p[7:], []).append(u)
    seen = set()

    def loop(u, path):
        if u in path:
            return path[path.index(u):] + [u]
        for v in edges.get(u) or []:
            r = loop(v, path + [u])
            if r:
                return r
        return None
    for u in ds:
        r = loop(u, [])
        if r and frozenset(r) not in seen:
            seen.add(frozenset(r))
            out.append("วนกันเอง: " + " → ".join(r))
    return out


def mark_clashes(db, who, ds: dict) -> list:
    """MARKSW 1.10 · an unlock and a special mark that may pull against each other — the unlock moves a value the mark's
    condition reads (so the mark comes on, or never can, after it fires) and does not already switch that mark · two
    unlocks switching one mark opposite ways (the later wins). Words for the author with the fix offered; never set here."""
    from . import marks as MK
    out = []
    marks = {w: MK.defs(db, w) for w in MK.owners(db)}
    sw_by = {}
    for uid, d in ds.items():
        then = [e for e in d.get("then") or [] if isinstance(e, dict)]
        switched = {(e.get("who") or who, e.get("mark")) for e in then if e.get("kind") in E.MARK_KINDS}
        for e in then:
            if e.get("kind") in E.MARK_KINDS:
                sw_by.setdefault((e.get("who") or who, e.get("mark")), []).append((uid, e["kind"]))
            if not e.get("v") or e.get("kind") not in ("floor", "cap", "set", "push", "speed"):
                continue
            w = e.get("who") or who
            for mid, md in (marks.get(w) or {}).items():
                if (w, mid) in switched or e["v"] not in C.paths_in(md.get("when") or {}):
                    continue
                out.append(f"ปลดล็อก {d.get('name') or uid} [{uid}] ขยับ {e['v']} ที่ป้ายพิเศษ {md.get('name') or mid} [{mid}]"
                           + (f" ของ{w}" if w != who else "") + " ใช้เป็นเงื่อนไข — ถ้าไม่อยากให้ป้ายทำงานหลังปลดล็อกนี้ "
                           f"เพิ่มผล mark_off {{mark: {mid}}} ให้ปลดล็อกนี้ได้")
    for (w, mid), rows in sw_by.items():
        kinds = {k for _u, k in rows}
        if len(kinds) > 1:
            out.append(f"ป้าย {mid} ของ{w}: " + " · ".join(f"{u} {'ปิด' if k == 'mark_off' else 'เปิด'}" for u, k in rows)
                       + " — อันที่ติดทีหลังชนะ")
    return list(dict.fromkeys(out))                  # one unlock moving the value twice (floor + speed) says it once


def _leaves(node):
    if isinstance(node, dict):
        if "v" in node:
            yield node
        for k in ("all", "any"):
            for x in node.get(k) or []:
                yield from _leaves(x)
        for k in ("not", "hold", "within", "rise", "fall"):
            if isinstance(node.get(k), dict):
                yield from _leaves(node[k])
        for x in node.get("seq") or []:
            yield from _leaves(x)


def never_undo(d: dict) -> bool:
    """MKUL MK1d · an undo that can never come true: every leaf a count.* asked to be below / at most a number — a count
    only grows (ข้างบ้าน ฮานะ: undo count.sex.sex < 4 under when ≥ 4). `not`/`fall` wrap it the other way, so only plain
    all/any trees are read."""
    u = d.get("undo")
    if not isinstance(u, dict) or any(k in u for k in ("not", "fall", "rise", "seq", "judge")):
        return False
    ls = list(_leaves(u))
    return bool(ls) and all(str(x.get("v", "")).startswith("count.") and not x.get("days")
                            and any(op in x for op in ("lt", "lte")) and not any(op in x for op in ("gt", "gte", "eq", "ne", "in"))
                            for x in ls)


def mark_on_open(db, who, d: dict, others: dict = None) -> list:
    """MKUL MK1d · `mark_on` aimed at a mark that is on from the start (no start_off, never switched off by another unlock)
    gates nothing (ข้างบ้าน ฮานะ: "after 4 times the masochism wakes" — the mark was live from turn 1). → [(owner, mid, name)]"""
    from . import marks as MK
    off_by = {(e.get("who") or w, e.get("mark")) for w, ds in (others or {}).items() for dd in ds.values()
              for e in dd.get("then") or [] if isinstance(e, dict) and e.get("kind") == "mark_off"}
    out = []
    for e in d.get("then") or []:
        if not isinstance(e, dict) or e.get("kind") != "mark_on":
            continue
        w, mid = e.get("who") or who, e.get("mark")
        md = MK.defs(db, w).get(mid)
        if md and not md.get("start_off") and (w, mid) not in off_by:
            out.append((w, mid, md.get("name") or mid))
    return out


def would_fire(save, who, d: dict, now_min: int) -> tuple:
    """(True|False|None, trace) — this definition read NOW with a fresh memory (before it is saved)."""
    cx = V.Cx(save, now_min)
    trace = []
    return C.ev(cx, d.get("when") or {}, who, d.get("toward"), {}, trace=trace), trace
