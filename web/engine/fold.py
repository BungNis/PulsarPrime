"""Story summary, chapter fold, bond

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import json
import queue
import threading
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
# ─── Layered story summary: keeping a long story whole at a fixed cost ───────
# The per-turn digest below is a floor, not a ceiling: one line per turn grows linearly,
# so past a few hundred turns it no longer fits and the TAIL gets cut — leaving the middle
# of a long story covered by nothing but recall (which only fires when the current line
# happens to resemble it). Measured at 800 turns: the live window holds the last ~29, the
# digest the first ~50, and the 700 in between are effectively gone.
#
# So old turns are folded upward instead of dropped:
#   level 0  raw turns            — the live window
#   level 1  chapter (10 turns)   — one paragraph, written once, by a small model
#   level 2  act    (10 chapters) — one paragraph covering ~100 turns
# 800 turns = 8 acts + a few loose chapters + the live window: a few thousand chars that
# cover the WHOLE story, and grow logarithmically — 8000 turns would add one more act.
# Folding happens in a background worker after a turn is committed, so the player never
# waits for it, and every level is optional: with no model (or none folded yet) this falls
# straight back to the per-turn lines.
SUMMARY_CHAPTER_TURNS  = 10    # raw turns per chapter
SUMMARY_ACT_CHAPTERS   = 10    # chapters per act
SUMMARY_CHAPTER_CHARS  = 450   # target length asked of the model (a chapter ≈ 10 turns)
SUMMARY_ACT_CHARS      = 550   # an act ≈ 100 turns — barely longer: that IS the compression
SUMMARY_TURN_CAP       = 1800  # per-turn text handed to the folder (bounds one call)

# ════════════════════════════════════════════════════════════════════════════
#  §12 · STORY SUMMARY — fold old chapters when history outgrows budget
#       ย่อเรื่องยาว: พับบทเก่าให้สั้นลงเมื่อประวัติยาวเกินงบ
# ════════════════════════════════════════════════════════════════════════════
def story_summary_path(db: Path) -> Path:
    return db / "Index" / "Story_Summary.json"

def load_story_summary(db: Path) -> dict:
    s = H.load_json(story_summary_path(db))
    if not isinstance(s, dict):
        s = {}
    s.setdefault("chapters", [])     # [{from,to,text}] — 'to' inclusive, contiguous, oldest first
    s.setdefault("acts", [])         # [{from,to,text,c_from,c_to}]
    return s

def save_story_summary(db: Path, s: dict) -> None:
    H.save_json(story_summary_path(db), s)

def _summary_covered_turn(s: dict) -> int:
    """Highest turn_id already folded into a chapter, or -1. Chapters are contiguous from 0,
    so this is the whole state needed to decide what to fold next (idempotent by construction)."""
    ch = s.get("chapters") or []
    return max([int(c.get("to", -1)) for c in ch if isinstance(c, dict)] or [-1])

def _summary_covered_chapter(s: dict) -> int:
    acts = s.get("acts") or []
    return max([int(a.get("c_to", -1)) for a in acts if isinstance(a, dict)] or [-1])

def _fold_call_json(prompt_file: str, user_obj: dict, target: int, sec: dict, cfg: dict) -> dict:
    """One folding call on the light model. Returns {} on any failure — a missed fold just means
    that span keeps its current resolution until the next attempt, never a broken turn."""
    sec = sec or {}
    if not sec.get("url") or not sec.get("api_key") or str(sec["api_key"]).startswith("YOUR_"):
        return {}
    sysmsg = read_prompt(H.PROMPTS / "Summarizer" / prompt_file)
    if not sysmsg:
        return {}
    sysmsg = sysmsg.replace("{target}", str(target))
    payload = {"model": (cfg or {}).get("tagger_model") or sec.get("model"), "temperature": 0.2,
               "messages": [{"role": "system", "content": sysmsg},
                            {"role": "user", "content": json.dumps(user_obj, ensure_ascii=False)}],
               "response_format": {"type": "json_object"}, "stream": False}
    out = H._chat_json(sec["url"], payload, {"Authorization": f"Bearer {sec['api_key']}"},
                     timeout=90, retries=1, tag="summarizer")
    return out if isinstance(out, dict) else {}

def _fold_call(prompt_file: str, user_obj: dict, target: int, sec: dict, cfg: dict) -> str:
    """Chapter/act variant: the prompts there return a single {"summary": "..."} field."""
    return H._as_text(H._fold_call_json(prompt_file, user_obj, target, sec, cfg).get("summary")).strip()

def fold_next_chapter(db: Path, sec: dict, cfg: dict) -> bool:
    """Fold the next complete run of SUMMARY_CHAPTER_TURNS turns into one chapter.
    Returns True if one was written. Only folds turns that are BOTH complete and old enough
    to have left the live window's likely reach, so a chapter is never written over turns the
    model is still reading verbatim."""
    s     = load_story_summary(db)
    start = _summary_covered_turn(s) + 1
    end   = start + SUMMARY_CHAPTER_TURNS - 1
    turns = [t for t in H.all_logged_turns(db)
             if start <= int(t.get("turn_id", -1)) <= end]
    if len(turns) < SUMMARY_CHAPTER_TURNS:
        return False                                  # not a full chapter yet — wait
    prior = (s["chapters"][-1].get("text", "") if s["chapters"] else "")
    text = H._fold_call("Chapter.txt", {
        "turns": [{"turn_id": t.get("turn_id"),
                   "player_input":   (t.get("player_input") or "")[:SUMMARY_TURN_CAP],
                   "narrator_output": (t.get("narrator_output") or "")[:SUMMARY_TURN_CAP]}
                  for t in turns],
        "prior_summary": prior[:1200],
    }, SUMMARY_CHAPTER_CHARS, sec, cfg)
    if not text:
        return False
    s = load_story_summary(db)                        # re-read: the worker is not the only writer
    if _summary_covered_turn(s) >= start:             # someone folded this span already
        return False
    s["chapters"].append({"from": start, "to": end, "text": text})
    save_story_summary(db, s)
    return True

def fold_next_act(db: Path, sec: dict, cfg: dict) -> bool:
    """Fold the next SUMMARY_ACT_CHAPTERS chapters into one act (level 2)."""
    s     = load_story_summary(db)
    c_beg = _summary_covered_chapter(s) + 1
    c_end = c_beg + SUMMARY_ACT_CHAPTERS - 1
    chs   = s.get("chapters") or []
    if len(chs) <= c_end:
        return False                                  # not enough chapters yet
    span  = chs[c_beg:c_end + 1]
    prior = (s["acts"][-1].get("text", "") if s.get("acts") else "")
    text = H._fold_call("Act.txt", {
        "chapters": [c.get("text", "") for c in span],
        "prior_summary": prior[:1200],
    }, SUMMARY_ACT_CHARS, sec, cfg)
    if not text:
        return False
    s = load_story_summary(db)
    if _summary_covered_chapter(s) >= c_beg:
        return False
    s.setdefault("acts", []).append({
        "from": int(span[0].get("from", 0)), "to": int(span[-1].get("to", 0)),
        "c_from": c_beg, "c_to": c_end, "text": text})
    save_story_summary(db, s)
    return True

# ─── Bonds: what has passed between the PC and ONE other character ───────────
# The world remembers facts (canon) and the story remembers events (chapters/acts), but neither
# holds the thing a roleplay actually turns on: shared history with a particular person. An NPC
# profile carries mood/trust/affection — numbers describing NOW, with no record of WHY. So a
# character met 300 turns ago, whose scene has long left the window, is greeted as a stranger.
#
# A bond is a short running paragraph per character plus the threads still open between the two.
# It rides along with the character: it enters the prompt only when that character is in the
# scene, so a cast of 6 and a cast of 459 cost exactly the same.
BOND_CHARS       = 420   # target length of one bond paragraph
BOND_EVERY_TURNS = 5     # update after this many NEW turns featuring that character (cost control)
BOND_TURN_CAP    = 1200  # per-turn text handed to the bond writer
BOND_MAX_TURNS   = 12    # most turns fed to one bond update
BOND_BUDGET      = 2400  # total chars of bond text allowed into one briefing (all characters)
BOND_PER_NPC     = 600   # per character, so one long bond can't crowd out the rest

# Character bios travel the same road as bonds — straight into the director's briefing, once per
# turn — but until now nothing capped them. Deep research writes real bios: measured on disk, the
# fan-canon cast is mostly tiny (median 182 chars) with a long tail of researched leads at ~7,800,
# so an ordinary scene is cheap and a scene full of famous characters is not: the twelve largest
# bios in one campaign total 75,744 chars (~34k tokens) with nothing to stop them. Hand-authored
# casts sit in between, 2,400-3,800 each and uniform. These two numbers are picked to leave every
# real campaign measured today untouched (a 12-character hand-authored scene runs 13k-25k) while
# bounding the fan-canon worst case, and both are cfg-overridable like every other budget here.
BIO_BUDGET       = 30000  # total chars of bio allowed into one briefing (all characters)
BIO_PER_NPC      = 3000   # per character, so a few researched leads can't crowd out the scene
BIO_FLOOR_NPC    = 400    # every character in the scene gets at least this much, however crowded

# ════════════════════════════════════════════════════════════════════════════
#  §13 · BONDS — per-NPC relationship state + digest
#       สายสัมพันธ์รายตัว + สรุปย่อที่ส่งให้ผู้เล่า
# ════════════════════════════════════════════════════════════════════════════
def bond_path(db: Path, npc_id: str) -> Path:
    return db / "NPCs" / H._safe_name(npc_id) / "Bond.json"

def load_bond(db: Path, npc_id: str) -> dict:
    b = H.load_json(bond_path(db, npc_id))
    if not isinstance(b, dict):
        b = {}
    b.setdefault("text", "")
    b.setdefault("open_threads", [])
    b.setdefault("covered_turn", -1)     # last turn already folded into this bond
    b.setdefault("encounters", 0)
    b.setdefault("first_met_turn", None)
    return b

def save_bond(db: Path, npc_id: str, b: dict) -> None:
    p = bond_path(db, npc_id)
    if not p.parent.exists():            # never resurrect a deleted character's folder
        return
    first = not p.exists()               # …is this the turn they cross into deep tracking?
    H.save_json(p, b)
    if first:
        # Filing a bond IS the two-tier policy's admission test — everything else keyed on
        # Bond.json (the deep relationship fields, the body) is handed out by seed_bond_shape,
        # which only ever runs at migration time or when the mature switch is thrown. A character
        # who joins the story AFTER both of those has passed the test and receives nothing, so
        # their body row simply never exists: measured live on `Zombie Apocalypse`, เรนะ was in
        # nine scenes with a bond on file and no `now` at all, because tick_npc_body writes only
        # when something CHANGED and someone standing there fully dressed has changed nothing.
        # Seeding at the moment of admission is what closes it for every future character rather
        # than for the one that was noticed.
        H.seed_bond_shape(db)

def _npc_turns(db: Path, npc_id: str, after: int = -1, cap: int = BOND_MAX_TURNS) -> list:
    """Turns after `after` in which this character was actually present. Presence comes from the
    Auditor's own npc_profiles for that turn — the same list the Narrator was briefed with — so
    this never guesses from raw text."""
    nid, out = H._safe_name(npc_id), []
    for t in H.all_logged_turns(db):
        if int(t.get("turn_id", -1)) <= after:
            continue
        profs = ((t.get("auditor_output") or {}).get("directors_briefing") or {}).get("npc_profiles") or []
        for p in profs:
            if isinstance(p, dict) and H._safe_name(str(p.get("npc_id") or p.get("name") or "")) == nid:
                out.append(t)
                break
    # OLDEST first, not newest: a bond is built forward from where it left off. Taking the newest
    # `cap` instead would skip the beginning of a long backlog outright — the very history the bond
    # exists to hold. Capped runs simply take several passes to catch up, each extending the last.
    return out[:cap] if cap else out

def update_bond(db: Path, npc_id: str, pc_name: str, sec: dict, cfg: dict) -> bool:
    """Fold this character's new on-screen turns into their bond record. Returns True if written.
    No-op until BOND_EVERY_TURNS new appearances have accumulated, so a character who is in every
    scene still costs one small call per five turns, not one per turn."""
    b     = load_bond(db, npc_id)
    turns = _npc_turns(db, npc_id, after=int(b.get("covered_turn", -1)))
    if len(turns) < BOND_EVERY_TURNS:
        return False
    npc_name = (H.load_json(db / "NPCs" / H._safe_name(npc_id) / "Profile.json") or {}).get("name") or npc_id
    out = H._fold_call_json("Bond.txt", {
        "pc_name": pc_name or "the player character",
        "npc_name": npc_name,
        "prior_bond": (b.get("text") or "")[:1500],
        "prior_open": [str(x) for x in (b.get("open_threads") or [])][:4],
        "turns": [{"turn_id": t.get("turn_id"),
                   "player_input":   (t.get("player_input") or "")[:BOND_TURN_CAP],
                   "narrator_output": (t.get("narrator_output") or "")[:BOND_TURN_CAP]}
                  for t in turns],
    }, BOND_CHARS, sec, cfg)
    text = H._as_text((out or {}).get("bond")).strip()
    if not text:
        return False
    b2 = load_bond(db, npc_id)                       # re-read before write (worker isn't the only writer)
    last = int(turns[-1].get("turn_id", -1))
    if int(b2.get("covered_turn", -1)) >= last:
        return False
    threads = [str(x).strip() for x in ((out or {}).get("open_threads") or []) if str(x).strip()][:4]
    b2.update({"text": text, "open_threads": threads, "covered_turn": last,
               "encounters": int(b2.get("encounters", 0)) + len(turns)})
    if b2.get("first_met_turn") is None:
        b2["first_met_turn"] = int(turns[0].get("turn_id", 0))
    save_bond(db, npc_id, b2)
    return True

def update_bonds(db: Path, npc_ids, pc_name: str, sec: dict, cfg: dict, cap: int = 4) -> int:
    """Update the bonds of the characters who were just on screen (bounded per call)."""
    n = 0
    for nid in list(npc_ids or [])[:cap]:
        try:
            if update_bond(db, nid, pc_name, sec, cfg):
                n += 1
        except Exception as _e:
            _swallow("bond.update", _e)
    return n

def format_bond(db: Path, npc_id: str, budget: int = BOND_PER_NPC) -> str:
    """One character's bond as a compact line for the briefing, or "" when there is none yet."""
    b = load_bond(db, npc_id)
    txt = (b.get("text") or "").strip()
    if not txt:
        return ""
    open_t = [str(x).strip() for x in (b.get("open_threads") or []) if str(x).strip()]
    s = txt[:budget]
    if open_t:
        L = H._label_row(txt + "\n" + "\n".join(open_t))    # label follows the bond's own language
        s += f" | {L['open_threads']}: " + "; ".join(open_t)
    return s[:budget + 200]

