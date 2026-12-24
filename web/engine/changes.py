"""Turn transaction, new cast, appearance and clothes

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from pathlib import Path
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
def _new_cast_slug(given_id: str, name: str) -> str:
    """id ของคนใหม่ ให้เข้ารูปเดียวกับ 56 ใบที่มีอยู่ — ตัวพิมพ์เล็ก คั่นด้วยขีด.

    ทั้งระบบวันนี้เป็น `yumi-walkner` / `nebula-parker` ล้วน · `_safe_name` เพียว ๆ คืน `Kage_Mori`
    (ขีดล่าง + ตัวใหญ่) ซึ่งจะกลายเป็นใบแปลกปลอมใบแรกในคลัง. ชื่อไทยผ่าน `_safe_name` ได้อยู่แล้ว
    (`isalnum()` เป็นจริงกับอักษรไทย) จึงเป็นทางถอยที่ใช้ได้เมื่อโมเดลไม่ส่ง id มา."""
    raw = str(given_id or name or "").strip().lower().replace("_", "-").replace(" ", "-")
    return H._safe_name(raw).strip("-")


def _new_cast_rows(out: dict, db: Path, turn: int, narration: str = "") -> list:
    """คนที่ **บทเทิร์นนี้พาขึ้นเวทีเป็นครั้งแรก** → แถวที่ `apply_npcs` จะสร้างการ์ดให้.

    🔑🔑 **ตารางใบที่สอง แยกขาดจาก `_labels_to_card_rows`** — ห้ามผ่อนกำแพง "ห้ามสร้างใครใหม่"
    ของ `_label_npc_id` เด็ดขาด. เหตุผลเดียวกับที่ `_npc_mention_index` ต้องแยกจาก
    `_npc_identity_map`: ใบนั้นตัดสิน *ว่าใบนี้คือใคร* (เดาผิด = เขียนทับคนจริง = ข้อมูลหาย)
    ส่วนใบนี้ตัดสิน *ว่ามีคนใหม่ไหม* (เดาผิด = การ์ดเกินมาใบเดียว ที่ลบทิ้งได้). คนละราคา คนละตาราง.

    ทำไมอยู่รอบสอง ไม่ใช่รอบแรก: รอบสองอ่าน **บทที่เขียนจบแล้ว** — ตอนรอบแรกตอบ บทยังไม่มีอยู่
    จึงยังไม่มีใครถูกแนะนำ. และรอบสองถือ roster อยู่ในมือแล้ว ⇒ ไม่ต้องยิงคอลเพิ่มสักคอล.

    ยาม 5 ตัว ทุกตัวเป็น **กำแพงเชิงโครงสร้าง** ไม่ใช่สวิตช์:
      ① ชื่อต้องโผล่ใน **บทจริง** — โมเดลเสกคนที่ผู้อ่านไม่เคยเห็นขึ้นมาไม่ได้
      ② ชนชื่อ PC = ทิ้ง (`pc_identity_keys` ใบเดียวกับ `drop_pc_profiles`). ของจริงเคยพลาดมาแล้ว:
         `Zombie Apocalypse/NPCs/gus` คือแถวผีที่ไม่มี core/bio/descriptor ซึ่งเกิดจากทางนี้พอดี
      ③ ชี้ไปที่คนที่ **มีการ์ดอยู่แล้ว** = ทิ้งทั้งใบ — ลู่การ์ดปกติเป็นเจ้าของเขา สองลู่เขียนคนเดียวกัน
         ในเทิร์นเดียวคือรูปของการดริฟต์
      ④ `present` มาจากคำตอบของโมเดล **เท่านั้น** — กฎ 08-09 ห้ามถอย: 120 เทิร์นที่บทพิมพ์ "พอล"
         มี 41 ที่เขาไม่อยู่ ⇒ "ถูกบทเอ่ยชื่อ" ไม่เคยแปลว่า "อยู่ในห้อง" แม้แต่กับคนที่เพิ่งถูกแนะนำ
      ⑤ เพดาน `NEW_CAST_MAX` ต่อเทิร์น

    `name_known=True` ไม่ใช่การเดา แต่เป็นผลของเกณฑ์เอง: ประตูนี้เปิดเฉพาะเมื่อ **บทเขียนชื่อเขาออกมา**
    และบทคือสิ่งที่ผู้เล่นอ่าน ⇒ ผู้เล่นรู้ชื่อนั้นแล้วจริง ๆ."""
    if not H.CARD_LANE_SECOND_PASS:
        return []
    fresh = out.get("new_cast")
    if not isinstance(fresh, list) or not fresh:
        return []                                  # ช่องว่างคือคำตอบปกติของเทิร์นส่วนใหญ่
    hay = H._norm_name(narration or "")
    if not hay:
        return []                                  # ไม่มีบท = ยาม ① ตรวจอะไรไม่ได้ ⇒ ไม่รับสักใบ
    pc_keys = H.pc_identity_keys(db)
    idmap = H._npc_mention_index(db)
    rows, taken = [], set()
    for n in fresh:
        if not isinstance(n, dict):
            continue
        name = str(n.get("name") or "").strip()
        if len(name) < H.NPC_MENTION_MIN:
            continue
        nkey = H._norm_name(name)
        if not nkey or nkey not in hay:            # ① บทไม่ได้เขียนชื่อนี้
            continue
        if nkey in pc_keys:                        # ② PC ไม่ใช่ NPC ตลอดกาล
            continue
        desc = str(n.get("descriptor") or "").strip()
        if H._npcs_mentioned(name, idmap):           # ③ ผิวชื่อนี้ชี้ไปที่คนที่มีการ์ดแล้ว
            continue
        nid = _new_cast_slug(n.get("id") or n.get("npc_id") or "", name)
        if not nid or nid in taken:
            continue
        if (db / "NPCs" / nid).is_dir():           # ③ (ต่อ) id ชนใบที่มีอยู่จริงบนดิสก์
            continue
        row = {"npc_id": nid, "name": name, "name_known": True}
        if desc:
            row["descriptor"] = desc
        for k in ("mood", "intent", "where"):
            if str(n.get(k) or "").strip():
                row[k] = str(n[k]).strip()
        if isinstance(n.get("present"), bool):     # ④ เงียบ = ไม่ได้แปลว่าอยู่
            row["present"] = n["present"]
        else:
            row["present"] = False
        taken.add(nid)
        rows.append(row)
        if len(rows) >= H.NEW_CAST_MAX:              # ⑤
            break
    return rows

# ─── Apply Changes ───────────────────────────────────────────────────────────

# ════════════════════════════════════════════════════════════════════════════
#  §16 · APPLYING CHANGES — transactions, stats, purchase guard
#       ลงมือเปลี่ยนค่าจริง: ของ · เงิน · ค่าสถานะ · ยามซื้อของ
# ════════════════════════════════════════════════════════════════════════════
def _item_label(x) -> str:
    """Display name for an inventory entry that may be a bare string or a {id,name} object."""
    if isinstance(x, dict):
        return H._as_text(x.get("name") or x.get("id"))
    return H._as_text(x)

def _auditor_change_digest(ao: dict) -> dict:
    """Compact, language-neutral summary of what the Auditor changed this turn, for the Play UI's
    per-turn confirmation chip — so a SUCCESSFUL Auditor pass is visible instead of silent. Only
    non-empty facets are included; an all-empty dict means 'ran, nothing changed'."""
    d = {}
    stat = {k: v for k, v in (ao.get("stat_changes") or {}).items()
            if isinstance(v, (int, float)) and v}
    if stat:
        d["stat"] = stat
    inv = ao.get("inventory_changes") or {}
    add = [n for n in (_item_label(x) for x in (inv.get("add") or [])) if n]
    rem = [n for n in (_item_label(x) for x in (inv.get("remove") or [])) if n]
    if add: d["inv_add"] = add
    if rem: d["inv_remove"] = rem
    cur = inv.get("currency") or ao.get("currency_change") or 0
    if isinstance(cur, (int, float)) and cur:
        d["currency"] = cur
    loc = H._as_text((ao.get("location_update") or {}).get("name"))
    if loc:
        d["loc"] = loc
    if ao.get("new_law"):
        d["law"] = True
    ts = ao.get("turn_summary") or {}
    lore = 0
    for key in ("world_changes", "new_knowledge"):
        v = ts.get(key)
        if isinstance(v, (list, tuple)):
            lore += sum(1 for x in v if H._as_text(x))
    notes = ts.get("important_notes")
    lore += sum(1 for x in (notes if isinstance(notes, (list, tuple)) else [notes]) if H._as_text(x))
    if lore:
        d["lore"] = lore
    return d

def _auditor_summary_view(ao: dict) -> dict:
    """The turn recap the Auditor already produced (turn_summary) — surfaced to the Play UI so the
    post-Nara 'summary' phase has something real to show. No extra model call: this reshapes fields
    the Auditor emitted in the same pass. Lists are coerced (list/str tolerant)."""
    ts = ao.get("turn_summary") or {}
    def _lst(v):
        return [t for t in (H._as_text(x) for x in (v if isinstance(v, (list, tuple)) else [v])) if t]
    return {
        "action":  H._as_text(ts.get("player_action")),
        "learned": _lst(ts.get("new_knowledge")),
        "world":   _lst(ts.get("world_changes")),
        "notes":   _lst(ts.get("important_notes")),
    }

def purchase_guard(cfg: dict) -> bool:
    """Is a spend the PC cannot afford allowed to fail as a whole transaction?

    ON (default) goods and payment stand or fall together. OFF restores the original two
    independent writes exactly, so flipping this back is a true revert."""
    return bool((cfg or {}).get("purchase_guard", True))

def _apply_transaction(auditor_out: dict, db: Path, cfg: dict) -> list:
    """Goods and payment, settled as ONE act. Returns backstage cues for the Narrator.

    The bug this closes (sweep 2026-07-31, item 5) is not a model failure — it is the only one of
    the five that was not. The Auditor sent `currency:-150` correctly, the prompt already told it
    to fail an unaffordable action, and it could see `cur:0` on the bar. What was missing was here:
    the goods were written by one call and the money by another, and the money's floor
    (`max(0, 0-150)` = 0) failed SILENTLY. Nothing told the first call the payment had not gone
    through, so the item stayed in the pack and the purchase was free.

    Two rules, both เจ้านายเคาะ 2026-08-02:
      · a shortfall on a turn that ADDS something is refused whole — no goods, no money moved.
        The `remove` half goes with it: a trade-in is one act, and the payload cannot tell an
        unrelated drop from the thing being handed over, so the honest reading is to refuse the
        trade rather than half-perform it.
      · a shortfall with NOTHING being added is a fine, a bribe, a robbery. There are no goods to
        withhold and being cleaned out is a real outcome, so the old floor stands — the PC pays to
        empty. It only stops being silent about it.

    LIMIT, stated plainly: nothing in this engine holds prices. This can answer "can they pay what
    the model said" and never "was 150 the right price for that sword"."""
    inv_ch = auditor_out.get("inventory_changes", {}) or {}
    # Normalized through the same reader the write path uses, so "is anything being bought" and
    # "what gets written" can never disagree — an entry that names nothing is not a purchase.
    adds   = [x for x in (inv_ch.get("add") or []) if H._inv_key(x)]
    rems   = [x for x in (inv_ch.get("remove") or []) if H._inv_key(x)]
    # hybrid: nested first, fallback top-level (precedence avoids double-count)
    try:    delta = int(inv_ch.get("currency") or auditor_out.get("currency_change") or 0)
    except (TypeError, ValueError): delta = 0
    bal = H.load_json(db / "PC" / "03_Inventory.json").get("currency", 0)
    try:    bal = int(bal)
    except (TypeError, ValueError): bal = 0
    # One flag for the whole function, including the CUES. "Off" has to mean the original two
    # independent writes AND the original silence — a revert that still narrates something new is
    # a near-revert, and the test that caught this (P6.2) is the reason the check is here and not
    # only on the refusal branch.
    guard = purchase_guard(cfg)
    short = guard and delta < 0 and bal + delta < 0

    if short and adds:
        # Refused: write NOTHING. action_success is set for the record and the Play UI; the cue is
        # what actually reaches the Narrator, which is why the refusal is spelled out there.
        auditor_out["action_success"] = False
        if not H._as_text(auditor_out.get("failure_reason")):
            auditor_out["failure_reason"] = "จ่ายไม่ไหว"
        return [f"CANNOT_AFFORD[price:{-delta}|balance:{bal}] — the PC cannot pay for this. The "
                f"exchange does NOT happen: they receive nothing and no money changes hands. Write "
                f"that refusal as part of the scene — the seller declines, the price is out of "
                f"reach, they put it back — and never narrate them leaving with the goods."]

    if rems or adds:
        H._apply_inventory(inv_ch, db)
    if delta:
        H._apply_currency(delta, db)
    if short:
        return [f"PAID_TO_EMPTY[owed:{-delta}|had:{bal}] — the PC could not cover the whole amount; "
                f"what they had is gone and they are at zero now. Do not narrate the debt as "
                f"settled — what is still owed stays owed."]
    return []

