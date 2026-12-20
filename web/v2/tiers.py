"""v2 phase 5 · 5A.1 — how important each NPC is: main · support · extra (docs/plans/v2 เฟส 5 · NPC 5A.1).

    data/npc/tiers.json       the default numbers · World/rules/tiers.json overrides any of them per world
    Actors/<id>/identity.json tier (the author's start) · tier_lock (wins over everything)
    Turn/tiers.json           {"days": {id: {day: turns}}, "named": {id: {day: n}}, "cur": {id: tier},
                               "pend": {id: [tier, since_day]}} — rewinds with the turn (it lives in Turn/)

The tier decides who the models are told about (5.10: the cost must not grow with the number of NPCs —
v1 sent every card to the Auditor, no ceiling): main people ride in the cached layer, everyone else only
while they are in or next to the scene. Phase 5E adds how often each tier is walked off screen.

A tier moves only after the computed tier has differed for `hysteresis_days` game days in a row, so one busy
afternoon does not promote a passer-by and one quiet week does not demote the innkeeper.
"""
import json
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data" / "npc"
ORDER = ("extra", "support", "main")


def table(db=None) -> dict:
    t = json.loads((DATA / "tiers.json").read_text(encoding="utf-8"))
    if db is not None:
        over = read(Path(db) / "World" / "rules" / "tiers.json", {}) or {}
        for k, v in over.items():
            if k != "schema":
                t[k] = v
    return t


def _fp(db):
    return Path(db) / "Turn" / "tiers.json"


def load_state(db) -> dict:
    d = read(_fp(db), {}) or {}
    return {k: dict(d.get(k) or {}) for k in ("days", "named", "cur", "pend")}


def start_tier(card: dict, t: dict) -> str:
    return card.get("tier_lock") or card.get("tier") or t["default_authored"]


def tier_of(save, aid: str, state: dict = None, t: dict = None) -> str:
    card = save.actors.get(aid) or {}
    if card.get("tier_lock"):
        return card["tier_lock"]
    t = t or table(save.db)
    state = state if state is not None else load_state(save.db)
    return state["cur"].get(aid) or start_tier(card, t)


def tiers(save) -> dict:
    t, st = table(save.db), load_state(save.db)
    return {a: tier_of(save, a, st, t) for a in save.npcs()}


def score(save, aid: str, state: dict, day: int, t: dict, plot_ids=()) -> float:
    w = t["weights"]
    lo = day - int(t["window_days"]) + 1
    sc = sum(min(int(n), int(t["cap_per_day"])) for d, n in (state["days"].get(aid) or {}).items() if int(d) >= lo) * w["scene"]
    sc += sum(int(n) for d, n in (state["named"].get(aid) or {}).items() if int(d) >= lo) * w["named"]
    if aid in plot_ids:
        sc += w["plot"]
    return sc


def computed(save, aid: str, sc: float, t: dict) -> str:
    card = save.actors.get(aid) or {}
    tier = "main" if sc >= t["up"]["main"] else "support" if sc >= t["up"]["support"] else "extra"
    # the author's `tier` is a FLOOR (they said this person matters — three quiet days must not undo that; test T1b)
    # and `tier_lock` fixes it both ways. A person the machine made (src born · NPCGEN src gen) may sink to extra.
    floor = t["floor_authored"] if card.get("src") not in ("born", "gen") else "extra"
    if card.get("tier") in ORDER and ORDER.index(card["tier"]) > ORDER.index(floor):
        floor = card["tier"]
    hf = heart_floor(save, aid)                         # GROW B · a lover/spouse of the PC never sinks below the heart's floor
    if hf and ORDER.index(hf) > ORDER.index(floor):
        floor = hf
    return tier if ORDER.index(tier) >= ORDER.index(floor) else floor


def heart_floor(save, aid: str):
    """The tier floor of `aid`'s heart toward the PC (hearts.json tier_floor), None when there is none."""
    from . import rel as REL
    h = REL.heart_toward(save.db, aid, PC)
    f = (REL.heart_row(save.db, h["id"]) or {}).get("tier_floor") if h else None
    return f if f in ORDER else None


