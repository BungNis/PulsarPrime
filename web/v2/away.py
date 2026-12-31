"""10-20 AWAY · someone who leaves the scene on an errand takes real time before they can be back (เจ้านาย: "ไปเอาน้ำ
เทิร์นต่อมามันกลับมาเลย ทั้งที่ไม่ควรจะใช้เวลาแปบเดียว"). The exit label carries `for` (what for) and `min` (how long);
the machine raises it to the floor of the first row whose word is in the errand (data/npc/away.json) · no row and no
min = no hold (they just left, as before).

    Actors/<id>/brain.json   {"away_until", "away_for", "away_to"} — beside bed_until, rewinds with the turn

Till then: off [ELIGIBLE] · an enter label for them is refused · the day's walk does not put them back where the PC is.
The PC going to them finds them (it is only a hold on coming back)."""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "npc" / "away.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def row_of(text) -> dict:
    """The first row with a word in `text` (or {})."""
    low = str(text or "").lower()
    return next((r for r in table()["rows"] if any(w in low for w in r["words"])), {}) if low else {}


def minutes(what, given=None, do=None) -> tuple:
    """→ (minutes, th) · `what` = the label's for (else the cast line's do) · `given` = the label's min (raised to the
    row's floor) · (0, "") = no hold."""
    r = row_of(what) if what else row_of(do)
    n = int(given) if isinstance(given, int) and not isinstance(given, bool) and given > 0 else 0
    n = max(n, int(r.get("min") or 0))
    return min(n, int(table()["max_min"])), str(what or r.get("th") or "")


def mark(db, aid, now_min: int, mins: int, what: str, to: str = None) -> dict:
    from . import brain as B
    st = B.state(db, aid)
    st.update(away_until=int(now_min) + int(mins), away_for=str(what or "")[:60])
    if to:
        st["away_to"] = to
    B.save_state(db, aid, st)
    return st


def until(db, aid, now_min: int) -> int:
    """The minute they may be back (0 = not away)."""
    from . import brain as B
    u = int(B.state(db, aid).get("away_until") or 0)
    return u if u > int(now_min) else 0


def at_home(save, aid, place) -> bool:
    """`place` is their own home or a room of it."""
    from . import atlas as AT, lewd as LW
    h = LW.home_of(save, aid, raw=True)
    return bool(h and place) and h in AT.chain(save, place)


def lodge(save, aid) -> str:
    """ZOMFIX 12-30 · where they stay the nights for now ('' = at home)."""
    from . import brain as B
    p = B.state(save.db, aid).get("lodge")
    return p if p in save.places else ""


def set_lodge(save, aid, place: str = "") -> str:
    """Stay at `place` from now on · their own home (or nothing) ends it. → the place now set."""
    from . import brain as B
    st = B.state(save.db, aid)
    new = "" if not place or at_home(save, aid, place) else place
    if new != (st.get("lodge") or ""):
        st = {k: v for k, v in st.items() if k != "lodge"}
        B.save_state(save.db, aid, dict(st, lodge=new) if new else st)
    return new


def line(save, now_min: int, ids) -> str:
    """[AWAY] for the planner: who is out on an errand and when they can be back."""
    from . import brain as B
    out = []
    for a in ids:
        st = B.state(save.db, a)
        u = int(st.get("away_until") or 0)
        if u > int(now_min):
            from . import intim as IN
            sv = IN.solo_view(save.db, a, now_min)        # PEEK P1f · the hand keeps going off the page, by the clock only
            out.append(f"{a}={save.name(a)} {st.get('away_for') or 'ออกไปทำธุระ'} @{save.where(a)} back ≥ {u // 60 % 24:02d}:{u % 60:02d}"
                       + ((" [solo: just got there, starts next turn" if sv["armed"] else f" [solo: near-finish {sv['cl']}, ~{sv['left']} min left")
                          + " — still at it off the page; it ends only by the clock or if someone walks in / is noticed peeping]" if sv else ""))
    stays = [f"{a}={save.name(a)} @{lodge(save, a)}" for a in ids if lodge(save, a)]
    tail = ("[LODGING] (stay the nights there, not at home, until a `lodge` label brings them back) " + " · ".join(stays)) if stays else ""
    head = ("[AWAY] (left on an errand — not back before that time: no enter, no lines in the scene; the PC may go to them) "
            + " · ".join(out)) if out else ""
    return "\n".join(x for x in (head, tail) if x)
