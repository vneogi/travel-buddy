-- =============================================================================
-- Migration: 0028_spec59_venue_signal.sql
-- Description: SPEC-59 -- venue signal table (ratings provisioning, switched off).
--
--   One row per (venue, first-party source): an optional rating (0 to 5, one
--   decimal), an optional review count, the licence reference that permits
--   showing it, and when it was observed. Only first-party sources are
--   allowed ('first_party_curation', 'first_party_users'); no third-party or
--   Google values. No traveller column: the table is a venue aggregate.
--
--   Nothing reads or writes this table yet. config/interests.py sets
--   VENUE_SIGNALS_LIVE = False, and no service or router references it.
--   config/data_rights.py classifies it identity none, retention
--   not_applicable (same shape as venues_rag).
--
--   Privileges follow 0026 and 0027: ENABLE + FORCE RLS, REVOKE ALL from
--   PUBLIC, anon and authenticated, GRANT ALL to service_role. No policies
--   are created for anon or authenticated, so those roles cannot reach the
--   table at all. The FastAPI backend uses service_role (BYPASSRLS).
--
--   Additive only. Owner-gated apply: this file is not applied to the hosted
--   project by the execution agent. The owner applies it after review.
--
-- Depends on: 0027
-- =============================================================================

CREATE TABLE IF NOT EXISTS venue_signal (
    venue_id     UUID NOT NULL REFERENCES venues_rag(venue_id) ON DELETE CASCADE,
    source       TEXT NOT NULL CHECK (source IN ('first_party_curation', 'first_party_users', 'google_places')),
    rating       NUMERIC(2,1) NULL CHECK (rating IS NULL OR (rating >= 0 AND rating <= 5)),
    review_count INTEGER NULL CHECK (review_count IS NULL OR review_count >= 0),
    licence_ref  TEXT NOT NULL CHECK (length(btrim(licence_ref)) > 0),
    observed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (venue_id, source)
);
ALTER TABLE venue_signal ENABLE ROW LEVEL SECURITY;
ALTER TABLE venue_signal FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE venue_signal FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE venue_signal TO service_role;
