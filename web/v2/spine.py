"""V1IN A5 (10-12) · the story spine — "where has the story got to", for turns older than the prose window.

v1 kept a story digest: a background model call folded old turns into chapters and acts, sent every turn, frozen so the
cache held (memory pulsarprime_recall_freeze · v1 digest freeze key). v2 sent only the last 4-7 turns of prose plus what
recall happened to match, so a long story lost its own thread when the words did not match.

v2 already logs, per turn, everything the plan decided (Eternal_Logs → auditor_output.v2: act.intent · beats · cast · the
place before/after · the clock since V1IN) — so the spine is SORTED BY MACHINE from that log: no model call, no new
store, and an undo of a turn takes its line away with it (the log is what undo rewrites).

    one line per turn   T12 วัน 3 08:40 @ห้องเครื่อง: <intent> — จบ: <beats.end> · กับ <cast>
    a chapter           every `chapter_turns` turns (data/core/spine.json), sent only once complete → frozen bytes
    older chapters      one summary line each (places · people · how it began · where it got to)
    the gap             complete-chapter end → the prose window: sent at the TAIL (changes every few turns)

Every line knows who saw it (the PC + the cast); the Narrator gets only what the PC saw (the knowledge wall), the
Auditor gets everything.
"""
import json
from pathlib import Path

TABLE = Path(__file__).resolve().parent / "data" / "core" / "spine.json"


def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def _cut(s, n) -> str:
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _when(m) -> str:
    if m is None:
        return ""
    m = int(m)
    return f"วัน {m // 1440 + 1} {m % 1440 // 60:02d}:{m % 60:02d}"


def entry(save, t) -> dict | None:
    """One logged turn → {turn, line, seen, place, names, intent, end, now} · None for a turn with no plan (the opening)."""
    v2 = (t.get("auditor_output") or {}).get("v2") or {}
    plan = v2.get("plan") or {}
    if not plan:
        return None
    intent = str((plan.get("act") or {}).get("intent") or "").strip()
    end = str((plan.get("beats") or {}).get("end") or "").strip()
    here, after = v2.get("here"), v2.get("here_after") or v2.get("here")
    place = save.place_name(after) if after else ""
    ids = [c.get("id") for c in plan.get("cast") or [] if c.get("id") and c.get("id") != "pc"]
    names = [save.name(a) for a in ids if a in save.actors]
    when = _when(v2.get("now"))
    line = (f"T{t.get('turn_id')}" + (f" {when}" if when else "") + (f" @{place}" if place else "")
            + (f" (จาก{save.place_name(here)})" if here and after and here != after else "")
            + f": {intent or '-'}" + (f" — จบ: {end}" if end else "") + (f" · กับ {', '.join(names)}" if names else ""))
    return {"turn": int(t.get("turn_id") or 0), "line": _cut(line, table()["line_chars"]), "seen": ["pc"] + ids,
            "place": place, "names": names, "intent": intent, "end": end, "now": v2.get("now")}


def _summary(k, rows, cap) -> str:
    places = list(dict.fromkeys(r["place"] for r in rows if r["place"]))
    names = list(dict.fromkeys(n for r in rows for n in r["names"]))
    days = [r["now"] for r in rows if r["now"] is not None]
    span = f" · วัน {min(days) // 1440 + 1}–{max(days) // 1440 + 1}" if days else ""
    s = (f"บท {k} (T{rows[0]['turn']}–T{rows[-1]['turn']}{span})" + (f" · ที่: {', '.join(places)}" if places else "")
         + (f" · คน: {', '.join(names)}" if names else "") + f" · เริ่ม: {rows[0]['intent'] or '-'}"
         + f" · ล่าสุด: {rows[-1]['end'] or rows[-1]['intent'] or '-'}")
    return _cut(s, cap)


def blocks(save, log: list, window_start: int, who: str) -> tuple:
    """→ (frozen, gap). `log` = every logged turn · `window_start` = the first turn id the caller already shows as prose ·
    who = narrator (only what the PC saw) | auditor (everything). frozen = complete chapters before the window (its bytes
    change only when a chapter completes) · gap = the turns between the last complete chapter and the window."""
    tb = table()
    n, full = max(1, int(tb["chapter_turns"])), max(0, int(tb["full_chapters"]))
    rows = [e for e in (entry(save, t) for t in log or []) if e and e["turn"] < window_start
            and (who == "auditor" or "pc" in e["seen"])]
    if not rows:
        return "", ""
    done = (window_start - 1) // n                    # chapters k=1..done cover turns 1..done*n, all before the window
    chap = {k: [r for r in rows if (r["turn"] - 1) // n + 1 == k] for k in range(1, done + 1)}
    chap = {k: v for k, v in chap.items() if v}
    gap = [r for r in rows if (r["turn"] - 1) // n + 1 > done]
    out = []
    ks = sorted(chap)
    recent = set(ks[-full:]) if full else set()
    for k in ks:
        if k in recent:
            out.append(f"บท {k}\n" + "\n".join(r["line"] for r in chap[k]))
        else:
            out.append(_summary(k, chap[k], tb["summary_chars"]))
    head = ("[STORY SO FAR — the turns before the prose you see, sorted from the game's own log (one line a turn; older "
            "chapters as one line). Settled history: build on it, never re-tell it]") if who == "auditor" else \
           "[เรื่องที่ผ่านมา — ก่อนบทที่เห็นอยู่ เรียงจากบันทึกของเกม (เทิร์นละบรรทัด · บทเก่าบรรทัดเดียว) · เป็นเรื่องที่เกิดแล้ว ห้ามเล่าซ้ำ]"
    frozen = (head + "\n" + "\n".join(out)) if out else ""
    gap_t = ((("[STORY SINCE THE LAST CHAPTER]" if who == "auditor" else "[ต่อจากบทล่าสุด]") + "\n"
              + "\n".join(r["line"] for r in gap)) if gap else "")
    return frozen, gap_t
