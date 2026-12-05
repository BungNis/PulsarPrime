"""v2 · 10-19 CUTAWAY (docs/plans/แผนสลับมุมมอง (CUTAWAY).md) — the camera leaves the PC and follows someone else.

    data/world/cutaway.json   the words: the command · the cues in a line · back · the PC's own "I" · the / menu
    Turn/cutaway.json         {on: {npc, since, doing} | absent, turns: [[turn, npc], …], scene: {intimate, with}}

เคาะ 10-19: 1ข (a command, or the cue at the head of a line) · 2ก (the camera follows the character) · 3ก (the clock goes
on) · 4ก (the player's line directs the scene) · 5ค (a line where the PC's name or "I" is the doer brings the camera back
and plays as the PC's turn) · 6ข (the one followed reaches the PC → back) · 7ก (the PC does not know what was seen) · 8ก.

The state lives in Turn/ — the turn's checkpoint holds it, so an undo/redo gives the mode back as it was.
"""
import json
import re
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data"
STATE = ("Turn", "cutaway.json")
TURNS_KEPT = 300
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads((DATA / "world" / "cutaway.json").read_text(encoding="utf-8"))
    return _T


def _norm(text: str) -> str:
    return str(text or "").strip().lower().lstrip("/").strip().rstrip(".!…").strip()


# ── the state ───────────────────────────────────────────────────────────────────────────────────
def _raw(db) -> dict:
    return read(Path(db).joinpath(*STATE), {}) or {}


def state(db) -> dict:
    """{npc, since, doing} while the camera is away · {} otherwise."""
    on = _raw(db).get("on")
    return on if isinstance(on, dict) and on.get("npc") else {}


def start(db, npc: str, turn: int, doing: str = ""):
    d = _raw(db)
    d["on"] = {"npc": npc, "since": int(turn), "doing": str(doing or "")[:200]}
    write(Path(db).joinpath(*STATE), d)


def end(db):
    d = _raw(db)
    d.pop("on", None)
    write(Path(db).joinpath(*STATE), d)


def mark_turn(db, turn: int, npc: str):
    """This turn was told away from the PC — the history the models read says so (7ก)."""
    d = _raw(db)
    rows = [r for r in (d.get("turns") or []) if int(r[0]) != int(turn)] + [[int(turn), npc]]
    d["turns"] = rows[-TURNS_KEPT:]
    write(Path(db).joinpath(*STATE), d)


def turns_map(db) -> dict:
    return {int(t): n for t, n in (_raw(db).get("turns") or [])}


def set_scene(db, intimate: bool, people: list):
    """CV8 · was the last turn an intimate one, and with whom — the mode strip reads it (the turn's own test)."""
    d = _raw(db)
    new = {"intimate": bool(intimate), "with": list(people or [])[:6]}
    if d.get("scene") == new:
        return
    d["scene"] = new
    write(Path(db).joinpath(*STATE), d)


def scene(db) -> dict:
    return _raw(db).get("scene") or {}


# ── names ───────────────────────────────────────────────────────────────────────────────────────
def _variants(save, aid: str) -> list:
    """How a line may call someone: the full name · the short name · a word of the name nobody else carries (a family
    name shared by the house is no one's) · for the PC also the 'ชื่อเล่น X' of the card's about."""
    card = save.actors.get(aid) or {}
    full = str(card.get("name") or "").strip()
    out = [full, str(card.get("short") or "").strip()]
    words = {}
    for a, c in save.actors.items():
        for w in str(c.get("name") or "").split():
            words.setdefault(w, set()).add(a)
    out += [w for w in full.split() if words.get(w) == {aid}]
    m = re.search(r"ชื่อเล่น\s*[:：]?\s*(\S+)", str(card.get("about") or ""))
    if m:
        out.append(m.group(1).strip(" .,:：—-\"'"))
    if aid != PC:                                       # a stranger: the name the PC knows them by (the / menu shows it)
        from . import reveal as RV
        strange = RV.strangers(save)
        if aid in strange and list(strange.values()).count(strange[aid]) == 1:
            out.append(strange[aid])
    return sorted({x for x in out if len(x) >= 2}, key=len, reverse=True)


