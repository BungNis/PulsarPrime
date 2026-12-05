"""v2 · Wingman — take back the last round of a room (เจ้านาย 10-09: v1's undo + regenerate, back on the v2 page).

The unit is the last round the AUTHOR started (a message or a /skill) together with every save round that came after
it (a press of [save] is not something the author said — it belongs to the round before it). Rewinding puts the room
back the way it was before that round (decision 10-09 "ย้อนของที่บันทึกด้วย"):
  · every author-log write a card of those rounds made → undone (apply.undo · newest first · already undone = skipped)
  · every card of those rounds still waiting → rejected
  · the offer those rounds made → "rewound" (never shown open again) · an offer they saved or superseded → open again
  · the rounds themselves → a `kind: rewind` row in the chat log (append-only; chatlog.history() forgets them)
Regenerate = rewind + send the same message again; the page does the second half (`message` / `skill` / `deep` come
back for it).
"""
from datetime import datetime

from . import chatlog


def _rounds(db, room) -> list:
    """The rows a rewind takes now: the last non-save row and everything after it. [] = nothing to take back."""
    rows = chatlog.history(db, room, limit=0)
    for i in range(len(rows) - 1, -1, -1):
        if rows[i].get("kind") != "accept":
            return rows[i:]
    return []


def _offer_ids(rows):
    """→ (made, touched): offers the rounds made · offers they saved (a save round, or "จัดไปเลย" inside a round)."""
    made, touched = set(), set()
    for r in rows:
        if r.get("kind") == "accept":
            if r.get("offer"):
                touched.add(r["offer"])
        elif r.get("offer"):
            made.add(r["offer"])
        for e in r.get("trace") or []:
            if isinstance(e, dict) and e.get("type") == "accepting" and e.get("offer"):
                touched.add(e["offer"])
    return made, touched - made


def _card_ids(rows) -> set:
    """Every card the rounds drew — a row's `cards` is built from its own trace (orchestrator · chat.accept_round)."""
    return {c for r in rows for c in r.get("cards") or [] if c}


def _writes(db, cids) -> list:
    """The author-log rows that wrote one of these cards and still stand (newest first)."""
    from . import apply as AP
    return [r for r in AP.log(db) if r.get("op") != AP.UNDO_OP and r.get("undone_by") is None
            and isinstance(r.get("before"), list) and set(r.get("cards") or []) & cids]


def plan(db, room) -> dict:
    """What a rewind of this room would take — the page asks the author first when `writes` > 0."""
    from . import cards as C
    rows = _rounds(db, room)
    if not rows:
        return {"ok": False, "error": "nothing_to_rewind"}
    head = rows[0]
    cids = _card_ids(rows)
    pend = [c for c in C.pending(db, room) if c.get("id") in cids]
    return {"ok": True, "run": head.get("run"), "runs": [r.get("run") for r in rows],
            "message": head.get("message") or "", "skill": head.get("skill") or None, "deep": bool(head.get("deep")),
            "writes": len(_writes(db, cids)), "pending": len(pend)}


