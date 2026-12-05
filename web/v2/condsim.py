"""v2 LOOPWING LW2 (10-18) · the condition simulator — "when does this really come on?", answered by the MACHINE.

เจ้านาย 10-18: the PC's "เสียงทุ้ม" mark (now.act ≠ "") came on while she used her hand or mouth on him, and an unlock
"มือ หรือ ปาก หรือ เซ็กซ์ ครบ 2" read count.sex — which counts every finish, hand and mouth too. Nobody could see that
before playing. This plays the condition against the real catalogs instead of guessing:

    · a condition reading this turn's events (now.*) → every act of the sex catalog × the owner giving / receiving ×
      no climax / climax #1 / #2 / #3 → on or off (marks.now_events + cond.ev — the very functions a turn runs)
    · a condition reading count.* → the counts played from zero, one finish at a time, per act → "on after hand 2 · …"
      (PCACT 10-19: count.sex.give/get.<act> → each act from both sides — "ปาก (เขาเป็นฝ่ายรับ) 3 ครั้ง")
    · anything else → the condition's own words (cond.words) and whether it is true now

The Wingman's skills put the summary in their notes, the loop checks the author's words against it, the 📊 sheet shows
it on a button. Nothing is written — a fresh mem per evaluation, the counts are a dict on the Cx."""
from . import cond as C, intim as IN, marks as MK, vars as V

PEAKS = ((0, "ไม่เสร็จ"), (1, "เสร็จครั้งที่ 1"), (2, "เสร็จครั้งที่ 2"), (3, "เสร็จครั้งที่ 3"))
COUNT_ACTS = ("hand", "oral", "sex", "anal")
COUNT_MAX = 12
COUNT_MAX_HARD = 60          # PLANSHORT · a condition naming ≥20 is played to 20, not called impossible at 12
# PLANSHORT · what a played scene cannot decide: the player's own words, a bigger scene than the two of us, events
# only a turn's tally knows. A condition reading these is NEVER called impossible — the sim simply did not see it.
LIMIT_PATHS = {
    "now.condom": "การใส่/ถอดถุงยางมาจากคำผู้เล่น",
    "now.ev.": "เหตุการณ์ที่ถูกนับในเทิร์น (sim ไม่มี tally)",
    "now.watchers": "จำนวนคนดูขึ้นกับขนาดฉาก",
    "now.partners": "จำนวนคู่ขึ้นกับขนาดฉาก",
    "now.depth": "ความลึกขึ้นกับประสบการณ์และขนาด (เปลี่ยนได้)",
    "now.depth_zone": "ความลึกขึ้นกับประสบการณ์และขนาด (เปลี่ยนได้)",
    "now.bulge": "ความนูนขึ้นกับขนาด/น้ำหลั่ง (เปลี่ยนได้)",
    "now.bulge_level": "ความนูนขึ้นกับขนาด/น้ำหลั่ง (เปลี่ยนได้)",
}
RUNGS = ("peak-held", "peak-undone", "ahegao")


def _leaves(node) -> list:
    """Every plain {"v": …} comparison in an expression (the same walk cond.py does, kept local: no import cycle)."""
    out = []

    def walk(n):
        if isinstance(n, dict):
            if "v" in n:
                out.append(n)
            for k in ("all", "any", "seq"):
                for x in n.get(k) or []:
                    walk(x)
            for k in ("not", "hold", "within", "rise", "fall"):
                if isinstance(n.get(k), dict):
                    walk(n[k])
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(node)
    return out


def open_values(when, save, who, toward=None, now_min=0) -> list:
    """PLANSHORT · the plain values a condition still waits on (corrupt ≥ 30 while it is 20). A value rises and falls
    in play, so a mark held back by one is not "never" — only "not yet" — and the sim must not call it dead."""
    cx = V.Cx(save, now_min)
    out = []
    for leaf in _leaves(when):
        p = str(leaf.get("v") or "")
        if not p or p.startswith("now.") or p.startswith("count.") or p.startswith("mark.") \
                or p.startswith("unlock.") or p.startswith("here.") or p in ("alone", "scene.intimate") \
                or p in ("scene.since_act",) or p.startswith("scene.with."):
            continue
        try:
            if C.ev(cx, leaf, who, toward, {}) is not True:
                out.append(p)
        except Exception:
            pass
    return sorted(set(out))


