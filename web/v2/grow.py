"""GROW A (10-17 · docs/plans/แผนการ์ดโตตามเรื่อง + สถานะความสัมพันธ์ระหว่างเล่น (GROW).md) — a card that grows with the story.

เจ้านาย 10-17: start with no NPC at all, meet a woman on the road, she becomes the lover — "ระบบจะสร้างการ์ดนั้นอย่างไรให้มี
รายละเอียดโดยที่ผู้เล่นไม่ต้องไปตั้งค่า รวมถึงชั้นผู้ใหญ่". Before this, `promote` made a card of five fields and nothing
ever filled the rest: personality all 50s (persona.py never guesses), no past, no voice, the adult layer at the
defaults — a lover met in play stayed nobody in particular.

    data/npc/grow.json          the packs (which Wingman skills, when) · the thresholds · the default tone (rulebook kind grow)
    Actors/<id>/grow.json       {"turns": n (scenes they were in) · "packs": {G1: {turn, day, result, settled, turns}} ·
                                 "fields": {"<file>|<key>": {pack, th, turn}} (what the story wrote — the Wingman shows it) ·
                                 "running": {packs, at} · "sheet": {G1: "<the sheet the skills read>"}}
                                 — the play layer: an undo of the turn takes it back with the card

One pack = TWO steps. ① the sheet: one call writes the person the way the author would (the story's facts are TRUE ·
the gaps are invented to fit · the adult layer fiction-forward at the strength of the author's OWN cards in this world —
เจ้านาย: "เว่อได้ เหมือนไซไฟแฟนตาซี 2"). ② the Wingman's own skills read that sheet as their brief — the same prompts,
schemas and checks as an author's /นิสัย /ใกล้ชิด …, so a grown card has the author's shape and passes every wall (the adult
age · the mature layer · the catalogs). Why not one call that fills every field: the skills' checks are the walls, and
their prompts say "only what the brief states" — a rich sheet is what makes them write.

What is never touched: a value the author or the Wingman set (their stamp) · a value already there that GROW did not
write (the story's: exp, the meters, a fill, the promote's signature) · on a card the author made, a layer that is not
empty at all (เจ้านายเคาะ 10-17 ข้อ 1). The writes run after the turn, in the background, behind the epoch guard (the same
road as the gate's day call): a turn undone meanwhile drops them, loudly.
"""
import json
import time
from pathlib import Path

from .scene import read, write, PC, ACTOR_SLOTS, Save
from . import rulebook as RB

BRIEF = Path(__file__).resolve().parents[2] / "Prompts" / "v2" / "Grow" / "brief.txt"
SHEET_SCHEMA = {"type": "object", "required": ["sheet", "settled"],
                "properties": {"sheet": {"type": "string", "minLength": 40, "maxLength": 6000},
                               "settled": {"type": "boolean"}, "note": {"type": "string", "maxLength": 400}}}
# which completeness row (wingman/npcs.py) says a skill's layer is already filled on an author's card
LAYER_ROW = {"background": "about", "persona": "persona", "looks": "looks", "job": "job", "routine": "routine",
             "goals": "goals", "skills": "skills"}


def table(db=None) -> dict:
    return RB.get(db, "grow")


def _fp(db, aid) -> Path:
    return Path(db) / "Actors" / aid / "grow.json"


def state(db, aid) -> dict:
    d = read(_fp(db, aid), {}) or {}
    return {"turns": int(d.get("turns", 0) or 0), "packs": dict(d.get("packs") or {}), "fields": dict(d.get("fields") or {}),
            "running": d.get("running"), "sheet": dict(d.get("sheet") or {})}


def save_state(db, aid, st):
    write(_fp(db, aid), {k: v for k, v in st.items() if v not in (None, {}) or k == "turns"})


def born(save, aid) -> bool:
    return (save.actors.get(aid) or {}).get("src") == "born"


def generated(save, aid) -> bool:
    return (save.actors.get(aid) or {}).get("src") == "gen"


def _dead(db, aid) -> bool:
    from .lifecycle import is_dead
    return is_dead(db, aid)


