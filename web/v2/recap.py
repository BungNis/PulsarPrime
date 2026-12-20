"""PLAYAID R (12-16) · the story recap — a compact shared memory of turns older than the prose window.

Every `every` logged turns (5 — the Auditor's history window) the secondary model reads that block's 5 turns and
writes a short recap (<= max_chars) of what happened: who did what to whom · where/when · promises · objects
gained/lost · secrets learned · relationship/emotion changes · open threads. The recap is an INDEX, not the
detail: it keeps the anchors (names, places, things, promises) so the playing AI knows WHAT exists and can ask
for the detail through its own recall request (the [RECALL_ASK] lane).

    Turn/recap.json   {"blocks": [{turn_ids, from, to, text, pc_text?}], "past": "<rolled-up older memory>"}
                      Turn/ is inside the per-turn snapshots → undo/rewind restores the recap with the turns.
    a block with a cut-away turn also gets `pc_text` — only what the PC witnessed (the Narrator's wall);
    blocks without one reuse `text`.
    older than keep_blocks → merged with `past` into one long-term line (<= past_chars).

No recap by default = no prompt grows: an empty state returns "".
"""
import json
from pathlib import Path

from .scene import read, write

TABLE = Path(__file__).resolve().parent / "data" / "core" / "recap.json"
FP = ("Turn", "recap.json")


def table() -> dict:
    return json.loads(TABLE.read_text(encoding="utf-8"))


def _fp(db) -> Path:
    return Path(db).joinpath(*FP)


def load(db) -> dict:
    try:
        d = read(_fp(db), {}) or {}
    except Exception:
        d = {}
    blocks = [b for b in (d.get("blocks") or []) if isinstance(b, dict) and isinstance(b.get("text"), str)
              and isinstance(b.get("turn_ids"), list) and b["turn_ids"]]
    return {"blocks": blocks, "past": str(d.get("past") or "")}


def save(db, st: dict):
    write(_fp(db), {"blocks": list(st.get("blocks") or [])[:64], "past": str(st.get("past") or "")})


def chunks(turns, every: int = None):
    """Complete groups of `every` consecutive logged turns (by order in the log, so a reset/odd start still works)."""
    every = max(1, int(every or table()["every"]))
    rows = [t for t in (turns or []) if isinstance(t, dict)]
    return [rows[i:i + every] for i in range(0, len(rows) - every + 1, every)]


def _ids(group) -> tuple:
    return tuple(int(t.get("turn_id") or 0) for t in group)


def _cap(text: str, n: int) -> str:
    s = " ".join(str(text or "").split())
    if len(s) <= n:
        return s
    cut = s[: n - 1]
    for sep in (" · ", " ", "."):
        i = cut.rfind(sep)
        if i >= n // 2:
            return cut[:i].rstrip() + "…"
    return cut.rstrip() + "…"


def _when(m) -> str:
    if m is None:
        return ""
    m = int(m)
    return f"วัน {m // 1440 + 1} {m % 1440 // 60:02d}:{m % 60:02d}"


def _material(db, group, save, pc_only: bool) -> tuple:
    """The turn records of one block as text. Returns (text, has_cut). For pc_only, cut-away turns are left out
    (the camera was with someone else — the PC was not there and does not know it)."""
    try:
        from . import cutaway as CUT
        cuts = CUT.turns_map(db)
    except Exception:
        cuts = {}
    has_cut = any(int(t.get("turn_id") or 0) in cuts for t in group)
    out = []
    for t in group:
        tid = int(t.get("turn_id") or 0)
        c = cuts.get(tid)
        if c and pc_only:
            continue
        v2 = (t.get("auditor_output") or {}).get("v2") or {}
        plan = v2.get("plan") or {}
        when = _when(v2.get("now"))
        here = v2.get("here_after") or v2.get("here") or ""
        place = ""
        try:
            place = save.place_name(here) if save and here else ""
        except Exception:
            place = here
        bits = [f"T{tid}" + (f" [{when}]" if when else "") + (f" @{place}" if place else "")]
        if c:
            bits.append(f"[กล้องอยู่กับ{c} — PC ไม่ได้อยู่ในฉากนี้]")
        intent = str((plan.get("act") or {}).get("intent") or "").strip()
        end = str((plan.get("beats") or {}).get("end") or "").strip()
        if intent:
            bits.append(f"แผน: {intent[:160]}")
        if end:
            bits.append(f"จบ: {end[:160]}")
        p = str(t.get("player_input") or "").strip()
        n = str(t.get("narrator_output") or "").strip()
        if p:
            bits.append(f"ผู้เล่น: {p[:300]}")
        if n:
            bits.append(f"ผู้เล่า: {n}")
        out.append(" | ".join(x for x in bits if x))
    return "\n".join(out), has_cut


