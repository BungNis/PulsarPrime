"""`name` — a child born in play gets their name (5F.2): the AI names an NPC's child when a parent is in the scene; the
PC's child is named only by the player's own line (the label then carries the name the player gave)."""
T = "name"
PROMPT_LINE = ("a newborn listed in [NAMES] is given a name THIS turn — for the PC's child only the name the player "
               "typed; for an NPC's child the parents' choice, fitting the world")
EXAMPLE = {"t": "name", "who": "child_marta_1", "name": "เอลีส"}


def schema():
    return {"who": ("actor",), "name": ("text", 40)}


def validate(ev, bc):
    card = bc.save.actors.get(ev["who"]) or {}
    if not card.get("needs_name"):
        return f"{ev['who']} already has a name"
    if card["needs_name"] == "player" and ev["name"] not in getattr(bc, "player_input", ""):
        return "the PC's child is named by the player's own words"
    return None


def apply(ev, bc):
    return [("name", ev)]


def narr(ev, bc):
    return f"เด็กคนนั้นได้ชื่อว่า {ev['name']}"
