"""Every sentence the rule-based Copilot can say (requirement AI-05, AI-09).

An answer is a template filled ONLY from the tool result of this request. The words of the
templates are the constants the output check allows besides the tool output, so a sentence that
is not here cannot be said. The refusal is one fixed text: identical for every refused case, so
neither its wording nor its shape can hint at whether the data exists.
"""

# ruff: noqa: E501 - the sentences are kept whole on a line so they can be read and searched

from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date
from typing import Any

REFUSAL = "I can't share that for your role."
UNKNOWN = "I can't answer that yet. Here is what I can help with for your role."
WRITE = "I can only read data, so I can't make that change. Use the screen below to do it yourself."

WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")

T: dict[str, str] = {
    "refusal": REFUSAL,
    "unknown": UNKNOWN,
    "write": WRITE,
    # planner and admin
    "gaps_none": "No queue is short of people on {when}.",
    "gaps_no_forecast": "No queue has a published forecast for that week, so I can't say where the gap is.",
    "gaps_day": "On {when}, {queue} has the biggest gap: {gap} people-half-hours short across {under} half-hours.",
    "gaps_week": "For the week starting {week}, {queue} has the biggest gap: {gap} people-half-hours short across {under} half-hours.",
    "gaps_worst_day": " The worst day is {when}, with {gap} people-half-hours short.",
    "gaps_next": " Next: {rest}.",
    "gaps_next_item": "{queue} ({gap})",
    "short_none_found": "I could not find a queue with a forecast for {when}.",
    "short_covered": "{queue} on {when} is covered by the roster.",
    "short_gap": "{queue} on {when}: {gap} people-half-hours short across {under} half-hours.",
    "short_worst": " The worst half-hour is {time}, with {rostered} rostered against {required} required.",
    "short_leave": " People on approved leave that day: {leave}.",
    "short_status": " The roster is {status}.",
    "over_none": "No queue has more people than it needs on {when}.",
    "over_day": "On {when}, {queue} has the most people over the requirement: {over} people-half-hours over across {n} half-hours.",
    "over_week": "For the week starting {week}, {queue} has the most people over the requirement: {over} people-half-hours over across {n} half-hours.",
    "staff_none": "No queue has a requirement for {time} on {when}, so I can't compare it with the roster.",
    "staff_head": "At {time} on {when}:",
    "staff_row": " {queue} needs {required} and has {rostered} rostered ({state});",
    "staff_peak_none": "No queue has a requirement on {when}, so I can't compare it with the roster.",
    "staff_peak_head": "The most people each queue needs on {when}:",
    "staff_peak_row": " {queue} needs {required} at {time} and has {rostered} rostered then ({state});",
    "calls_none": "No published forecast covers {when}, so I can't say how many calls to expect.",
    "calls_day": "On {when} the forecast expects {total} calls.",
    "calls_week": "For the week starting {week} the forecast expects {total} calls. The busiest day is {busiest} with {busiest_calls} calls.",
    "calls_partial": " The published forecast only covers {first} to {last} of that week.",
    "calls_queue": " {queue}: {calls} calls, busiest {at} with {peak} calls in the half-hour;",
    "calls_at": "at {time}",
    "calls_on_at": "on {day} at {time}",
    "accuracy_none": "There is not enough call history yet to test the forecast.",
    "accuracy_head": "How close the forecast came, tested on past days:",
    "accuracy_row": " {queue} {daily}% accurate per day and {interval}% per half-hour{bias};",
    "accuracy_high": ", running {bias}% high",
    "accuracy_low": ", running {bias}% low",
    "kpi_none": "No calls were measured from {first} to {last}.",
    "kpi_total": "From {first} to {last}{where}: service level {sl}, abandon rate {ab}, average speed of answer {asa}, average handling time {aht}, {offered} calls offered and {answered} answered.",
    "kpi_where": " on {queue}",
    "kpi_target": " The target is {target}%, so the service level is {verdict}.",
    "kpi_queues": " By queue:",
    "kpi_queue_row": " {queue} {sl} (target {target}%);",
    "kpi_pct": "{n}%",
    "kpi_s": "{n} s",
    "not_measured": "not measured",
    "the_week": "the week starting {week}",
    "state_under": "short",
    "state_met": "on target",
    "state_over": "over",
    "state_unknown": "not known",
    "on_target": "on target",
    "below_target": "below target",
    "leave_wide_none": "Nobody has approved or waiting leave from {first} to {last}.",
    "leave_wide_head": "Leave from {first} to {last}:",
    "leave_wide_row": " {name}, {leave_type}, {start} to {end} ({status});",
    "leave_wide_more": " And {more} more on the Leave screen.",
    "forecast_none": "There is no forecast yet.",
    "forecast_head": "Forecast status:",
    "forecast_row": " {queue} is {status}, covering {date_from} to {date_to};",
    # team lead
    "leave_none": "Nobody in your team has leave waiting for a decision.",
    "leave_head": "Leave waiting for a decision:",
    "leave_row": " {name}, {leave_type}, {start} to {end} ({days} days);",
    "shift_none": "Nobody in your team is rostered on {when}.",
    "shift_head": "Rostered on {when}:",
    "shift_row": " {name} ({shift}, {start} to {end}, {queue});",
    "swaps_team_none": "No shift swaps are open in your team.",
    "swaps_team_head": "Open shift swaps in your team:",
    "swaps_team_row": " {name} on {when} ({shift}, {status});",
    # agent
    "mine_none": "You have no published shifts in the week starting {week}.",
    "mine_head": "Your shifts for the week starting {week}:",
    "mine_row": " {when} {shift}, {start} to {end};",
    "mine_leave": " Your leave: {leave_type}, {start} to {end}.",
    "mine_unpublished": " {n} more shifts are not published yet.",
    "balance_none": "I have no leave balance on record for you.",
    "balance_head": "Your leave balance for {year}:",
    "balance_row": " {leave_type}, {available} days available ({taken} taken, {pending} pending);",
    "swaps_mine_none": "You have no open shift swaps.",
    "swaps_mine_head": "Your open shift swaps:",
    "swaps_mine_row": " {when} ({shift}, {status});",
    # executive, planner, admin
    "cover_head": "People rostered in the week starting {week} (headcount {headcount}):",
    "cover_row": " {when} {n};",
    "absence": "From {first} to {last}, {rate}% of staff time was approved leave. Person-days away: {away}. Headcount: {headcount}.",
    # customer operations
    "contracts_none": "There are no contracts to report on.",
    "contracts": "Contracts you can read: {contracts}, of which active: {active}. Open Contracts for their service levels.",
}

