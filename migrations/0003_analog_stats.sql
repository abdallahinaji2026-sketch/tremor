-- 0003_analog_stats.sql — persisted analog stats per (event, instrument, window, run).
-- Derived data: rebuildable, append-only, bitemporal, provenance-carrying.

CREATE TABLE IF NOT EXISTS analog_stats (
    id                  VARCHAR PRIMARY KEY,        -- hash of (event_id, instrument_id, window_label, pipeline_run_id)
    event_id            VARCHAR NOT NULL,
    instrument_id       VARCHAR NOT NULL,
    window_label        VARCHAR NOT NULL,
    n                   INTEGER NOT NULL CHECK (n >= 0),
    n_independent       INTEGER,                    -- NULL when cluster data is "not recorded"
    car_median          DOUBLE,
    car_iqr_low         DOUBLE,
    car_iqr_high        DOUBLE,
    status              VARCHAR NOT NULL,           -- ok | insufficient_data
    license_class       VARCHAR NOT NULL
                        CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from          TIMESTAMP NOT NULL,
    valid_to            TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at            TIMESTAMP NOT NULL,
    pipeline_run_id     VARCHAR NOT NULL,
    source_ids          VARCHAR[] NOT NULL,
    supersedes_id       VARCHAR
);
