from datetime import date
from decimal import Decimal
from typing import ClassVar

import pytest

from wfm_engine.leave import (
    Impact,
    Slot,
    balance,
    impact,
    overlaps,
    working_days,
    working_days_by_year,
)

D = date


class TestWorkingDays:
    def test_counts_monday_to_friday(self) -> None:
        assert working_days(D(2026, 5, 25), D(2026, 5, 29)) == 5  # Monday to Friday
        assert working_days(D(2026, 5, 25), D(2026, 6, 7)) == 10  # two weeks

    def test_weekends_alone_are_no_days(self) -> None:
        assert working_days(D(2026, 5, 30), D(2026, 5, 31)) == 0

    def test_a_single_day(self) -> None:
        assert working_days(D(2026, 5, 25), D(2026, 5, 25)) == 1
        assert working_days(D(2026, 5, 30), D(2026, 5, 30)) == 0

    def test_public_holidays_are_not_leave_days(self) -> None:
        # Freedom Day, Monday 27 April 2026, is a holiday: that week has four working days.
        assert working_days(D(2026, 4, 27), D(2026, 5, 1), holidays={D(2026, 4, 27)}) == 4

    def test_a_holiday_on_a_weekend_changes_nothing(self) -> None:
        assert working_days(D(2026, 5, 25), D(2026, 5, 31), holidays={D(2026, 5, 30)}) == 5

    def test_an_end_before_the_start_is_refused(self) -> None:
        with pytest.raises(ValueError, match="before"):
            working_days(D(2026, 5, 26), D(2026, 5, 25))

    def test_leave_across_new_year_is_split_between_the_years(self) -> None:
        # Mon 29 Dec 2025 to Fri 2 Jan 2026: 3 days in 2025 (Mon-Wed... Fri 2 Jan is 2026).
        # 29, 30, 31 Dec are Mon, Tue, Wed; 1 Jan is a holiday; 2 Jan is a Friday.
        by_year = working_days_by_year(D(2025, 12, 29), D(2026, 1, 2), holidays={D(2026, 1, 1)})
        assert by_year == {2025: 3, 2026: 1}


class TestOverlaps:
    def test_ranges_that_share_a_day_overlap_including_the_ends(self) -> None:
        assert overlaps((D(2026, 5, 1), D(2026, 5, 5)), (D(2026, 5, 5), D(2026, 5, 9)))
        assert overlaps((D(2026, 5, 1), D(2026, 5, 9)), (D(2026, 5, 3), D(2026, 5, 4)))

    def test_ranges_that_only_touch_in_time_do_not(self) -> None:
        assert not overlaps((D(2026, 5, 1), D(2026, 5, 4)), (D(2026, 5, 5), D(2026, 5, 9)))


class TestBalance:
    def test_available_is_the_entitlement_less_taken_and_pending(self) -> None:
        b = balance(Decimal(15), Decimal(5), Decimal(3))
        assert b.available == Decimal(7)
        assert not b.exceeded

    def test_using_exactly_the_entitlement_is_not_exceeding_it(self) -> None:
        assert not balance(Decimal(15), Decimal(10), Decimal(5)).exceeded

    def test_one_more_than_the_entitlement_is_exceeding_it(self) -> None:
        assert balance(Decimal(15), Decimal(10), Decimal(6)).exceeded

    def test_no_limit_means_nothing_to_exceed(self) -> None:
        b = balance(None, Decimal(40), Decimal(0))
        assert (b.available, b.exceeded) == (None, False)


