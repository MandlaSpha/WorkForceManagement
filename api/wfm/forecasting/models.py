"""Forecast versions and their intervals (requirements FC-01 to FC-03).

A version is one run of a forecast model (Prophet, or the baseline) for a queue and a range of
days, with the staffing requirement worked out from it. This app depends on `wfm.telephony`
(queues and the measured intervals) and never the other way round.
"""

from __future__ import annotations

import uuid
from typing import Any, Self

from django.db import models

from wfm.accounts.models import User
from wfm.core.scoping import ScopedQuerySet
from wfm.telephony.models import Queue

from .policy import READ_ROLES


class ForecastVersionQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self if user.role in READ_ROLES else self.none()

    def aggregate_for(self, user: Any, roles: frozenset[Any]) -> Self:
        """For a module that only ADDS UP requirements (cost and savings): the caller names the
        roles it allows, and passes no forecast on to them. Everyone else gets nothing."""
        return self if user.role in roles else self.none()


class ForecastStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    PUBLISHED = "published", "Published"
    ARCHIVED = "archived", "Archived"


class ForecastVersion(models.Model):
    """One run of the forecast for a queue and a range of days (FC-03). Exactly one version per
    queue is published at a time; publishing another archives it and keeps it as history."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    queue = models.ForeignKey(Queue, on_delete=models.PROTECT, related_name="forecasts")
    label = models.CharField(max_length=100, blank=True)
    status = models.CharField(
        max_length=10, choices=ForecastStatus.choices, default=ForecastStatus.DRAFT
    )
    method = models.CharField(max_length=40)
    # The settings this run used, so a version can always be explained later: weeks, decay and
    # the staffing assumptions, including whether they were still assumed defaults.
    params = models.JSONField(default=dict)
    date_from = models.DateField()
    date_to = models.DateField()
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    # clock_timestamp(), not now(): now() is the start of the transaction, so two versions made in
    # one transaction would tie and "newest first" would be a coin toss.
    created_at = models.DateTimeField(
        db_default=models.Func(function="clock_timestamp", output_field=models.DateTimeField())
    )
    published_at = models.DateTimeField(null=True, blank=True)

    objects = ForecastVersionQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["queue"],
                condition=models.Q(status="published"),
                name="forecasting_one_published_per_queue",
            ),
            models.CheckConstraint(
                condition=models.Q(date_to__gte=models.F("date_from")),
                name="forecasting_dates_ordered",
            ),
        ]
        ordering = ["-created_at"]

    def __str__(self) -> str:
        return f"{self.queue_id} {self.date_from}..{self.date_to} ({self.status})"


class ForecastIntervalQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self if user.role in READ_ROLES else self.none()

    def aggregate_for(self, user: Any, roles: frozenset[Any]) -> Self:
        """For a module that only ADDS UP requirements (capacity): the caller names the roles it
        allows, and reads figures, never the forecast screens. Everyone else gets nothing."""
        return self if user.role in roles else self.none()


class ForecastInterval(models.Model):
    version = models.ForeignKey(ForecastVersion, on_delete=models.CASCADE, related_name="intervals")
    interval_start = models.DateTimeField()
    volume = models.FloatField()
    # The 80% range around `volume`, from the model's range for the whole day. Only Prophet gives
    # one; the baseline has none and says so with null.
    volume_lower = models.FloatField(null=True)
    volume_upper = models.FloatField(null=True)
    aht_s = models.FloatField(null=True)
    required_raw = models.PositiveSmallIntegerField(null=True)  # agents on the phone
    required = models.PositiveSmallIntegerField(null=True)  # with shrinkage: agents to roster
    days_used = models.PositiveSmallIntegerField()

    objects = ForecastIntervalQuerySet.as_manager()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["version", "interval_start"], name="forecasting_interval_unique"
            ),
        ]

    def __str__(self) -> str:
        return f"{self.version_id} {self.interval_start:%Y-%m-%d %H:%M}"


class ForecastEventQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self if user.role in READ_ROLES else self.none()


class ForecastEvent(models.Model):
    """A planned reason for demand to differ from the pattern: a campaign, an outage, a payment
    run (FC-04). It adjusts forecasts run AFTER it is entered by a percentage on a range of days,
    for one queue or, with no queue, for all of them. Forecasts already run keep what they used."""

    name = models.CharField(max_length=100)
    queue = models.ForeignKey(
        Queue, null=True, blank=True, on_delete=models.CASCADE, related_name="+"
    )
    date_from = models.DateField()
    date_to = models.DateField()
    # +20 is a fifth more calls; -100 is none at all (the queue is closed).
    uplift_pct = models.DecimalField(max_digits=6, decimal_places=2)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(
        db_default=models.Func(function="now", output_field=models.DateTimeField())
    )

    objects = ForecastEventQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(date_to__gte=models.F("date_from")),
                name="forecasting_event_dates_ordered",
            ),
            models.CheckConstraint(
                condition=models.Q(uplift_pct__gte=-100) & models.Q(uplift_pct__lte=500),
                name="forecasting_event_uplift_range",
            ),
        ]
        ordering = ["date_from", "id"]

    def __str__(self) -> str:
        return f"{self.name} {self.date_from}..{self.date_to} ({self.uplift_pct:+}%)"


class ForecastTuningQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self if user.role in READ_ROLES else self.none()


class ForecastTuning(models.Model):
    """How a queue's forecast is tuned (RPT-07): how far back it looks, how much older days count,
    and corrections for a forecast that runs high or low. A queue with no row uses the defaults the
    baseline always had. Forecasts already run keep the tuning they were made with."""

    queue = models.OneToOneField(Queue, on_delete=models.CASCADE, related_name="tuning")
    weeks = models.PositiveSmallIntegerField(default=4)
    decay = models.DecimalField(max_digits=3, decimal_places=2, default=0.70)
    volume_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1)
    aht_multiplier = models.DecimalField(max_digits=4, decimal_places=2, default=1)
    updated_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    objects = ForecastTuningQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(weeks__gte=1) & models.Q(weeks__lte=12),
                name="forecasting_tuning_weeks",
            ),
            models.CheckConstraint(
                condition=models.Q(decay__gte=0.1) & models.Q(decay__lte=1),
                name="forecasting_tuning_decay",
            ),
            models.CheckConstraint(
                condition=models.Q(volume_multiplier__gte=0.5) & models.Q(volume_multiplier__lte=2),
                name="forecasting_tuning_volume",
            ),
            models.CheckConstraint(
                condition=models.Q(aht_multiplier__gte=0.5) & models.Q(aht_multiplier__lte=2),
                name="forecasting_tuning_aht",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.queue_id}: {self.weeks} weeks, decay {self.decay}"
