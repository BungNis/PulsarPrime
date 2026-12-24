"""Narration language, campaign translation

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from flask import jsonify
from flask import request
from pathlib import Path
import json
import re
import threading
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
# ─── Campaign language: the narration directive + a one-shot canon translation ───────────────
# Two things that look like one and are not:
#   · narration_lang — the language the Narrator WRITES in. A directive; retunable any turn.
#   · translate      — the language the campaign's stored canon IS IN. A one-way data rewrite.
#
# Why both exist (เจ้านายเจอ 2026-08-01): a campaign duplicated to be "the English one" had its
# author-facing page translated by hand while every worldbook entry, cast profile and PC sheet
# stayed Thai. The engine ships that canon into the prompt EVERY turn — ~52k characters of it —
# against one soft line in the Core prompt ("Respond in player's language"). The model read the
# evidence in front of it and wrote Thai, correctly. So: setting the directive alone leaves every
# noun Thai; translating alone leaves the model guessing. Neither half is sufficient on its own.

TRANSLATE_LANGS = ("Thai", "English")

# ════════════════════════════════════════════════════════════════════════════
#  §28 · LANGUAGE & CANON TRANSLATION
#       ภาษาเล่าเรื่องต่อแคมเปญ + ปุ่มแปลแคนนอนทั้งเล่ม
# ════════════════════════════════════════════════════════════════════════════
def narration_lang(cfg: dict) -> str:
    """The language the Narrator is pinned to, or "" meaning 'follow the content' — the pre-2026-08-01
    behaviour, which is what every campaign keeps until its author picks one."""
    v = str((cfg or {}).get("narration_lang") or "").strip()
    return v if v in TRANSLATE_LANGS else ""

# ─── Auto-pin: the language the campaign is actually being PLAYED in ───────────────────────────
# เจ้านายสั่ง 2026-08-28: "ถ้าในโหมดเล่นมีการใช้ภาษาไทยให้ปักไทยอัตโนมัติ ถ้าใช้อังกฤษให้ปักอังกฤษอัตโนมัติ
# เอาไว้สำหรับคนลืมตั้ง ถ้าไม่ชอบเดี๋ยวผู้เล่นไปตั้งเอง".
#
# An unpinned campaign is not a neutral one. With narration_lang empty there is NO [LANGUAGE] block
# in the Narrator call at all (b_lang in narrate() is None), so the language is settled by momentum
# alone — and momentum loses to data. Measured 2026-08-28 on `ไปๆ`: dropping the ~2,900-char
# character card into final_user flipped a seven-turn Thai ancestor to English 5/5. The pin is the
# thing that holds, so the campaign whose author never opened the setting is the one that needs it.
#
# 🔑 The vote is cast on what the PLAYER TYPED, never on what the Narrator wrote. The Narrator's
# language is the symptom being fixed: on the very turn a big block flips it to English, pinning
# from its output would write that flip into Meta.json permanently and call it the author's intent.
# (Measured across the 13 played saves the two agree on 1,131/1,131 turns — the rule is for the turn
# they don't.)
LANG_PIN_TURNS = 3          # เจ้านายเคาะ 2026-08-28: three turns have to agree before the machine commits

_PLAYER_TXT_RE = re.compile(r"\[PLAYER\]\n(.*?)\n\n\[NARRATOR\]", re.S)

def _lang_pin_inputs(db: Path, turn: int, want: int) -> list:
    """The player's own first `want` non-empty inputs, read back out of the permanent per-turn .txt.

    Read from disk rather than carried in memory because a regenerated turn OVERWRITES its file: the
    vote is then cast on the text that actually stands, not on a draft that was replaced. Turn 0 is
    the opening scene, which log_turn records with an empty player input — it is skipped here, which
    is why the window below is turns 1-3 and not 0-2."""
    out = []
    for t in range(0, turn + 1):
        f = db / "Events" / "Eternal_Logs" / "txt" / f"T{t}.txt"
        if not f.exists():
            continue
        m = _PLAYER_TXT_RE.search(f.read_text(encoding="utf-8", errors="replace"))
        s = (m.group(1) if m else "").strip()
        if s:
            out.append(s)
        if len(out) >= want:
            break
    return out

def _has_foreign_script(s: str) -> bool:
    """Is there a letter here that is neither Thai nor Latin?

    _dominant_lang cannot answer for a third alphabet — it asks "is there Latin", not "is this
    English" — so a single English proper noun inside Chinese prose comes back 'English' (verified
    2026-08-28: "他走进了控制室 (Edgeward Station)，看着窗外。" → 'English'). A wrong pin is worse than no
    pin, so any third script makes the machine stay quiet and leave the question to the author. Not
    hypothetical: this engine has already narrated 88 turns of a campaign in Chinese (campaign_language)."""
    return any(c.isalpha() and not ("฀" <= c <= "๿") and not ("a" <= c.lower() <= "z") for c in s)

def auto_pin_lang(db: Path, turn: int) -> str:
    """Pin narration_lang from the language this campaign is being played in, for the author who
    never opened the setting. Returns the language it just pinned, or "" when it did nothing.

    Fires at most once in a campaign's life and only inside the opening window — turns 1..N, where
    turn 0 is the opening scene nobody typed. A campaign already past that window is left alone
    (เจ้านายเคาะ 2026-08-28: the seven played-but-unpinned saves keep their own state; this is for the
    next campaign someone starts, not a back-fill). That bound is also what keeps it off the hot
    path — past turn N it costs one dict lookup and reads nothing.

    Four ways it declines, all of them silent, because silence costs the author nothing but a
    setting they already did not have:
      · the author has ANSWERED — a pinned language, or narration_lang_set recording a deliberate
        "follow the content". The second half is the entire reason that flag exists (see
        load_campaign_meta): without it, choosing "follow the content" on the campaign page would be
        overruled by this function two turns later, which is the setdefault trap that cal_gate hit.
      · fewer than N turns of the player's own words exist yet.
      · a third alphabet is anywhere in the sample (see _has_foreign_script).
      · the turns disagree, or the verdict is not one of the two languages the engine can pin.
        Measured on real saves: the shortest of any campaign's first three inputs was 17 characters
        and all 13 campaigns voted unanimously, so no minimum-length rule is needed to make this
        work — and a genuine disagreement SHOULD block the pin rather than be broken by a tiebreak."""
    meta = H.load_campaign_meta(db)
    if narration_lang(meta) or meta.get("narration_lang_set"):
        return ""
    if turn > LANG_PIN_TURNS:
        return ""
    got = H._lang_pin_inputs(db, turn, LANG_PIN_TURNS)
    if len(got) < LANG_PIN_TURNS:
        return ""
    if _has_foreign_script("\n".join(got)):
        return ""
    votes = {H._dominant_lang(s) for s in got}
    if len(votes) != 1:
        return ""
    lang = votes.pop()
    if lang not in TRANSLATE_LANGS:
        return ""
    # narration_lang only — deliberately NOT narration_lang_set. This is the machine's guess, and
    # leaving the flag alone keeps "the author has answered" meaning exactly that.
    H.save_campaign_meta(db, {"narration_lang": lang})
    return lang

# ─── Second feeder: the Wingman ───────────────────────────────────────────────────────────────
# เจ้านายสั่ง 2026-09-03: "ถ้าเราคุยกับวิงแมนเป็นภาษาไทย ไม่ว่าจะโหมดไหน ระบบจับภาษาได้ ให้ปรับเป็น
# ภาษานั้นโดยอัตโนมัติ ถ้าอยากเปลี่ยนแค่ไปปรับหน้าแคมเปญเอา จะได้ไม่ลืมบ่อย".
#
# auto_pin_lang above has exactly one feeder — log_turn, in Play, inside turns 1..3. But the normal
# order of work in this project is Wingman FIRST (build the world, the cast and the PC), THEN press
# play. So the author walks past a screen where the engine is already holding dozens of lines in
# their own hand, and nobody picks them up: measured 2026-09-03, 749 author messages across 22 saves,
# 746 Thai — while nine campaigns still carry no pin at all. Mechanism complete, no feeder: the tenth
# time this project has hit that shape.
#
# Same vote, same guards, same silence as the Play feeder — deliberately not one guard more. A plan
# is walked by the same rules whoever is watching (offscene-plan), and a lane that grows its own
# private guard is how "which screen was it typed on" quietly becomes a variable.
#
# Two things the Play feeder's reasoning does NOT carry over, both measured on real saves:
#   · The Play code notes that no minimum-length rule is needed — true of play inputs, whose shortest
#     first-three was 17 characters. Wingman messages run much shorter (`โลกปกติ`, 7). What replaces
#     it is the unanimity rule, already there: "ok" three times running is what it would now take.
#   · One real message votes English while its author is writing Thai — a Thai instruction with a
#     2,478-character English passage pasted under it (Modern Fantasy-EN/character#1), which
#     _dominant_lang scores on letter counts and calls English. Pasted source material is not the
#     author's voice. Unanimity across three is what keeps that single line from deciding a campaign.
def _build_lang_inputs(db: Path, want: int) -> list:
    """The author's most recent `want` Wingman messages, newest last, across ALL build modes.

    Only entries carrying `ts` are eligible, and that is the whole no-back-fill rule (เจ้านายเคาะ
    2026-09-03): every message written before this feature shipped lacks the key, so the eight saves
    that are unpinned today keep their state until their author types into the Wingman again. It
    costs no baseline counter and no migration — see append_build_turn.

    Modes are pooled rather than judged one at a time because เจ้านาย asked for "ไม่ว่าโหมดไหน", and
    because building one campaign genuinely spreads across all four tabs: of the 22 saves with build
    history, every single one used at least two."""
    rows = []
    for mode in H.BUILD_MODES:
        for t in H.load_build_history(db, mode).get("turns", []):
            if not isinstance(t, dict) or "ts" not in t:
                continue
            s = str(t.get("author") or "").strip()
            if s:
                rows.append((t.get("ts") or 0, s))
    rows.sort(key=lambda r: r[0])
    return [s for _ts, s in rows[-want:]]

def auto_pin_lang_build(db: Path) -> str:
    """Pin narration_lang from the language the author is talking to the Wingman in. Returns the
    language it just pinned, or "" when it did nothing.

    Declines exactly where auto_pin_lang declines — an answered campaign, too few messages, a third
    alphabet, a split vote — and for the same reasons; read that docstring for the why of each.
    There is no turn window here because there are no turns: the Wingman is author-paced and its
    calls are rare, so the bound that keeps the Play feeder off the hot path has nothing to do."""
    meta = H.load_campaign_meta(db)
    if narration_lang(meta) or meta.get("narration_lang_set"):
        return ""
    got = _build_lang_inputs(db, LANG_PIN_TURNS)
    if len(got) < LANG_PIN_TURNS:
        return ""
    if _has_foreign_script("\n".join(got)):
        return ""
    votes = {H._dominant_lang(s) for s in got}
    if len(votes) != 1:
        return ""
    lang = votes.pop()
    if lang not in TRANSLATE_LANGS:
        return ""
    # narration_lang only — never narration_lang_set. The distinction is load-bearing here and this
    # project has the counter-example on disk: `Modern Fantasy-EN` and `Space science fiction-EN`
    # are written to in Thai (61/62 and 51/51 author messages) and narrate in English on purpose.
    # The language of the conversation ABOUT a story is not always the language OF it, so this stays
    # a guess that any answer on the campaign page overrules — and that the author is told about.
    H.save_campaign_meta(db, {"narration_lang": lang})
    return lang

# Keys whose value is an identifier, a matched enum or a signature — never prose. Translating one
# silently breaks a cross-reference (relationships[].to holds an npc_id), invalidates a checksum, or
# makes a comparison stop matching (`status == "scheduled"` drives the whole event clock).
#
# `shade` is NOT on this list even though it looks like a sibling of `status`, and the difference is
# the whole rule: nothing compares shade, and _compose_bio renders it straight into the bio the Play
# Narrator reads. Real saves have Thai in it ("ดี","ชั่ว") because the model writes it freely — so
# skipping it would park Thai inside an otherwise English prompt. A legitimate ASCII enum value
# ("grey") is never selected anyway, because _needs_translation only picks strings in the wrong
# language. The list is for values that must MATCH something, not for values that merely look enum-ish.
TRANSLATE_SKIP_KEYS = frozenset({
    "id", "npc_id", "slug", "chk", "source", "to", "topic", "status", "build_status",
    "turn", "last_built_turn", "name_known", "will_cross", "schema_version",
})

# NOT to be confused with _THAI_RE above (`[฀-๿]+`), which the Thai trigram tokenizer calls with
# .findall() to get whole RUNS of Thai. This one matches a single character because all it ever
# answers is "is there any Thai in here at all".
_THAI_CHAR_RE = re.compile(r"[฀-๿]")

def _needs_translation(s: str, target: str) -> bool:
    """Whether one stored string still has to be converted. The two directions are deliberately NOT
    symmetric: going TO English, any Thai character left anywhere is a leak the player will see, so
    the test is 'contains Thai at all'. Going TO Thai, English words inside Thai prose are normal
    (isekai, FTL), so the whole string is weighed instead of tripping on a single loanword."""
    if not (s or "").strip():
        return False
    if target == "English":
        return bool(_THAI_CHAR_RE.search(s))
    return H._dominant_lang(s) == "English"

def _walk_translatable(obj, target: str, path=(), out=None):
    """Every string in a canon structure that still needs converting, with its exact location.
    Judged per string, so a value already in the target language costs nothing and is left byte-identical."""
    if out is None:
        out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in TRANSLATE_SKIP_KEYS:
                continue
            _walk_translatable(v, target, path + (k,), out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _walk_translatable(v, target, path + (i,), out)
    elif isinstance(obj, str) and _needs_translation(obj, target):
        out.append((path, obj))
    return out

def _set_by_path(obj, path, value):
    for k in path[:-1]:
        obj = obj[k]
    obj[path[-1]] = value

def _canon_files(db: Path) -> list:
    """The canon the engine actually SHIPS to the model every turn — worldbook, world layers, cast
    profiles, PC sheets — plus the Play_Baseline mirror of the same.

    Play_Baseline is in the list on purpose: it is what "Reset play" restores from. Translate only
    the live copy and the campaign works until the day the author resets, at which point the Thai
    canon walks back in and silently undoes the whole job.

    Deliberately NOT in the list: Build/ (the Wingman transcripts). Those record a conversation that
    actually took place; rewriting them would forge what was said, and the engine never sends them
    to the Narrator anyway."""
    out = []
    for root in (db, db / "Play_Baseline"):
        for sub, pat in (("World", "*.json"), ("NPCs", "*/Profile.json"), ("PC", "*.json")):
            out.extend(sorted((root / sub).glob(pat)))
    return [p for p in out if p.is_file()]

TRANSLATE_BATCH_CHARS = 5000     # per request; small enough that one bad batch is cheap to retry
TRANSLATE_MAX_CHARS   = 400000   # refuse absurd jobs rather than burn a bill discovering the ceiling

def _resign_canon(db_root: Path, data_by_file: dict) -> None:
    """Re-sign every [Chk:] whose payload we just rewrote. compute_chk covers the TEXT (worldbook) and
    the name + core block (cast), so a translated entry whose signature was left alone reads as
    tampered forever after — verify_chk cannot tell a translation from an edit made behind the
    author's back, and it is not supposed to be able to."""
    for path, data in data_by_file.items():
        if path.name == "00_Worldbook.json" and isinstance(data.get("entries"), list):
            for e in data["entries"]:
                if isinstance(e, dict) and e.get("id"):
                    e["chk"] = H.compute_chk(f"{e.get('id')}|{e.get('text','')}|{e.get('source','')}|{e.get('turn',0)}")
        elif path.name == "Profile.json" and isinstance(data, dict) and data.get("npc_id"):
            core = data.get("core") or {}
            data["chk"] = H.compute_chk(f"{data['npc_id']}|{data.get('name','')}|{data.get('source','')}|"
                                      f"{data.get('last_built_turn',0)}|"
                                      + json.dumps(core, ensure_ascii=False, sort_keys=True))

