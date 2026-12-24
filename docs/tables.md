# What each table means

This page covers the pay tests. The search file `awards.sqlite` is separate, and [award_database.py](../award_database.py) describes its three tables: `award`, `passage` and `cell`.

The pay tests store award rules as rows in SQLite tables, and one query reads them. All times are minutes and all money is Australian cents. In every table, `schedule_id` says which award edition a row belongs to, and columns ending in `evidence` or `evidence_id` name the clause behind it.

## Shared by every award

| Table | One row says |
|---|---|
| `rate_schedule` | Which award edition applies, and to pay periods starting from which date. |
| `evidence` | Where a rule is printed: clause, passage IDs and link. |
| `daily_overtime_band` | An overtime rate applies between two points in the day's overtime, such as 150% for the first 120 minutes. |
| `classification_overtime_rate` | The published hourly rate for a classification in a band. |
| `classification_rate_basis` | The minimum hourly rate for a classification, used when an allowance must be added first. |

## Read by the shared query

These are defined in [profiles.sql](../pilots/shared_overtime/profiles.sql). They restate each award's rules in one common form.

| Table | One row says |
|---|---|
| `policy` | Which kinds of facts an award needs, and any weekly minimum before overtime is paid. |
| `trigger_rule` | What makes time count as overtime, for a type of roster day. |
| `ordinary_span` | The hours of the day that can be ordinary time, for a type of day. |
| `ordinary_span_extension` | A longer span for some businesses, such as newsagencies. |
| `ordinary_day_cap` | The most ordinary time in one day, and the longer limit for an extended day. |
| `reviewed_roster_condition` | A roster rule that a person must check before the engine uses it. |
| `rate_context` | Which group of rates applies, by roster day and day of the week. |
| `context_band` | Which overtime bands belong to that group. |
| `payment_floor` | The shortest time that must be paid, and which exception test applies. |

## Used by the single-award pilots

These came first and still drive the three single-award examples. `profiles.sql` builds most of the shared rows from them.

| Table | Award | One row says |
|---|---|---|
| `daily_overtime_policy` | Clerks | The daily limit on ordinary hours, and the weekly minimum before overtime is paid. |
| `overtime_trigger` | Fast Food | A trigger for overtime: the daily limit, or time before or after the rostered shift. |
| `overtime_band_context` | Fast Food | Whether a band is for Monday to Saturday, or Sunday. |
| `overtime_minimum_payment` | Fast Food | The minimum payment for separate Sunday overtime. |
| `overtime_eligibility_context` | Hospitality | What counts as overtime on ordinary, rostered-off and accrued-off days. |
| `overtime_context_band` | Hospitality | Whether a band is for weekdays, weekends or rostered days off. |
| `overtime_engagement_minimum` | Hospitality | The minimum payment for work on a day off, with its exceptions. |
