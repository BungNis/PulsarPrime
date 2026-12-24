"""Save migrators

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from datetime import datetime
from pathlib import Path
from web.engine.storage import _swallow
from web.engine.storage import clamp
from web.engine._host import H

# ── moved code ──
# ─── Save schema version + migration hook (Compat K2) ─────────────────────────────────────────────
# Old campaigns load today only thanks to defensive .get/.setdefault reads — there is no recorded
# notion of "which schema this save was written under", so a FUTURE change that *reshapes* a field (vs
# merely adding one) would break old saves silently. K2 stamps a version and provides an ordered,
# idempotent migration hook so such a change can TRANSFORM old data instead of breaking it. The
# machinery (backup-before-migrate, ordered run, retry-on-failure) runs any registered migrator first.
# v1→v2: trust/affection scale unified to 0-100 (see _migrate_v1_trust_scale).
# v2→v3: mature status system — PC/04_Intimate.json + the appearance/relationship fields that
#        campaigns played before 2026-07-29 have no keys for (see _migrate_v2_mature_layer).
# v3→v4: the bond + physical-continuity half of that shape is no longer gated on the mature switch,
#        so every save is given it (see _migrate_v3_bonds_always).
SCHEMA_VERSION = 8
_MIGRATORS: dict = {}      # from_version -> fn(db): migrate v -> v+1, MUST be idempotent

# ════════════════════════════════════════════════════════════════════════════
#  §2 · SCHEMA MIGRATION — upgrade old campaigns, seed new fields
#       ย้ายสคีมาแคมเปญเก่า + เติมช่องใหม่ (สำรองอัตโนมัติก่อนทุกครั้ง)
# ════════════════════════════════════════════════════════════════════════════
def _register_migrator(from_v: int):
    def deco(fn):
        H._MIGRATORS[from_v] = fn
        return fn
    return deco

def _campaign_schema(db: Path) -> int:
    return int((H.load_json(db / "Index" / "Turn_Index.json") or {}).get("schema_version", 0) or 0)

@_register_migrator(1)
def _migrate_v1_trust_scale(db: Path):
    """v1→v2: trust/affection were stored with no declared scale — the code's defaults implied 0-10
    while every model in practice wrote 0-100 (measured 2026-07-22: all 6 stored relationships across
    all campaigns were 50-90). v2 declares 0-100 official. Any leftover old-scale value (≤10 — in
    practice only the untouched default 5) is stretched ×10 onto the new scale; real 0-100 values
    pass through untouched. Idempotent: a stretched value lands >10, so a re-run leaves it alone."""
    base = db / "NPCs"
    if not base.is_dir():
        return
    for rp in base.glob("*/Relationships.json"):
        rel = H.load_json(rp)
        changed = False
        for k in ("trust", "affection"):
            v = rel.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 10:
                rel[k] = clamp(int(v * 10))
                changed = True
        if changed:
            H.save_json(rp, rel)

def seed_bond_shape(db: Path) -> int:
    """The half of the shape that EVERY campaign gets: bonds and physical continuity. Returns how
    many characters were given the relationship fields.

    Deliberately ADDITIVE ONLY — it writes a key when the key is absent and never touches a value
    that already exists, so it is idempotent by construction and a re-run after a partial failure
    is a no-op on whatever already landed.

    เจ้านายเคาะ 2026-07-31: what a character wants, fears and has refused, what everyone is wearing
    and how they are standing, and how flustered they are, are not adult-content features — they
    are how an NPC stops being a goldfish and how the prose stops re-dressing people. So this runs
    for every save at migration time, switch or no switch. The genuinely adult keys — the two
    permanent tracks — live in 04_Intimate.json, which this seeder creates."""
    ip = H.intimate_path(db)
    if not ip.exists() and (db / "PC").is_dir():
        # Fresh nested dicts per save. `dict(INTIMATE_INIT)` is a SHALLOW copy, so seeding two
        # campaigns in one process would hand them the same `firsts`/`body_sens` object — harmless
        # today because the result is serialised immediately, and a live bug the first time anyone
        # mutates one before saving.
        # Every dict/list value gets its own copy, for the reason the paragraph above gives — and
        # now covering `finish`/`pools` as well, which v6 added to the same literal.
        _seed = {k: (dict(v) if isinstance(v, dict) else (list(v) if isinstance(v, list) else v))
                 for k, v in H.INTIMATE_INIT.items()}
        _seed["body_sens"] = dict(H.BODY_SENS_INIT)
        H.save_json(ip, _seed)                   # the composure meter runs in every campaign now
    else:
        # …and an existing file gets the same keys added without touching anything else.
        _it = H.load_json(ip) if ip.exists() else None
        if isinstance(_it, dict) and _it:
            _ch = False
            for _k in ("firsts", "finish", "pools"):
                if not isinstance(_it.get(_k), dict):
                    _it[_k] = {}
                    _ch = True
            if not isinstance(_it.get("body_sens"), dict):
                _it["body_sens"] = dict(H.BODY_SENS_INIT)
                _ch = True
            if _ch:
                H.save_json(ip, _it)
    pp = db / "PC" / "01_Physical.json"
    phys = H.load_json(pp)
    if isinstance(phys, dict) and phys:
        for k, v in (("outfit", dict(H.OUTFIT_INIT)), ("outfit_desc", ""), ("grooming", ""),
                     ("removed_at", ""), ("position_with", []), ("posture", "standing")):
            phys.setdefault(k, v)
        H.save_json(pp, phys)
    # NPC relationship fields (รอบ 5) — same additive contract, and only for characters that have
    # a real bond on record. Giving all 459 cast members of a long campaign the deep fields would
    # cost disk for rows nobody will ever read.
    seeded = 0
    base = db / "NPCs"
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if not d.is_dir() or not (d / "Bond.json").exists():
                continue
            rp = d / "Relationships.json"
            rel = H.load_json(rp)
            if not isinstance(rel, dict) or not rel:
                continue
            before = len(rel)
            for k, v in H.REL_DEEP_INIT.items():
                # A FRESH container per character. `rel.setdefault(k, v)` on a dict/list default
                # hands every NPC in the cast the SAME object, so the first finish written to one
                # of them would appear on all of them — the shallow-copy trap this file already
                # documents at the 04_Intimate seed, arriving in a second place.
                rel.setdefault(k, dict(v) if isinstance(v, dict)
                               else (list(v) if isinstance(v, list) else v))
            if len(rel) != before:
                H.save_json(rp, rel)
                seeded += 1
            # …and the body that goes with the bond (2026-07-29). Same additive contract: a
            # character who already has a `now` keeps every value in it untouched.
            pp2 = d / "Profile.json"
            prof = H.load_json(pp2)
            if isinstance(prof, dict) and prof and not isinstance(prof.get("now"), dict):
                prof["now"] = {k: (dict(H.OUTFIT_INIT) if k == "outfit" else v)
                               for k, v in H.NPC_NOW_INIT.items()}
                H.save_json(pp2, prof)
    return seeded

def seed_intimate_shape(db: Path):
    """Kept as a no-op so the migrator chain and the 🔞 endpoint keep their shape.

    It used to seed ONE key — the trauma counter — and that counter was removed 2026-08-08
    (pcslim) after 694 logged turns showed its cue firing 105 times without moving the prose a
    measurable inch. There is nothing left that waits for the switch: 04_Intimate.json is created
    by seed_bond_shape, because the composure meter runs in every campaign now."""
    return

def seed_mature_shape(db: Path) -> int:
    """Kept because turning the switch ON must leave the campaign READABLE — a save from before
    the seeders existed still needs the bond/physical shape."""
    return seed_bond_shape(db)

@_register_migrator(2)
def _migrate_v2_mature_layer(db: Path):
    """v2→v3: give campaigns played before 2026-07-29 the keys the mature status system reads."""
    seed_mature_shape(db)

@_register_migrator(3)
def _migrate_v3_bonds_always(db: Path):
    """v3→v4: bonds and physical continuity stopped being mature-only (เจ้านายเคาะ 2026-07-31), so
    every save gets that shape now — including the ones born at v3 that never ran a migrator and
    never turned the layer on. Additive and idempotent; the mature switch itself is not touched."""
    seed_bond_shape(db)

@_register_migrator(4)
def _migrate_v4_npc_stats(db: Path):
    """v4→v5: the NPC status system เจ้านายออกแบบ 2026-08-08 — STORAGE ONLY.

    Nothing here changes how a turn plays. It adds the keys the later phases will move, gives every
    bonded character their thirteen-point sensitivity map at neutral, and repairs the one thing the
    existing data genuinely cannot answer: WHO a first was with.

    Additive by construction, like every migrator before it — a key is written only when absent, so
    a re-run after a partial failure is a no-op on whatever already landed."""
    seed_bond_shape(db)                      # picks up the five new REL_DEEP_INIT keys for free
    base = db / "NPCs"
    if not base.is_dir():
        return

    # 1 · the thirteen points, at neutral. Same gate the deep fields use — only characters the
    #     story actually built a bond with, or a 459-row cast pays 13 numbers each forever.
    for d in sorted(base.iterdir()):
        if not d.is_dir() or not (d / "Bond.json").exists():
            continue
        pp = d / "Profile.json"
        prof = H.load_json(pp)
        if isinstance(prof, dict) and prof and not isinstance(prof.get("body_sens"), dict):
            prof["body_sens"] = dict(H.BODY_SENS_INIT)
            H.save_json(pp, prof)

    # 2 · stamp WHO on the firsts already on record, and 3 · give the PC the firsts block it has
    #     never had. Until now a first was stored only inside the pair's own file, so "who was this
    #     with" was answerable only by knowing which folder you were reading — and for the player,
    #     not answerable at all: PC/04_Intimate.json carries `acts` and no `firsts` whatsoever.
    #     เจ้านายเคาะ 2026-08-08: a first must name its partner. Existing NPC-side rows are all with
    #     the player by construction, so "pc" is a fact here, not a guess.
    pc_firsts: dict = {}
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        rp = d / "Relationships.json"
        rel = H.load_json(rp)
        if not isinstance(rel, dict) or not isinstance(rel.get("firsts"), dict):
            continue
        changed = False
        for key, row in rel["firsts"].items():
            if not isinstance(row, dict):
                continue
            if not row.get("with"):
                row["with"] = "pc"
                changed = True
            # earliest turn across the whole cast wins the PC's own first for that act
            try:    t = int(row.get("turn"))
            except (TypeError, ValueError): continue
            cur = pc_firsts.get(key)
            if cur is None or t < cur.get("turn", 1 << 30):
                pc_firsts[key] = {"turn": t, "day": row.get("day"),
                                  "cns": row.get("cns", ""), "with": d.name}
        if changed:
            H.save_json(rp, rel)

    ip = H.intimate_path(db)
    it = H.load_json(ip)
    # EMPTY, not merely absent. seed_bond_shape runs at the top of this migrator and now creates
    # `firsts` as {} — so a test for "is it a dict yet" is satisfied by the empty one it just made,
    # and the reconstruction below would be skipped on every save that needed it most. An existing
    # non-empty block is still never overwritten.
    if isinstance(it, dict) and it and not it.get("firsts") and pc_firsts:
        # Reconstructed rather than started blank: the history is real and recoverable, and a save
        # that has been played for 244 turns should not report that nothing has ever happened.
        it["firsts"] = pc_firsts
        H.save_json(ip, it)

@_register_migrator(5)
def _migrate_v5_xp_pools(db: Path):
    """v5→v6: the XP pools, the new finish ledger, and the sensitivity midpoint move to 20.

    STORAGE AND RESCALE ONLY — no turn plays differently because this ran. The pools start empty
    (an empty bank is exactly the state a lane that has never moved should be in), the finish
    ledger starts empty because the old counter measured a different event and cannot be converted
    into it (`ปาก 19` meant nineteen scenes involving a mouth, not nineteen finishes), and the old
    `acts` block is left exactly where it is — still written, still read by the contact cues.

    The one thing that is genuinely converted is the sensitivity map. Every existing point sits at
    the OLD neutral of 50, which under the new scale reads as "well above ordinary" — so a save
    that migrated without this would wake up with its entire cast unusually sensitive everywhere.
    Untouched points (still exactly 50) are moved to the new neutral; anything a roll or a
    character sheet actually chose is left alone, because those were deliberate.

    Idempotent: after the first run no point is exactly 50-by-default any more (they are 20), and
    a second pass finds nothing to move."""
    seed_bond_shape(db)                      # picks up finish/her_peaks/fin_firsts/pools
    base = db / "NPCs"
    if not base.is_dir():
        return
    for d in sorted(base.iterdir()):
        if not d.is_dir():
            continue
        pp = d / "Profile.json"
        prof = H.load_json(pp)
        if not isinstance(prof, dict) or not prof:
            continue
        smap = prof.get("body_sens")
        if not isinstance(smap, dict):
            continue
        # `body_sens_src` is the flag that says a roll or a sheet chose these values. Absent = the
        # map is still the seeded default, which is the only case that may be rescaled.
        if prof.get("body_sens_src"):
            continue
        changed = False
        for pt in H.BODY_SENS_POINTS:
            if smap.get(pt) == 50:
                smap[pt] = H.BODY_SENS_NEUTRAL
                changed = True
        if changed:
            H.save_json(pp, prof)
    ip = H.intimate_path(db)
    it = H.load_json(ip)
    if isinstance(it, dict) and it and isinstance(it.get("body_sens"), dict) \
            and not it.get("body_sens_src"):
        _ch = False
        for pt in H.BODY_SENS_POINTS:
            if it["body_sens"].get(pt) == 50:
                it["body_sens"][pt] = H.BODY_SENS_NEUTRAL
                _ch = True
        if _ch:
            H.save_json(ip, it)

@_register_migrator(6)
def _migrate_v6_shared_body(db: Path):
    """v6→v7: สองจุดล่างของแผนที่ความไว เปลี่ยนเป็นคีย์กลางที่ใช้ได้ทั้งสองเพศ.

    `vagina`→`gen_core` · `clitoris`→`gen_tip` — ดูเหตุผลเต็มที่ BODY_SENS_POINTS. เปลี่ยนชื่อล้วน:
    **ค่าเดิมถูกยกมาทั้งตัวเลข** ไม่มีการ rescale ไม่มีการสุ่มใหม่ และเทิร์นที่เล่นหลังจากนี้คำนวณ
    ได้เลขเดียวกับก่อน migrate ทุกตัว (จุดที่ถูกแตะยังเป็นจุดเดิม แค่เรียกชื่อใหม่)

    ⚠️ ไม่มีการเดาเพศให้ใครทั้งนั้น — `sex` ถูกปล่อยว่างไว้ให้เครื่องอ่านจากใบตัวละครตอนที่มันมี
    เหตุให้อ่าน หรือให้เจ้านายเลือกเอง การเดาเพศจากชื่อหรือจากบทบาทคือสิ่งที่ทำให้ทั้งคาสต์ได้
    ร่างกายผิดมาแต่แรก และการเดาผิดรอบสองจะแก้ยากกว่าเดิมเพราะคราวนี้มันจะดูเหมือนตั้งใจ

    Idempotent: หลังรันครั้งแรกไม่มีคีย์เก่าเหลือ รอบสองจึงไม่เจออะไรให้ย้าย · และถ้าเซฟมีทั้งคีย์เก่า
    และคีย์ใหม่พร้อมกัน (เคยเปิดด้วยโค้ดสองรุ่นสลับกัน) **คีย์ใหม่ชนะ** — ของที่โค้ดปัจจุบันเขียนไว้
    ใหม่กว่าเสมอ"""
    def _rename(smap):
        if not isinstance(smap, dict):
            return False
        ch = False
        for old, new in H.BODY_SENS_RENAMED.items():
            if old in smap:
                if new not in smap:
                    smap[new] = smap[old]
                del smap[old]
                ch = True
        return ch

    base = db / "NPCs"
    if base.is_dir():
        for d in sorted(base.iterdir()):
            if not d.is_dir():
                continue
            pp = d / "Profile.json"
            prof = H.load_json(pp)
            if not isinstance(prof, dict) or not prof:
                continue
            # แผนที่ความไว และกระปุกฝึกของมัน ใช้คีย์ชุดเดียวกัน ⇒ ต้องย้ายพร้อมกัน
            # ไม่งั้นแต้มที่สะสมไว้จะค้างอยู่ใต้ชื่อที่ไม่มีใครอ่านอีกแล้ว
            if _rename(prof.get("body_sens")) | _rename(prof.get("sens_pool")):
                H.save_json(pp, prof)
    ip = H.intimate_path(db)
    it = H.load_json(ip)
    if isinstance(it, dict) and it and (_rename(it.get("body_sens")) | _rename(it.get("sens_pool"))):
        H.save_json(ip, it)

# Everything a migrator has ever WRITTEN, and the only thing worth copying before one runs.
# seed_bond_shape writes PC/01_Physical.json, PC/04_Intimate.json and NPCs/*/{Relationships,Profile}
# .json; _migrate_v1_trust_scale writes NPCs/*/Relationships.json; migrate_on_load itself stamps
# Index/Turn_Index.json. Nothing has ever touched Snapshots/, Events/, World/, Build/ or PP_Page/.
#
# ⚠ EXTEND THIS the moment a migrator reaches somewhere new. A backup that does not cover what the
# migrator rewrites is worse than no backup, because it looks like one.
_BACKUP_PARTS = ("PC", "NPCs", "Index", "Meta.json")

@_register_migrator(7)
def _migrate_v7_body_meters(db: Path):
    """v7→v8: มิเตอร์ความต้องการ 4 ตัว + ล้างฟิลด์ที่ไม่มีใครอ่านแล้ว.

    เจ้านายเคาะ ② — *"เซฟเก่าต้องอัปเกรดตัวเองได้ ห้ามต้องสร้างโลกใหม่ทุกครั้งที่อัปเดต"*

    **ค่าเริ่มต้นตอนอัปเกรดคือ "สบายดี" ไม่ใช่ "เริ่มนับจากศูนย์"** — อิ่ม/ชุ่มคอ = 100 และ
    ปวดเบา/ปวดหนัก = 0. คนที่เล่นค้างอยู่กลางเรื่องมา 200 เทิร์นไม่ควรตื่นมาพบว่าตัวละครกำลัง
    จะตายเพราะอดอาหาร ในเมื่อเรื่องที่ผ่านมาไม่เคยมีใครบอกว่าเขาไม่ได้กิน. เวลาที่ผ่านไป
    *ก่อน*มิเตอร์มีอยู่ ไม่ใช่เวลาที่เขาอดอาหาร — มันคือเวลาที่ไม่มีใครนับ.

    ฟิลด์ตายถูกล้างที่นี่แทนที่จะไล่ลบตอน P0: `_backup_campaign()` สำรองให้ก่อนเสมออยู่แล้ว
    จึงเป็นที่เดียวในระบบที่ลบค่าจากเซฟจริงได้โดยมีทางกลับ.

    Idempotent: รอบสองไม่เจอคีย์เก่าให้ลบ และมิเตอร์ที่มีค่าแล้วจะไม่ถูกเขียนทับ (setdefault)."""
    DEAD = ("desire_style", "injuries")
    def _fix_now(now: dict) -> bool:
        ch = False
        for k, v in H.NEED_INIT.items():
            if k not in now:
                now[k] = v
                ch = True
        if "need_clock" not in now:
            now["need_clock"] = None
            ch = True
        return ch

    base = db / "NPCs"
    if base.is_dir():
        for d in base.iterdir():
            if not d.is_dir():
                continue
            pp = d / "Profile.json"
            prof = H.load_json(pp)
            if not isinstance(prof, dict) or not prof:
                continue
            now = prof.get("now")
            if not isinstance(now, dict):
                now = {}
                prof["now"] = now
            ch = _fix_now(now)
            for k in DEAD:
                if k in prof:
                    del prof[k]
                    ch = True
            if ch:
                H.save_json(pp, prof)

    php = db / "PC" / "01_Physical.json"
    phys = H.load_json(php)
    if isinstance(phys, dict) and phys:
        ch = _fix_now(phys)
        for k in DEAD:
            if k in phys:
                del phys[k]
                ch = True
        if ch:
            H.save_json(php, phys)

    ip = H.intimate_path(db)
    it = H.load_json(ip)
    if isinstance(it, dict) and it and any(k in it for k in DEAD):
        for k in DEAD:
            it.pop(k, None)
        H.save_json(ip, it)

def _backup_campaign(db: Path, from_v: int) -> Path:
    """Snapshot the parts a migration can damage, before it runs (safety net for K2).

    Scoped rather than whole-tree since 2026-08-08. It used to be `copytree(db, dest)`, and on the
    real saves that is 1.1 GB and 981 MB — of which Snapshots/ is 1.1 GB and 969 MB, and no migrator
    reads it, let alone writes it. Copying all of it wrote roughly 3.2 GB across the eight campaigns
    on the first launch after any schema bump, and heavy disk is not a theoretical cost here: the
    machine locked up on 2026-08-08 with three `nvme0 QID 3 timeout` entries in 3.5 minutes during
    exactly this kind of copy, with no OOM and 10 GB of RAM free. The same round's fixture work
    already proved the principle on the other side — 130 MB cut to 4.9 MB, identical answer.

    Same guarantee, 7 MB instead of 1.1 GB. Missing parts are skipped rather than raising: a
    campaign without one of them is a campaign with nothing there to lose."""
    import shutil
    root = H.BASE / "Backups" / "migrations"
    dest = root / f"{db.name}-v{from_v}-{datetime.now():%Y%m%d-%H%M%S}"
    dest.mkdir(parents=True, exist_ok=True)
    for part in _BACKUP_PARTS:
        src = db / part
        if not src.exists():
            continue
        if src.is_dir():
            shutil.copytree(src, dest / part)
        else:
            shutil.copy2(src, dest / part)
    _prune_migration_backups(root, db.name)
    return dest


MIG_BACKUP_KEEP = 3   # per campaign. Insurance against a bad migration is only useful for the
                      # schema you just left, so a handful is plenty — and this pile had never
                      # been pruned at all: measured 2026-09-07 it held 2,668 folders / 6.64 GB,
                      # of which 2,653 (5.62 GB) backed up THROWAWAY TEST FIXTURES that the suite
                      # creates and deletes seconds later. One suite run added ~23 more.
                      # tools/prune_backups.py clears what accumulated before this ring existed.


def _prune_migration_backups(root: Path, name: str, keep: int = MIG_BACKUP_KEEP):
    """Keep only the newest `keep` backups of THIS campaign. Folder names end in
    <name>-v<N>-YYYYMMDD-HHMMSS, so a plain sort is chronological. Never touches another
    campaign's backups, and never raises — a failed cleanup must not fail the migration."""
    import re, shutil
    try:
        pat = re.compile(r"^" + re.escape(name) + r"-v\d+-\d{8}-\d{6}$")
        mine = sorted((p for p in root.iterdir() if p.is_dir() and pat.match(p.name)),
                      key=lambda p: p.name)
        for old in mine[:-keep] if keep > 0 else []:
            shutil.rmtree(old, ignore_errors=True)
    except Exception as _e:
        _swallow("migration.prune", _e)