RECAP_SYS = (
    "[SYSTEM] You keep the running memory of a Thai interactive story. Read the turn records below and write a compact "
    "recap in Thai for the model that will continue the story later and can no longer see these turns. "
    "Use at most {max_chars} characters. You MUST keep, where they exist: who did what to whom · where and when · "
    "promises and agreements · objects/items gained, lost or given · secrets and what was learned · relationship or "
    "emotional changes · open threads and unfinished business. Keep the names, places and things exactly as written. "
    "Do not invent and do not guess. Leave out sensory description and line-by-line dialogue. "
    "Write plain sentences separated by ' · ' (no markdown). "
    "{pc_note}"
    "[OUT] JSON only: {{\"recap\": \"<the recap>\"}}"
)
PC_NOTE = ("This block contains a scene the PC was not in: write ONLY what the player character witnessed — "
           "do not mention anything that happened away from the PC. ")
PC_ONLY_NOTE = ("Write ONLY what the player character witnessed and knows; never mention scenes or people the PC did "
                "not see. ")


def _msgs(material: str, max_chars: int, pc_only: bool, has_cut: bool) -> list:
    sys_txt = RECAP_SYS.format(max_chars=max_chars,
                               pc_note=(PC_ONLY_NOTE if pc_only else (PC_NOTE if has_cut else "")))
    user = "[TURN RECORDS]\n" + (material or "(nothing the PC witnessed in this block)") + \
           ("\n\nWrite the recap JSON only." if not pc_only or material else "\n\nReturn JSON {\"recap\": \"\"}.")
    return [{"role": "system", "content": sys_txt}, {"role": "user", "content": user}]


MERGE_SYS = (
    "[SYSTEM] Merge these older story recaps into ONE compact long-term memory in Thai (at most {max_chars} "
    "characters). Keep names, promises, objects, relationship changes and unresolved threads; drop repetition; "
    "do not invent. Write plain sentences separated by ' · '. [OUT] JSON only: {{\"recap\": \"<text>\"}}"
)


def _merge_msgs(past: str, blocks: list, max_chars: int) -> list:
    rows = []
    if past:
        rows.append("[MEMORY SO FAR] " + past)
    for b in blocks:
        rows.append(f"[T{b.get('from')}–T{b.get('to')}] {b.get('text') or ''}")
    return [{"role": "system", "content": MERGE_SYS.format(max_chars=max_chars)},
            {"role": "user", "content": "\n".join(rows) + "\n\nWrite the merged memory JSON only."}]


def _call(host, msgs) -> str:
    try:
        return str(host.recap_call(msgs) or "").strip()
    except Exception:
        return ""


def ensure(host, db, turns=None) -> dict:
    """Called after a logged turn (V2Host.after_turn). Generates at most ONE missing complete block — the newest
    one — so an old save that turns this on never fires a burst of calls; the spine still covers its older turns."""
    st = load(db)
    if host is None or not hasattr(host, "recap_call"):
        return st
    tb = table()
    every = max(1, int(tb["every"]))
    chs = chunks(turns, every)
    if not chs:
        return st
    done = {tuple(int(x) for x in b.get("turn_ids") or []) for b in st["blocks"]}
    grp = chs[-1]
    ids = _ids(grp)
    if ids in done:
        return st
    try:
        from .scene import Save
        asave = Save(db)
    except Exception:
        asave = None
    mat, has_cut = _material(db, grp, asave, pc_only=False)
    text = _cap(_call(host, _msgs(mat, int(tb["max_chars"]), pc_only=False, has_cut=has_cut)), int(tb["max_chars"]))
    if not text:
        return st
    block = {"turn_ids": list(ids), "from": ids[0], "to": ids[-1], "text": text}
    if has_cut:
        pc_mat, _ = _material(db, grp, asave, pc_only=True)
        block["pc_text"] = _cap(_call(host, _msgs(pc_mat, int(tb["max_chars"]), pc_only=True, has_cut=True)),
                                int(tb["max_chars"]))
    st["blocks"].append(block)
    keep = max(1, int(tb["keep_blocks"]))
    if len(st["blocks"]) > keep:
        old = st["blocks"][:len(st["blocks"]) - keep]
        merged = _cap(_call(host, _merge_msgs(st.get("past") or "", old, int(tb["past_chars"]))),
                      int(tb["past_chars"]))
        if merged:
            st["past"] = merged
        st["blocks"] = [b for b in st["blocks"] if b not in old]
    save(db, st)
    return st


def for_prompt(db, who: str) -> str:
    """The recap block for a prompt. Auditor: every block ('text'). Narrator: only what the PC witnessed
    ('pc_text' when the block has one — an empty pc_text means the whole block was away from the PC → skipped)."""
    st = load(db)
    bits = []
    if st["past"]:
        bits.append(f"[ความจำระยะยาว] {st['past']}")
    for b in st["blocks"]:
        if who == "narrator":
            t = b.get("pc_text") if "pc_text" in b else b.get("text")
        else:
            t = b.get("text")
        if t:
            bits.append(f"[T{b.get('from')}–T{b.get('to')}] {t}")
    if not bits:
        return ""
    return ("[สรุปเรื่องที่ผ่านมา] (ความจำย่อของเทิร์นก่อน ๆ — ข้อเท็จจริง anchors; ถ้าต้องการรายละเอียดให้ขอ recall)\n"
            + "\n".join(bits))
