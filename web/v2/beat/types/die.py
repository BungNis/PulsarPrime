"""`die` — someone in the scene dies THIS turn (phase 5 5F.2): a main or support person dies only through this label
(an Auditor's decision, never a meter alone); the machine does the rest — mourning, inheritance, the news."""
T = "die"
PROMPT_LINE = ("someone here (never pc) dies THIS turn — only when the beats truly end their life (a mortal wound, a "
               "fall, old age at the end); cause in a few words; by = who killed them, if anyone; "
               "who may be a short name when the one who dies is a nameless person in the scene with no card")
EXAMPLE = {"t": "die", "who": "gerd", "cause": "ถูกแทงที่หน้าอก", "by": "pip"}


def schema():
    return {"who": ("actor_or_name", 40), "cause": ("text", 60), "by": ("opt_actor",)}


def _resolve_who(ev, bc):
    """STATFREEZE 12-21 · S4b · a display name / nickname / wrong-case id of a REAL actor is that actor, not a cardless extra:
    case-insensitive id, or an exact match on the display name or a nickname field → ev["who"] is rewritten to the real id."""
    w = ev.get("who")
    acts = bc.save.actors
    if not isinstance(w, str) or w == "pc" or w in acts:
        return
    k = w.strip().casefold()
    for aid, a in acts.items():
        a = a or {}
        names = [aid, a.get("name"), a.get("nick"), a.get("nickname"), a.get("short")] + list(a.get("aliases") or [])
        try:
            names.append(bc.save.name(aid))
        except Exception:
            pass
        if any(isinstance(n, str) and n.strip().casefold() == k for n in names):
            ev["who"] = aid
            return


def nameless(ev, bc) -> bool:
    """STATFREEZE 12-21 · S4 · `who` is not an actor of this save → a free-text name of someone with no card."""
    _resolve_who(ev, bc)
    return ev["who"] != "pc" and ev["who"] not in bc.save.actors


def validate(ev, bc):
    if nameless(ev, bc):
        return None
    if ev["who"] == "pc":
        return "the PC's death is the engine's question (3.7), never a label"
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    if bc.claimed("die", ev["who"]):
        return "already dies this turn"
    return None


def claim(ev, bc):
    bc.claim("die", ev["who"], True)


def apply(ev, bc):
    if nameless(ev, bc):
        return [("extra", ev)]
    return [("die", ev)]


def narr(ev, bc):
    if nameless(ev, bc):                          # STATFREEZE 12-21 · S4
        return f"{ev['who']} (ไม่มีการ์ด) เสียชีวิต ({ev['cause']})"
    return f"{bc.save.name(ev['who'])} เสียชีวิต ({ev['cause']})"
