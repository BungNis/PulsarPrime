"""v2 · Wingman skill npc/size (SIZECARD 12-22 · /เทียบขนาด) — how two people's bodies compare, in the Wingman's words.
The machine measures (bodyscale.levels: heights × ratios → what is level with what); the Wingman infers the picture from
those facts + build · muscle · race and writes it. Kept on the pair's own relationship file: Actors/<a>/rel/<b>.json ›
size {text, h: {id: cm}} — h is filled here, never by the model; when a height changes the text is stale and the card
falls back to the measured line. Shown on the card and sent to the Narrator with [BODY_SCALE]."""
from ._common import who_of, addr, PC

ID = "size"
ROOM = "npc"
NAME = {"th": "เทียบขนาด", "en": "size"}
GROUP = {"th": "สังคม", "en": "Social"}
DESC = {"th": "คำเทียบขนาดตัวของสองคน (ที่ขึ้นในการ์ดความสัมพันธ์)", "en": "how two people's bodies compare (on the relationship card)"}
READS = ["meta", "actor:@:identity", "actors"]
PROMPT = "npc/size.txt"
GATE = "white"
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["with", "note"],
          "properties": {"with": {"type": "string", "maxLength": 40}, "text": {"type": "string", "maxLength": 400},
                         "clear": {"type": "boolean"}, "note": {"type": "string", "maxLength": 600}}}
EXAMPLE = {"with": "pc", "text": "หัวของเขาอยู่ต่ำกว่าไหล่ของเธอเล็กน้อย ต้องเงยหน้าจึงจะสบตากัน", "note": "เทียบจากส่วนสูงจริง"}


def to_writes(proposal: dict, ctx: dict) -> list:
    from web.v2 import bodyscale as BS
    who, b = who_of(ctx), str(proposal.get("with") or "").strip()
    text = str(proposal.get("text") or "").strip()
    clear = proposal.get("clear") is True
    if not who or not b or b == who or not (text or clear):
        return []
    db = (ctx or {}).get("db")
    fp, h = f"Actors/{who}/rel/{b}.json", {}
    if db is not None:
        pair = BS.rel_file(db, who, b)
        if not pair:
            return []
        fp, h = f"Actors/{pair[0]}/rel/{pair[1]}.json", BS.heights_of(db, who, b)
        if len(h) != 2 and not clear:
            return []
    cards = {str(a.get("id")): a for a in ((ctx or {}).get("reads") or {}).get("actors") or [] if isinstance(a, dict)}
    name_b = "คุณ" if b == PC else (cards.get(b) or {}).get("name") or b
    return [{"file": fp, "key": "size", "value": None if clear else {"text": text, "h": h}, "big": False,
             "address": addr(ctx, f"ขนาดตัวเทียบกับ {name_b}", f"body scale with {b}")}]
