"""v2 phase 5 · 5F.1 — the sexual category, ported lane by lane from v1 (แผนสเตตัสมาตรฐาน 6 · แผน NPC มาตรฐาน 4.11 · 14).

ONLY in a campaign with the mature layer on (Meta.json "mature": true — the switch moves to the Wingman in phase 8).
    data/npc/intimacy.json          every number, each block naming the v1 constant it came from
    Actors/<id>/intim.json          the body: {"ar", "t_min", "peak_at", "exp", "shame", "corrupt", "broken",
                                     "safe_since", "sti", "contra"} — PC and NPC alike (the PC has NO shame/corrupt/broken:
                                     the PC's mind is the player's, 4.11 ✅)
    Actors/<a>/intim/<b>.json       A toward B: {"submit", "desire", "pool", "stage", "lock"} — PC → anyone is never kept
    Actors/<id>/pregnancy.json      {"by", "at", "due"} — the birth is 5F.2 (lifecycle.py)

The AI names WHAT happened (the `sex` label: the act from a catalog, the partner's consent, who reached a peak); the
machine moves every meter and axis by the tables (lesson ความเสื่อม: asked "how much should it move", the model sent 37
labels in 1,700 turns). The v1 lanes it carries, each with its behaviour test re-run on v2 (tests/v2/intim_test.py):
    arousal (one step function for PC and NPC · decay on the game clock · sensitivity by experience × the body part)
    refractory (per-character override only since PACE 10-12 — the default is 0: 'ไม่รู้จบ', a repeat climax is held by
    the chain gate instead · a peak inside a card's window is demoted, never replayed)
    PACE (10-12): per-person pace words per value · pent-up per day as the meter's floor · triggers/offs by a `cause` on
    the label · a chain of climaxes (each one quicker, the count pushes the rung)
    voice ladder (stirring · held · slipping · breaking on the meter's own thresholds) · peak rungs (ANY-OF) · faked
    desire through a pool on a peak, walled below the next stage · the 5-step ladder with desire floors · consent cells
    with 'ไม่ยอม' as a lock · corruption's effects (like rises ×2, the fear cap falls, submission untouched)
    and new in v2: the cycle, pregnancy, STI, jealousy through what people KNOW (5E.3)
"""
import hashlib
import json
import re
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC
from .values import num
from . import poses as PO

DATA = Path(__file__).resolve().parent / "data" / "npc" / "intimacy.json"
_T = None


def table() -> dict:
    global _T
    if _T is None:
        _T = json.loads(DATA.read_text(encoding="utf-8"))
    return _T


# ── ACTS (10-17) · the act catalog — everything one act means is read off its row (data/npc/intimacy.json acts) ─────
# เจ้านาย: "เงื่อนไข ป้าย และตัวปลดล็อค … ไม่รู้ว่าตอนนี้เซ็กซ์หรืออย่างอื่นอยู่" (ไซไฟแฟนตาซี 2 T18-T19: a handjob could only be
# labelled `touch`, the same act as a hand on a shoulder). A new act = a new row: the label's enum, the now.* values, the
# counters, the sound and the size all follow it.
PART_TH = {"hand": "มือ", "mouth": "ปาก", "chest": "หน้าอก", "genitals": "อวัยวะเพศ", "anus": "ทวาร", "thighs": "ต้นขา",
           "feet": "เท้า", "skin": "ผิว", "toy": "อุปกรณ์", "buttocks": "ก้น", "hair": "ผม", "armpit": "จั๊กแร้"}


def acts() -> dict:
    return {k: v for k, v in table()["acts"].items() if k != "about" and isinstance(v, dict)}


def act_id(x):
    """An act id from what the Auditor sent — the id itself, or one of a row's aliases ('handjob' → hand). None = unknown."""
    s = str(x or "").strip().lower().replace(" ", "_").replace("-", "_")
    A = acts()
    if s in A:
        return s
    return next((k for k, v in A.items() if s in [str(a).lower() for a in v.get("aliases") or []]), None)


def act_spec(act) -> dict:
    return acts().get(act_id(act) or "") or {}


def act_parts() -> list:
    """Every body part an act in the catalog can use or touch — the keys of now.used.* / now.got.*."""
    out = []
    for v in acts().values():
        for p in list(v.get("use") or []) + list(v.get("on") or []):
            if p not in out:
                out.append(p)
    return out


def act_th(act, receiver_sex=None) -> str:
    """The act in words — the receiver's body decides the word where it differs (hand: รูดให้ · เล่นที่อวัยวะเพศ)."""
    sp = act_spec(act)
    return str((sp.get("th_on") or {}).get(receiver_sex or "") or sp.get("th") or act)


def _sexes(save, *ids):
    return {x: (save.actors.get(x) or {}).get("sex") for x in ids}


def penetrated(save, ev: dict):
    """Who is entered in a penetrative act: the label's `into` (one of the pair) · else, the act made with the genitals
    and exactly one male body → the other one (she rides him: who=her, still her) · else the one it is done to."""
    sp = act_spec(ev.get("act"))
    if not sp.get("pen"):
        return None
    a, b = ev.get("who"), ev.get("with")
    if ev.get("into") in (a, b):
        return ev["into"]
    if "genitals" in (sp.get("use") or []):
        sx = _sexes(save, a, b)
        males = [x for x in (a, b) if sx[x] == "male"]
        if len(males) == 1 and a != b:
            return b if males[0] == a else a
    return b


def roles(save, ev: dict) -> dict:
    """{id: {give, get, lead, inside, used [parts], got [parts], with, step ('doer'|'receiver'), auto, mouth, sens}} — what one
    `sex` label was for each body in it. give/get: who did it to whom (a penetrative act: the one who enters gives) ·
    mutual rows give and get both ways · step = the act's arousal side · auto = a full meter may take them over (the
    act's peak_from) · mouth = their mouth is busy · sens = the touched parts (genitals → this body's own)."""
    sp = act_spec(ev.get("act"))
    a, b = ev.get("who"), ev.get("with")
    if not sp or not a or not b:
        return {}
    lead = ev.get("lead") if ev.get("lead") in (a, b) else a
    sx = _sexes(save, a, b)

    def own(parts, me):
        return [("genitals_m" if sx.get(me) == "male" else "genitals_f") if p == "genitals" else p for p in parts or []]

    if a == b:                                             # the act's `self` row: one body, both ends of it
        return {a: {"give": False, "get": True, "lead": True, "inside": bool(sp.get("pen")), "used": list(sp.get("use") or []),
                    "got": list(sp.get("on") or []), "with": None, "step": "receiver", "auto": "receiver" in sp["peak_from"],
                    "mouth": False, "sens": own(sp.get("sens"), a)}}
    into = penetrated(save, ev)
    giver, getter = ((b if into == a else a), into) if into else (a, b)
    mutual = bool(sp.get("mutual"))
    mb = sp.get("mouth")
    out = {}
    for me, other in ((a, b), (b, a)):
        gives = mutual or me == giver
        gets = mutual or me == getter
        step = "receiver" if gets else "doer"
        out[me] = {"give": gives, "get": gets, "lead": me == lead, "inside": me == into, "with": other,
                   "used": list(sp.get("use") or []) if gives else [], "got": list(sp.get("on") or []) if gets else [],
                   "step": step, "auto": step in sp["peak_from"],
                   "mouth": mb == "both" or (mb == "doer" and gives and not gets),
                   "sens": own(sp.get("sens"), me) if gets else []}
    return out


# ── BODYCHANNELS 11-13 ─────────────────────────────────────────────────────────────────────────
# วัฒน์ `เส้นสอง` T213-T222 (branch of หาทำ (copy)): ยูจิสอดใส่อยู่ ส่วนคุโรเอะคุกเข่าข้างฟูกทำ breast/touch/kiss
# อยู่ 10 เทิร์นติด. The act registry already says which parts a row uses (/on) and roles() says what each label was
# for each body; nothing turned that into "this part is already in use, that one is open". These helpers are the one
# place that does — the plan point reads the previous turn's record (persisted below), the machine never guesses.
def channel_table() -> dict:
    """The channels registry (data/npc/intimacy.json · `channels`) with the shipped defaults when a save predates it."""
    c = dict(table().get("channels") or {})
    c.setdefault("parts", {"mouth": ["mouth"], "hands": ["hand"], "chest": ["chest"],
                           "genitals": ["genitals", "genitals_m", "genitals_f"], "anus": ["anus"]})
    c.setdefault("th", {"mouth": "ปาก", "hands": "มือ", "chest": "หน้าอก", "genitals": "อวัยวะ", "anus": "ทวาร"})
    c.setdefault("bands", {"pen": 3, "genital": 2, "other": 1})
    c.setdefault("idle_n", 2)
    c.setdefault("close_n", 4)
    return c


def channel_of(part) -> str:
    """A raw act part ('genitals_m', 'hand') → the coarse channel ('genitals', 'hands'); '' = not a tracked channel."""
    p = str(part or "")
    for ch, parts in channel_table()["parts"].items():
        if p in (parts or []):
            return ch
    return ""


def channels_of(parts) -> dict:
    """The coarse channels among an act's used/got parts, as an insertion-ordered {channel: True}."""
    out = {}
    for p in parts or []:
        ch = channel_of(p)
        if ch:
            out[ch] = True
    return out


def channel_band(act) -> int:
    """How far an act has taken the body — the stall ruler's class (Q7 B): penetration 3 · genital/hand/mouth 2 ·
    anything else (flirt, kiss, touch, breast, grind) 1 · unknown 0. An act-id change INSIDE a band is not a change."""
    sp = act_spec(act)
    if not sp:
        return 0
    b = channel_table()["bands"]
    if sp.get("pen"):
        return int(b.get("pen") or 3)
    if any(channel_of(p) == "genitals" for p in list(sp.get("use") or []) + list(sp.get("on") or [])):
        return int(b.get("genital") or 2)
    return int(b.get("other") or 1)


def channels_save_turn(save, outs, turn: int, now_min: int) -> dict:
    """Persist each body's used/got channels after a turn (Q3 B · `last_channels` in Actors/<a>/intim.json).
    Built from the engine's own `roles()` output, so a label the machine accepted is the only source; nothing invented."""
    rows = {}
    for out in outs or []:
        for me, r in ((out or {}).get("roles") or {}).items():
            if not r:
                continue
            used, got = channels_of(r.get("used")), channels_of(r.get("got"))
            if not used and not got:
                continue
            d = rows.setdefault(me, {"used": {}, "got": {}})
            other = r.get("with")
            for ch in used:
                d["used"][ch] = other
            for ch in got:
                d["got"][ch] = other
    for me, d in rows.items():
        raw = dict(read(_bfp(save.db, me), {}) or {})
        raw["last_channels"] = {"turn": int(turn), "at": int(now_min), "used": d["used"], "got": d["got"]}
        write(_bfp(save.db, me), raw)
    return rows


def last_channels(db, a, turn: int) -> dict:
    """The previous turn's channel record — {} when it is older (Q14: undo/rewind/branch silence beats a lie)."""
    d = (read(_bfp(db, a), {}) or {}).get("last_channels") or {}
    return d if int(d.get("turn") or -1) == int(turn) - 1 else {}


def channel_state(save, a: str, turn: int) -> dict:
    """{free: [channel], busy: {channel: who}} for one body at the plan point — {} when nothing fresh is known.
    Busy = used (their own part at work) or got (someone using that part) last turn, plus a live `joined` connection.
    The joined record is read on BOTH bodies and both sides are marked, so this stays direction-agnostic (11-19 fixed
    `by`/`of` in joined.py; over-reporting a busy part can only make the machine quieter, never lie about free)."""
    lc = last_channels(save.db, a, turn)
    raw = read(_bfp(save.db, a), {}) or {}
    j = raw.get("joined") or {}
    if not lc and not j.get("with"):
        return {}
    used = set(lc.get("used") or {})                  # this body's own part at work
    got = dict(lc.get("got") or {})                   # someone else using this body's part (holder named)
    busy = set(used) | set(got)
    joined = set()
    if j.get("with"):
        kind = str(j.get("kind") or "")
        joined = {"genitals"} if kind in ("vagina", "anus", "mouth") else set()
        if kind == "mouth":
            joined.add("mouth")
        elif kind == "anus":
            joined.add("anus")
        busy |= joined
    parts = [ch for ch in channel_table()["parts"] if ch not in busy]
    # `busy` stays the plain set for callers that only need open/closed; the prompt uses the split so it never
    # prints a wrong holder (a body's own used part is not 'used by' its partner — the live line said yuji's
    # genitals were used by pc while pc was the one penetrated; the joined direction is a known side bug).
    return {"free": parts, "busy": {ch: (got.get(ch) or "") for ch in busy}, "used": used, "got": got, "joined": joined}


def willing_cell(save, a: str, b: str, day: int) -> bool:
    """The consent cells that may be acted on without a price — the same set close_moment uses (hi/lo · hi/mid)."""
    cells = table()["consent"]["cells"]
    return compliance(save.db, a, b, day) in {cells[r][c] for r, c in (("hi", "lo"), ("hi", "mid"))}


def idle_people(save, present, stall_each, restrain, turn: int, day: int, pc: str = PC) -> list:
    """BODYCHANNELS · adults in an ongoing intimate scene who have stood in the same act class `idle_n` turns while a
    channel of theirs is open and the PC has an open target (Q10 C · Q12 A · Q13: never NPC↔NPC). Consent cell and
    restraint's hold are respected; the machine only names an option, it never moves anyone."""
    cfg = channel_table()
    pcs = channel_state(save, pc, turn)
    if not pcs or not pcs["free"]:
        return []
    out = []
    for a in present or []:
        if a == pc or a not in getattr(save, "actors", {}):
            continue
        if int((stall_each or {}).get(a) or 0) < int(cfg["idle_n"]):
            continue
        # only a body stuck in FOREPLAY is idle — someone giving a hand or a mouth (band 2) or penetrating (band 3)
        # is already in the act; naming them would push a busy body, and live T222 named yuji (the penetrator).
        act_now = ((PO.state(save.db, a).get("now") or {}).get("act"))
        if channel_band(act_now) >= 2:
            continue
        if ((restrain or {}).get(a) or {}).get("st") == "hold":
            continue
        if not willing_cell(save, a, pc, day):
            continue
        st = channel_state(save, a, turn)
        if not st:
            continue
        can = [ch for ch in st["free"] if ch in ("mouth", "hands", "genitals")]
        targets = pcs["free"]
        pairs = []
        if "genitals" in can and any(t in targets for t in ("mouth", "genitals", "chest")):
            pairs.append("genitals")
        if "mouth" in can and any(t in targets for t in ("mouth", "genitals", "chest")):
            pairs.append("mouth")
        if "hands" in can and any(t in targets for t in ("genitals", "chest")):
            pairs.append("hands")
        if not pairs:
            continue
        out.append({"id": a, "free": st["free"], "pc_free": targets, "can": pairs})
    return out


def mouth_side(ev: dict, poses=None) -> str:
    """10-23 SIZEPLAY S1 · a mouth act sent the wrong way round (ข้างบ้าน T30-T32: he held her head and thrust → who=him,
    read as HIS mouth on her → the size went missing from the prose). The label says it itself: his climax landed in a mouth
    (at=mouth, peak=who) · or the one it is "done to" kneels while the doer stands or sits. A label whose lead is already
    the other one is left as sent (who = the mouth, the other sets the pace). → why it was turned ('' = as sent)."""
    sp = act_spec(ev.get("act"))
    a, b = ev.get("who"), ev.get("with")
    if sp.get("mouth") != "doer" or sp.get("mutual") or not a or not b or a == b or ev.get("lead") == b:
        return ""
    po = poses or {}
    why = "at_mouth" if ev.get("at") == "mouth" and ev.get("peak") == "who" else \
        "kneels" if po.get(b) == "kneeling" and po.get(a) in ("standing", "sitting") else ""
    if why:
        ev["who"], ev["with"] = b, a
        ev["lead"] = ev.get("lead") or a
        if ev.get("peak") in ("who", "with"):
            ev["peak"] = "with" if ev["peak"] == "who" else "who"
        ev["flipped"] = why
    return why


def fit_pairs(save, ev: dict) -> list:
    """[(taker, of)] — who meets whose size in this act: the one entered (fit pen), the mouth on it (fit mouth · 69 both
    ways). Before ACTS both bodies "took" the other's size (live T14: the PC himself was told his own size strained him)."""
    sp = act_spec(ev.get("act"))
    a, b = ev.get("who"), ev.get("with")
    if not sp.get("fit") or a == b:
        return []
    if sp["fit"] == "pen":
        into = penetrated(save, ev)
        return [(into, b if into == a else a)] if into else []
    r = roles(save, ev)
    return [(me, x["with"]) for me, x in r.items() if "mouth" in x["used"]]


def mature(save) -> bool:
    return (save.meta or {}).get("mature") is True


def adult_card(card: dict, now_min=None, db=None, height_cm=None) -> bool:
    from . import agedoor
    return agedoor.allowed(card, now_min, db, height_cm)


def adult(save, aid: str, now_min: int) -> bool:
    card = save.actors.get(aid) or {}
    cache = getattr(save, "_adult_height_cm", None)
    if cache is None:
        cache = {}
        save._adult_height_cm = cache
    if aid not in cache:
        from . import looks as LK
        cache[aid] = (LK.load(save.db, aid) or {}).get("height_cm")
    card = card if card.get("id") else {**card, "id": aid}
    return adult_card(card, now_min, save.db, height_cm=cache[aid])


def sex_worker(save, aid: str) -> bool:
    return (save.actors.get(aid) or {}).get(table()["sex_worker"]["flag"]) is True


