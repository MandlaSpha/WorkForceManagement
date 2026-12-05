from __future__ import annotations

from typing import Any, Self

from django.contrib.auth.models import AbstractUser
from django.db import models

from wfm.core.scoping import ScopedQuerySet


class Role(models.TextChoices):
    AGENT = "agent", "Agent"
    LEAD = "lead", "Team lead"
    PLANNER = "planner", "Planner"
    ADMIN = "admin", "Admin"
    EXECUTIVE = "executive", "Executive"
    CUSTOMER_OPS = "customer_ops", "Customer operations manager"


class RoleSource(models.TextChoices):
    LOCAL = "local", "Managed in the application"
    DIRECTORY = "directory", "Managed by the identity provider"


class User(AbstractUser):
    """Application user. `role` drives every permission and scoping decision."""

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.AGENT)
    role_source = models.CharField(
        max_length=10, choices=RoleSource.choices, default=RoleSource.LOCAL
    )
    """Who decides the role. "directory" means a provider's group mapping sets it at every sign-in
    and the application must not offer to edit it by hand (AUTH-06)."""
    must_change_password = models.BooleanField(default=False)
    """Set when an admin gave the account a temporary password; the person must choose their own."""
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(role__in=[r.value for r in Role]),
                name="accounts_user_role_valid",
            ),
        ]


class AccountPosition(models.TextChoices):
    SIDEBAR = "sidebar", "Bottom of the sidebar"
    HEADER = "header", "Top right"


class ColourTheme(models.TextChoices):
    """Colour themes a person may choose for themselves. `company` is the deployment's own
    branding (BRAND-03); the others are fixed palettes defined in the web app, each checked for
    contrast in light and dark mode."""

    COMPANY = "company", "Company colours"
    OCEAN = "ocean", "Ocean"
    FOREST = "forest", "Forest"
    PLUM = "plum", "Plum"
    SKY = "sky", "Sky"
    GRAPHITE = "graphite", "Graphite"


class DisplayPreferenceQuerySet(ScopedQuerySet):
    def for_user(self, user: Any) -> Self:
        return self.filter(user=user)  # each person's own choice, nobody else's


class DisplayPreference(models.Model):
    """How a person likes the app to look. No row means the defaults. Holds nothing personal
    beyond the choice itself."""

    user = models.OneToOneField(
        User, on_delete=models.CASCADE, primary_key=True, related_name="display_preference"
    )
    account_position = models.CharField(
        max_length=10, choices=AccountPosition.choices, default=AccountPosition.SIDEBAR
    )
    theme = models.CharField(
        max_length=10, choices=ColourTheme.choices, default=ColourTheme.COMPANY
    )

    objects = DisplayPreferenceQuerySet.as_manager()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(account_position__in=[p.value for p in AccountPosition]),
                name="accounts_display_position_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(theme__in=[t.value for t in ColourTheme]),
                name="accounts_display_theme_valid",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.user_id} {self.account_position} {self.theme}"