def apply_changes(auditor_out: dict, db: Path, cfg: dict = None) -> list:
    if auditor_out.get("stat_changes"):
        _apply_stats(auditor_out["stat_changes"], db)
    _apply_needs(auditor_out, db)
    cues = _apply_transaction(auditor_out, db, cfg or {})
    if auditor_out.get("new_law"):
        H._apply_law(auditor_out["new_law"], db)
    return cues

def _apply_needs(auditor_out: dict, db: Path) -> bool:
    """§6.3-6.4 · the one new schema field, plus the effort the model already reports.

    TWO INPUTS, ONE OF WHICH COSTS NOTHING. `body_needs` is the single field added for this whole
    round — closed labels, never numbers, because the engine owns every rate (the same wall that
    made the clock work: `action_scale` landed 17/17 where `action_minutes` landed 0/22). The other
    input is `stat_changes.st`, which the Auditor has been sending on every turn since long before
    this existed: spending yourself makes you hungry and thirsty, and nobody had to be asked."""
    pp   = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    if not isinstance(phys, dict) or not phys:
        return False
    moved = H.apply_body_needs(phys, auditor_out.get("body_needs") or {})
    # ⑩ เจ้านายเคาะ: *"NPC ใช้ mood ปกติ · PC เดาจากข้อความที่ผู้เล่นเขียน"* — เป็น**คำ ไม่ใช่เลข**
    # เหมือนฝั่ง NPC ทุกประการ. เก็บที่ 02_Mental.json เพราะเป็นเรื่องของใจ ไม่ใช่ร่างกาย.
    _mood = str(auditor_out.get("pc_mood") or "").strip()[:H.PC_MOOD_CHARS]
    if _mood:
        mp   = db / "PC" / "02_Mental.json"
        ment = H.load_json(mp)
        if isinstance(ment, dict) and ment.get("mood") != _mood:
            ment["mood"] = _mood
            H.save_json(mp, ment)
    try:    _st = int((auditor_out.get("stat_changes") or {}).get("st", 0) or 0)
    except (TypeError, ValueError): _st = 0
    if _st < 0:
        moved = H.spend_effort_on_needs(phys, -_st) or moved
    if moved:
        H.save_json(pp, phys)
    return moved

