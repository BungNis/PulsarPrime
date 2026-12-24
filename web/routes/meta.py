"""Routes: page drafts, meta, showrunner, calendar

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import jsonify
from flask import request
from pathlib import Path
from web.engine.clock import absolute_minutes
from web.engine.clock import date_source
from web.engine.clock import ingame_date_str
from web.engine.clock import render_date
from web.engine.clock import time_mode
from web.engine.clock import world_calendar
from web.engine.storage import _swallow
from web.engine.storage import save_text
from web.engine._host import H

# ── moved code ──
# ─── Campaign page card: per-campaign synopsis, World/Character summary and cover image ──────
# These are a launcher-page convenience ONLY — a human- or AI-written blurb + a cover
# picture stored per campaign under PP_Page/, kept SEPARATE from the engine's structured
# canon so editing them never rewrites (or is rewritten by) the world/cast the game plays.
# The AI-summary button distills the REAL canon (worldbook / cast) into that blurb on demand.
PP_PAGE_COVER_EXTS = ("png", "jpg", "jpeg", "webp", "gif")
PP_PAGE_SYNOPSIS_MAX = 1200

def _pp_page_dir(db: Path) -> Path:
    p = db / "PP_Page"
    p.mkdir(parents=True, exist_ok=True)
    return p

def _pp_cover_name(db: Path):
    d = db / "PP_Page"
    for ext in PP_PAGE_COVER_EXTS:
        if (d / f"cover.{ext}").exists():
            return f"cover.{ext}"
    return None

def _opening_text(db: Path) -> str:
    """The saved opening premise (PP_Page/opening_setting.md), stripped. Empty string = no opening yet."""
    f = db / "PP_Page" / "opening_setting.md"
    try:    return (f.read_text(encoding="utf-8") if f.exists() else "").strip()
    except Exception: return ""

@H.app.route("/api/campaigns/meta")
def api_campaign_meta():
    """Load the active campaign's launcher-card blurbs + whether a cover exists."""
    db = H.get_db(H.load_cfg())
    d  = _pp_page_dir(db)
    def _rd(name):
        f = d / name
        try:    return f.read_text(encoding="utf-8") if f.exists() else ""
        except Exception: return ""
    return jsonify({"world": _rd("world.txt"), "character": _rd("character.txt"),
                    "synopsis": _rd("synopsis.txt"), "has_cover": bool(_pp_cover_name(db))})

@H.app.route("/api/campaigns/meta", methods=["POST"])
@H.author_endpoint("meta")
def api_campaign_meta_save():
    b = request.get_json(force=True, silent=True) or {}
    field = b.get("field") if isinstance(b, dict) else None
    if field not in ("world", "character", "synopsis"):
        return jsonify({"ok": False, "error": "bad field"}), 400
    if field == "synopsis":
        text = b.get("text")
        if not isinstance(text, str) or len(text) > PP_PAGE_SYNOPSIS_MAX:
            return jsonify({"ok": False, "error": "invalid synopsis"}), 400
        try:
            text.encode("utf-8")
        except UnicodeEncodeError:
            return jsonify({"ok": False, "error": "invalid synopsis"}), 400
        text = text.strip()
    else:
        text = b.get("text", "") or ""
    db = H.get_db(H.load_cfg())
    save_text(_pp_page_dir(db) / f"{field}.txt", text)
    return jsonify({"ok": True})

@H.app.route("/api/campaigns/mature")
def api_campaign_mature():
    """The mature layer's switch for THIS campaign, plus the force rung currently armed."""
    db   = H.get_db(H.load_cfg())
    meta = H.load_campaign_meta(db)
    return jsonify({"ok": True, "mature": bool(meta.get("mature", False)),
                    "force_level": H.force_level(H.effective_cfg(H.load_cfg(), db)),
                    "levels": list(H.MATURE_FORCE_LEVELS)})

