"""Cards, places, realm, plot, marks, travel

Moved verbatim out of web/v2/prompt/build.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from .. import persontext as PT
from .. import scene as S
from web.engine._host import BUILD as H

# ── moved code ──
def _live_bits(save, aid: str, view: str, now: int, live_now: int) -> list:
    """COST2 11-13 · the card lines that CHANGE while play goes on (a substance acting · an unlock's own words · a taste
    crossing a band · a death · a name just revealed). They used to ride in layer A: any one of them moving made the whole
    cached prefix after it miss (live `หาทำ (copy)`: A changed on 29% of narrator calls, +7.7k miss tokens each). They are
    the same bytes here — the caller puts them in the per-turn tail instead, where they already miss."""
    out = []
    out += habit_of(save, aid, now)                  # FACEHAB H1 · 'ติดหน้าหลุด: ติดง่าย' (words only)
    out += affinity_of(save, aid, now)               # BADGEFX · a taste for acts (words only — never a number, never forced)
    out += substance_of(save, aid, live_now if live_now is not None else now)   # SUBSTANCE B6 · acting now
    from .. import lifecycle as LC                   # 5F.2 · the dead stay remembered — said plainly on their card
    dd = LC.dead(save.db, aid) if aid != "pc" else None
    if dd:
        out.append(f"เสียชีวิตแล้ว ({dd.get('cause')})")
    if aid != "pc":                                   # UNLK 🟠 · while an unlock is on, the author's words ride on the card
        from .. import unlock as UL
        ul = UL.card_lines(save.db, aid)
        if ul:
            out.append("ตอนนี้: " + " · ".join(ul))
    from .. import reveal as RV                       # 5A.3 · what the PC does not know (yet), and how to call them
    if view == "narrator":
        out += RV.narrator_tags(save, aid)
    elif aid != "pc" and RV.pc_name(save, aid) is None:
        out.append("(PC does not know this name yet — a reveal label when it is told)")
    return out


def live_card_block(save, ids, view: str, now: int, live_now: int) -> str:
    """COST2 · [ACTING NOW] the same people's live card lines, in the per-turn tail (the cached card carries only what
    holds still). Never names the PC's own lines twice — the PC's card is `pc` like any other."""
    rows = []
    for a in dict.fromkeys(ids or []):
        if a not in save.actors and a != "pc":
            continue
        bits = _live_bits(save, a, view, now, live_now)
        if bits:
            rows.append(f"{a}: " + " · ".join(bits))
    return ("[ACTING NOW] (the same people's changing state — a substance · an unlock's words · a revealing name · a "
            "death · a taste that crossed a band; it changes between turns)\n" + "\n".join(rows)) if rows else ""


def card(save, aid: str, view: str = "narrator", now: int = 0, live_now: int = None, live: bool = True) -> str:
    """One person. view "narrator": the visible permanent look in words (5A.2 · plan 7.3) · "auditor": the signature
    only — it plans from the first impression and fills empty slots, it never needs the whole description."""
    from .. import looks as LK
    c = save.actors.get(aid) or {}
    lk = LK.view(save.db, aid)
    sex = {"female": "หญิง", "male": "ชาย"}.get(c.get("sex"), c.get("sex") or "")
    stage = "" if c.get("age") else {"baby": "ทารก", "child": "เด็ก", "teen": "วัยรุ่น", "adult": "ผู้ใหญ่", "elder": "ผู้สูงวัย"}.get(
        c.get("life_stage"), c.get("life_stage") or "")    # no number, a life stage the author wrote
    age_txt = f"{c['age']} ปี" if c.get("age") else (stage or "อายุไม่ระบุ")    # owner 12-20 · no random age: unspecified
    bits = [f"[P:{aid}] {c.get('name') or aid}", " ".join(x for x in (sex, age_txt) if x)]
    if view == "narrator":                           # 10-14 NAME · the full name is for the introduction; prose uses this
        from .. import reveal as RV_
        pn = RV_.prose_name(save, aid)
        if pn != (c.get("name") or aid):
            bits.append(f'ในบทบรรยายเรียก "{pn}" (ชื่อเต็มเฉพาะตอนแนะนำตัวครั้งแรก หรือเมื่อมีคนขานชื่อเต็ม)')
    if c.get("race") and c["race"] != "human":       # K3b · the world's race name (an elf is "เอลฟ์", never its stand-in body)
        from .. import races as RACES
        bits.append("เผ่า " + RACES.name(save.db, c["race"]))
    if c.get("role"):
        bits.append(c["role"])
    if c.get("about"):
        bits.append(c["about"])
    if lk:
        words = (lk.get("signature") or [])[:3] if view == "auditor" else LK.permanent_words(c, lk, now)
        if words:
            bits.append(("look: " if view == "auditor" else "looks: ") + ", ".join(words))
    elif c.get("looks"):
        bits.append("looks: " + H._looks(c["looks"]))
    from .. import speech as SPC                     # 5B · the stable part of how they talk; the per-turn choice rides in C
    spd = SPC.load(save, aid)
    if spd:
        sb = [x for x in (f"ในบทบรรยายเรียก{spd['narr']}" if spd.get("narr") else "", f"ภาษา{spd['register']}" if spd.get("register") else "",
                          spd.get("identity") or "") if x]
        if sb:
            bits.append("speech: " + ", ".join(sb))
    if view == "auditor":                            # VOICEPLAY V5 · one short bit of the voice section (no examples)
        from .. import voicecard as VC_
        vw = VC_.auditor_words(save, aid)
        if vw:
            bits.append(vw)
    perm = permanent(save, aid)
    if perm:
        bits.append("ถาวร: " + perm)
    from ..canon import people as CPP                # FANFIC2 FF3 · the original's powers as of now, a closed list
    cpw = CPP.powers_line(save.db, aid)
    if cpw:
        bits.append(cpw)
    from .. import realfolk as RF                    # REALFOLK 12-30 · met this very turn: nothing drawn is said of them
    rfl = RF.person_line(save.db, aid)
    if rfl:
        bits.append(rfl)
    from .. import persona as PS                     # 5D.1 · who they are — stable (a big event moves it), layer A
    if aid != "pc" and PS.has(save.db, aid):
        from ..bodies import race_of
        pw = normal_face_words(save, aid, PS.load(save.db, aid, race_of(c, save.db)))
        if pw:
            bits.append("นิสัย: " + pw)
    if aid != "pc":                                  # CARDSTANDARD C3 · K10 · what they want, in the author's sentence
        from ..scene import read as _rd
        g = _rd(save.db / "Actors" / aid / "goals.json", {}) or {}
        gw = " · ".join(x for x in (str(g.get("short") or "").strip(), str(g.get("long") or "").strip()) if x)
        if gw:
            bits.append("อยากได้: " + gw)
    if str(c.get("notes") or "").strip():            # CARDSTANDARD C3 · the identity group's free note
        bits.append("บันทึก: " + str(c["notes"]).strip())
    dr = drive_of(save, aid, now)                    # W18 · the author's appetite for them — every scene, not only a hot one
    if dr:
        bits.append(f"{DRIVE_TAG} {dr}")
    nt = drive_of(save, aid, now, key="notes")       # CARDSTANDARD C3 · the intim group's free note, behind the drive's wall
    if nt:
        bits.append("เรื่องเพศ-บันทึก: " + nt)
    bits += appetite_of(save, aid, now)              # PACE · triggers · pace · pent-up (the day's band — the cache holds a day)
    if live:                                         # COST2 · everything that can move between turns rides in the tail
        bits += _live_bits(save, aid, view, now, live_now if live_now is not None else now)
    return " · ".join(b for b in bits if b)


# W18 (10-11) · live: an NPC whose author wrote "high appetite, kept to herself" never showed it — the Narrator got the
# drive only once a scene was already hot (W13), the Auditor got 200 characters in C and no rule to use them. Measured
# on DeepSeek (synthetic save, 4 ordinary turns): kept-to-herself 0/4, openly teasing 0-1/4. The tease comes BEFORE the
# hot scene, so the drive rides on the card (cached, every scene) — the body (form) stays a hot-scene fact.
DRIVE_TAG = "นิสัยทางเพศ:"


def normal_face_words(save, aid: str, p: dict) -> str:
    """CARDSTANDARD C2 (§5 · K3) · the everyday face on the card: its trait words (after a mark/unlock added or took one)
    + the author's own line — never the axis bands ('เปิดตัวต่ำ…' was the numbers in disguise). A person with no words at
    all (an old card with numbers only) keeps the bands, so nobody goes blank."""
    from .. import persona as PS, card as CD
    tr = [p["_known"][t]["th"] for t in p["traits"] if t in p["_known"]] + list(p.get("free") or [])   # MARKCARD 12-07 · + the author's own words
    text = (CD._face_of(CD._file(save.db, aid, "persona.json"), "normal") or {}).get("text") or ""
    out = " — ".join(x for x in ("·".join(tr), text) if x)
    return out or PS.words(p)


FACE_TH = {"close": "กับคนสนิท", "lover": "กับคนรัก", "intimate": "ตอนใกล้ชิด", "pressure": "ตอนถูกกดดัน"}


def _counterpart(save, aid: str, present, now_min: int) -> str:
    """K6 · who `aid` is with right now: the one they are joined with / just acted with (if here), else the PC."""
    from .. import intim as IN, card as CD
    b = IN.body(save.db, aid)
    j = b.get("joined") if isinstance(b.get("joined"), dict) else {}
    for o in (j.get("with"), b.get("last_act_with")):
        if o and o in present and o != aid and CD._intimate_with(save, aid, o, now_min):
            return o
    return "pc"


def face_block(save, ids, now_min: int) -> str:
    """CARDSTANDARD C2 · [FACE] in the per-turn tail (the cached card holds the normal face): who shows a different side
    to whom right now, in the author's words — never a number. The intimate face rides only in a mature campaign."""
    from .. import card as CD, intim as IN
    present = set(ids or [])
    rows = []
    for a in dict.fromkeys(ids or []):
        if a == "pc" or a not in save.actors:
            continue
        to = _counterpart(save, a, present, now_min)
        f = CD.face(save, a, to, now_min)
        if f == "normal" or (f == "intimate" and not IN.mature(save)):
            continue
        w = CD.face_words(save, a, f)
        if w:
            rows.append(f"{a}→{to}: {FACE_TH.get(f, f)} — {w}")
    return ("[FACE] (this side of them shows toward that person right now — play it over the everyday นิสัย on the card)\n"
            + "\n".join(rows)) if rows else ""


