"""v2 8A · the start gate — what a save must have before ▶, and a completeness map for the Wingman panel.

Contract: docs/plans/v2 เฟส 8A · สัญญากลาง §8. Read-only: never writes. 🔴 = ▶ refuses · 🟡 = advice only.

START TIME ("เมื่อไร") — 10-03 (เจ้านาย "จัดการได้เลย"): the author's own opening file says it,
    World/opening.json  {"text", "place", "when": {"time": "17:00" | "เย็น", "date": "1905-01-22"}}   (both optional)
and v2_begin sets the clock from it at turn 0 through v1's two doors (clock.set_story_clock · set_story_start) — so the
author log carries it (World/ is author scope: an undo or a reset-play keeps it) and the clock stays the one truth after
▶. No `when` = the engine default (08:00 · the save's creation date) → 🟡 advice, never red: every save made before
this still starts. A `when` the parser cannot read → 🔴 `start` (it would silently become 08:00).
"""
import json, re
from pathlib import Path

PC = "pc"


def _read(fp, default=None):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return default


def _by(db, file, key):
    """Who set it — via src.get (W1's src.py). None when the module is missing, errors, or there is no mark."""
    try:
        from web.v2.wingman import src
        s = src.get(db, file, key)
        return (s or {}).get("by") or None
    except Exception:
        return None


def _L(th, en):
    return {"th": th, "en": en}


def _places(db) -> dict:
    try:
        from web.v2 import atlas
        return atlas.load_places(db)
    except Exception:
        return {}


def _draft(db) -> str:
    try:
        return (Path(db) / "PP_Page" / "world_setting.md").read_text(encoding="utf-8")
    except Exception:
        return ""


def _factions(db) -> int:
    root = Path(db) / "World" / "factions"
    return len(list(root.glob("*/faction.json"))) if root.is_dir() else 0


def _looks_ok(db) -> bool:
    """8C · basic looks = a height and at least one of hair/eyes/skin (what the narrator needs to show a stranger)."""
    lk = _read(Path(db) / "Actors" / PC / "looks.json", {}) or {}
    return bool(lk.get("height_cm")) and any(lk.get(k) for k in ("hair", "eyes", "skin"))


_YOU = re.compile(r"คุณ(?!ภาพ|สมบัติ|ค่า|ธรรม|ประโยชน์|ลักษณะ|วุฒิ|ูปการ|หญิง|นาย|ชาย|ป้า|ลุง|ยาย|แม่|พ่อ|ปู่|ย่า|ครู|หมอ)"
                  r"|\b(you|your|yourself)\b", re.I)


def _jj(fp) -> dict:
    try:
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def second_person(text) -> bool:
    """W8 · the narration (quoted lines left out) addresses the reader — "คุณ…"/"you". Words built on คุณ (คุณภาพ ·
    คุณสมบัติ…) are not that."""
    bare = re.sub(r'"[^"]*"|“[^”]*”|「[^」]*」', " ", str(text or ""))
    return bool(_YOU.search(bare))


def opening_when(opening, cfg=None) -> dict:
    """The opening's `when` read the ONE way v2_begin applies it: {"set", "time_min", "date", "bad": [words]}."""
    from web.engine.clock import time_label_min
    import re
    w = (opening or {}).get("when")
    out = {"set": False, "time_min": None, "date": None, "bad": []}
    if w in (None, "", {}):
        return out
    if not isinstance(w, dict):
        out["bad"].append(str(w)[:40]); return out
    t, d = str(w.get("time") or "").strip(), str(w.get("date") or "").strip()
    if t:
        out["time_min"] = time_label_min(t, cfg)
        if out["time_min"] is None:
            out["bad"].append(t[:40])
    if d:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            out["date"] = d
        else:
            out["bad"].append(d[:40])
    out["set"] = bool(out["time_min"] is not None or out["date"]) and not out["bad"]
    return out


def _known_skills() -> set:
    """{"<room>/<id>"} of the skills the registry has today."""
    try:
        from web.v2.wingman import registry
        return {f"{r}/{sid}" for r, sks in registry.load().items() for sid in sks}
    except Exception:
        return set()


_FACTION_WORDS = ("faction", "guild", "ฝ่าย", "สมาคม", "อาณาจักร")


