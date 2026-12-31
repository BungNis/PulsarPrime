"""v2 phase 4 · what an `item` / `trade` label DOES to the ledger — one function per label kind, run twice:
on a fork while the plan is checked (③ → is it possible after the labels before it?), and on the real
ledger in ④ for the path the roll chose. Same code, same order ⇒ what was accepted is what happens.

Each returns {"line": the [CHANGES] sentence, "events": [(actor, event row)], "shown": [(owner, what)],
"money": bool}. A refusal is items.Refuse — the label is dropped and its sentence ("หาแล้วไม่พบ") becomes
the beat instead (4.4: the machine reshapes the plan, it never asks the Auditor again).
"""
from fractions import Fraction
import math

from . import items as I
from .items import Refuse

OPS = ("take", "give", "drop", "steal", "loot", "use", "eat", "equip", "unequip", "break", "stow", "fill", "lose", "earn")


EMPTY = "empty:"                 # PLOTFIX 12-26 · the tag of a container that has run out: empty:<the kind it was>


def _leave_empty(led, who, what, kind, n, turn):
    """Water that is carried leaves its container behind (live: a bottle washed one wound and was gone; the refill had nowhere to go)."""
    if not led.is_water(kind):
        return
    eid = f"empty_{what}"[:40]
    led.leftover(eid, f"{kind.get('name') or what} เปล่า", kind, what, turn)
    led.create(who, eid, n, why="emptied")


def _owner_name(bc, owner):
    return bc.save.place_name(owner[6:]) if I.is_place(owner) else bc.save.name(owner)


def _here(bc):
    return f"place:{bc.here}"


def _in_reach(bc, owner) -> bool:
    """A place: where the turn starts, or where the PC walks to in it. TRUEHEART 12-27 (live): "I go to the station and take the boxes" is one
    turn — the boxes were looked for where the walk began, so neither the pickup nor the delivery ever happened."""
    if not I.is_place(owner):
        return bc.in_scene(owner)
    return owner == _here(bc) or owner[6:] in ({bc.moved_to("pc")} | set(getattr(bc, "walks_to", None) or ()))


def _own_id(led, ev):
    """TRUEHEART 12-27 · the planner named a thing in the story's own language ("กล่องยา"): the kind that already has that name, else — with
    `new` — an id made from the name (the same name = the same id, so the plan's ledger and the real one agree)."""
    import zlib
    what = str(ev.get("what") or "")
    if I.is_piece(what) and isinstance(ev.get("new"), dict) and I.ID_RE.match(I.kind_of(what)) and not led.kind(I.kind_of(what)):
        ev["what"] = what = I.kind_of(what)              # LORDFIX 12-29 · "receipt@1.2" + new: a piece id made up for a thing the story just made
    if I.is_piece(what) or led.kind(what) or I.ID_RE.match(what):
        return
    new = ev.get("new") if isinstance(ev.get("new"), dict) else {}
    names = {what.strip(), str(new.get("name") or "").strip()[:40]} - {""}
    same = next((k for k, v in led.cat.items() if str((v or {}).get("name") or "").strip() in names), None)
    if same:
        ev["what"] = same
    elif new:
        ev["what"] = f"thing_{zlib.crc32(what.encode('utf-8')):08x}"


def _said_name(led, ev) -> str:
    """What a refusal calls the thing: its own name, else the name the planner gave it, never a bare id ("ลูคัสหาreceiptแล้วไม่พบ")."""
    what = str(ev.get("what") or "")
    new = ev.get("new") if isinstance(ev.get("new"), dict) else {}
    kind = led.kind(I.kind_of(what)) or {}
    return str(kind.get("name") or new.get("name") or ("ของชิ้นนั้น" if I.ID_RE.match(I.kind_of(what)) else what))[:40]


