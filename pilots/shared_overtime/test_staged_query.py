"""The staged connection must return what SQLite returns for the whole query."""
import sqlite3
import unittest

from staged_query import StagedConnection, split

SQL = """-- A comment before the query.
WITH
facts AS (
    SELECT :a AS a, :b AS b
),
-- A comment between steps.
doubled AS MATERIALIZED (
    SELECT a*2 AS value, b FROM facts
),
rows AS (
    SELECT value FROM doubled UNION ALL SELECT a FROM facts
),
kept AS MATERIALIZED (
    SELECT value FROM rows WHERE value IS NOT NULL
)
SELECT value, typeof(value) AS kind FROM kept ORDER BY value;
"""


class StagedQueryTests(unittest.TestCase):
    def setUp(self):
        self.staged = sqlite3.connect(":memory:", factory=StagedConnection)
        self.whole = sqlite3.connect(":memory:")
        self.addCleanup(self.staged.close)
        self.addCleanup(self.whole.close)

    def test_same_rows_as_the_whole_query(self):
        for params in (dict(a=3, b="x"), dict(a=None, b=None), dict(a=1.5, b=2)):
            with self.subTest(params=params):
                self.assertEqual(self.staged.execute(SQL, params).fetchall(),
                                 self.whole.execute(SQL, params).fetchall())

    def test_temporary_tables_are_removed(self):
        self.staged.execute(SQL, dict(a=1, b=2)).fetchone()
        with self.assertRaises(sqlite3.OperationalError):
            self.staged.execute(SQL.replace("typeof(value)", "missing_column"), dict(a=1, b=2))
        self.assertEqual(self.staged.execute("SELECT count(*) FROM sqlite_temp_master").fetchone()[0], 0)

    def test_other_statements_pass_through(self):
        self.assertIsNone(split("SELECT 1"))
        self.assertIsNone(split("WITH\na AS (\n    SELECT 1\n)\nSELECT * FROM a"))
        self.assertEqual(self.staged.execute("SELECT ?", (4,)).fetchone(), (4,))


if __name__ == "__main__":
    unittest.main()