def drive_of(save, aid: str, now: int, key: str = "drive") -> str:
    """An NPC's `drive` (intim.json, written by /ใกล้ชิด) — only in a mature campaign, only when both they and the PC are
    adults at `now`. The PC never has one (their tastes are the player's)."""
    if aid == "pc":
        return ""
    from .. import intim as IN                       # CARDSTANDARD C2 · K8: on the card in every campaign (mature off = the
    if aid not in save.actors or not IN.adult(save, aid, now) or not IN.adult(save, "pc", now):   # service layer's level)
        return ""
    return str(IN.body(save.db, aid).get(key) or "").strip()


def appetite_of(save, aid: str, now: int) -> list:
    """PACE (เจ้านาย 10-12) · on the card, mature + both adults (the drive's wall): what sets this body off or kills it
    (the Auditor's `cause` comes from these words), the pace words that are not ปกติ, and the pent-up as behaviour —
    the PC too, their body only. `now` is the day's start on a card, so the band moves at most once a day."""
    from .. import intim as IN
    if (aid != "pc" and aid not in save.actors) or not IN.adult(save, aid, now) or not IN.adult(save, "pc", now):
        return []
    mature = IN.mature(save)                         # CARDSTANDARD C2 · K8: the card's words ride always; the pent-up (a
                                                     # state, not the card) stays mature-only
    b = IN.body(save.db, aid)
    out = []
    tw = IN.trigger_words(b)
    if tw:
        out.append(tw)
    pw = IN.pace_words(b, aid == "pc")
    if pw:
        out.append("จังหวะ: " + pw)
    pe = IN.pent_word(b, now, (save.actors.get(aid) or {}).get("sex")) if mature else ""
    if pe:
        out.append(("ร่างกาย: " if aid == "pc" else "") + pe)
    return out


