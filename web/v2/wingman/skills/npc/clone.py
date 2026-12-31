"""v2 · Wingman skill npc/clone (CLONE 10-17 · /โคลน) — copy one person's card onto a NEW person or onto someone who already
has a card: all of it ("โคลนยูมิเป็นยูมิเนะ แฝดน้อง ผมสั้นกว่า") or only some parts ("เอาป้ายพิเศษกับตัวปลดล็อกของยูมิไปให้
มาร์ธา"). `who` = the person written (the target); the brief names the source.

What is copied is the source's AUTHOR layer (web/v2/clone.py — the frozen start + the author's later edits), never what play
moved: the copy did not live the source's story. The machine copies; the model only says what to take and what is different:
  parts   which parts (clone.PARTS) — none said = all
  set     the changes, as file.key paths on the copy ("looks.hair.style" · "identity.about" · "persona.axes.extra")
  rel     each copied relation kept / adjusted / dropped — เจ้านาย: ปรับตามข้อมูลในส่วนเฉพาะ
  kin     only when the brief says they are family (twin · sibling · child) — never assumed
Names in the copied words follow the new name (ยูมิ พาร์ค → ยูมิเนะ พาร์ค); the source's id inside a condition or a target
becomes the copy's. A mark or unlock whose id the target already has is copied under a new id and "(2)" on its name — the
target's own is never overwritten (เจ้านาย ข้อ 3) · a climax-rung mark (ahegao …) the target already has is left as theirs.
The adult layer (intim · an adult mark/unlock) needs mature mode AND an adult copy (intim.adult wall) — else dropped and said;
it is `big` (waits for the author's own press) like /ใกล้ชิด."""
from pathlib import Path as _P

from ._common import who_of, addr, PC, slug

ID = "clone"
ROOM = "npc"
NAME = {"th": "โคลน", "en": "clone"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "ลอกการ์ดของอีกคน ทั้งหมดหรือบางส่วน (ค่าสถานะ · ป้าย · ปลดล็อก …) ไปเป็นคนใหม่หรือใส่ให้คนที่มีอยู่ แล้วแก้จุดที่ต่าง",
        "en": "copy another person's card — all of it or some parts (stats · marks · unlocks …) — to a new person or an existing one, then change what differs"}
READS = ["meta", "actor:@:identity", "actors"]
PROMPT = "npc/clone.txt"
GATE = "yellow"

from web.v2 import clone as CL, persontext as PT
from .relations import LABELS, BACK, _pair
_PARTS = list(CL.PARTS)
_N = {"type": "integer", "minimum": 0, "maximum": 100}
AXES = ("like", "trust", "bond", "respect", "fear", "resent")
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["from", "note"],
          "properties": {"from": {"type": "string", "maxLength": 40}, "name": {"type": "string", "maxLength": 60},
                         "short": {"type": "string", "maxLength": 30},
                         "parts": {"type": "array", "maxItems": len(_PARTS), "items": {"type": "string", "enum": _PARTS}},
                         "kin": {"type": "object", "additionalProperties": False, "required": ["label"],
                                 "properties": {"label": {"type": "string", "enum": LABELS},
                                                "back": {"type": "string", "enum": LABELS}, **{k: _N for k in AXES}}},
                         "rel": {"type": "array", "maxItems": 16, "items": {
                             "type": "object", "additionalProperties": False, "required": ["to"],
                             "properties": {"to": {"type": "string", "maxLength": 40}, "drop": {"type": "boolean"},
                                            "back": {"type": "boolean"}, "label": {"type": "string", "enum": LABELS + [""]},
                                            "heart": {"type": "string", "maxLength": 30}, **{k: _N for k in AXES}}}},
                         "set": {"type": "array", "maxItems": 30, "items": {
                             "type": "object", "additionalProperties": False, "required": ["path", "value"],
                             "properties": {"path": {"type": "string", "maxLength": 80}, "value": {}}}},
                         "skip": {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 60}},
                         "note": {"type": "string", "maxLength": 900}}}
EXAMPLE = {"from": "marta", "name": "มาร์ธี", "parts": ["identity", "looks", "persona", "marks", "unlocks"],
           "kin": {"label": "ครอบครัว", "like": 70, "bond": 70},
           "set": [{"path": "looks.hair", "value": "ผมสั้นสีน้ำตาล"}, {"path": "identity.age", "value": 44}],
           "note": "โคลนมาร์ธาเป็นมาร์ธี น้องสาว ผมสั้น อายุ 44"}
