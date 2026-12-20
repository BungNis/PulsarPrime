"""v2 2.6 · the three layers, for the Auditor and the Narrator.

    A  core · rule/label list · world · cards     — changes only when the author edits or a new person
                                                     first enters (appended, never inserted: a new order
                                                     = full price, pulsarprime_canon_order_cost)
    B  place · details · recall (append-only)      — changes when the scene changes
       history (the live window, appended at the end)
    C  time · plan · state as words · forbid · player line   — every turn
No nonce, wall-clock time or random value may reach A or B (phase 0 rule ⑤): tests build the prompt
twice from one state and compare A+B byte for byte.
"""
import hashlib
import json
import re
from pathlib import Path

from ..beat import registry as REG
from .. import scene as S
from .. import persontext as PT
from ..scene import read
from .. import tiers as TI
from .. import cutaway as CUT
from .. import peakcatch as PEAKCATCH                  # PEAKCATCH 12-07

PROMPTS = Path(__file__).resolve().parents[3] / "Prompts" / "v2"
DAYPART_TH = (("กลางดึก", 0), ("ใกล้รุ่ง", 240), ("เช้า", 360), ("สาย", 540), ("เที่ยง", 690),
              ("บ่าย", 780), ("เย็น", 1020), ("ค่ำ", 1140), ("ดึก", 1320))
TAIL_CH = 700
# Whose body words a model hears. NPCs are walked by the calculator, but nothing feeds them yet — no
# meals, no sleep, no routine (that is phase 5) — so after a time skip every NPC read "asleep, dehydrated,
# starving" while standing in the scene (first real run, T20). Words that contradict the scene are worse
# than none: until an NPC's needs have a feeder, only the PC's are said.
BODY_SHOWN = ("pc",)             # STATEALL 12-03: the status lines name everyone in the scene (shown_ids) — kept for turn.py FORCED


def shown_ids(tc, after=False) -> list:
    """STATEALL · whose body the status line may name: the PC + everyone present (STATUSCORE §4 · NARALEAD: both cores)."""
    return ["pc"] + [a for a in (tc.present_after if after else tc.present) if a != "pc"]


def core(kind: str) -> str:
    return (PROMPTS / kind / "core.txt").read_text(encoding="utf-8").strip()


_LAYER_CACHE = {}


def layer(name: str) -> str:
    return (PROMPTS / "Narrator" / f"{name}.txt").read_text(encoding="utf-8").strip()


def sound_spelling() -> str:
    """HISTSOUND 12-21 · the long spelling guide, read once; sent only on turns whose budget offers a sound (sound_directive)."""
    if "sound_spelling" not in _LAYER_CACHE:
        _LAYER_CACHE["sound_spelling"] = layer("sound_spelling")
    return _LAYER_CACHE["sound_spelling"]


def inner_voice_on(save) -> bool:
    """W12 · the author's box "ความคิดในใจ" (Meta.inner_voice) — on or off with the mature layer either way (เจ้านาย 10-10)."""
    return (save.meta or {}).get("inner_voice") is True


def narrator_core(save) -> str:
    """W12 (10-10) · v1's three narration layers, brought into v2 (the v2 Narrator read core.txt alone and lost them):
    sound.txt (v1 Core/62_sound — every campaign) · voice.txt (v1 Mature/48_voice — mature only) · inner_voice.txt
    (v1 Mature/49_inner_voice — the author's box). All static text in the first system message, so the prompt cache
    keeps them: the prefix changes only on the day a switch is flipped."""
    from .. import intim as IN
    parts = [core("Narrator"), layer("craft"), layer("sound")]      # V1IN A3 · v1's HOW rules (craft.NOTES.md: lifted · cut)
    if IN.mature(save):
        parts.append(layer("voice"))
        parts.append(layer("mature"))                  # W22 · v1 Mature/00_mature + 46 [PEAK] + 47 NPC body, static (cached)
    else:                                              # CARDSTANDARD C2 · K8 — the card's intimate side still rides; written at
        parts.append(layer("service"))                 # fan-service level (adults only · cut away before explicit)
    if inner_voice_on(save):
        parts.append(layer("inner_voice"))
    return "\n".join(parts)


def daypart(minute_of_day: int) -> str:
    word = DAYPART_TH[0][0]
    for w, m in DAYPART_TH:
        if minute_of_day >= m:
            word = w
    return word


def time_line(t_min: int) -> str:
    day, m = divmod(int(t_min), 1440)
    return f"วันที่ {day + 1} ของเรื่อง · {m // 60:02d}:{m % 60:02d} ({daypart(m)})"


# ── cards ───────────────────────────────────────────────────────────────────────────────────────
def _looks(d: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in (d or {}).items() if v)


def short(save, aid: str, real: bool = False) -> str:
    """5.10 · a background extra in a few words: the role (the alias first — what a stranger is called by), and the
    real name only for the Auditor."""
    c = save.actors.get(aid) or {}
    role = c.get("alias") or c.get("role") or ""
    return (f"{c.get('name') or aid}({role})" if role else (c.get("name") or aid)) if real else (role or "ผู้คน")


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
        bits.append("looks: " + _looks(c["looks"]))
    from .. import speech as SPC                     # 5B · the stable part of how they talk; the per-turn choice rides in C
    spd = SPC.load(save, aid)
    if spd:
        sb = [x for x in (f"ในบทบรรยายเรียก{spd['narr']}" if spd.get("narr") else "", f"ภาษา{spd['register']}" if spd.get("register") else "",
                          spd.get("identity") or "") if x]
        if sb:
            bits.append("speech: " + ", ".join(sb))
    perm = permanent(save, aid)
    if perm:
        bits.append("ถาวร: " + perm)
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
        bits.append("details: " + _looks(det))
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
                     "person every visit): " + ", ".join(parts))
    return "\n".join(lines)


AHEAD_MAX = 5          # v1 CD_MAX_ROWS: the most a real campaign carried was 5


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
                         + (f" · then: {c['on_due']['text']}" if (c.get('on_due') or {}).get('text') else "") + ")" for c in due))
    if sch.get("expired"):
        lines.append("[MISSED] " + " · ".join(f"{c['id']}: {c['what']} — its time passed" for c in sch["expired"]))
    ahead = [r for r in SCH.upcoming(save, now, "author") if not r.get("virtual") and r["status"] in ("set", "near")][:AHEAD_MAX]
    if ahead:
        lines.append("[AHEAD] " + " · ".join(f"{r['id']}: {r['what']} — {r['words']}" + ("" if (r.get("knows") or {}).get("pc") else " (PC does not know)")
                                            for r in ahead))
    return "\n".join(lines)


def plot_block(tc) -> str:
    """8E · Auditor, layer C: [PLOT] — the premise and the story beats waiting for a stand-in (never the Narrator)."""
    from .. import plot as PL
    return PL.block(tc.save, tc.now_min)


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
    if not shut and not far:
        return ""
    cap = int(atlas.table(save.db)["prompt_known_max"]) // 2
    bits = []
    if shut:
        bits.append("shut now: " + " · ".join(shut))
    if far:
        bits.append("beyond next door (on foot): " + " · ".join(f"{q} {atlas.dist_word(m)}" + ("" if q in now_ok else " (shut now)")
                                                                for m, q in far[:cap]))
    return "[TRAVEL] " + " | ".join(bits)


def locked_details(save, ids) -> str:
    """Fills locked for these people (authored looks are already on their card in A)."""
    f = save.fills()
    out = []
    for aid in ids:
        got = {k.split(".", 1)[1]: v.get("v") for k, v in f.items() if k.split(".", 1)[0] == aid}
        if got:
            out.append(f"{save.name(aid)}: {_looks(got)}")
    return ("[DETAILS] " + " · ".join(out)) if out else ""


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
            body = (f"story(tail {TAIL_CH}/{len(a)}): " if len(a) > TAIL_CH else "story: ") + \
                   ("…" if len(a) > TAIL_CH else "") + a[-TAIL_CH:]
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


