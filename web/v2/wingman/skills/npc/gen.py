"""v2 · Wingman skill npc/gen (NPCGEN N4 · /สุ่มตัวละคร) — a RANDOM person from the card maker (web/v2/npcgen.py).
The model only turns the author's words into what they LOCKED (ctx: tmpl · race · sex · age | age_band · place · name · id);
the CODE validates that ctx (a role template, a race and a place that exist · sex and age shapes) and calls npcgen.make — the
card's contents are the maker's, never the model's (SCHEMA refuses any other key; to_writes reads nothing but the maker's output).
The seed key is "wing:<this press's run id>" — the same press draws the same person again (a re-render, an edit of one card
does not re-roll), a new press draws a new one.

The proposal is a set of cards (one per key of identity · looks · persona · speech · goals · intim, like /ตัวตน writes) the
author edits in the ordinary pending-card UI; nothing is written until they confirm. identity.json carries `src: "gen"` and
the `gen` meta (so the card shows "สร้างโดยระบบ"). The narrative slots (about · face · note · narr) are left OPEN — the
Narrator fills them the first time the person is seen (N3).
⛔ age gate: npcgen decides it before anything adult is made; a minor's draft has no intim. The intim group is also shown
only when the campaign's mature mode is on (the same rule as /ใกล้ชิด) — and every intim card is `big`."""
import hashlib
import json
import re

from ._common import slug

ID = "gen"
ROOM = "npc"
NAME = {"th": "สุ่มตัวละคร", "en": "random character"}
GROUP = {"th": "ตัวตน/รูปลักษณ์", "en": "Identity & looks"}
DESC = {"th": "ให้ระบบสุ่มคนใหม่ทั้งการ์ด (หน้าตา นิสัย การพูด เป้าหมาย) ตามที่ผู้เขียนล็อก เช่น บทบาท เผ่า ที่ แล้วแก้ก่อนกดยืนยัน",
        "en": "let the card maker draw a whole new person from what the author locks (role · race · place …), edit it, then confirm"}
READS = ["meta", "actors", "places", "races", "race_library"]
PROMPT = "npc/gen.txt"
GATE = "yellow"

_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"id": {"type": "string", "pattern": "^[a-z0-9_]{1,40}$"}, "name": _S(60), "tmpl": _S(40), "race": _S(40),
                         "sex": {"type": "string", "enum": ["male", "female"]},
                         "age": {"type": "integer", "minimum": 0, "maximum": 5000},
                         "age_band": {"type": "string", "enum": ["child", "adult", "elder"]},
                         "place": _S(60), "note": _S(600)}}
EXAMPLE = {"id": "dr_rin", "tmpl": "doctor", "race": "human", "sex": "female", "age_band": "adult",
           "note": "ล็อกบทบาทหมอ เพศหญิง ที่เหลือระบบสุ่มให้ — แก้ได้ก่อนกดยืนยัน"}

FILES = (("identity.json", "ตัวตน", "Identity"), ("looks.json", "รูปลักษณ์", "Looks"), ("persona.json", "นิสัย", "Persona"),
         ("speech.json", "การพูด", "Speech"), ("goals.json", "เป้าหมาย", "Goals"), ("intim.json", "ใกล้ชิด", "Intimacy"))
CTX_KEYS = ("tmpl", "race", "sex", "age", "age_band", "place", "name")      # the ONLY things the model may lock


def prep(db, message, who, reads) -> dict:
    """The role templates (id · Thai name · age range) — what `tmpl` may name. The world's own rule file may add or change them."""
    from web.v2 import npcgen as NG
    roles = NG.rules(db).get("roles") or {}
    return {"roles": [{"id": k, "th": v.get("th"), "age": v.get("age")} for k, v in sorted(roles.items())]}


def _races(db, reads) -> set:
    from web.v2 import races as RACES
    have = set(RACES.library_ids()) | {RACES.FALLBACK}
    try:
        have |= set(RACES.table(db))
    except Exception:
        pass
    have |= {str(r.get("id")) for r in (reads or {}).get("race_library") or [] if isinstance(r, dict)}
    return {x for x in have if x and not x.startswith("_")}


