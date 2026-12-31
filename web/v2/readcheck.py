"""FB9 F2 · the layer that checks what the Wingman writes — one door for every save path.

The shared root cause (12-10, FB9 item 4 + item 11 Q1): a value the machine cannot read was silently treated as false /
default. This module is the single place that

    guard_write(db, file, key, value) → (value to save, [refusals])   every write of a mark · unlock · wardrobe · card word
    guard_file(db, rel, obj)          → (obj to save, [refusals])     a whole actor file (imports · clones)
    scan(db)                          → [finding]                      read-only: every definition the machine cannot read
    proposed(finding)                 → what "ซ่อมให้" would write      (the owner confirms; nothing is auto-applied)
    apply_fix(db, finding)            → writes ONE finding's fix        (called only from the owner's confirm)

A condition is checked with cond.errors (cx given → unknown names · words outside a value's list · yes/no values asked with
numbers); a certain rewrite (cond.canon) is saved AS the rewrite. A card word is checked with words.py.
"""
import copy
import json
from pathlib import Path

from . import cond as C

# the three definition files → (top key, module name) ; module is imported lazily
DEF_FILES = {"special_marks.json": ("marks", "marks"), "unlocks.json": ("unlocks", "unlock"), "wardrobe.json": ("looks", "wardrobe")}
COND_KEYS = ("when", "undo")


def _mod(name):
    import importlib
    return importlib.import_module(f"web.v2.{name}")


def _meta(db) -> dict:
    try:
        return json.loads((Path(db) / "Meta.json").read_text(encoding="utf-8")) or {}
    except Exception:
        return {}


def _cx(db):
    from . import vars as V
    from .scene import Save
    from .wingman.registry import now_of
    return V.Cx(Save(Path(db)), now_of(Path(db)))


def _cx_for(db, who):
    """The reading context for a person — None when they are not in the save yet (an import's new person: the names
    and numbers are still checked, only the per-person ones wait)."""
    try:
        cx = _cx(db)
        return cx if (who == "pc" or who in cx.save.actors) else None
    except Exception:
        return None


def _who(rel: str):
    p = str(rel).replace("\\", "/").split("/")
    return p[1] if len(p) >= 3 and p[0] == "Actors" else None


def canon_def(d):
    """A definition with its conditions rewritten where the meaning is certain (never changes the input)."""
    if not isinstance(d, dict):
        return d
    out = dict(d)
    for k in COND_KEYS:
        if isinstance(d.get(k), dict):
            out[k] = C.canon(d[k])
    return out


def def_errs(fn: str, d, *, db, who, cx=None, ids=()) -> list:
    """Every refusal for ONE definition of file `fn` (special_marks.json · unlocks.json · wardrobe.json)."""
    top, mod = DEF_FILES[fn]
    M = _mod(mod)
    mature = _meta(db).get("mature") is True
    d = canon_def(d)
    if fn == "unlocks.json":
        return M.def_errors(d, mature=mature, cx=cx, who=who, ids=ids)
    return M.def_errors(d, mature=mature, cx=cx, who=who)


def _set_path(obj, parts, value):
    node = obj
    for p in parts[:-1]:
        if not isinstance(node.get(p), dict):
            node[p] = {}
        node = node[p]
    if value is None:
        node.pop(parts[-1], None)
    else:
        node[parts[-1]] = value


def _load(db, rel):
    try:
        return json.loads((Path(db) / rel).read_text(encoding="utf-8"))
    except Exception:
        return {}


