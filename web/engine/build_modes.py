"""Turn log and the v1 world / character build modes

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from pathlib import Path
import json
import math
import re
import time
from web.engine.clock import date_source
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine.storage import save_text
from web.engine._host import H

# ── moved code ──
def write_turn_txt(turn: int, player_input: str, narrator_out: str, db: Path, error_code: str = "",
                   play_tracker: str = ""):
    """Permanent per-turn .txt: raw player + narrator text with the MOST tracker at the very END (V7 style), for precise retrieval. The tracker carries [Chk:] (signed checksum) and, when the verify pass flagged the turn, [E:] (error code) — both after the signed payload so the checksum stays verifiable. When given, the supplementary play tracker (encode_play_tracker) is appended as a SECOND line after the MOST line — MOST stays first so verify_chk still extracts and checks it unchanged."""
    txt_dir = db / "Events" / "Eternal_Logs" / "txt"
    txt_dir.mkdir(parents=True, exist_ok=True)
    # cfg comes from the campaign's own Meta, not from a caller. It used to be omitted deliberately
    # (cfg only chose a status format, and a log nobody feeds to the model could take the default) —
    # but since 2026-08-21 it also decides C/R, and a log that mislabels a calendar campaign as
    # relative would be a measurement script reading a mode the campaign never ran in. What gets
    # written down has to match what was SENT.
    tracker = H.encode_most(H.load_state(db), H.load_index(db),   # end-of-turn state (apply_* already ran)
                          H.load_campaign_meta(db), db)         # ⏱️ พก [X:] ด้วย — "สิ่งที่จดต้องตรงกับสิ่งที่ส่ง"
    if error_code:
        tracker += f"[E:{error_code}]"
    if play_tracker:
        tracker += f"\n{play_tracker}"                     # cross-zone ledger (§4.1) — additive 2nd line
    body = (
        f"=== TURN {turn} | {datetime.now().isoformat(timespec='seconds')} ===\n"
        f"[PLAYER]\n{player_input}\n\n"
        f"[NARRATOR]\n{narrator_out}\n\n"
        f"[TRACKER]\n{tracker}\n"
    )
    save_text(txt_dir / f"T{turn}.txt", body)

def log_turn(turn: int, player_input: str, most: str,
             auditor_out: dict, narrator_out: str, index: dict, db: Path, error_code: str = ""):
    today    = datetime.now().strftime("%Y-%m-%d")
    log_dir  = db / "Events" / "Eternal_Logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / f"{today}.json"

    _state    = H.load_state(db)                              # post-apply state, reused for both trackers
    play_tr   = H.encode_play_tracker(_state, index, turn, auditor_out, error_code)   # §4.1 cross-zone ledger
    entry = {
        "turn_id": turn, "timestamp": datetime.now().isoformat(),
        # end-of-turn tracker (post-apply) — consistent with the .txt log and the narration's date,
        # not the pre-turn `most` (which lagged a turn behind on day-skips)
        "player_input": player_input,
        # ⏱️ `db` ⇒ [X:] ติดมาด้วย: /api/tracker อ่านช่องนี้ไปวาดหน้าต่างแทรกเกอร์ ⇒ เจ้านาย
        #    ตรวจด้วยตาได้ว่าเคาน์ดาวน์ถูกส่งจริง (log, not prompt — ไม่มีต้นทุนพรอมต์)
        "most_snapshot": H.encode_most(_state, index, H.load_campaign_meta(db), db),   # log, not prompt
        "play_tracker": play_tr,                            # cross-zone index-ledger for LANE-1 recall
        "auditor_output": auditor_out, "narrator_output": narrator_out,
        "laws_changed": [auditor_out["new_law"]] if auditor_out.get("new_law") else [],
    }
    log_data = H.load_json(log_path) if log_path.exists() else {"turns": []}
    log_data.setdefault("turns", []).append(entry)
    H.save_json(log_path, log_data)

    summary = H._as_text(auditor_out.get("turn_summary",{}).get("player_action")) or player_input[:80]
    index.setdefault("history",[]).append({"turn":turn,"date":today,"summary":summary})
    index["history"]      = index["history"][-200:]
    index["current_turn"] = turn + 1
    index["current_date"] = today
    H.save_json(db/"Index"/"Turn_Index.json", index)

    write_turn_txt(turn, player_input, narrator_out, db, error_code, play_tracker=play_tr)
    H.update_recall_index(db, turn, today, index.get("game_date", ""),
                        player_input, narrator_out, auditor_out)

    # Last, and only after write_turn_txt: auto_pin_lang votes on the files this turn just wrote, so
    # every path that commits a turn — including the aborted-stream one in run_turn's finally — casts
    # the same vote on the same text. Never allowed to take the turn down: the turn is already saved
    # by the time we get here, and a language setting is not worth losing it over.
    try:
        return H.auto_pin_lang(db, turn)
    except Exception as _e:
        _swallow("lang.autopin", _e)
        return ""

def _make_fallback(player_input: str, most: str) -> dict:
    return {
        "intent": player_input, "action_success": True, "failure_reason": None,
        "stat_changes": {}, "flag_changes": {},
        "inventory_changes": {"remove":[],"add":[]},
        "new_law": None, "most_updated": most,
        "directors_briefing": {
            "scene_context":"Auditor offline — narrate from player input.",
            "npc_states":[],"tone":"calm",
            "player_last_action":player_input,"suggested_focus":"","npc_profiles":[],
        },
        "turn_summary": {
            "player_action":player_input,"key_dialogue":[],"emotional_impact":{},
            "world_changes":[],"new_knowledge":[],"important_notes":"[FALLBACK]",
        },
    }

# ─── 3-Mode Build (World / Character co-builder → feeds the Play tab) ─────────
# Forked from Assistant_Writer_V1's build modes, but the harvest writes into the
# SAME stores the Play tab reads: World → worldbook canon (add_canon_entries),
# Character → NPC profiles (NPCs/<id>/Profile.json). No State ledger (cut).
# plot = the story spine: the far-off big event and the midpoints that feed it (2026-08-15-plotlane).
# It is a Wingman lane and not a Showrunner job on purpose: the Showrunner's own prompt forbids it
# ("a new tension must START SMALL … NEVER open as a conspiracy, faction war, or world-level threat"),
# which is the right rule for a planner working mid-story and the wrong one for an author saying
# "there is a war coming in two years". Authors may set the big thing; in-play planners may not.
BUILD_MODES   = ("world", "character", "maincharacter", "plot")
BUILD_SNAP_MAX = 20
# Per-mode co-builder / harvester prompt files (Prompts/{Narrator,Auditor}/<file>).
_BUILD_NARRATOR_PROMPT = {"world": "World.txt", "character": "Character.txt",
                          "maincharacter": "MainCharacter.txt", "plot": "Plot.txt"}
_BUILD_AUDITOR_PROMPT  = {"world": "World.txt", "character": "Character.txt",
                          "maincharacter": "MainCharacter.txt", "plot": "Plot.txt"}

# ════════════════════════════════════════════════════════════════════════════
#  §25 · BUILD MODE (Wingman) — world & character co-building
#       โหมดสร้าง: ช่วยผู้เขียนปั้นโลกและตัวละคร
# ════════════════════════════════════════════════════════════════════════════
def build_root(db: Path) -> Path:
    return db / "Build"

def build_hist_path(db: Path, mode: str) -> Path:
    return build_root(db) / f"{mode}_history.json"

def load_build_history(db: Path, mode: str) -> dict:
    d = H.load_json(build_hist_path(db, mode))
    return d if isinstance(d, dict) and isinstance(d.get("turns"), list) else {"turns": []}

def build_turn_no(db: Path, mode: str) -> int:
    """Build-local turn sequence (1-based), independent of the play engine's current_turn. The build
    path never calls log_turn, so current_turn is frozen for the whole build session — keying the
    per-turn raw .txt / tracker on it would collide every turn on the same T{n}. Derive it from this
    mode's own history length instead (call BEFORE append_build_turn so the first turn is 1)."""
    return len(load_build_history(db, mode).get("turns", [])) + 1

def append_build_turn(db: Path, mode: str, author: str, narrator: str, summary: str,
                      tracker: str = "", build_turn: int = None):
    h = load_build_history(db, mode)
    entry = {"author": author, "narrator": narrator, "summary": summary,
             "turn": H.load_index(db).get("current_turn", 0),
             # Wall-clock stamp, added 2026-09-03 (buildlang). Its first reader is
             # auto_pin_lang_build, which may only vote on what the author types FROM NOW ON
             # (เจ้านายเคาะ: no back-fill of the eight already-unpinned saves). Every entry written
             # before today lacks the key, so "written since the feature exists" needs no baseline
             # counter in Meta.json and no migration — the missing field IS the answer, the same way
             # date_display_set / narration_lang_set separate "never asked" from "answered no".
             # A timestamp and not the vote itself: the vote is derivable from `author` (see
             # _dominant_lang), and a derivable value stored beside its source is a second copy that
             # goes stale the day the deriver changes (spine_day_derive).
             "ts": int(time.time())}
    if build_turn is not None:
        entry["build_turn"] = build_turn      # Level C: build-local sequence (see build_turn_no)
    if tracker:
        entry["tracker"] = tracker            # Level C: per-turn index-ledger line (encode_world_tracker)
    h["turns"].append(entry)
    build_root(db).mkdir(parents=True, exist_ok=True)
    H.save_json(build_hist_path(db, mode), h)

def encode_world_tracker(ledger: dict, turn: int, summary: str = "") -> str:
    """World index-ledger for one build turn (Level C §4.2): what canon changed, as short handles —
    a searchable ledger line (LANE 1 recall), signed with [Chk:] so a turn can be tamper-checked."""
    def _j(xs): return ",".join(str(x) for x in xs) if xs else "-"
    src = (ledger or {}).get("src", {}) or {}
    line = (f"world|created:{_j((ledger or {}).get('created'))}"
            f"|updated:{_j((ledger or {}).get('updated'))}"
            f"|removed:{_j((ledger or {}).get('removed'))}"
            f"|cat:{_j((ledger or {}).get('cat'))}"
            f"|ent:{_j((ledger or {}).get('ent'))}"
            f"|src:author={src.get('author', 0)},ai={src.get('ai', 0)}")
    sm = re.sub(r"\s+", " ", (summary or "")).strip()[:80]
    if sm:
        line += f"|sum:{sm}"
    line += f"|T{turn}"
    return line + f"[Chk:{H.compute_chk(line)}]"

