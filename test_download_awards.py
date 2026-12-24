"""Offline tests for award discovery and publication."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import download_awards as awards


INDEX = b"""<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
<url><loc>https://awards.fairwork.gov.au/MA000037.html</loc></url>
<url><loc>https://awards.fairwork.gov.au/MA900001.html</loc></url>
<url><loc>https://awards.fairwork.gov.au/MA900002.html</loc></url>
<url><loc>https://awards.fairwork.gov.au/MA900002.html?old=1</loc></url>
</urlset>"""


class DownloadTests(unittest.TestCase):
    @patch.dict(os.environ, FWC_API_KEY="")
    def test_all_current_codes(self):
        with patch.object(awards, "fetch", return_value=INDEX):
            self.assertEqual(awards.catalogue(), {"MA900001", "MA900002"})

    @patch.dict(os.environ, FWC_API_KEY="fixture")
    def test_all_pages_and_operative_dates(self):
        page = {"data": [{"code": "MA900001", "award_operative_to": "2020-01-01"}],
                "links": {"next": {"href": "?page=2"}}}
        final = [{"attributes": {"code": "MA900003"}},
                 {"code": "MA900004", "award_operative_from": "2999-01-01"}]
        with patch.object(awards, "fetch", side_effect=[INDEX, json.dumps(page), json.dumps(final)]):
            self.assertEqual(awards.catalogue(), {"MA900002", "MA900003"})

    def test_offline_redirect_is_reported(self):
        with patch.object(awards, "urlopen") as opened:
            opened.return_value.__enter__.return_value.geturl.return_value = "https://www.fairwork.gov.au/offline"
            with self.assertRaisesRegex(SystemExit, "may be offline"):
                awards.fetch(awards.SITE + "/sitemap.xml")
            self.assertEqual(opened.call_count, 1)
            opened.return_value.__enter__.return_value.read.return_value = b"document"
            self.assertEqual(awards.fetch("https://example.org/document"), b"document")

    def test_missing_page_prevents_publication(self):
        with TemporaryDirectory() as temp, patch.object(awards, "DESTINATION", Path(temp)):
            first = Path(temp) / "MA900001.html"
            first.write_bytes(b"pinned")
            valid = b'<title>MA900001</title><div id="mainContent">MA900001</div></html>'
            missing = b'<title>MA900002</title><div id="mainContent">Page not found</div></html>'
            with (patch.dict(os.environ, FWC_API_KEY=""),
                  patch.object(awards, "fetch", side_effect=[INDEX, valid, missing]),
                  self.assertRaises(ValueError)):
                awards.main()
            self.assertEqual(first.read_bytes(), b"pinned")

    def test_snapshot_retention(self):
        with TemporaryDirectory() as temp, patch.object(awards, "DESTINATION", Path(temp)):
            target = Path(temp) / "MA900001.html"
            stage = Path(temp) / "stage"
            stage.mkdir()
            source = stage / target.name
            original = b"var articleID = '11111111-1111-1111-1111-111111111111';"
            target.write_bytes(original)
            source.write_bytes(original + b"session metadata")
            awards.publish(source)
            self.assertEqual(target.read_bytes(), original)
            source.write_bytes(b"new snapshot")
            awards.publish(source)
            self.assertEqual(target.read_bytes(), b"new snapshot")
            self.assertEqual(next((Path(temp) / "history").rglob("*.html")).read_bytes(), original)
