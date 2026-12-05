"""Sending and reading notifications. `notify` is called inside the transaction of the change it
reports, BEFORE that change's audit event (the audit insert must stay the last write).

Email (gap G8): with WFM_NOTIFY_EMAIL on, `notify` asks the worker, once the transaction has
committed, to email the same sentence to each person who has an address and has not turned email
off. A rolled-back change therefore sends nothing, and a slow mail server never holds up a
request. No address, name or message goes into a log line or span: only counts.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import transaction
from django.db.models.functions import Now
from django.utils import timezone

from wfm.accounts.models import User
from wfm.audit import services as audit
from wfm.audit.models import Action
from wfm.core.branding import current_branding
from wfm.core.errors import not_found

from .models import Notification, NotificationPreference

log = logging.getLogger(__name__)

MAX_MESSAGE = 200


def notify(recipients: Iterable[User | None], *, kind: str, message: str, link: str = "") -> int:
    """Tell each person (None and duplicates are skipped). Returns how many were told."""
    seen: dict[int, User] = {u.pk: u for u in recipients if u is not None and u.is_active}
    made = Notification.objects.bulk_create(
        Notification(recipient=u, kind=kind, message=message[:MAX_MESSAGE], link=link)
        for u in seen.values()
    )
    if made and settings.WFM_NOTIFY_EMAIL:
        ids = [n.pk for n in made]
        transaction.on_commit(lambda: _queue_email(ids))
    return len(seen)


def _queue_email(ids: list[int]) -> None:
    from .tasks import email_notifications  # the task module imports this one

    email_notifications.delay(ids)


def send_emails(notification_ids: Iterable[int]) -> int:
    """Email each notification not yet emailed to a person who wants it. Returns how many went."""
    muted = set(
        NotificationPreference.objects.filter(email=False).values_list("user_id", flat=True)
    )
    product = current_branding().product_name
    base = settings.WFM_PUBLIC_URL.rstrip("/")
    sent = failed = 0
    pending = (
        Notification.objects.filter(pk__in=list(notification_ids), emailed_at__isnull=True)
        .select_related("recipient")
        .order_by("pk")
    )
    for n in pending:
        person = n.recipient
        if not person.is_active or not person.email or person.pk in muted:
            continue
        where = f"{base}{n.link}" if base and n.link.startswith("/") else ""
        body = f"{n.message}\n\n" + (f"Open it here: {where}\n" if where else "")
        body += (
            f"\nYou can turn these emails off in {product}: open the bell and untick "
            "'Email me these too'."
        )
        try:
            EmailMessage(subject=f"{product}: {n.message[:70]}", body=body, to=[person.email]).send(
                fail_silently=False
            )
        except Exception:  # the address and message stay out of the log
            failed += 1
            continue
        Notification.objects.filter(pk=n.pk).update(emailed_at=Now())
        sent += 1
    if failed:
        log.warning("notification email: %d sent, %d could not be sent", sent, failed)
    return sent


def email_wanted(*, user: User) -> bool:
    pref = NotificationPreference.objects.for_user(user).first()
    return True if pref is None else pref.email


@transaction.atomic
def set_email_wanted(*, user: User, email: bool) -> bool:
    """A person turns the email copy on or off for themselves. In-app notifications stay."""
    before = email_wanted(user=user)
    if before != email:
        NotificationPreference.objects.update_or_create(user=user, defaults={"email": email})
        audit.record(  # last write of the transaction
            actor=user,
            action=Action.NOTIFICATION_PREFERENCES_CHANGED,
            entity_type="notification_preference",
            entity_id=str(user.pk),
            changes=[
                audit.FieldChange(
                    "notification_preference",
                    str(user.pk),
                    "email",
                    "on" if before else "off",
                    "on" if email else "off",
                )
            ],
        )
    return email


def delete_old(*, keep_days: int | None = None) -> int:
    """Notifications are reminders, not records: drop the ones older than the retention period."""
    days = settings.WFM_NOTIFY_KEEP_DAYS if keep_days is None else keep_days
    cutoff = timezone.now() - timedelta(days=days)
    deleted, _ = Notification.objects.filter(created_at__lt=cutoff).delete()
    return deleted


def mark_read(*, user: User, notification_id: int) -> Notification:
    found: Notification | None = (
        Notification.objects.for_user(user).filter(pk=notification_id).first()
    )
    if found is None:
        raise not_found("No such notification.")
    if found.read_at is None:
        found.read_at = Now()
        found.save(update_fields=["read_at"])
        found.refresh_from_db()
    return found


def mark_all_read(*, user: User) -> int:
    return Notification.objects.for_user(user).filter(read_at__isnull=True).update(read_at=Now())
