"""v2 · Wingman skill plot/plot_check (8E-E4 · /ตรวจพล็อต) — KIND "read": what in the plot cannot work as written, each
with the skill that fixes it — a role naming nobody in the save · a role whose person is already dead (play will adapt or
drop it) · a condition pointing at nothing · a timed beat with no card · a beat in an arc that does not exist · feeds that
loop · a pillar (lock) beat with no condition (nothing can ever tell it went wrong). No model, no cards."""
from pathlib import Path

ID = "plot_check"
ROOM = "plot"
KIND = "read"
NAME = {"th": "ตรวจพล็อต", "en": "check plot"}
GROUP = {"th": "วิเคราะห์", "en": "Analyze"}
DESC = {"th": "ข้อที่ใช้ไม่ได้ (ผู้รับบทไม่มี/ตายแล้ว · เงื่อนไขชี้ของไม่มี · ไม่มีการ์ด · วนกัน) + สกิลที่แก้",
        "en": "what cannot work (missing/dead actors · conditions on nothing · no card · loops) + the fix"}
READS = []
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []


def problems(db) -> list:
    from web.v2 import plot as PL, schedule as SCH, lifecycle as LC
    from web.v2.scene import Save
    s = Save(Path(db))
    arcs, beats, st = PL.load_arcs(s.db), PL.load_beats(s.db), PL.load_state(s.db)
    act = SCH.active(s.db)
    out = []
    add = lambda lvl, th, en, fix: out.append({"level": lvl, "th": th, "en": en, "fix": fix})
    known = lambda x: x == "pc" or x in s.actors or x in s.places or bool(PL.FA_get(s.db, x))
    for bid, b in sorted(beats.items()):
        if PL.state_of(st, bid) in PL.DECIDED:
            continue
        tag = f"{bid} \"{str(b.get('what'))[:40]}\""
        if b["arc"] not in arcs["arcs"]:
            add("yellow", f"{tag}: อยู่ในภาค {b['arc']} ที่ไม่มี", f"{tag}: in arc {b['arc']}, which does not exist", "plot/arcline")
        for r, x in (b.get("role") or {}).items():
            if not known(x):
                add("yellow", f"{tag}: ผู้รับบท {r} = {x} ไม่มีในเซฟ", f"{tag}: role {r} = {x} is not in the save", "npc/identity")
            elif x in s.actors and LC.is_dead(s.db, x):
                add("yellow", f"{tag}: {s.name(x)} ({r}) ตายแล้ว — ตอนเล่นจะหาคนแทนหรือตัดบีต", f"{tag}: {x} ({r}) is dead — play will swap or drop it", "plot/arcline")
        for c in b.get("conds") or []:
            x = c.get("who") or c.get("actor") or c.get("place") or c.get("faction")
            if x and not known(x):
                add("yellow", f"{tag}: เงื่อนไข {c.get('c')} ชี้ไปที่ {x} ซึ่งไม่มี", f"{tag}: condition {c.get('c')} on {x}, which does not exist", "plot/arcline")
        w = b.get("when") or {}
        if (w.get("day") or w.get("or_cond")) and not b.get("far") and not b.get("backup_for") and f"pb_{bid}" not in act:
            add("yellow", f"{tag}: มีวัน/เงื่อนไขแต่ไม่มีการ์ดนัดหมาย (ตอนเล่นจะไม่เกิด)", f"{tag}: timed but has no card (it will never happen in play)", "plot/arcline")
        if b.get("hard") == "lock" and not b.get("conds"):
            add("yellow", f"{tag}: บีตหลักไม่มีเงื่อนไข — เครื่องจะไม่รู้เลยว่าเรื่องเบี่ยง", f"{tag}: a pillar with no condition — the machine can never tell it went wrong", "plot/arcline")
    # TRUEHEART 12-27 ฉ4 · what the days say and what the cards say · too much in one afternoon
    due = sorted((int(act[f"pb_{b}"]["due_min"]), b) for b in beats if (act.get(f"pb_{b}") or {}).get("due_min") is not None and PL.state_of(st, b) not in PL.DECIDED)
    for n, (m, b) in enumerate(due):
        d = int((beats[b].get("when") or {}).get("day") or 0)
        late = next((x for m2, x in due[n + 1:] if d and 0 < int((beats[x].get("when") or {}).get("day") or 0) < d), None)
        if late:
            add("yellow", f"{b} มาก่อน {late} ทั้งที่ตั้งวันไว้ทีหลัง — ผลอาจมาก่อนเหตุ", f"{b} comes before {late}, which was given an earlier day", "plot/arcline")
        if n >= 2 and m - due[n - 2][0] <= 6 * 60:
            add("yellow", f"{due[n - 2][1]} · {due[n - 1][1]} · {b} อยู่ในช่วงหกชั่วโมงเดียวกัน", f"{due[n - 2][1]} · {due[n - 1][1]} · {b} fall within the same six hours", "plot/arcline")
    seen, path = set(), []
    def walk(x):
        if x in path:
            return path[path.index(x):] + [x]
        if x in seen or x not in beats:
            return None
        seen.add(x); path.append(x)
        for y in beats[x].get("feeds") or []:
            loop = walk(y)
            if loop:
                return loop
        path.pop()
        return None
    for bid in sorted(beats):
        loop = walk(bid)
        if loop:
            add("red", "บีตวนกัน: " + " → ".join(loop), "beats loop: " + " → ".join(loop), "plot/arcline")
            break
    return out


def answer(db, ctx: dict) -> str:
    from web.v2 import plot as PL
    lang = (ctx or {}).get("lang") if (ctx or {}).get("lang") in ("th", "en") else "th"
    if not PL.has_plot(db):
        return "ยังไม่มีพล็อต" if lang == "th" else "No plot yet"
    pb = problems(db)
    if not pb:
        return "✓ " + ("พล็อตไม่มีข้อติด" if lang == "th" else "Nothing in the plot is broken")
    from web.v2.wingman import registry as R
    reg = R.load()
    def name(fix):
        room, _, sid = fix.partition("/")
        sk = (reg.get(room) or {}).get(sid)
        return ((sk.name or {}).get(lang) if sk else None) or sid
    return "\n".join([f"**{'ตรวจพล็อต' if lang == 'th' else 'Plot check'}** · {len(pb)}"] +
                     [f"- {'🔴' if p['level'] == 'red' else '🟡'} {p[lang]} → `/{name(p['fix'])}`" for p in pb])
