"""v2 · POSES (10-19) — how the bodies are arranged in an act (ACTS says WHAT is done, a pose says HOW).

เจ้านาย: "แบ่งออกเป็นหมวด … และมันย่อยเป็นท่าต่างๆ อีกที" · plans: docs/plans/แผนคลังท่าชั้นผู้ใหญ่ (POSES).md + ร่างคลังท่า P1/P1b +
ร่างคลังของรองรับ P2 (all เคาะ 10-19) · the tables are compiled by tools/poses_build.py:

    data/npc/poses.json            255 poses (13 cats · group ≤ 4 with roles) · mods · finish_at · bodytraits · skill words
    data/npc/props.json            284 supports (h cm → a level against the body's own height)
    data/npc/pose_say.json         the player's own words for a pose (with the names in poses.json)
    World/poses.json               the world's own {"poses": {id: row}, "off": {id: true}}  (Wingman /ท่า in the world room)
    World/props.json               the world's supports over the table's ({id: row} · a Japanese home: the table is low)
    World/places/<id>/props.json   what a room is known to have — {id: row} (the Auditor names a new one once · `on`)
    World/races.json  bodytraits   a race's traits (tail, wings …) · Actors/<id>/pose_prefs.json `traits` = this body's own
    Actors/<id>/pose_prefs.json    the author's: {fav: {pose: true}, never: {pose: true}, note, traits: {trait: bool}}
    Actors/<id>/pose_state.json    play's: {now: {pose, with, act, since_turn, since_min, mods, on}, seen: {pose: {n, first_turn,
                                   first_with, last_turn}}} — under Actors/, so undo (checkpoint) and reset-play carry it

Who picks (เคาะ): the player's words win and are locked (pick) · else the Auditor's `pose` on the sex label (any open pose ·
a favourite first · a never → their consent) · else the pose already held goes on. Everything is open (เจ้านาย 10-19 "เปิดหมด")
— a world closes a pose itself. The machine never moves a meter from a pose except through what the tables say: depth →
the fit strain · a mod's rise → the arousal step · tired → the table's tired_value (แรง) for the minutes in it (ดูหน้างาน: แรง = เหนื่อย,
need.sleep is ง่วง).
"""
import json
import re
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

D = Path(__file__).resolve().parent / "data" / "npc"
_T = {}


def table() -> dict:
    if "p" not in _T:
        _T["p"] = json.loads((D / "poses.json").read_text(encoding="utf-8"))
    return _T["p"]


def props_table() -> dict:
    if "r" not in _T:
        _T["r"] = json.loads((D / "props.json").read_text(encoding="utf-8"))["props"]
    return _T["r"]


def say_table() -> dict:
    if "s" not in _T:
        _T["s"] = json.loads((D / "pose_say.json").read_text(encoding="utf-8"))
    return _T["s"]


# ── the catalog, with the world's layer ───────────────────────────────────────────────────────────
def world_fp(db):
    return Path(db) / "World" / "poses.json"


def poses(db=None) -> dict:
    """{id: row} — the table's poses, the world's added/overridden, the world's `off` taken out."""
    out = dict(table()["poses"])
    if db is None:
        return out
    w = read(world_fp(db), {}) or {}
    for k, r in (w.get("poses") or {}).items():
        if isinstance(r, dict):
            out[k] = dict(out.get(k) or {}, **r, id=k, world=True)
    for k in (w.get("off") or {}):
        out.pop(k, None)
    return out


def cats() -> dict:
    return table()["cats"]


def _norm(s) -> str:
    return re.sub(r"[\s\-_/]+", " ", str(s or "").strip().lower())


def pose_id(x, db=None):
    """A pose id from what the Auditor (or the Wingman) sent — the id, its English/Thai name or an alias. None = unknown."""
    P = poses(db)
    s = str(x or "").strip()
    if s in P:
        return s
    n = _norm(s)
    if not n:
        return None
    if n.replace(" ", "_") in P:
        return n.replace(" ", "_")
    for k, r in P.items():
        if n in (_norm(a) for a in [r.get("en"), r.get("th")] + list(r.get("aliases") or [])):
            return k
    return None


def spec(pid, db=None) -> dict:
    return poses(db).get(pid or "") or {}


def mods() -> dict:
    return table()["mods"]


def finish_ids() -> list:
    return list(table()["finish_at"])


# ── the author's and the play's files ─────────────────────────────────────────────────────────────
def _prefs_fp(db, a):
    return Path(db) / "Actors" / a / "pose_prefs.json"


def _state_fp(db, a):
    return Path(db) / "Actors" / a / "pose_state.json"


def prefs(db, a) -> dict:
    return read(_prefs_fp(db, a), {}) or {}


def set_prefs(db, a, d: dict):
    d = {k: v for k, v in (d or {}).items() if v not in (None, {}, "", [])}
    write(_prefs_fp(db, a), d)


