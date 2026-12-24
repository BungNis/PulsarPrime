"""v2 · W11 (10-10 · เจ้านาย "ตอนนี้ตาบอดเพราะไม่เห็นว่าค่าสถานะคืออะไร") — one character's whole sheet for the Wingman,
the AUTHOR's view: every value the engine holds, grouped, as numbers AND the words the game shows. Read-only — never
walks a clock. Built from the same readers the play screen uses (screen.pc_body · people.person · skills.base_stats),
so a number here is the number the turn will use.

    {ok, who, name, kind: pc|npc, sections: [{id, title{th,en}, fold?, rows: [{k{th,en}, v, word?, bar?{v,max,worse}}]}]}

10-10 (เจ้านาย: "ฉันต้องการเห็นค่าสถานะโดยละเอียด … ค่าความสัมพันธ์ … ร่างกาย … บุคลิกนิสัย") — its own tab in the right
panel (Wingman + play screen, sheetview.js mount) · numbers through _n (exact "a/b" values) · a section that fails is
left out, never the page · + personality (Big Five numbers) · feelings · doing · every goal · the PC's sheet shows how
each person feels about the PC · the adult layer only with mature mode on and intim.adult (the one age wall).
"""
import json
from pathlib import Path

L = lambda th, en: {"th": th, "en": en}
BASE = {"str": L("แข็งแรง", "Strength"), "agi": L("คล่องแคล่ว", "Agility"), "end": L("อดทน", "Endurance"),
        "int": L("ปัญญา", "Intellect"), "per": L("รับรู้", "Perception"), "cha": L("เสน่ห์", "Charisma")}
AXES = {"bond": L("ผูกพัน", "Bond"), "trust": L("ไว้ใจ", "Trust"), "like": L("ชอบ", "Like"), "respect": L("นับถือ", "Respect"),
        "fear": L("กลัว", "Fear"), "resent": L("แค้นเคือง", "Resentment")}
REVEAL = {"open": L("เห็นได้ทันที", "seen at once"), "learn": L("ต้องรู้จักก่อน", "learned"),
          "secret": L("ความลับ", "secret"), "author": L("ผู้เขียนเท่านั้น", "author only")}
FIELDS = {"name": L("ชื่อ", "Name"), "role": L("บทบาท", "Role"), "age": L("อายุ", "Age"), "about": L("ประวัติ", "Background"),
          "home": L("ที่อยู่", "Home"), "looks": L("รูปลักษณ์", "Looks"), "secret": L("ความลับ", "Secret")}


def _j(fp):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return {}


def _row(th, en, v, word=None, bar=None, keep: bool = False):
    if v in (None, "", [], {}):
        if not keep:
            return None
        return {"k": L(th, en), "v": None}          # PCARD Q11 · a field every card has, not written yet → the page shows "?"
    r = {"k": L(th, en), "v": v if isinstance(v, (str, int, float, dict)) else json.dumps(v, ensure_ascii=False)}
    if word:
        r["word"] = word
    if bar:
        r["bar"] = bar
    return r


def _sec(sid, th, en, rows, fold: bool = False):
    rows = [r for r in rows if r]
    if not rows:
        return None
    return {"id": sid, "title": L(th, en), "rows": rows, **({"fold": True} if fold else {})}


def badges_section(save, who, now_min):
    """PCARD 11-13 (เจ้านาย: "ขอป้ายของผู้เล่นขึ้นด้วยถ้าติด") · the player's own badges on its card: the unlocks that are
    ON right now, in the same words the 🏷 book page uses. Only "ติด" ones — a badge that is not on is not shown, and
    the special marks keep their own section (`mark_section` already lists them for the PC)."""
    from web.v2 import unlock as UL, effects as E
    rows = []
    try:
        ust = UL.state(save.db, who).get("u") or {}
        for uid, d in (UL.defs(save.db, who) or {}).items():
            if not (ust.get(uid) or {}).get("on"):
                continue
            th = str(d.get("name") or uid)
            then = " · ".join(x for x in (E.short(e, save) for e in d.get("then") or []) if x)
            rows.append(_row("🔓 " + th, uid, "ติด", word=(then[:240] or None)))
    except Exception:
        pass
    return _sec("badges", "ป้ายที่ติด", "Badges on", rows, fold=True)


def _items(rows):
    return " · ".join(f"{x.get('name') or x.get('id')}" + (f" ×{x['n']}" if int(x.get("n") or 1) > 1 else "")
                      + (f" ({x.get('slot_th') or x.get('hand_th')})" if x.get("slot_th") or x.get("hand_th") else "")   # PCARD · which hand too
                      + (" [พัง]" if x.get("broken") else "")
                      for x in rows or [])


def _n(x, nd: int = 1):
    """Any stored number → a plain number for the page. 🩸 10-10: rel axes are kept exact as "a/b" ("8473/125") and the
    W11 sheet ran float() on them — every NPC with a moved relationship answered 500 (the page said "could not load")."""
    from web.v2.values import num
    try:
        v = round(float(num(x)), nd)
    except Exception:
        return 0
    return int(v) if v == int(v) else v


def _portrait_v(db, who):
    from web.v2 import portrait as PT          # SHAREKIT ③ · the card's picture (0 = none) — the page adds ?v= to its URL
    PT.adopt(db, who)                           # ④ · a picture that came with a card lands the first time the card is drawn
    return PT.version(db, who)


def _safe(fn, *a, **k):
    """One section that cannot be read is left out — never the whole sheet (the W11 lesson above)."""
    try:
        return fn(*a, **k)
    except Exception:
        return None


def _clock(t):
    t = int(t)
    return f"วันที่ {t // 1440 + 1} {t % 1440 // 60:02d}:{t % 60:02d}"


AX_BAR = lambda v, ax: {"v": float(_n(v)), "max": 100.0, "worse": "high" if ax in ("fear", "resent") else "low"}


def grow_section(db, who):
    """GROW A (10-17) · the card that grew with the story: each pack (when · result) and every value the story wrote —
    the author reads it here and changes anything by talking (their word then wins for good)."""
    from web.v2 import grow as GR
    v = GR.review(db, who)
    if not v["packs"] and not v["fields"]:
        return None
    names = {k: (r.get("th") or k) for k, r in (GR.table(db).get("packs") or {}).items()}
    words = {"done": "เขียนแล้ว", "none": "ไม่มีอะไรต้องเติม", "fail": "ล้ม"}
    rows = [_row(f"ห่อ {p} {names.get(p, '')}", f"Pack {p}", f"เทิร์น {r.get('turn')} · {words.get(r.get('result'), r.get('result'))}"
                 + (f" · {'; '.join(r.get('errors') or [])}" if r.get("errors") else ""))
            for p, r in sorted(v["packs"].items())]
    rows += [_row("เติมจากเรื่อง", "Written by the story", f.get("th") or k.split("|", 1)[-1], word=f"{f.get('pack')} · T{f.get('turn')}")
             for k, f in sorted(v["fields"].items(), key=lambda x: (x[1].get("pack") or "", x[0]))]
    if v["running"]:
        rows.append(_row("กำลังเขียน", "Writing now", "ใช่"))
    return _sec("grow", "การ์ดโตตามเรื่อง", "Grown by the story", rows, fold=True)


def rel_section(sid, th, en, view: dict):
    """One relationship (author view of rel.py): label · six axes as number + word + bar · debts · the last thing."""
    if not view:
        return None
    last = view.get("last") or {}
    h = view.get("heart") or {}                      # GROW B · the heart beside the role · who set it (story · author)
    hw = (h.get("id", "") + (f" ({h['words']})" if h.get("words") else "")
          + (" · เติมจากเรื่อง" if h.get("by") == "play" else "")) if h else None
    return _sec(sid, th, en, [_row("ป้าย", "Label", view.get("label") or None), _row("หัวใจ", "Heart", hw)] +
                [_row(AXES.get(x["axis"], L(x["axis"], x["axis"]))["th"], AXES.get(x["axis"], L(x["axis"], x["axis"]))["en"],
                      _n(x.get("v")), word=x.get("word") or None, bar=AX_BAR(x.get("v"), x["axis"]))
                 for x in view.get("axes") or []] +
                [_row("รู้จักกันแล้ว", "Met", "ใช่" if view.get("open") else None),
                 _row("เหตุการณ์ล่าสุด", "Last", (f"เทิร์น {last['turn']} · " if last.get("turn") is not None else "")
                      + str(last.get("why") or last.get("ev") or "")[:240] if last else None)], fold=True)


