"""Verify the Retail Sunday rest rule and its interaction with pricing."""
from copy import deepcopy
import json
import unittest

from run_v2 import HERE, calculate, v1


class RegularSundayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = v1.database()
        cls.addClassCleanup(cls.db.close)
        cls.breach = json.loads((HERE / "sunday_roster_example.json").read_text(encoding="utf-8"))

    def scenario(self, **changes):
        return deepcopy(self.breach) | changes

    def set_workdays(self, facts, week, *days):
        facts["retail_sunday_roster"][week]["paid_intervals"] = [
            dict(weekday=day, start_minute=540, end_minute=660) for day in days
        ]

    def test_friday_through_sunday_qualifies(self):
        facts = self.scenario()
        self.set_workdays(facts, "second_week", 1, 2, 3, 4)
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "three_consecutive_days_including_weekend")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_saturday_through_monday_can_cross_a_week_boundary(self):
        facts = self.scenario()
        self.set_workdays(facts, "second_week", 1, 2, 3, 4, 5)
        self.set_workdays(facts, "third_week", 2, 3, 4, 5, 6, 7)
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "three_consecutive_days_including_weekend")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_three_day_break_without_complete_weekend_does_not_qualify(self):
        for second, third in (
            ((1, 2, 3, 7), None),  # Thu through Sat, no Sun.
            ((1, 2, 3, 4, 5, 6), (3, 4, 5, 6, 7)),  # Sun through Tue, no Sat.
        ):
            with self.subTest(second=second, third=third):
                facts = self.scenario()
                self.set_workdays(facts, "second_week", *second)
                if third:
                    self.set_workdays(facts, "third_week", *third)
                [row] = calculate(self.db, facts)
                review = row["regular_sunday_review"]
                self.assertEqual(review["status"], "breach_affected_minutes_unresolved")
                self.assertEqual(review["derived_intervals"], [])
                self.assertEqual((review["source"]["first_block"], review["source"]["last_block"]),
                                 ("P000432", "P000437"))
                self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))

    def test_last_weekend_cannot_borrow_monday_from_next_cycle(self):
        facts = self.scenario()
        self.set_workdays(facts, "fourth_week", 1, 2, 3, 4, 5)
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "breach_affected_minutes_unresolved")

    def test_confirmed_agreement_and_incomplete_agreement(self):
        facts = self.scenario()
        facts["retail_sunday_roster"]["agreement"] = {
            "employee_requested_in_writing": True, "voluntary": True, "mutually_agreed": True,
            "recorded": True, "in_effect": True, "roster_matches_agreement": True,
        }
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "documented_alternative_agreement")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))
        del facts["retail_sunday_roster"]["agreement"]["in_effect"]
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "missing_agreement_facts")
        self.assertIsNone(row["total_cents"])

    def test_missing_cycle_week_and_unconfirmed_worker_status(self):
        for field, expected in (
            ("third_week", "missing_roster_weeks"),
            ("regular_sunday_worker", "missing_regular_sunday_status"),
        ):
            with self.subTest(field=field):
                facts = self.scenario()
                facts["retail_sunday_roster"][field] = None
                [row] = calculate(self.db, facts)
                self.assertEqual(row["regular_sunday_review"]["status"], expected)
                self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))

    def test_known_qualifying_break_survives_an_unrelated_missing_week(self):
        facts = self.scenario()
        self.set_workdays(facts, "second_week", 1, 2, 3, 4)
        facts["retail_sunday_roster"]["fourth_week"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "three_consecutive_days_including_weekend")
        self.assertEqual(row["total_cents"], 0)

    def test_nonregular_sunday_worker_needs_no_four_week_records(self):
        facts = self.scenario(retail_sunday_roster={"regular_sunday_worker": False})
        [row] = calculate(self.db, facts)
        self.assertEqual(row["regular_sunday_review"]["status"], "not_regular_sunday_worker")
        self.assertEqual(row["total_cents"], 0)

    def test_full_span_proof_prices_unresolved_rest_case_only_when_complete(self):
        for start, amount in ((1270, 1391), (1250, None)):
            with self.subTest(start=start):
                facts = self.scenario(work_start_minute=start, interval_paid_minutes=20)
                facts["retail_sunday_roster"]["third_week"] = None
                [row] = calculate(self.db, facts)
                self.assertEqual(row["regular_sunday_review"]["status"], "missing_roster_weeks")
                self.assertEqual(row["total_cents"], amount)
                if amount is not None:
                    self.assertEqual(row["incomplete_eligibility_review"], "missing_roster_facts")
                    self.assertEqual({e["first_block"] for e in row["evidence"] if e["role"] == "trigger_basis"},
                                     {"P000372"})
                else:
                    self.assertEqual(row["status"], "missing_roster_facts")


if __name__ == "__main__":
    unittest.main()
