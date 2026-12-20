"""v2 UNLK L5 · the effect registry — every knob an unlock may turn (แผน UNLK 2.3). One row per kind: what it takes, how
sure it is (🟢 the machine does it · 🟠 only words for the Narrator), and whether it lasts while the unlock is on
("while" — computed live by the system that owns the value, never written) or happens once when it fires ("once" —
written, the old value remembered so an undo puts it back).

    speed  {v, x, dir: up|down|both}   a value moves ×x (rel axes · intim shame/corrupt/submit/desire)      while
    floor  {v, n}  · cap {v, n}         the value never goes below / above n                               while
    push   {v, n}                       +n (or −n) once                                                     once
    set    {v, value}                   becomes value (a word, a number, a flag) · undo restores the old    once
    unlock {id} · lock {id}             fire another unlock now (a chain) · keep another from firing        once · while
    schedule {what, in_min | day, place?}   a new card on the schedule (an appointment, an event)          once
    beat   {id}                         a plot beat comes due now                                           once
    narrate {text, mode: while|once}    🟠 on the person's card while on (or one turn)                     while · once
    moment {text}                       🟠 the turn it fires: the Narrator writes this moment               once
    mark_off {mark, who?, for?} · mark_on   a special mark goes out and its condition does nothing · it may come on
                                        again by its own condition (MARKSW) · for = unlock (default: back on the
                                        unlock's undo) | forever | {min: n} | {until: <condition>}             once
    routine {slots?, places?, for?}     UNLK2 · the schedule changes while on: places {fn: place} · slots [{days?, from,
                                        to, act | duty {name, text}, at?, if?, drop?}] (the later unlock wins)  while
    home {place} · job {id} · faction {id}   lives somewhere else (home + bed) · another job · another side      while
    know {what, about?} · goal {goal, to?, why?}   a thing they now know (knows.jsonl) · a goal from the catalog  once
    give {item, n?, from?} · take {item, n?, to?}  a thing comes (made, or from someone) · goes (gone, or to them) once
    wear {look}                         puts on a look of their wardrobe now                                  once

Each target value is checked against vars.py (does it exist · does it take this kind). `who` defaults to the unlock's
owner, `to` to its `toward`; the PC's own mind is never a target (เจ้าของใจ PC คือผู้เล่น).
"""
import re

from . import vars as V

