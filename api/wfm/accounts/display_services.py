"""A person changes their own display settings: where their account card sits, and their colour
theme. One transaction, audit event last (hard rule)."""

from __future__ import annotations

from django.db import transaction

from wfm.audit import services as audit
from wfm.audit.models import Action

from .models import DisplayPreference, User
from .selectors import Display, display_for


@transaction.atomic
def set_display(*, user: User, account_position: str, theme: str) -> Display:
    before = display_for(user)
    after = Display(account_position, theme)
    if before == after:
        return after
    DisplayPreference.objects.update_or_create(
        user=user, defaults={"account_position": account_position, "theme": theme}
    )
    changes = [
        audit.FieldChange("display_preference", str(user.pk), field, old, new)
        for field, old, new in (
            ("account_position", before.account_position, account_position),
            ("theme", before.theme, theme),
        )
        if old != new
    ]
    audit.record(  # last write of the transaction
        actor=user,
        action=Action.DISPLAY_PREFERENCES_CHANGED,
        entity_type="display_preference",
        entity_id=str(user.pk),
        changes=changes,
    )
    return after
