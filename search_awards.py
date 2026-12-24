"""Search every labelled award at once. Edit the settings below, then run.

Run direct_ingest.py first. It builds the database that this script reads.
"""

from contextlib import closing
from pathlib import Path
import sqlite3


WORDS = "rostered day off"      # capitals do not matter
KIND = "rule"                   # rule, definition, table, note, example, heading, or None for all
AWARD = None                    # an award code such as "MA000004", or None for all
LIMIT = 20                      # most passages to print

DATABASE = Path(__file__).resolve().parent / "rulesets" / "direct" / "awards.sqlite"


def search(db, words, kind=None, award=None):
    return db.execute("""
        SELECT a.document, a.title, p.passage_id, p.clause, p.review, p.text
        FROM passage p JOIN award a USING (document)
        WHERE instr(lower(p.text), lower(?)) AND (? IS NULL OR p.kind = ?) AND (? IS NULL OR a.award_code = ?)
        ORDER BY a.document, p.position
    """, (words, kind, kind, award, award)).fetchall()


def main():
    if not DATABASE.is_file():
        raise SystemExit("No database found. Run direct_ingest.py first.")
    with closing(sqlite3.connect(DATABASE)) as db:
        found = search(db, WORDS, KIND, AWARD)
    for document, title, passage, clause, review, text in found[:LIMIT]:
        print(f"{title} ({document}), {clause or 'no clause'}, {passage}{' [check label]' if review else ''}\n    {text}\n")
    print(f"{len(found)} passages found in {len({row[0] for row in found})} documents, {min(len(found), LIMIT)} shown.")


if __name__ == "__main__":
    main()
