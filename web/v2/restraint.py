"""v2 · 10-25 RESTRAIN (docs/plans/แผนความยับยั้งชั่งใจ (RESTRAIN).md · approved whole 10-24) — how well an NPC holds
themself back, and what they do when the one they want says no.

    data/npc/restraint.json   the words · the derived base · pressure · the three states · the refusal styles · loyalty (NTR)
    Actors/<id>/intim.json    the author's words: restraint · refusal · loyal (Wingman /ใกล้ชิด · 'คิดเอง' drops one) ·
                              restraint_n / restraint_adj (a value an unlock or the Wingman set/pushed) · play's: rs (the
                              state the last turn left: {st, to, since}) · worn / worn_at (loyalty worn down) · cheat {id: n}

เจ้านาย 10-24: "อยากเพิ่มค่า ความยับยั้งชั่งใจ มีผลทำให้ตัวละครอยากทำเรื่องลามกต่อฝ่ายที่ยั่วยวน หรือคุยอยู่". The machine
knew how much they WANT (ar) and how far they would GO (the ladder) — not how well they HOLD BACK. restraint − pressure =
the margin → 🟢 hold · 🟡 shaky · 🔴 break (they make the move: one rung above the ladder at most). It only decides WHO
STARTS — consent stays the ladder's and the consent cell's. The walls: mature + adults only (intim.adult) · the PC never
has these values (the player's choices are the player's) · "force" never comes from the machine's own guess.
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "restraint.json"
_T = None
STATES = ("hold", "shaky", "break")


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def words() -> list:
    return list(table()["words"])


def style_words() -> list:
    return list(table()["styles"])


def loyal_words() -> list:
    return list(table()["loyal"]["words"])


def applies(save, a, now_min) -> bool:
    """The one wall: the mature layer, an NPC (never the PC), an adult."""
    from . import intim as IN
    return a != PC and a in save.actors and IN.mature(save) and IN.adult(save, a, now_min)


# ── the base ───────────────────────────────────────────────────────────────────────────────────
def _persona(save, a, x=None, now_min: int = 0) -> dict:
    """CARDSTANDARD C2 · toward `x`, the face `a` shows them (card.face) — with no faces written that is normal = as before."""
    from . import persona as PS, card as CD
    from .bodies import race_of
    f = CD.face(save, a, x, now_min) if x else None
    return PS.load(save.db, a, race_of(save.actors.get(a), save.db), face=f)


def base(save, a) -> int:
    """The person's own restraint 0-100: a value the Wingman/an unlock set (restraint_n) · else the author's word · else
    from who they are (consc) — then worn by the story (corruption · each rung of a broken mind) + what was pushed, held
    inside an unlock's floor/cap (intim.restraint)."""
    from . import intim as IN, unlock as UL
    t = table()
    b = IN.body(save.db, a)
    if isinstance(b.get("restraint_n"), (int, float)) and not isinstance(b.get("restraint_n"), bool):
        v = Fraction(str(b["restraint_n"]))
    elif b.get("restraint") in t["words"]:
        v = Fraction(t["words"][b["restraint"]])
    else:
        d = t["derive"]
        v = Fraction(str(d["base"])) + _persona(save, a)["axes"]["consc"] * Fraction(str(d["consc_x"]))
    e = t["erode"]
    if int(b.get("corrupt") or 0) >= int(e["corrupt_from"]):
        v += int(e["corrupt"])
    v += int(e["per_broken"]) * int(b.get("broken") or 0)
    v += int(b.get("restraint_adj") or 0)
    v = UL.held(UL.mods(save.db, a, None, "intim.restraint"), v)
    return int(max(0, min(100, round(v))))


def word_of(v: int) -> str:
    """The nearest of the author's words for a number (what the card shows next to it)."""
    w = table()["words"]
    return min(w, key=lambda k: (abs(int(w[k]) - int(v)), -int(w[k])))


# ── loyalty (NTR) ──────────────────────────────────────────────────────────────────────────────
def partner_of(save, a, day: int):
    """Who `a` is coupled with: a heart in partner_hearts toward them, else the ladder ≥ partner_stage with bond ≥
    partner_bond (the strongest bond wins) — None = nobody."""
    from . import rel as REL, intim as IN
    L = table()["loyal"]
    best, hb = None, -1
    for b in REL.others(save.db, a):
        if b == a or (b != PC and b not in save.actors):
            continue
        rec = REL.now(save.db, a, b, day)
        if not rec:
            continue
        h = REL.heart_of(rec, save.db)
        bond = int(rec["axes"]["bond"])
        if (h and h["id"] in L["partner_hearts"]) or (int(IN.pair(save.db, a, b)["stage"]) >= int(L["partner_stage"])
                                                     and bond >= int(L["partner_bond"])):
            if bond > hb:
                best, hb = b, bond
    return best


