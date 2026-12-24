"""Compare the unified query with the frozen pilots and verify the Retail data."""
from decimal import Decimal
import re
import unittest

from run import PILOTS, SAMPLES, calculate, database


LEGACY = {
    "MA000002": ("clerks_overtime", "covered_adult_full_time_non_shift", None),
    "MA000003": ("fast_food_overtime", "covered_adult_full_time", "f670745a-0fe8-f111-84e9-7c1e52623efc"),
    "MA000009": ("hospitality_overtime", "covered_adult_full_time", None),
}
LATE_ORDINARY = dict(roster_start_minute=420, roster_finish_minute=1230, work_start_minute=1110)
FAST_SUNDAY = dict(work_date="2026-07-12", work_start_minute=1080, interval_paid_minutes=60)
DAY_OFF = dict(roster_status="rostered_day_off", required_day_off=1, ordinary_minutes_remaining=None,
               interval_paid_minutes=60, normal_roster_started_previous_day=0, continuous_from_previous_day=0)
CASES = {
    "MA000002": [
        {},
        dict(interval_paid_minutes=120, weekly_overtime_total_minutes=120),
        dict(paid_work_minutes_before=690, interval_paid_minutes=45, weekly_overtime_total_minutes=135),
        dict(paid_work_minutes_before=570, interval_paid_minutes=60, weekly_overtime_total_minutes=30),
        dict(paid_work_minutes_before=480, interval_paid_minutes=120, weekly_overtime_total_minutes=0),
        dict(interval_paid_minutes=29, weekly_overtime_total_minutes=29),
        dict(interval_paid_minutes=29, weekly_overtime_total_minutes=30),
        dict(work_date="2026-07-02", pay_period_start="2026-06-29", pay_period_end="2026-07-05"),
        dict(classification="Level 5", interval_paid_minutes=60, weekly_overtime_total_minutes=60),
        dict(weekly_overtime_total_minutes=None), dict(weekly_overtime_total_minutes=100),
        dict(work_date="2026-07-11"), dict(employer_directed=0),
    ],
    "MA000003": [
        {},
        dict(work_start_minute=530, interval_paid_minutes=20, paid_work_minutes_before=0),
        dict(LATE_ORDINARY, paid_work_minutes_before=630, interval_paid_minutes=30),
        dict(LATE_ORDINARY, paid_work_minutes_before=630, interval_paid_minutes=45),
        dict(LATE_ORDINARY, paid_work_minutes_before=640, prior_overtime_minutes=30, interval_paid_minutes=45),
        dict(roster_start_minute=360, roster_finish_minute=1080, work_start_minute=1080,
             paid_work_minutes_before=660, interval_paid_minutes=30),
        dict(work_date="2026-07-11", prior_overtime_minutes=90, interval_paid_minutes=60),
        FAST_SUNDAY,
        dict(FAST_SUNDAY, adjacent_to_ordinary=0),
        dict(FAST_SUNDAY, adjacent_to_ordinary=0, interval_paid_minutes=250),
        dict(FAST_SUNDAY, adjacent_to_ordinary=1, work_start_minute=1020),
        dict(FAST_SUNDAY, adjacent_to_ordinary=0, prior_overtime_minutes=5),
        dict(roster_start_minute=None), dict(classification="unknown"),
    ],
    "MA000009": [
        {},
        dict(ordinary_minutes_remaining=0, interval_paid_minutes=30, prior_overtime_minutes=120),
        dict(ordinary_minutes_remaining=180),
        dict(work_date="2026-07-11", interval_paid_minutes=60, ordinary_minutes_remaining=0),
        dict(work_date="2026-07-12", interval_paid_minutes=60, ordinary_minutes_remaining=0),
        DAY_OFF, dict(DAY_OFF, normal_roster_started_previous_day=1),
        dict(DAY_OFF, normal_roster_started_previous_day=1, continuous_from_previous_day=None),
        dict(DAY_OFF, continuous_from_previous_day=1), dict(DAY_OFF, interval_paid_minutes=300),
        dict(DAY_OFF, continuous_from_previous_day=None), dict(DAY_OFF, prior_overtime_minutes=30),
        dict(DAY_OFF, required_day_off=None), dict(DAY_OFF, roster_status="accrued_day_off"),
        dict(DAY_OFF, roster_status="accrued_day_off", work_date="2026-07-12"),
        dict(all_purpose_allowance_cents_per_hour=100), dict(all_purpose_allowance_cents_per_hour=None),
        dict(ordinary_minutes_remaining=None), dict(public_holiday=1),
    ],
}


