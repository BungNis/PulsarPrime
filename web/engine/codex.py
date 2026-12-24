"""Codex: build a world and cast from a source work

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import json
import re
import requests as http
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine.storage import save_json_atomic
from web.engine._host import H

# ── moved code ──
CODEX_DEPTH = {
    "brief":    {"src_chars": 900,
                 "directive": "Keep each character TIGHT: identity, role, and a one-line backstory only. "
                              "Skip deep psyche/skills/appearance unless they are central to who they are."},
    "standard": {"src_chars": 1800,
                 "directive": "Give a solid profile: role, a few defining traits, core motivations, a 2-4 "
                              "sentence backstory, and the notable skills the source states."},
    "deep":     {"src_chars": 3600,
                 "directive": "Be THOROUGH — fill every field the source supports: appearance, voice/manner, "
                              "psyche (motivations, wounds, contradictions), skills, likes/dislikes, a full "
                              "4-6 sentence backstory, and any canon-important notes. Depth without inventing."},
}
CODEX_DEPTH_DEFAULT = "standard"
# Deep research (full-page raw → base distill → deepen passes). A full page is fetched once, stored, then
# read chunk-by-chunk: chunk 0 seeds the profile, each further chunk drives one "deepen" pass that fills
# fields the earlier chunks left thin (History/Abilities/Relationships usually live in later sections).
# Rounds are tier-gated so key characters go deep while the long tail stays cheap (bounded cost).
CODEX_CHUNK_CHARS = 5000       # size of one raw chunk fed to a distill/deepen pass
CODEX_DEEPEN_ROUNDS = {"main": 4, "supporting": 2, "background": 0}   # extra deepen passes after base, by tier
CODEX_DEEP_TIERS = ("main", "supporting")   # tiers that get full-page raw + deepening (background stays lead-only)
CODEX_WORLD_TOPICS = ("overview", "geography", "power_system", "factions", "history")
CODEX_WORLD_CORE   = {"geography", "power_system", "factions", "history"}   # topics coverage measures
CODEX_SRC_TEXT_CAP = 6000      # cap of fetched source text handed to one character distill call
CODEX_WORLD_TEXT_CAP = 9000    # cap for the (multi-page) world source text
CODEX_TL_TEXT_CAP    = 16000   # cap for the (multi-page, full) timeline source text — deeper than world
CODEX_WORLD_PAGE_CHARS = 1400  # per-subject fetch budget when assembling world text

def _codex_chat(sysmsg: str, user_obj: dict, sec: dict, cfg: dict, tag: str, timeout: int = 60,
                retries: int = 0):
    """One Codex distill/discover pass on the secondary (light) model — mirrors call_tagger's
    transport (JSON object, temp 0). Returns the parsed dict or None; never raises. `retries` = extra
    attempts on a soft (parse/transport) failure — used by the deepen passes, whose extracted depth is
    the point, so a one-off unparseable reply is worth one more try."""
    sec = sec or {}
    if not sysmsg or not sec.get("url") or not sec.get("api_key") or str(sec["api_key"]).startswith("YOUR_"):
        return None
    model = (cfg or {}).get("tagger_model") or sec.get("model")
    payload = {
        "model": model, "temperature": 0.0,
        "messages": [{"role": "system", "content": sysmsg},
                     {"role": "user",   "content": json.dumps(user_obj, ensure_ascii=False)}],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    headers = {"Authorization": f"Bearer {sec['api_key']}"}
    try:
        return H._chat_json(sec["url"], payload, headers, timeout=timeout, retries=retries, tag=tag)
    except Exception as _e:
        _swallow("codex.chat", _e)
        return None

def _codex_discover_cast(source_name: str, have: list, n: int, sec: dict, cfg: dict,
                         exhaustive: bool = False) -> list:
    """Cast Scout pass: named characters of `source`, each tagged with a tier (main/supporting/
    background) and ranked most-central first, excluding names already in `have`. Returns a list of
    (name, tier). The model names people; each is grounded by a real source fetch afterward, so any
    unfetchable/invented name is simply dropped. `exhaustive` tells the scout to reach past the core
    into recurring supporting + named background characters (for density 'all')."""
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "Discover.txt"),
                      {"source": source_name, "have": have or [], "n": int(n),
                       "exhaustive": bool(exhaustive)},
                      sec, cfg, "codex.discover", timeout=40)
    pairs, seen = [], {str(h).strip().lower() for h in (have or [])}
    if isinstance(out, dict):
        rows = out.get("cast") or out.get("names") or []      # accept legacy {"names":[...]} too
        for x in rows:
            if isinstance(x, dict):
                name = str(x.get("name") or "").strip()
                tier = str(x.get("tier") or "supporting").strip().lower()
            else:
                name, tier = str(x).strip(), "supporting"
            if tier not in H.CODEX_TIERS:
                tier = "supporting"
            if name and name.lower() not in seen:
                pairs.append((name, tier)); seen.add(name.lower())
    return pairs

_FANDOM_CHAR_CATS = ("Characters", "Character", "Protagonists", "Antagonists", "Supporting Characters")
_NON_CHAR_TITLE = re.compile(r"^(list of|category:|characters?$)|/|\(disambiguation\)", re.I)

def _fandom_category_members(wiki: str, category: str, cap: int = 600) -> list:
    """Enumerate real page titles in a Fandom wiki category (paginated MediaWiki API). This is how
    density 'all' reaches the FULL documented cast: the wiki's character category lists every character
    it covers — usually far more than a model can recall. Network-guarded (returns [] on any failure);
    filters out obvious non-character pages (namespaced titles, 'List of …', disambiguations)."""
    if not wiki or not category:
        return []
    base = f"https://{wiki}.fandom.com/api.php"
    out, cont, seen = [], None, set()
    for _ in range(20):                                   # up to 20 pages of 500 = 10k, well past any cast
        params = {"action": "query", "format": "json", "list": "categorymembers",
                  "cmtitle": f"Category:{category}", "cmlimit": 500, "cmtype": "page"}
        if cont:
            params["cmcontinue"] = cont
        try:
            r = http.get(base, params=params, headers=H._WIKI_UA, timeout=H.REF_TIMEOUT)
            r.raise_for_status()
            j = r.json()
        except Exception as _e:
            _swallow("codex.catmembers", _e); break
        for m in (j.get("query", {}).get("categorymembers", []) or []):
            t = (m.get("title") or "").strip()
            if not t or ":" in t or _NON_CHAR_TITLE.search(t) or t.lower() in seen:
                continue
            seen.add(t.lower()); out.append(t)
            if len(out) >= cap:
                return out
        cont = j.get("continue", {}).get("cmcontinue")
        if not cont:
            break
    return out

def _codex_full_roster(source_ctx: dict, ranked: list, cap: int) -> tuple:
    """Exhaustive cast plan: the model's centrality-ranked names (main/supporting) FIRST, then the wiki's
    full character category as the background long-tail, deduped and capped. Returns (roster, enumerated)
    where roster is [(name,tier)] and enumerated is how many the category added. Falls back to just the
    ranked list when the wiki has no reachable character category."""
    seen = {n.lower() for n, _ in ranked}
    roster = list(ranked)
    wiki = (source_ctx or {}).get("fandom_wiki")
    added = 0
    if wiki:
        for cat in _FANDOM_CHAR_CATS:
            for title in H._fandom_category_members(wiki, cat, cap=cap * 2):
                if title.lower() in seen:
                    continue
                seen.add(title.lower()); roster.append((title, "background")); added += 1
                if len(roster) >= cap:
                    return roster[:cap], added
            if added:                                     # the first category that yields a roster wins
                break
    return roster[:cap], added

def _codex_discover_world_subjects(source_name: str, sec: dict, cfg: dict) -> list:
    """World Scout pass: canonical WORLD-subject titles (setting / power system / factions /
    history) to look up — NOT characters. Each is grounded by a real fetch afterward. This exists
    because a franchise named after its protagonist (Naruto → the character page) would otherwise
    feed the world distiller a character bio; scouting world subjects fetches the RIGHT pages."""
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "WorldTopics.txt"),
                      {"source": source_name, "topics": [t for t in CODEX_WORLD_TOPICS if t != "overview"]},
                      sec, cfg, "codex.world_scout", timeout=40)
    subs = []
    if isinstance(out, dict):
        for s in (out.get("subjects") or []):
            if isinstance(s, dict) and (s.get("query") or "").strip():
                subs.append({"category": (s.get("category") or "").strip(),
                             "query": s["query"].strip()})
    return subs[:8]                                       # bound the number of world pages fetched

def _codex_fetch_world_text(source_name: str, source_ctx: dict, sources,
                            sec: dict = None, cfg: dict = None) -> str:
    """Source text for the world pass. A Wikipedia intro on the work gives a top-level overview,
    then each scouted world SUBJECT (power system / geography / factions / history) is fetched on
    its own Fandom page so the distiller grounds those topics on the right material — not on the
    eponymous character's page. Every fetch is network-guarded; returns whatever it got (may be '')."""
    parts = []
    try:
        t = H.wiki_lookup(source_name, chars=2500)          # franchise-level overview
        if t: parts.append(f"[OVERVIEW]\n{t}")
    except Exception as _e:
        _swallow("codex.world.wiki", _e)
    wiki = (source_ctx or {}).get("fandom_wiki")
    if wiki:
        for sub in H._codex_discover_world_subjects(source_name, sec, cfg):
            try:
                t = H._fandom_extract(wiki, sub["query"], chars=CODEX_WORLD_PAGE_CHARS)
            except Exception as _e:
                _swallow("codex.world.fandom", _e); continue
            if t:
                parts.append(f"[{sub['category'].upper()}: {sub['query']}]\n{t}")
            if sum(len(p) for p in parts) >= CODEX_WORLD_TEXT_CAP:
                break
    return "\n\n".join(parts)[:CODEX_WORLD_TEXT_CAP]

