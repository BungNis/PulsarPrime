"""WIZARD (12-14) · W1 — the "ตั้งค่าแบบถามครบ" backend.

The bank (web/v2/data/wingman/wizard.json) is the fixed question list. This module:

    bank() / categories() / questions()      the bank, cached
    options(db, q)                           a choice question's options, from the campaign (options_from)
    draft / save_answers / clear_draft       _Durable/wingman/wizard_draft.json per campaign + person ("__new__" = not made yet)
    status(db, who)                          how much of each category is answered (the left rail)
    validate(qs, answers)                    type/enum/min-max/18+ — the page's red lines before a draft is taken
    summary(answers, lang)                   the plain-words list the author confirms ("จะเขียนอะไร")
    apply(db, ...)                           answers → the REAL skills' to_writes (no model) → cards → confirm + read back
    propose(db, ...)                          W4 · the model's suggested answers for one category (marked อนุมาน, never saved)

Why no model in apply: the author's answers ARE the facts (plan §3.2 "ข้อเท็จจริงเขียนตามคำตอบ (verbatim)"). Handing them
to a model to re-emit would let it invent — the one thing this mode exists to avoid. The model is only used in W4 to
SUGGEST answers the author then edits, and the prose fields (persona text / speech samples / mark prose) are the author's
own words, taken as written.

Writes go through the same door as every Wingman edit: skill.to_writes → cards.build → pending → apply.confirm (read back
from the file) — never a hand-written file. Big cards (mature intim·stats) stay pending for the author's own press.
"""
import json
import re
import secrets
import threading

from pathlib import Path

from . import registry as REG

DATA = Path(__file__).resolve().parent.parent / "data" / "wingman"
DRAFT = ("_Durable", "wingman", "wizard_draft.json")
_LOCK = threading.Lock()
_CACHE = {}

TYPES = ("text", "longtext", "number", "bool", "choice", "tags", "group", "rows")
MATURE_CATS = ("intim",)
PROPOSE_SCHEMA = {"type": "object", "required": ["answers"], "additionalProperties": False,
                  "properties": {"answers": {"type": "object"}, "note": {"type": "string", "maxLength": 400}}}


# ── the bank ─────────────────────────────────────────────────────────────────────────────────────────
def bank() -> dict:
    if "bank" not in _CACHE:
        _CACHE["bank"] = json.loads((DATA / "wizard.json").read_text(encoding="utf-8"))
    return _CACHE["bank"]


def categories() -> list:
    return list(bank().get("categories") or [])


def questions(cat=None) -> list:
    qs = list(bank().get("questions") or [])
    return [q for q in qs if not cat or q.get("cat") == cat]


def question(qid) -> dict:
    return next((q for q in questions() if q.get("id") == qid), {})


def min_age() -> int:
    return int(bank().get("min_age") or 18)


def cat_of(cat) -> dict:
    return next((c for c in categories() if c.get("id") == cat), {})


def is_mature_q(q) -> bool:
    return q.get("gate") == "mature" or (q.get("cat") in MATURE_CATS)


# ── options from the campaign's own catalogs ─────────────────────────────────────────────────────────
def _opts_from(db, token) -> list:
    db = Path(db)
    try:
        if token == "races":
            from .. import races as RACES
            t = RACES.table(db)
            out = []
            for rid, r in (t or {}).items():
                if isinstance(r, dict):
                    out.append({"value": r.get("id") or rid, "th": r.get("name") or r.get("th") or rid})
            return out or [{"value": "human", "th": "มนุษย์"}]
        if token == "places":
            from .. import atlas
            return [{"value": pid, "th": p.get("name") or pid}
                    for pid, p in sorted(atlas.load_places(db).items())]
        if token in ("people", "targets"):
            out = [{"value": "pc", "th": "ผู้เล่น (PC)"}]
            d = db / "Actors"
            for a in sorted(d.iterdir()) if d.is_dir() else []:
                if a.name == "pc" or not (a / "identity.json").is_file():
                    continue
                try:
                    c = json.loads((a / "identity.json").read_text(encoding="utf-8"))
                except Exception:
                    c = {}
                out.append({"value": a.name, "th": c.get("name") or a.name})
            return out
        if token == "traits":
            from .. import persona as PE
            rows = PE.table()["traits"]
            return [{"value": t["id"], "th": t.get("th") or t["id"]} for t in rows if t.get("id")]
        if token == "lines":
            from .. import persona as PE
            ids = PE.table()["lines"]["ids"]
            return [{"value": x, "th": th or x} for x, th in ids.items()]
        if token in ("triggers", "like_x"):
            from .. import intim as IN
            t = IN.table()
            if token == "like_x":
                return [{"value": x, "th": x} for x in t["triggers"]["like_x"]]
            return [{"value": k, "th": (v or {}).get("th") or k} for k, v in (t["triggers"]["list"] or {}).items()]
        if token == "size_words":
            from .. import intim as IN
            return [{"value": w, "th": w} for w in IN.table()["size"]["words"]]
        if token == "pace_words":
            from .. import intim as IN
            return [{"value": w, "th": w} for w in IN.table()["pace"]["words"]]
        if token in ("restraint_words", "refusal_words", "loyal_words"):
            from .. import restraint as RS
            ws = {"restraint_words": RS.words(), "refusal_words": RS.style_words(), "loyal_words": RS.loyal_words()}[token]
            return [{"value": w, "th": w} for w in ws]
        if token == "attract_words":
            from .. import want as WT
            return [{"value": w, "th": w} for w in WT.table()["attract"]["words"]]
        if token == "moan_styles":
            from .. import vox
            return [{"value": k, "th": (v or {}).get("th") or k} for k, v in (vox.moans().get("styles") or {}).items()]
        if token in ("cum_vol", "cum_force", "cum_len"):
            from .. import intim as IN
            return [{"value": w, "th": w} for w in (IN.cum_words().get(token) or [])]
        if token == "plan_acts":
            from .. import shortplan as SP
            acts = REG.gather(db, ["acts"]).get("acts") or {}
            rows = acts.get("acts") if isinstance(acts, dict) else acts
            out = []
            for a in rows or []:
                if isinstance(a, dict) and a.get("id") and SP.tier_of(a["id"]):
                    out.append({"value": a["id"], "th": a.get("th") or a["id"]})
            return out
        if token == "items":
            cat = REG.gather(db, ["catalog"]).get("catalog") or {}
            return [{"value": i["id"], "th": i.get("name") or i["id"]} for i in cat.get("items") or [] if i.get("id")]
        if token == "powers":
            from .. import powers as PW
            return [{"value": pid, "th": p.get("name") or pid} for pid, p in sorted(PW.all_(db).items())]
        if token == "jobs":
            fp = db / "World" / "jobs.json"
            if not fp.is_file():
                return []
            d = json.loads(fp.read_text(encoding="utf-8"))
            return [{"value": j["id"], "th": j.get("name") or j["id"]} for j in d.get("jobs") or [] if j.get("id")]
        if token == "hearts":
            from .. import rel as REL
            return [{"value": k, "th": k} for k in (REL.hearts(db).get("hearts") or {})]
    except Exception:
        return []
    return []


