-- Use v1 screening for scope and pricing inputs, then check every supplied eligibility fact.
clock_screened AS MATERIALIZED (
    SELECT s.*
    FROM screened s LEFT JOIN ordinary_day_cap cap USING (schedule_id)
    WHERE s.screened_status IN ('missing_span_facts','missing_roster_facts','missing_ordinary_hours')
      AND s.uses_span AND s.uses_roster_conditions
      AND typeof(s.start_minute)='integer' AND s.start_minute>=0 AND s.start_minute+s.duration<=1440
      AND (s.newsagency IS NULL OR s.newsagency IN (0,1))
      AND (s.video_shop IS NULL OR s.video_shop IN (0,1))
      AND (s.extended_trading IS NULL OR s.extended_trading IN (0,1))
      AND (s.extended_day IS NULL OR s.extended_day IN (0,1))
      AND (s.ordinary_before IS NULL OR (
          typeof(s.ordinary_before)='integer' AND s.ordinary_before>=0
          AND s.ordinary_before+s.prior_ot<=s.start_minute
          AND s.ordinary_before<=CASE WHEN s.extended_day IS NULL THEN cap.extended_minutes ELSE s.day_cap END
      ))
      AND (s.ordinary_remaining IS NULL OR (
          typeof(s.ordinary_remaining)='integer' AND s.ordinary_remaining BETWEEN 0 AND 1440
      ))
      AND NOT EXISTS (SELECT 1 FROM reviewed r WHERE r.evidence_id IS NULL OR r.starts<s.start_minute
          OR r.ends>s.start_minute+s.duration OR r.ends<=r.starts)
),
verified_span AS (
    SELECT s.start_minute, s.duration, min(s.opens,coalesce(min(e.opens),s.opens)) AS opens,
           max(s.closes,coalesce(max(e.closes),s.closes)) AS closes
    FROM clock_screened s LEFT JOIN ordinary_span_extension e ON e.schedule_id=s.schedule_id
      AND CASE e.basis WHEN 'newsagency' THEN s.newsagency WHEN 'video_shop' THEN s.video_shop
                       WHEN 'extended_trading' THEN s.extended_trading END=1
    WHERE s.newsagency IN (0,1) AND s.video_shop IN (0,1) AND s.extended_trading IN (0,1)
    GROUP BY s.schedule_id
),
clock_ranges AS MATERIALIZED (
    SELECT start_minute AS lo, min(opens,start_minute+duration) AS hi FROM verified_span
    UNION ALL
    SELECT max(closes,start_minute), start_minute+duration FROM verified_span
    UNION ALL
    SELECT r.starts, r.ends FROM reviewed r CROSS JOIN clock_screened
),
-- Every gap begins at the interval start or the end of a qualifying range.
clock_cuts AS (
    SELECT start_minute AS minute FROM clock_screened
    UNION SELECT hi FROM clock_ranges WHERE hi>lo
)
SELECT s.screened_status FROM clock_screened s
WHERE NOT EXISTS (
    SELECT 1 FROM clock_cuts cut WHERE cut.minute<s.start_minute+s.duration AND NOT EXISTS (
        SELECT 1 FROM clock_ranges c WHERE c.lo<=cut.minute AND c.hi>cut.minute
    )
);
