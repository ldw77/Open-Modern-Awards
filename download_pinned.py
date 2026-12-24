"""Download the exact award editions that the labels and pay tests use.

Pages come from the Fair Work Library and are checked against the published
passage hashes. Nothing is saved unless it matches. Run from any directory.
"""

import time

from award_labels import PINNED, differences, manifests, pinned_award
from download_awards import fetch


PAUSE = 1  # seconds between requests


def main():
    PINNED.mkdir(parents=True, exist_ok=True)
    failed = 0
    for (code, edition), manifest in manifests().items():
        try:
            if pinned_award(code, edition):
                print(f"{code} {edition} already here")
                continue
        except ValueError:
            pass  # A damaged copy is fetched again.
        try:
            raw = fetch(manifest["url"])
            result = differences(raw, manifest)
        except (OSError, ValueError) as exc:
            failed += 1
            print(f"{code} {edition} failed: {exc}")
            continue
        if result:
            failed += 1
            detail = result if isinstance(result, str) else f"{len(result)} passages differ, first {result[0]}"
            print(f"{code} {edition} not saved: {detail}")
            continue
        (PINNED / f"{code}-{edition}.html").write_bytes(raw)
        print(f"{code} {edition} saved")
        time.sleep(PAUSE)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
