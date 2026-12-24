"""Inventory, knowledge, world time, worldbook, canon block

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import difflib
import hashlib
import json
import math
import re
from web.engine.clock import set_story_clock
from web.engine.clock import set_story_start
from web.engine.storage import _atomic_write_json
from web.engine.storage import _swallow
from web.engine.storage import clamp
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
def _inv_key(x) -> str:
    """One entry of inventory_changes.add/remove → the id it refers to.

    Both shapes are real and always have been: a bare id ("ดาบเหล็ก") and an object the model built
    for itself ({"name":"iPhone รุ่นท็อป","qty":1}). _item_label has accepted both since the Play UI
    needed to print them — but the WRITE path below only ever handled the bare one and did
    `idx.get(add)` on whatever arrived, so an object raised `TypeError: unhashable type: 'dict'`
    from inside the turn's write-set. That is not a silent wrong value: the exception escapes
    _apply_turn, the whole batch is discarded, and the turn loses every unrelated change it made.
    Caught live 2026-08-02 on the first real purchase of a durable item."""
    if isinstance(x, dict):
        return str(x.get("id") or x.get("name") or "").strip()
    return str(x or "").strip()

def _inv_qty(x) -> int:
    """How many that entry is worth. Only an object can say; a bare id has always meant one, and
    still does. Bounded so a malformed number cannot mint a warehouse."""
    if isinstance(x, dict):
        try:    return max(1, min(999, int(x.get("qty", 1))))
        except (TypeError, ValueError): return 1
    return 1

def _apply_inventory(inv_ch: dict, db: Path):
    path = db/"PC"/"03_Inventory.json"
    inv  = H.load_json(path)
    # heal pre-existing duplicates: collapse same-id entries, summing qty (auto-migration)
    merged, order = {}, []
    for it in inv.get("items", []):
        key = it.get("id") or it.get("name")
        if key in merged: merged[key]["qty"] = merged[key].get("qty",1) + it.get("qty",1)
        else: merged[key] = dict(it); merged[key].setdefault("qty",1); order.append(key)
    items = [merged[k] for k in order]
    idx = {(it.get("id") or it.get("name")): it for it in items}
    for raw in inv_ch.get("remove",[]):                 # remove = decrement qty, drop entry at 0
        rem = _inv_key(raw)
        it  = idx.get(rem) if rem else None
        if it:
            it["qty"] = it.get("qty",1) - _inv_qty(raw)
            if it["qty"] <= 0: items = [x for x in items if x is not it]; idx.pop(rem, None)
    for raw in inv_ch.get("add",[]):                    # add = qty up if owned, else new entry
        add = _inv_key(raw)
        if not add:                                     # an empty or shapeless entry names nothing
            continue
        it, n = idx.get(add), _inv_qty(raw)
        if it: it["qty"] = it.get("qty",1) + n
        else:
            new = {"id":add,"name":add,"qty":n,"condition":"good"}; items.append(new); idx[add] = new
    inv["items"] = items; H.save_json(path, inv)

def _apply_currency(delta, db: Path):
    """Apply a SIGNED currency delta to the PC's balance (engine keeps the running total; floor 0)."""
    path = db/"PC"/"03_Inventory.json"
    inv  = H.load_json(path)
    try: d = int(delta)
    except (TypeError, ValueError): return
    inv["currency"] = max(0, inv.get("currency", 0) + d)
    H.save_json(path, inv)

def _apply_law(law: dict, db: Path):
    path = db/"World"/"06_Active_Laws.json"
    data = H.load_json(path); laws = data.get("laws",[])
    law.setdefault("is_active", True); laws.append(law)
    data["laws"] = laws; H.save_json(path, data)

def fact_text(f) -> str:
    """A known_fact's words, whether it is a bare string (every save before 2026-08-21) or the
    stamped {"t","turn"} form written since. Readers must go through this — the two shapes coexist
    on disk forever, because rewriting a player's history to add a turn number nobody recorded
    would be inventing it."""
    if isinstance(f, dict):
        return str(f.get("t") or "").strip()
    return str(f or "").strip()


def fact_turn(f):
    """The turn a fact was learned on, or None for the unstamped legacy shape."""
    return f.get("turn") if isinstance(f, dict) and isinstance(f.get("turn"), int) else None


def apply_knowledge(auditor_out: dict, db: Path, turn: int = 0):
    """Accumulate what the PC learned (turn_summary.new_knowledge) into mental.known_facts — a persistent
    story variable fed back to the Auditor each turn so learned facts aren't forgotten. Deduped, bounded.

    💥💥 Until 2026-08-21 this was APPEND-ONLY with no way out, and that is the whole of เจ้านาย's
    *"ทำอย่างถึงเสร็จแล้วพอฉากต่อมากลับไปทำเฉย"*. Two campaigns, same shape:
      · Rattanakosin `known_facts[0]` = "แบบแปลน TR-01 … **ที่ยังไม่เสร็จ**", written while it was
        true. T27 finished it. T30 finished it again. T51 the story went back to "ยังค้างอยู่", and
        at T52 เจ้านาย had to type the correction himself: *"ก็เพราะมันเสร็จแล้ว…มิจำเป็นต้องวาดอีก"*
      · Spider Man `known_facts[1]` = "สไปเดอร์เกิร์ลบาดเจ็บสาหัสและ**หมดสติ**", recorded at T10.
        She is speaking by T23 and eating dinner at T87 — and every one of the ~64 turns in between
        fed the Narrator a line saying she was unconscious.
    🔑 The Narrator was never confused. It was obeying, every turn, a fact we kept telling it.

    Two changes, and the second matters more than the first:
      ① `turn_summary.stale_knowledge` retires a fact the world has moved past.
      ② every fact is STAMPED with the turn it was learned. A fact with no date reads as timeless
         truth; "learned at turn 2" reads as what it is — something that was true 85 turns ago.
         The stamp costs nothing, needs no model cooperation, and works on the facts already stored.
    ⛔ A retired fact is DROPPED, not archived under a "false" flag: it goes into a prompt, and a
    line saying "this is no longer true" is still a line about it — the Narrator would keep writing
    around it. The Eternal_Log keeps the history; this file is the working set."""
    ts    = (auditor_out.get("turn_summary", {}) or {})
    facts = [str(f).strip() for f in (ts.get("new_knowledge") or []) if str(f).strip()]
    stale = [str(f).strip() for f in (ts.get("stale_knowledge") or []) if str(f).strip()]
    if not facts and not stale:
        return
    mp = db / "PC" / "02_Mental.json"; m = H.load_json(mp)
    known = list(m.get("known_facts") or [])
    # Retire first, so a turn that both corrects an old fact and states the new one lands cleanly
    # instead of the new line being deduped against the very fact it replaces.
    if stale:
        def _dead(entry) -> bool:
            t = fact_text(entry)
            # Substring either way: the Auditor rarely echoes a stored fact to the character, and
            # demanding an exact match is how a retirement channel ends up never firing.
            return any(s == t or s in t or t in s for s in stale if len(s) >= 6)
        known = [e for e in known if not _dead(e)]
    seen = {fact_text(e) for e in known}
    for f in facts:
        if f not in seen:
            known.append({"t": f, "turn": int(turn or 0)}); seen.add(f)
    m["known_facts"] = known[-30:]            # keep the most recent 30
    H.save_json(mp, m)

