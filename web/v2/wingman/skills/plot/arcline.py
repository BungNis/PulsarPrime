"""v2 · Wingman skill plot/arcline (8E-E2 · /เส้นเรื่อง) — the story line in two layers (13.10): arcs (World/plot/arcs.json
`arcs.<id>`) and the beats of an arc (World/plot/beats/<arc>.json `beats.<id>`). A beat keeps a DUTY (13.1): what happens
(one line, no prose) · fn (a duty of data/plot/functions.json) · role {role: id} · effect · when {day, tol} or a condition ·
conds (closed words with real readers, plot.CONDS) · hard lock|flex|cut · feeds. Every id must exist in the save (a person
nobody made is dropped and named in the note — /ปลูกเมล็ด and the NPC room make them).
A timed beat goes out as a schedule card too (Schedule/active/pb_<beat>.json, whole file) — the ONE thing that reaches a
play turn (schedule.tick → [DUE] for the Auditor · knows.pc false: never the Narrator). A beat play already moved on
(near/fired/adapted/cancelled) keeps its card. `backup_for` = a stand-by beat used when that one is cancelled (no card
until then). Also expands an arc (13.10 "ขยาย"): the same call, the next arc's beats."""
import re

ID = "arcline"
ROOM = "plot"
NAME = {"th": "เส้นเรื่อง", "en": "story line"}
GROUP = {"th": "เส้นเรื่อง", "en": "Story line"}
DESC = {"th": "ภาค + บีตที่มีหน้าที่ (เกิดอะไร · ใคร · เมื่อไร · เงื่อนไข · ความแข็ง) · ขยายภาคถัดไป",
        "en": "arcs + duty beats (what · who · when · conditions · hardness) · expand the next arc"}
READS = ["meta", "draft:plot", "plot", "actors", "places", "factions", "days", "vars"]
PROMPT = "plot/arcline.txt"
GATE = "white"
HARD = ["lock", "flex", "cut"]
FOLLOW_MIN = 15               # a beat that follows another comes at least this long after it
CONDS = ["alive", "at_place", "with_pc", "in_faction", "faction_rel", "exists", "pc_knows", "has_power", "beat",
         "after_day", "before_day", "value", "world"]                        # = plot.CONDS (value: UNLK L4 · world: WORLDLINE 12-29)
_S = lambda n: {"type": "string", "maxLength": n}
_ID = {"type": "string", "maxLength": 40}
_COND = {"type": "object", "required": ["c"], "properties": {"c": {"type": "string", "enum": CONDS}}}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["arcs", "beats", "note"],
          "properties": {
              "arcs": {"type": "array", "maxItems": 20, "items": {
                  "type": "object", "additionalProperties": False, "required": ["id", "title"],
                  "properties": {"id": _ID, "title": _S(120), "order": {"type": "integer"}, "fn": _S(200),
                                 "hard": {"type": "string", "enum": HARD}, "feeds": {"type": "array", "items": _ID},
                                 "pin": {"type": "boolean"}, "from_day": {"type": "integer", "minimum": 1},
                                 "to_day": {"type": "integer", "minimum": 1}}}},
              "beats": {"type": "array", "maxItems": 24, "items": {
                  "type": "object", "additionalProperties": False, "required": ["id", "arc", "what", "fn", "hard"],
                  "properties": {"id": _ID, "arc": _ID, "what": _S(160), "fn": _S(40),
                                 "role": {"type": "object", "additionalProperties": _ID}, "effect": _S(200),
                                 "day": {"type": "integer", "minimum": 1},
                                 "at": {"type": "string", "maxLength": 5}, "tol": {"type": "integer", "minimum": 0, "maximum": 60},
                                 "or_cond": _COND, "conds": {"type": "array", "maxItems": 6, "items": _COND},
                                 "hard": {"type": "string", "enum": HARD}, "feeds": {"type": "array", "maxItems": 4, "items": _ID},
                                 "far": {"type": "boolean"}, "to": _ID, "backup_for": _ID, "race": _ID}}},
              "note": _S(800)}}
EXAMPLE = {"arcs": [{"id": "a1", "title": "เงาที่ท่าเรือ", "order": 1, "fn": "เปิดเผยว่ามีหนอนบ่อนในกลุ่ม", "hard": "lock"}],
           "beats": [{"id": "b1", "arc": "a1", "what": "คาเอลทรยศกลุ่มที่สะพาน", "fn": "betray",
                      "role": {"traitor": "kael", "victim": "pc"}, "effect": "เปิดเผยหนอนบ่อน · กลุ่มแตก", "day": 12, "tol": 2, "at": "18:30",
                      "conds": [{"c": "alive", "who": "kael"}], "hard": "flex"}],
           "note": "ภาคแรก 1 บีต: คาเอลทรยศราววันที่ 12"}


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def _known(reads, root):
    actors = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)}
    places = {str(p.get("id")) for p in reads.get("places") or [] if isinstance(p, dict)}
    facs = {str(f.get("id")) for f in reads.get("factions") or [] if isinstance(f, dict)}
    if root is None and not actors:                  # validate(EXAMPLE) — no save
        actors = {"kael", "pc"}
    return actors | {"pc"}, places, facs


