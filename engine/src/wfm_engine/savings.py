"""Paid idle time, shortfall closed by borrowing, and disclosure control (COST-01, ADR 0006).

Pure: no Django, no clock, no I/O. Money is Decimal, summed unrounded; `rands` rounds half up to
the cent and `round_to` to a coarser step for executives.

Every half-hour compares people ON THE PHONES with the agents the forecast needs on the phones
(before shrinkage), so breaks are not counted twice.

- **Idle**: people on the phones beyond the need.
- **Closed by borrowing**: borrowed people (a shift lent from another queue for the day) who cover
  part of the need the queue's own people leave uncovered. It is MEASURED in person-half-hours.
  Its value is given as a range: at the ordinary rate (the borrowed time was paid anyway, and the
  lending queue could spare it: a firm lower bound) and at the overtime rate of the day (what the
  same cover would have cost as overtime: a ceiling, since the alternative is often running short).

Both are priced at ONE organisation-wide blended rate, never at the rates of the people in a
half-hour or a queue, so no figure can be divided back into one person's pay.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Hashable, Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

HALF_HOUR = Decimal("0.5")
CENT = Decimal("0.01")


# --- counting --------------------------------------------------------------------------------


def idle(on_phone: int, required: int | None) -> int:
    """People on the phones beyond the need; 0 when the need is unknown."""
    if required is None:
        return 0
    return max(0, on_phone - required)


def filled_by_borrowing(on_phone: int, borrowed: int, required: int | None) -> int:
    """How many of the borrowed people cover need the queue's own people leave uncovered."""
    if required is None or borrowed <= 0:
        return 0
    if borrowed > on_phone:
        raise ValueError("more people borrowed than on the phones")
    own = on_phone - borrowed
    return max(0, min(borrowed, required - own))


@dataclass(frozen=True, slots=True)
class SlotCount:
    on_phone: int
    borrowed: int  # of those on the phones, how many are on a lent shift
    required: int | None  # agents needed on the phones; None: no published forecast reaches it
    day_kind: str  # weekday, sunday or holiday (wfm_engine.overtime.day_kind)


@dataclass(slots=True)
class Counts:
    known_slots: int = 0  # half-hours with a known need
    idle_slots: int = 0  # idle person-half-hours
    closed_slots: Counter[str] = field(default_factory=Counter)  # by kind of day

    def add(self, other: Counts) -> None:
        self.known_slots += other.known_slots
        self.idle_slots += other.idle_slots
        self.closed_slots.update(other.closed_slots)

    @property
    def closed_total(self) -> int:
        return sum(self.closed_slots.values())


def count(slots: Iterable[SlotCount]) -> Counts:
    out = Counts()
    for s in slots:
        if s.required is None:
            continue
        out.known_slots += 1
        out.idle_slots += idle(s.on_phone, s.required)
        filled = filled_by_borrowing(s.on_phone, s.borrowed, s.required)
        if filled:
            out.closed_slots[s.day_kind] += filled
    return out


# --- pricing ---------------------------------------------------------------------------------


def value(slots: int, hourly_rate: Decimal) -> Decimal:
    """Person-half-hours at an hourly rate, unrounded."""
    return hourly_rate * HALF_HOUR * slots


def overtime_value(
    closed_by_kind: Mapping[str, int], hourly_rate: Decimal, multipliers: Mapping[str, Decimal]
) -> Decimal:
    """Person-half-hours by kind of day at the overtime multiplier of that kind, unrounded."""
    return sum(
        (value(n, hourly_rate * multipliers[kind]) for kind, n in closed_by_kind.items()),
        Decimal(0),
    )


def rands(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def round_to(amount: Decimal, step: Decimal) -> Decimal:
    """Round half up to a multiple of `step` (for example R1,000), so a change of one person's
    pay between two figures is blurred."""
    if step <= 0:
        raise ValueError("the rounding step must be above zero")
    return (amount / step).quantize(Decimal(1), rounding=ROUND_HALF_UP) * step


# --- disclosure control (ADR 0006) -----------------------------------------------------------


def disclosable[P: Hashable](
    contributions: Mapping[P, Decimal], *, min_people: int, max_share_pct: Decimal
) -> bool:
    """True when a total of these per-person amounts may be shown: at least `min_people` people
    put something into it, and nobody puts in more than `max_share_pct` of it."""
    amounts = [a for a in contributions.values() if a > 0]
    if len(amounts) < min_people:
        return False
    total = sum(amounts, Decimal(0))
    return max(amounts) * 100 <= max_share_pct * total


def blended_rate[P: Hashable](
    rates: Mapping[P, Decimal], *, min_people: int, max_share_pct: Decimal
) -> Decimal | None:
    """The plain average of the hourly rates, or None when the pool is too small or one rate
    dominates it (the average would then be close to that person's rate)."""
    if not disclosable(rates, min_people=min_people, max_share_pct=max_share_pct):
        return None
    return sum(rates.values(), Decimal(0)) / len(rates)


def _merge[P: Hashable](parts: Iterable[Mapping[P, Decimal]]) -> dict[P, Decimal]:
    pooled: dict[P, Decimal] = defaultdict(Decimal)
    for part in parts:
        for person, amount in part.items():
            pooled[person] += amount
    return dict(pooled)


def withheld[K: Hashable, P: Hashable](
    rows: Mapping[K, Mapping[P, Decimal]], *, min_people: int, max_share_pct: Decimal
) -> set[K]:
    """The rows of a breakdown that must not be shown, with complementary suppression: a row
    fails on its own, and then, while exactly one row is withheld or the withheld rows together
    would still fail, the next smallest row is withheld too, so the total less the rows shown
    cannot give a hidden row back."""

    def passes(people: Mapping[P, Decimal]) -> bool:
        return disclosable(people, min_people=min_people, max_share_pct=max_share_pct)

    hidden = {k for k, people in rows.items() if not passes(people)}
    while hidden and len(hidden) < len(rows):
        together = _merge(rows[k] for k in hidden)
        if len(hidden) >= 2 and passes(together):
            break
        shown = sorted(
            (k for k in rows if k not in hidden),
            key=lambda k: (len(rows[k]), sum(rows[k].values(), Decimal(0)), str(k)),
        )
        hidden.add(shown[0])
    return hidden


def total_disclosable[K: Hashable, P: Hashable](
    rows: Mapping[K, Mapping[P, Decimal]], *, min_people: int, max_share_pct: Decimal
) -> bool:
    return disclosable(_merge(rows.values()), min_people=min_people, max_share_pct=max_share_pct)


def per_person[P: Hashable](amounts: Iterable[tuple[P, Decimal]]) -> dict[P, Decimal]:
    """Sum (person, amount) pairs per person."""
    out: dict[P, Decimal] = defaultdict(Decimal)
    for person, amount in amounts:
        out[person] += amount
    return dict(out)


def as_rows[K: Hashable, P: Hashable](
    amounts: Iterable[tuple[K, P, Decimal]],
) -> dict[K, dict[P, Decimal]]:
    """(row, person, amount) triples into per-row, per-person sums."""
    out: dict[K, dict[P, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    for row, person, amount in amounts:
        out[row][person] += amount
    return {k: dict(v) for k, v in out.items()}
