"""v2 2.6.3 · recall "append, never drop" — within one scene, what recall already sent stays in the
same order and new finds go on the end; a new scene or a full budget starts over (one full-price turn).

Two failures sit on either side of this: recall that changes every turn sits in layer B and breaks the
cache every turn, while the v1 fix (freeze the block for 10 turns) threw away 74% of what was found
(pulsarprime_recall_freeze). The ruler is found-vs-sent, compared every turn — the comparison nobody
ever made in v1 (telemetry recorded what was PICKED, the frozen file was what was SENT).

    Turn/recall_keep.json   {"scene": <place id>, "items": [[turn, text], …]}   — rewinds with undo
"""
import re
from pathlib import Path

from .. import scene as S

KEEP_FILE = ("Turn", "recall_keep.json")
_LINE = re.compile(r"^\[T(\d+)[^\]]*\]\s?(.*)$")


_TXT_HEADER = re.compile(r"=== TURN \d+ \| [^=\n]*===\s*")      # the .txt archive's header: a wall-clock stamp


def split_block(block: str) -> list:
    """v1 recall_block text → [(turn, item)]. An item starts at "[T12 …] " and runs until the next one —
    a snippet is several lines of the turn's archive. 🩸 The first version kept only the FIRST line of
    each item, which is the archive header "=== TURN 11 | 2026-09-30T01:17:56 ===": measured on the first
    real run, every recalled item was a timestamp and nothing else — no content, and a wall-clock value in
    layer B (rule ⑤, and the cache). The header is dropped; the text of the turn is kept."""
    out, cur = [], None
    for ln in (block or "").splitlines():
        m = _LINE.match(ln)
        if m:
            if cur:
                out.append(cur)
            cur = [int(m.group(1)), ln]
        elif cur is not None:
            cur[1] += "\n" + ln
    if cur:
        out.append(cur)
    items = []
    for t, text in out:
        text = _TXT_HEADER.sub("", text).rstrip()
        body = text.split("]", 1)[1] if "]" in text else ""
        if body.strip():                       # an item that was only the header carries nothing
            items.append((t, text))
    return items


BUILD_KEEP_FILE = ("Turn", "build_keep.json")     # V1IN A2 · the author's build-room words, kept the same way


def keep(db: Path, place: str, found: list, budget_chars: int, file=KEEP_FILE, k: int = 0) -> tuple:
    """found = [(key, line)] this turn → (items to send, stats). Writes the kept list.

    COSTCUT P1 · `k` caps how many items the append lane may hold (the oldest go first). Shorter snippets let more
    items fit the budget; without the cap the lane would quietly grow past what the picker was sized for."""
    fp = Path(db).joinpath(*file)
    cur = S.read(fp, {}) or {}
    items = [tuple(x) for x in cur.get("items") or []] if cur.get("scene") == place else []
    reset = cur.get("scene") != place
    have = {t for t, _ in items}
    new = [(t, ln) for t, ln in found if t not in have]
    merged = items + new
    if sum(len(ln) for _t, ln in merged) > budget_chars:
        merged, reset = list(found), True         # budget full → start over with what was found now
        while merged and sum(len(ln) for _t, ln in merged) > budget_chars:
            merged.pop(0)
    if k and len(merged) > int(k):
        merged = merged[-int(k):]                  # newest k kept · the oldest dropped
    if merged != items or cur.get("scene") != place:
        S.write(fp, {"scene": place, "items": [list(x) for x in merged]})
    sent = {t for t, _ in merged}
    stats = {"found": len(found), "sent_of_found": sum(1 for t, _ in found if t in sent),
             "kept": len(merged), "reset": reset, "chars": sum(len(ln) for _t, ln in merged)}
    return merged, stats


def render(items) -> str:
    return ("[RECALLED — older turns]\n" + "\n".join(ln for _t, ln in items)) if items else ""
