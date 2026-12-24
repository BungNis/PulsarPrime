"""Routes: PC card, opening, cover, keys, model switch

Moved verbatim out of web/app.py (docs/plans/SPLIT-1221), which re-imports every name in place, so callers and tests are
unchanged. Names owned elsewhere — or replaced by tests — are read as `H.<name>` (web/engine/_host.py)."""
from flask import jsonify
from flask import request
from flask import send_from_directory
from pathlib import Path
import json
import re
from web.engine.clock import SLOT_EMPTY
from web.engine.storage import _swallow
from web.engine.storage import save_stream
from web.engine.storage import save_text
from web.engine._host import H

# ── moved code ──
def _when_card(db: Path, index: dict, cfg: dict, author: bool) -> dict:
    """เวลา/วันที่ของโลก สำหรับหัวลิ้นชักสถานะ (2026-08-23-whenbar).

    ขี่ /api/npcs ก้อนเดียวกับการ์ดตัวละคร ด้วยเหตุผลเดียวกับที่ _pc_card ขี่: มันคือ **แผงเดียว
    ที่อธิบายฉากเดียว**. ถ้าแยกเป็นคำขอที่สอง วันหนึ่งสองครึ่งจะตอบคนละเทิร์นกัน แล้วอาการจะเป็น
    "นาฬิกาบนจอไม่ตรง" ทั้งที่นาฬิกาถูก — ซึ่งตรงข้ามกับสิ่งที่เจ้านายขอ ("ต้องแม่นยำฉันจะได้จับได้").

    🔑 วันที่ผูกกับโหมด author/player ที่ลิ้นชักนี้มีอยู่แล้ว ไม่ใช่สวิตช์ใหม่ (กฎ ①):
      author — เห็นวันที่จริงเสมอ แม้สวิตช์ปฏิทินปิด. ปฏิทินที่ "ปิด" ไม่ได้แปลว่าไม่มีวันที่ มัน
               แปลว่า*ผู้เล่าพูดไม่ได้* (cal_gate) — และไม้บรรทัดที่เครื่องเดินอยู่ข้างในคือสิ่ง
               เดียวที่เครื่องมือของผู้เขียนมีไว้เพื่อดู
      player — ได้วันที่ก็ต่อเมื่อผู้เล่าพูดได้ ⇒ จอไม่รั่วสิ่งที่เรื่องยังไม่เคยบอก. `date` หายไป
               ทั้งคีย์ ไม่ใช่ส่ง "-" มาให้จอตีความ — ท่าเดียวกับ needs ที่เงียบด้วยการไม่ส่งคีย์
    """
    geo  = H.load_json(db / "World" / "01_Geography.json")
    hist = str((H.load_json(db / "World" / "05_History.json") or {}).get("world_name") or "")
    p    = H.world_when(geo, index, cfg, hist)
    card = {"time": p["time"], "day": p["day"], "mode": p["mode"]}
    date = p["date_full"] if author else ("" if p["date"] == SLOT_EMPTY else p["date"])
    if date:
        card["date"] = date
    return card

