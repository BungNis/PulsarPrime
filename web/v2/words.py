"""FB9 F2 · card fixed-word fields — one helper, used by every reader and every save path.

A card field that holds one word out of a fixed list (intim.json cum_len · cum_vol · cum_force · size · pent · pace.<k> ·
sneak · restraint · refusal · loyal · attract · likes.<id> — speech.json moan_style) used to read as "normal" when the word was
not on the list (`'ไม่หยุดจนกว่าจะหมดแรง'` ≠ `ไม่หยุด`), silently. Now: a word that STARTS with a key (longest key first) reads
as that key; any other word is unreadable and is reported with the list that is allowed.

    key_of(word, keys)            → the key the word is / starts with, else None
    fields(file)                  → [(field path, keys-function)] of that card file
    fix_obj(file, obj)            → (obj with every prefix word as its key, [issues]) — the input is never changed
    issues(file, obj)             → [{field, word, fix, allowed}]  fix None = no known fix (the word is outside the list)
"""
import copy


def key_of(word, keys):
    """The key `word` is, or the longest key it starts with. None when it is neither (or not a text)."""
    if not isinstance(word, str):
        return None
    w = word.strip()
    ks = [str(k) for k in (keys or []) if str(k)]
    if w in ks:
        return w
    for k in sorted(ks, key=len, reverse=True):
        if w.startswith(k):
            return k
    return None


def _intim():
    from . import intim as IN
    return IN


def _pace_words():
    return list(_intim().table()["pace"]["words"])


def _f_intim():
    IN = _intim()
    t = IN.table()
    from . import sneak as SN, restraint as RS, want as WT
    out = [("pent", lambda: list(t["pent"]["words"])), ("size", lambda: list(t["size"]["words"]))]
    out += [(k, (lambda ws=ws: list(ws))) for k, ws in IN.cum_words().items()]
    out += [("sneak", lambda: list(SN.words())), ("restraint", lambda: list(RS.words())),
            ("refusal", lambda: list(RS.style_words())), ("loyal", lambda: list(RS.loyal_words())),
            ("attract", lambda: list(WT.table()["attract"]["words"]))]
    out += [(f"pace.{k}", _pace_words) for k in t["pace"]["keys"]]
    out += [(f"likes.{i}", lambda: list(t["triggers"]["like_x"]) + ["ไม่"]) for i in IN.trigger_ids()]   # 'ไม่' = the card's "not this one"
    return out


def _f_speech():
    from . import vox
    from . import intim as _IN
    return [("moan_style", lambda: list(vox.style_words())),
            ("face_style", lambda: list((_IN.face_lib().get("styles") or {})) + list((_IN.face_lib().get("alias") or {})))]   # FACEHAB H3 12-12


FILES = {"intim.json": _f_intim, "speech.json": _f_speech}


def fields(file: str) -> list:
    f = FILES.get(str(file).rsplit("/", 1)[-1])
    try:
        return f() if f else []
    except Exception:
        return []


def _get(obj, path):
    node = obj
    for p in path.split("."):
        if not isinstance(node, dict) or p not in node:
            return None, False
        node = node[p]
    return node, True


def _set(obj, path, v):
    parts = path.split(".")
    node = obj
    for p in parts[:-1]:
        node = node[p]
    node[parts[-1]] = v


def issues(file: str, obj) -> list:
    """Every field of this card file whose word the machine cannot read as it stands."""
    out = []
    if not isinstance(obj, dict):
        return out
    for path, keys in fields(file):
        w, has = _get(obj, path)
        if not has or not isinstance(w, str) or not w.strip():
            continue
        ks = keys()
        if w.strip() in ks:
            continue
        k = key_of(w, ks)
        out.append({"field": path, "word": w, "fix": k, "allowed": ks})
    return out


