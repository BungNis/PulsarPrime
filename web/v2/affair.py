"""AFFAIR 12-30 (docs/plans/แผนแจ้งเตือนสลับมุมมอง (AFFAIR 12-30).md) — เจ้านาย: "เมื่อตัวละครที่เรามาร์คไว้เริ่มมีเซ็กซ์นอกจากเรา
ให้แจ้งเตือนเพื่อสลับมุมมองได้".

    _Durable/affair_marks.json  {"on": [ids]}   the hearts the player pressed — not story: an undo leaves them
    Turn/affair.json            {"open": [{id, who, to, consent, act, place, at, until, turn, told, watched, done, closed}]}

An act between two NPCs that would have happened off the page (restraint.offscreen) and takes in a marked person waits here
instead: the turn's end tells the player (chip: watch · let it be). Watched = the turn is told from its beginning at the game
clock as it stands, and from there the page decides. Not watched by `until` = it happens off the page by the same tables as
ever, and the PC knows nothing but the traces. One that began long before the turn's end (a skip) is over: told in one line."""
from pathlib import Path

from .scene import read, write, PC

MARKS = ("_Durable", "affair_marks.json")
STATE = ("Turn", "affair.json")
WAIT_MIN = 30          # game minutes the chip stands
FRESH_MIN = 90         # began longer ago than this when the turn ends = already over
KEPT = 40


# ── the hearts ───────────────────────────────────────────────────────────────
def marks(db) -> list:
    return [str(a) for a in (read(Path(db).joinpath(*MARKS), {}) or {}).get("on") or []]


def may_mark(save, aid: str, now_min: int) -> bool:
    from . import intim as IN
    return aid != PC and aid in save.actors and IN.mature(save) and IN.adult(save, aid, now_min)


def set_mark(save, aid: str, on: bool, now_min: int) -> bool:
    """→ is the heart on now."""
    have = marks(save.db)
    on = bool(on) and may_mark(save, aid, now_min)
    new = [a for a in have if a != aid] + ([aid] if on else [])
    if new != have:
        fp = Path(save.db).joinpath(*MARKS)
        fp.parent.mkdir(parents=True, exist_ok=True)
        write(fp, {"on": new})
    return on


# ── the ones waiting ─────────────────────────────────────────────────────────
def rows(db) -> list:
    return list((read(Path(db).joinpath(*STATE), {}) or {}).get("open") or [])


def _save(db, rs):
    over = lambda e: e["done"] and e["closed"]
    write(Path(db).joinpath(*STATE), {"open": [e for e in rs if over(e)][-KEPT:] + [e for e in rs if not over(e)]})   # a waiting one is never dropped


def _mark(db, eid, **kv):
    rs = rows(db)
    for e in rs:
        if e["id"] == eid:
            e.update(kv)
    _save(db, rs)


def hold(save, a, x, consent, act, at: int, turn: int, record=None) -> dict:
    """`a` and `x` are about to begin off the page. A marked one among them, and the act is sex → it waits: the entry ·
    {} = nobody is watching over them, let it happen as ever."""
    if act != "sex" or not {a, x} & set(marks(save.db)) or save.where(a) == save.here():
        return {}
    rs = rows(save.db)
    for e in rs:
        if {e["who"], e["to"]} == {a, x} and not e["done"]:
            return e
    e = {"id": f"af{int(turn)}_{int(at)}_{a}_{x}", "who": a, "to": x, "consent": consent, "act": act, "place": save.where(a),
         "at": int(at), "until": 0, "turn": int(turn), "told": False, "watched": False, "done": False, "closed": False}
    _save(save.db, rs + [e])
    if record:
        record({"tag": "v2_affair", "op": "open", "turn": turn, "who": a, "to": x, "consent": consent, "at": int(at)})
    return e


def _over(save, e) -> bool:
    from . import lifecycle as LC
    return any(LC.is_dead(save.db, y) or not save.where(y) for y in (e["who"], e["to"]))


def settle(save, e, seed: str, turn: int, record=None) -> dict:
    """Nobody watched: it happened off the page when it began, by the tables (trace · secret · cost · law)."""
    from . import restraint as RS
    out = {"why": "gone"} if _over(save, e) else \
        RS.act_offpage(save, e["who"], e["to"], e["consent"], int(e["at"]), seed, turn, record=record, act=e["act"], place=e["place"])
    _mark(save.db, e["id"], done=True)
    if record:
        record({"tag": "v2_affair", "op": "off", "turn": turn, "who": e["who"], "to": e["to"], "why": out.get("why")})
    return out


