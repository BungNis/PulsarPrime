"""v2 2.3 ⑦ · the last net of "first seen, then locked" — riding the v1 Tagger call (it reads the prose
every turn already, so this costs a few output tokens, not a call: pulsarprime_narr_time).

The Auditor fills open slots BEFORE the prose (④). What the Narrator still added on its own to a slot
that was open — the guard's hair it described anyway — is reported here and locked, so the next turn
treats it as a fact instead of inventing it a second, different way.

The write lands through the epoch guard (phase 0 0.5.3): the Tagger runs after the reply, and a turn
undone in the meantime must not get a fill from a story that no longer exists.
"""
from .scene import Save, FILL_MAX_CH, GEN_SLOTS


def prompt(open_slots: dict) -> str:
    """Extra system line for the v2 Tagger — only when some slot is open. {owner: [slot, …]}."""
    if not open_slots:
        return ""
    rows = "; ".join(f"{o}: {','.join(s)}" for o, s in sorted(open_slots.items()))
    gloss = (" (about = who they are / their past; face = their face; narr = the word the narration calls them by)"
             if any(x in GEN_SLOTS for v in open_slots.values() for x in v) else "")      # NPCGEN N3
    return ("[V2_FILLS] Third job. These details are still OPEN (never set): " + rows + gloss + ". If narrator_output "
            "STATES one of them outright (a concrete description, not a guess or a comparison), report it as "
            '"fills":[{"who":"<owner exactly as listed>","slot":"<slot>","v":"<the value, short, as written>"}]. '
            'Nothing stated → "fills":[]. Never report a slot that is not listed.')


def take(db, fills, open_slots: dict, turn: int) -> list:
    """Validate the Tagger's fills against what is STILL open now, and lock them. Returns what was locked.
    The caller runs this inside bg_write_guard."""
    save = Save(db)
    done = []
    for f in fills if isinstance(fills, list) else []:
        if not isinstance(f, dict):
            continue
        who, slot, v = str(f.get("who") or ""), str(f.get("slot") or ""), str(f.get("v") or "").strip()
        if not v or len(v) > FILL_MAX_CH or slot not in (open_slots.get(who) or []):
            continue
        if save.slot_value(who, slot):          # the Auditor or an earlier net got there first
            continue
        save.set_fill(who, slot, v, turn, "tagger")
        done.append({"who": who, "slot": slot, "v": v})
    return done


# ── 5B · who said each line (the Tagger reads the prose anyway — a few output tokens, not a call) ─────────────
# Heuristic attribution topped out at 67% on 27 held-out lines (speakers are named by role, by pronoun, or not at all
# in Thai prose), so the reading is given to the model that already reads the turn; the COUNTING of endings and
# self-words against each card stays in code (speech.check_lines).
def speakers_prompt(quotes: list, cast: dict) -> str:
    """quotes: [line, …] in prose order · cast: {id: "how they appear (name · role · looks)"} incl. "pc"."""
    if not quotes:
        return ""
    who = "; ".join(f"{a} = {d}" for a, d in cast.items())
    q = " ".join(f"[{i + 1}] {l[:60]}" for i, l in enumerate(quotes))
    return ("[V2_SPEAKERS] Fourth job. The quoted lines of narrator_output, numbered in order: " + q + ". People: " + who +
            ". For EACH number say who speaks it, as the id written BEFORE '=' (never the name): \"speakers\":[{\"n\":1,\"who\":\"<id, or ? if you cannot tell>\"},…]. "
            "Judge only from narrator_output (who is described speaking, answering, or addressed by whom).")


def take_speakers(llm: dict, quotes: list, cast: dict = None) -> list:
    """→ [who or None] aligned with quotes. The model sometimes answers with the person's NAME instead of the id
    (probe 2026-10-02: 16 of 16 'misses' were the right person by name) — a name found in the cast line maps back."""
    out = [None] * len(quotes)
    cast = cast or {}
    for x in (llm or {}).get("speakers") or []:
        try:
            n = int(x.get("n")) - 1
        except (TypeError, ValueError, AttributeError):
            continue
        w = str(x.get("who") or "").strip()
        if w and w not in cast and cast:
            w = next((a for a, d in cast.items() if w in d.split(", ")[0] or d.startswith(w) or f"real name {w}" in d), w)
        if 0 <= n < len(quotes) and w and w != "?":
            out[n] = w
    return out
