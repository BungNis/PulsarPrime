"""Tagger, reference worker, raw source reading

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from pathlib import Path
import hashlib
import json
import queue
import re
import threading
from web.engine.clock import narration_debt
from web.engine.clock import time_span_min
from web.engine.storage import _swallow
from web.engine.storage import read_prompt
from web.engine.storage import save_json_atomic
from web.engine._host import H

# ── moved code ──
# ════════════════════════════════════════════════════════════════════════════
#  §6 · TAGGER LANE — concept tags, no embedding model needed
#       เลนติดป้ายแนวคิด (ไม่ต้องใช้โมเดลฝัง)
# ════════════════════════════════════════════════════════════════════════════
# A tiny single-purpose LLM ("Indexer") reads each FINISHED turn AFTER it streamed
# to the player and emits canonical "category:concept" tags plus surface->tag
# aliases. Tags index a turn by MEANING, so a later turn that says the same thing in
# different words (หมา / เจ้าตูบ / dog → creature:สุนัข) still recalls it — without
# loading any embedding model. Free deterministic tags are also harvested from the
# Auditor's existing structured output (no extra call, no hallucination).
#
# Player-experience firewall (เจ้านาย: "กระทบให้น้อยที่สุด"):
#   • runs in a background single-flight worker — NEVER on the player's critical path
#   • only AFTER narrate() streamed and log_turn() committed (can't alter shown prose)
#   • every step wrapped: any failure leaves recall byte-identical to lexical+trigram
#   • index sidecars written atomically + serialised with the index lock (no torn reads)
#   • the deterministic Auditor-harvest lane works even with the LLM/network down
TAG_CATEGORIES = {"person", "place", "item", "creature", "group", "event", "topic", "emotion"}
TAG_CAP        = 12          # max tags kept per turn (bounds index + scoring work)
TAG_FUZZY_MIN  = 0.34        # min token/trigram overlap to fuzzy-map a query surface to an alias
TAG_SCORE_CAP  = 12.0        # max total tag contribution to one turn's recall score (additive, capped)
TAG_CONCEPT_BONUS = 0.5      # concept-only hit (category drifted): below the exact-hit floor (1.0) so it
                             # always ranks under a true tag match, yet > 0 so the turn is still recalled

# Thai stopword guard for the Tagger lane. The lexical _STOP set above is English-only,
# so Thai pronouns/particles (ฉัน/คุณ/ครับ/นะ…) slip through and get minted as entity
# aliases — then a plain polite line like "…นะครับ แล้วคุณ…" recalls unrelated turns
# purely from "คุณ"/"ครับ". Blocked on BOTH sides: at write (_faithful_tags won't record
# such an alias → no new pollution) and at read (_query_tags skips them → neutralises the
# aliases already on disk WITHOUT rewriting real campaign data). Measured neutral on the
# 15-probe eval (sem k6 stays 87%) — the clean probe questions don't use particles; the
# win is in live play. NOTE: TAG_FUZZY_MIN was deliberately NOT tightened here — 0.5/0.6
# both measured WORSE (sem k6 fell to 80%), so the fuzzy lane is left as-is.
_TAG_STOP_TH = {
    "ฉัน", "ผม", "ดิฉัน", "หนู", "กู", "ข้า", "เรา", "ข้าพเจ้า",        # 1st person
    "คุณ", "เธอ", "นาย", "มึง", "แก", "ท่าน", "เอ็ง",                    # 2nd person
    "เขา", "มัน", "พวกเขา", "พวกมัน", "เค้า",                           # 3rd person
    "ครับ", "คับ", "ค่ะ", "คะ", "ครับผม", "จ้ะ", "จ้า", "จ๊ะ",           # polite particles
    "นะ", "น่ะ", "สิ", "ล่ะ", "หรอก", "เลย", "ด้วย",                     # sentence-final particles
}

def _is_tag_stop(surf: str) -> bool:
    """True when an alias surface is a Thai pronoun/particle that must never index a turn."""
    return (surf or "").strip() in _TAG_STOP_TH

# Query-side stop TOKENS for the build-recall lane. _is_tag_stop compares whole surfaces, but
# _tokenize() renders Thai stop words as overlapping trigrams ("ครับ" → "ครั","รับ"), so the
# surface check can never catch them there. Pre-tokenize every stop word once and subtract the
# result from the QUERY only — the corpus index is left untouched (read-guard, same posture as
# the tagstop fix). Particles also CHAIN in speech ("นะ"+"ครับ" → "นะครับ"), and the junction
# trigrams of a chain ("นะค","ะคร") exist in no single stop word — generate final×polite chains
# so those junctions are covered too. Measured before this guard: the same build question asked
# politely vs bare pulled different top-3 sets (Jaccard 0.48 world / 0.58 character, worst 0).
_QSTOP_FINAL  = ("นะ", "น่ะ", "สิ", "ล่ะ", "หรอ", "เหรอ", "หรอก", "เลย", "ด้วย")
_QSTOP_POLITE = ("ครับ", "คับ", "ค่ะ", "คะ", "ครับผม", "จ้ะ", "จ้า", "จ๊ะ")
_QSTOP_TOKENS = frozenset(
    t for w in (set(_TAG_STOP_TH) | {"หรอ", "เหรอ"}
                | {f + p for f in _QSTOP_FINAL for p in _QSTOP_POLITE})
    for t in H._tokenize(w))
# A particle chain glued to a content word ("อะไรน่ะสิ") still leaves JUNCTION trigrams ("ไรน",
# "รน่") that no precomputed token set can list — so chains are stripped from the END of a Thai
# run before tokenising (longest alternatives first; (?![฀-๿]) anchors to the run boundary so
# mid-word text is never touched). Query-side only, like everything above.
_QSTOP_RE = re.compile(
    "(?:" + "|".join(sorted(set(_QSTOP_FINAL) | set(_QSTOP_POLITE), key=len, reverse=True))
    + ")+(?![฀-๿])")

_index_lock = threading.Lock()                 # guards read-modify-write of the recall index sidecars
_tag_queue: "queue.Queue" = queue.Queue(maxsize=512)
_tag_worker_started = False
_tag_worker_lock = threading.Lock()

def tag_aliases_path(db: Path)  -> Path: return db / "Index" / "Tag_Aliases.json"
def tag_postings_path(db: Path) -> Path: return db / "Index" / "Tag_Postings.json"

def _norm_tag(s) -> str:
    """Validate/normalise 'category:concept'. Category lowercased against the closed
    set (stops drift like animal:/creature:); concept kept verbatim (Thai & proper
    names preserved, just trimmed). Returns '' if malformed."""
    if not isinstance(s, str) or ":" not in s:
        return ""
    cat, _, concept = s.partition(":")
    cat = cat.strip().lower(); concept = concept.strip()
    if cat not in TAG_CATEGORIES or not concept or len(concept) > 60:
        return ""
    return f"{cat}:{concept}"

def harvest_auditor_tags(auditor_out: dict) -> tuple:
    """Free deterministic tags from the Auditor's existing structured output — no LLM,
    no hallucination (the logic core already committed these facts). The Auditor lane
    is trusted, so it is NOT faithfulness-filtered. Returns (tags:set, aliases:dict)."""
    tags, aliases = set(), {}
    br = (auditor_out.get("directors_briefing") or {})
    for n in (br.get("npc_profiles") or []):
        if not isinstance(n, dict):
            continue
        nm = (n.get("name") or n.get("descriptor") or "").strip()
        t = _norm_tag(f"person:{nm}") if nm else ""
        if t:
            tags.add(t)
            nid = str(n.get("npc_id") or "").strip()
            if nid and nid != nm:
                aliases[nid] = t
    for it in ((auditor_out.get("inventory_changes") or {}).get("add") or []):
        nm = (it.get("name", "") if isinstance(it, dict) else str(it or "")).strip()
        t = _norm_tag(f"item:{nm}") if nm else ""
        if t:
            tags.add(t)
    lname = ((auditor_out.get("location_update") or {}).get("name") or "").strip()
    t = _norm_tag(f"place:{lname}") if lname else ""
    if t:
        tags.add(t)
    return tags, aliases

def _faithful_tags(tags, aliases, turn_text) -> tuple:
    """Keep only tags/aliases whose surface literally appears this turn — kills any
    hallucinated recall hit from the LLM Tagger. A tag survives if its concept text or
    one of its mapped surfaces is present; an alias survives if its surface is present
    AND it points at a surviving tag."""
    low = (turn_text or "").lower()
    def present(s):
        s = (s or "").strip()
        return bool(s) and s.lower() in low
    al = {k: _norm_tag(v) for k, v in (aliases or {}).items()
          if present(k) and _norm_tag(v) and not _is_tag_stop(k)}   # drop Thai pronoun/particle aliases
    surfaces = {}
    for k, v in al.items():
        surfaces.setdefault(v, []).append(k)
    kept = set()
    for raw in (tags or []):
        t = _norm_tag(raw)
        if not t:
            continue
        if present(t.split(":", 1)[1]) or surfaces.get(t):
            kept.add(t)
    al = {k: v for k, v in al.items() if v in kept}
    return kept, al

def _known_concepts(db: Path, cap: int = 60) -> list:
    """A bounded, most-used-first sample of canonical tags already in this world, fed to
    the Tagger so it REUSES an existing concept instead of minting a near-duplicate."""
    post = H.load_json(tag_postings_path(db)) or {}
    items = sorted(post.items(), key=lambda kv: -(len(kv[1]) if isinstance(kv[1], list) else 0))
    return [k for k, _ in items[:cap]]

def call_tagger(player_input: str, narrator_out: str, known: list, sec: dict, cfg: dict,
                extra_system: str = ""):
    """Tiny single-purpose LLM pass (the 'Indexer'): concept tags + surface aliases for
    recall. Mirrors call_auditor's transport (secondary model, JSON object, temp 0).
    Returns {'tags':[...], 'aliases':{...}} or None. Never raises. The generous HTTP
    timeout is a transport guard against a wedged socket — not a per-turn deadline
    (there is no time budget that abandons tagging; see firewall note above).

    `extra_system` (v2 ⑦, appended last so the v1 call is byte-for-byte unchanged without it) rides
    as a second system message AFTER the core — the core stays the cached prefix."""
    sec = sec or {}
    if not sec.get("url") or not sec.get("api_key") or str(sec["api_key"]).startswith("YOUR_"):
        return None
    model = (cfg or {}).get("tagger_model") or sec.get("model")
    user_msg = json.dumps({
        "player_input":   player_input or "",
        "narrator_output": (narrator_out or "")[:4000],
        "known_concepts": known or [],
    }, ensure_ascii=False)
    payload = {
        "model": model, "temperature": 0.0,
        "messages": [
            {"role": "system", "content": read_prompt(H.PROMPTS / "Tagger" / "Core.txt")},
            {"role": "user",   "content": user_msg},
        ],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    if extra_system:
        payload["messages"].insert(1, {"role": "system", "content": extra_system})
    headers = {"Authorization": f"Bearer {sec['api_key']}"}
    out = H._chat_json(sec["url"], payload, headers, timeout=60, retries=0, tag="tagger")
    if isinstance(out, dict) and ("tags" in out or "aliases" in out):
        return out
    return None

# ═══ ตัวคุมเวลา (TimeKeeper) · 2026-09-03-countdown P3 ═══════════════════════════════════════
# 🎯 อาการที่ปิด: `Rattanakosin-Empire` T2 ผู้เล่นพิมพ์ *"เวลาผ่านไป จนถึงเวลาที่ผมจะได้ออกเดินทาง"*
#    Nara เขียน "เจ็ดเดือนผ่านไป" แต่นาฬิกาเดิน **30 นาที** และ `game_day` ยัง 0.
# 📊 วัดจาก 1,806 เทิร์น 21 แคมเปญ: บทพูดถึงชั่วโมงขึ้นไปแต่นาฬิกาเดิน 8 นาที = **97/141 = 68.8%**
# 🔑🔑 **ปลายทางถูกบอกด้วย *เหตุการณ์* ไม่ใช่ *นาฬิกา*** ("จนกว่างานจะเสร็จ" · "จนกระทั่งเรามาถึง
#    สถานี") ⇒ ตารางคำไม่มีทางตีราคาได้ ต้องเข้าใจฉาก — ทั้ง 30 แบบโดน 30 นาทีเท่ากันหมด
#
# 🔒 **ลู่นี้ไม่ใช่นาฬิกาเรือนที่สอง** มันไม่เขียนนาฬิกาเอง: มันเติมคำตอบลง `auditor_out` แล้ว
#    `apply_pacing` → `clock_advance` ตัวเดิมเป็นคนเดินนาฬิกาอยู่ดี (กฎ "ตัวเขียนนาฬิกาตัวเดียว")
# 🔒 **หลักการแม่ของ GameClock ยังอยู่: เครื่องเป็นเจ้าของ *อัตรา* โมเดลส่งแค่ *ป้าย*** — ตัวคุมเวลา
#    ตอบเฉพาะเวลาที่ *ผู้เล่นพูดถึงเอง* (มีใบเสร็จเป็นวลีในบรรทัดผู้เล่น) และในเทิร์นแอ็กชันธรรมดา
#    ตารางยังเป็น **พื้น** ที่ถูกบวกทับ ไม่ใช่คู่แข่งที่ถูกแทนที่ (บทเรียน narr_time)
#    ⇒ นี่ไม่ใช่การกลับไปให้ LLM เดาปริมาณเวลาแบบ `action_minutes` ที่เคยตายสนิท 0/22
# ⛔ **ล้มเหลว = พฤติกรรมวันนี้เป๊ะ**: คืน None / timeout / JSON เพี้ยน / ใบเสร็จไม่ตรง ⇒ ไม่แตะ
#    `auditor_out` แม้แต่คีย์เดียว ⇒ ตกไปที่ bare-30 + Auditor + ตาราง เหมือนเดิมทุกประการ

TIME_JUDGE_TIMEOUT = 20        # วินาที — ลู่นี้อยู่บนเส้นทางที่ผู้เล่นรออยู่ ห้ามยืดเทิร์น
TIME_JUDGE_TAIL_CH = 700       # ท้ายบทเทิร์นก่อน: บริบทพอให้รู้ว่าฉากค้างอยู่ตรงไหน ไม่ใช่ทั้งบท


def _tj_norm(s: str) -> str:
    """ทำให้เทียบใบเสร็จได้โดยไม่แพ้เรื่องช่องว่าง/ตัวพิมพ์ — แต่ไม่มากกว่านั้น.

    ⛔ จงใจ **ไม่** ตัดวรรณยุกต์/ไม่ fuzzy: ใบเสร็จที่ยอมให้ "ใกล้เคียง" ผ่าน คือใบเสร็จที่โมเดล
       เขียนเองได้ — แล้วยามทั้งอันก็หายไปเงียบ ๆ (บทเรียน card_core: กฎที่โมเดลไม่ทำตามไม่ใช่กำแพง)"""
    return " ".join(str(s or "").split()).lower()


def time_judge_ask(player_input: str, index: dict, cfg: dict, sec: dict,
                   place: str = "", last_tail: str = "", declared_skip: bool = False) -> dict | None:
    """ตีราคาเวลาที่บรรทัดของผู้เล่นพาเรื่องไป — `None` เมื่อตอบไม่ได้หรือใบเสร็จไม่ผ่าน.

    คืน `{"time_passed": {...}, "skip_to": "", "why": "..."}` ที่ผ่านการตรวจใบเสร็จแล้วเท่านั้น"""
    sec = sec or {}
    if not sec.get("url") or not sec.get("api_key") or str(sec["api_key"]).startswith("YOUR_"):
        return None
    line = str(player_input or "").strip()
    if not line:
        return None
    idx = index or {}
    user_msg = json.dumps({
        "player_line": line[:1500],
        # 🔑🔑 **ข้อมูลอย่างเดียวได้แค่ครึ่งทาง — ต้องบอกด้วยว่ามันมีสถานะอะไร** (บทเรียน
        #    turn_directive). ตัวแกะแบบกฎตายตัว *รู้แล้ว* ว่าบรรทัดนี้คือการสั่งข้ามเวลา มันแค่
        #    วัดไม่ได้ว่าไกลแค่ไหน. ร่างแรกไม่ได้ส่งข้อนี้ไป แล้วโมเดลก็อ่าน "จนถึงเวลาที่ผมจะได้
        #    ออกเดินทาง" เป็น *แผนในอนาคต* ตามกำแพงในพรอมต์เอง แล้วตอบศูนย์ — **ปฏิเสธเคสที่
        #    ลู่นี้เกิดมาเพื่อ** (วัดจริง: ผ่านยามแค่ 1/25 ใบ)
        "player_declared_skip": bool(declared_skip),
        "now": f"day {H.clock_day(idx) + 1} "
               f"{H.clock_minutes(idx) // 60:02d}:{H.clock_minutes(idx) % 60:02d}",
        "place": str(place or "")[:120],
        "last_scene_tail": str(last_tail or "")[-TIME_JUDGE_TAIL_CH:],
    }, ensure_ascii=False)
    payload = {
        "model": (cfg or {}).get("timekeeper_model") or sec.get("model"),
        "temperature": 0.0,
        "messages": [
            {"role": "system", "content": read_prompt(H.PROMPTS / "TimeKeeper" / "Core.txt")},
            {"role": "user",   "content": user_msg},
        ],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    out = H._chat_json(sec["url"], payload, {"Authorization": f"Bearer {sec['api_key']}"},
                     timeout=TIME_JUDGE_TIMEOUT, retries=0, tag="time_judge")
    if not isinstance(out, dict):
        return None
    tp = out.get("time_passed")
    if not isinstance(tp, dict):
        return None
    span = {k: int(v) for k, v in tp.items()
            if k in ("years", "months", "days", "hours", "minutes")
            and isinstance(v, (int, float)) and not isinstance(v, bool) and int(v) > 0}
    why = str(out.get("why") or "").strip()
    land = str(out.get("skip_to") or "").strip()
    if not span:
        return None                              # ตอบว่า "เทิร์นนี้เวลาไม่เดิน" = ไม่ต้องแตะอะไร
    # ── ใบเสร็จ ── วลีที่มันอ้างต้องมีอยู่ *ในบรรทัดของผู้เล่น* จริง ๆ
    # 🔑 ท่าเดียวกับ `backfill_pc_age` ที่พิสูจน์แล้ว 14/15 ใบ — กันโมเดลเสกช่วงเวลาที่ไม่มีใครพูด
    if not why or _tj_norm(why) not in _tj_norm(line):
        _swallow("time_judge.receipt",
                 ValueError(f"ใบเสร็จไม่อยู่ในบรรทัดผู้เล่น: {why!r} ⇒ ทิ้งคำตอบทั้งใบ"))
        return None
    if time_span_min(span) <= 0:
        return None
    return {"time_passed": span, "skip_to": land, "why": why}


def _apply_tags_to_index(db: Path, turn: int, tags: set, aliases: dict) -> None:
    """Patch this turn's recall-index entry with tags, grow the surface->tag alias table
    and the inverted postings index (tag -> sorted unique turn ids). Atomic writes,
    serialised with the index lock so a concurrent turn-commit can't tear a file."""
    if not tags and not aliases:
        return
    with _index_lock:
        ip  = H.recall_index_path(db)
        idx = H.load_json(ip) or {"turns": []}
        hit = next((e for e in idx.get("turns", []) if e.get("turn") == turn), None)
        if hit is None:                                  # entry not logged yet → nothing to attach to
            return
        if tags:
            hit["tags"] = sorted(set(hit.get("tags") or []) | tags)
        save_json_atomic(ip, idx)
        if aliases:
            ap = tag_aliases_path(db)
            al = H.load_json(ap) or {}
            al.update(aliases)
            save_json_atomic(ap, al)
        if tags:
            pp   = tag_postings_path(db)
            post = H.load_json(pp) or {}
            for tg in tags:
                lst = post.get(tg) or []
                if turn not in lst:
                    lst.append(turn); lst.sort()
                post[tg] = lst
            save_json_atomic(pp, post)

