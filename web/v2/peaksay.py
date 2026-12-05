"""v2 · PEAKSAY (10-16) — the player's own words decide a climax, not the model.

เจ้านาย: "เอไอมันพาไปจนตัวละครเสร็จเลย … ควรมีคำสั่งที่เมื่อเขียนแล้วจะทำให้ตัวละครเสร็จโดยที่ไม่ถูกเอไอคุม" · words for a
woman or a man PC alike, the odd ones novels use · a plea counts both ways (the body is at the edge for certain, and the
partner may grant it this turn) · an NPC can be told too, but only once their meter is past dial.warm (55).

Live (save 'ไซไฟแฟนตาซี 2' T19): "ได้โปรดทำให้ผมเสร็จเถอะ" — the planner sent peak none, the machine had no climax, the prose
wrote one anyway and closed the scene. Two halves, so the two can never part again:
    read(…)   the line → {who: done | near | plea | hold} (data/npc/peak_say.json — regexes, edited without code)
    apply(…)  done → a climax THIS turn (PC always · an NPC from dial.warm) · near/plea → the meter at the edge, not over
and the Narrator is told, for every body in the moment, whether it climaxes this turn — and when not, that it does not.
"""
import json
import re
from pathlib import Path

PC = "pc"
_FP = Path(__file__).resolve().parent / "data" / "npc" / "peak_say.json"
_T = {}


def table() -> dict:
    if "t" not in _T:
        t = json.loads(_FP.read_text(encoding="utf-8"))
        t["_re"] = {k: [re.compile(p) for p in t[k]] for k in ("hold", "near", "done", "plea")}
        t["_neg"] = re.compile("(?:" + "|".join(t["neg"]) + r")\s*$")
        t["_q"] = re.compile(r"^\s*(?:" + "|".join(t["question"]) + ")")
        t["_na"] = re.compile("(?:" + "|".join(t["not_after"]) + r")\s*$")
        t["_prose"] = [re.compile(p) for p in t.get("prose") or []]       # 10-20 PROSE · climax words only prose uses
        _T["t"] = t
    return _T["t"]


def _clauses(text: str):
    """(start, end) spans: a quote, a sentence or a line — a subject never reaches across one."""
    out, start = [], 0
    for m in re.finditer(r"[\n.!?。…\"“”]", text):
        if m.start() > start:
            out.append((start, m.start()))
        start = m.end()
    if start < len(text):
        out.append((start, len(text)))
    return out


def _quoted(text: str, at: int) -> bool:
    """Is position `at` inside a quote ("…" or “…”)? A straight quote toggles; a curly one opens/closes."""
    head = text[:at]
    return head.count('"') % 2 == 1 or head.count("“") > head.count("”")


def listener(save, present):
    """Who the PC is talking to: the one adult NPC here · else the one the PC acted with most recently · else None."""
    from .intim import pair
    npcs = [a for a in present or [] if a != PC and a in save.actors]
    if len(npcs) == 1:
        return npcs[0]
    best, bt = None, -1
    for a in npcs:
        try:
            t = max(int(pair(save.db, a, PC).get("act_turn") or -1), int(pair(save.db, PC, a).get("act_turn") or -1))
        except Exception:
            continue
        if t > bt:
            best, bt = (a if t >= 0 else None), t
        elif t == bt and t >= 0:
            best = None                                    # two equally recent: not clear
    return best


def _is_word(ref: str) -> bool:
    return ref.isascii()


def _find_refs(seg: str, refs: list):
    """[(pos, who)] for every ref (word, who) in seg; latin refs as whole words only."""
    hits = []
    for w, who in refs:
        if not w:
            continue
        pat = (r"\b" + re.escape(w) + r"\b") if _is_word(w) else re.escape(w)
        hits += [(m.start(), m.end(), who) for m in re.finditer(pat, seg)]
    return hits


