"""NPC / place / weather labels, plan author

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import copy
import hashlib
import json
from web.engine.clock import TIME_MODE_CAL
from web.engine.clock import absolute_minutes
from web.engine.clock import ingame_date_str
from web.engine.clock import ingame_time_str
from web.engine.clock import world_calendar
from web.engine.clock import world_season_of
from web.engine.storage import read_prompt
from web.engine._host import H

# ── moved code ──
def _npc_label_tables() -> dict:
    """Which words each label field accepts, keyed by the label name the model sends.

    💥 DERIVED from REL_LABEL_FIELDS rather than typed out again, and that is the whole point of
    this function existing. The hand-written version listed the six original fields and was never
    touched when v5 added four more, so `liking/submission/shame/mindbreak` had no seat here — and
    a field with no seat fails the `bool(table)` test below, i.e. EVERY label for those four axes
    was rejected. Measured across 975 logged turns before the fix: the model sent submission_move
    294 times, shame_move 189, mindbreak_move 112, liking_move 314, and all four sat at their
    starting value in all 16 characters across all 10 campaigns, while the six fields that DID
    have a seat moved normally. The split was exact, with no exception either way.

    So the registry is now single-source: adding an axis to REL_LABEL_FIELDS admits its label here
    automatically, and the only entries written by hand are the two that are not bond axes at all
    (the stage ladder and the arousal meter, which live in move_stage and arousal_step).
    `npc_axes_test` E-group asserts the derivation itself, so a future axis cannot repeat this."""
    t = {key: table for (key, _base, table) in H.REL_LABEL_FIELDS.values()}
    t["stage_move"]   = H.STAGE_MOVES
    t["arousal_move"] = H.AR_LABELS
    return t

def _is_npc_label(field: str, raw) -> bool:
    """Is `raw` a label this field actually accepts? Guards against the failure the sweep caught in
    the wild: the model once answered stage_move with the NAME of a rung ("เลยเถิด") instead of a
    request word, and a silently-ignored value looks exactly like a turn that moved nothing.

    🩸 That last sentence described this function's OWN bug for the six days v5 was live — see
    _npc_label_tables. A guard that rejects a field it simply does not know about is indistinguish-
    able, from every direction, from a model that never answered."""
    s = str(raw or "").strip()
    if not s:
        return False
    table = _npc_label_tables().get(field)
    return bool(table) and (s in table or s.lower() in table)
# ── ลู่ของการ์ด · เจ้านายเคาะ ⑥⑦ 2026-08-22 ────────────────────────────────────────────────
# CONSTANTS, not cfg keys, and that is the whole point: กฎ ① says no thirty-fourth switch. เจ้านาย
# asked for intent/knowledge to be comparable both ways (⑦) — that is an experiment run by editing
# this line and replaying turns, not a control anyone can leave half-flipped in a live campaign.
CARD_LANE_SECOND_PASS = True    # ⑥ mood/goal/plan/todo/present/consent are the second pass's job
INTENT_LANE           = "second"  # "first" = usable this turn | "second" = decided after the scene
KNOWLEDGE_LANE        = "second"  # same choice, same trade: in-time vs better-informed

NPC_LABEL_MAX_NARRATION = 4000       # same clip the verify pass uses — a turn's prose, not a novel
NPC_LABEL_MAX_NPCS      = 6          # a scene, not the whole cast; cost stays bounded by the scene
LOC_KNOWN_MAX           = 24         # names offered back for reuse; a map, not the whole gazetteer

def npc_labels_prompt(mature: bool = False) -> str:
    """The second pass's system prompt: the base axes, plus the mature ones only where they run.

    Split out of one file on 2026-08-14 for the same reason `core_prompt` splits Core/ from Mature/:
    switched off, the campaign does not merely have its answers dropped — the model is never taught
    the labels, so it cannot spend a turn's attention offering them. That matters more here than
    anywhere else, because this pass is asked ONE question ("what moved?") and the field list IS
    the question. Measured: the base file is ~2,950 characters shorter, paid on every turn of every
    non-mature campaign.

    The paired half is `_npc_label_state`, which stops sending those fields' BEFORE values, and the
    backstop is `mature_axes` inside _apply_rel_deep — a label that arrives anyway is ignored."""
    base = read_prompt(H.PROMPTS / "Auditor" / "NpcLabels.txt")
    if not mature:
        return base
    extra = H.PROMPTS / "Auditor" / "NpcLabels_Mature.txt"
    return base + (" " + read_prompt(extra) if extra.exists() else "")

def _npc_label_state(rel: dict, prof: dict, mature: bool = False) -> dict:
    """The one-line 'before' picture of a character that the second pass reasons from.

    `stage_next` is here rather than in the prompt because the ladder is the ENGINE's (move_stage
    owns its length and its ceiling); a prompt that spells the rungs out is a second copy that goes
    stale the moment either changes, which is precisely what happened.

    `outfit` ships the SLOTS, not the derived dress label. The bar the main Auditor reads carries
    only `dr:ยับเยิน`, and that label is lossy — top:removed with the underwear still on and
    top:displaced both produce it. Asked to report clothing from that alone, the model reconstructs
    slots that merely agree with the label, which is how a character who had been undressed came
    back one rung dressed on the next turn with nothing in the prose putting it back on."""
    body = H.npc_now(prof) if isinstance(prof, dict) else H.npc_now({})
    st = {"trust":      int(rel.get("trust", H.REL_NEUTRAL) or 0),
          "affection":  int(rel.get("affection", H.REL_NEUTRAL) or 0),
          "desire":     int(rel.get("desire", 0) or 0),
          "fear":       int(rel.get("fear", 0) or 0),
          # v5 axes, sent as the BEFORE picture like every other value here. The model is being
          # asked what moved, and it cannot tell without knowing where things stood — the same
          # reason trust/affection/desire/fear are on this line.
          "liking":     int(rel.get("liking", H.REL_NEUTRAL) or 0),
          "stage":      str(rel.get("stage") or H.REL_STAGES[0]),
          "stage_next": H.stage_next_name(rel, mature),
          "consent":    str(rel.get("consent") or ""),
          "boundaries": list(rel.get("boundaries") or [])[:4],
          "outfit":     dict(body.get("outfit") or {}),
          "posture":    str(body.get("posture") or "")}
    # The mature half of the picture. Withheld with the layer off — and withheld HERE, not merely
    # dropped on the way back in, because a "before" value is what makes the matching move sayable
    # at all: a model told `submission:0` has been invited to move it. The paired half of this gate
    # is the prompt itself (npc_label_pass appends the mature field definitions only when they
    # apply), so with the switch off the model is neither shown these numbers nor taught the labels.
    if mature:
        st["arousal"]    = int(body.get("arousal", 0) or 0)
        st["submission"] = int(rel.get("submission", 0) or 0)
        st["shame"]      = int(rel.get("shame", 0) or 0)
        st["mindbreak"]  = int(rel.get("mindbreak", 0) or 0)
        st["corruption"] = int(rel.get("corruption", 0) or 0)
    return st

def _pc_body_state(db: Path) -> dict:
    """The PC's half of the same picture. The visible layer is not a mature-layer field and the PC
    has no bond row, so it travels on its own key rather than inside `npcs`."""
    phys = H.load_json(db / "PC" / "01_Physical.json")
    if not isinstance(phys, dict):
        phys = {}
    return {"outfit":     H._outfit_of(phys),
            "posture":    str(phys.get("posture") or ""),
            "removed_at": str(phys.get("removed_at") or "")}

# ─── Climate: season from the calendar, weather from the engine (2026-08-21) ─────────────────────
# Two fields the world never had, and they are owned very differently.
#
# SEASON is derivable: a date plus the world's own division of the year gives exactly one answer,
# so nothing stores "it is winter now" — that would be the parallel number this project keeps
# getting burned by (due_day, story_start_date, an age written into a description).
#
# WEATHER is NOT derivable, and that is the trap. The obvious design — let the Narrator mention
# rain and have the Auditor write it down — is precisely the shape that failed for `location`:
# measured over 56 real turns, 45 of them had nobody fill the field in, and the stale value went on
# being fed to the Narrator every turn. So the engine owns a BASE weather it can always answer:
# deterministic in (campaign, day), stable for a whole day, drawn from the season's own table. The
# story can override it when a storm matters to the plot, and the override EXPIRES back to the base.
# Nothing can leave it blank, and nothing can leave it stuck.
CLIMATE_PRESETS = {
    # code → ordered seasons, each starting on (month, day) and running until the next one starts
    "temperate4": [("spr", 3, 1), ("sum", 6, 1), ("aut", 9, 1), ("win", 12, 1)],
    "tropical3":  [("hot", 3, 1), ("rain", 6, 1), ("cool", 11, 1)],
    "dry2":       [("wet", 5, 1), ("dry", 11, 1)],
    "none":       [],                       # a world where the word means nothing: a ship, deep space
}
CLIMATE_DEFAULT = "none"     # never guess a climate; an unset world says "-" until someone says so

# Per-season weather tables. Ordinary weather is common on purpose — a world where it storms every
# third day is not a world, it is a weather report.
SEASON_WEATHER = {
    "spr":  ["clear", "clear", "cloudy", "rain", "windy", "clear"],
    "sum":  ["clear", "clear", "hot", "hot", "cloudy", "storm"],
    "aut":  ["clear", "cloudy", "cloudy", "rain", "windy", "fog"],
    "win":  ["cold", "cold", "clear", "cloudy", "snow", "windy"],
    "hot":  ["hot", "hot", "clear", "clear", "hazy", "cloudy"],
    "rain": ["rain", "rain", "cloudy", "storm", "clear", "humid"],
    "cool": ["cool", "clear", "clear", "cloudy", "fog", "windy"],
    "wet":  ["rain", "cloudy", "storm", "rain", "clear", "humid"],
    "dry":  ["clear", "clear", "hot", "dusty", "windy", "hazy"],
}

SCENE_PATH_MAX = 6        # deepest chain the model is ever shown; a corridor of parents past this
                          # is noise, and an unbounded walk is a hang waiting for a bad save

def climate_of(geo: dict) -> list:
    """This world's seasons as [(code, month, day), …] in calendar order, or [] for a world without.

    Stored as a preset name or an explicit list on the geography record — the world's own division
    of its year, which is exactly the kind of fact that belongs beside its places."""
    c = (geo or {}).get("climate") if isinstance(geo, dict) else None
    if isinstance(c, dict):
        rows = c.get("seasons")
        if isinstance(rows, list) and rows:
            out = []
            for r in rows:
                if isinstance(r, dict) and str(r.get("code") or "").strip():
                    try:
                        out.append((str(r["code"]).strip()[:8], int(r.get("month", 1)),
                                    int(r.get("day", 1))))
                    except (TypeError, ValueError):
                        continue
            if out:
                return sorted(out, key=lambda x: (x[1], x[2]))
        preset = str(c.get("preset") or "").strip()
        if preset in CLIMATE_PRESETS:
            return list(CLIMATE_PRESETS[preset])
    return list(CLIMATE_PRESETS[CLIMATE_DEFAULT])

def season_of(geo: dict, iso_date: str, game_day: int | None = None) -> str:
    """Which season it is. A world with its own calendar counts its seasons in ITS months, from the
    same game_day everything else uses; an ordinary world reads the date it already has."""
    wc = world_calendar(geo)
    if wc is not None and game_day is not None:
        return world_season_of(wc, climate_of(geo), int(game_day))
    return _season_of_iso(geo, iso_date)

def _season_of_iso(geo: dict, iso_date: str) -> str:
    """Which season a date falls in — derived every time, never stored.

    The year wraps: a date before the first season's start belongs to the LAST one (a January day
    in a temperate world is winter, which began the previous December)."""
    seasons = climate_of(geo)
    if not seasons or not iso_date:
        return ""
    try:
        mo, dy = int(iso_date[5:7]), int(iso_date[8:10])
    except (TypeError, ValueError):
        return ""
    cur = seasons[-1][0]                        # wrap-around: before the first start = the last one
    for code, m, d in seasons:
        if (mo, dy) >= (m, d):
            cur = code
    return cur

def weather_of(geo: dict, iso_date: str, game_day: int, seed: str = "") -> str:
    """The weather right now: an active override while it lasts, otherwise the engine's base.

    The base is a pure function of (world, day) — the same day always reads the same, so a turn
    replayed, a page reloaded, or two readers asking at once can never disagree, and no state has
    to be written to keep it steady. A world with no seasons has no weather to report."""
    season = season_of(geo, iso_date, game_day)
    if not season:
        return ""
    ov = (geo or {}).get("weather_override")
    if isinstance(ov, dict) and str(ov.get("code") or "").strip():
        try:
            until = int(ov.get("until_day", -1))
        except (TypeError, ValueError):
            until = -1
        if until >= int(game_day or 0):          # still running; expires on its own, never cleaned up
            return str(ov["code"]).strip()[:12]
    table = SEASON_WEATHER.get(season) or ["clear"]
    h = hashlib.sha1(f"{seed}|{season}|{int(game_day or 0)}".encode()).hexdigest()
    return table[int(h[:8], 16) % len(table)]

def _resolve_place_id(known: list, name: str) -> str:
    """The id of a place already on the map by that name, or "" — a parent must be a place that
    exists, never a name minted in passing."""
    n = (name or "").strip()
    for k in known:
        if isinstance(k, dict) and str(k.get("name") or "").strip() == n:
            return str(k.get("id") or "")
    return ""

def _would_cycle(known: list, child_id: str, parent_id: str) -> bool:
    """True when making parent_id the parent of child_id would close a loop. A cycle here is not a
    cosmetic problem: every reader of this map walks upward, so one loop hangs the turn."""
    by = {str(k.get("id")): k for k in known if isinstance(k, dict)}
    seen, cur = set(), parent_id
    while cur and cur not in seen:
        if cur == child_id:
            return True
        seen.add(cur)
        cur = str((by.get(cur) or {}).get("parent") or "")
    return False

def _place_chain(known: list, loc_id: str) -> list:
    """[outermost … innermost] names for a place. Bounded twice — by SCENE_PATH_MAX and by a seen
    set — so a malformed save degrades to a short path instead of spinning."""
    by = {str(k.get("id")): k for k in known if isinstance(k, dict)}
    out, seen, cur = [], set(), str(loc_id or "")
    while cur and cur in by and cur not in seen and len(out) < SCENE_PATH_MAX:
        seen.add(cur)
        nm = str(by[cur].get("name") or "").strip()
        if nm:
            out.append(nm)
        cur = str(by[cur].get("parent") or "")
    return list(reversed(out))

def location_line(geo: dict) -> str:
    """The one line the Narrator is told about WHERE — chain first, description second.

    It used to be the description ALONE, with the name never sent at all, which is how two houses
    described in similar words became one place to the model: replaying real turns it moved the
    scene home correctly and then named the wrong house every time. Separate from world_ctx so a
    test can read exactly what the model is handed."""
    cur  = (geo.get("current_location") or {}) if isinstance(geo, dict) else {}
    path = " › ".join(_scene_path_from(geo)) or str(cur.get("name") or "")
    # Plenty of saves carry a description that IS the name (the mover named a place without
    # re-describing it), and "X — X" spends prompt on nothing and reads like a stutter.
    desc = str(cur.get("description") or "").strip()
    if desc and (desc == str(cur.get("name") or "") or desc in path):
        desc = ""
    return (path or "unknown") + (f" — {desc}" if desc else "")

def _scene_path_from(geo: dict) -> list:
    """Same walk as scene_path, for callers that already hold the geography dict."""
    if not isinstance(geo, dict):
        return []
    return _place_chain(geo.get("known_locations") or [],
                        str(((geo.get("current_location") or {}).get("id")) or ""))

def scene_path(db: Path) -> list:
    """Where the scene is, outermost first: ["วังหลัง", "เรือนของปาน"]. [] when unknown."""
    g = H.load_json(db / "World" / "01_Geography.json")
    if not isinstance(g, dict):
        return []
    cur = (g.get("current_location") or {})
    return _place_chain(g.get("known_locations") or [], str(cur.get("id") or ""))

def _known_location_names(db: Path) -> tuple:
    """(current place's name, the names already on the map). The second pass is handed the list so a
    room it reports is matched to an existing entry instead of minting a near-duplicate — the map
    of the campaign that prompted this already carries both `ห้องครัว` and `บ้าน - ห้องครัว`, which
    apply_location matches by exact name and therefore keeps apart forever.

    ⛔ TRIED AND REJECTED 2026-08-18 (locwriter): handing the rows out as {id,name} so that reusing a
    place became a pick-from-a-list instead of a byte-exact re-spelling. The reasoning was sound —
    replaying real turns, the pass answered `โรงเรียนมหาดเล็กหลวง` for a map that said `โรงเรียน` and once
    `รถม้า`, a vehicle, as a place — but MEASURED it cost more than it bought. On the same twelve
    replayed turns, objects in this list suppressed the ordinary new-place answer: T33 (the carriage
    reaching Charoen Krung) and T34 (arriving at the Luang's house) both went 3/3 correct → 0/3 "stayed
    put", while the id never once rescued a name. The shape of this list, not the wording around it,
    was the variable: the effect survived reverting the prompt text almost to the original.
    🔑 So the flat list stays, and the lesson generalises past this function — a field whose SHAPE
    changes re-frames the whole question for the model, and is not a free addition the way one more
    sentence of instruction is."""
    g   = H.load_json(db / "World" / "01_Geography.json")
    cur = (g.get("current_location") or {}) if isinstance(g, dict) else {}
    names = [str(k.get("name") or "").strip()
             for k in (g.get("known_locations") or []) if isinstance(k, dict)]
    return str(cur.get("name") or "").strip(), [n for n in names if n][:LOC_KNOWN_MAX]

# ═══ P1 · การ์ดตัวละครย้ายมารอบสอง — เจ้านายเคาะ 2026-08-22 (cardlane ⑤⑥) ══════════════════
# The second pass used to be handed its cast by the FIRST pass: it walked briefing.npc_profiles and
# asked about whoever was in there. That is fine while the first pass owns the card — but it cannot
# survive the card moving here, because the row that names a character IS part of the card. Ask the
# first pass to stop writing cards and its roster goes empty, and the second pass then has nobody to
# ask about: the lane would go quiet on the very turn it took over, and every test that stubs a
# briefing would still pass.
#
# 🔑 The way out was already on disk. Profile.json carries mood/goal/intent/knowledge/plan/todo and
# last_seen_turn for every character, so "who is in this scene" is answerable from the save without
# asking any model — that is what in_scene_during already reads for the offscreen-todo tick. The
# first pass's roster is still merged in when it has one, because a character who walked IN this
# turn is not yet in the saved scene set; it just stopped being the only source.

def _label_row_ids(db: Path, briefing: dict, turn: int, narration: str = "") -> list:
    """Folder names of the characters the second pass must report on, from the SAVE first.

    in_scene_during(turn-1) is the same question tick_todo_clock asks, and asking it the same
    way keeps the two halves of "who is here" from ever disagreeing. The briefing is merged on top
    rather than replaced: someone entering this turn has no saved presence yet, and the first pass —
    which read the player's line — is the only one who knows they walked in.

    A THIRD term (2026-08-30): a roster character the finished NARRATION names. It closes a loop
    that could not repair itself — the Narrator is free to walk anyone on stage, but the only two
    ways onto this list were "was already in the scene" and "the first pass said so", so a
    character's FIRST appearance was invisible to this pass, `last_seen_turn` stayed 0, and the
    next turn was blind again for the same reason. Measured on `ไปๆ (copy)`: ยูมิ walked in at T3,
    ate at the table and spoke twice, and was never once put to this pass.

    🔑🔑 It puts them on the BALLOT — it does not make them present. Reading presence off prose was
    measured and rejected on 2026-08-09 (of 120 turns whose prose types "พอล", 41 are turns he is
    not in — see the note above PRESENT_TRUE), and nothing here reverses that: `present` is still
    decided only by what the pass ANSWERS, through row_present/presence_reported. Being named is
    evidence of being MENTIONED, and the right question to ask about someone mentioned is exactly
    "are they here?" — which is the question this list exists to ask.

    🔑 The two original terms keep their places at the front, so the cap can only ever drop a
    mention — never someone the save says is standing in the room."""
    # deadstate: แถวในพาสสองคือ "ให้โมเดลอัปเดตสถานะคนนี้" — คนตายไม่มีสถานะให้อัปเดต และแถวนึง
    # กินโทเคนจริง. ⚠️ *ในฉาก* ได้ยามฟรีจาก in_scene_during แล้ว แต่ *ชื่อโผล่ในบท* ไม่ได้ผ่านทางนั้น
    # ซึ่งเป็นทางที่ E0 จับได้ว่าไปถึงฟินจริง — คนตายถูกเอ่ยถึงในบทเป็นเรื่องปกติที่สุด
    def _dead(folder: str) -> bool:
        return H.is_dead_row(H.load_json(db / "NPCs" / folder / "Profile.json"))

    ids = set(H._in_scene_ids(db, int(turn) - 1))
    for p in (briefing.get("npc_profiles") or []):
        if isinstance(p, dict) and p.get("npc_id"):
            folder = H._safe_name(str(p["npc_id"]))
            if (db / "NPCs" / folder).is_dir() and not _dead(folder):
                ids.add(folder)
    named = []
    if narration:
        # Free: the prose is already in this caller's hand and the name matcher is a dict lookup —
        # no extra model call, and the pass this feeds was going to run anyway.
        for nid in H._npcs_mentioned(narration, H._npc_mention_index(db), cap=NPC_LABEL_MAX_NPCS):
            folder = H._safe_name(str(nid))
            if folder not in ids and (db / "NPCs" / folder).is_dir() and not _dead(folder):
                named.append(folder)
    # ⚠️ ว่างได้ และเมื่อว่างคือกับดัก — ตัวปลดอยู่ที่ `_recent_row_ids` ซึ่งเรียกจาก npc_label_pass
    #    *หลัง* ยามคุมต้นทุน ไม่ใช่ที่นี่ ฟังก์ชันนี้ตอบคำถามเดียวคือ "ใครอยู่ในฉาก"
    return (sorted(ids) + sorted(named))[:NPC_LABEL_MAX_NPCS]


def _recent_row_ids(db: Path, cap: int = NPC_LABEL_MAX_NPCS) -> set:
    """โฟลเดอร์ของคนที่ Auditor เขียนถึงล่าสุด — ประตูกลับเข้าฉาก เมื่อ "ใครอยู่ในฉาก" ตอบว่าไม่มีใคร.

    💥💥 กับดักที่นี่ปลด (2026-08-25): คนเดียวที่เขียน `last_seen_turn` คือรอบสอง · รายชื่อที่รอบสอง
    ได้อ่านก็มาจาก `last_seen_turn` · และประตูสำรอง (`npc_profiles` ของรอบแรก) ปิดไปตั้งแต่ลู่การ์ด
    ย้ายมารอบสอง (CARD_LANE_SECOND_PASS) ⇒ **ทุกคนออกจากห้องครบ 2 เทิร์นเมื่อไหร่ ไม่มีทางกลับ**
    วัดจากเซฟจริง `ไปๆ`: T14-15 ทุกคนไปนอน แล้วนิ่งสนิท 41 เทิร์นถัดมา — ไม่มีใบไหนถูกเขียนอีกเลย
    (`Spider Man 2` ตกหลุมเดียวกันตอน T85) และเพราะโมเดลไม่มี id ให้ก๊อปตามที่พรอมต์สั่ง มันก็เดาเอง
    (`yumi` แทน `yumi-warkner`) แล้วใบก็ถูกทิ้งทั้งใบ — ดู `_label_npc_id` สำหรับเข็มขัดเส้นนั้น.

    🔑 `last_row_turn` (เขียนถึง) ไม่ใช่ `last_seen_turn` (อยู่ในห้อง) — ตัวหลังคือตัวที่ค้าง
       ถามมันซ้ำก็ได้คำตอบเดิม.
    🔑 ไม่มีหน้าต่างเวลาโดยตั้งใจ: `ไปๆ` ค้างมา 41 เทิร์น หน้าต่างใด ๆ ก็คือกับดักบานเดิม.
       คำตอบ `present:false` ยกแผงเป็นคำตอบที่ *ถูก* เมื่อผู้เล่นอยู่คนเดียวจริง ๆ — และมันคือคำตอบ
       ที่ต่ออายุประตูไว้."""
    base = db / "NPCs"
    if not base.is_dir():
        return set()
    rows = []
    for d in base.iterdir():
        if d.is_dir():
            prof = H.load_json(d / "Profile.json")
            if isinstance(prof, dict) and prof:
                rows.append((H.npc_row_turn(prof), d.name))
    rows.sort(key=lambda r: (-r[0], r[1]))
    return {n for _, n in rows[:cap]}


def npc_where(prof: dict, db: Path, turn: int) -> str:
    """P5 · Where this character is — ONE storage location, two ways of answering.

    เจ้านายเคาะ ①②. In the scene ⇒ they are wherever the SCENE is, and that is already stored once,
    in Geography. Out of the scene ⇒ the card is the only witness, so the card holds it.

    🔑 The whole design is the storage rule, not the field. Writing `where` for someone standing in
    the room would create a second copy of a fact the world already owns — and this project has been
    bitten by exactly that three times now (due_day beside game_day, story_start_date, an age
    written into a description). A value that can be derived is derived; the card only speaks for
    the case nothing else can answer.

    ⚠️ What this deliberately does NOT do yet: render the nested path (`วังหลัง › เรือนของปาน`) for
    an offscreen character. That needs `parent` links, and the real maps carry ZERO of them today —
    the machinery landed on 2026-08-21 but no campaign has been played since. A path renderer with
    no parents to read would be untestable against anything real, so the field stores the plain
    name and the nesting arrives when the data does."""
    if H.in_scene_during(prof, int(turn) - 1):
        chain = scene_path(db)
        return chain[-1] if chain else ""
    return str(prof.get("where") or "")


def _npc_card_state(prof: dict, turn: int, now_min: int = -1) -> dict:
    """The card half of the BEFORE picture: what this character was doing and knew, going in.

    Every field here is one the second pass is now expected to move, and the rule that governs the
    whole block is [WALL_ECHO] in the prompt — these are supplied so the model can tell what
    CHANGED, never so it can send them back. plan travels as the CURRENT step plus its size and
    gate, not the whole array, for the reason 40_npc.txt already gave the first pass: the engine
    tracks the position, and resending the array is how a plan gets silently rewritten."""
    plan  = [str(x) for x in (prof.get("plan") or []) if str(x).strip()]
    step  = max(0, min(int(prof.get("plan_step", 0) or 0), len(plan) - 1)) if plan else 0
    meta  = H._plan_meta_at(prof, step) if plan else {}
    st = {"name_known": bool(prof.get("name_known")),
          "descriptor": str(prof.get("descriptor") or ""),
          "mood":       str(prof.get("mood") or ""),
          "goal":       str(prof.get("goal") or ""),
          "intent":     str(prof.get("intent") or ""),
          "knowledge":  str(prof.get("knowledge") or ""),
          "todo":       list(prof.get("todo") or [])[:H.TODO_PROMPT_MAX],
          # in_scene_during answers from last_seen_turn, so this is what the ENGINE believed before
          # the turn — the same shape as location_now, and wrong in exactly the same way when a
          # character has just walked in or out. The pass is asked to correct it.
          "present":    H.in_scene_during(prof, int(turn) - 1)}
    if not st["present"]:
        # asked of the card ONLY for the people the scene cannot answer for. Someone in the room
        # does not need to be told where they are, and telling them invites the model to send it
        # back — which is the parallel copy this design exists to avoid.
        st["where"] = str(prof.get("where") or "")
    if plan:
        st["plan_step"] = f"{step + 1}/{len(plan)}: {plan[step]}"
        if meta.get("scale"):
            st["plan_scale"] = str(meta["scale"])
        if meta.get("waits_for"):
            st["plan_waits_for"] = str(meta["waits_for"])
        # P2 · เคาน์ดาวน์ของขั้นนี้ ⇒ โมเดลเลิกต้องเดาว่า "นานพอหรือยัง". ส่งเป็นคู่เสมอหรือไม่ส่ง
        # เลย: `plan_min` ลอย ๆ ตอบไม่ได้ว่าเหลือเท่าไหร่ และ `plan_spent` ลอย ๆ ไม่มีเส้นชัย
        # ⚠️ `now_min` เป็นอาร์กิวเมนต์ *ท้ายสุดและมีค่าเริ่มต้น* — ห้ามแทรกกลาง signature
        #    (บทเรียน card_lane: เพิ่ม param กลาง = พังคนเรียกแบบ positional ทันที)
        _pmin = H._plan_min_of(meta.get("min"))
        if _pmin is not None and now_min >= 0:
            st["plan_min"] = _pmin
            st["plan_spent"] = max(0, now_min - int(prof.get("plan_step_clock", now_min) or now_min))
    _done = [str(x) for x in (prof.get("todo_done") or [])][-H.TODO_DONE_KEEP:]
    if _done:
        st["finished_while_away"] = _done
    # ── P7 · ลิ้นชัก "ทำเสร็จแล้ว" → ที่ที่มันมีผลจริง ────────────────────────────────────────
    # 🎯 อาการที่ปิด: *"ทำเสร็จแล้วฉากต่อมากลับไปทำ"* — และต้นเหตุไม่ใช่โมเดลลืม แต่คือ **ไม่มีใคร
    #    เคยบอกมันว่างานนั้นเสร็จไปแล้วเมื่อไหร่**. ตัวที่ตัดสินว่าจะมีอะไรอยู่ในคิวคือพาสรอบสอง
    #    ⇒ ที่นี่คือจุดที่ความรู้นี้เปลี่ยนคำตอบได้ ไม่ใช่ในบทบรรยาย
    # 🔑 เป็น **ความทรงจำ ไม่ใช่กลไกปลุกงานเก่า** (เจ้านายสั่งชัดว่าไม่ต้องปลุก) — ส่งเป็น *ข้อเท็จจริง
    #    พร้อมวันเวลาในเกม* แล้วปล่อยให้โมเดลตัดสินเอง งานที่ควรทำซ้ำ (กินข้าว) มันก็สั่งซ้ำได้
    # 💰 3 ใบล่าสุด ≈ 90-120 ch ต่อคนที่ *เคยทำอะไรเสร็จ* · คนที่ยังไม่เคยจ่าย 0
    _log = [x for x in (prof.get("todo_log") or []) if isinstance(x, dict) and x.get("text")]
    if _log:
        st["done_before"] = [f"{x['text']} (วันที่ {int(x.get('day', 0)) + 1} "
                             f"{int(x.get('clock', 0)) // 60:02d}:{int(x.get('clock', 0)) % 60:02d})"
                             for x in _log[-H.TODO_DONE_KEEP:]]
    return st


def npc_label_pass(db: Path, sec: dict, cfg: dict, briefing: dict, player_input: str,
                   narrator_text: str, turn: int, time_gap_hours: int = 0) -> dict | None:
    """Ask the secondary model to read the finished turn and report what it MOVED, as labels.

    Three groups now travel together in the one call, because they fail for the same reason and
    they all want the same input — the prose that was actually written: the per-character bond
    moves, the visible layer (who is wearing what, how they are arranged), and whether the scene
    changed place. Splitting them into separate calls would pay the narration clip three times.

    Returns the model's parsed dict, or None when the pass did not run (nothing to ask about, no
    key, disabled) or the call failed. Writes nothing — apply_npc_labels does that, so a caller can
    measure this pass without touching a campaign."""
    if not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return None
    if not (narrator_text or "").strip():
        return None
    _mature = H.mature_on(cfg)
    _body, _loc = H.body_label_mode(cfg), H.loc_label_mode(cfg)
    rows = []
    _ids = _label_row_ids(db, briefing, turn, narration=narrator_text)
    # 🔑 ประตูกลับเข้าฉาก — เปิดเฉพาะเทิร์นที่การเรียกนี้ *เกิดขึ้นอยู่แล้ว* (ชั้นที่มองเห็น หรือลู่
    #    สถานที่ เปิดอยู่) ⇒ ยามคุมต้นทุนข้างล่างยังเป็นคนตัดสินว่าจะยิงไหมเหมือนเดิมทุกประการ
    #    การเอาประตูไปวาง *ก่อน* ยาม เคยทำให้ยามยิงไม่ออก (เทส N7.2 จับได้) — ลำดับคือทั้งหมดตรงนี้
    if not _ids and (_body or _loc):
        _ids = sorted(_recent_row_ids(db))
    # นาทีสะสมของโลก ณ ตอนนี้ — อ่านครั้งเดียวต่อเทิร์น ไม่ใช่ครั้งเดียวต่อการ์ด (บทเรียน age_lane:
    # ปฏิทินกับนาฬิกาเป็นของเดียวกันสำหรับทุกคนที่ยืนอยู่ในฉากเดียวกัน)
    # 🩸 ร่างแรกเขียน `clock_day(index)` — แต่ `npc_label_pass` **ไม่มี `index` ในสโคป** เลย
    #    (signature มีแค่ db/sec/cfg/briefing/…): compile ผ่าน แล้วไประเบิดตอนรันจริงเทิร์นแรก.
    #    อ่านเองจากดิสก์แทน และ **ห้ามแทรก param กลาง signature** (มีคนเรียกแบบ positional อยู่)
    # 🔑 นี่คือนาฬิกา *หลัง* เทิร์นนี้เดินแล้ว ซึ่งตรงกับ `apply_npcs` รอบสองที่รับผลของพาสนี้ไปพับ
    #    (มันก็ `load_index(db)` เองเหมือนกัน) ⇒ เลขที่โมเดลเห็น = เลขที่ประตูใช้ตัดสิน
    _label_idx = H.load_index(db)
    _label_now_min = absolute_minutes(_label_idx)
    _sec_ents = H._secrets_shipped(db)                 # 🔐 ทะเบียน อ่านครั้งเดียวต่อเทิร์น
    _sec_ship = {str(e.get("id")).strip() for e in _sec_ents}
    for folder_name in _ids:
        folder = db / "NPCs" / folder_name
        rel  = H.load_json(folder / "Relationships.json")
        prof = H.load_json(folder / "Profile.json")
        if not isinstance(rel, dict) or not isinstance(prof, dict):
            continue
        nid = str(prof.get("npc_id") or folder_name)
        row = {"npc_id": nid,
               "name": prof.get("name") or prof.get("descriptor") or nid,
               **_npc_label_state(rel, prof, _mature)}
        if H.CARD_LANE_SECOND_PASS:
            row.update(H._npc_card_state(prof, turn, _label_now_min))
        # ประตูของผู้เขียน (เฟส B) — ประกอบตรงนี้เพราะ `rel` อยู่ในมือแล้ว. โหลดไฟล์รอบสอง
        # ข้างล่างจะเป็นการอ่านดิสก์ซ้ำต่อตัวละครต่อเทิร์น เพื่อข้อมูลที่เพิ่งอ่านไปแล้ว
        _gg = H._gate_block(rel, _mature)
        if _gg:
            row["gates"] = _gg
        # 🔐 รหัสความลับที่คนใบนี้รู้อยู่แล้ว — พาสสองต้องเห็น เพื่อจะได้ *ไม่* รายงานซ้ำ และเพื่อ
        # ตัดสินได้ว่า "เขาเพิ่งรู้" ต่างจาก "เขารู้อยู่แล้ว". กรองด้วยทะเบียนใบเดียวกับที่ส่งไป
        # ⇒ ไม่มีทางที่โมเดลจะเห็นรหัสที่ไม่มีข้อความกำกับ (รูปเดียวกับฝั่งผู้เล่า)
        _rs = H.row_secrets(prof, _sec_ship)
        if _rs:
            row["secrets_known"] = _rs
        rows.append(row)
    # Nobody on screen used to end the call outright. It still does when this pass has only bonds
    # to ask about — but the PC alone in a room can still undress or walk next door, and that is
    # the whole visible layer, so those two modes keep the call alive on a cast-free turn.
    if not rows and not (_body or _loc):
        return None
    ask = {"npcs": rows,
           "player_action": (player_input or "")[:1200],
           "narration": (narrator_text or "")[:NPC_LABEL_MAX_NARRATION]}
    # 🔐 ทะเบียนความลับ — ส่งเฉพาะเมื่อมีของ. ไม่มีความลับสักใบ = ไม่มีคีย์ และ [SECRETS] ใน
    # สคีมาก็ไม่มีอะไรให้ทำ ⇒ แคมเปญที่ไม่ใช้ฟีเจอร์นี้จ่าย 0 ตัวอักษร (กติกาเดียวกับ `gates`)
    if _sec_ents:
        ask["secrets"] = {str(e.get("id")).strip(): str(e.get("text") or "")[:H.SECRET_TEXT_CHARS]
                          for e in _sec_ents}
    # ⑤ [TURN_DIRECTIVE] — the seventh time this project has learned it (see memory
    # pulsarprime_turn_directive). A rule that must be ACTED ON every turn does not survive being
    # written once in the middle of a core prompt: plan_progress lived in Core/40_npc.txt, correct
    # and complete, in the middle of 51,240 characters — and 10 of 13 arcs never left step 0 while
    # `blocked` was reported exactly zero times across every campaign.
    #
    # Two things changed. It is now in a prompt that asks ONE question, and it is named again HERE,
    # in the per-turn message, listing the characters it applies to. The directive is built only
    # when somebody actually has a plan, so a scene of plan-less characters pays nothing for it.
    # ── ⑥ ประตูของผู้เขียน (เฟส B · 2026-08-30) ───────────────────────────────────────────────
    # ต่อเข้าพาสนี้เพราะมัน **อ่านบทที่เขียนจบแล้วอยู่ทุกเทิร์น** ⇒ ต้นทุนที่เพิ่มคือความยาวของ
    # เงื่อนไขเท่านั้น ไม่ใช่คอลใหม่ (รูปเดียวกับ Tagger ที่จดหนี้เวลาได้ฟรีเพราะอ่านบทอยู่แล้ว)
    # 🔑 เบาบางโดยสิ้นเชิง: แคมเปญที่ยังไม่มีใครตั้งเงื่อนไขจ่าย **0 ตัวอักษร** ให้ช่องนี้ และวันนี้
    #    ยังไม่มีใครตั้งสักใบ ⇒ ราคาที่วัดได้ตอนนี้คือศูนย์จริง ๆ ไม่ใช่ศูนย์โดยประมาณ
    _gated = [r["name"] for r in rows if r.get("gates")]
    if _gated:
        # ⛔ directive **เงียบเมื่อไม่มีเงื่อนไขให้ตรวจ** — directive ที่ใช้ไม่ได้ไม่ฟรี
        #    (EVENT_PASSED + EVENT_DUE ฆ่ากันเองมาแล้ว 08-15) · ที่นี่มันจึงถูกสร้างเฉพาะตอนมีคนถือ
        #    ประตูอยู่จริง ซึ่งวันนี้คือไม่มีใครเลย
        _gd = ("ALSO REQUIRED THIS TURN: judge the author's own conditions for "
               + " · ".join(str(x) for x in _gated[:NPC_LABEL_MAX_NPCS])
               + ". Each character's `gates` names, per axis: `unlock` = the thing that must happen "
                 "before that axis may move at all (the axis is FROZEN until it does), and "
                 "`plus`/`minus` = the author's own rules for what raises or lowers it. Answer "
                 "gate_open=[\"<axis>\"] ONLY on the turn the narration actually SHOWS the unlock "
                 "happening — it is permanent, so a turn that merely came close is not it. Answer "
                 "cond_hit={\"<axis>\":[\"<the condition line, copied exactly>\"]} for every "
                 "condition the narration actually SHOWED this turn. Copy the line verbatim; a "
                 "paraphrase is discarded. Both keys are omitted on the ordinary turn where none "
                 "of the author's conditions happened, which is most turns — inventing a hit is "
                 "worse than missing one, because these are the author's rules and not yours.")
        ask["turn_directive"] = (ask["turn_directive"] + " " + _gd) if ask.get("turn_directive") else _gd
    _with_plan = [r["name"] for r in rows if r.get("plan_step")]
    if _with_plan:
        # 💥💥 **ต่อท้าย ไม่ใช่กำหนดทับ** — บรรทัดนี้เคยเป็น `ask["turn_directive"] = …` และมันลบ
        #     directive ทุกตัวที่ถูกสร้างก่อนหน้าทิ้งเงียบ ๆ. จับได้ตอนลงเฟส B (2026-08-30) ด้วยการ
        #     **ดักดูสิ่งที่ถูกส่งจริง**: `gates` ไปถึงโมเดลครบ แต่ directive ของมันหายทั้งก้อน ⇒
        #     โมเดลตอบ `cond_hit` 0 จาก 4 ครั้งที่ฉากตรงกับเงื่อนไขเป๊ะ · เป็นรูปเดียวกับที่
        #     EVENT_PASSED + EVENT_DUE เคยฆ่ากันเองเมื่อ 08-15 เป๊ะ ๆ
        # 🔑 ทุกบล็อกที่เหลือในฟังก์ชันนี้ต่อท้ายกันหมดอยู่แล้ว — บล็อกนี้เป็นตัวเดียวที่ไม่ทำ
        #    เพราะตอนเขียนมันเป็นตัวแรกเสมอ. "ตอนนี้เป็นตัวแรก" ไม่ใช่กำแพง มันคือความบังเอิญ
        _pd = ("REQUIRED THIS TURN: report plan_progress (advance|blocked|hold) for "
               + " · ".join(str(x) for x in _with_plan[:NPC_LABEL_MAX_NPCS])
               + ". `hold` is the ordinary answer and needs no justification — but a step the scene "
                 "actually stopped is `blocked`, and saying so is how the engine learns an arc is "
                 "stuck. Omitting the field for a character who has a plan is the one wrong answer.")
        ask["turn_directive"] = (ask["turn_directive"] + " " + _pd) if ask.get("turn_directive") else _pd
    # อ่านการ์ดของชุดที่กำลังถาม **รอบเดียว** แล้วใช้ร่วมกันทุกลู่ (ลู่งาน · ข้อเสนอที่อยู่ · กิจวัตร)
    _profs = {}
    for r in rows:
        _nid = str(r.get("npc_id") or "")
        if _nid:
            _pf = H.load_json(db / "NPCs" / _nid / "Profile.json")
            if isinstance(_pf, dict) and _pf.get("npc_id"):
                _profs[_nid] = _pf
    # Errands closed ON SCREEN. จนถึง P2 นี่เคยเป็นทางเดียวที่คนในฉากมี — ตอนนี้นาฬิกาเดินให้ทุกคนแล้ว
    # แต่บทยังปิดงานได้เร็วกว่านาฬิกาเสมอเมื่อฉากบอกว่าเสร็จจริง
    # ── P4② · ตัวป้อนคิวจากสิ่งที่ NPC *พูดในฉาก* ─────────────────────────────────────────
    # 🪦 **เคยมี `[TURN_DIRECTIVE]` ตรงนี้ แล้วถอดออกเพราะวัดแล้วมันไม่เปลี่ยนคำตอบ** (2026-08-29):
    #    A/B สด 4 รอบ บทเดียวกัน (เรนะพูดว่าพรุ่งนี้จะไปเอาอะไหล่ + ต้องเขียนรายงาน) —
    #    **มีคำสั่ง 4/4 · ถอดคำสั่ง 4/4** คิวถูกเติมเหมือนกันเป๊ะทั้งสองฝั่ง เพราะกฎอยู่ใน
    #    `NpcLabels.txt` ซึ่งอยู่ใน **ส่วนที่แคชได้** ของพรอมต์อยู่แล้ว
    # 🔑🔑 บทเรียนครั้งที่ 8 บอกว่า *กฎที่ต้องลงมือทุกเทิร์นต้องมี directive* — แต่มันไม่ได้แปลว่า
    #    **ทุก** กฎต้องมี. ที่นี่กฎเป็น "เห็นสิ่งนี้ในบทแล้วจดลงช่องที่มีอยู่แล้ว" ไม่ใช่ "ลงมือทำสิ่งที่
    #    ไม่มีใครขอ" — โมเดลอ่านพรอมต์เจอเองและทำตาม. **directive ที่ไม่เปลี่ยนคำตอบไม่ฟรี**:
    #    มันจะเก็บ ~350 ch บน 62.5% ของเทิร์น แลกกับศูนย์
    _busy = [r["name"] for r in rows if r.get("todo")]
    if _busy:
        ask["todo_open"] = {r["name"]: r["todo"] for r in rows if r.get("todo")}
        # ── ลู่งานของ NPC · P3 — AI ส่งป้าย (2026-08-29-tasklane) ─────────────────────────────
        # ใบที่ไม่ได้ `doing` ส่งให้รู้ **เฉพาะเวลามีจริง** — วัดแล้วคิวมี 0-1 ใบ 93% ของเวลา และ
        # ใบที่ถูกหยุด/ยกเลิกยิ่งหายากกว่านั้น ⇒ เทิร์นปกติจ่าย 0 ตัวอักษรให้ช่องนี้
        _held = {}
        for r in rows:
            _pf = _profs.get(str(r.get("npc_id") or "")) or {}
            _h = {t: H._todo_meta_at(_pf, t)["state"] for t in (r.get("todo") or [])
                  if H._todo_meta_at(_pf, t)["state"] != "doing"}
            if _h:
                _held[r["name"]] = _h
        if _held:
            ask["todo_held"] = _held
        # ── D1 · ประเมินงบ + แตกขั้นตอน — **ถามครั้งเดียวต่อใบ แล้วดับตัวเอง** ────────────────
        # 🔑🔑 รูปเดียวกับป้ายห้อง/กิจวัตร: *directive ที่ใช้ไม่ได้ไม่ฟรี* ⇒ ให้มันปิดปากตัวเองด้วย
        #     สิ่งที่มันขอ. ตัวดับคือ `asked` ไม่ใช่ `budget>0` — ถ้าดับด้วยงบ ใบที่โมเดลตอบว่า
        #     "ประเมินไม่ได้" จะถูกถามซ้ำไปตลอดกาล และ **0 ที่แปลว่า 'ตอบแล้วว่าไม่รู้' กับ 0 ที่แปลว่า
        #     'ยังไม่เคยถูกถาม' ต้องแยกออกจากกัน** (รอยเดิม: `hidden===false` ≠ "ผู้อ่านเห็น")
        _fresh = []
        for r in rows:
            _pf = _profs.get(str(r.get("npc_id") or "")) or {}
            for t in (r.get("todo") or []):
                if not H._todo_meta_at(_pf, t)["asked"]:
                    _fresh.append(f'{r["name"]}:{t}')
        if _fresh:
            # 🔑 ไม่ท่องสคีมาซ้ำ — พรอมต์หลักอธิบายรูป object ไว้ครบแล้ว และมันอยู่ในส่วนที่ *แคชได้*
            #    ส่วนคำสั่งนี้อยู่ท้ายพรอมต์ = จ่ายเต็มราคาทุกครั้งที่ยิง. วัดจริง: ร่างแรกที่ท่องสคีมาซ้ำ
            #    กินไป 1,928 ch ⇒ ตัดเหลือแต่ *สิ่งที่คำสั่งเท่านั้นบอกได้* คือ "ใบไหน" กับ "ตัดสินยังไง"
            _bd = ("ALSO REQUIRED THIS TURN: send these NEW errands back as todo OBJECTS with a "
                   "`budget` (and `steps` if the work has parts): "
                   + " · ".join(_fresh[:NPC_LABEL_MAX_NPCS])
                   + ". Size the minutes from the WORK, not the scene — a meal is tens of minutes, "
                     "an engine room is days. budget:0 means you cannot size it, and is a real "
                     "answer; every errand named here must come back, asked once.")
            ask["turn_directive"] = (ask["turn_directive"] + " " + _bd) if ask.get("turn_directive") else _bd
        # ── D2 · สถานะ + ลำดับ — ถามเฉพาะตอนมีของให้เรียง ────────────────────────────────────
        # คิวมี 0-1 ใบ 93% ของเวลา ⇒ วันนี้แทบไม่ยิงเลย และจะดังขึ้นเองตอน P4 เริ่มป้อนคิว
        # 🔑 นี่คือ *ค่าที่เต็มเปลี่ยนน้ำหนัก* ไม่ใช่สวิตช์: ต้นทุนโตตามของที่มีจริง ไม่ใช่ตามการตั้งค่า
        _many = [r["name"] for r in rows if len(r.get("todo") or []) > 1]
        if _many:
            _sd = ("ALSO REQUIRED THIS TURN: send todo OBJECTS with `state` and `rank` for "
                   + " · ".join(_many[:NPC_LABEL_MAX_NPCS])
                   + " — the ORDER is the answer: the order THIS character would actually pick "
                     "from their own priorities and what the scene just did to them, not the order "
                     "the engine listed. An errand you say nothing about keeps the state it has: "
                     "silence is 'unchanged', never 'go ahead'.")
            ask["turn_directive"] = (ask["turn_directive"] + " " + _sd) if ask.get("turn_directive") else _sd
    if _body:
        ask["pc"] = _pc_body_state(db)
    if _loc:
        cur, known = _known_location_names(db)
        ask["location_now"] = cur
        ask["known_locations"] = known
        # ── P4 · ตัวป้อนที่สองของป้ายห้อง — ยิงเฉพาะตอนห้องที่ยืนอยู่ยังไม่มีป้าย ────────────────
        # 🔑🔑 **คำสั่งนี้ดับตัวเองด้วยสิ่งที่มันขอ** — ตอบครบเมื่อไหร่ เงื่อนไขก็เป็นเท็จตลอดไป
        #     สำหรับห้องนั้น. บทเรียนประจำบ้าน: *directive ที่ใช้ไม่ได้ไม่ฟรี* ⇒ ให้มันปิดปากตัวเอง.
        #     ต้นทุนจึงเป็นก้อนเดียวจบต่อห้อง ไม่ใช่ค่าเช่ารายเทิร์น — และแคมเปญที่เล่นมานาน
        #     (ห้องที่ใช้จริงถูกติดป้ายครบแล้ว) จ่าย 0 ตัวอักษร.
        # ⚠️ ต่อท้าย ไม่เขียนทับ: ช่องนี้มีเจ้าของอยู่แล้ว (plan_progress ข้างบน) และการเขียนทับ
        #    จะเป็นการถอดยามตัวนั้นเงียบ ๆ ในเทิร์นที่มีคนมีแผน — ซึ่งคือเทิร์นส่วนใหญ่.
        # ── P5c · ข้อเสนอว่าคนนอกฉากน่าจะอยู่ไหน — น้ำหนัก ไม่ใช่คำสั่ง (ดู where_hint) ──────
        # 🩸 ฟังก์ชันนี้ไม่ได้รับ `index` เข้ามา (คนเรียกถือ turn อย่างเดียว) — ร่างแรกผมเขียน
        #    `index` ลอย ๆ ซึ่งจะเป็น NameError ทุกเทิร์นที่ลู่สถานที่เปิด. อ่านจากดิสก์ครั้งเดียว
        #    ตรงนี้แล้วส่งต่อ ไม่ให้แต่ละตัวไปอ่านเอง
        _idx = H.load_index(db)
        _wh = H.where_hints_for(_profs, db, _idx, cfg)
        if _wh:
            ask["where_hint"] = _wh
        # ── P5b · ตัวป้อนกิจวัตร — ยิงเฉพาะคนที่ยังไม่เคยถูกถาม แล้วดับตัวเองต่อคน ───────────
        _need_routine = [str(r.get("name") or r.get("npc_id")) for r in rows
                         if not H._routine_answered(_profs.get(str(r.get("npc_id") or "")))]
        if _need_routine:
            _rd = ("ALSO REQUIRED THIS TURN: routine for " + " · ".join(_need_routine[:NPC_LABEL_MAX_NPCS])
                   + ". routine={\"wake\":\"<part of day>\",\"sleep\":\"<part of day>\","
                     "\"by_part\":{\"<part of day>\":\"<what they usually do then, short>\"}} using "
                     "dawn|morning|noon|afternoon|evening|night. This is the ORDINARY shape of their "
                     "day — who they are, not what this turn did: a ship's engineer wakes morning "
                     "and sleeps night; a night-watch sleeps noon and wakes evening. Send {} for "
                     "someone whose life has no settled shape you can name; {} is a real answer and "
                     "it is asked once. It is asked only until it is answered.")
            ask["turn_directive"] = (ask["turn_directive"] + " " + _rd) if ask.get("turn_directive") else _rd
        _cur_row = H._current_place_row(db)
        if _cur_row is not None and not H._can_answered(_cur_row) and cur:
            _cd = ("ALSO REQUIRED THIS TURN: loc_can — what a person can DO in "
                   f"\"{cur}\", as short lowercase english tags, from what this place IS "
                   "(not from what happened this turn). Use the plain word for each use it "
                   "genuinely serves: " + "|".join(H.LOC_CAN_HINT) + " — and any other tag this "
                   "world needs that is not in that list. A galley is [\"eat\",\"drink\",\"cook\"]; "
                   "a washroom [\"relieve\",\"wash\"]; a corridor [] . Send [] when the place "
                   "genuinely serves none of these — an empty answer is a real answer and it is "
                   "asked once. This is a PERMANENT fact about the place, so it is asked only "
                   "until it is answered.")
            ask["turn_directive"] = (ask["turn_directive"] + " " + _cd) if ask.get("turn_directive") else _cd
        # ADDED beside the flat list, never in place of it (2026-08-21). The list keeps its shape on
        # purpose — reshaping it into objects is the change that measured worse and was reverted in
        # August (see _known_location_names). This is one more STRING-valued field, the kind of
        # addition that behaved additively every time: "which house" is answerable from a chain
        # ["วังหลัง","เรือนของปาน"] and unanswerable from two sibling names in a bare list.
        _path = scene_path(db)
        if _path:
            ask["location_path"] = _path
        # 🔑 The engine KNOWS the clock jumped — so the engine says so, instead of leaving the pass to
        # infer it from prose (2026-08-18, locwriter). This is the turn shape the location rule was
        # blind to: a skip or a cut relocates the scene with nobody described walking anywhere, so
        # every positive clause in [LOCATION] ("has put the scene somewhere other than…") failed to
        # fire while "omit on the ordinary turn that stayed put" won. Measured on the campaign that
        # prompted this: the PC rode home, the player typed "วันต่อมา", and the tracker went on naming
        # the STREET for the two turns he spent waking up and bathing at home — which is exactly the
        # "โผล่หน้ารถม้า" the author reported, because world_ctx feeds that name to the Narrator every
        # turn. Same shape as the TIME_GAP nudge npc_plan_nudges already reads, and from the same
        # value, so the two layers can never disagree about whether a skip happened.
        if int(time_gap_hours or 0) > 0:
            ask["time_skipped"] = H._human_gap(int(time_gap_hours))   # same wording as the TIME_GAP nudge
    # 🆕 new_cast — ครั้งที่ 9 ของบทเรียน [TURN_DIRECTIVE] และคราวนี้อาการต่างจากทุกครั้งก่อน:
    #    ไม่ใช่ "โมเดลตัดสินผิด" แต่เป็น "โมเดลไม่ส่งคีย์มาเลย". วัดบนบท **6 ใบที่ต่างกัน** ใบละคอล:
    #    ทุกใบที่พลาด = `new_cast` หายทั้งคีย์ · ทุกใบที่ส่งคีย์มา = ตัดสินถูกหมด (ชื่อ/slug/present)
    #    ⇒ ปัญหาอยู่ที่ *ถูกถามหรือเปล่า* ไม่ใช่ *ตัดสินเป็นไหม* และสคีมาเองอนุญาตให้ละคีย์ที่ไม่มีของ
    # 🩸🩸 **ห้ามวัด A/B ของพาสนี้ด้วยบทเดียวกันยิงซ้ำ** — ที่ temperature 0.1 บนอินพุตไบต์เดียวกัน
    #    ผลถูกล็อกไว้ต่อ prefix: ผมวัดบทเดิม 4 ชุดได้ 6/8 · 0/8 · 3/8 · 0/12 ซึ่งเทียบกันไม่ได้เลย
    #    สักคู่. ต้องใช้บทที่ต่างกันจริงใบละคอล (`tests/newcast_varied_live.py`)
    #    ⚠️ หมายเหตุถึงหลุมศพ directive ที่ ~7610: A/B ครั้งนั้นก็ใช้ "บทเดียวกัน 4 รอบ" เหมือนกัน
    #       ⇒ ข้อสรุปนั้นควรถูกวัดใหม่ด้วยบทหลายใบก่อนเชื่อ (ยังไม่ได้ทำ — คนละลู่)
    _nd = ("ALSO REQUIRED THIS TURN: answer new_cast. Read the narration for anyone who is NOT in "
           "the npcs list above and whom the prose BOTH gives a personal name AND shows speaking or "
           "acting; report each one in new_cast[] exactly as [NEW_CAST] specifies. Answer "
           "new_cast:[] when there is no such person. Never omit the key.")
    # 🆕🆕 ตัวป้อนที่สอง (2026-09-04) — เอ่ยชื่อคนที่บทเรียกซ้ำมาหลายเทิร์นแล้วยังไม่มีการ์ด.
    #      E0 วัดได้ว่าโมเดลเสนอชื่อเฉพาะ *เทิร์นที่แนะนำตัว* (1/11) แล้วเงียบตลอดกาล ⇒ คำถามที่
    #      ต้องเปลี่ยนไม่ใช่ "ถามดังขึ้น" แต่คือ "ถามถึงใคร". เหตุผลเต็มใน `_recurring_uncarded`.
    #      ⚠️ ถ้อยคำต้องไม่สั่งว่า *ให้รายงาน* — แค่ *ให้ตัดสิน* ไม่งั้นได้การ์ดของคำเรียกบทบาท
    #      (`แม่` `ชายชรา` `เด็ก`) ซึ่งเป็นสิ่งเดียวที่ตัวคุมความรกของลู่นี้กันไว้ได้จนถึงวันนี้
    _recur = _recurring_uncarded(db, narrator_text, turn)
    if _recur:
        _nd += (" The prose has been naming these people for several turns and none of them has a "
                "card yet: " + " · ".join(_recur) + ". For EACH one decide it now against "
                "[NEW_CAST] and include it in new_cast[] only if it qualifies — a title or rank "
                "that identifies one specific person counts as a personal name, a role word for "
                "whoever happens to fill it (the mother, the old man, the child) does not.")
    ask["turn_directive"] = (ask["turn_directive"] + " " + _nd) if ask.get("turn_directive") else _nd
    # ── ความเสื่อม · หมุดประจำเทิร์น (2026-09-26) ────────────────────────────────────────────
    # 💥 **ครั้งที่ 10 ของรอย `[TURN_DIRECTIVE]`** และรอบนี้มี A/B ยืนยันว่าพรอมต์อย่างเดียวไม่พอ:
    #    บทจริง 24 เทิร์น 12 แคมเปญ ยิงสองแขนบนบทชุดเดียวกัน — ถ้อยคำเดิม **0/24** · ถ้อยคำใหม่
    #    ที่เขียนบันได `ขึ้น`/`ขึ้นมาก`/`ลง` ครบแล้ว **1/24**. แก้พรอมต์แล้วยังแทบไม่ขยับ ⇒
    #    ปัญหาไม่ได้อยู่ที่ *คำสอน* แต่อยู่ที่ฟิลด์นี้ไม่เคยถูก **ถาม** ในเทิร์นนั้นจริง ๆ
    #    (`tests/corruption_prompt_ab_live.py` รันซ้ำได้)
    # 🔑 บอก **สถานะของข้อมูล** ไม่ใช่แค่ขอข้อมูล — "เครื่องไม่มีทางอื่นรู้เรื่องนี้เลย" คือครึ่งที่
    #    ทำให้ครั้งที่ 8 ได้ผล (`pulsarprime_turn_directive`)
    # ⛔ **ปิดปากตัวเองด้วยสิ่งที่มันขอ**: ประโยคสุดท้ายทำให้ `คงที่` เป็นคำตอบที่ถูกและง่าย ⇒
    #    directive ที่ดันให้เฟ้อจะถูกตัวมันเองห้ามไว้ (บทเรียน directive ที่ใช้ไม่ได้ไม่ฟรี)
    # 📌 เงียบสนิทเมื่อไม่มีใครให้ตัดสิน และเงียบทั้งใบเมื่อปิดโหมดผู้ใหญ่ ⇒ แคมเปญที่ไม่เกี่ยว
    #    จ่าย 0 ตัวอักษร เหมือน `_gated` ข้างบน
    if _mature and rows:
        ask["turn_directive"] += (
            " ALSO REQUIRED THIS TURN: decide corruption_move for each character above. This is the "
            "one axis the engine cannot infer from anything else it holds — desire, arousal, shame "
            "and submission each move on their own evidence, and not one of them records that a "
            "person's own line has moved. If you do not report it, nothing else ever will. Answer "
            "คงที่ when the turn genuinely did not move it: that is the correct answer on most "
            "turns and reporting it costs nothing.")
    payload = {"model": sec["model"], "temperature": 0.1,
               "messages": [{"role": "system", "content": npc_labels_prompt(_mature)},
                            {"role": "user",   "content": json.dumps(ask, ensure_ascii=False)}],
               "response_format": {"type": "json_object"}, "stream": False}
    headers = {"Authorization": f"Bearer {sec['api_key']}"} if sec.get("api_key") else {}
    return H._chat_json(sec["url"], payload, headers, timeout=30, retries=1, tag="npc_labels",
                      valid=lambda o: isinstance(o, dict) and isinstance(o.get("npcs"), list))

# ═══ ลู่งานของ NPC · P8 — ผู้เขียนแผนหลัก (2026-08-29-tasklane) ═══════════════════════════════
# 🔴 รูที่ใหญ่ที่สุดของทั้งชั้น: วัดจากการ์ดจริงทั้งเครื่อง **62 ใบ มี `plan[]` ที่เดินได้แค่ 10 ใบ = 16%**
#    (มี `goal` เป็นข้อความ 17 ใบ · มีเป้าหมายแต่ไม่มีแผนเลย 7 ใบ). ตัวอย่างจริง: `ไปไหนดี` เรนะ
#    goal = *"ส่งสินค้าให้ถึงมือลูกค้าก่อนกำหนดสามวัน"* — **ไม่มีแผนสักขั้น** ⇒ ทุกคนตกลงมาวนอยู่ที่
#    แผนย่อยใบเดียว เพราะชั้นบนว่างเปล่า. เจ้านาย: *"ให้เอไออ่านประวัติตัวละครนั้นแล้วสร้างแผนหลักเองเลย"*
#
# 🔑🔑 **ทำไมต้องเป็นพาสแยก ไม่ยัดเข้ารอบสอง**: payload ของ `npc_label_pass` คือ
#    `{npcs, player_action, narration}` — **ไม่มี bio ไม่มีลอว์ของโลก ไม่มีแผนที่**. ของพวกนั้นใหญ่
#    (bio ใบละ ~1,500 ch) และใช้ **นาน ๆ ครั้ง** ⇒ ยัดเข้ารอบสองคือจ่ายทุกเทิร์นตลอดกาลเพื่อคำถาม
#    ที่ถามครั้งเดียวจบ. รูปเดียวกับตัวป้อนที่สองของป้ายห้อง (95 ห้อง × 584 ch ครั้งเดียวจบ ≈ 32 ch/เทิร์น)
#
# 🔑 **ไม่ชนกำแพงกันรถไฟ**: *ตั้งใจว่าจะทำ* ≠ *ทำสำเร็จแล้ว*. พาสนี้ให้ตัวละครมี**ความตั้งใจ** เท่านั้น
#    — มันไม่เคยเลื่อนขั้นให้ใคร. ตัวที่เลื่อนคือ `apply_npcs` (คนมีแถว) กับ `tick_plan_clock`
#    (คนไม่มีแถว · 2026-09-03) และทั้งคู่เดินได้ **อย่างมากขั้นเดียวต่อเทิร์น** ตามงบที่โมเดลตั้งเอง
PLAN_AUTHOR_PER_TURN  = 2     # กี่ใบต่อเทิร์น — กระจายต้นทุนแทนที่จะจ่ายก้อนเดียว
PLAN_AUTHOR_BIO_CHARS = 900   # bio ต่อใบ · ตัวคุมราคาจริงของพาสนี้
PLAN_AUTHOR_RETRY     = 200   # เทิร์นก่อนจะยอมถามคนที่เคยตอบว่า "ไม่มีแผน" ซ้ำ

def plan_author_prompt() -> str:
    return read_prompt(H.PROMPTS / "Auditor" / "PlanAuthor.txt")

def _has_walkable_plan(prof: dict) -> bool:
    steps, _ = H._plan_steps((prof or {}).get("plan"))
    return bool(steps)

def _plan_author_targets(db: Path, in_scene: set, turn: int, limit: int) -> list:
    """คนที่ยังไม่มีแผนหลักที่เดินได้ · เรียงตามความใกล้ฉาก.

    🔑 **ตัวดับอยู่ที่ `plan_authored_turn` ไม่ใช่ที่ "มีแผนหรือยัง"** — ถ้าดับด้วยการมีแผน คนที่โมเดล
    ตอบว่า *"คนนี้ไม่มีอาร์คของตัวเอง"* (แผนว่าง ซึ่งเป็นคำตอบจริง) จะถูกถามซ้ำทุกเทิร์นตลอดกาล.
    รูปเดียวกับ `asked` ของใบงาน: **"ตอบแล้วว่าไม่มี" ต้องแยกจาก "ยังไม่เคยถูกถาม"**.
    ยอมถามซ้ำหลัง PLAN_AUTHOR_RETRY เทิร์น เพราะคนที่ชีวิตยังไม่มีรูปตอนเทิร์น 20 อาจมีตอนเทิร์น 300."""
    base = db / "NPCs"
    if not base.is_dir():
        return []
    _pck = H.pc_identity_keys(db)      # ลู่นี้ไล่ดิสก์เอง ไม่ผ่าน _load_npcs ⇒ ต้องมีพื้นของตัวเอง
    out = []
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        prof = H.load_json(d / "Profile.json")
        if not prof.get("npc_id") or H._has_walkable_plan(prof):
            continue
        if H.is_pc_row(prof, _pck):    # แถวผีของผู้เล่น = อย่าเสียคอลโมเดลเขียนแผนชีวิตให้เขา
            continue
        if H.is_dead_row(prof):        # deadstate: เหตุผลเดียวกันเป๊ะ — คนตายไม่มีชีวิตให้วางแผน
            continue
        asked = prof.get("plan_authored_turn")
        if isinstance(asked, int) and int(turn) - asked < PLAN_AUTHOR_RETRY:
            continue
        if not str(prof.get("bio") or prof.get("descriptor") or "").strip():
            continue                      # ไม่มีอะไรให้อ่าน = ถามไปก็ตอบไม่ได้ ⇒ ไม่จ่ายค่าถาม
        out.append((0 if d.name in (in_scene or set()) else 1,
                    -int(prof.get("last_seen_turn") or 0), d.name))
    out.sort()
    return [n for _, _, n in out[:max(0, int(limit))]]

def plan_author_pass(db: Path, sec: dict, cfg: dict, index: dict, turn: int,
                     targets: list) -> dict | None:
    """พาสแยก: อ่านว่าเขาเป็นใครและโลกนี้มีกฎอะไร → เขียนแผนหลักใบใหม่ให้. เขียนดิสก์ = งานของ
    `apply_plan_author` เพื่อให้วัดพาสนี้ได้โดยไม่แตะแคมเปญ (รูปเดียวกับ `npc_label_pass`)."""
    if not targets:
        return None
    if not sec.get("api_key") or str(sec.get("api_key", "")).startswith("YOUR_"):
        return None
    rows = []
    for nid in targets:
        prof = H.load_json(db / "NPCs" / nid / "Profile.json")
        if not prof.get("npc_id"):
            continue
        # P4 · แยก *กิจวัตร* ออกจาก *คิวงาน* ก่อนส่ง. เดิมทั้งสองถูกส่งปนกันในช่อง `todo` ช่องเดียว
        # ⇒ ผู้เขียนแผนอ่าน "ไปทำงานที่อู่ซ่อมยาน" (ซึ่งเครื่องหว่านมาจากกิจวัตร) แล้วเขียนแผนว่า
        # "ไปทำงานที่อู่ซ่อมยานตามปกติ" — วัดจริง **5 จาก 6 การ์ด = 83.3% ซ้ำข้ามลู่**
        # ⭐ ส่งเป็น *น้ำหนัก* ไม่ใช่ *กำแพง*: พรอมต์บอกว่า "นี่คือสิ่งที่เขาทำอยู่แล้วทุกวัน แผนควร
        #    เป็นอย่างอื่น" — ไม่ได้ห้ามคำไหน เพราะบางทีแผนที่ถูกก็คือการทำกิจวัตรนั้นให้ดีขึ้นจริง ๆ
        #    (พิสูจน์แล้วใน routine_lane: ค่าที่เต็มควรเปลี่ยนน้ำหนัก ไม่ใช่สั่งทับ)
        _tm  = prof.get("todo_meta") if isinstance(prof.get("todo_meta"), dict) else {}
        _all = [t for t in (prof.get("todo") or []) if isinstance(t, str) and t.strip()]
        _hab = [t for t in _all if str((_tm.get(t) or {}).get("src") or "") == "routine"]
        _own = [t for t in _all if t not in _hab]
        _rt  = H._clean_routine(prof.get("routine"))
        _hab += [str(v) for v in (_rt.get("by_part") or {}).values()
                 if str(v).strip() and str(v) not in _hab]
        row = {"npc_id": nid,
               "name": str(prof.get("name") or nid),
               "descriptor": str(prof.get("descriptor") or "")[:200],
               "bio": str(prof.get("bio") or "")[:PLAN_AUTHOR_BIO_CHARS],
               "goal": str(prof.get("goal") or ""),
               "knowledge": str(prof.get("knowledge") or "")[:400],
               "todo": _own[:H.TODO_PROMPT_MAX],
               "where": str(prof.get("where") or "")}
        if _hab:
            row["routine"] = _hab[:6]
        rows.append(row)
    if not rows:
        return None
    _laws = [str(l.get("text") or l.get("law") or l.get("law_id") or "")
             for l in (H.load_json(db / "World" / "06_Active_Laws.json").get("laws") or [])
             if isinstance(l, dict) and l.get("is_active", True)][:15]
    _cur, _known = _known_location_names(db)
    # โลกมาจาก **สมุดโลก** ไม่ใช่ไฟล์ลอว์อย่างเดียว — 🩸 บทเรียนที่ Premise เคยเจอ: ไฟล์ลอว์ของบาง
    # แคมเปญเป็น `{"laws": []}` เปล่า ๆ ทั้งที่สมุดโลกมีของครบ ⇒ อ่านลอว์อย่างเดียวคือส่งโลกว่างไปให้
    _wb = [str(e.get("text") or e.get("content") or e.get("summary") or "")[:180]
           for e in (H.load_json(db / "World" / "00_Worldbook.json").get("entries") or [])
           if isinstance(e, dict)]
    ask = {"npcs": rows,
           "world": [x for x in _wb if x][:12],
           "laws": [x for x in _laws if x][:15],
           "places": _known[:40],
           # 🩸 เดาลายเซ็นผิดสองรอบตรงนี้: `world_time_line` กิน *ผลของ* `world_time_parts` ไม่ใช่ index
           #    และผลของมันเป็นรูป `[T:…]` ที่ออกแบบมาให้เครื่องอ่าน ไม่ใช่ให้คนอ่าน — พาสนี้อยากได้
           #    วันที่แบบที่มนุษย์อ่านออก เพราะมันกำลังคิดแทนมนุษย์คนหนึ่งว่าพรุ่งนี้จะทำอะไร
           # ปฏิทินของโลกเอง ถ้ามี — ไม่งั้นโมเดลวางแผนโดยอ้างปีที่ไม่มีใครในเรื่องเคยได้ยิน
           "date": f"{ingame_date_str(index, TIME_MODE_CAL, world_calendar(H.load_json(db / 'World' / '01_Geography.json')))} "
                   f"{ingame_time_str(index)}"}
    payload = {"model": sec["model"], "temperature": 0.4,
               "messages": [{"role": "system", "content": plan_author_prompt()},
                            {"role": "user",   "content": json.dumps(ask, ensure_ascii=False)}],
               "response_format": {"type": "json_object"}, "stream": False}
    headers = {"Authorization": f"Bearer {sec['api_key']}"} if sec.get("api_key") else {}
    return H._chat_json(sec["url"], payload, headers, timeout=30, retries=1, tag="plan_author",
                      valid=lambda o: isinstance(o, dict) and isinstance(o.get("npcs"), list))

def apply_plan_author(db: Path, out: dict, index: dict, turn: int, targets: list) -> list:
    """พับคำตอบลงการ์ด. **ทุกคนที่ถูกถามได้ตราประทับ ไม่ว่าจะตอบว่าอะไร** — รวมถึงคนที่โมเดลเงียบใส่
    ทั้งใบ: เงียบก็เป็นคำตอบชนิดหนึ่งที่นี่ (ต่างจากในเทิร์นเล่นจริง) เพราะถ้าไม่ประทับ พาสนี้จะถามคนเดิม
    ซ้ำทุกเทิร์นตลอดกาล — และ *directive ที่ใช้ไม่ได้ไม่ฟรี*."""
    got = {}
    for n in ((out or {}).get("npcs") or []):
        if isinstance(n, dict) and str(n.get("npc_id") or "").strip():
            got[str(n["npc_id"]).strip()] = n
    moved = []
    for nid in (targets or []):
        f = db / "NPCs" / nid / "Profile.json"
        if not f.exists():
            continue
        prof = H.load_json(f)
        if not prof.get("npc_id"):
            continue
        prof["plan_authored_turn"] = int(turn)
        n = got.get(nid) or {}
        steps, meta = H._plan_steps(n.get("plan"))
        # ⛔ กำแพงเดียวกับที่ชั้น plan มีอยู่แล้ว: แผนที่มีแต่การรอ ไม่ใช่แผน
        if steps and all(H._PLAN_PASSIVE_RE.match(x) and not meta[i].get("waits_for")
                         for i, x in enumerate(steps)):
            steps, meta = [], []
        if steps:
            prof["plan"]            = steps
            prof["plan_meta"]       = meta
            prof["plan_step"]       = 0
            prof["plan_step_turn"]  = int(turn)
            prof["plan_step_clock"] = absolute_minutes(index)
            prof["blocked_count"]   = 0
            # 🪦 R4 (2026-09-03-countdown P2): `plan_budget` เลิกเขียนแล้ว — และถอดได้ *ตอนนี้*
            #    เพราะของแทนเพิ่งมี. มันเคยเป็นเคาน์ดาวน์ที่ **ไม่มีผู้อ่านสักราย** (grep ทั้ง `web/`
            #    และ `ui/app/assets/js/` = 0) แต่การ์ดจริง 8 ใบถือเลข 120-600 ไว้เปล่า ๆ.
            #    งบของ *ทั้งแผน* อนุมานได้จากผลรวมของ `plan_meta[i].min` ⇒ เก็บไว้อีกช่องคือ
            #    **เลขคู่ขนาน** ที่กฎประจำห้าม (ดู `plan_budget_of` ที่คำนวณสดแทน)
            #    ⏳ เคยลองถอดใน P1 แล้วถอยกลับ เพราะตอนนั้น `min` ยังไม่มี — ถอดก่อนของแทนมาถึง
            #    คือทิ้งคำตอบของโมเดลโดยไม่มีอะไรรับ และบังคับให้ต้องไปแก้เทสเขียวให้ผ่าน
            #    ⛔ ของที่เขียนลงดิสก์ไปแล้วไม่ลบ — ลบไม่ย้อนคืน และไม่มีใครอ่านมันอยู่แล้ว
            moved.append(nid)
        # goal เติมได้เฉพาะตอนที่ยังว่าง — เป้าหมายที่ผู้เขียนใส่ไว้เองห้ามถูกทับ
        if not str(prof.get("goal") or "").strip() and str(n.get("goal") or "").strip():
            prof["goal"] = str(n["goal"]).strip()[:200]
        H.save_json(f, prof)
    return moved

def apply_npc_labels(db: Path, out: dict, briefing: dict, index: dict, turn: int,
                     cfg: dict, r1_location: str = "", r1_needs: dict | None = None,
                     narration: str = "") -> list:
    """Fold the second pass's report into state. Returns the npc_ids actually moved.

    Two rules carry this function. FIRST, it fills gaps only: a label the main Auditor already sent
    for that character this turn wins, so the two passes can never both move one value and a turn
    the first pass handled comes out identical. SECOND, it reuses the existing fold paths rather
    than writing state itself — _apply_rel_deep for the bond, arousal_step for the meter,
    fold_body_into for clothing, _apply_appearance for the PC, apply_location for the map — so every
    guard already proven there (a refusal LOCKS, the ladder may refuse, the mature ceiling, an
    unknown slot is ignored rather than written) holds here for free instead of being
    re-implemented and drifting.

    The visible layer is the one place rule ONE reads differently, and deliberately: with
    body_label_mode on, pass one's clothing and posture were dropped before they were ever applied,
    so there is no gap to fill and no competing author — this pass simply IS the writer. That is
    the same shape rel_label_mode already uses for trust/affection, and for the same reason: a
    field the crowded pass gets wrong cannot be repaired by a second pass that defers to it.
    `r1_location` keeps location on the ORIGINAL rule instead, because pass one gets that one right
    when it speaks at all — it just often says nothing."""
    moved = []
    if not isinstance(out, dict):
        return moved
    sent = {}                                          # what pass ONE already said, per character
    for p in (briefing.get("npc_profiles") or []):
        if isinstance(p, dict) and p.get("npc_id"):
            keys = {k for k in H.NPC_LABEL_MOVES if k != "arousal_move" and p.get(k)}
            if ((p.get("body") or {}) if isinstance(p.get("body"), dict) else {}).get("arousal"):
                keys.add("arousal_move")
            sent[str(p["npc_id"])] = keys
    _mature = H.mature_on(cfg)
    # With the label mode off, pass ONE is still the writer for these two — so this pass must not
    # touch them at all, or one value would have two authors, which is the one thing this whole
    # second pass was built never to allow.
    _skip = set() if H.rel_label_mode(cfg) else {"trust_move", "affection_move"}
    _body = H.body_label_mode(cfg)
    now_min = absolute_minutes(index)
    for n in (out.get("npcs") or []):
        if not isinstance(n, dict):
            continue
        nid = str(n.get("npc_id") or "").strip()
        folder = db / "NPCs" / H._safe_name(nid) if nid else None
        if not nid or not folder or not folder.is_dir():
            continue                                   # never create a character from this pass
        already = sent.get(nid, set())
        # A label this pass does not recognise is dropped HERE rather than deeper in: the fold
        # functions read an unknown label as "no move", which is correct but would still have us
        # opening the file and re-defaulting its schema for a reply that said nothing usable.
        fresh = {k: str(n.get(k)).strip() for k in H.NPC_LABEL_MOVES
                 if n.get(k) and k not in already and k not in _skip and _is_npc_label(k, n.get(k))}
        # consent / boundaries moved here from Core/41_npc_bonds.txt (P1, 2026-08-22). They are not
        # *_move labels and never were — _apply_rel_deep reads these three keys off the dict
        # directly, with the refusal LOCK and the accumulate-only rule already implemented there —
        # so they are forwarded as-is rather than squeezed through the move-label filter, which
        # would have rejected every one of them for not being a move word.
        for _k in ("consent", "consent_release", "boundaries_add"):
            if _k not in already and n.get(_k) not in (None, "", []):
                fresh[_k] = n[_k]
        nbody = n.get("body") if (_body and isinstance(n.get("body"), dict)) else None
        nscar = n.get("scar_add") if isinstance(n.get("scar_add"), list) else None
        # 🩸🩸 ช่องใหม่ต้องถูกเพิ่มใน **ประตูทั้งสองชั้น** (ที่นี่ และที่ก้อน profile ข้างล่าง) —
        #    ลืมชั้นนี้ไปครั้งหนึ่งตอนลง แล้วเทส P3/P8 ฟ้องว่ามิเตอร์ไม่ขยับสักนิด ทั้งที่โค้ดพับค่า
        #    ถูกทุกบรรทัด: แถวที่รายงาน *เฉพาะ* ความต้องการ (กินข้าวเฉย ๆ ไม่เปลี่ยนเสื้อผ้า
        #    ไม่บาดเจ็บ) ถูก `continue` ทิ้งตั้งแต่ตรงนี้ ⇒ ไม่มีเทิร์นไหนเดินไปถึงตัวพับเลย
        #    🔑 ไม่ผูกกับ body_label_mode: ความต้องการไม่ใช่ "ชั้นที่ตาเห็น" และลู่ของ PC ก็ไม่ผูก
        nneeds = n.get("body_needs") if isinstance(n.get("body_needs"), dict) else None
        # 🩸🩸 ช่องใหม่ต้องถูกเพิ่มที่ประตูชั้นนี้ด้วย — แถวที่รายงาน *เฉพาะ* ประตู (เงื่อนไขเข้า
        #    แต่ฉากไม่ได้ขยับอย่างอื่นเลย) จะถูก `continue` ทิ้งตั้งแต่บรรทัดล่าง แล้วไม่มีเทิร์นไหน
        #    เดินไปถึงตัวพับ · เป็นรอยเดิมเป๊ะกับที่ `body_needs` เคยโดนตอนลง
        ngates = [f for f in (n.get("gate_open") or []) if isinstance(f, str)] \
            if isinstance(n.get("gate_open"), list) else []
        nhits  = n.get("cond_hit") if isinstance(n.get("cond_hit"), dict) else None
        if not fresh and not nbody and not nscar and not nneeds and not ngates and not nhits:
            continue
        changed = False
        rel_labels = {k: v for k, v in fresh.items() if k != "arousal_move"}
        if rel_labels or ngates or nhits:
            rel = H.load_json(folder / "Relationships.json")
            if isinstance(rel, dict) and rel:
                before = json.dumps(rel, ensure_ascii=False, sort_keys=True)
                # ปลดประตู **ก่อน** พับป้าย — เทิร์นที่ปลดล็อกคือเทิร์นที่เหตุการณ์นั้นเกิด และ
                # ป้ายที่มากับมันควรนับในเทิร์นเดียวกัน ไม่ใช่รอเทิร์นหน้า
                for _gf in ngates:
                    if _gf in H.REL_LABEL_FIELDS and _gf in H.mature_axes(_mature):
                        H.gate_open(rel, _gf)
                H.gate_apply_hits(rel, rel_labels, nhits or {}, _mature)
                H._apply_rel_deep(rel, rel_labels, turn, mature=_mature, cfg=cfg)
                if json.dumps(rel, ensure_ascii=False, sort_keys=True) != before:
                    H.save_json(folder / "Relationships.json", rel)
                    changed = True
        # ONE load/save of the profile for both halves of the body. Two of them would mean the
        # second read a copy that predated the first's write, and the earlier change would vanish.
        if fresh.get("arousal_move") or nbody or nscar or nneeds:
            prof = H.load_json(folder / "Profile.json")
            if isinstance(prof, dict) and prof:
                if nscar:
                    _core = prof.get("core") if isinstance(prof.get("core"), dict) else None
                    # No core = a character the build tab never wrote. Nothing to hang a permanent
                    # mark on, and fabricating one here would invent a card out of a single turn.
                    if _core and H.apply_scar_add(_core, nscar):
                        prof["bio"] = H._compose_bio(_core, mature=_mature) or prof.get("bio", "")
                        H.save_json(folder / "Profile.json", prof)
                        changed = True
                now    = H.npc_now(prof)
                before = copy.deepcopy(now)              # deep: the slot writes mutate now["outfit"]
                if nbody:
                    H.fold_body_into(now, nbody)
                # ⑨ ขาออกของความต้องการ. จนถึง 2026-08-28 มิเตอร์ของ NPC เป็นเฟืองทางเดียว:
                # tick_npc_bodies ดันหิว/กระหาย/ปวดฉี่ขึ้นทุกชั่วโมงในเกม แต่ไม่มีช่องไหนพามันลงได้เลย
                # เพราะโครง `npcs[]` ไม่เคยมีคีย์นี้ (มีแต่ของ PC). วัดบนเซฟจริงตอนลง: NPC ที่มีมิเตอร์
                # **ตันสุดขั้วครบ 5/5 ใบ** — ทั้งสามใบใน `ไปๆ` อยู่ที่ อิ่ม 0 · ชุ่มคอ 0 · ปวดฉี่ 100
                # ⇒ แทรกเกอร์บอกผู้เล่าทุกเทิร์นว่าคนนี้กำลังจะขาดน้ำตาย แล้วผู้เล่าก็เขียนฉากเดิมซ้ำ
                # ไม่มีอะไรที่ตัวละครทำได้แล้วทำให้มันหาย. รอยเดียวกับ body_needs_ui: กฎถึงมือโมเดล
                # แต่ `[O]` ไม่มีช่องให้ตอบ ⇒ ต้องลงคู่กัน ช่องในโครง + กฎ ไม่งั้นได้ 0 เทิร์น
                #
                # ไม่ต้องมียามกันนับซ้ำแบบฝั่ง PC (`r1_needs`): รอบแรกไม่มีช่อง body_needs ของ NPC เลย
                # ⇒ รอบสองเป็น *ผู้เขียนคนเดียว* ของแกนนี้ ไม่มีคู่แข่งให้ชน
                if nneeds:
                    H.apply_body_needs(now, nneeds)   # ฟังก์ชันเดียวกับ PC — ยามทุกตัวติดมาเอง
                if fresh.get("arousal_move"):
                    # adv_min=0: the clock already advanced once this turn in tick_npc_bodies, and a
                    # meter that decayed twice for one turn would drift away from the PC's, which is
                    # the exact failure arousal_step exists as one shared function to prevent.
                    lvl, _peaked = H.arousal_step(now, H.ar_label(fresh["arousal_move"], _mature),
                                                H.ar_dials(cfg), 0, now_min, cfg,
                                                refr_default=H.npc_refractory_min(cfg))
                    now["arousal"] = lvl
                    # …and STAMP it (2026-08-16, npcrefract). This pass runs after the narration is
                    # written, so a peak it learns about can never light this turn's cue — but the
                    # stamp is what every LATER turn reads to know a peak happened at all. Dropping
                    # `_peaked` on the floor meant a peak only this pass saw left no trace anywhere:
                    # no refractory window, so the next turn's identical report was treated as a
                    # first peak, and no NPC_BLANKED for the minutes after. It is the same shape as
                    # the timbre writer that had no caller — a value computed correctly and then
                    # discarded reads, from every direction, exactly like a value never computed.
                    if _peaked:
                        now["peak_at_min"] = now_min
                        now["arousal"]     = H.AR_AFTER_PEAK
                if now != before:
                    prof["now"] = now        # npc_now returns a normalized COPY — same write-back
                    H.save_json(folder / "Profile.json", prof)   # tick_npc_body depends on
                    changed = True
        if changed:
            moved.append(nid)
    # The PC's visible layer, through the PC's own fold path. Only the three keys this pass owns
    # are forwarded: outfit_desc, grooming and position_with stay pass one's, so turning this mode
    # off leaves nothing half-moved.
    if _body and isinstance(out.get("pc"), dict):
        pc = out["pc"]
        au = {k: pc[k] for k in ("outfit", "posture", "removed_at") if pc.get(k)}
        if au:
            H._apply_appearance(au, db)
    # The PC's permanent marks, deliberately OUTSIDE the `_body` gate above — same reason as the cast
    # side: that switch owns the transient layer, and a scar is canon that has to outlive it.
    if isinstance(out.get("pc"), dict) and isinstance(out["pc"].get("scar_add"), list):
        _mp = db / "PC" / "02_Mental.json"; _mj = H.load_json(_mp)
        _mpr = _mj.get("profile") if isinstance(_mj.get("profile"), dict) else None
        if isinstance(_mpr, dict):
            _pcore = _mpr.get("core") if isinstance(_mpr.get("core"), dict) else {}
            if H.apply_scar_add(_pcore, out["pc"]["scar_add"]):
                _mpr["core"] = _pcore
                _mj["profile"] = _mpr
                H.save_json(_mp, _mj)
    # ⑪ กิน/ดื่ม/ปลดทุกข์ — ย้ายมาที่นี่ 2026-08-23 (needspass2). เจ้านายเจอเอง: *"ฉันสั่งกินข้าว
    # แล้วมันเอาน้ำมากินด้วย แต่น้ำไม่ถูกนับ"*.
    #
    # 🔑🔑 ต้นเหตุเป็น *ลำดับ* ไม่ใช่พรอมต์อ่อน: รอบแรกตอบ **ก่อน** ผู้เล่าจะเขียน ⇒ อินพุตของมันมี
    #    แค่ `player_input` + ประวัติ ⇒ อะไรที่ผู้เล่าเติมเองในบทบรรยาย มันไม่มีวันเห็น. และ
    #    `45_status.txt` ก็สั่งมันว่า *"only when the narration shows it"* — **สั่งให้ดูสิ่งที่มัน
    #    มองไม่เห็น** ⇒ โมเดลทำถูกที่สุดเท่าที่ทำได้แล้ว ความผิดอยู่ที่โครง.
    #    วัดล็อกจริง: 7 เทิร์นที่รอบแรกรายงานกิน/ดื่ม → ตกน้ำไป 2 (T7 ยกชามดื่มน้ำซุป · T16 จิบขวดน้ำ).
    #
    # 🔑 ไม่ยึดกับ `_body` (body_label_mode) โดยตั้งใจ — สวิตช์นั้นถามว่า "ใครเป็นเจ้าของชั้นที่
    #    *มองเห็น*" ส่วนลู่นี้ไม่มีเจ้าของคนอื่นให้แย่ง มันมีแต่ช่องที่ไม่มีใครกรอก.
    #
    # กันนับซ้ำด้วย **กฎเติมช่องว่างรายช่อง** (กฎข้อ ONE ของฟังก์ชันนี้): ช่องไหนรอบแรกพูดแล้ว
    # รอบสองห้ามแตะ — รอบแรกลงมิเตอร์ไปแล้วตั้งแต่ apply_changes. เหลือเฉพาะช่องที่เงียบ.
    _pcn = (out.get("pc") or {}).get("body_needs") if isinstance(out.get("pc"), dict) else None
    if isinstance(_pcn, dict) and _pcn:
        _said = {k for k, v in (r1_needs or {}).items() if v}
        _gap  = {k: v for k, v in _pcn.items() if k not in _said and v}
        if _gap:
            _pp = db / "PC" / "01_Physical.json"
            _ph = H.load_json(_pp)
            if isinstance(_ph, dict) and _ph and H.apply_body_needs(_ph, _gap):
                H.save_json(_pp, _ph)
    # 🚪 ฉากย้ายที่ในคำตอบ *ใบเดียวกัน* นี้ไหม — ต้องรู้ให้ได้ **ก่อน** apply_location เขียนที่ใหม่ทับ
    #    ไม่งั้นอีกสามบรรทัดถัดไปคำถามนี้จะตอบว่า "ไม่ย้าย" เสมอ.
    #
    # 💥 วัดจากล็อกจริง `ไปๆ` T92-96: **รอบแรกไม่ได้ย้ายฉากเลยสักเทิร์น — รอบสองย้ายเองทั้งหมด**
    #    ⇒ สัญญาณ "ฉากย้าย" หาจาก `r1_location` ไม่ได้ ต้องอ่านจากคำตอบของรอบสองเอง.
    # 📊 วัดทั้งแคมเปญ `ไปๆ` (102 เทิร์น): ฉากย้ายโดยรอบสอง 9 ครั้ง · **โดยรอบแรก 5 ครั้ง** ⇒ อ่าน
    #    จากคำตอบรอบสองอย่างเดียวจะพลาด 36% ของการย้ายทั้งหมด · `r1_location` คือชื่อที่รอบแรกสั่งย้าย
    #    (ส่งมาโดยคนเรียก) และพรอมต์รอบแรกสั่งให้ส่งเฉพาะตอนย้ายจริง ⇒ มีค่า = ย้าย ไม่ต้องเทียบซ้ำ
    #    — เทียบไม่ได้ด้วยซ้ำ เพราะรอบแรก apply_location ไปตั้งแต่ก่อนผู้เล่าเขียน แผนที่จึงเป็นที่ใหม่แล้ว
    # 🩸 `loc_label_mode` ต้องคุมครึ่งล่างด้วย — ปิดลู่สถานที่แล้วยังอ่าน `out["location"]` คือการ
    #    ใช้ข้อมูลจากลู่ที่ไม่ได้เปิด · `status_continuity_test` S6.1 ("ปิดสองสวิตช์ = ไม่มีอะไรขยับ
    #    บนดิสก์แม้แต่ไบต์เดียว") จับได้ · ครึ่งบน (`r1_location`) ไม่ขึ้นกับสวิตช์นี้ เพราะเป็นของ
    #    รอบแรก — สวิตช์นี้ถามว่า *รอบสอง* เป็นเจ้าของเรื่องสถานที่ไหม ไม่ได้ถามว่าฉากย้ายไหม
    _moved_to = (H._as_text((out.get("location") or {}).get("name"))
                 if H.loc_label_mode(cfg) and isinstance(out.get("location"), dict) else "")
    _scene_moved = (bool(str(r1_location or "").strip())
                    or (bool(_moved_to) and _moved_to != _known_location_names(db)[0]))
    # Location, on the ORIGINAL gap-fill rule: pass one spoke, pass two stays out of it.
    if H.loc_label_mode(cfg) and not str(r1_location or "").strip():
        lu = out.get("location")
        if isinstance(lu, dict) and str(lu.get("name") or "").strip():
            H.apply_location(lu, db)
    # P5b · กิจวัตรลงการ์ด — ของถาวรของตัวละคร ไม่ใช่ผลของเทิร์นนี้ จึงพับตรงนี้ ไม่ผ่าน apply_npcs
    # (ซึ่งเป็นเจ้าของ "สิ่งที่เทิร์นนี้ทำให้ขยับ") · ยามของผู้เขียนอยู่ใน apply_routine
    for _r in (out.get("npcs") or []):
        if not isinstance(_r, dict) or not isinstance(_r.get("routine"), dict):
            continue
        _nid = _label_npc_id(db, _r.get("npc_id"), _r.get("name", ""), _r.get("descriptor", ""))
        if not _nid:
            continue
        _pp = db / "NPCs" / _nid / "Profile.json"
        _pf = H.load_json(_pp)
        if isinstance(_pf, dict) and H.apply_routine(_pf, _r["routine"]):
            H.save_json(_pp, _pf)
            if _nid not in moved:
                moved.append(_nid)
    # P4 · ป้ายของห้องที่ฉาก *อยู่ตอนนี้* — คนละคีย์กับ `location` เพราะเป็นคนละคำถาม (ดู apply_loc_can).
    # ⚠️ ข้ามเมื่อฉากย้ายจริงในเทิร์นนี้: คำสั่งถูกสร้างตอน *ก่อน* โมเดลตอบ ⇒ มันตอบเรื่องห้องเก่า
    #    แต่ current_location เป็นห้องใหม่ไปแล้ว · ติดป้ายตอนนั้น = ยกป้ายครัวไปแปะห้องนอน
    if H.loc_label_mode(cfg) and not _scene_moved and "loc_can" in (out or {}):
        H.apply_loc_can(out.get("loc_can"), db)
    # The card itself, through the fold path pass ONE has always used. Deliberately not a second
    # implementation: apply_npcs owns the plan-revision guard, the passive-plan collapse guard, the
    # present/last_seen/away_clock stamps and the RETURNED cue, and every one of those would have to
    # be re-derived here — which is how the two halves of a rule drift apart. It runs LAST so it
    # reloads a Profile.json that already carries this turn's body fold.
    rows = _labels_to_card_rows(out, db, turn, briefing, scene_moved=_scene_moved,
                                narration=narration)
    # คนที่บทเพิ่งพาขึ้นเวที — เข้า batch เดียวกัน ไม่ใช่ apply_npcs รอบที่สอง: `apply_npcs` เป็น
    # เจ้าของ present/last_seen/away_clock และเรียกมันสองรอบในเทิร์นเดียวคือการให้ยามชุดเดียวกัน
    # ตัดสินสองครั้งบนสภาพที่ต่างกันเอง. ต่อท้ายเพราะแถวของคนเดิมควรถูกพับก่อนคนใหม่เสมอ.
    rows = rows + H._new_cast_rows(out, db, turn, narration=narration)
    if rows:
        H.apply_npcs(rows, db, turn)
        moved.extend(r["npc_id"] for r in rows if r["npc_id"] not in moved)
    return moved


CARD_LABEL_FIELDS = ("mood", "goal", "todo", "todo_finished", "plan", "plan_progress",
                     "plan_revise_reason", "descriptor", "name", "name_known", "relation",
                     "where")

def _label_npc_id(db: Path, given_id, name="", descriptor="") -> str:
    """ชื่อโฟลเดอร์จริงของคนที่รอบสองพูดถึง · `""` เมื่อชี้ไม่ได้ — **ห้ามสร้างใครใหม่จากทางนี้**.

    เดิมที่นี่เช็คโฟลเดอร์ตรง ๆ จากสตริงที่โมเดลส่งมา ไม่มีตัวเทียบชื่อเลย ทั้งที่รอบแรกมี
    (`_resolve_npc_id`) — และวัดจากเซฟจริงแล้วว่าความต่างนั้นกินใบทิ้งจริง: เทิร์นที่รายชื่อว่าง
    โมเดลไม่มี id ให้ก๊อปตามที่พรอมต์สั่ง มันจึงเขียน `yumi` แทน `yumi-warkner` แล้วทั้งใบหายเงียบ
    (39 เทิร์นติดในแคมเปญ `ไปๆ`). ข้อ A ปิดต้นเหตุนั้นไปแล้ว — ข้อนี้คือเข็มขัด เผื่อโมเดลย่อชื่อ
    ด้วยเหตุอื่น.

    ชั้นสุดท้ายรับเฉพาะ **คำนำหน้าที่ตรงเพียงคนเดียว** ตรงรอยต่อขีด (`yumi` → `yumi-warkner`):
    กำกวมเมื่อไหร่คืนค่าว่าง ไม่เลือกข้าง — เดาผิดที่นี่คือเขียนอารมณ์/ความรู้ของคนหนึ่งลงใบอีกคน
    ซึ่งแพงกว่าการทิ้งใบไปเฉย ๆ มาก."""
    got = H._safe_name(H._resolve_npc_id(db, given_id, name or "", descriptor or ""))
    if got and (db / "NPCs" / got).is_dir():
        return got
    stem = H._safe_name(str(given_id or "").strip()).lower()
    base = db / "NPCs"
    if not stem or not base.is_dir():
        return ""
    hits = [d.name for d in base.iterdir()
            if d.is_dir() and d.name.lower().startswith(stem + "-")]
    return hits[0] if len(hits) == 1 else ""


def _labels_to_card_rows(out: dict, db: Path, turn: int, briefing: dict,
                         scene_moved: bool = False, narration: str = "") -> list:
    """The second pass's card answer, in the row shape apply_npcs reads.

    A translation and nothing more — no field is interpreted here, because interpreting it is
    apply_npcs's job and doing it twice is the bug this whole function exists to avoid.

    GAP-FILL AGAINST PASS ONE, like every other field in this file: a card value pass one already
    sent for that character this turn wins. With the lane on, pass one is not sending any, so this
    is normally the only writer — but on a turn pass one DID speak (the authoring turns, or a lane
    switched back at the constants above) the two can never both write one value.

    `present` is forwarded as sent, including false: it is the one card field whose correct answer
    is frequently "no", and dropping falsy values — the ordinary way to write this loop — would make
    a character impossible to remove from the scene."""
    if not H.CARD_LANE_SECOND_PASS:
        return []
    sent = {str(p.get("npc_id")): {k for k in CARD_LABEL_FIELDS + ("intent", "knowledge", "present")
                                   if p.get(k) not in (None, "", [])}
            for p in (briefing.get("npc_profiles") or []) if isinstance(p, dict) and p.get("npc_id")}
    # 🚧 Who reached this pass ONLY by being named in the prose (see the third term in
    # _label_row_ids). They are asked about — and the answer for them is very often "no": measured
    # 2026-08-09, of 120 turns whose prose types "พอล", 41 are turns he is not in. That is fine
    # while the model ANSWERS, and it is not fine at the one place the engine answers for it:
    # row_present falls back to `not reported`, which reads as TRUE for every row on a turn where
    # no row carried the key at all. Before the third term that fallback could only ever affect
    # people the SAVE already placed in the scene; widening the ballot without this would let a
    # merely-mentioned character be placed in the room by a silence.
    #
    # So silence about them is written down as `false` rather than left to the fallback — exactly
    # the shape the scene_moved guard below already uses, and one-directional for the same reason:
    # it can only ever turn a blank into "not here", never into "here".
    mention_only = set()
    if narration:
        for _nid in H._npcs_mentioned(narration, H._npc_mention_index(db), cap=NPC_LABEL_MAX_NPCS):
            _f = H._safe_name(str(_nid))
            if _f and _f not in sent and not H.in_scene_during(
                    H.load_json(db / "NPCs" / _f / "Profile.json"), int(turn) - 1):
                mention_only.add(_f)
    rows = []
    for n in (out.get("npcs") or []):
        if not isinstance(n, dict):
            continue
        nid = _label_npc_id(db, n.get("npc_id"), n.get("name"), n.get("descriptor"))
        if not nid:
            continue                       # never create a character from this pass
        already = sent.get(nid, set())
        row = {"npc_id": nid}
        for k in CARD_LABEL_FIELDS:
            if k not in already and n.get(k) not in (None, "", []):
                row[k] = n[k]
        # The two fields เจ้านายเคาะ ⑦ wanted comparable both ways. "first" leaves them to pass one,
        # where the Narrator can still use them THIS turn; "second" buys a decision made after the
        # scene finished, which lands a turn later. Flip the constant and replay to compare.
        if INTENT_LANE == "second" and "intent" not in already and str(n.get("intent") or "").strip():
            row["intent"] = n["intent"]
        if KNOWLEDGE_LANE == "second" and "knowledge" not in already and str(n.get("knowledge") or "").strip():
            row["knowledge"] = n["knowledge"]
        if "present" not in already and isinstance(n.get("present"), bool):
            row["present"] = n["present"]
        # deadstate: ข้อเสนอเรื่องความตาย — **เขียนลง `life_pending` เท่านั้น ห้ามแตะ `life_state`**
        # เจ้านายเคาะว่า AI เสนอได้ แต่คนเป็นคนยืนยัน ⇒ ที่นี่คือเส้นแบ่งนั้นทั้งเส้น. ถ้าเผลอเขียน
        # life_state ตรงนี้ ยาม is_dead_row จะเริ่มทำงานทันทีในเทิร์นถัดไป และตัวละครจะเงียบไปทั้งคน
        # โดยที่ไม่มีใครกดอะไรเลย — ซึ่งคือ "ข้อเสนอที่กลายเป็นคำสั่ง" พอดี
        if n.get("death_reported") is True:
            row["life_pending"] = {"state": H.LIFE_DEAD, "turn": int(turn),
                                   "reason": str(n.get("mood") or n.get("intent") or "")[:120]}
        # 🔐 ความลับที่คนนี้เพิ่งรู้ในเทิร์นนี้ — ส่งต่อเป็น *รายการรหัส* เท่านั้น ตัวรวมอยู่ปลายทาง
        # (`apply_npcs`) เพราะการรวมต้องอ่านของเดิมบนดิสก์ ซึ่งที่นี่ไม่มี
        # ⛔ เพิ่มได้อย่างเดียว: ไม่มีช่องให้โมเดลบอกว่าใครลืม — การถอนเป็นของผู้เขียน
        _sl = [str(x).strip() for x in (n.get("secrets_learned") or [])
               if isinstance(n.get("secrets_learned"), list) and str(x).strip()]
        if _sl:
            row["secrets_learned"] = _sl
        # Named in the prose, not in the saved scene, and the model said nothing about it → not here.
        # See mention_only above: this is the fallback's blast radius held where it was.
        if nid in mention_only and "present" not in row and "present" not in already:
            row["present"] = False
        # 🚪 เทิร์นที่ฉากย้ายที่ — สองยามที่อ่านจากคำตอบใบเดียวกันนี้ ไม่ใช่จากบทบรรยาย (ดู
        #    "TRIED AND REJECTED" เหนือ PRESENT_TRUE: การอ่านชื่อจากบทเพื่อยืนยันว่า *อยู่* วัดแล้วผิด
        #    34%). ทั้งสองข้อเดินทางเดียว — เปลี่ยนได้แค่ true→false ไม่มีทางกลับ เพราะอาการที่กำลัง
        #    ออกแบบให้หายคือ "คนที่ไม่อยู่ ถูกวางไว้ในห้อง" ⇒ ไม่มีอินพุตไหนที่นี่ได้รับอนุญาตให้เพิ่ม true
        if scene_moved:
            # ① ไม่ตอบ = ไม่ได้ตามไป. ปกติ "ไม่ตอบ" ตกไปที่ `not reported` ใน row_present ซึ่งกลาย
            #    เป็น *true ยกแผง* เมื่อทั้งใบไม่มีใครตอบ present เลย — บนเทิร์นที่ PC เพิ่งย้ายห้อง
            #    นั่นคือการลากทุกคนตามไปด้วยโดยไม่มีใครสั่ง
            if "present" not in row and "present" not in already:
                row["present"] = False
            # ② `where` แปลว่า "เขาอยู่ที่อื่น" (พรอมต์สั่งให้ส่งเฉพาะคนที่ present=false) — ส่งมาคู่กับ
            #    true คือคำตอบที่ขัดกันเอง และข้างที่ *เจาะจงกว่า* คือข้างที่ชนะ
            if row.get("present") and str(row.get("where") or "").strip():
                row["present"] = False
        if len(row) > 1:                   # npc_id alone says nothing
            rows.append(row)
    return rows


NEW_CAST_MAX = 2         # ต่อเทิร์น — บทที่แนะนำคนทั้งกองพร้อมกันคือบทที่ควรถูกจำกัด ไม่ใช่ถูกเชื่อ
CAST_FRESH_TURNS = 5     # ป้าย "ใหม่" บนการ์ดอยู่ได้กี่เทิร์น — ดู `fresh` ใน /api/npcs
NEW_CAST_RECUR_TURNS = 2 # โผล่กี่เทิร์นถึงจะถูก *เสนอชื่อ* ให้รอบสองพิจารณา — ดู _recurring_uncarded
#  🩸 ตั้ง 3 ก่อน แล้ววัดแล้วต้องลด: `สมเด็จพระบรมราชชนนี` อยู่ในฉากและพูด 4 เทิร์น แต่ **Tagger จด
#     ไว้แค่ 2** ⇒ เกณฑ์ 3 ทำให้ตัวป้อนนี้ไปแขวนอยู่กับความจำของ Tagger ซึ่งเป็นการเสี่ยงดวงใบที่สอง
#     ซ้อนใบแรก. ราคาของการลดเหลือ 2 วัดแล้วทั้งเครื่อง: ผู้ถูกเสนอเพิ่ม **3 ชื่อ** (`สมเด็จพระ-
#     บรมราชชนนี` · `รดา` · `สามี`) — และโมเดลยังเป็นคนตัดสิน ไม่ใช่เครื่องสร้างให้
NEW_CAST_RECUR_MAX = 3   # เสนอได้กี่ชื่อต่อเทิร์น (เพดานราคา ไม่ใช่เพดานการตัดสิน)


def _recurring_uncarded(db: Path, narration: str, turn: int) -> list:
    """คนที่ **บทเอ่ยถึงซ้ำ ๆ มาหลายเทิร์นแล้วแต่ยังไม่มีการ์ด** — ส่งเป็น *ข้อเสนอชื่อ* ให้รอบสอง

    E0 (2026-09-04) วัดของจริงแล้วต้นเหตุไม่ใช่ที่เดาไว้:
      · โมเดล **ส่งคีย์ `new_cast` มาครบ 22/22 คอล** ⇒ `[TURN_DIRECTIVE]` เดิมทำงานอยู่แล้ว
      · แต่มันเสนอชื่อคนเฉพาะ **เทิร์นที่บทแนะนำตัวเขา** — `กรมพระยาเทวะวงศ์ฯ` ถูกเสนอที่ T0
        แล้ว **T1-T10 ตอบ `[]` ทั้ง 20 คอล** ทั้งที่เขาอยู่ในฉากและพูดทุกเทิร์น
      · `สมเด็จพระบรมราชชนนี` (โผล่ 4 เทิร์น พูดด้วย) **ไม่เคยถูกเสนอเลยสักคอล**
    🔑🔑 คำถาม *"ใครใหม่เทิร์นนี้"* มีเทิร์นที่ตอบถูกอยู่เทิร์นเดียว — **พลาดเทิร์นนั้น = ล่องหนถาวร**

    ตัวป้อนที่สองจึงไม่ใช่การถามให้ดังขึ้น แต่คือการ **เอ่ยชื่อ** — รูปเดียวกับ `force_named_npcs`
    ที่เคยแก้อาการเดียวกันได้ 39.8% → 0% (mentionwall): เปลี่ยนคำถามปลายเปิดที่ค่าตั้งต้นของคำตอบ
    คือ `[]` ให้เป็นคำถามปิดที่มีชื่อคนอยู่ในนั้น

    ⛔ **ไม่สร้างการ์ดเอง** — วัดแล้วว่าโค้ดทำแทนไม่ได้: ผู้สมัครที่ผ่านตัวกรองอัตโนมัติทั้งเครื่อง
    มี 10 ใบ และเป็นคนจริงแค่ **1** (`กรมพระยาเทวะวงศ์ฯ`) ที่เหลือคือคำเรียกบทบาท — `แม่`(22)
    `แม่`(19) `แม่`(12) `ชายชรา`(10) `ชายชรา`(7) `เด็ก`(4) `ภรรยา`(4) `มอด`(4) `ลุงชิต`(3).
    **โค้ดแยก "ชื่อคน" ออกจาก "คำเรียกบทบาท" ไม่ได้ · โมเดลแยกได้** ⇒ โมเดลยังเป็นผู้ตัดสิน
    และตัวคุมความรกของลู่นี้ยังอยู่ครบทุกตัว

    💰 ราคา: **+0 คอล** (ป้ายมาจาก Tagger ที่อ่านบทอยู่แล้วทุกเทิร์น) และ 0 ตัวอักษรในเทิร์นที่
    ไม่มีใครเข้าเกณฑ์ — ซึ่งคือเทิร์นส่วนใหญ่"""
    post = H.load_json(db / "Index" / "Tag_Postings.json")
    if not isinstance(post, dict) or not post:
        return []
    hay = H._norm_name(narration or "")
    if not hay:
        return []
    pc_keys = H.pc_identity_keys(db)
    idmap = H._npc_mention_index(db)
    out = []
    for k, v in post.items():
        if not isinstance(k, str) or not k.startswith("person:"):
            continue
        nm = k.split(":", 1)[1].strip()
        seen = v if isinstance(v, list) else []
        if len(seen) < NEW_CAST_RECUR_TURNS or len(nm) < H.NPC_MENTION_MIN:
            continue
        nk = H._norm_name(nm)
        if not nk or nk in pc_keys:              # ผู้เล่น — ยามใบเดียวกับทุกที่
            continue
        if nk not in hay:                        # ไม่ได้อยู่ในบทเทิร์นนี้ = เสนอไปก็ตายที่ยาม ①
            continue
        if H._npcs_mentioned(nm, idmap):           # มีการ์ดแล้ว
            continue
        out.append((len(seen), nm))
    out.sort(reverse=True)                       # คนที่โผล่บ่อยที่สุดก่อน
    return [nm for _, nm in out[:NEW_CAST_RECUR_MAX]]
