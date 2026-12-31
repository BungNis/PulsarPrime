"""Lewd scene, peeking, cut-off, sneak

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import brain as BRAIN
from . import cutaway as CUT
from . import intim as INTIM
from . import lewd as LEWD
from . import powers as POWERS
from . import sneak as SNEAK
from .scene import PC
from .scene import write as save_write
from pathlib import Path
from web.engine._host import TURN as H

# ── moved code ──
# ── 10-19 LEWD · what the PC meets of the lewd things done when nobody looks ─────────────────────────
LEWD_KW = ("แอบ", "ซ่อน", "รีบ", "สะดุ้ง", "ตกใจ", "หน้าแดง", "หาย")


def _lewd_beat(host, tc, kind: str, a, text: str, kws=(), **rec):
    """One machine-decided moment: into the plan's must-hold beats ([FORCED]) and the Narrator's [LEWD] line."""
    tc.forced.append((f"lewd:{kind}:{a or ''}", text, tuple(kws) or LEWD_KW))
    tc.lewd_beats = (getattr(tc, "lewd_beats", None) or []) + [{"kind": kind, "who": a, "text": text}]
    host.record({"tag": f"v2_lewd_{kind}", "turn": tc.turn, "who": a, **rec})


def lewd_scene(host, tc, states):
    """① · LEWD for the scene the PC is in: the hour's roll for the people HERE (the off-screen walk did everyone else) —
    with the PC awake only a covert act can happen, and it is a must-hold beat · an act still going on in this room (the
    PC woke, or someone peeps in) · a trace the PC comes across (their own line touching it, or the notice roll) · a sound
    through the wall. The PC asleep sees nothing (SNEAK ③): what happens is only kept."""
    save = tc.save
    tc.lewd_beats, tc.lewd_missing, tc.heard_maybe = [], [], ""
    if not INTIM.mature(save):
        return
    if tc.pc_slept_pre:
        LEWD.learn_pc_bed(save)
    asleep_of = (lambda x: BRAIN.is_asleep((states[x] or {}).get("values")) if x in states else LEWD._asleep_store(save, x))
    awake = not tc.pc_slept_pre or tc.wakes
    held = SNEAK.watch_npc(save.db) if getattr(tc, "asleep_turn", False) else None
    for a in tc.present:
        if a == held or not LEWD.can_lewd(save, a, tc.now_min):
            continue
        st = LEWD.state(save.db, a)
        due = LEWD.marks_due(st, tc.now_min)
        if not due:
            continue
        # FB9 F5 · no dice in the PC's scene any more — the Auditor's `lewd` label says it (④). The hours here are spent.
        if awake:
            st["t"] = due[-1]
            LEWD.save_state(save.db, a, st)
            continue
        e = LEWD.hour(save, a, due[-1], tc.seed, tc.turn, asleep_of=asleep_of, record=host.record, in_scene=True)
        if e.get("act") and awake:
            LEWD.mark(save, a, e["id"], seen=True)
            _lewd_beat(host, tc, "scene", a, f"{save.name(a)} {LEWD.act_text(save, a, e['act'], e.get('to'))} — "
                       "เขาทำเองโดยไม่มีใครสั่ง แบบเนียนๆ คิดว่าไม่มีใครทันเห็น (จะถูกจับได้หรือไม่ ขึ้นกับฉาก)", act=e["act"], to=e.get("to"))
    if not awake:
        return
    unseen = POWERS.is_on(save, PC, tc.now_min, "invisible")              # PEEK P3 · the PC's powers at work since an earlier turn
    through = POWERS.is_on(save, PC, tc.now_min, "through")
    peeked = dict(LEWD.peeks(save, tc.player_input, tc.here, tc.now_min, through=bool(through)))   # PEEK P2 · watching, not walking in
    for room, how in peeked.items():
        for a, e in LEWD.ongoing(save, room, tc.now_min):
            if e.get("place") != room:
                continue
            _peek_beat(host, tc, a, e, room, how)
        if how == "inside":
            tc.lewd_enter = room                        # crept in: the PC is in that room now, seen or not
    for room in LEWD.enters(save, tc.player_input, tc.here):    # live K1: the plan walked in with no move label
        if room in peeked:
            continue
        for a, e in LEWD.ongoing(save, room, tc.now_min):
            if e.get("place") != room:
                continue
            tc.lewd_enter = room
            if unseen:                                   # walked in unseen = crept in: they may still notice (sound)
                _peek_beat(host, tc, a, e, room, "inside")
                continue
            r = LEWD.acts(save.db).get(e["act"]) or {}
            cut = LEWD.interrupt(save, a, e, tc.now_min, tc.turn)          # PEEK P2 ก · walked in on: it stops short
            _lewd_beat(host, tc, "caught", a, f"{save.name(PC)}เข้าไปใน{save.place_name(room)} (ป้าย move ไปที่ {room}) แล้วเห็นคาตา: "
                       + LEWD.render(save, r.get("caught") or r.get("th") or e["act"], a, e.get("to")) + _cut_words(save, a, tc.now_min, cut),
                       kws=(save.name(a), "เห็น", "ตกใจ", "สะดุ้ง"), act=e["act"], to=e.get("to"), enter=room)
    for a, e in LEWD.ongoing(save, tc.here, tc.now_min):
        r = LEWD.acts(save.db).get(e["act"]) or {}
        if e.get("tplace") == tc.here and e.get("place") != tc.here:      # someone peeping in from next door
            if LEWD.notice_roll(tc.seed, tc.turn, e["id"]) >= LEWD.table()["notice"]["plain"]:
                continue
        if e.get("peeked") == tc.turn:
            continue
        if unseen and e.get("place") == tc.here:        # PEEK P4 · unseen in the same room: they may notice (a roll), not caught
            _peek_beat(host, tc, a, e, tc.here, "inside")
            continue
        cut = LEWD.interrupt(save, a, e, tc.now_min, tc.turn)
        _lewd_beat(host, tc, "caught", a, f"{save.name(PC)}เห็นคาตา: " + LEWD.render(save, r.get("caught") or r.get("th") or e["act"], a, e.get("to"))
                   + _cut_words(save, a, tc.now_min, cut), act=e["act"], to=e.get("to"))
    for a, y in sorted(LEWD.traces_at(save, tc.here, tc.now_min), key=lambda z: (not LEWD.touched(tc.player_input, z[1]), z[1]["id"])):
        hit = LEWD.touched(tc.player_input, y) or (not y.get("hidden") and
                                                   LEWD.notice_roll(tc.seed, tc.turn, y["id"]) < LEWD.table()["notice"]["plain"])
        if not hit:
            continue
        got = LEWD.find(save, a, y["id"], tc.turn)
        text = LEWD.render(save, y["text"], a, y.get("to"), piece=y.get("piece"))
        _lewd_beat(host, tc, "found", a, f"{save.name(PC)}สังเกตเห็น: {text}" + (" — ของชิ้นนั้นได้คืนแล้ว" if got.get("returned") else "")
                   + " (ผู้เล่นยังไม่รู้ว่าใครทำ เว้นแต่ร่องรอยบอกเอง)", kws=tuple(y.get("words") or ()), trace=y["id"])
        break                                            # one find a turn
    # SHIPPLAY 12-27 · the one who made it stands here now: nothing is heard through the wall (live: 5 of 5 were in the scene)
    for a, e in [x for x in LEWD.heard(save, tc.here, tc.now_min, int(getattr(tc, "clock0", tc.now_min)) - 60) if x[0] not in tc.present][:1]:
        LEWD.mark(save, a, e["id"], heard=tc.turn)
        on = INTIM.solo_on(save.db, a, tc.now_min)        # PEEK P1g · ชนบท T21: the prose let it 'go quiet' on its own
        tc.heard_maybe = (f"{save.place_name(e['place'])}: เสียงหอบกลั้นและเสียงขยับตัวเบาๆ ของผู้ใหญ่คนหนึ่งที่มีอยู่ในเรื่องแล้ว "
                          "(PC ไม่รู้ว่าใคร)" + (" · คนในนั้นยังทำต่ออยู่ ไม่ได้หยุดเพราะ PC" if on else ""))
        host.record({"tag": "v2_lewd_heard", "turn": tc.turn, "who": a, "act": e["act"]})
    tc.lewd_missing = LEWD.missing(save, PC)


def _cut_words(save, a, now_min, cut) -> str:
    """PEEK P2 · the words after a walk-in: stopped short (not finished) + how they take it (their restraint)."""
    if not cut.get("stopped"):
        return ""
    w = LEWD.react_word(save, a, now_min)
    return " — หยุดกลางคัน ยังไม่เสร็จ (ห้ามเขียนว่าเสร็จ)" + (f" · ท่าที: {w}" if w else "")


def _peek_beat(host, tc, a, e, room, how, plan=True):
    """PEEK P2 ข · the PC watches an act going on next door: the machine rolls whether they notice, the Narrator is told."""
    save = tc.save
    got = LEWD.peek_resolve(save, a, e, how, tc.now_min, tc.seed, tc.turn, tc.player_input)
    verb = "แอบฟัง" if how == "ear" else ("ย่องเข้าไปดู" if how == "inside" else "แอบดู")
    seen = LEWD.act_text(save, a, e["act"], e.get("to"))
    sv = INTIM.solo_view(save.db, a, tc.now_min)
    near = f" (ใกล้เสร็จ {INTIM.cl_band(sv['cl']) or 'ยังไกล'})" if sv and not sv.get("armed") else ""
    head = f"{save.name(PC)}{verb}{save.name(a)}ที่{save.place_name(room)} ({save.name(a)}อยู่ในห้องนั้นจริง กำลังทำอยู่): {seen}{near}"
    if got["result"] == "unaware":
        text = head + f" — {save.name(a)}ยังไม่รู้ตัวว่าถูก{verb[3:] if how != 'inside' else 'แอบดู'} (เครื่องทอยแล้ว): ห้ามเขียนว่าสะดุ้ง หยุด เงียบลง หรือหันมามอง"
    elif got["result"] == "shown":
        text = head + f" — {save.name(a)}รู้ตัวแล้วแต่แกล้งทำเป็นไม่รู้ ทำต่อให้ดู: เขียนเป็นท่าทีเล็กๆ ห้ามบอกตรงๆ ว่ารู้"
    else:
        w = LEWD.react_word(save, a, tc.now_min)
        text = head + f" — {save.name(a)}รู้ตัวว่าถูกแอบ{'ฟัง' if how == 'ear' else 'ดู'} (เครื่องทอยแล้ว): หยุดกลางคัน ยังไม่เสร็จ" + (f" · ท่าที: {w}" if w else "")
    rec = dict(act=e["act"], to=e.get("to"), how=how, result=got["result"], pct=got["pct"], roll=got["roll"], why=got["why"])
    if plan:                                             # ① · before the plan: a must-hold beat too
        _lewd_beat(host, tc, "peek", a, text, kws=(save.name(a),), **rec)
    else:                                                # ④ · the plan is made: the Narrator's [LEWD] line only
        tc.lewd_beats = (getattr(tc, "lewd_beats", None) or []) + [{"kind": "peek", "who": a, "text": text}]
        host.record({"tag": "v2_lewd_peek", "turn": tc.turn, "who": a, "label": True, **rec})


def lewd_arrive(host, tc):
    """④ · the PC's move this turn took them into a room where someone is in the middle of it → the Narrator writes it
    (the plan was made before anyone knew)."""
    save = tc.save
    room = getattr(tc, "lewd_enter", None)
    if room and tc.here_after == tc.here and room in save.places:     # the forced walk-in, the plan sent no move: the machine's
        save.set_where(PC, room)
        tc.here_after, tc.present_after = room, save.present(room)
        host.record({"tag": "v2_lewd_enter", "turn": tc.turn, "to": room})
    if not INTIM.mature(save):
        return
    # PEEK P2 · the planner's peek label (the player's words missed it at ①): the engine rolls who notices
    for ev in [x for p in (getattr(tc, "checked", None) or {}).get("labels", {}).values() for x in p if x.get("t") == "peek"][:1]:
        for a, e in LEWD.ongoing(save, ev["at"], tc.now_min):
            if e.get("place") == ev["at"] and e.get("peeked") != tc.turn:
                _peek_beat(host, tc, a, e, ev["at"], ev["how"], plan=False)
        if ev["how"] == "inside" and tc.here_after == tc.here and ev["at"] in save.places:
            save.set_where(PC, ev["at"])
            tc.here_after, tc.present_after = ev["at"], save.present(ev["at"])
    if tc.here_after == tc.here:
        return
    unseen = POWERS.is_on(save, PC, getattr(tc, "now_after", tc.now_min), "invisible")
    for a, e in LEWD.ongoing(save, tc.here_after, tc.now_min):
        if e.get("place") != tc.here_after or e.get("peeked") == tc.turn:
            continue                                     # crept in and rolled already (PEEK P2 ข)
        if unseen:                                       # PEEK P4 · arrived unseen: a roll, not a walk-in
            _peek_beat(host, tc, a, e, tc.here_after, "inside", plan=False)
            continue
        r = LEWD.acts(save.db).get(e["act"]) or {}
        cut = LEWD.interrupt(save, a, e, tc.now_min, tc.turn)       # PEEK P2 ก · walked in on: it stops short
        tc.lewd_beats = (getattr(tc, "lewd_beats", None) or []) + [
            {"kind": "caught", "who": a, "text": f"{save.name(PC)}เปิดเข้ามาเจอคาตา: " + LEWD.render(save, r.get("caught") or r.get("th") or e["act"], a, e.get("to"))
             + _cut_words(save, a, tc.now_min, cut)}]
        host.record({"tag": "v2_lewd_caught", "turn": tc.turn, "who": a, "act": e["act"], "to": e.get("to"), "arrive": True,
                     "stopped": bool(cut.get("stopped"))})


# ── 10-19 CUTAWAY · the camera with someone else (docs/plans/แผนสลับมุมมอง (CUTAWAY).md) ─────────────────
_PC_KEYS = ("who", "to", "by", "a", "b", "with", "from", "owner", "giver", "taker", "target", "id")


def touches_pc(ev: dict) -> bool:
    """A label that names the PC as one of its people (who · to · by · …, or in a list of them)."""
    for k in _PC_KEYS:
        v = ev.get(k)
        if v == PC or (isinstance(v, list) and PC in v):
            return True
    return False


def cut_off_pc(host, tc):
    """CV4 · the camera is away: the plan's labels and cast rows that take in the PC go (the PC is off-page) — the
    Auditor was told, this is the machine holding the wall."""
    ch = tc.checked
    dropped = []
    for p in list(ch["labels"]):
        keep = [ev for ev in ch["labels"][p] if not touches_pc(ev)]
        dropped += [ev.get("t") for ev in ch["labels"][p] if touches_pc(ev)]
        ch["labels"][p] = keep
    cast = tc.plan.get("cast") or []
    tc.plan["cast"] = [c for c in cast if c.get("id") != PC]
    if dropped or len(cast) != len(tc.plan["cast"]):
        host.record({"tag": "v2_cut_off_pc", "turn": tc.turn, "labels": dropped, "cast": len(cast) - len(tc.plan["cast"])})


def cut_follow(host, tc):
    """CV3 · the scene ends where the one followed is (they walked on → the camera with them) · CV6 (6ข) · they reached
    the PC → the mode ends this turn, the prose stops as they arrive (the player answers next turn)."""
    save, npc = tc.save, tc.cut["npc"]
    at = save.where(npc)
    if at and at == save.here() and not SNEAK.asleep(save, PC):   # WANT W5 · the PC asleep there answers nothing: stay with them
        CUT.end(save.db)
        tc.cut["arrived"] = True
        tc.here_after = at
        host.record({"tag": "v2_cutaway", "turn": tc.turn, "op": "end", "why": "arrived", "npc": npc})
    else:
        tc.here_after = at or tc.here


def cut_record(host, tc):
    """After the log: a turn told away from the PC is marked (the history the models read says so — 7ก) · the strip's
    'intimate scene' reads this turn's own test."""
    cut = getattr(tc, "cut", None) or {}
    db = tc.save.db
    if CUT.away(cut):
        CUT.mark_turn(db, tc.turn, cut["npc"])
        if cut["mode"] == "enter":
            host.record({"tag": "v2_cutaway", "turn": tc.turn, "op": "start", "npc": cut["npc"]})
    elif cut.get("mode") in ("back", "pc"):
        host.record({"tag": "v2_cutaway", "turn": tc.turn, "op": "end", "why": cut["mode"], "npc": cut.get("npc")})
    CUT.set_scene(db, H.turn_intimate(tc) and not CUT.away(cut), [a for a in tc.present_after if a in tc.save.actors])