def _codex_distill_world(source_name: str, source_text: str, lang_dir: str, sec: dict, cfg: dict) -> list:
    """World Distiller: fetched overview → a flat list of source-grounded worldbook facts
    [{category,name,fact}]. Empty when there's no source text (never fabricates a world)."""
    if not (source_text or "").strip():
        return []
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "World.txt"),
                      {"source": source_name, "language_directive": lang_dir,
                       "source_text": source_text[:CODEX_WORLD_TEXT_CAP],
                       "topics": list(CODEX_WORLD_TOPICS)},
                      sec, cfg, "codex.world", timeout=120)
    facts = []
    if isinstance(out, dict):
        for f in (out.get("facts") or []):
            if isinstance(f, dict) and (f.get("fact") or "").strip():
                cat = (f.get("category") or "world").strip() or "world"
                facts.append({"category": cat, "name": (f.get("name") or "").strip(),
                              "fact": f["fact"].strip()})
    return facts

CODEX_WORLD_CHUNKS_PER_SUBJECT = 2   # how many raw chunks of each world subject page to distill (depth vs cost)

def _codex_world_subjects_full(db: Path, source_name: str, source_ctx: dict, sources,
                               sec: dict, cfg: dict, turn: int) -> list:
    """Fetch the franchise overview + each scouted world subject as a FULL page, persisting each as raw.
    Returns [(label, text)] — whole pages, not lead snippets — so history/factions/power-system are each
    grounded on their complete article. Reuses a stored raw when present (no re-fetch)."""
    parts = []
    try:
        t = H.wiki_lookup(source_name, chars=4000)              # franchise-level overview (fuller than before)
        if t:
            parts.append(("OVERVIEW", t))
    except Exception as _e:
        _swallow("codex.world.wiki", _e)
    wiki = (source_ctx or {}).get("fandom_wiki")
    if wiki:
        for sub in H._codex_discover_world_subjects(source_name, sec, cfg):
            q = (sub.get("query") or "").strip()
            if not q:
                continue
            key = f"world::{sub.get('category','')}::{q}"
            stored = H.load_raw_source(db, key)
            t = str((stored or {}).get("text") or "")
            if not t:
                try:
                    t = H._fandom_extract_full(wiki, q, H.CODEX_RAW_CAP)
                except Exception as _e:
                    _swallow("codex.world.fandom", _e); t = ""
                if t:
                    H.save_raw_source(db, key, q, t, f"fandom:{wiki}", turn)
            if t:
                parts.append((f"{(sub.get('category') or 'world').upper()}: {q}", t))
    return parts

