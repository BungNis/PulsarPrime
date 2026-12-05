"""v2 · Wingman — one round of the conversation (8A contract §7 · plan 8A.2).

    author message → (router picks skills | the author typed /skill) → each skill: one call (+1 retry on a bad
    shape) → proposal → to_writes → change cards (pending, never written here) → answer → done

`run(...)` is a generator of SSE-shaped events (§7.1). The model is injectable: `llm(system, user_obj, *, deep, tag)
-> dict | None` — tests pass a fake, the default is `real_llm` (the same secondary model the v1 Wingman harvest uses).
A dict may carry the reserved key "_think" (the model's reasoning text): it is popped before the shape check and
streamed as a `think` event when deep=True.

Nothing here writes the author's files: cards go to `_Durable/wingman/pending.json` (cards.add) and the round to the
room's chat log. `author_write` happens only when the author confirms (apply.confirm, via the route).
"""
import json, time, uuid
from datetime import datetime
from pathlib import Path

from . import chatlog

ROOT = Path(__file__).resolve().parents[3]
PROMPTS = ROOT / "Prompts" / "v2" / "Wingman"
ROOMS = ("world", "pc", "npc", "plot")
MAX_SKILLS = 8                       # one round never fans out past this, whatever the router says (/อ่านโลก: the room's size)
# 8B-B5 · the order a round runs its skills in (a skill not listed runs after these, in the router's order)
RUN_ORDER = ("overview", "calendar", "map", "travel", "faction", "opening", "schedule", "economy", "items", "jobs", "law", "realm",
             "powers", "races",
             # 8D · a person is made (identity) before anything is said about them; a job before the routine that reads it
             # CLONE 10-17 · a copy first: every later skill of the same press reads it (run overlay) and its brief's changes win
             "clone", "identity", "looks", "background", "persona", "job",
             "relations",       # W6 · a parent made as a skeleton in this press can own the ship /ที่อยู่ makes
             "place",           # W6 · a person's own home/vehicle before the routine that names it as home
             "routine",
             "lore")

WORDS_SKILLS = ("opening", "schedule")   # V1IN A2 · skills that also read the author's own words from every build room

ROUTER_SCHEMA = {"type": "object", "required": ["skills"],
                 "properties": {"skills": {"type": "array", "items": {"type": "string"}, "maxItems": MAX_SKILLS},
                                "answer_hint": {"type": "string", "maxLength": 600}}}


# ── the skill record (registry is W1's — read every field the same way whatever its casing) ─────────────────────
def f(sk, name, default=None):
    for k in (name, name.lower()):
        if isinstance(sk, dict) and k in sk:
            return sk[k]
        if hasattr(sk, k):
            return getattr(sk, k)
    return default


def _txt(d, lang):
    if isinstance(d, dict):
        return d.get(lang) or d.get("th") or d.get("en") or ""
    return str(d or "")


def _hex8():
    return uuid.uuid4().hex[:8]


def kind_of(sk) -> str:
    """8B-B5 · write (default) · read (answers, no model, no cards) · draft (routes the room's draft)."""
    return f(sk, "KIND") or f(sk, "kind") or "write"


def room_skills(room: str) -> dict:
    from . import registry
    return dict((registry.load() or {}).get(room) or {})


# BOOK BK3 (10-22 · เจ้านาย: "ห้อง PC หรือ NPC ถ้าข้อมูลเกี่ยวข้องและต้องสร้างเช่น ไอเทม … ยิงคำสั่งสร้างหรือบันทึกข้อมูลนั้นไปยัง
# ห้องที่มีหน้าที่โดยตรง") · a room's offer may hold rows of ANOTHER room's skills, keyed "<room>:<id>"; each runs as its own
# room's skill (its checks, its files, its room on the card) — a room never writes another room's files itself.
# Never across: removing, cloning and importing stay in their own room (they rewrite whole cards from a brief).
DELEGATE_DENY = ("delete", "clone", "import_src")