def shown(save, aid: str) -> str:
    """The name the screen may show: a stranger's real name stays hidden (the name mask)."""
    from . import reveal as RV
    return RV.mask(save, save.name(aid))


def _who_at(save, text: str, pos: int, people) -> tuple:
    """(id, name) of the longest name among `people` starting at text[pos] · (None, '')."""
    best = (None, "")
    for a in people:
        for v in _variants(save, a):
            if text.startswith(v, pos) and len(v) > len(best[1]):
                best = (a, v)
    return best


def _find_npc(save, text: str, start: int, gap: int) -> tuple:
    """The first NPC named within `gap` characters after `start` → (id, end of the name) · (None, start)."""
    npcs = save.npcs()
    for pos in range(start, min(len(text), start + gap + 1)):
        a, v = _who_at(save, text, pos, npcs)
        if a:
            return a, pos + len(v)
    return None, start


# ── reading the player's line ───────────────────────────────────────────────────────────────────
def is_back(text: str) -> bool:
    return _norm(text) in [w.lower() for w in table()["back"]]


def parse_enter(save, text: str) -> dict:
    """1ข · {npc, rest, asked} — asked = the line asks to cut away (the command, or a cue at the head of the line);
    npc = whom (None: nobody known by that name); rest = what is left of the line (the first turn's direction).
    {} = the line does not ask."""
    t = str(text or "").strip()
    low = t.lower()
    T = table()
    body = low.lstrip("/").lstrip()
    off = len(low) - len(body)
    for cmd in sorted(T["enter_cmd"], key=len, reverse=True):
        c = cmd.lower()
        if body.startswith(c) and (len(body) == len(c) or not body[len(c)].isalnum() or low.startswith("/")):
            a, stop = _find_npc(save, t, off + len(c), T.get("gap", 12))
            return {"asked": True, "npc": a, "rest": t[stop:].strip(" ,:—-·") if a else ""}
    if low.startswith("/"):
        return {}
    for cue in sorted(T["enter_cues"], key=len, reverse=True):
        if low.startswith(cue.lower()):
            a, stop = _find_npc(save, t, len(cue), T.get("gap", 12))
            if a:                                       # a cue word with no one named after it is just a line
                return {"asked": True, "npc": a, "rest": t[stop:].strip(" ,:—-·")}
    return {}


def pc_acts(save, text: str) -> bool:
    """5ค · the PC is the doer in this line: the PC's name or a first-person word at the head of the line (or of a new
    line) or right after a closing quote — "…"ผมเอ่ย · เจนลุกขึ้น. The PC named as the one acted on ("ให้คุโรเอะเดินมา
    หาผม") is not. A name that is only the head of a longer NPC name there is not the PC."""
    T = table()
    t = str(text or "")
    for n in T.get("not") or []:
        t = re.sub(n, " ", t, flags=re.I | re.M)
    pcs = _variants(save, PC)
    firsts = [w for w in T.get("first_person") or []]
    heads = [0] + [m.end() for m in re.finditer(r"[\n\"”」』]\s*", t)]
    npcs = save.npcs()
    for h in heads:
        while h < len(t) and t[h] in " \t":
            h += 1
        hit = next((v for v in pcs if t.startswith(v, h)), None)
        if hit:
            a, v = _who_at(save, t, h, npcs)
            if not (a and len(v) > len(hit)):
                return True
        if any(t[h:h + len(w)].lower() == w.lower() for w in firsts):
            return True
    return False