# ── Auditor ─────────────────────────────────────────────────────────────────────────────────────
def auditor_messages(tc) -> tuple:
    save = tc.save
    # 5A.1 · the cached layer carries the PC + MAIN people only (v1 sent every card, no ceiling — the cost grew with
    # the cast); anyone else rides in B while they are here or next door.
    # 5.10 · next door: only main/support get a card (an extra next door is a name in [ELIGIBLE]) · an extra HERE is one
    # short line in [EXTRAS HERE] — either way the cast can still name them
    tr = TI.tiers(save)
    cards, extras = TI.crowd(save, list(tc.present))
    ros = TI.roster(save, here_ids=cards + [a for a in tc.eligible if tr.get(a) != "extra"])
    from .. import emo as EMO, rel as REL
    from .. import intim as IN
    relev = " · ".join(f"{e['id']}={e['th']}" for e in REL.table()["events"]
                       if not e.get("machine") and (IN.mature(save) or not e.get("mature")))
    day0 = (tc.now_min // 1440) * 1440               # W18 · the drive on a card asks adult() — a day, so the cache holds
    A = "\n".join(x for x in [core("Auditor").replace("{LABELS}", REG.prompt_section(REG.for_campaign(save), mature=IN.mature(save)) + _g5b_notes(save))
                   .replace("{EMO}", "|".join(EMO.ids())).replace("{RELEV}", relev),
                   hearts_line(save),                                                                       # GROW B
                   (PROMPTS / "Auditor" / "appetite.txt").read_text(encoding="utf-8").strip() if IN.mature(save) else "",  # W18
                   world_block(save),
                   realm_events_line(save),
                   "[PEOPLE]\n" + "\n".join(card(save, a, "auditor", day0, tc.now_after, live=False) for a in ["pc"] + ros["A"]),
                   "[SECRETS]\n" + ("\n".join(f"- {s['id']}: {s['about']} (known by {','.join(s.get('known_by') or [])})"
                                                for s in save.secrets) or "-"),
                   recap_block(tc, "auditor"),                   # PLAYAID R · frozen recap (changes once per 5 turns)
                   spine_of(tc, "auditor")[0]] if x)            # V1IN A5 · last in A: its bytes move once a chapter
    # The recent-history tail changes EVERY turn, so it rides in C: measured on the first A/B runs, with it
    # in B the Auditor's A+B prefix never repeated once in 29 turns — B has to be what changes per SCENE.
    # phase 4 4.10 · things + skills ride at the END of B: they change when a thing moves, so only the tail of the
    # per-scene prefix is lost then, never the place card before it.
    # COST 11-11 · recall is chosen fresh EVERY turn (6 snippets); inside B it made A+B repeat 7/107 turns
    # (v2_blocks prefix_hash), so the whole scene prefix after it missed on every call. It rides at the end of C now.
    here_cards = ("[PEOPLE HERE]\n" + "\n".join(card(save, a, "auditor", day0, tc.now_after, live=False) for a in ros["B"])) if ros["B"] else ""
    if extras:
        here_cards += ("\n" if here_cards else "") + "[EXTRAS HERE] " + ", ".join(f"{a}={short(save, a, real=True)}" for a in extras)
    B = "\n".join(x for x in (place_card(save, tc.here), _g5b_facts(save, tc.here, "auditor"), here_cards, getattr(tc, "build_text", ""),  # V1IN A2
                              items_block(tc), skills_block(tc),
                              rel_block(save, tc.present, tc.now_min, "auditor")) if x)
    opens = []
    for owner in [f"place:{tc.here}", "pc"] + cards:   # 5.10 · not next door, not the background: a fill is for the prose
        sl = save.open_slots(owner)
        if sl:
            opens.append(f"{owner}: {','.join(sl)}")
    told = getattr(tc, "told", None) or tc.words      # STATEALL · out of band only · nobody = no line (ปกติ = เงียบ)
    status = [f"{save.name(a)}: {', '.join(w for _l, w in told.get(a, []))}" for a in shown_ids(tc) if told.get(a)]
    C = "\n".join(x for x in [
        spine_of(tc, "auditor")[1],
        history_tail(tc.history, tc.auditor_hist_n, save, full_n=2)
        + ("\n" + last_turn_line(tc) if last_turn_line(tc) else ""),      # CLARITY5 C5 · what this turn answers
        f"[NOW] {time_line(tc.now_min)}" + climate_bit(save, tc.here, tc.now_min)
        + (f" · the player's time skip already moved the clock {tc.skip_min} min" if tc.skip_min else ""),
        f"[HERE] {tc.here}={save.place_name(tc.here)} (where the GAME has the PC — pc_at says where the story has them)",
        "[PRESENT] " + (", ".join(f"{a}={save.name(a)}" for a in tc.present) or "nobody but the PC"),
        live_card_block(save, ["pc"] + ros["A"] + ros["B"], "auditor", day0, tc.now_after),   # COST2 · the tail
        face_block(save, list(tc.present), tc.now_min),   # CARDSTANDARD C2 · the face toward whom they are with
        cut_auditor(tc),                               # CUTAWAY CV4 · the camera is with someone else
        "[ELIGIBLE] " + (", ".join(eligible_line(tc, a) for a in tc.eligible) or "-"),
        away_line(tc),                                 # 10-20 AWAY · out on an errand: when they can be back
        solo_line(tc),                                 # PEEK · their own hand going in another room: not an entrant
        "[ELSEWHERE] " + (", ".join(f"{a}@{save.where(a)}" for a in save.npcs() if a not in tc.present and a not in tc.eligible
                                    and tr.get(a) in TI.table(save.db)["elsewhere_tiers"]) or "-"),
        travel_line(tc),
        realm_block(tc),
        powers_block(tc),
        due_block(tc),
        plot_block(tc),
        "[OPEN] " + (" · ".join(opens) or "-"),
        "" if away(tc) or not status else "[STATE] " + " · ".join(status),
        mood_line(save, tc.present, tc.now_min, ids=True),
        mind_block(tc),
        knows_block(tc),
        offered_line(tc),                              # LIVINGWORLD W3 · the news the Narrator could use last turn (for `tell`)
        intimacy_block(tc),
        talk_now(tc),                                  # NARRDETAIL · an intimate turn still has talk in it
        positions_block(tc),                           # POSES · only in an intimate stretch
        names_block(tc),
        body_block(tc, scene_ids(tc, tc.present), truth=True, now=tc.now_min),
        dress_block(tc, scene_ids(tc, tc.present), "auditor"),
        ASLEEP_AUDITOR.replace("{pc}", save.name("pc")) if getattr(tc, "asleep_turn", False) else "",   # SNEAK SN5
        CARRY_AUDITOR.replace("{pc}", save.name("pc")) if getattr(tc, "carry_on", False) else "",       # SNEAKOUT SO4
        SKIP_ORDER_AUDITOR if getattr(tc, "skip_order", False) else "",                                 # 12-11 BARESKIP
        weak_legs_line(tc),                                                                                # FACEHAB H4 12-12
        pose_block(tc, scene_ids(tc, tc.present)),
        missing_line(tc),                              # LEWD L4 · the PC's things taken for real
        ("[EVENTS] " + " · ".join(event_line(tc, e) for e in tc.events)) if tc.events else "",
        ("[FORCED] (facts the turn must not lose: " + " · ".join(t for _k, t, _w in tc.forced) + ")") if tc.forced else "",
        _force_line(tc),                               # PCFORCE P1 · "" unless the campaign's mode is on
        force_safe_block(tc),                          # PCFORCE P3 · the safe word used this turn
        f"[DEPTH] {tc.risk}" + (f" ({', '.join(tc.risk_why)})" if tc.risk_why else ""),
        "[CHECK] cast = only people in PRESENT, people you bring in with enter (ELIGIBLE only), or people at the "
        "place a move label takes the PC to. A beat that takes anyone somewhere else needs its move/exit label. "
        # COSTCUT P2 · the three repairs that fire most (measured 11-19: intimate 72%, dress 22%, need/away the rest
        # of the last 100) said here, on the FIRST pass — the same sentences the retry would send, 300 characters
        # against a whole second planner call.
        # 12-12 FACEHAB · tightened to stay under 500 characters (costcut_repair C2b) — same four checks, fewer words
        "Before you answer, check the labels that carry most repairs: "
        "① intimate — any intimate act the beats show (a reaching touch, undressing for it, a kiss going further) "
        "needs its sex label in ev, or it did not happen. "
        "② dress — clothes off, open or changed need a dress label; skin needed → open what is in the way first. "
        "③ present/away — who leaves needs exit; who acts here is in PRESENT or enters by label. "
        # 12-11 BARESKIP2 · a line that moves time on in words the table could not read got no label 9/10 (live, /dev/shm)
        "④ time — the player moves time past the scene (waits, works all day, \"later\") → time label.",
        last_end_line(tc),
        said_block(tc),
        last_slip_line(tc, "auditor"),
        stall_line(tc),                                # V1FEEL A1 · the scene is standing still — turn it or close it
        idle_line(tc),                                 # BODYCHANNELS 11-13 · a body with an open channel is named
        closing_line(tc),                              # V1FEEL A2 · a run that is closing / just closed — no new act
        watch_block(tc),                               # UNLK · next to the player's line: read THIS turn against it
        time_read_line(tc),                            # TSKIP T6 · only when the table read nothing and the line hints at time
        skip_split_line(tc),                           # FB8 P1 · who went their own way during the skip (stay = bring back)
        dress_left_line(tc),                           # FB8 P4 · clothes left off long after the act ended — the Auditor decides
        arousal_read_line(tc),                         # GAZE G1 · mature + another adult here
        counts_line(tc),                               # PLAYAID R3 · what has already happened (machine tally facts)
        tc.recall_text,                                # COST 11-11 · per-turn, so it must not split the cached scene prefix
        marks_brief(tc),                               # PLAYAID M · the author's off marks here, as descriptions to infer from
        TIME_ESTIMATE_AUDITOR if getattr(tc, "time_est", None) else "",   # PLAYAID T · estimate the unmeasured skip
        RECALL_ASK if not getattr(tc, "recall_asked", False) else "",   # PLAYAID R · the AI may ask for past detail
        player_line(tc),
    ] if x)
    msgs = [{"role": "system", "content": A}, {"role": "system", "content": B}, {"role": "user", "content": C}]
    return msgs, {"A": len(A), "B": len(B), "C": len(C)}


# W14 (10-10) · live: a willing lover at the top of the ladder kissed and asked to stay the night — the plan sent her to
# work ("ต้องไปแผงก่อน มีงานค้าง") because her routine was [decided]; the next two turns the PC reached for empty air.
# A schedule is what someone does when nothing else is going on; a willing partner in the PC's arms is something going on.
CLOSE_WORDS = ("กอด", "จูบ", "โอบ", "หอม", "ลูบ", "ซบ", "ถอด", "เตียง", "ร่วมรัก", "นอนด้วย", "ค้างคืน", "อยู่ด้วยกัน",
               "มีอะไรกัน", "kiss", "hug", "caress", "bed", "make love", "stay the night")
FAMILY_LABELS = ("ครอบครัว",)
WILLING_CELLS = ("hi", "lo"), ("hi", "mid")              # เต็มใจ · เอนเข้าหา — never a costly or blocking cell


def close_moment(tc, a) -> str:
    """The cell's word when the PC's line THIS turn reaches for a close moment with `a` (named, or the only other person
    here) and `a` is plainly willing toward the PC — else "". Consent comes from the tables, never from the line."""
    from .. import intim as IN
    low = str(getattr(tc, "player_input", "") or "").lower()
    save = tc.save
    # UNLK2 10-20 · the last turn was already an intimate one with them (cutaway.set_scene): the scene goes on even when
    # THIS line has no close word ("เร็วอีก") — K5 (POSES 10-19): the plan sent ลิซ to the market mid-scene, 1 in 4
    from .. import cutaway as CUT
    sc = CUT.scene(save.db)
    going = bool(sc.get("intimate")) and a in (sc.get("with") or []) and save.where(a) == save.here()
    if not going:
        if not any(w in low for w in CLOSE_WORDS):
            return ""
        others = [x for x in (getattr(tc, "present", None) or []) if x != "pc"]
        card = save.actors.get(a) or {}
        names = [n for n in (save.name(a), card.get("alias"), card.get("name")) if n]
        if not (any(str(n).lower() in low for n in names) or others == [a]):
            return ""
    if not (IN.adult(save, a, tc.now_min) and IN.adult(save, "pc", tc.now_min)):
        return ""
    rel = read(Path(save.db) / "Actors" / a / "rel" / "pc.json", {}) or {}
    if str(rel.get("label") or "") in FAMILY_LABELS:      # family never gets this — the schedule stands as it was
        return ""
    cells = IN.table()["consent"]["cells"]
    word = IN.compliance(save.db, a, "pc", tc.now_min // 1440)
    return word if word in {cells[r][c] for r, c in WILLING_CELLS} else ""


def said_block(tc) -> str:
    """10-13 SAID · ข: what the people here already said, and the วรรค the prose keeps rewriting — the planner's own
    memory of it (T16-T19: เรนะ's two lines planned four turns running, beats copied from the last prose)."""
    said = getattr(tc, "said_recent", None) or {}
    worn = getattr(tc, "worn_auditor", None) or []
    rows = [f"{tc.save.name(a)}: " + " · ".join(f'"{x}"' for x in lines[-6:]) for a, lines in said.items() if a in tc.present]
    if not rows and not worn:
        return ""
    out = []
    if rows:
        out.append("[SAID] (already spoken in the last turns — spent) " + " || ".join(rows) + ". A line here is never "
                   "planned again, not even reworded by a word: a person moves on — something NEW to say (a demand, a "
                   "confession, a question that changes things, an answer to what just happened), or silence the body "
                   "carries. emo moves when the scene moves.")
    if worn:
        out.append("[WORN] the prose already wrote these วรรค: " + " · ".join(f"«{w}»" for w in worn) + ". beats never "
                   "copy them — write what CHANGED this turn.")
    return "\n".join(out)


def rewrite_messages(msgs: list, hits: dict) -> list:
    """10-13 SAID · ค: the narrator's messages once more, with what its draft copied named — the same beats and facts.
    POSES 10-19 · or a position named in the prose (hits.names) — the same turn, the arrangement described instead."""
    got = [f'"{q}"' for q in hits.get("quotes") or []] + [f"«{w}»" for w in (hits.get("waks") or [])[:10]]
    if hits.get("names") and not got:
        note = ("\n\n[REWRITE — your draft named a position]\nThese names came out in the prose: "
                + " · ".join(f"«{w}»" for w in hits["names"]) + ". Write the turn again: the same beats and facts, but the "
                "narration DESCRIBES how the bodies are arranged (where knees, hands, hips, weight and faces are) and never "
                "names the position, in any language.")
        out = [dict(m) for m in msgs]
        i = max(i for i, m in enumerate(out) if m.get("role") == "user")
        out[i]["content"] = str(out[i].get("content") or "") + note
        return out
    note = ("\n\n[REWRITE — your draft of THIS turn copied the last turns]\nThese came out again: " + " · ".join(got) +
            ". Write the turn again: the same beats and the same facts, but none of these. A line already spoken is not "
            "spoken again — say something new with the same intent, or let the body answer instead. A picture already "
            "drawn is not drawn again — show only what changed.")
    out = [dict(m) for m in msgs]
    i = max(i for i, m in enumerate(out) if m.get("role") == "user")
    out[i]["content"] = str(out[i].get("content") or "") + note
    return out


def last_end_line(tc) -> str:
    """W16 · last turn ended on someone asking the PC / waiting for the PC — say it where the plan is decided, so this
    turn ends on something that moved instead (a rule alone lost: 8 of 12 ends were a question or a wait)."""
    e = getattr(tc, "last_end_wait", "") or ""
    if not e:
        return ""
    return ("[LAST_END] last turn already ended on someone asking the PC or waiting on the PC's answer (\"" + e[:140] + "\"). "
            "Do NOT end this turn that way again: end on something that MOVED — a person here getting on with their own "
            "business, a piece of news, someone arriving or leaving, a change in the place — something the player can "
            "react to without being asked. Whoever was waiting does the next thing THEY would do (their card, their [MIND] "
            "pick, their goal) instead of waiting again — only someone whose card says they hold back or defer may stay "
            "still. The PC still does only what the player typed.")


def first_visit_line(tc) -> str:
    """V1IN A3 · v1 [14]: a place gets its fuller establishing picture the first time the PC is there — the machine knows
    (the map's fog: 'been'), the Narrator does not."""
    if not getattr(tc, "first_visit", False):
        return ""
    return f"[FIRST_VISIT] ครั้งแรกที่{tc.save.name('pc')}มาถึง{tc.save.place_name(tc.here_after)} — วาดภาพสถานที่ให้เต็มจากการ์ดสถานที่ (ผัง แสง เสียง กลิ่น ผู้คน)"


def last_slip_line(tc, who: str) -> str:
    """V1IN B1 · v1's PRIOR_ERROR, measured by machine at ⑥: last turn closed on a picture it already used, or named
    someone / somewhere not in the scene. One line in C, to both callers; nothing went wrong = no line."""
    s = getattr(tc, "last_slip", None) or {}
    if not s:
        return ""
    save = tc.save
    people = [save.name(a) for a in s.get("absent_person") or [] if a in save.actors]
    places = [save.place_name(p) for p in s.get("other_place") or [] if p in save.places]
    close = str(s.get("close_repeat") or "")
    refused = s.get("refused") or []

    if who == "auditor":
        ref = [f"the PC's move to {r.get('to')} was REFUSED by the way ({r.get('why')}"
               + (f"; it opens at {int(r['opens']) // 60:02d}:{int(r['opens']) % 60:02d}" if r.get("opens") is not None else "")
               + f") — the PC is still at {save.place_name(tc.here)}. Until the way is open, beats never take the PC there; "
               "to go once it opens, use a move label (the machine checks it again)" for r in refused]
        bits = ref + ([f"closed on a picture already used to close a recent turn (\"{close}\") — plan this turn's end on a NEW "
                 "image or event"] if close else []) \
            + ([f"named people not in the scene ({', '.join(people)})"] if people else []) \
            + ([f"named places that were not here ({', '.join(places)})"] if places else [])
        return ("[LAST_SLIP] last turn — " + " · ".join(bits)) if bits else ""
    bits = ([f"ปิดด้วยภาพที่เคยใช้ปิดมาแล้ว \"{close}\" — ห้ามปิดด้วยภาพนี้หรือภาพคล้ายกันอีก"] if close else []) \
        + ([f"เอ่ยชื่อ {', '.join(people)} ซึ่งไม่ได้อยู่ในฉาก — พูดถึงได้ แต่ห้ามให้มาพูด/ทำอะไรในฉาก"] if people else []) \
        + ([f"เอ่ยถึง {', '.join(places)} ซึ่งไม่ใช่ที่นี่ — ห้ามบรรยายเหมือนอยู่ที่นั่น"] if places else [])
    return ("[LAST_SLIP] เทิร์นก่อน" + " · ".join(bits)) if bits else ""     # a refused move alone → no Narrator line


def away_line(tc) -> str:
    from .. import away as AW
    save = tc.save
    return AW.line(save, tc.now_min, [a for a in save.npcs() if a not in (tc.present or []) and save.where(a) != tc.here])


def solo_line(tc) -> str:
    """PEEK · someone at their own hand in another room — the planner must not walk them in.

    The only solo line the cores got was the suffix on an AWAY row (`away.line`), so a hand going on in their own room
    with no errand was invisible to both (live หาทำ (copy) T153: kuroe's solo rolled at 2160, the plan `enter kuroe at
    end` was accepted and moved him to the hall, and the Narrator — told nothing — wrote him calm in the study for
    three turns while the status still said กำลังช่วยตัวเอง). Names who, where, and how long is left; the enter guard in
    beat/types/enter.py is the machine half of the same fix."""
    from .. import away as AW, intim as IN
    save, rows = tc.save, []
    for a in save.npcs():
        if a in (tc.present or []) or save.where(a) == tc.here or AW.until(save.db, a, tc.now_min):
            continue                                       # present / here: this line is about people elsewhere
        if not IN.solo_on(save.db, a, tc.now_min):         # one file read per person; the tick only for the few at it
            continue
        sv = IN.solo_view(save.db, a, tc.now_min)
        if not sv:
            continue
        left = "เพิ่งไปถึง เริ่มเทิร์นหน้า" if sv.get("armed") else f"ใกล้เสร็จ {IN.cl_band(sv['cl']) or 'ยังไกล'} · อีก ~{sv['left']} นาที"
        rows.append(f"{a}={save.name(a)} @{save.where(a)} — กำลังช่วยตัวเอง ({left})")
    return ("[SOLO] " + " · ".join(rows) + " — อยู่คนละที่กับฉาก: ห้ามให้เดินเข้ามา (enter), ห้ามมีบทพูดหรือการกระทำในฉากนี้; "
            "PC ไปหาเองได้ (เครื่องจะบอกการเห็น/เสียงแว่วเอง)") if rows else ""


def mind_block(tc) -> str:
    """5D.4 · what each person here would do on their own this turn — the machine's menu, in the Beat Plan call (no
    extra call). Decided: the one pick (the Auditor plays it). Close / high stakes / a life event: the top options with
    their share of the best score, and the Auditor picks. A pick that goes somewhere is an exit the engine adds."""
    save, rows, same = tc.save, [], {}
    for a, d in (getattr(tc, "minds", None) or {}).items():
        if not d.get("options"):
            continue
        top = d["options"][0]["score"]

        def ow(o):
            go = o.get("go")
            th = o["why"] if o.get("src") == "intent" else o["th"]       # STABLE 2 · "ตั้งใจไว้: …" (what they said)
            return f"{o['key']}={th}" + (f"@{go}" if go else "")
        held = close_moment(tc, a)
        o0 = next((x for x in d["options"] if x["key"] == d.get("pick")), None)
        if o0 and o0.get("force"):                       # 10-20 AWAY · arousal past 90: no [can wait], no AI pick
            rows.append(f"{a}: {ow(o0)} [forced] — their arousal is past 90 and nothing here can end it: THIS turn they make a "
                        "short excuse and leave (echo the pick; the engine adds the exit — never keep them in the scene)")
            continue
        if d["mode"] in ("machine", "held") and not d.get("life") and not held:
            o = next(x for x in d["options"] if x["key"] == d["pick"])
            same.setdefault(f"{ow(o)} [decided]", []).append(a)   # 5.10 · a lunchtime crowd eating: one row, not nine
            continue
        if d["mode"] in ("machine", "held") and held:
            o = next(x for x in d["options"] if x["key"] == d["pick"])
            row = (f"{a}: {ow(o)} [can wait] — the PC is reaching for a close moment with them THIS turn and they are "
                   f"{held} toward the PC: staying in it is their natural pick (\"other\", say why in do); they leave only "
                   f"if the scene itself gives them a reason")
        elif d["mode"] in ("machine", "held"):
            o = next(x for x in d["options"] if x["key"] == d["pick"])
            row = f"{a}: {ow(o)} [decided]"
        else:
            row = f"{a}: choose " + " | ".join(f"{ow(o)} {float(o['score'] / top):.2f}" for o in d["options"]) + f" ({d['reason']})"
            if d["reason"] == "intent pc_engaged":           # STABLE 2 · they said they would go and do it
                row += (f" — they SAID they would {d['options'][0]['why']}; the PC is engaging them now: they go and do it unless "
                        "THIS player line gives them a real reason to stay (then echo \"other\" and set next {\"act\":\"stay\"})")
            elif "pc_engaged" in d["reason"].split():        # W17 · the routine waits while the PC turns to them
                row += f" — the PC is engaging them now: their {d['options'][0]['act']} can wait unless the scene gives it a reason"
        if d.get("life"):
            ev, who = (d["life"].split(":", 1) + [""])[:2]
            row += f" · life: {ev} ({who}) — they may set a goal label"
        rows.append(row)
    rows = [f"{','.join(ids)}: {txt}" for txt, ids in same.items()] + rows
    from .. import restraint as RS                       # RESTRAIN · a break of self-control: they make the move
    for a, d in (getattr(tc, "minds", None) or {}).items():
        adv = next((o for o in d.get("options") or [] if o.get("act") == "advance" and o.get("restrain")), None)
        if adv and adv["key"] in (d.get("pick"), d["options"][0]["key"]):
            rows.append(RS.mind_line(save, a, adv["restrain"], led=bool(adv.get("yield_lead"))))
    from .. import shortplan as SP                       # PLANSHORT P7 · their own short plan, the step it is on
    _now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0
    # PLANPACE 11-10 · at ③ `present_after` is still empty (it is set in ④): the union is what is here NOW, so the
    # [SHORTPLAN] line actually reaches the Auditor (before this the plan only ever moved on the machine's own tick).
    _here = list(dict.fromkeys(list(getattr(tc, "present", None) or []) + list(getattr(tc, "present_after", None) or [])))
    sp = SP.aud_lines(save, _here, _now)
    tail = ("\n[PLAN] (the aim this person is working toward — the HOW of this turn is YOURS: choose the move, the words "
            "and the pace from the scene. The aim is a direction, never a script; if the player's line names an act or "
            "directs their body, the PLAYER leads: play theirs, label theirs, and report it in lead{act,who} — the engine "
            "adapts the aim. Label the act the prose actually shows, by its own name (oral is oral, not touch) — the aim's "
            "finish is read from your labels. The player's DIALOGUE in quotes never stops the aim; only a hard halt — an "
            "explicit narrated stop, a leaving, or the NPC's own body stopping in the prose — ends it. Never name the aim "
            "as a label) "
            + " · ".join(sp)) if sp else ""
    body = ("[MIND] (what each person here would do on their own — the engine's menu; echo it as cast.pick, and play it unless "
            "THIS player line changes things: then pick \"other\" and say why in do)\n" + "\n".join(rows)) if rows else ""
    return (body + tail).strip()


def talk_now(tc) -> str:
    """NARRDETAIL · the Auditor, at the point of decision: an intimate scene is where the plan went silent (the replay
    T65-T68 held one `say` a turn, then none). A core rule loses to the turn's own stack, so this is sent only on a turn
    whose bodies are already warm."""
    from .. import intim as IN
    save = getattr(tc, "save", None)
    if save is None or not IN.mature(save):
        return ""
    people = ["pc"] + [a for a in (getattr(tc, "present", None) or []) if a in save.actors]
    warm = False
    for a in people:
        try:
            if int(IN.tick(IN.body(save.db, a), tc.now_min).get("ar") or 0) >= 55:   # the engine's own 'warm'
                warm = True
                break
        except Exception:
            continue
    if not warm:
        return ""
    if _closing_rows(tc):                                # V1FEEL A2 · the aftercare turn is a turn: it gets a line
        return ("[TALK_NOW] This scene is CLOSING / has just closed — the aftercare line IS the change. Give the people "
                "here ONE real line each for what just happened (a word, a breath, a question, a refusal, a name), not "
                "the same-act silence; the body still shows, but the talk carries this turn.")
    return ("[TALK_NOW] This scene is intimate — talk here is not conversation and there is no quota. "
            "Leave `say` EMPTY on a turn that only continues what is already happening: the same act, more of it, "
            "faster or deeper, is not a change. Give a line ONLY where the scene TURNS this turn — a different act, "
            "a garment off, a threshold crossed, a body at its peak, a refusal or change of mind, someone entering "
            "or leaving, or the player speaking to someone (then that person answers). Never add a line that only "
            "restates what the bodies are already doing.")


def _idle_people(tc):
    """The idle candidates, cached for this prompt build (stall_line and idle_line ask the same question)."""
    if not hasattr(tc, "_idle_cache"):
        from .. import intim as IN
        if getattr(tc, "asleep_turn", False):            # SNEAK · a sleeping PC is never pushed into a joining act
            tc._idle_cache = []
            return tc._idle_cache
        from .. import shortplan as SP
        if SP.stop_words(getattr(tc, "player_input", "")):   # a clear stop from the player is never overridden
            tc._idle_cache = []
            return tc._idle_cache
        try:
            tc._idle_cache = IN.idle_people(tc.save, list(getattr(tc, "present", None) or []),
                                            getattr(tc, "stall_each", None), getattr(tc, "restrain", None),
                                            int(getattr(tc, "turn", 0) or 0),
                                            int(getattr(tc, "now_min", 0) or 0) // 1440)
        except Exception:
            tc._idle_cache = []
    return tc._idle_cache


def idle_line(tc) -> str:
    """BODYCHANNELS 11-13 (Q10 C · Q11 A · Q12 A · Q13) · after a body has repeated one act class `idle_n` turns while
    an open channel exists toward the PC, name the person and the open channels. An option, not an order: the words
    that would be forced (consent, restraint, asleep, a new partner) are filtered before it is written."""
    from .. import intim as IN
    people = _idle_people(tc)
    if not people:
        return ""
    th = IN.channel_table()["th"]
    rows, examples = [], []
    for p in people[:2]:
        free = "/".join(th.get(c, c) for c in p["free"] if c in ("mouth", "hands", "genitals", "anus"))
        pcf = "/".join(th.get(c, c) for c in p["pc_free"] if c in ("mouth", "hands", "genitals", "anus", "chest"))
        rows.append(f"{p['id']} ว่าง: {free} · ของ pc ที่ว่าง: {pcf}")
        if "genitals" in p["can"] and "mouth" in p["pc_free"]:
            examples.append(f"oral who=pc with={p['id']} (ปากของ pc ว่าง)")
        if "genitals" in p["can"] and "genitals" in p["pc_free"]:
            examples.append(f"sex who={p['id']} with=pc")
        if "mouth" in p["can"] and ("chest" in p["pc_free"] or "mouth" in p["pc_free"]):
            examples.append(f"breast who={p['id']} with=pc")
        if "hands" in p["can"] and "genitals" in p["pc_free"]:
            examples.append(f"hand who={p['id']} with=pc")
    return ("[IDLE — governs THIS turn on who joins] " + " || ".join(rows)
            + (" · ส่งได้ เช่น " + " · ".join(dict.fromkeys(examples)) if examples else "")
            + ". This person has stood in the same act class while an open channel exists: THIS TURN he TAKES one — the "
              "scene is already running (no new partner, never a scene start) and the body in his arms outranks [MIND]'s "
              "sleep/routine. A low-tier act repeated while an open channel exists is not a change. The PC's own action "
              "stays the player's.")


def stall_line(tc) -> str:
    """V1FEEL A1 · the Auditor, at the point of decision. A carry-on turn after a turn that changed nothing is a scene
    standing still; `channels.close_n` of them and the act itself must wind down. BODYCHANNELS 11-13: if a person is
    idle and an open channel exists, that channel is the change to take BEFORE closing (Q11 A)."""
    n = int(getattr(tc, "stall_n", 0) or 0)
    if not getattr(tc, "stalled", False):
        return ""
    if getattr(tc, "force_close", False):
        return ("[STALLED — signal on the scene's change: CLOSING] The scene has stood still " + str(n) + " turns. If the "
                "player's line does not change it, begin the close-out: if the bodies are still joined they come apart; then "
                "aftercare — a held breath, a hand, a word, water, clothes, sleep — and the turn ends the act. Otherwise no "
                "new penetration, no new thrust, no replay.")
    if n >= 3 and _idle_people(tc):
        return ("[STALLED — signal on the scene's change] The scene has stood still " + str(n) + " turn(s): the same act, "
                "the same arrangement, nothing moved — and [IDLE] names a body with an open channel. If the player's line "
                "does not change it, the change this turn is that channel: a different act or arrangement for the idle "
                "person (an open mouth, hands, a free part), or begin the close-out — stay in this scene, never jump to "
                "another place, time or scene. Do not repeat the same continuation.")
    return ("[STALLED — signal on the scene's change] The scene has stood still " + str(n) + " turn(s): the same act, the "
            "same arrangement, nothing moved. If the player's line does not change it, let the next moment move by ONE "
            "natural small step from where it is — a different touch or arrangement the characters choose, a garment off, "
            "a real line spoken, a body reaching its limit — STAY in this scene, the same place and people; never jump to "
            "another place, time or scene. Do not repeat the same continuation.")


def climax_sound_line(tc) -> str:
    """VOICEFIX · the male release has ONE primary sound (เจ้านาย: "ตั้งให้เสียง พรวด เป็นเสียงหลักของเสียงหลั่งของชาย").
    A per-turn must so the page cannot skip it (วัฒน์ T50: he finished, the line was there, the prose had no *พรวด*)."""
    save = getattr(tc, "save", None)
    ne = getattr(tc, "now_ev", None) or {}
    if not save or not ne:
        return ""
    rows = [save.name(a) for a, s in ne.items()
            if isinstance(s, dict) and s.get("peak") and ((save.actors.get(a) or {}).get("sex") == "male")]
    if not rows:
        return ""
    return ("[CLIMAX_SOUND — governs THIS turn on the male release] " + ", ".join(rows) + ": the release sound is *พรวด* — a "
            "fact/offer; if the prose writes the release, use it in *asterisks* inside the sentence of the climax (a "
            "second pulse may be *พรวด ๆ*).")


def condom_narr(tc) -> str:
    """VOICEFIX · the body state's condom while the scene is intimate (วัฒน์: the AI put one on at T36 in prose, the
    engine never recorded it, and the next turns forgot it). CONDOMSTATE 11-13: it is NOT injected forever — outside an
    intimate scene the sweep treats it as taken off; a spent condom taken off this turn is shown as the change it is.
    FB9 F1 (Q2): every turn of an intimate scene with a male present says plainly `ถุงยาง: <name> ใส่อยู่ / ไม่ได้ใส่` — prompt
    only, never on screen."""
    from .. import intim as IN, depth as DP, cutaway as CUT
    save = getattr(tc, "save", None)
    if not save:
        return ""
    here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present_after", None) or [])))
    now = int(getattr(tc, "now_after", 0) or 0)
    fresh = any(int(((IN.body(save.db, a) or {}).get("condom") or {}).get("at") or -1) == now for a in here)
    intimate = bool(getattr(tc, "intim_out", None)) or bool(CUT.scene(save.db).get("intimate")) or fresh \
        or any((((IN.body(save.db, a) or {}).get("joined") or {}).get("with")) for a in here)
    rows, lines = [], []
    cw = IN.table()["finish"]["condom"]
    for a in here:
        c = DP.condom_view(save, a, intimate)
        state = "used" if c.get("used") else ("broke" if c.get("broken") else ("on" if c.get("on") else ""))
        if intimate and (save.actors.get(a) or {}).get("sex") == "male" and IN.adult(save, a, now):
            lines.append(cw["on" if state in ("on", "used") else "off"].replace("{who}", save.name(a)))
        if not state:
            continue
        if state == "broke":
            rows.append(f"{save.name(a)}: the condom BROKE — nothing was caught; what was inside went inside")
        else:
            rows.append(f"{save.name(a)}: ใส่ถุงยางอยู่ ({'ใช้แล้ว' if state == 'used' else 'ยังไม่เสร็จ'}) — "
                        "น้ำถูกเก็บในถุง ไม่เข้าในตัว; ถุงยังอยู่ตอนเสร็จ")
    # CONDOMSTATE Q2 · the spent condom was taken off under this turn's penetration — show the change, not a silent reuse
    for who in dict.fromkeys(o.get("condom_off") for o in (getattr(tc, "intim_out", None) or [])
                             if isinstance(o, dict) and o.get("condom_off")):
        rows.append(f"{save.name(who)}: ถอดถุงที่ใช้แล้วออก/เปลี่ยนใหม่ก่อนสอด — เขียนการถอดหรือการเปลี่ยนถุงให้เห็นในเทิร์นนี้")
    if not rows and not lines:
        return ""
    head = "[CONDOM] " + " · ".join(lines)
    if not rows:
        return head
    return (head + (" " if lines else "") + "(fact — the body's own state; the prose must honour it: " + " || ".join(rows) + ". ") + \
        "A condom on does not change the shape of what is inside her, but the load is caught — never write it inside, " \
        "and never forget to show the condom on the climax turn. A broken one caught nothing.)"


def change_narr(tc) -> str:
    """V1FEEL B3 · the Narrator: the change comes first on the page, and the last turn's image is spent."""
    if not getattr(tc, "stalled", False):
        return ""
    if getattr(tc, "force_close", False):
        return ("[CHANGE — governs THIS turn on the scene's change: CLOSING] This scene is ending. Show the bodies coming apart (if they are still joined), then "
                "ONE concrete aftercare beat — a hand, a breath, a word, water, cloth, sleep. No new thrust, and never "
                "re-render the last turn's image.")
    return ("[CHANGE — governs THIS turn on the scene's change] This scene has stood still a turn or more: let the next "
            "moment move by ONE small natural step from where it is — a different gesture or arrangement the characters "
            "choose, a garment off, a real line spoken, a body reaching its limit — STAY in this place with these people; "
            "do not jump to another place, time or scene. If nothing moves, end the turn on the smallest thing that stopped. "
            "Never re-render the last turn's image.")


def _closing_rows(tc):
    """INTENT 11-14 · the plan no longer has a scripted close-out: a finished aim is closed by `tick` (and the next aim
    opens in the same turn), so neither axis ever reads a [CLOSING] line on the plan's account. The stall rule keeps its
    own [CHANGE … CLOSING] line in `change_narr`."""
    return []


def closing_line(tc) -> str:
    """V1FEEL A2 · the Auditor: a run that is closing (or just closed) does not plan a new act. Probe T2–T6: the
    withdraw played, then the very next beat re-joined them and the scene restarted."""
    rows = _closing_rows(tc)
    if not rows:
        return ""
    closing = [n for _a, n, ph in rows if ph == "closing"]
    closed = [n for _a, n, ph in rows if ph == "closed"]
    bits = []
    if closing:
        bits.append(", ".join(closing) + ": this run is CLOSING — the step is withdraw/aftercare unless the player's own "
                              "line asks for a new act; otherwise no new act, no new penetration, no re-joining, and the "
                              "turn stops on aftercare.")
    if closed:
        bits.append(", ".join(closed) + ": the run has CLOSED — do not start or re-join an act unless the player's own "
                              "line asks for one; the next thing is a real change (a word, clothes, moving, sleep, "
                              "leaving) and the world moves on.")
    return "[CLOSING — governs THIS turn on the end of an act] " + " · ".join(bits)


def closing_narr(tc) -> str:
    """V1FEEL A2 · the Narrator: the same fact at the page."""
    rows = _closing_rows(tc)
    if not rows:
        return ""
    closing = [n for _a, n, ph in rows if ph == "closing"]
    closed = [n for _a, n, ph in rows if ph == "closed"]
    bits = []
    if closing:
        bits.append(", ".join(closing) + ": the act is ENDING — show the withdrawal or the aftercare unless the player's "
                              "own line asks for a new act; otherwise no new thrust, no re-joining. The one who is done "
                              "may say so, but leave the PC's own next move to the player and end on a beat they can answer")
    if closed:
        bits.append(", ".join(closed) + ": the act is OVER — do not restart or re-join it unless the player's own line "
                              "asks; show what comes after (a word, cloth, moving, sleep). The PC's own next move is the "
                              "player's to write, never yours")
    return "[CLOSING — governs THIS turn on the end of an act] " + " · ".join(bits)


def eligible_line(tc, a) -> str:
    """APPROACH 11-13 · the person next door with the pull they carry: `yuji=ยูจิ@kuro_house (อยากได้ 61 · ใกล้หลุด)`.
    The Auditor is the only axis that sees this — the want itself never reaches the Narrator; `save.name` is the same
    name the line already printed, so the mask/shortening of the prompt still applies downstream."""
    from .. import want as W, restraint as RS, intim as IN
    save = tc.save
    base = f"{a}={save.name(a)}@{save.where(a)}"
    if not IN.mature(save):
        return base
    bits = []
    try:
        from .. import shortplan as SP
        sc = int(W.score(save, a, "pc", tc.now_min))
        if sc >= int(SP.WANT_PURSUE):
            bits.append(f"อยากได้ {sc}")
    except Exception:
        pass
    try:
        rs = RS.state_of(save, a, tc.now_min) or {}
        if rs.get("st") == "break" and rs.get("to") == "pc":
            bits.append("ใกล้หลุด")
    except Exception:
        pass
    return base + (f" ({' · '.join(bits)})" if bits else "")


def in_building_narr(tc) -> str:
    """APPROACH 11-13 · who shares this building but stands in another room — the Narrator may write a footstep, a
    door, a voice from the next room; it never moves them into the scene by itself (that is a label). Facts only, no
    want: the desire stays on the Auditor's axis."""
    from .. import shortplan as SP
    save = tc.save
    here = getattr(tc, "here_after", None) or getattr(tc, "here", None)
    if not here:
        return ""
    out = []
    seen = set(getattr(tc, "present_after", None) or [])
    for a in save.npcs():
        if a in seen or not save.where(a):
            continue
        try:
            if SP.same_dwelling(save, save.where(a), here):
                out.append(f"{save.name(a)}@{save.place_name(save.where(a))}")
        except Exception:
            continue
    return ("[IN THIS BUILDING] " + ", ".join(out) + " — in this building, another room: they may be heard or felt "
            "through the house, but they do not walk into this scene unless a label brings them (enter/move).") if out else ""


def intimacy_block(tc) -> str:
    """5F.1 · the Auditor (mature campaigns): each person here toward the PC (and toward each other on a ladder) — the
    rung, the consent cell, desire and the meter as words, past-it or not, and the axes. The machine says what CAN
    happen; the Auditor chooses what does, inside it."""
    from .. import intim as IN, rel as REL, restraint as RS, depth as DP, cutaway as CUT
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_min):
        return ""
    day = tc.now_min // 1440
    st = IN.table()["stages"]["th"]
    rows = []
    pcb = IN.tick(IN.body(save.db, "pc"), tc.now_min)
    # PCPEAK2 (11-14 · เจ้านาย: 'ระบบเสร็จของผู้เล่น … ต้องการมันกลับมา') · the PC's near-finish is shown to the Auditor
    # only on the warning turn (cl at max − 1 = 99), so it can write the body barely holding; never at 80 or below.
    pc_bits = [f"มิเตอร์ {IN.band(pcb['ar']) or 'สงบ'}"]
    if int(pcb.get("cl") or 0) >= int(IN.ctable()["max"]) - 1:
        pc_bits.append(f"ใกล้เสร็จ {IN.cl_band(int(pcb['cl']))} (ขอบ — เทิร์นนี้ยังไม่เสร็จ)")
    if IN.in_refractory(pcb, tc.now_min, IN.refractory_len(save.actors.get("pc"), True, IN.body(save.db, "pc"))):
        pc_bits.append("เพิ่งถึงจุดสุดยอด (ยังไม่ถึงอีกได้)")
    elif IN.chain_live(pcb, tc.now_min):
        pc_bits.append(chain_note(pcb))
    rows.append("pc: " + " · ".join(pc_bits))
    for a in tc.present:
        if a not in save.actors or not IN.adult(save, a, tc.now_min):    # a minor is never on this list
            continue
        b = IN.tick(IN.body(save.db, a), tc.now_min)
        p = IN.pair(save.db, a, "pc")
        bits = [f"→pc ขั้น {st[int(p['stage'])]}", f"ยินยอม: {IN.compliance(save.db, a, 'pc', day)}",
                f"ปรารถนา {int(p['desire'])}", f"มิเตอร์ {IN.band(b['ar']) or 'สงบ'}", f"ยอมรับการแบ่งปัน: {IN.sharing_word(save, a)}"]
        if b.get("cl"):
            bits.append(f"ใกล้เสร็จ {IN.cl_band(b['cl'])}")          # CLIMAX · the body's own nearness (the machine's call)
        if IN.sex_worker(save, a):
            bits.append("โสเภณี (จ่ายเงินด้วยป้าย trade = ไม่ต้องไต่บันได)")
        if IN.in_refractory(b, tc.now_min, IN.refractory_len(save.actors.get(a), False, IN.body(save.db, a))):
            bits.append("เพิ่งถึง")
        elif IN.chain_live(b, tc.now_min):
            bits.append(chain_note(b))
        ax = IN.axes_words(save.db, a, "pc")
        if ax:
            bits.append(ax)
        preg = IN.pregnancy(save.db, a)
        if preg:
            bits.append(f"ตั้งครรภ์ {(tc.now_min - int(preg['at'])) // 1440} วัน")
        rs = (getattr(tc, "restrain", None) or {}).get(a)
        bits += RS.auditor_bits(save, a, rs)                 # RESTRAIN · how well they hold back, toward whom, their style
        rows.append(f"{a}: " + " · ".join(bits))
    # NPCPAIR 11-13 (Q1–Q2) · two people here toward EACH OTHER — a pair with a live signal only (desire either way · a
    # break aimed at them · an act still running), at most 3 pairs, both directions in one line (consent is directional:
    # the label's `with` is whose consent it is). The engine already accepts such a label (sex.py needs only two adults
    # here); before this the Auditor only ever saw each person → pc, so two NPCs had no data to act on.
    from .. import shortplan as SP
    adults = [a for a in tc.present if a != "pc" and a in save.actors and IN.adult(save, a, tc.now_min)]
    cand = []
    for i, a in enumerate(adults):
        for b in adults[i + 1:]:
            pa, pb = IN.pair(save.db, a, b), IN.pair(save.db, b, a)
            da, db_ = int(pa.get("desire") or 0), int(pb.get("desire") or 0)
            ra = (getattr(tc, "restrain", None) or {}).get(a) or {}
            rb = (getattr(tc, "restrain", None) or {}).get(b) or {}
            try:
                acting = SP.scene_live(save, a, b, tc.now_min) or SP.scene_live(save, b, a, tc.now_min)
            except Exception:
                acting = False
            trying = ra.get("to") == b or rb.get("to") == a
            if da or db_ or trying or acting:
                cand.append((da + db_ + (60 if acting else 0) + (20 if trying else 0), a, b))
    cand.sort(key=lambda x: -x[0])
    for _n, a, b in cand[:3]:
        pa, pb = IN.pair(save.db, a, b), IN.pair(save.db, b, a)
        rows.append(f"{a}↔{b} (ระหว่างกัน · not the PC): {a}→{b} ขั้น {st[int(pa['stage'])]} · "
                    f"{b} ยอมรับ{a}: {IN.compliance(save.db, b, a, day)} · ปรารถนา {int(pa['desire'])} · "
                    f"{b}→{a} ขั้น {st[int(pb['stage'])]} · {a} ยอมรับ{b}: {IN.compliance(save.db, a, b, day)} · "
                    f"ปรารถนา {int(pb['desire'])}")
    if any((getattr(tc, "restrain", None) or {}).values()):
        rows.append("ยับยั้ง: ยั้งได้ = keep it inside · สั่นคลอน = let it show (a long look, coming close, a double meaning, a light "
                    "touch — they do not start) · หลุด = they make the move · someone deliberately seducing a person: send arouse "
                    "(or the sex label) with cause seduced and by = the seducer, its level as strong as it was")
    # CONDOMSTATE 11-13 (Q4) · the Auditor plans penetration, so it must see the condom the body really wears.
    _here = [a for a in tc.present if a in save.actors]
    _intimate_prev = bool(CUT.scene(save.db).get("intimate")) \
        or any((IN.body(save.db, a).get("joined") or {}).get("with") for a in ["pc"] + _here)
    _cond = []
    for a in ["pc"] + _here:
        if (save.actors.get(a) or {}).get("sex") != "male":
            continue
        cv = DP.condom_view(save, a, _intimate_prev)
        stt = "used" if cv.get("used") else ("broke" if cv.get("broken") else ("on" if cv.get("on") else ""))
        if not stt:
            continue
        _cond.append(f"{a}: " + ("ถุงใช้แล้ว — ต้องถอด/เปลี่ยนก่อนสอดครั้งถัดไป" if stt == "used"
                                 else "ถุงแตกแล้ว" if stt == "broke" else "ใส่ถุงอยู่"))
    if _cond:
        rows.append("ถุง: " + " · ".join(_cond))
    ch = channels_line(tc)                               # BODYCHANNELS 11-13 · what is in use / open (Q5 A: one line)
    return ("[INTIMACY] (mature layer · the stage climbs one step with the desire for it — an act above it still happens and "
            "is labelled as it happened · 'ไม่ยอม'/'ขัดขืน' = never willing)\n" + "\n".join(rows)
            + (("\n" + ch) if ch else ""))


def channels_line(tc) -> str:
    """BODYCHANNELS 11-13 · one honest line at the plan point: each adult's open channels and the key parts already in
    use, with who holds them. Built from the previous turn's engine-accepted labels + the live `joined` record, never
    from the prose. A stale record is silence, not a guess (Q14). Shows free parts + occupied genitals/mouth/anus only
    (Q15 A) — hands/chest busy are not worth the tokens unless they are the whole story."""
    from .. import intim as IN
    save = tc.save
    if not IN.mature(save) or away(tc):
        return ""
    ids = ["pc"] + [a for a in tc.present if a in save.actors and IN.adult(save, a, tc.now_min)]
    th = IN.channel_table()["th"]
    turn = int(getattr(tc, "turn", 0) or 0)
    rows, known = [], 0
    for a in ids[:5]:
        st = IN.channel_state(save, a, turn)
        if not st:
            continue
        known += 1
        bits = [f"{th.get(c, c)}ว่าง" for c in st["free"]]
        for c in ("genitals", "mouth", "anus"):
            if c not in st["busy"]:
                continue
            if c in (st.get("got") or {}):
                bits.append(f"{th.get(c, c)}ถูกใช้โดย {st['got'][c]}")
            elif c in (st.get("used") or set()):
                bits.append(f"{th.get(c, c)}กำลังใช้งาน")
            else:                                        # joined · direction not trusted (side finding)
                bits.append(f"{th.get(c, c)}ถูกใช้อยู่")
        rows.append(f"{a}: " + (" · ".join(bits) if bits else "ไม่มีช่องว่าง"))
    if known < 2:
        return ""
    return ("ตอนนี้: " + " · ".join(rows) +
            " (ช่องว่าง = ใช้ได้ถ้าอีกฝ่ายยอม · ไม่ใช่คำสั่งให้ทุกคนเข้าฉาก)")


def positions_block(tc) -> str:
    """POSES (10-19) · the Auditor, in an intimate stretch only (a pose held from last turn · the player named one · an adult
    here at stage เลยเถิด or past toward the PC): what is held, what the player locked, each NPC's favourites/refusals, the
    poses open to each pair (ids by category — the label's `pose`), and the supports this room has (the label's `on`)."""
    from .. import intim as IN, poses as PO
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_min) or away(tc):   # CUTAWAY · built around the PC: not off-page
        return ""
    adults = [a for a in tc.present if a in save.actors and IN.adult(save, a, tc.now_min)]
    if not adults:
        return ""
    pk = getattr(tc, "pose_pick", None) or {}
    held, rows = [], []
    for a in ["pc"] + adults:
        st = PO.state(save.db, a)
        now = st["now"]
        last = (st["seen"].get(now.get("pose")) or {}).get("last_turn") if now.get("pose") else None
        if last is not None and int(tc.turn) - int(last) <= 1 and (now.get("with") in adults + ["pc"]) and a < str(now.get("with")):
            held.append(f"{a}+{now['with']} = {now['pose']} (since T{now.get('since_turn')})")
    hot = held or pk.get("pose") or any(int(IN.pair(save.db, a, "pc").get("stage") or 0) >= 3 for a in adults)
    if not hot:
        return ""
    if held:
        rows.append("held: " + " · ".join(held))
    # BODYCHANNELS 11-13 (Q6 A) · the 3-4 person arrangement: which roles the labels filled, which are empty.
    grp = {}
    for a in ["pc"] + adults:
        now = PO.state(save.db, a)["now"]
        pid = now.get("group")
        if not pid or int(tc.turn) - int(now.get("group_since_turn") or 0) > 1:
            continue
        g = grp.setdefault(pid, {"filled": set(), "missing": set()})
        if now.get("group_role"):
            g["filled"].add(now["group_role"])
        g["missing"] |= set(now.get("group_missing") or [])
    if grp:
        rows.append("group: " + " · ".join(
            f"{pid} roles {','.join(sorted(v['filled'])) or '-'} filled"
            + (f" · {','.join(sorted(v['missing']))} empty (no label does that role — fill it or do not write it)"
               if v["missing"] else "")
            for pid, v in grp.items()))
    if pk.get("pose") or pk.get("mods") or pk.get("at") or pk.get("described"):
        bits = []
        if pk.get("pose"):
            bits.append(f"pose={pk['pose']} LOCKED (the player named it — send exactly this on the PC's label)")
        if pk.get("mods"):
            bits.append("mods=" + ",".join(pk["mods"]))
        if pk.get("at"):
            bits.append(f"at={pk['at']}")
        if pk.get("described"):                           # 10-19 เจ้านาย: the closest pose, else the player's own
            bits.append("the player DESCRIBED the arrangement in their own words — on the PC's label send the CLOSEST pose "
                        "id below with pose_by=player (LOCKED like a named one); if no pose below is close, send no pose and "
                        "pose_free = the player's arrangement in a few English words — the prose follows the player exactly")
        rows.append("player: " + " · ".join(bits))
    for a in adults:
        pf = PO.prefs(save.db, a)
        bits = []
        if pf.get("fav"):
            bits.append("fav " + " ".join(sorted(pf["fav"])))
        if pf.get("never"):
            bits.append("never " + " ".join(sorted(pf["never"])) + " (put in one = not willing: consent pressed/forced/resisted)")
        if bits:
            rows.append(f"{a}: " + " · ".join(bits))
    memo, people = {}, 1 + len(adults)
    pairs = [("pc", a) for a in adults] + [(a, b) for i, a in enumerate(adults) for b in adults[i + 1:]]
    for a, b in pairs[:4]:
        ids = PO.allowed(save, a, b, people=2, memo=memo)
        by = {}
        for k in ids:
            by.setdefault(PO.spec(k, save.db).get("cat"), []).append(k)
        rows.append(f"{a}+{b}: " + " | ".join(f"{c}: {' '.join(v)}" for c, v in by.items()))
    if people >= 3:
        sx = "".join({"male": "M", "female": "F"}.get((save.actors.get(a) or {}).get("sex"), "") for a in ["pc"] + adults)
        g = [k for k in PO.allowed(save, "pc", adults[0], people=people, memo=memo, sexes=sx) if PO.spec(k, save.db).get("cat") == "group"]
        if g:
            rows.append(f"group ({people} here, max {PO.table()['group_max']} in it — every role the id names must be filled "
                        "by a label this turn; only people beyond the pose's capacity watch/wait · when 3-4 are in it, put the "
                        "group id as `pose` on EACH pair's label): " + " ".join(g))
    rp = PO.room_props(save, tc.here)
    if rp:
        rows.append("supports here: " + " · ".join(f"{k}" for k in list(rp)[:14]))
    return ("[POSITIONS] (POSES · a sex label's `pose` = one of these ids; `on` = a support here or any thing named in the "
            "scene; `mods`/`at` see the sex label) " + " || ".join(rows))


def position_narr(tc) -> str:
    """POSES · the Narrator: the arrangement of each act this turn — the pose's own line, the support, the how, each body's
    skill, the traits that change it, first time / favourite / unwilling, where it flows next."""
    from .. import poses as PO
    out, seen = [], set()
    for res in getattr(tc, "pose_out", None) or []:
        if res.get("group"):                             # 10-19 · the 3-4 person arrangement this turn's pairs make
            out.append(PO.group_line(tc.save, res))
            continue
        if not (res.get("pose") or res.get("free")):
            continue
        key = (res.get("pose") or res.get("free"), frozenset((res.get("give"), res.get("get"))))
        if key in seen:
            continue
        seen.add(key)
        # V1FEEL B2 · an arrangement the last turn already had is not described again (วัฒน์: missionary for 21 turns —
        # the full line every turn kept the same hands/knees/weight on the page)
        if res.get("changed") is False and not res.get("described") and not res.get("first") \
                and not res.get("never") and not res.get("fav") and not res.get("free"):
            g, t = res.get("give"), res.get("get")
            line = (f"{tc.save.name(g) if g else ''}+{tc.save.name(t) if t else ''}: the same arrangement as last turn "
                    "— do not describe it again; show only what moves or changes")
            if res.get("locked"):
                line += " · the player chose this arrangement"
        else:
            line = PO.say_line(tc.save, res, named=PO.asks_name(getattr(tc, "player_input", "")))
        if res.get("described"):                          # 10-19 · the closest catalog pose to the player's OWN words
            line += " · the player described this arrangement themselves — where the player's words and this line differ, the player's words win"
        elif res.get("locked") and not res.get("free"):
            line += " · the player chose this position — write exactly this arrangement"
        out.append(line)
    if not out:
        return ""
    return ("[POSITION] (how the bodies are arranged THIS turn — show it through where hands, knees, weight and faces are; "
            "a change from last turn is shown happening; the narration DESCRIBES the arrangement and never names it — no "
            "position name, Thai or English, in the prose) " + " || ".join(out))


def chain_note(b: dict) -> str:
    """PACE · the Auditor: a chain is open — another climax is possible, only on a turn the act goes on hard enough."""
    return f"เพิ่งถึง ครั้งที่ {int(b.get('chain') or 1)} ในชุด (ถึงซ้ำได้ถ้ายังทำต่อแรงพอ · ฉากที่กำลังจบ = ไม่ต้องส่ง peak)"


def names_block(tc) -> str:
    """5F.2 · newborns here (or whose mother is here) still waiting for a name."""
    save = tc.save
    rows = []
    for a, c in save.actors.items():
        if not c.get("needs_name"):
            continue
        if a in tc.present or any(p in tc.present for p in c.get("parents") or []):
            who = "the player names this child (only from the player's line)" if c["needs_name"] == "player" else "the parents name this child"
            rows.append(f"{a} ({c.get('sex')}, ลูกของ{' และ'.join(save.name(p) for p in c.get('parents') or [] if p)}): {who}")
    return ("[NAMES] " + " · ".join(rows)) if rows else ""


def restrain_narr(tc) -> str:
    """RESTRAIN R5 · someone who was with a third person, now beside their partner: shown in what they do (and whether a
    straight question gets a lie) — never said outright by the prose."""
    from .. import intim as IN, restraint as RS
    save = tc.save
    if not IN.mature(save):
        return ""
    present = ["pc"] + list(tc.present_after)
    rows = [RS.hide_line(save, a, tc.now_after, present) for a in tc.present_after if a in save.actors]
    rows = [r for r in rows if r]
    return ("[SECRET] (show it in behaviour only — never name it: " + " || ".join(rows) + ")") if rows else ""


def _joined_line(tc, a) -> str:
    from .. import joined as JD
    here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present_after", None) or [])))
    return JD.line(tc.save, a, here, int(getattr(tc, "turn", 0) or 0))


def finish_block(tc) -> str:
    """FB9 F1 · [FINISH] — one line per adult body in this turn's intimate acts / arouse labels (the PC included), in the same
    per-turn place as [INTIMATE] (never block A, never a card): `<name>: <stage> (<pace>) · <rule> · if they finish: <receipt>`.
    The Narrator chooses who finishes; the rule says what is forbidden / ordered; the receipt is what that finish WOULD be (an
    advance, pure — peakcatch confirms who really finished after the prose). Words: intimacy.json `finish`."""
    from .. import intim as IN, vox as VX
    save = getattr(tc, "save", None)
    if not save or not IN.mature(save):
        return ""
    ids = PEAKCATCH.scene_people(tc)
    if not ids:
        return ""
    w = PEAKCATCH.fwords()
    plan = PEAKCATCH.planned(tc)
    now = int(getattr(tc, "now_after", 0) or 0)
    th = IN.ctable()["stages"]["th"]
    rows = []
    wire = PEAKCATCH.wired(tc)                               # CLIMAXWIRE 12-13 · who gets the conditional passage (≤ wire.max)
    for x in ids:
        rule = PEAKCATCH.finish_rule(tc, x)
        rt = w["rules"][rule]
        if rule == "free" and x in plan:
            rt += " · " + w["rules"]["plan"]
        if (rule == "free" and w["rules"].get("edge_fast") and PEAKCATCH.stage_now(save, x) == 3
                and PEAKCATCH.pace_word(save, x) == w["pace"]["fast"] and any(x in o["pair"] for o in PEAKCATCH._outs(tc))):
            rt = w["rules"]["edge_fast"]                     # GENDERFEEL G3 · a quick body at the edge, still in an act with someone: it finishes now
            #   (live 12-18: PC เร็วมาก held at ขอบ 4 turns with "เลือกเองตามฉาก" while the man finished 3 times) · a player's hold still wins (rule "hold")
        out = next((o for o in reversed(PEAKCATCH._outs(tc)) if x in o["pair"]), {})
        rc = PEAKCATCH.receipt(
            save, x, out, now, labels=[r for r in getattr(tc, "recs", None) or [] if r.get("tag") == "v2_sex"],
            present=list(getattr(tc, "present_after", None) or []), turn=int(getattr(tc, "turn", 0) or 0),
            recent=VX.recent_of(tc))
        rec = PEAKCATCH.receipt_text(rc)
        if x in wire:                                        # CLIMAXWIRE · the climax passage the prose no longer gets from [CLIMAX_DETAIL]
            rec += w["receipt"]["join"] + PEAKCATCH.passage(tc, x, out, rc)
        rows.append(w["line"].format(who=save.name(x), stage=th[PEAKCATCH.stage_now(save, x)], pace=PEAKCATCH.pace_word(save, x),
                                     rule=rt, receipt=rec))
    return w["head"] + "\n" + "\n".join(rows)


def body_state_bit(save, a: str, bd: dict, now: int, turn: int = 0) -> str:
    """FB9 F3 · the one compact per-body bit of the intimate line: `แรง: <สดชื่น|เริ่มล้า|หอบ|หมดแรง> · หน้า: <ปกติ|เคลิ้ม|หลุด|ahegao>`.
    The face is held between turns (intim.face_level) and never given for the PC (the body only — wall [1]). The fixed rules
    for using it are ONCE in Narrator/mature.txt. Words: intimacy.json stamina · face."""
    from .. import stamina as STM, intim as IN
    parts = []
    sb = STM.bit(save, a)
    if sb:
        parts.append(sb)
    if a != "pc":
        ft = IN.face_table()
        lv = IN.face_level(save, a, bd, now)
        txt = ft["text"][lv] if lv else ""
        if lv:                                               # FACEHAB H3 12-12 · pieces from data/npc/face.json (stateless) · none = the old text
            fall = int((bd.get("face") or {}).get("lv") or 0) > lv
            pc = IN.face_pieces(save, a, lv, turn, fall)
            txt = "; ".join(pc) or txt
        parts.append(ft["bit"].format(word=IN.face_word(lv, IN.face_style_of(save, a)), text=ft["text_fmt"].format(text=txt) if lv else ""))
    tt = IN.tremor_table()                                   # FACEHAB H2 12-12 · the held tremor: any body incl. the PC (the body only — wall [1])
    tl = IN.tremor_level(save, a, bd, now)
    if tl >= 1:
        parts.append(tt["bit"].format(word=IN.tremor_word(tl), text=tt["text_fmt"].format(text=tt["text"][tl]))
                     + (tt["weak_note"] if a != "pc" and tl >= int(tt["weak_lv"]) else ""))   # FACEHAB H4 12-12 · say the legs outright
    return " · ".join(parts)


def intimate_narr(tc) -> str:
    """FACEHAB H2 12-12 · the wrapper: leaves `tc.intimate_said` (did this turn's intimate line carry anything) for tremor_narr."""
    r = _intimate_narr(tc)
    tc.intimate_said = bool(r)
    return r


def _intimate_narr(tc) -> str:
    """5F.1 · the Narrator: only in an intimate scene (a sex label this turn · a romantic/erotic tone · someone here past
    the stir line) — the meters as words, the voice ladder, how a peak landed. The PC gets the BODY only (wall [1]).
    Outside one, an NPC's axes are said only once they show in behaviour (corrupt ≥ 60 · broken)."""
    from .. import intim as IN, marks as MK, vox as VX
    from .. import bodysign as BS
    from .. import anatomy as AN
    save = tc.save
    if not IN.mature(save) or not IN.adult(save, "pc", tc.now_after):
        return ""
    out = getattr(tc, "intim_out", []) or []
    tone = tc.plan["tone"]                                   # W22 · the sub mode counts too (T7-T8: tense / romantic)
    hot = bool(out) or tone["mode"] in ("erotic", "romantic") or tone.get("sub") in ("erotic", "romantic")
    t = IN.table()
    rows = []
    # CLARITY5 C2 · `tc.vox_moan` is gone: no body is told it must moan this turn (the pool is an offer)
    tc.vox_offer = []                                        # VOICEFIX · every hot body offered a voice (choose or none)
    here = scene_ids(tc, [x for x in tc.present_after if x in save.actors and IN.adult(save, x, tc.now_after)])
    signs = sign_plan(tc, here)                              # BODYSIGN 11-10 · who must show a body sign this turn
    for a in here:
        b = IN.body(save.db, a)                              # CLIMAX · as the turn left it (cl was set at the act's end)
        b = IN.tick(b, tc.now_after) if not any(a in (o.get("cl") or {}) for o in out) else b
        peaked = any(a in o["peaked"] for o in out)
        in_act = a in ((getattr(tc, "intim_once", None) or {}).get("cl") or ())
        hot_a = hot or b["ar"] >= t["arousal"]["dial"]["stir"]
        bits = []
        if hot_a:
            w = IN.band(b["ar"])
            if w:
                bits.append(("ร่างกาย: " if a == "pc" else "") + "อารมณ์ " + w)
            sbit = body_state_bit(save, a, b, tc.now_after, int(getattr(tc, "turn", 0) or 0))      # FB9 F3 · strength word + the held face level — ONE bit, every hot turn
            if sbit:
                bits.append(sbit)
            # PCPEAK2 · the PC's reading reaches the page only on the warning turn (99); everyone else while touching
            pc_edge = a == "pc" and int(b.get("cl") or 0) >= int(IN.ctable().get("near") or IN.ctable()["max"] - 1)   # PEAKINFER · from ใกล้
            clw = IN.cl_band(b.get("cl")) if not peaked and ((in_act and a != "pc") or pc_edge) else ""
            if clw:                                  # CLIMAX · how near the body is — only while something touches it
                bits.append(f"ใกล้เสร็จ: {clw}")
            vs = IN.vox_of(b["ar"], b.get("cl"), in_act, peaked)
            act_line = act_words(tc, a)
            if act_line:                             # ACTS · what the act is for this body (gave / got · with whom)
                bits.append(act_line)
            # VOICEFIX ANATOMY-DESC · the part in use, named (วัฒน์: 15/19 lower-body turns never named it)
            parts_now = []
            for o in out:
                r = (o.get("roles") or {}).get(a) or {}
                if not (r.get("get") or r.get("inside")):
                    continue
                pw = AN.words(save, o.get("act"), a, int(getattr(tc, "turn", 0) or 0))
                if pw:
                    parts_now.append(pw)
            if parts_now:
                bits.append("ส่วนที่ใช้: " + " · ".join(dict.fromkeys(parts_now)))
            # VOICEFIX · the depth words (ปากช่องคลอด/ปากมดลูก) are a FACT, never a lens the budget can drop
            dep = []
            try:
                from .. import depth as DP
                for o in out:
                    f = (o.get("fit") or {}).get(a) or {}
                    if f.get("depth"):
                        dep.append(DP.line(save.name(a), f["depth"]))
            except Exception:
                pass
            if dep:
                bits.append(" · ".join(dict.fromkeys(dep)))
            # CLARITY5 C2 · the engine gives the WORDS and the FACTS, never the verdict. It used to set a rhythm per
            # body (a moan one turn in three, breath on the rest) and let a hot body outside any act moan every turn
            # (วัฒน์: *"มักจะเจอเสียงตลอดทั้งๆ ที่ฉากนั้นไม่ควรจะมี"*). Now only a body this turn's acts move gets the
            # pool, and the page decides from the facts whether any voice breaks at all.
            if in_act or peaked:                     # PEAKINFER · IKIGOE gone: any body in the act may be offered a voice
                _stg = IN.stage_of(b.get("cl"))                  # FB9 F4 · the voice stage = the body's near-finish stage
                bits.append(vox_cue(save, a, vs, int(getattr(tc, "turn", 0) or 0),
                                    VX.ctx_for(tc, a), VX.density(save, a), stage=_stg, recent=VX.recent_of(tc),
                                    panting=bool(PEAKCATCH.after_line(save, a, int(getattr(tc, "turn", 0) or 0))),
                                    stage_name=IN.ctable()["stages"]["th"][_stg]))
                tc.vox_offer.append(a)
                if _roles_of(tc, a)[2]:                  # the mouth is busy: an obstructed sound or none
                    bits.append("ปากไม่ว่าง — ถ้าเลือกมีเสียง จะเป็นเสียงอู้อี้ในลำคอ หรือเงียบไปเลย ไม่ใช่เสียงครางเต็มเสียง")
            for o in out:
                if a in o["rungs"]:
                    rung = o["rungs"][a]
                    if a != "pc" and rung == "ahegao" and MK.has_rung(save.db, a, rung):
                        rung = "peak-undone"         # MARK · the author's own ahegao for them rides on [MARK] (or did not come on)
                    if a == "pc" or not (MK.has_rung(save.db, a, rung) or MK.ladder_on(save.db, a, int(getattr(tc, "turn", 0) or 0))):
                        bits.append(("ถึงจุดสุดยอด" if a == "pc" else IN.rung_note(save, a, rung)))   # MKUL MK4a · the author's ladder speaks
                        pts = ((o.get("overwhelm") or {}).get(a) or {}).get("parts") or {}
                        if a != "pc" and rung == "ahegao" and pts:   # AHEGAO2 12-07 · what overwhelmed them, in words only
                            top = max(pts, key=lambda k: pts[k])
                            bits.append("เหตุที่ท่วม: " + t["overwhelm"]["cause_th"].get(top, ""))
                    n = int((o.get("chain") or {}).get(a) or 1)
                    if n >= 2:                       # PACE · ไม่รู้จบ: the next one is not the last one again
                        bits.append(f"ครั้งที่ {n} ติดกัน (ให้เห็นจากร่างกายว่าไวขึ้นและหลุดง่ายขึ้นกว่าครั้งก่อน — ไม่ต้องบอกเป็นคำ · ห้ามเล่าภาพเดิมซ้ำ)")
                f = (o.get("fit") or {}).get(a)
                if f and f.get("word"):                # 10-13 SIZE · what the other's size does to this body, this turn
                    bits.append(f"รับขนาดของ{save.name(f['of'])} ({f['size']}): {f['word']}")
                cw = cause_word(b, o.get("cause"), (o.get("sides") or {}).get(a))
                if cw and a in (o.get("vox") or {}):   # only the bodies in this label (vox keys them)
                    bits.append(cw)
            # FB9 F1 · no 'not yet / do not write the finish' line here any more: the rule per body is in [FINISH]
            for fr in getattr(tc, "frames", None) or []:     # 10-13 FRAME · what the height difference does in this posture
                if a in fr["lines"]:
                    bits.append(f"ร่างต่างกัน ({fr['note']}): {fr['lines'][a]}")
            if not peaked and IN.in_refractory(b, tc.now_after, IN.refractory_len(save.actors.get(a), a == "pc", IN.body(save.db, a))):
                bits.append("เพิ่งผ่านจุดสุดยอดไป — ห้ามเล่าว่าถึงอีก ห้ามเล่าซ้ำครั้งก่อน")
            _pc = PEAKCATCH.after_line(save, a, int(getattr(tc, "turn", 0) or 0))   # PEAKCATCH P4 · a finish booked after last turn's prose
            if _pc and not peaked:
                bits.append(_pc)
            if a != "pc":
                ax = IN.axes_words(save.db, a)
                if ax:
                    bits.append(ax)
            # W13 · the author's words for this body — stored by /เพศ · /ใกล้ชิด, never sent before, so a 9-inch the
            # author wrote met no reaction at all. W18: an NPC's appetite rides on their card now (every scene).
            if str(b.get("form") or "").strip():
                bits.append(f"{FORM_TAG} {str(b['form']).strip()}")
            sz = IN.size_of(b, (save.actors.get(a) or {}).get("sex"))
            if sz:                                       # 10-13 SIZE · the scale as a word the prose shows, never a number
                bits.append(f"ขนาด: {sz}")
            from .. import heft as HF                    # 10-13 HEFT · the weight of the body and of its parts, as words
            ww = HF.weight_word(save, a)
            hv = ([f"ตัว: {ww}"] if ww else []) + HF.parts(save, a, b)
            if hv:
                bits.append("น้ำหนัก: " + " · ".join(hv))
            if a in signs:                               # BODYSIGN · the offer the prose must show (one clause)
                bits.append(BS.text(save, signs[a]))
        jl = _joined_line(tc, a)                         # JOINED · still inside someone / still worn, this turn
        if jl:
            bits.append(jl)
        elif a != "pc" and IN.visible_axes(save.db, a):
            bits.append(IN.axes_words(save.db, a))
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    return ("[INTIMATE] (fact — the prose shows it, never names a number · ขนาด/รับขนาด = scale and strain: when that part is "
            "seen, held or in use, it shows in what the other sees and feels · อาการ: = a body sign the prose MUST show this "
            "turn, one clause, the body only — never what the PC decides about it · คติป้องกัน (`contra` / the card's "
            "'always protected') governs PENETRATION only — oral and other non-penetrative acts do not require a condom; "
            "the player's own line overrides and a condom the player asks for with the mouth is allowed) " + " || ".join(rows)) if rows else ""


# ── BODYSIGN (11-10) · the body's visible state — เจ้านาย "ถ้าระดับอารมณ์ของตัวละครชายถึงจุดหนึ่ง ให้บังคับบรรยายว่า เขา
# เริ่มแข็ง หรือใส่เสื้อผ้าอยู่ก็จะนูนขึ้นมา … บังคับทั้ง PC และ NPC ตัวอื่นๆที่อยู่ในฉาก". Buried inside [INTIMATE] the model
# read it as one more fact (probe T16-T20: the engine decided it 5/5 turns, the male's state reached the page 1/5) — the
# NARRDETAIL lesson again: a PER-TURN directive that names the point is what moves it. Same shape as [TURN_DIRECTIVE].
BODY_SIGN_DIRECTIVE = (
    "[BODY_SIGN — governs THIS turn on the body's visible state]\n"
    "{rows}. The body's visible state this turn: one clause for each, placed where that body is seen, pressed against or "
    "brushed by someone — clothed = the shape through the fabric, open or bare = seen. Even when {pc} is not looking "
    "there, the body is still there: give it through what is seen, touched or felt through the cloth. It is a fact of "
    "the body, not a number and not a summary of how aroused they are — and for the player-character, the body only, "
    "never what they decide about it."
)


def sign_plan(tc, here=None):
    """BODYSIGN · this turn's sign plan, computed once (both the [INTIMATE] fact and the directive read it)."""
    cache = getattr(tc, "_sign_plan", None)
    if cache is None:
        from .. import bodysign as BS, intim as IN
        save = tc.save
        if here is None:
            here = scene_ids(tc, [x for x in tc.present_after if x in save.actors and IN.adult(save, x, tc.now_after)])
        cache = BS.plan(tc, here)
        tc._sign_plan = cache
    return cache


def bodysign_narr(tc) -> str:
    """BODYSIGN · the standalone point-of-decision directive (DETAIL's shape) — "" when no body is due this turn.
    V1FEEL B2: a sign that is only still there (mode `keep`) is a fact in [CHANGES]; its must-directive comes every
    `cadence` turns (default 3), never on the same two bodies turn after turn. A peak/edge turn always shows it."""
    signs = sign_plan(tc)
    if not signs:
        return ""
    peak = any(o.get("peaked") for o in getattr(tc, "intim_out", None) or [])
    fresh = any(c.get("mode") != "keep" for c in signs.values())
    cad = max(0, int(directive_table().get("cadence_default", 3)))
    if not fresh and not peak and (cad == 0 or int(getattr(tc, "turn", 0) or 0) % cad != 0):
        return ""
    rows = []
    for a, c in signs.items():
        words = " / ".join(c.get("words") or [])
        if not words:
            continue
        head = "still there — say it short, a new image, not a repeat" if c.get("mode") == "keep" else "show it"
        rows.append(f"{tc.save.name(a)} ({head}): {words}")
    if not rows:
        return ""
    return BODY_SIGN_DIRECTIVE.format(rows=" || ".join(rows), pc=tc.save.name("pc"))


def climaxdetail_narr(tc) -> str:
    """CLIMAX_DETAIL 11-10c · a male's climax gets its own passage, seen through the body (X-ray) — "" when nobody
    finished. Built from the engine's own facts (load band/ml · destination · condom · depth/bulge)."""
    from .. import climaxdetail as CD
    return CD.facts(tc)


def joined_narr(tc) -> str:
    """JOINED 11-10 · still inside whom · a spent condom due to come off before the next penetration — "" when the
    bodies are not connected. V1FEEL B2: the plain connection is a fact in [INTIMATE] every turn; this per-turn
    directive is only for a turn with a DECISION on it (a condom spent/inside/broken, the withdrawal due, or JOINEDNEXT:
    a male finished inside and the bodies have not come apart — the page must show the withdrawal or the deliberate
    stay instead of cutting away) or a change of arrangement — otherwise it taught the page to re-state the same
    connection every turn."""
    from .. import joined as JD
    save = getattr(tc, "save", None)
    if not save:
        return ""
    here = list(dict.fromkeys(["pc"] + list(getattr(tc, "present_after", None) or [])))
    urgent = any(JD.needs_say(save, a, int(getattr(tc, "turn", 0) or 0)) for a in here)
    changed = any((r or {}).get("changed") for r in getattr(tc, "pose_out", None) or [])
    peak = any(o.get("peaked") for o in getattr(tc, "intim_out", None) or [] if isinstance(o, dict))
    if not (urgent or changed or peak):
        return ""
    return JD.directive(tc)


# ── BOTH SIDES (11-10d) · เจ้านาย: "การบรรยายต้องบรรยายทั้งสองฝ่ายที่กำลังทำ ทั้งรับและรุก" — live T87: the climax turn
# follows the giver (his body, his breath, his seed) and gives the taker one line ("หัวนมแข็ง/ตัวสั่น"); nothing of what
# the receiving body does or receives. Same shape as BODY_SIGN: a per-turn directive naming the point.
BOTH_SIDES_DIRECTIVE = (
    "[BOTH_SIDES — governs THIS turn on an act between two bodies]\n"
    "{rows}. This turn has a doer and a taker, and the prose gives BOTH: the doer — posture, hands, rhythm, breath, what "
    "he does with the body under him; the taker — what that body does and receives: where it tightens and gives, the "
    "hips, the hands, the belly, the breath, how full or deep it is, what runs or leaks. Name the part in use where the "
    "act is done to it (the parentheses in the rows are the allowed words); do not slide to the hips or the belly and "
    "leave the part itself unnamed. When both give, both are shown from both sides. For the player-character, the body "
    "only — never what they decide about it.")


def both_sides_narr(tc) -> str:
    """BOTH SIDES · the per-turn ask for any act between two bodies (a solo arouse has one body and gets nothing)."""
    from .. import intim as IN
    from .. import anatomy as AN
    save = getattr(tc, "save", None)
    if not save or not IN.mature(save):
        return ""
    rows = []
    for o in getattr(tc, "intim_out", None) or []:
        if not isinstance(o, dict):
            continue
        pair = [a for a in (o.get("pair") or []) if a]
        if len(pair) < 2:
            continue
        roles = o.get("roles") or {}
        give = [a for a in pair if (roles.get(a) or {}).get("give")]
        take = [a for a in pair if (roles.get(a) or {}).get("get")]
        act = str(o.get("act") or "")
        pw = AN.words(save, act, (take[0] if take else pair[-1]), int(getattr(tc, "turn", 0) or 0))
        tail = f" ({pw})" if pw else ""
        if give and take:
            rows.append(f"{' และ'.join(save.name(a) for a in give)} → {' และ'.join(save.name(a) for a in take)}: {act}{tail}")
        else:
            rows.append(f"{' · '.join(save.name(a) for a in pair)}: {act}{tail}")
    if not rows:
        return ""
    # V1FEEL B2 · both sides on the turn the arrangement changes or a body peaks, else every `cadence` turns — the same
    # doer/taker pair described every turn is how the page stopped moving (วัฒน์ T24–T38)
    changed = any((r or {}).get("changed") for r in getattr(tc, "pose_out", None) or [])
    peak = any(o.get("peaked") for o in getattr(tc, "intim_out", None) or [] if isinstance(o, dict))
    cad = max(0, int(directive_table().get("cadence_default", 3)))
    if not changed and not peak and (cad == 0 or int(getattr(tc, "turn", 0) or 0) % cad != 0):
        return ""
    return BOTH_SIDES_DIRECTIVE.format(rows=" || ".join(dict.fromkeys(rows)), pc=save.name("pc"))


# ── ACTS AC6 (10-17) · the moan rhythm — เจ้านาย "เสียงครางในแต่ละเทิร์นบ่อยเกิน เทิร์นนี้ เทิร์นต่อไป และอีกหลายเทิร์นต่อเนื่อง"
# (ไซไฟแฟนตาซี 2 T15-T17: เนบิวล่า giving him her mouth moaned every turn in the same sentence). The machine decides whose
# voice breaks this turn — never the model's appetite for a sound: the one it is done to (or a mutual act, or alone),
# a giver only from doer_from up, a climax always; the held band (warm → high) one turn in held_every, the rest breath.
def _roles_of(tc, a) -> tuple:
    """(in a label, stimulated, mouth busy) for one body this turn, off the labels' roles."""
    inl = stim = mouth = False
    for o in getattr(tc, "intim_out", None) or []:
        r = (o.get("roles") or {}).get(a)
        if r:
            inl, stim, mouth = True, stim or bool(r.get("get")), mouth or bool(r.get("mouth"))
        elif o.get("solo") == a:
            inl, stim = True, True
    return inl, stim, mouth


# CLARITY5 C2 · `voice_mode` (the per-body moan rhythm) is GONE: the engine used to decide who may moan and how
# often — a rhythm table, a doujin override, and a hot body outside any act moaning every turn. The pool and the
# facts are enough; `voice.txt [VOICE_CONTROL]` says how the page infers it.

def act_words(tc, a) -> str:
    """ACTS · 'ท่า: ใช้ปากให้ (อมให้) กัส' — this turn's acts for one body, in the words the receiver's body gives them."""
    from .. import intim as IN
    save, out = tc.save, []
    for o in getattr(tc, "intim_out", None) or []:
        r = (o.get("roles") or {}).get(a)
        if not r or not o.get("act"):
            continue
        other = r.get("with")
        got = other if (r.get("give") and not r.get("get")) else a
        w = IN.act_th(o["act"], (save.actors.get(got) or {}).get("sex"))
        if not other:
            out.append(w)
        elif r.get("give") and r.get("get"):
            out.append(f"{w} กับ{save.name(other)}")
        elif r.get("give"):
            out.append(f"{w} → {save.name(other)} (ฝั่งให้" + (" · เป็นฝ่ายสอดใส่)" if (o.get("roles") or {}).get(other, {}).get("inside") else ")"))
        else:
            out.append(f"{save.name(other)} {w} (ฝั่งรับ" + (" · ถูกสอดใส่)" if r.get("inside") else ")"))
        if r.get("lead") and other:
            out[-1] += " · คุมจังหวะเอง"
    return ("ท่า: " + " · ".join(dict.fromkeys(out))) if out else ""


# ── W12 (10-10) · the mature voice, as v1 had it (voxtimbre 2026-08-15 · voxlane 2026-09-03) ──────────────────────
# Rung (how much of the voice its owner still governs — IN.vox_state) · REGISTER (whose voice: speech.json timbre, set
# by the Wingman's /น้ำเสียง) · STATE colour (the mind axes [INTIMATE] already carries) · two or three CANDIDATES.
# v1 measured why each part exists: asking for no repeats moved nothing (10 sounds = 55% of all) — handing different
# sounds did; the cue alone was obeyed 14% — the [TURN_DIRECTIVE] took it to 3.3×. Strings are v1's, unchanged.
VOX_TIMBRE = {
    "resonant": "a low voice with the chest in it — it carries, and it keeps its body when it breaks. Back vowels, low "
                "tones, length rather than height",
    "bright": "a high clear voice, forward in the mouth — it rings rather than carries. Front vowels and high tones; at "
              "the top it goes thin without going harsh",
    "reedy": "a small, narrow voice with an edge on it — nasal, closer to a whistle than to a note. It is the register that "
             "becomes a shriek at the top rather than a cry",
}
VOX_MELODIC_NOTE = ("this voice stays musical as it comes apart — pitch carries and slides rather than breaking flat, so a "
                    "bent word (see [VOICE_SPELLING]) belongs to it")
VOX_POOL_SOUNDS = {
    "shame": ("อึก", "งึก", "หึ่ม", "มึ", "งืม", "อื้มม", "อึน", "งื้อ", "มึมม", "อึ่ม"),
    "yielded": ("อื้อ", "อ่าาา", "ฮืออ", "อือออ", "หื้ออ", "อ๋าาา", "อือ้าา", "ฮื้ออ", "อื้ออา"),
    "afraid": ("ฮึก", "ฮื่อ", "ฮึบ", "ฮุก", "อึก", "ฮึ่ก", "อ๊ะ", "ฮืก", "อึ๊บ"),
    "undone": ("อ๊าห์", "อาห์", "หงิงง", "อ๋อยยย", "อี๊ดดด", "อ๊าาน", "อื๊อออ", "ฮืออาา", "อ้าาาห์", "อ๋ายยย"),
    "unheld": ("อ๊าาาห์", "อี๊ยยยย", "อ๋ายยย", "เอ๊าะ", "ง่ำ", "ฟี้", "อึ๋ยย", "อ๊ะอาาา", "อี๊ยาาา", "อ๊าาน"),
    "numb": ("ฮึ", "ฮื่อ", "อึ", "ฮึม", "อื่อ"),
}
# MALEVOX 10-18 · เจ้านาย: "คลังเสียงครางของผู้ชายมันจะใช้ของผู้หญิง" — v1's sets above are one bank for every body and
# their top is a woman's (อี๊ยยยย · อ๋ายยย · หงิงง). A male body draws from these instead: chest, throat, teeth — it
# deepens, grunts, hisses and cracks; it does not ring or shriek. Same states, same rotation.
VOX_POOL_SOUNDS_M = {
    "shame": ("อึก", "ฮึ่ก", "ฮึ่ม", "อึ่ม", "งึก", "ฮึด", "อืด", "หึ่ม", "อึ่ก"),
    "yielded": ("อ่าาา", "ฮ่าาา", "อื้ออ", "อู้วว", "ฮ้าาา", "เฮ่ออ", "อือออ", "ฮืออ"),
    "afraid": ("ฮึก", "เฮือก", "ฮุก", "อึก", "ฮึบ", "ฮืด", "อึ๊บ"),
    "undone": ("อ่าาาห์", "ฮ้าาา", "ครื้ดด", "อึ่กก", "อู้ววว", "ฮึ่มมม", "อ๊ากก", "ฮ่าาห์", "อื้ออออ"),
    "unheld": ("อ๊ากก", "ฮ้าาาห์", "อ่าาาา", "ซี้ดดด", "อู้ววว", "ครื้ดดอ่า", "ฮึ่กอ้าา", "ฮ่าาาาห์", "อึ่กกก"),
    "numb": ("ฮึ", "เฮ่อ", "ฮื่อ", "อึ", "หึ"),
}
VOX_MALE_NOTE = ("a man's voice — chest and throat: it deepens, grunts, hisses through the teeth and cracks; it never rings "
                 "or shrieks, and his top is lower and rougher than his speaking voice, not higher ([VOICE_MALE])")
VOX_POOL_NOTE = {
    "shame": "this voice is being CAUGHT and swallowed back, not held back before it starts",
    "yielded": "nothing in this voice is arguing any more — it runs long and open",
    "afraid": "short, broken, and stumbling on the intake rather than the release",
    "undone": "this voice has stopped forming words",
    "unheld": "nothing is being kept back at all, and it is loud",
    "numb": "almost nothing comes out — breath where a sound should be",
}
VOX_OFFER_N = 3


def male_voice(save, aid: str) -> bool:
    """MALEVOX · a male body moans from the male bank — the card's sex, nothing guessed."""
    return ((getattr(save, "actors", None) or {}).get(aid) or {}).get("sex") == "male"


def voice_timbre(save, aid: str) -> tuple:
    """(register, melodic) off Actors/<id>/speech.json — ("", False) when nobody set it, and a value outside the table is
    unset (an Auditor/Wingman typo must never become an instruction — v1 voice_timbre). MALEVOX · a man nobody gave a
    register to is `resonant` (the narrator otherwise drew the shared top — a woman's); one the author set stays."""
    sp = read(Path(save.db) / "Actors" / aid / "speech.json", {}) or {}
    t = str(sp.get("timbre") or "").strip().lower()
    t = t if t in VOX_TIMBRE else ""
    return (t or ("resonant" if male_voice(save, aid) else "")), sp.get("melodic") is True


def vox_pool(save, aid: str) -> str:
    """The state that colours this voice, off the v2 mind axes (v1's order: mind-break > corruption > fear > shame >
    submission — the one that changes the SHAPE of a sound most wins). "" = no state speaks to the voice."""
    from .. import intim as IN
    if aid == "pc":
        return ""
    b = IN.body(save.db, aid)
    ax = IN.table()["axes"]
    broken = int(b.get("broken") or 0)
    if broken >= len(ax["broken"]["ladder"]) - 1:
        return "numb"
    if broken >= 1:
        return "undone"
    if int(b.get("corrupt") or 0) >= int(ax["corrupt"]["openly_at"]):
        return "unheld"
    from ..values import num                # rel axes sit on disk as "a/b" (10-14 · int("288/25") killed the turn)
    fear = num(((read(Path(save.db) / "Actors" / aid / "rel" / "pc.json", {}) or {}).get("axes") or {}).get("fear") or 0)
    if fear >= 50:
        return "afraid"
    if int(b.get("shame") or 0) >= ax["shame"]["bands"][1][0]:
        return "shame"
    if int(IN.pair(save.db, aid, "pc").get("submit") or 0) >= ax["submit"]["bands"][1][0]:
        return "yielded"
    return ""


def vox_offer(pool: str, aid: str, turn: int, male: bool = False) -> list:
    """2-3 candidates that ROTATE by turn — derived, nothing stored (v1 kept an LRU in the profile; a rotation over a
    per-person shuffle gives the same promise without a write): n ≤ half the set, so two turns in a row never share one."""
    words = (VOX_POOL_SOUNDS_M if male else VOX_POOL_SOUNDS).get(pool) or ()
    if not words:
        return []
    n = min(VOX_OFFER_N, max(1, len(words) // 2))
    order = sorted(words, key=lambda w: hashlib.sha256(f"{aid}|{w}".encode("utf-8")).hexdigest())
    start = (int(turn) * n) % len(order)
    return [order[(start + i) % len(order)] for i in range(n)]


def vox_cue(save, aid: str, state: str, turn: int, ctx: str = "general", n: int = 4, stage: int = 0, recent=(), panting: bool = False,
            stage_name: str = "") -> str:
    """NPC_VOX[name:rung|register|state|male] / PC_VOX[rung|register|male] — the tag voice.txt reads. The PC gets no state colour
    (their mind is the player's) — rung and register are the body's, [VOICE_PC_WALL].
    VOXSTYLE 11-09: the draw-from list comes from data/npc/vox.json (Thai campaigns), with the entry's own
    'when' note; the old pools stay as the fallback for a non-Thai campaign or a missing library."""
    from .. import intim as IN
    from .. import vox as VX
    tb, mel = voice_timbre(save, aid)
    pool = vox_pool(save, aid)
    male = male_voice(save, aid)
    # PEAKINFER 12-05 · IKIGOE removed: no rung in the tag, no rung note — the scene decides the voice
    bits_t = [x for x in ((tb or ""), (pool or ""), ("male" if male else "")) if x]
    tag = ("PC_VOX[" if aid == "pc" else f"NPC_VOX[{save.name(aid)}" + ("|" if bits_t else "")) + "|".join(bits_t) + "]"
    out = f"{tag} — a voice the scene may draw on"
    if tb:
        out += f" · {VOX_TIMBRE[tb]}" + (f" · {VOX_MELODIC_NOTE}" if mel else "")
    if male:
        out += f" · {VOX_MALE_NOTE}"
    if pool:
        out += f" · {VOX_POOL_NOTE[pool]}"
    # FB9 F4 · the machine picks 1-2 sounds by this body's near-finish stage × its moan style, never one the last 3 turns' prose
    # carries; the style's rules and the broken-speech gate ride in the same per-body line (never block A, never a card)
    cue = VX.sound_cue(save, aid, stage, turn, recent, ctx, male, panting, stage_name)
    if cue:
        out += cue
    elif pool and not VX.thai(save):                     # no library for this language (English stays empty): the old pools
        offer = vox_offer(pool, aid, turn, male)
        if offer:
            out += " · draw from: " + " · ".join(offer)
    if aid == "pc":                                      # IKIGOE Q12 · the PC's body is the narration's too
        out += " · this body belongs to the page this turn: its sound and breath are yours to write (its words stay the player's)"
    return out


INNER_VOICE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the inner-voice axis]\n"
    "The inner-voice layer is on, so [INNER_VOICE] applies to this turn: where a character present in the "
    "scene is holding something back — feeling one thing and showing another — put ONE line of what "
    "they are actually thinking on the page, in 'single quotes', with the thinker identifiable — "
    "'เขาโกหก...' เธอคิด, or any wording that names the head it came from ('เสียงในหัวของเธอดังขึ้น'). "
    "You may lean on the surrounding sentences ONLY while they are plainly about that same "
    "character; name the thinker outright for the scene's first thought, whenever more than one "
    "person present could be thinking it, and whenever the sentence before or after the thought is "
    "about somebody else — a thought the reader has to stop and assign has already cost more than "
    "it gave.\n"
    "Writing the concealment from the OUTSIDE only — a tight grip, a level voice, a glance away — is "
    "what this narration did before the layer existed, and it is not a substitute for the line inside "
    "their head.\n"
    "The marks are 'single quotes' and nothing else. NOT *asterisks* — those are already this "
    "narration's mark for a sound no throat made (*แคร่ก*, *ก๊อก*), and a thought written in them is "
    "indistinguishable from a floorboard. Not italics, not em-dashes, not a lead-in like "
    "\"ในใจของเธอคิดว่า…\" left unquoted. If a thought needs to quote something inside itself, that "
    "inner quotation takes \"double quotes\" so the outer 'single quotes' still bound the thought.\n"
    "A thought has NO LISTENER, so it is not worded like speech: no ครับ/ค่ะ/นะคะ or honorifics even "
    "from a character who is polite out loud, no explaining what they already know, no แปลว่า/ดังนั้น/"
    "\"which means\" working-out, no obligation to finish the sentence. Inside the quotes they are an "
    "I, never a she — and the pronoun is the one they use in their own head (ผม/ดิฉัน spoken → กู/ฉัน/"
    "เรา thought), which is usually not the one in their mouth. Usually shorter than their spoken "
    "lines because the listener's half is gone — but length is an outcome, not a target. The examples "
    "here are SHAPES, never lines to reuse — write this character's words for this moment. "
    "Under fear, pain or arousal it degrades further — repeats, breaks off, one syllable; a tidy "
    "paragraph of introspection at that moment is the layer failing.\n"
    "Ceiling two per turn, one per character, and none at all when nobody present is concealing "
    "anything. NEVER the player character's — their head belongs to the player. Never a plan, never "
    "anything that character has no way of knowing, and nobody in the scene hears it.")

# COST 11-11 · the two long asks above are STATIC text. Kept at the tail they were cache-miss on every turn
# (measured: narrator D ≈ 10k chars, 5.8k of it these two). `MOVE_STATIC` puts the full text in the cached
# scene prefix (B) and leaves these short pointers at the point of decision, next to the per-turn ceiling.
# W12 warns a rule stated far from the decision can lose force — hence the A/B (tools/probes/cost_cache_probe.py).
MOVE_STATIC = True
INNER_VOICE_POINTER = (
    "[TURN_DIRECTIVE — governs THIS turn on the inner-voice axis] The inner-voice layer is on and its full "
    "rule is in your instructions above — apply it exactly: where someone here is holding something back, "
    "ONE line of what they actually think, in 'single quotes', thinker named; at most two per turn, and NEVER "
    "the player character's.")
VOICE_POINTER = (
    "[TURN_DIRECTIVE — governs THIS turn on the voice axis] If a sound is made this turn its full rule "
    "is in your instructions above — apply it exactly: TRANSCRIBE the sound itself in \"quotes\", using the "
    "sounds the body's cue gives, shaped by its style's rules; never a report about the sound instead of it.")

VOICE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the voice axis]\n"
    "A body here is in an act this turn, so [VOICE] applies IF a sound is made. The measured failure this "
    "exists to stop: across 187 intimate turns this narration wrote a sentence ABOUT a sound 86% of the time "
    "and the sound itself 14% of the time — \"เสียงครางแผ่วเบา\" is a report, and a turn that "
    "makes a sound and renders it only as \"เสียง\"+adjective has skipped this layer entirely. "
    "So: TRANSCRIBE the sound, inside \"quotes\", in the language this scene is being narrated in, "
    "and let the sentence hold it rather than replace it.\n"
    "The body's cue names what its voice is made of: the register (whose voice this is — it never changes), the STATE "
    "colouring it, and the 1-2 SOUNDS the engine picked for this body at its stage in its style (FB9 F4). Use exactly those "
    "sounds when that body voices — bend the stretch and the tone by the style's rules in the cue, never swap in a sound it "
    "did not give, never write a heart symbol. Broken speech (the character's own words bent) only when the cue says it is "
    "allowed for that body now. A state's colour outranks volume: a voice being swallowed by shame near the top is quieter "
    "and more broken than one that has stopped keeping anything back.\n"
    "Nothing here is a quota: decide from the facts whether any voice breaks this turn — most turns have none. "
    "If one does, at most ONE transcription; a second ONLY when a body is at its peak (the peaker, and no one else). "
    "NEVER give every body a sound. Silence or breath is a correct answer. A male NPC's voice often stays breath, "
    "a grunt, a hiss or silence — never force a full moan every turn. If a sound IS made, someone here hears it; an unusual sound draws a reaction by common sense, not by a rule. For everyone whose body this turn's acts move (when "
    "that is more than one, the sound budget names them, and each gets their own) — and the density rule in "
    "[SOUND_PLACEMENT] still counts it. A turn where nobody's voice would break is a turn with no "
    "transcription in it — that is a correct answer, not a skipped one. The PC's wall in "
    "[VOICE_PC_WALL] is unchanged, but it governs the PC's WORDS: the sound a body makes when it is "
    "moved is the narration's to write exactly like anyone else's, even when the player chose to be "
    "moved. A body that stays silent through its own peak reads as an empty room, not as restraint.")


