"""v2 2.4.2 · the label-type registry — the ONE place a Beat Plan label type is defined.

A type is one module in beat/types/ that declares all six parts:
    T            the `t` it answers to
    schema()     {field: spec} — spec is ("actor", …) / ("place",) / ("enum", [..]) / ("text", max) / ("slot",)
                 enums come from the rule data (phase 1), never retyped here
    PROMPT_LINE  the one line that explains the type to the Auditor
    validate(ev, bc) → None | "why not"    (after the generic schema check passed)
    apply(ev, bc)    → [op]                ops the turn executes — a type never writes a file itself
    narr(ev, bc)     → str | None          what the Narrator is told (None = nothing)
    EXAMPLE      one label — used in the prompt AND in the tests
The Auditor's label section is BUILT from this registry, so adding a type is adding a file: its slot in
the answer shape comes with it (the "0/26 turns" lesson — a label with no slot in the shape is never
sent). tests/v2/beat_test.py refuses a type missing any part.
"""
import importlib
import json
import pkgutil
import re

from . import types as _types_pkg

PARTS = ("T", "schema", "PROMPT_LINE", "validate", "apply", "narr", "EXAMPLE")
PATHS = ("always", "ok", "fail")
# ACTIONWINS 11-13 · the label types that mean someone is touching the PC this turn. A plan that sends one of these and
# also walks that person out (exit/move) contradicts itself — the engine keeps the action and refuses the walk.
INTIMATE_LABELS = ("sex", "arouse")


class BeatCtx:
    """What a label is checked against: the save, and who/where the scene is at the start of ④."""

    def __init__(self, save, turn: int, here: str, present: list, eligible: list, now_min: int = 0):
        self.save = save
        self.turn = int(turn)
        self.here = here
        self.present = list(present)
        self.eligible = list(eligible)
        self.now_min = int(now_min)
        self.path = "always"        # which path the label being checked sits on
        self.claims = []            # (path, kind, key, value) — what valid labels already took
        self.refusals = []          # (path, code, info) — a thing/money label the world said no to (phase 4 4.4)
        self.player_input = ""      # 5F.2 · the PC's child is named only by the player's own words
        self.pc_at = None           # SHIPPLAY 12-27 · where the plan says the PC ends the turn (pc_at_of)
        self.final = False          # TRUEHEART 12-27 · the last answer of this turn: who it still shows under this roof comes in
        self.stays = {}            # ZOMFIX 12-30 · who the same answer's cast keeps in this room (_stays)
        self.waking = False         # 5G · the auto turn after near death (rescue)
        self._ledgers = {}
        # ACTIONWINS 11-13 · who this same plan gives an intimate label with the PC. Filled once in check_plan before
        # any label is checked, so exit/move (checked before sex/arouse) can already see it. Per path: a `fail` walk is
        # not blocked by a `sex` label that only exists on the `ok` fork.
        self.intimate_with = set()
        self.intimate_by_path = {p: set() for p in PATHS}

    def intimate_partners(self) -> set:
        """The people the answer is touching with the PC on the path being checked. An `always` walk can land on either
        fork, so it sees both; an `ok`/`fail` walk sees only `always` + its own fork."""
        if self.path == "always":
            return set(self.intimate_with)
        return set(self.intimate_by_path.get("always") or ()) | set(self.intimate_by_path.get(self.path) or ())

    def ledger(self):
        """Phase 4 · the things a label checks against, AFTER the labels before it on the same path: buy the
        bread, then eat it. `always` is one ledger; ok and fail each fork it (all `always` labels are checked
        first), so a path never sees what only the other path did. Never written — the turn re-runs the
        chosen path's labels on a real ledger in ④."""
        from ..items import ledger_for
        if "always" not in self._ledgers:
            self._ledgers["always"] = ledger_for(self.save, self.now_min, self.turn)
        if self.path not in self._ledgers:
            self._ledgers[self.path] = self._ledgers["always"].fork()
        return self._ledgers[self.path]

    def _compatible(self, p):
        return p == "always" or self.path == "always" or p == self.path   # ok and fail never both happen

    def claimed(self, kind, key):
        """The value a valid label on a compatible path already claimed for (kind, key), else None.
        One person can walk to one place per turn (loc_afford: asked one label at a time, the model
        sent the same person to two kitchens in one sentence)."""
        for p, k, kk, v in self.claims:
            if k == kind and kk == key and self._compatible(p):
                return v
        return None

    def claim(self, kind, key, value):
        self.claims.append((self.path, kind, key, value))

    @property
    def entering(self):
        return [kk for _p, k, kk, _v in self.claims if k == "enter"]

    def moved_to(self, aid):
        return next((v for _p, k, kk, v in self.claims if k == "move" and kk == aid), None)

    def in_scene(self, aid):
        return aid == "pc" or aid in self.present or aid in self.entering

    def met_there(self, aid):
        """PACE (10-12): someone at the place the PC walks to THIS turn (a move label already claimed) — the cast may
        hold them (check_plan), and so may the body labels: "I go to the kitchen and can't take my eyes off her" was
        refused 'not in the scene' even with the Auditor's label right."""
        dest = self.moved_to("pc")
        return bool(dest) and aid != "pc" and aid in self.save.present(dest)


