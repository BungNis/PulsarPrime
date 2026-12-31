"""NPCGEN N1 (12-12) — the card maker: one person, every field the card registry asks for, drawn from a seed.

    make(db, seed_key, ctx=None) -> {"identity.json": {...}, "looks.json": {...}, "persona.json": {...}, "speech.json": {...},
                                     "goals.json": {...}, "intim.json": {...}   (ONLY when the age gate passes),
                                     "_gen": {...}}                              the meta (also inside identity.json as `gen`)

The same (campaign seed, seed_key, ctx) gives the same bytes. Nothing is written here: the caller (N2) writes the files
once, under Actors/<id>/. The registry is data/core/fields.json › card — covered() says which fields make() fills, which are
OPEN slots for the Narrator (N3) and which are SKIPPED with a reason; a field added to the registry fails the test until it
is one of the three.

ctx (all optional; a key given = LOCKED, the rest is drawn):
    place, role (id or Thai name or any word), job, faction, home, race, sex ("male"|"female"), age (int), age_band
    (kept as metadata only — it no longer picks an age), height_range (a two-number build hint, never an age), wealth,
    tone, name, avoid_sig (signature items already used in the place — avoided when the
    library has others), seed (campaign seed) | save (a Save: seed + place tree), rules (a prefetched `rules(db)`).

Order (the gate is checked BEFORE anything adult is made): race -> sex -> age -> height -> ⛔ intim.adult_card -> role -> persona ->
twist -> looks -> speech -> goals -> name -> intim (adult only).
⛔ A card that does not pass the age gate gets NO intim.json, NO faces.lover/intimate, no adult timbre, no adult signature,
no drive — the minor path never touches the adult tables. The age is written only when ctx gives a number; without a
number the card has no age (shown as unspecified) and the gate reads no age = closed: an ordinary grown person (role, looks, speech) without the adult layer. A height under 100 cm is a child
whatever the age says (owner 12-20).
Every correlation (looks<->persona, persona<->intim, twist) is a table in data/npc/npcgen.json (world: World/rules/npcgen.json);
this file only applies them.
"""
import hashlib
from fractions import Fraction

from . import rulebook as RB
from . import races as RACES
from .scene import read
from .values import num, dump_num

LOCKABLE = ("place", "role", "tmpl", "job", "faction", "home", "race", "sex", "age", "age_band", "wealth", "tone", "name")

# ── the registry cover (fields.json › card) ───────────────────────────────────────────────────────────────────────────
OPEN_SLOTS = {                    # left EMPTY on purpose — the Narrator writes them the first time the person is seen (N3)
    "identity.about": "the past — narrative, the Narrator's (N3)",
    "identity.notes": "free author/narrator notes",
    "looks.face": "face description — narrative, the Narrator's (N3)",
    "looks.note": "free look note — narrative, the Narrator's (N3)",
    "speech.narr": "how the narration calls the person — the Narrator's (N3)",
    "intim.notes": "free notes of the intim card — narrative (adult cards only)",
}
UNSPECIFIED = {"identity.age"}   # no number unless the story gives one — the age is optional and left off by default
SKIP = {                          # not drawn here, with the reason
    "identity.alias": "what strangers call the person before the name is known — set by whoever meets them first (N2 / reveal.py)",
    "identity.home": "comes from the place the person is made in (N2 ctx.home) — written only when ctx gives it",
    "identity.faction": "comes from the world's factions (N2 ctx.faction) — written only when ctx gives it",
    "persona.traits": "C3: a new card writes faces.normal.traits; the top-level list is the pre-C1 form",
    "persona.lines": "derived: persona.load adds the lines of the catalog traits itself",
    "speech.alt": "an alternate voice is an author's choice (a person who switches); the maker gives one voice",
    "speech.on_shock": "needs speech.alt",
    "speech.on_trust": "needs speech.alt",
    "identity.called": "how others address this person by name or rank — an author's choice; empty = the speaker's own voice card decides",
    "goals.goals": "the machine's goal list — created by game events (K10), never at birth",
}
SEX_ONLY = {"looks.beard": "male", "intim.size": "male", "intim.cum_vol": "male", "intim.cum_force": "male", "intim.cum_len": "male"}


