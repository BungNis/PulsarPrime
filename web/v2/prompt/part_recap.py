"""Skeleton, relations, mood, history tail, counts

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from .. import cutaway as CUT
import re
from web.engine._host import BUILD as H

# ── moved code ──
GEN_OPEN_HEAD = ("[GEN_OPEN] (people made by the system whose words are not written yet — describe each ONCE the first time you "
                 "show that part, in line with the skeleton, in the words the card will keep; it is locked after you write it)")
GEN_PART_TH = {"about": "ที่มา", "face": "หน้า", "narr": "คำเรียก"}


def gen_skeleton(save, aid: str) -> str:
    """NPCGEN N3 · one line: what is still unwritten about a made person + the skeleton to write it from. Each skeleton
    part goes away when its slot is locked (about → role · traits; face → signature · race). Never an intim field —
    role, the normal face's trait words and the signature only."""
    from .. import persona as PS, looks as LK, npcgen as NG, races as RACES
    op = save.gen_open(aid)
    if not op:
        return ""
    c = save.actors.get(aid) or {}
    bits = []
    if "about" in op:
        if c.get("role"):
            bits.append(str(c["role"])[:40])
        from .. import card as CD
        known = PS.traits(save.db)
        tr = [known[t]["th"] for t in (CD._face_of(CD._file(save.db, aid, "persona.json"), "normal") or {}).get("traits", [])
              if t in known][:3]
        if tr:
            bits.append("นิสัย " + "/".join(tr))
    if "face" in op:
        sig = [str(x)[:45] for x in (LK.load(save.db, aid).get("signature") or [])[:2]]
        if sig:
            bits.append("เด่น " + " · ".join(sig))
        if c.get("race") and c["race"] != "human":
            st = NG.strain_name(save.db, c)
            bits.append("เผ่า " + RACES.name(save.db, c["race"]) + (f" สาย{st}" if st else ""))
    return f"{c.get('name') or aid}: ยังไม่บรรยาย " + "·".join(GEN_PART_TH[x] for x in op) + (" — โครง: " + " | ".join(bits) if bits else "")


def gen_block(save, ids) -> str:
    rows = [r for r in (gen_skeleton(save, a) for a in dict.fromkeys(ids) if a != "pc" and a in save.actors) if r]
    return (GEN_OPEN_HEAD + "\n" + "\n".join(rows)) if rows else ""


def rel_block(save, present, t_min: int, view: str) -> str:
    """5C.4 · how the people here feel — toward the PC (always, 'ไม่รู้จัก' included) and toward each other (only
    pairs that know each other). Words only, as of today: they change when a band changes, so this rides at the
    tail of layer B (per scene) and costs a cache miss only on the turn a feeling crosses a word."""
    from .. import rel as REL
    day = int(t_min) // 1440
    npcs = [a for a in present if a != "pc" and a in save.actors]
    inset = set(npcs)                                  # 5.10 · only the files that exist (a crowd of 16 was 240 reads)
    pairs = [(a, "pc") for a in npcs] + [(a, b) for a in npcs for b in REL.others(save.db, a)
                                         if b in inset and b != a and REL.knows(save.db, a, b)]
    if not pairs:
        return ""
    # 5.10 · everyone here who does not know the PC on ONE line (a crowd of strangers was a line each)
    unknown = [a for a, b in pairs if b == "pc" and (lambda r: not r or r["axes"]["bond"] <= 0)(REL.now(save.db, a, "pc", day))]
    rest = [(a, b) for a, b in pairs if not (b == "pc" and a in unknown)]
    uw = REL.table()["unknown_word"]
    if view == "narrator":
        lines = [REL.narrator_line(save, a, b, day) for a, b in rest]
        if unknown:
            lines.append(f"[R:{'·'.join(save.name(a) for a in unknown)}→{save.name('pc')}|{uw}]")
        return "\n".join(lines)
    lines = [REL.auditor_line(save, a, b, day) for a, b in rest]
    if unknown:
        lines.append(f"{','.join(unknown)}→pc: {uw}")
    return "[REL]\n" + "\n".join(lines)


