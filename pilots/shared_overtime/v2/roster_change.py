"""Derive paid minutes added by a Retail one-off roster change."""
from datetime import date, timedelta
from itertools import groupby


WEEKDAYS = range(1, 8)
EVENTS = ("one_off_non_emergency", "emergency", "permanent")


def paid_minutes(record, monday, label):
    if record is None:
        return None
    if not isinstance(record, dict) or set(record) != {"week_start", "paid_intervals"}:
        raise ValueError(f"{label} requires week_start and paid_intervals")
    if record["week_start"] != monday.isoformat():
        raise ValueError(f"{label}.week_start must be {monday.isoformat()}")
    intervals = record["paid_intervals"]
    if not isinstance(intervals, list):
        raise ValueError(f"{label}.paid_intervals must be a list")
    days = {day: set() for day in WEEKDAYS}
    for interval in intervals:
        if not isinstance(interval, dict) or set(interval) != {"weekday", "start_minute", "end_minute"}:
            raise ValueError(f"{label} needs weekday, start_minute and end_minute for each paid interval")
        day, start, end = (interval[k] for k in ("weekday", "start_minute", "end_minute"))
        if (any(type(value) is not int for value in (day, start, end)) or day not in WEEKDAYS
                or not 0 <= start < end <= 1440):
            raise ValueError(f"{label} has an invalid weekday or paid interval")
        minutes = set(range(start, end))
        if days[day] & minutes:
            raise ValueError(f"{label} has overlapping paid intervals")
        days[day].update(minutes)
    return days


def paid_work_interval(facts):
    start, duration = facts.get("work_start_minute"), facts.get("interval_paid_minutes")
    try:
        workday = date.fromisoformat(facts.get("work_date"))
    except (TypeError, ValueError):
        return None, None
    if (type(start) is not int or type(duration) is not int
            or not 0 <= start < start + duration <= 1440):
        return None, None
    return workday, range(start, start + duration)


def condition_intervals(condition, paid):
    intervals = []
    for _, group in groupby(enumerate(sorted(paid)), lambda pair: pair[1] - pair[0]):
        minutes = [minute for _, minute in group]
        intervals.append(dict(condition=condition, start_minute=minutes[0], end_minute=minutes[-1] + 1))
    return intervals


def derive_roster_change(records, facts):
    """Return the review status and sourced half-open ranges within the actual paid interval."""
    if not isinstance(records, dict) or records.keys() - {"event", "original_week", "changed_week", "following_week"}:
        raise ValueError("retail_roster_change expects event, original_week, changed_week and following_week")
    event = records.get("event")
    if event is not None and event not in EVENTS:
        raise ValueError(f"Retail roster change event must be one of {', '.join(EVENTS)}")
    if event is None:
        return "missing_event", []
    if event in ("emergency", "permanent"):
        return event, []

    workday, actual = paid_work_interval(facts)
    if workday is None:
        return "missing_work_interval", []
    monday = workday - timedelta(days=workday.weekday())
    original = paid_minutes(records.get("original_week"), monday, "original_week")
    changed = paid_minutes(records.get("changed_week"), monday, "changed_week")
    following = paid_minutes(records.get("following_week"), monday + timedelta(days=7), "following_week")
    if original is None or changed is None:
        return "missing_original_or_changed_week", []

    day = workday.isoweekday()
    extra = (changed[day] - original[day]).intersection(actual)
    if not extra:
        return "no_extra_work_in_interval", []
    if following is None:
        return "missing_following_week", []
    if following != original:
        return "no_following_week_reversion", []
    if any(original[weekday] - changed[weekday] for weekday in WEEKDAYS):
        return "reshuffled_paid_time", []

    return "derived", condition_intervals("one_off_change", extra)


INCOMPLETE = {
    "missing_event", "missing_work_interval", "missing_original_or_changed_week",
    "missing_following_week", "reshuffled_paid_time",
}