def _translate_name_seeds(db: Path) -> tuple:
    """(names, known) for the glossary pass. `known` is the free half: the engine already stores every
    NPC under an ASCII id (`gus`, `elara-wainwright`) that IS the English spelling of the name, so the
    cast never has to be guessed at. `names` is everything we want a ruling on."""
    names, known = [], []
    for f in sorted((db / "NPCs").glob("*/Profile.json")):
        prof = H.load_json(f)
        if not isinstance(prof, dict):
            continue
        nm  = str(prof.get("name") or "").strip()
        nid = str(prof.get("npc_id") or f.parent.name).strip()
        if nm:
            names.append(nm)
            if nid and not _THAI_CHAR_RE.search(nid):
                known.append({"src": nm, "dst": nid.replace("-", " ").title()})
    pc = H.load_json(db / "PC" / "02_Mental.json")
    pcn = str(((pc or {}).get("profile") or {}).get("name") or "").strip() if isinstance(pc, dict) else ""
    if pcn:
        names.append(pcn)
    return names, known

def _translate_build_glossary(db: Path, target: str, strings: list, sec: dict, cfg: dict) -> dict:
    """src→dst for every proper name, decided ONCE before any prose is touched.

    This pass is the difference between a readable campaign and a broken one. Translated batch by
    batch with no shared table, the same ship comes back "Star Eagle" in the worldbook, "Astral
    Eagle" in the captain's bio and "Star-Eagle" in a relationship note — three vessels where the
    author wrote one, and no amount of re-running fixes it. Seeded from the ids the engine already
    holds and from the author's own English opening, so the spellings match what is already written."""
    names, known = _translate_name_seeds(db)
    scan = "\n".join(strings[:400])[:12000]
    out = H._codex_chat(read_prompt(H.PROMPTS / "Translate" / "Glossary.txt"),
                      {"target_lang": target, "names": names, "known": known,
                       "reference_text": H._opening_text(db)[:4000], "scan_text": scan},
                      sec, cfg, "translate.glossary", timeout=90, retries=1)
    gl = {}
    for t in ((out or {}).get("terms") or []):
        if isinstance(t, dict):
            s, d = str(t.get("src") or "").strip(), str(t.get("dst") or "").strip()
            if s and d and s != d:
                gl[s] = d
    for k in known:                                   # the engine's own ids outrank the model's taste
        gl[k["src"]] = k["dst"]
    return gl