def _clip_bio(text: str, budget: int) -> str:
    """A bio cut to fit, ending on a sentence or line break where one is close enough.

    Bios are prose the Narrator reads every turn, so a mid-word cut reads as damage. Look back
    from the limit for a natural stop and take it when it costs less than a quarter of the
    budget; otherwise cut straight (a solid wall of text with no breaks earns no favours)."""
    t = (text or "").strip()
    if budget <= 0 or len(t) <= budget:
        return t if budget > 0 else ""
    head = t[:budget]
    nl   = head.rfind("\n")                               # a line break is a stop in itself
    # keep the punctuation itself; rfind returning -1 must stay "not found", not become index 0
    end  = max((head.rfind(s) for s in (". ", "? ", "! ") if head.rfind(s) >= 0), default=-1)
    cut  = max(nl, end)
    if cut >= int(budget * 0.75):
        return head[:cut + 1].rstrip() + " …"
    return head.rstrip() + " …"

_fold_queue: "queue.Queue" = queue.Queue(maxsize=32)
_fold_worker_started = False
_fold_worker_lock = threading.Lock()

def _fold_worker():
    """Single background consumer, serial by design (same shape as the Tagger worker): folding
    is never urgent, and one at a time keeps it from competing with the live turn for the model."""
    while True:
        job = _fold_queue.get()
        try:
            H.timing_bind(job.get("_tctx") or {"campaign": Path(job["db"]).name})   # 0-a: this job's labels, not the last one's
            fold_story_summary(job["db"], job["sec"], job["cfg"])
            if job.get("npc_ids"):                         # bonds of whoever was just on screen
                update_bonds(job["db"], job["npc_ids"], job.get("pc_name", ""),
                             job["sec"], job["cfg"])
        except Exception as _e:
            _swallow("summarizer.job", _e)     # a missed fold costs resolution, never a turn
        finally:
            _fold_queue.task_done()

