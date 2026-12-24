"""v2 8D · the NPC room's people: the roster (right panel · [CAST]), one person's completeness (n/12) and snapshot
([NPC_NOW] for the talker and the offerer). Read-only — never writes.

A person = a folder under Actors/ with an identity.json, minus the PC. `pending: true` on the card = a skeleton another room
made (the PC room's /ความสัมพันธ์ — 8C-C4) waiting to be filled here ("รอเติม").
"""
import json
from pathlib import Path

PC = "pc"
TIERS = ("main", "support", "extra")
# the 12 rows of the completeness list (spec 8D §B) — id · th · en
ROWS = (("identity", "ตัวตน", "Identity"), ("looks", "รูปพรรณ", "Looks"), ("about", "ภูมิหลัง", "Background"),
        ("speech", "การพูด", "Speech"), ("persona", "นิสัย", "Personality"), ("goals", "เป้าหมาย", "Goals"),
        ("routine", "ตารางชีวิต", "Daily life"), ("job", "อาชีพ", "Job"), ("gear", "ของติดตัว", "Gear"),
        ("relations", "ความสัมพันธ์", "Relations"), ("skills", "ทักษะ", "Skills"), ("tier", "ระดับ", "Tier"))
# which skill fills each row (the panel's fix button)
FIX = {"identity": "identity", "looks": "looks", "about": "background", "speech": "background", "persona": "persona",
       "goals": "goals", "routine": "routine", "job": "job", "gear": "gear", "relations": "relations", "skills": "skills",
       "tier": "tier"}


def _j(fp: Path):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def ids(db) -> list:
    d = Path(db) / "Actors"
    return sorted(a.name for a in (d.iterdir() if d.is_dir() else [])
                  if a.name != PC and isinstance(_j(a / "identity.json"), dict))


def _default_tier(db) -> str:
    try:
        from web.v2 import tiers as TI
        return TI.table(db).get("default_authored") or "support"
    except Exception:
        return "support"


def completeness(db, aid) -> dict:
    """{row: bool} for the 12 rows — "has something the engine reads", never a judgement of quality."""
    a = Path(db) / "Actors" / aid
    idc = _j(a / "identity.json") or {}
    lk, sp, pe = _j(a / "looks.json") or {}, _j(a / "speech.json") or {}, _j(a / "persona.json") or {}
    items = (_j(a / "items.json") or {}).get("rows") or []
    rel = a / "rel"
    sk = (_j(a / "skills.json") or {})
    return {
        "identity": bool(str(idc.get("name") or "").strip() and idc.get("sex")),
        "looks": any(v not in (None, "", [], {}) for k, v in lk.items() if k != "schema"),
        "about": bool(str(idc.get("about") or "").strip()),
        "speech": bool(sp.get("base") or sp.get("register")),
        "persona": bool(pe.get("axes") or pe.get("traits") or pe.get("faces")),
        "goals": any((_j(a / "goals.json") or {}).get(k) for k in ("goals", "short", "long")),
        "routine": bool((_j(a / "routine.json") or {}).get("places") or idc.get("home")),
        "job": bool(idc.get("job")),
        "gear": any(r.get("k") for r in items if isinstance(r, dict)),
        "relations": rel.is_dir() and any(rel.glob("*.json")),
        "skills": bool(sk.get("skills") or any((c or {}).get("xp") for c in (sk.get("cats") or {}).values())),
        "tier": bool(idc.get("tier") or idc.get("tier_lock")),
    }


def waiting(db, aid, card=None, comp=None) -> bool:
    """"รอเติม" is derived (spine_day_derive): a skeleton's flag stays as where it came from, and it stops counting once
    the three rows that make a person playable are there — nothing has to clear it. The one rule for the roster and play's
    /มุมมอง list (CUTPEND: that list read the raw flag and hid filled skeletons)."""
    if card is None:
        card = _j(Path(db) / "Actors" / aid / "identity.json") or {}
    if not card.get("pending"):
        return False
    comp = comp or completeness(db, aid)
    return not (comp["identity"] and comp["looks"] and comp["persona"])


