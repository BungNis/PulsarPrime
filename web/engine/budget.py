"""Call timing, telemetry, context budgets, history window

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from flask import has_request_context
from flask import request
from pathlib import Path
import contextvars
import json
import os
import sys
import tempfile as _tempfile
from web.engine.storage import _swallow
import web.engine.llm as _llm
from web.engine._host import H

# ── moved code ──
_llm.set_usage_sink(H.record_model_usage)   # every non-streaming call now reports what it really cost

# ─── Per-call latency log ────────────────────────────────────────────────────
# One play turn is 4+ SEQUENTIAL model calls (rerank → auditor → narrate → verify), so when a turn
# feels slow the only honest answer comes from timing each leg. One JSONL line per call, appended;
# read it with tools/turn_latency_report.py. One short line per call — cheaper than the call itself.
# A *_test.py run that forgets to replace the two log paths used to write into the real files (12-22: 75% of the lines
# were a test's fake model) — a test process logs to its own temp folder by default.
_LOG_DIR = H.BASE / "Database" / "Events"
if Path(sys.argv[0] or "").name.endswith("_test.py"):
    _LOG_DIR = Path(_tempfile.gettempdir()) / f"pp_test_events_{os.getpid()}"
TIMING_PATH = _LOG_DIR / "llm_timing.jsonl"

# v2 เฟส 0-a · ป้ายของทุกบรรทัด (campaign · turn · engine · run)
# 💥 เคยมี 66,883 บรรทัด ป้ายแคมเปญ 0 บรรทัด ⇒ เทส/soak/เล่นจริงปนกันในไฟล์เดียว แยกต้นทุนรายแคมเปญไม่ได้.
# ป้ายถูกเติมที่ sink ตัวนี้ตัวเดียว ไม่ใช่ให้ผู้เรียกส่ง — ผู้เรียกมีหลายสิบจุด (ทุกคอลใน llm.py ไหลมาที่นี่)
# ลืมจุดเดียว = ช่องบอด. ที่มาของป้าย: ตัวแปรบริบทต่อคำขอ/ต่องาน → ถ้าไม่มี แต่อยู่ในคำขอ ก็อ่านจากคำขอเอง
# → ถ้าไม่มีทั้งคู่ ได้ `campaign: null` (มองเห็นได้ ไม่ใช่หายเงียบ).
# ⚠️ ร้อยแก้ว SSE และงานเบื้องหลังวิ่ง *นอก* คำขอ ⇒ ต้องพกบริบทไปเอง: สตรีมผ่าน _bind_timing_to_stream ·
#    คิวผ่าน `"_tctx": timing_snapshot(db)` ตอน enqueue · เธรดผ่าน timing_carry.
ENGINE_GEN = "v1"                       # ใครผลิตบรรทัดนี้ — เฟส 1 เซฟ `schema: v2` จะพลิกเป็น "v2" ต่อแคมเปญ
TIMING_RUN_HEADER = "X-PP-Run"          # สคริปต์วัดติดป้ายรอบของมันเอง · ว่าง = เล่นจริง
_TIMING_CTX = contextvars.ContextVar("pp_timing_ctx", default=None)

def timing_snapshot(db=None) -> dict:
    """The labels a line written *now* should carry. Call it inside the request (or a bound job) and
    hand the dict to whatever runs later — outside the request there is nothing left to read."""
    ctx = dict(_TIMING_CTX.get() or {})
    if has_request_context():
        if "run" not in ctx:
            ctx["run"] = (request.headers.get(TIMING_RUN_HEADER) or "").strip() or None
        if not ctx.get("campaign"):
            try:
                ctx["campaign"] = H.get_db().name
            except Exception:
                pass                             # CampaignNotFound → the route itself answers 404
    if db is not None:
        ctx["campaign"] = Path(db).name          # the job's own campaign beats whatever was ambient
    return ctx

def timing_bind(ctx: dict):
    """Replace (never merge) this thread's labels — a worker must not inherit the previous job's."""
    _TIMING_CTX.set(dict(ctx or {}))

def timing_carry(fn, db=None):
    """Wrap a thread target so the thread writes its lines under the labels of whoever started it."""
    ctx = timing_snapshot(db)
    def _run(*a, **kw):
        timing_bind(ctx)
        return fn(*a, **kw)
    return _run

def record_call_timing(rec: dict):
    """Append one call's latency record. Best-effort: accounting must never cost a turn."""
    try:
        ctx = timing_snapshot()
        rec = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "campaign": ctx.get("campaign"), "turn": ctx.get("turn"),
               "engine": ctx.get("engine") or ENGINE_GEN,   # a v2 turn binds "v2" (v2_send)
               "run": ctx.get("run"), **rec}   # caller's own fields win
        H.TIMING_PATH.parent.mkdir(parents=True, exist_ok=True)
        with H.TIMING_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        _swallow("timing.record", e)

_llm.set_timing_sink(record_call_timing)

RECALL_TELEMETRY_PATH = _LOG_DIR / "recall_telemetry.jsonl"
del _LOG_DIR, _tempfile