# ════════════════════════════════════════════════════════════════════════════
#  §19 · WORLDBOOK & CANON — permanent truth of the world
#       สมุดโลก + แคนนอน (ความจริงถาวรที่ลืมไม่ได้)
# ════════════════════════════════════════════════════════════════════════════
def apply_setup(uf: dict, db: Path):
    """Persist setup data (world/pc/start, manual or auto-created) into the campaign DB."""
    wd = uf.get("world_data") or {}
    if wd:
        hp = db/"World"/"05_History.json"; h = H.load_json(hp)
        for k in ("world_name", "era", "backstory"):
            if wd.get(k): h[k] = wd[k]
        H.save_json(hp, h)
    sd = uf.get("start_data") or {}
    if sd:
        gp = db/"World"/"01_Geography.json"; g = H.load_json(gp)
        loc = g.get("current_location") or {}
        name  = sd.get("location_name") or sd.get("name")
        desc  = sd.get("location_description") or sd.get("description")
        biome = (sd.get("biome") or "").strip().lower()
        if name:  loc["name"] = name
        if desc:  loc["description"] = desc
        if biome: loc["biome"] = biome          # so the start area runs its own encounter table
        loc.setdefault("id", "start")
        g["current_location"] = loc
        H.save_json(gp, g)
    pd = uf.get("pc_data") or {}
    if pd:
        mp = db/"PC"/"02_Mental.json"; m = H.load_json(mp)
        m["profile"] = {k: pd[k] for k in ("name", "description") if pd.get(k)}
        H.save_json(mp, m)

def _apply_world_time(db: Path, wu: dict, authored: bool = False) -> None:
    """Record the world's climate, its own calendar, any plot-driven weather — and, when the AUTHOR
    is the one talking, the date the story begins.

    One function because there are two doors — the Wingman build tab and a play turn — and a rule
    written twice is a rule that gets fixed once (the [TWO_CLOCKS] lesson: Auditor's copy was
    updated, the Narrator's was not, and the half nobody edited is the half the author read).

    `authored` marks the build-tab door, and ONLY it may set `start_date`. Moving the story's origin
    slides the whole ruler under everything already dated — every beat's due_day, every age, every
    countdown — so it is an author's act by nature. In the build tab the author is literally the one
    speaking, and เจ้านายเคาะ 2026-08-22 that this is where a calendar gets set. On a play turn the
    model already has the right channel for "the date is now X" (explicit_date, which moves the clock
    forward and never rewinds); letting it move the ORIGIN mid-story would rewrite the past instead.
    The flag is belt-and-braces — Prompts/Auditor/World.txt asks for start_date and the play core
    does not — because the cheapest guard against a field arriving where nobody meant it to is the
    one that does not depend on a prompt staying the way it is today."""
    if not isinstance(wu, dict):
        return
    clim = wu.get("climate"); wov = wu.get("weather_override"); wcal = wu.get("world_calendar")
    sdate = str(wu.get("start_date") or "").strip() if authored else ""
    stime = str(wu.get("start_time") or "").strip() if authored else ""
    if stime:
        # The hour half of the same declaration. Author-only for the same reason start_date is: on a
        # play turn the model's channel for "it is now X o'clock" is skip_to, which moves the clock
        # FORWARD through the pacing gate — setting the origin instead would silently re-time every
        # turn already logged. set_story_clock holds the rest of the rules (turn 0 only; the author
        # outranks the opening scene) so that the two doors cannot drift apart.
        _ipc = db / "Index" / "Turn_Index.json"
        _ixc = H.load_index(db)
        if set_story_clock(_ixc, stime, cfg=H.load_cfg(), authored=True):
            H.save_json(_ipc, _ixc)
    if sdate:
        # The author declaring where their story begins — any direction, exactly like the calendar
        # panel's own control, and stamped as theirs so no later in-play date is mistaken for a
        # fresh origin (see clock.anchor_story_date). Validation lives in set_story_start; a
        # malformed date simply does not land rather than half-landing.
        _ip = db / "Index" / "Turn_Index.json"
        _ix = H.load_index(db)
        if set_story_start(_ix, sdate[:10]):
            H.save_json(_ip, _ix)
            # A dated world is one that shows its dates — and an author who names their story's
            # first day has answered the display question just as plainly as clicking the switch.
            H.save_campaign_meta(db, {"ingame_date": True, "date_display_set": True})
    if not (clim or wov or wcal):
        return
    gp2 = db / "World" / "01_Geography.json"; g2 = H.load_json(gp2)
    if isinstance(clim, dict) and (clim.get("preset") or clim.get("seasons")):
        _pre  = str(clim.get("preset") or "").strip()
        _rows = clim.get("seasons")
        keep = {}
        if _pre in H.CLIMATE_PRESETS:
            keep["preset"] = _pre
        if isinstance(_rows, list) and _rows:
            keep["seasons"] = [r for r in _rows if isinstance(r, dict) and r.get("code")][:12]
        if keep:
            g2["climate"] = keep
    if isinstance(wcal, dict) and wcal.get("months"):
        # Stored raw and validated on READ by world_calendar(), which is the only thing that ever
        # interprets it — one validator instead of two that can disagree. Setting it changes how
        # dates PRINT, never what day it is: game_day is untouched, so no beat moves.
        g2["world_calendar"] = {"months": wcal.get("months"), "start": wcal.get("start") or {}}
    if isinstance(wov, dict) and str(wov.get("code") or "").strip():
        try:
            _days = max(0, min(30, int(wov.get("days", 1))))     # a storm is weather, not a climate
        except (TypeError, ValueError):
            _days = 1
        _today = H.clock_day(H.load_index(db))
        g2["weather_override"] = {"code": str(wov["code"]).strip()[:12],
                                  "until_day": _today + _days}
    H.save_json(gp2, g2)