def rules(db=None) -> dict:
    return RB.get(db, "npcgen")


# ── deterministic draws (population.py's hashing style) ────────────────────────────────────────────────────────────────
class _D:
    def __init__(self, seed, key):
        self.seed, self.key = str(seed), str(key)

    def u(self, *f) -> Fraction:
        h = hashlib.sha256("|".join(("ng", self.seed, self.key) + tuple(str(x) for x in f)).encode("utf-8")).digest()
        return Fraction(int.from_bytes(h[:8], "big"), 1 << 64)

    def pick(self, f, weights: dict):
        w = {k: num(v) for k, v in weights.items() if num(v) > 0}
        tot = sum(w.values())
        if not w:
            return None
        u, acc = self.u(f), Fraction(0)
        for k in sorted(w, key=str):
            acc += w[k] / tot
            if u < acc:
                return k
        return sorted(w, key=str)[-1]

    def idx(self, f, n: int) -> int:
        return min(n - 1, int(self.u(f) * n)) if n > 0 else 0

    def rng(self, f, lo: int, hi: int) -> int:
        return lo + self.idx(f, hi - lo + 1)

    def one(self, f, seq):
        seq = list(seq)
        return seq[self.idx(f, len(seq))] if seq else None


def _r(x) -> int:                 # round half up, exact
    return int((Fraction(x) + Fraction(1, 2)) // 1)


def _seed(db, ctx) -> str:
    if ctx.get("seed") is not None:
        return str(ctx["seed"])
    if ctx.get("save") is not None:
        return str(ctx["save"].seed())
    if db is not None:
        try:
            return str((read(db_path(db) / "Turn" / "index.json", {}) or {}).get("seed") or "")
        except Exception:
            return ""
    return ""


def db_path(db):
    from pathlib import Path
    return Path(db)


def _when(w: dict, traits, axes: dict, role=None) -> bool:
    if "trait" in w:
        return w["trait"] in traits
    if "role" in w:
        return role == w["role"]
    a = w.get("axis")
    if a in axes:
        v = axes[a]
        return v >= 61 if w.get("band") == "hi" else v < 41 if w.get("band") == "lo" else False
    return False


def strain_name(db, ident: dict) -> str:
    """N3 · the Thai name of the strain a made card drew (a cat-folk's 'แมว'), '' when it has none."""
    sid = ((ident or {}).get("gen") or {}).get("strain")
    if not sid:
        return ""
    st = ((_race_info(db, str(ident.get("race") or "human"))["gen"].get("strains") or {}).get(sid) or {})
    return str(st.get("th") or "")


# ── race ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _race_info(db, race: str) -> dict:
    tab = RACES.table(db).get(race) or {} if db is not None else {}
    have = RACES._bodies()
    base = race if race in have else next((str(tab.get(k)) for k in ("like", "body_as") if str(tab.get(k) or "") in have), RACES.FALLBACK)
    sheet = RACES._sheet(base)
    human = (RACES._sheet(RACES.FALLBACK).get("gen") or {})
    gen = {**human, **(sheet.get("gen") or {})}
    if isinstance(tab.get("gen"), dict):
        gen.update(tab["gen"])
    ls = ((sheet.get("life") or {}).get("lifespan")) or [70, 90]
    cu = RACES.child_until(race, db)
    return {"gen": gen, "base": base, "child_until": max(18, int(cu)), "life_mid": Fraction(int(ls[0]) + int(ls[1]), 2),
            "adult_start": max(18, int(cu))}


def _race(R, db, ctx) -> str:
    if ctx.get("race"):
        return str(ctx["race"])
    shares, chain = {"human": Fraction(1)}, None
    place = ctx.get("place")
    if place and db is not None:
        from . import atlas, population as POP
        from .scene import Save
        sv = ctx.get("save") or Save(db)
        chain = atlas.chain(sv, place)
        st = POP.settlement_of(sv, place)
        pop = POP.load(db, st) if st else None
        if pop:
            shares = POP.shares_of(db, pop, "race")
    gone = RACES.hidden(db, chain) if db is not None else set()          # R3: an unmet race shows only inside its own home
    shares = {k: v for k, v in shares.items() if k not in gone and num(v) > 0}
    return R.pick("race", shares or {"human": Fraction(1)})


# ── role ───────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _role_lock(R, T, ctx):
    """(role_id | None, label) from ctx.role / ctx.job — the locked part of the role."""
    roles = T["roles"]
    r = str(ctx.get("role") or "").strip()
    if str(ctx.get("tmpl") or "") in roles:            # N2b · the Auditor chose the template; the stated words stay the label
        t = str(ctx["tmpl"])
        return t, r or roles[t]["th"]
    if r:
        rid = r if r in roles else next((k for k in sorted(roles) if roles[k].get("th") == r), None)
        return rid, r if rid is None else roles[rid]["th"]
    job = str(ctx.get("job") or "").strip()
    if job:
        cand = [k for k in sorted(roles) if roles[k].get("job") == job]
        if cand:
            return R.one("role.job", cand), None
    return None, None


def _role_pick(R, T, age_h, slack, ctx):
    roles = T["roles"]
    cand = sorted(roles)
    job = str(ctx.get("job") or "").strip()
    if job and any(roles[k].get("job") == job for k in cand):
        cand = [k for k in cand if roles[k].get("job") == job]
    if age_h is None:
        return R.one("role", cand)
    fit = [k for k in cand if roles[k]["age"][0] - slack <= age_h <= roles[k]["age"][1] + slack]
    return R.one("role", fit or cand)


# ── persona ────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _traits(R, T, db, tpl_traits: list) -> list:
    from . import persona as PS
    D = T["draw"]
    n = int(R.pick("trait.n", D["trait_count"]))
    conf = [tuple(c) for c in D["trait_conflicts"]]
    order = sorted(tpl_traits, key=lambda t: R.u("trait.o", t))
    out = order[:min(len(order), n if n <= 2 else n - 1)]

    def clash(t):
        return any((t, o) in conf or (o, t) in conf for o in out)
    pool = sorted(PS.traits(db))
    while len(out) < n:
        cand = {t: 1 for t in pool if t not in out and not clash(t)}
        if not cand:
            break
        out.append(R.pick(f"trait.x{len(out)}", cand))
    return out


def _persona(R, T, db, info, strain, tpl, traits, role_traits):
    from . import persona as PS
    D = T["draw"]
    ax = {k: Fraction(v) for k, v in tpl["axes"].items()}
    for src in (info["gen"].get("persona") or {}, (strain or {}).get("persona") or {}):
        for k, v in src.items():
            if k in ax:
                ax[k] += num(v)
    cat = PS.traits(db)
    x = num(D["trait_shift_x"])
    for t in traits:
        if t not in role_traits:
            for k, v in ((cat.get(t) or {}).get("shift") or {}).items():
                if k in ax:
                    ax[k] += x * num(v)
    amp = Fraction(int(D["axes_noise"]))
    return {k: max(0, min(100, _r(v + (R.u("axis", k) * 2 - 1) * amp))) for k, v in sorted(ax.items())}


def _twist(R, T, adult: bool, has_role: bool, traits, axes, role):
    tw = T["match"]["twist"]
    if not R.u("twist") < num(T["twist_rate"]):
        return None
    ok = []
    for r in tw["rules"]:
        nd = r.get("needs") or {}
        if nd.get("adult") and not adult:
            continue
        if nd.get("role") and not has_role:
            continue
        if nd.get("when_any") and not any(_when(w, traits, axes, role) for w in nd["when_any"]):
            continue
        ok.append(r)
    return R.one("twist.rule", ok) if ok else None


def _faces(T, normal: list, adult: bool, twist_apply: dict) -> dict:
    F = T["faces"]
    out = {"normal": {"traits": list(normal), "text": ""}}
    for name in ("close", "pressure", "lover", "intimate"):
        spec = F.get(name) or {}
        if spec.get("adult_only") and not adult:
            continue
        tr = []
        for t in normal:
            m = (spec.get("map") or {}).get(t, t)
            if m not in tr:
                tr.append(m)
        if tr == list(normal):
            extra = next((a for a in spec.get("add") or [] if a not in tr), None)
            if extra:
                tr = tr[:-1] + [extra] if len(tr) >= 4 else tr + [extra]
        out[name] = {"traits": tr, "text": ""}
    for face, want in ((twist_apply or {}).get("face_set") or {}).items():
        if face in out:
            tr = [t for t in want if t] + [t for t in out[face]["traits"] if t not in want]
            out[face]["traits"] = tr[:4]
    return out


# ── looks ──────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _band_pick(R, f, tbl: dict, traits, axes, role):
    w = {k: num(v) for k, v in tbl["base"].items()}
    for n in tbl.get("nudge") or []:
        if _when(n["when"], traits, axes, role):
            for k, v in n["add"].items():
                w[k] = w.get(k, Fraction(0)) + num(v)
    return R.pick(f, w)


def sig_weights(T, tone: str, role_groups: dict, traits, axes, invert: bool = False) -> dict:
    """The group probabilities of one card: tone share x max(floor, role weight + persona nudges) — normalised."""
    share = T["tones"][tone]["sig_share"]
    floor = num(T["draw"]["sig_floor"])
    w = {}
    for g in sorted(share):
        nd = Fraction(0)
        for rule in T["match"]["persona_to_looks"]:
            if _when(rule["when"], traits, axes):
                nd += num((rule["nudge"] or {}).get(g, 0)) * (-1 if invert else 1)
        w[g] = num(share[g]) * max(floor, num(role_groups.get(g, 1)) + nd)
    tot = sum(w.values())
    return {g: v / tot for g, v in w.items()}


def _signature(R, T, db, adult, tone, role, traits, axes, invert, sex, info, strain, avoid):
    D = T["draw"]
    n = int(R.pick("sig.n", D["sig_count"]))
    taken, sig, groups, probs = set(avoid or ()), [], [], {}
    parts = []
    gp = info["gen"].get("parts") or []
    if strain:
        gp = strain.get("parts") or gp
    if not adult:
        ok = set((T["signatures_minor"].get("parts_ok") or []))
        gp = [p for p in gp if p.get("id") in ok]
    if gp:
        share = D["parts_share"]["strained"] if (info["gen"].get("strains") and strain) else D["parts_share"]["default"]
        if R.u("sig.parts") < num(share):
            parts = list(gp[:2]) if info["gen"].get("strains") else [R.one("sig.part", gp)]
    n_std = max(1, min(n, 3 - len(parts)))
    if adult:
        probs = sig_weights(T, tone, role["sig_groups"], traits, axes, invert)
        lib = {g: [e for e in (T["signatures"].get(g) or {}).get("items", [])] for g in probs}
    else:
        lib = {"minor": T["signatures_minor"]["items"]}
    for i in range(n_std):
        for attempt in range(6):
            g = R.pick(f"sig.g{i}.{attempt}", probs) if adult else "minor"
            items = [e["th"] for e in lib.get(g, []) if e.get("sex") in (None, sex) and e["th"] not in sig]
            fresh = [t for t in items if t not in taken]
            items = fresh or items
            if items:
                sig.append(R.one(f"sig.i{i}.{attempt}", items))
                groups.append(g)
                break
    for p in parts:
        if p.get("th") and p["th"] not in sig:
            sig.append(p["th"])
    return sig[:3], groups, {g: dump_num(v) for g, v in probs.items()}


def _height(R, info, sex, age, cu, T, height_range=None):
    if height_range:
        lo, hi = int(height_range[0]), int(height_range[1])
    else:
        h = info["gen"]["height"].get("m" if sex == "male" else "f") or info["gen"]["height"]["m"]
        lo, hi = int(h[0]), int(h[1])
    v = lo + (hi - lo) * (R.u("height.a") + R.u("height.b")) / 2          # triangular: most people near the middle
    if not height_range and age is not None and age < cu:
        c0, c1 = (num(x) for x in T["ages"]["child_height"])
        v = v * (c0 + (c1 - c0) * Fraction(age, cu))
    return _r(v)


def _looks(R, T, db, info, strain, sex, height, adult, tone, role, traits, axes, invert, avoid):
    g = info["gen"]
    D = T["draw"]
    lk = {"height_cm": height}
    lk["skin"] = R.one("skin", g.get("skin") or ["ขาวอมชมพู"])
    hair_c = R.one("hair", (strain or {}).get("hair") or g.get("hair") or ["ดำ"])
    eye_c = R.one("eyes", (strain or {}).get("eyes") or g.get("eyes") or ["ดำ"])
    if hair_c.startswith("ไร้"):
        lk["hair"] = {"style": hair_c}
    else:
        from . import looks as LK
        tex = LK.race_table("human").get("hair_texture") or ["ตรง"]
        lk["hair"] = {"color": hair_c, "cm": R.one("hair.cm", D["hair_cm"]["male" if sex == "male" else "female"]), "texture": R.one("hair.tex", tex)}
    lk["eyes"] = {"l": {"color": eye_c}, "r": {"color": eye_c}}
    from . import heft as HF
    ht = HF.table()
    bt = {"base": D["build"]["base"], "nudge": D["build"]["nudge"]}
    lk["build"] = _band_pick(R, "build", bt, traits, axes, role)
    mt = {"base": D["muscle"]["base"], "nudge": D["muscle"]["nudge"]}
    lk["muscle"] = _band_pick(R, "muscle", mt, traits, axes, role)
    assert lk["build"] in ht["build_words"] and lk["muscle"] in ht["muscle_words"]
    if sex == "male" and adult:
        lk["beard"] = R.pick("beard", D["beard"])
    lk["face"], lk["note"] = "", ""                                       # OPEN slots (N3)
    tpl = T["roles"].get(role) if adult else None
    sig, groups, probs = _signature(R, T, db, adult, tone, tpl or {"sig_groups": {}}, traits, axes, invert, sex, info, strain, avoid)
    lk["signature"] = sig
    return lk, groups, probs


# ── speech · goals · name ──────────────────────────────────────────────────────────────────────────────────────────────
def _speech(R, T, sex, adult, registers, twist_apply, tpl_speech):
    S = T["speech_table"]
    regs = [k for k in sorted(S) if not k.startswith("_") and k != "timbre"]
    reg = R.one("speech.reg", sorted(tpl_speech))
    if (twist_apply or {}).get("speech") == "other_register":
        other = [k for k in regs if k not in tpl_speech]
        reg = R.one("speech.other", other) if other else reg
    if reg not in S:
        reg = "สุภาพ" if "สุภาพ" in S else regs[0]
    row = ((S.get("_minor") or {}).get(sex) if (not adult and S.get("_minor")) else None) or S[reg][sex]
    end = R.pick("speech.end", row["end"])
    sp = {"register": reg,
          "base": {"self": R.pick("speech.self", row["self"]), "end": end,
                   "freq": "never" if end == "" else R.pick("speech.freq", S[reg]["freq"])},
          "call": dict(S[reg]["call"]), "narr": ""}                      # narr: OPEN slot (N3)
    if adult:
        sp["timbre"] = R.pick("speech.timbre", S["timbre"][sex])
    return sp


_VOICE_GEN = {}


def _voice(R) -> dict:
    """VOICEPLAY V5 · the voice section of a generated person: one tic, one stance, a length — from data/npc/voice_gen.json, drawn
    from the seed (the same person makes the same bytes). No example lines: an extra never has them."""
    if not _VOICE_GEN:
        import json
        from pathlib import Path
        _VOICE_GEN.update(json.loads((Path(__file__).resolve().parent / "data" / "npc" / "voice_gen.json").read_text(encoding="utf-8")))
    V = _VOICE_GEN
    return {"tics": [R.one("voice.tic", V["tics"])], "stance": R.one("voice.stance", V["stances"]),
            "length": R.pick("voice.length", V["length"])}


def _name(R, info, sex):
    nm = info["gen"].get("names") or {}
    human = (RACES._sheet(RACES.FALLBACK).get("gen") or {}).get("names") or {}
    g = nm.get(sex) or human.get(sex)
    f = nm.get("family") or human.get("family")
    given = R.one("name.pre", g["pre"]) + R.one("name.suf", g["suf"])
    fam = R.one("fam.pre", f["pre"]) + R.one("fam.suf", f["suf"])
    return given, f"{given} {fam}"


# ── intim (adult only) ─────────────────────────────────────────────────────────────────────────────────────────────────
def _intim(R, T, info, sex, traits, axes, role, twist_apply):
    from . import intim as IN
    D, M = T["intim_draw"], T["match"]
    likes, offs, pace, hints = {}, [], {}, []
    for row in M["persona_to_intim"]:
        if not _when(row["when"], traits, axes, role):
            continue
        s = row["set"]
        pace.update(s.get("pace") or {})
        likes.update({k: v for k, v in (s.get("likes") or {}).items() if likes.get(k) != "ชอบมาก"})
        offs += [o for o in (s.get("offs") or []) if o not in offs]
        if s.get("drive_hint") and s["drive_hint"] not in hints:
            hints.append(s["drive_hint"])
    tw = (twist_apply or {}).get("intim") or {}
    pace.update(tw.get("pace") or {})
    if tw.get("drive"):
        hints.insert(0, tw["drive"])
    offs = [o for o in offs if o not in likes]
    n = int(R.pick("likes.n", D["likes_count"]))
    pool = [t for t in D["likes_pool"] if t not in likes and t not in offs]
    while len(likes) < n and pool:
        t = R.one(f"likes.f{len(likes)}", pool)
        likes[t] = "ชอบ"
        pool.remove(t)
    no = int(R.pick("offs.n", D["offs_count"]))
    pool = [t for t in D["offs_pool"] if t not in likes and t not in offs]
    while len(offs) < no and pool:
        t = R.one(f"offs.f{len(offs)}", pool)
        offs.append(t)
        pool.remove(t)
    for k in sorted(likes):
        if likes[k] == "ชอบ" and R.u("likemuch", k) < num(D["like_much"]):
            likes[k] = "ชอบมาก"
    npace = int(R.pick("pace.n", D["pace_count"]))
    pool = [k for k in D["pace_pool"] if k not in pace]
    while len(pace) < npace and pool:
        k = R.one(f"pace.k{len(pace)}", pool)
        pace[k] = R.pick(f"pace.w.{k}", D["pace_words"])
        pool.remove(k)
    out = {"drive": " · ".join(hints[:int(D["drive_max"])]) or D["drive_default"],
           "likes": dict(sorted(likes.items())), "offs": offs, "pace": dict(sorted(pace.items())),
           "contra": bool(D["contra"]), "refractory_min": int(R.pick("refr", D["refractory_min"])),
           "notes": ""}                                                  # notes: OPEN slot
    ks = D["known_size"]
    out["known_size"] = {k: int(R.pick(f"known.{k}", ks["rank"])) for k in ks["kinds"][sex]}
    if sex == "male":
        words = list(IN.table()["size"]["words"])
        shift = int(((info["gen"].get("adult_body") or {}).get("size_shift")) or 0)
        w = words[max(0, min(len(words) - 1, words.index(R.pick("size", D["size"])) + shift))]
        lo, hi = (Fraction(str(x)) for x in D["form_inch"][w])
        x = lo + Fraction(R.idx("form", int((hi - lo) * 2) + 1), 2)
        out.update({"size": w, "form": f"ยาว {float(x):g} นิ้ว", "cum_vol": R.pick("cum.vol", D["cum_vol"]),
                    "cum_force": R.pick("cum.force", D["cum_force"]), "cum_len": R.pick("cum.len", D["cum_len"])})
    else:
        out["form"] = f"หน้าอกคัพ {R.pick('cup', D['cup'])}"
    return out


# ── the maker ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def make(db, seed_key, ctx=None) -> dict:
    ctx = dict(ctx or {})
    T = ctx.get("rules") or rules(db)
    R = _D(_seed(db, ctx), seed_key)
    tone = ctx.get("tone") if ctx.get("tone") in T["tones"] else (T["default_tone"] if T["default_tone"] in T["tones"] else sorted(T["tones"])[0])

    # 1 · race · sex · age
    race = _race(R, db, ctx)
    info = _race_info(db, race)
    sex = ctx["sex"] if ctx.get("sex") in ("male", "female") else ("female" if R.u("sex") < Fraction(1, 2) else "male")
    strains = info["gen"].get("strains") or {}
    strain_id = R.one("strain", sorted(strains)) if strains else None
    strain = strains.get(strain_id) if strain_id else None
    A = T["ages"]
    cu, start = info["child_until"], info["adult_start"]
    ratio = info["life_mid"] / Fraction(int(A["ref_lifespan"]))
    band = ctx.get("age_band") if ctx.get("age_band") in ("child", "adult", "elder") else "adult"
    lock_rid, lock_label = (None, None)
    age = None
    if ctx.get("age") is not None and str(ctx["age"]).lstrip("-").isdigit():
        age = max(0, int(ctx["age"]))
    height = _height(R, info, sex, age, cu, T, ctx.get("height_range"))

    # 2 · ⛔ the age gate — before anything adult is made
    from . import agedoor, intim as IN
    who = {"age": age, "race": race, "sex": sex, "height_cm": height}
    adult = bool(IN.adult_card(who, None, db))
    grown = adult or not agedoor.known_minor(who, None, db)               # normal play: no age is not a child

    # 3 · role
    if grown:
        if lock_rid is None and lock_label is None:
            lock_rid, lock_label = _role_lock(R, T, ctx)
        rid = lock_rid or _role_pick(R, T, None if age is None else Fraction(age) / ratio, int(A["role_slack"]), ctx)
        tpl = T["roles"][rid]
        role_th = lock_label or tpl["th"]
        job = str(ctx.get("job") or tpl.get("job") or "") or None
    else:
        rid, tpl = None, T["youth"]
        role_th = str(ctx.get("role") or tpl["th"])
        job = None

    # 4 · persona (+ the twist, then the faces)
    traits = _traits(R, T, db, tpl["traits"])
    axes = _persona(R, T, db, info, strain, tpl, traits, set(tpl["traits"]))
    tw = _twist(R, T, adult, rid is not None, traits, axes, rid)
    tapply = (tw or {}).get("apply") or {}
    for a in tapply.get("flip") or []:
        axes[a] = 100 - axes[a]
    persona = {"axes": axes, "faces": _faces(T, traits, adult, tapply)}

    # 5 · looks
    looks, sig_groups, sig_probs = _looks(R, T, db, info, strain, sex, height, grown, tone, rid, traits, axes,
                                          bool(tapply.get("looks_invert")), ctx.get("avoid_sig"))

    # 6 · speech · goals · name
    speech = _speech(R, T, sex, grown, None, tapply, tpl["speech"])
    speech["voice"] = _voice(R)                                           # VOICEPLAY V5
    goal = R.one("goal", tpl["goals"])
    goals = {"short": goal["short"], "long": goal["long"]}
    given, full = _name(R, info, sex)
    if ctx.get("name"):
        full = str(ctx["name"]).strip()
        given = full.split()[0] if full.split() else full

    meta = {"src": "gen", "seed_key": str(seed_key), "tone": tone, "role": rid or "youth", "band": band, "adult": adult,
            "twist": [tw["id"]] if tw else [], "strain": strain_id,
            "sig": {"groups": sig_groups, "probs": sig_probs},
            "locked": sorted(k for k in LOCKABLE if ctx.get(k) not in (None, "")), "v": 1}
    if ctx.get("wealth"):
        meta["wealth"] = str(ctx["wealth"])
    identity = {"name": full, "short": given, "sex": sex, **({"age": int(age)} if age is not None else {}), "race": race, "role": role_th,
                "about": "", "notes": "", "src": "gen", "gen": meta}
    if job:
        # identity.job is an id of World/jobs.json (how a hand-made card stores it) — the role's population bucket
        # ("other" · "trade" …) stays in the meta; it reaches the card only when this world really has that job
        meta["job"] = job
        from .jobs import world_jobs
        if db is not None and job in world_jobs(db):
            identity["job"] = job
    for k in ("home", "faction"):
        if ctx.get(k):
            identity[k] = str(ctx[k])
    out = {"identity.json": identity, "looks.json": looks, "persona.json": persona, "speech.json": speech,
           "goals.json": goals, "_gen": meta}

    # 7 · intim — only a card that passed the gate (the minor path never reaches this line)
    if adult:
        out["intim.json"] = _intim(R, T, info, sex, traits, axes, rid, tapply)
    return out


# ── registry cover ─────────────────────────────────────────────────────────────────────────────────────────────────────
def registry_fields() -> list:
    from . import card as CD
    out = []
    for g, grp in CD.registry()["groups"].items():
        out += [f"{g}.{k}" for k in grp["fields"]]
    return out


def _flat(out: dict) -> dict:
    flat = {}
    for g in ("identity", "looks", "persona", "speech", "goals", "intim"):
        d = out.get(f"{g}.json")
        for k, v in (d or {}).items():
            if k == "faces":
                for f, fv in v.items():
                    flat[f"persona.faces.{f}"] = fv
            else:
                flat[f"{g}.{k}"] = v
    return flat


def covered(db=None, n: int = 3) -> dict:
    """What make() fills for an adult card of either sex: {"produced", "open", "skip", "missing", "stale"} (name lists).
    missing = registry fields that are neither produced nor OPEN nor SKIP · stale = names in OPEN/SKIP no longer in the registry."""
    reg = registry_fields()
    produced = set()
    for sex in ("male", "female"):
        for i in range(n):
            out = make(db, f"cover:{sex}:{i}", {"sex": sex, "age_band": "adult", "age": 30, "seed": "cover", "race": "human"})
            for k, v in _flat(out).items():
                if v not in (None, "", [], {}):
                    produced.add(k)
    reg_set = set(reg)
    return {"produced": sorted(produced & reg_set), "open": sorted(OPEN_SLOTS), "skip": sorted(SKIP),
            "unspecified": sorted(reg_set & UNSPECIFIED),
            "missing": sorted(f for f in reg if f not in produced and f not in OPEN_SLOTS and f not in SKIP and f not in UNSPECIFIED),
            "stale": sorted(k for k in list(OPEN_SLOTS) + list(SKIP) if k not in reg_set)}
