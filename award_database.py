"""Save labelled awards in one SQLite file for searching. Called by direct_ingest.py.

The file holds award text, so it stays on your computer and out of the repository.
"""

import os
from pathlib import Path
import sqlite3
import tempfile


SCHEMA = """
CREATE TABLE award (
    document TEXT PRIMARY KEY,      -- name of the page it came from, without .html
    award_code TEXT NOT NULL,
    title TEXT NOT NULL,
    edition TEXT,                   -- Fair Work Library edition ID
    url TEXT,
    source_sha256 TEXT NOT NULL,
    method TEXT NOT NULL
);
CREATE TABLE passage (
    document TEXT NOT NULL REFERENCES award,
    passage_id TEXT NOT NULL,       -- matches the anchors in rulebook.md and the files in labels/
    position INTEGER NOT NULL,      -- order in the award
    kind TEXT NOT NULL,
    clause TEXT,
    review TEXT,                    -- why a person should check the label, if known
    text TEXT NOT NULL,             -- a table row's cells are joined with ' | '
    table_no INTEGER,
    source_line INTEGER NOT NULL,
    PRIMARY KEY (document, passage_id)
);
CREATE TABLE cell (
    document TEXT NOT NULL,
    passage_id TEXT NOT NULL,
    cell_no INTEGER NOT NULL,
    text TEXT NOT NULL,
    colspan INTEGER NOT NULL,
    rowspan INTEGER NOT NULL,
    PRIMARY KEY (document, passage_id, cell_no),
    FOREIGN KEY (document, passage_id) REFERENCES passage
);
CREATE INDEX passage_kind ON passage (kind);
"""


def fill(db, documents):
    """Load each edition once, even if it is saved both as a current and a pinned page."""
    editions = set()
    for name, edition, document in documents:
        code = document["award"]
        if edition and (code, edition) in editions:
            continue
        editions.add((code, edition))
        url = f"https://library.fairwork.gov.au/award/?krn={code}&awardid={edition}" if edition else None
        db.execute("INSERT INTO award VALUES (?, ?, ?, ?, ?, ?, ?)",
                   (name, code, document["title"], edition, url, document["source_sha256"], document["model"]))
        for position, block in enumerate(document["blocks"], 1):
            cells = block.get("cells", ())
            text = " | ".join(cell["text"] for cell in cells) if cells else block["text"]
            db.execute("INSERT INTO passage VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                       (name, block["id"], position, block["kind"], block["clause"], block["review"],
                        text, block.get("table"), block["line"]))
            db.executemany("INSERT INTO cell VALUES (?, ?, ?, ?, ?, ?)",
                           [(name, block["id"], number, cell["text"], cell.get("colspan", 1), cell.get("rowspan", 1))
                            for number, cell in enumerate(cells, 1)])


def save(path, documents):
    """Build a new file and swap it in, so a failed run leaves the previous one alone."""
    handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(handle)
    try:
        db = sqlite3.connect(temporary)
        try:
            db.executescript(SCHEMA)
            with db:
                fill(db, documents)
        finally:
            db.close()
        try:
            os.replace(temporary, path)
        except PermissionError:
            raise SystemExit(f"Could not replace {path.name}. Close any program that has it open, then run again.")
    finally:
        Path(temporary).unlink(missing_ok=True)
