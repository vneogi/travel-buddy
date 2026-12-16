# Genie brief: restore trips on a fresh install (SPEC-24 recovery, Flutter only)

Read this whole file first. If something conflicts with an older brief or with
`docs/specs/SPEC-24-identity-lifecycle.md`, this file wins for this slice and
you stop and report the conflict. If something is unclear or a check fails,
stop and report. Do not widen scope. This ships before the Tanzania freeze
(owner 2026-12-16), so keep it small and safe.

Base: `origin/main` at or after `fef5b44`. CI is the gate. No server code, no
migration, no hosted change, no Flutter install (CI runs Flutter).

> Amendment 2026-12-16, after Genie's preflight (planning agent decisions,
> given in chat; they win over section 1 steps 2 and 3 where they differ):
> 1. "The phone has no trips" reads the cached Home list for the current
>    identity (`getCachedTripList(identityCacheScope)`), not the live
>    `homeSnapshotProvider`, which is disposed on Profile. Known-empty means a
>    cached list exists with no trips and no featured trip. No cached list
>    means unknown, and unknown means the link path. Home writes the cache
>    after every successful network load, so a fresh install that reached Home
>    online is known-empty.
> 2. New read-only `OfflineDatabase.hasCachedTripRows()`: true when
>    `cache_trip` has any row, across all identities. Restore runs only when
>    the cached list is known-empty AND this is false.
> 3. `SignInResult` records which path ran. Profile calls `linkStarted()` only
>    for the link path; the restore path starts `AccountSwitchController` and
>    shows the restore failure copy. The controller ignores `tokenRefreshed`,
>    `initialSession` and `userUpdated`.
> 4. Tests RS1 to RS4 drive the cached-list and `cache_trip` inputs. Add RS12:
>    no cached list means the link path.

## 0. Why, and what this slice is not

Today "Sign in with Google" only links Google to the current anonymous user
(`linkIdentity`, same `user_id`). On a fresh install, after a reset, or on a
replacement phone, the phone has a new anonymous user. If the Google account
already holds trips, linking fails with `identity_already_exists` and the
phone shows "This Google account is already used on another device." The trips
sit on the server and nothing in the app can reach them. A lost or reset phone
during the trip would strand the itinerary.

Owner decision 2026-12-16: when the phone has no trips, sign in to the Google
account (switch the session to it) so the account's trips load. No merge.
Slice 4 (merging two accounts that both have trips) is parked until after the
trip and is NOT part of this brief. A phone that has trips keeps today's link
behaviour exactly.

## 1. Build

1. New interface in `mobile/lib/core/anon_session.dart`, next to
   `GoogleSignInAuth` (do not change `GoogleSignInAuth` or `AnonAuth`, so
   existing fakes keep compiling):
   `abstract class GoogleRestoreAuth { Future<AuthOutcome> restoreWithGoogle(); }`
   `SupabaseAnonAuth` implements it with
   `_oauth.signInWithOAuth(OAuthProvider.google, redirectTo: kGoogleSignInRedirect)`
   through the existing `GoTrueOAuthCalls` seam and the same
   `authOutcomeFromLaunch` mapping. Log only the error type.
2. "The phone has no trips" is a pure, tested decision with three inputs: the
   Home trip list (loaded and empty), the local database trip rows (none), and
   that both are KNOWN. If either is unknown (not loaded, error, offline),
   the answer is "has trips" and the existing link path runs. Find the right
   providers in preflight; reuse them, add no new network call.
3. `SignInController.run()` (`features/profile/sign_in_controller.dart`): when
   the phone has no trips, call `restoreWithGoogle`; otherwise call
   `signInWithGoogle` exactly as today. The link path and its copy do not
   change.
4. New `AccountSwitchController` (new file under `mobile/lib/core/` or
   `features/profile/`, your call). Started when `restoreWithGoogle` returns
   ok (the browser opened). It remembers the current user id in memory only,
   opens a 10-minute window (reuse `kLinkCallbackWindow`), and listens to the
   auth state stream. On `signedIn` inside the window with a DIFFERENT user id,
   run the switch lifecycle, in this order, copied in shape from
   `SignOutController` (`features/profile/sign_out_controller.dart`):
   1. halt sync;
   2. clear consent state;
   3. delete every local row, including the whole outbox
      (`deleteAllLocalRows`), and clear `ownedTripCatalog`;
   4. invalidate the same identity-scoped providers the sign-out path
      invalidates (share the helper if you can without changing sign-out
      tests; otherwise duplicate the list);
   5. reset the auth halt and restart sync;
   6. refresh the Home trip list so the account's trips load.
   Ignore a `signedIn` with the SAME user id (token refresh), a `signedIn`
   outside the window, and anything when no restore was started. Never sign
   out, never mint a new anonymous user in this flow.
5. Failure and cancel. If the browser did not open, or the callback comes back
   as an error inside the window, change nothing (sync is never halted) and
   show a new copy: `Sign-in did not finish. Nothing on this phone was changed.`
   The existing `kSignInFailedCopy` stays for the link path.
