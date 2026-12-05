"""v2 MKUL MK3g (10-23) · "asked for, not in the machine yet" — kept, and told back when it becomes possible.

The real saves (รายงาน MKUL): each 🔴 answer vanished with the chat — "exp ไต่เร็วขึ้น" was refused 10-20 02:01, UNLK3 made it
possible the same day, and the saved note on ยูจิ's unlock still says 🔴. Two things keep that from happening again:

    _Durable/wingman/gaps.jsonl     one row per wish a /ป้ายพิเศษ or /ปลดล็อก left out ("missing" in the skill's answer):
                                    {at, who, skill, want, path?, kind?} — the author's words + the value/effect it needed
    resolved(db)                    the rows whose value now exists AND takes that effect (vars.py · effects.py)
    stale_notes(db)                 saved marks/unlocks whose note says 🔴 about a value/effect the machine now has

The talker gets both as [NOW_POSSIBLE] (tell the author once); the story book shows them. Nothing here edits a card.
"""
import json
import re
from datetime import datetime
from pathlib import Path

FP = ("_Durable", "wingman", "gaps.jsonl")
_PATH = re.compile(r"\b((?:intim|rel|meter|emo|persona|skill|brain|lewd|sneak|faction|looks|count|items)\.[a-z_.{}<>*]+)")
_KIND = re.compile(r"\b(speed|floor|cap|push|set|add|remove)\b")


def _fp(db) -> Path:
    return Path(db).joinpath(*FP)


def load(db) -> list:
    try:
        return [json.loads(l) for l in _fp(db).read_text(encoding="utf-8").splitlines() if l.strip()]
    except Exception:
        return []


def record(db, who, skill, rows) -> int:
    """Append the skill's `missing` rows (deduped by who + want) → how many were new."""
    have = {(r.get("who"), r.get("want")) for r in load(db)}
    new = []
    for r in rows or []:
        if not isinstance(r, dict) or not str(r.get("want") or "").strip():
            continue
        row = {"at": datetime.now().isoformat(timespec="seconds"), "who": who, "skill": skill,
               "want": str(r["want"]).strip()[:300], **({"path": str(r["path"])[:80]} if r.get("path") else {}),
               **({"kind": str(r["kind"])[:20]} if r.get("kind") else {})}
        if (who, row["want"]) in have:
            continue
        have.add((who, row["want"]))
        new.append(row)
    if new:
        fp = _fp(db)
        fp.parent.mkdir(parents=True, exist_ok=True)
        with fp.open("a", encoding="utf-8") as f:
            for row in new:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return len(new)


def possible(path: str, kind: str = None) -> bool:
    """The machine has this value now — and, if a kind is named, the value takes it (as an effect)."""
    from .. import vars as V, effects as E
    p, k = V.resolve(str(path or ""))
    if not p:
        return False
    if k and p.get("keys") and not p.get("open_keys"):       # intim.shots matches intim.{k} — but shots is no key of it
        try:
            ks = p["keys"](None, None)
            if isinstance(ks, (list, tuple)) and list(k.values())[0] not in ks:
                return False
        except Exception:
            pass
    if not kind:
        return True
    return kind in p["effects"] and E.hooked(kind, str(path)) if kind in E.HOOKED else kind in p["effects"]


def resolved(db) -> list:
    return [r for r in load(db) if r.get("path") and possible(r["path"], r.get("kind"))]


def stale_notes(db) -> list:
    """[{who, what, id, name, path, kind}] — a saved mark/unlock note that says 🔴 about something the machine now does."""
    out = []
    a = Path(db) / "Actors"
    for f in sorted(a.glob("*/unlocks.json")) + sorted(a.glob("*/special_marks.json")):
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        what = "unlocks" if f.name == "unlocks.json" else "marks"
        for k, v in (d.get(what) or {}).items():
            note = str((v or {}).get("note") or "")
            if "🔴" not in note:
                continue
            for seg in re.split(r"[·(]", note):              # each 🔴 clause on its own: its path and its kind
                if "🔴" not in seg and "ทำไม่ได้" not in seg and "ไม่มี" not in seg:
                    continue
                pm, km = _PATH.search(seg), _KIND.search(seg)
                if pm and km and possible(pm.group(1), km.group(1)):
                    out.append({"who": f.parent.name, "what": what, "id": k, "name": (v or {}).get("name") or k,
                                "path": pm.group(1), "kind": km.group(1)})
                    break
    return out


def block(db) -> str:
    """[NOW_POSSIBLE] for the talker — '' when there is nothing to tell."""
    rs, st = resolved(db), stale_notes(db)
    if not rs and not st:
        return ""
    lines = [f"- {r['who']}: \"{r['want']}\" ({r['path']}{' ' + r['kind'] if r.get('kind') else ''}) — asked {r['at'][:10]}" for r in rs[-8:]]
    lines += [f"- {s['who']}'s {s['what'][:-1]} \"{s['name']}\" [{s['id']}]: its note says 🔴 for {s['path']} {s['kind']} — the machine "
              "does it now" for s in st[:8]]
    return ("[NOW_POSSIBLE — things the author was told could not be done, which the machine CAN do now. Tell the author "
            "once, short, and offer to set them (it is their choice)]\n" + "\n".join(lines))