def home_room(sk, room: str) -> str:
    """The room a skill belongs to — where it runs and whose change log holds its cards."""
    return f(sk, "ROOM") or room


def offer_skills(room: str, db=None) -> dict:
    """What an offer in `room` may hold: the room's own write skills (bare ids) + the other rooms' ("<room>:<id>")."""
    out = {sid: sk for sid, sk in room_skills(room).items() if kind_of(sk) == "write" and shown(db, sk)}
    for r in ROOMS:
        if r == room:
            continue
        for sid, sk in room_skills(r).items():
            if sid not in DELEGATE_DENY and kind_of(sk) == "write" and shown(db, sk):
                out[f"{r}:{sid}"] = sk
    return out


def shown(db, sk) -> bool:
    """8C · a MATURE_ONLY skill (/เพศ) exists on a save only while its mature mode is on — not on the menu, not offered."""
    if not f(sk, "mature_only"):
        return True
    if db is None:
        return False
    try:
        return bool(json.loads((Path(db) / "Meta.json").read_text(encoding="utf-8")).get("mature"))
    except Exception:
        return False


def skills_menu(room: str, lang: str = "th", db=None) -> list:
    """GET /skills — what the `/` menu lists (a MATURE_ONLY skill only on a save with mature mode on)."""
    rooms = [room] if room else list(ROOMS)
    out = []
    for r in rooms:
        for sid, sk in room_skills(r).items():
            if not shown(db, sk):
                continue
            out.append({"id": sid, "room": r, "name": _txt(f(sk, "NAME"), lang), "group": _txt(f(sk, "GROUP"), lang),
                        "desc": _txt(f(sk, "DESC"), lang), "gate": f(sk, "GATE"), "kind": kind_of(sk)})
    return out


# ── the model ────────────────────────────────────────────────────────────────────────────────────────────────
def _flip_on(v):
    """A profile's reasoning-OFF field value → the same field switched ON."""
    if isinstance(v, dict):
        v = dict(v)
        if v.get("type") == "disabled":
            v["type"] = "enabled"
        if v.get("enabled") is False:
            v["enabled"] = True
    return v


def reasoning_fields(model: str, deep: bool) -> dict:
    """The reasoning switch this call states out loud (DeepSeek v4 defaults reasoning ON — memory model_eval).
    deep=False → the profile's own OFF fields (`thinking:{type:disabled}` + `reasoning:{enabled:false}`), the
    same ones normalize_payload pins for every other call; deep=True → the same fields switched ON. Sent explicitly
    either way, so normalize_payload (which only fills an unset mode) never decides for us. A model with no profile
    gets no field (baseline — a provider that rejects an unknown key would fail the call)."""
    from web.engine import model_profiles as P
    if not P.reasoning_off(model):
        return {}
    off = P.payload_fields(model) or {}
    return {k: (_flip_on(v) if deep else v) for k, v in off.items()}


def build_payload(model: str, system: str, user_obj, *, deep: bool) -> dict:
    p = {"model": model, "temperature": 0.0,
         "messages": [{"role": "system", "content": system},
                      {"role": "user", "content": json.dumps(user_obj, ensure_ascii=False)}],
         "response_format": {"type": "json_object"}, "stream": False}
    p.update(reasoning_fields(model, deep))
    return p


def repair_early_close(text):
    """8F (real model, caught by the unparsed-reply log): /รูปพรรณ came back as {"face":"…"},"beard":{…},…} — the root object
    closed one field early and the reply went on. Drop exactly such a brace (depth back to 0 while ',' + more keys follow)
    and parse again → dict, or None. Any other broken JSON is left broken (no guessing at a repair)."""
    if not isinstance(text, str) or "{" not in text:
        return None
    s = text[text.index("{"):]
    out, depth, in_str, esc, dropped = [], 0, False, False, False
    for i, ch in enumerate(s):
        if in_str:
            out.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0 and s[i + 1:].lstrip().startswith(","):
                depth, dropped = 1, True
                continue
        out.append(ch)
    if not dropped:
        return None
    try:
        obj = json.loads("".join(out))
    except Exception:
        return None
    return obj if isinstance(obj, dict) else None