def load_types(pkg=None) -> dict:
    pkg = pkg or _types_pkg
    out = {}
    for m in pkgutil.iter_modules(pkg.__path__):
        mod = importlib.import_module(f"{pkg.__name__}.{m.name}")
        out[getattr(mod, "T", m.name)] = mod
    return dict(sorted(out.items()))


def for_campaign(save, types=None) -> dict:
    """The types this campaign offers: a MATURE type (sex) only where the mature layer is on — never even in the prompt
    of a campaign that has it off (phase 5 5F.1)."""
    types = types or load_types()
    # 6D · a type may say it has nothing to do in a world (`offered(save)` false: no factions → no `law`/`faction`) —
    # never in that world's prompt, so a world without the system pays nothing for it
    types = {t: m for t, m in types.items() if not hasattr(m, "offered") or m.offered(save)}
    if (getattr(save, "meta", None) or {}).get("mature") is True:
        return types
    return {t: m for t, m in types.items() if not getattr(m, "MATURE", False)}


def missing_parts(mod) -> list:
    return [p for p in PARTS if not getattr(mod, p, None)]


def _check_field(spec, val, bc):
    kind = spec[0]
    if kind in ("actor", "opt_actor"):
        if not isinstance(val, str) or (val != "pc" and val not in bc.save.actors):
            return f"unknown actor {val!r}"
    elif kind == "actor_or_name":                  # STATFREEZE 12-21 · S4 · an actor id, or (wound/die only) a nameless person in the scene as free text
        if not isinstance(val, str) or not val.strip() or len(val) > spec[1]:
            return f"actor id or a name of 1-{spec[1]} ch"
    elif kind in ("place", "opt_place"):
        if not isinstance(val, str) or val not in bc.save.places:
            return f"unknown place {val!r}"
    elif kind in ("owner", "opt_owner"):
        ok_ = isinstance(val, str) and ((val.startswith("place:") and val[6:] in bc.save.places)
                                        or val == "pc" or val in bc.save.actors)
        if not ok_:
            return f"unknown owner {val!r} (an actor id, or place:<id>)"
    elif kind == "enum":                                 # a 3rd element = values only the engine itself writes (never shown)
        if val not in spec[1] and val not in (spec[2] if len(spec) > 2 else ()):
            return f"{val!r} not in {spec[1]}"
    elif kind == "text":
        if not isinstance(val, str) or not val.strip() or len(val) > spec[1]:
            return f"text empty or over {spec[1]} ch"
    elif kind == "opt_text":
        if val is not None and (not isinstance(val, str) or len(val) > spec[1]):
            return f"text over {spec[1]} ch"
    elif kind == "opt_int":
        val = int(val) if isinstance(val, str) and val.strip().isdigit() else val
        if isinstance(val, bool) or not isinstance(val, int) or not 1 <= val <= spec[1]:
            return f"{val!r} is not a whole number 1-{spec[1]}"
    elif kind == "opt_obj":
        if not isinstance(val, dict) or not set(spec[1]) <= set(val):
            return f"needs an object with {list(spec[1])}"
    elif kind == "opt_enum":
        if val not in spec[1] and not (len(spec) > 2 and spec[2] == "cosmos_methods" and _cosmos_method(bc, val)):
            return f"{val!r} not in {spec[1]}"
    return None


def _cosmos_method(bc, val) -> bool:
    """MAPGEN G5.2 · a way of travel only a cosmos campaign has (atlas.table(db) lists it there, never elsewhere)."""
    from .. import atlas
    return val in atlas.table(bc.save.db)["methods"]


def check_label(ev, bc, types) -> str | None:
    if not isinstance(ev, dict):
        return "not an object"
    mod = types.get(ev.get("t"))
    if mod is None:
        return f"unknown type {ev.get('t')!r}"
    if getattr(mod, "MATURE", False) and (getattr(bc.save, "meta", None) or {}).get("mature") is not True:
        return f"unknown type {ev.get('t')!r}"           # the layer is off: the type does not exist here
    if hasattr(mod, "fix"):
        mod.fix(ev)                                    # ACTS · a type may map what the model sent onto its own words first
    for field, spec in mod.schema().items():           # TRUEHEART 12-27 · from:"halden_service_station": a bare place id is that place, not an unknown owner
        if spec[0] in ("owner", "opt_owner") and isinstance(ev.get(field), str) and ev[field] in bc.save.places and ev[field] not in bc.save.actors:
            ev[field] = f"place:{ev[field]}"
    why_c = _cosmos_names(ev, mod, bc)                 # MAPGEN G5.7 · a place NAME the generator has: a real place (if known) or a refusal
    if why_c:
        return why_c
    for field, spec in mod.schema().items():
        opt = spec[0].startswith("opt_")
        if field not in ev or ev[field] in (None, ""):
            if opt:
                continue
            return f"missing {field}"
        why = _check_field(spec, ev[field], bc)
        if why:
            return f"{field}: {why}"
    return mod.validate(ev, bc)


