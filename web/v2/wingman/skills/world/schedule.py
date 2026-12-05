"""v2 · Wingman skill world/schedule (W9 10-10 · /กำหนดการ) — what the author fixes in time: a delivery due, an
appointment, a ship that arrives, a festival on day 9 — each a card in Schedule/active/wa_<id>.json (schedule.create's
shape, written whole), the one table the clock tab and the turn read (schedule.tick → [DUE]).

Why (10-10 · real use): the author settled "deliver the ore to the Foundry in ~6 days" in the world room and the clock
stayed empty — the world room had no skill that makes a clock card; only the plot room's /เส้นเรื่อง did, and only as a
plot beat. This one makes the card itself, no beat needed.

    when   day = story day (1 = the first day) ± tol days · time "HH:MM" (else the start of that day) — the machine turns
           it into `due_min`/`window` (plot.day_min · the ONE converter); the model never counts minutes
    owner  a person id or "world" · knows_pc = the PC knows of it (a promise he made, a contract) → the screen shows it
    cancel ids of this skill's own cards (wa_*) to close — written as state "cancelled", never deleted (the log keeps it)
A card whose time has already passed in play is not written (said in the note).
"""
import re

ID = "schedule"
ROOM = "world"
NAME = {"th": "กำหนดการ", "en": "schedule"}
GROUP = {"th": "พื้นที่/เวลา", "en": "Space & time"}
DESC = {"th": "กำหนดส่ง · นัดหมาย · ถึงปลายทาง · วันสำคัญ → ขึ้นแท็บนาฬิกา",
        "en": "deadlines · appointments · arrivals · set days → the clock tab"}
READS = ["meta", "actors", "opening", "schedule", "file:World/calendar.json", "days"]
PROMPT = "world/schedule.txt"
GATE = "white"

KINDS = ["deadline", "promise", "arrival", "beat"]
_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["items", "note"],
    "properties": {
        "items": {"type": "array", "maxItems": 12, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "what", "kind", "day"],
            "properties": {"id": _S(40), "what": _S(120), "kind": {"type": "string", "enum": KINDS},
                           "day": {"type": "integer", "minimum": 1, "maximum": 36500},
                           "tol": {"type": "integer", "minimum": 0, "maximum": 30},
                           "time": {"type": ["string", "null"], "maxLength": 5},
                           "owner": _S(40), "knows_pc": {"type": "boolean"}, "on_due": _S(200)}}},
        "cancel": {"type": "array", "maxItems": 12, "items": _S(44)},
        "note": _S(600),
    },
}
EXAMPLE = {"items": [{"id": "ore_to_foundry", "what": "ส่งแร่ซีรีสให้ฟาวน์ดรี", "kind": "deadline", "day": 7, "tol": 0,
                      "time": "12:00", "owner": "world", "knows_pc": True,
                      "on_due": "ผู้รับที่ฟาวน์ดรีรอสินค้า — ถ้ายังไม่ถึงจะเสียค่าปรับ"}],
           "cancel": [], "note": "ตั้งกำหนดส่งแร่วันที่ 7 เที่ยง ตามที่คุยไว้ว่าเดินทางราว 6 วัน"}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def _hhmm(t):
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", str(t or ""))
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import plot as PL, schedule as SCH
    reads = (ctx or {}).get("reads") or {}
    sch = reads.get("schedule") or {}
    now = int(sch.get("now_min") or 0)
    mine = {c["id"]: c for c in sch.get("cards") or [] if str(c.get("id", "")).startswith("wa_")}
    actors = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)} | {"world"}
    t = SCH.table((ctx or {}).get("db"))
    out = []
    for it in proposal.get("items") or []:
        sid, what = slug(it.get("id")), str(it.get("what") or "").strip()
        kind = it.get("kind") if it.get("kind") in KINDS else "deadline"
        if not sid or not what or not isinstance(it.get("day"), int):
            continue
        cid = "wa_" + sid
        tol = max(0, int(it.get("tol") or 0))
        at = _hhmm(it.get("time"))
        if tol:
            w = PL.window({"day": it["day"], "tol": tol})
            due, window = w[0] + int((w[1] - w[0]) * SCH._u(cid, "window", cid)), w
            if at is not None:                       # the time of day holds on whichever day the window picks
                due = due // 1440 * 1440 + at
        else:
            due, window = PL.day_min(it["day"]) + (at or 0), None
        if due <= now and cid not in mine:          # already past in play — a card born overdue would fire at once
            continue
        owner = str(it.get("owner") or "world").strip().lower()
        card = {"schema": "v2.0", "id": cid, "kind": kind, "owner": owner if owner in actors else "world",
                "what": what[:120], "source": "author", "state": "set",
                "grace_min": int(t["kinds"][kind]["grace_min"]),
                "knows": {"pc": bool(it.get("knows_pc")), "chars": [owner] if owner in actors and owner != "world" else []},
                "on_due": {"via": "any", "text": str(it.get("on_due") or what).strip()[:200]},
                "created": {"t_min": now, "turn": 0}, "log": [], "due_min": int(due)}
        if window:
            card["window"] = window
        out.append({"file": f"Schedule/active/{cid}.json", "key": "", "value": card, "big": False,
                    "address": {"th": f"กำหนดการ › {what[:60]} (วันที่ {it['day']}" + (f" {it['time']}" if at is not None else "") + ")",
                                "en": f"Schedule › {sid} (day {it['day']})"}})
    for c in proposal.get("cancel") or []:
        cid = c if str(c).startswith("wa_") else "wa_" + slug(c)
        if cid in mine and mine[cid].get("state") == "set":
            out.append({"file": f"Schedule/active/{cid}.json", "key": "state", "value": "cancelled", "big": False,
                        "address": {"th": f"กำหนดการ › ยกเลิก {mine[cid].get('what', cid)[:60]}", "en": f"Schedule › cancel {cid}"}})
    return out
