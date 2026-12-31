"""World ops: crime, faction, power, law, promote, goods, relations

Moved verbatim out of web/v2/turn.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from . import circle as CIRCLE
from . import atlas as ATLAS
from . import bodies
from . import brain as BRAIN
from . import cutaway as CUT
from . import emo as EMO
from . import factions as FACT
from . import goods as GOODS
from . import intim as INTIM
from . import items as ITEMS
from . import knows as KNOWS
from . import law as LAW
from . import lewd as LEWD
from . import looks as LOOKS
from . import persona as PERSONA
from . import powers as POWERS
from . import realm as REALM
from . import rel as REL
from . import restraint as RESTRAIN
from . import reveal as RV
from . import schedule as SCH
from .scene import PC
from .scene import read as save_read
from .scene import write as save_write
from web.engine._host import TURN as H

# ── moved code ──
def _pc_eyes(tc) -> list:
    """[PC] when the PC is awake to see this turn · [] while asleep (SNEAK SN6 · ③: they learn only from the turn they wake)."""
    return [] if getattr(tc, "asleep_turn", False) or CUT.away(getattr(tc, "cut", None)) else [PC]   # CUTAWAY CV7


def _awake_here(tc) -> tuple:
    """(people here after the labels, who slept through the turn) — the same rule fact_of uses (life_test N1)."""
    pre, post = getattr(tc, "states_pre", {}) or {}, getattr(tc, "states_after", {}) or {}
    acting = {c["id"] for c in tc.plan["cast"] if c.get("id") and (c.get("say") or c.get("do"))}
    asleep = {a for a in tc.present_after if a not in acting and BRAIN.is_asleep(((pre.get(a) or post.get(a)) or {}).get("values"))}
    return list(tc.present_after), asleep


def commit_crime(host, tc, act, by, to, *, seen=True, what=""):
    """One crime of this turn (deduplicated: a label and the machine's own catch of the same deed are one crime).
    Not a crime here (legal under this holder) = nothing. `seen` False = only the doer knows (a clean pickpocket)."""
    save = tc.save
    key = (act, by, to)
    if key in {(c["act"], c["by"], c["to"]) for c in tc.crimes}:
        return None
    if not LAW.known_act(save.db, act):
        if LAW.first_meet(save.db, act, what or act, tc.turn):          # ③ · a deed the catalog has no word for
            host.record({"tag": "v2_rule_born", "turn": tc.turn, "kind": "law", "key": f"crimes.{act}", "what": what})
    ruler, sev = LAW.severity(save, act, tc.here_after)
    if ruler and sev is None:
        return None
    here, asleep = _awake_here(tc)
    row = LAW.commit(save, act, by, to, tc.here_after, tc.now_after, tc.turn,
                     seen_by=(_pc_eyes(tc) + here) if seen else [], asleep=asleep, record=host.record)
    tc.crimes.append(row)
    return row


def machine_crimes(host, tc):
    """6D.2 · deeds another label already shows: a theft (item steal — unseen when it worked · loot), a wound with `by`,
    a death with `by`. Only where factions exist (the law is theirs)."""
    if not FACT.all_(tc.save.db):
        return
    for op in tc.ops:
        ev = op[1] if len(op) > 1 and isinstance(op[1], dict) else {}
        if op[0] == "item" and ev.get("op") in ("steal", "loot") and not str(ev.get("from", "")).startswith("place:"):
            commit_crime(host, tc, "theft", ev["who"], ev.get("from"), seen=ev["op"] == "loot")
        elif op[0] == "die" and ev.get("by"):
            commit_crime(host, tc, "murder", ev["by"], ev.get("who"))
        elif op[0] == "sex":                             # RESTRAIN R6 · forced/asleep · pressed on someone who would not
            cr = RESTRAIN.crime_of(tc.save, ev, tc.now_after)
            if cr:                                       # PEEK P4 · by a power: its holder did it, to the one under it
                commit_crime(host, tc, cr, ev.get("power_by") or ev["who"], ev.get("power_to") or ev["with"], seen=True)
    for ev in tc.checked["labels"]["always"] + tc.checked["labels"][tc.path]:   # the wound op carries no `by`; its label does
        if ev.get("t") == "wound" and ev.get("by") and ev["by"] != ev.get("who") and (ev.get("who") in tc.save.actors or ev.get("who") == PC):
            if not any(c["act"] == "murder" and c["by"] == ev["by"] and c["to"] == ev["who"] for c in tc.crimes):
                commit_crime(host, tc, "assault", ev["by"], ev["who"])


def faction_op(host, tc, ev):
    save = tc.save
    if ev["op"] == "event":
        r = REALM.apply_label(save, ev["ev"], ev["of"], tc.now_after, tc.seed)
        host.record({"tag": "v2_faction", "turn": tc.turn, "op": "event", "ev": ev["ev"], "of": ev["of"], **r})
        return
    d = FACT.table(save.db)["deeds"][ev["op"]][ev.get("size") or "small"]
    new = FACT.move_rep(save.db, ev["of"], PC, d)
    host.record({"tag": "v2_faction", "turn": tc.turn, "op": ev["op"], "of": ev["of"], "size": ev.get("size"), "rep": str(new)})


def power_mind(host, tc, who, pid, p, pe, tgt, kind, until, hm, states, collector):
    """PEEK P4 · a power on another's mind: sleep (the body's own sleep event) · charm (likes the user, a warm spark) ·
    control (obeys, does not take in the room) · forget (what they learned lately is gone). Staying ones go on the target
    (powers.set_on) — a consent:void power never makes a yes (sex_op)."""
    save = tc.save
    nm, tn = save.name(who), save.name(tgt)
    if kind == "sleep":
        sl = BRAIN.table()["asleep"]["start_event"]
        if states is not None and tgt in states:
            bodies.apply(save.db, states[tgt], sl, tc.seed, collector)
        tc.power_lines.append(f"{tn}หลับลงเพราะพลังของ{nm} — หลับจริง ไม่รู้สึกตัว")
    elif kind == "charm":
        REL.apply(save.db, tgt, who, "kindness", tc.now_after // 1440, tc.turn, why=f"ถูก{p.get('name', pid)}")
        if INTIM.mature(save) and INTIM.adult(save, tgt, tc.now_after) and INTIM.adult(save, who, tc.now_after):
            INTIM.arouse(save, tgt, "spark", tc.now_after)
        POWERS.set_on(save.db, tgt, pid, who, until, kind)
        tc.power_lines.append(f"{tn}ถูก{p.get('name', pid)}ของ{nm}: ใจเต้นแรงขึ้นเวลามอง{nm} รู้สึกชอบขึ้นมาเอง จนถึง {hm} "
                              "(เพราะพลัง ไม่ใช่ใจจริง — ห้ามเขียนว่าเป็นความรักแท้)")
    elif kind == "control":
        POWERS.set_on(save.db, tgt, pid, who, until, kind)
        tc.power_lines.append(f"{tn}ถูกสะกดโดย{nm}: ทำตามคำสั่งของ{nm} ไม่รับรู้สิ่งรอบตัว จนถึง {hm} "
                              f"(หลังจากนั้นรู้สึกว่าเวลาหายไป · ยอมเพราะพลัง ≠ ยอมจริง)")
    elif kind == "forget":
        mins = (pe.get("forget_min") or [10, 60, 1440])[max(1, min(3, int(p.get("level") or 2))) - 1]
        n = KNOWS.forget_since(save.db, tgt, tc.now_after - int(mins))
        tc.power_lines.append(f"{tn}ลืมสิ่งที่รู้มาในราว {mins} นาทีล่าสุด ({n} เรื่อง) — จำไม่ได้ว่าลืม")
    host.record({"tag": "v2_power_mind", "turn": tc.turn, "who": who, "id": pid, "target": tgt, "kind": kind, "until": until})


def law_op(host, tc, ev, led):
    save = tc.save
    if ev["op"] == "crime":
        commit_crime(host, tc, ev["act"], ev["by"], ev.get("to"), what=ev.get("what") or "")
    elif ev["op"] == "pay":
        n = LAW.pay(save, ev["of"], PC, led)
        if n:
            tc.change_lines.append(f"{save.name(PC)}จ่ายค่าปรับให้{FACT.name_of(save, ev['of'])} {ITEMS.money_words(save.db, n)}")
        host.record({"tag": "v2_law", "turn": tc.turn, "op": "pay", "of": ev["of"], "paid": n,
                     "left": FACT.bounty(save.db, ev["of"], PC)})
    elif ev["op"] == "pardon":
        n = LAW.pardon(save, ev["of"], PC)
        tc.change_lines.append(f"{save.name(ev['who'])}ยกโทษให้ — {FACT.name_of(save, ev['of'])}ไม่ตามตัว{save.name(PC)}แล้ว")
        host.record({"tag": "v2_law", "turn": tc.turn, "op": "pardon", "of": ev["of"], "by": ev["who"], "was": n})


def power_op(host, tc, ev, states=None, collector=None):
    """6E · one power, used: pay its cost, roll the target's resistance, then open what the machine holds (with its
    source) or do what the part does — the Narrator gets it as [POWER] lines, never invented by a model."""
    save = tc.save
    who, pid, tgt = ev["who"], ev["id"], ev.get("target")
    p = POWERS.get(save.db, pid)
    POWERS.pay(save.db, who, pid, tc.now_after)
    nm, tn = save.name(who), (save.name(tgt) if tgt else "")
    rec = {"tag": "v2_power", "turn": tc.turn, "who": who, "id": pid, "target": tgt, "part": p["part"], "kind": p["kind"]}
    if POWERS.resisted(save, tc.seed, tc.turn, who, pid, tgt):
        tc.power_lines.append(f"{nm}ใช้{p.get('name', pid)}กับ{tn} แต่{tn}ต้านไว้ได้ — ไม่ได้อะไรเลย")
        host.record(dict(rec, ok=False, why="resisted"))
        return
    part, kind = p["part"], p["kind"]
    shown = []
    pe = POWERS.eff(save.db, p)                          # PEEK P3 · the type's effects (level · override)
    until = tc.now_after + int(pe.get("lasts_min") or 0)
    hm = f"{until // 60 % 24:02d}:{until % 60:02d}"
    if part == "sense" and kind == "mind":
        shown = POWERS.read_mind(save, who, tgt, tc.now_after, int(p.get("level") or 1))
        if tgt == PC:
            body = ", ".join(w for _l, w in tc.words.get(PC, [])) or "ปกติ"
            tc.power_lines.append(f"{nm}อ่านใจ{tn}: เห็นได้แค่สิ่งที่{tn}ตั้งใจทำตอนนี้ (\"{tc.player_input[:120]}\") และร่างกาย ({body}) "
                                  f"— ห้ามเขียนความรู้สึก/ความคิดอื่นของ{tn}")
        else:
            tc.power_lines.append(f"{nm}อ่านใจ{tn} (เขียนตรง ๆ ได้ว่า{nm}รับรู้สิ่งนี้): " + " · ".join(w for _s, w in shown))
            if who == PC:
                for src, _w in shown:
                    if src.startswith("secret:"):
                        _learn_secret(save, src[7:])
    elif part == "sense" and kind == "future":
        shown = POWERS.foresee(save, tc.now_after)
        tc.power_lines.append(f"นิมิตของ{nm} (คลุมเครือ เป็นภาพ ไม่ใช่คำบอกตรง ๆ · คือสิ่งที่จะเกิดถ้าไม่มีใครเปลี่ยน): "
                              + (" · ".join(w for _s, w in shown) or "ไม่เห็นอะไรชัด"))
        if POWERS.table(save.db).get("fate_fixed"):
            for cid, _w in shown:
                c = SCH.get(save.db, cid)
                if c and not c.get("foreseen"):
                    c["foreseen"] = True
                    SCH.save_card(save.db, c)
    elif part == "sense" and kind == "through":
        if pe.get("lasts_min"):                          # PEEK P3 · looking through the wall a while: a peep needs no door
            POWERS.set_on(save.db, who, pid, who, until, kind)
        shown = POWERS.see_through(save, tc.here_after, tc.now_after)
        tc.power_lines.append(f"{nm}มองทะลุ: " + (" · ".join(w for _s, w in shown) or "ไม่มีใครอยู่หลังกำแพง"))
        if who == PC:
            for src, _w in shown:
                if src.startswith("hidden:"):
                    ATLAS.learn(save, route=src[7:], t_min=tc.now_after)
    elif part == "move" and kind == "phase":             # PEEK P4 · through the wall into the next room
        tc.power_lines.append(f"{nm}เดินทะลุผนังเข้าไปใน{save.place_name(ev['to'])} (ไม่ต้องใช้ประตู)")
    elif part == "move":
        tc.power_lines.append(f"{nm}หายวับไปปรากฏที่{save.place_name(ev['to'])}ในพริบตา (ไม่มีการเดินทาง)")
    elif part == "self" and kind == "invisible":         # PEEK P4 · unseen a while: sound and touch still give them away
        POWERS.set_on(save.db, who, pid, who, until, kind)
        tc.power_lines.append(f"{nm}ล่องหน — ไม่มีใครมองเห็น{nm}จนถึง {hm} (ยังได้ยินเสียง/สัมผัสได้ · แตะตัวใครหรือโจมตี = หลุด): "
                              "คนในฉากไม่เห็น ไม่หันมาคุยด้วย ไม่ตอบ เว้นแต่ได้ยินเสียง")
    elif part == "act" and tgt == PC:                    # 14.4 · the body and the senses only — the choice is the player's
        tc.power_lines.append(f"{tn}: " + POWERS.table(save.db)["pc_body_words"].get(kind, "") + " — ห้ามเขียนว่าเขาตัดสินใจหรือรู้สึกอะไรนอกจากนี้")
    elif part == "act" and kind in ("sleep", "charm", "control", "forget"):
        power_mind(host, tc, who, pid, p, pe, tgt, kind, until, hm, states, collector)
    elif part == "act":
        k = POWERS.table(save.db)["act_emo"].get(kind)
        if k:
            if k[0] == "calm":
                save_write(save.db / "Actors" / tgt / "emo.json", {"held": []})
            else:
                EMO.set_from_cast(save.db, tgt, [(k[0], int(k[1]))], tc.now_after, save.actors.get(tgt))
            tc.power_lines.append(f"{tn}ถูกพลังของ{nm}: " + (EMO.word(k[0], int(k[1])) if k[0] != "calm" else "ใจสงบลงทันที"))
            if pe.get("lasts_min"):                      # PEEK P3 · calmed a while: looks around less
                POWERS.set_on(save.db, tgt, pid, who, until, kind)
            if pe.get("stops_act"):                      # PEEK P3 · frightened out of what they were at
                for e in [e for e in (LEWD.state(save.db, tgt).get("log") or [])[-1:]
                          if INTIM.solo_on(save.db, tgt, tc.now_after) or (int(e["at"]) <= tc.now_after <= int(e["at"]) + int(e["mins"]))]:
                    if e.get("caught") is None:
                        LEWD.interrupt(save, tgt, e, tc.now_after, tc.turn, by=who)
                        tc.power_lines.append(f"{tn}สะดุ้งหยุดสิ่งที่ทำอยู่กลางคัน (ยังไม่เสร็จ)")
    elif part == "talk":
        tc.power_lines.append(f"{nm}ส่งเสียงในใจถึง{tn} ({save.place_name(save.where(tgt))}) — ได้ยินแค่สองคน")
    elif part == "form":
        st = POWERS.state(save.db, who)
        f = ev.get("form") or None
        st["form"] = f
        if f:
            st["forms"][f] = (p.get("forms") or {}).get(f) or {}
        POWERS._save(save.db, who, st)
        here = [a for a in tc.present_after if a != who]
        if f:
            fact = KNOWS.add_fact(save.db, f"form:{who}:{f}", [who], f"{nm}แปลงร่างเป็น{(p.get('forms') or {}).get(f, {}).get('th', f)}", "big", tc.now_after, tc.turn)
            KNOWS.witness(save, fact, here, tc.now_after)     # who SAW the change knows the shape is them
            tc.power_lines.append(f"{nm}แปลงร่างเป็น: {st['forms'][f].get('looks', f)}" + (f" — ต่อหน้า {', '.join(save.name(a) for a in here)}" if here else ""))
        else:
            tc.power_lines.append(f"{nm}กลับคืนร่างเดิม")
    if tgt and tgt != who and POWERS.noticed(save, tc.seed, tc.turn, who, pid, tgt) and tgt != PC:
        REL.apply(save.db, tgt, who, POWERS.table(save.db)["detect_rel"], tc.now_after // 1440, tc.turn, why=f"รู้สึกว่าถูก{p.get('name', pid)}")
        tc.power_lines.append(f"{tn}รู้สึกตัวว่าถูกล่วงล้ำ")
        rec["noticed"] = True
    host.record(dict(rec, ok=True, shown=[s_ for s_, _w in shown]))


def _learn_secret(save, sid):
    """The PC read it in a mind: the secret's `known_by` now holds the PC (the machine's own registry, World/secrets.json)."""
    fp = save.db / "World" / "secrets.json"
    d = save_read(fp, {}) or {}
    rows = d.get("secrets") or []
    for r in rows:
        if r.get("id") == sid and PC not in (r.get("known_by") or []):
            r["known_by"] = list(r.get("known_by") or []) + [PC]
            save_write(fp, {"secrets": rows})
            save.secrets = rows
            return True
    return False


def _on_page(card, turn) -> bool:
    """`done` on a beat placed on an EARLIER turn = the Auditor read that turn's prose and it is there."""
    return int(((card or {}).get("placed") or {}).get("turn") or turn) < int(turn)


