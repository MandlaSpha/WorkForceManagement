"""Fill a development database with an invented, believable contact centre (development only).

Run after `seed_demo` (it needs the demo planner and lead). Nothing here comes from real data:
names are made up from word lists, volumes from a seeded random generator. Writes go through the
real services where there is one (employees, forecasts, roster, leave, events), so the demo also
exercises the rules and fills the audit trail the way real use would.

What a presenter gets to talk about (see docs/08-WALKTHROUGH.md):
- 12 weeks of call history for three queues, with peaks, a busy Monday, public holidays,
  month-end pressure, an outage day and a day the recorder was down.
- Staff: full-time, part-time and seasonal, some skilled on two queues.
- Forecasts for this week and the next three, published, and two campaign events that move them.
- Rosters: this week and next published (next Monday deliberately short, next Thursday
  deliberately over-staffed), the week after still in draft, the fourth not started.
- Leave in every state: approved and already applied to the roster, waiting with a visible effect
  on coverage, rejected, cancelled, and taken in the past.
- A service desk with open, overdue and closed tickets in two pools.
- Money and people planning: salaries on file for the Support floor, a standby allowance and a
  month's overtime budget; overtime in every state (approved and reconciled, approved, waiting,
  turned down); standby days with a call-out; a hiring plan; a backup team per queue; and enough
  overtime and sick leave in the last four weeks that the Wellbeing screen has prompts.

Reliable as a trial tenant: a first run is all or nothing (one transaction, so a failure leaves
the database as it was and the command can simply be run again). Running it again on a database
that already has the demo brings the demo up to today instead: call history up to yesterday,
a forecast reaching the rostered weeks, rosters for this week and the next two, and this week and
next published; the money and people-planning set above is added if a demo does not have it yet.
It only adds, never deletes or edits what a presenter changed, and does nothing when the demo is
already current. Leave, swaps and tickets are not topped up.
"""

from __future__ import annotations

import os
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from wfm.accounts.models import User
from wfm.audit import services as audit
from wfm.audit.models import ActorType
from wfm.capacity import hiring_services
from wfm.capacity.models import HiringPlan
from wfm.continuity import services as continuity_services
from wfm.continuity.models import BackupTeam
from wfm.contracts import services as contract_services
from wfm.core.errors import ApiError
from wfm.devtools.demo_history import SHAPES, build_history
from wfm.forecasting import event_services
from wfm.forecasting import services as forecast_services
from wfm.forecasting.models import ForecastInterval, ForecastStatus, ForecastVersion
from wfm.overtime import reconcile_services, standby_services
from wfm.overtime import services as overtime_services
from wfm.overtime.models import EmployeePay, OvertimeRequest, StandbyShift
from wfm.people import availability_services, swap_services
from wfm.people import services as leave_services
from wfm.people.models import LeaveRequest, LeaveStatus, LeaveType
from wfm.scheduling import roster_services
from wfm.scheduling import services as scheduling_services
from wfm.scheduling.models import (
    ContractType,
    Employee,
    EmployeeSkill,
    RosterStatus,
    RosterWeek,
    ShiftAssignment,
    ShiftTemplate,
    WorkMode,
)
from wfm.scheduling.services import SkillInput
from wfm.servicedesk.models import ServicePool, WorkItem
from wfm.telephony.models import IntervalActual, Queue

SHIFTS = (  # code, start, end, paid minutes (a break is unpaid)
    ("D1", time(7, 0), time(15, 30), 480),
    ("D2", time(9, 0), time(17, 30), 480),
    ("D3", time(11, 0), time(19, 30), 480),
    ("N1", time(18, 0), time(3, 0), 480),
    ("N2", time(21, 0), time(6, 0), 480),
)
SHIFTS_OF_QUEUE = {
    "Service Desk": ("D1", "D2", "D3"),
    "Billing Support": ("D1", "D2"),
    "Night Desk": ("N1", "N2"),
}
# Staff per queue: (full-time, part-time, seasonal). Billing's last four also work Support.
HEADCOUNT = {"Service Desk": (30, 4, 6), "Billing Support": (12, 2, 0), "Night Desk": (8, 0, 0)}
FORECAST_DAYS = 28
FIRST = [
    "Thandi",
    "Pieter",
    "Lerato",
    "Sipho",
    "Anele",
    "Johan",
    "Naledi",
    "Kagiso",
    "Zanele",
    "Willem",
    "Palesa",
    "Bongani",
    "Marlene",
    "Themba",
    "Ayesha",
    "Dumisani",
    "Karabo",
    "Hendrik",
    "Lindiwe",
    "Tshepo",
    "Nomsa",
    "Ruan",
    "Refilwe",
    "Sizwe",
]
LAST = [
    "Dlamini",
    "Botha",
    "Mokoena",
    "Naidoo",
    "Khumalo",
    "Venter",
    "Mahlangu",
    "Pretorius",
    "Sithole",
    "Nel",
    "Molefe",
    "Jacobs",
    "Zulu",
    "Steyn",
    "Ndlovu",
    "Fourie",
    "Radebe",
    "Coetzee",
    "Mthembu",
    "Pillay",
    "Maseko",
    "Joubert",
    "Tshabalala",
    "Smit",
]
# Rostering aims at this share of the forecast need, by (week index, weekday). Next Monday is
# short on purpose, next Thursday over-staffed, to give the roster and dashboard something to show.
SHORT_MONDAY = (1, 0, 0.8)
LONG_THURSDAY = (1, 3, 1.3)
ROSTERED_WEEKS = 3


