"""Run the source-linked SQLite overtime pilot for the configured awards."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from staged_query import StagedConnection  # noqa: E402

PILOTS = HERE.parent
QUERY = (HERE / "calculate.sql").read_text(encoding="utf-8")
FIELDS = """
award_code classification work_date pay_period_start pay_period_end covered scope_confirmed
public_holiday employer_directed roster_status interval_paid_minutes work_start_minute
paid_work_minutes_before prior_overtime_minutes roster_start_minute roster_finish_minute
ordinary_minutes_remaining weekly_overtime_total_minutes adjacent_to_ordinary required_day_off
normal_roster_started_previous_day continuous_from_previous_day all_purpose_allowance_cents_per_hour
newsagency video_shop extended_trading ordinary_minutes_worked_before extended_ordinary_day
roster_condition_intervals
""".split()

COMMON_SAMPLE = {
    "work_date": "2026-07-10", "pay_period_start": "2026-07-06", "pay_period_end": "2026-07-12",
    "covered": 1, "scope_confirmed": 1, "public_holiday": 0, "roster_status": "ordinary",
}
SAMPLES = {
    "MA000002": dict(COMMON_SAMPLE, classification="Level 1—Year 1", employer_directed=1,
                     interval_paid_minutes=150, paid_work_minutes_before=600, weekly_overtime_total_minutes=150),
    "MA000003": dict(COMMON_SAMPLE, classification="Fast food employee level 1",
                     interval_paid_minutes=150, paid_work_minutes_before=450, prior_overtime_minutes=0,
                     work_start_minute=1020, roster_start_minute=540, roster_finish_minute=1020),
    "MA000009": dict(COMMON_SAMPLE, classification="Level 1", interval_paid_minutes=180,
                     ordinary_minutes_remaining=30, prior_overtime_minutes=0,
                     all_purpose_allowance_cents_per_hour=0),
    "MA000004": dict(COMMON_SAMPLE, classification="Retail Employee Level 1", interval_paid_minutes=240,
                     ordinary_minutes_remaining=30, prior_overtime_minutes=0,
                     work_start_minute=720, ordinary_minutes_worked_before=300, extended_ordinary_day=False,
                     newsagency=False, video_shop=False, extended_trading=False, roster_condition_intervals=[]),
}


RETAIL_COVERAGE_SAMPLES = (
    dict(work_start_minute=390, interval_paid_minutes=90, ordinary_minutes_remaining=120,
         ordinary_minutes_worked_before=0),
    dict(work_start_minute=1020, interval_paid_minutes=60, ordinary_minutes_remaining=120,
         ordinary_minutes_worked_before=420,
         roster_condition_intervals=[dict(condition="one_off_change", start_minute=1050, end_minute=1080)]),
    dict(work_start_minute=390, interval_paid_minutes=90, ordinary_minutes_remaining=30,
         ordinary_minutes_worked_before=0,
         roster_condition_intervals=[dict(condition="one_off_change", start_minute=405, end_minute=435)]),
)


def database():
    db = sqlite3.connect(":memory:", factory=StagedConnection)
    db.row_factory = sqlite3.Row
    try:
        for relative in (
            "clerks_overtime/schema.sql",
            "clerks_overtime/clerks_seed.sql",
            "fast_food_overtime/extensions.sql",
            "fast_food_overtime/fast_food_seed.sql",
            "hospitality_overtime/extensions.sql",
            "hospitality_overtime/hospitality_seed.sql",
            "shared_overtime/profiles.sql",
            "shared_overtime/retail_seed.sql",
        ):
            db.executescript((PILOTS / relative).read_text(encoding="utf-8"))
    except Exception:
        db.close()
        raise
    return db


def calculate(db, facts):
    if not isinstance(facts, dict):
        raise ValueError("A scenario must be a JSON object")
    unknown = set(facts) - set(FIELDS)
    if unknown:
        raise ValueError(f"Unknown scenario fields: {', '.join(sorted(unknown))}")
    params = {field: facts.get(field) for field in FIELDS}
    intervals = params.pop("roster_condition_intervals")
    if any(value is not None and not isinstance(value, (str, int, float)) for value in params.values()):
        raise ValueError("Scenario values other than roster_condition_intervals must be scalars or null")
    if intervals is not None:
        if not isinstance(intervals, list) or any(
            not isinstance(item, dict)
            or set(item) != {"condition", "start_minute", "end_minute"}
            or not isinstance(item["condition"], str)
            or type(item["start_minute"]) is not int
            or type(item["end_minute"]) is not int
            or not 0 <= item["start_minute"] < item["end_minute"] <= 1440
            for item in intervals
        ):
            raise ValueError("roster_condition_intervals must list condition keys and increasing integer minute bounds")
    params["roster_condition_intervals"] = json.dumps(intervals) if intervals is not None else None
    evidence_fields = {
        "weekly_evidence": "weekly_threshold", "floor_evidence": "minimum_payment",
        "exception_evidence": "minimum_exception", "base_evidence_id": "base_rate",
        "formula_evidence_id": "rate_basis", "band_evidence": "band", "rate_evidence": "rate",
    }
    rows = []
    for raw in db.execute(QUERY, params):
        row = dict(raw)
        triggers = (row.pop("trigger_evidence") or "").split(",")
        references = [("trigger", key) for key in triggers if key]
        support = (row.pop("trigger_basis_evidence") or "").split(",")
        references.extend(("trigger_basis", key) for key in support if key)
        for key, role in evidence_fields.items():
            if (evidence_id := row.pop(key)) is not None:
                references.append((role, evidence_id))
        row["evidence"] = []
        for role, evidence_id in references:
            citation = db.execute("""
                SELECT e.locator, e.first_block, e.last_block, s.library_url || e.anchor AS url
                FROM evidence e JOIN rate_schedule s USING (schedule_id)
                WHERE e.schedule_id=? AND e.evidence_id=?
            """, (row["schedule_id"], evidence_id)).fetchone()
            row["evidence"].append({"role": role, **dict(citation)})
        rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--input", type=Path, help="Read one scenario or a list of scenarios from JSON")
    choice.add_argument("--sample", choices=tuple(SAMPLES), help="Run only the named award's sample")
    choice.add_argument("--retail-coverage", action="store_true", help="Run three Retail trigger examples")
    args = parser.parse_args()
    try:
        if args.input:
            payload = json.loads(args.input.read_text(encoding="utf-8"))
            scenarios = payload if isinstance(payload, list) else [payload]
        elif args.retail_coverage:
            retail = dict(SAMPLES["MA000004"], award_code="MA000004")
            scenarios = [retail | changes for changes in RETAIL_COVERAGE_SAMPLES]
        else:
            codes = (args.sample,) if args.sample else SAMPLES
            scenarios = [dict(SAMPLES[code], award_code=code) for code in codes]
        with closing(database()) as db:
            results = [calculate(db, scenario) for scenario in scenarios]
    except (OSError, ValueError) as error:
        parser.error(str(error))
    json.dump(results, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
