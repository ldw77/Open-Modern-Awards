-- Bind one completed workweek and one continuous same-day work interval.
-- Amounts are overtime pay for the supplied interval, in integer AUD cents.
WITH
facts AS (
    SELECT :classification AS classification, :work_date AS work_date,
           :pay_period_start AS period_start, :pay_period_end AS period_end,
           :covered_adult_full_time_non_shift AS covered,
           :scope_confirmed AS scope_confirmed,
           :employer_directed AS directed, :public_holiday AS public_holiday,
           :paid_work_minutes_before AS work_before, :interval_paid_minutes AS interval_minutes,
           :weekly_overtime_total_minutes AS week_total
),
matched_schedule AS (
    SELECT s.* FROM rate_schedule AS s CROSS JOIN facts AS f
    WHERE s.award_code = 'MA000002' AND f.period_start >= s.period_start_from
      AND (s.period_start_before IS NULL OR f.period_start < s.period_start_before)
),
scoped AS (
    SELECT f.*, s.schedule_id, s.source_sha256, s.library_url, p.weekly_overtime_minimum,
           max(0, f.work_before - p.daily_ordinary_limit) AS overtime_before,
           max(0, f.work_before + f.interval_minutes - p.daily_ordinary_limit) AS overtime_through,
           t.locator AS trigger_clause, t.first_block AS trigger_first_block,
           t.last_block AS trigger_last_block, s.library_url || t.anchor AS trigger_url,
           w.locator AS threshold_clause, w.first_block AS threshold_block,
           s.library_url || w.anchor AS threshold_url
    FROM facts AS f
    LEFT JOIN matched_schedule AS s ON (SELECT count(*) FROM matched_schedule) = 1
    LEFT JOIN daily_overtime_policy AS p ON p.schedule_id = s.schedule_id
    LEFT JOIN evidence AS t ON t.schedule_id = p.schedule_id AND t.evidence_id = p.trigger_evidence
    LEFT JOIN evidence AS w ON w.schedule_id = p.schedule_id AND w.evidence_id = p.threshold_evidence
),
decided AS (
    SELECT s.*,
           CASE
             WHEN classification IS NULL OR work_date IS NULL OR period_start IS NULL
               OR period_end IS NULL OR covered IS NULL OR scope_confirmed IS NULL
               OR directed IS NULL OR public_holiday IS NULL OR work_before IS NULL
               OR interval_minutes IS NULL OR week_total IS NULL THEN 'missing_facts'
             WHEN typeof(work_before) <> 'integer' OR typeof(interval_minutes) <> 'integer'
               OR typeof(week_total) <> 'integer'
               OR work_before < 0 OR interval_minutes <= 0 OR week_total < 0
               OR work_before + interval_minutes > 1440 OR week_total > 10080
               OR date(work_date, '+0 days') IS NOT work_date
               OR date(period_start, '+0 days') IS NOT period_start
               OR date(period_end, '+0 days') IS NOT period_end
               OR work_date NOT BETWEEN period_start AND period_end THEN 'invalid_facts'
             WHEN covered IS NOT 1 OR scope_confirmed IS NOT 1 OR directed IS NOT 1
               OR public_holiday IS NOT 0 OR strftime('%w', work_date) NOT IN ('1','2','3','4','5')
               THEN 'outside_pilot'
             WHEN schedule_id IS NULL OR weekly_overtime_minimum IS NULL THEN 'no_supported_schedule'
             WHEN NOT EXISTS (
                SELECT 1 FROM classification_overtime_rate AS r
                WHERE r.schedule_id = s.schedule_id AND r.classification = s.classification
             ) THEN 'unknown_classification'
             WHEN week_total < overtime_through THEN 'inconsistent_weekly_overtime'
             WHEN overtime_before = overtime_through THEN 'no_daily_overtime'
             WHEN week_total < weekly_overtime_minimum THEN 'below_weekly_threshold'
             ELSE 'payable'
           END AS status
    FROM scoped AS s
),
bands AS (
    SELECT d.*, b.band_no, b.percent, r.cents_per_hour,
           max(0, min(d.overtime_through, coalesce(b.before_minute, d.overtime_through))
                 - max(d.overtime_before, b.from_minute)) AS minutes,
           r.evidence_id AS rate_evidence_id,
           e.locator AS band_clause, e.first_block AS band_block,
           d.library_url || e.anchor AS band_url
    FROM decided AS d
    JOIN daily_overtime_band AS b ON b.schedule_id = d.schedule_id
    JOIN classification_overtime_rate AS r ON r.schedule_id = b.schedule_id
        AND r.band_no = b.band_no AND r.classification = d.classification
    JOIN evidence AS e ON e.schedule_id = b.schedule_id AND e.evidence_id = b.evidence_id
    WHERE d.status = 'payable'
),
priced AS (
    SELECT b.*, e.locator AS rate_clause, e.first_block AS rate_block,
           b.library_url || e.anchor AS rate_url,
           (minutes * cents_per_hour + 30) / 60 AS line_cents
    FROM bands AS b JOIN evidence AS e ON e.schedule_id = b.schedule_id AND e.evidence_id = b.rate_evidence_id
    WHERE minutes > 0
),
calculated AS (
    SELECT p.*, sum(line_cents) OVER () AS rounded_total,
           sum(minutes) OVER () AS priced_minutes FROM priced AS p
)
SELECT status, classification, work_date, schedule_id, source_sha256,
       band_no, minutes, percent, cents_per_hour, line_cents, rounded_total AS total_cents,
       trigger_clause, trigger_first_block, trigger_last_block, trigger_url,
       threshold_clause, threshold_block, threshold_url,
       band_clause, band_block, band_url, rate_clause, rate_block, rate_url
FROM calculated
WHERE priced_minutes = overtime_through - overtime_before
UNION ALL
SELECT CASE WHEN status = 'payable' THEN 'incomplete_rate_data' ELSE status END,
       classification, work_date, schedule_id, source_sha256,
       NULL, NULL, NULL, NULL, NULL,
       CASE WHEN status IN ('below_weekly_threshold','no_daily_overtime') THEN 0 END,
       trigger_clause, trigger_first_block, trigger_last_block, trigger_url,
       threshold_clause, threshold_block, threshold_url,
       NULL, NULL, NULL, NULL, NULL, NULL
FROM decided
WHERE status <> 'payable'
   OR NOT EXISTS (SELECT 1 FROM calculated WHERE priced_minutes = overtime_through - overtime_before)
ORDER BY band_no;
