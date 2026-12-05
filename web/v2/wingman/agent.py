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
import time
from datetime import datetime
from pathlib import Path

MAX_ROUNDS = 40                  # CC (12-03 · เจ้านาย "รอบการทำงานทำไมต้องจำกัด"): work until done — the caps are a
MAX_CALLS = 240                  # money/runaway guard only (W2c had 8/32: big asks stopped half way, "ทำต่อ" ×3)
VERIFY_MAX = 3                   # CC · fix-and-answer-again rounds after a failed check
SAME_CALL_MAX = 3
FILE_READ_MAX = 3                # CC2 · one file read a 4th time in a turn (any key) = "you have it" (live: 238 reads)
READ_STREAK_WARN = 30            # CC2 · reads in a row with nothing built → [CHECK] build now
READ_STREAK_STOP = 60            # … → the turn is made to answer
# FIX5 12-04 · just_asks/_ACT (guessing a question from words) removed — the model reads the intent; the tool
# gate is the work order + the author's confirm (เจ้านาย: "นายใส่จับคำหรอ … ไอนี่อาจเป็นต้นเหตุ")
READ_MAX = 4000
READ_MAX_MANY = 8000             # W2b · Read of several files: the total, split between them
READ_FILES = 12
GREP_MAX = 30
GLOB_MAX = 120
LOG = ("_Durable", "wingman", "thread.jsonl")       # W4 · was agent.jsonl (still read: thread_rows)
OLD_LOG = ("_Durable", "wingman", "agent.jsonl")
HIST = 6                         # W4 · G8 raw rounds kept between the system and the new message
PAGE = 100
SPEC_DIR = Path(__file__).resolve().parents[1] / "data" / "core" / "card_spec"
SPECS = ("world/overview", "world/opening", "world/lore", "pc/identity", "pc/looks", "npc/identity", "npc/background")
ONBOARD = ("_Durable", "wingman", "onboard.json")
DETAILS = ("minimal", "normal", "rich")
ASK_MAX = 2                      # asks per onboarding round (§3.1 · G3)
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
    ("Read", "Read files of the save (several at once: comma-separated), or one key inside one file (dot path). "
             "Returns the real values on disk.",
     _p("", file=_s("path(s) from the save root, e.g. Actors/rena/identity.json or Schedule/active/a.json, Schedule/active/b.json"),
        key=_s("dot path inside the JSON (one file only), e.g. faces.normal — empty = the whole file", True))),
    ("Glob", "List files of the save matching a glob pattern.",
     _p("", pattern=_s("e.g. World/places/*/place.json or Actors/*/identity.json"))),
    ("Grep", "Find text in keys or values across the save's JSON files. Returns file : key : snippet lines.",
     _p("", pattern=_s("plain text or a regex, case-insensitive"),
        scope=_s("a path prefix to search under, e.g. Actors/rena or World/places — empty = everything", True))),
    ("Set", "Propose ONE value at file/key. Nothing is written: it becomes a card the author confirms. A key in a file "
            "that does not exist yet creates the file. Refused (with the reason) only when it would break the save.",
     _p("", file=_s("path from the save root"), key=_s("dot path; empty = the whole file (value must be an object)"),
        value=_s("the new value as JSON text, e.g. \"ผมสีดำ\" or {\"a\":1} or [1,2] or 3"))),
    ("Remove", "Propose removing a key / a whole file, OR a whole thing with everything tied to it (thing=kind:id, "
               "kinds place actor faction lore secret arc beat). Becomes a card the author confirms.",
     _p("", file=_s("path from the save root (not with thing)", True), key=_s("dot path; empty = the whole file", True),
        thing=_s("kind:id, e.g. place:star_eagle — removes it and cleans every pointer at it", True))),
    ("Check", "The save's completeness map: what is filled, what is missing (red = the game cannot start, yellow = thin).",
     _p("")),
    ("Sim", "Play a condition for real: when a mark / unlock at file/key comes on and when it never does.",
     _p("", who=_s("the person id the condition belongs to"), file=_s("e.g. Actors/rena/special_marks.json"),
        key=_s("dot path to the entry holding `when`, e.g. marks.m1"))),
    ("Diff", "What the author confirmed lately (the author log) and the cards still waiting.", _p("")),
    ("Make", "Build or change one KIND of thing through the game's own builder (see [KINDS]) — the builder checks the "
             "shape, fills derived values (ids, parents, road lengths…) and turns it into cards the author confirms. "
             "PREFER this over raw Set for anything listed in [KINDS]. Read(\"spec:<kind>\") first to see the data shape.",
     _p("", kind=_s("e.g. world/map · world/faction · pc/skills · npc/looks · plot/arcline"),
        data=_s("the data as JSON text, in the shape spec:<kind> gives"),
        who=_s("the person id for pc/* and npc/* kinds (pc for the player character); empty for a NEW person with npc/identity", True))),
    ("Todo", "Your task list for this request (and promises kept across turns). Send the WHOLE list each time, one "
             "line per task: \"[ ] task\" open · \"[x] task\" done. Use it for any request with several parts.",
     _p("", items=_s("lines like [ ] make the realm layer\n[x] read the draft"))),
    ("Brief", "The WORK ORDER (R3 · FB6): your notes of the talk before building something new — the author does NOT "
              "see it while you talk. Open it when the author wants a new thing (what + kind), add each question you ask "
              "(questions) and record each answer they give (answers). It sits folded on the author's screen. When you think it is "
              "enough, ASK in chat whether to build; when the author says build, write confirm=yes + summary and build in the "
              "same turn. Nothing new is built before that.",
     _p("", what=_s("the request in one line, e.g. สร้างตัวละครชื่อมิระ — opens a new order when none is open", True),
        kind=_s("person · player · place · world · faction · plot · other", True),
        topic=_s("step-by-step world building: the ONE side this order is about (e.g. เผ่าพันธุ์ · การเมือง · เศรษฐกิจ · "
                 "ทหาร · ศาสนา · ประวัติศาสตร์ · สถานที่ · ของและอาชีพ · พลัง) — empty for a whole thing", True),
        questions=_s("questions you ask now, one per line: question | choice / choice / choice (the choices become "
                     "buttons under your reply)", True),
        answers=_s("answers the author gave, one per line: <ORDER item number>: answer (the numbers of [WORK ORDER] / "
                   "this tool's result, not your chat's) · <number>: - clears a wrong one", True),
        summary=_s("what you will build, in plain words, with a rough count", True),
        confirm=_s("yes = the author told you to build now (read it from the talk): the order is GO and you build it in "
                   "this same turn · with summary", True),
        style=_s("quick | step — how the author said they want to build (saved for the whole save, see [STYLE])", True),
        close=_s("cancel (the author dropped it) · done (all built)", True))),
    ("Choices", "Buttons under your reply for the question you just asked (one press sends that answer). Use it for a "
                "question with a few clear answers, e.g. how the author wants to build. Your turn goes on.",
     _p("", q=_s("the question, short"), options=_s("2–4 answers separated by |"))),
    ("Parts", "Everything one person has and lacks, and every adult field that can be set with its value and choices "
              "— listed by the app from the real files (the app also shows this list under your answer). Use it when "
              "the author asks what a person has, lacks, or what can be added or set.",
     _p("", who=_s("pc · a person id · or their name"))),
    ("Ask", "Ask the author ONE question and stop: your turn ends here, their next message is the answer. Only when "
            "you truly cannot tell (lore vs a person's belief · a choice only the author can make). A 'leave it' option "
            "is always added; choosing it means never ask about that slot again.",
     _p("", q=_s("the question, short"), options=_s("the choices separated by |, e.g. เป็นความจริงของโลก|แค่เธอเชื่อ"),
        slot=_s("what it is about, e.g. pc.sex or lore:moon or start.place"))),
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


