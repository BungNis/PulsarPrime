"""VOXSTYLE · VOXACTION (2026-11-09) · IKIGOE (2026-11-10) · FB9 F4 (2026-12-11) — the moan and action-sound libraries.

    web/v2/data/npc/vox.json          the moans, per language (Thai first, English empty): THREE styles —
                                      normal (native Thai) · overdone (native Thai only — 12 situational groups, every
                                      word carries its `when`) · doujin (overdone + Japanese words bound to the stage)
    web/v2/data/world/action_sound.json the action sounds: by material (wet · oral · oral_m (mouth on him) · oral_f (mouth on her) ·
                                      skin · impact · surface · cloth · world)
    web/v2/data/npc/intimacy.json      `dirt` = the four dirt levels and their thresholds (the lewd-word gate, not the voice)

FB9 F4: the MACHINE picks. Per body per intimate turn it gives 1-2 sounds by the body's near-finish stage (0-3 = ยังไม่ขึ้น ·
กำลังขึ้น · ใกล้ · จวนเจียน, `intim.stage_of`) × its style, never one the prose of the last 3 turns already carries (code
reads the recent narration, like an antislop list), plus the sound at the moment of finishing for the [FINISH] receipt.
Selection stays stateless (turn + person): an undo replays the same offer. ikigoe (the style, the type labels, `forms`) is
gone — an old save that says ikigoe reads as overdone. Broken speech (the AI bends the character's OWN words) is opened by
the machine only for overdone/doujin from stage ใกล้ up, and while still panting after a finish.
"""
import hashlib
import json
import re
from pathlib import Path

_HERE = Path(__file__).parent / "data"
_CACHE = {}

STAGES = ["0", "1", "2", "3"]
RUNG_STAGE = {"stirring": 0, "held": 1, "slipping": 2, "breaking": 3}      # old rung names → the stage (callers that still pass a rung)
CTX_SIDE = {
    "oral": ["oral", "throat", "choke", "pullout"],
    "throat": ["throat", "choke", "oral", "pullout"],
    "choke": ["choke", "throat", "oral", "pullout"],
    "pullout": ["pullout", "oral", "throat"],
    "penetration": ["penetration", "anal", "general"],
    "anal": ["anal", "penetration", "general"],
    "general": ["general"],
}
FLOOR_WORDS = (("ไม้", "wood"), ("wood", "wood"), ("พรม", "bed"), ("เตียง", "bed"), ("ที่นอน", "bed"),
               ("bed", "bed"), ("กระเบื้อง", "tile"), ("หิน", "tile"), ("ซีเมนต์", "tile"), ("tile", "tile"),
               ("น้ำ", "water"), ("water", "water"), ("อ่าง", "water"), ("สระ", "water"))



def _load(name: str) -> dict:
    if name not in _CACHE:
        _CACHE[name] = json.loads((_HERE / name).read_text(encoding="utf-8"))
    return _CACHE[name]


def moans() -> dict:
    return _load("npc/vox.json")


def actions() -> dict:
    return _load("world/action_sound.json")


def clear_cache():
    """Tests only — the data files are edited by hand."""
    _CACHE.clear()


# ── the campaign's style ────────────────────────────────────────────────────────────────────────────
def styles() -> list:
    return [{"id": k, "th": v.get("th") or k, "en": v.get("en") or k, "desc": v.get("desc") or "",
             "density": v.get("density") or [1, 2]} for k, v in (moans().get("styles") or {}).items()]


def canon(word) -> str:
    """The style id a word means — its id · its Thai/English name · a legacy name (ikigoe → overdone · 'ธรรมดา' → normal) · or a
    word that STARTS with one of them ('ikigoe ตามนิสัย'). '' = not a style."""
    from . import words as _W
    m = moans()
    ids = list(m.get("styles") or {})
    w = str(word or "").strip().lower()
    if not w:
        return ""
    if w in ids:
        return w
    names = {}
    for k, v in (m.get("styles") or {}).items():
        for nm in (v.get("th"), v.get("en")):
            if nm:
                names[str(nm).strip().lower()] = k
    names.update({str(a).lower(): b for a, b in (m.get("alias") or {}).items()})
    names.update({str(a).lower(): b for a, b in (m.get("alias_th") or {}).items()})
    if w in names:
        return names[w]
    k = _W.key_of(w, list(names))
    return names.get(k, "") if k else ""