def rewind(db, room, run=None) -> dict:
    """Take the last round back. `run` = the round the page asked about (plan()["run"]); a different last round means
    the page is stale → refused, nothing touched. AuthorTurnInFlight (a play turn is running) rises before any change."""
    from . import apply as AP, chat as CH, cards as C
    import web.app as A
    p = plan(db, room)
    if not p.get("ok"):
        return p
    if run is not None and run != p["run"]:
        return {"ok": False, "error": "stale", "run": p["run"]}
    rows = _rounds(db, room)
    cids = _card_ids(rows)

    undone, failed = [], []
    for w in _writes(db, cids):                           # newest first — two writes on one key unwind in order
        try:
            res = AP.undo(db, w["seq"])
        except A.AuthorTurnInFlight:
            if not undone:
                raise                                     # nothing changed yet → the route says 409, the author retries
            failed.append({"seq": w["seq"], "error": "turn_in_flight"})
            continue
        (undone if res.get("ok") else failed).append({"seq": w["seq"], "error": res.get("error")})

    if undone:                                            # RSET 10-13 · a stale value naming a removed thing → unlinked
        try:
            from web.v2 import refs as REFS
            REFS.sweep(db)
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.rewind.sweep", e)

    pend = [c["id"] for c in C.pending(db, room) if c.get("id") in cids]
    if pend:
        AP.reject(db, pend)

    made, touched = _offer_ids(rows)
    for oid in made:
        if CH.get_offer(db, oid):
            CH.set_status(db, oid, "rewound")
    reopen = set(touched)
    reopen.update(k for k, o in CH._offers(db).items()
                  if o.get("status") == "superseded" and o.get("superseded_by") in made)
    for oid in reopen:
        o = CH.get_offer(db, oid)
        if o and o.get("status") != "rewound":
            CH.set_status(db, oid, "open")

    chatlog.append(db, room, {"kind": "rewind", "at": datetime.now().isoformat(timespec="seconds"),
                              "runs": p["runs"], "undone": [u["seq"] for u in undone], "rejected": pend})
    return {"ok": not failed, "run": p["run"], "runs": p["runs"], "message": p["message"], "skill": p["skill"],
            "deep": p["deep"], "undone": len(undone), "rejected": len(pend), "failed": failed,
            "reopened": sorted(o for o in reopen if (CH.get_offer(db, o) or {}).get("status") == "open"),
            "error": None if not failed else "undo_failed"}


# ─── 10-16 rewindto · "ย้อนกลับมารอบนี้" (เจ้านาย: ย้อนหลายรอบในครั้งเดียว ไม่ต้องกดทีละอัน) ─────────────────────
# Round R stays (with the [save] rounds that belong to it); every round after it goes. It is rewind() repeated until
# R is the last round — so each step is the same door one press of ย้อนกลับ takes (saves undone · cards rejected ·
# offers rewound/reopened · a `kind: rewind` row), and N presses and one jump end in the same place.

def _after(db, room, keep):
    """The rows after round `keep` (its own save rounds stay with it). None = no such round in this room."""
    rows = chatlog.history(db, room, limit=0)
    i = next((k for k, r in enumerate(rows) if r.get("run") == keep and r.get("kind") != "accept"), None)
    if i is None:
        return None
    j = i + 1
    while j < len(rows) and rows[j].get("kind") == "accept":
        j += 1
    return rows[j:]


def plan_to(db, room, keep) -> dict:
    """What going back to round `keep` would take — rounds · saves undone · cards rejected (the page asks first)."""
    from . import cards as C
    rows = _after(db, room, keep)
    if rows is None:
        return {"ok": False, "error": "not_found"}
    if not rows:
        return {"ok": False, "error": "nothing_after"}
    cids = _card_ids(rows)
    return {"ok": True, "keep": keep, "rounds": sum(1 for r in rows if r.get("kind") != "accept"),
            "writes": len(_writes(db, cids)), "pending": sum(1 for c in C.pending(db, room) if c.get("id") in cids)}


def rewind_to(db, room, keep) -> dict:
    """Take back every round after `keep`, newest first, one rewind() at a time. A step that fails stops the walk —
    what was already taken back stays taken back (the page redraws from the server). AuthorTurnInFlight before the
    first step rises (nothing changed → 409); after it, the walk stops and says so."""
    import web.app as A
    p = plan_to(db, room, keep)
    if not p.get("ok"):
        return p
    undone = rejected = steps = 0
    for _ in range(p["rounds"] + 1):                      # bounded: never more steps than rounds it planned
        q = plan(db, room)
        if not q.get("ok") or q["run"] == keep:
            break
        try:
            res = rewind(db, room, q["run"])
        except A.AuthorTurnInFlight:
            if not steps:
                raise
            return {"ok": False, "error": "turn_in_flight", "steps": steps, "undone": undone, "rejected": rejected}
        steps += 1
        undone += res.get("undone", 0)
        rejected += res.get("rejected", 0)
        if not res.get("ok"):
            return {"ok": False, "error": res.get("error") or "undo_failed", "steps": steps,
                    "undone": undone, "rejected": rejected, "failed": res.get("failed")}
    return {"ok": True, "keep": keep, "steps": steps, "undone": undone, "rejected": rejected}