def apply_world(wu: dict, db: Path):
    """Persist in-game world deltas (reputation/faction/economy/tech) to the existing World DB files."""
    if not wu:
        return
    rep = wu.get("reputation") or {}
    nf  = wu.get("new_faction")
    if rep or (isinstance(nf, dict) and nf.get("name")):
        pp = db/"World"/"02_Politics.json"; pol = H.load_json(pp)
        pcrep = pol.get("pc_reputation", {})
        for fac, d in rep.items():
            try: pcrep[fac] = clamp(pcrep.get(fac, 50) + int(d))
            except (TypeError, ValueError): pass
        pol["pc_reputation"] = pcrep
        if isinstance(nf, dict) and nf.get("name"):
            facs = pol.get("factions", [])
            names = {f.get("name") if isinstance(f, dict) else f for f in facs}
            if nf["name"] not in names:
                facs.append(nf)
            pol["factions"] = facs
        H.save_json(pp, pol)
    # The world's own division of its year, and a storm the plot needs. Both live on the geography
    # record beside the places they describe. Written here rather than invented at read time: a
    # climate is a fact ABOUT a world (it does not change), while the override is explicitly
    # temporary and carries the day it expires on, so nothing has to remember to clear it.
    _apply_world_time(db, wu)                    # play turn — start_date is not the model's to move
    es = wu.get("economy_state"); note = wu.get("market_note")
    if es or note:
        ep = db/"World"/"03_Economy.json"; eco = H.load_json(ep)
        if es: eco["economic_state"] = es
        if note:
            # Bounded register, not an append-only log — this was the one world-layer field with
            # no cap and no dedup (found 2026-07-22 while auditing the status system). Newest
            # segments win; a repeated note is state that hasn't changed, not news worth stacking.
            segs = [s for s in (eco.get("market_notes", "") or "").split(" | ") if s]
            note = str(note).strip()
            if note and note not in segs:
                segs.append(note)
            while len(segs) > 1 and len(" | ".join(segs)) > H.MARKET_NOTES_CAP:
                segs.pop(0)                       # oldest whole note first
            eco["market_notes"] = " | ".join(segs)[-H.MARKET_NOTES_CAP:]   # slice = one-giant-note fallback
        H.save_json(ep, eco)
    tl = wu.get("tech_level")
    if tl:
        tp = db/"World"/"04_Magic_Tech.json"; tch = H.load_json(tp)
        tch["tech_level"] = tl
        H.save_json(tp, tch)

# ─── World Canon (Worldbook) ─────────────────────────────────────────────────
# The lore the player builds during world-creation (and genuine world shifts in
# play) is distilled into a permanent, compact canon. Unlike recall (lexical,
# truncated, evictable) the canon is injected always-on into BOTH cores every
# turn — so world facts never fall out of context or get cut to a snippet.

WORLDBOOK_CAP = 200   # keep the newest N canon entries (older lore stays in the .txt logs)

def load_worldbook(db: Path) -> dict:
    wb = H.load_json(db / "World" / "00_Worldbook.json")
    if not isinstance(wb, dict) or not isinstance(wb.get("entries"), list):
        return {"entries": []}
    return wb

def save_worldbook(db: Path, wb: dict):
    H.save_json(db / "World" / "00_Worldbook.json", wb)

def _canon_norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()

def _cap_worldbook(ents: list) -> list:
    """Keep the newest N — but PIN author-built canon so the world the author deliberately built never
    silently falls out of the always-on block as play piles up new facts (raw .txt logs keep all)."""
    if len(ents) <= WORLDBOOK_CAP:
        return ents
    n_pinned = sum(1 for e in ents if isinstance(e, dict) and e.get("source") == "author")
    room = max(0, WORLDBOOK_CAP - n_pinned)
    keep = {id(e) for e in [e for e in ents
                            if not (isinstance(e, dict) and e.get("source") == "author")][-room:]}
    return [e for e in ents if (isinstance(e, dict) and e.get("source") == "author") or id(e) in keep]

def _next_wb_num(ents: list) -> int:
    return max([int(str(e.get("id", "0")).lstrip("wb") or 0) for e in ents
                if isinstance(e, dict)] or [0])

# How alike two canon lines must be before the newer one is treated as a RESTATEMENT of the older
# rather than a new fact. Measured on the live corpus, the two populations separate cleanly:
#   0.90 / 0.93  a genuine restatement ("the Federation is the central government uniting…")
#   0.61 / 0.62  the SAME TEMPLATE about DIFFERENT subjects (Lucen vs Hellgate — two real planets,
#                Pathfinder vs Academia — two real ships)
# so the threshold sits high, well above the template band: merging those would delete planets.
CANON_SAME_FACT = 0.85

def _canon_similar(text: str, ents: list) -> dict | None:
    """The existing entry this line is a restatement of, or None. Compared on normalized text so
    punctuation/spacing noise doesn't hide a match."""
    norm = _canon_norm(text)
    if not norm:
        return None
    best, best_r = None, 0.0
    for e in ents:
        if not isinstance(e, dict):
            continue
        other = _canon_norm(e.get("text", ""))
        if not other:
            continue
        # cheap length gate first: texts of very different length can't clear a high ratio
        if min(len(norm), len(other)) / max(len(norm), len(other)) < CANON_SAME_FACT:
            continue
        r = difflib.SequenceMatcher(None, norm, other).ratio()
        if r > best_r:
            best, best_r = e, r
    return best if best_r >= CANON_SAME_FACT else None

def add_canon_entries(db: Path, items: list, turn: int, source: str = "build"):
    """Record distilled lore in the worldbook as a REGISTRY, not a pile.

    Used to be append-only with exact-text dedup, so the model restating a fact it had already
    established (measured: 3 of 20 entries in one live 6-turn run, at 0.90-0.93 similarity — twice
    over-writing what the AUTHOR had written) stacked a second, slightly different copy of the same
    truth. Two copies that drift apart is exactly how the world starts contradicting itself. Now a
    restatement updates the entry in place; only genuinely new facts get a new id.
    Each entry carries a [Chk:] signature so authorship/tamper is verifiable (Level C)."""
    if not items:
        return
    wb   = load_worldbook(db)
    ents = wb.get("entries", [])
    seen = {_canon_norm(e.get("text", "")) for e in ents if isinstance(e, dict)}
    nid  = _next_wb_num(ents)
    for it in items:
        if isinstance(it, dict):
            topic, text = (it.get("topic") or "").strip(), (it.get("text") or "").strip()
        else:
            topic, text = "", str(it).strip()
        norm = _canon_norm(text)
        if not norm or norm in seen:
            continue
        tgt = _canon_similar(text, ents)
        if tgt is not None:
            # A restatement. Keep the fuller wording (more detail survives), but never let a later
            # ai/play line demote a fact the AUTHOR established — their source stays theirs.
            if len(text) > len(tgt.get("text", "")):
                keep_src = tgt.get("source") if tgt.get("source") == "author" else source
                update_canon_entry(tgt, text, keep_src, turn)
                seen.add(norm)
            continue
        seen.add(norm)
        nid += 1
        eid = f"wb{nid}"
        ents.append({"id": eid, "topic": topic, "text": text, "turn": turn, "source": source,
                     "chk": H.compute_chk(f"{eid}|{text}|{source}|{turn}")})
    wb["entries"] = _cap_worldbook(ents)
    save_worldbook(db, wb)