CUT_NOTES = {"no_one": "🎬 ไม่พบคนชื่อนี้ — ยังไม่สลับมุมมอง", "gone_pick": "🎬 {npc} ไม่อยู่ในโลกแล้ว — ยังไม่สลับมุมมอง",
             "with_pc": "🎬 {npc} อยู่กับ{pc}อยู่แล้ว — ไม่ต้องสลับมุมมอง", "gone": "🎬 {npc} ไม่อยู่ในโลกแล้ว — กลับมุมผู้เล่น"}


def cut_floats(tc) -> list:
    """The floating line that says where the camera went this turn (CV8) — the strip over the input says it all along."""
    cut = getattr(tc, "cut", None) or {}
    save = tc.save
    pc, npc = save.name(PC), CUT.shown(save, cut.get("npc") or cut.get("pick") or "")   # a stranger stays unnamed
    if cut.get("note"):
        return [{"type": "cut", "text": CUT_NOTES[cut["note"]].format(npc=npc, pc=pc)}]
    if cut.get("arrived"):
        return [{"type": "cut", "text": f"🎬 {npc}มาถึงตัว{pc} — กลับมุมผู้เล่น"}]
    if cut.get("mode") == "enter":
        return [{"type": "cut", "text": f"🎬 สลับมุมมอง: {npc} · {save.place_name(tc.here)}"}]
    if cut.get("mode") in ("back", "pc"):
        return [{"type": "cut", "text": f"↩ กลับมาที่{pc}"}]
    return []


