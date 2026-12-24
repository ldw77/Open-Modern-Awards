# Retail overtime validation v1

```powershell
py pilots/shared_overtime/validation/retail-v1/check.py
```

Add `--json` for the exact intervals, pay lines, and discrepancies. The command exits with status 1 on a mismatch and status 2 when it cannot verify the freeze. [Freeze manifest](freeze.json).

The freeze was re-pinned for this public release. `run.py` changed so that the query runs on SQLite 3.55, and the new `staged_query.py` was added. The query, rates, scenarios, expected answers and controls are byte-identical to the original freeze. The manifest also records the original hash of `run.py`.

## Results

All 12 Retail cases matched the provisional answers for outcome, exact local-clock intervals by trigger, applicable bands, line amounts and citation blocks. All three legacy controls matched their known pay, band minutes and expected source blocks. The checker verifies the Retail award edition and source hash. It also checks that each cited link exists in the award page, once you have run `download_pinned.py`.

| Case | Coverage | Observed overtime |
|---|---|---:|
| R01 | Permanent change after notice | A$0.00 |
| R02 | Mutually agreed emergency change | A$0.00 |
| R03 | Saturday opening boundary, Level 2 | A$7.11 |
| R04 | Newsagency opening extension | A$3.48 |
| R05 | Extended Sunday trading and half-cent rounding | A$13.91 |
| R06 | Overlapping span and roster rules plus later ordinary excess | A$38.24 |
| R07 | Daily cap with 179 prior overtime minutes, crossing both bands | A$2.55 |
| R08 | Sole extended day reaches the eleven-hour cap | A$1.39 |
| R09 | Reviewed sixth day outside the paired-week exception | A$32.67 |
| R10 | Missing roster review | No amount returned |
| R11 | Synthetic public holiday outside pilot scope | No amount returned |
| R12 | Ordinary-hours excess only, Level 3 | A$12.28 |

The implementation agent wrote the provisional answers from the pinned award before running the checker. The [blind AI review](blind-ai-review.md) reproduced the priced results and identified a policy gap in R10. Human sign-off remains pending.

## Human review handoff

Give a reviewer [scenarios.json](scenarios.json) and the [pinned award](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_10). Hold back this report, the expected answers and the evaluator output until the reviewer records their conclusions. The scenario facts include the structured input fed to the engine. Ask the reviewer to derive the reviewed roster intervals from the narrative before checking those supplied fields.

For each case, record the decision, qualifying local start and end times by trigger, band minutes, amount in cents and relevant clauses. For roster cases, also record the roster before and after the change, the applicable notice or agreement, why the particular minutes are affected, and any missing information. Compare the review with [expected.json](expected.json) and the evaluator output. Keep a discrepancy record if the reviewer reaches a different conclusion.

See the [review findings](blind-ai-review.md#findings-for-the-next-revision) for the R10 pricing decision and the roster-evidence questions.
