"""Campaign folders, sizes, meta, effective settings

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from pathlib import Path
import json
import threading
from web.engine.clock import DATE_BY_STORY
from web.engine.clock import date_source
from web.engine.storage import _swallow
from web.engine._host import H

# ── moved code ──
# ─── Campaigns ────────────────────────────────────────────────────────────────

# ════════════════════════════════════════════════════════════════════════════
#  §27 · CAMPAIGN MANAGEMENT — create / delete / copy / select / snapshot
#       จัดการแคมเปญ: สร้าง · ลบ · ก๊อป · เลือก · สแนปช็อต · baseline
# ════════════════════════════════════════════════════════════════════════════
def campaigns_root() -> Path:
    p = H.BASE / "Database" / "Campaigns"
    p.mkdir(parents=True, exist_ok=True)
    return p

def _campaign_path(name: str):
    """Resolve a campaign folder name to its path, or None if unsafe. CRITICAL guard: a blank name
    would make `campaigns_root() / name` resolve to the Campaigns ROOT itself — a delete/rmtree on
    that wipes EVERY campaign. Also blocks path traversal so a name can only be a direct child of the
    campaigns root."""
    name = (name or "").strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name:
        return None
    p = H.campaigns_root() / name
    try:
        if p.resolve().parent != H.campaigns_root().resolve():
            return None
    except Exception:
        return None
    return p

# ─── Windows-portable folder names ───────────────────────────────────────────
# A campaign folder name is typed by the player and becomes a real directory. ext4 only forbids
# "/" and NUL (which _campaign_path already covers), so on Linux almost anything goes — but the
# same folder has to survive on NTFS when the campaign is shared or the app runs on Windows, and
# Win32 forbids a lot more. These rules live in the Win32 path parser (ntdll), NOT in NTFS itself,
# so they cannot be reproduced by writing to an NTFS image from Linux.
#
# Verified under wine (real Win32 layer, 2026-07-31): "? * | > <" and every reserved device name
# fail outright, while a trailing dot/space is SILENTLY STRIPPED — mkdir("ตอนที่ 1.") succeeds as
# "ตอนที่ 1", so the folder ends up under a name the caller never asked for and every later lookup
# by that name 404s. ":" is the one rule wine does not model (it maps to a unix FS where ":" is
# legal); it is rejected here on Microsoft's documented reserved-character list.
#
# Enforced on every OS, not just Windows: a campaign created here may be zipped and opened on a
# Windows machine, so the name has to be portable wherever it was born.
_WIN_FORBIDDEN = '<>:"|?*/\\'
_WIN_RESERVED  = ({"CON", "PRN", "AUX", "NUL"} |
                  {f"{p}{i}" for p in ("COM", "LPT") for i in range(10)})
CAMPAIGN_NAME_MAX = 80          # also what _share_folder_name() truncates imports to

def campaign_name_reason(name: str) -> str:
    """Why `name` is unusable as a campaign folder, as a short machine code the UI translates —
    or "" when the name is fine. STRICT ON WRITE ONLY: call this from the endpoints that CREATE a
    folder (create / rename / duplicate). Never wire it into _campaign_path(), which also serves
    select/delete/play — tightening the read path would strand any campaign already on disk under
    a name these rules reject."""
    name = (name or "").strip()
    if not name:
        return "empty"
    if name in (".", ".."):
        return "bad-chars"
    if any(ch in _WIN_FORBIDDEN or ord(ch) < 32 for ch in name):
        return "bad-chars"
    if name.split(".")[0].upper() in _WIN_RESERVED:      # "nul.txt" is reserved too, not just "NUL"
        return "reserved"
    # Windows silently STRIPS a trailing dot or space instead of failing, so the folder would land
    # under a name the caller never asked for and every later lookup by that name would 404. A
    # trailing SPACE can't get here (both the client's trim() and the strip() above remove it, so
    # the name that reaches disk is already the trimmed one) — the dot is the case that survives.
    if name.endswith("."):
        return "trailing-dot"
    if len(name) > CAMPAIGN_NAME_MAX:
        return "too-long"
    return ""

TEST_CAMPAIGN_MARKER = ".test_campaign"

def _is_test_campaign(folder: Path) -> bool:
    """A campaign carrying a .test_campaign marker is a synthetic soak/test fixture. It is hidden from
    the UI picker by default so it doesn't clutter the real-player list — it still loads and plays
    normally, and the soak scripts still address it by exact name through the campaign API. (Folder
    Structure F4: hide-in-place instead of moving the dirs, which would break the name-based API.)"""
    return (folder / H.TEST_CAMPAIGN_MARKER).exists()

def list_campaign_folders(root: Path, active: Path = None, show_test: bool = False) -> list:
    """Campaign dirs for the picker, sorted. Hides .test_campaign fixtures unless show_test is set,
    but never hides the currently-active campaign (so the selected one always shows). A BRANCH
    campaign (`.branch`, BRANCH 11-13) is always hidden: it belongs to its trunk's tab bar on the
    play screen, not to this grid — otherwise every fork would add a card nobody asked for."""
    folders = sorted(f for f in root.iterdir() if f.is_dir())
    if not show_test:
        act = active.resolve() if active else None
        folders = [f for f in folders
                   if not H._is_branch_folder(f)
                   and (not _is_test_campaign(f) or (act is not None and f.resolve() == act))]
    return folders

# ─── Campaign size cache — what keeps the menu instant ───────────────────────
# Summing a campaign's file sizes was BY FAR the most expensive thing /api/campaigns did.
# Snapshots/ stores one full copy of the campaign state PER TURN, so the campaigns here hold
# ~270,000 files / 6.5 GB, and the endpoint walked ALL of it TWICE every time the menu opened
# (once per campaign for size_mb, then again for total_mb): 5.3s warm, 7-22s cold, and getting
# worse with every turn played. Measured: everything else the menu needs costs 2ms for 18 campaigns.
#
# So the walk moved OFF the menu (เจ้านายเคาะ 2026-08-22): a campaign is measured when it is
# OPENED — /api/campaigns/select — and the number is remembered here. The menu only reads it back.
# CLICKLAG 12-19: select no longer waits for the walk (Snapshots hold ~700 files per turn; the
# biggest save here has 65,945 files = 4.3 s cold). select answers at once and a daemon thread
# named "pp-size*" measures the opened campaign. The page may still show the previously remembered
# number for that one open; the walk's number is in the cache for the next read. Requests for the
# same campaign while a walk is running are coalesced into one extra pass (7 rapid clicks → ≤2
# walks). The cache file is guarded by one lock around every read-modify-write (never the walk
# itself); a per-name generation, bumped by forget/rekey, stops a walk that finished after a
# delete/rename from writing that key back.
#
# The store deliberately lives OUTSIDE Database/Campaigns/: this is a derived convenience number,
# and nothing about the menu should be able to write into real campaign data.
CAMPAIGN_SIZE_CACHE = H.BASE / "Database" / "Events" / "campaign_sizes.json"
_CAMPAIGN_SIZE_LOCK = threading.Lock()
_CAMPAIGN_SIZE_JOBS = {}        # name → {"again": bool, "gen": int} while a pp-size thread works
_CAMPAIGN_SIZE_GEN = {}         # name → bumped by forget/rekey: an in-flight walk must not resurrect it

def _measure_campaign_size(folder: Path) -> int:
    """Bytes on disk under one campaign. THE expensive call — never put this on a list endpoint."""
    try:
        return sum(f.stat().st_size for f in folder.rglob("*") if f.is_file())
    except OSError:
        return 0

def _size_cache_read() -> dict:
    c = H.load_json(H.CAMPAIGN_SIZE_CACHE)
    return c if isinstance(c, dict) else {}

def _size_cache_write(cache: dict) -> None:
    # A stale size is cosmetic; never fail a delete/rename/open because the sidecar could not be written.
    try:    H.save_json(H.CAMPAIGN_SIZE_CACHE, cache)
    except Exception: pass

def campaign_size_refresh(folder: Path) -> int:
    """Measure this ONE campaign now and remember it (the synchronous callers: import etc.).
    /api/campaigns/select no longer calls this — it schedules campaign_size_start instead."""
    n = H._measure_campaign_size(folder)
    with _CAMPAIGN_SIZE_LOCK:
        c = _size_cache_read()
        c[folder.name] = n
        _size_cache_write(c)
    return n

def campaign_size_forget(name: str) -> None:
    with _CAMPAIGN_SIZE_LOCK:
        # a walk already running for this name must not write it back after the delete
        _CAMPAIGN_SIZE_GEN[name] = _CAMPAIGN_SIZE_GEN.get(name, 0) + 1
        c = _size_cache_read()
        if c.pop(name, None) is not None:
            _size_cache_write(c)

def campaign_size_rekey(old: str, new: str) -> None:
    """Follow a rename, so a renamed campaign keeps its number instead of falling back to a walk."""
    with _CAMPAIGN_SIZE_LOCK:
        # both names: a walk of the old name must not resurrect it, and one already running for
        # the new name must not overwrite the moved number with its stale result
        _CAMPAIGN_SIZE_GEN[old] = _CAMPAIGN_SIZE_GEN.get(old, 0) + 1
        _CAMPAIGN_SIZE_GEN[new] = _CAMPAIGN_SIZE_GEN.get(new, 0) + 1
        c = _size_cache_read()
        if old in c:
            c[new] = c.pop(old)
            _size_cache_write(c)

def campaign_size_copy(src_name: str, new_name: str) -> None:
    """A duplicate is a byte-for-byte copytree, so it inherits the source's number — no walk needed."""
    with _CAMPAIGN_SIZE_LOCK:
        c = _size_cache_read()
        if src_name in c:
            c[new_name] = c[src_name]
            _size_cache_write(c)

