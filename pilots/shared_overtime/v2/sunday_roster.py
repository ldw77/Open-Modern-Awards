"""Check four-week breaks for Retail employees who regularly work Sundays."""
from rest_roster import INCOMPLETE as REST_INCOMPLETE, agreement_facts, days_off, rest_review_status
from weekly_roster import roster_cycle


WEEKS = ("first_week", "second_week", "third_week", "fourth_week")
INCOMPLETE = REST_INCOMPLETE | {"missing_regular_sunday_status"}


def review_sunday_workers(records, facts):
    label = "retail_sunday_roster"
    extras = {"regular_sunday_worker", "agreement"}
    if not isinstance(records, dict) or records.keys() - ({"cycle_start", *WEEKS} | extras):
        raise ValueError(f"{label} contains invalid roster fields")
    regular = records.get("regular_sunday_worker")
    if regular is None:
        return "missing_regular_sunday_status", []
    if type(regular) is not bool:
        raise ValueError(f"{label}.regular_sunday_worker must be true, false or null")
    if regular is False:
        return "not_regular_sunday_worker", []

    error, cycle = roster_cycle(records, facts, label, extras, WEEKS)
    if error:
        return error, []
    _, _, _, *weeks = cycle
    agreement = agreement_facts(records, label)
    off = tuple(day for week in weeks for day in days_off(week))
    # A qualifying three-day window is either Friday–Sunday or Saturday–Monday.
    for saturday in range(5, len(off), 7):
        for start in (saturday - 1, saturday):
            if start + 3 <= len(off) and all(day is True for day in off[start:start + 3]):
                return "three_consecutive_days_including_weekend", []
    return rest_review_status(weeks, agreement), []