def _ref_ok(c, actors, places, facs, beats):
    if c.get("c") == "value":                       # UNLK L4 · a value the registry really has · its people exist
        from web.v2 import vars as V
        if not V.info(str(c.get("v") or "")) or (c.get("to") not in (None, "") and str(c["to"]) not in actors):
            return False
    if c.get("c") == "world":                       # WORLDLINE 12-29 · a lasting fact the world's timeline really keeps
        return f"world:{c.get('id')}" in beats
    for k, pool in (("who", actors), ("actor", actors), ("place", places), ("faction", facs), ("a", facs), ("b", facs), ("id", beats)):
        if c.get(k) not in (None, "") and str(c[k]) not in pool:
            return False
    return True


def clock_min(at):
    """"16:40" → 1000 · None when it is not a clock time."""
    m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", str(at or "").strip())
    return int(m[1]) * 60 + int(m[2]) if m else None


def _order(cards, beats, start_min=None):
    """PLOTFIX 12-26 · beats that follow another ({"c": "beat"}) never fall due before it, whatever the window drew."""
    for _ in range(len(cards)):
        moved = False
        for bid, c in cards.items():
            for x in beats[bid].get("conds") or []:
                p = cards.get(slug(x.get("id"))) if x.get("c") == "beat" else None
                if p and p is not c and p.get("due_min") is not None and c.get("due_min") is not None and c["due_min"] <= p["due_min"]:
                    c["due_min"] = p["due_min"] + FOLLOW_MIN
                    if c.get("window"):
                        c["window"] = [c["window"][0], max(c["window"][1], c["due_min"])]
                    moved = True
        if not moved:
            break


SPACE_MIN = 6 * 60            # beats whose hour nobody named keep this far apart


def _space(cards, beats, fixed=None):
    """TRUEHEART 12-27 ฉ4 · the days the author gave are the order (same day: as written): a beat drawn at random inside its window never
    lands after a later one, nor on top of another (ยานขนส่ง: b9 at 15:00, its own cause b8 drawn at 15:31, three in one afternoon).
    Only the drawn ones move — an hour that was said stays; one that follows another ({"c": "beat"}) is _order's."""
    follows = {b for b, v in beats.items() if any(x.get("c") == "beat" for x in v.get("conds") or [])}
    rows = [(int(beats[b]["when"].get("day") or 0), i, b) for i, b in enumerate(cards) if cards[b].get("due_min") is not None and beats[b]["when"].get("day") and b not in follows]
    ids = [b for _d, _i, b in sorted(rows)]
    free = {b for b in ids if clock_min(beats[b]["when"].get("at")) is None}
    for n in range(len(ids) - 2, -1, -1):                      # backwards: make room before the next one
        c, nx = cards[ids[n]], cards[ids[n + 1]]
        if ids[n] in free and nx["due_min"] - c["due_min"] < SPACE_MIN:
            c["due_min"] = max((c.get("window") or [0])[0], nx["due_min"] - SPACE_MIN)
    for n in range(1, len(ids)):                               # forwards: what is still too close waits
        pv, c = cards[ids[n - 1]], cards[ids[n]]
        if ids[n] in free and c["due_min"] - pv["due_min"] < SPACE_MIN:
            c["due_min"] = pv["due_min"] + SPACE_MIN
            if c.get("window"):
                c["window"] = [c["window"][0], max(c["window"][1], c["due_min"])]