def _ensure_fold_worker():
    global _fold_worker_started
    if not _fold_worker_started:
        with _fold_worker_lock:
            if not _fold_worker_started:
                threading.Thread(target=_fold_worker, daemon=True, name="summarizer").start()
                _fold_worker_started = True

def enqueue_fold_job(db, sec, cfg, npc_ids=None, pc_name=""):
    """Hand the campaign to the background folder and return immediately. Cheap to over-call:
    the worker itself decides whether a whole chapter (or a due bond) is actually pending. Off via
    cfg['story_summary']=False; a full queue drops the job (the next turn will re-offer it)."""
    if not (cfg or {}).get("story_summary", True):
        return
    _ensure_fold_worker()
    try:
        _fold_queue.put_nowait({"db": db, "sec": sec, "cfg": cfg,
                                "npc_ids": list(npc_ids or []), "pc_name": pc_name,
                                "_tctx": H.timing_snapshot(db)})
    except queue.Full:
        pass

def fold_story_summary(db: Path, sec: dict, cfg: dict, max_folds: int = 3) -> int:
    """Bring the summary up to date: fold as many whole chapters as are pending (bounded per
    call so one long-running catch-up can't monopolise the worker), then any whole act."""
    n = 0
    for _ in range(max(1, max_folds)):
        if not fold_next_chapter(db, sec, cfg):
            break
        n += 1
    while fold_next_act(db, sec, cfg):
        n += 1
    return n