def style_words() -> list:
    """Every word a card/command may carry for a style — the ids, the Thai/English names and the legacy names (all read by `canon`)."""
    m = moans()
    out = list(m.get("styles") or {})
    for v in (m.get("styles") or {}).values():
        out += [x for x in (v.get("th"), v.get("en")) if x]
    out += list(m.get("alias") or {}) + list(m.get("alias_th") or {})
    return list(dict.fromkeys(out))


def _speech(save, aid: str) -> dict:
    try:
        from .scene import read
        return read(Path(save.db) / "Actors" / aid / "speech.json", {}) or {}
    except Exception:
        return {}


def style_of(save, aid: str = None) -> str:
    """A CHARACTER's own moan style first (`speech.json` `moan_style`), else the campaign's voice_style. Values: normal ·
    overdone · doujin — an old ikigoe reads as overdone; anything else falls back to normal."""
    if aid:
        ms = (_speech(save, aid) or {}).get("moan_style")
        c = canon(ms.get("style") if isinstance(ms, dict) else ms)
        if c:
            return c
    c = canon((getattr(save, "meta", None) or {}).get("voice_style"))
    return c or "normal"


def bank_of(save, aid: str = None) -> str:
    """GENDERFEEL G1 · the author's bank override on a card's moan_style ({"style": .., "bank": "f"|"m"}): "f" · "m" · "" = by the card's sex."""
    if not aid:
        return ""
    ms = (_speech(save, aid) or {}).get("moan_style")
    b = str(ms.get("bank") or "").strip().lower() if isinstance(ms, dict) else ""
    return b if b in ("f", "m") else ""


def set_style(save, style: str, aid: str = None) -> bool:
    style = canon(style)
    if not style:
        return False
    if aid:
        from .scene import read, write
        fp = Path(save.db) / "Actors" / aid / "speech.json"
        sp = read(fp, {}) or {}
        old = sp.get("moan_style")
        b = str(old.get("bank") or "") if isinstance(old, dict) else ""
        sp["moan_style"] = {"style": style, "bank": b} if b in ("f", "m") else style      # keep the author's bank
        write(fp, sp)
        return True
    if getattr(save, "meta", None) is None:
        save.meta = {}
    save.meta["voice_style"] = style
    return True


def actor_by_name(save, name: str):
    """An actor id from what the player typed — the id, the name or the start of the name ('pc' · the PC's own name). None = nobody."""
    w = str(name or "").strip().lower()
    if not w:
        return None
    ids = ["pc"] + [a for a in (getattr(save, "actors", None) or {}) if a != "pc"]
    for a in ids:
        if w == a.lower() or w == str(save.name(a)).strip().lower():
            return a
    hits = [a for a in ids if str(save.name(a)).strip().lower().startswith(w)]
    return hits[0] if len(hits) == 1 else None


def apply_command(save, args: str) -> dict:
    """`/สไตล์เสียง <แกน>` = the whole story · `/สไตล์เสียง <ชื่อ> <แกน>` = that person (their card `moan_style`, which overrides).
    → {ok, scope: story|person, style, who?, name?} or {ok: False, error: no_style|unknown_style|no_such_person, options}.
    Writes the person's speech.json for a person; for the story it sets save.meta (the caller persists Meta.json)."""
    toks = str(args or "").replace("/", " ").split()
    opts = styles()
    if not toks:
        return {"ok": False, "error": "no_style", "options": opts}
    style = canon(toks[-1])
    if not style:
        return {"ok": False, "error": "unknown_style", "options": opts}
    who = " ".join(toks[:-1]).strip()
    if not who:
        set_style(save, style)
        return {"ok": True, "scope": "story", "style": style, "options": opts}
    aid = actor_by_name(save, who)
    if not aid:
        return {"ok": False, "error": "no_such_person", "options": opts}
    set_style(save, style, aid)
    return {"ok": True, "scope": "person", "style": style, "who": aid, "name": save.name(aid), "options": opts}


