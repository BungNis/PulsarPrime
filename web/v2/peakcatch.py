"""PEAKCATCH 12-07 · FB9 F1 (docs/plans/FB9 F1 สเปก — ระบบเสร็จ ข+ …) · the Narrator chooses who finishes; before it writes it
sees one [FINISH] line per body (stage · rule · receipt — finish_rule / receipt here, rendered by build.finish_block). After the
prose, in an intimate turn, ONE cheap model call (Prompts/v2/Auditor/peak_check.txt) names who the text really finishes — every
adult in the turn's acts/arouse labels (the PC included) minus the bodies banned this turn (cold with no finish order · a hold
order) — and the machine books each through the existing climax path (intim.catch_peak · depth.deposit/spray · conception ·
tally v2_times/fin) and the NEXT turn continues from it (after_line). A finish ORDERED that the prose did not show books nothing
(`ordered_unwritten` on the record). Words: data/npc/intimacy.json peakcatch + finish. A failed call changes nothing."""
import json
from pathlib import Path

from . import intim as INTIM, depth as DEPTH, tally as TALLY
from .scene import PC

PROMPT = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Auditor" / "peak_check.txt"


def words() -> dict:
    return INTIM.table()["peakcatch"]


def _outs(tc) -> list:
    """This turn's two-body acts (a solo / first-sight row has no pair of two)."""
    return [o for o in getattr(tc, "intim_out", None) or []
            if isinstance(o, dict) and len(o.get("pair") or []) == 2 and o["pair"][0] != o["pair"][1]]


def machine_done(tc) -> set:
    return {a for o in getattr(tc, "intim_out", None) or [] if isinstance(o, dict) for a in o.get("peaked") or []}


def _labels(tc) -> list:
    """This turn's sex labels (the log records, else the checked plan's labels) — the Auditor's own words per body."""
    out = [r for r in getattr(tc, "recs", None) or [] if isinstance(r, dict) and r.get("tag") == "v2_sex"]
    if not out:
        lab = (getattr(tc, "checked", None) or {}).get("labels") or {}
        out = [e for k in ("always", "ok", "fail") for e in lab.get(k) or [] if isinstance(e, dict) and e.get("t") == "sex"]
    return out


def orders(tc) -> dict:
    """{who: 'hold'|'finish'} · what the player's line ORDERED for each body this turn (the Auditor's order_who/order_with,
    inferred from meaning). A hold beats a finish when labels disagree."""
    out = {}
    for r in _labels(tc):
        for k, side in (("order_who", "who"), ("order_with", "with")):
            o, x = r.get(k), r.get(side)
            if o in ("hold", "finish") and x and out.get(x) != "hold":
                out[x] = o
    # FB9 12-11 (เจ้านาย: ป้ายสั่งเสร็จ "เป็นการสั่งเฉพาะตัวละคร") · a special mark with `finish` that came on THIS turn orders
    # its own owner's finish — only them, never their partner · a player's hold still wins
    for e in getattr(tc, "mark_events", None) or []:
        x = e.get("who")
        if e.get("op") == "on" and e.get("finish") and not e.get("repeat") and x and out.get(x) != "hold":
            out[x] = "finish"
    return out


def planned(tc) -> set:
    """Who the Auditor's `peak` plans to finish (a suggestion to the Narrator, never a booking)."""
    out = set()
    for r in _labels(tc):
        pk = r.get("peak")
        if pk in ("who", "both") and r.get("who"):
            out.add(r["who"])
        if pk in ("with", "both") and r.get("with"):
            out.add(r["with"])
    return out


def stage_now(save, who: str) -> int:
    """0-3 · the body's stage after this turn (the Auditor's word set it · the minutes inched it)."""
    return INTIM.stage_of(INTIM.body(save.db, who).get("cl"))


def finish_rule(tc, who: str) -> str:
    """cold | hold | finish | free — the one rule this body gets for the finish this turn."""
    o = orders(tc).get(who)
    if o == "hold":
        return "hold"
    if o == "finish":
        return "finish"
    return "cold" if stage_now(tc.save, who) == 0 else "free"


