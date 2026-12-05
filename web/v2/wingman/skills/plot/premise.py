"""v2 · Wingman skill plot/premise (8E-E2 · /พรีมิส) — where the world is heading if the player does nothing (v1
Showrunner's premise, moved as an idea, not a file): World/plot/arcs.json premise (one or two sentences — the Auditor's
[PLOT] carries it, F5) · tempo crisis|unsettled|steady|slow · expand_at (13.10: when the current arc is this far along,
the next arc's beats are due — 0.3-0.95, default 0.7)."""
ID = "premise"
ROOM = "plot"
NAME = {"th": "พรีมิส", "en": "premise"}
GROUP = {"th": "เส้นเรื่อง", "en": "Story line"}
DESC = {"th": "ถ้าผู้เล่นไม่แตะ โลกกำลังไปทางไหน · จังหวะเรื่อง", "en": "where the world goes if nobody intervenes · the tempo"}
READS = ["meta", "draft:plot", "plot"]
PROMPT = "plot/premise.txt"
GATE = "white"
TEMPO = ["crisis", "unsettled", "steady", "slow"]
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["premise", "note"],
          "properties": {"premise": {"type": "string", "maxLength": 300}, "tempo": {"type": "string", "enum": TEMPO},
                         "expand_at": {"type": "number", "minimum": 0.3, "maximum": 0.95},
                         "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"premise": "กิลด์โจรสลัดกำลังซื้อตัวยามท่าเรือทีละคน อีกหนึ่งเดือนท่าเรือจะเป็นของพวกมันโดยไม่ต้องรบ",
           "tempo": "unsettled", "note": "พรีมิส: ท่าเรือค่อยๆ ตกเป็นของโจรสลัด"}
F = "World/plot/arcs.json"


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    p = str(proposal.get("premise") or "").strip()
    if p:
        out.append({"file": F, "key": "premise", "value": p[:300], "big": False, "address": {"th": "พล็อต › พรีมิส", "en": "Plot › Premise"}})
    if proposal.get("tempo") in TEMPO:
        out.append({"file": F, "key": "tempo", "value": proposal["tempo"], "big": False, "address": {"th": f"พล็อต › จังหวะ {proposal['tempo']}", "en": f"Plot › Tempo {proposal['tempo']}"}})
    e = proposal.get("expand_at")
    if isinstance(e, (int, float)) and not isinstance(e, bool) and 0.3 <= e <= 0.95:
        out.append({"file": F, "key": "expand_at", "value": round(float(e), 2), "big": False, "address": {"th": f"พล็อต › ขยายภาคที่ {int(e * 100)}%", "en": f"Plot › Expand at {int(e * 100)}%"}})
    return out
