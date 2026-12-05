"""Half a day of leave: half a day off the balance, and only that half of the shift leaves coverage.

Same world as test_leave_api (today frozen at Wednesday 20 May 2026; E001 on D1 09:00-17:30 on
Monday 25 and Tuesday 26 May; QueueA needs 2 people every half-hour of Monday 09:00-17:30). D1 is
17 half-hours: the first half is 8 (09:00-13:00, slots 18-25), the second 9 (13:00-17:30, slots
26-34; an odd half-hour goes to the second half).
"""

# The shared fixtures are imported by name, so pytest finds them; the test parameters reuse it.
# ruff: noqa: F811

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest

from wfm.accounts.models import Role
from wfm.people.models import LeaveRequest, LeaveStatus
from wfm.scheduling.models import ActivityKind, ShiftActivity, ShiftAssignment
from wfm.scheduling.tests.helpers import MON, TUE

from .test_leave_api import (  # noqa: F401 - the fixtures are used by name
    LEAVE,
    act,
    ask,
    login,
    monday_cell,
    today,
    week,
)

pytestmark = pytest.mark.django_db


def blocks() -> list[tuple[int, int]]:
    return list(
        ShiftActivity.objects.filter(kind=ActivityKind.LEAVE).values_list("offset_slots", "slots")
    )


class TestAsking:
    def test_half_a_day_counts_half_a_day_against_the_balance(self, week: dict[str, Any]) -> None:
        # Failure caught: a half day charged as a whole day, or not at all.
        response = ask(login(Role.AGENT), MON, MON, half="am")
        assert response.status_code == 201, response.content
        assert (response.json()["days"], response.json()["half"]) == (0.5, "am")
        annual = next(
            b
            for b in login(Role.AGENT).get(f"{LEAVE}/balances", {"year": 2026}).json()["balances"]
            if b["code"] == "annual"
        )
        assert (annual["pending"], annual["available"]) == (0.5, 14.5)

    def test_half_a_day_is_for_one_day_only(self, week: dict[str, Any]) -> None:
        response = ask(login(Role.AGENT), MON, TUE, half="pm")
        assert (response.status_code, response.json()["code"]) == (422, "leave.half_one_day")

    def test_a_half_must_be_the_first_or_the_second(self, week: dict[str, Any]) -> None:
        assert ask(login(Role.AGENT), MON, MON, half="noon").status_code == 422

    def test_half_a_saturday_is_still_not_a_working_day(self, week: dict[str, Any]) -> None:
        saturday = MON.replace(day=30)
        response = ask(login(Role.AGENT), saturday, saturday, half="am")
        assert (response.status_code, response.json()["code"]) == (422, "leave.no_working_days")

    def test_two_halves_of_the_same_day_overlap(self, week: dict[str, Any]) -> None:
        # One request per day; the whole day is one request.
        ask(login(Role.AGENT), MON, MON, half="am")
        assert ask(login(Role.AGENT), MON, MON, half="pm").status_code == 409