@H.app.route("/api/campaigns/mature", methods=["POST"])
@H.author_endpoint("meta.mature")
def api_campaign_mature_save():
    """Set the campaign switch and/or its force rung. The rung rides in the campaign's own
    cfg_overrides (whitelisted in CAMPAIGN_CFG_KEYS) so it is read live every turn — retuning how
    hard the body may override the player never needs a restart, and never touches global config."""
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    patch = {}
    if "mature" in b:
        patch["mature"] = bool(b.get("mature"))
    lv = b.get("force_level")
    if lv is not None:
        lv = str(lv).strip().lower()
        if lv not in H.MATURE_FORCE_LEVELS:
            return jsonify({"ok": False, "error": f"bad force_level (want one of {list(H.MATURE_FORCE_LEVELS)})"}), 400
        over = dict(H.load_campaign_meta(db).get("cfg_overrides") or {})
        over["mature_force_level"] = lv
        patch["cfg_overrides"] = over
    if not patch:
        return jsonify({"ok": False, "error": "nothing to set"}), 400
    was_on = bool(H.load_campaign_meta(db).get("mature", False))
    H.save_campaign_meta(db, patch)
    # Switching the layer ON has to leave the campaign READABLE, not merely flagged. A campaign born
    # at schema v3 never runs a migrator, so before this its cast got the deep fields only from
    # _apply_rel_deep on the next turn played — and then only for whoever stood in that scene. The
    # author turned the switch on, opened the cast drawer, and was shown nothing. Seeding here is
    # additive and idempotent (seed_mature_shape), so turning it on twice costs one no-op pass.
    #
    # …and it runs on EVERY "on", not only on the off→on edge (2026-08-04, เจ้านาย: "ค่าสถานะแต่งตัว
    # ของเรนะ ไม่ขึ้นแม้จะรีปุ่มเนื้อหาผู้ใหญ่แล้ว"). The `not was_on` guard turned the one control an
    # author has for repairing a campaign into a no-op on the exact campaigns that need it: a cast
    # member who joined AFTER the switch was first thrown never gets seeded by anything, and
    # pressing the button — the obvious thing to try, and the thing the author DID try — silently
    # did nothing because the switch was already on. Idempotence was always the point of the pass;
    # the guard was the only reason it could not be used as one. `seeded` still reports the real
    # count, so a no-op pass is visible as 0 rather than being hidden.
    seeded = 0
    if patch.get("mature"):
        seeded = H.seed_mature_shape(db)
    meta = H.load_campaign_meta(db)
    return jsonify({"ok": True, "mature": bool(meta.get("mature", False)),
                    "seeded": seeded,
                    "force_level": H.force_level(H.effective_cfg(H.load_cfg(), db))})

# ─── Web lookup ("search mode"): the campaign's own switch, OFF by default ────────────────────
# Lives in the campaign's meta and is read live by effective_cfg, so flipping it takes effect on the
# next message with no restart — same shape as the mature switch, and for the same reason: it is a
# property of THIS story (is it set inside someone else's universe or not?), not of the install.
@H.app.route("/api/campaigns/reference")
def api_campaign_reference():
    """Whether this campaign grounds its entities against the web, plus how much it has already
    cached. `entries` is reported so the play screen can say what is sitting in the file — a
    campaign played under the old always-on behaviour is carrying hundreds of them."""
    db   = H.get_db(H.load_cfg())
    meta = H.load_campaign_meta(db)
    ref  = H.load_reference(db)
    ents = ref.get("entries") or {}
    return jsonify({"ok": True,
                    "reference_lookup": bool(meta.get("reference_lookup", False)),
                    "entries": len(ents),
                    "chars": sum(len(v.get("text") or "") for v in ents.values() if isinstance(v, dict)),
                    "source": (ref.get("source_ctx") or {}).get("name") or meta.get("source") or ""})

@H.app.route("/api/campaigns/reference", methods=["POST"])
@H.author_endpoint("meta.reference")
def api_campaign_reference_save():
    """Set the switch. Accepts ONLY a real boolean: `{"reference_lookup": null}` is a 400, not a
    silent off. That exact shape is how the mature layer was found switching itself off — `"x" in b`
    then `bool(b["x"])` turns null into False — so this endpoint refuses it at the door instead of
    inheriting the bug."""
    b = request.get_json(force=True, silent=True) or {}
    if "reference_lookup" not in b:
        return jsonify({"ok": False, "error": "nothing to set"}), 400
    v = b.get("reference_lookup")
    if not isinstance(v, bool):
        return jsonify({"ok": False, "error": "reference_lookup must be true or false"}), 400
    db = H.get_db(H.load_cfg())
    H.save_campaign_meta(db, {"reference_lookup": v})
    meta = H.load_campaign_meta(db)
    ents = (H.load_reference(db).get("entries") or {})
    # Same shape as the GET above, chars included: the play screen repaints from this response, so a
    # missing field would blank the "already stored" line the moment the switch is touched.
    return jsonify({"ok": True, "reference_lookup": bool(meta.get("reference_lookup", False)),
                    "entries": len(ents),
                    "chars": sum(len(v.get("text") or "") for v in ents.values() if isinstance(v, dict))})

