"""Face flash, weak legs, tremor, away, forbid

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from web.engine._host import BUILD as H

# ── moved code ──
def face_flash_narr(tc) -> str:
    """FACEHAB H1 12-11 · the Narrator: an NPC with the top ahegao habit slipped for a moment (the Auditor's `arouse` label named
    the one who last undid them) — habit.outside.text, once per game day per body (arouse decides · tc.face_flash). Per-turn
    tail only: never block A, never the cached card. Adults only, mature layer only."""
    from .. import intim as IN
    save = tc.save
    fl = getattr(tc, "face_flash", None) or []
    if not fl or not IN.mature(save):
        return ""
    tx = IN.table()["habit"]["outside"]["text"]
    return "\n".join(tx.format(name=save.name(a), by=save.name(b)) for a, b in fl
                     if a != "pc" and a in save.actors and IN.adult(save, a, tc.now_after))


def weak_legs_line(tc) -> str:
    """FACEHAB H4 12-12 · the Auditor (per-turn part C, never cached): who in the scene has no legs now (tremor ≥ weak_lv) — live probe:
    the machine held the walk, yet the plan sent them off and the prose walked them out 2/2. Mature layer · adults · NPCs only."""
    from .. import intim as IN
    save = tc.save
    try:
        if not IN.mature(save):
            return ""
        now = int(getattr(tc, "now_min", 0) or 0)
        ids = [a for a in (getattr(tc, "present", None) or []) if a != "pc" and a in save.actors
               and IN.adult(save, a, now) and IN.legs_weak(save, a, now)]
    except Exception:
        return ""
    return IN.tremor_table()["auditor"].format(names=", ".join(save.name(a) for a in ids)) if ids else ""


def tremor_narr(tc) -> str:
    """FACEHAB H2 12-12 · the Narrator: a body whose tremor is at weak_lv or more has no legs — said on a turn the intimate line did
    NOT carry (tc.intimate_said false · it already holds the tremor bit). NPC: they cannot walk off (the held-walk line when this
    turn's walk was refused, else the bit) · PC: only the body (they stagger — the player still decides). Per-turn tail only: never
    block A, never the cached card. Adults, mature layer only."""
    from .. import intim as IN
    save = tc.save
    if not IN.mature(save):
        return ""
    said = bool(getattr(tc, "intimate_said", False))       # H4 12-12 · the intimate line already holds the bits — but a weak NPC
    tt = IN.tremor_table()                                 # still gets the blocked line (live: the prose walked them out on request)
    held = getattr(tc, "tremor_held", None) or []
    rows = []
    ids = [x for x in (getattr(tc, "present_after", None) or []) if x != "pc"]
    for a in ([] if H.away(tc) else ["pc"]) + ids:
        if (a != "pc" and a not in save.actors) or not IN.adult(save, a, tc.now_after):
            continue
        lv = IN.tremor_level(save, a, None, tc.now_after)
        if lv < int(tt["weak_lv"]):
            continue
        if a == "pc":
            if not said:
                rows.append(tt["pc_walk"].format(name=save.name(a)))
        else:
            rows.append(tt["blocked"].format(name=save.name(a)))   # H4 12-12 · every weak NPC, held this turn or not
    return "\n".join(rows)


def away_narr(tc) -> str:
    """10-20 AWAY · the Narrator: who left on an errand (this turn or before) and is not back by the turn's end — probe
    A3/A4: the prose had her fetch the water and come back in the same turn, then walk in again the next."""
    from .. import away as AW, brain as BR, intim as IN
    save, rows = tc.save, []
    peeked = {b.get("who") for b in getattr(tc, "lewd_beats", None) or [] if b.get("kind") == "peek"}
    for a in save.npcs():
        if a in (tc.present_after or []):
            continue
        u = AW.until(save.db, a, tc.now_after)
        if u:
            st = BR.state(save.db, a)
            sv = IN.solo_view(save.db, a, tc.now_after)
            # PEEK P1g (ชนบท T21: a sound through the wall, then 'เงียบไปราวกับไม่มีอะไรเกิดขึ้น' — the prose ended it on its own)
            how = ""
            if sv:
                left = "เพิ่งไปถึง" if sv["armed"] else f"ใกล้เสร็จ {IN.cl_band(sv['cl']) or 'ยังไกล'} · อีกราว {sv['left']} นาที"
                how = f" · กำลังช่วยตัวเองอยู่ ({left}) — ยังไม่เสร็จ: ห้ามเขียนว่าหยุด เงียบไป หรือเสร็จ เว้นแต่ [LEWD] บอก"
            if a in peeked:                              # PEEK P2 live P2: '[ยังไม่กลับ] … nothing in this room' + the peep line →
                how += (f" · {save.name('pc')}กำลังแอบดู/แอบฟังอยู่ที่ห้องนั้น: {save.name(a)}อยู่ในห้องนั้นจริง "   # the prose made
                        "(ไม่ใช่ห้องว่าง) — เขียนสิ่งที่ PC เห็น/ได้ยินตาม [LEWD]")                               # her room empty
            rows.append(f"{save.name(a)} ({st.get('away_for') or 'ออกไปทำธุระ'} ที่{save.place_name(save.where(a))} · กลับได้ราว "
                        f"{u // 60 % 24:02d}:{u % 60:02d}{how})")
    # PEEK · their own hand in another room with no errand on the books: the solo line used to ride only on an AWAY row,
    # so the Narrator was told nothing and wrote him calm in the PC's room (live หาทำ (copy) T153-155). Same promise as
    # the away row: not in this room, no lines, at most a sound through the wall.
    solo = []
    for a in save.npcs():
        if a in (tc.present_after or []) or save.where(a) == tc.here_after or AW.until(save.db, a, tc.now_after):
            continue
        if not IN.solo_on(save.db, a, tc.now_after):       # one file read per person; the tick only for the few at it
            continue
        sv = IN.solo_view(save.db, a, tc.now_after)
        if not sv:
            continue
        left = "เพิ่งไปถึง" if sv["armed"] else f"ใกล้เสร็จ {IN.cl_band(sv['cl']) or 'ยังไกล'} · อีกราว {sv['left']} นาที"
        solo.append(f"{save.name(a)} (อยู่ที่{save.place_name(save.where(a))} · กำลังช่วยตัวเอง {left})")
    solo_tail = ("[นอกฉาก] " + " · ".join(solo) + " — ไม่อยู่ในฉากนี้: ห้ามเขียนว่าอยู่ในห้องนี้ พูด หรือทำอะไรกับ PC "
                 "(ได้ยินเสียงแว่วจากที่นั่นได้ถ้า PC อยู่ใกล้) · ยังไม่เสร็จ: ห้ามเขียนว่าหยุด เงียบไป หรือเสร็จ เว้นแต่ [LEWD] บอก"
                 ) if solo else ""
    done = [f"{save.name(a)} เสร็จไปแล้วราว {m // 60 % 24:02d}:{m % 60:02d} (ยังอยู่ที่{save.place_name(save.where(a))})"
            for a, m in IN.solo_done_between(save, int(getattr(tc, "clock0", tc.now_after)), tc.now_after)
            if a not in (tc.present_after or [])]
    away_block = ("[ยังไม่กลับ] " + " · ".join(rows) + " — จบเทิร์นนี้ทุกคนในนี้ยังไม่กลับเข้ามา (แม้ [TRUE THIS TURN] จะบอกว่ากลับ ให้ยึดข้อนี้): "
                  "ห้ามเขียนว่ากลับมา ถือของกลับมา หรือพูด/ทำอะไรในห้องนี้หลังออกไป (ได้ยินเสียงจากที่นั่น หรือ PC นึกถึงได้)") if rows else ""
    tail = ("[ช่วยตัวเอง] " + " · ".join(done) + " — เขียนได้เฉพาะสิ่งที่ PC ได้ยิน/เห็นจากที่ที่อยู่") if done else ""
    return "\n".join(x for x in (away_block, solo_tail, tail) if x)


def forbid_line(tc) -> str:
    save = tc.save
    parts = ["ห้ามเพิ่มคนที่มีชื่อนอกจาก [PRESENT]/[CHARACTERS]"]
    if tc.here_after == tc.here:
        parts.append(f"ห้ามย้ายออกจาก{save.place_name(tc.here)}")
    parts.append("ห้ามให้เวลาผ่านเกิน [TIME]")
    parts.append("ห้ามเปลี่ยนสถานะที่ไม่อยู่ใน [TRUE THIS TURN]")
    return "[FORBID] " + " · ".join(parts)
