-- 0001_init.sql — Tremor v1. Append-only, bitemporal.
--
-- Rules encoded here:
--   * Append-only. Corrections are NEW rows carrying supersedes_id. No UPDATE, no DELETE.
--   * Bitemporal: valid_from/valid_to (world time) + known_at (when we learned it).
--   * Every row carries source_ids, pipeline_run_id, license_class.

-- =============================================================================
-- 0000 Foundation
-- =============================================================================

CREATE SEQUENCE IF NOT EXISTS seq_tremor_id START 1;

CREATE TABLE IF NOT EXISTS schema_migration (
    version         VARCHAR PRIMARY KEY,
    applied_at      TIMESTAMP NOT NULL DEFAULT current_timestamp
);

-- Metadata registry for sources. The license_class here is the CLASS OF THE SOURCE.
CREATE TABLE IF NOT EXISTS source_document (
    id              VARCHAR PRIMARY KEY,
    title           VARCHAR NOT NULL,
    publisher       VARCHAR,
    url             VARCHAR,
    retrieved_at    TIMESTAMP NOT NULL,
    -- the source's own terms, before any derivation
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    checksum        VARCHAR,
    pipeline_run_id VARCHAR NOT NULL,
    -- bitemporal
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR
);

-- =============================================================================
-- Pipeline runs
-- =============================================================================

CREATE TABLE IF NOT EXISTS pipeline_run (
    id              VARCHAR PRIMARY KEY,
    step            VARCHAR NOT NULL,          -- e.g. 'ledger_load', 'price_ingest', 'event_study'
    started_at      TIMESTAMP NOT NULL,
    finished_at     TIMESTAMP,
    status          VARCHAR NOT NULL,          -- running | ok | failed
    params_json     VARCHAR,
    pipeline_run_id VARCHAR NOT NULL,          -- self-referential for FK discipline
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    source_ids      VARCHAR[] NOT NULL
);

-- =============================================================================
-- Entities (actors, vessels, military units) — graph is a projection of this
-- =============================================================================

CREATE TABLE IF NOT EXISTS entity (
    id              VARCHAR PRIMARY KEY,
    entity_type     VARCHAR NOT NULL,          -- state_actor | militia | vessel | military_unit
    canonical_name  VARCHAR NOT NULL,
    -- graph node attributes (actor_class, chokepoint_affinity) live here, NOT in the graph
    attributes_json VARCHAR NOT NULL DEFAULT '{}',
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR
);

-- =============================================================================
-- Events (ground truth comes from the Curated Event Ledger)
-- =============================================================================

CREATE TABLE IF NOT EXISTS event (
    id                   VARCHAR PRIMARY KEY,
    event_type           VARCHAR NOT NULL,     -- chokepoint_disruption (allowlisted)
    subtype              VARCHAR NOT NULL,     -- allowlisted
    chokepoint_id        VARCHAR NOT NULL,     -- FK concept -> scope.yaml
    occurred_at          TIMESTAMP,            -- nullable: some events only dated to a window
    occurred_at_precision VARCHAR NOT NULL DEFAULT 'unknown',  -- minute | hour | day | unknown
    first_reported_at    TIMESTAMP NOT NULL,   -- day 0 anchor
    first_reported_precision VARCHAR NOT NULL DEFAULT 'minute',
    is_out_of_slice      BOOLEAN NOT NULL DEFAULT FALSE,  -- sanity checks, never published
    verification_status  VARCHAR NOT NULL,    -- pending | verified | rejected
    campaign_id          VARCHAR,             -- optional grouping, e.g. red_sea_2023_24
    ledger_ref           VARCHAR,             -- path into ledger/events.yaml
    license_class        VARCHAR NOT NULL
                         CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from           TIMESTAMP NOT NULL,
    valid_to             TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at             TIMESTAMP NOT NULL,
    pipeline_run_id      VARCHAR NOT NULL,
    source_ids           VARCHAR[] NOT NULL,
    supersedes_id        VARCHAR
);

-- =============================================================================
-- Instruments + prices
-- =============================================================================

