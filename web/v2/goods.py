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

OPS = ("take", "give", "drop", "steal", "loot", "use", "eat", "equip", "unequip", "break")


def _owner_name(bc, owner):
    return bc.save.place_name(owner[6:]) if I.is_place(owner) else bc.save.name(owner)


def _here(bc):
    return f"place:{bc.here}"


def _in_reach(bc, owner) -> bool:
    return owner == _here(bc) if I.is_place(owner) else bc.in_scene(owner)


def _resolve_new(led, bc, ev, src):
    """`what` names a kind the world does not have yet → it needs `new` (4.2 ⭐): the machine makes the kind,
    logs it for the author, and the thing is found at the source."""
    what = ev["what"]
    if I.is_piece(what) or led.kind(what):
        return
    new = ev.get("new")
    if not isinstance(new, dict):
        raise Refuse("missing", who=bc.save.name(ev["who"]), thing=what)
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


def run_item(ev, led, bc) -> dict:
    op, who, what = ev["op"], ev["who"], ev["what"]
    n = int(ev.get("n") or 1)
    nm = bc.save.name(who)
    if not bc.in_scene(who):
        raise Refuse("missing", who=nm, thing=what)
    out = {"events": [], "shown": [], "money": I.kind_of(what) == I.economy()["money"]["id"]}
    if op in ("take", "loot", "steal"):
        src = ev.get("from") or _here(bc)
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
        dst = _here(bc) if op == "drop" else ev.get("to")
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
    elif op in ("equip", "unequip"):
        rows = led.rows(who, what)
        if not rows:
            raise Refuse("missing", who=nm, thing=led.name(what, who))
        thing = led.name(what, who)
        if op == "unequip":
            led.relocate(who, what, "bag")
            out["line"] = f"{nm}ถอด/เก็บ{thing}"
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
