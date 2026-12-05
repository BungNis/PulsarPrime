"""v2 · Wingman skill pc/body (8C-C2 · /ร่างกาย) — the body as the story starts: what is already gone, blind or deaf,
and the marks it carries (body.py · marks.json). An old loss is NOT a wound: a part lost before the story is in `lost`
(with every part below it) and leaves a scar on what it hung from — a fresh `sever` wound would bleed like today's.
Blind / deaf are the body's own permanent wounds (add_wound — the shape body.py writes, so screen and prose say
"บอด"/"หูหนวก", not "ขาด"). Chronic illness has no store in v2 (8C spec ข้อ C)."""
ID = "body"
ROOM = "pc"
NAME = {"th": "ร่างกาย", "en": "body"}
GROUP = {"th": "ความสามารถ", "en": "Abilities"}
DESC = {"th": "สภาพตอนเริ่ม: อวัยวะที่ขาด · ตาบอด/หูหนวก · แผลเป็น", "en": "at the start: lost parts · blind/deaf · scars"}
READS = ["meta", "draft:pc", "actor:pc:identity", "file:Actors/pc/body.json", "file:Actors/pc/marks.json"]
PROMPT = "pc/body.txt"
GATE = "white"
BODY, MARKS = "Actors/pc/body.json", "Actors/pc/marks.json"
MARK_KINDS = ["scar", "burn_scar", "stiff_joint", "numb"]           # = data/body/wounds.json marks
_P = {"type": "string", "maxLength": 40}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"lost": {"type": "array", "maxItems": 8, "items": _P},
                         "blind": {"type": "array", "maxItems": 2, "items": {"type": "string", "enum": ["eye_l", "eye_r"]}},
                         "deaf": {"type": "array", "maxItems": 2, "items": {"type": "string", "enum": ["ear_l", "ear_r"]}},
                         "marks": {"type": "array", "maxItems": 8, "items": {
                             "type": "object", "additionalProperties": False, "required": ["part", "kind"],
                             "properties": {"part": _P, "kind": {"type": "string", "enum": MARK_KINDS}}}},
                         "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"lost": ["pinky_l"], "blind": [], "deaf": [], "marks": [{"part": "forearm_r", "kind": "scar"}],
           "note": "นิ้วก้อยซ้ายขาดตั้งแต่สงคราม แผลเป็นยาวที่แขนขวา"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import body as B
    from web.v2.bodies import race_of
    reads = (ctx or {}).get("reads") or {}
    root = (ctx or {}).get("db")
    card = reads.get("actor:pc:identity") or {}
    race = race_of(card, root) if root is not None else "human"
    sex = {"male": "m", "female": "f"}.get(card.get("sex"))
    ps = B.parts(race)
    cur = reads.get(f"file:{BODY}") or {}
    body = {"wounds": list(cur.get("wounds") or []), "lost": list(cur.get("lost") or [])}
    marks = list((reads.get(f"file:{MARKS}") or {}).get("marks") or [])
    n_w, n_l, n_m = len(body["wounds"]), set(body["lost"]), len(marks)
    for pid in proposal.get("lost") or []:
        if pid in ps and ps[pid].get("severable") and not B.is_lost(body, pid, race):
            body["lost"] = sorted(set(body["lost"]) | {pid} | set(B.descendants(pid, race)))
            parent = ps[pid].get("parent")
            if parent in ps:
                marks.append({"part": parent, "kind": "scar", "from": "start", "t_min": 0})
    for tid, key in (("blind", "blind"), ("deaf", "deaf")):
        for pid in proposal.get(key) or []:
            if pid in ps and not B.is_lost(body, pid, race):
                B.add_wound(body, where=pid, tid=tid, sev="critical", back=False, seed="start", turn=0,
                            n=len(body["wounds"]) + 1, now_min=0, race=race, sex=sex)
    for m in proposal.get("marks") or []:
        if m.get("part") in ps and m.get("kind") in MARK_KINDS and not B.is_lost(body, m["part"], race):
            marks.append({"part": m["part"], "kind": m["kind"], "from": "start", "t_min": 0})
    out = []
    a = lambda th, en: {"th": f"ตัวละครของคุณ › ร่างกาย › {th}", "en": f"Your character › Body › {en}"}
    if set(body["lost"]) != n_l:
        out.append({"file": BODY, "key": "lost", "value": body["lost"], "big": False,
                    "address": a("ส่วนที่ขาด/ใช้ไม่ได้: " + ", ".join(ps[p].get("th", p) for p in body["lost"] if p in ps)[:120],
                                 "lost: " + ", ".join(body["lost"])[:120])})
    if len(body["wounds"]) != n_w:
        out.append({"file": BODY, "key": "wounds", "value": body["wounds"], "big": False,
                    "address": a("แผลถาวร (ตาบอด/หูหนวก)", "permanent (blind/deaf)")})
    if len(marks) != n_m:
        out.append({"file": MARKS, "key": "marks", "value": marks, "big": False,
                    "address": a("รอยบนร่าง: " + ", ".join(ps.get(m["part"], {}).get("th", m["part"]) for m in marks[n_m:])[:120],
                                 "marks: " + ", ".join(m["part"] for m in marks[n_m:])[:120])})
    return out