# what a climax LOOKS like (PEAKSTYLE's words without the generic "เสร็จ/ถึงจุด" every climax mark says)
STYLE_WORDS = ("หลั่ง", "พุ่ง", "ฉีด", "squirt", "น้ำแตก", "แตกใน", "ปริมาณ", "ล้นออก", "ทะลัก", "น้ำเชื้อ", "น้ำกาม", "cum")
KEY_ACTS = ("kiss", "hand", "oral", "sex", "anal")      # the ones an author names ("ตอนทำมือหรือปาก")


def _partner(save, who, toward=None, when=None) -> str:
    """Who the scenes are played with: the condition's `toward`, else the PC (an NPC's mark) / the first adult NPC of
    another sex (the PC's mark), else any NPC. PLANSHORT: a condition about being taken deep / seeded needs a partner
    who HAS a size — when the picked one has none (a woman for a man's mark) the sim plays the one who does."""
    if toward and toward != "*" and (toward == "pc" or toward in save.actors) and toward != who:
        return toward
    if who != "pc":
        pick = "pc"
    else:
        sx = (save.actors.get("pc") or {}).get("sex")
        npcs = [a for a in save.npcs() if a != who]
        pick = next((a for a in npcs if (save.actors.get(a) or {}).get("sex") not in (None, sx)), npcs[0] if npcs else "")
    if when is not None and any(str(p) in ("now.depth", "now.depth_zone", "now.bulge", "now.bulge_level", "now.cum")
                                for p in C.paths_in(when)):
        from . import intim as IN
        def has(x):
            return bool(x) and x != who and bool(IN.size_of(IN.body(save.db, x), (save.actors.get(x) or {}).get("sex"))) \
                and x in save.actors
        if not has(pick):
            others = [a for a in list(save.npcs()) + ["pc"] if has(a)]
            if others:
                pick = others[0]
    return pick


def _uses_now(node) -> bool:
    return any(str(p).startswith("now.") for p in C.paths_in(node))


def _uses_count(node) -> bool:
    return any(str(p).startswith("count.") for p in C.paths_in(node))


def limits(when) -> list:
    """PLANSHORT · [(path, why)] the parts of a condition a played scene cannot decide. A "never" is never claimed
    over one of these: the sim did not see it, it did not prove it impossible (live: `now.ev.*`/`now.condom` marks were
    called dead because the sim passed an empty tally and no player words)."""
    out = []
    for p in C.paths_in(when):
        for pre, why in LIMIT_PATHS.items():
            if str(p).startswith(pre):
                out.append((str(p), why))
                break
    return list(dict.fromkeys(out))


def _judge_mem(when) -> dict:
    """A 🟡 judge is a model's call — the sim assumes a yes, so "can it ever fire" answers the machine's part and a
    model-judged mark is never called dead for the machine's own silence."""
    mem = {}
    for key, _text in C.judges(when):
        mem.setdefault("judge", {})[key] = 1
    return mem


def _rungs(when) -> list:
    """The climax rungs a condition names — else all three (a comparison is about the word it compares to)."""
    named = []

    def walk(n):
        if isinstance(n, dict):
            if n.get("v") == "now.rung":
                for k in ("eq", "in"):
                    v = n.get(k)
                    named.extend([v] if isinstance(v, str) else [str(x) for x in v or []])
            for v in n.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(when)
    out = [r for r in dict.fromkeys(named) if r in RUNGS]
    return out or (list(RUNGS) if any(str(p) == "now.rung" for p in C.paths_in(when)) else [""])


def _depth_label(save, lab: dict, now_min: int, turn: int = 1) -> dict:
    """PLANSHORT · the same label with what a turn would compute about depth · bulge · cum · condom — the machine's own
    numbers (depth.attach with write=False), so a mark reading now.depth/now.cum is not called dead."""
    from . import depth as DP, intim as IN
    lab = dict(lab or {})
    try:
        act = IN.act_id(lab.get("act")) or lab.get("act")
        if not act or not DP.kind_of(act):
            return lab
        ev = dict(lab, act=act)
        rl = IN.roles(save, ev)
        takes = dict(IN.fit_pairs(save, ev))
        fit = {}
        for me, other in takes.items():
            osz = IN.size_of(IN.body(save.db, other), (save.actors.get(other) or {}).get("sex")) if other else None
            if osz:
                fit[me] = {"of": other, "size": osz}
        males = [a for a in dict.fromkeys([lab.get("who"), lab.get("with")])
                 if a and (save.actors.get(a) or {}).get("sex") == "male"]
        out = {"act": act, "roles": rl, "fit": fit, "peaked": males[:1], "chain": {}, "cum": {}, "condom": {}}
        DP.attach(save, ev, out, "", turn, now_min=now_min, write=False)
        lab["fit"] = out.get("fit") or {}
        if out.get("cum"):
            lab["cum"] = out["cum"]
        if out.get("condom"):
            lab["condom"] = out["condom"]
    except Exception:
        pass
    return lab