def _pc_card(db: Path) -> dict:
    """The player's own character, for the top of the cast drawer.

    Rides on /api/npcs rather than getting its own endpoint so the drawer stays ONE request per
    repaint — it is one panel showing one scene, and a second round-trip would let the two halves
    disagree about which turn they are describing.

    No player/author split here: this is the reader's own body. They know how aroused their
    character is and what they are wearing — the two-view rule exists to protect what OTHER
    characters have not shown, and nobody hides from themselves.

    Two tiers since 2026-07-31. Dress, posture, where a garment was left, and how flustered the PC
    is all ride in every campaign — appearance_cues() has always fed the same facts to the Narrator
    unswitched, so hiding them from the drawer only ever made the panel disagree with the prose, and
    the composure meter now runs unswitched too. What stays behind the switch is the two permanent
    tracks."""
    phys = H.load_json(db / "PC" / "01_Physical.json") or {}
    ment = H.load_json(db / "PC" / "02_Mental.json") or {}
    if not phys and not ment:
        return {}
    card = {
        "name":    (ment.get("profile", {}) or {}).get("name", ""),
        "hp":      phys.get("hp", 100),
        "stamina": phys.get("stamina", 100),
        "mental":  ment.get("mental_state", 100),
        "posture": phys.get("posture", ""),
        # _fx_str writes the literal "none" for the MOST tracker bar, where every field must be
        # present. A panel shows nothing instead of announcing nothing.
        "fx":      "" if H._fx_str(phys) in ("", "none") else H._fx_str(phys),
        "dress":   H.dress_state_of(phys),            # derived every read, never stored
        "outfit":  phys.get("outfit") or {},
    }
    # Where clothes were left and who the body is currently in contact with: the two things
    # SillyTavern-Tracker found LLMs lose first, which is why they are tracked at all.
    if phys.get("removed_at"):    card["removed_at"]    = phys.get("removed_at")
    if phys.get("position_with"): card["position_with"] = list(phys.get("position_with") or [])
    if phys.get("grooming"):      card["grooming"]      = phys.get("grooming")
    # P4 ลงเครื่องไปตั้งแต่ 2026-08-22 แต่ไม่เคยขึ้นจอเลย — เจ้านายเจอเอง: *"ค่าสเตตัสใหม่ยังไม่ขึ้น
    # ในจอ"*. ที่ตันคือตรงนี้: มิเตอร์ทั้งสี่ + ความเจ็บ + อารมณ์ เดินอยู่จริงและถูกส่งให้ผู้เล่าทุก
    # เทิร์นใน [P:] แต่ไม่เคยถูกใส่ลงการ์ด ⇒ ผู้เล่นเป็นคนเดียวในห้องที่ไม่รู้ว่าตัวเองหิว.
    #
    # 🔑 ส่งเป็น CODE ไม่ใช่คำไทย. จอมีสองภาษาและ i18n เป็นบ้านของคำอยู่แล้ว — รูปเดียวกับ dress_/
    #    slot_ ที่การ์ดใช้มาตลอด. needs_i18n_test ผูกคำไทยใน th.js ไว้กับคอลัมน์ไทยของ NEED_BANDS/
    #    VITAL_BANDS ทีละตัว จึงไม่มีทางที่สองที่จะพูดคนละคำโดยไม่มีใครรู้.
    #
    # 🔑 เงียบตอนปกติ. need_label() คืน "" ทั้งแถบปกติ ⇒ เทิร์นธรรมดาไม่มีคีย์ไหนถูกส่งเลย และการ์ด
    #    ไม่มีแถวล่าง. กฎเดียวกับที่ทำให้ลู่นี้จ่ายไหวฝั่งพรอมต์ — คำที่โผล่มาแปลว่ามีอะไรเกิดขึ้นจริง.
    # 📌 กลับคำ 2026-09-04-drawer. เดิมแถวนี้ *เงียบทั้งแถว* ตอนค่าปกติ (`need_label` คืน "" แล้ว
    #    dict ถูกกรองจนว่าง ⇒ ไม่ส่งคีย์เลย) — เจ้านายเจอเองว่า "ค่าสถานะไม่ขึ้นที่แทบขวา" แล้วสั่งว่า
    #    **"โชว์เสมอ แต่ยุบเป็นแถวเดียว"** · ของจริงตอนที่ถาม: อิ่ม 100 · ชุ่มคอ 97 · ปวดฉี่ 31
    #    ทั้งสามอยู่ในแถบปกติ ⇒ ผู้เล่นเป็นคนเดียวในห้องที่ไม่รู้ว่าตัวเองใกล้จะหิวหรือยัง
    #
    # 🔑 **ความเงียบยังอยู่ครบ — แต่ย้ายฝั่ง** `need_label()` ไม่ถูกแตะสักบรรทัด และแถบ `[P:]` ที่
    #    ผู้เล่าได้รับก็ยังเงียบตอนปกติเหมือนเดิม (นั่นคือสิ่งที่ทำให้ลู่นี้จ่ายไหวฝั่งพรอมต์)
    #    ที่เปลี่ยนคือ *จอ* ซึ่งไม่ได้จ่ายค่าโทเคนกับใคร ⇒ ราคาของการโชว์เสมอคือศูนย์
    #
    # 🔑 ส่ง **เลข + code** ไม่ใช่คำไทย (กฎเดิมของลู่นี้: จอมีสองภาษา i18n เป็นบ้านของคำ)
    #    `w` ว่าง = อยู่ในแถบปกติ ⇒ จอวาดเลขจาง ๆ · `w` มีคำ = มีอะไรเกิดขึ้นจริง ⇒ จอเน้น
    #    ทั้งสองอย่างมาด้วยกันเสมอ เพราะ "จับอยู่แต่ไม่ขยับ" กับ "กำลังเกิด" ต้องแยกออกจากกันได้
    #    (บทเรียน statuspanel: การซ่อนค่า 0 ฆ่าทั้งชั้นได้ ถ้าค่าทั้งชั้นเริ่มที่ปกติ)
    def _need_cell(meter, value):
        try:    _n = max(0, min(100, int(value)))
        except (TypeError, ValueError): _n = 0
        return {"n": _n, "w": H.need_label(meter, value)}
    card["needs"] = {tag: _need_cell(meter, phys.get(meter, H.NEED_INIT[meter]))
                     for meter, tag in H.NEED_PANEL_TAGS}
    # ความเจ็บคำนวณสดจากบาดแผล+เลือดที่หายไป ไม่ใช่ฟิลด์ในเซฟ (ดู pain_now) — การ์ดจึงอ่านผ่าน
    # ฟังก์ชันเดียวกับที่พรอมต์อ่าน แทนที่จะหยิบเลขคู่ขนานมาจากดิสก์
    # ⚠️ ความเจ็บ *ยังเงียบตอนไม่เจ็บ* ต่างจากสามตัวข้างบน และตั้งใจให้ต่าง: มันไม่ใช่มิเตอร์ที่
    #    เดินอยู่ตลอด แต่เป็นผลรวมของบาดแผลที่ *มีหรือไม่มี* — "เจ็บ 0" ไม่ใช่ข่าว มันคือค่าตั้งต้น
    #    ของทุกคนที่ไม่ได้บาดเจ็บ · ตรงข้ามกับความหิวที่เดินลงเรื่อย ๆ และเลขของมันคือคำเตือนล่วงหน้า
    _pain_n = H.pain_now(phys)
    _pain_w = H.need_label("pain", _pain_n)
    if _pain_w:
        card["pain"] = {"n": int(_pain_n), "w": _pain_w}
    # อารมณ์เป็นวลีไทยสั้น ๆ ที่โมเดลเขียน ไม่ใช่ code ⇒ ส่งข้อความตรง ๆ ให้จอเรนเดอร์ตามที่เขียนมา
    _mood = str(ment.get("mood") or "").strip()
    if _mood:
        card["mood"] = _mood
    _it = H.load_json(H.intimate_path(db)) or {}
    card["arousal"] = int(_it.get("arousal", 0) or 0)
    if H.mature_on(H.effective_cfg(H.load_cfg(), db)):
        card["mature"]  = True
        # `trauma` and the `deviancy` track are deliberately NOT reported since 2026-08-08
        # (pcslim) — the values may still sit in old saves, and a panel that shows a number
        # nothing acts on is the panel lying about what the engine is doing.
        card["exp"] = {k: int(_it.get("exp_" + k, 0) or 0) for k in ("intimacy", "exposure")}
        # เสียงประจำตัว (voxlane 2026-09-03). ส่งมาเพื่อให้ปุ่มบนจอ *ติดถูกดวง* — ไม่ใช่เพื่อรายงาน
        # 🔑 บทเรียน voxtimbre: แถวตัวเลือกที่ไม่มีอะไรติดเลย ผู้ใช้อ่านได้ว่า "ยังโหลดไม่เสร็จ"
        #    พอ ๆ กับ "ยังไม่ได้เลือก" ⇒ ค่าปัจจุบันต้องเดินทางมากับการวาดครั้งแรกเสมอ
        _ptb, _pmel = H.pc_voice_timbre(ment)
        card["voice"] = {"timbre": _ptb, "melodic": _pmel}
    return card