# ── 10-18 SNEAK · the PC fell asleep this turn → one roll for this sleep ─────────────────────────────
def sneak_npc_close(host, tc):
    """WANT W5 · the turn that watched a sneak on an NPC: its sex label came (the turn's own machines did it all) → done ·
    no label → the tables do it now (act_offpage), so watching never makes it NOT happen."""
    sw = getattr(tc, "sneak_npc_watch", None)
    if not sw:
        return
    pair = {sw["npc"], sw["target"]}
    if any(op[0] == "sex" and {op[1].get("who"), op[1].get("with")} == pair for op in tc.ops):
        SNEAK.npc_mark(tc.save.db, sw["id"], done=True)
        host.record({"tag": "v2_sneak_npc_done", "turn": tc.turn, "who": sw["npc"], "to": sw["target"], "watched": True})
    else:
        SNEAK.apply_npc(tc.save, dict(sw, watched=True), tc.now_after, tc.seed, tc.turn, record=host.record)


def sneak_npc_floats(tc) -> list:
    """WANT W5 · a sneak on an NPC opened off the page this turn (the PC is not there) → the warning the player can tap to
    switch the view to the one doing it (CUTAWAY /มุมมอง) before its time is up."""
    from . import reveal as RV
    save, out = tc.save, []
    for e in SNEAK.npc_state(save.db)["open"]:
        if e["how"] != "off" or e["told"] or e["done"]:
            continue
        SNEAK.npc_mark(save.db, e["id"], told=True)
        shown = RV.pc_name(save, e["npc"]) or "ใครบางคน"      # BADGES · a stranger's true name never rides a chip
        tname = RV.pc_name(save, e["target"]) or "ใครบางคน"
        nm = RV.pc_name(save, e["npc"]) or save.name(e["npc"])  # the command still has to resolve
        out.append({"type": "sneak_npc", "id": e["id"], "npc": e["npc"], "name": shown,
                    "text": f"🌙 {shown} ย่องเข้าหา{tname}ที่หลับอยู่ — แตะเพื่อสลับมุมมองไปดู",
                    "cmd": f"/มุมมอง {nm}", "until": e["until"]})
    return out