def banned(tc) -> set:
    """Bodies that cannot be booked as finished this turn: cold with no finish order, or a hold order."""
    return {x for x in _scene_ids(tc) if finish_rule(tc, x) in ("cold", "hold")}


def _outs(tc) -> list:
    """This turn's two-body acts (a solo / first-sight row has no pair of two)."""
    return [o for o in getattr(tc, "intim_out", None) or []
            if isinstance(o, dict) and len(o.get("pair") or []) == 2 and o["pair"][0] != o["pair"][1]]


def _arouse_ids(tc) -> list:
    """Who this turn's arouse labels named (an adult alone · watching · a thought)."""
    return [r["who"] for r in getattr(tc, "recs", None) or [] if isinstance(r, dict) and r.get("tag") == "v2_arouse" and r.get("who")]


def _scene_ids(tc) -> list:
    """Every adult in this turn's two-body acts and arouse labels, the PC included · the order they first appear."""
    save, now = tc.save, int(getattr(tc, "now_after", 0) or 0)
    out = []
    for x in [a for o in _outs(tc) for a in o["pair"]] + _arouse_ids(tc):
        if (x == PC or x in save.actors) and INTIM.adult(save, x, now) and x not in out:
            out.append(x)
    return out


def scene_people(tc) -> list:
    return _scene_ids(tc)


def candidates(tc) -> list:
    """[{id, name}] · mature save · narration written · every adult in this turn's two-body acts and arouse labels (the PC
    included) that the machine did not already finish, minus the banned (cold with no finish order · a hold order) — plus path 2
    (present, no act, near the edge, never the PC). Empty = no model call."""
    save = tc.save
    if not INTIM.mature(save) or not (getattr(tc, "narration", "") or "").strip():
        return []
    done, ban = machine_done(tc), banned(tc)
    out = []
    for x in _scene_ids(tc):
        if x in done or x in ban:
            continue
        out.append({"id": x, "name": save.name(x)})
    # PEAKCATCH 12-07 path 2: no act labelled for this person this turn (the Auditor missed it) — a body already near the edge
    # or high in arousal, with the PC in the scene, is still worth ONE read of the prose. Thresholds in data.
    ready = int(INTIM.ctable()["ready"])
    w = words()
    now = int(getattr(tc, "now_after", 0) or 0)
    present = list(getattr(tc, "present_after", None) or [])
    if PC in present:
        acted = {x for o in _outs(tc) for x in o["pair"]} | set(_arouse_ids(tc))
        for x in present:
            if x == PC or x in done or x in acted or x not in save.actors or any(c["id"] == x for c in out):
                continue
            if not INTIM.adult(save, x, now):
                continue
            bd = INTIM.body(save.db, x)
            if finish_rule(tc, x) in ("cold", "hold"):
                continue
            if int(bd.get("cl") or 0) >= ready - int(w["near_margin"]) or int(bd.get("ar") or 0) >= int(w["near_ar"]):
                out.append({"id": x, "name": save.name(x), "no_act": True})
    return out


def _synth(tc, x: str) -> dict:
    """PEAKCATCH 12-07 · a minimal out for a finish with no labelled act: pair (x, PC) · genitals used so a male's release lands."""
    pc_in = PC in (getattr(tc, "present_after", None) or [])
    return {"peaked": [], "rungs": {}, "vox": {}, "moved": {}, "chain": {}, "cl": {}, "cum": {}, "fit": {}, "cause": None, "act": None, "noact": True, "pair": [x, PC] if pc_in else [x],
            "roles": {x: {"used": ["genitals"], "with": PC if pc_in else None}}}


def messages(tc, cands: list) -> list:
    sysm = PROMPT.read_text(encoding="utf-8").strip()
    user = "[CANDIDATES]" + json.dumps(cands, ensure_ascii=False, separators=(",", ":")) + "\n[TEXT]\n" + tc.narration.strip()
    return [{"role": "system", "content": sysm}, {"role": "user", "content": user}]


