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
    cal = _cal(db) or {}
    c, tb = cal.get("climate"), table()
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


def now(db, day: int, seed: str = "") -> dict:
    """{season, weather (code), weather_th} for this story day · {} with no climate or no months to date it by."""
    rows = seasons(db)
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
        h = int(hashlib.sha1(f"{seed}:{int(day)}:{cur['name']}".encode("utf-8")).hexdigest()[:8], 16)
        w = cur["weather"][h % len(cur["weather"])]
        out.update({"weather": w, "weather_th": (table()["weather"].get(w) or {}).get("th") or w})
    return out


def line(save, pid: str, t_min: int) -> str:
    """The words for the [TIME]/[NOW] line: the season always (when the world has one) · the weather only where the
    place says it is outdoors (env.outdoor true, up the tree) — a room does not get rained on."""
    c = now(save.db, int(t_min) // 1440, save.seed())
    if not c:
        return ""
    s = f"ฤดู: {c['season']}"
    if c.get("weather"):
        from . import atlas
        if (atlas.inherit(save, pid, "env") or {}).get("outdoor") is True:
            s += f" · อากาศวันนี้: {c['weather_th']}"
    return s