def _codex_world_facts(db: Path, source_name: str, source_ctx: dict, sources,
                       lang_dir: str, sec: dict, cfg: dict, turn: int) -> list:
    """Deep world pass: distill each full subject page on its OWN (first chunks) into worldbook facts,
    then dedup. Grounding every topic on its complete page — instead of one shared 9k-char dump that
    truncated later subjects — is what makes the world canon deep rather than a thin overview."""
    facts, seen = [], set()
    for _label, text in _codex_world_subjects_full(db, source_name, source_ctx, sources, sec, cfg, turn):
        for ch in H._chunk_text(text, CODEX_CHUNK_CHARS)[:CODEX_WORLD_CHUNKS_PER_SUBJECT]:
            for f in _codex_distill_world(source_name, ch, lang_dir, sec, cfg):
                k = (f["category"].lower(), f["fact"][:80].lower())
                if k in seen:
                    continue
                seen.add(k); facts.append(f)
    return facts

def _codex_distill_character(name: str, source_name: str, source_text: str,
                             lang_dir: str, depth_dir: str, sec: dict, cfg: dict):
    """Cast Distiller: fetched source bio → a structured character `core` (the schema
    apply_char_build stores). depth_dir tunes how thoroughly the profile is filled (M2). Returns the
    core dict, or None when the model's found-gate says the fetched text isn't really about this
    character (wrong page / disambiguation / empty) — the faithfulness floor that keeps a mis-fetch
    from becoming a fabricated NPC."""
    if not (source_text or "").strip():
        return None
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "Character.txt"),
                      {"name": name, "source": source_name, "language_directive": lang_dir,
                       "depth_directive": depth_dir or CODEX_DEPTH[CODEX_DEPTH_DEFAULT]["directive"],
                       "source_text": source_text[:CODEX_SRC_TEXT_CAP]},
                      sec, cfg, "codex.char", timeout=120)
    if not isinstance(out, dict) or not out.get("found"):
        return None
    core = out.get("core")
    if not isinstance(core, dict) or not core:
        return None
    ident = core.get("identity") if isinstance(core.get("identity"), dict) else {}
    if not ident.get("name"):
        ident["name"] = name
    core["identity"] = ident
    return core

def _codex_deepen_character(name: str, source_name: str, chunk: str, existing_core: dict,
                            lang_dir: str, sec: dict, cfg: dict) -> dict:
    """One DEEPEN pass: given the profile so far (existing_core) plus a FURTHER source chunk, extract
    only the NEW/enriched facts to fold in. Returns a partial core dict, or {} when the chunk adds
    nothing or the call fails — a no-op, not a failure (unlike the base distill's found-gate). Always
    asks for deep extraction: it is the merge (below) that protects established facts."""
    if not (chunk or "").strip():
        return {}
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "Character.txt"),
                      {"name": name, "source": source_name, "language_directive": lang_dir,
                       "depth_directive": CODEX_DEPTH["deep"]["directive"],
                       "existing_core": existing_core or {},
                       "source_text": chunk[:CODEX_SRC_TEXT_CAP]},
                      sec, cfg, "codex.deepen", timeout=120, retries=1)
    if not isinstance(out, dict):
        return {}
    core = out.get("core")
    return core if isinstance(core, dict) else {}

_CORE_TOP_LISTS = ("skills", "likes", "dislikes")
_CORE_PSYCHE_LISTS = ("motivations", "wounds", "contradictions", "moral_lines")