def campaign_size_start(folder: Path) -> None:
    """CLICKLAG 12-19 · measure this campaign in the background after /api/campaigns/select has
    answered. One job per name at a time; more opens while it runs set `again` (and follow any
    forget/rekey generation) and are coalesced into one more pass after the current walk."""
    name = folder.name
    with _CAMPAIGN_SIZE_LOCK:
        gen = _CAMPAIGN_SIZE_GEN.get(name, 0)
        job = _CAMPAIGN_SIZE_JOBS.get(name)
        if job is not None:
            job["again"] = True
            job["gen"] = gen
            return
        _CAMPAIGN_SIZE_JOBS[name] = {"again": False, "gen": gen}
    threading.Thread(target=_campaign_size_worker, args=(folder,),
                     name=f"pp-size:{name}", daemon=True).start()

def _campaign_size_worker(folder: Path) -> None:
    """The pp-size thread. Walk outside the lock; merge the number into the cache under it, only
    if the campaign was not forgotten/rekeyed since this pass started and the folder is still
    there. `again` and the job's removal happen in the same critical section the next select
    takes, so a select lands in this pass or in a fresh job — never in a lost corner."""
    name = folder.name
    try:
        while True:
            with _CAMPAIGN_SIZE_LOCK:
                job = _CAMPAIGN_SIZE_JOBS.get(name)
                gen = job["gen"] if job is not None else _CAMPAIGN_SIZE_GEN.get(name, 0)
            n = H._measure_campaign_size(folder)
            with _CAMPAIGN_SIZE_LOCK:
                job = _CAMPAIGN_SIZE_JOBS.get(name)
                if (job is not None and job["gen"] == gen
                        and _CAMPAIGN_SIZE_GEN.get(name, 0) == gen and folder.is_dir()):
                    c = _size_cache_read()
                    c[name] = n
                    _size_cache_write(c)
                if job is not None and job.get("again"):
                    job["again"] = False
                    continue
                _CAMPAIGN_SIZE_JOBS.pop(name, None)
                return
    except Exception:
        with _CAMPAIGN_SIZE_LOCK:
            _CAMPAIGN_SIZE_JOBS.pop(name, None)

