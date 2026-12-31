"""v2 · Wingman skill world/cosmos (COSMOSVAR A2 · 12-16) — the generated universe of a campaign (MAPGEN):
turning it ON (World/cosmos/rules.json — its presence is the switch) and setting any registered variable (adjust.json):
pack · n_systems · tech · seed · sliders · galaxy params · the rule-pack numbers / extra tables (hyperlane speeds,
anchor edge, land share, town/dwelling numbers …) · ship profile / ship.json · anchor pins · anchor gates.

A proposal only: it is a card until the author presses confirm (the skill never writes a file itself).  Code validates
every key against the registry: an unknown key / wrong type / bad enum is an error (nothing is written); a number outside
its safe range is pulled to the bound and the card's note says so.  A campaign that already has a hand-made map (places
on disk) is refused — the cosmos can be turned on only for a new/empty map (an old map is migrated with the copy tool).
Nothing here names a campaign."""
import json
import math

from web.v2.cosmos import adjust as ADJ

ID = "cosmos"
ROOM = "world"
NAME = {"th": "ตัวสร้างจักรวาล", "en": "cosmos universe"}
GROUP = {"th": "โลก/พื้นที่", "en": "World"}
DESC = {"th": "เปิด/ตั้งตัวสร้างจักรวาลอัตโนมัติ: pack · จำนวนระบบ · seed · กติกา/ค่าในทะเบียน (hyperlane จุดตรึง สถานีกลาง ยาน) · ที่ไม่ตั้งใช้ค่าฐาน",
        "en": "turn on / tune the generated universe: pack · systems · seed · registered variables (hyperlane, anchor, stations, ships); unset = baseline"}
READS = ["meta", "places", "file:World/cosmos/rules.json", "file:World/cosmos/ship.json", "file:World/cosmos/pins.json",
         "file:World/cosmos/overrides.json", "file:World/cosmos/map_tiers.json"]
PROMPT = "world/cosmos.txt"
GATE = "yellow"
SCHEMA = ADJ.schema_for_kind()
EXAMPLE = {
    "pack": "spaceopera", "n_systems": 10000, "tech": "interstellar",
    "settings": {"tables.travel.space_method": "hyperlane", "tables.travel.methods.hyperlane.ly_per_hour": 1,
                 "extra.stellar_gen.emergence.edge_min_au_sqrtL": 3, "extra.anchor_gen.enabled": True,
                 "extra.anchor_gen.every_system": True},
    "ship_profile": "transport",
    "note": "เปิดโลกอวกาศ 10,000 ระบบ โหมดไฮเปอร์เลนส์ 1 ปีแสง/ชม. จุดตรึง 3 AU+ และสถานีกลางทุกระบบ — ตั้งเป็นค่าตัวแปรจากทะเบียน",
}
RULES_FILE = "World/cosmos/rules.json"
SHIP_FILE = "World/cosmos/ship.json"
PINS_FILE = "World/cosmos/pins.json"
OVER_FILE = "World/cosmos/overrides.json"
TIERS_FILE = "World/cosmos/map_tiers.json"          # SPACE3D S2 · the map tiers of a NEW armband world (default rows bound to its factions)
_SCHEMA_TAG = "v2.0"
SHIP_NUM = ("range_ly", "tank", "fuel", "per_ly", "warmup_min", "charge_h")


def _pack_ids():
    from web.v2.cosmos import packs
    return packs.list_packs()


def _eras():
    import json
    from pathlib import Path
    fp = Path(__file__).resolve().parents[3] / "cosmos" / "data" / "eras.json"
    try:
        return [e["id"] for e in json.loads(fp.read_text(encoding="utf-8")).get("axis_tech", [])]
    except Exception:
        return ["medieval", "interstellar"]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _ship_profile_ids(pack_id=None):
    """profiles in the pack tables (COSMOSVAR B1) + 'stock' (the old ship fields)"""
    try:
        from web.v2.cosmos import packs
        p = packs.load_pack(pack_id or "spaceopera")
        return ["stock"] + sorted((p.get("tables", {}).get("ship_profiles") or {}).keys())
    except Exception:
        return ["stock"]


FAR_LY = 40                    # a pin farther than this from every other hand-made place is asked about