def _carried(tc, card) -> bool:
    """The event leaves its people at `to`: has the PC been brought there (this turn included)?"""
    to = (card or {}).get("to")
    return not to or bool(card.get("carried")) or to in ATLAS.chain(tc.save, getattr(tc, "here_after", None) or tc.here)


def appt_op(host, tc, ev):
    """6B · one `appt` label, applied (checked at ③: the minute is the machine's `_due`)."""
    db, op = tc.save.db, ev["op"]
    if op in ("new", "propose"):
        if ev.get("_same"):                              # anti-clutter ② ⑤ · the same owner and thing: the card moves
            SCH.move(db, ev["_same"], ev["_due"], tc.now_after, tc.turn, "same thing again", what=ev["what"])
            if ev.get("sort") and (had := SCH.get(db, ev["_same"])) and had.get("sort") != ev["sort"]:
                SCH.save_card(db, dict(had, sort=ev["sort"]))
            r = {"id": ev["_same"], "moved": True}
        else:
            who = ev.get("who") or "world"
            chars = sorted({who, *[a for a in ev.get("present") or []]} - {"world"})   # ④ · who knows = who is here
            c = SCH.create(db, kind="promise" if op == "new" else ev["kind"], owner=who, what=ev["what"], now_min=tc.now_after,
                           turn=tc.turn, due_min=ev["_due"], knows={"pc": True, "chars": chars}, source="appt" if op == "new" else "propose",
                           on_due={"via": "any", "text": ev.get("text") or ""}, seed=tc.seed, sort=ev.get("sort"))
            r = {"id": c["id"], "new": True}
    elif op in ("move", "defer"):
        SCH.move(db, ev["id"], ev["_due"], tc.now_after, tc.turn, op)
        r = {"id": ev["id"]}
    elif op == "cancel":
        SCH.finish(db, ev["id"], "cancelled", tc.now_after, tc.turn)
        r = {"id": ev["id"]}
    elif (SCH.get(db, ev["id"]) or {}).get("plot") and not (
            op == "done" and _on_page(SCH.get(db, ev["id"]), tc.turn) and _carried(tc, SCH.get(db, ev["id"]))):
        SCH.place(db, ev["id"], tc.now_after, tc.turn, f"{ev.get('when') or ''} {ev.get('via') or ''}".strip() or op)
        r = {"id": ev["id"], "placed": True}             # PLOTFIX · a story beat closes when the page is seen to hold it
    else:                                                # land · done
        SCH.finish(db, ev["id"], "done", tc.now_after, tc.turn, f"{ev.get('when') or ''} {ev.get('via') or ''}".strip() or op)
        r = {"id": ev["id"]}
    host.record({"tag": "v2_appt", "turn": tc.turn, "op": op, **r})