def campaign_size_cached(folder: Path, cache: dict) -> int:
    """The remembered size. `cache` is read once per request and MUTATED on a miss, so the caller
    writes the whole batch back in one go rather than re-reading the sidecar per campaign.
    A miss measures once: it means a campaign never opened since this cache existed (or a fresh
    one, which is empty and therefore free to measure)."""
    n = cache.get(folder.name)
    if isinstance(n, (int, float)) and not isinstance(n, bool):
        return int(n)
    n = H._measure_campaign_size(folder)
    cache[folder.name] = n
    return n

def _campaign_stats(folder: Path, active_db: Path, size_cache: dict = None) -> dict:
    idx  = H.load_json(folder / "Index" / "Turn_Index.json")
    turns = idx.get("current_turn", 0)
    # Remembered, not walked — see CAMPAIGN_SIZE_CACHE. A lone caller that passes no cache still
    # works (it just gets its own one-shot dict); the list endpoint shares one across all campaigns.
    size  = campaign_size_cached(folder, size_cache if size_cache is not None else {})
    cover = H._pp_cover_name(folder)
    cover_ver = 0
    if cover:                                   # mtime → a version the grid appends to the cover URL, so
        try:                                    # replacing the image gives it a NEW url (defeats the
            cover_ver = int((folder / "PP_Page" / cover).stat().st_mtime)  # browser's stale image cache)
        except Exception: cover_ver = 0
    return {
        "name":     folder.name,
        "turns":    turns,
        "size_mb":  round(size / 1024 / 1024, 1),
        "active":   folder.resolve() == active_db.resolve(),
        "has_cover": bool(cover),
        "cover_ver": cover_ver,
        "campaign_type": load_campaign_meta(folder).get("campaign_type", "oc"),
        "engine": load_campaign_meta(folder).get("engine") or "v1",   # UIPASS A11 · the menu names v2's editor "Wingman"
        "world_lock": (folder / H.DURABLE_DIR / "worldlock.json").is_file(),  # SHAREKIT ① · the menu offers "reset to world"
    }