def habit_of(save, aid: str, now: int) -> list:
    """FACEHAB H1 12-11 · the ahegao habit as one card word ('ติดหน้าหลุด: ติดง่าย' — never a number). NPC only, mature layer and
    adults only (the same gate as affinity_of). Level 0 says nothing. Rides in the live bits (it grows during play)."""
    if aid == "pc":
        return []
    try:
        from .. import intim as IN
        if not IN.mature(save) or aid not in save.actors or not IN.adult(save, aid, now):
            return []
        line = IN.habit_card(IN.body(save.db, aid))
    except Exception:
        return []
    return [line] if line else []


def affinity_of(save, aid: str, now: int) -> list:
    """BADGEFX · the acts this person likes (words only — the card never shows a number) and what a deep taste does to
    the prose: leans toward it, studies it, may look for material where this world has it — never a script, never every
    turn. NPC only: the PC's tastes are the player's."""
    if aid == "pc":
        return []
    try:
        from .. import intim as IN, unlock as UL, effects as E
        if not IN.mature(save) or aid not in save.actors or not IN.adult(save, aid, now):
            return []
        b = IN.body(save.db, aid)
    except Exception:
        return []
    sides = {"give": {}, "get": {}}
    for side, m in (b.get("aff") or {}).items():
        if side in sides and isinstance(m, dict):
            for a, v in m.items():
                sides[side][a] = max(sides[side].get(a, 0), int(v or 0))
    try:                                             # an on badge holds its floor: the card says so too
        for _u, _d, e in UL.active(save.db, aid):
            if e.get("kind") == "like":
                act, lv = str(e.get("act") or ""), E.LIKE_LEVELS.get(str(e.get("level") or ""))
                if act and lv:
                    for s in (("give", "get") if e.get("side") == "both" else (str(e.get("side") or ""),)):
                        if s in sides:
                            sides[s][act] = max(sides[s].get(act, 0), lv)
    except Exception:
        pass
    words = [f"{'ให้' if side == 'give' else 'รับ'} {IN.act_th(a) or a} ({IN.aff_word(v)})"
             for side in ("give", "get") for a, v in sorted(sides[side].items()) if int(v or 0) > 0]
    if not words:
        return []
    top = max((v for m in sides.values() for v in m.values()), default=0)
    line = "ความชอบ: " + " · ".join(words)
    if top >= 40:
        line += " — มุ่งไปทางนั้นเมื่อมีโอกาส"
    if top >= 70:
        line += " · หมกมุ่น: หาโอกาส/ชวนทำเอง · ศึกษาได้ (อ่าน/ดู/ทดลอง—จินตนาการ/ตุ๊ก/ทำเอง แล้วแต่โลกนี้มี) เมื่อฉากเปิดช่อง ไม่ต้องพูดถึงทุกเทิร์น"
    return [line]


def permanent(save, aid: str) -> str:
    """3.8 · what stays on a body (lost parts · scars · build words) — layer A: it changes only when a part
    is lost, a scar forms or the build crosses a band, so the cached prefix survives every other turn."""
    from .. import body as BODY, store
    from ..bodies import rules, _known
    from ..values import band_of
    bits = []
    bd = BODY.load(save.db, aid)
    ps = BODY.parts()
    roots = [p for p in bd["lost"] if not any(a in bd["lost"] for a in BODY.ancestors(p))]
    kind = {w.get("stump_of") or w["part"]: w["type"] for w in bd["wounds"]}
    for p in sorted(roots):
        verb = {"blind": "บอด", "deaf": "หูหนวก", "tooth_loss": "หัก/หลุด"}.get(kind.get(p), "ขาด")
        bits.append(f"{ps.get(p, {}).get('th', p)}{verb}")
    for m in BODY.marks(save.db, aid):
        bits.append(f"{BODY.wound_table()['marks'].get(m['kind'], m['kind'])}ที่{ps.get(m['part'], {}).get('th', m['part'])}")
    st = store.load(save.db, "actor", aid)
    if st:
        view = rules().view(_known(st.get("race")))
        from .. import heft as HF
        for vid in ("life.fat", "life.muscle"):
            if vid in view and st["values"].get(vid) is not None:
                # 10-13 HEFT · the author's build word is the meter's start (+ what the game moved) — 50/50 said nothing
                w = band_of(view[vid], HF.level(save, aid, "build" if vid == "life.fat" else "muscle"))
                if w:
                    bits.append(w)
    return ", ".join(dict.fromkeys(bits))