@H.app.route("/api/campaigns/maincharacter-setting")
def api_maincharacter_setting():
    """The Edit → Manual → Main Character hand-authored draft for the PLAYER-CHARACTER — stored IN the
    campaign folder (PP_Page/maincharacter_setting.md), same pattern as the World / Character drafts.
    Kept separate from the engine's structured PC slot; it only becomes canon when the author sends it
    through the Main Character-mode Auditor (which writes the PC only, never the NPC cast)."""
    db = H.get_db(H.load_cfg())
    f  = H._pp_page_dir(db) / "maincharacter_setting.md"
    try:    text = f.read_text(encoding="utf-8") if f.exists() else ""
    except Exception: text = ""
    return jsonify({"text": text})

@H.app.route("/api/campaigns/maincharacter-setting", methods=["POST"])
@H.author_endpoint("draft.maincharacter")
def api_maincharacter_setting_save():
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    save_text(H._pp_page_dir(db) / "maincharacter_setting.md", b.get("text", "") or "")
    return jsonify({"ok": True})

@H.app.route("/api/campaigns/opening-setting")
def api_opening_setting():
    """The Edit → Manual → Opening hand-authored 'Opening Setting' draft — the story's starting
    scene/premise — stored IN the campaign folder (PP_Page/opening_setting.md). The Play tab reads it:
    the story can't begin until this exists (alongside a world + player-character), and pressing ▶ sends
    THIS text as the opening turn (no separate 'type your opening' prompt anymore)."""
    db = H.get_db(H.load_cfg())
    f  = H._pp_page_dir(db) / "opening_setting.md"
    try:    text = f.read_text(encoding="utf-8") if f.exists() else ""
    except Exception: text = ""
    return jsonify({"text": text})

