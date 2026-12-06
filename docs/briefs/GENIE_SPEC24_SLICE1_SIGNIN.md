# Genie brief: SPEC-24 slice 1, Google sign-in plumbing (behind a flag, no merge)

Read this whole file first. If something conflicts with an older brief or with
`docs/specs/SPEC-24-identity-lifecycle.md`, this file wins for slice 1 and you
stop and report the conflict. If something is unclear or a check fails, stop and
report. Do not widen scope.

Base: `origin/main` (at or after the merge of PR #504, the Sign Out hide). CI is
the gate. Do not install Flutter locally without the owner's approval; `flutter
test` runs in CI.

## 0. Why, and what slice 1 is not

SPEC-24 (`docs/specs/SPEC-24-identity-lifecycle.md`) is the account build. The
owner decided on 2026-12-06: Google sign-in first, Apple later, and the owner
does the Google OAuth setup in Supabase.

Slice 1 adds the sign-in plumbing with the entry point hidden. It does NOT:
- merge anonymous data into an account (slice 2, after the owner decides the
  merge rules; see section 6, the open question),
- move, delete or rewrite any `trip_states`, `event_log`, `signal` or
  `identity_link` row,
- change how sync, the outbox or the consent gate use the session,
- change Sign Out (PR #504 hides the button; leave it hidden),
- add a server route or migration. The server already verifies Supabase JWTs
  (`security.py`, JWKS path) and rejects `Authorization: Anonymous`.

Why the entry point stays hidden: Supabase sign-in switches the session to a new
user. Until the merge exists, a switch would show that user's empty app, and
the local anonymous rows would be stranded. Nobody sees this screen in slice 1.

## 1. Owner prerequisites (before Genie starts; the owner does these)

1. Supabase dashboard, Authentication, Providers: Google enabled, with the Google
   OAuth client ID and secret. The owner pastes the secret only into the
   Supabase dashboard. Genie never sees or writes it.
2. Authentication, URL configuration: the redirect URL for the app is allowed.
   The owner has set it to exactly:
   `com.vneogi.travelbuddy://login-callback/` (trailing slash included).
   The app does not register this scheme yet. Slice 1 adds it (section 2.0).
3. Anonymous sign-in stays enabled (it already is; the phone uses it today).

If any prerequisite is missing when Genie starts, stop and report.

## 2. Build (phone, Dart only)

Use the existing Supabase client setup. Read `mobile/lib/core/anon_session.dart`
and `mobile/lib/core/providers.dart` first. Do not add a second Supabase client.

0. Manifest: in `mobile/android/app/src/main/AndroidManifest.xml`, inside the
   main `<activity>`, add one intent filter so Android routes the callback back
   to the app:
   `<intent-filter android:autoVerify="false">` with action
   `android.intent.action.VIEW`, categories `DEFAULT` and `BROWSABLE`, and
   `<data android:scheme="com.vneogi.travelbuddy" android:host="login-callback" />`.
   Change nothing else in the manifest. The app package is
   `com.vneogi.travelbuddy`.

1. In `mobile/lib/core/anon_session.dart`, add a method to the `AnonAuth`
   abstraction and its `SupabaseAnonAuth` implementation:
   `Future<AuthOutcome> signInWithGoogle()`, which calls the SDK's OAuth sign-in
   for the Google provider with `redirectTo: 'com.vneogi.travelbuddy://login-callback/'`
   (the exact string from section 1.2). Return a small
   result type: `ok`, `cancelled`, or `failed`, with no token and no user id in
   the result or in any log line.
2. Add `mobile/lib/features/profile/sign_in_controller.dart` (new). It mirrors
   `sign_out_controller.dart` in shape. It calls `signInWithGoogle()` and returns
   the result. On `ok` it does nothing else in slice 1 (the merge is slice 2).
   It must not call `deleteAllLocalRows()`, must not clear consent, and must
   not touch the outbox.
3. In `mobile/lib/features/profile/profile_screen.dart`, add a constant
   `const bool kShowSignIn = false; // SPEC-24 slice 1: hidden until the merge (slice 2) exists`
   next to `kShowSignOut`. When false, no sign-in button is built. When true, a
   "Sign in with Google" `TextButton` keyed `profile_sign_in` is built and calls
   the controller. Nothing else on the profile changes.
4. Failure copy (shown only when the flag is on): `Sign-in did not finish. Your trips on this phone are unchanged.`
   Cancelled shows nothing.
5. No change to `sign_out_controller.dart`, sync, the outbox, consent, the
   server, or any migration.

## 3. Server check (read-only; no code change expected)

Confirm, by reading `security.py` and its tests, that a verified Supabase token
with `is_anonymous` false and a non-empty `sub` is accepted and that its `sub`
becomes the request's `user_id`. If an existing test already covers this, cite
it in the PR. If none does, add one test `test_spec24_permanent_jwt_is_accepted`
under `tests/` that uses the existing JWKS test helper. Do not change `security.py`.

## 4. Tests

Add `mobile/test/spec24_signin_test.dart` (new). Use the fakes already used by
`mobile/test/spec43_g6_signout_test.dart` (`_FakeAnonAuth`, `_MockSyncEngine`)
and the same 800 x 1200 test surface.

- SI1: `kShowSignIn` is false, and `find.byKey(const Key('profile_sign_in'))`
  finds nothing on `ProfileScreen`.
- SI2: the controller maps the SDK result: success gives `ok`, a user
  cancellation gives `cancelled`, any other error gives `failed`. The error text
  never contains a token or user id (assert the result has no such fields).
- SI3: the controller does not call `deleteAllLocalRows`, does not clear the
  consent state, and does not halt or reset sync (use the fakes to assert zero
  calls for each).
- SI4: with `kShowSignIn` true (use a test seam, for example an override
  parameter on the widget, not an edit to the constant), the button is shown
  and tapping it calls `signInWithGoogle` once.
- SI5: a failed sign-in shows the copy in section 2.4 and leaves the trip list
  unchanged.

Existing tests in `spec43_g6_signout_test.dart` and
`spec43_consent_gate_test.dart` must pass without edits. Any expected-value change
is a stop item.

## 5. R17 sabotage (separate branches off the green feature head, one file each)

One commit per branch, one file changed. Predict the failing tests before
pushing, then report what CI shows. Do not change a test to match a prediction.

- `feat/spec24-s1-r17a`: `kShowSignIn = true`. Predicted failing: SI1 only.
- `feat/spec24-s1-r17b`: the controller calls `deleteAllLocalRows()` on success.
  Predicted failing: SI3 only.
- `feat/spec24-s1-r17c`: the failure copy is removed (returns no message).
  Predicted failing: SI5 only.

## 6. Open question for the owner (do not build; report it)

Supabase can link a Google identity to the current anonymous user (linking, not
a new user). If that keeps the same `user_id`, most of the merge problem goes
away for the owner's own device, because the trips never change owner. SPEC-24
currently specifies a merge into a surviving row, and the owner has not yet
decided between the two. Report this in your reply. Do not change the spec. Note: in Supabase, "Allow
manual linking" is currently OFF. Linking would need it turned on, which is an
owner decision, so do not change it.

## 7. Push guard and stop rules

- Backup branch `wip/spec24-s1` (push each working commit). Feature branch
  `feat/spec24-s1` (push only when CI is green). Sabotage branches as above.
- Before every push, run `git log` and `git ls-remote` on the target branch. If a
  commit appears that you did not make in this clone, stop and report. Do not
  force-push.
- No PRs, no merge. The planning agent opens PRs and reads CI.
- Never print, log or commit the Google client secret, a token, a refresh token,
  or a user id. Do not write them to any file.
- No migration, no hosted change, no change to `security.py`, `sync`, the outbox,
  consent, or the Sign Out flow.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. ASCII only in
  new files. No hard-coded test counts in docs.

## 8. Done when

- `feat/spec24-s1` is pushed and CI is green.
- The three R17 branches are pushed, one commit each, with the failing set you
  report for each.
- Your reply lists: the feature head SHA, the list of files changed, the server
  check result (section 3), the sabotage branch names with commit SHAs and the
  failing tests CI shows, the redirect scheme you used, and the section 6
  question.