_SAMPLE = {"identity": {"name": "มาร์ธา", "short": "มาร์ธา", "sex": "female", "age": 46, "race": "human",
                        "role": "เจ้าของโรงเตี๊ยม", "about": "มาร์ธาเปิดโรงเตี๊ยมมายี่สิบปี"},
           "looks": {"hair": "ผมยาวสีน้ำตาล"}, "persona": {"axes": {"extra": 60}, "traits": []},
           "special_marks": {"marks": {}}, "unlocks": {"unlocks": {}}, "rel": {}}
ADULT_ID = ("refractory_min", "sex_worker", "cycle_start")      # identity.json keys of the adult layer (npc/intim CARD)
PART_FILES = {"identity": "identity", "looks": "looks", "persona": "persona", "speech": "speech", "skills": "skills",
              "intim": "intim", "goals": "goals", "items": "items", "marks": "special_marks", "unlocks": "unlocks",
              "wardrobe": "wardrobe",
              "home": "routine"}


def prep(db, message, who, reads) -> dict:
    """The source's author layer for the model (the brief names them — the reads cannot): up to 2 people the brief says."""
    mature = ((reads or {}).get("meta") or {}).get("mature") is True
    out = []
    for aid in CL.find_people(db, message, skip=(who,)):
        fs = CL.author_files(db, aid)
        if not mature:
            fs.pop("intim", None)
        out.append({"id": aid, "name": (fs.get("identity") or {}).get("name") or aid, "card": CL.summary(fs)})
        if len(out) == 2:
            break
    return {"sources": out, "parts": {k: v[1] for k, v in CL.PARTS.items()}}


def _get(d, path):
    cur = d
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return False, None
        cur = cur[k]
    return True, cur


def _put(d, path, v):
    cur = d
    for k in path[:-1]:
        nxt = cur.get(k)
        if nxt is None:
            nxt = cur[k] = {}
        if not isinstance(nxt, dict):
            return False
        cur = nxt
    cur[path[-1]] = v
    return True


def _same_kind(a, b) -> bool:
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool)
    return (num(a) and num(b)) or type(a) is type(b) or (isinstance(a, str) and b is None)


def _adult_def(d, V, C) -> bool:
    if d.get("adult"):
        return True
    paths = list(C.paths_in(d.get("when") or {})) + list(C.paths_in(d.get("undo") or {}))
    paths += [e.get("v") for e in d.get("then") or [] if isinstance(e, dict) and e.get("v")]
    return any((V.info(p) or {}).get("adult") for p in paths)