@H.app.route("/api/campaigns/opening-setting", methods=["POST"])
@H.author_endpoint("draft.opening")
def api_opening_setting_save():
    b  = request.get_json(force=True, silent=True) or {}
    db = H.get_db(H.load_cfg())
    save_text(H._pp_page_dir(db) / "opening_setting.md", b.get("text", "") or "")
    return jsonify({"ok": True})

def _dominant_lang(text: str) -> str:
    """Decide which language an AI summary/opening should be written in, judged from the CONTENT
    the model is given — not the English scaffolding around it. Strips bracketed section labels
    ([WORLD CANON]), JSON field keys ("name":) and ASCII "Label:" prefixes so only real content
    values are weighed, then compares Thai vs Latin letters. Returns 'Thai', 'English', or '' when
    the script is neither/undecidable (caller falls back to a generic 'same language' directive)."""
    t = re.sub(r"\[[^\]]*\]", " ", text or "")               # [SECTION LABELS]
    t = re.sub(r'"[^"]*"\s*:', " ", t)                        # JSON  "key":
    t = re.sub(r"(?m)^[ \t]*[A-Za-z_][\w ]*:", " ", t)        # ascii  Label:
    thai  = sum(1 for c in t if "฀" <= c <= "๿")
    latin = sum(1 for c in t if "a" <= c.lower() <= "z")
    if thai and thai >= latin:                                # Thai present and not outweighed by Latin
        return "Thai"
    if latin:
        return "English"
    return ""

def _lang_directive(text: str, pinned: str = "") -> str:
    """One firm sentence pinning the output language, telling the model to ignore the English
    structural labels/keys and never mix languages.

    `pinned` is the author's chosen narration language and WINS when set: a campaign can perfectly
    well carry an English worldbook and a Thai story, and `Spider Man But-` is exactly that shape —
    14,403 English canon characters against a Thai narration, which is how the backstage lanes ended
    up aimed at a language nobody was reading. Falls back to the CONTENT's own language
    (see _dominant_lang) for campaigns that never pinned one."""
    lang  = pinned or _dominant_lang(text)
    named = lang if lang else "the same language as the CONTENT below"
    return ("Write your ENTIRE response in " + named + ". Do NOT mix languages or switch language "
            "partway through. The bracketed section labels and any JSON field keys are just "
            "structural scaffolding — ignore their language and match the language of the CONTENT "
            "you are given, not the labels.")

