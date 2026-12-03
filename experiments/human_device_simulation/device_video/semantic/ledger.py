"""The contents ledger (ACTION_SPACE.md Sec. 11, coffee station 2026-10-18): what every container holds, by substance, with a
capacity and flags (tamped, locked, puck, crema, foamed). Amounts are grams for solids (beans, grounds, ice) and millilitres
for liquids; one unit per container. Transfers are capped by what the source holds and by the room in the destination and
report what moved; an empty source or a full destination is a LedgerError (the family turns it into a refusal)."""

SUBSTANCE_WORDS = {"beans": "beans", "grounds": "grounds", "water": "water", "espresso": "espresso", "hot_water": "hot water",
                   "milk": "milk", "ice": "ice", "puck": "spent pucks", "tablet": "cleaning tablets", "descaler": "descaler",
                   "detergent": "cleaning powder"}   # tablet / descaler: plan 2 Task 4; detergent: allen_espresso_room (the Linea's cleaning powder)
FLAG_WORDS = {"tamped": "tamped", "locked": "locked in", "puck": "a spent puck", "crema": "with crema", "foamed": "foamed"}


class LedgerError(ValueError):
    """A transfer that cannot happen: the source holds none of the substance, or the destination is full."""


class Ledger:
    def __init__(self, spec):
        """spec: {cid: {"unit": "g"|"mL", "capacity": float, "start": {substance: amount}, "flags": {name: bool}}}."""
        self.unit = {cid: row["unit"] for cid, row in spec.items()}
        self.capacity = {cid: float(row["capacity"]) for cid, row in spec.items()}
        self.contents = {cid: {k: float(v) for k, v in (row.get("start") or {}).items() if float(v) > 0} for cid, row in spec.items()}
        self.flags = {cid: dict(row.get("flags") or {}) for cid, row in spec.items()}
        for cid, c in self.contents.items():
            for s in c:
                if s not in SUBSTANCE_WORDS:
                    raise KeyError(f"{cid}: unknown substance {s!r}")

    def has(self, cid):
        return cid in self.unit

    def _row(self, cid):
        if cid not in self.unit:
            raise KeyError(f"no container {cid!r} in the ledger")
        return self.contents[cid]

    def amount(self, cid, substance=None):
        c = self._row(cid)
        return float(c.get(substance, 0.0)) if substance else float(sum(c.values()))

    def total(self, cid):
        return self.amount(cid)

    def room(self, cid):
        return max(0.0, self.capacity[cid] - self.amount(cid))

    def add(self, cid, substance, amount):
        """Put `amount` of `substance` in; returns what fitted (capped by the room)."""
        c = self._row(cid)
        if substance not in SUBSTANCE_WORDS:
            raise KeyError(f"unknown substance {substance!r}")
        got = max(0.0, min(float(amount), self.room(cid)))
        if got > 0:
            c[substance] = c.get(substance, 0.0) + got
        return got

    def remove(self, cid, substance, amount):
        """Take `amount` of `substance` out; returns what was there to take (capped)."""
        c = self._row(cid)
        got = max(0.0, min(float(amount), c.get(substance, 0.0)))
        if got > 0:
            c[substance] -= got
            if c[substance] <= 1e-9:
                del c[substance]
        return got

    def transfer(self, src, dst, substance, amount):
        """Move up to `amount` of `substance` from src to dst; returns what moved. Raises LedgerError when src holds none of it
        or dst has no room."""
        if self.amount(src, substance) <= 0:
            raise LedgerError(f"{src} holds no {SUBSTANCE_WORDS.get(substance, substance)}")
        if self.room(dst) <= 0:
            raise LedgerError(f"{dst} is full")
        moved = min(float(amount), self.amount(src, substance), self.room(dst))
        self.remove(src, substance, moved)
        self.add(dst, substance, moved)
        return moved

    def flag(self, cid, name):
        self._row(cid)
        return bool(self.flags[cid].get(name, False))

    def set_flag(self, cid, name, value):
        self._row(cid)
        self.flags[cid][name] = bool(value)

    def apply(self, overrides):
        """A program's initial_state: {cid: {"contents": {substance: amount}, "flags": {name: bool}}}; unknown names raise."""
        for cid, row in (overrides or {}).items():
            self._row(cid)
            for s, v in (row.get("contents") or {}).items():
                if s not in SUBSTANCE_WORDS:
                    raise KeyError(f"{cid}: unknown substance {s!r}")
                if float(v) > self.capacity[cid]:
                    raise ValueError(f"{cid}: {v} exceeds its capacity {self.capacity[cid]}")
                if float(v) > 0:
                    self.contents[cid][s] = float(v)
                else:
                    self.contents[cid].pop(s, None)
            for f, v in (row.get("flags") or {}).items():
                if f not in self.flags[cid]:
                    raise KeyError(f"{cid}: unknown flag {f!r}")
                self.flags[cid][f] = bool(v)
            for k in row:
                if k not in ("contents", "flags"):
                    raise KeyError(f"{cid}: unknown field {k!r} (contents, flags)")

    def snapshot(self):
        return {cid: {"contents": {k: round(v, 3) for k, v in c.items()}, "flags": dict(self.flags[cid])} for cid, c in self.contents.items()}

    def words(self, cid):
        """"60 mL of espresso with crema", "18 g of grounds, tamped", "empty"."""
        c = self._row(cid)
        unit = self.unit[cid]
        if unit == "puck":
            n = c.get("puck", 0.0)
            return f"{n:.0f} spent puck{'s' if n != 1 else ''}" if n > 0 else "empty"
        parts = [(f"{v / 25:.0f} scoop{'s' if abs(v / 25 - 1) > 0.05 else ''} of ice" if s == "ice" else f"{_num(v)} {unit} of {SUBSTANCE_WORDS[s]}")
                 for s, v in c.items() if v > 0]
        text = " and ".join(parts) if parts else "empty"
        on = [f for f, v in self.flags[cid].items() if v]
        suffix = [FLAG_WORDS.get(f, f) for f in on]
        with_ = [w for w in suffix if w.startswith("with ")]
        plain = [w for w in suffix if not w.startswith("with ")]
        if with_:
            text += " " + " ".join(with_)
        if plain:
            text += ", " + ", ".join(plain)
        return text


def _num(v):
    return f"{v:.0f}" if abs(v - round(v)) < 0.05 else f"{v:.1f}"
