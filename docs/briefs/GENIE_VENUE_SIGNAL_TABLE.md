# Genie brief: venue signal table (ratings provisioning, switched off)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file. Independent
of the Ask briefs; can run in parallel. CI is the gate (the `postgres-proof`
job applies migrations to a real Postgres). Owner Windows `pytest` allowed.
No phone check. No hosted deploy needed. The migration is owner-gated: do not
apply it to the hosted Supabase project; the owner applies it after review.

Owning spec: `docs/specs/SPEC-59-venue-signals.md`.

## 1. Build

1. New `supabase/migrations/0028_spec59_venue_signal.sql`, header comment in
   the style of 0027 (purpose, privileges, additive only, owner-gated apply,
   depends on 0027):

   ```sql
   CREATE TABLE IF NOT EXISTS venue_signal (
       venue_id     UUID NOT NULL REFERENCES venues_rag(venue_id) ON DELETE CASCADE,
       source       TEXT NOT NULL CHECK (source IN ('first_party_curation', 'first_party_users')),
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
   ```

   No traveller column. No policies for anon or authenticated.
2. `config/data_rights.py`: classify `venue_signal` as identity `none`,
   `not_applicable`, reason "Venue signal aggregate; no traveller column."
   (same shape as `venues_rag`).
3. Code flag `VENUE_SIGNALS_LIVE = False` in the existing config package (pick
   the module that holds similar constants; name it in your report). Not an
   environment variable: the deploy command must not change.
4. Nothing else reads or writes `venue_signal`. No service method, no router,
   no Ask change, no Flutter change.

## 2. Tests (new `tests/test_spec59_venue_signal.py`)

- VS1: the migration enables and forces row level security, revokes from
  PUBLIC, anon and authenticated, and grants to service_role.
- VS2: the source CHECK is exactly the two first-party values (no `google`,
  no other source), and `licence_ref` is NOT NULL with the non-blank check.
- VS3: `venue_signal` is in `config/data_rights.py` with identity `none`, and
  the existing data-rights checks still pass.
- VS4: `VENUE_SIGNALS_LIVE` is False, and no file under `services/` or
  `routers/` mentions `venue_signal`.

If `postgres-proof` or the SPEC-43 RLS tests enumerate migrations or tables,
make the new table pass them the same way 0027 does. Report what you changed.

Preflight (report before coding): list tests that enumerate migrations, tables
or data-rights entries. If an existing expected value must change, STOP and
ask.

## 3. R17 sabotage (separate branches off your slice head)

- `-r17a`: drop the FORCE ROW LEVEL SECURITY line. Predicted: VS1 (and any
  existing SPEC-43 RLS test that checks every table; report it).
- `-r17b`: add `'google_places'` to the source CHECK. Predicted: VS2 only.
- `-r17c`: set the flag to a non-False value. Predicted: VS4 only.

Avoid literal `true` or `false` operands in sabotage conditions (in Python
use a value that is not False, for example `VENUE_SIGNALS_LIVE = 1`). Report
the actual failing set.

## 4. Stop rules

- Any reader, writer, UI, Ask or ranking change: stop.
- Any Google or third-party source: stop.
- Any traveller column: stop.
- Applying the migration to hosted Supabase: stop (owner-gated).
- ASCII only in new files (R14); no test counts in docs (R16).

## 5. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight
list, test results and the three sabotage results. Do not merge. After merge
the owner applies 0028 to hosted Supabase when ready.
