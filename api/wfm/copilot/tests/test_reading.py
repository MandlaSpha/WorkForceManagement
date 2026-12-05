"""How the rule-based answerer reads times and periods from a question. Pure functions: no
database, no clock (today is passed in)."""

from __future__ import annotations

from datetime import date

import pytest

from wfm.copilot.adapter import past_range, time_of

WED = date(2026, 12, 2)  # a Wednesday


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("how many agents do we need at 10:00 tomorrow", "10:00"),
        ("how many do we need at 10:30", "10:30"),
        ("how many people do we need at 2pm on tuesday", "14:00"),
        ("staff needed at 9am", "09:00"),
        ("how many agents do we need at 14h", "14:00"),
        ("how many agents do we need at 12am", "00:00"),
        ("how many do we need at 10", "10:00"),
    ],
)
def test_a_time_is_read_as_the_half_hour_it_names(question: str, expected: str) -> None:
    assert time_of(question) == expected


@pytest.mark.parametrize(
    "question",
    [
        "how many agents do we need tomorrow",
        "do we need 3 agents on monday",  # a count, not 03:00
        "how many agents do we need on 2026-12-08",  # a date, not a time
        "need at 25:00",  # not a time of day
    ],
)
def test_a_number_that_is_not_a_time_is_not_read_as_one(question: str) -> None:
    # Failure caught: "3 agents" read as 03:00, so the answer was about the middle of the night.
    assert time_of(question) is None


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("what was our service level", (date(2026, 11, 25), date(2026, 12, 1))),  # last 7 days
        ("service level yesterday", (date(2026, 12, 1), date(2026, 12, 1))),
        ("service level last week", (date(2026, 11, 23), date(2026, 11, 29))),
        ("service level this week", (date(2026, 11, 30), date(2026, 12, 2))),
        ("abandon rate last month", (date(2026, 11, 1), date(2026, 11, 30))),
        ("abandon rate this month", (date(2026, 12, 1), date(2026, 12, 2))),
        ("aht on 2026-11-17", (date(2026, 11, 17), date(2026, 11, 17))),
    ],
)
def test_a_period_for_measured_figures_is_one_that_has_happened(
    question: str, expected: tuple[date, date]
) -> None:
    assert past_range(question, WED) == expected


def test_a_weekday_for_measured_figures_is_the_last_one_not_the_next() -> None:
    # Failure caught: "service level on Monday" asked on a Wednesday looked at next Monday, which
    # has no calls yet.
    assert past_range("service level on monday", WED) == (date(2026, 11, 30), date(2026, 11, 30))
    assert past_range("service level on wednesday", WED) == (WED, WED)