def record_recall_telemetry(db: Path, turn: int, stats: dict):
    """Append one turn's recall accounting. Best-effort — accounting must never cost a turn.

    Exists because the lane had no voice: an audit had to read four campaigns off disk to discover
    recall was returning nothing on every one of them, every turn, and had been for the whole
    project. One line per turn makes that answerable without a probe."""
    try:
        if not stats:
            return
        rec = {"ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
               "campaign": db.name, "turn": int(turn), **stats}
        H.RECALL_TELEMETRY_PATH.parent.mkdir(parents=True, exist_ok=True)
        with H.RECALL_TELEMETRY_PATH.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        _swallow("recall.telemetry", e)

# ─── Reasoning-mode normalisation ────────────────────────────────────────────
# DeepSeek retired the `deepseek-chat` alias in favour of naming v4 models directly — but the
# alias meant "v4-flash, reasoning OFF" while the bare name means "reasoning ON". Left alone,
# renaming the model in Settings.json would silently make every turn slower (measured: first
# streamed character 0.8s → 2.7s) and bill reasoning tokens the player never sees, on all ~18
# call sites at once. So the engine states the mode it wants instead of inheriting a default.
# A payload that already carries `thinking` (or `reasoning`) is left untouched — that is the opt-in
# escape hatch for a call site that genuinely wants the model to think first.
#
# BOTH field names go out, because the route decides which one is read (measured 2026-07-24, real
# turns): `thinking` is DeepSeek's own API field, but a call through OpenRouter is handed to whichever
# upstream is free, and Parasail/GMICloud/StreamLake simply ignore a field they don't know while
# DeepInfra/Morph honour it. With only `thinking` sent, reasoning stayed ON for whoever ignored it —
# a coin flip per call, and an expensive one: one auditor turn drew 4,032 unseen reasoning tokens and
# took 113s against 14s for the identical call on a provider that had obeyed. `reasoning:{enabled:false}`
# is OpenRouter's own switch and is honoured by all of them; DeepSeek direct ignores it in turn, so
# neither field alone covers both routes. Sending both is additive and was verified on each.
# Per-model payload tuning now comes from the profile registry (reasoning-off + which reasoning field
# names to send + the output ceiling) instead of a hard-coded tuple. A model with no profile is
# untouched — baseline. See engine/model_profiles.py.
from web.engine import model_profiles as _profiles

# ════════════════════════════════════════════════════════════════════════════
#  §11 · CONTEXT BUDGET & HISTORY ASSEMBLY — what actually gets sent
#       งบ context + ประกอบประวัติที่ส่งโมเดลจริง (ตัวกินโทเคนหลัก)
# ════════════════════════════════════════════════════════════════════════════
def normalize_payload(payload: dict) -> dict:
    """Apply this model's profile to an outgoing payload: pin reasoning off (both the DeepSeek-direct
    `thinking` and the OpenRouter `reasoning` field, per the profile) and cap output tokens. A payload
    that already carries a reasoning mode / max_tokens wins — the profile only fills what's unset."""
    model = str(payload.get("model") or "")
    if not ("thinking" in payload or "reasoning" in payload):   # caller-set mode wins
        if _profiles.reasoning_off(model):
            for k, v in _profiles.payload_fields(model).items():
                payload[k] = v
    if "max_tokens" not in payload:                             # B5: generous runaway guard, never truncates
        mt = _profiles.max_tokens(model)
        if mt:
            payload["max_tokens"] = int(mt)
    if payload.get("stream") and "stream_options" not in payload:   # B4b: ask a streamed reply to carry
        if _profiles.stream_usage(model):                            # `usage` so the narrator's prefix-cache
            payload["stream_options"] = {"include_usage": True}      # hit/miss is finally measurable
    return payload

_llm.set_payload_hook(normalize_payload)

def chars_per_token_for(side: dict, cfg: dict) -> float:
    """Chars-per-token to size budgets with. Explicit config wins (an author who set a number keeps
    it), then what this model has actually been measured at, then the model profile's known ratio
    (B3 — a better starting point than the static guess before this model has its own calibration),
    then the static default."""
    cfg = cfg or {}
    if cfg.get("chars_per_token"):
        return float(cfg["chars_per_token"])
    model = (side or {}).get("model", "")
    return (H.calibrated_chars_per_token(model)          # measured on real traffic wins
            or _profiles.chars_per_token_hint(model)    # then the profile's known ratio
            or H.CHARS_PER_TOKEN)                          # then the static fallback

def context_window(side: dict, cfg: dict, key: str = "") -> int:
    """TRUE context window (tokens) for ONE side of the dual core. Explicit config wins
    (per-side cfg[key]["context_tokens"] → global cfg["context_tokens"]), then the per-MODEL
    table, then the per-provider fallback, then a small unknown-model default. Per-model means a
    deepseek-v4-flash core now reports its real ~1M instead of a flat 128k — see engine/context.py.
    This is the ceiling; per-turn spend is bounded separately by ctx_usage_target_tokens."""
    cfg = cfg or {}
    side = side or {}
    explicit = ((cfg.get(key) or {}).get("context_tokens") if key else None) or cfg.get("context_tokens")
    return H._ctx.resolve_window(model=side.get("model", ""), theme=side.get("theme", ""),
                               explicit=explicit)