def _tag_worker():
    """Single background consumer: one job at a time, in order. Serial by design so a
    fast player can never spawn parallel Tagger calls that fight the live turn for the
    model/CPU; a brief backlog just drains in order."""
    while True:
        job = _tag_queue.get()
        try:
            H.timing_bind(job.get("_tctx") or {"campaign": Path(job["db"]).name})   # 0-a: this job's labels, not the last one's
            db, turn = job["db"], job["turn"]
            tags, aliases = harvest_auditor_tags(job["auditor_out"])   # always available (no network)
            taken = {t.split(":", 1)[1] for t in tags}   # concepts the authoritative Auditor lane already claimed
            turn_text = (job["player_input"] or "") + "\n" + (job["narrator_out"] or "")
            _net = job.get("v2_net") or None
            _sp = (_net or {}).get("speech") or None          # v2 5B · who said each quoted line (fourth job)
            llm = H.call_tagger(job["player_input"], job["narrator_out"],
                              _known_concepts(db), job["sec"], job["cfg"],
                              extra_system="\n".join(x for x in ((H._v2net.prompt(_net["open"]) if _net else ""),
                                                                   (H._v2net.speakers_prompt(_sp["quotes"], _sp["cast"]) if _sp else ""),
                                                                   ((_net or {}).get("circle") or {}).get("ask", "")) if x))
            if llm and _sp:
                try:
                    from web.v2 import speech as _v2sp
                    from web.v2.scene import Save as _V2Save
                    _who = H._v2net.take_speakers(llm, _sp["quotes"], _sp["cast"])
                    _res = _v2sp.check_lines(_V2Save(db), _sp["quotes"], _who, _sp["speakers"])
                    H.record_call_timing({"tag": "v2_speech", "turn": turn, "quotes": len(_sp["quotes"]),
                                        "attributed": sum(1 for w in _who if w), "lines": _res["lines"], "miss": _res["miss"]})
                except Exception as _e:
                    _swallow("v2.speech", _e)
            if llm and _net and _net.get("circle") and llm.get("circle"):   # TRUEHEART 12-27 · a STATE write: through the epoch guard like the net below
                try:
                    from web.v2 import circle as _CI
                    _ag = H.bg_write_guard(db, _net["ticket"], lambda: _CI.take(db, llm.get("circle"), _net["circle"], job["narrator_out"], turn))
                    H.record_call_timing({"tag": "v2_circle_read", "turn": turn, "got": _ag, **({} if _ag else {"raw": llm.get("circle")})})
                except Exception as _e:
                    _swallow("v2.circle", _e)
            if llm and _net and _net.get("open"):
                # v2 ⑦ · the last net of "first seen, then locked" — a STATE write from a background
                # thread, so it goes through the epoch guard (a turn undone meanwhile drops it, loudly)
                _got = H.bg_write_guard(db, _net["ticket"],
                                      lambda: H._v2net.take(db, llm.get("fills"), _net["open"], turn))
                H.record_call_timing({"tag": "v2_net", "turn": turn, "fills": _got,
                                    "asked": sum(len(v) for v in _net["open"].values())})
            if llm:
                # The span the NARRATION committed to, minus what the turn already charged for its
                # own action → what is still owed. Nara is the half that speaks to the player, so
                # once its prose says two hours the reader has been told two hours; this is the
                # engine catching up to a statement already made, not a second opinion about it.
                # Paid on the next story turn — Nara is never told a debt exists and learns the
                # hour the way it always has, from the tracker.
                # 🩸🩸 R6 (2026-09-03-countdown P3): เคยเป็น `load_index(db)["last_turn_own_min"]`
                #    อ่านสด **บนเธรดพื้นหลังนี้** ⇒ อ่านตอน worker ได้คิว ไม่ใช่ตอนเทิร์นนั้นเกิด.
                #    ผู้เล่นที่พิมพ์เร็วกว่าที่ Tagger ตอบ ทำให้เทิร์นถัดไปเขียนทับคีย์นั้นไปแล้ว
                #    ⇒ หนี้ของเทิร์น N ถูกหักด้วยต้นทุนของเทิร์น N+1 = ตัวลบผิดใบ.
                #    ตอนนี้ค่าถูก *ประทับลงงาน* ตั้งแต่ตอนเข้าคิว (enqueue_tag_job) ⇒ ใบไหนใบนั้น
                # 🔒 **ห้าม**แก้ให้ `apply_pacing` เขียนคีย์นี้บนเทิร์นที่เวลาไม่เดิน — นั่นเป็น
                #    invariant จริง (clock.py: "นาฬิกาไม่ขยับ" กับ "ไม่มีอะไรถูกเขียน" คือคำสัญญา
                #    เดียวกันต่อทุกคนที่อ่านต่อจากนี้)
                # v2 6C: a time-skip turn's span is the machine's (the window · a stop at a card) — prose that says
                # the player's "two weeks" after a skip that stopped at day five is no debt (live 6C b: +3 days)
                _machine_span = bool((((job.get("auditor_out") or {}).get("v2") or {}).get("skip"))) or bool(job.get("landed"))
                _owed = 0 if _machine_span else narration_debt(time_span_min(llm.get("elapsed")),
                                                               int(job.get("own_min") or 0))
                lt, la = _faithful_tags(llm.get("tags"), llm.get("aliases"), turn_text)
                for tg in lt:                            # keep an LLM tag only if its concept isn't already
                    c = tg.split(":", 1)[1]              # tagged by the Auditor (Auditor's category wins → no
                    if c not in taken:                   # same-entity-two-categories split)
                        tags.add(tg); taken.add(c)
                aliases = {**la, **aliases}              # Auditor-harvested aliases win on conflict
            tags = set(sorted(tags)[:TAG_CAP])
            concept_tag = {t.split(":", 1)[1]: t for t in tags}        # surviving tag per concept
            aliases = {k: concept_tag[v.split(":", 1)[1]]              # remap alias to the surviving same-concept
                       for k, v in aliases.items()                     # tag (so a deduped category is followed)
                       if v.split(":", 1)[1] in concept_tag}
            # 🩸 10-03 · these two writes ran OUTSIDE the epoch guard. Undo/reset wipe the folder and copy the checkpoint
            #    back under campaign_lock; a write landing between the wipe and the copy re-created Index/ ⇒ copytree hit
            #    FileExistsError ⇒ the undo answered 500 with Turn_Index.json gone (current_turn 0 — skipper_test P0, seen
            #    under load 10-03). And without a crash it still wrote an UNDONE turn's tags/debt onto the present.
            #    Through bg_write_guard: never mid-restore (same lock), dropped loudly when the turn was rewound.
            def _commit():
                if llm and _owed:
                    H.record_clock_debt(db, _owed)
                _apply_tags_to_index(db, turn, tags, aliases)
                return True
            if not H.bg_write_guard(db, job.get("ticket") or H.bg_ticket(db, turn), _commit):
                continue
            # Auto-reference: hand this turn's named entities to the background fetcher
            # (concepts only; categories like topic/emotion aren't worth a source lookup).
            concepts = sorted({tg.split(":", 1)[1] for tg in tags
                               if tg.split(":", 1)[0] in H.REF_LOOKUP_CATS})
            # v2 turns never feed the reference lane: the v2 prompt does not read the reference cache,
            # so a fetch there is a web call (Wikipedia) whose result nobody reads — whatever the stored
            # reference_lookup says. (plan: v2 เฟส 7d · รายการแผงตั้งค่าเรื่อง · decided 2026-10-03)
            if not _net:
                H.enqueue_ref_lookup(db, concepts, job["cfg"])
        except Exception as _e:
            _swallow("tagger.job", _e)                   # a failed tag job must affect nothing else
        finally:
            _tag_queue.task_done()

