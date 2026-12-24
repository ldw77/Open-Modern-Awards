"""Run a long WITH query one step at a time.

SQLite 3.55 rejects the pay query with "too many CTEs", because its steps reuse
one another many times. This connection saves each step marked MATERIALIZED as a
temporary table and then runs the next. The SQL text and its results stay the same.
"""
import re
import sqlite3

STEP = re.compile(r"^(\w+) AS (MATERIALIZED )?\($", re.M)


class Rows:
    """The few cursor methods the evaluators use, over rows already fetched."""

    def __init__(self, rows):
        self._rows = iter(rows)

    def __iter__(self):
        return self._rows

    def fetchone(self):
        return next(self._rows, None)

    def fetchall(self):
        return list(self._rows)


def split(sql):
    """Return the steps as (name, stored, body) and the closing SELECT, or None if not staged."""
    start = re.match(r"(?:\s*--[^\n]*\n)*\s*WITH\s*\n", sql)
    if not start:
        return None
    steps, position = [], start.end()
    while match := STEP.match(sql, position):
        end = sql.index("\n)", match.end())
        steps.append((match[1], bool(match[2]), sql[match.end():end]))
        position = end + 2
        if sql[position:position + 1] != ",":
            break
        position += 1
        position = re.compile(r"(?:\s*--[^\n]*\n)*\s*").match(sql, position).end()
    final = sql[position:].strip().rstrip(";")
    if not any(stored for _, stored, _ in steps) or not re.match(r"SELECT\b", final):
        return None
    return steps, final


class StagedConnection(sqlite3.Connection):
    def execute(self, sql, params=()):
        parts = split(sql)
        if parts is None:
            return super().execute(sql, params)
        steps, final = parts
        inline, saved = [], []

        def prefix():
            return "WITH " + ",\n".join(f"{name} AS (\n{body}\n)" for name, body in inline) + "\n" if inline else ""

        try:
            for name, stored, body in steps:
                if stored:
                    super().execute(f"CREATE TEMP TABLE {name} AS\n{prefix()}SELECT * FROM (\n{body}\n)", params)
                    saved.append(name)
                else:
                    inline.append((name, body))
            return Rows(super().execute(prefix() + final, params).fetchall())
        finally:
            for name in reversed(saved):
                super().execute(f"DROP TABLE temp.{name}")
