"""Shrinkage from actuals (SHR-01): the share of contracted hours people were away for approved
leave or, inside a published shift, off the phones for training, a meeting, coaching or other
planned work. Breaks and lunch are part of a shift, not shrinkage. Pure functions: no Django, no
clock, no I/O. Working days and activity hours are counted by the caller.

Only planned shrinkage is measured; unplanned (absence, lateness) needs an attendance feed and is
never guessed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

WORKING_DAYS_PER_WEEK = Decimal(5)
_TENTH = Decimal("0.1")


@dataclass(frozen=True)
class Person:
    weekly_hours: Decimal
    employed_days: int  # working days in the period on which they were employed
    away_days: int | Decimal  # of those, working days on approved leave (half days count 0.5)
    # Hours off the phones inside published shifts, by reason ("training", "meeting", ...).
    activity_hours: Mapping[str, Decimal] = field(default_factory=dict)


@dataclass(frozen=True)
class Summary:
    people: int
    contracted_hours: Decimal
    away_hours: Decimal  # leave and activities together
    planned_pct: Decimal | None  # None: nobody had any contracted hours, so there is no share
    leave_hours: Decimal = Decimal(0)
    # Activity hours by reason, only reasons that occurred, in name order.
    activity_hours: Mapping[str, Decimal] = field(default_factory=dict)


def summarise(people: Iterable[Person]) -> Summary:
    contracted = Decimal(0)
    leave = Decimal(0)
    activities: dict[str, Decimal] = {}
    count = 0
    for person in people:
        if person.away_days > person.employed_days:
            raise ValueError("away days exceed employed days")
        per_day = person.weekly_hours / WORKING_DAYS_PER_WEEK
        contracted += per_day * person.employed_days
        leave += per_day * person.away_days
        for reason, hours in person.activity_hours.items():
            if hours < 0:
                raise ValueError("activity hours cannot be negative")
            activities[reason] = activities.get(reason, Decimal(0)) + hours
        count += 1
    away = leave + sum(activities.values(), Decimal(0))
    pct = (away * 100 / contracted).quantize(_TENTH, ROUND_HALF_UP) if contracted > 0 else None
    by_reason = {r: activities[r] for r in sorted(activities) if activities[r] > 0}
    return Summary(count, contracted, away, pct, leave, by_reason)
