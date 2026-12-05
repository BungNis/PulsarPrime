"""v2 · Wingman skill world/lore_sort (BOOK BK2 10-22 · /จัดหมวด) — move world-book entries to the topic that fits them.
เจ้านาย: "จัดหมวดเพิ่มเติมด้วยก็ดี" — 74 of มาสเตอร์เทมเมอร์2's 142 entries sat under "other" because the nine fantasy
topics had no home for companies, an order's ranks, TEK gear, the 2030 economy or named people (lore.TOPICS now does).

Reads every entry SHORT (lore_index: id · topic · title · 200 chars) and answers only {id: topic} for the entries that
should move. Writes ONE key per entry — `entries.<id>.topic` — never the title, the text, `by` or `core`.
The moves are one BUNDLE (kind "edit"): one card listing every move, one press saves them, one undo puts them back.
An entry the author wrote moves too: a topic is where it is filed, not what it says (the card names whose it is)."""
import secrets

from web.v2 import lore as LORE

ID = "lore_sort"
ROOM = "world"
NAME = {"th": "จัดหมวด", "en": "sort topics"}
GROUP = {"th": "เรื่องของโลก", "en": "Lore"}
DESC = {"th": "ย้ายใบในสมุดโลกไปหมวดที่ตรงกว่า (แก้แค่หมวด ไม่แตะเนื้อหา) — กดบันทึกครั้งเดียวทั้งชุด",
        "en": "move world-book entries to a better topic (the topic only, never the text) — one press saves them all"}
READS = ["meta", "lore_index"]
PROMPT = "world/lore_sort.txt"
GATE = "white"

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["moves", "note"],
    "properties": {
        "moves": {"type": "array", "maxItems": 300, "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "topic"],
            "properties": {"id": {"type": "string", "maxLength": 48},
                           "topic": {"type": "string", "enum": list(LORE.TOPICS)}}}},
        "note": {"type": "string", "maxLength": 600},
    },
}

EXAMPLE = {"moves": [{"id": "guild_charter", "topic": "org"}, {"id": "steam_engine", "topic": "tech"}],
           "note": "ย้าย 2 ใบจาก อื่นๆ — กฎบัตรกิลด์ไปหมวดองค์กร · เครื่องจักรไอน้ำไปหมวดเทคโนโลยี"}


def to_writes(proposal: dict, ctx: dict) -> list:
    root = (ctx or {}).get("db")
    have = LORE.entries(root) if root is not None else {"guild_charter": {"topic": "other", "title": "กฎบัตรกิลด์"},
                                                        "steam_engine": {"topic": "other", "title": "เครื่องจักรไอน้ำ"}}
    moves, seen = [], set()
    for m in proposal.get("moves") or []:
        eid, t = str((m or {}).get("id") or ""), (m or {}).get("topic")
        e = have.get(eid)
        if not e or t not in LORE.TOPICS or eid in seen or (e.get("topic") if e.get("topic") in LORE.TOPICS else "other") == t:
            continue                                  # unknown id · unknown topic · twice · already there = no card
        seen.add(eid)
        moves.append((eid, e, t))
    if not moves:
        return []
    th = lambda t: LORE.topic_label(t, "th")
    en = lambda t: LORE.topic_label(t, "en")
    items = [{"kind": "lore", "id": eid, "name": str(e.get("title") or eid) + (" (เจ้าของเรื่องเขียน)" if e.get("by") == "author" else ""),
              "label": {"th": f"{th(e.get('topic') or 'other')} → {th(t)}", "en": f"{en(e.get('topic') or 'other')} → {en(t)}"}}
             for eid, e, t in moves]
    title = {"th": f"จัดหมวดสมุดโลก {len(moves)} ใบ", "en": f"Re-file {len(moves)} world-book entries"}
    bid = "b_" + secrets.token_hex(4)
    out = []
    for n, (eid, e, t) in enumerate(moves):
        name = str(e.get("title") or eid)
        out.append({"file": LORE.FILE, "key": f"entries.{eid}.topic", "value": t, "big": False,
                    "address": {"th": f"สมุดโลก › {name} › หมวด: {th(e.get('topic') or 'other')} → {th(t)}",
                                "en": f"World book › {name} › topic: {en(e.get('topic') or 'other')} → {en(t)}"},
                    "bundle": {"id": bid, "head": n == 0, "title": title, "kind": "edit", "items": items if n == 0 else [], "gone": {}}})
    return out
