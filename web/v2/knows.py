"""v2 phase 5 · 5E.3 — what each person knows, and how news travels (แผน NPC มาตรฐาน 8 · plan v2 เฟส 5 5E.3).

    World/facts.jsonl          the truth, one line per thing that happened that people may come to know:
                               {"id", "t_min", "kind", "about": [ids], "what", "weight": big|small}
    Actors/<id>/knows.jsonl    what THIS person knows — append-only: {"f", "src": saw|heard|rumor|guess, "from", "conf",
                               "t_min", "twist"} — a later, surer line about the same fact supersedes an earlier one
    data/npc/knows.json        how sure each source is · how news spreads (bond → speed) · twisting by the teller's
                               traits · forgetting (small things fade from mind — the data is never deleted)

In the scene = they know (5E.3: awake and present; asleep or not there = not). Off the scene a big fact travels along
the social graph at each day boundary, one teller to the people they are close to; a gossip twists it more, an honest
person tells it straight (เคาะ ค). Only NPCs carry it — the PC hears it when someone tells them in a scene (a `tell`
label), and the Narrator never gets a fact nobody there knows.
"""
import hashlib
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, PC

DATA = Path(__file__).resolve().parent / "data" / "npc" / "knows.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


_ROWS = {}         # CHRONICLE 12-29 · path → (stamp, rows): a skip read facts.jsonl whole 2,663 times in 3 days (3/4 of its time)
_ROWS_MAX = 400


def _stamp(fp: Path):
    try:
        s = fp.stat()
    except FileNotFoundError:
        return None
    return s.st_ino, s.st_mtime_ns, s.st_size


def _jsonl(fp: Path) -> list:
    """The file's rows, parsed once per version of the file (every write here is an atomic replace: new inode, new stamp —
    an undo or a restored snapshot too). The rows are shared: read them, never edit one in place."""
    k, st = str(fp), _stamp(fp)
    if st is None:
        _ROWS.pop(k, None)
        return []
    hit = _ROWS.get(k)
    if hit and hit[0] == st:
        return list(hit[1])
    rows = [json.loads(l) for l in fp.read_text(encoding="utf-8").splitlines() if l.strip()]
    if _stamp(fp) == st:                                 # not replaced while it was being read
        while len(_ROWS) >= _ROWS_MAX:
            _ROWS.pop(next(iter(_ROWS), None), None)
        _ROWS[k] = (st, rows)
    return list(rows)


def _append(fp: Path, rows: list):
    """Append-only, one atomic rewrite (a torn line would poison every later read)."""
    from web.engine.storage import _atomic_write_path
    fp.parent.mkdir(parents=True, exist_ok=True)
    had, st0 = _ROWS.get(str(fp)), _stamp(fp)
    old = fp.read_bytes() if fp.exists() else b""
    new = old + "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in rows).encode("utf-8")
    _atomic_write_path(fp, lambda f: f.write(new))
    st1 = _stamp(fp)
    if had and had[0] == st0 and st1 and st1[2] == len(new):      # the parsed rows grow with the file (through JSON: what a re-read gives)
        _ROWS[str(fp)] = (st1, had[1] + [json.loads(json.dumps(r, ensure_ascii=False)) for r in rows])


def facts_fp(db):
    return Path(db) / "World" / "facts.jsonl"


_BATCH = {}        # LIVINGWORLD W2 · str(db) → {"n": rows on disk, "rows": pending} while a day pass batches its facts


_BY_ID = {}        # str(facts file) → (stamp, {id: fact})


def _facts_ro(db) -> dict:
    """`facts` without the copy, for a reader in a loop: never written to by the caller."""
    if (_BATCH.get(str(db)) or {}).get("rows"):
        return facts(db)
    fp = facts_fp(db)
    k, st = str(fp), _stamp(fp)
    hit = _BY_ID.get(k)
    if hit and st and hit[0] == st:
        return hit[1]
    out = {f["id"]: f for f in _jsonl(fp)}
    if st and _stamp(fp) == st:
        _BY_ID.clear()                                   # one campaign at a time is played
        _BY_ID[k] = (st, out)
    return out


