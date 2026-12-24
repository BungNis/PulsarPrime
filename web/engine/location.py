"""Location, routine, scene presence

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
import re
from web.engine.clock import ANCHOR_ALIASES
from web.engine.clock import absolute_minutes
from web.engine.clock import daypart
from web.engine.encounter import ENC_CAP
from web.engine._host import H

# ── moved code ──
def apply_location(loc_update: dict, db: Path):
    """Move the PC to a new current_location when the story relocates them, and remember it in known_locations (no duplicates). Reuses an existing id for a place already visited so the MOST tracker's loc: stays stable for recall."""
    if not isinstance(loc_update, dict):
        return
    name = (loc_update.get("name") or loc_update.get("location_name") or "").strip()
    if not name:                                          # nothing moved this turn
        return
    desc  = (loc_update.get("description") or loc_update.get("location_description") or "").strip()
    biome = (loc_update.get("biome") or "").strip().lower()
    # WHAT CONTAINS THIS PLACE (2026-08-21). The map was flat, and a flat map cannot answer "which
    # house" — the failure this round exists for: replaying real turns, the pass moved the scene home
    # correctly and then named the WRONG house 3 times out of 3, because both houses are peers in a
    # bare list of names. A parent is also what tells a room from the vehicle it rides in.
    # Optional by design: a turn that names a place without saying what it sits inside stores no
    # parent and behaves exactly as before.
    parent = (loc_update.get("parent") or "").strip()
    # A VEHICLE is a place that carries its own inside around. The distinction is not decoration:
    # a ship's layout (bridge inside ship, bunk inside ship) is permanent and worth remembering, but
    # WHERE the ship is right now is the opposite — true this scene and wrong the next. Writing the
    # second kind into the same slot as the first is the same disease as a temporary state stored in
    # known_facts, or an age written into a description: something that changes, recorded where it
    # reads as permanent.
    mobile = bool(loc_update.get("mobile"))
    enc_chance = loc_update.get("enc_chance") if isinstance(loc_update.get("enc_chance"), int) else None
    enc_table  = loc_update.get("enc_table")  if isinstance(loc_update.get("enc_table"), list)  else None
    can        = H._clean_can(loc_update.get("can"))                    # P4: ห้องนี้ทำอะไรได้
    gp = db / "World" / "01_Geography.json"; g = H.load_json(gp)
    known = g.get("known_locations") or []
    # Matching by NAME ALONE merges places that merely share a name. It has never misfired only
    # because maps stayed coarse — counted across all 18 campaigns, not one duplicate name existed,
    # because nothing ever recorded a room. The moment rooms are recorded, "ห้องครัว", "ห้องนอน",
    # "ห้องนักบิน" repeat everywhere, and the bridge of one ship silently becomes the bridge of the
    # other. So a stated parent disambiguates: same name under a different container is a different
    # place. With no parent stated the old behaviour stands exactly — reuse the first by that name.
    _named = [k for k in known if isinstance(k, dict) and k.get("name") == name]
    _by_id = {str(k.get("id")): k for k in known if isinstance(k, dict)}
    _pid_for_match = H._resolve_place_id(known, parent) if parent else ""
    # ⚠️ A MOBILE place is never split by its container. Its parent is where it happens to be, so a
    # ship reported at a new anchorage looks, to a container-based match, exactly like a second ship
    # of the same name — and the first version of this code minted one, stranding the cabins inside
    # the old copy. Identity for a vehicle is its name; position is the thing that moves.
    _mob = next((k for k in _named if k.get("mobile")), None)
    if _mob is not None or mobile:
        match = _mob or (_named[0] if _named else None)
    elif _pid_for_match:
        _same_parent = next((k for k in _named if str(k.get("parent") or "") == _pid_for_match), None)
        _unplaced    = next((k for k in _named if not k.get("parent")), None)
        # Splitting a name by its container is RIGHT for rooms and WRONG for landmarks, and the map
        # cannot tell a common noun from a proper one. So the split is allowed only where duplicate
        # names actually arise: inside vehicles. "ห้องนักบิน" exists aboard every ship and must stay
        # per-ship; "เรือนของปาน" exists once, and a turn that reports it under a new container is a
        # misreport, not a second house — splitting there grew a duplicate row and abandoned the
        # original, which is worse than ignoring the new parent (a fixed place never moves anyway).
        _mobile_ctx = bool((_by_id.get(_pid_for_match) or {}).get("mobile"))
        _elsewhere  = any(k.get("parent") and str(k.get("parent")) != _pid_for_match for k in _named)
        if _same_parent is not None:
            match = _same_parent
        elif _unplaced is not None:
            match = _unplaced                      # learning where a known place sits: enrich it
        elif _elsewhere and _mobile_ctx:
            match = None                           # a room aboard a different vessel: a new place
        else:
            match = _named[0] if _named else None  # same landmark, container reported differently
    else:
        match = _named[0] if _named else None
    if match:
        loc_id = match.get("id") or H._slug(name) or f"loc{len(known)+1}"
        if desc:  match["description"] = desc
        entry = match
    else:
        loc_id = (loc_update.get("id") or "").strip() or H._slug(name) or f"loc{len(known)+1}"
        existing_ids = {k.get("id") for k in known if isinstance(k, dict)}
        if loc_id in existing_ids:                        # avoid id collision for a genuinely new place
            loc_id = f"loc{len(known)+1}"
        entry = {"id": loc_id, "name": name, "description": desc}
        known.append(entry)
    if biome:                 entry["biome"]      = biome          # encounter table to use for this area
    if mobile:                entry["mobile"]     = True          # carries its inside with it
    if parent and parent != name:                                   # never let a place contain itself
        _pid = H._resolve_place_id(known, parent)
        if _pid and _pid != loc_id and not H._would_cycle(known, loc_id, _pid):
            # A mobile place's own parent is WHERE IT IS NOW, so it is refreshed on every report
            # rather than being kept the first time it is learned. A fixed place is the reverse: its
            # container is a fact about the world, and re-reporting it must not move it.
            if entry.get("mobile") or not entry.get("parent"):
                entry["parent"] = _pid
    if enc_chance is not None: entry["enc_chance"] = max(0, min(ENC_CAP, enc_chance))
    if enc_table  is not None: entry["enc_table"]  = enc_table
    # P4 · ป้ายห้องสะสมทีละเทิร์นที่มีคนเข้าไปใช้จริง ไม่ทับของเดิม — ดู _merge_can
    if can:                   entry["can"]        = H._merge_can(entry.get("can"), can)
    cur = g.get("current_location") or {}
    # 🩸 `desc or cur.description` alone carries the description of the place they just LEFT into the
    # place they just arrived at, whenever the mover names a spot without re-describing it — which is
    # the common shape when returning to somewhere already on the map. And this string is not
    # cosmetic: world_ctx (5964) feeds exactly it to the Narrator as `Location:`, so a stale one is
    # how a bedroom scene gets told it is standing on a carriage road, which is the reported bug this
    # round was opened for. The remembered entry's OWN description comes first; `cur` is kept only
    # for the genuinely-unchanged place, where it is the same row by definition.
    g["current_location"] = {
        "id": loc_id, "name": name,
        "description": desc or entry.get("description", "")
                       or (cur.get("description", "") if cur.get("id") == loc_id else ""),
        "biome":      entry.get("biome", ""),
        "can":        entry.get("can", []),
        "enc_chance": entry.get("enc_chance"),
        "enc_table":  entry.get("enc_table"),
        "connected_to": cur.get("connected_to", []) if cur.get("id") == loc_id else [],
    }
    g["known_locations"] = known
    H.save_json(gp, g)