def world_block(save) -> str:
    """Layer A · the places the PC knows of (6A.5 fog — a save with no fog file knows all), each with where it lies.
    It changes only when the PC hears of a new place, so the cache holds through a scene and across moves."""
    from .. import atlas
    t = save.town or {}
    lines = [f"[WORLD] {t.get('name', '')}: {t.get('about', '')}".strip()] if t.get("name") or t.get("about") else []
    # 8B close (10-09) · what the Wingman's /ภาพรวม and /เศรษฐกิจ set reached no prompt on v2 — the real model priced a
    # room in "อำพัน" in a silver/copper world. Both change only when the author edits them: layer A, cache-safe.
    meta = getattr(save, "meta", None) or {}
    story = [f"{k}: {str(meta.get(k)).strip()}" for k in ("genre", "tone", "era") if str(meta.get(k) or "").strip()]
    if story:
        lines.append("[STORY] " + " · ".join(story))
    from ..canon import source as CSRC               # FANFIC2 FF1 · the work and the point it starts at (oc = "")
    src_ = CSRC.block(save.db, meta)
    if src_:
        lines.append(src_)
    from .. import realfolk as RF                    # REALFOLK 12-30 · who is in office and of note today ("" outside real history)
    rf_ = RF.block(save.db)
    if rf_:
        lines.append(rf_)
    from .. import items as I
    units = sorted([u for u in I.currency(save.db).get("units") or [] if isinstance(u, dict) and u.get("th")],
                   key=lambda u: -int(u.get("v") or 1))
    if units:
        small = units[-1]["th"]
        lines.append("[MONEY] " + " · ".join(u["th"] + (f" (={u['v']} {small})" if int(u.get("v") or 1) > 1 else "")
                                             for u in units) + " — prices and coins in these units only, never another currency")
    from .. import lore as LORE                      # K4 · the world book's core rules: they change only when the author edits
    core_ = LORE.core_block(save.db)                 # the book, so layer A (and its cache) holds
    if core_:
        lines.append(core_)
    try:                                             # SUBSTANCE B2 · what drugs this world has (ids for the item label)
        from .. import subs as SB
        subs_ = sorted(SB.all_(save.db).values(), key=lambda d: str(d.get("name") or d.get("id")))
        if subs_:
            lines.append("[SUBSTANCES] " + " · ".join(
                f"{d['id']}={d.get('name') or d['id']}({d.get('kind') or '?'})" for d in subs_[:12]))
    except Exception:
        pass
    # MAPGEN G5b · a cosmos campaign picks [PLACES] by tier (cosmos/facts.py) so it does not grow with the places made; others: the flat list below
    from ..cosmos import facts as _g5b
    _pl = _g5b.places_line(save)
    if _pl:
        lines.append(_pl)
        return "\n".join(lines)
    ids = atlas.known_places(save)
    cap = int(atlas.table(save.db)["prompt_known_max"])
    lines.append("[PLACES] " + " · ".join(
        f"{pid}={(save.places[pid] or {}).get('name', pid)}" + (f" (in {save.places[pid]['parent']})" if (save.places[pid] or {}).get("parent") else "")
        + (f" (near {','.join(save.places[pid].get('near') or [])})" if save.places[pid].get("near") else "")
        for pid in ids[:cap]) + (f" · …and {len(ids) - cap} more" if len(ids) > cap else ""))
    return "\n".join(lines)