FORM_TAG = "ร่างกายทางเพศ:"
# ── PLAYER SPEECH (IKIGOE Q5/Q17/Q18, 2026-11-10) ────────────────────────────────────────────────────
# Measured on บ้านเหง่า (copy) 93 turns: the player typed quoted speech on 41 turns and it came back as
# direct speech on 16 (39%) — the rest were summarised away ("ยูกิโตะชะงักกับคำถามนั้น"). The narrator was
# only ever told to COPY the player's words when it happened to feel like it; nothing marked them as fixed.
# QUOTE = double-quote forms only. A single-quoted passage is the player writing their character's THOUGHT
# (rule [8]), and a speech verb with no quotes ("he asks what happened") is not a line to copy — guessing
# there would put words in the player's mouth, which is the one thing this layer must never do.
SPEECH_QUOTE = re.compile(r'"[^"\n]{1,300}"|“[^”\n]{1,300}”|「[^」\n]{1,300}」|『[^』\n]{1,300}』')

PC_WORDS_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the player's speech]\n"
    "The player wrote these words for {pc} to say this turn: {words}\n"
    "Put them on the page THIS turn as direct speech in \"double quotes\", in {pc}'s own voice and in the "
    "language the player wrote them — close to the player's wording, never translated, never turned into "
    "reported speech (\"he asked her whether…\"), never summarised, never quietly dropped. The action around "
    "them is narrated as always; the words inside the quotes are the fixed part. Do not add words to them, "
    "do not answer on the player's behalf, and do not decide what {pc} meant by them."
)


