"""Timeline file, recall index, semantic rerank

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import json
import math
import re
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
# ─── Fanfic timeline (M0 data contract) ──────────────────────────────────────
# The story spine of a fanfic universe: the source work's events, inferred onto the in-game
# calendar. Kept as its OWN file under World/ (author canon, NOT play state) so a "reset play"
# preserves the researched spine — reset-play wipes the PROGRESS (which events fired/diverged,
# tracked separately in active_events/archived_events under Index/Events) but never the spine
# itself, so a reset restarts the story from its beginning without re-researching. Because it
# lives under World/, it is already covered by CANON_LAYERS / Play_Baseline (see reset-play).
# M0 lays only the file contract + IO; the events[] are filled by the timeline pipeline (M3).
# ════════════════════════════════════════════════════════════════════════════
#  §4 · TIMELINE FILE + recent history reader
#       ไฟล์ไทม์ไลน์ + ตัวอ่านประวัติล่าสุด
# ════════════════════════════════════════════════════════════════════════════
def timeline_path(db: Path) -> Path:
    return db / "World" / "07_Timeline.json"

def load_timeline(db: Path, index: dict | None = None) -> dict:
    """Read the spine. `index` is only ever an optimisation — a caller that already holds the index
    passes it to save a small file read; everyone else gets it loaded here.

    🔑 Every read normalises (see normalize_spine_days): a dated beat's `due_day` is DERIVED from its
    `when_date`, so a stored number that disagrees can never reach a reader. Doing it here rather
    than at each of the ~20 call sites is the whole point — the drift that shipped in
    `Spider Man But-` got in through a path that had no reason to suspect the field, and a rule
    enforced at one door needs no reader to remember it. Saves converge the disk copy on the next
    write; nothing is written from a read."""
    tl = H.load_json(timeline_path(db))
    if not isinstance(tl, dict):
        tl = {}
    tl.setdefault("source", "")
    tl.setdefault("sources", [])                        # reserved for crossover (multiple works)
    tl.setdefault("entry_point", {"label": "", "game_day": 0})
    tl.setdefault("story_mode", "follow_canon")         # A1: no-spoiler default (what_if is future)
    # WHERE the spine came from: "codex" = researched from an existing work (fanfic), "author" = read
    # out of the author's own build notes (OC). The two are read the same way downstream but must never
    # overwrite each other, and the Showrunner is told which it is looking at (a source spine is canon
    # to follow; an author schedule is the author's own plan). "" = pre-2026-08-10 file, which could
    # only have been written by the Codex pass.
    tl.setdefault("origin", "codex" if str(tl.get("source") or "").strip() else "")
    tl.setdefault("events", [])
    H.normalize_spine_days(tl, H.load_index(db) if index is None else index)
    return tl

def save_timeline(db: Path, tl: dict, index: dict | None = None) -> None:
    """Write the spine, with the same derive rule applied on the way out — so the disk copy converges
    instead of keeping a contradiction alive for the next process to read."""
    H.normalize_spine_days(tl, H.load_index(db) if index is None else index)
    H.save_json(timeline_path(db), tl)


def get_recent_history(index: dict, n: int = 5) -> str:
    hist = index.get("history", [])[-n:]
    if not hist:
        return "No prior events."
    return " | ".join(f"T{h['turn']}:{h['summary']}" for h in hist)

# ─── Recall: relevance retrieval over the permanent archive ──────────────────
# Data is permanent on disk; the working context is a ~50% budget window. Instead
# of filling that window purely by recency, reserve part for the most RELEVANT
# older turns (lexical TF-IDF over the per-turn archive) so distant facts can
# return on demand without overflowing context. Pure-Python, no extra deps.

_STOP = set(("the a an of to and or is are was were be been in on at it this that "
             "i you he she we they my your his her its our their").split())
_ASCII_RE = re.compile(r"[a-z0-9]{2,}")
_THAI_RE  = re.compile(r"[฀-๿]+")

def _tokenize(text: str) -> list:
    """ASCII word tokens + Thai character trigrams. Thai (and other space-less
    scripts) don't delimit words with spaces, so whole-run tokens never overlap;
    overlapping trigrams give meaningful lexical similarity instead."""
    if not text:
        return []
    out = [t for t in _ASCII_RE.findall(text.lower()) if t not in _STOP]
    for run in _THAI_RE.findall(text):
        if len(run) <= 3:
            out.append(run)
        else:
            out.extend(run[i:i + 3] for i in range(len(run) - 2))
    return out

# ════════════════════════════════════════════════════════════════════════════
#  §5 · SEMANTIC RECALL LANE — vector + lexical, fused and re-ranked
#       เลนค้นความจำ: เวกเตอร์ + คำตรง แล้วให้ Auditor จัดอันดับใหม่
# ════════════════════════════════════════════════════════════════════════════
# A second retrieval lane over the SAME raw turn text (no translation — Thai or
# any language is embedded verbatim). Embeddings capture meaning, so a paraphrase
# can recall the right turn even with zero shared keywords. It is FUSED with the
# lexical lane above via RRF, so it can only ADD recall, never subtract: with no
# fastembed installed get_embedder() returns None and behaviour is byte-identical
# to the old lexical-only recall. Runs fully offline after the first model load
# (no network at query time → matches the engine's local/privacy posture).
EMBED_MODEL_DEFAULT = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
RRF_C   = 60        # reciprocal-rank-fusion constant (standard); damps deep ranks
SEM_CAP = 60        # max turns taken from the semantic lane per query (bounds work)
SEM_FLOOR_DEFAULT = 0.30   # min cosine to vote in the semantic lane; see semantic_floor_for()
                           # for the calibration this came from. cfg['semantic_floor']=0 → off.
RERANK_CAP     = 8   # baseline candidates handed to the Phase-2.5 re-ranker (bounds prompt + latency)
RERANK_CAP_MAX = 20  # hard ceiling: this call sits on the player's critical path (~1s), and a
                     # longer candidate list costs both latency and re-ranking quality
RERANK_SNIP    = 500 # chars per candidate snippet shown to the re-ranker
RERANK_TIMEOUT = 20  # one-shot transport guard for the on-critical-path re-rank call

def _rerank_cap_for(k: int) -> int:
    """Candidates to re-rank when the block will ship `k` of them.

    A cap below k was silently worse than no re-ranker at all for the overflow: with k=10 and a
    cap of 8, slots 9 and 10 were filled by turns the model never even saw. So the cap always
    covers k, plus a couple of extra candidates to actually choose from, up to a hard ceiling."""
    return max(RERANK_CAP, min(RERANK_CAP_MAX, int(k or 0) + 2))

_embedder_cache: dict = {}

def get_embedder(model: str = EMBED_MODEL_DEFAULT):
    """fastembed TextEmbedding (multilingual, local ONNX). Returns (model_obj, name)
    or None when fastembed isn't installed → callers fall back to lexical-only."""
    if model not in _embedder_cache:
        try:
            from fastembed import TextEmbedding
            _embedder_cache[model] = (TextEmbedding(model_name=model), model)
        except Exception:
            _embedder_cache[model] = None
    return _embedder_cache[model]