def place_card(save, pid: str, view: str = "auditor") -> str:
    """Layer B · here: the path up the tree · what it is · the area words and owner it inherits LIVE (6A.1) · its state ·
    the ways out the PC knows of (6A.5 — the Narrator writes no door the map does not have)."""
    from .. import atlas
    p = save.places.get(pid) or {}
    bits = [f"[PLACE:{pid}] {p.get('name', pid)}", p.get("about", "")]
    hs = [h for h in p.get("holds") or [] if isinstance(h, dict) and h.get("what") and isinstance(h.get("n"), int) and h["n"] > 0]
    if hs:                                              # MAPFIX C 12-04 · what it holds, the true count (declared ones too)
        bits.append(("ภายในมี: " if view == "narrator" else "holds: ") + " · ".join(f"{h['what']} {h['n']:,}" for h in hs))
    if p.get("unexplored"):
        bits.append("ยังไม่มีใครสำรวจ" if view == "narrator" else "unexplored: what is inside is made when reached")
    if p.get("parent"):
        bits.append(("อยู่ใน: " if view == "narrator" else "in: ") + atlas.path_words(save, p["parent"]))
    area = p.get("area") or (atlas.inherit(save, pid, "area") if atlas.inherit(save, pid, "env").get("outdoor", True) else None)
    if area and area != p.get("about"):                 # the street's words reach a room only when it says so itself
        bits.append(("บรรยากาศย่าน: " if view == "narrator" else "area: ") + area)
    st = atlas.state_of(save, pid)
    if st != "open":
        bits.append({"closed": "ปิดอยู่", "destroyed": "ถูกทำลายแล้ว"}.get(st, st))
    own = atlas.owner_of(save, pid)
    if own:
        from .. import factions as F
        bits.append(("ผู้ครอง: " if view == "narrator" else "held by: ") + F.name_of(save, own))
    tw = town_words(save, pid)                          # 6D.4 · the town as words (never a number) — public places only
    if tw and view == "narrator":
        bits.append("ผู้คนในเมือง: " + tw)
    if p.get("can"):
        bits.append("can: " + ",".join(p["can"]))
    det = {s: save.slot_value(f"place:{pid}", s) for s in S.PLACE_SLOTS}
    det = {k: v for k, v in det.items() if v}
    if det:
        bits.append("details: " + H._looks(det))
    ex = atlas.exits(save, pid, None)
    if ex:
        if view == "narrator":
            bits.append("ทางออกที่รู้จัก (ห้ามแต่งทางอื่น): " + ", ".join(f"{save.place_name(q)} ({atlas.dist_word(m)})" for q, m, _w in ex))
        else:
            bits.append("exits: " + ", ".join(f"{q} {m}m" for q, m, _w in ex))
    if view != "narrator":                              # the truth layer: a way the PC has not found (discover when found
        k = atlas.known(save)                           # or shown) — the Narrator never hears of it
        hid = [(e["to"], e["known_by"]) for e in atlas.edges(save).get(pid) or []
               if e["hidden"] and (k is None or e["rid"] not in k["routes"])]
        if hid:
            bits.append("hidden ways the PC does not know: " + ", ".join(
                f"{q}" + (f" (known by {','.join(kb)})" if kb else "") for q, kb in hid))
    return " · ".join(b for b in bits if b)


def town_words(save, pid) -> str:
    from .. import population as POP, realm as RM
    st = POP.settlement_of(save, pid)
    if not st or not POP._public(save, pid):
        return ""
    return POP.words(save, st, RM.bands(save, "place", st))


def powers_block(tc) -> str:
    from .. import powers as P
    return P.auditor_block(tc.save, tc.present, tc.now_min)


def realm_events_line(save) -> str:
    """Layer A · the world's catalog for the `faction` label (fixed by its presets → cached with the rules)."""
    from .. import realm as RM
    ev = RM.events(save.db)
    if not ev:
        return ""
    return "[REALM EVENTS] " + " · ".join(f"{k}={L.get('label', k)} ({L.get('owner_kind')})" for k, L in sorted(ev.items()))


def realm_block(tc) -> str:
    """6D · the Auditor's realm: the town here (people as a number · its values) · who holds it and their values · the
    factions of the people here · the PC's standing with each · the world · then [LAW] and [CROWD]."""
    from .. import factions as F, realm as RM, population as POP, law as LAW
    save = tc.save
    db = save.db
    facs = F.all_(db)
    lines = []
    bits = []
    town = POP.settlement_of(save, tc.here)
    if town:
        pop = POP.load(db, town)
        w = RM.words(save, "place", town, exact=True)
        bits.append(f"town {town}={save.place_name(town)} ~{POP.total(pop):,} people" + (f" ({w})" if w else ""))
    ruler = LAW.ruler_of(save, tc.here)
    # 6D live e (T10): asked about the guild with nobody of it here, the guard made the port "another realm's" and the
    # rivals "just trade partners" — a faction the player NAMES is shown too, with what it is
    named = [f for f, c in facs.items() if c.get("name") and c["name"] in tc.player_input]
    shown = [f for f in dict.fromkeys([ruler] + [F.of(save, a) for a in tc.present] + named) if f]
    for f in shown:
        c = facs.get(f) or {}
        w = RM.words(save, "faction", f, exact=True)
        rel = f" · toward {ruler}: {F.relation_word(db, f, ruler)}" if ruler and f != ruler else ""
        held = [save.place_name(p) for p in POP.settlements(save) if LAW.ruler_of(save, p) == f]
        bits.append(f"faction {f}={c.get('name', f)} ({c.get('kind', '')})" + (f" — {c['about']}" if c.get("about") else "")
                    + (f" · holds {', '.join(held)}" if held else "") + (f": {w}" if w else "")
                    + f" · the PC's standing: {F.rep_word(db, f)}" + rel)
    w = RM.words(save, "world", "world", exact=True)
    if w:
        bits.append("world: " + w)
    if bits:
        lines.append("[REALM] " + " | ".join(bits))
    if facs:
        lines.append(LAW.auditor_line(save, tc.here, tc.present))
    if tc.crowd:
        lines.append("[CROWD] unnamed people around here (cast one by role \"crowd:<slot>\" — the same slot is the same "
                     "face next time): " + ", ".join(f"{c['slot']}={c['th']}" + (f" ({c['look']})" if c['look'] else "")
                                                   for c in tc.crowd))
    loc = getattr(tc, "locals", None)
    if loc:                                              # LIVINGWORLD W1 · the place's regulars nobody has met (no names: the PC has not met them)
        from .. import shadow as SH_
        parts = []
        for r in loc:
            b = SH_.brief(tc.save, r)
            parts.append(f"{r['sid']}={r['label']} ({b['sex'] or '?'} · {b['band']})")
        lines.append("[LOCALS] regulars of this place nobody has met yet (cast one by role \"crowd:<id>\" — they are the same "
                     "person every visit; only when the scene needs a stranger, never to speak in place of someone present): " + ", ".join(parts))
    return "\n".join(lines)


AHEAD_MAX = 5          # v1 CD_MAX_ROWS: the most a real campaign carried was 5