KINDS = {
    "speed": {"th": "ขึ้น/ลงเร็วขึ้น ×n", "tier": "green", "mode": "while", "needs": ("v", "x")},
    "floor": {"th": "ไม่ต่ำกว่า n", "tier": "green", "mode": "while", "needs": ("v", "n")},
    "cap": {"th": "ไม่เกิน n", "tier": "green", "mode": "while", "needs": ("v", "n")},
    "push": {"th": "ขยับ +n ครั้งเดียว", "tier": "green", "mode": "once", "needs": ("v", "n")},
    "set": {"th": "ตั้งเป็นค่าใหม่ (ย้อนได้)", "tier": "green", "mode": "once", "needs": ("v", "value")},
    "unlock": {"th": "ปลดล็อกอีกอันต่อ (ลูกโซ่)", "tier": "green", "mode": "once", "needs": ("id",)},
    "lock": {"th": "กันอีกอันไม่ให้ติด", "tier": "green", "mode": "while", "needs": ("id",)},
    "schedule": {"th": "นัด/เหตุการณ์ใหม่ในกำหนดการ", "tier": "green", "mode": "once", "needs": ("what",)},
    "beat": {"th": "ดันบีตพล็อตให้ถึงกำหนดตอนนี้", "tier": "green", "mode": "once", "needs": ("id",)},
    "narrate": {"th": "ข้อความให้ผู้เล่าทำตาม", "tier": "orange", "mode": "while", "needs": ("text",)},
    "moment": {"th": "ฉากรู้ตัวครั้งเดียวตอนติด", "tier": "orange", "mode": "once", "needs": ("text",)},
    # 10-19 MARKSW · an unlock switches a special mark (marks.switch) — who = whose mark (default the owner, anyone may be named)
    "mark_off": {"th": "ปิดป้ายพิเศษ (ดับทันที เงื่อนไขของป้ายไม่ทำงาน)", "tier": "green", "mode": "once", "needs": ("mark",)},
    "mark_on": {"th": "เปิดป้ายพิเศษที่ปิดไว้ (กลับไปรอเงื่อนไขของป้ายเอง)", "tier": "green", "mode": "once", "needs": ("mark",)},
    # 10-20 UNLK2 · the routine and the rest of a life (เจ้านาย: "กิจวัตร เมื่อปลดแล้ว กิจวัตรจะเปลี่ยน … ให้หน้าที่อื่นทำได้ด้วย")
    "routine": {"th": "กิจวัตรเปลี่ยน (ย้ายที่ · เพิ่ม/แทน/ยกเลิกช่วงเวลา · หน้าที่ใหม่)", "tier": "green", "mode": "while", "needs": ()},
    "home": {"th": "ย้ายไปอยู่ที่ใหม่ (บ้าน+ที่นอน · เดินไปเองตามเวลา)", "tier": "green", "mode": "while", "needs": ("place",)},
    "job": {"th": "เปลี่ยนอาชีพ (ตารางตามอาชีพใหม่)", "tier": "green", "mode": "while", "needs": ("id",)},
    "faction": {"th": "เปลี่ยนสังกัด", "tier": "green", "mode": "while", "needs": ("id",)},
    "know": {"th": "รู้เรื่องหนึ่ง (เข้าความจำของคนนี้)", "tier": "green", "mode": "once", "needs": ("what",)},
    "goal": {"th": "มีเป้าหมายใหม่ (ชนิดจากแคตตาล็อก)", "tier": "green", "mode": "once", "needs": ("goal",)},
    # PLANSHORT P6 · an author-named goal with its own steps — the NPC then walks them himself (brain plan source +
    # the Narrator's [DRIVE]); "วางยา" = get_item → go_to_who → use_item, and any other arc the same way
    "intent": {"th": "สร้างเป้าหมายและวิธีให้ลงมือเอง (วางยา · หาทาง · แก้แค้น …)", "tier": "green", "mode": "once",
               "needs": ("title", "steps"),
               "shows": "title, steps: [{kind, who?, place?, n?, hours?, item?, th?}], to?, why?, prio?"},
    "give": {"th": "ได้ของ (สร้างใหม่ หรือรับจากคนอื่น)", "tier": "green", "mode": "once", "needs": ("item",)},
    "take": {"th": "เสียของ (หายไป หรือส่งให้คนอื่น)", "tier": "green", "mode": "once", "needs": ("item",)},
    "wear": {"th": "ใส่ชุดนี้ทันที (ชุดในตู้)", "tier": "green", "mode": "once", "needs": ("look",)},
    # 10-23 MKUL MK3d · a value that is a LIST (traits · lines never crossed · signature): one item in or out while on — read
    # live by the system that owns the list (persona.load · looks.view), never written; an unlock that stays on = for good
    "add": {"th": "เพิ่มเข้ารายการ (ตลอดที่ติด)", "tier": "green", "mode": "while", "needs": ("v", "item")},
    "remove": {"th": "เอาออกจากรายการ (ตลอดที่ติด)", "tier": "green", "mode": "while", "needs": ("v", "item")},
    # BADGEFX 11-12 · a favourite act: while it is on, this person's affinity for one act (give/get) is held at a
    # level — the machine then leans that act in the plans, the want and the card. Read live (unlock.mods), so a badge
    # coming off simply stops holding it; play still lifts it above the floor (affinity grows +1 a turn in the act).
    "like": {"th": "ชอบท่าหนึ่ง (ตลอดที่ติด)", "tier": "green", "mode": "while", "needs": ("act", "side", "level"),
             "shows": "act: <an act id of intimacy.json>, side: give|get|both, level: ชอบ|ชอบมาก|หมกมุ่น"},
}
LIKE_LEVELS = {"ชอบ": 20, "ชอบมาก": 40, "หมกมุ่น": 70}      # the floor in points for each level (0-100 scale)
LIKE_SIDES = {"give": "ฝ่ายให้", "get": "ฝ่ายรับ", "both": "ทั้งให้และรับ"}
for _k, _sh in (("routine", "slots?: [{days?, from, to, act | duty: {name, text}, at?, if?, drop?}], places?: {fn: place}, for?"),
                ("know", "what, about?, src?"), ("goal", "goal, to?, why?"), ("give", "item, n?, from?"), ("take", "item, n?, to?")):
    KINDS[_k]["shows"] = _sh                         # the Wingman's [ENGINE] line: the optional parts too
