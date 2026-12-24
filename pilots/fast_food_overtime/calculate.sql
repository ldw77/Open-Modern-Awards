-- One continuous paid interval on a local calendar day.
-- Rates, qualifying triggers and minimum-payment evidence come from the seed.
WITH
facts AS (
    SELECT :classification AS classification, :work_date AS work_date,
           :pay_period_start AS period_start, :pay_period_end AS period_end,
           :covered_adult_full_time AS covered, :scope_confirmed AS scope_confirmed,
           :public_holiday AS public_holiday, :work_start_minute AS start_minute,
           :interval_paid_minutes AS interval_minutes, :paid_work_minutes_before AS work_before,
           :prior_overtime_minutes AS overtime_before, :roster_start_minute AS roster_start,
           :roster_finish_minute AS roster_finish, :adjacent_to_ordinary AS adjacent_to_ordinary
),
scoped AS (
    SELECT f.*, f.start_minute + f.interval_minutes AS finish_minute,
           CASE WHEN strftime('%w', f.work_date) = '0' THEN 'sunday' ELSE 'monday_saturday' END AS day_kind,
           s.schedule_id, s.source_sha256, s.library_url,
           d.minute_limit AS daily_limit, d.evidence_id AS daily_evidence,
           b.evidence_id AS before_evidence, a.evidence_id AS after_evidence
    FROM facts AS f
    LEFT JOIN rate_schedule AS s ON s.schedule_id = :edition
         AND s.award_code = 'MA000003' AND f.period_start >= s.period_start_from
         AND (s.period_start_before IS NULL OR f.period_start < s.period_start_before)
    LEFT JOIN overtime_trigger AS d ON d.schedule_id = s.schedule_id AND d.trigger_kind = 'daily_limit'
    LEFT JOIN overtime_trigger AS b ON b.schedule_id = s.schedule_id AND b.trigger_kind = 'before_roster'
    LEFT JOIN overtime_trigger AS a ON a.schedule_id = s.schedule_id AND a.trigger_kind = 'after_roster'
),
screened AS (
    SELECT s.*,
           CASE
             WHEN classification IS NULL OR work_date IS NULL OR period_start IS NULL OR period_end IS NULL
               OR covered IS NULL OR scope_confirmed IS NULL OR public_holiday IS NULL
               OR start_minute IS NULL OR interval_minutes IS NULL OR work_before IS NULL OR overtime_before IS NULL
               OR roster_start IS NULL OR roster_finish IS NULL THEN 'missing_facts'
             WHEN typeof(start_minute) <> 'integer' OR typeof(interval_minutes) <> 'integer'
               OR typeof(work_before) <> 'integer' OR typeof(overtime_before) <> 'integer'
               OR typeof(roster_start) <> 'integer' OR typeof(roster_finish) <> 'integer'
               OR start_minute < 0 OR interval_minutes <= 0 OR finish_minute > 1440
               OR work_before < 0 OR work_before > start_minute
               OR overtime_before < 0 OR overtime_before > work_before
               OR roster_start < 0 OR roster_finish > 1440 OR roster_start >= roster_finish
               OR date(work_date, '+0 days') IS NOT work_date
               OR date(period_start, '+0 days') IS NOT period_start OR date(period_end, '+0 days') IS NOT period_end
               OR work_date NOT BETWEEN period_start AND period_end THEN 'invalid_facts'
             WHEN covered IS NOT 1 OR scope_confirmed IS NOT 1 OR public_holiday IS NOT 0 THEN 'outside_pilot'
             WHEN schedule_id IS NULL THEN 'no_supported_schedule'
             WHEN daily_limit IS NULL OR before_evidence IS NULL OR after_evidence IS NULL THEN 'incomplete_policy'
             WHEN overtime_before < max(0, work_before - daily_limit) THEN 'inconsistent_prior_overtime'
             WHEN NOT EXISTS (SELECT 1 FROM classification_overtime_rate AS r
                               WHERE r.schedule_id = s.schedule_id AND r.classification = s.classification)
               THEN 'unknown_classification'
             ELSE 'eligible'
           END AS screened_status
    FROM scoped AS s
),
trigger_points AS (
    SELECT s.*,
           CASE WHEN work_before - overtime_before = daily_limit THEN start_minute
                ELSE max(start_minute, roster_start) + daily_limit - (work_before - overtime_before)
           END AS daily_cut
    FROM screened AS s
),
cuts AS (
    SELECT start_minute AS cut FROM screened WHERE screened_status = 'eligible'
    UNION SELECT finish_minute FROM screened WHERE screened_status = 'eligible'
    UNION SELECT roster_start FROM screened
        WHERE screened_status = 'eligible' AND roster_start BETWEEN start_minute AND finish_minute
    UNION SELECT roster_finish FROM screened
        WHERE screened_status = 'eligible' AND roster_finish BETWEEN start_minute AND finish_minute
    UNION SELECT daily_cut FROM trigger_points
        WHERE screened_status = 'eligible' AND daily_cut BETWEEN start_minute AND finish_minute
),
spans AS (
    SELECT cut AS lo, lead(cut) OVER (ORDER BY cut) AS hi FROM cuts
),
flags AS (
    SELECT lo, hi, lo < roster_start AS before_roster, lo >= roster_finish AS after_roster,
           lo >= daily_cut AND (lo < roster_finish OR work_before - overtime_before = daily_limit) AS beyond_daily_limit
    FROM spans CROSS JOIN trigger_points
    WHERE hi IS NOT NULL
),
qualifying AS (
    SELECT coalesce(sum(CASE WHEN before_roster OR after_roster OR beyond_daily_limit THEN hi - lo END), 0) AS worked_ot,
           coalesce(max(before_roster), 0) AS before_match,
           coalesce(max(after_roster), 0) AS after_match,
           coalesce(max(beyond_daily_limit), 0) AS daily_match
    FROM flags
),
outcome AS (
    SELECT s.*, q.*,
           CASE
             WHEN screened_status <> 'eligible' THEN screened_status
             WHEN worked_ot = 0 THEN 'no_pilot_trigger'
             WHEN s.day_kind = 'sunday' AND adjacent_to_ordinary IS NULL THEN 'missing_sunday_adjacency'
             WHEN s.day_kind = 'sunday' AND adjacent_to_ordinary NOT IN (0,1) THEN 'invalid_facts'
             WHEN s.day_kind = 'sunday' AND adjacent_to_ordinary = 0 AND (worked_ot <> interval_minutes OR overtime_before <> 0)
               THEN 'outside_pilot'
             WHEN s.day_kind = 'sunday' AND adjacent_to_ordinary = 0 AND m.minimum_minutes IS NULL
               THEN 'incomplete_policy'
             ELSE 'payable'
           END AS status,
           CASE WHEN s.day_kind = 'sunday' AND adjacent_to_ordinary = 0
                THEN max(worked_ot, m.minimum_minutes) ELSE worked_ot END AS payable_minutes,
           CASE WHEN s.day_kind = 'sunday' AND adjacent_to_ordinary = 0
                THEN m.evidence_id END AS minimum_evidence
    FROM screened AS s CROSS JOIN qualifying AS q
    LEFT JOIN overtime_minimum_payment AS m ON m.schedule_id = s.schedule_id AND m.day_kind = s.day_kind
),
band_spans AS (
    SELECT o.*, b.band_no, b.percent, r.cents_per_hour,
           max(0, min(o.overtime_before + o.payable_minutes,
                      coalesce(b.before_minute, o.overtime_before + o.payable_minutes))
                  - max(o.overtime_before, b.from_minute)) AS minutes,
           b.evidence_id AS band_evidence, r.evidence_id AS rate_evidence
    FROM outcome AS o
    JOIN overtime_band_context AS c ON c.schedule_id = o.schedule_id AND c.day_kind = o.day_kind
    JOIN daily_overtime_band AS b ON b.schedule_id = c.schedule_id AND b.band_no = c.band_no
    JOIN classification_overtime_rate AS r ON r.schedule_id = b.schedule_id
         AND r.band_no = b.band_no AND r.classification = o.classification
    WHERE o.status = 'payable'
),
priced AS (
    SELECT b.*, (minutes * cents_per_hour + 30) / 60 AS line_cents
    FROM band_spans AS b WHERE minutes > 0
),
totals AS (
    SELECT p.*, sum(minutes) OVER () AS counted_minutes, sum(line_cents) OVER () AS total_cents FROM priced AS p
),
results AS (
    SELECT status, classification, work_date, schedule_id, source_sha256, library_url,
           worked_ot AS worked_overtime_minutes, payable_minutes,
           payable_minutes - worked_ot AS minimum_top_up_minutes,
           band_no, minutes, percent, cents_per_hour, line_cents, total_cents,
           before_match, after_match, daily_match, before_evidence, after_evidence, daily_evidence,
           minimum_evidence, band_evidence, rate_evidence
    FROM totals WHERE counted_minutes = payable_minutes
    UNION ALL
    SELECT CASE WHEN status = 'payable' THEN 'incomplete_rate_data' ELSE status END,
           classification, work_date, schedule_id, source_sha256, library_url,
           CASE WHEN screened_status = 'eligible' THEN worked_ot END, NULL, NULL,
           NULL, NULL, NULL, NULL, NULL, CASE WHEN status = 'no_pilot_trigger' THEN 0 END,
           before_match, after_match, daily_match, before_evidence, after_evidence, daily_evidence,
           minimum_evidence, NULL, NULL
    FROM outcome
    WHERE status <> 'payable'
       OR NOT EXISTS (SELECT 1 FROM totals WHERE counted_minutes = payable_minutes)
)
SELECT r.status, r.classification, r.work_date, r.schedule_id, r.source_sha256,
       r.worked_overtime_minutes, r.payable_minutes, r.minimum_top_up_minutes,
       r.band_no, r.minutes, r.percent, r.cents_per_hour, r.line_cents, r.total_cents,
       before_rule.locator AS before_roster_clause, before_rule.last_block AS before_roster_block,
       r.library_url || before_rule.anchor AS before_roster_url,
       after_rule.locator AS after_roster_clause, after_rule.last_block AS after_roster_block,
       r.library_url || after_rule.anchor AS after_roster_url,
       daily_rule.locator AS daily_limit_clause, daily_rule.last_block AS daily_limit_block,
       r.library_url || daily_rule.anchor AS daily_limit_url,
       minimum_rule.locator AS minimum_clause, minimum_rule.first_block AS minimum_first_block,
       minimum_rule.last_block AS minimum_last_block, r.library_url || minimum_rule.anchor AS minimum_url,
       band.locator AS band_clause, band.first_block AS band_first_block, band.last_block AS band_last_block,
       r.library_url || band.anchor AS band_url,
       rate.locator AS rate_clause, rate.first_block AS rate_block, r.library_url || rate.anchor AS rate_url
FROM results AS r
LEFT JOIN evidence AS before_rule ON before_rule.schedule_id = r.schedule_id
     AND r.before_match = 1 AND before_rule.evidence_id = r.before_evidence
LEFT JOIN evidence AS after_rule ON after_rule.schedule_id = r.schedule_id
     AND r.after_match = 1 AND after_rule.evidence_id = r.after_evidence
LEFT JOIN evidence AS daily_rule ON daily_rule.schedule_id = r.schedule_id
     AND r.daily_match = 1 AND daily_rule.evidence_id = r.daily_evidence
LEFT JOIN evidence AS minimum_rule ON minimum_rule.schedule_id = r.schedule_id
     AND minimum_rule.evidence_id = r.minimum_evidence
LEFT JOIN evidence AS band ON band.schedule_id = r.schedule_id AND band.evidence_id = r.band_evidence
LEFT JOIN evidence AS rate ON rate.schedule_id = r.schedule_id AND rate.evidence_id = r.rate_evidence
ORDER BY r.band_no;