def player_words(tc) -> list:
    """The player's own quoted speech this turn — returned verbatim, quotes included."""
    raw = str(getattr(tc, "player_input", "") or "")
    return [m.group(0) for m in SPEECH_QUOTE.finditer(raw) if len(m.group(0)) > 2]


PC_FILLER_DIRECTIVE = (
    "[TURN_DIRECTIVE — an opening for the player character's voice]\n"
    "Someone speaks to {pc} this turn and the player wrote no words. [WALL] allows ONE short connective line "
    "for {pc} here — a greeting, an acknowledgement, a scrap of small talk that only smooths the scene. Write it "
    "inside \"double quotes\" in {pc}'s voice when the moment plainly wants one, and leave it out when it does "
    "not. What it must never do: ask a question back, take a stance, decide anything, reveal a feeling, or "
    "promise anything. A dozen words at most. This is the one place the narration may put a word in the PC's "
    "mouth, and it is a courtesy to the scene, not a turn of its own."
)


def pc_filler_directive(tc) -> str:
    """IKIGOE Q6 · the connective line: offered only when the player wrote no speech and someone actually speaks
    to the PC this turn (a planned `say`). Measured on the first live probe (12 intimate turns): the [WALL]
    permission alone produced 0 such lines — the same lesson as NEEDFIX/NARRDETAIL/BODYSIGN: a rule stated in the
    core loses to the turn's own stack unless the turn says it is live now."""
    if player_words(tc):
        return ""
    plan = getattr(tc, "plan", None) or {}
    cast = plan.get("cast") or []
    spoken = any(isinstance(c, dict) and c.get("say") for c in cast)
    if not spoken:
        # The plan is not always the talk: in บ้านเหง่า (copy) `cast` came back empty for whole stretches while
        # the narrator wrote the conversation anyway (PLANPACE's cast_not_in_scene). "The scene is talking" is
        # therefore read off the prose too — a quoted line in the most recent narrator message.
        for m in reversed(getattr(tc, "history", None) or []):
            if isinstance(m, dict) and m.get("role") == "assistant":
                spoken = bool(re.search(r'"[^"\n]{2,}"|“[^”\n]{2,}”', str(m.get("content") or "")))
                break
    if not spoken:
        return ""
    return PC_FILLER_DIRECTIVE.replace("{pc}", tc.save.name("pc"))


def pc_words_directive(tc) -> str:
    words = player_words(tc)
    if not words:
        return ""
    return PC_WORDS_DIRECTIVE.replace("{pc}", tc.save.name("pc")).replace("{words}", " / ".join(words))


BODY_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the body axis]\n"
    "[INTIMATE] carries the author's words for a body here (" + FORM_TAG + " …) and, for a non-player character, their "
    "appetite (นิสัยทางเพศ: … on their card). These are facts of the story the author chose on purpose — a scene that never lets "
    "them matter has dropped them. So, when this turn reaches that body (clothes come off, a hand finds it, it is "
    "seen, it is felt): (1) SHOW it in the prose — how it looks, fits, fills, how it feels against the other — through "
    "image and sensation, never a measurement or a number read out; (2) let the OTHER person REACT to it on the page "
    "in their own way, from their nature, experience and state in [INTIMATE] — a caught breath, a stare, nerves, a "
    "laugh, a hesitation, hunger, a word said aloud — and let it change what they do next. Only a non-player "
    "character reacts: when the body is an NPC's, describe it and leave the player-character's feelings to the "
    "player. Their นิสัยทางเพศ shapes how they move, ask and answer. The first time a body is met the reaction is "
    "the strongest; after that it carries on (getting used to it, still awed, teasing) instead of repeating. Where "
    "[INTIMATE] gives a weight (น้ำหนัก: …), let it be FELT when that part is held, lifted, pressed or moves — a hand "
    "that takes the weight, a sway, a drag, a body pressed down — now and then, not in every line."
)


# 10-13 SIZE · live ไซไฟแฟนตาซี 3 T14: BODY_DIRECTIVE ("when this turn reaches that body…") was in the prompt with the
# 9-inch form in [INTIMATE], and the prose gave "ของอุ่นหนัก" and a woman who never looked. v1's lesson (voxlane): a cue
# alone is obeyed rarely, a directive naming who/what/this turn is obeyed — so the first meeting is named.
FIRST_SIGHT = (
    "[TURN_DIRECTIVE — governs THIS turn: a first meeting]\n"
    "{viewer} meets {owner}'s sexual body for the first time THIS turn{size}. It is a beat of this turn, not a passing word "
    "or a vague 'something warm': (1) SHOW its scale as {viewer} meets it — against what is right next to it (a face, a "
    "hand, their own body), its weight, heat, length, what it would fill — through image and sensation, never a number "
    "or a measurement read out{form}; (2) {viewer} REACTS on the page, visibly{taste} — eyes held on it a beat too long, "
    "a breath caught, a word, the body answering before the mouth does — and that reaction changes what they do next."
)
FIRST_SIGHT_PC = (
    "[TURN_DIRECTIVE — governs THIS turn: a first meeting]\n"
    "{owner}'s sexual body is bared to the player-character for the first time THIS turn. SHOW it fully in image and "
    "sensation as it is met{form} — never a number — and let {owner} react to being seen from who they are (shame, "
    "pride, defiance, hunger). The player-character's own feelings stay the player's."
)
FIRST_SIGHT_TASTE = {
    "like": " — this is the size their card says they want (ขึ้นเมื่อ › ขนาดใหญ่): the pull shows in the body even if the mouth denies it",
    "off": " — this is a size their card says puts them off: wariness, a flinch, a pulling back",
}
FIRST_SIGHT_STRAIN = {
    2: " · for their body it is more than they have known — awe and nerves together",
    1: " · it is bigger than they are used to",
}


def first_sight_directive(save, f: dict) -> str:
    form = f" (the author's words: {f['form']})" if f.get("form") else ""
    if f["viewer"] == "pc":
        return FIRST_SIGHT_PC.replace("{owner}", save.name(f["owner"])).replace("{form}", form)
    taste = FIRST_SIGHT_TASTE.get(f.get("taste"), "") + FIRST_SIGHT_STRAIN.get(f.get("strain"), "")
    return (FIRST_SIGHT.replace("{viewer}", save.name(f["viewer"])).replace("{owner}", save.name(f["owner"]))
            .replace("{size}", f" (ขนาด: {f['size']})" if f.get("size") else "").replace("{form}", form)
            .replace("{taste}", taste))


# 10-16 FIT (เจ้านาย: "สัมผัสไม่ได้ถึงขนาดที่กำหนดไว้ให้กัสเลย") — the size had a directive on the FIRST meeting only;
# after it the strain was one word inside [INTIMATE] and the prose let it go (save 'ไซไฟแฟนตาซี 2' T14: lips "closed around
# him slowly", nothing in the way). W27's lesson again: a broad fact is skipped, a directive naming who and THIS turn is not.
FIT_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on size]\n"
    "{facts}. When this body is seen, held or in use, show it through image and sensation — never a number: {how}"
)
FIT_HOW = {
    0: "it fits — yet the size is still FELT: the fullness, the stretch around it, its weight, how far it reaches; no "
       "struggle is invented",
    1: "it does not go easily — the body has to adjust, there is a moment of stretch and pause before it gives",
    2: "it is more than this body can simply take — the jaw/body strains, it goes slowly a little at a time, there is a "
       "sting of too much and only part of it fits; the effort is visible and it changes how they move",
}
def fit_how_act(act) -> str:
    """ACTS · how the size is taken in this act, off the catalog row (fit mouth → by mouth · into the anus → anally)."""
    from .. import intim as IN
    sp = IN.act_spec(act)
    if sp.get("fit") == "mouth":
        return "by mouth"
    return "anally" if sp.get("pen") and "anus" in (sp.get("on") or []) else ""


# 10-23 SIZEPLAY (เจ้านาย: 'ฉากออรัล มักจะละลายเรื่องขนาดเสมอ … เข้าไปได้ไหม มากแค่ไหน รูปทรงลำคอเป็นอย่างไร … หน้าท้องนูน')
# — a size that fits (strain ≤ 0) had no directive at all, and none ever said how far in. Now a big size is said every turn
# it is taken, with the depth (web/v2/depth.py): the stage, the shape showing from outside, what is left out, the reaction.
FIT_DEPTH = ("The DEPTH is decided — it reaches exactly this far (no less, no more), what is left out stays out, and the "
             "reaction named here HAPPENS on the page: {depth}")
# live sizeplay_live_deep run 1: the strain-2 picture said "only part of it fits" while the depth said all of it — the prose
# took it all and showed no shape. With a depth, how far it gets is the depth's to say.
FIT_HOW_DEPTH = {k: v.replace(" and only part of it fits", "") for k, v in FIT_HOW.items()}
FIT_BULGE = ("A shape shows from outside this turn (the throat / the belly) — a fact when it does, and it is shown EVERY "
             "turn it is there, never once and dropped: where it rises (under the chin, down the throat, below or above the "
             "navel), how big and how clear its outline is, how it climbs with each push and sinks back as it draws out, "
             "the skin stretched over it; someone sees it, or a hand — hers or his — lies on it and feels it move. Each turn a "
             "NEW picture of it (a different angle, a different moment of the stroke), never last turn's sentence")
# FB7 12-05 · the size is felt from the first moment (เจ้านาย: "ถ้าใหญ่จริงมันส่งผลตั้งแต่สอดแล้ว")
FIT_ENTRY = ("ENTRY ({who}): this is the first going-in of the scene and the size is big — it shows from the very first "
             "moment, before any depth: the opening (the lips and jaw / the entrance) stretched to its limit around the "
             "head, a stop to breathe and adjust, it goes in a little at a time, the fullness and pressure felt at once. "
             "It never slides in the way an ordinary size would.")
