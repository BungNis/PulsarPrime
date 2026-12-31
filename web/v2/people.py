"""v2 phase 5 · 5.9 — the 👥 tab: who is around, by presence, and a file for each person (plan UI โหมดเล่น 3.2).

    people(db, now, view)        {"groups": [{"key", "ids"}], "people": {id: entry}} — talking · here · nearby · met
    person(db, now, aid, view)   one person's whole file

Read-only like the PC tab (a GET never moves the story). Two views, one filter (5A.3):
    player  only what the PC knows: the name they believe (or how a stranger is called), open fields, the look and
            the wounds that can be SEEN (not under clothes), what they visibly hold — no meters, no tier, no secrets
    author  everything, with what the PC believes beside the truth
A file always opens, even when the PC knows almost nothing — then it says so (เจ้านาย: กดเข้าแฟ้มเต็มได้เสมอ).
"""
from . import body as B
from . import items as I
from . import looks as LK
from . import reveal as RV
from . import tiers as TI
from .scene import Save, read, PC


def _last_cast(db) -> tuple:
    """(people in the last turn's plan, the ones who spoke) — from the turn log the app keeps."""
    try:
        import web.app as A
        t = A.all_logged_turns(db)
        plan = ((t[-1].get("auditor_output") or {}).get("v2") or {}).get("plan") or {} if t else {}
    except Exception:
        plan = {}
    cast = [c for c in plan.get("cast") or [] if c.get("id")]
    return [c["id"] for c in cast], [c["id"] for c in cast if c.get("say")]


def _entry(save, aid, now, view):
    c = save.actors.get(aid) or {}
    author = view == "author"
    nm = RV.pc_name(save, aid)
    e = {"id": aid, "name": (save.name(aid) if author else (nm or RV.alias(save, aid))), "stranger": nm is None,
         "role": c.get("role") if RV.pc_knows(save, aid, "role") or author else "", "where": save.where(aid) if author else None}
    lk = LK.view(save.db, aid)
    e["look"] = (lk.get("signature") or [])[:2]
    from . import affair as AF                             # AFFAIR 12-30 · the heart: only where it can mean something
    if AF.may_mark(save, aid, now):
        e["mark"] = aid in AF.marks(save.db)
    if author:
        e["tier"] = TI.tier_of(save, aid)
        e["alias"] = c.get("alias") or ""                  # PCARD · the small card's circle reads the called name
        from .lifecycle import age_of                      # เจ้านาย 10-02 · say it, never fail silently: no age, no stage
        if age_of(c, now) is None and not c.get("life_stage"):
            e["no_age"] = True
        if nm and nm != save.name(aid):
            e["pc_believes"] = nm
    return e


def people(db, now_min: int, view: str = "player") -> dict:
    save = Save(db)
    here = save.here()
    present = save.present(here)
    nearby = save.eligible(here)
    cast, spoke = _last_cast(db)
    talking = [a for a in spoke if a in present]
    groups = [("talking", talking), ("here", [a for a in present if a not in talking]), ("nearby", nearby)]
    shown = {a for _k, ids in groups for a in ids}
    met = [a for a in save.cast_seen() if a in save.actors and a not in shown]
    groups.append(("met", met))
    if view == "author":
        groups.append(("others", [a for a in save.npcs() if a not in shown and a not in met]))
    ids = [a for _k, g in groups for a in g]
    return {"ok": True, "view": view, "here": here, "groups": [{"key": k, "ids": g} for k, g in groups],
            "people": {a: _entry(save, a, now_min, view) for a in ids}}