def all_options(db) -> dict:
    """Every options_from token the bank uses, resolved once for the page (one fetch)."""
    used = set()
    for q in questions():
        if q.get("options_from"):
            used.add(q["options_from"])
        for f in q.get("fields") or []:
            if f.get("options_from"):
                used.add(f["options_from"])
    return {t: _opts_from(db, t) for t in sorted(used)}


# ── draft store ──────────────────────────────────────────────────────────────────────────────────────
def _fp(db) -> Path:
    return Path(db).joinpath(*DRAFT)


def _load(db) -> dict:
    fp = _fp(db)
    if not fp.is_file():
        return {"schema": 1, "rooms": {}}
    try:
        d = json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return {"schema": 1, "rooms": {}}
    return d if isinstance(d, dict) and isinstance(d.get("rooms"), dict) else {"schema": 1, "rooms": {}}


def _save(db, d):
    from web.engine.storage import _atomic_write_json
    fp = _fp(db)
    fp.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(fp, d)


def _key(who) -> str:
    return str(who or "").strip() or "__new__"


def draft(db, who=None) -> dict:
    return dict((_load(db)["rooms"].get("npc") or {}).get(_key(who)) or {})


def all_drafts(db) -> dict:
    """{key: {answers, updated}} — the page's resume list."""
    return dict(_load(db)["rooms"].get("npc") or {})


def save_answers(db, who, cat, answers: dict) -> dict:
    """Merge one category's answers into the draft. Only question ids of that category are taken."""
    own = {q["id"] for q in questions(cat)}
    row = draft(db, who)
    ans = dict(row.get("answers") or {})
    for qid, v in (answers or {}).items():
        if qid in own:
            if v in (None, "", [], {}):
                ans.pop(qid, None)
            else:
                ans[qid] = v
    from datetime import datetime
    row = {"answers": ans, "updated": datetime.now().isoformat(timespec="seconds")}
    with _LOCK:
        d = _load(db)
        d["rooms"].setdefault("npc", {})[_key(who)] = row
        _save(db, d)
    return row


def clear_draft(db, who=None):
    with _LOCK:
        d = _load(db)
        if _key(who) in (d["rooms"].get("npc") or {}):
            d["rooms"]["npc"].pop(_key(who), None)
            _save(db, d)


# ── validation ──────────────────────────────────────────────────────────────────────────────────────
def _blank(v) -> bool:
    return v is None or v == "" or v == [] or v == {} or (isinstance(v, str) and not v.strip())


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _check(q, v, db, opts, errs, where):
    typ = q.get("type")
    if _blank(v):
        return
    if typ in ("text", "longtext"):
        if not isinstance(v, str):
            errs.append(f"{where}: ต้องเป็นข้อความ")
        elif isinstance(q.get("max"), int) and len(v) > q["max"]:
            errs.append(f"{where}: ยาวเกิน {q['max']} ตัวอักษร")
    elif typ == "number":
        if not _num(v):
            errs.append(f"{where}: ต้องเป็นตัวเลข")
        else:
            if isinstance(q.get("min"), (int, float)) and v < q["min"]:
                errs.append(f"{where}: ต้องไม่ต่ำกว่า {q['min']}")
            if isinstance(q.get("max"), (int, float)) and v > q["max"]:
                errs.append(f"{where}: ต้องไม่เกิน {q['max']}")
    elif typ == "bool":
        if not isinstance(v, bool):
            errs.append(f"{where}: ต้องเป็นใช่/ไม่ใช่")
    elif typ == "tags":
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            errs.append(f"{where}: ต้องเป็นรายการข้อความ")
        elif isinstance(q.get("max"), int) and len(v) > q["max"]:
            errs.append(f"{where}: เกิน {q['max']} รายการ")
    elif typ == "choice":
        vals = [o.get("value") for o in (q.get("options") or [])] or \
               [o.get("value") for o in (opts.get(q.get("options_from")) or [])]
        if q.get("multi"):
            if not isinstance(v, list):
                errs.append(f"{where}: ต้องเป็นรายการ")
            else:
                if isinstance(q.get("max"), int) and len(v) > q["max"]:
                    errs.append(f"{where}: เลือกได้ไม่เกิน {q['max']} ข้อ")
                if vals and any(x not in vals for x in v):
                    errs.append(f"{where}: มีค่าที่ไม่มีในตัวเลือก")
        else:
            if isinstance(v, list):
                errs.append(f"{where}: เลือกได้ข้อเดียว")
            elif vals and v not in vals:
                errs.append(f"{where}: ค่าไม่อยู่ในตัวเลือก")
    elif typ == "group":
        if not isinstance(v, dict):
            errs.append(f"{where}: ต้องเป็นชุดคำตอบ")
            return
        keys = {f.get("key") for f in q.get("fields") or []}
        for k in v:
            if k not in keys:
                errs.append(f"{where}.{k}: ไม่มีช่องนี้")
        for f in q.get("fields") or []:
            _check(f, v.get(f.get("key")), db, opts, errs, f"{where}.{f.get('key')}")
    elif typ == "rows":
        if not isinstance(v, list):
            errs.append(f"{where}: ต้องเป็นตาราง")
            return
        if isinstance(q.get("max"), int) and len(v) > q["max"]:
            errs.append(f"{where}: เกิน {q['max']} แถว")
        keys = {f.get("key") for f in q.get("fields") or []}
        for i, row in enumerate(v, 1):
            if not isinstance(row, dict):
                errs.append(f"{where} แถว {i}: ต้องเป็นชุดข้อมูล")
                continue
            for k in row:
                if k not in keys:
                    errs.append(f"{where} แถว {i}.{k}: ไม่มีช่องนี้")
            for f in q.get("fields") or []:
                if f.get("required") and _blank(row.get(f.get("key"))):
                    errs.append(f"{where} แถว {i}.{f.get('key')}: จำเป็น")
                _check(f, row.get(f.get("key")), db, opts, errs, f"{where} แถว {i}.{f.get('key')}")