FIT_FIRST = ("{who} has never taken a size like this before — no part of the body knows it yet: write the surprise, the "
             "care, the slow going, and the pain where the strain says so; experience with ordinary sizes does not help here.")
FIT_GRIP = ("GRIP ({who} — {of}'s size in the hand): {th} — show it through the hand and the eye, never a number.")
# ANATOMY 11-08 · the cervix (or the bend) is a wall, not a point on a line: without the force named, the tip stops there.
FIT_STOP = ("The depth named here is this turn's ceiling. If the force it needed was not given, it stops at the cervix "
            "(or the bend) and does not pass without that force. Passing needs force two turns running (less with "
            "experience; once the gate is open this scene it passes).")
FIT_CUM = ("A RELEASE went inside this turn: {cum} — it stays where it landed, it may leak out, and its amount is what "
           "swells the belly when it is large. If it landed in the throat it goes to the stomach; nothing shows for that.")
FIT_CONDOM = ("A CONDOM is on ({who}): nothing goes inside — no seed, no swelling from it — but the shape of what is inside "
              "still shows exactly as it would. On the way out the condom is seen: full, dripping, being rolled off or tied.")
FIT_CONDOM_BROKE = ("The condom BROKE this turn ({who}): what was inside went inside — write it as the failure it is.")
# DEPTHFIX 11-12 · "สุดลำ" means the man's whole length is inside; until then the prose may not say it.
FIT_FULL_RULE = ("'สุดลำ', 'โคนแนบ', 'มิดด้าม', 'to the hilt', 'full length', 'base pressed against her' are only for the "
                 "whole length inside. If any part stays outside, write 'ลึกสุดเท่าที่ไปได้' and name what stays outside.")
FIT_OPEN_RULE = ("The way is OPEN this scene: what was stopped at the barrier now passes without a new force — write it "
                 "sliding past where it stopped before.")
FRICTION_RULE = ("RUB: {what} — how far it reaches is decided; write exactly that and no more.")
FRICTION_PRESSURE = ("RUB: {act} · {pressure} — a friction act, no depth; write the contact and the pressure it makes.")
_CUM_WORD = {"น้อย": "a little", "ปกติ": "a normal load", "มาก": "a lot", "มหาศาล": "more than the body should hold"}
_WHERE_WORD = {"vagina": "inside the vagina", "uterus": "inside the womb", "rectum": "deep in the rectum",
               "colon": "in the colon", "mouth": "in the mouth", "throat": "at the back of the throat", "stomach": "swallowed"}


CUM_RUN = ("[TURN_DIRECTIVE — governs THIS turn on a release still going] {rows}. It began on an earlier turn and has NOT "
           "stopped. The FIRST paragraph of this turn is that release still going: two or three more pulses written one by "
           "one, each weaker and shorter than the last, more of it landing or running out where the row says (on top of "
           "what is already there — the amount keeps growing), his body still jerking with each, the other body feeling it. "
           "Only after that does the player's line go on. Never write that it had already stopped. No numbers.")


def cum_run_directive(tc) -> str:
    """CUMFX · the rows DEPTH.cum_run_turn left on the turn (a long release: นาน / ไม่หยุด on the card)."""
    rows = getattr(tc, "cum_runs", None) or []
    save = getattr(tc, "save", None)
    if not rows or not save:
        return ""
    bits = []
    for r in rows:
        where = {"outside": "outside, over skin and sheets", "condom": "into the condom, swelling it"}.get(r["where"], f"inside ({r['where']})")
        b = f"{save.name(r['who'])} is STILL coming{(' into ' + save.name(r['to'])) if r.get('to') and r['where'] not in ('outside', 'condom') else ''} — {where}"
        if r.get("visual"):                              # FB9 F3 · the picture climbs one step a turn while it runs
            b += f" — what shows now: {r['visual']}"
        if r.get("spots"):
            b += " (near where the first ones landed: " + " · ".join(r["spots"][:3]) + ")"
        if r.get("over"):
            b += " — already more than it holds: it spills out around him as he pulses"
        b += " — it ends this turn" if int(r.get("left") or 0) <= 0 else f" — it goes on {r['left']} more turn(s)"
        bits.append(b)
    return CUM_RUN.replace("{rows}", " ; ".join(bits))


def fit_directive(tc) -> str:
    """Each body this turn taking a size its experience cannot simply take (fit strain ≥ 1), or a big one (SIZEPLAY S2: a
    size that fits is still felt), or one reaching a stage that shows (S3) — on every such turn, not the first only. A pair
    the first-sight directive already speaks for keeps only its depth here. DEPTHFIX adds the full-length rule, the opened
    gate, and the friction reach (paizuri)."""
    from .. import intim as IN
    from .. import depth as DP
    seen = {(f["viewer"], f["owner"]) for f in getattr(tc, "first_sight", None) or []}
    facts, deep, top, bulge = [], [], None, False
    stop = cum_lines = condom_lines = ""
    full_rule = opened = False
    fr = []
    entry, first, grips = [], [], []
    for o in getattr(tc, "intim_out", None) or []:
        act = o.get("act")
        g = o.get("grip") or {}
        if g.get("th"):
            grips.append(FIT_GRIP.format(who=tc.save.name(g["who"]), of=tc.save.name(g["of"]), th=g["th"]))
        for me, f in (o.get("fit") or {}).items():
            st, d = f.get("strain"), f.get("depth") or {}
            if d.get("entry") and int(d.get("rank") or 0) >= 2:
                entry.append(tc.save.name(me))
            if f.get("first"):
                first.append(tc.save.name(me))
            if st is None or not (st >= 1 or IN.is_big(f.get("size")) or d.get("bulge") or d.get("stopped")
                                  or int(d.get("stage") or 0) >= 3 or d.get("pushed") or d.get("hw_in")):
                continue
            if d:
                deep.append(DP.line(tc.save.name(me), d))
                bulge = bulge or bool(d.get("bulge"))
                if not d.get("full") and float(d.get("length") or 0):
                    full_rule = True
                if d.get("through_open"):
                    opened = True
                if d.get("stopped") or d.get("key") in ("cervix", "cervix_press", "through", "uterus", "bend", "colon"):
                    stop = FIT_STOP
            if (me, f["of"]) in seen:
                continue
            how = fit_how_act(act)
            facts.append(f"{tc.save.name(me)} takes {tc.save.name(f['of'])}'s size ({f['size']}){(' ' + how) if how else ''} "
                         f"this turn: {f['word']}")
            top = max(top if top is not None else -1, int(st))
        x = o.get("friction") or {}
        if x.get("th"):
            fr.append(FRICTION_RULE.format(what=x["th"]))
        elif x.get("pressure"):
            fr.append(FRICTION_PRESSURE.format(act=x.get("act"), pressure=x["pressure"]))
        for who, c in (o.get("cum") or {}).items():
            if c.get("ml"):
                cum_lines += " " + FIT_CUM.format(cum=f"{tc.save.name(who)}: {_CUM_WORD.get(c.get('band'), c.get('band'))}, "
                                                       f"{_WHERE_WORD.get(c.get('where'), c.get('where'))}")
        for who, s in (o.get("condom") or {}).items():
            condom_lines += " " + (FIT_CONDOM_BROKE.format(who=tc.save.name(who)) if s == "broke"
                                   else FIT_CONDOM.format(who=tc.save.name(who)))
    if not facts and not deep:
        if grips:                                          # FB7 · a hand on a big size: the size directive speaks for it
            return ("[TURN_DIRECTIVE — governs THIS turn on size]\n" + " ".join(dict.fromkeys(grips)) + cum_lines
                    + condom_lines).strip()
        extra = ("[TURN_DIRECTIVE — how the rub lands] " + " ".join(dict.fromkeys(fr)) if fr else "")
        return (cum_lines + condom_lines + (" " + extra if extra else "")).strip()
    if not facts:
        out = "[TURN_DIRECTIVE — governs THIS turn on size]\n" + FIT_DEPTH.replace("{depth}", " · ".join(deep))
    else:
        out = FIT_DIRECTIVE.replace("{facts}", " · ".join(dict.fromkeys(facts))) \
            .replace("{how}", (FIT_HOW_DEPTH if deep else FIT_HOW)[max(0, min(2, top))])
        if deep:
            out += ". " + FIT_DEPTH.replace("{depth}", " · ".join(dict.fromkeys(deep)))

    def _add(s, extra):
        if not extra:
            return s
        return s + ("" if s.rstrip().endswith(".") else ".") + " " + extra

    out = _add(out, stop)
    out = _add(out, FIT_OPEN_RULE if opened else "")
    out = _add(out, FIT_FULL_RULE if full_rule else "")
    out = _add(out, FIT_BULGE if bulge else "")
    out = _add(out, FIT_ENTRY.format(who=", ".join(dict.fromkeys(entry))) if entry else "")
    out = _add(out, FIT_FIRST.format(who=", ".join(dict.fromkeys(first))) if first else "")
    out = _add(out, " ".join(dict.fromkeys(grips)))
    out = _add(out, " ".join(dict.fromkeys(fr)))
    return (out + ("." + cum_lines if cum_lines else "") + ("." + condom_lines if condom_lines else "")).strip()


# ── NARRDETAIL (11-07) · the point-of-contact ask ──────────────────────────────────────────────────────────────────
# เจ้านาย: "การบรรยายดูเรียบๆ ไปหน่อย ไม่มีการบรรยายรายละเอียดเล็กๆน้อยๆ … เส้นน้ำลายที่ติดหรืออื่นๆ". Measured on the
# real logs (522 turns): 20/40 sex turns of บ้านเหง่า held not one word about fluid, smell 0.1-0.3 per 1,000 chars,
# dialogue 6-9%, and the prose was a restatement of the plan (2.7-3.2x its beats). The probe (narrstyle_probe A/B/C)
# showed a PER-TURN directive naming the point moves it (fluid 0.0 → 1.2-4.2, a 98% repeat turn → 20%) while a large
# second style block added nothing — so this is one compact directive, composed per turn, not more core text.
DETAIL_FILE = Path(__file__).resolve().parents[1] / "data" / "npc" / "detail.json"
_DETAIL = None


def detail_table() -> dict:
    global _DETAIL
    if _DETAIL is None:
        _DETAIL = json.loads(DETAIL_FILE.read_text(encoding="utf-8"))
    return _DETAIL


DETAIL_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on detail]\n"
    "This is an intimate scene{who}. Put the prose AT the point of contact, never at a distance: concrete sensory detail "
    "(touch/texture, temperature, smell, taste, sound), with one live detail where the bodies meet. Work in the concrete "
    "details of THIS turn — {details} — never a stock phrase from an earlier turn. Do not restate a fact the last turn "
    "already put on the page (the room, the counter, a standing fact) unless it changes THIS turn — a size, a depth or a "
    "bulge that is still there is NOT such a fact: it stays on the page every turn, in a new picture. "
    "If the same act is simply going on, the concrete detail IS the thing that changed since last turn — a sound that "
    "stopped, a hand that moved, a rhythm that broke, a body that tired; never the same image again. Keep paragraphs "
    "short; with more than one body, give each body its own beats, and one person's beats never crowd out the other's.{feel}"
)
DETAIL_FEEL = (" Let {npc} carry one feeling this turn earns, and state it directly once — in the same beat as the action "
               "or line that earns it, never a summary of the scene.")


def _pick(seq, turn: int, salt: str):
    if not seq:
        return ""
    seed = int(hashlib.sha256(f"{turn}|{salt}".encode("utf-8")).hexdigest()[:8], 16)
    return seq[(turn + seed) % len(seq)]


def detail_narr(tc) -> str:
    """NARRDETAIL, C: the per-turn detail directive — intimate turns only, and only with a body in [INTIMATE] or a hot tone."""
    from .. import intim as IN
    save = getattr(tc, "save", None)
    if save is None or not IN.mature(save) or away(tc):
        return ""
    tone = (getattr(tc, "plan", None) or {}).get("tone") or {}
    hot = bool(getattr(tc, "intim_out", None)) or tone.get("mode") in ("erotic", "romantic") \
        or tone.get("sub") in ("erotic", "romantic")
    if not hot:
        return ""
    tab = detail_table()
    areas = []
    for o in getattr(tc, "intim_out", None) or []:
        for a in (tab.get("acts") or {}).get(o.get("act") or "", []):
            if a not in areas:
                areas.append(a)
    for a in ("skin", "voice"):
        if a not in areas:
            areas.append(a)
    if any(o.get("peaked") for o in getattr(tc, "intim_out", None) or []):
        areas.append("aftermath")
    here = [a for a in (tc.present_after or []) if a != "pc"]
    names = [save.name(a) for a in here]
    # DETAIL3 · one concrete detail per body on the page (1 body → 2, 2 → 3, 3 → 4, 4 → 4): a two-person scene no
    # longer shares two picks between two bodies — each body gets its own, and the [DETAIL] ask says so.
    n = min(4, max(2, scene_people(tc) + 1))
    picks = []
    for i in range(n):
        area = areas[i] if i < len(areas) else "skin"
        picks.append(_pick(tab["areas"].get(area, []), int(getattr(tc, "turn", 0) or 0) + i, area + ",".join(names)))
    picks = [p for p in picks if p]
    if not picks:
        return ""
    details = ("one for each body on the page: " + " · ".join(picks)) if len(picks) > 1 \
        else ("one concrete detail — " + picks[0])
    who = (" with " + " and ".join(names[:2])) if names else ""
    feel = DETAIL_FEEL.replace("{npc}", names[0]) if names else ""
    return DETAIL_DIRECTIVE.format(who=who, details=details, feel=feel)


# 10-13 FRAME (เจ้านาย: 'เซ็กซ์ที่ขนาดตัวต่างกันจนฝ่ายหญิงยืนปกติไม่ได้ รวมถึงฝ่ายชายกรณีเจอคนตัวสูง') — the posture
# comes from the Auditor's own pos and the player's line; when it is unknown the lines say "ถ้ายืนทำ".
FRAME_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the bodies' difference]\n"
    "{facts}. SHOW it in the prose this turn — where the feet are, whose weight is carried, who rises on their toes or "
    "bends down, how much of one body the other covers — through image, never the number. A posture this difference "
    "makes impossible (standing face to face as equals) does not go on as if it were possible: it is adjusted on the page."
)


def frame_directive(save, frames: list, static_moved: bool = False) -> str:
    """SIZEFRAME · the facts the Narrator is given (numbers live here only) + the rule that the page shows the image."""
    from .. import bodyscale as BSCALE
    return BSCALE.directive(frames, static_moved=static_moved)


DRIVE_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the appetite axis]\n"
    "A person here has นิสัยทางเพศ on their card — the author's words for their appetite, written on purpose so it SHOWS. "
    "It is part of who they are in every scene, not only an intimate one: let it seep into this turn's prose as small "
    "concrete behaviour in the measure the words give it — kept to themselves = a look held a beat too long, a closeness "
    "noticed then covered, a word that lands twice; open = they reach for it, tease, say it. Carry what [CHARACTERS] and "
    "the facts give them and colour it; let it shape how they act, not what the scene must contain, and never steer the "
    "scene into one. Not "
    "every line and not every turn — a person, not a refrain. The player-character's response and feelings stay the "
    "player's."
)


def cause_word(b: dict, cause, side=None) -> str:
    """PACE · the Narrator: why this body went fast — or would not go (a like or an off on their card met the cause).
    10-13 · in this person's own view (side) and in the words of the trigger that matched, not the label's."""
    from .. import intim as IN
    L = IN.table()["triggers"]["list"]
    if not cause or cause not in L:
        return ""
    i, kind = IN.trig_match(b, cause, True, side)
    if kind == "off":
        return f"ไม่ชอบ{L[i]['th']} — ร่างกายไม่ไปด้วย"
    if IN.trig_x(b, cause, "ar", mirror=True, side=side) > 1:
        return f"ขึ้นเร็วเพราะ{L[i]['th']}"
    return ""


# 10-18 SNEAK SN5 · the PC is asleep this turn (no wake word in the player's line — เจ้านาย ② ค)
# 10-19 SNEAKOUT SO3 · told in the third person like a camera in the room (not the sleeper's dim dream any more), and the
# player's line is the director's note for the scene, not the PC's act (เจ้านาย: "ผู้ใช้พิมพ์ในโหมดนี้จะสามารถคุมสถานการณ์โดยรวมได้")
ASLEEP_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn: {pc} is ASLEEP]\n"
    "{pc} is asleep and stays asleep for the whole of this turn. Tell it in the third person like a camera in the room: "
    "everyone and everything here is seen clearly from outside — what the others do, how {pc} lies, how their sleeping "
    "body answers on its own (breath, a shiver, a sound in their sleep). {pc} does not wake, open their eyes, speak a "
    "word, decide or act; never write that they wake up or come to. [PLAYER] this turn is the player's DIRECTION of the "
    "scene, not {pc}'s act: what it says the others do or what happens, happens — told in full, in its own order.")
ASLEEP_AUDITOR = ("[ASLEEP] {pc} is asleep this turn and does NOT wake: no beat in which the PC speaks, decides or acts · "
                  "never send pc's waking need label · [PLAYER] is the player DIRECTING the scene (what the others do, what "
                  "happens), not the PC's act — plan it as written: act.intent = the direction, the beats and the NPC's "
                  "labels follow it · an intimate act on the sleeping PC is a sex label with consent=asleep · what happens "
                  "near them they do not see (no tell/know for the PC).")
# SNEAKOUT SO4 · /เล่นต่อ — the player adds nothing this turn
# POWERLEAD 12-04 · เจ้านาย: "PC ไม่ตอบสนอง ไม่ตอบกลับ ไม่ส่งเสียง … กรณีใช้ /เล่นต่อ ก็ควรจะปลดข้อจำกัดห้าม PC" (Q1 ข):
# on /เล่นต่อ the PC is played too — in the scene only, from what the player already set; never a big choice.
SKIP_ORDER_AUDITOR = ("[SKIP_ORDER] The player's whole line orders a time skip with no length or hour: send ONE time label "
                      "(quote = the player's words) landing at the scene's next natural point — at night the next morning "
                      "(days=1 when it is before midnight) · by day a few hours on or the next part of the day.")
TIME_ESTIMATE_AUDITOR = ("[TIME_ESTIMATE] (required this turn) The player's line says time passed but gives no "
                         "length the table can measure: you MUST include ONE `time` label in ev (the always path) "
                         "with min = your estimate in real minutes from the scene, the task and the clock (a small "
                         "errand 5–25 · a meal or short rest 20–60 · a chore or work 45–240 · a long job or rest "
                         "3–8 hours; not always a round number) and quote = the player's exact words that say time "
                         "passed. Use to = the hour it lands on only if the line names one.")
CARRY_AUDITOR = ("[CARRY_ON] The player added nothing this turn and hands {pc} to you for THIS turn: the rule against "
                 "deciding the PC's acts and speech is lifted INSIDE the scene — {pc} answers, speaks short lines, makes "
                 "sounds, moves, obeys or resists what is asked of them, as the player already set them up (their own "
                 "recent lines and stance, their card, their body and mood now). Put {pc} in cast (id \"pc\") with do, "
                 "and a say whenever someone speaks to them, orders them, or the scene turns — whenever someone speaks to, "
                 "asks or orders {pc}, their say holds at least one real spoken sentence in the card's own voice (their "
                 "pronouns and endings), its length set by their card's nature (a quiet one says little but says it, a "
                 "talkative one says more); breath, gasps and moans are theirs too but never count as the spoken line. Label "
                 "{pc}'s acts like anyone's (lead = who leads); obeying because of what someone holds over them stays "
                 "consent pressed — it turns willing only when the player has made {pc} want it. STILL the player's alone: leaving the scene, a decision the player has not touched "
                 "(an agreement, a secret told, a new relationship), a new offer, bargain or way out {pc} proposes, and "
                 "anything against the stance the player gave — {pc} REACTS inside that stance, they do not steer · "
                 "everyone else carries on from EXACTLY where the last turn ended: same place, same people, same "
                 "activity — do NOT jump to a new scene, place, time or unrelated activity (a move/exit/time label only "
                 "if the last turn's own setup requires it); their own wants lead the next moment: act.intent = "
                 "carrying on · plan beats show the next moment of THIS scene (not a replay of the last turn).")
CARRY_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn: CARRY ON]\n"
    "The player wrote nothing new and hands {pc} to you for this turn: [WALL] is lifted INSIDE the scene — {pc} answers, "
    "speaks, makes sounds, moves and does what [TRUE THIS TURN]/the plan says they do, in the voice the player has given "
    "them — whenever someone speaks to, asks or orders {pc}, they answer with at least one real spoken sentence in quotes "
    "in their own voice (length by their card; moans and breaths do not count as that answer); sounds of the body are "
    "still welcome ([VOICE_PC_WALL] is lifted with it for this turn). They react inside the stance the player gave — no new offer, bargain or way out of "
    "their own. They do not leave the scene or make a choice the player has not touched. The others carry on from exactly "
    "where the last turn ended — same place, same people, same activity — with their own wants leading the next moment, "
    "never a jump to another place, time or scene. Do not retell the last turn, do not wait on {pc}.")



def carry_pc_line(tc) -> str:
    """POWERLEAD 12-04 · the narrator is sent facts and a frame, never the Auditor's lines — so on /เล่นต่อ the PC's
    planned do/say never reached it and [WALL] kept the PC silent (probe: planned 4/4 turns, written 1/4). The PC's row,
    as an intent: their words in their own voice, never copied."""
    cast_rows = (getattr(tc, "plan", None) or {}).get("cast") or []
    row = next((c for c in cast_rows if isinstance(c, dict) and c.get("id") == "pc"), None)
    if not row:
        return ""
    says = [str(x.get("gist") or x.get("intent") or "").strip() for x in (row.get("say") or []) if isinstance(x, dict)]
    says = [x for x in says if x]
    bits = ([f"does: {row['do']}"] if row.get("do") else []) + ([f"says (the gist — in their own words): {' / '.join(says)}"]
                                                                  if says else [])
    if says:   # GENDERFEEL G2 · the gist must come out as spoken words, not be turned into a sound
        bits.append("write this as actual spoken words in quotes, not as a sound")
    out = ("\n" + tc.save.name("pc") + " this turn — " + " · ".join(bits)) if bits else ""
    if not says and any(isinstance(c, dict) and c.get("id") != "pc" and c.get("say") for c in cast_rows):
        out += "\n" + tc.save.name("pc") + ": if someone speaks to them this turn, they answer in words (a quoted sentence), not only a sound."
    return out

# 10-19 CUTAWAY (docs/plans/แผนสลับมุมมอง (CUTAWAY).md) · the camera follows someone else, the PC stays off-page (เจ้านาย:
# "ห้าม PC เดินเข้าฉาก / ไม่มีบทพูด PC / ไม่ดึง PC เข้าร่วม … แม้ระยะใกล้มากก็โฟกัสเฉพาะตัวละครอื่น")
CUT_AUDITOR = ("[CUTAWAY] The camera is away from {pc} this turn: the scene is {npc}'s, at {here}. {pc} is NOT here — they stay "
               "off-page at {pc_at}, carrying on with what they were doing. Plan only the people in [PRESENT]: no beat, line, "
               "label or cast row for pc, and nobody meets, calls or messages {pc} unless [PLAYER] directs it · [PLAYER] is the "
               "player DIRECTING this scene (what the others do, what happens), not the PC's act — plan it as written · when the "
               "direction or {npc}'s own wants take them to where {pc} is ({pc_at}: its door or room counts), send their exit "
               "label to {pc_at} — the scene then ends as they arrive · what "
               "happens here {pc} does not see (no tell/know for the PC).")
CUT_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn: CUT-AWAY to {npc}]\n"
    "The camera has left {pc} and follows {npc} ({here}). Tell it in the third person like a camera staying with {npc}. "
    "{pc} is not in this scene: never bring them in, never give them a line, a thought or an act, and nobody here meets "
    "them — they exist only off-page, carrying on with what they were doing. [PLAYER] is the player's DIRECTION of this "
    "scene, not {pc}'s act: what it says happens, happens.")
CUT_OPEN = " Open with one short line that marks the cut — where we are now and with whom."
CUT_ARRIVE = (" This turn ends as {npc} reaches {pc} ({pc_at}): bring them up to {pc} and stop on that moment — {npc} may see "
              "or greet {pc}; {pc} does not answer yet (the player does, next turn).")
CUT_BACK = (
    "[TURN_DIRECTIVE — governs THIS turn: CUT BACK to {pc}]\n"
    "The camera comes back to {pc} ({here}). Open with one short line that puts us back with them, still doing what they "
    "were doing when it left; what went on here meanwhile shows. {pc} says and decides nothing new (the player's next line "
    "does). What the camera saw elsewhere {pc} did not see and does not know.")


def away(tc) -> bool:
    return CUT.away(getattr(tc, "cut", None))


def scene_ids(tc, present) -> list:
    """The people of this scene for the body / clothes / posture blocks — the PC only when the camera is with them."""
    return list(present) if away(tc) else ["pc"] + list(present)


def _cut_fill(tc, text: str) -> str:
    save, cut = tc.save, tc.cut
    return (text.replace("{pc}", save.name("pc")).replace("{npc}", save.name(cut.get("npc") or ""))
            .replace("{here}", save.place_name(tc.here_after or tc.here)).replace("{pc_at}", save.place_name(save.here())))


def cut_auditor(tc) -> str:
    if not away(tc):
        return ""
    return _cut_fill(tc, CUT_AUDITOR.replace("{here}", tc.save.place_name(tc.here)))


def cut_directive(tc) -> str:
    cut = getattr(tc, "cut", None) or {}
    if CUT.away(cut):
        d = CUT_DIRECTIVE + (CUT_OPEN if cut["mode"] == "enter" else "") + (CUT_ARRIVE if cut.get("arrived") else "")
        return _cut_fill(tc, d)
    if cut.get("mode") == "back":
        return _cut_fill(tc, CUT_BACK)
    return ""


# TSKIP T6 · the time label is one of ~40 in the list — on DeepSeek it never came (probe J1/J3, 10-19) until asked at the point of
# decision (memory pulsarprime_turn_directive). Only on a turn the table read no skip AND the line carries time-ish words:
# an ordinary line pays nothing.
TIME_HINT = re.compile(r"ทั้งวัน|ทั้งคืน|ทั้งบ่าย|ทั้งเช้า|ตลอด|ไปเรื่อย|นาน|พักใหญ่|จน|เย็น|ค่ำ|มืด|สว่าง|เช้า|ดึก|บ่าย|เที่ยง|"
                       r"แดด|ตะวัน|พระอาทิตย์|ดาว|เทียน|ชั่วโมง|นาที|รอ|later|until|all\s+day|hours?|dark|dawn|dusk", re.I)
TIME_READ = ("[TIME_READ] The engine read no time skip in [PLAYER] ([NOW] is the clock before this turn). If the player's line "
             "itself narrates time moving on past an ordinary moment — a stretch of work 'all day', a wait until something that "
             "marks the hour (the sun, a meal, the lamps, a candle burnt down) — send ONE time label in ev.always with the "
             "player's exact words as quote, e.g. {\"t\":\"time\",\"to\":\"evening\",\"quote\":\"จนตะเกียงทั้งถนนถูกจุด\"} (to = where it "
             "lands) or {\"t\":\"time\",\"min\":120,\"quote\":\"นั่งรออยู่นาน\"} (min = only a length). A plan, a memory or "
             "speech about time is not one; a turn with neither gets no label.")


# FB8 P4 (Q7 · เจ้านาย 12-05: "ตัวละครมักถอดเองได้แต่ไม่ยอมใส่กลับ") · asked at the point of decision (the dress label is one
# in ~40): an NPC here with clothes off/open, the act over for 2+ turns or 20+ minutes and the clothes unchanged as long.
DRESS_LEFT_MIN, DRESS_LEFT_TURNS = 20, 2


def dress_left_line(tc) -> str:
    from .. import dress as DR, intim as IN
    from ..scene import read as _read
    save, now, turn = tc.save, int(getattr(tc, "now_min", 0) or 0), int(getattr(tc, "turn", 0) or 0)
    rows = []
    for a in tc.present or []:
        if a == "pc" or a not in save.actors:
            continue
        d = DR.load(save.db, a)
        off = [k for k, v in d["slots"].items() if v in ("off", "open")]
        if not off:
            continue
        raw = _read(Path(save.db) / "Actors" / a / "dress.json", {}) or {}
        if now - int(raw.get("t_min") or 0) < DRESS_LEFT_MIN and turn - int(raw.get("turn") or 0) < DRESS_LEFT_TURNS:
            continue                                            # undressed just now — the scene is still that scene
        lc = (_read(IN._bfp(save.db, a), {}) or {}).get("last_channels") or {}
        if lc and (turn - int(lc.get("turn") or 0) <= DRESS_LEFT_TURNS and now - int(lc.get("at") or 0) < DRESS_LEFT_MIN):
            continue                                            # still in the act (or it just ended)
        since = int(raw.get("t_min") or 0)
        rows.append(f"{save.name(a)} ({a}): {DR.state_word(d) or '·'.join(off)} ตั้งแต่ {since // 60 % 24:02d}:{since % 60:02d}")
    if not rows:
        return ""
    return ("[DRESS_LEFT] Clothes still off/open well after the intimate moment ended: " + " · ".join(rows) + ". Decide from "
            "who each person is and the moment whether they put them back on THIS turn (a dress label to:on for the part — "
            "the beats show it) or stay as they are on purpose (at ease, alone with the PC, about to start again). "
            "Never leave it by accident.")