def state(db, a) -> dict:
    s = read(_state_fp(db, a), {}) or {}
    s.setdefault("now", {})
    s.setdefault("seen", {})
    return s


def save_state(db, a, s: dict):
    write(_state_fp(db, a), s)


def bodytraits(save, a) -> set:
    """The traits this body has: its race's (World/races.json bodytraits) + its own overrides (pose_prefs traits)."""
    from . import races as RACES
    race = (save.actors.get(a) or {}).get("race") or RACES.FALLBACK     # a card with no race walks as the fallback body
    out = set((RACES.table(save.db).get(race) or {}).get("bodytraits") or [])
    for k, v in (prefs(save.db, a).get("traits") or {}).items():
        (out.add if v else out.discard)(k)
    return {t for t in out if t in table()["bodytraits"]}


def exp_tier(save, a) -> int:
    from . import intim as IN
    e = int(IN.body(save.db, a).get("exp") or 0)
    return max(i for i, lo in enumerate(table()["tiers"]) if e >= int(lo))


def skill_word(save, a) -> str:
    from . import intim as IN
    e = int(IN.body(save.db, a).get("exp") or 0)
    return next(w for lo, w in reversed(table()["skill"]) if e >= int(lo))


# ── supports ───────────────────────────────────────────────────────────────────────────────────────
def _room_fp(save, place):
    from . import atlas
    fp = atlas.place_fp(save.db, place)
    return fp.parent / "props.json" if fp.name == "place.json" else fp.with_suffix(".props.json")


def all_props(db=None) -> dict:
    out = dict(props_table())
    if db is not None:
        for k, r in ((read(Path(db) / "World" / "props.json", {}) or {}).get("props") or {}).items():
            if isinstance(r, dict):
                out[k] = dict(out.get(k) or {}, **r)
    return out


def room_props(save, place) -> dict:
    """{id: row} the room has: words of a known support in the room's name/about · the room's own remembered ones."""
    if not place:
        return {}
    P = all_props(save.db)
    card = save.places.get(place) or {}
    text = " ".join(str(card.get(k) or "") for k in ("name", "about", "looks")).lower()
    out = {k: r for k, r in P.items() if any(str(w).lower() in text for w in (r.get("words") or []) if len(str(w)) >= 2)}
    for k, r in ((read(_room_fp(save, place), {}) or {}).get("props") or {}).items():
        if isinstance(r, dict):
            out[k] = dict(P.get(k) or {}, **r)
    return out


def remember_prop(save, place, pid, row: dict):
    fp = _room_fp(save, place)
    d = read(fp, {}) or {}
    d.setdefault("props", {})[pid] = row
    write(fp, d)


def level_of(h, height) -> str:
    """A support's level against this body: floor < 10 cm · then the ratio of its height to the body's."""
    if h is None:
        return "none"
    h = int(h)
    if h < 10:
        return "floor"
    r = h / max(100, int(height or 165))
    for name, lo, _abs in table()["levels"][1:]:
        if r <= float(lo):
            return name
    return "high"


def resolve_on(save, place, on, on_h=None, who=None):
    """`on` from a label → {id, th, level, say, new} · a support the room knows, the catalog knows (then remembered for the room),
    or a new one the Auditor sized once (on_h). None = nothing usable."""
    if not on:
        return None
    from . import intim as IN
    s = _norm(on)
    room = room_props(save, place)
    P = all_props(save.db)
    hit = next((k for k, r in room.items() if s in (_norm(k), _norm(r.get("en")), _norm(r.get("th")))
                or any(_norm(w) == s for w in r.get("words") or [])), None)
    new = False
    if not hit:
        hit = next((k for k, r in P.items() if s in (_norm(k), _norm(r.get("en")), _norm(r.get("th")))
                    or any(_norm(w) == s for w in r.get("words") or [])), None)
        if hit:
            remember_prop(save, place, hit, {})
        elif on_h:
            hit = re.sub(r"[^a-z0-9ก-๙]+", "_", s)[:40] or "thing"
            remember_prop(save, place, hit, {"th": str(on), "en": str(on), "h": int(on_h), "shape": "flat", "feel": "firm",
                                             "steady": "stable", "words": [str(on)], "say": ""})
            new = True
        else:
            return None
    r = dict(P.get(hit) or {}, **(((read(_room_fp(save, place), {}) or {}).get("props") or {}).get(hit) or {}))
    lv = "wall" if r.get("shape") == "vertical" else level_of(r.get("h"), IN.height_of(save, who) if who else None)
    return {"id": hit, "th": r.get("th") or hit, "level": lv, "say": r.get("say") or "", "feel": r.get("feel") or "",
            "steady": r.get("steady") or "", "open": r.get("open") or "", "new": new}