def raise_now(save, aid: str, tier: str) -> bool:
    """GROW B · a heart with a floor lifts the person at once (no hysteresis days): the floor IS the author's kind of
    word — the story said she is his lover. → True when the tier moved."""
    if tier not in ORDER or (save.actors.get(aid) or {}).get("tier_lock"):
        return False
    st = load_state(save.db)
    cur = tier_of(save, aid, st)
    if ORDER.index(cur) >= ORDER.index(tier):
        return False
    st["cur"][aid] = tier
    st["pend"].pop(aid, None)
    write(_fp(save.db), st)
    return True


def record_turn(save, day: int, present: list, player_input: str, plot_ids=()) -> dict:
    """⑧ · count today's scene for each person here, the player naming someone, then settle tiers. → changes."""
    t = table(save.db)
    st = load_state(save.db)
    d = str(int(day))
    for a in dict.fromkeys(present):
        if a in save.actors and a != PC:
            st["days"].setdefault(a, {})[d] = int(st["days"].get(a, {}).get(d, 0)) + 1
    for a in save.npcs():
        nm = (save.actors.get(a) or {}).get("name") or ""
        if nm and nm in player_input:
            st["named"].setdefault(a, {})[d] = int(st["named"].get(a, {}).get(d, 0)) + 1
    lo = int(day) - int(t["window_days"]) + 1                  # forget what fell out of the window
    for k in ("days", "named"):
        st[k] = {a: {x: n for x, n in v.items() if int(x) >= lo} for a, v in st[k].items()}
        st[k] = {a: v for a, v in st[k].items() if v}
    changes = []
    want = {}
    for a in save.npcs():
        card = save.actors.get(a) or {}
        if card.get("tier_lock"):
            continue
        want[a] = (computed(save, a, score(save, a, st, int(day), t, plot_ids), t), score(save, a, st, int(day), t, plot_ids))
    # main cap: the highest scores keep "main"; the rest wait as support (locks count toward the cap first)
    locked_main = sum(1 for a in save.npcs() if (save.actors.get(a) or {}).get("tier_lock") == "main")
    mains = sorted((a for a, (tr, _s) in want.items() if tr == "main"), key=lambda a: (-want[a][1], a))
    for a in mains[max(0, int(t["main_cap"]) - locked_main):]:
        want[a] = ("support", want[a][1])
    for a, (tr, _s) in want.items():
        cur = st["cur"].get(a) or start_tier(save.actors.get(a) or {}, t)
        if tr == cur:
            st["pend"].pop(a, None)
            st["cur"][a] = cur
            continue
        p = st["pend"].get(a)
        if not p or p[0] != tr:
            p = st["pend"][a] = [tr, int(day)]
        if int(day) - int(p[1]) >= int(t["hysteresis_days"]):
            st["cur"][a] = tr
            st["pend"].pop(a, None)
            changes.append((a, cur, tr))
    write(_fp(save.db), st)
    return changes


def roster(save, *, here_ids=(), seen=None) -> dict:
    """Who the models carry: {"A": [main people, in first-seen order — the cached layer], "B": [everyone else here
    or about to be — per scene]}. `seen`: the Narrator's list (people who have been in a scene); None = the Auditor."""
    tr = tiers(save)
    order = [a for a in (seen if seen is not None else save.cast_seen()) if a in tr]
    order += [a for a in sorted(tr) if a not in order and seen is None]
    A = [a for a in order if tr.get(a) == "main"]
    B = [a for a in dict.fromkeys(here_ids) if a in tr and a not in A]
    return {"A": A, "B": B}


def near(save, ids) -> list:
    """5.10 · who next door the models are told about this turn (the enter door is the same list): at most
    `eligible_cap`, main before support before extra, then whoever the PC has already met (first-seen order). The
    market of the 50-NPC town is next to six places — 32 people listed every turn there, most of them extras."""
    t = table(save.db)
    tr, seen = tiers(save), save.cast_seen()
    rank = {x: i for i, x in enumerate(reversed(ORDER))}
    key = lambda a: (rank.get(tr.get(a, "extra"), 9), seen.index(a) if a in seen else len(seen), a)
    return sorted(ids, key=key)[:int(t.get("eligible_cap", 8))]


def crowd(save, ids, keep=()) -> tuple:
    """5.10 · (people who get a card, extras who are only background): an extra here rides as one short line unless
    `keep` names them (in the cast). A full lunchtime inn is 9 extras — their cards cost more than the main roster."""
    tr = tiers(save)
    keep = set(keep)
    return ([a for a in ids if tr.get(a) != "extra" or a in keep], [a for a in ids if tr.get(a) == "extra" and a not in keep])