def _far_pins(db, places, have, rows, deep, errs):
    """TRUEHEART 12-27 ฉ7 · a new address far from every place of the story (a lane "between Lumina and Terran" put two months away):
    refused with the systems that are near, unless the author means it far (far:true)."""
    from web.v2.cosmos import world as W
    c = W.ctx(db)
    ly = lambda a, b: float(sum((float(x) - float(y)) ** 2 for x, y in zip(c.g.pos[a], c.g.pos[b])) ** .5)
    for k, r in rows.items():
        others = {q: int(v["sys"]) for q, v in {**have, **rows}.items() if q != k and isinstance(v, dict) and v.get("sys") is not None}
        if not others or deep.get(k, {}).get("far") is True:
            continue
        q, d = min(((q, ly(int(r["sys"]), s)) for q, s in others.items()), key=lambda x: x[1])
        if d <= FAR_LY:
            continue
        s = others[q]
        near = sorted((i for i in range(c.g.n) if i != s), key=lambda i: ly(i, s))[:6]
        errs.append(f"{k}: sys {r['sys']} อยู่ห่างจาก {(places.get(q) or {}).get('name') or q} ซึ่งเป็นที่ใกล้ที่สุดในเรื่อง {d:.0f} ปีแสง — ถ้าเรื่องไม่ได้ตั้งใจให้ไกล เลือกระบบใกล้กว่านี้ "
                    f"(ใกล้ {q}: {', '.join(f'sys {i} {ly(i, s):.0f}ly' for i in near)}) · ตั้งใจให้ไกลจริง ส่ง far:true")


def _deep_pins(proposal, db, view, errs, notes):
    """STARTPIN 12-22 · pins rows with `at` = the address of a hand-made place: checked against the real galaxy, all rows as one batch"""
    from web.v2 import atlas
    from web.v2.cosmos import pinaddr as PA, world as W
    pins = proposal["pins"]
    deep = {k: v for k, v in pins.items() if isinstance(v, dict) and v.get("at")}
    if not deep:
        return
    if not W.enabled(db):
        errs.append("pins ที่มี at: ต้องเปิดจักรวาลและกดยืนยันก่อน จึงมีระบบดาวจริงให้เลือก")
        return
    places, have, rows = atlas.load_places(view or db), W.pins(view or db), {}
    def depth(k):
        return (0 if deep[k].get("at") == "is" else 1, k)
    for k in sorted(deep, key=depth):
        old = have.get(k) or {}
        if old.get("at") and not deep[k].get("move"):
            errs.append(f"{k}: มีที่อยู่แล้ว {old} — ย้ายได้เมื่อเจ้าของสั่ง ให้ส่ง move:true")
            continue
        if old.get("at"):
            notes.append(f"⚠️ ย้าย {k}: ระยะทางและเวลาเดินทางจะเปลี่ยน")
        got, e = PA.plan(db, k, deep[k], places, {**have, **rows})
        if e:
            errs.append(e)
        elif k not in got:
            errs.append(f"{k}: it is inside {next(iter(got))} — give that one the address, what is inside follows")
        else:
            rows.update(got)
            r = got[k]
            notes.append(f"📍 {r.get('name') or k}: {W.pid_of_ref(r)}" + (f" {r['cell']}" if r.get("cell") else "") + (" 🔒 ความลับ" if r["secret"] else " สาธารณะ")
                         + (" · " + " · ".join(r["diff"]) if r.get("diff") else ""))
    if not errs:
        _far_pins(db, places, have, rows, deep, errs)
    if not errs:
        proposal["pins"] = {**{k: v for k, v in pins.items() if k not in deep}, **rows}