@H.app.route("/api/campaigns/opening-generate", methods=["POST"])
@H.author_endpoint("draft.opening_generate")
def api_opening_generate():
    """AI-assist for the Opening Setting: draft a starting scene grounded on the campaign's REAL canon
    (worldbook + player-character + supporting cast). body: {hint, auto}. When a hint is given, follow that
    direction; when auto (or no hint), craft a fitting opening freely. Returns {text}; the client drops it
    into the Opening box (which autosaves). Invents no lore beyond the canon."""
    b    = request.get_json(force=True, silent=True) or {}
    hint = (b.get("hint") or "").strip()
    auto = bool(b.get("auto")) or not hint
    cfg  = H.load_cfg(); db = H.get_db(cfg)
    pri, sec = H.get_model_info(cfg)
    m = pri if (pri.get("api_key") and not str(pri.get("api_key")).startswith("YOUR_")) else sec
    if not m.get("url") or not m.get("api_key") or str(m.get("api_key", "")).startswith("YOUR_"):
        return jsonify({"ok": False, "error": "ยังไม่ได้ตั้งค่าโมเดล/คีย์ในหน้า Settings"}), 400

    world = (H.world_build_context(db) or "").strip()
    pc    = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
    cast  = H.char_build_context(db)
    if not world and not (pc.get("name") or pc.get("description")):
        return jsonify({"ok": False, "error": "ยังไม่มีข้อมูลโลก/ตัวละครให้อ้างอิง — สร้างในโหมด World / Character ก่อน"}), 400

    parts = []
    if world: parts.append("[WORLD CANON]\n" + world)
    if pc.get("name") or pc.get("description"):
        parts.append("[PLAYER CHARACTER]\n" + f"ชื่อ: {pc.get('name','')}\n{pc.get('description','')}".strip())
    if cast: parts.append("[SUPPORTING CAST]\n" + json.dumps(cast, ensure_ascii=False, indent=2))
    data = "\n\n".join(parts)

    instr = ("You are drafting the OPENING SCENE that begins an interactive roleplay story. Write a vivid, "
             "concrete opening premise (a short paragraph or two) that sets the scene: where the player-character "
             "is and the immediate situation, ending on a charged, open moment. Ground it "
             "strictly in the canon below — use its places, characters, and rules; invent no new lore. "
             "The closing tension must COME FROM the canon or the author's direction — an NPC's loaded line, a "
             "stake or pressure the canon already establishes, or a choice the situation implies. If neither "
             "supplies a concrete threat or plot thread, close on situational or atmospheric tension instead (a "
             "journey about to begin, a quiet unease, a loaded moment between characters) — NEVER invent a new "
             "plot object or hook the canon does not contain (a mysterious cargo/package, a secret station or "
             "mission, an unexplained signal, a hidden enemy, a prophecy): whatever this opening asserts becomes "
             "established fact that the whole story engine will treat as canon and build on. "
             "CRITICAL: do NOT end by asking or inviting the player to act — no closing question and no meta-prompt, "
             "in ANY language or phrasing (e.g. 'What will you do?', 'เจ้าจะทำสิ่งใดต่อไป?', 'คุณจะเริ่มจากตรงไหน?'). "
             "Let the scene stop on its own concrete tension and hand control back silently; never act or decide for "
             "the player. " + _lang_directive(data))
    _pcname = (pc.get("name") or "").strip()
    instr += (" POV: write the narration in THIRD PERSON with a detached camera — refer to the player-character"
              + (f" by name ('{_pcname}')" if _pcname else " by name") + " or by title, and NEVER use a "
              "second-person pronoun for the player-character in narration ('คุณ'/'เธอ'/'you'/'your'); write the "
              "PC's name or title instead. Second person may appear ONLY inside an NPC's spoken dialogue within \"...\".")
    instr += ("\nFollow the author's requested direction for the opening: " + hint) if (hint and not auto) \
             else ("\nNo specific direction was given — craft an opening that best fits this world and character."
                   if not hint else "\nThe author's requested direction (weave it in): " + hint)

    payload = {"model": m.get("model", ""), "temperature": 0.85, "stream": True,
               "messages": [{"role": "system", "content": instr},
                            {"role": "user", "content": data}]}
    headers = {"Authorization": f"Bearer {m['api_key']}"}
    text = "".join(H._chat_stream(m.get("url", ""), payload, headers, timeout=90, tag="pp_opening_gen")).strip()
    if not text or text.startswith("[Error:"):
        return jsonify({"ok": False, "error": "สร้างจุดเปิดไม่สำเร็จ (โมเดลไม่ตอบ)"}), 502
    return jsonify({"ok": True, "text": text})

