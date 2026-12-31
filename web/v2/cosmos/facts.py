"""MAPGEN G5b · what the two models are TOLD about the cosmos (prompt side). Cosmos saves only: every function here returns "" / None when the
campaign has no World/cosmos/rules.json, so the prompts of every other save stay byte for byte what they were.

    places_line(save)           [PLACES] chosen by tier (never a flat list that grows): the chain of the range the PC is in · its siblings · one hop
                                from the chain · what the story uses (homes of the people in the scene) · the rest as a count. Sorted by id inside a tier.
    travel_line(tc)             [TRAVEL] with the real ways: jump hops / days / fuel instead of "on foot" when the place is off-planet
    truth(save, here)           [COSMOS] for the AUDITOR: the generator's true facts about here and the systems in jump range
    believed(save, here)        [WORLD-VIEW] for the NARRATOR: only what the character knows or believes (era + fog + the era's map error); no unknown
                                system is named; gravity of here is given from the first round (Q23)
    label_notes(save)           the static lines for the Auditor's label list (layer A): by=jump|flight|orbit, `use`, long trips, refusal codes

Facts ride in layer B (per scene), never in the pinned cache A; only label_notes and the [PLACES] tiers are in A (they change when the PC changes range
or hears of a place, like the old list did). Nothing here names a place or a campaign.
"""
import math

from .. import atlas
from ..scene import PC
from . import world as W

CAP_PLACES = 40          # same ceiling the flat list had (atlas table prompt_known_max); the tiers below add up to at most this
CAP_TIER = {"chain": 8, "siblings": 10, "hop": 10, "story": 8}
CAP_NEAR_SYS = 5         # systems named in the facts
CAP_TRAVEL = 6           # off-range destinations priced in [TRAVEL]


def on(save) -> bool:
    return W.enabled(save.db)


def _known_how(save, pid):
    k = atlas.known(save)
    if k is None:
        return "known"
    return (k["places"].get(pid) or {}).get("how")


def _sys_pid_of(c, i):
    """the place id a system answers to: a hand-made pin sits on it, else cs<i>"""
    p = c.pinned_by_sys().get(int(i))
    return p["place"] if p else W.sys_pid(i)


def _kind(save, pid):
    from . import journey as J
    return J._kind_of_card(save.places.get(pid))


# ── [PLACES] by tier ────────────────────────────────────────────────────────────────────────────
def _place_item(save, pid):
    p = save.places[pid] or {}
    return (f"{pid}={p.get('name', pid)}" + (f" (in {p['parent']})" if p.get("parent") else "")
            + (f" (near {','.join(p.get('near') or [])})" if p.get("near") else ""))


def places_line(save) -> str:
    if not on(save):
        return ""
    from . import journey as J
    known = set(atlas.known_places(save))
    if not known:
        return ""
    here = save.where(PC)
    here = here if here in save.places else next(iter(save.places), None)
    rng = J.range_of(save, here) if here else None
    chain = [q for q in (atlas.chain(save, rng) if rng else []) if q in known]
    # one hop = a place joined by a route to something in the chain (the range itself first), siblings = same parent as the range
    edges = atlas.edges(save)
    hop = set()
    for q in chain[:3]:
        for e in edges.get(q) or []:
            if not e.get("hidden") and e["to"] in known:
                hop.add(e["to"])
    par = (save.places.get(rng) or {}).get("parent") if rng else None
    sib = {q for q, v in save.places.items() if q in known and (v or {}).get("parent") == par and q != rng} if par else set()
    kids = {q for q, v in save.places.items() if q in known and (v or {}).get("parent") == rng} if rng else set()
    story = set()
    for a in save.actors:                                 # COST 12-27 · everyone's home, not the homes of who stands here: this line sits in the pinned
        if a == PC:                                       # part A, and each time somebody came in or left everything after it was paid in full again
            continue
        h = (save.actors.get(a) or {}).get("home")
        if h and h in known:
            story.add(h)
    tiers = [("chain", chain), ("siblings", sorted(sib)), ("hop", sorted(hop | kids)), ("story", sorted(story))]
    out, seen = [], set()
    for name, ids in tiers:
        n = 0
        for q in (sorted(ids) if name != "chain" else ids):     # the chain keeps root-first order; every other tier is sorted by id
            if q in seen or q not in save.places:
                continue
            if n >= CAP_TIER[name] or len(out) >= CAP_PLACES:
                break
            seen.add(q)
            out.append(q)
            n += 1
    rest = len(known) - len(out)                          # COST 12-27 · no number: one place learned ("9 more" → "10 more") made everything after it in part A miss the cache
    return "[PLACES] " + " · ".join(_place_item(save, q) for q in out) + (" · …and more (known, named when the story needs them)" if rest > 0 else "")