def adult_due(save, aid, now_min) -> bool:
    """G4 · the first time the adult layer is asked of this person: the mature layer on · an adult · and the story has
    gone there — the ladder past nothing (จีบ) · their meter has moved · or a heart with the PC."""
    from . import intim as IN, rel as REL
    if not IN.mature(save) or not IN.adult(save, aid, int(now_min)):
        return False
    try:
        stage = int(IN.pair(save.db, aid, PC).get("stage") or 0)
    except Exception:
        stage = 0
    from .values import num
    ar = num((IN.body(save.db, aid) or {}).get("ar") or 0)
    return stage >= 1 or ar > 0 or bool(REL.heart_toward(save.db, aid, PC))


def _ok(st, p) -> bool:
    return (st["packs"].get(p) or {}).get("result") in ("done", "none")


def _spent(st, p, t) -> bool:
    r = st["packs"].get(p) or {}
    return r.get("result") == "fail" and int(r.get("tries", 0)) > int(t.get("retries", 1))


def wanted(save, aid, st, now_min, t=None) -> list:
    """The packs this person is due for now, in order — [] = nothing to do."""
    from . import tiers as TI, rel as REL
    t = t or table(save.db)
    tier = TI.tier_of(save, aid)
    from . import realfolk as RF
    if (save.actors.get(aid) or {}).get("real_ask") and not RF.canon(save.db, aid):
        return []                                        # REALFOLK 12-30 · the records come first
    want = []
    free = lambda p: not _ok(st, p) and not _spent(st, p, t)
    if tier in ("support", "main") and free("G1"):
        want.append("G1")
    if _ok(st, "G1") and (st["packs"].get("G1") or {}).get("settled") and free("G2"):
        want.append("G2")
    if tier == "main" and (_ok(st, "G1") or "G1" in want) and free("G3"):
        want.append("G3")
    if free("G4") and not RF.real(save.db, aid) and adult_due(save, aid, now_min):      # never written for somebody who truly lived
        if not _ok(st, "G1") and "G1" not in want and free("G1"):
            want.insert(0, "G1")                         # the adult layer is written on a person, not on a blank
        want.append("G4")
    done = [r for p, r in st["packs"].items() if r.get("result") == "done"]
    if done and not want and st["fields"] and not _spent(st, "G5", t):
        last_day = max(int(r.get("day", 0)) for r in done)
        last_turns = max(int(r.get("turns", 0)) for r in done)
        h = REL.heart_toward(save.db, aid, PC)
        if (h and int(h.get("since_day", 0)) > last_day and h.get("by") == "play") or \
                (int(now_min) // 1440 - last_day >= int(t["refresh_after_days"])
                 and st["turns"] - last_turns >= int(t["refresh_new_turns"])):
            want.append("G5")
    return want


def due(save, ids, now_min, turn) -> list:
    """⑧ · count the scene for each person in it, and pick who is due (at most people_per_turn, the ones in the cast
    first). Marks them running. → [{"who", "packs"}]."""
    t = table(save.db)
    out = []
    for a in dict.fromkeys(ids):
        if a == PC or a not in save.actors or _dead(save.db, a):
            continue
        st = state(save.db, a)
        st["turns"] += 1
        run = st.get("running") or {}
        busy = run and time.time() - float(run.get("at", 0)) < float(t["running_stale_sec"])
        if not busy and len(out) < int(t["people_per_turn"]) and st["turns"] >= int(t["evidence_min_turns"]):
            packs = wanted(save, a, st, now_min, t)
            if packs:
                st["running"] = {"packs": packs, "at": time.time(), "turn": int(turn)}
                out.append({"who": a, "packs": packs})
        save_state(save.db, a, st)
    return out