# ─── Campaign calendar: does this story run on real dates or on a Day counter? ───────────────
# Same shape as the reference switch above, and per-campaign for the same reason: a 1905 Siam story
# wants dates, a nameless-future one wants "Day 12". It was a global that shipped OFF and had no
# control anywhere, so it had never been on — and with it off, apply_pacing skipped clock_anchor
# entirely, silently discarding every explicit_date the Auditor sent (3 of 3 on Rattanakosin
# Empire) while the WALL in its own prompt ordered it to keep sending them.
@H.app.route("/api/campaigns/showrunner")
def api_campaign_showrunner():
    """Is the hidden third core running for this campaign, and what has it done so far.

    🩸 There was no way to switch this on. The only path in was campaign_type=="fanfic", and all 13
    campaigns on this install are "oc" — so the Showrunner had never run once, and the whole event
    graph sat behind a door with no handle. Same shape as the timbre feature: mechanism complete,
    tests green, nothing on screen able to call it."""
    db   = H.get_db(H.load_cfg())
    meta = H.load_campaign_meta(db)
    pres = H.load_pressure(db)
    graph = H.beat_edges(db)
    majors = {m: H._pressure_of(pres, m) for m in graph["majors"]}
    return jsonify({"ok": True,
                    "showrunner": bool(meta.get("showrunner", False)),
                    "forced":     meta.get("campaign_type") == "fanfic",
                    "has_spine":  bool(graph["nodes"]),
                    "majors":     [{"id": m, "title": graph["nodes"][m].get("title", ""),
                                    "pressure": v, "asleep": m in (pres.get("asleep") or [])}
                                   for m, v in majors.items()],
                    "ledger":     (pres.get("ledger") or [])[-12:]})

@H.app.route("/api/campaigns/showrunner", methods=["POST"])
@H.author_endpoint("meta.showrunner")
def api_campaign_showrunner_save():
    """Set the switch. Booleans only — a null is a 400, not a silent off (the door the mature layer
    once fell through). A fanfic campaign runs it regardless and says so rather than pretending."""
    b = request.get_json(force=True, silent=True) or {}
    v = b.get("showrunner")
    if not isinstance(v, bool):
        return jsonify({"ok": False, "error": "showrunner must be true or false"}), 400
    db = H.get_db(H.load_cfg())
    H.save_campaign_meta(db, {"showrunner": v})
    meta = H.load_campaign_meta(db)
    return jsonify({"ok": True, "showrunner": bool(meta.get("showrunner", False)),
                    "forced": meta.get("campaign_type") == "fanfic"})

@H.app.route("/api/campaigns/narrator-audit")
def api_campaign_narrator_audit():
    """Is the consistency check running for this campaign.

    🩸 The fourth door with no handle (voxtimbre · the countdown pipe · [LANGUAGE] · this).
    `verify_narration` has been complete since Echo V8 — it compares the Narrator's prose against
    canon, returns violations with a severity, and has a path to put a note on screen. The single
    line that calls it reads `cfg.get("narrator_audit")` with NO default, and a sweep of the whole
    project on 2026-08-21 found that key in exactly three places: the line that reads it, two soak
    harnesses that set it themselves, and a doc saying it is optional. Not in Settings.json, not in
    Meta.json, nothing in `ui/`. Proof it never ran: `error_code` is "" on 56/56 turns of
    Rattanakosin and 88/88 of Spider Man.

    ⚠️ It is NOT free and defaults OFF for that reason: measured on three real turns of
    `Spider Man But-`, ~2,500 extra input tokens and ~1.6s per story turn.
    ⚖️ And it is worth knowing what it can actually catch before paying: measured live the same day,
    it catches an active_law violation 3/3 and an NPC revealing what canon says it cannot know 3/3.
    Location is exempt BY DESIGN (current_location is allowed to lag the scene). So a campaign with
    no laws and an empty inventory — which is most of them here — buys mostly the knowledge check."""
    db   = H.get_db(H.load_cfg())
    meta = H.load_campaign_meta(db)
    st   = H.load_state(db)
    laws = [l for l in (st.get("laws", {}) or {}).get("laws", []) if l.get("is_active", True)]
    inv  = ((st.get("inventory", {}) or {}).get("items") or [])
    known = sum(1 for n in (st.get("npcs") or [])
                if isinstance(n, dict) and str(n.get("knowledge") or "").strip())
    return jsonify({"ok": True,
                    "narrator_audit": bool(meta.get("narrator_audit", False)),
                    # What this campaign actually gives the check to work with, so the author can
                    # judge whether it is worth the call rather than guessing from the label.
                    "checkable": {"laws": len(laws), "inventory": len(inv), "npc_knowledge": known},
                    "last_error": str(H.load_index(db).get("last_error") or "")})