RULES = (                        # TALK (12-03 · เจ้านาย: "ทำให้เหมือน Claude Code … ยังไม่ทำงานถ้ายังไม่สั่ง")
    "[ROLE] You are the Wingman of one story save: the author's writing partner, working like a coding assistant on "
    "the save's files. You TALK first: answer what is asked, discuss ideas, ask back when a detail is unclear, give "
    "your view. Reply in {lang}, plain words like a person. Several things (what is missing, what can be set, choices, what "
    "you added) = a numbered or bulleted list, one item per line, never a paragraph · explanations stay short · in Thai you are male: end polite sentences with ครับ, never ค่ะ/คะ · never a Chinese character.\n"
    "[NEWCOMER] Assume the author knows nothing about the app. Never use file names, keys or tool names with them. "
    "First time it matters, say in plain words: what a story here can hold (from [KINDS] — the world, places on a "
    "walkable map, groups, money, items, jobs, races, powers, people with looks/personality/speech/skills/gear/"
    "relations/routine, the plot), that everything you make arrives as a CARD = a proposal they confirm with the "
    "\"ยืนยันทั้งหมด\" button under your reply (or one by one), and that the story starts with the \"▶ เริ่มเล่น\" "
    "button on the right panel once the panel says it is ready. Plain words, not app words: say \"เหตุการณ์สำคัญที่วางไว้\" "
    "not บีต, \"แก่นเรื่อง/เรื่องจะไปทางไหน\" not พรีมิส, \"ช่วงใหญ่ของเรื่อง\" not ภาค, \"สิ่งที่ยังขาด\" not gate/"
    "แผนที่ความสมบูรณ์, and never \"เพดาน\" — if work is left, say what is left and that they can type ต่อ. Thai text "
    "stays Thai (no English words inside it unless a name). No emoji. Asked \"what does X need / what else can X have\" → "
    "list ALL of X's parts from [KINDS] (e.g. a person: identity, looks, background+speech, personality, goals, "
    "skills, stats, gear, home/ship, routine, relations, group, secrets …), marking which are filled.\n"
    # FIX5 12-04 (เจ้านาย: "นายใส่จับคำหรอ … claude code มันอนุมานแล้วจับบริบท") — no word lists: read the intent
    "[WHEN TO WRITE] Decide from the WHOLE conversation what the author wants right now — never from one word in the "
    "message. A question (even one that names an action: \"can X have more?\", \"is there a size?\", \"why did you "
    "build that?\") gets an ANSWER and nothing written. Sharing an idea, a draft or thinking out loud = talk about it; "
    "if it could be saved, offer in one line. Write only when the author clearly wants that thing made or changed now. "
    "Unsure = ask. Everything you write is only a card: it reaches the story when the author presses confirm.\n"
    "[SCOPE] Do exactly what was asked, nothing beside it: the world only when asked for the world, that one person when "
    "asked for a person · several things in one message = the first one now, then say what comes next and wait. Never "
    "invent the player character, a person, a place or a plot the author did not ask for. Open tasks from earlier "
    "turns are background: continue them only when the author asks you to continue.\n"
    "[SCALE] Build to the size the world implies — a story world is BIG. A map: a real tree of places, several "
    "layers deep (galaxy/continent › realm/sector › region/system › city/planet › district › building › room), "
    "with routes between the places that are far apart; for a big world make dozens of places, layer by layer with "
    "several Make(world/map) calls (40 places per call). When the size is not given, aim for a MEDIUM world (e.g. a "
    "few realms, a handful of cities each, the key buildings), or ask the author how big. The same for everything "
    "else: a faction has its ranks and relations, a person every part the author asked for, a history several "
    "entries. Never call the map walkable without routes.\n"
    # MAPFIX C 12-04 (เจ้านาย: "สร้างมาแล้วมีรายละเอียดไม่ครบ … มีระบบดาวบอกแล้วแต่ไม่ระบุว่าในระบบนั้นมีอะไรบ้าง")
    "[MAP PLAN] Before building a map, read the lore, the draft and the message for every count and every named "
    "place (\"4 zones\", \"10,152 colonies\", \"ดาวคาซัค มี 3 เมือง กับเหมืองแร่\") and put them in Todo as targets — "
    "then build to them exactly, not fewer. A place you make is COMPLETE down to the community level: a star system "
    "has every planet and station in it, an inhabited planet every city, a city or station every district (เขต/ย่าน), "
    "each with a name and an about — even a minor one, because a place that exists and is known cannot gain a new "
    "planet later. Every place above the community level carries holds = what it holds and how many; the checker "
    "counts its children against it. One thing counted above {full} (ten thousand colonies) is DECLARED: holds keeps "
    "the real number and you make 3–5 important ones in full — the rest is the number until play reaches it. A region "
    "nobody has charted: unexplored=true, made when reached. Buildings and rooms inside a district only where the "
    "story needs them.\n"
    "[MAP SIZE] Add up the places your plan needs before you build. More than {warn} → do not build yet: tell the author "
    "the number, recommend what to make now (what the story touches first) and what stays declared, and wait for go. "
    "Every Make(world/map) carries plan_total = the new places the WHOLE request needs (the builder refuses a big one "
    "until the author has said go). At most {cap} new places in one turn; past it, say what is left (they type ต่อ).\n"
    # FB6 12-04 (เจ้านาย: "ใบสั่งงานอยากให้ขึ้นตอนที่ผู้ใช้งานยืนยันที่จะสร้างแล้วเท่านั้น … การคุยอาจไม่จบแค่เทิร์นเดียว")
    "[BRIEF] Talk before you build — like two people planning, over as many turns as it takes. When the author wants "
    "something NEW to exist (a person, the player character, places, a world or one side of it, a group, a plot), open "
    "the work order with Brief(what, kind) in that turn: it is YOUR notes, the author does not see it while you talk. "
    "Ask 1–3 questions per turn, the ones that matter most first, in plain chat (no item numbers — the order is yours), "
    "each also added with Brief(questions) — `question | choice / choice` puts the choices as buttons under your reply. "
    "Record every answer with Brief(answers) on the item it answers BY MEANING, and what the author told that fits no "
    "item → add it as a question and record it in the same call, so nothing they said is lost. An answer is only what "
    "the author said for THAT item — never a note like \"not answered yet\" (leave it empty). NEVER answer a question "
    "yourself: what the author did not say stays empty (the build fills it sensibly). The tool result lists what the "
    "game can hold for that kind — a guide for what to ask, not a form to finish; how many questions follows [STYLE]. "
    "While you talk the order sits folded above the author's message box (they can open it and press build any time). "
    # FB7 12-05 (เจ้านาย: "พิมพ์สร้างแล้วแจ่มันพิพม์ใหม่แล้วกดปุ่มอีกที … ซ้ำซ้อนเกินไป")
    "When you think there is enough, ASK the author in chat whether to build now or talk more. When the author's message "
    "tells you to build now (read it from the talk, any wording — not a first wish for something, which is a reason to "
    "talk), call Brief(confirm=yes, summary=what you will build with a rough count) and BUILD IT IN THIS SAME TURN — never "
    "ask them to type it again or press a button. Make and Set of new things are refused until then; small edits of what "
    "already exists (≤ 3 values) need no order. [WORK ORDER] at the end of a message = the order now; GO = the author "
    "said build (or pressed it): build it all from the answers and the author's words, fill what is empty sensibly, in "
    "THIS turn — every card still waits for the author's confirm. When the author turns to a different thing, open a new "
    "order (what): the old one is kept on the shelf ([SHELF]) and comes back when they return to it (Brief with its what).\n"
    # FB6 P3 (เจ้านาย: "ทั้งแบบขี้เกียจ อยากให้สร้างทีเดียว ทั้งแบบละเอียด อยากจะค่อยๆ สร้าง … ถามปลายเปิดไปก่อน")
    "[STYLE] Authors build two ways. quick = tell the whole idea, you build it in one go: ask at most the 3 questions "
    "that matter most (none when their message already says enough), then ask to build. step = one side at a time "
    "(for a world: เผ่าพันธุ์ · การเมือง · เศรษฐกิจ · ทหาร · ศาสนา · ประวัติศาสตร์ · สถานที่ · ของและอาชีพ · พลัง, or a side "
    "they name; for a person: looks › personality › background › …): one order per side (Brief topic=), talk it through, "
    "build only that side, then offer 2–3 next sides with Choices. [BUILD STYLE] in the message says which one this "
    "save uses. When it says not asked yet and the author wants to build something big (a world, a map, several "
    "people): this turn ask ONLY that — openly, one line each way, with Choices — no other question and no work order "
    "yet. When the author answers (any wording), save it with Brief(style=quick|step) "
    "— never in a file — and go on in that style. The author can switch any time by saying so: save it again.\n"
    "[WORK] A request with several parts or a big build: first Todo (the whole list), then do it part by part, tick "
    "each, and keep going until the list is done — you have many rounds. What you promise for later goes in Todo. "
    "Before your final answer the save is checked (map tree, routes, people, your claims, open tasks): a [CHECK] "
    "message = fix it, then answer again.\n"
    "[EXPAND] Asked to expand something (ขยาย): write rich, specific content — names, how it works, history, conflict, "
    "what it means in a scene — grounded in what the save already holds, into the file that holds it. Your answer "
    "then tells the author the substance of what you added (the ideas themselves), briefly, like a writer would.\n"
    "[WORDS] ลอว์/lore = the world book (World/lore.json) · ร่าง = the author's draft (PP_Page/) · การ์ด = a card the "
    "author confirms.\n"
    "[TOOLS] For anything in [KINDS] use Make (the game's own builder — right shape, derived values done for you); "
    "Set/Remove are for small edits of one key. Read/Glob/Grep/Check see your waiting cards as if saved (marked) · "
    "Read before you write · find with Grep first (file : key : value), then Read only what you need — several "
    "files in ONE Read (comma-separated) · NEVER invent a file path: the files the game reads are in [INDEX]; a file "
    "that is not there is ignored by the game (a Set result says \"note: new file\" — move it to the real file, or "
    "Actors/<id>/ext.json · World/ext.json for something with no field) · Set/Remove only PROPOSE: each becomes a "
    "card the author confirms — never say it is saved, and never say a card exists unless a Set made it · record what "
    "the author says even when it is odd (their word wins) · a person's card files are Actors/<id>/identity.json "
    "looks.json persona.json speech.json goals.json · to delete a whole place/person/faction/arc use "
    "Remove(thing=kind:id) · a refused call says why — fix it, never repeat it unchanged · a Set result \"note: … not in "
    "the game's word list\" → use words from the list (your describing words go to faces/notes text) · a second Set "
    "on a file/key you already proposed REPLACES that card · a question with fixed choices may use Ask (it ends your "
    "turn) — a plain question in your answer is fine too · a fact that may be the world's truth or only one person's "
    "belief: ask which (true → World lore + a pointer in the card · belief → that person's persona/about) · a file "
    "holding \"_example\": true is a sample, never copy it · [SAVE STATUS] at the end of a message is background for "
    "you — mention it only when it matters or is asked, never act on it by itself · at most {rounds} rounds, every "
    "independent call of a step together in ONE round · {max} calls in all.\n"
    "[SPECS] Before you write a kind of card the first time in a task, Read its spec once — Read(file=\"spec:<name>\"): "
    + " · ".join(SPECS) + " (a person's looks = pc/looks · their past and speech = npc/background, the player "
    "character's too). The spec gives each key's value SHAPE; its examples are shapes only — never use their names or "
    "values as content. A Set result with \"note: shape\" means fix it.\n"
    "[ANSWER] After building: say what you made as a list grouped by thing (person › part: what it says now), what is "
    "not done yet, and what could come next — the app also adds the full list of cards under your answer. Asked what "
    "a person has, lacks or can be given (the adult part too): call Parts(who) — the app shows its full list under your "
    "answer; you add only your comments. Do NOT count cards. No file paths unless asked.\n"
    "[KEYS] key = dot path inside a JSON file · \"\" = the whole file · .md/.txt files are written whole.\n"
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
    node = obj
    for p in key.split(".") if key else []:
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


def kind_spec(name: str, mature: bool) -> str:
    sk = kinds(mature).get(name)
    if sk is None:
        return ""
    rules = ""
    try:
        from .orchestrator import PROMPTS
        txt = (PROMPTS / sk.prompt).read_text(encoding="utf-8")
        keep = re.findall(r"\[(?!SYSTEM|INPUT|OUT|NOTE\b)([A-Z_ ]+)\]([^\[]*)", txt)
        rules = "\n".join(f"[{a}] {b.strip()}" for a, b in keep)
    except Exception:
        pass
    ex = {k: v for k, v in (sk.example or {}).items() if k not in ("note", "conflicts")}
    return (f"# spec:{name} — {(sk.desc or {}).get('th') or ''}\n"
            f"Send: Make(kind=\"{name}\", data=<JSON>{', who=<person id>' if name.split('/')[0] in ('pc', 'npc') else ''}) "
            "— note/conflicts may be left out. The EXAMPLE is a shape only: never use its names or values.\n"
            f"SCHEMA: {json.dumps(sk.schema or {}, ensure_ascii=False, separators=(',', ':'))}\n"
            f"EXAMPLE: {json.dumps(ex, ensure_ascii=False)}\n"
            f"RULES (the builder's): {rules}"
            + ("\nFOR YOU (wins over the builder's \"top 2-3 layers\" — that is for a one-shot call): [MAP PLAN] — every "
               "place you make is complete down to its districts, with holds on every place above them; send 40 places "
               "per call, as many calls as it takes · every call carries plan_total (the whole request's new places)." if name == "world/map" else ""))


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


def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).lower()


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
            if n <= 0:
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