def format_story_digest(index: dict, budget_chars: int = 4000, exclude: set = None,
                        summary: dict = None, private: set = None) -> str:
    """Everything played before the live window, at whatever resolution still fits.

    Assembled coarsest-first so a long story stays whole at a fixed cost:
      acts (≈100 turns each) → loose chapters (≈10 turns) → per-turn lines for the rest.
    Each level covers the turns the level above it hasn't folded yet, so there is no gap and
    no double-telling. Without a folded summary this is exactly the old per-turn skeleton —
    which is also what a brand-new campaign gets until the first chapter is folded.

    `private` = turn ids nobody witnessed (unwitnessed_turns). This block is where the Narrator
    reads the player's secrets back, so it is where they have to be labelled: per-turn lines get
    [UNSEEN] inline, and a folded chapter — one paragraph over ~10 turns, impossible to mark
    sentence by sentence — carries the unwitnessed sub-range inside its bracket instead."""
    summary  = summary or {}
    private  = private or set()
    acts     = [a for a in (summary.get("acts") or []) if isinstance(a, dict) and a.get("text")]
    chapters = [c for c in (summary.get("chapters") or []) if isinstance(c, dict) and c.get("text")]
    covered_by_acts = max([int(a.get("c_to", -1)) for a in acts] or [-1])
    loose = chapters[covered_by_acts + 1:]                 # chapters not yet folded into an act
    folded_to = max([int(c.get("to", -1)) for c in chapters] or [-1])   # last turn any chapter covers

    parts, used = [], 0
    def _take(text: str) -> bool:
        nonlocal used
        if not text:
            return True
        if used + len(text) > budget_chars and parts:
            return False
        parts.append(text); used += len(text) + 1
        return True

    def _span(a, b) -> str:                               # "T20-29" + the unwitnessed slice of it
        rng = H._turn_ranges([t for t in private if isinstance(a, int) and isinstance(b, int) and a <= t <= b])
        return f"T{a}-{b}" + (f" {H.UNSEEN_TAG} {rng}" if rng else "")

    for a in acts:                                        # coarsest: the arc of ~100 turns each
        if not _take(f"[{_span(a.get('from'), a.get('to'))}] {a.get('text','').strip()}"):
            break
    else:
        for c in loose:                                   # then the chapters standing on their own
            if not _take(f"[{_span(c.get('from'), c.get('to'))}] {c.get('text','').strip()}"):
                break

    # finest: per-turn lines for whatever no chapter covers yet and the live window doesn't hold
    tail = format_story_digest_lines(index, max(0, budget_chars - used), exclude, after=folded_to,
                                     private=private)
    if tail:
        _take(tail)
    if not parts:
        return ""
    body = "\n".join(parts)
    # The legend rides along ONLY when something is actually tagged — an explanation of a marker that
    # never appears is pure cost, and this block sits in the frozen head where every byte is billed
    # to the canon budget it shares.
    legend = (" A turn or range tagged " + H.UNSEEN_TAG + " happened with no other character present: "
              "nobody in this world knows what is in it." if H.UNSEEN_TAG in body else "")
    return ("[STORY SO FAR — everything already played, oldest first, summarised more tightly the "
            "further back it is. Context only: this happened, never re-narrate or summarise it back "
            "to the player." + legend + "]\n" + body)

