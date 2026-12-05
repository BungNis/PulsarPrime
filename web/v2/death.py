"""v2 phase 3 · 3.7 — near death, the question, and the price of surviving.

    near_death(state, body)  → reason | None     hp ≤ HP_CRIT · a vital part critically hurt · sepsis
    pending                   _Durable/pending_turn.json — the paused turn (survives a reload, not an undo:
                              the undo route removes it, because the turn it waits for no longer exists)
    survive(...)              the automatic turn after "yes": time lost · bleeding stopped · hp to HP_WAKE ·
                              a permanent scar on the worst wound — every survival has at least one price (15.4)

Temperature (outside the survivable range) joins when there is a body temperature (phase 4 clothes · 6 weather).
"""
import json
from pathlib import Path

from . import body as B
from .scene import read, write

def vitals(race: str = "human") -> dict:
    """The race's own near-death numbers (races/<race>.json "vitals") — v1 HP_CRIT 10 · HP_WAKE 15 for humans."""
    from .bodies import rules, _known
    return (rules().registry.races.get(_known(race)) or {}).get("vitals") or {}
PENDING = ("_Durable", "pending_turn.json")
LOST_HOURS = {"severe": 12, "critical": (48, 72)}      # 3.7.4 · time lost to surviving, by the worst wound
AUTO_WAKE = "(ฟื้นขึ้นมา)"
AUTO_DEATH = "(สิ้นใจ)"


def near_death(state: dict, body: dict) -> str | None:
    v, vt = state["values"], vitals(state.get("race") or "human")
    hp = v.get(vt.get("hp"))
    if hp is not None and hp <= vt.get("crit", 0):
        return "hp"
    ps = B.parts()
    for w in body["wounds"]:
        if ps.get(w["part"], {}).get("vital") and w["sev"] == "critical":
            return f"vital:{w['part']}"
        if int(w.get("infect") or 0) >= 4:
            return "sepsis"
    return None


REASON_TH = {"hp": "เสียเลือด/ร่างกายทรุดจนใกล้ตาย", "sepsis": "ติดเชื้อในกระแสเลือด"}


def reason_th(reason: str) -> str:
    if reason.startswith("vital:"):
        return f"บาดเจ็บสาหัสที่{B.parts().get(reason[6:], {}).get('th', reason[6:])}"
    return REASON_TH.get(reason, reason)


# ── the paused turn ────────────────────────────────────────────────────────────────────────────
def pending(db, kind: str = "death") -> dict | None:
    """The paused turn of this kind — one file for both pauses (plan 0.5.1 keeps _Durable's names fixed): a near-death
    question has no `kind`, a time-skip window has kind "skip" (6C.3). A turn can wait for only one at a time."""
    p = read(Path(db).joinpath(*PENDING), None)
    return p if p and (p.get("kind") or "death") == kind else None


def set_pending(db, obj: dict):
    write(Path(db).joinpath(*PENDING), obj)


def clear_pending(db):
    Path(db).joinpath(*PENDING).unlink(missing_ok=True)


def helpers(save, here: str, attackers=()) -> list:
    """3.7.3 minimum: people here or next door who did not do this · an anonymous passer-by always."""
    near = set(save.present(here)) | set(save.eligible(here))
    out = [f"{a}={save.name(a)}" for a in sorted(near) if a not in attackers]
    return out + ["(คนเดินทางไม่มีชื่อ)"]


# ── the price of surviving (3.7.4) ─────────────────────────────────────────────────────────────
def survival_cost(body: dict, seed: str, turn: int) -> dict:
    ws = sorted(body["wounds"], key=lambda w: (B.SEV_ORDER.get(w["sev"], 9), w["id"]))
    worst = ws[0] if ws else None
    sev = worst["sev"] if worst else "severe"
    h = LOST_HOURS.get(sev, 12)
    if isinstance(h, tuple):
        h = h[0] + int(B.unit(seed, turn, "survive_hours") * (h[1] - h[0] + 1))
    return {"hours": int(h), "scar_part": worst["part"] if worst else None, "worst": worst["id"] if worst else None}


def apply_survival(db, aid: str, state: dict, body: dict, cost: dict, now_min: int):
    """Bleeding stopped (someone pressed and bound the wounds — not healed) · hp up to HP_WAKE · scar."""
    for w in body["wounds"]:
        if B.bleed_rate([w], now_min) > 0:
            # 🩸 first version: pressure + a dirty dressing (×0.25) — an internal wound kept bleeding 3/h through
            # the 12-72 h unconscious and walked the PC straight back into the question (death_test C6)
            for m in ("field_care", "bandage_dirty"):
                if m not in w["treat"]:
                    w["treat"].append(m)
            w.setdefault("bandage_min", now_min)
        if int(w.get("infect") or 0) >= 4:
            w["infect"] = 2                        # surviving sepsis means someone fought it back
        if B.parts().get(w["part"], {}).get("vital") and w["sev"] == "critical":
            w["sev"] = "severe"                    # …and a vital wound was brought back from the edge
    vt = vitals(state.get("race") or "human")
    hp = state["values"].get(vt.get("hp"))
    if hp is not None and hp < vt.get("wake", 0):
        state["values"][vt["hp"]] = type(hp)(vt["wake"])
    if cost.get("scar_part"):
        B.add_mark(db, aid, {"part": cost["scar_part"], "kind": "scar", "from": "survived", "t_min": now_min})
    B.save(db, aid, body)


def cared_for(state: dict):
    """After the lost hours: someone fed and watered the unconscious PC, and they wake above the edge."""
    from fractions import Fraction
    v, vt = state["values"], vitals(state.get("race") or "human")
    for k, floor in (vt.get("care_floor") or {}).items():
        if k in v and v[k] < floor:
            v[k] = Fraction(floor)
    hp = vt.get("hp")
    if hp in v and v[hp] < vt.get("wake", 0):
        v[hp] = Fraction(vt["wake"])
    if vt.get("asleep") in v:
        v[vt["asleep"]] = False