def _leaves_at(c) -> str:
    return f" · it leaves the people in it at {c['to']}: give the PC's move there when that part happens" if c.get("to") else ""


def due_block(tc) -> str:
    """6B.4 · Auditor, layer C: cards due now (place them — land — or defer within the grace) and what lies ahead on the
    stored cards (the PC may not know some: the truth layer). Processes stay off the prompt — silent by default (6B.3 ②)."""
    from .. import schedule as SCH
    save, now = tc.save, tc.now_min
    sch = getattr(tc, "sched", None) or {}
    force = {c["id"] for c in sch.get("force") or []}
    due = [c for c in sch.get("due") or [] if c["id"] not in force]
    lines = []
    if due:
        lines.append("[DUE] (land it this turn — when + via a way it can really reach the scene — or defer within the grace; "
                     "nobody arrives without a card saying so) " + " · ".join(
                         f"{c['id']}: {c['what']} (grace left {max(0, int(c['due_min']) + int(c.get('grace_min') or 0) - now)} min"
                         + (f" · then: {c['on_due']['text']}" if (c.get('on_due') or {}).get('text') else "") + _leaves_at(c) + ")" for c in due))
    must = [c for c in sch.get("force") or [] if c.get("plot")]
    if must:                                             # PLOTFIX 12-26 · led up to long enough: no more shaking and waiting
        lines.append("[NOW] (the lead-up is over: THIS turn's beats carry the event through to its very end — mid = it happens, end = where "
                     "it leaves everyone — with its appt land label, and a move label for the PC when it leaves them somewhere else; "
                     "no more signs that it is coming) " + " · ".join(
                         f"{c['id']}: {c['what']}" + (f" (then: {c['on_due']['text']})" if (c.get("on_due") or {}).get("text") else "") + _leaves_at(c)
                         for c in must))
    if sch.get("placed"):                                # PLOTFIX 12-26 · the plan said so; only the prose shows whether it did
        lines.append("[ON_PAGE?] (story events an earlier turn's plan placed — read the story in [RECENT] and answer each one: the whole "
                     "event is already written there → appt done; only its lead-up is there → appt land again, and THIS turn's beats "
                     "carry it through to the end; never play again what is already written) " + " · ".join(
                         f"{c['id']}: {c['what']}" + (f" (then: {c['on_due']['text']})" if (c.get("on_due") or {}).get("text") else "") + _leaves_at(c)
                         for c in sch["placed"]))
    if due or must or sch.get("placed"):                 # TRUEHEART 12-27 · live ยานขนส่ง T26: the passes were seized on the page and stayed in the bag
        lines.append("[EVENT_THINGS] An event above that takes a thing in [ITEMS] from someone carries, in the turn it is told, one item "
                     "label per holder (op lose, or give when someone here receives it); one that hands a thing over carries it too.")
    if sch.get("expired"):
        lines.append("[MISSED] " + " · ".join(f"{c['id']}: {c['what']} — its time passed" for c in sch["expired"]))
    ahead = [r for r in SCH.upcoming(save, now, "author") if not r.get("virtual") and not r.get("placed") and r["status"] in ("set", "near")][:AHEAD_MAX]
    if ahead:
        lines.append("[AHEAD] " + " · ".join(f"{r['id']}: {r['what']} — {r['words']}" + ("" if (r.get("knows") or {}).get("pc") else " (PC does not know)")
                                            for r in ahead))
    return "\n".join(lines)


def plot_block(tc) -> str:
    """8E · Auditor, layer C: [PLOT] — the premise and the story beats waiting for a stand-in (never the Narrator)."""
    from .. import plot as PL
    from .. import chronicle as CH                        # CHRONICLE 12-29 · how far the PC's undertakings are
    return "\n".join(x for x in (PL.block(tc.save, tc.now_min), CH.block(tc.save, tc.now_min)) if x)


def watch_block(tc) -> str:
    """UNLK 🟡 · Auditor, layer C: [WATCH] — what an unlock of someone HERE waits for that only a reader can see. Only
    while its owner is in the scene and it has not fired (≤ watch_max lines · cost: UNLK 7.2)."""
    from .. import unlock as UL
    rows = UL.watch(tc.save, ["pc"] + list(tc.present), tc.now_min)
    if not rows:
        return ""
    return ("[WATCH] (the author's — never tell the player) read THIS turn against each line: when the player's line or "
            "your beats make it happen, ev.always MUST carry {\"t\":\"cond\",\"who\":\"<id>\",\"id\":\"<line id>\"}; when it "
            "does not happen, nothing · " + " · ".join(f"{u}#{k} (who={w} {tc.save.name(w)}): {t}" for w, u, k, t in rows))


def moment_line(tc) -> str:
    """UNLK 🟠 · Narrator, C: an unlock fired THIS turn and its author wrote the moment it is felt."""
    ms = getattr(tc, "unlock_moments", None) or []
    return ("[MOMENT] เขียนช่วงนี้ลงในเทิร์นนี้ด้วย (เบาๆ ผ่านการกระทำ/ความคิด ไม่ประกาศ): " + " · ".join(ms)) if ms else ""


