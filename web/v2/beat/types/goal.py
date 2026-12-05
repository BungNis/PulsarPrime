"""`goal` — after a big event in someone's life (the [MIND] line says `life`), they set themselves a goal: the KIND
from the catalog (never free text — lesson plan_meta.min 0/18), toward whom. The machine builds the steps and walks
them; the AI never counts hours or money (phase 5 5D.4 · แผน NPC มาตรฐาน 5.4)."""
from ... import goals as G

T = "goal"
PROMPT_LINE = ("someone (never pc) sets a goal of their own THIS turn after something big happened to them ([MIND] life) — the "
               "kind from the list; to = the person it is about; n only for save_money; the machine builds and walks the steps")
EXAMPLE = {"t": "goal", "who": "gerd", "kind": "keep_away", "to": "pip", "why": "ไม่อยากเจอหน้าพิปอีก"}


def schema():
    return {"who": ("actor",), "kind": ("enum", sorted(G.table()["kinds"])), "to": ("opt_actor",),
            "n": ("opt_int", 100000), "why": ("opt_text", 120)}


def validate(ev, bc):
    if ev["who"] == "pc":
        return "the PC's goals are the player's"
    if not bc.in_scene(ev["who"]):
        return f"{ev['who']} is not in the scene"
    tpl = G.table()["kinds"][ev["kind"]]
    needs = {n for s in tpl["steps"] for n in G.table()["steps"][s[0]]["needs"]}
    if "who" in needs and not ev.get("to"):
        return f"{ev['kind']} needs `to` (who it is about)"
    if ev.get("to") == ev["who"]:
        return "a goal about oneself"
    if "n" in needs and not ev.get("n") and not any(len(s) > 1 for s in tpl["steps"]):
        return f"{ev['kind']} needs n"
    if bc.claimed("goal", ev["who"]):
        return f"{ev['who']} already sets a goal this turn"
    return None


def claim(ev, bc):
    bc.claim("goal", ev["who"], ev["kind"])


def apply(ev, bc):
    return [("goal", ev)]


def narr(ev, bc):
    return None            # a resolve is shown by what they do, not announced
