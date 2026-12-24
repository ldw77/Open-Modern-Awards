"""Derive the Retail weekly ordinary-days trigger for a confirmed paired cycle."""
from datetime import date, timedelta

from roster_change import condition_intervals, paid_minutes, paid_work_interval


INCOMPLETE = {
    "missing_cycle_start", "missing_work_interval", "missing_work_week", "missing_paired_week",
    "weekly_day_attribution_unresolved",
}


def roster_cycle(records, facts, label, extensions, week_fields):
    allowed = {"cycle_start", *week_fields} | extensions
    if not isinstance(records, dict) or records.keys() - allowed:
        raise ValueError(f"{label} contains invalid roster fields")
    cycle_start = records.get("cycle_start")
    if cycle_start is None:
        return "missing_cycle_start", None
    try:
        first_monday = date.fromisoformat(cycle_start)
    except (TypeError, ValueError):
        raise ValueError(f"{label}.cycle_start must be an ISO Monday date") from None
    if first_monday.isoformat() != cycle_start or first_monday.weekday() != 0:
        raise ValueError(f"{label}.cycle_start must be an ISO Monday date")

    workday, actual = paid_work_interval(facts)
    if workday is None:
        return "missing_work_interval", None
    offset = (workday - first_monday).days
    if not 0 <= offset < 7 * len(week_fields):
        raise ValueError(f"work_date must fall in the supplied {len(week_fields)}-week roster cycle")

    weeks = [paid_minutes(records.get(field), first_monday + timedelta(days=7 * index), field)
             for index, field in enumerate(week_fields)]
    return None, (first_monday, workday, actual, *weeks)


def paired_roster(records, facts, label, extensions):
    return roster_cycle(records, facts, label, extensions, ("first_week", "second_week"))


def derive_weekly_roster(records, facts):
    error, cycle = paired_roster(records, facts, "retail_weekly_roster", {"five_day_baseline"})
    if error:
        return error, []
    first_monday, workday, actual, first, second = cycle
    in_first = (workday - first_monday).days < 7
    work_week, paired_week = (first, second) if in_first else (second, first)
    if work_week is None:
        return "missing_work_week", []
    days = {day for day, minutes in work_week.items() if minutes}
    if len(days) <= 5:
        return "within_weekly_limit", []
    if len(days) == 6 and paired_week is not None and sum(bool(minutes) for minutes in paired_week.values()) <= 4:
        return "paired_week_exception", []

    weekday = workday.isoweekday()
    worked_rostered = work_week[weekday].intersection(actual)
    if not worked_rostered:
        return "no_affected_rostered_minutes", []
    monday = first_monday if in_first else first_monday + timedelta(days=7)
    baseline = paid_minutes(records.get("five_day_baseline"), monday, "five_day_baseline")
    baseline_days = {day for day, minutes in (baseline or {}).items() if minutes}
    attributable = len(baseline_days) == 5 and baseline_days < days
    if attributable and weekday in baseline_days:
        return "within_baseline_days", []
    if len(days) == 6 and paired_week is None:
        return "missing_paired_week", []
    if not attributable:
        return "weekly_day_attribution_unresolved", []
    return "derived", condition_intervals("weekly_days", worked_rostered)
