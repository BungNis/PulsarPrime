"""PCFORCE P0 (12-14) — the campaign opt-in of the forced-PC-scene mode, read-only.

Plan: docs/plans/แผน PCFORCE — ฉากบังคับ PC ระดับ 2 (grill ครบ 12-14).md (Q1–Q23 settled)

    Meta.json  "mature": true  → PCFORCE is CORE behaviour (no campaign switch, no UI)
    World/rules/force.json  {safe_word, max_turns, decline_hours, level, scope, safe_hours}  optional overrides
    Actors/<id>/intim.json  "force_ok": false  → this person never starts a forced scene (Q16, default allow)

P0 adds ONLY this data layer and a read-only accessor; no turn path calls it yet, so every existing campaign
behaves byte-for-byte as before. The behavior phases (tendency plan flag, PC-only consent exceptions, safe word,
UI) come later and each has its own go-ahead.
"""
import json
from pathlib import Path

DEFAULTS = {
    "safe_word": "แดง",          # typed in the story or pressed on screen; stops the scene and turns the mode off (Q2/Q23)
    "max_turns": 10,             # a forced scene ends by itself past this many turns (Q10)
    "decline_hours": 4,          # after a scene the tendency cools this many game hours (Q14)
    "level": "full",             # hint | body | full — reuses v1's mature_force_level idea (Q8)
    "scope": "all",              # all = sexual and non-sexual forced scenes (Q9)
    "safe_hours": 24,            # after a safe word: no forced scene for this many game hours
}

LEVELS = ("hint", "body", "full")


def _json(fp: Path, default):
    try:
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else default
    except Exception:
        return default


def settings(db) -> dict:
    """The campaign's tunables: World/rules/force.json over DEFAULTS; a bad value falls back to its default."""
    raw = _json(Path(db) / "World" / "rules" / "force.json", {})
    out = dict(DEFAULTS)
    sw = raw.get("safe_word")
    if isinstance(sw, str) and sw.strip():
        out["safe_word"] = sw.strip()[:32]
    mt = raw.get("max_turns")
    if isinstance(mt, int) and not isinstance(mt, bool) and 1 <= mt <= 50:
        out["max_turns"] = mt
    dh = raw.get("decline_hours")
    if isinstance(dh, (int, float)) and not isinstance(dh, bool) and 0 <= dh <= 72:
        out["decline_hours"] = dh
    if raw.get("level") in LEVELS:
        out["level"] = raw["level"]
    if isinstance(raw.get("scope"), str) and raw["scope"].strip():
        out["scope"] = raw["scope"].strip()[:32]
    sh = raw.get("safe_hours")
    if isinstance(sh, (int, float)) and not isinstance(sh, bool) and 0 <= sh <= 168:
        out["safe_hours"] = sh
    return out


def enabled(save) -> bool:
    """PCFORCE is CORE behaviour inside the mature layer — no campaign switch: mature true = on, anything else off."""
    meta = getattr(save, "meta", None) or {}
    return meta.get("mature") is True


def npc_allows(save, aid) -> bool:
    """Q16 · every NPC may start a forced scene by tendency while the mode is on, unless their card says no."""
    d = _json(Path(save.db) / "Actors" / str(aid) / "intim.json", {})
    return d.get("force_ok") is not False


# ── P1 · the tendency plan field, the machine veto, the cool-down ───────────────────────────────────────────────
AIMS = ("sexual", "capture", "coerce", "restrain")
STATE = ("_Durable", "force.json")


def state(db) -> dict:
    d = _json(Path(db).joinpath(*STATE), {})
    return {k: d[k] for k in ("active_turn", "active_start_turn", "here", "last_end_turn", "last_end_min",
                              "paused_until_min") if k in d}


def scene_on(save) -> bool:
    """A forced scene is being played (P1 set the state; a safe word clears it)."""
    return state(getattr(save, "db", None) or ".").get("active_turn") is not None


def paused_until(db) -> int:
    try:
        return int(state(db).get("paused_until_min") or 0)
    except Exception:
        return 0


def _state_write(db, d):
    from web.engine.storage import _atomic_write_json
    fp = Path(db).joinpath(*STATE)
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, d)


def end_scene(save, *, now=0, turn=None, why="end") -> dict:
    """Close the active forced scene (cool-down starts now). Returns what was closed; {} when none was open."""
    st = state(save.db)
    if st.get("active_turn") is None:
        return {}
    closed = dict(st)
    st["last_end_turn"] = int(turn if turn is not None else st.get("active_turn") or 0)
    st["last_end_min"] = int(now or 0)
    st.pop("active_turn", None)
    st.pop("active_start_turn", None)
    _state_write(save.db, st)
    closed["why"] = why
    return closed


def log_safe(db, source="typed", turn=None):
    """Q23 · the safe word is recorded (who/when/how), never silently."""
    from datetime import datetime
    fp = Path(db) / "_Durable" / "force_safe.jsonl"
    fp.parent.mkdir(parents=True, exist_ok=True)
    row = {"at": datetime.now().isoformat(timespec="seconds"), "source": source}
    if turn is not None:
        row["turn"] = int(turn)
    with fp.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


def safe_stop(save, *, now=0, turn=None, source="typed") -> dict:
    """Q23 (core) · the safe word ends the scene and pauses new forced scenes for `safe_hours` game hours. There is no
    mode to turn off — the behaviour is part of the mature layer; the pause is the author's hard out."""
    st = settings(save.db)
    closed = end_scene(save, now=now, turn=turn, why=source)
    stt = state(save.db)
    stt["paused_until_min"] = int(now) + int(float(st["safe_hours"]) * 60)
    _state_write(save.db, stt)
    log_safe(save.db, source, turn)
    return closed


