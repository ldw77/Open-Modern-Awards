-- One same-day paid interval. Coverage, ordinary hours and allowances are supplied.
WITH
facts AS (
    SELECT :classification AS classification, :work_date AS work_date,
           :pay_period_start AS period_start, :pay_period_end AS period_end,
           :covered_adult_full_time AS covered, :scope_confirmed AS scope_confirmed,
           :public_holiday AS public_holiday, :roster_status AS roster_status,
           :ordinary_minutes_remaining AS ordinary_remaining, :interval_paid_minutes AS interval_minutes,
           :prior_overtime_minutes AS overtime_before, :required_day_off AS required_day_off,
           :normal_roster_started_previous_day AS normal_roster_previous,
           :continuous_from_previous_day AS continuous_previous,
           :all_purpose_allowance_cents_per_hour AS allowance
),
scoped AS (
    SELECT f.*, s.schedule_id, s.source_sha256, s.library_url,
           elig.qualifying_basis, elig.evidence_id AS trigger_evidence,
           p.minimum_minutes, p.evidence_id AS minimum_evidence, p.exception_evidence_id AS exception_evidence,
           basis.minimum_hourly_cents, basis.base_evidence_id, basis.formula_evidence_id,
           CASE
             WHEN f.roster_status = 'rostered_day_off' THEN 'rostered_day_off'
             WHEN strftime('%w', f.work_date) IN ('0','6') THEN 'weekend'
             WHEN f.roster_status = 'ordinary' THEN 'weekday'
           END AS rate_context
    FROM facts AS f
    LEFT JOIN rate_schedule AS s ON s.award_code = 'MA000009' AND s.schedule_id = :edition
         AND f.period_start >= s.period_start_from
         AND (s.period_start_before IS NULL OR f.period_start < s.period_start_before)
    LEFT JOIN overtime_eligibility_context AS elig ON elig.schedule_id = s.schedule_id
         AND elig.roster_status = f.roster_status
    LEFT JOIN overtime_engagement_minimum AS p ON p.schedule_id = s.schedule_id
         AND p.roster_status = f.roster_status
    LEFT JOIN classification_rate_basis AS basis ON basis.schedule_id = s.schedule_id
         AND basis.classification = f.classification
),
qualified AS (
    SELECT s.*,
           CASE WHEN qualifying_basis = 'excess_ordinary' THEN max(0, interval_minutes - ordinary_remaining)
                WHEN qualifying_basis = 'required_day_off' AND required_day_off IS 1 THEN interval_minutes
           END AS worked_ot,
           CASE WHEN normal_roster_previous IS 1 OR continuous_previous IS 1 THEN 1
                WHEN normal_roster_previous IS 0 AND continuous_previous IS 0 THEN 0 END AS minimum_exception,
           CASE
             WHEN classification IS NULL OR work_date IS NULL OR period_start IS NULL OR period_end IS NULL
               OR covered IS NULL OR scope_confirmed IS NULL OR public_holiday IS NULL OR roster_status IS NULL
               OR interval_minutes IS NULL OR overtime_before IS NULL OR allowance IS NULL THEN 'missing_facts'
             WHEN typeof(interval_minutes) <> 'integer' OR interval_minutes <= 0 OR interval_minutes > 1440
               OR typeof(overtime_before) <> 'integer' OR overtime_before < 0
               OR interval_minutes + overtime_before > 1440
               OR typeof(allowance) <> 'integer' OR allowance < 0 OR allowance > 100000000
               OR date(work_date, '+0 days') IS NOT work_date
               OR date(period_start, '+0 days') IS NOT period_start OR date(period_end, '+0 days') IS NOT period_end
               OR work_date NOT BETWEEN period_start AND period_end
               OR roster_status NOT IN ('ordinary', 'rostered_day_off', 'accrued_day_off')
               OR covered NOT IN (0,1) OR scope_confirmed NOT IN (0,1) OR public_holiday NOT IN (0,1)
               THEN 'invalid_facts'
             WHEN covered IS NOT 1 OR scope_confirmed IS NOT 1 OR public_holiday IS NOT 0 THEN 'outside_pilot'
             WHEN schedule_id IS NULL THEN 'no_supported_schedule'
             WHEN qualifying_basis IS NULL THEN 'incomplete_policy'
             WHEN minimum_hourly_cents IS NULL THEN 'unknown_classification'
             WHEN qualifying_basis = 'excess_ordinary' AND ordinary_remaining IS NULL THEN 'missing_ordinary_hours'
             WHEN qualifying_basis = 'excess_ordinary' AND (typeof(ordinary_remaining) <> 'integer'
                  OR ordinary_remaining < 0 OR ordinary_remaining > 1440) THEN 'invalid_facts'
             WHEN qualifying_basis = 'excess_ordinary' AND overtime_before > 0 AND ordinary_remaining > 0
                  THEN 'outside_pilot'
             WHEN qualifying_basis = 'required_day_off' AND required_day_off IS NULL THEN 'missing_day_off_direction'
             WHEN qualifying_basis = 'required_day_off' AND required_day_off NOT IN (0,1) THEN 'invalid_facts'
             WHEN qualifying_basis = 'required_day_off' AND required_day_off IS NOT 1 THEN 'outside_pilot'
             WHEN qualifying_basis = 'required_day_off' AND minimum_minutes IS NULL THEN 'incomplete_policy'
             WHEN qualifying_basis = 'required_day_off' AND (
                  normal_roster_previous NOT IN (0,1) OR continuous_previous NOT IN (0,1)) THEN 'invalid_facts'
             ELSE 'eligible'
           END AS eligibility_status
    FROM scoped AS s
),
outcome AS (
    SELECT q.*,
           CASE
             WHEN eligibility_status <> 'eligible' THEN eligibility_status
             WHEN worked_ot = 0 THEN 'no_pilot_trigger'
             WHEN rate_context IS NULL THEN 'unresolved_rate_context'
             WHEN qualifying_basis = 'required_day_off' AND minimum_exception IS NULL
                  THEN 'missing_prior_day_continuity'
             WHEN qualifying_basis = 'required_day_off' AND minimum_exception = 0 AND overtime_before > 0
                  THEN 'outside_pilot'
             ELSE 'payable'
           END AS status,
           CASE WHEN minimum_exception = 0 AND qualifying_basis = 'required_day_off'
                THEN max(worked_ot, minimum_minutes) ELSE worked_ot END AS payable_minutes
    FROM qualified AS q
),
band_lines AS (
    SELECT o.*, b.band_no, b.percent,
           max(0, min(o.overtime_before + o.payable_minutes,
                      coalesce(b.before_minute, o.overtime_before + o.payable_minutes))
                  - max(o.overtime_before, b.from_minute)) AS minutes,
           r.cents_per_hour AS published_cents, b.evidence_id AS band_evidence, r.evidence_id AS rate_evidence,
           CASE WHEN o.allowance = 0 THEN r.cents_per_hour
                ELSE ((o.minimum_hourly_cents + o.allowance) * b.percent + 50) / 100 END AS cents_per_hour
    FROM outcome AS o
    JOIN overtime_context_band AS x ON x.schedule_id = o.schedule_id AND x.rate_context = o.rate_context
    JOIN daily_overtime_band AS b ON b.schedule_id = x.schedule_id AND b.band_no = x.band_no
    JOIN classification_overtime_rate AS r ON r.schedule_id = b.schedule_id AND r.band_no = b.band_no
         AND r.classification = o.classification
    WHERE o.status = 'payable'
),
priced AS (
    SELECT b.*, (minutes * cents_per_hour + 30) / 60 AS line_cents
    FROM band_lines AS b WHERE minutes > 0
),
totals AS (
    SELECT p.*, sum(minutes) OVER () AS counted_minutes, sum(line_cents) OVER () AS total_cents FROM priced AS p
),
result AS (
    SELECT status, classification, work_date, schedule_id, source_sha256, library_url, roster_status, rate_context,
           worked_ot AS worked_overtime_minutes, payable_minutes, payable_minutes - worked_ot AS minimum_top_up_minutes,
           CASE WHEN qualifying_basis='required_day_off' THEN minimum_exception END AS minimum_exception,
           band_no, minutes, percent, published_cents, cents_per_hour, line_cents, total_cents,
           minimum_hourly_cents, allowance, trigger_evidence, minimum_evidence, exception_evidence,
           band_evidence, rate_evidence, base_evidence_id, formula_evidence_id
    FROM totals WHERE counted_minutes = payable_minutes
    UNION ALL
    SELECT CASE WHEN status = 'payable' THEN 'incomplete_rate_data' ELSE status END,
           classification, work_date, schedule_id, source_sha256, library_url, roster_status, rate_context,
           CASE WHEN eligibility_status = 'eligible' THEN worked_ot END, NULL, NULL, NULL,
           NULL, NULL, NULL, NULL, NULL, NULL, CASE WHEN status = 'no_pilot_trigger' THEN 0 END,
           minimum_hourly_cents, allowance, trigger_evidence, minimum_evidence, exception_evidence,
           NULL, NULL, base_evidence_id, formula_evidence_id
    FROM outcome
    WHERE status <> 'payable'
       OR NOT EXISTS (SELECT 1 FROM totals WHERE counted_minutes = payable_minutes)
)
SELECT z.status, z.classification, z.work_date, z.schedule_id, z.source_sha256,
       z.roster_status, z.rate_context, z.worked_overtime_minutes, z.payable_minutes,
       z.minimum_top_up_minutes, z.minimum_exception, z.band_no, z.minutes, z.percent,
       z.minimum_hourly_cents, z.allowance AS all_purpose_allowance_cents_per_hour,
       z.published_cents AS published_cents_per_hour, z.cents_per_hour, z.line_cents, z.total_cents,
       t.locator AS trigger_clause, t.first_block AS trigger_block, z.library_url || t.anchor AS trigger_url,
       m.locator AS minimum_clause, m.first_block AS minimum_block, z.library_url || m.anchor AS minimum_url,
       e.locator AS exception_clause, e.first_block AS exception_block, z.library_url || e.anchor AS exception_url,
       b.locator AS band_clause, b.first_block AS band_block, z.library_url || b.anchor AS band_url,
       r.locator AS rate_clause, r.first_block AS rate_block, z.library_url || r.anchor AS rate_url,
       p.locator AS base_rate_clause, p.first_block AS base_rate_block, z.library_url || p.anchor AS base_rate_url,
       a.locator AS rate_basis_clause, a.first_block AS basis_first_block, a.last_block AS basis_last_block,
       z.library_url || a.anchor AS rate_basis_url
FROM result AS z
LEFT JOIN evidence AS t ON t.schedule_id = z.schedule_id AND t.evidence_id = z.trigger_evidence
LEFT JOIN evidence AS m ON m.schedule_id = z.schedule_id AND m.evidence_id = z.minimum_evidence
LEFT JOIN evidence AS e ON e.schedule_id = z.schedule_id AND e.evidence_id = z.exception_evidence
LEFT JOIN evidence AS b ON b.schedule_id = z.schedule_id AND b.evidence_id = z.band_evidence
LEFT JOIN evidence AS r ON r.schedule_id = z.schedule_id AND r.evidence_id = z.rate_evidence
LEFT JOIN evidence AS p ON p.schedule_id = z.schedule_id AND p.evidence_id = z.base_evidence_id
LEFT JOIN evidence AS a ON a.schedule_id = z.schedule_id AND a.evidence_id = z.formula_evidence_id
ORDER BY z.band_no;