def worn(save, a, now_min: int) -> int:
    """The loyalty worn down by each time with someone else — it mends heal_per_week a week since the last time."""
    from . import intim as IN
    w = table()["wear"]
    b = IN.body(save.db, a)
    n = int(b.get("worn") or 0)
    if n and b.get("worn_at") is not None:
        n -= int(w["heal_per_week"]) * max(0, (int(now_min) - int(b["worn_at"])) // (7 * 1440))
    return max(0, n)


def loyal(save, a, target, now_min: int) -> int:
    """The extra restraint toward a THIRD person: the card's word × bond to the partner / 100 − worn. 0 when they have
    nobody, or `target` is the partner."""
    from . import rel as REL, intim as IN
    L = table()["loyal"]
    day = int(now_min) // 1440
    p = partner_of(save, a, day)
    if not p or p == target:
        return 0
    w = IN.body(save.db, a).get("loyal")
    w = w if w in L["words"] else L["default"]
    rec = REL.now(save.db, a, p, day)
    bond = int(rec["axes"]["bond"]) if rec else 0
    return max(0, int(round(Fraction(int(L["words"][w])) * bond / 100)) - worn(save, a, now_min))


# ── pressure · state ───────────────────────────────────────────────────────────────────────────
def _awake(save, x):
    from . import lewd as LW
    return not LW._asleep_store(save, x)


def pressure(save, a, target, now_min: int, cues: dict = None, present=None) -> dict:
    """{n, why: [words]} the pull toward `target` now: the want · the desire for them · being seduced this turn (cues
    seduced {who: level}) · alone together · drunk (cues tipsy) · pent up."""
    from . import intim as IN
    t = table()["pressure"]
    cues = cues or {}
    b = IN.tick(IN.body(save.db, a), now_min)
    ar = int(b.get("ar") or 0)
    des = int(IN.pair(save.db, a, target)["desire"]) if target else 0
    n = Fraction(ar) * Fraction(str(t["ar_x"])) + Fraction(des) * Fraction(str(t["desire_x"]))
    why = [f"อารมณ์ {ar}", f"ปรารถนา {des}"] if target else [f"อารมณ์ {ar}"]
    lv = (cues.get("seduced") or {}).get(a)
    if lv and (cues.get("seduced_by") or {}).get(a) in (None, target):
        n += int(t["seduced"].get(lv, 0))
        why.append(f"ถูกยั่ว ({lv})")
    if target and present is not None:
        awake = [x for x in present if x not in (a,) and _awake(save, x)]
        if awake == [target]:
            n += int(t["alone"])
            why.append("อยู่กันสองคน")
    if a in (cues.get("tipsy") or ()):
        n += int(t["tipsy"])
        why.append("เมา")
    if IN.pent_floor(b, now_min) >= int(t["pent_from"]):
        n += int(t["pent"])
        why.append("อัดอั้น")
    return {"n": int(round(n)), "why": why}


def target(save, a, present, now_min: int, cues: dict = None, talking=()):
    """Who the pull is toward: the one seducing them → the one talking with them (the PC turned to them) → the one they
    desire most here (adults only). None = nobody here."""
    from . import intim as IN
    cues = cues or {}
    ok = [x for x in (present or []) if x != a and (x == PC or x in save.actors) and IN.adult(save, x, now_min)]
    if not ok:
        return None
    from . import want as WT                         # WANT W4 (10-25 · ข้างบ้าน: the landlord, wanting nobody yet, fell back on
    by = (cues.get("seduced_by") or {}).get(a)       # the PC — a man his card never looks at — and stood 5 from breaking on him)
    if by in ok and WT.score(save, a, by, now_min) > 0:
        return by                                    # the one seducing them — if they are drawn to them at all
    # talking = who spoke with the PC last turn (turn.last_talkers): `a` among them → the PC, when they want the PC at all
    # (live R3: a guard's plain line to the room made the PC his target over the woman he desired 80)
    if PC in ok and a in set(talking or ()) | set(cues.get("talking") or ()) and int(IN.pair(save.db, a, PC)["desire"]) > 0 \
            and WT.score(save, a, PC, now_min) > 0:
        return PC
    best = WT.wanted(save, a, ok, now_min)
    if best and (int(IN.pair(save.db, a, best[0][0])["desire"]) > 0 or best[0][1] >= int(WT.table()["score"]["min_want"])):
        return best[0][0]
    return None                                      # nobody they want here: no pull toward anyone (never the PC by default)


def margin_state(m: int) -> str:
    return "hold" if m >= int(table()["state"]["shaky"]) else "shaky" if m >= 0 else "break"


def state(save, a, now_min: int, present=None, cues: dict = None, talking=(), sticky: bool = True) -> dict:
    """{st, to, margin, restraint, loyal, pressure, why, style, held} — None outside the wall or with nobody here.
    sticky: a break the last turn left (rs) holds until they came (peak_at after it) or the want fell under hold_ar_below."""
    from . import intim as IN
    if not applies(save, a, now_min):
        return None
    present = list(present) if present is not None else _present(save, a)
    to = target(save, a, present, now_min, cues, talking)
    b = IN.tick(IN.body(save.db, a), now_min)
    rs = b.get("rs") or {}
    if sticky and rs.get("st") == "break" and rs.get("to") in present and rs.get("to") != a and _still_broken(b, rs):
        to = rs["to"]
    if to is None:
        return None
    r = base(save, a)
    ly = loyal(save, a, to, now_min)
    p = pressure(save, a, to, now_min, cues, present)
    m = r + ly - p["n"]
    st = margin_state(m)
    held = False
    if sticky and st != "break" and rs.get("st") == "break" and rs.get("to") == to and _still_broken(b, rs):
        st, held = "break", True
    return {"st": st, "to": to, "margin": m, "restraint": r, "loyal": ly, "pressure": p["n"], "why": p["why"],
            "style": style(save, a, to, now_min, present), "held": held}


def _still_broken(b: dict, rs: dict) -> bool:
    since = int(rs.get("since") or 0)
    came = b.get("peak_at") is not None and int(b["peak_at"]) >= since
    return not came and int(b.get("ar") or 0) >= int(table()["state"]["hold_ar_below"])


def _present(save, a) -> list:
    here = save.where(a)
    return [x for x in save.npcs() if x != a and save.where(x) == here] + ([PC] if save.here() == here else [])


def remember(save, a, s: dict, now_min: int):
    """After a turn: the state it left (rs) — a new break starts its clock, the same break keeps its since."""
    from . import intim as IN
    b = IN.body(save.db, a)
    old = b.get("rs") or {}
    if s is None:
        if old:
            b.pop("rs", None)
            IN.save_body(save.db, a, b)
        return
    since = int(old["since"]) if old.get("st") == "break" and s["st"] == "break" and old.get("to") == s["to"] else int(now_min)
    new = {"st": s["st"], "to": s["to"], "since": since}
    if old != new:
        b["rs"] = new
        IN.save_body(save.db, a, b)


def state_of(save, a, now_min: int) -> dict:
    """The state the last turn left (rs) while it still holds — what the brain / lewd / the card read between turns."""
    from . import intim as IN
    if not applies(save, a, now_min):
        return {}
    b = IN.tick(IN.body(save.db, a), now_min)
    rs = b.get("rs") or {}
    if rs.get("st") == "break" and not _still_broken(b, rs):
        return {}
    return rs


# ── the refusal style ──────────────────────────────────────────────────────────────────────────
def has_power(save, a, x, now_min: int) -> bool:
    from . import rel as REL, knows as KN
    t = table()["power"]
    day = int(now_min) // 1440
    rec = REL.now(save.db, a, x, day)
    if rec and any(w in REL.role_of(rec, save.db) for w in t["labels"]):
        return True
    back = REL.now(save.db, x, a, day) if x != PC else None
    if back and int(back["axes"]["fear"]) >= int(t["fear_at"]):
        return True
    facts = KN.facts(save.db)
    for fid in (KN.lines(save.db, a) or {}):
        f = facts.get(fid) or {}
        if f.get("kind") == "secret" and x in (f.get("about") or []):
            return True
    return False


def own_style(save, a, x, now_min: int) -> tuple:
    """(style, from) — the author's word, else the rows of derive_style. Never 'ใช้กำลัง' from the machine."""
    from . import intim as IN
    t = table()
    w = IN.body(save.db, a).get("refusal")
    if w in t["styles"]:
        return w, "author"
    d = t["derive_style"]
    ps = _persona(save, a, x, now_min)
    b = IN.body(save.db, a)
    des = int(IN.pair(save.db, a, x)["desire"]) if x else 0
    # TRUEHEART 12-27 ง2 · who they are decides (cold, or careless of right and wrong), a real motive and real power — corruption never turns
    # a kind person into one who takes
    cold, loose = ps["axes"]["agree"] <= int(d["cold_agree"]), ps["axes"]["consc"] <= int(d["loose_consc"])
    if "harm" in ps["lines"] or ps["axes"]["agree"] >= int(d["agree_hi"]):
        return "ถอย", "derived"
    if x and (cold or loose) and des >= int(d["motive_desire"]) and has_power(save, a, x, now_min):
        return "ใช้อำนาจ", "derived"
    sw = b.get("sneak")
    if (sw and sw != "ไม่มีวัน") or (cold and loose):
        return "ฉวยโอกาส", "derived"
    if ps["axes"]["extra"] >= int(d["extra_hi"]) or des >= int(d["desire_hi"]):
        return "ตื๊อ", "derived"
    return "ถอย", "derived"


def _down(save, a, x, st: str, now_min: int) -> str:
    """One step down the ladder: ใช้กำลัง → ใช้อำนาจ (they hold power) / ฉวยโอกาส → ตื๊อ → ถอย."""
    rank = int(table()["styles"][st]["rank"])
    if rank >= 3:
        return "ใช้อำนาจ" if x and has_power(save, a, x, now_min) else "ฉวยโอกาส"
    return "ตื๊อ" if rank == 2 else "ถอย"


def softeners(save, a, x, now_min: int, present=None) -> list:
    """What steps the style down THIS turn (each one step): a witness awake who is not theirs · the law bites here ·
    the target stopped it last turn · they care for the target (unless their card is possessive)."""
    from . import rel as REL, intim as IN, law as LAW
    t = table()["soften"]
    day = int(now_min) // 1440
    out = []
    here = save.where(a)
    for w in (present if present is not None else _present(save, a)):
        if w in (a, x) or not _awake(save, w):
            continue
        rec = REL.now(save.db, a, w, day) if w != PC else None
        if not (rec and (REL.role_of(rec, save.db) or REL.heart_of(rec, save.db))):
            out.append("มีพยาน")
            break
    ax = _persona(save, a, x, now_min)["axes"]
    fear = any(ax[k] >= int(v) for k, v in (t.get("law_fear") or {}).items())   # only someone who fears what follows
    try:
        if fear and here and LAW.enforce(save, here) > 0:
            out.append("มีกฎหมายคุม")
    except Exception:
        pass
    if x and x != PC and IN.pair(save.db, x, a).get("resisted_turn") is not None:
        out.append("เพิ่งขัดขืนสำเร็จ")
    rec = REL.now(save.db, a, x, day) if x else None
    card = save.actors.get(a) or {}
    possessive = any(w in " ".join(str(card.get(k) or "") for k in ("drive", "personality", "summary")) + " " +
                     str(IN.body(save.db, a).get("drive") or "") for w in t["possessive"])
    if rec and int(rec["axes"]["like"]) >= int(t["like_hi"]) and not possessive:
        out.append("รักและห่วงใย")
    return out


def style(save, a, x, now_min: int, present=None) -> dict:
    """{style, from, base, soft: [why]} — the author's/derived style, then one step down per softener (never below ถอย)."""
    st, src = own_style(save, a, x, now_min)
    soft = softeners(save, a, x, now_min, present)
    cur = st
    for _ in soft:
        if cur == "ถอย":
            break
        cur = _down(save, a, x, cur, now_min)
    return {"style": cur, "from": src, "base": st, "soft": soft}


def willing(save, x, a, now_min: int) -> bool:
    """Would `x` take `a`'s move? The PC: the player answers — counted open once they have been close (the ladder ≥
    willing.pc_stage). An NPC: their consent cell toward `a` is in willing.cells, or ปกติ with desire ≥ normal_desire."""
    from . import intim as IN
    w = table()["willing"]
    if x == PC:                                            # the PC's yes is the player's: open only once they have been
        from . import force as F                           # PCFORCE P2 · in an author/NPC-ordered forced scene the NPC's
        if F.scene_on(save):                               # move is not blocked by the PC's own ladder stage
            return True
        return int(IN.pair(save.db, a, PC)["stage"]) >= int(w["pc_stage"])   # close (the AWAY walk-out stays otherwise)
    cell = IN.compliance(save.db, x, a, int(now_min) // 1440)
    if cell in w["cells"]:
        return True
    return cell == IN.table()["consent"]["cells"]["mid"]["lo"] and int(IN.pair(save.db, x, a)["desire"]) >= int(w["normal_desire"])


# ── words ──────────────────────────────────────────────────────────────────────────────────────
def auditor_bits(save, a, s: dict) -> list:
    """The [INTIMACY] bits of one person: their restraint · the state now → whom · what would tip it this turn · the style
    (said for a target that may say no) · their loyalty (with a partner)."""
    if not s:
        return []
    t = table()
    sw = t["states"][s["st"]]
    who = save.name(s["to"]) if s["to"] != PC else "pc"
    bits = [f"ยับยั้ง {word_of(s['restraint'])} ({s['restraint']})",
            f"ตอนนี้ {sw['th']} → {who} (เหลือ {s['margin']})" + (" ค้างจากเทิร์นก่อน" if s.get("held") else "")]
    if s["st"] != "break":
        need = s["margin"] + 1
        lv = next((k for k, v in sorted(t["pressure"]["seduced"].items(), key=lambda kv: kv[1]) if int(v) >= need), None)
        if lv:
            bits.append(f"ถูกยั่วเทิร์นนี้ระดับ {lv} ขึ้นไป = หลุด")
    if s["loyal"]:
        bits.append(f"ซื่อสัตย์ต่อคู่ +{s['loyal']} (ต่อคนนอก)")
    stl = s.get("style") or {}
    if stl:
        bits.append(f"ถ้าอีกฝ่ายไม่ยอม: {stl['style']}" + (f" (ลดจาก {stl['base']}: {', '.join(stl['soft'])})" if stl["style"] != stl["base"] else ""))
    return bits


def mind_line(save, a, s: dict, led: bool = False) -> str:
    """The [MIND] line of a break: they make the move this turn, by their style when the other may say no.
    PLAYERLEAD 11-13 · `led` (the player is leading this scene): the same break shows as following the player, never as
    taking the act their own way — live `หาทำ (copy)` T200: both NPCs bent in to lead after the player had said she
    would do it herself."""
    if not s or s["st"] != "break":
        return ""
    t = table()
    who = s["to"]
    stl = (s.get("style") or {}).get("style") or "ถอย"
    if led:
        return (f"{a}: self-control gives way toward {who}, but the PLAYER is leading this turn — they FOLLOW it "
                f"(eager, yielding, their body answering the player's line), they do not start, redirect or hurry the act"
                + (" · the player's words decide what happens: write only what they do, never their decision"
                   if who == PC else f" · if {who} turns to them: {stl} — {t['styles'][stl]['say']}"))
    if (t["styles"].get(stl) or {}).get("consent") in ("pressed", "forced"):
        # POWERLEAD 12-04 · one who holds power over the other (ใช้อำนาจ/ใช้กำลัง) does not climb a ladder or ask: live
        # `ร้านสะดวก` T5–T11 (and the probe with the cap and the plan off) — Kaneda stroked and kissed for ten turns and
        # asked "หนูจะทำไหม"; the PC wall left him only the acts done TO her body. An order is HIS act.
        from .prompt.build import drive_of
        dr = drive_of(save, a, 0)
        return (f"{a}: self-control gives way toward {who} and they hold power over them ({stl}): they take what they want "
                f"as their card says — no warm-up they would not do, no ladder. They TELL, they do not ask: a direct order "
                f"in their own words (what to do with her body or mouth, where to kneel, what to take off) is their act, "
                f"and the turn may end on that order hanging · no reassurance or kindness the card does not have"
                + (f" · their way, from the card: {dr}" if dr else "")
                + (" · the PC's answer is the player's (or CARRY_ON's): write only what they do" if who == PC else ""))
    return (f"{a}: self-control gives way toward {who}: they are inclined to make the move (stage + 1 at most), as their "
            f"card would — if the player's line changes the situation, they may hold or answer instead"
            f" · if {who} says no: {stl} — {t['styles'][stl]['say']}"
            + (" · the PC's answer is the player's: write only what they do" if who == PC else ""))


def hide_line(save, a, now_min: int, present) -> str:
    """NTR · someone who was with a third person, now beside their partner: what the prose shows (and whether they lie)."""
    from . import intim as IN
    b = IN.body(save.db, a)
    if not (b.get("cheat") and applies(save, a, now_min) and worn(save, a, now_min) > 0):
        return ""
    p = partner_of(save, a, int(now_min) // 1440)
    if not p or p not in (present or []):
        return ""
    h = table()["hide"]
    lie = "lie" not in _persona(save, a)["lines"]
    return f"{save.name(a)}: {h['say']} · {h['lie'] if lie else h['no_lie']}"


# ── a turn's cues and its after ────────────────────────────────────────────────────────────────
def cues_of(ops) -> dict:
    """From a turn's labels: who was seduced (level · by whom) · who drank (cause tipsy)."""
    seduced, by, tipsy = {}, {}, set()
    rank = ("spark", "rise", "surge", "peak")
    for op in ops or []:
        if not op or len(op) < 2 or not isinstance(op[1], dict):
            continue
        ev = op[1]
        cause = ev.get("cause")
        if op[0] == "arouse":
            who, lv, frm = ev.get("who"), ev.get("level"), ev.get("by")
        elif op[0] == "sex":
            who, lv, frm = ev.get("with"), "rise", ev.get("who")
        else:
            continue
        if cause == "seduced" and who:
            lv = lv if lv in rank else "spark"
            if who not in seduced or rank.index(lv) > rank.index(seduced[who]):
                seduced[who] = lv
            if frm:
                by[who] = frm
        if cause == "tipsy" and who:
            tipsy.add(who)
    return {"seduced": seduced, "seduced_by": by, "tipsy": tipsy}


def after_sex(save, ev: dict, now_min: int, turn: int, witnesses=(), record=None) -> dict:
    """One `sex` label done: NTR (a coupled NPC with someone not their partner → worn · the arc · a secret fact · the count)
    and the doer's own cost (pressed/forced/asleep → corrupt · a harm line → guilt). → what moved."""
    from . import intim as IN, knows as KN, rel as REL
    t = table()
    a, b = ev.get("who"), ev.get("with")
    out = {"cheat": [], "doer": {}}
    if not a or not b or a == b or not IN.mature(save):
        return out
    day = int(now_min) // 1440
    w = t["wear"]
    for me, other in ((a, b), (b, a)):
        if not applies(save, me, now_min):
            continue
        p = partner_of(save, me, day)
        if not p or p == other:
            continue
        if me == b and (ev.get("consent") or "willing") in ("forced", "asleep", "resisted"):
            continue                                       # TRUEHEART 12-27 ง4 · done to them: they betrayed nobody
        from . import circle as CI
        cx = Fraction(str(CI.table()["cheat_x"][CI.tie(save, me, other, day)]))
        bd = IN.body(save.db, me)
        mark = f"{int(turn)}:{int(now_min)}"              # one turn's labels count once · each hour off the page its own
        if bd.get("cheat_turn") == mark and other in (bd.get("cheat_with") or []):
            continue
        n = int((bd.get("cheat") or {}).get(other, 0)) + 1
        bd.setdefault("cheat", {})[other] = n
        bd["cheat_turn"], bd["cheat_with"] = mark, [other]
        bd["worn"] = min(int(w["max"]), worn(save, me, now_min) + int(w["step"]))
        bd["worn_at"] = int(now_min)
        bd["shame"] = IN._clamp(int(bd.get("shame") or 0) + int(w["early_shame"] if n <= int(w["early_n"]) else w["shame"]))
        IN.corrupt_up(bd, int(w["corrupt"]), now_min)
        IN.save_body(save.db, me, bd)
        pr = IN.desire_gain(IN.pair(save.db, me, other), w["desire_xp"])
        IN.save_pair(save.db, me, other, pr)
        rec = REL.load(save.db, me, p)
        if rec:
            REL.tick(rec, day)
            for axis, d in w["partner"].items():
                rec["axes"][axis] = max(Fraction(0), min(Fraction(100), rec["axes"][axis] + int(d) * cx))
            REL.save(save.db, me, p, rec)
        f = KN.add_fact(save.db, "intimate", [me, other], f"{save.name(me)}มีอะไรกับ{save.name(other)} (นอกใจ{save.name(p)})",
                        "big", now_min, turn)
        KN.witness(save, f, [me, other] + [x for x in witnesses or () if x not in (me, other)], now_min)
        out["cheat"].append({"who": me, "with": other, "partner": p, "n": n})
        if record:
            record({"tag": "v2_cheat", "turn": turn, "who": me, "to": other, "partner": p, "n": n})
    consent = ev.get("consent") or "willing"
    d = t["doer"]
    if a != PC and applies(save, a, now_min) and consent in ("pressed", "forced"):   # asleep: took_sleeping already pays it
        bd = IN.body(save.db, a)
        mv = {"corrupt": int(d["corrupt_hard"])}
        mv["corrupt"] = IN.corrupt_up(bd, mv["corrupt"], now_min)
        if "harm" in _persona(save, a)["lines"]:
            mv["shame"] = int(d["guilt_shame"])
            bd["shame"] = IN._clamp(int(bd.get("shame") or 0) + mv["shame"])
        IN.save_body(save.db, a, bd)
        out["doer"] = mv
    if b != PC and b in save.actors and consent in ("forced", "pressed") and crime_of(save, ev, now_min):
        REL.apply(save.db, b, a, "harm", day, turn, why="ถูกบังคับทางเพศ" if consent == "forced" else "ถูกกดดันให้ยอม",
                  scale=1 if consent == "forced" else Fraction(1, 2))   # R6 · fear up, like down, toward the one who did it
        out["target"] = {"rel": "harm"}
    if consent == "resisted" and b != PC:                  # a refusal that held: the next turn's style steps down
        pr = IN.pair(save.db, b, a)
        pr["resisted_turn"] = int(turn)
        IN.save_pair(save.db, b, a, pr)
    return out


def crime_of(save, ev: dict, now_min: int):
    """The law's name for a sex label, or None: forced/asleep = sexual_assault · pressed on someone whose stance blocks or
    costs it = sexual_coercion · toward the PC the same (the PC is a person the law protects)."""
    from . import intim as IN
    a, b = ev.get("who"), ev.get("with")
    if not a or not b or a == b:
        return None
    c = ev.get("consent") or "willing"
    if c in ("forced", "asleep"):
        return "sexual_assault"
    if c == "pressed":
        if b == PC:
            return "sexual_coercion"
        cell = IN.compliance(save.db, b, a, int(now_min) // 1440)
        ct = IN.table()["consent"]
        if cell in ct["blocking"] or cell in ct["costly"]:
            return "sexual_coercion"
    return None


# ── off the scene (the hour walk) ──────────────────────────────────────────────────────────────
def off_due(save, a, x, now_min: int) -> bool:
    """Off the page a break toward `x` acts at most once per offscreen.every_min (a touch that did not end it would
    otherwise come back every hour — eleven 'times' in one day)."""
    from . import intim as IN
    last = (IN.body(save.db, a).get("rs_off") or {}).get(x)
    return last is None or int(now_min) - int(last) >= int(table()["offscreen"]["every_min"])



def offscreen(save, a, x, now_min: int, seed: str, turn: int, record=None) -> dict:
    """An NPC broke toward another NPC with nobody watching (life._walk_marks · act `advance`). Willing → the act one rung
    above their ladder · not willing → their style (ถอย/ตื๊อ: no act · ใช้อำนาจ pressed · ฉวยโอกาส only when `x` sleeps ·
    ใช้กำลัง only when the AUTHOR wrote it on `a`'s card). Every act leaves a trace in the room and a secret fact.
    → {act, consent, why} or {why} when nothing happened."""
    from . import intim as IN, lewd as LW
    t = table()
    if not (applies(save, a, now_min) and x and x != PC and x in save.actors and IN.adult(save, x, now_min)):
        return {"why": "wall"}
    if save.where(x) != save.where(a):
        return {"why": "apart"}
    from . import circle as CI                             # TRUEHEART 12-27 ง3 · a story first, and signs the PC could have caught
    no = CI.off_gate(save, a, x, now_min, turn, record)
    if no:
        bd = IN.body(save.db, a)
        bd.setdefault("rs_off", {})[x] = int(now_min)
        IN.save_body(save.db, a, bd)
        return {"why": no}
    bd0 = IN.body(save.db, a)                              # whatever comes of it, the hour is used (off_due)
    bd0.setdefault("rs_off", {})[x] = int(now_min)
    IN.save_body(save.db, a, bd0)
    st = style(save, a, x, now_min)
    if willing(save, x, a, now_min):
        consent = "willing"
    else:
        s = st["style"]
        if s == "ใช้กำลัง" and st["from"] != "author":
            s = _down(save, a, x, s, now_min)              # never the machine's own guess
        consent = t["styles"][s]["consent"]
        if s == "ฉวยโอกาส" and _awake(save, x):
            consent = None
        if consent is None:
            if s == "ถอย":
                bd = IN.body(save.db, a)
                bd["shame"] = IN._clamp(int(bd.get("shame") or 0) + int(t["doer"]["refused_shame"]))
                IN.save_body(save.db, a, bd)
            return {"why": f"style:{s}"}
    from . import affair as AF                             # AFFAIR 12-30 · someone the player marked begins with another: it waits for the player
    acts = t["offscreen"]["act_by_stage"]
    act = acts[min(len(acts) - 1, int(IN.pair(save.db, a, x)["stage"]))]
    if IN.check_label({"t": "sex", "who": a, "with": x, "act": act, "consent": consent, "peak": "none", "lead": a}, save, int(now_min) // 1440) is None \
            and AF.hold(save, a, x, consent, act, now_min, turn, record):
        return {"act": act, "consent": consent, "why": "held"}
    return act_offpage(save, a, x, consent, now_min, seed, turn, record=record)


def act_offpage(save, a, x, consent, now_min: int, seed: str, turn: int, record=None, tag: str = "v2_restrain_off",
                act: str = None, place: str = None) -> dict:
    """One act off the page between two NPCs, by the tables (offscreen · the rung above their ladder unless `act`): the
    label applied · NTR/the doer's cost · a trace in the room · a secret fact (the sleeper does not see it) · the law
    through the awake who saw. Shared by RESTRAIN off the page and WANT W5 (a sneak on an NPC skipped by the player).
    → {act, consent, why}."""
    from . import intim as IN, lewd as LW
    t = table()
    stage = int(IN.pair(save.db, a, x)["stage"])
    acts = t["offscreen"]["act_by_stage"]
    act = act or acts[min(len(acts) - 1, stage)]
    ev = {"t": "sex", "who": a, "with": x, "act": act, "consent": consent, "peak": "none", "lead": a}
    if IN.check_label(ev, save, int(now_min) // 1440) is not None:
        return {"why": "gate"}
    IN.apply_sex(save, ev, now_min, seed, turn, mins=int(t["offscreen"]["mins"]))
    after_sex(save, ev, now_min, turn, record=record)
    place = place or save.where(a)
    lst = LW.state(save.db, a)
    eid = LW._new_id(lst, now_min)
    tr = t["offscreen"]["trace"]
    # SNEAKGATE 11-13 · the trace says what the stage says: a flirt is not " wrinkled sheets and a stain" (live หาทำ (copy)
    # T213: stage 0 left the sex wording, the Narrator read the two as a couple). Keys = the act ids of act_by_stage; an
    # author who left a single string still gets it everywhere. Flirt/kiss are hidden = found only by the player's own line.
    tt = tr["text"]
    text = (tt.get(act) or tt.get("sex") or "") if isinstance(tt, dict) else str(tt)
    hid = tr.get("hidden") or {}
    words = tr.get("words") or {}
    LW._trace(lst, {"id": eid, "act": f"advance:{act}", "to": x, "at": int(now_min)},
              {"text": text.replace("{self}", save.name(a)).replace("{to}", save.name(x)),
               "lasts_min": tr["lasts_min"],
               "hidden": bool(hid.get(act)) if isinstance(hid, dict) else bool(hid),
               "words": [save.name(a), save.name(x)] + (list(words.get(act) or []) if isinstance(words, dict) else list(words or []))},
              place)
    LW.save_state(save.db, a, lst)
    from . import knows as KN
    f = KN.add_fact(save.db, "intimate", [a, x], f"{save.name(a)}กับ{save.name(x)} ({IN.act_th(act)})", "big", now_min, turn)
    KN.witness(save, f, [a, x] + [w for w in _present(save, a) if w not in (a, x) and _awake(save, w)], now_min,
               asleep={x} if consent == "asleep" else set())
    crime = crime_of(save, ev, now_min)
    if crime:                                              # the law sees it only through the ones awake who saw it
        from . import law as LAW, factions as FACT
        if FACT.all_(save.db) and LAW.severity(save, crime, place)[1] is not None:
            LAW.commit(save, crime, a, x, place, now_min, turn, seen_by=[w for w in _present(save, a) if w != a and _awake(save, w)],
                       asleep={x} if consent == "asleep" else set(), record=record)
    rec = {"tag": tag, "turn": turn, "who": a, "to": x, "act": act, "consent": consent, "at": int(now_min)}
    if record:
        record(rec)
    return {"act": act, "consent": consent, "why": "done"}
