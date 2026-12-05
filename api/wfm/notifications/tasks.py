from __future__ import annotations

from celery import shared_task

from . import services


@shared_task(name="wfm.notifications.email")  # type: ignore[untyped-decorator]
def email_notifications(notification_ids: list[int]) -> int:
    """Email the copies of notifications just committed (WFM_NOTIFY_EMAIL)."""
    return services.send_emails(notification_ids)


@shared_task(name="wfm.notifications.delete_old")  # type: ignore[untyped-decorator]
def delete_old_notifications() -> int:
    """Nightly: drop notifications past the retention period (WFM_NOTIFY_KEEP_DAYS)."""
    return services.delete_old()
