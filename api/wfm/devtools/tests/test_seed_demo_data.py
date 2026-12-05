from datetime import date, datetime, time, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

import pytest
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db.models import Sum
from django.test import override_settings
from django.utils import timezone

from wfm.audit.models import AuditEvent
from wfm.devtools.demo_history import outage_day, recorder_gap_day
from wfm.devtools.management.commands.seed_demo_data import Command as SeedCommand
from wfm.devtools.management.commands.seed_demo_data import planning_monday
from wfm.forecasting.models import ForecastStatus, ForecastVersion
from wfm.people.models import LeaveRequest, LeaveStatus, SwapRequest, SwapStatus
from wfm.scheduling.models import Employee, RosterStatus, RosterWeek, ShiftAssignment
from wfm.servicedesk.models import WorkItem
from wfm.telephony.models import IntervalActual, Queue

pytestmark = pytest.mark.django_db

PASSWORD = "demo-password-123"


@pytest.fixture
def seeded() -> None:
    with override_settings(DEBUG=True):
        call_command("seed_demo", password=PASSWORD)
        call_command("seed_demo_data")


def _offered_on(queue: Queue, day: date) -> int:
    zone = ZoneInfo(settings.TIME_ZONE)
    start = datetime.combine(day, time(0, 0), tzinfo=zone)
    rows = IntervalActual.objects.filter(
        queue=queue, interval_start__gte=start, interval_start__lt=start + timedelta(days=1)
    )
    return rows.aggregate(total=Sum("offered"))["total"] or 0


@override_settings(DEBUG=False)
def test_the_demo_plans_from_this_weeks_monday_whatever_the_day() -> None:
    monday = date(2026, 11, 30)
    for offset in range(7):  # Saturday and Sunday included
        assert planning_monday(monday + timedelta(days=offset)) == monday


def test_refuses_outside_development(monkeypatch: pytest.MonkeyPatch) -> None:
    # Invented data in a real customer's database would be mistaken for theirs.
    monkeypatch.delenv("WFM_ALLOW_DEMO_SEED", raising=False)
    with pytest.raises(CommandError, match="disabled"):
        call_command("seed_demo_data")


@override_settings(DEBUG=True)
def test_needs_the_demo_logins_first() -> None:
    with pytest.raises(CommandError, match="seed_demo"):
        call_command("seed_demo_data")


def _counts() -> tuple[int, ...]:
    return (
        Queue.objects.count(),
        Employee.objects.count(),
        IntervalActual.objects.count(),
        ForecastVersion.objects.count(),
        ShiftAssignment.objects.count(),
        LeaveRequest.objects.count(),
        AuditEvent.objects.count(),
    )


def test_a_second_run_on_a_current_demo_adds_nothing(seeded: None) -> None:
    # Failure caught: a second run doubling everything, or refusing so a demo cannot be refreshed.
    before = _counts()
    out = StringIO()
    with override_settings(DEBUG=True):
        call_command("seed_demo_data", stdout=out)
    assert "already up to date" in out.getvalue()
    assert _counts() == before


