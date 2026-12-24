"""Check award pages against the published passage hashes. Run from any directory.

The award site changes hidden session data on every request, so two copies of the
same edition rarely match byte for byte. These checks compare the edition ID and
each passage of text instead. The label files hold hashes and never award text.
"""

from hashlib import sha256
import json
from pathlib import Path
import re

from award_text import extract


ROOT = Path(__file__).resolve().parent
LABELS = ROOT / "labels"
PINNED = ROOT / "awards" / "pinned"
ARTICLE = re.compile(r"""var articleID\s*=\s*["']([\da-f-]{36})["']""", re.I)


def edition_id(raw):
    match = ARTICLE.search(raw.decode("utf-8-sig"))
    return match[1].lower() if match else None


def passage_hash(block):
    """Hash the words of one passage. Table rows are hashed cell by cell, in order."""
    words = [cell["text"] for cell in block["cells"]] if "cells" in block else block["text"]
    return sha256(json.dumps(words, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def manifests():
    """Return every published label file, keyed by award code and edition."""
    found = {}
    for path in sorted(LABELS.glob("*.json")):
        manifest = json.loads(path.read_text(encoding="utf-8"))
        found[manifest["award"], manifest["edition"]] = manifest
    return found


def differences(raw, manifest):
    """Return the IDs of passages that differ, or a reason the page cannot be compared."""
    if edition_id(raw) != manifest["edition"]:
        return "a different edition"
    blocks = extract(raw, manifest["award"])
    published = manifest["passages"]
    if len(blocks) != len(published):
        return f"{len(blocks)} passages, expected {len(published)}"
    return [block["id"] for block, row in zip(blocks, published)
            if [block["id"], passage_hash(block)] != [row[0], row[4]]]


def candidates(code, edition):
    return PINNED / f"{code}-{edition}.html", ROOT / "awards" / f"{code}.html"


def pinned_award(code, edition):
    """Return the bytes of a verified edition, or None when it has not been downloaded."""
    manifest = manifests()[code, edition]
    problems = []
    for path in candidates(code, edition):
        if path.is_file():
            raw = path.read_bytes()
            result = differences(raw, manifest)
            if not result:
                return raw
            if result != "a different edition":
                problems.append(f"{path.name}: {result if isinstance(result, str) else 'changed passages ' + ', '.join(result[:5])}")
    if problems:
        raise ValueError(f"{code} does not match its published hashes. " + "; ".join(problems))
    return None


def main():
    failed = missing = 0
    for (code, edition), manifest in manifests().items():
        label = f"{code} {manifest['title']}"
        try:
            raw = pinned_award(code, edition)
        except ValueError as exc:
            failed += 1
            print(f"DIFFERS  {label}\n         {exc}")
            continue
        missing += raw is None
        print(f"{'MISSING ' if raw is None else 'MATCHES '} {label}, edition {edition}")
    if missing:
        print(f"{missing} not downloaded. Run download_pinned.py to fetch them.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