def precheck(proposal: dict, db, reads: dict, view=None) -> dict:
    """Validated before cards exist. -> {error: str, notes: [str]} (clamped numbers / rule-change warning go in notes)."""
    reads = reads or {}
    notes, errs = [], []
    existing = reads.get("file:World/cosmos/rules.json")
    places = reads.get("places") or []
    if not isinstance(existing, dict) and places:            # STARTPIN 12-22 (G3) · was refused; the author's places get an address instead
        notes.append(f"ℹ️ มีสถานที่ทำมืออยู่แล้ว {len(places)} แห่ง — หลังกดยืนยันเปิดจักรวาล ให้หาที่อยู่จริงให้จุดเริ่มก่อน แล้วเสนอที่อยู่ของที่เหลือเป็นชุดเดียว")
    if proposal.get("pack") and proposal["pack"] not in _pack_ids():
        errs.append(f"pack {proposal['pack']!r} ไม่มี (มี: {' · '.join(_pack_ids())})")
    if proposal.get("tech") and proposal["tech"] not in _eras():
        errs.append(f"tech {proposal['tech']!r} ไม่มี (มี: {' · '.join(_eras()[:12])}…)")
    if "n_systems" in proposal and proposal.get("n_systems") is not None:
        n = proposal["n_systems"]
        if not isinstance(n, int) or isinstance(n, bool) or not (1 <= n <= 20000):
            errs.append(f"n_systems {n!r}: ต้องเป็นจำนวนเต็ม 1–20000")
    if proposal.get("sliders") is not None and not isinstance(proposal["sliders"], dict):
        errs.append("sliders ต้องเป็น object")
    if proposal.get("params") is not None and not isinstance(proposal["params"], dict):
        errs.append("params ต้องเป็น object")
    if proposal.get("settings") is not None:
        res = ADJ.validate(proposal["settings"])
        errs += res["errors"]
        notes += [f"ℹ️ ปรับค่าแล้ว: {c}" for c in res["clamped"]]
        vp = (res.get("values") or {}).get("ship.profile")
        if vp and vp not in _ship_profile_ids(proposal.get("pack")):
            errs.append(f"ship.profile {vp!r} ไม่มี (มี: {' · '.join(_ship_profile_ids(proposal.get('pack')))})")
    # settings-target rules params (file=rules) → handled from res in to_writes; unknown handled by validate
    # ship / ship_profile
    sp = proposal.get("ship_profile")
    if sp:
        ok_ids = _ship_profile_ids(proposal.get("pack"))
        if sp not in ok_ids:
            errs.append(f"ship_profile {sp!r} ไม่มี (มี: {' · '.join(ok_ids)})")
    ship = proposal.get("ship")
    if ship is not None:
        if not isinstance(ship, dict):
            errs.append("ship ต้องเป็น object")
        else:
            for k, v in ship.items():
                if k == "profile":
                    if not isinstance(v, str):
                        errs.append("ship.profile ต้องเป็นข้อความ")
                elif k in SHIP_NUM:
                    if v is not None and not _num(v):
                        errs.append(f"ship.{k}: ต้องเป็นตัวเลข (ได้ {v!r})")
                    elif v is not None and k in ("range_ly", "tank", "per_ly", "warmup_min", "charge_h") and v < 0:
                        notes.append(f"ship.{k}: ปรับจาก {v} เป็น 0")
                else:
                    errs.append(f"ship.{k}: ไม่รู้จักช่องนี้ (มี: profile · range_ly · tank · fuel · per_ly · warmup_min · charge_h)")
    # pins (anchor / system pins)
    pins = proposal.get("pins")
    if pins is not None:
        if not isinstance(pins, dict):
            errs.append("pins ต้องเป็น object")
        else:
            for k, v in pins.items():
                if isinstance(v, dict) and isinstance(v.get("address"), dict):      # DP6 · the opening's shape {address:{at…}} — same address, one level down
                    v = pins[k] = {**{q: x for q, x in v.items() if q != "address"}, **v["address"]}
                if not isinstance(v, dict):
                    errs.append(f"pins.{k} ต้องเป็น object")
                    continue
                if not any(v.get(q) is not None for q in ("at", "sys", "anchor", "name")) or (not v.get("at") and (v.get("body") or v.get("cell"))):
                    errs.append(f"pins.{k}: ที่อยู่ไม่ครบ ต้องเป็น {{at: ground|orbit|space|is, sys, body, cell}} (body/cell ใช้ได้เมื่อมี at)")
                    continue
                if "sys" in v and (not isinstance(v["sys"], int) or isinstance(v["sys"], bool) or v["sys"] < 0):
                    errs.append(f"pins.{k}.sys ต้องเป็นจำนวนเต็ม ≥ 0")
                if "anchor" in v:
                    a = v["anchor"]
                    if not isinstance(a, dict):
                        errs.append(f"pins.{k}.anchor ต้องเป็น object {au, angle_deg}")
                    else:
                        if not _num(a.get("au")) or a.get("au") < 0:
                            errs.append(f"pins.{k}.anchor.au ต้องเป็นตัวเลข ≥ 0")
                        if "angle_deg" in a and not _num(a.get("angle_deg")):
                            errs.append(f"pins.{k}.anchor.angle_deg ต้องเป็นตัวเลข")
            if not errs:
                _deep_pins(proposal, db, view, errs, notes)
    # anchor gates
    gates = proposal.get("anchor_gate")
    if gates is not None:
        if not isinstance(gates, dict):
            errs.append("anchor_gate ต้องเป็น object {sys: {blocked, by, note}}")
        else:
            for k, v in gates.items():
                if not isinstance(v, dict) or not isinstance(v.get("blocked"), bool):
                    errs.append(f"anchor_gate.{k} ต้องเป็น object ที่มี blocked true/false")
    return {"error": " · ".join(errs), "notes": notes}