# ── the ship and the ways ───────────────────────────────────────────────────────────────────────
def _days(mins: float) -> str:
    return f"~{mins / 1440:.1f} days" if mins >= 2880 else (f"~{mins / 60:.0f} h" if mins >= 120 else f"{int(mins)} min")


def ship_words(save) -> str:
    s = W.ship(save.db)
    per = float(s.get("per_ly") or 0) or 1.0
    if s.get("fuel") is None:
        fuel = "fuel unlimited"
    else:
        left = int(float(s["fuel"]) // max(per * float(s["range_ly"]), 1e-9))
        fuel = f"fuel for {left} more full hop{'s' if left != 1 else ''}"
    prof = s.get("profile")
    head = "ship" + (f" ({prof})" if prof and prof != "stock" else "")
    ext = []
    if s.get("lane_ly_h") is not None:
        ext.append(f"lane {float(s['lane_ly_h']):g} ly/h")
    if s.get("charge_h") is not None:
        ext.append(f"charge {float(s['charge_h']):g} h")
    if s.get("flight_au_day") is not None:
        ext.append(f"{float(s['flight_au_day']):g} AU/day")
    elif s.get("flight_h_per_au") is not None:
        ext.append(f"{float(s['flight_h_per_au']):g} h/AU")
    return f"{head}: jump range {float(s['range_ly']):g} ly · {fuel}" + ((" · " + " · ".join(ext)) if ext else "")


def _far_off_range(save, here):
    """known system-level places off the PC's range, the nearest first by light-years (stable: ties by id)"""
    from . import journey as J
    c = W.ctx(save.db)
    me = W.sys_of(save, here)
    if me is None:
        return []
    r0 = J.range_of(save, here)
    ax, ay = c.g.pos[me]
    rows = []
    for q in atlas.known_places(save):
        v = save.places.get(q) or {}
        s = (v.get("cosmos") or {}).get("sys")
        pin = W.pins(save.db).get(q) or {}
        pin = {} if pin.get("at") else pin                # STARTPIN · a deep pin is already on the card
        s = pin.get("sys") if s is None and not pin.get("body") else s
        if s is None or J.range_of(save, q) == r0 or (W.sys_of(save, q) == me and _kind(save, q) == "system"):
            continue
        if _kind(save, q) not in ("system", "planet", "moon", "station", None):
            continue
        bx, by_ = c.g.pos[int(s)]
        rows.append((math.hypot(float(ax - bx), float(ay - by_)), q))
    rows.sort()
    seen, out = set(), []
    for d, q in rows:
        s = W.sys_of(save, q)
        if s in seen:
            continue
        seen.add(s)
        out.append((d, q))
    return out[:CAP_TRAVEL]


def travel_line(tc):
    """None = not a cosmos save (the old [TRAVEL] stands). Same-range places keep the old words (on foot); the places off the PC's planet/station/
    ship are priced by what the machine says: jump hops + days + fuel (never 'on foot' to another star)."""
    save = tc.save
    if not on(save):
        return None
    from . import journey as J
    shut = [f"{q} ({atlas.refuse_text({'to': save.place_name(q), 'why': w})})" for q, _m, w in atlas.exits(save, tc.here, tc.now_min) if w]
    near = set(save.near(tc.here))
    r0 = J.range_of(save, tc.here)
    far = sorted(((m, q) for q, m in atlas.reach(save, tc.here, t_min=tc.now_min, gates=False).items()
                  if q not in near and atlas.pc_knows_place(save, q) and m > 2 and J.range_of(save, q) == r0), key=lambda x: (x[0], x[1]))
    now_ok = atlas.reach(save, tc.here, t_min=tc.now_min)
    cap = int(atlas.table(save.db)["prompt_known_max"]) // 2
    bits = []
    if shut:
        bits.append("shut now: " + " · ".join(shut))
    if far:
        bits.append("beyond next door (on foot): " + " · ".join(f"{q} {atlas.dist_word(m)}" + ("" if q in now_ok else " (shut now)") for m, q in far[:cap]))
    off = []
    for _d, q in _far_off_range(save, tc.here):
        r = atlas.find(save, tc.here, q, t_min=tc.now_min, method="walk")
        if not r.get("ok"):
            off.append(f"{q} ✗{r.get('why')}")
            continue
        way = (r["legs"][-1][3] if r.get("legs") else "")
        if r.get("hops"):
            word = "lane" if way == "hyperlane" else "jump"
            w = f"{word} {r['hops']} hop{'s' if r['hops'] != 1 else ''} {_days(r['min'])}"
        elif way == "flight":
            w = f"flight {_days(r['min'])}"
        else:
            w = atlas.dist_word(r["min"])
        off.append(f"{q} {w}" + (" (lived as a time skip)" if r.get("long") else ""))
    if off:
        bits.append("by ship: " + " · ".join(off) + " | " + ship_words(save))
    elif bits:
        bits.append(ship_words(save))
    return ("[TRAVEL] " + " | ".join(bits)) if bits else ""


# ── facts about here ────────────────────────────────────────────────────────────────────────────
def _gravity(save, here):
    env = atlas.inherit(save, here, "env") or {}
    g = (env.get("gravity") or {}) if isinstance(env, dict) else {}
    if g.get("g") is not None:
        return float(g["g"]), g.get("mode")
    for q in atlas.chain(save, here):
        c = (save.places.get(q) or {}).get("cosmos") or {}
        if c.get("gravity_g") is not None:
            return float(c["gravity_g"]), None
    return None, None


def _near_systems(save, here):
    """[(sys index, ly)] within one jump of the PC's system, nearest first"""
    c = W.ctx(save.db)
    me = W.sys_of(save, here)
    if me is None:
        return None, []
    rng = float(W.ship(save.db)["range_ly"])
    e, ln = c.g.edges, c.g.elen
    out = []
    for (a, b), l in zip(e.tolist(), ln.tolist()):
        if a == me or b == me:
            if float(l) <= rng:
                out.append((int(b if a == me else a), float(l)))
    out.sort(key=lambda x: (x[1], x[0]))
    return me, out


def _knows_sys(save, c, j):
    """None = the character has never heard of it · "been" | "heard" | "map" | "known" """
    from . import journey as J
    pid = _sys_pid_of(c, j)
    if pid in save.places:
        return _known_how(save, pid)
    return J.knows(save, {"sys": int(j)})


def _zone(c, j):
    from . import journey as J
    return {"forbidden": "no-jump zone", "stand_off": "stand-off", "reduced": "reduced"}.get(J._forbidden(c, j))


# ── SPACE3D S6 · what the map says around the PC (marks · sector · chokepoint · hint) ───────────────────────────────────────────────────────────
# Lines sit in layer B (per scene) with the rest of [WORLD-VIEW]/[COSMOS]: they change only when the PC moves or a map is gained (no clock, no news marks),
# so they never churn the pinned cache A. Narrator = what the held maps show + ONE hint of broad kinds; Auditor = the real data incl. secrets.
CAP_B_CHARS, CAP_T_CHARS = 330, 420          # added chars per view (~110 / ~140 tokens at chars/3); the disc world gets a third of it
HINT_ORDER = ["mil", "underground", "gov", "corp", "frontier"]
HINT_WORD = {"mil": "ทางทหาร", "underground": "ใต้ดิน", "gov": "ทางการ", "corp": "ธุรกิจ", "frontier": "สัญญาณลึกลับ"}
TIER_WORD = {"military": "mil", "underground": "under", "government": "gov", "corporate": "corp", "public": "pub"}
CHECK_TYPES = ("chokest", "customs", "toll", "navalbase", "fort", "dmz", "border")        # a checkpoint or a naval presence at a chokepoint
PRI_TYPES = CHECK_TYPES + ("capital", "secadm", "freeport", "disputed", "pirate", "restricted", "nocontact", "junction")


def _s6_hops(c) -> int:
    from . import adjust as ADJ
    from . import maptiers as MT
    n = int(ADJ.num(c.pack, "extra.facts_gen.hops", 2) or 2)
    n = max(1, min(4, n))
    return n if MT.is_armband(c.g) else 1


def _s6_fit(head, items, left, sep=", "):
    """head + as many items as fit in `left` chars -> (text, used chars) ; "" when not even one fits"""
    out = []
    for it in items:
        t = head + sep.join(out + [it])
        if len(t) + 3 > left:
            break
        out.append(it)
    if not out:
        return "", 0
    t = head + sep.join(out)
    return t, len(t) + 3


def _s6_group_of(by_type, tid):
    return (by_type.get(tid) or {}).get("group")


def _s6_marks(save, c, me, N, author):
    """[(hop, pri, type, sys, row-tiers)] marks within N hops (public rule: only what the held maps show; author: every placed mark, no news)"""
    from . import marks as MK, maptiers as MT
    d = MK._hop_set(c, me, N)
    near = {int(i) for i in (d >= 0).nonzero()[0].tolist() if d[i] <= N}
    holders = MT.held(save)
    rows = MK.visible(c.db, holders, author=author, only=near)
    out, seen = [], set()
    for r in rows:
        if r.get("temp") or r["natural"]:
            continue
        k = (r["type"], r["sys"])
        if k in seen:
            continue
        seen.add(k)
        out.append((int(d[r["sys"]]), 0 if r["type"] in PRI_TYPES else 1, r["type"], int(r["sys"]), list(r["tiers"])))
    return out, near, d


def _s6_item(c, row, th, here, secret):
    h, _p, tid, sy, tiers = row
    nm = "here" if sy == here else f"{c.name_of(sy)}/{h}"
    tag = ""
    if secret and "public" not in tiers:
        tag = "[" + TIER_WORD.get(tiers[0], tiers[0]) + "]"
    return f"{th[tid]}{tag}@{nm}"


def _s6_choke(save, c, me, d, known, author, rows):
    """the chokepoint phrases: this system and its neighbours one hop away that sit on a bridge lane -> the single-route fact (+ the checkpoint marks there)"""
    from . import marks as MK
    g = c.g
    out, done, used = [], set(), set()
    ed = g.meta.get("choke_edges") or []
    th = {t["id"]: t["th"] for t in MK.types()}
    secn = g.meta.get("sector_names") or []

    def sec(i):
        try:
            k = int(g.sec[i]) if g.explored is not None else -1
        except Exception:
            k = -1
        return secn[k] if 0 <= k < len(secn) else None
    cand = [me] + sorted((int(i) for i in (d == 1).nonzero()[0].tolist() if (g.flags[int(i)] & GXF_CHOKE)), key=lambda i: i)
    for s in cand:
        if not (g.flags[s] & GXF_CHOKE) or (not author and not known[s]):
            continue
        es = [e for e in ed if int(e[0]) == s or int(e[1]) == s]
        e = es[0] if es else None
        if e is not None and (int(e[0]), int(e[1])) in done:
            continue
        done.add((int(e[0]), int(e[1])) if e is not None else (s, s))
        if e is None:
            out.append(f"{c.name_of(s)} is a CHOKEPOINT: the single lane through it, no way around")
        else:
            a, b = int(e[0]), int(e[1])
            sa, sb = sec(a), sec(b)
            way = f"the ONLY lane between {sa} and {sb}" if sa and sb and sa != sb else f"the ONLY lane joining {c.name_of(a)} and {c.name_of(b)}"
            out.append(f"{c.name_of(s)} is a CHOKEPOINT, {way}" + (f" (cuts off {int(e[2])} systems)" if author else ""))
        ck = [r for r in rows if r[3] == s and r[2] in CHECK_TYPES]
        used |= {(r[2], r[3]) for r in ck}
        out[-1] = ("here: " if s == me else "next door: ") + out[-1] + ((" · checkpoint: " + ", ".join(th[r[2]] for r in ck[:3])) if ck else "")
        if len(out) >= 2:
            break
    return out, used


GXF_CHOKE = 2        # galaxy.FL_CHOKE


def _s6_extra(save, c, me, here, author) -> str:
    """the S6 text added to believed() (author=False) or truth() (author=True) -> "" when there is nothing to add"""
    from . import marks as MK, sysmarks as SM, maptiers as MT
    arm = MT.is_armband(c.g)
    N = _s6_hops(c)
    cap = (CAP_T_CHARS if author else CAP_B_CHARS) // (1 if arm else 3)
    th = {t["id"]: t["th"] for t in MK.types()}
    grp = {t["id"]: t["group"] for t in MK.types()}
    holders = MT.held(save)
    rows, near, d = _s6_marks(save, c, me, N, author)
    known = MT.known_system_mask(c, holders, c.db)
    parts, used = [], 0

    def put(txt):
        nonlocal used
        if txt and used + len(txt) + 3 <= cap:
            parts.append(txt)
            used += len(txt) + 3
            return True
        return False
    if arm:
        secn = c.g.meta.get("sector_names") or []
        k = int(c.g.sec[me]) if c.g.sec is not None else -1
        if 0 <= k < len(secn):
            put(f"sector: {secn[k]}")
    ch, used_ck = _s6_choke(save, c, me, d, known, author, rows)
    for t in ch:
        put(t)
    rows = [r for r in rows if (r[2], r[3]) not in used_ck]
    if not author:
        pub = MK.visible(c.db, holders, only=near)
        see = {(r["type"], r["sys"]) for r in pub}
        every = [r for r in MK.visible(c.db, holders, author=True, only=near) if not r.get("temp") and not r["natural"] and (r["type"], r["sys"]) not in see]
        kinds = {grp.get(r["type"]) for r in every}
        sy_see = {x[0] for x in SM.visible(c.db, me, holders)["types"]}
        sy_all = SM.visible(c.db, me, holders, author=True)["types"]
        sbt = {t["id"]: t for t in SM.types()}
        kinds |= {sbt[x[0]]["group"] for x in sy_all if x[0] not in sy_see and not x[3] and not x[4]}
        ks = [k for k in HINT_ORDER if k in kinds]
        if ks:
            put("มีบางอย่างที่แผนที่ของคุณไม่แสดงอยู่แถวนี้ (" + "/".join(HINT_WORD[k] for k in ks[:3]) + ")")
        sysrows = SM.visible(c.db, me, holders)
    else:
        sysrows = SM.visible(c.db, me, holders, author=True)
        lanes = _s6_lanes(c, near, me)
        if lanes:
            put("hidden lanes: " + ", ".join(lanes))
    sth = {t["id"]: t["th"] for t in SM.types()}
    cnt = {}
    for t, r in zip([sysrows["types"][x[0]] for x in sysrows["rows"]], sysrows["rows"]):
        if not t[3] and not t[4]:
            cnt[t[0]] = cnt.get(t[0], 0) + 1
    sit = [sth[k] + (f"×{n}" if n > 1 else "") for k, n in cnt.items()]
    if sit:
        txt, _u = _s6_fit("in system: ", sit, cap - used, ", ")
        put(txt)
    rows.sort(key=lambda r: ((0 if "public" not in r[4] else 1) if author else 0, r[0], r[1], r[2], r[3]))
    its = [_s6_item(c, r, th, me, author) for r in rows]
    if its:
        txt, _u = _s6_fit("marks (name@system/hops): ", its, cap - used, ", ")
        put(txt)
    return " · ".join(parts)


def _s6_lanes(c, near, me):
    """the lanes the public map never shows within reach: smuggle · secret (faction) · frontier -> up to 3 'A-B[kind]'"""
    from . import maptiers as MT
    if not MT.is_armband(c.g):
        return []
    L, g = MT.lanes(c), c.g
    out = []
    for e, ((a, b), code) in enumerate(zip(g.edges.tolist(), L.code.tolist())):
        if code == MT.C_PUBLIC or (a not in near and b not in near):
            continue
        k = {MT.C_FRONTIER: "frontier", MT.C_SMUGGLE: "smuggle"}.get(code, f"secret:{g.faction_name(code - MT.C_SECRET)}")
        out.append((0 if code != MT.C_FRONTIER else 1, a, b, k))
    out.sort()
    return [f"{c.name_of(a)}-{c.name_of(b)}[{k}]" for _p, a, b, k in out[:3]]


def truth(save, here) -> str:
    """for the AUDITOR · the generator's own facts (it may use them to judge what the story says; the Narrator never gets this block)"""
    if not on(save) or here not in save.places:
        return ""
    from . import civ, materialize as M
    c = W.ctx(save.db)
    me, near = _near_systems(save, here)
    if me is None:
        return ""
    gs, sc = c.g.system(me), civ.system_civ(c.cg, me)
    g, mode = _gravity(save, here)
    bits = [f"here: system {c.name_of(me)} ({gs.get('star_th') or 'star'} · {M.TIER_TH.get(sc['tier'], sc['tier'])}"
            + (f" · held by {sc['owner_name']}" if sc.get("owner_name") else "") + ")"]
    if g is not None:
        bits.append(f"gravity here {g:g} g" + (f" ({mode})" if mode else ""))
    items = []
    for j, ly in near[:CAP_NEAR_SYS]:
        z = _zone(c, j)
        items.append(f"{c.name_of(j)}={_sys_pid_of(c, j)} {ly:.1f}ly" + (f" [{z}]" if z else ""))
    if items:
        bits.append("in one jump: " + ", ".join(items))
    try:                                                      # COSMOSVAR B2 · the anchor station / gate of this system
        from . import anchor as AN
        if AN.cfg(c.pack).get("enabled") and AN.station_sys(c, me):
            edge = float(c.system(me).get("edge_au") or 0.0)
            bits.append(f"anchor station: {AN.card(c, me)['name']} at {edge:g} AU (services: {', '.join(AN.services(c, me)) or 'none'})")
        e = AN.gate(W.overrides(save.db), me)
        if e and e.get("blocked"):
            bits.append(f"anchor blocked: by {e.get('by') or 'unknown'}" + (f" — {e.get('note')}" if e.get("note") else ""))
    except Exception:
        pass
    bits.append(ship_words(save))
    try:                                                      # SPACE3D S6 · marks / sector / chokepoint / hidden lanes within N hops (real data, secrets included)
        x = _s6_extra(save, c, me, here, True)
        if x:
            bits.append(x)
    except Exception:
        pass
    try:                                                      # PLANET P7 · on an armband ground: the real sites (restricted too), every situation and fixed hazard around here
        from . import planet as PL
        x = PL.ground_facts(save, here, True)
        if x:
            bits.append(x)
    except Exception:
        pass
    return "[COSMOS] " + " · ".join(bits)


def believed(save, here) -> str:
    """for the NARRATOR · only what the character knows or believes: here (gravity from the first round) · the systems they have been to / heard of
    (name + what was said) · the era's map (how far it reaches, how wrong). Systems they know nothing of are not named."""
    if not on(save) or here not in save.places:
        return ""
    from . import surface as S, materialize as M
    c = W.ctx(save.db)
    me, near = _near_systems(save, here)
    if me is None:
        return ""
    g, mode = _gravity(save, here)
    bits = [f"you are in the {c.name_of(me)} system"]
    if g is not None:
        bits.append(f"gravity here {g:g} g — the body feels it" + (f" ({mode})" if mode else ""))
    try:                                                      # COSMOSVAR B2 · what the character knows of this system's anchor
        from . import anchor as AN
        how_me = _knows_sys(save, c, me)
        if AN.cfg(c.pack).get("enabled") and AN.station_sys(c, me) and how_me:
            edge = float(c.system(me).get("edge_au") or 0.0)
            bits.append(f"anchor station of this system: {AN.card(c, me)['name']} at {edge:g} AU")
        e = AN.gate(W.overrides(save.db), me)
        if e and e.get("blocked") and how_me:
            bits.append(f"anchor blocked: by {e.get('by') or 'unknown'}")
    except Exception:
        pass
    seen, hear_n = [], 0
    for j, ly in near:
        how = _knows_sys(save, c, j)
        if how is None:
            hear_n += 1
            continue
        about = ""
        if how in ("heard", "map"):
            r = M.rumour(save, {"sys": int(j)})
            about = f": {r['about']}" if r and r.get("about") else ""
        seen.append(f"{c.name_of(j)} ({'been' if how == 'been' else 'heard of' if how in ('heard', 'map') else 'known'}{about})")
    if seen:
        bits.append("known beyond: " + " · ".join(seen[:CAP_NEAR_SYS]))
    if hear_n:
        bits.append(f"{hear_n} more star systems lie in reach that the character knows nothing of — never name or describe them; if the story takes them there "
                    "and they are SEEN in person, describe what is seen")
    try:
        ma = S.tech_era(W.rules(save.db).get("tech"), pack=W.ctx(save.db).pack)["map_accuracy"]
        bits.append("maps of this era: " + ("whole planet known" if ma["knows_whole_planet"] else f"known out to ~{int(ma['known_radius_km'])} km only")
                    + f" · positions off by ~{ma['position_error_frac'] * 100:.2g}%")
    except Exception:
        pass
    try:                                                      # SPACE3D S6 · what the held maps show around here + one hint that more exists (broad kinds, no names)
        x = _s6_extra(save, c, me, here, False)
        if x:
            bits.append(x)
    except Exception:
        pass
    try:                                                      # PLANET P7 · on an armband ground: form · climate · this region · the sites the held maps show · what is known locally (no restricted site)
        from . import planet as PL
        x = PL.ground_facts(save, here, False)
        if x:
            bits.append(x)
    except Exception:
        pass
    return "[WORLD-VIEW] (what the character knows or believes, not the whole truth) " + " · ".join(bits)


# ── the Auditor's label notes (layer A, static per campaign) ────────────────────────────────────
def _use_ids() -> str:
    from . import overrides
    return "|".join(u["id"] for u in overrides.uses()["uses"])


LABEL_NOTES = ("[COSMOS] move `by` may also be jump or hyperlane (between stars; the machine picks the route by the ship's range/fuel or the fixed lanes; charge time included) · flight (inside a system) · "
               "orbit (surface<->orbit); name the place, never the minutes · place new/found may carry `use` = what the place is for "
               "({USES}) so the machine plots it in a fitting district · the PC's ship flying anywhere (to a star, a planet, a station) is the PC's `move` to that place by jump/flight/orbit, the crew who go along each their own move — NEVER `place relocate` of the ship for it (relocate is only for a ship moved while the PC is not aboard) · a journey of hours to days is accepted: the machine lives it as a time skip for the real minutes, then the character is there (name only the place) · refusals — no_fuel (refuel first) · no_jump_zone (cannot enter that system by jump) · "
               "hidden (the character does not know the way — never reveal a place they have not heard of)")


MAP_NOTE = ("[MAPS] place op map {name:`<tier>[:<faction id>]`,by:holder `pc`|NPC id,about:how} only when the story shows that holder actually obtaining a higher star map "
            "(bought · given by rank or membership · stolen · hacked) — infer it from the story, never write it for a map not obtained, never for the public map · tiers: {TIERS} · factions: {FACS}")


def map_note(save) -> str:
    """SPACE3D S2 · the one rule line for the `map` op: only in an armband cosmos (static per campaign: tier ids + faction names are fixed by the galaxy and the tier table)"""
    from . import maptiers as MT
    c = W.ctx(save.db)
    if not MT.is_armband(c.g):
        return ""
    tab = MT.table(save.db)
    tiers = " · ".join(f"{t}{'(+faction)' if r.get('per_faction') else ''}" for t, r in tab["tiers"].items() if t != "public")
    facs = " · ".join(f"{f}={n}" for f, n in MT.faction_ids(c).items())
    return MAP_NOTE.replace("{TIERS}", tiers).replace("{FACS}", facs)


def label_notes(save) -> str:
    if not on(save):
        return ""
    n = LABEL_NOTES.replace("{USES}", _use_ids())
    m = map_note(save)
    return n + (" · " + m if m else "")
