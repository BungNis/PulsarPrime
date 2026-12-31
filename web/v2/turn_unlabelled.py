"""Labels the Auditor forgot

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import away as AWAY
from . import factions as FACT
from . import goods as GOODS
from . import intim as INTIM
from . import items as ITEMS
from . import law as LAW
from . import powers as POWERS
from . import realm as REALM
from . import restraint as RESTRAIN
from . import reveal as RV
from . import schedule as SCH
from .scene import PC
from fractions import Fraction
from pathlib import Path
import json
import re
from web.engine._host import TURN as H

# ── moved code ──
def _asked(tc, a) -> bool:
    """10-20 AWAY · the player's line is said to `a`: named in it, or the only other person here."""
    save, low = tc.save, str(tc.player_input or "")
    card = save.actors.get(a) or {}
    others = [x for x in (tc.present or []) if x != PC]
    return others == [a] or any(n and len(str(n)) >= 2 and str(n) in low for n in {save.name(a), card.get("short"), card.get("alias")})


_NEED_SAY = {}


def need_say() -> dict:
    """NEEDFIX · data/npc/need_say.json — the player's words for a body act (used only to ASK, never to move a meter)."""
    if "t" not in _NEED_SAY:
        fp = Path(__file__).resolve().parent / "data" / "npc" / "need_say.json"
        _NEED_SAY["t"] = json.loads(fp.read_text(encoding="utf-8"))
    return _NEED_SAY["t"]


def _word_in(text: str, low: str, w: str) -> bool:
    thai = any("฀" <= ch <= "๿" for ch in w)
    return w in text if thai else w.lower() in low


DRESS_WORDS = ("ถอด", "ปลด", "เปิด", "รูด", "ดึง", "หลุด", "เปลือย")   # kept for older callers; DRESS2 reads dress.DETECT_*
GARMENT_WORDS = ("เสื้อ", "กางเกง", "กระโปรง", "ชุด", "ชั้นใน", "บรา", "กางเกงใน", "กกน", "ผ้า", "นุ่ง", "ห่ม", "ซิป", "กระดุม")


def dress_direction(text: str, slots=None):
    """DRESS2 · off / open / on from one bit of prose (the state settles "ดึงขึ้น"), or "" — never a guess."""
    from . import dress as DR
    return DR.resolve_direction(DR.directions(text), slots or {}, DR.slots_named(text))


def dress_unlabelled(tc) -> list:
    """DRESS2 (VOICEFIX DRESSFIX2 extended) · the plan's own beats/cast change a garment but no `dress` label is in it
    → [(who, words, direction)]. Direction comes from the words (off · open = pulled aside/up · on = put back); a
    sentence that names two directions is left alone. The words only ASK: the planner sends the label or takes the
    change out of the beats. วัฒน์ 12-14: *"ลืมเรื่องการถอด หรือถกขึ้นเพื่อเปิดทางไปฉากอื่น"*."""
    from . import dress as DR
    ch = getattr(tc, "checked", None) or {}
    labels = [e for p in (ch.get("labels") or {}).values() for e in p or [] if e.get("t") == "dress"]
    plan = getattr(tc, "auditor_raw", None) or {}
    beats = plan.get("beats") or {}
    text = " ".join(str(beats.get(k) or "") for k in ("start", "mid", "end"))
    present = [a for a in (tc.present or []) if a != PC]
    save = tc.save

    def worth_fix(a, do):
        """The label to ask for, by the words + that person's state — "" when two directions are named or none."""
        from . import dress as DR
        dirs = DR.directions(do)
        if not dirs:
            return ""
        try:
            slots = DR.load(save.db, a)["slots"]
        except Exception:
            return ""
        return DR.resolve_direction(dirs, slots, DR.slots_named(do))

    out = []
    for c in (ch.get("plan") or {}).get("cast") or []:
        a, do = c.get("id"), str(c.get("do") or "")
        if not a or a == PC or a not in present or any(e.get("who") == a for e in labels):
            continue
        d = worth_fix(a, do) if any(g in do for g in GARMENT_WORDS) else ""
        if d:
            out.append((a, do[:60], d))
    pi = str(getattr(tc, "player_input", "") or "")          # DRESS2 · the player's own line undresses/dresses the PC
    if pi and not any(e.get("who") in (PC, None) for e in labels) and any(g in pi for g in GARMENT_WORDS):
        d = worth_fix(PC, pi)
        if d:                                            # a repeated "ถอด" on an already-off PC changes nothing — no repair
            names = DR.slots_named(pi)
            try:
                slots = DR.load(save.db, PC)["slots"]
                if names and ((d in ("off", "open") and all(slots.get(s) in ("off", "none") for s in names))
                              or (d == "on" and all(slots.get(s) == "worn" for s in names))):
                    d = ""
            except Exception:
                pass
        if d:
            out.append((PC, pi[:60], d))
    if not out and len(present) == 1 and not any(e.get("who") == present[0] for e in labels):
        d = worth_fix(present[0], text) if any(g in text for g in GARMENT_WORDS) else ""
        if d:
            out.append((present[0], text[:60], d))
    return out