def _mature_hits(q, v) -> bool:
    """True when an answered part of this question lives behind the mature gate."""
    if _blank(v):
        return False
    if is_mature_q(q):
        return True
    if q.get("type") == "group" and isinstance(v, dict):
        return any(f.get("gate") == "mature" and not _blank(v.get(f.get("key"))) for f in q.get("fields") or [])
    return False


def validate(db, answers: dict, who=None) -> list:
    """All errors in the answers (a question nobody answered is fine — partial submit)."""
    errs, opts = [], all_options(db)
    qs = {q["id"]: q for q in questions()}
    try:
        meta = json.loads((Path(db) / "Meta.json").read_text(encoding="utf-8"))
    except Exception:
        meta = {}
    mature = bool(meta.get("mature"))
    for qid, v in (answers or {}).items():
        q = qs.get(qid)
        if not q:
            errs.append(f"{qid}: ไม่มีคำถามนี้")
            continue
        if not mature and _mature_hits(q, v):
            errs.append(f"{qid}: หมวดผู้ใหญ่ปิดอยู่ — เปิดโหมดผู้ใหญ่ก่อน")
            continue
        _check(q, v, db, opts, errs, qid)
    name = (answers or {}).get("identity.name")
    if not _blank(name):
        pass
    age = (answers or {}).get("identity.age")
    if _num(age) and age < min_age():
        errs.append(f"identity.age: ต้องอายุ {min_age()} ปีขึ้นไป")
    return list(dict.fromkeys(errs))


# ── status / summary ────────────────────────────────────────────────────────────────────────────────
def _leaves(q) -> list:
    if q.get("type") == "group":
        return list(q.get("fields") or [])
    return [q]


def status(db, who=None) -> dict:
    ans = (draft(db, who) or {}).get("answers") or {}
    out = {}
    for c in categories():
        qs = questions(c["id"])
        total = sum(len(_leaves(q)) for q in qs)
        done = 0
        for q in qs:
            v = ans.get(q["id"])
            if q.get("type") == "group":
                if isinstance(v, dict):
                    done += sum(1 for f in _leaves(q) if not _blank(v.get(f.get("key"))))
            elif not _blank(v):
                done += 1
        out[c["id"]] = {"answered": done, "total": total,
                        "state": "empty" if done == 0 else ("full" if done >= total else "partial")}
    return out


def _s(v) -> str:
    if isinstance(v, bool):
        return "ใช่" if v else "ไม่"
    if isinstance(v, list):
        return " · ".join(str(x) for x in v)
    return str(v)


def summary(db, answers: dict, lang="th") -> list:
    """The plain-language lines the author reads before pressing save."""
    opts = all_options(db)
    label = {}
    for tok, rows in opts.items():
        for o in rows:
            label[o.get("value")] = o.get("th") or o.get("value")

    def val(q, v):
        if q.get("type") == "choice" and not isinstance(v, list):
            return label.get(v, _s(v))
        if isinstance(v, list):
            return " · ".join(label.get(x, _s(x)) for x in v)
        return _s(v)

    lines = []
    for c in categories():
        parts = []
        for q in questions(c["id"]):
            v = (answers or {}).get(q["id"])
            if _blank(v):
                continue
            if q.get("type") == "group":
                bits = []
                for f in q.get("fields") or []:
                    x = v.get(f.get("key")) if isinstance(v, dict) else None
                    if not _blank(x):
                        bits.append(f"{f.get('q', {}).get('th', f.get('key'))}: {val(f, x)}")
                if bits:
                    parts.append(" · ".join(bits))
            elif q.get("type") == "rows":
                parts.append(f"{q.get('q', {}).get('th')} {len(v)} แถว")
            else:
                parts.append(f"{q.get('q', {}).get('th')}: {val(q, v)}")
        if parts:
            lines.append({"cat": c["id"], "name": c["name"]["th"], "text": " · ".join(parts)})
    return lines


# ── answers → the real skills' proposals ────────────────────────────────────────────────────────────
def _a(ans, qid, default=None):
    v = (ans or {}).get(qid)
    return default if _blank(v) else v


def _g(ans, qid) -> dict:
    v = (ans or {}).get(qid)
    return v if isinstance(v, dict) else {}


def _slug(s, fallback):
    x = re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]
    return x or fallback


def new_id(db, name) -> str:
    """A stable ascii id for a person the wizard is making (a Thai name gets npc / npc_2 …)."""
    taken = {"pc"}
    d = Path(db) / "Actors"
    if d.is_dir():
        taken |= {a.name for a in d.iterdir() if a.is_dir()}
    base = _slug(name, "npc")
    if base == "pc":
        base = "npc_pc"
    aid, n = base, 1
    while aid in taken:
        n += 1
        aid = f"{base}_{n}"
    return aid


def _week(w):
    return {"work6": ["work"] * 6 + ["rest"], "work5": ["work"] * 5 + ["rest"] * 2,
            "daily": ["work"] * 7}.get(str(w or ""), [])


