# Genie brief: trip delete coverage guard (test-only, no app behaviour change)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after `f9d7233` (docs PR #462). CI is the gate. Owner
Windows `pytest` allowed. No APK, no phone check, no hosted deploy, no migration,
no change to `services/trip_delete.py` behaviour.

Owning spec: `docs/specs/SPEC-43-security-privacy-and-data-governance.md`
(single-trip delete, 2026-11-29) and `docs/specs/SPEC-16-itinerary-normalisation.md`
(deleting a trip removes its nodes and edges, with no orphans).

## 0. Why

Single-trip delete (PR #410) removes a trip through one ordered plan,
`TRIP_DELETE_STEPS` in `services/trip_delete.py`. Nothing checks that plan
against the schema. A future migration that adds a trip-scoped table (a
`trip_id` column) and forgets to add its step would leave orphan rows after
delete, and no test would fail. The hosted orphan-row check the owner asked for
was a one-off read; this slice makes the check permanent in CI.

Facts (read, not guessed) from `supabase/migrations/*.sql` as of 0028: tables with
a `trip_id` column are `event_log` (0001), `signal` (0002), `trip_party` (0003),
`trip_edge` (0014), `trip_node` (0014), `trip_command` (0025) and `trip_states`
(0001). `party_member` has no `trip_id` column (it is keyed by party), and it is
still a delete step. Every table above is already in `TRIP_DELETE_STEPS`.

## 1. Build (tests only)

New file `tests/test_spec43_trip_delete_coverage.py`. Read the schema from the
migration files on disk; do not connect to any database.

1. Parse every `supabase/migrations/*.sql` file in name order. Track the table
   being created in each `CREATE TABLE IF NOT EXISTS <name> (...)` block (stop at
   the line that starts with `);`). Record a table when a column line starts with
   `trip_id` (ignore SQL comment lines). Use the same approach as the existing
   migration parsers in `tests/` (look for one first and reuse it if it works).
2. Expected: the set of tables with a `trip_id` column equals the set of
   trip-scoped tables that `TRIP_DELETE_STEPS` deletes, minus an explicit
   allowlist `TRIP_DELETE_EXEMPT` (declared in the test file, currently empty).
   Do NOT put the allowlist in `services/`.
3. Do not change any existing test expected value. Do not change
   `TRIP_DELETE_STEPS`.

## 2. Tests (new `tests/test_spec43_trip_delete_coverage.py`)

- TDC1: every table with a `trip_id` column is covered by a delete step (or is in
  `TRIP_DELETE_EXEMPT`). Failure message names the uncovered table.
- TDC2: every step in `TRIP_DELETE_STEPS` is either a table with a `trip_id`
  column, or `party_member` (the one known keyed-by-party table). Failure names
  the unexpected step.
- TDC3: order is children first: `party_member` before `trip_party`,
  `trip_edge` and `trip_node` before `trip_states`, `trip_command` before
  `trip_states`, `signal` and `event_log` before `trip_states`, and
  `trip_states` is the last step.
- TDC4: with a fake in-memory store holding two trips (A and B), `run_trip_delete`
  for A leaves zero rows for A in every step table and leaves every row for B
  untouched. Use the store's own delete callback, so no database is needed.
- TDC5: a step that raises stops the later steps (no row for a later table is
  deleted after the failure). This is the existing contract; pin it here.

Preflight (report before coding): list every existing test file that imports
`services/trip_delete.py` or references `TRIP_DELETE_STEPS`, and confirm none
asserts a value this slice would change. If one does, STOP and ask.

## 3. R17 sabotage (separate branches off your slice head, one file each)

- `-r17a`: remove `"signal"` from `TRIP_DELETE_STEPS`. Predicted: TDC1 only
  (TDC2 and TDC3 must still pass; report if not).
- `-r17b`: move `"trip_states"` before `"trip_node"`. Predicted: TDC3 only.
- `-r17c`: add a fake migration-style line `trip_id TEXT` to a new table in a
  throw-away fixture ONLY in a test temp directory, not in `supabase/migrations/`.
  Predicted: TDC1 only. (Do not commit a fake migration.)
- `-r17d`: make `run_trip_delete` ignore the `user_id` ownership check. Predicted:
  an existing ownership test fails (name it in your report) and TDC4 still passes.

Avoid literal `true` or `false` operands in sabotage conditions. Report the
actual failing set; do not change a test to match a prediction.

## 4. Stop rules

- Any change to `services/`, `routers/`, `supabase/migrations/`, or a Flutter file:
  stop.
- Any connection to a real database or network call: stop.
- Any existing expected value that must change: stop and ask.
- ASCII only in new files (R14); no test counts in docs (R16).

## 5. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight list,
test results and the four sabotage results. Do not merge.