def mood_line(save, people, t_min: int, *, ids: bool = False) -> str:
    """5C.3 · feelings that linger on people here (set on an earlier turn, not yet faded) — the Auditor gets the ids
    to carry them on; the Narrator gets words for people who are here but not in this turn's cast."""
    from .. import emo as EMO
    with_ids = ids
    out = []
    for a in people:
        if a == "pc" or a not in save.actors:
            continue
        now = EMO.now(save.db, a, t_min, save.actors.get(a))
        if now:
            out.append(f"{a if with_ids else save.name(a)}: " + "·".join((f"{k}:{l}={EMO.word(k, l)}" if with_ids else EMO.word(k, l)) for k, l in now))
    return ("[MOOD] " + " · ".join(out)) if out else ""


def history_tail(turns, n: int, save=None, full_n: int = 2) -> str:
    """CLARITY5 C5 · the newest `full_n` turns in full, the ones before them only as their last TAIL_CH characters
    with a leading … and the real length. Before this every row was a 700-char tail that began mid-sentence and the
    model read the scene as a different one (วัฒน์: *"การบรรยายบางครั้งก็ไม่ต่อเนื่อง … มันดันคิดว่าคนละเรื่อง"*)."""
    cuts = CUT.turns_map(save.db) if save is not None else {}
    shown = list(turns[-n:]) if n else []
    full_from = len(shown) - max(0, int(full_n))
    rows = []
    for i, t in enumerate(shown):
        p = (t.get("player") or "").strip()
        a = (t.get("narrator") or "").strip()
        c = cuts.get(int(t.get("turn") or -1))           # CUTAWAY 7ก · told away from the PC: the PC was not there
        if i >= full_from:
            body = f"story(full): {a}"
        else:
            body = (f"story(tail {H.TAIL_CH}/{len(a)}): " if len(a) > H.TAIL_CH else "story: ") + \
                   ("…" if len(a) > H.TAIL_CH else "") + a[-H.TAIL_CH:]
        rows.append(f"[T{t.get('turn')}]" + (f" (cut-away to {save.name(c)} — {save.name('pc')} was not there and does not know it)"
                                              if c else "") + f" player: {p}\n  {body}")
    return "[RECENT]\n" + "\n".join(rows) if rows else ""


def _last_sentence(text: str) -> str:
    parts = [p.strip() for p in re.split(r"(?<=[.!?…。])\s+|\n+", str(text or "")) if p and p.strip()]
    return parts[-1] if parts else str(text or "").strip()


def last_turn_line(tc) -> str:
    """CLARITY5 C5 · where the previous turn actually stopped, and the question still hanging — the Auditor could not
    tell that the player's line this turn was the ANSWER (วัฒน์: *"Audi จำหรือจับไม่ได้ด้วยซ้ำว่าฉันตอบคำถามจากเทิร์นก่อน"*).
    First turn (nothing before it) → nothing. Stateless: reads `tc.history` only, so undo/replay gives the same bytes."""
    h = getattr(tc, "history", None) or []
    if len(h) < 2:
        return ""
    last = h[-1] or {}
    prose = str(last.get("narrator") or "").strip()
    bits = []
    stop = _last_sentence(prose)[:160] if prose else ""
    if stop:
        bits.append("the previous turn stopped at: «" + stop + "»")
    qs = re.findall(r'"[^"\n]{1,140}\?"|«[^»\n]{1,140}\?»', prose)[-2:]
    if qs:
        bits.append("question left open: " + " ".join(q if q.startswith("«") or q.startswith('"') else "«" + q + "»"
                                                       for q in qs))
    end = str(last.get("end") or "").strip()
    if end and last.get("end_wait"):
        bits.append("the plan said the turn would end on: " + end[:120])
    if not bits:
        return ""
    return ("[LAST_TURN] " + " | ".join(bits) + " | the player's line this turn is the answer to it — continue that "
            "scene, do not start a new one.")


# ── PLAYAID R (12-16) · recap block · the Auditor's own recall ask · the machine's counts ───────────────
RECALL_ASK = ("[RECALL_ASK] If this turn needs a detail from earlier turns that the summary does not carry (a promise, "
              "a past event, what someone said or did), reply with ONLY JSON "
              "{\"recall\":[{\"q\":\"<what to look for>\",\"p\":0.0-1.0,\"why\":\"<short>\"}]} (at most 2, highest p "
              "first) instead of a plan — the engine will fetch it and call you again. Do not ask when the scene "
              "does not depend on the past.")


