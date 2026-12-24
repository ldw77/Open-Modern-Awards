# Hospitality Award overtime pilot

This pilot tests whether the table structure from [Clerks](../clerks_overtime/README.md) and [Fast Food](../fast_food_overtime/README.md) carries over to a third award. It prices one confirmed same-day paid interval for a covered adult full-time employee in the seven general classifications in Schedule B.2. [Pinned Hospitality Award](https://library.fairwork.gov.au/award/?krn=MA000009&awardid=9267c0dd-21ef-f111-84e7-000d3a6ac987)

## Run

From the repository root on Windows:

```powershell
$env:PYTHONUTF8 = '1'
py pilots/hospitality_overtime/run.py
py -m unittest discover -s pilots/hospitality_overtime -p test_hospitality.py -v
```

Use `python3` on Linux. The runner loads the shared base schema, the additive Hospitality policy tables, and the pinned seed into SQLite. No model calls are required. Use `run.py --input scenario.json` for another scenario.

| Level 1 scenario | Worked overtime | Payable time | Overtime pay |
|---|---:|---:|---:|
| 150 qualifying minutes on a weekday | 150 min | 150 min | **$105.76** |
| One hour on an ordinary weekend day, already over ordinary hours | 60 min | 60 min | **$52.88** |
| One hour required on a rostered day off, with neither prior-day exception | 60 min | 240 min | **$211.52** |
| Same rostered day off, with either prior-day continuity exception | 60 min | 60 min | **$52.88** |
| Same weekday example with a confirmed $1.00 hourly all-purpose allowance | 150 min | 150 min | **$109.76** |

The query returns separate worked, payable, and top-up minutes. Each priced line gives its trigger, selected rate-band evidence, published rate, minimum and exception evidence where applicable, and the inputs to the rate basis. The total repeats on each band row. [Payment and minimum](https://library.fairwork.gov.au/award/?krn=MA000009&awardid=9267c0dd-21ef-f111-84e7-000d3a6ac987#_Ref503436033) · [Table 13](https://library.fairwork.gov.au/award/?krn=MA000009&awardid=9267c0dd-21ef-f111-84e7-000d3a6ac987#_Ref495571016) · [Schedule B](https://library.fairwork.gov.au/award/?krn=MA000009&awardid=9267c0dd-21ef-f111-84e7-000d3a6ac987#sched_b)

## Additions to the shared schema

| Addition | Why Hospitality needs it |
|---|---|
| `overtime_eligibility_context` | Distinguishes exceeding applicable ordinary hours from being required to work a rostered or accrued day off. |
| `overtime_context_band` | Uses separate weekday, weekend, and rostered-day-off contexts. The query keeps calendar and roster facts independent. |
| `overtime_engagement_minimum` | Stores the four-hour floor with separate clause references for entitlement and exceptions. The query checks both prior-day continuity facts. |
| `classification_rate_basis` | Stores the classification minimum separately from the rate formula. A supplied all-purpose hourly allowance enters the ordinary rate before the multiplier. |

The earlier pilots and their hashed inputs remain unchanged. The cross-award test loads all three seeds into one database.

## Facts and scope

- Use an actual local work date and pay period. The pinned schedule represents rates from the first pay period starting on or after 1 July 2026. Check for replacement rates before using it for later periods.
- For an ordinary rostered day, give the **ordinary minutes remaining** before the interval, based on the applicable working arrangement. The pilot prices the excess. Supply same-day prior overtime separately for correct band progression. An interval with prior overtime and ordinary minutes still remaining is outside this slice.
- For a rostered or accrued day off, state that the employee was required to work and supply the two continuity facts. When the floor applies, supply one complete engagement with zero prior overtime that day so the floor applies at most once. An accrued day off on a weekend can use the weekend band. A weekday accrued day off returns `unresolved_rate_context` pending review of its rate and the minimum across bands. The award treats an accrued day off and a rostered day off as distinct in its definitions. [Definitions](https://library.fairwork.gov.au/award/?krn=MA000009&awardid=9267c0dd-21ef-f111-84e7-000d3a6ac987#_Toc243897695)
- Supply the confirmed total applicable all-purpose hourly allowance in integer cents, including zero where confirmed. Allowance entitlement, amount derivation, and coverage decisions are upstream. The query uses published rates with zero allowance. For nonzero allowances it rounds the hourly rate after multiplying the combined basis, then rounds each band amount half-up to cents. Fractional-hour rounding is a pilot convention.
- Confirm the scope only if no other arrangement needs assessment. Public holidays, agreements for time off, salary absorption, managerial and casino classifications, part-time or casual employees, and cross-midnight allocation are outside this calculation. A missing or unsupported fact yields a status with a null amount.

Regenerate the seed with `py pilots/hospitality_overtime/build_hospitality.py`. Run `download_pinned.py` first.