def _codex_merge_core(base: dict, add: dict) -> dict:
    """Fold a deepen pass into the running profile: union list fields (deduped), fill EMPTY scalar /
    sub-object fields, and APPEND genuinely-new backstory/notes text — but never overwrite a fact an
    earlier (higher-priority) chunk already established. Mutates and returns `base`."""
    if not isinstance(add, dict) or not add:
        return base
    def _uniq(seq, cap):
        out, seen = [], set()
        for x in seq:
            s = str(x).strip()
            if s and s.lower() not in seen:
                seen.add(s.lower()); out.append(s)
        return out[:cap]
    bi = base.setdefault("identity", {}); ai = add.get("identity") or {}
    if isinstance(ai, dict):
        for k in ("name", "role", "age", "age_day", "origin"):
            if ai.get(k) and not bi.get(k):
                bi[k] = ai[k]
        # `birth` is the one identity field a later pass may sharpen. Fill-only is right for the
        # rest — an established name must not be rewritten by a chunk that knew less — but a first
        # pass often has only "born in 1892" and a later one supplies the month and the day. More
        # precision about the SAME year is a correction, not a contradiction; a different year is
        # left alone, because that is the case fill-only exists to protect.
        nb, ob = ai.get("birth"), bi.get("birth")
        if isinstance(nb, dict) and nb.get("year"):
            if not isinstance(ob, dict) or not ob.get("year"):
                bi["birth"] = dict(nb)
            elif str(ob.get("year")) == str(nb.get("year")):
                for part in ("month", "day"):
                    if nb.get(part) and not ob.get(part):
                        ob[part] = nb[part]
        if ai.get("aliases"):
            bi["aliases"] = _uniq(list(bi.get("aliases") or []) + list(ai["aliases"]), 12)
    for grp in ("appearance", "voice"):
        ag = add.get(grp)
        if isinstance(ag, dict):
            bg = base.setdefault(grp, {})
            for k, v in ag.items():
                if v and not bg.get(k):
                    bg[k] = v
    ap = add.get("psyche")
    if isinstance(ap, dict):
        bp = base.setdefault("psyche", {})
        for k in _CORE_PSYCHE_LISTS:
            if ap.get(k):
                bp[k] = _uniq(list(bp.get(k) or []) + list(ap[k]), 10)
    for k in _CORE_TOP_LISTS:
        if add.get(k):
            base[k] = _uniq(list(base.get(k) or []) + list(add[k]), 15)
    for k in ("backstory", "notes"):
        new = str(add.get(k) or "").strip()
        if not new:
            continue
        cur = str(base.get(k) or "").strip()
        if not cur:
            base[k] = new
        elif new.lower() not in cur.lower():
            base[k] = (cur + " " + new)[:2400]
    return base