def _embed_one(emb, text: str):
    te, _ = emb
    return list(map(float, next(iter(te.embed([text])))))

def _cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na  = math.sqrt(sum(x * x for x in a)); nb = math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0

def _resolve_embedder(cfg):
    """Embedder when semantic recall is on (default) AND fastembed is importable,
    else None (lexical-only). Toggle via cfg['semantic_recall'] / cfg['embed_model']."""
    cfg = cfg or {}
    if not cfg.get("semantic_recall", True):
        return None
    return get_embedder(cfg.get("embed_model", EMBED_MODEL_DEFAULT))

def recall_vectors_path(db: Path) -> Path:
    return db / "Index" / "Recall_Vectors.json"

def recall_embed_text(player_input: str, narrator_out: str) -> str:
    """Exact raw (untranslated) text embedded per turn. Kept identical between the
    live indexer and the backfill script so vectors stay mutually comparable."""
    return ((player_input or "") + "\n" + (narrator_out or "")).strip()

def store_recall_vector(db: Path, turn: int, text: str, emb) -> None:
    """Embed one turn's raw text into the sidecar. Resets the file when the model
    changed (vectors aren't comparable across models). Never raises — a failed
    embed must not break a turn commit."""
    if emb is None or not text:
        return
    _, model = emb
    p = recall_vectors_path(db)
    data = H.load_json(p) or {}
    if data.get("model") != model:
        data = {"model": model, "vecs": {}}
    try:
        data.setdefault("vecs", {})[str(turn)] = _embed_one(emb, text)
        data["model"] = model
        H.save_json(p, data)
    except Exception as _e:
        _swallow("recall.vector_save", _e)