# ─── Campaign meta: the oc|fanfic mode flag (B2) ─────────────────────────────
# A per-campaign identity record kept at the campaign ROOT (outside World/PC/NPCs/Index), so it
# survives reset-play (which only wipes play state). campaign_type splits the two modes across the
# whole system (UI / PC flow / auto-story): "fanfic" campaigns get the Codex spine + Showrunner
# fan-canon; "oc" campaigns are untouched (global Showrunner default stays OFF). Old campaigns with
# no Meta.json read as "oc".
def campaign_meta_path(db: Path) -> Path:
    return db / "Meta.json"

def load_campaign_meta(db: Path) -> dict:
    m = H.load_json(campaign_meta_path(db))
    if not isinstance(m, dict):
        m = {}
    m.setdefault("campaign_type", "oc")
    m.setdefault("source", "")
    m.setdefault("mature", False)      # every campaign that predates 2026-07-29 reads as off
    m.setdefault("narration_lang", "")  # "" = follow the content, which is what every campaign
    # The web-lookup switch. DEFAULT OFF for every campaign, old and new (เจ้านายเคาะ 2026-08-04).
    # It used to be unconditionally on ("Always on" in enqueue_ref_lookup) with no way to turn it
    # off, and in an OC campaign that is not a feature but data corruption: an invented name has no
    # Wikipedia page, so the search returns its nearest *unrelated* hit and the engine files it as
    # source canon. Measured on the 5 played campaigns: 361 entries / 267,009 ch, and in Zombie
    # Apocalypse EVERY character key was wrong — เรนะ วาร์คเนอร์ → Pokémon, ภรรยาของพอล → Paul
    # McCartney, กัส → Fidel Castro — all of it handed to the Narrator inside the canon block under
    # "honour them, do not contradict". Off is therefore the only safe default; a fanfic campaign
    # turns it on from the play screen.
    m.setdefault("reference_lookup", False)
    # The real-calendar switch, off by default for the same reason: most worlds here are invented
    # and a "Day 12" counter is the honest thing to show them. A dated world turns it on from the
    # play screen, exactly like the lookup above.
    m.setdefault("ingame_date", False)
    # Has the AUTHOR ever answered the question above? `ingame_date` alone cannot say: the setdefault
    # on the line before it writes `false` into every Meta.json the moment anything else saves meta
    # (measured 2026-08-23 — ไปไหนดี and its copy both read `false` on disk, both written by this
    # default on 08-16, neither ever clicked). So a false there means "off", never "the author chose
    # off", and the one-shot in run_turn that switches the display on when the fiction dates itself
    # would have overridden a deliberate off exactly the same way it overrides an unanswered one.
    # Only True is meaningful — absent and False both read as "not asked yet", so this default is
    # safe in a way the one above is not.
    m.setdefault("date_display_set", False)
    # Same shape, same reason, for the narration language. narration_lang alone cannot say whether
    # an author ever answered: the setdefault three lines up writes "" into every Meta.json the
    # moment anything else saves meta, so a blank on disk is "never asked" and "the author chose to
    # follow the content" wearing the same face. auto_pin_lang would happily overrule the second one
    # every time a new campaign hit turn 3. Only True is meaningful; absent and False both read as
    # not-asked, which is what every save predating 2026-08-28 is.
    m.setdefault("narration_lang_set", False)
    return m                            # predating 2026-08-01 did and keeps doing until asked