MARK_KINDS = ("mark_off", "mark_on")
LIST_KINDS = ("add", "remove")
# MKUL MK3c · what a SPECIAL MARK may do to values: only what lasts while it is on and ends with it (a mark goes off on its
# own — a once-effect would stay behind with nothing to undo it)
MARK_EFFECTS = ("speed", "floor", "cap", "add", "remove", "like")    # BADGEFX · a mark may hold a favourite act too
LIFE_KINDS = ("routine", "home", "job", "faction", "know", "goal", "give", "take", "wear", "intent")    # UNLK2 · the PC's too? no — see errors


def _hm_ok(x) -> bool:
    try:
        from .routine import hm
        return 0 <= hm(x) <= 1440
    except Exception:
        return False


def life_errors(e, *, mature=True, cx=None, who=None) -> list:
    """UNLK2 · what is wrong with a routine/home/job/faction/know/goal/give/take/wear effect (checked against the save
    when there is one)."""
    k = e["kind"]
    w = e.get("who") or who
    errs = []
    if w == "pc" and k not in ("know", "give", "take"):
        return [f"{k}: the PC's life is the player's"]
    save = cx.save if cx is not None else None
    if k == "intent":                                    # PLANSHORT P6 · the author's own goal
        from . import shortplan as shortplan              # P7 · as:"plan" uses the short-plan step kinds
        as_plan = e.get("as") == "plan"
        if as_plan:
            steps = shortplan.KINDS
        else:
            from .brain import table as BT
            steps = BT()["goals"]["steps"]
        rows = e.get("steps")
        if not isinstance(rows, list) or not rows:
            return ["intent: steps — a list of steps"]
        if len(rows) > 8:
            return ["intent: at most 8 steps"]
        for s in rows:
            if not isinstance(s, dict) or s.get("kind") not in steps:
                errs.append(f"intent step {s!r}: kind must be one of {' '.join(steps)}")
                continue
            if as_plan:
                if s["kind"] == "act" and not s.get("act"):
                    errs.append("intent step act: needs act")
                continue
            for x in steps[s["kind"]]["needs"]:
                if s.get(x) in (None, ""):
                    errs.append(f"intent step {s['kind']}: needs {x}")
        if e.get("prio") is not None and V.as_num(e.get("prio")) is None:
            errs.append("intent: prio is a number (0-1)")
        if e.get("as") not in (None, "goal", "plan"):
            errs.append("intent: as is goal (a life aim the brain walks) or plan (an intimate short plan, PLANSHORT)")
        return errs
    if k == "routine":
        from .routine import SLOT_ACTS, FNS, DAY_WORDS
        slots, places = e.get("slots") or [], e.get("places") or {}
        if not slots and not places:
            return ["routine: needs slots or places"]
        if not isinstance(slots, list) or not isinstance(places, dict):
            return ["routine: slots is a list · places is {fn: place}"]
        f = e.get("for")
        if f == "forever":
            errs.append("routine: lasts while the unlock is on — leave `undo` out to keep it for good")
        elif f is not None:
            errs += for_errors(f, mature=mature, cx=cx, who=w)
        for fn, p in places.items():
            if fn not in FNS:
                errs.append(f"routine places: {fn!r} is not one of {FNS}")
            if save is not None and p not in save.places:
                errs.append(f"routine places: no place {p!r} on the map")
        for sl in slots:
            if not isinstance(sl, dict):
                errs.append("routine: a slot is not an object")
                continue
            if not _hm_ok(sl.get("from", 0)) or not _hm_ok(sl.get("to", 24)):
                errs.append("routine slot: from/to are \"HH:MM\" (or hours)")
            if sl.get("drop"):
                continue
            act = str(sl.get("act") or ("duty" if sl.get("duty") else ""))
            if act not in SLOT_ACTS:
                errs.append(f"routine slot: act {act!r} is not one of {sorted(SLOT_ACTS)} (a new duty = act duty + duty {{name, text}})")
            if act == "duty" and not str((sl.get("duty") or {}).get("name") or "").strip():
                errs.append("routine slot: a duty needs duty.name")
            at = str(sl.get("at") or "")
            if at and at not in FNS and not at.startswith("with:") and save is not None and at not in save.places:
                errs.append(f"routine slot: at {at!r} is not a place function {FNS}, a place id or with:<id>")
            if at.startswith("with:") and save is not None and at[5:] not in save.actors:
                errs.append(f"routine slot: nobody {at[5:]!r}")
            days = sl.get("days")
            if days not in (None, "all") and save is not None:
                ok = set(DAY_WORDS) | set(DAY_WORDS.values()) | set(V.week_words(cx)) | set(V.daykind_words(cx)) | {"all"}
                for d in (days if isinstance(days, list) else [days]):
                    if str(d) not in ok:
                        errs.append(f"routine slot: day {d!r} is not a weekday of this world or a day kind ({sorted(ok)[:12]})")
            if sl.get("if"):
                from . import cond as C
                errs += ["routine if: " + x for x in C.errors(sl["if"], mature=mature, cx=cx, who=w)]
        return errs
    if save is None:
        return errs
    if k == "home" and e["place"] not in save.places:
        errs.append(f"home: no place {e['place']!r} on the map")
    if k == "job":
        from . import jobs as J
        if e["id"] not in J.world_jobs(save.db):
            errs.append(f"job: no job {e['id']!r} in World/jobs.json")
    if k == "faction":
        from . import factions as FA
        if e["id"] not in FA.all_(save.db):
            errs.append(f"faction: no faction {e['id']!r}")
    if k == "goal":
        from . import goals as GO
        if e["goal"] not in GO.table()["kinds"]:
            errs.append(f"goal: {e['goal']!r} is not a goal kind ({', '.join(sorted(GO.table()['kinds']))[:300]})")
        if e.get("to") and e["to"] not in save.actors:
            errs.append(f"goal: nobody {e['to']!r}")
    if k in ("give", "take"):
        from . import items as I
        if e["item"] not in I.catalog(save.db):
            errs.append(f"{k}: no item kind {e['item']!r} in the world's catalog")
        other = e.get("from") if k == "give" else e.get("to")
        if other and other not in save.actors:
            errs.append(f"{k}: nobody {other!r}")
        n = V.as_num(e.get("n", 1))
        if n is None or n < 1 or n != int(n):
            errs.append(f"{k}: n is a whole number ≥ 1")
    if k == "wear":
        from . import wardrobe as WD
        if e["look"] not in WD.defs(save.db, w):
            errs.append(f"wear: {w} has no look {e['look']!r} in the wardrobe")
    if k == "know" and e.get("about"):
        for a in e["about"] if isinstance(e["about"], list) else [e["about"]]:
            if a not in save.actors:
                errs.append(f"know: about {a!r} — nobody with that id")
    return errs