def sneak_npc_closes(tc) -> list:
    """BADGES 11-09 · a sneak that is over (watched and written, or done off the page when its time ran
    out) took its chip down on the server, but the client chip stayed until the player tapped ✕. One
    close event per entry, once — the chip removes itself the moment its sneak is no longer happening."""
    out = []
    for e in SNEAK.npc_state(tc.save.db)["open"]:
        if not e.get("done") or e.get("closed_told"):
            continue
        SNEAK.npc_mark(tc.save.db, e["id"], closed_told=True)
        out.append({"type": "sneak_npc_close", "id": e["id"]})
    return out


def sneak_after(host, tc):
    """SN4 · the turn the PC went to sleep (was awake at its start, asleep at its end): roll once for this sleep. A hit
    → Turn/sneak.json waits (a reload asks again · a new line is refused until it is answered) + the warning event."""
    pre = getattr(tc, "skip_sneak", None)                 # FB8 P5 · the skip stopped for this visit: ask now
    if pre and PC in (getattr(tc, "states_after", None) or {}) \
            and BRAIN.is_asleep((tc.states_after[PC] or {}).get("values")):
        return sneak_prompt(host, tc.save, tc.now_after, tc.turn, "morning", pre=pre)
    if not INTIM.mature(tc.save) or getattr(tc, "pc_slept_pre", True) or PC not in (getattr(tc, "states_after", None) or {}):
        return None
    if not BRAIN.is_asleep((tc.states_after[PC] or {}).get("values")) or SNEAK.rolled(tc.save.db, tc.turn):
        return None
    return sneak_prompt(host, tc.save, tc.now_after, tc.turn, "sleep")


