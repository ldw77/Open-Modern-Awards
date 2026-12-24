"""Checks on the published label files and the comparison figures."""

import json
import unittest

import compare_labels


class CompareLabelTests(unittest.TestCase):
    def test_agreement_counts(self):
        rows = [(["P1", "rule", "1.1"], ["P1", "rule", "1.1"], ["P1", "rule", "1.1"]),
                (["P2", "note", "Part 1"], ["P2", "rule", "Schedule A"], ["P2", "rule", "Schedule A"]),
                (["P3", "rule", None], ["P3", "rule", None], ["P3", "note", None])]
        self.assertEqual([round(value, 3) for value in compare_labels.agreement(rows).values()],
                         [0.667, 0.333, 0.667, 0.5, 1.0, 0.5])

    def test_published_files_cover_the_same_passages_and_hold_no_text(self):
        awards = compare_labels.load()
        self.assertEqual(len(awards), 10)
        self.assertEqual(sum(map(len, awards.values())), 17456)
        for path in (compare_labels.LABELS / "ai").rglob("*.json"):
            document = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(document["columns"], ["id", "kind", "clause", "review"])
            self.assertTrue(all(len(row) == 4 for row in document["passages"]))


if __name__ == "__main__":
    unittest.main()
