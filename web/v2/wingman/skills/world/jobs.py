"""v2 · Wingman skill world/jobs (8B · /อาชีพ · 5D.3) — the jobs this world has, built from PARTS:
World/jobs.json {jobs: [{id, name, parts: {pattern, workplace, income, services[], skill_cats[], status, risk}}]}
(jobs.world_jobs reads it — the machine never needs a job's NAME, only its parts: data/npc/jobs.json).

Decide first: the jobs the draft's people do, and the ordinary ones its towns need (an innkeeper, a guard, a smith…).
Every part is an enum of data/npc/jobs.json except `workplace` (a free place tag, matched against routine.places.work
and then places' `tags`). One card: the whole list (old jobs kept, same id replaced).
"""
import json
import re

ID = "jobs"
ROOM = "world"
NAME = {"th": "อาชีพ", "en": "jobs"}
GROUP = {"th": "เศรษฐกิจ", "en": "Economy"}
DESC = {"th": "อาชีพของโลก (กะงาน · รายได้ · บริการ · ฐานะ)", "en": "the world's jobs (shift · income · services · status)"}
READS = ["meta", "draft:world", "file:World/jobs.json", "places"]
PROMPT = "world/jobs.txt"
GATE = "white"

PATTERNS = ["day", "night", "rotating", "on_call", "roaming", "none"]
INCOME = ["wage", "share", "sell", "loot", "tribute", "none"]
SERVICES = ["sell", "lodging", "heal", "transport", "news", "craft", "guard", "entertain", "teach", "rite"]
SKILL_CATS = ["combat", "craft", "social", "knowledge", "body", "animal"]
STATUS = ["outcast", "low", "common", "respected", "high"]
RISK = ["low", "mid", "high"]
_S = lambda n: {"type": "string", "maxLength": n}
_E = lambda xs: {"type": "string", "enum": xs}

SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["jobs", "note"],
    "properties": {
        "jobs": {"type": "array", "maxItems": 16, "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "name", "pattern", "workplace", "income", "services", "skill_cats", "status", "risk"],
            "properties": {"id": _S(40), "name": _S(60), "pattern": _E(PATTERNS), "workplace": _S(30),
                           "income": _E(INCOME), "services": {"type": "array", "maxItems": 4, "items": _E(SERVICES)},
                           "skill_cats": {"type": "array", "minItems": 1, "maxItems": 3, "items": _E(SKILL_CATS)},
                           "status": _E(STATUS), "risk": _E(RISK)}}},
        "note": _S(600),
        "conflicts": {"type": "array", "maxItems": 3, "items": {
            "type": "object", "additionalProperties": False, "required": ["field", "problem", "options"],
            "properties": {
                "field": {"type": "string", "enum": ["jobs"]},
                "problem": _S(300),
                "options": {"type": "array", "minItems": 2, "maxItems": 3, "items": {
                    "type": "object", "additionalProperties": False, "required": ["label", "value"],
                    "properties": {"label": _S(120), "value": _S(200)}}}}}},
    },
}

EXAMPLE = {"jobs": [
    {"id": "innkeeper", "name": "เจ้าของโรงเตี๊ยม", "pattern": "day", "workplace": "inn", "income": "sell",
     "services": ["sell", "lodging", "news"], "skill_cats": ["social", "craft"], "status": "respected", "risk": "low"},
    {"id": "gate_guard", "name": "ทหารยามประตูเมือง", "pattern": "rotating", "workplace": "gate", "income": "wage",
     "services": ["guard"], "skill_cats": ["combat"], "status": "common", "risk": "high"}],
    "note": "ตั้งอาชีพเจ้าของโรงเตี๊ยมกับทหารยามที่ร่างพูดถึง", "conflicts": []}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def job_of(j: dict):
    jid, name = slug(j.get("id")), str(j.get("name") or "").strip()
    if not jid or not name:
        return None
    if j.get("pattern") not in PATTERNS or j.get("income") not in INCOME or j.get("status") not in STATUS \
            or j.get("risk") not in RISK:
        return None
    cats = [c for c in j.get("skill_cats") or [] if c in SKILL_CATS]
    if not cats:
        return None
    return {"id": jid, "name": name, "parts": {
        "pattern": j["pattern"], "workplace": slug(j.get("workplace")) or "none", "income": j["income"],
        "services": list(dict.fromkeys(s for s in j.get("services") or [] if s in SERVICES)),
        "skill_cats": list(dict.fromkeys(cats)), "status": j["status"], "risk": j["risk"]}}


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    jobs = [x for x in (job_of(j) for j in proposal.get("jobs") or [] if isinstance(j, dict)) if x]
    if not jobs:
        return []
    cur = reads.get("file:World/jobs.json")
    root = (ctx or {}).get("db")
    if cur is None and root is not None and (root / "World/jobs.json").is_file():
        cur = json.loads((root / "World/jobs.json").read_text(encoding="utf-8"))
    old = [x for x in ((cur or {}).get("jobs") or []) if isinstance(x, dict)]
    ids = {j["id"] for j in jobs}
    names = ", ".join(j["name"] for j in jobs[:4]) + (" …" if len(jobs) > 4 else "")
    return [{"file": "World/jobs.json", "key": "jobs", "value": [x for x in old if x.get("id") not in ids] + jobs,
             "big": False, "address": {"th": f"อาชีพ (+{len(jobs)}: {names})", "en": f"Jobs (+{len(jobs)}: {names})"}}]