def _codex_deepen_plan(tier: str, depth: str) -> int:
    """How many deepen passes a character gets, from its tier and the player's chosen depth. 'brief'
    depth opts out of deepening entirely (a tight profile by choice); 'standard' gets a moderate pass
    count; 'deep' gets the tier's full allowance. Background tiers never deepen."""
    if depth == "brief" or tier not in CODEX_DEEP_TIERS:
        return 0
    full = CODEX_DEEPEN_ROUNDS.get(tier, 0)
    return max(1, full // 2) if depth == "standard" else full

def _codex_research_character(db: Path, name: str, tier: str, depth: str, source_name: str,
                              source_ctx: dict, sources, lang_dir: str, sec: dict, cfg: dict,
                              turn: int, should_stop=None, emit=None):
    """Research ONE character into a stored `core`. Deep tiers (main/supporting, unless depth=brief)
    fetch the FULL page, persist it as raw, distill the lead chunk, then run tier/depth-bounded deepen
    passes over the later chunks — each folding in only NEW facts (established facts never overwritten).
    Background stays lead-only + a single distill (cheap). Reuses a stored raw when present, so a
    re-run / 'deepen existing' never re-fetches. Returns (core, src, raw_chars) or (None, '', 0)."""
    should_stop = should_stop or (lambda: False)
    emit = emit or (lambda ev: None)
    rounds = _codex_deepen_plan(tier, depth)
    if rounds == 0:                                       # long tail / brief: lead prose, one pass
        td = H._depth_for_tier(depth, tier)
        tcfg = CODEX_DEPTH.get(td, CODEX_DEPTH[CODEX_DEPTH_DEFAULT])
        text, src = H.reference_lookup(name, source_ctx, sources, chars=tcfg["src_chars"])
        if not text:
            return None, "", 0
        H._apply_reference(db, name, text, src)
        core = _codex_distill_character(name, source_name, text, lang_dir, tcfg["directive"], sec, cfg)
        return (core, src, len(text)) if core else (None, "", 0)
    # deep tiers: reuse a stored full-page raw when we have one, else fetch the whole page.
    stored = H.load_raw_source(db, name)
    raw = str((stored or {}).get("text") or "")
    src = str((stored or {}).get("source") or "")
    if not raw:
        wiki = (source_ctx or {}).get("fandom_wiki")
        if wiki:
            raw = H._fandom_extract_full(wiki, name, H.CODEX_RAW_CAP)
            if raw:
                src = f"fandom:{wiki}"
        if not raw:                                       # no fandom page → shallow chain (wiki/anilist)
            raw, src = H.reference_lookup(name, source_ctx, sources, chars=CODEX_DEPTH["deep"]["src_chars"])
        if raw:
            H.save_raw_source(db, name, name, raw, src, turn)
    if not raw:
        return None, "", 0
    H._apply_reference(db, name, raw[:H.REF_CHARS], src)      # seed the play-time reference lane with the lead
    chunks = H._chunk_text(raw, CODEX_CHUNK_CHARS)
    core = _codex_distill_character(name, source_name, chunks[0], lang_dir,
                                    CODEX_DEPTH["deep"]["directive"], sec, cfg)
    if not core:                                          # found-gate failed → a genuine mis-fetch
        return None, "", 0
    for ch in chunks[1:1 + rounds]:
        if should_stop():
            break
        add = _codex_deepen_character(name, source_name, ch, core, lang_dir, sec, cfg)
        if add:
            core = _codex_merge_core(core, add)
            emit({"type": "codex", "phase": "cast_deepen", "name": name})
    return core, src, len(raw)

def run_codex_build(db: Path, source_name: str, cfg: dict, sec: dict,
                    opts: dict = None, emit=None, should_stop=None) -> dict:
    """The orchestrator. Researches `source_name` and writes cast + world canon into `db` via the
    real Build appliers, emitting progress events (SSE-shaped) and honouring a stop signal. Returns
    a coverage report. Bounded: caps characters attempted and refine rounds; every fetch is network-
    guarded so one failure never aborts the loop. Idempotent-friendly: apply_*_build dedup by
    name/text, so a re-run refines rather than duplicates."""
    opts = opts or {}
    emit = emit or (lambda ev: None)
    should_stop = should_stop or (lambda: False)
    source_name = (source_name or "").strip()
    turn = H.load_index(db).get("current_turn", 0)
    lang_dir = H._lang_directive(source_name)             # write canon in the player's language (G6)
    density = str(opts.get("density") or H.CODEX_CAST_DEFAULT).lower()
    try:
        count = int(opts.get("count") or 0)
    except (TypeError, ValueError):
        count = 0
    exhaustive = (density == "all")
    if exhaustive:
        # "all" = the full documented roster (model-ranked names + the wiki's character category),
        # bounded by an absolute safety cap; count caps it lower to control cost.
        target    = max(1, min(count if count > 0 else H.CODEX_ALL_MAX, H.CODEX_ALL_MAX))
        cap       = H.CODEX_ALL_MAX                               # attempts allowance (roster is pre-bounded)
        round_cap = 1                                          # roster is prebuilt — no incremental rounds
    else:
        target    = count if count > 0 else H.CODEX_CAST_TARGET.get(density, H.CODEX_CAST_TARGET[H.CODEX_CAST_DEFAULT])
        target    = max(1, min(target, H.CODEX_HARD_CAP))
        cap       = min(target + 8, H.CODEX_HARD_CAP)            # attempts ceiling ≥ target (room for misses)
        round_cap = max(1, int(opts.get("rounds") or 4))
    depth = str(opts.get("depth") or CODEX_DEPTH_DEFAULT).lower()   # this is the MAIN-tier depth; lesser tiers step down
    sources = (cfg or {}).get("reference_sources") or ["fandom", "anilist", "wikipedia"]
    must = [str(x).strip() for x in (opts.get("must_include") or []) if str(x).strip()]
    report = {"source": source_name, "cast": [], "misses": [], "world_topics": [],
              "world_facts": 0, "attempts": 0, "rounds": 0, "stopped": False, "coverage": {}}

    # 1. RESOLVE — reuse a cached source_ctx if present, else one tiny resolver pass; persist it so
    #    the play-time reference lane reuses the same handles.
    emit({"type": "codex", "phase": "resolve", "msg": source_name})
    ref = H.load_reference(db)
    source_ctx = ref.get("source_ctx") or H.resolve_source_ctx(source_name, sec, cfg)
    if source_ctx and not ref.get("source_ctx"):
        with H._ref_lock:
            r = H.load_reference(db); r["source_ctx"] = source_ctx
            save_json_atomic(H.reference_path(db), r)
    report["source_ctx"] = source_ctx or {}

    # 2. WORLD pass — fetch each world subject as a FULL page (stored as raw) and distill each on its
    #    own into the worldbook, so history/factions/power-system are grounded on complete articles
    #    rather than a shared truncated dump (deep research).
    if not should_stop():
        emit({"type": "codex", "phase": "world", "msg": "world"})
        facts = _codex_world_facts(db, source_name, source_ctx, sources, lang_dir, sec, cfg, turn)
        if facts:
            upserts = [{"name": f["name"], "fact": f["fact"], "category": f["category"],
                        "source": "ai", "action": "create"} for f in facts]
            H.apply_world_build(db, {"world_updates": {"upsert": upserts}}, turn)
            report["world_facts"] = len(facts)
            report["world_topics"] = sorted({f["category"] for f in facts})
            for f in facts:
                emit({"type": "codex", "phase": "world_fact",
                      "category": f["category"], "name": f["name"]})

    # 3. CAST — bounded refine loop: discover ranked names → ground each by fetch → distill → apply,
    #    seeding must-include first, refilling from discovery when short, until target/cap/stop.
    emit({"type": "codex", "phase": "cast_start", "target": target})
    tried = set()               # lowercased names already attempted (fetch tried)
    tried_names = []            # display-case, fed back to discovery as `have`
    pending = [(m, "main") for m in must]        # must-include jump the queue, treated as main cast
    if exhaustive:
        # Build the whole plan up front: model-ranked names (main/supporting) + the wiki's full character
        # category (background long-tail). No incremental discovery — the roster IS the plan.
        ranked = [(n, t) for (n, t) in _codex_discover_cast(source_name, must, H.CODEX_ALL_RANK_ASK,
                                                            sec, cfg, exhaustive=True) if n.lower() not in tried]
        roster, enumerated = _codex_full_roster(source_ctx, pending + ranked, cap=target)
        pending = [(n, t) for (n, t) in roster if n.lower() not in tried]
        emit({"type": "codex", "phase": "cast_roster", "total": len(pending), "enumerated": enumerated})
    while (not should_stop() and report["attempts"] < cap
           and len(report["cast"]) < target and report["rounds"] <= round_cap):
        if not pending:
            report["rounds"] += 1
            if exhaustive or report["rounds"] > round_cap:
                break                                    # exhaustive: roster consumed → done
            need = (target - len(report["cast"])) + 3    # small buffer for expected misses
            pending = [(n, t) for (n, t) in _codex_discover_cast(
                           source_name, tried_names + must, need, sec, cfg, exhaustive=exhaustive)
                       if n.lower() not in tried]
            if not pending:                              # discovery exhausted → stop refining
                break
        name, tier = pending.pop(0)
        if name.lower() in tried:
            continue
        tried.add(name.lower()); tried_names.append(name); report["attempts"] += 1
        # Deep tiers (main/supporting) pull the FULL page + deepen; background stays lead-only. The
        # helper stores the raw so a later "deepen existing" re-distills without re-fetching.
        core, src, _rawlen = H._codex_research_character(
            db, name, tier, depth, source_name, source_ctx, sources, lang_dir, sec, cfg,
            turn, should_stop=should_stop, emit=emit)
        if not core:
            report["misses"].append(name)
            emit({"type": "codex", "phase": "cast_miss", "name": name})
            continue
        H.apply_char_build(db, {"character_updates": {"upsert": [
            {"name": name, "source": "ai", "status": "established", "core": core}]}}, turn)
        report["cast"].append(name)
        emit({"type": "codex", "phase": "cast", "name": name, "tier": tier,
              "done": len(report["cast"]), "target": target})
    report["stopped"] = bool(should_stop())

    # 3c. RELATIONSHIPS — map the canonical bonds AMONG the built cast (team/rival/family/mentor…) so the
    #     world reads as a connected web, not a bag of isolated profiles. One bounded pass; persisted via
    #     apply_char_build's relationships[] (both endpoints must resolve to a built character).
    if not should_stop() and opts.get("relations", True) and len(report["cast"]) >= 2:
        emit({"type": "codex", "phase": "relations"})
        rels = _codex_distill_relations(source_name, H.char_build_context(db)[:H.CODEX_REL_CAST_CAP],
                                        lang_dir, sec, cfg)
        led = H.apply_char_build(db, {"relationships": rels}, turn) if rels else {"rel": []}
        report["relations"] = len(led.get("rel", []))
        for edge in led.get("rel", []):
            emit({"type": "codex", "phase": "relation", "edge": edge})

    # 3b. TIMELINE — infer the source's story spine (M3): write World/07_Timeline.json, materialize
    #     PAST events into the worldbook, and record the counts (future events become the in-game
    #     countdown when play begins — seeded by seed_timeline_events, not here, so a reset-play that
    #     wipes play state still restarts the story cleanly from the kept spine).
    if not should_stop() and opts.get("timeline", True):
        emit({"type": "codex", "phase": "timeline", "msg": "timeline"})
        tl = run_codex_timeline(db, source_name, source_ctx, cfg, sec, opts, lang_dir, turn, emit)
        report["timeline_events"] = tl.get("count", 0)
        report["timeline_past"]   = tl.get("past", 0)
        report["timeline_future"] = tl.get("future", 0)

    # 4. EVALUATE — deterministic coverage (checklist vs ceiling), never an LLM self-judgment.
    covered = set(report["world_topics"]) & CODEX_WORLD_CORE
    report["coverage"] = {
        "cast": len(report["cast"]), "cast_target": target,
        "cast_met": len(report["cast"]) >= target,
        "density": density, "depth": depth,
        "world_facts": report["world_facts"],
        "world_topics_covered": sorted(covered),
        "world_met": len(covered) >= 3,
        "timeline_events": report.get("timeline_events", 0),
        "timeline_future": report.get("timeline_future", 0),
        "misses": len(report["misses"]),
    }
    emit({"type": "codex", "phase": "done", "coverage": report["coverage"]})
    return report

CODEX_DEEPEN_EXISTING_DEFAULT = 20   # how many shallow characters one "deepen existing" run processes

def run_codex_deepen_existing(db: Path, cfg: dict, sec: dict, opts: dict = None,
                              emit=None, should_stop=None) -> dict:
    """Deepen an EXISTING campaign's cast in place (Phase 5): re-research the shallowest AI-built
    characters that were never deep-fetched — reusing the full-page raw store — so a campaign built with
    the old lead-only pipeline gains depth WITHOUT a full rebuild. A character that already has a stored
    raw is considered deep and skipped, so repeated runs are progressive + idempotent and never re-fetch.
    Bounded by `count` (shallowest core first). Author-authored (non-ai) NPCs are never touched."""
    opts = opts or {}; emit = emit or (lambda ev: None); should_stop = should_stop or (lambda: False)
    turn = H.load_index(db).get("current_turn", 0)
    try:
        count = int(opts.get("count") or 0)
    except (TypeError, ValueError):
        count = 0
    count = count if count > 0 else CODEX_DEEPEN_EXISTING_DEFAULT
    ref  = H.load_reference(db)
    meta = H.load_campaign_meta(db)
    source_name = (meta.get("source") or (ref.get("source_ctx") or {}).get("name") or "").strip()
    source_ctx  = ref.get("source_ctx") or (H.resolve_source_ctx(source_name, sec, cfg) if source_name else {}) or {}
    lang_dir = H._lang_directive(source_name or "")
    sources  = (cfg or {}).get("reference_sources") or ["fandom", "anilist", "wikipedia"]
    report = {"deepened": [], "skipped": 0, "misses": [], "source": source_name, "stopped": False}
    # candidates = AI-built NPCs with no stored raw yet (never deep-fetched), shallowest core first.
    cands = []
    for n in H._load_npcs(db):
        if str(n.get("source")) != "ai":
            continue
        name = (n.get("name") or n.get("npc_id") or "").strip()
        if not name:
            continue
        if H.raw_source_path(db, name).exists():            # already deep-researched → skip
            report["skipped"] += 1
            continue
        cands.append((len(json.dumps(n.get("core") or {}, ensure_ascii=False)), name))
    cands.sort(key=lambda x: x[0])                         # shallowest (smallest core) first
    batch = [nm for _sz, nm in cands[:count]]
    emit({"type": "codex", "phase": "deepen_start", "target": len(batch), "candidates": len(cands),
          "skipped": report["skipped"]})
    for name in batch:
        if should_stop():
            break
        core, _src, _raw = H._codex_research_character(db, name, "main", "deep", source_name, source_ctx,
                                                     sources, lang_dir, sec, cfg, turn,
                                                     should_stop=should_stop, emit=emit)
        if not core:
            report["misses"].append(name)
            emit({"type": "codex", "phase": "deepen_miss", "name": name})
            continue
        H.apply_char_build(db, {"character_updates": {"upsert": [
            {"name": name, "source": "ai", "status": "established", "core": core}]}}, turn)
        report["deepened"].append(name)
        emit({"type": "codex", "phase": "deepen", "name": name,
              "done": len(report["deepened"]), "target": len(batch)})
    report["stopped"] = bool(should_stop())
    report["remaining"] = max(0, len(cands) - len(batch))
    emit({"type": "codex", "phase": "deepen_done", "deepened": len(report["deepened"]),
          "skipped": report["skipped"], "misses": len(report["misses"]), "remaining": report["remaining"]})
    return report


# ─── Timeline pipeline (M3): source story spine → in-game countdown ────────────
# The heart of fanfic mode: infer the source work's major events, place them on the in-game
# calendar, and split them at the player's entry point — events BEFORE entry are materialized as
# history/worldbook canon; events AFTER entry become a countdown that ticks as story-time passes
# (reusing the existing event-countdown engine: due_day / active_events). The full spine is stored
# in World/07_Timeline.json (author canon, kept by reset-play) and drives the Showrunner (M4); the
# live countdown is play state (seeded at play-begin, wiped by reset-play → restarts the story).
# Spoiler discipline: a seeded future event carries only its NON-SPOILER title; the outcome stays
# in the spine, never surfaced early.
CODEX_TIMELINE_MAX = 14        # max major beats to keep (granularity — turning points only)
CODEX_TL_SPACING = {"small": 2, "medium": 4, "large": 7}   # in-game days of buildup before a beat
CODEX_TL_START_GAP = 3         # days from game start to the first future beat

def _codex_fetch_timeline_text(source_name: str, source_ctx: dict, sources,
                               db: Path = None, turn: int = 0) -> str:
    """Plot/history source text for timeline inference: a Wikipedia overview plus the source's Fandom
    Plot/History/Story pages, fetched as FULL pages (stored as raw) so the architect sees complete arcs
    — not a lead snippet that stops at arc one. Reuses a stored raw when present. Network-guarded."""
    parts = []
    try:
        t = H.wiki_lookup(source_name, chars=4000)
        if t:
            parts.append(f"[OVERVIEW]\n{t}")
    except Exception as _e:
        _swallow("codex.tl.wiki", _e)
    wiki = (source_ctx or {}).get("fandom_wiki")
    if wiki:
        for q in ("Plot", "History", "Story", f"History of {source_name}"):
            key = f"timeline::{q}"
            stored = H.load_raw_source(db, key) if db is not None else {}
            t = str((stored or {}).get("text") or "")
            if not t:
                try:
                    t = H._fandom_extract_full(wiki, q, H.CODEX_RAW_CAP)
                except Exception as _e:
                    _swallow("codex.tl.fandom", _e); t = ""
                if t and db is not None:
                    H.save_raw_source(db, key, q, t, f"fandom:{wiki}", turn)
            if t:
                parts.append(f"[{q.upper()}]\n{t}")
            if sum(len(p) for p in parts) >= CODEX_TL_TEXT_CAP:
                break
    return "\n\n".join(parts)[:CODEX_TL_TEXT_CAP]

def _codex_distill_timeline(source_name: str, source_text: str, entry_point: str,
                            lang_dir: str, sec: dict, cfg: dict) -> list:
    """Timeline Architect: infer the source's major events in chronological order, each tagged with
    impact/phase/cast and a non-spoiler title + private summary. Returns [] with no source text."""
    if not (source_text or "").strip():
        return []
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "Timeline.txt"),
                      {"source": source_name, "language_directive": lang_dir,
                       "entry_point": entry_point or "", "max_events": CODEX_TIMELINE_MAX,
                       "source_text": source_text[:CODEX_TL_TEXT_CAP]},
                      sec, cfg, "codex.timeline", timeout=150)
    events = []
    if isinstance(out, dict):
        for e in (out.get("events") or []):
            if isinstance(e, dict) and (e.get("title") or "").strip():
                imp = (e.get("impact") or "medium").strip().lower()
                events.append({
                    "title":   e["title"].strip(),
                    "summary": (e.get("summary") or "").strip(),
                    "impact":  imp if imp in CODEX_TL_SPACING else "medium",
                    "cast":    [str(c).strip() for c in (e.get("cast") or []) if str(c).strip()],
                    "phase":   "past" if (e.get("phase") or "future").strip().lower() == "past" else "future",
                })
    return events[:CODEX_TIMELINE_MAX]