def _speech(ans) -> dict:
    b = _g(ans, "speech.base")
    c = _g(ans, "speech.call")
    sp = {}
    for k in ("lang_gender", "narr"):
        if not _blank(b.get(k)):
            sp[k] = b[k]
    if not _blank(_a(ans, "speech.register")):
        sp["register"] = _a(ans, "speech.register")
    base = {k: b.get(k) for k in ("self", "end", "freq") if not _blank(b.get(k))}
    if base:
        sp["base"] = base
    call = {k: v for k, v in c.items() if not _blank(v)}
    # a named person the author typed goes through speech.person_key at write time only for ids; group words are kept
    if call:
        sp["call"] = call
    s = _g(ans, "speech.samples")
    samples = {k: s.get(k) for k in ("catch", "normal", "angry", "shy", "afraid", "intimate") if not _blank(s.get(k))}
    if samples:
        sp["samples"] = samples
    if not _blank(_a(ans, "speech.banned")):
        sp["banned"] = _a(ans, "speech.banned")
    return sp


def proposals(ans, who, mature=True) -> list:
    """[(skill id, proposal)] in apply order. Only skills with something to say are listed."""
    out = []
    g = _g(ans, "identity.name_style")

    ident = {k: (ans or {}).get(f"identity.{k}") for k in ("name", "sex", "age", "race")}
    ident = {k: v for k, v in ident.items() if not _blank(v)}
    if not _blank(g.get("role")):
        ident["role"] = g["role"]
    if not _blank(g.get("alias")):
        ident["alias"] = g["alias"]
    if ident.get("name"):
        ident["note"] = "ตั้งค่าจากวิงแมนโหมดถามครบ"
        out.append(("identity", ident))

    about = _a(ans, "identity.about")
    sp = _speech(ans)
    if about or sp:
        p = {}
        if about:
            p["about"] = about
        if sp:
            p["speech"] = sp
        out.append(("background", p))

    lk = {}
    for k in ("height_cm",):
        if not _blank(_a(ans, "looks.height")):
            lk[k] = _a(ans, "looks.height")
    frame = _g(ans, "looks.frame")
    for k in ("build", "muscle"):
        if not _blank(frame.get(k)):
            lk[k] = frame[k]
    if not _blank(_a(ans, "looks.skin")):
        lk["skin"] = _a(ans, "looks.skin")
    hair = _g(ans, "looks.hair")
    h = {k: hair.get(k) for k in ("color", "cm", "texture", "style") if not _blank(hair.get(k))}
    if h:
        lk["hair"] = h
    eyes = _g(ans, "looks.eyes")
    e = {k: eyes.get(k) for k in ("l", "r") if not _blank(eyes.get(k))}
    if e:
        lk["eyes"] = e
    face = _g(ans, "looks.face")
    if not _blank(face.get("face")):
        lk["face"] = face["face"]
    if not _blank(face.get("signature")):
        lk["signature"] = face["signature"]
    if lk:
        lk["note"] = "ตั้งค่าจากวิงแมนโหมดถามครบ"
        out.append(("looks", lk))

    faces = {}
    for f in ("normal", "close", "lover", "intimate", "pressure"):
        v = _g(ans, f"persona.{f}")
        x = {}
        if not _blank(v.get("traits")):
            x["traits"] = v["traits"]
        if not _blank(v.get("text")):
            x["text"] = v["text"]
        if x and (f != "intimate" or mature):
            faces[f] = x
    pp = {}
    if faces:
        pp["faces"] = faces
    if not _blank(_a(ans, "persona.lines")):
        pp["lines"] = _a(ans, "persona.lines")
    if pp:
        pp["note"] = "ตั้งค่าจากวิงแมนโหมดถามครบ"
        out.append(("persona", pp))

    tv = {}
    voice = _g(ans, "speech.voice")
    vp = {k: voice.get(k) for k in ("timbre", "melodic") if voice.get(k) not in (None, "")}
    vc = {}                                                    # VOICEPLAY V5 · the card's voice section (how they talk)
    if not _blank(voice.get("stance")):
        vc["stance"] = str(voice["stance"]).strip()
    if not _blank(voice.get("example")):
        vc["examples"] = [{"when": "normal", "line": str(voice["example"]).strip()}]
    if not _blank(voice.get("tic")):
        vc["tics"] = [str(voice["tic"]).strip()]
    if not _blank(voice.get("never")):
        vc["never"] = [str(voice["never"]).strip()]
    if vc:
        vp["voice"] = vc
    if vp:
        out.append(("voice", vp))

    gp = {}
    if not _blank(_a(ans, "goals.short")):
        gp["goal_short"] = _a(ans, "goals.short")
    if not _blank(_a(ans, "goals.long")):
        gp["goal_long"] = _a(ans, "goals.long")
    if gp:
        out.append(("persona", gp))
    rows = _a(ans, "goals.rows")
    if isinstance(rows, list) and rows:
        gl = []
        for r in rows:
            if not isinstance(r, dict) or _blank(r.get("kind")):
                continue
            x = {"kind": r["kind"], "why": str(r.get("why") or "")[:120]}
            if not _blank(r.get("who")):
                x["who"] = r["who"]
            if not _blank(r.get("n")):
                x["n"] = r["n"]
            gl.append(x)
        if gl:
            out.append(("goals", {"goals": gl, "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    people = {}
    for r in _a(ans, "relations.roles") or []:
        if isinstance(r, dict) and r.get("person") and r.get("label"):
            people.setdefault(r["person"], {"id": r["person"]})["label"] = r["label"]
    for r in _a(ans, "relations.hearts") or []:
        if isinstance(r, dict) and r.get("person") and r.get("heart"):
            row = people.setdefault(r["person"], {"id": r["person"]})
            row["heart"] = r["heart"]
            if not _blank(r.get("words")):
                row["words"] = r["words"]
    pc = _g(ans, "relations.pc")
    if not _blank(pc.get("label")) or not _blank(pc.get("heart")):
        row = people.setdefault("pc", {"id": "pc"})
        for k in ("label", "heart"):
            if not _blank(pc.get(k)):
                row[k] = pc[k]
    if people:
        out.append(("relations", {"people": list(people.values()), "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    if mature:
        ib = _g(ans, "intim.body")
        ip = {k: ib.get(k) for k in ("exp", "refractory_min", "contra", "sti", "cycle_start") if ib.get(k) not in (None, "")}
        sz = _g(ans, "intim.size")
        known = {k: sz.get(k) for k in ("vagina", "anus", "mouth") if not _blank(sz.get(k))}
        if known:
            ip["known_size"] = known
        likes = {}
        for r in _a(ans, "intim.likes") or []:
            if isinstance(r, dict) and r.get("trigger") and r.get("level"):
                likes[r["trigger"]] = r["level"]
        if likes:
            ip["likes"] = likes
        if not _blank(_a(ans, "intim.offs")):
            ip["offs"] = _a(ans, "intim.offs")
        pace = _g(ans, "intim.pace")
        pc_ = {k: pace.get(k) for k in ("ar", "shame", "desire", "submit", "restraint", "refusal", "loyal", "attract")
               if not _blank(pace.get(k))}
        if pc_:
            ip.update(pc_)
        taste = _g(ans, "intim.taste")
        for k in ("face_style", "moan_style", "cum_vol", "cum_force", "cum_len"):
            if not _blank(taste.get(k)):
                ip[k] = taste[k]
        if ip:
            out.append(("intim", ip))

    jp = {}
    jobw = _g(ans, "routine.job")
    if not _blank(jobw.get("job")):
        jp["job"] = jobw["job"]
    if jp:
        out.append(("job", jp))
    places = {}
    for k in ("home", "work", "eat", "leisure", "sleep"):
        v = _a(ans, f"routine.{k}")
        if not _blank(v):
            places[k] = v
    rp = {}
    if places:
        rp["places"] = places
    wk = _week(jobw.get("week"))
    if wk:
        rp["week"] = wk
    if rp:
        rp["note"] = "ตั้งค่าจากวิงแมนโหมดถามครบ"
        out.append(("routine", rp))

    marks = []
    for i, r in enumerate(_a(ans, "growth.marks") or [], 1):
        if not isinstance(r, dict) or _blank(r.get("name")) or _blank(r.get("text")):
            continue
        m = {"id": f"mk_{i}", "name": r["name"], "text": r["text"], "show": "toast",
             "adult": bool(r.get("adult")) and mature, "again": r.get("again") is not False}
        if not _blank(r.get("when")):
            m["when"] = {"judge": r["when"]}
        else:
            m["when"] = {"judge": f"เมื่อ {r['name']}"}
        marks.append(m)
    if marks:
        out.append(("mark", {"marks": marks, "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    unlocks = []
    for i, r in enumerate(_a(ans, "growth.unlocks") or [], 1):
        if not isinstance(r, dict) or _blank(r.get("name")) or _blank(r.get("then")):
            continue
        unlocks.append({"id": f"unl_{i}", "name": r["name"], "once": True, "show": "toast",
                        "when": {"judge": r["when"] or f"เมื่อ {r['name']}"},
                        "then": [{"kind": "moment", "text": r["then"]}]})
    if unlocks:
        out.append(("unlock", {"unlocks": unlocks, "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    shape = _g(ans, "plan.shape")
    steps = []
    for r in _a(ans, "plan.steps") or []:
        if not isinstance(r, dict) or _blank(r.get("kind")):
            continue
        st = {"kind": r["kind"]}
        for k in ("act", "item", "th", "turns"):
            if not _blank(r.get(k)):
                st[k] = r[k]
        steps.append(st)
    if not _blank(shape.get("title")) and steps:
        pl = {"id": _slug(shape["title"], "plan_1"), "title": shape["title"],
              "target": shape.get("target") or "pc", "steps": steps,
              "start": bool(_a(ans, "plan.start")) is True}
        if not _blank(shape.get("goal")):
            pl["goal"] = shape["goal"]
        out.append(("plan", {"plans": [pl], "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    sec = []
    for r in _a(ans, "secrets.rows") or []:
        if isinstance(r, dict) and not _blank(r.get("about")):
            x = {"about": r["about"]}
            if not _blank(r.get("known_by")):
                x["known_by"] = [k for k in r["known_by"] if k]
            sec.append(x)
    if sec:
        out.append(("secret", {"secrets": sec, "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    skl = []
    for i, r in enumerate(_a(ans, "skills.rows") or [], 1):
        if not isinstance(r, dict) or _blank(r.get("name")) or _blank(r.get("cat")) or _blank(r.get("lvl")):
            continue
        skl.append({"id": _slug(r["name"], f"skill_{i}"), "name": r["name"], "cat": r["cat"], "lvl": r["lvl"]})
    if skl:
        out.append(("skills", {"skills": skl, "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))
    stv = _g(ans, "skills.stats")
    values = {k: stv.get(k) for k in ("str", "agi", "end", "int", "per", "cha") if _num(stv.get(k))}
    if values:
        out.append(("stats", {"values": values, "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))
    if not _blank(_a(ans, "skills.powers")):
        out.append(("identity", {"powers": _a(ans, "skills.powers")}))

    gear = []
    for r in _a(ans, "skills.gear") or []:
        if not isinstance(r, dict) or _blank(r.get("k")):
            continue
        at = {"bag": "bag", "wear": "wear:outer", "hand": "hand:R"}.get(r.get("at") or "bag", "bag")
        gear.append({"k": r["k"], "n": r.get("n") or 1, "at": at})
    money = _a(ans, "skills.money")
    if gear or not _blank(money):
        out.append(("gear", {"items": gear, "money": int(money) if _num(money) else 0,
                             "note": "ตั้งค่าจากวิงแมนโหมดถามครบ"}))

    # the free-notes answers land in identity.notes — one written last so nothing overwrites it
    notes = [x for x in (_a(ans, "growth.stable"), _a(ans, "secrets.when"), _a(ans, "secrets.unknown")) if not _blank(x)]
    if notes:
        out.append(("background", {"notes": " · ".join(str(x).strip() for x in notes)}))
    return out


# ── apply ────────────────────────────────────────────────────────────────────────────────────────────
def _run_skill(db, sk, who, prop, run, lang="th") -> dict:
    from . import cards as C
    out = {"skill": sk.id, "ok": False, "cards": [], "error": None}
    try:
        reads = REG.gather(db, list(sk.reads or []), who=who, run=run)
        ctx = {"db": Path(db), "reads": reads, "lang": lang, "room": "npc", "message": "", "who": who, "run": run}
        writes = sk.to_writes(prop, ctx) or []
        if not writes:
            out["ok"] = True
            return out
        cards = [c for c in C.build(db, writes, skill=sk.id, room="npc", run=run) if c.get("status") != "noop"]
        if cards:
            C.add(db, cards)
        out.update(ok=True, cards=cards)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    return out


def apply(db, who=None, lang="th") -> dict:
    """The whole draft → cards → write the plain ones → read back. `who` None = a person this draft makes."""
    from . import apply as AP
    db = Path(db)
    meta = {}
    try:
        meta = json.loads((db / "Meta.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    mature = bool(meta.get("mature"))
    row = draft(db, who)
    ans = row.get("answers") or {}
    errs = validate(db, ans, who)
    if errs:
        return {"ok": False, "errors": errs, "cards": [], "applied": [], "pending": [], "summary": [], "gaps": []}
    if not ans:
        return {"ok": False, "error": "empty_draft", "errors": ["ยังไม่มีคำตอบ"], "cards": [], "applied": [],
                "pending": [], "summary": [], "gaps": []}
    if who and (not REG.who_ok(who) or not (db / "Actors" / who).is_dir()):
        return {"ok": False, "error": "bad_who", "errors": ["who: an existing NPC id (empty = a new person)"], "cards": [],
                "applied": [], "pending": [], "summary": [], "gaps": []}
    name = _a(ans, "identity.name")
    new = not who and bool(name)
    aid = who or (new_id(db, name) if name else None)
    if not aid:
        return {"ok": False, "error": "no_name", "errors": ["ต้องมีชื่อ (identity.name) จึงสร้างการ์ดได้"],
                "cards": [], "applied": [], "pending": [], "summary": [], "gaps": []}
    run = "r_wiz_" + secrets.token_hex(4)
    skills = REG.load().get("npc") or {}
    results, cards, gaps = [], [], []
    for sid, prop in proposals(ans, aid, mature=mature):
        sk = skills.get(sid)
        if not sk:
            gaps.append(f"ไม่มีสกิล {sid}")
            continue
        p = dict(prop)
        if sid == "identity" and new:
            p["id"] = aid
        w = None if (sid == "identity" and new) else aid
        res = _run_skill(db, sk, w, p, run, lang)
        results.append({"skill": sid, "ok": res["ok"], "n": len(res["cards"]), "error": res["error"]})
        cards += res["cards"]
        if res["error"]:
            gaps.append(f"/{sid}: {res['error']}")
    if not mature and (ans.get("intim.body") or ans.get("intim.taste") or ans.get("intim.likes")):
        gaps.append("คำตอบหมวดใกล้ชิดถูกข้าม — เปิดโหมดผู้ใหญ่ก่อน")
    # write the plain (small, non-mature) cards now; big/blocked ones wait for the author's own press
    plain = [c["id"] for c in cards if c.get("status") == "pending" and not c.get("big")]
    applied = []
    if plain:
        try:
            applied = AP.confirm(db, plain, by="author")
        except Exception as e:
            gaps.append(f"ยืนยันอัตโนมัติไม่สำเร็จ: {type(e).__name__}: {e}")
    ok_ids = {r["id"] for r in applied if r.get("ok") and r.get("read_back_ok")}
    bad = [r for r in applied if not (r.get("ok") and r.get("read_back_ok"))]
    pending = [c for c in cards if c.get("status") == "pending" and c.get("big")]
    for c in cards:
        if c["id"] in ok_ids:
            c["status"] = "applied"
    if not bad and cards and not pending:
        clear_draft(db, who)
    elif new and pending:
        # the new person's cards are partly waiting: the answers move to the id the cards were made for, so the
        # author can come back to them (the page reopens with ?who=<id>)
        from datetime import datetime
        with _LOCK:
            d = _load(db)
            d["rooms"].setdefault("npc", {}).pop("__new__", None)
            d["rooms"]["npc"][aid] = {"answers": dict(ans), "updated": datetime.now().isoformat(timespec="seconds")}
            _save(db, d)
    return {"ok": bool(cards) and not bad, "who": aid, "new": new, "run": run,
            "cards": cards, "results": results, "applied": sorted(ok_ids),
            "pending": [{"id": c["id"], "skill": c.get("skill"), "file": c.get("file"), "key": c.get("key")} for c in pending],
            "failed": [{"id": r["id"], "error": r.get("error")} for r in bad],
            "summary": summary(db, ans, lang), "gaps": gaps}


# ── prefill from the person's own card (W3) ─────────────────────────────────────────────────────────
def prefill(db, who) -> dict:
    """The existing card as answers, for editing a person (empty fields the skill cannot reverse are left out)."""
    db = Path(db)
    ans = {}

    def rd(rel):
        fp = db / rel
        try:
            return json.loads(fp.read_text(encoding="utf-8")) if fp.is_file() else {}
        except Exception:
            return {}

    idc = rd(f"Actors/{who}/identity.json")
    if not idc:
        return ans
    for k in ("name", "sex", "age", "race"):
        if not _blank(idc.get(k)):
            ans[f"identity.{k}"] = idc[k]
    ns = {}
    if not _blank(idc.get("role")):
        ns["role"] = idc["role"]
    if not _blank(idc.get("alias")):
        ns["alias"] = idc["alias"]
    if ns:
        ans["identity.name_style"] = ns
    if not _blank(idc.get("about")):
        ans["identity.about"] = idc["about"]

    lk = rd(f"Actors/{who}/looks.json")
    if lk:
        if not _blank(lk.get("height_cm")):
            ans["looks.height"] = lk["height_cm"]
        fr = {k: lk.get(k) for k in ("build", "muscle") if not _blank(lk.get(k))}
        if fr:
            ans["looks.frame"] = fr
        if not _blank(lk.get("skin")):
            ans["looks.skin"] = lk["skin"]
        if isinstance(lk.get("hair"), dict):
            ans["looks.hair"] = {k: lk["hair"][k] for k in ("color", "cm", "texture", "style") if lk["hair"].get(k) not in (None, "")}
        if isinstance(lk.get("eyes"), dict):
            ans["looks.eyes"] = {k: (lk["eyes"][k].get("color") if isinstance(lk["eyes"].get(k), dict) else lk["eyes"].get(k))
                                 for k in ("l", "r") if lk["eyes"].get(k)}
        fc = {}
        if not _blank(lk.get("face")):
            fc["face"] = lk["face"]
        if lk.get("signature"):
            fc["signature"] = lk["signature"]
        if fc:
            ans["looks.face"] = fc

    pe = rd(f"Actors/{who}/persona.json")
    for f in ("normal", "close", "lover", "intimate", "pressure"):
        v = (pe.get("faces") or {}).get(f)
        if isinstance(v, dict) and (v.get("traits") or v.get("text")):
            ans[f"persona.{f}"] = {k: v[k] for k in ("traits", "text") if v.get(k)}
    if isinstance(pe.get("lines"), list):
        ans["persona.lines"] = pe["lines"]

    sp = rd(f"Actors/{who}/speech.json")
    if sp:
        if not _blank(sp.get("register")):
            ans["speech.register"] = sp["register"]
        b = {k: sp[k] for k in ("lang_gender", "narr") if not _blank(sp.get(k))}
        for k in ("self", "end", "freq"):
            if isinstance(sp.get("base"), dict) and not _blank(sp["base"].get(k)):
                b[k] = sp["base"][k]
        if b:
            ans["speech.base"] = b
        if isinstance(sp.get("call"), dict) and sp["call"]:
            ans["speech.call"] = dict(sp["call"])
        vv = {k: sp.get(k) for k in ("timbre", "melodic") if sp.get(k) is not None}
        vc = sp.get("voice") if isinstance(sp.get("voice"), dict) else {}       # VOICEPLAY V5 · read back the first of each
        if vc.get("stance"):
            vv["stance"] = vc["stance"]
        ex = next((e.get("line") for e in vc.get("examples") or [] if isinstance(e, dict) and e.get("when") == "normal" and e.get("line")), None)
        if ex:
            vv["example"] = ex
        if vc.get("tics"):
            vv["tic"] = vc["tics"][0]
        if vc.get("never"):
            vv["never"] = vc["never"][0]
        if vv:
            ans["speech.voice"] = vv
        if isinstance(sp.get("samples"), dict) and sp["samples"]:
            ans["speech.samples"] = dict(sp["samples"])
        if not _blank(sp.get("banned")):
            ans["speech.banned"] = sp["banned"]

    go = rd(f"Actors/{who}/goals.json")
    if not _blank(go.get("short")):
        ans["goals.short"] = go["short"]
    if not _blank(go.get("long")):
        ans["goals.long"] = go["long"]
    rows = []
    for g in go.get("goals") or []:
        if isinstance(g, dict) and g.get("state", "open") == "open" and g.get("kind"):
            r = {"kind": g["kind"], "why": g.get("why") or ""}
            if g.get("who"):
                r["who"] = g["who"]
            if g.get("n"):
                r["n"] = g["n"]
            rows.append(r)
    if rows:
        ans["goals.rows"] = rows

    roles, hearts = [], []
    rdir = db / "Actors" / who / "rel"
    for fp in sorted(rdir.glob("*.json")) if rdir.is_dir() else []:
        try:
            r = json.loads(fp.read_text(encoding="utf-8"))
        except Exception:
            r = {}
        b = fp.stem
        if b == "pc":
            pg = {}
            if not _blank(r.get("label")):
                pg["label"] = r["label"]
            if isinstance(r.get("heart"), dict) and r["heart"].get("id"):
                pg["heart"] = r["heart"]["id"]
            if pg:
                ans["relations.pc"] = pg
            continue
        if not _blank(r.get("label")):
            roles.append({"person": b, "label": r["label"]})
        if isinstance(r.get("heart"), dict) and r["heart"].get("id"):
            h = {"person": b, "heart": r["heart"]["id"]}
            if not _blank(r["heart"].get("words")):
                h["words"] = r["heart"]["words"]
            hearts.append(h)
    if roles:
        ans["relations.roles"] = roles
    if hearts:
        ans["relations.hearts"] = hearts

    im = rd(f"Actors/{who}/intim.json")
    if im:
        ib = {k: im[k] for k in ("exp", "refractory_min", "contra", "sti", "cycle_start") if im.get(k) is not None}
        if ib:
            ans["intim.body"] = ib
        from .. import intim as IN
        words = IN.table()["size"]["words"]
        ks = im.get("known_size") or {}
        if isinstance(ks, dict):
            sz = {}
            for k, v in ks.items():
                if k in ("vagina", "anus", "mouth"):
                    if isinstance(v, int) and 0 <= v < len(words):
                        sz[k] = words[v]
                    elif isinstance(v, str) and v in words:
                        sz[k] = v
            if sz:
                ans["intim.size"] = sz
        if isinstance(im.get("likes"), dict) and im["likes"]:
            ans["intim.likes"] = [{"trigger": k, "level": v} for k, v in im["likes"].items()
                                  if k in (IN.table()["triggers"]["list"] or {}) and v in IN.table()["triggers"]["like_x"]]
        if isinstance(im.get("offs"), list) and im["offs"]:
            ans["intim.offs"] = im["offs"]
        pace = {k: (im.get("pace") or {}).get(k) for k in ("ar", "shame", "desire", "submit") if (im.get("pace") or {}).get(k)}
        pace.update({k: im.get(k) for k in ("restraint", "refusal", "loyal", "attract") if im.get(k)})
        if pace:
            ans["intim.pace"] = pace
        taste = {}
        if not _blank(sp.get("face_style")):
            taste["face_style"] = sp["face_style"]
        if not _blank(sp.get("moan_style")):
            _ms = sp["moan_style"]                          # G1 · may be {"style","bank"}
            taste["moan_style"] = _ms.get("style") if isinstance(_ms, dict) else _ms
        for k in ("cum_vol", "cum_force", "cum_len"):
            if not _blank(im.get(k)):
                taste[k] = im[k]
        if taste:
            ans["intim.taste"] = taste

    ro = rd(f"Actors/{who}/routine.json")
    if ro:
        pl = {k: v for k, v in (ro.get("places") or {}).items() if k in ("home", "work", "eat", "leisure", "sleep") and v}
        for k, v in pl.items():
            ans[f"routine.{k}"] = v
        wk = ro.get("week") or []
        if isinstance(wk, list) and len(wk) == 7:
            nw = wk.count("work")
            rr = wk.count("rest")
            if nw == 6 and rr == 1:
                ans["routine.job"] = {"week": "work6"}
            elif nw == 5 and rr == 2:
                ans["routine.job"] = {"week": "work5"}
            elif nw == 7:
                ans["routine.job"] = {"week": "daily"}
    if not _blank(idc.get("job")):
        ans.setdefault("routine.job", {})["job"] = idc["job"]

    pl = rd(f"Actors/{who}/plans.json")
    for pid, p in (pl.get("plans") or {}).items():
        if not isinstance(p, dict):
            continue
        shape = {"title": p.get("title") or pid, "target": p.get("target") or "pc"}
        if isinstance(p.get("goal"), dict) and p["goal"].get("act"):
            shape["goal"] = p["goal"]["act"]
        ans["plan.shape"] = shape
        steps = []
        for s in p.get("steps") or []:
            if isinstance(s, dict) and s.get("kind"):
                st = {"kind": s["kind"]}
                for k in ("act", "item", "th", "turns"):
                    if not _blank(s.get(k)):
                        st[k] = s[k]
                steps.append(st)
        if steps:
            ans["plan.steps"] = steps
        break

    se = rd("World/secrets.json")
    mine = [{"about": r.get("about"), "known_by": [k for k in r.get("known_by") or [] if k != who]}
            for r in se.get("secrets") or []
            if isinstance(r, dict) and str(r.get("id") or "").startswith(f"s_{who}_") and r.get("about")]
    if mine:
        ans["secrets.rows"] = mine

    sk = rd(f"Actors/{who}/skills.json")
    srows = []
    for sid, s in (sk.get("skills") or {}).items():
        if isinstance(s, dict) and s.get("name"):
            srows.append({"name": s["name"], "cat": s.get("cat") or "craft", "lvl": int(s.get("lvl") or 1)})
    if srows:
        ans["skills.rows"] = srows
    it = rd(f"Actors/{who}/items.json")
    gear, money = [], 0
    from .. import items as IT
    money_id = IT.economy()["money"]["id"]
    for r in it.get("rows") or []:
        if not isinstance(r, dict):
            continue
        if r.get("k") == money_id:
            money += int(r.get("n") or 0)
            continue
        at = "bag"
        if str(r.get("at") or "").startswith("wear"):
            at = "wear"
        elif str(r.get("at") or "").startswith("hand"):
            at = "hand"
        gear.append({"k": r.get("k"), "n": r.get("n") or 1, "at": at})
    if gear:
        ans["skills.gear"] = gear
    if money:
        ans["skills.money"] = money
    return ans


# ── W4 · the model's suggested answers (never saved) ────────────────────────────────────────────────
def propose(db, who=None, cat="identity", answers=None, lang="th") -> dict:
    """Ask the model for a first pass at one category's answers, from the draft + the world.

    Returns {"answers": {qid: value}, "note": str} — the page shows them tagged "อนุมาน"; nothing is written until the
    author answers them into the draft. One call per category (W4)."""
    from . import orchestrator as O
    from . import chat as CH
    import web.app as A
    c = cat_of(cat)
    if not c:
        return {"ok": False, "error": "bad_cat", "answers": {}}
    qs = questions(cat)
    meta = {}
    try:
        meta = json.loads((Path(db) / "Meta.json").read_text(encoding="utf-8"))
    except Exception:
        pass
    if (c.get("mature") or any(q.get("gate") == "mature" for q in qs)) and not meta.get("mature"):
        return {"ok": False, "error": "mature_off", "answers": {}}
    ctx = CH.snapshot(Path(db), lang)
    if who:
        ctx += "\n\n" + (CH.npc_block(Path(db), who) or "")
    ask = json.dumps([{k: q.get(k) for k in ("id", "type", "q", "options", "options_from", "fields") if q.get(k)}
                      for q in qs], ensure_ascii=False)
    prompt = (Path(__file__).resolve().parents[3] / "Prompts" / "v2" / "Wingman" / "wizard" / "propose.txt")
    system = prompt.read_text(encoding="utf-8").strip() + "[SCHEMA]" + O._schema_text(PROPOSE_SCHEMA)
    user = {"campaign": ctx[:12000], "category": c, "questions": json.loads(ask), "lang": lang,
            "draft": (draft(Path(db), who) or {}).get("answers") or {}}
    try:
        llm = O.real_llm
        prop, errs, _ = O._ask(llm, system, user, PROPOSE_SCHEMA, deep=False, tag="wizard.propose")
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "answers": {}}
    if not isinstance(prop, dict):
        return {"ok": False, "error": "schema: " + "; ".join(errs[:4]), "answers": {}}
    got = prop.get("answers") if isinstance(prop.get("answers"), dict) else {}
    # keep only this category's ids, and only values the bank accepts (a bad value is dropped, not saved)
    opts = all_options(Path(db))
    clean, drop = {}, []
    for q in qs:
        v = got.get(q["id"])
        if _blank(v):
            continue
        errs_q = []
        _check(q, v, Path(db), opts, errs_q, q["id"])
        if errs_q:
            drop.append(q["id"])
        else:
            clean[q["id"]] = v
    return {"ok": True, "answers": clean, "dropped": drop, "note": str(prop.get("note") or "")[:400]}
