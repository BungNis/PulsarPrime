"""WINGREVIEW (12-25 · WINGCLAUDE2 ข้อ 16 18 19) · before a turn that changed something answers, its work is held against what
was asked. What was asked comes from the code (the message · the order's answers and the author's own words · the standing
orders · the task list), and what was made comes from the real cards — never from what the model says it did.
  small work: the same model checks itself ("OK" = the answer already written goes out; no second copy is paid for)
  big work:   a reader that did not build it sees the request, the cards and the lore, and lists what is missing or clashes"""
import json
import re
from pathlib import Path

ON = True
MAX = 2                          # reviews in one job: the work, then what was mended
BIG = 8                          # cards · from here (or a built work order) another reader looks
MADE_MAX, LORE_MAX = 24000, 16000
OK = re.compile(r"^\W*OK\W*$", re.I)
OK_HEAD = re.compile(r"^\W*OK\b[^\w\n]*\n+(?=\s*\S)", re.I)     # … on a line of its own, with the answer under it


def made(loop) -> list:
    return [c for c in loop.cards if c.get("status") != "noop"]


def due(loop) -> bool:
    """One small change of one thing goes out as before: nothing to forget."""
    n = len(made(loop))
    if not ON or loop.asked or loop.reviews >= MAX or n == 0 or n == loop.reviewed_n:
        return False
    from . import orders as OR
    return n > 1 or loop.go or bool(loop.todo) or len(loop.message) > 80 or bool(OR.lines(OR.read(loop.db)))


def big(loop) -> bool:
    return len(made(loop)) >= BIG or (loop.go and len(made(loop)) > 1)


def asked_text(loop, order) -> str:
    """Everything the work must answer to, numbered where the author gave points."""
    from . import orders as OR
    out = [f"THE AUTHOR'S MESSAGE: {loop.message}"]
    if loop.go and order:
        out.append(f"THE WORK ORDER: {order.get('what')}" + (f" — {order['summary']}" if order.get("summary") else ""))
        ans = [f"- {it['q']} → {it['a']}" for it in order.get("items") or [] if str(it.get("a") or "").strip()]
        if ans:
            out.append("THE AUTHOR'S ANSWERS (each must be found in the work):\n" + "\n".join(ans))
        if order.get("edits"):
            from . import agent as AG
            out.append(AG.EDITED + " ‖ ".join(order["edits"][-30:]))
        if order.get("said"):
            out.append("THE AUTHOR'S OWN WORDS: " + " ‖ ".join(order["said"][-12:]))
    ls = OR.lines(OR.read(loop.db))
    if ls:
        out.append("STANDING ORDERS:\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(ls, 1)))
    if loop.todo:
        out.append("THE TASK LIST: " + " · ".join(("[x] " if t["done"] else "[ ] ") + t["text"] for t in loop.todo))
    return "\n".join(out)


def made_text(loop, full=False) -> str:
    """The cards as they are. full = whole values (another reader) · else a line each (the maker knows them)."""
    rows, size = [], 0
    for c in made(loop):
        v = c.get("after")
        v = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        head = f"- {c.get('op')} {c.get('file')} › {c.get('key') or '(whole)'}"
        rows.append(head + (f": {v[:3000]}" if full else f": {v[:90]}"))
        size += len(rows[-1])
        if size > (MADE_MAX if full else 5000):
            rows.append(f"… and {len(made(loop)) - len(rows)} more cards")
            break
    return "\n".join(rows)


def self_text(loop, order) -> str:
    return ("[CHECK] Your answer has not been sent yet. Hold the work against what was asked, point by point.\n"
            + asked_text(loop, order) + "\nTHE CARDS THIS TURN REALLY MADE:\n" + made_text(loop)
            + "\nA point that is missing, only half done, or not as they said → do it with tools now, then write your whole answer "
              "again as if for the first time (the author never saw the first one). Never add what was not asked. If every "
              "point is met, reply with exactly OK and your answer goes out as you wrote it.")


READER = ("You check another writer's work for a story game before the author sees it. You get what the author asked, what the "
          "save already said, and what was made. Report ONLY: (1) something the author asked for that is missing or different; "
          "(2) a fact in the new work that contradicts the author's words, a standing order, the save, or another part of the "
          "new work (dates, ages, places, numbers, who knows or owns what, what is possible in this world). Do the arithmetic. "
          "Quote both sides of a contradiction. Not taste, style, or ideas. An empty field is not a problem unless they asked for "
          "it. Unsure = leave it out. Reply with JSON only: {\"problems\":[\"<file or thing>: <what is wrong, both sides>\"]} — an "
          "empty list when it is sound. At most 8.")


def reader_msgs(loop, order) -> list:
    lore = []
    for f in ("PP_Page/world_setting.md", "World/lore.json", "PP_Page/character_setting.md"):
        try:
            t = (Path(loop.db) / f).read_text(encoding="utf-8")
        except OSError:
            continue
        lore.append(f"## {f}\n{t[:LORE_MAX // 2]}")
    return [{"role": "system", "content": READER},
            {"role": "user", "content": "# WHAT WAS ASKED\n" + asked_text(loop, order) + "\n\n# WHAT THE SAVE SAID BEFORE\n"
             + ("\n".join(lore)[:LORE_MAX] or "(nothing)") + "\n\n# WHAT WAS MADE (each line one change)\n" + made_text(loop, True)}]


def reader_problems(body):
    """→ [problem] · None = the reader did not answer in a form we can use (the job then checks itself)."""
    try:
        t = str(body["choices"][0]["message"].get("content") or "")
        d = json.loads(t[t.index("{"):t.rindex("}") + 1])
        return [str(x).strip()[:500] for x in d["problems"] if str(x).strip()][:8]
    except Exception:
        return None


def reader_text(probs) -> str:
    return ("[CHECK] Your answer has not been sent yet. A reader who saw only the request, the save and your cards found:\n- "
            + "\n- ".join(probs) + "\nLook at each. Right → mend it with tools now. Wrong → leave it. Never add what was not asked. "
            "Then write your whole answer again as if for the first time (the author never saw the first one); do not mention "
            "this check. If none of them is right, reply with exactly OK and your answer goes out as you wrote it.")


def kept_answer(msgs, start) -> dict:
    """The answer an "OK" stands for: the last one written, when nothing was done since. {} = there is none."""
    for m in reversed(msgs[start:]):
        if m.get("role") == "user" and str(m.get("content") or "").startswith("[CHECK]"):
            continue
        return m if m.get("role") == "assistant" and not m.get("tool_calls") else {}
    return {}