def ask(host, tc, cands: list):
    """→ (ids | None, why). None = nothing to change (error · timeout · bad JSON · an id that is not a candidate)."""
    call = getattr(host, "peak_call", None) or getattr(host, "gate_call", None)
    if not call:
        return None, "no_call"
    try:
        raw = call(messages(tc, cands))
    except Exception as e:
        return None, f"error:{type(e).__name__}"[:60]
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except Exception:
            return None, "bad_json"
    if not isinstance(raw, dict) or not isinstance(raw.get("done"), list):
        return None, "bad_json" if raw is not None else "no_answer"
    ids = [str(x) for x in raw["done"]]
    if any(x not in {c["id"] for c in cands} for x in ids):
        return None, "unknown_id"
    return list(dict.fromkeys(ids)), ""


def _condom(save, who: str, out: dict):
    """(owner, state) for deposit: the turn's own condom row, else the one this body still wears."""
    for o, s in (out.get("condom") or {}).items():
        if o == who and s:
            return o, s
    st = (INTIM.body(save.db, who).get("condom") or {})
    if st.get("on") and not st.get("broken"):
        return who, "on"
    if st.get("used") and not st.get("broken"):
        return who, "used"
    return None, ""


def run(host, tc) -> list:
    """After the prose (turn.py, right after times_after) → extra `fin` rows for the tally. Books each confirmed finish."""
    cands = candidates(tc)
    if not cands:
        un = _unwritten(tc, orders(tc), []) if INTIM.mature(tc.save) and (getattr(tc, "narration", "") or "").strip() else {}
        if un:                                           # a finish was ordered but nobody is askable (e.g. also held): log it
            host.record({"tag": "v2_peakcatch", "turn": tc.turn, "asked": [], "who": [], "why": "no_candidates", **un})
        return []
    ids, why = ask(host, tc, cands)
    base = {"tag": "v2_peakcatch", "turn": tc.turn, "asked": [c["id"] for c in cands]}
    noact = {c["id"] for c in cands if c.get("no_act")}
    ords = orders(tc)
    if ids is None:
        host.record(dict(base, who=[], why=why, **_unwritten(tc, ords, [])))
        return []
    save, now = tc.save, int(tc.now_after)
    caught, rung, ml, where, fin, paths, dep = [], {}, {}, {}, [], {}, {}
    for x in ids:
        out = next((o for o in reversed(_outs(tc)) if x in o["pair"]), None) if x not in noact else None
        if out is None:                                  # no two-body act for them (path 2 · an arouse label): a synthesized out
            noact.add(x)
            out = _synth(tc, x)
        r = INTIM.catch_peak(save, out, x, now, tc.turn) if out else {}
        if not r:
            continue
        paths[x] = "no_act" if x in noact else "act"
        caught.append(x)
        rung[x] = r["rung"]
        rl = out.get("roles") or {}
        ev = {"who": r["pair"][0], "with": r["pair"][-1], "act": out.get("act")}
        if x in noact:                                   # no act: no inner target — a male's release lands outside (spray), else skip
            if (save.actors.get(x) or {}).get("sex") == "male":
                DEPTH.spray(save, ev, out, tc.player_input, tc.turn, now_min=now, only=[x])
                dep[x] = "outside" if out.get("cum") else "skipped:no_target"
            else:
                dep[x] = "skipped:not_male"
            for t_, e in (out.get("cum") or {}).items():
                if isinstance(e, dict) and e.get("by") == x:
                    ml[x], where[x] = e.get("ml"), e.get("where")
                    _stamp(save, x, tc.turn, r["rung"], t_, e)
        elif (save.actors.get(x) or {}).get("sex") == "male":
            owner, cs = _condom(save, x, out)
            DEPTH.deposit(save, ev, out, [x], tc.player_input, tc.turn, now, True, owner, cs, rl, DEPTH.kind_of(out.get("act")))
            DEPTH.spray(save, ev, out, tc.player_input, tc.turn, now_min=now, only=[x])
            for t_, e in (out.get("cum") or {}).items():
                if isinstance(e, dict) and e.get("by") == x:
                    ml[x], where[x] = e.get("ml"), e.get("where")
                    _stamp(save, x, tc.turn, r["rung"], t_, e)
        if x not in where:
            _stamp(save, x, tc.turn, r["rung"], None, None)
        rr = rl.get(x) or {}
        o2 = rl.get(rr.get("with")) if rr.get("with") else rr
        part = ((o2.get("used") if rr.get("get") else o2.get("got")) or [""])[0] if o2 else ""
        if x in noact:
            continue
        fat = {}                                         # FB9 F1 · where a caught male finish landed (marks finish_at · tally)
        if (save.actors.get(x) or {}).get("sex") == "male" and x in where:
            w_ = str(where[x] or "")
            fat[x] = "in_condom" if w_ == "condom" else ("elsewhere" if w_ == "outside" else "inside")
            if w_ == "outside" and part:
                from .turn import _AT_PART
                fat[x] = _AT_PART.get(part, "elsewhere")
        fin.append({"tag": "v2_sex", "who": r["pair"][0], "with": r["pair"][1], "fin": {x: part} if part else {}, "fat": fat})
    if caught:
        labels = [r for r in getattr(tc, "recs", None) or [] if r.get("tag") == "v2_sex"]
        tm = TALLY.times(save, [{"peaked": caught}], labels, now)
        if tm:
            host.record({"tag": "v2_times", "turn": tc.turn, "peaks": tm.get("peaks") or [], "times": tm.get("times") or [],
                         "unwritten": [], "caught": True})
    host.record(dict(base, who=caught, rung=rung, ml=ml or None, where=where or None, path=paths or None, deposit=dep or None,
                     why="" if caught else "none", **_unwritten(tc, ords, caught)))
    return [f for f in fin if f.get("fin") or f.get("fat")]