def _cosmos_names(ev, mod, bc):
    """MAPGEN G5.7 · pure name matching, only in a cosmos campaign, only for a place field whose value is not a place yet. Known to the
    character → made real once and the field is rewritten to its id · in the generator but unknown to them → a travel refusal (the same
    style as a shut gate) · not in the generator → untouched (the old 'unknown place' answer)."""
    from ..cosmos import world as _cw
    if not _cw.enabled(bc.save.db):
        return None
    from ..cosmos import journey as _jr, materialize as _mt
    for field, spec in mod.schema().items():
        v = ev.get(field)
        if spec[0] not in ("place", "opt_place") or not isinstance(v, str) or v in bc.save.places:
            continue
        ref = _jr.resolve_ref(bc.save, v)
        if ref is None:
            continue
        how = _jr.knows(bc.save, ref)
        if how is None:
            if ev.get("t") == "move":
                bc.refusals.append((bc.path, "travel", {"to": v, "why": "hidden"}))
                return "refused:travel:hidden"
            continue
        card = _mt.touch(bc.save, ref, how="heard", by="name")
        if card:
            ev[field] = card["id"]
    return None


def prompt_section(types=None, mature: bool = True) -> str:
    """The Auditor's label list, one line per type, in registry order (stable → layer A cache). A type may name enum
    values that belong to the mature layer (`mature_values()` → {field: [values]}): off, they are not even listed."""
    types = types or load_types()
    lines = []
    for t, mod in types.items():
        hide = {} if mature or not hasattr(mod, "mature_values") else mod.mature_values()
        sch = {k: ((v[0], [x for x in v[1] if x not in hide.get(k, ())]) + tuple(v[2:]) if k in hide else v) for k, v in mod.schema().items()}
        fields = ", ".join(f'"{k}":{_spec_hint(v)}' for k, v in sch.items())
        lines.append(f"- {t} {{{fields}}} — {mod.PROMPT_LINE} · e.g. "
                     + json.dumps(mod.EXAMPLE, ensure_ascii=False, separators=(",", ":")))
    return "\n".join(lines)


def _spec_hint(spec):
    k = spec[0]
    if k == "enum":
        return "|".join(str(x) for x in spec[1])
    if k == "opt_enum":
        return "|".join(str(x) for x in spec[1]) + "?"
    if k == "opt_obj":
        return "{" + ",".join(spec[1]) + "}?"
    return {"actor": "<actor id>", "actor_or_name": "<actor id|name of someone with no card>", "place": "<place id>", "text": "<text>", "opt_text": "<text?>",
            "opt_int": "<n?>", "opt_actor": "<actor id?>", "owner": "<actor id|place:id>", "opt_owner": "<actor id|place:id?>"}.get(k, k)


# ── the whole plan ──────────────────────────────────────────────────────────────────────────────
ACT_DIFF = ("easy", "normal", "hard", "extreme")    # the numbers live in data/skills/skills.json (phase 4 4.6)
ACT_SIZE = ("none", "touch", "beat", "scene", "task", "long")  # six rungs, fallback only (clock.py) · NODETIME 11-09
ACT_SIZE_ALIASES = {"short": "beat", "quick": "beat", "normal": "beat", "moment": "touch", "instant": "touch",
                    "exchange": "scene", "conversation": "scene", "work": "task", "extended": "long", "major": "long"}
ACT_MIN_CAP = 120                                   # minutes a single turn may charge (the clock's cap)


def act_min_of(raw_act) -> int | None:
    """NODETIME 11-09 · the director's `min` for this turn: whole minutes 0-120, or None when it sent
    no usable number. A string digit is accepted ("5"); anything else (a word, a bool, a placeholder)
    is None so the engine falls back to the size ladder rather than charging a made-up number."""
    if not isinstance(raw_act, dict):
        return None
    v = raw_act.get("min")
    if v is None or isinstance(v, bool):
        return None
    try:
        n = int(round(float(str(v).strip())))          # "5" · 5 · 5.4 → 5
    except (TypeError, ValueError):
        return None
    return max(0, min(ACT_MIN_CAP, n))
TONE_MODES = ("horror", "tense", "action", "mystery", "warm", "romantic", "erotic", "comic", "sad", "calm")