def facts(db) -> dict:
    out = {f["id"]: f for f in _jsonl(facts_fp(db))}
    for f in (_BATCH.get(str(db)) or {}).get("rows") or []:
        out[f["id"]] = f
    return out


def add_fact(db, kind: str, about: list, what: str, weight: str, t_min: int, turn: int) -> dict:
    b = _BATCH.get(str(db))
    n = (b["n"] + len(b["rows"])) if b is not None else len(_jsonl(facts_fp(db)))
    f = {"id": f"f{int(turn)}_{n + 1}", "t_min": int(t_min), "kind": kind, "about": list(about), "what": str(what)[:160],
         "weight": weight if weight in ("big", "small") else "small", "turn": int(turn)}
    if b is not None:
        b["rows"].append(f)
    else:
        _append(facts_fp(db), [f])
    return f


class batch:
    """LIVINGWORLD W2 · a day pass makes up to ~25 facts: one append instead of a whole-file rewrite (and re-count) each —
    the file only grows, so per-fact rewrites made a long game quadratic. Same ids, same bytes as one-by-one."""
    def __init__(self, db):
        self.k = str(db)
        self.db = db

    def __enter__(self):
        if self.k in _BATCH:                              # nested: the outer one flushes
            self.k = None
            return self
        _BATCH[self.k] = {"n": len(_jsonl(facts_fp(self.db))), "rows": []}
        return self

    def __exit__(self, *exc):
        if self.k is None:
            return False
        b = _BATCH.pop(self.k)
        if b["rows"]:
            _append(facts_fp(self.db), b["rows"])
        return False


def _fp(db, aid):
    return Path(db) / "Actors" / aid / "knows.jsonl"


def lines(db, aid) -> dict:
    """{fact id: the surest line this person holds about it}."""
    out = {}
    for r in _jsonl(_fp(db, aid)):
        if r.get("forgot"):                              # PEEK P4 · a forget power: gone from mind (the row stays on disk)
            out.pop(r["f"], None)
            continue
        cur = out.get(r["f"])
        if cur is None or int(r["conf"]) > int(cur["conf"]):
            out[r["f"]] = r
    return out


def learn(db, aid, fid: str, src: str, t_min: int, *, frm=None, conf=None, twist=0) -> bool:
    """`aid` comes to know fact `fid`. False = they already held it at least as surely."""
    conf = int(table()["src_conf"][src] if conf is None else conf)
    cur = lines(db, aid).get(fid)
    if cur and int(cur["conf"]) >= conf:
        return False
    _append(_fp(db, aid), [{"f": fid, "src": src, "from": frm, "conf": conf, "t_min": int(t_min), "twist": int(twist)}])
    return True


def forget_since(db, aid, since_min: int) -> int:
    """PEEK P4 · a forget power: every fact `aid` came to know at or after since_min leaves their mind (a tombstone row —
    append-only, nothing deleted). → how many."""
    gone = [f for f, r in lines(db, aid).items() if int(r.get("t_min") or 0) >= int(since_min)]
    if gone:
        _append(_fp(db, aid), [{"f": f, "forgot": True, "t_min": int(since_min)} for f in sorted(gone)])
    return len(gone)


def recalled(db, aid, now_min: int) -> list:
    """What comes to mind now: everything big, small things only while fresh (8 · the data stays, the mind forgets).
    → [(fact, line)] newest first."""
    fs = _facts_ro(db)
    keep = int(table()["forget_small_days"]) * 1440
    out = [(fs[f], r) for f, r in lines(db, aid).items() if f in fs
           and (fs[f]["weight"] == "big" or int(now_min) - int(r["t_min"]) <= keep)]
    out.sort(key=lambda x: (-int(x[1]["t_min"]), x[0]["id"]))
    return out


def witness(save, fact: dict, people, t_min: int, *, asleep=()) -> list:
    """Everyone here and awake sees it (the PC too — the PC's file is what the PC has seen or been told)."""
    got = []
    for a in dict.fromkeys(people):
        if a in asleep or (a != PC and a not in save.actors):
            continue
        if learn(save.db, a, fact["id"], "saw", t_min):
            got.append(a)
    return got


