"""`power` — someone uses a special power this turn (phase 6 · 6E · แผนสเตตัสมาตรฐาน 14).

    who · id (a power from [POWERS] that `who` holds and is ready) · target (a person — sense mind · act · talk) ·
    to (a place — move warp) · form (form shift: the shape, or "" to return)

The machine checks the cost and the rest, rolls the target's resistance, and OPENS what it already holds with its source
(the real feeling · the cards ahead · who is behind the wall) for the Narrator — the plan never invents what a power
shows. On the PC: what the player typed and the body only — never a feeling. Offered only where powers exist.
"""
T = "power"
PROMPT_LINE = ("a special power used THIS turn (only one listed ready in [POWERS] for that person): who, id, target (a person, "
               "for sense mind / act / talk), to (a known place within range, for move warp · the room beside, for move phase), "
               "form (form shift; \"\" = back) — "
               "the engine decides if it works and tells the Narrator what it shows; never write what it reveals yourself")
EXAMPLE = {"t": "power", "who": "pc", "id": "read_mind", "target": "marta"}


def offered(save) -> bool:
    from ... import powers as P
    return bool(P.all_(save.db)) and bool(P.holders(save))


def schema():
    return {"who": ("actor",), "id": ("text", 40), "target": ("opt_actor",), "to": ("opt_place",), "form": ("opt_text", 40)}


def validate(ev, bc):
    from ... import powers as P, atlas
    s = bc.save
    if not offered(s):
        return "this world has no powers"
    who, pid = ev["who"], ev["id"]
    p = P.get(s.db, pid)
    if not p or not P.has(s, who, pid):
        return f"{who} has no power {pid!r}"
    if not P.usable(s.db, pid):
        return f"{pid}: a part the engine does not know (the author must check it)"
    if not bc.in_scene(who):
        return f"{who} is not here"
    why = P.ready(s.db, who, pid, bc.now_min)
    if why:
        return why
    if bc.claimed("power", who):
        return "one power per person per turn"
    part, kind = p["part"], p["kind"]
    if part in ("sense", "act") and kind != "future" and kind != "through":
        if not ev.get("target") or not bc.in_scene(ev["target"]) or ev["target"] == who:
            return f"{pid} needs a target here"
    if part == "talk":
        t = ev.get("target")
        if not t or t == who or t not in s.actors and t != "pc":
            return "talk needs a target"
        m = atlas.reach(s, s.where(who) or bc.here, who=who, t_min=bc.now_min, gates=False).get(s.where(t))
        if m is None or m > int(p.get("range_min") or 0):
            return f"{t} is out of {pid}'s range"
    if part == "move" and kind == "phase":              # PEEK P4 · through the wall: only into a room beside this one
        from ... import lewd as L
        to = ev.get("to")
        par = L._parent(s, bc.here)
        if not to or to == bc.here or not ((par and L._parent(s, to) == par) or L._parent(s, to) == bc.here
                                           or to == par):
            return f"{pid} goes only through a wall into a room beside this one"
        return None
    if part == "move":
        to = ev.get("to")
        if not to:
            return "warp needs to"
        if who == "pc" and not atlas.pc_knows_place(s, to):
            return f"the PC does not know {to}"
        m = atlas.reach(s, bc.here, who=who, t_min=bc.now_min, gates=False).get(to)
        if m is None or m > int(p.get("range_min") or 0) or to == bc.here:
            return f"{to} is out of {pid}'s range"
    if part == "form":
        f = ev.get("form") or ""
        if f and f not in (p.get("forms") or {}):
            return f"{pid} has no shape {f!r}"
    return None


def claim(ev, bc):
    bc.claim("power", ev["who"], True)
    if ev.get("to"):
        bc.claim("move", ev["who"], ev["to"])


def apply(ev, bc):
    from ... import powers as P
    p = P.get(bc.save.db, ev["id"])
    ops = [("power", ev)]
    if p["part"] == "move":
        ops.append(("where", ev["who"], ev["to"]))
    return ops


def narr(ev, bc):
    return None          # what the power showed is the machine's line at ④ ([POWER])