def _apply_stats(changes: dict, db: Path):
    pp = db / "PC" / "01_Physical.json"
    mp = db / "PC" / "02_Mental.json"
    phys = H.load_json(pp); mn = H.load_json(mp)
    m = {"hp":(phys,"hp"),"st":(phys,"stamina"),"mn":(mn,"mental_state")}
    cp = cm = False
    for k, d in changes.items():
        if k in m:
            obj, f = m[k]; obj[f] = clamp(obj.get(f,100)+d)
            if obj is phys: cp=True
            else: cm=True
    if cp: H.save_json(pp, phys)
    if cm: H.save_json(mp, mn)

# ─── PC appearance layer — what the eye can see (2026-07-29) ─────────────────
# The single thing every AI-roleplay tracker that came before us agrees on: what an LLM loses
# first in a physical scene is NOT the mood, it is "who took what off, where it went, and who is
# standing close enough to touch". SillyTavern-Tracker's whole default schema is that and nothing
# else — it carries no arousal meter at all. So this layer is deliberately the FIRST thing built
# and it is not gated behind any mature switch: torn clothes in a fight, a soaked coat, dressing
# for a formal call all use it.
#
# Slots, not prose (ST-Outfits' shape): a free-text "what they're wearing" line is something the
# model rewrites a little every turn until it no longer matches the story. Six enum slots cannot
# drift — and they let the ENGINE derive dress_state instead of asking the model for it, which is
# the house rule (the model sends labels, the program owns the conclusions).
OUTFIT_SLOTS  = ("head", "top", "top_under", "bottom", "bottom_under", "feet")
OUTFIT_UNDER  = ("top_under", "bottom_under")
OUTFIT_STATES = ("worn", "displaced", "removed", "none")   # none = not part of this outfit at all
OUTFIT_INIT   = {"head": "none", "top": "worn", "top_under": "worn",
                 "bottom": "worn", "bottom_under": "worn", "feet": "worn"}
