-- MA000004 holdout: adult full-time non-shift, one continuous same-day paid interval.
-- Rates transcribed from the pinned snapshot, Schedule B.1.3, effective 1 July 2026.
INSERT INTO rate_schedule VALUES (
    '665e7c6c-0fe8-f111-84e9-7c1e52623efc', 'MA000004',
    '11c49ea0ae9de4a03a945d1e0ca68d9179301b43b459e1bfc72e33ff6b14fe02',
    'https://library.fairwork.gov.au/award/?krn=MA000004&awardid=665e7c6c-0fe8-f111-84e9-7c1e52623efc',
    '2026-07-01', '2026-12-01'
);

WITH source(evidence_id, locator, first_block, last_block, anchor) AS (
    VALUES ('ordinary','21.2(a) / Table 10 / full-time (i)','P000727','P000727','#Table_10'),
           ('span','21.2(a) / Table 10 / full-time (ii)','P000727','P000727','#Table_10'),
           ('conditions','21.2(a) / Table 10 / full-time (iii)','P000727','P000727','#Table_10'),
           ('span_weekday','15.1 / Table 2 / Monday to Friday','P000372','P000372','#Table_2'),
           ('span_saturday','15.1 / Table 2 / Saturday','P000373','P000373','#Table_2'),
           ('span_sunday','15.1 / Table 2 / Sunday','P000374','P000374','#Table_2'),
           ('newsagency','15.2(a) / newsagency','P000376','P000376','#_Ref30605251'),
           ('video_shop','15.2(b) / video shop','P000377','P000377','#_Ref30605251'),
           ('extended_trading','15.2(c) / extended trading','P000379','P000379','#_Ref30605251'),
           ('standard_cap','15.4 / nine ordinary hours','P000381','P000381','#_Ref480904524'),
           ('extended_cap','15.5 / one extended ordinary day per week','P000382','P000382','#_Ref480960685'),
           ('weekly_days','15.7(b)–(c) / ordinary days per week','P000421','P000423','#_Ref530134757'),
           ('weekly_rest','15.7(d) / consecutive days off','P000424','P000429','#_Ref518898510'),
           ('sunday_rest','15.8 / employees regularly working Sundays','P000432','P000437','#_Ref461010001'),
           ('one_off_change','15.9(g)–(h) / extra time from a one-off roster change','P000452','P000453','#_Ref75791760'),
           ('first','21.2(c) / Table 11 / Monday to Saturday, first 3 hours','P000738','P000738','#Table_11'),
           ('after','21.2(c) / Table 11 / Monday to Saturday, after 3 hours','P000739','P000739','#Table_11'),
           ('sunday','21.2(c) / Table 11 / Sunday','P000740','P000740','#Table_11')
)
INSERT INTO evidence
SELECT schedule_id, evidence_id, locator, first_block, last_block, anchor
FROM rate_schedule CROSS JOIN source WHERE award_code='MA000004';

CREATE TEMP TABLE retail_rates AS
SELECT column1 AS level, column2 AS block, column3 AS first_cents, column4 AS after_cents, column5 AS sunday_cents
FROM (VALUES (1,'P001313',4172,5562,5562), (2,'P001314',4268,5690,5690),
             (3,'P001315',4334,5778,5778), (4,'P001316',4418,5890,5890),
             (5,'P001317',4599,6132,6132), (6,'P001318',4667,6222,6222),
             (7,'P001319',4901,6534,6534));

INSERT INTO evidence
SELECT schedule_id, 'rate-'||level, 'Schedule B.1.3 / Retail Employee Level '||level, block, block, '#Sched_b'
FROM rate_schedule CROSS JOIN retail_rates WHERE award_code='MA000004';

WITH bands(band_no, from_minute, before_minute, percent, evidence_id) AS (
    VALUES (1,0,180,150,'first'), (2,180,NULL,200,'after'), (3,0,NULL,200,'sunday')
)
INSERT INTO daily_overtime_band
SELECT schedule_id, band_no, from_minute, before_minute, percent, evidence_id
FROM rate_schedule CROSS JOIN bands WHERE award_code='MA000004';

INSERT INTO classification_overtime_rate
SELECT schedule_id, 'Retail Employee Level '||level, band_no,
       CASE band_no WHEN 1 THEN first_cents WHEN 2 THEN after_cents ELSE sunday_cents END,
       'rate-'||level
FROM rate_schedule s JOIN daily_overtime_band USING (schedule_id) CROSS JOIN retail_rates
WHERE s.award_code='MA000004';
DROP TABLE retail_rates;

INSERT INTO policy (schedule_id) SELECT schedule_id FROM rate_schedule WHERE award_code='MA000004';
WITH triggers(kind, evidence_id) AS (
    VALUES ('excess_ordinary','ordinary'), ('outside_span','span'), ('outside_conditions','conditions')
)
INSERT INTO trigger_rule
SELECT schedule_id, 'ordinary', kind, NULL, evidence_id
FROM rate_schedule CROSS JOIN triggers WHERE award_code='MA000004';

WITH spans(day_kind, opens, closes, evidence_id) AS (
    VALUES ('weekday',420,1260,'span_weekday'), ('saturday',420,1080,'span_saturday'),
           ('sunday',540,1080,'span_sunday')
)
INSERT INTO ordinary_span
SELECT schedule_id, day_kind, opens, closes, evidence_id FROM rate_schedule CROSS JOIN spans WHERE award_code='MA000004';

WITH extensions(basis, opens, closes) AS (
    VALUES ('newsagency',300,NULL), ('video_shop',NULL,1440), ('extended_trading',NULL,1380)
)
INSERT INTO ordinary_span_extension
SELECT schedule_id, basis, opens, closes, basis FROM rate_schedule CROSS JOIN extensions WHERE award_code='MA000004';

INSERT INTO ordinary_day_cap
SELECT schedule_id, 540, 660, 'standard_cap', 'extended_cap' FROM rate_schedule WHERE award_code='MA000004';

WITH conditions(condition_key) AS (VALUES ('weekly_days'), ('weekly_rest'), ('sunday_rest'), ('one_off_change'))
INSERT INTO reviewed_roster_condition
SELECT schedule_id, condition_key, condition_key FROM rate_schedule CROSS JOIN conditions WHERE award_code='MA000004';
INSERT INTO rate_context
SELECT schedule_id, 'ordinary', day_kind, CASE WHEN day_kind='sunday' THEN 'sunday' ELSE 'monday_saturday' END
FROM rate_schedule CROSS JOIN calendar_day WHERE award_code='MA000004';
INSERT INTO context_band
SELECT schedule_id, CASE WHEN band_no=3 THEN 'sunday' ELSE 'monday_saturday' END, band_no
FROM rate_schedule JOIN daily_overtime_band USING (schedule_id) WHERE award_code='MA000004';