def real_llm(system: str, user_obj, *, deep: bool, tag: str):
    """One JSON call on the secondary model (the side /api/build/send's harvest uses). Returns the parsed dict
    (+ "_think" when the model sent its reasoning) or None. Never raises. Goes through the engine transport's
    session + payload hook (so max_tokens etc. still apply) but reads the whole message, because _chat_json throws
    reasoning_content away."""
    import web.app as A
    from web.engine import llm as L
    try:
        _, sec = A.get_model_info(A.load_cfg())
        if not sec.get("url") or not sec.get("api_key") or str(sec.get("api_key")).startswith("YOUR_"):
            return None
        payload = L._prepare(build_payload(sec.get("model", ""), system, user_obj, deep=deep))
        t0 = time.perf_counter()
        r = L._SESSION.post(sec["url"], json=payload, headers={"Authorization": f"Bearer {sec['api_key']}"},
                            timeout=240 if deep else 90)
        r.raise_for_status()
        body = r.json()
        msg = (body.get("choices") or [{}])[0].get("message") or {}
        obj = L._extract_json(msg.get("content"))
        if not isinstance(obj, dict):
            obj = repair_early_close(msg.get("content")) or obj
        usage = body.get("usage") or {}
        L._report_timing(tag=tag, model=payload.get("model"), attempt=1, secs=time.perf_counter() - t0,
                         ok=isinstance(obj, dict), deep=bool(deep), out_tokens=usage.get("completion_tokens"),
                         finish=(body.get("choices") or [{}])[0].get("finish_reason"),
                         reasoning_tokens=(usage.get("completion_tokens_details") or {}).get("reasoning_tokens"),
                         **({} if isinstance(obj, dict) else
                            # 8D (real model): /รูปพรรณ failed twice "no JSON object came back" and could not be
                            # reproduced — the reply was never kept. Now its start is.
                            {"error": f"unparsed reply: {str(msg.get('content'))[:300]!r}"}))
        if not isinstance(obj, dict):
            return None
        think = msg.get("reasoning_content") or msg.get("reasoning")
        if deep and isinstance(think, str) and think.strip():
            obj["_think"] = think
        return obj
    except Exception as e:
        try:
            from web.engine.storage import _swallow
            _swallow(f"wingman.{tag}", e)
            # K6: a skill that failed on the real model left no line at all — a timeout/HTTP error now says itself
            L._report_timing(tag=tag, model=sec.get("model") if isinstance(locals().get("sec"), dict) else None, attempt=1,
                             secs=time.perf_counter() - t0 if "t0" in locals() else None, ok=False, deep=bool(deep),
                             error=f"{type(e).__name__}: {str(e)[:200]}")
        except Exception:
            pass
        return None


def _schema_text(schema) -> str:
    return json.dumps(schema, ensure_ascii=False, separators=(",", ":"))


def _trim_top(schema, obj) -> list:
    """A top-level list longer than its schema's maxItems is cut to the cap (in place) → [(key, had, kept)].
    Found on the real model (10-09): a talk round built a world map of 87 places, the map skill (cap 40) was told so and
    still answered 87, the retry too — and the whole map was lost. Keeping the first ones (skills list big → small, so
    those are the top layers) and saying what was cut beats losing all of it; the rest is saved by a later press."""
    cut = []
    props = (schema or {}).get("properties") or {}
    for k, v in list(obj.items()) if isinstance(obj, dict) else []:
        cap = (props.get(k) or {}).get("maxItems")
        if isinstance(v, list) and isinstance(cap, int) and len(v) > cap:
            obj[k] = v[:cap]
            cut.append((k, len(v), cap))
    return cut


