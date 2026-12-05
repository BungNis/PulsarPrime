"""v2 phase 6 · 6B.6 — the world's calendar as words: weekday · day of the month · month · year (plan UI 2: the clock and
calendar on the top edge). ONE reader, used by the screen and by anything that names a date — the whenbar lesson: two
builders of one date disagree (the v1 drawer said 13/03/0365 while the campaign page said 13/03/2465).

    World/calendar.json   {"week": [7 names, the first = weekday 0], "week_start": n, "months": [{"name", "days"}],
                           "year": {"start": n, "era": ""}, "start": {"month": i (0-based), "day": d (1-based)},
                           "special": [...], "recurring": [...]}   (special/recurring belong to routine/schedule)
A world with no months is counted in story days only ("วันที่ 3") — no year the story never named (a made-up
Gregorian date would be a fact nobody stated).
"""
from .routine import calendar as _cal


def date_of(db, day: int) -> dict:
    cal = _cal(db)
    day = int(day)
    out = {"day_n": day + 1, "story": f"วันที่ {day + 1} ของเรื่อง"}
    week = cal.get("week") or []
    if len(week) == 7:
        out["dow"] = (day + int(cal.get("week_start", 0))) % 7
        out["dow_name"] = week[out["dow"]]
    months = [m for m in cal.get("months") or [] if int(m.get("days", 0)) > 0]
    if months:
        st = cal.get("start") or {}
        m, d = int(st.get("month", 0)) % len(months), int(st.get("day", 1)) - 1
        y = int((cal.get("year") or {}).get("start", 1))
        left = day
        while True:                                   # walk month by month (years of a few months each: cheap)
            room = int(months[m]["days"]) - d
            if left < room:
                d += left
                break
            left -= room
            d = 0
            m += 1
            if m == len(months):
                m, y = 0, y + 1
        out.update({"month": m, "month_name": months[m]["name"], "dom": d + 1, "month_days": int(months[m]["days"]),
                    "year": y, "era": (cal.get("year") or {}).get("era") or ""})
        out["text"] = f"{d + 1} {months[m]['name']} ปี {y}" + (f" {out['era']}" if out["era"] else "")
    else:
        out["text"] = out["story"]
    return out


def month_days(db, day: int) -> list:
    """The story days of the month that `day` falls in → [(story day, day of month)] — for the calendar that pops up.
    A world with no months: the week (or 7 days) around `day`."""
    d = date_of(db, day)
    if "month" not in d:
        start = int(day) - (d.get("dow", int(day) % 7))
        return [(x, x + 1) for x in range(max(0, start), max(0, start) + 7)]
    first = int(day) - (d["dom"] - 1)
    return [(first + i, i + 1) for i in range(d["month_days"])]


def week_short(db) -> list:
    """The weekday names for the head of the month grid, short ("วันพุธ" → "พุธ", cut at 3 letters) — [] with no week."""
    week = _cal(db).get("week") or []
    return [str(w).replace("วัน", "", 1)[:3] for w in week] if len(week) == 7 else []


def story_days(db, now_day: int = None) -> dict:
    """10-14 CHK ② · the story-day ↔ date table the Wingman reads ("days"). The calendar file holds the start month as a
    0-based index — the model read {"month":1,"day":5} as 5 January (the engine: 5 February) and then took the "5" of
    the date as story day 5: every card it put on the clock sat 4 days late. Here the dates are words, never indexes."""
    d1 = date_of(db, 0)
    out = {"rule": "day = the STORY day (1 = the first day of play = day1). A calendar date → its story day by this table; "
                   "the day of the month is never the story day.",
           "day1": d1["text"] if "month" in d1 else "(no calendar: days are counted only)"}
    if now_day:
        out["today"] = {"day": int(now_day), "date": date_of(db, int(now_day) - 1)["text"]}
    if "month" not in d1:
        return out
    marks, seen = [[n + 1, date_of(db, n)["text"]] for n in range(7)], set()
    for n in range(7, 400):                         # then the first day of every month for about a year
        dt = date_of(db, n)
        if dt["dom"] == 1 and (dt["month"], dt["year"]) not in seen:
            seen.add((dt["month"], dt["year"]))
            marks.append([n + 1, dt["text"]])
    out["marks"] = marks
    return out
