"""V1IN B5 (10-12) · climate → season → the day's weather (v1 app.py climate presets + season weather tables, 2026-08-21).

    World/calendar.json  "climate": "temperate4" | "tropical3" | "dry2" | "none"
                                    | {"seasons": [{"name", "month" (0-based), "day", "weather"?: [codes]}]}
    data/world/climate.json         presets · season words · weather tables

SEASON is derived from the date every time (worldcal.date_of) — nothing stores "it is winter now".
WEATHER is a pure function of (save, story day): drawn once a day from the season's table with the day as the seed,
so a turn replayed, an undo, or two readers can never disagree, and nothing is written to keep it steady.
A world that never said its climate has none (no guess) · "none" = a ship, a station, deep space.
"""
import hashlib, json
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "data" / "world" / "climate.json"


def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def seasons(db) -> list:
    """This world's seasons → [{"name", "month", "day", "weather"}] in calendar order · [] = no climate."""
    from .routine import calendar as _cal
    return _rows(db, (_cal(db) or {}).get("climate"))


def _rows(db, c) -> list:
    """The seasons of one climate spec (a preset code or {"seasons": [...]}) on this world's calendar."""
    from .routine import calendar as _cal
    cal = _cal(db) or {}
    tb = table()
    n = len([m for m in cal.get("months") or [] if int(m.get("days", 0) or 0) > 0])
    if isinstance(c, str):
        rows = []
        for s in tb["presets"].get(c) or []:
            info = tb["seasons"].get(s["code"]) or {}
            m = s["month"] if not n or n == 12 else min(n - 1, round(s["month"] * n / 12))   # scaled onto this year
            rows.append({"name": info.get("th") or s["code"], "month": m, "day": s["day"], "weather": info.get("weather") or []})
    elif isinstance(c, dict):
        rows = [{"name": str(s.get("name") or "").strip(), "month": int(s.get("month", 0) or 0), "day": int(s.get("day", 1) or 1),
                 "weather": [w for w in s.get("weather") or [] if w in tb["weather"]] or list(tb["custom_weather"])}
                for s in c.get("seasons") or [] if isinstance(s, dict) and str(s.get("name") or "").strip()]
    else:
        return []
    return sorted(rows, key=lambda r: (r["month"], r["day"]))


def now(db, day: int, seed: str = "", spec=None) -> dict:
    """{season, weather (code), weather_th} for this story day · {} with no climate or no months to date it by.
    spec = a place's own climate (WEATHERPLACE) · None = the world's."""
    rows = seasons(db) if spec is None else _rows(db, spec)
    if not rows:
        return {}
    from .worldcal import date_of
    d = date_of(db, int(day))
    if "month" not in d:
        return {}
    cur = rows[-1]                                    # before the first start = the last season (the year wraps)
    for r in rows:
        if (d["month"], d["dom"]) >= (r["month"], r["day"]):
            cur = r
    out = {"season": cur["name"]}
    if cur["weather"]:
        w = _draw(cur["weather"], seed, day, cur["name"])
        out.update({"weather": w, "weather_th": (table()["weather"].get(w) or {}).get("th") or w})
    return out


def _draw(codes: list, seed: str, day: int, tag: str) -> str:
    h = int(hashlib.sha1(f"{seed}:{int(day)}:{tag}".encode("utf-8")).hexdigest()[:8], 16)
    return codes[h % len(codes)]


# ── WEATHERPLACE 12-07 · the sky of a place (place.json env.sky, inherited down the tree) ─────────────────────────
KINDS = ("world", "climate", "fixed", "vacuum", "controlled")


