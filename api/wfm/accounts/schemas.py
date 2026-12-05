from typing import Literal

from ninja import Schema

from wfm.core.features import REGISTRY, Feature, enabled_features

from .models import User
from .selectors import display_for


class LoginIn(Schema):
    username: str
    password: str
    provider: str = "local"
    """Which identity provider to check the credentials with (GET /auth/providers lists them)."""


class OwnPasswordIn(Schema):
    current: str
    new: str


class DisplayIn(Schema):
    accountPosition: Literal["sidebar", "header"]  # noqa: N815
    theme: Literal["company", "ocean", "forest", "plum", "sky", "graphite"]


class DisplayOut(Schema):
    accountPosition: str  # noqa: N815 - "sidebar" (bottom left) or "header" (top right)
    theme: str  # "company" (the deployment's colours) or a fixed palette


class MeOut(Schema):
    username: str
    displayName: str  # noqa: N815 - camelCase on the wire
    role: str
    mustChangePassword: bool  # noqa: N815 - an admin set a temporary password
    features: list[Feature]
    """The features switched on in this deployment. The UI hides what is missing; the API
    refuses it regardless (FEAT-01)."""
    display: DisplayOut  # this person's own display settings


def me_out(user: User) -> MeOut:
    return MeOut(
        username=user.username,
        displayName=user.get_full_name() or user.username,
        role=user.role,
        mustChangePassword=user.must_change_password,
        features=[f for f in REGISTRY if f in enabled_features()],
        display=display_out(user),
    )


def display_out(user: User) -> DisplayOut:
    found = display_for(user)
    return DisplayOut(accountPosition=found.account_position, theme=found.theme)