def evaluate(db) -> dict:
    db = Path(db)
    meta = _read(db / "Meta.json", {}) or {}
    ident = _read(db / "Actors" / PC / "identity.json", {}) or {}
    opening = _read(db / "World" / "opening.json", {}) or {}
    places = _places(db)
    lang = str(meta.get("narration_lang") or "").strip()
    pc_name = str(ident.get("name") or "").strip()
    o_place = str(opening.get("place") or "").strip()
    o_text = str(opening.get("text") or "").strip()
    place_ok = bool(o_place) and o_place in places
    when = opening_when(opening)
    start_ok = place_ok and bool(o_text) and not when["bad"]
    genre = str(meta.get("genre") or "").strip()
    race = str(ident.get("race") or "").strip()
    has_cur = bool(_read(db / "World" / "currency.json"))
    n_fac = _factions(db)
    fac_ok = n_fac > 0 or not any(w in _draft(db).lower() for w in _FACTION_WORDS)

    known = _known_skills()

    def item(i, level, th, en, ok, fix):
        # a skill that is not built yet (8B-8E) is no fix — the ▶ panel would offer a button that only errors
        return {"id": i, "level": level, "label": _L(th, en), "missing": not ok, "fix_skill": fix if fix in known else None}

    items = [
        item("lang", "red", "ภาษาของเรื่อง", "Story language", bool(lang), "world/overview"),
        item("pc", "red", "ชื่อตัวละครของคุณ", "Your character's name", bool(pc_name), "pc/identity"),
        item("start", "red", "จุดเริ่มเรื่อง (ที่ในแผนที่ + ข้อความเปิด)", "Starting point (a mapped place + opening text)",
             start_ok, "world/opening"),
        item("start_when", "yellow", "เวลาเริ่มเรื่อง (ไม่ตั้ง = 08:00)", "When the story starts (unset = 08:00)",
             when["set"] or bool(when["bad"]), "world/opening"),
        item("genre", "yellow", "แนวเรื่อง", "Genre", bool(genre), "world/overview"),
        item("pc_race", "yellow", "เผ่าของตัวละคร", "Character's race", bool(race), "pc/identity"),
        # 8C (plan 10.1 · 🟡 race/sex/basic looks): the narrator describes a body it was given, never a guess
        item("pc_sex", "yellow", "เพศของร่างตัวละคร", "Character's body sex", bool(str(ident.get("sex") or "").strip()), "pc/identity"),
        item("pc_looks", "yellow", "รูปพรรณพื้นฐานของตัวละคร", "Character's basic looks", bool(_looks_ok(db)), "pc/looks"),
        item("currency", "yellow", "เงินของโลก", "World currency", has_cur, "world/economy"),
        item("factions_named", "yellow", "ฝ่ายที่ร่างพูดถึงแต่ยังไม่มีการ์ด", "Factions the draft mentions have cards",
             fac_ok, "world/faction"),
    ]
    # K3b · a race on a card with no body of its own and no stand-in chosen walks as human by guess — say so (🟡)
    from web.v2 import races as RACES
    used = sorted({str(c.get("race")) for f in ((db / "Actors").iterdir() if (db / "Actors").is_dir() else [])
                   for c in [_read(f / "identity.json", {}) or {}] if isinstance(c, dict) and c.get("race")})
    stand = RACES.stand_ins(db, used)
    items.append(item("race_body", "yellow", "เผ่าที่ยังไม่ได้เลือกร่างกาย (ตอนนี้ใช้ร่างมนุษย์ไปก่อน)",
                      "Races with no body chosen yet (walking as human for now)",
                      not any(not s["declared"] for s in stand), "world/races"))
    from web.v2 import lore as LORE_
    _fit, _need = LORE_.core_lines(db)
    items.append(item("lore_core", "yellow", f"ข้อหลักในสมุดโลกยาวเกิน ({_need}/{LORE_.CORE_CAP} ตัวอักษร) — ผู้เล่าจะไม่เห็นข้อท้ายๆ",
                      f"World-book core entries too long ({_need}/{LORE_.CORE_CAP} chars) — the narrator misses the last ones",
                      _need <= LORE_.CORE_CAP, "world/lore"))
    # STARTPIN 12-22 · a save with a generated galaxy: the opening and the author's places have a spot in it (🟡 — a story still starts without)
    from web.v2.cosmos import world as COSMOS_
    if COSMOS_.enabled(db):
        from web.v2.cosmos import pinaddr as PA_
        loose = PA_.unpinned(db, places)
        t_ = PA_.target(places, o_place) if o_place in places else None
        items.append(item("start_addr", "yellow", "จุดเริ่มยังไม่มีที่อยู่ในจักรวาล", "The starting place has no spot in the galaxy", t_ not in loose, "world/cosmos"))
        rest = [q for q in loose if q != t_]
        if rest:
            items.append(item("place_addr", "yellow", f"สถานที่ทำมือที่ยังไม่มีที่อยู่ในจักรวาล ({len(rest)})", f"Hand-made places with no spot in the galaxy ({len(rest)})", False, "world/cosmos"))
    # 8D · a skeleton from the PC room's /ความสัมพันธ์ plays (checked 8C-C4) but has no face, mind or home yet — 🟡 only:
    # a story with no NPCs at all still starts
    from . import npcs as NP_
    n_pend = sum(1 for r in NP_.roster(db) if r["pending"])
    items.append(item("npc_pending", "yellow", f"คนที่ยังรอเติม {n_pend} คน (ยังไม่มีหน้าตา/นิสัย/ที่อยู่)",
                      f"{n_pend} people still waiting to be filled (no looks/mind/home yet)", n_pend == 0, "npc/fill"))
    # ZOMFIX 12-30 · a filled card with no home and no place stands nowhere: never in a scene, reached by nobody
    lost_ = nowhere(db, {r["id"] for r in NP_.roster(db) if r["pending"]})
    items.append(item("npc_nowhere", "yellow", f"คนที่ยังไม่มีที่อยู่ในแผนที่ ({len(lost_)}): " + ", ".join(lost_),
                      f"People who are nowhere on the map ({len(lost_)}): " + ", ".join(lost_), not lost_, "npc/fill"))
    # WANT W3 (10-25) · a mature story whose cards aim someone at a named person (their sexual drive line names them) while
    # the machine's desire toward them is 0 — every system that picks a target would miss them (🟡 · fixed in /ใกล้ชิด)
    if (meta or {}).get("mature"):
        want_miss = want_gaps(db)
        items.append(item("want_gap", "yellow",
                          "นิสัยทางเพศพูดถึงคนที่อยากได้ แต่ค่าปรารถนายังเป็น 0: " + ", ".join(f"{a}→{x}" for a, x in want_miss[:4]),
                          "A sexual drive names someone they want, but the desire is 0: " + ", ".join(f"{a}→{x}" for a, x in want_miss[:4]),
                          not want_miss, "npc/intim"))
    reds = [i for i in items if i["level"] == "red" and i["missing"]]
    yellows = [i for i in items if i["level"] == "yellow" and i["missing"]]
    level = "red" if reds else ("yellow" if yellows else "ok")

    def row(i, th, en, status, by=None, summary=""):
        return {"id": i, "label": _L(th, en), "status": status, "by": by, "summary": summary}

    def meta_row(i, th, en, key, val):
        return row(i, th, en, "set" if val else "unset", _by(db, "Meta.json", key) if val else None, str(val or ""))

    overview = [
        row("lang", "ภาษา", "Language", "set" if lang else "missing",
            _by(db, "Meta.json", "narration_lang") if lang else None, lang),
        meta_row("genre", "แนว", "Genre", "genre", genre),
        meta_row("tone", "โทน", "Tone", "tone", str(meta.get("tone") or "").strip()),
        meta_row("era", "ยุค", "Era", "era", str(meta.get("era") or "").strip()),
    ]
    idf = f"Actors/{PC}/identity.json"
    def id_row(i, th, en, key):
        v = ident.get(key)
        ok_ = v not in (None, "")
        return row(i, th, en, "set" if ok_ else "unset", _by(db, idf, key) if ok_ else None, str(v) if ok_ else "")
    lk = _read(db / "Actors" / PC / "looks.json", {}) or {}
    sp = _read(db / "Actors" / PC / "speech.json", {}) or {}
    sk = _read(db / "Actors" / PC / "skills.json", {}) or {}
    n_items = len([r for r in (_read(db / "Actors" / PC / "items.json", {}) or {}).get("rows") or [] if isinstance(r, dict)])
    pcg = [
        row("name", "ชื่อ", "Name", "set" if pc_name else "missing",
            _by(db, f"Actors/{PC}/identity.json", "name") if pc_name else None, pc_name),
        row("race", "เผ่า", "Race", "set" if race else "unset",
            _by(db, f"Actors/{PC}/identity.json", "race") if race else None, race),
        id_row("sex", "เพศของร่าง", "Body sex", "sex"),
        id_row("age", "อายุ", "Age", "age"),
        row("looks", "รูปพรรณ", "Looks", "set" if _looks_ok(db) else "unset", None,
            " · ".join(lk.get("signature") or [])[:60]),
        row("background", "ภูมิหลัง", "Background", "set" if ident.get("about") else "unset", _by(db, idf, "about") if ident.get("about") else None, ""),
        row("speech", "วิธีพูด", "Speech", "set" if (sp.get("base") or {}).get("self") else "unset", None,
            "/".join(x for x in ((sp.get("base") or {}).get("self"), (sp.get("base") or {}).get("end")) if x)),
        row("skills", "ทักษะ", "Skills", "set" if sk.get("skills") else "unset", None, str(len(sk.get("skills") or {})) if sk.get("skills") else ""),
        row("gear", "ของติดตัว", "Gear", "set" if n_items else "unset", None, str(n_items) if n_items else ""),
    ]
    if start_ok:
        st = "set"
    elif o_place and o_text:
        st = "check"                                  # both written but the place is not on the map / `when` unreadable
    else:
        st = "missing"
    # W8 · an opening in the second person ("คุณ…") — turn 0 then speaks in another voice than the narrator from turn 1
    # (third person, never "คุณ") and, being history, pulls "คุณ" back into play. Shown, never red: ▶ still works.
    you = bool(st == "set" and second_person(o_text))
    start = [row("opening", "ที่ + ข้อความเปิด", "Place + opening text", "check" if you else st,
                 _by(db, "World/opening.json", ""),
                 ("ใช้ 'คุณ' — ผู้เล่าใช้บุรุษที่ 3 · ร่างใหม่ได้" if you else o_place) if st != "missing" else ""),
             row("when", "เวลาเริ่ม", "Start time",
                 "check" if when["bad"] else ("set" if when["set"] else "default"),
                 _by(db, "World/opening.json", "when") if when["set"] else None,
                 " · ".join(when["bad"]) if when["bad"] else " ".join(x for x in (
                     when["date"] or "", f"{when['time_min'] // 60:02d}:{when['time_min'] % 60:02d}" if when["time_min"] is not None else "") if x))]
    # W9 · what /กำหนดการ put on the game clock (the plot's timed beats have their own row under พล็อต)
    sd = db / "Schedule" / "active"
    wa = [c for f in (sorted(sd.glob("wa_*.json")) if sd.is_dir() else []) for c in [_jj(f)] if c.get("state") == "set"]
    start.append(row("schedule", "กำหนดการบนนาฬิกา", "On the game clock", "set" if wa else "unset", None,
                     " · ".join(f"{c.get('what', '')[:24]} (วัน {int(c['due_min']) // 1440 + 1})" for c in wa[:3]
                                if c.get("due_min") is not None) + (f" +{len(wa) - 3}" if len(wa) > 3 else "")))
    # 8B-B5 · the panel covers every world skill (B1-B4): one row per thing a skill sets, read the way the engine reads it
    if isinstance(meta.get("mature"), bool):
        overview.append(row("mature", "โหมดผู้ใหญ่", "Mature mode", "set", _by(db, "Meta.json", "mature"),
                            "on" if meta["mature"] else "off"))
    else:
        overview.append(row("mature", "โหมดผู้ใหญ่", "Mature mode", "default", None, "off"))
    cal = _read(db / "World" / "calendar.json", {}) or {}
    cal_set = bool(cal.get("months") or cal.get("week") or cal.get("year") or cal.get("start"))
    start.append(row("calendar", "ปฏิทิน · วันเริ่ม", "Calendar · start date", "set" if cal_set else "default",
                     _by(db, "World/calendar.json", "") if cal_set else None,
                     " · ".join(x for x in (f"{len(cal.get('months') or [])} months" if cal.get("months") else "",
                                            "start date" if cal.get("start") else "") if x)))
    cur = _read(db / "World" / "currency.json", {}) or {}
    money = [row("currency", "เงิน", "Currency", "set" if has_cur else "unset",
                 _by(db, "World/currency.json", "") if has_cur else None,
                 " · ".join(str(u.get("th") or u.get("id")) for u in cur.get("units") or [] if isinstance(u, dict)))]
    n_items = 0
    for fp in sorted((db / "World" / "catalog").glob("*.json")) if (db / "World" / "catalog").is_dir() else []:
        if fp.name != "born.json":                    # born.json = met during play, not the author's catalog
            n_items += len((_read(fp, {}) or {}).get("items") or [])
    money.append(row("items", "ของในโลก", "Items", "set" if n_items else "default", None, str(n_items)))
    n_jobs = len([j for j in (_read(db / "World" / "jobs.json", {}) or {}).get("jobs") or [] if isinstance(j, dict)])
    money.append(row("jobs", "อาชีพ", "Jobs", "set" if n_jobs else "default", None, str(n_jobs)))
    n_routes = len((_read(db / "World" / "routes.json", {}) or {}).get("routes") or [])
    mp = [row("places", "สถานที่", "Places", "set" if places else "unset", None, str(len(places))),
          row("routes", "เส้นทาง", "Routes", "set" if n_routes else "unset", None, str(n_routes))]
    pw_dir = db / "World" / "powers"
    n_pw = len(list(pw_dir.glob("*.json"))) if pw_dir.is_dir() else 0
    pw = [row("powers", "พลังพิเศษ", "Powers", "set" if n_pw else "unset", None, str(n_pw))]
    from web.v2 import powers as _PWR                # PEEK P3 · each power with its types' effects in plain words
    for _pid, _p in sorted(_PWR.all_(db).items()):
        _p = _PWR.norm(db, _p)
        pw.append(row(f"power:{_pid}", f"· {_p.get('name') or _pid}", f"· {_p.get('name') or _pid}",
                      "check" if _p.get("review") or not _PWR.types_of(db, _p) else "set", None, _PWR.card_words(db, _p)))
    fg = [row("factions", "ฝ่าย", "Factions",
              "set" if n_fac else ("check" if not fac_ok else "unset"), None, str(n_fac))]
    rb = []
    try:
        from web.v2 import rulebook
        for kind, k in rulebook.kinds().items():
            try:
                own = rulebook.own(db, kind)
            except Exception:                         # a rules file the machine cannot read: shown, not hidden
                rb.append(row(kind, k.get("th") or kind, k.get("en") or kind, "check"))
                continue
            srcs = own.get("_src") or {}
            keys = [x for x in own if x != "_src"]
            if keys:
                best = min((s.get("by") for s in srcs.values() if s.get("by") in rulebook.RANK),
                           key=lambda b: rulebook.RANK[b], default=None)
                rb.append(row(kind, k.get("th") or kind, k.get("en") or kind, "set", best, str(len(keys))))
            else:
                rb.append(row(kind, k.get("th") or kind, k.get("en") or kind,
                              "default" if k.get("default") else "unset"))
    except Exception:
        pass
    # K3 · the world book: one row per topic (how many entries) — the text the narrator reads
    from web.v2 import lore as LORE
    lb = [row(t, th, en, "set" if n else "unset", None, str(n) if n else "")
          for t, n in LORE.counts(db).items() for th, en in [LORE.TOPICS[t]]]
    rc = [row(s["id"], s["name"], s["name"], "default" if s["declared"] else "check",
              _by(db, RACES.FILE, "races." + s["id"]) if s["declared"] else None, "ร่าง " + s["body"])
          for s in stand]
    rc += [row(rid, str(r.get("name") or rid), str(r.get("name") or rid), "set", _by(db, RACES.FILE, "races." + rid), "")
           for rid, r in RACES.table(db).items() if rid not in {s["id"] for s in stand}]
    # 8E · the plot (never red, never yellow: a story plays with no plot — the rows only say what is there)
    from web.v2 import plot as PL_
    pa, pb, pst = PL_.load_arcs(db), PL_.load_beats(db), PL_.load_state(db)
    cards = [f for f in (db / "Schedule" / "active").glob("pb_*.json")] if (db / "Schedule" / "active").is_dir() else []
    decided = sum(1 for b in pb if PL_.state_of(pst, b) in PL_.DECIDED)
    g_ = PL_.gauge(db, pst, pb)
    plg = [row("premise", "พรีมิส", "Premise", "set" if pa["premise"] else "unset", summary=pa["premise"][:40]),
           row("arcs", "ภาค", "Arcs", "set" if pa["arcs"] else "unset", summary=str(len(pa["arcs"])) if pa["arcs"] else ""),
           row("beats", "บีต", "Beats", "set" if pb else "unset", summary=f"{len(pb)} · ตัดสินแล้ว {decided}" if pb else ""),
           row("cards", "บีตที่มีวันนัด", "Timed beats", "set" if cards else "unset", summary=str(len(cards)) if cards else ""),
           row("hold", "ความยึดต้นฉบับ", "Canon hold", "set" if meta.get("canon_hold") else "default", summary=PL_.hold(db)),
           row("gauge", "ความต่างจากแผน", "Divergence", "set" if g_ else "unset", summary=f"{round(g_.get('all', 0) * 100)}%" if g_ else "")]
    groups = [("overview", "ภาพรวม", "Overview", overview), ("pc", "ตัวละครของคุณ", "Your character", pcg),
              ("start", "จุดเริ่ม", "Start", start), ("money", "เงิน", "Money", money),
              ("map", "แผนที่", "Map", mp), ("factions", "ฝ่าย", "Factions", fg), ("powers", "พลัง", "Powers", pw),
              ("rulebook", "สมุดกฎ", "Rulebook", rb), ("races", "เผ่า", "Races", rc), ("lore", "สมุดโลก", "World book", lb),
              ("plot", "พล็อต", "Plot", plg)]
    return {"level": level, "items": items,
            "completeness": [{"id": i, "label": _L(th, en), "items": r} for i, th, en, r in groups]}