def _codex_distill_relations(source_name: str, cast: list, lang_dir: str, sec: dict, cfg: dict) -> list:
    """Relationship Mapper: given the built cast (name + role), return the canonical relationships AMONG
    them (team/rival/family/mentor/enemy…) grounded in the source. Only pairs where BOTH are in the
    given cast; never invents a person or a bond. Returns [{from,to,type,note,source,status}] ready for
    apply_char_build (which resolves both endpoints and drops any pair whose characters don't exist)."""
    roster = [{"name": c.get("name", ""), "role": c.get("descriptor", "")} for c in (cast or []) if c.get("name")]
    if len(roster) < 2:
        return []
    out = H._codex_chat(read_prompt(H.PROMPTS / "Codex" / "Relations.txt"),
                      {"source": source_name, "language_directive": lang_dir, "cast": roster},
                      sec, cfg, "codex.relations", timeout=120)
    names = {c["name"].strip().lower() for c in roster}
    rels = []
    if isinstance(out, dict):
        for r in (out.get("relationships") or []):
            if not isinstance(r, dict):
                continue
            frm, to = str(r.get("from") or "").strip(), str(r.get("to") or "").strip()
            if not frm or not to or frm.lower() == to.lower():
                continue
            if frm.lower() not in names or to.lower() not in names:   # both endpoints must be real cast
                continue
            rels.append({"from": frm, "to": to, "type": str(r.get("type") or "").strip(),
                         "note": str(r.get("note") or "").strip(), "source": "ai", "status": "established"})
    return rels

