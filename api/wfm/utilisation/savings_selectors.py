"""Cost and savings for a month (COST-01, ADR 0006). Reads only.

What it adds up, all from PUBLISHED rosters and each marked modelled:
- **Roster cost**: the paid time of every shift at the person's hourly rate (salary on file over
  contract hours), spread evenly over the shift's half-hours and dated by half-hour, so an
  overnight shift on the last night of a month counts partly in each month.
- **Paid idle time**: people on the phones beyond the agents the forecast needs on the phones.
- **Shortfall closed by borrowing**: borrowed people covering need the queue's own people leave
  uncovered, valued as a range (ordinary rate to overtime rate).
- **Overtime and standby spent** against the month's budget: the same figure as the Overtime
  screen, for the whole organisation (overtime has no queue).

Idle time and borrowing are priced at ONE blended rate for the organisation. Past half-hours are
"to date", today and later are "rest of month (planned)". Figures are at CURRENT pay and against
the CURRENT published forecast: a raise or a new forecast changes past months.

For an executive every rand figure passes the disclosure control of ADR 0006 (five people at
least, nobody over half, complementary suppression) and is rounded; nothing about a person, and no
count of the people behind a figure, ever leaves this module.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone
from wfm_engine import overtime as pricing
from wfm_engine import savings
from wfm_engine.roster import shift_slots

from wfm.accounts.models import User
from wfm.core.errors import ApiError
from wfm.forecasting.models import ForecastInterval, ForecastStatus, ForecastVersion
from wfm.overtime.models import EmployeePay
from wfm.overtime.selectors import month_totals
from wfm.people.calendar import public_holidays
from wfm.scheduling.models import RosterStatus, ShiftAssignment
from wfm.scheduling.selectors import rules_on
from wfm.telephony.models import Queue

from .policy import (
    BORROWING_TRACKED_FROM,
    EXACT_ROLES,
    MAX_SHARE_PCT,
    MIN_CONTRIBUTORS,
    OTHER_STEP,
    ROSTER_COST_STEP,
    SAVINGS_ROLES,
)
from .selectors import month_end, month_start

TO_DATE, PLANNED = "to_date", "planned"
SLOTS_PER_DAY = 48


@dataclass(frozen=True, slots=True)
class Money:
    amount: Decimal | None  # None: withheld, or nothing to price it from
    withheld: bool = False  # True: hidden by the disclosure control (too few people)


@dataclass(frozen=True, slots=True)
class Figures:
    roster_minutes: Decimal
    roster_cost: Money
    idle_slots: int
    idle_cost: Money
    closed_slots: int
    closed_low: Money  # at the ordinary blended rate: the firm lower bound
    closed_high: Money  # at the overtime rate of each day: the ceiling
    known_slots: int


@dataclass(frozen=True, slots=True)
class QueueRow:
    queue: Queue
    figures: Figures


@dataclass(frozen=True, slots=True)
class OvertimeSpend:
    spent: Money
    budget: Decimal | None
    left: Money
    unreconciled: int
    missing_prices: int


@dataclass(frozen=True, slots=True)
class SavingsReport:
    month: date
    as_of: date  # half-hours before this day are "to date"
    rounded: bool  # executive view: rounded and suppressed
    priced: bool  # a blended rate could be worked out (enough people with a salary on file)
    incomplete: bool  # someone on the roster has no salary on file: roster cost is a minimum
    total: Figures
    to_date: Figures
    rest_of_month: Figures
    queues: list[QueueRow]
    overtime: OvertimeSpend
    borrowing_tracked_from: date = BORROWING_TRACKED_FROM


@dataclass(slots=True)
class _Acc:
    """What one queue (or the organisation) adds up in one period, before pricing."""

    minutes: Decimal = Decimal(0)
    cost_by_person: dict[int, Decimal] = field(default_factory=lambda: defaultdict(Decimal))
    counts: savings.Counts = field(default_factory=savings.Counts)


def savings_report(user: User, month: date) -> SavingsReport:
    if user.role not in SAVINGS_ROLES:
        raise PermissionError("cost and savings are for planners, admins and executives")
    exact = user.role in EXACT_ROLES
    if not exact and not settings.WFM_EXECUTIVE_COST_TOTALS:
        raise ApiError(
            403,
            "cost.not_enabled",
            "Not enabled",
            "Cost and savings totals are not switched on for executives yet.",
        )
    first = month_start(month)
    last = month_end(first)
    today = timezone.localdate()
    zone = ZoneInfo(settings.TIME_ZONE)

    queues = {q.pk: q for q in Queue.objects.for_user(user).order_by("name")}
    shifts = (
        ShiftAssignment.objects.aggregate_for(user, SAVINGS_ROLES)
        .filter(
            day__gte=first - timedelta(days=1),  # a night shift from the day before the month
            day__lte=last,
            roster_week__status=RosterStatus.PUBLISHED,
            roster_week__queue__in=queues.keys(),
        )
        .select_related("template", "roster_week", "employee")
        .prefetch_related("activities")
    )
    pay = {p.employee_id: p for p in EmployeePay.objects.for_totals(user, SAVINGS_ROLES)}

    def period(day: date) -> str:
        return TO_DATE if day < today else PLANNED

    acc: dict[tuple[int, str], _Acc] = defaultdict(_Acc)
    on_phone: Counter[tuple[int, date, int]] = Counter()
    borrowed: Counter[tuple[int, date, int]] = Counter()
    rate_of: dict[int, Decimal] = {}
    unpaid_people: set[int] = set()
    for a in shifts:
        e = a.employee
        p = pay.get(e.pk)
        if p is not None and e.pk not in rate_of:
            rate_of[e.pk] = pricing.hourly_rate(p.monthly_salary, e.weekly_hours)
        queue_id = a.roster_week.queue_id
        lent = a.is_borrowed
        slots = shift_slots(a.day, a.template.start_time, a.template.end_time)
        away = {
            i for x in a.activities.all() for i in range(x.offset_slots, x.offset_slots + x.slots)
        }
        paid_per_slot = Decimal(a.template.paid_minutes) / len(slots)
        rate = rate_of.get(e.pk)
        for index, (day, slot) in enumerate(slots):
            if not first <= day <= last:
                continue
            row = acc[(queue_id, period(day))]
            row.minutes += paid_per_slot
            if rate is None:
                unpaid_people.add(e.pk)
            else:
                row.cost_by_person[e.pk] += rate * paid_per_slot / 60
            if index not in away:
                on_phone[(queue_id, day, slot)] += 1
                if lent:
                    borrowed[(queue_id, day, slot)] += 1

    # The need on the phones, from each queue's published forecast (before shrinkage).
    versions = ForecastVersion.objects.aggregate_for(user, SAVINGS_ROLES).filter(
        status=ForecastStatus.PUBLISHED, queue__in=queues.keys()
    )
    start = datetime.combine(first, time.min, tzinfo=zone)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=zone)
    need = (
        ForecastInterval.objects.aggregate_for(user, SAVINGS_ROLES)
        .filter(version__in=versions, interval_start__gte=start, interval_start__lt=end)
        .values_list("version__queue_id", "interval_start", "required_raw")
    )
    holidays = public_holidays(first, last)
    multipliers: dict[str, Decimal] = {}
    slot_counts: dict[tuple[int, str], list[savings.SlotCount]] = defaultdict(list)
    for queue_id, starts, required in need.iterator():
        local = starts.astimezone(zone)
        day, slot = local.date(), local.hour * 2 + local.minute // 30
        label = day.isoformat()
        if label not in multipliers:  # rules once per day, holidays once per month
            multipliers[label] = pricing.multiplier(
                pricing.day_kind(day, holidays), ordinarily_works_sundays=False, rules=rules_on(day)
            )
        key = (queue_id, day, slot)
        slot_counts[(queue_id, period(day))].append(
            savings.SlotCount(on_phone[key], borrowed[key], required, label)
        )
    for row_key, counted in slot_counts.items():
        acc[row_key].counts.add(savings.count(counted))

    blend = savings.blended_rate(rate_of, min_people=MIN_CONTRIBUTORS, max_share_pct=MAX_SHARE_PCT)

    def merged(parts: list[_Acc]) -> _Acc:
        out = _Acc()
        for part in parts:
            out.minutes += part.minutes
            for person, amount in part.cost_by_person.items():
                out.cost_by_person[person] += amount
            out.counts.add(part.counts)
        return out

    def money(amount: Decimal | None, step: Decimal, *, hide: bool = False) -> Money:
        if exact:
            return Money(None if amount is None else savings.rands(amount))
        if hide:
            return Money(None, withheld=True)
        return Money(None if amount is None else savings.round_to(amount, step))

    def figures(a: _Acc, *, hide_roster_cost: bool) -> Figures:
        counts = a.counts
        # Paid hours with nobody's salary on file cost an unknown amount, never R0.
        roster_cost = (
            sum(a.cost_by_person.values(), Decimal(0))
            if a.cost_by_person or a.minutes == 0
            else None
        )
        idle = savings.value(counts.idle_slots, blend) if blend is not None else None
        low = savings.value(counts.closed_total, blend) if blend is not None else None
        high = (
            savings.overtime_value(counts.closed_slots, blend, multipliers)
            if blend is not None
            else None
        )
        return Figures(
            roster_minutes=a.minutes,
            roster_cost=money(roster_cost, ROSTER_COST_STEP, hide=hide_roster_cost),
            idle_slots=counts.idle_slots,
            idle_cost=money(idle, OTHER_STEP),
            closed_slots=counts.closed_total,
            closed_low=money(low, OTHER_STEP),
            closed_high=money(high, OTHER_STEP),
            known_slots=counts.known_slots,
        )

    by_queue = {q: merged([acc[(q, TO_DATE)], acc[(q, PLANNED)]]) for q in queues}
    periods = {
        TO_DATE: merged([acc[(q, TO_DATE)] for q in queues]),
        PLANNED: merged([acc[(q, PLANNED)] for q in queues]),
    }
    total = merged(list(periods.values()))

    hidden_queues: set[int] = set()
    hidden_periods: set[str] = set()
    hide_total = False
    if not exact:
        queue_rows = {q: dict(a.cost_by_person) for q, a in by_queue.items() if a.minutes > 0}
        hidden_queues = savings.withheld(
            queue_rows, min_people=MIN_CONTRIBUTORS, max_share_pct=MAX_SHARE_PCT
        )
        hidden_periods = savings.withheld(
            {k: dict(v.cost_by_person) for k, v in periods.items() if v.minutes > 0},
            min_people=MIN_CONTRIBUTORS,
            max_share_pct=MAX_SHARE_PCT,
        )
        hide_total = not savings.disclosable(
            dict(total.cost_by_person), min_people=MIN_CONTRIBUTORS, max_share_pct=MAX_SHARE_PCT
        )
        if hide_total:  # every part of a total too small to show is smaller still
            hidden_queues = set(queue_rows)
            hidden_periods = {TO_DATE, PLANNED}

    spend = month_totals(user, first, SAVINGS_ROLES)
    hide_overtime = (
        not exact
        and spend.total > 0
        and not savings.disclosable(
            spend.by_person, min_people=MIN_CONTRIBUTORS, max_share_pct=MAX_SHARE_PCT
        )
    )
    left = None if spend.budget is None else spend.budget - spend.total
    overtime = OvertimeSpend(
        spent=money(spend.total, OTHER_STEP, hide=hide_overtime),
        budget=spend.budget,
        left=money(left, OTHER_STEP, hide=hide_overtime),
        unreconciled=spend.unreconciled,
        missing_prices=spend.missing_prices,
    )

    return SavingsReport(
        month=first,
        as_of=today,
        rounded=not exact,
        priced=blend is not None,
        incomplete=bool(unpaid_people),
        total=figures(total, hide_roster_cost=hide_total),
        to_date=figures(periods[TO_DATE], hide_roster_cost=TO_DATE in hidden_periods),
        rest_of_month=figures(periods[PLANNED], hide_roster_cost=PLANNED in hidden_periods),
        queues=[
            QueueRow(queues[q], figures(a, hide_roster_cost=q in hidden_queues))
            for q, a in by_queue.items()
            if a.minutes > 0 or a.counts.known_slots > 0
        ],
        overtime=overtime,
    )
