"""v2 · Wingman skill pc/gear (8C-C3 · /ของติดตัว) — what the PC carries and wears as the story starts:
Actors/pc/items.json rows (items.Ledger · 4.x). Only kinds in the world's catalog (World/catalog/*.json, /ของ); money
as ONE row of the economy's money id, counted in the smallest unit (/เศรษฐกิจ units). A worn or held thing is its own
piece (`i` = "<kind>@a.<n>" — "a" = authored, never a turn number the ledger will reuse) on a slot the body has
(items.can_wear). ⭐ v1 started 23 of 23 PCs with an empty bag. The whole list is one card (it replaces what was there).
BOOK BK3 (10-22 · มาสเตอร์เทมเมอร์2: "แล็ปท็อป โทรศัพท์ กระเป๋าเอกสาร" were dropped in silence and pushed into the
background as words): a thing the catalog lacks is listed with a new id + name + cat and handed to the world room's /ของ
(`_need`) — the loop has it made, then builds this list again with it in."""
import re

ID = "gear"
ROOM = "pc"
NAME = {"th": "ของติดตัว", "en": "gear"}
GROUP = {"th": "ชีวิตรอบตัว", "en": "Life around them"}
DESC = {"th": "กระเป๋า · ของที่สวม/ถือ · เงิน (จากแคตตาล็อกของโลก)", "en": "bag · worn/held · money (from the world's catalog)"}
READS = ["meta", "draft:pc", "actor:pc:identity", "catalog", "file:Actors/pc/items.json"]
PROMPT = "pc/gear.txt"
GATE = "white"
FILE = "Actors/pc/items.json"
_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["items", "money", "note"],
          "properties": {"items": {"type": "array", "maxItems": 30, "items": {
              "type": "object", "additionalProperties": False, "required": ["k", "n", "at"],
              "properties": {"k": _S(40), "n": {"type": "integer", "minimum": 1, "maximum": 999}, "at": _S(30),
                             "name": _S(80), "cat": _S(20)}}},          # name · cat: only for a kind the catalog lacks
              "money": {"type": "integer", "minimum": 0, "maximum": 100000000},
              "note": _S(600)}}
EXAMPLE = {"items": [{"k": "bread", "n": 2, "at": "bag"}, {"k": "cloak", "n": 1, "at": "wear:outer"}], "money": 127,
           "note": "ขนมปังสองก้อน เสื้อคลุม เงินติดตัวนิดหน่อย"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import items as IT
    from web.v2.bodies import race_of
    reads = (ctx or {}).get("reads") or {}
    root = (ctx or {}).get("db")
    cat = {i["id"]: i for i in ((reads.get("catalog") or {}).get("items") or []) if isinstance(i, dict) and i.get("id")}
    if root is None and not cat:                       # validate(EXAMPLE) has no save — take the example's kinds as known
        cat = {"bread": {"id": "bread"}, "cloak": {"id": "cloak", "slots": ["outer"]}}
    money_id = (reads.get("catalog") or {}).get("money") or IT.economy()["money"]["id"]
    race = race_of(reads.get("actor:pc:identity") or {}, root) if root is not None else "human"
    rows, used, n_piece, dropped, lack = [], set(), 0, [], []
    for it in proposal.get("items") or []:
        k, at, n = str(it.get("k") or ""), str(it.get("at") or "bag"), int(it.get("n") or 1)
        kind = cat.get(k)
        if not kind:
            dropped.append(k)
            if k and re.fullmatch(r"[a-z0-9_]{2,40}", k):
                lack.append(it)
            continue
        if at in ("hand:L", "hand:R") and "two_hands" in (kind.get("tags") or []):
            at = "hand:LR"                             # a two-handed thing held is held in both hands
        if at.startswith("wear:") or at.startswith("hand:"):
            slot = at.split(":", 1)[1]
            why = IT.can_wear(root, (ctx or {}).get("owner") or "pc", kind, slot, race) if root is not None else None   # 8D: an NPC's own body
            if why or at in used:
                at = "bag"                             # it cannot go there (or the slot is taken) — it is carried instead
        if at == "bag":
            rows.append({"k": k, "n": n, "at": "bag"})
        else:
            used.add(at)
            n_piece += 1
            rows.append({"k": k, "n": 1, "at": at, "i": f"{k}@a.{n_piece}"})
            if n > 1:
                rows.append({"k": k, "n": n - 1, "at": "bag"})
    if lack:                                          # BOOK BK3 · the world room makes them, then this runs again
        owner = (ctx or {}).get("owner") or "pc"
        who = ((reads.get("actor:pc:identity") or {}).get("name") or ("ตัวละครผู้เล่น" if owner == "pc" else owner))
        lines = [f"- id \"{x['k']}\" · {x.get('name') or x['k']}" + (f" · หมวด {x['cat']}" if x.get("cat") else "")
                 + f" · {str(x.get('at') or 'bag')}" for x in lack]
        proposal["_need"] = [{"room": "world", "skill": "items",
                              "what": ", ".join(str(x.get("name") or x["k"]) for x in lack),
                              "brief": f"เพิ่มของเหล่านี้ในแคตตาล็อกของโลก — เป็นของที่ {who} พกติดตัวตอนเริ่มเรื่อง ต้องมีในโลกก่อนจึงถือได้ · "
                                       f"ใช้ id ตามนี้ทุกตัว (ห้ามเปลี่ยน) ตั้งราคา/น้ำหนัก/หมวดให้สมจริงตามโลก:\n" + "\n".join(lines)}]
    if isinstance(proposal.get("money"), int) and proposal["money"] > 0:
        rows.insert(0, {"k": money_id, "n": int(proposal["money"]), "at": "bag"})
    if not rows:
        return []
    words = IT.money_words(root, proposal.get("money") or 0) if root is not None else str(proposal.get("money") or 0)
    th = f"ตัวละครของคุณ › ของติดตัว › {len(rows)} แถว · เงิน {words}" + (f" (ไม่มีในแคตตาล็อก: {', '.join(dropped)})" if dropped else "")
    return [{"file": FILE, "key": "rows", "value": rows, "big": False,
             "address": {"th": th, "en": f"Your character › Gear › {len(rows)} rows" + (f" (not in the catalog: {', '.join(dropped)})" if dropped else "")}}]