class TestCoverageImpact:
    """Three half-hours of a shift on the leave days:
    A  4 scheduled, 4 required   covered with none to spare: would become short
    B  5 scheduled, 4 required   one to spare: stays covered
    C  2 scheduled, 4 required   already short: made shorter
    D  3 scheduled, no known requirement: counted, not judged
    """

    slots = (Slot(4, 4), Slot(5, 4), Slot(2, 4), Slot(3, None))

    def test_the_figures(self) -> None:
        assert impact(1, self.slots) == Impact(
            shifts=1, hours=2.0, intervals=4, newly_under=1, already_under=1, unknown=1
        )

    def test_a_spare_person_absorbs_the_leave(self) -> None:
        result = impact(1, [Slot(5, 4)])
        assert (result.newly_under, result.already_under) == (0, 0)

    def test_no_shifts_means_no_impact(self) -> None:
        assert impact(0, []) == Impact(0, 0.0, 0, 0, 0, 0)


class TestConcurrentLeave:
    """Monday 25 to Wednesday 27 May 2026; limit 2 people away at once."""

    DAYS: ClassVar[list[date]] = [date(2026, 5, 25), date(2026, 5, 26), date(2026, 5, 27)]

    def test_working_day_list_leaves_out_weekends_and_holidays(self) -> None:
        from wfm_engine.leave import working_day_list

        # Fri 1 May (Workers' Day) to Wed 6 May: Mon 4, Tue 5, Wed 6 are the working days.
        assert working_day_list(date(2026, 5, 1), date(2026, 5, 6), {date(2026, 5, 1)}) == [
            date(2026, 5, 4),
            date(2026, 5, 5),
            date(2026, 5, 6),
        ]

    def test_no_limit_never_blocks(self) -> None:
        from wfm_engine.leave import first_day_over_limit

        assert first_day_over_limit(self.DAYS, {self.DAYS[0]: 99}, None) is None

    def test_a_day_with_the_limit_already_away_is_the_first_to_block(self) -> None:
        from wfm_engine.leave import first_day_over_limit

        away = {self.DAYS[0]: 1, self.DAYS[1]: 2, self.DAYS[2]: 2}
        # Tuesday already has 2 away: a third would pass the limit of 2.
        assert first_day_over_limit(self.DAYS, away, 2) == self.DAYS[1]

    def test_one_below_the_limit_is_allowed_and_a_limit_of_one_means_nobody_else(self) -> None:
        from wfm_engine.leave import first_day_over_limit

        assert first_day_over_limit(self.DAYS, {self.DAYS[0]: 1}, 2) is None
        assert first_day_over_limit(self.DAYS, {self.DAYS[0]: 1}, 1) == self.DAYS[0]

    def test_days_nobody_is_away_on_are_free(self) -> None:
        from wfm_engine.leave import first_day_over_limit

        assert first_day_over_limit(self.DAYS, {}, 1) is None


def test_unused_days_are_carried_up_to_the_cap_and_never_for_no_limit() -> None:
    from wfm_engine.leave import balance, carried_over

    assert carried_over(Decimal(15), Decimal(7), Decimal(5)) == Decimal(5)
    assert carried_over(Decimal(15), Decimal(12), Decimal(5)) == Decimal(3)
    assert carried_over(Decimal(15), Decimal(20), Decimal(5)) == Decimal(
        0
    )  # overdrawn last year: nothing, never negative
    assert carried_over(Decimal(15), Decimal(0), Decimal(0)) == Decimal(0)  # not allowed
    assert carried_over(None, Decimal(0), Decimal(5)) == Decimal(0)  # no limit: nothing to carry
    assert balance(Decimal(15), Decimal(2), Decimal(1), Decimal(5)).available == Decimal(17)
    assert balance(None, Decimal(2), Decimal(1), Decimal(5)).available is None


def test_half_of_a_shift_gives_the_odd_half_hour_to_the_second_half() -> None:
    # Failure caught: an odd shift losing or double-counting its middle half-hour.
    from wfm_engine.leave import half_of_shift

    assert half_of_shift(17, second_half=False) == (0, 8)
    assert half_of_shift(17, second_half=True) == (8, 9)
    assert half_of_shift(16, second_half=True) == (8, 8)
    assert half_of_shift(1, second_half=False) == (0, 0)
    with pytest.raises(ValueError, match="at least one"):
        half_of_shift(0, second_half=False)