def _peaks(when) -> tuple:
    """MKUL MK4b · the climaxes played: 0-3, or up to the run number the condition names (+1) — a ladder's ≥4/≥5 rung was
    called 'never on' because only #1-#3 were played."""
    n = MK._chain_floor(when) or 0
    top = max(3, min(9, int(n) + 1))
    return tuple((i, "ไม่เสร็จ" if i == 0 else f"เสร็จครั้งที่ {i}") for i in range(0, top + 1))


def scenarios(save, who, partner, peaks=PEAKS) -> list:
    """[{act, role, peak, labels}] — every act × the owner's side of it (deduped by what the act is FOR the owner: the
    penetrative ones are decided by the bodies, not by the label's order) × the climax states.
    PLANSHORT · plus the PLAIN turns a mark can name (`now.act eq ""` · no act this turn): with the partner here and
    alone — the old sim only ever played an act, so every "not during an act" mark was called dead."""
    out, seen = [], set()
    out.append({"act": "", "role": "", "peak": 0, "labels": [],
                "present": list(dict.fromkeys([who] + ([partner] if partner else []))), "plain": True})
    if partner:
        out.append({"act": "", "role": "", "peak": 0, "labels": [], "present": [who], "plain": True})
    for act in IN.acts():
        if act == "solo":
            orders = [{"who": who, "with": who, "act": act, "consent": "willing"}]
        elif not partner:
            continue
        else:
            orders = [{"who": who, "with": partner, "act": act, "consent": "willing"},
                      {"who": partner, "with": who, "act": act, "consent": "willing"}]
        for lab in orders:
            r = IN.roles(save, lab).get(who)
            if not r:
                continue
            role = "both" if r["give"] and r["get"] else "give" if r["give"] else "get"
            if (act, role) in seen:
                continue
            seen.add((act, role))
            for n, _th in peaks:
                out.append({"act": act, "role": role, "peak": n, "labels": [lab]})
    return out


def _eval_now(save, who, when, toward, sc, now_min):
    """One played scenario → would the condition be true. PLANSHORT: the scene is played as a turn builds it —
    the rung it names, the depth/bulge/cum a turn would compute, who is in the room, and a judge assumed to say yes."""
    labels = [_depth_label(save, lab, now_min) for lab in sc["labels"]] if sc.get("labels") else []
    present = sc.get("present") or list(dict.fromkeys([who] + [x for lab in labels for x in (lab.get("who"), lab.get("with")) if x]))
    mem = _judge_mem(when)
    rungs = _rungs(when)
    for rung in rungs:
        outs = [{"peaked": [who], "chain": {who: sc["peak"]}, "rungs": ({who: rung} if rung else {})}] if sc["peak"] else []
        ne = MK.now_events(save, outs, {}, labels, present)
        cx = V.Cx(save, now_min)
        cx.now_ev = ne
        cx.here_sim = present
        cx.scene_sim = bool(labels) or len(present) > 1      # PLANSHORT P5 · the scenario IS an intimate scene
        if _uses_count(when):                     # MKUL MK2b · a run from a fresh start: climax #k of the day has k-1
            k = max(0, int(sc["peak"]) - 1)       # counted before it (this turn's own is counted after the marks)
            cx.sim_counts = {"sex": k, f"sex.{sc['act']}": k, "sex.peak": k, f"sex.peak.{sc['act']}": k,
                             **({f"sex.{sc['role']}.{sc['act']}": k} if sc["role"] in ("give", "get") else {})}
        try:
            if C.ev(cx, when, who, toward, dict(mem)) is True:
                return True
        except Exception:
            return False
    return False


ROLE_TH = {"give": "ให้", "get": "รับ", "both": "ทั้งคู่"}


