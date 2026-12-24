-- Additive extension to ../clerks_overtime/schema.sql.
CREATE TABLE overtime_trigger (
    schedule_id TEXT NOT NULL,
    trigger_kind TEXT NOT NULL CHECK (trigger_kind IN ('daily_limit', 'before_roster', 'after_roster')),
    minute_limit INTEGER,
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, trigger_kind),
    CHECK (
        (trigger_kind = 'daily_limit' AND minute_limit IS NOT NULL AND minute_limit > 0)
        OR (trigger_kind <> 'daily_limit' AND minute_limit IS NULL)
    ),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);

CREATE TABLE overtime_band_context (
    schedule_id TEXT NOT NULL,
    band_no INTEGER NOT NULL,
    day_kind TEXT NOT NULL CHECK (day_kind IN ('monday_saturday', 'sunday')),
    PRIMARY KEY (schedule_id, band_no),
    FOREIGN KEY (schedule_id, band_no) REFERENCES daily_overtime_band(schedule_id, band_no)
);

CREATE TABLE overtime_minimum_payment (
    schedule_id TEXT NOT NULL,
    day_kind TEXT NOT NULL CHECK (day_kind = 'sunday'),
    minimum_minutes INTEGER NOT NULL CHECK (minimum_minutes > 0),
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, day_kind),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);
