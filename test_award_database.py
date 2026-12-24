"""Offline tests for the search database, using an invented award."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import award_database
from search_awards import search


def document(title="Example Award"):
    return {"award": "MA999999", "title": title, "source_sha256": "0" * 64, "model": "test", "blocks": [
        {"id": "P000001", "line": 3, "text": "7.1 Invented Overtime rule", "kind": "rule", "clause": "7.1", "review": None},
        {"id": "P000002", "line": 5, "table": 1, "kind": "table", "clause": "7.1", "review": "Check",
         "cells": [{"tag": "td", "text": "Overtime", "colspan": 2}, {"tag": "td", "text": "150%"}]}]}


class AwardDatabaseTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "awards.sqlite"

    def rows(self, sql):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute(sql).fetchall()

    def test_passages_cells_and_search(self):
        award_database.save(self.path, [("MA999999", "e1", document())])
        self.assertEqual(self.rows("PRAGMA foreign_key_check"), [])
        self.assertEqual(self.rows("SELECT text, table_no FROM passage ORDER BY position"),
                         [("7.1 Invented Overtime rule", None), ("Overtime | 150%", 1)])
        self.assertEqual(self.rows("SELECT cell_no, text, colspan, rowspan FROM cell"),
                         [(1, "Overtime", 2, 1), (2, "150%", 1, 1)])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(len(search(db, "OVERTIME")), 2)
            self.assertEqual([row[2] for row in search(db, "overtime", kind="rule")], ["P000001"])
            self.assertEqual(search(db, "overtime", award="MA000001"), [])

    def test_same_edition_is_stored_once(self):
        award_database.save(self.path, [("MA999999", "e1", document()), ("MA999999-e1", "e1", document()),
                                        ("MA999999-e2", "e2", document())])
        self.assertEqual(self.rows("SELECT document FROM award ORDER BY 1"), [("MA999999",), ("MA999999-e2",)])

    def test_failed_run_keeps_the_previous_file(self):
        award_database.save(self.path, [("MA999999", "e1", document("First"))])
        broken = document("Second")
        del broken["blocks"][1]["kind"]
        with self.assertRaises(KeyError):
            award_database.save(self.path, [("MA999999", "e1", broken)])
        with patch("os.replace", side_effect=PermissionError), self.assertRaises(SystemExit):
            award_database.save(self.path, [("MA999999", "e1", document("Third"))])
        self.assertEqual(self.rows("SELECT title FROM award"), [("First",)])
        self.assertEqual([path.name for path in self.path.parent.iterdir()], ["awards.sqlite"])


if __name__ == "__main__":
    unittest.main()
