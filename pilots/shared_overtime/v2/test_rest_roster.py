"""Test the Retail consecutive-days-off finding and its pricing interaction."""
from copy import deepcopy
import json
import unittest

from run_v2 import HERE, calculate, v1


class ConsecutiveDaysOffTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = v1.database()
        cls.addClassCleanup(cls.db.close)
        cls.breach = json.loads((HERE / "rest_roster_example.json").read_text(encoding="utf-8"))

    def scenario(self, **changes):
        return deepcopy(self.breach) | changes

    def change_days(self, facts, first, second):
        records = facts["retail_rest_roster"]
        for week, days in (("first_week", first), ("second_week", second)):
            records[week]["paid_intervals"] = [
                dict(weekday=day, start_minute=540, end_minute=660) for day in days
            ]

    def test_two_consecutive_days_off_in_each_week(self):
        facts = self.scenario()
        self.change_days(facts, [3, 4, 5, 6, 7], [1, 2, 3, 4, 5])
        [row] = calculate(self.db, facts)
        self.assertEqual(row["consecutive_days_off_review"]["status"], "two_consecutive_days_each_week")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_three_consecutive_days_off_can_cross_week_boundary(self):
        facts = self.scenario()
        self.change_days(facts, [1, 2, 3, 4, 5], [2, 3, 4, 5, 6])
        [row] = calculate(self.db, facts)
        self.assertEqual(row["consecutive_days_off_review"]["status"], "three_consecutive_days_in_cycle")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_breach_requires_attribution_and_links_clause(self):
        [row] = calculate(self.db, self.breach)
        self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))
        review = row["consecutive_days_off_review"]
        self.assertEqual(review["status"], "breach_affected_minutes_unresolved")
        self.assertEqual(review["derived_intervals"], [])
        self.assertEqual((review["source"]["first_block"], review["source"]["last_block"]),
                         ("P000424", "P000429"))
        self.assertTrue(review["source"]["url"].endswith("#_Ref518898510"))

    def test_valid_current_agreement_applies_to_the_roster(self):
        facts = self.scenario()
        facts["retail_rest_roster"]["agreement"] = {
            "employee_requested_in_writing": True, "voluntary": True, "mutually_agreed": True,
            "recorded": True, "in_effect": True, "roster_matches_agreement": True,
        }
        [row] = calculate(self.db, facts)
        self.assertEqual(row["consecutive_days_off_review"]["status"], "documented_alternative_agreement")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))
        facts["retail_rest_roster"]["agreement"]["recorded"] = False
        [row] = calculate(self.db, facts)
        self.assertEqual(row["consecutive_days_off_review"]["status"], "agreement_requires_review")
        self.assertIsNone(row["total_cents"])

    def test_incomplete_roster_or_agreement_withholds_total(self):
        for field, status in (("second_week", "missing_roster_weeks"), ("agreement", "missing_agreement_facts")):
            with self.subTest(field=field):
                facts = self.scenario()
                facts["retail_rest_roster"][field] = None
                [row] = calculate(self.db, facts)
                self.assertEqual(row["consecutive_days_off_review"]["status"], status)
                self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))

    def test_three_known_days_off_can_establish_pattern_with_missing_week(self):
        facts = self.scenario()
        self.change_days(facts, [1, 5, 6, 7], [1, 3, 5, 6, 7])
        facts["retail_rest_roster"]["second_week"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual(row["consecutive_days_off_review"]["status"], "three_consecutive_days_in_cycle")
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_breach_preserves_full_span_proof_but_not_partial_pricing(self):
        for start, amount in ((1270, 1391), (1250, None)):
            with self.subTest(start=start):
                facts = self.scenario(work_start_minute=start, interval_paid_minutes=20)
                [row] = calculate(self.db, facts)
                self.assertEqual(row["consecutive_days_off_review"]["status"], "breach_affected_minutes_unresolved")
                self.assertEqual(row["total_cents"], amount)
                if amount is not None:
                    self.assertEqual(row["incomplete_eligibility_review"], "missing_roster_facts")
                    self.assertEqual({e["first_block"] for e in row["evidence"] if e["role"] == "trigger_basis"},
                                     {"P000372"})
                else:
                    self.assertEqual(row["status"], "missing_roster_facts")


if __name__ == "__main__":
    unittest.main()
