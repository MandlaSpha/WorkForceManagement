"""Declaring and removing availability windows. Writes happen here with the audit event as the
LAST write of the transaction. A person manages their own; a planner or admin can for anyone."""

from __future__ import annotations

from datetime import date, time, timedelta

from django.db import transaction
from django.utils import timezone
from wfm_engine import availability as rules

from wfm.accounts.models import User
from wfm.audit import services as audit
from wfm.audit.models import Action
from wfm.core.errors import ApiError, not_found
from wfm.scheduling.models import Employee

from . import services as leave_services
from .models import Availability, AvailabilityKind
from .policy import ON_BEHALF_ROLES


def _refuse(status: int, code: str, detail: str) -> ApiError:
    return ApiError(status, code, "Availability refused", detail)


MAX_DAYS_AHEAD = 366


def _label(w: Availability) -> str:
    when = w.on_date.isoformat() if w.on_date else str(w.weekday)
    return f"{w.kind} {when} {w.start_time:%H:%M}-{w.end_time:%H:%M}"


def window(w: Availability) -> rules.Window:
    """The engine's view of a stored window (weekly, or for its one date)."""
    return rules.window_of(w.weekday, w.start_time, w.end_time, w.on_date)


def add_window(
    *,
    user: User,
    weekday: int | None,
    start: time,
    end: time,
    kind: str,
    employee_id: int | None = None,
    on_date: date | None = None,
) -> Availability:
    employee = leave_services.employee_for(
        user, employee_id, area="availability", refuse_as="Availability refused"
    )
    if kind not in AvailabilityKind.values:
        raise _refuse(422, "availability.kind_invalid", "Choose 'cannot work' or 'would rather'.")
    if on_date is not None:
        today = timezone.localdate()
        if not today <= on_date <= today + timedelta(days=MAX_DAYS_AHEAD):
            raise _refuse(
                422,
                "availability.date_invalid",
                f"A date must be from today to {MAX_DAYS_AHEAD} days ahead.",
            )
        weekday = on_date.weekday()
    if weekday is None:
        raise _refuse(422, "availability.window_invalid", "Give a weekday or a date.")
    try:
        new = rules.window_of(weekday, start, end, on_date)
    except ValueError as problem:
        raise _refuse(422, "availability.window_invalid", str(problem)) from None
    with transaction.atomic():
        Employee.objects.select_for_update(no_key=True).filter(pk=employee.pk).first()
        for other in Availability.objects.filter(employee=employee, weekday=weekday).exclude(
            on_date__lt=timezone.localdate()
        ):
            if rules.overlap(new, window(other)):
                raise _refuse(
                    409,
                    "availability.overlaps",
                    "That overlaps a window already declared on that day.",
                )
        made = Availability.objects.create(
            employee=employee,
            weekday=weekday,
            on_date=on_date,
            start_time=start,
            end_time=end,
            kind=kind,
            created_by=user,
        )
        audit.record(  # last write of the transaction
            actor=user,
            action=Action.AVAILABILITY_ADDED,
            entity_type="availability",
            entity_id=str(made.pk),
            subject_employee_id=employee.pk,
            changes=[audit.FieldChange("availability", str(made.pk), "window", None, _label(made))],
        )
    return made


def remove_window(*, user: User, window_id: int) -> None:
    with transaction.atomic():
        found = (
            Availability.objects.select_for_update(of=("self",), no_key=True)
            .for_user(user)
            .select_related("employee")
            .filter(pk=window_id)
            .first()
        )
        if found is None:
            raise not_found("No such availability window.")
        if found.employee.user_id != user.pk and user.role not in ON_BEHALF_ROLES:
            raise not_found("No such availability window.")
        label, employee_id, pk = _label(found), found.employee_id, found.pk
        found.delete()
        audit.record(  # last write of the transaction
            actor=user,
            action=Action.AVAILABILITY_REMOVED,
            entity_type="availability",
            entity_id=str(pk),
            subject_employee_id=employee_id,
            changes=[audit.FieldChange("availability", str(pk), "window", label, None)],
        )