def guard_write(db, file: str, key: str, value):
    """The door every Wingman card passes at the moment of writing. Returns (value to save, refusals). A removal
    (value None) is never refused. Files other than marks/unlocks/wardrobe/card words pass untouched."""
    fn = str(file).rsplit("/", 1)[-1]
    who = _who(file)
    if value is None or not who:
        return value, []
    from . import words as W
    if fn in W.FILES:                                          # a card's fixed words
        return W.fix_value(fn, key, value)
    if fn not in DEF_FILES:
        return value, []
    top = DEF_FILES[fn][0]
    kp = key.split(".") if key else []
    if key == "":
        if not isinstance(value, dict):
            return value, []
        newv = dict(value)
        errs = []
        cx = _cx_for(db, who)
        ids = tuple((newv.get(top) or {}))
        for mid, d in list((newv.get(top) or {}).items()):
            if isinstance(d, dict):
                newv[top] = dict(newv[top], **{mid: canon_def(d)})
                errs += [f"{mid}: {e}" for e in def_errs(fn, d, db=db, who=who, cx=cx, ids=ids)]
        return newv, errs
    if kp[0] != top:
        return value, []
    if len(kp) == 1:                                           # the whole table of definitions
        if not isinstance(value, dict):
            return value, []
        cx = _cx_for(db, who)
        errs, newv = [], dict(value)
        for mid, d in value.items():
            if isinstance(d, dict):
                newv[mid] = canon_def(d)
                errs += [f"{mid}: {e}" for e in def_errs(fn, d, db=db, who=who, cx=cx, ids=tuple(value))]
        return newv, errs
    mid = kp[1]
    if len(kp) == 2:                                           # one definition
        if not isinstance(value, dict):
            return value, []
        ids = tuple(set(((_load(db, file).get(top)) or {})) | {mid})
        errs = def_errs(fn, value, db=db, who=who, cx=_cx_for(db, who), ids=ids)
        return canon_def(value), [f"{mid}: {e}" for e in errs]
    if kp[2] in COND_KEYS and len(kp) == 3:                    # one condition of a definition
        if not isinstance(value, dict):
            return value, []
        mark = _load(db, file).get(top, {}).get(mid) or {}
        errs = def_errs(fn, dict(mark, **{kp[2]: value}), db=db, who=who, cx=_cx_for(db, who),
                        ids=tuple(((_load(db, file).get(top)) or {})))
        return C.canon(value), [f"{mid}: {e}" for e in errs]
    return value, []                                           # a plain field (start_off · text …): no condition in it


# ── a whole actor file (imports · clones · cardshare) ─────────────────────────────────────────────────────────────
def guard_file(db, rel: str, obj):
    """(obj with certain rewrites applied, refusals) for one actor file about to be installed as it is."""
    fn = str(rel).rsplit("/", 1)[-1]
    if fn in DEF_FILES or fn in __import__("web.v2.words", fromlist=["x"]).FILES:
        return guard_write(db, rel, "", obj)
    return obj, []


def cond_refusals(db, file: str, key: str, value, *, names_only: bool = False) -> list:
    """DEPTHMARK 12-28 · only the CONDITIONS of a write the machine cannot read (an unknown name · a word asked with a number ·
    a word outside the list) — asked before a card is made, so the model hears it while it can still fix it. `names_only` =
    leave out what depends on this save (a batch may be making that person/word right now)."""
    fn, who = str(file).rsplit("/", 1)[-1], _who(file)
    if value is None or not who or fn not in DEF_FILES or not isinstance(value, dict):
        return []
    top, kp = DEF_FILES[fn][0], (key.split(".") if key else [])
    if kp and kp[0] != top:
        return []
    if len(kp) == 3 and kp[2] in COND_KEYS:
        rows = {kp[1]: dict(_load(db, file).get(top, {}).get(kp[1]) or {}, **{kp[2]: value})}
        keys = (kp[2],)
    elif len(kp) <= 2:
        rows = value.get(top) if not kp else value if len(kp) == 1 else {kp[1]: value}
        keys = COND_KEYS
    else:
        return []
    cx = None if names_only else _cx_for(db, who)
    mature, out = _meta(db).get("mature") is True, []
    for mid, d in (rows if isinstance(rows, dict) else {}).items():
        for k in keys:
            if isinstance(d, dict) and isinstance(d.get(k), dict) and d[k]:
                out += [f"{mid}.{k}: {e}" for e in C.errors(C.canon(d[k]), mature=mature, has_to=bool(d.get("toward")), cx=cx, who=who)]
    return list(dict.fromkeys(out))


def filter_writes(db, writes):
    """(writes with certain rewrites applied, notes) — an import's cards: one the machine cannot read is left out and said."""
    keep, notes = [], []
    for w in writes or []:
        try:
            v, errs = guard_write(db, w["file"], w["key"], w.get("value"))
        except Exception:
            v, errs = w.get("value"), []
        if errs:
            notes.append(f"🔴 ไม่นำเข้า {w['file']} › {w['key']}: " + " · ".join(dict.fromkeys(errs))[:300])
            continue
        keep.append(dict(w, value=v))
    return keep, notes