def _ensure_tag_worker():
    global _tag_worker_started
    if not _tag_worker_started:
        with _tag_worker_lock:
            if not _tag_worker_started:
                threading.Thread(target=_tag_worker, daemon=True, name="tagger").start()
                _tag_worker_started = True

def enqueue_tag_job(db, turn, player_input, narrator_out, auditor_out, sec, cfg, v2_net=None):
    """Hand one finished turn to the background Tagger and return immediately. Off by
    cfg['semantic_tags']=False. If the queue is full (worker far behind) the job is
    dropped instead of blocking the response — that turn just keeps the lexical
    baseline; nothing the player sees is ever delayed."""
    if not (cfg or {}).get("semantic_tags", True):
        return
    _ensure_tag_worker()
    try:
        _tag_queue.put_nowait({
            "_tctx": {**H.timing_snapshot(db), "turn": turn},
            "db": db, "turn": turn, "player_input": player_input,
            "narrator_out": narrator_out, "auditor_out": auditor_out,
            "sec": sec, "cfg": cfg,
            # ต้นทุนเวลา *ของเทิร์นใบนี้* — อ่าน ณ ตอนที่เทิร์นนี้จบ ไม่ใช่ตอนที่ worker ว่าง
            # (ดู R6 ใน `_tag_worker`) · 0 บนเทิร์นที่นาฬิกาไม่เดิน ซึ่งถูกต้องตาม invariant
            "own_min": int((H.load_index(db) or {}).get("last_turn_own_min", 0) or 0),
            "landed": bool((H.load_index(db) or {}).get("last_turn_landed")),   # SHIPPLAY 12-27 · the turn named its hour
            "v2_net": v2_net,          # v2 ⑦ · None on a v1 turn
            # 10-03 · taken NOW (the turn just ended): every write this job makes goes through bg_write_guard on it
            "ticket": (v2_net or {}).get("ticket") or H.bg_ticket(db, turn),
        })
    except queue.Full:
        pass

