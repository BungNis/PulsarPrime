"""v2 LOOPWING LW4 (10-18) · the machine-run loop: a skill's answer is TRIED before anyone is told it is done.

เจ้านาย 10-18: "นำเทคนิค ลูปเอ็นจิเนียร์มาช่วย … เช็คข้อมูลจากสารบัญ … ตั้งเงื่อนไขแบบไหนถึงจะเข้าข่าย จากนั้นก็ลูปจนเสร็จงาน
แล้วรายงาน". The real save ("หาทำ" 06:43-06:45): four presses of "ลบป้าย" each ran /ลบ, made 0 cards and said "saved 0"
with nothing failed; a voice meant for sex came on for a handjob and nobody could see it before playing.

    run_row: the skill → its cards → the machine's checks → problems back to the skill as [CHECK — …] → again (≤ MAX_FIX)
    checks : ① nothing came of it (and /ลบ asked to remove a part of a card → that part's own skill, by the machine)
             ② every condition card played by condsim (when it really comes on · what it repeats)
             ③ one call of the secondary model comparing the AUTHOR'S words with the machine's table — the table is the
                truth, the model only says whether it is what the author asked for (never "is my answer good?")
The machine drives the steps (the model never decides what to read next); nothing is written here — the cards come back
for pending, the author still presses."""
import json, re
from pathlib import Path

MAX_FIX = 2                 # extra calls of one skill after its checks fail
COND_FILES = ("special_marks.json", "unlocks.json", "wardrobe.json")
# a removal the offerer sent to /ลบ that names a part of one card → that part's own skill (10-18: 4 × "saved 0")
PART_WORDS = (("mark", re.compile(r"ป้ายพิเศษ|special mark|\bmarks?\b|ป้าย")),
              ("unlock", re.compile(r"ปลดล็อ[กค]|\bunlocks?\b")),
              ("wardrobe", re.compile(r"ชุด|outfit|wardrobe|เสื้อผ้า")),
              ("lewd", re.compile(r"ตั้งค่าลามก|โอกาสลามก|ท่าลามก|\blewd\b")),       # 10-19 LEWD · /ลามก (lewd.json)
              ("poses", re.compile(r"ท่าโปรด|ท่าที่ไม่ยอม|ไม่ยอมท่า|\bposes?\b|\bpositions?\b")))   # 10-19 POSES · /ท่า (pose_prefs.json)

JUDGE_SCHEMA = {"type": "object", "required": ["items"],
                "properties": {"items": {"type": "array", "maxItems": 24, "items": {
                    "type": "object", "required": ["i", "ok"],
                    "properties": {"i": {"type": "integer"}, "ok": {"type": "boolean"},
                                   "why": {"type": "string", "maxLength": 300}}}}}}
JUDGE_SYSTEM = (
    "[SYSTEM]You check a game machine's settings against what the author asked for.Each item is one setting the "
    "Wingman wrote(a special mark,an unlock,an outfit)with the machine's OWN table of when it really comes on(played "
    "against every act,giving and receiving,each climax;or counted from zero).The table is the truth — never doubt it.ok=false "
    "ONLY when the table contradicts the author's words:it comes on where the author said it should not(\"only during sex\" "
    "but it also comes on giving a handjob),it never comes on where the author wanted it,the count counts something "
    "else(\"sex 6 times\" but handjobs count too),or it repeats what the author asked to remove/keep in one place.An item "
    "REMOVED:ok=false when the author did not ask to remove THAT one(readded_as = it comes back under a new id:a rename,"
    "fine when a rename was asked).An item REPLACES the whole text:ok=false unless the author asked to rewrite/replace that "
    "text — \"add\"/\"move into\" means keep the old words and add(why: keep them),while a clear order to rewrite — "
    "\"เขียนอีกที\",\"เขียนใหม่\",\"เริ่มใหม่\",\"redo\",\"แก้ฉากเปิด\",\"rewrite it\" — IS asking to replace it:then "
    "ok=true when the new text is the scene the Wingman just wrote in this exchange.Words like \"(29 แบบ ทั้งเป็นฝ่ายให้และ"
    "ฝ่ายรับ)\" are the machine's own notes — copied into a card's words = ok=false.The "
    "author's words are `author`(the newest last).Nothing said about a detail = ok.why=one short sentence in Thai naming "
    "the mismatch and the fix(the condition that would mean it).The run(MKUL):\"ติดกัน · ครั้งที่ N ติดกัน · ระหว่างที่ทำอยู่และยังไม่หยุด · ต่อเนื่อง\" = now.chain(each climax within the window of the last,across turns) — a chain condition IS that;\"in every act\" is right unless the author named acts or said \"during sex\".[OUT]JSON only:{\"items\":[{\"i\":0,\"ok\":true,\"why\":\"\"}]}")


