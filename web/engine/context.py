"""Context window + budget allocator — the per-model "how much can this core hold, and how much
should it actually spend" brain (extracted 2026-07-24).

Two numbers, kept separate on purpose:

  • WINDOW  — the model's TRUE context ceiling (tokens). A prompt must never cross it or the
              provider truncates mid-scene. This is per MODEL, taken from the vendor: a core
              running deepseek-v4-flash has ~1,048,576; grok-4.20 has ~2,000,000. The old flat
              per-provider guess (128k for every deepseek/openrouter model alike) threw away
              85–95% of that and made the `fits` check meaningless on the big models.

  • TARGET  — how much of the window we AIM to fill each turn. A huge window does not make filling
              it free: a 1–2M-token prompt every turn is slow and expensive. The target bounds
              cost/latency; recall covers whatever falls outside the live window the target buys.
              It defaults to the envelope the app was tuned at (~128k → STATUS: bounded, ~50% of
              128k ≈ 99k tok/turn across both cores) and is raised per campaign, on purpose, with
              eyes open — one number, not a rewrite.

Narrator and Auditor each resolve their OWN model here, so a dual core split across two models
(e.g. a grok narrator + a deepseek auditor) sizes each side independently.

Depends only on the stdlib → importable by app.py with no cycles. Every engine-specific input
(core-prompt length, measured chars/token, per-block demand, the fixed scaffolding size) is passed
in by the caller; this module never touches the disk or the network.
"""

# ── Per-model context windows (tokens) — verified from vendor docs 2026-07-24 ─────────────────
# Keyed by the model name exactly as it appears in Settings. Both the DeepSeek-direct bare name and
# the OpenRouter slashed slug map to the same window. An unknown model falls through to the
# per-provider table, then to a deliberately small default (guessing high overflows silently).
MODEL_CTX = {
    # DeepSeek V4 family: 1,048,576-token window (vendor docs; OpenRouter lists 1M for v4-flash)
    "deepseek-v4-flash": 1_048_576, "deepseek/deepseek-v4-flash": 1_048_576,
    "deepseek-v4-pro":   1_048_576, "deepseek/deepseek-v4-pro":   1_048_576,
    # DeepSeek V3 / chat / reasoner: 128k
    "deepseek-chat":       128_000, "deepseek-reasoner":          128_000,
    "deepseek/deepseek-chat": 128_000,
    # xAI Grok 4.20: 2,000,000-token window (all variants); 4.3 is 256k
    "x-ai/grok-4.20":    2_000_000, "grok-4.20":                  2_000_000,
    "x-ai/grok-4.3":       256_000, "grok-4.3":                     256_000,
}

# Per-provider fallback when the exact model isn't in the table above (theme comes from the URL).
PROVIDER_CTX = {"deepseek": 128_000, "openai": 128_000, "groq": 8_000,
                "openrouter": 128_000, "ollama": 8_000}

UNKNOWN_TOKENS = 16_000    # a model we can't identify at all: assume small. Guessing high overflows
                           # silently mid-turn; guessing low only makes the prompt leaner.

# Default per-turn spend ceiling (tokens). Keeps the cost/latency envelope the app was tuned at even
# though the TRUE window above is now known and used as the hard ceiling. Override per campaign via
# cfg["ctx_usage_target_tokens"] to actually exploit a 1–2M window (DeepSeek cache-hit makes a large,
# stable prefix cheap — that is when raising this pays for itself).
USAGE_TARGET_DEFAULT = 128_000


def resolve_window(model: str = "", theme: str = "", explicit=None) -> int:
    """The model's true context ceiling (tokens). Explicit override wins (an author who pinned a
    number keeps it), then the per-model table, then the per-provider fallback, then the small
    unknown-model default."""
    if explicit:
        return int(explicit)
    m = (model or "").strip()
    if m in MODEL_CTX:
        return MODEL_CTX[m]
    return int(PROVIDER_CTX.get((theme or "").strip(), 0) or UNKNOWN_TOKENS)


def usage_target(window: int, cfg: dict = None) -> int:
    """Tokens to actually AIM to fill this turn: the smaller of the true window and the cost-bounding
    target. Never above the window, never below 1. This is the knob that turns a big window into
    more live history — resolve_window says what's possible, this says how much of it we spend."""
    cfg = cfg or {}
    tgt = cfg.get("ctx_usage_target_tokens") or USAGE_TARGET_DEFAULT
    return max(1, min(int(window), int(tgt)))


# ── Budget allocation ─────────────────────────────────────────────────────────────────────────
# How the spendable window is split once the untouchable parts are reserved. These are shares of what
# is LEFT, not of the whole window, so every model gets the same SHAPE of prompt — a small model gets
# a smaller version of the same thing rather than a differently-broken one.
SHARES = {"history": 0.62, "canon": 0.20, "digest": 0.11, "reference": 0.05}
FLOORS = {"history": 1500, "canon": 400, "digest": 0, "reference": 0}   # digest/reference skippable
HEADROOM = 0.20        # left unallocated so a turn where every block fills at once still fits
DEMAND_GROWTH = 0.30   # headroom on a measured demand (the worldbook gains entries as the story runs)
DEMAND_MIN    = 4000   # floor for that headroom, so a small campaign still has room to grow


def allocate(window_tokens: int, target_tokens: int, cpt: float, fixed_chars: int,
             demand: dict = None, cfg: dict = None) -> dict:
    """Char budgets for every block a core assembles.

    `spendable` derives from the TARGET (the cost bound), not the full window — but the true
    `window_tokens` is what the fit check is measured against, so a model that genuinely cannot hold
    the minimum is still flagged. CTX_SHARES is the CEILING for each block, not its allocation: a
    block that can say how much it needs (see caller's demand) takes that much plus room to grow, and
    everything left over goes to history — the one block that is never "full", since more room there
    means a longer live window and more recalled turns.

    With target == window and no demand this reproduces the previous in-app numbers exactly."""
    cfg = cfg or {}
    total_target = int(target_tokens * cpt)                 # chars we aim to fill this turn
    spendable = max(0, int((total_target - fixed_chars) * (1.0 - HEADROOM)))
    out = {}
    for name, share in SHARES.items():
        ceiling = max(FLOORS.get(name, 0), int(spendable * share))
        want    = (demand or {}).get(name)
        if want is not None and name != "history":
            want = int(want * (1.0 + DEMAND_GROWTH)) + DEMAND_MIN
            ceiling = max(FLOORS.get(name, 0), min(ceiling, want))
        out[name] = ceiling
    # explicit block overrides (unchanged Settings knobs keep working)
    for name, key in (("history", "history_budget_chars"), ("canon", "canon_budget_chars"),
                      ("digest", "story_digest_chars"), ("reference", "reference_budget_chars")):
        if cfg.get(key):
            out[name] = int(cfg[key])
    # whatever the other blocks did not claim belongs to history (unspent context is worth nothing)
    if demand and not cfg.get("history_budget_chars"):
        others = sum(v for n, v in out.items() if n != "history")
        out["history"] = max(out["history"], spendable - others)
    out["spendable"]     = spendable
    out["ctx_tokens"]    = int(window_tokens)               # TRUE window (fit check / reporting)
    out["target_tokens"] = int(target_tokens)
    # Fit is measured against the true window, not the target: the floors are a courtesy — on a window
    # this small they get written anyway and the request overflows at the provider.
    peak = fixed_chars + sum(out[n] for n in SHARES)
    out["fits"] = peak <= int(window_tokens * cpt)
    out["_peak_chars"] = peak                               # for the caller's one-time warning
    return out
