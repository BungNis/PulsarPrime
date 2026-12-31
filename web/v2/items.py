"""v2 phase 4 · things and money — the world's catalog, one container shape for everyone, and the ledger
every move goes through (docs/plans/v2 เฟส 4 · ของ + ทักษะ 4.2-4.3 · 4.8-4.9).

    data/items/economy.json            price tiers · item categories · shop defaults · refusal sentences
    World/catalog/<cat>.json           {"items": [kind…]} — the world's things (born.json = met during play)
    World/currency.json                {"units": [{"id","th","v"}], "economy": 1} — how money is SHOWN
    World/born_during_play.json        every kind / skill the story created, for the author to review (phase 8)
    Actors/<id>/items.json             {"rows": [...], "shop"?: {...}}
    World/places/<id>/items.json       same shape — things lying in a place, a market's stalls

A kind:  {id, name, cat, price_tier | price, kg, stack, slots[], tags[], food{event}, dur_max, src}
A row:   {k, n, at[, i, name, dur, broken]} — at: bag · stock (a shop's goods) · wear:<slot> · hand:L|R|LR · here
         a stack kind is one row per (k, at); a piece (stack:false) is one row each with its own id `i`
Money is the kind `money`: one whole number in the smallest unit, in the same rows — robbing and paying
use the same path as any other thing.

Why one Ledger per turn: a move touches two files. The ledger loads what a turn touches, applies every
change in memory, refuses a change whose source does not have the thing, and only then writes — after
checking that every kind's total moved by exactly what was declared created or used up (plan 4.3: "no
path where a thing vanishes in transit or appears twice"). A crash between the two writes is covered by
the turn itself: ⓪ took the snapshot, and a turn that dies is restored from it (turn.run_turn finally).
"""
import json
import re
from collections import Counter
from fractions import Fraction
from pathlib import Path

from .scene import read, write, PC

DATA = Path(__file__).resolve().parent / "data"
_CACHE = {}
ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,39}$")


def economy() -> dict:
    if "eco" not in _CACHE:
        _CACHE["eco"] = json.loads((DATA / "items" / "economy.json").read_text(encoding="utf-8"))
    return _CACHE["eco"]


class Refuse(Exception):
    """A change the world does not allow. `code` keys economy.refuse_th; `info` fills it."""

    def __init__(self, code: str, **info):
        super().__init__(f"{code}: {info}")
        self.code = code
        self.info = info


class LedgerError(Exception):
    """A bug, never a story outcome: the totals did not add up."""


# ── the world's catalog + currency ──────────────────────────────────────────────────────────────
def catalog(db) -> dict:
    out = {}
    d = Path(db) / "World" / "catalog"
    for fp in sorted(d.glob("*.json")) if d.is_dir() else []:
        for k in (read(fp, {}) or {}).get("items") or []:
            out[k["id"]] = k
    m = economy()["money"]
    out[m["id"]] = dict(m)
    return out


def currency(db) -> dict:
    return read(Path(db) / "World" / "currency.json", {}) or {}


def money_words(db, n: int) -> str:
    units = sorted(currency(db).get("units") or [], key=lambda u: -int(u["v"]))
    n = int(n)
    if not units:
        return f"{n}"
    if n == 0:
        return f"0 {units[-1]['th']}"
    bits = []
    for u in units:
        q, n = divmod(n, int(u["v"]))
        if q:
            bits.append(f"{q} {u['th']}")
    return " ".join(bits)


def stated_sum(db, n: int, text: str) -> int:
    """SIAMFIX 12-29 · the planner copies the number the story said ("ยี่สิบบาท" → 20) where the ledger counts the smallest unit: 20 บาท
    left the purse as 20 อัฐ. When the page names exactly that number of a bigger unit — and nowhere that number of the smallest one —
    the sum is that many of the bigger unit."""
    units = sorted([u for u in currency(db).get("units") or [] if u.get("th")], key=lambda u: -int(u.get("v") or 1))
    if len(units) < 2 or not text:
        return int(n)
    from web.engine.clock import _NUM_RE, _read_number
    alt = "|".join(re.escape(u["th"]) for u in sorted(units, key=lambda u: -len(u["th"])))
    by = {u["th"]: int(u.get("v") or 1) for u in units}
    hits = {by[m.group(2)] for m in re.finditer(rf"(\d[\d,]*|{_NUM_RE})\s*({alt})", str(text)) if int(_read_number(m.group(1))) == int(n)}
    return int(n) * hits.pop() if len(hits) == 1 else int(n)