def plan_ok(raw) -> bool:
    """Shape gate for the retry (plan 2.4.3): a dict with a `beats` object that has start + end."""
    if not isinstance(raw, dict):
        return False
    b = raw.get("beats")
    return isinstance(b, dict) and bool(b.get("start")) and bool(b.get("end"))


def _labels(raw):
    ev = raw.get("ev")
    if isinstance(ev, list):
        ev = {"always": ev}
    ev = ev if isinstance(ev, dict) else {}
    out = {p: [x for x in (ev.get(p) or []) if x is not None] if isinstance(ev.get(p), list) else []
           for p in PATHS}
    for f in raw.get("fill") or [] if isinstance(raw.get("fill"), list) else []:
        if isinstance(f, dict):
            out["always"].append({"t": "fill", **{k: v for k, v in f.items() if k != "t"}})
    return out


NEXT_ACTS = ("sleep", "work", "eat", "leisure", "home", "errand", "stay")


def next_of(nx, bc: BeatCtx, notes: list, cid=None):
    """STABLE 2 (10-24) · a cast line's `next` {act, at?, min?} → the checked dict, or None. Only for a named person.
    act ∉ NEXT_ACTS → noted and dropped · `at` not a place → dropped alone · min clamped 1..720."""
    if not cid or not isinstance(nx, dict) or not nx.get("act"):
        return None
    act = str(nx["act"]).strip().lower()
    if act not in NEXT_ACTS:
        notes.append(f"next_unknown:{act[:20]}")
        return None
    out = {"act": act}
    at = nx.get("at")
    if isinstance(at, str) and at.strip() in bc.save.places:
        out["at"] = at.strip()
    n = nx.get("min")
    if isinstance(n, (int, float)) and not isinstance(n, bool) and n > 0:
        out["min"] = max(1, min(int(n), 720))
    if isinstance(nx.get("why"), str) and nx["why"].strip():
        out["why"] = nx["why"].strip()[:60]
    return out


def _names_in(save, aid: str, text: str) -> bool:
    """Is this person spoken of here, by their full name or the last part of it (เจ้าชายคอนราด → คอนราด)?"""
    card = save.actors.get(aid) or {}
    names = [save.name(aid), card.get("called"), card.get("nick"), *str(save.name(aid)).split()]
    if any(isinstance(n, str) and len(n) >= 3 and n in text for n in names):
        return True
    n = str(save.name(aid))                              # Thai titles are written on to the name: its last six letters are the name itself
    return len(n) > 8 and n[-6:] in text


def pc_at_of(raw: dict, bc: BeatCtx, labels: dict, notes: list):
    """STABLE 1b (10-24) · where the PC ends the turn, said by the planner EVERY turn — not a word the machine reads
    (เจ้านาย: "ให้ Audi บอก … แทนที่จะให้ระบบที่ไม่ได้ฉลาดเรื่องจับคำ"). Real play ชนบท T12-T27: the player left the bath
    for the kitchen with no move label, and the game kept the PC in the bath for 16 turns — silently. A move label is
    only sent on the turns the planner thinks of it; a field asked every turn tells "stayed" from "forgot".
        pc_at ≠ here, no PC move on any path → the machine adds that move (checked like any move: way · shut · unknown)
        pc_at ≠ every PC move's `to`          → note pc_at_conflict (the turn asks once)
    → the place id, or None (missing / not a place — noted)."""
    pa = raw.get("pc_at")
    pa = pa.strip() if isinstance(pa, str) else ""
    if not pa or pa.startswith("<"):
        notes.append("pc_at_missing")
        return None
    if pa not in bc.save.places:
        notes.append(f"pc_at_unknown:{pa[:40]}")
        return None
    bc.pc_at = pa
    from .. import atlas as AT0
    ship = AT0.own_ship(bc.save, pa)
    if ship and ship == AT0.own_ship(bc.save, bc.here):              # SHIPPLAY 12-27 · "goes to the dock" while still in the cockpit: the ship lies
        around = AT0.chain(bc.save, ship)                            # there already — nobody is put out of it (live: captain left on the quay)
        for p in PATHS:
            labels[p][:] = [ev for ev in labels[p] if not (isinstance(ev, dict) and ev.get("t") == "move" and ev.get("who") == "pc"
                                                           and ev.get("to") in around)]
    moves = [ev.get("to") for p in PATHS for ev in labels[p]
             if isinstance(ev, dict) and ev.get("t") == "move" and ev.get("who") == "pc"]
    if moves:
        if pa not in moves and not any(ship and AT0.ship_goes(bc.save, bc.here, m) == ship
                                       for m in moves if isinstance(m, str)):       # SHIPPLAY · the ship goes there, the PC stays aboard
            notes.append(f"pc_at_conflict:{moves[0]}|{pa}")
    elif pa != bc.here:
        # PLANPACE 11-10 · the director says where the scene IS — that answer stands (STABLE 1b) and the PC comes to
        # know the place by being there. Live 11-09 บ้านเหง่า T10–T37: `move` was refused ("the PC does not know of
        # master_bedroom") every turn while the prose had them in that bedroom, so the PC stayed behind, the cast came
        # back empty and the whole scene ran unmanaged for 29 turns.
        try:
            from .. import atlas as AT
            AT.learn(bc.save, place=pa, how="been", t_min=bc.now_min)
        except Exception:
            pass
        labels["always"].append({"t": "move", "who": "pc", "to": pa})
        # FARPLACE 12-29 · the move was forgotten for the friend too: told as standing at the gate in Paris, left at school by the save. On a
        # journey of hours the scene is the arrival, so whoever acts in it and stood with the PC came along.
        way = AT0.find(bc.save, bc.here, pa, t_min=bc.now_min)
        if way.get("ok") and way["min"] > 240:
            own = {ev.get("who") for p in PATHS for ev in labels[p] if isinstance(ev, dict) and ev.get("t") in ("move", "exit")}
            end = str((raw.get("beats") or {}).get("end") or "") if isinstance(raw.get("beats"), dict) else ""
            for c in raw.get("cast") or []:              # named where the turn ENDS: a teacher who only said goodbye is not on the train
                a = c.get("id") if isinstance(c, dict) else None
                if isinstance(a, str) and a != "pc" and a not in own and a in bc.present and _names_in(bc.save, a, end):
                    own.add(a)
                    labels["always"].append({"t": "move", "who": a, "to": pa})
        notes.append(f"pc_at_move:{pa}")
    return pa