def apply_loc_can(tags, db: Path) -> bool:
    """ตัวป้อนที่ **สอง** ของป้ายห้อง: ติดป้ายให้ห้องที่ฉาก *อยู่ตอนนี้* โดยไม่ต้องย้ายไปไหน.

    💥 ทำไมต้องมีคีย์ที่สอง ทั้งที่ `location.can` ก็เขียนช่องเดียวกัน — เพราะ `[LOCATION]` สั่งไว้ชัด
    ว่าให้ส่ง `location` **เฉพาะตอนฉากย้ายที่** และกฎข้อนั้นถูกจูนมาแล้วหลายรอบ (ดู `_known_location_names`
    ที่บันทึกการทดลองที่ *วัดแล้วแย่ลง* ไว้). ถ้าไปสอนโมเดลว่า "ส่ง location ได้ด้วยนะตอนไม่ย้าย"
    เท่ากับรื้อยามตัวนั้น ⇒ แยกเป็นคนละคีย์ = คนละคำถาม ยามเดิมไม่ถูกแตะเลยสักตัว.
    🔑 และนี่คือทางเดียวที่ห้อง **201 ห้องที่มีอยู่แล้ว** จะได้ป้าย: `location` ยิงเฉพาะตอนย้าย ซึ่งวัดแล้ว
    คือ 11 จาก 56 เทิร์น (บันทึกไว้ที่ CLIMATE_PRESETS) — รอให้ย้ายอย่างเดียวคือรอที่ไม่มีวันครบ."""
    if not isinstance(tags, (list, tuple, str)):
        return False                      # ไม่ได้ตอบ ต่างจากตอบว่าไม่มี — ดู _can_answered
    tags = H._clean_can(tags)
    gp = db / "World" / "01_Geography.json"; g = H.load_json(gp)
    if not isinstance(g, dict):
        return False
    cur = g.get("current_location") or {}
    cid = str(cur.get("id") or "")
    if not cid:
        return False
    known = g.get("known_locations") or []
    row = next((k for k in known if isinstance(k, dict) and str(k.get("id")) == cid), None)
    if row is None:
        return False                      # ห้องที่ยังไม่ได้ลงแผนที่ — ไม่สร้างใบใหม่จากทางนี้
    merged = H._merge_can(row.get("can"), tags)
    if _can_answered(row) and merged == H._clean_can(row.get("can")):
        return False                      # ตอบแล้วและไม่มีอะไรใหม่ ⇒ ไม่แตะดิสก์
    # ครั้งแรกเขียนเสมอ แม้จะว่าง: `[]` คือหมุดที่ทำให้คำสั่งเลิกถามห้องนี้
    row["can"] = merged
    cur["can"] = merged                   # จอ/พรอมต์อ่านจาก current_location ต้องไม่ได้ค่าคนละชุด
    g["known_locations"] = known; g["current_location"] = cur
    H.save_json(gp, g)
    return True

def _room_can(loc: dict) -> list:
    """ป้ายของห้องหนึ่ง — จุดเดียวที่ตอบคำถาม "ห้องนี้ทำอะไรได้"."""
    return H._clean_can((loc or {}).get("can")) if isinstance(loc, dict) else []

def _can_answered(loc) -> bool:
    """ห้องนี้ **ถูกถามแล้วหรือยัง** — คนละคำถามกับ "ทำอะไรได้บ้าง" และนี่คือความต่างที่ทำให้
    คำสั่งดับตัวเองได้จริง.

    🔑🔑 ทางเดินที่ตอบว่า `[]` กับห้องที่ยังไม่มีใครถาม **อ่านออกมาเหมือนกันเป๊ะ** ถ้าวัดด้วย
    `_room_can()`. ปล่อยไว้แบบนั้นแปลว่าทางเดิน ทางขึ้นบันได และดาดฟ้า จะถูกถามซ้ำทุกเทิร์นไป
    ตลอดกาล — คือ *ตรงข้าม* กับที่คำสั่งนี้สัญญาไว้ว่าจะเงียบเมื่อครบ. รอยเดิมที่โปรเจคนี้จดไว้แล้ว
    ตอน caldeclare: **ฟิลด์ว่างในเซฟเก่า = "ยังไม่เคยถูกถาม" ไม่ใช่ "ยังไม่เคยทำ"** ⇒ ลิสต์ว่างที่
    *มีอยู่จริง* คือคำตอบ ส่วนคีย์ที่ *ไม่มี* คือความเงียบ."""
    return isinstance(loc, dict) and isinstance(loc.get("can"), list)