CREATE TABLE IF NOT EXISTS instrument (
    id              VARCHAR PRIMARY KEY,
    ticker          VARCHAR NOT NULL,
    name            VARCHAR NOT NULL,
    asset_class     VARCHAR NOT NULL,
    is_benchmark    BOOLEAN NOT NULL DEFAULT FALSE,
    listing_start   DATE,                       -- verified listing history; NULL = unknown, not guessed
    listing_end     DATE,
    has_gaps        BOOLEAN NOT NULL DEFAULT FALSE,
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR
);

CREATE TABLE IF NOT EXISTS price_bar (
    instrument_id   VARCHAR NOT NULL,
    ts              DATE NOT NULL,              -- daily bars only in v1
    open            DOUBLE,
    high            DOUBLE,
    low             DOUBLE,
    close           DOUBLE,
    adj_close       DOUBLE,
    volume          DOUBLE,
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR,
    PRIMARY KEY (instrument_id, ts, valid_from, known_at)
);

-- =============================================================================
-- Claims (atomic extracted facts + claim lineage)
-- =============================================================================

CREATE TABLE IF NOT EXISTS claim (
    id              VARCHAR PRIMARY KEY,
    event_id        VARCHAR,                    -- nullable: event-independent claims allowed
    claim_type      VARCHAR NOT NULL,           -- e.g. 'vessel_seized', 'route_suspended'
    subject_ref     VARCHAR,                    -- entity id or instrument ticker
    value_json      VARCHAR NOT NULL,
    extractor       VARCHAR NOT NULL,           -- 'llm:claude' | 'rule' | 'human'
    confidence_raw  DOUBLE,                    -- extractor self-report, NOT our published score
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR
);

-- =============================================================================
-- Exposure (curated edges + expanded paths). Channel is a label, not a direction call.
-- =============================================================================

CREATE TABLE IF NOT EXISTS exposure_edge (
    id              VARCHAR PRIMARY KEY,
    from_ref        VARCHAR NOT NULL,          -- chokepoint id, instrument ticker, or entity id
    to_ref          VARCHAR NOT NULL,
    channel         VARCHAR NOT NULL
                    CHECK (channel IN ('route_disruption','supply_outage','freight_rate','safe_haven','input_cost')),
    hop_count       INTEGER NOT NULL DEFAULT 1,
    -- evidence is mandatory: no evidence, no edge
    evidence_ref    VARCHAR NOT NULL,          -- pointer into data/exposure/edges.yaml claim
    evidence_strength DOUBLE NOT NULL DEFAULT 0.0,   -- 0..1, curator-set, versioned
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR
);

CREATE TABLE IF NOT EXISTS event_exposure (
    id              VARCHAR PRIMARY KEY,
    event_id        VARCHAR NOT NULL,
    instrument_id   VARCHAR NOT NULL,
    channel         VARCHAR NOT NULL
                    CHECK (channel IN ('route_disruption','supply_outage','freight_rate','safe_haven','input_cost')),
    path_json       VARCHAR NOT NULL,          -- the ≤3-hop evidence-backed path
    path_hops       INTEGER NOT NULL CHECK (path_hops BETWEEN 1 AND 3),
    edge_ids        VARCHAR[] NOT NULL,
    -- NOTE: deliberately NO expected_direction column. Direction is historical stats only.
    license_class   VARCHAR NOT NULL
                    CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    supersedes_id   VARCHAR
);

-- =============================================================================
-- Reaction (event study output: CAR + t-stat, with sample windows and confounding)
-- =============================================================================

CREATE TABLE IF NOT EXISTS reaction (
    id               VARCHAR PRIMARY KEY,
    event_id         VARCHAR NOT NULL,
    instrument_id    VARCHAR NOT NULL,
    window_label     VARCHAR NOT NULL,          -- '0+1' | '0+5' | '0+20'
    car              DOUBLE NOT NULL,           -- cumulative abnormal return
    car_t_stat       DOUBLE,
    alpha            DOUBLE,                   -- market model a
    beta             DOUBLE,                   -- market model b
    estimation_start DATE NOT NULL,            -- [-250, -30] relative to day 0
    estimation_end   DATE NOT NULL,
    n_estimation_obs INTEGER NOT NULL,
    confounded       BOOLEAN NOT NULL DEFAULT FALSE,
    confound_notes   VARCHAR,
    license_class    VARCHAR NOT NULL
                     CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from       TIMESTAMP NOT NULL,
    valid_to         TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at         TIMESTAMP NOT NULL,
    pipeline_run_id  VARCHAR NOT NULL,
    source_ids       VARCHAR[] NOT NULL,
    supersedes_id    VARCHAR
);