def _unwritten(tc, ords: dict, caught) -> dict:
    """FB9 F1 · a finish the player ORDERED that the prose did not show: nothing is booked, the log says so."""
    miss = sorted(x for x, o in ords.items() if o == "finish" and x not in caught and x not in machine_done(tc))
    return {"ordered_unwritten": miss} if miss else {}


def _stamp(save, who: str, turn: int, rung: str, to, e) -> None:
    """P4 · what the next turn continues from: the body keeps one small record of the caught finish."""
    bd = INTIM.body(save.db, who)
    bd["peakcatch"] = {"t": int(turn), "rung": rung, "to": to, "where": (e or {}).get("where") or "",
                       "over": bool((e or {}).get("over")), "run": int((e or {}).get("run") or 0)}
    INTIM.save_body(save.db, who, bd)


def after_line(save, who: str, turn: int) -> str:
    """P4 · the line for the turn AFTER a caught finish: marker · where it is · overflow · still going · breath · the face of
    the rung. '' when this body had no caught finish last turn."""
    rec = (INTIM.body(save.db, who).get("peakcatch") or {})
    if not rec or int(rec.get("t", -9)) != int(turn) - 1:
        return ""
    w = words()
    a = w["after"]
    bits = [w["after_marker"]]
    if rec.get("where"):
        tw = a["where"].get(rec["where"], "")
        if tw:
            bits.append(tw + (f" ของ{save.name(rec['to'])}" if rec.get("to") and rec["where"] not in ("outside", "condom") else ""))
        if rec.get("over"):
            bits.append(a["over"])
    if rec.get("run"):
        bits.append(a["run"])
    bits.append(a["breath"])
    note = INTIM.rung_note(save, who, rec.get("rung") or "")          # FACEHAB H4 12-12 · the face style's own finish note
    if note and who != PC:
        bits.append(note)
    return " · ".join(bits)


# ── FB9 F1 · the [FINISH] block's pieces (rendered by prompt/build.finish_block) ─────────────────────────────────────
def fwords() -> dict:
    return INTIM.table()["finish"]