def save_campaign_meta(db: Path, patch: dict) -> dict:
    m = load_campaign_meta(db)
    m.update({k: v for k, v in (patch or {}).items() if v is not None})
    H.save_json(campaign_meta_path(db), m)
    return m

def date_display_earned(cal_before: str, index: dict, cfg: dict, meta: dict) -> bool:
    """Should this turn switch the story from "Day 12" to a real date, on its own?

    Lifted out of run_turn 2026-08-23 so it can be measured at all: the rule sat in the middle of a
    900-line turn that no test can reach without a live model, which is the same blind spot that let
    the outer layer of the spine back-fill ship unwired (see showrunner_finish_test CAL16).

    Four things all have to be true, and the fourth is the new one:
      · cal_before empty — this campaign had never been dated. The TRANSITION is the event, so the
        answer is yes at most once in a campaign's life.
      · the fiction is what dated it (DATE_BY_STORY). An author's own date does not need a nudge —
        setting one already turns the display on.
      · the display is currently off, or there is nothing to turn on.
      · nobody has ANSWERED this question. `ingame_date` alone cannot tell an author's deliberate
        off from load_campaign_meta's default one (it writes False into every Meta.json the moment
        anything saves meta), so an author who turned the display off BEFORE the story ever named a
        year would have had it come back on under them two turns later. date_display_set is the
        record of having been asked; only True counts.

    Saying no here withholds nothing but the display: anchor_story_date records the date either
    way, so the campaign keeps its calendar and can be shown it whenever the author says so."""
    return bool(not cal_before
                and date_source(index) == DATE_BY_STORY
                and not (cfg or {}).get("ingame_date")
                and not (meta or {}).get("date_display_set"))

