# craft.txt — what was lifted from v1 and what was cut (V1IN เฟส 5 · 2026-10-12)

Not loaded by the engine (layer() reads `<name>.txt` only). Source: `PulsarPrime_v1/Prompts/Narrator/Core/`.

| v1 | into craft.txt | note |
|---|---|---|
| 50 [2] length + senses every turn | [LENGTH] | as is |
| 60 [DESCRIPTION] | [DESCRIPTION] | + "richness from [FREE] only" · + talk stays carried by [DIALOGUE] |
| 50 [14] first appearance / first entry | [FIRST_SIGHT] | "from the cards only" · [FIRST_VISIT] is a new C line from the engine |
| 50 [5] natural dialogue | [SPEECH] | as is |
| 50 [8] [10] formatting | [FORMAT] | the '...' inner-voice clause stays in inner_voice.txt |
| 50 [SENTENCES] | [SENTENCES] | as is (pairs with the dash history guard, V1IN A4) |
| 30 [CLOSE_FRESH] | [CLOSE_FRESH] | "the plan's end is where you stop" (v2 [PLAN]) |
| 55 [NPC_BONDS] · 56 [COMPOSURE] | [SHOWN] | only "shown, never named, never a number" — the cns/stage walls already live in v2's [INTIMATE]/[R] lines |

Cut, and why:
- 50 [3-4] [6] [7] "NPCs act on their goals · a new beat may enter · the world evolves" — WHAT, not HOW: in v2 the Auditor
  decides it (Beat Plan). Moved as [INITIATIVE] into Auditor/core.txt. Letting the Narrator add beats breaks [FIXED].
- 50 [6] "close on an NPC doing something of their own" — the close's CONTENT is `beats.end` (Auditor); craft keeps only
  "write it fresh" ([CLOSE_FRESH]).
- 30 [PRIORITY] "enact the player's input first" — WHAT: Auditor `beats.start` ([BEATS] in Auditor/core.txt).
- 30 [INPUT_MODE] [NARRATION_MODE] — v2 has no reframe mode (C1 cut); the Auditor's act.size covers observation.
- 50 [1] [11] — already v2 [WALL] [VOICE].
- 50 [9] [12] [13] [15] [16] — OOC, tracker, time-skip, cutaway, DIRECTOR_NOTE: not v2 Narrator concerns.