# The split of the spendable budget (shares/floors/headroom) + the demand-growth constants now live
# in engine/context.py. Aliased here so existing call sites and tests keep reading app.CTX_SHARES /
# app.CTX_FLOORS. See that module's allocate().
CTX_SHARES = H._ctx.SHARES
CTX_FLOORS = H._ctx.FLOORS
CTX_HEADROOM = H._ctx.HEADROOM
CTX_OUT_RESERVE   = {"narrator": 2500, "auditor": 5500}  # chars the model needs to WRITE its reply
                                                         # (measured: narrator ~1.7k, auditor JSON ~5k)
CTX_TURN_OVERHEAD = 5000    # FALLBACK only, for callers that cannot measure (the Auditor site, whose
                            # prompt does not carry the enriched briefing, and older tests). The
                            # narrator site measures the real thing — see turn_overhead_chars.
                            #
                            # Why measuring matters: this "scaffolding" was documented as ~3.5k, but
                            # it carries the director's briefing, and the briefing carries every
                            # in-scene character's bio. Measured across the real campaigns, a crowded
                            # scene reaches 34,886 chars — 7x this constant. It has not overflowed
                            # only because CTX_HEADROOM happens to be wider than the error; on a
                            # smaller model it would, and the failure would land at the provider
                            # mid-scene, where it is hardest to read. A flat constant cannot fix that
                            # either way: sized for the worst case it would take ~30k from history on
                            # every quiet two-character turn as well.
CTX_TURN_SCAFFOLD = 2000    # the part that genuinely IS fixed: tracker, flags, the POV / language /
                            # narration-mode directives and the JSON envelope. Measured at 1,879-1,936
                            # across all seven campaigns, crowded and empty alike.

def turn_overhead_chars(briefing: dict) -> int:
    """The real size of this turn's scaffolding, for sizing the blocks around it.

    Everything variable here lives in the briefing (bios and bonds of whoever is on screen), and by
    the time a turn needs its budgets the briefing is already enriched — so this is a measurement,
    not an estimate. A two-hander pays for two characters; a crowded fanfic scene declares what it
    actually costs instead of quietly borrowing it from history."""
    try:
        return len(json.dumps(briefing or {}, ensure_ascii=False)) + CTX_TURN_SCAFFOLD
    except Exception as e:
        _swallow("ctx.overhead", e)
        return CTX_TURN_OVERHEAD

def context_demand(db: Path = None, state: dict = None) -> dict:
    """How many chars each sized-by-content block actually HAS to send, right now.

    Only for blocks whose size is set by the story rather than by relevance: the worldbook and
    the story digest send what exists, so measuring the stored text answers it. Blocks that
    select against the scene (reference, recall) are not measured here — for those the stored
    size is a library, not a demand. Cheap: reads what the turn is about to load anyway.

    Either argument may be omitted: with a `state` and no `db` only the worldbook is measured
    (all the Auditor site needs), and an unmeasured block simply keeps its share as before."""
    out = {}
    try:
        st = state if state is not None else (H.load_state(db) if db else None)
        if st is not None:
            entries = (st.get("worldbook") or {}).get("entries", []) or []
            # + a little per entry for the topic headers and separators render_canon adds
            out["canon"] = sum(len(str(e.get("text") or e)) for e in entries) + 24 * len(entries)
        if db is not None:
            idx    = H.load_json(db / "Index" / "Turn_Index.json") or {}
            digest = sum(len(str(x)) for x in (idx.get("history") or []))
            summ   = H.load_story_summary(db) or {}
            for lvl in ("acts", "chapters"):
                digest += sum(len(str(x.get("text") or "")) for x in (summ.get(lvl) or []))
            out["digest"] = digest
    except Exception as e:
        _swallow("ctx.demand", e)
    return out

# Growth headroom on a measured demand (worldbook gains entries as the story runs). Now in
# engine/context.py; aliased for back-compat.
CTX_DEMAND_GROWTH = H._ctx.DEMAND_GROWTH
CTX_DEMAND_MIN    = H._ctx.DEMAND_MIN