def _query_tags(db: Path, player_input: str) -> list:
    """Map the current input to canonical tags via the accumulated alias table —
    deterministic, no LLM at query time. Exact surface containment first, then a
    token/trigram-overlap fuzzy fallback so a near-miss spelling still hits. The
    alias surfaces and the input are tokenised the same way as lexical recall."""
    if db is None:
        return []
    al = H.load_json(tag_aliases_path(db)) or {}
    if not al or not (player_input or "").strip():
        return []
    low  = player_input.lower()
    hits = set()
    for surf, tg in al.items():                          # exact: known surface appears in the input
        if _is_tag_stop(surf):                           # skip Thai pronoun/particle aliases (incl. legacy ones)
            continue
        nt = _norm_tag(tg)
        if nt and surf and surf.lower() in low:
            hits.add(nt)
    if len(hits) < 8:                                    # fuzzy: token/trigram overlap (bounded extra work)
        q_tok = set(H._tokenize(player_input))
        for surf, tg in al.items():
            if _is_tag_stop(surf):
                continue
            nt = _norm_tag(tg)
            if not nt or nt in hits:
                continue
            s_tok = set(H._tokenize(surf))
            if s_tok and len(q_tok & s_tok) / len(s_tok) >= TAG_FUZZY_MIN:
                hits.add(nt)
    return list(hits)

