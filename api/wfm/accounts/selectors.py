"""Reads for the accounts module. A person's display settings are their own: nobody reads anyone
else's."""

from __future__ import annotations

from dataclasses import dataclass

from .models import AccountPosition, ColourTheme, DisplayPreference, User


@dataclass(frozen=True, slots=True)
class Display:
    account_position: str
    theme: str


DEFAULT_DISPLAY = Display(AccountPosition.SIDEBAR, ColourTheme.COMPANY)


def display_for(user: User) -> Display:
    found = DisplayPreference.objects.for_user(user).first()
    if found is None:
        return DEFAULT_DISPLAY
    return Display(found.account_position, found.theme)