def pace_word(save, who: str) -> str:
    """ไว | อึด | — · the finishing pace off the card (pace.cl × an unlock's speed)."""
    bd = INTIM.body(save.db, who)
    x = INTIM.pace_x(bd, "cl", who == PC)
    um = INTIM._umods(save.db, who, "cl")
    if um:
        x *= um["up"]
    p = fwords()["pace"]
    return p["fast"] if x > 1 else p["slow"] if x < 1 else p["normal"]


def _marks_slot(save, who, now, chain_n, rung, labels, present, turn) -> str:
    """FB9 F2 · the marks of this person that would come on if they finished now (now.peak true · now.chain +1 · the rung the
    face slot names · this turn's acts from `labels`) and are not on yet — name + short text, so the Narrator writes the sign in
    the same turn. Pure."""
    from . import marks as MK, persontext as PT
    w = fwords()["receipt"]
    ne = MK.now_events(save, [{"peaked": [who], "chain": {who: chain_n}, "rungs": {who: rung or ""}}], {},
                       labels=labels, present=present)
    cap = int(w.get("mark_chars") or 120)
    bits = []
    for mid, d in MK.would_come(save, who, now, turn, ne):
        txt = " ".join(str(PT.render(d.get("text") or "", save.db, who, d.get("toward")) or "").split())
        bits.append(w["mark"].format(name=d.get("name") or mid, text=(txt[:cap].rstrip() + ("…" if len(txt) > cap else ""))))
    return str(w.get("mark_join") or " / ").join(bits)


def _depth_where(save, who: str, out: dict, k_: str) -> str:
    """CLIMAXWIRE K2 12-13 · where `depth.deposit` would land this male's release: the SAME `depth.cum_where` call on the taker's depth
    (a mouth past the throat is the throat / the stomach, not 'the mouth corner'). '' = no depth known this turn (the old act-kind guess)."""
    if not k_:
        return ""
    rl = (out.get("roles") or {}).get(who) or {}
    target = rl.get("with") or next((x for x in (out.get("pair") or []) if x != who), None)
    d = ((out.get("fit") or {}).get(target) or {}).get("depth") if target else None
    if not isinstance(d, dict) or float(d.get("tip_in") or 0) <= 0:
        return ""
    return DEPTH.cum_where(d.get("kind") or k_, d, INTIM.height_of(save, target))


