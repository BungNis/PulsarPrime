"""Reference lookup: Wikipedia / Fandom / AniList for fan-fiction worlds

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import html as _htmlmod
import re
import requests as http
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ─── Wikipedia grounding (always on — automatic real/historical grounding) ────

_WIKI_UA = {"User-Agent": "EchoProtocolV8/1.0 (interactive fiction engine)"}

# ════════════════════════════════════════════════════════════════════════════
#  §3 · EXTERNAL REFERENCE LOOKUP — Wikipedia / Fandom / AniList
#       ค้นข้อมูลจากเว็บนอก สำหรับโหมดแฟนฟิค
# ════════════════════════════════════════════════════════════════════════════
def wiki_lookup(query: str, langs=("th", "en"), chars: int = 1500) -> str:
    """Fetch a Wikipedia intro extract for grounding a real/historical world. Network-guarded — returns '' on any failure (never breaks the turn)."""
    if not query:
        return ""
    for lang in langs:
        try:
            r = http.get(f"https://{lang}.wikipedia.org/w/api.php", params={
                "action": "query", "format": "json", "prop": "extracts",
                "exintro": 1, "explaintext": 1,
                "generator": "search", "gsrsearch": query, "gsrlimit": 1,
            }, headers=_WIKI_UA, timeout=8)
            r.raise_for_status()
            for p in (r.json().get("query", {}).get("pages", {}) or {}).values():
                ex = (p.get("extract") or "").strip()
                if ex:
                    return ex[:chars]
        except Exception:
            continue
    return ""

# ─── Reference grounding for fan/derivative worlds (always on — auto lookup) ──
# Wikipedia alone is thin for fiction (anime/manga/game/novel/comic). A fan world
# names a source universe (fanfic_source); the engine resolves it to a Fandom wiki
# (community lore, same MediaWiki API as Wikipedia) + an AniList handle, then looks
# up named entities (characters/places/items) against those sources during play —
# Fandom → AniList → Wikipedia, first non-empty wins. Every adapter is network-
# guarded and returns "" on any failure, so a turn is never broken by a lookup.
REF_CHARS    = 1500    # cap per cached reference extract
REF_TIMEOUT  = 8       # network guard for a single reference HTTP call
CODEX_RAW_CAP = 30000  # full-page raw fetch ceiling for deep research (all sections, stored for re-distill)
REF_LOOKUP_CATS = {"person", "place", "item", "creature", "group", "event"}  # worth a lookup (skip topic/emotion)

def reference_enabled(cfg: dict) -> bool:
    """Is this campaign allowed to ground its entities against the web? DEFAULT NO.
    Read by BOTH halves of the lane — the background fetcher (enqueue_ref_lookup) and the prompt
    block (format_reference) — so switching it off is a real revert AND silent: nothing new is
    fetched, and whatever a previous run already cached stops reaching the model on the very next
    turn. Gating only the fetcher would leave a campaign that already holds 116 wrong entries
    still being told to honour them, which is not what 'off' means."""
    return bool((cfg or {}).get("reference_lookup", False))

def _strip_fandom_html(html_text: str, chars: int) -> str:
    """Pull readable lead prose out of parsed Fandom HTML: keep only <p> paragraphs
    (skips the infobox <aside>/tables and navigation), strip inner tags, unescape
    entities, drop sub-30-char fragments (captions/empties)."""
    paras = []
    for p in re.findall(r"<p\b[^>]*>(.*?)</p>", html_text or "", flags=re.S | re.I):
        p = re.sub(r"<[^>]+>", "", p)
        p = _htmlmod.unescape(p)
        p = re.sub(r"\[\d+\]", "", p)                  # drop [2]-style citation markers
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) >= 30:
            paras.append(p)
    return "\n".join(paras)[:chars]

def _fandom_parse_intro(api_base: str, title: str, chars: int) -> str:
    """Render a page to HTML and extract its lead prose. Fandom wikis lack the
    TextExtracts extension, so prop=extracts doesn't work there — action=parse is the
    portable path. Tries the lead section first (cleanest); if a heavy infobox leaves
    section 0 with no prose (common on item/jutsu pages), falls back to the full page's
    first paragraphs. Follows redirects; '' on a missing page or any error."""
    if not title:
        return ""
    for params in ({"action": "parse", "page": title, "prop": "text",
                    "section": 0, "format": "json", "redirects": 1},
                   {"action": "parse", "page": title, "prop": "text",
                    "format": "json", "redirects": 1}):       # full page fallback
        r = http.get(api_base, params=params, headers=_WIKI_UA, timeout=REF_TIMEOUT)
        r.raise_for_status()
        j = r.json()
        if "error" in j:
            return ""
        txt = _strip_fandom_html((j.get("parse", {}).get("text", {}) or {}).get("*", ""), chars)
        if txt:
            return txt
    return ""

def _fandom_extract(wiki: str, query: str, chars: int = REF_CHARS) -> str:
    """Community-wiki lore for a franchise, e.g. wiki='naruto' → naruto.fandom.com.
    Direct page title first (nails exact entity names, sidestepping search-rank quirks);
    falls back to search → best hit (exact title, else largest article) → lead prose."""
    wiki = (wiki or "").strip().lower()
    if not wiki or not query:
        return ""
    base = f"https://{wiki}.fandom.com/api.php"
    try:
        txt = _fandom_parse_intro(base, query, chars)        # 1) direct page by name
        if txt:
            return txt
        r = http.get(base, params={"action": "query", "format": "json", "list": "search",
                                   "srsearch": query, "srlimit": 5},
                     headers=_WIKI_UA, timeout=REF_TIMEOUT)   # 2) search fallback
        r.raise_for_status()
        hits = (r.json().get("query", {}) or {}).get("search", []) or []
        if not hits:
            return ""
        ql = query.lower()
        exact = [h for h in hits if (h.get("title") or "").lower() == ql]
        pick = exact[0] if exact else max(hits, key=lambda h: h.get("size", 0))
        return _fandom_parse_intro(base, pick.get("title", ""), chars)
    except Exception:
        return ""

# ─── Deep research fetch (full-page raw) ─────────────────────────────────────
# The shallow lookups above take only a page's LEAD prose (one paragraph). For deep character/world
# research we want the WHOLE page — Appearance, Personality, History (per arc), Abilities, Relationships,
# Trivia — so the distiller has real material to fill a rich profile instead of paraphrasing the intro.
# These pull the full parsed page as readable plaintext, with section headings kept as '== Heading =='
# markers so the deepen loop can chunk on section boundaries.
_FULL_SKIP_HEADINGS = {"contents", "references", "external links", "site navigation",
                       "navigation", "see also", "notes"}

def _strip_fandom_full(html_text: str, cap: int) -> str:
    """Full readable page text: section headings (h2/h3) kept as '== Heading ==' markers plus their
    paragraph prose, in document order — so the distiller sees every section, not just the lead. Only
    <p> and <h2/3> are taken (skips infobox <aside>/tables and nav); noise sections dropped; capped."""
    if not html_text:
        return ""
    out, used, skipping, pending_h = [], 0, False, None
    tag_re = re.compile(r"<(h[23])\b[^>]*>(.*?)</\1>|<p\b[^>]*>(.*?)</p>", re.S | re.I)
    for m in tag_re.finditer(html_text):
        if m.group(1):                                   # a section heading
            h = re.sub(r"<[^>]+>", "", m.group(2))
            h = re.sub(r"\[\s*edit\s*\]", "", h, flags=re.I)         # drop the [edit] section-link remnant
            h = _htmlmod.unescape(re.sub(r"\s+", " ", h)).strip().rstrip("[]").strip()
            skipping = (not h) or h.lower() in _FULL_SKIP_HEADINGS   # skip this section's prose too
            # Defer the heading until a real paragraph follows — infobox field labels (Kanji Name, Age,
            # Blood Type…) are <h3>s with no prose, and dropping the empty ones keeps the raw clean.
            pending_h = None if skipping else f"\n== {h} =="
            continue
        if skipping:                                     # a paragraph in a dropped noise section
            continue
        p = re.sub(r"<[^>]+>", "", m.group(3))
        p = _htmlmod.unescape(p)
        p = re.sub(r"\[\d+\]", "", p)                    # drop [2]-style citation markers
        p = re.sub(r"\s+", " ", p).strip()
        if len(p) < 30:
            continue
        if pending_h is not None:                        # emit the heading now that it has content
            if used + len(pending_h) > cap and out:
                break
            out.append(pending_h); used += len(pending_h) + 1; pending_h = None
        if used + len(p) > cap and out:
            break
        out.append(p); used += len(p) + 1
    return "\n".join(out).strip()

def _fandom_parse_full(api_base: str, title: str, cap: int = CODEX_RAW_CAP) -> str:
    """Render the FULL page (all sections) to readable plaintext — the deep-research fetch. Follows
    redirects; '' on a missing page or any error (network-guarded so it never breaks a build)."""
    if not title:
        return ""
    try:
        r = http.get(api_base, params={"action": "parse", "page": title, "prop": "text",
                                       "format": "json", "redirects": 1},
                     headers=_WIKI_UA, timeout=REF_TIMEOUT)
        r.raise_for_status()
        j = r.json()
        if "error" in j:
            return ""
        return _strip_fandom_full((j.get("parse", {}).get("text", {}) or {}).get("*", ""), cap)
    except Exception as _e:
        _swallow("codex.parse_full", _e)
        return ""

def _fandom_extract_full(wiki: str, query: str, cap: int = CODEX_RAW_CAP) -> str:
    """Full-page community-wiki text for an entity (deep research). Same direct-title-then-search
    resolution as _fandom_extract, but pulls the WHOLE page rather than just the lead."""
    wiki = (wiki or "").strip().lower()
    if not wiki or not query:
        return ""
    base = f"https://{wiki}.fandom.com/api.php"
    try:
        txt = _fandom_parse_full(base, query, cap)           # direct page by name
        if txt:
            return txt
        r = http.get(base, params={"action": "query", "format": "json", "list": "search",
                                   "srsearch": query, "srlimit": 5},
                     headers=_WIKI_UA, timeout=REF_TIMEOUT)   # search fallback
        r.raise_for_status()
        hits = (r.json().get("query", {}) or {}).get("search", []) or []
        if not hits:
            return ""
        ql = query.lower()
        exact = [h for h in hits if (h.get("title") or "").lower() == ql]
        pick = exact[0] if exact else max(hits, key=lambda h: h.get("size", 0))
        return _fandom_parse_full(base, pick.get("title", ""), cap)
    except Exception as _e:
        _swallow("codex.extract_full", _e)
        return ""

_ANILIST_Q = ("query($s:String){Character(search:$s){name{full} description(asHtml:false)}}")

def _anilist_extract(query: str, source_ctx: dict, chars: int = REF_CHARS) -> str:
    """Character bio from AniList's keyless GraphQL API (good for anime/manga roles)."""
    if not query:
        return ""
    try:
        r = http.post("https://graphql.anilist.co",
                      json={"query": _ANILIST_Q, "variables": {"s": query}},
                      headers={"Accept": "application/json"}, timeout=REF_TIMEOUT)
        r.raise_for_status()
        ch = ((r.json().get("data") or {}).get("Character") or {})
        desc = (ch.get("description") or "").strip()
        if desc:
            nm = (ch.get("name") or {}).get("full") or query
            return f"{nm}: {desc}"[:chars]
    except Exception:
        return ""
    return ""