@H.app.route("/api/campaigns/narrator-audit", methods=["POST"])
@H.author_endpoint("meta.narrator_audit")
def api_campaign_narrator_audit_save():
    """Set the switch. Booleans only — a null is a 400, never a silent off."""
    b = request.get_json(force=True, silent=True) or {}
    v = b.get("narrator_audit")
    if not isinstance(v, bool):
        return jsonify({"ok": False, "error": "narrator_audit must be true or false"}), 400
    db = H.get_db(H.load_cfg())
    H.save_campaign_meta(db, {"narrator_audit": v})
    return jsonify({"ok": True,
                    "narrator_audit": bool(H.load_campaign_meta(db).get("narrator_audit", False))})

UPCOMING_MAX = 5      # how many pending beats the time panel shows at once

def upcoming_events(db: Path, idx: dict, limit: int = UPCOMING_MAX) -> list:
    """What is still on the clock, nearest first — the player's side of the countdown.

    💥 The reason this exists. เจ้านาย's design is that the DAY is the only unit and the player
    moves it themselves ("ผู้เล่นจะช้าจะเร็วไม่สำคัญ เดี๋ยวเขาข้ามเวลาเอง") — which is exactly how
    Echo V7 ran it (`[X:T:name/5d]`, days, never turns). That design is sound and it has one
    prerequisite the app never met: **nothing in the UI has ever shown a countdown.** Grepped the
    whole front-end — `days_left`, `active_events` and `turns_left` appear ZERO times. A player
    cannot choose to skip toward something they cannot see, so "they will skip it themselves" was
    never given a chance to be true. Measured against that blind spot: 2.8–5.3 in-game days per 100
    turns across 1,170 logged turns, and the largest skip anyone has ever made is 5 days.
    🔑 The ENGINE computes this, never the model — it is arithmetic over data the engine already
    owns, and asking the model to rate its own distances is the `action_minutes` mistake again.
    Read-only: it opens no file for writing and moves no clock.

    Distances are in in-game DAYS, the one unit anything is due in since 2026-08-17-daysonly. A
    `due_turn` still sitting on an older beat is deliberately NOT shown: it fires nothing, and a
    countdown the player watches reach zero without anything happening is worse than no countdown.
    The oldest per-turn timers (`turns_left`) were the one exception until 2026-08-23-daysgrace,
    when they stopped being fired or reported: measured at zero beats across all 18 saves."""
    wc      = H.load_json(db / "Events" / "World_Chronicles.json")
    day     = H.clock_day(idx)
    now_min = absolute_minutes(idx)
    tl      = H.load_timeline(db, idx)
    titles = {str(e.get("id")): (e.get("title") or "") for e in (tl.get("events") or [])
              if isinstance(e, dict) and e.get("id")}
    # The spine owns a dated beat's day (normalize_spine_days). Applied here as an OVERLAY rather
    # than by calling sync_live_spine_days, to keep the read-only promise above literally true — the
    # panel must never be the thing that writes. tick_events converges the stored copy.
    # 🩸 This panel is where the contradiction was most visible and least legible: it showed
    # "4 ก.พ. 2026" next to "อีก 2 วัน", two numbers from the same beat disagreeing by a month, and
    # each one plausible on its own.
    base = {str(e.get("id")): e["due_day"] for e in (tl.get("events") or [])
            if isinstance(e, dict) and e.get("id") and isinstance(e.get("due_day"), int)
            and str(e.get("when_date") or "").strip()}
    rows = []
    for e in (wc.get("active_events") or []):
        if not isinstance(e, dict):
            continue
        dd = e.get("due_day")
        if e.get("kind") == "timeline" and e.get("resched_turn") is None:
            dd = base.get(str(e.get("id")), dd)
            _due_m = dd * H.EVENT_MIN_PER_DAY if isinstance(dd, int) else None
        else:
            _due_m = H.event_due_min(e)
        d_left = max(0, dd - day) if isinstance(dd, int) else None
        if d_left is None:
            continue               # open-ended, or turn-clock only: nothing that will ever arrive
        # 🕐 2026-09-05-deadline: `left_min` คือความจริงที่ละเอียดกว่า · `days_left` เก็บไว้ครบเพราะ
        #    ผู้อ่านเก่ายังถามหามัน (ความเข้ากันได้ = ไม่ต้องแก้ทุกฝั่งพร้อมกัน)
        l_min = max(0, _due_m - now_min) if _due_m is not None else d_left * H.EVENT_MIN_PER_DAY
        rows.append({"id": e.get("id", ""),
                     "text": titles.get(str(e.get("id"))) or e.get("text", ""),
                     "impact": e.get("impact", "medium"),
                     "kind": e.get("kind") or e.get("type") or "",
                     "days_left": d_left, "left_min": l_min})
    # Nearest first, in days — the one clock. A `turns_left` column rode here until
    # 2026-08-23-daysgrace; it was the last thing in the app that could say "in 4 turns" to a
    # player, and the timer behind it fired on no beat in any save.
    rows.sort(key=lambda r: r["left_min"])      # นาที: "อีก 4 ชม." มาก่อน "อีก 20 ชม." ในวันเดียวกัน
    return rows[:max(0, int(limit))]