# ─── Reference auto-lookup: resolver (once) + background fetch worker ──────────
# Mirrors the Tagger's machinery: a single-flight daemon so entity lookups never
# block the player and a slow Fandom fetch can't fight the live turn. The Tagger
# already names the turn's canonical entities — this lane fetches source-canon for
# the ones not yet cached. Separate from the tag worker so network latency here
# never delays tag indexing of later turns.
_ref_queue: "queue.Queue" = queue.Queue(maxsize=256)
_ref_lock = threading.Lock()                   # guards read-modify-write of 06_Reference.json
_ref_worker_started = False
_ref_worker_lock = threading.Lock()

# ════════════════════════════════════════════════════════════════════════════
#  §7 · RAW SOURCE STORE + reference worker
#       คลังข้อมูลดิบที่ดึงมา + คนงานเบื้องหลังที่ไปดึง
# ════════════════════════════════════════════════════════════════════════════
def resolve_source_ctx(name: str, sec: dict, cfg: dict) -> dict:
    """One tiny LLM pass at setup: map a fan-universe name to its lookup handles —
    {fandom_wiki, anilist, aliases}. Returns {} on any failure (lookups then fall back
    to Wikipedia). Reuses the light-model knob; never raises."""
    sec = sec or {}
    name = (name or "").strip()
    if not name or not sec.get("url") or not sec.get("api_key") or str(sec["api_key"]).startswith("YOUR_"):
        return {}
    sysmsg = read_prompt(H.PROMPTS / "Reference" / "Resolver.txt")
    if not sysmsg:
        return {}
    model = (cfg or {}).get("tagger_model") or sec.get("model")
    payload = {
        "model": model, "temperature": 0.0,
        "messages": [{"role": "system", "content": sysmsg},
                     {"role": "user", "content": json.dumps({"source": name}, ensure_ascii=False)}],
        "response_format": {"type": "json_object"}, "stream": False,
    }
    headers = {"Authorization": f"Bearer {sec['api_key']}"}
    out = H._chat_json(sec["url"], payload, headers, timeout=20, retries=0, tag="resolver")
    if isinstance(out, dict):
        return {
            "name": name,
            "fandom_wiki": str(out.get("fandom_wiki") or "").strip().lower(),
            "anilist": str(out.get("anilist") or "").strip(),
            "aliases": [str(a).strip() for a in (out.get("aliases") or []) if str(a).strip()][:8],
        }
    return {}

