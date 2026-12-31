"""FARPLACE 12-29 — who came along on a long journey, and stays with the PC until they are home again.

    Turn/trip.json   {"with": [ids]}

A friend who took the train to Paris with the PC was walked back to his own school by his timetable before the train arrived: an
off-screen walk only knows the week he has at home. From a journey of hours on, whoever went along keeps within reach of the PC
through every off-screen walk; once their own home (or bed) is within FAR minutes again, or the PC makes a long journey without
them, they are free and the timetable is theirs again.
"""
from . import atlas
from .scene import read, write, PC

FP = ("Turn", "trip.json")
FAR = 240                                                # minutes: the same reach as skipper.bring


def who(save) -> list:
    d = read(save.db.joinpath(*FP), {}) or {}
    return [a for a in d.get("with") or [] if a in save.actors] if isinstance(d.get("with"), list) else []


def start(save, people):
    """A long journey begins: exactly these go along (nobody = whoever came on an earlier one is left where they are)."""
    people = sorted(a for a in set(people) if a in save.actors and a != PC)
    if people or who(save):
        write(save.db.joinpath(*FP), {"with": people})


def _near(save, a, b, aid, t_min) -> bool:
    if a == b:
        return True
    if a not in save.places or b not in save.places:
        return False
    w = atlas.find(save, a, b, who=aid, t_min=t_min, _free=True)
    return bool(w.get("ok")) and int(w.get("min") or 0) <= FAR


def before(save) -> dict:
    return {a: save.where(a) for a in who(save)}


def keep(save, was: dict, t_min: int):
    """After an off-screen walk: a companion whose timetable took them out of reach is back where they were beside the PC."""
    from . import lifecycle as LC, routine as R
    if not was:
        return
    here, left = save.here(), []
    for a, p in was.items():
        if LC.is_dead(save.db, a):
            continue
        home = R.place_for(save, a, "sleep") or (save.actors.get(a) or {}).get("home")
        if _near(save, here, home, a, t_min):
            continue                                     # home again
        left.append(a)
        if not _near(save, here, save.where(a), a, t_min):
            save.set_where(a, p if _near(save, here, p, a, t_min) else here)
    if sorted(left) != sorted(was):
        write(save.db.joinpath(*FP), {"with": sorted(left)})