def for_errors(f, *, mature=True, cx=None, who=None) -> list:
    """MARKSW 1.7 · how long a switch lasts: unlock (default) · forever · {"min": n} · {"until": <condition>}."""
    if f is None or f in ("unlock", "forever"):
        return []
    if isinstance(f, dict) and set(f) == {"min"}:
        return [] if isinstance(f["min"], int) and f["min"] > 0 else ["for: min must be a whole number of minutes above 0"]
    if isinstance(f, dict) and set(f) == {"until"}:
        from . import cond as C
        return ["for until: " + x for x in C.errors(f["until"], mature=mature, cx=cx, who=who)]
    return ['for: "unlock" · "forever" · {"min": n} · {"until": <condition>}']
# what each continuous kind can really turn today (the systems that call unlock.mods) — a value outside is 🔴 for it
# UNLK3 10-20 · every value that moves on its own reads them now (walker · intim · emo · persona · factions · sneak);
# a prefix ending in "." takes the whole family (meter.need.satiety · emo.fear · persona.agree · faction.<id>.rep)
_SPEED = ("rel.", "intim.shame", "intim.corrupt", "intim.pair.submit", "intim.pair.desire", "lewd.pct",
          "meter.", "intim.ar", "intim.exp", "intim.refractory", "emo.", "persona.", "faction.", "sneak.pct",
          "brain.act.",                                  # MKUL MK3f · how much the brain wants one kind of act
          "intim.aff.",                                  # BADGEFX · a badge's `like` holds a favourite act (floor)
          "intim.cl")                                    # WANT W7 · how fast they finish (intim.step_cl · solo_start)
HOOKED = {"speed": _SPEED,
          "floor": _SPEED + ("intim.broken", "skill."),
          "cap": _SPEED + ("intim.broken", "skill.")}
HOOKED["floor"] += ("intim.restraint",)                  # 10-25 RESTRAIN · restraint.base holds it inside an unlock's floor/cap
HOOKED["cap"] += ("intim.restraint",)
# 10-19 LEWD · lewd.pct is read through unlock.mods by lewd.chance (speed = ×x on the %)
REL_AXES_ONLY = True