def _ask(llm, system, user, schema, *, deep, tag):
    """One call + ONE retry that tells the model what was wrong with its shape. → (obj|None, errors, thinks).
    A dict that comes back may carry "_cut": [(key, had, kept)] — top-level lists cut to their cap (_trim_top)."""
    from . import registry
    thinks, errs, obj = [], [], None
    for attempt in (1, 2):
        u = user if attempt == 1 else dict(user, fix={"errors": errs[:10], "your_reply": obj,
                                                       "do": "answer again, exactly the [SCHEMA] shape"})
        obj = llm(system, u, deep=deep, tag=tag if attempt == 1 else tag + ".retry")
        if isinstance(obj, dict) and "_think" in obj:
            obj = dict(obj)
            t = obj.pop("_think")
            if deep and isinstance(t, str) and t.strip():
                thinks.append(t)
        cut = _trim_top(schema, obj) if isinstance(obj, dict) else []
        errs = list(registry.schema_errors(schema, obj)) if isinstance(obj, dict) \
            else ["no JSON object came back" if obj is None else "the reply is not a JSON object"]
        if not errs:
            if cut:
                obj["_cut"] = cut
            return obj, [], thinks
    return None, errs, thinks


# ── one skill ────────────────────────────────────────────────────────────────────────────────────────────────
def invoke(db, sk, room, message, *, run, deep=False, lang="th", llm=None, job=None, who=None, source=None) -> dict:
    """Call one skill and turn its proposal into cards. Does NOT add them to pending (run / the job loop do).
    8D · `who` = the person an NPC-room skill works on (READS actor:@:… · ctx["who"]); None in that room = a new person.
    V1IN A1 · `source` = the exchange the brief came from (faith.rounds) — the skill reads the facts there, and every
    `by: author` it gives is checked against the author's words (faith.check_by).
    → {ok, ms, cards (all, noop included), note, conflicts, error, thinks, by}"""
    from . import registry, cards as C, faith as FA, guide as GD
    llm = llm or real_llm
    sid = f(sk, "ID")
    t0 = time.perf_counter()
    out = {"ok": False, "ms": 0, "cards": [], "note": "", "conflicts": [], "error": None, "thinks": []}
    try:
        if who is not None and not registry.who_ok(who):
            out["error"] = f"bad person id: {who!r}"
            return out
        if room == "npc" and who is None and sid != "identity" and \
                any(str(r).startswith("actor:@:") for r in f(sk, "READS") or []):
            out["error"] = "no_person: pick a person first (or make one with /identity)"
            return out
        reads = registry.gather(db, list(f(sk, "READS") or []), who=who, run=run)
        schema = f(sk, "SCHEMA") or {}
        system = (PROMPTS / f(sk, "PROMPT")).read_text(encoding="utf-8").strip() + "[SCHEMA]" + _schema_text(schema)
        user = {"message": message, "reads": reads, "lang": lang}
        if source:
            system += FA.RULE
            user["source"] = source
        if sid in WORDS_SKILLS:          # V1IN A2 · v1 built the opening and read the schedule with the author's raw words
            from . import chat as CH
            words = CH.author_words_text(CH.author_words(db, message), CH.AUTHOR_WORDS_HEAD)
            if words:
                user["author_words"] = words
        if room == "npc":
            user["who"] = who or "(new person)"
        if sid in GD.COND_SKILLS or sid in ("intim", "voice"):     # LOOPWING LW3 · its own page of the guide
            user["guide"] = GD.page(room, mature=(reads.get("meta") or {}).get("mature") is True, skill=sid)
        prep = f(sk, "prep")               # CLONE 10-17 · a skill whose input depends on the brief (the person it copies)
        if callable(prep):
            user.update(prep(Path(db), message, who, reads) or {})
        prop, errs, out["thinks"] = _ask(llm, system, user, schema, deep=deep, tag=f"wingman.{room}.{sid}")
        if prop is None:
            out["error"] = "schema: " + "; ".join(errs[:5])
            return out
        cut = prop.pop("_cut", None) or []
        fn = f(sk, "fn") or f(sk, "to_writes")
        writes = fn(prop, {"db": Path(db), "reads": reads, "lang": lang, "room": room, "message": message, "who": who, "run": run})
        # BOOK BK3 · a skill that met a thing another room owns and the world lacks says so ({room, skill, brief}) instead of
        # dropping it in silence — loop.run_row has that room's skill make it, then rewrite() builds these cards again
        out["need"] = [n for n in (prop.pop("_need", None) or []) if isinstance(n, dict) and n.get("room") and n.get("skill")]
        out["prop"] = prop
        out["by"] = FA.check_by(writes, *FA.sides(source, message))
        out["cards"] = list(C.build(db, writes, skill=sid, room=room, run=run, job=job) or [])
        out["note"] = str(prop.get("note") or "").strip()
        if cut:
            out["cut"] = [{"key": k, "had": h, "kept": n} for k, h, n in cut]
            out["note"] = (out["note"] + "\n\n" if out["note"] else "") + " · ".join(
                (f"ตัด {k} เหลือ {n} จาก {h} — ที่เหลือบันทึกรอบหน้าได้" if lang == "th" else
                 f"{k} cut to {n} of {h} — save the rest with another press") for k, h, n in cut)
        out["conflicts"] = [_conflict(c, sk, writes, lang) for c in (prop.get("conflicts") or []) if isinstance(c, dict)]
        out["ok"] = True
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    finally:
        out["ms"] = int((time.perf_counter() - t0) * 1000)
    return out


