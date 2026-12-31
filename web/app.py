"""PulsarPrime — Flask Web Application (3 โหมด: เล่น / โลก / ตัวละคร — fork จาก Echo V8)"""
import json
import os
import time
import math
import hmac
import hashlib
import re
import random
import copy
import difflib
import contextvars
import queue
import threading
import contextlib
import functools
import uuid
import html as _htmlmod
import requests as http
from datetime import datetime, timedelta
from pathlib import Path
from flask import (Flask, render_template, request, jsonify, g, has_request_context,
                   Response, redirect, url_for, send_from_directory)

import sys
BASE = Path(__file__).parent.parent
sys.path.insert(0, str(BASE))
# One copy only. Some tests load this file as `import app`; the split-out modules (web/engine/_host.py) and the lazy
# `import web.app` in web/v2 must then meet the SAME module, or a test's replaced campaigns_root misses half the code.
if __name__ != "web.app" and __name__ in sys.modules:
    sys.modules.setdefault("web.app", sys.modules[__name__])

CFG_PATH   = BASE / "Config" / "Settings.json"
PROMPTS    = BASE / "Prompts"
SIG_PATH   = BASE / "Config" / "Signature.json"

# ─── Creator Signature / Checksum ([Chk] tracker field) ──────────────────────
# The private signature is the HMAC key behind every turn's [Chk:] value: it
# cannot be read back from output, only verified by re-computing with the key
# (tools/verify_chk.py). Doubles as a tamper/desync check — any state change
# changes [Chk]. If no signature file is present, falls back to a plain hash
# (still a working integrity check, just unsigned).

_SIG_CACHE = None

# ════════════════════════════════════════════════════════════════════════════
#  §1 · FOUNDATIONS — config, campaign resolution, state loading
#       ฐานราก: คอนฟิก · เลือกแคมเปญที่ทำงานอยู่ · โหลดสเตต
# ════════════════════════════════════════════════════════════════════════════
def load_signature() -> str:
    global _SIG_CACHE
    if _SIG_CACHE is None:
        try:
            if SIG_PATH.exists() and SIG_PATH.stat().st_size:
                with open(SIG_PATH, encoding="utf-8") as f:
                    _SIG_CACHE = (json.load(f).get("signature") or "").strip()
            else:
                _SIG_CACHE = ""
        except Exception:
            _SIG_CACHE = ""
    return _SIG_CACHE

def compute_chk(payload: str) -> str:
    """8-hex checksum over `payload`. HMAC-keyed by the creator signature when
    present (verifiable authorship), else a plain SHA-256 prefix (unsigned)."""
    data = payload.encode("utf-8")
    sig  = load_signature()
    if sig:
        return hmac.new(sig.encode("utf-8"), data, hashlib.sha256).hexdigest()[:8]
    return hashlib.sha256(data).hexdigest()[:8]

app = Flask(__name__)
app.secret_key = "echo_v8_secret_key"

def _bind_timing_to_stream(resp):
    """A streamed body runs AFTER the request context is gone (no route here uses
    stream_with_context), so every model call inside it would log `campaign: null`. Read the labels
    now, while the request is still readable, and re-bind them as the body starts iterating.
    `yield from` forwards close() — a Stop mid-turn still reaches the route's own finally."""
    ctx, body = timing_snapshot(), resp.response
    def _bound():
        timing_bind(ctx)
        yield from body
    resp.response = _bound()

@app.after_request
def _no_store_api(resp):
    """Never let a browser cache an /api/* answer (2026-07-29).

    These endpoints report LIVE game state — the same URL legitimately returns something different
    one turn later, and none of them carried a single cache directive, which leaves the decision to
    browser heuristics. A reader watching a panel go stale cannot tell a caching browser from a
    broken engine, and neither can we from the server log: a request served out of cache never
    arrives, so the symptom looks identical to code that never fired. Static files under /pp/ are
    untouched — they still revalidate normally (304), which is what makes reloads cheap."""
    if request.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store, must-revalidate"
        resp.headers["Pragma"] = "no-cache"
        if resp.is_streamed and resp.mimetype == "text/event-stream":   # not send_file bodies
            _bind_timing_to_stream(resp)
    return resp

# ─── Provider Detection ──────────────────────────────────────────────────────

_PROVIDERS = [
    ("api.deepseek.com",   "DeepSeek",    "deepseek-v4-flash",           "deepseek"),
    ("localhost:11434",    "Ollama",      "llama3:8b",               "ollama"),
    ("127.0.0.1:11434",    "Ollama",      "llama3:8b",               "ollama"),
    ("api.openai.com",     "OpenAI",      "gpt-4o",                  "openai"),
    ("api.groq.com",       "Groq",        "llama3-70b-8192",         "groq"),
    ("openrouter.ai",      "OpenRouter",  "auto",                    "openrouter"),
    ("api.together.xyz",   "Together AI", "meta-llama/Llama-3-70b",  "openrouter"),
    ("api.mistral.ai",     "Mistral",     "mistral-large-latest",    "openai"),
    ("api.perplexity.ai",  "Perplexity",  "llama-3-sonar-large",     "openrouter"),
]

def detect_provider(url: str) -> dict:
    from urllib.parse import urlparse
    for pattern, name, model, theme in _PROVIDERS:
        if pattern in url:
            return {"name": name, "model": model, "theme": theme}
    host = urlparse(url).hostname or "custom"
    return {"name": host, "model": "unknown", "theme": "deepseek"}

# ─── Config ──────────────────────────────────────────────────────────────────

INPUT_CHAR_CAP = 8000   # S8: hard ceiling on a single player input (override via cfg["input_char_cap"])

def load_cfg() -> dict:
    if not CFG_PATH.exists() or CFG_PATH.stat().st_size == 0:
        return {}
    with open(CFG_PATH, encoding="utf-8") as f:
        return json.load(f)

def save_cfg(data: dict):
    # atomic (temp + replace): the in-place truncate let a reader between the truncate and the write see an empty or
    # half file — 2026-10-02 the play page's /api/ai/health poll 500'd on JSONDecodeError while Settings were saved
    # (caught by pc_tab_ui_live), and a crash in that window is how a Settings.json gets broken
    CFG_PATH.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write_json(CFG_PATH, data)

# ─── Setup Flags & Commands ──────────────────────────────────────────────────

_FLAGS_DEFAULT = {
    "world_created": False, "pc_created": False, "start_created": False,
    "game_started":  False, "game_paused": False,
    "world_data": {}, "pc_data": {}, "start_data": {},
}

# Short deterministic reply for a bare stop command; resume keyword is "เล่นต่อ".
PAUSE_MSG = 'หยุดแล้ว — พิมพ์ "เล่นต่อ" เมื่อพร้อมกลับเข้าเล่นต่อ'
# Briefing cue when the Auditor INFERS a stop ("หยุด" + off-topic): pause, then answer in OOC.
PAUSE_INFER_CUE = ('PAUSED_BY_INFERENCE: the player asked to stop the game. '
                   'Confirm briefly that the game is paused ("หยุดแล้ว"), then answer their '
                   'out-of-character message plainly (if any). Tell them to type "เล่นต่อ" to resume. '
                   'Do NOT narrate story, advance time, or move NPCs.')

def flags_path(db: Path) -> Path:
    """Per-campaign setup flags — isolated so one campaign's setup never leaks into another."""
    return db / "Setup_Flags.json"

def load_flags(db: Path) -> dict:
    fp = flags_path(db)
    if fp.exists() and fp.stat().st_size:
        try:
            with open(fp, encoding="utf-8") as f:
                return {**_FLAGS_DEFAULT, **json.load(f)}
        except Exception as _e:
            _swallow("flags.load", _e)
    return dict(_FLAGS_DEFAULT)

def save_flags(db: Path, flags: dict):
    # atomic like every other campaign write (snapdisk 2026-09-07): an in-place truncate here would
    # rewrite this file inside every hardlinked checkpoint that shares its inode.
    # _atomic_write_json, NOT save_json: this must stay WRITE-THROUGH. load_flags() above reads the
    # file directly rather than via load_json, so it cannot see the per-turn write-set — routing this
    # through save_json would defer the write to turn end and hand a mid-turn load_flags a stale value.
    _atomic_write_json(flags_path(db), flags)

def detect_command(player_input: str, flags: dict) -> str | None:
    """The [start]/[pause]/[resume] commands are retired: the game now begins from the Play tab's
    opening flow (the first story turn auto-starts once the world + player-character exist) and has
    no stop command. Kept as a no-op so the turn pipeline's call-site stays stable — only
    [update_lore] (handled separately by parse_lore_command) remains a real command."""
    return None

def parse_lore_command(player_input: str):
    """Manual canon override: [update_lore: <fact>] / [lore: <fact>] / [จดโลก: <fact>].
    A deliberate OVERRIDE, not the primary path — lore is captured automatically every turn
    by apply_canon; this just lets the player force a specific fact into the Worldbook anytime.
    Returns the fact text (possibly '' when no argument given), or None when it's not the command."""
    s = player_input.strip()
    if not (s.startswith("[") and s.endswith("]")):
        return None
    core = s[1:-1].strip()
    low  = core.lower()
    for kw in ("update_lore", "จดโลก", "จดลอร์", "lore"):
        if low == kw:
            return ""
        if low.startswith(kw) and len(core) > len(kw) and core[len(kw)] in ": ：\t":
            return core[len(kw):].lstrip(": ：\t").strip()
    return None

# ─── Per-request campaign targeting ──────────────────────────────────────────
# The engine used to know exactly ONE campaign at a time: cfg["db_path"], a server-wide
# pointer that /api/campaigns/select rewrites on disk. Two clients (a browser tab and a
# test script, or two tabs) therefore fought over it — whoever selected last silently
# redirected everyone else's turns into their campaign. Any /api/* call may now address
# its own target instead: `"campaign": "<folder>"` in the JSON body, or `?campaign=<folder>`.
# Requests that don't ask keep using the server-wide pointer, so nothing existing changes.
# Resolution lives inside get_db() — the one door every route and helper already goes
# through — so a single lookup covers all 30+ call sites for the whole request.

class CampaignNotFound(Exception):
    """A request named a campaign that doesn't exist. Never fall back to the active one and
    never create it: a typo must fail loudly, not silently write somewhere else."""
    def __init__(self, name):
        self.name = name
        super().__init__(name)

def _requested_campaign() -> Path:
    """The campaign this request addressed, or None if it didn't. Cached on `g` — get_db()
    may be called many times per turn. Outside a request context (background workers,
    tests importing the module) there is nothing to read, so callers get the default."""
    if not has_request_context():
        return None
    cached = getattr(g, "_pp_campaign", Ellipsis)
    if cached is not Ellipsis:
        return cached
    name = (request.args.get("campaign") or "").strip()
    if not name and request.is_json:
        body = request.get_json(silent=True)
        if isinstance(body, dict):
            name = (body.get("campaign") or "").strip()
    path = None
    if name:
        path = _campaign_path(name)             # same safety guard as every other name→folder hop
        if path is None or not path.is_dir():
            g._pp_campaign = None               # cache before raising: don't re-parse on retry
            raise CampaignNotFound(name)
    g._pp_campaign = path
    return path

