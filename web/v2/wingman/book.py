"""BOOK BK1 (10-22) · the Wingman's story book — one read-only picture of the whole save for the 📖 window
(docs/plans/แผนสมุดเรื่อง + ห้องส่งงานข้ามกัน (BOOK).md). เจ้านาย: "ผู้ใช้งานไม่รู้ว่าขาดอะไรบ้างในระหว่างสร้าง".

Only what no route gave yet: places · routes · factions · catalog · money · races · calendar/opening · jobs · plot · the
people list · and `missing` — every gap across the four rooms in one list (the gate's items + every NPC's own rows, one
row per person). The world book (/lore), a person's card (/sheet) and the gate itself keep their own routes.
Reads files only — never walks a clock, never writes."""
import json
from pathlib import Path

ROOMS = ("world", "pc", "npc", "plot")
GROUP_ROOM = {"pc": "pc", "plot": "plot"}          # every other completeness group is the world room's
GRAY_SKIP = ("rulebook", "lore")                   # rulebook: 18 rows that run on defaults · lore: an empty topic is no gap
GRAY_SKIP_ITEMS = ("gauge", "cards")              # play-time rows (divergence · timed beats): empty before play by nature


def _j(fp: Path, default=None):
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except Exception:
        return default


def _L(v) -> dict:
    return v if isinstance(v, dict) else {"th": str(v or ""), "en": str(v or "")}


def _fix(fix_skill):
    """"world/opening" → ("world", "opening") · a bare id → the room that has it · nothing → (None, None)."""
    if not fix_skill:
        return None, None
    room, _, sid = str(fix_skill).rpartition("/")
    if room in ROOMS:
        return room, sid
    from . import orchestrator as O
    for r in ROOMS:
        if sid in O.room_skills(r):
            return r, sid
    return None, None


def voice_hints(db) -> list:
    """VOICEPLAY V5 · a SUGGESTION (gray — play is never blocked): the PC and every NPC that is not a passer-by (tier main/support) with no
    voice section with sample lines in speech.json (a person npcgen made has only a tic + stance — promoted to main/support, they get the offer). A person still waiting to be filled gets their own rows first. The words name the command."""
    from web.v2 import voicecard as VC
    from . import npcs as NP
    db = Path(db)
    out = []

    def hint(aid, name, room):
        th = f"{name} — ยังไม่มีหมวดเสียง (ตัวอย่างบทพูด) — สั่ง เติมเสียงให้ {name} ได้"
        en = f"{name} — no voice section yet (sample lines) — you can say: fill the voice for {name}"
        return {"level": "gray", "label": {"th": th, "en": en}, "room": room, "skill": "voice",
                **({"who": aid} if room == "npc" else {})}
    pc = _j(db / "Actors" / "pc" / "identity.json", {}) or {}
    if str(pc.get("name") or "").strip() and not VC.load_db(db, "pc").get("examples"):
        out.append(hint("pc", str(pc["name"]).strip(), "pc"))
    for p in NP.roster(db):
        if p.get("dead") or p.get("pending") or p.get("tier") == "extra" or VC.load_db(db, p["id"]).get("examples"):
            continue
        out.append(hint(p["id"], p["name"], "npc"))
    return out


def missing(db, gate=None) -> list:
    """[{level red|yellow|gray, label{th,en}, room, skill?, who?}] — red first. The gate's "N people still waiting" row
    is replaced by one row per person (which rows they lack, the room's own fix skill for the first of them)."""
    from . import gate as G, npcs as NP
    g = gate if gate is not None else G.evaluate(db)
    out = []
    gate_ids = set()
    for i in g.get("items") or []:
        if not i.get("missing") or i.get("id") == "npc_pending":
            continue
        room, sid = _fix(i.get("fix_skill"))
        out.append({"level": i.get("level") or "yellow", "label": _L(i.get("label")), "room": room or "world",
                    **({"skill": sid} if sid else {})})
        gate_ids.add(i.get("id"))
    for p in NP.roster(db):
        if p.get("dead"):
            continue
        rows = [r for r in NP.rows(db, p["id"], "th") if not r["ok"]]
        if not rows:
            continue
        en = [r for r in NP.rows(db, p["id"], "en") if not r["ok"]]
        out.append({"level": "yellow", "room": "npc", "who": p["id"], "skill": rows[0].get("fix"),
                    "label": {"th": f"{p['name']} — ขาด {len(rows)}: " + " · ".join(r["label"] for r in rows),
                              "en": f"{p['name']} — {len(en)} missing: " + " · ".join(r["label"] for r in en)},
                    "rows": [{"id": r["id"], "label": r["label"], "skill": r.get("fix")} for r in rows]})
    out += voice_hints(db)                          # VOICEPLAY V5 · a suggestion, never blocking
    for grp in g.get("completeness") or []:
        if grp.get("id") in GRAY_SKIP:
            continue
        for it in grp.get("items") or []:
            lab = _L(it.get("label"))
            if it.get("status") not in ("unset", "missing") or it.get("id") in GRAY_SKIP_ITEMS:
                continue
            if grp.get("id") == "start" and it.get("status") == "missing" and "start" in gate_ids:
                continue                            # the gate's own start row already says it (red, with its fix)
            gl = _L(grp.get("label"))
            out.append({"level": "red" if it.get("status") == "missing" else "gray",
                        "room": GROUP_ROOM.get(grp.get("id"), "world"), "group": grp.get("id"),
                        "label": {"th": f"{gl['th']} › {lab['th']}", "en": f"{gl['en']} › {lab['en']}"}})
    rank = {"red": 0, "yellow": 1, "gray": 2}
    out.sort(key=lambda m: rank.get(m["level"], 3))
    return out