BIG5_EN = {"open": "Openness", "consc": "Conscientiousness", "extra": "Extraversion", "agree": "Agreeableness",
           "neuro": "Neuroticism"}


def persona_section(db, who, card):
    from web.v2 import persona as PS, unlock as UL
    from web.v2.bodies import race_of
    if not PS.has(db, who):
        return None
    p = PS.load(db, who, race_of(card, db))
    t = PS.table()
    lines = (t.get("lines") or {}).get("ids") or {}
    # CARDSTANDARD C3 · K3: the author sees the sides in words — the Big Five numbers are hidden (they come from the words)
    from web.v2 import card as CD
    raw = CD._file(db, who, "persona.json")
    th = {"normal": ("ปกติ", "Everyday"), "close": ("กับคนสนิท", "With someone close"), "lover": ("กับคนรัก", "With a lover"),
          "intimate": ("ตอนใกล้ชิด", "In an intimate moment"), "pressure": ("ตอนถูกกดดัน", "Under pressure")}
    rows = []
    from web.v2 import intim as _IN
    mature = _IN.mature_db(db)
    for f in CD.FACES:
        fw = CD._face_of(raw, f)
        # MARKCARD 12-07 · traits an unlock/mark added or took away show on every face, with where they came from
        _w, _src = UL.list_src(db, who, "persona.traits", (fw or {}).get("traits") or [], face=f)
        if (not fw and not _w) or (f == "intimate" and not mature):   # เจ้านาย 12-03: mature off → no intimate side on the page (the game still knows it)
            continue
        fw = fw or {"traits": [], "text": ""}
        words = " · ".join(((p["_known"].get(x) or {}).get("th") or x) + (f" (จากปลดล็อก {_src[x]})" if x in _src else "") for x in _w)
        rows.append(_row(th[f][0], th[f][1], " — ".join(x for x in (words, fw.get("text") or "") if x)))
    rows.append(_row("เส้นที่ไม่ข้าม", "Lines never crossed", " · ".join(dict.fromkeys(lines.get(x, x) for x in p["lines"]))))
    return _sec("persona", "บุคลิก/นิสัย", "Personality", rows)


GSTATE = {"open": "กำลังทำ", "done": "สำเร็จ", "failed": "ล้มเหลว", "dropped": "เลิกแล้ว", "blocked": "ติดขัด"}


def mind_section(save, who, card, now_min):
    from web.v2 import emo as EMO, brain as BR, goals as GO, routine as R
    db = save.db
    rows = [_row(f"อารมณ์: {EMO.word(k, l)}", f"Feeling: {k}", f"{l}/3") for k, l in EMO.now(db, who, now_min, card)]
    d = BR.state(db, who).get("doing") or {}
    if d:
        act = (BR.actions().get(d.get("act")) or {}).get("th") or d.get("act")
        rows.append(_row("กำลังทำ", "Doing", " · ".join(str(x) for x in (act, save.name(d["target"]) if d.get("target") else "") if x),
                         word=" · ".join(x for x in ((f"ถึง {_clock(d['until'])}" if d.get("until") is not None else ""),
                                                    "เครื่องเลือก" if d.get("by") == "machine" else d.get("by") or "") if x) or None))
    sl = _safe(R.due_of, save, who, now_min)             # STABLE 3 · a slot running long / come late shows as such
    if sl:
        place = _safe(R.place_for, save, who, sl[1])
        du = _safe(R.duty_at, save, who, now_min) if sl[0] == "duty" else None      # UNLK2 · a duty an unlock gave
        rows.append(_row("ตารางตอนนี้", "Schedule now", " @ ".join(x for x in ((du or {}).get("name") or
                                                                         (BR.actions().get(sl[0]) or {}).get("th") or sl[0],
                                                                         save.place_name(place) if place else "") if x),
                         word={"running": "ทำต่อจนครบ (เลื่อนจากนาฬิกา)", "late": "เลื่อนมา — ยังไม่ได้ทำ"}.get(sl[4] if len(sl) > 4 else "")))
    return _sec("mind", "จิตใจ/ตอนนี้", "Mind & now", rows)


def agenda_section(save, who):
    """W19 · v1's วาระ — every goal, its state, weight and step (was the tail of mind)."""
    from web.v2 import goals as GO
    rows = []
    for g in (_j(Path(save.db) / "Actors" / who / "goals.json").get("goals") or []):
        rows.append(_row(f"เป้าหมาย: {_safe(GO.goal_words, save, g) or g.get('kind')}", f"Goal: {g.get('kind')}",
                         f"{GSTATE.get(g.get('state'), g.get('state') or '')} · สำคัญ {_n(g.get('prio') or 0, 2)} · ขั้น "
                         f"{min(int(g.get('step') or 0) + 1, len(g.get('steps') or []) or 1)}/{len(g.get('steps') or []) or 1}",
                         word=str(g.get("why") or "")[:240] or None))
    return _sec("agenda", "วาระ/เป้าหมาย", "Agenda", rows)


def power_section(save, who, card, now_min):
    """PEEK P5 · the powers they hold, each in its types' plain words (powers.card_words) · the ones working on them now
    (unseen · charmed · under someone's control · calmed) and till when. Nothing held and nothing on them = no section."""
    from web.v2 import powers as PW
    rows = []
    for pid in card.get("powers") or []:
        p = PW.get(save.db, pid)
        if p:
            rows.append(_row(p.get("name") or pid, p.get("name") or pid, PW.card_words(save.db, p)))
    on = ((PW.read(PW._fp(save.db, who), {}) or {}).get("on") or {})
    for pid, v in on.items():
        if int(v.get("until") or 0) > int(now_min):
            p = PW.get(save.db, pid) or {}
            by = v.get("by")
            rows.append(_row("กำลังทำงานอยู่", "Working now", f"{p.get('name') or pid}" + (f" ของ{save.name(by)}" if by and by != who else "")
                             + f" · ถึง {_clock(int(v['until']))}"))
    return _sec("powers", "พลังพิเศษ", "Special powers", rows) if rows else None


def special_section(save, who, card, now_min):
    """W19 · v1's สถานะพิเศษ — dead or alive, the flags that are on (asleep · exerting …) and the state words the
    Narrator hears this minute (bodies.words: the same words the prompts get). Read as stored — no clock walked."""
    from web.v2 import bodies, store, lifecycle as LC
    rows = []
    dd = LC.dead(save.db, who) if who != "pc" else None
    rows.append(_row("ชีวิต", "Life", f"เสียชีวิต ({dd.get('cause')})" if dd else "มีชีวิต"))
    st = store.load(save.db, "actor", who)
    if st:
        for lab, w in bodies.words(st, loud_only=False):
            if lab == w:                                  # a flag that is on (state.asleep …)
                rows.append(_row(lab, lab, "ใช่"))
        for lab, w in bodies.words(st):
            rows.append(_row(lab, lab, w))
    return _sec("special", "สถานะพิเศษ", "Special status", rows)


DAYKIND = {"work": "วันทำงาน", "rest": "วันหยุด", "market": "วันตลาด", "holy": "วันศักดิ์สิทธิ์"}


def routine_section(save, who, now_min):
    """W19 · v1's กิจวัตร — today's whole schedule (own file over the job's), the slot now marked, plus the week."""
    from web.v2 import routine as R, brain as BR
    day = int(now_min) // 1440
    r = _safe(R.load, save, who, day)
    if not r:
        return None
    kind = _safe(R.day_kind, save, r, day)
    now_h = (int(now_min) % 1440) / 60
    rows = [_row("วันนี้", "Today", DAYKIND.get(kind, kind))]
    for a, b, act, fn in (r.get("days") or {}).get(kind) or []:
        place = _safe(R.place_for, save, who, fn, r)
        rows.append(_row(f"{int(a):02d}-{int(b):02d}", f"{int(a):02d}-{int(b):02d}",
                         " @ ".join(x for x in ((BR.actions().get(act) or {}).get("th") or act, save.place_name(place) if place else "") if x),
                         word="◀ ตอนนี้" if int(a) <= now_h < int(b) else None))
    if r.get("week"):
        rows.append(_row("สัปดาห์", "Week", " · ".join(DAYKIND.get(str(x), str(x)) for x in r["week"])))
    from web.v2 import effects as E_
    for uid, d_, e_, _rec in r.get("lay") or []:          # UNLK2 · what an unlock that is on changed (the later wins)
        rows.append(_row("🔓 " + str(d_.get("name") or uid), "🔓 " + uid, E_.words(e_, save), word="ปลดล็อก"))
    if r.get("job"):
        rows.append(_row("งาน", "Job", r["job"] if isinstance(r["job"], str) else (r["job"].get("id") if isinstance(r["job"], dict) else str(r["job"]))))
    return _sec("routine", "กิจวัตร", "Routine", rows)


