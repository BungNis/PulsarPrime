"""`sex` — an intimate act between two people in the scene THIS turn (mature campaigns only · phase 5 5F.1): WHAT
happened — the act from the catalog, the partner's consent, who reached a peak. Never a number: the machine moves the
meters and every axis by the tables (lesson ความเสื่อม: 'how much' was read as 'do not send')."""
from ... import intim as IN
from ... import poses as PO

T = "sex"
MATURE = True
_PROMPT_LINE = ("an intimate act between two ADULTS here THIS turn (mature layer · only people listed in [INTIMACY]; a minor "
               "is never part of it, in any way) — who = the one DOING it (whose hands, mouth or body acts: she strokes "
               "him → who=her), with = the one it is done to — a MOUTH act (oral, rim): who = whose MOUTH it is, even when the "
               "other holds their head or thrusts into it (then lead = the other: he pushes into her mouth → who=her, "
               "with=him, lead=him); who and with may BOTH be people other than the PC — two people here acting on each "
               "other is the same label, and the engine checks both of them (age · consent · the ladder); act from "
               "the list, consent = the partner's: willing | pressed (gave in to being told) | forced (done to them against "
               "their will — saying no/stop while it goes on is forced) | resisted (ONLY when they actually stopped it: "
               "pushed free, it did not happen) | asleep (they are asleep through it — [ASLEEP] · they neither agree nor refuse); peak = who you PLAN to climax this turn (who | with | both | none) — the plan's intent only, a suggestion the Narrator may follow or not. A sex worker (marked in "
               "[INTIMACY]) paid with a trade label this turn needs no ladder. The engine checks the "
               "ladder and consent ([INTIMACY]) and moves every meter itself. cause (optional) = what drives it this "
               "turn, from the trigger list (e.g. commanded, gazed) — send it when it is one on a card's ขึ้นเมื่อ/ดับเมื่อ. "
               "ACT = the most specific row that is true (a hand on his cock is hand, not touch; her mouth on it is oral). "
               "lead (optional) = who sets the pace when that is not the doer (she rides him: lead=her). into (optional) "
               "= who is entered, only when the bodies alone do not say it (a toy, fingers, two of the same sex). Several "
               "acts at once: one label per act — the same pair may send up to {N} different acts this turn, and a "
               "group is one label per pair per act (three people = up to three pairs); solo: who = with = that person. "
               "POSES (optional, see [POSITIONS]): pose = how the bodies are arranged, an id from [POSITIONS] — send it "
               "whenever the arrangement is known, every turn it goes on (a group pose: the same id on each pair's label); "
               "a pose the player named is LOCKED there — send that one; when the player DESCRIBED the arrangement in "
               "their own words, send the CLOSEST pose id with pose_by=player, and when nothing in the list is close send "
               "no pose and pose_free = the player's arrangement in a few English words · mods = comma list of how (fast, rough, quiet, "
               "condom, blindfold …) · on = what they are on/against (a word for the thing: bed, desk, wall) — on_h = its "
               "height in cm ONLY when it is a thing [POSITIONS] does not list · at = where a climax that spills lands "
               "(inside | in_condom | pull_out | back | buttocks | thighs | chest | face | mouth | hair | hands | elsewhere), "
               "only on a label with a peak · near_who / near_with = YOUR reading of how near each body is to finishing "
               "after THIS turn, from the scene, the act and their card: cold (not building) | rising (building) | near "
               "(close — the body shows it) | edge (could go any moment). Send both on every sex label — it is "
               "your reading of the scene NOW, cold means this body cannot finish this turn. The machine keeps the number — your "
               "stage is what it reads. order_who / order_with (optional) = what the player's line ORDERS for that body this turn, "
               "by its meaning: hold (keep them from finishing) | finish (they are told to finish now); send nothing when the line "
               "orders neither. condom (optional) = on | off | broke: whether the penetrating male wears a condom right now, from the "
               "story so far and this line (broke = it tore in the story); send nothing when it did not change. "
               "intent = what the moment is, by [SCENE_KIND]: affection (a hug, a hand held, a kiss of greeting, thanks or a vow, "
               "comfort — nobody here means it sexually: no body moves) | sexual (someone began it meaning it sexually, "
               "whether or not the other wants it). Send it on every flirt, hold, kiss and touch; unclear = affection")
EXAMPLE = {"t": "sex", "who": "marta", "with": "pc", "act": "hand", "intent": "sexual", "consent": "willing", "peak": "none", "lead": "marta",
           "near_who": "rising", "near_with": "rising", "order_who": "hold", "condom": "on"}


def schema():
    return {"who": ("actor",), "with": ("actor",), "act": ("enum", sorted(IN.acts())),
            "consent": ("enum", ["willing", "pressed", "forced", "resisted", "asleep"]), "peak": ("opt_enum", ["who", "with", "both", "none"]),
            "intent": ("opt_enum", INTENT),               # TRUEHEART 12-27 · affection moves no body
            "cause": ("opt_enum", IN.trigger_ids()), "lead": ("opt_actor",), "into": ("opt_actor",),
            "pose": ("opt_text", 60), "mods": ("opt_text", 160), "on": ("opt_text", 40), "on_h": ("opt_int", 400),
            "at": ("opt_enum", PO.finish_ids()), "pose_by": ("opt_enum", ["player"]), "pose_free": ("opt_text", 160),
            "near_who": ("opt_enum", NEAR), "near_with": ("opt_enum", NEAR),     # PEAKINFER 12-05
            "order_who": ("opt_enum", ORDER), "order_with": ("opt_enum", ORDER),   # FB9 F1 · the player's order, by meaning
            "condom": ("opt_enum", ["on", "off", "broke"])}