-- =============================================================================
-- Analog links (never a prediction: historical, deterministic, look-ahead safe)
-- =============================================================================

CREATE TABLE IF NOT EXISTS analog_link (
    id                  VARCHAR PRIMARY KEY,
    event_id            VARCHAR NOT NULL,       -- the target event
    analog_event_id     VARCHAR NOT NULL,       -- a PRIOR event only
    similarity          DOUBLE NOT NULL CHECK (similarity BETWEEN 0.0 AND 1.0),
    similarity_json     VARCHAR NOT NULL,       -- per-feature breakdown
    sample_size         INTEGER NOT NULL,
    car_median          DOUBLE,
    car_iqr_low         DOUBLE,
    car_iqr_high        DOUBLE,
    status              VARCHAR NOT NULL,       -- ok | insufficient_data
    license_class       VARCHAR NOT NULL
                        CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from          TIMESTAMP NOT NULL,
    valid_to            TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at            TIMESTAMP NOT NULL,
    pipeline_run_id     VARCHAR NOT NULL,
    source_ids          VARCHAR[] NOT NULL,
    supersedes_id       VARCHAR,
    -- analog must be strictly before target, no look-ahead
    CHECK (analog_event_id <> event_id)
);

-- =============================================================================
-- Score runs (deterministic, versioned; LLM never writes here)
-- =============================================================================

CREATE TABLE IF NOT EXISTS score_run (
    id                    VARCHAR PRIMARY KEY,
    score_run_group_id    VARCHAR NOT NULL,    -- one row per (event, instrument, version-set)
    event_id              VARCHAR,
    instrument_id         VARCHAR,
    severity_version      VARCHAR,             -- 'severity_v0'
    severity_value        DOUBLE CHECK (severity_value BETWEEN 1.0 AND 5.0),  -- ordinal
    event_confidence_version    VARCHAR,        -- 'confidence_v0'
    event_confidence_value     DOUBLE CHECK (event_confidence_value BETWEEN 0.0 AND 1.0),
    exposure_confidence_version VARCHAR,        -- 'confidence_v0' (separate, kept separate)
    exposure_confidence_value  DOUBLE CHECK (exposure_confidence_value BETWEEN 0.0 AND 1.0),
    inputs_json           VARCHAR NOT NULL,     -- deterministic function inputs
    params_hash           VARCHAR NOT NULL,     -- pin the exact scoring params used
    split                 VARCHAR,             -- train | validate | test
    license_class         VARCHAR NOT NULL
                          CHECK (license_class IN ('commercial_ok','research_only','academic_noncommercial')),
    valid_from            TIMESTAMP NOT NULL,
    valid_to              TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at              TIMESTAMP NOT NULL,
    pipeline_run_id       VARCHAR NOT NULL,
    source_ids            VARCHAR[] NOT NULL,
    supersedes_id         VARCHAR
);

-- =============================================================================
-- Publication gate ledger: what we actually released, and its license class.
-- =============================================================================

CREATE TABLE IF NOT EXISTS publication_log (
    id              VARCHAR PRIMARY KEY,
    target          VARCHAR NOT NULL,           -- table + row id published
    license_class   VARCHAR NOT NULL,          -- must be commercial_ok to exist here
    published_at    TIMESTAMP NOT NULL,
    pipeline_run_id VARCHAR NOT NULL,
    valid_from      TIMESTAMP NOT NULL,
    valid_to        TIMESTAMP NOT NULL DEFAULT TIMESTAMP '9999-12-31 00:00:00',
    known_at        TIMESTAMP NOT NULL,
    source_ids      VARCHAR[] NOT NULL,
    -- hard invariant: nothing non-commercial is ever published
    CHECK (license_class = 'commercial_ok')
);
