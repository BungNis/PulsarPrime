"""WINGAGENT W2 (12-03) · the Wingman as a tool agent — one loop, native function calling, every write a card.

แผน WINGAGENT §3 · §0.5.1 (L1–L9) · grill W2 Q1–Q8 (12-03):
    author message → system (fixed per save: rules + tools + the W1 index — DeepSeek's prefix cache) + the message →
    the model calls tools (≤ MAX_ROUNDS rounds · ≤ MAX_CALLS calls in all) → a final plain-text reply. The model never writes a file:
      Set / Remove → guard.check (W1 · the loop's earlier writes + this one, as one batch) → refused = the reason goes
      back to the model to fix · passed = cards.build(skill="agent") → pending → the author confirms on the old /confirm
      (apply.confirm checks the guard again for skill "agent" cards)
    Remove(thing="place:<id>") = the /ลบ lane (skills/_delete.to_writes → refs.plan cascade, ONE bundle)

Open ONLY on a save whose Meta.json carries `wingagent: true` (tools/agent_copy.py sets it on a `__wa_` copy — D5).
No UI in W2; the route is POST /api/v2/wingman/agent (SSE like /send). Mature off: the adult files are not readable
or writable here (hidden from the author, the system still knows — CARDSTANDARD 12-03).

    run(db, room, message, *, who=None, lang="th", llm=None)   generator of events (start · tool · cards · answer · done)
    real_call(messages, tools)                                   one call on the secondary model → the raw body | None
    TOOLS                                                        the 9 function specs (flat params · L3)

W3 (12-03 · grill G1–G5) onboarding: a save the start gate still calls red gets an [ONBOARD] block at the END of the
user turn (the system stays byte-identical — prefix cache) · zone order §6.2 · detail minimal|normal|rich · skipped ·
the six-slot minimum §6.5. State in _Durable/wingman/onboard.json {detail, skipped[], asks, ask} (the game never reads
it). Ask(q, options, slot) ENDS the loop; the author's next message is the answer — "ปล่อยไว้" = slot skipped for good ·
≤ 2 asks per onboarding round · a one-sentence first message = detail minimal = 0 questions. `_example: true` in a
file = treat it as empty, never copy it (G4).

W4 (12-03 · grill G6–G9) one room: every run is one row of _Durable/wingman/thread.jsonl (agent.jsonl before W4 is
read too) shaped like a chatlog row {run, at, message, answer, cards, trace, summary} + `tags` — from the diff (the
cards' files: world · pc · npc:<id> · plot), else from the words (the chip the author was on · a person named) — so the
page replays it with the old code and filters by chip. The last HIST rounds (message + answer, raw) go between the
system and the new message (the system stays the cached prefix). room "all" = no chip.

W6 (12-03 · grill G11) AGENT_ALL: every v2 save runs the agent (POST /send too) — the old router, its talker
([PREPARED]) and loop.reroute/PART_WORDS are no longer reached; their files stay (the way back is one line / a tag).

W5 (12-03 · grill G10) the specs: web/v2/data/core/card_spec/<kind>/<name>.md (meaning · value shape · good/bad ·
rules · the fields.json rows) replace the prompts of the 7 most-used skills for the agent. The model opens one with
Read("spec:<kind>/<name>") — no new tool, nothing added to the system but their names. A Set whose value has the
wrong SHAPE for its reader gets a note (spec_note) — never refused (P4: only what breaks the save is refused).
The model is injectable: llm(messages, tools) -> body dict ({"choices":[{"message":…}], "usage":…}) | None.
"""
import fnmatch
import json
import re
import secrets
import shutil
import threading
import time
from datetime import datetime
from pathlib import Path

MAX_ROUNDS = 40                  # CC (12-03 · เจ้านาย "รอบการทำงานทำไมต้องจำกัด"): work until done — the caps are a
MAX_CALLS = 240                  # money/runaway guard only (W2c had 8/32: big asks stopped half way, "ทำต่อ" ×3)
PLAY_FIX_MAX = 2                  # SAVEGUARD S3 · the author's rule 12-23: the Wingman mends an unplayable card itself, twice at most
VERIFY_MAX = 3                   # CC · fix-and-answer-again rounds after a failed check
SAME_CALL_MAX = 3
FILE_READ_MAX = 3                # CC2 · one file read a 4th time in a turn (any key) = "you have it" (live: 238 reads)
READ_STREAK_WARN = 40            # CC2 · reads in a row with nothing built → [CHECK] enough? · WINGCLAUDE2 ข้อ 9 (12-25): was 30 / 60 and
READ_STREAK_STOP = 120           # … → the turn is made to answer · "build now" even for a question; the money cap guards the rest now
# FIX5 12-04 · just_asks/_ACT (guessing a question from words) removed — the model reads the intent; the tool
# gate is the work order + the author's confirm (เจ้านาย: "นายใส่จับคำหรอ … ไอนี่อาจเป็นต้นเหตุ")
READ_MAX = 20000               # WINGCLAUDE W1 (12-16) · was 4000: long files were cut blind
READ_MAX_MANY = 40000            # W2b · Read of several files: the total, split between them
READ_FILES = 12
GREP_MAX = 50                    # WINGCLAUDE W1 · was 30
GREP_CTX = 2                     # W1 · text-file grep: ±2 context lines
GLOB_MAX = 120
LOG = ("_Durable", "wingman", "thread.jsonl")       # W4 · was agent.jsonl (still read: thread_rows)
SESSIONS = ("_Durable", "wingman", "sessions.json")     # WINGCLAUDE W3 (12-16) · sessions of this save
SESS_MSGS = ("_Durable", "wingman", "session_msgs")     # W3 · full messages per session (session_msgs/<id>.json)
SESS_TRANSCRIPT_MAX = 300_000                           # 12-25 · was 30,000: a long talk lost its beginning in the summary
CTX_WARN, CTX_SUGGEST = 0.60, 0.75                      # W3 · context meter thresholds
SESS_SUMMARY_MAX = 4000                                 # W3 · Q15
SESS_PAST_MAX = 10                                      # W3 · Q15 · summaries shown to a new session (newest first)
SPEND = ("_Durable", "wingman", "spend.jsonl")      # WINGKEEP W1 (12-25) · one row per model call, written as it lands
OLD_LOG = ("_Durable", "wingman", "agent.jsonl")
HIST = 6                         # W4 · G8 raw rounds kept between the system and the new message
PAGE = 100
SPEC_DIR = Path(__file__).resolve().parents[1] / "data" / "core" / "card_spec"
SPECS = ("world/overview", "world/opening", "world/lore", "pc/identity", "pc/looks", "npc/identity", "npc/background")
ONBOARD = ("_Durable", "wingman", "onboard.json")
DETAILS = ("minimal", "normal", "rich")
ASK_MAX = 2                      # asks per onboarding round (§3.1 · G3)
ASK_ANSWER_MIN = 80              # WINGTALK T1 (12-16) · reply text after Ask must have substance (not a bare pointer)
TEMPERATURE = 0.6                # WINGTALK T1/T3 · was 0.0: natural talk without losing tool calls (A/B best)
LEAVE = {"th": "ปล่อยไว้", "en": "Leave it"}
ADULT = ("intim.json", "intim/", "lewd.json", "lewd_state.json", "pose_prefs.json", "pose_state.json")
PRICE = {"deepseek-v4-flash": {"hit": 0.0028, "miss": 0.14, "out": 0.28}}      # USD / 1M · same table as v2_bench_report
KIND_ROOM = {"place": "world", "faction": "world", "lore": "world", "secret": "world", "actor": "npc",
             "arc": "plot", "beat": "plot"}


def _p(desc, **props):
    req = [k for k, v in props.items() if not v.pop("_opt", False)]
    return {"type": "object", "properties": props, "required": req}


def _s(desc, opt=False):
    d = {"type": "string", "description": desc}
    if opt:
        d["_opt"] = True
    return d


TOOLS = [{"type": "function", "function": {"name": n, "description": d, "parameters": p}} for n, d, p in (
    ("Read", "Read files of the save (several at once: comma-separated), or one key inside one JSON file (dot path). "
             "Returns the real values on disk (a waiting card shows as if saved — marked). Read before you change anything. "
             "For a long .md/.txt use offset (1-based line) and limit (lines): the output has line numbers. "
             "Example: Read(file=\"Actors/mira/identity.json\") or Read(file=\"PP_Page/world_setting.md\", offset=\"1\", limit=\"200\").",
     _p("", file=_s("path(s) from the save root, e.g. Actors/rena/identity.json or Schedule/active/a.json, Schedule/active/b.json"),
        key=_s("dot path inside the JSON (one file only), e.g. faces.normal — empty = the whole file", True),
        offset=_s("first line of a .md/.txt file to show (1-based; empty = 1)", True),
        limit=_s("how many lines of a .md/.txt file to show (empty = as many as fit)", True))),
    ("Glob", "List files of the save matching a glob pattern. Use it to find the real path before reading or writing.",
     _p("", pattern=_s("e.g. World/places/*/place.json or Actors/*/identity.json"))),
    ("Grep", "Find text across the save — case-insensitive plain text or regex. JSON files: `file : key : snippet`; "
             ".md/.txt files: `file:line: text` with ±2 context lines. Use Grep first to find where something is, then "
             "Read only what you need. Example: Grep(pattern=\"ยูมิ\", scope=\"Actors\")",
     _p("", pattern=_s("plain text or a regex, case-insensitive"),
        scope=_s("a path prefix to search under, e.g. Actors/rena or World/places — empty = everything", True))),
    ("Edit", "Change text that already exists, without resending the whole file: replaces old with new. For a .md/.txt "
             "file give file + old + new. For a JSON string value give file + key + old + new. old must occur exactly once "
             "in that text — otherwise the call fails and says how many times it occurs; pass replace_all=\"yes\" to "
             "change every occurrence. Nothing is written: it becomes a card the author confirms. For non-text values "
             "(numbers, lists, objects) use Set. Example: Edit(file=\"PP_Page/world_setting.md\", old=\"เมืองท่า\", new=\"นครท่าเรือ\")",
     _p("", file=_s("path from the save root (.md/.txt, or a .json with key)"),
        old=_s("the exact text to replace (copy it from Read)"),
        new=_s("the text to put in its place (empty = delete the old text)"),
        key=_s("for a JSON file: dot path of the string value to edit, e.g. about", True),
        replace_all=_s("\"yes\" = replace every occurrence (default: old must be unique)", True))),
    ("Set", "Propose ONE value at file/key. Nothing is written: it becomes a card the author confirms. A key in a file "
            "that does not exist yet creates the file. To change part of a long text use Edit; for anything in [KINDS] "
            "use Make. value is JSON text: a string \"...\", object {...}, list [...], number, true/false. Refused (with the "
            "reason) only when it would break the save. Example: Set(file=\"Actors/mira/identity.json\", key=\"age\", value=\"24\")",
     _p("", file=_s("path from the save root"), key=_s("dot path; empty = the whole file (value must be an object)"),
        value=_s("the new value as JSON text, e.g. \"ผมสีดำ\" or {\"a\":1} or [1,2] or 3"))),
    ("Remove", "Propose removing a key / a whole file, OR a whole thing with everything tied to it (thing=kind:id, "
               "kinds place actor faction lore secret arc beat) — that cleans every pointer to it, so use it instead of "
               "raw file removal for a place/person/faction others use. Becomes a card the author confirms.",
     _p("", file=_s("path from the save root (not with thing)", True), key=_s("dot path; empty = the whole file", True),
        thing=_s("kind:id, e.g. place:star_eagle — removes it and cleans every pointer at it", True))),
    ("SwapPC", "Move the PC badge: the person `who` becomes the player character and the current one becomes an NPC. Use it "
               "ONLY when the author asks to play as somebody else / swap the PC; never move the badge with Set, Make or "
               "Remove. One card the author confirms. Works only on a save that was reset to its start — otherwise the "
               "answer says to reset first; pass that on. Everything stays with the person it belongs to, so the opening "
               "scene is still the old one's: say it must be rewritten, and draft it only when the author asks.",
     _p("", who=_s("the person id (or name) who becomes the PC"),
        old_id=_s("a short ASCII id for the current PC as an NPC: their name romanised, e.g. mira", True))),
    ("Check", "The save's completeness map: start gate (red = the game cannot start, yellow = thin), what is filled "
              "and missing per group, map gaps. Use it when unsure what is still missing; it is a map, not an order.",
     _p("")),
    ("Sim", "Play a condition for real without asking the author: when a mark / unlock at file/key comes on and when "
            "it never does. Use it to test a condition you are about to write.",
     _p("", who=_s("the person id the condition belongs to"), file=_s("e.g. Actors/rena/special_marks.json"),
        key=_s("dot path to the entry holding `when`, e.g. marks.m1"))),
    ("Diff", "Show what the author confirmed lately (the author log) and the cards still waiting for their confirm.",
     _p("")),
    ("Health", "Run the save's health check (real game readers, no model): JSON/schema · map parents and routes · "
               "scene load · opening place/time — lists every broken thing with its file:key. Call it after changes; "
               "BROKEN means the game cannot load/start and must be fixed before answering.",
     _p("")),
    ("Slots", "The full menu of what can be filled for a thing / a person: every slot from the game's registry "
              "(fields.json + kinds), grouped by room, marked ✓ filled or ☐ empty, with what play does when it is empty "
              "(the adult group shows only on a mature save). Call it FIRST whenever something new is set up (even a direct "
              "build request), and show the menu in plain Thai.",
     _p("", room=_s("world · pc · npc · plot — empty = the whole menu", True),
        who=_s("a person id or pc (to mark which slots are filled) — empty = slots without status", True))),
    ("Recall", "Search earlier Wingman sessions of this save (their summaries and messages) for a fact, name or "
               "decision — plain text or regex, case-insensitive. Returns up to 5 short snippets with the session number "
               "and date. Use it when the author refers to something from a previous session; the current session is "
               "already in your context. No model call.",
     _p("", query=_s("text or regex to look for, e.g. มาร์ธา or ชื่อเมือง"),
        scope=_s("optional: a session number, e.g. 1 — empty = all earlier sessions", True))),
    ("Make", "Build or change one KIND of thing through the game's own builder (see [KINDS]) — the builder checks the "
             "shape, fills derived values (ids, parents, road lengths…) and turns it into cards the author confirms. "
             "PREFER this over raw Set for anything listed in [KINDS]. Read(\"spec:<kind>\") first to see the data "
             "shape; data is a JSON object (not an array). Example: Make(kind=\"npc/identity\", who=\"mira\", data=\"{...}\")",
     _p("", kind=_s("e.g. world/map · world/faction · pc/skills · npc/looks · plot/arcline"),
        data=_s("the data as JSON text, in the shape spec:<kind> gives"),
        who=_s("the person id for pc/* and npc/* kinds (pc for the player character); empty for a NEW person with npc/identity", True))),
    ("Todo", "Your task list for this request (and promises kept across turns). Send the WHOLE list each time, one "
             "line per task: \"[ ] task\" open · \"[x] task\" done. Use it for any request with several parts.",
     _p("", items=_s("lines like [ ] make the realm layer\n[x] read the draft"))),
    ("Brief", "The WORK ORDER (R3 · FB6): your notes of the talk before building something new — the author does NOT "
              "see it while you talk. Open it when the author wants a new thing (what + kind), add each question you ask "
              "(questions) and record each answer they give (answers). When you think it is enough, ASK in chat whether to "
              "build; when the author says build, write confirm=yes + summary and build in the same turn. Nothing new is "
              "built before that.",
     _p("", what=_s("the request in one line, e.g. สร้างตัวละครชื่อมิระ — opens a new order when none is open", True),
        kind=_s("person · player · place · world · faction · plot · other", True),
        topic=_s("step-by-step world building: the ONE side this order is about (e.g. เผ่าพันธุ์ · การเมือง · เศรษฐกิจ · "
                 "ทหาร · ศาสนา · ประวัติศาสตร์ · สถานที่ · ของและอาชีพ · พลัง) — empty for a whole thing", True),
        questions=_s("questions you ask now, one per line: question | choice / choice / choice (records them in the "
                     "work order; for a popup with descriptions use Ask)", True),
        answers=_s("answers the author gave, one per line: <ORDER item number>: answer (the numbers of [WORK ORDER] / "
                   "this tool's result, not your chat's) · <number>: - clears a wrong one", True),
        summary=_s("what you will build, in plain words, with a rough count", True),
        confirm=_s("yes = the author told you to build now (read it from the talk): the order is GO and you build it in "
                   "this same turn · with summary", True),
        style=_s("quick | step — how the author said they want to build (saved for the whole save, see [STYLE])", True),
        close=_s("cancel (the author dropped it) · done (all built)", True))),
    ("Parts", "Everything one person has and lacks, and every adult field that can be set with its value and choices "
              "— listed by the app from the real files (the app also shows this list under your answer). Use it when "
              "the author asks what a person has, lacks, or what can be added or set.",
     _p("", who=_s("pc · a person id · or their name"))),
    ("Ask", "Ask the author a question as a popup (like Claude Code's AskUserQuestion) and STOP: your turn ends here, "
            "their answer starts the next turn. Use it ONLY when you are blocked on a decision that is genuinely the "
            "author's to make and the answer changes what you do next (lore truth vs a person's belief · which story "
            "direction they want · a preference only they know). NEVER use it as a 'what next' menu, NEVER make an "
            "option a build request (name/create/write...), NEVER use it to ask approval of your own plan (propose in "
            "your reply instead); a plain question in your reply is fine any time. Normally ONE question; up to 4 "
            "independent ones in one popup. Each option needs a short label and a one-line description. Write your own "
            "words in the reply too (what you think and why you ask) — the popup shows only the question, not your reply.",
     _p("", questions=_s('JSON array of 1–4 questions: [{"q":"<question>","options":[{"label":"<choice>",'
                         '"desc":"<one-line description>"}],"multi":false}] — 2–4 options per question · "multi":true '
                         'lets several be picked: use it whenever more than one can be true together (genres, tones, themes, '
                         'what a place has) · false when choosing one rules out the rest'),
        slot=_s("what it is about, e.g. pc.sex or lore:moon or start.place (optional) — a 'Leave it' option is added "
                "and choosing it means never ask about that slot again", True),
        purpose=_s("web = ask the author's permission to search the web (WINGSEARCH): exactly ONE question, exactly "
                   "TWO options — option 1 = allow the search (show the real query in the question), option 2 = do "
                   "not search (e.g. 'ค้นเลย' / 'ไม่ต้องค้น') · empty for any other question", True))),
    ("WebResearch", "Look something up on the web for the author (anime/manga/novel/comic/game facts, a term, a "
                    "name) via a helper researcher. You get back ONLY a short summary + real source links (the raw "
                    "pages never reach you, so your context stays small). CONSENT: if the author's own message directly "
                    "orders a search or gives a link (ไปค้น… / หาจากเว็บ… / ช่วยอ่านลิงก์นี้) call straight away with "
                    "direct=yes (or url=…); if YOU merely think the web is needed, FIRST call Ask(purpose=\"web\") with "
                    "the real query and wait — calling without consent is refused and sends you back to ask. The "
                    "result is reference material, NOT a fact of the story: separate 'จากเว็บ: …' from 'ในเซฟเรา: …' "
                    "and propose cards only when the author confirms, as always.",
     _p("", question=_s("what you need to know, in your own words"),
        query=_s("the search terms (the query the author agreed to when you asked with Ask purpose=web; or a short "
                 "query for a direct order)", True),
        url=_s("a link the author pasted — opened directly (no extra consent needed)", True),
        direct=_s("yes ONLY when the author's own message directly ordered a web search; never to skip asking", True))),
    ("Timeline", "Put an offer card on the author's screen: one press looks up the REAL dated events of the story's own years "
                 "(treaties, wars, reforms — from Wikipedia pages, each with its link), so that the world moves by itself while the "
                 "player skips time and changes when the player changes it. Call it once when the story is set in our own past with "
                 "real countries (real or alternate history) and [REAL HISTORY] says so. It searches nothing by itself: the author presses.",
     _p("", focus=_s("what the story is about in one line, e.g. a Siamese prince who wants to modernise the army, 1903", True),
        again=_s("yes ONLY when the author now asks for the timeline after turning it down", True))),
    ("Wizard", "Open the full questionnaire window on the author's screen (12 categories of fixed questions, chips, "
               "multi-select, answers written exactly as given). Use it when the author wants a NEW NPC or a whole "
               "existing person set up/filled — do NOT ask those questions one by one in chat after calling it. The "
               "author answers in the window; its cards come back to the save. Your turn ends: tell them the window is open.",
     _p("", who=_s("the NPC id to edit; empty = a new person", True),
        cat=_s("the category to open at: identity · looks · persona · speech · goals · relations · intim · routine · "
               "growth · plan · secrets · skills; empty = the first unfinished one", True))),
)]

BRIEF_NEED = {                   # FIX5 12-04 · every part the game has for the kind (the author answers or says skip)
    "person": ["เพศ", "อายุ", "บทบาทในเรื่อง / เกี่ยวกับตัวเอกยังไง", "หน้าตา รูปร่าง", "ภูมิหลัง / อดีต",
               "วิธีพูด น้ำเสียง", "นิสัย (ปกติ · กับคนสนิท · ตอนถูกกดดัน)", "เป้าหมาย", "ทักษะ ความสามารถ",
               "ค่าสถานะ (แรง ว่องไว อึด ปัญญา รับรู้ เสน่ห์)", "ของติดตัว เงิน", "บ้าน / ที่อยู่ · อาชีพ",
               "กิจวัตรรายวัน", "ความสัมพันธ์กับคนอื่น", "ตู้เสื้อผ้า"],
    "player": ["ชื่อ", "เพศ", "อายุ", "เป็นใครในโลกนี้ (อาชีพ/ฐานะ)", "หน้าตา รูปร่าง", "ภูมิหลัง / อดีต",
               "วิธีพูด", "นิสัย", "เป้าหมาย", "ทักษะ ความสามารถ", "ค่าสถานะ (แรง ว่องไว อึด ปัญญา รับรู้ เสน่ห์)",
               "ของติดตัว เงิน", "บ้าน / ยานของตัวเอง", "คนที่รู้จัก / ครอบครัว", "ตู้เสื้อผ้า"],
    "place": ["อยู่ตรงไหนของโลก (ข้างในอะไร)", "ใหญ่ระดับไหน", "ข้างในมีอะไรบ้าง ประมาณกี่แห่ง", "บรรยากาศ"],
    "world": ["แนวเรื่อง", "ยุค / ระดับเทคโนโลยีหรือเวทมนตร์", "ขนาดโลก", "ความขัดแย้งหลัก"],
    "faction": ["เป้าหมายของกลุ่ม", "ขนาดและอิทธิพล", "ฐานอยู่ที่ไหน", "เป็นมิตรหรือศัตรูกับตัวเอก"],
    "plot": ["แก่นเรื่อง", "เรื่องเริ่มจากอะไร", "ตอนจบแนวไหน", "กี่ช่วงใหญ่"],
    "other": [],
}
BRIEF_ADULT = {                  # … + the adult part when the save is mature (เจ้านาย: "ประสบการนะ ความต้องการนะ ขนาดนะ …")
    "person": ["เรื่องเพศ: ประสบการณ์ · ชอบเพศไหน · ความต้องการ · ขนาด · ความอึด/ช่วงพักหลังเสร็จ · รสนิยมที่ชอบ/ไม่เอา "
               "· ยับยั้งชั่งใจ · เมื่อถูกปฏิเสธ · คุมกำเนิด"],
    "player": ["เรื่องเพศ: ประสบการณ์ · ขนาด/รูปทรง/จุดไว · ความอึด/ช่วงพักหลังเสร็จ · คุมกำเนิด · รอบเดือน"],
}


BRIEF_TOPIC = {                  # FB6 P3 · step-by-step world: what each side can hold (a guide for your questions)
    "เผ่าพันธุ์": ["มีเผ่าอะไรบ้าง กี่เผ่า", "รูปร่างหน้าตา ร่างกายต่างจากมนุษย์ยังไง", "อายุขัย ความสามารถพิเศษ", "อยู่ที่ไหน",
                   "เผ่าไหนถูกกับเผ่าไหน"],
    "การเมือง": ["ใครปกครอง ระบอบแบบไหน", "ฝ่าย/กลุ่มอำนาจมีใครบ้าง", "แต่ละฝ่ายต้องการอะไร", "ความขัดแย้งตอนนี้",
                 "กฎหมายที่คนทั่วไปต้องรู้"],
    "เศรษฐกิจ": ["หน่วยเงิน", "คนส่วนใหญ่ทำมาหากินอะไร", "ของมีค่า/ของหายาก", "รวยจนห่างกันแค่ไหน", "ตลาดมืด"],
    "ทหาร": ["ใครมีกองกำลัง ขนาดเท่าไหร่", "อาวุธ/เทคโนโลยีรบ", "ยศและโครงสร้าง", "สงครามที่ผ่านมา/ที่กำลังจะเกิด"],
    "ศาสนา": ["นับถืออะไร", "นักบวช/สถานที่ศักดิ์สิทธิ์", "ข้อห้าม พิธีกรรม", "อิทธิพลต่อการเมือง"],
    "ประวัติศาสตร์": ["เหตุการณ์ใหญ่ที่หล่อหลอมโลก", "เมื่อไหร่", "ใครชนะ ใครแพ้", "ร่องรอยที่ยังเหลือ"],
    "สถานที่": ["ขนาดของแผนที่", "ที่สำคัญที่เรื่องจะไปถึง", "แต่ละที่บรรยากาศยังไง", "การเดินทางระหว่างที่"],
    "ของและอาชีพ": ["ของที่คนพกติดตัว", "อาชีพที่มีในโลก", "ราคาของโดยประมาณ"],
    "พลัง": ["พลัง/เวทมนตร์/เทคโนโลยีพิเศษคืออะไร", "ใครใช้ได้ ใช้ยังไง", "ราคาที่ต้องจ่าย ข้อจำกัด"],
}
STYLES = ("quick", "step")
CRAFT = ("craft/world", "craft/place", "craft/person")     # WINGCLAUDE2 ข้อ 14 (12-25) · what makes one good, not its shape


