"""v2 phase 7 · 7-a — the marks on the three right-edge buttons (plan UI โหมดเล่น 3 · v2 เฟส 7 7.1).

    rail(db, now_min, news_seen=None)  {"ok", "npc_n", "alerts": {"pc": [why…], "world": [why…]}, "news_turn"}
                                        why = {"k": wound|infect|bleed|meter|dying|appt|news|headline, "w": the words, if any}
    pc_why(wounds, bleed, meters)       the PC half — also what /api/v2/pc_body's "alert" is made of

THE one rule for the orange "!" — no tab decides it on its own (plan 7.1 "กฎเดียวที่ตัดสิน '!'"):
    👤 PC     a severe/critical wound (not a treated permanent one) · an infection · bleeding · a meter in one of its
              two worst words (hp · stamina · mind · hunger · thirst · sleep… — whatever the race's screen rows are;
              which words are "worst" is read from the bands, never from ids in code) · the death question waiting
    🌍 world  a promise/deadline/arrival the PC knows of, due within one game day (or already due) · a time-skip's (or an away) news
              card the viewer has not seen yet · a headline not yet opened in the news tab
              (news_seen = the newest skip/away turn this viewer has looked at; the
              screen keeps it — it is the viewer's, not the story's)
    👥 NPC    a number, never a "!": how many people are in the scene with the PC (talking + here)

Read-only like every screen GET: nothing here walks a clock or writes a file. The reasons are words (the button's
tooltip says why), so a "!" is never a riddle. The kind is a key the screen translates; "w" is the story's own words
(a band word · the card's what) and stays as written.
"""
from .scene import Save
from .values import band_of

DAY = 1440
WARN_AFTER = 2                                   # STABLE 1c · เจ้านาย: ⚠️ when someone is cut 2 turns in a row
APPT = ("promise", "deadline", "arrival")        # the stored kinds the player waits FOR (a beat is the story's own)


def critical(row: dict, v) -> str:
    """The band word when v sits in one of the row's two worst bands (worse = low → the bottom two, high → the top
    two) · "" otherwise. A row with no direction or no word there never counts."""
    bands = sorted(row.get("bands") or [], key=lambda b: float(b[0]))
    worse = row.get("worse")
    if worse not in ("low", "high") or len(bands) < 3 or v is None:
        return ""
    i = max([k for k, b in enumerate(bands) if float(v) >= float(b[0])] or [0])
    bad = i <= 1 if worse == "low" else i >= len(bands) - 2
    word = band_of(row, v)
    return word if bad and word else ""


def pc_why(wounds: list, bleed: float, meters: list) -> list:
    """wounds = the raw wound dicts · meters = [(row, value)] for the race's screen rows. → reasons, in words."""
    why = []
    if any(w.get("sev") in ("severe", "critical") and not (w.get("permanent") and w.get("treat")) for w in wounds):
        why.append({"k": "wound"})
    if any(int(w.get("infect") or 0) >= 1 for w in wounds):
        why.append({"k": "infect"})
    if bleed > 0:
        why.append({"k": "bleed"})
    for row, v in meters:
        w = critical(row or {}, v)
        if w and {"k": "meter", "w": w} not in why:
            why.append({"k": "meter", "w": w})
    return why


def _pc(db, now_min: int) -> list:
    from . import screen as SC, death as DEATH
    d = SC.pc_body(db, now_min, "player")
    why = list(d.get("alert_why") or [])
    if DEATH.pending(db):
        why.append({"k": "dying"})
    return why


def _world(db, save, now_min: int, news_seen) -> tuple:
    from . import schedule as S
    why = []
    for r in S.upcoming(save, now_min, "player"):
        if r.get("virtual") or r.get("kind") not in APPT or r.get("left_min") is None:
            continue
        if r["left_min"] <= DAY:
            why.append({"k": "appt", "w": r["what"]})
    news = last_news_turn(db)
    if news is not None and (news_seen is None or int(news_seen) < news):
        why.append({"k": "news"})
    from . import media                              # LIVINGWORLD W3b · a headline nobody has opened (read-only)
    unseen = int((media.listing(save.db, now_min) or {}).get("unseen") or 0)
    if unseen:
        why.append({"k": "headline", "w": str(unseen)})
    return why, news


def last_news_turn(db):
    """The newest turn that carried a time-skip's news card (auditor_output.v2.skip) or a "while you were away" card
    (v2.away, LIVINGWORLD W3b — the same card) · None when there is none."""
    import web.app as A
    for t in reversed(A.all_logged_turns(db)):
        v2 = (t.get("auditor_output") or {}).get("v2") or {}
        if v2.get("skip") or v2.get("away"):
            return int(t.get("turn_id") or 0)
    return None


def rail(db, now_min: int, news_seen=None) -> dict:
    save = Save(db)
    world, news = _world(db, save, now_min, news_seen)
    return {"ok": True, "npc_n": len(save.present(save.here())),
            "alerts": {"pc": _pc(db, now_min), "world": world}, "news_turn": news, "where": where(save)}


def where(save) -> dict:
    """STABLE 1c · the top bar's 📍: the place the GAME has the PC at (always shown) · `warn` when the plan has lost
    someone it cast for WARN_AFTER turns in a row (the game and the story have drifted — see turn.where_record)."""
    from .scene import read
    w = read(save.db / "Turn" / "where.json", {}) or {}
    here = save.here()
    cut = [save.name(a) or a for a in w.get("cut") or []]
    warn = int(w.get("streak") or 0) >= WARN_AFTER and bool(cut)
    return {"id": here, "name": save.place_name(here) if here else "", "cut": cut if warn else [], "warn": warn,
            "turn": w.get("turn")}