def skip_split_line(tc) -> str:
    """FB8 P1 (Q1/Q6) · the skip walked the people who were here off on their own day — the Auditor may keep one with the PC
    when the player's line or the story says they spent it together ("stay":[ids] in the plan); silence = they went."""
    gone = getattr(tc, "skip_left", None) or []
    if not gone:
        return ""
    save = tc.save
    who = " · ".join(f"{save.name(a)} ({a}) → {save.place_name(save.where(a)) or save.where(a)}" for a in gone)
    return (f"[SKIP_SPLIT] During the skip these people, who were with the PC, went their own way by their routine: {who}. "
            "Only if the player's line or the story says the PC spent that time WITH someone, add \"stay\":[\"<id>\"] to "
            "your plan — the engine brings them back to the PC. Otherwise they are elsewhere now: not in cast.")


def time_read_line(tc) -> str:
    if getattr(tc, "carry_on", False) or (tc.skip and tc.skip[2]) or getattr(tc, "asleep_turn", False):
        return ""
    body = re.sub(r'"[^"]*"|“[^”]*”', " ", str(tc.player_input or ""))
    return TIME_READ if TIME_HINT.search(body) else ""


# GAZE G1/G4 (10-19) · "หาทำ" T15/T16/T28: the plan itself wrote the boys peeking and looking away, no arouse label came in
# 30 turns but one — the label is one line in ~40 (v1 had its own [COMPOSURE] section). Asked at the point of decision, in a
# mature campaign with another adult here; the player's line putting a body on show is named so the Auditor reads it.
AROUSAL_READ = ("[AROUSAL_READ] Every adult here whose eyes or body THIS turn's moment touches gets an arouse label: a look "
                "that drops to a body or lingers, a glance stolen and turned away, a flush, a swallow, a reaction to someone's "
                "clothes or pose — spark for a flicker, rise for a clear build; cause from the trigger list (watching → "
                "voyeur, being looked at → gazed). Looking away is holding it back, not feeling nothing: still a label. A "
                "turn where nobody's body is touched gets none.")


LEWD_DIRECTIVE = (
    "[LEWD] Done by the person on their own, when they thought nobody saw — the engine decided it happened, it is not "
    "the player's act and not a choice to soften: {lines}. Write it on the page THIS turn from {pc}'s eyes and ears — "
    "what is seen, heard, found — and the doer's reaction when caught (freeze, hide it, flush, lie, or not stop) ONLY where "
    "the line says they were walked in on or noticed; where it says they have NOT noticed (the engine rolled it), they go "
    "on as if alone — no start, no pause, no glance (PEEK 10-25). The PC's "
    "own reaction is the player's: show what they meet, never what they decide about it.")
MISSING_LINE = ("[MISSING] Taken from {pc} for real, and {pc} does not know: {rows} — it is gone from where it was kept; "
                "{pc} notices only when the story has them look for it (the engine finds it back, never the plan).")


def lewd_directive(tc) -> str:
    beats = getattr(tc, "lewd_beats", None) or []
    if not beats:
        return ""
    return LEWD_DIRECTIVE.replace("{pc}", tc.save.name("pc")).replace("{lines}", " · ".join(b["text"] for b in beats))


def missing_line(tc) -> str:
    rows = getattr(tc, "lewd_missing", None) or []
    if not rows:
        return ""
    sv = tc.save
    return MISSING_LINE.replace("{pc}", sv.name("pc")).replace("{rows}", " · ".join(
        f"{r['piece']} (by {r['by']}, hidden at {sv.place_name(r['at'])}{', stained' if r.get('stained') else ''})" for r in rows[:4]))


def arousal_read_line(tc) -> str:
    from .. import intim as IN
    save = tc.save
    if not IN.mature(save) or getattr(tc, "asleep_turn", False):
        return ""
    here = [a for a in (getattr(tc, "present", None) or []) if a in save.actors and IN.adult(save, a, tc.now_min)]
    if not here:
        return ""
    from ..turn import display_words
    shown = display_words(tc.player_input)
    return AROUSAL_READ + (f" The player's line puts the PC's body on show ({' · '.join(shown[:4])}): everyone here who "
                           "can see it reacts in their body." if shown else "")


def player_line(tc) -> str:
    """[PLAYER] for both models — /เล่นต่อ carries no words of the player's (SNEAKOUT SO4)."""
    cut = getattr(tc, "cut", None) or {}
    if CUT.away(cut):                                    # CUTAWAY CV4 · the player directs the scene the camera is in
        said = cut.get("rest", "") if cut["mode"] == "enter" else ("" if getattr(tc, "carry_on", False) else tc.player_input)
        return (f"[PLAYER] (direction of the scene — not the PC's act) {said}" if said.strip()
                else f"[PLAYER] (none — the camera stays with {tc.save.name(cut['npc'])}: they carry on)")
    if getattr(tc, "carry_on", False):
        return "[PLAYER] (none — CARRY_ON)"
    if getattr(tc, "asleep_turn", False):
        return f"[PLAYER] (direction of the scene — not the PC's act) {tc.player_input}"
    return f"[PLAYER] {tc.player_input}"


PEAK_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on the climax]\n"
    "[INTIMATE] reports a climax THIS turn for: {who}. It is the central event of this turn — write it directly, "
    "physically and fully, at its moment in the beats — then stop. It is not skippable, not summarized, not deferred, "
    "not implied offscreen, and not replaced by a question. For the player-character: the body only."
)