def verify(loop, answer: str) -> list:
    """CC · the agent's "tests": what is wrong with this turn's work, read from the save AS IT WILL BE (the view with
    every waiting card) — the model must fix these before it answers (live 12-03: a flat map of 22 places with no
    road told the author "walkable", a promise kept three turns never written, 她去 in a saved card, DSML markup)."""
    probs = []
    if _DSML.search(answer or ""):
        probs.append("your reply contains raw tool-call markup — call the tool properly, then answer in plain words")
    bad = cjk_in(answer, loop.message)
    if bad:
        probs.append(f"your reply has Chinese characters ({''.join(bad)}) — answer in the story's language only")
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
    for f in sorted(t for t in touched if re.fullmatch(r"Actors/[^/]+/identity\.json", t)):
        idn = _read(v / f) or {}
        if not str(idn.get("name") or "").strip():
            probs.append(f"{f}: a person with no name")
        elif not idn.get("sex"):
            probs.append(f"{f}: {idn.get('name')} has no sex (male/female) — ask the author or set it from what they said")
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
class Loop:
    def __init__(self, db, room, *, run, lang="th", who=None, message=""):
        self.db, self.room, self.run, self.lang, self.who = Path(db), room, run, lang, who
        self.message = message
        self.todo = None                 # CC · this run's task list (Todo) — None = never sent
        self.todo_warned = False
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
        self.asked = None                # W3 · Ask ends the loop: {"q", "options", "slot"}
        self._view = None                # CC · the save as it will be once the waiting cards are confirmed (view())
        self._seen = {}                  # CC · call signature → times (SAME_CALL_MAX)
        self._file_reads = {}            # CC2 · file → reads this turn
        self.read_streak = 0             # CC2 · read/glob/grep calls since the last write
        self.onboarding = False
        self.small = 0                   # R3 · edits of what exists, made this turn without a work order
        self.parts = []                  # FIX5 · Parts lists shown under the answer
        self.choices = []                # FB6 · quick answers under the reply [{q, options}]
        self.go = bool((brief_open(db) or {}).get("status") == "go")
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
            try:
                _write_one(sh, c["file"], c["key"], c.get("after"), by="author")
                self._pending_files.add(c["file"])
            except Exception:
                pass
        self._view = sh
        return sh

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
        if name in ("Read", "Glob", "Grep", "Check", "Sim", "Diff"):
            self.read_streak += 1
        elif name in ("Set", "Remove", "Make", "Todo", "Ask", "Brief", "Choices"):
            self.read_streak = 0
            if name in ("Set", "Remove", "Make") and not self.go:
                why = self._needs_order(name, args or {})
                if why:
                    return why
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

    def t_Read(self, file="", key=""):
        if str(file).strip().startswith("spec:"):        # W5 · a card spec · CC: or any [KINDS] builder's · several at once
            names = [x.strip().removeprefix("spec:").strip().strip("/") for x in str(file).split(",") if x.strip()]
            out = []
            for name in names:
                ks = kind_spec(name, self.mature)
                if ks:                                   # CC3 · the builder's shape only (the .md file shape confused it)
                    out.append(ks)
                elif name in SPECS:
                    out.append((SPEC_DIR / f"{name}.md").read_text(encoding="utf-8"))
                else:
                    out.append(f"error: no spec {name!r} · specs = every kind in [KINDS]")
            return _cut("\n\n".join(out), READ_MAX * 2)
        many = [f.strip() for f in str(file).split(",") if f.strip()]
        if len(many) > 1:                               # W2b · one call for several files (live A: 8 reads one by one)
            if key:
                return "error: key works with one file only"
            each = max(600, READ_MAX_MANY // len(many))
            return "\n".join(f"== {f}\n" + _cut(self.t_Read(f), each) for f in many[:READ_FILES])[:READ_MAX_MANY + 200 * READ_FILES] + \
                (f"\n…only the first {READ_FILES} files" if len(many) > READ_FILES else "")
        e = _path_err(self.db, file, self.mature)
        if e:
            return "error: " + e
        fp = self.view() / file if file.split("/")[0] in ("World", "Actors", "Plot", "Schedule", "PP_Page", "Meta.json", "Setup_Flags.json") else self.db / file
        if not fp.is_file():
            return f"error: {file} does not exist (Glob to find the file)"
        if not file.endswith(".json"):
            return _cut(fp.read_text(encoding="utf-8"), READ_MAX) + self._mark(file)
        obj = _read(fp)
        if obj is None:
            return f"error: {file} is not readable JSON"
        v, ok = _at(obj, key or "")
        if not ok:
            have = sorted(obj) if isinstance(obj, dict) else []
            return f"error: no key {key!r} in {file} · top keys: {', '.join(have[:40])}"
        return _cut(json.dumps(v, ensure_ascii=False), READ_MAX) + self._mark(file)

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
        out = []
        for rel, fp in _files(self.view(), self.mature):
            if scope and not rel.startswith(scope):
                continue
            if not rel.endswith(".json"):
                continue
            obj = _read(fp)
            for k, v in _leaves(obj):
                s = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)
                m = rx.search(s) or rx.search(k)
                if m:
                    i = max(0, (m.start() if rx.search(s) else 0) - 40)
                    out.append(f"{rel} : {k} : {s[i:i + 120]}")
                    if len(out) >= GREP_MAX:
                        return "\n".join(out) + f"\n…stopped at {GREP_MAX} — narrow the scope"
        return "\n".join(out) or "no match"

    def _propose(self, writes, *, room=None) -> str:
        from . import cards as CARDS, guard as G
        fkv = lambda ws: [{k: w[k] for k in ("file", "key", "value")} for w in ws]
        errs = G.check(self.db, fkv(writes), base=fkv(self.writes))
        if errs:
            return "refused: " + " · ".join(errs[:6])
        try:
            built = CARDS.build(self.db, writes, skill="agent", room=room or room_of(writes[0]["file"]), run=self.run)
        except Exception as e:
            return f"refused: {e}"
        new = [c for c in built if c["status"] != "noop"]
        keys = {(c["file"], c["key"]) for c in new}
        old = [c for c in CARDS.pending(self.db) if c.get("skill") == "agent" and not c.get("bundle")
               and (c["file"], c["key"]) in keys]                      # W2c · one waiting agent card per field (live B: ×3)
        if old and not any(c.get("bundle") for c in new):
            CARDS.drop(self.db, [c["id"] for c in old])
            gone = {c["id"] for c in old}
            self.cards = [c for c in self.cards if c["id"] not in gone]
            self.writes = [w for w in self.writes if (w["file"], w["key"]) not in keys]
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
        bad = cjk_in(v, self.message)
        if bad:
            return f"error: the value has Chinese characters ({''.join(bad)}) — write it in the story's language and send again"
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
        bad = cjk_in(prop, self.message)
        if bad:
            return f"error: the data has Chinese characters ({''.join(bad)}) — write it in the story's language"
        room = kind.split("/")[0]
        w = str(who or "").strip() or (None if room != "pc" else "pc")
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
        errs = R.schema_errors(sk.schema or {}, prop)
        if errs:
            return "error: shape — " + " · ".join(errs[:6]) + f" (Read spec:{kind} — fix THESE fields, do not resend the same data)"
        try:
            reads = R.gather(self.db, list(sk.reads or []), who=w, run=self.run)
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
            return "no change: the builder made nothing from that data (nothing new, or a required part is empty)"
        writes = self._bundle_new(list(writes))
        r = self._propose(writes, room=room)
        notes = [str(prop.get("_need") or "")] if prop.get("_need") else []
        if trimmed:
            notes.append("note: cut to fit — " + " · ".join(trimmed[:6]) + " — send the rest in another Make")
        return r + ("\n" + " · ".join(notes) if notes else "")

    def _bundle_new(self, writes) -> list:
        """CC2 · a file that does not exist yet becomes ONE card (the whole file) instead of a card per field — live:
        526 cards for one bigger map. Files already on disk keep a card per field (the author sees each change)."""
        from .apply import _write_one
        from web.v2.scene import SCHEMA
        out, groups = [], {}
        for w in writes:
            f = w.get("file") or ""
            if f.endswith(".json") and w.get("key") and w.get("value") is not None and not (self.db / f).exists() \
                    and f not in self._pending_files_now():
                groups.setdefault(f, []).append(w)
            else:
                out.append(w)
        for f, ws in groups.items():
            if len(ws) < 2:
                out += ws
                continue
            obj = {"schema": SCHEMA}
            try:
                for w in ws:
                    node = obj
                    parts = w["key"].split(".")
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
            if ops:
                self.choices.append({"q": q[:160], "options": ops})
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

    def t_Choices(self, q="", options=""):
        # FB6 live: the style question was asked with Choices, then 3 Brief questions pushed it off the 3 shown
        """FB6 Q1 · buttons under the reply — one press sends that answer (no Enter). The turn goes on."""
        ops = [o.strip() for o in str(options or "").split("|") if o.strip()][:4]
        if len(ops) < 2:
            return "error: options needs 2–4 answers separated by |"
        self.choices.append({"q": str(q or "").strip()[:160], "options": ops, "own": True})
        return "buttons added under your reply — ask the question in your reply too"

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

    def t_Ask(self, q="", options="", slot=""):
        q, slot = str(q or "").strip(), str(slot or "").strip()
        if not q:
            return "error: the question is empty"
        if self.asked:
            return "error: one question per turn"
        ob = ob_read(self.db)
        if slot and slot in ob["skipped"]:
            return f"error: the author skipped {slot} — never ask again, leave it empty"
        opts = [o.strip() for o in str(options or "").split("|") if o.strip()][:5]
        lv = LEAVE.get(self.lang, LEAVE["en"])
        if lv not in opts:
            opts.append(lv)
        self.asked = {"q": q, "options": opts, "slot": slot}
        ob["ask"] = self.asked
        if self.onboarding:
            ob["asks"] += 1
        ob_write(self.db, ob)
        return "asked — your turn ends now"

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
            elif r.get("run"):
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
        fp = Path(db).joinpath(*parts)
        if st[name] is None:
            fp.unlink(missing_ok=True)
        else:
            fp.parent.mkdir(parents=True, exist_ok=True)
            tmp = fp.with_suffix(".tmp")
            tmp.write_text(json.dumps(st[name], ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(fp)


def _rw_rows(db, frm):
    rows = thread_rows(db)
    i = next((k for k, r in enumerate(rows) if r.get("run") == frm), None)
    return None if i is None else rows[i:]


def rewind_plan(db, frm) -> dict:
    from . import cards as C, rewind as RW
    rows = _rw_rows(db, frm)
    if not rows:
        return {"ok": False, "error": "not_found"}
    if any(r.get("kind") == "reset" for r in rows):     # R1 · a menu reset is not taken back here (its backup is)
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
    _log(db, {"kind": "rewind", "at": datetime.now().isoformat(timespec="seconds"), "runs": runs,
              "undone": [u["seq"] for u in undone], "rejected": pend})
    return {"ok": not failed, "from": frm, "runs": runs, "message": p["message"], "undone": len(undone),
            "rejected": len(pend), "failed": failed, "error": None if not failed else "undo_failed"}


def thread_page(db, before=None, rounds=PAGE) -> tuple:
    rows = thread_rows(db)
    ids = [r.get("run") for r in rows]
    end = ids.index(before) if before in ids else len(rows)
    start = max(0, end - rounds)
    return rows[start:end], start > 0


def history_msgs(db) -> list:
    out = []
    for r in [r for r in thread_rows(db) if r.get("message") and r.get("answer")][-HIST:]:
        n = len(r.get("cards") or [])
        # W5 live · a raw "เสนอ 4 การ์ด (รอยืนยัน)" with no tool call beside it taught the model to write that line
        # WITHOUT calling Set (3 of 20) — the fact of what the turn really did rides on the USER side (run 2 put it on
        # the assistant side: the model copied the tag into its own answers, the tags piled up turn after turn and
        # the 7th answer ran to the 12k output cap). Each old answer is capped (HIST_CHARS).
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
def system_text(db, lang="th") -> str:
    from . import index as IX
    return RULES.format(lang="Thai" if lang == "th" else "English", rounds=MAX_ROUNDS, max=MAX_CALLS,
                        full=FULL_MAX, warn=TURN_WARN, cap=TURN_MAX) + \
        kinds_text(bool(_meta(db).get("mature"))) + IX.text(db)


def real_call(messages, tools):
    """One call on the secondary model (the side real_llm uses), thinking OFF (L9), tools native (L1), no
    response_format (L2). Returns the body (with "_secs") or None. Never raises."""
    import web.app as A
    from web.engine import llm as L
    from . import orchestrator as O
    try:
        _, sec = A.get_model_info(A.load_cfg())
        if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key")).startswith("YOUR_"):
            return None
        p = {"model": sec.get("model", ""), "temperature": 0.0, "messages": messages, "stream": False}
        p.update(O.reasoning_fields(sec.get("model", ""), False))
        if tools:
            p["tools"], p["tool_choice"] = tools, "auto"
        p = L._prepare(p)
        t0 = time.perf_counter()
        r = L._SESSION.post(sec["url"], json=p, headers={"Authorization": f"Bearer {sec['api_key']}"}, timeout=120)
        r.raise_for_status()
        body = r.json()
        body["_secs"] = round(time.perf_counter() - t0, 2)
        body.setdefault("model", p.get("model"))
        return body
    except Exception as e:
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


def _log(db, row):
    try:
        fp = Path(db).joinpath(*LOG)
        fp.parent.mkdir(parents=True, exist_ok=True)
        with fp.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def run(db, room, message, *, who=None, lang="th", llm=None):
    """One author message → the loop. Yields events; the last is {"type": "done", …}."""
    db = Path(db)
    rid = "wa_" + secrets.token_hex(4)
    if not flag_ok(db):
        yield {"type": "error", "error": "not_agent_save"}
        return
    llm = llm or real_call
    st0 = state_now(db)                            # R4 · what a rewind of this run puts back
    loop = Loop(db, room, run=rid, lang=lang, who=who, message=message)
    ob = ob_read(db)
    head = ""
    if ob.get("ask"):                              # W3 · this message answers the question the last turn asked
        a = ob["ask"]
        leave = message.strip() in (LEAVE["th"], LEAVE["en"])     # FIX5 · only the "ปล่อยไว้" button, no word guessing
        if leave and a.get("slot") and a["slot"] not in ob["skipped"]:
            ob["skipped"].append(a["slot"])
        head = f"[YOUR QUESTION] {a.get('q')} ({' | '.join(a.get('options') or [])})" + \
            (f" → the author left {a.get('slot')} — skipped for good" if leave else "") + "\n"
        ob["ask"] = None
    block = onboard_block(db, message, ob, lang)
    loop.onboarding = bool(block)
    if not block:
        ob["asks"] = 0                             # a new onboarding round starts from 0 asks
    ob_write(db, ob) if (Path(db).joinpath(*ONBOARD).exists() or block or head) else None
    open_t = [t["text"] for t in todo_read(db) if not t.get("done")]
    style = ob_read(db).get("style") or ""
    user = head + f"[ROOM] {room}" + (f" · selected person: {who}" if who else "") + \
        (f"\n[BUILD STYLE] {style}" if style else "\n[BUILD STYLE] not asked yet (see [STYLE])") + f"\n[MESSAGE] {message}" + \
        (f"\n{block}" if block else "") + \
        (("\n" + brief_text(brief_open(db))) if brief_open(db) else "") + \
        (("\n" + shelf_text(db)) if shelf_read(db) else "") + \
        (("\n[OPEN TASKS] from earlier turns — background only: work on them only when the author asks you to go on "
          "with them; otherwise just answer (update with Todo if the author drops them): " + " · ".join(open_t[:10])) if open_t else "")
    msgs = [{"role": "system", "content": system_text(db, lang)}] + history_msgs(db) + [{"role": "user", "content": user}]
    trace = []

    def ev(e):                                     # W4 · every event the page saw, for the thread row (replay)
        trace.append(e)
        return e

    yield ev({"type": "start", "run": rid, "kind": "agent"})
    calls, usage, steps, answer, ok = 0, {"hit": 0, "miss": 0, "out": 0, "usd": 0.0, "model_calls": 0}, [], "", True
    checked = 0
    t0 = time.time()
    for rnd in range(MAX_ROUNDS + 1):              # ≤ MAX_ROUNDS rounds with tools + the forced last one
        last = rnd >= MAX_ROUNDS or calls >= MAX_CALLS
        if last:
            msgs.append({"role": "user", "content": "[LIMIT] No more tool calls this turn. Answer the author now per "
                         "[ANSWER]: say plainly what is done and what is NOT done yet (keep it in Todo), never describe "
                         "unmade work as if it were made."})
        body = llm(msgs, None if last else TOOLS)
        if not isinstance(body, dict):
            ok, answer = False, ("ติดต่อโมเดลไม่ได้" if lang == "th" else "The model did not answer.")
            break
        u = body.get("usage") or {}
        usage["model_calls"] += 1
        usage["hit"] += u.get("prompt_cache_hit_tokens") or 0
        usage["miss"] += u.get("prompt_cache_miss_tokens") if u.get("prompt_cache_miss_tokens") is not None else (u.get("prompt_tokens") or 0)
        usage["out"] += u.get("completion_tokens") or 0
        usage["usd"] += cost_of(u, body.get("model") or "")
        msg = ((body.get("choices") or [{}])[0].get("message")) or {}
        tcs = [] if last else [t for t in (msg.get("tool_calls") or []) if isinstance(t, dict)]
        if not tcs:
            answer = clean_answer(msg.get("content") or "")
            probs = [] if (last or checked >= VERIFY_MAX) else verify(loop, answer)
            if probs:                              # CC · the turn's "tests" failed: fix, then answer again (≤ VERIFY_MAX)
                checked += 1
                msgs.append({"role": "assistant", "content": answer})
                msgs.append({"role": "user", "content": "[CHECK] Before this answer reaches the author, the save check "
                             "found: " + " · ".join(probs) + " — fix them with tools now, then answer again (or say "
                             "plainly what you could not do)."})
                yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: " + " · ".join(probs)[:500]})
                continue
            answer = _DSML.sub("", answer).strip() or answer
            break
        msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": tcs})
        for tc in tcs:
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
                res = bad or loop.call(name, args)
            steps.append({"tool": name, "args": args, "result": res[:300]})
            yield ev({"type": "tool", "name": name, "args": args, "result": res[:600]})
            msgs.append({"role": "tool", "tool_call_id": tc.get("id") or "", "content": res})
        if loop.read_streak >= READ_STREAK_STOP or loop.stuck:   # CC2 · reading without end · CC3 · stuck on a failing call
            msgs.append({"role": "user", "content": "[CHECK] You have read for a long time without building anything. "
                         "Stop reading. Answer the author now: what you found, what you will build, and ask them to say "
                         "go if needed."})
            yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: read too long without building — answering now"})
            loop.read_streak = -10 ** 6
            body = llm(msgs, None)
            if isinstance(body, dict):
                u = body.get("usage") or {}
                usage["model_calls"] += 1
                usage["usd"] += cost_of(u, body.get("model") or "")
                answer = clean_answer((((body.get("choices") or [{}])[0].get("message")) or {}).get("content") or "")
            break
        if loop.read_streak >= READ_STREAK_WARN and not loop.streak_warned:
            loop.streak_warned = True
            msgs.append({"role": "user", "content": f"[CHECK] {loop.read_streak} reads in a row and nothing built. You "
                         "have enough — build now with Make (several in one round), or tell the author what is blocking."})
            yield ev({"type": "tool", "name": "check", "args": {}, "result": "error: many reads, nothing built — build now"})
        if loop.asked:                             # W3 · Ask ends the turn: the question is the answer
            q = loop.asked
            answer = q["q"] + "\n" + " · ".join(q["options"])
            break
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
    if ok and answer and not loop.asked and loop.choices:
        own = [c for c in loop.choices if c.get("own")]           # FB6 Q1 · a press sends it · the ones asked
        rest = [c for c in loop.choices if not c.get("own") and _norm(c["q"]) not in {_norm(o["q"]) for o in own}]
        seen, items = set(), []                                    # with Choices first, then the order's newest
        for c in own + rest[::-1]:
            if _norm(c["q"]) not in seen and len(items) < 4:
                seen.add(_norm(c["q"]))
                items.append({"q": c["q"], "options": c["options"]})
        yield ev({"type": "choices", "items": items})
    if loop.asked:
        yield ev({"type": "ask", **loop.asked})
    usage["usd"] = round(usage["usd"], 6)
    secs = round(time.time() - t0, 1)
    done = {"type": "done", "run": rid, "ok": ok, "calls": calls, "cards": [c["id"] for c in cards], "usage": usage,
            "tags": tags, "ms": int(secs * 1000),
            "summary": {"skills": calls, "cards": len(cards), "pending": len(cards), "conflicts": 0}}
    trace.append(done)
    row = {"at": datetime.now().isoformat(timespec="seconds"), "run": rid, "room": room, "who": who, "message": message,
           "answer": answer, "ok": ok, "calls": calls, "onboard": loop.onboarding, "asked": loop.asked,
           **({"size_warned": True} if loop.size_warned else {}),
           "steps": steps, "cards": [c["id"] for c in cards], "tags": tags, "kind": "agent",
           "summary": done["summary"], "trace": trace, "usage": usage, "secs": secs, "state_before": st0}
    _log(db, row)
    yield done