def _new(res) -> list:
    return [c for c in res.get("cards") or [] if c.get("status") != "noop"]


def reroute(room: str, row: dict, skills: dict):
    """/ลบ with a brief about a part of a card → the skill that owns that part (None = leave it)."""
    if row.get("id") != "delete":
        return None
    b = str(row.get("brief") or "")
    for sid, rx in PART_WORDS:
        if sid in skills and rx.search(b):
            return sid
    return None


def facts(db, cards: list, lang="th") -> list:
    """Each condition card, played: [{card, who, name, kind, sim, warn, when_th, text}] (removals: {drop: True})."""
    from ..scene import Save
    from .. import condsim as CS, marks as MK
    from .registry import now_of
    out = []
    try:
        save, now = Save(Path(db)), now_of(db)
    except Exception:
        return out
    # live 10-18: "keep out_of_control at #2 only" + "drop berserk" came as ONE batch — the overlap was measured against the
    # file (berserk still there) and failed a right answer 3 times. The batch's own marks, as they will be, are the truth.
    after = {}
    for c in cards or []:
        f = str(c.get("file") or "")
        if f.endswith("special_marks.json") and f.startswith("Actors/") and "." in str(c.get("key") or ""):
            who = f.split("/")[1]
            d = after.setdefault(who, dict(MK.defs(save.db, who)))
            mid = str(c["key"]).split(".", 1)[1]
            if c.get("after") is None:
                d.pop(mid, None)
            elif isinstance(c.get("after"), dict):
                d[mid] = c["after"]
    for c in cards or []:
        f = str(c.get("file") or "")
        if not f.endswith(COND_FILES) or not f.startswith("Actors/"):
            continue
        who = f.split("/")[1]
        key = str(c.get("key") or "")
        mid = key.split(".", 1)[1] if "." in key else key
        v = c.get("after")
        if v is None:
            before = c.get("before") or {}
            out.append({"card": c["id"], "who": who, "id": mid, "name": before.get("name") or mid, "drop": True,
                        "kind": f.rsplit("/", 1)[1]})
            continue
        if not isinstance(v, dict) or not isinstance(v.get("when"), dict):
            continue
        row = {"card": c["id"], "who": who, "id": mid, "name": v.get("name") or mid, "kind": f.rsplit("/", 1)[1],
               "text": str(v.get("text") or "")[:240], "warn": []}
        try:
            sm = CS.summary(save, who, v["when"], v.get("toward"), now)
            row.update(sim=sm["text"], when_th=sm["words"])
            if f.endswith("special_marks.json"):
                defs = dict(after.get(who) or MK.defs(save.db, who))
                defs[mid] = v
                row["warn"] = CS.overlaps(save, who, mid, v, defs, now)
            elif f.endswith("unlocks.json"):
                # live 10-18: the talker said คุโรเอะ's fired "บ้าเซ็กจัด" would turn off with its new condition — an unlock
                # that has fired stays on (only its undo turns it back) and what it changed stays changed
                from .. import unlock as UL
                rec = (UL.state(save.db, who).get("u") or {}).get(mid) or {}
                if rec.get("on") or rec.get("done"):
                    row["warn"].append(f"ติดไปแล้ว (เทิร์น {rec.get('turn', '?')}) — แก้เงื่อนไขตอนนี้ไม่ทำให้หลุด และไม่ย้อนผลที่ลงไปแล้ว "
                                       "(หลุดได้ทางเดียวคือมีเงื่อนไขย้อน undo · หรือรีเซ็ตการเล่น)")
        except Exception as e:
            row["sim"] = f"(จำลองไม่ได้: {type(e).__name__})"
        out.append(row)
    return out


def text_facts(cards: list) -> list:
    """A card that rewrites a text field and leaves most of the old words out (live 10-18: the PC's whole body text was
    replaced by two climax lines) — judged like a removal: fine only when the author asked for a rewrite."""
    out = []
    for c in cards or []:
        b, a = c.get("before"), c.get("after")
        if c.get("op") != "edit" or not isinstance(b, str) or not isinstance(a, str) or len(b) < 40:
            continue
        parts = [x.strip() for x in re.split(r"[·\n]|(?<=[.!?])\s", b) if len(x.strip()) >= 8]
        gone = [x for x in parts if x not in a]
        if parts and len(gone) / len(parts) >= 0.5:
            addr = c.get("address") or {}
            out.append({"card": c["id"], "who": str(c.get("file") or "").split("/")[1] if "/" in str(c.get("file")) else "",
                        "id": c.get("key"), "name": (addr.get("th") if isinstance(addr, dict) else str(addr)) or c.get("key"),
                        "kind": "text", "replace": True,
                        "sim": f"REPLACES the whole text — {len(gone)} of {len(parts)} old parts are gone: «{' · '.join(gone)[:300]}» "
                               f"→ new «{a[:300]}»"})
    return out