def build(db) -> dict:
    from web.v2 import atlas, items as IT, races as RACES, plot as PL
    from . import gate as G, npcs as NP, sheet as SH
    db = Path(db)
    W = db / "World"
    places = [{k: p.get(k) for k in ("id", "name", "parent", "layer_name", "about", "can", "region", "mobile")}
              | {"owner": ((p.get("owner") or {}).get("actual") if isinstance(p.get("owner"), dict) else p.get("owner"))}
              for p in atlas.load_places(db).values()]
    factions = []
    fd = W / "factions"
    for f in sorted(fd.iterdir()) if fd.is_dir() else []:
        c = _j(f / "faction.json")
        if isinstance(c, dict):
            factions.append({k: c.get(k) for k in ("name", "kind", "about", "ranks", "relations", "home")} | {"id": c.get("id") or f.name})
    money_id = IT.economy()["money"]["id"]
    cats = {}
    cd = W / "catalog"
    for fp in sorted(cd.glob("*.json")) if cd.is_dir() else []:
        rows = [{k: i.get(k) for k in ("id", "name", "cat", "price", "price_tier", "kg", "tags", "slots", "about")}
                for i in (_j(fp, {}) or {}).get("items") or [] if isinstance(i, dict) and i.get("id") != money_id]
        if rows:
            cats[fp.stem] = rows
    pa, pb, pst = PL.load_arcs(db), PL.load_beats(db), PL.load_state(db)
    gate = G.evaluate(db)
    pc = _j(db / "Actors" / "pc" / "identity.json", {}) or {}
    return {
        "title": db.name,
        "meta": {k: v for k, v in (_j(db / "Meta.json", {}) or {}).items() if k in ("title", "genre", "tone", "era", "narration_lang", "mature")},
        "places": places,
        "routes": (_j(W / "routes.json", {}) or {}).get("routes") or [],
        "factions": factions,
        "catalog": cats,
        "currency": IT.currency(db).get("units") or [],
        "races": RACES.table(db),
        "calendar": _j(W / "calendar.json", {}) or {},
        "opening": _j(W / "opening.json", {}) or {},
        "jobs": (_j(W / "jobs.json", {}) or {}).get("jobs") or [],
        "plot": {"premise": pa["premise"], "arcs": pa["arcs"], "beats": pb,
                 "state": {k: (v or {}).get("s") for k, v in (pst.get("beats") or {}).items()}},
        "people": SH.people_list(db),
        "roster": NP.roster(db),
        "pc_home": pc.get("home"),
        "gate": gate,
        "missing": missing(db, gate),
    }


# ── MKUL MK4b (10-23) · the "ป้าย + ปลดล็อก" tab: every person's marks and unlocks, in plain words, played by the machine ──
def _warns_mark(save, who, mid, d, defs, now):
    from web.v2 import condsim as CS, marks as MK
    out = []
    try:
        sm = CS.summary(save, who, d.get("when") or {}, d.get("toward"), now)
        if sm.get("kind") == "now" and sm.get("proven_dead"):
            out.append("ไม่มีวันติด (ไม่ติดในฉากไหนเลย — จำลองทุกท่าแล้ว)")
        out += CS.overlaps(save, who, mid, d, defs, now)
    except Exception:
        sm = {"text": ""}
    return sm.get("text") or "", out


def _warns_unlock(save, who, uid, d, now):
    from web.v2 import condsim as CS, cond as C, unlock as UL
    out = []
    try:
        sm = CS.summary(save, who, d.get("when") or {}, d.get("toward"), now)
        if sm.get("kind") == "count" and sm.get("proven_dead"):
            t = sm.get("count_table") or {}
            out.append(f"ไม่มีวันติด (นับถึง {t.get('ceiling') or 12} ครั้งก็ไม่ติด)")
    except Exception:
        sm = {"text": ""}
    if C.judges(d.get("when") or {}) and d.get("once", True) is not False and not d.get("undo"):
        out.append("🟡 ผู้ตรวจ (โมเดล) ตัดสินครั้งเดียวแล้วติดถาวร — ถ้าเป็นการนับได้ ใช้สูตรนับแทน")
    if UL.never_undo(d):
        out.append("ย้อนไม่มีวันเกิด (ตัวนับไม่ลดลง)")
    for w, mid, mname in UL.mark_on_open(save.db, who, d):
        out.append(f"เปิดป้าย \"{mname}\" ที่เปิดอยู่แล้วตั้งแต่ต้น — ไม่ได้กั้นอะไร")
    return sm.get("text") or "", out