def format_story_digest_lines(index: dict, budget_chars: int = 4000, exclude: set = None,
                              after: int = -1, private: set = None) -> str:
    """One-line-per-turn skeleton of turns after `after`, OLDEST FIRST.

    Turns that scroll out of the live window are otherwise gone — they can only come back as
    short recall snippets, and only when the current line happens to look like them. So the
    opening of a long story (why the PC is here at all) silently stops existing for the Narrator.
    This block is the floor under that: it costs NO extra model call because the Auditor already
    writes a per-turn summary into Index/Turn_Index.json['history'] on every commit.

    `exclude` = turns the live window already carries verbatim (don't say the same thing twice).
    Oldest-first on purpose: the recent past is covered by the window AND by recall, so when the
    budget runs out the tail is the safe thing to drop — the beginning has no other carrier.
    Note the source summary is the turn's PLAYER ACTION only (turn_summary.player_action), so this
    reads as 'what the player did, in order' — a spine, not a retelling of the prose."""
    hist = (index or {}).get("history") or []
    if not hist or budget_chars < 120:
        return ""
    exclude = exclude or set()
    private = private or set()
    rows, used = [], 0
    for h in hist:                                        # already chronological (appended per turn)
        if not isinstance(h, dict):
            continue
        t = h.get("turn")
        if t in exclude or (isinstance(t, int) and t <= after):   # a chapter already covers it
            continue
        s = (h.get("summary") or "").strip()
        if not s:
            continue
        row = f"T{t}{' ' + H.UNSEEN_TAG if t in private else ''} {s}"
        if used + len(row) > budget_chars and rows:
            break
        rows.append(row); used += len(row) + 1
    return "\n".join(rows)