# CLARITY5 C3 · a held thing the plan's own words put down or put away. "คืน" is left out on purpose ("คืนนี้" is a
# night, not a return) and every hit must also name the thing — so a false word alone never moves a row.
PUT_DOWN_WORDS = ("วาง", "ปล่อย", "ทิ้ง", "พาด", "แขวน", "ตั้ง", "โยน")
PUT_STOW_WORDS = ("เก็บ", "เหน็บ", "ซุก", "ยัด", "ใส่กระเป๋า")


def _name_hit(name: str, src: str) -> bool:
    """The prose names the thing — the full name, or its own opening ("ปืนพกมาตรฐาน" written as "ปืน")."""
    name = str(name or "").strip()
    if not name:
        return False
    if name in src:
        return True
    return any(name[:k] in src for k in range(min(len(name) - 1, 6), 2, -1))


def putdown_unlabelled(tc, led=None, skip_labelled=True) -> list:
    """CLARITY5 C3 · an NPC the ledger has holding something (`hand:`) whose own cast `do` / the beats put it down
    ("วางปืนบนโต๊ะ") while the plan carries no `item` label for them → [(who, what, mode, name)].

    วัฒน์: *"เทิร์นหนึ่งวางปืนไว้บนโต๊ะ ผ่านไป 1-3 ปืนดันกลับมาอยู่ที่เอวเหมือนเดิม"* — `holding_narr` kept telling the page
    "มือขวา: ปืนพก" every turn and [FIXED] forbade the page to invent a held thing, so the page wrote what the state
    said. The state only moves through the label; the words ASK first (repair), the machine moves it if still unlabelled."""
    ch = getattr(tc, "checked", None) or {}
    labels = [e for p in (ch.get("labels") or {}).values() for e in p or [] if e.get("t") == "item"]
    plan = getattr(tc, "auditor_raw", None) or {}
    beats = plan.get("beats") or {}
    btext = " ".join(str(beats.get(k) or "") for k in ("start", "mid", "end"))
    present = [a for a in (tc.present or []) if a != PC]
    if not present:
        return []
    save = tc.save
    led = led if led is not None else ITEMS.ledger_for(save, getattr(tc, "now_min", 0), getattr(tc, "turn", 0))
    cast = {c.get("id"): str(c.get("do") or "") for c in (ch.get("plan") or {}).get("cast") or [] if c.get("id")}
    out = []
    for a in present:
        if skip_labelled and any(e.get("who") == a for e in labels):
            continue
        rows = [r for r in led.box(a)["rows"] if str(r.get("at") or "").startswith("hand:")]
        if not rows:
            continue
        src = cast.get(a) or (btext if len(present) == 1 else "")
        if not src or not any(w in src for w in PUT_DOWN_WORDS + PUT_STOW_WORDS):
            continue
        hits = [(r, led.name(r.get("i") or r["k"], a)) for r in rows if _name_hit(led.name(r.get("i") or r["k"], a), src)]
        if len(hits) != 1:                                # none named, or two things named at once: not our call
            continue
        r, nm = hits[0]
        mode = "drop" if any(w in src for w in PUT_DOWN_WORDS) else "stow"
        out.append((a, r.get("i") or r["k"], mode, nm))
    return out


def putdown_auto(host, tc, bc, led):
    """CLARITY5 C3 · the repair asked and the thing is still in the hand → the machine moves it, because the page
    already wrote it down (drop → place:here · stow → bag). Recorded so the ruler can count how often this fires."""
    for a, what, mode, nm in putdown_unlabelled(tc, led=led, skip_labelled=False):
        if not led.rows(a, what, at=("hand:L", "hand:R", "hand:LR")):
            continue
        ev = {"op": "drop" if mode == "drop" else "unequip", "who": a, "what": what}
        try:
            out = GOODS.run_item(ev, led, bc)
        except ITEMS.Refuse as r:
            host.record({"tag": "v2_item_auto", "turn": tc.turn, "who": a, "what": what, "op": ev["op"],
                         "refused": r.code})
            continue
        tc.change_lines.append(out["line"])
        tc.shown += out.get("shown") or []
        host.record({"tag": "v2_item_auto", "turn": tc.turn, "who": a, "what": what, "op": ev["op"], "name": nm})