def encode_char_tracker(ledger: dict, turn: int, summary: str = "") -> str:
    """Character index-ledger for one build turn (Level C §4.2): which character/zones/relationships
    changed, as short handles — searchable ledger line (LANE 1 recall), signed with [Chk:]."""
    def _j(xs): return ",".join(str(x) for x in xs) if xs else "-"
    lg = ledger or {}
    src = lg.get("src", {}) or {}
    line = (f"char|touched:{_j(lg.get('touched'))}|created:{_j(lg.get('created'))}"
            f"|updated:{_j(lg.get('updated'))}|removed:{_j(lg.get('removed'))}"
            f"|zones:{_j(lg.get('zones'))}|rel:{_j(lg.get('rel'))}|ent:{_j(lg.get('ent'))}"
            f"|src:author={src.get('author', 0)},ai={src.get('ai', 0)}")
    # สิ่งที่เครื่อง *ปฏิเสธ* ต้องอยู่ในบรรทัดเดียวกับสิ่งที่มัน *รับ* — ไม่งั้นผู้เขียนอ่านบันทึกแล้ว
    # เห็นแต่ความเงียบ แล้วสรุปว่าฟีเจอร์พัง (รอย story-panel: ของถูกส่งครบแต่ไม่มีใครอ่าน)
    if lg.get("pc_blocked"):
        line += f"|pc_blocked:{_j(lg.get('pc_blocked'))}"
    sm = re.sub(r"\s+", " ", (summary or "")).strip()[:80]
    if sm:
        line += f"|sum:{sm}"
    line += f"|T{turn}"
    return line + f"[Chk:{H.compute_chk(line)}]"

def write_world_build_txt(db: Path, turn: int, author_msg: str, narr: str, tracker: str):
    """Permanent per-turn raw log for the World build tab (Level C §4.1) — mirrors write_turn_txt:
    the author's raw message + the Narrator's raw OOC reply + the tracker line at the end."""
    _write_build_txt(db, "world", turn, author_msg, narr, tracker)

def write_char_build_txt(db: Path, turn: int, author_msg: str, narr: str, tracker: str):
    """Permanent per-turn raw log for the Character build tab (Level C §4.1)."""
    _write_build_txt(db, "character", turn, author_msg, narr, tracker)

_BUILD_LOG_LABEL = {"world": "WORLD BUILD", "character": "CHARACTER BUILD",
                    "maincharacter": "MAIN CHARACTER BUILD"}

def _write_build_txt(db: Path, mode: str, turn: int, author_msg: str, narr: str, tracker: str):
    txt_dir = build_root(db) / "Logs" / mode
    txt_dir.mkdir(parents=True, exist_ok=True)
    label = _BUILD_LOG_LABEL.get(mode, "CHARACTER BUILD")
    body = (f"[{label} — T{turn}]\n[AUTHOR]\n{author_msg}\n\n"
            f"[NARRATOR]\n{narr}\n\n[TRACKER]\n{tracker}\n")
    save_text(txt_dir / f"T{turn}.txt", body)

def recent_build(db: Path, mode: str, n: int = 6) -> list:
    return load_build_history(db, mode).get("turns", [])[-n:]

# ─── LANE 1: tracker-first self-recall over a build mode's own history (Mode1 §7) ──
_TRACKER_KEYS = ("ent", "cat", "zones", "rel", "created", "updated", "touched", "loc")
BUILD_RECALL_FLOOR = 2.5     # min IDF score to recall on TRIGRAM overlap alone. Thai has no word
                             # boundaries → an entity fragments into many trigrams, so a real entity
                             # match accumulates well past this, while a single shared morpheme (e.g.
                             # "น้ำ" between river/ice) stays under it. A whole-word/handle exact hit
                             # (English or a stored ent handle) bypasses the floor — it's high-precision.
BUILD_RECALL_MIN_DOCS = 3    # IDF corpus-size floor. IDF = log((N+1)/(df+1)) has no statistical basis
                             # when the older window N is tiny: at N=1 every term has df=1=N → IDF=0, so
                             # even a 28-trigram entity match scores 0 and the lone oldest turn is
                             # unreachable (dead zone at exactly skip_recent+1 turns). Smoothing N with a
                             # min pool size restores signal for rare terms in a small window while leaving
                             # every N≥MIN_DOCS case byte-identical (verified: incidental ≤2-trigram hits
                             # still stay under the floor, so precision is unchanged).

def _tracker_terms(tracker: str) -> set:
    """Pull the searchable handles out of a build/play tracker line (the ent/cat/zones/rel/id fields)
    as lexical tokens — the structured index LANE 1 matches a query against (cheap, no embedding)."""
    terms = set()
    for seg in (tracker or "").split("|"):
        if ":" not in seg:
            continue
        key, val = seg.split(":", 1)
        if key.strip() not in _TRACKER_KEYS:
            continue
        for piece in re.split(r"[,\s()→>+]+", val):
            piece = piece.strip()
            if piece and piece != "-":
                terms.add(piece.lower())
                terms.update(H._tokenize(piece))
    return terms