def clean_ctx(prop: dict, db, reads) -> tuple:
    """(ctx for npcgen.make, [problems]) — only the CTX_KEYS, each checked against what exists. A bad value is a problem,
    never silently fixed (the whole draft is refused and the author is told which word)."""
    from web.v2 import npcgen as NG
    prop = prop if isinstance(prop, dict) else {}
    ctx, bad = {}, []
    tmpl = str(prop.get("tmpl") or "").strip()
    if tmpl:
        if tmpl in (NG.rules(db).get("roles") or {}):
            ctx["tmpl"] = tmpl
        else:
            bad.append(f"บทบาท \"{tmpl}\" ไม่มีในคลังแม่แบบ")
    race = re.sub(r"[^a-z0-9_]+", "_", str(prop.get("race") or "").strip().lower()).strip("_")[:40]
    if race:
        if race in _races(db, reads):
            ctx["race"] = race
        else:
            bad.append(f"เผ่า \"{race}\" ไม่มีในคลัง/ในโลกนี้ (สร้างด้วย /เผ่า ก่อน)")
    if prop.get("sex") not in (None, ""):
        if prop["sex"] in ("male", "female"):
            ctx["sex"] = prop["sex"]
        else:
            bad.append(f"เพศ \"{prop['sex']}\" ไม่ใช่ male/female")
    a = prop.get("age")
    if a is not None:
        if isinstance(a, int) and not isinstance(a, bool) and 0 <= a <= 5000:
            ctx["age"] = a
        else:
            bad.append(f"อายุ \"{a}\" ใช้ไม่ได้ (จำนวนเต็ม 0-5000)")
    b = prop.get("age_band")
    if b not in (None, ""):
        if b in ("child", "adult", "elder"):
            if "age" not in ctx:                    # a number wins over a stage
                ctx["age_band"] = b
        else:
            bad.append(f"ช่วงวัย \"{b}\" ไม่ใช่ child/adult/elder")
    place = str(prop.get("place") or "").strip()
    if place:
        places = (reads or {}).get("places")
        if places is None or place in {str(p.get("id")) for p in places if isinstance(p, dict)}:
            ctx["place"] = place
        else:
            bad.append(f"สถานที่ \"{place}\" ไม่มีในโลกนี้")
    name = str(prop.get("name") or "").strip()
    if name:
        ctx["name"] = name[:60]
    return ctx, bad