def update_canon_entry(entry: dict, text: str, source: str, turn: int) -> None:
    """Refine an existing worldbook entry IN PLACE (World build UPDATE action). Author confirmation
    firms a previously ai/provisional fact to established. Re-signs [Chk:] on the new state."""
    entry["text"] = text
    entry["turn"] = turn
    if source == "author":
        entry["source"] = "author"
    entry["chk"] = H.compute_chk(f"{entry.get('id')}|{text}|{entry.get('source')}|{turn}")

# ─── Canon intake guard: what is allowed to become a PERMANENT world fact ────
# The three turn_summary fields feeding apply_canon are, by their own schema, a summary of THIS
# TURN — not a statement about what is permanently true. So events ("moved from the ship to the
# dock"), clock values ("the current date is 1 Jan 2465") and momentary character states end up
# filed as eternal world truths, sent to the model every turn forever, and eventually contradicting
# both the tracker and each other. These rules reject the cases that can be identified WITHOUT
# asking a model — deliberately HIGH-PRECISION: a wrong rejection loses a fact permanently, while
# a wrong acceptance only adds clutter (which the registry upsert can later overwrite). Every rule
# here was measured against the real corpus (761 stored entries + every turn_summary in the logs)
# and tuned until it produced ZERO false positives; a rule that could not reach zero was dropped.
_CANON_NOW  = r"(?:ปัจจุบัน|ตอนนี้|ขณะนี้|วันนี้|current(?:ly)?|today|\bnow\b)"
_CANON_TIME = r"(?:วันที่|เวลา|วัน|เดือน|ปี|นาฬิกา|โมง|date|time|day|year|clock)"
CANON_REJECT_RULES = (
    # (rule name, pattern) — the clock owns the current date/time, not the worldbook. Both halves
    # require BOTH a time word and a "now" marker, so historical statements ("founded in 2192") and
    # "the colony is now the largest exporter" still pass — bare "now" is far too common to reject.
    ("time",  re.compile(_CANON_TIME + r"[^\n]{0,12}" + _CANON_NOW, re.I)),
    ("time",  re.compile(_CANON_NOW + r"[^\n]{0,12}" + _CANON_TIME, re.I)),
    # a transitional state pinned to "right now" is by definition not permanent
    # 40 chars was too tight — a live turn produced "กำลังประมวลสถานการณ์…ในขณะนี้" with 57 between
    ("state", re.compile(r"(?:ยังไม่|เริ่ม|กำลัง)[^\n]{0,90}(?:ในตอนนี้|ตอนนี้|ขณะนี้|ในขณะนี้)")),
    # same shape in English (this engine ships an English showcase; the first version of these rules
    # was Thai-only, so an EN campaign got almost no guard at all — measured 3 of 10 bad lines caught)
    ("state", re.compile(r"\b(?:is|are|was|were|feels?|felt|remains?|still)\b[^\n]{0,90}"
                         r"(?:right now|at the moment|for now)", re.I)),
    # the state files own the PC's numbers
    ("state", re.compile(r"\b(?:hp|stamina|mp|mental_state)\b\s*[:=]?\s*\d", re.I)),
    # authoring metadata, not a fact inside the universe
    ("meta",  re.compile(r"^tags\s*:", re.I)),
    ("meta",  re.compile(r"โทน(?:หลัก)?(?:ของ)?(?:เรื่อง|เกม)[^\n]{0,10}(?:คือ|เป็น)")),
    ("meta",  re.compile(r"^the (?:main |overall |primary )?(?:tone|genre|theme) of the "
                         r"(?:story|game|world|setting)\b", re.I)),
    ("meta",  re.compile(r"(?:ยังไม่ได้กำหนด|รอการขยาย|รอกำหนด|ยังไม่ระบุ)")),
    ("meta",  re.compile(r"\b(?:not yet defined|to be defined|awaits? expansion)\b", re.I)),
)
# A bare movement record is an event; the story summary already carries it. Kept narrow on purpose:
# the first draft matched any movement verb and rejected "hyperlanes heading for the inner rim" and
# "travel to Earth requires a permit" — both permanent. So it must START with the verb, stay short,
# and carry no rule/definition marker.
# English needs the destination too: "Moved from X to Y" is a movement record, but "Moved cargo is
# taxed at the outer rim rate" is trade law that merely starts with the same word.
CANON_MOVE_HEAD  = re.compile(r"^(?:ย้าย|เดินทาง|ออกเดินทาง|มุ่งหน้า|เคลื่อนย้าย"
                              r"|(?:moved?|travell?ed|departed|arrived|headed|went|relocated)\b"
                              r"[^\n]{0,40}\b(?:to|from|into|toward)\b)", re.I)
CANON_RULEISH    = re.compile(r"(?:ต้อง|ห้าม|ทุก|แบ่งเป็น|ประกอบด้วย|หมายถึง|ได้แก่|คือ|เป็นระบบ|กฎ|ข้อจำกัด"
                              r"|\b(?:must|requires?|forbidden|all |consists? of|means|refers? to|is a|are a)\b)", re.I)
CANON_MOVE_MAX   = 90
CANON_REJECT_LOG = 200        # keep the most recent N rejections for inspection

def canon_reject_reason(text: str) -> str:
    """Which guard rule rejects this line ('' = may enter the worldbook)."""
    t = (text or "").strip()
    if not t:
        return "empty"
    for name, pat in CANON_REJECT_RULES:
        if pat.search(t):
            return name
    if CANON_MOVE_HEAD.match(t) and len(t) <= CANON_MOVE_MAX and not CANON_RULEISH.search(t):
        return "move"
    return ""

def log_canon_rejected(db: Path, rejected: list, turn: int):
    """Record what the guard turned away so a bad rule is VISIBLE instead of silently eating facts.
    Bounded, best-effort: this is diagnostics, never a reason to fail a turn."""
    if not rejected:
        return
    try:
        p = db / "Index" / "Canon_Rejected.json"
        log = H.load_json(p)
        rows = log.get("rejected") if isinstance(log, dict) else None
        rows = rows if isinstance(rows, list) else []
        for topic, text, why in rejected:
            rows.append({"turn": turn, "why": why, "topic": topic, "text": text})
        H.save_json(p, {"rejected": rows[-CANON_REJECT_LOG:]})
    except Exception:                                  # diagnostics must never break the turn
        pass