# ── this turn's camera ──────────────────────────────────────────────────────────────────────────
def decide(save, text: str, turn: int, carry: bool = False) -> dict:
    """Read the line against the mode → {mode, npc, rest, note, why}:
        enter  — the camera goes to npc this turn (rest = the first direction)
        cut    — still away with npc
        back   — /กลับ: the camera comes back, this turn picks up the PC where they were
        pc     — the line is the PC's own act (5ค): back, and the line plays as the PC's turn
        none   — the ordinary turn
    note = a floating line for the screen (a name nobody has · already with the PC · …). Writes the state."""
    db = save.db
    on = state(db)
    if on and (save.where(on["npc"]) or "") == "":         # the one followed is gone (dead · left the world)
        end(db)
        return {"mode": "none", "why": "gone", "note": "gone", "npc": on["npc"]}
    if on and is_back(text):
        end(db)
        return {"mode": "back", "npc": on["npc"], "why": "back"}
    ask = {} if carry else parse_enter(save, text)
    if ask:
        a = ask.get("npc")
        if not a:
            return {"mode": "cut" if on else "none", "npc": on.get("npc"), "note": "no_one", "rest": ""}
        if not save.where(a):
            return {"mode": "cut" if on else "none", "npc": on.get("npc"), "note": "gone_pick", "pick": a}
        if save.where(a) == save.here():
            if on:
                end(db)
            return {"mode": "none", "npc": a, "note": "with_pc", "pick": a}
        start(db, a, turn, doing=on.get("doing") if on else "")
        return {"mode": "enter", "npc": a, "rest": ask.get("rest") or "", "why": "enter"}
    if on and not carry and pc_acts(save, text):
        end(db)
        return {"mode": "pc", "npc": on["npc"], "why": "pc"}
    if on:
        return {"mode": "cut", "npc": on["npc"]}
    return {"mode": "none"}


def away(cut: dict) -> bool:
    """The camera is with someone else this turn (enter · cut)."""
    return bool(cut) and cut.get("mode") in ("enter", "cut")


# ── what the screen shows (CV8) ─────────────────────────────────────────────────────────────────
def commands(mode: str = "") -> list:
    """CV10 · the / menu: [{id, icon, words, pick}] for this mode (when: always · cutaway)."""
    from . import sneak as SNEAK
    T = table()
    out = []
    for c in T["commands"]:
        if c.get("when") == "cutaway" and mode != "cutaway":
            continue
        src = c.get("words_from")
        words = SNEAK.table().get(src) if src == "carry_on" else T.get(src) or c.get("words") or []
        out.append({"id": c["id"], "icon": c.get("icon") or "", "words": list(words), "pick": c.get("pick") or "send"})
    return out


def pickable(save) -> list:
    """/มุมมอง's list: the people the camera can go to — alive somewhere, not with the PC; a stranger keeps the name the
    PC knows them by (the name mask)."""
    from . import reveal as RV
    here = save.here()
    strange = RV.strangers(save)
    out = []
    for a in save.npcs():
        if _left_out(save, a, here):
            continue
        out.append({"id": a, "name": RV.mask(save, save.name(a), strange), "place": save.place_name(save.where(a))})
    return out


def _left_out(save, a, here) -> str:
    """Why `a` is not on /มุมมอง's list: "dead" · "with_you" · "not_ready" (still a skeleton to fill — npcs.waiting, the
    roster's rule, not the raw flag: CUTPEND · or in no place) · "" = pickable."""
    from .wingman import npcs as NP
    card = save.actors.get(a) or {}
    if card.get("dead"):
        return "dead"
    w = save.where(a)
    if w and w == here:
        return "with_you"
    if not w or NP.waiting(save.db, a, card):
        return "not_ready"
    return ""


def why_empty(save) -> str:
    """CUTPEND · the empty menu says which: "nobody" (no one living in the world) · "with_you" (everyone is here) ·
    "not_ready" (someone is elsewhere but not filled / not placed yet) · "" when the list is not empty."""
    here = save.here()
    why = [_left_out(save, a, here) for a in save.npcs()]
    if "" in why:
        return ""
    if "not_ready" in why:
        return "not_ready"
    return "with_you" if "with_you" in why else "nobody"


def modes(db) -> list:
    """CV8 · the modes on now, for the strip over the input: [{id, icon, …}] in a fixed order."""
    from . import store, brain as B, sneak as SNEAK
    from .scene import Save
    save = Save(db)
    out = []
    on = state(db)
    if on:
        out.append({"id": "cutaway", "npc": shown(save, on["npc"]), "place": save.place_name(save.where(on["npc"])),
                    "pc": save.name(PC)})
    held = SNEAK.held(db)
    if held:
        out.append({"id": "held", **held})
    elif B.is_asleep((store.load(db, "actor", PC) or {}).get("values")):
        out.append({"id": "asleep", "pc": save.name(PC)})
    sc = scene(db)
    if sc.get("intimate") and not on:
        out.append({"id": "intimate", "with": ", ".join(shown(save, a) for a in sc.get("with") or [] if a != PC)})
    return out
