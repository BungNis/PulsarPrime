"""v2 · Wingman skill plot/read_plot (8E · /อ่านพล็อต) — KIND "draft": a plot draft (pasted after the command, else
PP_Page/plot_setting.md) goes to the plot room's talker, which reads it back with the save bar under it."""
ID = "read_plot"
ROOM = "plot"
KIND = "draft"
NAME = {"th": "อ่านพล็อต", "en": "read plot draft"}
GROUP = {"th": "ดูแล", "en": "Care"}
DESC = {"th": "วางร่างพล็อตต่อท้ายคำสั่ง วิงแมนอ่านกลับแล้วเสนอบันทึก", "en": "paste a plot draft after the command — read back, then a save offer"}
READS = ["draft:plot"]
PROMPT = None
SCHEMA = {}
GATE = "white"
EXAMPLE = {}


def to_writes(proposal: dict, ctx: dict) -> list:
    return []
