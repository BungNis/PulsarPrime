"""v2 · Wingman skill npc/goals (8D-D2 · /เป้าหมาย) — what a person is after when the story opens: Actors/<who>/goals.json
(goals.py 5.4). A goal is a KIND from the catalog (reconcile · revenge · keep_away · save_money · visit · leave_town) aimed
at a person or an amount — the machine walks its steps and checks each end itself (lesson plan_meta.min 0/18: a goal in
free words is never walked). Rows are made by goals.make, the same function play uses. ≤ max_open (3) open goals;
goals already closed in play stay as they are."""
from ._common import who_of, addr

ID = "goals"
ROOM = "npc"
NAME = {"th": "เป้าหมาย", "en": "goals"}
GROUP = {"th": "จิตใจ", "en": "Mind"}
DESC = {"th": "สิ่งที่คนนี้กำลังจะทำ (คืนดี · เอาคืน · หลบหน้า · เก็บเงิน · ไปหา · ย้ายเมือง)",
        "en": "what they are after (reconcile · revenge · avoid · save money · visit · leave town)"}
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:goals", "actors"]
PROMPT = "npc/goals.txt"
GATE = "white"
KINDS = ["reconcile", "revenge", "keep_away", "save_money", "visit", "leave_town"]     # = data/npc/actions.json goals.kinds
# W20 · the model is shown "avoid", never "keep_away": live (DeepSeek, 3/3, the prompt line already there) a brief about
# raising a child came back keep_away who=<the child> "กันพิปออกจากความเสี่ยง" — "keep X away (from danger)" is how the
# English name reads. The catalog keeps its id; only the word the model picks from changes.
ASK = {"avoid": "keep_away"}
ASK_KINDS = [next((a for a, k in ASK.items() if k == x), x) for x in KINDS]
NEEDS_WHO = {"reconcile", "revenge", "keep_away", "visit"}
# W20 (10-11) · real save: the author typed "เลี้ยงดูกัส" (raise Gus) and the model filed it as keep_away who=pc, why
# "กลัวพากัสเข้าไปในความเสี่ยง … อยากกันลูกออกจากเส้นทางอันตราย" — and keep_away is `avoid` the person 72 h: the mother was
# told to stay away from her son. Protecting someone is the opposite of avoiding them; a keep_away whose reason reads as
# care is never written (the prompt says so too — the model filed it anyway).
CARE_WORDS = ("ปกป้อง", "คุ้มครอง", "ดูแล", "เลี้ยง", "เป็นห่วง", "กันลูก", "กันเขาออก", "กันเธอออก", "พาเขาเข้าไปในความเสี่ยง",
              "protect", "care for", "look after", "shield", "raise", "keep him safe", "keep her safe", "keep them safe")
# not "อันตราย"/"danger" alone: avoiding a dangerous man IS keep_away (G5b)


def care_not_avoid(kind: str, why: str) -> bool:
    w = str(why or "").lower()
    return kind == "keep_away" and (any(x in w for x in CARE_WORDS) or bool(CARE_RE.search(w)))


import re
CARE_RE = re.compile(r"กัน\S{0,25}ออกจาก|ไม่ให้\S{0,40}(?:เสี่ยง|อันตราย)|away from (?:danger|harm|risk)")   # "กันพิปออกจากความเสี่ยง"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["goals", "note"],
          "properties": {"goals": {"type": "array", "maxItems": 3, "items": {
              "type": "object", "additionalProperties": False, "required": ["kind", "why"],
              "properties": {"kind": {"type": "string", "enum": ASK_KINDS}, "who": {"type": "string", "maxLength": 40},
                             "n": {"type": "integer", "minimum": 1}, "why": {"type": "string", "maxLength": 120}}}},
              "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"goals": [{"kind": "save_money", "n": 500, "why": "เก็บเงินซ่อมหลังคาโรงเตี๊ยมก่อนหน้าฝน"},
                     {"kind": "reconcile", "who": "gerd", "why": "ทะเลาะกับแกร์ดเรื่องหนี้เหล้า"}],
           "note": "เก็บเงิน 500 · คืนดีกับแกร์ด"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import goals as GL
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    people = {str(a.get("id")) for a in reads.get("actors") or [] if isinstance(a, dict)} or None   # None = not read (validate)
    old = (reads.get("actor:@:goals") or {}).get("goals") or []
    keep = [g for g in old if isinstance(g, dict) and g.get("state", "open") != "open"]   # play's history stays
    rows, seen = [], set()
    for x in proposal.get("goals") or []:
        kind, tgt = ASK.get(x.get("kind"), x.get("kind")), str(x.get("who") or "").strip() or None
        if kind not in KINDS or (kind in NEEDS_WHO and not tgt) or tgt == who:
            continue
        if care_not_avoid(kind, x.get("why")):
            continue                                      # W20 · protecting is not avoiding
        if tgt and people is not None and tgt not in people:
            continue                                      # a person nobody made — the machine could never walk to them
        n = x.get("n") if kind == "save_money" else None
        if kind == "save_money" and not (isinstance(n, int) and n > 0):
            continue
        if (kind, tgt) in seen:
            continue
        seen.add((kind, tgt))
        rows.append(GL.make(kind, f"g{len(keep) + len(rows) + 1}", who=tgt if kind in NEEDS_WHO else None, n=n,
                            why=str(x.get("why") or ""), by="author"))
    if not rows and "goals" not in proposal:
        return []
    # W20 · the card says each goal in words (the raw rows read as JSON — "อยู่ให้ห่าง กัส 72 ชม." went by unseen)
    names = {str(a.get("id")): a.get("name") or a.get("id") for a in reads.get("actors") or [] if isinstance(a, dict)}
    words = " · ".join(_words(g, names) for g in rows[:3])
    ad = addr(ctx, "เป้าหมาย", "Goals")
    if words:
        ad = {k: f"{v}: {words}" for k, v in ad.items()}
    return [{"file": f"Actors/{who}/goals.json", "key": "goals", "value": keep + rows[:3], "big": False, "address": ad}]


def _words(g: dict, names: dict) -> str:
    from web.v2 import goals as GL
    k = GL.table()["kinds"].get(g["kind"]) or {}
    w = str(k.get("th") or g["kind"]).format(who=names.get(g.get("who"), g.get("who") or ""), n=g.get("n") or "").strip()
    hrs = next((s.get("hours") for s in g.get("steps") or [] if s.get("hours")), None)
    return w + (f" ({hrs} ชม.)" if hrs else "")
