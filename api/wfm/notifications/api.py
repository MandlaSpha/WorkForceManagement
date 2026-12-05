from __future__ import annotations

from datetime import datetime

from django.conf import settings
from django.http import HttpRequest
from ninja import Router, Schema

from wfm.accounts.models import Role, User
from wfm.core.features import CORE
from wfm.core.permissions import RoleSessionAuth, current_user

from . import selectors, services
from .models import Notification

router = Router(tags=["notifications"])

# Every role has notifications about its own matters; the data is per recipient.
ANY = RoleSessionAuth(*sorted(Role, key=lambda r: r.value), feature=CORE)


class NotificationOut(Schema):
    id: int
    kind: str
    message: str
    link: str
    createdAt: datetime  # noqa: N815
    read: bool


class InboxOut(Schema):
    unread: int
    items: list[NotificationOut]


@router.get("", auth=ANY, response=InboxOut, summary="Your notifications")
def inbox(request: HttpRequest) -> InboxOut:
    user = current_user(request)
    return InboxOut(
        unread=selectors.unread_count(user),
        items=[_out(n) for n in selectors.inbox(user)],
    )


class PreferencesIn(Schema):
    email: bool


class PreferencesOut(Schema):
    email: bool  # this person wants the email copy
    emailAvailable: bool  # noqa: N815 - the deployment sends email and the person has an address


@router.get("/preferences", auth=ANY, response=PreferencesOut, summary="Your notification settings")
def get_preferences(request: HttpRequest) -> PreferencesOut:
    return _preferences(current_user(request))


@router.put(
    "/preferences", auth=ANY, response=PreferencesOut, summary="Turn the email copy on or off"
)
def put_preferences(request: HttpRequest, body: PreferencesIn) -> PreferencesOut:
    user = current_user(request)
    services.set_email_wanted(user=user, email=body.email)
    return _preferences(user)


def _preferences(user: User) -> PreferencesOut:
    return PreferencesOut(
        email=services.email_wanted(user=user),
        emailAvailable=bool(settings.WFM_NOTIFY_EMAIL and user.email),
    )


@router.post("/read-all", auth=ANY, response=dict[str, int], summary="Mark all as read")
def read_all(request: HttpRequest) -> dict[str, int]:
    return {"marked": services.mark_all_read(user=current_user(request))}


@router.post("/{notification_id}/read", auth=ANY, response=NotificationOut, summary="Mark one read")
def read_one(request: HttpRequest, notification_id: int) -> NotificationOut:
    return _out(services.mark_read(user=current_user(request), notification_id=notification_id))


def _out(n: Notification) -> NotificationOut:
    return NotificationOut(
        id=n.pk,
        kind=n.kind,
        message=n.message,
        link=n.link,
        createdAt=n.created_at,
        read=n.read_at is not None,
    )