def _norm_words(t) -> str:
    return " ".join(str(t or "").strip().lower().split())


def safe_word_hit(save, text, *, now=0, turn=None) -> str:
    """The typed safe word: the whole line is the word (or a `/safe` command). Whole-line only — "สีแดง" in prose is
    not a safe word. Fires only in the mature layer (where force behaviour exists)."""
    if not enabled(save):
        return ""
    sw = settings(save.db).get("safe_word") or ""
    if not sw:
        return ""
    line = _norm_words(text).strip(' .!?…,"\'“”')
    if line in (_norm_words(sw), "/safe", "safe word", "คำปลอดภัย"):
        safe_stop(save, now=now, turn=turn, source="typed")
        return sw
    return ""


def tendency_line(save) -> str:
    """The Auditor's instruction for this turn — "" when the mode is off (so the prompt is byte-identical)."""
    if not enabled(save):
        return ""
    st = settings(save.db)
    cur = state(save.db)
    active = (f"A forced scene is ALREADY playing (started turn {cur.get('active_start_turn')}, at {cur.get('here')}): "
              "keep `force` on the SAME person and aim until the aim is reached or the scene ends; never start a second. "
              if cur.get("active_turn") is not None else "")
    return (active + "[FORCE_TENDENCY] In this mature story an NPC may force the PC when their own nature says so. You may plan a "
            "forced scene ONLY when THIS person's own personality (faces · restraint · desire · likes/offs), the relationship "
            "and the situation make it likely this turn — decide from the person, never from a quota or a die. If yes, put in the plan: "
            "\"force\":{\"on\":true,\"who\":\"<an NPC in the scene>\",\"aim\":\"sexual|capture|coerce|restrain\","
            "\"why\":\"<one short reason>\"}. If no, leave `force` out. The PC's speech, choices and thoughts are the "
            "player's — never write them; a planned forced scene may only arrange/hold/use the PC's body (the age wall and "
            "the person's own lines still veto it).")


def _dead(save, aid) -> bool:
    try:
        from . import lifecycle as LC
        return aid != "pc" and LC.is_dead(save.db, aid)
    except Exception:
        return False


def _asleep(save, aid, now, turn) -> bool:
    try:
        from . import brain as BR, store as ST
        v = (ST.load(save.db, "actor", aid) or {}).get("values")
        return bool(BR.is_asleep(v) or (aid != "pc" and BR.in_bed(save.db, aid, now)))
    except Exception:
        return False


def _line_veto(save, aid) -> str:
    """Q17 · a line the card says it never crosses (harm / harm_child) vetoes a forced scene."""
    p = _json(Path(save.db) / "Actors" / str(aid) / "persona.json", {})
    lines = [str(x) for x in (p.get("lines") or [])]
    if "harm" in lines:
        return "line:harm"
    if "harm_child" in lines:
        return "line:harm_child"
    return ""


def screen_plan(save, plan, *, present, now, turn, here) -> tuple:
    """Apply the P1 machine rules to the Auditor's plan.
    → (plan, info). A vetoed force is REMOVED from the plan and the reason is in info; a scene that stops being
    planned is closed in the state (its cool-down starts)."""
    plan = dict(plan or {})
    fr = plan.get("force") if isinstance(plan.get("force"), dict) else None
    st = state(save.db)
    info = {}
    if not enabled(save):
        if fr:
            plan.pop("force", None)
            info = {"veto": "mode_off"}
        if st.get("active_turn") is not None:              # mode turned off mid-scene: close it
            st.update(last_end_turn=int(st.get("active_turn") or turn - 1), last_end_min=int(now))
            st.pop("active_turn", None); st.pop("active_start_turn", None)
            _state_write(save.db, st)
        return plan, info
    stg = settings(save.db)
    if not fr:
        if st.get("active_turn") is not None and int(st["active_turn"]) < int(turn):
            st.update(last_end_turn=int(st["active_turn"]), last_end_min=int(now))
            st.pop("active_turn", None); st.pop("active_start_turn", None)
            _state_write(save.db, st)
            info = {"end": True}
        return plan, info
    who = str(fr.get("who") or "").strip()
    reason = ""
    if who == "pc" or who not in (present or []):
        reason = "not_in_scene"
    elif not npc_allows(save, who):
        reason = "person_off"
    elif _dead(save, who):
        reason = "dead"
    elif _asleep(save, who, now, turn):
        reason = "asleep"
    elif (lv := _line_veto(save, who)):
        reason = lv
    elif paused_until(save.db) > int(now):
        reason = "paused"
    active = st.get("active_turn") is not None
    same_scene = active and int(st.get("active_turn") or 0) >= int(turn) - 1 and st.get("here") == here
    if not reason and not same_scene and st.get("last_end_turn") is not None:
        cool = float(stg["decline_hours"]) * 60
        if st.get("last_end_min") is not None and float(now) - float(st["last_end_min"]) < cool:
            reason = "cooling"
        if st.get("here") == here and int(turn) - int(st.get("last_end_turn") or -9) <= 1:
            reason = "back_to_back"
    if not reason and active and same_scene:
        if int(turn) - int(st.get("active_start_turn") or turn) >= int(stg["max_turns"]):
            reason = "max_turns"
    if reason:
        plan.pop("force", None)
        info = {"veto": reason, "who": who}
        return plan, info
    if not same_scene:
        st = {"active_turn": int(turn), "active_start_turn": int(turn), "here": here,
              **{k: st[k] for k in ("last_end_turn", "last_end_min") if k in st}}
    else:
        st["active_turn"] = int(turn)
    _state_write(save.db, st)
    info = {"on": True, "who": who, "aim": fr.get("aim"), "why": fr.get("why")}
    return plan, info