def _current_place_row(db: Path):
    """แถวบนแผนที่ของห้องที่ฉากอยู่ตอนนี้ · None เมื่อชี้ไม่ได้."""
    g = H.load_json(db / "World" / "01_Geography.json")
    if not isinstance(g, dict):
        return None
    cid = str((g.get("current_location") or {}).get("id") or "")
    if not cid:
        return None
    return next((k for k in (g.get("known_locations") or [])
                 if isinstance(k, dict) and str(k.get("id")) == cid), None)

def _ancestors(known: list, loc_id: str) -> list:
    """ids ของห้องที่ห่อห้องนี้อยู่ ไล่จากใกล้ตัวออกไปนอกสุด."""
    by = {str(k.get("id")): k for k in known if isinstance(k, dict)}
    out, seen, cur = [], set(), str((by.get(str(loc_id)) or {}).get("parent") or "")
    while cur and cur in by and cur not in seen and len(out) < H.SCENE_PATH_MAX:
        seen.add(cur); out.append(cur); cur = str(by[cur].get("parent") or "")
    return out

def best_place_for(geo: dict, tags) -> tuple:
    """(ชื่อห้อง, ป้ายที่ห้องนั้นครอบ) — ห้องเดียวที่ตอบความต้องการของคนนี้ได้ *มากที่สุด*.

    💥 ทำไมไม่ถามทีละป้าย: จำลองบนเซฟจริงของ `ไปๆ` แล้วมันตอบ **ครัวคนละใบสำหรับ eat กับ drink**
    ให้คนคนเดียวกันในคำสั่งเดียว (loc12 ครอบ eat · loc3 ครอบ eat+drink ⇒ ตัวเลือกต่อป้ายให้คนละคำตอบ)
    ทั้งที่ครัวใบเดียวเสิร์ฟได้ทั้งคู่. นั่นไม่ใช่แค่ยาว — มัน **ขัดกันเองในประโยคเดียว** และผลักผู้เล่า
    ไปทางที่ทั้งงานนี้ตั้งใจจะกัน คือเขียนถึงห้องครัวสองใบราวกับเป็นคนละที่
    🔑 คนหนึ่งคนในหนึ่งฉากเดินไปได้ที่เดียว ⇒ คำถามที่ถูกคือ *"ห้องไหนคุ้มที่สุดสำหรับเขาตอนนี้"*
       ไม่ใช่ *"ห้องไหนกินได้"* แยกจาก *"ห้องไหนดื่มได้"*

    ลำดับตัดสิน: ① ครอบได้มากป้ายกว่าชนะ ② เท่ากันแล้วอยู่ในสายผังเดียวกับฉากชนะ (ครัวบนยานที่นั่ง
    อยู่ ชนะครัวบนสถานี) ③ เท่ากันอีกก็เอาใบที่ค้นพบทีหลัง."""
    want = [t for t in H._clean_can(tags)]
    if not isinstance(geo, dict) or not want:
        return ("", [])
    known = [k for k in (geo.get("known_locations") or []) if isinstance(k, dict)]
    cid   = str((geo.get("current_location") or {}).get("id") or "")
    chain = ([cid] + _ancestors(known, cid)) if cid else []
    best, best_key, best_hit = "", None, []
    for i, k in enumerate(known):
        if str(k.get("id")) == cid:
            continue                       # ห้องที่ยืนอยู่ไม่ใช่ "ที่อื่น"
        name = str(k.get("name") or "").strip()
        hit  = [t for t in want if t in _room_can(k)]
        if not name or not hit:
            continue
        anc  = set([str(k.get("id"))] + _ancestors(known, str(k.get("id"))))
        dist = next((j for j, c in enumerate(chain) if c in anc), len(chain) + 1)
        key  = (-len(hit), dist, -i)       # ครอบมากก่อน · ใกล้ก่อน · ค้นพบทีหลังก่อน
        if best_key is None or key < best_key:
            best, best_key, best_hit = name, key, hit
    return (best, best_hit)

def nearest_place_for(geo: dict, tag: str) -> str:
    """ชื่อห้องที่ใกล้ที่สุดซึ่งทำ `tag` ได้ — ตามที่สะกดอยู่บนแผนที่ · "" เมื่อไม่มี.

    ⭐ นี่คือครึ่ง "วิธีเลือกเมื่อเจอห้องซ้ำ" ของแผน P4 และมันไม่ใช่ปัญหาสมมติ: วัดของจริงทั้งเครื่อง
    แล้วมีคู่ห้องที่ชื่อซ้อนทับกัน **46 คู่ จาก 201 ห้อง** — `ไปเรื่อยๆ` มีครัวสามใบ (`ห้องครัว` ·
    `บ้าน - ห้องครัว` · `ครัว`) และ `ไปๆ` มีห้องควบคุมสองใบ. ตอบว่า "ครัว" เฉย ๆ จึงไม่ใช่คำตอบ.

    ลำดับที่ใช้ตัดสิน:
      ① ห้องที่อยู่ใน **สายผังเดียวกัน** กับที่ฉากอยู่ตอนนี้ (บนยานลำเดียวกัน ในบ้านหลังเดียวกัน)
         และยิ่งบรรพบุรุษร่วมอยู่ใกล้ยิ่งชนะ — ครัวบนยานที่นั่งอยู่ ชนะครัวบนสถานีที่จอดเทียบ
      ② เสมอกันแล้วเอาใบที่ **ถูกค้นพบทีหลัง** — แผนที่ถูกต่อท้ายเสมอ ใบท้าย ๆ คือที่เรื่องเพิ่งใช้
    🔑 กฎนี้ *ดีขึ้นเอง* เมื่อโมเดลเริ่มกรอก `parent` มากขึ้น โดยไม่ต้องแก้โค้ดอีก — วันนี้ 12 จาก 201
       ใบมี parent เท่านั้น ⇒ ส่วนใหญ่ยังตกไปข้อ ② ซึ่งยังดีกว่าปล่อยให้ผู้เล่าเสกห้องใบที่สี่."""
    # เปลือกบางของ best_place_for — กฎการเลือกมีที่อยู่ที่เดียว ไม่งั้นวันหนึ่งสองฝั่งจะดริฟต์กัน
    # (รอย "กฎเดียวกันเขียนสองฝั่ง ต้องแก้พร้อมกัน" ที่ spine_day_derive จดไว้)
    return best_place_for(geo, [tag])[0]