def fix_obj(file: str, obj):
    """(copy of obj with every prefix word saved as its key, the issues that remain — words outside the list)."""
    if not isinstance(obj, dict):
        return obj, []
    new, left = copy.deepcopy(obj), []
    for it in issues(file, obj):
        if it["fix"]:
            _set(new, it["field"], it["fix"])
        else:
            left.append(it)
    return new, left


def fix_value(file: str, key: str, value):
    """A card write of ONE field (key = the dotted path in the file) or of the whole file/object (key ''): → (value to
    save, [refusal texts]). A word that starts with a key is saved AS the key; a word outside the list is refused with
    the allowed words. A table field (likes · offs · pace · known_size · contra · sti) of the wrong SHAPE is refused too
    (FB9 F2b 12-13 — a list of prose saved as `likes` once killed every turn)."""
    if key == "":
        new, left = fix_obj(file, value)
        return new, [_say(i) for i in left] + shape_refusals(file, "", new)
    if not isinstance(value, (str, dict)):
        return value, shape_refusals(file, key, value)
    probe = {}
    node = probe
    parts = key.split(".")
    for p in parts[:-1]:
        node[p] = {}
        node = node[p]
    node[parts[-1]] = value
    new, left = fix_obj(file, probe)
    v, _ = _get(new, key)
    v = v if v is not None else value
    return v, [_say(i) for i in left] + shape_refusals(file, key, v)


def _say(i) -> str:
    return f"{i['field']}: {i['word']!r} ไม่อยู่ในรายการคำที่เครื่องอ่านได้ — ใช้คำใดคำหนึ่งนี้: {' · '.join(i['allowed'])}"


# ── FB9 F2b (12-13) · the SHAPE of a table field ─────────────────────────────────────────────────────
# live โลกไซไฟอวกาศ ต่างโลก: the free-form agent wrote `likes` as a list of prose ("ถูกยั่วให้รอ", …) → every play turn
# died in intim.trigger_words (.items() on a list). The word check above only looked at text values, so a whole field of
# the wrong type went through and broke the world. Now one place knows the shape of every table field: READERS salvage
# it (body() — the turn goes on, the problem is reported) and the WINGMAN'S DOOR refuses it (with what to write instead).
_SHAPES = {"intim.json": ("likes", "offs", "pace", "known_size", "contra", "sti")}


def _kind(v) -> str:
    return {dict: "ตาราง", list: "รายการ", str: "ข้อความ", bool: "ใช่/ไม่", int: "ตัวเลข", type(None): "ว่าง"}.get(type(v), type(v).__name__)


