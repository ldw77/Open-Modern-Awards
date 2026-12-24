# Clerks Award overtime pilot

This pilot prices one employer-directed weekday interval for an adult full-time employee covered by the Clerks Award who works outside the shiftwork provisions. It covers the daily trigger in clause 21.1(b), the weekly payment threshold in clause 21.3, and the daily bands in clause 21.4(a). It uses the published cents-per-hour rates in Schedule B.1.2 for all ten adult classifications. [Official Clerks Award](https://awards.fairwork.gov.au/MA000002.html)

## Run the pilot

From the repository root on Windows:

```powershell
$env:PYTHONUTF8 = '1'
py pilots/clerks_overtime/run.py
py -m unittest discover -s pilots/clerks_overtime -p test_pilot.py -v
```

On Linux, use `python3` in place of `py`. No model calls or third-party packages are required. `run.py --input scenario.json` accepts a JSON object with the fields in `SAMPLE`. It executes `schema.sql` and `clerks_seed.sql` in an in-memory database, then binds the scenario to `calculate.sql`.

The sample covers 150 overtime minutes for Level 1—Year 1. The first 120 minutes at $40.46 per hour pay **$80.92**, and the remaining 30 minutes at $53.94 per hour pay **$26.97**, for **$107.89** in overtime pay. Each line includes the award snapshot checksum, clause and schedule locators, exact extracted block IDs, and links to the relevant source sections. [Table 5](https://library.fairwork.gov.au/award/?krn=MA000002&awardid=834457e0-20ce-f111-a05a-00224898604d#_Ref20999494) · [Schedule B.1.2](https://library.fairwork.gov.au/award/?krn=MA000002&awardid=834457e0-20ce-f111-a05a-00224898604d#sched_b)

## Input facts and scope

| Input | Meaning |
|---|---|
| `classification` | Exact adult classification from Schedule B.1.2. |
| `work_date`, `pay_period_start`, `pay_period_end` | Local ISO dates, with an inclusive pay-period end. The caller supplies the actual pay period. |
| `covered_adult_full_time_non_shift`, `employer_directed` | Use 1 for confirmed, 0 for false, or omit when unknown. Coverage and employment classification are upstream decisions. |
| `public_holiday` | Use 0 only when the caller has established the day is not a public or substituted holiday. |
| `paid_work_minutes_before`, `interval_paid_minutes` | Cumulative paid minutes already worked that day and paid minutes in the interval being priced. Exclude unpaid breaks. The query splits the interval at the daily overtime and rate boundaries. |
| `weekly_overtime_total_minutes` | Confirmed total across the completed workweek, including the daily overtime already worked and the interval under test. The pilot treats 30 minutes as a payment gate, so once the threshold is met it prices all qualifying minutes in the supplied interval. |
| `scope_confirmed` | Use 1 only for a same-day interval where clause 21.1(b) accounts for all minutes to be priced. Another trigger may overlap if it applies only to minutes already counted by the daily trigger. Confirm there is no separate entitlement or arrangement to account for, including return to duty, a rostered day off, short rest, work through a meal break, time off in lieu, or an annualised or over-award arrangement. Use 0 or omit where uncertain. |

Saturday, Sunday, public holidays, shiftwork, junior, casual, and part-time coverage require other rules. A rejected scenario returns a status and a null amount. A valid scenario with no daily overtime or a completed week below the threshold returns zero for this calculation alone. This is a scoped calculation against two archived rate schedules. Running it against a later date requires checking for replacement rates. The SQL rounds each positive band amount half-up to cents and sums the rounded lines. That is an explicit pilot calculation convention for fractional hours, pending payroll acceptance.

## Reproduce the evidence

`build_evidence.py` verifies both award editions against the published passage hashes and regenerates the SQL seed from the award tables. Rates take effect based on the **first pay period commencing on or after 1 July** in each seed year. A 2 July 2026 shift is tested under both a period starting 29 June and a period starting 1 July. The former uses the 2025 rates. Run `download_pinned.py` first. [2025 Fair Work Library snapshot](https://library.fairwork.gov.au/award/?krn=MA000002&awardid=1b5dde5d-2150-f011-877b-002248117118#sched_b) · [2026 Fair Work Library snapshot](https://library.fairwork.gov.au/award/?krn=MA000002&awardid=834457e0-20ce-f111-a05a-00224898604d#sched_b)