def due(save, now_min: int, seed: str, turn: int, keep: str = "", record=None):
    """① of a turn: told, and its time is up → off the page. `keep` = the one the camera goes to this turn: hers waits."""
    for e in rows(save.db):
        if e["told"] and not e["done"] and int(e["until"]) <= int(now_min) and keep not in (e["who"], e["to"]):
            settle(save, e, seed, turn, record)


def let(db, eid: str) -> bool:
    """The player pressed "let it be" on this chip: another one waiting for the same person comes first."""
    if not any(e["id"] == eid and not e["done"] for e in rows(db)):
        return False
    _mark(db, eid, let=True)
    return True


def watch(save, npc: str, turn: int, record=None):
    """The camera is with `npc` this turn: the one waiting that takes them in begins on the page → (id, line, names) for the
    turn's must-hold beats · None. Done here: from now on what happens between them is what the page says."""
    from . import intim as IN
    mine = [e for e in reversed(rows(save.db)) if npc in (e["who"], e["to"]) and e["told"] and not e["done"]]   # the chip on top is the newest
    e = next((e for e in mine if not e.get("let")), mine[0] if mine else None)                                  # … not one the player let be
    if not e:
        return None
    _mark(save.db, e["id"], done=True, watched=True)
    if _over(save, e):
        return None
    a, x = e["who"], e["to"]
    other = x if npc == a else a
    if save.where(other) != save.where(npc):
        save.set_where(other, save.where(npc))
    how = {"willing": f"{save.name(x)}เต็มใจ", "pressed": f"{save.name(x)}ถูกกดดัน ไม่ได้เต็มใจ",
           "forced": f"{save.name(x)}ไม่ยอม", "asleep": f"{save.name(x)}หลับอยู่"}.get(e["consent"], "")
    if record:
        record({"tag": "v2_affair", "op": "watch", "turn": turn, "who": a, "to": x, "consent": e["consent"]})
    return (f"affair:{a}", f"{save.name(a)}กับ{save.name(x)}กำลังจะเริ่มมีอะไรกันที่{save.place_name(save.where(npc))} ({how}) — เล่าตั้งแต่ต้น "
            f"ตอนที่ยังไม่ถึงขั้นนั้น · เมื่อถึงแล้วใช้ป้าย sex who={a} with={x} consent={e['consent']} · {save.name(PC)}ไม่อยู่และไม่รู้",
            (save.name(a), save.name(x)))


# ── what the screen gets ─────────────────────────────────────────────────────
def floats(tc, record=None) -> list:
    """The turn's end: a new one that has just begun → the chip · one that began long ago (a skip) → it is over, one line."""
    from . import reveal as RV
    save, now, out = tc.save, int(tc.now_after), []
    shown = lambda y: RV.pc_name(save, y) or RV.alias(save, y) or "ใครบางคน"
    for e in rows(save.db):
        if e["told"] or e["done"]:
            continue
        a, x = e["who"], e["to"]
        mine = next((y for y in (x, a) if y in marks(save.db)), x)     # the marked one is the one the line is about
        other = a if mine == x else x
        icon = "💗" if e["consent"] == "willing" else "⚠️"
        if _over(save, e) or save.where(mine) == save.here():
            settle(save, e, tc.seed, tc.turn, record)
        elif now - int(e["at"]) > FRESH_MIN:
            settle(save, e, tc.seed, tc.turn, record)
            t = int(e["at"]) % 1440
            out.append({"type": "affair", "id": e["id"], "past": True, "text": f"{icon} {shown(mine)} อยู่กับ {shown(other)} ตอน {t // 60:02d}:{t % 60:02d}"})
        else:
            _mark(save.db, e["id"], told=True, until=now + WAIT_MIN)
            out.append({"type": "affair", "id": e["id"], "icon": icon, "npc": mine, "to": other,
                        "text": f"{icon} {shown(mine)} กำลังอยู่กับ {shown(other)}",
                        "cmd": f"/มุมมอง {RV.pc_name(save, mine) or save.name(mine)}"})
    return out


def closes(tc) -> list:
    """Watched or over → its chip goes, once."""
    out = []
    for e in rows(tc.save.db):
        if e["done"] and not e["closed"]:
            _mark(tc.save.db, e["id"], closed=True)
            if e["told"]:
                out.append({"type": "affair_close", "id": e["id"]})
    return out