def seed_key(run, ctx: dict, prop: dict) -> str:
    """"wing:<run>" — fresh per press, stable for the same press. No run (a direct call) → a hash of what was locked."""
    if run:
        return "wing:" + re.sub(r"[^A-Za-z0-9_\-]+", "", str(run))[:40]
    return "wing:" + hashlib.sha1(json.dumps([ctx, prop.get("id")], sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def target(prop: dict, reads, own_name=None) -> str:
    """The new card's id: the proposal's ascii id, a taken one gets _2, _3 … (never someone else's card). A person still
    WAITING in this press under the same name is this draft itself (a re-render) — not a taker."""
    base = slug(prop.get("id")) or "npc"
    if base == "pc":
        base = "npc_pc"
    taken = {str(a.get("id")) for a in (reads or {}).get("actors") or [] if isinstance(a, dict)
             and not (own_name and a.get("pending") and a.get("name") == own_name)} | {"pc"}
    aid, n = base, 1
    while aid in taken:
        n += 1
        aid = f"{base}_{n}"[:40]
    return aid


def show_intim(reads, db, adult: bool) -> bool:
    """The intim group is in the draft only for an adult AND when the campaign's mature mode is on (like /ใกล้ชิด)."""
    meta = (reads or {}).get("meta")
    if db is None and meta is None:                    # validate(EXAMPLE) — no save to ask
        return adult
    return bool(adult and (meta or {}).get("mature"))


def draft(prop: dict, ctx: dict) -> dict:
    """{aid, ctx, seed_key, files {name: obj}, gen, problems, hidden} — what the maker draws for this proposal (no write)."""
    from web.v2 import npcgen as NG
    db, reads, run = (ctx or {}).get("db"), (ctx or {}).get("reads") or {}, (ctx or {}).get("run")
    lock, bad = clean_ctx(prop, db, reads)
    out = {"aid": None, "ctx": lock, "seed_key": seed_key(run, lock, prop), "files": {}, "gen": None,
           "problems": bad, "hidden": []}
    if bad:
        out["aid"] = target(prop, reads)
        return out
    made = NG.make(db, out["seed_key"], dict(lock))
    out["gen"] = made.get("_gen")
    out["aid"] = target(prop, reads, (made.get("identity.json") or {}).get("name"))
    for fname, _th, _en in FILES:
        obj = made.get(fname)
        if not isinstance(obj, dict):
            continue
        if fname == "intim.json" and not show_intim(reads, db, bool((out["gen"] or {}).get("adult"))):
            continue
        out["files"][fname] = obj
    if "intim.json" in made and "intim.json" not in out["files"]:
        out["hidden"].append("intim.json")
    return out


def hidden_intim(root, card_id=None):
    """NPCGEN N3+ · "the system knows, the author does not see": for a person this skill made, with mature mode OFF, the adult
    group is still filled — on confirm of the `gen` card (apply.confirm calls this inside the same author write, so an undo
    takes it back). → [(key, value)] of npcgen's intim.json for the same seed_key, or [] when it must not be written:
    ⛔ not an adult by intim.adult_card · mature is ON (the author sees the big cards and decides) · intim.json already there.
    The maker's lock ctx is rebuilt from what the card says (role template · race · sex · age · name): every draw is hashed per
    field, so the same seed_key gives the same intim."""
    import json
    from pathlib import Path
    from web.v2 import npcgen as NG, intim as IN
    root = Path(root)
    try:
        ident = json.loads((root / "Actors" / card_id / "identity.json").read_text(encoding="utf-8"))
        meta = json.loads((root / "Meta.json").read_text(encoding="utf-8"))
    except Exception:
        return []
    gm = ident.get("gen") if isinstance(ident, dict) else None
    if not (isinstance(gm, dict) and ident.get("src") == "gen" and gm.get("seed_key")) or meta.get("mature"):
        return []
    if (root / "Actors" / card_id / "intim.json").exists() or not IN.adult_card(ident, None, root):
        return []
    ctx = {k: ident[k] for k in ("race", "sex", "age", "name") if ident.get(k) not in (None, "")}
    if gm.get("role") in (NG.rules(root).get("roles") or {}):
        ctx["tmpl"] = gm["role"]
    made = NG.make(root, gm["seed_key"], ctx).get("intim.json")
    return [(k, v) for k, v in (made or {}).items() if v != ""]


def to_writes(proposal: dict, ctx: dict) -> list:
    d = draft(proposal, ctx)
    if d["problems"]:
        proposal["note"] = (str(proposal.get("note") or "") + "\n🔴 สุ่มไม่ได้: " + " · ".join(d["problems"])).strip()
        return []
    if d["hidden"]:
        proposal["note"] = (str(proposal.get("note") or "") + "\nโหมดผู้ใหญ่ของเรื่องนี้ปิดอยู่ จึงไม่แสดงหมวดใกล้ชิด (ระบบเติมให้เบื้องหลังตอนกดยืนยัน)").strip()
    aid = d["aid"]
    ident = d["files"].get("identity.json") or {}
    name = str(ident.get("name") or aid)
    out = []
    for fname, th, en in FILES:
        obj = d["files"].get(fname)
        if not obj:
            continue
        items = list(obj.items())
        if fname == "identity.json":
            # identity.job is an id of World/jobs.json (a hand-made card's way) — npcgen's role bucket ("other" · "trade" …)
            # is the population's, not a world job: keep it only when this world really has that job, else leave it off
            from web.v2 import jobs as JB
            wj = JB.world_jobs(ctx["db"]) if (ctx or {}).get("db") is not None else {}
            items = [("id", aid)] + [(k, v) for k, v in items if k != "job" or v in wj]
        for k, v in items:
            if v == "":                                  # an OPEN slot (about · face · note · narr) — the Narrator's, left empty
                continue
            out.append({"file": f"Actors/{aid}/{fname}", "key": k, "value": v, "big": fname == "intim.json",
                        "address": {"th": f"NPC › {name} › {th} › {k}", "en": f"NPC › {name} › {en} › {k}"}})
    return out