def rewrite(db, sk, room, prop, *, run, lang="th", message="", who=None, job=None) -> dict:
    """BOOK BK3 · the same proposal through to_writes again on fresh reads (no model): after another room's skill made
    what this one was missing. → the invoke() shape (ok · cards · need · note …)."""
    from . import registry, cards as C
    out = {"ok": False, "ms": 0, "cards": [], "note": str((prop or {}).get("note") or "").strip(), "conflicts": [],
           "error": None, "thinks": [], "need": [], "prop": prop}
    t0 = time.perf_counter()
    try:
        reads = registry.gather(db, list(f(sk, "READS") or []), who=who, run=run)
        p = dict(prop or {})
        fn = f(sk, "fn") or f(sk, "to_writes")
        writes = fn(p, {"db": Path(db), "reads": reads, "lang": lang, "room": room, "message": message, "who": who, "run": run})
        out["need"] = [n for n in (p.pop("_need", None) or []) if isinstance(n, dict) and n.get("room") and n.get("skill")]
        out["cards"] = list(C.build(db, writes, skill=f(sk, "ID"), room=room, run=run, job=job) or [])
        out["ok"] = True
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"
    finally:
        out["ms"] = int((time.perf_counter() - t0) * 1000)
    return out


def _conflict(c, sk, writes, lang):
    """The model's conflict (one language) → the §7.1 conflict object (both keys carry the author's language)."""
    field = str(c.get("field") or "")
    addr = next((w.get("address") for w in writes if isinstance(w, dict) and w.get("key") == field and w.get("address")),
                None) or {"th": f"{_txt(f(sk, 'NAME'), 'th')} › {field}", "en": f"{_txt(f(sk, 'NAME'), 'en')} › {field}"}
    both = lambda s: {"th": str(s or ""), "en": str(s or "")}
    return {"id": "k_" + _hex8(), "skill": f(sk, "ID"), "field": field, "problem": both(c.get("problem")),
            "address": addr,
            "options": [{"label": both(o.get("label")), "value": o.get("value")}
                        for o in (c.get("options") or []) if isinstance(o, dict)]}


