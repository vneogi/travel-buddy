# Genie brief: execute consent deletion requests (SPEC-43 Gap 7, server side, no UI)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear or a preflight check fails, stop and report.
Do not widen scope.

Base: `origin/main` at or after `15d00559` (docs PR #485; phone consent gate
#480 merged as `886752c`; consent ledger #472 merged as `56479c1`; migrations
0029 applied to hosted by the owner). CI is the gate. No Windows laptop, no APK,
no phone check, no hosted deploy, no migration, no Flutter, no UI screen.

Owning spec: `docs/specs/SPEC-43-security-privacy-and-data-governance.md`, Gap 7.
Prior brief: `docs/briefs/GENIE_CONSENT_LEDGER_SERVER.md` (scope split: "the
execution of deletion requests" was a later slice; this is that slice).

## 0. Why

A withdrawal today records a `consent_deletion_request` row with
`completed_at` NULL and deletes nothing. The request says "delete rows already
sent", but no code does it. This slice executes those requests on the server:
it deletes the user's sent `signal` rows whose type maps to the withdrawn
purpose, then marks the request completed. Nothing else changes.

Owner decisions this slice relies on (2026-12-02 and 2026-12-03):
- Withdrawal stops new capture immediately (already true).
- Deletion of sent rows is server-side and runs when the request is made.
  If it fails, the request stays pending and is retried on the next withdrawal
  by the same user. There is no scheduler or cron in this slice.
- Location and marketing have no signal types yet. Their requests complete
  with zero rows deleted.

## 1. Behaviour

1. Plan (pure, no I/O): for a purpose, the signal keys are every key in
   `SIGNAL_PURPOSE` (`services/consent.py`, the authority) whose purpose equals
   that purpose. Personalization maps to user_loved, dish_loved, dish_ordered,
   reroute_accepted, reroute_rejected. Analytics maps to arrival_delta.
   Location and marketing map to no keys.
2. Execute (`services/consent_deletion.py`, new): for each pending request
   (`completed_at` NULL) of one user, in `requested_at` order:
   a. delete that user's `signal` rows whose signal type key is in the plan
      for the request's purpose (the delete always filters by `user_id`);
   b. only if (a) succeeded, set `completed_at` to now on the request.
   Stop at the first error. A failed request stays pending, so the next run
   retries it. Running twice is safe: a completed request is never executed
   again, and a repeat delete finds nothing new.
3. Trigger: the withdraw route (`routers/consent_router.py`), after
   `ledger.withdraw(...)` succeeds, calls the executor for the signed-in user.
   Execution errors are logged with the purpose and outcome only, and never
   change the withdraw response. The withdraw response body is unchanged.
   The executor also runs on every later withdraw by that user, which is the
   retry. `GET /api/v1/consent` must not write and must not execute anything.
4. Ledger unchanged: `services/consent_ledger.py` still records the request
   with `completed_at` NULL. Only the executor sets it.
5. Backends, in the style of `services/consent_ledger.py`:
   - `InMemoryDeletionBackend` (tests and local): holds a list of `signal`
     rows (user_id, signal_type_key) and the consent deletion requests.
   - `SupabaseDeletionBackend` over the injected client. It uses only:
     - `signal_type` select (key to signal_type_id, for the plan's keys);
     - `signal` delete filtered by `user_id` and `signal_type_id in (...)`;
     - `consent_deletion_request` select (pending for user) and update
       (`completed_at`).
     Do not select or touch any other table. If the plan has no keys, make no
     `signal` call at all.
   - Module attribute `backend` and `get_deletion_backend()`, selected the same
     way as `get_ledger()` (Supabase when `IS_SUPABASE`, else in memory).

## 2. Build

1. `services/consent_deletion.py` (new): plan, executor, both backends, the
   `DeletionBackend` protocol. Standard library plus `services.consent`.
   ASCII only. No new dependencies.
2. `routers/consent_router.py`: one call to the executor in
   `withdraw_consent`, after a successful ledger withdraw, wrapped so an
   exception is logged and swallowed. No other route change.
3. No migration. No change to `0029_spec43_consent_ledger.sql`, to
   `config/data_rights.py`, to `ERASE_STEPS`, or to `EXPORT_STEPS`.
4. Docs in the same PR: a short note in `docs/specs/SPEC-43-security-privacy-and-data-governance.md`
   under Gap 7 (execution now server-side on withdrawal; retry on next
   withdrawal; no scheduler), and in `docs/specs/SPEC-25-ask-anything.md` only if
   it mentions deletion. No hard-coded test counts in docs.

## 3. Preflight (before you write code)

Read these first, then stop and report if any check fails:
- `tests/test_spec43_consent_ledger.py` and `tests/test_spec43_g7_consent.py`:
  find every assertion on `completed_at` or on the request rows after a
  withdrawal. If an existing test asserts that `completed_at` stays NULL or
  that no signal row is touched after withdraw, that is an expected-value
  change. Stop and report it. Do not change it.
- Confirm the `signal_type` keys seeded in `supabase/migrations/0002_signals_core.sql`
  and later migrations. A plan key that is not seeded is fine (zero rows);
  report the list in your reply.
- Confirm `SIGNAL_PURPOSE` in `services/consent.py` has exactly the thirteen
  keys in section 1, step 1.

## 4. Tests (new file `tests/test_spec43_consent_deletion.py`)

Use the in-memory backend and a fixed clock. The Supabase backend uses a fake
client that records calls. Names are fixed; keep them.

- X1 plan: personalization plan = the five personalization keys; analytics
  plan = arrival_delta; location and marketing plans are empty.
- X2 personalization withdraw deletes only that user's personalization signal
  rows. The user's necessary rows and another user's rows stay.
- X3 analytics withdraw deletes arrival_delta only; personalization rows stay.
- X4 `completed_at` is set only after the delete succeeds. A delete that raises
  leaves the request pending, and the route still returns the same withdraw
  body with status 200.
- X5 a later withdrawal by the same user runs a request left pending by an
  earlier failure. A request for another user is not run.
- X6 running the executor twice: the second run deletes nothing and does not
  change `completed_at` already set.
- X7 a request for user A never deletes rows of user B.
- X8 Supabase backend: `signal` deletes always carry a `user_id` filter; the
  backend calls only `signal_type`, `signal` and `consent_deletion_request`;
  with an empty plan it makes no `signal` call.
- X9 location and marketing withdrawal completes its request with zero deletes.
- X10 logs from withdraw and execution carry no user id and no signal values.

Existing tests in `tests/test_spec43_consent_ledger.py` and
`tests/test_spec43_g7_consent.py` must pass without edits (see preflight).

## 5. R17 sabotage (separate branches off your slice head, one file each)

Each sabotage is one commit on its own branch, branched from the green slice
head, changing one file. Use no literal `true` or `false` operands. Keep every
name you introduce in use, so `flutter analyze` and `ruff` do not add a
warning that stops CI before the tests run. Predict the failing test names
before you push, then report the names CI shows. Do not change a test to match
a prediction.

- `feat/consent-deletion-exec-r17a`: the executor sets `completed_at` before the
  delete. Predicted failing: X4 only.
- `feat/consent-deletion-exec-r17b`: the plan maps personalization to the
  analytics key set. Predicted failing: X2 only.
- `feat/consent-deletion-exec-r17c`: the Supabase `signal` delete drops the
  `user_id` filter. Predicted failing: X7 and X8.
- `feat/consent-deletion-exec-r17d`: the withdraw route runs the executor only
  for the request just created, not for pending ones. Predicted failing: X5 only.

## 6. Stop rules

- No UI, no Flutter, no phone code, no APK, no Flutter install.
- No migration, no change to any applied migration, no hosted deploy.
- No change to the ledger's recorded fields, to erase or export steps, or to
  `GET /api/v1/consent`.
- No scheduler, no cron, no background thread.
- No change to an existing expected value. If one conflicts, stop and report.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. Fix root
  causes.
- ASCII only in new files and docs. No hard-coded test counts in docs.
- Genie pushes branches only. Do not open PRs or merge. The planning agent opens
  PRs and reads CI.

## 7. Done when

- `feat/consent-deletion-exec` is pushed and CI is green on it (the planning
  agent opens the PR).
- The four R17 branches are pushed, each with one commit, and each fails only
  the predicted tests.
- Your reply lists: the feature head SHA, the four sabotage branch names and
  their commit SHAs, the signal_type keys found by preflight, and any stop item
  you hit.
