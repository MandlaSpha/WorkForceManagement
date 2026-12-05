"""Paid idle time, shortfall closed by borrowing, and disclosure control (COST-01, ADR 0006)."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal

import pytest

from wfm_engine.savings import (
    SlotCount,
    as_rows,
    blended_rate,
    count,
    disclosable,
    filled_by_borrowing,
    idle,
    overtime_value,
    per_person,
    rands,
    round_to,
    total_disclosable,
    value,
    withheld,
)

MIN, SHARE = 5, Decimal(50)
MULTIPLIERS = {"weekday": Decimal("1.5"), "sunday": Decimal(2), "holiday": Decimal(2)}


def people(*amounts: int) -> dict[str, Decimal]:
    return {f"p{i}": Decimal(a) for i, a in enumerate(amounts)}


def test_idle_is_the_surplus_and_nothing_when_the_need_is_unknown() -> None:
    assert idle(5, 3) == 2
    assert idle(3, 5) == 0
    assert idle(4, None) == 0


def test_borrowed_people_count_only_where_they_cover_unmet_need() -> None:
    assert filled_by_borrowing(on_phone=5, borrowed=2, required=5) == 2  # both needed
    assert filled_by_borrowing(on_phone=5, borrowed=2, required=4) == 1  # one is spare
    assert filled_by_borrowing(on_phone=5, borrowed=2, required=3) == 0  # own people suffice
    assert filled_by_borrowing(on_phone=3, borrowed=1, required=6) == 1  # still short, all count
    assert filled_by_borrowing(on_phone=3, borrowed=1, required=None) == 0
    assert filled_by_borrowing(on_phone=3, borrowed=0, required=6) == 0
    with pytest.raises(ValueError, match="more people borrowed"):
        filled_by_borrowing(on_phone=1, borrowed=2, required=3)


def test_counts_skip_unknown_need_and_split_closed_time_by_kind_of_day() -> None:
    out = count(
        [
            SlotCount(on_phone=4, borrowed=0, required=2, day_kind="weekday"),  # 2 idle
            SlotCount(on_phone=3, borrowed=1, required=3, day_kind="weekday"),  # 1 closed
            SlotCount(on_phone=2, borrowed=2, required=2, day_kind="sunday"),  # 2 closed
            SlotCount(on_phone=9, borrowed=3, required=None, day_kind="weekday"),  # nothing
        ]
    )
    assert out.known_slots == 3
    assert out.idle_slots == 2
    assert out.closed_slots == Counter({"weekday": 1, "sunday": 2})
    assert out.closed_total == 3


def test_counts_add_up() -> None:
    a = count([SlotCount(3, 0, 1, "weekday")])
    a.add(count([SlotCount(2, 1, 2, "holiday")]))
    assert (a.known_slots, a.idle_slots, a.closed_total) == (2, 2, 1)


def test_value_is_half_an_hour_per_slot() -> None:
    assert value(3, Decimal(100)) == Decimal(150)


def test_overtime_value_uses_the_multiplier_of_each_kind_of_day() -> None:
    closed = Counter({"weekday": 2, "sunday": 1})
    # 2 x 0.5 h x R100 x 1.5 + 1 x 0.5 h x R100 x 2
    assert overtime_value(closed, Decimal(100), MULTIPLIERS) == Decimal(250)


def test_rounding() -> None:
    assert rands(Decimal("0.005")) == Decimal("0.01")
    assert round_to(Decimal(14_999), Decimal(10_000)) == Decimal(10_000)
    assert round_to(Decimal(15_000), Decimal(10_000)) == Decimal(20_000)
    assert round_to(Decimal(499), Decimal(1_000)) == Decimal(0)
    with pytest.raises(ValueError, match="above zero"):
        round_to(Decimal(1), Decimal(0))


def test_the_blended_rate_needs_a_big_enough_pool_with_nobody_dominating() -> None:
    assert blended_rate(people(100, 100, 100, 100), min_people=MIN, max_share_pct=SHARE) is None
    assert blended_rate(
        people(100, 100, 100, 100, 200), min_people=MIN, max_share_pct=SHARE
    ) == Decimal(120)
    # One rate is 71% of the pool: the average would be close to that person's rate.
    assert blended_rate(people(10, 10, 10, 10, 100), min_people=MIN, max_share_pct=SHARE) is None


def test_a_figure_needs_five_people_and_nobody_over_half() -> None:
    assert not disclosable(people(1, 1, 1, 1), min_people=MIN, max_share_pct=SHARE)
    assert disclosable(people(1, 1, 1, 1, 1), min_people=MIN, max_share_pct=SHARE)
    assert not disclosable(people(1, 1, 1, 1, 5), min_people=MIN, max_share_pct=SHARE)
    # Somebody who put nothing in is not a contributor.
    assert not disclosable(people(1, 1, 1, 1, 0, 0), min_people=MIN, max_share_pct=SHARE)


def test_one_withheld_row_takes_the_next_smallest_with_it() -> None:
    # The total less the rows shown would otherwise give the hidden row back.
    rows = {
        "big": people(1, 1, 1, 1, 1, 1, 1),
        "mid": people(1, 1, 1, 1, 1, 1),
        "small": people(1, 1, 1, 1, 1),
        "tiny": {"x": Decimal(1), "y": Decimal(1)},
    }
    assert withheld(rows, min_people=MIN, max_share_pct=SHARE) == {"tiny", "small"}


def test_two_withheld_rows_that_together_still_fail_take_a_third() -> None:
    rows = {
        "a": people(1, 1, 1, 1, 1, 1),
        "b": people(1, 1, 1, 1, 1),
        "c": {"x": Decimal(1)},
        "d": {"y": Decimal(1)},
    }
    # c and d together are two people, still under five, so b goes too.
    assert withheld(rows, min_people=MIN, max_share_pct=SHARE) == {"b", "c", "d"}


def test_nothing_is_withheld_when_every_row_passes() -> None:
    rows = {"a": people(1, 1, 1, 1, 1), "b": people(2, 2, 2, 2, 2)}
    assert withheld(rows, min_people=MIN, max_share_pct=SHARE) == set()


def test_everything_can_be_withheld() -> None:
    rows = {"a": {"x": Decimal(1)}, "b": {"y": Decimal(1)}}
    assert withheld(rows, min_people=MIN, max_share_pct=SHARE) == {"a", "b"}
    assert not total_disclosable(rows, min_people=MIN, max_share_pct=SHARE)


def test_the_total_counts_a_person_in_two_rows_once() -> None:
    rows = {
        "a": {"p1": Decimal(1), "p2": Decimal(1), "p3": Decimal(1)},
        "b": {"p1": Decimal(1), "p2": Decimal(1), "p3": Decimal(1)},
    }
    assert not total_disclosable(rows, min_people=MIN, max_share_pct=SHARE)  # three, not six


def test_grouping_helpers() -> None:
    pairs = [("p1", Decimal(1)), ("p1", Decimal(2)), ("p2", Decimal(5))]
    assert per_person(pairs) == {"p1": Decimal(3), "p2": Decimal(5)}
    triples = [("q", "p1", Decimal(1)), ("q", "p1", Decimal(1))]
    assert as_rows(triples) == {"q": {"p1": Decimal(2)}}