6. Profile. After a successful restore the existing `googleLinkedProvider` shows
   "Signed in with Google". No new button, no new screen, no label change.
   Do not touch SI1 to SI5, LK1 to LK10 or SO1 to SO3 expected values.
7. Privacy. Never log a token, user id, email or name. Hold the previous user
   id only in memory, only during the window. The server needs no change: it
   already returns the account's trips on `GET /trips` and accepts permanent
   Google sessions (`tests/test_spec24_permanent_jwt.py`).

## 2. Tests

Add `mobile/test/spec24_restore_test.dart` (new). Names fixed. Use the same
fakes style as `spec24_link_test.dart` and `spec43_g6_signout_test.dart`.

- RS1 no trips (list loaded and empty, no local trip rows): the tap calls
  `restoreWithGoogle` and never `linkIdentity`.
- RS2 the phone has a trip: the tap calls `signInWithGoogle` (link) and never
  `restoreWithGoogle`.
- RS3 the trip list is unknown or failed to load: the link path runs.
- RS4 the Home list is empty but a local trip row exists: the link path runs.
- RS5 `signedIn` with a different user id inside the window: the lifecycle runs
  in the order in section 1 step 4 (assert the order), local rows and outbox
  are gone, `ownedTripCatalog` is cleared, consent is cleared, sync restarts.
- RS6 `signedIn` with the same user id: nothing runs.
- RS7 `signedIn` with a different id after the window has expired: nothing runs.
- RS8 browser did not open, or an error event inside the window: no lifecycle,
  sync was never halted, the new failure copy is shown.
- RS9 after RS5 the Home trip list is refetched from the repository fake and
  the account's trips are shown.
- RS10 nothing logged (capture `debugPrint`) contains a token, user id or email.
- RS11 the link path never starts the switch lifecycle (a link `signedIn`
  with the same user id changes nothing).

All existing Flutter and Python tests must pass without edits. If an existing
expected value conflicts, stop and report; do not change it.

## 3. Preflight (before you write code)

- Which providers say "Home trip list loaded and empty" and "local trip rows
  none"? Name them, and say what each returns while loading or on error.
- Read the `gotrue` 2.27.2 source in the pub cache (read only): with an
  existing anonymous session, does `signInWithOAuth` end with exactly one
  `signedIn` event for the new user, and are there other events (for example
  `userUpdated` or `tokenRefreshed`) that the controller must ignore? Report.
- Where is `ownedTripCatalog` filled, and is it filled from the Home snapshot?
  Confirm a restored trip opens through `trip_route_auth.dart` after RS9.
- Confirm that offline use of a restored trip needs one online open first
  (the offline cache fills on open). Report only; do not change it.
- List what `SignOutController._invalidateIdentityScopedProviders` invalidates.

## 4. R17 sabotage (separate branches off your green feature head, one file each)

CI is the gate (no local Flutter). One commit per branch, one file changed, no
literal `true` or `false` operands. Keep every new name in use so analyze does
not stop CI before the tests run. Predict the failing test names before you
push, then report what CI shows. Do not change a test to match a prediction.

- `feat/restore-r17a`: the no-trips branch calls the link path. Predicted
  failing: RS1.
- `feat/restore-r17b`: the no-trips decision ignores local rows. Predicted
  failing: RS4.
- `feat/restore-r17c`: the lifecycle skips deleting local rows. Predicted
  failing: RS5.
- `feat/restore-r17d`: the lifecycle also runs on the same user id. Predicted
  failing: RS6 and RS11.
- `feat/restore-r17e`: the window is not checked. Predicted failing: RS7.

## 5. Push guard and stop rules

- Backup branch `wip/restore` (push each working commit as you go). Feature
  branch `feat/restore`. Sabotage branches as above. Push the feature and
  sabotage branches only after the owner approves in chat.
- Before every push, run `git log` and `git ls-remote` on the target branch.
  If a commit appears that you did not make in this clone, stop and report. Do
  not build on it, and do not force-push.
- No PRs, no merge. The planning agent opens PRs and reads CI.
- No server code, no migration, no hosted deploy, no Flutter install.
- Do not set SKIP_SECRET_SCAN. Do not change the secret-scan hook. Fix root
  causes. ASCII only in new files and docs. No hard-coded test counts in docs.

## 6. Done when

- `wip/restore` is pushed and its Flutter tests are written to run in CI.
- Your reply lists: the head SHA, the five sabotage commits with SHAs, the
  preflight answers (section 3), and any stop item.

## 7. Owner check after merge (planning agent, not Genie)

After the final APK is installed: the safe test is `adb shell pm clear
com.vneogi.travelbuddy`, open the app (Home shows no trips), Profile, "Sign in
with Google", finish the Google screen. The Zanzibar and Nungwi trips should
appear and Profile should say "Signed in with Google". Open each trip once
online so it is saved for offline use. The trips stay safe on the server if
the test fails.
