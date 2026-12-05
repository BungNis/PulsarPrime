"""② lust — 10-19 LEWD: someone SEEKING (lewd.py — a roll hit, or the urge row: arousal ≥ 70) with nothing they can do
where they are slips away somewhere nobody sees: their own bed · a washroom · the bed of someone who is out. Off the scene
it outranks the day (seek_cls · the urge) — with the PC here it is a plan-level pull (seek_cls_scene), so a PC talking to
them keeps them; a body already in an act with someone this turn or the last does not leave for it.
10-20 AWAY · past the force line (lewd.json force: arousal ≥ 90) it is class 2 with the PC here too — they excuse themselves
and go, whoever is talking to them (เจ้านาย) · the one exception is a sex scene (lewd.in_sex_scene).
10-25 RESTRAIN · a break of self-control (restraint.state 🔴) toward someone here = `advance:<them>` (class 3) — past 90 with
a willing one here, it takes the place of the walk away."""
from fractions import Fraction

from .. import option
from ...scene import PC

SRC = "lust"


def _spots(save, a, now):
    """Rooms of their house, best first: their bed · washrooms · the beds of the household · the rest of the house."""
    from ... import lewd as L, atlas
    h = L.home_of(save, a)
    if not h:
        return []
    rooms = sorted(q for q in save.places if h in atlas.chain(save, q) and q != h)
    mine = L.bed_of(save, a)
    wash = [q for q in rooms if "wash" in L._can(save, q)]
    others = [b for x, b in sorted(L.beds(save, h).items()) if x != a]
    return list(dict.fromkeys([q for q in [mine] + wash + others + rooms if q]))


def advance(m):
    """10-25 RESTRAIN · their self-control gave way (🔴) toward someone here → `advance:<them>` (class 3: over the day and
    a plain intent, under a class 1-2 matter) — they make the move. None when they hold, or the one they want is not here.
    PLAYERLEAD 11-13 · when the PLAYER is already leading an act with them (shortplan `lead` / the label's `lead=pc`, kept
    for LEAD_TURNS turns), the same break is expressed as FOLLOWING the player: they still burn for it, they just do not
    start or redirect it — live T200 had both NPCs take the scene back the turn after the player led them."""
    from ... import restraint as RS
    if m.asleep:
        return None
    off = getattr(m, "st", None) is not None              # the hour walk keeps the brain file in memory (life.walk_offscreen)
    present = [x for x in (m.present or []) if not (off and x == PC)]   # off the page the PC is the next scene's, not this hour's
    s = RS.state(m.save, m.aid, m.now, present=present, talking=() if off else m.talking, sticky=not off)
    if not s or s["st"] != "break" or s["to"] not in present:
        return None
    if off and not RS.off_due(m.save, m.aid, s["to"], m.now):
        return None                                        # once in a while off the page, not every hour
    led = False
    try:
        from ... import intim as IN
        led = IN.player_led(m.save.db, m.aid, m.turn)
    except Exception:
        led = False
    why = "ผู้เล่นนำอยู่ — ยอมตามผู้นำ ไม่ริเริ่มเอง" if led else f"ยั้งไม่อยู่ (หลุด · เหลือ {s['margin']})"
    return option("advance", urg=Fraction(1), target=s["to"], why=why, restrain=s, yield_lead=led)


def pursue(m):
    """PLANSHORT P7 · someone here they want, and no plan running: their own approach starts (class 4 — over the routine,
    under a class 1-3 matter). The values decide (want ≥ 60); there is no switch to turn on."""
    from ... import shortplan as SP, want as W
    if m.asleep:
        return None
    tgt = SP.can_pursue(m.save, m.aid, m.now)
    if not tgt or tgt not in (m.present or []):
        return None
    try:
        sc = int(W.score(m.save, m.aid, tgt, m.now))
    except Exception:
        return None
    return option("pursue", urg=Fraction(min(1, Fraction(50 + sc, 100))), target=tgt, why=f"อยากได้ (want {sc})")


def options(m) -> list:
    from ... import lewd as L, intim as IN
    save, a = m.save, m.aid
    if not L.can_lewd(save, a, m.now):
        return []
    sk = L.seeking(save, a)
    insex = L.in_sex_scene(save, a, m.turn, m.present)
    force = not m.asleep and L.forced(save, a, m.now) and not insex
    pur = pursue(m)                                      # PLANSHORT P7 · wants someone here: start a plan of his own
    adv = advance(m)                                     # in the act already: a break DRIVES it (live R2b: cut there, she left)
    if adv and force:
        from ... import restraint as RS
        if RS.willing(save, adv["target"], a, m.now):  # RESTRAIN plan 3 · past 90, broken, and the one here is willing:
            adv["cls"] = int(L.table()["force"]["cls"])  # they go to them instead of away to see to it alone
            return [adv]
    if pur and not (sk or force):
        return [pur] + ([adv] if adv else [])
    if not (sk or force) or m.asleep:
        return [adv] if adv else []
    bd = IN.body(save.db, a)
    if bd.get("act_turn") is not None and int(bd["act_turn"]) >= int(m.turn) - 1:
        return []                                        # in an act with someone right now — that is where it goes
    if L.can_release(save, a, m.now, m.here, rooms=PC not in (m.present or [])):
        return [adv] if adv else []                      # it can end right here (the hour's roll does it)
    t = L.table()                                        # small things here never end it — go where it can (dry run A:
    go = next((q for q in _spots(save, a, m.now)         # ten hours of daydreams beside the PC, never a release)
               if q != m.here and L.can_release(save, a, m.now, q, rooms=False)), None)
    if not go:
        return [adv] if adv else []
    if force:
        return [option("seek_private", urg=Fraction(1), cls=int(t["force"]["cls"]), why="lewd_force", go=go, force=True)]
    with_pc = PC in (m.present or [])
    cls = t["seek_cls_scene"] if with_pc else (t["seek_cls"] if sk.get("why") == "urge" else t["seek_cls_low"])
    return [option("seek_private", urg=Fraction(1), cls=cls, why="lewd", go=go)] + ([adv] if adv else [])