def sharing(save, aid: str) -> int:
    """How far `aid` leans to accepting the PC having others (0-100): the card's `sharing`, else who they are (persona), plus what
    events moved (share_adj). TRUEHEART 12-27: only a leaning — the yes itself is what they said (circle.deals)."""
    t = table()["sharing"]
    card = save.actors.get(aid) or {}
    if isinstance(card.get("sharing"), (int, float)):
        base = float(card["sharing"])
    else:
        from . import persona as PS
        from .bodies import race_of
        ax = PS.load(save.db, aid, race_of(card, save.db))["axes"] if PS.has(save.db, aid) else {}
        base = float(t["start"]) + sum((float(ax.get(k, 50)) - 50) * float(k_) for k, k_ in t["axes"].items())
    p = pair(save.db, aid, PC)
    v = base + int(p.get("submit", 0)) * float(t["submit_x"]) + int(body(save.db, aid).get("corrupt", 0)) * float(t["corrupt_x"]) \
        + int(p.get("share_adj", 0))
    return _clamp(round(v))


def sharing_word(save, aid: str) -> str:
    from . import circle as CI
    if CI.deals(save.db, aid):
        return CI.said(save, aid)
    t, v = table()["sharing"], sharing(save, aid)
    return "ไม่หึงใครเลย" if v >= int(t["all_from"]) else "ไม่หึงคนในกลุ่ม แต่หึงคนนอก" if v >= int(t["group_from"]) else "หึงทุกคน"


def shift_sharing(db, aid: str, ev_id: str) -> int:
    """A catalog event (share_agreed / share_refused) moves how far `aid` accepts sharing the PC → the step taken."""
    step = int((table()["sharing"].get("events") or {}).get(ev_id, 0))
    if step:
        p = pair(db, aid, PC)
        p["share_adj"] = max(-100, min(100, int(p.get("share_adj", 0)) + step))
        save_pair(db, aid, PC, p)
    return step


def in_circle(save, aid: str, now_min: int) -> bool:
    """One of the PC's circle: a lover, or on the ladder with the PC (kiss and above), accepting it at least at group_from."""
    return adult(save, aid, now_min) and (int(pair(save.db, aid, PC)["stage"]) >= 2 or close_heart(save.db, aid, PC)) \
        and (sharing(save, aid) >= int(table()["sharing"]["group_from"])
             or any(d.get("kind") != "refuse" for d in __import__("web.v2.circle", fromlist=["x"]).deals(save.db, aid).values()))


def mature_db(db) -> bool:
    fp = Path(db) / "Meta.json"
    try:
        return json.loads(fp.read_text(encoding="utf-8")).get("mature") is True if fp.exists() else False
    except Exception:
        return False


# ── store ───────────────────────────────────────────────────────────────────────────────────────
BODY0 = {"ar": 0, "cl": 0, "cl_at": None, "t_min": None, "peak_at": None, "exp": 0, "shame": 0, "corrupt": 0, "broken": 0, "safe_since": None,
         "sti": False, "contra": False}


def _bfp(db, aid):
    return Path(db) / "Actors" / aid / "intim.json"


class Body(dict):
    """UNLK3 · a body that knows whose it is (attributes, not keys: equal, dumped and saved exactly like the plain dict) —
    tick() asks that person's unlocks how fast they cool."""
    who, db = None, None


def body(db, aid) -> dict:
    from . import words as _W                          # FB9 F2 · a card word that starts with its key reads AS the key (one helper)
    raw = _W.fix_obj("intim.json", read(_bfp(db, aid), {}) or {})[0]
    raw, _probs = _W.salvage("intim.json", raw)        # F2b 12-13 · a table field of the wrong shape (likes written as a list) reads as its readable part — never kills the turn; readcheck.scan reports it
    d = Body(_ubound(db, aid, None, dict(BODY0, **raw), ("shame", "corrupt", "ar", "exp", "broken"), "intim."))
    d.who, d.db = aid, str(db)
    return d


UNLK_PATH = {"shame": "intim.shame", "corrupt": "intim.corrupt", "submit": "intim.pair.submit", "desire": "intim.pair.desire",
             "ar": "intim.ar", "exp": "intim.exp", "refractory": "intim.refractory",       # UNLK3 · ar · exp · the rest window
             "cl": "intim.cl", "broken": "intim.broken"}                                   # WANT W7 · finishes faster/slower


def _umods(db, a, k, now=None, to=None):
    """UNLK3 + SUBSTANCE · the mods of one body value of `a` from the unlocks that are on AND the drugs working now
    (None when neither file exists — the old path untouched). Floors take the higher, caps the lower, speeds multiply."""
    if not a or not db:
        return None
    p = Path(db) / "Actors" / a
    hu, hs = (p / "unlocks.json").exists(), (p / "substances.json").exists()
    if not hu and not hs:
        return None
    from . import unlock as UL
    m = UL.mods(db, a, to, UNLK_PATH[k]) if hu else {"up": Fraction(1), "down": Fraction(1), "floor": None, "cap": None}
    if hs:                                              # BADGEFX-SUBSTANCE · the drug's rows read live, same shape
        from . import subs as SB
        s = SB.mods(db, a, UNLK_PATH[k], now)
        fl = [x for x in (m["floor"], s["floor"]) if x is not None]
        cp = [x for x in (m["cap"], s["cap"]) if x is not None]
        m = {"up": m["up"] * s["up"], "down": m["down"] * s["down"],
             "floor": max(fl) if fl else None, "cap": min(cp) if cp else None}
    return m if (m["up"] != 1 or m["down"] != 1 or m["floor"] is not None or m["cap"] is not None) else None


def ugain(db, a, k, n) -> int:
    """UNLK3 · a rise of body value k (ar · exp) through the unlocks' speed (whole points, as the meter keeps)."""
    m = _umods(db, a, k)
    return int(round(n * m["up"])) if m and n else int(n)


def urefr(db, a, ln: int) -> int:
    """UNLK3 · the rest window after a climax: speed ×2 = half as long, whichever `dir` it was written with (live Q4 10-20:
    the model wrote "shorter" as dir down — a window has no up or down) · floor/cap in minutes."""
    m = _umods(db, a, "refractory")
    if not m:
        return ln
    from . import unlock as UL
    x = m["up"] if m["up"] != 1 else m["down"]
    return int(UL.held(m, int(round(ln / x)) if ln else 0))


def _ubound(db, a, b, d, keys, pre):
    """UNLK + SUBSTANCE · an unlock that is on and a drug working now may hold these inside a floor/cap — read live.
    The two sources are merged FIRST (floor the higher, cap the lower) before the value is held — never one after the
    other, or an unlock's floor could lift a value past a drug's cap."""
    if not a or not db:
        return d
    from . import unlock as UL
    for k in keys:
        if d.get(k) is None:
            continue
        m = _umods(db, a, k, to=b)
        if m:
            d[k] = UL.held(m, int(d[k]))
    return d


def _uhold(db, a, k, v):
    m = _umods(db, a, k)
    if not m:
        return v
    from . import unlock as UL
    return int(UL.held(m, int(v)))


def _uspeed(db, a, b, k, d) -> Fraction:
    if not d or not a or not db:
        return Fraction(1)
    p = Path(db) / "Actors" / a
    if not (p / "unlocks.json").exists() and not (p / "substances.json").exists():
        return Fraction(1)
    m = _umods(db, a, k, to=b)
    return (m["up"] if d > 0 else m["down"]) if m else Fraction(1)


def save_body(db, aid, b: dict):
    write(_bfp(db, aid), {k: v for k, v in b.items() if k != "schema"})


# ── PLAYERLEAD 11-13 · the player's own lead outlives its turn ────────────────────────────────────
# วัฒน์ (เซฟจริง `หาทำ (copy)` T199-T200): the player said "ทั้งสองยืนสิ … เดี๋ยวป้าทำให้เอง" and the Auditor sent
# lead{act oral, who pc} — then the next line "มาเลยจ๊ะ" carried no act, the lead was forgotten, and both NPCs' RESTRAIN
# break (advance:pc) put them back in charge (one pushed into her mouth, the other stepped in on his own). The lead is
# now kept on the body for LEAD_TURNS turns, so a plain continuation is still the player's.
LEAD_TURNS = 2


def set_lead(db, who, turn, on=True):
    """Remember (or clear) that the PLAYER led the last act with this body — raw file only, no meter is touched."""
    p = _bfp(db, who)
    raw = read(p, {}) or {}
    raw["lead_turn"] = int(turn) if on else None
    raw["lead_with"] = PC if on else None
    write(p, raw)


def player_led(db, who, turn) -> bool:
    """Did the player lead an act with this person this turn or LEAD_TURNS before it?"""
    raw = read(_bfp(db, who), {}) or {}
    lt = raw.get("lead_turn")
    return lt is not None and 0 <= int(turn) - int(lt) <= LEAD_TURNS


def clear_lead(db, who):
    set_lead(db, who, 0, on=False)


def _pfp(db, a, b):
    return Path(db) / "Actors" / a / "intim" / f"{b}.json"


def pair(db, a, b) -> dict:
    return _ubound(db, a, b, dict({"submit": 0, "desire": 0, "pool": 0, "stage": 0, "lock": False}, **(read(_pfp(db, a, b), {}) or {})),
                   ("submit", "desire"), "intim.pair.")


def save_pair(db, a, b, p: dict):
    if a == PC:                                            # PC → anyone is the player's, never kept
        return
    write(_pfp(db, a, b), {k: v for k, v in p.items() if k != "schema"})


def _clamp(x, lo=0, hi=100):
    return max(lo, min(hi, int(x)))


# ── time: decay on the game clock, the day boundaries of the axes ──────────────────────────────
def cool_drop(b: dict, last: int, now_min: int, cool_x=1) -> int:
    """10-13 (เจ้านาย 'ลดตามเวลาเร็วไป ต้องระดับชั่วโมง' · live ไซไฟแฟนตาซี 3: −2..3 every 8-minute turn mid-scene, 19→10
    over four turns of the act going on): the meter holds while it is being fed, and cools in whole-hour lumps counted
    from the last time it rose (`stim_at`) — one lump at each full hour since, none in between. No `stim_at` (a body kept
    before this) counts from the last tick.
    ARCOOL 12-14 · `cool_x` scales this turn's lumps: together_hold passes the table's `together_cool` (half) while the
    person shares the PC's scene — slower, never frozen (a night together used to hold the meter whole, then dump it)."""
    t = table()["arousal"]
    stim = int(b["stim_at"]) if b.get("stim_at") is not None else int(last)
    hold = max(1, int(t.get("hold_min", 60)))

    def lumps(m):                                         # GAZE 10-19 · hold `hold_min`, THEN one lump each full hour
        return 0 if m < hold else (m - hold) // 60 + 1    # (hold 60 = the old m // 60 exactly)
    hours = lumps(int(now_min) - stim) - lumps(max(0, int(last) - stim))
    if hours <= 0:
        return 0
    drop = t["decay_per_hour"] * pace_x(b, "ar_cool") * hours
    x = Fraction(str(cool_x)) if not isinstance(cool_x, Fraction) else cool_x
    return int(round(drop * x))