def act_words(act, role, save=None, who=None) -> str:
    sp = IN.act_spec(act)
    sx = (save.actors.get(who) or {}).get("sex") if save is not None and who else None
    th = sp.get("th") or act
    if role == "get" and sx:
        th = IN.act_th(act, sx)
    return f"{th} ({'เป็นฝ่าย' + ROLE_TH[role] if role != 'both' else 'ทั้งคู่'})"


def _peak_words(ns: set, top: int = 3) -> str:
    if ns == set(range(0, top + 1)):
        return ""
    if ns == set(range(1, top + 1)):
        return "ตอนเสร็จ"
    if ns and min(ns) >= 1 and ns == set(range(min(ns), top + 1)):
        return f"ตอนเสร็จครั้งที่ {min(ns)} ขึ้นไป"
    if ns == {0}:
        return "เฉพาะตอนยังไม่เสร็จ"
    return "เฉพาะ " + " · ".join("ไม่เสร็จ" if n == 0 else f"เสร็จครั้งที่ {n}" for n in sorted(ns))


def now_table(save, who, when, toward=None, now_min=0) -> dict:
    """→ {partner, rows: [{act, role, words, peaks: [n…]}], fires: set((act, role, n)), text} — the on/off table."""
    partner = _partner(save, who, toward, when)
    rows, fires = {}, set()
    plain = False
    pk = _peaks(when)
    top = pk[-1][0]
    for sc in scenarios(save, who, partner, pk):
        if sc.get("plain"):                          # PLANSHORT · a turn with no act at all (now.act eq "")
            try:
                if _eval_now(save, who, when, toward, sc, now_min):
                    plain = True
                    fires.add(("", "", 0))
            except Exception:
                pass
            continue
        k = (sc["act"], sc["role"])
        rows.setdefault(k, {"act": sc["act"], "role": sc["role"], "words": act_words(sc["act"], sc["role"], save, who), "peaks": []})
        try:
            ok = _eval_now(save, who, when, toward, sc, now_min)
        except Exception:
            ok = False
        if ok:
            rows[k]["peaks"].append(sc["peak"])
            fires.add((sc["act"], sc["role"], sc["peak"]))
    on = [r for r in rows.values() if r["peaks"]]
    off = [r for r in rows.values() if not r["peaks"]]
    lim = limits(when)
    lim = lim + [(p, "ค่ายังไม่ถึงตอนนี้ (เปลี่ยนได้ระหว่างเล่น)") for p in open_values(when, save, who, toward, now_min)]
    judge = bool(C.judges(when))
    if not on and plain:
        text = "ติดในเทิร์นที่ไม่ได้มีท่า (ฉากปกติ · ไม่ใช่ตอนทำ) — ไม่ติดในฉากท่าไหนเลย"
    elif not on:
        # PLANSHORT · a "never" needs proof. Over a path the sim cannot play it says only what it saw.
        text = ("ไม่ติดในฉากใกล้ชิดแบบไหนเลย — แต่เงื่อนไขอ่านค่าที่จำลองไม่ได้: " +
                " · ".join(f"{p} ({why})" for p, why in lim)) if lim else "ไม่ติดในฉากใกล้ชิดแบบไหนเลย"
    else:
        groups = {}
        for r in on:
            groups.setdefault(_peak_words(set(r["peaks"]), top), []).append(r)
        parts = []
        for pw, rs in groups.items():
            when_ = pw or "ตลอดที่ทำ"
            if len(groups) == 1 and len(rs) > len(off):      # nearly everything: say what it is NOT
                parts.append(f"{when_} ในทุกท่า ({len(rs)} แบบ ทั้งเป็นฝ่ายให้และฝ่ายรับ)" + (
                    " ยกเว้น " + " · ".join(r["words"] for r in off) if off else ""))
            else:
                parts.append(f"{when_}: " + " · ".join(r["words"] for r in rs))
        text = "ติด → " + " | ".join(parts)
        if off and not (len(groups) == 1 and len(on) > len(off)):
            if len(off) > len(on):                         # few on: name the ones an author asks about, count the rest
                key = [r["words"] for r in off if r["act"] in KEY_ACTS]
                text += f"  ✗ ท่าอื่นไม่ติด ({len(off)} แบบ)" + (" เช่น " + " · ".join(key) if key else "")
            else:
                text += "  ✗ ไม่ติด → " + " · ".join(r["words"] for r in off)
    if judge:
        text += " · 🟡 ส่วนที่ผู้ตรวจตัดสิน — จำลองถือว่าตอบใช่ (ติดได้เมื่อเรื่องไปถึง)"
    return {"partner": partner, "rows": list(rows.values()), "fires": fires, "text": text,
            "limited": lim, "judge": judge, "plain": plain,
            "proven_dead": (not on) and not plain and not lim and not judge}


