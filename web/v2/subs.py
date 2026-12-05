"""SUBSTANCE B1 (11-12) · ยาที่มีฤทธิ์จริง — ทะเบียนต่อโลก · ฤทธิ์อ่านสด · ขนาด/เสพติด/ขาดยา/เกินขนาด

    World/substances/<id>.json   the world's own: {schema:"v2.0", id, name, kind, onset_min, lasts_min, dose_max,
                                 effects:[unlock-shaped rows], sign, addict:{rate}, withdraw:{after_min, effects, sign},
                                 overdose:{above, window_min, effects, sign}}
    data/world/substances.json   the machine's table: kinds · limits · defaults (never a list of drugs)
    Actors/<id>/substances.json  {"active":[entry], "dep":{id:0-100}, "dep_t":min}
                                 entry = {id, at, from, until, by?, how?, item?, overdose?}

Design (แผน BADGEFX-SUBSTANCE B1–B5 · เจ้านาย 11-12):
  · The effect rows are the SAME shape an unlock uses (`kind: speed|floor|cap`, `v`, `x`/`n`) — validated against the
    variable registry (`effects.errors`), never a second language.
  · Read live, never written: `mods()` is asked by the systems that own a value (intim body values · the walker's
    meters), exactly like an unlock's while-effects. A dose expires on its own; nothing has to be put back.
  · onset: an entry exists but does nothing until `from`; until `until` it applies, then it is gone (tick drops it).
  · addiction: `dep` rises by `addict.rate` per dose, falls 1/day of game time. At `withdraw.min_dep` (default 60) and
    no dose for `after_min`, the withdrawal rows apply live — the body wants it, the page says so; it never forces the
    player's choices (the PC's mind is the player's).
  · overdose: one more dose inside `window_min` beyond `dose_max` adds a short adverse entry (`overdose: true`).
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write

DATA = Path(__file__).resolve().parent / "data" / "world" / "substances.json"
_T = None
DEFAULT_DEP = 60                       # a withdrawal threshold when the substance does not set one


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def _dir(db) -> Path:
    return Path(db) / "World" / "substances"


def _fp(db, sid: str) -> Path:
    return _dir(db) / f"{sid}.json"


def _sfp(db, who: str) -> Path:
    return Path(db) / "Actors" / who / "substances.json"


def kinds() -> dict:
    return table().get("kinds") or {}


def limits() -> dict:
    return table().get("limits") or {}


def all_(db) -> dict:
    """{id: def} — the world's own substances."""
    out = {}
    d = _dir(db)
    for fp in sorted(d.glob("*.json")) if d.is_dir() else []:
        one = read(fp, {}) or {}
        sid = str(one.get("id") or fp.stem)
        if one.get("name") or one.get("effects"):
            out[sid] = dict(one, id=sid)
    return out


def get(db, sid):
    return all_(db).get(str(sid or "")) or None


# ── the play state ───────────────────────────────────────────────────────────────────────────────────
def state(db, who: str) -> dict:
    d = read(_sfp(db, who), {}) or {}
    d.setdefault("active", [])
    d.setdefault("dep", {})
    return d


def save_state(db, who: str, st: dict):
    write(_sfp(db, who), {"schema": "v2.0", "active": list(st.get("active") or []),
                          "dep": dict(st.get("dep") or {}), "dep_t": st.get("dep_t"),
                          "last": dict(st.get("last") or {})})


def _now(db, who: str) -> int:
    """The body's own clock, read RAW — never through intim.body(): that one asks the mods, and the mods ask us."""
    try:
        return int((read(Path(db) / "Actors" / who / "intim.json", {}) or {}).get("t_min") or 0)
    except Exception:
        return 0


