"""Offline fixtures only. No network, live model or real source documents."""

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import ingest
from award_text import extract
from run_metrics import Metrics


FIXTURE = """<div>Navigation</div>
<div id="mainContent">
<div><h3>MA999999</h3><h1 class="title">Example &amp; Co</h1></div>
<p>1. A <b>sample</b> condition.</p>
<table><tr><th colspan="2">Illustrative amounts</th></tr>
<tr><td><p>A</p><p>B</p></td><td>10</td></tr></table>
<p>2. Example only.</p>
</div><div>Page controls</div>"""


def fake_cli(args, **kwargs):
    assert args[0:2] == ["opencode", "run"]
    assert args[args.index("--model") + 1] == "openrouter/tencent/hy4-flash"
    assert args[args.index("--agent") + 1] == "award-reader"
    payload = json.loads(kwargs["input"].splitlines()[2])
    rows = []
    for block in payload["targets"]:
        kind = "table" if "cells" in block else "other"
        rows.append([block["id"], kind, None, "Check context" if kind == "other" else None])
    event = {"type": "text", "part": {"text": json.dumps(rows)}}
    usage = {"type": "step_finish", "part": {"id": "step1", "tokens": {
        "input": 10, "output": 5, "reasoning": 2, "cache": {"read": 3, "write": 1}}}}
    return subprocess.CompletedProcess(args, 0, json.dumps(event) + "\n" + json.dumps(usage), "")