def configured_db(cfg: dict = None) -> Path:
    """The server-wide active campaign, ignoring any per-request override. For the few places
    that mean the *pointer* itself (e.g. flagging which campaign the menu shows as active)."""
    if cfg is None:
        cfg = load_cfg()
    db_str = cfg.get("db_path", "")
    return Path(db_str) if db_str else BASE / "Database"

def get_db(cfg: dict = None) -> Path:
    target = _requested_campaign()              # per-request address wins over the shared pointer
    if target is not None:
        return target
    return configured_db(cfg)

@app.errorhandler(CampaignNotFound)
def _campaign_not_found(e):
    return jsonify({"ok": False, "error": f"campaign not found: {e.name}",
                    "code": "campaign_not_found"}), 404

def get_model_info(cfg: dict) -> tuple:
    pri_cfg = cfg.get("primary", {})
    sec_cfg = cfg.get("secondary", {})
    pri = detect_provider(pri_cfg.get("url", ""))
    sec = detect_provider(sec_cfg.get("url", ""))
    if "model" in pri_cfg: pri["model"] = pri_cfg["model"]
    if "model" in sec_cfg: sec["model"] = sec_cfg["model"]
    pri.update({"url": pri_cfg.get("url",""), "api_key": pri_cfg.get("api_key","")})
    sec.update({"url": sec_cfg.get("url",""), "api_key": sec_cfg.get("api_key","")})
    return pri, sec

# ─── DB Utilities (extracted → engine/storage.py, File-Structure Reorg F1) ───────────────────────
# Durable JSON I/O, the per-turn write-set, prompt cache, and small utils now live in storage.py. They
# are re-imported here so every existing call site (load_json/save_json/read_prompt/clamp + the
# _turn_cache_* lifecycle used by _apply_turn) keeps resolving the SAME objects (one shared _turn_io).
from web.engine.storage import (
    _swallow, _turn_io, _turn_writeset, _turn_cache_begin, _turn_cache_commit, _turn_cache_end,
    load_json, _atomic_write_json, _atomic_write_path, save_json, save_json_atomic,
    save_text, save_bytes, save_stream,   # atomic text/binary — REQUIRED inside a campaign
    clamp, read_prompt, read_prompt_dir, _PROMPT_CACHE,
)


def core_prompt(role: str, mature: bool = False, cfg: dict = None,
                live_turn: bool = False) -> str:
    """The role's Core system prompt. Prefers a split Core/ folder of ordered part
    files (00_*.txt, 10_*.txt, …) when present, else the legacy single Core.txt.
    Byte-identical either way — see engine.storage.read_prompt_dir.

    `mature` appends the role's optional Mature/ parts. They live in their OWN directory rather
    than as extra Core/ files on purpose: switched off, the campaign does not merely skip a rule,
    it never reads the bytes. That is the whole cost story (canon budget is already tight), and it
    also means a bug in the mature layer cannot reach a campaign that never turned it on.

    เจ้านายเคาะ 2026-07-31 — what belongs in WHICH directory. The switch used to carry two
    unrelated things at once: instructions about how explicitly to WRITE, and the machinery that
    lets the ENGINE hold what a character feels instead of asking the model to remember it. Only
    the first is a taste question. The second (bonds: desire/fear/resentment/consent/boundaries,
    and physical continuity: dress + posture) is simply how NPCs stop being goldfish, and a
    swords-and-spaceships campaign wants it exactly as much — so it moved into Core/ and is always
    read. What stayed behind in Mature/ is the explicit-writing mandate, the PC's arousal meter and
    its peak directive, NPC arousal, and the top two rungs of the stage ladder. The practical test
    for a future edit: if a rule would still earn its bytes in a campaign with no adult content in
    it at all, it belongs in Core/.

    `cfg` drops the parts whose answer the CURRENT settings throw away — see _core_skip. Passing it
    is not optional bookkeeping: ctx_budget measures this very string to decide how much room the
    live history gets, so a caller that omits cfg while the real prompt skips a part reserves space
    for bytes nobody sends and silently shortens the window instead. cfg=None means "not known
    here" and reads everything, which is the old behaviour exactly — it is for callers that only
    ask whether the prompt loads at all, never for one that is about to send or measure it."""
    d    = PROMPTS / role / "Core"
    skip = _core_skip(role, cfg, live_turn)
    base = read_prompt_dir(d, skip) if d.is_dir() else read_prompt(PROMPTS / role / "Core.txt")
    if not mature:
        return base
    m = PROMPTS / role / "Mature"
    return base + (read_prompt_dir(m, skip) if m.is_dir() else "")


def _core_skip(role: str, cfg: dict, live_turn: bool = False) -> frozenset:
    """Core part files that must NOT be sent under these settings, for this role.

    ── 48_npc_continuity.txt · เจ้านายเคาะ 2026-08-22 (P0) ────────────────────────────────────
    The file teaches the main Auditor to send body={outfit, posture, removed_at}. With
    body_label_mode on — the default since 2026-08-01 — strip_round1_body() deletes exactly those
    three keys from pass one's answer on every real story turn, so the campaign has been paying
    1,876 chars a turn to teach a rule whose answer is thrown away before anything reads it.
    BODY_R1_KEYS is checked against this file's whole contract in body_core_skip_test: the file
    defines those three keys and nothing else, which is why the whole part can go rather than a
    paragraph of it.

    Not a new switch (กฎ ①) — it reads body_label_pass, the flag that already decides who owns the
    visible layer. Turning that flag off restores the file in the same breath as the behaviour,
    because both sides read the one flag.

    ── การ์ดตัวละคร · เจ้านายเคาะ 2026-08-22 (P1 ⑤⑥) ────────────────────────────────────────
    `live_turn` says the second pass WILL run for this turn, and only then do the card parts go: the
    cast rows, the bond ladder, and the two mature parts whose whole content the second pass now
    teaches. On a paused turn — the author editing their cast by hand — the second pass does not run
    at all, so those parts stay and pass one remains the card's writer. That is the same shape
    strip_round1_body already draws with `play_turn`, and the reason is identical: never take a
    field away from its only writer.

    🔴 The caller must pass live_turn CONSISTENTLY to both the prompt and the budget. card_lane_live
    is the single answer to "will the second pass run", so both sides ask it rather than each
    re-deriving the condition — see the note there.

    cfg=None ⇒ skip nothing: an unknown configuration must not be guessed at, and body_label_mode
    would answer True for it (its default), which is the wrong answer for a caller that did not ask."""
    if cfg is None or role != "Auditor":
        return frozenset()
    out = set()
    if body_label_mode(cfg):
        out.add("48_npc_continuity.txt")
    if live_turn and CARD_LANE_SECOND_PASS:
        # 40_npc.txt is now the paused-turn part: schema + OOC_CHAR_AUTHORING, nothing else.
        # 41_npc_bonds.txt went whole — desire/fear/stage were ALREADY taught in NpcLabels.txt, so
        # keeping it here paid twice for one rule; consent/boundaries, the half that was only here,
        # moved across with it.
        out |= {"40_npc.txt", "41_npc_bonds.txt",
                "41_bonds_full.txt",      # Mature: the 5-rung ladder — the engine sends stage_next
                "47_npc_body.txt"}        # Mature: arousal — NpcLabels_Mature already defines it
    return frozenset(out)


def card_lane_live(cfg: dict, flags: dict) -> bool:
    """Will the second pass run for this turn, as far as anyone can know BEFORE the Auditor answers?

    🔑 THE ONE ANSWER, asked by both the prompt and the budget. Two places deciding "is this a live
    turn" independently is the exact shape of the spineday bug — one rule written on both sides,
    drifting the moment either is edited.

    It is deliberately the KNOWABLE part of the second pass's real gate (see the npc_label_pass call
    site): npc_label_pass on, a real command-free turn, game started, not paused. The gate's last
    clause — `not auditor_out.is_ooc` — cannot be here, because is_ooc is this very call's ANSWER.
    A turn the model then declares OOC therefore skips the card parts and gets no second pass: the
    card simply does not move that turn, which is the right outcome for a question asked out of
    character, and it is one turn rather than anything permanent."""
    return bool((cfg or {}).get("npc_label_pass", True)
                and (flags or {}).get("game_started")
                and not (flags or {}).get("game_paused"))


# ─── Chat-completion transport → engine/llm.py (Stability S1–S4 + S9, File-Structure Reorg F1) ────
# The 7 logic-core LLM callers (rerank/tagger/resolver/auditor/verify/compile/narrate) all go through
# _chat_json / _chat_stream, re-imported here. To stub the network in tests, patch web.engine.llm._SESSION.
from web.engine.llm import _SESSION, _BACKOFF_BASE, _extract_json, _chat_json, _chat_stream
import web.engine.llm as _llm            # for set_usage_sink (installed once budgets are defined)
from web.v2 import net as _v2net        # v2 ⑦ · the Tagger's "first seen, then locked" net