@dataclass
class Cast:
    planner: User
    lead: User
    admin: User
    lead2: User | None = None


def planning_monday(today: date) -> date:
    """The Monday of this week, whatever day the demo is seeded on. The whole week is forecast
    and rostered, days already past included (as if planned last week), so "this week" on the
    dashboard and the agent's schedule is never empty. Jumping to next week on a weekend made the
    dashboard read "Rosters published 0 of 3" on a Saturday."""
    return today - timedelta(days=today.weekday())


class Command(BaseCommand):
    help = "Fill a development database with an invented, believable contact centre."

    def handle(self, *args: Any, **options: Any) -> None:
        if not (settings.DEBUG or os.environ.get("WFM_ALLOW_DEMO_SEED") == "1"):
            raise CommandError("Demo seeding is disabled here (set WFM_ALLOW_DEMO_SEED=1).")
        cast = self._cast()
        today = timezone.localdate()
        zone = ZoneInfo(settings.TIME_ZONE)
        if Queue.objects.filter(name__in=[s.name for s in SHAPES]).exists():
            changed = self.roll_forward(cast, today, zone)
            self.stdout.write(
                self.style.SUCCESS("Demo data brought up to date.")
                if changed
                else "The demo data is already up to date."
            )
            return
        # All or nothing: a refusal halfway must not leave a half-built demo that blocks a re-run.
        # The audit insert holds its lock until this commits, which is fine for a seed.
        with transaction.atomic():
            self._seed(cast, today, zone)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))

    def _seed(self, cast: Cast, today: date, zone: ZoneInfo) -> None:
        queues = self._queues_and_history(today, zone)
        self.stdout.write("History written.")
        self._shifts(cast)
        staff = self._staff(cast, queues, today)
        self.stdout.write(f"{sum(len(v) for v in staff.values())} staff created.")
        self._forecasts_and_events(cast, queues, today)
        self.stdout.write("Forecasts published.")
        self._rosters(cast, queues, staff, today)
        self.stdout.write("Rosters built.")
        floor = {p.emp_no: p for p in staff["Service Desk"] if p.user_id is not None}
        order = [
            "DEMO-AGENT6",
            "DEMO-AGENT3",
            "DEMO-AGENT7",
            "DEMO-AGENT2",
            "DEMO-AGENT8",
            "DEMO-AGENT4",
        ]
        first = [floor[e] for e in order if e in floor]
        rest = [p for p in staff["Service Desk"] if p not in first]
        # Each lead has waiting requests from their own team; the rest come from the bulk staff.
        self._leave(cast, [*first, *rest], today)
        self.stdout.write("Leave in every state.")
        self._contracts(cast, queues)
        self.stdout.write("Customers and contracts.")
        self._swaps(cast, queues["Service Desk"], today)
        self.stdout.write("Shift swaps in every state.")
        self._service_desk(today, zone)
        self.extras(cast, queues, staff, today)
        self.stdout.write("Overtime, standby, hiring plan, backup teams and wellbeing.")
        audit.record(
            actor=None,
            action="system.seed_demo_data",
            actor_type=ActorType.SYSTEM,
            reason="Invented demo data created",
        )

    # --- bringing an existing demo up to today -------------------------------------------------

    @transaction.atomic
    def roll_forward(self, cast: Cast, today: date, zone: ZoneInfo) -> bool:
        """Top the demo up to `today`. Returns whether anything was added."""
        queues = {q.name: q for q in Queue.objects.filter(name__in=[s.name for s in SHAPES])}
        missing = sorted({s.name for s in SHAPES} - set(queues))
        if missing:
            raise CommandError(
                f"The demo is incomplete (no {', '.join(missing)}). Use a fresh database."
            )
        week0 = planning_monday(today)
        rows = self._top_up_history(queues, today, zone)
        forecasts = self._top_up_forecasts(cast, queues, week0)
        weeks = self._top_up_rosters(cast, queues, week0, zone)
        extras = self.extras(cast, queues, self._existing_staff(queues), today)
        if not (rows or forecasts or weeks or extras):
            return False
        self.stdout.write(
            f"Added {rows} half-hours of history, {forecasts} forecasts, {weeks} roster weeks"
            + (f", and {', '.join(extras)}." if extras else ".")
        )
        audit.record(  # last write of the transaction
            actor=None,
            action="system.seed_demo_data",
            actor_type=ActorType.SYSTEM,
            reason="Invented demo data brought up to date",
        )
        return True

    def _top_up_history(self, queues: dict[str, Queue], today: date, zone: ZoneInfo) -> int:
        """Call history for the days since the last one recorded, up to yesterday."""
        added = 0
        for shape in SHAPES:
            queue = queues[shape.name]
            last = IntervalActual.objects.filter(queue=queue).aggregate(at=Max("interval_start"))[
                "at"
            ]
            last_day = last.astimezone(zone).date() if last else None
            rows = [
                r
                for r in build_history(queue, shape, today, zone)
                if last_day is None or r.interval_start.date() > last_day
            ]
            IntervalActual.objects.bulk_create(rows, batch_size=2000, ignore_conflicts=True)
            added += len(rows)
        return added

    def _top_up_forecasts(self, cast: Cast, queues: dict[str, Queue], week0: date) -> int:
        """A fresh published forecast for each queue whose live one stops short of the rostered
        weeks (publishing it retires the old one)."""
        needed_to = week0 + timedelta(days=ROSTERED_WEEKS * 7 - 1)
        made = 0
        for queue in queues.values():
            live = ForecastVersion.objects.filter(
                queue=queue, status=ForecastStatus.PUBLISHED
            ).first()
            if live is not None and live.date_from <= week0 and live.date_to >= needed_to:
                continue
            self._publish_forecast(cast, queue, week0)
            made += 1
        return made

    def _top_up_rosters(
        self, cast: Cast, queues: dict[str, Queue], week0: date, zone: ZoneInfo
    ) -> int:
        """Roster each of the three weeks that has no shifts yet for a queue, then publish this
        week and next where they are drafts with shifts. Weeks with shifts are left as they are."""
        shifts = {s.code: s for s in ShiftTemplate.objects.all()}
        staff = self._existing_staff(queues)
        built = 0
        for queue_name, queue in queues.items():
            need = self._need(queue, zone)
            for week in range(ROSTERED_WEEKS):
                start = week0 + timedelta(days=7 * week)
                if ShiftAssignment.objects.filter(
                    roster_week__queue=queue, roster_week__week_start=start
                ).exists():
                    continue
                self._roster_week(cast, queue, staff[queue_name], start, week, shifts, need)
                built += 1
            for week in range(2):
                draft = RosterWeek.objects.filter(
                    queue=queue,
                    week_start=week0 + timedelta(days=7 * week),
                    status=RosterStatus.DRAFT,
                ).first()
                if draft is not None and draft.assignments.exists():
                    roster_services.publish(
                        user=cast.planner, queue_id=queue.pk, week_start=draft.week_start
                    )
                    built += 1
        return built

    def _existing_staff(self, queues: dict[str, Queue]) -> dict[str, list[Employee]]:
        """Who works each queue, as the first run hired them: DEMO-001 onwards in HEADCOUNT
        order, and the demo leads and agents on the Support queue."""
        numbered = {
            e.emp_no: e
            for e in Employee.objects.filter(emp_no__regex=r"^DEMO-[0-9]{3}$").order_by("emp_no")
        }
        staff: dict[str, list[Employee]] = {}
        number = 0
        for queue_name, counts in HEADCOUNT.items():
            staff[queue_name] = []
            for _ in range(sum(counts)):
                number += 1
                person = numbered.get(f"DEMO-{number:03d}")
                if person is not None:
                    staff[queue_name].append(person)
        staff["Service Desk"].extend(
            Employee.objects.filter(user__isnull=False, emp_no__startswith="DEMO-")
            .exclude(emp_no__regex=r"^DEMO-[0-9]{3}$")
            .order_by("emp_no")
        )
        return staff

    # --- people who act ------------------------------------------------------------------------

    def _cast(self) -> Cast:
        users = {
            u.username: u
            for u in User.objects.filter(username__in=["planner", "lead", "lead2", "admin"])
        }
        if not {"planner", "lead", "admin"} <= set(users):
            raise CommandError("Run seed_demo first: it creates the planner, lead and admin.")
        return Cast(users["planner"], users["lead"], users["admin"], users.get("lead2"))

    # --- call history --------------------------------------------------------------------------

    @transaction.atomic
    def _queues_and_history(self, today: date, zone: ZoneInfo) -> dict[str, Queue]:
        queues: dict[str, Queue] = {}
        for shape in SHAPES:
            support = shape.name == "Service Desk"
            queues[shape.name] = Queue.objects.create(
                name=shape.name,
                confirmed=True,
                # Support's settings are confirmed; the others still show the "assumed" notice.
                settings_confirmed=support,
                sl_target_pct=Decimal("80"),
                sl_threshold_s=20,
                shrinkage_pct=Decimal("30"),
            )
            IntervalActual.objects.bulk_create(
                build_history(queues[shape.name], shape, today, zone), batch_size=2000
            )
        return queues

    # --- shifts and staff ----------------------------------------------------------------------

    def _shifts(self, cast: Cast) -> None:
        for code, start, end, paid in SHIFTS:
            scheduling_services.create_shift(
                user=cast.planner, code=code, start_time=start, end_time=end, paid_minutes=paid
            )

    def _staff(
        self, cast: Cast, queues: dict[str, Queue], today: date
    ) -> dict[str, list[Employee]]:
        rng = random.Random("wfm-demo-staff")
        names = [f"{a} {b}" for a in FIRST for b in LAST]
        rng.shuffle(names)
        number = 0
        staff: dict[str, list[Employee]] = {}
        # The people the demo logins stand for: two leads, each with a team of five agents.
        demo_floor = list(
            Employee.objects.filter(user__isnull=False, emp_no__startswith="DEMO-").order_by(
                "emp_no"
            )
        )
        for queue_name, (full, part, seasonal) in HEADCOUNT.items():
            queue = queues[queue_name]
            extra = (
                SkillInput(queues["Service Desk"].pk) if queue_name == "Billing Support" else None
            )
            made: list[Employee] = []
            for index in range(full + part + seasonal):
                number += 1
                is_part = full <= index < full + part
                is_seasonal = index >= full + part
                skills = [SkillInput(queue.pk)]
                if extra is not None and index >= full - 2:  # the last few cover both queues
                    skills.append(extra)
                made.append(
                    scheduling_services.create_employee(
                        user=cast.planner,
                        emp_no=f"DEMO-{number:03d}",
                        name=names[number],
                        contract_type=(
                            ContractType.SEASONAL if is_seasonal else ContractType.PERMANENT
                        ),
                        weekly_hours=Decimal("20") if is_part else Decimal("40"),
                        start_date=today - timedelta(days=30) if is_seasonal else None,
                        end_date=today + timedelta(days=75) if is_seasonal else None,
                        skills=skills,
                    )
                )
            staff[queue_name] = made
            for part_timer in made[full : full + part]:  # part-timers work Monday to Wednesday
                for weekday in (3, 4):
                    self._declare(cast, part_timer, weekday, "cannot", time(0, 0), time(0, 0))
        for floor_person in demo_floor:  # the demo leads and agents work the Support queue
            EmployeeSkill.objects.get_or_create(employee=floor_person, queue=queues["Service Desk"])
            staff["Service Desk"].append(floor_person)
        if (
            demo_floor
        ):  # the demo agent never works Sundays and would rather finish early on Fridays
            agent = next(p for p in demo_floor if p.emp_no == "DEMO-AGENT")
            self._declare(cast, agent, 6, "cannot", time(0, 0), time(0, 0))
            self._declare(cast, agent, 4, "would rather", time(15, 0), time(0, 0))
        return staff

    def _declare(
        self, cast: Cast, person: Employee, weekday: int, kind: str, start: time, end: time
    ) -> None:
        """Declare a weekly window for someone, as the planner would after being told."""
        availability_services.add_window(
            user=cast.planner,
            weekday=weekday,
            start=start,
            end=end,
            kind="unavailable" if kind == "cannot" else "preferred",
            employee_id=person.pk,
        )

    # --- forecasts and events ------------------------------------------------------------------

    def _forecasts_and_events(self, cast: Cast, queues: dict[str, Queue], today: date) -> None:
        pay_day = next(
            today + timedelta(days=n) for n in range(0, 62) if (today + timedelta(days=n)).day == 25
        )
        event_services.create_event(
            user=cast.planner,
            name="Month-end billing run",
            queue_id=queues["Billing Support"].pk,
            date_from=pay_day,
            date_to=pay_day + timedelta(days=5),
            uplift_pct=Decimal("30"),
        )
        event_services.create_event(
            user=cast.planner,
            name="SMS campaign",
            queue_id=queues["Service Desk"].pk,
            date_from=today + timedelta(days=8),
            date_to=today + timedelta(days=9),
            uplift_pct=Decimal("20"),
        )
        week0 = planning_monday(today)  # whole weeks, from this Monday (the rosters need it)
        for queue in queues.values():
            self._publish_forecast(cast, queue, week0)

    def _publish_forecast(self, cast: Cast, queue: Queue, week0: date) -> None:
        version = forecast_services.run_forecast(
            user=cast.planner,
            queue_id=queue.pk,
            date_from=week0,
            date_to=week0 + timedelta(days=FORECAST_DAYS - 1),
            label="Demo forecast",
        )
        forecast_services.publish_forecast(user=cast.planner, version_id=version.id)

    # --- rosters -------------------------------------------------------------------------------

    def _rosters(
        self,
        cast: Cast,
        queues: dict[str, Queue],
        staff: dict[str, list[Employee]],
        today: date,
    ) -> None:
        zone = ZoneInfo(settings.TIME_ZONE)
        shifts = {s.code: s for s in ShiftTemplate.objects.all()}
        week0 = planning_monday(today)
        for queue_name, queue in queues.items():
            need = self._need(queue, zone)
            for week in range(ROSTERED_WEEKS):
                start = week0 + timedelta(days=7 * week)
                self._roster_week(cast, queue, staff[queue_name], start, week, shifts, need)
            for week in range(2):  # this week and next are final; the third stays a draft
                roster_services.publish(
                    user=cast.planner,
                    queue_id=queue.pk,
                    week_start=week0 + timedelta(days=7 * week),
                )

    def _roster_week(
        self,
        cast: Cast,
        queue: Queue,
        people: Sequence[Employee],
        start: date,
        week: int,
        shifts: dict[str, ShiftTemplate],
        need: dict[datetime, int],
    ) -> None:
        """Roster one week of a queue. `week` counts from this week: next Monday is short on
        purpose and next Thursday over-staffed (SHORT_MONDAY, LONG_THURSDAY)."""
        covered: dict[datetime, int] = {}
        days_worked: dict[tuple[int, date], int] = {}
        codes = SHIFTS_OF_QUEUE[queue.name]
        for offset in range(7):
            day = start + timedelta(days=offset)
            scale = 1.0
            if (week, day.weekday()) == SHORT_MONDAY[:2]:
                scale = SHORT_MONDAY[2]
            if (week, day.weekday()) == LONG_THURSDAY[:2]:
                scale = LONG_THURSDAY[2]
            self._roster_day(
                cast, queue, people, day, start, shifts, codes, need, covered, days_worked, scale
            )

    def _need(self, queue: Queue, zone: ZoneInfo) -> dict[datetime, int]:
        live = ForecastInterval.objects.filter(
            version__queue=queue, version__status=ForecastStatus.PUBLISHED
        )
        return {
            row.interval_start.astimezone(zone): row.required_raw or 0
            for row in live.only("interval_start", "required_raw")
        }

    def _roster_day(
        self,
        cast: Cast,
        queue: Queue,
        people: Sequence[Employee],
        day: date,
        week0: date,
        shifts: dict[str, ShiftTemplate],
        codes: Sequence[str],
        need: dict[datetime, int],
        covered: dict[datetime, int],
        days_worked: dict[tuple[int, date], int],
        scale: float,
    ) -> None:
        """Add shifts to the day one at a time, each the one that closes the most remaining gap,
        until the forecast need (times `scale`) is met or nobody suitable is left."""
        week_start = day - timedelta(days=day.weekday())
        zone = ZoneInfo(settings.TIME_ZONE)

        def slots(code: str) -> list[datetime]:
            template = shifts[code]
            start = datetime.combine(day, template.start_time, tzinfo=zone)
            end = datetime.combine(day, template.end_time, tzinfo=zone)
            if end <= start:
                end += timedelta(days=1)
            count = int((end - start).total_seconds() // 1800)
            return [start + timedelta(minutes=30 * n) for n in range(count)]

        def gain(code: str) -> float:
            return sum(
                min(1.0, max(0.0, need.get(s, 0) * scale - covered.get(s, 0))) for s in slots(code)
            )

        tried: set[int] = set()
        while True:
            best = max(codes, key=gain)
            if gain(best) < 4:  # less than two hours of real gap: not worth a shift
                return
            candidates = sorted(
                (p for p in people if p.pk not in tried),
                key=lambda p: (
                    days_worked.get((p.pk, week_start), 0),
                    (p.pk + day.toordinal()) % 7,
                ),
            )
            for person in candidates:
                tried.add(person.pk)
                limit = int(float(person.weekly_hours) * 60 // 480)
                if days_worked.get((person.pk, week_start), 0) >= limit:
                    continue
                try:
                    roster_services.assign(
                        user=cast.planner,
                        queue_id=queue.pk,
                        employee_id=person.pk,
                        day=day,
                        template_id=shifts[best].pk,
                    )
                except ApiError:
                    continue  # a rule refused this person today: try the next
                days_worked[(person.pk, week_start)] = (
                    days_worked.get((person.pk, week_start), 0) + 1
                )
                for s in slots(best):
                    covered[s] = covered.get(s, 0) + 1
                break
            else:
                return

    # --- leave ---------------------------------------------------------------------------------

    def _leave(self, cast: Cast, people: Sequence[Employee], today: date) -> None:
        kinds = {t.code: t.pk for t in LeaveType.objects.all()}
        monday = today - timedelta(days=today.weekday()) + timedelta(days=7)  # next Monday

        def ask(person: Employee, kind: str, start: date, end: date) -> Any:
            return leave_services.apply(
                user=cast.planner,
                leave_type_id=kinds[kind],
                start=start,
                end=end,
                employee_id=person.pk,
            )

        # Approved, and already taken off next week's roster.
        approved = ask(people[0], "annual", monday + timedelta(days=2), monday + timedelta(days=4))
        leave_services.decide(user=cast.planner, request_id=approved.pk, approve=True)
        # Waiting, over next Monday (the short day): the impact panel shows what it would cost.
        ask(people[1], "annual", monday, monday + timedelta(days=1))
        # Waiting, further out, for a course.
        ask(people[2], "training", monday + timedelta(days=14), monday + timedelta(days=15))
        # Turned down: too many on leave that week.
        refused = ask(people[3], "annual", monday + timedelta(days=7), monday + timedelta(days=11))
        leave_services.decide(user=cast.planner, request_id=refused.pk, approve=False)
        # Approved and then withdrawn, so the shifts went back.
        withdrawn = ask(people[4], "family", monday + timedelta(days=8), monday + timedelta(days=8))
        leave_services.decide(user=cast.planner, request_id=withdrawn.pk, approve=True)
        leave_services.cancel(user=cast.planner, request_id=withdrawn.pk)
        # Already taken: sick leave over the last working days.
        back = today - timedelta(days=3)
        while back.weekday() > 4 or (back + timedelta(days=1)).weekday() > 4:
            back -= timedelta(days=1)
        taken = ask(people[5], "sick", back, back + timedelta(days=1))
        leave_services.decide(user=cast.planner, request_id=taken.pk, approve=True)

    # --- money, people planning and wellbeing --------------------------------------------------

    def extras(
        self, cast: Cast, queues: dict[str, Queue], staff: dict[str, list[Employee]], today: date
    ) -> list[str]:
        """Each part only when the demo has none of it yet, so a presenter's own entries are never
        touched and running it twice adds nothing. Returns what was added."""
        rng = random.Random(20261205)
        floor = staff["Service Desk"]
        added: list[str] = []
        if not EmployeePay.objects.exists():
            for person in floor[:16]:
                overtime_services.set_pay(
                    user=cast.admin,
                    employee_id=person.pk,
                    monthly_salary=Decimal(rng.randrange(14_000, 26_001, 500)),
                    works_sundays=False,
                )
            reconcile_services.set_standby_allowance(user=cast.admin, amount=Decimal("150"))
            reconcile_services.set_budget(
                user=cast.admin, month=today.replace(day=1), amount=Decimal("60000")
            )
            added.append("pay and budget")
        if not OvertimeRequest.objects.exists():
            self._overtime(cast, floor, today)
            # With the overtime, once: a spell of sick leave, so Wellbeing has both kinds of prompt.
            self._sick_spell(cast, floor, today)
            added.append("overtime and a sick spell")
        if not StandbyShift.objects.exists():
            self._standby(cast, staff["Night Desk"] or floor, today)
            added.append("standby")
        if not HiringPlan.objects.exists():
            hiring_services.create(
                user=cast.planner,
                name="Seasonal peak 2027",
                start_month=today.replace(day=1),
                incumbents=Decimal(len(floor)),
                attrition_pct=Decimal("1.5"),
                ramp=[0.25, 0.5, 0.75, 1.0],
                required=[
                    round(len(floor) * f, 1)
                    for f in (1, 1, 1.04, 1.1, 1.2, 1.35, 1.45, 1.45, 1.33, 1.15, 1.04, 1)
                ],
                cost_per_person=Decimal("22000"),
            )
            added.append("a hiring plan")
        if not BackupTeam.objects.exists():
            self._backup_teams(cast, queues, staff)
            added.append("backup teams")
        return added

    def _past_weekdays(self, today: date, back_from: int, back_to: int) -> list[date]:
        days = [today - timedelta(days=n) for n in range(back_from, back_to + 1)]
        return [d for d in days if d.weekday() < 5]

    def _overtime(self, cast: Cast, floor: Sequence[Employee], today: date) -> None:
        """Two people with overtime on four or more days in the last four weeks (the Wellbeing
        screen flags that), some of it reconciled with the time actually worked; one approved
        span still to come, two waiting for a decision and one turned down."""

        def ask(person: Employee, day: date, start: str, end: str, reason: str) -> Any:
            try:
                return overtime_services.request_overtime(
                    user=cast.planner,
                    employee_id=person.pk,
                    day=day,
                    start_time=time.fromisoformat(start),
                    end_time=time.fromisoformat(end),
                    reason=reason,
                )
            except ApiError:
                return None  # that day breaks a rule for this person; the demo skips it

        busy = list(floor[:2])
        for person in busy:
            done = 0
            for day in self._past_weekdays(today, 3, 27):
                made = ask(person, day, "18:00", "20:00", "Month-end backlog")
                if made is None:
                    continue
                overtime_services.decide(user=cast.planner, request_id=made.pk, approve=True)
                if done % 2 == 0:
                    reconcile_services.record_worked(
                        user=cast.planner, request_id=made.pk, worked_minutes=105
                    )
                done += 1
                if done == 5:
                    break
        ahead = today + timedelta(days=(4 - today.weekday()) % 7 + 7)  # next week's Friday
        others = list(floor[2:6])
        if len(others) < 4:
            return
        made = ask(others[0], ahead, "18:00", "21:00", "Campaign launch")
        if made is not None:
            overtime_services.decide(user=cast.planner, request_id=made.pk, approve=True)
        ask(others[1], ahead, "18:00", "20:00", "Campaign launch")
        ask(others[2], ahead + timedelta(days=1), "08:00", "12:00", "Saturday catch-up")
        refused = ask(others[3], ahead + timedelta(days=1), "08:00", "14:00", "Saturday catch-up")
        if refused is not None:
            overtime_services.decide(user=cast.planner, request_id=refused.pk, approve=False)

    def _standby(self, cast: Cast, people: Sequence[Employee], today: date) -> None:
        """Weekend standby for the night team: last weekend (one call-out recorded) and the next
        two weekends booked."""
        saturday = today - timedelta(days=(today.weekday() - 5) % 7 or 7)
        days = [saturday, saturday + timedelta(days=1)]
        days += [saturday + timedelta(days=7 * w + d) for w in (1, 2) for d in (0, 1)]
        for n, day in enumerate(days):
            person = people[n % len(people)]
            try:
                booked = standby_services.book(user=cast.planner, employee_id=person.pk, day=day)
            except ApiError:
                continue
            if n == 0 and day < today:
                standby_services.record_call_out(
                    user=cast.planner, standby_id=booked.pk, minutes=90
                )

    def _backup_teams(
        self, cast: Cast, queues: dict[str, Queue], staff: dict[str, list[Employee]]
    ) -> None:
        """For each queue, a backup team of people from the other queues, so the Continuity
        screen can show who could cover a failed site."""
        for name, queue in queues.items():
            team = continuity_services.create_team(
                user=cast.planner, queue_id=queue.pk, name=f"{name} backup"
            )
            helpers = [p for other, people in staff.items() if other != name for p in people[:3]]
            for n, person in enumerate(helpers[:4]):
                if n < 2:
                    self._hybrid(cast, person)  # can work from home, so can cover a failed site
                continuity_services.add_member(
                    user=cast.planner, team_id=team.pk, employee_id=person.pk
                )

    def _hybrid(self, cast: Cast, person: Employee) -> None:
        """Make a demo person hybrid through the normal change, keeping everything else."""
        person.refresh_from_db()
        if person.work_mode != WorkMode.OFFICE:
            return
        scheduling_services.update_employee(
            user=cast.planner,
            employee_id=person.pk,
            emp_no=person.emp_no,
            name=person.name,
            contract_type=person.contract_type,
            work_mode=WorkMode.HYBRID,
            weekly_hours=None if person.weekly_hours_is_default else person.weekly_hours,
            start_date=person.start_date,
            end_date=person.end_date,
            skills=[SkillInput(k.queue_id, k.level) for k in person.skills.all()],
        )

    def _sick_spell(self, cast: Cast, floor: Sequence[Employee], today: date) -> bool:
        """Three days off sick two to three weeks ago for one person on the lead's team, which
        the Wellbeing screen shows as rising unplanned absence."""
        kinds = {t.code: t.pk for t in LeaveType.objects.all()}
        team = [
            p for p in floor if p.manager_id and p.manager and p.manager.user_id == cast.lead.pk
        ]
        days = self._past_weekdays(today, 14, 24)
        for person in team[2:] or team:
            for i in range(len(days) - 2):
                first, last = days[i + 2], days[i]  # days run newest first
                if (last - first).days != 2:
                    continue  # three weekdays in a row
                try:
                    taken = leave_services.apply(
                        user=cast.planner,
                        leave_type_id=kinds["sick"],
                        start=first,
                        end=last,
                        employee_id=person.pk,
                    )
                except ApiError:
                    continue
                leave_services.decide(user=cast.planner, request_id=taken.pk, approve=True)
                return LeaveRequest.objects.filter(
                    pk=taken.pk, status=LeaveStatus.APPROVED
                ).exists()
        return False

    # --- customers and contracts -----------------------------------------------------------------

    def _contracts(self, cast: Cast, queues: dict[str, Queue]) -> None:
        """Two customers: one whose queue is held to a promise it meets, one whose queue is short of
        people all week (Billing), so the contracts screen shows both an OK and an at-risk row."""
        acme = contract_services.create_customer(user=cast.admin, name="Demo Health Group")
        beta = contract_services.create_customer(user=cast.admin, name="Demo Insurance Ltd")
        contract_services.create_contract(
            user=cast.admin,
            customer_id=acme.pk,
            name="Member support",
            sl_target_pct=Decimal("80"),
            sl_threshold_s=20,
            queue_ids=[queues["Service Desk"].pk, queues["Night Desk"].pk],
        )
        contract_services.create_contract(
            user=cast.admin,
            customer_id=beta.pk,
            name="Claims line",
            sl_target_pct=Decimal("90"),
            sl_threshold_s=30,
            queue_ids=[queues["Billing Support"].pk],
        )
        # The demo customer operations manager looks after the first customer only, so the
        # contracts screen shows the scoping: the second customer is not theirs to see.
        casey = User.objects.filter(username="customerops", role="customer_ops").first()
        if casey is not None:
            contract_services.set_assignees(
                user=cast.admin, customer_id=acme.pk, user_ids=[casey.pk]
            )

    # --- shift swaps ---------------------------------------------------------------------------

    def _swaps(self, cast: Cast, queue: Queue, today: date) -> None:
        """Swaps next week on the Support queue: two open requests the demo agent could take (they
        see the shift, not who posted it), one matched and waiting for the lead, and one already
        approved (the roster shows it)."""
        monday = today - timedelta(days=today.weekday()) + timedelta(days=7)
        shifts = list(
            ShiftAssignment.objects.filter(
                roster_week__queue=queue, day__gte=monday, day__lt=monday + timedelta(days=7)
            )
            .select_related("employee", "template", "roster_week__queue")
            .order_by("day", "pk")
        )
        agent = User.objects.filter(username="agent").first()
        agent_id = agent.pk if agent else None
        leads = [u for u in (cast.lead, cast.lead2) if u is not None]
        # People the leads decide for or are: a lead's own swap is for somebody else to decide.
        free = [s for s in shifts if s.employee.user_id not in {u.pk for u in leads}]
        used: set[int] = set()

        def team_of(lead: User) -> list[ShiftAssignment]:
            return [s for s in free if s.employee.manager and s.employee.manager.user_id == lead.pk]

        def fits(a: ShiftAssignment, b: ShiftAssignment) -> bool:
            return (
                a.employee_id != b.employee_id
                and a.pk not in used
                and b.pk not in used
                and roster_services.exchange_refusal(cast.planner, a, b) is None
            )

        def post_for(give: ShiftAssignment) -> Any:
            used.add(give.pk)
            return swap_services.propose(
                user=cast.planner, give_id=give.pk, employee_id=give.employee_id
            )

        # Two requests the demo agent can take, so their board has something to show: one from each
        # team when there is one, so each lead sees an open request of their own team.
        mine = [s for s in free if s.employee.user_id == agent_id]
        pools = [team_of(u) for u in leads] + [free]
        posted = 0
        for pool in pools:
            if posted == 2:
                break
            for give in pool:
                if give.employee.user_id == agent_id or give.pk in used:
                    continue
                if any(fits(give, m) for m in mine):
                    post_for(give)
                    posted += 1
                    break

        # One matched and waiting for a lead, one approved, each within a team so that lead decides.
        stages = [("matched", cast.lead), ("approved", cast.lead2 or cast.lead)]
        for stage, lead in stages:
            pool = team_of(lead)
            others = [s for s in pool if s.employee.user_id != agent_id] or [
                s for s in free if s.employee.user_id != agent_id
            ]
            pair = next(((g, t) for g in others for t in others if fits(g, t)), None)
            if pair is None:
                continue
            give, take = pair
            swap = post_for(give)
            used.add(take.pk)
            swap_services.take(
                user=cast.planner,
                swap_id=swap.pk,
                assignment_id=take.pk,
                employee_id=take.employee_id,
            )
            if stage == "approved":
                swap_services.decide(user=cast.planner, swap_id=swap.pk, approve=True)

    # --- service desk --------------------------------------------------------------------------

    @transaction.atomic
    def _service_desk(self, today: date, zone: ZoneInfo) -> None:
        rng = random.Random("wfm-demo-tickets")
        now = datetime.now(tz=zone)
        due_after = {
            "P1": timedelta(hours=4),
            "P2": timedelta(hours=8),
            "P3": timedelta(days=3),
            "P4": timedelta(days=5),
        }
        number = 0
        for pool_name, count in (("Service Desk", 180), ("NOC", 90)):
            pool = ServicePool.objects.create(name=pool_name)
            items = []
            for _ in range(count):
                number += 1
                priority = rng.choices(["P1", "P2", "P3", "P4"], [5, 20, 50, 25])[0]
                opened = now - timedelta(minutes=rng.randint(30, 30 * 24 * 60))
                due = opened + due_after[priority]
                is_open = rng.random() < 0.3
                items.append(
                    WorkItem(
                        ref=f"DEMO-INC{number:05d}",
                        pool=pool,
                        priority=priority,
                        opened_at=opened,
                        due_at=due,
                        effort_minutes=rng.choice([15, 30, 45, 60, 90, 120, 240]),
                        closed_at=None
                        if is_open
                        else opened + timedelta(minutes=rng.randint(20, 3 * 24 * 60)),
                    )
                )
            WorkItem.objects.bulk_create(items)