class TestIngest(unittest.TestCase):
    def test_first_award_and_run_totals(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("ingest.py", "award_text.py", "AGENTS.md", "prompts/classify.md", "opencode.json"):
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.write_text("Synthetic prompt", encoding="utf-8")
            (root / "awards").mkdir()
            original = FIXTURE.replace("MA999999", "MA000002").encode()
            (root / "awards/MA000002.html").write_bytes(original)
            (root / "awards/MA999999.html").write_bytes(FIXTURE.encode())
            with (patch.object(ingest, "ROOT", root), patch("shutil.which", return_value="stub"),
                  patch("subprocess.run", side_effect=fake_cli) as cli):
                ingest.main()
            self.assertEqual(cli.call_count, 2)
            output = root / "rulesets"
            report = json.loads(next((output / "metrics").glob("*.json")).read_text())
            self.assertEqual(report["model"], "openrouter/tencent/hy4-flash")
            self.assertEqual(report["total"]["total_tokens"], 42)
            self.assertEqual(report["total"]["review_blocks"], 8)
            self.assertEqual(report["total"]["classified_blocks"], 12)
            self.assertEqual(report["awards"]["MA000002"]["total_tokens"], 21)
            self.assertTrue((output / "MA000002/rulebook.md").is_file())

    def test_usage_and_weighted_review(self):
        first = Metrics(classified_blocks=1, review_blocks=1)
        second = Metrics(classified_blocks=9, review_blocks=2)
        event = {"type": "step_finish", "part": {"id": "a", "tokens": {"total": 23, "input": 17, "output": 6}}}
        second.record_usage("\n".join([json.dumps(event)] * 2))
        second.record_usage("")
        total = Metrics.combine([first, second]).summary(2.5)
        self.assertEqual(total["review_rate"], 0.3)
        self.assertEqual(total["reported_tokens"], 23)
        self.assertIsNone(total["total_tokens"])
        self.assertEqual(total["calls_missing_usage"], 1)
        self.assertEqual(total["elapsed_seconds"], 2.5)

    def test_retry_includes_failed_usage(self):
        metrics = Metrics()
        batch = {"targets": [{"id": "P1"}]}
        failure = subprocess.CompletedProcess([], 1, '{"type":"step_finish","part":{"tokens":{"total":8}}}', "failed")
        response = fake_cli(["opencode", "run", "--agent", "award-reader", "--model", ingest.MODEL],
                            input="mock\n\n" + json.dumps(batch))
        with (tempfile.TemporaryDirectory() as tmp, patch("time.sleep"),
              patch("subprocess.run", side_effect=[failure, response])):
            ingest.classify(batch, "mock", "MA999999", Path(tmp), metrics)
        self.assertEqual((metrics.calls, metrics.retries, metrics.reported_tokens), (2, 1, 29))
        self.assertEqual(metrics.cache_read_tokens, 3)

    def test_source_boundary(self):
        records = extract(FIXTURE.encode(), "MA999999")
        self.assertEqual(len(records), 6)
        self.assertEqual(records[1]["text"], "Example & Co")
        self.assertEqual(records[2]["text"], "1. A sample condition.")
        self.assertEqual(records[3]["cells"][0]["colspan"], 2)
        self.assertEqual(records[4]["cells"][0]["text"], "A B")
        with self.assertRaises(ValueError):
            extract(FIXTURE.split("</table>")[0].encode(), "MA999999")
        with self.assertRaises(ValueError):
            extract(FIXTURE.encode(), "MA999998")

    def test_reject_unreliable_labels(self):
        targets = [{"id": "P1"}, {"id": "P2"}]
        first = ["P1", "rule", "1", None]
        for bad in ([first], [first, first], [first, ["P2", "other", None, None]],
                    [first, ["P2", "table", None, None]], [first, ["P2", "invented", None, None]]):
            with self.assertRaises(ValueError):
                ingest.validate(bad, targets)
        with self.assertRaises(RuntimeError):
            ingest.read_reply('{"type":"error","error":"offline"}')

    def test_resume_and_publish(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name in ("ingest.py", "award_text.py", "AGENTS.md", "prompts/classify.md", "opencode.json"):
                path = root / name
                path.parent.mkdir(exist_ok=True)
                path.write_text("Synthetic prompt", encoding="utf-8")
            source = root / "awards/MA999999.html"
            source.parent.mkdir()
            source.write_bytes(FIXTURE.encode())
            destination = root / "rulesets/MA999999"
            with (patch.object(ingest, "ROOT", root), patch.object(ingest, "MAX_BLOCKS", 2),
                  patch.object(ingest, "ATTEMPTS", 1), patch("shutil.which", return_value="stub"),
                  patch("subprocess.run") as cli):
                def interrupt(args, **kwargs):
                    if cli.call_count == 2:
                        return subprocess.CompletedProcess(args, 0, "{}", "")
                    return fake_cli(args, **kwargs)

                cli.side_effect = interrupt
                with self.assertRaises(RuntimeError):
                    ingest.main()
                self.assertFalse(destination.exists())
                reports = root / "rulesets/metrics"
                failed = json.loads(next(reports.glob("*.json")).read_text())
                self.assertEqual(failed["status"], "failed")
                self.assertEqual(failed["total"]["calls_missing_usage"], 1)
                cli.side_effect = fake_cli
                ingest.main()
                self.assertEqual(cli.call_count, 4)
                resumed = json.loads(max(reports.glob("*.json")).read_text())
                self.assertEqual(resumed["total"]["total_tokens"], 42)
                self.assertEqual(resumed["total"]["cached_batches"], 1)
                self.assertEqual(resumed["awards"]["MA999999"]["review_rate"], 4/6)
                data = json.loads((destination / "ruleset.json").read_text(encoding="utf-8"))
                self.assertEqual(len(data["blocks"]), 6)
                self.assertEqual(len(data["review_ids"]), 4)
                book = (destination / "rulebook.md").read_text(encoding="utf-8")
                self.assertIn('<th colspan="2">Illustrative amounts</th>', book)
                self.assertNotIn("Page controls", book)
                ingest.main()
                self.assertEqual(cli.call_count, 4)
                skipped = json.loads(max(reports.glob("*.json")).read_text())
                self.assertEqual(skipped["total"]["calls"], 0)
                self.assertEqual(skipped["total"]["review_blocks"], 4)
                source.write_bytes(FIXTURE.replace("10", "11").encode())
                with self.assertRaises(RuntimeError):
                    ingest.main()


if __name__ == "__main__":
    unittest.main()