# Config keys a CAMPAIGN is allowed to set for itself (effective_cfg). Context/recall dials only —
# never transport (url/api_key/model), because a campaign folder is data a save file could carry in.
CAMPAIGN_CFG_KEYS = frozenset({
    "ctx_usage_target_tokens", "history_live_fill", "recall_recency_ratio", "recall",
    "recall_k", "recall_snippet_chars", "recall_rerank", "semantic_recall", "semantic_tags",
    "history_turns", "recall_auditor_chars", "cross_recall_budget_chars", "cross_recall_k",
    "semantic_floor", "rel_delta_cap",
    "history_prose_turns",         # how many turns the model reads as its own raw prose (0 = no limit).
                                   # Per-campaign because it is the self-imitation dial: a fixture can
                                   # A/B it while a real session plays, same reason as narrate_worn_ban.
    "echo_guard",                  # the continuity directive (default on). Per-campaign so it can be
                                   # A/B'd — and so a story that WANTS a held frame can drop it.
    "history_evict_chunk", "canon_refresh_turns",     # prompt-cache shape: window eviction + frozen head
    "ar_warm", "ar_high", "ar_peak", "ar_stir", "ar_decay_per_hour", "refractory_default_min",
    "npc_refractory_default_min",  # the CAST's window, separate from the PC's above (2026-08-16).
                                   # Per-campaign for the same reason mature_force_level is: how
                                   # soon a character's body can go again is taste, and one save's
                                   # answer has no business being every save's.
    "mature_force_level",     # how hard the body may override the player — taste, retunable mid-story
    "narrate_worn_ban",            # feed the narrator its own recycled sentences as a do-not-reuse
                                   # list. Per-campaign for the same reason as the dial below: it is
                                   # a property of this story's voice, and it is what lets an A/B run
                                   # on a fixture while a real session is being played.
    "narrate_frequency_penalty",   # how hard the Narrator is pushed off its own phrasing. Belongs to
                                   # the campaign for the same reason mature_force_level does: it is a
                                   # property of the VOICE this story wants, and it is what lets the
                                   # A/B measure one fixture without touching a live session's config.
    "dash_guard",                  # normalize dash CHAINS in the history copy the Narrator reads.
                                   # DEFAULT ON. Per-campaign so a story that genuinely wants that
                                   # voice can keep it, and so the A/B can run on a fixture while a
                                   # real session is being played — same reason as the dial above.
    "repeat_guard",                # de-duplicate a CLOSING paragraph the history reprints turn
                                   # after turn (see dedupe_repeated_closers). DEFAULT ON, and
                                   # per-campaign on exactly the argument dash_guard makes: off is
                                   # a true and silent revert, and it lets an A/B run on a fixture
                                   # while a real session is being played.
    "wingman_world_full",          # send the Wingman tabs the whole worldbook instead of the shared
                                   # 2500-char block. DEFAULT ON — measured 0/18 → 17/18 correct on
                                   # facts outside the old cap. Whitelisted per-campaign so a single
                                   # story can be put back on the old block without touching the
                                   # install (and so an A/B can run on a fixture while a real session
                                   # is being played). Read live: no restart to flip.
    "narrate_vox",                 # the voice layer: which rung of held→slipping→breaking a meter
                                   # sits on, plus what is in the way of the voice and what the
                                   # scene is happening on. DEFAULT ON, and gated by the mature
                                   # switch above it (เจ้านาย: "ตามปุ่มเนื้อหาผู้ใหญ่"). Per-campaign
                                   # and read live for one reason: it is what lets an A/B run on a
                                   # forked fixture while a real session is being played.
    "intimacy_acts",               # count what a pair has physically done, per body part, and feed
                                   # FIRST_TIME / DONE_BEFORE back to the Narrator. DEFAULT ON.
                                   # Per-campaign because it is a property of THIS story (a campaign
                                   # with no intimate content never writes a key either way), and so
                                   # the ledger can be switched off for one save without touching
                                   # the install. Read live: no restart to flip.
})

