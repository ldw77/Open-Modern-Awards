import json
import unittest

from run_v2 import HERE, calculate, v1


class FullIntervalProofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory = HERE.parent / "validation" / "retail-v1"
        cls.fixtures = json.loads((cls.directory / "scenarios.json").read_text(encoding="utf-8"))
        cls.r10 = next(case["input"] for case in cls.fixtures if case["id"] == "R10")
        cls.db = v1.database()
        cls.addClassCleanup(cls.db.close)

    def r10_rows(self, **changes):
        return calculate(self.db, self.r10 | changes)

    def test_frozen_r10_stays_unpriced_and_v2_prices_verified_span(self):
        [previous] = v1.calculate(self.db, self.r10)
        self.assertEqual((previous["status"], previous["total_cents"]), ("missing_roster_facts", None))
        [row] = self.r10_rows()
        self.assertEqual((row["status"], row["worked_overtime_minutes"], row["total_cents"]),
                         ("payable", 20, 1391))
        self.assertEqual(row["incomplete_eligibility_review"], "missing_roster_facts")
        trace = {(e["role"], e["first_block"], e["url"].split("#")[-1]) for e in row["evidence"]}
        self.assertEqual(trace, {
            ("trigger", "P000727", "Table_10"), ("trigger_basis", "P000372", "Table_2"),
            ("band", "P000738", "Table_11"), ("rate", "P001313", "Sched_b"),
        })

    def test_partial_span_and_span_extension_keep_total_withheld(self):
        for changes in ({"work_start_minute": 1250}, {"extended_trading": True}):
            with self.subTest(changes=changes):
                [row] = self.r10_rows(**changes)
                self.assertEqual((row["status"], row["total_cents"]), ("missing_roster_facts", None))
                self.assertNotIn("incomplete_eligibility_review", row)

    def test_other_verified_clock_trigger_can_cover_missing_span_facts(self):
        [row] = self.r10_rows(extended_trading=None, roster_condition_intervals=[
            dict(condition="one_off_change", start_minute=1270, end_minute=1290),
        ])
        self.assertEqual((row["total_cents"], row["incomplete_eligibility_review"]), (1391, "missing_span_facts"))
        self.assertEqual({e["first_block"] for e in row["evidence"] if e["role"] == "trigger_basis"}, {"P000452"})

    def test_adjacent_verified_ranges_cover_and_gap_withholds_total(self):
        for end, amount in ((1260, 1391), (1259, None)):
            with self.subTest(end=end):
                [row] = self.r10_rows(work_start_minute=1250, ordinary_minutes_worked_before=None,
                                      roster_condition_intervals=[
                                          dict(condition="one_off_change", start_minute=1250, end_minute=end),
                                      ])
                self.assertEqual(row["total_cents"], amount)

    def test_known_pricing_and_validity_requirements_are_preserved(self):
        for changes in (dict(prior_overtime_minutes=None), dict(public_holiday=True),
                        dict(work_start_minute=1430), dict(ordinary_minutes_worked_before=-1),
                        dict(roster_condition_intervals=[dict(condition="unknown", start_minute=1270, end_minute=1290)],
                             ordinary_minutes_remaining=None)):
            with self.subTest(changes=changes):
                [row] = self.r10_rows(**changes)
                self.assertIsNone(row["total_cents"])

    def test_verified_span_uses_normal_two_band_pricing(self):
        rows = self.r10_rows(prior_overtime_minutes=179, ordinary_minutes_remaining=None)
        self.assertEqual([(r["minutes"], r["percent"], r["line_cents"]) for r in rows],
                         [(1, 150, 70), (19, 200, 1761)])
        self.assertEqual({r["total_cents"] for r in rows}, {1831})

    def test_other_frozen_fixtures_and_three_award_controls_are_identical(self):
        controls = json.loads((self.directory / "controls.json").read_text(encoding="utf-8"))
        for case in self.fixtures + controls:
            if case["id"] != "R10":
                with self.subTest(case=case["id"]):
                    self.assertEqual(calculate(self.db, case["input"]), v1.calculate(self.db, case["input"]))


if __name__ == "__main__":
    unittest.main()
