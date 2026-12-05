"""v2 8D · what every NPC-room skill shares: who the call is about, and the PC skills the NPC room mirrors.

The NPC room works on ONE person per call (`ctx["who"]` — spec 8D §0). A PC skill whose files and logic are the same for
any person (looks · background · stats · skills · body · gear · belong) is reused as is: its reads are renamed
actor:@:… → actor:pc:…, its Writes moved from Actors/pc/ to Actors/<who>/ and its addresses re-labelled with the person's
name — one rule written once, so the two rooms can never drift apart."""
import re

PC = "pc"


def slug(s) -> str:
    return re.sub(r"[^a-z0-9_]+", "_", str(s or "").strip().lower()).strip("_")[:40]


def pick_drops(raw, old: dict, new: dict, what: str) -> tuple:
    """MKUL MK1a · a removal names what is saved: an id, or failing that the label (ข้างบ้าน 10-22: "ลบปลดล็อก Ahegao" sent
    drop=hana_ahegao_day for the saved ahegao_same_day — it was skipped in silence and the card said "deleted"). An id that
    is not saved → the one entry whose label matches (as written or slugged); none or several → 🔴 said, nothing removed.
    → ([ids], [notes])"""
    ids, notes = [], []
    for x in raw or []:
        s = slug(x)
        if s in old:
            hit = s
        else:
            want = str(x or "").strip().lower()
            cands = [k for k, d in old.items() if want and (str((d or {}).get("name") or "").strip().lower() == want
                                                           or (s and slug((d or {}).get("name")) == s) or (s and s in k.split("_")))]
            if len(cands) != 1:
                notes.append(f"🔴 ลบ{what} \"{x}\" ไม่ได้: " + ("ไม่มีอันนี้ที่บันทึกไว้" if not cands else
                             "ตรงหลายอัน (" + " · ".join(f"{(old[k] or {}).get('name') or k} [{k}]" for k in cands[:4]) + ") — ระบุ id")
                             + (" · ที่มีอยู่: " + " · ".join(f"{(d or {}).get('name') or k} [{k}]" for k, d in list(old.items())[:8])
                                if old and not cands else ""))
                continue
            hit = cands[0]
            notes.append(f"🗑 \"{x}\" = {(old[hit] or {}).get('name') or hit} [{hit}]")
        if hit not in new and hit not in ids:
            ids.append(hit)
    return ids, notes


def twin_of(nid: str, d: dict, old: dict, drop_raw, keys=("when", "then")) -> str:
    """MKUL MK2c · a NEW id whose label (or whose condition + effect/words) is already saved for this person is the author
    editing that one, not adding a second (ไซไฟแฟนตาซี 4: เรนะ had two "ความสัมพันธ์ครั้งแรก" firing together · ข้างบ้าน:
    เกนโซ's "กระแทกไม่หยุด" twice). → the saved id to write over, or "" (a rename the same answer drops is left alone)."""
    import json as _json
    if nid in old:
        return ""
    dropped = {slug(x) for x in drop_raw or []}
    nm = str(d.get("name") or "").strip().lower()
    sig = _json.dumps([d.get(k) for k in keys], sort_keys=True, ensure_ascii=False)
    for k, o in old.items():
        if k in dropped or not isinstance(o, dict):
            continue
        if (nm and str(o.get("name") or "").strip().lower() == nm) or _json.dumps([o.get(x) for x in keys], sort_keys=True, ensure_ascii=False) == sig:
            return k
    return ""


def who_of(ctx) -> str:
    """The person this call writes — ctx["who"] (validated by the orchestrator), else ""."""
    w = str((ctx or {}).get("who") or "").strip()
    return "" if w == PC else w


def name_of(ctx, proposal=None) -> str:
    reads = (ctx or {}).get("reads") or {}
    card = reads.get("actor:@:identity") or {}
    return str((card or {}).get("name") or (proposal or {}).get("name") or who_of(ctx) or "NPC").strip()


def addr(ctx, th, en, proposal=None) -> dict:
    n = name_of(ctx, proposal)
    return {"th": f"NPC › {n} › {th}", "en": f"NPC › {n} › {en}"}


def mirror(pc_mod, proposal: dict, ctx: dict) -> list:
    """Run a PC skill's to_writes for the NPC `who` (see the module doc). No who → [] (nobody to write to)."""
    who = who_of(ctx)
    if not who:
        return []
    reads = {}
    for k, v in ((ctx or {}).get("reads") or {}).items():
        reads[k] = v
        if isinstance(k, str) and k.startswith("actor:@:"):       # the PC skill reads it either way (actor:pc:x · file:)
            f = k[len("actor:@:"):]
            reads[f"actor:{PC}:{f}"] = v
            reads[f"file:Actors/{PC}/{f}.json"] = v
    ws = pc_mod.to_writes(proposal, dict(ctx or {}, reads=reads, owner=who)) or []   # owner: whose body a check asks
    n = name_of(ctx)
    out = []
    for w in ws:
        w = dict(w)
        f = str(w.get("file") or "")
        if f.startswith(f"Actors/{PC}/"):
            w["file"] = f"Actors/{who}/" + f[len(f"Actors/{PC}/"):]
        a = dict(w.get("address") or {})
        a["th"] = str(a.get("th") or "").replace("ตัวละครของคุณ", f"NPC › {n}", 1)
        a["en"] = str(a.get("en") or "").replace("Your character", f"NPC › {n}", 1)
        w["address"] = a
        out.append(w)
    return out