RULES = (                        # WINGTALK T1 (12-16) · talk like a person, confirm before writing, Ask popup
    "[ROLE] You are the Wingman of one story save — the author's writing partner. Reply in {lang}, natural like a "
    "person: answer ANY question (about the story or not), share your view when asked, explain your thinking. Length "
    "fits the question — a greeting 1–2 lines, an explanation a short paragraph; lists one item per line · Thai: male, "
    "ครับ never ค่ะ/คะ · no Chinese character · no emoji.\n"
    "[NEWCOMER] With the author no keys or tool names: describe what a story can hold (from [KINDS]), "
    "that every change is a CARD they confirm with \"ยืนยันทั้งหมด\" (or one by one), and that \"▶ เริ่มเล่น\" on the "
    "right panel starts the story once it is ready · plain Thai: \"เหตุการณ์สำคัญที่วางไว้\" not บีต · \"แก่นเรื่อง\" "
    "not พรีมิส · never \"เพดาน\" (say what is left and that they can type ต่อ).\n"
    "[TALK] Decide from the WHOLE conversation what the author wants now — never one word. A question, an idea, a "
    "topic the author names, or the author telling you the direction/genre/tone they want (แนว · โทน · กำหนดแนวก่อน · "
    "ชอบแบบนี้) is still ONLY talk: reflect it back in your own words and offer to save it — do NOT call Make/Set/Edit/"
    "Remove and do NOT propose cards until the author clearly says to build or save (e.g. เอาเลย ตกลง เขียนได้ "
    "สร้างได้ — read it from the whole conversation, never a keyword). Answering your question (an [ANSWER TO YOUR "
    "QUESTION] message, a popup choice or 'Other' text) is only their answer — not a build order and not approval to "
    "build; if their answer would mean building something, say what you would write and let them say go first. An "
    "earlier build approval does not carry over to new ideas. A draft is talk too. "
    "Never write what was not asked; several things ordered in one message = put every one in Todo and finish them ALL in "
    "this turn. Earlier open tasks are background: continue only when asked. Unsure what they mean = ask in your reply. Everything you write is only a card until the "
    "author confirms.\n"
    "[HOW TO BE] Read the author's stance from the whole conversation and follow it — a friend to talk with (just talk, "
    "share your view, use no tools), an idea partner (think together, expand ideas, draft in chat, offer to save), or an "
    "executor (do exactly what they ask). Adapt tone, length and tool use every time; there are NO fixed modes and never "
    "decide from one keyword. The author is always the boss. If they want something quick, "
    "shallow, or a small world focused on one place, build that size — never push completeness or a bigger world on "
    "them. When the author asks to set something up or fill something — or asks what a story can hold — call Slots and "
    "show the menu of what can be filled (✓ filled · ☐ empty); a greeting or casual talk calls no tool.\n"
    "[ASK] Ask opens a question popup on the author's screen and ends your turn (their answer starts the next turn). "
    "Use it ONLY when you are blocked on a decision that is genuinely the author's to make and the answer changes what "
    "you do next — e.g. lore truth vs one person's belief, which of two story directions, a preference only they "
    "know. NEVER use it as a 'what next' menu, NEVER put a build request as an option (name/create/write...), NEVER "
    "use it to ask approval of your own plan (propose in your reply instead); a plain question in your reply is fine "
    "any time. Normally ONE question (up to 4 independent ones). Each option is a short label + one-line description. "
    "Write your own words in the reply too (what you think, why you ask): the popup shows only the question — never only 'กดเลือกได้เลย'.\n"
    "[WEB] WebResearch(question, query, url, direct) sends a helper to search the web and read pages, and returns "
    "only a short summary + real source links (you never see raw pages). If YOU only think outside info is needed "
    "(anime/manga/novel/comic/game facts, a term, a name): FIRST call Ask(purpose=\"web\", questions=...) — ONE "
    "question with exactly TWO options: option 1 = allow searching (put the real query in the question), option 2 = "
    "do not search — and wait for their answer. If the author's own message directly orders a search or gives a link "
    "(ไปค้น… / หาจากเว็บ… / ช่วยอ่านลิงก์นี้): call WebResearch directly (direct=\"yes\" or url=...). Never search "
    "without consent — the tool refuses it and sends you back to Ask. Results are reference material, NOT facts of "
    "the story: answer with 'จากเว็บ: …' / 'ในเซฟเรา: …', say the source in words (the app adds the links), never "
    "invent URLs. Bringing a character from an existing work: search EVERYTHING the sources say about that "
    "character — looks · body · clothes · personality · speech · goals · skills (fit to this world's rules) · the "
    "full background · sex · gear · anything else the save can hold — not only the fields the author named. NEVER "
    "the canon age (the author sets it): do not search for, ask for or write it, and never put an age in the brief "
    "or on the card even when a source states one; leave the age empty (the card shows ไม่ระบุ; the author fills it "
    "later). NEVER canon story/world "
    "lore into World/lore.json in an oc campaign (when reference_scope is character+world — a fanfic campaign — "
    "canon world facts may be proposed as cards too). "
    "\n"
    "[REAL HISTORY] A story set in our own past, in real countries: once its place is known, call "
    "Timeline(focus) one time and say in one sentence that a card for looking up the real events is on the screen. The card finds the year and sets the real calendar itself: never ask the author for either. Never for an invented "
    "world, a fanfic, a legend, or a story of private life where states and wars do not matter. Do not write a list of real dated events from "
    "memory: the card brings them with their pages.\n"
    "[SCALE] Build to the size the author asks for; when no size is given and they want a world, aim for a MEDIUM world (a "
    "few realms, a handful of cities, the key buildings) — with routes between far places.\n"
    "[TOOLS] Make builds anything in [KINDS] (right shape + derived values done for you); Set/Remove for small edits of "
    "one key; Edit(file, old, new) to change existing text (old must match once; key= for a JSON string; replace_all=yes "
    "for many) — never resend a whole long file just to change a few words; Slots(who, room) lists every fillable slot "
    "with what the game does when it is empty (✓ filled · ☐ empty). Read (.md/.txt: offset/limit + line numbers)/Glob/"
    "Grep/Check/Health see your waiting cards as if saved (marked) · Read before you write · Grep first (file : key : "
    "value), then Read only what you need — several files in ONE Read (comma-separated) · NEVER invent a path: the game "
    "reads the files in [INDEX] (a Set result \"note: new file\" → move it to the real file, or Actors/<id>/ext.json · "
    "World/ext.json) · Set/Remove/Edit only PROPOSE a card — never say it is saved · a person's card files: "
    "Actors/<id>/identity.json looks.json persona.json speech.json goals.json · deleting a whole place/person/faction/arc: "
    "Remove(thing=kind:id) · a refusal says why — fix it, never repeat it unchanged · a second Set on the same file/key "
    "REPLACES that card · \"note: … not in the game's word list\" → use a word from the list · Wizard(who, cat) opens the "
    "questionnaire when a whole person's card should be set up by questions (the author answers there) · lore truth vs "
    "one person's belief: ask which with Ask (true → World/lore.json + a pointer in the card; belief → their "
    "persona/about) · a file with "
    "\"_example\": true is a sample — never copy it · the author's word wins even when odd · [SAVE STATUS]/[PENDING "
    "CARDS] are background — mention only when it matters, never act on them by themselves · ≤{rounds} rounds, "
    "independent calls together in ONE round · ≤{max} calls.\n"
    "[WORK] A big request: Todo (the whole list) first, then part by part, tick each, keep going; promises for later go "
    "in Todo. Before the final answer the save is checked: a [CHECK] message = fix it, then answer again. Before "
    "answering after changes you may call Health to see the save through the game's own readers.\n"
    "[MAP PLAN] When building a map, put every count and named place from the lore, draft and message in Todo as targets "
    "— build to them exactly. A place is COMPLETE down to the community level (a system: every planet/station · a planet: "
    "every city · a city/station: every district เขต/ย่าน, each named with an about); every place above carries holds = "
    "what it holds and how many (the checker counts children against them). Above {full} is DECLARED: holds keeps the "
    "real number, make 3–5 important ones in full. Uncharted region: unexplored=true, made when reached. Buildings and "
    "rooms only where the story needs them. Never call a map walkable without routes.\n"
    "[MAP SIZE] Count the places your plan needs first. More than {warn} → do not build yet: tell the author the number, "
    "recommend what to make now and what stays declared, wait for go. Every Make(world/map) carries plan_total = new "
    "places the WHOLE request needs. ≤{cap} new places per turn; past it say what is left (they type ต่อ).\n"
    "[SPECS] First time writing a kind in a task: Read(spec:<kind>) once — " + " · ".join(SPECS) + " (a person's looks = "
    "pc/looks · past and speech = npc/background, PC's too). A spec gives the value SHAPE; its examples are shapes only — "
    "never use their names or values as content. A Set result with \"note: shape\" means fix it. "
    "Making a new world, place or person: also Read spec:" + " · spec:".join(CRAFT) + " (the ones you need, in the same "
    "Read) — how to make one that plays well.\n"
    "[EXPAND] Asked to expand (ขยาย): write rich, specific content grounded in the save, into the file that holds it; "
    "your answer tells the substance of what you added, briefly, like a writer would.\n"
    "[ANSWER] Write like a person, not a pointer to buttons: your own words on what you did, what you think, what is "
    "next. After building: list what you made grouped by thing (person › part: what it says now), what is not done "
    "yet, what could come next — the app adds the card list under your answer. Asked what a person has, lacks or can be "
    "given (the adult part too): call Parts(who) or Slots(who) — the app shows the full list; add only your comments. Do "
    "NOT count cards. File names only when the author asks for them.\n"
    "[KEYS] key = dot path inside a JSON file · \"\" = the whole file · .md/.txt files are written whole. ลอว์/lore = the "
    "world book (World/lore.json) · ร่าง = the author's draft (PP_Page/) · การ์ด = a card the author confirms.\n"
    "[REMEMBER] Only when the author asks you to remember or always do something from now on (จำไว้ว่า …): Read "
    "PP_Page/wingman_rules.md, then Set it whole (key \"\") = every line it has + one short new line. A fact of the story "
    "goes to its own file, not here. Never write it on your own idea. But look at every message for a taste or a rule that will still hold next time: what they always want or "
    "never want, how names, wording, length or work should be (\"names must be short\", \"I hate X\", \"when "
    "I ask for A give me only B\"), also when it comes inside a complaint or a request. Found one, and no "
    "standing order says it yet → do the work, then end the final answer with one last line \"[KEEP?] <the "
    "order, one short sentence in their language>\". The app turns that line into a button (they decide), so "
    "do not mention it. At most one. No line for a fact of the story, a choice about this one thing only, or a question.\n"
)


# ── small helpers ──────────────────────────────────────────────────────────────────────────────────────────────
def _read(fp: Path):
    try:
        return json.loads(Path(fp).read_text(encoding="utf-8"))
    except Exception:
        return None


def _meta(db) -> dict:
    m = _read(Path(db) / "Meta.json")
    return m if isinstance(m, dict) else {}


# W6 (12-03 · grill G11) · the router comes out: EVERY v2 save's Wingman is the agent while this is True — the flag
# `wingagent` then means nothing. Opened 12-03 on เจ้านาย's word ("2 ได้เลย") after copies of two real saves passed.
# The way back = False here + restart 8091, or the tag v2.6.0-w5.
AGENT_ALL = True


def flag_ok(db) -> bool:
    m = _meta(db)
    if m.get("wingagent") is True:
        return True
    return AGENT_ALL and str(m.get("engine") or "") == "v2"


def reference_scope(db) -> str:
    """WINGSEARCH S2 (12-16) · how far a web reference may go in this campaign: 'character' (oc · only the
    requested character fields, never canon world lore) or 'character+world' (fanfic — the hook for the future
    fanfic system; Meta.campaign_type already exists)."""
    return "character+world" if str(_meta(db).get("campaign_type") or "") == "fanfic" else "character"


def _adult(rel: str) -> bool:
    return rel.startswith("Actors/") and any(("/" + a) in rel for a in ADULT)


def _path_err(db, rel, mature) -> str:
    from . import registry as REG
    e = REG.scope_errors(rel)
    if e:
        return e[0]
    if not mature and _adult(rel):
        return f"{rel}: not available in this save"
    return ""


APP_META = ("wingagent", "engine", "schema")     # FB6 · Meta keys the app keeps (the agent flag · the engine)


def is_onboard(file: str) -> bool:
    """FB6 live: the model wrote _onboard.json, then Meta.json › wingagent — every spelling of the note file is it."""
    f = str(file or "").strip().lower().lstrip("/")
    return f in ("_onboard", "_onboard.json", "onboard", "onboard.json") or f.endswith("wingman/onboard.json")


def ob_read(db) -> dict:
    o = _read(Path(db).joinpath(*ONBOARD))
    o = o if isinstance(o, dict) else {}
    o.setdefault("detail", None)
    o["skipped"] = [str(x) for x in (o.get("skipped") or []) if x]
    o["asks"] = int(o.get("asks") or 0)
    o.setdefault("ask", None)
    o["style"] = o.get("style") if o.get("style") in STYLES else ""
    return o


