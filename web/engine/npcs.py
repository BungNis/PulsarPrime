"""NPC to-do clock, applying NPC changes

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import re
from web.engine.clock import absolute_minutes
from web.engine.clock import date_source
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
TODO_DONE_KEEP = 3          # how many finished errands an NPC carries back into the scene

def tick_todo_clock(db: Path, in_scene: set, index: dict, cfg: dict,
                    one_only: bool = False) -> int:
    """เวลาเดินให้ทุกคน · ใบงานเดินตาม **สถานะ** ไม่ใช่ตาม "ผู้เล่นมองอยู่หรือเปล่า"
    (P2 · 2026-08-29-tasklane · เดิมชื่อ `tick_offscreen_todo`)

    ── ทำไมถึงถอดกำแพงที่ตั้งไว้ตั้งใจ ────────────────────────────────────────────────────────
    ตัวเดิมข้ามทุกคนที่อยู่ในฉาก พร้อมเหตุผลว่า *a clock must not finish work the player is
    watching* — เหตุผลถูก แต่ราคาที่จ่ายคือ **ไม่มีใครปิดงานให้คนที่อยู่ในฉากได้เลย** แล้วฝากทั้งชั้น
    ไว้กับ `todo_finished` ซึ่งวัดแล้วยิง **32 จาก 1,420 npc-row = 2.3%**. ผลบนเซฟจริง 19 แคมเปญ:

        เนบิวล่า  "พักฟื้น"            ค้าง 1,390 นาที (23 ชม.)   อยู่ในฉาก 100%
        เรนะ      "เตรียมตัวเข้านอน"   ค้าง   912 นาที (15 ชม.)   อยู่ในฉาก 100%
        พฤษภา    "เตรียมยา…"          ค้าง   704 นาที (12 ชม.)   อยู่ในฉาก 100%

    **ทุกใบที่ค้างหนักอยู่ในฉาก 100%** ⇒ กำแพงนี้ไม่ได้กันความผิดพลาด มันคือตัวสร้างอาการที่เจ้านาย
    รายงาน: *"ตัวละครวนงานซ้ำแล้วซ้ำเล่าหลายวัน"*.

    ── แล้วอะไรกันผู้อ่านแทน (สามชั้น ไม่ใช่กำแพงเดียว) ──────────────────────────────────────
    ① **สกุลเงินคือเวลาในเกม ไม่ใช่เทิร์น** — เทิร์นในฉากเดินนาฬิกา ~8-30 นาที ใบหนึ่งราคาอย่างน้อย
       120 นาที ⇒ ต้องผ่านฉากจริง 4-15 เทิร์นถึงปิดได้ **ปิดในลมหายใจเดียวกับที่ประกาศไม่ได้**
       (และใบใหม่ประทับ `todo_clock` ใหม่เสมอ ⇒ นาฬิกาเริ่มจากศูนย์)
    ② **สถานะเป็นตัวคุม** — `hold`/`drop` แช่นาฬิกา · *เงียบ = ไม่ขยับ* เพราะโมเดลไม่พูดถึงใบไหน
       ใบนั้นก็ไม่ถูกเขียนทับ (P3 เป็นคนป้อนสถานะ)
    ③ **`in_scene` ยังมีงาน แต่คนละงาน** — ไม่ได้ตัดสินว่า *นาฬิกาเดินไหม* อีกแล้ว
       มันตัดสินว่างานที่ปิด **เป็นข่าวที่ต้องเล่าหรือเปล่า** งานที่ผู้อ่านเพิ่งเห็นจบกับตาไม่ใช่ข่าว

    ⚠️ **ยังไม่มีใครเล่นจริงหลังเปลี่ยนข้อนี้** — ชั้น ① พอหรือไม่ ต้องให้เจ้านายเล่นถึงจะรู้

    ── ของเดิมที่ยังอยู่ครบ ────────────────────────────────────────────────────────────────
    · เวลา ไม่ใช่เทิร์น: คุยกันสี่สิบเทิร์นในห้องเดียว = ยี่สิบนาทีในเกม ไม่มีใครทำงานทั้งวันเสร็จในนั้น
    · เศษเวลาไม่ถูกปัดทิ้ง — ค้างบนนาฬิกาไว้สะสมต่อ
    · **เดินเฉพาะชั้น todo** ชั้น `plan` ไม่ถูกแตะ: เดินแผนลับหลังผู้เล่นคือวิธีที่เครื่องเริ่มเขียน
      พล็อตที่ไม่มีใครเลือก — กำแพงกันรถไฟยังตั้งอยู่ครบ
    · ไม่เรียกโมเดลสักตัว — ต้นทุนเท่ากับ dict lookup ต่อคน ไม่โตตามขนาดคาสต์ (แฟนฟิคมี 459 คน)

    ── ของใหม่ ────────────────────────────────────────────────────────────────────────────
    · ราคาต่อใบมาจาก `budget`/ผลรวม `steps[].min` ที่ AI ประเมิน (P3) — ไม่มีค่อยตกมาที่ราคาเหมา
    · ใบที่ `hold`/`drop` **ถูกข้าม ไม่ใช่ปิดกั้น** — ของเดิมหัวคิวบล็อกทุกใบที่อยู่ข้างหลังมันเสมอ"""
    if not (cfg or {}).get("npc_offscreen_todo", True):
        return 0
    flat = max(1, int((cfg or {}).get("npc_todo_min", 120) or 120))
    now  = absolute_minutes(index)
    base = db / "NPCs"
    if not base.exists():
        return 0
    moved = 0
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        prof = H.load_json(folder / "Profile.json")
        if H.is_dead_row(prof):
            continue                                # deadstate: คิวงานของคนตายหยุดนิ่ง ไม่เผาเวลา
        todo = [t for t in (prof.get("todo") or []) if isinstance(t, str) and t.strip()]
        if not todo:
            continue
        started = prof.get("todo_clock")
        if not isinstance(started, int):
            prof["todo_clock"] = now            # first sighting: start their clock, finish nothing
            H.save_json(folder / "Profile.json", prof)
            continue
        # นาฬิกาเป็นของ *ใบงาน* ไม่ใช่ของ *คน*: `todo_clock` = ครั้งสุดท้ายที่จ่ายเวลาให้คนนี้
        # ส่วนเวลาที่ใช้ไปแล้วจริงเกาะอยู่กับใบใน `todo_meta[..]["clock"]`
        #
        # 🩸 รอบแรกผมเขียนเป็น `left = now - started` แล้วไล่ปิดจากก้อนเดียว — ซึ่งแปลว่า **ใบที่ถูก
        #    `หยุด` ไว้ยังแอบสะสมเวลาต่อ** แล้ววันที่มันกลับเป็น `ทำอยู่` มันจะปิดทันทีด้วยเวลาที่
        #    "ผ่านไปตอนที่ไม่ได้ทำ". คำว่าแช่นาฬิกาต้องแปลว่าแช่จริง ๆ ⇒ จ่ายเป็น *เดลต้า* ให้เฉพาะ
        #    ใบที่กำลังทำ แล้วปิดยอดทุกครั้ง
        delta = max(0, now - started)
        # ③ ในฉาก = งานที่ปิดไม่ใช่ *ข่าว* (ผู้อ่านเห็นมันจบกับตา) — ไม่ใช่ "ห้ามปิด" อีกต่อไป
        news    = folder.name not in (in_scene or set())
        closed  = []
        cur     = list(todo)
        dirty   = (started != now)
        # 🩸 ลูปนี้ **ห้ามมีเงื่อนไข `delta > 0` คุมทางเข้า**: เวลาที่ฝากไว้กับใบแล้วต้องถูกประเมินซ้ำ
        #    ทุกครั้ง ไม่งั้นใบที่แบกเวลาไว้ 50 นาทีแล้ว *งบถูกลดทีหลัง* (ซึ่งคือสิ่งที่ P3 ทำ) จะค้าง
        #    ตลอดกาล เพราะไม่มีเวลาใหม่มากระตุ้นให้ใครมาดูมันอีกเลย
        while cur:
            # ใบแรกที่ยัง `doing` — ใบ `hold`/`drop` ถูกข้าม ไม่ได้ปิดกั้นคิวทั้งกอง
            # P5 · ใบที่ `blocked_by` ชี้ไปยังใบที่ยังอยู่ในคิว = **ยังทำไม่ได้** ⇒ ถูกข้ามเหมือน
            # ใบที่ถูกหยุด. พอใบที่ขวางอยู่ปิดลง ใบนี้ก็เดินต่อเองโดยไม่ต้องมีใครมาปลุก
            # 🔑 ใช้รูปเดียวกับ `waits_for` ของชั้น `plan` ที่มีอยู่แล้ว — ไม่สร้างกลไกซ้ำ
            _live = {_todo_key(t) for t in cur}
            def _ready(t):
                m = H._todo_meta_at(prof, t)
                if m["state"] != "doing":
                    return False
                b = _todo_key(m.get("blocked_by"))
                return not (b and b != _todo_key(t) and b in _live)
            i = next((k for k, t in enumerate(cur) if _ready(t)), None)
            if i is None:
                break                           # ทั้งกองถูกแช่ ⇒ เวลาที่ผ่านไปไม่ตกเป็นของใคร
            item  = cur[i]
            m     = H._todo_meta_at(prof, item)
            cost  = H._todo_cost(m, flat)
            spent = int(m.get("clock") or 0) + delta
            if spent < cost:
                if spent != int(m.get("clock") or 0):
                    m["clock"] = spent          # เศษเวลาเกาะอยู่กับ *ใบนี้* ไม่ใช่กับคน
                    _todo_meta_set(prof, item, m)
                    dirty = True
                break
            delta = spent - cost                # เหลือเท่าไหร่ ยกไปให้ใบถัดไป
            closed.append(item)
            cur.pop(i)
            # ── P6 · ข้ามเวลา: **เผาใบที่กำลังทำให้จบ แล้วหยุด** ─────────────────────────
            # เจ้านายเคาะข้อนี้เอง: ข้ามไป 1 ปี แล้วเครื่องไล่ปิดทั้งคิวรวดเดียว = ตัวละครถูก *สั่ง*
            # ให้ทำงานลับหลังผู้เล่นทั้งกอง โดยไม่มีใครเลือกลำดับ. คนที่เลือกใบถัดไปคือ AI ⇒ ที่เหลือ
            # ค้าง `รอ` ไว้ให้มันหยิบเทิร์นถัดไป — **โลกขยับจริง แต่ไม่มีใครโดนเครื่องสั่ง**
            # 🔑 เศษเวลาที่เหลือถูกทิ้ง *โดยตั้งใจ* ตรงนี้ (ปิดยอดที่ `now` ข้างล่าง): เวลาที่ข้ามไป
            #    หนึ่งปีไม่ควรถูกเก็บไว้จ่ายค่างานใบหน้าทันทีที่ AI หยิบมันขึ้นมา
            if one_only:
                delta = 0
                break
        if not (closed or dirty):
            continue
        prof["todo_clock"] = now                # ปิดยอดเสมอ — เวลาที่จ่ายไปแล้วห้ามถูกจ่ายซ้ำ
        if closed:
            if news:
                # ข่าวที่ต้องเล่า — enrich_npc_profiles ยื่นให้ผู้เล่าเทิร์นแรกที่กลับมาเจอ แล้วล้างทิ้ง
                done = [x for x in (prof.get("todo_done") or []) if isinstance(x, str)]
                done.extend(closed)
                prof["todo_done"] = done[-TODO_DONE_KEEP:]
            prof["todo"] = cur
            H._todo_file_done(prof, closed, index, (index or {}).get("current_turn"),
                            "offscreen" if news else "on_clock")
        H._todo_meta_sync(prof)
        H.save_json(folder / "Profile.json", prof)
        moved += len(closed)
    return moved

def tick_plan_clock(db: Path, index: dict, turn: int) -> int:
    """พื้นเวลาของชั้น **`plan`** สำหรับคนที่เทิร์นนี้ *ไม่มีแถว* — คู่แฝดของบล็อกใน `apply_npcs`
    (2026-09-03-offscene-plan · เจ้านายเคาะเอง หลังเห็นอาการตอนเล่นจริง)

    ── กำแพงกันรถไฟถูกถอด และนี่คือเหตุผล ────────────────────────────────────────────────
    เดิมชั้น `plan` **ไม่มีใครเดินให้เลยนอกจาก `apply_npcs`** ซึ่งวน `for n in npcs:` = เฉพาะแถวที่
    Auditor เขียนถึงเทิร์นนั้น ⇒ **คนนอกฉากไม่เคยมีแถว พื้นเวลาจึงไม่มีโอกาสทำงาน**. เห็นบนจอ
    ตอนเล่นจริงเป็น `ryota` ค้างขั้น 2 อยู่ที่ **600/30 min = 20 เท่าของงบตัวเอง** เงียบมา 3 เทิร์น.

    🔑🔑 **กำแพงเดิมเขียนตอนที่ขั้นยังไม่มีงบของตัวเอง** — ตอนนั้น "เดินตามเวลา" แปลว่าเครื่องเดา
       เอาเองว่านานพอหรือยัง ซึ่งคือการเขียนพล็อตลับหลังผู้เล่นจริง ๆ. ตอนนี้ `min` ต่อขั้นมาจาก
       **โมเดลที่ตีราคาตอนกางแผน** (P2) ⇒ ที่เดินคือ *เวลาที่แผนนั้นบอกเองว่าต้องใช้* ไม่ใช่การเดา

    ── แล้วอะไรกันการเขียนพล็อตลับหลังผู้เล่นแทน (สี่ชั้น ไม่ใช่กำแพงเดียว) ────────────────
    ① **ขั้นละหนึ่งต่อเทิร์น** — `plan_step_clock` ถูกประทับใหม่ทุกครั้งที่เลื่อน ⇒ ข้ามเวลา 87 วัน
       เลื่อนได้ **ขั้นเดียว** ไม่ใช่เผาทั้งอาร์ค (นี่คือกำแพงตัวใหม่ที่ `E5.1` เฝ้าแทนของเดิม)
    ② **ไม่มีงบ = ไม่มีพื้น** — `_plan_min_of` คืน `None` เมื่อโมเดลไม่เคยถูกถาม ⇒ แผนเก่าที่กาง
       ก่อน P2 (วัด 09-03: **12 จาก 13 ใบ = 92%**) ประพฤติเหมือนเดิมทุกประการ
    ③ **กติกาเดียวกับในฉากเป๊ะ** — ไม่มียามพิเศษของตัวเอง. 🩸 ร่างแรกของฟังก์ชันนี้เพิ่มยาม
       *"ขั้นที่มี `waits_for` ห้ามเดินนอกฉาก"* เข้ามาเอง ด้วยเหตุผลว่านอกฉากไม่มีใครตัดสินเงื่อนไข
       — **วัดแล้วผิดสองชั้น**: (ก) `waits_for` **ไม่ใช่** สิทธิ์ยับยั้งของฉากอยู่แล้ว ตัวยับยั้งคือ
       ป้าย `blocked` (ดูคอมเมนต์ในพื้นเวลาของ `apply_npcs`) และพื้นเวลาในฉากก็ไม่เคยเช็ค
       `waits_for` เลยสักครั้ง · (ข) **18 จาก 35 ขั้นทั้งระบบ = 51% ประกาศ `waits_for`** รวมถึง
       ขั้นที่ `ryota` ค้างอยู่จริง ⇒ ยามนั้นจะทำให้งานนี้ไม่แก้เคสที่เจ้านายรายงานมาเลย
       🔑🔑 **ยามที่ลู่ในฉากไม่มี ห้ามงอกขึ้นเองในลู่นอกฉาก** — แผนใบเดียวกันต้องเดินด้วยกฎเดียวกัน
       ไม่ว่าใครกำลังมองอยู่ ไม่งั้น "อยู่ในสายตาผู้เล่น" กลายเป็นตัวแปรของพล็อตเงียบ ๆ
    ④ **เลื่อนอย่างเดียว สร้างไม่ได้** — ตัวนี้ไม่เคยเขียน `plan` ใบใหม่ให้ใคร และแผนที่จบทิ้ง
       ร่องรอยไว้ใน `plan_done[]` เสมอ (ผ่าน `_retire_plan`) ⇒ ผู้เล่นเห็นได้ว่าเกิดอะไรลับหลัง

    ⚠️ **ยังไม่มีใครเล่นจริงหลังลงข้อนี้** — เจ้านายสั่งไว้ว่า *ถ้าเล่นแล้วไม่ชอบ ให้เปลี่ยนกลับ*
       (ทางถอย: ลบการเรียกตัวนี้ออกจาก `play_turn` บรรทัดเดียว แล้วคืน `E5.1` จาก `.bak`)
       **แต่ต้องรอเจ้านายสั่งย้อนเอง ห้ามถอยเอง**

    🔒 ไม่แตะนาฬิกาสักหน่วย — `clock_advance` ยังเป็นตัวเขียนเวลาตัวเดียว ตัวนี้แค่ *อ่าน*
    ⛔ ไม่มีสวิตช์เปิด/ปิด (กติกาประจำ · มี 33 ตัวแล้ว) — กำแพงที่คุมคือเชิงโครงสร้างทั้งสี่ข้อข้างบน
    ⛔ ไม่ยืมยามของลู่ `todo`: `npc_offscreen_todo`/`npc_todo_min` เป็นของชั้นนั้น ไม่ใช่ของชั้นนี้"""
    base = db / "NPCs"
    if not base.exists():
        return 0
    now   = absolute_minutes(index)
    moved = 0
    _pck  = pc_identity_keys(db)     # ลู่นี้ไล่ดิสก์เอง ไม่ผ่าน _load_npcs ⇒ ต้องมีพื้นของตัวเอง
    for folder in sorted(base.iterdir()):
        if not folder.is_dir():
            continue
        prof = H.load_json(folder / "Profile.json")
        if not isinstance(prof, dict) or H.is_pc_row(prof, _pck) or H.is_dead_row(prof):
            continue                                # deadstate: แผนชีวิตของคนตายไม่เดินต่อ
        steps = [s for s in (prof.get("plan") or []) if isinstance(s, str) and s.strip()]
        if len(steps) < PLAN_MIN_STEPS:
            continue
        # ⛔ `apply_npcs` เดินให้แล้วเทิร์นนี้ ⇒ ห้ามนับซ้อน. อ่าน `last_row_turn` (เขียนถึง) ไม่ใช่
        #    `last_seen_turn` (อยู่ในห้อง): คนที่อยู่ในฉากแต่ Auditor ไม่ได้เขียนถึง ก็ค้างแบบเดียวกัน
        #    และสมควรได้พื้นเวลาเหมือนกัน — เงื่อนไขที่ถูกคือ *"ใครที่ apply_npcs ไม่ได้จัดการ"*
        _row = prof.get("last_row_turn")
        if isinstance(_row, int) and _row == turn:
            continue
        cur   = max(0, min(int(prof.get("plan_step", 0) or 0), len(steps) - 1))
        # ③ ไม่เช็ค `waits_for` — เหมือนพื้นเวลาในฉากเป๊ะ (เหตุผลเต็มอยู่ในด็อกสตริง)
        budget = _plan_min_of(_plan_meta_at(prof, cur).get("min"))
        if budget is None:
            continue                        # ② ไม่มีงบ = ไม่เคยถูกถาม ห้ามเดาแทน
        started = prof.get("plan_step_clock")
        if not isinstance(started, int):
            # เห็นครั้งแรก: เริ่มนาฬิกาของขั้นนี้ ไม่ปิดอะไรทั้งนั้น (ท่าเดียวกับ `todo_clock`)
            prof["plan_step_clock"] = now
            H.save_json(folder / "Profile.json", prof)
            continue
        if now - started < budget:
            continue
        nxt = cur + 1
        if nxt >= len(steps):
            _retire_plan(prof, steps, turn, now, "finished")
        else:
            prof["plan_step"] = nxt
        prof["plan_step_turn"]  = turn
        prof["plan_step_clock"] = now       # ① ประทับใหม่ ⇒ อย่างมากขั้นเดียวต่อเทิร์น
        prof["blocked_count"]   = 0
        H.save_json(folder / "Profile.json", prof)
        moved += 1
    return moved


def _norm_name(s) -> str:
    return re.sub(r"[\s_\-.]+", "", str(s or "").strip().lower())

def _npc_identity_map(db: Path) -> dict:
    """norm(name/alias/id) → existing npc_id, so a character built as 'rena' isn't duplicated when
    play later refers to them as 'เรนะ' (build-vs-play NPC duplication, found in the x-mode audit)."""
    m = {}
    base = db / "NPCs"
    if not base.exists():
        return m
    for folder in base.iterdir():
        if not folder.is_dir():
            continue
        prof = H.load_json(folder / "Profile.json")
        nid = prof.get("npc_id") or folder.name
        ident = (prof.get("core") or {}).get("identity") or {}
        keys = [nid, prof.get("name"), prof.get("descriptor"), ident.get("name")] + list(ident.get("aliases") or [])
        for k in keys:
            nk = _norm_name(k)
            if nk:
                m.setdefault(nk, nid)
    return m

# ─── "ข้อความนี้พูดถึงใครใน roster" — คนละคำถามกับ "นี่คือคนเดียวกันไหม" (2026-08-30) ──────────
# 🔑🔑 ทำไมต้องเป็นตารางใบที่สอง ไม่ใช่เติมชื่อต้นเข้า `_npc_identity_map`:
#     ตารางใบนั้นคือ *ตัวตัดสินฝั่งเขียน* — `_resolve_npc_id` ใช้มันบอกว่าใบที่โมเดลส่งมาคือคนเดิม
#     หรือคนใหม่ (`apply_npcs`), และ `drop_pc_profiles` ใช้มันหาแถวผีของ PC. เติมชื่อต้นลงไปแปลว่า
#     NPC สองคนที่ชื่อต้นเหมือนกันจะถูก *ยุบเป็นโฟลเดอร์เดียว* และ NPC ที่ชื่อต้นบังเอิญตรงกับ PC
#     จะถูก *ลบออกจาก roster* — ของจริงมีอยู่แล้ว (`ไปเรื่อยๆ`: NPC "นัตซึกิ มิสซึกิ" vs PC
#     "นัตซึกิ โชตะ"). เดาผิดที่นั่นทำลายข้อมูล เดาผิดที่นี่แค่ส่งการ์ดเกินมาหนึ่งใบ ⇒ คนละราคา
#     คนละยาม คนละตาราง.
#
# 💥 รูที่มันปิด: `force_named_npcs` เคยอ่านตารางฝั่งเขียน ซึ่งรู้จักแค่ id / ชื่อเต็ม / descriptor
#    / alias — **ไม่มีชื่อต้นสักคีย์**. วัดจากล็อกจริง 12 แคมเปญ: ผู้เล่นพิมพ์ชื่อตัวละคร 242 ครั้ง
#    แล้วผู้เล่า **ไม่ได้การ์ด 67 ครั้ง (27.7%)** — `ไปๆ (copy)` T17 ผู้เล่นพิมพ์ "เรย์" ตรง ๆ,
#    การ์ดว่าง, บทออกมาว่า "ผมสีดำยาว…มัดรวบเป็นหางม้า" ขณะที่การ์ดบอก "ผมแดงสั้นตรง".
#    (alias ช่วยไม่ได้: 55 ใบมี alias แต่แทบทั้งหมดเป็นคำทับศัพท์อังกฤษหรือยศ ไม่ใช่ชื่อที่คนเรียก)
NPC_MENTION_MIN = 3      # ผิวชื่อสั้นกว่านี้จับมั่วแน่ (เช่น "เจ" จาก "เจ. โจนาห์ เจมส์สัน")

def _mention_forms(prof: dict) -> set:
    """ผิวชื่อทั้งหมดที่ *คนพิมพ์จริง* อาจใช้เรียกคนนี้ — ชื่อเต็ม, id, alias, descriptor และ
    **โทเคนแต่ละคำของชื่อ** ซึ่งเป็นครึ่งที่หายไปทั้งโปรเจกต์."""
    out = set()
    ident = ((prof.get("core") or {}).get("identity") or {}) if isinstance(prof.get("core"), dict) else {}
    whole = [prof.get("npc_id"), prof.get("name"), prof.get("descriptor"), ident.get("name")]
    parted = [prof.get("name"), ident.get("name")] + list(ident.get("aliases") or [])
    for r in whole + list(ident.get("aliases") or []):
        k = _norm_name(r)
        if k:
            out.add(k)
    for r in parted:
        # วงเล็บออกก่อน: "กัปตัน แดเนียล เดวิส (Captain Davis)" ให้โทเคนไทยที่คนเรียกจริง
        for tok in re.split(r"[\s,\.]+", re.sub(r"\(.*?\)", " ", str(r or ""))):
            k = _norm_name(tok)
            if len(k) >= NPC_MENTION_MIN:
                out.add(k)
    out.discard("")
    return out

def _npc_mention_index(db: Path) -> dict:
    """ผิวชื่อ → npc_id, สำหรับตอบ "ข้อความนี้พูดถึงใคร" เท่านั้น. READ-ONLY เสมอ.

    ยามสามตัว และทั้งสามเป็น *กำแพงเชิงโครงสร้าง* ไม่ใช่การเลือกข้าง — เพราะปลายทางของการเดาผิด
    คือผู้เล่าได้การ์ดของคนผิดมาบรรยาย ซึ่งแย่กว่าไม่ได้การ์ดเลย:
      ① ผิวที่ชี้ได้สองคนขึ้นไป **ทิ้งทั้งใบ** ไม่ตัดสินว่าใครชนะ
      ② ผิวที่ตรงกับชื่อ PC ทิ้ง — `pc_identity_keys` ใบเดียวกับที่ `drop_pc_profiles` ใช้
         (วัดของจริง: ตัดออก 8 ผิวใน 17 แคมเปญ) · **โทเคนของชื่อ PC เคยถูกเติมตรงนี้ทีเดียว
         ในเครื่อง ตอนนี้ย้ายเข้าไปอยู่ในตัว `pc_identity_keys` แล้ว** ⇒ ยามทุกใบใช้นิยามเดียวกัน
      ③ สั้นกว่า NPC_MENTION_MIN ทิ้ง
    วัดแล้วบนแคมเปญจริงทั้งหมด: 407 ผิว → เหลือใช้ได้ 372 (91.4%) และ **ไม่มีผิวไหนชนกันเองเลย
    สักคู่** ⇒ ยาม ① วันนี้ฟรี และมีไว้กันวันที่ผู้เขียนตั้งชื่อซ้ำ."""
    idx, seen = {}, {}
    base = db / "NPCs"
    if not base.is_dir():
        return idx
    # ยาม ② — โทเคนของชื่อ PC ย้ายเข้าไปอยู่ใน `pc_identity_keys` เองแล้ว (2026-09-04) ⇒ ตารางนี้
    # เลิกถือสำเนาที่แข็งกว่าเพื่อนไว้คนเดียว และยามอีกสองใบได้ของแข็งเท่ากันโดยไม่ต้องจำว่าต้องแก้สองที่
    pc_keys = pc_identity_keys(db)
    for folder in base.iterdir():
        if not folder.is_dir():
            continue
        prof = H.load_json(folder / "Profile.json")
        nid = prof.get("npc_id") or folder.name
        for k in _mention_forms(prof):
            if len(k) < NPC_MENTION_MIN or k in pc_keys:
                continue
            seen.setdefault(k, set()).add(nid)
    return {k: next(iter(v)) for k, v in seen.items() if len(v) == 1}

def _npcs_mentioned(text: str, index: dict, cap: int = 6) -> list:
    """ใครใน roster ถูกเอ่ยถึงใน `text` — ตอบเป็น npc_id เรียงตามลำดับที่โผล่ในข้อความ.

    🔑 **ผิวยาวชนะ**: ผิวถูกไล่จากยาวไปสั้น และช่วงที่จับไปแล้วถูกปิดก่อนทดสอบผิวสั้นกว่า.
    ทางที่ดู "สะอาดกว่า" คือทิ้งผิวที่ซ้อนอยู่ในผิวของคนอื่นไปเลย — วัดแล้วมันฆ่า **ชื่อหลัก 13 ผิว**
    เพราะ descriptor ของคนหนึ่งมักอุ้มชื่อของอีกคน: `พอล` ตายเพราะมี NPC ชื่อ "ภรรยาของพอล",
    `เนบิวล่า` ตายเพราะ "เจ้าของห้องเช่าของเนบิวล่า", `สไปเดอร์เกิร์ล` ตายเพราะชื่อมือสังหารที่ถูกจ้าง
    มาฆ่าเธอ. การปิดช่วงให้คำตอบเดียวกันโดยไม่ต้องเสียใครไป.
    🔑 ภาษาไทยไม่มีช่องว่างระหว่างคำ จึงต้องเทียบแบบ substring ("พี่เรย์" ต้องจับ "เรย์" ได้) —
       ยาม ③ ของตารางข้างบนคือสิ่งที่กันการจับมั่วของท่านี้."""
    hay = _norm_name(text)
    if not hay or not index:
        return []
    mask = bytearray(len(hay))
    hits = []
    for surf in sorted(index, key=len, reverse=True):
        start = 0
        while True:
            i = hay.find(surf, start)
            if i < 0:
                break
            if not any(mask[i:i + len(surf)]):
                mask[i:i + len(surf)] = b"\x01" * len(surf)
                hits.append((i, index[surf]))
            start = i + 1
    out = []
    for _pos, nid in sorted(hits):
        if nid not in out:
            out.append(nid)
        if len(out) >= cap:
            break
    return out

def _resolve_npc_id(db: Path, given_id, name="", descriptor="", idmap=None) -> str:
    """Reuse an existing NPC id when this person already exists (match by id/name/alias), else mint a
    stable slug. Prevents the build↔play duplicate where the same character lands in two folders."""
    if idmap is None:
        idmap = _npc_identity_map(db)
    gid = H._safe_name(str(given_id or "").strip())
    if gid and (db / "NPCs" / gid).exists():
        return gid
    for key in (given_id, name, descriptor):
        nk = _norm_name(key)
        if nk and nk in idmap:
            return idmap[nk]
    return H._safe_name(str(given_id or name or descriptor or "").strip())

def known_cast_digest(npcs: list, exclude_ids=None, cap: int = 16) -> str:
    """Compact list of author-built characters that EXIST but are not in the current scene — so the
    Auditor can choose to introduce one instead of being blind to the built cast."""
    exclude_ids = exclude_ids or set()
    # deadstate: ลู่นี้คือ "รายชื่อที่ Auditor เลือกพาขึ้นฉากได้" ⇒ คนตายต้องไม่อยู่ในนั้น
    # (E0 วัดแล้วว่าฟินอยู่ในรายการนี้จริง — เป็น 1 ใน 4 ลู่ที่ไปถึงเขาวันนี้)
    built = [n for n in npcs if isinstance(n, dict) and (n.get("build_status") or n.get("bio"))
             and n.get("npc_id") not in exclude_ids and not H.is_dead_row(n)]
    built.sort(key=lambda n: n.get("last_built_turn", 0), reverse=True)
    rows = []
    for n in built[:cap]:
        role = ((n.get("core") or {}).get("identity") or {}).get("role") or n.get("descriptor") or ""
        rows.append(f"{n.get('npc_id')}({n.get('name') or '?'}" + (f"|{role}" if role else "") + ")")
    return "; ".join(rows)

# The write path clamps because nothing else does: the model's number lands on disk verbatim and
# every later turn re-reads it as truth — one 500 or -20 would poison the roster permanently.
# (REL_NEUTRAL is defined up with the other bond constants — the label table needs it earlier.)
def _rel_score(v, cur, cap: int = 0):
    """Model-sent trust/affection → int 0-100; anything non-numeric keeps the stored value.

    `cap` (0 = off) additionally bounds how far ONE turn may move the value. Without it the model
    can hand back 95 for a bond that sat at 50 last turn and the engine writes it verbatim, so a
    single scene rewrites a relationship built over forty — the same failure BetterSimTracker had
    to solve with a per-message max delta. It ships OFF because it changes how trust/affection have
    behaved in every campaign to date; arm it per campaign with cfg['rel_delta_cap']."""
    try:
        nv = clamp(int(float(v)))
    except (TypeError, ValueError):
        return cur
    if cap and isinstance(cur, (int, float)) and not isinstance(cur, bool):
        nv = max(int(cur) - cap, min(int(cur) + cap, nv))
    return nv

# Waiting/observing openers — a plan revision made ONLY of these is a collapse (see guard below).
_PLAN_PASSIVE_RE = re.compile(r'^\s*(รอ|สังเกต|เฝ้า|ระวัง|ดูท่าที|ติดตาม|จับตา|awaits?|waits?|observes?|watch)')

PLAN_MIN_STEPS       = 2   # an arc needs somewhere to GO; a one-step "plan" is the goal restated
PLAN_BLOCKED_GIVE_UP = 3   # consecutive blocked reports before the arc is abandoned
# ③ a revision reason must be a clause, not a word. 🩸 First set to 12 and it rejected "ยานถูกยึด" —
# nine characters, and about as concrete a reason as a story can give. Thai says in nine characters
# what English needs twenty-five for, so a length threshold tuned by eye on English prose throws away
# good Thai answers. 8 keeps "เปลี่ยน" (7) out and lets "ยานถูกยึด" (9) through, and the guard that
# does the real work is the other half anyway: a reason that merely restates the step it replaces.
PLAN_REASON_MIN      = 8
# ④ เจ้านายเคาะ 2026-08-22: *"แผนรองเก็บ ~5 เรื่อง ของใหม่ดันเข้าหน้า ตัวท้ายหลุดออกเอง"* —
# a QUEUE, not a list, and deliberately NOT a timer. A timer has to guess when an errand stops
# mattering; a queue lets the newest thing answer that by arriving, which is the same question
# without the guess. Raised 3→5 because the queue only works if there is somewhere to queue.
# ⑤ เจ้านายเคาะ 2026-08-29 (tasklane P1): 5 → 10. Measured first, because a cap nobody touches is
# not a squeeze: across 3,111 snapshot rows the queue held 0 items 62.5% of the time and 1 item
# 30.2%, and reached 5 in only 2% — so raising this ALONE changes nothing. It is raised anyway
# because P4 is about to start feeding the queue and the drawer below must exist before it does.
TODO_MAX             = 10  # short-term items kept per NPC (a queue: newest in front, oldest falls off)
# 🔑 What goes into a PROMPT is a different question from what the queue can HOLD, and conflating
# them is how a storage change doubles the token bill in silence. The two prompt sites used to read
# TODO_MAX, so 5→10 would have grown both the moment P4 filled a queue. Named separately, the cap
# is free to grow while the bill stays where it was measured (npc_labels ≈ 20,472 ch, 2026-08-29).
TODO_PROMPT_MAX      = 5   # how many queued items are NAMED in a prompt (cost, not storage)
NPC_WHERE_CHARS      = 60  # P5 · a place name on the card, not a paragraph
TODO_CHARS           = 100

# Per-step size, reusing the labels the model already fills reliably on the clock (action_scale:
# beat 17/17 turns). It answers ONE question the engine needs: is this step gated by OPPORTUNITY
# (a line of dialogue, a quick move — completable any turn the NPC is in scene) or by TIME (work
# that takes hours no matter who is standing there)? A "task" cannot honestly finish inside one
# exchange, so the engine holds it until enough in-game time has actually passed.
_PLAN_SCALES = ("beat", "task", "long")
_PLAN_SCALE_ALIAS = {"quick": "beat", "short": "beat", "medium": "task", "extended": "long"}

def _plan_scale_of(v) -> str:
    s = str(v or "").strip().lower()
    s = _PLAN_SCALE_ALIAS.get(s, s)
    return s if s in _PLAN_SCALES else "beat"

# เพดานของ `min` ต่อขั้น — ไม่ใช่ความเห็น: เกินนี้คือโมเดลตอบหน่วยผิด (วินาที/ชั่วโมงเป็นนาที)
# หรือเดามั่ว ไม่ใช่ขั้นตอนที่คนหนึ่งคนทำ. 3 วันในเกม = ยาวกว่าทุกขั้นที่เคยเห็นในเซฟจริงมาก
PLAN_STEP_MIN_CAP = 3 * 1440

def _plan_min_of(v):
    """`min` ต่อขั้น (นาทีในเกม) — None เมื่อโมเดลไม่ได้ตอบ หรือตอบมาเป็นค่าที่อ่านไม่ได้.

    🔑🔑 **None ไม่ใช่ 0** และนี่คือทั้งหมดของความปลอดภัยของ P2: ขั้นที่ไม่มีงบ = *ยังไม่เคยถูกถาม*
       ⇒ ประพฤติเหมือนเดิมทุกประการ (ประตูขนาดเดิมทำงาน · ไม่มีพื้นเวลา). ถ้าคืน 0 แทน แผนเก่า
       22 ใบที่มีอยู่จริงจะเดินเองทันทีที่โค้ดนี้ลง — บทเรียน `calendar_declare`: *ฟิลด์ว่างในเซฟเก่า
       = "ยังไม่เคยถูกถาม" ไม่ใช่ "ยังไม่เคยทำ"*"""
    if isinstance(v, bool) or v is None:
        return None
    try:    n = int(v)
    except (TypeError, ValueError): return None
    if n <= 0:
        return None                     # 0 = "ตีราคาไม่ได้" ตามที่พรอมต์บอกให้ตอบ ไม่ใช่ "ทันที"
    return min(n, PLAN_STEP_MIN_CAP)

def _plan_steps(raw) -> tuple:
    """Normalize a model-sent plan array → (steps, meta).

    Accepts either plain strings (the original shape, still valid) or objects
    {step, scale, waits_for, min} — the tiering pass 2026-07-28 added scale/waits_for, and P2 of
    2026-09-03-countdown added `min` (in-game minutes this step is expected to take). A model that
    ignores any of them simply lands on the older behaviour."""
    if not isinstance(raw, list):
        return [], []
    steps, meta = [], []
    for item in raw:
        if isinstance(item, dict):
            txt = str(item.get("step") or item.get("text") or "").strip()
            m = {"scale": _plan_scale_of(item.get("scale") or item.get("step_scale")),
                 "waits_for": str(item.get("waits_for") or "").strip()[:120]}
            _mn = _plan_min_of(item.get("min"))
            if _mn is not None:
                m["min"] = _mn          # เขียนคีย์เฉพาะตอนที่มีคำตอบจริง — ว่าง ≠ ศูนย์
        else:
            txt, m = str(item or "").strip(), {"scale": "beat", "waits_for": ""}
        if not txt:
            continue
        steps.append(txt[:140]); meta.append(m)
        if len(steps) >= 5:
            break
    return steps, meta

PLAN_DONE_KEEP = 3    # ร่องรอยกี่ใบล่าสุด — พอให้ลิ้นชักเล่าที่มา ไม่พอให้พรอมต์อ้วน

def _retire_plan(prof: dict, steps: list, turn: int, now_min: int, why: str, step: int = -1):
    """ปลดระวางแผนทั้งใบ — และ **ทิ้งร่องรอยไว้** ก่อนลบ.

    🩸🩸 R1 (2026-09-03-countdown): เดิมตรงนี้เขียน `prof["plan"] = []` เฉย ๆ. grep ทั้งเครื่องหา
       `plan_done|plan_log|plan_history` ได้ **0 ผลลัพธ์** ⇒ แผนที่ตัวละครเดินจนจบ *หายไปไม่เหลือ
       อะไรเลย* และบนจอผู้เล่นเห็นเป็น "รีเซ็ต" หรือ "ค้าง". วัดจากสแนปช็อตจริง: เกิดขึ้น **อย่างน้อย
       15 ครั้ง** (เท่าที่วงแหวน 100 เทิร์นเหลือให้ดู) — `phritsapha` คนเดียวสามครั้ง.
    🔑 นี่ไม่ใช่ "เลขคู่ขนาน" ที่กฎห้าม: อาร์คที่จบไปแล้ว **อนุมานจากอะไรไม่ได้อีกเลย** — มันถูกลบ
       ทิ้ง ไม่ได้ถูกคำนวณ. กฎนั้นห้ามเก็บค่าที่ยัง derive ได้ ไม่ได้ห้ามจดสิ่งที่เกิดขึ้น
    ⚠️ ตัดจำนวนใบ (PLAN_DONE_KEEP) และตัดความยาวข้อความ — ร่องรอยที่โตไม่มีเพดานคือพรอมต์ที่โต
       ไม่มีเพดาน (บทเรียน menu_speed: ต้นทุนที่โตตามข้อมูลสะสม)"""
    _steps = [str(s)[:60] for s in (steps or []) if str(s).strip()][:4]
    if _steps:
        _log = [x for x in (prof.get("plan_done") or []) if isinstance(x, dict)]
        _log.append({"steps": _steps, "why": why, "turn": int(turn),
                     "clock": int(now_min),
                     **({"stopped_at": int(step) + 1} if why != "finished" and step >= 0 else {})})
        prof["plan_done"] = _log[-PLAN_DONE_KEEP:]
    prof["plan"] = []
    prof["plan_meta"] = []
    prof["plan_step"] = 0

def plan_budget_of(prof: dict) -> int:
    """งบของ *ทั้งแผน* (นาทีในเกม) — คำนวณสดจากขั้นที่มีงบ · 0 เมื่อยังไม่มีขั้นไหนถูกตีราคาเลย.

    🔑 แทน `plan_budget` ที่เคยถูกเก็บลงการ์ด: ค่าที่อนุมานได้ ห้ามเก็บเป็นเลขคู่ขนาน — ไม่งั้น
       แผนที่ถูกแก้ทีละขั้นจะทิ้งงบรวมเก่าไว้ให้ขัดกับตัวเองเงียบ ๆ"""
    meta = prof.get("plan_meta")
    if not isinstance(meta, list):
        return 0
    return sum(v for v in (_plan_min_of((m or {}).get("min")) for m in meta if isinstance(m, dict))
               if v is not None)

def _plan_meta_at(prof: dict, i: int) -> dict:
    """Meta for step i, tolerant of a plan stored before plan_meta existed."""
    meta = prof.get("plan_meta")
    if isinstance(meta, list) and 0 <= i < len(meta) and isinstance(meta[i], dict):
        return meta[i]
    return {"scale": "beat", "waits_for": ""}

# The short-term tier: things this character is occupied with right now. Free-form and rewritten at
# will — unlike the arc it is MEANT to churn, and it may be plain routine unrelated to the NPC's
# goal (measured live: given only an arc slot, the model fills it with a shopkeeper's daily routine
# instead of the scheme it was given). Having somewhere to put an occupation is what stops an NPC
# standing around waiting to be addressed.
#
# 🪦 `_plan_todo()` ถูกแทนที่ด้วย `_todo_intake()` ข้างล่าง (2026-08-29-tasklane P1) — ตัวเดิมคืน
#    *ข้อความอย่างเดียว* ซึ่งพอใบงานเริ่มมีสถานะ/งบ/ขั้นตอน มันก็ทิ้งของพวกนั้นทิ้งเงียบ ๆ ทุกใบ

# ═══ ลู่งานของ NPC · P1 — งานหนึ่งใบเลิกเป็นสตริงเปล่า (2026-08-29-tasklane) ══════════════════
# โจทย์ของเจ้านาย: *"ตัวละครทำตามแผนเสร็จแล้ว ไม่มีตัวอะไรคอยตรวจสอบว่ามันเสร็จแล้วจริงไหมหรือ
# บันทึกว่าเสร็จแล้ว ทำให้ตัวละครวนงานซ้ำแล้วซ้ำเล่าหลายวัน"* — ชั้นนี้คือ *ที่เก็บคำตอบ* ของโจทย์นั้น
# ส่วนตัวที่เดินนาฬิกาอยู่ P2 และตัวที่ให้ AI ตอบอยู่ P3.
#
# 🔑🔑 ทำไม `todo` ยังเป็นลิสต์ *สตริง* ทั้งที่ใบงานต้องมีสถานะ/งบ/ขั้นตอน:
#   มีคนอ่าน `prof["todo"]` เป็นสตริงอยู่ 10 จุด และสองจุดในนั้นคือ `" / ".join(_td)` กับ
#   `str(_td[0])` ที่ยิงตรงเข้าพรอมต์. เปลี่ยนรูปในที่ ⇒ `{'text': 'เตรียมอาหารเย็น', 'state': ...}`
#   จะไหลเข้าพรอมต์ผู้เล่า **โดยไม่มีใครพัง ไม่มีเทสแดง** — รอยเดียวกับ *"ประตูชั้นนอกไม่รู้จักช่องใหม่"*
#   ที่มิเตอร์ NPC เคยเจอ. ⇒ เก็บของใหม่ไว้ใน **ตารางข้าง** แทน ซึ่งเป็นรูปที่โปรเจกต์นี้ใช้อยู่แล้ว
#   กับ `plan` / `plan_meta`.
#
# 🔑 และตารางข้างนี้ **คีย์ด้วยข้อความ ไม่ใช่ดัชนี** ต่างจาก `plan_meta` โดยตั้งใจ: คิว todo ถูกจัด
#   ลำดับใหม่ทุกเทิร์นด้วยตรรกะที่ทำงานบน *ข้อความ* ล้วน (`_q = ใหม่ + [เก่าที่ไม่ซ้ำ]`) — ตาราง
#   ที่คีย์ด้วยดัชนีจะเลื่อนหลุดทุกครั้งที่มีของใหม่เข้าคิว และมันจะเลื่อนแบบ*เงียบ ๆ* (ใบ A ได้งบของ
#   ใบ B). คีย์ด้วยข้อความรอดจากตรรกะเดิมโดยไม่ต้องแก้มันสักบรรทัด.
#
# ⚠️ ไม่มีเอนทรีในตาราง = **"ยังไม่เคยถูกถาม" ไม่ใช่ "ยังไม่เคยทำ"** (บทเรียน caldeclare: ฟิลด์ว่าง
#   ในเซฟเก่าเกือบทำให้ถอยเวลาทั้งแคมเปญ). ใบที่ไม่มีเอนทรีจึงตกลงมาที่ `doing` = พฤติกรรมวันนี้เป๊ะ
#   — P1 เพิ่ม *ที่เก็บ* อย่างเดียว ไม่เปลี่ยนพฤติกรรมสักอย่าง. ส่วนกฎ *"เงียบ = ไม่ขยับ"* ที่เจ้านาย
#   เคาะ ทำงานตอน P3: โมเดลไม่พูดถึงใบไหน ใบนั้นก็ไม่ถูกเขียนทับ สถานะเดิมค้างอยู่เอง.
TODO_STATES     = ("doing", "hold", "drop")
_TODO_STATE_ALIAS = {"ทำอยู่": "doing", "กำลังทำ": "doing", "active": "doing", "working": "doing",
                     "หยุด": "hold", "พัก": "hold", "พักไว้": "hold", "paused": "hold", "wait": "hold",
                     "ยกเลิก": "drop", "ล้มเลิก": "drop", "cancel": "drop", "blocked": "drop"}
TODO_LOG_KEEP   = 40   # ลิ้นชัก "ทำเสร็จแล้ว" — ของถาวร ให้ recall ค้นย้อนเจอ (P7)
TODO_SPILL_KEEP = 20   # ลิ้นชักงานล้น — "ลืมไม่ได้หมายความว่าหาย แค่หาที่เก็บให้"
TODO_STEP_MAX   = 6    # ขั้นตอนต่อใบ · กางเฉพาะใบที่ถูกเลือกมาทำ (P3)
TODO_REASON_CHARS = 120

def _todo_key(text) -> str:
    """คีย์ของใบงาน — ข้อความที่ตัดช่องว่างซ้ำและตัดความยาวแล้ว. ใช้ `_norm_name` ไม่ได้เพราะมันตัด
    ของที่แยกงานคนละใบออกจากกัน; ที่ต้องการคือ *ข้อความเดิม* ที่ทนการเว้นวรรคต่างกันเท่านั้น."""
    return " ".join(str(text or "").split())[:TODO_CHARS]

def _todo_state_of(v) -> str:
    s = str(v or "").strip().lower()
    s = H._TODO_STATE_ALIAS.get(s, H._TODO_STATE_ALIAS.get(str(v or "").strip(), s))
    return s if s in TODO_STATES else "doing"

def _todo_steps(raw) -> list:
    """ขั้นตอนของใบที่กำลังทำ → [{step, min}]. ทนทั้ง ["ตรวจสอบ"] และ [{"step":..,"min":60}]
    ด้วยเหตุผลเดียวกับ `_plan_steps` — โมเดลที่ไม่กรอกนาทีลงมาที่ 0 = "ยังไม่ประเมิน" ไม่ใช่ "0 นาที"."""
    if isinstance(raw, str):
        raw = [raw] if raw.strip() else []
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw:
        if isinstance(item, dict):
            txt = str(item.get("step") or item.get("text") or "").strip()
            try:
                mins = max(0, int(item.get("min") or item.get("minutes") or 0))
            except (TypeError, ValueError):
                mins = 0
        else:
            txt, mins = str(item or "").strip(), 0
        if not txt:
            continue
        out.append({"step": txt[:TODO_CHARS], "min": mins})
        if len(out) >= TODO_STEP_MAX:
            break
    return out

def _todo_meta_new(**kw) -> dict:
    """ใบงานหนึ่งใบ. `clock` เป็นของ *เครื่อง* ล้วน — โมเดลประเมิน `budget`/`steps[].min` ครั้งเดียว
    ตอนกาง จากนั้นเครื่องเดินนาฬิกาเอง (กฎแม่: engine เป็นเจ้าของอัตรา โมเดลส่งแค่ป้าย)."""
    m = {"state": "doing",   # doing | hold | drop
         "rank": 0,          # ลำดับที่ AI จัด (0 = ยังไม่จัด)
         "budget": 0,        # นาทีที่ AI ประเมินให้ทั้งใบ (0 = ยังไม่ประเมิน)
         "steps": [],        # [{step, min}] · กางเฉพาะใบที่ถูกเลือกมาทำ
         "step_i": 0,        # ขั้นที่กำลังทำอยู่
         "clock": 0,         # นาทีที่ *เครื่อง* หักไปแล้วกับขั้นปัจจุบัน
         "reason": "",       # เหตุผลตอน drop — และเหตุผลนี้แตกงานใหม่ได้ (P5)
         "blocked_by": "",   # ใบที่ต้องเสร็จก่อน · รูปเดียวกับ `waits_for` ของชั้น plan
         "asked": False,     # เคยมี AI ตอบเรื่องใบนี้หรือยัง (≠ "ยังไม่เคยทำ")
         "src": ""}          # P4 · ใบนี้มาจากไหน: "" = ฉาก/โมเดล · "routine" = เครื่องหว่านจากกิจวัตร
                             #     🔑 เก็บ *ที่มา* ไม่ใช่ *คำสั่ง* — ใช้เป็นบริบทฝั่งลบให้ผู้เขียนแผน
                             #     (กิจวัตรของเขาคืออันนี้ ⇒ แผนต้องเป็นอย่างอื่น) ไม่ได้ใช้ห้ามอะไร
    for k, v in kw.items():
        if k in m:
            m[k] = v
    return m

def _todo_meta_clean(raw) -> dict:
    """อ่านเอนทรีที่อยู่บนดิสก์ให้กลับมาเป็นรูปที่รับประกันได้ — เซฟเก่าไม่มีคีย์ไหนเลยก็ได้ค่าตั้งต้น."""
    if not isinstance(raw, dict):
        return _todo_meta_new()
    def _int(v, lo=0):
        try:
            return max(lo, int(v or 0))
        except (TypeError, ValueError):
            return lo
    return _todo_meta_new(state=_todo_state_of(raw.get("state")),
                          rank=_int(raw.get("rank")),
                          budget=_int(raw.get("budget")),
                          steps=_todo_steps(raw.get("steps")),
                          step_i=_int(raw.get("step_i")),
                          clock=_int(raw.get("clock")),
                          reason=str(raw.get("reason") or "")[:TODO_REASON_CHARS],
                          blocked_by=_todo_key(raw.get("blocked_by")),
                          asked=bool(raw.get("asked")),
                          src=str(raw.get("src") or "")[:16])

def npc_todo_now(prof: dict) -> str:
    """งานที่มือของคนนี้ *กำลังทำอยู่จริง* — ใบเดียวของทั้งระบบ. `""` เมื่อคิวว่าง.

    🩸🩸 P4 (2026-09-03-countdown): ก่อนหน้านี้คำถามนี้ถูกตอบด้วย **สามเส้นทางคนละเส้น**
       (`_away_cast` อ่าน `todo[0]` · `enrich_npc_profiles` อ่าน `todo[0]` · `[A:]` อีกทางหนึ่ง)
       และไม่มีใครเทียบกันเลย ⇒ ผู้เล่าได้ยินคนเดียวกันทำสองอย่างในเทิร์นเดียวกันได้
    🔑 **กรองสองชั้น แล้วค่อยหยิบใบแรก** — ไม่ใช่ "เจอเงื่อนไขไหนก่อนเอาอันนั้น":
       ① เหลือเฉพาะใบที่ `state == "doing"` ถ้ามี — มิเตอร์บอกว่านี่คือใบที่มือถืออยู่
          (วัดจริง: `todo[0]` ชี้ใบที่ถูกพักไว้ **58 จาก 81 ครั้ง = 71.6%**)
       ② ในกองที่เหลือ ตัดใบที่ *เครื่องหว่านจากกิจวัตร* ออกถ้ายังมีใบอื่น — ของที่ *ฉาก* ให้มา
          ชนะของที่เครื่องเดาให้เสมอ
       ③ หยิบใบแรกที่เหลือ — การ์ดที่ยังไม่มีมิเตอร์เลย (ส่วนใหญ่ของระบบ) ได้คำตอบเดิมเป๊ะ
    🩸 ร่างแรกเขียนเป็น "ถ้าเจอ doing ให้คืนเลย" ซึ่ง **ไม่ทำงาน**: `state` ตั้งต้นของทุกใบคือ
       `"doing"` อยู่แล้ว ⇒ ใบกิจวัตรที่นั่งหัวคิวก็เป็น doing และถูกคืนก่อนของฉากทุกครั้ง.
       กฎที่ดูถูกบนกระดาษ แต่ค่าตั้งต้นของข้อมูลจริงทำให้มันไม่มีผล — เทสเป็นคนจับได้
    ⛔ ไม่ยืมยามของลู่ `plan` มาใช้ที่นี่ — สองลู่ตอบคนละคำถาม (`plan` = อาร์คของเขา ·
       `todo` = มือของเขาตอนนี้) และการรวมยามคือวิธีที่ลู่หนึ่งพังเงียบไปกับอีกลู่"""
    if not isinstance(prof, dict):
        return ""
    td = [str(t).strip() for t in (prof.get("todo") or []) if str(t).strip()]
    if not td:
        return ""
    meta = prof.get("todo_meta")
    meta = meta if isinstance(meta, dict) else {}
    cand = [t for t in td if str((meta.get(t) or {}).get("state") or "") == "doing"] or td
    own = [t for t in cand if str((meta.get(t) or {}).get("src") or "") != "routine"]
    return (own or cand)[0]


def _todo_cost(meta: dict, flat: int) -> int:
    """ราคาของใบหนึ่งใบ เป็นนาทีในเกม.

    ลำดับที่เชื่อ: ผลรวมขั้นตอนที่ AI แตกไว้ → งบทั้งใบที่ AI ประเมิน → **ราคาเหมา** ของเครื่อง.
    ราคาเหมา (`npc_todo_min` = 120) เป็นการเดาที่ใช้กับทุกงานเท่ากันมาตลอด — *"เตรียมอาหารเย็น"*
    กับ *"ซ่อมห้องเครื่องยาน"* ราคาเท่ากันเป๊ะ. มันยังอยู่เพราะต้องมีคำตอบให้ใบที่ **ยังไม่เคยถูกถาม**
    (การ์ดจริง 108 ใบบนดิสก์วันนี้ ไม่มีใบไหนมีงบสักใบ) ไม่ใช่เพราะมันถูก."""
    steps = meta.get("steps") or []
    tot   = sum(int(x.get("min") or 0) for x in steps if isinstance(x, dict))
    if tot > 0:
        return tot
    if int(meta.get("budget") or 0) > 0:
        return int(meta["budget"])
    return max(1, int(flat or 1))

def _todo_meta_at(prof: dict, text) -> dict:
    """เอนทรีของใบนี้ · ไม่มี = ใบที่ยังไม่เคยถูกถาม ⇒ ค่าตั้งต้น (พฤติกรรมเดิมของเครื่องเป๊ะ)."""
    tbl = (prof or {}).get("todo_meta")
    if isinstance(tbl, dict):
        got = tbl.get(_todo_key(text))
        if isinstance(got, dict):
            return _todo_meta_clean(got)
    return _todo_meta_new()

def _todo_meta_set(prof: dict, text, meta: dict) -> None:
    tbl = prof.get("todo_meta")
    if not isinstance(tbl, dict):
        tbl = {}
    tbl[_todo_key(text)] = _todo_meta_clean(meta)
    prof["todo_meta"] = tbl

def _todo_meta_sync(prof: dict) -> None:
    """ทิ้งเอนทรีที่ไม่มีใบคู่ในคิวแล้ว. ต้องเรียก *หลัง* ทุกครั้งที่ `todo` ถูกเขียน ไม่งั้นตารางข้าง
    จะโตไปเรื่อย ๆ และงานที่ชื่อซ้ำกับของเก่าจะรับงบของศพมาใช้."""
    tbl = prof.get("todo_meta")
    if not isinstance(tbl, dict):
        if tbl is not None:
            prof.pop("todo_meta", None)
        return
    live = {_todo_key(t) for t in (prof.get("todo") or []) if _todo_key(t)}
    keep = {k: v for k, v in tbl.items() if k in live}
    if keep:
        prof["todo_meta"] = keep
    else:
        prof.pop("todo_meta", None)

def _todo_stamp(index: dict, turn) -> dict:
    """ประทับ **วัน/เวลาในเกม** ไม่ใช่เลขเทิร์น — บทเรียน routine_lane: หน้าต่างที่นับเทิร์นตอบคำถาม
    ของเวลาโลกไม่ได้. เลขเทิร์นติดไปด้วยเพราะ recall ใช้มันหาที่อยู่ในไทม์ไลน์ (P7)."""
    idx = index or {}
    return {"day": H.clock_day(idx), "clock": H.clock_minutes(idx), "turn": int(turn or 0)}

def _todo_file_done(prof: dict, texts, index: dict, turn, how: str) -> int:
    """ลิ้นชัก **ทำเสร็จแล้ว** — ของถาวร ประทับวัน/เวลาในเกม ให้ recall ค้นย้อนเจอเอง (P7).

    ⚠️ คนละใบกับ `todo_done` ที่มีอยู่เดิม และตั้งใจให้คนละใบ: `todo_done` แปลว่า *"เสร็จตอนคุณ
    ไม่อยู่"* — เป็น **ข่าวที่ต้องเล่า** ที่ `enrich_npc_profiles` ยื่นให้ผู้เล่าแล้ว `apply_npcs` ล้างทิ้ง
    ทันทีที่ตัวละครกลับมาอยู่ในฉาก. ลิ้นชักนี้แปลว่า *"เคยทำสำเร็จเมื่อวันที่เท่าไหร่"* — ไม่มีวันถูกล้าง
    และไม่มีใครประกาศมัน. เอาสองอย่างนี้รวมกันเมื่อไหร่ ผู้เล่าจะประกาศงานเก่าซ้ำไปตลอดกาล."""
    add = [_todo_key(t) for t in (texts or []) if _todo_key(t)]
    if not add:
        return 0
    log = [x for x in (prof.get("todo_log") or []) if isinstance(x, dict) and x.get("text")]
    stamp = H._todo_stamp(index, turn)
    for t in add:
        log.append({"text": t, "how": str(how or "")[:24], **stamp})
    prof["todo_log"] = log[-TODO_LOG_KEEP:]
    return len(add)

def _todo_file_spill(prof: dict, texts, index: dict, turn) -> int:
    """ลิ้นชักงานล้น. เจ้านาย: *"ลืมไม่ได้หมายความว่าหาย แค่หาที่เก็บให้ เผื่อระบบย้อนไปเจอจะได้ยกมา"*
    — ก่อนหน้านี้ใบที่หลุดท้ายคิวหายไปเฉย ๆ เพราะ `_q[:TODO_MAX]` ตัดทิ้งโดยไม่มีใครรับ."""
    add = [_todo_key(t) for t in (texts or []) if _todo_key(t)]
    if not add:
        return 0
    spill = [x for x in (prof.get("todo_spill") or []) if isinstance(x, dict) and x.get("text")]
    stamp = H._todo_stamp(index, turn)
    seen  = {x.get("text") for x in spill}
    for t in add:
        if t not in seen:
            spill.append({"text": t, **stamp})
            seen.add(t)
    prof["todo_spill"] = spill[-TODO_SPILL_KEEP:]
    return len(add)

def _todo_intake(raw) -> tuple:
    """คิวที่โมเดลส่งมา → (ข้อความ, เอนทรี). **ทนสามรูป** และสามรูปนี้ไม่ใช่การเผื่อเหนียว:

      ① `["ก", "ข"]`  — รูปที่อยู่ในเซฟจริง *ทุกใบ* วันนี้
      ② `"ก"`         — v4-flash เขียนช่องนี้เป็นสตริงเดี่ยว **12 จาก 12 โปรไฟล์** ที่วัดสด
      ③ `[{...}]`     — รูปใหม่ที่ P3 จะขอ (state/rank/budget/steps)

    ตัวอ่านที่รับรูปเดียวจะทิ้งของอีกสองรูป **เงียบ ๆ** ซึ่งเป็นสิ่งที่เคยเกิดมาแล้วกับรูป ②."""
    if isinstance(raw, str):
        raw = [raw] if raw.strip() else []
    if not isinstance(raw, list):
        return [], []
    texts, metas = [], []
    for item in raw:
        if isinstance(item, dict):
            txt = _todo_key(item.get("text") or item.get("task") or item.get("todo") or "")
            if not txt:
                continue
            metas.append(_todo_meta_clean({**item, "asked": True}))
        else:
            txt = _todo_key(item)
            if not txt:
                continue
            metas.append(None)          # None = ไม่ได้ตอบอะไรเรื่องใบนี้ ⇒ ห้ามทับของเดิม
        texts.append(txt)
        if len(texts) >= H.TODO_MAX:
            break
    return texts, metas


# ─── Who is actually IN THE ROOM (เจ้านายเคาะ 2026-08-09) ─────────────────────────────────────────
# The bug this closes: `last_seen_turn` was stamped for every profile the Auditor emitted, and the
# drawer read that as presence. But the prompt ASKS for rows that have nothing to do with being
# there — an NPC the player merely NAMES, and (via the TIME_GAP/NPCBeat nudge the engine itself
# sends) an NPC whose plan moved OFFSCREEN. Measured on the real save: `paul-warkner`, written into
# 136 turns, was un-named by narration OR input in 29 of them while the story had him stuck on
# floor 5 — and the drawer called him present in every one.
#
# 🔑 Emitting a row means TRACKED. `present` means IN THE ROOM. They are now two fields.
#
# What was tried and rejected: inferring presence from the narration text. Measured on the same
# save, of the 120 turns whose prose types the word "พอล", 41 (34%) are turns he is not in — prose
# names absent people constantly ("...พอล..." called out to a husband who is not there; "เสียงฝีเท้า
# ของพอลที่เดินห่างออกไป" as he leaves). Name-in-text is evidence of being MENTIONED, which is the
# very thing this fix exists to stop counting. So nothing here reads prose.
PRESENT_TRUE = ("true", "yes", "1", "y", "present", "in_scene", "here")

def presence_reported(profs: list) -> bool:
    """Did the Auditor answer the presence question AT ALL this turn?

    This is the safety net, and it is deliberately a MEASUREMENT rather than a guess. A model that
    has never heard of the field says nothing on every row; a model that knows it and judges someone
    absent says nothing on THAT row. Those two look identical one row at a time and are opposites at
    the batch level, so the batch is where they are told apart:

      · no row carries the key  → the field is not being answered → fall back to the old behaviour
        (a row means present), so an older/quieter model loses nothing and nothing regresses;
      · any row carries it      → the field IS being answered → silence on a row is an answer too,
        and that row simply does not renew its presence.

    The upshot is that this switches itself on the first turn a model starts filling the field in,
    with no flag to set and no way to end up with an empty cast panel because a model went quiet."""
    return any(isinstance(p, dict) and p.get("present") is not None for p in (profs or []))

def _near_keys(pos_with) -> set:
    """`appearance_updates.position_with` → normalized lookup keys.

    Its own prompt defines it as "who is inside touching distance THIS turn", re-sent every turn it
    holds and emptied the turn the PC is left alone — i.e. a per-turn physical report, from the same
    response, about the same question. It lives in Auditor/Core, so it is answered in an ordinary
    campaign with no layers switched on, which is why it is usable here at all."""
    if not isinstance(pos_with, (list, tuple)):
        return set()
    return {k for k in (_norm_name(x) for x in pos_with) if k}

def row_present(n: dict, nid: str, reported: bool, near: set) -> bool:
    """Is THIS character in the room this turn?

    `near` may only ever turn a false into a true, never the other way. Touching distance is a
    concrete physical claim and outranks a blank; and keeping the corroboration one-directional is
    what stops a second signal from becoming a second way to be wrong — the failure mode being
    designed out is a character wrongly called PRESENT, so no input here is allowed to add one."""
    v = n.get("present") if isinstance(n, dict) else None
    if isinstance(v, bool):
        got = v
    elif isinstance(v, (int, float)) and not isinstance(v, bool):
        got = bool(v)
    elif isinstance(v, str) and v.strip():
        got = v.strip().lower() in PRESENT_TRUE
    else:
        got = not reported          # unanswered: old behaviour, or "no renewal" once the field is live
    if got:
        return True
    for k in (nid, (n or {}).get("name"), (n or {}).get("descriptor")):
        if _norm_name(k) and _norm_name(k) in near:
            return True
    return False

def apply_npcs(npcs: list, db: Path, turn: int, frozen: bool = False, pos_with=None):
    """Persist NPCs permanently (merge, never delete). name_known is sticky; knowledge = the NPC's current limited memory, which the Auditor may shrink (in-world forgetting). The permanent .txt/JSON log keeps the full truth.

    frozen=True (paused character authoring, or before the game starts) means no scene happened, so
    plan_progress is ignored — the same freeze the clock takes on those turns. Writing/revising a
    plan still works: that IS the player editing their cast. It also means nobody BECAME present:
    authoring a character is not walking into the room, so a frozen turn renews `last_row_turn` and
    leaves `last_seen_turn`/`away_clock` alone.

    TWO turn stamps, and the split is the whole point (2026-08-09):
      · `last_row_turn`  — the Auditor wrote about this character this turn. Bookkeeping: it is what
        keeps someone inside the prompt's working set (relevant_npcs) whether or not they are here,
        which is exactly what an offscreen character with a live agenda needs.
      · `last_seen_turn` — this character was IN THE ROOM this turn. Presence: the drawer, the
        minutes two people spend together, and the offscreen-errand clock all hang off this one.
    Older saves carry only the second, so the first is seeded from it on first write."""
    if not npcs:
        return []
    base = db / "NPCs"
    idmap = _npc_identity_map(db)                 # resolve names → existing ids once (no duplicates)
    _reported = presence_reported(npcs)           # batch-level: is the field being answered at all?
    _near     = _near_keys(pos_with)
    returned  = []                                # RETURNED cues → the Narrator, via directors_briefing
    # In-game minutes since the campaign began. Runs BEFORE apply_date, so this is the clock as of
    # the START of this turn — consistent for every NPC in the batch, and the unit a task-sized
    # step is measured in. Turns are deliberately NOT used: a player can talk for forty of them
    # inside twenty in-game minutes, which is why the old turn-counted stall nudge was wrong.
    _idx = H.load_index(db)
    _now_min = absolute_minutes(_idx)
    _cfg_t = H.effective_cfg(H.load_cfg(), db)   # per-campaign: the mature switch + its whitelisted dials
    _scale_gate = {"beat": 0,
                   "task": int(_cfg_t.get("time_scale_task_min", 30) or 30),
                   "long": int(_cfg_t.get("time_scale_long_min", 90) or 90)}
    for n in npcs:
        if not isinstance(n, dict):
            continue
        nid = _resolve_npc_id(db, n.get("npc_id") or "", n.get("name") or "", n.get("descriptor") or "", idmap=idmap)
        if not nid:
            continue
        for _k in (n.get("name"), n.get("npc_id"), nid):   # register so later NPCs this batch dedup too
            _nk = _norm_name(_k)
            if _nk:
                idmap.setdefault(_nk, nid)
        folder = base / nid
        # อ่าน "เคยมีไหม" ก่อน mkdir — อีกบรรทัดเดียวคำตอบจะเป็นจริงเสมอ (ท่าเดียวกับ `existed`
        # ใน apply_char_build). ⚠️ เก็บเป็นฟิลด์จริง ไม่ใช่ค่าอนุมาน เพราะ "เกิดเทิร์นไหน"
        # อนุมานจากอะไรไม่ได้เลยสักทาง: last_seen/last_row/last_built ตอบคนละคำถาม และทุกตัว
        # ถูกประทับใหม่ทุกเทิร์น ⇒ กฎ "ค่าที่อนุมานได้ห้ามเก็บ" ไม่ครอบข้อนี้ (มันห้ามเลขคู่ขนาน
        # ไม่ได้ห้ามข้อมูลใหม่). ป้าย "ใหม่" บนจอหมดอายุเองจากเลขนี้ จึงไม่ต้องเก็บสถานะ "อ่านแล้ว".
        _born = not (folder / "Profile.json").is_file()
        folder.mkdir(parents=True, exist_ok=True)
        prof = H.load_json(folder / "Profile.json")
        if _born and not prof.get("born_turn"):
            prof["born_turn"] = int(turn)
        was_known = bool(prof.get("name_known")) and bool(prof.get("name"))
        # Were they already in the scene last turn? (read BEFORE last_seen_turn is restamped)
        was_present = int(prof.get("last_seen_turn", -9999) or -9999) >= turn - 1
        # …and are they in it NOW. A frozen turn has no scene to be in, so it cannot answer yes.
        is_present = (not frozen) and row_present(n, nid, _reported, _near)
        # Walking back IN is the one moment the frozen half has to be settled, so it gets a cue.
        # Read here, before away_clock is restamped, because a moment later the answer is zero.
        if is_present and not H.in_scene_during(prof, turn - 1):
            _aw   = H._away_minutes(prof, _now_min)
            _done = [str(t) for t in (prof.get("todo_done") or []) if str(t).strip()]
            _busy = [str(t) for t in (prof.get("todo") or []) if str(t).strip()]
            if _aw:                            # None = never recorded here; 0 = no story time passed
                _bits = [H._npc_display(db, nid), f"away:{H.fmt_away(_aw)}"]
                if _done: _bits.append("did:" + " / ".join(_done[:TODO_DONE_KEEP]))
                if _busy: _bits.append("busy:" + _busy[0])
                returned.append(
                    "RETURNED[" + "|".join(_bits) + "] — they are back in the scene after that much "
                    "STORY time away, and nothing about them was moved while they were gone: the "
                    "engine deliberately froze this character rather than grinding their state "
                    "forward offscreen. Read what the gap did to them from the time itself and what "
                    "they were doing with it — tiredness, dirt, what they are carrying, what they "
                    "now know, how the wait sits between them and the PC — and show it in how they "
                    "come back in. Do NOT play them as though they never left, and do NOT narrate "
                    "the gap as a blank; and do not invent a dramatic event to fill it either.")
        prof.update({
            "npc_id":     nid,
            "name":       prof["name"] if was_known else (n.get("name") or prof.get("name", "")),
            "descriptor": n.get("descriptor", prof.get("descriptor", "")),
            "name_known": was_known or bool(n.get("name_known")),
            "mood":       n.get("mood", prof.get("mood", "")),
            "goal":       n.get("goal", prof.get("goal", "")),
            "intent":     n.get("intent", ""),
            "knowledge":  n.get("knowledge", prof.get("knowledge", "")),
            "last_row_turn": turn,
        })
        # deadstate: ข้อเสนอความตายที่รอคนยืนยัน. เก็บ *ใบแรก* ไว้ ไม่ทับด้วยใบหลัง — เทิร์นที่เขาตาย
        # คือเทิร์นที่ถูก และถ้าโมเดลรายงานซ้ำอีกสามเทิร์นถัดมา วันตายไม่ควรเลื่อนตาม
        # ⛔ ไม่มีทางไหนที่นี่เขียน `life_state` ได้ — ประตูเดียวคือ endpoint ของผู้เขียน
        _lp = n.get("life_pending")
        if isinstance(_lp, dict) and not prof.get("life_pending") and not H.is_dead_row(prof):
            prof["life_pending"] = _lp
        # 🔐 ตัวป้อนของเครื่อง ทางที่ ② — บทเล่าว่าเขาถูกบอก ⇒ เขาได้รหัส (2026-09-05)
        # 🔑 **เพิ่มอย่างเดียว ไม่ทับ** — ต่างจาก `knowledge` ข้างบนที่โมเดลเป็นเจ้าของทั้งก้อนและ
        #    เขียนทับทุกเทิร์น. ความลับเป็น *ทะเบียน*: เทิร์นที่โมเดลไม่ได้พูดถึงใคร ต้องไม่แปลว่า
        #    คนนั้นลืมทุกอย่าง ซึ่งคือสิ่งที่ `.update()` แบบ knowledge จะทำถ้าใช้รูปเดียวกัน
        # ⛔ กรองด้วยทะเบียนจริง: รหัสที่โมเดลปั้นขึ้นเอง (`s99`) ต้องไม่ลงดิสก์ ไม่ใช่ลงไปแล้วให้
        #    ยามฝั่งอ่านกรองทิ้งทุกเทิร์น — ของผิดที่นั่งอยู่ในข้อมูลจะถูกลอกต่อไปเรื่อย ๆ
        # ⛔ คนตายไม่รับความลับใหม่ (ยามใบเดียวกับ deadstate)
        _sl = n.get("secrets_learned")
        if isinstance(_sl, list) and _sl and not H.is_dead_row(prof):
            _ok  = H.secret_ids(db)
            _cur = H.row_secrets(prof)
            for _s in _sl:
                _s = str(_s).strip()
                if _s and _s in _ok and _s not in _cur:
                    _cur.append(_s)
            if _cur:
                prof["secrets_known"] = _cur
        # P5 · the card carries a place ONLY while its owner is not in the scene. The moment they
        # walk in, Geography is the answer and the stored copy is deleted rather than left to rot
        # into a contradiction — the same discipline `removed_at` follows when everything is back on.
        if is_present:
            prof.pop("where", None)
        elif str(n.get("where") or "").strip():
            prof["where"] = str(n["where"]).strip()[:NPC_WHERE_CHARS]
        # Seed the new stamp for a save written before the split, so a character the roster already
        # knows does not read as "never tracked" on the one turn the field appears.
        prof.setdefault("last_seen_turn", 0)
        if is_present:
            prof["last_seen_turn"] = turn
            # The in-game minute they were last in the room — the clock "ออกไปนานแค่ไหน" counts from.
            # Stamped here rather than in tick_bonds because that loop skips every character without
            # a deep bond row, and this has to work in a campaign with no layers turned on at all.
            prof["away_clock"] = _now_min
        # Per-NPC plan (free-will layer, 2026-07-23): a private 2-4 step agenda derived from the
        # NPC's established goal, persisted so intent can ENACT a step instead of re-deriving
        # "wait and see" every turn.
        #
        # Tiering pass 2026-07-28 — the model no longer sends plan_step. Measured across all 5 real
        # campaigns, EVERY stored NPC sat at step 0 forever: v4-flash re-sent a whole fresh array
        # each turn (sliding) instead of moving the index, so the arc never advanced. It now reports
        # a LABEL (plan_progress) and the ENGINE owns the index — the same "ask for a label, not a
        # number" lesson that fixed the game clock (action_minutes 0/22 → action_scale 17/17).
        # Unlike the clock there is deliberately NO back-compat on the old field: the model sends
        # plan_step=0 every turn, so honouring it would reset the engine's own progress each turn.
        stored_steps = prof.get("plan") or []
        # A legacy one-step plan ('หาทางกลับบ้าน' = the goal restated) counts as NO plan: it may be
        # replaced without a reason, so campaigns already carrying one heal themselves in play
        # instead of being locked to it by the overwrite guard below.
        has_plan = len(stored_steps) >= PLAN_MIN_STEPS
        _steps, _meta = _plan_steps(n.get("plan"))
        if _steps and _steps != stored_steps:
            # Degradation guard (observed live T36): nudged about a stalled step, the Auditor
            # "revised" a 3-step scheme down to the single step ['รอจังหวะที่เหมาะสม'] — an
            # all-waiting revision of an EXISTING plan is a collapse, not a plan. A first plan is
            # accepted even if passive: for a genuinely timid character something beats nothing.
            # A step that declares waits_for is a GATED step, not a collapsed one — "รอให้ยาม
            # เปลี่ยนกะ (จนกว่ากะดึกจะเริ่ม)" is patience with a trigger, which is exactly the
            # behaviour the old blanket ban on waiting steps made impossible to express.
            _passive = all(H._PLAN_PASSIVE_RE.match(s) and not _meta[i].get("waits_for")
                           for i, s in enumerate(_steps))
            ok = len(_steps) >= PLAN_MIN_STEPS
            _reason = str(n.get("plan_revise_reason") or "").strip()
            # ③ เจ้านายเคาะ: เกณฑ์เปลี่ยนแผนหลักเข้มขึ้น. A reason used to be any non-empty string the
            # model chose to type, which is a guard the writer grades itself on — measured, 10 of 13
            # arcs still sat on step 0, so nothing was stopping a quiet rewrite. It must now name
            # something CHECKABLE: a length that reads as a real clause, and not a restatement of the
            # step it is replacing. Cheap, but it is the difference between "state a reason" and
            # "type anything".
            _thin = len(_reason) < PLAN_REASON_MIN or any(
                _norm_name(_reason) and _norm_name(_reason) in _norm_name(x) for x in stored_steps)
            if has_plan and (_passive or not _reason or _thin):
                ok = False          # overwriting an established arc needs a stated reason — this is
            if ok:                  # the guard that closes the every-turn sliding rewrite
                prof["plan"]          = _steps
                prof["plan_meta"]     = _meta
                prof["plan_step"]     = 0
                prof["plan_step_turn"] = turn
                prof["plan_step_clock"] = _now_min
                prof["blocked_count"] = 0
                stored_steps, has_plan = _steps, True
        # Progress label → the engine moves the index. "hold" (and anything unrecognized, including
        # a missing label) is the safe default: nothing moves.
        _prog = "" if frozen else str(n.get("plan_progress") or "").strip().lower()
        # P2 (2026-09-03-countdown) · เคาน์ดาวน์ต่อขั้น. เดิมบล็อกนี้ทำงานเฉพาะตอนที่โมเดล *ตอบ*
        # (`if has_plan and _prog`) ⇒ เทิร์นที่ไม่มีป้ายเลย **1,714 ใบจาก 3,211** ไม่มีอะไรเกิดขึ้น
        # เลยแม้แต่การนับเวลา. ตอนนี้เข้ามาทุกเทิร์นที่การ์ดมีแผน เพราะ *เวลาเดินเองอยู่แล้ว*
        # ⛔ ยังไม่แตะ `frozen` — เทิร์นที่เครื่องหยุดเวลาไว้ ยังไม่นับอะไรทั้งนั้น
        if has_plan and not frozen:
            _cur   = max(0, min(int(prof.get("plan_step", 0) or 0), len(stored_steps) - 1))
            _cmeta = _plan_meta_at(prof, _cur)
            _spent = _now_min - int(prof.get("plan_step_clock", _now_min) or _now_min)
            # งบของขั้นนี้ — ตัวเดียวที่ตัดสินทั้งประตูและพื้น. `None` = โมเดลยังไม่เคยถูกถาม
            _budget = _plan_min_of(_cmeta.get("min"))
            # ประตู: เท่าไหร่ถึงจะ "เร็วเกินไป" สำหรับ advance ที่โมเดลรายงาน
            #   มีงบ  → ใช้งบนั้น (แทนประตูขนาดเดิม ซึ่งเป็นการเดาจากป้ายสามคำ)
            #   ไม่มี → ประตูขนาดเดิม ไม่เปลี่ยนพฤติกรรมของแผน 22 ใบที่มีอยู่ก่อนหน้านี้
            _gate = _budget if _budget is not None else _scale_gate.get(_cmeta.get("scale", "beat"), 0)

            def _step_forward():
                """เลื่อนไปขั้นถัดไป — หรือปลดระวางทั้งแผนเมื่อนี่คือขั้นสุดท้าย."""
                _nxt = _cur + 1
                if _nxt >= len(stored_steps):       # last step done → the arc is FINISHED; retire it
                    _retire_plan(prof, stored_steps, turn, _now_min, "finished")
                else:
                    prof["plan_step"] = _nxt
                prof["plan_step_turn"]  = turn
                prof["plan_step_clock"] = _now_min
                prof["blocked_count"]   = 0

            if _prog in ("advance", "advanced", "done", "complete", "completed"):
                # Size gate: a step the model itself sized as sustained work cannot be finished by
                # an exchange of dialogue. Below its in-game cost the advance is held, not lost —
                # the NPC keeps working and reports again once the story has actually spent the time.
                # 📊 วัดจริงก่อน P2: ประตูขนาดกลืน advance ไป **15 จาก 46 ใบที่วัดได้ = 32.6%** เพราะ
                #    มันตีราคาจากป้ายสามคำ ("task"=30น. เสมอ) แทนที่จะถามว่างานนี้ใช้เวลาเท่าไหร่จริง
                if _spent >= _gate:
                    _step_forward()
            elif _prog == "blocked":
                # Waiting for a declared trigger is NOT being blocked — a schemer biding their time
                # is the plan working as written, so a gated step never accumulates toward give-up.
                if not _cmeta.get("waits_for"):
                    _bc = int(prof.get("blocked_count", 0) or 0) + 1
                    prof["blocked_count"] = _bc
                    if _bc >= PLAN_BLOCKED_GIVE_UP:  # a plan that cannot move must be able to DIE,
                        _retire_plan(prof, stored_steps, turn, _now_min,  # otherwise it loops forever
                                     "gave_up", step=_cur)                # (the "แผนวน" symptom)
                        prof["plan_step_turn"]  = turn
                        prof["plan_step_clock"] = _now_min
                        prof["blocked_count"]   = 0
            elif _budget is not None and _spent >= _budget:
                # ⏳ **พื้นเวลา** — รูปที่เจ้านายเคาะ: *"เวลาต่อขั้น + เงื่อนไข อย่างใดอย่างหนึ่งถึงก่อน
                #    = เลื่อนขั้น"*. มาถึงตรงนี้แปลว่าโมเดลตอบ `hold` หรือไม่ตอบเลย ซึ่งวัดแล้วคือ
                #    **สามในสี่ของทุกใบ** (hold 1,371 + ไม่มีป้าย 1,714 : advance 120) ⇒ ก่อนหน้านี้
                #    แผนเดินได้ทางเดียวคือรอให้โมเดลอนุญาต และมันแทบไม่เคยอนุญาต.
                # 🔑 เวลาเป็น *พื้น* ไม่ใช่ *คู่แข่ง* ของเงื่อนไข: โมเดลยังเลื่อนขั้นได้เร็วกว่านี้เสมอ
                #    ด้วยการตอบ advance — พื้นแค่รับประกันว่ามันจะไม่ค้างตลอดกาล (บทเรียน narr_time:
                #    ตารางเป็นพื้น และโมเดลตอบสั้นกว่าตาราง 0%)
                # ⛔ `blocked` ไม่ตกมาถึงตรงนี้ — เรื่องที่ *บอกว่าติด* คือสิทธิ์ยับยั้งของฉาก
                # ⛔ ขั้นที่ไม่มี `min` ไม่มีพื้น: ไม่มีงบ = ไม่เคยถูกถาม ห้ามเดาแทน
                # 🔒 ที่นี่เดินเฉพาะแถวที่ Auditor เขียนถึงเทิร์นนี้ — คนที่ *ไม่มีแถว* ได้พื้นเวลา
                #    เดียวกันจาก `tick_plan_clock` (2026-09-03-offscene-plan) ซึ่งกันการนับซ้อน
                #    ด้วย `last_row_turn == turn`. กำแพงกันรถไฟเปลี่ยนรูปแล้ว: จาก *"แผนไม่เดินเลย"*
                #    เป็น *"เดินได้อย่างมากขั้นเดียวต่อเทิร์น และเฉพาะขั้นที่โมเดลตีราคาไว้เอง"*
                _step_forward()
        # Short-term tier — rewritten freely every turn; that churn is its PURPOSE, so it carries
        # none of the arc's guards. Frozen turns still accept it (the player may be authoring it).
        _todo, _tmeta = H._todo_intake(n.get("todo"))
        if _todo:
            # ④ QUEUE, not replace. Replacing dropped an errand the character was halfway through
            # the moment the model mentioned anything else — which is most turns, because this tier
            # is meant to churn. New items go in FRONT, whatever was already queued follows, and
            # the tail falls off the end when the queue is full. No timer decides what expires.
            _old  = [t for t in (prof.get("todo") or []) if isinstance(t, str) and t.strip()]
            _seen = {_todo_key(t) for t in _todo}
            _q    = _todo + [t for t in _old if _todo_key(t) not in _seen]
            # P1 · ใบที่หลุดท้ายคิวเคย **หายไปเฉย ๆ** ตรงนี้ (`_q[:TODO_MAX]` ตัดทิ้งโดยไม่มีใครรับ)
            # เจ้านาย: *"ลืมไม่ได้หมายความว่าหาย แค่หาที่เก็บให้"* ⇒ ลิ้นชักงานล้น รับไว้ก่อนตัด
            _spilled = _q[H.TODO_MAX:]
            _q    = _q[:H.TODO_MAX]
            if _spilled:
                H._todo_file_spill(prof, _spilled, _idx, turn)
            if _q != _old:
                prof["todo_clock"] = _now_min      # a fresh errand starts its own offscreen clock
            prof["todo"] = _q
            # P1 · เอนทรีของใบงาน — เขียนเฉพาะใบที่โมเดล *ตอบ* มาเป็น object เท่านั้น
            # `None` = โมเดลส่งมาเป็นสตริงเปล่า ⇒ ไม่ได้พูดถึงสถานะ/งบ ⇒ **ห้ามทับของเดิม**
            # (นี่คือกฎ *"เงียบ = ไม่ขยับ"* ของเจ้านาย เขียนเป็นโค้ด: ไม่ตอบ = ไม่มีใครเขียนทับ)
            for _t, _m in zip(_todo, _tmeta):
                if _m is not None:
                    # 🩸🩸 `clock`/`step_i` เป็นของ *เครื่อง* (ดู `_todo_meta_new`) และโมเดล **ไม่เคยถูกถาม**
                    #     เรื่องนี้เลย — พรอมต์ขอแค่ state/rank/budget/steps. แต่ `_todo_meta_clean` อ่านทุก
                    #     ฟิลด์จาก dict ที่ยื่นให้ ⇒ คีย์ที่ไม่มีในคำตอบของโมเดลตกเป็น 0 แล้ว `_todo_meta_set`
                    #     ทับทั้งใบ ⇒ **นาฬิกาที่เดินสะสมไว้ถูกล้างทุกครั้งที่โมเดลตอบใบเดิม**
                    #     วัดบนเซฟจริง (ยูมิ · `ให้พี่กัสช่วยดูโจทย์`): T21 clock=8 → T22 clock=0 → T23 clock=8
                    #     ⇒ ใบที่งบใหญ่ไม่มีวันสะสมถึงราคา = อาการ "วนงานซ้ำ" ที่ทั้งลู่นี้ตั้งใจแก้ กลับมาเงียบ ๆ
                    # 🔑 ทางแก้คือรูปเดียวกับ call site อื่นทุกตัวในไฟล์นี้ (14407 · 15096): หยิบใบเดิมมาก่อน
                    #    แล้วให้โมเดลเขียนทับเฉพาะฟิลด์ที่เป็นของมัน — ไม่ใช่สร้างใบใหม่จากคำตอบล้วน ๆ
                    _prev = H._todo_meta_at(prof, _t)
                    _m["clock"]  = _prev["clock"]
                    _m["step_i"] = _prev["step_i"]
                    _todo_meta_set(prof, _t, _m)
            # ── P4③ · สภาพ ไม่ใช่ งาน — **ติดป้าย ไม่ใช่ลบทิ้ง** ─────────────────────────
            # วัดสด 3/3: บทที่เรนะพูดว่า *"ขอพักแป๊บนึง เหนื่อยมาทั้งวัน"* ⇒ โมเดลส่ง `พักผ่อน` เข้าคิว
            # ทุกรอบ **ทั้งที่พรอมต์ห้ามไว้ตรง ๆ** ⇒ กฎในพรอมต์อย่างเดียวไม่พอ ต้องมียามฝั่งเครื่อง
            #
            # 🔑🔑 แต่ยามตัวนี้ **ห้ามลบ** — เจ้านายเคาะไว้ว่า *"ต้องดูหน้างานด้วย"* และของที่โมเดล/
            #     ผู้เขียนส่งมาคือข้อมูล ไม่ใช่ขยะ. ที่ทำคือ **ติดป้าย `หยุด`**: ใบยังอยู่ ผู้อ่านเห็น
            #     นาฬิกาไม่จ่ายค่าให้ (เครื่องจะไม่มีวันประกาศว่าใคร "พักผ่อนเสร็จแล้ว") และ P2 ข้ามมัน
            #     ไปทำใบถัดไป ⇒ **หมดฤทธิ์ในการบล็อกคิว โดยไม่มีอะไรหายไปสักตัว**
            #     และโมเดลพลิกกลับเป็น `ทำอยู่` ได้ทุกเมื่อถ้าฉากบอกว่ามันเป็นงานจริง — *ค่าที่เต็ม
            #     เปลี่ยนน้ำหนัก ไม่ใช่สั่งทับ*
            # ⚠️ เดินเฉพาะใบที่โมเดล **ไม่ได้** ระบุสถานะมาเอง (`_m is None`) — คำตอบที่ชัดเจนของ
            #    โมเดลชนะการเดาของเครื่องเสมอ
            for _t, _m in zip(_todo, _tmeta):
                if _m is None and H._TODO_STATE_LIKE_RE.match(_t):
                    _sm = H._todo_meta_at(prof, _t)
                    if _sm["state"] == "doing" and not _sm["asked"]:
                        _sm["state"]  = "hold"
                        _sm["reason"] = "สภาพ ไม่ใช่งานที่มือทำ"
                        _todo_meta_set(prof, _t, _sm)
            H._todo_meta_sync(prof)
        # ⭐ THE THIRD WAY AN ERRAND CAN END, and the one this project was missing entirely.
        # จนถึง 2026-08-29 นี่คือทางปิด **ทางเดียว** ที่คนอยู่ในฉากมี เพราะตัวจับเวลาข้ามพวกเขาหมด
        # — และมันยิงแค่ 2.3% ⇒ เนบิวล่านั่งอยู่กับ "พักฟื้น" 23 ชั่วโมงในเกม. P2 เปิดนาฬิกาให้เดิน
        # ทุกคนแล้ว **แต่ทางนี้ยังอยู่และยังสำคัญกว่าเดิม**: มันปิดงานจาก *บท* ซึ่งเร็วกว่านาฬิกาเสมอ
        # เมื่อฉากบอกว่าเสร็จจริง (วัดแล้วเวลามันยิง มันแม่น 10/12) — นาฬิกาเป็น *พื้น* ไม่ใช่คู่แข่ง
        _fin = [str(x).strip() for x in (n.get("todo_finished") or []) if str(x).strip()] \
            if isinstance(n.get("todo_finished"), list) else []
        if _fin:
            _left, _closed = [], []
            for t in (prof.get("todo") or []):
                # matched loosely on purpose: the pass is quoting prose, not copying a slug
                if not any(_norm_name(f) and _norm_name(f) in _norm_name(t) for f in _fin):
                    _left.append(t)
                else:
                    _closed.append(t)
            if _left != (prof.get("todo") or []):
                prof["todo"] = _left
                prof["todo_clock"] = _now_min
                # P1 · ลิ้นชัก "ทำเสร็จแล้ว" ประทับวัน/เวลาในเกม — นี่คือ *ตัวบันทึกว่าเสร็จแล้ว*
                # ที่เจ้านายบอกว่าไม่มี. ของถาวร ให้ recall ค้นย้อนเจอเอง (P7) และ **ไม่ใช่**
                # `todo_done` ข้างล่างซึ่งเป็นข่าวที่ถูกล้างทิ้งทันทีที่เล่าจบ
                H._todo_file_done(prof, _closed, _idx, turn, "in_scene")
                H._todo_meta_sync(prof)
                # ⚠️ NOT written to todo_done, and that is the point. `todo_done` means "finished
                # while you were AWAY" — enrich_npc_profiles hands it to the Narrator as news to
                # break, and apply_npcs clears it the moment the character is present again. An
                # errand the player just WATCHED being finished is not news; filing it there would
                # have the Narrator announce a thing the reader saw happen one paragraph earlier.
                # The prose already carried it, so closing the item is the whole job.
        # News of what they finished while away is delivered ONCE. It is attached to the scene by
        # enrich_npc_profiles the first turn they are back; by the time they are still here a turn
        # later it has been told, so it is cleared rather than reported forever.
        if prof.get("todo_done") and was_present:
            prof["todo_done"] = []
        H.save_json(folder / "Profile.json", prof)
        rel = H.load_json(folder / "Relationships.json")
        _cap = int(_cfg_t.get("rel_delta_cap", 0) or 0)
        rel["rel_type"] = n.get("relation", rel.get("rel_type", "neutral"))
        # trust/affection: engine-held by default since 2026-08-01. The Auditor is still ASKED for
        # them (the prompt is unchanged, so turning this off is a real revert) but the figure it
        # sends is dropped on the floor — the second pass moves them by label instead. The stored
        # value is left exactly as it is, so a campaign carries its history across the change and
        # simply starts moving from where it stood.
        #
        # `frozen` is the exception, and it is not a special case so much as the same rule read
        # correctly: a frozen turn is the AUTHOR editing their cast (paused authoring, or setup
        # before the game starts), not a scene moving a bond. "Make him distrust her" is then a
        # figure the player asked for, delivered through the model — refusing it would break
        # character authoring, and the second pass never runs on those turns to supply a label
        # instead. The same reason _apply_rel_deep is already skipped while frozen.
        if frozen or not H.rel_label_mode(_cfg_t):
            rel.update({
                "trust":     _rel_score(n.get("trust"),     rel.get("trust", H.REL_NEUTRAL), _cap),
                "affection": _rel_score(n.get("affection"), rel.get("affection", H.REL_NEUTRAL), _cap),
            })
        else:
            rel.setdefault("trust",     H.REL_NEUTRAL)   # a bond that never had them still needs a
            rel.setdefault("affection", H.REL_NEUTRAL)   # floor to move from, and 0 is not neutral
        # Always folded, switch or no switch (เจ้านายเคาะ 2026-07-31): what a character wants, fears
        # and has refused is engine-held state in every campaign now, not a mature-only extra. It
        # still costs an untouched cast nothing — _apply_rel_deep writes only the labels the Auditor
        # actually sent, and the Auditor is only told to send them for a real bond.
        if not frozen:
            H._apply_rel_deep(rel, n, turn, mature=H.mature_on(_cfg_t), cfg=_cfg_t)
        H.save_json(folder / "Relationships.json", rel)
    return returned

PC_KEY_STRIP = " \t()[]{}“”\"'«»‹›「」『』.,·:;!?"   # ปลอกที่ห่อชื่อเล่นไว้ — `ชัยกาล (ชัย) ตะวัน`

def pc_identity_keys(db: Path) -> set:
    """Normalized identifiers of the player character: full name (both mental-schema variants),
    the nickname the narration uses, the profile-declared ชื่อเล่น — AND the individual name
    tokens, because that is how the prose actually refers to the player.

    🔑 The tokens are not new: `_npc_mention_index` has been adding them to its own copy of this
    set since the mentionwall round, and its docstring records why (8 surfaces cut across 17
    campaigns). What was new was that it had them and the other two guards did not — one rule
    written on two sides, which is the shape that broke the spine-day round. So it lives HERE now
    and every caller gets the same answer; the mention index no longer keeps a private stronger
    copy. Measured on all 21 real campaigns before this moved (E0e/E0f, 2026-09-04):

      · Tagger `person:` surfaces that are really the PC and the old set let through: **10**
        (`กัส`×6 · `โชตะ` · `ชัย` …) across **9 campaigns** — every one of them the player
      · legitimate NPC cards the token set additionally eats: **0**
      · cards it eats at all: **2**, and both are the known PC ghost rows this round removes
        (`Zombie Apocalypse/gus`, `ไปๆ (copy)/gus-walkner`)

    ⚠️ Documented trade-off (already stated by drop_pc_profiles): an NPC deliberately named with
    one of the PC's name tokens is dropped too. Measured today: nobody. A stray drop costs one
    card; a miss costs the player being tracked as a character, which is what this round exists
    to stop.
    ⚠️ The strip set matters — `re.split` alone leaves `(ชัย)` glued to its brackets and the
    nickname escapes, which is exactly how `ชัย(83)` survived the first measurement."""
    mental = H.load_json(db / "PC" / "02_Mental.json")
    if not isinstance(mental, dict):
        return set()
    surfaces = [mental.get("name"), (mental.get("profile") or {}).get("name"),
                H.pov_short_name(mental)]
    keys = {_norm_name(s) for s in surfaces}
    for s in surfaces:                                  # …and the parts, the way the prose says them
        for tok in re.split(r"[\s,]+", str(s or "")):
            k = _norm_name(tok.strip(PC_KEY_STRIP))
            if len(k) >= NPC_MENTION_MIN:               # ยาม ③ ใบเดียวกับตารางผิว: สั้นเกิน = ชนมั่ว
                keys.add(k)
    keys.discard("")
    return keys

def drop_pc_profiles(profs: list, db: Path) -> list:
    """Ceiling guard on npc_profiles — the PC must NEVER enter the NPC roster. Observed live
    2026-07-22 (Grok both-cores A/B): the Auditor emitted the PC ("nebula"/"เนบิวล่า") as an NPC
    profile 3-4/6 turns → apply_npcs persisted a fake NPCs/nebula/ folder with rel_type "ตัวเอก"
    trust 95 — the PC became her own tracked NPC. The prompt forbade it only in the authoring
    section, and no code checked. Deterministic, no model in the loop (the mirror of
    force_named_npcs' floor): any profile whose id/name/descriptor normalizes to a PC identity
    key is removed in place. Runs BEFORE apply_npcs (write gate) and AFTER force_named_npcs
    (a roster already polluted by an earlier miss would re-inject the PC every turn the player
    says their own name). Trade-off, documented: an NPC deliberately sharing the PC's exact
    name would be dropped too. Returns what was removed."""
    if not isinstance(profs, list) or not profs:
        return []
    keys = pc_identity_keys(db)
    if not keys:
        return []
    # A polluted roster stores the PC under a minted slug ("nebula") whose Profile NAME is the
    # PC's ("เนบิวล่า") — and force_named_npcs injects bare {npc_id:"nebula"} seeds. Matching the
    # profile's own fields would miss those (found by the guards-compose test), so also condemn
    # every roster id whose stored identity normalizes into a PC key.
    pc_ids = {nid for k, nid in _npc_identity_map(db).items() if k in keys}
    dropped = []
    for p in profs[:]:
        if not isinstance(p, dict):
            continue
        if p.get("npc_id") in pc_ids \
                or any(_norm_name(p.get(f)) in keys for f in ("npc_id", "name", "descriptor")):
            profs.remove(p)
            dropped.append(p.get("npc_id") or p.get("name"))
    return dropped

def force_named_npcs(briefing: dict, db: Path, player_input: str, cap: int = 6) -> list:
    """Deterministic guard on the Narrator's one window into the cast. The Narrator knows a
    character ONLY through briefing.npc_profiles — and a weaker Auditor model sometimes sends
    none at all while the player is standing in front of someone (observed live 2026-07-22:
    mistral returned npc_profiles=[] 3/3 turns → the Narrator, blind, redrew a bald 47-year-old
    mechanic as a sharp-eyed young man; the data sat intact on disk the whole time — a broken
    pipe read as 'AI amnesia'). So: any roster character the player's input NAMES (id, name,
    alias, or descriptor) is guaranteed a profile entry this turn; enrich_npc_profiles then
    fills it from disk exactly like an Auditor-sent one. No model in the loop, no new channel —
    just a floor under the existing one. Returns the injected ids."""
    text = _norm_name(player_input)
    if not text:
        return []
    profs = briefing.get("npc_profiles")
    if not isinstance(profs, list):
        profs = briefing["npc_profiles"] = []
    idmap = _npc_identity_map(db)
    have = set()
    for p in profs:
        if isinstance(p, dict):
            nid = _resolve_npc_id(db, p.get("npc_id") or "", p.get("name") or "",
                                  p.get("descriptor") or "", idmap=idmap)
            if nid:
                have.add(nid)
    injected = []
    # 💥 The scan reads the MENTION index, not the identity map above (which still resolves the
    # profiles already in hand, because that IS its question). The identity map knows a character
    # only by their whole name, so "ผมพบกับเรย์" matched nobody while "ผมพบกับเรย์ วาร์คเนอร์"
    # matched — and nobody types the second one mid-scene. Measured across 12 campaigns: of 242
    # turns whose input names a roster character, 67 (27.7%) reached the Narrator with no card.
    # See _npc_mention_index for why widening THAT map instead would have destroyed data.
    for nid in _npcs_mentioned(player_input, _npc_mention_index(db), cap=cap):
        if nid in have:
            continue
        profs.append({"npc_id": nid})                 # minimal seed — enrich fills the rest from disk
        have.add(nid)
        injected.append(nid)
        if len(injected) >= cap:                      # bounded, like everything else in the prompt
            break
    return injected

def force_present_npcs(briefing: dict, db: Path, turn: int, cap: int = 6) -> list:
    """Deterministic floor under the cast, keyed on PRESENCE instead of on the player's wording.

    Sibling of force_named_npcs, and it exists because the hole that one plugs turned out to be the
    ordinary case rather than a weak model's bad day. CARD_LANE_SECOND_PASS moved 40_npc.txt — the
    schema that ASKS the first pass for npc_profiles — out of the live-turn prompt on 2026-08-22, so
    since that day the first pass has not been asked for a roster at all: measured on the real saves
    it sent one 0 times in 121 turns of ไปๆ, and the two turns that were NOT empty had both come from
    force_named_npcs. The Narrator's one window into the cast was shut, and it redrew whoever had
    fallen out of the live history from imagination (T96: เรนะ is red hair and red eyes on disk, and
    was narrated with black hair and brown eyes — the data sat intact the whole time).

    The save already answers this with no model in the loop. in_scene_during is the same question
    _label_row_ids asks on behalf of the SECOND pass, and asking it the same way one stage earlier is
    what keeps the two halves of "who is here" from ever disagreeing. `turn - 1` for the reason
    spelled out there: this turn's presence is not stamped until apply_npc_labels runs, and that runs
    after the Narrator has already written. Passing `turn` itself reads as an empty scene — that is,
    silently as the very bug this closes (checked against ไปๆ at T241: turn-1 → ยูมิ, turn → nobody).

    A floor and never a ceiling: whoever the briefing already carries stays, and only the in-scene
    characters missing from it are added. Returns the injected ids."""
    profs = briefing.get("npc_profiles")
    if not isinstance(profs, list):
        profs = briefing["npc_profiles"] = []
    idmap = _npc_identity_map(db)
    have  = set()
    for p in profs:
        if not isinstance(p, dict):
            continue
        # Through the resolver first, because a profile may arrive carrying only a name: comparing
        # raw npc_id against folder names would then miss it and seed the same person twice.
        nid = _resolve_npc_id(db, p.get("npc_id") or "", p.get("name") or "",
                              p.get("descriptor") or "", idmap=idmap)
        folder = H._safe_name(str(nid or ""))
        if folder:
            have.add(folder)
    rows = []
    for nid in H._in_scene_ids(db, int(turn) - 1):
        if nid in have:
            continue
        try:    seen = int((H.load_json(db / "NPCs" / nid / "Profile.json") or {}).get("last_seen_turn", 0) or 0)
        except (TypeError, ValueError): seen = 0
        rows.append((seen, nid))
    injected = []
    # Most recently on screen first, so a cap that bites drops whoever the scene is least about; the
    # name breaks the tie, because a set's iteration order must never decide who the Narrator sees.
    for _seen, nid in sorted(rows, key=lambda r: (-r[0], r[1])):
        profs.append({"npc_id": nid})                 # minimal seed — enrich fills the rest from disk
        injected.append(nid)
        if len(injected) >= cap:                      # bounded, like everything else in the prompt
            break
    return injected

def enrich_npc_profiles(briefing: dict, db: Path, cfg: dict = None, index: dict = None):
    """Fill each in-scene NPC profile the Auditor sent with the FULL stored state from disk
    (name/mood/relation/trust/affection/knowledge) so the Narrator always gets continuous personality,
    even when the Auditor emitted a thin profile. Runs after apply_npcs, so disk already holds this turn's merge.
    Also attaches each character's bond with the PC (shared history + what's unresolved between them),
    and their stored bio — each within a total budget so a crowded scene can't inflate the prompt."""
    profs = briefing.get("npc_profiles") or []
    cfg   = cfg or {}
    bond_left = int(cfg.get("bond_budget_chars", H.BOND_BUDGET))
    bio_left  = int(cfg.get("bio_budget_chars", H.BIO_BUDGET))
    bio_per   = int(cfg.get("bio_per_npc_chars", H.BIO_PER_NPC))
    bio_floor = int(cfg.get("bio_floor_npc_chars", H.BIO_FLOOR_NPC))
    # Bios are shared out, not served first-come: a queue would let the first few characters eat
    # the whole budget and leave whoever is last on screen with nothing. Each character may take
    # its fair share of what remains, capped by bio_per and never below bio_floor — so a small
    # scene gives everyone the full cap, and a crowded one narrows everyone equally.
    bio_pending = sum(1 for p in profs if isinstance(p, dict))
    base  = db / "NPCs"
    # Ages are worked out ONCE for the scene, not once per character: the calendar and the clock are
    # the same for everyone standing in it, and re-reading them per NPC is how two people in one room
    # end up dated a day apart. `index` arrives from the caller that already has it (see
    # _build_narrator_context); it stays an optional trailing argument so nothing that called this
    # with three positional arguments has to change.
    _idx, _cal, _dtd = None, None, False
    _sec_ship = set()
    if profs:                                         # an empty scene pays for no reads at all
        _idx = index if index is not None else H.load_index(db)
        _cal = H._age_cal(db)
        _dtd = bool(date_source(_idx) or cfg.get("ingame_date"))
        _sec_ship = H.shipped_secret_ids(db)            # อ่านทะเบียนครั้งเดียวต่อฉาก ไม่ใช่ครั้งต่อคน
    for p in profs:
        if not isinstance(p, dict):
            continue
        nid = H._safe_name(str(p.get("npc_id") or p.get("name") or p.get("descriptor") or ""))
        if not nid:
            bio_pending -= 1                              # its share goes back to the others
            continue
        stored = H.load_json(base / nid / "Profile.json")
        rel    = H.load_json(base / nid / "Relationships.json")
        if stored:
            for k in ("descriptor", "mood", "goal", "knowledge"):
                if not p.get(k) and stored.get(k):
                    p[k] = stored[k]
            # 🔐 secrets: รหัสความลับที่คนใบนี้รู้ (2026-09-05). ยัดทับเสมอ ไม่ใช่ setdefault —
            # ดิสก์เป็นเจ้าของคำตอบ "ใครรู้อะไร" ไม่ใช่ briefing ที่โมเดลเพิ่งเขียนมา (รูปเดียวกับ
            # `life` ข้างล่าง). กรองด้วย `_sec_ship` = ชุดที่พรอมต์เทิร์นนี้อธิบายไว้จริง ⇒
            # ไม่มีทางที่การ์ดจะถือรหัสที่ผู้เล่าอ่านไม่ออก.
            # ⛔ ไม่มีคีย์ = ไม่รู้อะไรเลย ⇒ ไม่ส่งคีย์เปล่าไปกินที่ในพรอมต์ (แบบอย่าง `name_known`)
            _sk = H.row_secrets(stored, _sec_ship)
            if _sk:
                p["secrets_known"] = _sk
            else:
                p.pop("secrets_known", None)
            # deadstate: คนตายยัง *ถูกนึกถึง* ได้ (เจ้านายเคาะ) — การ์ดยังไป แต่ต้องอ่านออกว่าเขาตาย
            # ไม่งั้นผู้เล่าได้โปรไฟล์ที่หน้าตาเหมือนคนเป็นทุกประการ แล้วก็เขียนให้เขาเดินเข้ามาพูด
            # 🔑 ยัดทับเสมอ ไม่ใช่ setdefault — ความตายเป็นข้อเท็จจริงของเครื่อง ไม่ใช่ข้อเสนอที่โมเดล
            #    ที่เขียน briefing มาจะเถียงได้ (บทเรียน "ค่าที่เต็มเปลี่ยนน้ำหนัก" ใช้กับ *ข้อเสนอ*
            #    ไม่ใช่กับสถานะที่คนเป็นคนตั้ง)
            if H.is_dead_row(stored):
                p["life"] = H.LIFE_DEAD
                _lt, _ln = stored.get("life_turn"), str(stored.get("life_note") or "").strip()
                if isinstance(_lt, int):  p["life_turn"] = _lt
                if _ln:                   p["life_note"] = _ln[:120]
                p.pop("mood", None)                      # อารมณ์ ณ ปัจจุบัน ของคนที่ไม่มีปัจจุบัน
            _pl = [] if H.is_dead_row(stored) else (stored.get("plan") or [])   # private current plan step → live agenda
            if _pl:
                _pi = max(0, min(int(stored.get("plan_step", 0) or 0), len(_pl) - 1))
                p.setdefault("plan_now", _pl[_pi])
            _td = [] if H.is_dead_row(stored) else (stored.get("todo") or [])   # …and what they are simply BUSY with now
            if _td:                                      # (one line only — the scene pays per NPC)
                # 🩸🩸 R5 (2026-09-03-countdown P1): เคยเป็น `_td[0]` เฉย ๆ ซึ่งอ่านแค่ *ลำดับในคิว*
                #    ไม่ได้อ่าน *สถานะ*. ลู่งาน (tasklane) ให้ทุกใบมี state doing|hold|done อยู่แล้ว และ
                #    ใบที่ถูกพักไว้ก็ยังนั่งอยู่หัวคิว ⇒ ผู้เล่าถูกบอกว่า "งานที่พักไว้" คือสิ่งที่มือกำลังทำ.
                #    วัดจากล็อกจริง: ส่งผิด **58 จาก 81 ครั้ง = 71.6%** (ryota ถูกบอกว่า "ไปโรงเรียน"
                #    ทั้งที่ใบนั้น hold เพราะ "กำลังประคองมิซากิกลับบ้าน").
                #    🔑 ถอยไป `_td[0]` เมื่อไม่มีใบไหนเป็น doing เลย — การ์ดที่ยังไม่มีมิเตอร์ (ส่วนใหญ่
                #       ของระบบ) ต้องได้คำตอบเดิมเป๊ะ ไม่ใช่เงียบไป
                # P4 · เรียกตัวคำนวณใบเดียวกับที่ `[A:]` ใช้ — สองปลายทางนี้เคยถือกฎคนละใบ
                p.setdefault("todo_now", npc_todo_now(stored) or _td[0])
            # deadstate: 💥 นี่คือช่องที่ E0 จับได้ว่าอันตรายที่สุด — `todo_done` ของฟินมี "ทำงานในไร่"
            # สองใบ (T25 · และใบที่สองตอนเดินนาฬิกาไป 1 วัน) ⇒ เครื่องพร้อมบอกผู้เล่าว่า
            # *"ฟินทำงานในไร่เสร็จแล้วตอนคุณไม่อยู่"* เกี่ยวกับคนที่ตายไป 8 ปี
            _dn = [] if H.is_dead_row(stored) else (stored.get("todo_done") or [])
            if _dn:                                      # them — the world moved on while away
                p.setdefault("todo_done", _dn[-TODO_DONE_KEEP:])
            # Every bio written before 2026-08-22 has the age baked into its text, and left alone it
            # would sit in the same prompt as the live `age` field below and contradict it a year
            # into the story. Only that one token is cut — see strip_bio_age for why the bio is NOT
            # simply recomposed from core instead.
            _bio_src = H.strip_bio_age(stored.get("bio"),
                                     ((stored.get("core") or {}).get("identity") or {}).get("age")
                                     if isinstance(stored.get("core"), dict) else None)
            if _bio_src and not p.get("bio"):                     # author-built character profile → Play
                # Budgeted like the bond below: deep research can write a 7,800-char bio, and a
                # scene full of them used to enter the prompt whole (measured: 75,744 chars).
                share = max(bio_floor, bio_left // max(1, bio_pending))
                bio   = H._clip_bio(_bio_src, min(bio_per, share, bio_left))
                if bio:
                    p["bio"] = bio
                    bio_left = max(0, bio_left - len(bio))
            _ident = ((stored.get("core") or {}).get("identity") or {}) if isinstance(stored.get("core"), dict) else {}
            _age = H.age_display(_ident, _idx, _cal, dated=_dtd)     # derived NOW — never read off disk
            if _age and not p.get("age"):
                p["age"] = _age
            if stored.get("name_known") and stored.get("name"):   # sticky name once learned
                p["name_known"] = True
                p["name"] = stored["name"]
        bio_pending = max(0, bio_pending - 1)             # counted whether or not it had a bio
        if rel:
            p.setdefault("relation", rel.get("rel_type", "neutral"))
            if p.get("trust") is None:     p["trust"]     = rel.get("trust", H.REL_NEUTRAL)
            if p.get("affection") is None: p["affection"] = rel.get("affection", H.REL_NEUTRAL)
        # Shared history with the PC. trust/affection above say WHAT the relationship is now; this
        # says WHY — what these two actually did to each other, and what is still unfinished between
        # them. Only in-scene characters get one, so the cost is capped by the scene, not the cast.
        if bond_left > 0:
            bond = H.format_bond(db, nid, min(H.BOND_PER_NPC, bond_left))
            if bond:
                p["shared_history"] = bond
                bond_left -= len(bond)

# ════════════════════════════════════════════════════════════════════════════
#  §22 · EVENTS · POV · POLL SCRUBBING
#       เหตุการณ์ · มุมมองการเล่า · ล้างโพลถามผู้เล่นออกจากประวัติ
# ════════════════════════════════════════════════════════════════════════════
EVENT_BURST_CAP = 2   # beats the engine releases in ONE turn, however many came due together

def skip_release_all(index: dict, cfg: dict) -> bool:
    """Did the PREVIOUS turn hand the world a block of story time, rather than a scene's worth?

    🔑 The burst cap governs SCENES, not REPORTS (§7.1 of the event-graph plan). Two beats a turn is
    right when each one has to be played out around the PC — and wrong when the player wrote "3 ปี
    ต่อมา" and a decade of the world's calendar came due at once: capped at two, that backlog dribbles
    out over the next several turns as things "happening now" that are in fact years old, and the
    player who asked to skip the wait spends longer clearing the queue than they skipped.

    Read from the gap the clock ACTUALLY moved last turn (`last_time_gap_hours`, written by the same
    line that feeds the TIME_GAP nudge), not from what the player typed — apply_date runs after
    tick_events, so this turn's own skip is not on the clock yet and its backlog surfaces next turn.
    Same threshold the clock itself uses to call something a deliberate skip, so the two layers can
    never disagree about whether one happened."""
    try:
        gap_h = int(index.get("last_time_gap_hours", 0) or 0)
    except (TypeError, ValueError):
        return False
    return gap_h >= max(1, int((cfg or {}).get("time_skip_gap_hours", H.SKIP_GAP_HOURS) or H.SKIP_GAP_HOURS))
