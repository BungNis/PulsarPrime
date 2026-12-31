"""v2 2.3 ⑥ · after-writing check, by machine — never a model call, never an edit to the prose.

It measures what the plan could not stop: a known person named who is not in the scene, a known
place named that is not here, not next door and not where anyone went, a secret's key phrase in the prose. Each
hit is recorded (`v2_postcheck`) for the phase ruler and the later phases' rules; the prose the player
already read is left alone (phase 2 decision: record, do not rewrite).
"""


def check(save, prose: str, *, here: str, present: list, cast_ids: list, moved_to: list, near=(), told=()) -> dict:
    text = prose or ""
    ok_people = {"pc"} | set(present) | set(cast_ids)
    people = sorted(a for a in save.actors if a not in ok_people and save.name(a) and save.name(a) in text)
    ok_places = {here} | set(moved_to) | set(near)      # a neighbour heard through the window is fine
    places = sorted(p for p, d in save.places.items()
                    if p not in ok_places and d.get("name") and d["name"] in text)
    # 6E · a secret the PC has come to know (read in a mind) is no leak when the prose says it
    secrets = sorted({s["id"] for s in save.secrets for k in s.get("keys") or [] if k and k in text
                      and "pc" not in (s.get("known_by") or [])})
    # 5A.3 · a name the PC has not learned, written anyway (outside a line where someone tells it — the Auditor's
    # reveal label is how a told name becomes known; a reveal this turn is passed in `told`)
    from . import reveal as RV
    leak = sorted(a for a in save.npcs() if a not in told and save.name(a) and save.name(a) in text
                  and RV.pc_name(save, a) is None)
    return {"absent_person": people, "other_place": places, "secret": secrets, "name_leak": leak,
            "hits": len(people) + len(places) + len(secrets) + len(leak)}


# V1IN B1 (10-12) · v1 told the Narrator last turn's slip (`PRIOR_ERROR`, from a model check); v2 measures one by
# machine — the closing picture reprinted. Measured on real saves (docs/reports/v1_vs_v2_…_20261012.md): v2 closed
# on material from its last five closes in 11-52% of turns, v1 0-7%. Same ruler as the report: 10-character pieces of
# the last paragraph, a close is a repeat when more than 30% of them were in one of the five closes before it.
CLOSE_GRAM, CLOSE_SHARE, CLOSE_BACK = 10, 0.30, 5


# CLARITY5 C4 · "ถอดซ้ำ" — the prose taking off a part that was already off before this turn. Recorded, never edited;
# a part the turn's own dress label moved is not counted (the file's `turn` is this turn).
UNDRESS_WORDS = ("ถอด", "ปลด", "รูด", "ดึงลง", "หลุด", "เปลือย")


def dress_repeat(save, prose: str, turn: int, ids) -> list:
    """[(who, slot, sentence)] — one per sentence that undresses an already-off part of someone in `ids`."""
    import re
    from . import dress as DR
    sents = [s.strip() for s in re.split(r"(?<=[.!?…。])\s+|\n+", str(prose or "")) if s and s.strip()]
    out = []
    for a in ids:
        d = DR.load(save.db, a)
        if int(d.get("turn") or 0) >= int(turn):         # the file moved this turn: the page may show it
            continue
        for slot, v in (d.get("slots") or {}).items():
            if v != "off":
                continue
            ws = DR.SLOT_WORDS.get(slot) or ()
            for s in sents:
                if any(w in s for w in UNDRESS_WORDS) and any(w in s for w in ws):
                    out.append((a, slot, s[:80]))
                    break
    return out


def dress_mismatch(save, prose: str, turn: int, ids) -> list:
    """DRESS2 · [(who, slot, kind, sentence)] — prose that puts a garment back on while the state says off/open
    (kind=on), or pulls one aside/up while the state says worn (kind=open). Recorded only: the ruler for the
    "ถกขึ้น/ใส่กลับ" gap measured 12-14 (482 pull-up sentences with no label in 2,542 turns)."""
    import re
    from . import dress as DR
    sents = [s.strip() for s in re.split(r"(?<=[.!?…。])\s+|\n+", str(prose or "")) if s and s.strip()]
    out = []
    for a in ids:
        d = DR.load(save.db, a)
        if int(d.get("turn") or 0) >= int(turn):        # the file moved this turn: the page may show it
            continue
        slots = d.get("slots") or {}
        for s in sents:
            dirs = DR.directions(s)
            if not dirs:
                continue
            hit = None
            for slot, v in slots.items():
                ws = DR.SLOT_WORDS.get(slot) or ()
                if not any(w in s for w in ws):
                    continue
                got = DR.resolve_direction(dirs, slots, (slot,))
                if got == "on" and v in ("off", "open"):
                    hit = (a, slot, "on", s[:80]); break
                if got == "open" and v == "worn":
                    hit = (a, slot, "open", s[:80]); break
            if hit:
                out.append(hit)
    return out


