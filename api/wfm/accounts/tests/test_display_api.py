"""A person's own display settings: where their account card sits and their colour theme."""

from __future__ import annotations

import pytest
from django.test import Client

from wfm.accounts.models import DisplayPreference, Role, User
from wfm.audit.models import Action, AuditChange, AuditEvent

pytestmark = pytest.mark.django_db

ME = "/api/v1/auth/me"
DISPLAY = "/api/v1/auth/display"


def signed_in(role: Role, username: str | None = None) -> tuple[Client, User]:
    user = User.objects.create(username=username or f"u-{role.value}", role=role)
    client = Client()
    client.force_login(user)
    return client, user


def put(client: Client, position: str = "header", theme: str = "ocean") -> object:
    return client.put(
        DISPLAY, {"accountPosition": position, "theme": theme}, content_type="application/json"
    )


@pytest.mark.parametrize("role", list(Role))
def test_everybody_starts_with_the_defaults_and_can_change_their_own(role: Role) -> None:
    client, _ = signed_in(role)
    assert client.get(ME).json()["display"] == {"accountPosition": "sidebar", "theme": "company"}
    response = put(client)
    assert response.status_code == 200, response.content  # type: ignore[attr-defined]
    assert client.get(ME).json()["display"] == {"accountPosition": "header", "theme": "ocean"}


def test_one_persons_choice_does_not_change_anyone_elses() -> None:
    # Failure caught: a setting stored for the deployment instead of for the person.
    planner, _ = signed_in(Role.PLANNER)
    agent, _ = signed_in(Role.AGENT)
    put(planner, "header", "plum")
    assert agent.get(ME).json()["display"] == {"accountPosition": "sidebar", "theme": "company"}


def test_there_is_no_way_to_set_someone_elses() -> None:
    # Failure caught: an id in the body or the path that lets an admin restyle another account.
    admin, _ = signed_in(Role.ADMIN)
    _, agent = signed_in(Role.AGENT)
    response = admin.put(
        DISPLAY,
        {"accountPosition": "header", "theme": "forest", "user": agent.pk, "userId": agent.pk},
        content_type="application/json",
    )
    assert response.status_code == 200
    assert not DisplayPreference.objects.filter(user=agent).exists()


@pytest.mark.parametrize(
    ("position", "theme"), [("left", "ocean"), ("header", "neon"), ("", ""), ("HEADER", "ocean")]
)
def test_only_the_offered_choices_are_accepted(position: str, theme: str) -> None:
    client, user = signed_in(Role.LEAD)
    assert put(client, position, theme).status_code == 422  # type: ignore[attr-defined]
    assert not DisplayPreference.objects.filter(user=user).exists()


def test_signed_out_is_refused() -> None:
    assert put(Client()).status_code in (401, 403)  # type: ignore[attr-defined]


def test_a_change_is_audited_with_only_what_changed_and_saving_the_same_writes_nothing() -> None:
    client, user = signed_in(Role.AGENT)
    put(client, "sidebar", "sky")
    event = AuditEvent.objects.get(action=Action.DISPLAY_PREFERENCES_CHANGED)
    assert event.actor_user_id == user.pk
    changes = list(
        AuditChange.objects.filter(event=event).values_list("field", "old_value", "new_value")
    )
    assert changes == [("theme", "company", "sky")]
    put(client, "sidebar", "sky")
    assert AuditEvent.objects.filter(action=Action.DISPLAY_PREFERENCES_CHANGED).count() == 1