def context_budgets(side: dict, cfg: dict, role: str = "narrator", demand: dict = None,
                    overhead: int = None, live_turn: bool = False) -> dict:
    # ⚠️ live_turn is LAST on purpose. Added ahead of `overhead` on its first draft, it silently
    # ate the overhead argument of the two callers that pass it positionally — history_budget_chars
    # and the narrator context build — and the whole per-turn scaffolding measurement went to zero
    # while every prompt still looked right. turn_overhead_test caught it; nothing else would have.
    """Char budgets for every block this role assembles, derived from ITS OWN model's window.

    Reserve what cannot be cut (that role's core prompt + room for its reply), then hand out what
    remains. CTX_SHARES is the CEILING for each block, not its allocation: a block that can say
    how much it actually needs (see context_demand) takes that much plus room to grow, and
    everything left over goes to history — which is the one block that is never "full", since
    more room there means a longer live window and more recalled turns.

    Without a `demand` this behaves exactly as before (pure shares), so every existing caller and
    every test keeps its numbers. Any explicit cfg[...] override still wins over both paths."""
    cfg    = cfg or {}
    window = context_window(side, cfg, "primary" if role == "narrator" else "secondary")
    target = H._ctx.usage_target(window, cfg)     # cost bound: what we AIM to fill (≤ window)
    cpt    = chars_per_token_for(side, cfg)
    fixed  = len(H.core_prompt("Narrator" if role == "narrator" else "Auditor", H.mature_on(cfg), cfg,
                             live_turn)) \
             + CTX_OUT_RESERVE.get(role, 2500) \
             + (CTX_TURN_OVERHEAD if overhead is None else int(overhead))
    # spendable derives from the TARGET (cost), fit is checked against the true WINDOW (ceiling)
    out = H._ctx.allocate(window, target, cpt, fixed, demand, cfg)
    if not out.get("fits"):
        _warn_ctx_too_small(role, window, out.get("_peak_chars", 0))
    return out

_ctx_warned: set = set()

def _warn_ctx_too_small(role: str, ctx: int, peak_chars: int) -> None:
    """One line per (role, window) so a too-small model is visible in the log immediately."""
    key = (role, ctx)
    if key in _ctx_warned:
        return
    _ctx_warned.add(key)
    need = int(peak_chars / H.CHARS_PER_TOKEN)
    print(f"[ctx] WARNING: {role} model has only {ctx} tokens of context but this app needs "
          f"~{need} at minimum ({CTX_MIN_TOKENS}+ recommended). Prompts will be truncated by the "
          f"provider and the story WILL lose continuity. Use a larger model.", flush=True)

CTX_MIN_TOKENS = 32000   # measured floor for a usable experience: below this the core prompts plus
                         # the room the models need to answer already eat the whole window (a 16k
                         # model overflows at ~102%, an 8k one at ~202%), leaving nothing for memory.

def history_budget_chars(pri: dict, cfg: dict, demand: dict = None, overhead: int = None) -> int:
    """Char budget for the Narrator's history. Kept as its own name (call sites + tests use it);
    the number now comes from the shared allocator instead of a lone fill_ratio. With a `demand`
    it also collects whatever the content-sized blocks left unspent, and with a measured `overhead`
    it stops paying for scaffolding this particular turn does not have."""
    if cfg and cfg.get("history_fill_ratio"):        # legacy knob still honoured when set
        ctx = context_window(pri, cfg, "primary")
        return max(2000, int(ctx * float(cfg["history_fill_ratio"]) *
                             chars_per_token_for(pri, cfg)))
    return context_budgets(pri, cfg, "narrator", demand, overhead)["history"]

def build_history(db: Path, budget_chars: int, query: tuple = None, cfg: dict = None) -> str:
    """Two-lane history as ONE flat string: a recency lane (recent turns, always kept for
    continuity) plus a relevance lane (older turns most relevant to the current query). When
    recall is off / no query, it's a pure recency window.

    NOT the path a turn takes. Play uses build_history_messages() below, which returns real
    chat-role messages and re-ranks what it recalls; this flat-blob version survives only as the
    surface tests/save_compat_test.py reads an old save through, where it has to stay network-free
    (no re-rank call). Kept deliberately rather than deleted, but do not reach for it in new code:
    a turn built from this would silently skip the re-ranker. Its `k` is sized by the same
    recall_k_for() as production so the two can never drift apart on a number."""
    cfg = cfg or {}
    log_dir = db / "Events" / "Eternal_Logs"
    if not log_dir.exists():
        return ""
    recall_on     = bool(cfg.get("recall", True)) and query is not None
    snip          = int(cfg.get("recall_snippet_chars", 1200))
    recency_budget = (recency_budget_chars(budget_chars, snip, cfg) if recall_on
                      else max(800, budget_chars))     # recall off → the live window gets everything

    turns = H.all_logged_turns(db)

    picked, total, recent_ids = [], 0, set()
    for t in reversed(turns):
        block = f"[T{t.get('turn_id')}] player: {t.get('player_input','')}\nnarrator: {t.get('narrator_output','')}\n"
        if total + len(block) > recency_budget and picked:
            break
        picked.append(block); total += len(block); recent_ids.add(t.get("turn_id"))
    recency = "\n".join(reversed(picked))

    if not recall_on:
        return recency

    q_terms, q_npcs, q_loc = query[0], query[1], query[2]
    q_text = query[3] if len(query) > 3 else ""
    q_tags = query[4] if len(query) > 4 else None
    recalled, _ = H.recall_block(db, q_terms, q_npcs, q_loc,
                               budget_chars - total, recent_ids,
                               recall_k_for(budget_chars - total, snip, cfg), snip,
                               query_text=q_text, cfg=cfg, q_tags=q_tags)
    return (recalled + "\n" + recency).strip() if recalled else recency

