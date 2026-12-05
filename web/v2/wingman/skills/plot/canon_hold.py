"""v2 · Wingman skill plot/canon_hold (8E-E2 · /ความยึดต้นฉบับ · 13.3) — how hard the story pulls back to its plan:
Meta.json canon_hold high (try a stand-in first, always · twice the grace) · mid (adapt when natural, else let it lapse —
the default) · free (the plan is inspiration: a beat past its grace lapses, never forced into a turn) + show_divergence
(the player's screen shows the gauge — off by default: spoilers). This skill owns both keys (O3)."""
ID = "canon_hold"
ROOM = "plot"
NAME = {"th": "ความยึดต้นฉบับ", "en": "canon hold"}
GROUP = {"th": "ตั้งค่า", "en": "Settings"}
DESC = {"th": "ยึดแผนมาก · กลาง · อิสระ · โชว์มาตรวัดความต่างบนจอเล่นไหม", "en": "hold the plan high · mid · free · show the gauge to the player"}
READS = ["meta", "draft:plot"]
PROMPT = "plot/canon_hold.txt"
GATE = "white"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["note"],
          "properties": {"canon_hold": {"type": "string", "enum": ["high", "mid", "free"]},
                         "show_divergence": {"type": "boolean"}, "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"canon_hold": "high", "note": "ยึดแผนมาก"}
WORD = {"high": "ยึดมาก", "mid": "กลาง", "free": "อิสระ"}


def to_writes(proposal: dict, ctx: dict) -> list:
    out = []
    h = proposal.get("canon_hold")
    if h in WORD:
        out.append({"file": "Meta.json", "key": "canon_hold", "value": h, "big": False,
                    "address": {"th": f"พล็อต › ความยึดต้นฉบับ: {WORD[h]}", "en": f"Plot › Canon hold: {h}"}})
    if isinstance(proposal.get("show_divergence"), bool):
        v = proposal["show_divergence"]
        out.append({"file": "Meta.json", "key": "show_divergence", "value": v, "big": False,
                    "address": {"th": f"พล็อต › โชว์มาตรวัดความต่างบนจอเล่น: {'เปิด' if v else 'ปิด'}", "en": f"Plot › Show divergence: {v}"}})
    return out
