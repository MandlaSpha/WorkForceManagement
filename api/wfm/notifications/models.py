"""In-app notifications (CFG-05): short messages to a person about their own matters.

A message says what happened to the RECIPIENT's request or roster ("Your annual leave from 25 May
was approved"). It never names another person and never holds a reason, so a notification is safe
to show on a shared screen and to keep. With WFM_NOTIFY_EMAIL on, the same sentence is also
emailed to the person, unless they turned email off (NotificationPreference).
"""

from __future__ import annotations

from typing import Any, Self

from django.db import models

from wfm.accounts.models import User
from wfm.core.scoping import ScopedQuerySet


class NotificationQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self.filter(recipient=user)  # everyone sees their own, nobody else's


class Notification(models.Model):
    recipient = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    kind = models.CharField(max_length=40)  # "roster.published", "leave.approved", ...
    message = models.CharField(max_length=200)
    link = models.CharField(max_length=100, blank=True)  # an app path such as /leave
    created_at = models.DateTimeField(
        db_default=models.Func(function="now", output_field=models.DateTimeField())
    )
    read_at = models.DateTimeField(null=True, blank=True)
    # Set once the email copy has gone, so a retried task never sends it twice.
    emailed_at = models.DateTimeField(null=True, blank=True)

    objects = NotificationQuerySet.as_manager()

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["recipient", "read_at"], name="notif_by_recipient")]

    def __str__(self) -> str:
        return f"{self.recipient_id} {self.kind}"


class NotificationPreferenceQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self.filter(user=user)  # each person's own choice, nobody else's


class NotificationPreference(models.Model):
    """A person's choice about the email copy. No row means the default: email on."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, primary_key=True, related_name="notification_preference"
    )
    email = models.BooleanField(default=True)

    objects = NotificationPreferenceQuerySet.as_manager()

    def __str__(self) -> str:
        return f"{self.user_id} email={self.email}"