_WORD = re.compile(r"[A-Za-z][A-Za-z'-]*")
_PLACEHOLDER = re.compile(r"\{[a-z_]+\}")


def vocabulary() -> frozenset[str]:
    """The words the templates themselves use (lower case), plus the names of days."""
    words: set[str] = set()
    for text in T.values():
        words.update(w.lower() for w in _WORD.findall(_PLACEHOLDER.sub(" ", text)))
    words.update(w.lower() for w in WEEKDAYS)
    return frozenset(words)


def when(iso: str) -> str:
    """'Tuesday 2026-11-03' from an ISO date taken out of a tool result."""
    return f"{WEEKDAYS[date.fromisoformat(iso).weekday()]} {iso}"


def _num(value: Any) -> str:
    if isinstance(value, float) and value == int(value):
        return str(int(value))
    return str(value)


def _list(head: str, rows: list[str]) -> str:
    out = head + "".join(rows)
    return out[:-1] + "." if out.endswith(";") else out


def gaps(f: dict[str, Any]) -> str:
    queues = f["queues"]
    if f["queues_with_forecast"] == 0:
        return T["gaps_no_forecast"]
    if f.get("direction") == "over":
        return _over(f)
    if not queues:
        return T["gaps_none"].format(when=when(f["day"]))
    top = queues[0]
    if f["scope"] == "week":
        text = T["gaps_week"].format(
            week=f["week_start"], queue=top["queue"], gap=top["gap"], under=top["under_intervals"]
        )
        worst = max(f["days"], key=lambda d: d["gap"])
        if worst["gap"] > 0:
            text += T["gaps_worst_day"].format(when=when(worst["day"]), gap=worst["gap"])
    else:
        text = T["gaps_day"].format(
            when=when(f["day"]), queue=top["queue"], gap=top["gap"], under=top["under_intervals"]
        )
    text += _next(queues[1:3], "gap")
    return text


def _next(others: list[dict[str, Any]], key: str) -> str:
    """ " Next: B (20), C (18)." for the queues after the first; "" when there are none."""
    if not others:
        return ""
    items = [T["gaps_next_item"].format(queue=o["queue"], gap=o[key]) for o in others]
    return T["gaps_next"].format(rest=", ".join(items))


def _over(f: dict[str, Any]) -> str:
    queues = f["queues"]
    week = f["scope"] == "week"
    if not queues:
        return T["over_none"].format(
            when=T["the_week"].format(week=f["week_start"]) if week else when(f["day"])
        )
    top = queues[0]
    if week:
        text = T["over_week"].format(
            week=f["week_start"], queue=top["queue"], over=top["over"], n=top["over_intervals"]
        )
    else:
        text = T["over_day"].format(
            when=when(f["day"]), queue=top["queue"], over=top["over"], n=top["over_intervals"]
        )
    text += _next(queues[1:3], "over")
    return text


