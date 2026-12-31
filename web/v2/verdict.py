"""LORDFIX 12-29 — a decision the player asked for is given in that turn.

Live (เจ้าเมืองน้อย T18): "the council decides now, do I stay or go" — asked three times, answered three times with a question. The planner's
answer carries one more key, `verdict`: who says what, and what it comes to. The engine only passes the result on as a fact of the turn."""

ASK = ('[VERDICT] Your JSON has one more key, written right BEFORE "act", always with these four parts: "verdict":{"asked":"<the few words of the [PLAYER] line that ask '
       'people to judge, vote, say yes or no, or name their terms, copied>","each":[{"id":"<actor id>","says":"yes|no|only if ...","why":"..."}],"answer":"yes|no",'
       '"result":"<what is now decided, one finished sentence, with its condition if any>"}. No such words in the line: {"asked":"","each":[],"answer":null,"result":""}. '
       'With such words all four are filled: they decide NOW, each out of their own interest and not to please the PC, no question back, no "later", no vote about to begin; '
       'people the same line calls here come in first, and if some are missing those here decide. The say rows of cast carry those answers and beats.end is the result.')
FIX = ('[FIX] The player asked for a decision ("{asked}") and your verdict gives none. Send the same plan again with verdict.each, verdict.answer (yes or no) and verdict.result '
       'filled: those here decide in THIS turn, for their own reasons, with a condition if they want one; the say rows carry it and beats.end is the result.')


def missing(raw) -> str:
    """The words that asked for a decision the plan did not give, else ''."""
    v = raw.get("verdict") if isinstance(raw, dict) else None
    asked = v.get("asked") if isinstance(v, dict) else None
    return " ".join(asked.split())[-160:] if isinstance(asked, str) and asked.strip() and not read(raw) else ""


def read(raw) -> dict | None:
    v = raw.get("verdict") if isinstance(raw, dict) else None
    if not isinstance(v, dict) or str(v.get("answer") or "").strip().lower() not in ("yes", "no") or not isinstance(v.get("result"), str) or not v["result"].strip():
        return None
    each = [{"id": str(r["id"]), "says": " ".join(str(r.get("says") or "").split())[:160]} for r in (v.get("each") if isinstance(v.get("each"), list) else [])
            if isinstance(r, dict) and isinstance(r.get("id"), str) and str(r.get("says") or "").strip()]
    return {"each": each[:6], "result": " ".join(v["result"].split())[:240]}


def fact(tc) -> list:
    """For the Narrator: the answers of those really here, then what was decided."""
    v = read(getattr(tc, "auditor_raw", None))
    if not v or getattr(tc, "fallback", False):
        return []
    here = set(getattr(tc, "present_after", None) or []) | set(getattr(tc, "present", None) or [])
    said = [f"{tc.save.name(r['id'])}: {r['says']}" for r in v["each"] if r["id"] in here]
    if v["each"] and not said:                           # nobody who decided is in the room
        return []
    return ["คำตัดสินที่ต้องพูดออกมาในเทิร์นนี้ (ไม่ถามกลับ ไม่เลื่อน): " + (" / ".join(said) + " → " if said else "") + v["result"]]