def effective_cfg(cfg: dict, db: Path) -> dict:
    """Per-campaign overrides on top of the global config (B2). A fanfic campaign runs the Showrunner
    fan-canon layer whether or not the global toggle is on; an OC campaign is left exactly as-is (the
    global default stays OFF). Returns cfg unchanged for OC, or a shallow copy with showrunner_enabled
    forced True for fanfic — so every downstream gate (should_run / enqueue / director_note_block) flips
    together from this one call at the top of the request.

    A campaign may also carry its OWN `cfg_overrides` in its meta, merged here but limited to
    CAMPAIGN_CFG_KEYS. That whitelist is the whole point: a campaign folder is data, so it must
    never be able to redirect a model URL or swap an api key — only turn the context/recall dials
    for itself. First use is the crossover harness, which squeezes ONE campaign's budget until
    recall becomes load-bearing while the real campaigns keep playing untouched."""
    try:
        meta = load_campaign_meta(db)
        if meta.get("campaign_type") == "fanfic" and not (cfg or {}).get("showrunner_enabled"):
            cfg = {**cfg, "showrunner_enabled": True}
        # …and an ORIGINAL campaign can now switch it on for itself. Until this line the only way in
        # was campaign_type=="fanfic", and every campaign on this install is "oc" — which is why the
        # Showrunner had never once run in its life. Same injection shape as `mature` below: absent
        # key = off, and an untouched campaign gets its cfg back by identity, not merely equality.
        if bool(meta.get("showrunner", False)) and not (cfg or {}).get("showrunner_enabled"):
            cfg = {**cfg, "showrunner_enabled": True}
        # The mature switch lives in the campaign's own meta (a story either is that kind of story
        # or it is not) but every downstream gate reads cfg — so it is injected here, once, exactly
        # like showrunner_enabled above. Absent meta key = off, which is what every pre-2026-07-29
        # campaign has. Copy ONLY when the answer actually differs, so the documented "an ordinary
        # campaign gets its cfg back untouched" contract (identity, not just equality) still holds.
        _mat = bool(meta.get("mature", False))
        if _mat != bool((cfg or {}).get("mature", False)):
            cfg = {**cfg, "mature": _mat}
        # The consistency check, same injection shape and for the same reason — the one line that
        # runs it reads cfg["narrator_audit"], and until 2026-08-21 nothing on this install could put
        # a value there. It stays a PER-CAMPAIGN choice rather than a global one because it is paid
        # for per turn (~2,500 tokens, ~1.6s measured): a long campaign with real laws and inventory
        # can be worth it while a two-hander in one room is not.
        _aud = bool(meta.get("narrator_audit", False))
        if _aud != bool((cfg or {}).get("narrator_audit", False)):
            cfg = {**cfg, "narrator_audit": _aud}
        # Which language the story is TOLD in belongs to the story, not to the machine — two campaigns
        # on one install can want different ones. Injected here for the same reason as mature above:
        # every downstream reader already asks cfg, so one line at the top of the request flips them
        # all. Empty (the default) leaves cfg untouched, so a campaign that never chose is byte-for-byte
        # the pre-2026-08-01 request it always was.
        # 🩸🩸 2026-09-03 (voxlane): "ว่าง = ไม่แตะ cfg" เป็นจริงเฉพาะตอนที่ `Config/Settings.json`
        #    *ไม่มี* คีย์นี้ — ซึ่งไม่จริงอีกแล้ว. วันนี้ค่าติดตั้งทั้งเครื่องเป็น `"English"` ⇒
        #    แคมเปญที่ยังไม่ปัก **11 ใบ รวมสามใบหลักที่เล่นเป็นไทยมา 200+ เทิร์น** resolve เป็น
        #    English และเครื่องสั่งผู้เล่าให้เขียนอังกฤษมาทุกเทิร์น. ที่ยังเป็นไทยอยู่ได้คือแรงเฉื่อย
        #    ของประวัติล้วน ๆ — และแรงเฉื่อยแพ้ข้อมูลเสมอ (วัดไว้แล้ว 08-28: ก้อน 2,900 ตัวอักษร
        #    ท้ายพรอมต์พลิกไทย→อังกฤษ 5/5). พอ voxlane เพิ่มบล็อกท้ายอีกก้อน มันพลิกจริงที่เทิร์น 209
        #    บน fork: ไทย 100% ติดกัน 200 เทิร์น → 5% ทันที
        # ⇒ ภาษาของเรื่องเป็นสมบัติของ *เรื่อง* ไม่ใช่ของเครื่อง: แคมเปญที่ยังไม่เลือกต้องได้ ""
        #   (= เดินตามเนื้อเรื่อง ซึ่งเป็นพฤติกรรมที่คอมเมนต์เดิมตั้งใจไว้) ไม่ใช่มรดกจากค่าติดตั้ง
        # 🔙 ทางถอย: ลบ else ทิ้งบรรทัดเดียว แล้วกลับไปสืบทอดค่าเครื่องเหมือนเดิม
        _lang = str(meta.get("narration_lang") or "").strip()
        if _lang and _lang != str((cfg or {}).get("narration_lang") or ""):
            cfg = {**cfg, "narration_lang": _lang}
        elif not _lang and str((cfg or {}).get("narration_lang") or "").strip():
            cfg = {**cfg, "narration_lang": ""}
        # Whether this campaign may look its entities up on the web. Injected here for the same
        # reason as mature above: both gates (the background fetcher AND the prompt block) already
        # read cfg, so one line at the top of the request flips them together and there is no way
        # for the two halves to disagree. A story either is set inside someone else's universe or
        # it is not — that is a property of the campaign, not of the install.
        _ref = bool(meta.get("reference_lookup", False))
        if _ref != bool((cfg or {}).get("reference_lookup", False)):
            cfg = {**cfg, "reference_lookup": _ref}
        # Whether this story runs on a real calendar. Same shape as the three above, and the same
        # reason: a 1905 Siam campaign wants dates while a nameless-future one wants "Day 12", and
        # that is a fact about the story, not about the install. It matters more than it looks —
        # with the global default off, apply_pacing never called clock_anchor at all, so an
        # explicit_date the Auditor DID send was dropped every time (measured: 3 of 3 on
        # Rattanakosin Empire) and the tracker handed the Narrator "Day 3" for a dated world.
        # A model with no date to read has to reinvent one every turn, which is the drift itself.
        _idate = bool(meta.get("ingame_date", False))
        if _idate != bool((cfg or {}).get("ingame_date", False)):
            cfg = {**cfg, "ingame_date": _idate}
        over = {k: v for k, v in (meta.get("cfg_overrides") or {}).items() if k in CAMPAIGN_CFG_KEYS}
        if over:
            cfg = {**cfg, **over}
    except Exception as _e:
        _swallow("effective_cfg", _e)
    return cfg