def stay_put(host, tc):
    """6A live run a (T16): the PC's move sat on the roll's ok path, the roll went the other way — and the shared end beat
    still said "he stands inside the town wall". A move the plan meant for the PC that does not happen this turn (refused
    by the way · on the path not taken · to a place the PC never heard of) → the machine's end beat: still here."""
    ch = tc.checked
    meant = [ev for p in ("always", "ok", "fail") for ev in ch["labels"][p] if ev.get("t") == "move" and ev.get("who") == PC]
    gone = any(ev.get("t") == "move" and ev.get("who") == PC for p in ("always", tc.path) for ev in ch["labels"][p])
    tried = [r for r in ch["rejected"] if r.get("t") == "move" and ("refused:travel" in str(r.get("why"))
                                                                    or "does not know" in str(r.get("why")))]
    if gone or not (meant or tried):
        return
    to = next((ev["to"] for ev in meant), "")
    tc.plan["beats"]["end"] = ATLAS.table(tc.save.db)["stay_th"].format(
        who=tc.save.name(PC), here=tc.save.place_name(tc.here), to=tc.save.place_name(to) if to else "ที่หมาย")
    host.record({"tag": "v2_stay_put", "turn": tc.turn, "to": to, "why": "path" if meant else "refused"})


def promote(host, tc, ev):
    """5A.1 · an extra becomes someone the world keeps. NPCGEN N2: the card is npcgen's (a crowd slot's locks + what the label
    states) — written here, in the turn, after the s0 checkpoint (an undo takes the person away with it)."""
    save = tc.save
    from . import npctouch as NT
    if ev.get("_shadow_miss"):                           # LIVINGWORLD W1 · the label named a regular who is not here (or already met): the old road
        host.record({"tag": "v2_promote_shadow_miss", "turn": tc.turn, "sid": ev["_shadow_miss"], "id": ev["id"], "place": tc.here})
    from .dedupe import FOREIGN
    nm = str(ev.get("name") or "")
    if any("ก" <= ch <= "๙" for ch in nm) and FOREIGN.search(nm):    # SIAMFIX 12-29 · "เบรนเดนбург": half a name in another script stayed on the card for good
        ev = dict(ev, name=" ".join(FOREIGN.sub("", nm).split()) or nm)
    slot = NT.norm_slot(ev.get("crowd"))
    if slot.startswith("sh"):
        return promote_shadow(host, tc, ev, slot)
    had = NT.actor_for(save, NT.seed_key(tc.here, slot)) if slot else None
    if had:                                              # the same crowd person touched again = the same person, never a second
        host.record({"tag": "v2_promote_dup", "turn": tc.turn, "id": had, "wanted": ev["id"]})
        return
    try:
        from . import realfolk as RF                     # REALFOLK 12-30 · somebody who truly lived: nothing is drawn, the records fill the card
        files = RF.bare(save, ev["id"], ev, tc.here, tc.turn) if RF.is_real(save.db, ev) else \
            NT.build(save, ev["id"], ev, tc.here, tc.now_min, tc.turn, present=tc.present)
        card = files["identity.json"]
        if card.get("age") is not None:
            card["age_at"] = int(tc.now_min)              # AGEAT 12-29 · the age is the one they have today
        NT.write_card(save.db, ev["id"], files)
    except Exception as e:                               # a maker that fails must not cost the turn: the old five-field card
        host.record({"tag": "v2_promote_gen_fail", "turn": tc.turn, "id": ev["id"], "why": f"{type(e).__name__}: {e}"[:200]})
        card = {"id": ev["id"], "name": ev["name"], "role": ev["role"], "sex": ev["sex"], "src": "born", "turn": tc.turn,
                **({"age": int(ev["age"]), "age_at": int(tc.now_min)} if str(ev.get("age", "")).isdigit() else {})}
        save_write(save.db / "Actors" / ev["id"] / "identity.json", card)
        if ev.get("signature"):
            LOOKS.save(save.db, ev["id"], {"signature": [ev["signature"]]})
    save.actors[ev["id"]] = card
    save.set_where(ev["id"], tc.here_after or tc.here)
    if ev.get("told", True) is not False:
        RV.learn(save.db, ev["id"], "name", ev["name"], tc.turn, truth=ev["name"])
        tc.revealed.append(ev["id"])
    ITEMS.log_born(save.db, [{"what": "person", "id": ev["id"], "name": ev["name"], "role": ev["role"], "turn": tc.turn}])
    tc.present_after = save.present(tc.here_after)
    tc.change_lines.append(f"{ev['role']}คนนั้นชื่อ{ev['name']}" if ev.get("told", True) is not False else f"{ev['role']}คนนั้นยังอยู่ในฉาก")
    host.record({"tag": "v2_promote", "turn": tc.turn, "id": ev["id"], **({"crowd": slot} if slot else {})})