# ─── P5b · กิจวัตรที่ผูกกับนาฬิกา (2026-08-28-routine) ────────────────────────────────────────
# 💥 `plan` ตอบว่า *กำลังไล่ทำอะไรอยู่* (beat/task/long) แต่ไม่มีอะไรในเครื่องตอบได้ว่า **"ปกติคนนี้
#    ตื่นกี่โมง นอนกี่โมง"** ⇒ เวลาในเกมเดินไปถึงตีสาม ทุกคนก็ยัง "ตรวจเครื่องยนต์" อยู่เหมือนเดิม
#    และวัดของจริงแล้ว `plan` มีอยู่แค่ 18 จาก 104 ใบ ⇒ ส่วนใหญ่ไม่มีอะไรยึดเลยแม้แต่อย่างเดียว
#
# 🔑🔑 **กิจวัตรเป็นน้ำหนัก ไม่ใช่คำสั่ง** — ถ้าปวดฉี่เต็ม = ไปห้องน้ำเสมอ ตัวละครจะเป็นหุ่นยนต์ และ
#      ผู้เล่นจะเจอคนในห้องน้ำตลอด. ที่นี่จึงไม่มีใครถูก *ย้าย* โดยโค้ดสักคน — เครื่องคิดได้แค่
#      *ข้อเสนอ* แล้วส่งให้ Auditor ตัดสิน เพราะมันเห็นบริบทที่กฎไม่มีวันเห็น (กำลังขับยานอยู่ ·
#      กำลังถูกจับเป็นตัวประกัน · เพิ่งบอกว่าจะรอตรงนี้)
# 🔑 คำที่ใช้เป็นชุดเดียวกับ TIME_ANCHORS/`daypart()` — ไม่มีคำว่า "เช้า" นิยามที่สองในเครื่องนี้
ROUTINE_PARTS   = ("dawn", "morning", "noon", "afternoon", "evening", "night")
ROUTINE_MAX     = 4      # กี่ช่วงต่อคน — กันการ์ดโตทุกครั้งที่มีคนถาม
ROUTINE_HABIT_CH = 40    # ความยาวต่อช่วง

def _clean_routine(v) -> dict:
    """ล้างกิจวัตรให้เป็นรูปเดียว · `{}` เมื่อไม่มีอะไรใช้ได้.

    ยอมรับเฉพาะช่วงเวลาที่เครื่องรู้จัก (ROUTINE_PARTS) เพราะฝั่งนี้ต้อง *เทียบกับนาฬิกา* ได้จริง —
    ต่างจากป้ายห้อง (`can`) ที่รับคำอิสระได้ เพราะที่นั่นผู้เล่าเป็นคนอ่าน ที่นี่เครื่องเป็นคนอ่าน"""
    if not isinstance(v, dict):
        return {}
    out = {}
    for k in ("wake", "sleep"):
        w = str(v.get(k) or "").strip().lower()
        w = ANCHOR_ALIASES.get(w, w)
        if w in ROUTINE_PARTS:
            out[k] = w
    by = v.get("by_part")
    if isinstance(by, dict):
        parts = {}
        for k, txt in by.items():
            k = ANCHOR_ALIASES.get(str(k).strip().lower(), str(k).strip().lower())
            txt = str(txt or "").strip()[:ROUTINE_HABIT_CH]
            if k in ROUTINE_PARTS and txt:
                parts[k] = txt
            if len(parts) >= ROUTINE_MAX:
                break
        if parts:
            out["by_part"] = parts
    return out

def _routine_answered(prof) -> bool:
    """ถูกถามแล้วหรือยัง — ต่างจาก "มีกิจวัตรไหม" ด้วยเหตุผลเดียวกับ `_can_answered` ของห้อง:
    คนที่ตอบว่า "ไม่มีกิจวัตรที่บอกได้" กับคนที่ยังไม่มีใครถาม อ่านออกมาเหมือนกันถ้าวัดจากค่าว่าง
    ⇒ คีย์ที่ *มีอยู่* คือคำตอบ · คีย์ที่ *ไม่มี* คือความเงียบ"""
    return isinstance(prof, dict) and isinstance(prof.get("routine"), dict)

def apply_routine(prof: dict, v) -> bool:
    """พับกิจวัตรลงการ์ด. คืน True เมื่อมีอะไรเปลี่ยน.

    ⚠️ **ของผู้เขียนชนะเสมอ** — รูปเดียวกับ `core_src` ของ P1: ถ้าเจ้าของเรื่องเขียนกิจวัตรไว้เอง
    AI เขียนทับไม่ได้ ไม่ว่าจะมั่นใจแค่ไหน"""
    if not isinstance(prof, dict) or not isinstance(v, dict):
        return False
    if str(prof.get("routine_src") or "") == "author":
        return False
    r = _clean_routine(v)
    if _routine_answered(prof) and r == _clean_routine(prof.get("routine")):
        return False
    prof["routine"] = r                # เขียนแม้ `{}` — นั่นคือหมุดที่ทำให้เลิกถามคนนี้
    prof.setdefault("routine_src", "ai")
    return True