# ── one round ────────────────────────────────────────────────────────────────────────────────────────────────
def _route(llm, room, message, skills, *, deep, lang, cap=MAX_SKILLS):
    """The router: which of this room's skills act on the message. → (ids|None on failure, hint, thinks)
    `cap` = how many it may name (/อ่านโลก: every write skill — a whole world draft touches more than 8: on the real model
    the router named exactly 8 and /จุดเริ่มเรื่อง was cut, so ▶ stayed red · 10-09)."""
    schema = json.loads(json.dumps(ROUTER_SCHEMA))
    schema["properties"]["skills"]["maxItems"] = cap
    system = (PROMPTS / "router.txt").read_text(encoding="utf-8").strip() + "[SCHEMA]" + _schema_text(schema)
    menu = [{"id": sid, "name": _txt(f(sk, "NAME"), "en"), "desc": _txt(f(sk, "DESC"), "en")}
            for sid, sk in skills.items() if kind_of(sk) != "draft"]
    obj, errs, thinks = _ask(llm, system, {"room": room, "message": message, "lang": lang, "skills": menu},
                             schema, deep=deep, tag=f"wingman.{room}.router")
    if obj is None:
        return None, "", thinks
    ids = []
    for s in obj.get("skills") or []:
        if s in skills and s not in ids:
            ids.append(s)
    return ids[:cap], str(obj.get("answer_hint") or "").strip(), thinks


def _fallback_answer(lang, n_cards, n_pending, n_conf, failed):
    if lang == "en":
        s = f"Proposed {n_cards} change(s), {n_pending} waiting for your OK." if n_cards else "Nothing to change."
        if n_conf:
            s += f" {n_conf} point(s) contradict each other — pick one below."
        if failed:
            s += f" {failed} skill(s) failed."
        return s
    s = f"เสนอการแก้ {n_cards} รายการ · รอยืนยัน {n_pending}" if n_cards else "ไม่มีอะไรต้องแก้"
    if n_conf:
        s += f" · มี {n_conf} จุดที่ขัดกันเอง เลือกด้านล่างได้เลย"
    if failed:
        s += f" · สกิลล้มเหลว {failed}"
    return s


def run(db, room, message, *, skill=None, deep=False, lang="th", llm=None, stream=None, who=None, source=None):
    """One round (§7.1) as a generator of events. Always ends with `done` (after an `error` too) and logs the round
    to the room's chat log. A plain message in a room that talks (chat.has_chat) goes to the talker + offerer
    (แผนวิงแมนคุยได้ K1-K2); a typed /skill still runs that skill straight away."""
    from . import chat as CH
    llm = llm or real_llm
    stream = stream or CH.real_stream
    lang = lang if lang in ("th", "en") else "th"
    deep = bool(deep)
    rid = "r_" + _hex8()
    t0 = time.perf_counter()
    trace, card_ids = [], []
    st = {"skills": 0, "cards": 0, "pending": 0, "conflicts": 0, "failed": 0, "answer": "", "offer": None}

    talk = not skill and room in ROOMS and CH.has_chat(room) and bool(str(message or "").strip())
    # K5 · /อ่านโลก in a room that talks: the talker reads the draft back (what it settles · what is unclear · what is
    # missing) and the offerer puts the save bar under it — the author presses once, instead of every skill writing cards
    draft = None                                         # `source` = an upload's, already read (8F route) — kept
    if skill and room in ROOMS and CH.has_chat(room) and kind_of(room_skills(room).get(skill)) == "draft":
        draft = _draft_of(db, room, room_skills(room)[skill], message)
        talk = draft is not None
        if f(room_skills(room)[skill], "importer") and (draft or source):   # 8F · /นำเข้า <url | text> · a file (route)
            from . import importer as IMP
            try:
                source = source or IMP.from_message(draft)
                draft = source["text"]
                talk = True
            except IMP.ImportRefused as e:
                source = {"refused": str(e)}
    yield _ev(trace, {"type": "start", "run": rid, "room": room, **({"kind": "chat"} if talk else {})})
    try:
        if talk and draft == "":
            yield _ev(trace, {"type": "error", "error": "the draft is empty", "code": "no_draft"})
            gen = iter(())
        elif source and source.get("refused"):
            yield _ev(trace, {"type": "error", "error": source["refused"], "code": "import_refused"})
            gen = iter(())
        elif talk:
            if draft:
                message = draft
            if source:
                yield _ev(trace, {"type": "import", "source": {k: source.get(k) for k in ("label", "kind", "chars", "skipped", "url")}})
            gen = CH.round_(db, room, message, deep=deep, lang=lang, llm=llm, stream=stream, st=st,
                            frame=("import" if source else "draft") if draft else None, who=who, source=source)
        else:
            gen = _round(db, room, message, skill, deep, lang, llm, rid, st, card_ids, who=who)
        for e in gen:
            if e.get("type") == "cards":
                card_ids.extend(c.get("id") for c in e.get("cards") or [])
            # the talker's word-by-word deltas stream to the page but stay out of the logged trace — `answer` carries
            # the whole text (a 4,000-char reply would otherwise log hundreds of tiny events per round)
            yield e if e.get("type") == "say" else _ev(trace, e)
    except Exception as e:
        yield _ev(trace, {"type": "error", "error": f"{type(e).__name__}: {e}", "code": "internal"})
    done = {"type": "done", "run": rid, "ms": int((time.perf_counter() - t0) * 1000),
            "summary": {"skills": st["skills"], "cards": st["cards"], "pending": st["pending"],
                        "conflicts": st["conflicts"]}}
    trace.append(done)
    if room in ROOMS:
        try:
            chatlog.append(db, room, {"run": rid, "at": datetime.now().isoformat(timespec="seconds"),
                                      "message": message, "skill": skill, "deep": deep, "answer": st["answer"],
                                      **({"import": st["import"]} if st.get("import") else {}),
                                      **({"who": who} if who else {}),
                                      "offer": st.get("offer"),
                                      **({"receipt": st["receipt"]} if st.get("receipt") else {}),   # V1IN B2
                                      "summary": done["summary"], "cards": card_ids, "trace": trace})
        except Exception as e:
            try:
                from web.engine.storage import _swallow
                _swallow("wingman.chatlog", e)
            except Exception:
                pass
    yield done