def apply_canon(auditor_out: dict, db: Path, turn: int, game_started: bool, chrysalis: bool = False):
    """Capture world canon from the Auditor's turn_summary — EVERY turn, pre-game AND in-play.
    Lore capture must NOT stop once the game starts: the old code recorded new_knowledge/notes
    only while game_started=false, so every world fact learned in play (mirror-world mechanics,
    elemental minerals, guardians…) silently vanished from the Worldbook from T-start onward.
    Now world_changes + new_knowledge are always gathered (important_notes is NOT — see below);
    new_knowledge still also feeds mental.known_facts via apply_knowledge — here it additionally
    lands as world lore. Everything gathered then passes the intake guard, which drops the lines
    that are true only for this turn. Chrysalis: in-play facts go to the PROVISIONAL pool first
    (promoted only once confirmed)."""
    ts = auditor_out.get("turn_summary", {}) or {}
    items = []
    for wc in (ts.get("world_changes") or []):
        if str(wc).strip():
            items.append({"topic": "world", "text": str(wc).strip()})
    for nk in (ts.get("new_knowledge") or []):                      # was pre-game only → now always
        if str(nk).strip():
            items.append({"topic": "lore", "text": str(nk).strip()})
    # important_notes deliberately does NOT feed canon. Measured over every note this engine has
    # ever produced (6 in the historical logs + 6 in a fresh 6-turn live run = 12/12): not one was
    # a permanent world fact. They are scene state — "the officer keeps watching closely", "Nebula
    # feels nervous", "Nebula is processing the situation right now" — true for a moment and false
    # soon after, yet they were being filed as eternal truth and re-sent every turn forever. The
    # note still reaches the tracker and the turn log; it just stops pretending to be world canon.
    # guard the gate: turn-scoped lines (clock values, bare movement, momentary states, authoring
    # metadata) are not permanent world facts — drop them here, and record what was dropped
    kept, rejected = [], []
    for it in items:
        why = canon_reject_reason(it.get("text", ""))
        (rejected.append((it.get("topic", ""), it.get("text", ""), why)) if why else kept.append(it))
    log_canon_rejected(db, rejected, turn)
    items = kept
    if not items:
        return
    if not game_started:
        add_canon_entries(db, items, turn, source="build")          # vetted setup → permanent
    elif chrysalis:
        add_provisional(db, items, turn, source="play")             # quarantine until confirmed
    else:
        add_canon_entries(db, items, turn, source="play")           # straight to canon

def format_canon(db: Path, budget_chars: int = 2500, scene_text: str = "") -> str:
    """Compact always-on canon block from disk (used by the Narrator call site)."""
    return H.render_canon(load_worldbook(db).get("entries", []), budget_chars, scene_text)

def stable_head_block(db: Path, name: str, fresh: str, turn: int, cfg: dict, key: str) -> str:
    """Hold a head block still for a few turns so the prompt cache can actually pay.

    Everything the Narrator is sent BEFORE the live window is, from the provider's point of view, one
    long prefix — and a prefix earns the cheap rate only if it is byte-identical to the previous
    request's. Canon is re-ranked against the current scene every turn (render_canon's three lanes),
    which measured 2026-07-30 changes ~1% of its text and costs 100% of the discount: same story, same
    shared history, canon re-ranked = 0.0% cache credit, canon held still = 89.1%.

    So the ranking still happens — just not every turn. It is redone when the scene it was ranked for
    has actually moved on: `refresh_turns` elapsed, the party changed location, the worldbook grew, or
    the budget changed (`key` carries those). Staleness is cheap here because the newest facts are ALSO
    sitting in the live window a few messages later; canon is the long memory, not the recent one.

    `refresh_turns <= 0` returns `fresh` untouched — byte-identical to the behaviour before this
    existed, which is what every existing campaign and test keeps getting until the switch is set."""
    n = int((cfg or {}).get("canon_refresh_turns", 0) or 0)
    if n <= 0 or not fresh:
        return fresh
    p = db / "Index" / f"Stable_{name}.json"
    c = H.load_json(p) or {}
    age = int(turn) - int(c.get("turn", -10 ** 9))
    # age < 0 means the story moved BACKWARDS (undo / restore): the cached text describes a future
    # that no longer happened, so it is rebuilt rather than trusted.
    if c.get("key") == key and isinstance(c.get("text"), str) and 0 <= age < n:
        return c["text"]
    try:
        _atomic_write_json(p, {"text": fresh, "turn": int(turn), "key": key})
    except Exception as e:
        _swallow("canon.freeze", e)      # a cache that cannot be written must not cost the turn
    return fresh

def canon_freeze_key(state: dict, wb_n: int, bud: dict, secrets_blk: str = "") -> str:
    """What has to change before the frozen head is worth rebuilding.

    Named and separate from the call site because WHICH terms belong in it is the whole behaviour:
    a term that moves every turn turns the freeze off without anyone noticing, and the only symptom
    is a bill. Three sessions chased that symptom before the terms were written down here.

    IN, because each genuinely means "the ranking is now for a scene that no longer exists":
      location   — the party moved, so the facts about what is on screen changed
      wb_n       — the worldbook grew, so there are facts the ranking never saw
      budgets    — in COARSE 4k buckets, because they are derived from a per-turn measurement of the
                   briefing and drift by a few hundred chars even when nothing happened
      secrets_blk— 🔐 a secret the author just wrote must reach the very NEXT turn. Freezing it out
                   would leave the Narrator speaking for a cast whose knowledge the engine has
                   already changed, for as many turns as `canon_refresh_turns` allows — the digest's
                   [UNSEEN] lesson repeated exactly: 🔑 a cached block whose key ignores a new input
                   does not go wrong, it goes SILENT. Hashed, not inlined (the key is compared, never
                   read), and a TRAILING argument so no existing caller changes.

    OUT, deliberately:
      cross_ref  — picked against this turn's player input, so its emptiness flips with the player's
                   wording (measured: 51 of 54 narrate calls on ไปเรื่อยๆ T55-T103 rebuilt on exactly
                   the turns bool(cross_ref) flipped). It rides inside the frozen text instead.
      the reference block and the scene text — same reason: both are re-picked per turn by design."""
    loc = ((state.get("geography") or {}).get("current_location") or {}).get("id", "-")
    _sec = hashlib.sha1((secrets_blk or "").encode("utf-8")).hexdigest()[:8] if secrets_blk else "-"
    return (f"{loc}|{int(wb_n)}"
            f"|{int((bud or {}).get('canon', 0)) // 4000}"
            f"|{int((bud or {}).get('reference', 0)) // 4000}"
            f"|{_sec}")

# ─── Canon selection: which world facts get a seat this turn ─────────────────
# The worldbook grows without limit (a 52-turn campaign already holds 159 entries /
# 23k chars) but the block sent to the model is a fixed budget — so past a certain
# length, MOST of what the world knows about itself is dropped every single turn.
# Dropping by recency alone (the old behaviour) means facts established in the
# middle of a long story stop existing for the model, and it starts contradicting
# its own world. Unlike history, canon has no recall lane to bring them back.
#
# So the budget is split into three lanes instead:
#   PINNED   — the spine (author-written + rules). Always true, always sent, first.
#   RELEVANT — scored against the CURRENT scene, so the facts about what's on screen
#              right now are present even if they were established 300 turns ago.
#   RECENT   — newest facts, for continuity with what just happened.
# Purely lexical (no LLM, no extra call): the same tokenizer as recall, so Thai works.
CANON_PIN_TOPICS   = {"rule", "law", "rules"}   # world-defining topics, pinned like author entries
CANON_PIN_RATIO    = 0.65   # ceiling for the pinned lane (never starves the other two)
CANON_RECENT_RATIO = 0.15   # ceiling for the recency lane