def dress_for_act(tc) -> list:
    """CLARITY5 C4 · a sex label whose act needs skin while that body still WEARS the part in the way, and the plan
    carries no dress label for them this turn → [(who, act, slots)]. วัฒน์: *"ตัวละครมักเริ่มทำโดยที่ยังไม่ถอนเสื้อผ้า"*.
    Checked before the labels run, so the repair can still be sent."""
    from . import dress as DR
    from . import intim as INTIM
    ch = getattr(tc, "checked", None) or {}
    dress_labels = [e for p in (ch.get("labels") or {}).values() for e in p or [] if e.get("t") == "dress"]
    evs = [e for p in (ch.get("labels") or {}).values() for e in p or []
           if e.get("t") == "sex" and str(e.get("consent") or "willing") != "resisted"]
    save = tc.save
    out = []
    for ev in evs:
        act = str(ev.get("act") or "")
        need = DR.need_for(act)
        if not need:
            continue
        who, with_ = ev.get("who"), ev.get("with")
        if "all" in (DR.acts_table().get(act) or []):
            targets = [a for a in (who, with_) if a]
        else:
            into = INTIM.penetrated(save, ev) or with_
            targets = [into] if into else []
        for a in targets:
            if any(e.get("who") in (a, None) for e in dress_labels):
                continue
            miss = DR.missing_for(save.db, a, act)
            if miss:
                out.append((a, act, miss))
    return out


def need_unlabelled(tc) -> list:
    """NEEDFIX (2026-11-07) · the player's line says the PC does a body act (need_say.json) and the plan carries no
    `need` label for it → [(act, word)]. The words only ASK: the planner answers whether it really happened this turn.
    This is the reported bug: in 176 real turns the toilet, the bath and the food never moved a meter — the Auditor
    simply never sent the label, and prose that shows a change with no label means the world did not change."""
    rows = (need_say().get("acts") or {})
    text = tc.player_input or ""
    low = text.lower()
    have = {ev.get("act") for p in tc.checked["labels"].values() for ev in p
            if ev.get("t") == "need" and ev.get("who") in (PC, None)}
    out = []
    for act, row in rows.items():
        if act in have:
            continue
        if any(n and n in text for n in row.get("not_words") or []):
            continue
        w = next((x for x in row.get("words") or [] if _word_in(text, low, x)), None)
        if w:
            out.append((act, w))
    return out


def errand_unlabelled(tc) -> list:
    """10-20 AWAY · someone here whose cast line goes on an errand (an away.json word, and a leave word or a room next door
    named) with no exit/move label for them → [(id, what, minutes, room|None)]. Fetching within this room names no room."""
    from . import leave as LV
    ch = tc.checked
    labs = [e for p in ch["labels"].values() for e in p]
    out = []
    for c in (ch.get("plan") or {}).get("cast") or []:
        a, do = c.get("id"), c.get("do")
        if not a or a == PC or a not in (tc.present or []) or any(e.get("who") == a and e.get("t") in ("exit", "move") for e in labs):
            continue
        mins, what = AWAY.minutes(None, None, do)
        if not mins and _asked(tc, a):
            mins, what = AWAY.minutes(None, None, tc.player_input)
        room = LV.named(tc.save, tc.here, do, a) or (LV.named(tc.save, tc.here, tc.player_input, a) if mins else None)
        if mins and (room or LV.read(do) == "leave"):
            out.append((a, what, mins, room))
    return out


