"""Publish text-free labels for the pinned editions. For maintainers.

Reads each edition listed in EDITIONS and writes labels/<code>-<edition>.json.
"""

import json

from award_labels import LABELS, candidates, edition_id, passage_hash
from award_text import extract
from direct_ingest import METHOD, classify
from ingest import digest, validate


EDITIONS = (
    ("MA000002", "1b5dde5d-2150-f011-877b-002248117118"),
    ("MA000002", "834457e0-20ce-f111-a05a-00224898604d"),
    ("MA000003", "f670745a-0fe8-f111-84e9-7c1e52623efc"),
    ("MA000004", "665e7c6c-0fe8-f111-84e9-7c1e52623efc"),
    ("MA000009", "9267c0dd-21ef-f111-84e7-000d3a6ac987"),
    ("MA000018", "8d3723f7-27a2-f111-b8db-70a8a553e4d8"),
    ("MA000022", "4fa7cf23-907a-f111-ab0e-00224895e430"),
    ("MA000034", "78e0af2e-5e8b-f111-ab0f-7c1e5262fbfe"),
    ("MA000081", "13537044-6278-f111-ab0f-000d3acbf711"),
    ("MA000100", "0446318b-0fe8-f111-84e9-7c1e52623efc"),
    ("MA000119", "ecee06cb-6278-f111-ab0f-000d3acbf711"),
)
COLUMNS = ["id", "kind", "clause", "review", "sha256"]


def find(code, edition):
    for path in candidates(code, edition):
        if path.is_file() and edition_id(raw := path.read_bytes()) == edition:
            return raw
    raise SystemExit(f"Edition {edition} of {code} is not in awards/. Run download_pinned.py first.")


def main():
    LABELS.mkdir(exist_ok=True)
    for code, edition in EDITIONS:
        raw = find(code, edition)
        blocks = extract(raw, code)
        labels = classify(blocks)
        validate(labels, blocks)
        head = {
            "award": code,
            "title": next(block["text"] for block in blocks if block.get("style") == "h1"),
            "edition": edition,
            "url": f"https://library.fairwork.gov.au/award/?krn={code}&awardid={edition}",
            "source_sha256": digest(raw), "method": METHOD, "columns": COLUMNS,
        }
        rows = [[*label, passage_hash(block)] for label, block in zip(labels, blocks)]
        # One passage per line keeps later changes readable in a diff.
        text = json.dumps(head, ensure_ascii=False, indent=2)[:-2] + ',\n  "passages": [\n    '
        text += ",\n    ".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n  ]\n}\n"
        (LABELS / f"{code}-{edition}.json").write_text(text, encoding="utf-8", newline="\n")
        print(f"{code} {edition} {len(rows)} passages")


if __name__ == "__main__":
    main()