def _translate_strings(strings: list, target: str, glossary: dict, sec: dict, cfg: dict, on_batch=None) -> dict:
    """src→translated for every unique string. Raises on any batch the model will not return whole —
    a half-translated canon is worse than an untranslated one, so the caller aborts rather than saves."""
    done, batch, size = {}, [], 0
    gl_list = [{"src": k, "dst": v} for k, v in glossary.items()]

    def flush(items):
        if not items:
            return
        payload = [{"i": i, "t": s} for i, s in enumerate(items)]
        out = H._codex_chat(read_prompt(H.PROMPTS / "Translate" / "Text.txt"),
                          {"target_lang": target, "glossary": gl_list, "items": payload},
                          sec, cfg, "translate.text", timeout=180, retries=1)
        got = {}
        for r in ((out or {}).get("r") or []):
            if isinstance(r, dict) and isinstance(r.get("t"), str):
                try:    got[int(r.get("i"))] = r["t"]
                except (TypeError, ValueError): continue
        missing = [i for i in range(len(items)) if not (got.get(i) or "").strip()]
        if missing:
            raise RuntimeError(f"model returned {len(items) - len(missing)}/{len(items)} strings")
        for i, s in enumerate(items):
            done[s] = got[i]
        if on_batch:
            on_batch()

    for s in strings:
        if size + len(s) > TRANSLATE_BATCH_CHARS and batch:
            flush(batch); batch, size = [], 0
        batch.append(s); size += len(s)
    flush(batch)
    return done