# The blank PC layer a fresh campaign starts with — reused by "Reset Main Character" to empty the PC.
PC_INIT_LAYERS = {
    # `injuries` was dropped 2026-08-22: written in two places, read in none. status_effects is the
    # real wound ledger — the one STATUS_DRAIN bites and §6.6's pain figure will be computed from.
    "PC/01_Physical.json":  {"hp":100,"stamina":100,"status_effects":[],"posture":"standing",
                             **H.NEED_INIT, "need_clock": None,
                             "outfit":dict(H.OUTFIT_INIT),"outfit_desc":"","grooming":"","removed_at":"",
                             "position_with":[]},
    "PC/02_Mental.json":    {"mental_state":100,"stress_triggers":[],"known_facts":[]},
    "PC/03_Inventory.json": {"items":[],"equipped":{},"currency":0},
    "PC/04_Intimate.json":  dict(H.INTIMATE_INIT),
}

def _init_campaign(path: Path, campaign_type: str = "oc", source: str = ""):
    campaign_type = campaign_type if campaign_type in ("oc", "fanfic") else "oc"
    defaults = {
        "Meta.json": {"campaign_type": campaign_type, "source": (source or "").strip(),
                      "created": datetime.now().isoformat(timespec="seconds")},
        "World/01_Geography.json":   {"current_location":{"id":"start","name":"","description":"","connected_to":[]},"known_locations":[]},
        "World/02_Politics.json":    {"factions":[],"active_conflicts":[],"pc_reputation":{}},
        "World/03_Economy.json":     {"economic_state":"stable","trade_goods":[],"market_notes":""},
        "World/04_Magic_Tech.json":  {"tech_level":"","available_tech":[],"magic_rules":[]},
        "World/05_History.json":     {"world_name":"","era":"","backstory":"","major_past_events":[]},
        "World/06_Active_Laws.json": {"laws":[]},
        "World/00_Worldbook.json":   {"entries":[]},
        **PC_INIT_LAYERS,
        "Events/World_Chronicles.json": {"major_events":[]},
        "Index/Turn_Index.json":     {"current_turn":0,"current_date":"","history":[],"schema_version":H.SCHEMA_VERSION},
    }
    for rel, data in defaults.items():
        fp = path / rel
        fp.parent.mkdir(parents=True, exist_ok=True)
        if not fp.exists():
            with open(fp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
