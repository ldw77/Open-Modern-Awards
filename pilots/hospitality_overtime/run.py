"""Run the scoped Hospitality overtime calculation in a fresh SQLite database."""
import argparse
import json
from pathlib import Path
import sqlite3
import sys

from build_hospitality import CLERKS, EDITION

HERE = Path(__file__).resolve().parent
SAMPLE = {
    "classification": "Level 1",
    "work_date": "2026-07-10",
    "pay_period_start": "2026-07-06",
    "pay_period_end": "2026-07-12",
    "covered_adult_full_time": 1,
    "scope_confirmed": 1,
    "public_holiday": 0,
    "roster_status": "ordinary",
    "ordinary_minutes_remaining": 30,
    "interval_paid_minutes": 180,
    "prior_overtime_minutes": 0,
    "required_day_off": None,
    "normal_roster_started_previous_day": None,
    "continuous_from_previous_day": None,
    "all_purpose_allowance_cents_per_hour": 0,
}


def database():
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    for path in (CLERKS / "schema.sql", HERE / "extensions.sql", HERE / "hospitality_seed.sql"):
        db.executescript(path.read_text(encoding="utf-8"))
    return db


def calculate(db, facts):
    params = {field: facts.get(field) for field in SAMPLE} | {"edition": EDITION}
    return [dict(row) for row in db.execute((HERE / "calculate.sql").read_text(encoding="utf-8"), params)]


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
