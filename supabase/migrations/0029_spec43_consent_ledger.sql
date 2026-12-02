-- =============================================================================
-- Migration: 0029_spec43_consent_ledger.sql
-- Description: SPEC-43 Gap 7 -- consent grant ledger and deletion requests.
--
--   consent_grant: one row per grant of an optional purpose (analytics,
--   personalization, location, marketing). necessary_operation is always on
--   and is never stored. A grant counts only while withdrawn_at is NULL,
--   expires_at is in the future (12 months) and notice_version equals the
--   server's current notice version (config/consent.py).
--
--   consent_deletion_request: one row per withdrawal of a granted purpose,
--   asking for deletion of rows already sent. Executing the request is a
--   later slice; completed_at stays NULL until then.
--
--   Both tables are keyed by the account id (user_id, stripped, non-blank).
--   config/data_rights.py classifies both direct_user_id: erase deletes them
--   and export includes them (account section).
--
--   Privileges follow 0026 to 0028: ENABLE + FORCE RLS, REVOKE ALL from
--   PUBLIC, anon and authenticated, GRANT ALL to service_role. No policies
--   are created for anon or authenticated, so those roles cannot reach the
--   tables at all. The FastAPI backend uses service_role (BYPASSRLS).
--
--   Additive only. Owner-gated apply: this file is not applied to the hosted
--   project by the execution agent. The owner applies it after review.
--
-- Depends on: 0028
-- =============================================================================

CREATE TABLE IF NOT EXISTS consent_grant (
    grant_id      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       TEXT NOT NULL CHECK (length(btrim(user_id)) > 0 AND user_id = btrim(user_id)),
    purpose       TEXT NOT NULL CHECK (purpose IN ('analytics', 'personalization', 'location', 'marketing')),
    notice_version TEXT NOT NULL CHECK (length(btrim(notice_version)) > 0),
    locale        TEXT NOT NULL CHECK (length(btrim(locale)) > 0),
    lawful_basis  TEXT NOT NULL DEFAULT 'consent' CHECK (lawful_basis IN ('consent')),
    granted_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at    TIMESTAMPTZ NOT NULL,
    withdrawn_at  TIMESTAMPTZ NULL
);
CREATE INDEX IF NOT EXISTS idx_consent_grant_user ON consent_grant(user_id, purpose);

CREATE TABLE IF NOT EXISTS consent_deletion_request (
    request_id    UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       TEXT NOT NULL CHECK (length(btrim(user_id)) > 0 AND user_id = btrim(user_id)),
    purpose       TEXT NOT NULL CHECK (purpose IN ('analytics', 'personalization', 'location', 'marketing')),
    requested_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    completed_at  TIMESTAMPTZ NULL
);

ALTER TABLE consent_grant ENABLE ROW LEVEL SECURITY;
ALTER TABLE consent_grant FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE consent_grant FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE consent_grant TO service_role;

ALTER TABLE consent_deletion_request ENABLE ROW LEVEL SECURITY;
ALTER TABLE consent_deletion_request FORCE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE consent_deletion_request FROM PUBLIC, anon, authenticated;
GRANT ALL ON TABLE consent_deletion_request TO service_role;