class TestApproving:
    def test_the_shift_stays_and_only_the_first_half_leaves_coverage(
        self, week: dict[str, Any]
    ) -> None:
        # Failure caught: half a day taking the whole shift off the roster.
        request_id = ask(login(Role.AGENT), MON, MON, half="am").json()["id"]
        body = act(login(Role.LEAD), request_id, "approve").json()
        assert (body["request"]["status"], body["shiftsCleared"]) == ("approved", 0)
        assert ShiftAssignment.objects.filter(employee=week["e1"], day=MON).exists()
        assert blocks() == [(0, 8)]
        assert monday_cell(18)["scheduled"] == 1  # 09:00, away
        assert monday_cell(25)["scheduled"] == 1  # 12:30, away
        assert monday_cell(26)["scheduled"] == 2  # 13:00, back

    def test_the_second_half_takes_the_odd_half_hour(self, week: dict[str, Any]) -> None:
        request_id = ask(login(Role.AGENT), MON, MON, half="pm").json()["id"]
        act(login(Role.PLANNER), request_id, "approve")
        assert blocks() == [(8, 9)]
        assert (monday_cell(25)["scheduled"], monday_cell(26)["scheduled"]) == (2, 1)

    def test_the_preview_counts_only_the_half_away(self, week: dict[str, Any]) -> None:
        request_id = ask(login(Role.AGENT), MON, MON, half="am").json()["id"]
        body = login(Role.LEAD).get(f"{LEAVE}/requests/{request_id}/impact").json()
        assert (body["shifts"], body["intervals"], body["newlyUnder"]) == (1, 8, 8)

    def test_with_no_shift_that_day_there_is_nothing_to_block(self, week: dict[str, Any]) -> None:
        wednesday = MON.replace(day=27)
        request_id = ask(login(Role.AGENT), wednesday, wednesday, half="am").json()["id"]
        assert act(login(Role.ADMIN), request_id, "approve").status_code == 200
        assert blocks() == []
        assert LeaveRequest.objects.get(pk=request_id).days == Decimal("0.5")

    @pytest.mark.parametrize("role", [Role.AGENT, Role.EXECUTIVE, Role.CUSTOMER_OPS])
    def test_deciding_a_half_day_is_for_leads_planners_and_admins(
        self, role: Role, week: dict[str, Any]
    ) -> None:
        request_id = ask(login(Role.AGENT), MON, MON, half="am").json()["id"]
        assert act(login(role), request_id, "approve").status_code == 403
        assert blocks() == []

    @pytest.mark.parametrize("role", [Role.EXECUTIVE, Role.CUSTOMER_OPS])
    def test_others_cannot_ask_for_half_a_day(self, role: Role, week: dict[str, Any]) -> None:
        assert ask(login(role), MON, MON, half="am").status_code == 403


class TestCancelling:
    def test_cancelling_takes_the_block_off_and_gives_the_half_day_back(
        self, week: dict[str, Any]
    ) -> None:
        request_id = ask(login(Role.AGENT), MON, MON, half="am").json()["id"]
        act(login(Role.LEAD), request_id, "approve")
        response = act(login(Role.AGENT), request_id, "cancel")
        assert response.status_code == 200, response.content
        assert blocks() == []
        assert monday_cell(18)["scheduled"] == 2
        assert LeaveRequest.objects.get(pk=request_id).status == LeaveStatus.CANCELLED


ACTIVITIES = "/api/v1/scheduling/roster/activities"


class TestTheBlockBelongsToTheLeave:
    @pytest.mark.parametrize("role", [Role.PLANNER, Role.ADMIN])
    def test_nobody_adds_moves_or_removes_a_leave_block_by_hand(
        self, role: Role, week: dict[str, Any]
    ) -> None:
        # Failure caught: a "leave" block that no leave request (or balance) knows about, or a
        # half day taken out of the roster while the balance still shows it taken.
        request_id = ask(login(Role.AGENT), MON, MON, half="am").json()["id"]
        act(login(Role.LEAD), request_id, "approve")
        block = ShiftActivity.objects.get(kind=ActivityKind.LEAVE)
        client = login(role)
        added = client.post(
            ACTIVITIES,
            {
                "queueId": block.assignment.roster_week.queue_id,
                "employeeId": week["e1"].pk,
                "day": str(MON),
                "kind": "leave",
                "startTime": "14:00",
                "minutes": 60,
            },
            content_type="application/json",
        )
        assert (added.status_code, added.json()["code"]) == (409, "activity.is_leave")
        moved = client.post(
            f"{ACTIVITIES}/{block.pk}/move", {"startTime": "13:00"}, content_type="application/json"
        )
        assert moved.status_code == 409
        assert client.delete(f"{ACTIVITIES}/{block.pk}").status_code == 409
        assert blocks() == [(0, 8)]
