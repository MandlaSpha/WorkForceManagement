"""Planned shrinkage measured from approved leave and from training, meetings, coaching and other
planned time off the phones inside published shifts, by team (SHR-01).

A team is the people who share a lead (`Employee.manager`); people with no lead are one group of
their own. Everything starts from `Employee.objects.for_user(user)`; a lead is limited to their own
team. Unplanned shrinkage is not measured here: it needs an attendance feed.
"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from wfm_engine import leave as leave_rules
from wfm_engine import shrinkage as rules

from wfm.accounts.models import Role, User
from wfm.scheduling.models import (
    ActivityKind,
    Employee,
    RosterStatus,
    ShiftActivity,
    ShiftAssignment,
)

from .calendar import public_holidays
from .models import LeaveRequest, LeaveStatus
from .policy import ALL_SCOPE_ROLES

# Time inside a shift that counts as shrinkage. Breaks and lunch are part of every shift and are
# already in the hours a contract pays for, so they are not time away.
SHRINKAGE_ACTIVITIES = (
    ActivityKind.TRAINING,
    ActivityKind.MEETING,
    ActivityKind.COACHING,
    ActivityKind.OTHER,
)
SLOT_HOURS = Decimal("0.5")
HALF = Decimal("0.5")


@dataclass(frozen=True, slots=True)
class TeamShrinkage:
    team: str  # the lead's name, or "No lead"
    summary: rules.Summary
    assumed_pct: Decimal | None  # the planning assumption of the queues the team is skilled on


def _scope(user: User) -> list[Employee]:
    people = (
        Employee.objects.for_user(user).select_related("manager").prefetch_related("skills__queue")
    )
    if user.role in ALL_SCOPE_ROLES:
        return list(people)
    if user.role == Role.LEAD:
        return list(people.filter(manager__user=user))
    return []


def _clip(first: date, last: date, person: Employee) -> tuple[date, date] | None:
    start = max(first, person.start_date) if person.start_date else first
    end = min(last, person.end_date) if person.end_date else last
    return (start, end) if start <= end else None


def _halves(count: int) -> int | Decimal:
    # A plain int when there are none, so whole-day figures keep their usual precision.
    return HALF * count if count else 0


def monthly(user: User, month: date) -> list[TeamShrinkage]:
    first = month.replace(day=1)
    last = first.replace(day=monthrange(first.year, first.month)[1])
    holidays = public_holidays(first, last)
    people = _scope(user)
    leaves: dict[int, list[LeaveRequest]] = {}
    for leave in LeaveRequest.objects.for_user(user).filter(
        status=LeaveStatus.APPROVED,
        start_date__lte=last,
        end_date__gte=first,
        employee__in=people,
    ):
        leaves.setdefault(leave.employee_id, []).append(leave)
    activities: dict[int, list[tuple[date, str, int]]] = {}
    published = ShiftAssignment.objects.for_user(user).filter(
        roster_week__status=RosterStatus.PUBLISHED,
        day__gte=first,
        day__lte=last,
        employee__in=people,
    )
    for employee_id, day, kind, slots in ShiftActivity.objects.filter(
        assignment__in=published, kind__in=SHRINKAGE_ACTIVITIES
    ).values_list("assignment__employee_id", "assignment__day", "kind", "slots"):
        activities.setdefault(employee_id, []).append((day, kind, slots))

    teams: dict[str, list[rules.Person]] = {}
    skilled: dict[str, dict[int, Decimal]] = {}  # per team: queue id to its assumption
    for person in people:
        window = _clip(first, last, person)
        if window is None:
            continue
        employed = set(leave_rules.working_day_list(*window, holidays))
        away: set[date] = set()
        half_away: set[date] = set()  # half a day of leave counts as half a day away
        for leave in leaves.get(person.pk, []):
            span = (max(first, leave.start_date), min(last, leave.end_date))
            days = set(leave_rules.working_day_list(*span, holidays))
            if leave.half:
                half_away |= days
            else:
                away |= days
        by_reason: dict[str, Decimal] = {}
        for day, kind, slots in activities.get(person.pk, []):
            if window[0] <= day <= window[1]:
                by_reason[kind] = by_reason.get(kind, Decimal(0)) + slots * SLOT_HOURS
        team = person.manager.name if person.manager else "No lead"
        teams.setdefault(team, []).append(
            rules.Person(
                person.weekly_hours,
                len(employed),
                len(away & employed) + _halves(len((half_away - away) & employed)),
                by_reason,
            )
        )
        skilled.setdefault(team, {}).update(
            {skill.queue_id: skill.queue.shrinkage_pct for skill in person.skills.all()}
        )

    result = []
    for team, members in sorted(teams.items()):
        targets = list(skilled.get(team, {}).values())
        assumed = sum(targets, Decimal(0)) / len(targets) if targets else None
        result.append(TeamShrinkage(team, rules.summarise(members), assumed))
    return result