# ── who can do which ───────────────────────────────────────────────────────────────────────────────
def _sex_letter(save, a) -> str:
    return {"male": "M", "female": "F"}.get((save.actors.get(a) or {}).get("sex"), "")


def _can_lift(save, lifter, lifted) -> bool:
    from . import heft as HF
    w = HF.lift_word(save, lifter, lifted)
    if not w:
        return True                                        # no heights: the bodies say nothing against it
    return w != HF.table()["lift_words"][-1][1]


def _flex(save, a) -> bool:
    from . import intim as IN
    if exp_tier(save, a) >= int(table()["flex_tier"]) or bodytraits(save, a) & {"slime", "tentacles"}:
        return True
    return bool(re.search(r"ตัวอ่อน|ยืดหยุ่น|flexib|อ่อนตัว", str(IN.body(save.db, a).get("form") or "")))


def _facts(save, a, memo=None) -> dict:
    """What the filter needs of one body, read once: exp tier · traits · flexible · height · sex letter."""
    memo = {} if memo is None else memo
    if a not in memo:
        from . import intim as IN
        memo[a] = {"tier": exp_tier(save, a), "traits": bodytraits(save, a), "flex": _flex(save, a),
                   "h": IN.height_of(save, a), "sex": (save.actors.get(a) or {}).get("sex"), "x": _sex_letter(save, a)}
    return memo[a]


def blockers(save, pid, give, get, db=None, memo=None) -> list:
    """Why this pair cannot take this pose as it is (empty = it can) — what the Auditor's list is filtered by. The player
    may still ask for it: the pose then happens badly (the skill words) or the prose adjusts it."""
    r = spec(pid, db or save.db) if not isinstance(pid, dict) else pid
    if not r:
        return ["unknown"]
    memo = {} if memo is None else memo
    fg, fr = _facts(save, give, memo), _facts(save, get, memo)
    out = []
    n = r.get("needs") or {}
    if int(r.get("tier") or 0) > max(fg["tier"], fr["tier"]):
        out.append("tier")
    if n.get("lift"):
        key = ("lift", give, get)
        if key not in memo:
            memo[key] = _can_lift(save, give, get)
        if not memo[key]:
            out.append("lift")
    if n.get("lift_by") == "get":                       # 10-19 · the one being entered carries the other (a big woman lifts him)
        key = ("lift", get, give)
        if key not in memo:
            memo[key] = _can_lift(save, get, give)
        if not memo[key]:
            out.append("lift")
    fx = n.get("flex")
    if fx and not all(f["flex"] for f in ({"give": [fg], "get": [fr], "both": [fg, fr]}.get(fx) or [])):
        out.append("flex")
    if n.get("gap") and fg["h"] and fr["h"] and abs(fg["h"] - fr["h"]) > int(n["gap"]):
        out.append("gap")
    if n.get("req") and not (set(n["req"]) & (fg["traits"] | fr["traits"])):
        out.append("req")
    if r.get("body") and fr["sex"] not in (None, r["body"]):
        out.append("body")
    mix = [m for m in r.get("mix") or [] if len(m) == 2]
    if mix and r.get("cat") != "group" and len(fg["x"] + fr["x"]) == 2 and fg["x"] + fr["x"] not in mix:
        out.append("mix")
    return out


def _fits_mix(mixes, here: str) -> bool:
    """A group pose's sex mixes against the bodies here ('MFF…'): some mix needs no more M/F than are here."""
    from collections import Counter
    have = Counter(here)
    return not mixes or any(all(Counter(m)[x] <= have[x] for x in "MF") for m in mixes)


def allowed(save, give, get, acts=None, people: int = 2, memo=None, sexes: str = None) -> list:
    """Pose ids open to this pair, either way round (acts = only poses of these acts) · group poses only when `people` ≥ 3
    (≤ group_max) and — `sexes` = the bodies here as 'MFF…' — one of the pose's sex mixes fits them (10-19: 183 group
    rows; a man with two women sees the FFM ones, not MMMF)."""
    memo = {} if memo is None else memo
    out = []
    for k, r in poses(save.db).items():
        if r.get("cat") == "group":
            if not (3 <= people and int(r.get("people") or 3) <= min(people, int(table()["group_max"]))):
                continue
            if sexes is not None and not _fits_mix(r.get("mix"), sexes):
                continue
        elif acts and not (set(r.get("acts") or []) & set(acts)):
            continue
        elif blockers(save, r, give, get, memo=memo) and blockers(save, r, get, give, memo=memo):
            continue
        out.append(k)
    return out


