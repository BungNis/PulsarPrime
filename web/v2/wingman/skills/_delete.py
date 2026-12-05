"""v2 RSET (10-13 · เจ้านาย: "ทำให้วิงแมนสามารถลบเฉพาะส่วนได้ เช่น สั่งลบสตาร์อีเกิ้ลไปไม่ใช้แล้ว ส่วนที่เกี่ยวข้องก็จะหาย
หมด") · /ลบ — one logic, three rooms (world/delete.py · npc/delete.py · plot/delete.py).

The model only says WHICH thing the author means (from READS `entities` = refs.index: kind · id · name); everything that
goes with it is computed by code (refs.plan) — never by the model. A name that fits more than one thing → `ask` (the
round answers the question, no card).

The cards are one BUNDLE: every Write carries `bundle` {id, head, title, items, gone} — the page shows the head card
with the whole list and confirms/rejects the bundle as one (apply.confirm writes them as one log row → one undo brings it
all back). A removal the author asked for is not blocked by an author stamp on a value it removes (cards.build).
Names of the removed things still in free text are reported in the round's note (plan ❓1 ก. — never rewritten here).
"""
import secrets as _sec

_S = lambda n: {"type": "string", "maxLength": n}
KINDS = ("place", "actor", "faction", "lore", "secret", "arc", "beat")

NAME = {"th": "ลบ", "en": "delete"}
GROUP = {"th": "ตรวจ/สรุป", "en": "Check & summary"}
DESC = {"th": "ลบของชิ้นหนึ่ง (สถานที่ · ตัวละคร · ฝ่าย · สมุดโลก · ความลับ · อาร์ค · บีต) พร้อมทุกอย่างที่ผูกกับมัน — การ์ดแสดงรายการก่อนบันทึก",
        "en": "delete one thing (place · person · faction · world-book entry · secret · arc · beat) and everything tied to it — the card lists it all first"}
READS = ["entities"]
PROMPT = "delete.txt"
GATE = "white"

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["targets", "ask", "note"],
    "properties": {
        "targets": {"type": "array", "maxItems": 8, "items": {
            "type": "object", "additionalProperties": False, "required": ["kind", "id"],
            "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "id": _S(64)}}},
        "ask": _S(400),
        "note": _S(600),
    },
}

EXAMPLE = {"targets": [{"kind": "place", "id": "star_eagle"}], "ask": "",
           "note": "ลบยานสตาร์อีเกิ้ลพร้อมห้องในยานทั้งหมด"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import refs as REFS
    db = (ctx or {}).get("db")
    lang = (ctx or {}).get("lang") or "th"
    if db is None:                                   # registry.validate's dry run (no save) — one well-formed removal
        return [{"file": "World/lore.json", "key": "entries.sample", "value": None, "big": True,
                 "address": {"th": "สมุดโลก › sample", "en": "World book › sample"},
                 "bundle": {"id": "b_sample", "head": True, "title": {"th": "ลบ sample", "en": "delete sample"},
                            "items": [], "gone": {}}}]
    ask = str(proposal.get("ask") or "").strip()
    targets = [(t.get("kind"), str(t.get("id") or "")) for t in proposal.get("targets") or [] if isinstance(t, dict)]
    real = [(k, i) for k, i in targets if k in KINDS and REFS.exists(db, k, i)]
    missing = [i for k, i in targets if (k, i) not in real]
    if not real:
        msg = ask or (("ไม่พบสิ่งที่จะลบ: " + ", ".join(missing)) if lang == "th" else ("Nothing to delete: " + ", ".join(missing))
                      if missing else ("ยังไม่รู้ว่าจะลบอะไร — บอกชื่อได้เลย" if lang == "th" else "Which thing should go? Name it."))
        proposal["note"] = msg
        return []
    names = {(k, i): REFS.name_of(db, k, i) for k, i in real}
    p = REFS.plan(db, real)
    if not p["writes"]:
        proposal["note"] = "ไม่มีอะไรต้องลบ" if lang == "th" else "Nothing to delete."
        return []
    labels = lambda k: REFS.LABEL.get(k, (k, k))
    items = [{"kind": it["kind"], "id": it["id"], "name": names.get((it["kind"], it["id"])) or REFS.name_of(db, it["kind"], it["id"]),
              "label": {"th": labels(it["kind"])[0], "en": labels(it["kind"])[1]}}
             for it in p["items"]]
    head_names = " · ".join(names[t] for t in real)
    title = {"th": f"ลบ {head_names} (+ ที่ผูกกับมัน {max(0, len(items) - len(real))} ชิ้น · {len(p['writes'])} จุด)",
             "en": f"Delete {head_names} (+ {max(0, len(items) - len(real))} tied thing(s) · {len(p['writes'])} change(s))"}
    bid = "b_" + _sec.token_hex(4)
    out = []
    for n, w in enumerate(p["writes"]):
        out.append(dict(w, bundle={"id": bid, "head": n == 0, "title": title,
                                   "items": items if n == 0 else [], "gone": p["gone"] if n == 0 else {}}))
    gone_files = {w["file"] for w in p["writes"] if w["key"] == "" and w["value"] is None}
    hits = REFS.name_hits(db, REFS.names_of(db, real), skip=gone_files)
    note = str(proposal.get("note") or "").strip()
    rep = REFS.hits_text(hits, lang)
    proposal["note"] = (note + ("\n\n" + rep if rep else "")).strip()
    if missing:
        proposal["note"] += ("\n\n" if proposal["note"] else "") + (
            ("ไม่พบ: " if lang == "th" else "Not found: ") + ", ".join(missing))
    return out