def _refs(x, refs: dict):
    """Deep: a string that IS one of the old refs ('unlock.yuji_addicted') → its new one."""
    if isinstance(x, dict):
        return {k: _refs(v, refs) for k, v in x.items()}
    if isinstance(x, list):
        return [_refs(v, refs) for v in x]
    return refs.get(x, x) if isinstance(x, str) else x


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import intim as IN
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    mature = (reads.get("meta") or {}).get("mature") is True
    cards = {str(a.get("id")): a for a in reads.get("actors") or [] if isinstance(a, dict)}
    src = slug(proposal.get("from"))
    notes = []
    if db is None:                                         # validate(EXAMPLE) — no save
        F, mature, cards = dict(_SAMPLE), True, {src: {"id": src, "name": "มาร์ธา"}}
        tgt_card, save, now, cx = None, None, 0, None
    else:
        from pathlib import Path
        if src in ("", PC, who) or not (Path(db) / "Actors" / src / "identity.json").is_file():
            proposal["note"] = (str(proposal.get("note") or "") + f"\n\n🔴 ไม่โคลน: ไม่มีการ์ดของ {src or '?'} ให้ลอก").strip()
            return []
        F = CL.author_files(db, src)
        tgt_card = reads.get("actor:@:identity") if isinstance(reads.get("actor:@:identity"), dict) else None
        from web.v2.scene import Save
        from web.v2.wingman.registry import now_of
        from web.v2 import vars as V0
        save, now = Save(db), now_of(db)
        cx = V0.Cx(save, now)
    new = not (tgt_card or {}).get("name")
    sid = F.get("identity") or {}
    tname = str(proposal.get("name") or "").strip() or str((tgt_card or {}).get("name") or "").strip()
    if new and not tname:
        proposal["note"] = (str(proposal.get("note") or "") + "\n\n🔴 ไม่โคลน: คนใหม่ต้องมีชื่อ").strip()
        return []
    tshort = str(proposal.get("short") or "").strip() or (str((tgt_card or {}).get("short") or "").strip() if not new else "")
    names = CL.names_map(sid, tname, tshort)
    tshort_ = names[-1][1] if names else tname           # LOOPWING LW8 · the new name, before its card exists
    parts = [p for p in (proposal.get("parts") or _PARTS) if p in CL.PARTS]
    sw = lambda x: CL.swap(x, src, who, names)

    # ① the copy, file by file (only the parts asked) ───────────────────────────────────────────────────────────
    cp = {}
    idc = {}
    if "identity" in parts:
        idc.update({k: v for k, v in sid.items() if k not in CL.SKIP_ID + CL.HOME_KEYS})
    elif new:                                              # a new card still needs a body to be one: sex · age · race
        idc.update({k: sid[k] for k in ("sex", "age", "age_at", "race") if k in sid})
        notes.append("คนใหม่ได้ เพศของร่าง · อายุ · เผ่า ตามต้นแบบ (ส่วนอื่นของตัวตนยังว่าง)")
    if "home" in parts:
        idc.update({k: sid[k] for k in CL.HOME_KEYS if k in sid})
        if F.get("routine"):
            cp["routine"] = sw({k: v for k, v in F["routine"].items() if k != "schema"})
    if idc:
        cp["identity"] = sw(idc)
    for p in parts:
        f = PART_FILES.get(p)
        if p in ("identity", "home") or not f or not isinstance(F.get(f), dict):
            continue
        cp[f] = sw({k: v for k, v in F[f].items() if k != "schema"})
    if "items" in cp:                                      # an item's instance id is one object in the world — never two
        cp["items"]["rows"] = [{k: v for k, v in r.items() if k != "i"} for r in cp["items"].get("rows") or [] if isinstance(r, dict)]

    # ② the changes the brief asked (paths on the copy) ──────────────────────────────────────────────────────
    changed = []
    for s in proposal.get("set") or []:
        path = [x for x in str(s.get("path") or "").strip().split(".") if x]
        if len(path) < 2:
            continue
        f = {"marks": "special_marks"}.get(path[0], path[0])
        if f not in cp:
            if f in ("identity",) and path[1] in ("age", "sex", "race", "role", "alias", "about"):
                cp["identity"] = {}
            else:
                notes.append(f"ข้ามการแก้ {'.'.join(path)}: ส่วนนี้ไม่ได้ลอก")
                continue
        if path[1] in ("schema", "id", "name", "short"):
            continue
        has, old = _get(cp[f], path[1:])
        v = s.get("value")
        if has and old is not None and not _same_kind(old, v):
            notes.append(f"ข้ามการแก้ {'.'.join(path)}: ชนิดค่าไม่ตรงของเดิม")
            continue
        if not has and not isinstance(v, (str, int, float, bool, list)):
            continue
        if f == "persona" and path[1] == "traits" and isinstance(v, list) and db is not None:
            from web.v2 import rulebook as RB
            known = {t.get("id") for t in (RB.get(db, "traits") or {}).get("traits") or [] if isinstance(t, dict)}
            known |= {t for t in cp["persona"].get("traits") or [] if isinstance(t, str)}
            gone = [t for t in v if t not in known]
            v = [t for t in v if t in known]
            if gone:
                notes.append("นิสัยที่ยังไม่มีในโลก ไม่ใส่: " + " · ".join(map(str, gone)) + " (สร้างได้ด้วย /นิสัย)")
        if _put(cp[f], path[1:], v):
            changed.append(".".join(path))
            if f == "identity" and path[1] == "age":       # AGEAT 12-29 · a new number is true today, not on the source's day
                from ...apply import _age_day
                day = _age_day(db, "Actors/x/identity.json", "age", v) if db is not None else None
                cp["identity"].pop("age_at", None)
                if day is not None:
                    cp["identity"]["age_at"] = day

    # ③ the adult wall: mature mode AND an adult copy (intim.adult_card — no age = closed) ─────────────────
    age = (cp.get("identity") or {}).get("age", (tgt_card or {}).get("age"))
    height = (cp.get("looks") or {}).get("height_cm")
    from web.v2 import agedoor as AG
    src_card = (CL._j(_P(db) / "Actors" / str(src) / "identity.json") or {}) if db is not None and src else {}
    lock = AG.carry_mark(tgt_card, cp.get("identity"), src_card)
    race = (cp.get("identity") or {}).get("race") or (tgt_card or {}).get("race")
    sex = (cp.get("identity") or {}).get("sex") or (tgt_card or {}).get("sex")
    adult = mature and IN.adult_card({**lock, "age": age, "race": race, "sex": sex, "height_cm": height}, None, db)
    if not adult:
        if "intim" in cp:
            cp.pop("intim")
            notes.append("ไม่ลอกชั้นผู้ใหญ่: " + ("โหมดผู้ใหญ่ปิด" if not mature else "คนนี้ยังไม่ถึง 18"))
        for k in ADULT_ID:
            (cp.get("identity") or {}).pop(k, None)

    out = []
    n = tname or who
    W = lambda f, k, v, th, en, big=False: out.append({"file": f"Actors/{who}/{f}.json", "key": k, "value": v, "big": big,
                                                       "address": addr(ctx, f"โคลน › {th}", f"clone › {en}", {"name": n})})
    if new:
        W("identity", "id", who, "รหัส", "id")
        W("identity", "name", tname, "ชื่อ", "name")
        W("identity", "short", names[-1][1] if names else tname, "ชื่อที่ใช้ในบทบรรยาย", "short")
    if lock:
        cp.setdefault("identity", {}).update(lock)                    # FANFIC2 · the copy keeps the original's lock
    if "age" in (cp.get("identity") or {}) and "age_at" not in cp["identity"] and (tgt_card or {}).get("age_at") is not None:
        cp["identity"]["age_at"] = None                               # AGEAT 12-29 · the number comes from day 0: the target's own day goes
    for k, v in (cp.get("identity") or {}).items():
        W("identity", k, v, f"ตัวตน › {k}", f"identity › {k}", big=k in ADULT_ID)
    for f in ("looks", "persona", "speech", "routine", "intim"):
        for k, v in (cp.get(f) or {}).items():
            W(f, k, v, f"{f} › {k}", f"{f} › {k}", big=(f == "intim"))
    skip = {str(x).strip() for x in proposal.get("skip") or []}
    for k, v in ((cp.get("skills") or {}).get("skills") or {}).items():
        if k in skip or str((v or {}).get("name") or "") in skip:
            continue
        W("skills", f"skills.{k}", v, f"ทักษะ › {(v or {}).get('name') or k}", f"skill › {k}")
    for k, v in (cp.get("skills") or {}).items():
        if k != "skills":
            W("skills", k, v, f"ทักษะ › {k}", f"skills › {k}")
    if (cp.get("goals") or {}).get("goals"):
        old = [] if new or db is None else list((CL._j(_P(db) / "Actors" / who / "goals.json") or {}).get("goals") or [])
        taken = {g.get("id") for g in old}
        add = []
        for g in cp["goals"]["goals"]:
            g = dict(g, id=CL.free_id(taken, str(g.get("id") or "g1")))
            taken.add(g["id"])
            add.append(g)
        W("goals", "goals", old + add, f"เป้าหมาย ({len(add)})", f"goals ({len(add)})")
    if (cp.get("items") or {}).get("rows"):
        old = [] if new or db is None else list((CL._j(_P(db) / "Actors" / who / "items.json") or {}).get("rows") or [])
        W("items", "rows", old + cp["items"]["rows"], f"ของติดตัว ({len(cp['items']['rows'])})", "items")

    # ④ marks · unlocks — added beside the target's own, never over them ─────────────────────────────────────
    from web.v2 import marks as MK, unlock as UL, vars as V, cond as C
    for f, top, MOD, label in (("special_marks", "marks", MK, "ป้ายพิเศษ"), ("unlocks", "unlocks", UL, "ปลดล็อก")):
        rows = (cp.get(f) or {}).get(top) or {}
        if not rows:
            continue
        have = {} if new or db is None else dict(MOD.defs(db, who))
        skip = {str(x).strip() for x in proposal.get("skip") or []}
        rows = {k: d for k, d in rows.items() if k not in skip and str((d or {}).get("name") or "") not in skip}
        taken, ids = set(have), {}
        names_had = {str((d or {}).get("name") or "") for d in have.values()}
        for k in rows:
            base = PT.neutral_id(k, db, src) if db is not None else k     # LOOPWING LW8 · 'yuji_big_load' → 'big_load'
            if base in taken and not (top == "marks" and MK.rung_of(base)):
                ids[k] = CL.free_id(taken | set(ids.values()), base)
            else:
                ids[k] = base
            taken.add(ids[k])
        # a chain between them follows the new ids (unlock.<id> · mark.<id> inside a condition)
        refs = {f"{'unlock' if top == 'unlocks' else 'mark'}.{k}": f"{'unlock' if top == 'unlocks' else 'mark'}.{v}"
                for k, v in ids.items() if k != v}
        if refs:
            rows = {k: _refs(d, refs) for k, d in rows.items()}
        for k, d in rows.items():
            if top == "marks" and MK.rung_of(k) and any(MK.rung_of(h) == MK.rung_of(k) for h in have):
                notes.append(f"ป้าย \"{d.get('name') or k}\" ใช้ของ {n} เอง (มีอยู่แล้ว)")
                continue
            d = dict(d, made=now)
            nid = ids[k]
            if nid != k:
                d = CL.swap(d, k, nid, [])              # a chain to itself follows the new id
            nm = str(d.get("name") or k)
            if nid != k or nm in names_had:              # ข้อ 3 · the same NAME is a clash too (ไม่ทับชื่อกัน): "… (2)"
                i = 2
                while f"{nm} ({i})" in names_had:
                    i += 1
                d["name"] = f"{nm} ({i})"
            names_had.add(d["name"])
            if db is not None:                          # LOOPWING LW8 · the words name nobody: {self} · {to} · {<id>}
                d = PT.neutral(d, db, who, d.get("toward"), also={tname: "{self}", tshort_: "{self}"})
                d["name"] = d.get("name") or nid          # UNLK2 U4
            big = _adult_def(d, V, C)
            if big and not adult:
                notes.append(f"ไม่ลอก{label} \"{d.get('name') or k}\": ชั้นผู้ใหญ่")
                continue
            if cx is not None:
                errs = (MOD.def_errors(d, mature=adult, cx=cx, who=who) if top == "marks" else
                        MOD.def_errors(d, mature=adult, cx=cx, who=who, ids=sorted(taken)))
                if errs:
                    notes.append(f"🔴 ไม่ลอก{label} \"{d.get('name') or k}\": " + " · ".join(dict.fromkeys(errs))[:300])
                    continue
            if big:
                d["adult"] = True if top == "marks" else d.get("adult", True)
            W(f, f"{top}.{nid}", d, f"{label} › {d.get('name') or nid}" + (" 🔞" if big else ""), f"{top} › {nid}", big=big)
            if d["name"] != str(rows[k].get("name") or k):
                notes.append(f"{label} \"{rows[k].get('name') or k}\" ชื่อซ้ำของเดิม → ตั้งเป็น \"{d['name']}\"")

    # ④b wardrobe (10-18 WARDROBE) — looks added beside the target's own; the target's opening outfit is never taken over
    from web.v2 import wardrobe as WD
    looks = (cp.get("wardrobe") or {}).get("looks") or {}
    if looks:
        have = {} if new or db is None else dict(WD.defs(db, who))
        has_start = any(d.get("start") for d in have.values())
        taken = set(have)
        for k, d in looks.items():
            if not isinstance(d, dict):
                continue
            base = PT.neutral_id(k, db, src) if db is not None else k     # UNLK2 U4 · an outfit id carries nobody either
            nid = CL.free_id(taken, base) if base in taken else base
            taken.add(nid)
            d = dict(d)
            if db is not None:                          # LOOPWING LW8
                d = PT.neutral(d, db, who, None, also={tname: "{self}", tshort_: "{self}"})
                d["name"] = d.get("name") or nid          # UNLK2 U4
            if has_start:
                d.pop("start", None)
            errs = WD.def_errors(d, mature=adult, cx=cx, who=who) if cx is not None else []
            if errs:
                notes.append(f"🔴 ไม่ลอกชุด \"{d.get('name') or k}\": " + " · ".join(dict.fromkeys(errs))[:300])
                continue
            W("wardrobe", f"looks.{nid}", d, f"ชุด › {d.get('name') or nid}", f"wardrobe › {nid}")

    # ⑤ relations — copied from the author's layer, then as the brief says (ปรับตามข้อมูลในส่วนเฉพาะ) ───────────────
    from web.v2.values import dump_num
    adj = {str(r.get("to") or "").strip(): r for r in proposal.get("rel") or [] if isinstance(r, dict)}
    kin = proposal.get("kin") if isinstance(proposal.get("kin"), dict) and proposal["kin"].get("label") in LABELS else None
    rels = sw(F.get("rel") or {}) if "relations" in parts else {}
    for b, rec in rels.items():
        r = adj.get(b) or {}
        if b in (who, src) or r.get("drop") or (b != PC and b not in cards):
            continue
        rec = {k: v for k, v in rec.items() if k != "schema"}
        heart = r.get("heart")
        if heart in (None, "", "none"):
            rec.pop("heart", None)                       # a heart is the source's own history — kept only when said
        elif heart != "keep" and db is not None:
            from web.v2 import rel as REL
            if REL.heart_row(db, heart) and not ((REL.heart_row(db, heart) or {}).get("mature") and not mature):
                rec["heart"] = {"id": heart, "words": "", "since_day": 0, "by": "author"}
        if r.get("label") is not None:
            rec["label"] = r["label"]
        ax = dict(rec.get("axes") or {})
        for k in AXES:
            if isinstance(r.get(k), int):
                ax[k] = r[k]
        if isinstance(r.get("like"), int):
            rec["like_base"] = r["like"]
        rec["axes"] = ax
        rec.pop("size", None)                            # SIZECARD 12-22 · words about the source's own body
        bn = "คุณ" if b == PC else (cards.get(b) or {}).get("name") or b
        for k, v in rec.items():
            out.append({"file": f"Actors/{who}/rel/{b}.json", "key": k, "value": v, "big": False,
                        "address": addr(ctx, f"โคลน › รู้สึกกับ {bn} › {k}", f"clone › toward {b} › {k}", {"name": n})})
        if b != PC and (r.get("back") if "back" in r else bool(kin)) and db is not None:
            Fb = CL.author_files(db, b)
            back = (Fb.get("rel") or {}).get(src)
            if isinstance(back, dict):
                back = {k: v for k, v in sw(back).items() if k not in ("schema", "heart", "size")}
                for k, v in back.items():
                    out.append({"file": f"Actors/{b}/rel/{who}.json", "key": k, "value": v, "big": False,
                                "address": addr(ctx, f"โคลน › {bn} รู้สึกกลับ › {k}", f"clone › {b} back › {k}", {"name": n})})
            call = ((Fb.get("speech") or {}).get("call") or {}).get(src)
            if isinstance(call, str) and call.strip():
                out.append({"file": f"Actors/{b}/speech.json", "key": f"call.{who}", "value": CL.swap(call, src, who, names),
                            "big": False, "address": addr(ctx, f"โคลน › {bn} เรียก {n} ว่า", f"clone › {b} calls", {"name": n})})
    if kin and src in cards | ({src: 1} if db is None else {}):
        sname = sid.get("name") or src
        ctx2 = dict(ctx or {}, who=who)
        for a, b, lab, bn in ((who, src, kin["label"], sname), (src, who, kin.get("back") or BACK.get(kin["label"], kin["label"]), n)):
            ws = _pair(a, b, lab, ctx2, bn) if db is not None else [
                {"file": f"Actors/{a}/rel/{b}.json", "key": "label", "value": lab, "big": False, "address": addr(ctx, "ญาติ", "kin")}]
            for w in ws:
                if w["key"] == "axes":
                    ax = dict(w["value"])
                    for k in AXES:
                        if isinstance(kin.get(k), int):
                            ax[k] = dump_num(kin[k])
                    w["value"] = ax
                if w["key"] == "like_base" and isinstance(kin.get("like"), int):
                    w["value"] = dump_num(kin["like"])
            out += ws

    took = [CL.PARTS[p][1] for p in parts if p in CL.PARTS]
    head = f"ลอกจาก {sid.get('name') or src} → {n}: " + " · ".join(took)
    if changed:
        head += f"\nแก้ต่าง {len(changed)} จุด: " + " · ".join(changed[:12])
    head += "\nไม่ลอกค่าที่เล่นมา (มิเตอร์ · ประสบการณ์ · ปลดล็อกที่ติดแล้ว · ความทรงจำ) — เริ่มใหม่"
    proposal["note"] = (str(proposal.get("note") or "").strip() + "\n\n" + head
                        + ("\n" + "\n".join(f"· {x}" for x in notes) if notes else "")).strip()
    return out