INTENT = ["affection", "sexual"]
NEAR = ["cold", "rising", "near", "edge"]
ORDER = ["hold", "finish"]


def per_pair() -> int:
    return int((IN.table().get("multi") or {}).get("acts_per_pair") or 1)


def fix(ev):
    """ACTS · an alias the model sent ('handjob', 'blowjob') becomes its row's id before the enum check."""
    if isinstance(ev, dict) and ev.get("act") is not None:
        aid = IN.act_id(ev["act"])
        if aid:
            ev["act"] = aid
    if isinstance(ev, dict):
        pk = ev.get("peak")                                # POSES live K5 (10-19): peak "pc" — a person, not a side —
        if isinstance(pk, list):                           # threw the whole label away (the climax, the pose, where it landed)
            pk = "both" if set(pk) >= {ev.get("who"), ev.get("with")} else (pk[0] if len(pk) == 1 else pk)
        if isinstance(pk, str) and pk not in ("who", "with", "both", "none"):
            ev["peak"] = "who" if pk == ev.get("who") else "with" if pk == ev.get("with") else pk
        else:
            ev["peak"] = pk if pk is not None else ev.get("peak")
        if ev.get("peak") is None:
            ev.pop("peak", None)
        if isinstance(ev.get("mods"), list):                # POSES · a list is fine — the field is text for the check
            ev["mods"] = ",".join(str(x) for x in ev["mods"])
        if ev.get("at") is not None and ev["at"] not in PO.finish_ids():
            ev.pop("at")                                   # an unknown landing is not a reason to lose the act
        h = ev.get("on_h")
        if h is not None and not (isinstance(h, int) and not isinstance(h, bool) or str(h).strip().isdigit()) or h is not None and not 1 <= int(h) <= 400:
            ev.pop("on_h")
        for k in ("near_who", "near_with"):                  # PEAKINFER · a Thai word or an odd case is still the stage
            if ev.get(k) is not None:
                i = IN.stage_idx(ev[k])
                if i is None:
                    ev.pop(k)
                else:
                    ev[k] = NEAR[i]
        for k in ("order_who", "order_with", "condom"):      # FB9 F1 · optional: an odd value is no order, never a lost act
            if ev.get(k) is not None:
                v = str(ev[k]).strip().lower()
                if v in (ORDER if k != "condom" else ("on", "off", "broke")):
                    ev[k] = v
                else:
                    ev.pop(k)
        if ev.get("intent") is not None:                     # an odd word is no intent, never a lost act
            v = str(ev["intent"]).strip().lower()
            ev["intent"] = v if v in INTENT else ev.pop("intent") and None
            if ev["intent"] is None:
                ev.pop("intent")
        if ev.get("pose_by") not in (None, "player"):
            ev.pop("pose_by")
        for k, n in (("pose", 60), ("mods", 160), ("on", 40), ("pose_free", 160)):
            if ev.get(k) is not None and (not isinstance(ev[k], str) or len(ev[k]) > n):
                ev.pop(k)


def _pair_acts(bc, key) -> list:
    """The acts valid labels on a compatible path already took for this pair this turn (ACTS AC7: up to acts_per_pair)."""
    return [v for p, k, kk, v in bc.claims if k == "sex" and kk == key and bc._compatible(p)]


def validate(ev, bc):
    sp = IN.act_spec(ev["act"])
    if (ev["who"] == ev["with"]) != bool(sp.get("self")):
        return "with oneself — only a solo act" if ev["who"] == ev["with"] else f"{ev['act']} is one person alone: who = with"
    for k in ("who", "with"):
        if not (bc.in_scene(ev[k]) or getattr(bc, "met_there", lambda a: False)(ev[k])):
            return f"{ev[k]} is not in the scene"
    for k in ("lead", "into"):
        if ev.get(k) and ev[k] not in (ev["who"], ev["with"]):
            return f"{k} must be who or with"
    if ev.get("into") and not sp.get("pen"):
        ev.pop("into")                                     # nothing is entered in this act — the field means nothing here
    PO.fix_label(ev, bc.save.db)                           # POSES · names/aliases → ids · an unknown pose is simply not used
    got = _pair_acts(bc, tuple(sorted((ev["who"], ev["with"]))))
    if ev["act"] in got:
        return f"{ev['act']} twice for one pair this turn"
    if len(got) >= per_pair():
        return f"at most {per_pair()} acts per pair per turn"
    return IN.check_label(ev, bc.save, bc.now_min // 1440, paid=_paid(ev, bc))


def _paid(ev, bc) -> bool:
    """A trade this turn from one of the pair to the other, who is a sex worker (the trade label is checked first)."""
    a, b = ev["who"], ev["with"]
    return any(IN.sex_worker(bc.save, w) and bc.claimed("trade", (c, w)) is not None for c, w in ((a, b), (b, a)))


def __getattr__(name):
    """PROMPT_LINE carries the act catalog (ids · what each is) and the per-pair number — both read off the data, so a
    new row needs no edit here. Built on access; the same text every turn (layer A cache)."""
    if name == "PROMPT_LINE":
        acts = " · ".join(f"{k}={v.get('en') or v.get('th')}" for k, v in IN.acts().items())
        return _PROMPT_LINE.replace("{N}", str(per_pair())) + ". The acts: " + acts
    raise AttributeError(name)


def claim(ev, bc):
    bc.claim("sex", tuple(sorted((ev["who"], ev["with"]))), ev["act"])
    ev["paid"] = _paid(ev, bc)


def apply(ev, bc):
    return [("sex" if IN.sexual(ev, bc.save, bc.now_min) else "tender", ev)]


def narr(ev, bc):
    return None            # the [INTIMATE] block words it (meters → words), never the label