def _apply_reference(db: Path, key: str, text: str, src: str) -> None:
    """Cache one fetched entry (or a tombstone on a miss, so we never re-hammer a dead
    lookup). Atomic write under the reference lock."""
    with _ref_lock:
        ref = H.load_reference(db)
        ref["entries"][key] = ({"text": text[:H.REF_CHARS], "source": src,
                                "fetched_at": datetime.now().isoformat(timespec="seconds")}
                               if text else
                               {"miss": True, "fetched_at": datetime.now().isoformat(timespec="seconds")})
        save_json_atomic(H.reference_path(db), ref)

# ─── Raw source store (deep research) ────────────────────────────────────────
# A full-page fetch (10k-30k chars) is far too big to keep in 06_Reference.json's per-turn budget, and
# we want to KEEP it: the deepen loop re-reads it across passes, and "deepen an existing campaign"
# (Phase 5) re-distills from it without re-fetching the web. So each full page is stored as its own file
# under World/Raw_Sources/ — under World/, so it is canon (kept by reset-play, captured in the baseline)
# rather than play state. Keyed by slug(name); the distilled profile still lands in NPCs/ as before.
def raw_sources_dir(db: Path) -> Path:
    return db / "World" / "Raw_Sources"

def raw_source_path(db: Path, key: str) -> Path:
    # readable slug + short hash of the full key → stable AND collision-proof (a bare 24-char slug can
    # collide for long keys like 'world::history::…'); the same key always maps to the same file, so a
    # later re-distill / deepen finds the raw it stored.
    slug = re.sub(r"[^a-z0-9]+", "_", (key or "").lower()).strip("_")[:40] or "x"
    h = hashlib.md5((key or "").encode("utf-8")).hexdigest()[:6]
    return raw_sources_dir(db) / f"{slug}_{h}.json"

