"""Cost and savings (COST-01, ADR 0006) through the API.

Synthetic data only. Six people (E001 to E006, different salaries) work the 09:00 to 17:30 shift
on QueueA on Monday 25 May 2026; the forecast for QueueA needs 2 on the phones at 10:00 and nobody
at any other half-hour of that day. QueueB needs 1 at 10:00 and has no people of its own. May 2026
lies in the past, so every half-hour is "to date".
"""

from __future__ import annotations

import json
from datetime import time
from decimal import Decimal
from typing import Any

import pytest
from wfm_engine import overtime as pricing
from wfm_engine.compliance import Rules

from wfm.accounts.models import Role, User
from wfm.audit.models import Action, AuditEvent
from wfm.forecasting.models import ForecastInterval
from wfm.overtime.models import EmployeePay, OvertimeRequest, OvertimeStatus
from wfm.scheduling import roster_services
from wfm.scheduling.models import RosterStatus, RosterWeek, ShiftAssignment
from wfm.scheduling.tests.helpers import (
    MON,
    assign,
    login,
    person,
    publish_forecast,
    queue,
    standard_shifts,
)

pytestmark = pytest.mark.django_db

SAVINGS = "/api/v1/utilisation/savings"
MONTH = "2026-05-01"
TEN_AM = 20  # the half-hour 10:00-10:30
D1_SLOTS = 17  # 09:00 to 17:30
SALARIES = [18_000, 20_000, 22_000, 24_000, 26_000, 28_000]


class World:
    def __init__(self, *, people: int = 6, borrow: bool = False) -> None:
        shifts = standard_shifts()
        self.planner = login(Role.PLANNER)
        self.planner_user = User.objects.get(username="u-planner")
        self.a, self.b = queue("QueueA"), queue("QueueB")
        publish_forecast(self.a, {(MON, TEN_AM): 2})
        publish_forecast(self.b, {(MON, TEN_AM): 1})
        self.people = []
        self.rates: dict[str, Decimal] = {}
        for i in range(people):
            who = person(f"E00{i + 1}", queues=("QueueA", "QueueB"))
            EmployeePay.objects.create(employee=who, monthly_salary=SALARIES[i])
            self.rates[who.emp_no] = pricing.hourly_rate(Decimal(SALARIES[i]), who.weekly_hours)
            assign(self.planner, self.a, who, MON, shifts["D1"])
            self.people.append(who)
        if borrow:
            roster_services.move_to_queue(
                user=self.planner_user,
                queue_id=self.b.pk,
                employee_id=self.people[0].pk,
                day=MON,
            )
        RosterWeek.objects.update(status=RosterStatus.PUBLISHED)

    @property
    def blend(self) -> Decimal:
        return sum(self.rates.values(), Decimal(0)) / len(self.rates)


def get(role: Role, **params: str) -> Any:
    return login(role).get(SAVINGS, params or {"month": MONTH})


def cents(value: Decimal) -> float:
    return float(value.quantize(Decimal("0.01")))


@pytest.fixture
def executives_on(settings: Any) -> None:
    settings.WFM_EXECUTIVE_COST_TOTALS = True


# --- who may see it ---------------------------------------------------------------------------


def test_planners_and_admins_see_it_others_are_refused() -> None:
    World()
    for role in (Role.ADMIN, Role.PLANNER):
        assert get(role).status_code == 200, role
    for role in (Role.LEAD, Role.AGENT, Role.CUSTOMER_OPS):
        assert get(role).status_code == 403, role


def test_executives_are_refused_until_it_is_switched_on() -> None:
    World()
    response = get(Role.EXECUTIVE)
    assert response.status_code == 403
    assert response.json()["code"] == "cost.not_enabled"


def test_executives_see_it_once_switched_on(executives_on: None) -> None:
    World()
    assert get(Role.EXECUTIVE).status_code == 200


def test_a_month_starts_on_its_first() -> None:
    World()
    assert get(Role.PLANNER, month="2026-05-25").status_code == 422


# --- the figures ------------------------------------------------------------------------------


def test_idle_time_compares_people_on_the_phones_with_the_need_before_shrinkage() -> None:
    world = World()
    # The forecast's shrinkage figure is higher; the on-the-phones need is what counts.
    ForecastInterval.objects.filter(version__queue=world.a, required=2).update(required=3)
    body = get(Role.PLANNER).json()
    row = next(q for q in body["queues"] if q["queue"] == "QueueA")["figures"]
    idle_slots = 6 * D1_SLOTS - 2  # six on the phones all day, two needed at 10:00 only
    assert row["idleHours"] == idle_slots / 2
    assert row["idleCost"]["rands"] == cents(world.blend * Decimal(idle_slots) / 2)
    assert row["rosterHours"] == 6 * 8.0
    expected_cost = sum((r * 8 for r in world.rates.values()), Decimal(0))
    assert row["rosterCost"]["rands"] == cents(expected_cost)
    assert body["basis"] == "modelled"
    assert body["rounded"] is False
    assert body["priced"] is True
    assert body["total"] == body["toDate"]  # May is in the past


def test_borrowed_cover_of_a_shortfall_is_a_range_from_ordinary_to_overtime_rate() -> None:
    world = World(borrow=True)
    body = get(Role.PLANNER).json()
    row = next(q for q in body["queues"] if q["queue"] == "QueueB")["figures"]
    assert row["closedHours"] == 0.5  # one borrowed person covers the one needed at 10:00
    multiplier = pricing.multiplier(pricing.WEEKDAY, ordinarily_works_sundays=False, rules=Rules())
    assert row["closedValueLow"]["rands"] == cents(world.blend / 2)
    assert row["closedValueHigh"]["rands"] == cents(world.blend * multiplier / 2)
    # The rest of that borrowed day on QueueB is idle: nobody else is needed there.
    assert row["idleHours"] == (D1_SLOTS - 1) / 2