def _same_roof(save, a: str, b: str) -> bool:
    """One building under the sky: an ancestor/descendant pair (a ship root and its kitchen · an inn and its room), or
    siblings whose shared parent can be slept in (two rooms of one inn). A town's two buildings are not one roof."""
    from .. import atlas
    if not a or not b:
        return False
    ca, cb = atlas.chain(save, a), atlas.chain(save, b)
    if not ca or not cb:
        return False
    if a in cb or b in ca:
        return True
    if len(ca) > 1 and len(cb) > 1 and ca[1] == cb[1]:
        try:
            from .. import lewd as LW
            return bool(LW._can(save, ca[1]) & {"sleep", "bed"})
        except Exception:
            return False
    return False


def _stays(raw: dict, bc) -> dict:
    """ZOMFIX 12-30 · ตึกปิดตาย T4-T6: the cast had มินตรา "นั่งลงบนเก้าอี้ในห้อง 512" while the same answer walked her out to
    304; the engine moved her, the page kept her on the chair, and every label on her after that was lost.
    → {id: the names of this room its `pos` carries, "" when only `next` says stay} for the cast the answer keeps here."""
    out, name = {}, str(bc.save.place_name(bc.here) or "")
    for c in raw.get("cast") or [] if isinstance(raw.get("cast"), list) else []:
        if not isinstance(c, dict) or not isinstance(c.get("id"), str):
            continue
        nx = c.get("next") if isinstance(c.get("next"), dict) else {}
        if nx.get("act") == "stay" and nx.get("at") in (None, "", bc.here):
            out[c["id"]] = ""
        elif len(name) >= 3 and re.search(re.escape(name) + r"(?!\d)", str(c.get("pos") or "")):
            out[c["id"]] = str(c["pos"])
    return out


def _join_same_building(bc, raw: dict, labels: dict, notes: list) -> list:
    """CONTINUITY (12-14) · the plan/beats put a named person in this scene, but the save has them one room away in the
    SAME building (a ship, a house) — e.g. the player moved to "my bedroom", the NPC was left in the kitchen and walks
    back in mid-scene. Without this every `sex`/`arouse`/`dress` label is rejected "not in the scene" for turn after turn
    while the prose keeps them together (measured: โลกไซไฟอวกาศต้นแบบ 4 T38–T54, arousal dead for 17 turns).
    Moves only people the plan itself involves, only inside one building, never asleep/away/dead; ≤2 a turn.
    → the ids joined (also noted as `joined:<id>`)."""
    ref = []
    for p in labels or {}:
        for ev in labels[p] or []:
            if not isinstance(ev, dict) or ev.get("t") not in ("sex", "arouse", "dress"):
                continue
            for k in ("who", "with", "by"):
                x = ev.get(k)
                if isinstance(x, str) and x and x != "pc" and x not in ref:
                    ref.append(x)
    # only an INTIMATE label moves a nearby person in: an ordinary cast line off-scene stays a repair (turn C5/C6),
    # never a teleport — the bug this fixes was arousal/labels dying, not general presence.
    here = getattr(bc, "here", "") or ""
    if not here:
        return []
    mine = here
    if not mine:
        return []
    joined = []
    for x in ref[:6]:
        if x in (getattr(bc, "present", None) or []) or x not in bc.save.actors:
            continue
        w = bc.save.where(x)
        if w == here:                                  # already in the room, just not listed as present
            if isinstance(getattr(bc, "present", None), list) and x not in bc.present:
                bc.present.append(x)
            continue
        try:
            if not w or not _same_roof(bc.save, w, mine):
                continue
            from .. import brain as B, away as AW, lifecycle as LC, store as ST
            if LC.is_dead(bc.save.db, x):
                continue
            if B.is_asleep((ST.load(bc.save.db, "actor", x) or {}).get("values")):
                continue
            if AW.until(bc.save.db, x, getattr(bc, "now_min", 0) or 0):
                continue
        except Exception:
            continue
        try:
            bc.save.set_where(x, here)
        except Exception:
            continue
        if isinstance(getattr(bc, "present", None), list):
            bc.present.append(x)
        joined.append(x)
        notes.append(f"joined:{x}")
        if len(joined) >= 2:
            break
    return joined