# ── the player's words ─────────────────────────────────────────────────────────────────────────────
def _terms(db=None) -> list:
    """[(term, pose)] longest first — names, ท่า… aliases and long ones, the curated everyday words."""
    st = say_table()
    mn = int(st.get("min_len") or 6)
    out = []
    for k, r in poses(db).items():
        for a in [r.get("en"), r.get("th")] + list(r.get("aliases") or []):
            a = str(a or "").strip()
            if a and (a == r.get("en") or a == r.get("th") or a.startswith("ท่า") or len(a) >= mn):
                out.append((a.lower(), k))
    for k, ws in (st.get("words") or {}).items():
        out += [(str(w).lower(), k) for w in ws]
    return sorted(dict.fromkeys(out), key=lambda x: -len(x[0]))


def _hits(text: str, terms) -> list:
    """[(start, end, value)] — whole words for latin terms · a term inside an already-taken span is not counted again ·
    a negation right before it in the same clause drops it."""
    low = str(text or "").lower()
    neg = say_table().get("neg") or []
    taken, out = [], []
    for term, v in terms:
        pat = (r"(?<![a-z])" + re.escape(term) + r"(?![a-z])") if term.isascii() else re.escape(term)
        for m in re.finditer(pat, low):
            if any(s <= m.start() < e for s, e in taken):
                continue
            before = re.split(r"[\n.!?,\"“”]", low[max(0, m.start() - 24):m.start()])[-1]
            if any(before.rstrip().endswith(n) for n in neg):
                continue
            taken.append((m.start(), m.end()))
            out.append((m.start(), m.end(), v))
    return sorted(out)


def player_pick(text: str, db=None) -> dict:
    """{"pose": id|None, "mods": [..], "at": id|None} from the player's own line — the last pose named wins (a line that
    moves from one to another ends in the second)."""
    ps = _hits(text, _terms(db))
    ms = _hits(text, sorted({(str(w).lower(), k) for k, r in mods().items() for w in r.get("words") or []}, key=lambda x: -len(x[0])))
    fa = _hits(text, sorted({(str(w).lower(), k) for k, r in table()["finish_at"].items() for w in r.get("words") or []},
                            key=lambda x: -len(x[0])))
    out = {"pose": ps[-1][2] if ps else None, "mods": list(dict.fromkeys(v for _s, _e, v in ms)),
           "at": fa[-1][2] if fa else None}
    if not out["pose"]:                                  # 10-19 เจ้านาย: the player's OWN description of the arrangement →
        low = str(text or "").lower()                    # the closest pose (the Auditor matches it) · none close → theirs as written
        out["described"] = any(str(w).lower() in low for w in say_table().get("describe") or [])
    return out


def cue_cat(text: str):
    """A category the player's words point at without naming a pose ('ลึกจนสุดคอ' → deepthroat) — None."""
    low = str(text or "").lower()
    return next((c for c, ws in (say_table().get("cat_cues") or {}).items() if any(str(w).lower() in low for w in ws)), None)


def in_cat(save, pid, cat, give, get):
    """The pose of `cat` closest to `pid`: the same two postures first, then one of them, then any the pair can do."""
    r = spec(pid, save.db)
    fr = r.get("frame") or {}
    best, score = None, -1
    for k, x in poses(save.db).items():
        if x.get("cat") != cat or (r.get("acts") and not set(x.get("acts") or []) & set(r.get("acts") or [])):
            continue
        xf = x.get("frame") or {}
        sc = (2 if xf.get("give") == fr.get("give") else 0) + (2 if xf.get("get") == fr.get("get") else 0) \
            + (1 if not blockers(save, x, give, get) else -5)
        if sc > score:
            best, score = k, sc
    return best


def group_cover(save, labels: list, pid: str):
    """BODYCHANNELS 11-13 · which roles of a group pose this turn's labels actually fill. วัฒน์ `เส้นสอง` T219-T222:
    the Auditor sent `kneeling_breast_oral` on one pair's label while only the kiss/breast role happened; the engine
    kept the pose and never said role a (oral) was empty. → (assignment {role: actor}, filled {role}, missing {role}).
    Works even when fewer people than roles are in the labels (unassigned roles are missing)."""
    from itertools import permutations
    r = spec(pid, save.db)
    roles = r.get("roles") or {}
    if r.get("cat") != "group" or not roles:
        return {}, set(), set()
    ppl = list(dict.fromkeys(a for ev in labels for a in (ev.get("who"), ev.get("with")) if a))
    keys = sorted(roles)
    if not ppl:
        return {}, set(), set(keys)
    sx = {a: _sex_letter(save, a) for a in ppl}
    edges = [(ev.get("who"), ev.get("with"), str(ev.get("act") or "")) for ev in labels
             if ev.get("who") != ev.get("with")]
    does = {(k_, d["to"], d["act"]) for k_, v in roles.items() for d in v.get("does") or []}
    best = None
    for pick in permutations(ppl, min(len(ppl), len(keys))):
        asg = dict(zip(keys, pick))
        if any(roles[k_].get("body") in ("M", "F") and roles[k_].get("body") != sx[a] for k_, a in asg.items()):
            continue
        inv = {a: k_ for k_, a in asg.items()}
        filled, score = set(), 0
        for w, t, act in edges:
            kw, kt = inv.get(w), inv.get(t)
            if kw is None or kt is None:
                continue
            if (kw, kt, act) in does:
                filled.add(kw); score += 1
            elif (kt, kw, act) in does:
                filled.add(kt); score += 1
        if best is None or score > best[0] or (score == best[0] and len(filled) > len(best[1])):
            best = (score, filled, asg)
    if not best:
        return {}, set(), set(keys)
    _score, filled, asg = best
    return asg, filled, set(keys) - filled