def test_a_month_with_no_salaries_is_not_priced() -> None:
    World()
    EmployeePay.objects.all().delete()
    body = get(Role.PLANNER).json()
    assert body["priced"] is False
    assert body["incomplete"] is True
    assert body["total"]["idleCost"]["rands"] is None
    assert body["total"]["rosterCost"]["rands"] is None  # a dash, never R0
    assert body["total"]["idleHours"] > 0  # the time is still measured


def test_overtime_spent_matches_the_overtime_screen_to_the_cent() -> None:
    world = World()
    OvertimeRequest.objects.create(
        employee=world.people[0],
        day=MON,
        start_time=time(18, 0),
        end_time=time(19, 0),
        minutes=60,
        status=OvertimeStatus.APPROVED,
        requested_by=world.planner_user,
        approved_cost=Decimal("300.55"),
    )
    mine = get(Role.PLANNER).json()["overtime"]["spent"]["rands"]
    screen = login(Role.PLANNER).get("/api/v1/overtime/summary", {"month": MONTH}).json()
    assert mine == screen["totalRands"] == 300.55


# --- borrowing is recorded on the shift ---------------------------------------------------------


def test_a_lent_shift_remembers_its_queue_and_is_its_own_again_when_moved_back() -> None:
    world = World()
    RosterWeek.objects.update(status=RosterStatus.DRAFT)
    who = world.people[0]
    roster_services.move_to_queue(
        user=world.planner_user, queue_id=world.b.pk, employee_id=who.pk, day=MON
    )
    shift = ShiftAssignment.objects.select_related("roster_week").get(employee=who)
    assert shift.origin_queue_id == world.a.pk
    assert shift.is_borrowed
    roster_services.move_to_queue(
        user=world.planner_user, queue_id=world.a.pk, employee_id=who.pk, day=MON
    )
    shift = ShiftAssignment.objects.select_related("roster_week").get(employee=who)
    assert not shift.is_borrowed


def test_a_swap_keeps_a_lent_shift_lent() -> None:
    world = World(borrow=True)
    lent = ShiftAssignment.objects.get(employee=world.people[0])
    other = ShiftAssignment.objects.get(employee=world.people[1])
    roster_services.exchange(lent, other)
    taken_over = ShiftAssignment.objects.select_related("roster_week").get(employee=world.people[1])
    assert taken_over.roster_week.queue_id == world.b.pk
    assert taken_over.is_borrowed


# --- what an executive sees (ADR 0006) ----------------------------------------------------------


def test_an_executive_gets_rounded_totals_and_no_small_group(executives_on: None) -> None:
    World(borrow=True)
    body = get(Role.EXECUTIVE).json()
    assert body["rounded"] is True
    total = body["total"]["rosterCost"]
    assert total["withheld"] is False
    assert total["rands"] % 10_000 == 0
    assert body["total"]["idleCost"]["rands"] % 1_000 == 0
    # QueueB rests on one person; QueueA then goes too, or the total less A would give B back.
    rows = {q["queue"]: q["figures"]["rosterCost"] for q in body["queues"]}
    assert rows == {
        "QueueA": {"rands": None, "withheld": True},
        "QueueB": {"rands": None, "withheld": True},
    }
    exact = {q["queue"]: q["figures"]["rosterCost"] for q in get(Role.PLANNER).json()["queues"]}
    assert all(not m["withheld"] and m["rands"] for m in exact.values())


def test_an_executive_never_sees_a_total_of_fewer_than_five(executives_on: None) -> None:
    World(people=4)
    body = get(Role.EXECUTIVE).json()
    assert body["total"]["rosterCost"] == {"rands": None, "withheld": True}
    assert body["toDate"]["rosterCost"]["withheld"] is True
    assert body["priced"] is False  # four salaries are too few for a blended rate


def test_overtime_of_one_person_is_withheld_from_an_executive(executives_on: None) -> None:
    world = World()
    OvertimeRequest.objects.create(
        employee=world.people[0],
        day=MON,
        start_time=time(18, 0),
        end_time=time(19, 0),
        minutes=60,
        status=OvertimeStatus.APPROVED,
        requested_by=world.planner_user,
        approved_cost=Decimal("300.00"),
    )
    overtime = get(Role.EXECUTIVE).json()["overtime"]
    assert overtime["spent"] == {"rands": None, "withheld": True}
    assert overtime["left"]["withheld"] is True


def test_no_rate_or_salary_appears_in_what_an_executive_receives(executives_on: None) -> None:
    world = World(borrow=True)
    text = json.dumps(get(Role.EXECUTIVE).json())
    for emp_no, rate in world.rates.items():
        assert emp_no not in text
        assert str(rate.quantize(Decimal("0.01"))) not in text
    for salary in SALARIES:
        assert str(salary) not in text


def test_an_executive_view_is_audited_without_any_figure(executives_on: None) -> None:
    World()
    get(Role.EXECUTIVE)
    [event] = AuditEvent.objects.filter(action=Action.COST_VIEWED)
    assert event.actor_role == Role.EXECUTIVE
    assert event.reason == "month 2026-05"
    get(Role.PLANNER)  # planners already see per-person cost: their view is not this event
    assert AuditEvent.objects.filter(action=Action.COST_VIEWED).count() == 1
