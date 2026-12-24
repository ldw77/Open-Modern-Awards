"""Verify the roster-record path using the same SQLite entry point as other v2 cases."""
from copy import deepcopy
import json
import unittest

from run_v2 import HERE, calculate, v1


class RosterChangeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = v1.database()
        cls.addClassCleanup(cls.db.close)
        cls.fixture = json.loads((HERE / "r06_roster.json").read_text(encoding="utf-8"))

    def scenario(self, **facts):
        return deepcopy(self.fixture) | facts

    def test_r06_derives_extra_minutes_and_does_not_pay_overlap_twice(self):
        self.assertEqual(self.fixture["roster_condition_intervals"], [])
        [row] = calculate(self.db, self.fixture)
        self.assertEqual((row["worked_overtime_minutes"], row["total_cents"]), (55, 3824))
        self.assertEqual(row["roster_change_review"], {"status": "derived", "derived_intervals": [
            {"condition": "one_off_change", "start_minute": 410, "end_minute": 430},
        ]})
        self.assertEqual({e["locator"].split(" / ")[-1] for e in row["evidence"] if e["role"] == "trigger"},
                         {"full-time (i)", "full-time (ii)", "full-time (iii)"})
        source, = (e for e in row["evidence"] if e["first_block"] == "P000452")
        self.assertEqual(source["last_block"], "P000453")
        self.assertTrue(source["url"].endswith("#_Ref75791760"))

    def test_emergency_and_permanent_changes_do_not_trigger_one_off_pay(self):
        for event in ("emergency", "permanent"):
            with self.subTest(event=event):
                facts = self.scenario(work_start_minute=420, interval_paid_minutes=60,
                                      ordinary_minutes_remaining=120)
                facts["retail_roster_change"]["event"] = event
                if event == "permanent":
                    facts["retail_roster_change"]["following_week"] = None
                [row] = calculate(self.db, facts)
                self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))
                self.assertEqual(row["roster_change_review"], {"status": event, "derived_intervals": []})

    def test_missing_following_week_withholds_total_if_it_could_change(self):
        facts = self.scenario()
        facts["retail_roster_change"]["following_week"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))
        self.assertEqual(row["roster_change_review"]["status"], "missing_following_week")

    def test_missing_following_week_can_price_fully_outside_span(self):
        facts = self.scenario(interval_paid_minutes=10)
        facts["retail_roster_change"]["following_week"] = None
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["worked_overtime_minutes"], row["total_cents"]), ("payable", 10, 695))
        self.assertEqual(row["incomplete_eligibility_review"], "missing_roster_facts")
        self.assertEqual(row["roster_change_review"]["status"], "missing_following_week")
        self.assertNotIn("P000452", {e["first_block"] for e in row["evidence"]})

    def test_confirmed_non_reversion_does_not_trigger_one_off_pay(self):
        facts = self.scenario(work_start_minute=420, interval_paid_minutes=60, ordinary_minutes_remaining=120)
        records = facts["retail_roster_change"]
        records["following_week"]["paid_intervals"] = records["changed_week"]["paid_intervals"]
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))
        self.assertEqual(row["roster_change_review"]["status"], "no_following_week_reversion")

    def test_shifted_hours_and_double_entry_require_resolution(self):
        facts = self.scenario()
        friday = facts["retail_roster_change"]["changed_week"]["paid_intervals"][-2]
        friday["end_minute"] -= 20
        [row] = calculate(self.db, facts)
        self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))
        self.assertEqual(row["roster_change_review"]["status"], "reshuffled_paid_time")
        facts["roster_condition_intervals"] = [dict(condition="one_off_change", start_minute=410, end_minute=430)]
        with self.assertRaisesRegex(ValueError, "Supply the roster records or"):
            calculate(self.db, facts)


if __name__ == "__main__":
    unittest.main()