def _as_text(v) -> str:
    """Coerce a model output field that SHOULD be text but may arrive as a list/None into a clean
    string. Different models honour the schema's scalar/array shapes differently (e.g. DeepSeek emits
    important_notes as a string, Grok as a list) — never let that shape mismatch crash a turn's apply.
    Lists are space-joined; a plain scalar is str()'d and stripped."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return " ".join(_as_text(x) for x in v).strip()
    return str(v).strip()


# (write-set, load_json/save_json/_atomic_write_json, save_json_atomic, clamp → engine/storage.py)

def load_state(db: Path) -> dict:
    return {
        "geography":  load_json(db / "World" / "01_Geography.json"),
        "history":    load_json(db / "World" / "05_History.json"),
        "laws":       load_json(db / "World" / "06_Active_Laws.json"),
        "physical":   load_json(db / "PC"    / "01_Physical.json"),
        "mental":     load_json(db / "PC"    / "02_Mental.json"),
        "intimate":   load_json(db / "PC"    / "04_Intimate.json"),
        "inventory":  load_json(db / "PC"    / "03_Inventory.json"),
        "politics":   load_json(db / "World" / "02_Politics.json"),
        "economy":    load_json(db / "World" / "03_Economy.json"),
        "tech":       load_json(db / "World" / "04_Magic_Tech.json"),
        "worldbook":  load_worldbook(db),
        "npcs":       _load_npcs(db),
        "provisional": load_provisional(db).get("entries", []),
    }

def is_pc_row(prof: dict, pc_keys: set) -> bool:
    """Is this roster row actually the player? Floor under every reader of the cast.

    The write-side guards (`drop_pc_profiles`, `_pc_wall_upserts`) stop the PC from ENTERING the
    roster. Neither one helps a campaign where a row is already on disk — and on 2026-09-04 the
    map of who reads the roster came back with five consumers and no guard on any of them:
    the `[N:]` tracker bar, `_away_cast`'s `[A:]` row, `known_cast_digest` (which offers the cast
    to the Auditor to walk on stage), `_plan_author_targets` (which spends a model call writing a
    life plan) and `tick_plan_clock` (which walks that plan's clock). `ไปๆ (copy)` proved all of
    it: the player rode the tracker every turn, holding a bond with himself, carrying an errand.
    🔑 A guard that only watches the door does nothing about what is already inside the room."""
    if not pc_keys or not isinstance(prof, dict):
        return False
    return any(_norm_name(prof.get(f)) in pc_keys for f in ("npc_id", "name", "descriptor"))


# ─── สถานะชีวิต (2026-09-05-deadstate · เจ้านายสั่ง) ──────────────────────────────────────────
# เจ้านายรายงาน: *"ตัวละครที่ตั้งว่าตายแล้ว ยังสามารถโผล่มาในเนื้อหาได้ มันไม่มีสถานะบอก"*
#
# E0 วัดแล้ว (`System_Reports/DeadState_E0_2026-09-05.md`): **ไม่มีคำว่าตายอยู่ในเครื่องเลยแม้แต่
# ช่องเดียว** — สแกน 72 การ์ดได้ 40+ คีย์ ไม่มี alive/dead/hp/vital · ที่ใกล้ที่สุดคือ STATUS_TYPES
# ซึ่งเป็นของ PC เท่านั้น และ hp 0 ถูกเคาะไว้แล้วว่าเป็น *สลบ ไม่ใช่ตาย* (:12947 เจ้านายเคาะ 07-22)
#
# 🔑🔑 ที่สำคัญกว่า "ลู่ไหนหยิบคนตาย": **ไม่มีลู่ไหนใน 17 ลู่ที่ *ปฏิเสธ* คนตาย** — ใบที่วัดแล้ว
#      ไม่หยิบ เป็นความบังเอิญของสภาพล้วน ๆ ไม่ใช่ยาม. `_away_cast` ไม่หยิบฟินเพราะ AWAY_CAST_MAX=3
#      มีคนเป็นนั่งเต็มพอดี — คนเป็นหลุดไปคนเดียว คนตายได้ที่นั่งนั้นทันที.
# 💥 หลักฐานที่ทำซ้ำได้ 100%: `ไปๆ (copy)/fin-walkner` ตายไป 8 ปีก่อนเรื่องเริ่ม แต่เดินนาฬิกาไป
#    หนึ่งวันแล้ว **เขาทำงานในไร่เสร็จเป็นใบที่สอง** เข้า todo_done ซึ่งเป็นช่องที่
#    enrich_npc_profiles ป้อนผู้เล่าเป็น `finished_while_away`.
#
# 🔑 เก็บเป็น *สตริง* ไม่ใช่ bool: วันหน้ามี "หายสาบสูญ"/"ปลดระวาง" ก็เติมค่าใหม่ได้โดยไม่ต้อง
#    เปลี่ยนสคีมา และไม่ต้องไล่แก้ผู้อ่านทุกตัวอีกรอบ.
LIFE_DEAD = "dead"

def is_dead_row(prof: dict) -> bool:
    """คนที่ถูก **ยืนยัน** แล้วว่าตาย — พื้นใต้ทุกลู่ที่เลือกคน คู่แฝดของ `is_pc_row`

    ⛔ `life_pending` (ข้อเสนอที่ AI รายงานมา) **ไม่นับที่นี่โดยตั้งใจ** — เจ้านายเคาะว่า AI เสนอได้
    แต่ต้องให้คนยืนยัน. ตราบใดที่ยังไม่ยืนยัน ตัวละครยังเดินลู่ทุกอย่างตามปกติ: ข้อเสนอที่ปิดลู่ได้เอง
    คือข้อเสนอที่กลายเป็นคำสั่ง.

    🔑 ยามใบเดียว ไม่ใช่เงื่อนไขที่เขียนซ้ำตามที่เรียก — บทเรียนของ `is_pc_row` ตรง ๆ: กฎเดียวกัน
    ที่กระจายอยู่หลายที่ คือกฎที่แก้ที่เดียวแล้วที่เหลือค้างเงียบ."""
    return isinstance(prof, dict) and str(prof.get("life_state") or "").strip() == LIFE_DEAD


# ── 🔐 ความลับเป็นทะเบียน — เขียนที่ตัวคน ไม่ใช่ย้อนอ่านประวัติ (2026-09-05) ─────────────────────
# กำแพงเดิม (`[UNSEEN]` ข้างล่าง) ตอบคำถาม "ใครรู้อะไร" ด้วยการ *ย้อนอ่านล็อก* ว่าเทิร์นไหนไม่มีใคร
# อยู่ในห้อง. มันตายเงียบตั้งแต่ cardlane (08-24) ย้าย `present` ไปพาสสอง แล้วผู้อ่านสองราย
# (`scene_present_ids` · `presence_since`) ไม่ย้ายตาม ⇒ คืนเซ็ตว่าง ⇒ ไม่มีป้ายสักใบ.
#
# 📊 วัดจริง 2026-09-05 (`tests/secrets/p0_baseline.py` · 16 แคมเปญ / 1,870 เทิร์น):
#    ควรถูกตี [UNSEEN] 266 เทิร์น (17.5% ของเทิร์นที่ตอบ present ได้ — ตรงกับที่คอมเมนต์
#    `presence_since` เขียนไว้เองว่า "4-22% คือหน้าตาของการเล่นจริง") · เครื่องเห็นจริง 164 ·
#    **หายไป 102 เทิร์น = 38.3%** · และใบที่เกิดหลัง cardlane ทั้งใบ (`ไปๆ` 61 เทิร์น มากที่สุด
#    ในเครื่อง · `Spider Man 2` 14 · `ไปๆ (copy)` 9) **กำแพงไม่เคยทำงานเลยแม้แต่เทิร์นเดียว**.
#
# 🔑🔑 ทำไมไม่มีอะไรร้อง: ตาข่ายของ `presence_since` ออกแบบมา *ถูก* — "ไม่มีแถวไหนตอบ ⇒ ยังไม่มี
#    ใครถาม ไม่ใช่ผู้เล่นอยู่คนเดียว" (กันเซฟเก่าไม่ให้ถูกแปะป้ายมั่วทั้งใบ). ตาข่ายทำงานถูกเป๊ะ
#    **แล้วกลืนการถดถอยไปด้วย** ⇒ ไม่มีเทสแดง ไม่มี error ไม่มีจอเปลี่ยน.
#    ⇒ **ลู่ที่ปิดตัวเองอย่างปลอดภัยได้ ต้องมีคนนับว่ามันปิดอยู่กี่ใบ — ไม่งั้น "ปลอดภัย" กับ "ตาย"
#      หน้าตาเหมือนกัน.**
#
# คำสั่งของเจ้านายพลิกทิศของคำถาม: **เลิกย้อนอ่านประวัติ เขียนที่ตัวคนแทน** — ใครรู้ เขียนในการ์ด ·
# ใครไม่รู้ ไม่เขียนอะไรเลย · เครื่องตี **ไม่มีเขียน = ไม่รู้** ทั้งหมด. บั๊ก "ผู้อ่านยืนรอบ้านเก่า"
# หายทั้งใบเพราะไม่มีใครต้องย้อนอ่านล็อกอีก และ *"ไม่มีข้อมูล"* กับ *"ไม่รู้"* กลายเป็นคำตอบเดียวกัน
# **โดยตั้งใจ** ซึ่งเป็นทางที่ปลอดภัยเสมอ (ต่างจากตอนนี้ที่ "ไม่มีข้อมูล" ถอยไปเป็น "รู้หมด").
#
# ⭐ แบบอย่างที่ตรงที่สุดคือ `name_known` ซึ่งอยู่ในเครื่องมาตลอด: เขียน=รู้ · ไม่มี=ไม่รู้ · ทางเดียว.
#
# 🔑 **แยก "ที่เก็บ" ออกจาก "ที่ส่ง"** (หลักเดียวกับ TODO_MAX 10 vs TODO_PROMPT_MAX 5):
#    การ์ดส่ง *รหัส* (~3 ตัวอักษร/ใบ) · ข้อความเต็มอยู่บล็อกทะเบียนใบเดียวที่แช่ได้.
#    เอาสองอย่างนี้มาปนกัน คือวิธีที่การเปลี่ยนที่เก็บทำให้ค่าโทเคนเป็นสองเท่าอย่างเงียบ ๆ.
SECRETS_FILE        = "Secrets.json"
SECRET_TEXT_CHARS   = 200   # ความลับหนึ่งเรื่อง = หนึ่งประโยค ไม่ใช่ย่อหน้า (ที่เก็บ)
SECRETS_MAX         = 40    # เพดานทะเบียนต่อแคมเปญ (ที่เก็บ)
SECRETS_PROMPT_MAX  = 12    # กี่ใบที่ถูก *เขียนข้อความเต็ม* ลงพรอมต์ (ค่าใช้จ่าย ไม่ใช่ที่เก็บ)
SECRET_SRC_AUTHOR   = "author"
SECRET_SRC_AI       = "ai"

def secrets_path(db: Path) -> Path:
    """ทะเบียนอยู่ในชั้น `World` เพราะเป็นของ *โลก* ไม่ใช่ของคน — และเพราะ World อยู่ใน
    CANON_LAYERS อยู่แล้ว ⇒ `reset-play` ย้อนมันได้ตามที่ควรเป็น โดยไม่ต้องเพิ่มชั้นใหม่."""
    return db / "World" / SECRETS_FILE

def load_secrets(db: Path) -> dict:
    """ทะเบียนทั้งใบ · คืนรูปที่ถูกต้องเสมอแม้ไฟล์ยังไม่มี/พัง — ผู้เรียกไม่ต้องเช็ก"""
    reg = load_json(secrets_path(db))
    if not isinstance(reg, dict):
        reg = {}
    ents = reg.get("entries")
    reg["entries"] = [e for e in ents if isinstance(e, dict) and str(e.get("id") or "").strip()] \
                     if isinstance(ents, list) else []
    return reg

def secret_ids(db: Path) -> set:
    """รหัสที่ *มีอยู่จริง* ในทะเบียน — พื้นของยามทุกตัวที่กรองรหัสผี"""
    return {str(e.get("id")).strip() for e in load_secrets(db)["entries"]}

def next_secret_id(reg: dict) -> str:
    """`s1`, `s2`, … · ไม่ใช้ซ้ำรหัสที่เคยลบ — รหัสที่ถูกลบแล้วเกิดใหม่เป็นความลับ *คนละเรื่อง*
    จะทำให้การ์ดที่ยังถือรหัสนั้นอยู่ ได้ความลับใบใหม่ฟรีโดยไม่มีใครสั่ง."""
    used = 0
    for e in (reg.get("entries") or []) + list(reg.get("retired") or []):
        m = re.fullmatch(r"s(\d+)", str(e.get("id") if isinstance(e, dict) else e).strip())
        if m:
            used = max(used, int(m.group(1)))
    return f"s{used + 1}"

def row_secrets(prof: dict, valid: set = None) -> list:
    """รหัสความลับที่ *คนใบนี้* รู้ — เรียงคงที่ ไม่ซ้ำ

    ⚠️ ยามที่ต้องมีตั้งแต่แรกตามแผน: **รหัสที่ไม่มีในทะเบียนถูกทิ้งเงียบ ๆ** ไม่ใช่ส่งรหัสเปล่า
       ให้ผู้เล่าอ่าน. รอยเดิมคือ `I18N.t()` ที่คืนคีย์เปล่าเมื่อไม่มีคำแปล — จอพิมพ์
       `play.status_wary` ซึ่ง *แย่กว่าบั๊กเดิม*. รหัสเปล่า ๆ ในพรอมต์คือรูปเดียวกัน: ผู้เล่าจะเห็น
       `s7` แล้วเดาเอาเองว่ามันคืออะไร ซึ่งคือสิ่งที่กำแพงทั้งใบนี้พยายามห้าม.
    `valid=None` = ยังไม่ต้องกรอง (ผู้เรียกที่แค่อยากรู้ว่าการ์ดเขียนอะไรไว้ เช่นตัวเขียน/จอผู้เขียน)"""
    if not isinstance(prof, dict):
        return []
    out = []
    for s in (prof.get("secrets_known") or []) if isinstance(prof.get("secrets_known"), list) else []:
        sid = str(s).strip()
        if sid and sid not in out and (valid is None or sid in valid):
            out.append(sid)
    return out

def _secrets_shipped(db: Path) -> list:
    """ทะเบียนใบที่ *ถูกส่ง* จริงในเทิร์นนี้ — ตัวเลือกใบเดียวที่ทั้งบล็อกและการ์ดใช้ร่วมกัน

    🔑 ทำไมต้องเป็นฟังก์ชันเดียว: ถ้าบล็อกกับการ์ดเลือกคนละชุด การ์ดจะถือรหัสที่ไม่มีข้อความอยู่
       ในพรอมต์ = ผู้เล่าเห็น `s7` ลอย ๆ แล้วเดาเอาเองว่ามันคืออะไร ซึ่งคือสิ่งที่กำแพงทั้งใบนี้
       พยายามห้าม. กติกา "รหัสที่ไม่ได้ถูกส่ง = คนนั้นไม่รู้" เป็นทางที่ปลอดภัยเสมอ (รู้น้อยลง
       ไม่ใช่รู้มากขึ้น) และตรงกับ *"When in doubt, that character does NOT know"* ของกำแพงเดิม.

    ใหม่ก่อน: ความลับที่เพิ่งเกิดคือความลับที่เรื่องกำลังเดินอยู่บนมัน · ใบเก่าที่หลุดเพดาน
    ไม่ได้หายจากทะเบียน มันแค่ไม่ถูกพูดถึงในเทิร์นนี้.

    ⛔ จงใจ *ไม่* รับ "รหัสที่คนในฉากถืออยู่" มาเป็นตัวแปร: บล็อกนี้นั่งในหัวที่แช่ได้ และหัวที่
       เปลี่ยนตามว่าใครเดินเข้าห้อง คือหัวที่แช่ไม่ได้ (บทเรียน `cross_ref` ใน canon_freeze_key)."""
    ents = [e for e in load_secrets(db)["entries"] if str(e.get("text") or "").strip()]
    ents.sort(key=lambda e: (-(e.get("born_turn") if isinstance(e.get("born_turn"), int) else -1),
                             str(e.get("id"))))
    return ents[:SECRETS_PROMPT_MAX]

def shipped_secret_ids(db: Path) -> set:
    """รหัสที่พรอมต์เทิร์นนี้อธิบายไว้จริง — ยามที่การ์ดต้องผ่านก่อนได้ติดรหัส"""
    return {str(e.get("id")).strip() for e in _secrets_shipped(db)}

def format_secrets_block(db: Path) -> str:
    """ทะเบียนความลับ = ข้อความเต็มใบเดียว วางในหัวที่แช่ได้ ข้าง canon

    ว่าง = ไม่มีบล็อกเลย ไม่ใช่บล็อกว่าง — หัวข้อที่ไม่มีเนื้อคือค่าใช้จ่ายที่ไม่ซื้ออะไร
    (กติกาเดียวกับ `echo_guard_directive` ที่คืน "" ในเทิร์นแรก)."""
    ents = _secrets_shipped(db)
    if not ents:
        return ""
    rows = "\n".join(f"{str(e.get('id')).strip()}: {str(e.get('text')).strip()[:SECRET_TEXT_CHARS]}"
                      for e in ents)
    return ("[SECRET REGISTRY — classified facts in this world, by code. A character knows one ONLY "
            "if its code stands in their npc_profiles[].secrets_known. A code absent from that list "
            "means that character does NOT know it — there is no other place this is recorded.]\n"
            + rows)


def _load_npcs(db: Path) -> list:
    npc_dir = db / "NPCs"
    if not npc_dir.exists():
        return []
    pc_keys = pc_identity_keys(db)
    result = []
    for folder in sorted(npc_dir.iterdir()):
        if folder.is_dir():
            profile = load_json(folder / "Profile.json")
            rel     = load_json(folder / "Relationships.json")
            if profile and not is_pc_row(profile, pc_keys):
                result.append({**profile, "relationship": rel})
    return result

def load_index(db: Path) -> dict:
    """The one door onto a campaign's turn/clock ledger — and the place its calendar is healed.

    Repair-on-read rather than a migration pass: the same shape normalize_spine_days uses, for the
    same reason. An old save fixes itself the moment something actually looks at it, no campaign
    folder is rewritten on the author's behalf, and a campaign that is merely sitting in the list
    is never touched. ensure_calendar is idempotent and only fills a genuine gap, so this costs one
    small read on a save that has been healed already."""
    idx = load_json(db / "Index" / "Turn_Index.json")
    idx = idx or {"current_turn": 0, "current_date": "", "history": []}
    ensure_calendar(idx, (load_json(db / "Meta.json") or {}).get("created", ""))
    return idx

# ─── The clock debt the narration left behind (2026-08-24) ───────────────────────────────────────
# Its own file, and that is the whole design. The Tagger writes it from a background thread after
# the reply has already been sent; the next turn reads it on the request thread. Put it in
# Turn_Index.json and those two writers share a file — the shape that has cost this project a value
# more than once. Here each side owns its bytes outright, so neither can lose the other's write.
CLOCK_DEBT_FILE = "Clock_Debt.json"

def record_clock_debt(db: Path, minutes: int) -> int:
    """Owe `minutes` of story time from a narration that outran the clock. Returns the new total.
    Accumulates rather than replaces: two turns can both leave a debt before either is collected
    (a fast player, a slow Tagger), and the second must not erase the first."""
    minutes = int(minutes or 0)
    if minutes <= 0:
        return 0
    p = db / "Index" / CLOCK_DEBT_FILE
    cur = load_json(p) or {}
    try:    total = int(cur.get("minutes", 0) or 0) + minutes
    except (TypeError, ValueError): total = minutes
    total = max(0, min(NARR_DEBT_CAP_MIN, total))
    save_json(p, {"minutes": total})
    return total

def clock_debt(db: Path) -> int:
    """The outstanding debt, read only. Clearing is a separate act on purpose — a frozen/OOC turn
    passes no story time and so declines to spend it, and a debt cleared on a turn that never paid
    it is time the reader was promised and never got."""
    cur = load_json(db / "Index" / CLOCK_DEBT_FILE) or {}
    try:    return max(0, int(cur.get("minutes", 0) or 0))
    except (TypeError, ValueError): return 0

def clear_clock_debt(db: Path) -> None:
    """Called only once apply_pacing reports it actually spent the debt (last_debt_paid_min)."""
    save_json(db / "Index" / CLOCK_DEBT_FILE, {"minutes": 0})

# SPLIT ⇢ web/engine/migrate.py · Save migrators
from web.engine.migrate import (
    MIG_BACKUP_KEEP, SCHEMA_VERSION, _BACKUP_PARTS, _MIGRATORS, _backup_campaign, _campaign_schema,
    _migrate_v1_trust_scale, _migrate_v2_mature_layer, _migrate_v3_bonds_always, _migrate_v4_npc_stats,
    _migrate_v5_xp_pools, _migrate_v6_shared_body, _migrate_v7_body_meters, _prune_migration_backups,
    _register_migrator, migrate_on_load, seed_bond_shape, seed_intimate_shape, seed_mature_shape,
)

# ─── In-game time → engine/clock.py (GameClock extraction 2026-07-22) ────────
# The clock is its own subsystem now: state keys (game_day/game_clock/game_date) unchanged, but
# ALL writes go through clock_advance/clock_anchor (midnight hours carry into the day — the old
# in-app `% 1440` silently dropped that) and readers ask clock_day/ingame_*_str. apply_date is
# the per-turn Auditor entry (same name kept for call sites/tests).
# Base-rate pacing (2026-07-25): the engine — not the model — owns HOW MUCH time a turn costs.
# apply_pacing reads the Auditor's `pacing` label (observation/action/skip) and advances by a
# deterministic base rate; the old "model guesses integer hours" path stalled the clock for whole
# campaigns (54 turns → still Day 1 08:00) because scene-scale minutes rounded to zero.
from web.engine.clock import (
    CLOCK_START_MIN, COLLAPSE_HOURS, SKIP_GAP_HOURS, fmt_date, advance_date, clock_day, clock_minutes,
    absolute_minutes,
    clock_advance, clock_anchor, ingame_time_str, ingame_date_str,
    ensure_calendar, time_mode, day_counter, world_time_str, world_time_parts, daypart,
    world_time_line, set_story_start,
    date_source, DATE_BY_STORY,
    set_story_clock, clock_source, clock_settable,
    narration_debt, time_span_min, NARR_DEBT_CAP_MIN, parse_player_timeskip_ex,
    world_calendar, world_date_str, world_date_of, world_season_of, world_year_len, render_date,
    age_now, age_from_birth, age_from_start, days_to_birthday, year_len_of,
    TIME_MODE_CAL, TIME_MODE_REL, SLOT_EMPTY, TIME_ANCHORS, ANCHOR_ALIASES, time_label_min,
    apply_pacing as apply_date,
)

# SPLIT ⇢ web/engine/reference.py · Reference lookup: Wikipedia / Fandom / AniList for fan-fiction worlds
from web.engine.reference import (
    CODEX_RAW_CAP, REF_CHARS, REF_LOOKUP_CATS, REF_TIMEOUT, _ANILIST_Q, _FULL_SKIP_HEADINGS, _WIKI_UA,
    _anilist_extract, _fandom_extract, _fandom_extract_full, _fandom_parse_full, _fandom_parse_intro,
    _strip_fandom_full, _strip_fandom_html, format_reference, load_reference, reference_enabled, reference_lookup,
    reference_path, wiki_lookup,
)

# SPLIT ⇢ web/engine/recall.py · Timeline file, recall index, semantic rerank
from web.engine.recall import (
    EMBED_MODEL_DEFAULT, RERANK_CAP, RERANK_CAP_MAX, RERANK_SNIP, RERANK_TIMEOUT, RRF_C, SEM_CAP, SEM_FLOOR_DEFAULT,
    TRACKER_MARK, _ASCII_RE, _STOP, _THAI_RE, _cosine, _embed_one, _embedder_cache, _recall_snippet, _rerank_cap_for,
    _resolve_embedder, _rrf_fuse, _score_turns, _semantic_rank, _tokenize, _turn_snippet, build_query, get_embedder,
    get_recent_history, load_timeline, recall_block, recall_embed_text, recall_index_path, recall_vectors_path,
    rerank_recall, save_timeline, semantic_floor_for, store_recall_vector, strip_tracker_block, timeline_path,
    update_recall_index,
)

# SPLIT ⇢ web/engine/tagger.py · Tagger, reference worker, raw source reading
from web.engine.tagger import (
    CODEX_ALL_MAX, CODEX_ALL_RANK_ASK, CODEX_CAST_DEFAULT, CODEX_CAST_TARGET, CODEX_HARD_CAP, CODEX_REL_CAST_CAP,
    CODEX_TIERS, TAG_CAP, TAG_CATEGORIES, TAG_CONCEPT_BONUS, TAG_FUZZY_MIN, TAG_SCORE_CAP, TIME_JUDGE_TAIL_CH,
    TIME_JUDGE_TIMEOUT, _QSTOP_FINAL, _QSTOP_POLITE, _QSTOP_RE, _QSTOP_TOKENS, _TAG_STOP_TH, _apply_reference,
    _apply_tags_to_index, _chunk_text, _depth_for_tier, _ensure_ref_worker, _ensure_tag_worker, _faithful_tags,
    _index_lock, _is_tag_stop, _known_concepts, _norm_tag, _query_tags, _ref_lock, _ref_queue, _ref_worker,
    _ref_worker_lock, _ref_worker_started, _tag_queue, _tag_worker, _tag_worker_lock, _tag_worker_started, _tj_norm,
    call_tagger, enqueue_ref_lookup, enqueue_tag_job, harvest_auditor_tags, load_raw_source, raw_source_path,
    raw_sources_dir, resolve_source_ctx, save_raw_source, tag_aliases_path, tag_postings_path, time_judge_ask,
)
# SPLIT ⇢ web/engine/codex.py · Codex: build a world and cast from a source work
from web.engine.codex import (
    CODEX_CHUNK_CHARS, CODEX_DEEPEN_EXISTING_DEFAULT, CODEX_DEEPEN_ROUNDS, CODEX_DEEP_TIERS, CODEX_DEPTH,
    CODEX_DEPTH_DEFAULT, CODEX_SRC_TEXT_CAP, CODEX_TIMELINE_MAX, CODEX_TL_SPACING, CODEX_TL_START_GAP,
    CODEX_TL_TEXT_CAP, CODEX_WORLD_CHUNKS_PER_SUBJECT, CODEX_WORLD_CORE, CODEX_WORLD_PAGE_CHARS, CODEX_WORLD_TEXT_CAP,
    CODEX_WORLD_TOPICS, _CORE_PSYCHE_LISTS, _CORE_TOP_LISTS, _FANDOM_CHAR_CATS, _NON_CHAR_TITLE, _codex_chat,
    _codex_deepen_character, _codex_deepen_plan, _codex_discover_cast, _codex_discover_world_subjects,
    _codex_distill_character, _codex_distill_relations, _codex_distill_timeline, _codex_distill_world,
    _codex_fetch_timeline_text, _codex_fetch_world_text, _codex_full_roster, _codex_merge_core,
    _codex_research_character, _codex_world_facts, _codex_world_subjects_full, _fandom_category_members,
    _normalize_timeline, run_codex_build, run_codex_deepen_existing, run_codex_timeline,
)

# SPLIT ⇢ web/engine/spine.py · Schedule notes, story spine, premise
from web.engine.spine import (
    AUTHOR_SCHED_DAY_MAX, AUTHOR_SCHED_MAX, AUTHOR_SCHED_NOTE_CAP, AUTHOR_SCHED_RAW_TURNS, PHASE_DAY_BAND,
    SPINE_MAX_BEATS, SPINE_MAX_FEEDS, SPINE_MAX_WAKES, SPINE_PACE, SPINE_PACE_DEFAULT, SPINE_PHASES, SPINE_STATUSES,
    SPINE_TIERS, SPINE_WEIGHTS, _DAYNUM_RE, _EN_MONTHS, _ISO_RE, _SCHED_IMPACTS, _TH_MONTHS, _YEAR_RE, _beat_depth,
    _distill_schedule, _iso_or_none, _looks_like_calendar, _schedule_notes_text, _seed_new_spine_beats,
    _spine_claim_id, _spine_status, assign_phase_clocks, author_schedule_events, backfill_spine_days, beat_edges,
    date_to_due_day, enforce_graph_order, normalize_spine_days, parse_story_date, sanitize_spine_beat,
    schedule_is_fanfic, seed_timeline_events, spine_day_conflicts, story_date_precision, story_start_date,
    sync_live_spine_days,
)


# SPLIT ⇢ web/engine/showrunner.py · Plot, pressure, showrunner
from web.engine.showrunner import (
    PREMISE_FIRST_DAY_CAP, PREMISE_MIDPOINT_MAX, SHOWRUNNER_ARC_CAP, SR_FLOOR_DAYS, SR_LEDGER_KEEP,
    SR_PRESSURE_PER_RUN, SR_PRESSURE_START, SR_PRESSURE_TABLE, SR_SHIFT_PER_POINT, SR_SLEEP_AT, SR_VERDICTS,
    SR_VERDICTS_PER_RUN, SR_WAKE_AT, _PLOT_GEN, _PLOT_GEN_LOCK, _SR_STATUSES, _archived_event_ids,
    _archived_event_status, _ctx, _ensure_showrunner_worker, _plot_still_current, _pressure_of,
    _sanitize_event_updates, _sanitize_plot, _showrunner_queue, _showrunner_timeline_view, _showrunner_worker,
    _showrunner_worker_lock, _showrunner_worker_started, apply_showrunner_events, apply_verdicts, build_premise,
    bump_plot_generation, call_showrunner, director_note_block, enqueue_showrunner_job, load_plot, load_pressure,
    plot_generation, plot_path, premise_day_of, premise_rows, pressure_path, pressure_shifted_due, sanitize_verdicts,
    save_plot, save_pressure, showrunner_lang, showrunner_should_run, wake_latent_beats,
)
_CTX_TOKENS        = _ctx.PROVIDER_CTX      # per-provider fallback (per-MODEL table is _ctx.MODEL_CTX)
CTX_UNKNOWN_TOKENS = _ctx.UNKNOWN_TOKENS

# Chars per token for THIS engine's traffic. Thai costs far more tokens per character than
# English does; measured on real play here it lands near 1.6, not the 2.0 this used to assume
# — which silently under-counted every prompt by ~25%. Override via cfg["chars_per_token"]
# (an English-only campaign can safely raise it and get a bigger effective window).
CHARS_PER_TOKEN = 1.6        # (context window / unknown-model default now in engine/context.py)

# ─── Model calibration: measured, not assumed ────────────────────────────────
# CHARS_PER_TOKEN above is a guess about somebody else's tokenizer, and it has been wrong every
# time it was set by hand (2.0 → 1.6 → 2.2, against a real 2.3-2.5 measured on this campaign's
# Thai prose). Meanwhile every non-streaming reply carries the exact answer in `usage`. So the
# engine now learns the ratio from its own traffic and stops guessing.
#
# Deliberately NOT auto-adjusted: the context window. A wrong ratio only makes prompts slightly
# fat or lean, but a wrong window overflows mid-scene and costs the player a turn — so the
# largest prompt each model has actually accepted is recorded as evidence and reported, and
# raising the window stays a human decision (เจ้านาย set 128000 by hand for exactly this reason).
CALIB_PATH        = BASE / "Config" / "Model_Calibration.json"
CALIB_MIN_CALLS   = 20      # below this the sample is too small to trust over the default
CALIB_SAFETY      = 0.95    # use 95% of the measured ratio: under-estimating costs a little room,
                            # over-estimating overflows the window
CALIB_FLUSH_EVERY = 10      # write to disk every N calls, not every call (this runs on the turn path)
_calib_lock  = threading.Lock()
_calib: dict = None
_calib_dirty = 0

# ════════════════════════════════════════════════════════════════════════════
#  §10 · MODEL CALIBRATION & TELEMETRY
#       สอบเทียบโมเดล (ตัวอักษร/โทเคน) + บันทึกสถิติการใช้งานและเวลา
# ════════════════════════════════════════════════════════════════════════════
def _load_calib() -> dict:
    global _calib
    if _calib is None:
        _calib = load_json(CALIB_PATH) or {}
    return _calib

def record_model_usage(model: str, prompt_chars: int, prompt_tokens: int):
    """One measured call: accumulate totals per model, flushing to disk occasionally.

    Totals (not a running average) so the ratio is chars-per-token over ALL traffic, which is the
    figure the budgets actually need. Installed as the transport's usage sink at import time."""
    global _calib_dirty
    if not model or prompt_chars <= 0 or prompt_tokens <= 0:
        return
    try:
        with _calib_lock:
            c = _load_calib()
            m = c.setdefault(model, {"calls": 0, "chars": 0, "tokens": 0, "max_prompt_tokens_ok": 0})
            m["calls"]  += 1
            m["chars"]  += int(prompt_chars)
            m["tokens"] += int(prompt_tokens)
            # evidence for the context window: the biggest prompt this model has ACCEPTED
            m["max_prompt_tokens_ok"] = max(int(m.get("max_prompt_tokens_ok", 0)), int(prompt_tokens))
            m["chars_per_token"] = round(m["chars"] / max(1, m["tokens"]), 3)
            m["updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            _calib_dirty += 1
            if _calib_dirty >= CALIB_FLUSH_EVERY:
                _calib_dirty = 0
                save_json(CALIB_PATH, c)
    except Exception as e:
        _swallow("calib.record", e)                # accounting must never cost a turn

def calibrated_chars_per_token(model: str) -> float:
    """The measured ratio for this model, or 0.0 when there isn't enough evidence yet."""
    try:
        m = (_load_calib() or {}).get(model or "") or {}
        if int(m.get("calls", 0)) >= CALIB_MIN_CALLS and m.get("chars_per_token"):
            return float(m["chars_per_token"]) * CALIB_SAFETY
    except Exception as e:
        _swallow("calib.read", e)
    return 0.0

# SPLIT ⇢ web/engine/budget.py · Call timing, telemetry, context budgets, history window
from web.engine.budget import (
    CTX_DEMAND_GROWTH, CTX_DEMAND_MIN, CTX_FLOORS, CTX_HEADROOM, CTX_MIN_TOKENS, CTX_OUT_RESERVE, CTX_SHARES,
    CTX_TURN_OVERHEAD, CTX_TURN_SCAFFOLD, ENGINE_GEN, HISTORY_LIVE_FILL_DEFAULT, HISTORY_PROSE_TURNS_DEFAULT,
    HISTORY_SHOW_DEFAULT, RECALL_K_MAX, RECALL_K_MIN, RECALL_TELEMETRY_PATH, SHORT_RECALL_CHARS, TIMING_PATH,
    TIMING_RUN_HEADER, _TIMING_CTX, _auditor_recall_budget, _ctx_warned, _live_window_stats, _profiles, _screen_rows,
    _screen_slice, _warn_ctx_too_small, build_history, build_history_messages, chars_per_token_for, context_budgets,
    context_demand, context_window, history_budget_chars, history_prose_turns, history_show, normalize_payload,
    recall_ceiling_chars, recall_k_for, recency_budget_chars, recent_turns_for_screen, record_call_timing,
    record_recall_telemetry, timing_bind, timing_carry, timing_snapshot, turn_overhead_chars,
)

# SPLIT ⇢ web/engine/fold.py · Story summary, chapter fold, bond
from web.engine.fold import (
    BIO_BUDGET, BIO_FLOOR_NPC, BIO_PER_NPC, BOND_BUDGET, BOND_CHARS, BOND_EVERY_TURNS, BOND_MAX_TURNS, BOND_PER_NPC,
    BOND_TURN_CAP, SUMMARY_ACT_CHAPTERS, SUMMARY_ACT_CHARS, SUMMARY_CHAPTER_CHARS, SUMMARY_CHAPTER_TURNS,
    SUMMARY_TURN_CAP, _clip_bio, _ensure_fold_worker, _fold_call, _fold_call_json, _fold_queue, _fold_worker,
    _fold_worker_lock, _fold_worker_started, _npc_turns, _summary_covered_chapter, _summary_covered_turn,
    all_logged_turns, bond_path, enqueue_fold_job, fold_next_act, fold_next_chapter, fold_story_summary, format_bond,
    format_story_digest, format_story_digest_lines, get_last_scene, load_bond, load_story_summary, save_bond,
    save_story_summary, story_summary_path, update_bond, update_bonds,
)

# SPLIT ⇢ web/engine/directives.py · Narrator directives, tracker encoding
from web.engine.directives import (
    AUDITOR_DEADLINE, AWAY_CAST_MAX, AWAY_DO_CHARS, CARD_APPEARANCE_DIRECTIVE, CD_FAR_DAYS, CD_LABEL_CH, CD_MAX_ROWS,
    DEAD_CAST_DIRECTIVE, ECHO_GUARD_CHARS, ECHO_GUARD_DIRECTIVE, EVENT_INTAKE_DIRECTIVE, INNER_VOICE_DIRECTIVE,
    KNOWLEDGE_REVIEW_DIRECTIVE, KNOWLEDGE_WALL_DIRECTIVE, STORY_DATE_DIRECTIVE, UNCARDED_CAST_DIRECTIVE, UNSEEN_TAG,
    WHERE_TO_MAX, _REQUIRED, _auditor_user_fields, _away_cast, _needs_wanting, _pc_state_bits, _plan_step_of,
    _turn_ranges, card_appearance_directive, countdown_far_days, countdown_rows, countdown_span, dead_cast_directive,
    decode_most, echo_guard_directive, encode_most, event_intake_directive, get_stats, inner_voice_directive,
    knowledge_review_directive, knowledge_wall_directive, presence_since, previous_close, scene_present_ids,
    story_date_directive, uncarded_cast_directive, unwitnessed_turns, where_to_directive, world_when,
)

# SPLIT ⇢ web/engine/auditor.py · The Auditor call and its briefing
from web.engine.auditor import (
    BODY_R1_KEYS, NPC_LABEL_MOVES, _VERIFY_REQUIRED, body_label_mode, call_auditor, loc_label_mode, rel_label_mode,
    strip_round1_body, verify_narration,
)

# SPLIT ⇢ web/engine/labels.py · NPC / place / weather labels, plan author
from web.engine.labels import (
    CARD_LABEL_FIELDS, CARD_LANE_SECOND_PASS, CAST_FRESH_TURNS, CLIMATE_DEFAULT, CLIMATE_PRESETS, INTENT_LANE,
    KNOWLEDGE_LANE, LOC_KNOWN_MAX, NEW_CAST_MAX, NEW_CAST_RECUR_MAX, NEW_CAST_RECUR_TURNS, NPC_LABEL_MAX_NARRATION,
    NPC_LABEL_MAX_NPCS, PLAN_AUTHOR_BIO_CHARS, PLAN_AUTHOR_PER_TURN, PLAN_AUTHOR_RETRY, SCENE_PATH_MAX,
    SEASON_WEATHER, _has_walkable_plan, _is_npc_label, _known_location_names, _label_npc_id, _label_row_ids,
    _labels_to_card_rows, _npc_card_state, _npc_label_state, _npc_label_tables, _pc_body_state, _place_chain,
    _plan_author_targets, _recent_row_ids, _recurring_uncarded, _resolve_place_id, _scene_path_from, _season_of_iso,
    _would_cycle, apply_npc_labels, apply_plan_author, climate_of, location_line, npc_label_pass, npc_labels_prompt,
    npc_where, plan_author_pass, plan_author_prompt, scene_path, season_of, weather_of,
)

# SPLIT ⇢ web/engine/changes.py · Turn transaction, new cast, appearance and clothes
from web.engine.changes import (
    APPEAR_CAPS, DRESS_BARE, DRESS_MESS, DRESS_OPEN, DRESS_TIDY, OUTFIT_INIT, OUTFIT_SLOTS, OUTFIT_STATES,
    OUTFIT_UNDER, POSITION_CHARS, POSITION_MAX, _apply_appearance, _apply_needs, _apply_stats, _apply_transaction,
    _auditor_change_digest, _auditor_summary_view, _item_label, _new_cast_rows, _new_cast_slug, _outfit_of,
    appearance_cues, apply_changes, dress_state_of, purchase_guard,
)

# SPLIT ⇢ web/engine/body.py · Body record, sensitivity seeds, pools
from web.engine.body import (
    ACT_SENS_POINTS, BODY_SENS_INIT, BODY_SENS_NEUTRAL, BODY_SENS_POINTS, BODY_SENS_RENAMED, BOND_BRAKE_SPAN,
    BOND_FIELD_SCALE, BOND_MOVES, COERCED_SHAME_GAIN, COERCED_SUBMIT_GAIN, COERCED_TURN_CAP, COMPLY_BLOCKING,
    COMPLY_CONFLICT, COMPLY_COSTLY, COMPLY_DEFIANT, COMPLY_FEAR, COMPLY_GUARDED, COMPLY_LEANING, COMPLY_NORMAL,
    COMPLY_REFUSED, COMPLY_RELUCTANT, COMPLY_TENSE, COMPLY_WILLING, CONSENT_LABELS, CORRUPT_MOVES, DESIRE_STYLES,
    FEAR_MOVES, INTIMATE_INIT, LIKING_MOVES, MATURE_FORCE_DEFAULT, MATURE_FORCE_LEVELS, MINDBREAK_MOVES, POOL_LANES,
    POOL_MAX, POOL_SHAPE, REL_DEEP_INIT, REL_HI_AFF, REL_HI_FEAR, REL_LABEL_FIELDS, REL_LO_AFF, REL_LO_FEAR,
    REL_MOVES, REL_NEUTRAL, REL_NEUTRAL_START, REL_STAGES, REL_STAGE_CAP_BASE, SENS_BASE_SPREAD, SENS_BEST_WEIGHT,
    SENS_DULL_CHANCE, SENS_DULL_HI, SENS_DULL_LO, SENS_FROM_TEXT_HI, SENS_FROM_TEXT_LO, SENS_MULT_CEIL,
    SENS_MULT_FLOOR, SENS_NEG_WORDS, SENS_POS_WORDS, SENS_PROFILE_NONE, SENS_PROFILE_ONE, SENS_PROFILE_TWO,
    SENS_SHAPE_ODDS, SENS_STANDOUT_HI, SENS_STANDOUT_LO, SENS_TEXT_CUES, SEX_FEMALE, SEX_MALE, SEX_UNKNOWN,
    SHAME_BREAKS_AT, SHAME_DECAY_PER_DAY, SHAME_MOVES, SHAME_TO_MINDBREAK, SUBMIT_DECAY_PER_DAY, SUBMIT_MOVES,
    _SEX_WORDS_F, _SEX_WORDS_M, _pool_pct, _sens_text_fields, _sex_hit, body_sens_mult, body_sens_of, bond_step,
    coerced_gain, compliance_of, ensure_body_sens, ensure_sex, guess_sex, pool_cost, pool_gain, pool_mode, pools_of,
    roll_body_sens, sex_of,
)

# SPLIT ⇢ web/engine/status.py · Status bands, stages
from web.engine.status import (
    ACT_ALIASES, ACT_FAMILIAR_AT, ACT_KEYS, ACT_SIDES, AR_AFTER_PEAK, AR_DECAY_PER_HOUR, AR_HIGH, AR_LABELS, AR_MAX,
    AR_PEAK, AR_PEAK_SENTINEL, AR_REFRACTORY_DIV, AR_REFRACTORY_PEAK, AR_STIR, AR_WARM, BOND_BRAKED, BOND_DECAY_ABOVE,
    BOND_DECAY_FIELDS, BOND_DECAY_PER_DAY, CORRUPT_OPENLY_AT, CORRUPT_PUBLIC_AT, EXP_ALIASES, EXP_DEMAND, EXP_MAX,
    EXP_OVER_STEP, EXP_STEP, EXP_TRACKS, FEAR_DECAY_PER_DAY, FIN_ALIASES, FIN_KEYS, FIN_N_MAX, FIN_PEAK_MAX,
    FIN_SENS_POINTS, NPC_REFRACTORY_DEFAULT_MIN, OVERLEVEL_GAP, REL_DELTA_CAP_DEFAULT, RESENT_CUE_AT,
    RESENT_GROW_PER_DAY, RESENT_MAX, SENS_COLD_BELOW, SENS_EASY_AT, SENS_FINISH_XP, SENS_TIERS, SENS_TOUCH_XP,
    STAGE_BACK, STAGE_DESIRE_FLOOR, STAGE_HOLD, STAGE_MOVES, STAGE_UP, STATUS_ALL_NAMES, STATUS_ARROWS, STATUS_BANDS,
    STATUS_BAR_FIELDS, STATUS_COMBOS, _STATUS_FIELDS_OK, _cov, _f, _fin_count, _fin_named, _floor, _hi, _lo, _maxs,
    _mins, _move_delta, _name, _nm, _rows, ar_dials, ar_label, combo_is_mature, in_refractory, move_stage,
    npc_refractory_min, peak_refused, sensitivity_tier, stage_ceiling, stage_index, stage_next_name, status_band,
    status_bar_fields, status_combo, status_mode, status_words,
)
# SPLIT ⇢ web/engine/vox.py · Voice cues, acts ledger, finish
from web.engine.vox import (
    ACT_CUE_CAP, VOX_AFTERMATH_TURNS, VOX_CONTACT_FAMILY, VOX_CUE_CAP, VOX_LADDER_NOTE, VOX_MELODIC_NOTE,
    VOX_MOD_ORDER, VOX_MOD_STATUS, VOX_MUFFLERS, VOX_TIMBRE, VOX_TIMBRE_ORDER, _act_cue_lane, _act_participants,
    _acts_named, _acts_with_names, _apply_acts, _apply_experience, _bump_act, _deep_tracked, _exp_tracks_named,
    _ledger_partners, _npc_display, _partner_id, _pc_status_and_posture, _resolves, _spend_lanes, acts_count,
    acts_mode, acts_of, voice_timbre, vox_ladder_cue, vox_mode, vox_modifier, vox_scene_cues, vox_state,
)

# SPLIT ⇢ web/engine/arousal.py · Sensitivity gain, arousal
from web.engine.arousal import (
    FAKE_PEAK_GRACE_X, FAKE_SUBMIT_AT, NEED_INIT, NEED_METERS, NEED_PANEL_TAGS, NEED_RETIRED, NEED_TAGS_ALL,
    NPC_NOW_INIT, NPC_PEAK_NOTE, NPC_PEAK_RUNGS, _apply_finish, _apply_touch_sens, _npc_rel, arousal_step,
    finish_summary, fold_body_into, need_live, npc_now, overstim_due, peak_blanked, peak_faked, peak_rung, sens_gain,
)

# SPLIT ⇢ web/engine/intimacy.py · NPC body tick, intimacy, bonds, deep relations
from web.engine.intimacy import (
    CORRUPT_LIKING_BOOST, DESIRE_PEAK_XP, GATE_COND_MAX, GATE_TEXT_MAX, MATURE_ONLY_AXES, NPC_CUE_CAP,
    NPC_CUE_TURN_CAP, PEAK_DIRECTIVE, _MATURE_COMBO_KEYS, _NPC_CUE_RANK, _apply_rel_deep, _gate_block, _label_rungs,
    _npc_cue_rank, corrupt_liking_scale, corruption_cues, corruption_effects, corruption_of, desire_from_peak,
    fear_cap_of, force_level, gate_apply_hits, gate_conds, gate_locked, gate_open, gates_of, intimate_path,
    load_intimate, mature_axes, mature_on, peak_directive, rank_npc_cues, tick_bonds, tick_intimacy, tick_npc_bodies,
    tick_npc_body,
)

# SPLIT ⇢ web/engine/needs.py · Status effects, needs, vitals
from web.engine.needs import (
    HP_CRIT, HP_WAKE, HP_WEAK, MARKET_NOTES_CAP, NEED_ACTS, NEED_BANDS, NEED_DRAIN_PER_HOUR, NEED_HARM,
    NEED_PRESSURE_FROM, NEED_PRESSURE_HARM, NEED_RELIEF, PAIN_BY_SEVERITY, PAIN_WEIGHT, PC_MOOD_CHARS, SKIP_CARE_DAYS,
    SKIP_CARE_MEAL, SKIP_CARE_MEALS, STATUS_DRAIN, STATUS_FX_MAX, STATUS_HEAL_DAYS, STATUS_HEAL_MIN,
    STATUS_NO_SELF_HEAL, STATUS_SEVERITY, STATUS_TYPES, UNCON_ID, VITAL_BANDS, VITAL_FILES, VITAL_REGEN_PER_HOUR,
    _apply_status_updates, _axis, _code, _floor, _fx_entries, _fx_str, _meal_minutes, _need_pressure_rate, _rows,
    _tbl, _th, _where, apply_body_needs, hp_condition_cues, need_label, needs_walk, pain_now, spend_effort_on_needs,
    tick_needs, tick_npc_needs, tick_statuses, tick_vitals, wake_from_collapse,
)

# SPLIT ⇢ web/engine/canon.py · Inventory, knowledge, world time, worldbook, canon block
from web.engine.canon import (
    BIOME_ENCOUNTERS, CANON_MOVE_HEAD, CANON_MOVE_MAX, CANON_PIN_RATIO, CANON_PIN_TOPICS, CANON_RECENT_RATIO,
    CANON_REJECT_LOG, CANON_REJECT_RULES, CANON_RULEISH, CANON_SAME_FACT, ENC_CAP, ENC_COOLDOWN, LOC_CAN_HINT,
    LOC_CAN_MAX, LOC_CAN_TAG_LEN, NEED_AFFORD, PROVISIONAL_CAP, WORLDBOOK_CAP, _CANON_NOW, _CANON_TIME,
    _apply_currency, _apply_inventory, _apply_law, _apply_world_time, _canon_norm, _canon_score, _canon_similar,
    _cap_worldbook, _clean_can, _inv_key, _inv_qty, _merge_can, _next_wb_num, _pregame_transcript, _slug,
    add_canon_entries, add_provisional, apply_canon, apply_canon_review, apply_knowledge, apply_setup, apply_world,
    canon_freeze_key, canon_reject_reason, compile_worldbook, fact_text, fact_turn, format_canon, load_provisional,
    load_worldbook, log_canon_rejected, promote_and_expire_provisional, render_canon, render_provisional,
    roll_encounter, save_provisional, save_worldbook, stable_head_block, update_canon_entry,
)

# SPLIT ⇢ web/engine/location.py · Location, routine, scene presence
from web.engine.location import (
    ROUTINE_HABIT_CH, ROUTINE_MAX, ROUTINE_PARTS, SCENE_PRESENCE_TURNS, _TODO_STATE_LIKE_RE, _ancestors,
    _away_minutes, _can_answered, _clean_routine, _current_place_row, _gap_scale_hint, _human_gap, _in_scene_ids,
    _room_can, _routine_answered, _routine_feed, apply_loc_can, apply_location, apply_routine, asleep_now,
    best_place_for, fmt_away, in_scene_during, in_scene_now, nearest_place_for, npc_plan_nudges, npc_row_turn,
    relevant_npcs, routine_habit, where_hint, where_hints_for,
)

# SPLIT ⇢ web/engine/npcs.py · NPC to-do clock, applying NPC changes
from web.engine.npcs import (
    EVENT_BURST_CAP, NPC_MENTION_MIN, NPC_WHERE_CHARS, PC_KEY_STRIP, PLAN_BLOCKED_GIVE_UP, PLAN_DONE_KEEP,
    PLAN_MIN_STEPS, PLAN_REASON_MIN, PLAN_STEP_MIN_CAP, PRESENT_TRUE, TODO_CHARS, TODO_DONE_KEEP, TODO_LOG_KEEP,
    TODO_MAX, TODO_PROMPT_MAX, TODO_REASON_CHARS, TODO_SPILL_KEEP, TODO_STATES, TODO_STEP_MAX, _PLAN_PASSIVE_RE,
    _PLAN_SCALES, _PLAN_SCALE_ALIAS, _TODO_STATE_ALIAS, _mention_forms, _near_keys, _norm_name, _npc_identity_map,
    _npc_mention_index, _npcs_mentioned, _plan_meta_at, _plan_min_of, _plan_scale_of, _plan_steps, _rel_score,
    _resolve_npc_id, _retire_plan, _todo_cost, _todo_file_done, _todo_file_spill, _todo_intake, _todo_key,
    _todo_meta_at, _todo_meta_clean, _todo_meta_new, _todo_meta_set, _todo_meta_sync, _todo_stamp, _todo_state_of,
    _todo_steps, apply_npcs, drop_pc_profiles, enrich_npc_profiles, force_named_npcs, force_present_npcs,
    known_cast_digest, npc_todo_now, pc_identity_keys, plan_budget_of, presence_reported, row_present,
    skip_release_all, tick_plan_clock, tick_todo_clock,
)

# SPLIT ⇢ web/engine/events.py · Events and due beats
from web.engine.events import (
    EVENT_DUE_DIRECTIVE, EVENT_DUE_GRACE_DAYS, EVENT_MIN_PER_DAY, EVENT_PASSED_DIRECTIVE, NEWS_AMBIENT, NEWS_DIRECT,
    NEWS_DISTANT, _DUE_IN_UNIT_MIN, _NEWS_LINE, _due_in_min, _events_view, _name_hits, _set_event_due, apply_events,
    beat_announced_day, beat_announced_days, beat_announced_min, beat_chase_gap_min, event_due_cues,
    event_due_directive, event_due_min, event_news_tier, tick_events,
)

# SPLIT ⇢ web/engine/narrate.py · Point of view, prose cleaning, the narrate call
from web.engine.narrate import (
    DASH_CHAIN_AT, NARRATE_FREQ_PENALTY_DEFAULT, NARRATION_MODES, REPEAT_CLOSE_MIN, REPEAT_CLOSE_RATIO,
    V2_WORN_MIN_TURNS, WORN_MAX_LEN, WORN_MAX_PHRASES, WORN_MAX_TOTAL, WORN_MIN_TURNS, WORN_SAME_GROOVE,
    WORN_SEED_CHARS, WORN_WINDOW, _DASH, _DASH_RE, _DLG_POLL_MARK, _POLL_MARK, _POV_HONORIFIC, _POV_QUOTE,
    _WORN_PUNCT, _age_cal, _closer_span, _expand_groove, _is_nextmove_poll, _repeat_key, _same_groove, _strip_ws,
    age_display, age_display_for, birthday_row, dedupe_repeated_closers, encode_play_tracker, format_pc_profile,
    narrate, narrate_freq_penalty, narrate_worn_ban, narration_mode_directive, neutralize_closing_poll_history,
    neutralize_closing_poll_prose, neutralize_pov_history, neutralize_pov_prose, normalize_dash_history,
    normalize_dash_prose, pov_short_name, strip_bio_age, strip_dialogue_polls, strip_dialogue_polls_history,
    worn_ban_block, worn_phrases,
)

# SPLIT ⇢ web/engine/build_modes.py · Turn log and the v1 world / character build modes
from web.engine.build_modes import (
    BUILD_MODES, BUILD_RECALL_FLOOR, BUILD_RECALL_MIN_DOCS, BUILD_SNAP_MAX, PC_REL_ID, _APPEARANCE_PARTS, _BIO_LABELS,
    _BIO_SECTION_CAP, _BUILD_AUDITOR_PROMPT, _BUILD_LOG_LABEL, _BUILD_NARRATOR_PROMPT, _CROSS_MODE_LABEL,
    _LEGACY_SPLIT, _SCAR_PARTS, _SPINE_REFUSE_TEXT, _TRACKER_KEYS, _adopt_canon_pc, _author_locked, _build_canon_md,
    _build_cross_messages, _build_snap_base, _build_targets, _build_totals, _cap, _compose_bio, _core_zones,
    _empty_char_ledger, _empty_world_ledger, _label_row, _legacy_minus_parts, _make_fallback, _merge_build_zone,
    _pc_wall_upserts, _relevant_slice, _render_appearance, _scar_text, _tracker_terms, _write_build_txt,
    append_build_turn, apply_char_build, apply_plot_build, apply_scar_add, apply_world_build, build_auditor,
    build_cross_recall, build_hist_path, build_narrator_stream, build_root, build_self_recall, build_turn_no,
    char_build_context, encode_char_tracker, encode_plot_tracker, encode_world_tracker, list_build_snapshots,
    load_build_history, log_turn, pc_build_context, plot_build_context, pop_build_snapshot, push_build_snapshot,
    recent_build, spine_report_note, strip_author_zones, wingman_world_context, world_build_context,
    write_char_build_txt, write_turn_txt, write_world_build_txt,
)

# SPLIT ⇢ web/routes/build.py · Routes: build modes, author_endpoint
from web.routes.build import (
    api_build_edit, api_build_history, api_build_send, api_build_undo, author_endpoint,
)

# SPLIT ⇢ web/routes/pages.py · Routes: pages and settings
from web.routes.pages import (
    PP_APP, UI_THEMES, api_detect, api_narration_mode, api_save_settings, api_settings, api_ui_theme, api_version,
    game, index, loading, pulsar, setup, ui_theme,
)

# SPLIT ⇢ web/engine/campaigns.py · Campaign folders, sizes, meta, effective settings
from web.engine.campaigns import (
    CAMPAIGN_CFG_KEYS, CAMPAIGN_NAME_MAX, CAMPAIGN_SIZE_CACHE, PC_INIT_LAYERS, TEST_CAMPAIGN_MARKER,
    _CAMPAIGN_SIZE_GEN, _CAMPAIGN_SIZE_JOBS, _CAMPAIGN_SIZE_LOCK, _WIN_FORBIDDEN, _WIN_RESERVED, _campaign_path,
    _campaign_size_worker, _campaign_stats, _init_campaign, _is_test_campaign, _measure_campaign_size,
    _size_cache_read, _size_cache_write, campaign_meta_path, campaign_name_reason, campaign_size_cached,
    campaign_size_copy, campaign_size_forget, campaign_size_refresh, campaign_size_rekey, campaign_size_start,
    campaigns_root, date_display_earned, effective_cfg, list_campaign_folders, load_campaign_meta, save_campaign_meta,
)

# SPLIT ⇢ web/engine/snapshots.py · Snapshots, epoch, play baseline, author scope
from web.engine.snapshots import (
    RUNNING, _hold, _recover_first, _recover_locked, _recovered, _running, take_recovered,
    AUTHOR_EXTS, AUTHOR_LOG, AUTHOR_SCOPE, AUTHOR_SCOPE_V2, CANON_LAYERS, DURABLE_ALLOWED, DURABLE_DIR, EPOCH_FILE,
    PLAY_BASELINE_DIR, SNAP_DERIVED, SNAP_DIR, SNAP_KEEP_OUT, SNAP_MAX, _AuthorWriteUnreadable, _CAMP_LOCKS,
    _CAMP_LOCKS_LOCK, _baseline_root, _restore_snapshot_locked, _snap_copy, _snap_ignore_tmp, _snap_root,
    _snap_skip_derived, _trim_recall, _v2_not_yet, author_scope, baseline_exists, bench_capture_path,
    bench_capture_write, bg_ticket, bg_write_guard, bump_epoch, campaign_lock, capture_play_baseline, is_v2_save,
    list_snapshots, read_epoch, recover_turn, restore_snapshot, snapshot_turn, turn_close, turn_open,
)

# SPLIT ⇢ web/engine/v2host.py · V2Host: what web/v2 asks of the app; the v2 turn stream
from web.engine.v2host import (
    _FAR_OUT, V2Host, V2_AUDITOR_BUDGET, V2_AUDITOR_TIMEOUT, V2_NARR_FIRST, V2_RECALL_CHARS, v2_blocked, v2_send, v2_stream,
)


# SPLIT ⇢ web/routes/v2.py · Routes: /api/v2/*
from web.routes.v2 import (
    _wingman_v2_bp, api_v2_clock, api_v2_continue, api_v2_cosmos_raster, api_v2_cosmos_screen, api_v2_death_choice,
    api_v2_inner_voice, api_v2_inner_voice_get, api_v2_map, api_v2_mature, api_v2_modes, api_v2_news,
    api_v2_news_seen, _WL_JOBS, api_v2_worldline, api_v2_worldline_act, api_v2_worldline_build, api_v2_npc, api_v2_npcs, api_v2_pc_body, api_v2_quests, api_v2_quests_act, api_v2_rail, api_v2_realm, api_v2_rules,
    api_v2_skip_choice, api_v2_sneak_choice, api_v2_sneak_held, api_v2_unreadable, api_v2_unreadable_fix,
    api_v2_voice_style,
)


# SPLIT ⇢ web/engine/author.py · Author log, story start, cover, wipe
from web.engine.author import (
    AuthorTurnInFlight, START_DIR, START_KEEP, START_META, _author_apply_entry, _author_dirs, _author_entries,
    _author_files, _blank_npc_layer, _blank_pc_layer, _cover_put, _cover_take, _leaf_diff, _present_ids_last_turn,
    _reset_vitals_besteffort, _wipe_build_mode, _wipe_play_layer, author_log_path, author_recording, author_seq_now,
    author_write, capture_start, read_author_log, replay_author_log, restore_play_baseline, restore_start,
    seed_secret_to_present, snapshot_author_cut, start_root, v2_begin, v2_status,
)

# SPLIT ⇢ web/routes/campaigns.py · Routes: campaign list / create / codex / branch / select
from web.routes.campaigns import (
    BRANCH_FILE, _branch_entry, _branch_order, _codex_job_end, _codex_job_start, _codex_jobs, _codex_jobs_lock,
    _codex_probe_cache, _codex_probe_lock, _copy_recall_trimmed, _copy_state, _is_branch_folder, _is_branch_trunk,
    _migrate_branch_entry, _rekey_branch_tree, _reparent_branch_children, _unique_branch_name, _unique_copy_name,
    _write_branch_meta, api_branch_create, api_branch_delete, api_branches, api_campaigns_create,
    api_campaigns_delete, api_campaigns_duplicate, api_campaigns_list, api_campaigns_rename, api_campaigns_select,
    api_codex_build, api_codex_deepen, api_codex_probe, api_codex_stop, branch_entry_path, branch_root_name,
    create_branch, delete_branch,
)

# SPLIT ⇢ web/routes/meta.py · Routes: page drafts, meta, showrunner, calendar
from web.routes.meta import (
    PP_PAGE_COVER_EXTS, PP_PAGE_SYNOPSIS_MAX, UPCOMING_MAX, _climate_view, _opening_text, _pp_cover_name,
    _pp_page_dir, api_campaign_calendar, api_campaign_calendar_save, api_campaign_climate, api_campaign_mature,
    api_campaign_mature_save, api_campaign_meta, api_campaign_meta_save, api_campaign_narrator_audit,
    api_campaign_narrator_audit_save, api_campaign_reference, api_campaign_reference_save, api_campaign_showrunner,
    api_campaign_showrunner_save, upcoming_events,
)

# SPLIT ⇢ web/engine/translate.py · Narration language, campaign translation
from web.engine.translate import (
    LANG_PIN_TURNS, TRANSLATE_BATCH_CHARS, TRANSLATE_LANGS, TRANSLATE_MAX_CHARS, TRANSLATE_SKIP_KEYS, _PLAYER_TXT_RE,
    _THAI_CHAR_RE, _TRANSLATE_JOBS, _TRANSLATE_LOCK, _build_lang_inputs, _canon_files, _has_foreign_script,
    _lang_pin_inputs, _needs_translation, _resign_canon, _set_by_path, _translate_backup, _translate_build_glossary,
    _translate_finish, _translate_name_seeds, _translate_plan, _translate_run, _translate_strings, _walk_translatable,
    api_campaign_language, api_campaign_language_save, api_campaign_translate, auto_pin_lang, auto_pin_lang_build,
    narration_lang,
)

# SPLIT ⇢ web/routes/npcs.py · Routes: drafts, NPC list, NPC sheet, secrets
from web.routes.npcs import (
    STAT_WRITE_DEST, STAT_WRITE_GROUPS, api_character_setting, api_character_setting_save, api_npc_life_save,
    api_npc_secrets_save, api_npc_sex_save, api_npc_sheet, api_npc_stats_save, api_npc_timbre_save, api_npcs,
    api_recall_status, api_secrets_list, api_secrets_save, api_world_setting, api_world_setting_save, stat_write_axes,
)

# SPLIT ⇢ web/routes/drafts.py · Routes: PC card, opening, cover, keys, model switch
from web.routes.drafts import (
    _dominant_lang, _lang_directive, _pc_card, _safe_name, _when_card, api_campaign_cover, api_campaign_cover_save,
    api_campaign_summarize, api_keys_delete, api_keys_list, api_keys_rename, api_keys_save, api_maincharacter_setting,
    api_maincharacter_setting_save, api_opening_generate, api_opening_setting, api_opening_setting_save,
    api_switch_model, keys_dir,
)

# SPLIT ⇢ web/routes/manage.py · Routes: reset, world lock, share, import, health
from web.routes.manage import (
    SHARE_EXT, SHARE_FORMAT, SHARE_MANIFEST, SHARE_MAX_BYTES, SHARE_MAX_MEMBERS, SHARE_PARTS, SHARE_PREFIX,
    _SHARE_CORE_FILES, _SHARE_DIR_PART, _ping, _reset_character_v1, _reset_character_v2, _share_counts, _share_flags,
    _share_folder_name, _share_part_for, _share_scan, _unique_import_name, api_ai_health, api_browse,
    api_campaigns_import, api_campaigns_import_peek, api_campaigns_reset, api_campaigns_reset_character,
    api_campaigns_reset_play, api_campaigns_reset_plot, api_campaigns_reset_world, api_check, api_share_export,
    api_share_preview, api_world_lock, api_world_lock_info, build_share_bundle, install_share_bundle, share_preview,
)

# SPLIT ⇢ web/engine/turnpipe.py · The v1 turn pipe
from web.engine.turnpipe import (
    PAUSE_NEUTRALIZE, TURN_INFLIGHT_TTL, _apply_turn, _apply_turn_inner, _author_turn_in_flight,
    _build_narrator_context, _claim_turn, _release_turn, _release_unhandled_turn_claim, _run_command_phase,
    _turn_inflight, _turn_inflight_lock,
)

# SPLIT ⇢ web/routes/play.py · Routes: send, history, schedule, spine, play begin, undo
from web.routes.play import (
    _int_arg, _premise_blocked, _propagate_text_edit, _rewrite_turn_txt, _schedule_rows_view, _spine_rows_view,
    _undo_target, api_edit, api_history, api_play_begin, api_play_status, api_plot_spine_get, api_plot_spine_post,
    api_premise_save, api_premise_scan, api_schedule_get, api_schedule_save, api_schedule_scan, api_send, api_state,
    api_tracker, api_undo, apply_spine_upsert, rewind_keepable,
)


# SPLIT ⇢ web/engine/skill.py · Skill seeds, voice status, PC timbre
from web.engine.skill import (
    SKILL_BANDS, SKILL_FIN_CHANNEL, SKILL_NEG_WINDOW, SKILL_NEG_WORDS, SKILL_SEED_CEIL, SKILL_SEED_CHANNELS,
    SKILL_SHEET_TIERS, SKILL_VIRGIN_CUES, VOICE_DIRECTIVE, VOX_OFFER_N, VOX_POOL_NOTE, VOX_POOL_OF_STATUS,
    VOX_POOL_SOUNDS, VOX_RECENT_CAP, _assert_status_names_free, _skill_text_fields, _skill_tier_from_text, acts_grade,
    api_pc_timbre, ensure_skill_seed, pc_voice_timbre, roll_skill_seed, skill_band, skill_count, skill_seed_of,
    skill_top, voice_directive, vox_offer, vox_pool_suffix, vox_status_of,
)