# ── what the sheet reads ─────────────────────────────────────────────────────────────────────────────────────────
def facts_of(db, aid, budget: int) -> list:
    """The person's own story, from the turn log: every turn they were in the cast — what they did, said and felt, with
    the player's line for context. The first appearance always stays; then the newest, until the budget is spent."""
    try:
        import web.app as A
        turns = A.all_logged_turns(Path(db))
    except Exception:
        turns = []
    rows = []
    for t in turns:
        plan = ((t.get("auditor_output") or {}).get("v2") or {}).get("plan") or {}
        for c in plan.get("cast") or []:
            if c.get("id") != aid:
                continue
            say = " / ".join(str(s.get("gist") or s.get("intent") or "") for s in c.get("say") or [] if isinstance(s, dict))
            emo = ",".join(str(e) for e in c.get("emo") or [])
            bits = [f"T{t.get('turn_id')}: ผู้เล่น: {str(t.get('player_input') or '')[:120]}", f"ทำ: {str(c.get('do') or '')[:240]}"]
            if say:
                bits.append(f"พูด: {say[:260]}")
            if emo:
                bits.append(f"รู้สึก: {emo}")
            rows.append(" · ".join(bits))
    if not rows:
        return []
    keep, used = [rows[0]], len(rows[0])
    for r in reversed(rows[1:]):
        if used + len(r) > budget:
            break
        keep.insert(1, r)
        used += len(r)
    return keep


def tone_ref(save, aid, adult: bool, t) -> str:
    """How strong the author writes in THIS world: their own cards (not machine-made), the richest first — the sheet
    matches that strength (เจ้านาย 10-17). None yet → the table's default (fiction-forward)."""
    from . import intim as IN
    rows = []
    for b in save.npcs():
        c = save.actors.get(b) or {}
        if b == aid or c.get("src") in ("born", "gen") or _dead(save.db, b):
            continue
        it = IN.body(save.db, b) if adult else {}
        rich = len(str(it.get("form") or "")) + len(str(it.get("drive") or "")) if adult else len(str(c.get("about") or ""))
        if rich:
            rows.append((rich, b, c, it))
    rows.sort(key=lambda x: (-x[0], x[1]))
    out = []
    for _r, b, c, it in rows[:int(t["tone_cards"])]:
        bits = [f"{c.get('name') or b}: {str(c.get('about') or '')[:400]}"]
        if adult:
            bits += [f"form: {it.get('form')}" if it.get("form") else "", f"drive: {it.get('drive')}" if it.get("drive") else "",
                     ("likes: " + ", ".join(f"{k}={v}" for k, v in (it.get("likes") or {}).items())) if it.get("likes") else "",
                     f"pent: {it.get('pent')}" if it.get("pent") else ""]
        out.append(" | ".join(x for x in bits if x))
    if adult and not any("drive:" in x or "form:" in x for x in out):
        out.append("(no adult card by the author yet) " + str(t.get("tone_default") or ""))
    return ("the author's own cards — match this strength: " + " ‖ ".join(out))[:int(t["tone_chars"])] if out else \
        str(t.get("tone_default") or "")


def context(save, aid, now_min, packs, adult: bool, t) -> dict:
    from . import rel as REL
    from .wingman import npcs as NP, chat as CH, registry as WREG
    db, day = save.db, int(now_min) // 1440
    card = {k: v for k, v in (save.actors.get(aid) or {}).items() if k not in ("schema",)}
    rec = REL.load(db, aid, PC)
    with_pc = REL.auditor_line(save, aid, PC, day) + (f" · หัวใจ: {REL.heart_words(rec, db)}" if REL.heart_of(rec, db) else "")
    world = (WREG.gather(db, ["draft:world"]).get("draft:world") or "").strip()
    if not world:
        world = str((read(Path(db) / "World" / "town.json", {}) or {}).get("about") or "")
    pc = save.actors.get(PC) or {}
    rows = (table(db).get("packs") or {})
    topics = " ‖ ".join(f"{p}: {rows[p]['topics']}" for p in packs if p in rows and (p != "G4" or adult))
    return {"who": aid, "card": card, "now": NP.snapshot(db, aid), "facts": facts_of(db, aid, int(t["facts_chars"])),
            "with_pc": with_pc, "locked": {s: save.slot_value(aid, s) for s in ACTOR_SLOTS if save.slot_value(aid, s)},
            "world": world[:int(t["world_chars"])], "people": CH.people_block(db)[:1500],
            "pc": f"{pc.get('name') or 'PC'} · {pc.get('sex') or ''} · {pc.get('role') or ''} · {str(pc.get('about') or '')[:300]}",
            "topics": topics, "tone": tone_ref(save, aid, adult, t), "adult": adult,
            "lang": (save.meta or {}).get("narration_lang") or "th"}