def _canon_score(ents: list, scene_text: str) -> dict:
    """id(entry) → lexical relevance of that entry to the current scene. IDF-weighted so a
    rare shared term (a name, a place) outweighs a common one. 0 for everything when there
    is no scene text, which collapses the caller back to the old recency ordering."""
    q = set(H._tokenize(scene_text or ""))
    if not q or not ents:
        return {}
    toks, df = {}, {}
    for e in ents:
        t = set(H._tokenize(e.get("text", "")))
        toks[id(e)] = t
        for term in t:
            df[term] = df.get(term, 0) + 1
    N = len(ents)
    out = {}
    for e in ents:
        shared = q & toks[id(e)]
        if shared:
            out[id(e)] = sum(math.log((N + 1) / (df.get(term, 0) + 1)) + 1.0 for term in shared)
    return out

def render_canon(ents: list, budget_chars: int = 2500, scene_text: str = "") -> str:
    """Compact always-on canon block, grouped by topic, within budget.
    With `scene_text` the three lanes above decide who gets a seat; without it this falls back
    to plain author-first / newest-first ordering.

    NOTE the fallback is not byte-identical to the pre-2026-07-19 version, on purpose: that one
    grouped by topic FIRST and then spent the budget group by group, so author entries whose
    topic sorted late were dropped even though they were meant to be pinned (measured on a real
    campaign: only 5 of 20 author entries survived). Selection now runs in entry order and
    grouping is presentation only, so pinned means pinned."""
    if not ents:
        return ""
    valid = [e for e in ents if isinstance(e, dict) and (e.get("text") or "").strip()]
    if not valid:
        return ""

    def _is_pinned(e):
        return e.get("source") == "author" or str(e.get("topic") or "").lower() in CANON_PIN_TOPICS

    def _stable_lanes():
        """ลำดับตายตัว ไม่ขึ้นกับฉาก — เส้นทางเดิมของกิ่ง `scene_text=""` เป๊ะทุกไบต์"""
        _p = [e for e in valid if e.get("source") == "author"]
        return [(_p + [e for e in reversed(valid) if e.get("source") != "author"], 1.0)]

    def _scene_lanes():
        scores  = H._canon_score(valid, scene_text)
        # The pinned lane gets first claim, but when the spine itself overflows its share
        # (a real campaign already has 2.5k chars of author canon against a 2.5k budget)
        # something must go — so order pinned by scene relevance too, and let the ones that
        # matter to what is on screen right now be the ones that survive. Ordering only:
        # a pinned entry still outranks every unpinned entry regardless of score.
        pinned  = sorted([e for e in valid if _is_pinned(e)],
                         key=lambda e: (-scores.get(id(e), 0.0), int(e.get("turn", 0) or 0)))
        rest    = [e for e in valid if not _is_pinned(e)]
        by_score  = sorted(rest, key=lambda e: (-scores.get(id(e), 0.0), -int(e.get("turn", 0) or 0)))
        by_recent = sorted(rest, key=lambda e: -int(e.get("turn", 0) or 0))
        return [(pinned, CANON_PIN_RATIO),
                ([e for e in by_score if scores.get(id(e), 0.0) > 0], CANON_PIN_RATIO + CANON_RECENT_RATIO),
                (by_recent, 0.90),
                (by_score, 1.0)]           # last lane: spend anything still unspent, best-scoring first

    # Pick entries lane by lane, charging each one what it will really cost to render
    # (its row, plus its topic header the first time that topic appears).
    def _pick(lanes):
        picked, seen, used, topics_used = [], set(), 0, set()
        for lane, ratio in lanes:
            lane_cap = int(budget_chars * ratio)
            for e in lane:
                if id(e) in seen:
                    continue
                topic = e.get("topic") or "world"
                cost  = len(e.get("text", "").strip()) + 3                  # "- text\n"
                if topic not in topics_used:
                    cost += len(f"[{topic}]") + 1
                if used + cost > min(lane_cap, budget_chars) and picked:
                    break
                picked.append(e); seen.add(id(e)); used += cost; topics_used.add(topic)
        return picked

    # 💰 การจัดอันดับตามฉากมีหน้าที่เดียว: **ตัดสินว่าใครจะได้ที่นั่งเมื่อที่ไม่พอ**
    #    ถ้าทุกใบพอดีงบอยู่แล้ว มันไม่ได้เลือกอะไรเลย — มันแค่ **สลับลำดับบรรทัด**
    #    แล้วลำดับที่สลับทุกเทิร์นคือสิ่งที่ฆ่าพรีฟิกซ์แคชของทั้งสองคอร์
    #    (วัด 2026-09-06 · 20/20 แคมเปญบนเครื่องนี้ **ไม่มีใบไหน canon ถูกตัดสักรายการ** ·
    #     ความยาวเท่ากันเป๊ะทุกฉาก แต่แฮชต่างกัน 14/20 ใบ ⇒ เนื้อเดิม ลำดับใหม่ จ่ายเต็มราคา)
    # 🔑 เช็คด้วย "ลองเก็บด้วยลำดับตายตัวก่อน แล้วดูว่าตกใครไหม" ไม่ใช่คำนวณต้นทุนซ้ำเอง —
    #    ไม้บรรทัดที่ไม่ได้เดินบนโค้ดตัวจริง คือไม้บรรทัดที่ล้าสมัยเงียบ ๆ ได้
    picked = _pick(_stable_lanes())
    if scene_text and len(picked) < len(valid):        # ที่ไม่พอจริง ⇒ ต้องเลือก ⇒ ให้ฉากเป็นคนเลือก
        picked = _pick(_scene_lanes())

    groups: dict = {}
    for e in picked:                        # keep the on-disk order inside each topic (readable, stable)
        groups.setdefault(e.get("topic") or "world", []).append(e.get("text", "").strip())
    lines = []
    for topic, texts in groups.items():
        lines.append(f"[{topic}]")
        lines += [f"- {t}" for t in texts]
    return "\n".join(lines)

# ─── Chrysalis: provisional canon quarantine (anti butterfly-effect) ──────────
PROVISIONAL_CAP = 60   # bound the quarantine pool (raw turn .txt keeps the full truth regardless)

# ════════════════════════════════════════════════════════════════════════════
#  §20 · PROVISIONAL CANON + worldbook compile
#       แคนนอนชั่วคราว (Chrysalis) + คอมไพล์สมุดโลกก่อนส่ง
# ════════════════════════════════════════════════════════════════════════════
def load_provisional(db: Path) -> dict:
    pv = H.load_json(db / "World" / "00_Worldbook_Provisional.json")
    if not isinstance(pv, dict) or not isinstance(pv.get("entries"), list):
        return {"entries": []}
    return pv

def save_provisional(db: Path, pv: dict):
    H.save_json(db / "World" / "00_Worldbook_Provisional.json", pv)

