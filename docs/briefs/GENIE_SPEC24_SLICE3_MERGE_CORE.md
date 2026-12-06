# Genie brief: SPEC-24 slice 3, identity merge core and an owner-run move script

Read this whole file first. If something conflicts with an older brief or with
`docs/specs/SPEC-24-identity-lifecycle.md` (including the 2026-12-06 owner
amendment, link first), this file wins for slice 3 and you stop and report the
conflict. If something is unclear or a check fails, stop and report. Do not
widen scope.

Base: `origin/main` at or after `2ca5c6f` (slice 2, PR #519). CI is the gate.

> Built as PR #525 (`65d3232`) with two changes given in chat: no `identity_link`
> table (merges are `event_log` rows of type `identity_merged`, unique on
> `merge_id` and on `source_user_id`), and no owner move script (the owner
> abandoned the old Zanzibar trip). Sections below that mention either are
> superseded.

## 0. Why, and what slice 3 is not

Owner decision, 2026-12-06: build the server merge first, with a script the
owner runs to move his own abandoned anonymous identity into his Google-linked
account. The concrete case: the Zanzibar trip `trip_states` row `1ced4061...`
sits under `cc03574e...`, an anonymous identity whose session was destroyed by
Sign Out. No session can prove it any more, so the two-session phone merge
(SPEC-24 decision 5) cannot recover it. The owner, as the operator, can.

Slice 3 builds:
- migration `0030` with an `identity_link` table and a Postgres function
  `merge_identity` that does the whole merge in one transaction,
- a Python service that plans (dry run) and executes the merge through that
  function,
- `scripts/identity_move.py`, owner-run, dry run by default.

Slice 3 does NOT:
- add an HTTP route or wire the merge into `main.py`, a router or a scheduler
  (the two-session phone merge is slice 4),
- change any phone code,
- apply the migration to hosted Supabase (the owner does that),
- run the script against hosted data (the owner does that),
- delete any row, including the source `user_tiers` row (it stays, linked).

## 1. Preflight (read only, before code)

1. Read `config/data_rights.py`. List every table whose identity is
   `direct_user_id`, `via_trip_states` or `via_party`, plus `erase_exempt`
   ones. Report the list. Expected (verify, do not trust): `user_tiers`,
   `trip_states`, `event_log`, `consent_grant`, `consent_deletion_request`,
   `signal` (TEXT `user_id`, no FK), `trip_command` as direct; `trip_node`,
   `trip_edge`, `trip_party`, `party_member` follow the trip;
   `data_rights_tombstone` is erase-exempt.
2. Read migration `0025` (`trip_command`, the advisory-lock RPC) and copy its
   style for the new function: `SECURITY DEFINER`, fixed `search_path`,
   service-role only (`REVOKE ... FROM PUBLIC, anon, authenticated`).
3. Confirm how the phone loads trips that are on the server but not in the
   local database: `mobile/lib/data/repositories.dart` calls `GET /trips`
   (line ~98). Report when it is called (app start, Home refresh, sync). If a
   moved trip would never be fetched, say so; do not change the phone.
4. Read `user_tiers` columns (0001, 0018): `tier_status`,
   `daily_reroute_count`, `max_daily_reroutes`, `last_reset_date`,
   `identity_kind`.

## 2. Build

### 2.1 Migration `supabase/migrations/0030_spec24_identity_link.sql`

- `identity_link`: `merge_id UUID PRIMARY KEY`, `source_user_id TEXT NOT NULL`,
  `target_user_id UUID NOT NULL REFERENCES user_tiers(user_id)`,
  `method TEXT NOT NULL CHECK (method IN ('owner_script', 'two_session'))`,
  `moved JSONB NOT NULL` (per-table row counts), `created_at TIMESTAMPTZ NOT
  NULL DEFAULT now()`, `UNIQUE (source_user_id)` (a source merges once).
  RLS enabled and forced, no policies (service role only).
- `merge_identity(p_source TEXT, p_target UUID, p_merge_id UUID, p_method TEXT)
  RETURNS JSONB`, one transaction:
  1. If a row with `p_merge_id` exists: return its `moved` unchanged
     (idempotent retry). If `p_source` already has a link with a different
     merge id: raise `already_merged`.
  2. Refuse with a clear error code when: source equals target; target has no
     `user_tiers` row; source or target is in `data_rights_tombstone`.
  3. Take an advisory lock on both ids (sorted order) like 0025.
  4. `user_tiers`: target `tier_status` becomes `pro` if either is `pro`;
     `daily_reroute_count` and `max_daily_reroutes` take the maximum of the
     two (SPEC-24 decision 8). Source row stays.
  5. Rewrite `user_id` from source to target in every `direct_user_id` table
     except `user_tiers` (cast for TEXT columns). Trip-child tables follow
     their trip, so they need no rewrite. Count rows per table.
  6. Insert one `event_log` row with event type `identity_merged`, naming both
     ids, under the target (SPEC-24 decision 9). If `event_log` needs a
     `trip_id`, check 0001 and report; do not invent one.
  7. Insert the `identity_link` row with the counts. Return the counts.
- No `DROP`, no `DELETE` of traveller rows, no change to other tables.

### 2.2 Service `services/identity_merge.py`

- `plan(source, target, backend)`: per-table counts of rows that would move,
  read only.
- `execute(source, target, merge_id, method, backend)`: calls the function
  and returns its counts. Maps the function's error codes to a small
  `MergeError(code)`.
- Backends: `InMemoryMergeBackend` (same rules, for tests) and
  `SupabaseMergeBackend` (RPC `merge_identity` with the service-role client;
  reads counts with `select ... count`).
- The table list comes from `config/data_rights.py`, never from a hard-coded
  list in this module.

### 2.3 Script `scripts/identity_move.py` (owner-run)

- `python scripts/identity_move.py --from <uuid> --to <uuid>`: dry run. Prints
  the per-table counts and `DRY RUN: nothing was moved.`
- `--apply --merge-id <uuid>` performs the merge. Without `--merge-id` it
  refuses and prints a fresh UUID to reuse, so a retry is idempotent.
- Safety checks before anything moves (both dry run and apply): using the Auth
  admin API, the source user must be anonymous and the target must be a
  non-anonymous user with a `google` identity. If either check fails, exit 1
  and print only the reason code.
- Env: `TB_SUPABASE_URL`, `TB_SUPABASE_KEY` (service role; the owner sets it in
  the shell). Exit 2 on usage or missing env, exit 1 on a merge or check error
  (prints the code only). Never prints a key, token, email or name; user ids
  only as the owner typed them.

## 3. Tests

- `tests/test_spec24_identity_merge.py` (in-memory):
  - IM1 dry run moves nothing and reports counts per table.
  - IM2 execute moves every direct table's rows to the target; trip children
    follow the trip; counts match.
  - IM3 retry with the same merge id returns the same counts and changes
    nothing.
  - IM4 a second merge of the same source with a new merge id fails
    `already_merged`.
  - IM5 refusals: same id, missing target, tombstoned source or target.
  - IM6 tier and quota take the maximum; the source `user_tiers` row stays.
  - IM7 an `identity_merged` event is recorded under the target.
  - IM8 schema guard: the set of tables the service rewrites equals the
    `direct_user_id` set in `config/data_rights.py` minus `user_tiers`; adding a
    new `direct_user_id` table without handling it fails this test.
- `tests/test_spec24_identity_merge_sql.py` (static): the migration's function
  body names every `direct_user_id` table from the registry (except
  `user_tiers`) and no other traveller table, has no `DROP` and no `DELETE`.
- `tests/test_spec24_identity_move_script.py`: dry run default, `--apply`
  without `--merge-id` refuses, safety checks (source must be anonymous,
  target must be Google-linked), exit codes, no secret or email in output
  (sentinels).
- `tests/test_spec24_identity_merge_pg.py` (real Postgres, same pattern and
  skip rule as `tests/test_spec44_pg_transaction.py`): apply runs the function
  end to end on seeded rows; retry is idempotent; a forced failure mid-merge
  leaves no partial rewrite.
- Guard: the merge module and script are not imported by `main.py`, any
  router, or any scheduler (same style as the retention guard).

Allowed CI change: add `tests/test_spec24_identity_merge_pg.py` to the one
`pytest` line in the `postgres-proof` job in `.github/workflows/test.yml`.
Nothing else in the workflow changes.

Existing tests must pass without edits. If one conflicts (for example a data
rights registry test that needs `identity_link` classified), stop and report
the exact test and the line you would add; do not edit it.

## 4. R17 sabotage (separate branches off the green feature head, one file each)

- `feat/spec24-s3-r17a`: the function skips the `signal` table. Predicted:
  IM8 and the static SQL test.
- `feat/spec24-s3-r17b`: retry with the same merge id runs the rewrite again.
  Predicted: IM3 (and the pg retry test if the job runs it).
- `feat/spec24-s3-r17c`: the script's `--apply` works without `--merge-id`.
  Predicted: the script test for that case only.
- `feat/spec24-s3-r17d`: tier takes the minimum. Predicted: IM6 only.

## 5. Owner steps after merge (not Genie)

1. Apply `0030` in the Supabase SQL editor. Confirm `identity_link` exists
   with RLS enabled and forced, and `merge_identity` exists.
2. With the slice 2 APK, tap "Sign in with Google" on the phone. Then in
   Supabase, Authentication, Users, copy the user id for `vneogi@gmail.com`.
3. Dry run: `python scripts/identity_move.py --from cc03574e-... --to <that id>`.
   Read the counts (expect at least one `trip_states` row).
4. Apply with a merge id, then reopen the app and check Home for the Zanzibar
   trip.

## 6. Push guard and stop rules

- Backup `wip/spec24-s3`; push each working commit. The planning agent opens
  the PR from it. After CI is green, push the same head to `feat/spec24-s3`,
  then the sabotage branches. `git ls-remote` before every push; stop if a
  commit you did not make appears (another run of the same task counts; stop
  and report). No force-push.
- No PRs, no merge. No hosted change, no migration applied anywhere but the
  CI Postgres. No phone code.
- Never print, log or commit a service key, token, email or name. Sentinels
  only in tests.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. ASCII only
  in new files. No hard-coded test counts in docs.

## 7. Done when

- `wip/spec24-s3` is pushed; the PR is green, including `postgres-proof`
  running the new pg test; `feat/spec24-s3` and four sabotage branches are
  pushed.
- Your reply lists: the preflight answers (section 1), the head SHA, files
  changed, any registry or CI change, and the sabotage names and SHAs.