def _relevant_slice(text: str, q_tokens, cap: int, weight: dict = None) -> str:
    """The `cap`-char window of `text` densest in query-term hits — instead of always the head.
    Build logs run ~3.6k chars while a recall slice is a few hundred, so the old head slice meant
    the tail ~87% of every note could never reach the prompt even when the matched fact sat there
    (measured 42/42 logs over the cross-recall cap). Hits are weighted by the caller's IDF map so
    ubiquitous trigrams (ของ/คือ) can't drag the window off a rare entity mention. No hits → head
    slice, exactly the old behaviour."""
    text = (text or "").strip()
    if len(text) <= cap:
        return text
    low, hits = text.lower(), []
    for t in {t for t in (q_tokens or []) if len(t) >= 2}:
        w = (weight or {}).get(t, 1.0)
        i = low.find(t)
        while i != -1:
            hits.append((i, w)); i = low.find(t, i + 1)
    if not hits:
        return text[:cap]
    hits.sort()
    best_i, best_end, best_w, j, acc = 0, 0, 0.0, 0, 0.0   # two pointers over hit positions:
    for i, (pos, w) in enumerate(hits):                    # window of width `cap`, summed weight
        acc += w
        while hits[i][0] - hits[j][0] >= cap - 3:          # -3: a hit is a token START — leave room
            acc -= hits[j][1]; j += 1                      # so the last trigram's tail fits the slice
        if acc > best_w:
            best_w, best_i, best_end = acc, j, i
    # centre the hit SPAN in the slice — a blind "start earlier for context" shift was measured
    # cutting the strongest hits off the window's right edge (the exact fact being sliced for)
    span_lo, span_hi = hits[best_i][0], hits[best_end][0] + 3
    margin = max(0, (cap - (span_hi - span_lo)) // 2)
    start = max(0, min(span_lo - margin, len(text) - cap))
    sl = text[start:start + cap].strip()
    return ("…" if start > 0 else "") + sl + ("…" if start + cap < len(text) else "")


def build_self_recall(db: Path, mode: str, query_msg: str, k: int = 3,
                      budget: int = 1500, skip_recent: int = 6, header: str = None) -> str:
    """LANE-1 tracker-first recall over a build mode's OWN history (Mode1 §7 pt2). The recent window is
    already replayed verbatim by build_narrator_stream; this reaches FURTHER BACK: it scans every
    earlier turn's cheap tracker handles (+ the author's raw words) and returns the top-k that overlap
    the current message. So a fact the author set at build turn 3 is still retrievable at turn 300,
    instead of falling out of the fixed last-N window. Purely additive — empty string when nothing
    relevant (never pads context with noise)."""
    turns = load_build_history(db, mode).get("turns", [])
    if len(turns) <= skip_recent:
        return ""
    # Drop polite-particle/pronoun tokens (ครับ/นะ/คุณ …) from the query: build corpora are small,
    # so those trigrams land as RARE terms with high IDF and steer the ranking (play's big index
    # damps them via df; this lane has no such luck). Two layers: _QSTOP_RE strips particle chains
    # off Thai run ends BEFORE tokenising (kills content↔particle junction trigrams), then the
    # token subtraction catches free-standing particles/pronouns mid-sentence. Signal words survive
    # losing a shared trigram ("รับงาน" keeps ับง/บงา/งาน after "รับ" is dropped) — redundancy covers it.
    q = set(H._tokenize(H._QSTOP_RE.sub(" ", query_msg or ""))) - H._QSTOP_TOKENS
    if not q:
        return ""
    q_strong = {w for w in q if w.isascii() and len(w) >= 4}   # whole-word/handle exact keys (high precision)
    older = list(enumerate(turns))                        # keep original index for chronological output
    if skip_recent:                                       # cross-mode recall passes 0 (Play never replays these
        older = older[:-skip_recent]                      # turns, so reach ALL of them); [:-0] would wrongly empty
    # IDF over the older window so COMMON tokens (Thai function-word trigrams like "ที่") barely score,
    # while RARE entity tokens carry the signal — the raw-overlap count alone falsely matched a query to
    # any turn sharing one function trigram (precision leak). Mirrors _score_turns' lexical weighting.
    term_sets, df = [], {}
    for i, t in older:
        terms = _tracker_terms(t.get("tracker") or "") | set(H._tokenize(t.get("author") or ""))
        term_sets.append((i, t, terms))
        for term in terms:
            df[term] = df.get(term, 0) + 1
    N = len(older)
    N_eff = max(N, BUILD_RECALL_MIN_DOCS)   # smooth IDF so a tiny older window can't zero out real matches
    scored = []
    for i, t, terms in term_sets:
        inter = q & terms
        if not inter:
            continue
        s = sum(math.log((N_eff + 1) / (df.get(term, 0) + 1)) for term in inter)   # IDF, corpus-floor smoothed
        if (q_strong & terms) or s >= BUILD_RECALL_FLOOR:  # exact whole-word hit, or enough trigram mass
            scored.append((s, i, t))
    if not scored:
        return ""
    scored.sort(key=lambda x: (-x[0], -x[1]))             # strongest overlap, recent-first tiebreak
    per = max(200, budget // max(1, k))
    q_idf = {term: math.log((N_eff + 1) / (df.get(term, 0) + 1)) for term in q}
    picked = []
    for _ov, i, t in scored[:k]:
        bt  = t.get("build_turn")
        raw = ""
        if bt:
            f = build_root(db) / "Logs" / mode / f"T{bt}.txt"
            if f.exists():
                # slice around the densest query match, not the head — the fact the ranking
                # matched on is often in the tail the head slice always threw away
                raw = _relevant_slice(f.read_text(encoding="utf-8"), q, per, q_idf)
        if not raw:                                        # fall back to the history record if the .txt is gone
            raw = (f"[AUTHOR] {t.get('author','')}\n[NOTE] {t.get('summary','')}").strip()[:per]
        picked.append((i, f"[build T{bt if bt is not None else '?'}] {raw}"))
    picked.sort(key=lambda x: x[0])                        # chronological for reading
    hdr = header or "[BUILD RECALL — earlier relevant turns from this tab]"
    return hdr + "\n" + "\n".join(b for _, b in picked)

# ─── Play → other modes: relevant RAW build-tab turns (cross-mode reference) ──
_CROSS_MODE_LABEL = {"world": "WORLD-BUILD", "character": "CHARACTER-BUILD",
                     "maincharacter": "PC-BUILD"}

def build_cross_recall(db: Path, query_msg: str, cfg: dict = None) -> str:
    """Play-side counterpart to the [FROM PLAY] block the build tabs get: pull the relevant RAW turns
    the author wrote in the World / Character / Main-Character tabs so the Play cores see the ORIGINAL
    wording, not only the distilled canon (a nuance the build Auditor never harvested into a worldbook
    entry / bio is otherwise invisible to Play). Reuses the LANE-1 tracker+IDF self-recall over each
    build store with skip_recent=0 (reach every turn — Play doesn't replay them). Always on, but
    budget-bounded (cfg cross_recall_*), and empty when nothing is relevant (never pads context)."""
    cfg = cfg or {}
    budget = int(cfg.get("cross_recall_budget_chars", 900))   # per build mode
    k      = int(cfg.get("cross_recall_k", 2))                 # per build mode
    if budget < 200 or k < 1:
        return ""
    blocks = []
    for mode in ("world", "character", "maincharacter"):
        hdr = (f"[FROM {_CROSS_MODE_LABEL[mode]} — relevant RAW notes the author wrote in the {mode} "
               f"tab; reference for continuity ONLY, NOT authoritative canon — do not auto-write from it "
               f"unless the current scene restates/confirms it]")
        blk = build_self_recall(db, mode, query_msg, k=k, budget=budget, skip_recent=0, header=hdr)
        if blk:
            blocks.append(blk)
    return "\n\n".join(blocks)

def world_build_context(db: Path) -> str:
    """Grounding for the World co-builder = the always-on worldbook canon block.

    SHARED — do not widen this. Three call sites outside the Wingman tabs read it and must keep
    getting exactly this: /api/campaigns/opening-generate (the opening scene the PLAY engine then
    treats as canon), /api/campaigns/summarize, and run_codex_build. The Wingman tabs go through
    wingman_world_context() instead, which is allowed to send more."""
    return H.format_canon(db, budget_chars=2500)

def wingman_world_context(db: Path, cfg: dict = None) -> str:
    """World canon for the Wingman tabs ONLY (build chat + its harvest).

    Split from world_build_context because the two want opposite things from the same data. The play
    side wants a small, always-on block: it is one of many blocks in a turn, and the budget it lives
    in is shared with history/digest/recall. The build side has no such competition — its whole job is
    to answer about the world and extend it, and a measured 6-question × 3-round A/B (2026-08-03) put
    the cost of the 2500-char cap at 0/18 correct against 17/18 with the book sent whole: the model
    does not misremember what it cannot see, it proposes a NEW version of a fact that already exists
    (Void Stone black → 'crystallised at Stasis phase'), which the harvest then writes in beside the
    original.

    The budget is asked for the same way the play side asks — context_budgets against a measured
    demand — rather than a second hardcoded number. A fixed cap is exactly what caused this: 2500 was
    right when a worldbook was 20 entries and became 8% coverage at 200 without anything reporting it.
    A demand-derived budget follows the book instead: a small campaign costs little, a large one is
    served whole, and a runaway one still stops at the share ceiling.

    ON by default: the measurement is what decides this, and it was not close (0/18 against 17/18).
    A campaign that gains nothing also pays nothing — the budget follows the book, so a 2-entry world
    gets the same 203 chars either way. The switch exists as a way BACK, not as the way in; setting
    it false returns the byte-identical old block, and the check happens before anything is read, so
    it is a real revert and a silent one."""
    cfg = H.effective_cfg(cfg if cfg is not None else H.load_cfg(), db)
    if not cfg.get("wingman_world_full", True):
        return world_build_context(db)
    ents = H.load_worldbook(db).get("entries", [])
    if not ents:
        return ""
    # measured the same way context_demand does it (text + per-entry render overhead), inline because
    # that helper wants a play `state` this path has no reason to load
    demand = sum(len(str(e.get("text") or "")) for e in ents) + 24 * len(ents)
    try:
        pri, _sec = H.get_model_info(cfg)
        budget = H.context_budgets(pri, cfg, "narrator", demand={"canon": demand, "digest": 0})["canon"]
    except Exception as e:
        _swallow("wingman.world_budget", e)
        return world_build_context(db)      # a budget we cannot compute must not cost the turn
    return H.render_canon(ents, budget)

def char_build_context(db: Path) -> list:
    """Slim cast roster for the Character co-builder (id, name, descriptor, short bio, age)."""
    out = []
    _idx, _cal = H.load_index(db), H._age_cal(db)
    _dtd = bool(date_source(_idx) or H.effective_cfg(H.load_cfg(), db).get("ingame_date"))
    for n in H._load_npcs(db):
        if not isinstance(n, dict):
            continue
        _ident0 = ((n.get("core") or {}).get("identity") or {}) if isinstance(n.get("core"), dict) else {}
        row = {"npc_id": n.get("npc_id", ""), "name": n.get("name", ""),
               "descriptor": n.get("descriptor", ""),
               "bio": H.strip_bio_age(n.get("bio", ""), _ident0.get("age"))[:180]}
        # The age no longer lives in the bio string (see _compose_bio), so it has to ride here or the
        # co-builder would see a roster with no ages at all and re-state one it was never missing.
        _age = H.age_display(_ident0, _idx, _cal, dated=_dtd)
        if _age:
            row["age_now"] = _age
        out.append(row)
    return out

def pc_build_context(db: Path) -> dict:
    """The current player-character profile for the Main Character co-builder (name + free-text
    description + any canon link) so the AI builds ON the PC already set rather than reinventing it.
    Mirrors the PC slot the Play tab reads (PC/02_Mental.profile)."""
    prof = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
    ctx = {"name": prof.get("name", ""), "description": prof.get("description", ""),
           "canon_ref": prof.get("canon_ref", "")}
    # The age as the engine currently derives it, so the co-builder can SEE that it is already held
    # and carried forward. Without it the only age in view is whatever the description says — the
    # author's prose from the day they wrote it — and the harvester would keep re-stating that stale
    # number as if it were news, moving the baseline every time (see [AGE] in MainCharacter.txt).
    _age = H.age_display_for(db, prof)
    if _age:
        ctx["age_now"] = _age
    if prof.get("birth"):
        ctx["birth"] = prof["birth"]
    return ctx

def plot_build_context(db: Path) -> dict:
    """The spine as the Plot co-builder sees it: every beat with its id, both clocks, and the edges
    that survived beat_edges. The ids matter more here than in the other lanes — this is how the
    model amends a beat instead of proposing a near-duplicate of one already on the calendar."""
    tl    = H.load_timeline(db)
    graph = H.beat_edges(db)
    return {"origin": tl.get("origin", ""), "beats": H._spine_rows_view(tl),
            "edges": graph["edges"], "majors": graph["majors"],
            "current_turn": int(H.load_index(db).get("current_turn", 0) or 0),
            "current_day": H.clock_day(H.load_index(db)) + 1,      # 1-based, the number the author reads
            "started": bool(H.load_flags(db).get("game_started"))}

def apply_plot_build(db: Path, out: dict, turn: int) -> dict:
    """Plot harvest → the spine, through the same upsert the manual door uses (never a wholesale
    replace). The Auditor speaks the author's units: `day` is 1-based story day, `weight`/`tier` are
    words. Nothing here invents a number — a beat with neither clock is dropped by sanitize_spine_beat
    rather than being given a default, because a made-up date is worse than a refused beat."""
    rows = (out or {}).get("spine_updates") or {}
    if not isinstance(rows, dict):
        return {"created": [], "updated": [], "removed": [], "refused": [], "dropped_edges": [],
                "count": 0}
    add = rows.get("beats") if isinstance(rows.get("beats"), list) else []
    rem = rows.get("remove") if isinstance(rows.get("remove"), list) else []
    rep = H.apply_spine_upsert(db, add, rem, pace=str(rows.get("pace") or ""))
    if H.load_flags(db).get("game_started"):
        rep["seeded"] = H._seed_new_spine_beats(db)
    return rep

_SPINE_REFUSE_TEXT = {
    "no_time":            "ไม่ได้บอกเวลาเลย (ต้องมีวันที่ / ช่วงของเรื่อง / เทิร์น)",
    "date_unreadable":    "อ่านวันที่ไม่ออก",
    "no_calendar":        "แคมเปญนี้ยังไม่ได้ปักวันเริ่มเรื่อง เลยเทียบวันที่ไม่ได้ (ปักได้ที่ปุ่มปฏิทินในหน้าเล่น)",
    "date_in_past":       "วันที่อยู่ก่อนเรื่องเริ่ม",
    "day_looks_like_date": "เลขวันน่าจะเป็นวันที่ในปฏิทิน ไม่ใช่วันที่เท่าไหร่ของเรื่อง",
    "day_without_evidence": "ส่งเลขวันมาคู่กับช่วงของเรื่องโดยไม่บอกว่าเวลานั้นคือเมื่อไหร่ — มักแปลว่าเป็นวันที่ในปฏิทินที่ใส่ผิดช่อง (ให้ระบุวันที่ หรือใช้ช่วงของเรื่องอย่างเดียว)",
    "day_out_of_range":   "เลขวันอยู่นอกช่วงที่รับได้",
    "no_title":           "ไม่มีชื่อบีต",
    "spine_full":         "ปฏิทินเต็มแล้ว",
    "not_a_beat":         "รูปแบบไม่ใช่บีต",
}

def spine_report_note(rep: dict) -> str:
    """One author-language line saying what did NOT land, and why.

    🩸 This exists because the first version said nothing. Two full co-building sessions —
    7 turns and 4 turns — reported 'saved' every time while refusing 6 of 7 and 5 of 5 beats,
    and the only way anyone found out was reading the disk afterwards. A refusal the author
    cannot see is indistinguishable from the feature not working.

    🔑 Order matters here. The warnings lead and the tallies follow, because this line is appended
    to a summary the screen shows as a toast: on `Spider Man But-` the order conflict was real from
    the very first build turn and sat at the END of a ~300-character sentence, where it scrolled past
    five times without ever being read."""
    bits = []
    if rep.get("refused"):
        by = {}
        for r in rep["refused"]:
            by.setdefault(r.get("why", "?"), []).append(r.get("title") or "?")
        for w, titles in by.items():
            names = ", ".join(t for t in titles[:3] if t) or "?"
            more  = f" +{len(titles)-3}" if len(titles) > 3 else ""
            bits.append(f"⚠️ ไม่ได้บันทึก {len(titles)} ({_SPINE_REFUSE_TEXT.get(w, w)}): {names}{more}")
    if rep.get("dropped_edges"):
        bits.append(f"⚠️ เส้นเชื่อมใช้ไม่ได้ {len(rep['dropped_edges'])} เส้น")
    if rep.get("order_conflicts"):
        # 🩸 The old wording ("วันที่ระบุไว้เป๊ะ เครื่องจึงไม่ขยับให้") blamed the dates, which are the
        # half that is RIGHT — it reads as "your dates are fine, the engine is being cautious", and
        # that is why five contradicting beats were shrugged past. Name the beats and say the dates
        # themselves disagree, because that is the thing the author can actually go and fix.
        pairs = ", ".join(f"{c.get('beat')}←{c.get('after')}" for c in rep["order_conflicts"][:3])
        more  = f" +{len(rep['order_conflicts'])-3}" if len(rep["order_conflicts"]) > 3 else ""
        bits.append(f"⚠️ ลำดับขัดกัน {len(rep['order_conflicts'])} จุด — บีตลงวันก่อนสิ่งที่ป้อนมัน "
                    f"({pairs}{more}) · วันที่ที่ให้ไว้ขัดกันเอง เครื่องไม่เดาแทน ต้องแก้วันที่")
    if rep.get("unmeasurable_dates"):
        ids = ", ".join(str(c.get("beat")) for c in rep["unmeasurable_dates"][:3])
        more = f" +{len(rep['unmeasurable_dates'])-3}" if len(rep["unmeasurable_dates"]) > 3 else ""
        bits.append(f"⚠️ วันที่อยู่ก่อนเรื่องเริ่ม {len(rep['unmeasurable_dates'])} บีต ({ids}{more}) "
                    f"— เลขวันที่ค้างอยู่จึงเชื่อไม่ได้ ต้องแก้วันที่หรือลบบีต")
    if rep.get("phase_turns"):
        bits.append(f"⏱️ เครื่องกำหนดวันให้ {rep['phase_turns']} บีตจากช่วงของเรื่อง")
    return " · ".join(bits)

def encode_plot_tracker(ledger: dict, turn: int, summary: str = "") -> str:
    """One-line per-turn ledger for the Plot lane, same shape the world/char lanes write."""
    bits = []
    for k in ("created", "updated", "removed"):
        if ledger.get(k):
            bits.append(f"{k[0]}:{','.join(ledger[k])}")
    head = f"T{turn} plot " + (" ".join(bits) if bits else "-")
    return head + (f" · {summary.strip()[:160]}" if summary else "")

# ─── Build undo: lightweight per-mode dir snapshots (World/ · NPCs/ · PC/) + history ──
def _build_targets(db: Path, mode: str) -> list:
    if mode == "world":         return [db / "World"]
    if mode == "maincharacter": return [db / "PC"]      # the player-character store the Main Character tab owns
    if mode == "plot":          return [db / "World"]   # the spine is World/07_Timeline.json
    return [db / "NPCs"]

def _build_snap_base(db: Path, mode: str) -> Path:
    return build_root(db) / "Snapshots" / mode

def list_build_snapshots(db: Path, mode: str) -> list:
    base = _build_snap_base(db, mode)
    if not base.exists():
        return []
    return sorted(int(p.name) for p in base.iterdir() if p.is_dir() and p.name.isdigit())

def push_build_snapshot(db: Path, mode: str):
    """Checkpoint the affected store + this mode's chat history BEFORE harvest mutates them."""
    import shutil
    base = _build_snap_base(db, mode)
    base.mkdir(parents=True, exist_ok=True)
    snaps = list_build_snapshots(db, mode)
    nid = (snaps[-1] + 1) if snaps else 1
    snap = base / str(nid)
    snap.mkdir()
    for t in _build_targets(db, mode):
        if t.exists():
            shutil.copytree(t, snap / t.name)
    hp = build_hist_path(db, mode)
    if hp.exists():
        shutil.copy2(hp, snap / hp.name)
    for old in snaps[:max(0, len(snaps) - (BUILD_SNAP_MAX - 1))]:
        shutil.rmtree(base / str(old), ignore_errors=True)
    return nid

def pop_build_snapshot(db: Path, mode: str) -> bool:
    import shutil
    snaps = list_build_snapshots(db, mode)
    if not snaps:
        return False
    snap = _build_snap_base(db, mode) / str(snaps[-1])
    for t in _build_targets(db, mode):
        snap_t = snap / t.name
        if t.exists():                       # clear live first, then restore from snapshot
            shutil.rmtree(t, ignore_errors=True)
        if snap_t.exists():
            shutil.copytree(snap_t, t)        # (absent in snapshot → target rolls back to gone)
    hp = build_hist_path(db, mode)
    hp_snap = snap / hp.name
    if hp_snap.exists():
        shutil.copy2(hp_snap, hp)
    elif hp.exists():                        # snapshot predates any history → undo to no chat turn
        hp.unlink()
    shutil.rmtree(snap, ignore_errors=True)
    return True

# ─── Build LLM calls ─────────────────────────────────────────────────────────
def _build_cross_messages(mode: str, db: Path, msg: str) -> list:
    """Cross-mode grounding so a build mode is not blind to the rest of the project:
    the OTHER store (world↔cast) + a relevant slice of ACTUAL play history (semantic recall)."""
    out = []
    if mode == "world":
        cast = char_build_context(db)
        if cast:
            slim = [{"npc_id": c["npc_id"], "name": c["name"], "descriptor": c.get("descriptor", "")} for c in cast]
            out.append({"role": "system", "content":
                "[CAST — characters that already exist; keep the world consistent with them, you may "
                "reference them but do NOT define characters here]\n" + json.dumps(slim, ensure_ascii=False)})
    else:
        wc = wingman_world_context(db)
        if wc:
            out.append({"role": "system", "content":
                "[WORLD — canon the character must fit; reference it, do NOT rewrite world facts here]\n" + wc})
        if mode == "maincharacter":                       # the PC must fit the existing cast too
            cast = char_build_context(db)
            if cast:
                slim = [{"npc_id": c["npc_id"], "name": c["name"], "descriptor": c.get("descriptor", "")} for c in cast]
                out.append({"role": "system", "content":
                    "[CAST — characters the player-character may know; reference them, do NOT define "
                    "or edit them here]\n" + json.dumps(slim, ensure_ascii=False)})
    if mode != "maincharacter":                       # world & NPC modes must also know who the player plays as
        pc = pc_build_context(db)
        if pc.get("name") or pc.get("description"):
            out.append({"role": "system", "content":
                "[PLAYER_CHARACTER — who the player plays as; keep the world/cast consistent with them "
                "and you may reference them, but do NOT define or edit the player-character here]\n"
                + json.dumps(pc, ensure_ascii=False)})
    try:                                              # pull relevant moments from the real game so far
        q = H.build_query(msg, {}, db)
        # budget must cover k×(snippet + [T… game_date] tag ~40): at 1200 the k=4 ask could
        # mathematically never ship more than 2 of its 600-char slices (measured: the cap fired
        # on 15/15 probe questions, silently halving this block's reach).
        rb, _ = H.recall_block(db, q[0], q[1], q[2], 2700, set(), 4, 600,
                             query_text=q[3], cfg=H.load_cfg(), q_tags=q[4])
        if rb:
            out.append({"role": "system", "content":
                "[FROM PLAY — relevant moments from the actual game so far (context only)]\n" + rb})
    except Exception as _e:
        _swallow("build.cross_recall", _e)
    return out

def build_narrator_stream(mode: str, msg: str, db: Path, pri: dict):
    """Stream the OOC co-builder reply (Prompts/Narrator/{World,Character}.txt), grounded on
    the canon/cast the Play tab uses + this tab's recent chat replayed as a real conversation."""
    if not pri.get("api_key") or str(pri.get("api_key", "")).startswith("YOUR_"):
        yield "[Narrator: API key not configured]"
        return
    sysp = read_prompt(H.PROMPTS / "Narrator" / _BUILD_NARRATOR_PROMPT[mode])
    messages = [{"role": "system", "content": sysp}]
    # The Wingman had no language instruction of any kind until 2026-09-03 — it answered in whatever
    # the conversation had drifted to, on momentum alone. Momentum loses to data, which is precisely
    # what voxlane measured on the Play side (a Thai run of 200+ turns flipped to 5% the turn one
    # more block landed at the tail of the prompt), and the Wingman ships far bigger blocks than that
    # — WORLD_CONTEXT alone runs tens of thousands of characters of canon.
    # Only when the campaign HAS a pin: unpinned means no block at all, so a campaign that never
    # chose sends byte-for-byte the request it always did. Placed second, right behind the system
    # prompt, because everything after it is the part that changes between turns and a cache prefix
    # is only worth what stays put (prompt_cache_cost).
    _blang = H.narration_lang(H.effective_cfg(H.load_cfg(), db))
    if _blang:
        messages.append({"role": "system", "content": "[LANGUAGE] " + H._lang_directive("", _blang)})
    if mode == "world":
        ctx = wingman_world_context(db)
        if ctx:
            messages.append({"role": "system", "content":
                "[WORLD_CONTEXT — the worldbook canon so far; build ON this, never contradict]\n" + ctx})
    elif mode == "maincharacter":
        messages.append({"role": "system", "content":
            "[PLAYER_CHARACTER — the player's own character so far; build ON this, never reinvent]\n"
            + json.dumps(pc_build_context(db), ensure_ascii=False)})
        ctx = wingman_world_context(db)
        if ctx:
            messages.append({"role": "system", "content":
                "[WORLD_CONTEXT — canon the character must fit; reference it, do NOT rewrite world facts here]\n" + ctx})
    elif mode == "plot":
        messages.append({"role": "system", "content":
            "[SPINE — the beats already on this campaign's calendar; amend these by id, do NOT "
            "re-propose one that is already here]\n" + json.dumps(plot_build_context(db), ensure_ascii=False)})
        ctx = wingman_world_context(db)
        if ctx:
            messages.append({"role": "system", "content":
                "[WORLD_CONTEXT — the world whose own rules decide what could plausibly be coming; "
                "build the spine OUT of this, never contradict it, and do NOT rewrite world facts here]\n" + ctx})
    else:
        ctx = char_build_context(db)
        if ctx:
            messages.append({"role": "system", "content":
                "[CHARACTERS_CONTEXT — the cast so far: npc_id,name,descriptor,bio]\n"
                + json.dumps(ctx, ensure_ascii=False)})
    for m in _build_cross_messages(mode, db, msg):       # cross-mode: other store + play recall
        messages.append(m)
    self_recall = build_self_recall(db, mode, msg)       # LANE 1: this tab's OWN far-back relevant turns
    if self_recall:
        messages.append({"role": "system", "content": self_recall})
    for t in recent_build(db, mode):
        a = (t.get("author") or "").strip()
        n = (t.get("narrator") or "").strip()
        if a:
            messages.append({"role": "user", "content": a})
        if n:
            messages.append({"role": "assistant", "content": n})
    messages.append({"role": "user", "content": msg})
    payload = {"model": pri.get("model", ""), "temperature": 0.7, "messages": messages, "stream": True}
    headers = {"Authorization": f"Bearer {pri['api_key']}"}
    yield from H._chat_stream(pri.get("url", ""), payload, headers, timeout=90, tag=f"build_{mode}")

def build_auditor(mode: str, msg: str, narr: str, db: Path, sec: dict):
    """Post-harvest (Prompts/Auditor/{World,Character}.txt) → structured JSON or None."""
    if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return None
    sysp = read_prompt(H.PROMPTS / "Auditor" / _BUILD_AUDITOR_PROMPT[mode])
    if mode == "world":
        payload_in = {"author_message": msg, "narrator_response": narr,
                      "world_context": wingman_world_context(db), "recent_history": recent_build(db, mode),
                      "existing_cast": [c["name"] for c in char_build_context(db) if c.get("name")],
                      "player_character": pc_build_context(db)}    # reference only — the world must fit the PC
    elif mode == "maincharacter":
        payload_in = {"author_message": msg, "narrator_response": narr,
                      "player_character": pc_build_context(db), "recent_history": recent_build(db, mode),
                      "world_canon_ref": wingman_world_context(db),
                      "existing_cast": [c["name"] for c in char_build_context(db) if c.get("name")]}
    elif mode == "plot":
        payload_in = {"author_message": msg, "narrator_response": narr,
                      "spine": plot_build_context(db), "recent_history": recent_build(db, mode),
                      "world_canon_ref": wingman_world_context(db),
                      "existing_cast": [c["name"] for c in char_build_context(db) if c.get("name")],
                      "player_character": pc_build_context(db)}   # reference only — beats are not people
    else:
        payload_in = {"author_message": msg, "narrator_response": narr,
                      "characters_context": char_build_context(db), "recent_history": recent_build(db, mode),
                      "world_canon_ref": wingman_world_context(db),
                      "player_character": pc_build_context(db)}    # reference only — NPCs must fit the PC
    payload = {"model": sec.get("model", ""), "temperature": 0.0,
               "messages": [{"role": "system", "content": sysp},
                            {"role": "user", "content": json.dumps(payload_in, ensure_ascii=False)}],
               "response_format": {"type": "json_object"}, "stream": False}
    headers = {"Authorization": f"Bearer {sec['api_key']}"}
    return H._chat_json(sec.get("url", ""), payload, headers, timeout=40, retries=1, tag=f"harvest_{mode}")

# ─── Build harvest → V8 stores ───────────────────────────────────────────────
def _empty_world_ledger() -> dict:
    return {"created": [], "updated": [], "removed": [], "cat": [], "ent": [], "src": {"author": 0, "ai": 0}}

def apply_world_build(db: Path, out: dict, turn: int) -> dict:
    """World harvest → worldbook canon (the Play tab injects these always-on). Honors the Auditor's
    id/action: CREATE = new entry; UPDATE = refine the matching fact IN PLACE (matched by the
    Auditor slug → name → normalized text), promoting author-confirmed provisional facts to
    established. Also applies world_updates.remove[]. Returns a Level-C ledger
    {created,updated,removed,cat,ent,src} — NOT an int — so the tracker can index what changed.
    (The Auditor slug is stored as entry['slug'] so a later UPDATE can find the same fact even
    though the canonical id is the running wb{n}.)"""
    ledger = _empty_world_ledger()
    if not isinstance(out, dict) or out.get("out_of_scope"):
        return ledger
    wu = out.get("world_updates") or {}
    # 🩸 The climate lane was first wired into apply_world — which runs on PLAY turns only. A world
    # is built in the Wingman tab, through this function, so the field could be described perfectly
    # in the schema and still be set by nobody: measured live, 0 of 6 built worlds came back with a
    # climate. Same shape as the countdown lane, voxtimbre and verify_narration — a finished
    # mechanism with no intake. Unit tests cannot see it, because they call the fold directly.
    H._apply_world_time(db, wu, authored=True)     # the Wingman build tab: the AUTHOR is speaking
    wb = H.load_worldbook(db)
    ents = wb.get("entries", [])
    by_id   = {str(e.get("id")): e for e in ents if isinstance(e, dict)}
    by_slug = {str(e.get("slug")): e for e in ents if isinstance(e, dict) and e.get("slug")}
    by_norm = {H._canon_norm(e.get("text", "")): e for e in ents if isinstance(e, dict)}
    by_name = {}
    for e in ents:
        if isinstance(e, dict) and ":" in (e.get("text") or ""):
            by_name.setdefault(e["text"].split(":", 1)[0].strip().lower(), e)
    running = H._next_wb_num(ents)

    for w in wu.get("upsert") or []:
        if not isinstance(w, dict):
            continue
        fact = (w.get("fact") or "").strip()
        if not fact:
            continue
        cat  = (w.get("category") or "world").strip()
        name = (w.get("name") or "").strip()
        text = f"{name}: {fact}" if name and name.lower() not in fact.lower() else fact
        src  = "author" if w.get("source") == "author" else "ai"
        action = str(w.get("action") or "").strip().lower()
        gid  = str(w.get("id") or "").strip()
        norm = H._canon_norm(text)
        # locate the existing fact this refers to: Auditor slug → leading name → exact text
        tgt = (by_slug.get(gid) if gid else None) or (by_name.get(name.lower()) if name else None) or by_norm.get(norm)
        if tgt is not None:
            if H._canon_norm(tgt.get("text", "")) == norm and tgt.get("source") == src and action != "update":
                continue                                   # identical fact, no stronger claim → dedup no-op
            H.update_canon_entry(tgt, text, src, turn)
            if gid and not tgt.get("slug"):
                tgt["slug"] = gid
            by_norm[norm] = tgt
            ledger["updated"].append(tgt.get("id"))
        else:
            running += 1
            eid = f"wb{running}"
            entry = {"id": eid, "slug": gid, "topic": cat, "text": text, "turn": turn,
                     "source": src, "chk": H.compute_chk(f"{eid}|{text}|{src}|{turn}")}
            ents.append(entry)
            by_id[eid] = entry
            if gid:
                by_slug[gid] = entry
            by_norm[norm] = entry
            if name:
                by_name.setdefault(name.lower(), entry)
            ledger["created"].append(eid)
        ledger["src"][src] += 1
        if cat not in ledger["cat"]:
            ledger["cat"].append(cat)
        if name and name not in ledger["ent"]:
            ledger["ent"].append(name)

    for rid in wu.get("remove") or []:
        rid = str(rid).strip()
        tgt = by_slug.get(rid) or by_id.get(rid)
        if tgt is not None and tgt in ents:
            ents.remove(tgt)
            by_id.pop(str(tgt.get("id")), None)
            by_slug.pop(str(tgt.get("slug")), None)
            ledger["removed"].append(tgt.get("id"))

    wb["entries"] = H._cap_worldbook(ents)
    H.save_worldbook(db, wb)
    return ledger

_SCAR_PARTS = {"head", "body", "arm", "leg"}

def _core_zones(core: dict) -> list:
    """The stampable zones of a core: every top-level key, and each body part separately.

    The parts are split out because that is the granularity at which they get CORRECTED — the whole
    reason appearance stopped being one paragraph. Stamping all of `appearance` as one zone would
    mean an author-stated hair colour also froze the arms nobody has described yet."""
    out = []
    for k, v in (core or {}).items():
        if k == "appearance" and isinstance(v, dict):
            out.append("appearance")
            out.extend(f"appearance.{pk}" for pk in v if pk in _SCAR_PARTS)
        else:
            out.append(k)
    return out

def _author_locked(zone: str, stamps: dict) -> bool:
    """True when this zone — or the appearance it hangs under — is the author's own word."""
    if not isinstance(stamps, dict):
        return False
    if stamps.get(zone) == "author":
        return True
    return "." in zone and stamps.get(zone.split(".", 1)[0]) == "author"

def strip_author_zones(incoming: dict, stamps: dict) -> dict:
    """Drop from an AI-sourced upsert every zone the AUTHOR already established.

    The rule the author asked for is "คำผู้เขียนชนะรายละเอียดที่ AI แต่งเติมเสมอ", and card-level
    `source` could not deliver it: a card is one flag for twelve sections, so an AI pass that touched
    only backstory still marked the whole card `ai`, and an author-stated hair colour had no way to
    outrank an invented one. Stamps start EMPTY on every card on disk today, so this wall guards
    nothing until real author edits begin to fill it — it can only ever gain teeth, never surprise."""
    if not isinstance(incoming, dict) or not isinstance(stamps, dict) or not stamps:
        return incoming if isinstance(incoming, dict) else {}
    out = {}
    for k, v in incoming.items():
        if k == "appearance" and isinstance(v, dict):
            kept = {pk: pv for pk, pv in v.items()
                    if not _author_locked(f"appearance.{pk}" if pk in _SCAR_PARTS else "appearance", stamps)}
            if kept:
                out[k] = kept
        elif not _author_locked(k, stamps):
            out[k] = v
    return out

def apply_scar_add(core: dict, marks) -> bool:
    """Write permanent marks from ONE finished turn into core.appearance.<part>.scar.

    A scar is CANON, not body state: `now` is the transient layer that decays and gets overwritten
    every turn, and a wound that becomes a scar has to outlive all of that. So this writes into the
    same core the build tab writes — which is also why it is NOT gated on `body_label_pass`: that
    switch governs the transient layer, and a campaign that turns it off to save tokens must not
    quietly stop remembering that a character got cut (a guard that only closes one direction is
    how the ahegao labels went missing for eleven turns).

    Returns True when something was actually added. Duplicates are dropped, so the same mark
    reported on two turns does not accrete into a list of identical scars."""
    if not isinstance(core, dict) or not isinstance(marks, (list, tuple)):
        return False
    ap = core.get("appearance")
    if not isinstance(ap, dict):
        ap = {}; core["appearance"] = ap
    hit = False
    for mk in marks:
        if not isinstance(mk, dict):
            continue
        part = str(mk.get("part") or "").strip().lower()
        text = str(mk.get("mark") or "").strip()
        if part not in _SCAR_PARTS or not text:
            continue                              # an unrecognized part is ignored, never guessed at
        slot = ap.get(part)
        if not isinstance(slot, dict):
            slot = {}; ap[part] = slot
        cur = slot.get("scar")
        cur = list(cur) if isinstance(cur, (list, tuple)) else ([cur] if str(cur or "").strip() else [])
        if text not in cur:
            cur.append(text); slot["scar"] = cur; hit = True
    return hit

def _merge_build_zone(dst: dict, src: dict):
    """Deep-merge a character core zone: nested dicts recurse, lists union, scalars set.
    (Recursion matters: psyche.wounds/motivations live two levels down — a shallow update
    would overwrite them on every character edit instead of accreting.)"""
    for k, v in (src or {}).items():
        if isinstance(v, dict):
            tgt = dst.get(k)
            if isinstance(tgt, dict):
                _merge_build_zone(tgt, v)
            else:
                dst[k] = v
        elif isinstance(v, list):
            ex = dst.get(k) if isinstance(dst.get(k), list) else []
            dst[k] = ex + [x for x in v if x not in ex]
        elif v not in (None, ""):
            dst[k] = v

# The section labels _compose_bio glues onto a cast core. They used to be Thai string literals, which
# made this function a permanent Thai leak into an English campaign's prompt: bio IS what the Play
# Narrator reads about an NPC, and it is RE-COMPOSED from core every time the Auditor rebuilds that
# character. So translating the stored canon was not enough on its own — the first rebuild after the
# translation would have written "ตัวตน:" back into an all-English campaign, with nothing to show why.
# Keyed by the language of the core itself (see _compose_bio) rather than by config, because the bio
# has to match the CONTENT it is wrapping, and that content is right there.
# Labels for every block this file COMPOSES out of stored data and ships to a model — the cast bio
# (_compose_bio), the PC identity block (format_pc_profile) and the shared-history line (format_bond).
# Translating a campaign moves the DATA; these labels live in code, so each composer picks the row
# matching its own content's language (see _label_row) or the text walks back in mixed.
_BIO_LABELS = {
    "Thai":    {"identity": "ตัวตน", "appearance": "รูปลักษณ์", "voice": "น้ำเสียง",
                "motivations": "แรงขับ", "wounds": "บาดแผล", "contradictions": "ความย้อนแย้ง",
                "facet": "ด้าน", "line": "เส้นที่ไม่ข้าม", "skills": "ทักษะ", "likes": "ชอบ",
                "dislikes": "ไม่ชอบ", "backstory": "ภูมิหลัง", "notes": "หมายเหตุ",
                "age": "อายุ", "name": "ชื่อ", "open_threads": "ยังค้างระหว่างกัน",
                "orientation": "รสนิยม", "head": "หัว", "torso": "ลำตัว", "arm": "แขน",
                "leg": "ขา", "eye": "ตา", "hair": "ผม", "cut": "ทรงผม", "face": "ใบหน้า",
                "scar": "แผลเป็น"},
    "English": {"identity": "Identity", "appearance": "Appearance", "voice": "Voice",
                "motivations": "Drives", "wounds": "Wounds", "contradictions": "Contradictions",
                "facet": "On", "line": "Lines never crossed", "skills": "Skills", "likes": "Likes",
                "dislikes": "Dislikes", "backstory": "Background", "notes": "Notes",
                "name": "Name", "age": "Age", "open_threads": "Unresolved between them",
                "orientation": "Orientation", "head": "Head", "torso": "Torso", "arm": "Arms",
                "leg": "Legs", "eye": "Eyes", "hair": "Hair", "cut": "Hairstyle", "face": "Face",
                "scar": "Scars"},
}

# ─── Appearance broken into body parts (2026-08-28-p1cardcore) ─────────────────────────────────
# `appearance` was three free-text lines (build/features/dress), and that shape is WHY the Narrator
# could never be corrected on ONE feature: "ผมสีแดง" sat inside a sentence that also carried height,
# dress and bearing, so there was nothing to point at and nothing that could read as missing. Each
# visible feature gets its own slot below.
#
# 🔑 THE ORDER LIVES HERE, NOT IN THE DICT. These lines ship inside the cacheable prefix; if the
# render order followed dict insertion order, two characters built in a different sequence would
# produce different bytes for identical content and miss the cache every turn (prompt_cache_cost).
#
# `body` carries only its scars on purpose: รูปร่าง already has exactly one home in `build`, and a
# second field meaning the same thing is the parallel-value scar this project has paid for twice
# (spine_day_derive, age_lane). The renderer puts `build` in the torso's place; the schema does not
# store it twice.
_APPEARANCE_PARTS = (                    # (core key, label key, ((field, label key), …))
    ("head", "head",  (("eye", "eye"), ("hair", "hair"), ("cut", "cut"), ("face", "face"))),
    ("body", "torso", ()),
    ("arm",  "arm",   ()),
    ("leg",  "leg",   ()),
)

def _scar_text(v) -> str:
    """Scars accrete, so they are stored as a list (list-union is what _merge_build_zone does to a
    list, which is exactly right for a mark that is gained and then kept). A plain string is still
    read, because an author writing the card by hand will type one."""
    if isinstance(v, (list, tuple)):
        return "; ".join(str(x).strip() for x in v if str(x).strip())
    return str(v or "").strip()

_LEGACY_SPLIT = re.compile(r"[,;·|、]|\s{1,}")

def _legacy_minus_parts(text: str, part_vals: list) -> str:
    """The legacy prose with whatever the body parts ALREADY say taken out of it.

    💥 Measured live (2026-08-28, DeepSeek): asked to fill the new per-part slots, the model filled
    BOTH — `features` kept "ตาสีเขียวมรกต ผมสีน้ำตาลเข้ม… ใบหน้ามีกระ…" while head{eye,hair,face}
    carried the same three facts — and the bio then printed all of it twice, on every turn, forever.
    The prompt rule forbidding exactly that ([BODY_PARTS] "NEVER restate in a part what a legacy line
    already says") was in the prompt and was simply not followed.

    🔑 So the wall is STRUCTURAL, not another sentence in the prompt. This is the project's own
    standing rule about new behaviour: a rule the model can ignore is not a guarantee, and the eighth
    [TURN_DIRECTIVE] round is what it costs to relearn it.

    Subtraction rather than suppression, because the two are not the same size: dropping the whole
    `features` line whenever a part is filled would also drop whatever the parts do NOT cover (a
    tattoo, a missing ear), and losing the author's detail is worse than paying for it twice. A chunk
    is removed only when a part value is actually inside it, so anything unmatched survives."""
    if not text or not part_vals:
        return text
    keep = []
    for chunk in _LEGACY_SPLIT.split(text):
        c = chunk.strip()
        if not c:
            continue
        if any(v and (v in c or c in v) for v in part_vals):
            continue                       # the parts already say this one
        keep.append(c)
    return " ".join(keep)

def _render_appearance(ap: dict, L: dict, cap: int = 0) -> list:
    """The appearance lines for ONE character: the legacy prose line, then one line per body part
    that actually holds something.

    WALL — a part holding nothing renders NOTHING. That is the entire backward-compatibility
    guarantee: every card on disk today carries only build/features/dress, so it has to come out of
    here byte-for-byte identical to what it got before these parts existed. A part that rendered
    "หัว: -" instead would rewrite all 101 stored bios on their next rebuild and then pay for the
    difference on every single turn, in exchange for no information whatsoever.

    (The `-` that reads as "ยังไม่เคยถูกถาม" belongs to the compact tracker row, where the reader is
    scanning fixed columns. Here the reader is reading prose, and in prose silence already says it.)"""
    out = []
    # Everything the parts carry, so the legacy prose can have it subtracted out (see above).
    _pvals = []
    for _k, _lk, _fs in _APPEARANCE_PARTS:
        _pt = ap.get(_k)
        if not isinstance(_pt, dict):
            continue
        _pvals.extend(str(_pt.get(f) or "").strip() for f, _ in _fs)
        _sc = _pt.get("scar")
        _pvals.extend(str(x).strip() for x in (_sc if isinstance(_sc, (list, tuple)) else [_sc]) if x)
    _pvals = [v for v in _pvals if v]
    _feat  = _legacy_minus_parts(str(ap.get("features") or ""), _pvals) if _pvals else ap.get("features")
    legacy = "; ".join(str(x) for x in (ap.get("build"), _feat, ap.get("dress")) if x)
    if legacy:
        out.append(f"{L['appearance']}: " + _cap(legacy, cap))
    for key, lkey, fields in _APPEARANCE_PARTS:
        part = ap.get(key)
        if not isinstance(part, dict):
            continue
        bits = []
        for fkey, flkey in fields:
            v = str(part.get(fkey) or "").strip()
            if v:
                bits.append(f"{L[flkey]} {v}")
        sc = _scar_text(part.get("scar"))
        if sc:
            bits.append(f"{L['scar']} {sc}")
        if not bits:                     # the part exists as an empty dict → still says nothing
            continue
        out.append(_cap(f"{L['appearance']}·{L[lkey]}: " + " | ".join(bits), cap))
    return out

def _label_row(text: str) -> dict:
    """The label set matching `text`'s own language, Thai when undecidable.

    Thai is the fallback on purpose: it is what every campaign written before 2026-08-01 got, so a
    Thai (or empty) campaign keeps composing byte-identical blocks to the ones it has always had."""
    return _BIO_LABELS.get(H._dominant_lang(text or "") or "Thai", _BIO_LABELS["Thai"])

# Per-SECTION caps, not one cap for the whole card (2026-08-28-p1cardcore). A single head-slice over
# the finished block cuts whatever happens to be last, so one long ภูมิหลัง would silently eat the
# room meant for แผลเป็น — the reader never learns a feature was dropped, it just is not there. A cap
# per section makes a long section cost only itself. 0 = uncapped.
#
# 🔑 EVERY NUMBER HERE SITS ABOVE THE LONGEST VALUE ON DISK TODAY, measured across all 101 cards
# (appearance 988 · backstory 1020 · notes 398 · voice 439). A cap is a runaway guard, not a budget
# to be spent: the first draft of this table was invented rather than measured and would have cut
# 588 characters of the author's own writing off nebulaparker and 0 characters off anyone else —
# a silent edit to authored canon, which is the one thing a cap must never do.
_BIO_SECTION_CAP = {"appearance": 2000, "backstory": 2000, "notes": 1200, "voice": 1000}

def _cap(text: str, n: int) -> str:
    """Head-slice with a visible ellipsis, so a reader can tell a cut from an ending."""
    return text[:n].rstrip() + " …" if n and len(text) > n else text

def _compose_bio(core: dict, *, mature: bool = False) -> str:
    """Flatten a structured character core into a readable bio the Play Narrator can use.

    The labels follow the core's OWN language, so an English cast reads as English prose and a Thai
    one is byte-identical to what it has always been. Undecidable content falls back to Thai — that
    is what every campaign written before 2026-08-01 got, and none of them should shift.

    `mature` gates the sexuality line AT THE COMPOSER, not at the writer: with the mode off the line
    is never assembled, so nothing has to be scrubbed downstream and no half-open door is left for a
    later reader to walk through. (maturegate took six separate gates to close for exactly the
    opposite arrangement.) It defaults to CLOSED so a caller that forgets cannot leak the line."""
    if not isinstance(core, dict):
        return ""
    L = _label_row(json.dumps(core, ensure_ascii=False))
    parts = []
    ident = core.get("identity") or {}
    if ident:
        # `age` is deliberately NOT here. This string is composed once and SAVED (see apply_char_build),
        # so a number baked in at build time is frozen for the life of the campaign: the story could
        # run 12 years and the bio would still introduce a 25-year-old as thirteen. The age rides
        # beside the bio as a live field instead — enrich_npc_profiles fills it from the clock every
        # turn. Same rule as due_day vs game_day: a value that can be derived is never also stored.
        head = ", ".join(str(x) for x in (ident.get("role"), ident.get("origin")) if x)
        parts.append(f"{L['identity']}: {ident.get('name','')}" + (f" ({head})" if head else ""))
    # Sexuality had NO home anywhere in the engine before this — 0 hits across code, prompts and all
    # 80 cards — so a Narrator asked to write attraction had nothing but inference to go on.
    _ori = str(ident.get("orientation") or "").strip()
    if mature and _ori:
        parts.append(f"{L['orientation']}: {_ori}")
    ap = core.get("appearance") or {}
    if ap:
        parts.extend(_render_appearance(ap, L, _BIO_SECTION_CAP.get("appearance", 0)))
    vo = core.get("voice") or {}
    if vo:
        # `timbre` is a system key, not author prose, so it is rendered through VOX_TIMBRE rather
        # than printed raw — the bio is read in ordinary scenes where no vox cue fires, and a
        # character's register is as true across a dinner table as it is anywhere else. The cue
        # adds the intimate SPELLING on top of this; neither one restates the other.
        _tb = str(vo.get("timbre") or "").strip().lower()
        _vbits = [vo.get("manner"), vo.get("tone"), vo.get("register"), vo.get("verbal_tics")]
        if _tb in H.VOX_TIMBRE:
            _vbits.insert(0, H.VOX_TIMBRE[_tb].split(" — ")[0].split(",")[0])
        parts.append(f"{L['voice']}: " + _cap("; ".join(str(x) for x in _vbits if x), _BIO_SECTION_CAP.get("voice", 0)))
    ps = core.get("psyche") or {}
    if ps:
        for lkey, key in (("motivations", "motivations"), ("wounds", "wounds"), ("contradictions", "contradictions")):
            v = ps.get(key)
            if v:
                parts.append(f"{L[lkey]}: " + "; ".join(str(x) for x in v))
        for ms in ps.get("moral_shading") or []:
            if isinstance(ms, dict) and ms.get("facet"):
                parts.append(f"{L['facet']} {ms.get('facet')}: {ms.get('shade','')} {ms.get('note','')}".strip())
        for ml in ps.get("moral_lines") or []:
            if isinstance(ml, dict) and ml.get("line"):
                parts.append(f"{L['line']}: {ml.get('line')}")
    for lkey, key in (("skills", "skills"), ("likes", "likes"), ("dislikes", "dislikes")):
        v = core.get(key)
        if v:
            flat = [x.get("domain", "") if isinstance(x, dict) else str(x) for x in v]
            parts.append(f"{L[lkey]}: " + "; ".join(str(x) for x in flat if x))
    if core.get("backstory"):
        parts.append(f"{L['backstory']}: " + _cap(str(core["backstory"]), _BIO_SECTION_CAP.get("backstory", 0)))
    if core.get("notes"):
        parts.append(f"{L['notes']}: " + _cap(str(core["notes"]), _BIO_SECTION_CAP.get("notes", 0)))
    return "\n".join(p for p in parts if p.strip())

def _empty_char_ledger() -> dict:
    return {"touched": [], "created": [], "updated": [], "removed": [], "zones": [], "rel": [],
            "ent": [], "pc": False, "src": {"author": 0, "ai": 0}, "pc_blocked": []}


PC_REL_ID = "pc"     # id สงวนสำหรับ "ปลายทางคือผู้เล่น" — ดู _pc_wall_upserts

def _pc_wall_upserts(rows, db: Path, ledger: dict) -> list:
    """Ceiling guard on the BUILD lane — the twin of `drop_pc_profiles`, which has guarded the play
    lane since 2026-07-22 with the note *"the PC must NEVER enter the NPC roster"*.

    The build lane never got one, and on 2026-09-04 เจ้านาย found what that costs: `ไปๆ (copy)`
    held `NPCs/gus-walkner` — the player character `กัส วาร์คเนอร์`, with `build_status` and
    `core_src` on it, which only this function writes. It was not idle. It rode the `[N:]` tracker
    every turn of the last session (the player's bond with himself), the routine lane gave him a
    day, the task lane gave him a 60-minute errand, and `/api/npcs` returned him as the first card
    in the drawer.

    The wall existed — in the PROMPT (`Auditor/Character.txt` `[PC] WALL`, three separate lines).
    🔑 A rule the model does not follow is not a wall. This is the same lesson the play lane
    learned three years of turns ago; the fix is the same shape, deterministic, no model in it.

    ⭐ It lives INSIDE apply_char_build rather than at its call sites on purpose. Two callers write
    through this function — the live canon (`api_build_send`) and the pre-game baseline
    (`refresh_play_baseline`, removed in v2 0.6 — author edits now reach reset through author_write's
    log) — and the baseline call ran AFTER `_turn_cache_end()`, so it wrote
    straight to disk while the live batch can still be rolled back. That asymmetry is how the ghost
    card came to exist in `Play_Baseline/` with no build-log and no history entry to explain it.
    A guard at one call site would have left the other open; a guard here closes both.

    Relationships pointing AT the player are NOT dropped — the prompt has always invited them
    ("reference the player as the relationship 'to'") and they carry the author's own words. What
    it never said was which id to use, so the model minted a slug off the PC's name and that slug
    is precisely what became a card. They are retargeted to PC_REL_ID instead."""
    keys = H.pc_identity_keys(db)
    if not keys or not isinstance(rows, list):
        return rows if isinstance(rows, list) else []
    kept = []
    for c in rows:
        if not isinstance(c, dict):
            continue
        if any(H._norm_name(c.get(f)) in keys for f in ("id", "name", "descriptor")) \
                or H._norm_name(c.get("id")) == PC_REL_ID:
            ledger["pc_blocked"].append(str(c.get("name") or c.get("id") or "?"))
            continue
        kept.append(c)
    return kept

def _adopt_canon_pc(db: Path, pc_name: str, author_desc: str) -> dict | None:
    """M5: playing AS a canon character. If the chosen PC name exact-matches an existing cast member
    (a character the Codex researched into NPCs/), the player is that character — not a new OC. Returns
    {npc_id, name, description} with the canon bio seeded as the PC's grounding (the author's own words
    win when they gave a substantial description — they're reinterpreting the character), and REMOVES
    that character from the NPC roster so they are not simultaneously PC and NPC. None when there is no
    cast match. Fanfic-only: an OC campaign's PC never absorbs a same-named NPC (they may be different
    people the author happens to have named alike)."""
    pc_name = (pc_name or "").strip()
    if not pc_name or H.load_campaign_meta(db).get("campaign_type") != "fanfic":
        return None
    nid = H._npc_identity_map(db).get(H._norm_name(pc_name))
    folder = db / "NPCs" / nid if nid else None
    if not nid or not folder.exists():
        return None
    prof = H.load_json(folder / "Profile.json")
    canon_bio  = (prof.get("bio") or _compose_bio(prof.get("core") or {}) or "").strip()
    canon_name = (prof.get("name") or pc_name).strip()
    desc = (author_desc or "").strip()
    if len(desc) < 24 or H._norm_name(desc) == H._norm_name(pc_name):   # thin / just the name → canon bio is the grounding
        desc = canon_bio
    import shutil
    shutil.rmtree(folder, ignore_errors=True)                       # one person: remove the NPC copy from the roster
    return {"npc_id": nid, "name": canon_name, "description": desc or canon_bio,
            "canon_ref": nid, "canon_bio": canon_bio}

def apply_char_build(db: Path, out: dict, turn: int, scope: str = "all") -> dict:
    """Character harvest → NPC profiles the Play tab reads. Deep-merges the structured `core` (the
    consistency floor) + a composed bio for play grounding, and now also PERSISTS relationships[]
    (§5.1 — previously the Auditor emitted them but nothing wrote them). `evolving` (play-owned) is
    left untouched (§5.2 core-only). Returns a Level-C ledger {touched,created,updated,removed,zones,
    rel,ent,src} — NOT an int — so the tracker can index which character/zones changed.

    scope splits the two write targets so the Edit tabs stay separate (Main Character vs Character):
      · "all" (default) — write both the PC slot (pc_update) and the NPC cast (Codex / baseline replay).
      · "pc"  — the Main Character tab: write ONLY the player-character (pc_update); never touch the cast.
      · "npc" — the Character tab: write ONLY the NPC cast; never touch the player-character."""
    ledger = _empty_char_ledger()
    _age_day_now = H.clock_day(H.load_index(db))          # one clock read for the whole pass — see the
                                                      # age stamp below
    # The composed `bio` IS what the Play Narrator reads about a character, so the mature gate has to
    # be answered HERE, at the moment the string is built and saved. Left at the default the gate is
    # closed, and orientation would have been harvested into `core` on every build and then rendered
    # by nobody, ever — a field with a writer and no reader, which is the same shape as the timbre
    # that had no caller and the [O] schema with no slot to answer in. It reads exactly like a
    # feature that does not work.
    _mature_now = H.mature_on(H.load_cfg())
    if not isinstance(out, dict):
        return ledger
    # Player-character capture: the author opted to define their PC in this tab. Store the given
    # identity (name + a free-text description of what they said) into the PC slot the Play tab reads
    # (PC/02_Mental.profile, same slot apply_setup uses). The PC's deeper nature is still refined
    # through actual play — governed in the Play tab, not pinned to a hard psyche schema here.
    pcu = out.get("pc_update") or {} if scope in ("all", "pc") else {}
    if isinstance(pcu, dict) and (pcu.get("name") or pcu.get("description")):
        mp = db / "PC" / "02_Mental.json"; m = H.load_json(mp)
        profile = m.get("profile") if isinstance(m.get("profile"), dict) else {}
        pc_name = str(pcu.get("name") or "").strip()
        # M5: playing AS a canon cast member? adopt their profile as the PC base + remove the NPC duplicate
        adopted = _adopt_canon_pc(db, pc_name, str(pcu.get("description") or "")) if pc_name else None
        if adopted:
            profile["name"] = adopted["name"]
            profile["description"] = adopted["description"]
            profile["canon_ref"] = adopted["canon_ref"]        # traceability: which cast member this PC is
            profile["canon_bio"] = adopted["canon_bio"]
            ledger["removed"].append(adopted["npc_id"])        # pulled out of the NPC roster
        else:
            if pc_name:                profile["name"] = pc_name
            if pcu.get("description"): profile["description"] = str(pcu["description"]).strip()
        # The PC's age, as a field the engine can carry rather than a number sitting in prose. It has
        # to come through the model rather than a regex over the description, and that is not a
        # shortcut: the live saves keep three ages in one paragraph (Spider Man 2 holds 18, 14 and
        # 18 — the PC, a brother, a memory), so a pattern match cannot tell whose is whose while a
        # reader can. Model supplies the label, engine owns the rate — the GameClock rule.
        _pb = pcu.get("birth")
        if isinstance(_pb, dict) and _pb.get("year"):
            profile["birth"] = {k: _pb[k] for k in ("year", "month", "day") if _pb.get(k)}
        if pcu.get("age") not in (None, ""):
            profile["age_at_start"] = pcu["age"]
            profile["age_day"] = _age_day_now          # …stated on THIS story-day, not on day one
        # The PC's structured core (2026-08-28-p1cardcore) — the VISIBLE layer only: appearance broken
        # into body parts, plus orientation. Deep-merged through the same helper the cast uses, so a
        # part accretes instead of replacing (scar lists union) and one harvest cannot wipe a feature
        # set three turns earlier. psyche stays out by design; see [LOOKS] in MainCharacter.txt.
        _pcore = pcu.get("core") if isinstance(pcu.get("core"), dict) else None
        if _pcore:
            _core = profile.get("core") if isinstance(profile.get("core"), dict) else {}
            # THE FOLD, done here rather than in the prompt: the first time this PC gains a core, the
            # author's existing paragraph moves into core.notes VERBATIM. It has to be a byte copy —
            # asked to carry a paragraph across, a model paraphrases it, and what would be quietly
            # rewritten here is the author's own writing (age_lane came one command from destroying 18
            # translated cards the same way). profile["description"] is left on disk untouched as the
            # way back; format_pc_profile simply stops re-sending it once notes carries the same text,
            # because paying for the same sentences twice a turn is how a prompt gets expensive quietly.
            if not _core and not str(_pcore.get("notes") or "").strip():
                _desc_now = str(profile.get("description") or "").strip()
                if _desc_now:
                    _core["notes"] = _desc_now
            _merge_build_zone(_core, _pcore)
            profile["core"] = _core
        m["profile"] = profile
        H.save_json(mp, m)
        ledger["pc"] = True
        if profile.get("name") and profile["name"] not in ledger["ent"]:
            ledger["ent"].append(profile["name"])
    if scope == "pc":                 # Main Character tab: the player-character is the whole job — no cast write
        return ledger
    if out.get("out_of_scope"):       # world-scoped / off-topic exchange → no cast write (PC already handled)
        return ledger
    cu = out.get("character_updates") or {}
    base = db / "NPCs"
    idmap = H._npc_identity_map(db)
    _pc_keys = H.pc_identity_keys(db)
    # ids the roster ALREADY files the player under — a card that slipped in before this guard
    # existed. Same read drop_pc_profiles does, and the reason is the same: the ghost's own slug
    # ("gus-walkner") normalizes to nothing recognisable, so only the identity map can name it.
    _pc_ids = {nid for k, nid in idmap.items() if k in _pc_keys} if _pc_keys else set()
    for c in _pc_wall_upserts(cu.get("upsert") or [], db, ledger):
        if not isinstance(c, dict):
            continue
        name = (c.get("name") or "").strip()
        nid = H._resolve_npc_id(db, c.get("id") or "", name, idmap=idmap)   # reuse existing id (no build↔play dup)
        if not nid:
            continue
        if nid in _pc_ids:                    # resolved onto the player's own ghost row → refuse
            ledger["pc_blocked"].append(name or nid)
            continue
        folder = base / nid
        existed = folder.exists()
        folder.mkdir(parents=True, exist_ok=True)
        prof = H.load_json(folder / "Profile.json")
        core = prof.get("core") if isinstance(prof.get("core"), dict) else {}
        incoming = c.get("core") or {}
        _prev_age = ((core.get("identity") or {}).get("age") if isinstance(core.get("identity"), dict) else None)
        _src_now  = "author" if c.get("source") == "author" else "ai"
        _stamps   = prof.get("core_src") if isinstance(prof.get("core_src"), dict) else {}
        if _src_now == "ai":
            incoming = strip_author_zones(incoming, _stamps)   # the author's word outranks invention
        _merge_build_zone(core, incoming)                 # deep-merge core only; `evolving` never touched (§5.2)
        for _z in _core_zones(incoming):                  # stamp only the zones THIS upsert carried…
            if _src_now == "author" or not _author_locked(_z, _stamps):
                _stamps[_z] = _src_now                    # …and never downgrade author → ai
        # Stamp the story-day an age was STATED on. The harvest reads a character's age out of what
        # the fiction says at the time, so a sheet written on day 1,800 saying "30" means thirty then
        # — and without the stamp the reader would take it for a day-one baseline and add those 1,800
        # days on top. Only a CHANGED age re-stamps: re-running the build on an unchanged character
        # must not slide its baseline forward and make it younger every time.
        _inc_ident = incoming.get("identity") if isinstance(incoming.get("identity"), dict) else {}
        if _inc_ident.get("age") and str(_inc_ident["age"]) != str(_prev_age or ""):
            core.setdefault("identity", {})["age_day"] = _age_day_now
        ident = core.get("identity") or {}
        ap = core.get("appearance") or {}
        descriptor = (ident.get("role") or ap.get("build") or prof.get("descriptor", "")).strip()
        src = _src_now                                    # computed above, before the author-precedence filter
        prof.update({
            "npc_id": nid,
            "name": name or ident.get("name") or prof.get("name", ""),
            "name_known": True,
            "descriptor": descriptor,
            "core": core,
            "bio": _compose_bio(core, mature=_mature_now) or prof.get("bio", ""),
            "build_status": c.get("status", "established"),
            "source": src,
            "core_src": _stamps,
            "last_built_turn": turn,
        })
        prof["chk"] = H.compute_chk(f"{nid}|{prof['name']}|{src}|{turn}|"
                                  + json.dumps(core, ensure_ascii=False, sort_keys=True))
        H.save_json(folder / "Profile.json", prof)
        ledger["touched"].append(nid)
        (ledger["created"] if not existed else ledger["updated"]).append(nid)
        for z, v in incoming.items():                     # zone index (psyche broken out to sub-facet)
            if z == "psyche" and isinstance(v, dict):
                for sub in v:
                    if f"psyche.{sub}" not in ledger["zones"]:
                        ledger["zones"].append(f"psyche.{sub}")
            elif z not in ledger["zones"]:
                ledger["zones"].append(z)
        if prof["name"] and prof["name"] not in ledger["ent"]:
            ledger["ent"].append(prof["name"])
        ledger["src"][src] += 1
        idmap = H._npc_identity_map(db)                     # refresh so relationships resolve a just-created id

    # §5.1 persist relationships onto the FROM character's profile (G-F: resolve BOTH endpoints)
    for r in out.get("relationships") or []:
        if not isinstance(r, dict):
            continue
        # ── ปลายทางที่เป็นผู้เล่น: ไม่ทิ้ง แต่ให้ชี้ไป id สงวน ────────────────────────────────
        # `Character.txt` เชิญให้เขียนความสัมพันธ์ที่ชี้ไปผู้เล่นมาตลอด ("reference the player as
        # the relationship 'to'") แต่ไม่เคยบอกว่าใช้ id อะไร ⇒ โมเดลปั้น slug จากชื่อ PC เอง แล้ว
        # slug นั้นเองที่กลายเป็นการ์ด. ของจริงในเครื่องนี้: 9 บรรทัดบนการ์ด เรนะ/เรย์/ยูมิ/ฟิน
        # ชี้ไป `gus-walkner` และหลายบรรทัดเป็นคำที่ผู้เขียนพิมพ์เอง — ของมีค่า ห้ามทิ้ง.
        _pc_to = H._norm_name(r.get("to")) in _pc_keys if _pc_keys else False
        if _pc_keys and H._norm_name(r.get("from")) in _pc_keys:
            continue                                      # ต้นทางเป็น PC = ไม่มีการ์ดให้แขวน
        frm = H._resolve_npc_id(db, r.get("from") or "", idmap=idmap)
        to  = PC_REL_ID if _pc_to else H._resolve_npc_id(db, r.get("to") or "", idmap=idmap)
        if to in _pc_ids:                                 # ชี้ไปแถวผีของ PC ที่ยังค้างอยู่
            to = PC_REL_ID
        if not frm or not to or frm == to or not (base / frm).exists():
            continue                                      # never fabricate a character to hang a rel on
        fprof = H.load_json(base / frm / "Profile.json")
        rels  = fprof.get("relationships") if isinstance(fprof.get("relationships"), list) else []
        rtype = (r.get("type") or "").strip()
        rsrc  = "author" if r.get("source") == "author" else "ai"
        rec   = {"to": to, "type": rtype, "note": (r.get("note") or "").strip(), "source": rsrc,
                 "status": r.get("status") or ("established" if rsrc == "author" else "provisional")}
        dup = next((x for x in rels if isinstance(x, dict) and x.get("to") == to
                    and (x.get("type") or "").strip().lower() == rtype.lower()), None)
        if dup:
            dup.update({k: v for k, v in rec.items() if v})   # refine in place
        else:
            rels.append(rec)
        fprof["relationships"] = rels
        H.save_json(base / frm / "Profile.json", fprof)
        ledger["rel"].append(f"{frm}→{to}" + (f"({rtype})" if rtype else ""))

    # remove (G-E: resolve like create — not raw _safe_name, which misses a resolved-slug folder)
    for rid in cu.get("remove") or []:
        import shutil
        # ⛔ คำขอลบที่เอ่ยชื่อผู้เล่น = ปฏิเสธ. ผู้เล่นไม่มีการ์ดให้ลบอยู่แล้ว ดังนั้นคำขอนี้แปลว่า
        #    โมเดลกำลังสับสนว่าใครเป็นใคร — และ `_resolve_npc_id` ชั้นสุดท้ายจะเดา slug ให้เสมอ
        #    ⇒ การเดาผิดตรงนี้ = การ์ดของคนจริงหายถาวร ซึ่งแพงกว่าการไม่ลบอะไรเลยมาก
        #    (แถวผีที่ค้างอยู่ถูกเก็บกวาดด้วยมือ ไม่ใช่ปล่อยให้โมเดลสั่งลบ)
        if _pc_keys and H._norm_name(rid) in _pc_keys:
            ledger["pc_blocked"].append(str(rid))
            continue
        rnid = H._resolve_npc_id(db, rid, idmap=idmap)
        f = base / rnid
        if rnid and f.exists():
            shutil.rmtree(f, ignore_errors=True)
            ledger["removed"].append(rnid)
    return ledger

def _build_totals(db: Path) -> dict:
    return {"world": len(H.load_worldbook(db).get("entries", [])), "characters": len(H._load_npcs(db)),
            "plot": len([e for e in (H.load_timeline(db).get("events") or []) if isinstance(e, dict)])}

def _build_canon_md(db: Path, mode: str) -> str:
    """Render the mode's current structured canon back to human-readable Markdown. The Edit → Manual
    Setting box uses this to show 'the canon that was just committed' after a non-prose (code / card /
    non-human) attachment is summarized by the mode's Auditor — the readable summary replaces the raw
    machine text in the box. World = worldbook facts grouped by topic; Character = PC block + cast."""
    if mode == "world":
        ents = H.load_worldbook(db).get("entries", [])
        groups = {}
        for e in ents:
            if not isinstance(e, dict):
                continue
            topic = (e.get("topic") or "").strip() or "อื่นๆ"
            txt = (e.get("text") or "").strip()
            if txt:
                groups.setdefault(topic, []).append(txt)
        out = []
        for topic in sorted(groups):
            out.append("## " + topic[:1].upper() + topic[1:])
            out.extend("- " + t for t in groups[topic])
        return "\n".join(out).strip()
    if mode == "plot":
        graph = H.beat_edges(db)
        rows  = H._spine_rows_view(H.load_timeline(db))
        if not rows:
            return ""
        names = {r["id"]: r["title"] for r in rows}
        out = ["## โครงเรื่อง"]
        for r in rows:
            when = []
            if isinstance(r.get("day"), int):      when.append(f"วัน {r['day']}")
            mark = "★" if r.get("tier") == "major" else "·"
            line = f"- {mark} **{r['title']}**" + (f" ({' / '.join(when)})" if when else "")
            if r.get("summary"):
                line += f" — {r['summary']}"
            out.append(line)
        if graph["edges"]:
            out.append("## เส้นเชื่อม")
            out.extend(f"- {names.get(e['from'], e['from'])} → {names.get(e['to'], e['to'])}"
                       f" (น้ำหนัก {e['weight']})" for e in graph["edges"])
        return "\n".join(out).strip()
    # character
    parts = []
    pc = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
    if pc.get("name") or pc.get("description"):
        parts.append("## ตัวละครของผู้เล่น (PC)")
        if pc.get("name"):
            parts.append("**" + str(pc["name"]).strip() + "**")
        if pc.get("description"):
            parts.append(str(pc["description"]).strip())
    npcs = H._load_npcs(db)
    if npcs:
        parts.append("## ตัวละครอื่น (NPC)")
        for n in npcs:
            name = (n.get("name") or "").strip() or "(ไม่มีชื่อ)"
            _id2 = ((n.get("core") or {}).get("identity") or {}) if isinstance(n.get("core"), dict) else {}
            desc = (H.strip_bio_age(n.get("bio"), _id2.get("age")) or n.get("descriptor") or "").strip()
            parts.append("- **" + name + "**" + (" — " + desc if desc else ""))
    return "\n".join(parts).strip()