def unit_price(kind: dict, db) -> int:
    """Base price of one, in the smallest unit: the author's exact price, else tier × the world's economy."""
    if kind.get("price") is not None:
        return int(kind["price"])
    eco = Fraction(str(currency(db).get("economy", 1)))
    return max(1, int(Fraction(economy()["price_tiers"].get(kind.get("price_tier") or "cheap", 5)) * eco))


# ── owners ──────────────────────────────────────────────────────────────────────────────────────
def is_place(owner: str) -> bool:
    return owner.startswith("place:")


def box_fp(db, owner: str) -> Path:
    if is_place(owner):
        return Path(db) / "World" / "places" / owner[6:] / "items.json"
    return Path(db) / "Actors" / owner / "items.json"


def has_box(db, owner: str) -> bool:
    return box_fp(db, owner).exists()


def is_piece(what: str) -> bool:
    return "@" in str(what)


def kind_of(what: str) -> str:
    return str(what).split("@", 1)[0]


def _shop_restock(box: dict, now_min: int):
    """4.8 · stock refills by game time, computed when the shop is next touched (catch-up, phase 1):
    every `every_days` the stock of a kind is brought back UP TO n — setting to a level is the same answer
    whether the shop was looked at daily or once a month. → [(kind, created n)]."""
    shop = box.get("shop")
    if not shop:
        return []
    day = int(now_min) // 1440
    last = shop.setdefault("last", {})
    out = []
    for r in shop.get("restock") or []:
        k, every, n = r["k"], max(1, int(r.get("every_days", 1))), int(r["n"])
        last.setdefault(k, 0)                # never restocked = stocked on story day 0 (the author's numbers)
        if day - int(last[k]) < every:
            continue
        last[k] = int(last[k]) + every * ((day - int(last[k])) // every)
        have = sum(int(x["n"]) for x in box["rows"] if x["k"] == k and x["at"] == "stock")
        if have < n:
            out.append((k, n - have))
    return out


# ── the ledger ──────────────────────────────────────────────────────────────────────────────────
class Ledger:
    def __init__(self, db, now_min: int = 0, turn: int = 0, race_of=None, touch=None):
        self.db = Path(db)
        self.now = int(now_min)
        self.turn = int(turn)
        self.cat = catalog(db)
        self.boxes = {}                    # owner → {"rows", "shop"?}
        self.before = Counter()            # (kind) totals over every loaded box, at load
        self.declared = Counter()          # created − used up, per kind
        self.dirty = set()
        self.journal = []                  # [(op, detail dict)] — what happened, in order
        self.born = []                     # kinds created this turn
        self.seq = 0
        self.race_of = race_of or (lambda aid: "human")
        self.touch = touch                 # owner → rows or None: what a never-stored person carries (4.9)

    # loading ------------------------------------------------------------------------------------
    def box(self, owner: str) -> dict:
        if owner not in self.boxes:
            fp = box_fp(self.db, owner)
            d = read(fp, None) or {}
            b = {"rows": [dict(r) for r in d.get("rows") or []]}
            for r in b["rows"]:                # an authored piece with no condition yet is in full condition
                if r.get("i") and r.get("dur") is None and (self.cat.get(r["k"]) or {}).get("dur_max"):
                    r["dur"] = int(self.cat[r["k"]]["dur_max"])
            born = self.touch(owner) if (self.touch and not fp.exists() and not is_place(owner)) else None
            if d.get("shop"):
                b["shop"] = json.loads(json.dumps(d["shop"]))
            self.boxes[owner] = b
            for r in b["rows"]:
                self.before[r["k"]] += int(r["n"])
            for r in born or []:              # 4.9 · born the first time someone touches them — then stored for good
                self._add(owner, r["k"], int(r["n"]), r.get("at") or "bag", {"i": r.get("i")})
                self.declared[r["k"]] += int(r["n"])
                self.journal.append(("touch", {"owner": owner, "k": r["k"], "n": int(r["n"])}))
            for k, n in _shop_restock(b, self.now):
                self._add(owner, k, n, "stock", {})
                self.declared[k] += n
                self.journal.append(("restock", {"owner": owner, "k": k, "n": n}))
                self.dirty.add(owner)
            if b.get("shop") and d.get("shop") != b["shop"]:
                self.dirty.add(owner)
        return self.boxes[owner]

    def fork(self):
        """An independent copy — the plan checker simulates each path's labels on its own fork."""
        other = Ledger.__new__(Ledger)
        other.__dict__ = json.loads(json.dumps({k: v for k, v in self.__dict__.items()
                                                if k not in ("db", "before", "declared", "dirty", "race_of", "touch", "journal", "born")}))
        other.db, other.race_of, other.touch = self.db, self.race_of, self.touch
        other.before, other.declared, other.dirty = Counter(self.before), Counter(self.declared), set(self.dirty)
        other.journal, other.born = list(self.journal), [dict(x) for x in self.born]
        return other

    def mark(self, *owners) -> str:
        """An undo point for one label's several moves (a trade: goods one way, money the other). The owners
        it may touch are loaded first, so the totals counted at load are outside what `back` rewinds."""
        for o in owners:
            self.box(o)
        return json.dumps({"boxes": self.boxes, "declared": dict(self.declared), "journal": self.journal,
                           "born": self.born, "cat": self.cat, "seq": self.seq, "dirty": sorted(self.dirty)})

    def back(self, m: str):
        d = json.loads(m)
        self.boxes, self.journal, self.born, self.cat, self.seq = d["boxes"], [tuple(x) for x in d["journal"]], d["born"], d["cat"], d["seq"]
        self.declared, self.dirty = Counter(d["declared"]), set(d["dirty"])

    # reading ------------------------------------------------------------------------------------
    def kind(self, what: str) -> dict | None:
        return self.cat.get(kind_of(what))

    def name(self, what: str, owner: str = None) -> str:
        if is_piece(what) and owner:
            r = next((x for x in self.box(owner)["rows"] if x.get("i") == what), None)
            if r and r.get("name"):
                return r["name"]
        k = self.kind(what)
        return (k or {}).get("name") or kind_of(what)

    def rows(self, owner: str, what: str, at=None) -> list:
        out = []
        for r in self.box(owner)["rows"]:
            if is_piece(what):
                if r.get("i") != what:
                    continue
            elif r["k"] != what:
                continue
            if at is not None and (r["at"] not in at if isinstance(at, (list, tuple, set)) else r["at"] != at):
                continue
            out.append(r)
        return out

    def count(self, owner: str, what: str, at=None) -> int:
        return sum(int(r["n"]) for r in self.rows(owner, what, at))

    def money(self, owner: str) -> int:
        return self.count(owner, economy()["money"]["id"])

    def weight(self, owner: str) -> Fraction:
        tot = Fraction(0)
        for r in self.box(owner)["rows"]:
            if r["at"] == "stock":
                continue
            tot += Fraction(str((self.cat.get(r["k"]) or {}).get("kg", 0))) * int(r["n"])
        return tot

    def capacity(self, owner: str):
        if is_place(owner) or self.box(owner).get("shop"):
            return None                      # a place, or a shop's goods (a stall is not carried)
        from .bodies import rules
        from . import skills as SK
        c = (rules().registry.races.get(self.race_of(owner)) or {}).get("carry")
        if not c:
            return None
        s = SK.base_stats(self.db, owner).get("str", 0)
        return Fraction(max(int(c["min"]), min(int(c["max"]), int(c["base"]) + int(c["per_str"]) * int(s))))

    # writing (in memory) ------------------------------------------------------------------------
    def _new_piece_id(self, k: str) -> str:
        while True:
            self.seq += 1
            pid = f"{k}@{self.turn}.{self.seq}"
            if not any(r.get("i") == pid for b in self.boxes.values() for r in b["rows"]):
                return pid

    def _add(self, owner, k, n, at, meta):
        box = self.box(owner)
        kind = self.cat.get(k) or {}
        if kind.get("stack", True) and not meta.get("i"):
            r = next((x for x in box["rows"] if x["k"] == k and x["at"] == at and not x.get("i")), None)
            if r:
                r["n"] = int(r["n"]) + int(n)
            else:
                box["rows"].append({"k": k, "n": int(n), "at": at})
        else:
            for _ in range(int(n)):
                row = {"k": k, "n": 1, "at": at, "i": meta.get("i") or self._new_piece_id(k)}
                for f in ("name", "dur", "broken"):
                    if meta.get(f) is not None:
                        row[f] = meta[f]
                if "dur" not in row and kind.get("dur_max"):
                    row["dur"] = int(kind["dur_max"])
                box["rows"].append(row)
                meta = {}
        self.dirty.add(owner)

    def _take(self, owner, what, n, prefer=None, only=None) -> list:
        """Remove n of `what` from owner; stock first for a shop, else bag, then hands, then worn.
        → the removed rows (pieces keep their identity). Refuse('missing') when there are fewer."""
        n = int(n)
        if n <= 0:
            raise Refuse("missing", thing=self.name(what, owner))
        if self.count(owner, what, only) < n:
            raise Refuse("missing", thing=self.name(what, owner), have=self.count(owner, what, only))
        order = prefer or ("stock", "bag", "here", "hand:L", "hand:R", "hand:LR")
        rows = sorted(self.rows(owner, what, only), key=lambda r: (order.index(r["at"]) if r["at"] in order else len(order)))
        out, left = [], n
        box = self.box(owner)
        for r in rows:
            if left == 0:
                break
            if r.get("i"):
                box["rows"].remove(r)
                out.append(dict(r))
                left -= 1
            else:
                q = min(left, int(r["n"]))
                r["n"] = int(r["n"]) - q
                out.append({"k": r["k"], "n": q, "at": r["at"]})
                if r["n"] == 0:
                    box["rows"].remove(r)
                left -= q
        self.dirty.add(owner)
        return out

    def _check_weight(self, owner, rows):
        cap = self.capacity(owner)
        if cap is None:
            return
        add = sum((Fraction(str((self.cat.get(r["k"]) or {}).get("kg", 0))) * int(r["n"]) for r in rows), Fraction(0))
        if add and self.weight(owner) + add > cap:
            raise Refuse("weight", thing=self.name(rows[0].get("i") or rows[0]["k"]))

    def _land(self, dst, rows, at):
        for r in rows:
            meta = {f: r.get(f) for f in ("i", "name", "dur", "broken")}
            self._add(dst, r["k"], r["n"], at, meta)

    def default_at(self, owner, k: str = None):
        """Where a thing lands: on the floor of a place · into a shop's goods (it is resold from there) · the bag.
        Money is never goods: a coin paid to a shop goes to its purse (4-i run a: Marta's stock listed "money ×6
        @5" — the shop was selling the coins it had just been paid)."""
        if is_place(owner):
            return "here" if k != economy()["money"]["id"] else "bag"
        if k == economy()["money"]["id"]:
            return "bag"
        return "stock" if self.box(owner).get("shop") else "bag"

    def move(self, src: str, dst: str, what: str, n: int = 1, *, why: str = "move", only=None) -> list:
        """only: the places in src the thing may come from (a pick-up from a place = what lies there, not a stall's goods)."""
        m = self.mark(src, dst)
        try:
            rows = self._take(src, what, n, only=only)
            if not is_place(dst):
                self._check_weight(dst, rows)
            self._land(dst, rows, self.default_at(dst, kind_of(what)))
        except Refuse:
            self.back(m)
            raise
        self.journal.append((why, {"from": src, "to": dst, "what": what, "n": int(n)}))
        return rows

    KIT_USES = 5             # PLOTFIX 12-26 · dressings one kit holds

    @staticmethod
    def is_kit(kind) -> bool:
        """One thing that holds several supplies (a first-aid kit: bandage + antiseptic). Any dressing is cloth too: that does not count."""
        return len([t for t in (kind or {}).get("tags") or [] if t.startswith("supply:") and t != "supply:cloth"]) >= 2

    def _from_kit(self, owner, what, n, why) -> bool:
        """Live ติดเกาะ 2 T6: one bandaged ankle and the whole kit was gone, "the rest" with it. A kit is opened KIT_USES times;
        the row remembers how often. True = taken out of a kit that still has some left."""
        if n != 1 or why not in ("use", "treat") or not self.is_kit(self.kind(what)):
            return False
        r = next((x for x in self.rows(owner, what) if not x.get("i")), None)
        if r is None:
            return False
        used = int(r.get("used") or 0) + 1
        self.dirty.add(owner)
        if used >= self.KIT_USES:
            r.pop("used", None)
            return False
        r["used"] = used
        self.journal.append((why, {"owner": owner, "what": what, "n": 0, "used": used}))
        return True

    def consume(self, owner: str, what: str, n: int = 1, *, why: str = "use"):
        if self._from_kit(owner, what, n, why):
            return []
        rows = self._take(owner, what, n, prefer=("hand:L", "hand:R", "hand:LR", "bag", "stock", "here"))
        for r in rows:
            self.declared[r["k"]] -= int(r["n"])
        self.journal.append((why, {"owner": owner, "what": what, "n": int(n)}))
        return rows

    def create(self, owner: str, k: str, n: int = 1, *, at=None, why: str = "create", **meta):
        if k not in self.cat:
            raise LedgerError(f"create of unknown kind {k!r}")
        self._add(owner, k, n, at or self.default_at(owner), meta)
        self.declared[k] += int(n)
        self.journal.append((why, {"owner": owner, "k": k, "n": int(n)}))

    def wear_down(self, owner: str, what: str, by: int = None):
        """4.2 · a tool used once loses `wear_per_use` durability; at 0 it is broken (kept, not gone)."""
        by = economy()["wear_per_use"] if by is None else by
        r = next((x for x in self.rows(owner, what) if x.get("i")), None)
        if r is None or r.get("dur") is None:
            return None
        r["dur"] = max(0, int(r["dur"]) - int(by))
        if r["dur"] == 0:
            r["broken"] = True
        self.dirty.add(owner)
        return r

    def relocate(self, owner: str, what: str, at: str):
        """Equip / unequip within one container (validated by the caller)."""
        rows = self._take(owner, what, 1, prefer=("bag", "hand:L", "hand:R", "hand:LR") + tuple(
            x["at"] for x in self.box(owner)["rows"] if x["at"].startswith("wear:")))
        self._land(owner, rows, at)
        self.journal.append(("relocate", {"owner": owner, "what": what, "at": at}))

    @staticmethod
    def is_water(kind) -> bool:
        return "supply:water" in ((kind or {}).get("tags") or [])

    def leftover(self, kid: str, name: str, of: dict, was: str, by_turn: int):
        """The empty container `was` leaves: one kind per container, made the first time (not a found thing: no born cap)."""
        if kid in self.cat:
            return
        k = {"id": kid, "name": name[:60], "cat": of.get("cat"), "price_tier": of.get("price_tier"), "kg": 0.05, "stack": True,
             "tags": [f"empty:{was}"], "src": "born", "turn": int(by_turn)}
        self.cat[kid] = k
        self.born.append(k)

    def born_kind(self, kid: str, new: dict, by_turn: int) -> dict:
        eco = economy()
        if not ID_RE.match(kid or ""):
            raise Refuse("missing", thing=kid)
        cat = new.get("cat")
        if cat not in eco["cats"] or new.get("price_tier") not in eco["price_tiers"]:
            raise Refuse("missing", thing=new.get("name") or kid)
        if len(self.born) >= eco["born_max_per_turn"]:
            raise Refuse("missing", thing=new.get("name") or kid)
        k = {"id": kid, "name": str(new.get("name") or kid)[:40], "cat": cat, "price_tier": new["price_tier"],
             "kg": eco["born_kg"].get(cat, 0.5), "stack": cat not in eco["born_pieces"], "tags": [], "src": "born",
             "turn": int(by_turn)}
        self.cat[kid] = k
        self.born.append(k)
        return k

    # the one write ------------------------------------------------------------------------------
    def totals(self) -> Counter:
        c = Counter()
        for b in self.boxes.values():
            for r in b["rows"]:
                c[r["k"]] += int(r["n"])
        return c

    def check(self):
        after = self.totals()
        for k in set(after) | set(self.before) | set(self.declared):
            if after[k] - self.before[k] != self.declared[k]:
                raise LedgerError(f"{k}: {self.before[k]} → {after[k]} but declared {self.declared[k]:+d}")

    def flush(self):
        self.check()
        for owner in sorted(self.dirty):
            b = self.boxes[owner]
            obj = {"rows": [r for r in b["rows"] if int(r["n"]) > 0]}
            if b.get("shop"):
                obj["shop"] = b["shop"]
            write(box_fp(self.db, owner), obj)
        if self.born:
            fp = self.db / "World" / "catalog" / "born.json"
            cur = read(fp, {}) or {}
            have = {k["id"] for k in cur.get("items") or []}
            write(fp, {"items": list(cur.get("items") or []) + [k for k in self.born if k["id"] not in have]})
            log_born(self.db, [{"what": "item", "id": k["id"], "name": k["name"], "cat": k["cat"], "turn": k["turn"]}
                               for k in self.born])
        self.dirty = set()


def touch_rows(card: dict, seed: str, aid: str, cat: dict) -> list:
    """4.9 · what a person nobody stored yet carries, the first time the story reaches into their pockets — from
    their card (`carry`: authored things · `purse`: [lo, hi] money) with a die from hash(seed, actor): the same
    person always turns out to carry the same purse. Phase 5 adds the job profile as a third source."""
    import hashlib
    rows = []
    for r in (card or {}).get("carry") or []:
        if r.get("k") in cat:
            rows.append({"k": r["k"], "n": int(r.get("n", 1)), "at": r.get("at") or "bag"})
    purse = (card or {}).get("purse")
    if purse is None and (card or {}).get("_job"):     # 5D.3 · an extra with a job and no authored purse: the job's status
        from .jobs import purse as job_purse
        purse = job_purse(card["_job"])
    if isinstance(purse, (list, tuple)) and len(purse) == 2:
        lo, hi = int(purse[0]), int(purse[1])
        u = int.from_bytes(hashlib.sha256(f"{seed}|purse|{aid}".encode("utf-8")).digest()[:8], "big")
        n = lo + u % (max(0, hi - lo) + 1)
        if n:
            rows.append({"k": economy()["money"]["id"], "n": n, "at": "bag"})
    return rows


def log_born(db, entries):
    """4.2 ⭐ · everything the story created gets a line the author reviews later (phase 8 has the page)."""
    if not entries:
        return
    fp = Path(db) / "World" / "born_during_play.json"
    cur = read(fp, {}) or {}
    write(fp, {"born": list(cur.get("born") or []) + list(entries)})


# ── wearing and holding (plan 4.2 slots · body as a ceiling) ────────────────────────────────────
def wear_table(race: str = "human") -> dict:
    from .bodies import rules
    return (rules().registry.races.get(race) or {}).get("wear") or {}


def can_wear(db, owner: str, kind: dict, slot: str, race: str = "human"):
    """→ None if it fits, else a short why. slot: a wear slot, or L / R / LR for the hands."""
    from . import body as B
    wt = wear_table(race)
    bd = B.load(db, owner)
    if slot in ("L", "R", "LR"):
        if "two_hands" in (kind.get("tags") or []) and slot != "LR":
            return "needs both hands"
        caps = B.caps(bd["wounds"], bd["lost"], 0, race)
        for side in ("L", "R") if slot == "LR" else (slot,):
            f = (wt.get("hands") or {}).get(side, {}).get("grasp")
            if f and caps.get(f, 100) <= 0:
                return f"cannot grip with the {side} hand"
        return None
    sl = (wt.get("slots") or {}).get(slot)
    if sl is None:
        return f"no wear slot {slot!r}"
    if slot not in (kind.get("slots") or []):
        return f"{kind.get('id')} is not worn on {slot}"
    parts = sl.get("needs_any") or []
    if parts and all(B.is_lost(bd, p, race) for p in parts):
        return f"the body has no {slot} for it"
    return None


def occupied(led: Ledger, owner: str, at: str) -> bool:
    if at.startswith("hand:"):
        sides = set(at[5:])
        return any(r["at"].startswith("hand:") and set(r["at"][5:]) & sides for r in led.box(owner)["rows"])
    return any(r["at"] == at for r in led.box(owner)["rows"])


# ── the words a model gets ──────────────────────────────────────────────────────────────────────
def row_words(led: Ledger, owner: str, r: dict, *, ids: bool) -> str:
    nm = r.get("name") or (led.cat.get(r["k"]) or {}).get("name") or r["k"]
    s = nm + (f" ×{r['n']}" if int(r["n"]) > 1 else "")
    if r.get("broken"):
        s += " (พัง)"
    elif r.get("dur") is not None and (led.cat.get(r["k"]) or {}).get("dur_max"):
        s += f" (สภาพ {int(r['dur'])}/{int(led.cat[r['k']]['dur_max'])})" if ids else ""
    if r["at"].startswith("wear:"):                    # 10-16 DRESS · a worn thing that came off says so, to every model
        from .dress import item_off
        off = item_off(led.db, owner, r["at"][5:])
        if off:
            s += f" ({off})"
    if ids:
        s = f"{r.get('i') or r['k']}={s}"
    return s


AT_TH = {"bag": "กระเป๋า", "stock": "ของขาย", "here": "วางอยู่"}


def at_th(at: str, race: str = "human") -> str:
    if at.startswith("wear:"):
        return "สวม" + ((wear_table(race).get("slots") or {}).get(at[5:], {}).get("th", at[5:]))
    if at.startswith("hand:"):
        return {"L": "มือซ้าย", "R": "มือขวา", "LR": "สองมือ"}.get(at[5:], at)
    return AT_TH.get(at, at)


def holding_words(led: Ledger, owner: str, *, ids: bool, places=("hand:", "wear:")) -> dict:
    """{where_th: [words]} for the rows whose `at` starts with one of `places`."""
    out = {}
    for r in led.box(owner)["rows"]:
        if r["k"] == economy()["money"]["id"]:
            continue
        if any(r["at"].startswith(p) for p in places):
            out.setdefault(at_th(r["at"]), []).append(row_words(led, owner, r, ids=ids))
    return out


def _with_job(save, aid) -> dict:
    from .jobs import job_of
    card = save.actors.get(aid) or {}
    job = job_of(save, aid)
    return dict(card, _job=job) if job else card


def ledger_for(save, now_min: int, turn: int) -> Ledger:
    """The ledger a turn uses on a Save: races from the cards, and the born-on-touch source (4.9)."""
    from .bodies import race_of
    seed = save.seed()
    led = Ledger(save.db, now_min, turn, race_of=lambda a: race_of(save.actors.get(a), save.db))
    led.touch = lambda a: touch_rows(_with_job(save, a), seed, a, led.cat) if a in save.actors else None
    return led
