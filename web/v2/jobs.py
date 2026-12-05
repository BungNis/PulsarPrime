"""v2 phase 5 · 5D.3 — jobs built from parts (แผน NPC มาตรฐาน 10.1-10.4).

    data/npc/jobs.json     the parts (pattern · workplace · income · services · skill cats · status · risk) · the
                           schedule each pattern gives · living cost / wage by status · relationship prices · purses
    World/jobs.json        {"jobs": [{"id", "name", "parts": {pattern, workplace, income, services, skill_cats, status, risk}}]}
    identity.json "job"    the job id a person holds

The machine never needs the NAME of a job ("dragon keeper", "dream collector"): everything it does reads the parts.
"""
import hashlib
import json
import math
from fractions import Fraction
from pathlib import Path

from .scene import read, PC
from .values import num

DATA = Path(__file__).resolve().parent / "data" / "npc" / "jobs.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


def world_jobs(db) -> dict:
    return {j["id"]: j for j in (read(Path(db) / "World" / "jobs.json", {}) or {}).get("jobs") or [] if j.get("id")}


def job_of(save, aid) -> dict:
    jid = (save.actors.get(aid) or {}).get("job")
    from .unlock import latest
    e = latest(save.db, aid, "job")                    # UNLK2 U3 · an unlock that is on gave another job
    jid = e["id"] if e else jid
    return world_jobs(save.db).get(jid) or {} if jid else {}


def part(job: dict, key: str, default=None):
    return (job.get("parts") or {}).get(key, default)


def status_of(job: dict) -> str:
    st = part(job, "status")
    return st if st in table()["parts"]["status"]["ids"] else "common"


def respect_start(job: dict):
    """10.1 · the respect a stranger starts with toward someone holding this job — None = the plain first meeting."""
    if not job:
        return None
    return Fraction(table()["parts"]["status"]["ids"][status_of(job)])


def pattern(job: dict) -> str:
    p = part(job, "pattern")
    return p if p in table()["patterns"] else "none"


def schedule(job: dict, week_index: int = 0) -> dict:
    """The pattern's default schedule {"days": {kind: slots}, "week": [kind per weekday]} — rotating = day weeks and
    night weeks in turn; roaming = a day schedule at no fixed place."""
    pats = table()["patterns"]
    name = pattern(job) if job else "none"
    p = pats[name]
    if name == "rotating" and (week_index % 2 == 1) == (p.get("night_weeks") == "odd"):
        p = pats["night"]
    while "same_as" in p:
        p = pats[p["same_as"]]
    return {"days": {k: v for k, v in p.items() if k != "week"}, "week": list(p["week"])}


def wage(job: dict) -> int:
    if not job or part(job, "income") not in ("wage", "share"):
        return 0
    return int(table()["living"]["wage_by_status"][status_of(job)])


def living_cost(job: dict) -> int:
    return int(table()["living"]["cost_by_status"][status_of(job) if job else "common"])


def purse(job: dict) -> list:
    return list(table()["carry"]["purse_by_status"][status_of(job) if job else "common"])


def price_mult(db, seller: str, buyer: str, day: int) -> Fraction:
    """10.3 · how the seller feels about the buyer moves the price: liked/close → up to −15% · resented → up to +30%.
    Only an NPC seller with a feeling file for the buyer; a stall, or someone who never met them, sells at the list."""
    from . import rel as REL
    if seller == PC or str(seller).startswith("place:") or str(buyer).startswith("place:"):
        return Fraction(1)
    rec = REL.now(db, seller, buyer, day)
    if not rec:
        return Fraction(1)
    t = table()["prices"]
    ax = rec["axes"]
    off = max([ax[k] - Fraction(v) for k, v in t["discount_from"].items()] + [Fraction(0)])
    dis = min(num(t["max_discount"]), off * num(t["discount_per_point"]))
    over = max([ax[k] - Fraction(v) for k, v in t["surcharge_from"].items()] + [Fraction(0)])
    sur = min(num(t["max_surcharge"]), over * num(t["surcharge_per_point"]))
    return Fraction(1) - dis + sur


def touch_purse(job: dict, seed: str, aid: str) -> int:
    """4.9 · the third 'born when touched' source: an extra's purse from their job's status, same die as items.touch_rows."""
    lo, hi = purse(job)
    u = int.from_bytes(hashlib.sha256(f"{seed}|purse|{aid}".encode("utf-8")).digest()[:8], "big")
    return lo + u % (max(0, hi - lo) + 1)


def ceil_price(x) -> int:
    return int(math.ceil(x))