def substance_of(save, aid: str, now: int) -> list:
    """SUBSTANCE B6 · what is acting on this body, on the card in words. No minutes here: the card is a CACHED block and
    a countdown would miss the cache every turn — the live minutes live on the sheet/UI. The list changes only when a dose
    starts or ends. `now` is the card's day-start (cache-safe), so the body's own clock is used instead."""
    try:
        from .. import subs as SB
        rows = SB.view(save.db, aid, now if now else None)
    except Exception:
        return []
    if not rows:
        return []
    bits = []
    for r in rows:
        if r.get("withdraw"):
            bits.append(f"{r.get('name')} — ขาดยา ({r.get('sign') or ''})".strip(" ()"))
        else:
            bits.append(f"{r.get('name')}" + (" (เกินขนาด)" if r.get("overdose") else ""))
    return ["ฤทธิ์: " + " · ".join(bits)]


def substance_directive(tc) -> str:
    """SUBSTANCE B3/B6 · Narrator, C: a drug acting on a body THIS turn (the sign only — no numbers). The PC's own words
    and decisions stay the player's; an inhibitor may make the body/talk slip, and the player may resist by typing it."""
    rows = getattr(tc, "substance_lines", None) or []
    if not rows:
        return ""
    bits = []
    for r in rows:
        s = f"{tc.save.name(r['who'])}: {r['name']} — {r.get('sign') or ''}".strip(" —")
        if r.get("overdose"):
            s += " (เกินขนาด — ผลข้างเคียงแรง)"
        bits.append(s)
    line = ("[SUBSTANCE] (a drug is acting on the body now — let its sign colour the body and the voice ONCE, lightly; "
            "never a number, never a name for the drug, never the player's words or choices) " + " · ".join(bits))
    if any(r.get("pc_inhibitor") for r in rows):
        line += (" · the PC's inhibitor: the BODY and the tongue may slip (heat, honesty, a word let out) — the player's "
                 "own line is still theirs alone; if the player resists, the body yields and the effect eases")
    return line


def _marks_here(tc) -> list:
    """MARK · [(who, mid, def, rec, activated)] the special marks on now for people in this turn's scene.
    V1FEEL M1: `activated` is a TRUE first activation — a turn-boundary re-arm (`repeat`) is not news and never carries
    the must-directive."""
    from .. import marks as MK
    here = list(dict.fromkeys(list(getattr(tc, "present", None) or []) + list(getattr(tc, "present_after", None) or []) + ["pc"]))
    fired = {(e["who"], e["id"]) for e in getattr(tc, "mark_events", None) or []
             if e["op"] == "on" and not e.get("repeat")}
    now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0
    out = []
    for a in here:
        for mid, d, rec in MK.on_now(tc.save, a, now):
            if (d.get("last") or "turn") == "turn" and int(rec.get("turn") or -1) != int(getattr(tc, "turn", -2)):
                continue
            out.append((a, mid, d, rec, (a, mid) in fired))
    return out


def mark_line(tc) -> str:
    """MARK M2 · Narrator, C: the special marks on now — the author's words, to be on the page (never named as a mark).
    PLANSHORT P3: `frame` is the rule the prose must hold · `text` is material to draw on, never a passage to copy.
    V1FEEL M1: the long `reference` rides on a TRUE activation only (`ref_once`, default true); the frame is reminded
    every `cadence` turns (default 3, 0 = only on change). `role:"state"` is a standing fact and keeps its short frame."""
    from .. import marks as MK
    rows = _marks_here(tc)
    if not rows:
        return ""
    bits = []
    for a, m, d, rec, activated in rows:
        frame = PT.render(d.get("frame") or "", tc.save.db, a, d.get("toward")).strip()
        last = d.get("last") or "turn"
        role = str(d.get("role") or ("state" if isinstance(last, dict) else ("moment" if last == "turn" else "lens")))
        show_frame = bool(frame) and (activated or role == "state" or bool(rec.get("remind")))
        ref_once = d.get("ref_once", True) is not False
        # a standing state (a timed after-state, role "state") keeps its words every turn; a lens sends the long
        # reference on its true activation only (V1FEEL M1)
        show_ref = activated or role == "state" or (not ref_once and bool(rec.get("remind"))) \
            or (bool(rec.get("remind")) and not frame)       # no frame to carry it → the words are the only lens
        text = PT.render(d.get("text"), tc.save.db, a, d.get("toward")).strip()[:900] if show_ref else ""
        if not show_frame and not text:
            continue
        parts = [f"{tc.save.name(a)} «{d.get('name') or m}»"]
        if show_frame:
            parts.append(f"frame: {frame}")
        if text:
            parts.append(f"reference: {text}")
        bits.append(" — ".join(parts))
    if not bits:
        return ""
    # MARKCARD 12-07 · soft wording: state information, used when the scene reaches it
    return ("[MARK] (the author's special states on NOW — information about each person's current state; use it WHEN THE "
            "SCENE REACHES IT, not every turn, and never over what the player does. The REFERENCE is material from the "
            "turn it came on, never a script: pick your own words, never copy a passage whole, never name the mark or a "
            "number · the player-character: the body only) "
            + " · ".join(bits))


# FB9 F1 · EDGE_DIRECTIVE / HELD_DIRECTIVE / peak_truth / edge_directive are gone: the machine no longer holds or refuses a climax
# before the prose — the Narrator chooses, and sees one [FINISH] line per body instead (finish_block).


MARK_DIRECTIVE = (
    "[MARK — governs THIS turn on a special state]\n"
    "[MARK] reports a special state that came on THIS turn for: {who}. It is the author's, set on purpose for this "
    "person — a fact about who they are right now: when the scene reaches them, let it show as image, sound or behaviour, "
    "never name the mark. Use the reference as material, not as a script: choose your own words, leave out what the "
    "scene did not earn, never override what the player does. If the scene never reaches them, it can wait."
)