def add_provisional(db: Path, items: list, turn: int, source: str = "play"):
    """Stage in-play facts as provisional. Recurrence (same normalized text) bumps hits;
    facts already in permanent canon are skipped."""
    if not items:
        return
    pv   = load_provisional(db); ents = pv.get("entries", [])
    perm = {_canon_norm(e.get("text", "")) for e in load_worldbook(db).get("entries", []) if isinstance(e, dict)}
    by_norm = {e.get("norm"): e for e in ents if isinstance(e, dict)}
    nid = max([int(str(e.get("id", "0")).lstrip("pv") or 0) for e in ents if isinstance(e, dict)] or [0])
    for it in items:
        text  = (it.get("text") if isinstance(it, dict) else str(it)).strip()
        topic = (it.get("topic") if isinstance(it, dict) else "") or ""
        norm  = _canon_norm(text)
        if not norm or norm in perm:
            continue
        if norm in by_norm:                                   # recurrence → confirm signal
            e = by_norm[norm]; e["hits"] = e.get("hits", 1) + 1; e["last_seen_turn"] = turn
        else:
            nid += 1
            e = {"id": f"pv{nid}", "topic": topic, "text": text, "norm": norm,
                 "first_turn": turn, "last_seen_turn": turn, "hits": 1, "source": source}
            ents.append(e); by_norm[norm] = e
    pv["entries"] = ents[-PROVISIONAL_CAP:]
    save_provisional(db, pv)

def promote_and_expire_provisional(db: Path, turn: int, player_input: str, cfg: dict):
    """Each turn: promote provisional facts that are confirmed (repeated >=hits, or the
    player engaged with them); fade out stale ones. Faded facts remain in the raw turn log."""
    pv = load_provisional(db); ents = pv.get("entries", [])
    if not ents:
        return
    hits_need = int(cfg.get("chrysalis_hits", 2))
    window    = int(cfg.get("chrysalis_window", 12))
    overlap_t = float(cfg.get("chrysalis_touch_overlap", 0.5))
    p_tok     = set(H._tokenize(player_input or ""))
    keep, promote = [], []
    for e in ents:
        if not isinstance(e, dict):
            continue
        touched = False
        if p_tok:
            et = set(H._tokenize(e.get("text", "")))
            if et and len(p_tok & et) / min(len(p_tok), len(et)) >= overlap_t:
                touched = True
        if e.get("hits", 1) >= hits_need or touched:
            promote.append(e)
        elif turn - e.get("first_turn", turn) > window:
            continue                                          # fade (still in raw log)
        else:
            keep.append(e)
    if promote:
        add_canon_entries(db, [{"topic": e.get("topic", ""), "text": e.get("text", "")} for e in promote],
                          turn, source="play")
    pv["entries"] = keep
    save_provisional(db, pv)

def render_provisional(db: Path, budget_chars: int = 600) -> str:
    """Compact provisional block (tagged unverified) so the Narrator keeps continuity."""
    ents = load_provisional(db).get("entries", [])
    if not ents:
        return ""
    lines, used = ["[ชั่วคราว/ยังไม่ยืนยัน]"], 0
    for e in reversed(ents):
        row = f"- {e.get('text','').strip()}"
        if used + len(row) > budget_chars and len(lines) > 1:
            break
        lines.append(row); used += len(row) + 1
    return "\n".join(lines) if len(lines) > 1 else ""

def apply_canon_review(db: Path, review: dict, turn: int, cfg: dict):
    """Chrysalis Phase 2: act on the Auditor's semantic confirm/contradict tags — PROVISIONAL
    entries ONLY (never touches permanent canon). id-validated and capped per turn."""
    if not isinstance(review, dict):
        return
    cap     = int(cfg.get("chrysalis_review_cap", 5))
    confirm = [str(x) for x in (review.get("confirm") or [])][:cap]
    contra  = [str(x) for x in (review.get("contradict") or [])][:cap]
    if not confirm and not contra:
        return
    pv = load_provisional(db); ents = pv.get("entries", [])
    if not ents:
        return
    by_id    = {e.get("id"): e for e in ents if isinstance(e, dict)}
    promote  = [by_id[i] for i in confirm if i in by_id]          # ignore ids not in the list (guards hallucinated ids)
    promo_ids = {p.get("id") for p in promote}
    drop_ids  = {i for i in contra if i in by_id} - promo_ids     # confirm wins ties
    if promote:
        add_canon_entries(db, [{"topic": e.get("topic", ""), "text": e.get("text", "")} for e in promote],
                          turn, source="play")
    pv["entries"] = [e for e in ents if e.get("id") not in promo_ids and e.get("id") not in drop_ids]
    save_provisional(db, pv)

def _pregame_transcript(db: Path, cap: int = 16000) -> str:
    """All player+narrator text so far, tail-capped — the raw lore the player built before [start]."""
    turns = H.all_logged_turns(db)
    parts = []
    for t in turns:
        p = (t.get("player_input", "") or "").strip()
        n = (t.get("narrator_output", "") or "").strip()
        if p: parts.append("PLAYER: " + p)
        if n: parts.append("NARRATOR: " + n)
    text = "\n".join(parts)
    return text[-cap:] if len(text) > cap else text

def compile_worldbook(db: Path, sec: dict) -> bool:
    """One-shot distillation of all pre-game world-building turns into the Worldbook +
    structured World files (politics/magic_tech/laws). Network-guarded — on any failure
    the incremental worldbook is kept and [start] proceeds normally. Returns True on success."""
    transcript = _pregame_transcript(db)
    sys = read_prompt(H.PROMPTS / "Auditor" / "Compile.txt")
    if not transcript.strip() or not sys:
        return False
    payload = {
        "model": sec["model"], "temperature": 0.2,
        "messages": [
            {"role": "system", "content": sys},
            {"role": "user",   "content": json.dumps({"pregame_transcript": transcript}, ensure_ascii=False)},
        ],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    headers = {"Authorization": f"Bearer {sec['api_key']}"} if sec.get("api_key") else {}
    out = H._chat_json(sec["url"], payload, headers, timeout=60, retries=1, tag="compile",
                     valid=lambda o: isinstance(o, dict))
    if not isinstance(out, dict):
        return False
    turn = H.load_index(db).get("current_turn", 0)
    # Worldbook — append compiled canon (dedup keeps prior incremental entries)
    wb_items = [{"topic": (e.get("topic") or "world"), "text": (e.get("text") or "").strip()}
                for e in (out.get("worldbook") or [])
                if isinstance(e, dict) and (e.get("text") or "").strip()]
    add_canon_entries(db, wb_items, turn, source="compile")
    # Structured merge — only fill empties / append genuinely new items
    facs = [f for f in ((out.get("politics") or {}).get("factions") or [])
            if isinstance(f, dict) and f.get("name")]
    if facs:
        pp = db / "World" / "02_Politics.json"; pol = H.load_json(pp)
        pol.setdefault("factions", [])
        have = {f.get("name") for f in pol["factions"] if isinstance(f, dict)}
        for f in facs:
            if f["name"] not in have:
                pol["factions"].append(f)
        H.save_json(pp, pol)
    mt = out.get("magic_tech") or {}
    if mt.get("tech_level") or mt.get("magic_rules"):
        tp = db / "World" / "04_Magic_Tech.json"; tch = H.load_json(tp)
        if mt.get("tech_level") and not tch.get("tech_level"):
            tch["tech_level"] = mt["tech_level"]
        cur = tch.get("magic_rules", [])
        for rule in (mt.get("magic_rules") or []):
            if rule and rule not in cur:
                cur.append(rule)
        tch["magic_rules"] = cur
        H.save_json(tp, tch)
    laws_in = [l for l in (out.get("laws") or []) if (l.get("text") if isinstance(l, dict) else str(l)).strip()]
    if laws_in:
        lp = db / "World" / "06_Active_Laws.json"; lw = H.load_json(lp); lw.setdefault("laws", [])
        have = {_canon_norm(l.get("text", "")) if isinstance(l, dict) else _canon_norm(str(l)) for l in lw["laws"]}
        base = len(lw["laws"])
        for i, l in enumerate(laws_in, 1):
            txt = (l.get("text") if isinstance(l, dict) else str(l)).strip()
            if _canon_norm(txt) in have:
                continue
            lw["laws"].append({"law_id": f"L{base + i}", "text": txt, "is_active": True})
        H.save_json(lp, lw)
    return True

def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "_", (name or "").lower()).strip("_")
    return s[:24]