# ── which skills a pack runs on this person ──────────────────────────────────────────────────────────────────────
def layer_empty(db, aid, sid) -> bool:
    """On an author's card a skill runs only when its whole layer is empty (เจ้านายเคาะ 10-17 ข้อ 1)."""
    from .wingman import npcs as NP
    if sid in LAYER_ROW:
        return not NP.completeness(db, aid)[LAYER_ROW[sid]]
    a = Path(db) / "Actors" / aid
    if sid == "voice":
        return not ((read(a / "speech.json", {}) or {}).get("timbre"))
    if sid == "intim":
        it = read(a / "intim.json", {}) or {}
        return not any(it.get(k) for k in ("form", "drive", "likes", "pace", "pent"))
    if sid == "secret":
        rows = (read(Path(db) / "World" / "secrets.json", {}) or {}).get("secrets") or []
        return not any(str(r.get("id") or "").startswith(f"s_{aid}_") for r in rows if isinstance(r, dict))
    return True


def skills_for(save, aid, packs, now_min, t) -> list:
    """[(pack, skill id)] — G4 / G5's adult skills only for an adult in a mature story · on an author's card only the
    skills whose layer is empty (G5 refreshes only what GROW itself wrote, so it runs on any card)."""
    from . import intim as IN
    adult = IN.mature(save) and IN.adult(save, aid, int(now_min))
    rows = t.get("packs") or {}
    out = []
    for p in packs:
        row = rows.get(p) or {}
        sids = list(row.get("skills") or [])
        if p == "G4" and not adult:
            sids = []
        st = state(save.db, aid)
        if p == "G5" and adult and _ok(st, "G4"):
            sids += list(row.get("adult_skills") or [])
        for sid in sids:
            if p == "G1" and generated(save, aid):
                continue                                 # NPCGEN N3 · npcgen filled the layers; about/face/narr are the Narrator's (net.py)
            if p == "G5" and not any(f.get("sid") == sid for f in st["fields"].values()):
                continue                                 # a refresh rewrites only what GROW wrote — never the author's
            if p != "G5" and not born(save, aid) and not layer_empty(save.db, aid, sid):
                continue
            if (p, sid) not in out:
                out.append((p, sid))
    return out


def keep(card, st, aid, sid) -> bool:
    """One Wingman card → written by the story or not."""
    if card.get("status") in ("noop", "blocked_author") or card.get("src_before") in ("author", "wingman"):
        return False
    f = str(card.get("file") or "")
    if not (f.startswith(f"Actors/{aid}/") or f == "World/secrets.json"):
        return False                                    # a person's sheet writes that person (and their secrets) only
    if f.startswith("World/rules/"):
        return False
    mine = st["fields"].get(f"{f}|{card['key']}")
    if sid == "secret":                                 # the list holds everyone's rows: theirs must be empty or GROW's
        rows = (card.get("before") or []) if isinstance(card.get("before"), list) else []
        return bool(mine) or not any(str(r.get("id") or "").startswith(f"s_{aid}_") for r in rows if isinstance(r, dict))
    return card.get("before") is None or bool(mine)    # already there and not GROW's = the story's or the author's


