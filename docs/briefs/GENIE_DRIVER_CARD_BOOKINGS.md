# Genie brief: Driver Card for bookings (menu and footer)

Read this whole file first. If something conflicts with an older brief, this
file wins. If something is unclear, stop and ask. Do not widen scope.

Base: `origin/main` at or after the docs PR that adds this file. CI is the
gate. Owner Windows `pytest` and `flutter test` are allowed. Do not ask for a
phone APK. This slice is Flutter only: no server change, no migration, no
Cloud Run redeploy.

Owning spec: `docs/specs/SPEC-12-show-driver-cards.md`, section "Amendment
2026-11-29: bookings".

## 0. Why

On the owner's phone (2026-11-29) a flight booking (`TC123`) offered "Driver
card" in its overflow menu. The card showed "Local name not available", the
flight title, and the food footer "Menus change; confirm ingredients with the
venue." That is the venue template shown for something that is not a venue.

Cause (read, not guessed):

- `mobile/lib/widgets/activity_card.dart`: the `'driver'` menu item is added
  to every node with the comment "Driver card -- always available".
- `mobile/lib/features/driver_card/driver_card_screen.dart` `_buildCard`
  always ends with `kFoodDisclaimerShort`.
- `PlaceDriverCardData` carries no booking information, so the screen cannot
  tell a hotel from a restaurant.

## 1. Behaviour (owner-reviewable decisions)

1. Travel bookings have no Driver card. For `bookingType` in `flight`,
   `train` or `ferry` (node kind `booking`) the overflow menu does not offer
   "Driver card". The destination a driver needs for a flight, train or ferry
   is the arrival hub or the next hotel; Arrival armor (SPEC-57) already
   covers that and is unchanged.
2. Hotel and tour bookings keep "Driver card". A hotel is a real destination.
3. The food footer (`kFoodDisclaimerShort`) is not shown on a booking's card.
   The line "Venue information is an offline travel aid." stays.
4. Every non-booking node behaves exactly as today: menu item offered, food
   footer shown. Do not decide which non-booking places are food places; that
   is a SPEC-14 question and out of scope.
5. A cache entry saved before this change has no booking type. It renders as
   today (footer shown). No migration of local data.

`ferry` is not an existing booking type yet (a separate brief adds it). The
helper must already include it so that brief reuses the helper unchanged.

## 2. Build (Flutter)

- `mobile/lib/features/driver_card/driver_card_helpers.dart`:
  - add `bool isTravelBookingType(String? type)`: true for `flight`, `train`,
    `ferry`; false for everything else including null.
  - `PlaceDriverCardData` gets a nullable `bookingType` field.
  - `toJson` writes `booking_type` only when it is not null, so the exact JSON
    of every non-booking card is unchanged. `fromJson` reads it when present.
  - `fromTripNode` sets `bookingType` only when `node.nodeKind == 'booking'`.
- `mobile/lib/widgets/activity_card.dart`: do not add the `'driver'` item when
  `node.nodeKind == 'booking' && isTravelBookingType(node.bookingType)`.
  Update the comment. Nothing else in the menu changes.
- `mobile/lib/features/driver_card/driver_card_screen.dart`: show
  `kFoodDisclaimerShort` only when `_data!.bookingType == null`.
- `mobile/lib/features/booking/add_booking_sheet.dart`: the fallback
  `PlaceDriverCardData(placeRef: title, venueName: title)` (used when the saved
  node is not found in the result) passes `bookingType: _bookingType`.

## 3. Tests (new file `mobile/test/driver_card_bookings_test.dart`)

- DC1: an overflow menu for a flight, a train and a ferry booking does not
  list "Driver card".
- DC2: an overflow menu for a hotel and a tour booking lists "Driver card".
- DC3: an overflow menu for a non-booking node lists "Driver card".
- DC4: the card for a cache entry whose JSON has `"booking_type": "hotel"`
  shows "Venue information is an offline travel aid." and does not show
  "Menus change". Seed the cache JSON directly, not through `fromTripNode`.
- DC5: the card for a cache entry with no `booking_type` still shows the food
  footer.
- DC6: a cache entry saved before this change (JSON with no `booking_type`
  key) deserializes and renders; `serialize()` of a non-booking card has no
  `booking_type` key.
- DC7: `fromTripNode` of a booking node carries its booking type; of an
  activity node it is null; a JSON round trip keeps the value.

Existing tests that find "Driver card" for a hotel booking
(`spec31_widget_test.dart`, `spec57_arrival_armor_test.dart`) must pass
unchanged. If any existing expected value must change, stop and ask.

## 4. R17 sabotage (separate branches off your slice head)

- `-r17a`: the menu offers "Driver card" for every node again. Predicted
  failure: DC1 only.
- `-r17b`: the screen always shows the food footer. Predicted failure: DC4
  only.
- `-r17c`: `fromTripNode` ignores the booking type. Predicted failure: DC7
  only.

If your own run shows a different set, report it as it is; do not adjust the
tests to match the prediction.

## 5. Stop rules

- A server change, migration or new signal type is needed: stop.
- An existing test's expected value must change: stop.
- Any new network call from the Driver card screen: stop. It renders offline.
- No new `\$` in Dart outside the known price strings (R1); new text ASCII
  only (R14); no hard-coded test counts in docs (R16).

## 6. Done when

PR open against `main`, CI green, report with the commit SHA, test names and
results, and the three sabotage results. Do not merge. No redeploy is needed
after merge; the owner rebuilds the APK to see it.