def asleep_now(prof: dict, index: dict, cfg: dict = None) -> bool:
    """คนนี้น่าจะหลับอยู่ตอนนี้ไหม ตามกิจวัตรของเขาเอง — `False` เมื่อไม่รู้.

    เดินวงกลม 24 ชม.: นอน `night` ตื่น `morning` แปลว่าช่วง night→dawn คือช่วงหลับ ซึ่งคร่อมเที่ยงคืน
    🔑 ตอบ False เมื่อไม่มีข้อมูล ไม่ใช่เดาว่าตื่น — สองอย่างนี้ต่างกันตรงที่อย่างหลังจะทำให้เครื่อง
       *อ้าง* เรื่องที่มันไม่รู้ และผู้เล่าจะเขียนตามนั้นทันที"""
    r = _clean_routine((prof or {}).get("routine"))
    wake, sleep = r.get("wake"), r.get("sleep")
    if not wake or not sleep or wake == sleep:
        return False
    order = list(ROUTINE_PARTS)
    now = daypart(index or {}, cfg)
    if now not in order:
        return False
    i_now, i_wk, i_sl = order.index(now), order.index(wake), order.index(sleep)
    if i_sl > i_wk:                     # นอนดึก ตื่นเช้า: ช่วงหลับคร่อมเที่ยงคืน
        return i_now >= i_sl or i_now < i_wk
    return i_sl <= i_now < i_wk         # กลางวันนอน (คนเข้ากะดึก) — วงเดียวกัน อ่านตรง ๆ

def routine_habit(prof: dict, index: dict, cfg: dict = None) -> str:
    """สิ่งที่คนนี้ *มักจะ* ทำในช่วงเวลานี้ของวัน · "" เมื่อไม่ได้บอกไว้.

    ⏳ ถ้าช่วงนี้ไม่ได้ถูกเขียนไว้ **ถอยไปหาช่วงก่อนหน้าที่มีคำตอบ** — ตารางกิจวัตรไม่มีวันครบ 6 ช่วง
    เพราะ `ROUTINE_MAX` ยอมให้เก็บได้ 4 (กันการ์ดโตทุกครั้งที่มีคนถาม) ⇒ ช่องว่างเป็นเรื่อง*โครงสร้าง*
    ไม่ใช่โมเดลตอบไม่ครบ ⇒ ไปกด directive ให้ตอบครบก็แก้ไม่ได้ และไม่ฟรีด้วย
    วัดบนการ์ดจริง 4/4 ใบ (2026-08-29): โมเดลเขียน `morning`/`afternoon`/`evening` ทุกใบ ⇒ **ช่วงเที่ยง
    (`noon` = 12:00-14:00 ของทุกวันในเกม) ไม่มีใครตอบได้เลยสักใบ** แล้วตัวป้อนคิวก็เงียบทั้งช่วง
    ทั้งที่เป็นกลางวันที่คนทำงานกันอยู่. ถอยแล้วได้งานที่ *เข้าคิวได้จริง* คืนมา 4/4 ใบ
    🔑 ถอย *ย้อนเวลา* เท่านั้น ไม่วนข้ามวัน — กิจวัตรกลางคืนไม่ใช่คำตอบของเช้ามืด. และไม่มีตารางเวลา
       ชุดที่สองเกิดขึ้นที่นี่: ลำดับมาจาก `ROUTINE_PARTS` ซึ่งเรียงตาม `TIME_ANCHORS` อยู่แล้ว
    ⚠️ ยาม "สภาพ ไม่ใช่งาน" ยังทำงานตามเดิมที่ `_routine_feed` — วัดแล้ว `night` ที่ถอยไปเจอ
       `evening`="พักผ่อน" ถูกกันไว้เอง (+0 ใบ) ซึ่งถูกต้อง: คนควรได้นอน ไม่ใช่ได้งาน"""
    r  = _clean_routine((prof or {}).get("routine"))
    bp = r.get("by_part") or {}
    part = daypart(index or {}, cfg)
    got = str(bp.get(part) or "")
    if got or part not in ROUTINE_PARTS:
        return got
    for earlier in reversed(ROUTINE_PARTS[:ROUTINE_PARTS.index(part)]):
        if bp.get(earlier):
            return str(bp[earlier])
    return ""

# ═══ ลู่งานของ NPC · P4① — กิจวัตร → คิวงาน (2026-08-29-tasklane) ═══════════════════════════
# 💥 ต้นเหตุที่สองของ "วนงานซ้ำ": **ไม่มีตัวป้อนคิว**. วัดจาก snapshot 3,111 ใบ — คิว todo
#    **ว่าง 62.5% · มีใบเดียว 30.2% · แตะเพดาน 5 แค่ 2%** ⇒ ไม่มีงานให้สลับไปทำ ก็วนใบเดิม
#    (และนี่คือเหตุผลที่เจ้านายขอขยายเพดาน 5→10 *เพียว ๆ* จะไม่เปลี่ยนอะไรเลย)
#
# ตัวป้อนตัวนี้ **ฟรี** — ไม่เรียกโมเดลสักตัว. `routine.by_part` ลงไปแล้วตั้งแต่ 2026-08-28 และมี
# ผู้อ่านคนเดียวคือ `where_hints_for` (ใช้เดาว่าเขาอยู่ไหน) — ไม่เคยมีใครเอามันมาเป็น *งาน* เลย
# 🔑 รอย "มีกลไกครบแล้วแต่ไม่มีตัวป้อน" กลับด้าน: ของถูกเก็บมาครบ แต่ไม่มีใครใช้
#
# ⚠️ สามกำแพงที่ทำให้มันไม่กลายเป็นการ *สั่ง*:
#   ① เติมเฉพาะตอนคิว **ว่างสนิท** — ไม่มีวันเบียดงานจริงที่ค้างอยู่
#   ② ป้อนได้ **ครั้งเดียวต่อช่วงของวัน** — ไม่ใช่ทุกเทิร์น (ไม่งั้นตัวละครจะมี "กินข้าวเช้า" ไม่รู้จบ)
#   ③ กิจวัตรที่เป็น *สภาพ* ไม่ใช่ *งาน* (`นอนหลับ` `พักผ่อน` `รอ…`) **ไม่เข้าคิว** — วัดแล้ว 27%
#      ของงานที่เคยอยู่ในคิวเป็นแบบนี้ และเป็นใบที่ค้างนานที่สุดพอดี. ที่นี่ใช้รายการคำได้เพราะ
#      **เครื่องเป็นคนเขียนคำพวกนี้เข้าไปเอง** — ต่างจากของที่โมเดล/ผู้เขียนส่งมา ซึ่งห้ามลบทิ้ง
# 🩸 **ห้ามยืม `_PLAN_PASSIVE_RE` ของชั้น `plan` มาใช้ตรงนี้** (ผมยืมในร่างแรกแล้ว `นอนหลับ` หลุดเข้าคิว)
#    ยามสองตัวนี้ตอบ *คนละคำถาม*: ชั้น plan ถามว่า **"ขั้นนี้เป็นการรอไหม"** (รอ/สังเกต/เฝ้า) ส่วนที่นี่
#    ถามว่า **"นี่เป็นสภาพของร่างกาย ไม่ใช่งานที่มือทำไหม"** (นอน/พัก/หลับ). `นอนหลับ` ไม่ใช่การ *รอ*
#    แต่เป็น *สภาพ* — และการไปเติมคำลงในยามของลู่อื่นเพื่อให้ลู่ตัวเองผ่าน คือการเปลี่ยนกฎของคนอื่นเงียบ ๆ
#    🔑 ยามที่ชื่อเดียวกันแต่ตอบคนละคำถาม ต้องเป็นคนละตัว
_TODO_STATE_LIKE_RE = re.compile(
    r'^\s*(นอน|หลับ|พัก|รอ|เฝ้า|สังเกต|ระวัง|จับตา|ดูท่าที|ติดตาม|นั่งเฉย|อยู่เฉย|ว่าง'
    r'|sleep|rest|nap|idle|wait|awaits?|watch|observes?|linger)')