def staffing_at(f: dict[str, Any]) -> str:
    peak = f["time"] is None  # no time asked: each queue's busiest half-hour
    day = when(f["day"])
    if not f["queues"]:
        if peak:
            return T["staff_peak_none"].format(when=day)
        return T["staff_none"].format(time=f["time"], when=day)
    state = {s: T[f"state_{s}"] for s in ("under", "met", "over")}
    row = T["staff_peak_row" if peak else "staff_row"]
    rows = [
        row.format(
            queue=q["queue"],
            time=q["time"],
            required=q["required"],
            rostered=q["rostered"],
            state=state.get(q["state"] or "", T["state_unknown"]),
        )
        for q in f["queues"]
    ]
    head = (
        T["staff_peak_head"].format(when=day)
        if peak
        else T["staff_head"].format(time=f["time"], when=day)
    )
    return _list(head, rows)


def expected_calls(f: dict[str, Any]) -> str:
    week = f["scope"] == "week"
    if not f["queues"]:
        span = T["the_week"].format(week=f["first"]) if week else when(f["first"])
        return T["calls_none"].format(when=span)
    if week:
        text = T["calls_week"].format(
            week=f["first"],
            total=f["total"],
            busiest=when(f["busiest_day"]),
            busiest_calls=f["busiest_calls"],
        )
        covered = [d["day"] for d in f["days"]]
        if covered and len(covered) < 7:
            text += T["calls_partial"].format(first=covered[0], last=covered[-1])
    else:
        text = T["calls_day"].format(when=when(f["first"]), total=f["total"])

    def at(q: dict[str, Any]) -> str:
        if week and q["peak_day"]:
            return T["calls_on_at"].format(day=when(q["peak_day"]), time=q["peak_time"])
        return T["calls_at"].format(time=q["peak_time"])

    rows = [
        T["calls_queue"].format(
            queue=q["queue"], calls=q["calls"], at=at(q), peak=_num(q["peak_calls"])
        )
        for q in f["queues"][:5]
    ]
    return _list(text, rows)


def forecast_accuracy(f: dict[str, Any]) -> str:
    rows = []
    for q in f["queues"]:
        if q["daily_pct"] is None:
            continue
        bias = q["bias_pct"]
        tail = ""
        if bias is not None and abs(bias) >= 1:
            tail = T["accuracy_high" if bias > 0 else "accuracy_low"].format(bias=_num(abs(bias)))
        rows.append(
            T["accuracy_row"].format(
                queue=q["queue"],
                daily=_num(q["daily_pct"]),
                interval=_num(q["interval_pct"]) if q["interval_pct"] is not None else "-",
                bias=tail,
            )
        )
    if not rows:
        return T["accuracy_none"]
    return _list(T["accuracy_head"], rows)


def _pct(value: Any) -> str:
    return T["not_measured"] if value is None else T["kpi_pct"].format(n=_num(value))


def _secs(value: Any) -> str:
    return T["not_measured"] if value is None else T["kpi_s"].format(n=_num(value))


def service_kpis(f: dict[str, Any]) -> str:
    k = f["total"]
    if not k["offered"]:
        return T["kpi_none"].format(first=f["first"], last=f["last"])
    text = T["kpi_total"].format(
        first=f["first"],
        last=f["last"],
        where=T["kpi_where"].format(queue=f["queue"]) if f["queue"] else "",
        sl=_pct(k["service_level_pct"]),
        ab=_pct(k["abandon_pct"]),
        asa=_secs(k["asa_s"]),
        aht=_secs(k["aht_s"]),
        offered=k["offered"],
        answered=k["answered"],
    )
    if f["queue"] and f["target_pct"] is not None and k["service_level_pct"] is not None:
        verdict = "on_target" if k["service_level_pct"] >= f["target_pct"] else "below_target"
        text += T["kpi_target"].format(target=_num(f["target_pct"]), verdict=T[verdict])
    if len(f["queues"]) > 1:
        rows = [
            T["kpi_queue_row"].format(
                queue=q["queue"],
                sl=_pct(q["service_level_pct"]),
                target=_num(q["target_pct"]) if q["target_pct"] is not None else "-",
            )
            for q in f["queues"]
        ]
        text = _list(text + T["kpi_queues"], rows)
    return text


def leave_overview(f: dict[str, Any]) -> str:
    if not f["items"]:
        return T["leave_wide_none"].format(first=f["first"], last=f["last"])
    text = _list(
        T["leave_wide_head"].format(first=f["first"], last=f["last"]),
        [T["leave_wide_row"].format(**i) for i in f["items"]],
    )
    if f["more"]:
        text += T["leave_wide_more"].format(more=f["more"])
    return text