def sky_clean(raw):
    """One validator for env.sky (the map skill uses it too) → the normalized dict, or None (bad/unknown = absent)."""
    if not isinstance(raw, dict) or raw.get("kind") not in KINDS:
        return None
    tb, k = table(), raw["kind"]
    out = {"kind": k}
    if k == "climate":
        c = raw.get("climate")
        if isinstance(c, str):
            if c != "none" and c not in tb["presets"]:
                return None
            out["climate"] = c
        elif isinstance(c, dict):
            ss = [{"name": str(s.get("name") or "").strip()[:30], "month": int(s.get("month", 0) or 0), "day": int(s.get("day", 1) or 1),
                   **({"weather": [w for w in s["weather"] if w in tb["weather"]]} if isinstance(s.get("weather"), list) else {})}
                  for s in c.get("seasons") or [] if isinstance(s, dict) and str(s.get("name") or "").strip()]
            if not ss:
                return None
            out["climate"] = {"seasons": ss}
        else:
            return None
    elif k == "fixed":
        w = raw.get("weather")
        if isinstance(w, str):
            w = [w]
        if not isinstance(w, list):
            return None
        ws = [x.strip()[:30] for x in w if isinstance(x, str) and x.strip()]
        known = [x for x in ws if x in tb["weather"]]
        if not ws or (known and len(known) != len(ws)) or (not known and len(ws) > 1):   # codes list, or one free word
            return None
        out["weather"] = ws
    note = raw.get("note")
    if isinstance(note, str) and note.strip():
        out["note"] = note.strip()[:int(tb["sky"]["note_max"])]
    return out


def sky_of(save, pid: str):
    """(sky, owner id) — the nearest valid env.sky up the tree · a child's own sky replaces the whole parent's · (None, "")."""
    from . import atlas
    for q in atlas.chain(save, pid):
        raw = ((save.places.get(q) or {}).get("env") or {}).get("sky")
        if raw is not None:
            sk = sky_clean(raw)
            if sk:
                return sk, q
    return None, ""


def _spec_none(c) -> bool:
    return c == "none"


def outside(save, pid: str, t_min: int) -> dict:
    """What the sky is at this place on this day → {"word", "line", "season"?, "weather_th"?, "note"?, "kind"} · {} = nobody knows.
    kind "world"/absent with no climate said = unknown · a world climate of "none" = controlled."""
    from .routine import calendar as _cal
    day, tb = int(t_min) // 1440, table()
    sky, owner = sky_of(save, pid)
    k = (sky or {}).get("kind") or "world"
    seed = save.seed()
    spec = None
    if k == "climate":
        spec, seed = sky["climate"], f"{seed}:{owner}"
    elif k == "world":
        spec = None
    if k in ("world", "climate"):
        if spec is None:
            c = now(save.db, day, seed)
            none = _spec_none((_cal(save.db) or {}).get("climate"))
        else:
            c = now(save.db, day, seed, spec)
            none = _spec_none(spec)
        if c:
            return dict(c, kind=k, word=c.get("weather_th") or c["season"], **({"note": sky["note"]} if sky and sky.get("note") else {}))
        if not none:
            return {}
        k = "controlled"
    out = {"kind": k}
    if sky and sky.get("note"):
        out["note"] = sky["note"]
    if k == "fixed":
        ws = sky["weather"]
        w = ws[0] if len(ws) == 1 else _draw(ws, f"{seed}:{owner}", day, "fixed")
        out["word"] = (tb["weather"].get(w) or {}).get("th") or w
        out["line"] = tb["sky"]["fixed_line"].format(w=out["word"])
    else:
        kw = tb["sky"]["kinds"][k]
        out["word"], out["line"] = kw["word"], kw["line"]
    return out


def line(save, pid: str, t_min: int) -> str:
    """The words for the [TIME]/[NOW] line (WEATHERPLACE 12-07: never empty). Outdoors: the season + the day's weather
    (world/climate sky) or the fixed/vacuum/controlled line · indoors: the season + what is outside, short · nowhere
    known: a line that says so (the narrator must not invent weather)."""
    from . import atlas
    sk, tb = outside(save, pid, t_min), table()["sky"]
    if not sk:
        return tb["unknown_line"]
    out = (atlas.inherit(save, pid, "env") or {}).get("outdoor") is True
    if sk["kind"] in ("world", "climate"):
        s = tb["season_line"].format(s=sk["season"])
        if sk.get("weather"):
            s += " · " + (tb["today_line"].format(w=sk["weather_th"]) if out else tb["indoor_line"].format(w=sk["weather_th"]))
    else:
        s = sk["line"] if out else tb["indoor_line"].format(w=sk["word"])
    if out and sk.get("note"):
        s += " · " + sk["note"]
    return s