def recap_block(tc, who: str) -> str:
    """PLAYAID R · compact recap of older turns (frozen per 5-turn block) — anchors only; detail comes from recall."""
    try:
        from .. import recap as RC
        return RC.for_prompt(tc.save.db, who)
    except Exception:
        return ""


def marks_brief(tc) -> str:
    """PLAYAID M (12-16) · Auditor, per turn: the special marks of the people here that are not on yet — owner, id
    and the author's own description (a tendency to infer from, never an exact condition). At most 6 · '' when none."""
    try:
        from .. import marks as MK, cond as C
        save = tc.save
        now = int(getattr(tc, "now_min", 0) or 0)
        here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present", None) or [])))
        items = []
        for who in here:
            if who != "pc" and who not in save.actors:
                continue
            for mid, d in MK.eligible_for_ai(save, who, now, int(getattr(tc, "turn", 0) or 0)):
                name = str(d.get("name") or mid).strip()
                frame = " ".join(str(d.get("frame") or "").split()).strip()
                if frame:
                    what = f"{name} — {frame}"
                elif str(d.get("name") or "").strip():
                    what = name
                else:
                    try:
                        what = " ".join(str(C.words(d.get("when") or {}, save)).split())
                    except Exception:
                        what = ""
                if not what:
                    continue
                items.append(f"{who} ({save.name(who)}) «{mid}»: {what[:150]}")
                if len(items) >= 6:
                    break
            if len(items) >= 6:
                break
        if not items:
            return ""
        return ("[MARKS] (ป้ายพิเศษของคนในฉากที่ยังไม่ติด — คำอธิบายแนวโน้ม củaผู้เขียน ไม่ใช่เงื่อนไขเป๊ะ: เมื่อโมเมนต์ในเทิร์นนี้"
                "ไปถึงชัด ๆ ให้ส่ง `mark` label {\"t\":\"mark\",\"who\":\"<id>\",\"id\":\"<mark id>\"} — เฉพาะที่อยู่ในรายการนี้ "
                "สูงสุด 2 อัน · อย่าฝืนให้ติดถ้าฉากไม่ได้ไปถึง) " + " · ".join(items))
    except Exception:
        return ""


def counts_line(tc) -> str:
    """PLAYAID R3 · what has happened so far to the people here — the machine's own tally counts, as facts
    (never a command). Mature layer only; empty when nobody has a count yet."""
    try:
        from .. import intim as IN, tally as TL
        save = tc.save
        if not IN.mature(save):
            return ""
        ids = list(dict.fromkeys(["pc"] + list(getattr(tc, "present", None) or [])
                                 + list(getattr(tc, "present_after", None) or [])))
        bits = []
        for a in ids:
            if a != "pc" and a not in save.actors:
                continue
            try:
                n_sex = int(TL.count(save.db, a, "sex"))
                n_peak = int(TL.count(save.db, a, "sex.peak"))
            except Exception:
                continue
            if n_sex or n_peak:
                bits.append(f"{save.name(a)}: มีเซ็กส์รวม {n_sex} ครั้ง · เสร็จ {n_peak} ครั้ง")
        if not bits:
            return ""
        return "[COUNTS] (ตัวเลขจากเครื่อง — ข้อเท็จจริงว่าที่ผ่านมาเกิดอะไรไปแล้ว ไม่ใช่คำสั่ง) " + " · ".join(bits)
    except Exception:
        return ""


def mess_line(tc) -> str:
    """VOICEPLAY V3 · [MESS] — this scene's finish count, what is still inside, and what is on bodies / clothes / the place,
    as facts (mature layer only; '' when nothing exists). Both models get the same line."""
    try:
        from .. import mess as MESS
        ids = list(dict.fromkeys(["pc"] + list(getattr(tc, "present", None) or [])
                                 + list(getattr(tc, "present_after", None) or [])))
        now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0)
        place = getattr(tc, "here_after", None) or getattr(tc, "here", None)
        return MESS.line(tc.save, ids, now, place)
    except Exception:
        return ""
