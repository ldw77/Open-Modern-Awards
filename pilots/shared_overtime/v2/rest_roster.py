"""Check the Retail roster's consecutive days off without attributing overtime."""
from itertools import groupby

from weekly_roster import paired_roster


AGREEMENT_FACTS = {
    "employee_requested_in_writing", "voluntary", "mutually_agreed", "recorded",
    "in_effect", "roster_matches_agreement",
}
INCOMPLETE = {
    "missing_cycle_start", "missing_work_interval", "missing_roster_weeks",
    "missing_agreement_facts", "agreement_requires_review", "breach_affected_minutes_unresolved",
}


def longest_break(days):
    return max((sum(1 for _ in run) for off, run in groupby(days) if off is True), default=0)


def days_off(week):
    return tuple(not minutes for minutes in week.values()) if week is not None else (None,) * 7


def agreement_facts(records, label):
    agreement = records.get("agreement")
    if agreement is not None and agreement is not False and (
        not isinstance(agreement, dict) or agreement.keys() - AGREEMENT_FACTS
        or any(value is not None and type(value) is not bool for value in agreement.values())
    ):
        raise ValueError(f"{label}.agreement must be false, null or documented agreement facts")
    return agreement


def rest_review_status(weeks, agreement):
    if any(week is None for week in weeks):
        return "missing_roster_weeks"
    if agreement is False:
        return "breach_affected_minutes_unresolved"
    if agreement is None:
        return "missing_agreement_facts"
    if any(agreement.get(key) is False for key in AGREEMENT_FACTS):
        return "agreement_requires_review"
    if all(agreement.get(key) is True for key in AGREEMENT_FACTS):
        return "documented_alternative_agreement"
    return "missing_agreement_facts"


def review_consecutive_days_off(records, facts):
    label = "retail_rest_roster"
    error, cycle = paired_roster(records, facts, label, {"agreement"})
    if error:
        return error, []
    _, _, _, first, second = cycle
    weeks = (first, second)
    first_off, second_off = map(days_off, weeks)
    agreement = agreement_facts(records, label)

    if longest_break(first_off) >= 2 and longest_break(second_off) >= 2:
        return "two_consecutive_days_each_week", []
    if longest_break(first_off + second_off) >= 3:
        return "three_consecutive_days_in_cycle", []
    return rest_review_status(weeks, agreement), []
