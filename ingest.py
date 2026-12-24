"""Prepare documentary award rulesets with OpenCode. Run from any directory."""

import hashlib
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

from award_text import extract, rulebook
from run_metrics import Metrics


ROOT = Path(__file__).resolve().parent
MODEL = "openrouter/tencent/hy4-flash"
AGENT = "award-reader"
KINDS = {"rule", "definition", "heading", "table", "note", "example", "history", "contents", "other"}
MAX_BLOCKS = 48
MAX_CHARS = 9500
TIMEOUT = 600
ATTEMPTS = 3


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def batches(blocks):
    start = 0
    while start < len(blocks):
        stop = start
        size = 0
        while stop < min(start + MAX_BLOCKS, len(blocks)):
            length = len(encode(blocks[stop]))
            if stop > start and size + length > MAX_CHARS:
                break
            size += length
            stop += 1
        yield {
            "preceding": blocks[max(0, start - 4):start],
            "targets": blocks[start:stop],
            "following": blocks[stop:stop + 2],
        }
        start = stop


def read_reply(output):
    parts = []
    for line in output.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") == "error":
            raise RuntimeError(str(event.get("error", event))[:500])
        if event.get("type") == "text":
            part = event.get("part") or event
            parts.append(part["text"])
    reply = "".join(parts).strip()
    if reply.startswith("```"):
        reply = reply.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    return json.loads(reply)


def ask(message, metrics):
    args = ["opencode", "run", "--standalone", "--format", "json",
            "--agent", AGENT, "--model", MODEL]
    metrics.calls += 1
    try:
        result = subprocess.run(args, cwd=ROOT, input=message, capture_output=True,
                                encoding="utf-8", errors="replace", timeout=TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        metrics.record_usage(exc.stdout)
        raise
    except (OSError, KeyboardInterrupt):
        metrics.calls_missing_usage += 1
        raise
    metrics.record_usage(result.stdout)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout)[-600:])
    return read_reply(result.stdout)


def validate(rows, targets):
    if not isinstance(rows, list) or len(rows) != len(targets):
        raise ValueError(f"Expected exactly {len(targets)} classifications")
    for row, block in zip(rows, targets):
        if not isinstance(row, list) or len(row) != 4 or row[0] != block["id"]:
            raise ValueError(f"Expected [id, kind, clause, review] for {block['id']}")
        _, kind, clause, review = row
        if not isinstance(kind, str) or kind not in KINDS or (kind == "table") != ("cells" in block):
            raise ValueError(f"Invalid kind for {block['id']}")
        for item, limit in ((clause, 120), (review, 200)):
            if item is not None and (not isinstance(item, str) or not item.strip() or len(item) > limit):
                raise ValueError(f"Invalid locator or review for {block['id']}")
        if kind == "other" and not review:
            raise ValueError(f"Missing review reason for {block['id']}")


def save_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8",
                                     newline="\n", delete=False) as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    os.replace(handle.name, path)


