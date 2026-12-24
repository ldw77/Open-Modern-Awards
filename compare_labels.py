"""Compare the direct labels with two AI models' labels. Reproduces the README table.

Uses only the published label files, so it needs no award text and no network.
"""

import json
from pathlib import Path
import re


LABELS = Path(__file__).resolve().parent / "labels"
MODELS = ("hy4-flash", "muse-ember-1.1")
TUNED = ("MA000002", "MA000003", "MA000004", "MA000009", "MA000018")  # used to tune the direct rules
NUMBERED = re.compile(r"\d|[A-Z]\.\d")  # such as 21.4(a) or B.1.2, but not "Schedule B"


def load():
    """Return {award: [(direct, first model, second model), ...]}, each as [id, kind, clause, review, ...]."""
    awards = {}
    for path in sorted((LABELS / "ai" / MODELS[0]).glob("*.json")):
        files = (LABELS / path.name, *(LABELS / "ai" / model / path.name for model in MODELS))
        documents = [json.loads(file.read_text(encoding="utf-8")) for file in files]
        rows = list(zip(*(document["passages"] for document in documents), strict=True))
        if len({document["source_sha256"] for document in documents}) != 1 or any(
                len({label[0] for label in row}) != 1 for row in rows):
            raise ValueError(f"{path.name}: the label files describe different pages")
        awards[documents[0]["award"]] = rows
    return awards


def share(matches):
    matches = list(matches)
    return sum(matches) / len(matches)


def agreement(rows):
    same_type = [row for row in rows if row[1][1] == row[2][1]]
    same_clause = [row for row in rows if row[1][2] and row[1][2] == row[2][2]]
    numbered = [row for row in same_clause if NUMBERED.match(row[1][2])]
    return {
        f"Type, against {MODELS[0]}": share(row[0][1] == row[1][1] for row in rows),
        f"Type, against {MODELS[1]}": share(row[0][1] == row[2][1] for row in rows),
        "Type, one model against the other": share(row[1][1] == row[2][1] for row in rows),
        "Type, where both models agree": share(row[0][1] == row[1][1] for row in same_type),
        "Numbered clause, where both models agree": share(row[0][2] == row[1][2] for row in numbered),
        "Any clause label, where both models agree": share(row[0][2] == row[1][2] for row in same_clause),
    }


def main():
    awards = load()
    groups = {"tuned": [row for code in awards if code in TUNED for row in awards[code]],
              "held back": [row for code in awards if code not in TUNED for row in awards[code]]}
    results = {name: agreement(rows) for name, rows in groups.items()}
    print(f"{'':44}{'tuned':>10}{'held back':>12}")
    print(f"{'Passages':44}{len(groups['tuned']):>10,}{len(groups['held back']):>12,}")
    for measure in results["tuned"]:
        print(f"{measure:44}{results['tuned'][measure]:>10.1%}{results['held back'][measure]:>12.1%}")


if __name__ == "__main__":
    main()
