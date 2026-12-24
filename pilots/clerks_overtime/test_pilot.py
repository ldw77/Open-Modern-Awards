"""Tests for the pinned Clerks overtime pilot."""
import unittest

from build_evidence import AWARD, EDITION_2025, EDITION_2026, build_seed, pinned_award
from run import HERE, SAMPLE, calculate, database


class ClerksOvertimeTests(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)

    def result(self, **changes):
        return calculate(self.db, {**SAMPLE, **changes})

    def test_two_bands_and_source_trace(self):
        rows = self.result()
        self.assertEqual([(r["minutes"], r["cents_per_hour"], r["line_cents"])
                          for r in rows], [(120, 4046, 8092), (30, 5394, 2697)])
        self.assertEqual([r["total_cents"] for r in rows], [10789, 10789])
        self.assertEqual([r["band_block"] for r in rows], ["P000595", "P000596"])
        self.assertEqual(rows[0]["rate_block"], "P001227")
        for row in rows:
            self.assertEqual(row["status"], "payable")
            self.assertEqual(row["trigger_clause"], "21.1(b)")
            self.assertEqual(row["threshold_clause"], "21.3")
            for key in ("trigger_url", "threshold_url", "band_url", "rate_url"):
                self.assertIn(EDITION_2026, row[key])
            self.assertTrue(row["rate_url"].endswith("#sched_b"))

    def test_exact_two_hours(self):
        [row] = self.result(interval_paid_minutes=120, weekly_overtime_total_minutes=120)
        self.assertEqual((row["band_no"], row["total_cents"]), (1, 8092))

    def test_already_worked_overtime_uses_remaining_first_band(self):
        rows = self.result(paid_work_minutes_before=690, interval_paid_minutes=45,
                           weekly_overtime_total_minutes=135)
        self.assertEqual([(r["band_no"], r["minutes"]) for r in rows], [(1, 30), (2, 15)])
        self.assertEqual(rows[0]["total_cents"], 3372)

    def test_only_time_beyond_daily_ordinary_limit_counts(self):
        [row] = self.result(paid_work_minutes_before=570, interval_paid_minutes=60,
                            weekly_overtime_total_minutes=30)
        self.assertEqual((row["status"], row["minutes"], row["total_cents"]), ("payable", 30, 2023))

    def test_no_daily_overtime(self):
        [row] = self.result(paid_work_minutes_before=480, interval_paid_minutes=120,
                            weekly_overtime_total_minutes=0)
        self.assertEqual((row["status"], row["total_cents"]), ("no_daily_overtime", 0))

    def test_weekly_threshold_is_a_gate(self):
        [below] = self.result(interval_paid_minutes=29, weekly_overtime_total_minutes=29)
        [at] = self.result(interval_paid_minutes=29, weekly_overtime_total_minutes=30)
        self.assertEqual((below["status"], below["total_cents"]), ("below_weekly_threshold", 0))
        self.assertEqual((at["status"], at["minutes"], at["total_cents"]), ("payable", 29, 1956))

    def test_pay_period_start_controls_rate_change(self):
        common = {"work_date": "2026-07-02", "pay_period_end": "2026-07-05"}
        old = self.result(**common, pay_period_start="2026-06-29")
        new = self.result(**common, pay_period_start="2026-07-01")
        self.assertEqual((old[0]["schedule_id"], old[0]["total_cents"]), (EDITION_2025, 10296))
        self.assertEqual((new[0]["schedule_id"], new[0]["total_cents"]), (EDITION_2026, 10789))
        self.assertTrue(all(EDITION_2025 in row["rate_url"] for row in old))

    def test_another_adult_classification(self):
        [row] = self.result(classification="Level 5", interval_paid_minutes=60,
                            weekly_overtime_total_minutes=60)
        self.assertEqual((row["cents_per_hour"], row["total_cents"]), (5099, 5099))

    def test_missing_or_invalid_facts_return_no_amount(self):
        cases = [
            ({"weekly_overtime_total_minutes": None}, "missing_facts"),
            ({"public_holiday": None}, "missing_facts"),
            ({"work_date": "2026-02-30"}, "invalid_facts"),
            ({"pay_period_end": "2026-07-09"}, "invalid_facts"),
            ({"interval_paid_minutes": 30.5}, "invalid_facts"),
            ({"weekly_overtime_total_minutes": 100}, "inconsistent_weekly_overtime"),
            ({"classification": "unknown"}, "unknown_classification"),
            ({"work_date": "2025-06-30", "pay_period_start": "2025-06-30",
              "pay_period_end": "2025-07-06"}, "no_supported_schedule"),
        ]
        for changes, expected in cases:
            with self.subTest(changes=changes):
                [row] = self.result(**changes)
                self.assertEqual(row["status"], expected)
                self.assertIsNone(row["total_cents"])

    def test_scope_exclusions(self):
        for changes in ({"covered_adult_full_time_non_shift": 0}, {"scope_confirmed": 0},
                        {"employer_directed": 0}, {"public_holiday": 1}, {"work_date": "2026-07-11"}):
            with self.subTest(changes=changes):
                [row] = self.result(**changes)
                self.assertEqual(row["status"], "outside_pilot")
                self.assertIsNone(row["total_cents"])

    def test_incomplete_rate_data_never_publishes_a_partial_total(self):
        self.db.execute("DELETE FROM classification_overtime_rate WHERE schedule_id = ? "
                        "AND classification = ? AND band_no = 2", (EDITION_2026, SAMPLE["classification"]))
        [row] = self.result()
        self.assertEqual(row["status"], "incomplete_rate_data")
        self.assertIsNone(row["total_cents"])

    def test_seed_integrity(self):
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.db.execute("SELECT count(*) FROM classification_overtime_rate").fetchone()[0], 40)

    @unittest.skipUnless(pinned_award(AWARD, EDITION_2025) and pinned_award(AWARD, EDITION_2026), "Run download_pinned.py to include this check")
    def test_seed_rebuilds_from_the_award(self):
        self.assertEqual((HERE / "clerks_seed.sql").read_text(encoding="utf-8"), build_seed())


if __name__ == "__main__":
    unittest.main()
