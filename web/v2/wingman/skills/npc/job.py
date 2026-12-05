"""v2 · Wingman skill npc/job (8D-D3 · /อาชีพ +สต็อกร้าน) — what a person does for a living: identity.job (an id of
World/jobs.json — the world room's /อาชีพ makes jobs; jobs.py reads only the job's parts, never its name) and, for someone
who sells, their SHOP in Actors/<who>/items.json: "shop" {restock: [{k, n, every_days}], buyback?} + the stock rows
(at "stock" · items.Ledger restocks UP TO n every_days). Kinds from the world's catalog only. The person's carried rows
are kept (the same file as /ของติดตัว — read with this round's cards laid over, registry._run_overlay).
❓ 8D ข้อ C (default ก): a job the world does not have yet is NOT made here — BOOK BK3 (10-22): it is handed to the world
room's /อาชีพ (and a stock kind the catalog lacks to /ของ) through `_need`; the loop has them made, then builds this again."""
import re

from ._common import who_of, addr, name_of

ID = "job"
ROOM = "npc"
NAME = {"th": "อาชีพ", "en": "job"}
GROUP = {"th": "ชีวิต", "en": "Life"}
DESC = {"th": "อาชีพจากของโลก · ร้าน + ของในร้าน (คนที่ขายของ)", "en": "a job the world has · a shop + its stock (for sellers)"}
READS = ["meta", "draft:npc", "actor:@:identity", "actor:@:items", "file:World/jobs.json", "catalog"]
PROMPT = "npc/job.txt"
GATE = "white"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["job", "note"],
          "properties": {"job": {"type": "string", "maxLength": 40}, "job_name": {"type": "string", "maxLength": 80},
                         "stock": {"type": "array", "maxItems": 30, "items": {
                             "type": "object", "additionalProperties": False, "required": ["k", "n"],
                             "properties": {"k": {"type": "string", "maxLength": 40}, "name": {"type": "string", "maxLength": 80},
                                            "n": {"type": "integer", "minimum": 1, "maximum": 999},
                                            "every_days": {"type": "integer", "minimum": 1, "maximum": 365}}}},
                         "buyback": {"type": "number", "minimum": 0, "maximum": 1},
                         "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"job": "innkeeper", "stock": [{"k": "ale", "n": 20, "every_days": 3}, {"k": "bread", "n": 10, "every_days": 1}],
           "note": "เจ้าของโรงเตี๊ยม ขายเหล้าและขนมปัง"}


def to_writes(proposal: dict, ctx: dict) -> list:
    who = who_of(ctx)
    if not who:
        return []
    reads = (ctx or {}).get("reads") or {}
    root = (ctx or {}).get("db")
    jobs = {j.get("id") for j in ((reads.get("file:World/jobs.json") or {}).get("jobs") or []) if isinstance(j, dict)}
    cat = {i.get("id") for i in ((reads.get("catalog") or {}).get("items") or []) if isinstance(i, dict)}
    if root is None:                                   # validate(EXAMPLE) has no save — the example's ids count as known
        jobs, cat = jobs | {"innkeeper"}, cat | {"ale", "bread"}
    out = []
    jid = str(proposal.get("job") or "").strip()
    if jid and jid in jobs:
        out.append({"file": f"Actors/{who}/identity.json", "key": "job", "value": jid, "big": False, "address": addr(ctx, "อาชีพ", "Job")})
    slugish = lambda x: bool(re.fullmatch(r"[a-z0-9_]{2,40}", x or ""))
    need, lack = [], []
    if jid and jid not in jobs and slugish(jid) and root is not None:
        need.append({"room": "world", "skill": "jobs", "what": str(proposal.get("job_name") or jid),
                     "brief": f"เพิ่มอาชีพ id \"{jid}\" ({proposal.get('job_name') or jid}) ในโลก (ใช้ id นี้ ห้ามเปลี่ยน) — "
                              f"เป็นอาชีพของ {name_of(ctx)}"})
    stock, seen = [], set()
    for s in proposal.get("stock") or []:
        k = str(s.get("k") or "").strip()
        if k not in cat and slugish(k) and root is not None and k not in {x["k"] for x in lack}:
            lack.append(s)
        if k in cat and k not in seen:
            seen.add(k)
            stock.append({"k": k, "n": int(s["n"]), "every_days": int(s.get("every_days") or 1)})
    if stock:
        fp = f"Actors/{who}/items.json"
        cur = (reads.get("actor:@:items") or {}).get("rows") or []
        rows = [r for r in cur if isinstance(r, dict) and r.get("at") != "stock"] + \
               [{"k": s["k"], "n": s["n"], "at": "stock"} for s in stock]
        shop = {"restock": stock}
        if isinstance(proposal.get("buyback"), (int, float)) and not isinstance(proposal.get("buyback"), bool):
            shop["buyback"] = round(float(proposal["buyback"]), 3)
        out.append({"file": fp, "key": "shop", "value": shop, "big": False,
                    "address": addr(ctx, f"ร้าน › เติมของ {len(stock)} อย่าง", f"Shop › restocks {len(stock)} kinds")})
        out.append({"file": fp, "key": "rows", "value": rows, "big": False,
                    "address": addr(ctx, f"ร้าน › ของในร้าน {len(stock)} อย่าง", f"Shop › stock {len(stock)} kinds")})
    if lack:
        need.append({"room": "world", "skill": "items", "what": ", ".join(str(x.get("name") or x["k"]) for x in lack),
                     "brief": f"เพิ่มของเหล่านี้ในแคตตาล็อกของโลก — เป็นของที่ร้านของ {name_of(ctx)} ขาย (ใช้ id ตามนี้ ห้ามเปลี่ยน):\n"
                              + "\n".join(f"- id \"{x['k']}\" · {x.get('name') or x['k']}" for x in lack)})
    if need:
        proposal["_need"] = need
    return out