def infer_group(save, labels: list):
    """3-4 people in this turn's sex labels and no group pose on them (live K10: the Auditor sent the pairs, never the group)
    → the group pose whose roles match them best: bodies fit the mix exactly, each label (who → with, act) found as a
    role's `does` (a mutual act either way). → (pose id, {role: actor}) or None."""
    from collections import Counter
    from itertools import permutations
    ppl = list(dict.fromkeys(a for ev in labels for a in (ev.get("who"), ev.get("with")) if a))
    if not 3 <= len(ppl) <= int(table()["group_max"]):
        return None
    sx = {a: _sex_letter(save, a) for a in ppl}
    edges = [(ev.get("who"), ev.get("with"), str(ev.get("act") or "")) for ev in labels if ev.get("who") != ev.get("with")]
    best, top = None, 0
    for k, r in poses(save.db).items():
        if r.get("cat") != "group" or int(r.get("people") or 0) != len(ppl):
            continue
        if r.get("mix") and not any(Counter(m) == Counter(sx.values()) for m in r["mix"]):
            continue
        roles = r.get("roles") or {}
        keys = sorted(roles)
        for perm in permutations(ppl, len(keys)):
            asg = dict(zip(keys, perm))
            if any(roles[k_]["body"] in "MF" and roles[k_]["body"] != sx[a] for k_, a in asg.items()):
                continue
            inv = {a: k_ for k_, a in asg.items()}
            does = {(k_, d["to"], d["act"]) for k_, v in roles.items() for d in v.get("does") or []}
            sc = sum(1 for w, t, a in edges if (inv.get(w), inv.get(t), a) in does or (inv.get(t), inv.get(w), a) in does)
            if sc > top:
                best, top = (k, asg), sc
    return best if top >= 2 else None


# ── a label's pose → what it does ─────────────────────────────────────────────────────────────────
def fix_label(ev: dict, db=None):
    """The sex label's pose fields, mapped onto the catalog — never a reason to drop the label itself: an unknown pose or
    mod is simply not used."""
    if ev.get("pose") is not None:
        pid = pose_id(ev["pose"], db)
        if pid:
            ev["pose"] = pid
        else:
            ev["pose_raw"] = ev.pop("pose")
    if ev.get("mods") is not None:
        ms = ev["mods"] if isinstance(ev["mods"], list) else re.split(r"[,\s·]+", str(ev["mods"]))
        ev["mods"] = [m for m in (str(x).strip().lower() for x in ms) if m in mods()] or None
        if ev["mods"] is None:
            ev.pop("mods")
    if ev.get("at") is not None and ev["at"] not in table()["finish_at"]:
        ev.pop("at")


def strain_shift(ev: dict, db=None) -> int:
    """How much tighter this pose makes the fit (depth · the row's own strain)."""
    r = spec(ev.get("pose"), db)
    if not r:
        return 0
    if r.get("strain") is not None:
        return int(r["strain"])
    return int(table()["depth_strain"].get(r.get("depth") or "mid", 0))


def rise_x(ev: dict, db=None) -> Fraction:
    """The arousal step's multiplier from the pose's own rise and the mods' (±1 each = ×5/4 · ×4/5)."""
    n = int(spec(ev.get("pose"), db).get("rise") or 0) + sum(int(mods().get(m, {}).get("rise") or 0) for m in ev.get("mods") or [])
    n = max(-2, min(2, n))
    return Fraction(5, 4) ** n if n >= 0 else Fraction(4, 5) ** (-n)


def roles_of(save, ev: dict) -> tuple:
    """(give, get) of this label for the pose: the one who enters/does gives (intim.roles), the other gets."""
    from . import intim as IN
    rl = IN.roles(save, dict(ev, act=IN.act_id(ev.get("act")) or ev.get("act")))
    give = next((a for a, r in rl.items() if r.get("give") and not r.get("get")), ev.get("who"))
    get = next((a for a in rl if a != give), ev.get("with"))
    return give, get