def _changed(a, b) -> bool:
    try:
        return json.dumps(a, sort_keys=True, default=str) != json.dumps(b, sort_keys=True, default=str)
    except Exception:
        return True


def _rule_warning(db, new_rules: dict, old_rules: dict) -> str:
    try:
        from web.v2.cosmos import overrides as O
        rep = O.rule_change_report(db, new_rules)
        return "ℹ️ " + rep.get("th", "")
    except Exception:
        return ""


def _tiers_card(new: dict, db):
    """SPACE3D S2 · the default map tiers bound to the factions of the galaxy this new cosmos will make (same seed / cache as the world's own). None = could not build."""
    try:
        from pathlib import Path
        from web.v2.cosmos import galaxy, maptiers, packs, world as W
        seed = str(new.get("seed") or "")
        if not seed and db is not None:
            try:
                seed = str((json.loads((Path(db) / "Turn" / "index.json").read_text(encoding="utf-8")) or {}).get("seed") or "0")
            except Exception:
                seed = "0"
        pack = packs.load_pack(new["pack"], override=new.get("override"), sliders=new.get("sliders") or None)
        cache = Path(db) / "Cache" / W.DIRN / (seed or "0") if db is not None else None
        g = galaxy.build(seed or "0", int(new["n_systems"]), pack, new.get("params"), cache)
        return maptiers.default_card(g)
    except Exception:
        return None


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    db = (ctx or {}).get("db")
    out = []
    res = ADJ.validate(proposal.get("settings") or {})
    bad = list(res["errors"])
    existing_rules = reads.get("file:World/cosmos/rules.json")
    has_rules = isinstance(existing_rules, dict)
    if bad:
        proposal["note"] = (str(proposal.get("note") or "") + "\n🔴 " + " · ".join(bad)).strip()
        return []

    # ---- rules.json ----
    old = {k: v for k, v in (existing_rules or {}).items() if k != "schema"} if has_rules else {}
    new = dict(old)
    for k in ("pack", "tech"):
        if proposal.get(k):
            new[k] = proposal[k]
    if proposal.get("n_systems") is not None:
        new["n_systems"] = int(proposal["n_systems"])
    if proposal.get("seed"):
        new["seed"] = str(proposal["seed"])
    if isinstance(proposal.get("sliders"), dict):
        new["sliders"] = dict(new.get("sliders") or {}, **proposal["sliders"])
    if isinstance(proposal.get("params"), dict):
        new["params"] = dict(new.get("params") or {}, **proposal["params"])
    # rules-target registered vars (params.*)
    for path, val in (res.get("rules") or {}).items():
        if path.startswith("params."):
            new["params"] = dict(new.get("params") or {}, **{path[len("params."):]: val})
        else:
            new[path] = val
    # override patch from settings
    if res.get("override"):
        new["override"] = ADJ.deep_override(new.get("override") or {}, res["override"], safe=False)
    if not has_rules:
        from web.v2.cosmos import world as W
        new.setdefault("pack", W.RULES_DEFAULT["pack"])
        new.setdefault("n_systems", W.RULES_DEFAULT["n_systems"])
        new.setdefault("tech", W.RULES_DEFAULT["tech"])
        # SPACE3D S1: a cosmos created NOW gets the armband galaxy (a stretch of a spiral arm + unexplored frontier). Only here, at creation:
        # a cosmos that already has rules keeps whatever layout it has (absent = the old disc generator) - never changed behind its back.
        new["params"] = dict(new.get("params") or {})
        new["params"].setdefault("layout", "armband")
        # CITYFORM CF1: a cosmos created NOW sizes its cities from the planet's population. Only here: an existing cosmos (has_rules) keeps the old count.
        new["cityform"] = 1
        # SPACE3D S3 fix-up: a NEW armband cosmos travels by hyperlane unless the proposal named a method (owner's decision for spaceopera). Never touches an existing cosmos.
        if new["params"].get("layout") == "armband":
            ov = new.get("override") or {}
            if not (((ov.get("tables") or {}).get("travel") or {}).get("space_method")):
                new["override"] = ADJ.deep_override(ov, {"tables": {"travel": {"space_method": "hyperlane"}}}, safe=False)
    if not has_rules and (new.get("params") or {}).get("layout") == "armband":
        tcard = _tiers_card(new, db)
        if tcard:
            out.append({"file": TIERS_FILE, "key": "", "value": tcard, "big": False,
                        "address": {"th": "ตัวสร้างจักรวาล › ระดับแผนที่ (map_tiers.json)", "en": "Cosmos › map tiers (map_tiers.json)"}})
    if (not has_rules) or _changed(old, new):
        card = {"schema": _SCHEMA_TAG, **new}
        if has_rules and db is not None:
            warn = _rule_warning(db, new, old)
            if warn:
                proposal["note"] = (str(proposal.get("note") or "") + "\n" + warn).strip()
        out.append({"file": RULES_FILE, "key": "", "value": card, "big": False,
                    "address": {"th": "ตัวสร้างจักรวาล › กฎจักรวาล (rules.json)", "en": "Cosmos › universe rules (rules.json)"}})

    # ---- ship.json ----
    ship_prop = proposal.get("ship") if isinstance(proposal.get("ship"), dict) else None
    if res.get("ship"):
        ship_prop = dict(res["ship"], **(ship_prop or {}))
    if proposal.get("ship_profile") or ship_prop:
        old_ship = reads.get("file:World/cosmos/ship.json")
        ship_new = {k: v for k, v in (old_ship or {}).items() if k != "schema"} if isinstance(old_ship, dict) else {}
        if proposal.get("ship_profile"):
            ship_new["profile"] = proposal["ship_profile"]
        for k, v in (ship_prop or {}).items():
            if k in SHIP_NUM or k == "profile":
                if k in ("range_ly", "tank", "per_ly", "warmup_min", "charge_h") and isinstance(v, (int, float)) and not isinstance(v, bool) and v < 0:
                    v = 0
                ship_new[k] = v
        out.append({"file": SHIP_FILE, "key": "", "value": {"schema": _SCHEMA_TAG, **ship_new}, "big": False,
                    "address": {"th": "ตัวสร้างจักรวาล › ยาน (ship.json)", "en": "Cosmos › ship (ship.json)"}})

    # ---- pins.json ----
    if isinstance(proposal.get("pins"), dict) and proposal["pins"]:
        old_pins = reads.get("file:World/cosmos/pins.json")
        pins_obj = dict((old_pins or {}).get("pins") or {}) if isinstance(old_pins, dict) else {}
        for k, v in proposal["pins"].items():
            row = dict(pins_obj.get(k) or {})
            if v.get("at"):                                  # STARTPIN · a whole address (precheck made and checked it)
                pins_obj[k] = {**({"anchor": row["anchor"]} if row.get("anchor") else {}), **v}
                continue
            if "sys" in v:
                row["sys"] = int(v["sys"])
            if isinstance(v.get("anchor"), dict):
                a = dict(v["anchor"])
                if _num(a.get("au")):
                    a["au"] = max(0.0, float(a["au"]))
                if "angle_deg" in a and _num(a["angle_deg"]):
                    a["angle_deg"] = float(a["angle_deg"]) % 360.0
                row["anchor"] = a
            if v.get("name"):
                row["name"] = str(v["name"])
            pins_obj[k] = row
        out.append({"file": PINS_FILE, "key": "", "value": {"schema": _SCHEMA_TAG, "pins": pins_obj}, "big": False,
                    "address": {"th": "ตัวสร้างจักรวาล › หมุดสถานที่/จุดตรึง (pins.json)", "en": "Cosmos › pins (pins.json)"}})

    # ---- overrides.json (anchor gates) ----
    if isinstance(proposal.get("anchor_gate"), dict) and proposal["anchor_gate"]:
        old_ov = reads.get("file:World/cosmos/overrides.json")
        ov = {k: v for k, v in (old_ov or {}).items() if k != "schema"} if isinstance(old_ov, dict) else {}
        gates = dict(ov.get("anchor_gate") or {})
        for k, v in proposal["anchor_gate"].items():
            row = dict(gates.get(k) or {})
            row["blocked"] = bool(v.get("blocked"))
            if v.get("by"):
                row["by"] = str(v["by"])
            if v.get("note"):
                row["note"] = str(v["note"])
            gates[k] = row
        ov["anchor_gate"] = gates
        for k, dv in (("touched", {}), ("heard", {}), ("maps", []), ("npc_ships", {})):
            ov.setdefault(k, dv)
        out.append({"file": OVER_FILE, "key": "", "value": {"schema": _SCHEMA_TAG, **ov}, "big": False,
                    "address": {"th": "ตัวสร้างจักรวาล › สถานะเรื่อง (overrides.json)", "en": "Cosmos › story state (overrides.json)"}})
    return out