def receipt(save, who: str, out: dict, now_min: int, labels=None, present=None, turn: int = 0, recent=None) -> dict:
    """The advance receipt · what this body's finish WOULD be — PURE (nothing is written). Slots in fwords()["receipt"]["order"]:
    load (males: the band off intim's cum_ml + the card's force/len words, the words depth uses) · condom (ลงถุง when one is on
    and unspent) · face (the face level a finish pushes them to, as the peak rung's note — never for the PC: body only) · stamina (FB9 F3: the
    word they would be left at) · voice (FB9 F4: the sound at the moment of finishing, by the body's moan style — never one the
    last 3 turns' prose (`recent`) already carries)."""
    from . import depth as DP
    w = fwords()["receipt"]
    rc = {k: "" for k in w["order"]}
    out = out or {}
    now = int(now_min or 0)
    bd = INTIM.body(save.db, who)
    sex = (save.actors.get(who) or {}).get("sex")
    chain_n = int(bd.get("chain") or 0) + 1 if INTIM.chain_live(bd, now) else 1
    if sex == "male":
        card = DP.cum_card(save, who)
        size = INTIM.size_of(bd, sex)
        prev = bd.get("peak_at") if bd.get("peak_at") is not None else bd.get("pent_from")
        ml = DP.cum_ml_card(size, now, prev, chain_n, card)
        st0 = bd.get("condom") or {}
        k_ = DP.kind_of(out.get("act"))
        cond_ = bool((st0.get("on") and not st0.get("used") and not st0.get("broken")) and k_)
        dw = _depth_where(save, who, out, k_)               # CLIMAXWIRE K2 12-13 · the landing the engine's own deposit will book
        vk = ("condom" if cond_ else DP.visual_kind(dw) if dw else "mouth" if k_ == "mouth" else "inside" if k_ else "outside")
        txt = w["load"].format(band=DP.cum_band(ml), visual=DP.visual(DP.cum_band(ml), vk))
        if card["force"]:
            txt += w["force"].format(w=card["force"])
        if card["len"] and card["len"] != "ปกติ":
            txt += w["len"].format(w=card["len"])
        rc["load"] = txt
        st = bd.get("condom") or {}
        if st.get("on") and not st.get("used") and not st.get("broken"):
            rc["condom"] = w["condom_on"]
    if who != PC:
        pr = out.get("pair") or []
        other = next((x for x in pr if x != who), None)
        p = INTIM.pair(save.db, who, other) if other else {}
        rung = INTIM.rung_of(save, who, dict(bd), dict(p), chain_n, now, {}, fit=(out.get("fit") or {}).get(who), other=other)
        lv = INTIM.face_after_finish(save, who, rung, bd, now)      # FB9 F3 · the level a finish pushes them to
        rc["face"] = INTIM.rung_note(save, who, INTIM.face_rung(lv) or rung)   # FACEHAB H4 12-12 · style finish note   # (marks read the real rung)
    else:
        rung = ""
    try:                                                   # FACEHAB H2 12-12 · the tremor a finish would leave (NPC and PC — the word only)
        tl = INTIM.tremor_after_finish(save, who, rung or "peak-held", bd, chain_n, now)
        if tl >= 1:
            rc["tremor"] = w["tremor"].format(word=INTIM.tremor_word(tl))
    except Exception:
        pass
    try:                                                   # FB9 F3 · what a finish would leave them at
        from . import stamina as STM
        left = STM.after_finish(save, who, chain_n, bd)
        if left is not None:
            rc["stamina"] = (w["stamina_empty"] if STM.empty(left) else w["stamina"]).format(word=STM.word(left))
    except Exception:
        pass
    try:                                                   # FB9 F4 · the sound of finishing, by style
        from . import vox as VX
        rc["voice"] = VX.receipt_voice(save, who, int(turn or 0), recent or (), male=(sex == "male"))
    except Exception:
        rc["voice"] = ""
    try:                                                   # FB9 F2 · marks bound to this finish
        rc["marks"] = _marks_slot(save, who, now, chain_n, rung, labels, present, turn)
    except Exception:
        rc["marks"] = ""
    return rc


def receipt_text(rc: dict) -> str:
    w = fwords()["receipt"]
    bits = [rc[k] for k in w["order"] if rc.get(k)]
    return w["join"].join(bits) if bits else w["none"]


# ── CLIMAXWIRE 12-13 · the conditional finish passage on the [FINISH] line ──────────────────────────────────────────
def wired(tc) -> list:
    """The bodies whose [FINISH] line carries the full conditional passage this turn (at most wire.max): a body that may finish
    (not cold / held) and is at ใกล้ or ขอบ, or whose finish the player ORDERED, or that the Auditor's plan says should finish.
    Ordered first, then the higher stage. Lower stages keep the old one-line receipt. Pure."""
    save, w = getattr(tc, "save", None), fwords()["wire"]
    if not save:
        return []
    ids, plan = scene_people(tc), planned(tc)
    near = INTIM.ctable()["stages"]["ids"].index(w["from"])
    rows = []
    for i, x in enumerate(ids):
        rule = finish_rule(tc, x)
        if rule in ("hold", "cold"):
            continue
        st = stage_now(save, x)
        if st >= near or rule == "finish" or x in plan:
            rows.append((0 if rule == "finish" else 1, -st, i, x))
    return [r[3] for r in sorted(rows)][:int(w["max"])]


