-- Evaluate one known same-day paid interval. All amounts are integer AUD cents.
WITH
facts AS (
    SELECT :award_code AS award_code, :classification AS classification, :work_date AS work_date,
           :pay_period_start AS period_start, :pay_period_end AS period_end,
           :covered AS covered, :scope_confirmed AS scope_confirmed, :public_holiday AS public_holiday,
           :employer_directed AS employer_directed, :roster_status AS roster,
           :interval_paid_minutes AS duration, :work_start_minute AS start_minute,
           :paid_work_minutes_before AS work_before, :prior_overtime_minutes AS prior_ot,
           :roster_start_minute AS roster_start, :roster_finish_minute AS roster_finish,
           :ordinary_minutes_remaining AS ordinary_remaining, :weekly_overtime_total_minutes AS week_total,
           :adjacent_to_ordinary AS adjacency, :required_day_off AS day_off_directed,
           :normal_roster_started_previous_day AS normal_previous,
           :continuous_from_previous_day AS continuous_previous,
           :all_purpose_allowance_cents_per_hour AS allowance,
           :newsagency AS newsagency, :video_shop AS video_shop, :extended_trading AS extended_trading,
           :ordinary_minutes_worked_before AS ordinary_before, :extended_ordinary_day AS extended_day,
           :roster_condition_intervals AS roster_intervals,
           CASE strftime('%w', :work_date) WHEN '0' THEN 'sunday' WHEN '6' THEN 'saturday'
                ELSE 'weekday' END AS day_kind
),
schedules AS (
    SELECT s.* FROM rate_schedule s JOIN facts f USING (award_code)
    WHERE f.period_start >= s.period_start_from
      AND (s.period_start_before IS NULL OR f.period_start < s.period_start_before)
),
profile AS MATERIALIZED (
    SELECT f.*, s.schedule_id, s.source_sha256, p.clock_roster, p.uses_allowance, p.directed, p.weekdays_only,
           p.weekly_minimum, p.weekly_evidence, d.minute_limit AS total_limit, c.rate_group,
           g.minimum_minutes, g.test AS floor_test, g.evidence_id AS floor_evidence, g.exception_evidence,
           span.opens, span.closes, span.evidence_id AS span_evidence,
           CASE WHEN f.extended_day=1 THEN cap.extended_minutes ELSE cap.standard_minutes END AS day_cap,
           CASE WHEN f.extended_day=1 THEN cap.extended_evidence ELSE cap.standard_evidence END AS cap_evidence,
           basis.minimum_hourly_cents, basis.base_evidence_id, basis.formula_evidence_id,
           CASE WHEN d.minute_limit IS NULL THEN prior_ot ELSE max(0, work_before - d.minute_limit) END AS ot_before,
           CASE WHEN g.test='detached' THEN adjacency
                WHEN g.test='prior_day' AND (normal_previous IS 1 OR continuous_previous IS 1) THEN 1
                WHEN g.test='prior_day' AND normal_previous IS 0 AND continuous_previous IS 0 THEN 0 END AS floor_exception
    FROM facts f
    LEFT JOIN schedules s ON (SELECT count(*) FROM schedules)=1
    LEFT JOIN policy p USING (schedule_id)
    LEFT JOIN trigger_rule d ON d.schedule_id=s.schedule_id AND d.roster=f.roster AND d.kind='daily_total'
    LEFT JOIN rate_context c ON c.schedule_id=s.schedule_id AND c.roster=f.roster AND c.day_kind=f.day_kind
    LEFT JOIN payment_floor g ON g.schedule_id=s.schedule_id AND g.roster=f.roster AND g.day_kind=f.day_kind
    LEFT JOIN ordinary_span span ON span.schedule_id=s.schedule_id AND span.day_kind=f.day_kind
    LEFT JOIN ordinary_day_cap cap ON cap.schedule_id=s.schedule_id
    LEFT JOIN classification_rate_basis basis ON basis.schedule_id=s.schedule_id
        AND basis.classification=f.classification
),
rules AS MATERIALIZED (
    SELECT r.* FROM trigger_rule r JOIN profile p ON r.schedule_id=p.schedule_id AND r.roster=p.roster
),
expanded AS MATERIALIZED (
    SELECT p.*, EXISTS (SELECT 1 FROM rules WHERE kind='outside_span') AS uses_span,
           EXISTS (SELECT 1 FROM rules WHERE kind='outside_conditions') AS uses_roster_conditions
    FROM profile p
),
reviewed AS MATERIALIZED (
    SELECT c.evidence_id, json_extract(j.value,'$.start_minute') AS starts,
           json_extract(j.value,'$.end_minute') AS ends
    FROM expanded p CROSS JOIN json_each(p.roster_intervals) j
    LEFT JOIN reviewed_roster_condition c ON c.schedule_id=p.schedule_id
        AND c.condition_key=json_extract(j.value,'$.condition')
    WHERE p.uses_roster_conditions
),
screened AS MATERIALIZED (
    SELECT p.*,
           CASE
             WHEN classification IS NULL OR work_date IS NULL OR period_start IS NULL OR period_end IS NULL
               OR covered IS NULL OR scope_confirmed IS NULL OR public_holiday IS NULL
               OR duration IS NULL OR roster IS NULL THEN 'missing_facts'
             WHEN typeof(duration)<>'integer' OR duration NOT BETWEEN 1 AND 1440
               OR date(work_date,'+0 days') IS NOT work_date
               OR date(period_start,'+0 days') IS NOT period_start OR date(period_end,'+0 days') IS NOT period_end
               OR work_date NOT BETWEEN period_start AND period_end
               OR roster NOT IN ('ordinary','rostered_day_off','accrued_day_off')
               OR covered NOT IN (0,1) OR scope_confirmed NOT IN (0,1) OR public_holiday NOT IN (0,1)
               THEN 'invalid_facts'
             WHEN covered IS NOT 1 OR scope_confirmed IS NOT 1 OR public_holiday IS NOT 0 THEN 'outside_pilot'
             WHEN schedule_id IS NULL THEN 'no_supported_schedule'
             WHEN p.directed=1 AND employer_directed IS NULL THEN 'missing_facts'
             WHEN p.directed=1 AND employer_directed IS NOT 1 THEN 'outside_pilot'
             WHEN weekdays_only=1 AND day_kind<>'weekday' THEN 'outside_pilot'
             WHEN clock_roster IS NULL THEN 'incomplete_policy'
             WHEN NOT EXISTS (SELECT 1 FROM rules) THEN 'outside_pilot'
             WHEN (clock_roster=1 AND (start_minute IS NULL OR roster_start IS NULL OR roster_finish IS NULL))
               OR ((clock_roster=1 OR total_limit IS NOT NULL) AND work_before IS NULL)
               OR (total_limit IS NULL AND prior_ot IS NULL)
               OR (weekly_minimum IS NOT NULL AND week_total IS NULL)
               OR (uses_allowance=1 AND allowance IS NULL) THEN 'missing_facts'
             WHEN (total_limit IS NULL AND (typeof(prior_ot)<>'integer' OR prior_ot<0 OR prior_ot+duration>1440))
               OR (total_limit IS NOT NULL AND (typeof(work_before)<>'integer' OR work_before<0
                   OR work_before+duration>1440))
               OR (weekly_minimum IS NOT NULL AND (typeof(week_total)<>'integer' OR week_total NOT BETWEEN 0 AND 10080))
               OR (uses_allowance=1 AND (typeof(allowance)<>'integer' OR allowance NOT BETWEEN 0 AND 100000000))
               OR (clock_roster=1 AND (
                   typeof(start_minute)<>'integer' OR typeof(roster_start)<>'integer'
                   OR typeof(roster_finish)<>'integer' OR typeof(work_before)<>'integer'
                   OR start_minute<0 OR start_minute+duration>1440
                   OR roster_start<0 OR roster_finish>1440 OR roster_start>=roster_finish
                   OR work_before NOT BETWEEN prior_ot AND start_minute)) THEN 'invalid_facts'
             WHEN clock_roster=1 AND (SELECT count(*) FROM rules
                  WHERE kind IN ('daily_ordinary','before_roster','after_roster'))<>3 THEN 'incomplete_policy'
             WHEN EXISTS (SELECT 1 FROM rules r WHERE r.kind='daily_ordinary'
                          AND prior_ot<max(0,work_before-r.minute_limit)) THEN 'inconsistent_prior_overtime'
             WHEN NOT EXISTS (SELECT 1 FROM classification_overtime_rate r
                              WHERE r.schedule_id=p.schedule_id AND r.classification=p.classification)
               OR (uses_allowance=1 AND minimum_hourly_cents IS NULL) THEN 'unknown_classification'
             WHEN uses_span AND (opens IS NULL OR (SELECT count(*) FROM ordinary_span_extension e
                     WHERE e.schedule_id=p.schedule_id)<>3) THEN 'incomplete_policy'
             WHEN uses_roster_conditions AND day_cap IS NULL THEN 'incomplete_policy'
             WHEN uses_span AND (start_minute IS NULL OR newsagency IS NULL OR video_shop IS NULL
                     OR extended_trading IS NULL) THEN 'missing_span_facts'
             WHEN uses_roster_conditions AND (ordinary_before IS NULL OR extended_day IS NULL
                     OR roster_intervals IS NULL) THEN 'missing_roster_facts'
             WHEN uses_span AND (typeof(start_minute)<>'integer' OR start_minute<0
                     OR start_minute+duration>1440 OR newsagency NOT IN (0,1) OR video_shop NOT IN (0,1)
                     OR extended_trading NOT IN (0,1)) THEN 'invalid_facts'
             WHEN uses_roster_conditions AND (typeof(ordinary_before)<>'integer' OR ordinary_before<0
                     OR ordinary_before+prior_ot>start_minute OR extended_day NOT IN (0,1)
                     OR EXISTS (SELECT 1 FROM reviewed WHERE evidence_id IS NULL OR starts<start_minute
                                OR ends>start_minute+duration OR ends<=starts)) THEN 'invalid_roster_facts'
             WHEN uses_roster_conditions AND ordinary_before>day_cap THEN 'inconsistent_prior_ordinary'
             WHEN EXISTS (SELECT 1 FROM rules WHERE kind='excess_ordinary') THEN
               CASE WHEN ordinary_remaining IS NULL THEN 'missing_ordinary_hours'
                    WHEN typeof(ordinary_remaining)<>'integer' OR ordinary_remaining NOT BETWEEN 0 AND 1440
                      THEN 'invalid_facts'
                    WHEN NOT uses_span AND prior_ot>0 AND ordinary_remaining>0 THEN 'outside_pilot' ELSE 'eligible' END
             WHEN EXISTS (SELECT 1 FROM rules WHERE kind='required_day_off') THEN
               CASE WHEN day_off_directed IS NULL THEN 'missing_day_off_direction'
                    WHEN day_off_directed NOT IN (0,1) OR normal_previous NOT IN (0,1)
                      OR continuous_previous NOT IN (0,1) THEN 'invalid_facts'
                    WHEN day_off_directed IS NOT 1 THEN 'outside_pilot'
                    WHEN minimum_minutes IS NULL THEN 'incomplete_policy' ELSE 'eligible' END
             ELSE 'eligible'
           END AS screened_status
    FROM expanded p
),
active_extensions AS MATERIALIZED (
    SELECT e.* FROM screened s JOIN ordinary_span_extension e USING (schedule_id)
    WHERE s.uses_span AND s.screened_status='eligible'
      AND CASE e.basis WHEN 'newsagency' THEN s.newsagency WHEN 'video_shop' THEN s.video_shop
                       WHEN 'extended_trading' THEN s.extended_trading END=1
),
span_bounds AS (
    SELECT min(s.opens, coalesce((SELECT min(opens) FROM active_extensions),s.opens))-s.start_minute AS open_offset,
           max(s.closes, coalesce((SELECT max(closes) FROM active_extensions),s.closes))-s.start_minute AS close_offset
    FROM screened s WHERE s.screened_status='eligible' AND s.uses_span
),
clock_ranges AS MATERIALIZED (
    SELECT r.kind, r.evidence_id, s.span_evidence AS basis_evidence, 0 AS lo, min(duration,open_offset) AS hi
    FROM screened s CROSS JOIN span_bounds JOIN rules r ON r.kind='outside_span'
    UNION ALL
    SELECT r.kind, r.evidence_id, s.span_evidence, max(0,close_offset), duration
    FROM screened s CROSS JOIN span_bounds JOIN rules r ON r.kind='outside_span'
    UNION ALL
    SELECT r.kind, r.evidence_id, v.evidence_id, v.starts-s.start_minute, v.ends-s.start_minute
    FROM screened s CROSS JOIN reviewed v JOIN rules r ON r.kind='outside_conditions'
    WHERE s.screened_status='eligible'
),
-- Only minutes that pass the span and reviewed roster checks can consume ordinary hours.
ordinary_cuts AS (
    SELECT 0 AS cut FROM screened WHERE screened_status='eligible' AND uses_span
    UNION SELECT duration FROM screened WHERE screened_status='eligible' AND uses_span
    UNION SELECT lo FROM clock_ranges WHERE hi>lo
    UNION SELECT hi FROM clock_ranges WHERE hi>lo
),
ordinary_segments AS (
    SELECT cut AS lo, lead(cut) OVER (ORDER BY cut) AS hi FROM ordinary_cuts
),
ordinary_progress AS MATERIALIZED (
    SELECT o.*, coalesce(sum(hi-lo) OVER (ORDER BY lo ROWS BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING),0) AS before
    FROM ordinary_segments o WHERE hi>lo
      AND NOT EXISTS (SELECT 1 FROM clock_ranges c WHERE c.lo<=o.lo AND c.hi>o.lo)
),
trigger_ranges AS (
    SELECT r.kind, r.evidence_id, NULL AS basis_evidence,
           max(0, CASE r.kind
             WHEN 'daily_total' THEN r.minute_limit-work_before
             WHEN 'daily_ordinary' THEN CASE WHEN work_before-prior_ot=r.minute_limit THEN 0
                  ELSE max(0,roster_start-start_minute)+r.minute_limit-(work_before-prior_ot) END
             WHEN 'after_roster' THEN roster_finish-start_minute
             WHEN 'excess_ordinary' THEN ordinary_remaining
             ELSE 0 END) AS lo,
           min(duration, CASE
             WHEN r.kind='before_roster' THEN roster_start-start_minute
             WHEN r.kind='daily_ordinary' AND work_before-prior_ot<>r.minute_limit THEN roster_finish-start_minute
             ELSE duration END) AS hi
    FROM screened CROSS JOIN rules r WHERE screened_status='eligible'
      AND r.kind NOT IN ('outside_span','outside_conditions')
      AND (NOT uses_span OR r.kind<>'excess_ordinary')
    UNION ALL
    SELECT kind, evidence_id, basis_evidence, lo, hi FROM clock_ranges
    UNION ALL
    SELECT r.kind, r.evidence_id, NULL, o.lo+max(0,s.ordinary_remaining-o.before), o.hi
    FROM screened s CROSS JOIN ordinary_progress o JOIN rules r ON r.kind='excess_ordinary'
    UNION ALL
    SELECT r.kind, r.evidence_id, s.cap_evidence, o.lo+max(0,s.day_cap-s.ordinary_before-o.before), o.hi
    FROM screened s CROSS JOIN ordinary_progress o JOIN rules r ON r.kind='outside_conditions'
),
matched AS MATERIALIZED (
    SELECT * FROM trigger_ranges WHERE hi>lo
),
cuts AS (
    SELECT lo AS cut FROM matched UNION SELECT hi FROM matched
),
spans AS (
    SELECT cut AS lo, lead(cut) OVER (ORDER BY cut) AS hi FROM cuts
),
worked AS (
    SELECT coalesce(sum(s.hi-s.lo),0) AS worked_ot FROM spans s
    WHERE EXISTS (SELECT 1 FROM matched m WHERE s.lo>=m.lo AND s.lo<m.hi)
),
outcome AS MATERIALIZED (
    SELECT s.*, w.worked_ot,
           CASE
             WHEN screened_status<>'eligible' THEN screened_status
             WHEN weekly_minimum IS NOT NULL AND week_total<ot_before+worked_ot THEN 'inconsistent_weekly_overtime'
             WHEN worked_ot=0 AND total_limit IS NOT NULL THEN 'no_daily_overtime'
             WHEN worked_ot=0 THEN 'no_pilot_trigger'
             WHEN weekly_minimum IS NOT NULL AND week_total<weekly_minimum THEN 'below_weekly_threshold'
             WHEN rate_group IS NULL THEN 'unresolved_rate_context'
             WHEN floor_test='detached' AND adjacency IS NULL THEN 'missing_sunday_adjacency'
             WHEN floor_test='detached' AND adjacency NOT IN (0,1) THEN 'invalid_facts'
             WHEN floor_test='prior_day' AND floor_exception IS NULL THEN 'missing_prior_day_continuity'
             WHEN floor_exception=0 AND (ot_before<>0 OR (floor_test='detached' AND worked_ot<>duration))
               THEN 'outside_pilot'
             ELSE 'payable' END AS status,
           CASE WHEN floor_exception=0 THEN max(worked_ot,minimum_minutes) ELSE worked_ot END AS payable_minutes
    FROM screened s CROSS JOIN worked w
),
bands AS (
    SELECT o.*, b.band_no, b.percent, b.evidence_id AS band_evidence, r.evidence_id AS rate_evidence,
           max(ot_before,b.from_minute) AS lo,
           min(ot_before+payable_minutes,coalesce(b.before_minute,ot_before+payable_minutes)) AS hi,
           CASE WHEN uses_allowance=1 AND allowance>0 THEN ((minimum_hourly_cents+allowance)*b.percent+50)/100
                ELSE r.cents_per_hour END AS cents_per_hour
    FROM outcome o
    JOIN context_band c ON c.schedule_id=o.schedule_id AND c.rate_group=o.rate_group
    JOIN daily_overtime_band b ON b.schedule_id=c.schedule_id AND b.band_no=c.band_no
    JOIN classification_overtime_rate r ON r.schedule_id=b.schedule_id AND r.band_no=b.band_no
                                      AND r.classification=o.classification
    WHERE o.status='payable'
),
priced AS (
    SELECT *, hi-lo AS minutes, ((hi-lo)*cents_per_hour+30)/60 AS line_cents,
           lag(hi,1,ot_before) OVER (ORDER BY lo,band_no) AS previous_end
    FROM bands WHERE hi>lo
),
totals AS MATERIALIZED (
    SELECT *, sum(minutes) OVER () AS counted_minutes, sum(line_cents) OVER () AS total_cents,
           max(lo<>previous_end) OVER () AS broken_coverage
    FROM priced
)
SELECT CASE WHEN o.status='payable' AND t.band_no IS NULL THEN 'incomplete_rate_data' ELSE o.status END AS status,
       o.award_code, o.classification, o.work_date, o.schedule_id, o.source_sha256, o.rate_group,
       CASE WHEN o.screened_status='eligible' THEN o.worked_ot END AS worked_overtime_minutes,
       CASE WHEN t.band_no IS NOT NULL THEN o.payable_minutes END AS payable_minutes,
       CASE WHEN t.band_no IS NOT NULL THEN o.payable_minutes-o.worked_ot END AS minimum_top_up_minutes,
       t.band_no, t.minutes, t.percent, t.cents_per_hour, t.line_cents,
       CASE WHEN o.status IN ('no_pilot_trigger','no_daily_overtime','below_weekly_threshold') THEN 0
            ELSE t.total_cents END AS total_cents,
       t.band_evidence, t.rate_evidence, o.weekly_evidence, o.floor_exception AS minimum_exception_applies,
       (SELECT group_concat(evidence_id) FROM (SELECT DISTINCT evidence_id FROM matched ORDER BY evidence_id))
           AS trigger_evidence,
       (SELECT group_concat(evidence_id) FROM (
           SELECT basis_evidence AS evidence_id FROM matched WHERE basis_evidence IS NOT NULL
           UNION SELECT evidence_id FROM active_extensions
                 WHERE EXISTS (SELECT 1 FROM matched WHERE kind='outside_span')
       )) AS trigger_basis_evidence,
       CASE WHEN o.floor_test='prior_day' OR o.floor_exception=0 THEN o.floor_evidence END AS floor_evidence,
       o.exception_evidence, o.base_evidence_id, o.formula_evidence_id
FROM outcome o
LEFT JOIN totals t ON t.counted_minutes=o.payable_minutes AND t.broken_coverage=0
ORDER BY t.band_no;
