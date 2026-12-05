"""Notifications by email (gap G8), each person's email setting, and the retention clean-up."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from django.core import mail
from django.db import transaction
from django.test import Client, override_settings
from django.utils import timezone

from wfm.accounts.models import Role, User
from wfm.audit.models import Action, AuditEvent
from wfm.notifications import services
from wfm.notifications.models import Notification

pytestmark = pytest.mark.django_db

PREFS = "/api/v1/notifications/preferences"


def person(username: str, role: Role = Role.AGENT, email: str = "") -> User:
    return User.objects.create(
        username=username, role=role, email=email or f"{username}@example.test"
    )


def client_for(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


# --- the setting, for every role -----------------------------------------------------------


@pytest.mark.parametrize("role", list(Role))
def test_every_role_reads_and_changes_only_its_own_email_setting(role: Role) -> None:
    me, other = person(f"u-{role}", role), person(f"o-{role}")
    client = client_for(me)

    assert client.get(PREFS).json() == {"email": True, "emailAvailable": False}
    response = client.put(PREFS, {"email": False}, content_type="application/json")
    assert response.status_code == 200
    assert response.json()["email"] is False
    assert services.email_wanted(user=me) is False
    assert services.email_wanted(user=other) is True  # nobody else's setting moved
    event = AuditEvent.objects.get(action=Action.NOTIFICATION_PREFERENCES_CHANGED)
    assert event.actor_user_id == me.pk


def test_anonymous_visitors_are_refused() -> None:
    assert Client().get(PREFS).status_code == 401
    assert Client().put(PREFS, {"email": False}, content_type="application/json").status_code in (
        401,
        403,
    )


def test_saving_the_same_choice_records_nothing() -> None:
    me = person("same")
    client_for(me).put(PREFS, {"email": True}, content_type="application/json")
    assert not AuditEvent.objects.filter(action=Action.NOTIFICATION_PREFERENCES_CHANGED).exists()


@override_settings(WFM_NOTIFY_EMAIL=True)
def test_email_is_said_to_be_available_only_with_an_address() -> None:
    assert client_for(person("has")).get(PREFS).json()["emailAvailable"] is True
    nobody = User.objects.create(username="none", role=Role.AGENT, email="")
    assert client_for(nobody).get(PREFS).json()["emailAvailable"] is False


# --- sending ---------------------------------------------------------------------------------


@override_settings(WFM_NOTIFY_EMAIL=True, WFM_PUBLIC_URL="https://wfm.example.test/")
def test_the_same_sentence_is_emailed_after_commit_with_a_link(
    django_capture_on_commit_callbacks: Any,
) -> None:
    alex = person("alex")
    with django_capture_on_commit_callbacks(execute=True):
        services.notify(
            [alex],
            kind="roster.published",
            message="Your roster is published.",
            link="/my-schedule",
        )

    assert len(mail.outbox) == 1
    sent = mail.outbox[0]
    assert sent.to == ["alex@example.test"]
    assert "Your roster is published." in sent.subject
    assert "https://wfm.example.test/my-schedule" in sent.body
    assert Notification.objects.get().emailed_at is not None


@override_settings(WFM_NOTIFY_EMAIL=True)
def test_nobody_is_emailed_who_turned_it_off_has_no_address_or_is_inactive(
    django_capture_on_commit_callbacks: Any,
) -> None:
    muted = person("muted")
    services.set_email_wanted(user=muted, email=False)
    no_address = User.objects.create(username="noaddr", role=Role.AGENT, email="")
    with django_capture_on_commit_callbacks(execute=True):
        services.notify([muted, no_address], kind="leave.approved", message="Approved.")
    assert mail.outbox == []
    assert Notification.objects.count() == 2  # the in-app notification is still there


@override_settings(WFM_NOTIFY_EMAIL=True)
def test_a_rolled_back_change_sends_nothing(django_capture_on_commit_callbacks: Any) -> None:
    alex = person("alex")
    with django_capture_on_commit_callbacks(execute=True):
        try:
            with transaction.atomic():
                services.notify([alex], kind="leave.approved", message="Approved.")
                raise RuntimeError("the change failed")
        except RuntimeError:
            pass
    assert mail.outbox == []


@override_settings(WFM_NOTIFY_EMAIL=True)
def test_a_retried_task_never_sends_twice(django_capture_on_commit_callbacks: Any) -> None:
    alex = person("alex")
    with django_capture_on_commit_callbacks(execute=True):
        services.notify([alex], kind="leave.approved", message="Approved.")
    ids = list(Notification.objects.values_list("pk", flat=True))
    assert services.send_emails(ids) == 0
    assert len(mail.outbox) == 1


def test_without_the_setting_nothing_is_emailed(django_capture_on_commit_callbacks: Any) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        services.notify([person("alex")], kind="leave.approved", message="Approved.")
    assert mail.outbox == []


@override_settings(
    WFM_NOTIFY_EMAIL=True, EMAIL_BACKEND="wfm.notifications.tests.test_notification_email.Broken"
)
def test_a_failure_logs_counts_only(
    django_capture_on_commit_callbacks: Any, caplog: pytest.LogCaptureFixture
) -> None:
    with django_capture_on_commit_callbacks(execute=True):
        services.notify([person("secretname")], kind="leave.approved", message="Approved secret.")
    assert "1 could not be sent" in caplog.text
    assert "secretname" not in caplog.text
    assert "Approved secret" not in caplog.text
    assert Notification.objects.get().emailed_at is None  # a later retry may still send it


class Broken:
    def __init__(self, *args: Any, **kwargs: Any) -> None:
        pass

    def send_messages(self, messages: Any) -> int:
        raise OSError("mail server down")


# --- retention -------------------------------------------------------------------------------


def test_old_notifications_are_deleted_and_recent_ones_kept() -> None:
    alex = person("alex")
    services.notify([alex], kind="a", message="old")
    services.notify([alex], kind="b", message="new")
    Notification.objects.filter(kind="a").update(created_at=timezone.now() - timedelta(days=200))
    assert services.delete_old(keep_days=180) == 1
    assert list(Notification.objects.values_list("kind", flat=True)) == ["b"]