def place_unlabelled(tc) -> list:
    """5.10 live run (2026-10-02): "ขึ้นไปที่ห้องพัก" / "ไปที่ตลาด" — the beats walked the PC there with no move label,
    on both towns, and in the 5D/5E runs before (5 of 11 going lines). The machine kept the PC in the hall; the prose
    had left it. The player's line names a place next door and the plan moves nobody there → the places (the reason
    the repair names). [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") == "move" and ev.get("who") == PC for p in ch["labels"].values() for ev in p):
        return []
    if any(r.get("t") == "move" for r in ch["rejected"]):
        return []
    # desync fix (10-12 long run): "เดินลึกเข้าไปในป่า" names no place the machine can read, but the BEATS wrote "มุ่งหน้าไปทาง
    # ป่าหลังเมือง…จนถึงชายป่า" with no move label — six turns of prose in the forest while the game kept the PC at the inn
    b = (getattr(tc, "auditor_raw", None) or {}).get("beats") or {}
    beats = " ".join(str(x) for x in (b.get("start"), b.get("mid"), b.get("end")) if isinstance(x, str))
    return H.go_targets(tc.save, tc.here, tc.player_input) or (beats_go(tc.save, tc.here, beats) if beats else [])


def beats_go(save, here: str, beats: str) -> list:
    """desync fix (10-12) · the plan's own beats take the PC to another place: a going verb, then within `gap` characters a
    known place's WHOLE name (pieces and short aliases are ordinary words in prose) — not after a word in moves.json
    beats_not_go (leaving a place · looking or a road running toward it · waking up to its sound), not where another person
    is the one going ("แล้วแกร์ดออกไปที่…"), not inside what someone says or asks (beats_speech). Only one place, or none.
    Measured on 1,161 logged plans with no move (10-12): 57 asks with the whole name alone → 34 → see STATUS v1indesync."""
    t = H.moves_table()
    low = beats.lower()
    for w in sorted(list(t.get("not_go") or []) + list(t.get("beats_not_go") or []), key=len, reverse=True):
        low = low.replace(w, " " * len(w))
    for w in list(t.get("speech_words") or []) + list(t.get("beats_speech") or []):
        i = low.find(w)
        while i >= 0:
            j = low.find(" ", i + len(w))
            j = len(low) if j < 0 else j
            low = low[:i] + " " * (j - i) + low[j:]
            i = low.find(w, j)
    others = sorted({str(save.name(a)).lower() for a in save.npcs() if save.name(a)}, key=len, reverse=True)
    starts = []
    for v in t["go_verbs"]:
        for i in range(len(low)):
            if low.startswith(v, i) and not any(n and low.rfind(n, max(0, i - len(n) - 12), i) >= 0 for n in others):
                starts.append(i + len(v))
    own = save.place_name(here).lower()
    hits = []
    for p, d in save.places.items():
        nm = str(d.get("name") or "").lower()
        if p == here or len(nm) < int(t["gram"]) or nm in own:
            continue
        if any(any(0 <= j - s0 <= int(t["gap"]) for s0 in starts) for j in range(len(low)) if low.startswith(nm, j)):
            hits.append(p)
    return hits[:1] if len(hits) == 1 else []


def appt_unlabelled(tc):
    """6B live run a (10-02): the beats had pip agree to "3 pm today", marta take the new day and the cancellation, the
    parcel handed over — and not one appt label (6/12). The shape of things/names/moves: a contradiction the machine can
    see in the player's own line, asked once. → (kind, [card ids]) — new · change · done — or None."""
    ch = tc.checked
    if any(ev.get("t") == "appt" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "appt" for r in ch["rejected"]):
        return None
    rule = SCH.table(tc.save.db).get("ask_again") or {}
    low = tc.player_input.lower()
    has = lambda key: any(w in low for w in rule.get(key) or [])
    known = [r for r in SCH.upcoming(tc.save, tc.now_min, "player") if not r.get("virtual")]
    if has("change") and known:
        return ("change", [r["id"] for r in known])
    if has("later") and has("promise"):                  # a new time with someone outranks "done" ("…เพราะต้องไปส่งของ")
        return ("new", [])
    if has("done") and known:
        n = 4
        hit = [r["id"] for r in known if sum(1 for i in range(0, max(1, len(r["what"]) - n + 1)) if r["what"][i:i + n] in low)
               >= int(rule.get("done_grams", 2))]
        if hit:
            return ("done", hit)
    return None


def power_unlabelled(tc) -> list:
    """6E · the PC holds powers, the player's line speaks of using one (a power word, or a held power's name) and the plan
    has no power label (kept or refused) → [the PC's ready powers] to ask about, else []."""
    save = tc.save
    held = (save.actors.get(PC) or {}).get("powers") or []
    if not held:
        return []
    ch = tc.checked
    if any(ev.get("t") == "power" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "power" for r in ch["rejected"]):
        return []
    words = (POWERS.table(save.db).get("ask_again") or {}).get("words") or []
    names = [(POWERS.get(save.db, p) or {}).get("name", "") for p in held]
    if not any(w and w in tc.player_input for w in list(words) + names):
        return []
    return [p for p in held if POWERS.get(save.db, p)]