def nowhere(db, skip=()) -> list:
    """The names of the living, filled people whose place comes out empty."""
    from web.v2.scene import Save
    try:
        save = Save(db)
        return [save.name(a) for a in save.npcs() if a not in skip and not save.where(a)
                and not (save.actors.get(a) or {}).get("dead") and not (Path(db) / "Actors" / a / "dead.json").is_file()]
    except Exception:
        return []


def want_gaps(db) -> list:
    """WANT W3 · [(a, x)] an NPC whose `drive` (the sexual drive line) names another person (their name or id) while the
    desire toward that person (Actors/<a>/intim/<x>.json) is 0."""
    db = Path(db)
    root = db / "Actors"
    if not root.is_dir():
        return []
    names = {}
    for f in root.iterdir():
        c = _read(f / "identity.json", {}) or {}
        if f.is_dir() and isinstance(c, dict):
            names[f.name] = [n for n in {str(c.get("name") or "").strip(), f.name} if len(n) >= 2]
            first = str(c.get("name") or "").split()
            names[f.name] += [w for w in first if len(w) >= 2]
    from collections import Counter                   # a family name two people share (นากุโมะ) names nobody in particular
    seen = Counter(w for ns in names.values() for w in set(ns))
    names = {k: [n for n in ns if seen[n] == 1] for k, ns in names.items()}
    out = []
    for f in sorted(root.iterdir()):
        if not f.is_dir() or f.name == PC:
            continue
        body = _read(f / "intim.json", {}) or {}
        drive = str(body.get("drive") or "")
        lost = body.get("desire_to") if isinstance(body.get("desire_to"), dict) else {}   # ZOMFIX · set where the game does not read
        from web.v2 import want as _WT
        gw = _WT.table().get("goal_words") or []
        aimed = {str(g.get("who")) for g in ((_read(f / "goals.json", {}) or {}).get("goals") or [])
                 if isinstance(g, dict) and g.get("who") and any(w in str(g.get("why") or "") for w in gw)}
        for x, ns in sorted(names.items()):
            if x == f.name or not (x in aimed or lost.get(x) or (drive and any(n in drive for n in ns))):
                continue
            if int((_read(f / "intim" / f"{x}.json", {}) or {}).get("desire") or 0) == 0:
                out.append((f.name, x))
    return out
