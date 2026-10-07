-- 0005_chronology_check.sql — chronological walk diagnostics per (instrument, window, run).
-- Internal diagnostics only: never rendered to end users, never a forecast.

CREATE TABLE IF NOT EXISTS chronology_check (
    id                        VARCHAR PRIMARY KEY,   -- hash of (instrument_id, window_label, pipeline_run_id)
    instrument_id             VARCHAR NOT NULL,
    window_label              VARCHAR NOT NULL,
    n                         INTEGER NOT NULL CHECK (n >= 0),
    mean_absolute_difference  DOUBLE,                -- NULL when insufficient_data
    status                    VARCHAR NOT NULL,      -- ok | insufficient_data
    reason                    VARCHAR,
    license_class             VARCHAR NOT NULL
                              CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from                TIMESTAMP NOT NULL,
    valid_to                  TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at                  TIMESTAMP NOT NULL,
    pipeline_run_id           VARCHAR NOT NULL,
    source_ids                VARCHAR[] NOT NULL,
    supersedes_id             VARCHAR
);
