"""Calculate one reviewed Clerks overtime scenario in standard-library SQLite."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
SAMPLE = {
    "classification": "Level 1—Year 1",
    "work_date": "2026-07-10",
    "pay_period_start": "2026-07-06",
    "pay_period_end": "2026-07-12",
    "covered_adult_full_time_non_shift": 1,
    "scope_confirmed": 1,
    "employer_directed": 1,
    "public_holiday": 0,
    "paid_work_minutes_before": 600,
    "interval_paid_minutes": 150,
    "weekly_overtime_total_minutes": 150,
}


def database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for name in ("schema.sql", "clerks_seed.sql"):
        db.executescript((HERE / name).read_text(encoding="utf-8"))
    return db


def calculate(db, facts):
    params = {field: facts.get(field) for field in SAMPLE}
    query = (HERE / "calculate.sql").read_text(encoding="utf-8")
    return [dict(row) for row in db.execute(query, params)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Read a test scenario from JSON")
    args = parser.parse_args()
    facts = json.loads(args.input.read_text(encoding="utf-8")) if args.input else SAMPLE
    db = database()
    try:
        rows = calculate(db, facts)
    finally:
        db.close()
    json.dump(rows, sys.stdout, ensure_ascii=True, indent=2)
    print()


if __name__ == "__main__":
    main()