def _cast_walks_in(bc, raw: dict, labels: dict, pc_at, notes: list) -> None:
    """TRUEHEART 12-27 · asked once and the answer still has them in the cast, while the save has them in another room of the
    same building: the prose will show them either way (ยานขนส่ง: 35 of 190 turns — Lydia talked on the page and stood in the
    engine room in the save). They walk in, through the same door as any `enter` (asleep · away · their own hand still refuse)."""
    ends = {ev.get("to") for p in PATHS for ev in labels[p] if isinstance(ev, dict) and ev.get("t") == "move" and ev.get("who") == "pc"}
    ends |= {pc_at} if pc_at else set()
    named = {ev.get("who") for p in PATHS for ev in labels[p] if isinstance(ev, dict) and ev.get("t") in ("enter", "exit", "move")}
    for c in raw.get("cast") or [] if isinstance(raw.get("cast"), list) else []:
        cid = c.get("id") if isinstance(c, dict) else None
        if not isinstance(cid, str) or cid == "pc" or cid not in bc.save.actors or cid in bc.present or cid in named:
            continue
        w = bc.save.where(cid)
        if not w or w in ends or not _same_roof(bc.save, w, next(iter(ends), None) or bc.here):
            continue
        labels["always"].append({"t": "enter", "who": cid, "at": "mid", "why": str(c.get("do") or "เดินเข้ามา")[:120]})
        notes.append(f"walks_in:{cid}")


