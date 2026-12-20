# Awaiting Verification

Consolidated Aug 14 2026. This file is a dated log of what cannot be verified
from a keyboard, plus the findings that were retracted and the tooling
incidents worth not repeating. It is the only place in the repo where dated
observations belong (R16).

What it deliberately does not carry: task order, which lives only in
`docs/PROJECT_STATUS.md`. `docs/briefs/LAPTOP_VERIFY.md` is the laptop
regression runbook; SPEC-37 and `docs/TESTING_GUIDE.md` section 6 own the final
phone gate. `docs/briefs/DEVICE_DAY.md` is a closed historical record. Two
documents holding the same ordered list is how they end up contradicting each
other.

Commits are identified by SHA only. Earlier revisions numbered work as `#84`,
`#85` and so on; those numbers cannot be reconciled against `git log`.

## Finding -- Dec 17 2026 -- restore on a fresh install awaits a phone check (PR #545, `d6ed6fa`)

- Built from `main` `552e767`, APK SHA-256 `5653a9fc...` (`docs/ANDROID_BUILD.md`), installed on `49261FDKD001JM` (`adb install -r`: Success). Hosted revision `travel-buddy-00025-ntr` from `552e767` (`docs/HOSTED_STATE.md`, health 200, `venues_loaded` 146; carries trip Chat Ask anchor #536). Phone checks pending.
- Owner check, on a phone or after `adb shell pm clear com.vneogi.travelbuddy`: open the app online, confirm Home loads and is empty, open Profile, tap "Sign in with Google" with the Google account that owns the trips. Expected: the trips appear on Home, then open each trip once online so it is saved for offline use.
- Also check the normal link path on a phone that has trips: tapping "Sign in with Google" still links (same trips, "Signed in with Google"), and cancelling the Google screen leaves the phone unchanged.
- Failure copy to expect when sign-in does not finish: "Sign-in did not finish. Nothing on this phone was changed."

## Finding -- Dec 16 2026 -- server check of the linked phone account (read only)

Owner ran a read-only join of `trip_states` and `auth.users` in the Supabase SQL editor for user_id `98571943-...`. It is the only account with trips created today; the Profile Device ID is not the user id.

- Two trips: `zanzibar_tanzania` (created 2026-12-16 05:55:21 UTC) and `nungwi_tanzania` (created 05:55:56 UTC).
- Email on the account is the owner's Google address; `is_anonymous` is false. Google linking took effect on the server, and the user id is unchanged.
- No row `1ced4061...` on this account. It stays under `cc03574e...`.
- Owner confirmed 2026-12-16: both trips were created today, just before the phone checks. So the "same trips as before sign-in" check does not apply; there were no earlier trips on this account to compare against.

## Finding -- Dec 16 2026 -- owner phone checks on field APK 7a0cb34 (travel-buddy-00024-kc2)

Built from `main` `7a0cb34` (PR #532), APK SHA-256 `f052f5f1...` (`docs/ANDROID_BUILD.md`), installed on
`49261FDKD001JM` with `adb install -r` (Success). Hosted revision `travel-buddy-00024-kc2` from `7a0cb34`
(`docs/HOSTED_STATE.md`). Owner phone screenshots, 11:23 to 11:27 local.

- Profile: API Host is `travel-buddy-196190001420.asia-south1.run.app`; no Sign Out; "Sign in with Google" shown: PASS (check A).
- Sign-in: Google account chooser opened; after returning, Profile shows "Signed in with Google" and the button is gone: PASS on the button change (check B).
- B, same trips as before: NOT CHECKED. No list of trips was recorded before linking. Home now shows Nungwi Tanzania (12 stops) and Zanzibar Tanzania (Fri Jan 1, 8 stops). Owner to confirm the list matches what was on the phone before sign-in.
- Google consent screen reads "Sign in to xqpcuakugxmcrollablz.supabase.co", not the app name. Cosmetic; owner to set the app name on the Google OAuth consent screen when convenient.
- C, trip Chat screen, "closest market" (sent at 11:26 and again from the itinerary bar at 11:27): "I can measure distance from a stop or hotel on a trip with a map location. Open a trip, then ask again." (`grounded_deterministic`). This is not opening hours, so the #506 routing fix is live on the hosted revision. It does not meet the checklist expectation (a market list), and the wording is wrong inside an open trip. Cause, read from `main`: the in-trip Chat path (`agents/state_machine.py`, `handle_ask`) never passes `near`, so every nearest or closest question there gets the no-anchor text. The anchor is built only on the Home "Ask about a place" screen (`ask_anchor.dart`, sent as `near` on `POST /api/v1/ask`). The earlier checklist line that expected a km list "with a trip open" applied only to that screen.
- C, trip Chat screen, "nearest beach" and "best beach": "I don't have catalog options matching that in this region right now." (`retrieval_miss`): PASS, plain refusal.
- C, "nearest museum" km list and the "best museum" caption: NOT CHECKED. Per the code, in the trip Chat these give the no-anchor text and the ranking caption without km. The km list can only appear on "Ask about a place", and only when the default trip has a stop with coordinates that has started today or, before the trip starts, a hotel with coordinates.
- Not a checklist item: trip-open "What now?" returned "Found 5 options within reach" with the trip position.
- Zanzibar: Home lists Zanzibar Tanzania (Fri Jan 1, 8 stops). The screenshots cannot show which row it is. The old row `1ced4061...` sits on identity `cc03574e...` and the phone is on a different identity, so it should not appear. Owner can confirm with a read-only `trip_states` query by `user_id`.

## Finding -- Dec 6 2026 -- owner phone checks on field APK 14c9b9b (travel-buddy-00023-8b6)

Built from `main` `14c9b9b`, APK SHA-256 `ca3b2cfc...` (`docs/ANDROID_BUILD.md`), installed
on `49261FDKD001JM` (Pixel 9 Pro Fold). Owner screenshots, 12:34 to 12:48 local. Airplane
mode on for the Arrival armor and Driver card screens.

- A. Ask "best restaurant in stone town" (Zanzibar, Ask screen): PASS. Plain list with the
  "We do not rank places by quality" caption, three catalog places, no ratings.
- B. Distance from the stop: NOT TESTED AS SPECIFIED. The checklist said to ask "nearest museum",
  "where is a bar" and "closest market" with a trip open and expect km lines. That was wrong.
  The distance answer applies only to ranking questions ("best ..."). Results: "nearest museum"
  (Ask screen and trip chat) gave the out-of-scope copy, as the routing rules define. "where is a
  bar" routes to place identity. "closest market" routed to opening hours (BUG: "close" matches
  the hours keyword). "best museum" with an open trip was not run; it should give the km list.
- C. Ask "best beach": PASS as designed. "I don't have catalog options matching that in this
  region right now." (retrieval miss, no fallback list).
- D. Hearts: PASS on display. The itinerary menu shows Loved; the save was not checked.
- E. Arrival armor from a flight booking in airplane mode: PASS ("No verified fare or tip sheet
  for this hub yet", with the driver-card button). Show to driver: PASS (Driver Card screen,
  "Local name not available" shown for Coccobello, no invented name). NOW / UP NEXT strip: shown.
  Swap icon on a lunch stop: shown.
- F. Sign Out: returned to Home, no crash. Home then showed "No trips yet". The owner's trips are
  not visible on this phone. Sign Out clears local rows and mints a new anonymous identity
  (`sign_out_controller.dart`); the server trips stay on the old `user_id` in `trip_states`. There is
  no path back to them from the app until account sign-in (SPEC-24) exists. Owner action: check the
  old trips in the Supabase SQL editor (read only) before recreating the Zanzibar trip (26 Dec).

Follow-up, same day:

- Owner read-only query on `trip_states` (15 rows, newest update 2026-11-30): the Zanzibar trip is
  row `1ced4061...`, region `zanzibar_tanzania`, created 2026-11-28, under `cc03574e...`, the
  identity before the sign-out. It is intact on the server. Owner decision: wait for accounts
  (SPEC-24); no SQL move. The sign-out check was on the planning agent's checklist without a
  warning that it strands trips; future checklists must not ask for Sign Out on a phone with real
  trips.
- B fixed on `main`: "closest" no longer hits the hours keyword, and "nearest"/"closest" with a
  place word now get the distance answer (PR #506, `b9a233c`). Needs a hosted redeploy before the
  phone sees it.
- F mitigated on `main`: Sign Out hidden (PR #507, `8a2275c`). Needs an APK.
- Later the same day the owner abandoned the old Zanzibar trip: a new one will be created on the
  phone. Row `1ced4061...` stays on the server. SPEC-24 slice 2 (linking, PR #519) and slice 3
  (merge core, PR #525, no caller) are on `main`; the APK check is the SPEC-24 item in
  `docs/PROJECT_STATUS.md`.

Session-level note: the Profile screen shows API Host `travel-buddy-196190001420.asia-south1.run.app`
and Device ID, as expected.

## Finding -- Nov 21 2026 -- booking fixes on the 831724f APK (PR #309)

Owner Windows checkout at `831724f` (`git rev-parse HEAD` confirmed).
Gates run by the owner before the APK build:

- focused `flutter test test/booking_default_times_and_offspan_test.dart`: all passed
- focused `flutter test test/spec_ask_to_add_test.dart`: all passed on rerun
- `flutter analyze --no-fatal-infos`: informational findings only

One earlier full `flutter test` run on the same checkout failed six tests in
`spec_ask_to_add_test.dart` (a 30 second timeout in the first test, then
"Guarded function conflict" in the rest). The focused rerun passed, so this
is recorded as a Windows test flake to watch, not a booking regression. The
Linux `flutter` CI job on PR #309 was green.

APK built from `831724f` (SHA-256 `f39afc43...`, see `ANDROID_BUILD.md`),
installed on `RZ8NA06XPCH` (adb install -r: Success). Six phone screenshots,
about 19:45 to 19:49 local, Samsung navigation bar:

- Add Booking, Hotel: check-in `29/12/2026 12:00`, check-out `30/12/2026 11:00`,
  fields shown with no clock picker.
- Hotel card "zanzi hotel": check-in Tue 29 Dec 12:00, check-out Sat 2 Jan
  11:00, "4 nights - checkout 2 Jan".
- Edit Booking for that hotel: check-in `29/12/2026 12:00` and check-out
  `2/1/2027 11:00`, the same clock times as the card (no UTC hour). Confirmation
  code "Testing 4321" saved; Save Changes returned the card with the same times.
- Flight "Booking Confirmed Zanzi" booked for Thu 24 Dec 19:06, the day before
  the first trip date: shown as a card in the timeline and as the UP NEXT item.
  This is the off-span card fix.
- Trip list: "Saved on this device (just now)" line, UP NEXT chip, locked flight
  cards at 12:00 (Mon 28 Dec) and 09:00 (Tue 29 Dec).

Owner message with the screenshots: "All checks and updates look great."
Recorded as the owner's statement about the booking checks.

Not in this screenshot set (still open): calendar opening on the trip's first
day for a new booking; NOW badge (SPEC-48); Show to driver offline and at the
largest font (SPEC-49); swap cancel and confirm (SPEC-50); date markers
(SPEC-52); Arrival Armor Driver Card after a later hotel (SPEC-57).

## Finding -- Nov 21 2026 -- owner phone spec checks (second screenshot set)

Fourteen screenshots, about 09:25 to 09:37 local, same APK (`30f38a0`). Owner:
"rest looks good" for the checks sent. Recorded as what the screenshots show.

- SPEC-57: the flight overflow menu offers "Arrival armor"; the hub screen
  shows the no-verified-content message; it opens in airplane mode. Hotel
  overflow offers "Driver card". Not yet captured: the Driver Card button on the
  armor page after a hotel exists after the flight (a hotel for 27 Dec was added
  after the armor screenshots).
- SPEC-49: driver card shows "Local name not available"; Show to driver
  full-screen view and "Done -- return to card" shown. At the largest font the
  driver card breaks "Memorial" mid-word ("Memoria" and "l"). Not yet captured:
  Show to driver offline, and the full-screen view at the largest font.
- SPEC-48: UP NEXT chip and the offline "saved trip" banner shown. No NOW badge
  captured; the NOW test flight is dated outside the trip and has no card until
  the off-span fix lands.
- SPEC-50: swap comparison shows Now, Option, Area, Vibes and "Next option";
  "Confirm swap" is disabled before a choice and enabled after. Booking cards
  have no swap icon. The Area row shows the raw code `stone_town`. Not yet
  captured: Cancel leaves the itinerary unchanged, and a confirmed swap.
- SPEC-52: not captured.
- New issue: the Edit Booking sheet shows UTC (hotel check-in 24/12/2026 23:02)
  while the card shows Zanzibar time (25 Dec 02:02). Added to the brief as Part A
  rule 13 (SPEC-10, "Decision: default hotel times").

## Finding -- Nov 21 2026 -- owner phone screenshots on the Nov 21 field APK

APK built on `main` `30f38a0` (SHA-256 `79ac36dc...`, see the table in
`ANDROID_BUILD.md`). Owner sent ten phone screenshots (Samsung, Android
navigation bar, about 01:59 to 02:12 local). Recorded as what the screenshots
show. No pass or fail is recorded here: the owner has not given one.

- Trip list: "Saved on this device (just now)" line and the UP NEXT chip
  with the next item's date and time. Cards show swap (SPEC-50) and
  overflow menus; a locked booking card shows the lock icon and a type
  tag (Flight, Hotel).
- Booking cards: Flight "Booking Confirmed" (Sat 26 Dec, 02:09) and Hotel
  "Coccobella Nungwi" (check-in Fri 25 Dec 02:02, check-out Tue 29 Dec
  02:02, "4 nights - checkout 29 Dec"). Owner confirmed the times were
  not chosen: the booking sheet defaults to the phone clock (about 02:00
  local at the time). Owner decision: hotels use a fixed 12:00 check-in and
  11:00 check-out on the chosen dates, with no clock picker (SPEC-10,
  "Decision: default hotel times").
- Day-before booking: a flight booked for Thu 24 Dec (the day before the
  trip's first day, Fri 25 Dec) appeared in the UP NEXT strip ("Booking
  Confirmed Zanzi", Thu 24 Dec, 19:06) but no card appeared in the
  timeline. Cause on `main` (read from source, not reproduced on device):
  `spanAwareDayGroups` in `mobile/lib/features/itinerary/date_scope.dart`
  emits only dates from the span start to the span end, so a node dated
  outside the span is grouped and then dropped; the UP NEXT strip reads the
  raw node list. Owner decision: such a booking must show as a card (SPEC-42,
  "Decision: nodes outside the span"). Brief:
  `docs/briefs/GENIE_BOOKING_DEFAULT_TIMES_AND_OFFSPAN_CARDS.md`.
- Arrival armor from the flight card: screen title "Arrival armor", hub
  "Zanzibar Airport (ZNZ)", message "No verified fare or tip sheet for
  this hub yet." Shown again in airplane mode (airplane icon in the status
  bar), so the empty state works offline. Fare and tip content is still
  waiting for on-site data.
- Driver card (SPEC-12) for "Old Slave Market and Slavery Memorial": "Local
  name not available", "Show to driver", "Open in Maps", coordinates
  -6.16337, 39.19250, and the offline-aid and menu-change notice.
- Show to driver (SPEC-49) full screen: venue name in large type and a
  "Done -- return to card" button.
- Driver card for the hotel: same layout without "Open in Maps" or
  coordinates (none stored for the hotel).
- Overflow menu on the hotel card: "Love this place" and "Driver card".

- Add Booking calendar: it opened on today's month (November) with the
  next day selected. Owner decision: open on the trip's first day, in the
  trip's month, with that day selected and changeable (SPEC-10, "Decision:
  default hotel times"; same brief).

Open for the owner: the SPEC-49, 48, 50, 52 and 57 pass or fail calls, and
whether the phone runs the APK recorded in `ANDROID_BUILD.md`. The two
issues above are fixed by the brief, not by this APK: re-check both on the
next field APK built after that brief lands.

## Finding -- Nov 21 2026 -- owner Windows backend pytest green after test fixes

Owner Windows laptop (PowerShell 5.1, Python 3.12), live Supabase `.env`
(LAPTOP_VERIFY step 3).

First full run (Nov 20, `main` before PR #301): failures and errors,
interrupted at 38 minutes. Two causes:

- The socket guards in four test files blocked every `connect`, including
  the loopback connect that asyncio's Windows ProactorEventLoop makes for
  its self-pipe (the `socket.socketpair` fallback). Linux and macOS use
  AF_UNIX socketpairs, so CI never saw it. Fixed by PR #301 (`a569470`):
  shared `tests/net_guard.py` allows loopback only, proven by
  `tests/test_net_guard.py`.
- The JWKS unknown-kid flood test failed because the laptop had PyJWT
  2.13.0, which has no `cooldown_duration`, so `get_jwks_client` ran
  without a cooldown. PyJWT 2.15.1 has it. PR #302 (`0e0c1c4`) raised the
  floor to 2.15.1 in both requirements files and corrected the
  `security.py` comment.

Full rerun on `0e0c1c4` with PyJWT 2.15.1: no failures, no errors. Skips
were only the SPEC-44 PostgreSQL proofs (`TB_SPEC44_PG_DSN` and
`TB_RUN_SPEC44_POSTGRES` unset). The live Supabase integration tests ran.
Wall time 55 minutes.

Slowness: `--durations` showed the erase and export route fixtures entering
`TestClient(app)` as a context manager, which runs the app lifespan and
re-seeds venues on every test (about 197 s per entry on this laptop). PR
#303 (`332e3db`) builds those clients without the context manager. On the
PR branch the four route files took 54.5 s, nearly all of it one-time
session setup. Full-suite wall time after #303 is not yet measured.

Not reported in this session: LAPTOP_VERIFY steps 2 and 4 to 8.

## Finding -- Oct 31 2026 -- owner G0 APK on hosted Gap 1

Owner Windows built `main` `1aa405c` (SQLCipher `9cb2324` plus
docs) against Cloud Run `travel-buddy-00014-sbm`. Anonymous
sign-ins on. JWKS URL and issuer set. Laptop smoke: health
healthy; `Authorization: Anonymous ...` 401; Bearer anonymous JWT
200 on `/api/v1/user/status` with a UUID `sub`.

Signed release APK SHA256
`76d7e9be3186a817a12664ed51b62e1db1ea8c946d5d5ac67b47912762036714`.
Device `49261FDKD001JM`. First launch stuck on LaunchTheme:
SQLCipher HMAC failed on leftover plaintext
`travel_buddy_offline.db`; plugin wrapped as
`DatabaseException(open_failed ...)`; `_isUnreadableWithKey` missed
it; `main()` never reached `runApp`. `adb shell pm clear
com.vneogi.travelbuddy` then relaunch reached home.

Phone after clear (owner screenshots, online): Profile API Host
`travel-buddy-196190001420.asia-south1.run.app`; Vientiane trip
recached (Nov 2-4, 33 stops, Up next COPE Visitor Centre); weather
cards; trip Ask and What Now; Sign Out visible. Airplane mode not
in those screenshots. Old UUID-owned local rows did not survive
`pm clear`, as expected.

0026 not applied.

## Finding -- Nov 1 2026 -- SQLCipher open_failed leftover wipe merged

Owner Windows on `feat/spec43-g5-sqlcipher-open-failed` at `56c7a0c`
(squash-merged to `main` as `1de6ff2`, PR #110):

- `flutter analyze`: 115 infos, no errors
- full `flutter test`: one durable-hearts FFI flake
  (`database already closed`); focused
  `flutter test test/durable_hearts_test.dart` then +7 passed
- R17: removed `open_failed` from `_isUnreadableWithKey`; named
  test `test_production_offline_open_passes_sqlcipher_password`
  failed; restore passed

Overlay-install on a leftover plaintext store is not yet proven.
The 2026-10-31 G0 APK (`76d7e9be...`) still needs `pm clear` if
upgrading from pre-SQLCipher. Rebuild from `1de6ff2` for that
upgrade path (owner APK, not Genie). Gap 7 fail-closed ingest is
on main (`e3eaa81`, PR #112). Gap 8 identity cache is on main
(`62927dd`, PR #114). Gap 10 ring redaction is on main
(`fbe96f6`, PR #117). Gap 11 body/depth is on main
(`2077d8d`, PR #119). Gap 9 GPS is on main (`08253cb`,
PR #122). Gap 9 derived metadata is on main (`4265403`,
PR #125). Gap 11 rate is on main (`c70296c`,
PR #128). Gap 11 spend is on main (`e7c89b5`,
PR #131). Gap 10 422 stripping is on main (`04169f9`,
PR #134). Gap 8 HMAC `5a9f684` (PR #137). Gap 8
canaries `895045a` (PR #140). Gap 8 trip/date/source-version
`606626e` (PR #142). Gap 8 active purge `8fab43b`
(PR #145). 0026 not applied.

## Finding -- Oct 27 2026 -- SPEC-43 Gap 5 SQLCipher merged

Owner Windows checkout of `feat/spec43-g5-sqlcipher` at `c943ebe`
then lock pin `75c4465` (squash-merged to `main` as `9cb2324`,
PR #107):

- `flutter analyze`: 115 infos, no errors
- full `flutter test`: +656 All tests passed
- R17: removed `password:` from `cipher.openDatabase` in
  `offline_open_io.dart`; named test
  `test_production_offline_open_passes_sqlcipher_password` failed;
  restore passed.

`mobile/pubspec.lock` is now tracked (was a local Windows file) and
pins `sqflite_sqlcipher` 3.4.1.

No hosted deploy, APK, or phone acceptance. Owner G0 APK still
waits on hosted Gap 1 JWKS. First phone open of this SHA wipes a
leftover plaintext `travel_buddy_offline.db`.

Genie had no Flutter SDK; Windows ran the gates.

Backup exclusion landed earlier the same day as `1672759` (PR #105).

## Finding -- Oct 26 2026 -- SPEC-43 Gap 12 trip-route ownership merged

Owner Windows checkout of `feat/spec43-g12-deeplink` at `4b4753a`
(squash-merged to `main` as `f486079`, PR #95):

- `flutter analyze`: 115 infos, no errors
- full `flutter test`: All tests passed
- R17: `redirectForTripOwnership` returned null instead of `'/'`;
  `test_foreign_trip_deep_link_is_refused` failed Expected `'/'`
  Actual null. Restored via
  `git checkout -- mobile/lib/routing/trip_route_auth.dart` from
  repo root (pathspec fails if run from `mobile/`); full suite
  green again.

No hosted deploy, APK, or phone acceptance. Gap 12 lock-screen
waits on OS push. Owner G0 APK still waits on hosted Gap 1 JWKS.

Genie Python gates on the branch were green. Flutter SDK was absent
on Genie's machine.

## Finding -- Oct 25 2026 -- SPEC-43 Gap 12 ATS merged

Owner Windows checkout of `feat/spec43-g12-ats` at `cead31f`
(squash-merged to `main` as `be89128`, PR #92):

- `flutter analyze`: 115 infos, no errors
- full `flutter test`: All tests passed
- R17: release `network_security_config.xml` `base-config`
  flipped to `cleartextTrafficPermitted="true"`;
  `test_release_network_security_config_forbids_cleartext` failed
  (expected contains `false`). Restored via
  `git checkout -- mobile/android/app/src/main/res/xml/network_security_config.xml`;
  full suite green again.

No hosted deploy, APK, or phone acceptance. Deep-link ownership
remains. Owner G0 APK still waits on hosted Gap 1 JWKS.

Genie Python gates on the branch were green. Flutter SDK was absent
on Genie's machine.

## Finding -- Oct 25 2026 -- SPEC-43 Gap 12 chat URLs merged

Owner Windows checkout of `feat/spec43-g12-chat-url` at `006ad68`
(squash-merged to `main` as `14ce56d`, PR #89):

- `flutter analyze`: 115 infos, no errors (pre-existing dangling
  library comments, quotes, const)
- full `flutter test`: All tests passed
- R17: `chatRoutePath` appended `?q=` with the named-test question;
  `test_chat_question_is_not_in_route_uri` failed Expected empty,
  Actual `{'q': 'secret ask about hidden courtyard'}`. Restored via
  `git checkout -- mobile/lib/routing/chat_route.dart`; full suite
  green again.
- Gap 6 sign-out still logs ArgumentError for identityScope
  `anonymous:` during wipe. Fail-closed; not a merge blocker.

No hosted deploy, APK, or phone acceptance. ATS XML and deep-link
ownership remain. Owner G0 APK still waits on hosted Gap 1 JWKS.

Genie Python gates on the branch were green. Flutter SDK was absent
on Genie's machine.

## Finding -- Oct 25 2026 -- SPEC-43 Gap 12 cache keys merged

Owner Windows checkout of `feat/spec43-g12-cache` at `282a66b`
(squash-merged to `main` as `290f821`, PR #85):

- focused `flutter test test/spec43_g12_cache_test.dart`: +6
- `itinerary_controller_test.dart`: +9
- `session_start_test.dart`: +8 (SyncEngine network retry logs on
  the fake path)
- `offline_node_outcome_test.dart`: +6
- `spec43_g6_signout_test.dart`: +7. During sign-out, itinerary
  cache writes logged ArgumentError for identityScope `anonymous:`
  (empty id). Tests still passed; fail-closed is intended.
- R17: `getCachedTrip` queried `trip_id` only;
  `test_foreign_identity_cannot_read_cached_trip` failed (expected
  null, got user-a JSON). Restored via
  `git checkout -- mobile/lib/offline/offline_database.dart`;
  focused file +6.

No hosted deploy, APK, or phone acceptance. Chat query strings,
ATS XML, and deep-link ownership remain. Owner G0 APK still waits
on hosted Gap 1 JWKS.

Genie Python gates on the branch were green. Flutter SDK was absent
on Genie's machine.

## Finding -- Oct 25 2026 -- travel-strategy memo adjudicated

Owner asked planning to keep a 25 Oct external travel-product memo
(Google Doc) without treating chat as storage. Useful claims already
matched VISION / MARKET_STRATEGY / DATA_FLYWHEEL: on-trip wedge,
copyable LLM/UI/paywall, low-frequency cold start, sachet
monetization later. False or deferred claims (no offline engine,
immediate MapLibre/ClickHouse/Mem0, silent reflow, Travelogue now,
Dubai-luxury fork) were rejected in HANDOFF. Owner G0 checkpoint APK
is recorded in RELEASE_READINESS: after Gap 12 cache on main plus
hosted Gap 1, not immediately and not after every remaining SPEC-43
gap.

## Finding -- Oct 25 2026 -- SPEC-43 Gap 12 HTTPS merged

Owner Windows checkout of `feat/spec43-g12-https` at `928a5ce`
(squash-merged to `main` as `6f1dab8`, PR #82):

- `git rev-parse --short HEAD`: `928a5ce`
- `flutter analyze --no-fatal-infos`: informational findings only
- focused `flutter test test/spec43_g12_https_test.dart`: +7
- R17: after replacing the API-URL throw block with `return;`,
  `test_release_http_api_base_url_is_rejected` failed (expected
  InsecureTransportError, actual returned null). Restored via
  `git checkout -- mobile/lib/core/env.dart`; focused file +7.
- full `flutter test` was not run for this SHA

Release `assertSecureTransport` in `mobile/lib/core/env.dart` is
called from `main()` after bindings and before Supabase init. Debug
emulator HTTP is unchanged. No hosted deploy, APK, or phone
acceptance. Cache keys, chat query strings, and platform ATS XML
remain.

Genie Python gates on the branch were green. Flutter SDK was absent
on Genie's machine.

## Finding -- Oct 25 2026 -- SPEC-43 Gap 9 signal ownership merged

PR #81 merged to `main` as `163a14c`. `POST /api/v1/signals` rejects a
present `trip_id` that is unknown or not owned, before party_context,
persist, or derive. `derive_arrival_delta` and
`derive_observed_duration` re-check via `services/trip_ownership.py`.

Genie: ruff clean; focused ownership plus signal/party/derive files
green; named R17
`test_foreign_trip_id_is_rejected_and_writes_nothing` failed when the
ingest check was skipped, then the focused file was green after
restore. No Flutter in this slice.

A planning follow-up on the same PR dropped a hardcoded pytest count
in PROJECT_STATUS that had failed `test_living_docs_do_not_hardcode_test_counts`.

## Finding -- Oct 25 2026 -- SPEC-43 Gap 2 RLS merged

PR #80 merged to `main` as `0b8125f`. Additive migration
`0026_spec43_g2_rls.sql` FORCE RLS on personal tables, revokes
anon/authenticated, grants service_role, and replaces 0007 party
`WITH CHECK (true)` with trip_states ownership. Catalog tables stay
SELECT-only. FastAPI is unchanged (service_role).

Genie: ruff clean; pytest 1220 passed / 17 skipped; focused
`tests/test_spec43_g2_rls.py` 69/69. R17:
`test_trip_states_force_rls_is_present_in_0026` failed when FORCE RLS
on trip_states was removed; 69/69 after restore.

No Flutter in this slice. No hosted apply. Before applying 0026 in
the SQL editor, confirm `rolbypassrls` is true for `postgres` and
`service_role` so SECURITY DEFINER `commit_trip_command` still writes
the graph. Two-JWT PostgREST isolation is after that apply.

## Finding -- Oct 24 2026 -- SPEC-43 Gap 6 sign-out merged

Owner Windows checkout of `feat/spec43-g6-signout` at `377f7d8`
passed Flutter gates before squash-merge:

- focused `flutter test` of `spec43_g6_signout_test.dart`: +7 all passed
- full `flutter test`: +617 all passed
- `flutter analyze --no-fatal-infos` was infos-only on the earlier
  compile-fix SHA `aaee532` (114 findings); later commits were tests
  only

PR #79 merged to `main` as `c65261c`. Profile Sign Out halts sync,
wipes every local table including outbox, signs out GoTrue, mints a
new anonymous JWT, invalidates identity-scoped providers, and
navigates to `/`.

The named R17 test
`test_sign_out_does_not_upload_prior_outbox_under_new_identity` exists
and passed in the green focused file. The owner did not run the
temporary-skip-outbox-delete sabotage drill on the laptop.

Genie Python gates on the original branch were green. No hosted
deploy, APK, or phone acceptance was performed for this SHA. Do not
deploy Gaps 1/6 until Anonymous sign-ins and Cloud Run JWKS env are
set.

## Finding -- Oct 24 2026 -- SPEC-43 Gap 1 anonymous JWT merged

Owner Windows checkout of `feat/spec43-g1-anon-jwt` at `fb40bbe`
passed Flutter gates before squash-merge:

- `flutter analyze --no-fatal-infos`: 115 informational findings
- focused `flutter test` of `spec43_g1_anon_jwt_test.dart`,
  `api_client_test.dart`, and `device_identity_test.dart`: all passed
- full `flutter test`: +610 all passed

PR #78 merged to `main` as `2460edf`. The slice issues a Supabase
anonymous JWT at startup, sends only `Authorization: Bearer`, and
verifies JWKS (issuer, audience, expiry, subject, role, kid).
`Authorization: Anonymous <uuid>` is 401. The device UUID stays a
non-secret diagnostic id.

Genie Python gates on the branch were green. GitHub `postgres-proof`
stayed red on the known apt baseline; that job is out of this slice.
No hosted deploy, APK, or phone acceptance was performed for this SHA.
Do not deploy until Anonymous sign-ins are enabled and Cloud Run has
JWKS URL plus issuer. Profile sign-out remains navigation-only (Gap 6).

## Finding -- Oct 24 2026 -- trip-private uncatalogued Add merged

Owner Windows checkout of `feat/spec42-uncatalogued-add` at `3f6c79e`
passed Flutter gates before squash-merge:

- `flutter analyze --no-fatal-infos`: informational findings only
- focused `flutter test` of `spec42_uncatalogued_add_test.dart`: all passed
- focused catalog Add / Move / Ask-to-Add widgets: all passed
- full `flutter test`: all passed

PR #77 merged to `main` as `05d917e`. The slice adds confirm-only
`add_activity` plus `mode=uncatalogued_add`: one trip-private node, null
`venue_id`, required dwell, no catalog write. Matching catalog names
refuse. Flutter empty-day sheet has a not-in-catalog path and never
sends coordinates.

Genie Python gates on the branch were green. No hosted deploy, APK, or
phone acceptance was performed for this SHA. Unknown-time excursions
remain later. Catalog `direct_add` still uses `_make_node`, which
requires lat/lng.

## Finding -- Oct 24 2026 -- empty-day catalog Add merged

Owner Windows checkout of `feat/spec42-empty-day-add` at `5bb6a60`
passed Flutter gates before squash-merge:

- `flutter analyze --no-fatal-infos`: informational findings only
- focused `flutter test` of `spec42_direct_add_test.dart`: all passed
- focused Move / Ask-to-Add / What Now widgets: all passed
- full `flutter test`: all passed

PR #76 merged to `main` as `b6ddecf`. The slice adds empty-day
`Add activity`, `GET /trip/{id}/add_candidates`, and confirm via
`add_activity` plus `mode=direct_add`. Listing and apply share one
evaluator. 422 refusals write nothing. Offline tap does not open the
sheet.

Genie Python gates on the branch were green. GitHub `postgres-proof`
stayed red on the known apt baseline; that job is out of this slice.
No hosted deploy, APK, or phone acceptance was performed for this SHA.
Catalog confirm still uses `_make_node`, which requires lat/lng; a true
empty day with a no-coordinate catalog row can pass listing and crash
apply. That is a recorded remainder, not this merge.

## Finding -- Oct 22 2026 -- thin typed Move merged

Owner Windows checkout of `feat/spec42-move-thin` at `d1bbcdc` passed
Flutter gates before squash-merge:

- `flutter analyze --no-fatal-infos`: informational findings only
- focused `flutter test` of spec42 Move, Ask-to-Add, and SPEC-46 What
  Now: all passed after remainder 1 settled the cancel-sheet animation
- full `flutter test`: all passed

PR #75 merged to `main` as `e51513e`. The slice adds `move_activity`:
one flexible node to an explicit date and named slot, same `node_id`.
Locked/booking targets return 409 before quota. Other refusals return
422 with no write. Overflow and detail Move; offline refuses without
enqueue.

Genie Python gates on the branch were green. No hosted deploy, APK, or
phone acceptance was performed for this SHA. Empty-day Add chrome and
uncatalogued nodes remain. Neighbours without coordinates can still
succeed because walking is skipped; that is a recorded remainder, not
this merge.

## Finding -- Oct 21 2026 -- thin typed Ask-to-Add merged

Owner Windows checkout of `feat/ask-to-add-thin` at `d551b72` passed
Flutter gates before squash-merge:

- focused `flutter test` of `spec_ask_to_add_test.dart` and
  `spec46_what_now_test.dart`: all passed
- full `flutter test`: all passed

PR #74 merged to `main` as `0344b4b`. The slice lets a live What Now
card confirm one catalog venue onto the trip (`event_type=add_activity`
with `preferences.mode=ask_to_add` and required `venue_id`). Bare
`add_activity` is refused. History cards stay display-only. Offline
refuses without enqueue.

Genie Python gates on the branch were green. No hosted deploy, APK, or
phone acceptance was performed for this SHA. Empty-day Add chrome,
polished Move, and uncatalogued nodes remain later slices.

## Finding -- Oct 19 2026 -- SPEC-46 What Now Phase A merged

Owner Windows checkout of `feat/spec46-phase-a-what-now` at `e664f06`
passed Flutter gates before squash-merge:

- `flutter analyze --no-fatal-infos` on `lib` plus SPEC-25 envelope,
  durable-thread, and SPEC-46 widget tests: informational findings only
- focused `flutter test` of those files: all passed
- full `flutter test`: all passed

PR #73 merged to `main` as `d1df944`. The slice adds deterministic no-GPS
What Now on trip-scoped Ask (`preferences.mode=what_now`), shared
`fits_next_lock`, Flutter sheet plus display-only WhatNowBubble, and
offline refuse that matches SPEC-25 (user row only, no `sendEvent`).

Genie Python gates on the branch were green. GitHub showed 8 of 9 checks
on the merge; treat the red check as CI baseline unless a later proof
shows an application regression. No hosted deploy, APK, or phone
acceptance was performed for this SHA. Phase B GPS remains blocked on
SPEC-43.

## Finding -- Oct 17 2026 -- SPEC-25 field intents and durable threads

The owner verified the SPEC-25 Phase C branch at `4049ab4` on Windows.
`flutter analyze --no-fatal-infos` exited successfully with informational
findings. Focused durable-thread unit, widget, Ask-envelope, node-outcome, and
SPEC-30 widget tests passed. The full Flutter suite completed with 562 passing
tests.

PR #72 merged to `main` as `7d825c0`. The merged slice includes grounded
field-priority intents, identity-scoped device-local SQLite threads, History
and New conversation actions, typed envelope round-trip, display-only
historical proposals, and offline refusal without an assistant row.

GitHub's only red PR check was `postgres-proof`, failing during the existing
pgvector package installation step before SQL proofs. The application branch
did not change PostgreSQL migrations or the proof workflow. This remains CI
infrastructure baseline evidence, not a SPEC-25 product failure.

No hosted deploy, APK, or phone acceptance was performed for this slice.
SPEC-43 still blocks non-owner distribution and production LLM processing of
personal trip data.

## Finding -- Oct 11 2026 -- owner Laos field use and cross-trip chat review

The owner used the frozen APK during the Oct 2-9 Laos trip and reported 26
observations. This is owner-reported qualitative evidence from one traveller,
not instrumented retention evidence or a non-owner acceptance result.

Observed trust failures:

- first open showed more than 20 notifications; some actions worked and some
  did not;
- old schedule reviews remained visible;
- generic `Did it happen?` outcome copy did not fit flights, hotels, or tours;
- some swaps returned no usable candidates, and schedule restrictions blocked
  ordinary day changes;
- excursion cards without start/end windows could not support honest conflict
  detection.

Observed itinerary failures:

- the generated day was too dense for arrival heat, naps, rain, fatigue, and
  spontaneous local choices;
- the traveller needed Move across time/day/meal slots and Add for new stops;
- hotel staff and local discovery displaced app recommendations;
- Kuang Si, Pak Ou, Blue Lagoon 2/3, Papao Lao-Thai, and practical arrival
  information exposed catalog or pack gaps; Wat Xieng Thong was catalogued but
  did not reach the itinerary;
- useful execution guidance was missing: route order, walk versus taxi,
  coffee/rest stops, dress, SIM, transport, payment, and booking logistics.

The owner also supplied the full Laos and China Gemini threads. The reviewed
exports contained 65 Laos turns and 73 China turns. Across both trips the
repeated job was a persistent trip-scoped conversation that remembered booking,
party, hotel, completed-stop, weather, fatigue, and transport changes; answered
`what now/today/tonight`; compared concrete options; and provided operational
next steps. China added family-interest coordination, station/entrance precision,
payment/app troubleshooting, and menu/photo-assisted ordering.

Gemini also produced confident or potentially stale claims about official
channels, geography, stations, hours, prices, rules, venues, and safety. This
supports broad grounded Ask, not a generic unconstrained chatbot. The accepted
direction is:

- sparse offline trip spine plus intentional gaps;
- one durable trip-scoped Ask surface;
- What Now/Rescue as structured Ask results;
- explicit Add and Move commands with confirmation and no silent reflow;
- sourced answers, named unknowns, and authoritative handoff/refusal where the
  repository cannot support a claim.

This evidence validates important jobs, not the moat. It does not prove
retention, ranking quality, or that 100 venues per city is the right target.
Measure 3-5 feasible, trustworthy options in common decision cells instead.

## Finding -- Sep 27 2026 -- SPEC-44 field APK and owner phone evidence

Owner Windows checkout was `9a7b9d9` (PR #67). Hosted migration 0025
sentinels passed and its bounded-input RPC guard returned PostgreSQL `22023`.
Cloud Run revision `travel-buddy-00012-8wv` served all untagged traffic at
`https://travel-buddy-196190001420.asia-south1.run.app`; the old
`g0fix0924` tag remained on `00009-qek` at zero percent for rollback.

The signed release APK SHA256 was
`bd935bf2654b17be17f27acedc5ad449e8ce5f67d390a4b35e4e4d68c1df0e2b`.
The owner cleared package data before installing it. Laptop backend tests
passed after excluding two known local-time/worktree failures; Flutter
analysis exited successfully with informational findings and the full Flutter
suite ended successfully.

Owner phone screenshots show a fresh Oct 2-9 Laos corridor with Vientiane,
Vang Vieng, and Luang Prabang sections; date headers; typed meal slots; place
details; confirm-before-mutate swap candidates; schedule-issue details; one
Ask composer; a driver card; booking cards; and a saved itinerary after
airplane mode. Sync Status while offline showed pending work, no permanent
failures, and the expected network error. Owner later reported Force sync
drained after reconnect (Pending to empty, no permanent failures). No drain
screenshot was captured.

The weather card named OpenWeather and showed a current source age. This is
evidence that the hosted OpenWeather forecast path returned provider data:
an absent key returns an empty unconfigured state and provider failure returns
503 or an unexpired cache. The screenshot is not a raw-provider audit.

Record, do not fix in the departure freeze:

- Ask conversations need durable, trip-scoped history and a visible way to
  reopen prior threads. A traveller may need an answer hours later at the
  venue. Current Flutter messages exist only in the open Chat screen.
- Place details should offer a small set of useful, catalog-backed question
  prompts. Prompt answers should be deterministic or cached when the catalog
  already answers them; only a genuinely new follow-up may reach a model after
  the SPEC-25 and SPEC-43 gates.
- Weather alerts need a drill-down showing the forecast trend across the
  relevant day/window, plus a clearly attributed external forecast link.
  This should reuse fetched forecast blocks and must not invoke an LLM.
  Structural itinerary changes remain explicit user-confirmed actions.
- A hotel stay saved from Add Booking was observed with a Flight chip
  (Salana Boutique Hotel). Treat as a niggle unless it blocks travel.

## Finding -- Sep 25 2026 -- SPEC-45 Phase A laptop Flutter verified

Merged `feat/spec45-phase-a-friction` to `main` as `7939565`
(feature head `61b07d0`). Owner Windows Flutter 3.44.8 / Dart 3.12.2
at `61b07d0`:

- `flutter analyze --no-fatal-infos`: informational lints only
  (106 issues). Unused-import warnings from `2fdc278` are gone.
- `test/spec10_hotel_stay_display_test.dart` and
  `test/spec41_named_slots_test.dart` ended `All tests passed!`
  (the remainder-4 regressions).
- Full `flutter test` ended `All tests passed!`. Logged
  SyncEngine / persist-loved / closed-database lines match prior
  intentional failure-path tests and did not fail the suite.

Do not call SPEC-45 phone-passed from this laptop run. Phone chrome
evidence later landed 2026-09-27 on APK `bd935bf2...` (see finding
above).

Untracked Windows files (`mobile/pubspec.lock`, generated l10n,
`.worktrees/`) were present and were not part of this merge.

## Finding -- Sep 26 2026 -- living docs track SPEC-45/46/47

`docs/specs/SPEC-45-on-trip-visible-surface.md`,
`SPEC-46-what-now-foreground-context.md`,
`SPEC-47-data-operations-workbench.md`, and
`docs/DATA_FLYWHEEL_OPERATING_MODEL.md` are now tracked so
`test_docs_hygiene` SPEC-reference resolution matches the living
docs. SPEC-45 Phase A remains implemented on `main` (`7939565`);
phone APK retest later landed on 2026-09-27 (see finding above).
SPEC-44 Phase A later merged as PR #67 (`9a7b9d9`); hosted 0025 is
applied.

## Finding -- Sep 25 2026 -- G0 field-fix-2 merged; laptop Flutter verified

Merged `feat/g0-field-fix-2` to `main` as `b8cf305` (feature head
`1b6fce3`). Owner Windows laptop on `1b6fce3`: `flutter analyze`
infos only (the three `invalid_null_aware_operator` warnings from
`6b3c840` are gone); targeted G0 files and full `flutter test`
passed. Do not call G0 passed. Hosted Cloud Run and signed APK are
still the previous revision until an explicit deploy. Phone matrix
needs a fresh Laos 2+2+4 trip after that APK: eight days, booking
city ownership, typed swap, honest missing-coord hotel warning,
offline restart.

## Finding -- Sep 24 2026 -- G0 field-fix Flutter green on db754d9

Owner Windows worktree `.worktrees/verify-g0-db754d9` at
`db754d9` (later merge `2ab8d57`). `flutter analyze`: infos only
(prefer_const_constructors class; no unused-import warning).
`flutter test` on spec10, spec17, spec36: all passed.
Full `flutter test`: all passed. Hosted Cloud Run and signed APK
remain the previous G0 revision. Phone retest of slot order, swap
sheet, and hotel cards is still owed after an explicit deploy.

## Finding -- Sep 20 2026 -- named slots Flutter green on f1feb17

Owner Windows on `feat/spec41-named-slots` at `f1feb17`.
`flutter analyze`: 0 errors, 0 warnings (infos only; same class as main).
`flutter test test/spec41_named_slots_test.dart
test/spec10_hotel_stay_display_test.dart
test/features/itinerary/date_scope_test.dart`: all passed.
Full `flutter test`: all passed. Hosted API and signed APK remain
unverified.

## Finding -- Sep 20 2026 -- hotel stay Flutter green on 1f251a3

Owner Windows on `feat/spec10-hotel-stay-display` at `1f251a3`.
`flutter analyze`: 0 errors, 0 warnings (infos only; same class as main).
`flutter test test/spec10_hotel_stay_display_test.dart
test/features/itinerary/date_scope_test.dart`: all passed.
Full `flutter test`: all passed. The `29509a0` compile error
(`nodeKeys.putIfAbsent` on a public nullable field) is closed.
Hosted API and signed APK remain unverified.

## Finding -- Sep 19 2026 -- pytest on main 3e5ec6d green

Owner Windows after fast-forward to `3e5ec6d`: `pytest -q` 817 passed,
13 warnings, 0 failed. The two `ef5f4d0` failures are closed. Flutter Ask
envelope tests already passed earlier the same day. Hosted Ask and signed
APK are still unverified on this SHA.

## Finding -- Sep 19 2026 -- pytest on main ef5f4d0, two remaining

Owner Windows after fast-forward to `ef5f4d0`. The four env-guard failures
from `a586e78` are gone. Two remain:

- `test_empty_string_api_key_is_unconfigured`: `WeatherProvider(api_key="")`
  is unconfigured; `api_key=None` still uses `.env` and is configured. That
  is the `933c705` contract (`None` means settings). The alerts test still
  asserted None is unconfigured.
- `test_living_docs_do_not_hardcode_test_counts`: PROJECT_STATUS sequence
  item 9 said "18 passed" (R16).

Swap LLM and empty-string weather guards held.

## Finding -- Sep 19 2026 -- SPEC-25 merged; four pytest fails were env-guards

Owner Windows on `feat/spec25-grounded-ask` `a586e78`:
`flutter test test/spec25_ask_envelope_test.dart` 18 passed.
`pytest -q` 4 failed / 755 passed / 13 warnings: empty OpenWeather key and
swap LLM with keys loaded. Those four are the `933c705` guards, not SPEC-25
regressions.

Merged `feat/spec25-grounded-ask` to main as `30a4270`. One conflict:
keep `parse_destination_wall_time` import beside Ask. Planning did not
re-run pytest after the merge. Next laptop check is `pytest -q` on main.

## Finding -- Sep 19 2026 -- laptop pytest on feat/spec10-booking-local-time

Owner Windows PowerShell on `feat/spec10-booking-local-time`. Booking slice
green; full suite had four failures from live `.env` keys, not from the
naive-as-UTC fix.

Passed:

- `pytest -q tests/test_spec10_booking_local_time.py` -- 11 passed
  (including naive 18:02 round-trip). LiteLLM event-loop DeprecationWarning
  only.
- `pytest -q tests/test_spec10_flight_hotel_anchors.py tests/test_booking_anchors.py`
  -- 49 passed.

Full `pytest -q -ra`: 4 failed, 748 passed. Failures:

- `test_no_openweather_key_returns_unconfigured_empty` and
  `test_empty_string_api_key_is_unconfigured`: `WeatherProvider(api_key="")`
  still uses `settings.openweather_api_key` because empty string is falsy
  (`api_key or settings.openweather_api_key`). Laptop has a real OpenWeather
  key, so `is_configured` stays true and alerts return `available`.
- `TestSwapStateMachine.test_swap_invokes_no_llm` and
  `TestStateMachineSwap.test_no_maps_no_llm_on_swap`:
  `_node_generate_response` calls `generate_itinerary_response` when
  `settings.litellm_api_key` or `settings.gemini_api_key` is set. Swap still
  HTTP 200 with canned fallback after the mock/await failure. Genie CI
  without those keys would not take that branch.

Do not treat these four as a booking-time regression. Flutter and the
manual hotel card were still owed at that moment.

## Finding -- Sep 19 2026 -- laptop UI 18:02 pass; analyze infos-only

Owner Windows desktop against local uvicorn on
`feat/spec10-booking-local-time` with `TB_ALLOW_ANONYMOUS=true`.

Hotel timezone:

- Add Booking check-in 2/10/2026 18:02, check-out 3/10/2026 15:00.
- Itinerary showed the hotel at 18:02 on Friday 2 October, with Saturday
  3 October starting below. The old 01:02 Oct 3 shift did not recur.
- Card still shows a single time, not both endpoints. One save used title
  Dhavara Boutique Hotel in the form and New Hotel - OYO on the card;
  conversion is proven, identity of every save is not.

Auth:

- First Flutter run without `TB_ALLOW_ANONYMOUS` got Session expired and
  `/trips` 401. Health was 200. Restarting uvicorn with
  `TB_ALLOW_ANONYMOUS=true` and JWT unset unblocked the app.

Flutter:

- `flutter test` -- 420 passed. Logged sync/outbox errors were
  failure-path tests.
- `flutter analyze --no-fatal-infos` -- 97 infos, 0 errors, 0 warnings.
  Existing dangling-doc and prefer_const noise. Not a hotel-time
  regression. Do not churn them in the env-guards slice.

Booking reflow / hotel coords (not this merge):

- 11:00 flight left earlier activities in place plus "conflicts with a
  scheduled flight" warnings (`pack_day` remainder).
- "cannot return to the hotel in time" on Champa Lao: add_booking sends
  no lat/lng; `violates_hotel_return` treats missing hotel coords as
  ineligible.
- Destination list still shows Up to N days (SPEC-42). Closed on main
  `17e58ac`; owner Windows flutter test green on `adc99d2`. Add/Move remain.

Configured-key suite still red at that finding. Follow-up
`docs/briefs/GENIE_CONFIGURED_ENV_GUARDS.md` landed as `1757daf` on
`feat/spec41-configured-env-guards`. Planning review: weather empty-key
is correct; swap canned return is *before* `no_candidates` and can claim
a swap that did not apply. Remainder brief:
`docs/briefs/GENIE_SWAP_NO_CANDIDATE_COPY.md` landed as `ca3074f`. Merged
to main as `933c705` (includes `1cd7c6a` wall-time conversion).

## Finding -- Sep 19 2026 -- merged destination-local times and env guards

On main as `933c705`. Owner Windows already verified 18:02 Vientiane hotel
on `1cd7c6a`. Planning accepted `ca3074f` swap-order proof. Remaining
unverified on this SHA: full `pytest -q` with keys loaded, hotel checkout
UI, hotel geocode, named slots.

## Finding -- Sep 18 2026 -- old-APK itinerary and booking field session

Owner exercised the prior signed Android APK; this is product evidence from an
older build, not verification of current main.

- One swap returned "No alternative venues found nearby." The target was about
  23 km away. The refusal is the correct safe outcome, but the screenshot does
  not prove distance was the exclusion reason; hours, region, identity,
  duplication, reachability, or sparse catalog could also remove every
  candidate. A future refusal detail should expose a privacy-safe reason count.
- Destination cards and the date picker showed catalog-derived limits such as
  "Up to 2 days" and "Maximum 2 days for this destination." Owner wants all
  destination-specific date caps removed. SPEC-42 now requires an uncapped
  user-facing trip span separated from auto-fill capacity; only a high API
  abuse/accident bound may remain.
- Itinerary cards looked tappable but only their small action icons responded.
  VISION now requires a tap-open offline place-detail surface with grounded
  summary, attributed photo when available, and sourced, freshness-stamped
  insider tips. A decorative flip alone is not the contract.
- Flexible activity times displayed minute-level precision, and some four-stop
  days ended around 12:30. SPEC-41 now requires named slots (morning tour,
  lunch, afternoon/evening tour, dinner), whole-day excursion occupancy, and
  booking-derived remaining slots on travel days. Exact times stay on locked
  bookings only.
- Real Agoda email and flattened PDF text did not produce a useful parse.
  SPEC-10 now treats parser perfection as field-corpus work and sequences
  native share/PDF/OCR before any privacy-reviewed forwarding mailbox.
- A hotel entered as Oct 2 18:02 check-in and Oct 3 15:00 check-out rendered as
  a single Oct 3 01:02 anchor. The exact +7-hour shift is strong evidence of
  local-wall-time/UTC double interpretation; the single card also hides the
  stay interval. Reproduce on current main. SPEC-10 now requires both endpoints,
  covered-date rendering, one conversion boundary, and reviewed arrival/
  departure intent before itinerary reflow.

## Finding -- Sep 17 2026 -- SPEC-10 flight/hotel remainder merged to main

Owner accepted the scheduler slice as production-ready. Merged
`feat/spec10-flight-hotel-anchors` (`6cb7c05`) to main as `e7a0457`.
`pack_day` is still unwired; SPEC-10 stays PARTIAL. No deploy or APK.
SPEC-25 stays on `feat/spec25-grounded-ask` `a586e78` until laptop
`pytest -q` and `flutter test mobile/test/spec25_ask_envelope_test.dart`.
Planning did not re-run pytest.

## Finding -- Sep 17 2026 -- SPEC-10 flight/hotel remainder reviewed, then merged

Planning review of `feat/spec10-flight-hotel-anchors` `6cb7c05`. Scheduler and
swap enforce a 150-minute pre-flight cutoff and hotel morning origin / 21:00
local return. `hotel_morning_origin` returns None outside covered dates.
Deterministic `replacement_venue_id` swap proof asserts venue_id/name change
and hotel-origin walking. `pack_day` is still unwired; SPEC-10 stays PARTIAL.

Genie reported 736 pytest passed, 5 skipped, 40 SPEC-41 reachability tests,
ruff clean. The planning agent did not re-run pytest or Flutter. Later the
same day the owner merged this branch to main as `e7a0457`.

SPEC-25 remains on `feat/spec25-grounded-ask` `a586e78`, Flutter UNVERIFIED.

## What cannot be verified without a device or credentials

| Area | Unverified since | Verify with |
|---|---|---|
| 0015/0017 CHECK validation | Migrations applied device day 2026-08-17 | Deliberate `VALIDATE CONSTRAINT` remains deferred until distinct-value review; this is not an unapplied-migration gap |
| The five Supabase tests | ran green 2026-08-17 | `280 passed` suite with TB_SUPABASE_URL; see finding below |
| Flutter client follow-ups | Aug 30 2026 Windows run | Windows desktop or Android. Chrome is layout-only while web SQLite remains experimental. Profile/Skip exact errors remain open; durable hearts passed Aug 30 |
| PowerShell scripts | Aug 9 | `.\scripts\smoke-test.ps1` on Windows |
| Laptop-feedback product gaps | Sep 5 2026 | Multi-night hotel UI and real location remain open. Hotel Rescue 6C is canceled by owner decision; remove the duplicate shortcut but keep hotel driver cards and offline cache. Windows Maps fallback and SPEC-32 Laos create were verified Sep 5 |
| SPEC-36 corridor implementation | Merged PR #55 `1f2c43d`, Sep 7 2026 | Owner Windows create and swap done. Phone corridor also passed 2026-09-13 |
| Hosted API for phone field test | Closed 2026-09-14 | Cloud Run `travel-buddy-00004-62g` from `fefc4ec`. Earlier SPEC-37 revision was `travel-buddy-00003-5bc`. See HOSTED_STATE.md |
| Installable independent phone build | Closed 2026-09-14 | Signed release APK from `fefc4ec` with hosted `TB_API_BASE_URL`; app id `com.vneogi.travelbuddy` |
| Final phone airplane-mode acceptance | Closed 2026-09-13 | Owner reported pass; screenshots show airplane itinerary plus sync queue then drain. See finding below |
| Dubai row contents, including AED magnitudes | Cleared Aug 17 2026 | 16 Dubai venues live (null price_band). dubai_dishes=0 -- nothing to inspect for AED; food data is greenfield |
| `pg_description` non-ASCII | Cleared Aug 17 2026 | Step 7c returned 0 rows |

The five Supabase integration tests ran green on device day 2026-08-17 with
`TB_SUPABASE_URL` set (`280 passed` suite). Remaining credential-gated gaps
are smoke-test.ps1, any unrecorded Anonymous E2E, and deliberate VALIDATE of
NOT VALID CHECKs. Hosted migration and provider state is maintained only in
`docs/HOSTED_STATE.md`.

## Finding -- Sep 14 2026 -- SPEC-40 merged and laptop Flutter gates passed

PR #61 squash-merged to `main` as `ebdea52`. Post-merge GitHub checks passed:
lint, backend test, pytest, Docker build, Flutter, Android compile, and main
image build. Automated deploy correctly skipped.

Before the merge, the owner updated the Windows checkout to the reviewed PR
head and ran Flutter 3.44.8 / Dart 3.12.2:

- `flutter analyze --no-fatal-infos` exited successfully with informational
  lints only;
- SPEC-40 wizard, model, and Home focused suites passed;
- the full Flutter suite ended `+376: All tests passed!`.

The logged `Persist loved error: type 'Null' is not a subtype of
type 'Future<void>'` came from an intentional failure-path test and did not
fail the suite.

Not yet done for `ebdea52`: Cloud Run deployment, signed release APK, or phone
acceptance of the guided Create flow. The owner chose to defer that APK until a
later coherent reliability batch unless a standalone SPEC-40 phone checkpoint
is needed.

## Finding -- Sep 14 2026 -- Agoda paste, schedule issues, and canned Ask

Owner browsed an Android build from roughly twelve hours earlier; the exact APK
SHA was not recorded. These screenshots are product evidence, not verification
of the later SPEC-40 branch.

- Add Booking was tested with Agoda confirmation output. The earlier successful
  parser evidence used a Booking.com Mad Monkey confirmation. The Agoda fragment
  did not fill the hotel reliably. The screenshot contains a booking-reference
  footer but no property name or stay dates, so those missing values cannot be
  inferred honestly. Provider-aware partial extraction is now a SPEC-10
  remainder; SPEC-39 remains deferred PDF/OCR intake.
- The Schedule issues sheet showed eight saved-hours warnings, including night
  markets and restaurants placed in morning slots. Owner correctly questioned
  why a venue known to conflict with the proposed time was recommended first.
  Hard hours, timezone, lock, and reachability feasibility plus staged ranking
  are specified in SPEC-41. This is separate from weather Heads-up frequency.
- Trip Chat returned the deterministic region fallback beginning "Based on your
  query..." and directing the traveller to check with the venue. The Flutter
  composer is wired to the backend; this is not proof of an LLM-backed or
  catalog-grounded answer. Grounded trip-scoped Ask is a SPEC-25 remainder.

Do not treat any of the three as closed until a current hosted revision and APK
pass their spec-specific acceptance checks.

## Finding -- Sep 14 2026 -- SPEC-38 Cloud Run and Android phone pass

Owner Windows laptop at `main` `fefc4ec` (PR #59 squash). Cloud Run deploy
`--source .` produced revision `travel-buddy-00004-62g` serving
`https://travel-buddy-196190001420.asia-south1.run.app`. `GET /api/v1/health`
returned HTTP 200. Signed `app-release.apk` built with that
`TB_API_BASE_URL` and `adb install -r` succeeded on device
`49261FDKD001JM`.

Owner reported the session looked fine. Screenshots show:

- Corridor form advertises 8 days total and per-city caps (Vientiane 4,
  Vang Vieng 3, Luang Prabang 4).
- Created trip listed as Fri Oct 2, 32 stops.
- Home Up next is COPE Visitor Centre at 9:00 AM.
- Vientiane section dated 2026-10-02 to 2026-10-03; Luang Prabang
  2026-10-06 to 2026-10-09 with a Friday 9 October header.
- Pending cards expose cancel. ICT morning times.
- Airplane-mode driver card for Ban Anou Night Market still readable.

Not claimed from these shots: Keep vs confirm-cancel, alert View stop /
Review alternatives, or a refused 4-day Vang Vieng / 9-day total create.

Owner product note, deferred: single-city "Create a trip" still picks one
start date (SPEC-32). Start and end dates belong in a later Create Trip
spec with party and interest screens. PDF import remains deferred.

## Finding -- Sep 13 2026 -- SPEC-37 hosted API and Android phone pass

Owner Windows laptop at `main` `f6f2f0c` (PR #57 squash). Cloud Run deploy
`--source .` produced revision `travel-buddy-00003-5bc` serving
`https://travel-buddy-196190001420.asia-south1.run.app`. `GET /api/v1/health`
returned HTTP 200. Signed `app-release.apk` built with that
`TB_API_BASE_URL` and `adb install -r` succeeded on device
`49261FDKD001JM`.

Owner reported the installed and offline session worked end to end. Screenshots
show:

- Profile API Host is the Cloud Run hostname (not localhost).
- Device ID `d7cf8b44-1cb1-4028-ae5f-b6505b75423c`.
- Home Up-next and itinerary rails at 09:00 / 10:30 ICT, not 02:00 UTC.
- Driver card native script plus Open in Maps opening Talat Sao in Vientiane
  with the venue title on the pin.
- Compact "N schedule issues" sheet instead of a giant Heads-up banner.
- City sections (Vientiane, Luang Prabang) and hearts/swap UI.
- Airplane-mode itinerary still readable; Sync Status queued then later
  drained with no permanent failures.

Subsequent screenshots captured the Ask text. Both food questions returned the
deterministic Vientiane router fallback ("check with the venue directly"), not
an LLM-generated or corpus-grounded answer. It no longer leaked Dubai content,
but LLM-backed Ask is not verified and is deferred to the grounded SPEC-25
phase. This does not reopen the SPEC-37 delivery gate: hosted transport,
installed launch, destination time, maps hand-off, and offline cache passed.

Not recorded here: APK SHA-256 (owner did not paste `certutil`), and Cloud
Run startup booleans (not pasted for this revision). Opening-hours warnings
at morning slots (for example Ban Anou at 10:30) are catalog-hours vs
schedule, not a timezone regression.

The Sep 12 `example.invalid` debug APK remains a compile proof only.

## Finding -- Sep 12 2026 -- Windows debug APK compile proof

Owner Windows (Flutter 3.44.8 stable, Android SDK 36, Android Studio JDK for
Flutter). Working tree on `feat/spec37-phone-field-test` at `b248ce0` plus a
locally generated `mobile/android/` (not yet the GitHub tree).

`flutter create . --platforms=android --org com.vneogi --project-name travel_buddy`
was required because CI-generated Android and the Python-written platform both
failed. After setting applicationId `com.vneogi.travelbuddy`, INTERNET on the
main manifest, minify/shrink off, and rewriting `app/build.gradle.kts` without
a UTF-8 BOM:

- `flutter test` passed
- `flutter build apk --debug --dart-define=TB_API_BASE_URL=https://example.invalid`
  produced `mobile/build/app/outputs/flutter-apk/app-debug.apk`

This is not hosted API evidence and not phone acceptance. Do not install that
debug APK as the Laos field build.

## Finding -- Sep 6 2026 -- hosted schema and provider credentials verified

Owner-provided live SQL exports establish that migrations 0019 through 0024
are applied. Signal sentinels exist for `prompt_dismissed`,
`driver_card_shown`, `name_confirmed`, `booking_added`, and `session_start`;
the 0021 and 0022 `trip_node` column sentinels exist. The live
`hybrid_venue_search` identity arguments include the seventh
`filter_geo_region text` parameter, clearing the old 0023 gap.

Windows PowerShell provider smoke tests also returned Google Distance Matrix
status OK with a real route and traffic duration, and OpenWeather code 200
with 40 forecast periods. This proves `TB_GOOGLE_MAPS_API_KEY` and
`TB_OPENWEATHER_API_KEY` were present and provider-authorized in that local
process. It does not prove hosted deployment configuration. Secret values and
full responses are deliberately not recorded.

The Google key used during troubleshooting was exposed outside `.env`; rotate
and restrict it before production use, then rerun the safe summary-only test in
`docs/HOSTED_STATE.md`.

## Finding -- Sep 6 2026 evening -- SPEC-36 Flutter on Windows

Owner ran `flutter analyze --no-fatal-infos` and `flutter test` from
`mobile/` on `feat/spec36-laos-corridor`. The paste did not include
`git rev-parse HEAD`; last SHA confirmed on that laptop earlier was
`6f74816` unless a pull to `b9931e1` ran in between.

Analyze: one warning, unused import `../data/models.dart` in
`lib/widgets/city_section.dart`. Remaining findings were infos. That
warning is enough for CI `flutter analyze --no-fatal-infos` to fail.

`flutter test`: all tests passed. Do not treat the console chatter from
SyncEngine, Sqflite closed-db, or persist-loved Null as failures; those
tests continued. Three-city UI create landed later the same evening; see
the corridor finding below.

## Finding -- Sep 6 2026 evening -- corridor create and Heads-up spam (Windows)

Source: owner PDF `Testing 6th Sep V1.2.pdf`.

Passed:

- Corridor date form showed Vientiane, Vang Vieng, and Luang Prabang
  (not truncated "Vang" / "Luang").
- Owner used 2 Oct-3 Oct, 4 Oct-5 Oct, 6 Oct-8 Oct 2026 (7 days).
- Create produced one trip with three city sections.
- Swap worked.

Failed product behaviour (not a SPEC-36 create bug):

After swap, many long "Heads-up" surfaces stacked. Owner rule, recorded
here so it is not lost:

1. Show at most one reminder, two only if both are immediately useful.
2. Short copy. No long advisory prose.
3. Bind to the immediate next stop, not every later city or forecast block.
4. If today is more than three days before the trip start date, show no
   departure reminders and no weather Heads-up cards.

This is SPEC-29 / SPEC-35 / SPEC-22 interruption-budget work. The itinerary
currently renders every visible SPEC-29 alert card. A seven-day Laos corridor
in October, viewed on 6 Sep, is more than three days out and should have been
silent. SPEC-36 is merged; this finding is next after SPEC-37 only if it
blocks the field test, otherwise after the phone gate.

Minor: form dates are D/M/YYYY and city headers are YYYY-MM-DD.

## Finding -- Sep 5 2026 -- Laos create and swap (Windows)

Recorded against `main` at `f84d981` with the Supabase backend, anonymous
identity enabled, JWT auth disabled, and 74 live venues.

Passed:

- Catalog-backed Luang Prabang trip creation rendered real local venues.
- Driver cards rendered local script and were useful.
- Swap search returned flat, renderable Laos venue results.

Failed or misleading:

- Confirming a SwapSheet choice posted `swap_activity` successfully but did
  not necessarily apply the venue that was tapped. The client sent the old
  node's vibe tags but no replacement venue ID, causing the backend to run a
  second search and potentially select the original venue.
- The current venue could appear among its own replacement options.
- SwapSheet showed filter chips whose callbacks were empty.
- Windows had no handler for the Driver Card's `geo:` Maps URI.
- Weather-provider failures returned 503 repeatedly as Windows resume events
  refreshed alerts throughout the session.

Follow-up after PR #45 merged:

- Windows exact-swap recheck passed Sep 5. Selecting a different SwapSheet
  venue changed the itinerary row to that venue. The original explicit-choice
  regression is verified closed.

Deferred product requests, not treated as defects in the one-city slice:

- One Laos trip spanning Vientiane, Vang Vieng, and Luang Prabang with
  date-scoped, collapsible city sections.
- Persona, season, popularity, hidden-gem, recommendation, and sponsored
  composition in trip creation and SwapSheet.
- A spatial swap comparison showing the previous, current, next, and candidate
  stops. This belongs with the map-first/swap-comparison UX rather than an
  unexplained blank panel.

Sponsored payload and positive Sponsored-label checks were not run in the
afternoon session.

## Finding -- Sep 5 2026 evening -- SPEC-17 tests 8 and 9 (Windows)

Recorded on `fix/sep5-device-findings` at `835c7c8`. Hosted Supabase, 74
venues, anonymous enabled, JWT auth disabled.

Test 8 (live payload) passed:

- `GET /venues/search` with Dubai coords returned eight flat rows.
- No nested `venue` object. `sponsored_boost_applied` was present.
- `boosted_count=3`: The Maine Oyster Bar and Grill, Zuma DIFC, Atmosphere
  Burj Khalifa (`is_sponsored=true`, `sponsored_boost_applied=true`).
- Organic rows (A4 Space, souks, Museum of the Future, The Lighthouse D3)
  had both flags false.
- Flattened item JSON omitted `similarity_score` / `final_score`, which is
  the intended public contract.

Test 9 (Sponsored UI) is incomplete in the attached log: after restarting
uvicorn on this SHA, a Dubai trip was created
(`d22bb6b6-1262-43d8-9010-f7f39373e906`) and SwapSheet search ran at
25.144, 55.2245, but there is no written observation that the boosted rows
showed `Sponsored` plus the paid-placement sentence. Alerts still returned
503 (`weather_provider_unavailable`), which is the honest missing-forecast
path, not a disclosure failure.

## Finding -- Sep 4 2026 -- Owner laptop verification (Windows)

Recorded against `main` after PR #37 (`364d873`). Anonymous create/list needed
`TB_ALLOW_ANONYMOUS=true` with JWT unset; without it `/trips` returned 401.

Hosted schema: signal types include `prompt_dismissed`, `driver_card_shown`,
`name_confirmed`, `booking_added`, and `session_start`. Booking and local-name
columns are present. `hybrid_venue_search` already has `filter_geo_region`
(0023). Re-running 0023 is a no-op / duplicate-function error.

Product smoke:

- 6A date grouping passed: 5 Oct present, 6 Oct added, headers looked correct.
- 6B booking notes, edit, and delete passed. Sync reported accepted events and
  no rejection.
- 6C hotel rescue was not run. The owner rejected the shortcut as useless, so
  6C is canceled rather than awaiting verification. Remove the duplicate
  shortcut; keep the hotel booking's driver-card action.

Owner later called the Hotel Rescue AppBar shortcut useless. The Sep 5 product
decision is to remove it. Profile overflow (`profile_screen.dart`) and
an earlier ErrorView overflow after 401 are separate layout findings.

At this point SPEC-32 catalog-backed create was on its implementation branch
and a Windows Laos create was unverified. The owner later verified the
single-city Luang Prabang create on Sep 5.

## Finding -- Aug 31 2026 -- SPEC-30 on origin/main

PR #32 squash-merged as `f8349a8`. CI lint, pytest, Flutter analyze, and Flutter
test were green on that SHA. Deploy/build skipped on the PR (expected).

Do not merge `feat/session-start-signal` or `feat/observed-duration-writer`.
PR #30 and PR #31 were closed without merge because their contents were already
in #32.

Laptop (Windows, against the integration branch then main):

- Pytest for session_start, observed_duration, backend_parity, and signal_types
  passed. Local ruff was not installed; CI Ruff 0.16.3 is the format authority.
- First `session_start` ingest was `rejected=1` until hosted `signal_type`
  included the new row. After migration 0024 in the SQL editor: `accepted=1
  rejected=0`.
- Alerts `GET /trip/{id}/alerts` 503 is missing OpenWeather key, unrelated.
- `flutter test test/session_start_test.dart`: mock `NetworkException` and call
  `syncEngine.stop()` before `db.close()`.

PR #34 completed the traveller-facing remainder as `83c825f`: durable
identity/trip/node-scoped outcomes, active/past "did this happen", outcome-aware
targeting, explicit cancel confirmation, and a scrollable skip-reason sheet.
Owner Windows full Flutter suite: 176 passed. CI lint, pytest, backend test, and
Flutter all green.

Subsequent work closed date grouping and booking edit/delete. The dedicated
Hotel Rescue path is retired; multi-night hotel UI remains.

## Finding -- Aug 30 2026 -- Owner laptop verification (Windows, second laptop)

Recorded against `fix/mobile-missing-imports` (`main` at `acad4b9` plus two
restored imports). Backend on `127.0.0.1:8000`, `supabase_configured=True`.

Build blocker, fixed:

- `main` did not compile for Windows desktop. `itinerary_screen.dart` referenced
  `signalServiceProvider` with no `core/providers.dart` import -- the import was
  dropped in the SPEC-29 unused-import cleanup, where it was not unused -- and
  `chat_screen.dart` referenced `nextMovableStop` with no `current_window.dart`
  import. Five analyzer errors, desktop build failed. Fixed in PR #31 contents
  (landed via PR #32). `flutter test` never caught it because the suite does not
  compile the screen widgets, and `flutter analyze` was already red for an
  unrelated reason, so the errors went unread.

Passed:

- Durable hearts survived a full app close and a fresh `flutter run`. The
  SPEC-02 hearts slice works on device.

Open product gaps observed (known near-term gates, not regressions):

- No day separation. A Mad Monkey booking dated in October shows inside the
  single "Your Day" list with no per-day grouping.
- Booking nodes cannot be reopened, edited or deleted once created;
  AddBookingSheet only creates. SPEC-10 remainder.
- No multi-day hotel entry. AddBookingSheet models a booking as one
  `scheduled_start` plus a duration (hotel defaults to 8h). The scheduler
  background-anchor fix is correct for a single anchor node; `trip_stay`
  check-in/check-out (VISION section 18) is Part III and unbuilt.
- "Cancel next stop" target confirmation was absent in this run. Closed by
  SPEC-30 PR #34 (`83c825f`).

Config note:

- `GET /trip/{id}/alerts` returned 503 (`weather_provider_unavailable`) when
  `OPENWEATHER_API_KEY` was unset. Client maps 503 to
  `WeatherUnavailableException` and falls back to cache.

## Finding -- Aug 27-28 2026 -- Owner laptop verification (Windows)

Recorded against `main`; SPEC-29 subsequently landed as `aedbc03` in PR #25.

Passed:

- A trip survived app kill and uvicorn restart with the same trip id and card
  when startup reported `supabase_configured=True`.
- The Mad Monkey Booking.com paste produced hotel type, `Mad Monkey Vang
  Vieng`, the expected dates and a locked booking.
- The Dubai driver card behaved honestly in airplane mode: no fare claim and
  no screenshot-for-offline instruction.
- Backend-down states used cached content where available and human copy rather
  than Dart, Dio or SQLite internals.

Addressed after the run by SPEC-29:

- Heads-up alerts now use OpenWeather evidence. Synthetic transit estimates,
  including random traffic and "unreachable" copy, cannot be presented as
  traveller facts.
- Cancel is a deterministic skip that preserves the node's position; it no
  longer looks like a swap. Locked cancellation is refused before quota use.

These Aug 30 product gaps were later resolved or retired: booking edit/delete,
notes, and date grouping shipped; the dedicated Hotel Rescue path was retired.

Open product gaps:

- Create-trip still seeded the Dubai template during this run. SPEC-32 later
  replaced that path, and the owner verified a Luang Prabang create on Sep 5.
- `geo:` Maps hand-off fails on Windows. Keep coordinates available until a
  platform-specific hand-off exists.
- Hearts live in the auto-disposed itinerary controller and are not durable.
  Sync Status starts `syncOnce()` without awaiting it before reading counts.
- Near-me uses default Dubai coordinates rather than device location, and chat
  recommendations have no add-to-trip control.
- Exact Profile and Skip error strings remain unknown.

Windows AXTree console spam was Flutter engine noise; the app continued to run.
Chrome remains useful for layout, but Windows desktop or Android is the field
verification target.

## Open issues that need a person, not a test

### High -- the Dubai venues have no loader-valid source file

Durability landed as `data/dubai_uae_raw_snapshot.json` (`6bfa1c6`,
`not_loader_source: true`, 16 venues). Live `venue_dish` count for Dubai is
**0**. Still owed: curated `data/dubai_uae.json` that passes
`load_venues.py --dry-run` (fill null 0011 fields; map Dubai categories /
audiences / vibes into loader vocabulary; optionally add dishes). Do not pass
the raw dump to the loader.

### Medium -- two Lao vowel errors that no guard can catch

Script-range tests catch Chinese or Thai characters sitting in a Lao field.
They cannot catch a wrong vowel inside otherwise correct Lao. Two are known:
one in a Wat Mai name, and a suspected one in the `tam_mak_hoong` order phrase,
which reads as "do not fry much" where "not too spicy" is intended -- a missing
leading vowel. Both need a native reader. This is the reason the driver card
asks the traveller to confirm rather than asserting.

### Medium -- spice and raw-meat phrasing is incomplete

Four dishes are marked hot and only one carries a spice modifier phrase.
`laap_dib` is raw meat with no "cooked please" phrase at all. Related: the
raw-safety guard keys off the English word "raw" appearing in description
prose, so a reword silently disables it, and the spice keywords are spelled
with PHAT where PHET is meant. The keyword spelling must be corrected together
with the data, never separately, or the search stops matching today's text.


## Finding -- Aug 17 2026 -- Device Day closed

Full Windows device day completed. Durable outcomes:

- Dubai durability: `data/dubai_uae_raw_snapshot.json` at `6bfa1c6`
  (`not_loader_source`, 16 venues). Loader-valid `dubai_uae.json` still owed.
- 0011 dual-column gate: OpenAPI 22 columns; neither `name_local` nor
  `names_local`; applied 0011-0018 via Supabase SQL editor.
- Laos reload: 58 venues + 30 glossary; hours 58/58 structured.
- Pytest: `280 passed` with live `TB_SUPABASE_URL` (five Supabase tests included).
- price_band: dish vocab clean; venues_rag non-null matches 0017; 16 nulls =
  Dubai. VALIDATE deferred.
- Dubai `venue_dish` count live: **0** (confirms raw dump; no AED magnitudes
  to inspect). Food curation for Dubai is greenfield.
- pg_description non-ASCII: 0 rows.
- `hybrid_venue_search` live args = migration 0001 (no geo_region).

October spine: all 7 items complete on main (Device Day, SPEC-09 client,
SPEC-22, fixes PR #18, SPEC-12 `a2da64a`, SPEC-10 `f6328e9`, and SPEC-04
`b7e10c3`). Hardening landed in PR #23 (`dab16c0`). Owner laptop runbook:
docs/briefs/LAPTOP_VERIFY.md (0019, 0020, 0021, Anonymous E2E, sabotage,
Windows/Android). Planning-agent handoff: docs/HANDOFF_PLANNING_AGENT.md.

## Finding -- Aug 20 2026 -- PR #23 Post-Spine Hardening

PR #23 squash-merged as `dab16c0`. All CI checks passed (pytest 287 passed,
ruff clean, flutter analyze 0 errors/0 warnings, flutter test 92 passed):
- `geoRegion` threaded from `TripNode` to `PlaceDriverCardData.fromTripNode`
  so native script resolves. The later laptop run correctly showed no fare.
- `resetAuthHalted()` on `SyncEngine` + `SyncStatusScreen` `HALTED (401)` status
  card.
- `findHotelNode` matches villa/guesthouse accommodation.
- Safe `as Map?.cast<String, dynamic>()` on `PlaceDriverCardData.fromJson`.

## Finding -- Aug 20 2026 -- PR #22 Flutter on CI

PR #22 squash-merged as `b7e10c3`. All CI checks passed: `flutter analyze
--no-fatal-infos` (0 errors, 0 warnings), `flutter test` (all tests passed),
backend `pytest` (287 passed), and `ruff` lint+format clean. Remaining
laptop work is 0019, 0020, 0021 apply and Anonymous E2E.

## Finding -- Aug 20 2026 -- PR #20 Flutter on Windows

SHA `523c6f3` (then squash-merged as `f6328e9`). Owner ran from `mobile/`:
`flutter test`: all 83 tests passed. Backend pytest: 287 passed, signal
drift guard green. Remaining laptop work is 0019, 0020, 0021 apply and
Anonymous E2E.

## Finding -- Aug 17 2026 -- Steps 5d + 7 live SQL (partial)

**5d opening hours:** all Laos venues have `opening_hours_structured` --
luang_prabang 23/23, vang_vieng 15/15, vientiane 20/20.

**7a price_band:**
- `venue_dish`: budget 28, mid 13, splurge 3 (no nulls; no `free`/`premium`).
- `venues_rag`: budget 35, free 5, mid 15, splurge 3, **null 16**.
  Non-null set matches 0017 CHECK (`budget`/`free`/`mid`/`splurge`). The 16
  nulls are the Dubai rows (known from raw dump). Do not VALIDATE today unless
  deliberately accepting NULL-as-allowed; CHECK already permits NULL.

**7b Dubai dishes:** `dubai_dishes = 0`. No AED magnitudes to observe. Raw
dump's `venue_dishes: 0` confirmed live.

Corrected 7b (already run):

```sql
SELECT count(*) AS dubai_dishes
FROM venue_dish vd
JOIN venues_rag v ON v.venue_id = vd.venue_id
WHERE v.geo_region LIKE '%dubai%';
-- Result: 0
```

**7c pg_description non-ASCII:** 0 rows. Live comments are ASCII.

**7d hybrid_venue_search:** live args match migration `0001` exactly (no
`geo_region` parameter -- radius-only).

## Finding -- Aug 17 2026 -- live pytest green: 280 passed

Second Step 6 run after LF-normalizing working-tree `laos*.json`:
`280 passed, 13 warnings in 58.42s`. Warnings include the five
`tests/test_supabase_integration.py` cases (DeprecationWarning from the
Supabase client) -- they ran with live creds and passed. Closes the
long-standing "five Supabase tests have never run" gap for this day.
Windows note: `git checkout -- data/*.json` alone did not clear CRLF;
explicit Python `\r\n` -> `\n` rewrite did.

## Finding -- Aug 17 2026 -- first live pytest: 270 passed, 10 failed

Step 5 real load succeeded (58 Laos venues, 30 glossary). Step 6 with
`TB_SUPABASE_URL` set: 270 passed, 10 failed, 13 warnings. The five tests in
`tests/test_supabase_integration.py` appear in the warnings list and are
absent from FAILED -- treated as ran-and-passed (R8: not skipped for missing
URL).

Failures classified:

- 8x `test_data_format` byte-identity: working-tree CRLF vs LF serializers
  (Windows `core.autocrlf`). Mitigation: `.gitattributes` `data/*.json
  text eol=lf` + renormalize on the laptop.
- `test_no_unexpected_non_ascii`: R14 arrows in DEVICE_DAY /
  ENGINEERING_RULES (fixed to `->` / `=>`).
- `test_no_silent_key_drop`: `dubai_uae_raw_snapshot.json` live-row keys
  (`created_at`, `source_url`, `trap_score`, `updated_at`). Guard now skips
  files with `not_loader_source: true`.

## Finding -- Aug 17 2026 -- Step 5 real load blocked on env name mismatch

Laos dry-runs passed (58 venues / 44 dishes; 2 expected market warnings).
Real `load_venues.py` failed at embedding: LiteLLM/OpenAI SDK required
`OPENAI_API_KEY` while `.env` carries `TB_LITELLM_API_KEY`. Real
`load_dish_glossary.py` failed looking for `TB_SUPABASE_SERVICE_KEY` while
canonical `.env.example` name is `TB_SUPABASE_KEY`. Fixed in loaders (map /
accept aliases) and DEVICE_DAY Step 5a preflight. Re-run after pull; no DB
writes from the failed venue attempt (crashed before upsert).

## Finding -- Aug 17 2026 -- empty venues_rag column dump must not unlock 0011

On device day Step 3b, `psql ... -U postgres` prompted for a password and the
piped TSV was empty (or auth noise). `device_day_name_column_decision.py`
printed `venues_rag columns: []` then `DECISION: safe to apply 0011`. That was
a false safe: the else-branch treated "neither name_local nor names_local"
as permission to apply when the real input was "no columns at all."

Action: do not apply 0011 on that output. Prefer OpenAPI Step 3a
(`device_day_schema_from_openapi.py`). Decision script now exits 2 on empty
input, password/FATAL transcripts, or missing core columns
(`venue_id` / `name` / `geo_region`). Do not pass `-U postgres` when
`TB_DATABASE_URL` already includes the role.

## Finding -- Aug 16 2026 -- Dubai loader export refused; raw dump committed

Device-day Step 2 tried `export_dubai_from_snapshot.py` then
`load_venues.py --dry-run` on `data/dubai_uae.json`. Dry-run exited non-zero
with 72 errors. Cause, verified from the committed raw dump:

- All 16 Dubai rows have null `typical_dwell_minutes`, `indoor_outdoor`, and
  `price_band` (columns present, values null).
- Categories outside the Laos-era loader set include `gallery`, `beach_club`,
  `shopping`, `attraction`, `community_space`.
- Audiences outside the set include `creative_professional`, `art_enthusiast`,
  `collector`, `food_enthusiast`.
- Vibe tag `executive` is not in `VALID_VIBE_TAGS` (though `executive` exists
  as an audience).

Decision: do not invent field values mid device-day. Commit
`data/dubai_uae_raw_snapshot.json` (`not_loader_source: true`, 6bfa1c6) for
durability, continue migrations from Step 3, and treat loader-valid
`data/dubai_uae.json` as a follow-up curation plus vocabulary decision.
The raw dump recorded `venue_dishes: 0`; confirm against the local
`live_snapshot/*/venue_dish.json` whether any Dubai dishes exist before
relying on that number.

## Finding -- Aug 14 2026 -- SPEC-04 October scope shrunk

`docs/CONSUMER_SURFACE_ROADMAP.md` said the October trip needed SPEC-09, the
driver card, and the offline vault. `docs/PROJECT_STATUS.md` omitted SPEC-04
from the numbered next list and left booking anchors at item 8. Both were
wrong relative to the forcing function ("full context" on real bookings).

Checked against what is already shipped: SPEC-02 already delivers outbox,
SyncEngine, `cache_trip` and `cache_place`. SPEC-12 already specifies the
venue driver card offline from `cache_place`. The thin rescue entry later
shipped, but the owner rejected it on device and retired it Sep 5. The useful
cache floor and hotel driver card remain. `cache_vault`, pass tiles, emergency
grid and phrase packs are post-field-test.

## Closed since the last revision

Recorded because each was open long enough to be quoted elsewhere, and a reader
finding a stale copy of this file should be able to tell.

- **VALID_DISH_CONTAINS lived in the glossary loader.** Fixed in PR #15
  (`d061222`). Constant now lives in `config/dietary.py`; loader imports it;
  identity and set-equality guards land in `tests/test_valid_dish_contains.py`.
  The same PR also ruff-formatted the device-day helper scripts that had made
  main's format check red since `d062b5a`.
- **The loader discarded five curated fields per venue.** Fixed. The loader
  writes them and a schema-drift guard compares its write set against the
  migrations.
- **Wrong script in Lao fields.** Fixed. All three token classes are clean, and
  ten verified names carry a source and a reference.
- **Halal plus pork passed the allergen check.** Closed by retirement rather
  than by a rule. SPEC-14 retired the dietary suitability claim entirely, on
  the grounds that no source could support it. Ingredient facts remain,
  informational and disclaimed.
- **`mobility_limited` overcorrected.** The "roughly two thirds" figure was
  wrong; it is 17 of 58. The 40 of 58 figure belongs to `seniors` and the two
  were conflated.
- **The loader emitted 58 false warnings per run** about missing structured
  opening hours while its own fallback read the unstructured key. Fixed; the
  warning now fires only when both are absent, which made the two real warnings
  visible.
- **Signal provenance was computed and discarded.** `clock_skew_seconds` had
  never been persisted for any signal, leaving SPEC-02 Part C unmet in the live
  write path. Both backends now accept and store it, guarded by a test that
  drives the ingest endpoint.
- **The lint job had never passed.** See the tooling section below.

## Retracted findings

Kept because the cost of each was real and the pattern repeats.

### The pytest filterwarnings entry was not broken

A previous revision recorded as a Medium issue that `pyproject.toml` referenced
a warning class that does not exist. It does exist. The startup error came from
invoking the base compute's system pytest before installing requirements -- an
environment mistake reported as a repo defect.

What survives is smaller: naming a class in an ini `filterwarnings` entry is a
hard dependency on that class existing, and the entry only ever suppressed a
warning rather than enforcing anything. Cost: one unnecessary config change and
one over-strict version pin, both because a brief asserted something that was
not there and the executing agent matched the brief instead of contradicting
it.

### SPEC-12 was never blocked on curation

The spec claimed no Laos venue carried Lao script and that curating 58 of them
was the critical path. Both were wrong; all 58 already carried the fields. The
blocker was the loader discarding them. Cost: an instruction to the project
owner to spend days on data entry that was already done.

## Tooling incidents

### The lint job had never passed -- RESOLVED Aug 14

`ci.yml` chains lint, test, build and deploy, each needing the one before. The
lint job failed on every run as far back as the retained history, so build and
deploy never executed once in the life of the repository. The only meaningful
check was a separate `test.yml` workflow running pytest, which is why a dead
pipeline stayed invisible: pull requests showed a green test beside a red lint,
and lint was not a required check.

Causes were mundane -- a Dockerfile named with a `.py` extension that ruff
parsed as Python, deliberate late imports in tests, and a handful of real
errors. One of those real errors was a live `NameError`: `logger.info` was
called in the signal router with nothing defining `logger`.

Two lessons worth keeping. An unpinned linter install means the gate depends on
whichever version released most recently, so the pin is part of the fix. And a
formatter that wants a whole-tree reformat is not a reason to drop the gate:
the reformat goes in one isolated commit whose SHA is recorded in
`.git-blame-ignore-revs`, which both GitHub and `git blame --ignore-revs-file`
honour.

### Cloud agents are unavailable

The Databricks team enforces Privacy Mode (Legacy), which blocks cloud
subagents outright. Work needing a real Python environment therefore goes to
the execution agent; the planning side has no pytest and no ruff.

### runGit outage, Aug 11-12 -- RESOLVED

A session found `runGit` failing with `Git folder (Repo) has invalid type`
after a previous session died mid-task. Repair was a re-clone, not a retry.
The CLI allow-list refuses `repos delete`, so recovery went through the Repos
API, and re-cloning over the existing path fails until the old folder is
removed.

### Bytecode writes are denied on the compute

The same filter that blocks workspace writes also blocks bytecode caching, so
pytest fails on import there until it is run with `PYTHONDONTWRITEBYTECODE=1`.

### Half-landed documentation commit

A commit rebuilt `PROJECT_STATUS.md` only partially and left a new summary
prepended to the stale original, so the file asserted two contradictory things
about signal types. The failure was silent. This is the reason documentation
edits are verified by reading back the committed file rather than trusting the
write.