def _drivers(tc) -> list:
    """W18 · who here (turn start or end) has an appetite on their card."""
    here = set(getattr(tc, "present", None) or []) | set(getattr(tc, "present_after", None) or [])
    now = getattr(tc, "now_after", None) or getattr(tc, "now_min", 0) or 0
    return [a for a in sorted(here) if drive_of(tc.save, a, (now // 1440) * 1440)]


# MARK M4 (10-15) · เจ้านาย: "เอไอจะพยายามนิยามเสียงทุกแบบมาให้ครบในเทิร์นเดียว … มันเยอะไม่จนเสียอรรถรส … สิ่งที่ตายตัว
# และต้องเขียนแน่นอนคือ ครางและการกระทำ ส่วนเสียงอื่นๆ ให้สลับใช้หรือไม่ใช้ในระหว่างเทิร์น". The machine decides each turn
# which kinds of sound the page gets — never the model's appetite for completeness. Stateless (seed + turn): an undo
# replays the same budget, and the extra slot never repeats the last turn's kind. v1's per-turn contact cue
# (VOX_CONTACT · VOX_MUFFLED) rides on the action slot.
SOUND_EXTRA = {"room": "SURFACE (what the room/furniture under or against them answers with)",
               "cloth": "CLOTH (clothing or bedding shifting)",
               "impact": "IMPACT (one solid thing meeting another)",
               "world": "WORLD (outside the people: wind, water, a door, machinery, rain)"}
def sound_contact(act):
    """ACTS · (the contact's sound, a mouth in the way) off the catalog row — None = the act has no sound of its own."""
    from .. import intim as IN
    sp = IN.act_spec(act)
    if not sp or not sp.get("sound"):
        return None
    return sp["sound"], bool(sp.get("mouth"))


def _snd_pick(seed, turn: int):
    """The extra slot for a turn: none about half the time, else the kind a strict rotation gives this turn — so two
    turns running never share a kind, and nothing has to be remembered."""
    h = hashlib.sha256(f"{seed}|sound|{int(turn)}".encode("utf-8")).digest()
    if h[0] % 2:
        return None
    order = list(SOUND_EXTRA)
    k = hashlib.sha256(f"{seed}|sound-rot".encode("utf-8")).digest()[0]
    return order[(int(turn) + k) % len(order)]


def _voiced(tc) -> list:
    """MULTI (10-16) · the non-player bodies this turn's sex/arouse labels moved, in label order."""
    out = []
    for o in getattr(tc, "intim_out", None) or []:
        for x in list(o.get("pair") or []) + ([o["solo"]] if o.get("solo") else []):
            if x and x != "pc" and x not in out:
                out.append(x)
    return out


def sound_plan(tc) -> dict:
    """{body, lead, contact, contacts, voices, muffled, extra} — this turn's sound budget. MULTI (10-16) · เจ้านาย
    "ปรับให้ยืดหยุ่นกรณีมีมากกว่า 1": every act this turn has its contact (not only the last label's), and every body the
    acts moved has its own voice — one person = the budget it always was."""
    recs = getattr(tc, "recs", None) or []
    acts = [r.get("act") for r in recs if r.get("tag") == "v2_sex" and sound_contact(r.get("act"))]
    solo = any(r.get("tag") == "v2_arouse" for r in recs)
    tone = (getattr(tc, "plan", None) or {}).get("tone") or {}
    body = bool(acts or solo or getattr(tc, "intim_out", None)) or "erotic" in (tone.get("mode"), tone.get("sub"))
    contact = sound_contact(acts[-1])[0] if acts else ("skin and fingers" if solo else "")
    muffled = any(sound_contact(a)[1] for a in acts)
    lead = None
    if not body:
        lead = "impact" if tone.get("mode") in ("action", "tense") else "world"
    seed, turn = getattr(tc, "seed", ""), int(getattr(tc, "turn", 0) or 0)
    extra = _snd_pick(seed, turn)
    if extra == lead:
        extra = None                                     # the lead already is that kind — one of it is the budget
    contacts = list(dict.fromkeys(sound_contact(a)[0] for a in acts))
    return {"body": body, "lead": lead, "contact": contact, "contacts": contacts, "voices": _voiced(tc), "muffled": muffled,
            "extra": extra}



def _voice_part(tc) -> str:
    """CLARITY5 C2 · VOICE is an INFERENCE, not a slot to fill: the facts ([INTIMATE]) decide whether any voice breaks
    this turn, and most turns have none. The pool below is a word bank for the moment a sound IS chosen.
    "" = no [INTIMATE] was built."""
    offer = getattr(tc, "vox_offer", None)
    if offer is None:
        return ""
    save = getattr(tc, "save", None)
    names = [save.name(x) if save else x for x in offer]
    if not names:
        return ("VOICE — no body here is in an act this turn: nothing is required, and most turns carry no voice at all. "
                "A body that is hot but untouched breathes; it does not moan.")
    cap = 0
    try:
        from .. import vox as VX
        cap = max(int(VX.density(save, offer[0])) if save else 1,
                  max((int(VX.density(save, a)) for a in offer), default=1) if save else 1)
    except Exception:
        cap = 2
    return ("VOICE — the engine gives you the words, not a quota. Read the facts: who gives, who receives, a mouth busy "
            "or free, how high the body is, how near the finish. From them decide whether any voice breaks this turn — "
            "most turns have none — and which voice it is (" + ", ".join(names) + " are the bodies the act moves). "
            "A receiving body may voice; a giving body usually only breathes; a busy mouth is muffled or silent. "
            "Nothing is required: if no voice breaks, write none. At most ONE transcribed voice line" +
            ("; a second ONLY when a body is at its peak (the peaker and one other, never more)" if cap > 1 else "") +
            ". If a sound IS made, someone here hears it — common sense decides who reacts, especially to a strange one.")


def _climax_part(tc, save, turn: int) -> str:
    """PLANSHORT 11-09 (เจ้านาย: "เพิ่มเสียงการหลั่งด้วย เช่นตอนผู้ชายเสร็จ พรวดดๆ ตอนหญิงเสร็จก็ ฉีด หรือ ฉ่ำ") · the sound
    OF the climax on the turn it happens — male (the seed leaving) and female (the wet / squirt) in different words, in
    *asterisks* (no throat made it). It is one more item of THIS turn's budget, never a replacement for the voice."""
    ne = getattr(tc, "now_ev", None) or {}
    if not ne or not save:
        return ""
    from .. import vox as VX
    rows = []
    for a, s in ne.items():
        if not a or not (s or {}).get("peak"):
            continue
        male = (save.actors.get(a) or {}).get("sex") == "male"
        where = str((s or {}).get("cum_where") or (s or {}).get("finish_at") or "").replace("in_condom", "condom")
        c = VX.climax_candidates(save, a, male, where, turn, 1)
        if not c:
            continue
        rows.append(f"{save.name(a)} ({'ชาย' if male else 'หญิง'}): *{c[0]['w']}* — {c[0]['when']}")
        if len(rows) >= 2:
            break
    if not rows:
        return ""
    return ("CLIMAX — the sound of finishing this turn: " + " · ".join(rows) +
            ". If the release is written, its sound belongs in *asterisks* (no throat made it), inside the sentence "
            "of the climax; it is NOT a moan and never replaces the VOICE slot.")


ORAL_LABEL = {"oral_m": "ORAL (mouth on him)", "oral_f": "ORAL (mouth on her)"}


def _oral_sexes(tc) -> set:
    """VOXTHAI 12-13 · the sexes a mouth is ON this turn ({'m','f'}) — the receiver of an oral act, off its roles
    (the doer's `mouth` is busy; the other body is the one being sucked). rim = a wet-lick act whatever the receiver's sex.
    Empty = no oral this turn; action_candidates then keeps the generic mouth bank."""
    save = getattr(tc, "save", None)
    out = set()
    for o in getattr(tc, "intim_out", None) or []:
        act = str(o.get("act") or "")
        if act not in ("oral", "sixty_nine", "rim"):
            continue
        roles = o.get("roles") or {}
        ids = list(o.get("pair") or []) + ([o["solo"]] if o.get("solo") else [])
        if act == "rim":                        # a wet-lick act whatever the receiver's sex
            out.add("f")
            continue
        for a in ids:
            if act == "oral" and (roles.get(a) or {}).get("mouth"):
                continue                    # the doer's mouth is busy; the other body is the one being sucked
            sx = ((getattr(save, "actors", None) or {}).get(a) or {}).get("sex") if save else None
            if sx == "male":
                out.add("m")
            elif sx == "female":
                out.add("f")
    return out


def sound_directive(tc) -> str:
    sp = sound_plan(tc)
    voices, contacts = sp.get("voices") or [], sp.get("contacts") or []
    save = getattr(tc, "save", None)
    from .. import vox as VX
    acts = [r.get("act") for r in (getattr(tc, "recs", None) or []) if r.get("tag") == "v2_sex" and r.get("act")]
    here = getattr(tc, "here", "") or ""
    turn = int(getattr(tc, "turn", 0) or 0)
    bank = VX.action_candidates(save, acts, here, turn, 2, oral=_oral_sexes(tc)) if save else {}
    glabel = lambda g: ORAL_LABEL.get(g, g.upper())
    oral_note = (" · the ORAL (mouth on him) sounds are throat-made — write those in \"quotes\"; the wet mouth "
                 "sounds stay in *asterisks*") if (bank and "oral_m" in bank) else ""

    def fmt(rows):
        return " · ".join((f"{e['w']} ({e['when']})" if e.get("when") else e["w"]) for e in (rows or []))

    if sp["body"] and (len(voices) > 1 or len(contacts) > 1):   # MULTI · more than one body / act this turn
        names = [save.name(x) if save else x for x in voices]
        action = ("ACTION — " + " · ".join(f"{glabel(g)}: {fmt(rows)}" for g, rows in bank.items())) if bank else \
            (f"ACTION — the sound each contact makes, *transcribed* inside the sentence of what made it (one per act, 1-{max(2, len(contacts))})"
             + (": " + " · ".join(contacts) if contacts else ""))
        action += oral_note
        parts = [_voice_part(tc) or (("VOICE — EACH of " + ", ".join(names) + " is moved by this turn's act and may voice — or not: "
                  "nothing is required, and two bodies never share one sound. If a voice breaks, TRANSCRIBE it in \"quotes\" "
                  "in their own VOX cue's register")
                 if len(voices) > 1 else
                 "VOICE — the body the scene is happening to may voice, or not — nothing is required. If it does, TRANSCRIBE it in \"quotes\" as [VOICE] and the VOX cue say"),
                 action + (" · a voice with a mouth in the way is a DIFFERENT sound, not a quieter one" if sp["muffled"] else "")]
    elif sp["body"]:
        action = ("ACTION — " + " · ".join(f"{glabel(g)}: {fmt(rows)}" for g, rows in bank.items())) if bank else \
            ("ACTION — the sound the contact itself makes, *transcribed* inside the sentence of what made it (1-2)"
             + (f": {sp['contact']}" if sp["contact"] else ""))
        action += oral_note
        parts = [_voice_part(tc) or "VOICE — the body the scene is happening to may voice, or not — nothing is required. If it does, TRANSCRIBE it in \"quotes\" as [VOICE] and the VOX cue say",
                 action + (" · a voice with a mouth in the way is a DIFFERENT sound, not a quieter one" if sp["muffled"] else "")]
    else:
        lead = VX.action_extra(save, sp["lead"], here, turn) if save else []
        # STATFREEZE 12-21 · S5 · non-body turn: at most ONE transcribed sound, only when the moment turns on it; no EXTRA slot
        parts = [f"at most ONE transcribed sound, only if the moment turns on it — most turns have none (if one: {SOUND_EXTRA[sp['lead']]}" + (f"; {fmt(lead)}" if lead else "") + ")"]
    extra = VX.action_extra(save, sp["extra"], here, turn) if (sp["extra"] and save and sp["body"]) else []
    if not sp["body"]:
        sp = dict(sp, extra=None)
    else:
        parts.append("CAP — at most 2 action/scene transcribed sounds in total this turn (plus the climax sound, if any); never in two consecutive paragraphs")
    parts.append((f"EXTRA — at most ONE {SOUND_EXTRA[sp['extra']]}" + (f": {fmt(extra)}" if extra else "")) if sp["extra"] else "EXTRA — none this turn") if sp["body"] else None
    parts = [x for x in parts if x]
    climax = _climax_part(tc, save, turn)                  # PLANSHORT · the sound of finishing, by sex
    if climax:
        parts.append(climax)
    offers = bool(sp["body"] or bank or (sp.get("lead") and not sp["body"] and lead))   # HISTSOUND 12-21 · spelling guide only when a sound is on offer
    spell = ("\n" + sound_spelling()) if offers else ""
    return ("[TURN_DIRECTIVE — governs THIS turn on sound]\n"
            "This turn's sound budget, set by the engine: " + " · ".join(parts) + ". Every other kind of sound stays OFF the page "
            "this turn — it gets its turn later. A turn that spells out voice, contact, surface, cloth and world together reads "
            "as a sound catalogue and kills the scene; one that writes none of its budget is flat. Write the budget, nothing more, "
            "each sound inside the sentence of what made it. A sound a PERSON made goes in \"quotes\"; a sound no throat made "
            "goes in *asterisks* — never the other way round." + spell)


# ── V1FEEL B1 · the per-turn directive budget ───────────────────────────────────────────────────────
# Measured on บ้านเหง่าๆ 11-10: one intimate turn stacked [MARK] + [BODY_SIGN] + [BOTH_SIDES] + [STILL_JOINED] +
# [DETAIL] + [POSITION], each saying "must be on the page THIS turn" about the same two bodies. The page obeyed and
# re-rendered the same image. Facts/events and their own creative axes are exempt (peak, forced, voice, player speech,
# carry, cut, first meeting, asleep); the body/description "lenses" share a small cap and the losers become one light
# reminder. Numbers live in data/core/directive.json — data-only, no switch.
_DIRECTIVE_TABLE = None


def directive_table() -> dict:
    global _DIRECTIVE_TABLE
    if _DIRECTIVE_TABLE is None:
        try:
            _DIRECTIVE_TABLE = json.loads((Path(__file__).resolve().parent.parent / "data" / "core" / "directive.json")
                                          .read_text(encoding="utf-8"))
        except Exception:
            _DIRECTIVE_TABLE = {"must_max": 2, "must": {}, "labels": {}}
    return _DIRECTIVE_TABLE


def _must_rank(text: str, tc=None):
    """(rank, label) when this block is a per-turn 'governs' instruction; None otherwise. rank 0 = exempt."""
    head = str(text or "")[:240]
    if "governs THIS turn" not in head:
        return None
    t = directive_table()
    for pre in sorted((t.get("must") or {}), key=len, reverse=True):
        if head.startswith(pre):
            rank = int(t["must"][pre])
            if rank == 0 and pre.startswith("[TURN_DIRECTIVE — governs THIS turn on a special state]") \
                    and getattr(tc, "_mark_hard", False):
                rank = 0
            return rank, (t.get("labels") or {}).get(pre, pre)
    if head.startswith("[TURN_DIRECTIVE — governs THIS turn: ") \
            and any(x in head for x in ("ASLEEP", "CUT-AWAY", "CUT BACK", "CARRY ON", "a first meeting")):
        return 0, "FACT"                                   # exempt event/axis directives with names filled in
    return 9, (head.split("—")[0].strip() or "DIRECTIVE")


def scene_people(tc) -> int:
    """DETAIL3 11-13 · the bodies on the page this turn, the PC included (1-4). Every lens budget in this file scales
    with it: a solo keeps the old two, a two-person scene keeps three, three keeps four, four keeps five — so
    `[BOTH_SIDES]` survives beside `[DETAIL]` instead of being dropped into `[LIGHT]` in the scenes that need it most."""
    ids = set(getattr(tc, "present_after", None) or []) | set(getattr(tc, "present", None) or [])
    ids = {a for a in ids if a}
    return max(1, min(4, 1 + len(ids)))


def _budget(out: list, tc=None) -> list:
    """Keep at most `must_max` lens instructions; the rest become one [LIGHT] reminder. Facts/events stay.
    DETAIL3 · the cap is read per scene size (`must_max_by_people`), falling back to `must_max`."""
    t = directive_table()
    by = (t.get("must_max_by_people") or {}).get(str(scene_people(tc) if tc is not None else 1))
    cap = max(0, int(by if by is not None else t.get("must_max", 2)))
    rows, lens = [], []
    for i, x in enumerate(out):
        r = _must_rank(x, tc)
        rows.append((i, x, r))
        if r and r[0] > 0:
            lens.append((r[0], i, r[1]))
    if len(lens) <= cap:
        return out
    lens.sort()
    keep = {i for _r, i, _l in lens[:cap]}
    drop = {i: lab for _r, i, lab in lens[cap:]}
    new = []
    for i, x, _r in rows:
        if i in drop:
            continue
        new.append(x)
    names = list(dict.fromkeys(drop.values()))
    if names:
        new.append("[LIGHT] (" + ", ".join(names) + " — light reminders this turn: show them only where they fit the "
                   "beat, never at the cost of what CHANGES, and never re-render the last turn's image)")
    return new


def layer_directives(tc, final_user: str, static_moved: bool = False) -> list:
    """W12 · the two asks at the point of decision (memory pulsarprime_turn_directive — a rule stated once in the core
    loses to everything the turn stacks after it). Silent when the turn has nothing for them: the voice ask only when a
    VOX cue is in THIS turn's plan; the inner-voice ask only with the box on and someone besides the PC here.

    `static_moved` (COST 11-11): the caller already put the full static text in the cached prefix (B); only the
    short pointer + the per-turn ceiling ride here, so the ask still faces the prose it governs."""
    out = []
    # anyone here at the turn's start OR end — found on the real model (10-10): the PC walked out mid-turn, [PRESENT]
    # at the end was empty, the ask went missing although the mother was in the first half of the very prose it governs
    here = set(getattr(tc, "present", None) or []) | set(tc.present_after or [])
    if inner_voice_on(tc.save) and any(a != "pc" for a in here):
        out.append(INNER_VOICE_POINTER if static_moved else INNER_VOICE_DIRECTIVE)
    pw = pc_words_directive(tc)                          # IKIGOE · the player's own quoted speech, verbatim
    if pw:
        out.append(pw)
    elif not getattr(tc, "carry_on", False):             # GENDERFEEL G2 · on /เล่นต่อ the PC answers in full — the 12-word filler cap would cut it
        pf = pc_filler_directive(tc)                     # IKIGOE · the one connective line, only when it is live now
        if pf:
            out.append(pf)
    if "NPC_VOX[" in final_user or "PC_VOX[" in final_user:
        from .. import vox as VX
        from .. import climaxdetail as CDX          # CLIMAXDETAIL2 · the taker's extra moans this climax turn
        out.append((VOICE_POINTER if static_moved else VOICE_DIRECTIVE)
                   + (VX.voice_ceiling(tc.save, CDX.moan_grant(tc)) if VX.thai(tc.save) else ""))
    out.append(sound_directive(tc))                      # MARK M4 · the turn's sound budget, every turn
    if getattr(tc, "asleep_turn", False):                # SNEAK SN5 · asleep: at the point of decision, every such turn
        out.append(ASLEEP_DIRECTIVE.replace("{pc}", tc.save.name("pc")))
    cd = cut_directive(tc)
    if cd:                                               # CUTAWAY · the camera away / back — instead of CARRY ON
        out.append(cd)
    elif getattr(tc, "carry_on", False):                 # SNEAKOUT SO4 · /เล่นต่อ
        out.append(CARRY_DIRECTIVE.replace("{pc}", tc.save.name("pc")) + carry_pc_line(tc))
    ch = change_narr(tc)                                 # V1FEEL B3 · a stalled scene: the change comes first
    if ch:
        out.append(ch)
    sd = substance_directive(tc)
    if sd:
        out.append(sd)
    us = getattr(tc, "unlock_say", None) or []
    if us:                                               # V1FEEL M3 · a long narrate line, at its cadence
        out.append("[UNLOCK_SAY] (a state that is on — let these words colour the scene once, lightly, never a block): "
                   + " · ".join(us))
    cl = closing_narr(tc)                                # V1FEEL A2 · the act is ending / over — no new thrust
    if cl:
        out.append(cl)
    cn = condom_narr(tc)                                 # VOICEFIX · the condom the body really wears
    if cn:
        out.append(cn)
    cs = climax_sound_line(tc)                           # VOICEFIX · *พรวด* is the male release, on the page
    if cs:
        out.append(cs)
    ld = lewd_directive(tc)
    if ld:                                               # LEWD L5 · caught · found · heard · a covert act here
        out.append(ld)
    from .. import intim as _IN                          # CARDSTANDARD C2 · K8: the drive rides on the card with the mature
    drivers = _drivers(tc) if _IN.mature(tc.save) else []   # layer off, but the turn directives that push it stay mature-only
    plan = getattr(tc, "plan", None) or {}
    tone = plan.get("tone") or {}
    hot = bool(getattr(tc, "intim_out", None)) or tone.get("mode") in ("erotic", "romantic") or tone.get("sub") in ("erotic", "romantic")
    if FORM_TAG in final_user or (hot and drivers):      # W13 · a body in [INTIMATE] (hot only) · W18: or an appetite in a hot scene
        out.append(BODY_DIRECTIVE)
    elif drivers:                                        # W18 · an ordinary scene: the appetite shows as behaviour
        out.append(DRIVE_DIRECTIVE)
    for f in getattr(tc, "first_sight", None) or []:     # 10-13 SIZE · the first meeting is this turn's beat
        d = first_sight_directive(tc.save, f)
        try:                                             # 10-13 HEFT · and what it weighs
            from .. import heft as HF
            hv = HF.parts(tc.save, f["owner"])
        except Exception:
            hv = []
        out.append(d + (" Its weight shows too: " + " · ".join(hv) + "." if hv else ""))
    fd = fit_directive(tc)
    if fd:                                               # 10-16 FIT · the size in use, every turn it strains someone
        out.append(fd)
    if getattr(tc, "plan", None) is not None and intimate_now(tc):
        out.append(pose_anchor(tc, tc.plan))             # FB7 · every posture on the page + the intimate length
    cr = cum_run_directive(tc)
    if cr:                                               # CUMFX · a release still going from an earlier turn
        out.append(cr)
    dd = dress_directive(tc)
    if dd:                                               # 10-18 WARDROBE · clothes new to the reader this turn
        out.append(dd)
    due = getattr(tc, "frames_due", None)
    if due is None:                                      # SIZEFRAME · no cadence state (old callers): every frame this turn
        due = getattr(tc, "frames", None) or []
    if due:                                              # SIZEFRAME · the size difference, at its cadence
        out.append(frame_directive(tc.save, due, static_moved=static_moved))
    mrows = _marks_here(tc)
    tc._mark_hard = any(bool(d.get("hard")) for _a, _m, d, _r, _x in mrows)
    fresh = [a for a, _m, d, rec, act in mrows
             if (d.get("role") or "lens") != "state" and (act or (d.get("hard") and rec.get("remind")))]
    if fresh:                                            # MARK · a special state comes on: at the point of decision
        out.append(MARK_DIRECTIVE.replace("{who}", ", ".join(dict.fromkeys(tc.save.name(a) for a in fresh))))
    peaked = [a for o in getattr(tc, "intim_out", None) or [] for a in o.get("peaked") or []]
    if peaked:                                           # W22 · v1 PC_PEAK/NPC_PEAK: the climax at the point of decision
        d = PEAK_DIRECTIVE.replace("{who}", ", ".join(dict.fromkeys(tc.save.name(a) for a in peaked)))
        from .. import intim as IN
        styles = [(a, IN.peak_style(IN.body(tc.save.db, a))) for a in dict.fromkeys(peaked)]
        styles = [(a, w) for a, w in styles if w]
        if styles:                                       # 10-13 PEAKSTYLE ก · the author's words, per person, this turn
            d += (" HOW each body comes is the author's, set on purpose — when the scene reaches it, show it as image, "
                  "sound and sensation (never a number read out): " + " · ".join(f"{tc.save.name(a)}: «{w}»" for a, w in styles)
                  + ". If the scene reaches it, it is a fact of this person.")
        again = {a: n for o in getattr(tc, "intim_out", None) or [] for a, n in (o.get("chain") or {}).items() if int(n) >= 2}
        if again:                                        # PACE · ไม่รู้จบ — a repeat climax is a new one, never a replay
            d += (" It is not the first in this run (" + ", ".join(f"{tc.save.name(a)}: #{n}" for a, n in again.items()) +
                  "): a body already past one goes faster and further — write what is different this time, never the last one again"
                  + (" (the same way of coming, stronger: more, harder, longer, less held back)" if styles else "") + ".")
        out.append(d)
    return _budget(out, tc)                              # V1FEEL B1 · lens directives share a cap


def offered_line(tc) -> str:
    from .. import tidings as TD
    return TD.auditor_line(tc.save, tc.turn, set(tc.present), here=tc.here)


def knows_block(tc) -> str:
    """5E.3 · what each person here has on their mind (saw · heard · rumor, how sure) — the Auditor plays what they
    know and nothing else; a `tell` label passes a fact on (the PC hears news only this way)."""
    from .. import knows as KN
    pc_known = set(KN.lines(tc.save.db, "pc"))
    rows = [KN.words(tc.save, a, tc.now_min, pc_known=pc_known) for a in tc.present if a in tc.save.actors]
    rows = [r for r in rows if r]
    return ("[KNOWS] (what each person here knows — they can tell only these; ids for tell)\n" + "\n".join(rows)) if rows else ""


NARR_WOUNDS = 5          # ร่างตัวเลข A: the Narrator sees 5 wounds one by one, the rest in one line
MIND_BODY = {"ใกล้แตก": "มือสั่น ใจเต้นแรง หายใจไม่ทั่วท้อง", "แตกสลาย": "ตัวสั่นควบคุมไม่ได้ หายใจติดขัด",
             "เครียดหนัก": "ไหล่เกร็ง นอนไม่ค่อยหลับ", "ตึงเครียด": "กรามเกร็ง"}


def body_block(tc, ids, *, truth: bool, now: int) -> str:
    """[BODY] — the Auditor (truth) sees every wound with its id and what is hidden; the Narrator sees the
    known ones as words (5, then one line), what a hidden one FEELS like, and what the body can't do.
    Sent as fact with its status: data alone is only half the way (turn_directive lesson)."""
    from .. import body as BODY
    from ..bodies import rules
    from ..values import band_of
    save, rows = tc.save, []
    for a in ids:
        bd = BODY.load(save.db, a)
        pain = BODY.pain(bd["wounds"], now)
        caps = BODY.cap_words(BODY.caps(bd["wounds"], bd["lost"], now))
        ws = sorted(bd["wounds"], key=lambda w: (BODY.SEV_ORDER.get(w["sev"], 9), w["id"]))
        bits = []
        pw = band_of(rules().view("human")["body.pain"], pain)
        if pw:
            bits.append(pw)
        if caps:
            bits.append("ทำได้: " + ", ".join(caps))
        if truth:
            bits += [f"{w['id']} {BODY.words(w, now)}" + ("" if w.get("known") else " [ยังไม่มีใครรู้]") for w in ws]
        else:
            if a != "pc":                                # 5A.3 · a wound under someone's clothes is not seen
                cov = covered_parts(save, a)
                ws = [w for w in ws if (w.get("stump_of") or w["part"]) not in cov]
            shown = [BODY.words(w, now, truth=False) for w in ws]
            bits += shown[:NARR_WOUNDS] + ([f"และแผลเล็กอีก {len(shown) - NARR_WOUNDS} แผล"] if len(shown) > NARR_WOUNDS else [])
        if a == "pc":
            m = (tc.words_after if not truth else tc.words).get("pc") or []
            mw = next((w for lab, w in m if lab == "สภาพจิต"), "")
            if mw:
                bits.append(("สภาพจิต " + mw) if truth else ("อาการ: " + MIND_BODY.get(mw, mw)))
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    if not rows:
        return ""
    head = "[BODY] (fact — the prose may not contradict it)" if not truth else "[BODY] (wound ids for treat/diagnose)"
    return head + " " + " || ".join(rows)


# 10-16 DRESS · v1 PC_APPEARANCE: "authoritative: honor it exactly and never re-dress or undress the PC on your own" — for
# everyone here now, not the PC alone (the save 'ไซไฟแฟนตาซี 2': เนบิวล่า's trousers were down from T1 and no file knew)
def _force_line(tc) -> str:
    """PCFORCE P1 · the Auditor's tendency instruction — "" when the campaign's mode is off (byte-identical prompts)."""
    from .. import force as FORCE
    return FORCE.tendency_line(tc.save)


def force_safe_block(tc) -> str:
    """PCFORCE P3 · the author used the safe word this turn: the scene ends now and no forced action continues."""
    if not getattr(tc, "force_safe", False):
        return ""
    return ("[SAFE_WORD] The author used the campaign's safe word. End the forced scene at once: the people in it stop "
            "and back off; there is no forced action this turn and no punishment or chase after it. Write the stop "
            "plainly and leave the scene open for ordinary play.")


def force_block(tc) -> str:
    """PCFORCE P2 · the Narrator's rights inside a forced-PC scene: the body, never the player's words/choices."""
    if not getattr(tc, "force_scene", False):
        return ""
    return ("[FORCE] This turn is the campaign's forced-PC scene. You may show the PC's body being held, positioned, "
            "moved or used, and involuntary physical responses (breath, trembling, physical arousal), as the beats show. "
            "You must NOT write the PC's words, thoughts, feelings-as-decisions, consent or choices — those belong to "
            "the player. Do not go past the aim of the beats. A safe word ends the scene at once.")


def dress_block(tc, ids, view: str) -> str:
    from .. import dress as DR
    ids = list(dict.fromkeys(a for a in ids if a == "pc" or a in tc.save.actors))
    if view == "auditor":
        head = ("[DRESS] (fact — what each person wears NOW; it changes only through a dress label: a beat that takes "
                "something off, opens it or puts it back on carries one)")
    else:
        head = ("[DRESS] (ข้อเท็จจริงหลังเทิร์นนี้ — เขียนเสื้อผ้าตามนี้เท่านั้น ห้ามแต่งตัวหรือถอดให้ใครเอง "
                "ชิ้นที่ `ถอดแล้ว` = ไม่มีอยู่บนตัว — ห้ามบรรยายว่าถูกถอดอีก และห้ามเขียนว่ายังสวมอยู่ · "
                "ชิ้นที่ `เปิด/เลื่อนอยู่` = ยังสวมอยู่แต่ถูกถก/เปิดทาง — เขียนตามนั้นตลอดฉาก ห้ามปิดหรือใส่กลับเองจนกว่าจะมี label)")
    from .. import wardrobe as WD                       # 10-18 WARDROBE · which clothes, before what of them is on
    now = tc.now_after if view != "auditor" else tc.now_min
    if view == "auditor":
        outfit = lambda a: WD.words(tc.save, a, now) + (lambda m: f" [ตู้: {m}]" if m else "")(WD.menu(tc.save.db, a))
    else:
        outfit = lambda a: WD.words(tc.save, a, now)
    txt = DR.block(tc.save.db, ids, tc.save.name, head=head, outfit=outfit)
    if view != "auditor" and txt:
        extra = [x for x in (dress_open_line(tc, ids), dress_off_line(tc, ids)) if x]
        if extra:
            txt += "\n" + "\n".join(extra)
    return txt


def dress_open_line(tc, ids) -> str:
    """DRESS2 · what is pulled aside/up RIGHT NOW — still on the body, and the page must keep it that way until a label
    closes it (วัฒน์ 12-14: "ถกขึ้นเพื่อเปิดทางไปฉากอื่น" was forgotten between scenes)."""
    from .. import dress as DR
    rows = []
    for a in ids:
        d = DR.load(tc.save.db, a)
        op = [DR.SLOT_TH[s] for s, v in (d.get("slots") or {}).items() if v == "open"]
        if not op:
            continue
        t = int(d.get("turn") or 0)
        rows.append(f"{tc.save.name(a)}: " + ", ".join(op) + (f" (ตั้งแต่ T{t})" if t else ""))
    return (("[DRESS_OPEN] ยังสวมอยู่แต่เปิด/ถกไว้: " + " · ".join(rows)
             + " — เขียนตามนี้จนกว่าจะมี label ปิด (to:on) หรือถอด (to:off)") if rows else "")


def dress_off_line(tc, ids) -> str:
    """CLARITY5 C4 · what has been off since an earlier turn — the page must not undress it a second time."""
    from .. import dress as DR
    rows = []
    for a in ids:
        d = DR.load(tc.save.db, a)
        off = [DR.SLOT_TH[s] for s, v in (d.get("slots") or {}).items() if v == "off"]
        if not off:
            continue
        t = int(d.get("turn") or 0)
        rows.append(f"{tc.save.name(a)}: " + ", ".join(off) + (f" (ตั้งแต่ T{t})" if t else ""))
    return (("[DRESS_OFF] ถอดไปแล้วตั้งแต่ก่อนเทิร์นนี้: " + " · ".join(rows)
             + " — ไม่มีอยู่บนตัว ห้ามบรรยายว่าเพิ่งถูกถอด") if rows else "")


# 10-18 WARDROBE · the author's clothes reach the page only when a directive names who and THIS turn (W27 · FIT: a broad
# rule — "describe the clothes" — is skipped). Only the turns the clothes are new to the reader: the first turn, a change,
# someone who just came in. Every other turn [DRESS] alone keeps the prose from contradicting them.
DRESS_DIRECTIVE = (
    "[TURN_DIRECTIVE — governs THIS turn on clothes]\n"
    "The clothes of {who} are new to the reader this turn: SHOW them in the prose — what [DRESS] says they wear, in one or "
    "two concrete images woven into the action (fabric · fit · what it leaves bare · how it moves on the body), never as a "
    "list. Keep to [DRESS]: nothing is added, taken off or put on that it does not say.{pc}"
)
DRESS_PC = (" For {pc} the clothes are seen as they are — the player's character is never shown choosing or changing "
            "them unless the player wrote it.")


def dress_directive(tc) -> str:
    who = [a for a in getattr(tc, "dress_show", None) or []]
    if not who:
        return ""
    pc = DRESS_PC.replace("{pc}", tc.save.name("pc")) if "pc" in who else ""
    return DRESS_DIRECTIVE.replace("{who}", ", ".join(tc.save.name(a) for a in who)).replace("{pc}", pc)


def pose_block(tc, ids) -> str:
    """10-16 DRESS ข้อ B · each person's posture at the end of the last turn they were planned in (turn.last_pos)."""
    lp = getattr(tc, "last_pos", None) or {}
    rows = [f"{tc.save.name(a)}: {lp[a][0]} (T{lp[a][1]})" for a in dict.fromkeys(ids) if a in lp]
    if not rows:
        return ""
    return ("[POSE] (where each person already is — keep it unless this turn's beats move them; a change is told as it "
            "happens, and a posture already held is never set up again, e.g. no second 'stands up from the chair') "
            + " || ".join(rows))


def covered_parts(save, aid: str) -> set:
    """The body parts this person's worn things cover (kind `covers`, else the slot's parts) — what nobody sees."""
    from .. import items as I, body as BODY
    if not I.has_box(save.db, aid):
        return set()
    led = I.ledger_for(save, 0, 0)
    wt = I.wear_table()
    out = set()
    from .. import dress as DR
    for r in led.box(aid)["rows"]:
        if not r["at"].startswith("wear:") or DR.item_off(save.db, aid, r["at"][5:]) == DR.STATE_TH["off"]:
            continue                                     # 10-16 DRESS · taken off covers nothing
        k = led.cat.get(r["k"]) or {}
        parts = list(k.get("covers") or (wt.get("slots") or {}).get(r["at"][5:], {}).get("needs_any") or [])
        regions = {BODY.parts().get(p, {}).get("region") for p in parts}
        out |= set(parts) | {d for p in parts for d in BODY.descendants(p) if BODY.parts().get(d, {}).get("region") in regions}
    return out


def event_line(tc, e) -> str:
    if e.get("text"):
        return e["text"]
    who = tc.save.name(e.get("who"))
    if e.get("label") == "healed":
        from .. import body as BODY
        return f"{who}: แผล{BODY.parts().get(e.get('part'), {}).get('th', '')}หายแล้ว"
    if e.get("label") in ("infected", "infection_worse"):
        return f"{who}: แผล {e.get('wound')} ติดเชื้อขั้น {e.get('stage')}"
    return f"{who}: {e.get('label')}"


def repair_note(tc, away) -> str:
    """The one corrective retry (turn.s3_auditor): say exactly what the machine could not place."""
    from .. import away as AW, brain as BR
    save = tc.save
    gone = [a for a in away if AW.until(save.db, a, tc.now_min)]
    rest = [a for a in away if a not in gone]
    out = []
    if rest:
        who = ", ".join(f"{a}={save.name(a)}@{save.where(a) or '?'}" for a in rest)
        out.append(f"[FIX] Your cast has {who}, who is not in the scene ({tc.here}). Choose ONE and answer the whole "
                   "corrected JSON: an enter label (only if listed in ELIGIBLE), OR — when the story already has the PC with "
                   "them and the game's [HERE] is what is wrong — pc_at = the place they are at (the engine moves the PC there; "
                   "write it in the beats), OR drop them from cast AND from the beats.")
    for a in gone:                                       # 10-20 AWAY · out on an errand: no enter can bring them back yet
        u = AW.until(save.db, a, tc.now_min)
        out.append(f"[FIX] Your plan has {a}={save.name(a)} back in the scene, but they are away "
                   f"({BR.state(save.db, a).get('away_for') or 'an errand'} @{save.where(a) or '?'}) and cannot be back before "
                   f"{u // 60 % 24:02d}:{u % 60:02d}. Answer the whole corrected JSON: keep them OUT of the cast and of the "
                   "beats (a sound from where they are, or the PC wondering about them, is fine), OR a move label taking the "
                   "PC to them.")
    return "\n".join(out)


def intimacy_note(tc, who) -> str:
    """The one corrective retry for the mature layer (turn.s3_auditor): a romantic moment, no sex label."""
    from .. import intim as IN
    save = tc.save
    acts = " · ".join(f"{k}={v['th']}" for k, v in IN.table()["acts"].items() if k != "about")
    return ("[FIX] This turn reads as a romantic/intimate moment between the PC and " + ", ".join(f"{a}={save.name(a)}" for a in who) +
            " but your plan has no sex label. Flirting, teasing with intent, a kiss, a caress — each IS one, with the act "
            f"from the list ({acts}) and the partner's consent; a willing partner is never refused for the "
            "ladder — label what actually happened, the engine decides whether the stage climbs. If nothing intimate "
            "happens this turn, keep the plan as it was. Answer the whole corrected JSON.")


def solo_note(tc, ids) -> str:
    """CLIMAX C5 · the one corrective retry when a giver touches herself too and no solo label says so."""
    rows = ", ".join(f"{a}={tc.save.name(a)}" for a in ids)
    return ("[FIX] " + rows + " gives to someone in your plan and the scene says they touch themselves at the same time — "
            "but there is no solo label for them. If their own hand is on their own body this turn, add "
            '{"t":"sex","who":"<id>","with":"<id>","act":"solo",...} (who = with = them) beside the label already there; '
            "if not, keep the plan as it was. Answer the whole corrected JSON.")


def trigger_note(tc, trig) -> str:
    """PACE · the one corrective retry when the player's line meets a trigger on someone's card with no label for it."""
    from .. import intim as IN
    save, L = tc.save, IN.table()["triggers"]["list"]
    rows = ", ".join(f"{a}={save.name(a)}: {i} ({L[i]['th']})" for a, i in trig)
    return ("[FIX] The player's line is a moment on a card's ขึ้นเมื่อ/ดับเมื่อ — " + rows + " — but no arouse/sex label in your plan "
            "carries that cause. If it really happens to them this turn, send arouse for them (spark or rise, as the moment "
            "gives) with cause=<that id>, or add cause to the sex label that is already there; the machine does the speed"
            + (" (seduced: by = the one seducing them)" if any(i == "seduced" for _a, i in trig) else "") + ". "
            "If it does not happen to them, keep the plan as it was. Answer the whole corrected JSON.")


def errand_note(tc, errand) -> str:
    """10-20 AWAY · the one corrective retry for an errand with no exit label (turn.errand_unlabelled)."""
    save = tc.save
    rows = [f"{a}={save.name(a)} ({what}" + (f" → {room}={save.place_name(room)}" if room else "") + f", ≈{mins} min)"
            for a, what, mins, room in errand]
    return ("[FIX] Your plan sends " + ", ".join(rows) + " out of this room on an errand with no exit label. An errand takes "
            "real time — longer than this turn — so they cannot go and come back (or hand the thing over) in the same turn. "
            "If they go: add {\"t\":\"exit\",\"who\":\"<id>\",\"to\":\"<place id>\",\"for\":\"<what for>\",\"min\":<minutes>} and let the "
            "beats END with them still gone. If the thing is right here in this room (no leaving), rewrite the line so they "
            "do not leave. Answer the whole corrected JSON.")


def next_note(tc, ids) -> str:
    """STABLE 2 · the one repair when someone leaves in the plan with no cast `next` (turn.next_unlabelled)."""
    who = ", ".join(f"{a}={tc.save.name(a)}" for a in ids)
    return (f"[FIX] Your plan has {who} leaving the scene (or going to bed) but no cast next. If they SAY or plainly show what "
            "they go off to do (to bed, back to work, a bath, an errand to a named place), add next {\"act\":\"sleep|work|eat|leisure|"
            "home|errand\",\"at\":\"<place id>\"} on their cast line — the engine keeps them to it over their daily schedule. If "
            "nothing was said about it, answer the same plan. Answer the whole JSON.")


def need_note(tc, hits) -> str:
    """NEEDFIX (2026-11-07) · the one repair when the player's line says the PC does a body act and the plan has no
    `need` label for it (turn.need_unlabelled). The words only ask — the planner decides whether it really happened."""
    from ..bodies import event_links
    lab = {L["id"]: (L.get("label") or L["id"]) for L in event_links("need")}
    rows = ", ".join(f"{lab.get(a) or a} (“{word}”)" for a, word in hits)
    acts = "|".join(a for a, _w in hits)
    return ("[FIX] The player's line says the PC does a body act this turn — " + rows + " — but your plan has no need "
            "label for it. The need label is the ONLY way the engine moves that body's meters. If the act really happens "
            "in this turn's beats, add {\"t\":\"need\",\"who\":\"pc\",\"act\":\"" + acts + "\"} (one label per act) and let the beats "
            "show it. If the line only mentions it, plans it for later, or the act does not happen this turn, answer the "
            "same plan. Answer the whole JSON.")


def dress_note(tc, hits) -> str:
    """DRESS2 · the one repair when the beats change a garment with no `dress` label (turn.dress_unlabelled).
    The words only ask; the planner may send the label or take the change out of the beats. Direction matters:
    off = taken off · open = pulled aside/up, still ON · on = put back on. A 2-tuple old hit means off."""
    rows = []
    from .. import dress as DR
    for h in hits:
        a, w = h[0], h[1]
        d = h[2] if len(h) > 2 else "off"
        verb = {"off": "takes it off", "open": "pulls it aside or up (still on)", "on": "puts it back on"}.get(d, "changes it")
        note = ""
        names = DR.slots_named(w)
        if names:
            try:
                slots = DR.load(tc.save.db, a)["slots"]
                if all(slots.get(s) in ("off", "none") for s in names) and d in ("off", "open"):
                    note = " · [DRESS] already shows it OFF — take this out of the beats, do not undress it again"
            except Exception:
                pass
        rows.append(f"{tc.save.name(a)} ({w} — {verb}){note}")
    return ("[FIX] The beats change someone's clothes but the plan carries no `dress` label: " + "; ".join(rows) +
            ". The state only moves through the label: send {\"t\":\"dress\",\"who\":\"<id>\",\"part\":\"head|top|"
            "top_under|bottom|bottom_under|feet|all\",\"to\":\"off|open|on\"} with the DIRECTION the beats show — "
            "open = pulled aside/up and still on · off = taken off · on = put back on — or take the change out of the "
            "beats. Never undress a part that [DRESS] already shows off. Answer the whole JSON.")


def putdown_note(tc, hits) -> str:
    """CLARITY5 C3 · the one repair when the beats put a held thing down with no `item` label (turn.putdown_unlabelled).
    The words only ask; the planner may send the label or take the putting-down out of the beats."""
    rows = ", ".join(f"{tc.save.name(a)} holds {nm} (id {what}, {'put down' if mode == 'drop' else 'put away'})"
                     for a, what, mode, nm in hits)
    return ("[FIX] The beats put down or put away what someone is holding, but the plan carries no `item` label for it: "
            + rows + ". The state only moves through the label: send {\"t\":\"item\",\"op\":\"drop\",\"who\":\"<id>\","
            "\"what\":\"<id from [ITEMS]>\"} (the thing goes to this place) or {\"op\":\"unequip\"} (it goes into the "
            "bag), or take the action out of the beats. Answer the whole JSON.")


def dress_act_note(tc, hits) -> str:
    """CLARITY5 C4 · the one repair when a sex label's act needs skin while [DRESS] still has it covered.
    The words only ask; the planner may send the dress labels or take the act out of the beats."""
    from .. import dress as DR
    rows = ", ".join(f"{tc.save.name(a)} ({act}: " + ", ".join(DR.SLOT_TH[s] for s in slots) + " still worn)"
                     for a, act, slots in hits)
    return ("[FIX] An act that needs skin is planned, but [DRESS] still has it covered: " + rows + ". Clothes change only "
            "through a label: send {\"t\":\"dress\",\"who\":\"<id>\",\"part\":\"top|top_under|bottom|bottom_under|all\","
            "\"to\":\"open|off\"} for what moves THIS turn (opened or off before the act is written), or take the act out "
            "of the beats. Never undress a part [DRESS] already shows off. Answer the whole JSON.")


def pc_at_note(tc, clash: str) -> str:
    """STABLE 1b · the one repair when pc_at and the PC's move label disagree (turn.s3_auditor)."""
    save = tc.save
    to, at = (clash.split("|", 1) + [""])[:2]
    return (f"[FIX] Your move label takes the PC to {to}={save.place_name(to)} but pc_at says {at}={save.place_name(at)}. "
            "pc_at is where the PC is when THIS turn ends. Make them agree: the move's `to` and pc_at the same place, OR no "
            "move and pc_at the place the PC really stays. Answer the whole corrected JSON.")


def move_note(tc, goes) -> str:
    """The one corrective retry for a move (turn.s3_auditor): the player's line goes next door, the plan moves nobody."""
    save = tc.save
    where = ", ".join(f"{p}={save.place_name(p)}" for p in goes)
    return (f"[FIX] The player's line or your own beats take the PC to another place ({where}) but your plan has no move "
            "label — without one the game keeps the PC HERE and the story and the game drift apart. If the "
            "PC goes there THIS turn, add {\"t\":\"move\",\"who\":\"pc\",\"to\":\"<id>\"} (each companion going along: their own move to "
            "the same place) and let the beats end there. If the PC stays here (moving inside this place, or only talking "
            "about it, or the way was refused), rewrite the beats so the PC stays here. Answer the whole corrected JSON.")


def appt_note(tc, kind: str, ids: list) -> str:
    """6B · the one repair for the schedule (turn.appt_unlabelled)."""
    from .. import schedule as SCH
    cards = " · ".join(f"{i}: {(SCH.get(tc.save.db, i) or {}).get('what', '')}" for i in ids)
    if kind == "change":
        return (f"[FIX] The player changes something already on the schedule ({cards}) — add appt move (id, in) or appt cancel (id) "
                "for the card it is about, or answer the same plan if none of them is meant. Same JSON shape.")
    if kind == "done":
        return (f"[FIX] The player's line carries out something on the schedule ({cards}) — if it is really done in this turn's "
                "beats, add appt done (id); if not yet, answer the same plan. Same JSON shape.")
    return ("[FIX] The player names a time for later with someone (a promise / an appointment) — add appt new (who, what, "
            "in {n,unit}, at \"HH:MM\" if a clock time was said) so the engine keeps it, or answer the same plan if nothing "
            "was agreed. Same JSON shape.")


def power_note(tc, ids: list) -> str:
    """6E · the one repair for powers (turn.power_unlabelled)."""
    from .. import powers as P
    lst = " · ".join(f"{i}={(P.get(tc.save.db, i) or {}).get('name', i)}" for i in ids)
    return (f"[FIX] The player uses a special power ({lst} — see [POWERS]) — add a power label (who pc, id, target for a "
            "person / to for a place) instead of acting it out: the engine checks rest and cost and tells the Narrator what it "
            "shows (a warp is not a walk — no move label for it). If the power is NOT NOW in [POWERS], still send the label "
            "(the engine refuses it and says why). Same JSON shape.")


def realm_note(tc, kinds: list) -> str:
    """6D · the one repair for the law and the factions (turn.realm_unlabelled)."""
    from .. import law as LAW
    bits = []
    if "crime" in kinds:
        r = LAW.ruler_of(tc.save, tc.here)
        bits.append(f"the player's deed may break {r}'s law ([LAW]) in front of people — if the beats have them do it, add "
                    "law crime (act from [LAW], by, to) — a theft is item steal on the ok path, and if the roll FAILS and they "
                    "are caught, law crime act theft on the fail path")
    if "pay" in kinds:
        bits.append("the player pays what they owe — law pay (of = the faction) if someone of it is here to take it")
    if "favor" in kinds or "offend" in kinds:
        bits.append("the player helps / wrongs a faction's people — faction favor/offend (of, size)")
    if "event" in kinds:
        bits.append("something from [REALM EVENTS] happens in the scene — faction event (ev, of)")
    return ("[FIX] " + " · ".join(bits) + ". Add the label(s) only for what the beats really show this turn; otherwise "
            "answer the same plan. Same JSON shape.")


def things_note(verbs) -> str:
    """The one corrective retry for things (turn.s3_auditor): the player handled something, the plan moved nothing."""
    return ("[FIX] The player's line handles things (" + ", ".join(verbs[:4]) + ") but your plan has no item/trade label. "
            "Every thing eaten, drunk, bought, sold, paid, given, taken, picked up, drawn into a hand, put on or used up THIS "
            "turn needs its label, with ids from [ITEMS] (something found that is not in [ITEMS]: a new short id + new). "
            "If nothing really changes hands (the seller refuses, there is nothing there), keep it out of ev and make the "
            "beats say so plainly. Answer the whole corrected JSON.")


def call_note(tc, call: dict) -> str:
    """UNLK 9 · the one repair for a call the player asked for (turn.call_unlabelled)."""
    who = ", ".join(f"{a}={tc.save.name(a)}" for a in call["who"])
    w = f' "{call["word"]}"' if call.get("word") else ""
    return (f"[REPAIR] The player's line asks to be called{w} ({who}). Return the same plan with ONE `call` label in "
            "ev.always: {\"t\":\"call\",\"who\":\"<the one asked>\",\"to\":\"pc\",\"word\":\"<the word>\",\"accept\":"
            "\"yes|no|sometimes\"} — accept from who they are (their card, how they feel about the PC now); let the beats show it.")


def hearts_line(save) -> str:
    """GROW B · [HEARTS] the heart ids this world has (a world may add its own) with where each can go — in layer A: it
    changes only when the world's table does. The mature ones only where the layer is on."""
    from .. import rel as REL, intim as IN
    t = REL.hearts(save.db)
    rows = {k: v for k, v in (t.get("hearts") or {}).items() if IN.mature(save) or not v.get("mature")}
    if not rows:
        return ""
    start = [k for k in t.get("start") or [] if k in rows]
    return ("[HEARTS] (status label · heart) from no heart: " + " · ".join(start) + " | "
            + " · ".join(f"{k}→{'/'.join(x for x in v.get('to') or [] if x in rows) or '-'}" for k, v in rows.items())
            + " | none = end it")


def heart_note(tc, who) -> str:
    """GROW B · the one retry: the player's words speak of the pair's standing, the plan has no status label."""
    names = ", ".join(f"{a}={tc.save.name(a)}" for a in who[:3])
    return ("[REPAIR] The player's line speaks of love or a pair's standing (" + names + ") but your plan has no `status` "
            "label. If the standing changes THIS turn (a confession accepted · engaged · married · broke up), return the "
            "same plan with ONE status label in ev.always ({\"t\":\"status\",\"who\":\"<npc>\",\"to\":\"pc\",\"heart\":\"<an id "
            "from [HEARTS]>\"}) — decided from who they are and how they feel; if it does not change (refused · not yet), "
            "let the beats show that and return the plan unchanged. Answer the whole JSON.")


def names_note(who) -> str:
    """The one corrective retry for names (turn.s3_auditor): the player asked a name, the plan revealed nobody."""
    return ("[FIX] The player asks someone's name (" + ", ".join(who[:3]) + " is still nameless to the PC) but your plan "
            "has no reveal/promote label. If the name is told THIS turn: a reveal label for a person on the cards, or a promote "
            "label for an unnamed extra (a new short id + name + role). If it is not told, the beats must say so plainly — "
            "and nobody may be given a name in the beats or lines without its label. Answer the whole corrected JSON.")


def legacy_holding(save) -> str:
    """A v2 save made before phase 4 (no Actors/pc/items.json): the card's free-text money and bag, as before."""
    pc = save.actors.get("pc") or {}
    m = pc.get("money") or {}
    money = " ".join(f"{v} {k}" for k, v in m.items())
    return f"[HOLDING] {save.name('pc')}: เงิน {money or '-'} · ของ: {', '.join(pc.get('bag') or []) or '-'}"


def _ledger(tc, now):
    from .. import items as I
    return I.ledger_for(tc.save, now, tc.turn)


def items_block(tc) -> str:
    """4.10 · the Auditor (layer B): every thing the PC has with its id and the real money number; what people in
    the scene visibly hold or wear; what lies here; what a shop here sells, priced by the machine."""
    from .. import items as I
    from .. import goods as G
    save = tc.save
    if not I.has_box(save.db, "pc"):
        return legacy_holding(save) if (save.actors.get("pc") or {}).get("bag") or (save.actors.get("pc") or {}).get("money") else ""
    led = _ledger(tc, tc.now_min)
    money_id = I.economy()["money"]["id"]
    rows = []
    m = led.money("pc")
    pc_bits = [f"money={m} ({I.money_words(save.db, m)})"]
    for where, ws in (("bag", ("bag",)), ("hands", ("hand:",)), ("worn", ("wear:",))):
        got = [I.row_words(led, "pc", r, ids=True) + (f"@{r['at'][5:]}" if r["at"].startswith(("hand:", "wear:")) else "")
               for r in led.box("pc")["rows"] if r["k"] != money_id and any(r["at"].startswith(w) for w in ws)]
        pc_bits.append(f"{where}: " + (", ".join(got) or "-"))
    w, cap = led.weight("pc"), led.capacity("pc")
    if cap is not None:
        pc_bits.append(f"load {float(w):.1f}/{int(cap)} kg")
    rows.append(f"pc: " + " · ".join(pc_bits))
    for a in tc.present:
        if not I.has_box(save.db, a):
            continue
        seen = I.holding_words(led, a, ids=True)
        bits = [f"{k}: {', '.join(v)}" for k, v in seen.items()]
        if led.box(a).get("shop"):
            bits.append("sells: " + _stock(led, a, G))
        if bits:
            rows.append(f"{a}: " + " · ".join(bits))
    here = f"place:{tc.here}"
    if I.has_box(save.db, here):
        b = led.box(here)
        lying = [I.row_words(led, here, r, ids=True) for r in b["rows"] if r["at"] == "here" and r["k"] != money_id]
        bits = [f"lying here: {', '.join(lying)}"] if lying else []
        if b.get("shop"):
            bits.append("stall sells: " + _stock(led, here, G))
        if bits:
            rows.append(f"{here}: " + " · ".join(bits))
    return "[ITEMS] (ids for item/trade labels · money is the engine's number — never state a different amount)\n" + "\n".join(rows)


def _stock(led, owner, G) -> str:
    from .. import items as I
    out = []
    for r in led.box(owner)["rows"]:
        if r["at"] != "stock":
            continue
        price = G.trade_price(led, owner, "pc", r.get("i") or r["k"], 1)
        out.append(f"{I.row_words(led, owner, r, ids=True)} @{price} ({I.money_words(led.db, price)})")
    return ", ".join(out) or "-"


def skills_block(tc) -> str:
    """4.10 · 13.2 · the Auditor only: the PC's skills as words + category, so a rolled act can name one."""
    from .. import skills as SK
    sheet = SK.load(tc.save.db, "pc")
    t = SK.table()
    have = " · ".join(f"{sid}={name}({cat}) {word}" for sid, name, word, cat in SK.words(sheet, tc.now_min)) or "-"
    return (f"[SKILLS] pc: {have}\n(a rolled act names act.skill = one of these ids only if it IS that skill — else a new short id + "
            f"act.new_skill{{name,cat}} · cat ∈ {'|'.join(t['cats'])})")


def holding_narr(tc) -> str:
    """4.10 · the Narrator: what is in hand and worn (the PC and people here) every turn, said as fact WITH its
    negative ("no weapon"), the bag only for things a label touched this turn, money only when it changed hands."""
    from .. import items as I
    save = tc.save
    if not I.has_box(save.db, "pc"):
        return legacy_holding(save)
    led = _ledger(tc, tc.now_after)
    rows = []
    for a in scene_ids(tc, [x for x in tc.present_after if I.has_box(save.db, x)]):   # CUTAWAY · the PC off-page
        seen = I.holding_words(led, a, ids=False)
        bits = [f"{k}: {', '.join(v)}" for k, v in seen.items()]
        if not [r for r in led.box(a)["rows"] if r["at"].startswith("hand:")]:
            bits.append("มือว่าง")           # CLARITY5 C3 · every body here, not only the PC — the page may not invent
        if a == "pc":
            armed = [r for r in led.box(a)["rows"] if r["at"].startswith(("hand:", "wear:"))
                     and (led.cat.get(r["k"]) or {}).get("cat") == "weapon"]
            if not armed:
                bits.append("ไม่มีอาวุธติดตัว")
            used = [w for o, w in tc.shown if o == a and any(r["at"] == "bag" and (r.get("i") == w or r["k"] == w)
                                                             for r in led.box(a)["rows"])]
            if used:
                bits.append("หยิบจากกระเป๋าในเทิร์นนี้: " + ", ".join(dict.fromkeys(led.name(w, a) for w in used)))
            # 4-i run b T40 "count the money left": nothing was paid, so no money line — and the Narrator counted
            # out "1 silver 8 copper" of its own (the purse held 11 silver 8 copper). The player's line naming money
            # is enough to say it.
            if tc.money_shown or any(w in tc.player_input.lower() for w in I.economy().get("money_words") or []):
                bits.append(f"เงินที่เหลือ {I.money_words(save.db, led.money(a))}")
        if bits:
            rows.append(f"{save.name(a)}: " + " · ".join(bits))
    return "[HOLDING] (fact — nobody holds, wears, uses or pays with anything else) " + " || ".join(rows) if rows else ""


def looks_now(tc) -> str:
    """5A.2 · C: what changes with who stands together — height against each other ('a head taller than…')."""
    from .. import looks as LK
    cmp_ = LK.compare(tc.save, scene_ids(tc, tc.present_after))        # CUTAWAY · the PC off-page
    return ("[LOOKS NOW] " + " · ".join(cmp_)) if cmp_ else ""


def outcome_line(tc) -> str:
    """4.6 · 13.2 · the Narrator gets the result and the manner — never the skill's name or number."""
    r = tc.roll
    if not r:
        return ""
    from .. import skills as SK
    return f"[OUTCOME] {SK.table()['grade_th'][r['grade']]} · ท่าทาง: {r['manner']}"


# ── Narrator ────────────────────────────────────────────────────────────────────────────────────
DIRECTIVES = {
    "none": "",
    "short": "[TURN_DIRECTIVE] Reach [GOAL] within [TRUE THIS TURN] and stop at [END].",
    "short_forbid": "[TURN_DIRECTIVE] Reach [GOAL] within [TRUE THIS TURN] and stop at [END]. {forbid}",
    # 5B A/B (plan 5B: "[TURN_DIRECTIVE] คำลงท้ายตามการ์ด ห้ามเดาจากร่าง — A/B ก่อนเปิด")
    "speech": "[TURN_DIRECTIVE] Every spoken line uses exactly the self-word, ending and call-word on that speaker's card "
              "(the `speech:` line) — never the ones a body's sex would suggest.",
}


def climate_bit(save, pid, t_min) -> str:
    """V1IN B5 · the season and, outdoors, the day's weather · WEATHERPLACE 12-07: per-place sky, never empty (unknown = a line that says so)."""
    from .. import climate as CL
    try:
        s = CL.line(save, pid, t_min)
    except Exception:
        return ""
    return f" · {s}" if s else ""


def spine_of(tc, who) -> tuple:
    return (getattr(tc, "spine", None) or {}).get(who) or ("", "")


def narrator_messages(tc, history_msgs: list) -> tuple:
    save = tc.save
    seen = [a for a in tc.cast_seen if a in save.actors]
    cast = [c.get("id") for c in tc.plan["cast"] if c.get("id")]
    cards, extras = TI.crowd(save, list(tc.present_after), keep=cast)          # 5.10 · background extras: one line
    ros = TI.roster(save, here_ids=cast + cards, seen=seen)
    day0 = (tc.now_after // 1440) * 1440               # hair grows by days: the words change at most once a day
    from .. import vox as _VXH                       # SNDUNIT 12-21 · units/debris in past prose carried by recap / recall / gap (see _snd)
    from ..soundgate import sound_gate as _sg
    _thai = _VXH.thai(save)

    def _snd(x):                                     # cap 99 = keep every sound, only normalise `-*W* -*` → *W* and sweep debris; deterministic
        return _sg(x, 99)[0] if (_thai and isinstance(x, str) and x) else x
    A = "\n".join(x for x in [narrator_core(save), world_block(save), "[PEOPLE]\n" + "\n".join(card(save, a, "narrator", day0, tc.now_after, live=False) for a in ["pc"] + ros["A"]),
                              _snd(recap_block(tc, "narrator")),         # PLAYAID R · frozen recap (PC-witnessed only)
                              spine_of(tc, "narrator")[0]] if x)          # V1IN A5 · last in A: moves once a chapter
    tail_recall = tc.layout == "anchored"          # 2.6.4 A/B — see V2Host.history_messages
    here_cards = ("[PEOPLE HERE]\n" + "\n".join(card(save, a, "narrator", day0, tc.now_after, live=False) for a in ros["B"])) if ros["B"] else ""
    if extras:
        here_cards += ("\n" if here_cards else "") + "[ALSO HERE] (background — no lines this turn) " + ", ".join(short(save, a) for a in extras)
    C = plan_text(tc)                              # COST 11-11 · built first: the VOX flag below reads it
    _live = live_card_block(save, ["pc"] + ros["A"] + ros["B"], "narrator", day0, tc.now_after)   # COST2 · the tail
    if _live:
        C += "\n" + _live
    _face = face_block(save, list(dict.fromkeys(list(getattr(tc, "present", None) or []) + list(tc.present_after or []))),
                       tc.now_min)                     # CARDSTANDARD C2 · the face toward whom they are with (both cores)
    if _face:
        C += "\n" + _face
    # COST 11-11 · the two long STATIC asks ride in the cached scene prefix (B) when MOVE_STATIC; the pointer and the
    # per-turn ceiling stay at the decision point (layer_directives(static_moved=...)). Content is unchanged — the same
    # bytes reach the model, only their position moves out of the every-turn-miss tail.
    _here = set(getattr(tc, "present", None) or []) | set(tc.present_after or [])
    _static = ""
    if MOVE_STATIC:
        if inner_voice_on(save) and any(a != "pc" for a in _here):
            _static += INNER_VOICE_DIRECTIVE + "\n"
        if "NPC_VOX[" in C or "PC_VOX[" in C:
            _static += VOICE_DIRECTIVE + "\n"
        from .. import bodyscale as BSCALE             # SIZEFRAME · the rules stay in the cached prefix, facts stay per-turn
        _static += BSCALE.BODY_SCALE_RULES + "\n"
    B = "\n".join(x for x in (place_card(save, tc.here_after, "narrator"), _g5b_facts(save, tc.here_after, "narrator"), getattr(tc, "lore_text", ""), here_cards,
                              _static,
                              locked_details(save, ["pc"] + cards), gen_block(save, cards),   # NPCGEN N3
                              "" if tail_recall else _snd(tc.recall_text), rel_block(save, tc.present_after, tc.now_after, "narrator")) if x)
    from .. import reveal as RV                       # 5A.3 · no stranger's real name reaches the Narrator in any message
    strange = RV.strangers(save)
    A, B, C = (RV.mask(save, x, strange) for x in (A, B, C))
    # 10-14 NAME · only the card (A) keeps the full name; everything after it carries the prose name — the narrator's own
    # past prose and the recall too (they echoed "เรนะ วาร์คเนอร์" back each turn) · same text → same transform → cache holds
    B, C = RV.shorten(save, B, strange), RV.shorten(save, C, strange)
    # HISTSOUND 12-21 · the Narrator imitates its own last turns: strip transcribed sounds from the PAST narrator prose in the copy
    # that is SENT (keep ≤1 per message, dash forms → *word*). Saved data / logs / screen are never touched.
    if _thai:
        _cl = []
        for m in history_msgs:
            if m.get("role") == "assistant" and isinstance(m.get("content"), str):
                m = dict(m, content=_sg(m["content"], 1)[0])
            _cl.append(m)
        history_msgs = _cl
    history_msgs = [dict(m, content=RV.shorten(save, RV.mask(save, m["content"], strange), strange)) for m in history_msgs]
    # SNDUNIT 12-21 · the recap / recall / gap blocks carry past prose too (`-*WORD* -*` inside): normalise units + sweep debris, keep every sound
    # (cap 99). Deterministic — same input, same output — so the cached prefix is unaffected.
    msgs = [{"role": "system", "content": A}, {"role": "system", "content": B}] + history_msgs
    gap = _snd(spine_of(tc, "narrator")[1])
    if gap:                                           # V1IN A5 · the turns between the last chapter and the prose
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, gap, strange), strange)})
    if tail_recall and tc.recall_text:
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, _snd(tc.recall_text), strange), strange)})
    ai_r = getattr(tc, "ai_recall_text", "") or ""     # PLAYAID R · detail the Auditor asked the engine to recall
    if ai_r:
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, "[RECALLED]\n" + _snd(ai_r), strange), strange)})
    d = DIRECTIVES.get(tc.directive or "none", "")
    if d:
        msgs.append({"role": "system", "content": RV.mask(save, d.replace("{forbid}", tc.forbid_line), strange)})
    for x in layer_directives(tc, C, static_moved=MOVE_STATIC):   # W12 · pointer + per-turn asks at the decision point
        msgs.append({"role": "system", "content": RV.mask(save, x, strange)})   # FB9 F3 · [BODY_SCALE] now every close turn: a stranger's name never leaks here either
        d += x
    worn = getattr(tc, "worn_text", "") or ""         # W15 · v1's [WORN_PHRASING]: the narrator's own reused lines
    if worn:
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, worn, strange), strange)})
        d += worn
    wk = worn_waks_block(getattr(tc, "worn_waks", None) or [])
    if wk:                                            # วรรค guard (10-12) — the short phrases [WORN_PHRASING] cannot see
        msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, wk, strange), strange)})
        d += wk
    for x in (getattr(tc, "hearsay_line", "") or "", getattr(tc, "changed_line", "") or ""):   # LIVINGWORLD W3 · [HEARSAY] [CHANGED] — the very tail, after every cached part
        if x:
            msgs.append({"role": "system", "content": RV.shorten(save, RV.mask(save, x, strange), strange)})
            d += x
    msgs.append({"role": "user", "content": C})
    return msgs, {"A": len(A), "B": len(B), "hist": sum(len(m["content"]) for m in history_msgs),
                  "R": len(tc.recall_text) if tail_recall else 0, "D": len(d), "C": len(C)}


