"""Offline fixtures only. No network, model or real source documents."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import direct_ingest
from award_text import extract


def page(*parts):
    body = "\n".join(f'<p class="{style}">{text}</p>' if style else text for style, text in parts)
    return ('<div id="mainContent"><div><h3>MA999999</h3><h1 class="title">Example Award</h1></div>\n'
            f'<p class="TOC2">1. Sample</p>\n{body}\n</div>').encode()


def labels(*parts):
    blocks = extract(page(*parts), "MA999999")
    rows = direct_ingest.classify(blocks)
    direct_ingest.validate(rows, blocks)
    return [tuple(row[1:]) for row in rows][3:]


class TestDirectIngest(unittest.TestCase):
    def test_nested_locators(self):
        rows = labels(("Partheading", "Part 2—Hours"), ("Level1", "7. Hours"), ("Level2", "7.1 An employer must:"),
                      ("Level3", "(a) keep a roster; and"), ("Level4", "(i) publish it;"), ("Level5", "(A) weekly."),
                      ("Block2", "This applies to clause 7.1(a)."), ("Level3", "(b) keep records."),
                      ("Level2", "7.2 Breaks are paid."))
        self.assertEqual([row[1] for row in rows], ["Part 2", "7", "7.1", "7.1(a)", "7.1(a)(i)", "7.1(a)(i)(A)",
                                                    "7.1(a)", "7.1(b)", "7.2"])
        self.assertEqual([row[0] for row in rows], ["heading", "heading"] + ["rule"] * 7)

    def test_definitions_end_with_their_clause(self):
        rows = labels(("Level1", "2. Definitions"), ("Block1", "widget means a sample item."), ("Bullet1", "a red item;"),
                      ("Level1", "3. Coverage"), ("Level2", "3.1 This award covers samples."))
        self.assertEqual([row[0] for row in rows], ["heading", "definition", "definition", "heading", "rule"])

    def test_means_as_a_noun_is_not_a_definition(self):
        rows = labels(("Level1", "4. Travel"), ("Level2", "4.1 A regular means of transport must be available."))
        self.assertEqual(rows[1], ("rule", "4.1", None))

    def test_definition_outside_its_clause_is_flagged(self):
        rows = labels(("Level1", "5. Change"), ("Level2", "5.1 In clause 5, effects means any of the following:"),
                      ("Level3", "(a) a changed roster."), ("Level2", "5.2 The employer must consult."))
        self.assertEqual([row[0] for row in rows], ["heading", "definition", "definition", "rule"])
        self.assertIn("outside", rows[1][2])

    def test_only_a_classification_schedule_is_all_definitions(self):
        rows = labels(("Partheading", "Part 2—Employment Types and Classifications"), ("Level1", "8. Types"),
                      ("Level2", "8.1 Employees are full-time."), ("Subdocument", "Schedule A—Classification Structure"),
                      ("SubLevel1Bold", "A.1 Level 1"), ("SubLevel2", "A.1.1 Sorts samples."))
        self.assertEqual(rows[2][0], "rule")
        self.assertEqual(rows[-1][:2], ("definition", "A.1.1"))

    def test_notes_examples_tables_and_footnotes(self):
        rows = labels(("Level1", "9. Rates"), ("Block1", "NOTE: See the schedule."), ("Level5", "(a) First point."),
                      ("Level2", "9.1 Pay these rates."), ("Block1", "Table 1—Rates"),
                      (None, "<table><tr><td>Level 1</td><td>10</td></tr></table>"),
                      ("p", "1 Rounded to the cent."), ("Block1", "EXAMPLE: Sam works one hour."))
        self.assertEqual([row[0] for row in rows], ["heading", "note", "note", "rule", "heading", "table", "note", "example"])
        self.assertEqual(rows[5][1], "9.1")

    def test_history_uses_the_printed_clause(self):
        rows = labels(("Level1", "9. Rates"), ("History", "[9.4(b) varied by PR123456 ppc 01Jul26]"))
        self.assertEqual(rows[1], ("history", "9.4(b)", None))

    def test_uncertain_passages_are_flagged(self):
        rows = labels(("Subdocument", "Schedule B—Agreement to Swap Shifts"), ("p", "Name: __________"),
                      ("p", "The parties agree."), ("Level1", "Untitled part"), ("p", "Loose wording."),
                      ("Level1", "9. Rates"), ("Level2", "9.1 Pay weekly."))
        self.assertTrue(all(row[2] for row in rows[1:5]))
        self.assertEqual([row[2] for row in rows[5:]], [None, None])
        self.assertEqual(rows[1][0], "other")

    def test_doubled_number_uses_the_current_clause(self):
        rows = labels(("Level1", "37A. Delegates"), ("Level2Bold", "37.11 37A.9 Exercise of rights"), ("Level3", "(a) Give notice."))
        self.assertEqual(rows[2][1], "37A.9(a)")

    def test_page_without_clause_styles_is_refused(self):
        with self.assertRaisesRegex(ValueError, "clause styles"):
            labels(*[("p", f"{number}. Plain paragraph.") for number in range(1, 9)])

    def test_missing_contents_list_does_not_hide_clauses(self):
        raw = page(("Level1", "1. Title"), ("Level2", "1.1 Sample.")).replace(b'<p class="TOC2">1. Sample</p>', b"")
        rows = direct_ingest.classify(extract(raw, "MA999999"))
        self.assertEqual([row[1] for row in rows[-2:]], ["heading", "rule"])

    def test_run_repeats_and_reports_bad_documents(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "awards").mkdir()
            for name in direct_ingest.INPUTS:
                (root / name).write_text("Synthetic source", encoding="utf-8")
            source = page(("Level1", "1. Title"), ("Level2", "1.1 This is a <b>sample</b>."))
            (root / "awards/MA999999.html").write_bytes(source)
            with patch.object(direct_ingest, "ROOT", root), contextlib.redirect_stdout(io.StringIO()) as printed:
                direct_ingest.main()
                output = root / "rulesets/direct/MA999999"
                first = {path.name: path.read_bytes() for path in output.iterdir()}
                direct_ingest.main()
                self.assertEqual(first, {path.name: path.read_bytes() for path in output.iterdir()})
                (root / "awards/MA999998.html").write_bytes(b"<p>Not an award</p>")
                with self.assertRaisesRegex(SystemExit, "MA999998"):
                    direct_ingest.main()
            self.assertEqual(set(first), {"ruleset.json", "rulebook.md"})
            document = json.loads(first["ruleset.json"])
            self.assertEqual(document["source_sha256"], direct_ingest.digest(source))
            self.assertEqual(document["blocks"][-1]["text"], "1.1 This is a sample.")
            self.assertIn(b"../../../awards/MA999999.html", first["rulebook.md"])
            self.assertIn("1 of 2 awards", printed.getvalue())
            self.assertEqual((root / "awards/MA999999.html").read_bytes(), source)


if __name__ == "__main__":
    unittest.main()
