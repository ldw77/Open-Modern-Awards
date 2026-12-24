"""Download all current Australian modern awards. Run with Python 3.10+.

The Ombudsman's public XML index includes enterprise awards. An optional
FWC_API_KEY supplements it with the Commission's paginated pay catalogue.
"""

import json
import os
import re
import tempfile
import time
from datetime import date
from hashlib import sha256
from html import unescape
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree


API = "https://api.fwc.gov.au/api/v1/awards"
SITE = "https://awards.fairwork.gov.au"
DESTINATION = Path(__file__).resolve().parent / "awards"
# PR714585 revoked the Quarrying Award on 4 February 2020. Its URL remains
# in the public sitemap and returns a branded missing page with a valid title.
REVOKED = {"MA000037"}


def fetch(url, key=None):
    request = Request(url)
    if key:
        if urlsplit(url)[:2] != ("https", "api.fwc.gov.au"):
            raise ValueError("Unexpected API pagination host")
        request.add_unredirected_header("Ocp-Apim-Subscription-Key", key)
    for attempt in range(3):
        try:
            with urlopen(request, timeout=45) as response:
                final = response.geturl()
                if ".fairwork.gov.au" in urlsplit(url).netloc and urlsplit(final)[:2] != urlsplit(url)[:2]:
                    raise SystemExit(f"{urlsplit(url).netloc} redirected to {final}\n"
                                     "The site may be offline. Nothing was saved. Try again later.")
                return response.read()
        except (HTTPError, URLError, TimeoutError) as exc:
            if isinstance(exc, HTTPError) and exc.code not in (429, 500, 502, 503, 504):
                raise
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def api_awards(key):
    visited = set()
    url = API
    while url:
        if url in visited:
            raise ValueError("Repeated Commission catalogue page")
        visited.add(url)
        page = json.loads(fetch(url, key))
        records = page if isinstance(page, list) else page.get("data", page.get("awards"))
        if not isinstance(records, list):
            raise ValueError("Unrecognised Commission catalogue response")
        for record in records:
            fields = record.get("attributes") or record
            code = fields.get("code") or fields.get("award_code")
            if not isinstance(code, str) or not re.fullmatch(r"MA\d{6}", code):
                raise ValueError("Missing award code in Commission catalogue")
            yield code, fields
        if isinstance(page, list):
            return
        link = (page.get("links") or {}).get("next") or page.get("next")
        if isinstance(link, dict):
            link = link.get("href")
        url = urljoin(url, link) if link else None


def catalogue():
    index = ElementTree.fromstring(fetch(f"{SITE}/sitemap.xml"))
    codes = {
        match[1] for loc in index.iterfind(".//{*}loc")
        if (match := re.fullmatch(re.escape(SITE) + r"/(MA\d{6})\.html", (loc.text or "").strip()))
    }
    if not codes:
        raise ValueError("No modern award links found in the Ombudsman index")
    key = os.environ.get("FWC_API_KEY")
    if key:
        today = date.today()
        listed, active = set(), set()
        for code, fields in api_awards(key):
            listed.add(code)
            start = fields.get("award_operative_from")
            end = fields.get("award_operative_to")
            if start and date.fromisoformat(start[:10]) > today:
                continue
            if end and date.fromisoformat(end[:10]) <= today:
                continue
            active.add(code)
        codes = (codes - listed) | active
    codes -= REVOKED
    if not codes:
        raise ValueError("No current awards found")
    return codes


def download(code):
    content = fetch(f"{SITE}/{code}.html")
    title = re.search(rb"<title>([^<]+)</title>", content, re.I)
    body = content.partition(b'id="mainContent"')[2]
    if (not title or code.encode() not in title[1] or code.encode() not in body[:5000]
            or b"page not found" in body[:5000].lower() or b"</html>" not in body.lower()):
        raise ValueError(f"Missing or incomplete award document for {code}")
    return content, unescape(title[1].decode("utf-8"))


def viewer_id(data):
    match = re.search(rb"""var articleID\s*=\s*['"]([\da-f-]{36})['"]""", data, re.I)
    return match[1] if match else None


def publish(path):
    target = DESTINATION / path.name
    if target.exists():
        old = target.read_bytes()
        new = path.read_bytes()
        # Viewer session metadata changes between requests for the same version.
        previous = viewer_id(old)
        if old == new or (previous and previous == viewer_id(new)):
            return
        history = DESTINATION / "history" / target.stem / "snapshots"
        history.mkdir(parents=True, exist_ok=True)
        backup = history / (sha256(old).hexdigest() + ".html")
        if not backup.exists():
            backup.write_bytes(old)
        if backup.read_bytes() != old:
            raise ValueError(f"Could not verify backup of {target.name}")
    path.replace(target)


def main():
    codes = sorted(catalogue())
    print(f"Downloading {len(codes)} current awards.")
    DESTINATION.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=DESTINATION) as staging:
        for number, code in enumerate(codes, 1):
            content, title = download(code)
            (Path(staging) / f"{code}.html").write_bytes(content)
            print(f"[{number}/{len(codes)}] {title} ({len(content):,} bytes)", flush=True)
        for code in codes:
            publish(Path(staging) / f"{code}.html")


if __name__ == "__main__":
    main()