def hooked(kind: str, path: str) -> bool:
    pre = HOOKED.get(kind)
    if pre is None:
        return True
    if path.startswith("rel."):
        from .rel import AXES
        return path[4:] in AXES
    return path in pre or any(x.endswith(".") and x != "rel." and path.startswith(x) for x in pre)


def errors(e, *, mature=True, has_to=False, ids=(), cx=None, who=None) -> list:
    """What is wrong with one effect before it is saved."""
    if not isinstance(e, dict):
        return ["an effect is not an object"]
    k = e.get("kind")
    spec = KINDS.get(k)
    if not spec:
        return [f"{k!r}: no such effect (ยังไม่มีในเครื่อง)"]
    errs = [f"{k}: needs {x}" for x in spec["needs"] if e.get(x) in (None, "")]
    if errs:
        return errs
    if k in MARK_KINDS:                                  # MARKSW · a mark is words, not a value: anyone's, the PC's too
        w = e.get("who") or who
        if cx is not None and w and e["mark"] not in __import__("web.v2.marks", fromlist=["x"]).defs(cx.save.db, w):
            errs.append(f"{k}: {w} has no special mark {e['mark']!r}")
        return errs + for_errors(e.get("for"), mature=mature, cx=cx, who=w)
    if k in LIFE_KINDS:                                  # UNLK2
        return errs + life_errors(e, mature=mature, cx=cx, who=who)
    if k == "like":                                      # BADGEFX · an act of the registry, a known level, an NPC
        from . import intim as IN
        act = str(e.get("act") or "")
        if act not in (IN.table().get("acts") or {}):
            errs.append(f"like: {act!r} is not an act of the registry (intimacy.json acts)")
        if e.get("side") not in LIKE_SIDES:
            errs.append("like: side is give, get or both")
        if str(e.get("level")) not in LIKE_LEVELS:
            errs.append("like: level is " + " / ".join(LIKE_LEVELS))
        if who == "pc":
            errs.append("like: the PC's own tastes are the player's")
        if not mature:
            errs.append("like: the adult layer is off in this story")
        return errs
    if e.get("who") == "pc" and k not in ("narrate", "moment", "schedule"):
        errs.append(f"{k}: the PC's own values are the player's")
    if "v" in spec["needs"]:
        p = V.info(str(e["v"]))
        if not p:
            return [f"{e['v']}: no such value (ยังไม่มีในเครื่อง)"]
        if k in LIST_KINDS or p["type"] == "list":       # MKUL MK3d · a list takes add/remove, and only a list does
            if (k in LIST_KINDS) != (p["type"] == "list") or k not in p["effects"]:
                return errs + [f"{e['v']}: cannot take {k} (takes: {'/'.join(p['effects']) or 'nothing — read only'})"]
            ws = V.words_of(str(e["v"]), cx)
            if e.get("face") not in (None, ""):          # MARKCARD 12-07 · `face` only on persona.traits, one of the card's faces
                from . import card as _CD
                if str(e["v"]) != "persona.traits" or e["face"] not in _CD.FACES:
                    errs.append(f"{e['v']}: face is one of {' / '.join(_CD.FACES)} (persona.traits only)")
            if str(e["v"]) == "persona.traits":          # MARKCARD 12-07 · a catalog id or the author's own word (≤30 chars)
                it = e.get("item")
                if not isinstance(it, str) or not it.strip() or len(it) > 30:
                    errs.append("persona.traits: item is a word of 1-30 characters (a catalog id or your own)")
                ws = None
            if ws and str(e.get("item")) not in ws:
                errs.append(f"{e['v']}: {e.get('item')!r} is not one of its words ({' '.join(map(str, ws[:30]))})")
            if p["adult"] and not mature:
                errs.append(f"{e['v']}: the adult layer is off in this story")
            return errs
        if cx is not None and not V.known(str(e["v"]), cx, e.get("who") or who):
            errs.append(f"{e['v']}: this person has no such value")
        if k not in p["effects"] or not hooked(k, str(e["v"])):
            errs.append(f"{e['v']}: cannot take {k} (takes: {'/'.join(p['effects']) or 'nothing — read only'})")
        if p["adult"] and not mature:
            errs.append(f"{e['v']}: the adult layer is off in this story")
        if p["per"] == "pair" and not (e.get("to") or has_to):
            errs.append(f"{e['v']}: needs `to`")
        if k == "speed" and (V.as_num(e.get("x")) is None or V.as_num(e["x"]) <= 0):
            errs.append("speed: x must be a number above 0")
        if k in ("floor", "cap", "push") and V.as_num(e.get("n")) is None:
            errs.append(f"{k}: n must be a number")
        if k == "speed" and e.get("dir", "up") not in ("up", "down", "both"):
            errs.append("speed: dir is up, down or both")
    if k in ("unlock", "lock") and ids and e["id"] not in ids:
        errs.append(f"{k}: no unlock {e['id']!r} for this person")
    if k == "schedule" and not (e.get("in_min") is not None or e.get("day")):
        errs.append("schedule: needs in_min or day")
    if k == "narrate" and e.get("mode", "while") not in ("while", "once"):
        errs.append("narrate: mode is while or once")
    return errs


