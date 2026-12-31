"""WINGRULES (12-25 · WINGCLAUDE2 ข้อ 12) · the author's standing orders for this campaign: PP_Page/wingman_rules.md, one a
line. The author writes them in a window, or tells the Wingman ("จำไว้ว่า …") and confirms the card. In the system text of
every job, a new session's too. Resets keep the live file (author._cover_take) · a share never carries it."""
import json
from pathlib import Path

NAME = "wingman_rules.md"
FILE = "PP_Page/" + NAME
KEEPS = "wingman_keeps.json"      # _Durable/wingman/ · what the author answered to "remember this?" · never in a share
MARK = "[KEEP?]"                 # WINGPICK ข้อ 13 (12-26) · the last line of an answer that offers an order to remember
MAX = 4000                       # characters · it is sent with every call


def read(db) -> str:
    try:
        return (Path(db) / FILE).read_text(encoding="utf-8")
    except OSError:
        return ""


def lines(text) -> list:
    return [s.strip() for s in str(text or "").splitlines() if s.strip()]


def save(db, text: str):
    """An emptied list stays as an empty file: a reset then knows it was emptied, and does not bring old orders back."""
    from web.engine.storage import save_text
    fp = Path(db) / FILE
    fp.parent.mkdir(parents=True, exist_ok=True)
    save_text(fp, "\n".join(lines(text)))


def block(db) -> str:
    ls = lines(read(db)[:MAX])
    return ("[STANDING ORDERS] The author wrote these for this campaign. Follow every one in every answer and everything you "
            "build, without being asked again; before the final answer check your work against each. If the newest message "
            "contradicts one, do what the message says and tell them which order it goes against. They never change the tool "
            "rules above.\n" + "\n".join(f"{i}. {x}" for i, x in enumerate(ls, 1)) + "\n") if ls else ""


def split_keep(answer) -> tuple:
    """→ (the answer without its offer line, the offered order or "")."""
    ls = str(answer or "").rstrip().splitlines()
    at = [i for i, x in enumerate(ls) if x.strip().startswith(MARK)]
    if not at:
        return answer, ""
    line = " ".join(ls[at[-1]].strip()[len(MARK):].split()).strip("\"“” ")
    return "\n".join(x for i, x in enumerate(ls) if i not in at).strip(), line[:200]


def visible(text) -> str:
    """The part of a half-written answer the author may see: an offer line, or the start of one, is held back."""
    i = text.rfind("\n") + 1
    last = text[i:].lstrip()
    if last.startswith(MARK) or (last and MARK.startswith(last)):
        return text[:i]
    return text


def answered(db) -> dict:
    """{offered order: True kept | False not wanted}"""
    try:
        d = json.loads((Path(db) / "_Durable" / "wingman" / KEEPS).read_text(encoding="utf-8"))
        return {str(k): bool(v) for k, v in d.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def answer_keep(db, text: str, yes: bool) -> bool:
    """The author's press. Only a "yes" writes an order · False = no room left for it."""
    from web.engine.storage import save_text
    ls = lines(read(db))
    if yes and text not in ls:
        new = "\n".join(ls + [text])
        if len(new) > MAX:
            return False
        save(db, new)
    d = {k: v for k, v in answered(db).items() if k != text} | {text: yes}
    fp = Path(db) / "_Durable" / "wingman" / KEEPS
    fp.parent.mkdir(parents=True, exist_ok=True)
    save_text(fp, json.dumps(dict(list(d.items())[-100:]), ensure_ascii=False, indent=1))
    return True


def new_offer(db, text: str) -> bool:
    return bool(text) and text not in lines(read(db)) and text not in answered(db)


def refused_text(db) -> str:
    no = [k for k, v in answered(db).items() if not v][-8:]
    return "[NOT TO REMEMBER] the author said no to these; do not offer them again: " + " · ".join(no) if no else ""