def check_plan(raw: dict, bc: BeatCtx, types=None) -> dict:
    """raw Auditor JSON → {"plan", "labels" {path: [ok labels]}, "rejected" [{t, why, path}], "notes" [..]}.
    A bad label is dropped ALONE and recorded — never the whole plan, never silently (plan 2.4.3)."""
    types = types or load_types()
    notes, rejected = [], []
    act = raw.get("act") if isinstance(raw.get("act"), dict) else {}
    size = str(act.get("size") or "").strip().lower()
    act = {"intent": str(act.get("intent") or "")[:200],
           "diff": act.get("diff") if act.get("diff") in ACT_DIFF else None,
           "skill": str(act.get("skill") or "")[:40] or None,
           "size": size if size in ACT_SIZE else ACT_SIZE_ALIASES.get(size, "beat")}
    mins = act_min_of(raw.get("act"))                   # NODETIME · the director's own minutes (0-120), or None
    if mins is not None:
        act["min"] = mins
    raw_act = raw.get("act") if isinstance(raw.get("act"), dict) else {}
    ns = raw_act.get("new_skill")                       # phase 4 4.5 · a skill the person does not have yet
    if isinstance(ns, dict) and ns.get("name"):
        act["new_skill"] = {"name": str(ns["name"])[:40], "cat": str(ns.get("cat") or "")[:20]}
    for k in ("target", "tool"):                        # what the die is tied to (plan 8.4) · the item used
        if raw_act.get(k):
            act[k] = str(raw_act[k])[:60]
    beats = dict(raw.get("beats") or {})
    mid = beats.get("mid")
    two_way = isinstance(mid, dict) and ("ok" in mid or "fail" in mid)
    if two_way and not act["diff"]:
        notes.append("two_way_mid_without_diff")       # the plan contradicts itself → take `ok`, say so
    labels = _labels(raw)
    _join_same_building(bc, raw, labels, notes)       # continuity · the plan has a nearby person here, state says a room away
    # ACTIONWINS 11-13 · วัฒน์ T127 (หาทำ (copy)): one answer carried `sex hand pc with yuji` AND `exit yuji`; exit was
    # checked before sex, the body walked out, and the next 19 turns had yuji "not in the scene" while the prose kept
    # him there — arousal/near-finish/depth froze. The contradiction is visible in the answer itself: pre-read it and let
    # exit/move see who the plan is already touching this turn (never a guess; the same labels are still checked).
    bc.intimate_with, bc.intimate_by_path = set(), {p: set() for p in PATHS}
    for p in PATHS:
        for ev in labels[p]:
            if not isinstance(ev, dict) or ev.get("t") not in INTIMATE_LABELS:
                continue
            roles = {x for x in (ev.get("who"), ev.get("with"), ev.get("by")) if isinstance(x, str) and x}
            if "pc" in roles:                          # only an act WITH the PC: two NPCs alone are their own scene
                bc.intimate_by_path[p].update(roles - {"pc"})
                bc.intimate_with.update(roles - {"pc"})
    bc.stays = _stays(raw, bc)
    pc_at = pc_at_of(raw, bc, labels, notes)
    bc.walks_to = {ev.get("to") for p in PATHS for ev in labels[p] if isinstance(ev, dict) and ev.get("t") == "move" and ev.get("who") == "pc"
                   and isinstance(ev.get("to"), str)}      # TRUEHEART 12-27 · "hand it over there", sent before the walk itself
    if bc.final and "enter" in types:
        _cast_walks_in(bc, raw, labels, pc_at, notes)
    # enter first: who is entering decides who else may act this turn
    order = sorted(((p, i, ev) for p in PATHS for i, ev in enumerate(labels[p])),
                   key=lambda x: ({"enter": 0, "trade": 1, "arouse": 3, "sex": 3}.get(x[2].get("t") if isinstance(x[2], dict) else None, 2),
                                  PATHS.index(x[0]), x[1]))
    # trade before the rest: a sex worker's paid act checks for the payment of this same turn · arouse/sex last: the PC's
    # move of this turn is claimed first, so a person met at the destination can be in them (PACE 10-12, met_there)
    kept = {p: [] for p in PATHS}
    for path, i, ev in order:
        bc.path = path
        why = check_label(ev, bc, types)
        if why is None:
            kept[path].append((i, ev))
            mod = types[ev["t"]]
            if hasattr(mod, "claim"):
                mod.claim(ev, bc)                      # record what this label takes (enter / move / fill)
        else:
            rejected.append({"t": ev.get("t") if isinstance(ev, dict) else None, "why": why, "path": path,
                             **({"ev": {k: v for k, v in ev.items() if k != "t"}} if isinstance(ev, dict) and ev.get("t") in ("item", "trade") else {})})
    bc.walks_to = set()                                  # from here on only a walk that was allowed counts: nothing is in reach where the PC never got to
    kept = {p: [ev for _i, ev in sorted(v, key=lambda x: x[0])] for p, v in kept.items()}
    # cast: people who are here, entering, or at the PC's destination; anonymous roles are always allowed
    bc.path = "always"
    dest = bc.moved_to("pc")
    at_dest = set(bc.save.present(dest)) if dest else set()
    cast = []
    for c in raw.get("cast") or [] if isinstance(raw.get("cast"), list) else []:
        if not isinstance(c, dict):
            continue
        cid = c.get("id")
        if cid and not (bc.in_scene(cid) or cid in at_dest):
            notes.append(f"cast_not_in_scene:{cid}")
            continue
        if not cid and not c.get("role"):
            continue
        entry = {k: c.get(k) for k in ("id", "role", "do", "emo", "pos") if c.get(k) not in (None, "", [])}
        if "emo" in entry:                             # 5C.3 · the catalog only (aliases mapped) · 'id:lvl', main first, ≤2
            from .. import emo as EMO
            got, unknown = EMO.parse(entry["emo"])
            notes += [f"emo_unknown:{u}" for u in unknown]
            if got:
                entry["emo"] = [f"{k}:{l}" for k, l in got]
            else:
                entry.pop("emo")
        rv = c.get("rel")                              # 5C · the cast's own slot: what `to` did to them this turn
        if isinstance(rv, str) and rv.strip().lower() not in ("", "none", "null"):
            from .. import rel as RELM
            if rv.strip() in RELM.label_events():
                entry["rel"] = rv.strip()
            else:
                notes.append(f"rel_unknown:{rv.strip()[:30]}")
        nx = next_of(c.get("next"), bc, notes, cid)    # STABLE 2 · what they say they go off to do after this turn
        if nx:
            entry["next"] = nx
            if dest and nx.get("at") == dest and nx.get("act") == "errand" and cid in bc.present and not bc.claimed("move", cid) \
                    and not bc.claimed("exit", cid) and cid not in bc.intimate_with and "move" in types \
                    and any(e.get("t") == "move" and e.get("who") == "pc" for e in kept["always"]):
                mv = {"t": "move", "who": cid, "to": dest}      # PLOTFIX 12-26 · "she goes back to the beach too", walking beside the
                if check_label(mv, bc, types) is None:         # PC, but no move label: she stayed behind for the next 4 turns
                    types["move"].claim(mv, bc)
                    kept["always"].append(mv)
                    entry.pop("next", None)
                    notes.append(f"walks_along:{cid}")
        pk = c.get("pick")                             # 5D · the [MIND] option they play (checked against the menu at ④)
        if isinstance(pk, str) and pk.strip():
            entry["pick"] = pk.strip()[:60]
        to = c.get("to")                               # who they act toward — speech's call word (5B) and rel (5C)
        if isinstance(to, str) and to != cid and (to == "pc" or (to in bc.save.actors and bc.in_scene(to))):
            entry["to"] = to
        say = c.get("say")
        say = [say] if isinstance(say, dict) else say if isinstance(say, list) else []
        say = [x for x in say if isinstance(x, dict) and (x.get("intent") or x.get("gist"))][:4]
        if say:
            entry["say"] = say                         # one {intent, gist} per spoken line, in order
        cast.append(entry)
    tone = raw.get("tone") if isinstance(raw.get("tone"), dict) else {}
    tone = {"mode": tone.get("mode") if tone.get("mode") in TONE_MODES else "calm",
            "lvl": tone.get("lvl") if tone.get("lvl") in (1, 2, 3) else 1,
            "sub": tone.get("sub") if tone.get("sub") in TONE_MODES else None}
    plan = {"act": act, "beats": {"start": str(beats.get("start") or ""), "mid": mid,
                                  "end": str(beats.get("end") or "")},
            "cast": cast, "tone": tone}
    pp = raw.get("pc_pos")                             # 10-16 DRESS ข้อ B · where/how the PC ends the turn (next turn's [POSE])
    if isinstance(pp, str) and pp.strip() and not pp.strip().startswith("<"):
        plan["pc_pos"] = pp.strip()[:80]
    if pc_at:
        plan["pc_at"] = pc_at
    st = raw.get("stay")                                  # FB8 P1 · who spent a skip with the PC (only after [SKIP_SPLIT])
    if isinstance(st, list):
        plan["stay"] = [str(x) for x in st if isinstance(x, str) and x.strip() and not x.startswith("<")][:6]
    ld = raw.get("lead")                                  # PLANGOAL · the player's own line named an intimate act
    if isinstance(ld, dict) and ld.get("act"):
        from .. import intim as IN
        a = IN.act_id(ld.get("act"))
        if a:
            plan["lead"] = {"act": a}
            if isinstance(ld.get("who"), str) and ld["who"]:
                plan["lead"]["who"] = ld["who"][:40]
        else:
            notes.append("lead_unknown")
    hl = raw.get("halt")                                  # PLANFREE 11-14 · a stop from NARRATION/prose, never dialogue
    if isinstance(hl, dict):
        kind = str(hl.get("kind") or "").strip().lower()
        if kind in ("stop", "leave", "refuse", "resist"):
            who = str(hl.get("who") or "pc").strip()[:40] or "pc"
            if who.lower() in ("player", "ผู้เล่น", "pc"):
                who = "pc"
            plan["halt"] = {"who": who, "kind": kind, "hard": bool(hl.get("hard"))}
            why = str(hl.get("why") or "").strip()
            if why:
                plan["halt"]["why"] = why[:80]
        elif hl:
            notes.append(f"halt_unknown:{kind[:20]}")
    fr = raw.get("force")                                 # PCFORCE P1 · the tendency plan field (only when the mode is on)
    if isinstance(fr, dict) and fr.get("on") is True:
        from .. import force as FORCE
        who = str(fr.get("who") or "").strip()[:40]
        aim = str(fr.get("aim") or "").strip().lower()
        why = str(fr.get("why") or "").strip()
        if who and who != "pc" and aim in FORCE.AIMS and why:
            plan["force"] = {"who": who, "aim": aim, "why": why[:120]}
        else:
            notes.append("force_unknown")
    elif isinstance(fr, dict) and fr:
        notes.append("force_unknown")
    bc.stays = {}                                        # the planner's own labels only: an exit the machine adds later (a brain's pick) is not a slip
    return {"plan": plan, "labels": kept, "rejected": rejected, "notes": notes, "two_way": two_way,
            "refusals": list(bc.refusals)}


def fallback_plan(player_input: str) -> dict:
    """plan 2.4.5 — the machine's thin plan when the Auditor failed twice: no labels, the scene as it
    stands, a short response, stop. The game never hangs on a planner."""
    return {"plan": {"act": {"intent": player_input[:200], "diff": None, "skill": None, "size": "beat"},
                     "beats": {"start": "ตอบสนองต่อสิ่งที่ผู้เล่นทำอย่างสั้น ๆ ตามฉากที่เป็นอยู่",
                               "mid": None, "end": "หยุดรอผู้เล่นทันทีหลังการตอบสนองนั้น"},
                     "cast": [], "tone": {"mode": "calm", "lvl": 1, "sub": None}},
            "labels": {p: [] for p in PATHS}, "rejected": [], "notes": ["fallback"], "two_way": False, "refusals": []}
