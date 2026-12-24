"""Run the shared overtime evaluator v2 with the frozen rates and v1 pricing rules."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import run as v1  # noqa: E402
from rest_roster import INCOMPLETE as REST_INCOMPLETE, review_consecutive_days_off  # noqa: E402
from roster_change import INCOMPLETE as CHANGE_INCOMPLETE, derive_roster_change  # noqa: E402
from sunday_roster import INCOMPLETE as SUNDAY_INCOMPLETE, review_sunday_workers  # noqa: E402
from weekly_roster import INCOMPLETE as WEEKLY_INCOMPLETE, derive_weekly_roster  # noqa: E402


ROSTER_GUARD = "             WHEN uses_roster_conditions AND (ordinary_before IS NULL"
ROSTER_PENDING = "             WHEN uses_roster_conditions AND :roster_review_pending THEN 'missing_roster_facts'\n"


def query_v2():
    """Reuse frozen pricing with a narrowly scoped, separately verified eligibility branch."""
    replacements = (
        ("             WHEN uses_span AND (start_minute IS NULL",
         "             WHEN :verified_review IS NOT NULL THEN 'eligible'\n"
         "             WHEN uses_span AND (start_minute IS NULL"),
        (ROSTER_GUARD, ROSTER_PENDING + ROSTER_GUARD),
        ("FROM screened s WHERE s.screened_status='eligible' AND s.uses_span",
         "FROM screened s WHERE s.screened_status='eligible' AND s.uses_span\n"
         "      AND s.newsagency IN (0,1) AND s.video_shop IN (0,1) AND s.extended_trading IN (0,1)"),
        ("             WHEN worked_ot=0 AND total_limit IS NOT NULL",
         "             WHEN :verified_review IS NOT NULL AND worked_ot<>duration THEN :verified_review\n"
         "             WHEN worked_ot=0 AND total_limit IS NOT NULL"),
        ("       t.band_evidence, t.rate_evidence,",
         "       CASE WHEN t.band_no IS NOT NULL THEN :verified_review END AS incomplete_eligibility_review,\n"
         "       t.band_evidence, t.rate_evidence,"),
    )
    query = v1.QUERY
    for before, after in replacements:
        if query.count(before) != 1:
            raise ValueError(f"Unexpected v1 SQL boundary: {before!r}")
        query = query.replace(before, after)
    return query


QUERY = query_v2()
PREFIX, MARKER, _ = v1.QUERY.partition("active_extensions AS MATERIALIZED (\n")
if not MARKER or PREFIX.count(ROSTER_GUARD) != 1:
    raise ValueError("Cannot locate the eligibility boundary in the frozen query")
PROOF = PREFIX.replace(ROSTER_GUARD, ROSTER_PENDING + ROSTER_GUARD) + (HERE / "clock_eligibility.sql").read_text(encoding="utf-8")
REVIEW_FACTS = (
    "newsagency", "video_shop", "extended_trading", "ordinary_minutes_worked_before",
    "extended_ordinary_day", "roster_condition_intervals", "ordinary_minutes_remaining",
)


class VersionedQuery:
    """Reuse the frozen input validation and evidence renderer with v2 eligibility."""

    def __init__(self, db, roster_review_pending):
        self.db = db
        self.roster_review_pending = roster_review_pending

    def execute(self, sql, params=()):
        if sql != v1.QUERY:
            return self.db.execute(sql, params)
        params = dict(params, roster_review_pending=self.roster_review_pending)
        proof = None
        if params["work_start_minute"] is not None and (
            self.roster_review_pending or any(params[key] is None for key in REVIEW_FACTS)
        ):
            proof = self.db.execute(PROOF, params).fetchone()
        return self.db.execute(QUERY, dict(params, verified_review=proof[0] if proof else None))


ROSTER_RECORDS = (
    ("retail_roster_change", "one_off_change", "roster_change_review", derive_roster_change, CHANGE_INCOMPLETE),
    ("retail_weekly_roster", "weekly_days", "weekly_roster_review", derive_weekly_roster, WEEKLY_INCOMPLETE),
    ("retail_rest_roster", "weekly_rest", "consecutive_days_off_review", review_consecutive_days_off, REST_INCOMPLETE),
    ("retail_sunday_roster", "sunday_rest", "regular_sunday_review", review_sunday_workers, SUNDAY_INCOMPLETE),
)


def calculate(db, facts):
    reviews = {}
    pending = False
    records = [entry for entry in ROSTER_RECORDS if isinstance(facts, dict) and entry[0] in facts]
    if records:
        if facts.get("award_code") != "MA000004":
            raise ValueError("Retail roster records are only supported for MA000004")
        facts = facts.copy()
        supplied = facts.get("roster_condition_intervals")
        if supplied is not None and not isinstance(supplied, list):
            raise ValueError("roster_condition_intervals must be a list or null")
        pending = supplied is None
        derived = []
        for field, condition, label, derive, incomplete in records:
            if any(isinstance(item, dict) and item.get("condition") == condition for item in supplied or ()):
                raise ValueError(f"Supply the roster records or a reviewed {condition} interval")
            status, intervals = derive(facts.pop(field), facts)
            reviews[label] = {"status": status, "derived_intervals": intervals}
            pending |= status in incomplete
            derived.extend(intervals)
        if derived:
            facts["roster_condition_intervals"] = (supplied or []) + derived

    rows = v1.calculate(VersionedQuery(db, pending), facts)
    for label, condition in (("consecutive_days_off_review", "weekly_rest"), ("regular_sunday_review", "sunday_rest")):
        if label in reviews:
            source = db.execute("""
                SELECT e.locator, e.first_block, e.last_block, s.library_url || e.anchor AS url
                FROM reviewed_roster_condition c JOIN rate_schedule s USING (schedule_id)
                JOIN evidence e ON e.schedule_id=c.schedule_id AND e.evidence_id=c.evidence_id
                WHERE s.schedule_id=? AND c.condition_key=?
            """, (rows[0]["schedule_id"], condition)).fetchone()
            if source is not None:
                reviews[label]["source"] = dict(source)
    for row in rows:
        row.update(reviews)
        if row["incomplete_eligibility_review"] is None:
            del row["incomplete_eligibility_review"]
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--input", type=Path, help="Read one scenario or a list of scenarios from an existing JSON file")
    choice.add_argument("--r10", action="store_true", help="Run R10 and the partial-span control")
    args = parser.parse_args()
    try:
        if args.input:
            payload = json.loads(args.input.read_text(encoding="utf-8"))
            scenarios = payload if isinstance(payload, list) else [payload]
        elif args.r10:
            fixtures = HERE.parent / "validation" / "retail-v1" / "scenarios.json"
            r10 = next(case["input"] for case in json.loads(fixtures.read_text(encoding="utf-8"))
                       if case["id"] == "R10")
            scenarios = [r10, r10 | {"work_start_minute": 1250}]
        else:
            scenarios = [dict(facts, award_code=award) for award, facts in v1.SAMPLES.items()]
        with closing(v1.database()) as db:
            results = [calculate(db, scenario) for scenario in scenarios]
    except (OSError, ValueError) as error:
        parser.error(str(error))
    json.dump(results, sys.stdout, indent=2)
    print()


if __name__ == "__main__":
    main()
