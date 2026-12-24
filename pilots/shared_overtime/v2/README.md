# Shared overtime evaluator v2

This revision retains the frozen v1 award sources, rates, evidence rendering and band pricing. It adds a Retail eligibility check for a continuous paid interval with incomplete span, roster or ordinary-hours facts.

```powershell
py pilots/shared_overtime/v2/run_v2.py --r10
```

The R10 demo returns the full-span example first and the partial-span control second. Run the script without options for the four original samples. To run your own scenarios, pass `--input` followed by the path to an existing JSON file in the v1 input format.

When verified span or reviewed roster ranges cover every minute, v2 uses the existing rate calculation and adds `incomplete_eligibility_review` to each paid line. The field records the original missing-facts status. The evidence lists the triggers used. Missing facts that can leave a gap in the qualifying ranges still block the amount. The exception keeps the usual scope, price selection and prior overtime requirements.

| Scenario | v2 result |
|---|---|
| R10 with unknown roster facts, Friday 21:10–21:30 | All 20 minutes qualify by the span. A$13.91. |
| Same duration starting at 20:50, with unknown roster facts | The span establishes ten minutes. The total is withheld because the other ten are unresolved. |

[Pinned ordinary-hours span](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_2) · [Pinned overtime triggers](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#Table_10)

```powershell
py -m unittest discover -s pilots/shared_overtime/v2 -p "test_*.py" -v
py pilots/shared_overtime/validation/retail-v1/check.py
```

## Retail one-off roster changes

Run the record-based R06 fixture from the repository root.

```powershell
py pilots/shared_overtime/v2/run_v2.py --input pilots/shared_overtime/v2/r06_roster.json
```

R06 derives the extra paid time from 06:50 to 07:10. The evaluator returns **55 overtime minutes and A$38.24**, counting the minutes before 07:00 once when both the span and roster triggers apply.

For this path, supply `retail_roster_change` with:

- `event` set to `one_off_non_emergency`, `emergency` or `permanent` from the event record.
- `original_week` and `changed_week` for the Monday of the work week, and `following_week` for the Monday seven days later. Each record has `week_start` in ISO date format and `paid_intervals` covering the full week. Each interval uses ISO `weekday` (1 is Monday), `start_minute` and exclusive `end_minute`. Omitted days in a supplied week are days off, and unpaid breaks must be omitted from the intervals. Use null for a missing week.
- `roster_condition_intervals` for separately reviewed conditions, or `[]` to confirm there are none. v2 supplies the one-off intervals from the roster record.

The derivation checks that the following week's paid roster matches the original pattern and intersects the added time with the actual paid interval. It handles additions to a roster whose original paid hours are preserved. Redistributed or replacement hours require review. Emergency and permanent changes do not activate this one-off provision. If relevant roster records are missing, the amount is withheld unless verified triggers already cover every minute. [Pinned clause 15.9(g)–(h)](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref75791760).

## Retail two-week roster limits

Run the record-based R09 fixture from the repository root.

```powershell
py pilots/shared_overtime/v2/run_v2.py --input pilots/shared_overtime/v2/r09_roster.json
```

R09 has six ordinary roster days in its first week and five in its paired week. The original five-day roster identifies Sunday as the added day. v2 derives the worked overlap from 10:00 to 10:30 and returns **30 overtime minutes and A$32.67**. [Pinned clause 15.7(b)–(c)](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref530134757).

Supply `retail_weekly_roster` with:

- `cycle_start` for the Monday starting the confirmed two-week roster cycle.
- `first_week` and `second_week` with `week_start` for the corresponding Mondays. Use the same weekly interval format as the one-off roster inputs, including only paid minutes rostered as ordinary hours. Both weeks must be complete when supplied. Use null for a missing week.
- `five_day_baseline` for the evaluated week, using the same interval format. This is the confirmed original five-day roster used to identify the added day. A failed day-count exception alone cannot establish which day to price.
- `roster_condition_intervals` for any separately reviewed conditions, or `[]` to confirm there are none. The evaluator derives `weekly_days` when the records support it.

The day-count exception applies to a six-day week paired with a week of at most four ordinary roster days. With a missing paired week or unresolved day attribution, the evaluator withholds the total when that uncertainty can change the amount. The independent full-interval check from R10 still applies. The check addresses the weekly day-count rule. Other roster conditions still require their own facts.

## Retail consecutive days off

Run the roster breach example from the repository root.

```powershell
py pilots/shared_overtime/v2/run_v2.py --input pilots/shared_overtime/v2/rest_roster_example.json
```

Supply `retail_rest_roster` with the confirmed Monday `cycle_start`, `first_week` and `second_week` records in the same weekly format. Include all scheduled work for the rest check. A day is off when the complete roster has no paid work on it. Use null for an unavailable week. A known run of three days can satisfy the cycle condition even if the other week is unavailable. The weekly pattern requires a pair within each roster week. The three-day pattern can span the boundary between the weeks in the cycle.

Set `agreement` to false to confirm there is no alternative agreement, null when the records are unavailable, or an object with the following confirmations. The engine accepts the alternative when all are true.

| Confirmation | Fact required |
|---|---|
| `employee_requested_in_writing` | The employee initiated the request in writing. |
| `voluntary` | The request was voluntary. |
| `mutually_agreed` | The employee and employer agreed to the alternative roster. |
| `recorded` | The agreement is in the time and wages record. |
| `in_effect` | The agreement is in effect for the evaluated cycle. |
| `roster_matches_agreement` | The supplied roster follows the terms of the agreement. |

The `consecutive_days_off_review` object reports the roster finding and cites the clause. A breach alone leaves the affected overtime minutes unresolved. The example returns `breach_affected_minutes_unresolved` with no total. If a verified trigger covers the entire paid interval, the R10 rule prices it and marks eligibility review incomplete. [Pinned clause 15.7(d)](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref518898510).

## Retail employees who regularly work Sundays

Run the four-week roster example from the repository root.

```powershell
py pilots/shared_overtime/v2/run_v2.py --input pilots/shared_overtime/v2/sunday_roster_example.json
```

Supply `retail_sunday_roster` with the confirmed Monday `cycle_start`, `first_week` through `fourth_week` in the weekly roster format, and `regular_sunday_worker`. Set that flag from confirmed employment and roster facts. Use null for an unknown flag or an unavailable week. Include all scheduled work in each supplied week. Use the same alternative-agreement confirmations as for consecutive days off under clause 15.7(d), and make sure they describe the clause 15.8 agreement for this roster.

The check accepts Friday–Sunday or Saturday–Monday off when all three days fall inside the confirmed cycle. A known qualifying break can establish compliance despite an unrelated missing week. If there is no established break, complete roster records and either a confirmed agreement or confirmation there is none are needed to resolve the check.

The `regular_sunday_review` object reports the roster finding and cites the award. It leaves affected overtime minutes for review when the default break is missing. The evaluator withholds the total when the missing facts could change the amount. A separate verified trigger covering the entire paid interval still allows pricing under R10. [Pinned clause 15.8](https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc#_Ref461010001).