def semantic_floor_for(cfg: dict = None) -> float:
    """Minimum cosine a turn must reach to be allowed to VOTE in the semantic lane.

    Why an absolute floor is needed at all: RRF fuses by POSITION, not score, so the lane's
    #1 casts exactly the same 1/(RRF_C+1) ballot whether it found the turn the player is
    asking about or merely the least-unrelated turn in the campaign. The old test was
    `s > 0`, which never fired — cosine came out positive on ~100% of turns for on-topic
    queries and still ~60% for queries about nothing in the story (a Thai curry recipe put
    to a spaceship campaign). So the lane never abstained, and 1.8-2.3 of the 6 top-k slots
    went to semantic picks every single turn, whether or not it had found anything.

    Calibrated, not guessed (scratchpad/recall_floor_calib.py, 42 on-topic queries drawn
    from the campaigns' own player lines vs 30 off-topic, 5 real campaigns):
        floor   on-topic survivors   lane silent on off-topic   top-6 identity kept
        0.00        38.7                    10%                      100%
        0.30        31.7                    83%                       97%
        0.35        28.0                    90%                       96%
        0.45        19.0                    93%                       86%  ← starts biting
    0.30 is the knee: it silenced the lane on 0/42 on-topic queries and left 97% of the
    turns that reach the fused top-6 untouched, while killing 83% of the noise ballots.

    ⚠️ This threshold is a property of the EMBEDDING MODEL, not of the story — it is only
    meaningful for vectors built by cfg['embed_model']. That is the same exposure as recall
    hole ⑦ (fastembed 0.8.0 silently switched this model from CLS to mean pooling under an
    unchanged name), so it is a cfg lever, not a constant: retune from the calibration probe
    after any embedding change. `semantic_floor: 0` restores the old always-vote behaviour."""
    try:
        return max(0.0, float((cfg or {}).get("semantic_floor", SEM_FLOOR_DEFAULT)))
    except (TypeError, ValueError):
        return SEM_FLOOR_DEFAULT

def _semantic_rank(db: Path, query_text: str, emb, exclude, floor: float = 0.0,
                   stats: dict = None) -> list:
    """Turn ids ordered by cosine similarity to query_text (best first), capped at
    SEM_CAP. Empty when there are no vectors or they were built by a different
    model (a reindex is needed) — the lexical lane still carries the query.

    Turns scoring at or below `floor` are dropped (see semantic_floor_for): when nothing
    clears it the lane returns [] and casts NO vote, instead of ranking noise. floor=0.0
    keeps the historical `s > 0` behaviour byte-for-byte."""
    if emb is None or not (query_text or "").strip():
        return []
    _, model = emb
    data = H.load_json(recall_vectors_path(db)) or {}
    if data.get("model") != model:
        return []
    vecs = data.get("vecs", {})
    if not vecs:
        return []
    try:
        qv = _embed_one(emb, query_text)
    except Exception:
        return []
    scored = []
    for tid, vec in vecs.items():
        try:
            ti = int(tid)
        except Exception:
            continue
        if ti in exclude:
            continue
        scored.append((ti, _cosine(qv, vec)))
    scored.sort(key=lambda x: -x[1])
    top = scored[:SEM_CAP]
    kept = [ti for ti, s in top if s > floor]
    if stats is not None:                       # the lane reports what it saw, so a floor that
        stats.update({"sem_floor": round(float(floor), 4),   # is wrong for a new embedding model
                      "sem_top1": round(top[0][1], 4) if top else None,   # shows up in telemetry
                      "sem_dropped": len(top) - len(kept)})   # instead of silently muting recall
    return kept

def _rrf_fuse(rank_lists) -> dict:
    """Reciprocal Rank Fusion: score(key) = Σ 1/(RRF_C + rank). No cross-lane score
    normalisation needed — each lane votes purely by position."""
    fused: dict = {}
    for lst in rank_lists:
        for rank, key in enumerate(lst):
            fused[key] = fused.get(key, 0.0) + 1.0 / (RRF_C + rank + 1)
    return fused

def recall_index_path(db: Path) -> Path:
    return db / "Index" / "Recall_Index.json"

