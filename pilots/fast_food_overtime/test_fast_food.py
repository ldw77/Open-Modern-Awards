"""Source-linked regression cases for the Fast Food pilot."""
import unittest

from build_fast_food import AWARD, CLERKS, EDITION, SOURCE_HASH, build_seed
from build_evidence import pinned_award
from run import HERE, SAMPLE, calculate, database


class FastFoodOvertimeTests(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)

    def query(self, **changes):
        return calculate(self.db, {**SAMPLE, **changes})

    def test_rostered_finish_after_an_ordinary_shift(self):
        rows = self.query()
        self.assertEqual([(r["minutes"], r["cents_per_hour"], r["line_cents"])
                          for r in rows], [(120, 4172, 8344), (30, 5562, 2781)])
        for row in rows:
            self.assertEqual(row["status"], "payable")
            self.assertEqual(row["total_cents"], 11125)
            self.assertEqual(row["after_roster_clause"], "20.2(c)")
            self.assertEqual(row["after_roster_block"], "P000512")
            self.assertIsNone(row["daily_limit_clause"])
            self.assertEqual(row["source_sha256"], SOURCE_HASH)
            self.assertEqual(row["rate_block"], "P000837")
            self.assertIn(EDITION, row["rate_url"])
        self.assertEqual([r["band_first_block"] for r in rows], ["P000538", "P000539"])

    def test_ten_minutes_before_roster_are_payable_without_clerks_weekly_gate(self):
        [row] = self.query(work_start_minute=530, interval_paid_minutes=20, paid_work_minutes_before=0)
        self.assertEqual((row["before_roster_clause"], row["minutes"], row["total_cents"]),
                         ("20.2(b)", 10, 695))
        self.assertIsNone(row["after_roster_clause"])

    def test_eleven_ordinary_hours_are_the_daily_boundary(self):
        common = dict(roster_start_minute=420, roster_finish_minute=1230,
                      work_start_minute=1110, paid_work_minutes_before=630)
        [at] = self.query(**common, interval_paid_minutes=30)
        [after] = self.query(**common, interval_paid_minutes=45)
        self.assertEqual((at["status"], at["total_cents"]), ("no_pilot_trigger", 0))
        self.assertEqual((after["daily_limit_clause"], after["minutes"], after["total_cents"]),
                         ("20.2(a)(iii)", 15, 1043))

    def test_prior_overtime_does_not_advance_ordinary_daily_limit(self):
        [row] = self.query(roster_start_minute=420, roster_finish_minute=1230,
                           work_start_minute=1110, paid_work_minutes_before=640,
                           prior_overtime_minutes=30, interval_paid_minutes=45)
        self.assertEqual((row["status"], row["total_cents"]), ("no_pilot_trigger", 0))

    def test_overlapping_triggers_do_not_double_count(self):
        [row] = self.query(roster_start_minute=360, roster_finish_minute=1080,
                           work_start_minute=1080, paid_work_minutes_before=660,
                           interval_paid_minutes=30)
        self.assertEqual((row["daily_limit_clause"], row["after_roster_clause"], row["minutes"]),
                         ("20.2(a)(iii)", "20.2(c)", 30))
        self.assertEqual(row["total_cents"], 2086)

    def test_monday_to_saturday_band_uses_only_prior_same_day_overtime(self):
        rows = self.query(work_date="2026-07-11", prior_overtime_minutes=90, interval_paid_minutes=60)
        self.assertEqual([(r["band_no"], r["minutes"]) for r in rows], [(1, 30), (2, 30)])
        self.assertEqual(rows[0]["total_cents"], 4867)
        [fresh_day] = self.query(work_date="2026-07-11", interval_paid_minutes=60)
        self.assertEqual((fresh_day["band_no"], fresh_day["total_cents"]), (1, 4172))

    def sunday(self, **changes):
        return self.query(**{
            "work_date": "2026-07-12", "work_start_minute": 1080,
            "interval_paid_minutes": 60, **changes,
        })[0]

    def test_detached_sunday_minimum_preserves_worked_and_paid_minutes(self):
        row = self.sunday(adjacent_to_ordinary=0)
        self.assertEqual((row["worked_overtime_minutes"], row["payable_minutes"],
                          row["minimum_top_up_minutes"], row["total_cents"]), (60, 240, 180, 22248))
        self.assertEqual(row["minimum_clause"], "20.5")
        self.assertEqual(row["minimum_last_block"], "P000532")
        self.assertIn(EDITION, row["minimum_url"])
        self.assertEqual(row["band_first_block"], "P000540")

    def test_adjacent_sunday_excludes_minimum_and_missing_adjacency_blocks_amount(self):
        adjacent = self.sunday(adjacent_to_ordinary=1, work_start_minute=1020)
        unknown = self.sunday()
        self.assertEqual((adjacent["payable_minutes"], adjacent["total_cents"]), (60, 5562))
        self.assertIsNone(adjacent["minimum_clause"])
        self.assertEqual((unknown["status"], unknown["total_cents"]), ("missing_sunday_adjacency", None))

    def test_sunday_minimum_does_not_add_pay_above_four_hours(self):
        row = self.sunday(adjacent_to_ordinary=0, interval_paid_minutes=250)
        self.assertEqual((row["payable_minutes"], row["minimum_top_up_minutes"], row["total_cents"]),
                         (250, 0, 23175))

    def test_sunday_detached_requires_one_complete_overtime_interval(self):
        row = self.sunday(adjacent_to_ordinary=0, prior_overtime_minutes=5)
        self.assertEqual((row["status"], row["total_cents"]), ("outside_pilot", None))

    def test_fail_closed_for_missing_or_outside_scope_facts(self):
        cases = [
            ({ "public_holiday": None}, "missing_facts"),
            ({ "public_holiday": 1}, "outside_pilot"),
            ({ "covered_adult_full_time": 0}, "outside_pilot"),
            ({ "scope_confirmed": 0}, "outside_pilot"),
            ({ "work_start_minute": 1420}, "invalid_facts"),
            ({ "roster_start_minute": None}, "missing_facts"),
            ({ "classification": "unknown"}, "unknown_classification"),
            ({"work_date": "2026-07-02", "pay_period_start": "2026-06-29"}, "no_supported_schedule"),
        ]
        for change, status in cases:
            with self.subTest(change=change):
                [row] = self.query(**change)
                self.assertEqual((row["status"], row["total_cents"]), (status, None))

    def test_incomplete_rate_data_blocks_partial_total(self):
        self.db.execute("DELETE FROM classification_overtime_rate WHERE schedule_id = ? AND band_no = 2", (EDITION,))
        [row] = self.query()
        self.assertEqual((row["status"], row["total_cents"]), ("incomplete_rate_data", None))

    def test_two_awards_share_one_database_and_keep_their_rates(self):
        self.db.executescript((CLERKS / "clerks_seed.sql").read_text(encoding="utf-8"))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        awards = self.db.execute("SELECT DISTINCT award_code FROM rate_schedule ORDER BY award_code").fetchall()
        self.assertEqual([row[0] for row in awards], ["MA000002", "MA000003"])
        self.assertEqual(self.query()[0]["total_cents"], 11125)
        params = dict(classification="Level 1—Year 1", work_date="2026-07-10",
                      pay_period_start="2026-07-06", pay_period_end="2026-07-12",
                      covered_adult_full_time_non_shift=1, scope_confirmed=1, employer_directed=1,
                      public_holiday=0, paid_work_minutes_before=600, interval_paid_minutes=150,
                      weekly_overtime_total_minutes=150)
        rows = self.db.execute((CLERKS / "calculate.sql").read_text(encoding="utf-8"), params).fetchall()
        self.assertEqual([row["total_cents"] for row in rows], [10789, 10789])

    @unittest.skipUnless(pinned_award(AWARD, EDITION), "Run download_pinned.py to include this check")
    def test_seed_rebuilds_from_the_award(self):
        self.assertEqual(build_seed(), (HERE / "fast_food_seed.sql").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