def worn_waks_block(ws: list) -> str:
    """วรรค guard · the phrases (between spaces) this narrator wrote in 2 of its last 4 turns. ROOM tier, like
    [WORN_PHRASING] (a hard NEVER on wording leaked 13/30 there): the fact stays, the words go."""
    if not ws:
        return ""
    return ("[WORN_WAK] These phrases are yours, written in at least 2 of your last 4 turns: " + " · ".join(f"“{w}”" for w in ws) +
            " — the reader already has them. What is still true (a posture held, a sound still going, the room) stays true "
            "WITHOUT being written again: write only what changed this turn, or bring it back through a new image, sense or "
            "angle. Never contradict it; never swap one word to keep the same line.")


def shape_line(tc) -> str:
    """6E · the PC in another shape: how they look now, and who here sees a stranger (knowledge decides, 14.2)."""
    from .. import powers as P
    f, fd = P.form_of(tc.save.db, "pc")
    if not f:
        return ""
    s = P.strangers_to(tc.save, "pc", tc.present_after)
    return (f"[SHAPE] {tc.save.name('pc')}อยู่ในร่าง: {fd.get('looks', f)}"
            + (f" — {', '.join(tc.save.name(a) for a in s)} เห็นเป็นคนแปลกหน้า ไม่รู้ว่าเป็นเขา (ห้ามให้เรียกชื่อหรือปฏิบัติแบบคนรู้จัก)" if s else ""))


def crowd_role(tc, role) -> str:
    """6D.4 · a cast role "crowd:s3" = that slot's person as the machine drew them (the same face as last time)."""
    r = str(role or "")
    if r.startswith("crowd:"):
        c = next((x for x in getattr(tc, "crowd", None) or [] if x["slot"] == r[6:]), None)
        if c:
            return c["th"] + (f", {c['look']}" if c["look"] else "")
    return r


def intimate_now(tc) -> bool:
    """FB7 12-05 · this turn is an intimate one (an act ran, a pose was set, or two bodies are still joined)."""
    if getattr(tc, "intim_out", None) or getattr(tc, "pose_out", None):
        return True
    try:
        from .. import joined as JD
        return any(JD.get(tc.save, a) for a in ["pc"] + list(getattr(tc, "present_after", None) or []))
    except Exception:
        return False


POSE_ANCHOR = ("[TURN_DIRECTIVE — governs THIS turn on posture] ฉากใกล้ชิด: ผู้อ่านต้องรู้ทุกเทิร์นว่าแต่ละคนอยู่ท่าไหน · "
               "เขียนท่าของทุกคนในฉากให้เห็นบนหน้าอย่างน้อยคนละหนึ่งประโยค: ยืน/นั่ง/คุกเข่า/นอน/คร่อม · หันหน้าไปทางไหน · "
               "ใครอยู่สูงกว่า · ส่วนไหนของใครแนบหรืออยู่ตรงไหนของอีกคน (มือ ปาก สะโพก ขา) · ท่าเดิม = บอกสั้นๆ ด้วยภาพใหม่ "
               "ห้ามลอกประโยคเดิม · เปลี่ยนท่า = เขียนการขยับทีละจังหวะว่าใครพาใครไปอยู่ท่าไหน · ห้ามใส่ตัวเลข · "
               "ความยาวเทิร์นนี้ราว 1,500–2,000 ตัวอักษร ส่วนที่เพิ่มให้ร่างกาย (ท่า ส่วนไหนทำอะไร ขนาดและความลึกทำอะไรกับร่างที่รับ "
               "อาการที่ห้ามไม่ได้) ไม่ใช่ห้อง ไม่ใช่สรุป")
# FB7 live 12-05: in plan_text the anchor was obeyed 3/6 turns (pose named) and the turns stayed 915–1,412 chars —
# moved to the per-turn directive layer (exempt from the lens cap), where the size directive is obeyed every turn


def pose_anchor(tc, plan) -> str:
    """FB7 · the postures of this turn as one line the Narrator must put on the page (the PC's from plan.pc_pos too —
    it is often not a cast row)."""
    save = tc.save
    rows = []
    seen = set()
    for c in plan.get("cast") or []:
        if c.get("id") and c.get("pos"):
            rows.append(f"{save.name(c['id'])}: {c['pos']}")
            seen.add(c["id"])
    if "pc" not in seen and str(plan.get("pc_pos") or "").strip():
        rows.append(f"{save.name('pc')}: {plan['pc_pos']}")
    return POSE_ANCHOR + (" · ท่าตอนนี้ — " + " || ".join(rows) if rows else "")


def plan_text(tc) -> str:
    """The Narrator's frame: facts + goal + boundaries. The Auditor's beats/cast do/say are NOT sent — the
    Narrator chooses the how. (2026-11-14 fact+frame cut; see docs/reports/constraint_audit_2026-11-14.)"""
    save, plan = tc.save, tc.plan
    signs = sign_plan(tc)                                    # BODYSIGN · a fact of this turn
    sign_chg = [f"ร่างกายของ{save.name(a)}: {(c.get('words') or [''])[0]}"
                for a, c in (signs or {}).items() if c.get("words")]
    changes = list(tc.change_lines) + sign_chg + list(getattr(tc, "refused", None) or []) \
              + [line for _k, line, _w in (getattr(tc, "forced", None) or []) if line]
    goal = str((plan.get("act") or {}).get("intent") or "").strip() or tc.player_input
    chars = []
    close = intimate_now(tc)                               # FB7 12-05 · in an intimate scene every posture is on the page
    for c in plan.get("cast") or []:
        who = save.name(c["id"]) if c.get("id") else f"({crowd_role(tc, c.get('role'))} — ไม่มีชื่อ)"
        bits = [who]
        if c.get("pos"):                                  # วรรค guard · an unchanged posture is already on the page
            from .. import postcheck as PC_
            same = c.get("id") and PC_.same_pos(c["pos"], (getattr(tc, "prev_pos", None) or {}).get(c["id"]))
            if close:                                     # FB7 (เจ้านาย: "อ่านแล้วไม่แน่ใจว่ากำลังอยู่ท่าไหน") — DeepSeek
                bits.append(("ท่า (เดิม — บอกซ้ำสั้นๆ ด้วยคำใหม่): " if same else "ท่า: ") + str(c["pos"]))   # 12/15 turns no pose
            else:
                bits.append(("อยู่ (ท่าเดิมจากเทิร์นก่อน — ผู้อ่านรู้แล้ว ไม่ต้องบรรยายซ้ำ): " if same else "อยู่: ") + str(c["pos"]))
        if c.get("emo"):                                 # 5C.3 · the catalog's words, not the ids
            from .. import emo as EMO
            bits.append("อารมณ์: " + "·".join(EMO.word(k, l) for k, l in EMO.parse(c["emo"])[0]))
        # how this person talks — a fact, not a planned line (the old [CAST] style_th rode on the say item)
        if c.get("id"):
            try:
                from .. import speech as SPEECH
                st = SPEECH.style(save, c["id"], "pc", c.get("emo"), tc.seed, tc.turn)
                w = SPEECH.style_words(save, c["id"], "pc", st) if st else ""
                if w:
                    bits.append("พูด: " + w)
            except Exception:
                pass
        chars.append(" · ".join(bits))
    must_not = [
        "ห้ามเพิ่มคนที่มีชื่อนอกจาก [PRESENT]/[CHARACTERS]",
        f"ห้ามย้ายออกจาก{save.place_name(tc.here_after)} เว้นแต่บรรทัดผู้เล่นพาออก",
        "ห้ามให้เวลาผ่านเกิน [TIME]" + (" — เวลาที่ผู้เล่นพิมพ์ยังไม่มาถึง" if getattr(tc, "skip_cut", None) or getattr(tc, "skip_held", None) else ""),
        "ห้ามเปลี่ยนสถานะที่ไม่อยู่ใน [TRUE THIS TURN]",
    ]
    try:
        from .. import joined as JD
        if any(JD.get(save, a) for a in ["pc"] + list(tc.present_after or [])):
            must_not.append("ห้ามถอน/ถอดถุงเอง เว้นแต่บรรทัดผู้เล่นทำ")
    except Exception:
        pass
    try:
        from .. import depth as DP
        for a in ["pc"] + list(tc.present_after or []):
            st = DP.condom_view(save, a, True)
            if st.get("on") or st.get("used") or st.get("broken"):
                must_not.append(f"ห้ามเขียนว่าหลั่งในตัวเมื่อถุงยังอยู่ ({save.name(a)})")
                break
    except Exception:
        pass
    end = ("[END] จบเทิร์นที่จุดที่ผู้เล่นตอบได้ · ห้ามตัดสินใจแทนผู้เล่น · จบได้ทั้งการเปลี่ยนแปลง บทพูด หรือภาพ — "
           "ไม่ต้องเป็นคำถาม · จบที่ขอบเขตสมบูรณ์ ห้ามทิ้งประโยคค้างหรือเศษวรรค")
    told = getattr(tc, "told_after", None) or tc.words_after
    status = [f"{save.name(a)}: {', '.join(w for _l, w in told.get(a, []))}" for a in shown_ids(tc, after=True) if told.get(a)]
    t = plan["tone"]
    skip_note = ""
    if getattr(tc, "skip_res", None):
        try:
            from .. import skipper as SKIP
            r = tc.skip_res
            words = " " + SKIP.span_words(r["to"] - r["from"])
            asked = int((getattr(tc, "skip_plan", None) or {}).get("minutes") or 0)
            skip_note = f" · เวลาผ่านไป{words.strip()}"
            if asked and asked != r["to"] - r["from"]:
                skip_note += f" (ไม่ใช่{' ' + SKIP.span_words(asked).strip()} ที่ผู้เล่นพิมพ์)"
            st = r.get("stopped") or {}
            if st.get("why") == "card":
                skip_note += f" · หยุดที่ {st.get('what', '')}"
        except Exception:
            skip_note = ""
    pcn = save.name("pc")
    if getattr(tc, "skip_cut", None):                    # FB8 P5 · the skip stopped short for a visit (asked after the prose)
        skip_note += (f" · การข้ามเวลาหยุดก่อนเวลาที่ผู้เล่นพิมพ์ — ยังไม่ถึงเวลานั้น · {pcn}ยังหลับอยู่ในยามใกล้รุ่ง"
                      f" · จบเทิร์นขณะ{pcn}ยังหลับ ห้ามเล่าการตื่น ห้ามเล่าว่ามีใครเข้ามา")
    if getattr(tc, "skip_held", None):                   # FB8 P5 (Q5) · a skip typed in the hold did not move the clock
        skip_note += f" · ผู้เล่นสั่งข้ามเวลา แต่เวลาไม่ข้าม (มีคนอยู่กับ{pcn}ขณะหลับ) — ห้ามเล่าว่าเวลาผ่านไป"
    lines = [
        f"[TIME] {time_line(tc.now_after)} · เทิร์นนี้กินเวลา" + (f"ราว {tc.elapsed_min} นาที" if tc.elapsed_min else "แทบไม่มีเวลาผ่าน")
        + " · เวลานี้คือเวลาจริงของเรื่อง: ถ้าบทจะเอ่ยวัน เวลา หรือช่วงของวัน ต้องตรงกับบรรทัดนี้ ห้ามเขียนวัน/เวลาอื่น"
        + (f" (ผู้เล่นข้ามเวลามา {tc.skip_min} นาทีก่อนเริ่มฉากนี้)" if tc.skip_min else "")
        + skip_note
        + (f" · รวมการเดินทางไป{save.place_name(tc.travel['to'])} {tc.travel['min']} นาที" if getattr(tc, "travel", None) and tc.travel.get("min") else "")
        + climate_bit(save, tc.here_after, tc.now_after),          # V1IN B5
        f"[SCENE] {save.place_name(tc.here_after)}",
        "[PRESENT] " + (", ".join(save.name(a) for a in tc.present_after) or f"ไม่มีใครนอกจาก{save.name('pc')}")
        + (f" ({save.name('pc')}ไม่อยู่ในฉากนี้)" if away(tc) else ""),
        ("[ผู้คนแถวนี้] (ไม่มีชื่อ เป็นฉากหลัง) " + ", ".join(c["th"] + (f" ({c['look']})" if c["look"] else "")
                                                         for c in tc.crowd[:4])) if getattr(tc, "crowd", None) else "",
        in_building_narr(tc),                          # APPROACH · same building, another room — a fact, never a want
        f"[GOAL] {goal}",
        ("[CHARACTERS] " + (" || ".join(chars) or "-")),
        "[TRUE THIS TURN] " + (" · ".join(changes) or "ไม่มีอะไรเปลี่ยน"),
        "[DO NOT CONTRADICT] " + " · ".join(must_not),
        end,
        mood_line(save, [a for a in tc.present_after if a not in {c.get("id") for c in plan.get("cast") or []}], tc.now_after),
        away_narr(tc),                                 # 10-20 AWAY · out on an errand: not back this turn
        "\n".join("[POWER] " + x for x in getattr(tc, "power_lines", []) or []),
        shape_line(tc),
        ("[STATUS] " + " · ".join(status)) if status and not away(tc) else "",
        body_block(tc, scene_ids(tc, tc.present_after), truth=False, now=tc.now_after),
        dress_block(tc, scene_ids(tc, tc.present_after), "narrator"),
        force_block(tc),                               # PCFORCE P2 · "" unless this turn plays a forced scene
        force_safe_block(tc),                          # PCFORCE P3 · the safe word used this turn
        intimate_narr(tc),
        face_flash_narr(tc),                           # FACEHAB H1 · a habit face slips outside the act (its own line — never gated by intimate_narr)
        tremor_narr(tc),                               # FACEHAB H2 · weak legs (tremor >= weak_lv) on a turn the intimate line did not carry them
        finish_block(tc),                              # FB9 F1 · who may / must / may not finish, and what it would be
        restrain_narr(tc),                             # RESTRAIN · NTR · a secret shows as behaviour beside the partner
        position_narr(tc),                             # POSES · the arrangement of this turn's acts
        looks_now(tc),
        holding_narr(tc),
        outcome_line(tc),
        moment_line(tc),
        mark_line(tc),
        drive_narr(tc),                                # PLANSHORT P6 · an NPC's own aim, so they act without being told
        ahead_narr(tc),
        first_visit_line(tc),
        last_slip_line(tc, "narrator"),
        f"[TONE] {t['mode']} {t['lvl']}" + (f" / {t['sub']}" if t.get("sub") else ""),
        f"[LANG] {tc.lang}",
        player_line(tc),
        detail_narr(tc),                                # NARRDETAIL · the point-of-contact ask for this turn
        bodysign_narr(tc),                              # BODYSIGN · the body's state must reach the page this turn
        both_sides_narr(tc),                            # BOTH SIDES · an act has a doer and a taker — both on the page
        climaxdetail_narr(tc),                          # CLIMAX · the engine's load/landing/condom/depth facts
        joined_narr(tc),                                # JOINED · still inside whom · the spent condom's next-turn rule
        counts_line(tc),                                # PLAYAID R3 · machine tally counts (facts, never a command)
    ]
    return "\n".join(x for x in lines if x)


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
    for a in ([] if away(tc) else ["pc"]) + ids:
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