def build_query(player_input: str, state: dict, db: Path = None) -> tuple:
    """(terms, npc_ids, loc, raw_text, tags) describing what the current turn is 'about'.
    raw_text feeds the semantic vector lane (trigrams can't be embedded meaningfully);
    tags feed the Tagger lane — surfaces in the input mapped to canonical concept tags
    via the accumulated alias table (deterministic, no LLM at query time). db=None →
    no tags (back-compatible with old 4-tuple callers)."""
    loc  = state.get("geography", {}).get("current_location", {}).get("id", "")
    npcs = [H._safe_name(str(n.get("npc_id") or n.get("name") or ""))
            for n in state.get("npcs", []) if isinstance(n, dict)]
    q_tags = H._query_tags(db, player_input) if db is not None else []
    return (H._tokenize(player_input), [x for x in npcs if x], loc, player_input or "", q_tags)

def update_recall_index(db: Path, turn: int, date: str, game_date: str,
                        player_input: str, narrator_out: str, auditor_out: dict,
                        cfg: dict = None):
    """Append/replace this turn's lightweight term entry (incremental — never rescans).
    Also stores the turn's raw-text embedding into the semantic sidecar when enabled
    (no-op without fastembed; wrapped so it can never break the turn commit)."""
    p   = recall_index_path(db)
    text = " ".join([player_input or "", narrator_out or "",
                     json.dumps(auditor_out.get("turn_summary", {}) or {}, ensure_ascii=False)])
    terms = {}
    for tok in H._tokenize(text):
        terms[tok] = terms.get(tok, 0) + 1
    npc_ids = [H._safe_name(str(n.get("npc_id") or n.get("name") or ""))
               for n in (auditor_out.get("directors_briefing", {}) or {}).get("npc_profiles", []) or []
               if isinstance(n, dict)]
    loc = H.load_json(db / "World" / "01_Geography.json").get("current_location", {}).get("id", "")
    entry = {"turn": turn, "date": date, "game_date": game_date or "",
             "terms": terms, "npc_ids": [x for x in npc_ids if x], "loc": loc or ""}
    with H._index_lock:                                  # serialise with the async Tagger's patch
        idx = H.load_json(p) or {"turns": []}
        # preserve any tags the Tagger already attached to this turn on a re-log
        prev = next((e for e in idx.get("turns", []) if e.get("turn") == turn), None)
        if prev and prev.get("tags"):
            entry["tags"] = prev["tags"]
        idx["turns"] = [e for e in idx.get("turns", []) if e.get("turn") != turn] + [entry]
        H.save_json(p, idx)
    try:
        emb = _resolve_embedder(cfg)
        if emb is not None:
            store_recall_vector(db, turn, recall_embed_text(player_input, narrator_out), emb)
    except Exception as _e:
        _swallow("recall.vector_log", _e)

def _score_turns(q_terms, q_npcs, q_loc, turns, exclude, q_tags=None):
    if not turns:
        return []
    N  = len(turns)
    df = {}
    for t in turns:
        for term in t.get("terms", {}):
            df[term] = df.get(term, 0) + 1
    qset, qn = set(q_terms), set(q_npcs)
    qtags = set(q_tags or [])
    qconcepts = {tg.split(":", 1)[1] for tg in qtags if ":" in tg}   # category-agnostic entity keys
    tag_df = {}                                            # document freq of the queried tags (for IDF)
    if qtags:
        for t in turns:
            for tg in (t.get("tags") or []):
                if tg in qtags:
                    tag_df[tg] = tag_df.get(tg, 0) + 1
    scored = []
    for t in turns:
        if t.get("turn") in exclude:
            continue
        terms = t.get("terms", {})
        s = sum(math.log((N + 1) / (df.get(qt, 0) + 1)) + 1.0 for qt in qset if qt in terms)
        s += 5.0 * len(qn & set(t.get("npc_ids", [])))     # shared NPC = strong signal
        if q_loc and t.get("loc") == q_loc:
            s += 3.0                                        # same location
        if qtags:                                          # concept-tag overlap (Tagger lane)
            ttags = set(t.get("tags") or [])
            full  = qtags & ttags
            ts = 0.0
            for tg in full:                                # exact tag (category+concept): IDF, rarer = stronger
                ts += math.log((N + 1) / (tag_df.get(tg, 0) + 1)) + 1.0
            if qconcepts:                                  # same entity, category drifted → weaker but still a hit
                t_concepts    = {tg.split(":", 1)[1] for tg in ttags if ":" in tg}
                full_concepts = {tg.split(":", 1)[1] for tg in full}
                for _c in (qconcepts & t_concepts) - full_concepts:
                    ts += H.TAG_CONCEPT_BONUS
            s += min(ts, H.TAG_SCORE_CAP)                     # capped: ADDS candidates, never dominates exact signals
        if s > 0:
            scored.append((s, t))
    scored.sort(key=lambda x: -x[0])
    return scored