def _routine_feed(db: Path, index: dict, cfg: dict, turn: int) -> int:
    """กิจวัตรของช่วงเวลานี้ → คิวงาน สำหรับคนที่คิวว่างสนิท. คืนจำนวนใบที่ป้อนเข้าไป."""
    base = db / "NPCs"
    if not base.is_dir():
        return 0
    part = daypart(index or {}, cfg)
    if not part:
        return 0
    stamp = f"{H.clock_day(index)}:{part}"
    now   = absolute_minutes(index)
    fed   = 0
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        prof = H.load_json(d / "Profile.json")
        if not prof.get("npc_id"):
            continue
        if H.is_dead_row(prof):
            continue                                    # ⓪ deadstate: คนตายไม่มีกิจวัตรประจำวัน
        if [t for t in (prof.get("todo") or []) if isinstance(t, str) and t.strip()]:
            continue                                    # ① คิวไม่ว่าง = ไม่แตะ
        if str(prof.get("routine_fed") or "") == stamp:
            continue                                    # ② ช่วงนี้ป้อนไปแล้ว
        habit = H._todo_key(H.routine_habit(prof, index, cfg))
        prof["routine_fed"] = stamp                     # ประทับแม้ไม่ได้ป้อน — เงียบก็ต้องเงียบต่อ
        if habit and not H._TODO_STATE_LIKE_RE.match(habit):   # ③ สภาพ ไม่ใช่งาน
            prof["todo"]       = [habit]
            prof["todo_clock"] = now
            # P4 · ประทับ *ที่มา* ไว้ตั้งแต่ต้นทาง — ปลายทางถึงจะแยกออกว่าใบนี้คือกิจวัตรที่เครื่อง
            # หว่านเอง ไม่ใช่สิ่งที่ฉากบอกว่าเขากำลังทำ. วัดจริงก่อน P4: การ์ดที่มีทั้ง routine และ
            # todo/plan **ซ้ำข้อความกัน 5 จาก 6 ใบ = 83.3%** เพราะไม่มีใครรู้ว่ามันมาจากที่เดียวกัน
            _tm = prof.get("todo_meta")
            prof["todo_meta"] = {**(_tm if isinstance(_tm, dict) else {}),
                                 habit: H._todo_meta_clean({**((_tm or {}).get(habit) or {}),
                                                          "src": "routine"})}
            fed += 1
        H.save_json(d / "Profile.json", prof)
    return fed

# ─── P5c · ข้อเสนอว่าคนที่ไม่ได้อยู่ในฉาก "น่าจะอยู่ไหน" (2026-08-28-wherehint) ─────────────────
# 🔑🔑 **นี่คือข้อเสนอ ไม่ใช่คำสั่ง และไม่มีอะไรถูกเขียนลงการ์ดจากที่นี่เลย** — เครื่องคิดแล้วยื่นให้
#      Auditor รอบสองตัดสิน ซึ่งเป็นตัวเดียวที่เห็นบริบทที่กฎมองไม่เห็น (กำลังขับยาน · ถูกจับไว้ ·
#      เพิ่งลั่นวาจาว่าจะรอตรงนี้). แผนเขียนเหตุผลไว้ตรง ๆ: *ค่าที่เต็มควรเปลี่ยนน้ำหนัก ไม่ใช่สั่งทับ*
#      — ถ้าปวดฉี่เต็มแล้วโค้ดย้ายคนไปห้องน้ำเอง ตัวละครจะเป็นหุ่นยนต์ และผู้เล่นจะเจอคนในห้องน้ำตลอด
#
# 🔑 คิดตอนถูกถาม ไม่ใช่คิดทุกเทิร์นสำหรับทุกคน: เดินเฉพาะคนที่ *ไม่ได้อยู่ในฉาก* และ *อยู่ในชุดที่
#    รอบสองกำลังจะถามอยู่แล้ว* (≤ NPC_LABEL_MAX_NPCS ใบ) — ไม่ใช่ 104 ใบทั้งคลัง (บทเรียน menu_speed:
#    ต้นทุนที่โตตามข้อมูลสะสม ห้ามวางบนเส้นทางที่เดินทุกเทิร์น)
def where_hint(prof: dict, geo: dict, index: dict, cfg: dict = None) -> str:
    """ประโยคสั้น ๆ ว่าคนนี้ *น่าจะ* อยู่ไหนและกำลังทำอะไร · "" เมื่อเครื่องไม่มีอะไรจะเสนอ.

    เรียงลำดับน้ำหนักตามที่แผนล็อกไว้ — เรื่องที่ *แน่กว่า* มาก่อน:
      ① หลับอยู่ตามกิจวัตรของเขาเอง → ที่ที่เขานอน (ถ้ารู้)
      ② มิเตอร์ถึงแถบที่มีชื่อ → ห้องที่รับมือได้ (ใช้ป้ายห้องจาก P4)
      ③ กิจวัตรประจำช่วงเวลานี้ → สิ่งที่เขามักทำตอนนี้
    ⚠️ ทั้งสามข้อพูดด้วยคำว่า "น่าจะ/likely" เสมอ และไม่มีข้อไหน *สั่ง* ให้ Auditor เขียนตาม"""
    if not isinstance(prof, dict):
        return ""
    bits = []
    if asleep_now(prof, index, cfg):
        bits.append("asleep by their own routine")
        _bed = str(prof.get("where") or "").strip()
        if _bed:
            bits.append(f"last known at \"{_bed}\"")
    else:
        want = [t for _u, _m, t in H._needs_wanting(prof.get("now") or {})]
        if want:
            place, hit = best_place_for(geo or {}, want)
            if place:
                bits.append(f"needs to {' and '.join(hit)} — \"{place}\" serves that")
        habit = H.routine_habit(prof, index, cfg)
        if habit:
            bits.append(f"usually {habit} at this hour")
    return " · ".join(bits)

