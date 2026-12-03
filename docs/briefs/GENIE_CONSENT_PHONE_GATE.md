# Genie brief: phone consent gate (SPEC-43 Gap 7, phone side, no UI)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after `258c0c7` (docs PR #478; consent ledger #472
merged as `56479c1`; migration 0029 applied to hosted). CI is the gate. No
Windows laptop, no APK, no phone check, no hosted deploy, no migration, no
server change, no UI screen.

Owning spec: `docs/specs/SPEC-43-security-privacy-and-data-governance.md`, Gap 7.

## 0. Why

The server now has a consent ledger (grant, withdraw, routes live on main; live
on hosted after the next Cloud Run deploy). The phone still drops every optional
signal in `kOptionalSignalTypes` (`mobile/lib/services/signal_service.dart`).
That is safe, but it means the phone can never honour a grant. This slice adds
the phone half of the gate, with no consent screen. Until a screen exists, no
grant is created from the app, so optional signals stay dropped in practice.
That is the intended behaviour for this slice.

Owner decisions (2026-12-02): same four purposes, 12-month grants, withdrawal
stops new capture immediately and deletes unsent rows. Server-side deletion of
sent rows is a later slice; this brief does not change it.

## 1. Behaviour

1. Signal to purpose map (single source): the server map `SIGNAL_PURPOSE` in
   `services/consent.py` is the truth. Copy it to
   `mobile/test/fixtures/consent/signal_purposes.json` (a JSON object, signal
   type to purpose). A Python test (see TP1) fails if the file and the server
   map differ. The Dart code reads its own mapping from a Dart constant that
   the Dart test checks against the same JSON file (see DT1).
2. Consent state (phone, in memory only): a `ConsentState` holding, for each
   optional purpose, `granted` (bool), `expiresAt`, and `noticeVersion`.
   - Starts all-denied (fail closed) on every cold start.
   - Refreshed from `GET /api/v1/consent` after sign-in, on app resume, and
     after any grant or withdraw call. Only when online. A failed or offline
     refresh keeps the last good state for this session; it never grants
     anything new.
   - Sign-out clears it (hook into `SignOutController`).
   - No local database table and no schema change (SQLCipher schema is not
     touched).
3. `SignalService._emitWithResult`: for an optional signal type, queue it only
   when the phone's state says that signal's purpose is `granted`, not expired,
   and the notice version equals the one the phone holds. Otherwise keep the
   existing debug log and return false. Necessary types are unchanged.
   The queue cap and the NEVER-throw contract stay exactly as they are.
4. Withdraw action (no UI; the method only): `ConsentRepository.withdraw(purpose)`
   calls `POST /api/v1/consent/withdraw`, and on success:
   - deletes the unsent outbox rows whose `signal_type` maps to that purpose
     (add `OfflineDatabase.deleteOutboxForPurpose(Set<String> signalTypes)`,
     which deletes only unsent rows);
   - clears that purpose in `ConsentState` immediately, even if the call fails
     (withdrawal blocks new capture first; the server call is retried on the
     next refresh).
   - Sent rows are not touched on the phone. The server records a deletion
     request.
5. Grant call (method only, no UI): `ConsentRepository.grant(purpose, noticeVersion, locale)`
   calls `POST /api/v1/consent/grant` and refreshes state on success. The
   notice version and locale are passed in by the caller; this brief adds no
   text.
6. Anonymous users: the server refuses grant and withdraw with 403
   `consent_requires_account`. The phone treats that as "no grant" and never
   retries grant for an anonymous session. The withdraw action still clears
   local state and deletes unsent rows (no server call needed to stop capture).
7. Logs and telemetry: never log the user id, the notice text, or the locale.
   Log only the purpose and the outcome.

## 2. Build

- `mobile/lib/services/consent_state.dart` (new): pure state class and the
  signal-to-purpose map (Dart constant).
- `mobile/lib/services/consent_repository.dart` (new): grant, withdraw, refresh.
  Injected HTTP client and clock (no real network in tests).
- `mobile/lib/services/signal_service.dart`: the gate in item 3. Keep
  `kOptionalSignalTypes` as the list of optional types; only the check changes.
- `mobile/lib/offline/offline_database.dart`: `deleteOutboxForPurpose` (unsent
  rows only).
- `mobile/lib/features/profile/sign_out_controller.dart`: clear `ConsentState`.
- Wire the objects through the existing Riverpod providers (follow the pattern
  used by `signalServiceProvider`).
- No file under `mobile/lib/features/` except `sign_out_controller.dart`.

## 3. Tests

Python, new `tests/test_spec43_consent_phone_fixture.py`:

- TP1: `mobile/test/fixtures/consent/signal_purposes.json` equals
  `services.consent.SIGNAL_PURPOSE` exactly.

Dart, new `mobile/test/spec43_consent_gate_test.dart` (fake HTTP client, fake
clock, in-memory outbox fake):

- DT1: the Dart signal-to-purpose map equals the JSON fixture.
- DT2: with no state (cold start), every optional signal type is not queued.
- DT3: after a grant for `personalization` (current notice version, not
  expired), `user_loved` and `reroute_accepted` queue; `arrival_delta` (no phone
  emitter, analytics) does not queue unless analytics is granted.
- DT4: a grant with an old notice version does not queue.
- DT5: an expired grant does not queue.
- DT6: necessary types queue with no consent state at all.
- DT7: `withdraw(personalization)` deletes unsent personalization rows, keeps
  sent rows and other purposes' rows, and clears state even when the server
  call fails.
- DT8: sign-out clears state; the next emit is blocked.
- DT9: a 403 `consent_requires_account` on grant leaves state denied and does
  not retry in the same session.
- DT10: a failed refresh keeps the last good state and never grants.
- DT11: logs contain no user id, locale or notice text (capture `debugPrint`).

Preflight (report before coding): list every existing test that emits an
optional signal type, or that checks `kOptionalSignalTypes` or the "not queued"
log. Those expected values must not change. If one must change, STOP and ask.
Also confirm the existing `test/features` pattern for injecting fakes; reuse it.

## 4. R17 sabotage (separate branches off your slice head, one file each)

- `-r17a`: `_emitWithResult` queues optional types when state is all-denied.
  Predicted: DT2 only.
- `-r17b`: ignore `expiresAt` in the gate. Predicted: DT5 only.
- `-r17c`: `withdraw` does not delete unsent rows. Predicted: DT7 only.
- `-r17d`: `signal_purposes.json` gets one entry changed in the Dart map only
  (for example `user_loved` mapped to analytics in Dart). Predicted: DT1 only.

Avoid literal `true` or `false` operands in sabotage conditions. Report the
actual failing set. Do not change a test to match a prediction.

## 5. Stop rules

- Any UI screen, copy, or `mobile/lib/features/` change other than
  `sign_out_controller.dart`: stop.
- Any server, migration, or router change: stop.
- Any change to an existing expected value: stop and ask.
- Any real network call in tests: stop.
- Any local database schema change: stop.
- Dart: no `\$` outside known price strings (R1). ASCII only in new files (R14).
  No test counts in docs (R16).

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, the preflight list,
test results and the four sabotage results. Do not merge. No APK is needed for
this slice; phone testing waits for the consent screen slice.