def closer(text: str) -> str:
    """The last paragraph that carries prose."""
    paras = [p.strip() for p in (text or "").strip().split("\n") if p.strip()]
    return paras[-1] if paras else ""


def close_repeat(prose: str, before: list) -> str:
    """The longest stretch of this turn's closing paragraph that one of the last CLOSE_BACK closes already used, when
    the close is a repeat — else "". `before` = the earlier turns' prose, oldest first."""
    c = closer(prose)
    if len(c) < CLOSE_GRAM:
        return ""
    grams = [c[i:i + CLOSE_GRAM] for i in range(len(c) - CLOSE_GRAM + 1)]
    best = ""
    for old in before[-CLOSE_BACK:]:
        o = closer(old)
        pool = {o[i:i + CLOSE_GRAM] for i in range(len(o) - CLOSE_GRAM + 1)}
        hit = [g in pool for g in grams]
        if sum(hit) / len(grams) <= CLOSE_SHARE:
            continue
        run = 0
        for i, h in enumerate(hit + [False]):
            if h:
                run += 1
                continue
            if run:
                seg = c[i - run:i - 1 + CLOSE_GRAM]
                if len(seg) > len(best):
                    best = seg
            run = 0
    return best.strip()


# ── วรรค guard (10-12 · เจ้านาย: "ช่วยนับเป็นวรรคด้วยว่าซ้ำไหม — คุกเข่าอยู่บนพื้นเหล็กแม่งก็เขียนอยู่นั่นแหละ") ──────────
# [WORN_PHRASING] seeds are 30 characters and need 3 of 20 turns: a posture ("คุกเข่าอยู่บนพื้นเหล็ก" · 21) or a sound line
# never reaches it. Measured (no model, the logs): v2 long run 26 turns — 88% of turns reused a วรรค of the last three
# ("หลังตรงไม่ขยับ" ×3) · v1 saves 71-100%. A วรรค = the text between spaces/punctuation (Thai writes its phrase breaks as
# spaces); one counts when ≥ WAK_MIN characters and found (whole, inside any วรรค) in ≥ WAK_TURNS of the last WAK_BACK turns.
import re as _re
from collections import Counter as _Counter
WAK_MIN, WAK_BACK, WAK_TURNS, WAK_MAX, WAK_TOTAL, WAK_CORE = 8, 4, 2, 12, 420, 12
_WAK_SPLIT = _re.compile(r'[\s"\'“”‘’…—\-.!?,:;()\[\]*~]+')


def waks(text: str) -> list:
    return [w for w in _WAK_SPLIT.split(text or "") if len(w) >= WAK_MIN]


def _flat(text: str) -> str:
    return "".join(_WAK_SPLIT.split(text or ""))


def worn_waks(before: list, skip=()) -> list:
    """วรรค this narrator already wrote in ≥ WAK_TURNS of its last WAK_BACK turns (oldest first in `before`). Prose
    re-words by a word ("เธอคุกเข่าอยู่บนพื้นเหล็ก" → "เธอยังคุกเข่าอยู่บนพื้นเหล็กเย็นเฉียบ"), so the unit is the longest
    run two วรรค of different turns share (≥ WAK_CORE chars), quoted as the whole วรรค when that is barely longer ·
    a run that is only a name (+ a particle) is skipped · the longest kept when one sits inside another."""
    from difflib import SequenceMatcher
    back = [t for t in before[-WAK_BACK:] if t]
    flats = [_flat(t) for t in back]
    per = [list(dict.fromkeys(waks(t))) for t in back]
    cands = set()
    for i in range(len(per)):
        for j in range(i + 1, len(per)):
            for x in per[i]:
                for y in per[j]:
                    m = SequenceMatcher(None, x, y, autojunk=False).find_longest_match(0, len(x), 0, len(y))
                    if m.size >= WAK_CORE:
                        core = x[m.a:m.a + m.size]
                        whole = min((w for w in (x, y) if len(w) - len(core) <= 6), key=len, default=core)
                        cands.add(whole if sum(1 for f in flats if whole in f) >= WAK_TURNS else core)
    n = _Counter({w: sum(1 for f in flats if w in f) for w in cands})
    names = [x for x in skip if x]
    out = []
    for w, k in sorted(n.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0])):
        if k < WAK_TURNS:
            break
        if any(x in w and len(w) - len(x) < 6 for x in names):
            continue
        if any(w in o for o in out):
            continue
        out = [o for o in out if o not in w]
        if sum(len(o) for o in out) + len(w) > WAK_TOTAL:
            break
        out.append(w)
        if len(out) >= WAK_MAX:
            break
    return out


