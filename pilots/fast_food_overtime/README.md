# Fast Food Award overtime pilot

This pilot loads the same SQLite schema as [Clerks](../clerks_overtime/README.md), applies three additive tables, and runs a Fast Food query against the pinned MA000003 snapshot. It prices one continuous interval for an adult full-time employee in one of the four published adult classifications. [Official Fast Food Award](https://awards.fairwork.gov.au/MA000003.html)

## What changed in SQLite

| Area | Reused from Clerks | Fast Food change |
|---|---|---|
| Schedule and provenance | Version checksum, Library URL, dated rate selection, block-level evidence. | The rate schedule now has an award code. Uniqueness is by award **and** effective pay-period date, so both awards can have a schedule starting on 1 July 2026 in the same database. Clerks selects its own award explicitly. |
| Eligibility | Source evidence and a query that rejects missing facts. | Added `overtime_trigger` for three independent full-time triggers under clause 20.2. They cover work above **11 ordinary hours**, before rostered start, and after rostered finish. Overlapping triggers count a minute once. The Clerks half-hour weekly payment gate remains in the Clerks policy alone. |
| Rates | Band boundaries, published rates in integer cents, and line-by-line calculation. | Added `overtime_band_context` so Monday–Saturday has the usual two bands and Sunday has its own band. Monday–Saturday band progression starts afresh each day. |
| Minimum payment | The same rate table and rounding convention. | Added `overtime_minimum_payment` so Sunday can pay four hours for a shorter qualifying interval where the overtime is separate from ordinary hours. The result reports worked, payable, and top-up minutes separately. |

The old Clerks policy and its existing rate and evidence tables remain usable. The pilots build fresh in-memory databases. A previously persisted copy of the original schema would need its rate-schedule key migrated before loading this seed. A test loads both seeds into one database and verifies both results. [Schema extensions](extensions.sql) · [Fast Food query](calculate.sql)

A further semantic difference is **time off instead of pay**. Fast Food makes it equivalent to the overtime payment, and its example turns two hours at 150% into three hours off. Clerks credits the same duration as the overtime worked. That needs a separate policy if time off is added later. [Fast Food clause 20.7](https://library.fairwork.gov.au/award/?krn=MA000003&awardid=f670745a-0fe8-f111-84e9-7c1e52623efc#_Toc246407145) · [Clerks clause 23](https://library.fairwork.gov.au/award/?krn=MA000002&awardid=834457e0-20ce-f111-a05a-00224898604d#_Ref20400481)

## Run

From the repository root on Windows:

```powershell
$env:PYTHONUTF8 = '1'
py pilots/fast_food_overtime/run.py
py -m unittest discover -s pilots/fast_food_overtime -p test_fast_food.py -v
```

Use `python3` on Linux. No model calls are required. To supply another scenario, run `run.py --input scenario.json` with the fields shown in `SAMPLE`.

| Scenario | Worked overtime | Payable overtime | Result |
|---|---:|---:|---:|
| Level 1, 150 minutes after Friday rostered finish | 150 min | 150 min | **$111.25** |
| Level 1, one Sunday hour separate from ordinary hours | 60 min | 240 min | **$222.48** |
| Level 1, one Sunday hour immediately after ordinary hours | 60 min | 60 min | **$55.62** |

The Friday example prices 120 minutes at $41.72 per hour and 30 minutes at $55.62 per hour. Outputs give the edition, checksum, triggering clause, applicable minimum where relevant, band and rate references, and exact block IDs. The total is repeated on each band row and should be read once. [Full-time triggers](https://library.fairwork.gov.au/award/?krn=MA000003&awardid=f670745a-0fe8-f111-84e9-7c1e52623efc#_Ref54786951) · [Sunday minimum](https://library.fairwork.gov.au/award/?krn=MA000003&awardid=f670745a-0fe8-f111-84e9-7c1e52623efc#_Ref51748913) · [Table 5](https://library.fairwork.gov.au/award/?krn=MA000003&awardid=f670745a-0fe8-f111-84e9-7c1e52623efc#_Ref51249337) · [Schedule A](https://library.fairwork.gov.au/award/?krn=MA000003&awardid=f670745a-0fe8-f111-84e9-7c1e52623efc#Sched_A)

## Inputs and limits

- Supply the exact Schedule A.1.2 classification, local work date, actual pay period, and confirmed adult full-time award coverage. Only the pinned rate schedule applying from the first pay period starting on or after 1 July 2026 is loaded. Check for replacement rates before using later dates.
- Supply a single continuous, paid interval and one applicable roster window, with clock times in minutes after local midnight. Supply all paid work minutes and overtime minutes already worked that day. The daily trigger counts ordinary minutes, so prior overtime is subtracted. Use zero prior overtime on a fresh day.
- Confirm the scope only when none of the unimplemented rules affects the interval. This includes the weekly and four-week limits, rostered days limits, other ordinary-hours limits, public or substituted holidays, time off in lieu, and other remuneration arrangements. Employer reasonableness, breaks, and award coverage require a separate assessment.
- For detached Sunday overtime, supply one complete overtime engagement. If any overtime was already worked that day or the supplied interval mixes ordinary time and detached overtime, the pilot declines to price the minimum. Supply the adjacency fact on Sunday. The pilot uses the stated per-band rounding convention from Clerks.
- Missing or unsupported facts return a status with a null amount. The `no_pilot_trigger` status represents zero under the evaluated triggers alone. This is a rules-engine pilot, with work patterns and employment facts supplied by the caller.

`build_fast_food.py` verifies the downloaded edition against the published passage hashes and rebuilds the SQL seed. Run `download_pinned.py` first.