def realm_unlabelled(tc) -> list:
    """6D · what the player's own line does to the law or a faction, when the plan carries no law/faction label (nor an
    item steal/loot or a wound with `by` — the machine catches those): [kind] of crime · pay · favor · offend · event.
    Only in a world with factions."""
    save = tc.save
    if not FACT.all_(save.db):
        return []
    ch = tc.checked
    labs = [ev for p in ch["labels"].values() for ev in p]
    if any(ev.get("t") in ("law", "faction") for ev in labs) or any(r.get("t") in ("law", "faction") for r in ch["rejected"]):
        return []
    caught = any((ev.get("t") == "item" and ev.get("op") in ("steal", "loot")) or (ev.get("t") == "wound" and ev.get("by"))
                 or (ev.get("t") == "die" and ev.get("by")) for ev in labs)
    low = tc.player_input.lower()
    la, fa = LAW.table(save.db).get("ask_again") or {}, FACT.table(save.db).get("ask_again") or {}
    has = lambda words: any(w in low for w in words or [])
    names = [save.name(a) for f in FACT.all_(save.db) for a in FACT.members(save, f)] \
        + [c.get("name", "") for c in FACT.all_(save.db).values()] + ["ยาม", "สภา", "สมาคม"]
    member_named = any(n and n in tc.player_input for n in names)
    out = []
    if has(la.get("crime")) and not caught and LAW.ruler_of(save, tc.here):
        out.append("crime")
    if has(la.get("pay")) and FACT.wanted(save.db):
        out.append("pay")
    if member_named and has(fa.get("favor")):
        out.append("favor")
    if member_named and has(fa.get("offend")):
        out.append("offend")
    if has(fa.get("event")) and REALM.events(save.db):
        out.append("event")
    if "favor" in out and "crime" in out:         # 6D live d T7: "help the guard catch the THIEF" — the crime word is the
        out.remove("crime")                       # thief's, not the PC's; asked both, the Auditor booked the thief and no favor
    return out


CALL_ASK = re.compile(r"เรียก(?:ผม|ฉัน|ข้า|เรา|หนู|กู|ตัวเอง|พี่|น้อง)?\s*ว่า|call me\b", re.I)
CALL_WORD = re.compile(r"(?:ว่า|call me)\s*[\"“'‘]?([^\s\"”'’.,!?ๆ]{1,20})", re.I)


def call_unlabelled(tc) -> dict:
    """UNLK 9 · the player's line asks someone here to call them by a word, and no `call` label came (nor was one
    refused) → {"word", "who": [ids]} to ask once ({} = nothing to ask)."""
    ch = tc.checked
    if not CALL_ASK.search(tc.player_input or ""):
        return {}
    if any(ev.get("t") == "call" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "call" for r in ch["rejected"]):
        return {}
    here = [a for a in tc.present if a in tc.save.actors]
    named = [a for a in here if tc.save.name(a) and tc.save.name(a).split(" ")[0] in tc.player_input]
    who = named or here
    if not who:
        return {}
    ws = CALL_WORD.findall(tc.player_input)             # the last one is the ask ("stop calling me X, call me Y")
    return {"word": ws[-1] if ws else "", "who": who}


def intimacy_unlabelled(tc) -> list:
    """5F live run a (2026-10-02): with [INTIMACY] in view the Auditor sent no sex label on any of 5 turns that called
    for one — the flirting, and the kiss itself (tone romantic). The same shape as things/names/moves: a contradiction
    the machine can see, asked once. → the adults here it could be with ([] = nothing to ask)."""
    save, ch = tc.save, tc.checked
    if not INTIM.mature(save) or not INTIM.adult(save, PC, tc.now_min):
        return []
    if any(ev.get("t") == "sex" for p in ch["labels"].values() for ev in p) or any(r.get("t") == "sex" for r in ch["rejected"]):
        return []
    rule = INTIM.table().get("ask_again") or {}
    low = tc.player_input.lower()
    if not (any(w in low for w in rule.get("words") or []) or (ch.get("plan") or {}).get("tone", {}).get("mode") in (rule.get("tones") or [])):
        return []
    return [a for a in tc.present if a in save.actors and INTIM.adult(save, a, tc.now_min)]