def tick(db, who: str, now=None) -> dict:
    """Drop what has run out · let the dependence fade 1 a game day. Read-mostly: it only writes when something moves."""
    now = int(now if now is not None else _now(db, who))
    st = state(db, who)
    before = json.dumps(st, sort_keys=True, default=str)
    st["active"] = [e for e in st.get("active") or [] if int(e.get("until") or 0) > now]
    dep = dict(st.get("dep") or {})
    if dep:
        t0 = int(st["dep_t"]) if st.get("dep_t") is not None else now
        days = max(0, (now // 1440) - (t0 // 1440))
        if days:
            dep = {k: max(0, int(v or 0) - days) for k, v in dep.items()}
            dep = {k: v for k, v in dep.items() if v > 0}
            st["dep"], st["dep_t"] = dep, (now // 1440) * 1440
    if json.dumps(st, sort_keys=True, default=str) != before:
        save_state(db, who, st)
    return st


def dose(db, who: str, sid: str, now: int, *, by=None, how="drink", item=None) -> dict:
    """One dose reaching this body → {ok, entry, overdose, def, why}. Writes the state (the only writer here)."""
    d = get(db, sid)
    if not d:
        return {"ok": False, "why": f"no substance {sid!r}"}
    now = int(now)
    st = tick(db, who, now)
    lim = limits()
    if len([e for e in st.get("active") or [] if not e.get("overdose")]) >= int(lim.get("max_active") or 6):
        return {"ok": False, "why": "too many substances at once"}
    onset, lasts = int(d.get("onset_min") or 0), int(d.get("lasts_min") or 60)
    entry = {"id": d["id"], "at": now, "from": now + onset, "until": now + onset + lasts,
             **({"by": by} if by else {}), **({"how": how} if how else {}), **({"item": item} if item else {})}
    od = d.get("overdose") or {}
    win = int(od.get("window_min") or max(1, onset + lasts))
    n = len([e for e in st.get("active") or [] if e.get("id") == d["id"] and now - int(e.get("from") or 0) <= win])
    over = bool(od) and (n + 1) > int(d.get("dose_max") or 1)
    st["active"].append(entry)
    if over:
        st["active"].append({"id": d["id"], "at": now, "from": now, "until": now + int(lim.get("overdose_min") or 30),
                             "overdose": True})
    rate = int((d.get("addict") or {}).get("rate") or 0)
    if rate:
        st["dep"][d["id"]] = min(100, int((st["dep"] or {}).get(d["id"]) or 0) + rate)
    st.setdefault("last", {})[d["id"]] = now
    save_state(db, who, st)
    return {"ok": True, "entry": entry, "overdose": over, "def": d}


def _rows_for(entry: dict, d: dict) -> list:
    if entry.get("overdose"):
        return list((d.get("overdose") or {}).get("effects") or [])
    return list(d.get("effects") or [])


def withdrawing(db, who: str, now=None) -> list:
    """[(sid, def)] — a dependence that is asking for a dose now (no dose inside `after_min`)."""
    now = int(now if now is not None else _now(db, who))
    st = state(db, who)
    defs = all_(db)
    out = []
    for sid, dep in (st.get("dep") or {}).items():
        d = defs.get(sid)
        wd = (d or {}).get("withdraw") or {}
        if not d or not wd or int(dep or 0) < int(wd.get("min_dep") or DEFAULT_DEP):
            continue
        if any(e.get("id") == sid and not e.get("overdose") and int(e.get("until") or 0) > now for e in st.get("active") or []):
            continue
        last = (st.get("last") or {}).get(sid)
        if last is not None and now - int(last) < int(wd.get("after_min") or 720):
            continue
        out.append((sid, d))
    return out


def active(db, who: str, now=None) -> list:
    """[(entry, def)] — what is working on this body now (onset passed, not expired) + withdrawal bodies."""
    now = int(now if now is not None else _now(db, who))
    st = tick(db, who, now)
    defs = all_(db)
    out = []
    for e in st.get("active") or []:
        d = defs.get(e.get("id"))
        if d and int(e.get("from") or 0) <= now < int(e.get("until") or 0):
            out.append((e, d))
    return out


# ── the read-live mods (same shape as unlock.mods) ──────────────────────────────────────────────────
def _apply(out: dict, rows: list, path: str):
    for fx in rows or []:
        if not isinstance(fx, dict) or str(fx.get("v")) != path:
            continue
        k = fx.get("kind")
        if k == "speed":
            x = Fraction(str(fx.get("x") or 1))
            if fx.get("dir", "up") in ("up", "both"):
                out["up"] *= x
            if fx.get("dir", "up") in ("down", "both"):
                out["down"] *= x
        elif k in ("floor", "cap"):
            n = Fraction(str(fx.get("n") or 0))
            if k == "floor":
                out["floor"] = n if out["floor"] is None else max(out["floor"], n)
            else:
                out["cap"] = n if out["cap"] is None else min(out["cap"], n)


def mods(db, who: str, path: str, now=None) -> dict:
    out = {"up": Fraction(1), "down": Fraction(1), "floor": None, "cap": None}
    if not who or not _sfp(db, who).exists():
        return out
    now = int(now if now is not None else _now(db, who))
    for e, d in active(db, who, now):
        _apply(out, _rows_for(e, d), path)
    for _sid, d in withdrawing(db, who, now):
        _apply(out, (d.get("withdraw") or {}).get("effects") or [], path)
    lim = limits()
    lo, hi = Fraction(str(lim.get("speed_min") or 0.1)), Fraction(str(lim.get("speed_max") or 10))
    out["up"], out["down"] = max(lo, min(hi, out["up"])), max(lo, min(hi, out["down"]))
    return out


def mods_all(db, who: str, prefix: str, now=None) -> dict:
    """{rest: mods} for every value under `prefix` any active substance touches — {} when nothing does."""
    if not who or not _sfp(db, who).exists():
        return {}
    now = int(now if now is not None else _now(db, who))
    paths = set()
    for e, d in active(db, who, now):
        for fx in _rows_for(e, d):
            if isinstance(fx, dict) and fx.get("kind") in ("speed", "floor", "cap") and str(fx.get("v") or "").startswith(prefix):
                paths.add(str(fx["v"]))
    for _sid, d in withdrawing(db, who, now):
        for fx in (d.get("withdraw") or {}).get("effects") or []:
            if isinstance(fx, dict) and fx.get("kind") in ("speed", "floor", "cap") and str(fx.get("v") or "").startswith(prefix):
                paths.add(str(fx["v"]))
    return {p[len(prefix):]: mods(db, who, p, now) for p in sorted(paths)}


def held(m: dict, v):
    if not m or (m.get("floor") is None and m.get("cap") is None):
        return v
    try:
        x = Fraction(str(v))
        if m.get("floor") is not None:
            x = max(x, m["floor"])
        if m.get("cap") is not None:
            x = min(x, m["cap"])
        return int(x) if float(x).is_integer() else float(x)
    except Exception:
        return v


def view(db, who: str, now=None) -> list:
    """For the card / the play screen: [{id, name, kind, left, sign, overdose}] + a `withdrawing` row list."""
    now = int(now if now is not None else _now(db, who))
    out = []
    for e, d in active(db, who, now):
        left = max(0, int(e.get("until") or 0) - now)
        out.append({"id": d["id"], "name": d.get("name") or d["id"], "kind": d.get("kind") or "",
                    "left": left, "overdose": bool(e.get("overdose")), "sign": (d.get("overdose") or {}).get("sign") if e.get("overdose") else d.get("sign")})
    for sid, d in withdrawing(db, who, now):
        out.append({"id": sid, "name": d.get("name") or sid, "kind": d.get("kind") or "-", "left": 0,
                    "withdraw": True, "sign": (d.get("withdraw") or {}).get("sign")})
    return out


def def_errors(d, *, mature=True, cx=None, who=None) -> list:
    """What is wrong with a substance file before it is saved (the Wingman room and the tests use this)."""
    from . import effects as E, vars as V
    errs = []
    if not isinstance(d, dict):
        return ["not an object"]
    if not d.get("name"):
        errs.append("name: required")
    if d.get("kind") not in kinds():
        errs.append(f"kind: one of {' '.join(kinds())}")
    for x in ("onset_min", "lasts_min", "dose_max"):
        if d.get(x) is not None:
            try:
                if int(d[x]) < 0:
                    errs.append(f"{x}: must be 0 or more")
            except (TypeError, ValueError):
                errs.append(f"{x}: must be a whole number")
    if not int(d.get("lasts_min") or 0):
        errs.append("lasts_min: required (a dose with no length does nothing)")

    def rows(rs, where):
        out = []
        for fx in rs or []:
            e = E.errors(fx, mature=mature, cx=cx, who=who)
            if isinstance(fx, dict) and fx.get("who") == "pc":
                e = [x for x in e if "PC's" not in x]        # a substance may move the PC's BODY (14.4)
            out += [f"{where}: {x}" for x in e]
            if isinstance(fx, dict) and fx.get("kind") not in ("speed", "floor", "cap"):
                out.append(f"{where}: only speed/floor/cap")
        return out
    errs += rows(d.get("effects"), "effects")
    for w in ("withdraw", "overdose"):
        sec = d.get(w) or {}
        if not isinstance(sec, dict):
            errs.append(f"{w}: an object")
            continue
        errs += rows(sec.get("effects"), w)
    return errs
