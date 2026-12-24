"""Check the frozen Retail validation set and report every discrepancy."""
import argparse
from collections import defaultdict
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
PILOT = HERE.parents[1]
ROOT = PILOT.parents[1]
sys.path[:0] = [str(PILOT), str(ROOT)]
from award_labels import pinned_award  # noqa: E402
from run import FIELDS, QUERY, calculate, database  # noqa: E402

ITEMS = {"excess_ordinary": "i", "outside_span": "ii", "outside_conditions": "iii"}
EDITION = "665e7c6c-0fe8-f111-84e9-7c1e52623efc"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify_freeze():
    manifest = read_json(HERE / "freeze.json")
    changed = []
    for name, expected in manifest["files"].items():
        path = ROOT / name
        if not path.is_file():
            changed.append(name)
            continue
        contents = path.read_bytes().replace(b"\r\n", b"\n")
        if hashlib.sha256(contents).hexdigest() != expected:
            changed.append(name)
    if changed:
        raise ValueError("Frozen files differ: " + ", ".join(changed))
    return manifest


def matched_ranges(db, input_facts):
    # Project the frozen query's matched ranges, before the final result collapses them into totals.
    # The freeze pins this CTE boundary; a new query revision needs a new validation manifest.
    prefix, marker, _ = QUERY.partition("\n),\ncuts AS (")
    if not marker or "\nmatched AS MATERIALIZED (" not in prefix:
        raise ValueError("Cannot locate the matched CTE in the frozen query")
    params = {name: input_facts.get(name) for name in FIELDS}
    if params["roster_condition_intervals"] is not None:
        params["roster_condition_intervals"] = json.dumps(params["roster_condition_intervals"])
    by_item = defaultdict(list)
    for kind, start, end in db.execute(prefix + "\n)\nSELECT kind, lo, hi FROM matched ORDER BY lo, hi", params):
        by_item[ITEMS[kind]].append((start, end))
    result = []
    offset = input_facts["work_start_minute"]
    for item, ranges in sorted(by_item.items()):
        merged = []
        for start, end in ranges:
            if merged and start <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], end))
            else:
                merged.append((start, end))
        result.extend({"item": item, "start": offset + start, "end": offset + end} for start, end in merged)
    return result


def actual_case(db, facts, anchors, source_hash):
    rows = calculate(db, facts)
    first = rows[0]
    bands = []
    support = set()
    issues = []
    for row in rows:
        if row["schedule_id"] != EDITION or row["source_sha256"] != source_hash:
            issues.append("unexpected source edition or hash")
        if row["status"] != first["status"] or row["total_cents"] != first["total_cents"]:
            issues.append("inconsistent status or total across bands")
        published = {}
        for citation in row["evidence"]:
            role, block = citation["role"], citation["first_block"]
            url, _, anchor = citation["url"].partition("#")
            expected_url = f"https://library.fairwork.gov.au/award/?krn=MA000004&awardid={EDITION}"
            if url != expected_url or (anchors is not None and anchor not in anchors):
                issues.append(f"broken provenance for {citation['locator']}")
            if role == "trigger_basis":
                support.add(block)
            if role in ("band", "rate"):
                published[f"{role}_block"] = block
        if row["band_no"] is not None:
            bands.append({key: row[key] for key in ("minutes", "percent", "cents_per_hour", "line_cents")} | published)

    ranges = matched_ranges(db, facts)
    items = {r["item"] for r in ranges}
    for row in rows:
        citations = {r["locator"].rsplit("(", 1)[-1].rstrip(")")
                     for r in row["evidence"] if r["role"] == "trigger"}
        if citations != items or any(
            r["first_block"] != "P000727" or not r["url"].endswith("#Table_10")
            for r in row["evidence"] if r["role"] == "trigger"
        ):
            issues.append("Table 10 citations do not match the qualified intervals")
    minutes = set().union(*(set(range(r["start"], r["end"])) for r in ranges))
    if first["status"] in ("payable", "no_pilot_trigger") and first["worked_overtime_minutes"] != len(minutes):
        issues.append("worked minutes do not match the unique qualified minutes")
    return dict(status=first["status"], total_cents=first["total_cents"], bands=bands,
                ranges=ranges, support=sorted(support)), issues


def check_controls(db):
    controls = []
    for case in read_json(HERE / "controls.json"):
        rows = calculate(db, case["input"])
        expected = case["expected"]
        blocks = {citation[key] for row in rows for citation in row["evidence"]
                  for key in ("first_block", "last_block")}
        result = {
            "status": rows[0]["status"],
            "total_cents": rows[0]["total_cents"],
            "band_minutes": [row["minutes"] for row in rows],
            "evidence_blocks": sorted(blocks),
        }
        differences = {key: {"expected": expected[key], "actual": result[key]}
                       for key in ("status", "total_cents", "band_minutes") if result[key] != expected[key]}
        if missing := sorted(set(expected["evidence_blocks"]) - blocks):
            differences["missing_evidence_blocks"] = missing
        controls.append(dict(id=case["id"], result=result, differences=differences, issues=[]))
    return controls


def validate():
    manifest = verify_freeze()
    answers = read_json(HERE / "expected.json")["cases"]
    facts = read_json(HERE / "scenarios.json")
    if [item["id"] for item in facts] != [item["id"] for item in answers]:
        raise ValueError("The scenario and expectation IDs differ")
    # Links are checked against the award page only when a verified copy has been downloaded.
    raw = pinned_award("MA000004", EDITION)
    anchors = None if raw is None else set(re.findall(r'<a\b[^>]*\bname="([^"]+)"', raw.decode("utf-8-sig")))
    cases = []
    with closing(database()) as db:
        for scenario, answer in zip(facts, answers):
            actual, issues = actual_case(db, scenario["input"], anchors, manifest["source_sha256"])
            expected = {field: answer[field] for field in actual}
            differences = {field: {"expected": expected[field], "actual": actual[field]}
                           for field in actual if expected[field] != actual[field]}
            cases.append(dict(id=scenario["id"], result=actual, differences=differences, issues=issues))
        controls = check_controls(db)
    return {"version": manifest["version"], "independent_review": "blind_ai_complete_human_pending",
            "sqlite_version": sqlite3.sqlite_version,
            "links_checked": anchors is not None, "cases": cases, "regression_controls": controls}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Return results and discrepancies as JSON")
    args = parser.parse_args()
    try:
        report = validate()
    except (OSError, ValueError) as error:
        parser.exit(2, f"{error}\n")
    cases = report["cases"] + report["regression_controls"]
    failures = [case for case in cases if case["differences"] or case["issues"]]
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for case in cases:
            result = case["result"]
            verdict = "DIFF" if case in failures else "MATCH"
            print(f"{case['id']} {verdict} {result['status']} {result['total_cents']}")
            if verdict == "DIFF":
                print(json.dumps({"differences": case["differences"], "issues": case["issues"]}, indent=2))
        print(f"{len(cases) - len(failures)}/{len(cases)} matched; blind AI review recorded; human sign-off pending.")
        if not report["links_checked"]:
            print("Award links were not checked. Run download_pinned.py to include them.")
    return bool(failures)


if __name__ == "__main__":
    raise SystemExit(main())