# Derived dress_state ladder (never stored — recomputed from the slots every read).
DRESS_TIDY, DRESS_OPEN, DRESS_MESS, DRESS_BARE = "เรียบร้อย", "เปิดบางส่วน", "ยับเยิน", "ถอดแล้ว"
APPEAR_CAPS   = {"outfit_desc": 80, "grooming": 40, "removed_at": 60, "posture": 40}
POSITION_MAX, POSITION_CHARS = 4, 24

# ════════════════════════════════════════════════════════════════════════════
#  §17 · BODY · DRESS · INTIMACY — appearance, arousal, stage ladder
#       ร่างกาย · เสื้อผ้า · ความใกล้ชิด · บันไดความสัมพันธ์
# ════════════════════════════════════════════════════════════════════════════
def _outfit_of(phys: dict) -> dict:
    """Normalized slot map. A campaign written before this layer existed has no `outfit` key at
    all — it must read as FULLY DRESSED, never as naked, so the default is OUTFIT_INIT and only
    recognized slot/label pairs can override it."""
    out = dict(OUTFIT_INIT)
    raw = phys.get("outfit")
    if isinstance(raw, dict):
        for k, v in raw.items():
            lv = str(v).strip().lower()
            if k in OUTFIT_SLOTS and lv in OUTFIT_STATES:
                out[k] = lv
    return out

