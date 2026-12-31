"""v2 · Wingman skill world/calendar (8B · /เวลา) — the world's calendar AND the story's start date, in the one file v2
names dates from: World/calendar.json {week[7], week_start, months[{name, days}], year{start, era}, start{month, day}}
(worldcal.date_of · routine.calendar). The opening's date lives here, not in World/opening.json (see world/opening).

Decide first: a world with a calendar of its own gets one; a real-world setting gets the real months in the story's
language. A start date the author never gave or implied is NOT invented as a "fact" (worldcal: a made-up date is a fact
nobody stated) — year/start stay null and the story counts days until someone names one. `recurring`/`special`
belong to routines and the schedule (not this skill). Changing months or the start date re-dates the whole story
→ big cards (confirmed one by one) — once play has begun; before the first turn nothing is dated yet (10-09).
"""

from pathlib import Path

ID = "calendar"
ROOM = "world"
NAME = {"th": "เวลา", "en": "calendar"}
GROUP = {"th": "พื้นที่/เวลา", "en": "Space & time"}
DESC = {"th": "ปฏิทิน · สัปดาห์ · เดือน · ปี · วันเริ่มเรื่อง", "en": "calendar · week · months · year · start date"}
READS = ["meta", "draft:world", "file:World/calendar.json", "opening", "days"]
PROMPT = "world/calendar.txt"
GATE = "white"

FIELDS = ("week", "months", "year", "start", "climate")
_S = lambda n: {"type": "string", "maxLength": n}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["week", "week_start", "months", "year", "start", "note"],
    "properties": {
        "week": {"type": ["array", "null"], "minItems": 7, "maxItems": 7, "items": _S(30)},
        "week_start": {"type": ["integer", "null"], "minimum": 0, "maximum": 6},
        "months": {"type": ["array", "null"], "minItems": 1, "maxItems": 24, "items": {
            "type": "object", "additionalProperties": False, "required": ["name", "days"],
            "properties": {"name": _S(40), "days": {"type": "integer", "minimum": 1, "maximum": 100}}}},
        "year": {"type": ["object", "null"], "additionalProperties": False, "required": ["start", "era"],
                 "properties": {"start": {"type": "integer", "minimum": -100000, "maximum": 100000}, "era": _S(30)}},
        "start": {"type": ["object", "null"], "additionalProperties": False, "required": ["month", "day"],
                  "properties": {"month": {"type": "integer", "minimum": 0, "maximum": 23},
                                 "day": {"type": "integer", "minimum": 1, "maximum": 100}}},
        # V1IN B5 · the world's climate (v1 [CLIMATE]): a preset · the world's own seasons · none (a ship, a station, space)
        "climate": {"type": ["string", "object", "null"]},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": list(FIELDS)},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"week": ["วันอาทิตย์", "วันจันทร์", "วันอังคาร", "วันพุธ", "วันพฤหัส", "วันศุกร์", "วันเสาร์"], "week_start": 0,
           "months": [{"name": "เดือนหิมะ", "days": 30}, {"name": "เดือนน้ำหลาก", "days": 30},
                      {"name": "เดือนเพาะกล้า", "days": 30}, {"name": "เดือนดอกไม้", "days": 30}],
           "year": {"start": 1247, "era": ""}, "start": {"month": 2, "day": 12},
           "note": "ตั้งปฏิทินสี่ฤดูของโลกนี้ เรื่องเริ่มวันที่ 12 เดือนเพาะกล้า ปี 1247 ตามที่ร่างบอก",
           "conflicts": []}

ADDRESS = {
    "week": {"th": "เวลา › วันในสัปดาห์", "en": "Calendar › Weekdays"},
    "week_start": {"th": "เวลา › วันแรกของเรื่อง (วันในสัปดาห์)", "en": "Calendar › Weekday of day one"},
    "months": {"th": "เวลา › เดือน", "en": "Calendar › Months"},
    "year": {"th": "เวลา › ปี", "en": "Calendar › Year"},
    "start": {"th": "เวลา › วันเริ่มเรื่อง", "en": "Calendar › Start date"},
    "climate": {"th": "เวลา › ภูมิอากาศ/ฤดู", "en": "Calendar › Climate & seasons"},
}
FILE = "World/calendar.json"


def _w(key, value, big=False):
    return {"file": FILE, "key": key, "value": value, "address": dict(ADDRESS[key]), "big": big}