def _refs(save, present, now_min) -> list:
    """(word, who) for the PC and each adult here: names, short names, aliases, call words, self words → PC, pronouns by
    the body's sex (a pronoun two people share goes to the NPC — the player calls the PC 'ผม'/'ฉัน'), titles → the one NPC."""
    from .intim import adult
    t = table()
    npcs = [a for a in present or [] if a != PC and a in save.actors and adult(save, a, now_min)]
    refs = []
    for a in [PC] + npcs:
        c = save.actors.get(a) or {}
        for k in ("name", "short", "alias"):
            if c.get(k):
                refs.append((str(c[k]).lower(), a))
        if a != PC and c.get("name") and " " in str(c["name"]):
            refs.append((str(c["name"]).split()[0].lower(), a))
    for w in t["self"]:
        refs.append((w, PC))
    # 10-20 QUOTE · the speech cards: the PC's own self words → PC · what the PC calls someone → them · what an NPC calls
    # the PC (โอบะซัง) → PC
    from .scene import read as _read
    sp = {a: _read(Path(save.db) / "Actors" / a / "speech.json", {}) or {} for a in [PC] + npcs}
    for k in ("base", "alt"):
        w = ((sp[PC].get(k) or {}).get("self") or "").strip().lower()
        if w:
            refs.append((w, PC))
    for a, w in ((sp[PC].get("call") or {}).items()):
        if a in npcs and str(w or "").strip():
            refs.append((str(w).strip().lower(), a))
    for a in npcs:
        w = str((sp[a].get("call") or {}).get(PC) or "").strip().lower()
        if w:
            refs.append((w, PC))
    sex_of = {a: (save.actors.get(a) or {}).get("sex") for a in [PC] + npcs}
    for sex, words in t["third"].items():
        same = [a for a in npcs if sex_of.get(a) == sex]
        who = same[0] if len(same) == 1 else (PC if not same and sex_of.get(PC) == sex else None)
        if who:
            refs += [(w, who) for w in words]
    if len(npcs) == 1:
        refs += [(w, npcs[0]) for w in t["titles"]]
    return refs


def read(text: str, save=None, present=(), now_min: int = 0) -> dict:
    """The player's line → {who: {"state": done|near|plea|hold, "hit": words}}. The last word about a person wins
    ('ผมกลั้นไม่ไหว…แตกออกมา' = done). No subject in reach = the PC."""
    t = table()
    low = str(text or "").lower()
    refs = _refs(save, present, now_min) if save is not None else [(w, PC) for w in t["self"]]
    out = {}
    to = listener(save, present) if save is not None else PC          # no scene known: the old reading
    for c0, c1 in _clauses(low):
        seg = low[c0:c1]
        quoted = _quoted(low, c0)
        plea = any(p.search(seg) for p in t["_re"]["plea"])
        taken, found = [], []
        for state in ("hold", "near", "done"):
            for p in t["_re"][state]:
                for m in p.finditer(seg):
                    s, e = m.span()
                    if s == e or any(s < b and a < e for a, b in taken):
                        continue
                    before, after = seg[max(0, s - int(t["neg_window"])):s], seg[e:e + int(t["question_window"])]
                    taken.append((s, e))
                    if state != "hold" and t["_neg"].search(before):
                        continue                          # 'ยังไม่เสร็จ' · 'ไม่แตก'
                    if state != "hold" and t["_q"].search(after) and not plea:
                        continue                          # 'เสร็จหรือยัง' — a question, not a body
                    if state == "done" and m.group(0).startswith("เสร็จ") and t["_na"].search(seg[max(0, s - 14):s]):
                        continue                          # 'กินข้าวเสร็จ'
                    found.append((s, state, m.group(0)))
        hits = _find_refs(seg, refs)
        for s, state, w in sorted(found):
            back = [h for h in hits if h[1] <= s and s - h[1] <= int(t["look_back"])]
            # 10-20 QUOTE (หาทำ T29 "…ปล่อยออกมาเลย" said TO คุโรเอะ → the PC came): inside the PC's own quote a line with
            # no subject is said to the one they are talking to — nobody when that is not clear
            who = max(back, key=lambda h: (h[1], h[1] - h[0]))[2] if back else (to if quoted else PC)
            if not who:
                continue
            st = "plea" if plea and state in ("done", "near") else state
            out[who] = {"state": st, "hit": w}
    return out


def hot(tc) -> bool:
    """Only in an intimate moment: an act this turn, a body here already past dial.stir, or anyone already at the
    near-finish edge (PCPEAK2 11-14: a body held at 99 can be told to finish or to hold on a turn with no act at all —
    'งานเสร็จแล้ว' in a cargo hold still never takes anyone anywhere)."""
    from . import intim as IN
    if any(op[0] in ("sex", "arouse") for op in getattr(tc, "ops", None) or []):
        return True
    stir = int(IN.table()["arousal"]["dial"]["stir"])
    edge = int(IN.ctable()["edge"])
    for a in [PC] + list(getattr(tc, "present", None) or []):
        if a == PC or a in tc.save.actors:
            b = IN.tick(IN.body(tc.save.db, a), tc.now_min)
            if int(b.get("ar") or 0) >= stir or int(b.get("cl") or 0) >= edge:
                return True
    return False