def _resolve_new(led, bc, ev, src):
    """`what` names a kind the world does not have yet → it needs `new` (4.2 ⭐): the machine makes the kind,
    logs it for the author, and the thing is found at the source."""
    what = ev["what"]
    if I.is_piece(what):
        return
    if led.kind(what):
        # TRUEHEART 12-27 · the second job with the same cargo: the kind is known from the first, none of it lies here, and `new` says more came.
        # Only a kind the story itself made, never what a shop here sells or what they already carry (the same pickup told twice).
        if (ev.get("op") == "take" and isinstance(ev.get("new"), dict) and (led.kind(what) or {}).get("src") == "born" and I.is_place(src)
                and not led.count(src, what) and not led.count(ev["who"], what)):
            led.create(src, what, int(ev.get("n") or 1), why="found")
        return
    new = ev.get("new")
    if not isinstance(new, dict):
        raise Refuse("missing", who=bc.save.name(ev["who"]), thing=what)
    eco = I.economy()                                    # TRUEHEART 12-27 · cat "cargo", tier 2: a word that is not in the table made the whole
    new = dict(new, cat=new.get("cat") if new.get("cat") in eco["cats"] else "misc",      # thing not exist, and the story told of a theft (3 of 3 live pickups)
               price_tier=new.get("price_tier") if new.get("price_tier") in eco["price_tiers"] else "cheap")
    k = led.born_kind(what, new, bc.turn)
    sid = str(ev.get("substance") or "")                 # SUBSTANCE B2 · a found thing may BE a drug
    if sid:
        from . import subs as SB
        if not SB.get(bc.save.db, sid):
            raise Refuse("missing", thing=new.get("name") or what)
        k["substance"] = sid
        led.cat[what] = k
    led.create(src, what, int(ev.get("n") or 1), why="found")


def _down(bc, aid) -> bool:
    """Lootable: asleep or at the edge (the race's vitals say which values mean that — data, not code)."""
    from . import store
    from .death import vitals
    if aid == "pc":
        return False
    st = store.load(bc.save.db, "actor", aid)
    if not st:
        return False
    from .bodies import race_of as _race_of
    vt = vitals(_race_of(bc.save.actors.get(aid), bc.save.db))
    hp = st["values"].get(vt.get("hp"))
    return bool(st["values"].get(vt.get("asleep"))) or (hp is not None and hp <= vt.get("crit", 0))


def _pay_fp(db):
    from pathlib import Path
    return Path(db) / "Turn" / "wages.json"


def paid_before(bc, who, n: int) -> bool:
    """The same sum to the same person a few turns ago = the plan is telling the same payment again, not a second one."""
    from .scene import read
    rows = (read(_pay_fp(bc.save.db), {}) or {}).get("rows") or []
    back = int(I.economy()["earn"]["same_turns"])
    return any(r["who"] == who and int(r["n"]) == int(n) and 0 < int(bc.turn) - int(r["turn"]) <= back for r in rows)


def note_pay(db, who, n: int, turn: int):
    from .scene import read, write
    rows = (read(_pay_fp(db), {}) or {}).get("rows") or []
    write(_pay_fp(db), {"rows": (rows + [{"who": who, "n": int(n), "turn": int(turn)}])[-10:]})


def run_item(ev, led, bc) -> dict:
    try:
        return _run_item(ev, led, bc)
    except Refuse as r:                                  # LORDFIX 12-29 · the Narrator is never told an id
        t = str(r.info.get("thing") or "")
        if not t or I.is_piece(t) or I.ID_RE.match(t):
            r.info["thing"] = _said_name(led, ev)
        raise


