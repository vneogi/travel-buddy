# Genie brief: retention dry-run report (SPEC-43 Gap 4, report only)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear or a check fails, stop and report. Do not
widen scope.

Base: `origin/main` at or after `78773438` (docs PR #492; consent deletion
execution #487 merged as `cb5c349`). CI is the gate. No Windows laptop, no APK,
no phone code, no hosted run, no migration, no index, no Flutter.

Owning spec: `docs/specs/SPEC-43-security-privacy-and-data-governance.md`, Gap 4
(retention). Code already on main: `services/data_rights_retention.py` (planner,
`run_retention`, in-memory backend; PR #295) and
`services/data_rights_retention_supabase.py` (Supabase backend; PR #299). Both
are unchanged by this brief.

## 0. Why

The owner approved the retention windows on 2026-11-19 (365-day signals, 24-hour
cache). Nothing can run them: there is no entry point. The owner gate (decided
2026-12-05) allows one narrow step only: a script that reports how many rows
the approved windows WOULD delete. It deletes nothing. A delete entry point, a
scheduler and indexes stay owner-gated and are not in this brief.

## 1. Behaviour

1. New script `scripts/retention_report.py`, in the style of
   `scripts/load_venue_signals.py` (argparse, `main(argv, ...)` returning an
   exit code, a function that builds the client from `TB_SUPABASE_URL` and
   `TB_SUPABASE_KEY`, and `sys.exit(main())` at the bottom).
2. It builds a `SupabaseRetentionBackend` and calls `run_retention` with
   `dry_run` always on. The script has NO flag that turns deletion on. There is
   no `--apply`, no `--delete`, and no other way to pass a non-dry value.
   Passing such a flag is an argparse error (exit code 2).
3. Output: one line per table with the table name, the cutoff, the candidate
   count, the invalid-row count and the line `deleted 0`, then a final line
   `DRY RUN: nothing was deleted.` Counts and times only. It never prints a user
   id, a row id, row text, the URL or the key.
4. Exit codes: 0 on success; 2 for usage errors or when `TB_SUPABASE_URL` or
   `TB_SUPABASE_KEY` is missing (the message names the variables, never their
   values); 1 when the backend raises (print only the backend error code, for
   example `retention_count_failed`).
5. `main` takes an injectable client factory and an injectable clock so tests
   run with no network and a fixed time, as the loader does.
6. Document it in `scripts/README.md` (one short section: what it reports, the
   two env variables, "run by the owner, not by Genie, not on a schedule").
7. `main` must work against the in-memory backend in tests; the production
   path uses Supabase only. No change to `POLICIES`, the windows, or either
   retention module.

## 2. Build

1. `scripts/retention_report.py` (new). ASCII only. Standard library plus the
   existing retention modules. No new dependency.
2. `scripts/README.md`: the short section above.
3. Tests in `tests/test_spec43_retention_report.py` (new). Existing tests must
   pass without edits.
4. No docs claims about counts (R16). No migration. No route. No CI change.

## 3. Preflight (before you write code)

Read and report, stop if any fails:
- `services/data_rights_retention.py` and `services/data_rights_retention_supabase.py`:
  confirm `run_retention(backend, now=, dry_run=, batch_limit=, policies=)` and
  that `SupabaseRetentionBackend(client)` needs only a client.
- `tests/test_spec43_g4_retention_supabase.py`: find its fake Supabase client
  and reuse the pattern. Report if it cannot be reused without editing that file.
- `scripts/load_venue_signals.py`: confirm the `main(argv, ...)` and client
  factory pattern to copy.

## 4. Tests (fixed names, keep them)

Use the in-memory backend, or a fake client that records every call, plus a
fixed clock.

- RP1 report: with expired signal and cache rows seeded, the output shows the
  right candidate count per table and `deleted 0`, and every seeded row is still
  there afterwards.
- RP2 no delete call: a backend whose `delete_expired` raises is used; the script
  still exits 0 and reports, so delete is never called.
- RP3 no delete flag: `--apply` and `--delete` each exit 2 with a usage error.
- RP4 missing env: with `TB_SUPABASE_URL` or `TB_SUPABASE_KEY` unset, exit 2, the
  message names the variables, and no value appears in any output.
- RP5 output hygiene: seeded rows carry sentinel user ids, row ids and text; none
  of them, and no URL or key, appears in the output.
- RP6 Supabase path: through a fake client, the script issues count queries only;
  the fake records no delete.
- RP7 clock: with a fixed clock, the printed cutoffs are exactly 365 days and
  now for the two windows, as `cutoff_for` returns.
- RP8 backend error: a failing count prints only the backend error code and exits
  1.

## 5. R17 sabotage (separate branches off your green slice head, one file each)

One commit per branch, one file changed, no literal `true` or `false` operands.
Keep every new name in use so ruff does not stop CI before the tests run.
Predict the failing test names before you push, then report the names CI shows.
Do not change a test to match a prediction.

- `feat/retention-dry-run-r17a`: the script passes a non-dry value to
  `run_retention`. Predicted failing: RP1 and RP2.
- `feat/retention-dry-run-r17b`: the script accepts an `--apply` flag.
  Predicted failing: RP3 only.
- `feat/retention-dry-run-r17c`: the script prints the row id of the first
  candidate. Predicted failing: RP5 only.
- `feat/retention-dry-run-r17d`: the script exits 0 on a backend error.
  Predicted failing: RP8 only.

## 6. Stop rules

- No delete path of any kind. No scheduler, cron, Cloud Scheduler, Cloud Run job
  or background thread. No route. No admin endpoint.
- No migration, no index, no hosted run. The owner runs the script; Genie never
  runs it against hosted and never sets the hosted env variables.
- No change to `POLICIES`, the windows, `data_rights_retention.py` or
  `data_rights_retention_supabase.py`.
- No change to an existing expected value. If one conflicts, stop and report.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. Fix root
  causes. ASCII only in new files. No hard-coded counts in docs.
- Push guard: before every push, run `git log` and `git ls-remote` on the target
  branch. If a commit appears there that you did not make in this clone, stop and
  report. Do not build on it.
- Branches: backup `wip/retention-dry-run` (push as you go), feature
  `feat/retention-dry-run` (push only when the full suite is green), sabotage
  branches as above. Do not open PRs. Do not merge. The planning agent opens PRs
  and reads CI.

## 7. Done when

- `feat/retention-dry-run` is pushed with `pytest -q`, `ruff check .`,
  `ruff format --check .` and `git diff --check` clean.
- The four R17 branches are pushed, one commit each, each failing only the
  predicted tests.
- Your reply lists: the feature head SHA, the four sabotage branch names with
  commit SHAs, and any stop item you hit.