def _card(bid, b, hold, reads):
    """The beat as a schedule card — schedule.create's shape, written whole (due picked once inside the window)."""
    from web.v2 import plot as PL, schedule as SCH
    t = SCH.table()
    grace = int(t["kinds"]["beat"]["grace_min"]) * int(PL.table()["hold"]["grace_x"].get(hold, 1))
    actors = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)}
    owner = next((v for v in (b.get("role") or {}).values() if v in actors), "world")
    cid = f"pb_{bid}"
    card = {"schema": "v2.0", "id": cid, "kind": "beat", "owner": owner, "what": str(b["what"])[:120], "source": "author",
            "state": "set", "grace_min": grace, "knows": {"pc": False, "chars": []},
            "on_due": {"via": "any", "text": str(b.get("effect") or b["what"])[:200]},
            "created": {"t_min": 0, "turn": 0}, "log": [], "plot": {"beat": bid, "arc": b["arc"]}}
    w = PL.window({"day": b.get("day"), "tol": b.get("tol") or 0}) if b.get("day") else None
    if w:
        card["window"] = w
        card["due_min"] = w[0] + int((w[1] - w[0]) * SCH._u(bid, "window", cid))
        hm = clock_min(b.get("at"))
        if hm is not None:                      # PLOTFIX · an hour was said: that day at that hour, never drawn (tol only widens the window)
            card["due_min"] = (int(b["day"]) - 1) * 1440 + hm
    if b.get("to"):
        card["to"] = b["to"]
    if b.get("or_cond"):
        card["cond"] = dict(b["or_cond"])
    return card if (w or b.get("or_cond")) else None


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    root = (ctx or {}).get("db")
    plot = reads.get("plot") or {}
    fns = set((plot.get("functions") or {}).keys())
    if root is None and not fns:
        fns = {"betray", "die", "arrive", "meet", "turn"}
    played = {k for k, s in (plot.get("state") or {}).items() if s and s != "plan"}
    hold = (reads.get("meta") or {}).get("canon_hold") or "mid"
    actors, places, facs = _known(reads, root)
    arc_ids = set((plot.get("arcs") or {}).get("arcs") or {}) | {slug(a.get("id")) for a in proposal.get("arcs") or []}
    beat_ids = set(plot.get("beats") or {}) | {slug(b.get("id")) for b in proposal.get("beats") or []}
    refs = beat_ids | {f"world:{i}" for i in plot.get("world") or {}}
    out, dropped = [], []
    timed, timed_b = {}, {}
    for a in proposal.get("arcs") or []:
        aid = slug(a.get("id"))
        if not aid or not str(a.get("title") or "").strip():
            continue
        v = {"title": str(a["title"]).strip(), "order": int(a.get("order") or 0), "fn": str(a.get("fn") or "").strip(),
             "hard": a.get("hard") if a.get("hard") in HARD else "flex",
             "feeds": [slug(x) for x in a.get("feeds") or [] if slug(x) in arc_ids and slug(x) != aid],
             "pin": bool(a.get("pin")), "detail": "current" if any(slug(b.get("arc")) == aid for b in proposal.get("beats") or []) else "none"}
        if a.get("from_day") or a.get("to_day"):
            v["range"] = {k: int(a[k]) for k in ("from_day", "to_day") if a.get(k)}
        out.append({"file": "World/plot/arcs.json", "key": f"arcs.{aid}", "value": v, "big": False,
                    "address": {"th": f"พล็อต › ภาค › {v['title']}", "en": f"Plot › Arc › {aid}"}})
    for b in proposal.get("beats") or []:
        bid, arc = slug(b.get("id")), slug(b.get("arc"))
        if not bid or arc not in arc_ids or b.get("fn") not in fns or not str(b.get("what") or "").strip():
            dropped.append(str(b.get("id") or "?"))
            continue
        role = {str(r): str(x) for r, x in (b.get("role") or {}).items()
                if str(x) in actors or str(x) in places or str(x) in facs}
        miss = [str(x) for x in (b.get("role") or {}).values() if str(x) not in actors | places | facs]
        conds = [dict(c) for c in b.get("conds") or [] if c.get("c") in CONDS and _ref_ok(c, actors, places, facs, refs)]
        v = {"what": str(b["what"]).strip(), "fn": b["fn"], "role": role, "effect": str(b.get("effect") or "").strip(),
             "when": {**{k: b[k] for k in ("day", "tol") if isinstance(b.get(k), int)},
                      **({"at": str(b["at"]).strip()} if clock_min(b.get("at")) is not None else {})}, "conds": conds,
             "hard": b.get("hard") if b.get("hard") in HARD else "flex",
             "feeds": [slug(x) for x in b.get("feeds") or [] if slug(x) in beat_ids and slug(x) != bid][:4],
             "far": bool(b.get("far")), "origin": {"by": "wingman"}}
        if slug(b.get("to")) in places:                 # PLOTFIX · where the event leaves the people in it
            v["to"] = slug(b["to"])
        if b.get("fn") == "first_contact" and slug(b.get("race")):      # NR · the race this duty introduces (beat argument, not a role)
            v["race"] = slug(b["race"])
        oc = b.get("or_cond")
        if isinstance(oc, dict) and oc.get("c") in CONDS and _ref_ok(oc, actors, places, facs, refs):
            v["when"]["or_cond"] = dict(oc)
        if b.get("backup_for") and slug(b["backup_for"]) in beat_ids:
            v["backup_for"] = slug(b["backup_for"])
        th = f"พล็อต › {arc} › {v['what'][:60]}" + (f" (ไม่มีการ์ด: {', '.join(miss)})" if miss else "")
        out.append({"file": f"World/plot/beats/{arc}.json", "key": f"beats.{bid}", "value": v, "big": False,
                    "address": {"th": th, "en": f"Plot › {arc} › {bid}"}})
        if v["far"] or v.get("backup_for") or bid in played:
            continue
        card = _card(bid, dict(v, arc=arc, day=v["when"].get("day"), tol=v["when"].get("tol"), at=v["when"].get("at"), or_cond=v["when"].get("or_cond")),
                     hold, reads)
        if card:
            timed[bid], timed_b[bid] = card, v
            out.append({"file": f"Schedule/active/pb_{bid}.json", "key": "", "value": card, "big": False,
                        "address": {"th": f"พล็อต › นัดหมายบีต › {v['what'][:60]}", "en": f"Plot › Beat card › {bid}"}})
    _space(timed, timed_b)
    _order(timed, timed_b)
    return out