def reference_lookup(query: str, source_ctx: dict, sources, chars: int = REF_CHARS) -> tuple:
    """Look up one entity across the configured sources, in order; return (extract, src)
    for the first non-empty hit, else ("", ""). Pure fallback chain — never raises."""
    source_ctx = source_ctx or {}
    for src in (sources or ["fandom", "anilist", "wikipedia"]):
        try:
            if src == "fandom" and source_ctx.get("fandom_wiki"):
                ex = H._fandom_extract(source_ctx["fandom_wiki"], query, chars)
                tag = f"fandom:{source_ctx['fandom_wiki']}"
            elif src == "anilist":
                ex = _anilist_extract(query, source_ctx, chars); tag = "anilist"
            elif src == "wikipedia":
                ex = H.wiki_lookup(query, chars=chars); tag = "wikipedia"
            else:
                continue
            if ex:
                return ex, tag
        except Exception:
            continue
    return "", ""

def reference_path(db: Path) -> Path:
    return db / "World" / "06_Reference.json"

def load_reference(db: Path) -> dict:
    ref = H.load_json(reference_path(db))
    if not isinstance(ref, dict):
        ref = {}
    ref.setdefault("source_ctx", {})
    ref.setdefault("entries", {})
    return ref

def format_reference(db: Path, concepts, budget_chars: int = 1500, cfg: dict = None) -> str:
    """Compact reference block for the entities active this turn — cached source-lore
    keyed by concept (the entity name). Newest-fetched first, budget-capped. Empty when
    nothing is cached, so it's a no-op until the background lookups have populated.

    `cfg` is not optional in practice: with the web-lookup switch off this returns "" no matter
    what is on disk. That is deliberate and is what makes the switch a true revert — a campaign
    that already accumulated wrong entries under the old always-on behaviour must stop being told
    to honour them the moment it is switched off, without waiting for anyone to clean the file."""
    if not concepts or not reference_enabled(cfg):
        return ""
    ref = H.load_reference(db)
    entries = ref.get("entries") or {}
    if not entries:
        return ""
    want = {str(c).strip().lower() for c in concepts if str(c).strip()}
    picked = [(k, e) for k, e in entries.items()
              if isinstance(e, dict) and e.get("text") and k.lower() in want]
    picked.sort(key=lambda kv: kv[1].get("fetched_at", ""), reverse=True)
    lines, used = [], 0
    for k, e in picked:
        row = f"[{k}] {e.get('text','').strip()}"
        if used + len(row) > budget_chars and lines:
            break
        lines.append(row); used += len(row) + 1
    return ("[REFERENCE — source-canon facts; honour them, do not contradict]\n"
            + "\n".join(lines)) if lines else ""
