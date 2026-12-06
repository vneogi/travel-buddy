# Genie brief: SPEC-24 slice 2, link Google to the current anonymous user (phone)

Read this whole file first. If something conflicts with an older brief or with
`docs/specs/SPEC-24-identity-lifecycle.md` (including the 2026-12-06 owner
amendment, link first), this file wins for slice 2 and you stop and report the
conflict. If something is unclear or a check fails, stop and report. Do not
widen scope.

Base: `origin/main` at or after `2195ed1` (slice 1, PR #513). CI is the gate.
Do not install Flutter locally without the owner's approval.

## 0. Why, and what slice 2 is not

Owner decisions, 2026-12-06:
- Link first: when a phone signs in with Google, the Google identity is linked
  to the phone's current anonymous Supabase user. The `user_id` stays the same,
  so no rows move.
- Merge (SPEC-24 decisions 6 to 9) only when that Google account already
  belongs to another user. That is slice 3, not this slice.
- Show the "Sign in with Google" button in slice 2, and the SI1 change in
  section 4 is approved.
- "Allow manual linking" is now ON in Supabase (the owner turned it on).

Slice 2 does NOT:
- merge, move, delete or rewrite any server row,
- call `signInWithOAuth` (that creates or switches to a different user; it is
  removed from the sign-in path in this slice),
- sign out, mint a new anonymous user, or call `deleteAllLocalRows()`,
- show Sign Out (it stays hidden; `kShowSignOut` stays false),
- change the server, `security.py`, sync, the outbox, consent, or migrations,
- show the user's email or name anywhere, or log it.

## 1. Preflight (read only, before code)

1. Confirm the locked `supabase_flutter` / `gotrue` version in
   `mobile/pubspec.lock` has `linkIdentity` on the auth client (provider,
   `redirectTo`). If it does not, stop and report; do not upgrade a package.
2. Confirm how a linking error from the callback reaches the app in that
   version (for example as an error on `onAuthStateChange`, or a thrown
   `AuthException` from the deep-link handler), and which error code means the
   Google identity is already linked to another user (Supabase uses
   `identity_already_exists`). Report what you found and cite the package
   source file. Do not guess.
3. Read `mobile/lib/main.dart` around the existing `onAuthStateChange`
   listener (consent refresh on `signedIn`). Report whether a successful link
   fires `userUpdated`, `signedIn`, or both, in this version.

## 2. Build (phone, Dart only)

1. `mobile/lib/core/anon_session.dart`: `SupabaseAnonAuth.signInWithGoogle()`
   calls `linkIdentity(OAuthProvider.google, redirectTo: kGoogleSignInRedirect)`
   instead of `signInWithOAuth`. Keep the slice 1 outcome mapping (browser
   opened = ok, not opened = cancelled, exception = failed). Keep the
   `GoogleSignInAuth` interface as it is; do not add members to it.
2. Linked state. Add a read-only provider, for example
   `googleLinkedProvider`, that is true when the current Supabase user is not
   anonymous and has a `google` identity, and updates on auth state changes.
   It must not hold or expose the email, name, token or user id. Tests override
   this provider; do not add members to `AnonAuth` or `GoogleSignInAuth`.
3. Link errors. Add a small listener (next to the provider in step 2, not in
   the controller) that maps the "already linked to another user" error from
   preflight 2 to a `LinkNotice.alreadyUsed` state, and any other link error to
   `LinkNotice.failed`. The listener never signs out, never signs in, and never
   touches local rows, sync, the outbox or consent.
4. `mobile/lib/features/profile/profile_screen.dart`:
   - `kShowSignIn = true`.
   - When not linked: the existing "Sign in with Google" button keyed
     `profile_sign_in`.
   - When linked: no button; a line of text keyed `profile_signed_in` that
     reads exactly `Signed in with Google`.
   - Notices (shown as a SnackBar, once per event):
     - already used: `This Google account is already used on another device. Your trips on this phone are unchanged.`
     - failed: reuse the slice 1 copy `Sign-in did not finish. Your trips on this phone are unchanged.`
   - Sign Out stays hidden.
5. The user id must be the same before and after a successful link. LK5 in
   section 3 checks this with the fake; no runtime assertion is needed.

## 3. Tests

Add `mobile/test/spec24_link_test.dart` (new). Reuse the slice 1 fakes pattern.

- LK1: `signInWithGoogle` calls `linkIdentity` with provider google and the
  exact redirect `com.vneogi.travelbuddy://login-callback/`, and never calls
  `signInWithOAuth` (assert through a fake GoTrue seam or by reading the call
  log of a fake; do not hit the network).
- LK2: not linked: the `profile_sign_in` button is shown, and
  `profile_signed_in` is not.
- LK3: linked: the button is not shown, and `profile_signed_in` shows exactly
  `Signed in with Google`.
- LK4: an "already linked" error shows the already-used copy exactly, and the
  fakes record zero calls to sign out, anonymous sign-in,
  `deleteAllLocalRows`, sync halt or reset, and consent clear.
- LK5: across a successful link, the fake user id is unchanged and no local
  row is deleted.
- LK6: any other link error shows the slice 1 failure copy.
- LK7: no result, notice or log line contains a token, user id, email or name
  (use sentinel values in the fakes and assert they never appear).
- LK8: `kShowSignOut` is still false and no Sign Out button is shown.

## 4. Approved change to an existing test

- `mobile/test/spec24_signin_test.dart`, SI1: it asserted `kShowSignIn` is
  false and no sign-in button. It now asserts `kShowSignIn` is true and the
  button is shown when not linked. Owner approved 2026-12-06. Rename it to
  `SI1 kShowSignIn is true and Profile shows the sign-in button when not linked`.
  List it in your report under "Expected-value changes". No other existing test
  changes. If another conflicts, stop and report.

## 5. R17 sabotage (separate branches off the green feature head, one file each)

One commit per branch, one file changed. Predict before pushing; the planning
agent runs them in CI. Do not change a test to match a prediction.

- `feat/spec24-s2-r17a`: `signInWithGoogle` calls `signInWithOAuth` again.
  Predicted failing: LK1 only.
- `feat/spec24-s2-r17b`: the already-used listener calls `signOut()`.
  Predicted failing: LK4 only.
- `feat/spec24-s2-r17c`: the linked text is not shown when linked.
  Predicted failing: LK3 only.

## 6. Owner phone check (after the APK; not Genie)

1. Profile shows "Sign in with Google". Tap it, choose `vneogi@gmail.com`.
2. Back in the app, Profile shows "Signed in with Google". Home still shows the
   same trips as before (no trips lost or added).
3. In Supabase SQL editor (read-only), the phone's `user_id` in
   `trip_states` for new trips is the same as before the link.

## 7. Push guard and stop rules

- Backup `wip/spec24-s2` (push each working commit). Feature `feat/spec24-s2`
  (push only after CI is green on the PR the planning agent opens from the
  backup). Sabotage branches as above. `git ls-remote` before every push to
  confirm a new name; stop if a commit you did not make appears. No force-push.
- No PRs, no merge.
- No Supabase or Google Cloud changes, no secrets, no tokens or emails in code,
  logs or tests (sentinels only). No migration, no server change.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. ASCII only
  in new files. No hard-coded test counts in docs.

## 8. Done when

- `wip/spec24-s2` is pushed; the planning agent opens the PR; CI is green;
  `feat/spec24-s2` and the three sabotage branches are pushed.
- Your reply lists: the preflight answers (section 1, with source files), the
  head SHA, files changed, the SI1 change, and the sabotage names and SHAs.