def load_raw_source(db: Path, key: str) -> dict:
    """The stored full-page raw for `key` (by name), or {} if none was ever fetched."""
    d = H.load_json(raw_source_path(db, key))
    return d if isinstance(d, dict) else {}

def save_raw_source(db: Path, key: str, name: str, text: str, src: str, turn: int) -> None:
    """Persist one full-page raw fetch. No-op on empty text (nothing worth keeping)."""
    if not (text or "").strip():
        return
    raw_sources_dir(db).mkdir(parents=True, exist_ok=True)
    save_json_atomic(raw_source_path(db, key), {
        "name": name, "source": src, "chars": len(text),
        "fetched_turn": turn, "fetched_at": datetime.now().isoformat(timespec="seconds"),
        "text": text,
    })

def _chunk_text(text: str, size: int) -> list:
    """Split raw into ~size-char chunks on line/section boundaries (never mid-paragraph). The deepen
    loop feeds chunk 0 to the base distill and each later chunk to a successive deepen pass, so a long
    page's later sections (History, Abilities…) still reach the profile without one giant prompt."""
    text = (text or "").strip()
    if not text:
        return []
    chunks, cur = [], ""
    for line in text.split("\n"):
        if cur and len(cur) + len(line) + 1 > size:
            chunks.append(cur); cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)
    return chunks