def _shape(path: str, v):
    """(the value the engine can read, problem text or None) for one table field of a card file."""
    from . import intim as IN
    t = IN.table()
    ids = set(IN.trigger_ids())
    if path == "likes":
        if not isinstance(v, dict):
            return {}, f"likes: ต้องเป็นตาราง {{\"สถานการณ์\": \"ชอบ/ชอบมาก/ไม่\"}} ไม่ใช่{_kind(v)}"
        keep, bad = {}, []
        for k, w in v.items():
            if k not in ids:
                bad.append(f"{k!r} ไม่ใช่สถานการณ์ที่เครื่องรู้จัก")
            elif w not in t["triggers"]["like_x"] and w != "ไม่":      # 'ไม่' = the card's "not this one" (pace_schema)
                bad.append(f"{k}={w!r} ใช้ได้เฉพาะ ชอบ · ชอบมาก · ไม่")
            else:
                keep[k] = w
        return keep, (" · ".join(bad) if bad else None)
    if path == "offs":
        if isinstance(v, dict):
            items = [k for k, x in v.items() if x]
        elif isinstance(v, list):
            items = list(v)
        else:
            return {}, f"offs: ต้องเป็นรายการสถานการณ์หรือตาราง {{สถานการณ์: true}} ไม่ใช่{_kind(v)}"
        keep, bad = {}, []
        for k in items:
            if k in ids:
                keep[k] = True
            else:
                bad.append(f"{k!r} ไม่ใช่สถานการณ์ที่เครื่องรู้จัก")
        return keep, (" · ".join(bad) if bad else None)
    if path in ("contra", "sti"):
        if isinstance(v, bool):
            return v, None
        return False, f"{path}: ใช้ true / false ไม่ใช่{_kind(v)}"
    if path == "pace":
        if not isinstance(v, dict):
            return {}, f"pace: ต้องเป็นตาราง {{\"ar\": \"เร็ว\", …}} ไม่ใช่{_kind(v)}"
        keys, words = t["pace"]["keys"], t["pace"]["words"]
        keep, bad = {}, []
        for k, w in v.items():
            if k in keys and w in words:
                keep[k] = w
            else:
                bad.append(f"{k}={w!r}")
        return keep, (" · ".join(bad) if bad else None)
    if path == "known_size":
        if not isinstance(v, dict):
            return {}, f"known_size: ต้องเป็นตาราง {{ช่อง: ระดับ 0–4}} ไม่ใช่{_kind(v)}"
        parts, rank = ("vagina", "anus", "mouth"), (t["size"].get("rank") or {})
        keep, bad = {}, []
        for k, w in v.items():
            if k not in parts:
                bad.append(f"{k!r} ไม่ใช่ช่องที่เครื่องรู้จัก")
            elif isinstance(w, bool) or not (isinstance(w, int) and 0 <= w <= 4 or isinstance(w, str) and w in rank):
                bad.append(f"{k}={w!r} (ใช้ระดับ 0–4 หรือคำ: {' · '.join(rank)})")
            else:
                keep[k] = int(rank[w]) if isinstance(w, str) else w      # DEPTH2 · a save keeps the rank; a word is a certain rewrite
        return keep, (" · ".join(bad) if bad else None)
    return v, None


def salvage(file: str, obj):
    """(copy with every table field reduced to the shape the engine reads, [{field, problem, fix}]) — for READERS:
    a bad field is emptied or filtered (the turn goes on) and reported, never allowed to crash a play turn."""
    if not isinstance(obj, dict):
        return obj, []
    fn = str(file).rsplit("/", 1)[-1]
    new, probs = copy.deepcopy(obj), []
    for path in _SHAPES.get(fn) or ():
        if path not in new:
            continue
        v, p = _shape(path, new[path])
        if p:
            probs.append({"field": path, "problem": p, "fix": v, "before": obj.get(path)})
            new[path] = v
    return new, probs


def shape_refusals(file: str, key: str, value) -> list:
    """The Wingman's door for a table field: a value the engine cannot read is refused (never saved), with the shape
    it must have. Empty for every other file/key, for a removal and for a value already in shape."""
    fn = str(file).rsplit("/", 1)[-1]
    if fn not in _SHAPES or value is None:
        return []
    paths = _SHAPES[fn]
    kp = str(key).split(".") if key else []
    out = []
    if not kp:                                  # the whole object about to be installed
        if isinstance(value, dict):
            for path in paths:
                if path in value:
                    _, p = _shape(path, value[path])
                    if p:
                        out.append(p)
        return out
    top = kp[0]
    if top not in paths:
        return out
    if len(kp) == 1:                            # the whole field
        _, p = _shape(top, value)
        return [p] if p else []
    sub = kp[1]
    from . import intim as IN
    if top in ("likes", "offs"):
        ids = set(IN.trigger_ids())
        if sub not in ids:
            return [f"{top}: {sub!r} ไม่ใช่สถานการณ์ที่เครื่องรู้จัก — ใช้: {' · '.join(sorted(ids))}"]
        if top == "likes" and value not in IN.table()["triggers"]["like_x"] and value != "ไม่":
            return [f"likes.{sub}: {value!r} ใช้ได้เฉพาะ ชอบ · ชอบมาก · ไม่"]
        if top == "offs" and not isinstance(value, bool):
            return [f"offs.{sub}: ใช้ true / false ไม่ใช่{_kind(value)}"]
        return []
    _, p = _shape(top, {sub: value})
    return [p] if p else []