def apply(save, ev: dict, out: dict, now_min: int, turn: int, place=None, locked=None) -> dict:
    """④ after intim.apply_sex · keep the pose on both bodies (pose_state), see what is new. → {pose, give, get, first,
    changed, on, mods, skill {id: word}, tired, never [ids], fav [ids], locked} · {} when the label has no pose."""
    pid = ev.get("pose")
    if not pid and ev.get("pose_free"):                 # the player's own arrangement: kept so the next turn goes on in it
        give, get = roles_of(save, ev)
        for me, other in ((give, get), (get, give)):
            if me:
                s = state(save.db, me)
                s["now"] = {"pose": None, "free": str(ev["pose_free"]), "with": other, "act": ev.get("act"),
                            "since_turn": int(turn), "since_min": int(now_min), "last_turn": int(turn)}
                save_state(save.db, me, s)
        return {"pose": None, "free": str(ev["pose_free"]), "give": give, "get": get, "first": [], "changed": False,
                "mods": list(ev.get("mods") or []), "skill": {}, "never": [], "fav": [], "locked": True, "on": None}
    if not pid:
        return {}
    r = spec(pid, save.db)
    give, get = roles_of(save, ev)
    res = {"pose": pid, "give": give, "get": get, "first": [], "changed": False, "mods": list(ev.get("mods") or []),
           "described": bool(ev.get("pose_described")),
           "skill": {}, "never": [], "fav": [], "locked": bool(locked), "cat": r.get("cat"),
           "on": resolve_on(save, place, ev.get("on"), ev.get("on_h"), get) if ev.get("on") else None}
    for me, other in ((give, get), (get, give)):
        if not me:
            continue
        s = state(save.db, me)
        now = s["now"]
        if now.get("pose") != pid or now.get("with") != other:
            res["changed"] = True
            seen = s["seen"].setdefault(pid, {"n": 0})
            seen["n"] = int(seen.get("n") or 0) + 1
            if seen["n"] == 1:
                seen["first_turn"], seen["first_with"] = int(turn), other
                res["first"].append(me)
            s["now"] = {"pose": pid, "with": other, "act": ev.get("act"), "since_turn": int(turn), "since_min": int(now_min)}
        else:                                            # V1FEEL C3 · same pose, a new act (grind → sex): `now.act` is
            act_now = str(ev.get("act") or "")            # the body's act THIS turn — it moves even when the arrangement
            if act_now and s["now"].get("act") != act_now:   # does not (วัฒน์ T26–T38: `sex:sex` labels, `now.act` stuck
                s["now"]["act"] = act_now                     # at "grind" since T18; every condition read the wrong act)
        s["now"]["mods"] = res["mods"]
        if res["on"]:
            s["now"]["on"] = res["on"]["id"]
        s["seen"].setdefault(pid, {"n": 1})["last_turn"] = int(turn)
        save_state(save.db, me, s)
        res["skill"][me] = skill_word(save, me)
        pf = prefs(save.db, me)
        if pid in (pf.get("never") or {}):
            res["never"].append(me)
        if pid in (pf.get("fav") or {}):
            res["fav"].append(me)
    return res


def _debit(save, a: str, d: int, pre=None, now=None):
    """FB9 F3 · take `d` points of strength from `a` → points taken, or None when the body has no such value. `pre` = the
    strength before this turn's walk: the walk regained some over the very minutes of the act, and a body that works regains
    nothing — so it never ends above pre − d. `now` = the turn's end minute: the body is then exerting for lock_min more."""
    from . import store
    from .values import clamp, num
    st = store.load(save.db, "actor", a)
    vid = table()["tired_value"]
    if not st or vid not in st["values"]:
        return None
    from .bodies import rules, race_of, _known
    row = (rules().view(_known(race_of(save.actors.get(a) or {}, save.db))) or {}).get(vid) or {}
    cur = old = num(st["values"][vid])
    if pre and a in pre:
        old = min(old, num(pre[a]))
    st["values"][vid] = clamp(row, old - d) if row else max(0, old - d)
    if st["values"][vid] != cur:
        store.save(save.db, st)
    if now is not None:
        from . import stamina as STM
        STM.mark_exerting(save, a, now)
    return d


def stamina_cost(save, res: dict, mins: int, pre=None, now=None) -> dict:
    """tired → the strength value (poses.json tired_value) for the minutes in the pose (per side) · {id: points taken}."""
    from . import store
    from .values import clamp, num
    if not res or not mins:
        return {}
    r = spec(res["pose"], save.db)
    per = table().get("tired_per_hour") or {"low": 4, "mid": 10, "high": 20}
    extra = sum(int(mods().get(m, {}).get("tired") or 0) for m in res.get("mods") or [])
    out = {}
    for side in ("give", "get"):
        a = res.get(side)
        lv = (r.get("tired") or {}).get(side) or "mid"
        if not a:
            continue
        lvs = ["low", "mid", "high"]
        lv = lvs[min(2, lvs.index(lv) + extra)] if lv in lvs else "mid"
        d = round(int(per.get(lv, 10)) * min(int(mins), 240) / 60)
        if _debit(save, a, d, pre, now):
            out[a] = d
    return out


