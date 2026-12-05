# Genie brief: hide Sign Out until accounts exist (SPEC-24, phone only)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear or a check fails, stop and report. Do not
widen scope.

Base: `origin/main` (at or after `3e95e5d`, which merged PR #503). CI is the
gate. Do not install Flutter locally without the owner's approval; `flutter
test` runs in CI.

## 0. Why

On the owner's phone (APK `14c9b9b`, checks in `docs/AWAITING_VERIFICATION.md`,
"Finding -- Dec 6 2026", check F), Sign Out cleared the local trips and minted a
new anonymous identity. The owner's trips stayed on the old `user_id` on the
server, so the phone shows "No trips yet". Accounts (SPEC-24) do not exist yet,
so nothing can bring the trips back to this device.

Owner decision, 2026-12-06: hide Sign Out until accounts exist. The owner
checked the old trips in Supabase first (read-only). Do not delete anything, and
do not change any server row, migration or data.

## 1. Build (one file of product code)

In `mobile/lib/features/profile/profile_screen.dart`:

1. Add a top-level constant near the imports:
   `const bool kShowSignOut = false; // SPEC-24: hide until accounts exist; see docs/briefs/GENIE_HIDE_SIGN_OUT.md`
2. Wrap the existing `TextButton` keyed `profile_sign_out` (around line 89) so
   it is built only when `kShowSignOut` is true. The `const Spacer()` above it
   stays as it is. Keep the widget code otherwise identical, so re-enabling is a
   one-line change.
3. Do not delete `sign_out_controller.dart`, `_signOut`, or the signing-out
   state. The controller stays, with its tests, because accounts (SPEC-24) will
   need the same halt, wipe and identity steps.

Nothing else changes: no server change, no migration, no change to
`sign_out_controller.dart`, no copy change to other screens, no new dependency.

## 2. Tests

1. Change `mobile/test/spec43_g6_signout_test.dart`, test
   `profile_sign_out is keyed on Profile` (around line 405): it now asserts the
   button is NOT shown while `kShowSignOut` is false. The test name changes to
   `profile_sign_out is hidden until accounts exist (SPEC-24)`. This is an
   expected-value change to an existing test, so list it in the PR body under
   "Expected-value changes" and say why. Do not change any other existing
   test.
2. Add `mobile/test/profile_sign_out_hidden_test.dart` (new) with:
   - SO1: `kShowSignOut` is false (a compile-time check via `expect(kShowSignOut, isFalse)`).
   - SO2: on `ProfileScreen`, `find.byKey(const Key('profile_sign_out'))` finds
     nothing, and `find.text('Sign Out')` finds nothing.
   - SO3: the Sync Status tile and the Upgrade button still render (other
     profile content is unchanged).
   - Use the same test-surface size as the existing profile test
     (800 x 1200) to avoid the known overflow.
3. Existing tests in `sign_out_controller` and the consent gate
   (`spec43_consent_gate_test.dart`) must pass without edits.

## 3. R17 sabotage (separate branches off the green feature head, one file each)

One commit per branch, one file changed. Predict the failing test names
before pushing, then report the names CI shows. Do not change a test to match a
prediction.

- `feat/hide-signout-r17a`: `kShowSignOut = true`. Predicted failing: SO1, SO2,
  and the changed test in `spec43_g6_signout_test.dart`.
- `feat/hide-signout-r17b`: the Sync Status tile is removed from the profile.
  Predicted failing: SO3 only.
- `feat/hide-signout-r17c`: the wrap is removed, so the button always shows.
  Predicted failing: SO1 and SO2 only.

## 4. Push guard and stop rules

- Backup branch `wip/hide-signout` (push each working commit). Feature branch
  `feat/hide-signout` (push only when CI is green on the PR). Sabotage branches
  as above.
- Before every push, run `git log` and `git ls-remote` on the target branch. If a
  commit appears that you did not make in this clone, stop and report. Do not
  force-push.
- No PRs, no merge. The planning agent opens PRs and reads CI.
- No change to `sign_out_controller.dart`, `sync`, the outbox, consent, the
  server, migrations, or `docs/` except what the planning agent asks for.
- No change to an existing expected value other than the one in section 2.1.
  If another conflicts, stop and report.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. ASCII only in
  new files. No hard-coded test counts in docs.

## 5. Done when

- `feat/hide-signout` is pushed and CI is green.
- The three R17 branches are pushed, one commit each, with the failing set you
  report for each.
- Your reply lists: the feature head SHA, the list of tests changed (must be
  only 2.1), the sabotage branch names with commit SHAs and the failing tests
  CI shows, and any stop item.