def classify(batch, prompt, code, work, metrics):
    message = prompt + "\n\n" + encode({"award": code, **batch})
    cache = work / (digest(message.encode()) + ".json")
    if cache.exists():
        rows = json.loads(cache.read_text(encoding="utf-8"))
        validate(rows, batch["targets"])
        metrics.cached_batches += 1
        return rows
    feedback = ""
    for attempt in range(ATTEMPTS):
        try:
            if attempt:
                metrics.retries += 1
            rows = ask(message + feedback, metrics)
            validate(rows, batch["targets"])
        except (RuntimeError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
            if attempt + 1 == ATTEMPTS:
                raise RuntimeError(f"{code} at {batch['targets'][0]['id']}: {str(exc)[:500]}") from exc
            print(f"Retry {attempt + 1}: {type(exc).__name__}", flush=True)
            feedback = "\nReturn a complete JSON array, one entry per target in order. No prose."
            time.sleep(3 * (attempt + 1))
        else:
            save_json(cache, rows)
            return rows


def prepare(source, prompt, configuration, metrics, checkpoint):
    code = source.stem
    raw = source.read_bytes()
    sha = digest(raw)
    run_id = digest((sha + configuration).encode())
    destination = ROOT / "rulesets" / code
    if destination.exists():
        existing = json.loads((destination / "ruleset.json").read_text(encoding="utf-8"))
        book = destination / "rulebook.md"
        if (existing.get("run_id") != run_id or not book.is_file()
                or book.read_text(encoding="utf-8") != rulebook(existing)):
            raise RuntimeError(f"Preserve or move the previous output before rebuilding {code}")
        print(f"{code} already complete")
        metrics.classified_blocks = len(existing["blocks"])
        metrics.review_blocks = len(existing["review_ids"])
        return "reused"

    blocks = extract(raw, code)
    title = next(block["text"] for block in blocks if block.get("style") == "h1")
    work = ROOT / ".work" / code / run_id
    work.mkdir(parents=True, exist_ok=True)
    labels = []
    for batch in batches(blocks):
        rows = classify(batch, prompt, code, work, metrics)
        labels.extend(rows)
        metrics.classified_blocks += len(rows)
        metrics.review_blocks += sum(bool(row[3]) for row in rows)
        checkpoint()
        print(f"{code} {len(labels)}/{len(blocks)} blocks classified", flush=True)
    validate(labels, blocks)
    for block, (_, kind, clause, review) in zip(blocks, labels):
        block.update(kind=kind, clause=clause, review=review)
    document = {
        "award": code, "title": title, "source": f"awards/{source.name}",
        "source_sha256": sha, "model": MODEL, "run_id": run_id,
        "review_ids": [b["id"] for b in blocks if b["review"]],
        "blocks": blocks,
    }
    destination.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as tmp:
        staged = Path(tmp) / code
        staged.mkdir()
        save_json(staged / "ruleset.json", document)
        (staged / "rulebook.md").write_text(rulebook(document), encoding="utf-8", newline="\n")
        staged.rename(destination)
    print(f"{code} published with {len(document['review_ids'])} review flags")
    return "published"


def main():
    started = time.perf_counter()
    stamp = datetime.now(timezone.utc)
    if not shutil.which("opencode"):
        raise SystemExit("OpenCode must be on PATH. See README.md.")
    sources = sorted((ROOT / "awards").glob("MA[0-9][0-9][0-9][0-9][0-9][0-9].html"))
    if not sources:
        raise SystemExit("No award snapshots found.")
    prompt = (ROOT / "prompts/classify.md").read_text(encoding="utf-8")
    inputs = ("ingest.py", "award_text.py", "AGENTS.md", "opencode.json", "prompts/classify.md")
    configuration = MODEL + "".join(digest((ROOT / path).read_text(encoding="utf-8").encode()) for path in inputs)
    path = ROOT / "rulesets" / "metrics" / stamp.strftime("%Y%m%dT%H%M%S%fZ.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    report = {"started_utc": stamp.isoformat(), "model": MODEL, "status": "running",
              "awards": {source.stem: {"status": "pending"} for source in sources}}
    counters = {}
    print(f"Run metrics: {path}", flush=True)
    for source in sources:
        code = source.stem
        metrics = counters[code] = Metrics()
        award_start = time.perf_counter()
        status = "running"

        def checkpoint():
            now = time.perf_counter()
            report["awards"][code] = {"status": status, **metrics.summary(now - award_start)}
            report["total"] = Metrics.combine(counters.values()).summary(now - started)
            save_json(path, report)

        checkpoint()
        try:
            status = prepare(source, prompt, configuration, metrics, checkpoint)
        except BaseException as exc:
            status = "interrupted" if isinstance(exc, KeyboardInterrupt) else "failed"
            report["status"] = status
            raise
        finally:
            checkpoint()
    report["status"] = "complete"
    save_json(path, report)
    print("Run totals:", encode(report["total"]))


if __name__ == "__main__":
    main()