def why_short(f: dict[str, Any]) -> str:
    if not f["found"]:
        return T["short_none_found"].format(when=when(f["day"]))
    if f["gap"] == 0:
        return T["short_covered"].format(queue=f["queue"], when=when(f["day"]))
    text = T["short_gap"].format(
        queue=f["queue"], when=when(f["day"]), gap=f["gap"], under=f["under_intervals"]
    )
    if "worst_time" in f:
        text += T["short_worst"].format(
            time=f["worst_time"], rostered=f["worst_rostered"], required=f["worst_required"]
        )
    text += T["short_leave"].format(leave=f["approved_leave_people"])
    text += T["short_status"].format(status=f["roster_status"])
    return text


def forecast_status(f: dict[str, Any]) -> str:
    if not f["queues"]:
        return T["forecast_none"]
    rows = [
        T["forecast_row"].format(
            queue=q["queue"],
            status=q["status"],
            date_from=q["date_from"],
            date_to=q["date_to"],
        )
        for q in f["queues"]
    ]
    return _list(T["forecast_head"], rows)


def team_pending_leave(f: dict[str, Any]) -> str:
    if not f["items"]:
        return T["leave_none"]
    return _list(T["leave_head"], [T["leave_row"].format(**i) for i in f["items"]])


def team_on_shift(f: dict[str, Any]) -> str:
    if not f["items"]:
        return T["shift_none"].format(when=when(f["day"]))
    rows = [T["shift_row"].format(**i) for i in f["items"]]
    return _list(T["shift_head"].format(when=when(f["day"])), rows)


def team_open_swaps(f: dict[str, Any]) -> str:
    if not f["items"]:
        return T["swaps_team_none"]
    rows = [
        T["swaps_team_row"].format(
            name=i["name"], when=when(i["day"]), shift=i["shift"], status=i["status"]
        )
        for i in f["items"]
    ]
    return _list(T["swaps_team_head"], rows)


def my_schedule(f: dict[str, Any]) -> str:
    parts: list[str] = []
    if f["shifts"]:
        rows = [
            T["mine_row"].format(
                when=when(s["day"]), shift=s["shift"], start=s["start"], end=s["end"]
            )
            for s in f["shifts"]
        ]
        parts.append(_list(T["mine_head"].format(week=f["week_start"]), rows))
    else:
        parts.append(T["mine_none"].format(week=f["week_start"]))
    parts.extend(T["mine_leave"].format(**x).strip() for x in f["leave"])
    if f["unpublished_shifts"]:
        parts.append(T["mine_unpublished"].format(n=f["unpublished_shifts"]).strip())
    return " ".join(parts)


def my_leave_balance(f: dict[str, Any]) -> str:
    if not f["items"]:
        return T["balance_none"]
    rows = [
        T["balance_row"].format(
            leave_type=i["leave_type"],
            available=_num(i["available"]),
            taken=_num(i["taken"]),
            pending=_num(i["pending"]),
        )
        for i in f["items"]
        if i["available"] is not None
    ]
    if not rows:
        return T["balance_none"]
    return _list(T["balance_head"].format(year=f["year"]), rows)


def my_open_swaps(f: dict[str, Any]) -> str:
    if not f["items"]:
        return T["swaps_mine_none"]
    rows = [
        T["swaps_mine_row"].format(when=when(i["day"]), shift=i["shift"], status=i["status"])
        for i in f["items"]
    ]
    return _list(T["swaps_mine_head"], rows)


def coverage_summary(f: dict[str, Any]) -> str:
    rows = [T["cover_row"].format(when=when(d["day"]), n=d["on_shift"]) for d in f["days"]]
    return _list(T["cover_head"].format(week=f["week_start"], headcount=f["headcount"]), rows)


def absence_rate(f: dict[str, Any]) -> str:
    return T["absence"].format(
        first=f["first"],
        last=f["last"],
        rate=_num(f["rate_pct"]),
        away=f["away_person_days"],
        headcount=f["headcount"],
    )


def my_contracts_capacity(f: dict[str, Any]) -> str:
    if f["contracts"] == 0:
        return T["contracts_none"]
    return T["contracts"].format(contracts=f["contracts"], active=f["active"])


FORMATTERS: dict[str, Callable[[dict[str, Any]], str]] = {
    "coverage_gaps": gaps,
    "staffing_at": staffing_at,
    "expected_calls": expected_calls,
    "forecast_accuracy": forecast_accuracy,
    "service_kpis": service_kpis,
    "leave_overview": leave_overview,
    "why_short": why_short,
    "forecast_status": forecast_status,
    "team_pending_leave": team_pending_leave,
    "team_on_shift": team_on_shift,
    "team_open_swaps": team_open_swaps,
    "my_schedule": my_schedule,
    "my_leave_balance": my_leave_balance,
    "my_open_swaps": my_open_swaps,
    "coverage_summary": coverage_summary,
    "absence_rate": absence_rate,
    "my_contracts_capacity": my_contracts_capacity,
}