def person(db, now_min: int, aid: str, view: str = "player") -> dict:
    from . import screen as SC
    from .prompt.build import covered_parts
    save = Save(db)
    if aid not in save.actors or aid == PC:
        return {"ok": False, "error": "no such person"}
    author = view == "author"
    c = save.actors[aid]
    out = {"ok": True, "view": view, "id": aid, **_entry(save, aid, now_min, view)}
    out["known"] = {f: v for f, v in RV.player_view(save, aid).items()} if not author else \
        {f: c.get(f) for f in ("name", "role", "age", "about", "home") if c.get(f) is not None}
    if author:
        out["pc_knows"] = RV.known(db, aid)
        out["reveal"] = {f: RV.state_of(c, f) for f in ("name", "role", "age", "about", "home")}
        from . import rel as REL                           # 5C · how they feel — the author's view only (the player's has no meters)
        day = int(now_min) // 1440
        out["rel"] = [dict(REL.author_view(db, aid, b, day), to=b, to_name=save.name(b)) for b in ([PC] + [o for o in REL.others(db, aid) if o != PC])
                      if REL.load(db, aid, b)]
    lk = LK.view(db, aid)
    out["looks"] = LK.permanent_words(c, lk, now_min) if lk else []
    body = SC.pc_body(db, now_min, "author", aid)
    if not author:                                         # the PC sees skin and clothes, not meters or hidden harm
        cov = covered_parts(save, aid)
        body["wounds"] = [w for w in body["wounds"] if not w.get("hidden") and (w.get("stump_of") or w.get("part")) not in cov]
        body["marks"] = [m for m in body["marks"] if m["part"] not in cov]
        for k in ("bars", "needs", "caps"):
            body[k] = []
        body["pain"], body["bleed"], body["alert"] = {"value": 0, "word": ""}, {"per_h": 0}, False
        body["gear"] = None
        led = I.ledger_for(save, now_min, 0)
        out["holding"] = I.holding_words(led, aid, ids=False) if I.has_box(db, aid) else {}
    else:
        out["holding"] = body.get("gear")
    out["body"] = body
    out["life"] = life(save, aid, now_min, author)
    out["little"] = not author and out["stranger"] and not ({"about", "home"} & set(out["known"]))   # only what is seen
    return out


def life(save, aid, now_min: int, author: bool) -> dict:
    """5D/5E on the file. The author: who they are (persona), the job and where the schedule puts them now, what they
    are doing, their goals with the step they are on, what they know, the mood. The player: only what can be SEEN —
    what they are doing and how they seem — and only while they are in the same place as the PC."""
    from . import brain as BR, emo as EMO, goals as GO, jobs as J, knows as KN, persona as PS, routine as R, lifecycle as LC
    db, card = save.db, save.actors.get(aid) or {}
    acts = BR.actions()
    doing = (BR.state(db, aid).get("doing") or {})
    out = {"doing": (acts.get(doing.get("act")) or {}).get("th", "") if doing else "",
           "mood": EMO.words_now(db, aid, now_min, card)}
    if LC.is_dead(db, aid):
        out = {"doing": "", "mood": ""}
    if not author:
        return out if save.where(aid) and save.where(aid) == save.here() else {}
    from .bodies import race_of
    out["persona"] = PS.words(PS.load(db, aid, race_of(card, db))) if PS.has(db, aid) else ""
    job = J.job_of(save, aid)
    sl = R.due_of(save, aid, now_min)                  # STABLE 3 · where their day is, not only the clock
    out["job"] = job.get("name") or ""
    out["schedule_now"] = ""
    if sl:
        place = R.place_for(save, aid, sl[1])
        du = R.duty_at(save, aid, now_min) if sl[0] == "duty" else None          # UNLK2 · a duty an unlock gave
        out["schedule_now"] = " @ ".join(x for x in ((du or {}).get("name") or (acts.get(sl[0]) or {}).get("th") or sl[0],
                                                      save.place_name(place) if place else "") if x)
    out["goals"] = [{"goal": GO.goal_words(save, g), "step": GO.step_words(save, g, st)} for g, st in GO.current_steps(save, aid, now_min)]
    out["knows"] = [{"what": f["what"], "src": r.get("src", ""), "conf": int(r.get("conf", 0) or 0), "big": f["weight"] == "big"}
                    for f, r in KN.recalled(db, aid, now_min)[:8]]
    m = LC.mourning_word(db, aid, now_min)
    if m:
        out["mourning"] = m
    return out
