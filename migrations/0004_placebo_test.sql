-- 0004_placebo_test.sql — placebo CAR percentiles per (event, instrument, window, run).
-- Derived data: rebuildable, append-only, bitemporal, provenance-carrying.

CREATE TABLE IF NOT EXISTS placebo_test (
    id                  VARCHAR PRIMARY KEY,        -- hash of (event_id, instrument_id, window_label, pipeline_run_id)
    event_id            VARCHAR NOT NULL,
    instrument_id       VARCHAR NOT NULL,
    window_label        VARCHAR NOT NULL,
    event_car           DOUBLE,
    percentile          DOUBLE,                     -- 0..100, NULL when insufficient_data
    n_placebos          INTEGER NOT NULL CHECK (n_placebos >= 0),
    n_excluded_sessions INTEGER,
    status              VARCHAR NOT NULL,           -- ok | insufficient_data
    reason              VARCHAR,
    license_class       VARCHAR NOT NULL
                        CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from          TIMESTAMP NOT NULL,
    valid_to            TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at            TIMESTAMP NOT NULL,
    pipeline_run_id     VARCHAR NOT NULL,
    source_ids          VARCHAR[] NOT NULL,
    supersedes_id       VARCHAR
);