def promote_shadow(host, tc, ev, sid):
    """LIVINGWORLD W1 · a regular of this place becomes a person: shadow.touch writes the card (npcgen, the slot's own role),
    inside the turn after the s0 checkpoint — an undo takes the card away. The label's name/role/sex never overwrite it;
    the actor id IS the sid. The tail is promote()'s: the name is told, the change line, the born log, who is here."""
    from . import shadow as SH
    save = tc.save
    if sid not in {r["sid"] for r in SH.at(save, tc.here)}:      # a second promote of the same sid in one turn (or after a touch)
        host.record({"tag": "v2_promote_dup", "turn": tc.turn, "id": sid, "wanted": ev["id"]})
        return
    aid = SH.touch(save, sid, tc.turn, now_min=tc.now_min)
    card = save.actors[aid]
    name, role = card.get("name") or ev["name"], card.get("role") or ev["role"]
    if ev.get("name") and ev["name"] != name:
        host.record({"tag": "v2_promote_shadow_name_kept", "turn": tc.turn, "id": aid, "label": ev["name"], "kept": name})
    save.set_where(aid, tc.here_after or tc.here)
    if ev.get("told", True) is not False:
        RV.learn(save.db, aid, "name", name, tc.turn, truth=name)
        tc.revealed.append(aid)
    ITEMS.log_born(save.db, [{"what": "person", "id": aid, "name": name, "role": role, "turn": tc.turn}])
    tc.present_after = save.present(tc.here_after)
    tc.change_lines.append(f"{role}คนนั้นชื่อ{name}" if ev.get("told", True) is not False else f"{role}คนนั้นยังอยู่ในฉาก")
    host.record({"tag": "v2_promote", "turn": tc.turn, "id": aid, "crowd": sid, "shadow": sid})