def density(save, aid: str = None) -> int:
    st = (moans().get("styles") or {}).get(style_of(save, aid)) or {}
    d = st.get("density") or [1, 2]
    try:
        return max(1, int(d[-1]))
    except Exception:
        return 2


def thai(save) -> bool:
    """The library is Thai first (เจ้านาย 2026-11-09; FB9 F4: English stays empty). Blank follows the engine's own default — Thai."""
    lang = str(((getattr(save, "meta", None) or {}).get("narration_lang") or "Thai")).strip().lower()
    return lang.startswith("thai") or lang.startswith("ไทย")


def lib(save) -> dict:
    """The library of this campaign's language — {} when that language has none (English)."""
    return ((moans().get("langs") or {}).get("th") or {}).get("lib") or {} if thai(save) else {}

# ── the dirt level (1-4) — how broken the SHAPE of the voice is, not how intense the scene is ─
def dirt() -> dict:
    return (_load("npc/intimacy.json").get("dirt") or {})


def level_of_body(b: dict, is_pc: bool = False) -> int:
    """1 = the ordinary voice · 2 = craving shows · 3 = the shape starts to break · 4 = not language any more.
    Read off the values the body already carries (corrupt · shame · broken) — no new switch, no new field."""
    t = dirt()
    lvl = 1
    for row in t.get("levels") or []:
        hit = False
        for c in row.get("any") or []:
            ok = True
            for k, v in c.items():
                try:
                    cur = int((b or {}).get(k) or 0)
                except Exception:
                    cur = 0
                if cur < int(v):
                    ok = False
                    break
            if ok:
                hit = True
                break
        if hit:
            lvl = max(lvl, int(row.get("lvl") or 1))
    if is_pc:
        lvl = min(lvl, int(t.get("pc_cap") or 4))
    return max(1, min(4, lvl))


def level_of(save, aid: str) -> int:
    try:
        from . import intim as IN
        b = IN.body(save.db, aid) or {}
    except Exception:
        b = {}
    return level_of_body(b, is_pc=(aid == "pc"))


def style_cap(style: str) -> int:
    return int((dirt().get("style_cap") or {}).get(style) or 4)


# ── which context a body is in this turn ───────────────────────────────────────────────────────────
def ctx_for(tc, aid: str) -> str:
    """oral · throat · choke · pullout · penetration · anal · general — off THIS turn's intim_out rows."""
    for o in getattr(tc, "intim_out", None) or []:
        act = str(o.get("act") or "")
        role = (o.get("roles") or {}).get(aid) or {}
        if role.get("mouth") and act in ("oral", "sixty_nine", "rim"):
            mods = [str(x).lower() for x in (o.get("mods") or [])]
            if "rough" in mods:
                return "choke"
            if "fast" in mods:
                return "throat"
            return "oral"
        if act == "anal":
            return "anal"
        if act in ("sex", "strap", "toy"):
            return "penetration"
    return "general"


