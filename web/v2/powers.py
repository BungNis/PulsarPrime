"""v2 phase 6 · 6E — special powers, made of standard parts (แผนสเตตัสมาตรฐาน 14 · v2 เฟส 6 · โลก 6E).

    data/world/powers.json + World/rules/powers.json   the parts the machine knows · pools · resist/detect defaults · switches
    World/powers/<id>.json        {id, name, part, kind, level 1-3, range_min, cost {pool, n}, cooldown_min, resist, detect, review}
    Actors/<id>/identity.json     "powers": [ids] — who has what (the author's card)
    Actors/<id>/powers.json       {pool: {name: {v, t_min}}, used: {power: t_min}, form: id|null, forms: {id: {looks…}}}

The machine knows only WHICH RULE a power bends (14.1), never a list of powers: a power is data — a part, a range, what it
costs, how long it rests, whether a target may resist (a die hashed from the act, phase 4) and whether they notice. What a
sense power gives is what the machine ALREADY holds, opened with its source (14.2): the real feeling (the Narrator is told
it by name — normally it is only acted), how they feel toward the user, what they are about to do (the brain's pick),
their secrets by level · the schedule's cards — the far ones (> 60 days) too, which nobody else is told (`far`) · who is
behind the wall and the hidden ways from here. The PC's mind is the player's (14.4): read, it gives only what the player
typed and the body — never a feeling the machine would have to invent; moved, only the body/perception.
"""
import json
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC
from .values import num
from . import rulebook as RB


def table(db=None) -> dict:
    return RB.get(db, "powers")


def all_(db) -> dict:
    d = Path(db) / "World" / "powers"
    out = {}
    for fp in sorted(d.glob("*.json")) if d.is_dir() else []:
        p = read(fp, {}) or {}
        out[p.get("id") or fp.stem] = p
    return out


def get(db, pid):
    p = all_(db).get(pid) if pid else None
    return norm(db, p) if p else None


# ── PEEK P3 · the power-type registry (powers.json `types`): a power picks ≤ 2 types, the effects come with them ───────
def types(db) -> dict:
    return table(db).get("types") or {}


def types_of(db, p: dict) -> list:
    """The power's types — its own list, or (a power written before the registry) its part/kind through `legacy`."""
    ts = [t for t in (p.get("types") or []) if t in types(db)]
    if ts:
        return ts[: int(table(db).get("types_max", 2))]
    t = (table(db).get("legacy") or {}).get(f"{p.get('part')}/{p.get('kind')}")
    return [t] if t else []


def norm(db, p: dict) -> dict:
    """A power with `types` gets part/kind from its first type that bends a rule (the old code paths read them)."""
    p = dict(p)
    if not p.get("part"):
        for t in types_of(db, p):
            b = types(db)[t].get("bends")
            if b:
                p["part"], p["kind"] = b["part"], b["kind"]
                break
    return p


def eff(db, p: dict) -> dict:
    """The effects of one power: its types merged (numbers multiply · lists join · the first word wins), scaled by its level
    (a multiplier m → m ** level_x: level 1 nearer 1, level 3 further), then its own override."""
    reg, lx = types(db), table(db).get("level_x") or [0.5, 1, 1.5]
    lv = max(1, min(3, int(p.get("level") or 2)))
    k = Fraction(str(lx[lv - 1]))
    out = {"types": types_of(db, p)}
    for t in out["types"]:
        for key, v in reg[t].items():
            if key in ("th", "group", "card", "bends"):
                continue
            if key in ("notice_x", "detect_x", "target_notice_x"):
                out[key] = out.get(key, Fraction(1)) * Fraction(str(v))
            elif key == "breaks_on":
                out[key] = list(dict.fromkeys((out.get(key) or []) + list(v)))
            elif key not in out:
                out[key] = v
    for key in ("notice_x", "detect_x", "target_notice_x"):     # a multiplier m at level L = m ** level_x[L]: level 2 the
        if key in out and out[key] > 0:                         # table's · 1 weaker (closer to 1) · 3 stronger (further)
            out[key] = Fraction(str(round(float(out[key]) ** float(k), 4)))
    if "lasts_min" in out and out["lasts_min"]:
        out["lasts_min"] = int(round(int(out["lasts_min"]) * k))
    for key, v in (p.get("override") or {}).items():
        if key in (table(db).get("override_keys") or []):
            out[key] = Fraction(str(v)) if key.endswith("_x") else v
    return out