def where_hints_for(profs: dict, db: Path, index: dict, cfg: dict = None) -> dict:
    """{npc_id: ข้อเสนอ} เฉพาะคนที่ไม่ได้อยู่ในฉาก — ป้อนเข้ารอบสองเป็น `where_hint`.

    ⚠️ รับการ์ดที่คนเรียก **อ่านมาแล้ว** ไม่อ่านเอง: ร่างแรกอ่าน Profile.json ซ้ำ ทำให้เส้นทางที่ร้อน
    ที่สุดของระบบอ่านการ์ดใบเดียวกันสามรอบต่อเทิร์น (ตัวสร้างแถว · ตัวนี้ · ตัวเช็คกิจวัตร)
    🔑 ผูกกับ *ชุดที่รอบสองกำลังจะถามอยู่แล้ว* (≤ NPC_LABEL_MAX_NPCS ใบ) ไม่ใช่ทั้งคลัง — ต้นทุนที่
       โตตามข้อมูลสะสม ห้ามวางบนเส้นทางที่เดินทุกเทิร์น (บทเรียน menu_speed)"""
    geo  = H.load_json(db / "World" / "01_Geography.json")
    turn = int((index or {}).get("current_turn", 0) or 0)
    out = {}
    for nid, prof in (profs or {}).items():
        if not isinstance(prof, dict) or in_scene_now(prof, turn):
            continue                       # อยู่ในห้องแล้ว — ฉากตอบเรื่องที่อยู่ของเขาเองอยู่แล้ว
        h = where_hint(prof, geo, index, cfg)
        if h:
            out[str(nid)] = h
    return out

def npc_row_turn(n: dict) -> int:
    """The turn the Auditor last WROTE about this character (falling back to presence for saves
    written before the two were split). This is the bookkeeping stamp, and the working set below is
    built on it deliberately: a character who stepped out but whose agenda is still running has to
    stay in the prompt, or the model loses the thread on the very people it was told to keep living
    offscreen. Presence (`last_seen_turn`) answers a different question and belongs to the drawer."""
    if not isinstance(n, dict):
        return -9999
    v = n.get("last_row_turn")
    if v is None:
        v = n.get("last_seen_turn", -9999)
    try:    return int(v)
    except (TypeError, ValueError): return -9999

# How many just-played turns still count as "in the scene". Not a grace period bolted onto a correct
# answer — it is the answer's resolution. A scene is a conversation, and a character can be in the
# room through an exchange the Auditor writes nobody's row for; requiring a fresh yes EVERY turn
# would make the panel flicker on the model's silence rather than on the story. It is also what makes
# "no answer = no renewal" safe: a missed row costs nothing, so the engine never has to guess.
#
# 2, measured rather than picked (เจ้านายเคาะ 2026-08-09, after the first live turn). `rena` is in
# the Zombie Apocalypse scene almost continuously, and across those 247 turns the Auditor skipped
# her row for exactly one turn NINE times, for three turns once, and for twenty-four once (she had
# actually left). So the runs the window has to absorb are one turn long:
#     window 1 → 11 wrong disappearances · window 2 → 2 · window 3 → 2
# 2 buys every point of accuracy 3 does and returns a turn of latency for free. Going to 1 would cost
# nine flickers to save one more turn — the only paid step on the curve, and the wrong one.
SCENE_PRESENCE_TURNS = 2

def in_scene_during(prof: dict, played_turn: int) -> bool:
    """The one place the window arithmetic lives — endpoints, cues and the freeze all reach it, and
    the two entry points below differ ONLY in which turn number they are holding. Written this way
    for the reason `_auditor_recall_budget` was: the same comparison spelled out at four call sites
    is the same comparison right up until one of them is edited and the others are not.

    `played_turn` is the turn whose scene has happened (mid-request, that is the turn being played).
    A window of N counts that turn and the N-1 before it.

    deadstate (2026-09-05): คนที่ถูกยืนยันว่าตาย **ไม่อยู่ในฉาก ตลอดกาล** — ปิดที่นี่ที่เดียวเพราะนี่คือ
    ประตูเดียวของคำถาม "ใครอยู่ตรงนี้" (คอมเมนต์ที่ :6697 ประกาศไว้เอง) ⇒ `_in_scene_ids`,
    `in_scene_now`, `force_present_npcs` และครึ่งในฉากของ `_label_row_ids` ได้ยามพร้อมกันหมด
    โดยไม่มีใครต้องจำว่าต้องเช็ก. `last_seen_turn` ของเขายังอยู่ครบ — เราตอบว่า "ไม่อยู่" ไม่ได้ลบ
    ความจำว่าเขาเคยอยู่."""
    if not isinstance(prof, dict) or H.is_dead_row(prof):
        return False
    try:    seen = int(prof.get("last_seen_turn", 0) or 0)
    except (TypeError, ValueError): return False
    return seen >= int(played_turn) - (SCENE_PRESENCE_TURNS - 1)

