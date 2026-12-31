"""`time` — TSKIP T6 (10-19 · เจ้านาย: "ยืดหยุ่นขึ้น … ผู้เล่นหลายแบบที่ชอบพิมพ์ชิงบรรยาย"): the player's line narrates time
moving on in words the engine's table did not read (v2 has no time judge and no narration debt behind the table — a
miss there was a plain 8-minute turn). The Auditor names where it lands; the machine checks the quote is the player's
own words (a receipt — the model never invents a jump), refuses it when the table already moved the clock, and keeps it
within a day (a longer jump is the pre-skip window's, which only the player's own words open). Order: the player's
words read by the table > this label > the turn's ordinary rate."""
import re

T = "time"
PROMPT_LINE = ("ONLY when the player's line itself narrates time moving on, or orders a skip with no length or hour "
               "(\"ข้ามเวลา\" · \"skip\" — you pick where it lands: the next natural point of the scene, night → next "
               "morning), and the engine did not already move [NOW] to it: to = the hour it lands on (\"HH:MM\" or dawn|morning|noon|afternoon|evening|night|"
               "midnight) · days = 1 only when that hour is on the next day · min = the minutes when the line names only "
               "a length · quote = the player's exact words that say it. Never for time someone plans, remembers or "
               "talks about, never for the scene's own beats")
EXAMPLE = {"t": "time", "to": "evening", "quote": "จนตะเกียงทั้งถนนถูกจุด"}
SOFT_MAX_MIN = 960
QUOTE_MAX = 80
EST_MAX_MIN = 720            # PLAYAID T (12-16) · ceil on an Auditor-estimated elapsed length (12 h)


def schema():
    return {"to": ("opt_text", 12), "days": ("opt_int", 1), "min": ("opt_int", SOFT_MAX_MIN), "quote": ("text", QUOTE_MAX)}


def fix(ev):
    """PLOTFIX 12-26 · a long player line quoted whole lost the entire night (the label was refused for its length). The first
    QUOTE_MAX characters are receipt enough: validate() still checks they are the player's own."""
    q = ev.get("quote")
    if isinstance(q, str) and len(q.strip()) > QUOTE_MAX:
        ev["quote"] = q.strip()[:QUOTE_MAX]


def _squash(t):
    return re.sub(r"\s+", "", str(t or "")).lower()


def validate(ev, bc):
    from ....engine.clock import time_label_min, parse_player_timeskip_ex
    if getattr(bc, "skip_read", False):
        return "the engine already read the player's words as a time skip this turn"
    # PLAYAID T · an unmeasured skip is handed to the Auditor to estimate (bc.time_est) — the table's read is the
    # fallback, not a veto against the label
    if not getattr(bc, "time_est", False) and parse_player_timeskip_ex(bc.player_input, {}, now_clock=bc.now_min % 1440)[2]:
        return "the engine already read the player's words as a time skip this turn"
    q = _squash(ev["quote"])
    # VOICEPLAY V1 (12-22) · /เล่นต่อ hands the PC to the Auditor: the player wrote no words, so a skip the PC takes by
    # their own nature carries no player quote — the receipt rule is for a skip the PLAYER typed
    if not getattr(bc, "carry_on", False) and (len(q) < 2 or q not in _squash(bc.player_input)):
        return "quote is not the player's own words"
    to = ev.get("to")
    if not to and not ev.get("min"):
        return "needs to (where it lands) or min (how long)"
    if to:
        t = time_label_min(to)
        if t is None:
            return f"to {to!r} is not an hour (HH:MM or a part of the day)"
        fw = (t - bc.now_min % 1440) % 1440 or 1440
        if not ev.get("days") and fw > SOFT_MAX_MIN:
            return f"{to} is {fw // 60} h ahead — a time already past today (days=1 if it is the next day)"
    elif ev.get("days"):
        return "days goes with to (the hour on the next day)"
    if bc.claimed("time", "pc"):
        return "one jump per turn"
    return None


def claim(ev, bc):
    bc.claim("time", "pc", ev.get("to") or ev.get("min"))


def apply(ev, bc):
    return [("time", ev)]


def narr(ev, bc):
    return None            # the clock moved before the Narrator writes: [TIME] says it


# ── 12-11 BARESKIP · "ข้ามเวลา" alone (no length, no hour) ──────────────────────────────────────────
# The table reads only a line that says how long or where to ("ข้ามไปจนถึงเช้า"); the bare order was a plain turn with
# the clock standing still (ต้นแบบ 2 (copy) T14: the plan wrote "skip to next morning", no label came, 0 minutes). The
# Auditor picks the landing (the line above + [SKIP_ORDER]); when it still sends none the machine lands it itself.
BARE_ORDER = re.compile(r"^\s*/?\s*(?:ข้าม\s*(?:เวลา)?\s*(?:ไป)?\s*(?:เลย|ที)?|skip(?:\s+time)?|time\s*skip)\s*[.!…~]*\s*$", re.I)
BARE_DAY_MIN = 180            # by day: three hours on (the scene's next stretch) · at night: the next morning


def bare_order(text: str) -> bool:
    return bool(BARE_ORDER.match(str(text or "")))


def bare_fallback(now_min: int) -> dict:
    """The jump when the Auditor sent no `time` label for a bare order: night (20:00–04:59) → morning of the next day
    (or this one, after midnight) · day → BARE_DAY_MIN minutes."""
    h = int(now_min) % 1440 // 60
    if h >= 20:
        return {"t": T, "to": "morning", "days": 1, "quote": "(bare skip)"}
    if h < 5:
        return {"t": T, "to": "morning", "quote": "(bare skip)"}
    return {"t": T, "min": BARE_DAY_MIN, "quote": "(bare skip)"}
