"""Forecast reads for the Copilot (AI-03): totals only, from each queue's published forecast.

Everything starts from `Model.objects.for_user(user)`, so a role that may not read forecasts gets
nothing. No record id goes in or comes out.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings

from wfm.accounts.models import User

from .models import ForecastInterval, ForecastStatus, ForecastVersion


@dataclass(frozen=True, slots=True)
class QueueDemand:
    queue: str
    calls: float  # expected calls across the range
    by_day: dict[date, float]  # every day of the range the forecast reaches
    peak_day: date | None
    peak_slot: str | None  # "10:30", the busiest half-hour of the range
    peak_calls: float | None


def expected_calls(user: User, first: date, last: date) -> list[QueueDemand]:
    """Expected calls per queue from its published forecast, for the days `first` to `last`
    (Johannesburg). A queue whose published forecast does not reach those days is left out, so
    "no forecast" is never reported as "no calls"."""
    zone = ZoneInfo(settings.TIME_ZONE)
    start = datetime.combine(first, time.min, tzinfo=zone)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone)
    versions = (
        ForecastVersion.objects.for_user(user)
        .filter(status=ForecastStatus.PUBLISHED)
        .select_related("queue")
    )
    found: list[QueueDemand] = []
    for version in versions:
        by_day: dict[date, float] = defaultdict(float)
        peak: tuple[float, date, str] | None = None
        for interval in ForecastInterval.objects.for_user(user).filter(
            version=version, interval_start__gte=start, interval_start__lt=end
        ):
            local = interval.interval_start.astimezone(zone)
            by_day[local.date()] += interval.volume
            if peak is None or interval.volume > peak[0]:
                peak = (interval.volume, local.date(), f"{local:%H:%M}")
        if not by_day:
            continue
        found.append(
            QueueDemand(
                queue=version.queue.name,
                calls=sum(by_day.values()),
                by_day=dict(sorted(by_day.items())),
                peak_day=peak[1] if peak else None,
                peak_slot=peak[2] if peak else None,
                peak_calls=peak[0] if peak else None,
            )
        )
    found.sort(key=lambda d: (-d.calls, d.queue))
    return found