def in_scene_now(prof: dict, turn: int) -> bool:
    """Same question asked from OUTSIDE a turn, where `turn` is the index's current_turn — the turn
    about to be played, because log_turn stamps current_turn+1 at the end of the request that
    produced the last scene. The turn whose scene actually exists is therefore turn-1, and that
    single subtraction is the whole difference between this and in_scene_during."""
    return in_scene_during(prof, int(turn) - 1)

def _in_scene_ids(db: Path, played_turn: int) -> set:
    """The folder names of everyone in the scene, read from disk. Callers that already hold a
    Profile.json ask in_scene_during directly; this is for the ones that need the whole set."""
    base = db / "NPCs"
    if not base.is_dir():
        return set()
    out = set()
    for d in base.iterdir():
        if d.is_dir() and in_scene_during(H.load_json(d / "Profile.json"), played_turn):
            out.add(d.name)
    return out

def fmt_away(mins) -> str:
    """In-game minutes → the shortest honest phrase ("40m", "6h", "2d3h").

    Rounded DOWN at every step, and that is a rule rather than an accident: this number is handed
    to a model that will write a scene out of it, and "he has been gone 2 days" reading as three is
    a continuity error the story then has to live with. Under-stating can only make the model
    describe a shorter absence than happened, which the scene itself can correct."""
    try:    m = max(0, int(mins))
    except (TypeError, ValueError): return ""
    if m < 60:
        return f"{m}m"
    h, d = m // 60, m // 1440
    return f"{h}h" if h < 24 else (f"{d}d{h - d * 24}h" if h % 24 else f"{d}d")

def _away_minutes(prof: dict, now_min: int):
    """How much STORY time has passed since this character was last in the room — or None when the
    save has never recorded them being in one.

    Minutes, never turns, for the reason the offscreen todo tier already uses them: a player can
    talk for forty turns inside twenty in-game minutes, so a turn count would report an errand as
    a week's absence. None rather than 0 because "we have no idea" and "they just left" are
    different sentences, and the drawer should be able to say nothing instead of guessing."""
    if not isinstance(prof, dict):
        return None
    v = prof.get("away_clock")
    if v is None:
        return None
    try:    return max(0, int(now_min) - int(v))
    except (TypeError, ValueError): return None

def relevant_npcs(npcs: list, turn: int, window: int = 12, cap: int = 12) -> list:
    """Curated working window: NPCs written about within `window` turns, most-recent first, capped. The full set stays on disk (data permanent); this only bounds what the prompt shows."""
    recent = [n for n in npcs if isinstance(n, dict) and turn - npc_row_turn(n) <= window]
    recent.sort(key=npc_row_turn, reverse=True)
    return recent[:cap]

def npc_plan_nudges(npcs: list, turn: int, index: dict, cfg: dict) -> list:
    """Deterministic free-will nudges (no LLM) — the engine pushes a living world when the model
    coasts. One trigger: TIME_GAP — last turn's story time skipped ≥ npc_beat_gap_hours, so every
    planning NPC has lived through the gap and should surface offscreen progress. Fed to the Auditor
    via world_ctx (it writes intent BEFORE the Narrator runs) and echoed into
    directors_briefing.signals for the Narrator. Capped so a crowded scene can't flood the prompt.

    PLAN_STALL (an in-scene plan_step that hadn't moved in N TURNS) was removed 2026-07-28: turns
    measure the CONVERSATION, not the world. A player who talks for 40 turns in one room has spent
    twenty in-game minutes, and the old counter would shove every NPC's agenda forward anyway. What
    replaces it is condition-based: the Auditor reports `blocked`, and a plan that stays blocked
    is retired (apply_npcs). Turn numbers stay exactly where they are honest — as ADDRESSES, for
    recall/history/logs — never as a measure of elapsed time."""
    cfg = cfg or {}
    nudges = []
    gap_h = int(cfg.get("npc_beat_gap_hours", 6))
    last_gap = int(index.get("last_time_gap_hours", 0) or 0)
    if last_gap >= gap_h:
        # Said in a unit a person actually thinks in, and asked for movement PROPORTIONAL to it.
        # Both used to be flat: the cue read "~26280h of story time just passed" after a three-year
        # jump, and asked for the same single step forward it asks for after six hours. A world
        # that moves one step whether it slept a night or lived a decade is a world that does not
        # know time passed at all.
        nudges.append(f"TIME_GAP: {_human_gap(last_gap)} of story time just passed — NPCs with plans "
                      f"lived through it; advance their plan/goal offscreen and surface the visible "
                      f"result now, moving them {_gap_scale_hint(last_gap)}")
    return nudges[:3]

def _human_gap(hours: int) -> str:
    """Elapsed hours → the unit a person would say it in. A number nobody can picture is a number
    the model cannot write a scene against."""
    def _n(v, unit):                      # "1 day", not "1 days" — the cue is read, not parsed
        return f"~{v} {unit}" + ("" if v == 1 else "s")
    h = max(0, int(hours or 0))
    if h < 48:
        return f"~{h}h"
    d = h // 24
    if d < 14:
        return _n(d, "day")
    if d < 60:
        return _n(d // 7, "week")
    if d < 365:
        return _n(d // 30, "month")
    y, rem = divmod(d, 365)
    return _n(y, "year") + (f" {_n(rem // 30, 'month')[1:]}" if rem >= 30 else "")

def _gap_scale_hint(hours: int) -> str:
    """How far the world should have moved across a gap this size. Tiers, not a formula: the point
    is to tell the model whether it is narrating a morning-after or a different era."""
    d = max(0, int(hours or 0)) // 24
    if d < 2:
        return "by one step"
    if d < 30:
        return "by several steps — errands finish, short plans complete, news travels"
    if d < 365:
        return ("through whole stages — plans conclude or fail outright, people move, take up new "
                "roles, form and break ties, and the place itself shows the season's wear")
    return ("across an ERA — treat plans as long since resolved; people have aged, some are gone, "
            "roles and alliances have turned over, buildings and goods have worn or been replaced, "
            "and anything left untended has decayed. Nothing should look untouched")
