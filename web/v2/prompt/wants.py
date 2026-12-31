"""WANTS 12-26 (docs/plans/แผนลงมือ คนเล่ารู้เหตุผลตัวละคร (WANTS 12-26).md) · the planner settles what each person here is after; the
narrator only got a posture and a mood, so an offer the plan was built on never reached the page. One line a person, the
planner's `intent` alone: no beats, no `gist`, no wording — the narrator still chooses how (the 11-14 fact+frame cut stands).
Not the PC's (the player decides), not on a mature save yet (ก้อน I)."""

HEAD = ("[WANTS] สิ่งที่แต่ละคนอยากทำให้ได้ในเทิร์นนี้ · ผู้เล่าเลือกคำพูดและท่าทางเอง ให้เห็นจากสิ่งที่เขาพูดและทำ · ถ้าเป็นการชวน ขอ เสนอ หรือสั่ง "
        "ให้พูดออกมาบนหน้า แล้วจบตาม [END] · ถ้าเรื่องนั้นเพิ่งถามและตอบกันไปแล้ว แม้คนถามเป็นอีกคน ให้ต่อจากคำตอบนั้น ไม่ถามคำถามเดิม · ถ้าเขาปิดหรือบิดเรื่องอะไรอยู่ "
        "บทเล่าแค่สิ่งที่คนนอกเห็น ห้ามเฉลยว่าปิดอะไรหรือโกหก")
LONGER = " · [DRIVE]/[PLAN] คือเป้าหมายระยะยาวของเขา เทิร์นนี้เอา [WANTS] ก่อน"


def held(tc) -> bool:
    """A mature save keeps the old frame, byte for byte, until ก้อน I."""
    return bool((getattr(tc.save, "meta", None) or {}).get("mature"))


def wants_line(tc, name_of, longer=False) -> str:
    """name_of(cast row) → the name [CHARACTERS] shows. "" = nothing to say, or a save this is not open for."""
    if held(tc):
        return ""
    rows = []
    for c in tc.plan.get("cast") or []:
        if not isinstance(c, dict) or c.get("id") == "pc":
            continue
        say = c.get("say")
        say = [say] if isinstance(say, dict) else say if isinstance(say, list) else []
        got = list(dict.fromkeys(str(x.get("intent") or "").strip() for x in say if isinstance(x, dict)))
        got = [x[:200] for x in got if x]
        if got:
            who = str(name_of(c))
            rows.append(("คนแถวนี้" if "crowd:" in who else who) + " — " + " แล้ว ".join(got))      # a slot id is no name
    return HEAD + (LONGER if longer else "") + ": " + " || ".join(rows) if rows else ""


def typed_words(pc, words) -> str:
    """The player's own lines (item 2). Live 12-25: 2 of 5 typed turns opened on the ANSWER, the question itself nowhere: they
    had been read as already said."""
    return (f"What [PLAYER] typed is NOT on the page yet. Write {pc} saying it, once, word for word, before anyone answers it: "
            f"{' / '.join(words)}. ") if words else ""


def typed_last(pc, words) -> str:
    """The same demand as the frame's LAST line: from the middle of [PC LINES] it still lost 6 of 24 (w1.json)."""
    return (f"[FIRST ON THE PAGE] Open with what [PLAYER] typed, in the order typed (what {pc} does before speaking comes before the words): {pc} says "
            f"{' / '.join(words)} in \"quotes\", word for word. Only after that does anyone answer. A turn that opens on the answer has lost the player's line.") if words else ""