class SharedOvertimeTests(unittest.TestCase):
    def setUp(self):
        self.db = database()
        self.addCleanup(self.db.close)

    def rows(self, code, **changes):
        return calculate(self.db, dict(SAMPLES[code], award_code=code) | changes)

    def legacy_rows(self, code, facts):
        directory, coverage_key, edition = LEGACY[code]
        query = (PILOTS / directory / "calculate.sql").read_text(encoding="utf-8")
        if code == "MA000009":
            edition, = self.db.execute("SELECT schedule_id FROM rate_schedule WHERE award_code=?", (code,)).fetchone()
        params = {key: facts.get(key) for key in set(re.findall(r":([a-z_]+)", query))}
        params.update({coverage_key: facts["covered"], "edition": edition})
        return [dict(row) for row in self.db.execute(query, params)]

    def test_regression_matrix(self):
        fields = ("status", "classification", "work_date", "schedule_id", "source_sha256", "band_no",
                  "minutes", "percent", "cents_per_hour", "line_cents", "total_cents")
        for code, scenarios in CASES.items():
            for changes in scenarios:
                with self.subTest(code=code, changes=changes):
                    facts = SAMPLES[code] | changes
                    actual = self.rows(code, **changes)
                    expected = self.legacy_rows(code, facts)
                    self.assertEqual(len(actual), len(expected))
                    for new, old in zip(actual, expected):
                        for field in fields:
                            self.assertEqual(new[field], old[field], field)
                        if old["status"] == "payable":
                            pairs = {(e["locator"], e["url"]) for e in new["evidence"]}
                            old_pairs = {(old[key], old[key.removesuffix("_clause") + "_url"])
                                         for key in old if key.endswith("_clause") and old[key]}
                            self.assertEqual(pairs, old_pairs)
                            blocks = {e[key] for key in ("first_block", "last_block") for e in new["evidence"]}
                            self.assertLessEqual({old[key] for key in old if key.endswith("_block") and old[key]},
                                                 blocks)
                            if code != "MA000002":
                                for key in ("payable_minutes", "minimum_top_up_minutes", "worked_overtime_minutes"):
                                    self.assertEqual(new[key], old[key])

    def test_missing_or_overlapping_bands_never_pay(self):
        code = "MA000004"
        self.db.execute("UPDATE daily_overtime_band SET from_minute=179 WHERE schedule_id=("
                        "SELECT schedule_id FROM rate_schedule WHERE award_code=?) AND band_no=2", (code,))
        [row] = self.rows(code)
        self.assertEqual((row["status"], row["total_cents"]), ("incomplete_rate_data", None))
        self.db.execute("DELETE FROM classification_overtime_rate WHERE schedule_id=("
                        "SELECT schedule_id FROM rate_schedule WHERE award_code=?) AND band_no=2", (code,))
        [row] = self.rows(code)
        self.assertEqual((row["status"], row["total_cents"]), ("incomplete_rate_data", None))

    def test_retail_holdout_three_hour_band_saturday_and_sunday(self):
        code = "MA000004"
        for day in ("2026-07-10", "2026-07-11"):
            rows = self.rows(code, work_date=day)
            self.assertEqual([(r["minutes"], r["line_cents"]) for r in rows], [(180, 12516), (30, 2781)])
            self.assertEqual(rows[0]["total_cents"], 15297)
            self.assertEqual({e["first_block"] for e in rows[0]["evidence"]},
                             {"P000727", "P000738", "P001313"})
        [at] = self.rows(code, interval_paid_minutes=210)
        self.assertEqual((at["minutes"], at["percent"]), (180, 150))
        [after] = self.rows(code, ordinary_minutes_remaining=0, prior_overtime_minutes=180,
                            interval_paid_minutes=60)
        self.assertEqual((after["percent"], after["total_cents"]), (200, 5562))
        [sunday] = self.rows(code, work_date="2026-07-12", ordinary_minutes_remaining=0, interval_paid_minutes=60)
        self.assertEqual((sunday["minimum_top_up_minutes"], sunday["total_cents"]), (0, 5562))

    def retail_clock(self, **changes):
        facts = dict(work_start_minute=390, interval_paid_minutes=90,
                     ordinary_minutes_remaining=120, ordinary_minutes_worked_before=0)
        return self.rows("MA000004", **(facts | changes))

    def test_retail_ordinary_span_uses_local_day_and_half_open_bounds(self):
        cases = (
            ("2026-07-10", 390, 90, 2086, "P000372"),
            ("2026-07-10", 1230, 60, 2086, "P000372"),
            ("2026-07-11", 1050, 60, 2086, "P000373"),
            ("2026-07-12", 510, 60, 2781, "P000374"),
        )
        for date, start, duration, cents, block in cases:
            with self.subTest(date=date, start=start):
                [row] = self.retail_clock(work_date=date, work_start_minute=start, interval_paid_minutes=duration)
                self.assertEqual((row["worked_overtime_minutes"], row["total_cents"]), (30, cents))
                self.assertIn(("trigger_basis", block), {(e["role"], e["first_block"]) for e in row["evidence"]})
                self.assertTrue(any(e["locator"].endswith("full-time (ii)") and e["url"].endswith("#Table_10")
                                    for e in row["evidence"]))
        [inside] = self.retail_clock(work_start_minute=420, interval_paid_minutes=60)
        self.assertEqual((inside["status"], inside["total_cents"]), ("no_pilot_trigger", 0))

    def test_retail_span_extensions(self):
        for flags, start, date, block, cents in (
            (dict(newsagency=True), 270, "2026-07-11", "P000376", 2086),
            (dict(extended_trading=True), 1350, "2026-07-12", "P000379", 2781),
        ):
            with self.subTest(flags=flags):
                [row] = self.retail_clock(**flags, work_start_minute=start, interval_paid_minutes=60, work_date=date)
                self.assertEqual((row["worked_overtime_minutes"], row["total_cents"]), (30, cents))
                self.assertTrue(any(e["first_block"] == block and e["url"].endswith("#_Ref30605251")
                                    for e in row["evidence"]))
        [video] = self.retail_clock(video_shop=True, extended_trading=True,
                                    work_start_minute=1410, interval_paid_minutes=30)
        [other] = self.retail_clock(extended_trading=True, work_start_minute=1410, interval_paid_minutes=30)
        self.assertEqual((video["status"], other["worked_overtime_minutes"]), ("no_pilot_trigger", 30))

    def test_retail_clause_15_daily_caps(self):
        for is_extended, before, expected, block in (
            (False, 525, 45, "P000381"), (True, 525, 0, None), (True, 650, 50, "P000382"),
        ):
            with self.subTest(is_extended=is_extended, before=before):
                [row] = self.retail_clock(work_start_minute=1140, interval_paid_minutes=60,
                                          ordinary_minutes_worked_before=before, extended_ordinary_day=is_extended)
                self.assertEqual(row["worked_overtime_minutes"], expected)
                if block:
                    found = {e["first_block"]: e["locator"] for e in row["evidence"] if e["role"] == "trigger_basis"}
                    self.assertIn(block, found)
                    self.assertTrue(any(e["locator"].endswith("full-time (iii)") for e in row["evidence"]))

    def test_reviewed_roster_intervals_priced_once_with_span_and_ordinary_excess(self):
        [row] = self.retail_clock(ordinary_minutes_remaining=30, roster_condition_intervals=[
            dict(condition="one_off_change", start_minute=405, end_minute=435),
            dict(condition="weekly_days", start_minute=420, end_minute=435),
        ])
        # 390–435 qualifies by span or roster, 435–465 is ordinary, 465–480 exceeds the ordinary balance.
        self.assertEqual((row["worked_overtime_minutes"], row["total_cents"]), (60, 4172))
        self.assertEqual({e["locator"].split(" / ")[-1] for e in row["evidence"] if e["role"] == "trigger"},
                         {"full-time (i)", "full-time (ii)", "full-time (iii)"})
        change, = [e for e in row["evidence"] if e["first_block"] == "P000452"]
        self.assertEqual(change["last_block"], "P000453")
        self.assertTrue(change["url"].endswith("#_Ref75791760"))

    def test_reviewed_roster_condition_without_other_trigger(self):
        [row] = self.retail_clock(work_start_minute=600, roster_condition_intervals=[
            dict(condition="sunday_rest", start_minute=630, end_minute=660),
        ])
        self.assertEqual((row["worked_overtime_minutes"], row["total_cents"]), (30, 2086))
        self.assertEqual({e["first_block"] for e in row["evidence"] if e["role"] == "trigger_basis"}, {"P000432"})

    def test_retail_fails_closed_if_span_or_roster_review_is_incomplete(self):
        for changes, status in (
            (dict(newsagency=None), "missing_span_facts"),
            (dict(work_start_minute=1430), "invalid_facts"),
            (dict(roster_condition_intervals=None), "missing_roster_facts"),
            (dict(ordinary_minutes_worked_before=541, work_start_minute=1100), "inconsistent_prior_ordinary"),
            (dict(roster_condition_intervals=[dict(condition="unknown", start_minute=400, end_minute=410)]),
             "invalid_roster_facts"),
            (dict(roster_condition_intervals=[dict(condition="weekly_rest", start_minute=300, end_minute=400)]),
             "invalid_roster_facts"),
        ):
            with self.subTest(changes=changes):
                [row] = self.retail_clock(**changes)
                self.assertEqual((row["status"], row["total_cents"]), (status, None))
        with self.assertRaisesRegex(ValueError, "roster_condition_intervals"):
            self.retail_clock(roster_condition_intervals=[dict(condition="weekly_rest", start_minute=410)])

    def test_retail_refuses_out_of_scope_or_unverified_schedule(self):
        for changes, status in (
            (dict(scope_confirmed=0), "outside_pilot"),
            (dict(public_holiday=1), "outside_pilot"),
            (dict(roster_status="rostered_day_off"), "outside_pilot"),
            (dict(work_date="2026-12-02", pay_period_start="2026-12-01", pay_period_end="2026-12-07"),
             "no_supported_schedule"),
            (dict(ordinary_minutes_remaining=None), "missing_ordinary_hours"),
        ):
            with self.subTest(changes=changes):
                [row] = self.rows("MA000004", **changes)
                self.assertEqual((row["status"], row["total_cents"]), (status, None))

    def test_every_retail_seed_rate_and_evidence_matches_pinned_text(self):
        import sys
        sys.path.insert(0, str(PILOTS.parent))
        from award_labels import pinned_award
        from award_text import extract

        raw = pinned_award("MA000004", "665e7c6c-0fe8-f111-84e9-7c1e52623efc")
        if raw is None:
            self.skipTest("Run download_pinned.py to include this check")
        blocks = {b["id"]: b for b in extract(raw, "MA000004")}
        rate_rows = self.db.execute("""
            SELECT s.source_sha256, r.classification, b.band_no, b.percent, r.cents_per_hour,
                   er.first_block AS rate_block, eb.first_block AS band_block, er.anchor AS rate_anchor,
                   eb.anchor AS band_anchor
            FROM rate_schedule s JOIN classification_overtime_rate r USING (schedule_id)
            JOIN daily_overtime_band b USING (schedule_id, band_no)
            JOIN evidence er ON er.schedule_id=s.schedule_id AND er.evidence_id=r.evidence_id
            JOIN evidence eb ON eb.schedule_id=s.schedule_id AND eb.evidence_id=b.evidence_id
            WHERE s.award_code='MA000004'
        """).fetchall()
        self.assertEqual(len(rate_rows), 21)
        for r in rate_rows:
            cells = blocks[r["rate_block"]]["cells"]
            self.assertEqual(cells[0]["text"], r["classification"])
            self.assertEqual(Decimal(cells[r["band_no"]]["text"]) * 100, r["cents_per_hour"])
            self.assertEqual(blocks[r["band_block"]]["cells"][1]["text"], f'{r["percent"]}%')
            for anchor in (r["rate_anchor"], r["band_anchor"]):
                self.assertIn(f'name="{anchor[1:]}"'.encode(), raw)
        for evidence in self.db.execute(
            "SELECT e.* FROM evidence e JOIN rate_schedule s USING (schedule_id) WHERE s.award_code='MA000004'"
        ):
            self.assertIn(evidence["first_block"], blocks)
            self.assertIn(evidence["last_block"], blocks)
            self.assertIn(f'name="{evidence["anchor"][1:]}"'.encode(), raw)
        spans = self.db.execute("""
            SELECT a.day_kind, a.opens, a.closes, e.first_block
            FROM ordinary_span a JOIN evidence e USING (schedule_id, evidence_id)
        """).fetchall()
        for span in spans:
            expected = {"weekday": (420,1260,"7.00 am","9.00 pm"),
                        "saturday": (420,1080,"7.00 am","6.00 pm"),
                        "sunday": (540,1080,"9.00 am","6.00 pm")}[span["day_kind"]]
            self.assertEqual((span["opens"], span["closes"]), expected[:2])
            self.assertEqual(blocks[span["first_block"]]["cells"][1]["text"], " – ".join(expected[2:]))
        trigger = blocks["P000727"]["cells"]
        self.assertEqual(trigger[0]["text"], "Full-time employee")
        self.assertIn("in excess of the ordinary hours of work", trigger[1]["text"])


if __name__ == "__main__":
    unittest.main()