def secrets_section(save, who, card):
    """W19 · v1's ความลับ — the secrets this person holds, and the ones others hold about them (author view)."""
    name = str(card.get("name") or "")
    rows = []
    for s in save.secrets or []:
        kb = s.get("known_by") or []
        about = str(s.get("about") or "")
        if who in kb or (name and name in about) or who in about:
            rows.append(_row(s.get("id") or "-", s.get("id") or "-", about,
                             word="รู้: " + ", ".join(save.name(x) for x in kb) if kb else "ยังไม่มีใครรู้"))
    return _sec("secrets", "ความลับ", "Secrets", rows)


# W19 (10-11 · เจ้านาย: "ตัวละครแต่ละตัวที่โผล่มา ต้องการเห็นสเตตัสทั้งหมดโดยละเอียด แสดงเหมือนของ V1") · v1's sheet order
# (PulsarPrime_v1 npcpanel.js paintSheet): life → special → state → gates/sens/finish → skill → identity → psyche →
# agenda → routine → bond → secrets. Ids not listed keep their place after the last listed one they follow.
V1_ORDER = ("mind", "special", "smarks", "unlocks", "body", "intim", "skills", "base", "gear", "wardrobe", "identity", "looks", "speech", "persona",
            "agenda", "routine", "rel", "knows", "known", "secrets", "file")


def v1_order(secs: list) -> list:
    key = lambda s: next((i for i, p in enumerate(V1_ORDER) if s["id"] == p or s["id"].startswith(p + ":")), len(V1_ORDER))
    return sorted(secs, key=key)                          # stable: two rel:… keep the order build gave them


IM = {"ar": L("อารมณ์ทางเพศ", "Arousal"), "cl": L("ใกล้เสร็จ", "Near finish"), "shame": L("ความอาย", "Shame"), "corrupt": L("ความเสื่อม", "Corruption"),
      "exp": L("ประสบการณ์", "Experience"), "broken": L("แตกสลาย", "Broken"), "contra": L("คุมกำเนิด", "Contraception"),
      "sti": L("โรคติดต่อ", "STI"), "desire": L("ปรารถนา", "Desire"), "stage": L("ขั้นความสัมพันธ์ทางกาย", "Stage"),
      "submit": L("ยอมตาม", "Submission"), "pool": L("สะสม", "Pool"), "lock": L("ล็อก", "Locked"),
      "refractory": L("ช่วงพัก", "Refractory"), "drive": L("นิสัยทางเพศ", "Sexual drive"),
      "form": L("ร่างกายทางเพศ", "Sexual body"), "refractory_min": L("ช่วงพัก (นาที)", "Refractory (min)"), "cum_vol": L("ปริมาณการหลั่ง", "Release amount"),
      "cum_force": L("แรงหลั่ง", "Release force"), "cum_len": L("ความยาวการหลั่ง", "Release length"),
      "pent": L("ความอัดอั้นต่อวัน", "Pent-up per day"), "chain": L("ถึงติดกัน (ชุดล่าสุด)", "Climaxes in a row (last run)"),
      "pace": L("จังหวะ", "Pace"), "triggers": L("ขึ้นเมื่อ / ดับเมื่อ", "Turned on / off by"),
      "size": L("ขนาด", "Size"), "seen": L("เคยเห็นร่างกายอีกฝ่ายแล้ว", "Has seen their body"),
      "shown": L("อีกฝ่ายเคยเห็นร่างกายแล้ว", "Has been seen"),
      "sneak": L("โอกาสลักหลับ (ตั้งไว้)", "Sneak-in chance (set)"), "sneak_pct": L("โอกาสลักหลับ", "Sneak-in chance"),
      "lewd_pct": L("โอกาสทำเรื่องลามก (ต่อชั่วโมง)", "Lewd-act chance (per hour)"), "lewd_seek": L("กำลังหาทางปลดปล่อย", "Seeking a release"),
      "lewd_set": L("ตั้งค่าลามก", "Lewd settings"), "lewd_last": L("ทำเรื่องลามกล่าสุด", "Last lewd acts"),
      "lewd_taken": L("ของที่แอบเก็บไว้", "Things they took"), "lewd_traces": L("ร่องรอยที่ยังไม่ถูกเจอ", "Traces not found yet"),
      "lewd_missing": L("ของที่หายไป (ถูกแอบเอาไป)", "Missing (taken)"),
      "lewd_solo": L("🔥 กำลังช่วยตัวเอง", "🔥 Pleasuring themselves"),
      "pose_now": L("ท่าตอนนี้", "Position now"), "pose_prefs": L("ท่าโปรด / ไม่ยอม", "Favourite / refused positions"),
      "pose_seen": L("ท่าที่เคยทำ (บ่อยสุด)", "Positions done (most often)"), "pose_traits": L("ลักษณะร่าง", "Body traits"),
      "pose_skill": L("ความคล่องเรื่องท่า", "Skill with positions"),
      "restraint": L("ยับยั้งชั่งใจ", "Self-restraint"), "restraint_now": L("ความยับยั้งตอนนี้", "Restraint now"),
      "refusal": L("แนวเมื่อถูกปฏิเสธ", "When refused"), "loyal": L("ซื่อสัตย์ต่อคู่", "Loyal to partner"),
      "attract": L("สนใจเพศ", "Drawn to"), "wants": L("อยากได้ใคร", "Wants")}


def want_rows(save, who, now_min) -> list:
    """WANT W1 · the sexes they are drawn to (set · or the table's guess) · whom they want, best first (the people they can
    get to), each with its score and where it comes from."""
    from web.v2 import want as WT, intim as IN
    rows = []
    w = IN.body(save.db, who).get("attract")
    rows.append(_row(IM["attract"]["th"], IM["attract"]["en"], f"{w} (ตั้งไว้)" if w else "ไม่ได้ตั้ง — เดาจากตาราง (เพศตรงข้าม)"))
    ws = WT.wanted(save, who, WT.reach_pool(save, who, now_min), now_min)[:4]
    if ws:
        m = int(WT.table()["score"]["min_want"])
        rows.append(_row(IM["wants"]["th"], IM["wants"]["en"], " · ".join(
            f"{save.name(x)} {s}" + (f" (ปรารถนา {int(IN.pair(save.db, who, x).get('desire') or 0)})") + ("" if s >= m else " ยังไม่ถึงเกณฑ์")
            for x, s in ws)))
    return rows