def card_words(db, p: dict) -> str:
    """The card's plain words: each type's card line · the level · the numbers that differ from 1."""
    reg = types(db)
    e = eff(db, p)
    bits = [f"{reg[t]['th']}: {reg[t].get('card', '')}" for t in e["types"]]
    bits.append(f"ระดับ {int(p.get('level') or 2)}")
    if e.get("notice_x") is not None and e["notice_x"] != 1:
        bits.append(f"คนอื่นรู้ตัว ×{float(e['notice_x']):.2g}")
    if e.get("detect_x") is not None and e["detect_x"] != 1:
        bits.append(f"จับคนแอบได้ ×{float(e['detect_x']):.2g}")
    if e.get("lasts_min"):
        bits.append(f"อยู่ {e['lasts_min']} นาที")
    if e.get("breaks_on"):
        bits.append("หลุดเมื่อ " + "/".join({"touch": "แตะตัว", "attack": "โจมตี"}.get(x, x) for x in e["breaks_on"]))
    if e.get("consent") == "void":
        bits.append("ยอมเพราะพลัง ≠ ยอมจริง")
    if p.get("override"):
        bits.append("แก้เฉพาะตัว: " + ", ".join(f"{k}={v}" for k, v in p["override"].items()))
    return " · ".join(bits)


def set_on(db, aid, pid, by, until: int, kind: str):
    """A power that stays on someone for a while (on the user: invisible · on a target: calm/charm/control)."""
    d = read(_fp(db, aid), {}) or {}
    on = dict(d.get("on") or {})
    on[pid] = {"by": by, "until": int(until), "kind": kind}
    d["on"] = on
    write(_fp(db, aid), d)


def drop_on(db, aid, pid=None, kind=None) -> list:
    """Take a staying power off (it broke · it was ended) → the ids dropped."""
    d = read(_fp(db, aid), {}) or {}
    on = dict(d.get("on") or {})
    gone = [k for k, v in on.items() if (pid is None or k == pid) and (kind is None or v.get("kind") == kind)]
    for k in gone:
        on.pop(k, None)
    if gone:
        d["on"] = on
        write(_fp(db, aid), d)
    return gone


def active(save, aid, now_min: int) -> dict:
    """{pid: effects} working on `aid` now: their passive powers + the staying ones not run out (theirs or put on them)."""
    out = {}
    for pid in (save.actors.get(aid) or {}).get("powers") or []:
        p = get(save.db, pid)
        if p and eff(save.db, p).get("passive"):
            out[pid] = dict(eff(save.db, p), by=aid)
    for pid, v in ((read(_fp(save.db, aid), {}) or {}).get("on") or {}).items():
        if int(v.get("until") or 0) > int(now_min):
            p = get(save.db, pid)
            if p:
                out[pid] = dict(eff(save.db, p), by=v.get("by"), on=True)
    return out


def is_on(save, aid, now_min: int, kind: str):
    """The power of that kind working on them now (by whom) — e.g. is_on(pc, 'invisible')."""
    for pid, e in active(save, aid, now_min).items():
        p = get(save.db, pid)
        if p and p.get("kind") == kind:
            return dict(e, id=pid)
    return None


def has(save, aid, pid) -> bool:
    return pid in ((save.actors.get(aid) or {}).get("powers") or [])


def holders(save) -> dict:
    return {a: list(c.get("powers") or []) for a, c in save.actors.items() if (c or {}).get("powers")}


def check(db) -> list:
    """Warnings for the author (14.5): a power whose part/kind the machine does not know is not usable · one flagged
    `review` (the AI fitted it to the nearest part) is usable but listed."""
    parts = table(db)["parts"]
    out = []
    for pid, p in all_(db).items():
        p = norm(db, p)
        if types_of(db, p) and not p.get("part"):        # PEEK P3 · a type with no rule to bend (keen senses): always on
            continue
        if p.get("part") not in parts or p.get("kind") not in parts.get(p.get("part"), {}).get("kinds", []):
            out.append({"power": pid, "warn": "unknown_part", "th": f"พลัง {pid}: ชิ้นส่วน {p.get('part')}/{p.get('kind')} ที่เครื่องไม่รู้จัก — ใช้ไม่ได้"})
        elif p.get("review"):
            out.append({"power": pid, "warn": "review", "th": f"พลัง {pid}: AI จับเข้าชิ้นส่วนที่ใกล้ที่สุด — รอผู้เขียนตรวจ"})
    return out


def usable(db, pid) -> bool:
    return not any(w["power"] == pid and w["warn"] == "unknown_part" for w in check(db))


# ── the user's state: pools refill by the hour (derived from the last write — a value that can be derived is not walked) ──
def _fp(db, aid):
    return Path(db) / "Actors" / aid / "powers.json"


def state(db, aid) -> dict:
    d = read(_fp(db, aid), {}) or {}
    return {"pool": dict(d.get("pool") or {}), "used": dict(d.get("used") or {}), "form": d.get("form"),
            "forms": dict(d.get("forms") or {})}


def _save(db, aid, st):
    write(_fp(db, aid), st)