def drive_narr(tc) -> str:
    """PLANSHORT P6 · Narrator, C: the open aims of the people HERE and the step each is on — the live problem was a man
    with no way to approach the PC at all unless the player wrote it for him (บ้านเหง่า: the brain's only approach was
    `advance`, gated on a broken restraint). The aim is what he is after, never a line he must say."""
    from .. import goals as GO, shortplan as SP
    save = tc.save
    _now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0
    here = [a for a in dict.fromkeys(list(getattr(tc, "present_after", None) or [])) if a != "pc"]
    rows = []
    for a in here:
        for g, st in GO.current_steps(save, a, _now)[:2]:
            rows.append(f"{save.name(a)}: {GO.goal_words(save, g)} — this step: {GO.step_words(save, g, st)}")
    plan_rows = SP.drive_lines(save, here, _now)          # INTENT 11-14 · the short plan is one aim, not a step
    parts = []
    if rows:
        parts.append("[DRIVE] (aims open NOW — when the player's line does not say what this person does next, they act "
                     "on their own toward it, in their own way and their own pace; never name the aim as a label. The "
                     "player's line decides whether the step still fits.) " + " · ".join(rows))
    if plan_rows:
        parts.append("[PLAN] (the aim each person here is working toward — when the player's line does not say what this "
                     "person does next, they choose their own way toward it, in their own words and pace; when the player's "
                     "own line leads elsewhere, follow the player. The aim is a direction, never a script and never a line "
                     "they must say. Do not end an intimate scene on the aim's account — the bodies' own finish does that.)\n"
                     + "\n".join(plan_rows))
    return "\n\n".join(parts)


def ahead_narr(tc) -> str:
    """6B · Narrator, layer C: what the PC knows lies ahead, in the words a character could say (cdtracker: 'far' has no
    number) — never a card due now (the beats carry that: told twice, a scene is played twice)."""
    from .. import schedule as SCH
    rows = [r for r in SCH.upcoming(tc.save, tc.now_after, "player")
            if r["status"] in ("set", "near") and r.get("kind") != "process" and (r["left_min"] or 0) > 0][:AHEAD_MAX]
    return ("[AHEAD] (เรื่องที่ PC รู้ว่ากำลังจะมา — พูดถึงได้ตามนี้เท่านั้น) " + " · ".join(f"{r['what']} — {r['words']}" for r in rows)) if rows else ""


def _g5b_notes(save) -> str:
    """MAPGEN G5b · the cosmos' label notes ride after the label list (layer A, static per campaign); "" for every other save."""
    from ..cosmos import facts as _g5b
    n = _g5b.label_notes(save)
    return ("\n" + n) if n else ""


def _g5b_facts(save, here: str, view: str) -> str:
    """MAPGEN G5b · layer B: the truth for the Auditor, what the character knows for the Narrator; "" for every other save."""
    from ..cosmos import facts as _g5b
    return _g5b.truth(save, here) if view == "auditor" else _g5b.believed(save, here)


def travel_line(tc) -> str:
    """Layer C · what the clock decides about leaving: ways shut right now, and the far places the PC knows with the
    machine's minutes (the Auditor says `move`; the machine prices the way — never the model)."""
    from .. import atlas
    save = tc.save
    from ..cosmos import facts as _g5b                 # MAPGEN G5b · a cosmos campaign: real ways (jump hops / days / fuel), not "on foot" to another star
    _ct = _g5b.travel_line(tc)
    if _ct is not None:
        return _ct
    shut = [f"{q} ({atlas.refuse_text({'to': save.place_name(q), 'why': w})})" for q, _m, w in atlas.exits(save, tc.here, tc.now_min) if w]
    near = set(save.near(tc.here))
    now_ok = atlas.reach(save, tc.here, t_min=tc.now_min)
    far = sorted(((m, q) for q, m in atlas.reach(save, tc.here, t_min=tc.now_min, gates=False).items()
                  if q not in near and atlas.pc_knows_place(save, q) and m > 2), key=lambda x: (x[0], x[1]))
    new = atlas.unexplored(save, tc.here, tc.now_min)
    if not shut and not far and not new:
        return ""
    cap = int(atlas.table(save.db)["prompt_known_max"]) // 2
    bits = []
    if shut:
        bits.append("shut now: " + " · ".join(shut))
    if far:
        bits.append("beyond next door (on foot): " + " · ".join(f"{q} {atlas.dist_word(m)}" + ("" if q in now_ok else " (shut now)")
                                                                for m, q in far[:cap]))
    if new:                                            # PLOTFIX 12-26 · the author's names stay the author's until they are there
        bits.append("unexplored, next to here (nobody in the scene knows its name or what is in it: they only see that a way leads on; "
                    "when the PC heads that way → move to this id, never back to a known place): "
                    + " · ".join(f"{q} = {save.place_name(q)} {atlas.dist_word(m)}" for q, m in new[:cap]))
    return "[TRAVEL] " + " | ".join(bits)


def locked_details(save, ids) -> str:
    """Fills locked for these people (authored looks are already on their card in A)."""
    f = save.fills()
    out = []
    for aid in ids:
        got = {k.split(".", 1)[1]: v.get("v") for k, v in f.items() if k.split(".", 1)[0] == aid}
        if got:
            out.append(f"{save.name(aid)}: {H._looks(got)}")
    return ("[DETAILS] " + " · ".join(out)) if out else ""