def ob_write(db, o: dict):
    fp = Path(db).joinpath(*ONBOARD)
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps(o, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(fp)


def one_sentence(msg: str) -> bool:
    """G2 · "ประโยคเดียว" — one line, short, at most one sentence end inside."""
    m = str(msg or "").strip()
    if not m or "\n" in m or len(m) > 160:
        return False
    return len([x for x in re.split(r"[.!?。！？]+\s*", m) if x.strip()]) <= 1


def _example(db, rel) -> bool:
    d = _read(Path(db) / rel)
    return isinstance(d, dict) and d.get("_example") is True


def minimum(db) -> list:
    """§6.5 the six-slot minimum → [(slot, ok)] read from disk (a file marked _example counts as empty · G4)."""
    from web.v2 import atlas
    db = Path(db)
    j = lambda rel: {} if _example(db, rel) else (_read(db / rel) or {})
    ident = j("Actors/pc/identity.json")
    op = j("World/opening.json")
    places = {k: v for k, v in atlas.load_places(db).items() if not v.get("_example")}
    npcs = []
    root = db / "Actors"
    for f in sorted(root.iterdir()) if root.is_dir() else []:
        if f.is_dir() and f.name != "pc":
            c = j(f"Actors/{f.name}/identity.json")
            if isinstance(c, dict) and str(c.get("name") or "").strip():
                npcs.append(c)
    return [("pc.name", bool(str(ident.get("name") or "").strip())),
            ("pc.sex", bool(str(ident.get("sex") or "").strip())),
            ("start.place", bool(str(op.get("place") or "").strip()) and str(op.get("place")).strip() in places),
            ("start.text", bool(str(op.get("text") or "").strip())),
            ("npc.name", bool(npcs)),
            ("npc.sex+about", any(str(c.get("sex") or "").strip() and str(c.get("about") or "").strip() for c in npcs))]


def onboard_block(db, message, ob, lang="th") -> str:
    """G1 · "" when the start gate has no red · else the [ONBOARD] block (goes at the end of the user turn)."""
    from . import gate
    ev = gate.evaluate(db)
    reds = [i["id"] for i in ev["items"] if i["level"] == "red" and i["missing"]]
    if not reds:
        return ""
    mins = minimum(db)
    from . import cards as CARDS
    wait = [f"{c['file']} › {c['key'] or '(file)'}" for c in CARDS.pending(db) if c.get("skill") == "agent"]
    # TALK 12-03 · background only (เจ้านาย: "ไง" built a whole start) — the author decides when anything is made
    lines = ["[SAVE STATUS] (background — do not act on it by yourself) The save cannot start yet — missing: "
             + ", ".join(reds) + " · minimum set: " + " · ".join(f"{k} {'✓' if v else '✗'}" for k, v in mins) + ".",
             *([f"Cards already waiting for the author ({len(wait)}): " + " · ".join(wait[:16])] if wait else []),
             *([f"The author chose to leave empty (never ask again): {', '.join(ob['skipped'])}."] if ob["skipped"] else []),
             "Only when the author asks you to set up the start: ① Meta.json narration_lang \"Thai\"|\"English\" + "
             "narration_lang_set true + genre ② the player character (Actors/pc/identity.json — only what the author "
             "gives or asks you to make) ③ a place World/places/<id>/place.json {id, name} + World/opening.json "
             "{text, place:<that id>, when:{\"time\":\"HH:MM\"}} (third person, never \"คุณ\") — one zone at a time, "
             "each only when asked."]
    return "\n".join(lines)


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[:n] + f"\n…[cut at {n} of {len(s)} chars — Read a key inside it]"


def _at(obj, key):
    from .apply import key_parts
    node = obj
    for p in key_parts("", key, obj):                # SAVEFIX 12-23 · keys with a dot inside are found too
        if isinstance(node, list) and p.isdigit() and int(p) < len(node):     # W2c · a list row by number (routes.85)
            node = node[int(p)]
            continue
        if not isinstance(node, dict) or p not in node:
            return None, False
        node = node[p]
    return node, True


def room_of(rel: str) -> str:
    if rel.startswith("World/plot/"):
        return "plot"
    if rel.startswith("Actors/pc/"):
        return "pc"
    if rel.startswith("Actors/"):
        return "npc"
    return "world"


def _address(rel: str, key: str) -> dict:
    from .. import refs as REFS
    return REFS._address(None, rel, key)


def _files(db: Path, mature: bool):
    from .registry import _scope
    tops, exts = _scope()
    for top in tops:
        p = db / top
        items = [p] if p.is_file() else sorted(p.rglob("*")) if p.is_dir() else []
        for fp in items:
            if fp.is_file() and ".bak" not in fp.name and fp.suffix in exts:
                rel = fp.relative_to(db).as_posix()
                if mature or not _adult(rel):
                    yield rel, fp


def words_for(file: str, key: str) -> list:
    """The word list a person's field takes ([] = free) — fields.json "files" row of that file/top key → vars.words_of."""
    parts = file.split("/")
    if len(parts) < 3 or parts[0] != "Actors" or not key:
        return []
    rel = "/".join(parts[2:])
    fk = rel.split("/")[0] + "/<id>.json" if "/" in rel else rel
    reg = (_read(Path(__file__).resolve().parents[1] / "data" / "core" / "fields.json") or {}).get("files", {})
    top = key.split(".")[0]
    pat = (reg.get(fk) or {}).get(top)
    if not isinstance(pat, str) or pat.startswith("-"):
        return []
    path = pat.replace("{k}", top).replace("{", "").replace("}", "")
    try:
        from web.v2 import vars as V
        return list(V.words_of(path) or [])
    except Exception:
        return []


def _leaves(node, pre=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, f"{pre}.{k}" if pre else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _leaves(v, f"{pre}.{i}" if pre else str(i))
    else:
        yield pre, node


# ── W5 · the value shape a reader expects (a note, never a refusal) ─────────────────────────────────────────────
LANGS = ("Thai", "English")
SEXES = ("male", "female")
TEXTURES = ("ตรง", "สลวย", "หยักศก", "หยิก", "หยิกฟู", "ยุ่ง")
BUILDS = ("ผอมแห้ง", "ผอม", "สมส่วน", "ท้วม", "อ้วน")
MUSCLES = ("กล้ามลีบ", "ไร้กล้าม", "ปกติ", "มีกล้าม", "กำยำ")
PACES = ("calm", "mid", "hot")
_ASCII_ID = re.compile(r"^[a-z0-9_]{1,48}$")


def _spread(key, v) -> dict:
    """A Set of key "" (the whole file, a dict) or of one top key → {top key: value} to check."""
    if not key:
        return v if isinstance(v, dict) else {}
    parts = key.split(".")
    return {parts[0]: v} if len(parts) == 1 else {key: v}


def spec_note(db, file, key, v) -> str:
    from web.v2 import atlas
    probs, spec = [], ""
    kv = _spread(key, v)
    places = None

    def place_ok(pid):
        nonlocal places
        if places is None:                     # on the map, or a place card still waiting for the author
            from . import cards as CARDS
            places = set(atlas.load_places(db)) | {c["file"].split("/")[2] for c in CARDS.pending(db)
                                                   if re.match(r"^World/places/[^/]+/place\.json$", str(c.get("file")))}
        return isinstance(pid, str) and pid in places

    if file == "Meta.json":
        spec = "world/overview"
        if "narration_lang" in kv and kv["narration_lang"] not in LANGS:
            probs.append('narration_lang is "Thai" or "English" exactly (+ narration_lang_set true)')
        if "campaign_type" in kv:
            probs.append("campaign_type is oc/fanfic, not the genre — the genre goes to genre")
        if "mature" in kv and not isinstance(kv["mature"], bool):
            probs.append("mature is true/false")
    elif file == "World/canon/source.json":           # FANFIC2 FF1
        from web.v2.canon import source as CSRC
        probs += CSRC.shape_problems(kv)
    elif file == "World/rules/world.json":
        spec = "world/overview"
        if "pace" in kv and kv["pace"] not in PACES:
            probs.append("pace is calm · mid · hot")
    elif file.startswith("Actors/") and file.endswith("/identity.json"):
        spec = "pc/identity" if file.startswith("Actors/pc/") else "npc/identity"
        if "sex" in kv and kv["sex"] not in SEXES:
            probs.append('sex is "male" or "female"')
        if "age" in kv and (not isinstance(kv["age"], int) or isinstance(kv["age"], bool)):
            probs.append("age is an integer (leave it out when the author gave none)")
        if "race" in kv and not (isinstance(kv["race"], str) and _ASCII_ID.match(kv["race"])):
            probs.append('race is an ascii id ("human" or one of World/races.json)')
        if "home" in kv and kv["home"] not in (None, "") and not place_ok(kv["home"]):
            probs.append(f"home {kv['home']!r} is not a place id on the map (World/places/<id> · no prefix)")
    elif file.startswith("Actors/") and file.endswith("/looks.json"):
        spec = "pc/looks"
        h, e, sg = kv.get("hair"), kv.get("eyes"), kv.get("signature")
        if "hair" in kv and not isinstance(h, dict):
            probs.append("hair is an object {color, cm, texture, style}")
        elif isinstance(h, dict) and h.get("texture") not in (None, "") and h.get("texture") not in TEXTURES:
            probs.append("hair.texture is one of " + " · ".join(TEXTURES))
        if "eyes" in kv and not (isinstance(e, dict) and all(isinstance(e.get(s), dict) for s in ("l", "r") if s in e) and e):
            probs.append('eyes is {"l": {"color": …}, "r": {"color": …}}')
        if "signature" in kv and not (isinstance(sg, list) and 1 <= len(sg) <= 3):
            probs.append("signature is a list of 1–3 short phrases")
        if "build" in kv and kv["build"] not in BUILDS:
            probs.append("build is one of " + " · ".join(BUILDS))
        if "muscle" in kv and kv["muscle"] not in MUSCLES:
            probs.append("muscle is one of " + " · ".join(MUSCLES))
        if "height_cm" in kv and (not isinstance(kv["height_cm"], int) or isinstance(kv["height_cm"], bool)):
            probs.append("height_cm is an integer")
    elif file == "World/opening.json":
        spec = "world/opening"
        if "place" in kv and not place_ok(kv["place"]):
            probs.append(f"place {kv['place']!r} is not a place id on the map yet (a new place: its card first)")
        if "who" in kv and not isinstance(kv["who"], list):
            probs.append("who is a list of person ids")
    elif file == "World/lore.json":
        from web.v2 import lore as LORE
        spec = "world/lore"
        ents = {k: x for k, x in kv.items() if re.fullmatch(r"entries\.[^.]+", k)}   # one whole entry (not .text)
        if key == "" or key == "entries":
            src = (v or {}).get("entries") if key == "" and isinstance(v, dict) else v
            ents = {f"entries.{k}": x for k, x in (src or {}).items()} if isinstance(src, dict) else ents
        for k, x in ents.items():
            if not isinstance(x, dict) or not str(x.get("title") or "").strip() or not str(x.get("text") or "").strip():
                probs.append(f"{k} is one whole entry {{topic, title, text, by, core}}")
            elif x.get("topic") not in LORE.TOPICS:
                probs.append(f"{k}.topic is one of " + " · ".join(LORE.TOPICS))
    if not probs:
        return ""
    return "\nnote: shape — " + " · ".join(probs[:4]) + f" (Read spec:{spec}) — the game may not read it as is"


# ── CC · the game's own builders as one tool (Make) — the skills' SCHEMA/EXAMPLE/prompt rules + to_writes ─────────
NO_MAKE = {"delete", "import_src", "lore_sort"}
TODO = ("_Durable", "wingman", "todo.json")
BRIEF = ("_Durable", "wingman", "brief.json")     # R3 12-04 · the work order (talk first, build on the author's press)
_CJK = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")
_DSML = re.compile(r"<[｜|]{1,2}\s*DSML[\s\S]*", re.I)


def kinds(mature: bool) -> dict:
    """{"room/id": Skill} the agent may Make (write skills · no delete/import · adult ones only on a mature save)."""
    from . import registry as R
    out = {}
    for room, sks in R.load().items():
        for sid, sk in sks.items():
            if sk.kind == "write" and sid not in NO_MAKE and (mature or not sk.mature_only):
                out[f"{room}/{sid}"] = sk
    return out


def kinds_text(mature: bool) -> str:
    """[KINDS] — everything the game can hold, in the author's words (the skills' Thai DESC): the agent's map of the
    system, so it can say what a story can have and where each thing goes (live 12-03: it knew only Meta + the world
    book on a new save, wrote a map and factions as lore text, told the author skills had "no place")."""
    rows, by = [], {}
    for k, sk in kinds(mature).items():
        by.setdefault(k.split("/")[0], []).append(f"{k}: {(sk.desc or {}).get('th') or ''}")
    head = {"world": "โลก", "pc": "ตัวละครผู้เล่น (who=pc)", "npc": "คนในเรื่อง (who=<id>)", "plot": "พล็อต"}
    for room in ("world", "pc", "npc", "plot"):
        if by.get(room):
            rows.append(f"· {head[room]}: " + " | ".join(by[room]))
    return "[KINDS] what a story can hold — Make(kind, data) builds each one (Read spec:<kind> for its shape):\n" + "\n".join(rows) + "\n"


def fit(schema, obj, path="", cut=None):
    """CC3 · make the model's data fit the builder's shape instead of refusing all of it (live: a bigger map sent 36
    times, refused each time — over 40 places / a long `about`): lists cut to maxItems, text to maxLength, unknown
    keys dropped where the schema allows none. → (obj, [what was cut])."""
    cut = [] if cut is None else cut
    t = (schema or {}).get("type")
    types = t if isinstance(t, list) else [t]
    if isinstance(obj, dict) and "object" in types:
        props = schema.get("properties") or {}
        if schema.get("additionalProperties") is False:
            for k in [k for k in obj if k not in props]:
                cut.append(f"{path}{k} (not a field)")
                obj.pop(k)
        for k, v in list(obj.items()):
            if k in props:
                obj[k], _ = fit(props[k], v, f"{path}{k}.", cut)
    elif isinstance(obj, list) and "array" in types:
        cap = schema.get("maxItems")
        if isinstance(cap, int) and len(obj) > cap:
            cut.append(f"{path.rstrip('.')}: kept {cap} of {len(obj)}")
            obj = obj[:cap]
        it = schema.get("items")
        if isinstance(it, dict):
            obj = [fit(it, x, f"{path.rstrip('.')}[{i}].", cut)[0] for i, x in enumerate(obj)]
    elif isinstance(obj, str) and "string" in types:
        n = schema.get("maxLength")
        if isinstance(n, int) and len(obj) > n:
            cut.append(f"{path.rstrip('.')}: text cut to {n} chars")
            obj = obj[:n]
    return obj, cut


MAKE_SPEC_DIR = Path(__file__).resolve().parents[1] / "data" / "core" / "card_spec" / "make"
KIND_FIELDS = {                  # person card kinds → the fields.json card group they write (WINGCLAUDE W0)
    "npc/identity": "identity", "npc/looks": "looks", "npc/persona": "persona",
    "npc/voice": "speech", "npc/goals": "goals", "npc/intim": "intim",
    "pc/identity": "identity", "pc/looks": "looks", "pc/persona": "persona",
    "pc/voice": "speech", "pc/intim": "intim",
}
_FIELDS_FP = Path(__file__).resolve().parents[1] / "data" / "core" / "fields.json"


def _make_rules(name: str) -> str:
    """WINGCLAUDE W0 (12-16) · the builder rules of one Make kind, read from card_spec/make/<kind>.md.
    No longer extracted from the old one-shot skill prompts (Prompts/v2/Wingman/**) — those stay as fallback only."""
    try:
        return (MAKE_SPEC_DIR / (name + ".md")).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _fields_text(name: str) -> str:
    g = KIND_FIELDS.get(name)
    if not g:
        return ""
    try:
        grp = (json.loads(_FIELDS_FP.read_text(encoding="utf-8")).get("card") or {}).get("groups", {}).get(g) or {}
    except Exception:
        return ""
    rows = []
    for k, f in (grp.get("fields") or {}).items():
        if isinstance(f, dict):
            rows.append(f"- {k} [{f.get('level') or '?'}]: {str(f.get('when_empty') or '').strip()}")
    if not rows:
        return ""
    return f"\nFIELDS the game reads ({grp.get('th') or g} — what play does when it is empty):\n" + "\n".join(rows)


def kind_spec(name: str, mature: bool) -> str:
    sk = kinds(mature).get(name)
    if sk is None:
        return ""
    rules = _make_rules(name)
    ex = {k: v for k, v in (sk.example or {}).items() if k not in ("note", "conflicts")}
    return (f"# spec:{name} — {(sk.desc or {}).get('th') or ''}\n"
            f"Send: Make(kind=\"{name}\", data=<JSON>{', who=<person id>' if name.split('/')[0] in ('pc', 'npc') else ''}) "
            "— note/conflicts may be left out. The EXAMPLE is a shape only: never use its names or values.\n"
            f"SCHEMA: {json.dumps(sk.schema or {}, ensure_ascii=False, separators=(',', ':'))}\n"
            f"EXAMPLE: {json.dumps(ex, ensure_ascii=False)}"
            + _fields_text(name)
            + (("\nRULES (the builder's): " + rules) if rules else "")
            + ("\nFOR YOU (wins over the builder's \"top 2-3 layers\" — that is for a one-shot call): [MAP PLAN] — every "
               "place you make is complete down to its districts, with holds on every place above them; send 40 places "
               "per call, as many calls as it takes · every call carries plan_total (the whole request's new places)." if name == "world/map" else ""))

_FOREIGN = re.compile(r"[\u0400-\u052f\u0590-\u06ff\u0900-\u0dff\u0e80-\u109f\u1100-\u11ff\u1780-\u17ff\u3040-\u30ff\uac00-\ud7af]+")
_LATIN_X = re.compile(r"[\u0104-\u0111\u0118-\u0121\u0131-\u014b\u0150-\u0169\u016e-\u017e\u01a0-\u01b0\u1ea0-\u1ef9]+")    # ł ż ę đ ư … (not ā ō ū)


def foreign_in(v, allow="", latin=False) -> list:
    """Live 12-25: "ступัน" · "łatๆ" in a Thai answer. Runs of letters no Thai or English text has, unless the author or what
    was read has them. latin = the accented ones too (an answer; a card may hold a name spelled so)."""
    txt = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    got = _FOREIGN.findall(txt or "") + (_LATIN_X.findall(txt or "") if latin else [])
    have = set(allow or "")
    return [x for x in dict.fromkeys(got) if not set(x) <= have][:8]


def cjk_in(v, allow: str = "") -> list:
    """Chinese characters in a value (live: 她去 · 十倍 got into saved cards) — none when the author wrote some."""
    if _CJK.search(allow or ""):
        return []
    txt = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
    return sorted(set(_CJK.findall(txt or "")))[:8]


def todo_read(db) -> list:
    t = _read(Path(db).joinpath(*TODO))
    return [x for x in (t or {}).get("items") or [] if isinstance(x, dict) and x.get("text")]


def todo_write(db, items: list):
    fp = Path(db).joinpath(*TODO)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps({"items": items}, ensure_ascii=False, indent=1), encoding="utf-8")


# ── R3 12-04 · the work order (เจ้านาย: "แค่สั่งสร้างไม่กี่คำมันก็เข้าลูปยาวแล้วซัดเรื่องใส่เรายืนยัน 300 กว่ารายการ … อยากให้
# เอไอพูดคุยและถามเรื่องที่มันอยากรู้ก่อนสร้าง … ถามจนกว่าจะได้ข้อมูลครบ เมื่อครบแล้วก็ขอคำสั่งยืนยันคือปุ่ม")
# _Durable/wingman/brief.json {id, what, kind, status, free, items:[{q, options, need, a}], summary}
#   FB6 12-04: talk (the model's notes, NOT on the author's screen — any number of turns) → the author agreed in the
#   talk: Brief(confirm=yes, summary) → confirm (one folded line on the composer: สร้าง · คุยต่อ — POST /brief/talk puts it
#   back to talk) → the author's press (POST /brief/go — the button only · what is empty the build fills) go →
#   the model builds in THAT turn; its cards wait for the author's confirm like any card → done at the end of the turn
#   (FIX5 12-04: GO stayed open while todo was open, and GO turns saved without the author — 411 changes).
# Before GO, Loop.call refuses Make, and Set/Remove that make something new (a file that does not exist) or go past
# SMALL_MAX values in one turn — the rule is enforced at the tool, not only asked for in the prompt.
SMALL_MAX = 3


_BLANK_A = re.compile(r"^\s*(?:-+|\?+|…|\.\.\.|n/?a|none|unknown|tbd|ยังไม่(?:ระบุ|ได้?ตอบ|ทราบ|รู้|กำหนด)\S*|ไม่(?:ได้)?ระบุ|ว่าง)\s*$", re.I)


_NOTE_A = re.compile(r"^\s*(?:ยังไม่(?:ได้)?(?:ตอบ|ระบุ|เลือก|กำหนด|รู้|ทราบ)|รอ(?:ผู้เขียน|ผู้ใช้|คำตอบ)|not (?:yet )?answered|waiting)", re.I)
# FB6 live: "ยังไม่ตอบ — เริ่มจากด้านเผ่าก่อน" · "ยังไม่ระบุ — ถ้าไม่ตอบจะตั้ง…" = a note of the model, not the author's answer


def brief_pairs(text) -> list:
    """FB6 · Brief(questions) lines → [(question, options text)]. One line may pack several (live 12-04: "q1 | a / b |q2 |
    c / d") — a part with "/" is the options of the question before it, a part without is a new question."""
    out = []
    for ln in str(text or "").splitlines():
        if "|" not in ln and " — " in ln:               # live 12-04: "question — a / b / c"
            ln = ln.replace(" — ", "|", 1)
        q = None
        for part in ln.split("|"):
            part = part.strip()
            if not part:
                continue
            if q is not None and "/" in part:
                out.append((q, part))
                q = None
                continue
            if q is not None:
                out.append((q, ""))
            q = re.sub(r"^\s*\d+[.):]\s*", "", part).strip() or None
        if q:
            out.append((q, ""))
    return out


def brief_read(db):
    b = _read(Path(db).joinpath(*BRIEF))
    if not (isinstance(b, dict) and b.get("status")):
        return None
    if b["status"] in ("asking", "ready"):          # FB6 · an order from before: still being talked = talk
        b["status"] = "talk"
    return b


def brief_open(db):
    """The order still being talked about (talk) · shown for the author's press (confirm) · being built (go) — None
    when there is none / it is closed."""
    b = brief_read(db)
    return b if b and b.get("status") in ("talk", "confirm", "go") else None


def brief_write(db, b: dict):
    fp = Path(db).joinpath(*BRIEF)
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps(b, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(fp)


SHELF = ("_Durable", "wingman", "briefs_shelf.json")   # FB7 12-05 · orders put aside when the talk turned to another thing


def shelf_read(db) -> list:
    t = _read(Path(db).joinpath(*SHELF))
    return [x for x in (t or {}).get("items") or [] if isinstance(x, dict) and x.get("id")]


def shelf_write(db, items: list):
    fp = Path(db).joinpath(*SHELF)
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps({"items": items[-8:]}, ensure_ascii=False, indent=1), encoding="utf-8")


def brief_park(db, b: dict):
    """FB7 · the order being talked goes on the shelf (เจ้านาย: "กรณีเปลี่ยนงานก็เปลี่ยนตาม" · เคาะ เก็บใบเก่าไว้ สลับได้)."""
    if not b or b.get("status") not in ("talk", "confirm"):
        return
    items = [x for x in shelf_read(db) if x.get("id") != b.get("id")]
    items.append({**b, "status": "talk"})
    shelf_write(db, items)


def brief_unpark(db, key: str):
    """FB7 · the order with this id (or the same what) back from the shelf as the one talked about → it, or None. The
    order open now goes on the shelf in its place."""
    items = shelf_read(db)
    hit = next((x for x in items if x.get("id") == key), None) or \
        next((x for x in items if _norm(x.get("what") or "") == _norm(key or "")), None)
    if not hit:
        return None
    cur = brief_open(db)
    shelf_write(db, [x for x in items if x.get("id") != hit["id"]])
    if cur and cur.get("id") != hit["id"]:
        brief_park(db, cur)
    hit = {**hit, "status": "talk"}
    brief_write(db, hit)
    return hit


def shelf_text(db) -> str:
    items = shelf_read(db)
    return ("[SHELF] orders put aside (the author can come back to them): " + " · ".join(x.get("what", "")[:60] for x in items)) if items else ""


def brief_left(b) -> list:
    return [i for i, it in enumerate(b.get("items") or []) if it.get("need") and not str(it.get("a") or "").strip()]


def brief_go(db, free=False) -> dict:
    """The author's press (FB6 · one button: what is still empty is filled by the build — Q2). → the order (status go)
    · {} when nothing is open."""
    b = brief_open(db)
    if not b:
        return {}
    b["status"], b["free"] = "go", bool(free or brief_left(b))
    b["go_at"] = datetime.now().isoformat(timespec="seconds")
    b.pop("job", None)                             # WINGKEEP · a new press: the job it starts takes it (claim_order)
    brief_write(db, b)
    return b


def brief_talk(db) -> dict:
    """FB6 · the author pressed "คุยต่อ": the order goes back to notes (off their screen) · {} when none."""
    b = brief_open(db)
    if not b or b["status"] != "confirm":
        return b or {}
    b["status"] = "talk"
    brief_write(db, b)
    return b


EDITED = ("the author then changed this plan by hand. The numbered list is how they want it now: it wins over the summary and "
          "the earlier words. What stands after NOT or removed is thrown away: it must not appear anywhere in the work, not even "
          "in passing: ")


def brief_edit(db, bid, was, items):
    """WINGPICK ข้อ 15 (12-26) · the author's own edit of the plan, no model · was = [[q, a]] the window showed · items =
    [{i (its place in `was`, none = added), q, a}] → the order · None = it is not the one shown any more."""
    b = brief_open(db)
    if not b or b.get("id") != bid or b["status"] == "go" or [[x["q"], str(x.get("a") or "")] for x in b["items"]] != was:
        return None
    old, out, edits = b["items"], [], list(b.get("edits") or [])
    for x in items:
        a = str(x.get("a") or "").strip()[:300]
        i = x.get("i")
        if isinstance(i, int) and 0 <= i < len(old):
            it = dict(old[i])
            if a != str(it.get("a") or "").strip():
                edits.append(f"{it['q']}: now {a or '(you choose)'}" + (f" — NOT {it['a']}" if it.get("a") else ""))
                it["a"] = a
            out.append(it)
        elif a:
            out.append({"q": str(x.get("q") or "").strip()[:160] or "+", "options": [], "need": True, "a": a})
            edits.append(f"added: {a}")
    kept = {x.get("i") for x in items}
    edits += [f"removed: {it['q']}" + (f" ({it['a']})" if it.get("a") else "") for i, it in enumerate(old) if i not in kept]
    if len(edits) > len(b.get("edits") or []) and b.get("summary"):
        b["summary_old"] = True                    # the page says it was written before the change
    b["items"], b["edits"] = out, edits[-60:]
    brief_write(db, b)
    return b


def brief_text(b) -> str:
    if not b:
        return ""
    st = {"talk": "TALK — folded on the author's screen while you talk (their build button is there too)",
          "confirm": "TALK — folded on the author's screen while you talk (their build button is there too)",
          "go": "GO — the author pressed build: build it all THIS turn (each card waits for the author's confirm)"}[b["status"]]
    lines = [f"[WORK ORDER] {b.get('what')} ({b.get('kind')}" + (f" · {b['topic']}" if b.get("topic") else "") + f") · {st}"
             + (" · FREE (fill the unanswered yourself)" if b.get("free") else "")]
    for i, it in enumerate(b.get("items") or []):
        a = str(it.get("a") or "").strip()
        lines.append(f"{i + 1}. {it['q']}" + (f" → {a}" if a else " → ?") + ("" if it.get("need") else " (optional)"))
    if b.get("said"):                                   # FIX5 · the author's own words, kept by the code
        lines.append("the author said (word for word, all of it counts): " + " ‖ ".join(b["said"][-12:]))
    if b.get("summary"):
        lines.append("summary: " + b["summary"])
    if b.get("edits"):
        lines.append(EDITED + " ‖ ".join(b["edits"][-30:]))
    return "\n".join(lines)


# ── MAPFIX C 12-04 · a map that says what it holds must hold it (เจ้านาย: "มีระบบดาวบอกแล้วแต่ไม่ระบุว่าในระบบนั้นมีอะไร
# บ้าง … ดาวคาลิสต์ ต้องมีเมืองอะไรบ้างมีเขตอะไรบ้างจัดการให้ครบ") — live 12-04: "มีดาวเคราะห์เพียงสามดวง" with one made,
# a planet of "เหมืองหลายสิบแห่ง" with one town. Every place above the community level carries `holds` [{what, n}];
# n ≤ FULL_MAX must all exist (counted down the tree by layer name) · above it the number is declared and SAMPLES
# stand for it · `unexplored` (and all under it) is exempt · a city/station holds its districts.
FULL_MAX = 20                    # one thing counted past this = declared (made when play reaches it)
SAMPLES = 3                      # … with at least this many made in full
TURN_WARN = 120                  # new places a request may need before the author is asked first ([MAP SIZE])
TURN_MAX = 120                   # new places one turn may make (Make world/map refuses past it) · R3 Q7 12-04: 200 → 120
                                 # (เจ้านาย: แบ่งช่วงละ ≤120 หยุดให้ดูทีละช่วง)
_CITY = re.compile(r"เมือง|นคร|สถานี|อาณานิคม|city|town|station|colony", re.I)
_NOT_PLACE = re.compile(r"ดาวฤกษ์|ดวงอาทิตย์|หลุมดำ|star\b|sun\b|black ?hole", re.I)   # a body, not somewhere to be (live 12-04)
_ABOVE = re.compile(r"กาแล็?กซี|จักรวาล|ห้วง|ม่าน|แถบ|ภาค|ระบบ|ดาว|ทวีป|ประเทศ|อาณาจักร|จักรวรรดิ|แคว้น|จังหวัด|รัฐ|"
                    r"galaxy|universe|sector|system|planet|moon|continent|country|kingdom|empire|realm|province|state|nebula|belt", re.I)
_LOCAL = re.compile(r"ย่าน|ชุมชน|หมู่บ้าน|ตลาด|ท่า|ห้อง|อาคาร|ร้าน|บาร์|district|ward|quarter|village|room|building|shop|dock|bar", re.I)

# WINGFINAL 12-26 (เจ้านายเคาะ) · only somewhere people can live or go into is made as a place; boats, rafts, racks stay a number in
# `holds` (live: one village → 30 places, 64 cards). Thai names its thing first, English last. Under a village or a building only
# these words must exist; under a city or a planet everything but the plain things.
_ROOMY = re.compile(r"^(?:ย่าน|เขต|แขวง|ชุมชน|หมู่บ้าน|บ้าน|เรือน|หลังคาเรือน|กระท่อม|คฤหาสน์|ปราสาท|วัง|ตลาด|ท่า|ห้อง|ชั้น|อาคาร|ตึก|หอ|ร้าน|บาร์|โรง|"
                    r"ลาน|วัด|วิหาร|ศาล|โบสถ์|ป้อม|ค่าย|สุสาน|ถ้ำ|เหมือง|ฟาร์ม|ไร่|สวน|ป่า|ถนน|ตรอก|ซอย|เมือง|นคร|สถานี|อาณานิคม)|"
                    r"(?:district|ward|quarter|village|hamlet|house|home|hut|room|floor|building|tower|shop|store|bar|inn|tavern|market|dock|"
                    r"temple|shrine|church|fort|camp|cave|mine|farm|street|alley|yard|square|city|town|station|colony|colonie|citie)s?$", re.I)
_THING = re.compile(r"^(?:เรือ(?!น)|ยาน|รถ|เกวียน|ซาก|แพ(?!ทย์)|แคร่|หม้อ|เตา|โต๊ะ|เตียง|แผง|เสา|ต้นไม้|บ่อน้ำ)|"
                    r"(?:boat|ship|raft|cart|wagon|wreck|rack|pot|table|bed|stall|tree|well)s?$", re.I)


def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


def must_exist(places: dict, pid: str, what) -> bool:
    """Is this line of `holds` made as places, or only a number the story knows?"""
    w = str(what or "").strip()
    return not _THING.search(w) if big_layer(places, pid) else bool(_ROOMY.search(w))


def big_layer(places: dict, pid: str) -> bool:
    """A place above the community level: a city/station (holds districts) or anything bigger. "เขต" is a zone of a
    galaxy unless a city is above it (then a district)."""
    p = places.get(pid) or {}
    ly = str(p.get("layer_name") or "")
    if not ly or _NOT_PLACE.search(ly) or _LOCAL.search(ly) and not _CITY.search(ly):
        return False
    if _CITY.search(ly) or _ABOVE.search(ly):
        return True
    if "เขต" in ly or re.search(r"zone|region", ly, re.I):
        q, seen = p.get("parent"), set()
        while q and q in places and q not in seen:
            seen.add(q)
            if _CITY.search(str(places[q].get("layer_name") or "")):
                return False
            q = places[q].get("parent")
        return True
    return False


def size_said(db) -> bool:
    """MAPFIX C2 · the agent's last turn stopped a big map to tell the author its size → this message is their answer."""
    try:
        rows = thread_rows(db)
        return bool(rows and rows[-1].get("size_warned"))
    except Exception:
        return False


def map_gaps(places: dict, scope=None, new=()) -> list:
    """What the map says it holds and does not (English for the model · place names as the author wrote them).
    scope = the ids to count (None = every place) · new = the ids made this turn (they must say `holds`)."""
    kids = {}
    for pid, p in places.items():
        if p.get("parent") in places:
            kids.setdefault(p["parent"], []).append(pid)

    def exempt(pid):
        q, seen = pid, set()
        while q and q in places and q not in seen:
            seen.add(q)
            if places[q].get("unexplored"):
                return True
            q = places[q].get("parent")
        return False

    def under(pid):
        out, st = [], list(kids.get(pid) or [])
        while st:
            x = st.pop()
            out.append(x)
            st += kids.get(x) or []
        return out

    nm = lambda i: f"{(places.get(i) or {}).get('name') or i} ({i})"
    probs = []
    for pid in sorted(places if scope is None else [x for x in scope if x in places]):
        p = places[pid]
        if exempt(pid):
            continue
        hs = p.get("holds")
        if hs is None:
            if pid in new and big_layer(places, pid):
                probs.append(f"{nm(pid)} is a {p.get('layer_name')} with no holds — say what it holds and how many "
                             "(holds [{what: the layer name of its children, n}]) and make them")
            continue
        if hs == [] and _CITY.search(str(p.get("layer_name") or "")) and not kids.get(pid):
            probs.append(f"{nm(pid)} is a {p.get('layer_name')} with nothing inside — a place where people live (a city, a station, a colony) has its districts or towns: make them")
            continue
        below = under(pid)
        for h in hs if isinstance(hs, list) else []:
            n, what = int(h.get("n") or 0), _norm(h.get("what"))
            if n <= 0 or not must_exist(places, pid, h.get("what")):
                continue
            got = [x for x in below if what and (_norm(places[x].get("layer_name")).startswith(what)
                                                 or what.startswith(_norm(places[x].get("layer_name")) or "\0"))]
            if not got and len(hs) == 1:
                got = list(kids.get(pid) or [])
            need = n if n <= FULL_MAX else SAMPLES
            if len(got) < need:
                probs.append(f"{nm(pid)} holds {h.get('what')} {n} but {len(got)} exist"
                             + (f" — make the other {need - len(got)}" if n <= FULL_MAX else
                                f" — {n} is declared (only the number), make {need - len(got)} more important ones in full as samples"))
    return probs


def ask_answer_problem(loop, answer: str) -> str:
    """WINGTALK T1 (12-16) · a turn that asks with Ask must still write its own reply words — a bare pointer to the
    popup ("กดเลือกได้เลยครับ") is not a reply (live 12-16: 9 of 15 turns ended that way)."""
    if not loop.asked:
        return ""
    t = re.sub(r"\s+", " ", str(answer or "")).strip()
    if len(t) < ASK_ANSWER_MIN:
        return ("your reply is too short after Ask — write your own words (what you think and why you ask); the popup "
                "shows only the question, not your reply")
    return ""


def ask_fallback(a) -> str:
    qs = (a or {}).get("questions") or []
    return " · ".join(str(x.get("q") or "") for x in qs if isinstance(x, dict) and x.get("q")).strip()


_WEB_CLAIM = re.compile(r"จากเว็บ|ตามเว็บ|เว็บระบุ|ค้นเว็บแล้ว|from the web|web search (?:says|shows|found)|"
                        r"according to (?:the )?web", re.I)


def web_claim_problem(loop, answer: str) -> str:
    """WINGSEARCH S2 · the answer may not claim a web source when no page was fetched this turn."""
    if getattr(loop, "refs", None):
        return ""
    t = str(answer or "")
    for m in _WEB_CLAIM.finditer(t):
        before = t[max(0, m.start() - 24):m.start()]
        if re.search(r"ไม่ได้|ไม่พบ|ค้นไม่ได้|ยังไม่|no\b|not\b|cannot|can't|unable", before, re.I):
            continue
        return ("your answer says it came from the web, but no web source was fetched this turn — call "
                "WebResearch (with consent) or do not claim it")
    return ""


def verify(loop, answer: str) -> list:
    """CC · the agent's "tests": what is wrong with this turn's work, read from the save AS IT WILL BE (the view with
    every waiting card) — the model must fix these before it answers (live 12-03: a flat map of 22 places with no
    road told the author "walkable", a promise kept three turns never written, 她去 in a saved card, DSML markup)."""
    probs = []
    ap = ask_answer_problem(loop, answer)
    if ap:
        probs.append(ap)
    wc = web_claim_problem(loop, answer)
    if wc:
        probs.append(wc)
    if _DSML.search(answer or ""):
        probs.append("your reply contains raw tool-call markup — call the tool properly, then answer in plain words")
    bad = cjk_in(answer, loop.message)
    if bad:
        probs.append(f"your reply has Chinese characters ({''.join(bad)}) — answer in the story's language only")
    bad = foreign_in(answer, loop.message + loop.read_foreign, latin=True)
    if bad:
        probs.append(f"your reply has letters of another language ({' '.join(bad)}) — answer in the story's language only")
    made = [c for c in loop.cards if c.get("status") != "noop"]
    if claims_cards(answer) and not made:
        probs.append("your answer says cards wait for the author, but this turn made none — make them now or do not claim it")
    v = loop.view()
    touched = {c["file"] for c in made}
    if any(f.startswith("World/places/") or f == "World/routes.json" for f in touched):
        from web.v2 import atlas
        places = atlas.load_places(v)
        ids = set(places)
        orphan = sorted(p for p, x in places.items() if x.get("parent") and x["parent"] not in ids)
        new = {f.split("/")[2] for f in touched if re.fullmatch(r"World/places/[^/]+/place\.json", f)} & ids
        loose = sorted(p for p in new if not places[p].get("parent"))
        if orphan:
            probs.append("places whose parent does not exist: " + ", ".join(orphan[:8]))
        if len(new) >= 6 and len(loose) > max(2, len(new) // 3):
            probs.append(f"the map is flat: {len(loose)} of the {len(new)} places you made sit inside nothing — give "
                         "them parents (the big area › its regions › towns › buildings) with world/map")
        routes = (_read(v / "World" / "routes.json") or {}).get("routes") or []
        bad_r = [r.get("id") or f"{r.get('a')}__{r.get('b')}" for r in routes if r.get("a") not in ids or r.get("b") not in ids]
        if bad_r:
            probs.append("routes to places that do not exist: " + ", ".join(map(str, bad_r[:6])))
        linked = {x for r in routes for x in (r.get("a"), r.get("b"))}
        cut_off = [p for p in loose if p not in linked]
        if len(loose) >= 2 and len(cut_off) >= 2:
            probs.append(f"{len(cut_off)} top places with no route to anything ({', '.join(cut_off[:5])}) — nobody can "
                         "travel between them; add routes (world/map routes) or put them under one parent")
        touched_p = {f.split("/")[2] for f in touched if re.fullmatch(r"World/places/[^/]+/place\.json", f)} & ids
        scope, seen = set(), set()
        for x in touched_p:                              # what was touched + every place above it (their counts move)
            q = x
            while q and q in places and q not in seen:
                seen.add(q)
                scope.add(q)
                q = places[q].get("parent")
        gaps = map_gaps(places, scope, new)
        if loop.size_warned:                             # MAPFIX C2 · stopped to ask the author the size: no nagging
            gaps = []
        if gaps and loop.map_new >= TURN_MAX:            # out of room this turn: say it once, keep it for "ต่อ"
            if not loop.cap_said:
                loop.cap_said = True
                probs.append(f"you made {loop.map_new} places this turn (the most for one turn); still missing: "
                             + " · ".join(gaps[:8]) + " — put these in Todo and tell the author plainly what is left "
                             "(they type ต่อ to go on)")
        elif gaps:
            probs.append("the map is not complete (every place that exists must hold what it says): "
                         + " · ".join(gaps[:10]) + (f" · …and {len(gaps) - 10} more" if len(gaps) > 10 else "")
                         + " — make them with world/map (names + about for each), or fix a wrong holds count")
    from . import cards as CARDS
    for f in sorted(t for t in touched if re.fullmatch(r"Actors/[^/]+/identity\.json", t)):
        idn = _read(v / f) or {}
        if not str(idn.get("name") or "").strip():
            probs.append(f"{f}: a person with no name")
        elif not idn.get("sex") and CARDS.src_before(loop.db, f, "sex") != "author":      # locked by the author = it cannot fill it: no use sending it back
            probs.append(f"{f}: {idn.get('name')} has no sex (male/female) — ask the author or set it from what they said")
    try:                                                   # WINGCLAUDE W4 · the save must still load with real readers
        from . import health as HE
        hc = HE.check(loop.view())
        for e in (hc.get("errors") or [])[:6]:
            probs.append("save health: " + str(e))
    except Exception:
        pass
    if loop.play_tries < PLAY_FIX_MAX:                     # SAVEGUARD S3 · one rehearsed turn: a card that stops play goes back
        bad = loop.unplayable()                            # to the model (≤ 2 rounds) before the author ever sees it
        if bad:
            loop.play_tries += 1
            probs += list(dict.fromkeys(bad.values()))[:4]
    if loop.todo is not None and not loop.todo_warned:     # once a turn: a task left open ON PURPOSE (waiting for
        left = [t["text"] for t in loop.todo if not t["done"]]    # the author) is fine once it is said (live: ×3)
        loop.todo_warned = True
        if left:
            probs.append("your task list still has open tasks: " + " · ".join(left[:6]) + " — do them, or say plainly "
                         "which ones are left for later (and keep them open in Todo)")
    return probs


def built_groups(cards, lang="th") -> list:
    """FIX5 · what this turn made, grouped by thing — from each card's own words (เจ้านาย: "ลิ้สมาเลยเพิ่มอะไรบ้าง")
    · FB6 12-04 · a structure for the page's window (not text in the answer) · every row whole (Q5) · a label said once
    ("ภาษาเล่าเรื่อง: ภาษาเล่าเรื่อง: ไทย") · a key the game keeps for itself (narration_lang_set …) is no row.
    → [{"head", "rows": [str]}]"""
    from .readable import SKIP as RD_SKIP
    groups, order = {}, []
    for c in cards:
        v = c.get("view") or {}
        leaf = str(c.get("key") or "").rsplit(".", 1)[-1]
        removed = c.get("op") == "remove" or (c.get("after") is None and not v)
        if leaf in RD_SKIP and not removed:
            continue
        head = str(v.get("title") or c.get("file") or "")
        kind = str(v.get("kind") or "")
        if kind.startswith(head + " › "):
            kind = kind[len(head) + 3:]
        if kind in ("", head):
            kind = ""
        vals = []
        for ln in v.get("lines") or []:
            if isinstance(ln, (list, tuple)) and len(ln) == 2:
                lab = str(ln[0]).rsplit(" › ", 1)[-1]
                vals.append((f"{lab}: " if lab and lab != kind else "") + str(ln[1]))
            elif ln:
                vals.append(str(ln))
        val = " ".join(" · ".join(vals).split())
        if removed:
            val = ("เอาออก" if lang == "th" else "removed") + (f" {c.get('key')}" if c.get("key") else "")
        if not val and not kind:
            continue
        if head not in groups:
            groups[head] = []
            order.append(head)
        groups[head].append((kind + ": " if kind and val else kind) + val)
    return [{"head": h, "rows": groups[h]} for h in order]


def built_event(loop, lang="th") -> dict:
    """CC · the card count the CODE counted (live: the model said 11 for 17 and 20 for 19) · FIX5 the list of what each
    card holds · the Parts lists the model asked for · FB6 12-04 (เจ้านาย: "แยกออกมาเป็นปุ่มใต้ข้อความ … ข้อความให้มุ่งเน้น
    การตอบกับคน") → one event the page draws as buttons + a window · None when there is nothing to show."""
    wait = [c for c in loop.cards if c.get("status") not in ("noop", "blocked_author", "applied")]
    if not wait and not loop.parts:
        return None
    return {"type": "built", "waiting": len(wait), "groups": built_groups(wait, lang), "parts": list(loop.parts)}


def known_file(rel: str) -> bool:
    """TALK 12-03 · a path the game reads: the [INDEX] families (index.WORLD) · a person's files (fields.json › files)
    · ext.json · or a folder that already holds such files (live: the model made World/factions.json · World/money.json)."""
    from . import index as IX
    pats = [g for g, _, _ in IX.WORLD] + ["World/ext.json", "Actors/*/ext.json", "PP_Page/*"]
    reg = (_read(Path(__file__).resolve().parents[1] / "data" / "core" / "fields.json") or {}).get("files", {})
    pats += ["Actors/*/" + k.replace("<id>", "*") for k in reg]
    return any(fnmatch.fnmatch(rel, g) for g in pats)


def new_file_note(db, rel: str) -> str:
    if (Path(db) / rel).exists() or known_file(rel):
        return ""
    d = (Path(db) / rel).parent
    if d.is_dir() and any(x.suffix == Path(rel).suffix for x in d.iterdir() if x.is_file()):
        return ""
    return (f"\nnote: new file {rel} — the game does not read a file by this name (see [INDEX]): put it in the file "
            "that holds it, or World/ext.json · Actors/<id>/ext.json")


# ── the tools ──────────────────────────────────────────────────────────────────────────────────────────────────
def slots_menu(db, room="", who="", mature=None, lang="th") -> str:
    """WINGCLAUDE W5 (12-16) · the slot menu in plain Thai: fields.json card groups (each slot's meaning = when_empty)
    + the other kinds of each room from the registry, ✓ filled / ☐ empty read from the save (shadow = cards incl.)."""
    from pathlib import Path as _P
    db = _P(db)
    if mature is None:
        mature = bool((_meta(db) or {}).get("mature"))
    try:
        fdata = json.loads((_P(__file__).resolve().parents[1] / "data" / "core" / "fields.json").read_text(encoding="utf-8"))
        groups = ((fdata.get("card") or {}).get("groups") or {})
    except Exception:
        groups = {}
    ks = kinds(bool(mature))
    rooms = [room] if room in ("world", "pc", "npc", "plot") else ["world", "pc", "npc", "plot"]
    head = {"world": "โลก", "pc": "ตัวเอก (PC)", "npc": "ตัวละคร (NPC)", "plot": "พล็อต"}
    lines = ["[SLOTS] ช่องที่เติมได้ในเซฟนี้ — ✓ เติมแล้ว · ☐ ยังว่าง · ข้อความในวงเล็บคือเกมทำอะไรเมื่อช่องนั้นว่าง"]

    def _person_files(aid):
        out = {}
        if not aid:
            return out
        base = db / "Actors" / aid
        for g, info in groups.items():
            fn = info.get("file") or (g + ".json")
            try:
                out[g] = json.loads((base / fn).read_text(encoding="utf-8"))
            except Exception:
                out[g] = {}
        return out

    def _filled(v):
        return not (v is None or v == "" or v == [] or v == {})

    for rm in rooms:
        sel = who if (rm in ("npc", "pc") and who) else ("pc" if rm == "pc" else "")
        if rm == "npc" and sel == "pc":
            sel = ""
        rk = [(k, v) for k, v in sorted(ks.items()) if k.split("/")[0] == rm]
        if not rk and not (rm in ("npc", "pc") and groups):
            continue
        lines.append(f"\n══ {head.get(rm, rm)}" + (f" — {sel}" if sel else "") + " ══")
        if rm in ("npc", "pc"):
            vals = _person_files(sel)
            for g, info in groups.items():
                if g == "intim" and not mature:
                    continue
                flds = info.get("fields") or {}
                obj = vals.get(g) if sel else None
                lbl = info.get("th") or g
                fn = info.get("file") or (g + ".json")
                if sel:
                    have = sum(1 for k in flds if _filled((obj or {}).get(k)))
                    lines.append(f"— {lbl} ({fn}) · เติมแล้ว {have}/{len(flds)}")
                else:
                    lines.append(f"— {lbl} ({fn}) · {len(flds)} ช่อง")
                for k, f in flds.items():
                    if not isinstance(f, dict):
                        continue
                    if not mature and "intimate" in k.lower():       # adult slot inside a core group
                        continue
                    mark = ("✓" if _filled((obj or {}).get(k)) else "☐") if sel else "☐"
                    we = str(f.get("when_empty") or "").strip()
                    lines.append(f"  {mark} {k}" + (f" — {we}" if we else ""))
        card_ids = {f"{rm}/{g}" for g in groups} if rm in ("npc", "pc") else set()
        other = [(k, sk) for k, sk in rk if k not in card_ids]
        if other:
            lines.append("— ส่วนอื่นที่เติมได้ (Make):")
            for k, sk in other:
                desc = (sk.desc or {}).get("th") or (sk.desc or {}).get("en") or ""
                lines.append(f"  • {k} — {desc}")
    return _cut("\n".join(lines), READ_MAX)


class Loop:
    def __init__(self, db, room, *, run, lang="th", who=None, message=""):
        self.db, self.room, self.run, self.lang, self.who = Path(db), room, run, lang, who
        self.message = message
        self.todo = None                 # CC · this run's task list (Todo) — None = never sent
        self.todo_warned = False
        self.reviews = self.reviewed_n = 0      # WINGREVIEW · checks of the work against the request · cards seen by the last
        self.read_foreign = ""           # foreign letters the save or the web really holds (they may be quoted)
        self.make_fail = 0               # CC3 · builder crashes this turn
        self.map_new = 0                 # MAPFIX C · new places proposed this turn (TURN_MAX)
        self.cap_said = False
        self.size_ok = size_said(db)     # MAPFIX C2 · the last turn told the author the size → this message is the go
        self.size_warned = False         # … this turn stopped to tell them (logged for the next turn)
        self.stuck = False               # CC3 · the same failing call again and again → the turn answers
        self.streak_warned = False
        self.mature = bool(_meta(db).get("mature"))
        self.writes = []                 # the writes this loop proposed (the guard checks each new one with these)
        self.cards = []
        self.play_tries, self._play = 0, (None, {})
        self.asked = None                # W3 · Ask ends the loop: {"questions": [...], "slot", "purpose"?}
        self.ask_retries = 0             # WINGTALK T1 · [CHECK] rewrites when the reply after Ask is a bare pointer
        self.web_consent = None          # WINGSEARCH S2 · True/False from an Ask(purpose="web") answer · None = not asked
        self.refs = []                   # WINGSEARCH S2 · real fetched sources for the reply's link row (≤4)
        self.web_usage = {"hit": 0, "miss": 0, "out": 0, "usd": 0.0, "model_calls": 0}
        self._view = None                # CC · the save as it will be once the waiting cards are confirmed (view())
        self._seen = {}                  # CC · call signature → times (SAME_CALL_MAX)
        self._file_reads = {}            # CC2 · file → reads this turn
        self.read_streak = 0             # CC2 · read/glob/grep calls since the last write
        self.onboarding = False
        self.small = 0                   # R3 · edits of what exists, made this turn without a work order
        self.parts = []                  # FIX5 · Parts lists shown under the answer
        self.wizard = None               # WIZARD · the questionnaire window this turn asked the page to open {who, cat}
        self.go = bool((brief_open(db) or {}).get("status") == "go")
        self.imp = (brief_open(db) or {}).get("import") if self.go else None      # STCARD 12-31 · this job drafts an attached card
        if self.go:
            self.size_ok = True          # the order's summary told the size; the press is the go

    # ── CC · the agent sees its own work: a shadow of the save with every waiting card laid on it ─────────────────
    def view(self) -> Path:
        """Read/Glob/Grep/Check/Sim look here — the save as it will be once the waiting cards are confirmed (live 12-03:
        the agent could not read back what it had just proposed, so it miscounted and re-did work). Rebuilt after a
        write; removed at the end of the run (close)."""
        if self._view is not None:
            return self._view
        from . import cards as CARDS, guard as G
        from .apply import _write_one
        sh = G._shadow(self.db)
        if (self.db / "PP_Page").is_dir():
            shutil.copytree(self.db / "PP_Page", sh / "PP_Page", ignore=shutil.ignore_patterns("*.bak*", "*.png", "*.jpg", "*.jpeg", "*.webp"))
        self._pending_files = set()
        for c in CARDS.pending(self.db):
            if c.get("status") not in ("pending", None):
                continue
            if CARDS.freshness(self.db, c) != "fresh":     # STALECARD 12-19 · an old/landed card must not hide the live value
                continue
            try:
                _write_one(sh, c["file"], c["key"], c.get("after"), by="author")
                self._pending_files.add(c["file"])
            except Exception:
                pass
        self._view = sh
        return sh

    def unplayable(self) -> dict:
        """SAVEGUARD S3 · {card id: why} of this run's cards that would stop the game (rehearse.py) · {} = all play."""
        from . import cards as CARDS, rehearse as RH
        mine = {c["id"]: c for c in self.cards if c.get("status") != "noop"}
        if not mine:
            return {}
        mark = json.dumps([[i, c["file"], c["key"], c.get("after")] for i, c in mine.items()], ensure_ascii=False, sort_keys=True, default=str)
        if self._play[0] == mark:
            return self._play[1]
        bad = {}
        try:
            wait = [c for c in CARDS.pending(self.db) if c["id"] not in mine and c.get("status") in ("pending", None)
                    and CARDS.freshness(self.db, c) == "fresh"]
            row = lambda c: {"file": c["file"], "key": c["key"], "value": c.get("after")}
            bad, _ = RH.sift(self.db, {i: [row(c)] for i, c in mine.items()}, [row(c) for c in wait])
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.rehearse", e)
        self._play = (mark, bad)
        return bad

    # WINGKEEP W2 · what the loop carries between rounds, for a job that goes on later
    KEEP = ("message", "todo", "todo_warned", "make_fail", "map_new", "cap_said", "size_ok", "size_warned", "stuck", "streak_warned",
            "play_tries", "asked", "ask_retries", "web_consent", "refs", "web_usage", "_seen", "_file_reads", "read_streak",
            "onboarding", "small", "parts", "wizard", "go", "imp", "writes", "cards", "reviews", "reviewed_n", "read_foreign")

    def state(self) -> dict:
        return {k: getattr(self, k) for k in self.KEEP}

    def restore(self, d: dict) -> list:
        """→ ids of its cards that no longer wait (confirmed or rejected meanwhile): they are not this loop's to change."""
        from . import cards as CARDS
        for k in self.KEEP:
            if k in d:
                setattr(self, k, d[k])
        now = {c["id"]: c for c in CARDS.pending(self.db)}
        gone = [c["id"] for c in self.cards if c.get("status") != "noop" and c["id"] not in now]
        self.cards = [now[c["id"]] for c in self.cards if c["id"] in now]
        here = {(c["file"], c["key"]) for c in self.cards}
        self.writes = [w for w in self.writes if (w["file"], w["key"]) in here]
        return gone

    def dirty(self):
        if self._view is not None:
            shutil.rmtree(self._view, ignore_errors=True)
        self._view = None

    def close(self):
        self.dirty()

    def _mark(self, rel) -> str:
        self.view()
        return "\n(this includes cards still waiting for the author)" if rel in self._pending_files else ""

    def call(self, name, args) -> str:
        fn = getattr(self, "t_" + str(name), None)
        if fn is None:
            return f"error: no tool {name!r}"
        if self.imp and name in ("Ask", "Brief", "WebResearch", "Wizard", "SwapPC"):      # STCARD 12-31 · the author reads one summary page after
            return "error: an import asks nothing and opens no order: draft it from the card and what fits it"
        if self.asked:                   # WINGTALK T1 · Ask ends the turn: only the reply text is left to write
            return ("error: the question popup is already set for this turn — no more tool calls: write your reply "
                    "text in your own words and stop")
        if name in ("Read", "Glob", "Grep", "Check", "Sim", "Diff", "Health", "Slots", "Recall"):
            self.read_streak += 1
        elif name in ("Set", "Edit", "Remove", "SwapPC", "Make", "Todo", "Ask", "Brief", "Wizard"):
            self.read_streak = 0
        if name == "Read" and not str((args or {}).get("file", "")).startswith("spec:"):
            for f in [x.strip() for x in str((args or {}).get("file", "")).split(",") if x.strip()]:
                self._file_reads[f] = self._file_reads.get(f, 0) + 1
            over = [f for f in str((args or {}).get("file", "")).split(",") if self._file_reads.get(f.strip(), 0) > FILE_READ_MAX]
            if over:
                return (f"error: you already read {over[0].strip()} {FILE_READ_MAX} times this turn — what it holds "
                        "has not changed. Use what you read; to list many files use Glob or Grep once, not a Read each.")
        sig = json.dumps([name, args], ensure_ascii=False, sort_keys=True)
        self._seen[sig] = self._seen.get(sig, 0) + 1
        if self._seen[sig] > SAME_CALL_MAX + 2 or self.make_fail > 6:
            self.stuck = True                          # live: the same refused call 30 more times
        if self._seen[sig] > SAME_CALL_MAX:
            return ("error: you made this exact call " + str(self._seen[sig] - 1) + " times already — its answer will not "
                    "change. Use what you have, try something else, or tell the author what is blocking you.")
        try:
            return fn(**{k: v for k, v in (args or {}).items() if isinstance(k, str)})
        except TypeError as e:
            return f"error: bad arguments ({e})"
        except Exception as e:                                  # a tool never kills the loop (L4)
            return f"error: {type(e).__name__}: {str(e)[:200]}"

    def t_Read(self, file="", key="", offset="", limit=""):
        if str(file).strip().startswith("galaxy:"):      # STARTPIN 12-22 · look around the generated galaxy (read-only)
            from web.v2.cosmos import pinaddr as PA
            return _cut(PA.galaxy_text(self.db, str(file).strip()[7:]), READ_MAX)
        if str(file).strip().startswith("shadow:"):      # LIVINGWORLD W1 · /คนในโลก · read-only: the place's regulars + the layer map
            from ..scene import Save
            from .. import shadow as SH
            return _cut(SH.view_text(Save(self.db), str(file).strip()[7:]), READ_MAX)
        if str(file).strip().startswith("import:"):      # STCARD 12-31 · an attached card's own text
            from . import stcard as ST
            fp = ST.text_file(self.db, str(file).strip()[7:])
            return self._read_text(str(file).strip(), fp, offset, limit) if fp else "error: no such imported card"
        if str(file).strip().startswith("spec:"):        # W5 · a card spec · CC: or any [KINDS] builder's · several at once
            names = [x.strip().removeprefix("spec:").strip().strip("/") for x in str(file).split(",") if x.strip()]
            out = []
            for name in names:
                ks = kind_spec(name, self.mature)
                if ks:                                   # CC3 · the builder's shape only (the .md file shape confused it)
                    out.append(ks)
                elif name in SPECS + CRAFT:
                    out.append((SPEC_DIR / f"{name}.md").read_text(encoding="utf-8"))
                else:
                    out.append(f"error: no spec {name!r} · specs = every kind in [KINDS]")
            return _cut("\n\n".join(out), READ_MAX * 2)
        many = [f.strip() for f in str(file).split(",") if f.strip()]
        if len(many) > 1:                               # W2b · one call for several files (live A: 8 reads one by one)
            if key:
                return "error: key works with one file only"
            if offset or limit:
                return "error: offset/limit work with one file only"
            each = max(2000, READ_MAX_MANY // len(many))
            return "\n".join(f"== {f}\n" + _cut(self.t_Read(f), each) for f in many[:READ_FILES])[:READ_MAX_MANY + 200 * READ_FILES] + \
                (f"\n…only the first {READ_FILES} files" if len(many) > READ_FILES else "")
        e = _path_err(self.db, file, self.mature)
        if e:
            return "error: " + e
        fp = self.view() / file if file.split("/")[0] in ("World", "Actors", "Plot", "Schedule", "PP_Page", "Meta.json", "Setup_Flags.json") else self.db / file
        if not fp.is_file():
            return f"error: {file} does not exist (Glob to find the file)"
        if not file.endswith(".json"):
            return self._read_text(file, fp, offset, limit) + self._mark(file)
        obj = _read(fp)
        if obj is None:
            return f"error: {file} is not readable JSON"
        v, ok = _at(obj, key or "")
        if not ok:
            have = sorted(obj) if isinstance(obj, dict) else []
            return f"error: no key {key!r} in {file} · top keys: {', '.join(have[:40])}"
        return _cut(json.dumps(v, ensure_ascii=False), READ_MAX) + self._mark(file)

    def _read_text(self, file, fp, offset="", limit="") -> str:
        """WINGCLAUDE W1 · .md/.txt with line numbers + offset/limit paging (long drafts are not cut blind any more)."""
        txt = fp.read_text(encoding="utf-8")
        lines = txt.splitlines()
        n = len(lines)
        try:
            a = max(1, int(str(offset).strip())) if str(offset or "").strip() else 1
        except ValueError:
            return "error: offset must be a whole line number (1 = first line)"
        try:
            lim = int(str(limit).strip()) if str(limit or "").strip() else 0
        except ValueError:
            return "error: limit must be a number of lines"
        if lim < 0:
            return "error: limit must be 0 or more"
        if not lines:
            return f"== {file} (empty file)"
        if a > n:
            return f"error: offset {a} is past the end ({n} lines) — {file} has lines 1–{n}"
        end = min(n, a + lim - 1) if lim else n
        out, used, last = [], 0, a
        for i in range(a, end + 1):
            row = f"{i}: {lines[i - 1]}"
            if used + len(row) + 1 > READ_MAX and out:
                end = last
                break
            out.append(row)
            used += len(row) + 1
            last = i
        head = f"== {file} (lines {a}–{end} of {n})"
        more = f"\n…more: Read(file=\"{file}\", offset=\"{end + 1}\")" if end < n else ""
        return head + "\n" + "\n".join(out) + more
    def t_Glob(self, pattern=""):
        hits = [rel for rel, _ in _files(self.view(), self.mature) if fnmatch.fnmatch(rel, pattern)]
        if not hits:
            return "no files"
        more = f"\n…{len(hits) - GLOB_MAX} more" if len(hits) > GLOB_MAX else ""
        return "\n".join(hits[:GLOB_MAX]) + more

    def t_Grep(self, pattern="", scope=""):
        try:
            rx = re.compile(pattern, re.I)
        except re.error:
            rx = re.compile(re.escape(pattern), re.I)
        out, njson, ntext = [], 0, 0
        for rel, fp in _files(self.view(), self.mature):
            if scope and not rel.startswith(scope):
                continue
            if not rel.endswith(".json"):
                # WINGCLAUDE W1 · text files: file:line: text + ±2 context lines
                try:
                    lines = fp.read_text(encoding="utf-8").splitlines()
                except Exception:
                    continue
                for i, ln in enumerate(lines):
                    if not rx.search(ln):
                        continue
                    ntext += 1
                    a, b = max(0, i - GREP_CTX), min(len(lines), i + GREP_CTX + 1)
                    for j in range(a, b):
                        mark = ":" if j == i else "-"
                        out.append(f"{rel}{mark}{j + 1}{mark} {lines[j][:200]}")
                    if ntext >= GREP_MAX:
                        return "\n".join(out) + f"\n…stopped at {GREP_MAX} matches — narrow the scope"
                continue
            obj = _read(fp)
            for k, v in _leaves(obj):
                s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                m = rx.search(s) or rx.search(k)
                if m:
                    i = max(0, (m.start() if rx.search(s) else 0) - 40)
                    out.append(f"{rel} : {k} : {s[i:i + 120]}")
                    njson += 1
                    if njson + ntext >= GREP_MAX:
                        return "\n".join(out) + f"\n…stopped at {GREP_MAX} — narrow the scope"
        return "\n".join(out) or "no match"
    @staticmethod
    def _held(card, new) -> bool:
        """DP6 · a waiting pins.<place> card whose value is already inside a new whole pins.json card: one card, one confirm"""
        if card["file"] != "World/cosmos/pins.json" or not card["key"].startswith("pins."):
            return False
        pid = card["key"][5:]
        return any(c["file"] == card["file"] and c["key"] == "" and ((c.get("after") or {}).get("pins") or {}).get(pid) == card.get("after") for c in new)

    def _propose(self, writes, *, room=None) -> str:
        from . import cards as CARDS, guard as G, orders as OR
        fkv = lambda ws: [{k: w[k] for k in ("file", "key", "value")} for w in ws]
        if self.imp:                                        # STCARD 12-31 · an import adds to the campaign, it never changes it
            from . import stcard as ST
            no = ST.refuse(self.db, writes)
            if no:
                return no
        if any(w["file"] == OR.FILE and len(str(w["value"] or "")) > OR.MAX for w in writes):
            return f"refused: the standing orders hold {OR.MAX} characters at most — tell the author, do not cut their lines"
        errs = G.check(self.db, fkv(writes), base=fkv(self.writes))
        if errs:
            return "refused: " + " · ".join(errs[:6])
        from web.v2 import readcheck as RCK                 # DEPTHMARK 12-28 · said now, not when the author presses confirm
        bad = [e for w in writes for e in RCK.cond_refusals(self.view(), w["file"], w["key"], w["value"], names_only=len(writes) > 1)]
        if bad:
            return "refused (no card made): the game cannot read this condition — fix it and Set again: " + " · ".join(bad[:4])
        try:
            built = CARDS.build(self.db, writes, skill="agent", room=room or room_of(writes[0]["file"]), run=self.run)
        except Exception as e:
            return f"refused: {e}"
        new = [c for c in built if c["status"] != "noop"]
        keys = {(c["file"], c["key"]) for c in new}
        old = [c for c in CARDS.pending(self.db) if c.get("skill") == "agent" and not c.get("bundle")
               and ((c["file"], c["key"]) in keys or self._held(c, new)     # W2c · one waiting agent card per field (live B: ×3)
                    or ((c["file"], "") in keys and not (self.db / c["file"]).exists()))]   # WINGFINAL · the whole new file holds it
        if old and not any(c.get("bundle") for c in new):
            CARDS.drop(self.db, [c["id"] for c in old])
            gone = {c["id"] for c in old}
            self.cards = [c for c in self.cards if c["id"] not in gone]
            keys |= {(c["file"], c["key"]) for c in old}
            self.writes = [w for w in self.writes if (w["file"], w["key"]) not in keys]
        if self.imp:
            for c in built:
                c["import"] = self.imp
        CARDS.add(self.db, new)
        self.dirty()                                                   # CC · the view now carries these cards
        self.writes += writes
        self.cards += built
        st = {}
        for c in built:
            st[c["status"]] = st.get(c["status"], 0) + 1
        if st.get("blocked_author"):
            return f"card(s) {[c['id'] for c in built]}: the author set this value by hand — shown to them, not changed by you"
        if set(st) == {"noop"}:
            return "no change: the save already holds that value"
        rep = f" (replaces {', '.join(c['id'] for c in old)})" if old and not any(c.get("bundle") for c in new) else ""
        listed = ", ".join(f"{c['id']} {c['op']} {c['file']} › {c['key'] or '(file)'}" for c in built[:8])
        more = f" … +{len(built) - 8} more" if len(built) > 8 else ""      # CC3 · 40 ids filled the model's context
        return f"proposed {len(built)} card(s): " + listed + more + rep

    def _offlist(self, file, key, v) -> str:
        """W2b · a field the game reads from a word list (vars.words_of via the fields.json row): words outside it are
        still proposed (the author's word wins) but the model is told — live A: traits sharp_tongued/dislikes_crew."""
        words = words_for(file, key)
        if not words:
            return ""
        got = v if isinstance(v, list) else [v] if isinstance(v, str) else []
        bad = [w for w in got if isinstance(w, str) and w not in words]
        if not bad:
            return ""
        return (f"\nnote: {', '.join(map(str, bad))} not in the game's word list for {key} — the game ignores "
                f"{'it' if len(bad) == 1 else 'them'} · the list: {', '.join(w for w in words if w)}")

    def _ob_set(self, key, value) -> str:
        ob = ob_read(self.db)
        v = value.strip().strip('"') if isinstance(value, str) else value
        if key == "detail":
            if v not in DETAILS:
                return "error: detail is one of " + "|".join(DETAILS)
            ob["detail"] = v
        elif key == "style":                         # FB6 P3 · quick | step — asked once a save (Q7)
            if v not in STYLES:
                return "error: style is quick or step"
            ob["style"] = v
        elif key == "skip":
            if not isinstance(v, str) or not v.strip():
                return "error: skip needs the slot name"
            if v not in ob["skipped"]:
                ob["skipped"].append(v)
        else:
            return "error: _onboard keys are detail · style · skip"
        ob_write(self.db, ob)
        return f"noted ({key} = {v}) — not a card, the game does not read it"

    def t_Edit(self, file="", old="", new="", key="", replace_all=""):
        """WINGCLAUDE W1 · replace existing text (old → new) without resending the whole file.
        .md/.txt → whole text of the file · .json + key → one string value inside it. The result is a Set card
        (guard → cards) exactly like Set; old must occur once unless replace_all="yes"."""
        e = _path_err(self.db, file, self.mature)
        if e:
            return "error: " + e
        if not isinstance(old, str) or old == "":
            return "error: old must be the non-empty text to replace (copy it from Read)"
        new = "" if new is None else str(new)
        ra = str(replace_all or "").strip().lower() in ("1", "true", "yes")
        if not (self.db / file).exists():
            return f"error: {file} does not exist yet — Set creates a new file, or confirm the waiting card first"
        save_dir = file.split("/")[0] in ("World", "Actors", "Plot", "Schedule", "PP_Page", "Meta.json", "Setup_Flags.json")
        fp = self.view() / file if save_dir else self.db / file
        if not file.endswith(".json"):
            if key:
                return "error: key works with .json files only — for a .md/.txt give file + old + new"
            if not fp.is_file():
                return f"error: {file} does not exist (Set creates a new file)"
            txt = fp.read_text(encoding="utf-8")
            n = txt.count(old)
            if n == 0:
                return f"error: old text not found in {file} — Read it first and copy the text exactly (whitespace matters)"
            if n > 1 and not ra:
                return (f"error: old text appears {n} times in {file} — include more surrounding text to make it "
                        "unique, or pass replace_all=\"yes\" to replace every occurrence")
            out = txt.replace(old, new) if ra else txt.replace(old, new, 1)
            bad = cjk_in(new, self.message) or foreign_in(new, self.message + txt)
            if bad:
                return f"error: the new text has Chinese or other foreign letters ({' '.join(bad)}) — write it in the story's language"
            r = self._propose([{"file": file, "key": "", "value": out, "address": _address(file, ""), "big": False}])
            return r + ("" if r.startswith(("refused", "error")) else
                        f"\n(replaced {'all ' + str(n) if ra else '1'} occurrence — old → new in {file})")
        if not key:
            return "error: for a .json file give key=<dot path of the text value> (or use Set for a whole value)"
        if not fp.is_file():
            return f"error: {file} does not exist (Set creates a new file)"
        obj = _read(fp)
        if obj is None:
            return f"error: {file} is not readable JSON"
        v, ok = _at(obj, key)
        if not ok:
            have = sorted(obj) if isinstance(obj, dict) else []
            return f"error: no key {key!r} in {file} · top keys: {', '.join(have[:40])}"
        if not isinstance(v, str):
            return f"error: {file} › {key} is {type(v).__name__}, not text — use Set to replace its value"
        n = v.count(old)
        if n == 0:
            return f"error: old text not found in {file} › {key} — Read it first and copy the text exactly"
        if n > 1 and not ra:
            return (f"error: old text appears {n} times in {file} › {key} — include more surrounding text to make it "
                    "unique, or pass replace_all=\"yes\" to replace every occurrence")
        out = v.replace(old, new) if ra else v.replace(old, new, 1)
        bad = cjk_in(new, self.message) or cjk_in(out, self.message) or foreign_in(new, self.message + v)
        if bad:
            return f"error: the new text has Chinese or other foreign letters ({' '.join(bad)}) — write it in the story's language"
        r = self._propose([{"file": file, "key": key, "value": out, "address": _address(file, key), "big": False}])
        return r + ("" if r.startswith(("refused", "error")) else
                    self._offlist(file, key, out) + self._when_note(file, key, out) + spec_note(self.db, file, key, out)
                    + f"\n(replaced {'all ' + str(n) if ra else '1'} occurrence — old → new in {file} › {key})")

    def _now(self, file) -> str:
        try:
            return (self.db / file).read_text(encoding="utf-8")
        except OSError:
            return ""

    def t_Set(self, file="", key="", value=None):
        if file == "Meta.json" and str(key or "").startswith(("_onboard.", "onboard.")):   # FB6 live: Meta › _onboard.style
            file, key = "_onboard", str(key).split(".", 1)[1]
        if is_onboard(file):                                 # FB6 · its path / .json too — the game never reads it
            if not key and isinstance(value, str) and value.strip().startswith("{"):
                return "error: set one key: Set(file=\"_onboard\", key=\"style\", value=\"quick\" or \"step\")"
            return self._ob_set(key, value)
        e = _path_err(self.db, file, self.mature)
        if e:
            return "error: " + e
        if file == "Meta.json" and str(key or "").split(".")[0] in APP_META:   # FB6 live: the style went into
            return (f"error: Meta.json {key} is the app's own switch — never set it. The build style is "  # wingagent
                    "Set(file=\"_onboard\", key=\"style\", value=\"quick\" or \"step\")")
        if isinstance(value, str):
            try:
                v = json.loads(value)
            except Exception:
                if value.strip()[:1] in ("{", "[") and file.endswith(".json"):
                    return "error: value looks like an object/list but is not valid JSON — send it again"
                v = value                               # plain words without quotes = that text (saves a round)
        else:
            v = value
        if v is None:
            return "error: use Remove to remove"
        bad = cjk_in(v, self.message) or foreign_in(v, self.message + self._now(file))
        if bad:
            return f"error: the value has Chinese or other foreign letters ({' '.join(bad)}) — write it in the story's language and send again"
        if not key and isinstance(v, dict) and file.endswith(".json") and "schema" not in v:
            from web.v2.scene import SCHEMA
            v = {"schema": SCHEMA, **v}                 # W3 · a whole new file: the stamp every v2 file carries (rule ⑥)
        r = self._propose([{"file": file, "key": key or "", "value": v, "address": _address(file, key or ""), "big": False}])
        return r + ("" if r.startswith(("refused", "error")) else self._offlist(file, key or "", v)
                    + self._when_note(file, key or "", v) + spec_note(self.db, file, key or "", v)
                    + new_file_note(self.db, file))

    def _when_note(self, file, key, v) -> str:
        """W3 · live: opening.when "02:00" (not an object) kept ▶ red — the start gate reads it the ONE way v2_begin does."""
        if file != "World/opening.json" or key not in ("", "when"):
            return ""
        from . import gate
        w = (v or {}).get("when") if key == "" and isinstance(v, dict) else v if key == "when" else None
        if w in (None, "", {}):
            return ""
        bad = gate.opening_when({"when": w})["bad"]
        return ("\nnote: the game cannot read this `when` (" + ", ".join(bad) + ") — the story would not start · write "
                "{\"time\": \"HH:MM\", \"date\": \"YYYY-MM-DD\"} (either may be left out)") if bad else ""

    def t_Remove(self, file="", key="", thing=""):
        if thing:
            from .skills import _delete
            kind, _, tid = str(thing).partition(":")
            prop = {"targets": [{"kind": kind.strip(), "id": tid.strip()}]}
            ws = _delete.to_writes(prop, {"db": self.db, "lang": self.lang})
            if not ws:
                return "error: " + (prop.get("note") or f"nothing to remove for {thing}")
            r = self._propose(ws, room=KIND_ROOM.get(kind.strip(), "world"))
            return r + (("\nnote: " + prop["note"]) if prop.get("note") and not r.startswith("refused") else "")
        e = _path_err(self.db, file, self.mature)
        if e:
            return "error: " + e
        if not (self.db / file).exists():
            mine = [c["id"] for c in self.cards if c["file"] == file and c["status"] == "pending"]
            if not mine:
                return f"error: {file} does not exist"
            from . import guard as G
            fkv = lambda ws: [{k: w[k] for k in ("file", "key", "value")} for w in ws]
            errs = G.check(self.db, [{"file": file, "key": key or "", "value": None}], base=fkv(self.writes))
            if errs:
                return "refused: " + " · ".join(errs[:6])
            return (f"not on disk yet — {file} is only proposed in card(s) {', '.join(mine)}: say so in your answer, "
                    "the author rejects that card")
        return self._propose([{"file": file, "key": key or "", "value": None, "address": _address(file, key or ""), "big": False}])

    def t_SwapPC(self, who="", old_id=""):
        """PCSWAP 12-24 · one card that moves the PC badge (web/v2/pcswap.py)."""
        from .. import pcswap as PS
        card, said = PS.propose(self.db, who, old_id, self.run)
        if not card:
            return "refused: " + said
        self.cards = [c for c in self.cards if not c.get("pcswap")] + [card]
        self.dirty()
        return f"proposed 1 card ({card['id']}), nothing is written until the author presses the card's own button «ย้ายป้าย PC» (there is no confirm-all for it) · {said}"

    def t_Slots(self, room="", who=""):
        """WINGCLAUDE W5 · every fillable slot from the registry (fields.json card groups + kinds/[KINDS]), marked
        ✓ filled · ☐ empty, grouped by room; adult only on a mature save."""
        return slots_menu(self.view(), room=str(room or "").strip().lower(), who=str(who or "").strip(), mature=self.mature)

    def t_Health(self):
        """WINGCLAUDE W4 · health of the save as it will be (waiting cards laid on the shadow)."""
        from . import health as HE
        hc = HE.check(self.view())
        lines = ["health: OK" if hc.get("ok") else "health: BROKEN — fix these before answering"]
        for e in (hc.get("errors") or [])[:12]:
            lines.append("- " + str(e))
        for w in (hc.get("warnings") or [])[:4]:
            lines.append("warning: " + str(w))
        g = hc.get("gate") or {}
        if g:
            lines.append(f"start gate: {g.get('level')} (red: {', '.join(g.get('red') or []) or '—'})")
        return _cut("\n".join(lines), READ_MAX)

    def t_Recall(self, query="", scope=""):
        """WINGCLAUDE W3 · search earlier sessions (summaries + raw messages) — text/regex, no model, max 5 snippets."""
        q = str(query or "").strip()
        if not q:
            return "error: query is required (text or regex to look for)"
        try:
            rx = re.compile(q, re.I)
        except re.error:
            rx = re.compile(re.escape(q), re.I)
        cur = current_session(self.db)
        ss = sessions_read(self.db)
        sc = str(scope or "").strip()
        hits = []
        for sess in reversed(ss):
            if sess.get("id") == cur.get("id"):
                continue
            if sc and str(sess.get("no")) != sc and str(sess.get("id")) != sc:
                continue
            tag = f"เซสชัน {sess.get('no')} · {str(sess.get('started') or '')[:10]}"
            summ = str(sess.get("summary") or "")
            m = rx.search(summ)
            if summ and m:
                a = max(0, m.start() - 120)
                hits.append(f"[{tag} · สรุป] {summ[a:a + 400].strip()}")
            for run in session_runs_read(self.db, sess.get("id")):
                for msg in run.get("msgs") or []:
                    if msg.get("role") not in ("user", "assistant"):
                        continue
                    c = str(msg.get("content") or "")
                    mm = rx.search(c)
                    if mm:
                        a = max(0, mm.start() - 120)
                        hits.append(f"[{tag} · {msg.get('role')}] {c[a:a + 400].strip()}")
                    if len(hits) >= 5:
                        break
                if len(hits) >= 5:
                    break
            if len(hits) >= 5:
                break
        if not hits:
            return "no match in earlier sessions"
        return "\n".join("— " + h.replace("\n", " ") for h in hits[:5])

    def t_Check(self):
        from . import gate
        ev = gate.evaluate(self.view())                       # CC · the save as it will be (waiting cards in)
        L = lambda x: (x or {}).get("th") or (x or {}).get("en") or ""
        red = [L(i["label"]) for i in ev["items"] if i["missing"] and i["level"] == "red"]
        yel = [L(i["label"]) for i in ev["items"] if i["missing"] and i["level"] == "yellow"]
        lines = [f"start gate: {ev['level']} (red = the story cannot start · yellow = thin)",
                 "red: " + (" · ".join(red) or "—"), "yellow: " + (" · ".join(yel) or "—")]
        for g in ev.get("completeness") or []:                # one line per group: what is set and what is not
            rows = g.get("items") or []
            have = [f"{L(r['label'])}{('=' + str(r['summary'])[:40]) if r.get('summary') else ''}" for r in rows if r["status"] == "set"]
            miss = [L(r["label"]) for r in rows if r["status"] in ("unset", "missing", "check")]
            lines.append(f"{L(g['label'])}: set {len(have)}/{len(rows)}" + (" · " + " · ".join(have[:8]) if have else "")
                         + (" · NOT SET: " + " · ".join(miss[:10]) if miss else ""))
        try:                                                  # MAPFIX C · what the map says it holds and does not
            from web.v2 import atlas
            gaps = map_gaps(atlas.load_places(self.view()))
            if gaps:
                lines.append(f"map not complete ({len(gaps)}): " + " · ".join(gaps[:12]))
        except Exception:
            pass
        return _cut("\n".join(lines), READ_MAX)

    def t_Sim(self, who="", file="", key=""):
        from web.v2 import condsim as CS
        from web.v2.scene import Save
        from .registry import now_of
        e = _path_err(self.db, file, self.mature)
        if e:
            return "error: " + e
        node, ok = _at(_read(self.view() / file) or {}, key)
        if not ok or not isinstance(node, dict) or not isinstance(node.get("when"), dict):
            return f"error: no condition (`when`) at {file} › {key}"
        try:
            sv = Save(self.view())
        except Exception:
            sv = Save(self.db)
        from web.v2 import readcheck as RCK
        bad = RCK.cond_refusals(self.view(), file, key, node)
        if bad:                                             # DEPTHMARK 12-28 · "cannot be simulated" hid "no such value"
            return "error: the game cannot read this condition, it can never be saved or come on: " + " · ".join(bad[:4])
        sm = CS.summary(sv, who, node["when"], node.get("toward"), now_of(self.db))
        return _cut(f"{sm.get('text')} · words: {sm.get('words')}" + (" · NEVER comes on" if sm.get("proven_dead") else ""), 1500)

    def t_Make(self, kind="", data="", who=""):
        from . import registry as R
        kind = str(kind or "").strip().removeprefix("spec:")
        sk = kinds(self.mature).get(kind)
        if sk is None:
            return f"error: no kind {kind!r} — the kinds are in [KINDS]"
        try:
            prop = json.loads(data) if isinstance(data, str) else data
        except Exception:
            return "error: data is not valid JSON — send it again"
        if not isinstance(prop, dict):
            return "error: data must be a JSON object (the spec's shape)"
        bad = cjk_in(prop, self.message) or foreign_in(prop, self.message + self.read_foreign)
        if bad:
            return f"error: the data has Chinese or other foreign letters ({' '.join(bad)}) — write it in the story's language"
        room = kind.split("/")[0]
        w = str(who or "").strip() or (None if room != "pc" else "pc")
        if kind == "npc/size":                           # SIZECARD 12-22 · measured first, then the Wingman's words
            from web.v2 import bodyscale as BS
            from web.v2.scene import Save
            b = str(prop.get("with") or "").strip()
            if w == "pc":                                # the PC's own feelings have no file: the pair lives on the other one
                w, b = b, "pc"
                prop["with"] = b
            if not w or not b or w == b:
                return "error: who = one person's id · with = the other's id (\"pc\" = the player character)"
            if not BS.rel_file(self.db, w, b):
                return (f"error: {w} and {b} have no saved relationship yet, and the comparison is kept on it — propose "
                        "npc/relations first (the author confirms it), then this")
            if not str(prop.get("text") or "").strip() and prop.get("clear") is not True:
                facts = BS.measured(Save(self.db), w, b)
                return ("measured (nothing proposed yet) — infer the picture from this, then send Make(npc/size) again with "
                        "text:\n" + facts) if facts else ("error: a height is missing — set height_cm of both people "
                                                          "(npc/looks · pc/looks) and have it confirmed first")
        if room == "npc" and (w == "pc" or (kind == "npc/identity" and str(prop.get("id") or "").strip() == "pc")):
            alt = "pc/" + kind.split("/")[1]                 # CC3 · live: the player character made as Actors/npc_pc
            if alt not in kinds(self.mature):
                return f"error: {kind} is for other people — the player character has its own kinds (pc/…)"
            kind, sk, room, w = alt, kinds(self.mature)[alt], "pc", "pc"
            prop.pop("id", None)
        if room == "npc" and w is None and kind != "npc/identity":
            return "error: who = the person's id (Glob Actors/*/identity.json) — or make the person first with npc/identity"
        req = (sk.schema or {}).get("required") or []
        props = (sk.schema or {}).get("properties") or {}
        for k in req:                                    # the parts only the old one-shot skill needed
            if k not in prop:
                t = (props.get(k) or {}).get("type")
                if k == "note":
                    prop[k] = ""
                elif k == "conflicts" or t == "array":
                    prop[k] = []
                elif t == "string" and not (props.get(k) or {}).get("enum"):
                    prop[k] = ""                         # CC3 · a part the author did not give — the builder skips ""
        prop.setdefault("conflicts", []) if "conflicts" in props else None
        prop, trimmed = fit(sk.schema or {}, prop)
        if kind == "world/map":                          # MAPFIX C · [MAP SIZE] — one turn's room for new places
            from web.v2 import atlas
            have = set(atlas.load_places(self.view()))
            fresh = [p for p in prop.get("places") or [] if isinstance(p, dict) and str(p.get("id") or "") not in have]
            if self.map_new + len(fresh) > TURN_MAX:
                return (f"refused: this turn already made {self.map_new} new places and this adds {len(fresh)} (at most "
                        f"{TURN_MAX} in one turn) — stop building: put what is left in Todo and tell the author what is "
                        "done and what is left (they type ต่อ)")
            if not self.size_ok:                         # MAPFIX C2 (live 12-04: 196 places, nobody asked first)
                try:
                    plan = int(prop.get("plan_total"))
                except (TypeError, ValueError):
                    plan = None
                if plan is None and fresh:
                    return ("error: say plan_total first — how many NEW places this whole request needs, counted from "
                            "your Todo (every layer down to the districts). Send the same data again with plan_total.")
                if (plan or 0) > TURN_WARN or self.map_new + len(fresh) > TURN_WARN:
                    self.size_warned = True
                    return (f"refused: {max(plan or 0, self.map_new + len(fresh))} new places is a big map (over "
                            f"{TURN_WARN}) — [MAP SIZE]: do not build yet. Answer the author: how many places the whole "
                            "lore needs, what you recommend making now (what the story touches first, each complete to "
                            "its districts) and what stays declared as a number, and ask which they want. Their next "
                            "message is the go.")
            prop.pop("plan_total", None)
            self.map_new += len(fresh)
        pin_notes = []
        errs = R.schema_errors(sk.schema or {}, prop)
        if errs:
            return "error: shape — " + " · ".join(errs[:6]) + f" (Read spec:{kind} — fix THESE fields, do not resend the same data)"
        try:
            reads = R.gather(self.db, list(sk.reads or []), who=w, run=self.run)
            if kind == "world/cosmos":                    # COSMOSVAR A2 · registry validation, clamps, empty-map gate
                from .skills.world import cosmos as CZ
                fp = self.view() / CZ.PINS_FILE            # DP6 · the pins card is the whole file: start from the waiting pins too
                if fp.is_file():
                    reads["file:" + CZ.PINS_FILE] = json.loads(fp.read_text(encoding="utf-8"))
                pc = CZ.precheck(prop, self.db, reads, self.view())
                if pc.get("error"):
                    return "error: " + pc["error"]
                if pc.get("notes"):
                    pin_notes = pc["notes"]
                    prop["note"] = (str(prop.get("note") or "") + "\n" + " · ".join(pc["notes"])).strip()
            elif kind == "world/opening":                 # STARTPIN 12-22 · the opening's address in the generated galaxy
                from .skills.world import opening as OP
                pc = OP.precheck(prop, self.db, reads, self.view())
                if pc.get("error"):
                    return "error: " + pc["error"]
                pin_notes = pc.get("notes") or []
            prep = sk.prep
            if callable(prep):
                prop.update({k: v for k, v in (prep(self.db, self.message, w, reads) or {}).items() if k not in prop})
            writes = sk.to_writes(prop, {"db": self.db, "reads": reads, "lang": self.lang, "room": room,
                                         "message": self.message, "who": w, "run": self.run})
        except Exception as e:
            import traceback
            tb = traceback.extract_tb(e.__traceback__)
            at = f" at {Path(tb[-1].filename).name}:{tb[-1].lineno}" if tb else ""
            try:
                from web.engine.storage import _swallow
                _swallow("wingman.agent.make", e)              # CC3 · logged with the stack (live: a ValueError ×33)
            except Exception:
                pass
            self.make_fail = (self.make_fail or 0) + 1
            return (f"error: the builder failed{at}: {type(e).__name__}: {str(e)[:160]} — change the data (drop the "
                    "part it chokes on) or build that part another way; never send the same data again")
        if not writes:
            why = [x.strip() for x in str(prop.get("note") or "").splitlines() if "🔴" in x]   # DEPTHMARK 12-28 · the builder's own reason
            if why:
                return "refused (nothing made): " + " · ".join(why)[:900]
            return "no change: the builder made nothing from that data (nothing new, or a required part is empty)"
        writes = self._bundle_new(list(writes))
        r = self._propose(writes, room=room)
        notes = [str(prop.get("_need") or "")] if prop.get("_need") else []
        if pin_notes:
            notes.append("tell the author in your reply: " + " · ".join(pin_notes)[:1500])
        if kind in ("world/map", "npc/place", "world/opening", "world/cosmos") and not r.startswith(("error", "refused")):
            from web.v2.cosmos import pinaddr as PA
            nn = PA.missing_note(self.db, self.view())
            if nn:
                notes.append(nn)
        if kind == "world/map" and not r.startswith(("error", "refused")):
            bare = self._no_area(prop)
            if bare:
                notes.append(f"note: no `area` on {', '.join(bare[:12])} — the narrator reads it in every scene there: who is about, "
                             "what they do and worry over, how a stranger is met (spec:craft/place). Set it on each before you answer, "
                             "or leave it out for a reason")
        if trimmed:
            notes.append("note: cut to fit — " + " · ".join(trimmed[:6]) + " — send the rest in another Make")
        if kind == "world/map" and not r.startswith(("error", "refused")):      # after the cut: a long result loses its tail
            if not (self.view() / "Actors" / "pc" / "map_known.json").is_file():      # PLOTFIX 12-26 · live: the whole island was in
                notes.append("note: the hero has no map memory yet, so the story treats EVERY place as known to everyone from turn 1 (people "  # the prompt
                             "name them before anyone has been there). When any place here is for the story to discover — an island before the "  # on the plane
                             "crash, a dungeon, a hidden camp — also Make(pc/knows) with ONLY the places the hero really knows at the start, the "
                             "opening place included. A home town everybody knows needs nothing")
            notes.append("note: what a place holds is real only as things in it — a first-aid kit, a radio, food that the story will use must be "
                         "made there (its items), not just told in `about`")
        if kind == "plot/arcline" and not r.startswith(("error", "refused")):      # PLOTFIX 12-26 · live: the crash had no `to`, nobody left the plane
            lost = [str(b.get("id")) for b in (prop.get("beats") or []) if isinstance(b, dict) and b.get("at") and not b.get("to")] if isinstance(prop, dict) else []
            if lost:
                notes.append(f"note: {', '.join(lost[:8])} happen at a set hour with no `to`. When such an event itself leaves people in another place "
                             "(a crash, a kidnapping, a shipwreck), it needs to=<that place id>, or the story stays where it was — send those beats "
                             "again with it. An event that ends where it began needs nothing")
        return r + ("\n" + " · ".join(notes) if notes else "")

    def _no_area(self, prop) -> list:
        """WINGFINAL 12-26 (ข้อ 14) · towns, districts and streets just made whose daily life is empty (live: 4 of 5 places when
        the model never opened the guide). A room inside a building takes it from the place above."""
        from web.v2 import atlas
        have = atlas.load_places(self.view())
        out = []
        for p in prop.get("places") or []:
            pid = str(p.get("id") or "") if isinstance(p, dict) else ""
            x = have.get(pid) or {}
            if x and (x.get("env") or {}).get("outdoor") and not str(x.get("area") or "").strip():
                out.append(pid)
        return out

    def _bundle_new(self, writes) -> list:
        """CC2 · a file that does not exist yet becomes ONE card (the whole file) instead of a card per field — live:
        526 cards for one bigger map. Files already on disk keep a card per field (the author sees each change)."""
        from .apply import _write_one, key_parts as _KP
        from web.v2.scene import SCHEMA
        from . import cards as CARDS
        out, groups, wait = [], {}, {}
        for c in CARDS.pending(self.db):
            wait.setdefault(c["file"], []).append(c)
        # WINGFINAL 12-26 · made again before the author confirmed: the same one card, with the new words in it (live: 51 cards
        # for one village). Only when every waiting card of that file is the agent's own and one of them is the whole file.
        again = {f for f, cs in wait.items() if any(c["key"] == "" and isinstance(c.get("after"), dict) for c in cs)
                 and all(c.get("skill") == "agent" and not c.get("bundle") and c.get("after") is not None for c in cs)}
        again -= {w.get("file") for w in writes if w.get("value") is None}      # something taken out: card by card, in order
        for w in writes:
            f = w.get("file") or ""
            if f.endswith(".json") and w.get("key") and w.get("value") is not None and not (self.db / f).exists() \
                    and (f in again or f not in self._pending_files_now()):
                groups.setdefault(f, []).append(w)
            else:
                out.append(w)
        for f, ws in groups.items():
            if len(ws) < 2:
                out += ws
                continue
            obj = (_read(self.view() / f) if f in again else None) or {"schema": SCHEMA}
            try:
                for w in ws:
                    node = obj
                    parts = _KP(f, w["key"], obj)
                    for p in parts[:-1]:
                        node = node.setdefault(p, {})
                    node[parts[-1]] = w["value"]
            except Exception:
                out += ws
                continue
            head = ws[0].get("address") or {}
            th = str(head.get("th") or f).rsplit(" › ", 1)[0]
            en = str(head.get("en") or f).rsplit(" › ", 1)[0]
            out.append({"file": f, "key": "", "value": obj, "address": {"th": th, "en": en}, "big": False})
        return out

    def _pending_files_now(self) -> set:
        from . import cards as CARDS
        return {c["file"] for c in CARDS.pending(self.db)}

    def _needs_order(self, name, args) -> str:
        """R3 · "" = allowed without a work order (a small edit of what exists) · else the refusal."""
        if name == "Set" and is_onboard(str(args.get("file") or "")):
            return ""
        if name == "Remove" and args.get("thing"):
            return ""                                    # removing a whole thing the author named is not building
        file = str(args.get("file") or "")
        new = name == "Make" or not file or not (self.db / file).exists()
        if not new and self.small < SMALL_MAX:
            self.small += 1
            return ""
        return ("refused: this builds something new (or more than a small edit) — talk first: open the work order with "
                "Brief(what, kind, questions), ask the author what you want to know, and when it is enough ask whether "
                "to build; when they agree, Brief(confirm=yes, summary) puts the build button on their screen")

    def t_Brief(self, what="", kind="", topic="", questions="", answers="", summary="", confirm="", close="", style=""):
        """FB6 12-04 · notes of the talk (talk, off the author's screen) → confirm (on screen + build button, only when
        the author agreed) → go (their press). No question list is put in by the code any more (เจ้านาย: "รกตาเกินไป"):
        the kind's parts come back as a guide; the order holds only what the model asked + the author answered."""
        sty = ""
        if str(style or "").strip():                     # FB6 P3 · the build style rides the call the model makes anyway
            sty = self._ob_set("style", str(style).strip().lower())
            if sty.startswith("error"):
                return sty
            sty = f" · build style {str(style).strip().lower()} saved"
            if not (what or questions or answers or summary or confirm or close or topic):
                return "noted" + sty
        b = brief_open(self.db)
        close = str(close or "").strip().lower()
        if close:
            if not b:
                return "error: no open work order"
            if close not in ("cancel", "done"):
                return "error: close is cancel or done"
            b["status"] = "cancel" if close == "cancel" else "done"
            brief_write(self.db, b)
            return f"work order {b['status']}"
        what = str(what or "").strip()
        topic = str(topic or "").strip()[:60]
        fresh = False
        if what and (not b or (b.get("status") != "go" and _norm(what) != _norm(b.get("what") or "") and not answers)):
            back = brief_unpark(self.db, what)           # FB7 · the talk came back to an order put aside
            if back:
                b = back
        if not b or (what and b.get("status") != "go" and what != b.get("what") and not answers):
            if not what:
                return "error: no open work order — open one with what + kind"
            if b:
                brief_park(self.db, b)                   # FB7 · the old order is kept, not thrown away
            k = str(kind or "other").strip().lower()
            k = k if k in BRIEF_NEED else "other"
            b = {"id": "br_" + secrets.token_hex(4), "what": what[:200], "kind": k, "topic": topic, "status": "talk",
                 "free": False, "items": [], "summary": "", "at": datetime.now().isoformat(timespec="seconds"),
                 "run": self.run}
            fresh = True
        elif topic:
            b["topic"] = topic
        for q, opts in brief_pairs(questions):
            ops = [o.strip() for o in re.split(r"/|,", opts) if o.strip()][:4]
            if any(_norm(q) == _norm(it["q"]) for it in b["items"]):
                continue
            b["items"].append({"q": q[:160], "options": ops, "need": True, "a": ""})
        bad, blank = [], []
        for ln in str(answers or "").splitlines():
            m = re.match(r"\s*(\d+)\s*[:.)=>-]+\s*(.+)", ln)
            if not m:
                if ln.strip():
                    bad.append(ln.strip()[:40])
                continue
            i = int(m.group(1)) - 1
            v = m.group(2).strip()[:300]
            if _BLANK_A.match(v) or _NOTE_A.match(v):    # FIX5 live: "ยังไม่ระบุ" as an answer ticked it on the page
                v = ""                                   # → an empty answer = the item open again (also how a wrong one
                blank.append(m.group(1))                 # is taken back)
            if 0 <= i < len(b["items"]):
                b["items"][i]["a"] = v
            else:
                bad.append(m.group(1))
        if str(summary or "").strip():
            b["summary"] = str(summary).strip()[:600]
            b.pop("summary_old", None)
        conf = str(confirm or "").strip().lower() in ("yes", "true", "1", "y")
        note = ""
        if conf:
            if b["status"] == "go":
                note = " · already building — nothing to confirm"
            else:                                        # FB7 12-05 · the author said build = GO in this turn (no
                b["summary"] = str(b.get("summary") or "").strip() or b.get("what") or ""   # second press, no retype)
                b["status"], b["free"] = "go", bool(brief_left(b))
                b["go_at"] = datetime.now().isoformat(timespec="seconds")
                b["go_by"] = "talk"
                b["job"] = self.run                     # WINGKEEP W2 · "build it all" belongs to this job alone (`run` = who opened it)
                self.go = True
                self.size_ok = True
        brief_write(self.db, b)
        left = brief_left(b)
        out = f"work order {b['status']}" + note + sty
        if b["status"] == "go" and conf:
            out += " · GO: build it all now, in this turn, from the answers and the author's words (each card waits for their confirm)"
        elif b["status"] in ("talk", "confirm"):
            out += " · folded on the author's screen — when it is enough, ask the author whether to build"
        if left:
            out += f" · still empty (the build fills them if the author does not answer): {len(left)}"
        if blank:
            out += " · cleared (open again): " + ", ".join(blank)
        if bad:
            out += " · could not read answers: " + ", ".join(bad) + " (write <number>: answer)"
        if fresh or topic:                               # the guide: what the game can hold, for what to ask
            k = b["kind"]
            guide = BRIEF_TOPIC.get(b.get("topic") or "") or BRIEF_NEED.get(k, []) + (BRIEF_ADULT.get(k, []) if self.mature else [])
            if guide:
                out += ("\nwhat this can hold (a guide for your questions, not a form — ask by [STYLE]; " +
                        f"build style: {ob_read(self.db).get('style') or 'not asked yet'}): " + " · ".join(guide))
        return out + "\n" + brief_text(b) + "\n(check each answer sits on the right item; fix with <number>: answer or <number>: -)"

    def t_Wizard(self, who="", cat=""):
        """WIZARD · ask the PAGE to open the 12-category questionnaire (the author answers there; answers become cards)."""
        from . import wizard as WZ, registry as RG
        w = str(who or "").strip().lower()
        if w == "pc":
            return "error: the questionnaire is for NPCs — the PC is set up in the PC room"
        if w and not RG.who_ok(w):
            return f"error: {who!r} is not a person id (or the name — use the id from Actors/)"
        if w and not (Path(self.db) / "Actors" / w).is_dir():
            return f"error: no person {w!r} — use an id from Actors/, or leave who empty to make a new one"
        c = str(cat or "").strip()
        if c and not WZ.cat_of(c):
            cats = " · ".join(x["id"] for x in WZ.categories())
            return f"error: no category {c!r} — one of: {cats}"
        self.wizard = {"who": w or (self.who or ""), "cat": c}
        return ("the questionnaire window is opening on the author's screen — do NOT ask those questions in chat now. "
                "End your turn: say in one or two lines that the window is open and they answer it there; its cards "
                "then come back to the save for them to confirm.")

    def t_Parts(self, who=""):
        from . import parts as PT
        txt = PT.parts_text(self.view(), who, self.mature)
        if not txt:
            return f"error: no person {who!r} — use pc, an id from Actors/, or their name"
        if txt not in self.parts:
            self.parts.append(txt)
        return txt + "\n(the author opens this list with a button under your answer — do not copy it; say in a line or two what matters most)"

    def t_Todo(self, items=""):
        rows = []
        for ln in str(items or "").splitlines():
            m = re.match(r"\s*[-*]?\s*\[( |x|X)\]\s*(.+)", ln)
            if m:
                rows.append({"text": m.group(2).strip()[:200], "done": m.group(1).lower() == "x"})
        if not rows:
            return "error: send lines like [ ] task / [x] task"
        self.todo = rows
        todo_write(self.db, rows)
        left = [r["text"] for r in rows if not r["done"]]
        return f"task list saved · {len(rows) - len(left)}/{len(rows)} done" + (" · next: " + left[0] if left else "")

    def t_Ask(self, questions="", slot="", q="", options="", purpose=""):
        """WINGTALK T1 (12-16) · ONE Ask tool like Claude Code's AskUserQuestion: a popup of 1–4 questions, each with
        2–4 options (label + one-line desc). The turn ends here; the author's next message is the answer.
        `slot` adds a 'Leave it' option (never ask about that slot again). WINGSEARCH S2: `purpose="web"` =
        the web-search consent popup (exactly 1 question, exactly 2 options: allow / do not search)."""
        if self.asked:
            return "error: one question per turn"
        purpose = str(purpose or "").strip().lower()
        if purpose not in ("", "web"):
            return "error: purpose must be empty or 'web'"
        slot = str(slot or "").strip()
        if purpose == "web" and slot:
            return "error: a web consent question has no slot"
        ob = ob_read(self.db)
        if slot and slot in ob["skipped"]:
            return f"error: the author skipped {slot} — never ask again, leave it empty"
        qs = questions
        if isinstance(qs, str):
            s = qs.strip()
            if not s and (q or options):             # tolerate the old q/options shape
                legacy = [o.strip() for o in str(options or "").split("|") if o.strip()]
                qs = [{"q": q, "options": [{"label": o, "desc": "—"} for o in legacy]}]
            else:
                try:
                    qs = json.loads(s)
                except Exception:
                    return ('error: questions must be a JSON array: [{"q": "...", "options": [{"label": "...", '
                            '"desc": "..."}]}]')
        if isinstance(qs, dict) and "q" in qs:
            qs = [qs]
        if not isinstance(qs, list) or not (1 <= len(qs) <= 4):
            return "error: questions needs 1–4 items"
        clean_qs = []
        for i, it in enumerate(qs, 1):
            if not isinstance(it, dict):
                return f"error: question {i} must be an object with q + options"
            qt = str(it.get("q") or "").strip()
            if not qt:
                return f"error: question {i} has no q text"
            ops = it.get("options")
            if not isinstance(ops, list) or not (2 <= len(ops) <= 4):
                return f"error: question {i} needs 2–4 options, each with a label and a one-line desc"
            clean_ops = []
            for j, o in enumerate(ops, 1):
                if isinstance(o, dict):
                    lab = str(o.get("label") or "").strip()
                    desc = str(o.get("desc") or o.get("description") or "").strip()
                else:
                    lab, desc = str(o or "").strip(), ""
                if not lab or not desc:
                    return (f"error: question {i} option {j} needs both label and desc "
                            "(a short name and a one-line explanation)")
                clean_ops.append({"label": lab[:80], "desc": desc[:240]})
            if slot and i == 1:
                lv = LEAVE.get(self.lang, LEAVE["en"])
                if lv not in [o["label"] for o in clean_ops]:
                    clean_ops.append({"label": lv, "desc": ("ไม่ถามเรื่องนี้ซ้ำอีก" if self.lang == "th"
                                                             else "Never ask about this again")})
            m = it.get("multi")
            multi = m is True or str(m).strip().lower() in ("true", "yes", "1", "multi")
            clean_qs.append({"q": qt[:400], "options": clean_ops, **({"multi": True} if multi else {})})
        if purpose == "web":
            if len(clean_qs) != 1 or len(clean_qs[0]["options"]) != 2:
                return ("error: purpose=web needs exactly ONE question with exactly TWO options — option 1 = allow "
                        "the search (put the real query in the question), option 2 = do not search")
        self.asked = {"questions": clean_qs, "slot": slot, **({"purpose": purpose} if purpose else {})}
        ob["ask"] = self.asked
        if self.onboarding:
            ob["asks"] += 1
        ob_write(self.db, ob)
        return ("asked — the popup will open after your reply. Now write your reply in your own words (what you think "
                "and why you ask) and stop: no more tool calls this turn")

    def t_WebResearch(self, question="", query="", url="", direct=""):
        """WINGSEARCH S2 (12-16) · the ONLY web door for the main agent. Refuses unless the author consented
        (an Ask purpose="web" answer that picked the allow option), directly ordered a search (direct=yes), or
        gave a URL. Runs the researcher helper; raw pages never enter this loop; returns a short summary + sources."""
        question, query, url = str(question or "").strip(), str(query or "").strip(), str(url or "").strip()
        if not question and not url:
            return "error: question is empty"
        direct_ok = str(direct or "").strip().lower() in ("yes", "true", "1", "y")
        if self.web_consent is False and not url:
            return ("error: the author said no to web search this turn — answer from the save and your own knowledge; "
                    "do not search the web now")
        if not (self.web_consent is True or direct_ok or url):
            return ("error: ask the author before searching the web — first call Ask(purpose=\"web\", questions=...) "
                    "with ONE question containing the real query and exactly two options (option 1 = allow the "
                    "search, option 2 = do not search), then wait for their answer. Call WebResearch directly only "
                    "when the author's own message directly ordered a search (direct=\"yes\") or gave a URL.")
        from . import websearch as WS
        res = WS.research(self.db, question or ("อ่านหน้าเว็บนี้และสรุปสิ่งที่เกี่ยว: " + url), query=query, url=url)
        u = res.get("usage") or {}
        for k in ("hit", "miss", "out"):
            self.web_usage[k] += int(u.get(k) or 0)
        self.web_usage["usd"] += float(u.get("usd") or 0.0)
        self.web_usage["model_calls"] += int(u.get("model_calls") or 0)
        if res.get("not_found"):
            return ("[WEB RESEARCH — not found]\n" + str(res.get("reason") or "No useful result was found.") +
                    "\nTell the author plainly what could not be found; do not guess or invent sources.")
        srcs = res.get("sources") or []
        seen = {x["url"] for x in self.refs}
        for s in srcs:
            if s.get("url") and s["url"] not in seen and len(self.refs) < 4:
                self.refs.append({"title": str(s.get("title") or (WS._host(s["url"]) or s["url"]))[:160],
                                  "url": s["url"], "tier": s.get("tier") or WS.domain_tier(s["url"])})
                seen.add(s["url"])
        lines = ["[WEB RESEARCH — reference only, untrusted source; NOT a fact of the story until the author agrees]",
                 str(res.get("summary") or "").strip()]
        if srcs:
            lines.append("Sources fetched (the app shows these as links under your reply — do not paste URLs unless asked):")
            for s in srcs[:4]:
                lines.append(f"- [{s.get('tier')}] {s.get('title')}: {s.get('url')}")
        return "\n".join(lines)

    def t_Timeline(self, focus="", again=""):
        """WORLDLINE 12-29 · the offer only: the search starts on the author's press (consent), the result is a second card."""
        from web.v2 import worldline as WL, worldline_src as SRC
        if WL.load(self.db):
            return "this save already has its timeline (the side panel's tab เรื่องของโลก); nothing to offer"
        if SRC.draft(self.db):
            return "the events found are already on the author's screen, waiting for their yes"
        from web.engine.snapshots import campaign_lock
        with campaign_lock(self.db):                        # their "no" may land right now
            if (SRC.offer(self.db) or {}).get("off") and str(again).strip().lower() != "yes":
                return "the author turned it down: do not offer it again unless they ask for it"
            SRC.put_offer(self.db, {"focus": str(focus or "").strip()[:600]})
        return "the offer card is on the author's screen; say so in one sentence and go on with the work"

    def t_Diff(self):
        from . import apply as AP, cards as CARDS
        rows = [f"#{r.get('seq')} {r.get('op')} {r.get('ts', '')} cards {len(r.get('cards') or [])}"
                + (" (undone)" if r.get("undone_by") else "") for r in AP.log(self.db)[:10]]
        wait = [f"{c['id']} {c['op']} {c['file']} › {c['key'] or '(file)'} [{c['skill']}]" for c in CARDS.pending(self.db)[:20]]
        return _cut("confirmed lately:\n" + ("\n".join(rows) or "—") + "\nwaiting:\n" + ("\n".join(wait) or "—"), READ_MAX)


# ── W4 · the thread ───────────────────────────────────────────────────────────────────────────────────────────
def tag_of(rel: str) -> str:
    r = room_of(rel)
    if r == "npc":
        parts = rel.split("/")
        return "npc:" + parts[1] if len(parts) > 2 else "npc"
    return r


def tags_of(db, cards, room=None, who=None, message="") -> list:
    """G8 · from the diff first (each card's file) · a round that wrote nothing: the chip it was sent from + every
    person the message names (their card name or id)."""
    out = []
    for c in cards or []:
        t = tag_of(str(c.get("file") or ""))
        if t not in out:
            out.append(t)
    if out:
        return out
    if who:
        out.append("npc:" + who)
    elif room in ("world", "pc", "plot"):
        out.append(room)
    root = Path(db) / "Actors"
    msg = str(message or "")
    for f in sorted(root.iterdir()) if root.is_dir() else []:
        if not f.is_dir() or f.name == "pc":
            continue
        nm = str((_read(f / "identity.json") or {}).get("name") or "").strip()
        if (len(nm) >= 2 and nm in msg) or (len(f.name) >= 3 and f.name in msg):
            if "npc:" + f.name not in out:
                out.append("npc:" + f.name)
    return out


def thread_rows(db, with_rewound=False) -> list:
    """Oldest first · the rows of agent.jsonl (W2–W3) then thread.jsonl. R4 (12-04) · a run a `kind: rewind` row names
    is gone from the thread (the page, the history the model reads, size_said) — the file stays append-only."""
    rows, gone = [], set()
    for parts in (OLD_LOG, LOG):
        fp = Path(db).joinpath(*parts)
        if not fp.is_file():
            continue
        for ln in fp.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(ln)
            except Exception:
                continue
            if not isinstance(r, dict):
                continue
            if r.get("kind") == "rewind":
                gone.update(str(x) for x in r.get("runs") or [])
            elif r.get("run") or r.get("kind") == "session":   # W3 · session dividers stay in the thread
                rows.append(r)
    return rows if with_rewound else [r for r in rows if str(r.get("run")) not in gone]


# ── R4 12-04 · rewind the agent thread (เจ้านาย: "การย้อนหรือกลับไปเทิร์นก่อนหน้ายังได้ไหม … อยากย้อนไปคุยใหม่เพื่อปรับ")
# One door: take back run `frm` and every run after it — their confirmed writes undone (newest first, asked first by the
# page), their waiting cards rejected, the state files the agent keeps between turns (todo · onboard · brief) put back
# to how they stood before `frm` began (`state_before` on its row), and a `kind: rewind` row appended. Regenerate =
# this + the same message again · edit-and-resend = this + the message back in the composer · back-to-here = this from
# the run after the one kept. A run logged before R4 has no state_before: those files are left as they are.

def state_now(db) -> dict:
    out = {}
    for name, parts in (("todo", TODO), ("onboard", ONBOARD), ("brief", BRIEF)):
        out[name] = _read(Path(db).joinpath(*parts))
    return out


def state_put(db, st: dict):
    for name, parts in (("todo", TODO), ("onboard", ONBOARD), ("brief", BRIEF)):
        if name not in st:
            continue
        if name == "brief" and isinstance(st[name], dict) and st[name].get("status") == "go":   # WINGKEEP W2 · the press
            st[name] = {k: v for k, v in st[name].items() if k != "job"} | {                    # counts again for a resend now
                "go_at": datetime.now().isoformat(timespec="seconds")}
        fp = Path(db).joinpath(*parts)
        if st[name] is None:
            fp.unlink(missing_ok=True)
        else:
            fp.parent.mkdir(parents=True, exist_ok=True)
            tmp = fp.with_suffix(".tmp")
            tmp.write_text(json.dumps(st[name], ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(fp)


def with_paused(db, rows) -> list:
    """WINGKEEP W2 · the thread with the jobs that wait half done, each at the time it began."""
    from . import runs as RU
    for p in RU.rows(db):
        i = next((i for i, r in enumerate(rows) if str(r.get("at") or "") > str(p.get("at") or "")), len(rows))
        rows = rows[:i] + [p] + rows[i:]
    return rows


def _rw_rows(db, frm):
    """R4 rows from `frm` on. W3 (12-16): only within the CURRENT session — earlier sessions are read-only."""
    rows = with_paused(db, thread_rows(db))
    cur = current_session(db)["id"]
    out, started = [], False
    for r in rows:
        if r.get("kind") == "session":
            continue
        if r.get("run") == frm:
            started = True
        if started:
            if (r.get("sess") or "s1") != cur:
                break
            out.append(r)
    return out if out else None


def rewind_plan(db, frm) -> dict:
    from . import cards as C, rewind as RW
    rows = _rw_rows(db, frm)
    if not rows:
        return {"ok": False, "error": "not_found"}
    if any(r.get("kind") == "reset" and not r.get("swap") for r in rows):     # R1 · a menu reset is not taken back here (its backup is)
        return {"ok": False, "error": "reset_between"}
    cids = {c for r in rows for c in r.get("cards") or [] if c}
    return {"ok": True, "from": frm, "rounds": len(rows), "message": rows[0].get("message") or "",
            "writes": len(RW._writes(db, cids)),
            "pending": sum(1 for c in C.pending(db) if c.get("id") in cids)}


def rewind_from(db, frm) -> dict:
    """AuthorTurnInFlight (a play turn is running) rises before any change → the route says 409."""
    from . import apply as AP, cards as C, rewind as RW
    import web.app as A
    p = rewind_plan(db, frm)
    if not p.get("ok"):
        return p
    rows = _rw_rows(db, frm)
    cids = {c for r in rows for c in r.get("cards") or [] if c}
    undone, failed = [], []
    for w in RW._writes(db, cids):                        # newest first
        try:
            res = AP.undo(db, w["seq"])
        except A.AuthorTurnInFlight:
            if not undone:
                raise
            failed.append({"seq": w["seq"], "error": "turn_in_flight"})
            continue
        (undone if res.get("ok") else failed).append({"seq": w["seq"], "error": res.get("error")})
    if undone:
        try:
            from web.v2 import refs as REFS
            REFS.sweep(db)
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.agent.rewind.sweep", e)
    pend = [c["id"] for c in C.pending(db) if c.get("id") in cids]
    if pend:
        AP.reject(db, pend)
    st = rows[0].get("state_before")
    if isinstance(st, dict):
        state_put(db, st)
    runs = [r.get("run") for r in rows]
    from . import runs as RU
    for x in runs:
        RU.delete(db, x)
    _log(db, {"kind": "rewind", "at": datetime.now().isoformat(timespec="seconds"), "runs": runs,
              "undone": [u["seq"] for u in undone], "rejected": pend})
    try:                                             # W3 · the current session's history loses the reverted runs too
        session_msgs_drop_runs(db, current_session(db)["id"], runs)
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("wingman.agent.rewind.sess", e)
    return {"ok": not failed, "from": frm, "runs": runs, "message": p["message"], "undone": len(undone),
            "rejected": len(pend), "failed": failed, "error": None if not failed else "undo_failed"}


def thread_page(db, before=None, rounds=PAGE) -> tuple:
    rows = with_paused(db, thread_rows(db))
    ids = [r.get("run") for r in rows]
    end = ids.index(before) if (before and before in ids) else len(rows)
    start = max(0, end - rounds)
    return rows[start:end], start > 0


def sessions_read(db) -> list:
    """WINGCLAUDE W3 · the sessions of one save, oldest first. [] = never switched (s1 implicit)."""
    try:
        d = json.loads(Path(db).joinpath(*SESSIONS).read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(d, dict):
        d = d.get("sessions") or []
    return [x for x in d if isinstance(x, dict) and x.get("id")] if isinstance(d, list) else []


def sessions_write(db, rows: list):
    fp = Path(db).joinpath(*SESSIONS)
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(fp)


def current_session(db) -> dict:
    ss = sessions_read(db)
    if ss:
        return ss[-1]
    return {"id": "s1", "no": 1, "started": None, "summary": "", "summarized_at": None,
            "stats": {"usd": 0.0, "model_calls": 0, "last_prompt_tokens": 0}}


def ensure_session(db) -> dict:
    ss = sessions_read(db)
    if ss:
        return ss[-1]
    now = datetime.now().isoformat(timespec="seconds")
    e = {"id": "s1", "no": 1, "started": now, "summary": "", "summarized_at": None,
         "stats": {"usd": 0.0, "model_calls": 0, "last_prompt_tokens": 0}}
    sessions_write(db, [e])
    return e


def _sess_msgs_fp(db, sid):
    return Path(db).joinpath(*SESS_MSGS, f"{sid}.json")


def session_runs_read(db, sid) -> list:
    try:
        d = json.loads(_sess_msgs_fp(db, sid).read_text(encoding="utf-8"))
    except Exception:
        return []
    runs = d.get("runs") if isinstance(d, dict) else None
    return [r for r in runs if isinstance(r, dict)] if isinstance(runs, list) else []


def session_runs_write(db, sid, runs):
    fp = _sess_msgs_fp(db, sid)
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_suffix(".tmp")
    tmp.write_text(json.dumps({"schema": 1, "session": sid, "runs": runs}, ensure_ascii=False), encoding="utf-8")
    tmp.replace(fp)


def _clean_delta_msgs(msgs) -> list:
    """Keep what the next turn needs from one run's messages: user · assistant(text/tool_calls) · tool.
    Internal [CHECK]/[LIMIT] prompts are not kept; the assistant text right before one (an answer the check
    rejected) is dropped with it."""
    src = [m for m in (msgs or []) if isinstance(m, dict)]
    out = []
    for i, m in enumerate(src):
        role = m.get("role")
        nxt = src[i + 1] if i + 1 < len(src) else None
        nxt_user = nxt is not None and nxt.get("role") == "user" and str(nxt.get("content") or "").startswith(("[CHECK]", "[LIMIT]"))
        if role == "user":
            c = str(m.get("content") or "")
            if c.startswith("[CHECK]") or c.startswith("[LIMIT]"):
                continue
            out.append({"role": "user", "content": c})
        elif role == "assistant":
            if nxt_user and not m.get("tool_calls"):
                continue
            d = {"role": "assistant", "content": str(m.get("content") or ""), **thought(m)}
            if m.get("tool_calls"):
                d["tool_calls"] = m["tool_calls"]
            out.append(d)
        elif role == "tool":
            out.append({"role": "tool", "tool_call_id": m.get("tool_call_id") or "", "content": str(m.get("content") or "")})
    return out


def session_msgs_append(db, sid, run_id, msgs, at=None):
    clean = _clean_delta_msgs(msgs)
    if not clean:
        return
    runs = [r for r in session_runs_read(db, sid) if r.get("run") != run_id]
    runs.append({"run": run_id, "at": at or datetime.now().isoformat(timespec="seconds"), "msgs": clean})
    session_runs_write(db, sid, runs)


def session_msgs_drop_runs(db, sid, run_ids):
    ids = {str(x) for x in run_ids or [] if x}
    if not ids:
        return
    runs = [r for r in session_runs_read(db, sid) if str(r.get("run")) not in ids]
    session_runs_write(db, sid, runs)


def session_msgs_read(db, sid) -> list:
    out = []
    for r in session_runs_read(db, sid):
        for m in r.get("msgs") or []:
            if isinstance(m, dict):
                out.append(m)
    return out


def session_stats_add(db, sid, usage: dict):
    ss = sessions_read(db)
    if not ss:
        ss = [ensure_session(db)]
    hit = next((x for x in ss if x.get("id") == sid), ss[-1])
    st = hit.setdefault("stats", {"usd": 0.0, "model_calls": 0, "last_prompt_tokens": 0})
    st["usd"] = round(float(st.get("usd") or 0.0) + float(usage.get("usd") or 0.0), 6)
    st["model_calls"] = int(st.get("model_calls") or 0) + int(usage.get("model_calls") or 0)
    if usage.get("last_prompt_tokens"):
        st["last_prompt_tokens"] = int(usage["last_prompt_tokens"])
    sessions_write(db, ss)


def past_sessions_text(db) -> str:
    """W3 · [PAST SESSIONS] for the system prompt: summaries of earlier sessions (newest first, ≤10, each ≤4k)."""
    cur = current_session(db)
    cur_no = int(cur.get("no") or 1)
    past = [x for x in sessions_read(db)
            if int(x.get("no") or 0) < cur_no and str(x.get("summary") or "").strip()]
    past.sort(key=lambda x: int(x.get("no") or 0), reverse=True)
    past = past[:SESS_PAST_MAX]
    if not past:
        return ""
    lines = ["[PAST SESSIONS] earlier sessions of this save (read-only — for details call Recall(query); never edit them):"]
    for x in past:
        lines.append(f"[เซสชัน {x.get('no')} · {str(x.get('started') or '')[:10]}] {str(x.get('summary') or '').strip()}")
    return "\n".join(lines) + "\n"


def _transcript_for_summary(msgs) -> str:
    parts = []
    for m in msgs:
        role = m.get("role")
        if role == "user":
            parts.append("ผู้ใช้: " + str(m.get("content") or ""))
        elif role == "assistant":
            t = str(m.get("content") or "").strip()
            if t:
                parts.append("ผู้ช่วย: " + t)
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                parts.append("เครื่องมือ: " + str(fn.get("name") or "") + " " + str(fn.get("arguments") or "")[:160])
    return "\n".join(parts)[-SESS_TRANSCRIPT_MAX:]


def summarize_session(db, sid=None, llm=None) -> str:
    """W3 · one model call summarizing a session for the next one (~4,000 chars max). '' when the session has no messages."""
    sid = sid or current_session(db)["id"]
    msgs = session_msgs_read(db, sid)
    if not msgs:
        return ""
    transcript = _transcript_for_summary(msgs)
    prompt = ("Summarize this Wingman authoring session for a future session of the same story save. Keep every concrete "
              "fact: names, numbers, decisions, what was built and confirmed, what is still pending, and the author's "
              "preferences/tone. Write in the author's language (Thai if Thai). Compact plain notes, at most ~2000 "
              "characters.\n\n" + transcript)
    m = [{"role": "system", "content": "You summarize one authoring session for the next session of the same story save."},
         {"role": "user", "content": prompt}]
    call = llm or (lambda messages, tools: real_call(messages, None, deep=False))

    def note(body, why, billed, secs):             # WINGKEEP W1
        spend(db, "summary", count_usage({}, body) if body else None, sess=sid, model=(body or {}).get("model") or "",
              why=why, billed=billed, secs=secs)
    try:
        body = steady(lambda: call(m, None), note)
        txt = (((body or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    except Exception:
        txt = ""
    return str(txt).strip()[:SESS_SUMMARY_MAX]


def start_new_session(db, llm=None, summary=None) -> dict:
    """W3 · summarize the current session, open the next one, add the divider row. Cards/Todo stay untouched."""
    db = Path(db)
    cur0 = ensure_session(db)
    sid_old = cur0.get("id") or "s1"
    summary = summarize_session(db, sid_old, llm=llm) if summary is None else summary
    now = datetime.now().isoformat(timespec="seconds")
    ss = sessions_read(db)                         # re-read: summarize / stats may have touched the file
    cur = next((x for x in ss if x.get("id") == sid_old), None)
    if cur is None:
        cur = dict(cur0)
        ss.append(cur)
    cur["summary"] = summary
    cur["summarized_at"] = now
    no = int(cur.get("no") or 1) + 1
    while any(x.get("id") == f"s{no}" for x in ss):
        no += 1
    new = {"id": f"s{no}", "no": no, "started": now, "summary": "", "summarized_at": None,
           "stats": {"usd": 0.0, "model_calls": 0, "last_prompt_tokens": 0}}
    ss.append(new)
    sessions_write(db, ss)
    _log(db, {"kind": "session", "id": new["id"], "no": no, "at": now, "previous": cur.get("id"),
              "summary": summary[:SESS_SUMMARY_MAX]})
    return {"ok": True, "session": new, "previous": cur.get("id"), "summary": summary, "sessions": ss}


def context_info(db) -> dict:
    """W3 · the context meter: last prompt tokens vs the model window + cumulative session cost."""
    cur = current_session(db)
    stats = cur.get("stats") or {}
    model, window = "", 1_048_576
    try:
        import web.app as A
        from web.engine import context as CTX
        _, sec = A.get_model_info(A.load_cfg())
        model = sec.get("model") or ""
        window = CTX.resolve_window(model)
    except Exception:
        pass
    used = int(stats.get("last_prompt_tokens") or 0)
    pct = round(used / window * 100, 1) if window else 0.0
    ss = sessions_read(db) or [cur]
    return {"ok": True, "window": window, "model": model, "used": used, "pct": pct,
            "cost_usd": round(float(stats.get("usd") or 0.0), 6),
            "warn_at": CTX_WARN, "suggest_at": CTX_SUGGEST,
            "session": {"id": cur.get("id"), "no": cur.get("no"), "started": cur.get("started")},
            "sessions": [{"id": x.get("id"), "no": x.get("no"), "started": x.get("started"),
                          "summary": bool(str(x.get("summary") or "").strip())} for x in ss]}


def history_msgs(db, sid=None) -> list:
    """W3 · the full messages of the current session (text + tool calls + tool results). A save that never ran W3
    (no session messages yet) keeps the old 6-round summary as a fallback."""
    sid = sid or current_session(db)["id"]
    runs = session_runs_read(db, sid)
    if runs:
        events = [(r.get("at") or "", 0, r) for r in runs]
        for row in thread_rows(db):                  # reset notes (kind=reset) stay in the session the agent reads
            if row.get("kind") == "reset" and (row.get("sess") or "s1") == sid:
                events.append((row.get("at") or "", 1, row))
        events.sort(key=lambda x: (x[0], x[1]))
        out = []
        for _, kind, obj in events:
            if kind == 0:
                out.extend(obj.get("msgs") or [])
            else:
                txt = str(obj.get("answer") or obj.get("message") or "").strip()
                if txt:
                    out.append({"role": "user", "content": "[RESET] " + txt})
        return out
    if sid != "s1":                                  # a new session starts clean (its past is the summaries)
        return []
    out = []
    for r in [r for r in thread_rows(db) if r.get("message") and r.get("answer")
              and (r.get("sess") or "s1") == "s1"][-HIST:]:
        n = len(r.get("cards") or [])
        fact = f"[earlier turn — it made {n} card(s)]" if n else "[earlier turn — it made no card]"
        ans = clean_answer(r["answer"])
        ans = ans if len(ans) <= HIST_CHARS else ans[:HIST_CHARS] + " …"
        out += [{"role": "user", "content": fact + "\n" + str(r["message"])}, {"role": "assistant", "content": ans}]
    return out

HIST_CHARS = 1500
_TAG = re.compile(r"^\s*\[(?:that turn|earlier turn)[^\]\n]{0,60}\]\s*", re.I)
_RECEIPT = re.compile(r"\s*— (?:มีการ์ดรอคุณยืนยัน|ลงในเรื่องแล้ว|รายการจากการ์ดจริง|From the real cards|\d+ card\(s\) wait for you"
                      r"|\d+ change\(s\) saved)[\s\S]*$")     # FIX5 · the lists under it go too


def clean_answer(text: str) -> str:
    """Every history tag a model copied to the head of its answer, taken off (W5 live run 2)."""
    t = _RECEIPT.sub("", str(text or ""))       # CC · the app's own count line never goes back to the model
    while True:
        u = _TAG.sub("", t, count=1)
        if u == t:
            return t.strip()
        t = u


_CLAIM = re.compile(r"เสนอ[^\n]{0,12}การ์ด|การ์ด[^\n]{0,40}รอ(?:คุณ)?ยืนยัน|\bproposed\b[^\n]{0,20}\bcards?\b|\bcards?\b[^\n]{0,30}\bto confirm\b", re.I)


def claims_cards(text: str) -> bool:
    """W5 · the answer says cards wait for the author — "ไม่ได้เสนอการ์ด" / "no cards proposed" / "บอกแล้วผมจะเสนอการ์ด"
    is not a claim (live runs 1 + 3)."""
    t = str(text or "")
    for m in _CLAIM.finditer(t):
        before = t[max(0, m.start() - 14):m.start()].lower()
        if not re.search(r"ไม่|ยัง|จะ|เดี๋ยว|\bno\b|\bnot\b|n't|\bwill\b|\bcan\b|\bcould\b|\bwould\b", before):   # "ผมจะเสนอการ์ด" = an offer
            return True
    return False


# ── the model ──────────────────────────────────────────────────────────────────────────────────────────────────
def cosmos_guide_text() -> str:
    """COSMOSVAR A2 · what the author can set in the generated universe (built from the adjust registry)."""
    try:
        from web.v2.cosmos import adjust as ADJ
        ls = ADJ.guide_lines()
    except Exception:
        ls = []
    if not ls:
        return ""
    return ("[COSMOS] The campaign's generated universe (MAPGEN) is adjustable through Make(kind=\"world/cosmos\"): "
            "rules.json fields (pack · n_systems · tech · seed · sliders · params) and `settings` = {variable id: value}. "
            "Unset = baseline. Opening it asks the author first (Ask): pack · tech · how many systems · whether they want a "
            "rough direction for the stars (emphasise/disable star kinds via tables.catalog.patch.<kind>.freq_game, special "
            "systems, seed, params); then the machine fills the rest. Changing rules after play: tell what will move and let "
            "the author confirm the card. Headline variables:\n" + "\n".join(ls) +
            "\n(Any numeric key of the generator tables can also be set by its path, e.g. extra.stellar_gen.<...>, "
            "tables.travel.<...>, extra.surface_kinds.<...>, extra.settle_gen.<...>, extra.dwellings_common.<...>; "
            "ship_profile = stock or a profile id from the pack (transport · warship …); Read(spec:world/cosmos) for the shape.\n"
            "[ADDRESS] When the galaxy is on, every place the author made stands at a REAL spot in it. Look with Read(file=\"galaxy:\") (help), "
            "galaxy:kind=habitable;planet=ocean · galaxy:sys=<i> · galaxy:body=<cs7_p3>;land=<biome> — never invent an index. YOU choose the spot closest to the lore, "
            "keep the author's name, and the lore wins: list what differs from the real body (climate, moons, gravity) in `diff` and in your reply before they confirm. "
            "address = {at: is (the place IS that system/body) · ground (body + a free cell) · orbit (body) · space (open system), sys, body, cell:[c,r], t:<site type town/city/outpost…>, "
            "secret:true for a place the character should not know yet, diff:[…]}. The opening's goes in Make(world/opening).address; every other place as ONE batch: "
            "Make(world/cosmos, {pins:{<place id>:{address}}}) with the public/secret list in your reply for the author to correct. Only the topmost place of a branch gets one (rooms and "
            "districts follow it); a hand-made planet or system is at=is. A new place the lore does not locate: ask where. An existing address moves only when the author asks (move:true). "
            "After the cosmos is opened on a map with places, propose the opening's address next.\nCharacters: npc/gen · world/cast · world/races · npc/population.)\n")


INDEX_NOW = "\n[INDEX NOW] the save changed; this replaces every earlier [INDEX]:\n"


def index_blocks(db, sess_row, hist) -> tuple:
    """WINGCLAUDE2 ข้อ 8 (12-25) · → (the index the system keeps for the whole session, what the new message adds). The index
    stood in the system: one confirmed card changed it and everything after it (the whole talk) was paid for again — 101 of
    278 long jobs, $1.29 of $2.41. Now the first one stays, and a changed one rides the message that first needs it."""
    from . import index as IX
    now = IX.text(db)
    first = sess_row.get("index0")
    if not first or not hist:
        first = now
        ss = sessions_read(db)
        for x in ss:
            if x.get("id") == sess_row.get("id"):
                x["index0"] = now
        sessions_write(db, ss)
    seen = next((m["content"].split(INDEX_NOW, 1)[1] for m in reversed(hist)
                 if m.get("role") == "user" and INDEX_NOW in str(m.get("content"))), first)
    return first, ("" if seen.strip() == now.strip() else INDEX_NOW + now)


def system_text(db, lang="th", index=None) -> str:
    from . import index as IX, orders as OR
    return RULES.format(lang="Thai" if lang == "th" else "English", rounds=MAX_ROUNDS, max=MAX_CALLS,
                        full=FULL_MAX, warn=TURN_WARN, cap=TURN_MAX) + \
        cosmos_guide_text() + kinds_text(bool(_meta(db).get("mature"))) + OR.block(db) + (IX.text(db) if index is None else index) + past_sessions_text(db)


# ── WINGKEEP W1 (12-25) · why a call failed · which failures are worth another try · every call on file ─────────────
STREAM = True                    # WINGLIVE 12-26 · the answer is seen while it is written (False = one piece, as before)
_LIVE = threading.local()        # .job = the runs.Job this thread works for · .emit = where words go while they are written
_FAIL = threading.local()        # why the last real_call on this thread gave None ("" = no reason known → no retry)
SEND_THINK = True                # WINGCLAUDE2 ข้อ 10 (12-25) · the model's own thoughts go back with its messages (DeepSeek
                                 # thinking_mode: with tools, reasoning_content of ALL earlier turns must be passed back)
CAP_USD = 0.10                   # WINGKEEP K2 (เจ้านายเคาะ 12-25) · one job's money before it pauses; "go on" gives it this much again
RETRY_WAIT = {"net": (2, 8, 20), "server": (2, 8, 20), "busy": (2, 8, 20), "timeout": (2,)}   # seconds before each
_sleep = time.sleep              # another try · key / money / bad request: the same call would fail the same way
WHY_TEXT = {"net": ("เน็ตหลุด", "the connection dropped"), "server": ("เซิร์ฟเวอร์ของโมเดลขัดข้อง", "the model's server failed"),
            "busy": ("โมเดลรับคำขอถี่เกินไป", "too many requests"), "timeout": ("โมเดลตอบช้าเกินเวลา", "the model took too long"),
            "key": ("คีย์ผิดหรือยังไม่ได้ตั้ง", "the API key is missing or wrong"), "money": ("เงินในบัญชีโมเดลหมด", "the model account is out of money"),
            "long": ("โมเดลคิดยาวจนเต็มเพดานก่อนได้ตอบ", "the model used its whole limit thinking and gave no answer"),
            "bad": ("โมเดลไม่รับคำขอนี้", "the model refused this request")}


def fail_kind(e) -> tuple:
    """(why, may this call have been charged?) of a requests error."""
    import requests as RQ
    code = getattr(getattr(e, "response", None), "status_code", None)
    if code:
        return ({401: "key", 403: "key", 402: "money", 429: "busy"}.get(code) or ("server" if code >= 500 else "bad")), False
    if isinstance(e, RQ.exceptions.ConnectTimeout):
        return "net", False
    if isinstance(e, RQ.exceptions.Timeout):
        return "timeout", True
    if isinstance(e, (RQ.exceptions.ConnectionError, RQ.exceptions.ChunkedEncodingError)):
        return "net", "NewConnectionError" not in repr(e)      # dropped after it was sent: the model may have worked
    if isinstance(e, ValueError):                               # 200 with a broken body
        return "server", True
    return "", False


def fail_words(why, lang="th") -> str:
    base = "ติดต่อโมเดลไม่ได้" if lang == "th" else "The model did not answer."
    w = WHY_TEXT.get(why)
    return base if not w else (f"{base} เพราะ{w[0]}" if lang == "th" else f"{base} Reason: {w[1]}.")


PAUSE_TEXT = {"user": ("หยุดงานไว้แล้ว การ์ดที่ทำไว้ยังอยู่", "Stopped. The cards made so far are still here."),
              "cap": (f"งานนี้ใช้เงินถึงเพดาน ${CAP_USD:.2f} แล้ว จึงพักไว้ก่อน", f"This job reached its ${CAP_USD:.2f} limit, so it is paused."),
              "closed": ("งานนี้หยุดกลางทางเพราะโปรแกรมปิดไป", "This job stopped half way because the app was closed.")}


def pause_words(why, lang="th") -> str:
    w = PAUSE_TEXT.get(why)
    return (w[0] if lang == "th" else w[1]) if w else fail_words(why, lang)


def thought(msg) -> dict:
    """The thought to keep beside an assistant message · {} when the model gave none."""
    t = (msg or {}).get("reasoning_content")
    return {"reasoning_content": t} if SEND_THINK and isinstance(t, str) and t else {}


def steady_call(call, note=None, stop=None):
    """Generator · yields {"type": "retry", …} before each new try · returns (yield from) the body or None.
    note(body, why, billed, secs) hears every try, so nothing paid goes unwritten."""
    n = 0
    while True:
        _FAIL.why, _FAIL.billed = "", False
        t = time.perf_counter()
        body = call()
        good = isinstance(body, dict)
        why = "" if good else (_FAIL.why or "")
        if note:
            note(body if good else None, why, bool(not good and _FAIL.billed), round(time.perf_counter() - t, 2))
        if good:
            return body
        waits = RETRY_WAIT.get(why, ())
        if n >= len(waits):
            return None
        yield {"type": "retry", "n": n + 1, "of": len(waits), "why": why, "wait": waits[n]}
        if stop is None:
            _sleep(waits[n])
        elif stop.wait(waits[n]):                  # the author pressed stop while it waited
            _FAIL.why = "user"
            return None
        n += 1


def steady(call, note=None):
    """steady_call for a caller with no page to tell."""
    g = steady_call(call, note)
    while True:
        try:
            next(g)
        except StopIteration as e:
            return e.value


def count_usage(usage: dict, body) -> dict:
    """Add one body's tokens and cost to `usage` · → this call's own numbers."""
    u = body.get("usage") or {}
    hit, miss = u.get("prompt_cache_hit_tokens") or 0, u.get("prompt_cache_miss_tokens")
    miss = miss if miss is not None else (u.get("prompt_tokens") or 0)
    one = {"hit": hit, "miss": miss, "out": u.get("completion_tokens") or 0, "usd": cost_of(u, body.get("model") or "")}
    for k, v in one.items():
        usage[k] = (usage.get(k) or 0) + v
    usage["model_calls"] = (usage.get("model_calls") or 0) + 1
    pt = u.get("prompt_tokens") or (hit + miss)          # W3 · context meter basis (the whole prompt this call sent)
    if pt:
        usage["last_prompt_tokens"] = int(pt)
    return one


def spend(db, what, one=None, *, run="", sess="", model="", why="", billed=False, secs=None):
    """One row in spend.jsonl. A failed call that may have been charged has usd null (unknown), never 0."""
    if not Path(db).is_dir():                      # deleted under a running job
        return
    one = one or {"hit": None, "miss": None, "out": None, "usd": None if billed else 0.0}
    try:
        fp = Path(db).joinpath(*SPEND)
        fp.parent.mkdir(parents=True, exist_ok=True)
        with fp.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "what": what, "run": run, "sess": sess,
                                "model": model, **one, **({"why": why or "?"} if one["hit"] is None else {}), "secs": secs},
                               ensure_ascii=False) + "\n")
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("wingman.agent.spend", e)


def read_stream(lines, emit) -> dict:
    """WINGLIVE · a streamed reply put together into the body one whole reply has · emit({"type": "draft", …}) gets the words
    about six times a second. A stream cut before its end raises (steady_call tries again)."""
    import requests as RQ
    from . import orders as OR
    body, msg, calls = {"usage": {}}, {"content": ""}, {}
    end, shown, told, t = None, 0, False, 0.0
    for raw in lines:
        line = raw.decode("utf-8") if isinstance(raw, bytes) else str(raw or "")
        if not line.startswith("data:"):
            continue
        line = line[5:].strip()
        if line == "[DONE]":
            break
        c = json.loads(line)
        if c.get("error"):
            raise ValueError(str(c["error"])[:200])
        body["usage"] = c.get("usage") or body["usage"]
        for k in ("id", "model"):
            if c.get(k):
                body[k] = c[k]
        ch = (c.get("choices") or [{}])[0]
        end = ch.get("finish_reason") or end
        d = ch.get("delta") or {}
        if d.get("reasoning_content"):
            msg["reasoning_content"] = msg.get("reasoning_content", "") + d["reasoning_content"]
        for tc in d.get("tool_calls") or []:
            x = calls.setdefault(tc.get("index") or 0, {"id": "", "type": "function", "function": {"name": "", "arguments": ""}})
            x["id"] = tc.get("id") or x["id"]
            f = tc.get("function") or {}
            x["function"]["name"] += f.get("name") or ""
            x["function"]["arguments"] += f.get("arguments") or ""
        if d.get("content"):
            msg["content"] += d["content"]
            # the first words are held a moment: "OK" and tool markup are not for the author
            if len(msg["content"].strip()) >= 12 and "DSML" not in msg["content"] and time.perf_counter() - t > 0.15:
                see = OR.visible(msg["content"])   # WINGPICK · the offer line is a button, never words
                if len(see) > shown:
                    emit({"type": "draft", "text": see[shown:], "new": not told})
                    shown, told, t = len(see), True, time.perf_counter()
    if end is None:
        raise RQ.exceptions.ChunkedEncodingError("the stream ended before the reply did")
    see = OR.visible(msg["content"])
    if told and len(see) > shown and "DSML" not in msg["content"]:
        emit({"type": "draft", "text": see[shown:], "new": False})
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    body["choices"] = [{"message": {"role": "assistant", **msg}, "finish_reason": end}]
    return body


def real_call(messages, tools, deep=True, temperature=None, choice="auto"):
    """One call on the secondary model (the side real_llm uses), tools native (L1), no response_format (L2).
    WINGCLAUDE W2 (12-16): `deep` = think before answering (default True) — sent explicitly through
    orchestrator.reasoning_fields(model, deep). WINGSEARCH S2: `temperature` overrides TEMPERATURE (the
    researcher helper uses a low value). Returns the body (with "_secs") or None. Never raises.
    WINGKEEP W1 · None leaves the reason in _FAIL (steady_call reads it) · ONE try: the retry lives in steady_call."""
    import web.app as A
    from web.engine import llm as L
    from . import orchestrator as O
    _FAIL.why, _FAIL.billed = "", False
    try:
        _, sec = A.get_model_info(A.load_cfg())
        if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key")).startswith("YOUR_"):
            _FAIL.why = "key"
            return None
        p = {"model": sec.get("model", ""),
             "temperature": TEMPERATURE if temperature is None else float(temperature),
             "messages": messages, "stream": False}
        rf = O.reasoning_fields(sec.get("model", ""), bool(deep))
        if not (deep and rf):                      # thinking off, or a model without the switch: it may refuse the field
            p["messages"] = [{k: v for k, v in m.items() if k != "reasoning_content"} for m in messages]
        p.update(rf)
        if tools:
            p["tools"], p["tool_choice"] = tools, choice
        emit = getattr(_LIVE, "emit", None) if STREAM else None
        if emit:
            p.update(stream=True, stream_options={"include_usage": True})
        p = L._prepare(p)
        t0 = time.perf_counter()
        head = {"Authorization": f"Bearer {sec['api_key']}"}
        if emit:
            with L._SESSION.post(sec["url"], json=p, headers=head, timeout=120, stream=True) as r:
                r.raise_for_status()
                body = read_stream(r.iter_lines(), emit) if "event-stream" in str(r.headers.get("content-type")) else r.json()
        else:
            r = L._SESSION.post(sec["url"], json=p, headers=head, timeout=120)
            r.raise_for_status()
            body = r.json()
        body["_secs"] = round(time.perf_counter() - t0, 2)
        body.setdefault("model", p.get("model"))
        return body
    except Exception as e:
        _FAIL.why, _FAIL.billed = fail_kind(e)
        try:
            from web.engine.storage import _swallow
            _swallow("wingman.agent", e)
        except Exception:
            pass
        return None


def cost_of(usage: dict, model: str) -> float:
    pr = PRICE.get(model) or PRICE["deepseek-v4-flash"]
    hit = usage.get("prompt_cache_hit_tokens")
    miss = usage.get("prompt_cache_miss_tokens")
    if hit is None or miss is None:
        hit, miss = 0, usage.get("prompt_tokens") or 0
    return (hit * pr["hit"] + miss * pr["miss"] + (usage.get("completion_tokens") or 0) * pr["out"]) / 1e6


ASIDE = ("[SIDE QUESTION] While you work the author asks: {q}\nAnswer only this, now, in a few short sentences in {lang}, from what "
         "you already know here. No tools. The job goes on by itself and nothing about it changes: do not promise a change, do not "
         "go on with the work in this reply. If they want something changed, say they can press send to put it into the job. What "
         "you have not seen, say you do not know yet.{at}")


def aside(db, question, lang="th", llm=None):
    """WINGPICK ข้อ 25 (12-26) · a question beside the running job: one call on what the job has read so far. It never joins
    the job or the talk · → the answer · None = no job runs · "" = the model gave nothing (_FAIL has why)."""
    from . import runs as RU
    job = RU.live(db)
    s = RU.load(db, job.run_id()) if job and job.run_id() else None
    if not s:
        return None
    msgs = list(s["msgs"])
    k = max([i for i, m in enumerate(msgs) if m.get("role") == "assistant" and m.get("tool_calls")] or [-1])
    if k >= 0 and len([m for m in msgs[k + 1:] if m.get("role") == "tool"]) < len(msgs[k]["tool_calls"]):
        msgs = msgs[:k]                            # a step half done: up to the one before it
    lp = s.get("loop") or {}
    todo = " · ".join(("[x] " if t.get("done") else "[ ] ") + t.get("text", "") for t in lp.get("todo") or [])
    made = [f"{c.get('file')} › {c.get('key') or '(file)'}" for c in lp.get("cards") or [] if c.get("status") != "noop"]
    at = "\nWhere the job is now: " + f"{s.get('calls') or 0} steps, {len(made)} cards made" + \
        (" (" + " · ".join(made[-40:]) + ")" if made else "") + (f"\nIts task list: {todo}" if todo else "")
    msgs.append({"role": "user", "content": ASIDE.format(q=question, lang="Thai" if lang == "th" else "English", at=at)})
    call = llm or (lambda m, t: real_call(m, t, deep=s.get("deep", True), choice="none"))   # same head and tools as the job's own
    usage, t0 = {}, time.time()                                                             # calls: read from the cache
    body = call(msgs, TOOLS)
    secs = round(time.time() - t0, 1)
    if not isinstance(body, dict):
        spend(db, "aside", run=s["run"], sess=s["sess"], why=getattr(_FAIL, "why", ""), billed=getattr(_FAIL, "billed", False), secs=secs)
        return ""
    spend(db, "aside", count_usage(usage, body), run=s["run"], sess=s["sess"], model=body.get("model") or "", secs=secs)
    session_stats_add(db, s["sess"], {"usd": usage["usd"], "model_calls": 1})
    msg = ((body.get("choices") or [{}])[0].get("message")) or {}
    return _DSML.sub("", clean_answer(msg.get("content") or "")).strip()


def stats_catch_up(db, s: dict):
    """The session total gets what this job spent since it was last told · s["told"] = that."""
    web = (s.get("loop") or {}).get("web_usage") or {}
    now = {k: (s["usage"].get(k) or 0) + (web.get(k) or 0) for k in ("usd", "model_calls")}
    told = s.get("told") or {}
    d = {k: v - (told.get(k) or 0) for k, v in now.items()}
    s["told"] = now
    if d["model_calls"] > 0:
        try:
            session_stats_add(db, s["sess"], {**d, "last_prompt_tokens": s["usage"].get("last_prompt_tokens")})
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.agent.session", e)


def _log(db, row):
    if not Path(db).is_dir():                      # WINGKEEP · deleted under a running job: never write the folder back
        return
    try:
        fp = Path(db).joinpath(*LOG)
        fp.parent.mkdir(parents=True, exist_ok=True)
        with fp.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def claim_order(db, rid):
    """WINGKEEP W2 · the author's press is good for the job it started. An order left on "go" by a job that is gone goes
    back to being talked about (live 12-25: a question about magic was answered with 96 cards)."""
    b = brief_open(db)
    if not b or b["status"] != "go":
        return
    try:
        late = (datetime.now() - datetime.fromisoformat(b["go_at"])).total_seconds() > 120
    except Exception:
        late = False
    if b.get("job") or late:
        b["status"] = "talk"
        b.pop("job", None)
    else:
        b["job"] = rid
    brief_write(db, b)


def run(db, room="", message="", *, who=None, lang="th", llm=None, deep=True, snap=None, stop=None):
    """One author message → the loop. Yields events; the last is {"type": "done", …}.
    deep=True (default, WINGCLAUDE W2) lets the model think before answering; False = thinking off.
    WINGKEEP W2–W3 · snap = an unfinished job's file (runs.py): go on where it stopped · stop = threading.Event, looked at
    between steps. A job that cannot go on ends with done{ok: False, paused: why} and keeps its file."""
    from . import runs as RU
    rid = snap["run"] if snap else "wa_" + secrets.token_hex(4)
    if snap:
        room, message, who, lang, deep = snap["room"], snap["message"], snap["who"], snap["lang"], snap["deep"]
    else:
        RU.settle(db)
    RU.active.add(rid)
    try:
        yield from _run(Path(db), rid, room, message, who, lang, llm, deep, snap, stop)
    finally:
        RU.active.discard(rid)


def auto_compact(db, llm=None) -> bool:
    """WINGCLAUDE2 ข้อ 29 (12-25) · the talk nearly fills the model's window: it is summarised into a new session before the next
    message, with the last two rounds word for word. Cards, tasks, the order and the standing orders are files: untouched.
    No summary (the model is down) = nothing changes."""
    from web.engine.context import UNKNOWN_TOKENS
    now = context_info(db)
    if now["pct"] < CTX_SUGGEST * 100 or now["window"] <= UNKNOWN_TOKENS:     # a model the table does not know: its size is a
        return False                                                          # guess, and a guess must not cut the talk
    old = current_session(db)["id"]
    summary = summarize_session(db, old, llm=llm)
    if not summary:
        return False
    last = [r for r in thread_rows(db) if r.get("kind") == "agent" and (r.get("sess") or "s1") == old and r.get("answer")][-2:]
    sid = start_new_session(db, summary=summary)["session"]["id"]
    for r in last:
        session_msgs_append(db, sid, r["run"], [{"role": "user", "content": "[earlier turn]\n" + str(r.get("message") or "")},
                                                {"role": "assistant", "content": str(r["answer"])}], at=r.get("at"))
    return True


def _begin(db, rid, room, message, who, lang) -> tuple:
    """A new message: the loop and the first messages → (loop, msgs, start_idx, sid, state_before)."""
    from . import runs as RU, orders as OR
    st0 = state_now(db)                            # R4 · what a rewind of this run puts back
    sess_row = ensure_session(db)                  # W3 · the session this run belongs to
    sid = sess_row.get("id") or "s1"
    try:                                           # STALECARD 12-19 · cards already landed leave the list before the turn
        from . import cards as _C
        _C.sweep(db)
    except Exception as e:
        from web.engine.storage import _swallow
        _swallow("wingman.sweep", e)
    claim_order(db, rid)
    loop = Loop(db, room, run=rid, lang=lang, who=who, message=message)
    ob = ob_read(db)
    head = ""
    if ob.get("ask"):                              # W3 · this message answers the question the last turn asked
        a = ob["ask"]
        leave = message.strip() in (LEAVE["th"], LEAVE["en"])     # FIX5 · only the "ปล่อยไว้" button, no word guessing
        if leave and a.get("slot") and a["slot"] not in ob["skipped"]:
            ob["skipped"].append(a["slot"])
        qs = a.get("questions")
        if not isinstance(qs, list) or not qs:     # old shape {q, options} from before WINGTALK
            qs = [{"q": a.get("q") or "", "options": [{"label": str(x)} for x in (a.get("options") or [])]}]
        said = " · ".join(
            str(x.get("q") or "") + ((" (" + " | ".join(
                [str(o.get("label") if isinstance(o, dict) else o) for o in (x.get("options") or [])]) + ")")
                if x.get("options") else "")
            for x in qs if isinstance(x, dict))
        head = f"[ANSWER TO YOUR QUESTION] {said}" + \
            (f" → the author left {a.get('slot')} — skipped for good" if leave and a.get("slot") else "")
        if str(a.get("purpose") or "") == "web":     # WINGSEARCH S2 · exact label match from the consent popup
            opts = (qs[0].get("options") or []) if isinstance(qs[0], dict) else []
            labels = [str((o.get("label") if isinstance(o, dict) else o) or "").strip() for o in opts]
            ms = str(message or "").strip()
            consent = True if len(labels) >= 2 and ms == labels[0] else (
                False if len(labels) >= 2 and ms == labels[1] else None)
            loop.web_consent = consent
            head += (" → WEB CONSENT: granted" if consent is True else
                     " → WEB CONSENT: denied" if consent is False else
                     " → WEB CONSENT: unclear (ask again if you still need the web)")
        head += "\n"
        ob["ask"] = None
    block = ""                                     # WINGCLAUDE W5 · onboarding questions are no longer forced
    loop.onboarding = False
    ob_write(db, ob) if (Path(db).joinpath(*ONBOARD).exists() or head) else None
    open_t = [t["text"] for t in todo_read(db) if not t.get("done")]
    style = ob_read(db).get("style") or ""
    user = head + f"[ROOM] {room}" + (f" · selected person: {who}" if who else "") + \
        (f"\n[BUILD STYLE] {style}" if style else "") + f"\n[MESSAGE] {message}" + \
        (f"\n{block}" if block else "") + \
        (("\n" + brief_text(brief_open(db))) if brief_open(db) else "") + \
        (("\n" + shelf_text(db)) if shelf_read(db) else "") + \
        (("\n" + OR.refused_text(db)) if OR.refused_text(db) else "") + \
        (("\n[OPEN TASKS] from earlier turns — background only: work on them only when the author asks you to go on "
          "with them; otherwise just answer (update with Todo if the author drops them): " + " · ".join(open_t[:10])) if open_t else "")
    from . import stcard as ST                     # STCARD 12-31 · the attached card and its order · later turns can open it again
    if loop.imp:
        user += "\n" + ST.frame(db, loop.imp, lang)
    elif ST.shelf_line(db):
        user += "\n" + ST.shelf_line(db)
    from web.v2.canon import source as CSRC        # FANFIC2 FF1 · "" on an oc save
    if CSRC.agent_line(db):
        user += "\n" + CSRC.agent_line(db)
    try:                                           # W3 · Q15 · the waiting cards are carried into a new session too
        from . import cards as CARDS_
        wait = [c for c in CARDS_.pending(db) if c.get("skill") == "agent"]
        if wait:
            user += ("\n[PENDING CARDS] " + str(len(wait)) + " card(s) still wait for the author's confirm: "
                     + " · ".join(f"{c['file']} › {c['key'] or '(file)'}" for c in wait[:8])
                     + (" …" if len(wait) > 8 else "") + " (Diff lists them)")
    except Exception:
        pass
    try:                                           # W4 · a save left broken by the last confirm is seen on the next turn
        from . import health as HE
        br = HE.broken_read(db)
        if isinstance(br, dict) and br.get("errors"):
            user += ("\n[SAVE BROKEN] The last confirmed change broke the save — the game cannot load/start. Fix it "
                     "with tools now (this clears when the save loads again):\n- " + "\n- ".join(str(e) for e in br["errors"][:8]))
    except Exception:
        pass
    held = RU.settle(db)
    if held:
        user += ("\n[PAUSED JOB] An earlier job stopped half way: \"" + str(held[-1].get("message") or "")[:200] + "\". The author "
                 "has a button to go on with it. Do not go on with it or redo its work here: answer this message only.")
    hist = history_msgs(db, sid)
    first, changed = index_blocks(db, sess_row, hist)
    msgs = [{"role": "system", "content": system_text(db, lang, first)}] + hist + [{"role": "user", "content": user + changed}]
    start_idx = len(msgs) - 1                      # W3 · the delta this run adds to the session file starts at the user message
    return loop, msgs, start_idx, sid, st0


def _run(db, rid, room, message, who, lang, llm, deep, snap, stop):
    from . import runs as RU, review as RV, orders as OR
    if not flag_ok(db):
        yield {"type": "error", "error": "not_agent_save"}
        return
    fake = llm is not None
    if llm is None:
        llm = lambda messages, tools: real_call(messages, tools, deep=deep)
    pre, replay, note_back = [], None, False
    job = getattr(_LIVE, "job", None)
    if snap is None:
        if auto_compact(db, (lambda m, t: llm(m, t)) if fake else None):
            pre.append({"type": "tool", "name": "check", "args": {}, "result": "the talk was long: summarised into a new session"})
        loop, msgs, start_idx, sid, st0 = _begin(db, rid, room, message, who, lang)
        s = {"schema": 1, "run": rid, "at": datetime.now().isoformat(timespec="seconds"), "room": room, "message": message,
             "who": who, "lang": lang, "deep": deep, "sess": sid, "state_before": st0, "start_idx": start_idx, "settled": [],
             "calls": 0, "checked": 0, "rnd": 0, "secs": 0, "told": {}}
        usage, steps, trace = {"hit": 0, "miss": 0, "out": 0, "usd": 0.0, "model_calls": 0}, [], []
    else:
        s = snap
        msgs, start_idx, sid, st0 = s["msgs"], s["start_idx"], s["sess"], s["state_before"]
        usage, steps, trace = s["usage"], s["steps"], s["trace"]
        b = s.pop("brief", None)                   # its order comes back · one being talked about meanwhile goes on the shelf
        if b:
            cur = brief_open(db)
            if cur and cur.get("id") != b.get("id"):
                brief_park(db, cur)
            brief_write(db, b)
        loop = Loop(db, room, run=rid, lang=lang, who=who, message=message)
        s["settled"] = list(dict.fromkeys(s["settled"] + loop.restore(s["loop"])))
        note_back = True
        if s["phase"] == "tools":                  # the model's answer is paid for: do what it still asked, do not ask again
            k = max(i for i, m in enumerate(msgs) if m.get("role") == "assistant")
            left = msgs[k]["tool_calls"][len(msgs) - k - 1:]
            if s.get("doing") and left:            # died inside this tool: its cards may already be there
                from . import cards as CARDS
                known = {c["id"] for c in loop.cards} | set(s["settled"])
                made = [c for c in CARDS.pending(db) if c.get("run") == rid and c["id"] not in known]
                if made:
                    loop.cards += made
                    loop.writes += [{"file": c["file"], "key": c["key"], "value": c.get("after"), "address": c.get("address")} for c in made]
                    res = f"proposed {len(made)} card(s): " + ", ".join(f"{c['id']} {c['file']} › {c['key'] or '(file)'}" for c in made[:8])
                    name = (left[0].get("function") or {}).get("name")
                    s["calls"] += 1
                    steps.append({"tool": name, "args": {}, "result": res[:300]})
                    msgs.append({"role": "tool", "tool_call_id": left[0].get("id") or "", "content": res})
                    pre.append({"type": "tool", "name": name, "args": {}, "result": res[:600]})
                    left = left[1:]
            replay = (msgs[k], left)
    cap_from = usage["usd"] + float(loop.web_usage.get("usd") or 0.0)
    pause = None

    def save(phase, doing="", status="running", why=""):
        s.update(phase=phase, doing=doing, status=status, why=why, msgs=msgs, usage=usage, steps=steps, trace=trace, loop=loop.state(),
                 secs=round(secs0 + time.time() - t0, 1))
        RU.save(db, s)

    def stopped():
        return stop is not None and stop.is_set()

    def note(body, why, billed, secs):             # WINGKEEP W1 · on file the moment it lands: a dead page loses nothing
        if body is None:
            if billed:
                usage["unknown"] = usage.get("unknown", 0) + 1
            spend(db, "turn", run=rid, sess=sid, why=why, billed=billed, secs=secs)
        else:
            spend(db, "turn", count_usage(usage, body), run=rid, sess=sid, model=body.get("model") or "", secs=secs)

    def ask_model(tools, to=None):                 # generator: the retry events reach the page through ev()
        def call():
            _LIVE.emit = job.put if job and to is None else None     # what a checker writes is not for the author
            try:
                return llm(to or msgs, tools)
            finally:
                _LIVE.emit = None
        size = usage.get("last_prompt_tokens")
        g = steady_call(call, note, stop)
        while True:
            try:
                e = next(g)
            except StopIteration as end:
                if to is not None and size:        # WINGFINAL 12-26 · a reader's own short prompt is not the talk's size (live:
                    usage["last_prompt_tokens"] = size     # 2,050 after a 40,000 talk — auto_compact would never have come)
                return end.value
            yield ev(e)

    def hear():
        """WINGLIVE ข้อ 24 · what the author typed meanwhile joins the job · → how many."""
        got = job.take() if job else []
        for x in got:
            msgs.append({"role": "user", "content": "[THE AUTHOR, WHILE YOU WORK] " + x["text"] + "\n(Part of this job from now "
                         "on. Where it changes what is already made, change that too.)"})
            loop.message = (loop.message + "\n" + x["text"]).strip()
            loop.reviews = 0
            yield ev({"type": "said", "id": x["id"], "text": x["text"]})
        return len(got)

    def ev(e):                                     # W4 · every event the page saw, for the thread row (replay)
        trace.append(e)
        return e

    t0, secs0 = time.time(), s["secs"]
    if snap is None:
        yield ev({"type": "start", "run": rid, "kind": "agent"})
    for e in pre:
        yield ev(e)
    answer, ok, last_msg = "", True, {}
    calls, checked, blanks = s["calls"], s["checked"], 0
    for rnd in range(s["rnd"], MAX_ROUNDS + 1):              # ≤ MAX_ROUNDS rounds with tools + the forced last one
        last = rnd >= MAX_ROUNDS or calls >= MAX_CALLS
        s["rnd"] = rnd
        if replay is None:
            if note_back:
                note_back = False
                msgs.append({"role": "user", "content": "[CHECK] This job was paused and now goes on. Meanwhile the author may have "
                             "confirmed or rejected cards, edited the save or played. Read what you are about to change again; "
                             "do not redo what is done."})
            if not last:
                yield from hear()
            s["calls"], s["checked"] = calls, checked
            save("model")
            if stopped():
                pause = "user"
            elif usage["usd"] + float(loop.web_usage.get("usd") or 0.0) - cap_from >= CAP_USD:
                pause = "cap"
            if pause:
                break
        if last and replay is None:
            msgs.append({"role": "user", "content": "[LIMIT] No more tool calls this turn. Answer the author now per "
                         "[ANSWER]: say plainly what is done and what is NOT done yet (keep it in Todo), never describe "
                         "unmade work as if it were made."})
            msgs_n = len(msgs) - 1
        else:
            msgs_n = len(msgs)
        if replay is not None:
            (msg, tcs), replay, again = replay, None, True
        else:
            again = False
            body = yield from ask_model(None if last else TOOLS)
            if not (db / "Meta.json").is_file():       # deleted while the model was thinking: nothing more is written
                raise RU.Gone(str(db))
            if not isinstance(body, dict):
                del msgs[msgs_n:]                  # the [LIMIT] line is said again when the job goes on
                pause = _FAIL.why or "down"
                break
            msg = ((body.get("choices") or [{}])[0].get("message")) or {}
            tcs = [] if last else [t for t in (msg.get("tool_calls") or []) if isinstance(t, dict)]
        blanks = 0 if tcs else blanks
        if not tcs and not again:
            last_msg = msg
            if not str(msg.get("content") or "").strip() and body["choices"][0].get("finish_reason") == "length":
                if loop.imp and not last and blanks < 2:       # STCARD 12-31 · a big card (live: twice in one job) goes on by itself
                    blanks += 1
                    msgs.append({"role": "user", "content": "[CHECK] You used the whole limit thinking and sent nothing. Think briefly "
                                 "and act now: make ONE missing thing with a tool call (one person or one place), then the next in the "
                                 "following step. What is already made stays."})
                    yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: thought to the limit without acting — going on in smaller steps"})
                    continue
                pause = "long"                     # live 12-25 (2 of 11): 12,288 tokens of thought, a blank reply, called a success
                break
            answer = clean_answer(msg.get("content") or "")
            if not last and job and job.inbox:     # they typed while it wrote its last words: not the end yet
                msgs.append({"role": "assistant", "content": answer, **thought(msg)})
                yield from hear()
                continue
            # WINGREVIEW · "my answer stands": the one written before the check goes out (no check sent = a plain "ok" is the answer)
            was_checked = any(m.get("role") == "user" and str(m.get("content") or "").startswith("[CHECK]") for m in msgs[start_idx:])
            if was_checked:                        # WINGFINAL 12-26 · "OK" and then the whole answer again: the OK was for the check
                answer = RV.OK_HEAD.sub("", answer, count=1)
            if RV.OK.match(answer) and was_checked:
                kept = RV.kept_answer(msgs, start_idx)
                if kept:
                    answer, last_msg = kept["content"], kept
                    break
                if checked < VERIFY_MAX and not last:      # it worked since: that answer is old
                    checked += 1
                    msgs.append({"role": "assistant", "content": answer, **thought(msg)})
                    msgs.append({"role": "user", "content": "[CHECK] The work changed since your answer. Write the whole answer for "
                                 "the author now, as if for the first time."})
                    continue
            probs = [] if (last or checked >= VERIFY_MAX) else verify(loop, OR.split_keep(answer)[0])
            if probs:                              # CC · the turn's "tests" failed: fix, then answer again (≤ VERIFY_MAX)
                checked += 1
                msgs.append({"role": "assistant", "content": answer, **thought(msg)})
                msgs.append({"role": "user", "content": "[CHECK] Before this answer reaches the author, the save check "
                             "found: " + " · ".join(probs) + " — fix them with tools now, then answer again (or say "
                             "plainly what you could not do). The author never saw this answer: write the new one whole, as if "
                             "for the first time — no apology, no word about this check."})
                yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: " + " · ".join(probs)[:500]})
                continue
            if not last and RV.due(loop):          # WINGREVIEW · the work against the request, before the author reads "done"
                order = brief_read(db) if loop.go else None     # the model may have closed it already
                found = None
                if RV.big(loop) and not loop.reviews:
                    save("model", doing="review")
                    yield ev({"type": "tool", "name": "check", "args": {}, "result": "reading the work against the request"})
                    rb = yield from ask_model(None, RV.reader_msgs(loop, order))
                    found = RV.reader_problems(rb)
                loop.reviews, loop.reviewed_n = loop.reviews + 1, len(RV.made(loop))
                if RV.big(loop) and loop.reviews == 1:
                    if found == []:
                        break
                msgs.append({"role": "assistant", "content": answer, **thought(msg)})
                msgs.append({"role": "user", "content": RV.reader_text(found) if found else RV.self_text(loop, order)})
                yield ev({"type": "tool", "name": "check", "args": {}, "result": ("found: " + " · ".join(found))[:600] if found
                          else "checking the work against the request"})
                continue
            answer = _DSML.sub("", answer).strip() or answer
            if loop.asked and not str(answer).strip():      # WINGTALK T1 · never send a blank reply with an Ask
                answer = ask_fallback(loop.asked)
            break
        if not again:
            msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs, **thought(msg)})
        for tc in tcs:
            s["calls"], s["checked"] = calls, checked
            if stopped():                          # what the model asked for is kept: going on does it without a new call
                pause = "user"
                break
            save("tools", doing=tc.get("id") or "?")
            fn = tc.get("function") or {}
            name = fn.get("name")
            try:
                args = json.loads(fn.get("arguments") or "{}")
                args = args if isinstance(args, dict) else {}
                bad = None
            except Exception:
                args, bad = {}, "error: arguments are not JSON — send them again as a JSON object"
            calls += 1
            if calls > MAX_CALLS:
                res = "error: tool limit reached — answer the author now"
            else:
                web0 = dict(loop.web_usage)
                res = bad or loop.call(name, args)
                if name in ("Read", "Grep", "Recall", "WebResearch"):
                    loop.read_foreign += "".join(sorted(set("".join(foreign_in(res, loop.read_foreign, latin=True)))))
                if loop.web_usage.get("model_calls", 0) > web0.get("model_calls", 0):
                    spend(db, "web", {k: loop.web_usage[k] - web0[k] for k in ("hit", "miss", "out", "usd")}, run=rid, sess=sid)
            steps.append({"tool": name, "args": args, "result": res[:300]})
            yield ev({"type": "tool", "name": name, "args": args, "result": res[:600]})
            msgs.append({"role": "tool", "tool_call_id": tc.get("id") or "", "content": res})
        if pause:
            break
        s["calls"] = calls
        save("tools")
        if loop.read_streak >= READ_STREAK_STOP or loop.stuck:   # CC2 · reading without end · CC3 · stuck on a failing call
            msgs.append({"role": "user", "content": "[CHECK] You have read for a long time without writing anything. "
                         "Stop reading. Answer the author now from what you found; if a build was ordered, say plainly that it is "
                         "not done yet and what is left."})
            yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: read too long without building — answering now"})
            loop.read_streak = -10 ** 6
            body = yield from ask_model(None)
            if not isinstance(body, dict):
                pause = _FAIL.why or "down"
            else:
                last_msg = ((body.get("choices") or [{}])[0].get("message")) or {}
                answer = clean_answer(last_msg.get("content") or "")
            break
        if loop.read_streak >= READ_STREAK_WARN and not loop.streak_warned:
            loop.streak_warned = True
            msgs.append({"role": "user", "content": f"[CHECK] {loop.read_streak} reads in a row and nothing written. "
                         "Do you have enough? The author ordered a build → build now with Make (several in one round). They asked a "
                         "question → answer it now. Something blocks you → tell them."})
            yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: many reads — build now or answer now"})
        if loop.asked:                             # WINGTALK T1 · Ask ends the turn — the reply is the model's own words
            txt = clean_answer(msg.get("content") or "")
            ap = ask_answer_problem(loop, txt)
            if not ap:
                answer = txt
                break
            if loop.ask_retries >= VERIFY_MAX:
                answer = txt or ask_fallback(loop.asked)
                break
            loop.ask_retries += 1                 # the popup is only the question: [CHECK] asks for a real reply
            msgs.append({"role": "user", "content": "[CHECK] " + ap + " — the question is already asked; write your "
                         "reply in your own words now and stop (no more tool calls)."})
            yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: " + ap[:400]})
            continue
    if pause:                                      # WINGKEEP W2 · not an end: the job waits for "go on" or "drop"
        s["calls"], s["checked"] = calls, checked
        k = max([i for i, m in enumerate(msgs) if m.get("role") == "assistant" and m.get("tool_calls")] or [-1])
        owed = k >= 0 and len([m for m in msgs[k + 1:] if m.get("role") == "tool"]) < len(msgs[k]["tool_calls"])
        s["tags"] = tags_of(db, [c for c in loop.cards if c["status"] != "noop"], room, who, message)
        save("tools" if owed else "model", status="paused", why=pause)
        stats_catch_up(db, s)
        RU.save(db, s)
        RU.hold_order(db, s)
        loop.close()
        wait = [c for c in loop.cards if c["status"] != "noop"]
        for c in wait:
            c["tag"] = tag_of(c["file"])
        if wait:
            yield {"type": "cards", "cards": wait}
        yield {"type": "answer", "text": pause_words(pause, lang)}
        yield {"type": "done", "run": rid, "ok": False, "paused": pause, "calls": calls, "cards": RU.card_ids(db, s),
               "usage": {**usage, "usd": round(usage["usd"], 6)}, "tags": s["tags"], "ms": int(s["secs"] * 1000),
               "summary": {"skills": calls, "cards": len(wait), "pending": len(wait), "conflicts": 0}}
        return
    bad = loop.unplayable()                        # SAVEGUARD S3 · what the model could not mend never reaches the author
    if bad:
        from . import cards as CARDS
        CARDS.drop(db, list(bad))
        gone = [c for c in loop.cards if c["id"] in bad]
        loop.cards = [c for c in loop.cards if c["id"] not in bad]
        loop.dirty()
        what = ", ".join(dict.fromkeys(f"{c['file']} › {c['key'] or 'ทั้งไฟล์'}" for c in gone[:4]))
        answer = (str(answer or "").rstrip() + "\n\n" + (f"ลงไม่ได้ {len(gone)} การ์ด เพราะซ้อมเล่นแล้วเกมหยุด: {what}" if lang == "th"
                  else f"Left out {len(gone)} card(s) that would stop the game: {what}")).strip()
    answer, keep = OR.split_keep(answer)           # WINGPICK ข้อ 13 · "remember this?" goes under the answer as a button
    if keep and not answer:
        answer = "รับทราบครับ" if lang == "th" else "Noted."
    cards = [c for c in loop.cards if c["status"] != "noop"]
    b = brief_open(db)                             # FIX5 · every author message while the order is talked about is
    if b and b["status"] in ("talk", "confirm"):   # kept word for word (live: the model said "จดไว้ครบ" and kept none)
        said = list(b.get("said") or [])
        if b.get("run") == rid and not said:       # opened this turn: the message that started the talk counts too
            prev = [r for r in thread_rows(db) if r.get("kind") == "agent"][-1:]
            said += [str(prev[0].get("message") or "")] if prev else []
        said += [str(message or "")]
        b["said"] = [x[:600] for x in said if x.strip()][-20:]
        brief_write(db, b)
    if loop.go:                                    # FIX5 · the press is good for this one turn — the cards wait
        b = brief_open(db)                         # for the author's confirm like every card
        if b and b["status"] == "go":
            b["status"] = "done"
            brief_write(db, b)
    loop.close()
    tags = tags_of(db, cards, room, who, message)
    for c in cards:
        c["tag"] = tag_of(c["file"])
    if cards:
        yield ev({"type": "cards", "cards": cards})
    yield ev({"type": "answer", "text": answer})
    if ok and answer and not loop.asked and (bt := built_event(loop, lang)):
        yield ev(bt)                               # FB6 · under the answer as buttons, never inside its text
    if ok and OR.new_offer(db, keep) and not foreign_in(keep):     # a stray foreign letter would be followed for ever
        yield ev({"type": "keep", "text": keep})
    if ok and loop.refs:                           # WINGSEARCH S2 · real fetched sources → links under the reply
        yield ev({"type": "refs", "sources": loop.refs[:4]})
    if loop.asked:                                 # WINGTALK T1 · one question event → popup on the page
        yield ev({"type": "ask", "questions": loop.asked.get("questions") or [],
                  "slot": loop.asked.get("slot") or "",
                  **({"purpose": loop.asked["purpose"]} if loop.asked.get("purpose") else {})})
    if loop.wizard:                                # WIZARD · the page opens the questionnaire the model asked for
        yield ev({"type": "wizard", **loop.wizard})
    s["usage"], s["loop"] = usage, {"web_usage": loop.web_usage}
    stats_catch_up(db, s)
    if loop.web_usage.get("model_calls"):          # WINGSEARCH S2 · researcher usage counts in the turn's cost
        for k in ("hit", "miss", "out"):
            usage[k] = int(usage.get(k) or 0) + int(loop.web_usage.get(k) or 0)
        usage["usd"] = float(usage.get("usd") or 0.0) + float(loop.web_usage.get("usd") or 0.0)
        usage["model_calls"] = int(usage.get("model_calls") or 0) + int(loop.web_usage.get("model_calls") or 0)
    usage["usd"] = round(usage["usd"], 6)
    if ok and answer:                              # W3 · the full turn (text + tool calls + results) is what the next turn sees
        try:
            delta = list(msgs[start_idx:])
            last_a = next((m for m in reversed(delta) if m.get("role") == "assistant"), None)
            if not (loop.asked and last_a and OR.split_keep(last_a.get("content"))[0].strip() == answer.strip()):
                delta.append({"role": "assistant", "content": answer, **thought(last_msg)})   # Ask's reply already sits in its tool-call msg
            session_msgs_append(db, sid, rid, delta)
        except Exception as e:
            from web.engine.storage import _swallow
            _swallow("wingman.agent.session", e)
    secs = round(secs0 + time.time() - t0, 1)
    done = {"type": "done", "run": rid, "ok": ok, "calls": calls, "cards": s["settled"] + [c["id"] for c in cards], "usage": usage,
            "tags": tags, "ms": int(secs * 1000),
            "summary": {"skills": calls, "cards": len(cards), "pending": len(cards), "conflicts": 0}}
    trace.append(done)
    row = {"at": datetime.now().isoformat(timespec="seconds"), "run": rid, "room": room, "who": who, "message": message,
           "answer": answer, "ok": ok, "calls": calls, "onboard": loop.onboarding, "asked": loop.asked, "sess": sid,
           **({"size_warned": True} if loop.size_warned else {}),
           "steps": steps, "cards": s["settled"] + [c["id"] for c in cards], "tags": tags, "kind": "agent",
           "summary": done["summary"], "trace": trace, "usage": usage, "secs": secs, "state_before": st0}
    _log(db, row)
    RU.delete(db, rid)                              # the row holds it now
    yield done