def pool_now(db, aid, name, now_min) -> Fraction:
    spec = table(db)["pools"].get(name) or {}
    mx = num(spec.get("max", 100))
    p = state(db, aid)["pool"].get(name)
    if p is None:
        return mx
    v = num(p["v"]) + num(spec.get("regen_per_hour", 0)) * Fraction(max(0, int(now_min) - int(p["t_min"])), 60)
    return min(mx, v)


def ready(db, aid, pid, now_min) -> str | None:
    """None = can use it now · else why not (resting / not enough of the pool)."""
    p = get(db, pid)
    if not p:
        return f"no power {pid!r}"
    last = state(db, aid)["used"].get(pid)
    cd = int(p.get("cooldown_min") or 0)
    if last is not None and int(now_min) - int(last) < cd:
        return f"{pid} is resting ({cd - (int(now_min) - int(last))} min left)"
    c = p.get("cost") or {}
    if c.get("pool") and pool_now(db, aid, c["pool"], now_min) < num(c.get("n", 0)):
        return f"not enough {c['pool']}"
    return None


def pay(db, aid, pid, now_min):
    p = get(db, pid)
    st = state(db, aid)
    c = p.get("cost") or {}
    if c.get("pool"):
        st["pool"][c["pool"]] = {"v": str(pool_now(db, aid, c["pool"], now_min) - num(c.get("n", 0))), "t_min": int(now_min)}
    st["used"][pid] = int(now_min)
    _save(db, aid, st)


def resisted(save, seed, turn, user, pid, target) -> bool:
    """The target's die (hashed from the act — the same attempt typed again is the same result, phase 4 8.4)."""
    from .skills import die
    p = get(save.db, pid)
    r = p.get("resist", table(save.db)["resist_default"])
    if not target or target == user or r in (None, False, 0, "0"):
        return False
    return die(seed, turn, target, f"resist:{pid}", "normal", user) < num(r)


def noticed(save, seed, turn, user, pid, target) -> bool:
    from .skills import die
    p = get(save.db, pid)
    d = p.get("detect", table(save.db)["detect_default"])
    if not target or target == user or d in (None, False, 0, "0"):
        return False
    return die(seed, turn, target, f"notice:{pid}", "normal", user) < num(d)