# ─── Location random encounters ──────────────────────────────────────────────
# Extracted to engine/encounter.py (File-Structure Reorg F1, stage 1). Re-imported here so existing
# call sites (apply_location enc_chance clamp, pipeline roll) keep working unchanged.
from web.engine.encounter import ENC_CAP, ENC_COOLDOWN, BIOME_ENCOUNTERS, roll_encounter

# ════════════════════════════════════════════════════════════════════════════
#  §21 · LOCATIONS & NPCs — plans, identity, profiles, free will
#       สถานที่ + NPC: แผนของตัวเอง · ตัวตน · โปรไฟล์ · เจตจำนงเสรี
# ════════════════════════════════════════════════════════════════════════════
# ─── P4 · ป้ายว่า "ห้องนี้ทำอะไรได้" (2026-08-28-locafford) ───────────────────────────────────
# เจ้านายสั่งตอนเคาะ P4: *"การกำหนดห้อง ต้องระวังแคมเปญอื่นหรืออนาคตที่จะมีห้องใหม่มาด้วย หากจะทำ
# อะไรก็เผื่อให้เอไอมันปรับตัวเองได้ไม่ต้องรอระบบ"* — ประโยคนี้เป็นตัวกำหนดรูปทั้งก้อน.
#
# 🔑🔑 ที่นี่จึงไม่มีรายชื่อห้องอยู่ในโค้ดสักห้องเดียว และ **ไม่มีลิสต์ป้ายที่ถูกบังคับ**. ป้ายที่
#     เครื่องไม่รู้จักไม่ถูกปฏิเสธ — มันแค่เป็นป้ายที่เครื่องทำอะไรกับมันไม่ได้ แต่ผู้เล่า *อ่านได้*
#     แคมเปญที่มีห้องพยาบาลเขียน `treat` ได้ตั้งแต่เทิร์นแรกโดยไม่ต้องรอใครแก้โค้ด. เทียบกับ `biome`
#     ซึ่งเป็น enum ปิด 7 ค่า: มันตอบคนละคำถาม (*อะไรจะเกิดกับเราที่นี่* → ตารางเหตุการณ์) และ
#     วัดของจริงแล้ว 177 จาก 201 ห้องเป็น "indoor" เหมือนกันหมด ⇒ มันตอบ "ห้องนี้ทำอะไรได้" ไม่ได้เลย.
#
# ⚠️ แกนที่ *เครื่อง* ลงมือได้จริงวันนี้มีเท่าจำนวนมิเตอร์ที่มีอยู่จริง ไม่มากกว่านั้น — ผูก 1:1 กับ
#    NEED_METERS. เขียนรายการยาวกว่านี้เท่ากับสร้างช่องที่ไม่มีใครอ่าน (รอย voxtimbre).
NEED_AFFORD = {"satiety": "eat", "hydration": "drink", "bladder": "relieve", "bowel": "relieve"}
# ป้ายที่ *แนะนำ* ให้โมเดลใช้เมื่อห้องทำสิ่งนั้นได้ — เอกสาร ไม่ใช่กำแพง. เครื่องรับป้ายนอกลิสต์เสมอ.
LOC_CAN_HINT = ("eat", "drink", "relieve", "wash", "sleep", "cook", "treat", "trade", "work")
LOC_CAN_MAX      = 6     # เพดานต่อห้อง — กันถัง `other` ที่โตไม่หยุด (บทเรียนค้างของ P2)
LOC_CAN_TAG_LEN  = 16    # เพดานต่อป้าย

def _clean_can(v) -> list:
    """ล้างลิสต์ป้ายห้องให้เป็นรูปเดียว: ตัวพิมพ์เล็ก · [a-z0-9_] · ตัดซ้ำ · เพดาน.

    🔑 ตัวกรองนี้กรอง *รูป* ไม่ได้กรอง *ความหมาย*. ป้ายที่ไม่อยู่ใน LOC_CAN_HINT ผ่านได้หมด —
    นั่นคือความยืดหยุ่นที่เจ้านายสั่ง และเป็นเหตุผลเดียวที่แคมเปญที่ยังไม่เกิดจะไม่ต้องรอโค้ด."""
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, (list, tuple)):
        return []
    out = []
    for t in v:
        t = re.sub(r"[^a-z0-9_]", "", str(t or "").strip().lower())[:LOC_CAN_TAG_LEN]
        if t and t not in out:
            out.append(t)
        if len(out) >= LOC_CAN_MAX:
            break
    return out

def _merge_can(old, new) -> list:
    """ป้ายห้อง **สะสม ไม่ทับ** — รูปเดียวกับ boundaries_add.

    ห้องหนึ่งทำอะไรได้เป็นข้อเท็จจริงถาวรของโลก ส่วนโมเดลเห็นแค่เทิร์นเดียว: เทิร์นที่ตัวละคร
    เข้าครัวไปดื่มน้ำจะตอบ `["drink"]` ทั้งที่เทิร์นก่อนหน้าเคยตอบ `["eat","cook"]` มาแล้ว. ถ้าเขียนทับ
    ห้องจะ *ลืม* สิ่งที่มันเคยพิสูจน์แล้วว่าทำได้ ทุกครั้งที่มีคนเดินเข้าไปทำอย่างอื่น."""
    out = list(_clean_can(old))
    for t in _clean_can(new):
        if t not in out:
            out.append(t)
    return out[:LOC_CAN_MAX]