def _turn_snippet(db: Path, turn: int, cap: int = 420) -> str:
    f = db / "Events" / "Eternal_Logs" / "txt" / f"T{turn}.txt"
    if not f.exists():
        return ""
    return f.read_text(encoding="utf-8")[:cap].strip()

TRACKER_MARK = "\n[TRACKER]\n"   # write_turn_txt / _write_build_txt put state at the very END

def strip_tracker_block(txt: str) -> str:
    """The prose half of a turn log — everything BEFORE its trailing [TRACKER] block.

    write_turn_txt appends the end-of-turn MOST ledger (+ the play tracker's 2nd line) to
    every T*.txt, so the raw file mixes two different kinds of thing: the turn's PROSE
    (permanent — what happened) and its STATE SNAPSHOT (perishable — the clock, hp/st/mn,
    trust, [Chk:]). Recall wants only the first. Slicing the raw file fed a THEN-current
    state block into the prompt right beside the NOW-current tracker: '[W:...|t:0800|
    date:Day1][P:hp:100...][N:gus/rel:เพื่อน|trs:80]' from turn 4 arriving as if it were
    live, which collides head-on with the GameClock work (in-game time is exactly the kind
    of fact the model reads off a tracker). Measured 13% of emitted snippets, 24% on the
    worst campaign. It also wasted budget: the block averages ~270 chars = 13-18% of a file.

    The asymmetry this closes: update_recall_index builds the SEARCH index from
    player+narrator+turn_summary (clean), while the snippet was sliced from the file (dirty)
    — so a turn could be matched on prose and then shipped as stale numbers.

    No marker (hand-edited or pre-tracker file) → returned unchanged. Never returns empty
    for a non-empty input: a turn whose prose is blank keeps its raw text rather than
    vanishing, because an empty snippet silently costs the caller a whole k-slot."""
    if not txt or TRACKER_MARK not in txt:
        return txt
    head = txt.split(TRACKER_MARK, 1)[0]
    return head if head.strip() else txt

def _recall_snippet(db: Path, turn: int, cap: int, q_tokens=None, weight: dict = None) -> str:
    """Snippet of a past turn for recall. With query tokens, returns the cap-char window
    DENSEST in (IDF-weighted) query hits instead of always the head — so a fact in the tail
    of a long turn still reaches the prompt. Play turn logs run 3-6k chars (~100% over the
    1200/500 caps) of continuous narration, so the old head slice showed only the opening
    scene and the recalled fact was often below the cut. Mirrors the build lane's _relevant_slice
    fix (2026-07-23), which had only ever reached build_self_recall — every recall_block site
    (narrator play / Auditor / [FROM PLAY] for all Wingman modes / opening) head-sliced until now.
    No tokens / no hit → head slice, byte-identical to the old _turn_snippet behaviour.

    The trailing [TRACKER] state block is dropped first (strip_tracker_block) — it is a
    snapshot of a moment that has since passed, and shipping it as recalled 'memory' put a
    stale clock/hp/trust reading next to the live tracker."""
    f = db / "Events" / "Eternal_Logs" / "txt" / f"T{turn}.txt"
    if not f.exists():
        return ""
    txt = strip_tracker_block(f.read_text(encoding="utf-8"))
    if not q_tokens:
        return txt[:cap].strip()
    return H._relevant_slice(txt, q_tokens, cap, weight)