def apply(save, says: dict, now_min: int, once: dict, record=None) -> tuple:
    """④, after the turn's labels: done → a climax now (PC: always · NPC: a body in it — a touching act this turn or the
    near-finish meter ≥ climax.ready (CLIMAX 10-24 · was the arousal meter ≥ dial.warm) — else they stay where they are);
    near / plea → the near-finish brought up to the edge (climax.edge), never over it. Someone who already came this turn
    (a label gave it) is left alone. → ([arouse-shaped outs] for intim_out — so [INTIMATE], the peak directive and the
    marks read it — , {who: result}: peaked · refractory · not_ready · edge · granted)."""
    from . import intim as IN
    c = IN.ctable()
    outs, results = [], {}
    for who, s in says.items():
        st = s["state"]
        if st == "hold":                                  # PCPEAK2 · the hold is the turn's clock (intim.pc_grace) and
            results[who] = "held"                         # the act's own guard (step_cl); nothing else moves here
            if record:
                record({"tag": "v2_peaksay", "who": who, "state": st, "result": "held", "hit": s.get("hit")})
            continue
        if not IN.adult(save, who, now_min):
            continue
        if who in once["peak"]:
            results[who] = "granted"                      # a label of this turn already took them there
            if record:
                record({"tag": "v2_peaksay", "who": who, "state": st, "result": "granted", "hit": s.get("hit")})
            continue
        bd = IN.tick(IN.body(save.db, who), now_min)
        cl = int(bd.get("cl") or 0)
        res = {"who": who, "state": st, "ar": int(bd["ar"]), "cl": cl}
        if st == "done":
            if who != PC and cl < int(c["ready"]) and who not in (once.get("cl") or ()):
                res["result"] = "not_ready"               # เจ้านาย: an NPC needs a body in it first
            else:
                o = IN.arouse(save, who, "peak", now_min, player_peak=True, once=once)
                res["result"] = "peaked" if who in o["peaked"] else "refractory"
                o["say"] = st
                outs.append(o)
        else:                                             # near · plea: at the edge, and not over it
            if cl < int(c.get("near") or c["edge"]):     # PEAKINFER · "ใกล้แล้ว" = the ใกล้ stage (edge is 99 now)
                IN.set_cl(bd, int(c.get("near") or c["edge"]), now_min)
                bd["stim_at"] = int(now_min)
                IN.save_body(save.db, who, bd)
            res["result"] = "edge"
        results[who] = res["result"]
        if record:
            record({"tag": "v2_peaksay", **res, "hit": s.get("hit")})
    return outs, results


def prose_peaks(text: str, save, peaked) -> set:
    """10-20 PROSE (เจ้านาย: "ตัวนับ คือต้องเสร็จจริงๆ เท่านั้นไม่ใช้ระบบสั่ง และต้องมีคำบรรยายออกมาถึงจะนับ") · which of
    this turn's climaxes the Narrator actually wrote → the ones the counter may keep. A done-word (not negated, not a
    question, not 'กินข้าวเสร็จ', not a near-word like 'จะเสร็จ') belongs to the closest name before it (look_back) — no
    name: everyone who came this turn."""
    peaked = [a for a in dict.fromkeys(peaked or [])]
    if not peaked or not str(text or "").strip():
        return set()
    t = table()
    low = str(text).lower()
    refs = []
    for a in peaked:
        c = (save.actors.get(a) or {}) if save is not None else {}
        for k in ("name", "short", "alias"):
            if c.get(k):
                refs.append((str(c[k]).lower(), a))
        if c.get("name") and " " in str(c["name"]):
            refs.append((str(c["name"]).split()[0].lower(), a))
    pats = t["_re"]["done"] + t.get("_prose", [])
    out = set()
    for c0, c1 in _clauses(low):
        seg = low[c0:c1]
        near = [m.span() for p in t["_re"]["near"] for m in p.finditer(seg) if m.start() != m.end()]
        hits = _find_refs(seg, refs)
        for p in pats:
            for m in p.finditer(seg):
                st, e = m.span()
                if st == e or any(st < b and a < e for a, b in near):
                    continue
                before, after = seg[max(0, st - int(t["neg_window"])):st], seg[e:e + int(t["question_window"])]
                if t["_neg"].search(before) or t["_q"].search(after):
                    continue
                if m.group(0).startswith("เสร็จ") and t["_na"].search(seg[max(0, st - 14):st]):
                    continue
                back = [h for h in hits if h[1] <= st and st - h[1] <= int(t["look_back"])]
                if back:
                    out.add(max(back, key=lambda h: (h[1], h[1] - h[0]))[2])
                else:
                    out |= set(peaked)
    return out

