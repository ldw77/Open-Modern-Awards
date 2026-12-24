"""Exercise derived weekly rostering cases through the shared SQLite evaluator."""
from copy import deepcopy
import json
import unittest

from run_v2 import HERE, calculate, v1


class WeeklyRosterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = v1.database()
        cls.addClassCleanup(cls.db.close)
        cls.fixture = json.loads((HERE / "r09_roster.json").read_text(encoding="utf-8"))

    def scenario(self, **changes):
        return deepcopy(self.fixture) | changes

    def test_r09_six_plus_five_derives_sunday_overtime_from_records(self):
        self.assertEqual(self.fixture["roster_condition_intervals"], [])
        [row] = calculate(self.db, self.fixture)
        self.assertEqual((row["status"], row["worked_overtime_minutes"], row["total_cents"]),
                         ("payable", 30, 3267))
        self.assertEqual(row["weekly_roster_review"], {"status": "derived", "derived_intervals": [
            dict(condition="weekly_days", start_minute=600, end_minute=630),
        ]})
        source, = [e for e in row["evidence"] if e["first_block"] == "P000421"]
        self.assertEqual(source["last_block"], "P000423")
        self.assertTrue(source["url"].endswith("#_Ref530134757"))

    def test_six_plus_four_leaves_no_pay_from_weekly_days(self):
        facts = self.scenario()
        second = facts["retail_weekly_roster"]["second_week"]
        second["paid_intervals"] = [row for row in second["paid_intervals"] if row["weekday"] != 6]
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))
        self.assertEqual(row["weekly_roster_review"]["status"], "paired_week_exception")

    def test_missing_paired_week_withholds_total_when_minutes_are_unresolved(self):
        facts = self.scenario()
        facts["retail_weekly_roster"]["second_week"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))
        self.assertEqual(row["weekly_roster_review"]["status"], "missing_paired_week")

    def test_missing_paired_week_keeps_verified_full_span_pricing(self):
        facts = self.scenario(work_start_minute=510, interval_paid_minutes=30)
        facts["retail_weekly_roster"]["second_week"] = None
        sunday = facts["retail_weekly_roster"]["first_week"]["paid_intervals"][-1]
        sunday.update(start_minute=510, end_minute=540)
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["worked_overtime_minutes"], row["total_cents"]),
                         ("payable", 30, 3267))
        self.assertEqual(row["weekly_roster_review"]["status"], "missing_paired_week")
        self.assertEqual(row["incomplete_eligibility_review"], "missing_roster_facts")

    def test_missing_paired_week_does_not_block_a_confirmed_baseline_day(self):
        facts = self.scenario(work_date="2026-07-10")
        facts["retail_weekly_roster"]["second_week"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))
        self.assertEqual(row["weekly_roster_review"]["status"], "within_baseline_days")

    def test_six_plus_five_without_baseline_does_not_assume_sunday_is_the_added_day(self):
        facts = self.scenario()
        facts["retail_weekly_roster"]["five_day_baseline"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))
        self.assertEqual(row["weekly_roster_review"]["status"], "weekly_day_attribution_unresolved")

    def test_six_day_week_can_be_second_in_cycle(self):
        facts = self.scenario(work_date="2026-07-19", pay_period_start="2026-07-13", pay_period_end="2026-07-19")
        roster = facts["retail_weekly_roster"]
        roster["first_week"]["paid_intervals"], roster["second_week"]["paid_intervals"] = (
            roster["second_week"]["paid_intervals"], roster["first_week"]["paid_intervals"],
        )
        roster["five_day_baseline"]["week_start"] = "2026-07-13"
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("payable", 3267))

    def test_paid_minutes_are_intersected_with_added_ordinary_roster_day(self):
        [row] = calculate(self.db, self.scenario(work_start_minute=590, interval_paid_minutes=50))
        self.assertEqual((row["worked_overtime_minutes"], row["total_cents"]), (30, 3267))

    def test_manual_weekly_interval_and_records_cannot_be_combined(self):
        with self.assertRaisesRegex(ValueError, "or a reviewed weekly_days interval"):
            calculate(self.db, self.scenario(roster_condition_intervals=[
                dict(condition="weekly_days", start_minute=600, end_minute=630),
            ]))


if __name__ == "__main__":
    unittest.main()