def tick(b: dict, now_min: int, cool_x=1) -> dict:
    """In place: arousal decays by the minutes that passed (prorated, never by turns — GameClock), and at each day
    boundary shame fades 2, a day that ENDS at shame ≥ 80 breaks one rung, and 30 safe days mend one.
    `cool_x` (ARCOOL 12-14) scales only this tick's cooling — together_hold passes the table's `together_cool`."""
    t = table()
    now_min = int(now_min)
    so = b.get("solo")                                    # CLIMAX C4 · their own hand, off the page, until it is done
    if isinstance(so, dict) and so.get("armed") is not None:
        b["stim_at"] = max(int(b.get("stim_at") or 0), now_min)   # PEEK P1a · on the way to the room: nothing counts yet,
                                                                   # and the want does not cool (still being fed)
    elif isinstance(so, dict) and so.get("until") is not None:
        if now_min >= int(so["until"]):
            b.pop("solo", None)
            mark_peak(b, int(so["until"]))
            b["ar"] = min(int(b.get("ar") or 0), int(so.get("after", t["arousal"]["after_peak"])))
            set_cl(b, 0, int(so["until"]))
            b["stim_at"] = int(so["until"])
        elif now_min > int(so.get("from", now_min)):
            b["stim_at"] = max(int(b.get("stim_at") or 0), now_min)   # PEEK · the hand at it feeds the want: no cooling lump
            span = max(1, int(so["until"]) - int(so["from"]))
            c0 = int(so.get("cl0") or 0)
            set_cl(b, min(int(ctable()["max"]) - 1, c0 + (int(ctable()["max"]) - c0) * (now_min - int(so["from"])) // span), now_min)
    elif b.get("cl") or b.get("cl_base"):                 # CLIMAX · off the act the near-finish fades (the want keeps its own clock)
        b["cl"] = cl_faded(cl_base(b), b.get("cl_at"), now_min)   # the view only — the base stays at its touch
    st = b.pop("ar_start", None)                          # PACE · the author's start (/ใกล้ชิด): the meter at the minute set
    if isinstance(st, dict) and st.get("ar") is not None:
        at = int(st["at"]) if st.get("at") is not None else now_min
        b["ar"], b["t_min"] = max(0, min(int(t["arousal"]["max"]), int(st["ar"]))), min(at, now_min)
        b["stim_at"] = b["t_min"]                          # 10-13 · the set meter holds its first hour like any rise
    ps = b.pop("pent_start", None)                        # PACE · "pent up for N days" — counted back from the minute set
    if isinstance(ps, dict) and ps.get("days") is not None:
        at = int(ps["at"]) if ps.get("at") is not None else now_min
        b["pent_from"], b["peak_at"], b["chain"] = min(at, now_min) - int(ps["days"]) * 1440, None, 0
    last = b.get("t_min")
    if b.get("pent") and b.get("pent_from") is None and b.get("peak_at") is None:
        b["pent_from"] = now_min                           # PACE · pent-up counts from the first minute the game sees it
    if last is None:
        b["t_min"] = now_min
        return b
    adv = now_min - int(last)
    if b.get("stim_at") is None and b["ar"] > 0:
        b["stim_at"] = int(last)                           # 10-13 · a body kept before cool_drop: hold from its last tick
    if adv > 0 and b["ar"] > 0:
        drop = cool_drop(b, int(last), now_min, cool_x)
        m = _umods(getattr(b, "db", None), getattr(b, "who", None), "ar")   # UNLK3 · cools slower / faster · never below its floor
        if m and drop:
            from . import unlock as UL
            drop = int(round(drop * m["down"]))
            b["ar"] = int(UL.held(m, max(0, int(b["ar"]) - drop)))
        else:
            b["ar"] = max(0, int(b["ar"]) - drop)
    ax = t["axes"]
    for d in range(int(last) // 1440 + 1, now_min // 1440 + 1):
        if b["shame"] >= ax["shame"]["breaks_at"] and b["broken"] < len(ax["broken"]["ladder"]) - 1:
            b["broken"] += 1
            b["safe_since"] = d
        b["shame"] = max(0, int(b["shame"]) - int(round(int(ax["shame"]["decay_per_day"]) * pace_x(b, "shame_cool"))))
        if b["broken"] and b.get("safe_since") is not None and d - int(b["safe_since"]) >= int(ax["broken"]["recover_days"]):
            b["broken"] -= 1
            b["safe_since"] = d
    b["t_min"] = max(int(last), now_min)
    return b


def tick_pair(p: dict, from_day: int, to_day: int) -> dict:
    p["submit"] = max(0, int(p["submit"]) - int(table()["axes"]["submit"]["decay_per_day"]) * max(0, int(to_day) - int(from_day)))
    return p


# ── arousal (v1 arousal_step) ───────────────────────────────────────────────────────────────────
def refractory_len(card: dict, is_pc: bool, b: dict = None) -> int:
    """A per-character length wins (`refractory_min`, 0 = none · Basson); else the table (refractory pc_min / npc_min). CARDSTANDARD C4: its home is
    intim.json (`b`, the body) — a card written before C4 kept it in identity.json, still read when the body has none."""
    v = (b or {}).get("refractory_min")
    if v is None:
        v = (card or {}).get("refractory_min")
    if v is not None:
        try:
            return max(0, int(v))
        except (TypeError, ValueError):
            pass
    r = table()["refractory"]
    return int(r["pc_min"] if is_pc else r["npc_min"])


def in_refractory(b: dict, now_min: int, ln: int) -> bool:
    return b.get("peak_at") is not None and ln > 0 and int(now_min) - int(b["peak_at"]) < ln


AFF_WORDS = ((70, "หมกมุ่น"), (40, "ชอบมาก"), (1, "ชอบ"))     # BADGEFX · the level a stored affinity sits in


def aff_word(v) -> str:
    """BADGEFX · the word for an affinity value (0-100 · '' = none)."""
    try:
        x = int(v or 0)
    except (TypeError, ValueError):
        x = 0
    return next((w for lo, w in AFF_WORDS if x >= lo), "")


def aff_x(v) -> Fraction:
    """BADGEFX · what a favourite act does to the want (ar) of the side doing it: ชอบ ×1.5 · ชอบมาก ×2.5 · หมกมุ่น ×4."""
    w = aff_word(v)
    return Fraction({"ชอบ": "1.5", "ชอบมาก": "2.5", "หมกมุ่น": "4"}.get(w, "1"))


def aff_get(db, who, side, act) -> int:
    """BADGEFX · the affinity a person's body holds for one act and side, with an on badge's floor (`like`) applied.
    Read live, never written: the badge holds the floor, play may rise above it."""
    try:
        b = body(db, who) or {}
        v = int(((b.get("aff") or {}).get(side) or {}).get(act) or 0)
        from . import unlock as UL
        return int(UL.bound(db, who, None, f"intim.aff.{side}.{act}", v))
    except Exception:
        return 0


def aff_bump(bd: dict, side: str, act: str, n: int = 1):
    """BADGEFX · the play's own growth: one point a turn in the act they are in (the body being saved carries it)."""
    if not act or side not in ("give", "get"):
        return
    d = dict(bd.get("aff") or {})
    sd = dict(d.get(side) or {})
    sd[act] = max(0, min(100, int(sd.get(act) or 0) + int(n)))
    d[side] = sd
    bd["aff"] = d


def aff_side(save, who, role: dict, act: str) -> int:
    """The best of the sides this body was in for one act (mutual rows have both)."""
    sides = [s for s, on in (("give", (role or {}).get("give")), ("get", (role or {}).get("get"))) if on]
    return max([aff_get(save.db, who, s, act) for s in sides] or [0])


def sens(b: dict, parts=()) -> Fraction:
    """Experience multiplies the RATE (DoL): fresh 0.6 · ordinary 1.0 · experienced 1.5 — × the touched parts' own."""
    t = table()["sensitivity"]
    x = Fraction(1)
    for lo, v in t["tiers"]:
        if int(b.get("exp", 0)) >= lo:
            x = Fraction(str(v))
    pf = [Fraction(str(t["parts"][p])) for p in parts if p in t["parts"]]
    return x * (max(pf) if pf else 1)


def step(b: dict, label: str, now_min: int, ln: int, sx=Fraction(1), peak: bool = False, mult=Fraction(1)) -> tuple:
    """(level, peaked) — fold this turn's label into the meter (already ticked to now). One function for PC and NPC."""
    return step_full(b, label, now_min, ln, sx, peak, mult)[:2]


def _gain(label: str, sx, mult) -> int:
    t = table()
    g = int(t["arousal"]["steps"].get(label, 0))
    return min(int(t["pace"]["step_cap"]), int(round(g * Fraction(sx) * Fraction(mult)))) if g else 0


def step_full(b: dict, label: str, now_min: int, ln: int, sx=Fraction(1), peak: bool = False, mult=Fraction(1),
              player: bool = False, auto: bool = False, edge_first: bool = False) -> tuple:
    """(level, peaked, held) · A peak inside the refractory window is demoted to the strongest ordinary label.
    ARCOOL 12-14 · the window no longer halves the ordinary step (the want follows the scene; only booking is gated).
    PACE: `mult` = pace × trigger × chain (one step never over pace.step_cap) · a REPEAT climax
    inside a chain needs the meter already at dial.high, or this turn's step to carry it to max — else it is held (= the
    ordinary label). An ordinary body after a climax (after_peak 20 since 10-23, was 60) needs two turns of building first; a quick one
    (experience · pace · a like · deep in the run) can go every turn; a scene winding down (small steps) cannot replay
    the climax (v1 peakloop 08-08). player=True: the player's own line takes them there — the gate is the Auditor's,
    never the player's (เจ้านาย 10-12 'ผู้เล่นกำหนดเอง'); an author's window on the card still holds.
    auto=True (10-13 เจ้านาย: NPC 'เสร็จเอง' when the meter is full): a step that is fed this turn and lands at max is a
    climax with no label — never inside the refractory window."""
    t = table()["arousal"]
    refr = in_refractory(b, now_min, ln)
    ar = int(b["ar"])
    held = False
    if peak and not refr:
        if edge_first and not player and ar < int(t["dial"]["high"]):
            # LOOPWING LW5 (เจ้านาย 10-18: 'ค่าอารมณ์ถึง 100 โดยไม่รู้ให้มีฉากตัวละครเตือนก่อนว่าใกล้เสร็จ') · an NPC is seen
            # at the edge for one turn first: held there now (the prose shows it coming), the climax the next turn
            s = _gain(label if label != "peak" else t["refractory_peak_as"], sx, mult)
            return max(min(int(t["max"]) - 1, ar + s), int(t["dial"]["high"])), False, True
        if player or not chain_live(b, now_min) or ar >= int(t["dial"]["high"]) \
                or ar + _gain(label or t["refractory_peak_as"], sx, mult) >= int(t["max"]):
            return ar, True, False
        peak, held = False, True
    lab = t["refractory_peak_as"] if peak else label
    s = _gain(lab, sx, mult)
    if s:
        # ARCOOL 12-14 (เจ้านาย 12-14: 'ค่าอารมณ์ทางเพศไม่สัมพันธ์กับฉาก') · the rest window no longer divides the WANT:
        # `ar` is what the scene feeds and never books a climax (CLIMAX 10-24), so halving it after a finish only made the
        # card lie for ~6 turns (live ต้นแบบ 4 T86–T90: the Auditor read her 'rising', the meter crawled +1/turn). The
        # rest window still demotes a peak (above) — that is booking, and the prose decides it (FB9 F1).
        ar = min(int(t["max"]), ar + s)
        # 10-13 PEAKSTYLE ข · live T15/T17: a mislabelled turn (the Auditor's who/with reversed) carried a body from 60
        # (just after a climax) to max in one step — a climax the prose never had. The full meter takes them there only
        # from the edge (dial.high before this step), so the prose has written "almost" at least once.
        # 10-20 NOAUTO (เจ้านาย: "มันยังไม่เสร็จเลย" — หาทำ T25/T28: no label said so, the meter at 100 counted a climax
        # the prose never wrote, and the unlock on count.sex fired) · a full meter is the edge, never a climax by itself
        if auto and ar >= int(t["max"]):
            ar = int(t["max"]) - 1
    return ar, False, held


# ── CLIMAX (10-24 · docs/plans/แผนค่าใกล้เสร็จ แยกจากอารมณ์ (CLIMAX).md) ─────────────────────────────────────
# เจ้านาย: "ค่าอารมณ์ทางเพศ ไม่ควรทำให้ตัวละครเสร็จอีกต่อไป … พอถึง 99 มันจะสั่งหลั่งทันทีซึ่งไม่จริง" — a kiss and a caress
# carried `ar` to 99 before anything touched, edge_first only asked ar ≥ 85, so the first turn of a hand or a mouth was the
# climax. `ar` is now the WANT only (step_full with peak=False); `cl` (near-finish) climbs only while an act touches the
# body, by the game minutes in it, faster the higher `ar` is — and it alone decides the climax.
def ctable() -> dict:
    return table()["climax"]


def cl_rate(act, side: str) -> Fraction:
    """The act's climb per 10 minutes for this side — the receiver its rate, the giver rate × give_x (her hand on him gives
    her little · her breasts around him, more). 0 = this act never moves cl (a kiss · a caress · a look)."""
    r = ctable()["rates"].get(act_id(act) or str(act or ""))
    if not r:
        return Fraction(0)
    base = Fraction(str(r["rate"]))
    return base if side == "receiver" else base * Fraction(str(r.get("give_x", 0)))


def ar_x(ar) -> Fraction:
    """How much the want speeds the body: ar 0 = 0.3 · 55 = 0.8 · 85 ≈ 1.07 · 100 = 1.2."""
    t = ctable()["ar_x"]
    return Fraction(str(t["base"])) + Fraction(str(t["per_ar"])) * max(0, int(ar or 0))


def cl_faded(cl, cl_at, now_min: int) -> int:
    """Off the act, cl halves every fade_half_min game minutes (the want stays — that is `ar`'s own clock)."""
    cl = int(cl or 0)
    if not cl or cl_at is None:
        return cl
    gap = int(now_min) - int(cl_at)
    if gap <= 0:
        return cl
    return int(cl * 0.5 ** (gap / max(1, int(ctable()["fade_half_min"]))))


def cl_base(b: dict) -> int:
    """The near-finish as it stood at its last touch (cl_at) — the stored truth; b["cl"] is the faded view tick() writes.
    C7 (arouse_w22 T3): a tick+save in the middle of a turn (gaze · together_hold) wrote the faded view with cl_at = now, and
    the act that came after it lost its own minutes to the fade — the base never moves except by set_cl."""
    v = b.get("cl_base")
    return int(b.get("cl") or 0) if v is None else int(v)


def set_cl(b: dict, v, at):
    """Write the near-finish at a touch (or a climax): base, view and the minute together."""
    b["cl"] = b["cl_base"] = int(v)
    b["cl_at"] = None if at is None else int(at)


# ── PEAKINFER (12-05) · the Auditor reads the scene and names each body's stage; the stage sets cl's range ──────────
def stage_of(cl) -> int:
    """0 ยังไม่ขึ้น · 1 กำลังขึ้น · 2 ใกล้ · 3 ขอบ — off the stored number (an old save reads by range, nothing migrates)."""
    lo = ctable()["stages"]["lo"]
    v = int(cl or 0)
    return max(i for i, x in enumerate(lo) if v >= x)


def stage_idx(word):
    """A stage id from a label ('cold'…'edge', or the Thai word) → 0-3 · None = not given / unknown."""
    st = ctable()["stages"]
    w = str(word or "").strip().lower()
    for i, (a, b) in enumerate(zip(st["ids"], st["th"])):
        if w in (a, b):
            return i
    return None


def stage_step(bd: dict, before: int, want, turn=None, *, meter: int = None, k=None, touch: bool = False,
               hot: bool = False, quick: bool = False) -> int:
    """PEAKINFER · FB9 F1 · the new cl for this body. `want` = the Auditor's stage for it: it SETS the stage this turn — no
    fence (one-stage-a-turn · min turns · first-turn cap · giver cap all gone: the Narrator decides who finishes, so the
    meter only has to follow the scene's reading). None = no word: inch by the minutes meter `meter` inside the stage; a
    body held at the stage's ceiling for a turn climbs one stage on its own (12-14) — never to a climax.
    GENDERFEEL G3 (only when `k` is given; no `k` = the old constant inch): a word equal to the current stage steps
    max(round(inch × k), the minutes meter's gain) (≥1) — `k` = the body's own multiplier (ar · sensitivity · pace.cl · likes ·
    size, capped, × unlock), so a quick-to-finish body climbs fast and a slow one lingers; at the ceiling with `touch` (a
    touching act this turn) it climbs to the next stage's lo; a lower word does NOT drop a body that is `hot` (ar ≥ 90 and
    still touched this turn) — it holds as the same stage. A lower word with no touch / ar < 90 still drops."""
    st = ctable()["stages"]
    lo, hi = st["lo"], st["hi"]
    cur = stage_of(before)
    by_meter = want is None and meter is not None
    tgt = cur if want is None else max(0, min(3, int(want)))
    if tgt > cur:
        return int(max(before, lo[tgt]))
    if tgt < cur and k is not None and hot:
        tgt = cur                                   # G3 · still being touched at ar ≥ 90: no wrong drop — hold as the same stage
    if tgt < cur:
        return int(hi[tgt])
    if want is not None and k is not None:          # G3 · the word equals the stage: the body's own pace sets the step
        if cur < 3 and touch and before >= hi[cur]:
            return int(lo[cur + 1])                 # held at the ceiling while touched → the next stage (one per turn)
        gain = max(0, int(meter) - before) if meter is not None else 0
        step = max(1, int(round(int(st["inch"]) * Fraction(k))), gain)
        if quick and cur < 3 and touch and before + step > hi[cur]:
            return int(lo[cur + 1])                 # G3 live 12-18 · a quick-to-finish card (pace.cl > ปกติ): a step past the ceiling lands in the next stage (no dead turn at the cap)
        return int(before if before >= hi[cur] else min(hi[cur], before + step))
    step = max(0, int(meter) - before) if by_meter else int(st["inch"])   # no label: the minutes, inside the stage
    if by_meter and cur < 3 and before >= hi[cur]:
        # 12-14 · a body held at a stage's ceiling for a turn climbs into the next stage by itself (วัฒน์: "ใกล้เสร็จ
        # จะทำงานก็ต่อเมื่ออารมณ์เต็มรึเปล่า" — it stalled at 19 forever without an Auditor stage word). One rung per
        # turn spent at the cap; never past max-1 (step_cl still never books a climax — the Narrator decides).
        return int(lo[cur + 1])
    return int(before if before >= hi[cur] else min(hi[cur], before + step))


def cl_band(cl) -> str:
    out = ""
    for lo, w in ctable()["words"]:
        if int(cl or 0) >= lo:
            out = w
    return out


def step_cl(bd: dict, act, side: str, mins, now_min: int, ln: int, sx=Fraction(1), mult=Fraction(1), *,
            again: bool = False, solo_x=Fraction(1), ar_before=None, want=None, turn=None, **_old) -> int:
    """FB9 F1 · the new near-finish number for one act's minutes (bd already ticked, bd["cl"] the value at the start of
    the act). It NEVER books a climax any more — the Narrator decides who finishes, the read of the prose confirms it
    (peakcatch). The Auditor's stage word (`want`) sets the stage; no word = inch by the minutes inside the stage.
    ARCOOL 12-14 · the refractory window no longer lowers or bends the Auditor's word: the card follows the scene, and the
    window only keeps the number off a second booked climax (`again` · `refr` cap one below max). Old kwargs ignored.
    G3 · a word equal to the stage steps by the body's own multiplier (pace.cl · ar · likes…), a body held at the ceiling
    while touched climbs on, and a lower word does not drop a body that is hot (ar ≥ 90) and still touched."""
    c = ctable()
    mx = int(c["max"])
    before = int(bd.get("cl") or 0)
    rate = cl_rate(act, side)
    m = int(c["turn_default_min"]) if mins is None else max(int(c["turn_floor_min"]), int(mins))
    pcl = pace_x(bd, "cl", True) or Fraction(1)        # GENDERFEEL G3 · the card's finishing pace sits OUTSIDE mult_cap (live 12-18:
    #   likes/taste/chain filled the cap for both bodies, so เร็วมาก and ช้า climbed the same +6) — the author's word on this body
    x = min(Fraction(str(c["mult_cap"])), ar_x(bd.get("ar") if ar_before is None else ar_before) * Fraction(sx) * Fraction(mult) / pcl) * pcl
    g = rate * m / 10 * x * Fraction(solo_x)            # C7 · however the multipliers stack, never past mult_cap × the act's rate
    um = _umods(getattr(bd, "db", None), getattr(bd, "who", None), "cl")
    if um:                                               # WANT W7 · an unlock/mark that speeds or slows how fast they finish
        g *= um["up"]                                    # (outside mult_cap: the author's word on this body, not a stack)
    refr = in_refractory(bd, now_min, ln)
    k = x * (um["up"] if um else 1)                      # G3 · the same multiplier the meter used, for a same-stage word's step
    hot = rate > 0 and int((bd.get("ar") if ar_before is None else ar_before) or 0) >= 90
    new = stage_step(bd, before, want, turn, meter=min(mx - 1, before + int(round(g))) if rate > 0 else before,
                     k=k, touch=rate > 0, hot=hot, quick=pcl > 1)
    return min(mx - 1, new) if (again or refr) else int(new)


# ── PACE (เจ้านาย 10-12): how fast THIS person moves, and why ─────────────────────────────────────
def pace_x(b: dict, key: str, is_pc: bool = False) -> Fraction:
    """The person's pace word for one value (/ใกล้ชิด) → its multiplier; none = ปกติ. The PC: their body only."""
    t = table()["pace"]
    if is_pc and key not in t["pc_keys"]:
        return Fraction(1)
    return Fraction(str(t["words"].get(((b or {}).get("pace") or {}).get(key), 1)))


def trig_ids(cause, mirror: bool = False, side=None) -> list:
    """The trigger ids one person meets in a label's cause, their own view first. 10-13 (live ไซไฟแฟนตาซี 3 T11: the
    Auditor sent cause=dominating — the PC's side — for เรนะ being handled; she likes commanded, is off dominating ⇒
    ×0.3): `side` = this person's part in the act ("doer" | "receiver"); a cause from the other side is seen through
    its mirror first (doer ids carry side: doer in the table)."""
    spec = table()["triggers"]["list"].get(cause or "")
    if not spec:
        return []
    ids = [cause] + ([spec["mirror"]] if mirror and spec.get("mirror") else [])
    if side and len(ids) == 2 and (side == "doer") != (spec.get("side") == "doer"):
        ids.reverse()
    return ids


def trig_match(b: dict, cause, mirror: bool = False, side=None):
    """(id, "off"|"like") — the first of trig_ids this person has on their card, or (None, None)."""
    offs, likes = (b or {}).get("offs") or [], (b or {}).get("likes") or {}
    for i in trig_ids(cause, mirror, side):
        if i in offs:
            return i, "off"
        if i in likes and likes[i] in table()["triggers"]["like_x"]:
            return i, "like"
    return None, None


def trig_x(b: dict, cause, axis: str, mirror: bool = False, side=None) -> Fraction:
    """How THIS person's own likes/offs meet the label's `cause` for one value. mirror: the other side of the same
    event counts too (a sex label: one is commanded, the other dominating). An off wins; a like × its word on the axes
    it boosts or deepens, ÷ on the axes it softens; anything else 1."""
    tr = table()["triggers"]
    # 10-13 (live ไซไฟแฟนตาซี 3 T9: เรนะ likes pain+commanded · offs dominating → ×0.3 on every "pain"/"commanded" act,
    # because the mirror's off won over her own like): the first id this person has decides (trig_ids order: their
    # own view first, the other side after). Within one id an off still wins.
    i, kind = trig_match(b, cause, mirror, side)
    if kind == "off":
        return Fraction(str(tr["off_x"])) if axis == "ar" else Fraction(1)
    if kind == "like":
        x, own = Fraction(str(tr["like_x"][b["likes"][i]])), tr["list"][i]
        if axis in (own.get("boost") or []) or axis in (own.get("deepen") or []):
            return x
        if axis in (own.get("soften") or []):
            return 1 / x
    return Fraction(1)


def is_off(b: dict, cause, mirror: bool = False, side=None) -> bool:
    return trig_match(b, cause, mirror, side)[1] == "off"     # 10-13 · same order as trig_x


def trigger_ids() -> list:
    return sorted(table()["triggers"]["list"])


def trigger_words(b: dict) -> str:
    """A person's likes/offs as the card says them: ขึ้นเมื่อ: ถูกจ้องมอง(มาก) · ถูกสั่ง | ดับเมื่อ: เจ็บ… ('' = none)."""
    L = table()["triggers"]["list"]
    _lk = (b or {}).get("likes") or {}
    likes = [(i, w) for i, w in (_lk if isinstance(_lk, dict) else {}).items()
             if i in L and w in table()["triggers"]["like_x"]]   # F2b · a wrong shape / a 'ไม่' never shows as a like, never dies
    _of = (b or {}).get("offs") or ()
    offs = [i for i in (_of if isinstance(_of, (list, dict)) else ()) if i in L]
    out = []
    if likes:
        out.append("ขึ้นเมื่อ: " + " · ".join(f"{L[i]['th']} [{i}]" + ("(มาก)" if w == "ชอบมาก" else "") for i, w in likes))
    if offs:
        out.append("ดับเมื่อ: " + " · ".join(f"{L[i]['th']} [{i}]" for i in offs))
    return " | ".join(out)


def pace_words(b: dict, is_pc: bool = False) -> str:
    """The pace words that differ from ปกติ, as the card says them: ติดอารมณ์ เร็วมาก · อาย ช้า …"""
    t = table()["pace"]
    out = []
    for k, w in ((b or {}).get("pace") or {}).items():
        if k in t["keys"] and w in t["words"] and w != "ปกติ" and (not is_pc or k in t["pc_keys"]):
            out.append(f"{t['keys'][k].split(' (')[0]} {w}")
    return " · ".join(out)


def pace_schema(is_pc: bool = False) -> dict:
    """The Wingman's /ใกล้ชิด · /เพศ fields for PACE (words only — the machine owns the numbers)."""
    t = table()
    keys = t["pace"]["pc_keys"] if is_pc else list(t["pace"]["keys"])
    ids = trigger_ids()
    return {"pace": {"type": "object", "additionalProperties": False,
                     "properties": {k: {"enum": list(t["pace"]["words"])} for k in keys}},
            "pent": {"enum": list(t["pent"]["words"])},
            "likes": {"type": "object", "additionalProperties": False,
                      "properties": {i: {"enum": list(t["triggers"]["like_x"]) + ["ไม่"]} for i in ids}},
            "offs": {"type": "array", "maxItems": len(ids), "items": {"enum": ids}},
            "ar_start": {"enum": list(t["start"]["ar"])},
            "pent_days": {"type": "integer", "minimum": 0, "maximum": int(t["start"]["pent_days_max"])},
            "size": {"enum": list(t["size"]["words"])},                 # 10-13 SIZE · a male body's sex, as a word
            **{k: {"enum": list(v)} for k, v in cum_words().items()}}   # CUMFX 12-05 · his release, as words


def cum_words() -> dict:
    """CUMFX · the card words for a male body's release (depth.json cumfx) — cum_vol · cum_force · cum_len."""
    from . import depth as DP
    c = DP.table().get("cumfx") or {}
    return {"cum_vol": list(c.get("vol") or {}), "cum_force": list(c.get("force") or {}), "cum_len": list(c.get("len") or {})}


def game_now(db):
    """The game minute now (the clock the turn reads) — None when it cannot be read."""
    try:
        import web.app as A
        return int(A.absolute_minutes(A.load_index(Path(db))) or 0)
    except Exception:
        return None


def pace_writes(proposal: dict, file: str, addr, is_pc: bool = False, db=None, has_pent=None) -> list:
    """Cards for the PACE fields, one per value (dotted keys — each undoes on its own). likes 'ไม่' = drop that like."""
    t = table()
    L = t["triggers"]["list"]
    keys = t["pace"]["pc_keys"] if is_pc else list(t["pace"]["keys"])
    out = []
    card = lambda key, value, th, en: {"file": file, "key": key, "value": value, "big": True, "address": addr(th, en)}
    for k, w in ((proposal or {}).get("pace") or {}).items():
        if k in keys and w in t["pace"]["words"]:
            out.append(card(f"pace.{k}", w, f"จังหวะ › {t['pace']['keys'][k].split(' (')[0]} {w}", f"pace › {k} {w}"))
    w = (proposal or {}).get("pent")
    if w in t["pent"]["words"]:
        out.append(card("pent", w, f"ความอัดอั้นต่อวัน {w}", f"pent-up per day {w}"))
    now = game_now(db) if db is not None else None        # the start's minute: fixed at the moment it is set
    a0 = (proposal or {}).get("ar_start")
    if a0 in t["start"]["ar"]:
        out.append(card("ar_start", {"ar": int(t["start"]["ar"][a0]), "at": now}, f"อารมณ์ตั้งต้น {a0}", f"arousal at start {a0}"))
    d = (proposal or {}).get("pent_days")
    if isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= int(t["start"]["pent_days_max"]):
        out.append(card("pent_start", {"days": d, "at": now}, f"อัดอั้นมาแล้ว {d} วัน", f"pent up for {d} days"))
        if d and w not in t["pent"]["words"] and not (has_pent or {}).get("pent"):
            out.append(card("pent", "ปกติ", "ความอัดอั้นต่อวัน ปกติ", "pent-up per day ปกติ"))
    w = (proposal or {}).get("size")
    if w in t["size"]["words"]:                            # 10-13 SIZE
        out.append(card("size", w, f"ขนาด {w}", f"size {w}"))
    CW = {"cum_vol": ("ปริมาณการหลั่ง", "release amount"), "cum_force": ("แรงหลั่ง", "release force"),
          "cum_len": ("ความยาวการหลั่ง", "release length")}
    for k, ws in cum_words().items():                     # CUMFX 12-05 · one card each, the author confirms
        w = (proposal or {}).get(k)
        if w in ws:
            out.append(card(k, w, f"{CW[k][0]} {w}", f"{CW[k][1]} {w}"))
    for i, w in ((proposal or {}).get("likes") or {}).items():
        if i in L and (w in t["triggers"]["like_x"] or w == "ไม่"):
            out.append(card(f"likes.{i}", None if w == "ไม่" else w, f"ขึ้นเมื่อ › {L[i]['th']}" + ("" if w == "ไม่" else f" ({w})"),
                            f"turned on by › {i}" + ("" if w == "ไม่" else f" ({w})")))
    for i in (proposal or {}).get("offs") or []:
        if i in L:
            out.append(card(f"offs.{i}", True, f"ดับเมื่อ › {L[i]['th']}", f"turned off by › {i}"))
    return out


def pent_floor(b: dict, now_min: int) -> int:
    """Pent-up: the person's word (/ใกล้ชิด) in points a day since their last climax, capped (pent.cap). Kept
    apart from the meter (TRUEHEART 12-27: was its floor — see pent_x). No word, or nothing to count from = 0."""
    t = table()["pent"]
    rate = t["words"].get((b or {}).get("pent") or "", 0)
    since = b.get("peak_at") if b.get("peak_at") is not None else b.get("pent_from")
    if not rate or since is None:
        return 0
    return min(int(t["cap"]), int(Fraction(rate) * max(0, int(now_min) - int(since)) / 1440))


def pent_x(b: dict, now_min: int) -> Fraction:
    """TRUEHEART 12-27 · need is kept apart from arousal: days alone never raise the meter by themselves — once something sexual has
    begun, a pent-up body catches faster (up to ×1.5 at the cap)."""
    return 1 + Fraction(pent_floor(b, now_min), 100)


def pent_word(b: dict, now_min: int, sex=None) -> str:
    """The pent-up as the words the prose shows (เจ้านาย: 'มีผลอื่นด้วย และเปียก และอื่นๆ') — by the body's sex."""
    fl, out = pent_floor(b, now_min), ""
    for lo, w in table()["pent"]["bands"]:
        if fl >= lo:
            out = w.get(sex) or w["all"]
    return out


def chain_live(b: dict, now_min: int) -> bool:
    """Inside a chain: the last climax was within chain.within_min game minutes."""
    pa = (b or {}).get("peak_at")
    return pa is not None and 0 <= int(now_min) - int(pa) <= int(table()["chain"]["within_min"])


def chain_x(b: dict, now_min: int) -> Fraction:
    """Each climax in the chain after the first makes the next step quicker (+step_x each, at most max_x)."""
    if not chain_live(b, now_min):
        return Fraction(1)
    c = table()["chain"]
    return min(Fraction(str(c["max_x"])), 1 + Fraction(str(c["step_x"])) * max(0, int(b.get("chain") or 1) - 1))


def mark_peak(b: dict, now_min: int) -> int:
    """Record a climax: the chain count (1 = a fresh one), peak_at. → the count. Call BEFORE anything moves peak_at."""
    b["chain"] = int(b.get("chain") or 0) + 1 if chain_live(b, now_min) else 1
    b["peak_at"] = int(now_min)
    b.pop("pent_from", None)
    return b["chain"]


def chain_rung(rung: str, n: int) -> str:
    """The count pushes the rung (ANY-OF with peak_rungs): the 3rd climax in a chain undoes, the 5th breaks."""
    order = ["peak-held", "peak-undone", "ahegao"]
    for name, at in table()["chain"]["rungs"].items():
        if int(n) >= int(at) and order.index(name) > order.index(rung):
            rung = name
    return rung


def band(ar: int) -> str:
    out = ""
    for lo, w in table()["arousal"]["words"]:
        if int(ar) >= lo:
            out = w
    return out


def vox_state(ar: int, peaked: bool = False) -> str:
    d = table()["arousal"]["dial"]
    if peaked or ar >= d["peak"]:
        return "breaking"
    if ar >= d["high"]:
        return "slipping"
    if ar >= d["warm"]:
        return "held"
    if ar >= d["stir"]:
        return "stirring"
    return ""


def vox_of(ar, cl, in_act: bool, peaked: bool = False) -> str:
    """CLIMAX · the voice: a climax breaks it · in a touching act the body's near-finish leads (≥ edge slipping · ≥ ready
    held · any stirring), the want only up to held · outside one the want alone, never past slipping (a kiss at ar 99 is
    not a scream)."""
    if peaked:
        return "breaking"
    c = ctable()
    v = vox_state(min(int(ar or 0), int(table()["arousal"]["dial"]["peak"]) - 1))
    if not in_act:
        return v
    order = ["", "stirring", "held", "slipping", "breaking"]
    v = v if order.index(v) <= order.index("held") else "held"
    cl = int(cl or 0)
    w = "slipping" if cl >= int(c["edge"]) else "held" if cl >= int(c["ready"]) else "stirring" if cl > 0 else ""
    return w if order.index(w) > order.index(v) else v


def peak_rung(b: dict, p: dict) -> str:
    """ANY-OF: one axis at its floor is enough (v1 C9)."""
    vals = {"broken": int(b.get("broken", 0)), "shame": int(b.get("shame", 0)), "submit": int((p or {}).get("submit", 0))}
    for name in ("ahegao", "peak-undone"):
        if any(vals[k] >= n for k, n in table()["peak_rungs"][name].items()):
            return name
    return "peak-held"


def hab_level(b) -> int:
    """FACEHAB H1 12-11 · the ahegao habit 0-3 (ไม่ติด · ติดนิด ๆ · ติดง่าย · ติดแล้ว): the highest step whose `at` the body's own
    ahegao_n has reached, or the floor the author set (ahegao_hab_floor, survives a reset) — whichever is higher. It never goes
    down by itself (ahegao_n only grows). Pure. Numbers: intimacy.json habit."""
    h = table()["habit"]
    n = int((b or {}).get("ahegao_n") or 0)
    lv = max([i for i, at in enumerate(h["at"]) if n >= int(at)] or [0])
    try:
        fl = int((b or {}).get("ahegao_hab_floor") or 0)
    except (TypeError, ValueError):
        fl = 0
    return max(0, min(len(h["at"]) - 1, max(lv, fl)))


def habit_word(lv: int) -> str:
    w = table()["habit"]["words"]
    return w[max(0, min(len(w) - 1, int(lv)))]


def habit_card(b) -> str:
    """The one card line ('ติดหน้าหลุด: ติดง่าย') · '' at level 0 · words only, never a number."""
    lv = hab_level(b)
    return table()["habit"]["card"].format(word=habit_word(lv)) if lv >= 1 else ""


def habit_lift(rung: str, lv: int) -> str:
    """The habit's min_rung: a plain climax at level 3 still lands at least this far (peak-held < peak-undone < ahegao)."""
    order = ["peak-held", "peak-undone", "ahegao"]
    m = (table()["habit"]["min_rung"] + [""] * 4)[max(0, int(lv))]
    return m if m in order and order.index(m) > order.index(rung) else rung


def overwhelm(save, who: str, b: dict, p: dict, n: int, now_min: int, fit=None, other=None, done_to: bool = False,
              kind=None, turn=0) -> dict:
    """AHEGAO2 12-07 · how far past what this body can take this climax went → {score, parts, rung}. Strength points (chain,
    overstim, aphrodisiac, size above known, a forced gate in this scene, a long edge hold) light it; the personality
    (broken/submit/shame, an earlier ahegao) only lowers the thresholds, never below their floors. Numbers: intimacy.json overwhelm."""
    o = table()["overwhelm"]
    pt, parts = o["points"], {}
    if int(n) > 1:
        parts["chain"] = (int(n) - 1) * int(pt["chain_extra"])
    if done_to and int(n) >= int(o["overstim_min_chain"]):
        parts["overstim"] = int(pt["overstim"])             # acted on right after a climax (marks overstim's done_to)
    try:
        from . import subs as SB
        eff = [e for e, d in SB.active(save.db, who, now_min) if (d or {}).get("kind") == "aphrodisiac"]
    except Exception:
        eff = []
    if eff:
        parts["aphrodisiac"] = int(pt["aphrodisiac_overdose"] if any(e.get("overdose") for e in eff) else pt["aphrodisiac"])
    sv = (fit or {}).get("strain")
    if sv is not None and int(sv) >= 1:
        parts["strain"] = int(pt["strain"])
    if kind and other:                                       # gates the scene has forced open (the depth state of the turn before)
        try:
            from . import depth as DP
            sc = DP._scene_state(save, who, other, kind, turn, now_min) or {}
            if any(int(t_ or 0) > 0 for t_ in (sc.get("opened") or {}).values()):
                parts["gate"] = int(pt["gate"])
        except Exception:
            pass
    et = int((b or {}).get("edge_turns") or 0)
    if et >= int(o["edge"]["long"]):
        parts["edge"] = int(pt["edge_4"])
    elif et >= int(o["edge"]["short"]):
        parts["edge"] = int(pt["edge_2"])
    score = sum(parts.values())
    ac, down = o["accel"], 0
    br = int((b or {}).get("broken", 0))
    down += int(ac["broken_2"]) if br >= 2 else int(ac["broken_1"]) if br >= 1 else 0
    if int((p or {}).get("submit", 0)) >= int(ac["submit"]["at"]):
        down += int(ac["submit"]["by"])
    if int((b or {}).get("shame", 0)) >= int(ac["shame"]["at"]):
        down += int(ac["shame"]["by"])
    # FACEHAB H1 12-11 · the habit (grown from play, or the author's floor) lowers the thresholds by its level and holds their
    # own floors — replaces the old "an ahegao within 14 days, once" (ahegao_before/gap_days) and overwhelm.floor
    hb, lv = table()["habit"], hab_level(b)
    down += int(hb["down"][lv])
    th = {k: max(int(hb["floor"][k][lv]), int(v) - down) for k, v in o["thresholds"].items()}
    rung = "ahegao" if score >= th["ahegao"] else "peak-undone" if score >= th["peak-undone"] else "peak-held"
    return {"score": score, "parts": parts, "down": down, "th": th, "rung": rung, "hab": lv}


def rung_of(save, who: str, b: dict, p: dict, n: int, now_min: int, out=None, **kw) -> str:
    """AHEGAO2 · the rung of a climax: an NPC by overwhelm (+ the chain shortcut), the PC by the old peak_rung. Records the
    score in out['overwhelm'] and counts an ahegao on the body (ahegao_n/ahegao_at/ahegao_by).
    FACEHAB H1 12-11 · both the PC and an NPC: the habit level lifts a plain climax to its min_rung, and an ahegao is counted
    for the PC too (the PC's rung itself still comes from peak_rung — the PC is not moved onto the overwhelm points)."""
    if who == PC:
        rung = chain_rung(peak_rung(b, p), n)
    else:
        w = overwhelm(save, who, b, p, n, now_min, **kw)
        rung = chain_rung(w["rung"], n)
    rung = habit_lift(rung, hab_level(b))
    if who != PC:
        w["rung"] = rung
        if isinstance(out, dict):
            out.setdefault("overwhelm", {})[who] = w
    if rung == "ahegao":
        b["ahegao_n"], b["ahegao_at"] = int(b.get("ahegao_n") or 0) + 1, int(now_min)
        if kw.get("other"):
            b["ahegao_by"] = kw["other"]                  # FACEHAB H1 · who it was done by this time (the outside flash reads it)
    if who != PC:
        b["edge_turns"] = 0
    return rung


# ── FB9 F3 ข้อ 12 · the face level: a held state per body (ปกติ → เคลิ้ม → หลุด → ahegao) ─────────────────────────
# The rung used to exist only on a finish turn, so the Narrator put the face back to normal on every turn between (ต้นแบบ 2:
# held · undone · [empty ×3] · ahegao). Now the level is computed EVERY intimate turn from the same overwhelm points, climbs
# with the act, a finish pushes it up, and it only comes down by time once the act has stopped. Data: intimacy.json "face".
def face_table() -> dict:
    return table()["face"]


def _asleep(save, who: str) -> bool:
    try:
        from . import store
        from .brain import is_asleep
        st = store.load(save.db, "actor", who)
        return bool(st) and is_asleep(st.get("values"))
    except Exception:
        return False


def face_level(save, who: str, bd: dict = None, now_min: int = 0) -> int:
    """0-3 · the held level now: what it was when the act last touched them, minus one step per decay_min game minutes since
    (slower while the body is spent) · asleep = 0. Pure."""
    bd = bd if bd is not None else body(save.db, who)
    f = bd.get("face") or {}
    lv = int(f.get("lv") or 0)
    if lv <= 0 or _asleep(save, who):
        return 0
    ft = face_table()
    step = int(ft["decay_min"])
    try:
        from . import stamina as STM
        if STM.empty(STM.get(save, who)):
            step *= int(ft["tired_x"])
    except Exception:
        pass
    return max(0, lv - max(0, int(now_min) - int(f.get("at") or 0)) // max(1, step))


def face_word(lv: int, style: str = None) -> str:
    """FACEHAB H4 12-12 · a style with its own level words (face.json styles.<s>.words) says its own — 'ahegao' at 3 pulled a pretty face into full."""
    w = ((face_lib().get("styles") or {}).get(style or "") or {}).get("words") if style else None
    return (w or face_table()["words"])[max(0, min(3, int(lv)))]


def rung_note(save, who: str, rung: str) -> str:
    """FACEHAB H4 12-12 · the finish note of a rung — an ahegao finish in a style with its own finish_note says that one instead."""
    if rung == "ahegao" and who and who != PC:
        fn = ((face_lib().get("styles") or {}).get(face_style_of(save, who)) or {}).get("finish_note")
        if fn:
            return fn
    return table()["peak_rungs"]["notes"].get(rung or "") or ""


def face_rung(lv: int) -> str:
    """The peak rung a face level reads as ('' for normal)."""
    return face_table()["level_rung"][max(0, min(3, int(lv)))]


# ── FACEHAB H3 12-12 · the face style (pretty · full · oho) + the face word library data/npc/face.json ─────────────────────
# The Narrator's "หน้า:" bit draws 2-3 short pieces from the library instead of one fixed sentence. STATELESS: the pick is a hash of
# (who, part, piece) and the turn, so the same save + turn + body gives the same pieces (the prompt never writes state) and a piece
# never comes back inside 3 consecutive turns (every pool has >= 4 pieces; the index advances by one a turn).
_FACE_LIB = {}


def face_lib() -> dict:
    """data/npc/face.json (cached) · {} when the file is missing, so the old face.text still works."""
    if not _FACE_LIB:
        try:
            _FACE_LIB.update(json.loads((Path(__file__).parent / "data" / "npc" / "face.json").read_text(encoding="utf-8")))
        except Exception:
            _FACE_LIB["_none"] = True
    return {} if _FACE_LIB.get("_none") else _FACE_LIB


def face_style_canon(word) -> str:
    """A style id from an id or an alias word ('' = not a style)."""
    fl = face_lib()
    w = str(word or "").strip().lower()
    if not w or not fl:
        return ""
    if w in (fl.get("styles") or {}):
        return w
    for k, v in (fl.get("alias") or {}).items():
        if w == str(k).lower():
            return v
    return ""


def face_style_of(save, who: str = None) -> str:
    """The character's own speech.json face_style first, else (a male body) male, else Meta face_style, else the library default (full). Unknown = default."""
    fl = face_lib()
    dflt = str(fl.get("default") or "full")
    if who:
        try:
            c = face_style_canon((read(Path(save.db) / "Actors" / who / "speech.json", {}) or {}).get("face_style"))
        except Exception:
            c = ""
        if c:
            return c
        if ((getattr(save, "actors", None) or {}).get(who) or {}).get("sex") == "male" and "male" in (fl.get("styles") or {}):
            return "male"                                   # GENDERFEEL G1 · a man without his own face_style gets the male face
    return face_style_canon((getattr(save, "meta", None) or {}).get("face_style")) or dflt


def _fh(*parts) -> int:
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12], 16)


def face_pieces(save, who: str, lv: int, turn: int, falling: bool = False) -> list:
    """The 2-3 pieces of the face at level `lv` this turn ([] = no library / level 0 / nothing for the style). Stateless."""
    fl = face_lib()
    lv = max(0, min(3, int(lv or 0)))
    if not fl or lv < 1:
        return []
    pools = ((fl.get("pieces") or {}).get(face_style_of(save, who)) or {}).get(str(lv)) or {}
    parts = [p for p in fl.get("parts") or [] if p != "after" and pools.get(p)]
    k = int((fl.get("n") or [0, 2, 2, 3])[lv])
    order = sorted(parts, key=lambda p: _fh(who, p, int(turn)))
    use = order[:k]
    if falling and pools.get("after"):                                      # a fading face: one piece is always the way it is coming down
        use = ["after"] + order[:max(0, k - 1)]
    out = []
    for p in [x for x in fl["parts"] if x in use]:
        pool = sorted(pools[p], key=lambda e: _fh(who, p, e))
        out.append(pool[(int(turn) + _fh(who, p, "off")) % len(pool)])
    return out


def face_after_finish(save, who: str, rung: str, bd: dict = None, now_min: int = 0) -> int:
    """The level a finish pushes them to: one step up from where they are, never under the rung's own level. Pure."""
    ft = face_table()
    held = face_level(save, who, bd, now_min)
    return min(3, max(held + int(ft["finish_push"]), int(ft["rung_level"].get(rung or "peak-held", 1))))


def face_set(bd: dict, lv: int, now_min: int) -> None:
    bd["face"] = {"lv": max(0, min(3, int(lv))), "at": int(now_min)}


def face_turn(save, ev: dict, out: dict, now_min: int, turn: int, mins: int = 0) -> dict:
    """After a sex label's act: each body in it gets its level recomputed from the overwhelm points RIGHT NOW (chain · gate ·
    strain · aphrodisiac · a long edge) and the want/nearness (ar · cl at their dial) — a level only climbs while the act goes
    on, and the clock of its decay restarts. `mins` = the game minutes this turn's act took: the level held is read at the START of
    the act (an act that runs on from the last turn never lets it down in between). → {who: level}. A refused act changes nothing."""
    if (ev or {}).get("consent") == "resisted":
        return {}
    ft = face_table()
    pr = [x for x in dict.fromkeys(out.get("pair") or [])]
    got = {}
    for me in pr:
        other = next((x for x in pr if x != me), None)
        bd = body(save.db, me)
        held = face_level(save, me, bd, int(now_min) - max(0, int(mins or 0)))
        n = max(1, int(bd.get("chain") or 1)) if chain_live(bd, now_min) else 1
        p = pair(save.db, me, other) if other else {}
        kd = None
        try:
            from . import depth as DP
            kd = DP.kind_of(out.get("act"))
            if kd == "vagina" and (save.actors.get(me) or {}).get("sex") != "female":
                kd = "anus"
        except Exception:
            kd = None
        w = overwhelm(save, me, bd, p, n, now_min, fit=(out.get("fit") or {}).get(me), other=other,
                      done_to=bool(other and len(pr) == 2 and me == pr[1]), kind=kd, turn=turn)
        rung = chain_rung(w["rung"], n)
        lv = int(ft["rung_level"].get(rung, 1)) if rung != "peak-held" else 0
        if lv == 0:
            dz = ft["dreamy"]
            if int(w["score"]) >= int(table()["habit"]["dreamy_points"][hab_level(bd)]) or int(bd.get("ar") or 0) >= int(table()["arousal"]["dial"][dz["ar_dial"]]) \
                    or int(bd.get("cl") or 0) >= int(ctable()[dz["cl_ctable"]]):
                lv = 1
        face_set(bd, max(held, lv), now_min)
        tt = tremor_table()                           # FACEHAB H2 12-12 · near the edge (or an overwhelm rung past peak-held) = a tremor, never lowered here
        if rung != "peak-held" or int(bd.get("cl") or 0) >= int(ctable()[tt["during"]["cl_ctable"]]):
            tremor_set(bd, max(tremor_level(save, me, bd, int(now_min) - max(0, int(mins or 0))), int(tt["during"]["max"])), now_min)
        save_body(save.db, me, bd)
        got[me] = int(bd["face"]["lv"])
    out.setdefault("face", {}).update(got)
    return got


def face_reset(save, ids) -> None:
    """Sleep / a time skip = back to normal (raw body files only)."""
    for a in dict.fromkeys(ids):
        bd = body(save.db, a)
        dirty = False
        if (bd.get("face") or {}).get("lv"):
            bd["face"] = {"lv": 0, "at": int(bd["face"].get("at") or 0)}
            dirty = True
        if (bd.get("tremor") or {}).get("lv"):        # FACEHAB H2 12-12 · the tremor goes the same way
            bd["tremor"] = {"lv": 0, "at": int(bd["tremor"].get("at") or 0)}
            dirty = True
        if dirty:
            save_body(save.db, a, bd)


# ── FACEHAB H2 12-12 · the held body tremor (ตัวสั่นค้าง) 0-3 — the face level's twin, kept beside it ───────────────────────
# 0 นิ่ง · 1 สั่น · 2 กระตุกเป็นระลอก · 3 ชักเกร็ง (a spasm from feeling — NOT the CRISIS system). Same shape as the face: stored on the
# body file as {"lv","at"}, decays one step per decay_min game minutes (slower while spent), asleep / a time skip = 0. At weak_lv
# the legs are gone: an NPC cannot walk off on their own (legs_weak · weak_stay below guard every mover). Data: intimacy.json "tremor".
def tremor_table() -> dict:
    return table()["tremor"]


def tremor_level(save, who: str, bd: dict = None, now_min: int = 0) -> int:
    """0-3 · the held tremor now (twin of face_level). Pure."""
    bd = bd if bd is not None else body(save.db, who)
    f = bd.get("tremor") or {}
    lv = int(f.get("lv") or 0)
    if lv <= 0 or _asleep(save, who):
        return 0
    tt = tremor_table()
    step = int(tt["decay_min"])
    try:
        from . import stamina as STM
        if STM.empty(STM.get(save, who)):
            step *= int(tt["tired_x"])
    except Exception:
        pass
    return max(0, lv - max(0, int(now_min) - int(f.get("at") or 0)) // max(1, step))


def tremor_word(lv: int) -> str:
    return tremor_table()["words"][max(0, min(3, int(lv)))]


def tremor_set(bd: dict, lv: int, now_min: int) -> None:
    bd["tremor"] = {"lv": max(0, min(3, int(lv))), "at": int(now_min)}


def tremor_after_finish(save, who: str, rung: str, bd: dict = None, n: int = 1, now_min: int = 0) -> int:
    """The level a finish leaves: the higher of what is held and the rung's own, one more when the run is long (n >= chain_push.at). Pure."""
    tt = tremor_table()
    held = tremor_level(save, who, bd, now_min)
    push = int(tt["chain_push"]["by"]) if int(n or 1) >= int(tt["chain_push"]["at"]) else 0
    return min(3, max(held, int(tt["rung_level"].get(rung or "peak-held", 1))) + push)


def legs_weak(save, who: str, now_min: int = 0) -> bool:
    """An NPC whose tremor is at weak_lv or more: the legs will not carry them off by themselves. The PC is never held (the player
    decides · the body line only)."""
    if who == PC:
        return False
    try:
        return tremor_level(save, who, None, now_min) >= int(tremor_table()["weak_lv"])
    except Exception:
        return False


def weak_stay(save, who: str, dest: str, now_min: int, carried_by=()) -> bool:
    """True = do NOT move `who` to `dest` on their own. One guard for every walker (turn where-op · life · lewd · shortplan · sneak).
    Not held: the PC · a move into the PC's own place (they come to the scene) · no move at all · carried — a body that was in the
    same place and goes to the same `dest` this turn (`carried_by` = ids already known to go there)."""
    if who == PC or not dest or save.where(who) == dest or dest == save.where(PC):
        return False
    if not legs_weak(save, who, now_min):
        return False
    return not any(c != who for c in (carried_by or ()))


# ── consent and the ladder ───────────────────────────────────────────────────────────────────────
def compliance(db, a, b, day: int) -> str:
    """A's stance toward B, derived fresh each read from 5C's like and fear; a recorded refusal is a LOCK."""
    from . import rel as REL
    c = table()["consent"]
    if pair(db, a, b).get("lock"):
        return c["refused"]
    rec = REL.now(db, a, b, day)
    if not rec:
        return c["cells"]["mid"]["lo"]
    like, fear = rec["axes"]["like"], rec["axes"]["fear"]
    row = "hi" if like >= c["like_hi"] else "lo" if like < c["like_lo"] else "mid"
    col = "hi" if fear >= c["fear_hi"] else "lo" if fear < c["fear_lo"] else "mid"
    return c["cells"][row][col]


def desire_gain(p: dict, xp) -> dict:
    """v1 pool_gain: progress is paid for at a price per point that rises with desire, and the WALL: arousal alone
    never opens a new stage — desire stops one below the next stage's floor."""
    t = table()
    floors = t["stages"]["desire_floor"]
    nxt = int(p["stage"]) + 1
    wall = floors[nxt] - 1 if nxt < len(floors) else 100
    pool = Fraction(str(p.get("pool", 0))) + Fraction(str(xp))
    d = int(p["desire"])
    while d < wall:
        cost = 1
        for lo, c in t["desire"]["cost"]:
            if d >= lo:
                cost = c
        if pool < cost:
            break
        pool -= cost
        d += 1
    p["desire"], p["pool"] = d, float(pool) if d < wall else 0
    return p


# ── the cycle · pregnancy · STI ──────────────────────────────────────────────────────────────────
def _u(*parts) -> Fraction:
    return Fraction(int.from_bytes(hashlib.sha256("|".join(map(str, parts)).encode("utf-8")).digest()[:8], "big"), 2 ** 64)


def cycle_day(seed: str, aid: str, card: dict, now_min: int):
    """Day of the 28-day cycle (0 = first day of bleeding) — derived, never stored; None for a body without one."""
    from .lifecycle import age_of
    c = table()["cycle"]
    if (card or {}).get("sex") != "female":
        return None
    age = age_of(card, now_min)
    if age is None or not c["age"][0] <= age <= c["age"][1]:
        return None
    start = (card or {}).get("cycle_start")
    off = int(start) if start is not None else int(_u(seed, "cycle", aid) * c["len"])
    return (int(now_min) // 1440 + off) % int(c["len"])


def cycle_word(day) -> str:
    out = ""
    for lo, w in table()["cycle"]["phase_words"]:
        if day is not None and day >= lo:
            out = w
    return out


def _preg_fp(db, aid):
    return Path(db) / "Actors" / aid / "pregnancy.json"


def pregnancy(db, aid):
    return read(_preg_fp(db, aid))


def _protected(b: dict) -> bool:
    """ANATOMY 11-08 · contraception, or a condom that is ON (the state, not only the `contra` flag)."""
    return bool(b.get("contra") or (b.get("condom") or {}).get("on"))


def maybe_conceive(save, mother: str, father: str, now_min: int, seed: str, turn: int):
    """A seeded die: fertile window 25% · otherwise 3% · contraception ×0.05 — one roll per act per pair per turn."""
    c = table()["cycle"]
    card = save.actors.get(mother) or {}
    if pregnancy(save.db, mother):
        return None
    cd = cycle_day(seed, mother, card, now_min)
    if cd is None:
        return None
    p = Fraction(str(c["chance_fertile"] if c["fertile"][0] <= cd <= c["fertile"][1] else c["chance_other"]))
    if _protected(body(save.db, mother)) or _protected(body(save.db, father)):
        p *= Fraction(str(c["contra_x"]))
    if _u(seed, "conceive", mother, father, turn) >= p:
        return None
    rec = {"by": father, "at": int(now_min), "due": int(now_min) + int(table()["pregnancy"]["days"]) * 1440}
    write(_preg_fp(save.db, mother), rec)
    return rec


def maybe_sti(save, a: str, b: str, seed: str, turn: int) -> list:
    s = table()["sti"]
    out = []
    for src, dst in ((a, b), (b, a)):
        bs, bd = body(save.db, src), body(save.db, dst)
        if bs.get("sti") and not bd.get("sti"):
            p = Fraction(str(s["chance"])) * (Fraction(str(s["protected_x"])) if _protected(bs) or _protected(bd) else 1)
            if _u(seed, "sti", src, dst, turn) < p:
                bd["sti"] = True
                save_body(save.db, dst, bd)
                out.append(dst)
    return out


# ── TRUEHEART 12-27 · three kinds of scene: affection · fan service · sexual ──────────────────────
SCENE_OPEN_MIN = 60


def scene_open(save, ids, now_min: int) -> bool:
    """A sexual moment of one of these bodies less than an hour ago: what they do next belongs to it."""
    return any(0 <= int(now_min) - int(at) <= SCENE_OPEN_MIN for at in
               (body(save.db, x).get("last_act_at") for x in ids if x) if at is not None)


def sexual(ev: dict, save, now_min: int) -> bool:
    """Is this `sex` label a sexual act, or affection? What was done against someone's will always is; a real act always is; a hug,
    a kiss, a touch is what the Auditor's `intent` says — nothing said: sexual only while such a scene is already open."""
    act = act_id(ev.get("act")) or ev.get("act")
    if (ev.get("consent") or "willing") != "willing" or ev.get("who") == ev.get("with"):
        return True
    if int(act_spec(act)["stage"]) >= 3 and act != "touch":
        return True
    if ev.get("intent"):
        return ev["intent"] == "sexual"
    if act == "kiss_deep" or act == "kiss":                # said nothing, and one of them belongs to someone else: that is no greeting
        from . import restraint as RS
        who = (ev.get("who"), ev.get("with"))
        if any(x != PC and RS.partner_of(save, x, int(now_min) // 1440) not in (None,) + who for x in who):
            return True
    return scene_open(save, (ev.get("who"), ev.get("with")), now_min)


def climb(save, a: str, b: str, act_stage: int, paid: bool = False):
    """The ladder follows what happened: a willing act above where they stand climbs ONE rung. A kiss that happened is a kiss, and
    lovers need no desire floor (ยานขนส่ง: a wife stood at 'จีบ' at her own wedding and counted as an outsider) → the new stage | None."""
    from . import rel as REL
    floors, got = table()["stages"]["desire_floor"], None
    for me, other in ((b, a), (a, b)):
        if me == PC or me == other:                    # never the PC's side, never a solo's self-pair
            continue
        p = pair(save.db, me, other)
        nxt = int(p["stage"]) + 1
        if nxt < len(floors) and int(act_stage) >= nxt and ((nxt <= 2 and not paid) or int(p["desire"]) >= floors[nxt] or close_heart(save.db, me, other)):
            p["stage"] = got = nxt
            save_pair(save.db, me, other, p)
    return got


def close_heart(db, a, b) -> bool:
    """`a` holds `b` as lover, fiancé(e) or spouse (hearts.json close, not a former one)."""
    from . import rel as REL
    h = REL.heart_toward(db, a, b)
    row = (REL.heart_row(db, h["id"]) or {}) if h else {}
    return bool(row.get("close")) and float(row.get("jealous_x", 0)) >= 1


def answer_x(save, me: str, other, side: str, consent: str, liked: bool) -> Fraction:
    """How much THIS body answers the act: the one who starts it, fully; the one it is done to, by what they feel about it — wanted:
    fully · from someone they do not like: half · given in to: half · against their will: a quarter. Never a sign of liking."""
    if side == "doer" or me == PC or not other or liked:
        return Fraction(1)
    if consent != "willing":
        return Fraction(1, 4) if consent == "forced" else Fraction(1, 2) if consent == "pressed" else Fraction(1)
    from . import rel as REL
    rec = REL.load(save.db, me, other)
    return Fraction(1, 2) if rec and rec["axes"]["like"] < table()["consent"]["like_lo"] else Fraction(1)


# ── the label's effect ───────────────────────────────────────────────────────────────────────────
def corrupt_up(b: dict, d: int, now_min: int, x=1) -> int:
    """TRUEHEART 12-27 · one scene corrupts once, a day has a ceiling (events.corrupt_scene) → the points really added. `x` = an
    unlock's speed: its ceiling moves with it. A long scene of ten labels moves like the one hardest thing in it."""
    d, t = int(d), table()["events"]["corrupt_scene"]
    if d <= 0:
        b["corrupt"] = _clamp(int(b.get("corrupt") or 0) + d)
        return d
    c = b.get("corr") if isinstance(b.get("corr"), dict) else {}
    now_min, day = int(now_min), int(now_min) // 1440
    same = c.get("at") is not None and 0 <= now_min - int(c["at"]) <= int(t["scene_gap_min"])
    had, today = (int(c.get("scene") or 0) if same else 0), (int(c.get("sum") or 0) if c.get("day") == day else 0)
    add = max(0, min(d - had, int(int(t["day_cap"]) * max(1, x)) - today))
    old = int(b.get("corrupt") or 0)
    b["corrupt"] = _clamp(old + add)
    b["corr"] = {"at": now_min, "scene": max(had, d), "day": day, "sum": today + add}
    return int(b["corrupt"]) - old


def _own_line(save, me: str, cause, side, act, others) -> bool:
    """A willing act that still goes over the person's own line: something they are turned off by · a real act (stage 3+) with
    an outsider looking on, for one who does not like being seen."""
    b = body(save.db, me)
    if is_off(b, cause, mirror=True, side=side):
        return True
    if int(act_spec(act)["stage"]) < 3 or trig_match(b, "risk_seen", False, None)[1] == "like":
        return False
    return any(o != PC and int(pair(save.db, o, PC)["stage"]) < 2 and int(pair(save.db, o, me)["stage"]) < 2 for o in others or ())


def _event_row(consent: str, peaked: bool, ar: int, seen: bool, crossed: bool = False) -> str:
    if consent == "resisted":
        return "resisted"
    if consent == "asleep":                                # 10-18 SNEAK · they slept through it: nothing they lived through
        return "asleep"
    if consent == "willing" and crossed:
        return "willing_crossed"
    if consent == "willing":
        return "willing_pleased" if (peaked or ar >= table()["arousal"]["dial"]["warm"]) else ""
    if seen:
        return "humiliated_public"
    if consent == "pressed":
        return "ordered_complied"
    # 10-13 · a body that answered (warm and up) answered, climax or not — the row's own words say so
    return "forced_responded" if (peaked or ar >= table()["arousal"]["dial"]["warm"]) else "forced"


def _axes(save, aid, toward, row: str, now_min: int, record=None, cause=None, side=None) -> dict:
    """Move the person's axes (and the pair's submission) by a catalog row — NPCs only (the PC's mind is the player's).
    PACE: a rise is × the person's pace word for that axis × how the label's cause meets their likes; an act they are
    turned off by (offs) still being done costs shame (triggers.off_shame)."""
    if aid == PC:
        return {}
    b = body(save.db, aid)
    d = dict(table()["events"][row]["d"]) if row else {}
    if is_off(b, cause, mirror=True, side=side):
        d["shame"] = int(d.get("shame", 0)) + int(table()["triggers"]["off_shame"])
    if not d:
        return {}
    for k in ("shame", "corrupt", "submit"):
        if int(d.get(k, 0)) > 0:
            d[k] = int(round(int(d[k]) * pace_x(b, k) * trig_x(b, cause, k, mirror=True, side=side)
                             * _uspeed(save.db, aid, toward if k == "submit" else None, k, int(d[k]))))   # UNLK
        elif int(d.get(k, 0)) < 0:
            d[k] = int(round(int(d[k]) * _uspeed(save.db, aid, toward if k == "submit" else None, k, int(d[k]))))
    p = pair(save.db, aid, toward)
    moved = {}
    if "shame" in d:
        b["shame"] = _clamp(b["shame"] + d["shame"])
        if d["shame"] > 0:
            b["safe_since"] = int(now_min) // 1440
        moved["shame"] = d["shame"]
    if "corrupt" in d:
        moved["corrupt"] = corrupt_up(b, d["corrupt"], now_min, _uspeed(save.db, aid, None, "corrupt", 1))
    if "submit" in d:
        p["submit"] = _clamp(p["submit"] + d["submit"])
        moved["submit"] = d["submit"]
    if "mind" in d:
        from . import store
        st = store.load(save.db, "actor", aid)
        vid = table()["mind_value"]
        if st and st["values"].get(vid) is not None:
            st["values"][vid] = max(Fraction(0), min(Fraction(100), st["values"][vid] + d["mind"]))
            store.save(save.db, st)
            moved["mind"] = d["mind"]
    _ubound(save.db, aid, None, b, ("shame", "corrupt"), "intim.")           # UNLK · a cap holds after the move too
    _ubound(save.db, aid, toward, p, ("submit", "desire"), "intim.pair.")
    save_body(save.db, aid, b)
    save_pair(save.db, aid, toward, p)
    return moved


# ── 10-13 SIZE (เจ้านาย 'ขนาดอวัยวะ สเกลขนาด ไม่ได้บรรยาย แม้แต่ปฏิกิริยา NPC ก็ไม่มี') ─────────────────────────────
# live ไซไฟแฟนตาซี 3 T14: [INTIMATE] carried "ยาว 9 นิ้ว … ใหญ่เกินมาตรฐาน" and BODY_DIRECTIVE ("when this turn reaches that
# body…"), and the prose said "ของอุ่นหนัก" — เรนะ (ชอบขนาดใหญ่ on her card) never looked. A general rule was skipped; the
# machine now knows the size as a word, what it does to the one who meets it, and the turn it is first met.
_INCH = re.compile(r"(\d+(?:\.\d+)?)\s*(?:นิ้ว|inch|in\b|\")")
_CM = re.compile(r"ยาว\s*≈?\s*(\d+(?:\.\d+)?)\s*(?:ซม|เซน|cm)")


def size_of(b: dict, sex=None):
    """The size word of this body's sex: the author's `size`, else read from `form` (a male body only — 'สะโพกใหญ่' on a
    woman is not this). None = nothing to say."""
    t = table()["size"]
    if sex != "male":                                  # 10-16 FIT · a woman's `size` is no size here (the Wingman wrote
        return None                                    # 'ใหญ่มาก' for เนบิวล่า's G cup: the PC was told he "took" it)
    w = (b or {}).get("size")
    form = str((b or {}).get("form") or "")
    m, c = _INCH.search(form), _CM.search(form)
    inch = float(m.group(1)) if m else (float(c.group(1)) / 2.54 if c else None)
    by_num = next(x for lo, x in t["inch"] if inch >= lo) if inch is not None else None
    if w in t["words"]:                                # 10-23 SIZEPLAY · the card's own number wins when it is the bigger
        return by_num if by_num and t["rank"][by_num] > t["rank"][w] else w   # (every '9 นิ้ว' card says ใหญ่มาก: the old ladder)
    if by_num:
        return by_num
    return next((x for k, x in t["form_words"] if k in form), None) if form else None


def is_big(size) -> bool:
    t = table()["size"]
    return size in t["rank"] and int(t["rank"][size]) >= int(t["big_from"])


def fit(size, b: dict, height=None):
    """(strain, word) for a body meeting `size`: its rank − the capacity its experience gives (−1 roomy … 2 strains to pain).
    10-13 FRAME · a body under frame.small_cm is one step tighter."""
    t = table()["size"]
    if size not in t["rank"]:
        return None, ""
    cap = next(c for lo, c in reversed(t["capacity"]) if int((b or {}).get("exp") or 0) >= lo)
    if height and int(height) < int(table()["frame"]["small_cm"]):
        cap -= 1
    strain = max(-1, min(2, int(t["rank"][size]) - int(cap)))
    return strain, t["fit"][str(strain)]


def size_x(b: dict, size, axis: str, strain=None) -> Fraction:
    """What meeting this size does to one value: the person's own `big` like/off (a big one only) × their `pain` like/off
    when it strains them."""
    x = trig_x(b, "big", axis) if is_big(size) else Fraction(1)
    if strain is not None and strain >= int(table()["size"]["strain_pain_from"]):
        x *= trig_x(b, "pain", axis)
    return x


def peak_style(b: dict) -> str:
    """10-13 PEAKSTYLE ก · how this body reaches a climax, in the author's OWN words already on the card (form · drive):
    from the first วรรค with a peak_style word to the last one (+ the next วรรค when it carries a number, '≈200–250 มล.')
    — nothing new to fill in. "" = the card says nothing about it."""
    t = table()["peak_style"]
    out = []
    for k in ("drive", "form"):
        ws = str((b or {}).get(k) or "").split()
        hit = [i for i, w in enumerate(ws) if any(x in w.lower() for x in t["words"])]
        if not hit:
            continue
        end = hit[-1]
        while end + 1 < len(ws) and (re.search(r"\d", ws[end + 1]) or (end > hit[-1] and len(ws[end + 1]) <= 4)):
            end += 1                                       # '≈200–250' and then its unit 'มล.'
        out.append(" ".join(ws[hit[0]:end + 1]))
    return " · ".join(out)[:int(t["max_chars"])]


def first_sight(save, present, player_input: str, outs: list, now_min: int) -> list:
    """The turn a person first meets another's sexual body: a sex label's act on the size table's list (both ways), or the
    player's own line baring the PC (reveal_words) to every adult NPC here. Kept per pair (the NPC's side: `seen` = they
    saw the other · `shown` = the PC saw them) so it happens once. A viewer who likes that size: arousal spark (cause big).
    → [{viewer, owner, size, form, taste, strain, word, out}]"""
    t = table()["size"]
    pairs = []
    for o in outs or []:
        if act_spec(o.get("act")).get("bare") and len(o.get("pair") or []) == 2:   # ACTS · the row says the body is bared
            a, b = o["pair"]
            pairs += [(a, b), (b, a)]
    low = str(player_input or "").lower()
    if any(w in low for w in t["reveal_words"]):
        pairs += [(n, PC) for n in present or [] if n != PC and n in save.actors]
    out, done = [], set()
    for viewer, owner in pairs:
        if (viewer, owner) in done or viewer == owner:
            continue
        done.add((viewer, owner))
        if not (adult(save, viewer, now_min) and adult(save, owner, now_min)):
            continue
        ob = body(save.db, owner)
        size = size_of(ob, (save.actors.get(owner) or {}).get("sex"))
        if not size and not str(ob.get("form") or "").strip():
            continue
        npc, other, key = (owner, PC, "shown") if viewer == PC else (viewer, owner, "seen")
        if npc == PC:
            continue
        p = pair(save.db, npc, other)
        if p.get(key):
            continue
        p[key] = True
        save_pair(save.db, npc, other, p)
        vb = body(save.db, viewer)
        kind = trig_match(vb, "big")[1] if is_big(size) else None
        strain, word = fit(size, vb, height_of(save, viewer)) if size else (None, "")
        row = {"viewer": viewer, "owner": owner, "size": size, "form": str(ob.get("form") or "").strip(),
               "taste": kind, "strain": strain, "word": word, "out": None}
        if viewer != PC and kind == "like":     # ACTS AC4 · a sight is never a climax (live T13: 94 + spark = "came" by looking)
            row["out"] = arouse(save, viewer, t["spark"], now_min, cause="big", can_peak=False)
        out.append(row)
    return out


# ── 10-13 FRAME (เจ้านาย: 'เซ็กซ์ที่ขนาดตัวต่างกันจนฝ่ายหญิงยืนปกติไม่ได้ รวมถึงฝ่ายชายกรณีเจอคนตัวสูง') ─────────────────
# Heights from looks.height_cm · an NPC's posture from the Auditor's own `pos` (2423 live rows: ยืน 1184 · นั่ง 264 · พิง
# 72 · คุกเข่า 27 — written every turn, never read for this) · the PC's from the player's line. The machine says what the
# difference does in THIS posture; the prose shows it.
def height_of(save, aid):
    from . import looks as LK
    h = (LK.load(save.db, aid) or {}).get("height_cm")
    return int(h) if isinstance(h, (int, float)) and not isinstance(h, bool) and h > 0 else None


def pose_of(text: str, words=None):
    """The posture word-class of a `pos` line — the posture word said FIRST ('ยืนข้างเอเรนที่คุกเข่ากับพื้น' = standing: the
    kneel is someone else's) · held anywhere wins · not_pose words cut first ('ห้องนอน') — None = not said."""
    t = table()["frame"]
    low = str(text or "")
    for w in t.get("not_pose") or []:
        low = low.replace(w, " ")
    ws = words or t["pose_words"]
    if any(w in low for w in ws.get("held") or []):
        return "held"
    hits = [(low.find(w), -len(w), k) for k in t["poses"] for w in ws.get(k) or [] if w in low]
    return min(hits)[2] if hits else None


def pc_pose(player_input: str):
    """(the PC's posture, lifts the partner) from the player's own line."""
    t = table()["frame"]
    low = str(player_input or "")
    lift = any(w in low for w in t["lift_words"])
    return ("standing" if lift else pose_of(low, t["pc_pose_words"])), lift


def frame(save, a, b, pose_a=None, pose_b=None, **kw) -> dict:
    """SIZEFRAME · what the two bodies' size difference does in these postures → the body-scale dict (gap · tall · short ·
    pose · code · arrangement · lines · note · strong · facts · adjust · raw) · {} when a height is missing or the gap is
    under SIZEFRAME.min_gap (8 cm). The numbers stay in `facts`/`raw`; `lines` never state one."""
    from . import bodyscale as BS
    return BS.pair(save, a, b, postures={a: pose_a, b: pose_b}, **kw)


def frames_for(save, cast: list, player_input: str, outs: list, sights: list, pose_out: list = None,
               plan: dict = None, place=None, turn: int = 0, last: dict = None, close: list = None) -> list:
    """SIZEFRAME · the pairs of this turn: every label between two bodies (all intimate acts, not only the bare ones),
    every pose held, and every first meeting. Postures: the pose's own frame{give,get} first (labels[].pose · 252 poses),
    then an NPC's `pos` in the plan's cast, the PC's from `plan.pc_pos`, then the player's line, then nothing (the honest
    "ถ้ายืนทำ"). A partner change or a new pose marks the frame `changed`. FB9 F3 `close` = pairs that are together
    without an act (the plan's cast acting toward each other here: a hug, a talk, a walk) — read from the Auditor's plan,
    never from words; every pair is framed every turn (no cadence)."""
    from . import bodyscale as BS
    from . import poses as PO
    pos = {c.get("id"): pose_of(c.get("pos")) for c in cast or [] if c.get("id")}
    pcp, lift = pc_pose(player_input)
    planp = pose_of((plan or {}).get("pc_pos")) if plan else None
    if planp:                                        # SIZEFRAME Q6 · the Auditor's pc_pos first, then the player's line
        pcp = planp
    post = dict(pos)
    if pcp:
        post[PC] = pcp
    pose_rows, supports = {}, {}
    for p in pose_out or []:
        g, t = p.get("give"), p.get("get")
        if not g or not t:
            continue
        row = None
        try:
            row = PO.spec(p.get("pose"), save.db) if p.get("pose") else None
        except Exception:
            row = None
        fr = (row or {}).get("frame") or {}
        if fr.get("give"):
            post[g] = fr.get("give")
        if fr.get("get"):
            post[t] = fr.get("get")
        key = frozenset((g, t))
        pose_rows[key] = row
        if p.get("on"):
            supports[key] = p.get("on")
    pairs = [tuple(o.get("pair") or []) for o in outs or [] if len(o.get("pair") or []) == 2]
    pairs += [(p.get("give"), p.get("get")) for p in pose_out or [] if p.get("give") and p.get("get")]
    pairs += [(f["viewer"], f["owner"]) for f in sights or []]
    pairs += [tuple(c) for c in close or [] if len(c) == 2 and c[0] != c[1]]   # FB9 F3 · ordinary closeness (the plan's own cast)
    out, done = [], set()
    for a, b in pairs:
        key = frozenset((a, b))
        if key in done:
            continue
        done.add(key)
        p = {x: (pcp if x == PC else post.get(x)) for x in (a, b)}
        if last:                                      # Q6 · the newest posture in the log when this turn said nothing
            for x in (a, b):
                if not p.get(x) and last.get(x):
                    p[x] = pose_of((last.get(x) or [None])[0])
        if lift and PC in (a, b):
            p[b if a == PC else a] = "held"
        act = next((o.get("act") for o in outs or [] if frozenset(o.get("pair") or []) == key and o.get("act")), None)
        roles_ = next((o.get("roles") for o in outs or [] if frozenset(o.get("pair") or []) == key and o.get("roles")), None)
        po = next((x for x in pose_out or [] if frozenset((x.get("give"), x.get("get"))) == key), None)
        fr = BS.pair(save, a, b, pose=(po or {}).get("pose"), postures=p, act=act, place=place,
                     support=supports.get(key), roles=roles_, changed=bool((po or {}).get("changed")),
                     pose_row=pose_rows.get(key))
        if fr:
            out.append(dict(fr, pair=[a, b], poses=p))
    return out


# MULTI (10-16) · เจ้านาย: "อันนี้เป็นบั๊กต้องแก้" — two partners on the PC in one turn = two labels, and each moved
# the PC's meter in full (and exp twice, and a climax possible twice with refractory 0). v1's rule (08-09 multipartner):
# split the budget, never deal it twice — one body's total per turn is one label's worth however many touch it, and a
# climax is one event. One label = ÷1 = byte-for-byte what it was.
def share_of(ops, save=None) -> dict:
    """{id: how many of this turn's sex/arouse labels touch that body} · ops = [(kind, ev)]. ACTS AC7 · with the save, a
    sex label counts only for the bodies it is done TO (roles get) — her hands on two men while one is inside her is one
    act she receives, not three; a giver's own slow step is not divided."""
    n = {}
    for kind, ev in ops:
        if kind == "sex" and save is not None:
            rl = roles(save, ev)
            xs = tuple(x for x, r in rl.items() if r.get("get")) if rl else (ev.get("who"), ev.get("with"))
        else:
            xs = (ev.get("who"), ev.get("with")) if kind == "sex" else (ev.get("who"),) if kind == "arouse" else ()
        for x in dict.fromkeys(xs):
            if x:
                n[x] = n.get(x, 0) + 1
    return n


def new_once() -> dict:
    """What a body gets once per turn, however many labels: the act's experience · a climax."""
    return {"act": set(), "peak": set()}


def getters_of(ops, save) -> tuple:
    """PEAKINFER · (bodies that GET in any sex label this turn, bodies in a solo label this turn) — a giver in one of
    these is not 'giving only' (touched elsewhere, or their own hand on themselves)."""
    got, solos = set(), set()
    for kind, ev in ops:
        if kind != "sex":
            continue
        if ev.get("who") == ev.get("with"):
            solos.add(ev.get("who"))
            continue
        for x, r in (roles(save, ev) or {}).items():
            if r.get("get"):
                got.add(x)
    return got, solos


def solo_on(db, a, now_min: int) -> bool:
    """CLIMAX C4 · their own hand, off the page, still going (body.solo until a later minute) · PEEK P1a: or armed — the
    label turn, on the way to the room."""
    so = (read(_bfp(db, a), {}) or {}).get("solo")
    if not isinstance(so, dict):
        return False
    return so.get("armed") is not None or (so.get("until") is not None and int(now_min) < int(so["until"]))


def solo_view(db, a, now_min: int) -> dict:
    """PEEK P1e-g · what the card and the prompts say: {armed, cl, left (minutes), until} · {} when not at it."""
    so = (read(_bfp(db, a), {}) or {}).get("solo")
    if not isinstance(so, dict):
        return {}
    if so.get("armed") is not None:
        return {"armed": True, "cl": int(so.get("cl0") or 0), "left": int(so.get("mins") or 0), "until": None}
    if so.get("until") is None or int(now_min) >= int(so["until"]):
        return {}
    b = tick(body(db, a), now_min)
    return {"armed": False, "cl": int(b.get("cl") or 0), "left": int(so["until"]) - int(now_min), "until": int(so["until"])}


def solo_done_between(save, t0: int, t1: int) -> list:
    """PEEK P1g · who finished by their own hand between t0 (exclusive) and t1 (the lewd entry's end = the body's peak) →
    [(a, minute)] — the Narrator may write it only as far as the PC can hear or see it."""
    from . import lewd as LW
    out = []
    for a in save.npcs():
        raw = read(_bfp(save.db, a), {}) or {}
        so = raw.get("solo") if isinstance(raw.get("solo"), dict) else {}
        pk = so["until"] if so.get("until") is not None else raw.get("peak_at")   # not ticked + saved yet: the end it is set to
        if pk is None or not (int(t0) < int(pk) <= int(t1)):
            continue
        for e in reversed(LW.state(save.db, a).get("log") or []):
            if e.get("release") and int(e["at"]) + int(e["mins"]) == int(pk):
                out.append((a, int(pk)))
                break
    return out


def solo_arm(save, now_min: int, turn: int) -> list:
    """PEEK P1a (เจ้านาย 10-25 'เว้นหนึ่งเทิร์นจากนั้น จะค่อยๆ ขึ้นค่าใกล้เสร็จตามเวลา') · at the start of the turn after the
    label: every armed hand begins now and runs its minutes — the errand (AWAY) and the lewd entry stretch to the new end.
    → [(a, from, until)]."""
    from . import brain as BR
    out = []
    for a in list(save.actors):
        fp = _bfp(save.db, a)
        so = (read(fp, {}) or {}).get("solo") if fp.is_file() else None
        if not isinstance(so, dict) or so.get("armed") is None or int(so["armed"]) >= int(turn):
            continue
        bd = body(save.db, a)
        frm = max(int(now_min), int(so.get("at") or now_min))
        until = frm + max(1, int(so.get("mins") or 1))
        bd["solo"] = {"from": frm, "until": until, "cl0": int(so.get("cl0") or 0), "after": so.get("after"),
                      **({"eid": so["eid"]} if so.get("eid") else {})}
        bd["stim_at"] = frm
        save_body(save.db, a, bd)
        st = BR.state(save.db, a)
        if int(st.get("away_until") or 0) and int(st["away_until"]) < until:
            BR.save_state(save.db, a, dict(st, away_until=until))
        if so.get("eid"):
            from . import lewd as LW
            for e in LW.state(save.db, a).get("log") or []:
                if e.get("id") == so["eid"]:
                    LW.mark(save, a, so["eid"], mins=until - int(e["at"]))
        out.append((a, frm, until))
    return out


def solo_stop(save, a, now_min: int) -> dict:
    """PEEK P2 · interrupted (walked in on · noticed the watcher): the hand stops short — no release, the want stays where it
    is, the near-finish keeps what it reached and fades from now like any stopped act. → {cl} | {} (was not at it)."""
    bd = body(save.db, a)
    so = bd.get("solo")
    if not isinstance(so, dict):
        return {}
    cl = int(so.get("cl0") or 0) if so.get("armed") is not None else int(tick(dict(bd), now_min).get("cl") or 0)
    bd = body(save.db, a)
    bd.pop("solo", None)
    set_cl(bd, min(int(ctable()["max"]) - 1, cl), now_min)
    bd["stim_at"] = int(now_min)
    save_body(save.db, a, bd)
    return {"cl": cl}


def solo_start(save, a, now_min: int, cause=None, after=None, arm=None, turn=None, eid=None) -> int:
    """CLIMAX C4 · a release by their own hand (lewd.py) takes the time it takes: from cl now to max at the solo rate × how
    much they want it × the body's sensitivity × their finishing pace (× a like) — at most climax.solo_max_min. The climax
    lands when the clock reaches it (tick) and the want drops to `after`. → the minutes it takes.
    PEEK P1a · arm="turn": the label turn is the walk to the room — armed now, the minutes start at the next turn
    (solo_arm) · arm=<int>: off the page, they start that many minutes after now (climax.solo_arm_min)."""
    c = ctable()
    bd = tick(body(save.db, a), now_min)
    sex = (save.actors.get(a) or {}).get("sex")
    per_min = cl_rate("solo", "receiver") / 10 * min(Fraction(str(c["mult_cap"])), ar_x(bd["ar"])
                                                       * sens(bd, ["genitals_m" if sex == "male" else "genitals_f"])
                                                       * pace_x(bd, "cl", a == PC) * trig_x(bd, cause, "ar"))
    if in_refractory(bd, now_min, urefr(save.db, a, refractory_len(save.actors.get(a), a == PC, body(save.db, a)))):
        per_min /= int(c["refractory_div"])
    um = _umods(save.db, a, "cl")                         # WANT W7 · the same speed on their own hand
    if um:
        per_min *= um["up"]
    cl0 = int(bd.get("cl") or 0)
    need = int(c["max"]) - cl0
    mins = max(1, min(int(c["solo_max_min"]), int(-(-need // per_min)) if per_min > 0 else int(c["solo_max_min"])))
    aft = int(after) if after is not None else int(table()["arousal"]["after_peak"])
    if arm == "turn" and turn is not None:
        bd["solo"] = {"armed": int(turn), "at": int(now_min), "mins": mins, "cl0": cl0, "after": aft, **({"eid": eid} if eid else {})}
    else:
        frm = int(now_min) + (max(0, int(arm)) if isinstance(arm, int) and not isinstance(arm, bool) else 0)
        bd["solo"] = {"from": frm, "until": frm + mins, "cl0": cl0, "after": aft, **({"eid": eid} if eid else {})}
        mins += frm - int(now_min)
    bd["stim_at"] = int(now_min)
    save_body(save.db, a, bd)
    return mins


def givers_of(ops, save) -> set:
    """CLIMAX · who gives in a label this turn without getting in it (her hand or mouth on him) — her own hand on herself
    the same turn (a solo label) climbs at climax.give_solo_x: the attention is split."""
    out = set()
    for kind, ev in ops:
        if kind != "sex" or ev.get("who") == ev.get("with"):
            continue
        for x, r in (roles(save, ev) or {}).items():
            if r.get("give") and not r.get("get"):
                out.add(x)
    return out


def act_exp(bd: dict, mins) -> int:
    """10-18 EXPMIN (เจ้านาย: "ใช้เวลาบนโลก เช่น ปาก 1 ชม. ได้ค่าประสบการณ์") · experience for the TIME spent in acts, not
    per turn: one point per sensitivity.exp_min game minutes · the remainder is carried (exp_carry) to the next act ·
    a turn's minutes count at most exp_turn_max (a turn that also crossed the town). mins None = a caller with no clock
    (a test · a replay): exp_min itself — what one turn used to give."""
    t = table()["sensitivity"]
    per = max(1, int(t["exp_min"]))
    m = per if mins is None else max(0, min(int(mins), int(t["exp_turn_max"])))
    carry = int(bd.get("exp_carry") or 0) + m
    bd["exp_carry"] = carry % per
    return carry // per


def _book_peak(save, me: str, other, bd: dict, out: dict, act, turn: int, now_min: int, *, solo: bool, b, cause=None, side=None) -> int:
    """The bookkeeping of ONE climax (chain · peak_at · rung/overwhelm · desire · exp) → the body's `ar` after it. Shared by
    apply_sex (the machine decided) and catch_peak (PEAKCATCH 12-07: the prose wrote it) — one path, never a second."""
    t = table()
    p = pair(save.db, me, other) if other else {}
    out["peaked"].append(me)
    out.setdefault("_prev_peak", {})[me] = bd.get("peak_at")      # ANATOMY · the release before this one (ml)
    out.setdefault("_pent_from", {})[me] = bd.get("pent_from")    # …or the first minute the game saw it pent
    n = mark_peak(bd, now_min)
    out["chain"][me] = n
    _fit = (out.get("fit") or {}).get(me)
    _kd = None
    if _fit:                                       # AHEGAO2 · depth.attach runs after this: the scene state is last turn's
        from . import depth as DP
        _kd = DP.kind_of(act)
        if _kd == "vagina" and (save.actors.get(me) or {}).get("sex") != "female":
            _kd = "anus"
    out["rungs"][me] = rung_of(save, me, bd, p, n, now_min, out, fit=_fit, other=other, kind=_kd, turn=turn,
                               done_to=(not solo and me == b))
    ar = int(t["arousal"]["after_peak"])
    if me != PC and other:
        xp = Fraction(str(t["desire"]["peak_xp"])) * pace_x(bd, "desire") * trig_x(bd, cause, "desire", mirror=True, side=side) \
            * _uspeed(save.db, me, other, "desire", 1)                                     # UNLK
        save_pair(save.db, me, other, desire_gain(p, xp))
    bd["exp"] = int(bd["exp"]) + ugain(save.db, me, "exp", int(t["sensitivity"]["exp_per_peak"]))
    face_set(bd, face_after_finish(save, me, out["rungs"][me], bd, now_min), now_min)    # FB9 F3 · a finish pushes the face up
    tremor_set(bd, tremor_after_finish(save, me, out["rungs"][me], bd, n, now_min), now_min)   # FACEHAB H2 12-12 · …and the body tremor
    try:
        from . import stamina as STM
        out.setdefault("stamina", {})[me] = STM.charge_finish(save, me, n, bd, now_min)   # FB9 F3 · …and costs strength
    except Exception:
        pass
    return ar


def apply_sex(save, ev: dict, now_min: int, seed: str, turn: int, witnesses=(), share=None, once=None, mins=None,
              cl_mins=None, **_old) -> dict:
    """④ · one `sex` label. FB9 F1: it NEVER books a climax (the Narrator chooses, peakcatch confirms after the prose) —
    `peaked` stays [] here. → {"peaked": [], "rungs": {}, "row": str, "stage": int|None,
    "conceived": rec|None, "sti": [ids], "vox": {id: state}, "moved": {id: {axis: d}}}
    share/once (MULTI): this turn's split and once-only marks, from the turn — none = a lone label.
    mins (10-18 EXPMIN): the game minutes this turn's acts took — the experience is for that time (act_exp).
    cl_mins (CLIMAX C7): the minutes the near-finish meter counts (the turn caps them unless the player skipped) — else mins.
    Old keyword args (player_peaks · player_holds · pc_asleep …) are ignored."""
    share, once = share or {}, once if once is not None else new_once()
    t = table()
    a, b, consent = ev["who"], ev["with"], ev.get("consent") or "willing"
    act = act_id(ev["act"]) or ev["act"]                   # ACTS · an alias the Auditor sent ('handjob') is its row's id
    spec = act_spec(act)
    solo = a == b                                          # ACTS · the act's `self` row: one body (sex.py lets only those through)
    day = int(now_min) // 1440
    cause = ev.get("cause")
    rl = roles(save, dict(ev, act=act))
    out = {"peaked": [], "rungs": {}, "vox": {}, "moved": {}, "stage": None, "conceived": None, "sti": [], "row": "",
           "chain": {}, "cause": cause, "act": act, "pair": [a, b] if not solo else [a],
           "fit": {}, "roles": rl}
    if not (adult(save, a, now_min) and adult(save, b, now_min)):
        return out                                         # a second wall behind check_label: nothing moves, nothing is kept
    # 10-13 (live ไซไฟแฟนตาซี 3 T6/T8/T9): the Auditor sent `resisted` on every "stop!" while the act went on — the engine
    # read it as "it never happened" (meter frozen, likes ignored, submit −5 each turn). `resisted` = it was stopped;
    # the same pair acted on again the very next turn says it was not.
    if b != PC and not solo:
        pb = pair(save.db, b, a)
        if consent == "resisted" and pb.get("act_turn") is not None and int(pb["act_turn"]) == int(turn) - 1:
            consent = ev["consent"] = "forced"
            out["relabeled"] = "resisted"
        pb["act_turn"] = int(turn)
        save_pair(save.db, b, a, pb)
    out["sides"] = {a: "doer", b: "receiver"} if not solo else {a: "receiver"}
    takes = dict(fit_pairs(save, dict(ev, act=act)))       # ACTS · only the body that takes the other's size meets it
    for me, other in (((a, b), (b, a)) if not solo else ((a, None),)):
        side = out["sides"][me]
        role = rl.get(me) or {}
        raw = body(save.db, me)
        # CLIMAX · cl at the start of THIS act: faded only over the minutes before it (the act itself filled the turn)
        cm = mins if cl_mins is None else cl_mins
        cl0 = cl_faded(cl_base(raw), raw.get("cl_at"),
                       int(now_min) - int(ctable()["turn_default_min"] if mins is None else mins))
        bd = tick(raw, now_min)
        bd["cl"] = cl0
        ln = urefr(save.db, me, refractory_len(save.actors.get(me), me == PC, body(save.db, me)))
        again = me in once["peak"]                         # MULTI · already came this turn through another label
        before = int(bd["ar"])
        cl_rec = None
        if consent == "resisted":
            ar = before
        else:
            mult = pace_x(bd, "ar", me == PC) * trig_x(bd, cause, "ar", mirror=True, side=side) * chain_x(bd, now_min) \
                * Fraction(1, max(1, int(share.get(me) or 1))) \
                * PO.rise_x(ev, save.db) * pent_x(raw, now_min) \
                * answer_x(save, me, other, side, consent, trig_match(bd, cause, True, side)[1] == "like") \
                * _uspeed(save.db, me, None, "ar", 1) \
                * aff_x(once.setdefault("aff0", {}).setdefault(me, aff_side(save, me, role, act)))   # BADGEFX · the taste at the
                #           turn's START (×1.5/×2.5/×4) — this turn's own act teaches the body, felt from the next turn
            osz = size_of(body(save.db, other), (save.actors.get(other) or {}).get("sex")) if other and takes.get(me) == other else None
            if osz:                                    # 10-13 SIZE · meeting the other's size: likes/offs big · strain → pain
                strain, word = fit(osz, bd, height_of(save, me))
                sh = PO.strain_shift(ev, save.db) if strain is not None else 0
                if sh:                                 # POSES · a deep pose is a step tighter, a shallow one a step looser
                    strain = max(-1, min(2, strain + sh))
                    word = t["size"]["fit"][str(strain)]
                mult *= size_x(bd, osz, "ar", strain)
                out["fit"][me] = {"of": other, "size": osz, "strain": strain, "word": word}
            # ACTS AC4 · each side its own step: the one only giving moves slowly (live T13-T17: เนบิวล่า giving him her
            # mouth rose exactly as fast as he did) · the touched parts are the receiver's
            lab = spec["arousal"] if isinstance(spec["arousal"], str) else spec["arousal"].get(role.get("step") or "receiver")
            sx = sens(bd, role.get("sens") or ())
            # CLIMAX · `ar` is the want: it climbs, it never takes anyone over (no edge cap at 99 either)
            ar, _pk, _hd = step_full(bd, lab, now_min, ln, sx, peak=False, mult=mult)
            # CLIMAX · cl: this side of the act for the act's minutes, faster the more they want it · the same pace/likes/
            # size/pose/share/chain as the want, the person's own finishing pace (pace.cl) in place of pace.ar
            cmult = mult / pace_x(bd, "ar", me == PC) * pace_x(bd, "cl", me == PC) / _uspeed(save.db, me, None, "ar", 1)
            solo_x = Fraction(str(ctable()["give_solo_x"])) if solo and me in (once.get("givers") or ()) else Fraction(1)
            # PEAKINFER 12-05 · FB9 F1 · the Auditor's stage for this body sets its stage (no fences)
            want = stage_idx(ev.get("near_who") if me == a else ev.get("near_with"))
            rate_me = cl_rate(act, role.get("step") or side)
            clv = step_cl(bd, act, role.get("step") or side, cm, now_min, ln, sx, cmult,
                          again=again, solo_x=solo_x, ar_before=before, want=want, turn=turn)
            touched = rate_me > 0 or want is not None
            if touched:
                once.setdefault("cl", set()).add(me)       # a body in a touching act this turn
            cl_rec = clv if touched else None              # untouched: the base stays where its last touch left it
        if ar > before:
            bd["stim_at"] = int(now_min)                   # 10-13 · fed this turn: the cooling hour starts over
        bd["ar"] = _uhold(save.db, me, "ar", ar)          # UNLK3 · inside an unlock's floor/cap
        if cl_rec is not None:
            set_cl(bd, cl_rec, now_min)
        else:
            bd["cl"] = cl_faded(cl_base(bd), bd.get("cl_at"), now_min)
        if int(bd.get("edge_t", -1)) != int(turn):   # AHEGAO2 · turns held at/above the edge (one count a turn)
            bd["edge_t"] = int(turn)
            bd["edge_turns"] = int(bd.get("edge_turns") or 0) + 1 if int(bd.get("cl") or 0) >= int(ctable()["edge"]) else 0
        if consent != "resisted" and me not in once["act"]:
            once["act"].add(me)
            bd["exp"] = int(bd["exp"]) + ugain(save.db, me, "exp", act_exp(bd, mins))  # EXPMIN · for the time, once a turn
            if not solo:                              # BADGEFX · the body learns this act by doing it (+1 a turn, each side)
                for _s in (s for s, on in (("give", role.get("give")), ("get", role.get("get"))) if on):
                    aff_bump(bd, _s, act, 1)
                if "lubed" in (ev.get("mods") or []):   # BADGEFX A3 · a slicked body skips the ladder's gate easier
                    bd["lubed_at"] = int(now_min)
                # WANTBOOT 11-20 · เจ้านาย: "ตัวละครยังไม่รู้จักกัน แต่มารู้จักกันในเนื้อหา ความปรารถนาต้องเพิ่มเข้าไปเอง
                # ได้เลย" — ก่อนหน้านี้ desire โตเฉพาะตอนถึงจุดสุดยอด (peak) ทำให้คู่ใหม่ desire 0 ตลอด และระบบยับยั้ง
                # ไม่เคยมีเป้า. ใกล้ชิดกันจริง (ท่าใดก็ได้) จึงโตให้ทีละน้อย: ยอม = สองฝ่าย · ถูกกดดัน = ฝ่ายที่ลงมือ ·
                # บังคับ/หลับ = ไม่มีใครได้. เพดานยังเป็น desire_floor ของขั้นถัดไป − 1 (desire_gain).
                if other and me != PC and (consent == "willing" or (consent == "pressed" and me == a)):
                    wx = Fraction(str(t["desire"].get("act_xp") or 0)) * pace_x(bd, "desire")
                    if wx:
                        save_pair(save.db, me, other, desire_gain(pair(save.db, me, other), wx))
        if consent != "resisted":                          # PLANSHORT P5 · the scene is open from this act on
            bd["last_act_at"], bd["last_act_with"] = int(now_min), ("" if solo else (other or ""))
            if not solo and me != PC and other == PC:      # PLAYERLEAD · who set the pace, kept for LEAD_TURNS turns
                led = str(ev.get("lead") or "") == PC or (not ev.get("lead") and a == PC)
                bd["lead_turn"] = int(turn) if led else None
                bd["lead_with"] = PC if led else None
        out["vox"][me] = vox_of(ar, bd.get("cl"), me in (once.get("cl") or ()), False)
        out.setdefault("cl", {})[me] = int(bd.get("cl") or 0)
        save_body(save.db, me, bd)
    if solo:
        return out                                         # alone: no partner's axes, no ladder, no seed
    # the partner's side of it (b is the one acted upon; their consent is what the label says)
    seen = bool([w for w in witnesses if w not in (a, b)]) and consent != "willing"
    outsiders = [w for w in witnesses if w not in (a, b)]
    row = _event_row(consent, False, body(save.db, b)["ar"], seen,
                     b != PC and consent == "willing" and _own_line(save, b, cause, "receiver", act, outsiders))
    out["row"] = row
    out["moved"][b] = _axes(save, b, a, row, now_min, cause=cause if consent != "resisted" else None, side="receiver")
    if consent == "willing" and a != PC:
        out["moved"][a] = _axes(save, a, b, _event_row("willing", False, body(save.db, a)["ar"], False,
                                _own_line(save, a, cause, "doer", act, outsiders)), now_min,
                                cause=cause, side="doer")
    elif consent == "asleep" and a != PC:                  # 10-18 SNEAK · the one who took a sleeper: it changes them
        out["moved"][a] = _axes(save, a, b, "took_sleeping", now_min, cause=cause, side="doer")
    # the ladder: a willing act one step above where they are, with desire at the floor, climbs it (both sides kept)
    # LADDER 11-13 · the catch-up: an act ABOVE the next rung climbs ONE rung per act (the old rule needed the act to be
    # exactly stage+1, so a pair who started at oral — stage 3 — never climbed past 0 and the card said "ยังไม่มีอะไร"
    # after deep acts; `willing(pc)` and `in_circle` stayed false forever). Never a jump: one rung, desire floor of the
    # rung being entered.
    if consent == "willing":
        out["stage"] = climb(save, a, b, int(spec["stage"]), paid=bool(ev.get("paid")))
    if spec.get("seed") and consent != "resisted":
        sexes = {x: (save.actors.get(x) or {}).get("sex") for x in (a, b)}
        mom = next((x for x in (a, b) if sexes[x] == "female"), None)
        dad = next((x for x in (a, b) if sexes[x] == "male"), None)
        if mom and dad:
            out["conceived"] = maybe_conceive(save, mom, dad, now_min, seed, turn)
        out["sti"] = maybe_sti(save, a, b, seed, turn)
    return out


def catch_peak(save, out: dict, me: str, now_min: int, turn: int) -> dict:
    """PEAKCATCH 12-07 · FB9 F1 · the Narrator wrote a finish for `me` and the read of the prose confirmed it (the PC too
    now) → book it NOW through the same bookkeeping as apply_sex (cl reset · chain/peak_at · rung/overwhelm · desire ·
    exp · after-peak want) on that turn's own `out`. {} when `me` is not in a two-body act of `out` or already peaked in any
    out of the turn. Returns {"rung","chain","pair"}."""
    if me in (out.get("peaked") or []):
        return {}
    pr = out.get("pair") or []
    noact = bool(out.get("noact"))                  # PEAKCATCH 12-07 path 2: a synthesized out, no act (pair may be (me,))
    if noact:
        if me not in pr:
            return {}
        a, b = pr[0], pr[-1]
        other = next((x for x in pr if x != me), None)
    else:
        if len(pr) != 2 or me not in pr or pr[0] == pr[1]:
            return {}
        a, b = pr
        other = b if me == a else a
    bd = body(save.db, me)
    cause = out.get("cause")
    side = (out.get("sides") or {}).get(me)
    ar = _book_peak(save, me, other, bd, out, out.get("act"), turn, now_min, solo=other is None, b=b, cause=cause, side=side)
    bd["ar"] = _uhold(save.db, me, "ar", ar)
    set_cl(bd, 0, now_min)
    bd["stim_at"] = int(now_min)
    out.setdefault("vox", {})[me] = vox_of(ar, 0, True, True)
    out.setdefault("cl", {})[me] = 0
    save_body(save.db, me, bd)
    return {"rung": out["rungs"].get(me), "chain": out["chain"].get(me), "pair": [a, b]}


# W22 (10-11) · live (ไซไฟแฟนตาซี 4 T7-T9): an adult alone with her own body for three turns — `ar` never moved,
# because the only thing that moved a meter was `sex`, and `sex` needs two people. v1 let the Auditor report anyone's
# arousal (body={arousal}); this is that, for one person, through the same tick/step/peak as a sex label.
AROUSE_LEVELS = ("spark", "rise", "surge", "peak")


def arouse(save, who: str, level: str, now_min: int, cause=None, share=None, once=None, by=None, auto=False, **_old) -> dict:
    """④ · one `arouse` label: one adult's WANT moves with no partner act (alone · watching · overhearing · a thought).
    Same shape as apply_sex's result so [INTIMATE] / the voice cue / the directives read it unchanged.
    FB9 F1: an arouse label NEVER books a climax any more (the Narrator chooses who finishes; peakcatch confirms after the
    prose) — level `peak` only feeds the want as `surge`. Old keyword args (player_peak · can_peak · own_hand …) are ignored.
    WANTBOOT 11-20: `by` (the one the label names as the cause — gazed/praised/scent_touch …) that sits on this person's
    `ขึ้นเมื่อ` grows their desire toward that person a little (desire.pull_xp), so attraction can build from the scene
    itself — the card's low restraint then has a target to act on."""
    out = {"peaked": [], "rungs": {}, "vox": {}, "moved": {}, "stage": None, "conceived": None, "sti": [],
           "row": "", "solo": who, "chain": {}, "cause": cause, "cl": {}}
    if level not in AROUSE_LEVELS or not adult(save, who, now_min):
        return out                                         # the age wall again, behind the label's own check
    t = table()
    share, once = share or {}, once if once is not None else new_once()
    bd = tick(body(save.db, who), now_min)
    before = int(bd["ar"])
    ln = urefr(save.db, who, refractory_len(save.actors.get(who), who == PC, body(save.db, who)))
    mult = pace_x(bd, "ar", who == PC) * trig_x(bd, cause, "ar") * chain_x(bd, now_min) * pent_x(bd, now_min) \
        * Fraction(1, max(1, int(share.get(who) or 1))) \
        * _uspeed(save.db, who, None, "ar", 1)            # PACE · MULTI split · UNLK3 · an unlock's speed
    ar, _pk, _held = step_full(bd, "surge" if level == "peak" else level, now_min, ln, peak=False, mult=mult)
    peaked = False
    if ar > before:
        bd["stim_at"] = int(now_min)                       # 10-13 · fed this turn: the cooling hour starts over
    bd["ar"] = _uhold(save.db, who, "ar", ar)
    bd["last_act_at"], bd["last_act_with"] = int(now_min), ""      # PLANSHORT P5 · a scene of their own is a scene
    out["vox"][who] = vox_of(ar, bd.get("cl"), who in (once.get("cl") or ()), peaked)
    out["cl"][who] = int(bd.get("cl") or 0)
    # FACEHAB H1 12-11 · outside the act: a body whose habit is at the top level and whose label names the one who last undid
    # them (ahegao_by) lets the face slip for a moment — once per game day. Only the Auditor's own label counts (a machine
    # `auto` spark never does) · NPC only · the adult wall above already holds. The Narrator gets habit.outside.text (turn.py).
    ho = table()["habit"]["outside"]
    if who != PC and not auto and by and by == bd.get("ahegao_by") and hab_level(bd) == int(ho["level"]) \
            and int(bd.get("face_flash_day") if bd.get("face_flash_day") is not None else -1) != int(now_min) // 1440 \
            and mature(save):
        bd["face_flash_day"] = int(now_min) // 1440
        out["flash"] = by
    save_body(save.db, who, bd)
    # WANTBOOT 11-20 · ความสนใจของร่างกายกลายเป็นความอยากได้ 'คนนั้น': an arouse label whose `by` is a person here
    # and whose cause sits on this card's ขึ้นเมื่อ (a like, not an off) grows the desire toward them — once a turn each.
    if by and by != who and who != PC and (by == PC or by in save.actors) and adult(save, by, now_min):
        if trig_match(bd, cause)[1] == "like" and who not in once.setdefault("pull", set()):
            once["pull"].add(who)
            wx = Fraction(str(t["desire"].get("pull_xp") or 0)) * pace_x(bd, "desire")
            if wx:
                save_pair(save.db, who, by, desire_gain(pair(save.db, who, by), wx))
    return out


def check_label(ev: dict, save, day: int, paid: bool = False):
    """The machine's gate on a `sex` label (None = allowed): the layer is on · adults only · a lock refuses a willing act.
    The ladder never refuses an act that happened (MARK M1) — it only climbs one rung at a time with the desire for it."""
    if not mature(save):
        return "the mature layer is off in this campaign"
    t = table()
    a, b = ev["who"], ev["with"]
    for x in (a, b):                                       # before anything else, whatever the consent
        if not adult(save, x, int(day) * 1440):
            return f"{x} is not an adult — never"
    if b == PC or a == b:
        return None                                        # the PC's own consent is the player's line · ACTS: alone
    cell = compliance(save.db, b, a, day)
    consent = ev.get("consent") or "willing"
    if consent == "willing" and cell == t["consent"]["refused"]:
        return f"{b} has refused {a} (locked) — not willing"
    if consent == "willing" and cell in t["consent"]["blocking"]:
        return f"{b} stands '{cell}' toward {a} — this cannot be willing"
    if paid and sex_worker(save, b):                       # paid for: no ladder, no desire — the age wall and a refusal still hold
        return None
    # MARK M1 (10-15) · live (ไซไฟแฟนตาซี 3 T37-T51): the ladder refused a willing act already on the page 12 times —
    # meter, climax, rung, voice all stood still while the prose went on (why ahegao never once fired). The label is a
    # REPORT of what happened; the ladder only decides whether the stage climbs (apply_sex: one step, desire at the floor).
    return None


# ── corruption's effects on 5C (v1 corruption_effects) ───────────────────────────────────────────
def rel_hooks(db, who):
    """For rel.apply: the ceiling of a person's fear, or None when the layer is off / they are not corrupt enough."""
    if who == PC or not mature_db(db):
        return None
    t = table()
    c = int(body(db, who).get("corrupt", 0))
    if c < t["axes"]["corrupt"]["openly_at"]:
        return None
    cap = max(0, int(t["corruption_effects"]["fear_cap_from"]) - (c - t["axes"]["corrupt"]["openly_at"]) * 5 // 4)
    return Fraction(cap)


def jealousy(save, fact: dict, learners, day: int, turn: int, record=None) -> list:
    """5F 14 · someone on the ladder with the PC (kiss and above) comes to KNOW the PC was intimate with someone else
    → the catalog's `jealous` toward the PC (resent ↑ · trust ↓, scaled by who they are)."""
    from . import rel as REL
    if fact.get("kind") != "intimate" or PC not in fact.get("about", []) or not mature(save):
        return []
    other = next((x for x in fact["about"] if x != PC), None)
    now = int(day) * 1440
    out = []
    for a in learners:
        if a in (PC, other) or a not in save.actors or not adult(save, a, now) or sex_worker(save, a):
            continue                                       # a sex worker does not hold the PC to herself
        h = REL.heart_toward(save.db, a, PC)              # GROW B · a lover is jealous before the first kiss too,
        hx = float((REL.heart_row(save.db, h["id"]) or {}).get("jealous_x", 1)) if h else 1.0   # ×the heart's own share
        if (int(pair(save.db, a, PC)["stage"]) >= 2 or h) and hx > 0:
            from . import circle as CI                     # TRUEHEART 12-27 · what they agreed, how they learned it, what the other is to them
            cx = CI.hurt(save, a, other, fact["id"], int(day), turn)
            if cx <= 0:
                continue                                   # they said yes to this
            scale = float(cx) * (float(table()["sex_worker"]["jealous_x"]) if other and sex_worker(save, other) else 1.0) * hx
            REL.apply(save.db, a, PC, "jealous", day, turn, why=fact["what"][:80], scale=scale)
            out.append(a)
            if record:
                record({"tag": "v2_jealous", "turn": turn, "who": a, "fact": fact["id"]})
    return out


# ── words ────────────────────────────────────────────────────────────────────────────────────────
def _bandw(axis: str, v: int) -> str:
    out = ""
    for lo, w in table()["axes"][axis]["bands"]:
        if int(v) >= lo:
            out = w
    return out


def axes_words(db, aid, toward=None) -> str:
    if aid == PC:
        return ""
    b = body(db, aid)
    ax = table()["axes"]
    bits = [_bandw("shame", b["shame"]), _bandw("corrupt", b["corrupt"]), ax["broken"]["ladder"][int(b["broken"])]]
    if toward:
        bits.append(_bandw("submit", pair(db, aid, toward)["submit"]))
    return "·".join(x for x in bits if x)


def visible_axes(db, aid) -> bool:
    """Outside an intimate scene the Narrator hears the axes only once they show in behaviour (corrupt ≥ 60 · broken)."""
    b = body(db, aid)
    return int(b["corrupt"]) >= table()["axes"]["corrupt"]["openly_at"] or int(b["broken"]) > 0