def sneak_prompt(host, save, now_min: int, turn: int, kind: str, pre=None):
    """Roll for the sleep that began on `turn` → the warning event, or None. Also used by a faint (death 'live').
    FB8 P5 · `pre` = the hit the skip already rolled (skip_pre) — asked as it is, never rolled twice."""
    SNEAK.mark_rolled(save.db, turn)
    if pre:
        r = pre
    else:
        targets = SNEAK.sleepers(save, now_min, pc_asleep=True)   # WANT W5 · the PC or whoever sleeps beside/near them
        r = SNEAK.roll(save, now_min, turn, targets)
        host.record({"tag": "v2_sneak_roll", "turn": turn, "kind": kind, "hit": r.get("npc"), "target": r.get("target"), "pct": r.get("pct"),
                     "candidates": [[a, c["pct"], c.get("target")] for a, c in SNEAK.candidates(save, now_min, targets)]})
    if not r:
        a = SNEAK.bedside(save, now_min, turn) if kind != "faint" else ""
        if a:                                              # TRUEHEART 12-27 ง1 · a lover beside them: told to the next turn, no window
            save_write(Path(save.db) / "Turn" / "bedside.json", {"who": a, "turn": int(turn)})
            host.record({"tag": "v2_bedside", "turn": turn, "who": a})
        return None
    from . import reveal as RV
    name = RV.pc_name(save, r["npc"]) or "ใครบางคน"
    tgt = r.get("target") or PC
    tname = None if tgt == PC else (RV.pc_name(save, tgt) or save.name(tgt))
    SNEAK.set_pending(save.db, {"turn": turn, "npc": r["npc"], "name": name, "pct": r["pct"], "kind": kind, "stage": "ask",
                                "target": tgt, "tname": tname})
    return {"type": "sneak_prompt", "turn": turn, "npc": r["npc"], "name": name, "kind": kind, "target": tgt, "tname": tname}