# ── scan · propose · fix (the pages' "ซ่อมให้") ──────────────────────────────────────────────────────────────────
def scan(db, use_cx: bool = True) -> list:
    """Read-only. [{id, kind, who, file, key, name, problem, fix, fix_text, allowed}] for every mark/unlock/wardrobe whose
    condition the machine cannot read and every card word it cannot read. `fix` None = no fix known."""
    db = Path(db)
    out = []
    A = db / "Actors"
    if not A.is_dir():
        return out
    from . import words as W
    cxs = {}
    cxf = (lambda who: cxs.setdefault(who, _cx_for(db, who))) if use_cx else (lambda who: None)
    for ad in sorted(p for p in A.iterdir() if p.is_dir()):
        who = ad.name
        for fn, (top, mod) in DEF_FILES.items():
            rel = f"Actors/{who}/{fn}"
            defs = (_load(db, rel).get(top) or {})
            for mid, d in defs.items():
                if not isinstance(d, dict):
                    continue
                conds = [(k, d[k]) for k in COND_KEYS if isinstance(d.get(k), dict) and d[k]]
                for ck, node in conds:
                    new = C.canon(node)
                    errs = [e for e in C.errors(new, mature=_meta(db).get("mature") is True, has_to=bool(d.get("toward")), cx=cxf(who), who=who)]
                    if new != node or errs:
                        out.append({"id": f"{who}:{fn}:{mid}:{ck}", "kind": top, "who": who, "file": rel, "mid": mid,
                                    "key": f"{top}.{mid}.{ck}", "name": d.get("name") or mid,
                                    "problem": "; ".join(errs) if errs else "เครื่องอ่านเงื่อนไขนี้ไม่ออก (อ่านเป็นเท็จตลอด)",
                                    "fix": new if (new != node and not errs) else None,
                                    "fix_text": C.words(new, None) if (new != node and not errs) else "",
                                    "before_text": C.words(node, None), "allowed": []})
        for fn in W.FILES:
            rel = f"Actors/{who}/{fn}"
            obj = _load(db, rel)
            for it in W.issues(fn, obj):
                out.append({"id": f"{who}:{fn}:{it['field']}", "kind": "card", "who": who, "file": rel, "mid": it["field"], "key": it["field"],
                            "name": it["field"], "problem": f"คำ {it['word']!r} เครื่องอ่านไม่ออก", "word": it["word"],
                            "fix": it["fix"], "fix_text": it["fix"] or "", "allowed": it["allowed"]})
            for it in W.salvage(fn, obj)[1]:          # F2b 12-13 · a table field of the wrong shape (likes as prose list)
                out.append({"id": f"{who}:{fn}:{it['field']}:shape", "kind": "card", "who": who, "file": rel,
                            "mid": it["field"], "key": it["field"], "name": it["field"], "shape": True, "field": it["field"],
                            "problem": it["problem"], "word": None, "fix": it["fix"],
                            "fix_text": json.dumps(it["fix"], ensure_ascii=False), "allowed": []})
    return out


def proposed(f: dict) -> str:
    """The sentence the owner sees before confirming."""
    if f.get("fix") is None:
        return "ยังไม่มีวิธีซ่อมที่แน่ใจ — แก้เองหรือสั่งวิงแมน" + (f" (คำที่ใช้ได้: {' · '.join(f['allowed'])})" if f.get("allowed") else "")
    if f.get("shape"):
        return "เขียนช่องนี้ใหม่ให้เครื่องอ่านได้: " + (f.get("fix_text") or json.dumps(f.get("fix"), ensure_ascii=False))
    if f["kind"] == "card":
        return f"เปลี่ยน {f['word']!r} เป็น {f['fix']!r}"
    return f"เปลี่ยนเงื่อนไขเป็น: {f.get('fix_text') or json.dumps(f['fix'], ensure_ascii=False)}"


def apply_fix(db, f: dict) -> dict:
    """Write ONE finding's fix through the Wingman's own door (apply.confirm: log row · read-back · undo). Only ever called
    by the owner's confirm; refuses a finding with no fix and one that is no longer broken."""
    from .wingman import cards as CARDS, apply as AP, src as SRC
    db = Path(db)
    now = {x["id"]: x for x in scan(db)}.get(f.get("id"))
    if not now:
        return {"ok": False, "error": "not_broken", "note": "ไม่เสียแล้ว"}
    if now.get("fix") is None:
        return {"ok": False, "error": "no_fix", "note": "ยังไม่มีวิธีซ่อมที่แน่ใจ"}
    w = {"file": now["file"], "key": now["key"], "value": now["fix"], "big": False,
         "address": {"th": f"ซ่อมให้ › {now['name']}", "en": f"repair › {now['name']}"}}
    card = CARDS.build(db, [w], skill="repair", room="world", run="r_author")[0]
    if card["status"] == "noop":
        return {"ok": True, "noop": True}
    was = SRC.get(db, now["file"], now["key"])                # DEPTHMARK 12-28 · who owned it before the repair
    CARDS.add(db, [dict(card, status="pending")])
    res = AP.confirm(db, [card["id"]], by="author", edits={card["id"]: now["fix"]})
    r = res[0] if res else {}
    if r.get("ok") and (was or {}).get("by") == "author":     # the owner had typed it: still theirs after the repair
        SRC.put(db, now["file"], now["key"], was)
    return {"ok": bool(r.get("ok") and r.get("read_back_ok")), "result": r}