def _count_ceiling(when) -> int:
    """PLANSHORT · the largest number a count.* condition names — the sim plays at least that far (a ≥20 unlock was
    called "never" at 12). Capped at COUNT_MAX_HARD so one condition cannot make a save slow."""
    mx = COUNT_MAX

    def walk(n):
        nonlocal mx
        if isinstance(n, dict):
            if str(n.get("v", "")).startswith("count."):
                for k in ("gte", "gt", "eq"):
                    try:
                        if k in n:
                            mx = max(mx, int(n[k]) + (1 if k == "gt" else 0))
                    except (TypeError, ValueError):
                        pass
            for v in n.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(n, list):
            for x in n:
                walk(x)
    walk(when)
    return min(COUNT_MAX_HARD, mx)


def count_limits(when) -> list:
    """PLANSHORT · what a count run cannot decide: an event other than the sex finishes it plays, another unlock's
    state, or this turn's own events."""
    out = []
    for p in C.paths_in(when):
        s = str(p)
        if s.startswith("count.") and not (s == "count.sex" or s.startswith("count.sex.")):
            out.append((s, "การนับชนิดอื่นที่ sim ไม่ได้ไล่"))
        elif s.startswith("unlock."):
            out.append((s, "ขึ้นกับปลดล็อกอื่นว่าติดแล้วหรือยัง"))
        elif s.startswith("now."):
            out.append((s, "เหตุการณ์เฉพาะเทิร์น"))
    return list(dict.fromkeys(out))


def count_table(save, who, when, toward=None, now_min=0) -> dict:
    """→ {after: {act: n | None}, now: True|False|None, text} — the counts played from zero, one finish at a time, all
    with one act (and its own climax each time: TIMES counts the man finishing)."""
    after = {}
    top = _count_ceiling(when)                     # PLANSHORT · play as far as the condition asks, not only 12
    # PCACT 10-19 · a condition on WHO gave it (count.sex.give/get.<act>): each act played from both sides
    sides = ("give", "get") if any(str(p).startswith(("count.sex.give.", "count.sex.get.")) for p in C.paths_in(when)) else (None,)
    for act in COUNT_ACTS:
        for sd in sides:
            key = f"{act}.{sd}" if sd else act
            after[key] = None
            for n in range(1, top + 1):
                sim = {"sex": n, f"sex.{act}": n, "sex.peak": n, f"sex.peak.{act}": n, **({f"sex.{sd}.{act}": n} if sd else {})}
                cx = V.Cx(save, now_min)
                cx.sim_counts = sim
                try:
                    if C.ev(cx, when, who, toward, _judge_mem(when)) is True:
                        after[key] = n
                        break
                except Exception:
                    break
    spread = {}                                    # MKUL MK2b · a count with days: the same finishes one a day
    if any(isinstance(x, dict) and x.get("days") for x in _count_nodes(when)):
        for act in COUNT_ACTS:
            spread[act] = None
            for n in range(1, top + 1):
                cx = V.Cx(save, now_min)
                cx.sim_counts = {"sex": n, f"sex.{act}": n, "sex.peak": n, f"sex.peak.{act}": n}
                cx.sim_spread = True
                try:
                    if C.ev(cx, when, who, toward, _judge_mem(when)) is True:
                        spread[act] = n
                        break
                except Exception:
                    break
    cx = V.Cx(save, now_min)
    try:
        now = C.ev(cx, when, who, toward, {})
    except Exception:
        now = None
    names = {"hand": "มือ", "oral": "ปาก", "sex": "สอดใส่ (เซ็กซ์)", "anal": "ทางหลัง"}
    side_th = {"give": " (เขาเป็นฝ่ายให้)", "get": " (เขาเป็นฝ่ายรับ)"}
    nm = lambda k: names[k.split(".")[0]] + (side_th[k.split(".")[1]] if "." in k else "")
    lim = count_limits(when)
    lim = lim + [(p, "ค่ายังไม่ถึงตอนนี้ (เปลี่ยนได้ระหว่างเล่น)") for p in open_values(when, save, who, toward, now_min)]
    bits = [f"{nm(a)} {n} ครั้ง" if n else f"{nm(a)} ไม่ติด (ถึง {top})" for a, n in after.items()]
    text = ("ในวันเดียวกัน " if spread else "นับจากศูนย์ ") + "ติดหลัง → " + " · ".join(bits)
    if spread:
        sp = [f"{names[a]} {n}" for a, n in spread.items() if n]
        text += " | ถ้าวันละครั้ง → " + (("ติดหลัง " + " · ".join(sp)) if sp else "ไม่ติด")
    if lim:
        text += " · แต่เงื่อนไขมีส่วนที่จำลองไม่ได้: " + " · ".join(f"{p} ({why})" for p, why in lim)
    dead = not any(after.values()) and not any(spread.values()) and not lim
    return {"after": after, "now": now, "text": text, "spread": spread, "limited": lim,
            "ceiling": top, "proven_dead": dead}


