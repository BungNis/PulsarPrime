"""Location random encounters — the engine rolls the dice; the player keeps ≥70% quiet.

Self-contained leaf module (File-Structure Reorg F1, stage 1): depends only on the stdlib `random`.
The Auditor picks the biome/odds and narrates the result; it never decides whether one fires.
"""
import random

ENC_CAP      = 30   # hard ceiling on any location's encounter chance (always ≥70% quiet)
ENC_COOLDOWN = 3    # minimum turns between encounters so they stay rare

# Preset biome tables: chance(%) + weighted entries (weight, level, cue). Auditor may override per location.
# Cues are short ENGLISH hints — they are an instruction TO the Narrator, not final prose. The Narrator
# already narrates in the player's language, so an EN cue renders in the right language (Prompt-Audit #1:
# the old Thai-hardcoded table leaked Thai phrases into English campaigns = a cross-language correctness bug).
# Weights / levels / biome keys are unchanged; per-campaign loc["enc_table"] overrides still apply.
BIOME_ENCOUNTERS = {
    "forest":     {"chance": 25, "table": [
        (50, "ambient", "small animals dart past (rabbit/squirrel/bird)"),
        (28, "minor",   "a herd of herbivores forages nearby (deer/boar)"),
        (16, "threat",  "a predator appears and fixes its gaze on the PC (wolf/bear)"),
        (6,  "rare",    "something unnatural or a magical creature appears")]},
    "town":       {"chance": 12, "table": [
        (45, "ambient", "a bustling crowd, peddlers hawking their wares"),
        (30, "minor",   "a stranger approaches with news or an offer of work"),
        (18, "threat",  "a pickpocket or thug looking for trouble"),
        (7,  "rare",    "a public commotion (a brawl / an important announcement)")]},
    "road":       {"chance": 18, "table": [
        (45, "ambient", "travelers or a wagon train passing the other way"),
        (30, "minor",   "a peddler/pilgrim asks to travel together or trade news"),
        (20, "threat",  "highwaymen or a toll-extortion checkpoint lying in wait"),
        (5,  "rare",    "ruins or abandoned belongings by the roadside")]},
    "dungeon":    {"chance": 30, "table": [
        (35, "ambient", "sounds or signs that something lies deeper within"),
        (25, "minor",   "an old trap or a physical obstacle"),
        (30, "threat",  "a monster or guardian standing watch"),
        (10, "rare",    "a hidden chamber or concealed treasure")]},
    "wilderness": {"chance": 22, "table": [
        (45, "ambient", "wild animals passing in the distance"),
        (28, "minor",   "the weather or terrain shifts (stream/cliff/storm)"),
        (20, "threat",  "a predator or dangerous creature"),
        (7,  "rare",    "a survivor / an abandoned camp / something mysterious")]},
    "water":      {"chance": 15, "table": [
        (50, "ambient", "a school of fish or waterbirds, or the current shifts"),
        (30, "minor",   "another boat or fishermen passing by"),
        (15, "threat",  "a dangerous aquatic creature or rough wind and waves"),
        (5,  "rare",    "a shipwreck or something drifting on the water")]},
    "indoor":     {"chance": 8,  "table": [
        (55, "ambient", "a faint sound or slight movement inside the building"),
        (30, "minor",   "other people present come to interact"),
        (12, "threat",  "someone ill-intentioned or an unexpected incident indoors"),
        (3,  "rare",    "the discovery of something hidden")]},
    "default":    {"chance": 15, "table": [
        (55, "ambient", "a slight movement in the surroundings"),
        (30, "minor",   "people or animals coming into range"),
        (12, "threat",  "something potentially dangerous appears"),
        (3,  "rare",    "an intriguing anomaly")]},
}

def roll_encounter(loc: dict, index: dict, turn: int) -> str | None:
    """Engine-side dice for a location random encounter. Returns a Narrator cue or None. Honors a per-location chance (capped at ENC_CAP so the player keeps ≥70% quiet) and a cooldown so encounters stay rare. The Auditor only picks the biome/odds and narrates the result — it never decides whether one fires."""
    if not isinstance(loc, dict):
        return None
    preset = BIOME_ENCOUNTERS.get((loc.get("biome") or "default").lower(), BIOME_ENCOUNTERS["default"])
    chance = loc.get("enc_chance")
    if not isinstance(chance, int):
        chance = preset["chance"]
    chance = max(0, min(ENC_CAP, chance))
    if chance <= 0:
        return None
    last = index.get("last_encounter_turn")
    if isinstance(last, int) and turn - last < ENC_COOLDOWN:
        return None
    if random.randint(1, 100) > chance:                    # ≥70% of the time: nothing — player drives
        return None
    table = list(preset["table"]) + [tuple(x) for x in (loc.get("enc_table") or [])
                                     if isinstance(x, (list, tuple)) and len(x) == 3]
    total = sum(w for w, _, _ in table if isinstance(w, int))
    if total <= 0:
        return None
    r = random.randint(1, total); acc = 0
    for w, level, text in table:
        if not isinstance(w, int):
            continue
        acc += w
        if r <= acc:
            index["last_encounter_turn"] = turn
            return (f"RANDOM_ENCOUNTER[{level}]: {text} "
                    f"[directive: weave in naturally; the player still chooses how to respond]")
    return None
