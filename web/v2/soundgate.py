"""HISTSOUND 12-21 · sound_gate + its regexes, split out of turn.py so prompt/build.py can use them without a circular import.
SNDUNIT 12-21 · the narrator's own unit `-*WORD* -*` is matched whole (was: only the inner *WORD*, leaving `- -*` debris that
filled the history and made the model loop `-* -* -*`); a final sweep removes any orphan dash/asterisk tokens."""
import re


_SND_STAR = r"\*(?=[^*\n]{0,24}\*)([^*\n]*?[\u0E00-\u0E7F][^*\n]*?)\*"
_SND_DASH = r"(?<![\w\u0E00-\u0E7F])-\s?([\u0E00-\u0E7F]{1,12})\s?-\*?"
# SNDUNIT 12-21 · whole unit: leading -/* (≥1) + Thai word (spaces/ๆ inside, ≤16 chars) + optional * + optional space + a dash + optional *
_SND_UNIT = (r"(?<![\w\u0E00-\u0E7F])(?=[-*])-?\*?([\u0E00-\u0E7F](?:[\u0E00-\u0E7F ]{0,14}[\u0E00-\u0E7F])?)"
             r"\*?[ ]?-\*?(?![\w\u0E00-\u0E7F*])")
_SND_RE = re.compile(_SND_UNIT + "|" + _SND_DASH + "|" + _SND_STAR)
_QUOTE_RE = re.compile(r'["\u201c][^"\u201d\n]*["\u201d]')
_DEBRIS_RE = re.compile(r"(?:(?<=[ \t])|^)[-*]{1,3}(?:[ \t]+[-*]{1,3})*(?=[ \t]|$)", re.M)
_RULE_LINE = re.compile(r"^[ \t]*[-*_]{3,}[ \t]*$")


def _in(spans, i):
    return any(a <= i < b for a, b in spans)


def debris_sweep(text: str) -> str:
    """SNDUNIT 12-21 · drop orphan tokens made only of -/* between spaces or line edges. Never: a list bullet (`- word`),
    a `---`/`***` rule line, a lone `-` beside a digit (ranges), or anything inside "double quotes"."""
    if not text or ("-" not in text and "*" not in text):
        return text
    quotes = [m.span() for m in _QUOTE_RE.finditer(text)]
    out, last = [], 0
    for m in _DEBRIS_RE.finditer(text):
        a, b = m.span()
        if _in(quotes, a):
            continue
        ls = text.rfind("\n", 0, a) + 1
        le = text.find("\n", a)
        le = len(text) if le < 0 else le
        if _RULE_LINE.match(text[ls:le]):
            continue
        tok = m.group(0)
        single = tok in ("-", "*")
        if single and a == ls and re.match(r"[ \t]+[^-*\s]", text[b:le]):
            continue                                   # list bullet
        if single and tok == "-" and (re.search(r"\d[ \t]*$", text[ls:a]) or re.match(r"[ \t]*\d", text[b:le])):
            continue                                   # 10 - 12
        out.append(text[last:a])
        last = b
    if not out:
        return text
    out.append(text[last:])
    s = "".join(out)
    s = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", s)
    s = re.sub(r"[ \t]+(?=\n)", "", s)
    s = re.sub(r"(?m)^[ \t]+$", "", s)
    return s.strip(" \t") if "\n" not in s else s


def sound_gate(text: str, cap: int) -> tuple:
    """S5 · transcribed sounds in all forms — *word* (Thai, ≤12 non-space chars), the dash forms -word - / -word-* and the
    narrator's unit -*word* -* — outside quoted speech. Every kept form becomes *word*; sounds past the first `cap` are cut
    out cleanly (dashes/asterisks with them); orphan dash/asterisk debris is always swept.
    -> (text, found, kept, converted)"""
    quotes = [m.span() for m in _QUOTE_RE.finditer(text)]
    hits = []
    for m in _SND_RE.finditer(text):
        if _in(quotes, m.start()):
            continue
        kind = 0 if m.group(1) is not None else (1 if m.group(2) is not None else 2)
        w = m.group(1 + kind) or ""
        if len(re.sub(r"\s", "", w)) > 12 or not w.strip() or (kind == 2 and "-" in w):   # SNDUNIT · a star span swallowing dashes is debris, not a sound
            continue
        hits.append((m.start(), m.end(), w.strip(), kind < 2 and m.group(0) != "*" + w.strip() + "*"))
    if not hits:
        return debris_sweep(text), 0, 0, 0
    out, last, kept, conv = [], 0, 0, 0
    for a, b, w, dash in hits:
        out.append(text[last:a])
        last = b
        if kept < cap:
            kept += 1
            conv += 1 if dash else 0
            out.append("*" + w + "*")
        else:                                            # cut it out; one space of the two around it goes with it
            pre = "".join(out)
            if pre.endswith(" ") and text[b:b + 1] in (" ", "\n", ""):
                out[:] = [pre[:-1]]
            elif text[b:b + 1] == " " and (not pre or pre.endswith("\n")):
                last = b + 1
    out.append(text[last:])
    s = "".join(out)
    if kept < len(hits):
        s = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", s)
    return debris_sweep(s), len(hits), kept, conv
