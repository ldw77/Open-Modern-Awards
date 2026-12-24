"""Offline tests for passage hashes and pinned downloads, using invented pages."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import award_labels
import download_pinned
from award_text import extract


EDITION = "00000000-0000-4000-8000-000000000001"
PAGE = f"""<script>var articleID = '{EDITION}'; var session = 'one';</script>
<div id="mainContent"><h3>MA999999</h3><h1>Example Award</h1>
<p>1. An invented rule.</p>
<table><tr><td>Level 1</td><td>10.00</td></tr></table></div>"""


class AwardLabelTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pinned = self.root / "awards" / "pinned"
        self.pinned.mkdir(parents=True)
        blocks = extract(PAGE.encode(), "MA999999")
        self.manifest = {"award": "MA999999", "title": "Example Award", "edition": EDITION,
                         "url": "https://example.invalid/award",
                         "passages": [[b["id"], "other", None, None, award_labels.passage_hash(b)] for b in blocks]}
        (self.root / "labels").mkdir()
        (self.root / "labels" / "example.json").write_text(json.dumps(self.manifest), encoding="utf-8")
        for target, name, value in ((award_labels, "ROOT", self.root), (award_labels, "LABELS", self.root / "labels"),
                                    (award_labels, "PINNED", self.pinned), (download_pinned, "PINNED", self.pinned),
                                    (download_pinned, "PAUSE", 0)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def download(self, page):
        with patch.object(download_pinned, "fetch", return_value=page.encode()) as fetch, \
                contextlib.redirect_stdout(io.StringIO()) as output:
            code = download_pinned.main()
        return code, fetch.call_count, output.getvalue()

    def test_hidden_session_changes_still_match(self):
        self.assertEqual(award_labels.differences(PAGE.replace("'one'", "'two'").encode(), self.manifest), [])

    def test_changed_words_and_other_editions_are_reported(self):
        self.assertEqual(award_labels.differences(PAGE.replace("10.00", "11.00").encode(), self.manifest), ["P000004"])
        other = PAGE.replace(EDITION, EDITION[:-1] + "2").encode()
        self.assertEqual(award_labels.differences(other, self.manifest), "a different edition")

    def test_missing_and_altered_files(self):
        self.assertIsNone(award_labels.pinned_award("MA999999", EDITION))
        path = self.pinned / f"MA999999-{EDITION}.html"
        path.write_text(PAGE.replace("invented", "altered"), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "P000003"):
            award_labels.pinned_award("MA999999", EDITION)
        path.write_text(PAGE, encoding="utf-8")
        self.assertIsNotNone(award_labels.pinned_award("MA999999", EDITION))

    def test_download_saves_only_matching_pages(self):
        code, _, output = self.download(PAGE.replace("10.00", "11.00"))
        self.assertEqual(code, 1)
        self.assertIn("not saved", output)
        self.assertEqual(list(self.pinned.iterdir()), [])
        self.assertEqual(self.download(PAGE)[:2], (0, 1))
        self.assertEqual(self.download(PAGE)[:2], (0, 0))


if __name__ == "__main__":
    unittest.main()