@H.app.route("/api/campaigns/summarize", methods=["POST"])
@H.author_endpoint("draft.summarize")
def api_campaign_summarize():
    """Ask the model to distill the campaign's EXISTING canon (worldbook for world, cast roster for
    character) into a readable blurb, then save it to the launcher card. Grounded on real data only."""
    b = request.get_json(force=True, silent=True) or {}
    field = b.get("field")
    if field not in ("world", "character"):
        return jsonify({"ok": False, "error": "bad field"}), 400
    cfg = H.load_cfg(); db = H.get_db(cfg)
    pri, sec = H.get_model_info(cfg)
    m = pri if (pri.get("api_key") and not str(pri.get("api_key")).startswith("YOUR_")) else sec
    if not m.get("url") or not m.get("api_key") or str(m.get("api_key", "")).startswith("YOUR_"):
        return jsonify({"ok": False, "error": "ยังไม่ได้ตั้งค่าโมเดล/คีย์ในหน้า Settings"}), 400

    if field == "world":
        data = H.world_build_context(db)
        if not (data or "").strip():
            return jsonify({"ok": False, "error": "ยังไม่มีข้อมูลโลกให้สรุป — สร้างผ่านโหมด World ก่อน"}), 400
        instr = ("Summarize THIS story world from the canon below into one flowing, easy-to-read blurb "
                 "(a few short paragraphs). Cover the setting, key places, history, and important rules. "
                 "Use ONLY the facts given — invent nothing. " + _lang_directive(data))
    else:
        # The player's own character (PC) IS the "Main Character" this card is about — it lives in
        # PC/02_Mental.profile (author-built), separate from the NPC roster. Lead with it so the
        # summary is about the protagonist (and follows ITS language), then add any supporting cast.
        pc   = (H.load_json(db / "PC" / "02_Mental.json").get("profile") or {})
        cast = H.char_build_context(db)
        if not (pc.get("name") or pc.get("description")) and not cast:
            return jsonify({"ok": False, "error": "ยังไม่มีตัวละครให้สรุป — สร้างผ่านโหมด Character ก่อน"}), 400
        parts = []
        if pc.get("name") or pc.get("description"):
            parts.append("ตัวละครหลัก (ผู้เล่นสวมบทบาท):\n"
                         + f"ชื่อ: {pc.get('name','')}\n{pc.get('description','')}".strip())
        if cast:
            parts.append("ตัวละครสมทบ / NPC:\n" + json.dumps(cast, ensure_ascii=False, indent=2))
        data  = "\n\n".join(parts)
        instr = ("Summarize the main character (and any supporting cast) from the data below into one "
                 "readable blurb (a few short paragraphs). Lead with the protagonist; give each notable "
                 "figure their role and defining traits. Use ONLY the facts given — invent nothing. "
                 + _lang_directive(data))

    payload = {"model": m.get("model", ""), "temperature": 0.4, "stream": True,
               "messages": [{"role": "system", "content": instr},
                            {"role": "user", "content": data}]}
    headers = {"Authorization": f"Bearer {m['api_key']}"}
    text = "".join(H._chat_stream(m.get("url", ""), payload, headers, timeout=90, tag=f"pp_summary_{field}")).strip()
    if not text or text.startswith("[Error:"):
        return jsonify({"ok": False, "error": "สรุปไม่สำเร็จ (โมเดลไม่ตอบ)"}), 502
    save_text(H._pp_page_dir(db) / f"{field}.txt", text)
    return jsonify({"ok": True, "text": text})

@H.app.route("/api/campaigns/cover")
def api_campaign_cover():
    """Serve a campaign's cover image (404 if none). ?name=<campaign> targets a specific campaign
    (used by the menu grid, one image per card); omit it to serve the active campaign's cover."""
    who = (request.args.get("name") or "").strip()
    if who and ("/" in who or "\\" in who or ".." in who):   # no path traversal into other folders
        return ("", 404)
    base = (H.campaigns_root() / who) if who else H.get_db(H.load_cfg())
    fname = H._pp_cover_name(base)
    if not fname:
        return ("", 404)
    return send_from_directory(str(base / "PP_Page"), fname)

@H.app.route("/api/campaigns/cover", methods=["POST"])
def api_campaign_cover_save():
    """Upload/replace the active campaign's cover image (multipart 'file'). ≤5MB, common image types."""
    db = H.get_db(H.load_cfg())
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"ok": False, "error": "no file"}), 400
    ext = (file.filename.rsplit(".", 1)[-1] if "." in file.filename else "png").lower()
    if ext == "jpe": ext = "jpg"
    if ext not in H.PP_PAGE_COVER_EXTS:
        return jsonify({"ok": False, "error": "ชนิดไฟล์ไม่รองรับ (png/jpg/webp/gif)"}), 400
    d = H._pp_page_dir(db)
    for e in H.PP_PAGE_COVER_EXTS:                      # one cover per campaign — drop any previous
        p = d / f"cover.{e}"
        if p.exists():
            try: p.unlink()
            except Exception as ex: _swallow("pp.cover_unlink", ex)
    save_stream(d / f"cover.{ext}", file.stream)   # atomic: file.save() truncates in place
    return jsonify({"ok": True})