def rerank_recall(db: Path, query_text: str, candidate_ids: list, cfg: dict,
                  q_tokens=None, weight: dict = None) -> list | None:
    """Phase 2.5 (ADDITIVE · default OFF · narrator recall only): one small blocking
    call asks the secondary LLM to reorder the already-retrieved candidate turns by
    relevance to the current line. Returns a permutation of candidate_ids — every input
    id is preserved (the model may reorder but NEVER drops, so the worst case is the
    existing order, never fewer memories) — or None on any failure, in which case the
    caller keeps the lexical+tag+RRF order. Single shot, no retry: it sits on the
    player's critical path (~1s), so a miss falls back instead of stacking latency."""
    cfg = cfg or {}
    candidate_ids = list(candidate_ids)
    if len(candidate_ids) < 2 or not (query_text or "").strip():
        return None
    _, sec = H.get_model_info(cfg)
    if not sec.get("url") or not sec.get("api_key") or str(sec["api_key"]).startswith("YOUR_"):
        return None
    sysmsg = read_prompt(H.PROMPTS / "Auditor" / "Rerank.txt")
    if not sysmsg:                                        # no prompt → behave exactly like rerank off
        return None
    cands = []
    for tid in candidate_ids:
        snip = _recall_snippet(db, tid, RERANK_SNIP, q_tokens, weight)  # tail-aware: the reranker
        if snip:                                                       # judged relevance on the head 500
            cands.append({"id": tid, "text": snip})                    # chars = the opening scene only
    if len(cands) < 2:
        return None
    user_msg = json.dumps({"current_line": query_text, "candidates": cands}, ensure_ascii=False)
    model = cfg.get("tagger_model") or sec.get("model")   # reuse the light-model knob if set
    payload = {"model": model, "temperature": 0.0,
               "messages": [{"role": "system", "content": sysmsg},
                            {"role": "user", "content": user_msg}],
               "response_format": {"type": "json_object"}, "stream": False}
    headers = {"Authorization": f"Bearer {sec['api_key']}"}
    out = H._chat_json(sec["url"], payload, headers, timeout=RERANK_TIMEOUT, retries=0, tag="rerank")
    if out is None:                                           # latency-sensitive critical path → no retry (preserved)
        return None
    order = out.get("order") if isinstance(out, dict) else None
    if not isinstance(order, list):
        return None
    cand_set, seen, ranked = set(candidate_ids), set(), []
    for x in order:                                       # LLM-chosen order first (real candidates only)
        try:    tid = int(x)
        except (ValueError, TypeError): continue
        if tid in cand_set and tid not in seen:
            ranked.append(tid); seen.add(tid)
    for tid in candidate_ids:                             # never drop: append any id the LLM omitted, orig order
        if tid not in seen:
            ranked.append(tid); seen.add(tid)
    return ranked if ranked != candidate_ids else None