# ── one job, in the background ─────────────────────────────────────────────────────────────────────────────────────
def run(db, job, *, llm, now_min, turn, guard=None, record=None) -> dict:
    """One person: the sheet, the skills, the writes (behind `guard` — the epoch). → {"who", "packs": {p: result},
    "written": n, "calls": n}. Never raises (a failure is a result: fail, tries+1)."""
    from .wingman import orchestrator as O, registry as WREG
    from .wingman.apply import _write_one
    from . import intim as IN
    db = Path(db)
    rec = record or (lambda r: None)
    aid, packs = job["who"], list(job["packs"])
    res = {"who": aid, "packs": {}, "written": 0, "calls": 0}
    try:
        save = Save(db)
        t = table(db)
        plan = skills_for(save, aid, packs, now_min, t)
        sheet, settled, note = "", False, ""
        outs = []
        if not plan and "G1" in packs and generated(save, aid):
            settled = True                                  # N3 · a made person has no G1 call: G2 (life) may follow
        if plan:
            adult = IN.mature(save) and IN.adult(save, aid, int(now_min)) and any(p in ("G4", "G5") for p in packs)
            system = BRIEF.read_text(encoding="utf-8").strip().replace("{MAX}", str(t["brief_max"])) + \
                "[SCHEMA]" + json.dumps(SHEET_SCHEMA, ensure_ascii=False, separators=(",", ":"))
            obj, errs, _th = O._ask(llm, system, context(save, aid, now_min, packs, adult, t), SHEET_SCHEMA, deep=False,
                                    tag="grow.sheet")
            res["calls"] += 1
            if obj is None:
                raise RuntimeError("sheet: " + "; ".join(errs[:3]))
            sheet, settled, note = str(obj["sheet"]).strip(), bool(obj.get("settled")), str(obj.get("note") or "")
            if "G2" in packs and not settled:
                plan = [x for x in plan if x[0] != "G2"]
            runid = f"grow_{aid}_{int(time.time())}"
            for p, sid in plan:
                sk = WREG.get("npc", sid)
                if sk is None:
                    continue
                out = O.invoke(db, sk, "npc", sheet, run=runid, llm=llm, who=aid)
                res["calls"] += 1
                outs.append((p, sid, out))

        def write_all():
            st = state(db, aid)
            n = 0
            for p, sid, out in outs:
                for c in out.get("cards") or []:
                    if not keep(c, st, aid, sid):
                        continue
                    if _write_one(db, c["file"], c["key"], c["after"], by="play"):
                        st["fields"][f"{c['file']}|{c['key']}"] = {"pack": p, "sid": sid, "turn": int(turn),
                                                                   "th": str((c.get("address") or {}).get("th") or "")[:160]}
                        n += 1
            day = int(now_min) // 1440
            for p in packs:
                failed = [o for pp, _s, o in outs if pp == p and not o.get("ok")]
                ran = [o for pp, _s, o in outs if pp == p]
                r = "none" if not ran else ("fail" if failed and len(failed) == len(ran) else "done")
                st["packs"][p] = {"turn": int(turn), "day": day, "result": r, "turns": st["turns"],
                                  **({"settled": settled} if p == "G1" else {}),
                                  **({"tries": int((st["packs"].get(p) or {}).get("tries", 0)) + 1} if r == "fail" else {}),
                                  **({"errors": [str(o.get("error"))[:160] for o in failed][:3]} if failed else {})}
                res["packs"][p] = r
                if sheet:
                    st["sheet"][p] = sheet[:4000]
            if note:
                st["note"] = note[:400]
            st["running"] = None
            save_state(db, aid, st)
            res["written"] = n
            return True
        (guard or (lambda fn: fn()))(write_all)
    except Exception as e:
        res["error"] = f"{type(e).__name__}: {str(e)[:200]}"

        def fail_all():
            st = state(db, aid)
            for p in packs:
                prev = st["packs"].get(p) or {}
                st["packs"][p] = {"turn": int(turn), "day": int(now_min) // 1440, "result": "fail", "turns": st["turns"],
                                  "tries": int(prev.get("tries", 0)) + 1, "errors": [res["error"]]}
            st["running"] = None
            save_state(db, aid, st)
            return True
        try:
            (guard or (lambda fn: fn()))(fail_all)
        except Exception:
            pass
    rec({"tag": "v2_grow", "turn": int(turn), **{k: v for k, v in res.items()}})
    return res


def review(db, aid) -> dict:
    """The Wingman's view: what the story wrote on this person, pack by pack (/ตรวจ · the sheet)."""
    st = state(db, aid)
    return {"packs": st["packs"], "fields": st["fields"], "turns": st["turns"], "running": bool(st.get("running"))}
