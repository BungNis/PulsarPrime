"""VOXSTYLE · VOXACTION (2026-11-09) · IKIGOE (2026-11-10) — the moan and action-sound libraries.

    web/v2/data/npc/vox.json          the moans: two styles (normal · doujin), Thai only
    web/v2/data/world/action_sound.json the action sounds: by material (wet · oral · skin · impact · surface · cloth · world)
    web/v2/data/npc/intimacy.json      `dirt` = the four dirt levels and their thresholds

IKIGOE 2026-11-10 rewrote the selection. The old funnel (style → ctx → rung, each a hard filter) sliced a
296-word bank down to 3-16 words per act, and `_window` froze completely when the slice was ≤ n — the same four
words, in the same order, every turn, forever. The bank is now RANKED (ctx and rung are weights, not gates), the
offer rotates over the top `band` DISTINCT base sounds, and the window is sized so two consecutive turns cannot
share one (len ≥ n×min_factor). Selection stays stateless (turn + person): an undo replays the same offer.

The offer is a SHAPE, not a finished word: base sound + its `when` + 2-3 ways of writing it (`forms`). A single
base multiplies into many renderings, which is what the doujin register actually does — the old bank had 181 of
186 entries written as `X~…` and read as one sound.
"""
import hashlib
import json
from pathlib import Path

_HERE = Path(__file__).parent / "data"
_CACHE = {}

RUNG_ORDER = ["stirring", "held", "slipping", "breaking", "peak"]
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


BANK_STYLE = {"ikigoe": "doujin"}      # VOICEFIX · the ikigoe habit uses the doujin bank's shapes; its own voice is per person


def _speech(save, aid: str) -> dict:
    try:
        from .scene import read
        return read(Path(save.db) / "Actors" / aid / "speech.json", {}) or {}
    except Exception:
        return {}


def style_of(save, aid: str = None) -> str:
    """VOICEFIX · a CHARACTER's own moan style first (`speech.json` `moan_style`), else the campaign's voice_style.
    Values: normal · doujin · ikigoe (the per-character habit) — anything else falls back."""
    if aid:
        raw = str((_speech(save, aid) or {}).get("moan_style") or "").strip().lower()
        if raw in (moans().get("styles") or {}):
            return raw
    raw = str(((getattr(save, "meta", None) or {}).get("voice_style") or "normal")).strip().lower()
    return raw if raw in (moans().get("styles") or {}) else "normal"


def set_style(save, style: str, aid: str = None) -> bool:
    style = str(style or "").strip().lower()
    if style not in (moans().get("styles") or {}):
        return False
    if aid:
        from .scene import read, write
        fp = Path(save.db) / "Actors" / aid / "speech.json"
        sp = read(fp, {}) or {}
        sp["moan_style"] = style
        write(fp, sp)
        return True
    if getattr(save, "meta", None) is None:
        save.meta = {}
    save.meta["voice_style"] = style
    return True


def density(save, aid: str = None) -> int:
    st = (moans().get("styles") or {}).get(style_of(save, aid)) or {}
    d = st.get("density") or [1, 2]
    try:
        return max(1, int(d[-1]))
    except Exception:
        return 2


def thai(save) -> bool:
    """The library is Thai-only (เจ้านาย 2026-11-09). Blank follows the engine's own default — Thai."""
    lang = str(((getattr(save, "meta", None) or {}).get("narration_lang") or "Thai")).strip().lower()
    return lang.startswith("thai") or lang.startswith("ไทย")


# ── IKIGOE · the dirt level (1-4) — how broken the SHAPE of the voice is, not how intense the scene is ─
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


def render_forms(base: str, level: int, k: int = 3) -> list:
    """2-3 ways THIS base sound may be written at this dirt level — the notation axis (IKIGOE Q2/Q11).
    The narrator keeps the base and picks a shape; it never invents a different sound. A base that is already
    a sequence (`อือ…อือ…อือ`) is not doubled again — its own length IS the shape.
    VOICEFIX: the heart form is GONE (เจ้านาย 11-10: `"อึก♡อึก…"` — เอาหัวใจออก); the voiced ゛ stays at level 3+."""
    base = str(base or "").replace("♡", "").strip()
    if not base:
        return []
    long_or_seq = len(base) > 7 or "…" in base
    opts = [base + "…"] if long_or_seq else [base + "…", base + "…" + base, base + " " + base]
    if level >= 3:
        opts += [base + "゛"]
    out, seen = [], set()
    for o in opts:
        o = o.replace("♡", "")
        if o not in seen and o != base:
            seen.add(o)
            out.append(o)
        if len(out) >= k:
            break
    return out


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