# ── the picker ─────────────────────────────────────────────────────────────────────────────────────
def _h(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()

def _window(band: list, turn: int, n: int, factor: int) -> list:
    """Advance by a full window each turn, so two consecutive turns cannot share one entry. The window is cut
    to band/factor when the bank is thin, which is what keeps the promise where it is possible at all (the old
    formula froze silently instead: start = (turn×n) % len == 0 whenever len ≤ n)."""
    if not band:
        return []
    factor = max(1, int(factor or 2))
    n = max(1, min(int(n), len(band) // factor))
    start = (int(turn) * n) % len(band)
    return [band[(start + i) % len(band)] for i in range(min(n, len(band)))]


_TONE = re.compile("[่-๋]")
_QUOTED = re.compile(r'"([^"\n]{1,400})"|“([^”\n]{1,400})”')
_SEP = re.compile(r"[…—~!?,.;:\-ๆ\s]+")


def _norm(s: str) -> str:
    """Thai sound → the comparable key: tone marks off, repeated letters collapsed."""
    return re.sub(r"(.)\1+", r"\1", _TONE.sub("", str(s or "")))


def keys_of(w: str) -> list:
    """The comparable keys of a written sound — one per piece of a chain ('อือ…อ๊ะ…อ๊า' → ['อือ','อะ','อา']); the '~' is not a key.
    A piece shorter than 2 characters is not a key (a lone เ/ฮ would match half of Thai)."""
    return list(dict.fromkeys(k for k in (_norm(p) for p in _SEP.split(str(w or "").replace("~", " "))) if len(k) >= 2))


def recent_tokens(texts) -> set:
    """The sounds the recent prose already carries: the tokens inside its quoted lines, normalised. `texts` = the narration of the
    last few turns (the caller hands the last 3). Reading prose here is CODE at runtime — an antislop list built from the library."""
    toks = set()
    for t in texts or []:
        for m in _QUOTED.finditer(str(t or "")):
            q = m.group(1) or m.group(2) or ""
            toks.update(x for x in (_norm(p) for p in _SEP.split(q)) if x)
    return toks


def recent_of(tc, n: int = None) -> list:
    """The narration of the last `n` turns off tc.history (default: data scan.turns = 3)."""
    n = n or int(((moans().get("scan") or {}).get("turns")) or 3)
    return [str((t or {}).get("narrator") or "") for t in (getattr(tc, "history", None) or [])[-n:]]


def _used(row: dict, toks: set) -> bool:
    return any(k in toks for k in keys_of(row.get("w")))


def _style_cfg(style: str) -> dict:
    return (moans().get("styles") or {}).get(style) or {}


def _rows(save, style: str, g: str, stage: str) -> list:
    """Every row this style may give a body of sex `g` at `stage`: [{w, when?, ctx?, fam?, src}]. doujin reads overdone's rows
    (its own Japanese words are a separate slot — `_jp_rows`)."""
    L = lib(save)
    base = _style_cfg(style).get("base") or style
    out = []
    if base == "normal":
        for r in ((L.get("normal") or {}).get(g) or {}).get(stage) or []:
            out.append(dict(r, src="norm"))
    elif base == "overdone":
        o = L.get("overdone") or {}
        for f in o.get("families") or []:
            for w in (f.get("stages") or {}).get(stage) or []:
                r = {"w": w} if isinstance(w, str) else dict(w)
                if g in str(r.get("g") or f.get("g") or "f"):          # GENDERFEEL G1 · the word's own g wins, the family's is the fallback
                    out.append(dict(r, fam=f.get("id"), src="fam"))
        for r in ((o.get("fold") or {}).get(g) or {}).get(stage) or []:
            out.append(dict(r, src="fold"))
    return out


def _jp_rows(save, g: str, stage: str) -> list:
    return [dict(r, src="jp") for r in (((lib(save).get("doujin") or {}).get("jp") or {}).get(stage) or [])
            if g in str(r.get("g") or "fm")]


def _ctx_ok(r: dict, ctx: str) -> bool:
    c = r.get("ctx") or "general"
    return c == "general" or c in (CTX_SIDE.get(ctx) or [ctx])


def _tilde(style: str, aid: str, turn: int, tag: str = "") -> str:
    lo_hi = _style_cfg(style).get("tilde")
    if not lo_hi:
        return ""
    lo, hi = int(lo_hi[0]), int(lo_hi[-1])
    return "~" * (lo + int(_h(aid, turn, "tilde", tag), 16) % (hi - lo + 1))


def _with_tilde(w: str, t: str) -> str:
    return (w[:-1] + t + "!") if t and w.endswith("!") else w + t


def pick(save, aid: str, stage: int, turn: int, recent=(), ctx: str = "general", male: bool = False) -> list:
    """The 1-2 sounds this body makes at THIS stage in its style (FB9 F4) — [{w, when?, jp?}] ([] = not Thai / nothing left).
    Never a sound the recent prose carries (`recent` = the last 3 turns' narration) · doujin: at most ONE Japanese word per person,
    bound to the stage by meaning, + ~ 1-2 · stateless: the same turn + person gives the same offer."""
    L = lib(save)
    if not L:
        return []
    st = str(max(0, min(3, int(stage or 0))))
    style = style_of(save, aid)
    cfg = _style_cfg(style)
    g = bank_of(save, aid) or ("m" if male else "f")
    n = max(1, min(2, int((cfg.get("n") or [1, 1, 2, 2])[int(st)])))
    toks = recent_tokens(recent)
    rows = [r for r in _rows(save, style, g, st) if _ctx_ok(r, ctx) and not _used(r, toks)]
    hk = lambda r: _h(aid, turn, st, r["w"])
    # the style's own colour first (a family sound), then the rest in hash order — never two of one family or one key
    oho = []
    try:                                                     # FACEHAB H3 12-12 · a body with the oho face style gives the low-throat family first
        from . import intim as _IN
        if _IN.face_style_of(save, aid) == "oho":
            oho = sorted([r for r in rows if r.get("fam") == "oho"], key=hk)
    except Exception:
        oho = []
    order = oho + sorted([r for r in rows if r.get("src") == "fam" and r not in oho], key=hk) + sorted([r for r in rows if r.get("src") != "fam"], key=hk)
    chosen, seen_f, seen_k = [], set(), set()
    for r in order:
        ks = set(keys_of(r["w"]))
        if (r.get("fam") and r["fam"] in seen_f) or (ks and ks & seen_k):
            continue
        chosen.append(r)
        seen_f.add(r.get("fam"))
        seen_k |= ks
        if len(chosen) >= n:
            break
    out = [{k: v for k, v in r.items() if k in ("w", "when")} for r in chosen]
    jr = cfg.get("jp_rate") or [0, 1]
    if style == "doujin":
        cand = [r for r in _jp_rows(save, g, st) if not _used(r, toks)]
        if cand and int(_h(aid, turn, "jp"), 16) % int(jr[1]) < int(jr[0]):
            r = sorted(cand, key=lambda x: _h(aid, turn, st, x["w"]))[0]
            if len(out) >= n:
                out = out[:max(0, n - 1)]
            out.append({"w": _with_tilde(r["w"], _tilde(style, aid, turn, "jp")), "when": r.get("when") or "", "jp": True})
        elif out:
            out[-1] = dict(out[-1], w=_with_tilde(out[-1]["w"], _tilde(style, aid, turn, "base")))
    return out


def finish_pick(save, aid: str, turn: int, recent=(), male: bool = False) -> list:
    """The sound at the moment of finishing — ONE sound of the body's style (`fin` rows) and, for doujin, its finishing Japanese
    word (อิกุ · เดรุ for a man). Goes into the receipt's `voice` slot. [] = nothing (English / all carried by recent prose)."""
    if not lib(save):
        return []
    style = style_of(save, aid)
    g = bank_of(save, aid) or ("m" if male else "f")
    toks = recent_tokens(recent)
    rows = [r for r in _rows(save, style, g, "fin") if not _used(r, toks)]
    rows.sort(key=lambda r: (0 if r.get("src") == "fam" else 1, _h(aid, turn, "fin", r["w"])))
    out = [{k: v for k, v in rows[0].items() if k in ("w", "when")}] if rows else []
    if style == "doujin":
        cand = [r for r in _jp_rows(save, g, "fin") if not _used(r, toks)]
        if cand:
            r = sorted(cand, key=lambda x: _h(aid, turn, "fin", x["w"]))[0]
            out.append({"w": _with_tilde(r["w"], _tilde(style, aid, turn, "fin")), "when": r.get("when") or "", "jp": True})
    return out


def broken_ok(save, aid: str, stage: int, panting: bool = False) -> bool:
    """Broken speech is allowed only for a style that has it (overdone/doujin) from stage ใกล้ up, and while still panting after a finish."""
    if not _style_cfg(style_of(save, aid)).get("broken"):
        return False
    return int(stage or 0) >= int(moans().get("broken_from") or 2) or bool(panting)


def _fmt_sounds(rows: list) -> str:
    return " · ".join('"' + r["w"] + '"' + (f" ({r['when']})" if r.get("when") else "") for r in rows)


def sound_cue(save, aid: str, stage: int, turn: int, recent=(), ctx: str = "general", male: bool = False, panting: bool = False,
              stage_name: str = "") -> str:
    """The per-body voice part of the intimate line: the picked sounds + the style's rules + the broken-speech gate. '' = not Thai /
    nothing to give. Words live in vox.json `cue`."""
    rows = pick(save, aid, stage, turn, recent, ctx, male)
    if not rows:
        return ""
    style = style_of(save, aid)
    C = moans().get("cue") or {}
    th = _style_cfg(style).get("th") or style
    out = C["sounds"].format(style=th, stage=stage_name or str(stage), list=_fmt_sounds(rows))
    out += " · " + (C.get("rules") or {}).get(style, "")
    out += " · " + C["broken_on" if broken_ok(save, aid, stage, panting) else "broken_off"]
    return out


def receipt_voice(save, aid: str, turn: int, recent=(), male: bool = False) -> str:
    """The `voice` slot of the advance receipt — the sound at the moment of finishing (words: vox.json cue.receipt)."""
    rows = finish_pick(save, aid, turn, recent, male)
    if not rows:
        return ""
    return str((moans().get("cue") or {}).get("receipt") or "{list}").format(list=_fmt_sounds(rows))


def moan_candidates(save, aid: str, rung: str, state: str = "", reg: str = "", ctx: str = "general",
                    turn: int = 0, n: int = 4, male: bool = False) -> list:
    """The climax passage's moans for the taker/man (climaxdetail): the stage the rung names (peak → the finishing sounds). [] when
    there is no library. `state`/`reg` are kept for the old call shape and ignored."""
    r = str(rung or "")
    rows = finish_pick(save, aid, turn, (), male) if r == "peak" else pick(save, aid, RUNG_STAGE.get(r, 3), turn, (), ctx, male)
    return [dict(x, rung=r, ctx=ctx) for x in rows[:max(1, int(n))]]


def voice_ceiling(save, extra: dict = None) -> str:
    """The line the narrator sees at the point of decision: the style's cap on transcribed voice lines and what a voice is MADE
    of (FB9 F4: the sounds the machine gave that body). `extra` (CLIMAXDETAIL2) = {taker: n} the climax grants on top.
    CLIMAXWIRE's near-turn lift is gone (12-13): a body at the edge is not told the voice is expected — the page decides."""
    st = (moans().get("styles") or {}).get(style_of(save)) or {}
    d = density(save)
    th = st.get("th") or style_of(save)
    tail = ""
    if extra:
        bits = [f"{save.name(a)} up to {n}" for a, n in extra.items() if a]
        if bits:
            tail = (f" At this turn's climax the taking body is granted more: {' · '.join(bits)} — those lines are "
                    "part of the climax passage, never extra chatter.")
    return (f" STYLE {th}: at most {d} transcribed moans this turn — ONE normally, a second ONLY when a body is at "
            "its peak; never one per body just because several are offered. A body that voices is made of the sounds ITS cue "
            "gave (1-2) — shaped by the style's rules, never a sound the cue did not give; breath and silence are still correct "
            "for a body that makes none. Each body's own `moan_style` (speech.json) overrides the campaign style. "
            "Never write ♡. The player character's body is voiced the same way — its sounds and breath are the "
            "narration's, its words and choices are the player's."
            + tail)



# ── action sounds ──────────────────────────────────────────────────────────────────────────────────
def place_material(save, here: str) -> str:
    """wood · bed · tile · water — off the place's floor/furniture fills; bed wins if a bed is in the room."""
    try:
        from .scene import flat_fills
        fills = flat_fills(json.loads((Path(save.db) / "World" / "fills.json").read_text(encoding="utf-8")).get("slots"))
    except Exception:
        fills = {}
    fur = str((fills.get(f"place:{here}.furniture") or {}).get("v") or "").lower()
    floor = str((fills.get(f"place:{here}.floor") or {}).get("v") or "").lower()
    if "เตียง" in fur or "bed" in fur or "ที่นอน" in fur:
        return "bed"
    for word, mat in FLOOR_WORDS:
        if word in floor or word in fur:
            return mat
    return "wood"


def _group_words(group: dict, material: str = "") -> list:
    if "words" in group:
        return list(group["words"])
    key = material if material in group else ("wood" if "wood" in group else next((k for k, v in group.items() if isinstance(v, list)), ""))
    return list(group.get(key) or [])


def _pick_words(words: list, aid: str, turn: int, n: int) -> list:
    order = sorted(words, key=lambda e: _h(aid, e.get("w")))
    return _window(order, turn, n, 2)


def action_candidates(save, acts: list, here: str = "", turn: int = 0, n: int = 2, oral=None) -> dict:
    """{group: [{w, when}]} for this turn's acts — 2 per primary group, at most 4 entries total across groups.
    The bank first; a group with no rows returns {} and the prompt's own spelling rules take over.
    VOXTHAI 12-13 · `oral` = the sexes a mouth is ON this turn ({'m','f'}, from the act's receiver): an oral act draws
    `oral_m` (the throat of a mouth on him) or `oral_f` (the wet of a mouth on her) instead of the generic mouth bank;
    rim draws the wet-lick lane (oral_f) whatever the receiver's sex. Empty = the old generic `oral` group."""
    if not thai(save):
        return {}
    T = actions()
    amap = T.get("act_map") or {}
    groups = []
    oral = {str(x) for x in (oral or ())}
    for a in acts or []:
        gs = list(amap.get(str(a)) or [])
        if str(a) in ("oral", "sixty_nine", "rim") and oral:
            gs = [g for g in gs if g != "oral"]
            gs += ["oral_f"] if str(a) == "rim" else [f"oral_{x}" for x in ("m", "f") if x in oral]
            if not any(g in ("oral_m", "oral_f") for g in gs):      # a bank without the lane still says something
                gs.append("oral")
        for g in gs:
            if g not in groups:
                groups.append(g)
    if not groups:
        return {}
    material = place_material(save, here) if here else "wood"
    # Round-robin, so a three-group act (wet · skin · surface) covers every group before a group takes its second
    # entry — the cap is 4 entries, and covering the act matters more than doubling one material.
    picked = {}
    for g in groups:
        words = _group_words((T.get("groups") or {}).get(g) or {}, material)
        picked[g] = _pick_words(words, f"{g}|{material}", turn, n)
    out, total = {}, 0
    for i in range(n):
        for g in groups:
            if total >= 4:
                break
            if i < len(picked.get(g) or []):
                out.setdefault(g, []).append({"w": picked[g][i].get("w"), "when": picked[g][i].get("when") or ""})
                total += 1
        if total >= 4:
            break
    return out


def climax_candidates(save, aid: str, male: bool, where: str = "", turn: int = 0, n: int = 1) -> list:
    """PLANSHORT 11-09 · the SOUND of finishing — male (the seed leaving: พรวด · ปรืด) · female (the wet/squirt: ฉีด · ฉ่ำ).
    `where` (now.cum_where — vagina · stomach · mouth · outside · condom …) scores a matching entry first; selection is
    stateless by turn+person like every other sound. [] = the bank has nothing / not Thai (caller says it in words)."""
    if not thai(save):
        return []
    rows = (actions().get("climax") or {}).get("male" if male else "female") or []
    if not rows:
        return []
    w = str(where or "")
    order = sorted(rows, key=lambda e: (0 if w and w in (e.get("where") or []) else 1, _h(aid, e.get("w"), w)))
    picked = _window(order, turn, max(1, int(n)), 2)
    # VOICEFIX · "พรวด" is the PRIMARY sound of a male release, whatever the destination (เจ้านาย 11-10).
    # The rest of the window stays for variety; the first entry is always the bank's own burst.
    if male:
        pref = next((e for e in rows if str(e.get("w")) == "พรวด"), None)
        if pref is not None:
            picked = [pref] + [e for e in picked if e is not pref][:max(0, int(n) - 1)]
    return [{"w": e.get("w"), "when": e.get("when") or ""} for e in picked]


def action_extra(save, kind: str, here: str = "", turn: int = 0) -> list:
    """One entry for the turn's EXTRA group (room/cloth/impact/world)."""
    if not thai(save):
        return []
    T = actions()
    g = {"room": "surface", "cloth": "cloth", "impact": "impact", "world": "world"}.get(kind)
    if not g:
        return []
    words = _group_words((T.get("groups") or {}).get(g) or {}, place_material(save, here) if here else "wood")
    return [{"w": e.get("w"), "when": e.get("when") or ""} for e in _pick_words(words, f"x|{g}", turn, 1)]
