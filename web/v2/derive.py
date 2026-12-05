"""v2 1.3.3 · derived values — computed live, never stored (the rule spine_day_derive / age_lane taught).

A registry row names one: {"id": "body.pain", "derive": "pain_from_wounds", …}. Links may READ a
derived value; the checker refuses any link that writes one. Functions take (state, ctx, t_min) and
return a number or None (None = this owner does not have it — the link that reads it sleeps).

Phase 1 ships the mechanism; the real functions arrive with their phase (pain, weight, age: 3 · 5).
"""

DERIVE = {}


def register(name):
    def deco(fn):
        DERIVE[name] = fn
        return fn
    return deco


# ── phase 3 · the body: values derived from the wound list ──────────────────────────────────────
# The walker hands a state; bodies.walk_all attaches the actor's wound list as state["_body"] (in memory
# only — store.encode never writes it). No body attached (an example, an actor never hurt) = no wounds.
def _wounds(state):
    return ((state.get("_body") or {}).get("wounds")) or []


@register("pain_from_wounds")
def _pain(state, ctx, t_min):
    from .body import pain
    return pain(_wounds(state), t_min)


@register("bleed_from_wounds")
def _bleed(state, ctx, t_min):
    from .body import bleed_rate
    return bleed_rate(_wounds(state), t_min)


# ── 10-03 · muscle has a floor: the person's own normal (เจ้านาย: losing it all in 3 years "ไม่สมเหตุสมผล") ──────────
@register("muscle_over_base")
def _muscle_gap(state, ctx, t_min):
    """life.muscle − the person's normal: the start value of life.muscle through the layers (core → race → world →
    author). Ordinary life keeps the normal; only what training put above it fades, and only a bad body goes below."""
    from .values import num, start_value
    row = ctx.view.get("life.muscle")
    m = state["values"].get("life.muscle")
    if row is None or m is None:
        return None
    return num(m) - start_value(row)
