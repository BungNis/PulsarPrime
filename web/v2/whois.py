"""LORDFIX 12-29 — a person of the story who is not in this scene but whom the player's line names.

Live (เจ้าเมืองน้อย T10-T12): "send for Count Osvin" — he had a card, four minutes away, but [ELSEWHERE] prints main people only and [ELIGIBLE]
only next door, so the planner had never heard of him: he took three turns to come, and then came as a SECOND Osvin through `promote`.

    named(tc)            who the player's last two lines name, alive, not here → [id]
    line(tc)             [NAMED] for the planner: the id, the way, and that the card is to be used
    near(tc)             those of them who can be here within the turn → they may `enter`
    into_labels(tc, raw) a promote of someone who already has a card → that card walks in (every id in the answer follows)
"""
import re

from . import atlas, away, brain
from . import lifecycle as LC
from . import reveal as RV
from .scene import PC

NEAR_MIN = 60                    # minutes on foot: fetched and here inside one turn
PATHS = ("always", "ok", "fail")
WHO_KEYS = ("who", "to", "from", "with", "by", "id")


def _flat(s) -> str:
    return "".join(str(s or "").split()).lower()


def _calls(card: dict) -> list:
    """The words a line may name them by: the whole name, the short one, else the name's first word."""
    name = str(card.get("name") or "")
    return [w for w in dict.fromkeys(_flat(x) if not str(x).isascii() else str(x).lower().strip() for x in (name, card.get("short") or (name.split() or [""])[0])) if len(w) >= 3]


def _says(text: str, word: str) -> bool:
    """Thai runs its words together, so inside is enough; a Latin name must be a word of its own ("Ann" is not in "banner")."""
    return bool(re.search(rf"(?<![a-z]){re.escape(word)}(?![a-z])", text)) if word.isascii() else word in text


def named(tc) -> list:
    got = getattr(tc, "named_away", None)
    if got is not None:
        return got
    save, last = tc.save, (getattr(tc, "history", None) or [{}])[-1] or {}
    line_ = f"{last.get('player') or ''}\n{tc.player_input or ''}".lower()
    said = lambda w: _says(line_, w) or not w.isascii() and w in _flat(line_)
    tc.named_away = [a for a in save.npcs() if a not in tc.present and any(said(w) for w in _calls(save.actors.get(a) or {}))
                     and not LC.is_dead(save.db, a)][:8]
    return tc.named_away


def _min(tc, a):
    """Minutes on foot from where they are, None = cannot come now (no way, asleep, out on an errand)."""
    save, at = tc.save, tc.save.where(a)
    if not at or brain.in_bed(save.db, a, tc.now_min) or away.until(save.db, a, tc.now_min):
        return None
    w = atlas.find(save, at, tc.here, who=a, t_min=tc.now_min)
    return int(w["min"]) if w.get("ok") else None


def near(tc) -> list:
    return [a for a in named(tc) if (m := _min(tc, a)) is not None and m <= NEAR_MIN]


def line(tc) -> str:
    save, rows = tc.save, []
    for a in named(tc):
        m = _min(tc, a)
        rows.append(f"{a}={save.name(a)} ({(save.actors.get(a) or {}).get('role') or '-'}) @{save.where(a)}, "
                    + ("cannot come now" if m is None else f"{m} min away"))
    return ("[NAMED] (the player's line names them; they are not here and each already HAS a card: never promote them. Sent for and at most "
            f"{NEAR_MIN} min away = they ARRIVE in this turn, by enter with this id and a cast row, the fetching inside act.min, and what the "
            "player said for their arrival is said to them; or they refuse and the turn tells the refusal) " + " · ".join(rows)) if rows else ""


def match(tc, ev: dict):
    """The one card this promote is really about, else None. Only somebody the player's lines name (or who stands here): a stranger who
    shares a first name with someone far off stays a stranger."""
    save, new = tc.save, _flat(ev.get("name"))
    if len(new) < 3 or ev.get("crowd"):
        return None
    hits = []
    for a in dict.fromkeys([*named(tc), *(x for x in tc.present if x != PC)]):
        c = save.actors.get(a) or {}
        full, calls = _flat(c.get("name")), _calls(c)
        same = new == full or any(_flat(w) in new and (new in full or new.endswith(_flat(w))) for w in calls)
        if same and (not ev.get("sex") or not c.get("sex") or ev["sex"] == c["sex"]) and (ev.get("stage") != "child" or int(c.get("age") or 99) < 13):
            hits.append(a)
    return hits[0] if len(hits) == 1 else None


def into_labels(tc, raw) -> list:
    """→ [[the id the planner made up, the card it is]]. Written into the answer before the check, like FARPLACE's towns."""
    ev = raw.get("ev") if isinstance(raw, dict) else None
    if not isinstance(ev, dict):
        return []
    swap = {}
    for p in PATHS:
        for x in ev.get(p) if isinstance(ev.get(p), list) else []:
            if isinstance(x, dict) and x.get("t") == "promote" and isinstance(x.get("id"), str) and x["id"] not in tc.save.actors:
                a = match(tc, x)
                if a:
                    swap[x["id"]] = a
    if not swap:
        return []
    for p in PATHS:
        rows = []
        for x in ev.get(p) if isinstance(ev.get(p), list) else []:
            if isinstance(x, dict) and x.get("t") == "promote" and x.get("id") in swap:
                a = swap[x["id"]]
                if a not in tc.present and not any(isinstance(y, dict) and y.get("t") == "enter" and y.get("who") in (a, x["id"]) for q in {p, "always"} for y in (ev.get(q) if isinstance(ev.get(q), list) else [])):
                    rows.append({"t": "enter", "who": a, "at": "mid", "why": str(x.get("role") or "มาตามที่ถูกเรียก")[:120]})
                if x.get("told", True) is not False and not RV.pc_knows(tc.save, a, "name"):
                    rows.append({"t": "reveal", "who": a, "field": "name"})
                continue
            rows.append({k: swap.get(v, v) if k in WHO_KEYS and isinstance(v, str) else v for k, v in x.items()} if isinstance(x, dict) else x)
        if isinstance(ev.get(p), list):
            ev[p] = rows
    v = raw.get("verdict")
    voters = v["each"] if isinstance(v, dict) and isinstance(v.get("each"), list) else []
    for c in [*(raw["cast"] if isinstance(raw.get("cast"), list) else []), *voters]:
        if isinstance(c, dict):
            for k in ("id", "to"):
                if isinstance(c.get(k), str) and c[k] in swap:
                    c[k] = swap[c[k]]
    return [[k, v] for k, v in swap.items()]