def _ev(trace, e):
    trace.append(e)
    return e


def _draft_of(db, room, sk, message) -> str:
    """/อ่านโลก's text: a draft pasted after the command wins (a v2 save has no edit page for PP_Page — edit.html sends it
    here); the page sends the skill's own name when nothing follows it → the saved draft file. "" = nothing to read."""
    from . import registry
    typed = str(message or "").strip()
    names = {str(v).strip().lstrip("/").lower() for v in (f(sk, "NAME") or {}).values()}
    if typed.lstrip("/").strip().lower() in names | {""}:
        typed = ""
    return typed or (registry.gather(db, [f"draft:{room}"]).get(f"draft:{room}") or "").strip()


def _round(db, room, message, skill, deep, lang, llm, rid, st, card_ids, who=None):
    from . import cards as C
    if room not in ROOMS:
        yield {"type": "error", "error": f"unknown room: {room}", "code": "bad_room"}
        return
    if not str(message or "").strip():
        yield {"type": "error", "error": "empty message", "code": "empty"}
        return
    skills = room_skills(room)
    hint = ""
    if skill:
        if skill not in skills:
            yield {"type": "error", "error": f"unknown skill: {room}/{skill}", "code": "unknown_skill"}
            return
        chosen = [skill]
        if kind_of(skills[skill]) == "draft":         # /อ่านโลก: the room's draft becomes the message, routed over the
            draft = _draft_of(db, room, skills[skill], message)  # write skills (a read/draft skill never re-enters this round)
            if not draft:
                yield {"type": "error", "error": "the draft is empty", "code": "no_draft"}
                return
            message, skill = draft, None
            skills = {k: v for k, v in skills.items() if kind_of(v) == "write"}
            chosen, hint, thinks = _route(llm, room, message, skills, deep=deep, lang=lang, cap=max(MAX_SKILLS, len(skills)))
            for t in thinks:
                yield {"type": "think", "text": t}
            if chosen is None:
                yield {"type": "error", "error": "the router gave no usable answer", "code": "router_failed"}
                return
    elif not skills:
        chosen = []
    else:
        chosen, hint, thinks = _route(llm, room, message, skills, deep=deep, lang=lang)
        for t in thinks:
            yield {"type": "think", "text": t}
        if chosen is None:
            yield {"type": "error", "error": "the router gave no usable answer", "code": "router_failed"}
            return
    notes = []
    # the router may pick a read skill with write skills ("set the money and check the world") — read last, so the
    # check sees this round's cards counted as pending
    # one fixed order whatever order the router named them in: a skill that reads what another proposes runs after it
    # (faction → law/realm · map → opening/realm — they see the earlier cards through registry.gather's pending rows);
    # read skills last
    rank = {sid: i for i, sid in enumerate(RUN_ORDER)}
    chosen = sorted(chosen, key=lambda s: (kind_of(skills[s]) == "read", rank.get(s, len(rank))))
    for sid in chosen:
        sk = skills[sid]
        yield {"type": "skill_start", "skill": sid, "name": _txt(f(sk, "NAME"), lang), "what": _txt(f(sk, "DESC"), lang)}
        if kind_of(sk) == "read":
            t0 = time.perf_counter()
            st["skills"] += 1
            try:
                text, err = str(f(sk, "answer")(Path(db), {"lang": lang, "room": room, "message": message, "who": who}) or ""), None
            except Exception as e:
                text, err = "", f"{type(e).__name__}: {e}"
                st["failed"] += 1
            yield {"type": "skill_end", "skill": sid, "ok": err is None, "ms": int((time.perf_counter() - t0) * 1000),
                   "n_cards": 0, "error": err}
            if text.strip():
                notes.append(text.strip())
            continue
        if kind_of(sk) == "draft":                     # only reachable through a router that names it — skip
            continue
        res = invoke(db, sk, room, message, run=rid, deep=deep, lang=lang, llm=llm, who=who)
        for t in res["thinks"]:
            yield {"type": "think", "text": t}
        st["skills"] += 1
        new = [c for c in res["cards"] if c.get("status") != "noop"]
        if res["ok"] and new:
            C.add(db, new)
        if not res["ok"]:
            st["failed"] += 1
        yield {"type": "skill_end", "skill": sid, "ok": res["ok"], "ms": res["ms"], "n_cards": len(new),
               "error": res["error"]}
        if not res["ok"]:
            continue
        yield {"type": "cards", "cards": new}
        st["cards"] += len(new)
        st["pending"] += sum(1 for c in new if c.get("status") == "pending")
        for k in res["conflicts"]:
            st["conflicts"] += 1
            yield {"type": "conflict", "conflict": k}
        if res["note"]:
            notes.append(res["note"])
    st["answer"] = "\n\n".join(notes).strip() or (hint if not chosen else "") or \
        _fallback_answer(lang, st["cards"], st["pending"], st["conflicts"], st["failed"])
    yield {"type": "answer", "text": st["answer"]}


