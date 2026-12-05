"""V1IN A1 (10-12) · the skills see the exchange a brief came from, and the machine checks who said what.

Found reading ไซไฟแฟนตาซี 2's world room (docs/reports/v1_vs_v2_ระบบที่ควรนำเข้า_20261012.md): a skill saw only the
offerer's brief, so a brief that said "names not given yet" came back as a 200-row map, and lore entries were marked
`by: author` when the author had typed 106 characters and the Wingman wrote the rest. v1's harvester saw the author's
message and the talker's reply in full, under two rules — [SOURCE_STATUS] (the author said it = established · the AI
expanded it = provisional) and [FAITHFULNESS] (store only what appears in this exchange; not sure = leave it out).

`source` = [{"author": text, "wingman": text}] — the round the offer was made in, plus up to two rounds before it.
"""
import re

SOURCE_ROUNDS = 3                    # this round + the two before it (the brief may lean on what was settled just before)
CAP_NOW, CAP_BEFORE = 12000, 3000    # chars per side: a pasted draft is the source itself · older rounds are context
SHARE_MIN, COVER_MIN = 0.6, 0.4      # `by: author` holds when ≥60% of what the value shares with the exchange is the
                                     # author's words, and ≥40% of the value is in them (calibrated on ไซไฟแฟนตาซี 2: of
                                     # 47 entries marked author, 3 came mostly from the author's own text)

RULE = ("[SOURCE] `source` is the exchange this brief came from: the author's own words and the Wingman's reply. The "
        "brief (`message`) says WHAT to store; the facts come from `source` (and the saved data in `reads`). Store only "
        "what appears there — what the author said, or what the Wingman proposed in that exchange. Not sure = leave it "
        "out. Never fill a field just to complete the form, never invent names, numbers or places that are not there. "
        "Where a value has `by`: author = the author stated it in `source`; wingman = the Wingman proposed it (even when "
        "the author agreed).")

# the files where `by` means WHO SAID IT (the lore book · the races list). Elsewhere `by` is something else — a goal's
# setter (goals.json: author = set from the Wingman), a crime's doer, a child's father — and is never touched here.
SAID_FILES = ("World/lore.json", "World/races.json")

_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def rounds(author_now: str, wingman_now: str, before: list) -> list:
    """The source list: up to two earlier rounds (oldest first) + this one."""
    out = [{"author": str(r.get("author") or "")[:CAP_BEFORE], "wingman": str(r.get("wingman") or "")[:CAP_BEFORE]}
           for r in (before or [])[-(SOURCE_ROUNDS - 1):]]
    return out + [{"author": str(author_now or "")[:CAP_NOW], "wingman": str(wingman_now or "")[:CAP_NOW]}]


def sides(source, message="") -> tuple:
    """(author text, wingman text). No source = a /skill the author typed: the message is the author's own."""
    if not source:
        return str(message or ""), ""
    return ("\n".join(str(r.get("author") or "") for r in source),
            "\n".join(str(r.get("wingman") or "") for r in source))


def _leaves(v) -> list:
    if isinstance(v, str):
        return [v]
    if isinstance(v, dict):
        return [s for k, x in v.items() if k not in ("by", "id", "op", "topic", "core") for s in _leaves(x)]
    if isinstance(v, list):
        return [s for x in v for s in _leaves(x)]
    return []


def said_by_author(value: dict, author: str, wingman: str) -> bool:
    import web.app as A
    text = " ".join(_leaves(value))
    t = set(A._tokenize(text))
    if not t:
        return True
    au, wi = set(A._tokenize(author)), set(A._tokenize(wingman))
    a, w = len(t & au), len(t & (wi - au))
    if set(_NUM.findall(text)) - set(_NUM.findall(author)):
        return False                                      # a number the author never typed is not the author's
    return a / (a + w) >= SHARE_MIN and a / len(t) >= COVER_MIN if a + w else False


def check_by(writes, author: str, wingman: str) -> dict:
    """Every `by: author` inside the writes' values is checked against the author's words; one that is not there
    becomes `by: wingman` (in place). → {"author": n, "wingman": n, "demoted": n}"""
    n = {"author": 0, "wingman": 0, "demoted": 0}

    def walk(v):
        if isinstance(v, dict):
            if v.get("by") == "author" and not said_by_author(v, author, wingman):
                v["by"] = "wingman"
                n["demoted"] += 1
            if v.get("by") in ("author", "wingman"):
                n[v["by"]] += 1
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
    for w in writes or []:
        if isinstance(w, dict) and w.get("file") in SAID_FILES:
            walk(w.get("value"))
    return n
