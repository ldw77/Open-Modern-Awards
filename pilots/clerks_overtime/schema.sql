PRAGMA foreign_keys = ON;

CREATE TABLE rate_schedule (
    schedule_id TEXT PRIMARY KEY,
    award_code TEXT NOT NULL,
    source_sha256 TEXT NOT NULL CHECK (length(source_sha256) = 64),
    library_url TEXT NOT NULL,
    period_start_from TEXT NOT NULL,
    period_start_before TEXT,
    UNIQUE (award_code, period_start_from),
    CHECK (period_start_before IS NULL OR period_start_before > period_start_from)
);

CREATE TABLE evidence (
    schedule_id TEXT NOT NULL REFERENCES rate_schedule(schedule_id),
    evidence_id TEXT NOT NULL,
    locator TEXT NOT NULL,
    first_block TEXT NOT NULL,
    last_block TEXT NOT NULL,
    anchor TEXT NOT NULL CHECK (anchor LIKE '#%'),
    PRIMARY KEY (schedule_id, evidence_id)
);

CREATE TABLE daily_overtime_band (
    schedule_id TEXT NOT NULL,
    band_no INTEGER NOT NULL CHECK (band_no > 0),
    from_minute INTEGER NOT NULL CHECK (from_minute >= 0),
    before_minute INTEGER CHECK (before_minute > from_minute),
    percent INTEGER NOT NULL CHECK (percent > 0),
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, band_no),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);

CREATE TABLE classification_overtime_rate (
    schedule_id TEXT NOT NULL,
    classification TEXT NOT NULL,
    band_no INTEGER NOT NULL,
    cents_per_hour INTEGER NOT NULL CHECK (cents_per_hour > 0),
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, classification, band_no),
    FOREIGN KEY (schedule_id, band_no) REFERENCES daily_overtime_band(schedule_id, band_no),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);

CREATE TABLE daily_overtime_policy (
    schedule_id TEXT PRIMARY KEY REFERENCES rate_schedule(schedule_id),
    daily_ordinary_limit INTEGER NOT NULL CHECK (daily_ordinary_limit > 0),
    weekly_overtime_minimum INTEGER NOT NULL CHECK (weekly_overtime_minimum > 0),
    trigger_evidence TEXT NOT NULL,
    threshold_evidence TEXT NOT NULL,
    FOREIGN KEY (schedule_id, trigger_evidence) REFERENCES evidence(schedule_id, evidence_id),
    FOREIGN KEY (schedule_id, threshold_evidence) REFERENCES evidence(schedule_id, evidence_id)
);
