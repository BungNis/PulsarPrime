"""`exit` — someone present leaves the scene, and the machine records where they went."""
T = "exit"
PROMPT_LINE = ("a person present leaves the scene this turn; to = the known place they go to; for = what they go to do "
               "(an errand: 'ไปเอาน้ำ'); min = the game minutes it really takes before they could be back (fetching water "
               "from the kitchen ≈ 10, a bath ≈ 20, cooking ≈ 30) — they are not back before that: an errand longer than this "
               "turn ends the turn with them still gone (never fetch-and-return in one turn); stay = always: nights = they go "
               "there to stay or sleep (ไปพัก, ไปอยู่ด้วย) | visit = home again by night")
EXAMPLE = {"t": "exit", "who": "marta", "to": "inn", "for": "ไปเอาน้ำ", "min": 10, "stay": "visit"}


def schema():
    return {"who": ("actor",), "to": ("place",), "for": ("opt_text", 60), "min": ("opt_int", 720), "stay": ("opt_enum", ["visit", "nights"])}   # 10-20 AWAY


def validate(ev, bc):
    who = ev["who"]
    if who == "pc":
        return "the PC leaving is a move"
    if not bc.in_scene(who):
        return f"{who} is not in the scene"
    if ev["to"] == bc.here:
        return "exit to the place they are already in"
    # ACTIONWINS 11-13 · the same answer gives this person an intimate label with the PC and walks them out. The action
    # the turn is actually playing wins: the walk is refused here, before it claims a move (วัฒน์ T127: hand + exit, the
    # next 19 turns had him "not in the scene" while the prose kept him in the bath).
    if who in (bc.intimate_partners() if hasattr(bc, "intimate_partners") else (getattr(bc, "intimate_with", None) or ())):
        return f"{who} is in an intimate act this turn — the current action outranks leaving"
    # ZOMFIX 12-30 · the cast of the same answer keeps them here (registry._stays) and no errand is named: the page will
    # show them in this room, so the walk is the slip. A position that names where they go is a real leaving.
    kept = (getattr(bc, "stays", None) or {}).get(who)
    dest, room = str(bc.save.place_name(ev["to"]) or ev["to"]), str(bc.save.place_name(bc.here) or "")
    if kept and room and dest in room:
        kept = kept.replace(room, " ")                    # 'ห้อง 1304' is not a word about '304'
    if kept is not None and not str(ev.get("for") or "").strip() and dest not in kept:
        return f"the cast keeps {who} in this room this turn — no exit"
    if bc.claimed("move", who):
        return f"{who} already goes somewhere this turn"
    # V1FEEL C1 · วัฒน์ T23: the Auditor sent exit→master_bedroom while its own beats kept him on top of her; the engine
    # moved him, the page kept the act, and [STILL_JOINED] wrote a person who was no longer in the room. A body still
    # joined does not walk out — the scene ends with a withdraw/close-out label first.
    try:
        from ... import joined as JN
        j = JN.get(bc.save, who)
        if j and (str(j.get("with") or "") == "pc" or str(j.get("with") or "") in (bc.present or [])):
            return (f"{who} is still joined with {bc.save.name(j.get('with'))} — the bodies come apart first "
                    "(a withdraw/close-out step, not an exit)")
    except Exception:
        pass
    return None


def claim(ev, bc):
    bc.claim("move", ev["who"], ev["to"])


def apply(ev, bc):
    return [("where", ev["who"], ev["to"])]


def narr(ev, bc):
    return f"{bc.save.name(ev['who'])} ออกจากฉากไปที่ {bc.save.place_name(ev['to'])}"
