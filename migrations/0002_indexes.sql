-- 0002_indexes.sql — reporting/reconstruction indexes.
-- No unique constraints on mutable facts: append-only means re-stating a fact is legal.

CREATE INDEX IF NOT EXISTS ix_event_type_chokepoint ON event (event_type, chokepoint_id);
CREATE INDEX IF NOT EXISTS ix_event_occurred ON event (occurred_at);
CREATE INDEX IF NOT EXISTS ix_event_reported ON event (first_reported_at);
CREATE INDEX IF NOT EXISTS ix_event_bitemporal ON event (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_source_bitemporal ON source_document (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_entity_name ON entity (canonical_name);
CREATE INDEX IF NOT EXISTS ix_entity_bitemporal ON entity (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_instrument_ticker ON instrument (ticker);
CREATE INDEX IF NOT EXISTS ix_instrument_bitemporal ON instrument (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_price_bar_lookup ON price_bar (instrument_id, ts);
CREATE INDEX IF NOT EXISTS ix_price_bar_bitemporal ON price_bar (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_claim_event ON claim (event_id, claim_type);
CREATE INDEX IF NOT EXISTS ix_claim_bitemporal ON claim (valid_from, valid_to, known_at);
CREATE INDEX IF NOT EXISTS ix_claim_subject ON claim (subject_ref);

CREATE INDEX IF NOT EXISTS ix_edge_from ON exposure_edge (from_ref);
CREATE INDEX IF NOT EXISTS ix_edge_to ON exposure_edge (to_ref);
CREATE INDEX IF NOT EXISTS ix_edge_bitemporal ON exposure_edge (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_event_exposure_event ON event_exposure (event_id);
CREATE INDEX IF NOT EXISTS ix_event_exposure_instrument ON event_exposure (instrument_id);
CREATE INDEX IF NOT EXISTS ix_event_exposure_bitemporal ON event_exposure (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_reaction_event ON reaction (event_id, instrument_id, window_label);
CREATE INDEX IF NOT EXISTS ix_reaction_bitemporal ON reaction (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_analog_target ON analog_link (event_id);
CREATE INDEX IF NOT EXISTS ix_analog_analog ON analog_link (analog_event_id);
CREATE INDEX IF NOT EXISTS ix_analog_bitemporal ON analog_link (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_score_run_group ON score_run (score_run_group_id);
CREATE INDEX IF NOT EXISTS ix_score_run_event ON score_run (event_id);
CREATE INDEX IF NOT EXISTS ix_score_run_bitemporal ON score_run (valid_from, valid_to, known_at);

CREATE INDEX IF NOT EXISTS ix_publication_log_target ON publication_log (target);