def test_a_stale_demo_is_brought_up_to_date_without_touching_what_is_there(
    seeded: None,
) -> None:
    # Two weeks on, "this week" had no forecast and no roster, so every screen opened empty.
    command = SeedCommand(stdout=StringIO())
    cast = command._cast()
    zone = ZoneInfo(settings.TIME_ZONE)
    later = timezone.localdate() + timedelta(days=14)
    week0 = later - timedelta(days=later.weekday())
    shifts_before = set(ShiftAssignment.objects.values_list("pk", flat=True))

    assert command.roll_forward(cast, later, zone) is True

    support = Queue.objects.get(name="Service Desk")
    yesterday = later - timedelta(days=1)
    assert _offered_on(support, yesterday) > 0  # history reaches yesterday
    for queue in Queue.objects.all():
        live = ForecastVersion.objects.get(queue=queue, status=ForecastStatus.PUBLISHED)
        assert live.date_from <= week0
        assert live.date_to >= week0 + timedelta(days=20)
        for week in range(3):
            start = week0 + timedelta(days=7 * week)
            assert ShiftAssignment.objects.filter(
                roster_week__queue=queue, roster_week__week_start=start
            ).exists(), (queue.name, start)
        for week in range(2):
            assert (
                RosterWeek.objects.get(
                    queue=queue, week_start=week0 + timedelta(days=7 * week)
                ).status
                == RosterStatus.PUBLISHED
            )
    # Only added: every shift that was there is still there.
    assert shifts_before <= set(ShiftAssignment.objects.values_list("pk", flat=True))
    assert AuditEvent.objects.filter(reason="Invented demo data brought up to date").count() == 1
    # And a second roll on the same day finds nothing to do.
    assert command.roll_forward(cast, later, zone) is False


def test_a_failure_halfway_leaves_nothing_behind(monkeypatch: pytest.MonkeyPatch) -> None:
    # Failure caught: a half-built demo that then refused every re-run.
    with override_settings(DEBUG=True):
        call_command("seed_demo", password=PASSWORD)
        before = _counts()

        def boom(*args: object, **kwargs: object) -> None:
            raise RuntimeError("refused halfway")

        monkeypatch.setattr(SeedCommand, "_leave", boom)
        with pytest.raises(RuntimeError, match="halfway"):
            call_command("seed_demo_data", stdout=StringIO())
        assert _counts() == before
        monkeypatch.undo()
        call_command("seed_demo_data", stdout=StringIO())  # and it simply runs again
    assert Queue.objects.count() == 3


def test_history_has_the_real_life_shapes_a_planner_expects(seeded: None) -> None:
    today = timezone.localdate()
    support = Queue.objects.get(name="Service Desk")
    assert Queue.objects.count() == 3
    # A recorder outage is a day with NO rows (not observed), unlike a quiet day with few calls.
    gap = recorder_gap_day(today)
    assert not IntervalActual.objects.filter(
        queue=support, interval_start__date__range=(gap, gap)
    ).exists()
    # An outage day carries far more calls than the same weekday a week later.
    outage = outage_day(today)
    assert _offered_on(support, outage) > 1.4 * _offered_on(support, outage + timedelta(days=7))
    # Every row is internally consistent: nobody answered who was not offered.
    for row in IntervalActual.objects.all().iterator():
        assert row.answered + row.abandoned == row.offered
        assert row.answered_in_sl <= row.answered


def test_forecasts_are_live_and_rosters_are_in_the_planned_states(seeded: None) -> None:
    live = ForecastVersion.objects.filter(status=ForecastStatus.PUBLISHED)
    assert live.count() == 3
    statuses = {
        (week.week_start, week.queue.name): week.status for week in RosterWeek.objects.all()
    }
    # This week's Monday on any day, weekends too: the dashboard and the agent's schedule open on
    # this week. Failure caught: seeding on a Saturday rostered from next week ("0 of 3").
    today = timezone.localdate()
    week0 = today - timedelta(days=today.weekday())
    assert planning_monday(today) == week0
    for name in ("Service Desk", "Billing Support", "Night Desk"):
        assert statuses[(week0, name)] == RosterStatus.PUBLISHED
        assert statuses[(week0 + timedelta(days=7), name)] == RosterStatus.PUBLISHED
        assert statuses[(week0 + timedelta(days=14), name)] == RosterStatus.DRAFT
    assert not ShiftAssignment.objects.filter(
        day__gte=week0 + timedelta(days=21)
    ).exists()  # the fourth week is left for the presenter to plan
    # Nobody works more hours than their contract, in any week (the rules ran, not bypassed).
    per_week: dict[tuple[int, object], int] = {}
    for a in ShiftAssignment.objects.select_related("template", "roster_week"):
        key = (a.employee_id, a.roster_week.week_start)
        per_week[key] = per_week.get(key, 0) + a.template.paid_minutes
    hours = {e.pk: float(e.weekly_hours) * 60 for e in Employee.objects.all()}
    assert all(minutes <= hours[pk] for (pk, _), minutes in per_week.items())