def hypo(tc, who: str, out: dict) -> dict:
    """The out as it WOULD be if this male finished now — a deep copy run through the engine's own deposit + spray with write=False
    (the real booking runs after the prose from peakcatch.run). Nothing is written."""
    import copy
    save, now, turn = tc.save, int(getattr(tc, "now_after", 0) or 0), int(getattr(tc, "turn", 0) or 0)
    h = copy.deepcopy(out)
    h["peaked"] = [who]
    h["cum"] = {t: e for t, e in (h.get("cum") or {}).items() if not (isinstance(e, dict) and e.get("by") == who)}
    bd = INTIM.body(save.db, who)
    chain_n = int(bd.get("chain") or 0) + 1 if INTIM.chain_live(bd, now) else 1
    prev = bd.get("peak_at") if bd.get("peak_at") is not None else bd.get("pent_from")
    h["_prev_peak"] = dict(h.get("_prev_peak") or {}, **{who: prev})
    h["chain"] = dict(h.get("chain") or {}, **{who: chain_n})
    pr = h.get("pair") or []
    ev = {"who": pr[0] if pr else who, "with": pr[-1] if pr else who, "act": h.get("act")}
    rl = h.get("roles") or {}
    owner, cs = _condom(save, who, h)
    kind = DEPTH.kind_of(h.get("act"))
    DEPTH.deposit(save, ev, h, [who], "", turn, now, False, owner, cs, rl, kind)
    if kind and not any(isinstance(e, dict) and e.get("by") == who for e in h["cum"].values()):
        # no depth was held this turn: the same guess the receipt makes (mouth · inside) — so the row still has a destination
        other = next((x for x in pr if x != who), None)
        card = DEPTH.cum_card(save, who)
        ml = DEPTH.cum_ml_card(INTIM.size_of(bd, "male"), now, prev, chain_n, card)
        st = bd.get("condom") or {}
        wh = ("condom" if st.get("on") and not st.get("used") and not st.get("broken")
              else {"mouth": "mouth", "vagina": "vagina", "anus": "rectum"}.get(kind, "vagina"))
        if other:
            h["cum"][other] = {"band": DEPTH.cum_band(ml), "where": wh, "ml": round(ml, 1), "by": who}
    DEPTH.spray(save, ev, h, "", turn, now_min=now, write=False, only=[who])
    return h


def _sound(save, who: str, male: bool, where: str, turn: int) -> str:
    """K3 · the release sound in *asterisks* (vox.climax_candidates · the seed leaving / the wet) — NOT the throat's 'เสียงตอนถึง'."""
    w = fwords()["wire"]
    try:
        from . import vox as VX
        c = VX.climax_candidates(save, who, male, where, turn, 1)
    except Exception:
        c = []
    if not c:
        return w["sound_none"]
    return (w["sound_when"] if c[0].get("when") else w["sound"]).format(w=c[0]["w"], when=c[0].get("when") or "")


def passage(tc, who: str, out: dict, rc: dict) -> str:
    """The conditional passage for `who` (an advance, pure): male = the engine's row on the hypothetical finish · female = the new
    frame, reusing the receipt's own face / voice / tremor pieces. Words: intimacy.json finish.wire."""
    from . import climaxdetail as CD
    save, turn = tc.save, int(getattr(tc, "turn", 0) or 0)
    w = fwords()["wire"]
    lo, hi = w["len"]
    lead = w["lead"].format(who=save.name(who))
    if (save.actors.get(who) or {}).get("sex") == "male":
        h = hypo(tc, who, out or _synth(tc, who))
        ent = [e for e in (h.get("cum") or {}).values() if isinstance(e, dict) and e.get("by") == who]
        where = str((ent[0] if ent else {}).get("where") or "")
        return lead + w["male"].format(lo=lo, hi=hi, pulses=CD._pulses(who, turn), sound=_sound(save, who, True, where, turn),
                                       facts=CD._row(save, tc, who, h, set()))
    # the receipt line already carries her face / throat sound / tremor / strength — the passage points at them, never repeats them
    return lead + w["female"].format(lo=lo, hi=hi, sound=_sound(save, who, False, "", turn),
                                     facevoice="" if (rc.get("face") or rc.get("voice")) else w["face_none"])


# CLIMAXWIRE's moan_grant (the near-turn taker grant) was removed 12-13 — the forcing distorted the prose.