def _climate_view(db: Path, idx: dict) -> dict:
    """The climate half of every calendar answer — one builder so all three shapes carry it.

    🩸 The upcoming-events panel learned this the hard way: paintCal repaints from the GET and from
    two POST replies, and a field missing from one of them read as "nothing there", so the row
    vanished the instant the author touched the switch — the exact moment they were looking at it.
    """
    geo  = H.load_json(db / "World" / "01_Geography.json")
    iso  = str(idx.get("game_date") or "")
    seed = str((H.load_json(db / "World" / "05_History.json") or {}).get("world_name") or "") \
           or H.story_start_date(idx)
    c    = (geo.get("climate") or {}) if isinstance(geo, dict) else {}
    return {"climate":  str(c.get("preset") or ("custom" if c.get("seasons") else "")),
            "seasons":  [str(x[0]) for x in H.climate_of(geo)],
            "season":   H.season_of(geo, iso),
            "weather":  H.weather_of(geo, iso, H.clock_day(idx), seed),
            "start_date": H.story_start_date(idx),
            # 🗓️ 2026-09-04-drawer · วันที่ที่ *เรนเดอร์แล้ว* ด้วยปฏิทินที่โลกนี้ใช้จริง
            #    เดิม `shown` ของ endpoint ปฏิทินเรนเดอร์เกรกอเรียนเสมอ ขณะที่แถบ [T:] ของผู้เล่า
            #    และแถบเวลาบนลิ้นชักเรนเดอร์ปฏิทินโลก ⇒ วันเดียวกันได้สองเลข (`0365` vs `2465`)
            #    วางไว้ใน _climate_view ด้วยเหตุผลเดียวกับ `start_date`: ช่องที่ endpoint ไหนลืม
            #    คือช่องที่จะหายไปเงียบ ๆ ในคำตอบรูปใดรูปหนึ่งจากสามรูป
            "shown_world": render_date(idx, world_calendar(geo)),
            # Where that start date came from: "author" typed it, "story" declared it in play, ""
            # means it is still the synthetic ruler and no one has claimed it. Rides in _climate_view
            # so all three calendar responses carry it for free — the same reason start_date was put
            # here rather than spelled out at each endpoint and forgotten by one of them.
            "date_source": date_source(idx)}

@H.app.route("/api/campaigns/climate", methods=["POST"])
@H.author_endpoint("meta.climate")
def api_campaign_climate():
    """Set this world's climate by hand — the door for the 19 campaigns that were built before the
    field existed, and for any world whose author disagrees with what the Auditor picked.

    A preset name, or "" to clear it back to reporting no season at all. Refuses anything else
    rather than storing a name nothing can read."""
    b = request.get_json(force=True, silent=True) or {}
    if "preset" not in b:
        return jsonify({"ok": False, "error": "nothing to set"}), 400
    pre = str(b.get("preset") or "").strip()
    if pre and pre not in H.CLIMATE_PRESETS:
        return jsonify({"ok": False,
                        "error": f"preset must be one of: {', '.join(H.CLIMATE_PRESETS)}"}), 400
    db = H.get_db(H.load_cfg())
    gp = db / "World" / "01_Geography.json"
    g  = H.load_json(gp)
    if pre:
        g["climate"] = {"preset": pre}
    else:
        g.pop("climate", None)          # clearing is a real choice: "this world has no seasons"
    H.save_json(gp, g)
    idx = H.load_index(db)
    return jsonify({"ok": True, **_climate_view(db, idx)})