# ── offer building ─────────────────────────────────────────────────────────────────────────────────
def _h(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()


def _score(e: dict, state: str, reg: str, ctx: str, rung: str, lvl: int) -> int:
    """Preference, never a wall (IKIGOE Q8): the act's context and THIS rung weigh most, the body's state and
    register colour it, and the dirt level wants to sit where the body is."""
    side = CTX_SIDE.get(ctx) or [ctx]
    # The act's context dominates by design (IKIGOE 11-10): with the old 8/4 weights a general row with the
    # right rung, state and dirt level outscored a correct-act row, and an oral scene was offered climax sounds.
    s = 24 if e.get("ctx") == ctx else (8 if e.get("ctx") in side else 0)
    if not rung:
        pass
    elif e.get("rung") == rung:
        s += 3
    else:
        i = RUNG_ORDER.index(rung) if rung in RUNG_ORDER else -1
        j = RUNG_ORDER.index(e.get("rung")) if e.get("rung") in RUNG_ORDER else -1
        if i >= 0 and j >= 0 and abs(i - j) == 1:
            s += 1
    if state and state in (e.get("states") or []):
        s += 4
    if reg and reg in (e.get("reg") or []):
        s += 3
    if lvl:
        el = int(e.get("lvl") or 2)
        if el == lvl:
            s += 4
        elif abs(el - lvl) == 1:
            s += 2
    return s


def _band(order: list, size: int) -> list:
    """The offer may rotate over the top `size` DISTINCT base sounds — not rows, so a bank full of spelling
    variants cannot crowd the band with one sound."""
    out, seen = [], set()
    for e in order:
        w = str(e.get("w") or "").strip()
        if not w or w in seen:
            continue
        seen.add(w)
        out.append(e)
        if len(out) >= size:
            break
    return out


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


def moan_candidates(save, aid: str, rung: str, state: str = "", reg: str = "", ctx: str = "general",
                    turn: int = 0, n: int = 4, male: bool = False) -> list:
    """The shapes this body may use this turn. Each entry: base sound `w`, its `when`, its `rung`/`ctx`/`lvl`,
    and `forms` = 2-3 written renderings. [] = nothing in the bank (caller falls back)."""
    if not thai(save):
        return []
    style = style_of(save, aid)
    bank_style = BANK_STYLE.get(style, style)
    g = "m" if male else "f"
    rows = [e for e in (moans().get("entries") or [])
            if e.get("g") == g and (e.get("style") == bank_style or e.get("style") == "any")]
    if not rows:
        return []
    BANK = moans().get("bank") or {}
    band_size = int(BANK.get("band") or 24)
    factor = int(BANK.get("min_factor") or 2)
    # PEAKINFER 12-05 · IKIGOE removed (เจ้านาย: "อยากให้เอาเสียงคราง อิกิโกเอะออก"): no dirt level, no rung, no written
    # forms — the bank is filtered by style and ranked by the act's context, the state and the register only
    lvl = 0
    use = rows
    # IKIGOE · rank, then keep a BAND of the genuinely good rows: the window slides over `band` entries, so a
    # band that reached down to barely-scoring rows would offer the wrong act's sounds on the turns that land
    # deep in the cycle. The floor is relative to this turn's best row, never a fixed number.
    scored = sorted(((_score(e, state, reg, ctx, rung, lvl),
                      _h(aid, e.get("w"), e.get("ctx"), e.get("rung"), e.get("lvl")), e) for e in use),
                    key=lambda t: (-t[0], t[1]))
    top = scored[0][0] if scored else 0
    floor = max(1, int(top * 0.65))
    order = [e for s, _hsh, e in scored if s >= floor]
    band = _band(order or [e for _s, _hsh, e in scored], band_size)
    picked = []
    for e in _window(band, turn, n, factor):
        base = str(e.get("w") or "").replace("♡", "")
        picked.append({"w": base, "when": str(e.get("when") or "").replace("♡", ""), "rung": e.get("rung"),
                       "ctx": e.get("ctx") or "general", "lvl": int(e.get("lvl") or 2),
                       "type": e.get("type") or "moan", "forms": []})
    return picked


def voice_ceiling(save, extra: dict = None) -> str:
    """The line the narrator sees at the point of decision: how many transcriptions each body's own style allows and
    HOW a transcription is written (IKIGOE). VOICEFIX: it is a CEILING, not a quota — the model may choose zero, one
    or the cap; silence and breath are valid answers. `extra` (CLIMAXDETAIL2) = {taker: n} the climax grants on top."""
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
            "its peak; never one per body just because several are offered. NOBODY has to make a sound: "
            "choose zero, one or the cap; breath and silence are correct answers, and a cue is an offer, never an "
            "order. Each body's own `moan_style` (speech.json) overrides the campaign style. Never the same sound on "
            "two turns running. Each offered entry is a sound with its 'when': choose the one the scene calls for and "
            "the shape the moment gives it. Never write ♡. The player character's body is voiced the same way — its sounds and breath are the "
            "narration's, its words and choices are the player's."
            + tail)


# ── action sounds ──────────────────────────────────────────────────────────────────────────────────
def place_material(save, here: str) -> str:
    """wood · bed · tile · water — off the place's floor/furniture fills; bed wins if a bed is in the room."""
    try:
        fills = json.loads((Path(save.db) / "World" / "fills.json").read_text(encoding="utf-8")).get("slots") or {}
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


def action_candidates(save, acts: list, here: str = "", turn: int = 0, n: int = 2) -> dict:
    """{group: [{w, when}]} for this turn's acts — 2 per primary group, at most 4 entries total across groups.
    The bank first; a group with no rows returns {} and the prompt's own spelling rules take over."""
    if not thai(save):
        return {}
    T = actions()
    amap = T.get("act_map") or {}
    groups = []
    for a in acts or []:
        for g in amap.get(str(a)) or []:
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
