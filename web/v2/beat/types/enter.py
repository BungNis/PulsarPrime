"""`enter` — a named person walks INTO the scene (Beat Plan 3.1 ②). Only people the machine listed as
eligible (an adjacent place) may enter; an unnamed extra needs no label (cast `role`)."""
T = "enter"
PROMPT_LINE = ("a named person from the ELIGIBLE list comes into the scene; at = which beat they arrive in; "
               "why = the in-world reason (never 'someone arrives' with no event behind it)")
EXAMPLE = {"t": "enter", "who": "marta", "at": "mid", "why": "ขึ้นมาทวงค่าห้อง"}


def schema():
    return {"who": ("actor",), "at": ("enum", ["start", "mid", "end"]), "why": ("text", 120)}


def validate(ev, bc):
    who = ev["who"]
    if who == "pc":
        return "the PC does not enter — use move"
    if who in bc.present:
        return f"{who} is already here"
    from ..registry import _same_roof                    # TRUEHEART 12-27 · one ship, one house: any room of it is near enough
    if who not in bc.eligible and not _same_roof(bc.save, bc.save.where(who), getattr(bc, "pc_at", None) or bc.here):
        return f"{who} is not eligible to enter (not in an adjacent place)"
    from ... import brain as B                           # 10-20 (live หาทำ T27: ยูจิ asleep in his room 'heard a noise and
    if B.in_bed(bc.save.db, who, getattr(bc, "now_min", 0)):                        # came down' — he walked in asleep)
        return f"{who} is asleep (or sent to bed till morning) in another room — they do not walk in"
    from ... import away as AW                           # 10-20 AWAY · gone on an errand: not back before its time
    back = AW.until(bc.save.db, who, getattr(bc, "now_min", 0))
    if back:
        return f"{who} is away ({B.state(bc.save.db, who).get('away_for') or 'an errand'}) — not back before {back // 60 % 24:02d}:{back % 60:02d}"
    from ... import intim as IN                          # PEEK · their own hand is off the page until the clock ends it:
    sv = IN.solo_view(bc.save.db, who, getattr(bc, "now_min", 0))    # live หาทำ (copy) T153 — kuroe's solo was rolled
    if sv:                                               # at 2160, `enter kuroe at end` walked him into the hall mid-act
        left = "เพิ่งไปถึง เริ่มเทิร์นหน้า" if sv.get("armed") else f"อีก ~{sv['left']} นาที"
        return f"{who} is at their own hand ({left}) — they do not walk into the scene"
    if bc.claimed("enter", who):
        return f"{who} already enters"
    # V1FEEL C2 · วัฒน์ T26: `enter at:"start"` claimed he had "been in the living room all along" after the engine had
    # moved him out for two turns. Someone entering from outside was NOT here at the start of this turn — the prose
    # shows them coming in.
    # TRUEHEART 12-27 · that used to throw the label away: 9 turns of ยานขนส่ง lost the person while the beats kept them.
    if ev.get("at") == "start":
        ev["at"] = "mid"
    return None


def dest_of(bc):
    """Where the scene ends this turn: the PC's own move, else here. T117 of ยานขนส่ง: he walked to the galley, she 'entered' — into the engine room he had left."""
    return bc.moved_to("pc") or bc.here


def claim(ev, bc):
    bc.claim("enter", ev["who"], ev["at"])


def apply(ev, bc):
    return [("where", ev["who"], dest_of(bc))]


def narr(ev, bc):
    return f"{bc.save.name(ev['who'])} เข้ามาในฉาก (ช่วง{ {'start': 'ต้น', 'mid': 'กลาง', 'end': 'ท้าย'}[ev['at']] }) — {ev['why']}"