_TRANSLATE_JOBS = {}                  # campaign folder name → status dict (one live job per campaign)
_TRANSLATE_LOCK = threading.Lock()

def _translate_plan(db: Path, target: str) -> tuple:
    """(files→parsed data, unique strings, occurrence list). Read-only: nothing is written until the
    whole job has succeeded in memory."""
    data_by_file, occurrences, uniq = {}, [], []
    seen = set()
    for f in _canon_files(db):
        d = H.load_json(f)
        if not isinstance(d, (dict, list)):
            continue
        data_by_file[f] = d
        for path, s in _walk_translatable(d, target):
            occurrences.append((f, path, s))
            if s not in seen:
                seen.add(s); uniq.append(s)
    return data_by_file, uniq, occurrences

def _translate_run(name: str, db: Path, target: str, cfg: dict, sec: dict) -> None:
    """The job itself. Order matters and is the whole safety story: plan → glossary → translate ALL
    of it in memory → back up → write. Nothing on disk is touched until every batch has come back,
    so a model failure or a dropped connection leaves the campaign exactly as it was rather than
    half-converted with no way to tell which half."""
    st = _TRANSLATE_JOBS[name]
    try:
        data_by_file, uniq, occurrences = _translate_plan(db, target)
        total_chars = sum(len(s) for s in uniq)
        if total_chars > TRANSLATE_MAX_CHARS:
            raise RuntimeError(f"canon too large ({total_chars} chars > {TRANSLATE_MAX_CHARS})")
        st["strings"] = len(uniq)
        st["total"]   = max(1, (total_chars // TRANSLATE_BATCH_CHARS) + 2)   # +1 glossary, +1 write
        if not uniq:
            st.update(state="done", done=st["total"], note="nothing to translate")
            _translate_finish(db, target)
            return

        glossary = _translate_build_glossary(db, target, uniq, sec, cfg)
        st["done"] = 1
        st["glossary"] = len(glossary)

        def _tick():
            st["done"] = min(st["done"] + 1, st["total"] - 1)
        mapping = _translate_strings(uniq, target, glossary, sec, cfg, on_batch=_tick)

        for f, path, s in occurrences:
            if s in mapping:
                _set_by_path(data_by_file[f], path, mapping[s])
        _resign_canon(db, data_by_file)

        st["backup"] = str(_translate_backup(db))     # refuse to write without a copy on disk first
        for f, d in data_by_file.items():
            H.save_json(f, d)
        _translate_finish(db, target)
        st.update(state="done", done=st["total"])
    except Exception as e:
        _swallow("translate.run", e)
        st.update(state="error", error=str(e))

def _translate_backup(db: Path) -> Path:
    """Copy the canon BEFORE it is rewritten. Every reset button in this app destroys without a copy
    (ค้าง_2, still open) — this one is not going to join them. Canon only: the Build/ transcripts and
    the snapshot tree are untouched by the job, so copying them would just cost gigabytes."""
    import shutil
    dest = H.BASE / "Backups" / f"{db.name}.bak-{datetime.now():%Y%m%d-%H%M%S}-translate"
    dest.mkdir(parents=True, exist_ok=True)
    for f in _canon_files(db):
        rel = f.relative_to(db)
        (dest / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dest / rel)
    return dest

def _translate_finish(db: Path, target: str) -> None:
    """Pin the narration directive to what the canon now IS. Doing this here rather than leaving it
    to the author is the point of the feature: the two settings disagreeing is the bug we started from."""
    H.save_campaign_meta(db, {"narration_lang": target})

@H.app.route("/api/campaigns/language")
def api_campaign_language():
    """What language this campaign narrates in, what language its canon is actually written in, and
    whether a translation is running. The two languages are reported separately on purpose — the UI
    has to be able to say "you asked for English but the world is still Thai"."""
    db   = H.get_db(H.load_cfg())
    meta = H.load_campaign_meta(db)
    wb   = H.load_worldbook(db)
    sample = " ".join(str(e.get("text") or "") for e in (wb.get("entries") or [])[:80])
    turns  = int((H.load_json(db / "Index" / "Turn_Index.json") or {}).get("current_turn", 0) or 0)
    with _TRANSLATE_LOCK:
        job = dict(_TRANSLATE_JOBS.get(db.name) or {})
    return jsonify({"ok": True, "lang": narration_lang({"narration_lang": meta.get("narration_lang")}),
                    "langs": list(TRANSLATE_LANGS), "canon_lang": H._dominant_lang(sample),
                    "turns": turns, "job": job})

@H.app.route("/api/campaigns/language", methods=["POST"])
@H.author_endpoint("meta.language")
def api_campaign_language_save():
    """Set the narration directive alone (no data is touched). "" = follow the content, the default."""
    b  = request.get_json(force=True, silent=True) or {}
    lv = str(b.get("lang") or "").strip()
    if lv and lv not in TRANSLATE_LANGS:
        return jsonify({"ok": False, "error": f"bad lang (want one of {list(TRANSLATE_LANGS)} or empty)"}), 400
    db = H.get_db(H.load_cfg())
    # narration_lang_set records that the question was ASKED AND ANSWERED — including the answer
    # "follow the content", which writes the same empty string a never-touched campaign carries.
    # Without it auto_pin_lang would overrule that choice on the campaign's next turn.
    H.save_campaign_meta(db, {"narration_lang": lv, "narration_lang_set": True})
    return jsonify({"ok": True, "lang": lv})

@H.app.route("/api/campaigns/translate", methods=["POST"])
@H.author_endpoint("canon.translate")
def api_campaign_translate():
    """Start the one-shot canon translation for THIS campaign. Returns immediately; poll
    /api/campaigns/language for progress. Runs in a thread because a full canon is minutes of model
    time and a browser that gives up mid-request must not be able to abandon a half-done rewrite."""
    b      = request.get_json(force=True, silent=True) or {}
    target = str(b.get("lang") or "").strip()
    if target not in TRANSLATE_LANGS:
        return jsonify({"ok": False, "error": f"bad lang (want one of {list(TRANSLATE_LANGS)})"}), 400
    db  = H.get_db(H.load_cfg())
    cfg = H.effective_cfg(H.load_cfg(), db)
    _, sec = H.get_model_info(cfg)
    if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key")).startswith("YOUR_"):
        return jsonify({"ok": False, "error": "secondary model is not configured"}), 400
    with _TRANSLATE_LOCK:
        cur = _TRANSLATE_JOBS.get(db.name)
        if cur and cur.get("state") == "running":
            return jsonify({"ok": False, "error": "a translation is already running"}), 409
        _TRANSLATE_JOBS[db.name] = {"state": "running", "lang": target, "done": 0, "total": 1,
                                    "strings": 0, "error": "", "backup": ""}
    threading.Thread(target=H.timing_carry(_translate_run, db), args=(db.name, db, target, cfg, sec),
                     daemon=True, name=f"translate:{db.name}").start()
    return jsonify({"ok": True, "started": True, "lang": target})