def _run_item(ev, led, bc) -> dict:
    _own_id(led, ev)
    op, who, what = ev["op"], ev["who"], ev["what"]
    n = int(ev.get("n") or 1)
    if ev.get("n") and not ev.get("sum_ok") and (op == "earn" or I.kind_of(what) == I.economy()["money"]["id"]):
        said = getattr(bc, "player_input", "") + "\n" + getattr(bc, "said_before", "")      # SIAMFIX · once per label: it runs again on the real ledger
        if said.strip():
            n = ev["n"] = I.stated_sum(led.db, n, said)
            ev["sum_ok"] = True
    nm = bc.save.name(who)
    if not bc.in_scene(who) and op != "lose":
        raise Refuse("missing", who=nm, thing=what)
    out = {"events": [], "shown": [], "money": I.kind_of(what) == I.economy()["money"]["id"]}
    if op in ("take", "loot", "steal"):
        src = ev.get("from") or _here(bc)
        if op == "take" and not I.is_place(src) and bc.in_scene(src) and isinstance(ev.get("new"), dict) and not I.is_piece(what) \
                and (led.kind(what) or {"src": "born"}).get("src") == "born" and not led.count(src, what):
            src = _here(bc)                              # handed over by someone here, and a thing nobody owned before: found, not taken off them
        if not _in_reach(bc, src) or src == who:
            raise Refuse("missing", who=nm, thing=what)
        if op == "take" and not I.is_place(src):
            raise Refuse("missing", who=nm, thing=what)          # from a person: give · steal · loot
        if op == "loot" and not I.is_place(src) and not _down(bc, src):
            raise Refuse("missing", who=nm, thing=what)
        if op == "steal" and (I.is_place(src) or bc.path != "ok"):
            raise Refuse("missing", who=nm, thing=what)          # a theft is rolled: it lives on the ok path
        m = led.mark(src, who)
        try:
            _resolve_new(led, bc, ev, src)
            thing = led.name(what, src)
            # 4-i run b T9: the plan bought one bread AND `take`-ed a second from the stall — a pick-up took the
            # stall's goods for free. From a place, take/loot reach only what lies there; a stall is bought or stolen.
            only = ("here",) if I.is_place(src) and op != "steal" else None
            led.move(src, who, what, n, why=op, only=only)
        except Refuse as r:
            led.back(m)
            r.info.setdefault("who", nm)
            r.info["thing"] = r.info.get("thing") or what
            raise
        verb = {"take": "หยิบ", "loot": "ค้นเอา", "steal": "ขโมย"}[op]
        out["line"] = f"{nm}{verb}{thing}{f' ×{n}' if n > 1 else ''}จาก{_owner_name(bc, src)}"
        out["shown"].append((who, what))
    elif op in ("give", "drop"):
        to = str(ev.get("to") or "")
        dst = (to if I.is_place(to) and _in_reach(bc, to) else _here(bc)) if op == "drop" else ev.get("to")
        if not dst or not _in_reach(bc, dst) or dst == who:
            raise Refuse("missing", who=nm, thing=what)
        m = led.mark(who, dst)
        try:
            _resolve_new(led, bc, ev, who)
            thing = led.name(what, who)
            led.move(who, dst, what, n, why=op)
        except Refuse as r:
            led.back(m)
            r.info.setdefault("who", nm)
            r.info["thing"] = r.info.get("thing") or what
            raise
        out["line"] = (f"{nm}ให้{thing}{f' ×{n}' if n > 1 else ''}แก่{_owner_name(bc, dst)}" if op == "give"
                       else f"{nm}วาง{thing}{f' ×{n}' if n > 1 else ''}ไว้ที่{_owner_name(bc, dst)}")
        out["shown"].append((dst, what))
    elif op == "lose":                                   # TRUEHEART 12-27 · confiscated / stolen / lost: nobody here receives it, yet it is gone
        if out["money"]:
            raise Refuse("missing", who=nm, thing=what)      # coin leaves through a trade: the engine counts it
        if led.kind(what) is None or led.count(who, what) < n:
            raise Refuse("missing", who=nm, thing=led.name(what, who) if led.kind(what) else what)
        thing, dst = led.name(what, who), str(ev.get("to") or "")
        if I.is_place(dst) and dst[6:] in bc.save.places:
            led.move(who, dst, what, n, why="lose")          # kept somewhere: it can be got back there
            out["line"] = f"{thing}{f' ×{n}' if n > 1 else ''}ของ{nm}ถูกเก็บไว้ที่{_owner_name(bc, dst)} ไม่อยู่กับตัวแล้ว"
        else:
            led.consume(who, what, n, why="lose")
            out["line"] = f"{thing}{f' ×{n}' if n > 1 else ''}ไม่อยู่กับ{nm}แล้ว"
        out["shown"].append((who, what))
    elif op == "earn":                                   # TRUEHEART 12-27 · pay for work done: no goods change hands, the employer's money comes in
        eco = I.economy()
        mid, frm = eco["money"]["id"], str(ev.get("from") or "")
        top = int(eco["earn"]["max"] * Fraction(str(I.currency(led.db).get("economy", 1))))
        if not ev.get("n") or n < 1 or n > top or paid_before(bc, who, n):
            raise Refuse("wage", who=nm, thing="ค่าจ้าง")
        if frm and frm != who and not I.is_place(frm) and bc.in_scene(frm) and led.money(frm) >= n:
            led.move(frm, who, mid, n, why="wage")           # out of the payer's own purse when it holds that much
        else:
            led.create(who, mid, n, why="wage")              # else the till / the company behind them pays
        out["money"] = True
        out["line"] = f"{nm}ได้รับค่าจ้าง {I.money_words(led.db, n)} ไปแล้ว"
        out["shown"].append((who, mid))
    elif op in ("use", "eat", "break"):
        kind = led.kind(what)
        if kind is None or led.count(who, what) < n:
            raise Refuse("missing", who=nm, thing=led.name(what, who))
        thing = led.name(what, who)
        if op == "eat":
            food = kind.get("food") or {}
            if not food.get("event"):
                raise Refuse("missing", who=nm, thing=thing)
            led.consume(who, what, n, why="eat")
            _leave_empty(led, who, what, kind, n, bc.turn)
            out["events"] += [(who, food["event"])] * n
            out["line"] = f"{nm}กิน{thing}{f' ×{n}' if n > 1 else ''}"
        elif op == "break":
            if I.is_piece(what) or not kind.get("stack", True):
                r = next((x for x in led.rows(who, what) if x.get("i")), None)
                r["dur"], r["broken"] = 0, True
                led.dirty.add(who)
            else:
                led.consume(who, what, n, why="break")
            out["line"] = f"{thing}ของ{nm}พัง"
        else:
            if "consumable" in (kind.get("tags") or []) or kind.get("stack", True):
                led.consume(who, what, n, why="use")
                _leave_empty(led, who, what, kind, n, bc.turn)
            else:
                led.wear_down(who, what)
            out["line"] = f"{nm}ใช้{thing}"
        sid = str(kind.get("substance") or "")          # SUBSTANCE B2 · a thing that is a drug acts when it is taken
        if sid and op in ("use", "eat"):
            from . import subs as SB
            d = SB.get(bc.save.db, sid)
            if not d:
                raise Refuse("missing", who=nm, thing=thing)
            r = SB.dose(bc.save.db, who, sid, bc.now_min, by=who, how=("eat" if op == "eat" else "use"), item=what)
            if not r.get("ok"):
                raise Refuse("missing", who=nm, thing=thing)
            out["substance"] = {"id": sid, "name": d.get("name") or sid, "sign": d.get("sign") or "",
                                "kind": d.get("kind") or "", "until": int((r.get("entry") or {}).get("until") or 0),
                                "overdose": bool(r.get("overdose"))}
        out["shown"].append((who, what))
    elif op == "fill":
        tag = next((t for t in (led.kind(what) or {}).get("tags") or [] if t.startswith(EMPTY)), None)
        full = tag[len(EMPTY):] if tag else what
        eid = what if tag else f"empty_{what}"[:40]
        if led.count(who, eid) < n and led.is_water(led.kind(full)) and led.count(who, full) >= n:
            out["line"] = f"{nm}เติม{led.name(full, who)}จนเต็ม"      # topped up: it never ran dry, nothing changes hands
            out["shown"].append((who, full))
            return out
        if led.kind(full) is None or led.count(who, eid) < n:
            raise Refuse("missing", who=nm, thing=led.name(what, who) if led.kind(what) else what)
        led.consume(who, eid, n, why="fill")
        led.create(who, full, n, why="fill")
        out["line"] = f"{nm}เติม{led.name(full, who)}{f' ×{n}' if n > 1 else ''}จนเต็ม"
        out["shown"].append((who, full))
    elif op in ("equip", "unequip", "stow"):
        rows = led.rows(who, what)
        if not rows:
            raise Refuse("missing", who=nm, thing=led.name(what, who))
        thing = led.name(what, who)
        if op in ("unequip", "stow"):
            led.relocate(who, what, "bag")
            out["line"] = f"{nm}เก็บ{thing}ไว้กับตัว" if op == "stow" else f"{nm}ถอด/เก็บ{thing}"
        else:
            slot = str(ev.get("slot") or "")
            from .bodies import race_of
            race = race_of(bc.save.actors.get(who), bc.save.db)
            at = f"hand:{slot}" if slot in ("L", "R", "LR") else f"wear:{slot}"
            why = I.can_wear(bc.save.db, who, led.kind(what), slot, race)
            if why or I.occupied(led, who, at):
                raise Refuse("hand" if at.startswith("hand:") else "slot", who=nm, thing=thing)
            led.relocate(who, what, at)
            out["line"] = f"{nm}{'ถือ' if at.startswith('hand:') else 'สวม'}{thing} ({I.at_th(at, race)})"
        out["shown"].append((who, what))
    else:
        raise Refuse("missing", who=nm, thing=what)
    return out


