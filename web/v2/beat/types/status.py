"""`status` — GROW B (10-17 · เจ้านาย: "B ก็ดูดี แต่ต้องปรับให้ยืดหยุ่น"): a pair's standing changes in the story this turn —
the HEART (กำลังดูใจ · คนรัก · คู่หมั้น · คู่ครอง · … from data/npc/hearts.json, a world adds its own) and/or the ROLE
(ลูกน้อง · ศัตรู … the old label). Two slots, so she can be his captain AND his lover. The machine checks the heart
against the table (a road from the current heart · the axes' gate · slack with a `why`) and writes it (turn.status_op)."""
T = "status"
PROMPT_LINE = ("a pair's standing changes THIS turn in the story (a confession accepted · engaged · married · broke up · "
               "became enemies): who = the NPC (kept on their side) · to = the other (pc, or another NPC) · heart = an id "
               "from [HEARTS], or none to end it · role = a role word (ลูกน้อง · เพื่อน · ศัตรู …) when THAT changes · "
               "words = how this pair calls it, optional · why = what in the story brought them there, ALWAYS given")
EXAMPLE = {"t": "status", "who": "marta", "to": "pc", "heart": "คนรัก", "words": "คนรักที่ยังปิดเป็นความลับจากลูกค้า", "why": "เธอตอบตกลงเองหลังเขาสารภาพ"}


def schema():
    return {"who": ("actor",), "to": ("actor",), "heart": ("opt_text", 30), "role": ("opt_text", 30),
            "words": ("opt_text", 60), "why": ("opt_text", 160)}


def validate(ev, bc):
    from ... import rel as REL
    if ev["who"] == "pc":
        return "who = the NPC (the pair's standing is kept on their side) · to = pc"
    if ev["who"] == ev["to"]:
        return "a standing is between two people"
    if not (bc.in_scene(ev["who"]) or bc.in_scene(ev["to"])):
        return f"neither {ev['who']} nor {ev['to']} is in the scene"
    heart, role = str(ev.get("heart") or "").strip(), str(ev.get("role") or "").strip()
    if not heart and not role:
        return "give heart, role, or both"
    if role and not heart and REL.heart_row(bc.save.db, role):       # SHIPPLAY 12-27 · the right word in the other slot: live, both
        ev["heart"], ev["role"], heart, role = role, "", role, ""    # yeses to a proposal were thrown away for it
    if role and REL.heart_row(bc.save.db, role):
        return f"{role} is a heart — put it in `heart`"
    if heart:
        why, _to = REL.heart_check(bc.save, ev["who"], ev["to"], heart, bc.now_min // 1440, ev.get("why") or "")
        if why:
            return why
        ev["_heart"] = _to
    if bc.claimed("status", f"{ev['who']}>{ev['to']}"):
        return "already changed this turn"
    return None


def claim(ev, bc):
    bc.claim("status", f"{ev['who']}>{ev['to']}", True)


def apply(ev, bc):
    return [("status", ev)]


def narr(ev, bc):
    return None            # the machine's change line says it (turn.status_op)