# ── the long-job step (W4's jobs.start calls this through /job/start) ──────────────────────────────────────
def job_step(db, job, round_no, prev_summary, *, llm=None, lang="th"):
    """One round of a long job: the job's skill once, fed ONLY the previous round's short summary (cost does not grow
    with rounds). Cards come back to jobs.py, which adds them to pending tagged with the job id."""
    plan = job.get("plan") or {}
    room, sid = plan.get("room", ""), plan.get("skill", "")
    sk = room_skills(room).get(sid)
    if sk is None:
        raise ValueError(f"unknown skill: {room}/{sid}")
    msg = (f"{plan.get('task', '')}\n[ROUND] {round_no}/{plan.get('rounds', '?')} · up to {plan.get('per_round', 5)} items "
           f"this round\n[PREVIOUS] {prev_summary or '(first round)'}")
    res = invoke(db, sk, room, msg, run=f"{job.get('id', 'j')}.{round_no}", lang=lang, llm=llm, job=job.get("id"))
    if not res["ok"]:
        raise RuntimeError(res["error"] or "skill failed")
    new = [c for c in res["cards"] if c.get("status") != "noop"]
    calls = max(1, int(plan.get("calls") or 1))
    return {"cards": new, "summary": (res["note"] or f"{len(new)} card(s)")[:400],
            "cost_thb": round(float(plan.get("cost_thb") or 0.0) / calls, 4)}