def _begun(ctx) -> bool:
    """Has play begun? Only then do months/year/start re-date a story (big cards). A world still being built has no
    dated turn — found on the real model (10-09): a one-press save left the calendar's months waiting for a second OK."""
    try:
        import web.app as A
        return bool(A.all_logged_turns(Path((ctx or {}).get("db"))))
    except Exception:
        return True                                  # unsure → the careful way


def climate_value(c):
    """V1IN B5 · a preset name, or the world's own seasons [{name, month, day, weather?}] — anything else is not written."""
    from web.v2 import climate as CL
    tb = CL.table()
    if isinstance(c, str) and c.strip() in tb["presets"]:
        return c.strip()
    if isinstance(c, dict) and isinstance(c.get("seasons"), list):
        rows = []
        for s in c["seasons"][:8]:
            if not isinstance(s, dict) or not str(s.get("name") or "").strip():
                continue
            try:
                row = {"name": str(s["name"]).strip()[:30], "month": int(s.get("month", 0)), "day": max(1, int(s.get("day", 1)))}
            except (TypeError, ValueError):
                continue
            w = [x for x in s.get("weather") or [] if x in tb["weather"]]
            rows.append(dict(row, **({"weather": w} if w else {})))
        return {"seasons": rows} if rows else None
    return None


_REAL = ("มกราคม กุมภาพันธ์ มีนาคม เมษายน พฤษภาคม มิถุนายน กรกฎาคม สิงหาคม กันยายน ตุลาคม พฤศจิกายน ธันวาคม".split(),
         "january february march april may june july august september october november december".split())
_DOW = {"จันทร์": 0, "อังคาร": 1, "พุธ": 2, "พฤหัส": 3, "ศุกร์": 4, "เสาร์": 5, "อาทิตย์": 6,
        "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3, "friday": 4, "saturday": 5, "sunday": 6}


def real_week_start(cal: dict):
    """SIAMFIX 12-29 · our own calendar has true weekdays: 5 January 1900 was a Friday, the game said Sunday. → the index in `week` of
    the start date's weekday, or None (a world of its own · no year · names we do not know)."""
    import datetime
    try:
        names = [str(m["name"]).strip().lower() for m in cal["months"]]
        if names not in [list(x) for x in _REAL]:
            return None
        y = int(cal["year"]["start"])
        y -= 543 if "พ.ศ" in str(cal["year"].get("era") or "") or y > 2300 else 0
        want = datetime.date(y, int(cal["start"]["month"]) + 1, int(cal["start"]["day"])).weekday()
        for i, w in enumerate(cal["week"]):
            if next((v for k, v in _DOW.items() if k in str(w).lower()), None) == want:
                return i
    except (KeyError, TypeError, ValueError, IndexError):
        pass
    return None


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    big = _begun(ctx)
    week = proposal.get("week")
    if isinstance(week, list) and len(week) == 7 and all(str(x).strip() for x in week):
        out.append(_w("week", [str(x).strip() for x in week]))
    if isinstance(proposal.get("week_start"), int) and 0 <= proposal["week_start"] <= 6:
        out.append(_w("week_start", proposal["week_start"]))
    months = [{"name": str(m.get("name") or "").strip(), "days": int(m.get("days") or 0)}
              for m in proposal.get("months") or [] if isinstance(m, dict)]
    months = [m for m in months if m["name"] and m["days"] > 0]
    if months:
        out.append(_w("months", months, big=big))
    yr = proposal.get("year")
    if isinstance(yr, dict) and isinstance(yr.get("start"), int):
        out.append(_w("year", {"start": yr["start"], "era": str(yr.get("era") or "").strip()}, big=big))
    cl = climate_value(proposal.get("climate"))
    if cl is not None:
        out.append(_w("climate", cl))
    st = proposal.get("start")
    if isinstance(st, dict) and isinstance(st.get("month"), int) and isinstance(st.get("day"), int):
        have = months or (((ctx or {}).get("reads") or {}).get("file:World/calendar.json") or {}).get("months") or []
        # a start date the months cannot hold is dropped, never written (worldcal would wrap it silently)
        if 0 <= st["month"] < len(have) and 1 <= st["day"] <= int(have[st["month"]].get("days") or 0):
            out.append(_w("start", {"month": st["month"], "day": st["day"]}, big=big))
    cal = dict((((ctx or {}).get("reads") or {}).get("file:World/calendar.json") or {}))
    cal.update({w["key"]: w["value"] for w in out})
    ws = real_week_start(cal)
    if ws is not None and ws != cal.get("week_start"):        # the calendar's own arithmetic outranks the model's guess
        out = [w for w in out if w["key"] != "week_start"] + [_w("week_start", ws)]
    return out
