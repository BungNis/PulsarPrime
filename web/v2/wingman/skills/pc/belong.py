"""v2 · Wingman skill pc/belong (8C-C3 · /สังกัด) — the PC's group, rank and name among the world's factions:
identity.json faction + rank (membership — factions.py: the card is the one list) · World/factions/<id>/standing.json
rep.pc / bounty.pc (-100..100 · a bounty in the smallest money unit). Only factions that exist; a rank of that faction.
BOOK BK3 (10-22): a faction the world has no card for is no longer dropped in silence — it goes to the world room's
/ฝ่าย (`_need`: the loop has it made in this press, then builds these rows again with it in)."""
import re
ID = "belong"
ROOM = "pc"
NAME = {"th": "สังกัด", "en": "belonging"}
GROUP = {"th": "ชีวิตรอบตัว", "en": "Life around them"}
DESC = {"th": "กลุ่ม · ยศ · ชื่อเสียงกับแต่ละฝ่าย · ค่าหัว", "en": "group · rank · standing with each faction · bounty"}
READS = ["meta", "draft:pc", "actor:pc:identity", "factions"]
PROMPT = "pc/belong.txt"
GATE = "white"
_S = lambda n: {"type": "string", "maxLength": n}
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"member": {"type": "object", "additionalProperties": False, "required": ["faction"],
                                    "properties": {"faction": _S(40), "rank": _S(40), "name": _S(80)}},
                         "standing": {"type": "array", "maxItems": 12, "items": {
                             "type": "object", "additionalProperties": False, "required": ["faction"],
                             "properties": {"faction": _S(40), "rep": {"type": "integer", "minimum": -100, "maximum": 100},
                                            "bounty": {"type": "integer", "minimum": 0, "maximum": 100000000}}}},
                         "note": _S(600)}}
EXAMPLE = {"member": {"faction": "guild", "rank": "ยาม"}, "standing": [{"faction": "council", "rep": -20}],
           "note": "เป็นยามของสมาคม สภาเมืองไม่ค่อยชอบ"}


def to_writes(proposal: dict, ctx: dict) -> list:
    reads = (ctx or {}).get("reads") or {}
    facs = {f["id"]: f for f in reads.get("factions") or [] if isinstance(f, dict) and f.get("id")
            and (not f.get("pending") or f.get("mine"))}          # BOOK BK3 · one made earlier in this press counts
    if (ctx or {}).get("db") is None and not facs:      # validate(EXAMPLE) has no save
        facs = {"guild": {"id": "guild", "ranks": ["ยาม"]}, "council": {"id": "council"}}
    out = []
    m = proposal.get("member") or {}
    if m.get("faction") in facs:
        f = facs[m["faction"]]
        out.append({"file": "Actors/pc/identity.json", "key": "faction", "value": m["faction"], "big": False,
                    "address": {"th": f"ตัวละครของคุณ › สังกัด › {f.get('name') or m['faction']}", "en": f"Your character › Belongs to › {m['faction']}"}})
        rank = str(m.get("rank") or "").strip()
        if rank and rank in (f.get("ranks") or []):
            out.append({"file": "Actors/pc/identity.json", "key": "rank", "value": rank, "big": False,
                        "address": {"th": f"ตัวละครของคุณ › ยศ › {rank}", "en": f"Your character › Rank › {rank}"}})
    lack = []                                         # BOOK BK3 · factions this card names that the world lacks
    if m.get("faction") and m["faction"] not in facs and re.fullmatch(r"[a-z0-9_]{2,40}", str(m["faction"])):
        lack.append((m["faction"], m.get("name") or "", m.get("rank") or ""))
    for s in proposal.get("standing") or []:
        fid = s.get("faction")
        if fid not in facs:
            if fid and re.fullmatch(r"[a-z0-9_]{2,40}", str(fid)) and fid not in {x[0] for x in lack}:
                lack.append((fid, "", ""))
            continue
        fp = f"World/factions/{fid}/standing.json"
        for key in ("rep", "bounty"):
            v = s.get(key)
            if isinstance(v, int) and not isinstance(v, bool) and v != 0:
                out.append({"file": fp, "key": f"{key}.pc", "value": v, "big": False,
                            "address": {"th": f"ตัวละครของคุณ › {'ชื่อเสียงกับ' if key == 'rep' else 'ค่าหัวจาก'} {facs[fid].get('name') or fid} = {v}",
                                        "en": f"Your character › {key} with {fid} = {v}"}})
    if lack and (ctx or {}).get("db") is not None:
        who = (reads.get("actor:pc:identity") or {}).get("name") or "ตัวละครผู้เล่น"
        lines = [f"- id \"{f}\"" + (f" · {n}" if n else "") + (f" · {who} เป็นสมาชิก ยศ \"{r}\" (ต้องอยู่ในยศของฝ่าย)" if r else "")
                 for f, n, r in lack]
        proposal["_need"] = [{"room": "world", "skill": "faction", "what": ", ".join(n or f for f, n, _ in lack),
                              "brief": f"สร้างการ์ดฝ่าย/องค์กรเหล่านี้ (ใช้ id ตามนี้ ห้ามเปลี่ยน) — {who} ผูกอยู่กับมัน:\n" + "\n".join(lines)}]
    return out