@H.app.route("/api/campaigns/calendar")
def api_campaign_calendar():
    """Whether this campaign runs a real calendar, and where that calendar currently stands —
    plus what is still counting down, so the player can decide to move time toward it."""
    db   = H.get_db(H.load_cfg())
    meta = H.load_campaign_meta(db)
    idx  = H.load_index(db)          # the door, not the raw file — this is where the author looks
    _md  = time_mode({"ingame_date": meta.get("ingame_date", False)})
    return jsonify({"ok": True,
                    "ingame_date": bool(meta.get("ingame_date", False)),
                    "game_date":   (idx.get("game_date") or ""),
                    "shown":       ingame_date_str(
                        idx, _md, world_calendar(H.load_json(db / "World" / "01_Geography.json"))),
                    "game_day":    H.clock_day(idx),
                    "turn":        int(idx.get("current_turn", 0) or 0),
                    **_climate_view(db, idx),
                    "upcoming":    upcoming_events(db, idx)})

@H.app.route("/api/campaigns/calendar", methods=["POST"])
@H.author_endpoint("meta.calendar")
def api_campaign_calendar_save():
    """Set the switch. Booleans only — `{"ingame_date": null}` is a 400, not a silent off (the
    same door the mature layer once fell through)."""
    b = request.get_json(force=True, silent=True) or {}
    if "ingame_date" not in b:
        return jsonify({"ok": False, "error": "nothing to set"}), 400
    v = b.get("ingame_date")
    if not isinstance(v, bool):
        return jsonify({"ok": False, "error": "ingame_date must be true or false"}), 400
    db = H.get_db(H.load_cfg())
    # Stamped together with the value: this endpoint is the author's own hand on the switch, and it
    # is the only thing that can tell a deliberate off from the default one (see load_campaign_meta).
    H.save_campaign_meta(db, {"ingame_date": v, "date_display_set": True})
    # ⛔ No `start_date` here. This endpoint used to accept one too, from a date box on the play
    # screen, because an INVENTED world is one the Auditor correctly refuses to date and the switch
    # would otherwise sit on above an empty calendar forever. That intake moved to the world-build
    # tab on 2026-08-22 (Prompts/Auditor/World.txt [STORY_START] → _apply_world_time(authored=True)),
    # where เจ้านายเคาะ that a calendar gets set — and the box stayed, leaving TWO doors onto one
    # value. Removed 2026-08-23: the story's origin slides the ruler under every dated beat, age and
    # countdown in the save, and the way the mature switch went wrong was two doors onto one value
    # disagreeing about which was in charge. The build tab is editable at any point in a campaign's
    # life, so nothing became unreachable — this is one door now, not none.
    # What is left here is what the switch actually means: whether dates are SPOKEN.
    # Now that there IS a calendar, put the beats that named a date onto the day clock. Until this
    # existed the two buttons had a hidden order: write the spine first and every date in it was
    # decorative forever, because nothing recomputed when the calendar arrived. Runs on the ON path
    # only — turning the switch off is not a reason to redo arithmetic — and only ever fills blanks.
    filled = {"dated": [], "past": [], "stale": 0}
    if v:
        try:
            filled = H.backfill_spine_days(db)
        except Exception as _e:
            _swallow("calendar.backfill", _e)      # the switch itself must still land
    # Turning it OFF never erases game_date: the switch decides what is SHOWN and advanced, not what
    # is remembered, so switching back on resumes the same calendar instead of restarting it. (The
    # mature gate learned this the same way — a switch is not an eraser.)
    meta = H.load_campaign_meta(db)
    idx  = H.load_index(db)
    _md  = time_mode({"ingame_date": meta.get("ingame_date", False)})
    return jsonify({"ok": True, "ingame_date": bool(meta.get("ingame_date", False)),
                    "game_date": (idx.get("game_date") or ""),
                    "shown": ingame_date_str(
                        idx, _md, world_calendar(H.load_json(db / "World" / "01_Geography.json"))),
                    "game_day": H.clock_day(idx),
                    **_climate_view(db, idx),
                    "dated": len(filled["dated"]), "date_in_past": len(filled["past"]),
                    "stale": filled["stale"]})