def _u(*parts) -> Fraction:
    h = hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).digest()[:8]
    return Fraction(int.from_bytes(h, "big"), 2 ** 64)


def spread(save, day: int, seed: str, settle: bool = False, to_pc: bool = False) -> list:
    """A day boundary: each person passes their big news to the people they are close to — chance = bond × share ×
    how talkative the teller is; the hearer's line is a rumor, less sure, and twisted when the teller twists.
    → [(teller, hearer, fact id)]. Seeded per (fact, teller, hearer, day): a replay spreads the same way.
    `settle` (a time skip): the pairs read are written back once a month behind (rel.settle — same numbers, no re-tick from day 0).
    `to_pc` (a time skip): the PC hears too, by the same rule (the teller's bond with the PC) — in a turn the PC hears in the
    scene, but through a skip nothing else would ever reach them (6C ④: 60 days of a quarrel, a news card with no one in it)."""
    from . import rel as REL, persona as P
    t = table()["spread"]
    fs = facts(save.db)
    out = []
    for teller in save.npcs():
        mine = [(f, r) for f, r in recalled(save.db, teller, day * 1440) if f["weight"] == "big"]
        if not mine:
            continue
        p = P.load(save.db, teller)
        talk = P.mult(p, ["social"])
        twist_x = Fraction(1)
        for tid in p["traits"]:
            x = (p["_known"].get(tid) or {}).get("rumor_twist")
            if x is not None:
                twist_x *= Fraction(str(x))
        top = Fraction(str(t["share"])) * talk            # the chance at bond 100
        for hearer in REL.others(save.db, teller):
            if (hearer == PC and not to_pc) or (hearer != PC and hearer not in save.actors):
                continue
            # SIAMFIX · the draw first: most pairs would not pass anything on today even at the fullest bond, so their file stays shut (half of a long skip was here)
            draws = [(f, r, u) for f, r in mine if (u := _u(seed, "spread", f["id"], teller, hearer, day)) < top]
            if not draws:
                continue
            rec = REL.settle(save.db, teller, hearer, day, lag=int(t.get("settle_lag", 30))) if settle else REL.now(save.db, teller, hearer, day)
            if not rec or rec["axes"]["bond"] < t["min_bond"]:
                continue
            chance = rec["axes"]["bond"] / 100 * Fraction(str(t["share"])) * talk
            for f, r, u in draws:
                if u >= chance:
                    continue
                twist = int(r.get("twist", 0)) + (1 if _u(seed, "twist", f["id"], teller, hearer) < Fraction(str(t["twist_base"])) * twist_x else 0)
                conf = max(int(t["min_conf"]), int(int(r["conf"]) * Fraction(str(t["conf_x"]))) - twist * int(t["twist_conf"]))
                if learn(save.db, hearer, f["id"], "rumor", day * 1440, frm=teller, conf=conf, twist=twist):
                    out.append((teller, hearer, f["id"]))
    return out


def words(save, aid, now_min: int, *, limit: int = 4, pc_known=None) -> str:
    """[KNOWS] one person's line for the Auditor: the newest/biggest things on their mind, with how they know it."""
    rows = recalled(save.db, aid, now_min)
    rows.sort(key=lambda x: (0 if x[0]["weight"] == "big" else 1, -int(x[1]["t_min"])))
    pc_known = pc_known if pc_known is not None else set(lines(save.db, PC))
    src_th = table()["src_th"]
    out = []
    for f, r in rows[:limit]:
        how = src_th.get(r["src"], r["src"]) + (f" จาก{save.name(r['from'])}" if r.get("from") else "")
        unsure = " · ไม่แน่ใจ" if int(r["conf"]) < int(table()["sure_from"]) else ""
        bent = " · อาจผิดเพี้ยน" if int(r.get("twist", 0)) else ""
        out.append(f"{f['id']}({how}{unsure}{bent}{' · pc รู้แล้ว' if f['id'] in pc_known else ''}): {f['what']}")
    return f"{aid}: " + " | ".join(out) if out else ""