# ── what a power opens (the machine's own data, with its source) ───────────────────────────────
def read_mind(save, user, target, now_min, level: int) -> list:
    """[(source, words)] — what the user perceives in `target`'s mind."""
    from . import emo as EMO, rel as REL, brain as BR
    if target == PC:                                    # 14.4 · the player's mind: only what they typed + the body
        return [("player", "สิ่งที่ตั้งใจจะทำตอนนี้ (ตามที่ผู้เล่นพิมพ์เท่านั้น)"), ("body", "สภาพร่างกาย")]
    out = []
    e = EMO.now(save.db, target, now_min, save.actors.get(target))
    out.append(("emo", "รู้สึก" + ("·".join(EMO.word(k, l) for k, l in e) if e else "เรียบ ๆ ไม่มีอะไรค้างในใจ")))
    rec = REL.now(save.db, target, user, int(now_min) // 1440) if user != target else None
    if rec and rec["axes"]["bond"] > 0:
        w = [x for _a, x in REL.salient(rec)] or [REL.word("bond", rec["axes"]["bond"])]
        out.append(("rel", f"ต่อ{save.name(user)}: " + "·".join(w)))
    elif user != target:
        out.append(("rel", f"ไม่รู้จัก{save.name(user)}"))
    sec = table(save.db)["secret_levels"].get(str(int(level)), "none")
    if sec != "none":
        for s in save.secrets:
            if target in (s.get("known_by") or []) and (sec == "all" or s.get("about")):
                out.append(("secret:" + s["id"], s["about"]))
                if sec == "own":
                    break
    return out


def foresee(save, now_min, limit=4) -> list:
    """[(card id, words)] — the schedule's next cards, ALL of them (the PC-does-not-know beats and the far ones included —
    the `far` rule bends only for the one who has the power, 14.2 ⚠️). What would happen if nobody changes it (14.3)."""
    from . import schedule as SCH
    out = []
    for r in SCH.upcoming(save, now_min, "author"):
        if r.get("virtual") or r.get("left_min") is None or r["left_min"] < 0:
            continue
        d = int(r["left_min"]) // 1440
        when = f"อีกราว {d // 30} เดือน" if d >= 60 else f"อีกราว {d} วัน" if d >= 1 else "ในไม่ช้า"
        out.append((r["id"], f"{r['what']} ({when})"))
        if len(out) >= limit:
            break
    return out


def see_through(save, here, now_min) -> list:
    from . import atlas
    out = []
    for q, m, _w in atlas.exits(save, here, None) or []:
        ppl = [save.name(a) for a in save.present(q)]
        if ppl:
            out.append(("next:" + q, f"ที่{save.place_name(q)}: " + ", ".join(ppl)))
    for e in atlas.edges(save).get(here) or []:
        if e["hidden"]:
            out.append(("hidden:" + e["rid"], f"มีทางลับไป{save.place_name(e['to'])}"))
    return out


# ── forms (14.2 แปลงร่าง) ──────────────────────────────────────────────────────────────────────
def form_of(db, aid):
    st = state(db, aid)
    f = st.get("form")
    return (f, st["forms"].get(f) or {}) if f else (None, {})


def knows_form(db, who, aid, form) -> bool:
    """`who` knows that this shape is `aid` — only when they hold that fact (knowledge, phase 5)."""
    from . import knows as KN
    fs = KN.facts(db)
    return any(fs.get(f, {}).get("kind") == f"form:{aid}:{form}" for f in KN.lines(db, who))


def strangers_to(save, aid, people) -> list:
    """The people here who see `aid` in another shape and do not know it is them."""
    f, _ = form_of(save.db, aid)
    if not f:
        return []
    return [p for p in people if p != aid and not knows_form(save.db, p, aid, f)]


def auditor_block(save, tc_present, now_min) -> str:
    """[POWERS] for the Auditor (layer C): who here holds which power and whether it is ready."""
    hs = holders(save)
    if not hs:
        return ""
    here = [a for a in [PC] + list(tc_present) if a in hs]
    bits = []
    for a in here:
        for pid in hs[a]:
            p = get(save.db, pid)
            if not p or not usable(save.db, pid):
                continue
            why = ready(save.db, a, pid, now_min)
            if eff(save.db, p).get("passive"):
                bits.append(f"{a}:{pid}={p.get('name', pid)} (always on: {'+'.join(types_of(save.db, p))})")
                continue
            bits.append(f"{a}:{pid}={p.get('name', pid)} ({p['part']}/{p['kind']} · {'+'.join(types_of(save.db, p))}, range {p.get('range_min', 0)}m)"
                        + (f" — NOT NOW: {why}" if why else " — ready"))
    for a in [PC] + list(tc_present):                 # PEEK P4 · powers still working on someone here
        for pid, e in active(save, a, now_min).items():
            if not e.get("on"):
                continue
            p = get(save.db, pid) or {}
            k, by = p.get("kind"), e.get("by")
            u = int(((read(_fp(save.db, a), {}) or {}).get("on") or {}).get(pid, {}).get("until") or 0)
            hm = f"{u // 60 % 24:02d}:{u % 60:02d}"
            if k == "invisible":
                bits.append(f"{a} is INVISIBLE till {hm} — nobody sees {a}: no one looks at, talks to or answers {a} unless "
                            "they hear a sound (touching someone or striking breaks it)")
            elif k == "control":
                bits.append(f"{a} is under {by}'s control till {hm} — obeys {by}, does not take in the room (any yes is the power's, not theirs)")
            elif k == "charm":
                bits.append(f"{a} is charmed by {by} till {hm} — warm toward {by} (the power's, not a real yes)")
            elif k == "calm":
                bits.append(f"{a} is calmed by {by}'s power till {hm} — off guard")
    f, fd = form_of(save.db, PC)
    if f:
        bits.append(f"the PC is in the shape '{f}' ({fd.get('looks', '')}) — who does not know it is them: "
                    + (", ".join(strangers_to(save, PC, tc_present)) or "nobody here"))
    return ("[POWERS] " + " · ".join(bits)) if bits else ""


# ── 10-25 PEEK · what powers do to noticing (P3 fills it from power_types) ───────────────────────────
def notice_mult(save, watcher, target, now_min: int) -> tuple:
    """(multiplier, [why]) on the chance `target` notices `watcher` — the watcher's working powers (notice_x: unseen ·
    looking through the wall) × the target's (detect_x: keen senses · target_notice_x: calmed / under control)."""
    x, why = Fraction(1), []
    for pid, e in active(save, watcher, now_min).items():
        if e.get("by") == watcher and e.get("notice_x") is not None and Fraction(e["notice_x"]) != 1:
            x *= Fraction(e["notice_x"]); why.append(f"{(get(save.db, pid) or {}).get('name', pid)} ×{float(e['notice_x']):.2g}")
    for pid, e in active(save, target, now_min).items():
        if e.get("by") == target and e.get("detect_x") is not None and Fraction(e["detect_x"]) != 1:
            x *= Fraction(e["detect_x"]); why.append(f"{(get(save.db, pid) or {}).get('name', pid)}ของเป้า ×{float(e['detect_x']):.2g}")
        if e.get("by") != target and e.get("target_notice_x") is not None and Fraction(e["target_notice_x"]) != 1:
            x *= Fraction(e["target_notice_x"]); why.append(f"ถูก{(get(save.db, pid) or {}).get('name', pid)} ×{float(e['target_notice_x']):.2g}")
    return x, why