def _prog_text(row: dict) -> str:
    """BADGEFX · 'ตอนนี้ 3 / 6' from the engine's own leaves (counts and dates only)."""
    from web.v2 import vars as V, cond as C
    bits = []
    for l in (row or {}).get("leaves") or []:
        if "v" in l and l.get("cur") is not None and l.get("ops") and not isinstance(l.get("cur"), bool):
            want = " ".join(f"{C.OP_TH.get(o, o)}{x}" for o, x in l["ops"])
            bits.append(f"ตอนนี้ {V.show(l['cur'])} / {want}")
    return " · ".join(bits[:2])


def marks_view(db) -> dict:
    """{people: [{who, name, room, marks: [...], unlocks: [...]}], now_possible: [...]} — read-only (files + the simulator)."""
    from web.v2 import marks as MK, unlock as UL, cond as C, effects as E, persontext as PT
    from web.v2.scene import Save
    from .registry import now_of
    from . import gaps as GP
    db = Path(db)
    save, now = Save(db), now_of(db)
    stale = {(s["who"], s["id"]) for s in GP.stale_notes(db)}
    people = []
    ids = ["pc"] + [a for a in save.npcs()]
    for who in ids:
        mds, uds = MK.defs(db, who), UL.defs(db, who)
        if not mds and not uds:
            continue
        mst, ust = MK.state(db, who), (UL.state(db, who).get("u") or {})
        rows_m, rows_u = [], []
        prog = {r["id"]: r for r in UL.progress(save, who, now)}
        names = {}
        for mid, d in mds.items():
            sim, warn = _warns_mark(save, who, mid, d, mds, now)
            nm = str(d.get("name") or mid)
            if nm.strip().lower() in names:
                warn.append(f"ชื่อซ้ำกับ [{names[nm.strip().lower()]}]")
            names.setdefault(nm.strip().lower(), mid)
            if (who, mid) in stale:
                warn.append("โน้ตเก่าบอก 🔴 แต่เครื่องทำได้แล้ว")
            rows_m.append({"id": mid, "name": nm, "when": C.words(d.get("when") or {}, save),
                           "when_short": C.short(d.get("when") or {}, save, who), "sim": sim,
                           "group": MK.group_of(mid, d), "last": MK.last_th(d),
                           "then": [E.words(e, save) for e in d.get("then") or []],
                           "then_short": [E.short(e, save) for e in d.get("then") or []],
                           "frame": PT.render(d.get("frame") or "", db, who, d.get("toward"))[:300],
                           "text": PT.render(d.get("text") or "", db, who, d.get("toward"))[:300],
                           "on": bool((mst.get(mid) or {}).get("on")), "n": int((mst.get(mid) or {}).get("n") or 0), "warn": warn})
        names = {}
        for uid, d in uds.items():
            sim, warn = _warns_unlock(save, who, uid, d, now)
            nm = str(d.get("name") or uid)
            if nm.strip().lower() in names:
                warn.append(f"ชื่อซ้ำกับ [{names[nm.strip().lower()]}] — ติดพร้อมกันได้ทั้งคู่")
            names.setdefault(nm.strip().lower(), uid)
            if (who, uid) in stale:
                warn.append("โน้ตเก่าบอก 🔴 แต่เครื่องทำได้แล้ว")
            rec = ust.get(uid) or {}
            rows_u.append({"id": uid, "name": nm, "when": C.words(d.get("when") or {}, save),
                           "when_short": C.short(d.get("when") or {}, save, who), "progress": _prog_text(prog.get(uid)), "sim": sim,
                           "then": [PT.render(E.words(e, save), db, who, d.get("toward")) for e in d.get("then") or []],
                           "then_short": [PT.render(E.short(e, save), db, who, d.get("toward")) for e in d.get("then") or []],
                           "undo": C.words(d["undo"], save) if d.get("undo") else "",
                           "on": bool(rec.get("on")), "done": bool(rec.get("done")), "warn": warn})
        from web.v2 import shortplan as SP                    # PLANSHORT P7 · their running short plan, in words
        pl = SP.state(db, who)
        plan_row = None
        if pl and pl.get("steps"):
            cur = pl["steps"][min(int(pl.get("step") or 0), len(pl["steps"]) - 1)]
            plan_row = {"title": pl.get("title"), "target": pl.get("target"), "step": int(pl.get("step") or 0),
                        "n": len(pl["steps"]), "now": SP.step_words(save, cur), "why": pl.get("why"),
                        "steps": [SP.step_words(save, s) for s in pl["steps"]]}
        people.append({"who": who, "name": save.name(who), "room": "pc" if who == "pc" else "npc",
                       "marks": rows_m, "unlocks": rows_u, "plan": plan_row})
    return {"people": people, "now_possible": GP.resolved(db)}
