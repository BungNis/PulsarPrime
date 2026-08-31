"""Per-model tuning profiles — baseline + delta (registry v1, 2026-07-24).

The engine's current behaviour is the BASELINE (tuned on a grok narrator + a deepseek auditor). A
profile records ONLY where a specific model must differ from that baseline — resolved by model name
when the model is detected in use. A model with no profile falls back to baseline: it still plays, it
just doesn't get the extra tuning yet. Adding support for a model = adding one profile here.

Why a registry: the per-model quirks were scattered (reasoning-off lived in a tuple by app.normalize_
payload, the window in context.py, chars/token in calibration, temperatures hard-coded per call site).
This is the single place that answers "how do we drive THIS model?" so the next model is one edit.

Scope of v1 (เคาะแล้ว — see ui/System_Reports/Model_Profile_Registry_Plan_2026-07-24.md):
  B2 reasoning_off · B10 payload_fields · B3 chars_per_token_hint · B5 max_tokens ·
  B6 capabilities · B7 field_quirks.  (B1 window stays owned by context.py — a profile only points
  at it.)  B4 prompt-cache reorder = phase 1.5; B8 temperature / B9 reasoning-per-task / B11 timeout
  = phase 2 (need A/B first). Windows: see engine/context.py MODEL_CTX.

Depends only on the stdlib → importable by app.py with no cycles.
"""

# ── DeepSeek V4 family (flash / pro; DeepSeek-direct bare name AND OpenRouter slug) ───────────────
# First fully-supported model. Tuned from measurement in this repo (Model_Eval_v4flash_2026-07-23,
# Model_Calibration.json) — not guessed.
_DEEPSEEK_V4 = {
    # B2 — v4 turns reasoning ON just because we named it, which eats max_tokens and slows every turn
    # (measured: first streamed char 0.8s→2.7s). Pin it off. A payload that already carries a mode wins.
    "reasoning_off": True,
    # B10 — BOTH field names go out: the route decides which is read (DeepSeek-direct honours `thinking`;
    # an OpenRouter upstream honours `reasoning`). Sending both is additive and was verified on each.
    "payload_fields": {"thinking": {"type": "disabled"}, "reasoning": {"enabled": False}},
    # B3 — measured chars/token (515 calls). Used only until this model has enough calibration samples of
    # its own; once it does, the live-measured ratio wins (this is just a better starting point than 1.6).
    "chars_per_token_hint": 2.931,
    # B6 — declared capabilities. json_object is honoured well (eval: JSON was exact), unlike some models
    # (GLM broke). Lets a future fallback skip prompt-JSON only for models that need it — baseline still
    # sends response_format for everyone, so declaring this changes nothing today.
    "capabilities": {"json_object": True, "streaming": True, "thai": True},
    # B7 — v4 emits important_notes as a STRING (grok emits a list). app._as_text already copes; recorded
    # here so the quirk is discoverable rather than folklore.
    "field_quirks": {"important_notes": "string"},
    # B5 — output ceiling / runaway guard. Deliberately generous: the largest real narrator output measured
    # here is ~1,005 tokens and auditor JSON ~1,700; 12,288 is ~7x that, so it CANNOT truncate a legitimate
    # turn — it only stops a wedged model from billing an unbounded reply. (Role-split caps = a later
    # refinement; one safe ceiling keeps v1's wiring to a single seam.)
    "max_tokens": 12288,
    # B4 (phase 1.5) — DeepSeek does AUTOMATIC prefix caching: a request's input is billed cheap
    # (~1/10–1/50) for the longest prefix, FROM TOKEN 0, identical to a previous request (a mid-input
    # match does not count). So the model benefits when the STABLE bulk (core prompt, canon, history)
    # sits first and the per-turn VOLATILE bits (player_input, this turn's directives) sit last. This
    # flag says "reorder for a stable prefix pays off on me"; the reorder itself is gated behind
    # cfg["cache_prefix_order"] (default off) until measured. Non-caching models leave it unset.
    #
    # ⚠️ MEASURED LIMIT (2026-07-29) — read before betting on this again. The cache serves a request
    # whose cached ENTRY is wholly a prefix of it: append one message to a just-sent prompt and the
    # whole thing hits (27,520/27,528 tokens). It does NOT serve a partial overlap, where the cached
    # entry continues differently from the new request — that earns only the always-hot head (~6k
    # tokens). Consecutive PLAY turns are exactly that partial-overlap shape, because the narrator's
    # history grows in the middle of the prompt. Hence reordering the narrator's blocks changes the
    # cache-hit by nothing (A/B, 4 fresh turn pairs: ~15% either way) even though it does raise the
    # identical leading prefix from 20.5% to 73.0%. This flag stays True because the AUDITOR's much
    # smaller, near-stable prompt does profit; do not extrapolate it to the narrator without a probe.
    "stable_prefix": True,
    # B4b — this model reports prefix-cache accounting on a STREAMED reply when asked for it
    # (`stream_options.include_usage`), which is the only way to see the narrator's cache behaviour:
    # narrate() streams, so it never had a usage body to read. Gated per-model because the field is
    # not universal and a provider that rejects an unknown key would fail the narration outright.
    "stream_usage": True,
}

# Registry: exact model names → profile. Prefix rules below catch whole families (incl. future variants),
# preserving the old REASONING_DEFAULT_ON prefix match exactly.
PROFILES = {
    "deepseek-v4-flash": _DEEPSEEK_V4, "deepseek/deepseek-v4-flash": _DEEPSEEK_V4,
    "deepseek-v4-pro":   _DEEPSEEK_V4, "deepseek/deepseek-v4-pro":   _DEEPSEEK_V4,
}
_PREFIX_RULES = (("deepseek/deepseek-v4", _DEEPSEEK_V4), ("deepseek-v4", _DEEPSEEK_V4))


def profile_for(model: str) -> dict:
    """The tuning profile for a model name, or {} (pure baseline) when the model isn't supported yet.
    Exact match first, then a family-prefix rule (so a new deepseek-v4-* variant is covered)."""
    m = (model or "").strip()
    if m in PROFILES:
        return PROFILES[m]
    for pre, prof in _PREFIX_RULES:
        if m.startswith(pre):
            return prof
    return {}


# ── Accessors (all baseline-safe: return falsy/None when the model has no profile) ───────────────
def reasoning_off(model: str) -> bool:
    return bool(profile_for(model).get("reasoning_off"))

def payload_fields(model: str) -> dict:
    return profile_for(model).get("payload_fields") or {}

def chars_per_token_hint(model: str):
    return profile_for(model).get("chars_per_token_hint")

def max_tokens(model: str):
    return profile_for(model).get("max_tokens")

def capability(model: str, name: str):
    return (profile_for(model).get("capabilities") or {}).get(name)

def field_quirk(model: str, field: str):
    return (profile_for(model).get("field_quirks") or {}).get(field)

def stream_usage(model: str) -> bool:
    """True when a streamed reply from this model can carry `usage` (so cache accounting is visible)."""
    return bool(profile_for(model).get("stream_usage"))

def stable_prefix(model: str) -> bool:
    """True when this model does prefix caching that a stable-prefix message order pays off on (B4)."""
    return bool(profile_for(model).get("stable_prefix"))