def act_stamina_cost(save, ev: dict, out: dict, mins: int, pre=None, now=None) -> dict:
    """10-?? NEEDFIX · an act with no pose in it still tires the bodies (แรง = เหนื่อย · need.sleep is ง่วง):
    the act's own group sets the rate (pen heaviest, skin/kiss lightest), the one only receiving is one step
    lighter, a fast/rough label one step heavier. This is the path a sex label takes when no pose was applied
    (the pair's first turns, or a pose the catalog does not have) — a held/named pose goes through stamina_cost
    instead, so nothing is charged twice. → {id: points taken} (empty when nothing was charged)."""
    from . import store
    from .intim import act_spec
    from .values import clamp, num
    if not out or not mins or not out.get("roles"):
        return {}
    t = table()
    per = t.get("tired_act_per_hour") or t.get("tired_per_hour") or {"low": 8, "mid": 16, "high": 30}
    by_group = t.get("tired_act_group") or {}
    base = by_group.get((act_spec(out.get("act")) or {}).get("group") or "") or "low"
    lvs = ["low", "mid", "high"]
    extra = sum(int(mods().get(m, {}).get("tired") or 0) for m in ev.get("mods") or [])
    taken = {}
    for a, r in out["roles"].items():
        lv = base
        if r.get("get") and not r.get("give"):            # the one under / taking it works less than the one giving
            lv = lvs[max(0, lvs.index(lv) - 1)]
        lv = lvs[min(2, lvs.index(lv) + extra)]
        d = round(int(per.get(lv, 8)) * min(int(mins), 240) / 60)
        if _debit(save, a, d, pre, now):
            taken[a] = d
    return taken


def clear(save, a):
    """The act is over for this body — nothing held now (the history stays)."""
    s = state(save.db, a)
    if s.get("now"):
        s["now"] = {}
        save_state(save.db, a, s)


# ── words ──────────────────────────────────────────────────────────────────────────────────────────
def asks_name(text: str) -> bool:
    """The player asks, inside the story, what a position is called (pose_say.json ask_name)."""
    low = str(text or "").lower()
    return any(re.search(p, low) for p in say_table().get("ask_name") or [])


def _leak_terms(db=None) -> list:
    t = [str(w) for w in say_table().get("leak_words") or []]
    for r in poses(db).values():
        en, th = str(r.get("en") or ""), str(r.get("th") or "")
        if len(en) >= 6:
            t.append(en)
        if len(th) >= 4:
            t.append(th)
    skip = set(say_table().get("leak_skip") or [])
    return sorted(set(t) - skip, key=len, reverse=True)


def name_leaks(text: str, db=None, player_input: str = "") -> list:
    """Position names in the prose (เจ้านาย 10-19: describe the arrangement, never name it) — the player's own quoted words
    are theirs, and a turn where the player asked what it is called may name it (a character's answer)."""
    if asks_name(player_input):
        return []
    body = str(text or "")
    quoted = " ".join(re.findall(r"[\"“]([^\"”]*)[\"”]", str(player_input or "")))
    low = body.lower()
    out = []
    for w in _leak_terms(db):
        wl = w.lower()
        pat = (r"(?<![a-z])" + re.escape(wl) + r"(?![a-z])") if wl.isascii() else re.escape(wl)
        if re.search(pat, low) and wl not in quoted.lower() and not any(wl in o.lower() for o in out):
            out.append(w)
    return out


def group_line(save, res: dict) -> str:
    """The Narrator's line for a 3-4 person arrangement: the pose's line with each role's real name, each one's posture."""
    r = spec(res["group"], save.db)
    asg = res.get("assign") or {}
    say = str(r.get("say") or "")
    for k_, a in asg.items():
        say = say.replace("{" + k_ + "}", save.name(a))
    who = " · ".join(f"{save.name(a)} {(r.get('roles') or {}).get(k_, {}).get('frame', '')}" for k_, a in asg.items())
    return f"all {len(asg)} together: {say} ({who})"