def judge(llm, author: list, items: list) -> dict:
    """{index: why} for the settings that do NOT match the author's words (one secondary-model call). {} = all fine (or
    no call worth making)."""
    from . import orchestrator as O
    rows = [{"i": n, "who": x["who"], "name": x["name"], "kind": x["kind"], "machine_table": x.get("sim"),
             "condition": x.get("when_th"), "shows": x.get("text"), "repeats": x.get("warn") or []}
            for n, x in enumerate(items) if not x.get("drop") and x.get("sim")]
    # live 10-18: "rename the ids" came back with ไม่สนสถานที่ dropped and never re-added — a removal is judged too
    names = {(x["who"], x["name"]): x["id"] for x in items if not x.get("drop")}
    rows += [{"i": n, "who": x["who"], "name": x["name"], "kind": x["kind"], "machine_table": "REMOVED — deleted for good",
              **({"readded_as": names[(x["who"], x["name"])]} if (x["who"], x["name"]) in names else {})}
             for n, x in enumerate(items) if x.get("drop")]
    if not rows or not any(a for a in author):
        return {}
    obj, _errs, _ = O._ask(llm, JUDGE_SYSTEM, {"author": [a[:1500] for a in author if a][-4:], "items": rows},
                           JUDGE_SCHEMA, deep=False, tag="wingman.check")
    bad = {}
    for it in (obj or {}).get("items") or []:
        try:
            i = int(it.get("i"))
        except (TypeError, ValueError):
            continue
        if it.get("ok") is False and 0 <= i < len(rows):
            bad[rows[i]["i"]] = str(it.get("why") or "").strip() or "ไม่ตรงกับที่เจ้าของเรื่องสั่ง"
    return bad


def check_text(problems: list) -> str:
    return ("\n\n[CHECK — the machine tried your last answer; fix exactly these, keep everything else as it was]\n- "
            + "\n- ".join(problems))


ROOM_TH = {"world": "โลก", "pc": "ตัวละครผู้เล่น", "npc": "NPC", "plot": "พล็อต"}


