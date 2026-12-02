# Genie brief: consent grant ledger, server side (SPEC-43 Gap 7)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after `7cd9250` (trip delete guard, PR #464). CI is the
gate (`postgres-proof` applies every migration in order). Owner Windows `pytest`
allowed. No APK, no phone check, no hosted deploy, no Flutter change. The
migration is owner-gated: do not apply it to hosted Supabase.

Owning spec: `docs/specs/SPEC-43-security-privacy-and-data-governance.md`,
Gap 7 ("behavioral capture has a consent stub, not a policy").

## 0. Why and what the owner decided (2026-12-02)

`services/consent.py` `has_consent` returns False for every optional purpose,
because there is no ledger. Owner decisions:

1. Optional purposes a traveller can grant: `analytics`, `personalization`,
   `location`, `marketing`. `necessary_operation` is always on and is never
   stored. `location` and `marketing` get ledger entries only: no feature uses
   them yet, and this slice adds no GPS or ad code.
2. Grants expire after 12 months, then the traveller is asked again.
3. Withdrawal stops new capture immediately and queues a deletion request for
   sent rows. The server records the withdrawal and the request. Deleting
   unsent rows on the phone is a later Flutter slice, not this one.

Scope split (state it in the PR): this slice is the server ledger, the grant and
withdraw routes, the `has_consent` wiring and the request record. The consent
screen, the phone outbox deletion and the execution of deletion requests are
later briefs.

## 1. Build

1. `config/consent.py` (new): `NOTICE_VERSION = "2026-12-02-1"` (a plain code
   constant; the owner bumps it when the notice text changes, and a grant with an
   older version stops counting). `GRANT_TTL_DAYS = 365`. The optional purpose set
   stays in `services/consent.py` (import it; do not duplicate it).
2. Migration `supabase/migrations/0029_spec43_consent_ledger.sql` (additive,
   owner-gated apply), in the style of 0027 and 0028 (header comment, `IF NOT
   EXISTS`, ENABLE and FORCE RLS, REVOKE from PUBLIC, anon, authenticated, GRANT
   to service_role, no policies for anon or authenticated):

   ```sql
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
   ```

   Enable and force RLS on both tables, revoke, grant to service_role only.
   Add both tables to `config/data_rights.py` with identity `direct_user_id`,
   retention `erase` (use the existing constants; match the closest existing
   entry for a user-keyed table and name it in your report).
3. `services/consent_ledger.py` (new): a `ConsentLedger` protocol with
   `grant`, `withdraw`, `active_grant` (returns the newest grant for the user
   and purpose, or None) and `record_deletion_request`. Two implementations, the
   same pattern as the other services: an in-memory one for tests and a Supabase
   one over an injected client. The Supabase one writes only to the two tables.
4. `services/consent.py`: `has_consent(user_id, purpose)` stays fail-closed.
   - `necessary_operation` still returns True.
   - An optional purpose returns True only when the active grant exists, has
     `withdrawn_at` NULL, `expires_at` after now, and `notice_version` equal to
     `NOTICE_VERSION`. Anything else is False.
   - Read the ledger through the module-level ledger object so one test patch
     covers ingest and derive (the existing rule in this file).
   - Anonymous identities: `has_consent` is False for them, always.
5. Routes in a new `routers/consent_router.py`, registered in `main.py` next to
   the existing routers. Authenticated identity only (reuse `resolve_identity`;
   anonymous returns 403 `consent_requires_account` for grant and withdraw).
   - `GET /api/v1/consent`: the caller's current purposes and state
     (`granted`, `expires_at`, `notice_version_current`). Never a row id or an
     IP.
   - `POST /api/v1/consent/grant` body `{purpose, notice_version, locale}`:
     `purpose` must be an optional purpose (`necessary_operation` is 422);
     `notice_version` must equal `NOTICE_VERSION` (else 409
     `notice_version_stale`); `locale` is 2 to 16 ASCII characters.
   - `POST /api/v1/consent/withdraw` body `{purpose}`: sets `withdrawn_at` on
     the active grant, records one deletion request for that purpose, returns
     200 with the purpose's new state. Withdrawing with no grant is 200 and
     records no request.
   - Extra keys are 422. Error bodies never echo values.
6. Telemetry and logs: the routes log only the purpose and the outcome. Never
   the user id, the notice text, or the locale.

## 2. Tests (new `tests/test_spec43_consent_ledger.py`, in-memory ledger, no network)

- CS1: with no grant, every optional purpose is False (the current behaviour is
  kept). `necessary_operation` is True.
- CS2: after a grant with the current notice version, that purpose is True and
  no other purpose becomes True.
- CS3: a grant with an older `notice_version` is False (the grant row stays).
- CS4: an expired grant (`expires_at` in the past) is False.
- CS5: after withdraw, the purpose is False immediately and one deletion request
  exists for that purpose.
- CS6: a grant for `analytics` does not grant `personalization` (purposes are
  independent).
- CS7: anonymous identity: grant and withdraw return 403, `has_consent` is False.
- CS8: `POST /grant` with `necessary_operation` is 422; a stale notice version is
  409; extra keys are 422.
- CS9: the Supabase implementation's tables are RLS-enabled, forced, revoked and
  granted to service_role only (parse migration 0029, same style as
  `tests/test_spec59_venue_signal.py` VS1).
- CS10: logs and telemetry from the routes contain no user id and no locale
  (capture and assert).

Preflight (report before coding): list every existing test that asserts optional
purposes are denied (for example in `tests/test_spec43_g6*` and the signal ingest
tests). Their expected values must not change, because no test creates a grant.
If one must change, STOP and ask.

## 3. R17 sabotage (separate branches off your slice head, one file each)

- `-r17a`: `has_consent` ignores `expires_at`. Predicted: CS4 only.
- `-r17b`: `withdraw` does not set `withdrawn_at` (keeps the grant active).
  Predicted: CS5 only.
- `-r17c`: `has_consent` ignores `notice_version`. Predicted: CS3 only.
- `-r17d`: the migration drops `FORCE ROW LEVEL SECURITY` for `consent_grant`.
  Predicted: CS9 only.

Avoid literal `true` or `false` operands in sabotage conditions. Report the
actual failing set; do not change a test to match a prediction.

## 4. Stop rules

- Any Flutter change, GPS, ad or sponsored code, or any consent screen: stop.
- Any change to what `necessary_operation` covers: stop.
- Any change to an existing expected value: stop and ask.
- Any real database or network call in tests: stop.
- Applying migration 0029 to hosted Supabase: stop (owner runs it).
- ASCII only in new files (R14); no test counts in docs (R16).

## 5. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight list,
test results, the sabotage results, and the `config/data_rights.py` entries you
chose for the two tables. Do not merge.