def _count_nodes(node):
    if isinstance(node, dict):
        if str(node.get("v", "")).startswith("count."):
            yield node
        for v in node.values():
            if isinstance(v, (dict, list)):
                yield from _count_nodes(v)
    elif isinstance(node, list):
        for x in node:
            yield from _count_nodes(x)


def summary(save, who, when, toward=None, now_min=0) -> dict:
    """The one call: {kind: now|count|value, text, now_table?, count_table?, words}."""
    out = {"words": C.words(when, save), "proven_dead": False, "limited": []}
    if _uses_now(when):
        t = now_table(save, who, when, toward, now_min)
        out.update(kind="now", text=t["text"], now_table=t, proven_dead=t["proven_dead"], limited=t["limited"])
    elif _uses_count(when):
        t = count_table(save, who, when, toward, now_min)
        out.update(kind="count", text=t["text"] + (" · ตอนนี้: ติดแล้ว/เข้าเงื่อนไขแล้ว" if t["now"] is True else ""),
                   count_table=t, proven_dead=t["proven_dead"], limited=t["limited"])
    else:
        cx = V.Cx(save, now_min)
        try:
            now = C.ev(cx, when, who, toward, {})
        except Exception:
            now = None
        out.update(kind="value", text=f"ติดเมื่อ {out['words']}" + (" · ตอนนี้จริงแล้ว" if now is True else ""))
    return out


def overlaps(save, who, mid, d, defs: dict, now_min=0) -> list:
    """Words for a mark that says what the machine or another mark already says: another mark of this person on in every
    scene this one is (and both on somewhere) · a climax-only mark when the card already carries how they come
    (PEAKSTYLE reaches the Narrator at every climax)."""
    out = []
    when = (d or {}).get("when") or {}
    if not _uses_now(when):
        return out
    mine = now_table(save, who, when, d.get("toward"), now_min)["fires"]
    if not mine:
        return out
    for oid, od in (defs or {}).items():
        if oid == mid or not isinstance(od, dict) or not _uses_now(od.get("when") or {}):
            continue
        g = MK.group_of(mid, d)
        if g and g == MK.group_of(oid, od):              # MKUL MK4a · one of a group shows — never "both at once"
            continue
        other = now_table(save, who, od.get("when") or {}, od.get("toward"), now_min)["fires"]
        if mine <= other:
            out.append(f"ติดพร้อม \"{od.get('name') or oid}\" [{oid}] ทุกครั้งที่อันนี้ติด")
    txt = str((d or {}).get("text") or "")
    if all(n >= 1 for _a, _r, n in mine) and any(w in txt for w in STYLE_WORDS):
        # live 10-18: every climax-only mark was called a repeat ("คุมตัวเองไม่อยู่" is behaviour, not how he comes) and the
        # judge failed a right answer 6 times — only words about the climax itself (หลั่ง · พุ่ง · น้ำ…) repeat the card
        ps = IN.peak_style(IN.body(save.db, who))
        if ps:
            out.append(f"ติดเฉพาะตอนเสร็จ — การ์ดมีลักษณะการเสร็จอยู่แล้ว (ผู้เล่าได้ทุกครั้งที่เสร็จ): «{ps[:120]}»")
    return out