def restrain_rows(save, who, now_min) -> list:
    """10-25 RESTRAIN · the author sees it straight: the restraint (word · number · from where) · the state now → whom ·
    the style when refused · loyalty to the partner (worn · the times with others)."""
    from web.v2 import restraint as RS, intim as IN
    if not RS.applies(save, who, now_min):
        return []
    b = IN.body(save.db, who)
    t = RS.table()
    v = RS.base(save, who)
    src = "ตั้งไว้" if b.get("restraint") in t["words"] or b.get("restraint_n") is not None else "คิดจากความรับผิดชอบ"
    rows = [_row(IM["restraint"]["th"], IM["restraint"]["en"], f"{RS.word_of(v)} ({v}) · {src}",
                 bar={"v": float(v), "max": 100.0, "worse": "none"})]
    s = RS.state(save, who, now_min)
    if s:
        sw = t["states"][s["st"]]
        rows.append(_row(IM["restraint_now"]["th"], IM["restraint_now"]["en"],
                         f"{sw['icon']} {sw['th']} → {save.name(s['to'])} (เหลือ {s['margin']} = ยับยั้ง {s['restraint']}"
                         + (f" + ซื่อสัตย์ {s['loyal']}" if s["loyal"] else "") + f" − แรงกด {s['pressure']})",
                         word=" · ".join(s["why"])))
        st = s["style"]
        own = ("ตั้งไว้ " if st["from"] == "author" else "คิดจากตัวละคร ") + st["base"]
        rows.append(_row(IM["refusal"]["th"], IM["refusal"]["en"], st["style"] + (f" ({own.split(' ')[0]})" if st["style"] == st["base"] else " ตอนนี้"),
                         word=(f"{own} — ลดลงเพราะ " + ", ".join(st["soft"])) if st["style"] != st["base"] else None))
    elif b.get("refusal") in t["styles"]:
        rows.append(_row(IM["refusal"]["th"], IM["refusal"]["en"], f"{b['refusal']} (ตั้งไว้)"))
    p = RS.partner_of(save, who, int(now_min) // 1440)
    if p:
        w = b.get("loyal") if b.get("loyal") in t["loyal"]["words"] else t["loyal"]["default"]
        cheat = b.get("cheat") or {}
        rows.append(_row(IM["loyal"]["th"], IM["loyal"]["en"], f"ต่อ{save.name(p)} · {w}"
                         + f" · สึก {RS.worn(save, who, now_min)}"
                         + (" · นอกใจกับ " + ", ".join(f"{save.name(x)} {n} ครั้ง" for x, n in cheat.items()) if cheat else "")))
    return rows


def anatomy_rows(save, who) -> list:
    """ANATOMY 11-08 · the author's read-only numbers: the body's own depths (computed from its height — never set by the
    player) and the throat's capacity. The play screen shows none of this."""
    from web.v2 import depth as DP, intim as IN
    h = IN.height_of(save, who)
    if not h:
        return []
    t = DP.table()
    rows = []
    if (save.actors.get(who) or {}).get("sex") == "female":
        a = DP.anatomy("vagina", h)
        rows.append(_row("กายวิภาค · ช่องคลอด", "Anatomy · vagina",
                         f"ปากช่องคลอด→ปากมดลูก {a['C']:.1f}\" · ปากมดลูกยาว {a['CL']:.1f}\" · โพรงมดลูก {a['UL']:.1f}\" · เพดาน {a['limit']:.1f}\"",
                         word="คำนวณจากส่วนสูง — ผู้เล่นตั้งเองไม่ได้"))
    m, n = DP.anatomy("mouth", h), DP.anatomy("anus", h)
    g = " · ".join(f"{w} {t['girth_in'][w]:.1f}\"" for w in t["girth_in"])
    rows.append(_row("กายวิภาค · คอ/ทวาร", "Anatomy · throat / anus",
                     f"คอถึงทรวงอก {m['limit']:.1f}\" · ทวารถึงลำไส้ใหญ่ {n['limit']:.1f}\"",
                     word=f"ความจุคอ {t['anatomy']['throat']['capacity']:.1f}\" (ลึก {t['anatomy']['throat']['deep_capacity']:.1f}\") · รอบวงตามขนาด: {g}"))
    return rows


_KIND_TH = {"vagina": "ช่องคลอด", "anus": "ทวาร", "mouth": "ปาก/คอ"}
_ZONE_TH = {
    "introitus": "ปากช่องคลอด", "lower": "ครึ่งล่าง", "mid": "กลางลำ", "fornix": "สุดก้นช่องคลอด",
    "cervix": "ปากมดลูก", "cervix_press": "ดันปากมดลูก", "through": "ผ่านปากมดลูก", "uterus": "โพรงมดลูก",
    "anus_out": "ปากทวาร", "sphincter": "หูรูด", "rectum": "ไส้ตรง", "rectum_deep": "สุดไส้ตรง",
    "bend": "โค้งลำไส้", "colon": "ลำไส้ใหญ่", "lips": "ริมฝีปาก", "palate": "เพดานปาก",
    "oropharynx": "คอหอย", "larynx": "กล่องเสียง", "esophagus": "หลอดอาหาร", "esophagus_deep": "คอส่วนลึก",
}
_GATE_TH = {
    "cervix_press": "ปากมดลูก", "through": "ปากมดลูก", "bend": "โค้งลำไส้", "colon": "ลำไส้ใหญ่",
    "larynx": "กล่องเสียง", "esophagus": "หลอดอาหาร", "esophagus_deep": "คอส่วนลึก",
}


def _depth_rows(save, x, y) -> list:
    """DEPTHFIX · what each body in this pair has ever taken (its own `depth_life`) and which gates the story has opened —
    words, no inches. Read off the body files; nothing written."""
    from web.v2 import intim as IN
    out = []
    for who in (x, y):
        life = IN.body(save.db, who).get("depth_life") or {}
        if not isinstance(life, dict):
            continue
        for kind, d in life.items():
            if not isinstance(d, dict) or not (d.get("max_in") or d.get("gates")):
                continue
            zone = _ZONE_TH.get(str(d.get("hw_zone") or ""), "")
            gates = [v for k, v in _GATE_TH.items() if (d.get("gates") or {}).get(k)]
            txt = f"{_KIND_TH.get(kind, kind)}" + (f" · ลึกสุดถึง{zone}" if zone else "")
            if gates:
                txt += " · ผ่านได้แล้ว: " + ", ".join(dict.fromkeys(gates))
            out.append(_row("ความลึกสูงสุด · " + save.name(who), "Deepest · " + save.name(who), txt))
    return out


def _im_rows(d: dict):
    out = []
    from web.v2 import intim as IN                   # PACE (10-12) · the tables as the words the card uses
    pw, tw = IN.pace_words(d), IN.trigger_words(d)
    if pw:
        out.append(_row(IM["pace"]["th"], IM["pace"]["en"], pw))
    if tw:
        out.append(_row(IM["triggers"]["th"], IM["triggers"]["en"], tw))
    aff = d.get("aff") or {}                             # BADGEFX · ความชอบรายท่า (ให้/รับ) — คำล้วน
    if isinstance(aff, dict):
        bits = []
        for side, sw in (("give", "ให้"), ("get", "รับ")):
            for act, v in sorted((aff.get(side) or {}).items()):
                if int(v or 0) > 0:
                    bits.append(f"{sw} {IN.act_th(act) or act} — {IN.aff_word(v)} ({int(v)})")
        if bits:
            out.append(_row("ความชอบ", "Likes", " · ".join(bits)))
    ks = d.get("known_size")                              # DEPTH2 12-07 · the size this body is used to, as a word
    if isinstance(ks, dict):
        rw = {int(r): w for w, r in IN.table()["size"]["rank"].items()}
        ws = " · ".join(f"{ {'vagina': 'ช่องคลอด', 'anus': 'ก้น', 'mouth': 'ปาก'}.get(q, q)} {rw[int(r)]}" for q, r in ks.items() if isinstance(r, int) and int(r) in rw)
        if ws:
            out.append(_row("เคยชินขนาด", "Used to size", ws))
    for k, v in d.items():
        if k in ("schema", "t_min", "peak_at", "safe_since", "pent_from", "stim_at", "act_turn", "exp_carry", "cl_at", "cl_base",
                 "hold_left", "hold_turn", "warn_band", "cl_st", "cl_act",   # PCPEAK2 · PEAKINFER · the clock is internal, the cl row is the news
                 "restraint", "restraint_n", "restraint_adj", "refusal", "loyal", "worn", "worn_at", "cheat_turn", "rs_off", "attract",
                 "pain", "depth_life", "depth_exp_t") \
                or isinstance(v, (dict, list)):                                   # RESTRAIN · its own rows (restrain_rows)
            continue
        if k == "cl" and not v:
            continue                                      # CLIMAX · the near-finish shows only while it is up
        lab = IM.get(k, L(k, k))
        if k == "cl":                                     # FB9 F1 (Q3) · the near-finish is a STAGE word, never a number
            sw = IN.ctable()["stages"]["th"][IN.stage_of(v)]
            out.append(_row(lab["th"], lab["en"], sw, word=sw))
            continue
        if isinstance(v, bool):
            out.append(_row(lab["th"], lab["en"], "ใช่" if v else "ไม่"))
        elif isinstance(v, str):                          # W19b · words (form · drive) — _n() read them as 0
            if v.strip():
                out.append(_row(lab["th"], lab["en"], v.strip()))
        elif v is not None:
            out.append(_row(lab["th"], lab["en"], _n(v), bar={"v": float(_n(v)), "max": 100.0, "worse": "none"}
                            if k in ("ar", "cl", "shame", "corrupt", "desire", "submit") else None))
    return out


def lewd_rows(save, who, now_min) -> list:
    """10-19 LEWD · what the machine rolls each hour and why · seeking · the settings · the last acts · what they hold ·
    their traces not found (the author sees what the player has not met yet) · for the PC: what was taken from them."""
    from web.v2 import lewd as LW
    rows = []
    if who == "pc":
        mis = LW.missing(save, "pc")
        if mis:
            rows.append(_row(IM["lewd_missing"]["th"], IM["lewd_missing"]["en"], " · ".join(
                f"{m['piece']} — {save.name(m['by'])} ซ่อนไว้ที่ {save.place_name(m['at'])}" for m in mis[:5])))
        return rows
    from web.v2 import intim as IN
    sv = IN.solo_view(save.db, who, now_min)          # PEEK P1e · the hand going on now, where, how near, how long left
    if sv:
        rows.append(_row(IM["lewd_solo"]["th"], IM["lewd_solo"]["en"],
                         f"ที่{save.place_name(save.where(who))} · " + ("เพิ่งไปถึง — เริ่มนับเทิร์นหน้า" if sv["armed"] else
                                                                       f"ใกล้เสร็จ {IN.ctable()['stages']['th'][IN.stage_of(sv['cl'])]} · อีกราว {sv['left']} นาที")))
    c = LW.chance(save, who, now_min)
    rows.append(_row(IM["lewd_pct"]["th"], IM["lewd_pct"]["en"], f"{c['pct']}% · " + " · ".join(c["why"]),
                     bar={"v": float(c["pct"]), "max": 100.0, "worse": "none"}))
    st, cf = LW.state(save.db, who), LW.cfg(save.db, who)
    sk = st.get("seeking")
    if sk:
        rows.append(_row(IM["lewd_seek"]["th"], IM["lewd_seek"]["en"],
                         f"ใช่ · ตั้งแต่ {int(sk['since']) % 1440 // 60:02d}:{int(sk['since']) % 60:02d} วันที่ {int(sk['since']) // 1440 + 1}"
                         + (" · อารมณ์ถึงเกณฑ์" if sk.get("why") == "urge" else " · ทอยติด")))
    bits = [f"โอกาส {cf['word']}"] if cf.get("word") else []
    bits += ["ทำต่อหน้าคนได้"] if cf.get("bold") else []
    th = lambda k: LW.render(save, (LW.acts(save.db).get(k) or {}).get("th") or k, who, None)
    bits += [f"ชอบ «{th(k)}» ×{v}" for k, v in (cf.get("fav") or {}).items()]
    bits += [f"ไม่ทำ «{th(k)}»" for k in (cf.get("never") or {})]
    bits += [f"เป้า {save.name(k)} ×{v}" for k, v in (cf.get("to") or {}).items()]
    if bits:
        rows.append(_row(IM["lewd_set"]["th"], IM["lewd_set"]["en"], " · ".join(bits)))
    log = (st.get("log") or [])[-3:]
    if log:
        rows.append(_row(IM["lewd_last"]["th"], IM["lewd_last"]["en"], " · ".join(
            f"{int(e['at']) % 1440 // 60:02d}:{int(e['at']) % 60:02d} {LW.act_text(save, who, e['act'], e.get('to'))} @ {save.place_name(e['place'])}"
            + (" (ถูกจับได้)" if e.get("caught") is not None else "") for e in reversed(log))))
    held = st.get("taken") or []
    if held:
        rows.append(_row(IM["lewd_taken"]["th"], IM["lewd_taken"]["en"], " · ".join(
            f"{x['piece']}ของ{save.name(x['owner'])} @ {save.place_name(x['at'])}" + (" (มีคราบ)" if x.get("stained") else "") for x in held[:5])))
    tr = [y for y in st.get("traces") or [] if not y.get("found") and int(y.get("until") or 0) > int(now_min)]
    if tr:
        rows.append(_row(IM["lewd_traces"]["th"], IM["lewd_traces"]["en"], " · ".join(
            f"{LW.render(save, y['text'], who, y.get('to'), piece=y.get('piece'))} @ {save.place_name(y['place'])}" for y in tr[-4:])))
    return rows


def pose_rows(save, who, now_min) -> list:
    """10-19 POSES · the position held now (and with whom, since when) · favourites / refusals · body traits · the most done
    and the first ones · the skill words the Narrator gets."""
    from web.v2 import poses as PO
    rows = []
    st, pf = PO.state(save.db, who), PO.prefs(save.db, who)
    nm = lambda k: f"{PO.spec(k, save.db).get('en', k)} ({PO.spec(k, save.db).get('th', '')})"
    now = st.get("now") or {}
    if now.get("pose"):
        rows.append(_row(IM["pose_now"]["th"], IM["pose_now"]["en"], f"{nm(now['pose'])} กับ{save.name(now.get('with'))}"
                         + (f" · ตั้งแต่ T{now.get('since_turn')}" if now.get("since_turn") is not None else "")
                         + (" · " + ", ".join(now["mods"]) if now.get("mods") else "") + (f" · บน {now['on']}" if now.get("on") else "")))
    bits = [f"โปรด {nm(k)}" for k in (pf.get("fav") or {})] + [f"ไม่ยอม {nm(k)}" for k in (pf.get("never") or {})]
    if bits:
        rows.append(_row(IM["pose_prefs"]["th"], IM["pose_prefs"]["en"], " · ".join(bits)))
    tr = PO.bodytraits(save, who)
    if tr:
        rows.append(_row(IM["pose_traits"]["th"], IM["pose_traits"]["en"], " · ".join(PO.table()["bodytraits"][t]["th"] for t in sorted(tr))))
    seen = sorted((st.get("seen") or {}).items(), key=lambda kv: -int(kv[1].get("n") or 0))
    if seen:
        rows.append(_row(IM["pose_seen"]["th"], IM["pose_seen"]["en"], " · ".join(
            f"{nm(k)} ×{int(v.get('n') or 0)}" + (f" (ครั้งแรก T{v['first_turn']} กับ{save.name(v.get('first_with'))})" if v.get("first_turn") is not None else "")
            for k, v in seen[:6])))
    rows.append(_row(IM["pose_skill"]["th"], IM["pose_skill"]["en"], f"ขั้น {PO.exp_tier(save, who)} · " + PO.skill_word(save, who).split(" — ")[0]))
    return rows


def subs_rows(save, who, now_min) -> list:
    """SUBSTANCE B6 · ฤทธิ์ที่กำลังทำงาน + อาการขาดยา — read-only, from the body's own file."""
    try:
        from web.v2 import subs as SB
        rows = []
        for v in SB.view(save.db, who, now_min):
            if v.get("withdraw"):
                rows.append(_row("ขาดยา", "Withdrawal", f"{v.get('name')} · {v.get('sign') or ''}".strip(" ·")))
                continue
            txt = f"{v.get('name')} · เหลือ {v.get('left')} นาที" + (" (เกินขนาด)" if v.get("overdose") else "")
            rows.append(_row("ฤทธิ์", "Substance", txt))
        return rows
    except Exception:
        return []


def adult_sections(save, who, now_min):
    """Mature mode on AND an adult (intim.adult — the one age wall) — else nothing at all. Pairs only between adults."""
    from web.v2 import intim as IN
    if not (IN.mature(save) and IN.adult(save, who, now_min)):
        return []
    a = Path(save.db) / "Actors"
    # W19b (10-11 · เจ้านาย: "ไหน สเตตัสผู้ใหญ่") · the body through IN.body + tick (defaults + the meter at this minute —
    # the raw file has no `ar` until the first scene), its band word on the meter
    b = IN.tick(IN.body(save.db, who), now_min)
    rows = _im_rows(b)
    # PCPEAK2 11-14 · the PC's near-finish is a status value again — the bar and its band word return to the card
    band = IN.band(int(b.get("ar") or 0))
    rows = [dict(r, word=band or "สงบ") if r and r["k"]["en"] == "Arousal" else
            r for r in rows]
    if IN.hab_level(b):                               # FACEHAB H1 12-11 · the ahegao habit as one word (PC too) — never a number
        rows.append(_row("ติดหน้าหลุด", "Ahegao habit", IN.habit_word(IN.hab_level(b))))
    if who != "pc" and IN.face_style_of(save, who) != IN.face_lib().get("default", "full"):    # FACEHAB H3 12-12 · the face style, only when set
        rows.append(_row("สไตล์หน้า", "Face style", IN.face_lib()["styles"][IN.face_style_of(save, who)]["th"]))
    if who != "pc":                                   # 10-18 SNEAK · what the machine rolls when the PC sleeps, and why
        from web.v2 import sneak as SN
        c = SN.chance(save, who, now_min)
        rows.append(_row(IM["sneak_pct"]["th"], IM["sneak_pct"]["en"], f"{c['pct']}% · " + " · ".join(c["why"]),
                         bar={"v": float(c["pct"]), "max": 100.0, "worse": "none"}))
        rows += want_rows(save, who, now_min)          # 10-25 WANT
        rows += restrain_rows(save, who, now_min)      # 10-25 RESTRAIN
    rows += lewd_rows(save, who, now_min)
    rows += pose_rows(save, who, now_min)             # 10-19 POSES
    rows += subs_rows(save, who, now_min)             # SUBSTANCE B6 · what is acting on the body now
    rows += anatomy_rows(save, who)                   # 11-08 ANATOMY · read-only, computed
    out = [_sec("intim", "ชั้นผู้ใหญ่", "Adult layer", rows, fold=True)]
    pairs = [(who, fp.stem) for fp in sorted((a / who / "intim").glob("*.json"))] if (a / who / "intim").is_dir() else []
    if who == "pc":                                   # the pair files live on the NPC's side (Actors/<npc>/intim/pc.json)
        pairs += [(n, "pc") for n in save.npcs() if (a / n / "intim" / "pc.json").is_file() or (a / n / "rel" / "pc.json").is_file()]
    elif (a / who / "rel" / "pc.json").is_file() and (who, "pc") not in pairs:
        pairs.append((who, "pc"))                     # W19b · toward the PC from the first meeting, file or not (defaults)
    st = IN.table()["stages"]["th"]
    day = int(now_min) // 1440
    for x, y in dict.fromkeys(pairs):
        other = y if x == who else x
        if not IN.adult(save, other, now_min):
            continue
        p = IN.pair(save.db, x, y)
        prow = [_row("ขั้น", "Stage", st[int(p.get("stage") or 0)] if 0 <= int(p.get("stage") or 0) < len(st) else p.get("stage"))]
        prow += _depth_rows(save, x, y)               # DEPTHFIX · the deepest each body has ever taken + the opened gates
        if y == "pc":
            prow.append(_row("ยินยอม", "Consent", _safe(IN.compliance, save.db, x, "pc", day)))
            ax = _safe(IN.axes_words, save.db, x, "pc")
            if ax:
                prow.append(_row("แกนใจ", "Axes", ax))
        out.append(_sec(f"intim:{x}:{y}", f"ชั้นผู้ใหญ่ · {save.name(x)} → {save.name(y)}",
                        f"Adult · {save.name(x)} → {save.name(y)}", prow + _im_rows({k: v for k, v in p.items() if k != "stage"}), fold=True))
    return out


def _sim_words(save, who, mid, d, defs, now_min) -> str:
    """LOOPWING LW2 · when it REALLY comes on (condsim — every act × giving/receiving × each climax, or the counts from
    zero) and what it repeats — on the sheet for the author, and in the Wingman's [LIVE] (it reads this sheet)."""
    if not isinstance(d, dict) or not isinstance(d.get("when"), dict):
        return ""
    try:
        from web.v2 import condsim as CS
        sm = CS.summary(save, who, d["when"], d.get("toward"), now_min)
        if sm.get("kind") not in ("now", "count"):
            return ""
        out = f" · 🧪 {sm['text'][:400]}"
        if defs is not None:
            out += "".join(f" · ⚠️ {w}" for w in CS.overlaps(save, who, mid, d, defs, now_min))
        return out
    except Exception:
        return ""


def mark_section(save, who, now_min):
    """MARK M3 · every special mark of this person: on now or not, when it comes on, what the prose shows — read-only."""
    from web.v2 import marks as MK
    rows = []
    defs = MK.defs(save.db, who)
    for p in MK.progress(save, who, now_min):
        state = ("ติดอยู่" if p["on"] else "ยังไม่ติด") + (f" · ติดมาแล้ว {p['n']} ครั้ง (ล่าสุดเทิร์น {p['turn']})" if p["n"] else "")
        if p.get("sw_th"):                               # MARKSW 1.11 · switched by an unlock / off until one switches it on
            state = p["sw_th"] + " · " + state
        w0 = json.dumps((defs.get(p["id"]) or {}).get("when"), ensure_ascii=False)
        if p["id"] == "ahegao" and "now.rung" not in w0 and any(k in w0 for k in ("intim.shame", "intim.broken", "pair.submit")):
            state += " · แบบเก่า — ติดตามนิสัย แนะนำเปลี่ยน/ลบ"         # AHEGAO2 12-07 · the rung now comes from overwhelm
        rows.append(_row(("🚫 " if p.get("off") else "🏷 " if p["on"] else "▫️ ") + p["name"] + (" 🔞" if p["adult"] else ""), p["id"], state,
                         word=(f"เมื่อ {p['when_th']} · อยู่ {p['last_th']} → {p['text']}")[:400]
                         + _sim_words(save, who, p["id"], defs.get(p["id"]), defs, now_min)))
    return _sec("smarks", "ป้ายพิเศษ", "Special marks", rows) if rows else None


def wardrobe_section(save, who, now_min):
    """10-18 WARDROBE · what is on now and why · every look with when the machine puts it on · what of it is off.
    DRESS2 12-14 · also the live dress state (worn/open/off per slot) even for a person with no wardrobe — the player
    must be able to see "กางเกงเปิด/ถอดอยู่" (วัฒน์: the system forgets and there was no way to check)."""
    from web.v2 import wardrobe as WD, dress as DR, cond as C
    looks = WD.defs(save.db, who)
    d = DR.load(save.db, who)
    changed = any(v in ("open", "off") for v in d.get("slots", {}).values())
    if not looks and not d.get("wear") and not changed:
        return None
    c = WD.current(save, who, now_min)
    rows = [_row("เสื้อผ้าตอนนี้", "Dress now", DR.words(d),
                 word=" · ".join(DR.SLOT_TH[s] + " " + DR.STATE_TH[v]
                                 for s, v in d.get("slots", {}).items() if v in ("open", "off")) or None)]
    rows.append(_row("ใส่อยู่ตอนนี้" if c["set"] else "จะใส่ตอนเริ่ม", "Wearing now" if c["set"] else "Will wear first",
                     c["name"] or ("นอกตู้" if c["wear"] else "-"),
                     word=" · ".join(x for x in (c["text"][:300], c["why"], DR.words(d)) if x) or None))
    for k in WD.order(looks):
        x = looks[k]
        w = x.get("when") or {}
        rows.append(_row(("👕 " if k == c["look"] else "▫️ ") + (x.get("name") or k) + (" 📌" if x.get("start") else ""), k,
                         f"เมื่อ {C.words(w, save)}" if w else "ชุดประจำ",
                         word=str(x.get("text") or "")[:400]))
    return _sec("wardrobe", "ตู้เสื้อผ้า", "Wardrobe", rows)


def unlock_section(save, who, now_min):
    """UNLK L7 · every unlock of this person: fired or not, each part now (✅/⬜/🟡), what it changes — read-only."""
    from web.v2 import unlock as UL
    rows = []
    defs = UL.defs(save.db, who)
    from web.v2 import vars as V_                       # UNLK3 · what the unlocks that are on hold right now, value by value
    seen = {}
    for _u, d_, e in UL.active(save.db, who):
        if e.get("kind") in ("speed", "floor", "cap") and (e.get("who") or who) == who:
            to = (e.get("to") or d_.get("toward")) if V_.needs_to(str(e.get("v"))) else None
            seen.setdefault((str(e["v"]), to), []).append(d_.get("name") or _u)
    for (path, to), names in seen.items():
        m = UL.mods(save.db, who, to, path)
        bits = ([f"×{float(m['up']):g}↑"] if m["up"] != 1 else []) + ([f"×{float(m['down']):g}↓"] if m["down"] != 1 else []) \
            + ([f"≥{V_.dumpv(m['floor'])}"] if m["floor"] is not None else []) + ([f"≤{V_.dumpv(m['cap'])}"] if m["cap"] is not None else [])
        rows.append(_row("🎚 " + V_.label(path) + (f" → {save.name(to)}" if to else ""), path + (f"→{to}" if to else ""),
                         " ".join(bits) or "—", word="คุมโดย " + " · ".join(dict.fromkeys(names))))
    for p in UL.progress(save, who, now_min):
        state = "ติดแล้ว" + (f" (เทิร์น {p['turn']})" if p.get("turn") is not None else "") if p["on"] else \
            "ย้อนแล้ว" if p["done"] else "ติดทันทีเทิร์นหน้า" if p["now"] else "ยังไม่ติด"
        parts = " · ".join(x for x in (UL.leaf_words(t, save) for t in p["leaves"]) if x)
        rows.append(_row(("🔓 " if p["on"] else "🔒 ") + p["name"], p["id"], state,
                         word=((parts + (" → " if parts and p["then_th"] else "") + " · ".join(p["then_th"]))[:400]
                               + _sim_words(save, who, p["id"], defs.get(p["id"]), None, now_min)) or None))
    return _sec("unlocks", "ปลดล็อก", "Unlocks", rows)


def people_list(db) -> list:
    """The sheet tab's picker: the PC first, then the cast in the NPC room's order."""
    from . import npcs as NP
    pc = _j(Path(db) / "Actors" / "pc" / "identity.json")
    out = [{"id": "pc", "name": pc.get("name") or "PC", "kind": "pc", "dead": False}] if pc else []
    return out + [{"id": r["id"], "name": r["name"], "kind": "npc", "tier": r.get("tier"), "dead": r.get("dead")}
                  for r in NP.roster(db)]


DEAD_HIDES = ("body", "mind", "agenda", "routine", "intim", "unlocks", "smarks", "grow")


def build(db, who: str, now_min: int, raw: bool = False, layout: str = "") -> dict:
    from web.v2 import screen, people, rel as REL, skills as SKL
    from web.v2.bodies import race_of
    from web.v2.lifecycle import age_of
    from web.v2.scene import Save
    db = Path(db)
    who = (who or "pc").strip()
    a = db / "Actors" / who
    if not (a / "identity.json").is_file():
        return {"ok": False, "error": f"no character {who!r}"}
    save = Save(db)
    card = save.actors.get(who) or _j(a / "identity.json")
    is_pc = who == "pc"
    body = screen.pc_body(db, now_min, "author", aid=who)
    person = None if is_pc else _safe(people.person, db, now_min, who, "author")
    gear = (body.get("gear") if is_pc else (person or {}).get("holding")) or body.get("gear") or {}
    secs = []

    # identity
    age = age_of(card, now_min)
    secs.append(_sec("identity", "ตัวตน", "Identity", [
        _row("ชื่อ", "Name", card.get("name"), keep=True), _row("ชื่อเรียก", "Alias", card.get("alias"), keep=True),
        _row("เพศกาย", "Body sex", card.get("sex"), keep=True),
        _row("อายุ", "Age", age if age is not None else L("ไม่ระบุ", "unspecified"), keep=True),
        _row("เผ่า", "Race", body.get("race_name") or card.get("race"), keep=True), _row("บทบาท", "Role", card.get("role"), keep=True),
        _row("อาชีพ", "Job", card.get("job"), keep=True), _row("สังกัด", "Faction", card.get("faction")),
        _row("ตำแหน่ง", "Rank", card.get("rank")), _row("บ้าน", "Home", card.get("home"), keep=True),
        _row("ระดับตัวละคร", "Tier", card.get("tier")) if not is_pc else None,
        _row("อยู่ที่", "Now at", save.place_name((person or {}).get("where") or save.where(who) or "") or None),
        _row("ประวัติ", "Background", card.get("about"), keep=True)], fold=True))   # long text folded — the numbers come first
    # body (the numbers first — what the author asked to see)
    bars = [_row(b.get("label"), b.get("label"), _n(b.get("value")), word=b.get("word") or None,
                 bar={"v": float(_n(b.get("value"))), "max": float(_n(b.get("max") or 100)), "worse": b.get("worse")})
            for b in (body.get("bars") or []) + (body.get("needs") or [])]
    pain = body.get("pain") or {}
    secs.append(_sec("body", "ร่างกาย", "Body", bars + [
        _row("เจ็บปวด", "Pain", _n(pain.get("value")), word=pain.get("word") or None) if pain.get("value") else None,
        _row("เสียเลือด/ชม.", "Bleeding /h", (body.get("bleed") or {}).get("per_h")) if (body.get("bleed") or {}).get("per_h") else None,
        _row("ทำไม่ได้", "Cannot", " · ".join(c.get("th", str(c)) + (f" {c['value']}%" if c.get("value") is not None else "")
                                         if isinstance(c, dict) else str(c) for c in body.get("caps") or [])),
        _row("อวัยวะที่ขาด", "Lost parts", " · ".join(x.get("part_th") or x.get("th") or str(x) if isinstance(x, dict) else str(x)
                                                    for x in body.get("lost") or [])),
        _row("แผลเป็น/รอย", "Scars/marks", " · ".join((m.get("kind_th") or m.get("kind") or "") + " " + (m.get("part_th") or m.get("part") or "")
                                                   if isinstance(m, dict) else str(m) for m in body.get("marks") or []))]
        + [_row(f"แผล: {w.get('type_th', '')}", f"Wound: {w.get('type', '')}",
                f"{w.get('part_th', '')} · {w.get('sev_th', '')}" + (f" · {w['stage_th']}" if w.get("stage_th") else ""),
                word=" · ".join(x for x in (w.get("infect_th"), "เลือดออก" if w.get("bleeding") else "",
                                            f"หายใน ~{w['heal_left']} วัน" if w.get("heal_left") else "") if x) or None)
           for w in body.get("wounds") or []]))
    # personality + mind (NPCs; a PC's personality and feelings are the player's — 10.3 — so only if a file exists)
    secs.append(_safe(persona_section, db, who, card))
    if not is_pc:
        secs.append(_safe(mind_section, save, who, card, now_min))
        secs.append(_safe(agenda_section, save, who))
        secs.append(_safe(routine_section, save, who, now_min))
    secs.append(_safe(special_section, save, who, card, now_min))
    secs.append(_safe(power_section, save, who, card, now_min))   # PEEK P5 · their powers' types in plain words · what is on them
    secs.append(_safe(mark_section, save, who, now_min))      # MARK · NPC and PC
    secs.append(_safe(wardrobe_section, save, who, now_min))  # 10-18 WARDROBE · NPC and PC
    if not is_pc:
        secs.append(_safe(unlock_section, save, who, now_min))
        secs.append(_safe(grow_section, db, who))                 # GROW A · what the story wrote on this person
    # relationships — an NPC: how they feel about each person · the PC: how each person feels about the PC
    day = int(now_min) // 1440

    def _rel(sid, th, en, src, other):
        """PCARD + SIZEFRAME · the relationship, with the bodies' scale comparison when the two have one."""
        sec = _safe(rel_section, sid, th, en, REL.author_view(db, src, other, day))
        if sec:
            try:
                from web.v2 import bodyscale as BSC
                bl = BSC.card_line(save, src, other)
            except Exception:
                bl = None
            if bl:
                sec["rows"].append(_row("ขนาดตัวเทียบกัน", "Body scale", bl.get("v"), word=bl.get("word")))
        return sec

    if is_pc:
        for n in save.npcs():
            if REL.load(db, n, "pc"):
                secs.append(_rel(f"rel:{n}:pc", f"{save.name(n)} → {card.get('name') or 'PC'}",
                                 f"{save.name(n)} → {card.get('name') or 'PC'}", n, "pc"))
    else:
        for b in ["pc"] + [o for o in REL.others(db, who) if o != "pc"]:
            if REL.load(db, who, b):
                secs.append(_rel(f"rel:{b}", f"ความสัมพันธ์ → {save.name(b)}", f"Relation → {save.name(b)}", who, b))
    # base values + skills
    try:
        bs = SKL.base_stats(db, who, race_of(card, db))
    except Exception:
        bs = {}
    secs.append(_sec("base", "ค่าพื้นฐาน", "Base values",
                     [_row(BASE.get(k, L(k, k))["th"], BASE.get(k, L(k, k))["en"], _n(v)) for k, v in bs.items()]))
    lv = {}
    for k, v in ((_j(a / "skills.json").get("skills") or {}).items()):
        if isinstance(v, dict):
            lv[k] = lv[v.get("name") or k] = v
    secs.append(_sec("skills", "ทักษะ", "Skills",
                     [_row(s.get("name") or s.get("id"), s.get("name") or s.get("id"),
                           (s.get("word") or "-") + (lambda r: f" · lvl {_n(r.get('lvl'))}" + (f" (สูงสุด {_n(r['peak'])})" if r.get("peak") not in (None, r.get("lvl")) else "")
                                                     if r.get("lvl") is not None else "")(lv.get(s.get("id")) or lv.get(s.get("name")) or {}),
                           word=" · ".join(x for x in (s.get("cat_th"), f"ถัดไป: {s['next']} {s.get('pct', 0)}%" if s.get("next") else "",
                                                       "เริ่มขึ้นสนิม" if s.get("rusty") else "") if x),
                           bar={"v": float(s.get("pct") or 0), "max": 100.0, "worse": "none"} if s.get("next") else None)   # PCARD · the way to the next word
                      for s in gear.get("skills") or []]))
    # gear
    secs.append(_sec("gear", "ของติดตัว", "Gear", [
        _row("เงิน", "Money", gear.get("money_th") or gear.get("money")), _row("สวมใส่", "Worn", _items(gear.get("worn"))),
        _row("ในมือ", "In hand", _items(gear.get("hands"))), _row("ในกระเป๋า", "In the bag", _items(gear.get("bag"))),
        _row("น้ำหนักที่แบก", "Load", _load_words(gear.get("load")),
             bar=_load_bar(gear.get("load")))]))
    # looks
    lk = {k: v for k, v in _j(a / "looks.json").items() if k != "schema"}
    hair = lk.get("hair") or {}
    eyes = lk.get("eyes") or {}
    eye = lambda e: (e.get("color") if isinstance(e, dict) else e) if e else ""
    secs.append(_sec("looks", "รูปพรรณ", "Looks", [
        _row("ส่วนสูง (ซม.)", "Height (cm)", lk.get("height_cm"), keep=True),
        _row("รูปร่าง", "Build", " · ".join(x for x in (lk.get("build"), lk.get("muscle")) if x), keep=True),     # 10-13 HEFT
        _row("ผิว", "Skin", lk.get("skin"), keep=True),
        _row("ผม", "Hair", " · ".join(str(x) for x in (hair.get("color"), f"{hair['cm']} ซม." if hair.get("cm") else "",
                                                       hair.get("texture"), hair.get("style")) if x) if isinstance(hair, dict) else hair, keep=True),
        _row("ตา", "Eyes", " / ".join(x for x in (eye(eyes.get("l")), eye(eyes.get("r"))) if x) if isinstance(eyes, dict) else eyes, keep=True),
        _row("หน้า", "Face", lk.get("face"), keep=True), _row("หนวดเครา", "Beard", lk.get("beard")),
        _row("จุดเด่น", "Signature", " · ".join(lk.get("signature") or [])),
        _row("ที่คนอื่นเห็น", "As others see", " · ".join((person or {}).get("looks") or []))], fold=True))
    # speech
    sp = {k: v for k, v in _j(a / "speech.json").items() if k != "schema"}
    base = sp.get("base") or {}
    secs.append(_sec("speech", "น้ำเสียง/การพูด", "Speech", [
        _row("แทนตัว", "Self-word", base.get("self") if isinstance(base, dict) else None),
        _row("ลงท้าย", "Ending", base.get("end") if isinstance(base, dict) else None),
        _row("ระดับภาษา", "Register", sp.get("register")), _row("สรรพนามในบทบรรยาย", "Narration pronoun", sp.get("narr")),
        _row("เรียกคนอื่น", "Calls others", " · ".join(f"{k}: {v}" for k, v in (sp.get("call") or {}).items())
             if isinstance(sp.get("call"), dict) else None),
        _row("เสียงประจำตัว", "Voice", sp.get("timbre"))], fold=True))
    if person:
        life = person.get("life") or {}
        secs.append(_sec("knows", "สิ่งที่รู้", "Knows",
                         [_row(("⭐ " if x.get("big") else "") + str(x.get("what") or "")[:120], str(x.get("what") or "")[:120],
                               f"มั่นใจ {x.get('conf', 0)}", word=x.get("src") or None)
                          for x in {str(k.get("what")): k for k in life.get("knows") or [] if isinstance(k, dict)}.values()], fold=True))
        from web.v2 import reveal as RV                # W10 · the one judge (a relation label = the name is known)
        rv = person.get("reveal") or {}
        secs.append(_sec("known", "สิ่งที่ PC รู้เกี่ยวกับคนนี้", "What the PC knows of them", [
            _row(FIELDS.get(f, L(f, f))["th"], FIELDS.get(f, L(f, f))["en"],
                 "รู้แล้ว" if _safe(RV.pc_knows, save, who, f) else "ยังไม่รู้", word=REVEAL.get(st, L(st, st))["th"])
            for f, st in rv.items()], fold=True))
    secs += _safe(adult_sections, save, who, now_min) or []
    if is_pc:
        secs.append(_safe(badges_section, save, who, now_min))  # PCARD · the player's own badges that are ON ("ถ้าติด")
    secs.append(_safe(secrets_section, save, who, card))
    if raw:
        secs += files(a)
    secs = [s for s in secs if s]
    if not is_pc and (a / "dead.json").is_file():       # SAVEFIX 12-23 · the dead have no needs, mood, plans or day — who they were stays
        secs = [s for s in secs if s.get("id") not in DEAD_HIDES]
        for s in secs:
            if s.get("id") == "special":
                s["rows"] = s["rows"][:1]               # "เสียชีวิต (…)" only
    if layout == "v1":
        secs = v1_order(secs)
    # PCARD (10-23) · the card's head and its X-ray (the play window and the 📖 book draw the same card from this)
    from web.v2 import reveal as RVH
    nm = None if is_pc else _safe(RVH.pc_name, save, who)
    head = {"alias": card.get("alias") or "", "home_name": save.place_name(card.get("home")) if card.get("home") else "",
            "stranger": (not is_pc) and nm is None,
            "pc_believes": nm if nm and nm != (card.get("name") or who) else "",
            "portrait": _safe(_portrait_v, db, who) or 0,
            "src": str(card.get("src") or "")}          # NPCGEN N4 · "gen" = the card maker drew this person (the card shows a small badge)
    return {"ok": True, "who": who, "name": card.get("name") or who, "kind": "pc" if is_pc else "npc",
            "head": head, "body": body, "sections": secs}


def _load_words(load):
    if not isinstance(load, dict):
        return load
    if load.get("th"):
        return load["th"]
    kg = load.get("kg")
    return f"{_n(kg)}/{load['cap']} กก." if load.get("cap") and kg is not None else kg


def _load_bar(load):
    """the bag's weight as a bar (PCARD Q8) — heavier is worse"""
    if not isinstance(load, dict) or not load.get("cap"):
        return None
    try:
        return {"v": float(load.get("kg") or 0), "max": float(load["cap"]), "worse": "high"}
    except (TypeError, ValueError):
        return None


RAW_CUT = 600


def files(a: Path) -> list:
    """W11 ② (10-10 · the play screen's people tab, one press deeper) — every file the engine keeps for this person,
    as it is on disk: one section per file, one row per top-level key (the value as compact JSON). For finding the odd
    value the readable sections smooth over (W10: a mother counted as a stranger was a missing known_by_pc.json).
    The intimate layer stays out, as in the readable sheet."""
    out = []
    for fp in sorted(p for p in a.rglob("*.json") if p.is_file() and not p.name.startswith("intim")):
        rel = fp.relative_to(a).as_posix()
        d = _j(fp)
        rows = []
        for k, v in (d.items() if isinstance(d, dict) else [("(value)", d)]):
            if k == "schema":
                continue
            t = v if isinstance(v, (str, int, float)) else json.dumps(v, ensure_ascii=False)
            if isinstance(t, str) and len(t) > RAW_CUT:
                t = t[:RAW_CUT] + f" …(+{len(t) - RAW_CUT})"
            rows.append({"k": L(k, k), "v": t if t not in ("", None) else "—"})
        out.append({"id": "file:" + rel, "title": L("ไฟล์ · " + rel, "File · " + rel), "rows": rows or [{"k": L("—", "—"), "v": "{}"}],
                    "raw": True})
    return out
