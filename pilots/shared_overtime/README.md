# Shared SQLite overtime pilot

[Use v2 for Retail full-interval pricing with incomplete eligibility facts.](v2/README.md)

Run all four worked examples in a single in-memory SQLite database.

```powershell
py pilots/shared_overtime/run.py
```

Use `--sample MA000004` for the Retail example or `--input scenario.json` for one JSON scenario or a list. Each scenario returns a list of band lines or a single row explaining why pricing stopped. Each band line includes worked and payable overtime minutes, any interval-level minimum-payment top-up, and the hourly rate, line amount and interval total in integer AUD cents. The total repeats on each band line. The evidence array identifies the applicable clauses, pinned block ranges and edition-specific Fair Work links.

| Award | Worked example | Interval overtime pay |
|---|---|---:|
| Clerks | Weekday daily excess, weekly threshold met | A$107.89 |
| Fast Food | Weekday work after rostered finish | A$111.25 |
| Hospitality | Weekday excess above confirmed ordinary hours | A$105.76 |
| General Retail | Weekday excess above confirmed ordinary hours, crossing the three-hour band | A$152.97 |

## Scenario facts

Supply the award code, classification, work date, inclusive pay-period bounds, paid interval length in minutes and three flags: `covered`, `scope_confirmed` and `public_holiday`. Use the local work date and same-day interval facts. Use `roster_status: "ordinary"` for ordinary roster days. The Hospitality day-off paths use `"rostered_day_off"` or `"accrued_day_off"`. The samples in [run.py](run.py) give complete inputs.

| Award | Additional facts |
|---|---|
| Clerks | Employer direction, paid work minutes before the interval and the completed week's overtime minutes, including this interval. The engine derives prior same-day overtime from the daily limit. |
| Fast Food | Start minute and roster bounds measured from local midnight, paid minutes already worked and prior same-day overtime minutes. For Sunday overtime, confirm whether it immediately adjoins ordinary work. |
| Hospitality | Prior same-day overtime and confirmed all-purpose hourly allowances in cents, including an explicit zero. Supply the remaining ordinary minutes on an ordinary day. For a day off, confirm employer direction and whether the normal roster started the previous day or work is continuous from the previous day. |
| General Retail | See the Retail facts below. Confirm adult full-time non-shift coverage and that the interval is in scope, including no public holiday or time-off agreement. |

All calculations are for the scoped overtime portion of the supplied interval. Classification, coverage, roster validity and whether a day is a public holiday are supplied facts. The pilot prices pinned historical fixtures and does not keep the source editions current.

## General Retail coverage

```powershell
py pilots/shared_overtime/run.py --retail-coverage
```

The examples return 30 minutes for work before the span (A$20.86), 30 minutes for a reviewed one-off roster change (A$20.86), and 60 minutes when span, roster and ordinary-hours triggers occur in the same interval (A$41.72).

The evaluator tests each adult full-time trigger in clause 21.2(a), Table 10. It counts each qualifying minute once and applies the same Schedule B.1.3 rates regardless of the trigger. The supported pay-period start range is 1 July through 30 November 2026. [Pinned Table 10](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_10).

| Trigger | Evaluation |
|---|---|
| (i) Excess of ordinary hours | Uses the supplied ordinary-hours balance. Minutes already qualifying under the span or reviewed roster conditions do not consume that balance. |
| (ii) Outside the ordinary-hours span | Uses the local work date and clock minutes. Table 2 allows 7 am to 9 pm on weekdays, 7 am to 6 pm on Saturday and 9 am to 6 pm on Sunday. It applies the relevant clause 15.2 extensions. |
| (iii) Outside roster conditions | Applies the nine-hour ordinary-day cap, or the eleven-hour cap on the confirmed extended day. It also prices supplied, reviewed intervals under the roster conditions below. |

Set these Retail facts in addition to the common fields.

- Supply `work_start_minute` from local midnight, `prior_overtime_minutes`, `ordinary_minutes_worked_before` and `ordinary_minutes_remaining`.
- Set each of `newsagency`, `video_shop` and `extended_trading` to true or false. Set `extended_trading` to true when the retailer satisfies clause 15.2(c), which can extend the span on all days of the week. [Pinned clause 15.2](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref30605251).
- Set `extended_ordinary_day` to true only for the confirmed extended day under clause 15.5, after checking the roster for the week. [Pinned clause 15.5](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref480960685).
- Supply `roster_condition_intervals` as a list of `{"condition": "one_off_change", "start_minute": 1020, "end_minute": 1080}` objects. Bounds are local clock minutes within the paid interval, with an exclusive end. Supply `[]` only after confirming no separately reviewed roster condition affects the interval. Missing facts block pricing.

| Reviewed condition key | Required basis |
|---|---|
| `weekly_days` | Affected minutes under clause 15.7(b)–(c), after checking the paired-week exception. |
| `weekly_rest` | Affected minutes under clause 15.7(d), after checking consecutive days off and any permitted agreement. |
| `sunday_rest` | Affected minutes under clause 15.8, after checking the four-week cycle and any permitted agreement. |
| `one_off_change` | Extra time caused by a one-off non-emergency roster change that reverts the following week, under clause 15.9(g)–(h). |

The engine validates interval bounds and condition keys and links each applied condition to the award text. Determining which minutes are affected by a roster-cycle or one-off change rule requires the underlying records and any agreements. Other clause 15 conditions, shiftwork, part-time and casual arrangements, public holiday pricing, and time off instead of pay remain outside the pilot. [Pinned clause 15](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref461010001).

## SQLite versions

SQLite 3.55 rejects the query in one piece with "too many CTEs". [staged_query.py](staged_query.py) runs it step by step with temporary tables. The query text is unchanged. On SQLite 3.53, 8,000 comparisons over 4,000 random scenarios gave the same output as the one-piece query.

## Verification

```powershell
py -m unittest discover -s pilots/shared_overtime -p "test_*.py" -v
```

The tests compare 46 scenarios against the three original queries for decision, schedule, source hash and pay lines, plus clauses, source links and blocks on payable results. The Retail suite checks all published seeded rates against the pinned award when it has been downloaded, verifies the 180-minute band boundary, day-specific spans and exceptions, daily roster caps, overlap between all three triggers, and confirms that missing or overlapping rates cannot produce a partial total.

For the frozen source-derived cases and independent-review handoff, see [Retail overtime validation v1](validation/retail-v1/README.md).