def _ref_worker():
    """Single background consumer: fetch source-canon for new entities, one at a time."""
    while True:
        job = _ref_queue.get()
        try:
            H.timing_bind(job.get("_tctx") or {"campaign": Path(job["db"]).name})   # 0-a: this job's labels, not the last one's
            db = job["db"]; cfg = job.get("cfg") or {}
            if not H.reference_enabled(cfg):        # re-checked here, not only at enqueue: a job that
                continue                          # was already queued when the switch flipped must
            ref = H.load_reference(db)              # not still reach the network
            source_ctx = ref.get("source_ctx") or {}
            sources = cfg.get("reference_sources") or ["fandom", "anilist", "wikipedia"]
            have = ref.get("entries") or {}
            for concept in job.get("concepts") or []:
                key = str(concept).strip()
                if not key or key in have:                 # cache-once (hits and tombstones alike)
                    continue
                text, src = H.reference_lookup(key, source_ctx, sources)
                _apply_reference(db, key, text, src)
                have[key] = True                            # local guard against dup within this batch
        except Exception as _e:
            _swallow("reference.lookup", _e)                # a failed lookup must affect nothing else
        finally:
            _ref_queue.task_done()

def _ensure_ref_worker():
    global _ref_worker_started
    if not _ref_worker_started:
        with _ref_worker_lock:
            if not _ref_worker_started:
                threading.Thread(target=_ref_worker, daemon=True, name="reference").start()
                _ref_worker_started = True

def enqueue_ref_lookup(db, concepts, cfg):
    # 8G · never on a v2 save: the author's /นำเข้า (wingman/importer.py) replaces it — nothing fetched behind the
    # author's back, whatever an older test save's Meta.reference_lookup says
    """Hand a turn's new lookup-worthy entities to the background fetcher and return at once.
    OFF unless this campaign asked for it (reference_enabled): a newly-named entity is grounded
    against the campaign's resolved fan-source, with the Wikipedia fallback behind it. Drops on a
    full queue rather than blocking the response.

    The gate is the whole point of this function now. It used to be unconditional, which meant an
    OC campaign — where by definition none of the names exist off the page — spent the whole
    session filing unrelated real-world articles as its own source canon."""
    cfg = cfg or {}
    if not concepts or not H.reference_enabled(cfg) or H.is_v2_save(db):
        return
    _ensure_ref_worker()
    try:
        _ref_queue.put_nowait({"db": db, "concepts": list(concepts), "cfg": cfg,
                                "_tctx": H.timing_snapshot(db)})
    except queue.Full:
        pass

# ─── Fanfic Codex Builder: proactive research loop (cast + world) ─────────────
# Fanfic mode plays inside an existing universe. Instead of grounding entities reactively
# one-at-a-time during play (the reference lane above), the Codex Builder researches the source
# work UP FRONT and streams a full campaign canon (cast + world) before play begins. It reuses
# the fetch adapters (resolve_source_ctx / reference_lookup), the faithfulness discipline (write
# ONLY what the source states — no source text → no entity written), and the SAME canon writers
# the Build tabs use (apply_char_build / apply_world_build) — so the output is byte-compatible with
# everything Play reads. It is a STRUCTURED pipeline, not an open-ended agent (rationale in the
# Fanfic_Mode_Plan/09 notes): RESOLVE → world pass → discover cast → per-entity fetch→distill→apply
# → evaluate coverage, bounded and stoppable at every step. Research runs on the light/secondary
# model (model tiering). M1 scope = cast + world; timeline + Showrunner fan-canon are later
# milestones (this writes World/07_Timeline.json's spine in M3, not here).

# Cast selection controls (M2): density = HOW MANY characters, depth = HOW MUCH per character —
# the two axes that multiply into token cost (Fanfic_Mode_Plan/08). density picks a target count;
# an explicit opts['count'] overrides it. depth tunes both the source budget fetched per character
# and how thoroughly the distiller fills the profile.
CODEX_CAST_TARGET  = {"core": 8, "main": 18, "extended": 32}   # density preset → target count
CODEX_CAST_DEFAULT = "main"
CODEX_HARD_CAP     = 40        # absolute ceiling for the fixed presets (bounds a huge franchise)
# density "all" = exhaustive: build the FULL documented cast. Rather than asking the model to recall
# every name (it plateaus ~100 and then repeats/invents), we ENUMERATE the source's real roster from
# the Fandom wiki's character category — which lists everyone the wiki covers (often 300-500 for a big
# franchise, movies included). The real ceiling is however many that category actually holds; the cap
# below is only a runaway safety net for pathological franchises. The player can cap lower via the count
# field, and can STOP a run mid-way (the cast researched so far is kept), so the cap is set generous.
CODEX_ALL_MAX          = 2000  # runaway safety net for density "all" (roster size + attempts); count caps lower, Stop halts early
CODEX_ALL_RANK_ASK     = 40    # how many centrality-ranked names to pull from the model first (main/supporting)
CODEX_TIERS = ("main", "supporting", "background")
CODEX_REL_CAST_CAP = 40        # cast size handed to the relationship mapper (bounds that one call's tokens)
# ════════════════════════════════════════════════════════════════════════════
#  §8 · CODEX BUILD — turn references into a worldbook
#       สร้างสมุดโลกจากแหล่งอ้างอิง (คาสต์ · โลก · ไทม์ไลน์)
# ════════════════════════════════════════════════════════════════════════════
def _depth_for_tier(depth: str, tier: str) -> str:
    """Depth actually used for a character = the player's chosen depth for MAIN cast, stepped down one
    level for SUPPORTING, and always brief for BACKGROUND — so exhaustive mode keeps key characters
    rich while minor ones stay cheap (quality where it matters, cost bounded)."""
    order = ["brief", "standard", "deep"]
    i = order.index(depth) if depth in order else 1
    if tier == "supporting": i = max(0, i - 1)
    elif tier == "background": i = 0
    return order[i]