def recall_block(db: Path, q_terms, q_npcs, q_loc, budget_chars: int,
                 exclude: set, k: int, snippet_chars: int = 420,
                 query_text: str = "", cfg: dict = None, q_tags=None,
                 rerank: bool = False, stats: dict = None,
                 short_turns=None, short_chars: int = 0) -> tuple:
    """Top relevant older turns (excluding `exclude`), chronological, within budget.
    Returns (text_block, set_of_turn_ids).

    Hybrid: the lexical lane (`_score_turns`, which carries the strong exact NPC/loc
    signals) is fused with a semantic lane via RRF. The semantic lane can also surface
    turns the lexical lane missed entirely (paraphrase / synonym). With no embedder,
    `ranked` collapses to the lexical order — byte-identical to the old behaviour.

    `stats`, when passed, is filled with what this call actually DID (per-lane candidate counts,
    what got picked, whether the re-ranker fired). The lane was invisible until it was audited by
    hand and found to be shipping NOTHING on every real campaign — it reports itself now."""
    if stats is not None:
        stats.update({"budget": int(budget_chars), "k": int(k or 0), "ran": False, "lex": 0,
                      "sem": 0, "candidates": 0, "picked": [], "chars": 0, "reranked": False})
    short_chars = int(short_chars or H.SHORT_RECALL_CHARS)      # COSTCUT P1 (the constant lives further down this file)
    if budget_chars < 200:
        return "", set()
    if stats is not None:
        stats["ran"] = True
    turns  = (H.load_json(recall_index_path(db)) or {}).get("turns", [])
    scored = H._score_turns(q_terms, q_npcs, q_loc, turns, exclude, q_tags)
    # Query tokens + IDF weights for tail-aware snippet slicing (_recall_snippet). Trigram terms
    # + tag concepts anchor the window; IDF (over the same index the ranker scores on) damps
    # ubiquitous Thai trigrams so ของ/คือ can't drag the window off a rare entity mention — the
    # big play index makes an explicit stoplist unnecessary here (df does the damping).
    q_tokens = {w for w in (set(q_terms) | {tg.split(":", 1)[1] for tg in (q_tags or []) if ":" in tg})
                if len(w) >= 2}
    slice_w = None
    if q_tokens:
        _N = len(turns); _df = {}
        for _t in turns:
            _terms = _t.get("terms", {})
            for _w in q_tokens:
                if _w in _terms:
                    _df[_w] = _df.get(_w, 0) + 1
        slice_w = {_w: math.log((_N + 1) / (_df.get(_w, 0) + 1)) + 1.0 for _w in q_tokens}
    by_id  = {t["turn"]: t for _, t in scored}          # lexical hits (score > 0)
    lex_rank = [t["turn"] for _, t in scored]
    emb = _resolve_embedder(cfg)
    sem_rank = (_semantic_rank(db, query_text, emb, exclude,
                               floor=semantic_floor_for(cfg), stats=stats)
                if emb is not None else [])
    if sem_rank:
        id_to_entry = {t.get("turn"): t for t in turns}
        for tid in sem_rank:                            # let semantic-only turns in
            if tid not in by_id and tid in id_to_entry:
                by_id[tid] = id_to_entry[tid]
        fused = _rrf_fuse([lex_rank, sem_rank])
        ranked_ids = sorted(fused, key=lambda x: -fused[x])
    else:
        ranked_ids = lex_rank
    ranked = [by_id[i] for i in ranked_ids if i in by_id]
    if stats is not None:
        stats.update({"lex": len(lex_rank), "sem": len(sem_rank), "candidates": len(ranked)})
    # Phase 2.5: LLM re-rank on the narrator site. ON by default (cfg["recall_rerank"];
    # set false to disable). Only fires when there are MORE relevant candidates than slots
    # (a real selection to make = worth the ~1s call; if everything fits, re-rank can't
    # change what's picked, so skip and pay nothing).
    if rerank and (cfg or {}).get("recall_rerank", True) and k and len(ranked) > k:
        cand = [t["turn"] for t in ranked[:_rerank_cap_for(k)]]
        new_order = H.rerank_recall(db, query_text, cand, cfg, q_tokens=q_tokens, weight=slice_w)
        if new_order:
            pos = {tid: i for i, tid in enumerate(new_order)}
            # `_n` MUST be computed here, not inside the key: CPython empties the list for the
            # duration of .sort(), so a len(ranked) called from the key returns 0 — turning the
            # "not chosen → go last" default into "go FIRST", which silently buried every
            # re-ranked pick below the candidates the model rejected.
            _n = len(ranked)
            ranked.sort(key=lambda t: pos.get(t["turn"], _n))
            if stats is not None:
                stats["reranked"] = True
    picked, used = [], 0
    # Same tag the digest carries, for the same reason: a recalled turn is raw prose of something
    # that happened, and a turn the player spent alone is not knowledge any character holds. Tagging
    # only the digest would leave this lane as the open door (see the knowledge-wall note in §14).
    _unseen = H.unwitnessed_turns(db)
    for t in (ranked[:k] if k else ranked):
        # COSTCUT P1 · a turn the spine already shows line-by-line gets a SHORT snippet (not dropped): the detail is
        # already in the cached spine, so 400 characters carry what recall needs to point at it.
        _snip = short_chars if (short_turns and t["turn"] in short_turns) else snippet_chars
        snip = _recall_snippet(db, t["turn"], _snip, q_tokens, slice_w)  # tail-aware window
        if not snip:
            continue
        tag   = f" {t['game_date']}" if t.get("game_date") else ""
        if t["turn"] in _unseen:
            tag += " " + H.UNSEEN_TAG
        block = f"[T{t['turn']}{tag}] {snip}\n"
        # COSTCUT P1 · the budget is charged at the FULL snippet price while the short rule is on, so the lane keeps
        # exactly the turns and the count it would have shipped before — the saving must come from the text, not from
        # the picker quietly fitting two more items into the room the shorter snippets freed.
        cost = len(block) if not short_turns else (len(f"[T{t['turn']}{tag}] ") + snippet_chars + 1)
        if used + cost > budget_chars and picked:
            break
        picked.append((t["turn"], block)); used += cost
    if not picked:
        return "", set()
    picked.sort(key=lambda x: x[0])
    text = "[RECALLED — older relevant turns]\n" + "".join(b for _, b in picked)
    if stats is not None:
        stats.update({"picked": [p[0] for p in picked], "chars": len(text)})
    return text, {p[0] for p in picked}