def dose_op(host, tc, ev, led):
    """SUBSTANCE B3 · the dose is laid on the receiver's body; the giver's hand gives up one. The Narrator hears the sign
    only — never a number, and never the player's own words/choices."""
    from . import subs as SB
    save, who, to = tc.save, ev["who"], ev["to"]
    kind = led.kind(ev["item"]) or {}
    sid = str(kind.get("substance") or "")
    d = SB.get(save.db, sid) if sid else None
    if not d:
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "dose", "why": "not a drug", "path": "apply"})
        return
    if led.count(who, ev["item"]) > 0:
        led.consume(who, ev["item"], 1, why="dose")
    r = SB.dose(save.db, to, sid, tc.now_after, by=who, how=ev.get("how") or "drink", item=ev["item"])
    if not r.get("ok"):
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": "dose", "why": r.get("why"), "path": "apply"})
        return
    tc.change_lines.append(f"{save.name(who)}ให้{save.name(to)}ใช้{kind.get('name') or ev['item']}")
    row = {"who": to, "id": sid, "name": d.get("name") or sid, "sign": d.get("sign") or "",
           "kind": d.get("kind") or "", "overdose": bool(r.get("overdose")), "by": who,
           "pc_inhibitor": to == PC and (d.get("kind") == "inhibitor")}
    tc.substance_lines = getattr(tc, "substance_lines", []) + [row]
    until = int((r.get("entry") or {}).get("until") or 0)
    b = H._badge(tc, to, "💊", f"{row['name']} — ฤทธิ์จนถึง {until // 60 % 24:02d}:{until % 60:02d}")
    if b:
        tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [b]
    host.record({"tag": "v2_substance", "turn": tc.turn, **row})


