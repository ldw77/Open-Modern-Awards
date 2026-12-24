"""Run a scoped Fast Food overtime scenario against the shared SQLite schema."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from build_fast_food import CLERKS, EDITION

HERE = Path(__file__).resolve().parent
SAMPLE = {
    "classification": "Fast food employee level 1",
    "work_date": "2026-07-10",
    "pay_period_start": "2026-07-06",
    "pay_period_end": "2026-07-12",
    "covered_adult_full_time": 1,
    "scope_confirmed": 1,
    "public_holiday": 0,
    "work_start_minute": 1020,
    "interval_paid_minutes": 150,
    "paid_work_minutes_before": 450,
    "prior_overtime_minutes": 0,
    "roster_start_minute": 540,
    "roster_finish_minute": 1020,
    "adjacent_to_ordinary": None,
}


def database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for script in (CLERKS / "schema.sql", HERE / "extensions.sql", HERE / "fast_food_seed.sql"):
        db.executescript(script.read_text(encoding="utf-8"))
    return db


def calculate(db, facts):
    params = {k: facts.get(k) for k in SAMPLE} | {"edition": EDITION}
    query = (HERE / "calculate.sql").read_text(encoding="utf-8")
    return [dict(row) for row in db.execute(query, params)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, help="Read a scenario from JSON")
    args = parser.parse_args()
    facts = json.loads(args.input.read_text(encoding="utf-8")) if args.input else SAMPLE
    db = database()
    try:
        json.dump(calculate(db, facts), sys.stdout, indent=2)
        print()
    finally:
        db.close()


if __name__ == "__main__":
    main()