def _normalize_timeline(events: list) -> list:
    """Place events on the in-game calendar: assign ids + due_day. The player's 'now' is game_day 0
    (the entry point), so PAST events are history (no due_day, status 'past') and FUTURE events get a
    due_day via cumulative impact-based spacing (bigger beats take more buildup) — compressing a
    canon that may span years into a scale the player actually reaches, not a 700-day countdown."""
    running = CODEX_TL_START_GAP
    out = []
    for i, e in enumerate(events, 1):
        ev = {"id": f"t{i}", "title": e["title"], "summary": e["summary"],
              "impact": e["impact"], "cast": e["cast"], "when": "pre" if e["phase"] == "past" else None}
        if e["phase"] == "past":
            ev["status"] = "past"
        else:
            ev["due_day"] = running
            ev["when"] = f"day:{running}"
            ev["status"] = "scheduled"
            running += CODEX_TL_SPACING.get(e["impact"], 4)
        out.append(ev)
    return out

def run_codex_timeline(db: Path, source_name: str, source_ctx: dict, cfg: dict, sec: dict,
                       opts: dict, lang_dir: str, turn: int, emit) -> dict:
    """Timeline pass: fetch plot/history → infer events → normalize onto the calendar → write the
    spine (World/07_Timeline.json) → materialize PAST events into the worldbook as history. Returns
    {count, past, future}. The FUTURE countdown is seeded separately at play-begin."""
    entry_label = (opts.get("entry_point") or "").strip()
    ttext  = _codex_fetch_timeline_text(source_name, source_ctx, sources=None, db=db, turn=turn)
    raw    = _codex_distill_timeline(source_name, ttext, entry_label, lang_dir, sec, cfg)
    events = _normalize_timeline(raw)
    if not events:
        return {"count": 0, "past": 0, "future": 0}

    tl = H.load_timeline(db)
    tl.update({"source": source_name,
               "sources": [source_name],
               "origin": "codex",                       # researched source spine — not an author schedule
               "entry_point": {"label": entry_label or "beginning", "game_day": 0},
               "story_mode": "follow_canon",
               "events": events})
    H.save_timeline(db, tl)

    past   = [e for e in events if e.get("status") == "past"]
    future = [e for e in events if e.get("status") == "scheduled"]
    # materialize PAST events into the worldbook as grounded history canon
    if past:
        H.apply_world_build(db, {"world_updates": {"upsert": [
            {"name": e["title"], "fact": e["summary"] or e["title"], "category": "history",
             "source": "ai", "action": "create"} for e in past if (e.get("summary") or e.get("title"))]}}, turn)
    for e in events:
        emit({"type": "codex", "phase": "timeline_event",
              "title": e["title"], "impact": e["impact"], "status": e["status"]})
    return {"count": len(events), "past": len(past), "future": len(future)}
