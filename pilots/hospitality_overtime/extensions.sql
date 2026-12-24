-- Additive policy tables. The Clerks and Fast Food pilot inputs stay frozen.
CREATE TABLE overtime_eligibility_context (
    schedule_id TEXT NOT NULL,
    roster_status TEXT NOT NULL CHECK (roster_status IN ('ordinary','rostered_day_off','accrued_day_off')),
    qualifying_basis TEXT NOT NULL CHECK (qualifying_basis IN ('excess_ordinary','required_day_off')),
    evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, roster_status),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);

CREATE TABLE overtime_context_band (
    schedule_id TEXT NOT NULL,
    band_no INTEGER NOT NULL,
    rate_context TEXT NOT NULL CHECK (rate_context IN ('weekday','weekend','rostered_day_off')),
    PRIMARY KEY (schedule_id, band_no),
    FOREIGN KEY (schedule_id, band_no) REFERENCES daily_overtime_band(schedule_id, band_no)
);

CREATE TABLE overtime_engagement_minimum (
    schedule_id TEXT NOT NULL,
    roster_status TEXT NOT NULL,
    minimum_minutes INTEGER NOT NULL CHECK (minimum_minutes > 0),
    evidence_id TEXT NOT NULL,
    exception_evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, roster_status),
    FOREIGN KEY (schedule_id, roster_status)
        REFERENCES overtime_eligibility_context(schedule_id, roster_status),
    FOREIGN KEY (schedule_id, evidence_id) REFERENCES evidence(schedule_id, evidence_id),
    FOREIGN KEY (schedule_id, exception_evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);

CREATE TABLE classification_rate_basis (
    schedule_id TEXT NOT NULL,
    classification TEXT NOT NULL,
    minimum_hourly_cents INTEGER NOT NULL CHECK (minimum_hourly_cents > 0),
    base_evidence_id TEXT NOT NULL,
    formula_evidence_id TEXT NOT NULL,
    PRIMARY KEY (schedule_id, classification),
    FOREIGN KEY (schedule_id, base_evidence_id) REFERENCES evidence(schedule_id, evidence_id),
    FOREIGN KEY (schedule_id, formula_evidence_id) REFERENCES evidence(schedule_id, evidence_id)
);