def tier(e) -> str:
    return (KINDS.get((e or {}).get("kind")) or {}).get("tier", "red")


def words(e, save=None) -> str:
    nm = (lambda a: save.name(a) if save and a else a or "")
    k = e.get("kind")
    lab = (V.label(str(e["v"])) + f" [{e['v']}]" if e.get("v") else "") + (f"→{nm(e['to'])}" if e.get("to") else "")
    if k == "speed":
        return f"{lab} {'ขึ้น' if e.get('dir', 'up') == 'up' else 'ลง' if e.get('dir') == 'down' else 'ขึ้นและลง'} ×{e.get('x')}"
    if k in ("floor", "cap"):
        return f"{lab} {'ไม่ต่ำกว่า' if k == 'floor' else 'ไม่เกิน'} {e.get('n')}"
    if k == "push":
        return f"{lab} {'+' if V.as_num(e.get('n')) and V.as_num(e['n']) > 0 else ''}{e.get('n')} ครั้งเดียว"
    if k == "set":
        return f"{lab} = {e.get('value')}"
    if k in LIST_KINDS:
        return f"{lab} {'+' if k == 'add' else '−'} {e.get('item')} (ตลอดที่ติด)"
    if k in ("unlock", "lock"):
        return f"{'ปลดล็อกต่อ' if k == 'unlock' else 'กันไม่ให้ติด'}: {e.get('id')}"
    if k == "schedule":
        return f"นัดใหม่: {e.get('what')}"
    if k == "beat":
        return f"บีตพล็อต {e.get('id')} ถึงกำหนด"
    if k == "narrate":
        return f"🟠 ผู้เล่า{'ตลอดที่ปลดล็อก' if e.get('mode', 'while') == 'while' else 'ครั้งเดียว'}: {e.get('text')}"
    if k == "moment":
        return f"🟠 ฉากตอนติด: {e.get('text')}"
    if k == "routine":
        bits = [f"{fn}→{p}" for fn, p in (e.get("places") or {}).items()]
        for sl in e.get("slots") or []:
            d = sl.get("days")
            when = f"{sl.get('from', 0)}-{sl.get('to', 24)}" + (f" {'/'.join(d) if isinstance(d, list) else d}" if d not in (None, "all") else "")
            what = "ยกเลิก" if sl.get("drop") else ((sl.get("duty") or {}).get("name") or sl.get("act") or "")
            bits.append(f"{when} {what}" + (f" @{sl['at']}" if sl.get("at") else "") + (" (มีเงื่อนไข)" if sl.get("if") else ""))
        return "กิจวัตร: " + " · ".join(bits)
    if k == "home":
        return f"ย้ายไปอยู่ {e.get('place')}"
    if k == "job":
        return f"อาชีพ → {e.get('id')}"
    if k == "faction":
        return f"สังกัด → {e.get('id')}"
    if k == "know":
        return f"รู้ว่า: {e.get('what')}"
    if k == "goal":
        return f"เป้าหมายใหม่: {e.get('goal')}" + (f" →{nm(e['to'])}" if e.get("to") else "") + (f" ({e['why']})" if e.get("why") else "")
    if k == "intent":                                    # PLANSHORT P6
        steps = " → ".join(str((s or {}).get("th") or (s or {}).get("kind")) for s in e.get("steps") or [])
        return f"เป้าหมายของตัวเอง: {e.get('title')}" + (f" →{nm(e.get('to'))}" if e.get("to") else "") + f" ({steps})"
    if k in ("give", "take"):
        o = e.get("from") if k == "give" else e.get("to")
        return (f"{'ได้' if k == 'give' else 'เสีย'} {e.get('item')} ×{e.get('n', 1)}"
                + (f" {'จาก' if k == 'give' else 'ให้'}{nm(o)}" if o else ""))
    if k == "wear":
        return f"ใส่ชุด {e.get('look')}"
    if k == "like":                                      # BADGEFX · the author's words for a favourite act
        from . import intim as IN
        act = str(e.get("act") or "")
        return (f"ชอบ {IN.act_th(act) or act} ({LIKE_SIDES.get(str(e.get('side')), e.get('side'))}) "
                f"ระดับ {e.get('level')} — ตลอดที่ติด")
    if k in MARK_KINDS:
        f = e.get("for") or "unlock"
        how = ({"unlock": "ตามปลดล็อก", "forever": "ถาวร"}.get(f) if isinstance(f, str) else
               f"{f['min']} นาทีในเกม" if "min" in f else "จนกว่าเงื่อนไข")
        return (f"{'ปิด' if k == 'mark_off' else 'เปิด'}ป้ายพิเศษ {e.get('mark')}" + (f" ของ{nm(e['who'])}" if e.get("who") else "")
                + f" ({how})")
    return str(k)