def test_leave_is_in_every_state_and_approved_leave_is_off_the_roster(seeded: None) -> None:
    states = set(LeaveRequest.objects.values_list("status", flat=True))
    assert states == {
        LeaveStatus.APPROVED,
        LeaveStatus.PENDING,
        LeaveStatus.REJECTED,
        LeaveStatus.CANCELLED,
    }
    assert LeaveRequest.objects.filter(status=LeaveStatus.PENDING).count() == 2
    for leave in LeaveRequest.objects.filter(status=LeaveStatus.APPROVED):
        assert not ShiftAssignment.objects.filter(
            employee=leave.employee, day__range=(leave.start_date, leave.end_date)
        ).exists()


def test_service_desk_has_open_overdue_and_closed_work(seeded: None) -> None:
    now = timezone.now()
    assert WorkItem.objects.filter(closed_at__isnull=False).exists()
    assert WorkItem.objects.filter(closed_at__isnull=True, due_at__lt=now).exists()
    assert WorkItem.objects.filter(closed_at__isnull=True, due_at__gt=now).exists()


def test_the_seeding_is_audited_and_the_chain_still_verifies(seeded: None) -> None:
    # The seed went through the audited services; a broken chain would mean it bypassed them.
    assert AuditEvent.objects.filter(action="system.seed_demo_data").count() == 1
    assert AuditEvent.objects.filter(action="roster.assigned").exists()
    call_command("audit_verify")


def test_swaps_are_in_the_states_a_demo_needs_and_the_approved_one_moved_the_roster(
    seeded: None,
) -> None:
    states = list(SwapRequest.objects.values_list("status", flat=True))
    assert SwapStatus.OPEN in states
    assert SwapStatus.AWAITING_APPROVAL in states
    assert SwapStatus.APPROVED in states
    # The open requests are ones the demo agent could take, so their board has something on it.
    from django.contrib.auth import get_user_model

    from wfm.people import swap_selectors

    agent = get_user_model().objects.get(username="agent")
    assert swap_selectors.board(agent), "the demo agent's board should not be empty"
    # The approved swap really happened: each person now holds the other's shift.
    done = SwapRequest.objects.get(status=SwapStatus.APPROVED)
    assert done.to_employee is not None
    assert done.to_day is not None
    assert ShiftAssignment.objects.filter(
        employee=done.to_employee, day=done.from_day, template=done.from_template
    ).exists()
    assert ShiftAssignment.objects.filter(
        employee=done.from_employee, day=done.to_day, template=done.to_template
    ).exists()


def test_declared_availability_is_in_the_data_and_the_roster_respected_it(seeded: None) -> None:
    from wfm.people.models import Availability

    # Part-timers cannot work Thursday or Friday, the demo agent never works Sundays.
    assert Availability.objects.filter(kind="unavailable").exists()
    assert Availability.objects.filter(kind="preferred", employee__emp_no="DEMO-AGENT").exists()
    for window in Availability.objects.filter(kind="unavailable"):
        worked = ShiftAssignment.objects.filter(
            employee=window.employee, day__week_day__isnull=False
        )
        assert not [a for a in worked if a.day.weekday() == window.weekday]


def test_contracts_hold_the_queues_to_their_promises_and_billing_is_the_one_at_risk(
    seeded: None,
) -> None:
    from django.contrib.auth import get_user_model

    from wfm.contracts import selectors as contract_selectors

    planner = get_user_model().objects.get(username="planner")
    week = planning_monday(timezone.localdate())
    rows = {r.contract.name: r for r in contract_selectors.contract_rows(planner, week)}
    assert set(rows) == {"Member support", "Claims line"}
    # The promise is written onto the queues the contract holds.
    billing = Queue.objects.get(name="Billing Support")
    assert (float(billing.sl_target_pct), billing.sl_threshold_s) == (90.0, 30)
    # Billing is short of people all week by design, so its contract is at risk.
    assert rows["Claims line"].at_risk
    assert rows["Claims line"].gap > 0