def dress_state_of(phys: dict) -> str:
    """Slots → one label for the tracker bar. Severity ladder: tidy → partly open → dishevelled →
    undressed. An underwear slot coming off outranks any amount of outer disarray."""
    o      = _outfit_of(phys)
    active = {k: v for k, v in o.items() if v != "none"}
    if not active:
        return DRESS_BARE
    removed   = [k for k, v in active.items() if v == "removed"]
    displaced = [k for k, v in active.items() if v == "displaced"]
    if len(removed) == len(active) or any(k in OUTFIT_UNDER for k in removed):
        return DRESS_BARE
    disturbed = len(removed) + len(displaced)
    if disturbed == 0:
        return DRESS_TIDY
    if disturbed >= 2 or removed:
        return DRESS_MESS
    return DRESS_OPEN

def _apply_appearance(au: dict, db: Path):
    """Apply the Auditor's appearance_updates. Labels only: an unrecognized slot or label KEEPS
    the stored value (same tolerance as _plan_scale_of), so a model inventing a field can never
    corrupt what the story already established.

    Text fields accept only NON-EMPTY strings on purpose — the output schema ships them as ""
    and a model that echoes the template back would otherwise wipe the PC's description every
    turn. `removed_at` is instead cleared by the ENGINE the moment nothing is off any more, so
    the one field that genuinely needs clearing never depends on the model remembering to."""
    if not isinstance(au, dict) or not au:
        return
    pp    = db / "PC" / "01_Physical.json"
    phys  = H.load_json(pp)
    dirty = False
    of = au.get("outfit")
    if isinstance(of, dict):
        cur = _outfit_of(phys)
        for k, v in of.items():
            lv = str(v).strip().lower()
            if k in OUTFIT_SLOTS and lv in OUTFIT_STATES and cur.get(k) != lv:
                cur[k] = lv; dirty = True
        if dirty:
            phys["outfit"] = cur
    for k, cap in APPEAR_CAPS.items():
        v = au.get(k)
        if isinstance(v, str) and v.strip():
            nv = v.strip()[:cap]
            if phys.get(k) != nv:
                phys[k] = nv; dirty = True
    pw = au.get("position_with")
    if isinstance(pw, (list, tuple)):                     # [] is meaningful (the PC stepped away)
        nv = [str(x).strip()[:POSITION_CHARS] for x in pw if str(x).strip()][:POSITION_MAX]
        if phys.get("position_with") != nv:
            phys["position_with"] = nv; dirty = True
    if dirty:
        # Engine-owned housekeeping: once everything is back on, the note about where the taken-off
        # pieces are left is stale by definition.
        if phys.get("removed_at") and not any(v == "removed" for v in _outfit_of(phys).values()):
            phys["removed_at"] = ""
        H.save_json(pp, phys)

def appearance_cues(db: Path) -> list:
    """Backstage cue for the visible layer, same channel as hp_condition_cues. Silent while the PC
    is tidy and standing alone, so an ordinary scene pays nothing; speaks only once something is
    actually off or someone is within reach."""
    phys = H.load_json(db / "PC" / "01_Physical.json")
    dr   = dress_state_of(phys)
    near = [x for x in (phys.get("position_with") or []) if str(x).strip()]
    if dr == DRESS_TIDY and not near:
        return []
    o    = _outfit_of(phys)
    off  = [k for k in OUTFIT_SLOTS if o.get(k) in ("displaced", "removed")]
    bits = []
    if off:
        bits.append("off/open: " + ",".join(f"{k}={o[k]}" for k in off))
    if phys.get("removed_at"):
        bits.append("left at: " + str(phys["removed_at"]))
    if near:
        bits.append("within reach: " + ",".join(str(x) for x in near))
    return [f"PC_APPEARANCE[dr:{dr}] — the PC's visible state of dress, authoritative: honor it "
            "exactly and never re-dress or undress the PC on your own"
            + (" — " + " · ".join(bits) if bits else "")]