def goods_op(host, tc, bc, led, op, states, collector):
    """④ · an item/trade label run on the real ledger (the same function that checked it in ③)."""
    try:
        out = (GOODS.run_item if op[0] == "item" else GOODS.run_trade)(op[1], led, bc)
        if op[0] == "item" and op[1].get("op") == "earn":
            GOODS.note_pay(tc.save.db, op[1]["who"], op[1]["n"], tc.turn)
    except ITEMS.Refuse as r:                    # the checked path and the real one disagree — a bug to see, not hide
        host.record({"tag": "beat_ev_rejected", "turn": tc.turn, "t": op[0], "why": f"apply:{r.code}", "path": "apply"})
        return
    tc.change_lines.append(out["line"])
    sub = out.get("substance") or None                 # SUBSTANCE B2 · the onset is said to the Narrator once
    if sub:
        who = op[1].get("who")
        tc.substance_lines = getattr(tc, "substance_lines", []) + [
            {"who": who, "id": sub["id"], "name": sub["name"], "sign": sub.get("sign") or "",
             "kind": sub.get("kind") or "", "overdose": bool(sub.get("overdose"))}]
        _u = int(sub.get("until") or 0)
        if _u:
            _b = H._badge(tc, who, "💊", f"{sub['name']} — ฤทธิ์จนถึง {_u // 60 % 24:02d}:{_u % 60:02d}")
            if _b:
                tc.unlock_floats = (getattr(tc, "unlock_floats", None) or []) + [_b]
        host.record({"tag": "v2_substance", "turn": tc.turn, "who": who, **sub})
    tc.shown += out.get("shown") or []
    tc.money_shown |= bool(out.get("money"))
    for who, link in out.get("events") or []:
        if who in states:
            bodies.apply(tc.save.db, states[who], link, tc.seed, collector)


