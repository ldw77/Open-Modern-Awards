"""Tests against the scoped Hospitality policy and pinned evidence."""
import unittest

from build_hospitality import AWARD, CLERKS, EDITION, PILOTS, SOURCE_HASH, build_seed
from build_evidence import pinned_award
from run import HERE, SAMPLE, calculate, database


class HospitalityOvertimeTests(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)

    def rows(self, **changes):
        return calculate(self.db, {**SAMPLE, **changes})

    def day_off(self, **changes):
        values = {
            "roster_status": "rostered_day_off", "required_day_off": 1,
            "ordinary_minutes_remaining": None, "interval_paid_minutes": 60,
            "normal_roster_started_previous_day": 0, "continuous_from_previous_day": 0,
        }
        values.update(changes)
        [row] = self.rows(**values)
        return row

    def test_weekday_fixture_reproduces_transfer_result_from_ordinary_minutes(self):
        rows = self.rows()
        self.assertEqual([(r["minutes"], r["cents_per_hour"], r["line_cents"])
                          for r in rows], [(120, 3966, 7932), (30, 5288, 2644)])
        self.assertEqual([r["total_cents"] for r in rows], [10576, 10576])
        for row in rows:
            self.assertEqual(row["trigger_clause"], "28.2(a)")
            self.assertEqual(row["source_sha256"], SOURCE_HASH)
            self.assertEqual(row["rate_block"], "P001557")
            self.assertIn(EDITION, row["rate_url"])
            self.assertEqual(row["worked_overtime_minutes"], 150)

    def test_weekday_bands_are_based_on_known_same_day_progress(self):
        [row] = self.rows(ordinary_minutes_remaining=0, interval_paid_minutes=30, prior_overtime_minutes=120)
        self.assertEqual((row["band_no"], row["minutes"], row["total_cents"]), (2, 30, 2644))

    def test_at_ordinary_hours_boundary(self):
        [row] = self.rows(ordinary_minutes_remaining=180)
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_weekend_uses_flat_rate_without_fast_food_sunday_minimum(self):
        for date in ("2026-07-11", "2026-07-12"):
            with self.subTest(date=date):
                [row] = self.rows(work_date=date, interval_paid_minutes=60, ordinary_minutes_remaining=0)
                self.assertEqual((row["rate_context"], row["minutes"], row["total_cents"]), ("weekend", 60, 5288))
                self.assertIsNone(row["minimum_block"])

    def test_weekday_rostered_day_off_floor_and_evidence(self):
        row = self.day_off()
        self.assertEqual((row["worked_overtime_minutes"], row["payable_minutes"],
                          row["minimum_top_up_minutes"], row["total_cents"]), (60, 240, 180, 21152))
        self.assertEqual((row["trigger_block"], row["minimum_block"], row["exception_block"], row["band_block"]),
                         ("P000877", "P000878", "P000879", "P000888"))
        self.assertIn(EDITION, row["minimum_url"])

    def test_each_previous_day_exception_disapplies_floor(self):
        for changes in (dict(normal_roster_started_previous_day=1),
                        dict(continuous_from_previous_day=1),
                        dict(normal_roster_started_previous_day=1, continuous_from_previous_day=None)):
            with self.subTest(changes=changes):
                row = self.day_off(**changes)
                self.assertEqual((row["minimum_exception"], row["payable_minutes"], row["total_cents"]),
                                 (1, 60, 5288))

    def test_four_hour_floor_does_not_truncate_longer_work(self):
        row = self.day_off(interval_paid_minutes=300)
        self.assertEqual((row["worked_overtime_minutes"], row["payable_minutes"],
                          row["minimum_top_up_minutes"], row["total_cents"]), (300, 300, 0, 26440))

    def test_unresolved_continuity_and_multiple_engagements(self):
        for row, status in (
            (self.day_off(continuous_from_previous_day=None), "missing_prior_day_continuity"),
            (self.day_off(prior_overtime_minutes=30), "outside_pilot"),
            (self.day_off(required_day_off=None), "missing_day_off_direction"),
        ):
            self.assertEqual(row["status"], status)
            self.assertIsNone(row["total_cents"])

    def test_accrued_day_off_uses_weekend_rate_but_weekday_is_unresolved(self):
        weekend = self.day_off(roster_status="accrued_day_off", work_date="2026-07-12")
        weekday = self.day_off(roster_status="accrued_day_off")
        self.assertEqual((weekend["rate_context"], weekend["total_cents"]), ("weekend", 21152))
        self.assertEqual((weekday["status"], weekday["total_cents"]), ("unresolved_rate_context", None))

    def test_confirmed_allowance_is_included_before_multiplication(self):
        rows = self.rows(all_purpose_allowance_cents_per_hour=100)
        self.assertEqual([row["cents_per_hour"] for row in rows], [4116, 5488])
        self.assertEqual([row["published_cents_per_hour"] for row in rows], [3966, 5288])
        self.assertEqual(rows[0]["total_cents"], 10976)
        self.assertEqual(rows[0]["minimum_hourly_cents"], 2644)
        self.assertEqual(rows[0]["base_rate_block"], "P001541")
        self.assertEqual(rows[0]["basis_first_block"], "P001529")

    def test_rejects_missing_invalid_or_out_of_scope_facts(self):
        for change, expected in (
            ({"all_purpose_allowance_cents_per_hour": None}, "missing_facts"),
            ({"all_purpose_allowance_cents_per_hour": -1}, "invalid_facts"),
            ({"ordinary_minutes_remaining": None}, "missing_ordinary_hours"),
            ({"public_holiday": 1}, "outside_pilot"),
            ({"scope_confirmed": 0}, "outside_pilot"),
            ({"classification": "Managerial staff (Hotels)"}, "unknown_classification"),
            ({"work_date": "2026-07-02", "pay_period_start": "2026-06-29"}, "no_supported_schedule"),
        ):
            with self.subTest(change=change):
                [row] = self.rows(**change)
                self.assertEqual((row["status"], row["total_cents"]), (expected, None))

    def test_no_partial_pay_if_a_rate_row_is_missing(self):
        self.db.execute("DELETE FROM classification_overtime_rate WHERE schedule_id=? AND band_no=2", (EDITION,))
        [row] = self.rows()
        self.assertEqual((row["status"], row["total_cents"]), ("incomplete_rate_data", None))

    def test_all_three_pilots_fit_one_sqlite_database(self):
        fast = PILOTS / "fast_food_overtime"
        for script in (CLERKS / "clerks_seed.sql", fast / "extensions.sql", fast / "fast_food_seed.sql"):
            self.db.executescript(script.read_text(encoding="utf-8"))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual([r[0] for r in self.db.execute("SELECT DISTINCT award_code FROM rate_schedule ORDER BY 1")],
                         ["MA000002", "MA000003", "MA000009"])
        self.assertEqual(self.rows()[0]["total_cents"], 10576)

    @unittest.skipUnless(pinned_award(AWARD, EDITION), "Run download_pinned.py to include this check")
    def test_seed_rebuilds_from_the_award(self):
        self.assertEqual((HERE / "hospitality_seed.sql").read_text(encoding="utf-8"), build_seed())


if __name__ == "__main__":
    unittest.main()