def migrate_on_load(db: Path) -> None:
    """Bring a campaign up to SCHEMA_VERSION. Idempotent and safe to call every turn: returns
    immediately once stamped. Never fabricates an index for a not-yet-created campaign. If a real
    migrator is registered for the gap, the campaign is backed up first and migrators run in order;
    any failure leaves the version unstamped (retried next load) with the backup preserved."""
    idx_path = db / "Index" / "Turn_Index.json"
    if not idx_path.exists():
        return                                            # new campaign → born stamped at _init_campaign
    cur = _campaign_schema(db)
    if cur >= H.SCHEMA_VERSION:
        return
    if any(v in H._MIGRATORS for v in range(cur, H.SCHEMA_VERSION)):
        try:
            H._backup_campaign(db, cur)                      # refuse to transform data without a copy
        except Exception as e:
            _swallow("migrate:backup", e)
            return
        for v in range(cur, H.SCHEMA_VERSION):
            mig = H._MIGRATORS.get(v)
            if not mig:
                continue
            try:
                mig(db)
            except Exception as e:
                _swallow(f"migrate:v{v}->v{v+1}", e)
                return                                     # leave unstamped → retried next load
    idx = H.load_json(idx_path)                              # reload (a migrator may have rewritten it)
    idx["schema_version"] = H.SCHEMA_VERSION
    H.save_json(idx_path, idx)