def roster(db) -> list:
    """[{id, name, role, tier, lock, pending, done, total}] — pending first, then main · support · extra, then name."""
    dt = _default_tier(db)
    out = []
    for aid in ids(db):
        c = _j(Path(db) / "Actors" / aid / "identity.json") or {}
        comp = completeness(db, aid)
        out.append({"id": aid, "name": c.get("name") or aid, "role": c.get("role") or "",
                    "tier": c.get("tier_lock") or c.get("tier") or dt, "lock": bool(c.get("tier_lock")),
                    "pending": waiting(db, aid, c, comp),
                    "skeleton": bool(c.get("pending")), "dead": bool(c.get("dead")) or (Path(db) / "Actors" / aid / "dead.json").is_file(),
                    "done": sum(comp.values()), "total": len(ROWS)})
    rank = {t: i for i, t in enumerate(TIERS)}
    return sorted(out, key=lambda r: (not r["pending"], rank.get(r["tier"], 9), r["name"]))


def rows(db, aid, lang="th") -> list:
    """The selected person's completeness list for the panel: [{id, label, ok, fix}]."""
    comp = completeness(db, aid)
    return [{"id": i, "label": th if lang == "th" else en, "ok": comp[i], "fix": FIX[i]} for i, th, en in ROWS]


def cast_text(db) -> str:
    """[CAST] — one line per person (the talker/offerer pick `who` from these ids)."""
    lines = []
    for r in roster(db):
        miss = [i for i, ok in completeness(db, r["id"]).items() if not ok]
        card = _j(Path(db) / "Actors" / r["id"] / "identity.json") or {}
        home = card.get("home")                                                           # W6: where they live (a place id)
        from .chat import _age, _cut
        age = _age(db, card)
        bits = [f"{r['id']}: {r['name']}", r["role"], r["tier"] + (" 🔒" if r["lock"] else ""),
                "PENDING (a skeleton to fill)" if r["pending"] else "", f"home={home}" if home else "",
                f"age {age}" if age is not None else "",
                f"{r['done']}/{r['total']}",
                # 8D (real model): with only n/12 the offerer could not tell what was saved and offered a filled person's
                # 12 rows again on the next, unrelated message
                ("missing: " + ",".join(miss)) if miss else "complete",
                # W7 ③ · v1's every tab had each person's short bio; v2 had id·name·role only
                f"about: {_cut(card['about'], 180)}" if card.get("about") else ""]
        lines.append("- " + " · ".join(b for b in bits if b))
    return "\n".join(lines) or "(nobody yet)"


def snapshot(db, aid) -> str:
    """[NPC_NOW] — what is saved about one person, compact (the files the skills write)."""
    a = Path(db) / "Actors" / aid
    if not (a / "identity.json").is_file():
        return f"(no person {aid!r} yet)"
    out = []
    for f in ("identity", "looks", "speech", "persona", "goals", "routine", "items", "skills", "body", "marks", "intim"):
        d = _j(a / f"{f}.json")
        if isinstance(d, dict):
            d = {k: v for k, v in d.items() if k != "schema"}
            if d:
                out.append(f"{f}: " + json.dumps(d, ensure_ascii=False, separators=(",", ":"))[:1500])
    rel = a / "rel"
    if rel.is_dir():
        for fp in sorted(rel.glob("*.json")):
            d = _j(fp) or {}
            out.append(f"rel→{fp.stem}: " + json.dumps({k: d.get(k) for k in ("label", "axes") if d.get(k)},
                                                        ensure_ascii=False, separators=(",", ":")))
    comp = completeness(db, aid)
    out.append("missing: " + (", ".join(i for i, ok in comp.items() if not ok) or "-"))
    return "\n".join(out)