def say_line(save, res: dict, named: bool = False) -> str:
    """The Narrator's [POSITION] line for one pose result — English (the house style for the prose's facts). The pose's
    NAME is left out (เจ้านาย 10-19: the prose describes the arrangement, it never names it) — `named` = the player asked
    in the story what it is called: the name rides along for a character to answer with, in their own knowledge."""
    nm = save.name
    if res.get("free"):                                  # the player's own arrangement, matching nothing in the catalog
        return (f"{nm(res.get('give'))}+{nm(res.get('get'))}: the player's own arrangement (no catalog pose) — "
                f"{res['free']} — write exactly what the player described")
    r = spec(res["pose"], save.db)
    g, t = res.get("give"), res.get("get")
    say = str(r.get("say") or "").replace("{g}", nm(g) if g else "").replace("{r}", nm(t) if t else "")
    bits = [f"{nm(g)}+{nm(t)}: {say}"]
    if named:
        bits.append(f"the player asked in the story what this is called: its common name is «{r.get('en')}» ({r.get('th')}) — "
                    "a character may answer in their own words and knowledge (they may not know it, or call it something else); "
                    "the narration itself still never labels it")
    if res.get("on"):
        o = res["on"]
        bits.append(f"on the {o['th']} ({o['level']}" + (f", {o['feel']}" if o.get("feel") else "")
                    + (f", {o['steady']}" if o.get("steady") not in (None, "", "stable") else "") + ")" + (f" — {o['say']}" if o.get("say") else ""))
    if res.get("mods"):
        bits.append("how: " + ", ".join(mods()[m]["say"] for m in res["mods"] if m in mods()))
    for a, w in (res.get("skill") or {}).items():
        bits.append(f"{nm(a)}: {w.split(' — ')[0]}")
    traits = r.get("traits") or {}
    for side, a in (("give", g), ("get", t)):
        if not a:
            continue
        for tr in sorted(bodytraits(save, a)):
            row = traits.get(tr)
            line = row["say"] if row and row.get("side") in (side, "both") else table()["bodytraits"][tr]["say"]
            bits.append(f"{nm(a)}'s {table()['bodytraits'][tr]['th']}: {line}")
    if res.get("first"):
        bits.append("first time in this position for " + ", ".join(nm(a) for a in res["first"]))
    if res.get("fav"):
        bits.append("a favourite of " + ", ".join(nm(a) for a in res["fav"]))
    if res.get("never"):
        bits.append("NOT willing to be in this position: " + ", ".join(nm(a) for a in res["never"]) + " (it shows — resistance, not pleasure)")
    nx = [str(spec(x, save.db).get("say") or "").replace("{g}", nm(g) if g else "").replace("{r}", nm(t) if t else "")
          for x in (r.get("next") or [])[:2] if spec(x, save.db)]
    if nx:
        bits.append("could shift next into: " + " / ".join(x.split(";")[0] for x in nx))
    return " · ".join(b for b in bits if b)


# ── the Wingman's checks ───────────────────────────────────────────────────────────────────────────
FRAMES = ("held", "kneeling", "lying", "sitting", "standing")
LEVELS = ("floor", "low", "seat", "waist", "chest", "wall", "none")
SHAPES = ("flat", "edge", "round", "vertical", "narrow", "step", "pile", "seat_back", "hanging")


def pose_errors(r: dict) -> list:
    """What is wrong with one world pose row before it is saved (/ท่า in the world room)."""
    from . import intim as IN
    errs = []
    if not str(r.get("en") or "").strip():
        errs.append("en: the English name (the name in the system)")
    if r.get("cat") not in cats():
        errs.append(f"cat: one of {' '.join(cats())}")
    bad = [a for a in r.get("acts") or [] if a not in IN.acts()]
    if bad or not r.get("acts"):
        errs.append(f"acts: act ids ({' '.join(IN.acts())})" + (f" — unknown {bad}" if bad else ""))
    fr = r.get("frame") or {}
    if r.get("cat") != "group" and not (fr.get("give") in FRAMES and fr.get("get") in FRAMES):
        errs.append(f"frame: {{give, get}} each one of {' '.join(FRAMES)}")
    if not str(r.get("say") or "").strip():
        errs.append("say: one English line for the Narrator with {g} and {r}")
    if any(x not in LEVELS for x in r.get("on") or []):
        errs.append(f"on: levels from {' '.join(LEVELS)}")
    if r.get("depth") not in (None, "shallow", "mid", "deep"):
        errs.append("depth: shallow | mid | deep")
    if r.get("tier") not in (None, 0, 1, 2):
        errs.append("tier: 0 | 1 | 2")
    req = (r.get("needs") or {}).get("req") or []
    if any(t not in table()["bodytraits"] for t in req):
        errs.append(f"needs.req: traits from {' '.join(table()['bodytraits'])}")
    return errs


def prop_errors(r: dict) -> list:
    errs = []
    if not str(r.get("th") or "").strip():
        errs.append("th: the thing's name in the story language")
    if not isinstance(r.get("h"), int) or isinstance(r.get("h"), bool) or not 0 <= r["h"] <= 400:
        errs.append("h: height of the surface used, whole cm 0-400")
    if r.get("shape") not in SHAPES:
        errs.append(f"shape: one of {' '.join(SHAPES)}")
    return errs


def room_rel(save, place) -> str:
    """The room's remembered-supports file, relative to the save (for a Wingman card)."""
    return str(_room_fp(save, place).relative_to(Path(save.db)))