def run_row(db, sk, room, row, *, run, llm, lang="th", deep=False, source=None, author=(), skills=None):
    """Generator: one offer row through the loop. Yields the page's events (skill_start/end · check) and finally
    {"type": "_row_done", "res": res, "cards": [...], "facts": [...], "problems": [...], "tries": n, "skill": sid}."""
    from . import orchestrator as O
    skills = skills or {}
    sid = O.f(sk, "ID")
    re_to = reroute(room, row, skills)
    if re_to:                                   # the machine, not the model: /ลบ cannot reach a part of a card
        sk, sid = skills[re_to], re_to
        yield {"type": "check", "skill": re_to, "ok": True,
               "text": f"/ลบ ลบส่วนของการ์ดไม่ได้ → ส่งให้ /{O._txt(O.f(sk, 'NAME'), lang)} (drop)"}
    name = O._txt(O.f(sk, "NAME"), lang)
    brief = row["brief"]
    res, new, fx, problems = None, [], [], []
    for n in range(0, MAX_FIX + 1):
        yield {"type": "skill_start", "skill": sid, "name": name if n == 0 else f"{name} (แก้ {n})",
               "what": O._txt(O.f(sk, "DESC"), lang), **({"who": row["who"]} if row.get("who") else {})}
        res = O.invoke(db, sk, room, brief, run=run, deep=deep, lang=lang, llm=llm, who=row.get("who"), source=source)
        new = _new(res)
        yield {"type": "skill_end", "skill": sid, "ok": res["ok"], "ms": res["ms"], "n_cards": len(new), "error": res["error"]}
        problems = []
        if not res["ok"]:
            problems.append(f"the skill failed: {res['error']}")
        elif not res.get("cards") and not res.get("need"):   # only noops = it already is so · a need is met below
            nb = "" if not res.get("note") else f" — its note: {res['note'][:400]}"
            problems.append("nothing came of it: 0 changes" + nb + (" · if the author asked to remove something of "
                            "this person, name its id in drop" if sid in ("mark", "unlock", "wardrobe") else ""))
        fx = (facts(db, new, lang) + text_facts(new)) if new else []
        if new and fx:
            bad = judge(llm, list(author), fx)
            for i, why in bad.items():
                x = fx[i]
                x["bad"] = why
                problems.append(f"\"{x['name']}\" [{x['id']}]: {why} (the machine's table: {x.get('sim')})")
        yield {"type": "check", "skill": sid, "ok": not problems, "tries": n + 1,
               "text": "ผ่าน" if not problems else " · ".join(p[:200] for p in problems)}
        if not problems or n == MAX_FIX or (not res["ok"] and n >= 1):
            break
        brief = row["brief"] + check_text(problems)
    extra = []
    if res and res["ok"] and res.get("need") and not row.get("_need_of"):
        # BOOK BK3 · the skill met things another room owns that the world does not have yet (a laptop the PC carries · no
        # such item in the catalog): that room's own skill makes them first (its cards wait in this run — the reads see
        # them), then this skill's same proposal is built again (no model). Whatever is still missing is said, loudly.
        from . import cards as C
        for nd in res["need"]:
            sk2 = O.room_skills(nd["room"]).get(nd["skill"])
            if sk2 is None:
                continue
            yield {"type": "check", "skill": nd["skill"], "ok": True,
                   "text": f"ต้องสร้างในห้อง{ROOM_TH.get(nd['room'], nd['room'])}ก่อน → /{O._txt(O.f(sk2, 'NAME'), lang)}"}
            sub = None
            for ev in run_row(db, sk2, nd["room"], {"id": nd["skill"], "brief": str(nd.get("brief") or ""), "_need_of": sid,
                                                    **({"who": nd["who"]} if nd.get("who") else {})},
                              run=run, llm=llm, lang=lang, deep=deep, source=source, author=author, skills=O.room_skills(nd["room"])):
                if ev.get("type") == "_row_done":
                    sub = ev
                    continue
                yield ev
            if sub and sub["cards"]:
                extra += C.add(db, sub["cards"])
        if extra:
            res2 = O.rewrite(db, sk, room, res.get("prop"), run=run, lang=lang, message=brief, who=row.get("who"))
            if res2["ok"]:
                res = dict(res, cards=res2["cards"], need=res2["need"])
                new = _new(res)
        left = res.get("need") or []
        if left:
            problems.append("ยังไม่มีในโลก: " + " · ".join(str(x.get("what") or x.get("brief") or "")[:160] for x in left))
            res["note"] = (str(res.get("note") or "") + "\n\n⚠️ " + problems[-1]).strip()
            yield {"type": "check", "skill": sid, "ok": False, "text": problems[-1]}
    yield {"type": "_row_done", "res": res, "cards": new, "facts": fx, "problems": problems, "tries": n + 1, "skill": sid,
           "extra": extra}


def report_block(rows: list, lang="th") -> str:
    """[PREPARED] — what the talker reports from: the cards the machine made and tried, nothing else."""
    lines = []
    for r in rows:
        head = f"/{r['skill']}" + (f" · {r['who']}" if r.get("who") else "")
        cards = r.get("cards") or []
        lines.append(f"{head}: {len(cards)} change(s)" + (f" after {r['tries']} tries" if r.get("tries", 1) > 1 else ""))
        for c in cards[:24]:
            addr = c.get("address") or {}
            a = addr.get("th") if isinstance(addr, dict) else str(addr)
            lines.append(f"  - {a} ({c.get('op')})")
        for x in r.get("facts") or []:
            if x.get("drop"):
                lines.append(f"  🗑 remove \"{x['name']}\" [{x['id']}] ({x['kind']}, {x['who']})")
                continue
            lines.append(f"  🧪 \"{x['name']}\" [{x['id']}] — {x.get('sim')}")
            for w in x.get("warn") or []:
                lines.append(f"     ⚠️ {w}")
            if x.get("bad"):
                lines.append(f"     ❌ still not what the author asked: {x['bad']} — this card is NOT saved by the press: it waits, "
                             "red, for the author to fix it or press 'บันทึกทั้งที่ไม่ตรง'")
        for p in r.get("problems") or []:
            if not any(p.startswith(f"\"{x['name']}\"") for x in r.get("facts") or []):
                lines.append(f"  ❌ NOT done: {p}")
    return ("[PREPARED — the machine already ran the skills on the author's message, checked every change and holds them "
            "as cards under your reply, waiting for ONE press (\"บันทึกทั้งหมด\"). Nothing is saved yet. Report THIS — "
            "what will change (by name, removals included), when each condition really comes on and when it does not "
            "(the 🧪 lines, in plain words), any ⚠️/❌ honestly — and never claim more than these lines say. What is "
            "saved NOW is [LIVE] (read it before saying anything is there or missing — earlier replies in this chat may be "
            "out of date)]\n"
            + "\n".join(lines))
