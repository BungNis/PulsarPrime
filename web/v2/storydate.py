"""WLDATE 12-30 (เจ้านาย: "ถ้าอิงประวัติศาสตร์ฉันยังต้องมานั่งกรอกปฏิทินอีกหรอ") — the first day of a story set in our own past, put into
World/calendar.json by the game: the real months, their days, the true weekday. The author fills nothing in; at most they are asked the year.

    known(db) → "1900-01-01" | ""                 the first day, when the calendar really names a year
    find(db, ask) → {"year", "month", "day"}, each or None   read out of what the author wrote (one short model call)
    lay(db, year, month, day) → ISO | ""            only what the calendar lacks is written; a value that is there stays
    change(db, iso) → ISO | ""                      the author's own date, over whatever stands

Written through the Wingman's cards (one row in the author log, undoable), never beside them.
"""
import json
import secrets
from datetime import date
from pathlib import Path

from .scene import read

PROMPT = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Worldline" / "when.txt"
WEEK = {"Thai": ["วันอาทิตย์", "วันจันทร์", "วันอังคาร", "วันพุธ", "วันพฤหัสบดี", "วันศุกร์", "วันเสาร์"],
        "English": ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]}
DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)        # the engine's year has no February 29
YEAR_MIN, SAID_CHARS = 100, 6000


def _cal(db) -> dict:
    c = read(Path(db) / "World" / "calendar.json", {})
    return c if isinstance(c, dict) else {}


def _whole(v) -> bool:
    return type(v) is int


def known(db) -> str:
    """worldcal takes year 1 for a calendar that names none: that is not a date."""
    from .chronicle import date_of
    c = _cal(db)
    if not c.get("months") or not isinstance(c.get("year"), dict) or not _whole(c["year"].get("start")):
        return ""
    try:
        return date_of(db, 0)
    except (KeyError, TypeError, ValueError):
        return ""


def words(db) -> str:
    """The first day as the card says it: "1 มกราคม ค.ศ. 1900" · "" when it is not known."""
    from . import worldcal as WC
    if not known(db):
        return ""
    d = WC.date_of(db, 0)
    return " ".join(str(x) for x in (d["dom"], d["month_name"], d.get("era"), d["year"]) if x not in ("", None))


def common(y) -> int | None:
    """A year as people type it (2443 of the Buddhist Era = 1900) → common era, not later than today."""
    if not _whole(y):
        return None
    now = date.today().year
    y = y - 543 if y > now else y
    return y if YEAR_MIN <= y <= now else None


def _said(db) -> str:
    """The author's own lines to the Wingman, the latest last."""
    from .wingman.agent import thread_rows
    rows = [str(r.get("message") or "").strip() for r in thread_rows(db) if isinstance(r, dict)]
    return "\n".join("- " + x for x in rows if x)[-SAID_CHARS:]


def find(db, ask, focus: str = "") -> dict:
    from .worldline_src import _draft
    m = read(Path(db) / "Meta.json", {}) or {}
    c = _cal(db)
    r = ask([{"role": "system", "content": PROMPT.read_text(encoding="utf-8").strip()}, {"role": "user", "content": "\n".join([
        "[FOCUS] " + (focus or "-"), "[DRAFT] " + (str(m.get("era") or "") + "\n" + _draft(db)).strip(),
        "[CALENDAR SO FAR] " + json.dumps({k: c[k] for k in ("year", "start") if c.get(k)}, ensure_ascii=False),
        "[AUTHOR]\n" + (_said(db) or "-"), "Write the JSON only."])}])
    r = r if isinstance(r, dict) else {}
    y = common(r.get("year"))
    mo = r.get("month") if _whole(r.get("month")) and 1 <= r["month"] <= 12 else None
    d = r.get("day") if mo and _whole(r.get("day")) and 1 <= r["day"] <= 31 else None
    return {"year": y, "month": mo, "day": d}


def _confirm(db, writes: list, own=False) -> bool:
    """Through the one door every author write takes. `own` = the author's word: it goes over what stands, and is stamped theirs."""
    from .wingman import apply as AP, cards as CARDS
    cards = [c for c in CARDS.build(db, writes, skill="calendar", room="world", run="wl_" + secrets.token_hex(3)) if c["status"] != "noop"]
    if not cards:
        return True
    ids = [c["id"] for c in cards]
    CARDS.add(db, cards)
    try:
        return all(r.get("ok") for r in AP.confirm(db, ids, edits={c["id"]: c["after"] for c in cards} if own else None))
    finally:
        CARDS.drop(db, ids)                                # a refused one does not wait on the author's screen


def _writes(cal: dict, y: int, mo: int, d: int, lang: str) -> dict:
    """The whole calendar of that date, the keys that stand kept as they are where they can be."""
    from .wingman.skills.world import calendar as SK
    lang = "Thai" if lang == "Thai" else "English"
    months = cal.get("months") or [{"name": n if lang == "Thai" else n.capitalize(), "days": k} for n, k in zip(SK._REAL[0 if lang == "Thai" else 1], DAYS)]
    era = str((cal.get("year") or {}).get("era") or ("ค.ศ." if lang == "Thai" else "")) if isinstance(cal.get("year"), dict) else ("ค.ศ." if lang == "Thai" else "")
    new = {"week": cal.get("week") or WEEK[lang], "months": months, "year": {"start": y + (543 if "พ.ศ" in era else 0), "era": era},
           "start": {"month": mo - 1, "day": min(d, int(months[mo - 1]["days"]))}}
    ws = SK.real_week_start(new)
    if ws is not None:
        new["week_start"] = ws
    return new


def _put(db, y, mo, d, own) -> str:
    from .wingman.skills.world import calendar as SK
    cal = _cal(db)
    if cal.get("months") and len(cal["months"]) != 12:
        return ""                                          # a world with months of its own: no real date stands on it
    lang = (read(Path(db) / "Meta.json", {}) or {}).get("narration_lang") or "Thai"
    new = _writes(cal, y, mo, d, lang)
    out = [SK._w(k, v) for k, v in new.items() if cal.get(k) != v]
    return known(db) if _confirm(db, out, own) else ""


def lay(db, year: int, month=None, day=None) -> str:
    """The calendar the game sets by itself. A start day the author gave stays; nothing said of the day → 1 January."""
    have = known(db)
    if have:
        return have
    st = _cal(db).get("start")
    if isinstance(st, dict) and _whole(st.get("month")) and _whole(st.get("day")) and 0 <= st["month"] < 12:
        month, day = st["month"] + 1, st["day"]
    return _put(db, year, month or 1, day or 1, False)


def change(db, iso: str) -> str:
    try:
        d = date.fromisoformat(str(iso or ""))
    except ValueError:
        return ""
    return _put(db, d.year, d.month, d.day, True) if common(d.year) == d.year else ""


def begun(db) -> bool:
    """Once a turn is played, another first day would date the whole story anew: not from this card."""
    from .wingman.skills.world.calendar import _begun
    return _begun({"db": str(db)})