RECALL_K_MIN = 2    # below this, recall stops being a lane and becomes a coin flip
RECALL_K_MAX = 6    # Measured, not reasoned: accuracy on the 15-probe eval is 93% at k=3, 6, 10 and
                    # 16 alike — recall SATURATES at 3, so the extra slots buy nothing but prompt.
                    # (16 was briefly set here on the argument that a big model has room to spare;
                    # that argument was never tested, and cost ~15,500 chars a turn for no accuracy.)
                    # 6 is double the saturation point — headroom for campaigns the eval never saw,
                    # without paying for slots that measurably do not help. Not 3, because the eval
                    # is 15 probes from ONE campaign and tuning to its exact floor would be overfit.
                    # Re-check with tests/recall_quality_eval.py --k N before moving this again.

def recall_k_for(budget_chars: int, snippet_chars: int, cfg: dict = None) -> int:
    """How many past turns to recall, from the space actually available for them.

    This used to be a flat 4 regardless of model, which had it backwards: a small-window model
    keeps fewer turns in the live window, so MORE of the story is out of sight and recall matters
    more — yet it got the same four slots as a 128k model that already holds most of the story.
    Sizing it off the budget makes the lane grow and shrink with the room it has. `recall_k` in
    config still pins it if an author wants a fixed number."""
    cfg = cfg or {}
    if cfg.get("recall_k"):
        return int(cfg["recall_k"])
    if budget_chars <= 0 or snippet_chars <= 0:
        return RECALL_K_MIN
    return max(RECALL_K_MIN, min(RECALL_K_MAX, budget_chars // max(1, snippet_chars)))

HISTORY_LIVE_FILL_DEFAULT = 0.5   # see recency_budget_chars: 0 = old flat split, 1 = live window takes all
SHORT_RECALL_CHARS = 400          # COSTCUT P1 · a recalled turn the spine already shows line-by-line (data/core/spine.json:
                                  # the newest full_chapters complete chapters before the prose window) gets this many
                                  # characters instead of recall_snippet_chars — shorter, never dropped.

def recall_ceiling_chars(snippet_chars: int, cfg: dict = None) -> int:
    """The MOST the recall lane can ever ship in one turn: its slot count × the snippet size.
    An explicit `recall_k` can exceed RECALL_K_MAX (recall_k_for doesn't clamp a pinned value),
    so the ceiling honours whichever is larger — reserving too little would starve the lane."""
    cfg = cfg or {}
    k = max(RECALL_K_MAX, int(cfg.get("recall_k") or 0))
    return max(0, k * max(0, int(snippet_chars or 0)))

def _auditor_recall_budget(cfg: dict, sec: dict) -> int:
    """Chars the AUDITOR's own recall lane may spend. `0` turns the lane off outright.

    Zero has to be spelled out because the old form (`cfg.get(...) or <default>`) could not express
    it: 0 is falsy, so asking for none silently bought the full default instead — a config key that
    cannot say the thing it most needs to say.

    Measured 2026-07-30 (tests/auditor_recall_live.py, three forks of ไปเรื่อยๆ, 7 identical turns
    each, three of them reaching ~100 turns back): this lane costs 6,463 chars a turn and the entire
    Auditor user message is billed at full price every turn, yet turning it OFF agreed with the full
    lane on 59/63 of the Auditor's own mechanical decisions. All four differences were wording of
    `intent` (whether it starts with the PC's name), except one where the lane-off arm recorded a
    `location_update` for a kitchen the player had actually walked into and the full arm recorded
    none — i.e. the cheaper arm was the more correct one. Accumulated NPC knowledge was carried
    identically. The prompt asks only "Use recent_history for context"; this measured what that
    was worth: $0.0008 a turn, about 8% of the bill.

    The Narrator's recall lane is a different question and is NOT affected by this — that one is
    load-bearing (it is the only way an evicted turn can come back) and is sized separately."""
    v = (cfg or {}).get("recall_auditor_chars")
    if v is not None:
        return max(0, int(v))
    return context_budgets(sec, cfg, "auditor")["history"] // 8   # sized from the SECONDARY model's window

def recency_budget_chars(budget_chars: int, snippet_chars: int, cfg: dict = None) -> int:
    """How much of the history budget the LIVE window gets; recall lives on the remainder.

    The split used to be a flat ratio — half the budget to the live window, half RESERVED for
    recall. Measured on the four real campaigns, that reservation was 94% empty: recall can only
    ever ship recall_ceiling_chars() (6 × 1200 = 7,200), so ~110,000 chars a turn were held back
    for a lane that used 7,200 of them. Worse, the reservation is what pulled the crossover — the
    turn where the story stops fitting live — in to ~81 turns; the live window is the memory that
    costs nothing to be right, and it was being halved to make room for nothing.

    `history_live_fill` walks the live window from the old split toward that ceiling:
        0.0 = the old flat ratio, byte-identical behaviour
        0.5 = halfway (default; measured ~1.5× the live window, crossover ~81 → ~119 turns,
              ~+0.9s time-to-first-token, ~+฿50 per 1,000 turns)
        1.0 = the live window takes everything recall cannot use (~2× window, ~+1.7s, ~+฿99/1k)
    Never returns LESS than the old ratio would: on a small-window model the ceiling can exceed
    half the budget, and there the flat split is already the safer answer."""
    cfg = cfg or {}
    flat = max(800, int(budget_chars * float(cfg.get("recall_recency_ratio", 0.5))))
    fill = float(cfg.get("history_live_fill", HISTORY_LIVE_FILL_DEFAULT))
    if fill <= 0 or budget_chars <= 0:
        return flat
    full = budget_chars - recall_ceiling_chars(snippet_chars, cfg)
    if full <= flat:                     # ceiling eats more than half → keep the flat split
        return flat
    return int(flat + min(1.0, fill) * (full - flat))

# ── Prose window: how many recent turns go to the model as RAW PROSE ─────────────────────────────
# Separate from the budget above, which answers "how many characters can we afford". This answers
# "how much of our OWN previous writing should the model be looking at", and they are not the same
# question — the budget was happily paying for 200+ turns of it.
#
# Measured 2026-08-10 on the real saves (637 turns across 4 campaigns), comparing each turn's prose
# against the previous turn's, longest verbatim character run:
#
#   turns   1-40  ...  2% of turns reused a >=60-char passage word-for-word
#   turns  81-120 ... 49%
#   turns  201+   ... 66%,  average longest copied run 140 chars, worst case 1,377
#
# The driver is campaign LENGTH, not what the player types (input length buckets are flat at
# 6.5-7.7% overlap, and stay flat when the turn number is controlled for). That is the shape of
# self-imitation: this call hands the model hundreds of `assistant` messages that are entirely its
# own prose in one register, so the longer a campaign runs the heavier the evidence for "this is
# what we write" — and copying beats composing.
#
# Two earlier rounds attacked the STYLE of that repetition and failed on measurement:
# frequency_penalty (blind to the prompt, default 0 since 2026-08-03) and the [WORN_PHRASING] list
# (no measured effect, killed the prefix cache, off since 2026-08-04). Neither could reach this,
# because whole-paragraph copying is not a style problem — it is a "the source text is sitting
# right there" problem. So remove the source instead: keep the last few turns as raw prose for
# continuity and let the story digest + recall lane carry everything older.
#
# Live A/B, 6 identical turns replayed from one fixture forked off `Zombie Apocalypse` (248 turns):
#   full window (before) ... 9.4% overlap, longest run 58 avg / 117 worst, narrator $0.0082/call
#   4 turns of prose ...... 1.4% overlap, longest run 31 avg /  47 worst, narrator $0.0031/call
# Memory did NOT regress: a 5-question probe over facts the engine does NOT put in the prompt
# (mental.known_facts is sent `[-12:]`, so anything older is history/recall/digest only) scored 5/5
# before and 5/5 after — the one question that first came back empty was not a wrong answer but an
# unanswered one, and it resolved correctly when asked again.
# The prefix cache survives because the frozen HEAD (core + canon + pc_profile) is what it was
# paying for: hit rate 80.8% → 70.4%, but the prompt is 61% smaller, so the call is 62% cheaper.
HISTORY_PROSE_TURNS_DEFAULT = 4        # 0 (or negative) = no limit, i.e. pre-2026-08-10 behaviour

def history_prose_turns(cfg: dict) -> int:
    """How many trailing turns keep their raw prose. One reader so a campaign can widen or disable
    the window without a code change, and so `0` cannot silently fall back to the default the way
    `recall_auditor_chars` once did (0 is falsy; that bug cost a round of measurement)."""
    v = (cfg or {}).get("history_prose_turns", HISTORY_PROSE_TURNS_DEFAULT)
    try:
        return int(v)
    except (TypeError, ValueError):
        return HISTORY_PROSE_TURNS_DEFAULT

# ── How far back the SCREEN scrolls (a different pipe from the one above) ─────────────────────────
# `history_prose_turns` is the PROMPT window: what the model is shown, and it costs tokens per turn.
# This one is the TRANSCRIPT window: what /api/history hands the play screen on entry. It costs the
# model nothing — /api/send carries only {input}, and the prompt is assembled server-side from the
# engine's own stores. Confusing the two is the trap here: widening the screen does NOT widen (or
# re-price) what the AI reads, and does not weaken the echo guard.
#
# Raised 100 → 300 on 2026-08-14 because turns older than the cap simply vanished from the log and
# read as data loss. Measured before choosing the number (10 campaigns audited: no gaps, no dupes,
# no empty narrations — every "missing" turn was one the cap had cut). At 300 the two longest
# campaigns on disk (249 and 241 turns) come back whole.
#
# The cost is entirely client-side, and it is real: play.js render() rebuilds the whole log, twice
# per send. Measured in Firefox on this campaign's real text: 100 turns = 278 ms, 249 = 1,029 ms.
# So 300 is a deliberate ceiling, not an oversight — it is roughly where a rebuild stays near one
# second. Past that the fix is to make render() incremental, not to raise this number.
#
# 300 → 100 on 2026-10-18 (เจ้านาย: "โหลดทีละ 100 เทิร์น"): nothing past the edge is unreachable any
# more — the top of the log carries a "load the 100 before" button (/api/history?before=) that pages
# back to turn 1, and a reload starts from the newest 100 again. The same 100 is the page size.
HISTORY_SHOW_DEFAULT = 100             # 0 (or negative) = no limit, same convention as the constant above

def history_show(cfg: dict) -> int:
    """How many trailing turns /api/history returns to the play screen. One reader so the two call
    sites (entering play, and undo) can never drift apart — they were separate literals until now."""
    v = (cfg or {}).get("history_show", HISTORY_SHOW_DEFAULT)
    try:
        return int(v)
    except (TypeError, ValueError):
        return HISTORY_SHOW_DEFAULT

def recent_turns_for_screen(db: Path, cfg: dict, before: int = None, since: int = None) -> list:
    """The transcript slice both /api/history and /api/undo hand back, in wire shape.
    10-18 older: `before` = the page of `history_show` turns older than that turn id (the "load the
    100 before" button) · `since` = every turn from that id on (the screen re-reading what it already
    paged back to, so a send/undo does not drop the pages the player opened)."""
    return _screen_rows(_screen_slice(db, cfg, before, since)[0])

def _screen_slice(db: Path, cfg: dict, before: int = None, since: int = None) -> tuple:
    """(turns, more): the raw turns the screen shows · whether older turns exist above the first one."""
    n     = history_show(cfg)
    turns = H.all_logged_turns(db)
    total = turns
    if since is not None:
        turns = [t for t in turns if t.get("turn_id", 0) >= since]
    else:
        if before is not None:
            turns = [t for t in turns if t.get("turn_id", 0) < before]
        turns = turns[-n:] if n > 0 else turns        # 0/negative = the whole campaign
    more  = bool(turns) and total[0].get("turn_id", 0) < turns[0].get("turn_id", 0)   # total is sorted oldest first
    return turns, more

def _screen_rows(turns: list) -> list:
    # v2 3.7.2: the automatic turn after the death question has a player line the machine wrote
    # ("(ฟื้นขึ้นมา)"/"(สิ้นใจ)") — the model still reads it, the screen does not show it as the player's.
    return [{"turn":     t.get("turn_id", 0),
             "player":   t.get("player_input", ""),
             "narrator": t.get("narrator_output", ""),
             **({"auto": True} if ((t.get("auditor_output") or {}).get("v2") or {}).get("auto") else {}),
             # v2 6C.4: the news card of a time skip — shown above that turn's prose, kept with the turn (undo drops it)
             **({"skip": _v2s} if (_v2s := ((t.get("auditor_output") or {}).get("v2") or {}).get("skip")) else {}),
             # LIVINGWORLD W3 ④ · the "while you were away" card (a ≥1-day road in a turn · back to a town left ≥3 days ago): same shape as `skip` + kind
             **({"away": _v2a} if (_v2a := ((t.get("auditor_output") or {}).get("v2") or {}).get("away")) else {})}
            for t in turns]

def build_history_messages(db: Path, budget_chars: int, query: tuple = None, cfg: dict = None,
                           stats: dict = None):
    """Recent turns as REAL chat-role messages (user=player_input, assistant=narrator_output) so the
    model takes turns properly and replies to the latest input — instead of one flat transcript blob it
    continues mid-scene (the structural cause of the '1-turn-late' feel). Returns
    (messages, recalled_text, recent_ids); older relevant turns come back as a context block
    (non-contiguous → can't be clean conversation), and recent_ids says which turns the live window
    already covers so the story digest can skip them (see format_story_digest)."""
    cfg = cfg or {}
    log_dir = db / "Events" / "Eternal_Logs"
    if not log_dir.exists():
        return [], "", set()
    recall_on     = bool(cfg.get("recall", True)) and query is not None
    snip          = int(cfg.get("recall_snippet_chars", 1200))
    recency_budget = (recency_budget_chars(budget_chars, snip, cfg) if recall_on
                      else max(800, budget_chars))     # recall off → the live window gets everything
    if stats is not None:
        stats.setdefault("recall", {})
        stats["recall_on"] = recall_on
    turns = H.all_logged_turns(db)
    chunk = max(0, int(cfg.get("history_evict_chunk", 0) or 0))
    if chunk > 0:
        # ── Anchored live window (2026-07-30) ────────────────────────────────────────────────────
        # The default walk below re-picks from the newest turn backwards every turn, so the moment the
        # story outgrows the budget the OLDEST turn falls out one per turn — the message array shifts
        # by one every single turn, and a prefix cache (which matches from token 0) is worth nothing
        # from then on. See narrate(): that is what makes the stable block order stop paying at the
        # crossover, which for a real campaign lands around turn 170.
        #
        # So the START of the window moves in whole `chunk` steps instead: the window is turns[k*chunk:]
        # for the smallest k that fits the budget. Between evictions k is CONSTANT, so the array only
        # ever grows at the end — append-only, which is exactly the shape a prefix cache pays for.
        # Cost: the window is on average chunk/2 turns shorter than it strictly had to be.
        #
        # Deliberately DERIVED, not stored. An anchor written to disk would need clamping on undo,
        # restore, turn deletion and budget changes — four ways to corrupt the window silently. This
        # recomputes from the turn list every call, so undo simply produces the right answer.
        costs = [len(t.get("player_input", "") or "") + len(t.get("narrator_output", "") or "")
                 for t in turns]
        # A chunk bigger than the window can HOLD would evict the whole window in one step and leave
        # a single turn live (found by test E6.1). Cap it at the capacity: one eviction may cost the
        # window, never more than, everything the budget was paying for.
        cap_turns, acc = 0, 0
        for c in reversed(costs):
            if acc + c > recency_budget and cap_turns:
                break
            acc += c; cap_turns += 1
        chunk = min(chunk, max(1, cap_turns))
        start, tail = 0, sum(costs)
        while start + 1 < len(turns) and tail > recency_budget:
            tail -= sum(costs[start:start + chunk])
            start += chunk
        start = min(start, max(0, len(turns) - 1))          # always leave at least the newest turn
        picked = turns[start:]
        total = sum(costs[start:])
        recent_ids = {t.get("turn_id") for t in picked}
        if stats is not None:
            stats["evict_chunk"] = chunk
            stats["window_start_idx"] = start
    else:
        picked, total, recent_ids = [], 0, set()
        for t in reversed(turns):
            cost = len(t.get("player_input", "") or "") + len(t.get("narrator_output", "") or "")
            if total + cost > recency_budget and picked:
                break
            picked.append(t); total += cost; recent_ids.add(t.get("turn_id"))
        picked.reverse()
    # Trim to the prose window (see HISTORY_PROSE_TURNS_DEFAULT). Applied AFTER both selection paths
    # so the anchored/append-only walk above still decides what the budget could hold — this only
    # decides how much of it the model actually reads as prose.
    #
    # `recent_ids` shrinks with it ON PURPOSE: it is what tells format_story_digest which turns are
    # already covered live, so the turns dropped here come back as digest lines instead of vanishing.
    # `total` is recomputed for the same reason — the freed characters belong to the recall lane's
    # budget below, and that is the swap that kept the memory probe at 5/5.
    _prose_n = history_prose_turns(cfg)
    if _prose_n > 0 and len(picked) > _prose_n:
        picked = picked[-_prose_n:]
        total = sum(len(t.get("player_input", "") or "") + len(t.get("narrator_output", "") or "")
                    for t in picked)
        recent_ids = {t.get("turn_id") for t in picked}
        if stats is not None:
            stats["prose_turns"] = _prose_n
    msgs = []
    for t in picked:
        p = (t.get("player_input", "") or "").strip()
        n = (t.get("narrator_output", "") or "").strip()
        if p: msgs.append({"role": "user", "content": p})
        if n: msgs.append({"role": "assistant", "content": n})
    recalled = ""
    if recall_on:
        q_terms, q_npcs, q_loc = query[0], query[1], query[2]
        q_text = query[3] if len(query) > 3 else ""
        q_tags = query[4] if len(query) > 4 else None
        # snippet_chars was previously left at the function default (420) here while the Auditor site
        # passed cfg["recall_snippet_chars"] (1200) — the NARRATOR, who actually writes the prose, got
        # recalled memories a third the length of the one checking it. Same knob for both sites now.
        # (`snip` is read at the top of the function — the live/recall split is sized from it too.)
        recalled, _ = H.recall_block(db, q_terms, q_npcs, q_loc,
                                   budget_chars - total, recent_ids,
                                   recall_k_for(budget_chars - total, snip, cfg), snip,
                                   query_text=q_text, cfg=cfg, q_tags=q_tags, rerank=True,
                                   stats=(stats["recall"] if stats is not None else None))
    if stats is not None:
        stats.update(_live_window_stats(turns, picked, total, recency_budget, budget_chars))
    return msgs, recalled, recent_ids

def _live_window_stats(turns: list, live: list, live_chars: int,
                       recency_budget: int, budget_chars: int) -> dict:
    """What the live window covered this turn, plus how far the story is from the CROSSOVER —
    the turn where it stops fitting live and recall becomes load-bearing.

    Worth reporting because the crossover is invisible from inside the app: recall goes from
    contributing nothing to carrying the past in a single turn, and the audit found every real
    campaign sitting on the near side of it with the lane never once exercised. `eta_turns` is
    None while the whole story still fits (nothing to predict yet — it IS all live)."""
    n_all = len(turns)
    n_live = len(live)
    per = (live_chars / n_live) if n_live else 0.0
    covers_all = n_live >= n_all
    return {
        "turns_total": n_all, "turns_live": n_live, "live_chars": live_chars,
        "chars_per_turn": round(per, 1), "recency_budget": recency_budget,
        "history_budget": budget_chars, "covers_whole_story": covers_all,
        "crossover_turn": int(recency_budget / per) if per else None,
        "eta_turns": (max(0, int(recency_budget / per) - n_all) if (per and covers_all) else None),
    }