def trade_price(led, seller, buyer, what, n) -> int:
    """4.4 · base × the world's economy × relationship (5D) × reputation with the seller's faction (6D) — a shop selling adds
    its markup, a shop buying pays its buyback."""
    eco = I.economy()["shop"]
    base = Fraction(I.unit_price(led.kind(what), led.db)) * int(n)
    bshop = led.box(buyer).get("shop")
    sshop = led.box(seller).get("shop")
    if bshop and not sshop:
        return int(math.floor(base * Fraction(str(bshop.get("buyback", eco["buyback"])))))
    mk = Fraction(str((sshop or {}).get("markup", eco["markup"]))) if sshop else Fraction(1)
    from .jobs import price_mult                     # 5D.3 · 10.3 how the seller feels about the buyer
    from .factions import price_mult as rep_mult     # 6D.2 · the seller's faction's view of the buyer's name
    return int(math.ceil(base * mk * price_mult(led.db, seller, buyer, led.now // 1440) * rep_mult(led.db, seller, buyer)))


def run_trade(ev, led, bc) -> dict:
    buyer, seller, what = ev["buyer"], ev["seller"], ev["what"]
    n = int(ev.get("n") or 1)
    bn, sn = _owner_name(bc, buyer), _owner_name(bc, seller)
    if not bc.in_scene(buyer) or not _in_reach(bc, seller) or buyer == seller or I.is_place(buyer):
        raise Refuse("missing", who=bn, thing=what)
    kind = led.kind(what)
    if kind is None:
        raise Refuse("stock", seller=sn, thing=what)
    thing = led.name(what, seller)
    money_id = I.economy()["money"]["id"]
    m = led.mark(buyer, seller)
    try:
        price = trade_price(led, seller, buyer, what, n)
        if led.count(seller, what) < n:
            raise Refuse("stock", seller=sn, thing=thing)
        if _cherished(led, seller, buyer, what):          # 5G · a seller's dear thing goes only to someone dear
            raise Refuse("cherished", seller=sn, thing=thing)
        led.move(seller, buyer, what, n, why="sold")
        if kind.get("service"):                                     # a night's room: bought and used in one breath
            led.consume(buyer, what, n, why="service")
        if (ev.get("pay") or "money") == "barter":
            off = ev.get("offer") or {}
            ow, on = str(off.get("what") or ""), int(off.get("n") or 1)
            if not led.kind(ow) or led.count(buyer, ow) < on:
                raise Refuse("missing", who=bn, thing=ow or "ของแลก")
            worth = I.unit_price(led.kind(ow), led.db) * on
            if worth < price:
                raise Refuse("money", who=bn, thing=thing, price=I.money_words(led.db, price),
                             have=f"ของแลกมูลค่า {I.money_words(led.db, worth)}")
            led.move(buyer, seller, ow, on, why="barter")
            pay = f"แลกด้วย{led.name(ow, seller)} ×{on}"
        else:
            have = led.money(buyer)
            if have < price:
                code = "seller_money" if led.box(buyer).get("shop") else "money"
                raise Refuse(code, who=bn, seller=bn, thing=thing, price=I.money_words(led.db, price),
                             have=I.money_words(led.db, have))
            if price:
                led.move(buyer, seller, money_id, price, why="paid")
            pay = f"จ่าย {I.money_words(led.db, price)}"
    except Refuse as r:
        led.back(m)
        r.info.setdefault("who", bn)
        r.info.setdefault("seller", sn)
        r.info.setdefault("thing", thing)
        raise
    return {"line": f"{bn}ซื้อ{thing}{f' ×{n}' if n > 1 else ''}จาก{sn} · {pay}", "events": [],
            "shown": [(buyer, what)], "money": True, "price": price}


def _cherished(led, seller, buyer, what) -> bool:
    """5G · the thing is cherished (its row or its kind tagged) and the seller does not like the buyer enough."""
    from . import rel as REL
    c = I.economy().get("cherished") or {}
    if not c or seller == "pc" or I.is_place(seller):
        return False
    tags = set((led.kind(what) or {}).get("tags") or []) | {t for r in led.rows(seller, what) for t in r.get("tags") or []}
    if c["tag"] not in tags:
        return False
    rec = REL.now(led.db, seller, buyer, led.now // 1440)
    return not rec or rec["axes"]["like"] < c["like_from"]


def refuse_text(code: str, info: dict) -> str:
    if code == "travel":                                  # 6A.2 · a way refused (atlas)
        from . import atlas
        return atlas.refuse_text(info)
    tpl = I.economy()["refuse_th"].get(code) or I.economy()["refuse_th"]["missing"]
    fill = {"who": "", "thing": "ของ", "seller": "ผู้ขาย", "price": "", "have": ""}
    fill.update({k: v for k, v in (info or {}).items() if v is not None})
    try:
        return tpl.format(**fill)
    except (KeyError, IndexError):
        return tpl


def run_supplies(method: str, who: str, by: str, led, bc) -> list:
    """4-f · what a treatment needs (treatments.json `needs`): each need is met by a thing tagged supply:<x> on
    the healer, the patient or the place here — `consume` uses one up, `tool` wears it by one — or, where the
    row allows it, by what the place itself offers (a well: `can` drink). → [what was used]. Refuse('supply')."""
    from .body import treatment_table
    t = next(x for x in treatment_table()["treatments"] if x["id"] == method)
    used = []
    place = (bc.save.places.get(bc.here) or {})
    for need in t.get("needs") or []:
        if set(need.get("place_can") or []) & set(place.get("can") or []):
            used.append(("place", bc.here))
            continue
        tags = {f"supply:{x}" for x in need["any"]}
        hit = None
        for owner in dict.fromkeys([by, who, _here(bc)]):
            for r in led.box(owner)["rows"]:
                if r.get("broken"):
                    continue
                if tags & set((led.kind(r.get("i") or r["k"]) or {}).get("tags") or []):
                    hit = (owner, r.get("i") or r["k"])
                    break
            if hit:
                break
        if not hit:
            raise Refuse("supply", who=bc.save.name(by), thing=t["th"])
        if need.get("use") == "tool":
            led.wear_down(*hit)
        else:
            led.consume(*hit, 1, why="treat")
        used.append(hit)
    return used