# ════════════════════════════════════════════════════════════════════════════
#  §14 · STATS & TRACKER ENCODING
#       สถิติ + เข้ารหัส/ถอดรหัสแถบสถานะ
# ════════════════════════════════════════════════════════════════════════════
def all_logged_turns(db: Path) -> list:
    """Every logged turn for THIS campaign, merged across all date files, deduplicated, sorted.

    Continuity must never key on the wall-clock date (a campaign spans many days) — read the whole
    Eternal_Logs folder, not just today's file. THE one reader: every caller that wants the story's
    turns goes through here, so the de-duplication below cannot be half-applied.

    Why de-duplicate: a turn that dies mid-generation can still be committed (found in the wild: a
    turn_id logged twice, once with a 2-character narration, once with the real 1,306-character one
    after the player retried). Both copies then entered the live window, so the model was shown the
    same player line twice, answered once with a stub. Turn ids are identity here — two records
    claiming one id is damage, and the substantive record is the turn that actually happened."""
    log_dir = db / "Events" / "Eternal_Logs"
    if not log_dir.exists():
        return []
    turns = []
    for f in sorted(log_dir.glob("*.json")):
        turns += H.load_json(f).get("turns", [])
    best = {}
    for t in turns:                       # later file/position wins ties: it is the later write
        tid  = t.get("turn_id", 0)
        kept = best.get(tid)
        if kept is None or len(str(t.get("narrator_output") or "")) >= \
                           len(str(kept.get("narrator_output") or "")):
            best[tid] = t
    return sorted(best.values(), key=lambda t: t.get("turn_id", 0))

def get_last_scene(db: Path, chars: int = 600) -> str:
    """Full narrator text of the previous turn (truncated) so the Narrator keeps scene continuity."""
    turns = H.all_logged_turns(db)
    if not turns:
        return ""
    return (turns[-1].get("narrator_output", "") or "")[:chars]