def rel_effects(host, tc):
    """5C.2 · how people feel about each other moves — once the turn's labels have run (④):
    ① the Auditor's `rel` labels (what happened, from the catalog) — witnesses here feel a share toward `to`
    ② the machine's own catches where a rule backs them: a thing given (receiver → giver: help) · a wound with `by`
       (the hurt one → `by`: harm) — skipped for a pair that already has a `rel` label this turn
    ③ meeting + time together: an NPC in the cast with words or deeds meets the one they act toward (their `to`,
       else the PC) — once a day that is time_together. PC → anyone is never kept (the player feels for the PC)."""
    save, day = tc.save, tc.now_after // 1440
    here = [a for a in dict.fromkeys(list(tc.present_after) + [c["id"] for c in tc.plan["cast"] if c.get("id")])
            if a in save.actors and a != PC]
    done = set()

    def fire(frm, to, ev, why, src):
        if frm == PC or frm == to or (frm, to) in done:
            return
        done.add((frm, to))
        moved = REL.apply(save.db, frm, to, ev, day, tc.turn, why, witnesses=[w for w in here if w not in (frm, to)])
        CIRCLE.ease(save, frm, to, ev)                   # TRUEHEART 12-27 · what heals a hurt about sharing
        shifted = PERSONA.shift(save.db, frm, ev, bodies.race_of(save.actors.get(frm), save.db))   # 5D.1 · slowly
        if to == PC and REL.events()[ev].get("mature") and INTIM.mature(save):
            step = INTIM.shift_sharing(save.db, frm, ev)   # เจ้านาย 10-02 · a harem agreed (or refused) moves the acceptance
            if step:
                host.record({"tag": "v2_sharing", "turn": tc.turn, "who": frm, "ev": ev, "step": step, "now": INTIM.sharing(save, frm)})
        H.fact_of(tc, frm, to, ev)
        if shifted:
            host.record({"tag": "v2_persona_shift", "turn": tc.turn, "who": frm, "ev": ev, "moved": {k: str(v) for k, v in shifted.items()}})
        host.record({"tag": "v2_rel", "turn": tc.turn, "from": frm, "to": to, "ev": ev, "src": src,
                     "moved": {w: {k: str(v) for k, v in m.items()} for w, m in moved.items()}})
        words = H.rel_change_words(moved.get(frm) or {}, save.db, frm, to, day)
        if words:
            tc.change_lines.append(f"{save.name(frm)}→{save.name(to)}: {words}")

    labels = tc.checked["labels"]["always"] + tc.checked["labels"][tc.path]
    for ev in labels:
        if ev.get("t") == "rel":
            fire(ev["from"], ev["to"], ev["ev"], ev.get("why") or "", "label")
    for c in tc.plan["cast"]:                          # the cast's rel slot (5C run a/b: labels alone came 0-2 of 9)
        if c.get("rel") and c.get("id") in here:
            to = c.get("to") if c.get("to") in save.actors or c.get("to") == PC else PC
            fire(c["id"], to, c["rel"], (c.get("do") or "")[:80], "cast")
    for ev in labels:
        if ev.get("t") == "wound" and ev.get("by") and (ev["who"] in save.actors or ev["who"] == PC):   # STATFREEZE 12-21 · a nameless victim feels nothing in the books
            fire(ev["who"], ev["by"], "harm", "", "wound")
    for op in tc.ops:
        if op[0] == "item" and op[1].get("op") == "give" and op[1].get("to") in save.actors:
            fire(op[1]["to"], op[1]["who"], "help", f"ได้ {op[1].get('what')}", "give")
    for c in tc.plan["cast"]:
        a = c.get("id")
        if a in here and (c.get("say") or c.get("do")):
            to = c.get("to") if c.get("to") in save.actors and c.get("to") != a else PC
            REL.together(save.db, a, to, day, tc.turn)
            if to != PC and to in here:
                REL.together(save.db, to, a, day, tc.turn)