def solo_unlabelled(tc) -> list:
    """CLIMAX C5 · someone gives in a sex label (her hand/mouth on him) and the player's line or her own cast line says she
    touches herself too (climax.solo_words) — but no solo label for her → [ids] to ask once (her near-finish climbs from
    her own hand only through that label)."""
    save, ch = tc.save, tc.checked
    if not INTIM.mature(save) or not INTIM.adult(save, PC, tc.now_min):
        return []
    labs = [ev for p in ch["labels"].values() for ev in p if ev.get("t") == "sex"]
    if not labs:
        return []
    words = INTIM.ctable().get("solo_words") or []
    cast = {c.get("id"): c for c in ch["plan"].get("cast") or [] if isinstance(c, dict)}
    solo = {ev.get("who") for ev in labs if ev.get("who") == ev.get("with")}
    out = []
    for a in sorted(INTIM.givers_of([("sex", ev) for ev in labs], save)):
        if a in solo or not INTIM.adult(save, a, tc.now_min):
            continue
        text = " ".join([tc.player_input or "", str((cast.get(a) or {}).get("do") or "")]).lower()
        if any(w in text for w in words):
            out.append(a)
    return out


def trigger_unlabelled(tc) -> list:
    """PACE (pacerate 10-12): the player's line has a trigger's words (triggers.list.*.words) and an adult here has that
    trigger on their card (a like or an off), but no arouse/sex label for them carries it (or its mirror) → [(who, id)]
    to ask once. Live (DeepSeek, synthetic save): with the card and [TRIGGERS] in view the Auditor labelled 1 of 5 such
    turns — the first stare, then never the closeness, the scent, the second stare. [] = nothing to ask; a refused
    arouse/sex label this turn = nothing to ask (the machine already said no)."""
    save, ch = tc.save, tc.checked
    if not INTIM.mature(save) or not INTIM.adult(save, PC, tc.now_min):
        return []
    if any(r.get("t") in ("arouse", "sex") for r in ch["rejected"]):
        return []
    L = INTIM.table()["triggers"]["list"]
    low = (tc.player_input or "").lower()
    hit = [i for i, sp in L.items() if any(w in low for w in sp.get("words") or [])]
    # TRUEHEART 12-27 · an ordinary scene has no triggers to ask about — but being seduced is how a scene begins
    if not INTIM.scene_open(save, [PC] + list(tc.present), tc.now_min) and not any(
            ev.get("t") == "sex" and INTIM.sexual(ev, save, tc.now_min) for p in ch["labels"].values() for ev in p):
        hit = [i for i in hit if i == "seduced"]
    if not hit:
        return []
    labs = [ev for p in ch["labels"].values() for ev in p if ev.get("t") in ("arouse", "sex")]
    dest = next((ev.get("to") for p in ch["labels"].values() for ev in p if ev.get("t") == "move" and ev.get("who") == PC), None)
    out = []
    for a in list(dict.fromkeys(list(tc.present) + (save.present(dest) if dest else []))):   # + whoever the PC walks to
        if a == PC or a not in save.actors or not INTIM.adult(save, a, tc.now_min):
            continue
        b = INTIM.body(save.db, a)
        for i in hit:
            if i not in (b.get("likes") or {}) and i not in (b.get("offs") or {}) \
                    and not (i == "seduced" and RESTRAIN.applies(save, a, tc.now_min)):   # RESTRAIN · every adult has a restraint
                continue
            ids = {i, L[i].get("mirror")}
            if any(ev.get("cause") in ids and a in (ev.get("who"), ev.get("with")) for ev in labs):
                continue
            out.append((a, i))
    return out


def names_unlabelled(tc) -> list:
    """The player asks a name, the plan reveals nobody, and someone here is still nameless to the PC (a card the PC
    has no name for, or an unnamed extra in the cast) → who could be meant. [] = nothing to ask."""
    ch = tc.checked
    if any(ev.get("t") in ("reveal", "promote") for p in ch["labels"].values() for ev in p):
        return []
    low = tc.player_input.lower()
    if not any(w in low for w in RV.table().get("name_ask_words") or []):
        return []
    who = [a for a in tc.present if RV.pc_name(tc.save, a) is None]
    who += [c["role"] for c in (ch.get("plan") or {}).get("cast") or [] if not c.get("id") and c.get("role")]
    return list(dict.fromkeys(who))


def _put_value(save, who, vid, new_fn):
    """STATFREEZE 12-21 · write one actor value through the state store → (before, after) | None when no state / no such value."""
    from . import store
    from .values import num
    st = store.load(save.db, "actor", who)
    if not st or vid is None or st["values"].get(vid) is None:
        return None
    old = num(st["values"][vid])
    new = max(Fraction(0), new_fn(old))
    st["values"][vid] = new
    store.save(save.db, st)
    return old, new