def short(e, save=None) -> str:
    """BADGEFX · one short line for the badge page: the act named, the level word, a long text cut, bracketed ids gone.
    The Wingman still reads `words`."""
    k = (e or {}).get("kind")
    if k == "like":
        from . import intim as IN
        act = str(e.get("act") or "")
        return f"ชอบ {IN.act_th(act) or act} ({LIKE_SIDES.get(str(e.get('side')), e.get('side'))}) ระดับ {e.get('level')}"
    if k == "narrate":
        t = str(e.get("text") or "")
        return "ผู้เล่า: " + (t[:70] + "…" if len(t) > 70 else t)
    if k in ("moment",):
        t = str(e.get("text") or "")
        return "ฉากตอนติด: " + (t[:70] + "…" if len(t) > 70 else t)
    if k == "routine":
        sl = (e.get("slots") or [{}])[0] or {}
        what = "ยกเลิก" if sl.get("drop") else ((sl.get("duty") or {}).get("name") or sl.get("act") or "")
        return "กิจวัตร: " + f"{sl.get('from', '')}-{sl.get('to', '')} {what}".strip() + (f" @{sl['at']}" if sl.get("at") else "")
    if e.get("v") and k in ("speed", "floor", "cap", "push", "set"):   # BADGEFX · short names, no registry notes
        lab = V.short_label(str(e["v"]), save) + (f"→{save.name(e['to'])}" if e.get("to") and save else "")
        if k == "push":
            n = V.as_num(e.get("n"))
            return f"{lab} {'+' if n is not None and n > 0 else ''}{V.show(e.get('n'))} ครั้งเดียว"
        if k == "floor":
            return f"{lab} ≥ {V.show(e.get('n'))}"
        if k == "cap":
            return f"{lab} ≤ {V.show(e.get('n'))}"
        if k == "set":
            return f"{lab} = {V.show(e.get('value'))}"
        return f"{lab} ×{e.get('x')} ({'ขึ้น' if e.get('dir', 'up') == 'up' else 'ลง' if e.get('dir') == 'down' else 'ขึ้น/ลง'})"
    if k == "unlock":
        return "ปลดล็อกต่อ: " + str(e.get("id"))
    if k == "lock":
        return "กันไม่ให้ติด: " + str(e.get("id"))
    s = re.sub(r"\s*\[[^\]]*\]", "", words(e, save))
    return s if len(s) <= 90 else s[:88] + "…"


def engine_lines(mature: bool = True) -> list:
    out = []
    for k, s in KINDS.items():
        hk = [x for x in HOOKED.get(k) or () if x != "rel." and (mature or not x.startswith("intim."))]
        out.append(f"{k} {{{s.get('shows') or ', '.join(s['needs'])}}} — {s['th']} · {'🟢' if s['tier'] == 'green' else '🟠 words only'} · {s['mode']}"
                   + (f" · only on: rel.<axis>" + "".join(f", {x}<id>" if x.endswith(".") else f", {x}" for x in hk) if k in HOOKED else ""))
    return out