def test_the_demo_customer_ops_manager_sees_only_their_assigned_customer(seeded: None) -> None:
    # Failure caught: a demo account that sees every customer, hiding the scoping from a viewer.
    from django.contrib.auth import get_user_model

    from wfm.contracts import selectors as contract_selectors

    casey = get_user_model().objects.get(username="customerops")
    names = [c.name for c in contract_selectors.customers(casey)]
    assert names == ["Demo Health Group"]


def test_each_lead_has_swap_work_from_their_own_team(seeded: None) -> None:
    # Failure caught: a demo where one lead sees every swap and the other none, so the two-team
    # approval flow (a lead decides only for their own people) cannot be shown.
    from django.contrib.auth import get_user_model

    users = get_user_model().objects
    for username in ("lead", "lead2"):
        mine = SwapRequest.objects.for_user(users.get(username=username))
        assert mine.exclude(from_employee__user__username=username).exists(), username
    waiting = SwapRequest.objects.filter(status=SwapStatus.AWAITING_APPROVAL)
    assert waiting.exists()
    for swap in waiting:
        decider = swap.from_employee.manager
        assert decider is not None, "a waiting swap must have a lead who can decide it"


def test_money_and_people_planning_screens_have_something_to_show(seeded: None) -> None:
    # Failure caught: Overtime, standby, the payroll file, Hiring plan, Continuity and Wellbeing
    # opening empty in a client demo.
    from wfm.accounts.models import User
    from wfm.capacity.models import HiringPlan
    from wfm.continuity.models import BackupMember, BackupTeam
    from wfm.overtime.models import EmployeePay, OvertimeRequest, OvertimeStatus, StandbyShift
    from wfm.skills.wellbeing_selectors import prompts

    assert EmployeePay.objects.count() >= 10
    states = set(OvertimeRequest.objects.values_list("status", flat=True))
    assert {OvertimeStatus.APPROVED, OvertimeStatus.PENDING, OvertimeStatus.REJECTED} <= states
    assert OvertimeRequest.objects.filter(worked_minutes__isnull=False).exists()  # reconciled
    assert StandbyShift.objects.count() >= 4
    assert StandbyShift.objects.filter(call_out_minutes__gt=0).exists()
    assert HiringPlan.objects.count() == 1
    assert BackupTeam.objects.count() == Queue.objects.count()
    assert BackupMember.objects.count() >= Queue.objects.count()
    # Some backups can work away from the office, so a failed site is partly covered.
    assert BackupMember.objects.filter(employee__work_mode="hybrid").count() >= Queue.objects.count()
    planner = User.objects.get(username="planner")
    codes = {f.code for p in prompts(planner, today=timezone.localdate()) for f in p.flags}
    assert {"repeated_overtime", "rising_absence"} <= codes


def test_an_older_demo_gets_the_money_and_planning_set_on_its_next_run(seeded: None) -> None:
    # Failure caught: a demo seeded before these screens existed staying empty for ever.
    from wfm.capacity.models import HiringPlan
    from wfm.continuity.models import BackupTeam

    HiringPlan.objects.all().delete()
    BackupTeam.objects.all().delete()
    command = SeedCommand(stdout=StringIO())
    assert command.roll_forward(command._cast(), timezone.localdate(), ZoneInfo(settings.TIME_ZONE))
    assert HiringPlan.objects.count() == 1
    assert BackupTeam.objects.count() == Queue.objects.count()
    assert not command.roll_forward(
        command._cast(), timezone.localdate(), ZoneInfo(settings.TIME_ZONE)
    )
