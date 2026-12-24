-- Policy selection, eligibility, rate contexts and minimum payments are separate.
CREATE TABLE policy (
    schedule_id TEXT PRIMARY KEY REFERENCES rate_schedule,
    clock_roster INTEGER NOT NULL DEFAULT 0 CHECK (clock_roster IN (0,1)),
    uses_allowance INTEGER NOT NULL DEFAULT 0 CHECK (uses_allowance IN (0,1)),
    directed INTEGER NOT NULL DEFAULT 0 CHECK (directed IN (0,1)),
    weekdays_only INTEGER NOT NULL DEFAULT 0 CHECK (weekdays_only IN (0,1)),
    weekly_minimum INTEGER CHECK (weekly_minimum > 0),
    weekly_evidence TEXT,
    FOREIGN KEY (schedule_id, weekly_evidence) REFERENCES evidence
);

CREATE TABLE trigger_rule (
    schedule_id TEXT NOT NULL REFERENCES policy,
    roster TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('daily_total','daily_ordinary','before_roster','after_roster',
                                      'excess_ordinary','required_day_off','outside_span','outside_conditions')),
    minute_limit INTEGER,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, roster, kind),
    CHECK (CASE WHEN kind IN ('daily_total','daily_ordinary') THEN coalesce(minute_limit > 0, 0)
                ELSE minute_limit IS NULL END),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence
);

CREATE TABLE ordinary_span (
    schedule_id TEXT NOT NULL REFERENCES policy,
    day_kind TEXT NOT NULL,
    opens INTEGER NOT NULL CHECK (opens >= 0),
    closes INTEGER NOT NULL CHECK (closes > opens AND closes <= 1440),
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, day_kind),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence
);

CREATE TABLE ordinary_span_extension (
    schedule_id TEXT NOT NULL REFERENCES policy,
    basis TEXT NOT NULL CHECK (basis IN ('newsagency','video_shop','extended_trading')),
    opens INTEGER CHECK (opens BETWEEN 0 AND 1439),
    closes INTEGER CHECK (closes BETWEEN 1 AND 1440),
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, basis),
    CHECK (opens IS NOT NULL OR closes IS NOT NULL),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence
);

CREATE TABLE ordinary_day_cap (
    schedule_id TEXT PRIMARY KEY REFERENCES policy,
    standard_minutes INTEGER NOT NULL CHECK (standard_minutes > 0),
    extended_minutes INTEGER NOT NULL CHECK (extended_minutes > standard_minutes),
    standard_evidence TEXT NOT NULL,
    extended_evidence TEXT NOT NULL,
    FOREIGN KEY (schedule_id, standard_evidence) REFERENCES evidence,
    FOREIGN KEY (schedule_id, extended_evidence) REFERENCES evidence
);

CREATE TABLE reviewed_roster_condition (
    schedule_id TEXT NOT NULL REFERENCES policy,
    condition_key TEXT NOT NULL,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, condition_key),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence
);

CREATE TABLE rate_context (
    schedule_id TEXT NOT NULL REFERENCES policy,
    roster TEXT NOT NULL,
    day_kind TEXT NOT NULL CHECK (day_kind IN ('weekday','saturday','sunday')),
    rate_group TEXT NOT NULL,
    PRIMARY KEY (schedule_id, roster, day_kind)
);

CREATE TABLE context_band (
    schedule_id TEXT NOT NULL REFERENCES policy,
    rate_group TEXT NOT NULL,
    band_no INTEGER NOT NULL,
    PRIMARY KEY (schedule_id, rate_group, band_no),
    FOREIGN KEY (schedule_id, band_no) REFERENCES daily_overtime_band
);

CREATE TABLE payment_floor (
    schedule_id TEXT NOT NULL REFERENCES policy,
    roster TEXT NOT NULL,
    day_kind TEXT NOT NULL,
    test TEXT NOT NULL CHECK (test IN ('detached','prior_day')),
    minimum_minutes INTEGER NOT NULL CHECK (minimum_minutes > 0),
    evidence_id TEXT NOT NULL,
    exception_evidence TEXT,
    PRIMARY KEY (schedule_id, roster, day_kind),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence,
    FOREIGN KEY (schedule_id, exception_evidence) REFERENCES evidence
);

CREATE VIEW calendar_day(day_kind) AS VALUES ('weekday'), ('saturday'), ('sunday');

INSERT INTO policy (schedule_id, directed, weekdays_only, weekly_minimum, weekly_evidence)
SELECT schedule_id, 1, 1, weekly_overtime_minimum, threshold_evidence FROM daily_overtime_policy;
INSERT INTO policy (schedule_id, clock_roster)
SELECT DISTINCT schedule_id, 1 FROM overtime_trigger;
INSERT INTO policy (schedule_id, uses_allowance)
SELECT DISTINCT schedule_id, 1 FROM overtime_eligibility_context;

INSERT INTO trigger_rule
SELECT schedule_id, 'ordinary', 'daily_total', daily_ordinary_limit, trigger_evidence
FROM daily_overtime_policy;
INSERT INTO trigger_rule
SELECT schedule_id, 'ordinary', CASE WHEN trigger_kind='daily_limit' THEN 'daily_ordinary' ELSE trigger_kind END,
       minute_limit, evidence_id FROM overtime_trigger;
INSERT INTO trigger_rule
SELECT schedule_id, roster_status, qualifying_basis, NULL, evidence_id FROM overtime_eligibility_context;

INSERT INTO rate_context
SELECT schedule_id, 'ordinary', 'weekday', 'weekday' FROM daily_overtime_policy;
INSERT INTO rate_context
SELECT schedule_id, 'ordinary', day_kind,
       CASE WHEN day_kind='sunday' THEN 'sunday' ELSE 'monday_saturday' END
FROM policy CROSS JOIN calendar_day WHERE clock_roster=1;
INSERT INTO rate_context
SELECT schedule_id, roster_status, day_kind,
       CASE WHEN roster_status='rostered_day_off' THEN 'rostered_day_off'
            WHEN day_kind<>'weekday' THEN 'weekend' ELSE 'weekday' END
FROM overtime_eligibility_context CROSS JOIN calendar_day
WHERE roster_status<>'accrued_day_off' OR day_kind<>'weekday';

INSERT INTO context_band
SELECT b.schedule_id, 'weekday', b.band_no
FROM daily_overtime_band b JOIN daily_overtime_policy p USING (schedule_id);
INSERT INTO context_band
SELECT schedule_id, day_kind, band_no FROM overtime_band_context;
INSERT INTO context_band
SELECT schedule_id, rate_context, band_no FROM overtime_context_band;

INSERT INTO payment_floor
SELECT schedule_id, 'ordinary', day_kind, 'detached', minimum_minutes, evidence_id, NULL
FROM overtime_minimum_payment;
INSERT INTO payment_floor
SELECT schedule_id, roster_status, day_kind, 'prior_day', minimum_minutes, evidence_id, exception_evidence_id
FROM overtime_engagement_minimum CROSS JOIN calendar_day;