TIC_BACK, TIC_TURNS, TIC_MAX = 15, 3, 6


def tics(before: list, skip=()) -> list:
    """Short stage directions that come back again and again over a longer stretch than worn_waks looks at (≥ TIC_TURNS of TIC_BACK turns)."""
    n = _Counter(w for t in before[-TIC_BACK:] for w in set(waks(t)) if len(w) <= 30)
    return [w for w, k in n.most_common() if k >= TIC_TURNS and not any(x and x in w and len(w) - len(x) < 6 for x in skip)][:TIC_MAX]


def wak_repeat(prose: str, before: list) -> list:
    """This turn's วรรค already in the turn before it — the ruler the guard is measured by (recorded, never sent)."""
    f = _flat(before[-1]) if before else ""
    return [w for w in dict.fromkeys(waks(prose)) if f and w in f]


# 10-13 SAID (เจ้านาย 'ย้อนสามสี่เทิร์นแล้วเทียบ … คำพูดซ้ำแล้วซ้ำเล่า การบรรยายซ้ำ') · live ไซไฟแฟนตาซี 3 T16-T19: the plan's
# `say` for เรนะ carried the same two lines word for word four turns running ("อย่าคิดว่าฉันยอมง่ายๆ แบบนี้…" · "แค่ครั้งนี้
# อย่าคิดว่ามันจะกลายเป็นเรื่องปกติ") and the prose copied 10-13 วรรค a turn from the last one — with both already in
# [WORN_WAK]. The list asked; nothing enforced. Now: a planned line already said is dropped to its intent (turn.wak_guard),
# the Auditor sees what was said (build.said_block), and a draft that copies is written again once (turn.s5_narrate).
SAID_BACK, SAID_RATIO, SAID_MIN = 3, 0.7, 6
COPY_BACK = 8
REWRITE_WAKS, REWRITE_WAK_MIN = 4, 10      # ≥ 4 copied วรรค of ≥ 10 characters (names never count)
_QUOTE = _re.compile(r'"([^"\n]{4,})"|“([^”\n]{4,})”')


def quotes(text: str) -> list:
    """The spoken lines of a prose turn (straight or curly quotes)."""
    return [a or b for a, b in _QUOTE.findall(text or "")]


def said_again(line, prior) -> str:
    """The earlier line this one repeats (one inside the other, or ≥ SAID_RATIO alike once spaces/punctuation go) — ""."""
    from difflib import SequenceMatcher
    x = _flat(str(line or ""))
    if len(x) < SAID_MIN:
        return ""
    for p in prior or []:
        y = _flat(str(p or ""))
        if len(y) >= SAID_MIN and (x in y or y in x or SequenceMatcher(None, x, y, autojunk=False).ratio() >= SAID_RATIO):
            return str(p)
    return ""


def repeat_hits(prose: str, before: list, player_lines=(), names=()) -> dict:
    """A draft's copying, for the one rewrite: {"waks": วรรค (≥ REWRITE_WAK_MIN, not a piece of a name) already in the last
    turn, "quotes": spoken lines already spoken in the last SAID_BACK turns} — the player's own lines (the prose
    re-renders them) never count."""
    mine = [_flat(x) for x in player_lines if x]
    prior = [q for t in (before or [])[-SAID_BACK:] for q in quotes(t)]
    qs = [q for q in dict.fromkeys(quotes(prose)) if not any(_flat(q) in m or m in _flat(q) for m in mine if m)
          and said_again(q, prior)]
    nm = [_flat(n) for n in names if n]
    # TRUEHEART 12-27 · the one earlier turn it copies most, up to COPY_BACK back: the same player line four turns later (coffee
    # for three) brought the same breakfast word for word. Any single turn, never the sum: 2 of 197 live turns would be rewritten.
    near = max((wak_repeat(prose, [b]) for b in (before or [])[-COPY_BACK:]), key=len, default=[])
    ws = [w for w in near
          if len(w) >= REWRITE_WAK_MIN and not any(w in n or (n in w and len(w) - len(n) < 6) for n in nm)]
    return {"waks": ws, "quotes": qs}


def same_pos(a, b) -> bool:
    """Two posture lines say the same thing (one inside the other, or ≥ 75% alike once spaces/punctuation go)."""
    from difflib import SequenceMatcher
    x, y = _flat(str(a or "")), _flat(str(b or ""))
    return bool(x and y) and (x in y or y in x or SequenceMatcher(None, x, y).ratio() >= 0.75)