# ─── Key Vault ───────────────────────────────────────────────────────────────

def keys_dir(slot: str = "") -> Path:
    sub = slot if slot in ("primary", "secondary") else ""
    p   = H.BASE / "Config" / "Keys" / sub if sub else H.BASE / "Config" / "Keys"
    p.mkdir(parents=True, exist_ok=True)
    return p

def _safe_name(name: str) -> str:
    return "".join(c for c in name if c.isalnum() or c in " _-").strip().replace(" ", "_")

@H.app.route("/api/keys")
def api_keys_list():
    slot = request.args.get("slot", "")
    keys = []
    for f in sorted(keys_dir(slot).glob("*.json")):
        try:
            d = H.load_json(f)
            if d.get("name"):
                keys.append(d)
        except Exception as _e:
            _swallow("keys.load", _e)
    return jsonify({"keys": keys})

@H.app.route("/api/keys/save", methods=["POST"])
def api_keys_save():
    d    = request.get_json(force=True)
    name = d.get("name","").strip()
    slot = d.get("slot","").strip()
    if not name:
        return jsonify({"ok":False,"error":"Name required"}), 400
    path = keys_dir(slot) / f"{_safe_name(name)}.json"
    H.save_json(path, {
        "name":     name,
        "slot":     slot,
        "provider": d.get("provider",""),
        "url":      d.get("url",""),
        "api_key":  d.get("api_key",""),
        "model":    d.get("model",""),
    })
    return jsonify({"ok":True})

@H.app.route("/api/keys/delete", methods=["POST"])
def api_keys_delete():
    d    = request.get_json(force=True)
    name = d.get("name","").strip()
    slot = d.get("slot","").strip()
    for f in keys_dir(slot).glob("*.json"):
        if H.load_json(f).get("name") == name:
            f.unlink()
            return jsonify({"ok":True})
    return jsonify({"ok":False,"error":"Not found"}), 404

@H.app.route("/api/keys/rename", methods=["POST"])
def api_keys_rename():
    d        = request.get_json(force=True)
    old_name = d.get("old","").strip()
    new_name = d.get("new","").strip()
    slot     = d.get("slot","").strip()
    if not old_name or not new_name:
        return jsonify({"ok":False,"error":"Names required"}), 400
    kdir = keys_dir(slot)
    for f in kdir.glob("*.json"):
        data = H.load_json(f)
        if data.get("name") == old_name:
            data["name"] = new_name
            f.unlink()
            H.save_json(kdir / f"{_safe_name(new_name)}.json", data)
            return jsonify({"ok":True})
    return jsonify({"ok":False,"error":"Not found"}), 404

@H.app.route("/api/switch-model", methods=["POST"])
def api_switch_model():
    """Swap the PRIMARY (Narrator) model mid-play from a saved key, without disturbing the
    rest of the config. The in-chat model chip on the Play screen posts here; the change lands
    in Settings.json and the very next /api/send turn picks it up (load_cfg runs per turn).
    Secondary (Auditor) is left untouched by design — only the storyteller model is switched."""
    d    = request.get_json(force=True, silent=True) or {}
    name = (d.get("name") or "").strip()
    if not name:
        return jsonify({"ok":False,"error":"Name required"}), 400
    key = None
    for f in keys_dir("primary").glob("*.json"):
        kd = H.load_json(f)
        if kd.get("name") == name:
            key = kd; break
    if not key:
        return jsonify({"ok":False,"error":"Saved key not found"}), 404
    url = (key.get("url") or "").strip()
    if not url:      # detect_provider needs a URL; a legacy key saved without one can't be switched to
        return jsonify({"ok":False,"error":"Saved key has no endpoint URL — re-save it in Settings"}), 400
    cfg  = H.load_cfg()                                   # patch only primary; every other key is preserved
    prim = dict(cfg.get("primary", {}))
    prim["url"]     = url
    prim["api_key"] = key.get("api_key", "")
    prim["model"]   = key.get("model", "")
    cfg["primary"]  = prim
    H.save_cfg(cfg)
    return jsonify({"ok":True, "name": name, "model": prim["model"]})
